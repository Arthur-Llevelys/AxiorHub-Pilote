"""5.6.135 (LOI-1 à 4) : encadré « Codes officiels », mise à jour chaque semaine, numéros d'articles, contrats. Données fictives, aucune connexion."""
import tempfile
import types
import unittest
from datetime import date, datetime, timezone
from unittest.mock import patch

from agent import droit135 as D, ecran_codes135 as K, fiabilite135 as F, legi56126 as L
from agent.common import Stop
from agent.references56108 import extraire

PRET = {'articles': 1186435, 'codes': ['LEGITEXT000006070721'], 'textes': 60904, 'importe_le': '2026-12-29', 'au': '2026-12-28', 'cherchable': True}
VIDE = {'articles': 0, 'codes': [], 'textes': 0, 'importe_le': '', 'au': '', 'cherchable': False}


class Bureau:
    def __init__(self, d, occupe=False):
        self.c, self.reglages, self.files, self.occupe = {'state_dir': d}, {}, [], occupe
        self.db = types.SimpleNamespace(execute=lambda *a: types.SimpleNamespace(fetchone=lambda: (1,) if self.occupe else None))

    def settings(self, cle, defaut=None):
        return self.reglages.get(cle, defaut)

    def setting(self, cle, valeur):
        self.reglages[cle] = valeur

    def enqueue(self, kind, args, **k):
        self.files.append((kind, k.get('origin')))


