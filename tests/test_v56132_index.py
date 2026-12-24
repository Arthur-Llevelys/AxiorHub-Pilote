"""5.6.132, lots RE et IX : découpage par parties, pages, formes voisines des mots, mise à jour progressive de l'index, scans à demi lisibles. Données fictives, aucun réseau."""
import json
import re
import tempfile
import unittest
from unittest.mock import patch

from agent import decoupe132 as D, documents, etatdoc56117
from agent.common import Stop
from agent.index import DocumentIndex

PARAGRAPHE = 'La société ZORVAL expose que les travaux ont été livrés avec retard et que les réserves n’ont pas été levées malgré plusieurs relances écrites. '


def jugement():
    return ('[Page 1]\nTRIBUNAL FICTIF DE VILLENEUVE\nEXPOSÉ DU LITIGE\n' + PARAGRAPHE * 30 + '\n[Page 2]\nMOTIFS DE LA DÉCISION\n' + PARAGRAPHE * 30
            + '\n[Page 3]\nPAR CES MOTIFS\nCondamne la société KERVILAC à payer la somme de 4 321,50 euros avec intérêts au taux légal.\n')


class Index(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.addCleanup(self.d.cleanup)
        self.i = DocumentIndex(self.d.name, rag={'enabled': False})
        self.addCleanup(self.i.db.close)

    def ranger(self, sid, texte, chemin=None, mid='DOS-001'):
        chemin = chemin or '/Dossiers/DEMO/%s.pdf' % sid
        self.i.db.execute('INSERT OR REPLACE INTO docs VALUES(?,?,?,?,?,?)', (mid, chemin, 'v1', '2026-10-01', texte, ''))
        self.i.db.commit()
        return self.i.put_source(mid, chemin, texte, 'v1', '2026-10-01')[0]


class Decoupage(Index):
    def test_rien_n_est_perdu_et_chaque_passage_a_sa_page_et_sa_partie(self):
        texte = jugement()
        passages = D.decouper(texte)
        fin = 0
        for p in passages:
            self.assertEqual(texte[p['debut']:p['fin']].strip(), p['texte'].strip())
            self.assertEqual(re.sub(r'\[Page \d+\]', '', texte[fin:p['debut']]).strip(), '')          # aucun trou entre deux passages
            fin = max(fin, p['fin'])
        self.assertGreaterEqual(fin, len(texte.rstrip()))
        dernier = passages[-1]
        self.assertEqual((dernier['page_fin'], 'PAR CES MOTIFS' in dernier['partie']), (3, True))

    def test_texte_sans_titre_ni_page(self):
        self.assertEqual([p['texte'] for p in D.decouper('Un mot.')], ['Un mot.'])
        self.assertEqual(D.decouper(''), [])
        self.assertIsNone(D.decouper('Un mot.')[0]['page'])

    def test_formes_voisines_dans_les_cinq_langues(self):
        for a, b, langue in (('résiliation', 'résilié', 'fr'), ('payments', 'payment', 'en'), ('Kündigungen', 'Kündigung', 'de'), ('contratos', 'contrato', 'es'), ('sopimuksen', 'sopimus', 'fi')):
            self.assertEqual(D.racines(a, langue), D.racines(b, langue), (a, b))
        self.assertNotEqual(D.racines('société', 'fr'), D.racines('social', 'fr'))

    def test_question_posee_avec_un_autre_mot(self):
        self.ranger('bail', '[Page 1]\n' + 'Le preneur versera chaque mois un loyer de 850 euros au bailleur. ' * 3)
        self.ranger('autre', '[Page 1]\n' + 'Le plombier a remplacé un robinet dans la cuisine du premier étage. ' * 3)
        lignes = self.i.ranked_chunks('DOS-001', ['Quel est le montant du loyer dû par le locataire ?'], limit=2)[0]
        self.assertIn('850 euros', str(lignes[0]))

    def test_nombre_mal_lu_sur_un_scan(self):
        from agent.lecture132 import exact, identifiant
        from agent.references132 import chiffres
        self.assertEqual(chiffres('facture F2O26-O31, 9 l57 euros'), 'facture F2026-031, 9 157 euros')
        for intact in ('Il a lu le lot II', 'article L. 1242-1', 'Ollivier', 'lol', '12O rue', 'A4bis'):
            self.assertEqual(chiffres(intact), intact if intact != '12O rue' else '120 rue')
        self.ranger('scan', '[Page 1]\nTexte de la facture F2O26-O31 du cabinet fictif.')
        self.ranger('autre', '[Page 1]\nTexte de la facture F2026-037 du cabinet fictif.')
        premier = D.chercher(self.i.db, 'DOS-001', 'facture F2026-031')[0]
        self.assertIn('scan', self.i.db.execute('SELECT path FROM knowledge_chunks WHERE matter=? AND source_id=? AND chunk_no=?', premier).fetchone()[0])
        voulu = identifiant('solde de la facture F2026-031')
        self.assertTrue(exact(voulu, 'Facture F2O26-O31'))
        self.assertFalse(exact(voulu, 'Facture F2O26-O37'))
        self.assertFalse(exact(voulu, 'Facture F2026-031 et facture F2026-037'))

    def test_retrait_d_une_piece_retire_ses_racines(self):
        sid = self.ranger('p1', jugement())
        self.assertTrue(D.chercher(self.i.db, 'DOS-001', 'intérêts au taux légal'))
        self.i.remove_knowledge('DOS-001', sid)
        self.assertEqual(D.chercher(self.i.db, 'DOS-001', 'intérêts au taux légal'), [])

    def test_un_dossier_ne_voit_jamais_l_autre(self):
        self.ranger('p1', jugement())
        self.ranger('p2', jugement(), mid='DOS-002')
        self.assertEqual({r[0] for r in D.chercher(self.i.db, 'DOS-001', 'intérêts au taux légal')}, {'DOS-001'})


class MiseAJour(Index):
    def anciens(self, n):
        """Index d'une version précédente : passages présents, aucun découpage 5.6.132."""
        for k in range(n):
            self.ranger('p%d' % k, jugement())
        self.i.db.execute('DELETE FROM racines132')
        self.i.db.execute('DELETE FROM decoupe132')
        self.i.db.execute("UPDATE knowledge_chunks SET meta='{}', indexed_at='2026-01-01T00:00:00+00:00'")
        self.i.db.commit()

    def test_par_petites_quantites_puis_termine(self):
        self.anciens(5)
        self.assertEqual(D.avancement(self.i.db, 'DOS-001'), (0, 5))
        self.assertEqual(D.refaire(self.i, 'DOS-001', budget=2)['restantes'], 3)
        self.assertEqual(D.avancement(self.i.db, 'DOS-001'), (2, 5))
        D.refaire(self.i, 'DOS-001')
        self.assertEqual(D.refaire(self.i, 'DOS-001'), {'refaites': 0, 'restantes': 0, 'erreur': ''})
        meta = json.loads(self.i.db.execute("SELECT meta FROM knowledge_chunks WHERE path LIKE '%p0.pdf' ORDER BY chunk_no DESC").fetchone()[0])
        self.assertEqual(meta['page_fin'], 3)

    def test_la_date_d_indexation_ne_bouge_pas(self):
        """Sinon le dossier entier serait réanalysé après la mise à jour."""
        self.anciens(1)
        D.refaire(self.i, 'DOS-001')
        self.assertEqual([r[0] for r in self.i.db.execute('SELECT DISTINCT indexed_at FROM knowledge_chunks')], ['2026-01-01T00:00:00+00:00'])

    def test_calcul_local_occupe_l_ancien_index_reste(self):
        self.anciens(1)
        avant = self.i.db.execute('SELECT COUNT(*) FROM knowledge_chunks').fetchone()[0]
        with patch.object(self.i, 'ecrire132', side_effect=Stop('modele_occupe')):
            r = D.refaire(self.i, 'DOS-001')
        self.assertEqual((r['refaites'], r['restantes'], r['erreur']), (0, 1, 'modele_occupe'))
        self.assertEqual(self.i.db.execute('SELECT COUNT(*) FROM knowledge_chunks').fetchone()[0], avant)


class Scans(unittest.TestCase):
    """Une page illisible ne fait plus perdre tout le document."""
    def lire(self, lectures, blanche=False):
        appels = []

        def rendre(args, timeout=90):
            appels.append(args)
            return ''
        with patch.object(documents, 'command', side_effect=rendre), patch.object(documents, 'ocr', side_effect=lectures), patch.object(documents, '_blanche', return_value=blanche):
            return documents.lire_page_scannee('piece.pdf', 4, tempfile.gettempdir()), appels

    def test_page_lue_du_premier_coup(self):
        (texte, motif), appels = self.lire(['Bonjour'])
        self.assertEqual((texte, motif, len(appels)), ('Bonjour', '', 1))

    def test_page_relue_plus_grande(self):
        (texte, motif), appels = self.lire([Stop('ocr_qualite_insuffisante'), 'Bonjour'])
        self.assertEqual((texte, motif, len(appels)), ('Bonjour', '', 2))
        self.assertIn('-gray', appels[1])

    def test_page_illisible_signalee_jamais_devinee(self):
        (texte, motif), _ = self.lire([Stop('ocr_qualite_insuffisante')] * 2)
        self.assertEqual((texte, motif), (documents.PAGE_ILLISIBLE, 'ocr_qualite_insuffisante'))

    def test_page_blanche_distincte(self):
        (texte, motif), _ = self.lire([Stop('ocr_sans_texte_reconnu')], blanche=True)
        self.assertEqual((texte, motif), (documents.PAGE_BLANCHE, 'page_blanche'))

    def test_outil_en_panne_ne_passe_pas_pour_une_page_illisible(self):
        with self.assertRaises(Stop):
            self.lire([Stop('extracteur_absent_ou_delai_depasse')])

    def test_etat_du_document(self):
        plein = 'Texte ordinaire de la page, assez long pour compter comme lu.'
        for page, attendu in ((documents.PAGE_BLANCHE, 'indexe'), (documents.PAGE_ILLISIBLE, 'lecture_partielle')):
            texte = '[Page 1]\n%s\n[Page 2]\n%s' % (plein, page)
            vides = [n for n, t in etatdoc56117.pages(texte) if len(t.strip()) < 30 and t.strip() != documents.PAGE_BLANCHE]
            self.assertEqual(bool(vides), attendu != 'indexe')

    def test_points_sombres(self):
        with tempfile.TemporaryDirectory() as d:
            for noirs, blanche in ((0, True), (50, False)):
                def rendre(args, timeout=90, n=noirs):
                    open(args[-1] + '.pgm', 'wb').write(b'P5\n100 100\n255\n' + b'\x00' * n + b'\xff' * (10000 - n))
                    return ''
                with patch.object(documents, 'command', side_effect=rendre):
                    self.assertEqual(documents._blanche('p.pdf', 1, d), blanche)



class SensDesMots(unittest.TestCase):
    def test_consigne_devant_la_question_seulement(self):
        from agent import rag
        envois = []

        class Faux(rag.Embedder):
            def __init__(self, modele):
                self.model, self.query_timeout, self.http = modele, 8, type('H', (), {'timeout': 1})()

            def embed(self, textes):
                envois.append(textes[0])
                return [[1.0] * 8]
        Faux('qwen3-embedding:0.6b').embed_query('Quand le bail finit-il ?')
        Faux('bge-m3').embed_query('Quand le bail finit-il ?')
        self.assertTrue(envois[0].startswith('Instruct: ') and envois[0].endswith('Query:Quand le bail finit-il ?'))
        self.assertEqual(envois[1], 'Quand le bail finit-il ?')

    def test_passage_proche_par_le_sens_non_penalise(self):
        from agent.index import fuse, rerank
        ligne = lambda n, t: ('DOS', 's%d' % n, '/p%d.pdf' % n, 'e', '2026-01-01', 'document', 0, t, '{}', '')   # noqa: E731
        rows = {('s%d' % n, 0): ligne(n, t) for n, t in enumerate(('le locataire quitte les lieux', 'bail bail commercial fin', 'autre bail'))}
        cles = list(rows)
        mots = fuse([cles[1], cles[2]], [])
        self.assertEqual(rerank(rows, mots, ['bail', 'fin'], 3)[0][0][1], 's1')
        sens = fuse([cles[1], cles[2]], [cles[0]])
        self.assertEqual(rerank(rows, sens, ['bail', 'fin'], 3, proches=[cles[0]])[0][0][1], 's0')


if __name__ == '__main__':
    unittest.main()
