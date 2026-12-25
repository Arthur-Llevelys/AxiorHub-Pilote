"""5.6.133 (lot RAG) : le bon passage d'une longue pièce. Données fictives, empreintes simulées, aucun réseau."""
import json
import re
import tempfile
import unittest

from agent import passages133 as P, rag, recherche5695 as R
from agent.common import Stop, fold
from agent.index import DocumentIndex

MID = 'DOS-001'
THEMES = {'eau': ('infiltration', 'humidite', 'eau', 'fuite', 'etancheite'), 'argent': ('devis', 'euros', 'cout', 'montant', 'chiffrage'),
          'garage': ('garage', 'voiture', 'stationnement', 'parking'), 'jardin': ('jardin', 'arbre', 'haie', 'pelouse')}
REMPLI = 'Les parties ont été convoquées aux opérations et ont remis leurs observations écrites dans les délais fixés par la mission. '


class Http:
    timeout = 180


class Empreintes:
    """Empreinte simulée : une dimension par thème ; deux textes du même thème se ressemblent même sans mot commun."""
    model, query_timeout = 'essai', 8

    def __init__(self):
        self.http, self.appels, self.panne = Http(), 0, None

    def embed(self, textes):
        self.appels += 1
        if self.panne is not None and self.appels > self.panne:
            raise Stop('ollama_absent')
        out = []
        for t in textes:
            mots = re.findall(r'[a-z]+', fold(t))
            out.append([0.05] + [sum(mots.count(m) for m in v) / (len(mots) or 1) * 40 for v in THEMES.values()] + [0.0] * 4)
        return out

    def embed_query(self, texte):
        return self.embed([texte])[0]


class Index(DocumentIndex):
    def _semantique(self):
        return bool(self.rag.get('enabled'))

    def modele_embeddings(self):
        return 'essai'


class Bureau:
    c = {}


def expertise(pages=40, au=27):
    corps = []
    for n in range(1, pages + 1):
        texte = REMPLI * 14
        if n == au:
            texte = REMPLI * 6 + 'Une fuite de la conduite explique l’humidité relevée au plafond de la cave. ' + REMPLI * 6
        if n == 5:
            texte = REMPLI * 5 + 'Le devis retenu pour la réfection s’élève à 4 321 euros. ' + REMPLI * 5
        corps.append('[Page %d]\n%s' % (n, texte))
    return '\n'.join(corps)