class Ecran(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.b = Bureau(d.name)

    def html(self, etat, role='administrateur'):
        with patch.object(K, '_etat', return_value=etat):
            return K.html(self.b, role)

    def test_absents_l_encadre_dit_la_consequence_et_propose(self):
        t = self.html(VIDE)
        self.assertIn('l’IA n’énonce ni règle ni date limite', t)
        self.assertIn('Installer les codes officiels', t)
        self.assertIn('1,3 Go', t)
        self.assertNotIn('data-api', self.html(VIDE, 'avocat'))

    def test_installes_date_et_gestes(self):
        with patch.object(K, 'age', return_value=1):
            t = self.html(PRET)
        self.assertIn('28/12/2026', t)
        self.assertIn('Mettre à jour', t)
        self.assertNotIn('plus d’une semaine', t)
        with patch.object(K, 'age', return_value=9):
            self.assertIn('plus d’une semaine', self.html(PRET))

    def test_age_des_donnees(self):
        self.assertEqual(3, K.age(PRET, date(2026, 12, 31)))
        self.assertIsNone(K.age(VIDE))

    def test_lancer_reserve_et_une_fois(self):
        with self.assertRaisesRegex(Stop, 'droit_insuffisant'):
            K.lancer(self.b, 'avocat')
        K.lancer(self.b, 'administrateur')
        self.assertEqual([(K.TRAVAIL, 'user')], self.b.files)
        self.b.occupe = True
        with self.assertRaisesRegex(Stop, 'import_legi_deja_en_cours'):
            K.lancer(self.b, 'administrateur')
        with patch('agent.bunker56126.actif', return_value=True), self.assertRaisesRegex(Stop, 'mode_bunker'):
            K.lancer(self.b, 'administrateur')

    def test_verification_une_fois_par_semaine_apres_installation(self):
        lundi = datetime(2027, 1, 4, 8, tzinfo=timezone.utc)
        with patch.object(K, '_etat', return_value=VIDE):
            self.assertFalse(K.tick(self.b, lundi), 'rien avant une première installation demandée')
        with patch.object(K, '_etat', return_value=PRET):
            self.assertTrue(K.tick(self.b, lundi))
            self.assertFalse(K.tick(self.b, lundi.replace(day=8)))
            self.assertTrue(K.tick(self.b, lundi.replace(day=12)))
            K.regler(self.b, 'administrateur', False)
            self.assertFalse(K.tick(self.b, lundi.replace(day=25)))


class Numeros(unittest.TestCase):
    def test_numeros_a_lettre_et_codes_du_catalogue(self):
        for texte, code, num in (('l’article 293 B du code général des impôts', 'Code général des impôts', '293B'), ('l’article L. 2122-1 du code de la commande publique', 'Code de la commande publique', 'L2122-1'),
                                 ('l’article A. 444-32 du code de commerce', 'Code de commerce', 'A444-32'), ('l’article 1240 du Code civil', 'Code civil', '1240')):
            r = [x for x in extraire(texte) if x['type'] == 'article']
            self.assertEqual([(code, num)], [(x['code'], x['numero']) for x in r], texte)

    def test_une_seule_forme_par_article(self):
        self.assertEqual({'9BIS'}, {L.cle_numero(x) for x in ('9 bis', '9-bis', '9 BIS')})
        self.assertEqual({'L441-10'}, {L.cle_numero(x) for x in ('L. 441-10', 'l441-10', 'L441‑10')})

    def test_article_suivi_d_un_mot_en_capitale(self):
        self.assertEqual([], [x['numero'] for x in extraire('Article 12 Le vendeur livre') if x['numero'] != '12'])


class Contrats(unittest.TestCase):
    CONTRAT = 'Rédige un contrat de prestation entre deux sociétés.'

    def test_une_clause_n_est_pas_une_regle_de_droit(self):
        clause = 'Le prestataire est tenu de livrer dans un délai de trente jours. La résiliation est possible après une mise en demeure préalable restée sans effet.'
        v = F.passer(clause, self.CONTRAT)
        self.assertEqual((clause, 'FACTUEL', True), (v['texte'], v['etat'], v['word']))

    def test_ce_que_la_clause_dit_de_la_loi_est_controle(self):
        v = F.passer('Les pénalités sont dues de plein droit. Conformément à l’article L. 441-10 du Code de commerce, l’indemnité est de 40 euros.', self.CONTRAT)
        self.assertNotIn('441-10', v['texte'])
        self.assertIn('de plein droit', v['texte'])

    def test_une_lettre_sur_un_bail_n_est_pas_un_contrat(self):
        self.assertFalse(F.contractuel('Rédige une lettre pour résilier le bail'))
        self.assertTrue(F.contractuel('Prépare un avenant au bail'))


class Documents(unittest.TestCase):
    def relire(self, paragraphes, consigne='Rédige une assignation.', pieces=(), textes=()):
        b = types.SimpleNamespace(c={'state_dir': 'absent'}, audit=lambda *a: None)
        with patch.object(F, 'lire_manquantes', return_value=[]):
            return F.document(b, {'paragraphes': [dict(zip(('style', 'texte'), x)) for x in paragraphes]}, consigne, pieces, textes)

    def test_regle_sans_texte_retiree_intertitre_compris(self):
        d = self.relire([('intertitre', 'Les faits'), ('texte', 'La facture du 3 mars 2025 est de 12 000 euros.'), ('intertitre', 'En droit'), ('texte', 'L’article 1240 du Code civil oblige à réparer.')])
        self.assertEqual(['Les faits', 'La facture du 3 mars 2025 est de 12 000 euros.'], [p['texte'] for p in d['paragraphes']])
        self.assertFalse(d['verrou135']['word'])
        self.assertEqual(1, len(d['verrou135']['references']))
        self.assertIn('1240', d['a_completer'][0])

    def test_confidence_retiree_et_dite_a_l_avocat_seul(self):
        mail = {'titre': 'Mail du client', 'texte': 'Entre nous, notre plafond de négociation est de 25 000 euros. Ne le révélez pas.'}
        d = self.relire([('texte', 'La facture de mars reste impayée malgré deux rappels adressés au débiteur.'), ('texte', 'Nous pourrions accepter 25 000 euros.')], 'Rédige un courrier à la partie adverse.', [mail])
        self.assertNotIn('25 000', ' '.join(p['texte'] for p in d['paragraphes']) + ' '.join(d.get('a_completer') or []))
        self.assertIn('25 000', ' '.join(d['verrou135']['lignes']))


class EnDirect(unittest.TestCase):
    def jouer(self, morceaux, **k):
        s = F.EnDirect(**k)
        vus = [s.pousser(m) for m in morceaux]
        return s, ''.join(vus), ''.join(vus) + s.finir()

    def test_phrase_retenue_jamais_affichee(self):
        s, avant, tout = self.jouer(['Bonjour Madame,\n\n', 'La facture reste due. ', 'L’action se pres', 'crit par cinq ans. ', 'Cordialement.'], question='réponds')
        self.assertNotIn('prescrit', avant)
        self.assertEqual('Bonjour Madame,\n\nLa facture reste due. Cordialement.', tout)
        self.assertEqual(1, len(s.lignes()))

    def test_reponse_a_l_avocat_dit_ce_qui_manque(self):
        _, _, tout = self.jouer(['L’action se prescrit par cinq ans.'], question='quel délai ?', reponse=True)
        self.assertTrue(tout.startswith(F.ABSENCE))

    def test_courriel_au_client(self):
        self.assertTrue(F.pour_le_client('Écris au client pour l’informer'))
        self.assertFalse(F.pour_le_client('Écris à la partie adverse au sujet de mon client'))


class Recherche(unittest.TestCase):
    """La question d'un avocat raconte des faits ; la loi, elle, ne connaît ni la date du prêt ni son montant."""

    def test_les_faits_ne_cherchent_pas(self):
        t = D.sans_les_faits('Notre client a prêté 8 000 euros en 2019, remboursement prévu le 15 mars 2021. L’article 24 de la loi du 6 juillet 1989 s’applique-t-il au bout de deux mois ?')
        for x in ('8 000', '2019', '15 mars', '2021'):
            self.assertNotIn(x, t)
        self.assertIn('article 24', t)
        self.assertIn('deux mois', t)

    def test_la_regle_reformulee_et_les_articles_avances(self):
        modele = types.SimpleNamespace(complete=lambda *a, **k: '{"recherche":"délai de prescription","articles":[{"texte":"Code civil","article":"2224"},{"texte":"","article":"1"}]}')
        p = D.proposer(modele, 'Peut-il encore agir ?')
        self.assertEqual((p.recherche, list(p)), ('délai de prescription', [('Code civil', '2224')]))
        muet = D.proposer(types.SimpleNamespace(complete=lambda *a, **k: 'je ne sais pas'), 'x')
        self.assertEqual((muet.recherche, list(muet)), ('', []))

    def test_l_ia_de_la_discussion_reformule_meme_quand_muse_repond(self):
        from agent import ia_travaux134 as T
        muse = types.SimpleNamespace(cfg={'model': 'muse-glimmer-1.5:30b', 'url': 'http://127.0.0.1:11434'}, complete=None)
        for base, change in (({'model': 'gemma4:26b', 'url': 'http://127.0.0.1:11434'}, True), ({'model': 'gemma4:26b', 'url': 'http://autre:11434'}, False),
                             ({'model': 'muse-glimmer-1.5:30b', 'url': 'http://127.0.0.1:11434'}, False)):
            with patch('agent.model.routed_config', return_value=base), patch('agent.model.Model', side_effect=lambda c: types.SimpleNamespace(cfg=c)):
                self.assertEqual(T.proposeur({}, muse) is not muse, change, base)
        gemma = types.SimpleNamespace(cfg={'model': 'gemma4:26b'})
        self.assertIs(T.proposeur({}, gemma), gemma)


class ComptesRendus(unittest.TestCase):
    DONNEES = {'delais': [{'dossier': 'MARTIN', 'objet': 'Délai d’appel', 'date': '2027-01-12'}], 'actualites': [{'titre': 'Le délai de prescription des vices cachés précisé'}]}

    def test_ce_que_disent_les_donnees_reste_la_regle_ajoutee_part(self):
        with tempfile.TemporaryDirectory() as d:
            t = F.interne(Bureau(d), '## Délais\n- Délai d’appel, dossier MARTIN : 12/01/2027.\n- L’appel doit être formé dans le délai d’un mois à compter de la signification.\n'
                                     '## Actualité\n- Le délai de prescription des vices cachés précisé.', self.DONNEES)
        self.assertIn('MARTIN : 12/01/2027', t)
        self.assertIn('vices cachés précisé', t)
        self.assertNotIn('un mois', t)
        self.assertIn('Points de droit laissés ouverts', t)

    def test_rien_a_retirer_texte_identique(self):
        with tempfile.TemporaryDirectory() as d:
            t = '# Bilan\n\n- Courrier envoyé : relance (MARTIN)\n'
            self.assertEqual(F.interne(Bureau(d), t, self.DONNEES), t)


class OutilDuCabinet(unittest.TestCase):
    """Une IA autorisée (Claude, Open WebUI…) lit les codes du poste sans clé, par l'outil juridique existant."""

    def lire(self, question, outil):
        from agent import outils56121_metier as O
        with patch('agent.droit135.etat_du_corpus', return_value={'searchable': bool(outil), 'imported_at': '2026-12-29T10:00:00', 'data_date': '2026-12-28'}), patch('agent.droit135.outil', outil):
            return O._codes_du_poste(types.SimpleNamespace(c={}), question)

    def test_article_nomme_lu_en_entier_avec_ses_renvois(self):
        appels = []

        def outil(c, nom, args):
            appels.append(nom)
            return {'id': 'LEGIARTI1', 'article': '1648', 'text': 'L’action résultant des vices rédhibitoires…'} if nom == 'get_article' else {'results': [{'relation': 'renvoi', 'article': '1641'}]}
        r = self.lire('article 1648 du code civil', outil)
        self.assertEqual((r['resultat'][0]['article'], r['resultat'][0]['related'][0]['article'], appels), ('1648', '1641', ['get_article', 'related_provisions']))
        self.assertIn('2026-12-28', r['limites'][0])

    def test_question_puis_lecture_entiere(self):
        r = self.lire('délai de la garantie des vices cachés', lambda c, nom, args: {'results': [{'id': 'LEGIARTI1'}]} if nom == 'search_law' else {'id': 'LEGIARTI1', 'text': 'entier', 'complete': True})
        self.assertTrue(r['resultat'][0]['complete'])

    def test_sans_copie_ou_sans_resultat_la_source_connectee_prend_la_suite(self):
        self.assertIsNone(self.lire('délai', None))
        self.assertIsNone(self.lire('délai', lambda c, nom, args: {'error': 'not_found'}))


class FileReelle(unittest.TestCase):
    """L'état du travail est lu dans la vraie file : un faux nom d'état avait laissé le bouton actif pendant l'installation (parcours P135c)."""

    def test_une_seule_installation_a_la_fois(self):
        import test_agent as fixtures
        from agent.common import Stop
        from agent.desk import Desk
        f = fixtures.EngineTests('test_observation_has_no_mail_write')
        f.setUp()
        self.addCleanup(f.doCleanups)
        desk = Desk(f.c)
        self.addCleanup(desk.db.close)
        self.assertFalse(K.en_cours(desk))
        K.lancer(desk, 'administrateur')
        self.assertTrue(K.en_cours(desk))
        self.assertIn('Installation en cours', K.html(desk, 'administrateur'))
        with self.assertRaisesRegex(Stop, 'import_legi_deja_en_cours'):
            K.lancer(desk, 'administrateur')


if __name__ == '__main__':
    unittest.main()
