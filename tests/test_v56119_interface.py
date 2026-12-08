"""5.6.119 (audit de la 5.6.118, R04 « interface et état fiables ») : comportement sur le HTML produit.

- une seule action principale visible par carte (compléter, relire ou reprendre), les autres dans « Autres actions » replié ;
- aucun ``<details>`` ouvert à l'affichage ;
- le même identifiant de livrable (``data-livrable`` et « Réf. ») sur Aujourd'hui, Produire, le dossier, la liste des documents, la carte
  d'une mission et le manifeste de la carte « Résultat à valider ».

Données fictives (DURAND, MARTIN, ZORVAL, DOS-001) ; base sqlite de ``test_v5689_livrables`` ; aucun réseau.
"""
from html.parser import HTMLParser
import unittest

import test_v56100_produire as t100
from agent import accueil5689, accueil_web5696, interface56119 as I, livrables_web5689, missions5651, produire56100 as p100, resultat56118

SECONDAIRES = ('ghost', 'danger', 'warn')


class Releve(HTMLParser):
    """Relevé d'un fragment HTML comme l'œil le voit : boutons pleins (.ax-btn sans ghost, danger ni warn) hors d'un ``<details>`` fermé
    (le ``<summary>`` d'un détail fermé reste visible), détails ouverts, identifiants de livrable et références affichées."""
    VIDES = {'input', 'br', 'img', 'hr', 'meta', 'link', 'source', 'wbr'}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.pile, self.principales, self.ouverts, self.livrables, self.refs = [], [], 0, [], []
        self._texte = None

    def _cache(self):
        """Vrai si l'élément courant est dans un <details> fermé (hors de son <summary>)."""
        for i, (tag, attrs, _) in enumerate(self.pile):
            if tag == 'details' and 'open' not in attrs:
                suite = self.pile[i + 1:i + 2]
                if not suite or suite[0][0] != 'summary':
                    return True
        return False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        classes = (a.get('class') or '').split()
        if tag == 'details' and 'open' in a:
            self.ouverts += 1
        if a.get('data-livrable'):
            self.livrables.append(a['data-livrable'])
        if tag in self.VIDES:
            return
        self.pile.append((tag, a, classes))
        if 'ax-btn' in classes and not any(c in classes for c in SECONDAIRES) and not self._cache():
            self._texte = [len(self.pile), '']
            self.principales.append(self._texte)
        if 'i119-ref' in classes:
            self.refs.append([a.get('data-livrable', ''), ''])

    def handle_endtag(self, tag):
        if tag in self.VIDES:
            return
        while self.pile:
            haut = self.pile.pop()
            if self._texte and len(self.pile) < self._texte[0]:
                self._texte = None
            if haut[0] == tag:
                break

    def handle_data(self, data):
        if self._texte is not None:
            self._texte[1] += data
        if self.pile and 'i119-ref' in self.pile[-1][2] and self.refs:
            self.refs[-1][1] += data


def relever(html):
    r = Releve()
    r.feed(html)
    return {'principales': [t.strip() for _, t in r.principales], 'ouverts': r.ouverts, 'livrables': set(r.livrables),
            'refs': {(i, t.strip()) for i, t in r.refs}}


# ====================================================================================== grammaire commune
class Grammaire(unittest.TestCase):
    def test_reference_stable_courte_et_propre_au_livrable(self):
        self.assertEqual(I.reference('doc-0001'), I.reference('doc-0001'))
        self.assertRegex(I.reference('doc-0001'), r'^[0-9A-F]{4}-[0-9A-F]{4}$')
        self.assertNotEqual(I.reference('doc-0001'), I.reference('doc-0002'))
        self.assertEqual(I.reference(''), '')
        self.assertEqual(I.reference_html(''), '')
        r = relever(I.reference_html('courriel-0123'))
        self.assertEqual(r['refs'], {('courriel-0123', 'Réf. ' + I.reference('courriel-0123'))})
        self.assertEqual(I.livrable('doc-0001'), {'livrable': 'doc-0001', 'reference': I.reference('doc-0001')})

    def test_une_action_principale_et_le_reste_replie(self):
        html = I.principale_html('relire', '/p/livrables/doc-1', 'Conclusions DURAND') + I.menu_html(
            ['<a class="ax-btn ghost" href="/x">Télécharger</a>', '<button class="ax-btn" type="submit">Lancer l’export</button>', ''])
        r = relever(html)
        self.assertEqual(r['principales'], ['Relire : Conclusions DURAND'])
        self.assertEqual(r['ouverts'], 0)
        self.assertIn('<details class="i119-plus"><summary class="ax-btn ghost">Autres actions</summary>', html)
        self.assertEqual(I.principale_html('', '/x'), '')                  # carte qui n'attend rien : pas de bouton plein
        self.assertEqual(I.menu_html(['', None]), '')
        self.assertEqual([I.action_livrable(c) for c in ('a_relire', 'a_completer', 'echec', 'pret', 'en_preparation')],
                         ['relire', 'completer', 'reprendre', '', ''])