class Base(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.i = Index(d.name, rag={'enabled': True})
        self.addCleanup(self.i.db.close)
        self.e = self.i._embedder = Empreintes()

    def ranger(self, nom, texte, etag='v1', mid=MID):
        return self.i.put_source(mid, '/Dossiers/DEMO/' + nom, texte, etag, '2026-10-01')[0]

    def prets(self):
        while self.i.ensure_embeddings(MID, 200)['pending']:
            pass
        return P.completer(self.i, MID, 60)

    def lignes(self, question, limite=10):
        return P.approfondir(self.i, MID, [(r, s, 'index') for r, s in self.i.ranked_chunks(MID, [question], limit=limite)[0]], question)


class Fenetres(Base):
    def test_elles_couvrent_tout_le_passage(self):
        for texte in ('', 'Un mot.', REMPLI * 3, REMPLI * 30, 'x' * 5000):
            couvert = 0
            for a, b in P.fenetres(texte):
                self.assertLessEqual(a, max(couvert, 0))
                self.assertLess(a, b)
                couvert = b
            self.assertGreaterEqual(couvert, len(texte.rstrip()))

    def test_montrer_garde_la_fenetre_et_coupe_aux_phrases(self):
        texte = REMPLI * 20
        a, b = P.montrer(texte, 700, 1300)
        self.assertTrue(a <= 700 and b >= 1300 and b - a <= P.MONTRE)
        self.assertTrue(texte[a:].startswith('Les parties'))
        self.assertTrue(texte[:b].rstrip().endswith('.'))
        self.assertEqual(P.montrer('court', 0, 5), (0, 5))


class Recherche(Base):
    def test_le_passage_enfoui_sort_en_tete_avec_sa_page(self):
        self.ranger('Expertise.pdf', expertise())
        self.ranger('Courrier.pdf', 'Le client rappelle son rendez-vous de mardi. ' * 4)
        self.prets()
        ligne, _, provenance = self.lignes('D’où vient l’infiltration ?')[0]
        meta = json.loads(ligne[8])
        self.assertEqual((provenance, meta['page_fin'] >= 27 >= meta['page']), ('fenetre', True))
        self.assertIn('fuite de la conduite', ligne[7])
        entier = self.i.db.execute('SELECT text FROM knowledge_chunks WHERE source_id=? AND chunk_no=?', (ligne[1], ligne[6])).fetchone()[0]
        self.assertIn(ligne[7], entier)                       # extrait exact du passage indexé : la citation se relit
        self.assertLessEqual(len(ligne[7]), P.MONTRE)

    def test_service_affiche_la_fenetre_sans_la_recouper(self):
        self.ranger('Expertise.pdf', expertise())
        self.prets()
        from unittest.mock import patch
        with patch.object(R, 'dossiers_masques', return_value=set()), patch.object(R, 'pieces_ecartees', return_value=set()), \
                patch.object(R, 'cle_recherche', return_value=None):
            vus, _ = R.chercher(Bureau(), MID, 'D’où vient l’infiltration ?', index=self.i, memoire=False)
            self.assertIn('fuite de la conduite', vus[0]['extrait'])
            self.assertEqual(vus[0]['page'], json.loads(self.lignes('D’où vient l’infiltration ?')[0][0][8])['page'])
            joints, _ = R.classeur(Bureau())(self.i, {'id': MID}, ['D’où vient l’infiltration ?'])
            self.assertIn('fuite de la conduite', joints[0][0][7])
        with patch.object(R, 'dossiers_masques', return_value={MID}):
            self.assertEqual(R.chercher(Bureau(), MID, 'infiltration', index=self.i), ([], {'refus': 'dossier_reserve'}))
        with patch.object(R, 'dossiers_masques', return_value=set()), patch.object(R, 'cle_recherche', return_value=None), \
                patch.object(R, 'pieces_ecartees', return_value={'/Dossiers/DEMO/Expertise.pdf'}):
            self.assertEqual(R.chercher(Bureau(), MID, 'infiltration', index=self.i, memoire=False)[0], [])

    def test_une_piece_courte_garde_sa_place(self):
        self.ranger('Expertise.pdf', expertise())
        self.ranger('Garage.pdf', 'La voiture occupe le garage et empêche le stationnement. ' * 3)
        self.prets()
        lignes = self.lignes('Qui occupe le parking ?')
        self.assertTrue(lignes[0][0][2].endswith('Garage.pdf'))
        self.assertEqual(lignes[0][2], 'index')

    def test_sans_fenetre_ou_sans_moteur_rien_ne_change(self):
        self.ranger('Expertise.pdf', expertise())
        while self.i.ensure_embeddings(MID, 200)['pending']:
            pass
        avant = [(r, s, 'index') for r, s in self.i.ranked_chunks(MID, ['infiltration'], limit=5)[0]]
        self.assertIs(P.approfondir(self.i, MID, avant, 'D’où vient l’infiltration ?'), avant)
        P.completer(self.i, MID, 60)
        self.e.panne = self.e.appels
        self.assertIs(P.approfondir(self.i, MID, avant, 'D’où vient l’infiltration ?'), avant)
        self.i.rag = {'enabled': False}
        self.assertIs(P.approfondir(self.i, MID, avant, 'D’où vient l’infiltration ?'), avant)
        self.assertEqual(P.approfondir(self.i, MID, [], 'infiltration'), [])

    def test_une_reference_exacte_reste_cherchee_par_ses_mots(self):
        self.ranger('Expertise.pdf', expertise())
        self.prets()
        avant = [(r, s, 'index') for r, s in self.i.ranked_chunks(MID, ['facture F-2026-0412'], limit=5)[0]]
        self.assertIs(P.approfondir(self.i, MID, avant, 'Que dit la facture n° F-2026-0412 ?'), avant)


class Verifier(Base):
    """« Vérifier dans les pièces » : les passages proches par le sens, à part, relus mot pour mot."""

    def setUp(self):
        super().setUp()
        import sqlite3
        from types import SimpleNamespace
        from unittest.mock import patch
        from agent import pieces131
        self.P = pieces131
        self.texte = expertise()
        self.i.db.execute('INSERT INTO docs VALUES(?,?,?,?,?,?)', (MID, '/Dossiers/DEMO/Expertise.pdf', 'v1', '2026-10-01', self.texte, ''))
        self.ranger('Expertise.pdf', self.texte)
        self.prets()
        self.desk = SimpleNamespace(c={'state_dir': str(self.i.state_dir), 'rag': {'enabled': True}}, db=sqlite3.connect(':memory:'))
        self.addCleanup(self.desk.db.close)
        self.addCleanup(patch.stopall)

        def index(state_dir, rag=None, ollama=None):
            i = Index(state_dir, rag=rag)
            i._embedder = self.e
            return i
        patch.object(pieces131, 'DocumentIndex', side_effect=index).start()
        patch.object(pieces131.dossiers, 'disponibles', return_value={MID: 'Démo'}).start()
        patch.object(pieces131.droits, 'masques', return_value=set()).start()
        patch.object(R, 'dossiers_masques', return_value=set()).start()
        patch.object(R, 'pieces_ecartees', return_value=set()).start()
        patch.object(R, 'cle_recherche', return_value=None).start()
        patch('agent.fiches132.modele_local', side_effect=Stop('modele_local_requis')).start()

    def test_trouve_avec_d_autres_mots_et_cite_la_piece(self):
        question = 'D’où vient l’infiltration ?'
        self.assertEqual(self.P.chercher(self.desk, 'cabinet', MID, question), [])
        vus = self.P.proches(self.desk, 'cabinet', MID, question)
        self.assertIn('fuite de la conduite', vus[0]['extrait'])
        self.assertTrue(1 <= len(vus) <= self.P.PROCHES)
        for c in vus:
            self.assertEqual(self.texte[c['debut']:c['fin']], c['extrait'])
            self.assertIn(c['page'], range(1, 41))
        self.assertNotIn(vus[0]['debut'], [c['debut'] for c in self.P.proches(self.desk, 'cabinet', MID, question, vus[:1])])

    def ecran(self, question, **cadre):
        return self.P.page(self.desk, 'cabinet', '', 'csrf', dict(faire='pieces131', affaire=MID, question=question, **cadre))[1]

    def test_ecran_trois_passages_puis_le_reste(self):
        from unittest.mock import patch
        import re
        bilan = {'etats': {'indexe': 1}, 'total': 1, 'exclus': 0, 'en_cours': False, 'decoupage': (1, 1), 'longues': (1, 1)}
        with patch('agent.lecture132.bilan', return_value=bilan):
            html = self.ecran('devis retenu pour la réfection')
            self.assertIn('Reprend vos mots', html)
            self.assertIn('01/10/2026', html)
            html = self.ecran('D’où vient l’infiltration ?')
            self.assertEqual(html.split('<summary>Voir plus')[0].count('<article>'), 3)
            self.assertIn('Aucun extrait ne reprend les mots de la question.', html)
            self.assertIn('Proche par le sens', html)
            self.desk.c['rag'] = {'enabled': False}
            html = self.ecran('subrogation impayée')
            self.assertIn('Je n’ai pas trouvé ce passage dans les pièces consultées.', html)
            self.assertIn('Toutes les pièces sont lues', html)
            for etats, attendu in (({'erreur': 1}, 'n’ont pas pu être lues'), ({'lecture_partielle': 1}, 'qu’en partie'), ({'recu': 1}, 'n’est pas terminée')):
                bilan['etats'] = etats
                self.assertIn(attendu, self.ecran('subrogation impayée'))
            bilan.update(etats={}, total=0)
            self.assertIn('Aucune pièce de ce dossier', self.ecran('subrogation impayée'))

    def test_montants_contraires_jamais_confondus(self):
        c = lambda nom, texte: {'document': nom, 'extrait': texte}   # noqa: E731
        m = lambda *x: [(a, b) for a, b, _ in self.P.montants([c(str(i), t) for i, t in enumerate(x)])]   # noqa: E731
        self.assertEqual(m('Le solde est de 9 157 € au total.', 'Le solde est de 9.157,00 euros au total.'), [])      # le même montant
        self.assertEqual(len(m('Le solde est de 9 157 €.', 'Le solde est de 9 400 €.')), 2)
        self.assertEqual(len(m('Le prix est de 900 euros.', 'Le prix est de 900 CHF.')), 2)                          # deux monnaies
        self.assertEqual({b for _, b in m('Le prix est de 900 euros HT.', 'Le prix est de 900 euros TTC.')}, {'ht', 'ttc'})
        self.assertEqual({b for _, b in m('Garantie de 900 euros par an.', 'Garantie de 900 euros par sinistre.')}, {'par an', 'par sinistre'})
        self.assertEqual(m('Une remise de 10 % est faite.', 'Une remise de 20 % est faite.'), [])

    def test_copier_le_passage_lu_avec_sa_reference(self):
        c = {'document': '/DOS/Pièces/contrat <1>.pdf', 'extrait': '« La garantie est\n de 900 € »', 'page': 3}
        self.assertEqual(self.P.citer(c, '2026-06-01'), '« La garantie est de 900 € » (contrat <1>.pdf, p. 3, version du 01/06/2026)')
        self.assertEqual(self.P.citer(dict(c, page=None)), '« La garantie est de 900 € » (contrat <1>.pdf)')
        from html import escape
        self.assertIn('contrat &lt;1&gt;.pdf', self.P._copier(escape, c, ''))

    def test_compteurs_ouverts_sur_les_pieces(self):
        from agent import lecture132 as L
        r = {'pieces': [('indexe', '/D/a.pdf', 'a.pdf', ''), ('erreur', '/D/<b>.pdf', '<b>.pdf', 'fichier protégé')]}
        html = L.pieces_par_etat(r, '', MID)
        self.assertLess(html.index('fichier protégé'), html.index('a.pdf</a></li>'))
        self.assertIn('&lt;b&gt;.pdf', html)
        self.assertEqual(L.pieces_par_etat({}, '', MID), '')

    def test_perimetre_piece_et_periode(self):
        autre = 'Le devis retenu pour la toiture est de 900 euros.'
        self.i.db.execute('INSERT INTO docs VALUES(?,?,?,?,?,?)', (MID, '/Dossiers/DEMO/Note toiture.pdf', 'v1', 'Thu, 05 Mar 2026 10:00:00 GMT', autre, ''))
        self.ranger('Note toiture.pdf', autre)
        self.i.db.commit()
        noms = lambda **k: {c['nom'] for c in self.P.chercher(self.desk, 'cabinet', MID, 'devis retenu', self.P.perimetre(k))}
        self.assertEqual(noms(), {'Expertise.pdf', 'Note toiture.pdf'})
        self.assertEqual(noms(piece='NOTE toit'), {'Note toiture.pdf'})
        self.assertEqual(noms(du='2026-06-01'), {'Expertise.pdf'})
        self.assertEqual(noms(au='2026-06-01'), {'Note toiture.pdf'})
        self.assertEqual(noms(piece='inexistante'), set())
        proches = self.P.proches(self.desk, 'cabinet', MID, 'Quel est le chiffrage ?', (), self.P.perimetre({'piece': 'expertise'}))
        self.assertEqual({c['nom'] for c in proches}, {'Expertise.pdf'})
        with self.assertRaises(Stop):
            self.P.perimetre({'du': 'hier'})

    def test_ni_reference_exacte_ni_dossier_ferme_ni_moteur_absent(self):
        self.assertEqual(self.P.proches(self.desk, 'cabinet', MID, 'Que dit la facture n° F-2026-0412 ?'), [])
        self.assertEqual(self.P.proches(self.desk, 'cabinet', MID, ''), [])
        with self.assertRaises(Stop):
            self.P.proches(self.desk, 'cabinet', 'AUTRE', 'infiltration du mur')
        self.desk.c['rag'] = {'enabled': False}
        self.assertEqual(self.P.proches(self.desk, 'cabinet', MID, 'D’où vient l’infiltration ?'), [])


class Calcul(Base):
    def compte(self):
        return self.i.db.execute('SELECT COUNT(*) FROM fenetres133').fetchone()[0]

    def test_seules_les_longues_pieces_sont_calculees_une_seule_fois(self):
        self.ranger('Courrier.pdf', REMPLI * 3)
        self.assertEqual((self.prets(), self.compte()), ({'faites': 0, 'restantes': 0, 'erreur': ''}, 0))
        self.ranger('Expertise.pdf', expertise())
        self.assertEqual(self.prets()['faites'], 1)
        self.assertGreater(self.compte(), 40)
        self.assertEqual(P.avancement(self.i, MID), (1, 1))
        appels = self.e.appels
        self.assertEqual((P.completer(self.i, MID)['faites'], self.e.appels), (0, appels))

    def test_une_coupure_ne_laisse_rien_a_moitie(self):
        self.ranger('Expertise.pdf', expertise())
        while self.i.ensure_embeddings(MID, 200)['pending']:
            pass
        self.e.panne = self.e.appels + 1
        r = P.completer(self.i, MID)
        self.assertEqual((r['faites'], r['restantes'], r['erreur'], self.compte()), (0, 1, 'ollama_absent', 0))
        self.e.panne = None
        self.assertEqual(P.completer(self.i, MID)['faites'], 1)

    def test_piece_remplacee_ou_retiree_ses_fenetres_partent_avec_elle(self):
        self.ranger('Expertise.pdf', expertise())
        self.prets()
        sid = self.ranger('Expertise.pdf', expertise(au=12), etag='v2')
        self.assertEqual((self.compte(), P.avancement(self.i, MID)), (0, (0, 1)))
        self.prets()
        meta = json.loads(self.lignes('D’où vient l’infiltration ?')[0][0][8])
        self.assertTrue(meta['page'] <= 12 <= meta['page_fin'])
        self.i.remove_knowledge(MID, sid)
        self.assertEqual(self.compte(), 0)

    def test_travail_de_fond_passages_puis_fenetres(self):
        self.ranger('Expertise.pdf', expertise())
        r = P.sens(self.i, MID)
        self.assertEqual((r['embeddings']['pending'], r['fenetres']['restantes']), (0, 0))
        self.assertGreater(r['embeddings']['created'], 24)     # plus d'un lot par travail
        self.ranger('Autre.pdf', expertise(au=3))
        self.assertNotIn('fenetres', P.sens(self.i, MID, secondes=0))   # délai écoulé : le travail suivant reprend

    def test_aucun_texte_ni_question_dans_la_table(self):
        self.ranger('Expertise.pdf', expertise())
        self.prets()
        self.lignes('Question très secrète')
        self.assertEqual([c[1] for c in self.i.db.execute('PRAGMA table_info(fenetres133)')],
                         ['matter', 'source_id', 'model', 'version', 'chunk_no', 'debut', 'fin', 'vecteur'])


class Empreinte(unittest.TestCase):
    def test_meme_ordre_que_l_ancienne_comparaison(self):
        a, b, c = [1.0, 2.0, 3.0], [2.0, 4.0, 6.1], [3.0, -1.0, 0.0]
        for x in (b, c):
            self.assertAlmostEqual(rag.ressemblance(rag.norme(a), rag.lire_vecteur(json.dumps(x))), rag.cosine(a, x), places=5)
        self.assertEqual(rag.ressemblance(rag.norme(a), rag.norme([1.0])), -1.0)
        self.assertEqual(list(rag.norme([0.0, 0.0])), [0.0, 0.0])


if __name__ == '__main__':
    unittest.main()