# ====================================================================================== écrans
class Ecrans(t100.Base):
    def doc(self, ident, path='', sha='', **kw):
        self.document(ident, path=path, **kw)
        if sha:
            self.desk.db.execute('UPDATE prepared_items5689 SET sha256=? WHERE id=?', (sha, ident))
            self.desk.db.commit()
        return 'doc-' + ident

    def test_produire_une_action_principale_selon_l_etat_reel(self):
        for ident, production, revue, attendu in (('r01', 'verified', 'to_review', ['Relire']), ('c01', 'partial', 'to_review', ['Compléter']),
                                                  ('e01', 'failed', 'to_review', ['Reprendre']), ('p01', 'verified', 'reviewed', [])):
            doc = self.doc(ident, titre='Conclusions fictives ZORVAL %s' % ident, state=production, review=revue)
            carte = self.carte(self.section({'docs': 'tout'}), doc)
            r = relever(carte)
            self.assertEqual([x.split(' :')[0] for x in r['principales']], attendu, (ident, carte))
            self.assertEqual(r['ouverts'], 0, ident)
            self.assertEqual(r['refs'], {(doc, 'Réf. ' + I.reference(doc))}, ident)

    def test_produire_aucune_fonction_retiree(self):
        row = self.base()
        carte = self.carte(self.section(), row['document_id'])
        self.assertEqual(relever(carte)['principales'], ['Relire : ' + row['title']])
        menu = carte[carte.index('<details class="i119-plus">'):]
        for action in ('>Aperçu<', '>Modifier<', 'Demander une correction à l’IA', '>Télécharger<', '>Exporter<'):
            self.assertIn(action, menu)                                      # toutes les actions restent, dans « Autres actions »

    def test_meme_reference_sur_chaque_ecran(self):
        doc = self.doc('m01', titre='Conclusions DURAND c. MARTIN', path='/Dossiers/DOS-001 - DURAND c. MARTIN/Conclusions.docx', sha='ab' * 32)
        attendu = (doc, 'Réf. ' + I.reference(doc))
        produire = relever(self.carte(self.section(), doc))
        projection = [c for c in self._projection() if c['document_id'] == doc][0]
        aujourdhui = relever(accueil5689._ligne(self.desk, projection, '/p', 30))
        liste = relever(livrables_web5689._ligne(projection, '/p/dossier?id=DOS-001'))
        rang = relever(accueil_web5696.ligne_html({'nature': 'document', 'cle': doc, 'dossier': 'DOS-001', 'objet': 'Conclusions', 'href': '/p/livrables/' + doc,
                                                   'etat': 'À relire', 'bouton': 'Ouvrir le document', 'livrable': doc}))
        mission = relever(missions5651.card_html(self._mission(path='/Dossiers/DOS-001 - DURAND c. MARTIN/Conclusions.docx'), '/p', self.desk))
        carte = resultat56118.livrables(self.desk, {'elements': [{'role': 'acte_word', 'chemin': '/Dossiers/DOS-001 - DURAND c. MARTIN/Conclusions.docx', 'sha256': 'ab' * 32},
                                                                 {'role': 'projet_rpva', 'chemin': '', 'sha256': ''}]})
        for nom, r in (('produire', produire), ('aujourdhui', aujourdhui), ('liste du dossier', liste), ('rang', rang), ('mission', mission)):
            self.assertIn(doc, r['livrables'], nom)
            self.assertIn(attendu, r['refs'], nom)
        self.assertEqual((carte['elements'][0]['livrable'], carte['elements'][0]['reference']), (doc, I.reference(doc)))
        self.assertNotIn('livrable', carte['elements'][1])                  # sans fichier : pas d'identifiant inventé

    def _projection(self):
        from agent import livrables5689 as liv
        hidden, droits = liv.droits_requete()
        return liv.projection(self.desk, hidden, droits, recence=None, limite=50, prefix='/p')['items']

    def _mission(self, state='decision', decisions=(), tasks=None, path=''):
        tasks = tasks if tasks is not None else [{'task_type': 'assemblage', 'run_state': 'terminee', 'title': 'Assemblage', 'result': {'content': {'path': path}}}]
        return {'id': 'm' * 32, 'title': 'Conclusions en réponse — DOS-001', 'state': state, 'objective': 'Répondre aux conclusions de MARTIN',
                'matter': 'DOS-001', 'tasks': tasks, 'decisions': list(decisions), 'url': '/p/missions-complexes?id=' + 'm' * 32}

    def test_carte_de_mission_une_action_principale(self):
        cas = ((self._mission('decision', [{'kind': 'questions_resultat', 'question': 'Destinataire du message RPVA ?'}]), ['Compléter']),
               (self._mission('decision', [{'kind': 'validation', 'question': 'Résultat prêt à relire'}]), ['Relire']),
               (self._mission('suspendue'), ['Reprendre']),
               (self._mission('active', tasks=[{'task_type': 'redaction', 'run_state': 'en_erreur', 'title': 'Rédaction', 'result': {}}]), ['Reprendre']),
               (self._mission('terminee'), []),
               (self._mission('active', tasks=[{'task_type': 'redaction', 'run_state': 'en_cours', 'title': 'Rédaction', 'result': {}}]), []))
        for m, attendu in cas:
            r = relever(missions5651.card_html(m, '/p'))
            self.assertEqual([x.split(' :')[0] for x in r['principales']], attendu, (m['state'], m['decisions']))
            self.assertEqual(r['ouverts'], 0)

    def test_rang_d_aujourd_hui_sans_livrable_inchange(self):
        html = accueil_web5696.ligne_html({'nature': 'file', 'cle': 'a' * 20, 'dossier': 'DOS-001', 'objet': 'Échéance', 'href': '/p/aujourdhui', 'etat': 'À décider',
                                           'bouton': 'Ouvrir'})
        r = relever(html)
        self.assertEqual((r['livrables'], r['refs'], r['principales']), (set(), set(), []))

    def test_retrouver_le_livrable_d_un_courriel(self):
        doc = 'courriel-' + '1' * 32
        self.desk.db.execute('INSERT INTO prepared_items5689(id,document_id,version_id,version_number,matter_id,kind,title,source_service,source_object_id,source_version,'
                             "production_state,lifecycle,review_state,response_id,deposit_state,deposit_ref,source_at,created,updated) "
                             "VALUES('b01',?, 'v1', 1, 'DOS-001', 'courriel', 'RE: Pièces DURAND', 'messagerie', 'mail:9:12', '1', 'verified', 'current', 'to_review', "
                             "'cle-courriel-durand', 'depose', '9:12', '2026-12-07', '2026-12-07', '2026-12-07')", (doc,))
        self.desk.db.commit()
        self.assertEqual(I.document_par_depot(self.desk, '9', '12'), doc)
        self.assertEqual(I.document_par_reponse(self.desk, 'cle-courriel-durand'), doc)
        self.assertEqual(I.document_par_depot(self.desk, '9', '13'), '')
        self.assertEqual(I.document_par_depot(self.desk, '9', '12; DROP'), '')   # uid mal formé : rien n'est cherché
        self.assertEqual(I.document_par_reponse(self.desk, ''), '')
        self.assertEqual(I.document_par_chemin(None, '/x'), '')


if __name__ == '__main__':
    unittest.main()
