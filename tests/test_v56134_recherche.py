"""5.6.134 : fenêtres rendues au-delà des vingt premières, et index toujours reconstructible. Données fictives, empreintes simulées."""
import math
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from agent import decoupe132 as D, passages133 as P
from agent.common import Stop
import test_v56132_reformule as T
from test_v56133_passages import Empreintes, Index, MID, expertise


def vers(note):
    """Vecteur de longueur 1 dont la proximité avec la question [1, 0] vaut ``note``."""
    return [note, math.sqrt(1 - note * note)]


class Composition(unittest.TestCase):
    """Un scan est moins proche en bloc : son bon passage, premier dans sa pièce, est loin dans le dossier."""

    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.executescript(P.SCHEMA)
        for n in range(200):
            self.poser('contrat', n, .9 - n / 1000)
        for n in range(30):
            self.poser('scan', n, .5 - abs(n - 7) / 100)

    def poser(self, piece, n, note, a=0, b=700):
        self.db.execute('INSERT INTO fenetres133(matter,source_id,model,version,chunk_no,debut,fin,vecteur) VALUES(?,?,?,?,?,?,?,?)',
                        (MID, piece, 'essai', P.VERSION, n, a, b, P.norme(vers(note)).tobytes()))

    def modele_embeddings(self):
        return 'essai'

    def rendre(self, vecteurs=((1.0, 0.0),), passages=()):
        return [x[1:3] for x in P.classer(self, MID, ['contrat', 'scan'], [list(v) for v in vecteurs], passages)]

    def test_les_vingt_premieres_restent_les_plus_proches(self):
        self.assertEqual(self.rendre()[:P.TETE], [('contrat', n) for n in range(P.TETE)])

    def test_la_meilleure_place_de_chaque_piece_est_rendue(self):
        out = self.rendre()
        self.assertIn(('scan', 7), out[:P.TETE + 8])                 # 201e du dossier entier
        self.assertEqual((len(out), len(set(out))), (P.PLACES, P.PLACES))

    def test_un_passage_trouve_par_ses_mots_est_rendu(self):
        self.assertNotIn(('contrat', 150), self.rendre())
        self.assertIn(('contrat', 150), self.rendre(passages=[('contrat', 150), ('inconnue', 3)]))

    def test_une_reformulation_malheureuse_n_efface_pas_la_question(self):
        self.poser('contrat', 900, .1)                              # très proche de la reformulation seulement
        self.assertIn(('contrat', 0), self.rendre(((1.0, 0.0), (0.0, 1.0), (0.0, 1.0)))[:P.PLACES])

    def test_une_piece_etrangere_se_compare_a_la_question_traduite(self):
        self.poser('scan', 99, -.9)                                 # loin de la question en français, tout près de sa traduction
        q, traduite = [[1.0, 0.0]], vers(-.9)
        sans = [x[1:3] for x in P.classer(self, MID, ['contrat', 'scan'], q)]
        avec = [x[1:3] for x in P.classer(self, MID, ['contrat', 'scan'], q, (), [(traduite, {'scan'})])]
        self.assertNotIn(('scan', 99), sans)
        self.assertIn(('scan', 99), avec[:P.TETE + 6])
        self.assertEqual(sans[:P.TETE], avec[:P.TETE])

    def test_jamais_deux_fenetres_qui_se_recouvrent(self):
        self.poser('contrat', 0, .899, 450, 1150)
        out = P.classer(self, MID, ['contrat', 'scan'], [[1.0, 0.0]])
        self.assertEqual([x[3] for x in out if x[1:3] == ('contrat', 0)], [0])


class Assemblage(unittest.TestCase):
    """Beaucoup de courriers courts ne repoussent plus les bons passages des longues pièces ; aucun n'est retiré."""

    def ligne(self, piece, n=0):
        return (MID, piece, piece, 'v1', '', 'document', n, 'texte', '{}')

    def test_les_pieces_courtes_alternent_apres_les_premieres_places(self):
        gardes = [(self.ligne('longue' if n % 5 == 0 else 'courte-%d' % n), 1 - n / 100, 'index') for n in range(40)]
        fenetres = [self.ligne('longue', n) for n in range(60)]
        out = P._meler(gardes, fenetres, {'longue'})
        noms = [x[0][1] for x in out]
        self.assertEqual(noms[:P.MELEES], [g[0][1] for g in gardes[:P.MELEES]])                 # premières places : comme avant
        self.assertEqual([n for n in noms if n != 'longue'], [g[0][1] for g in gardes if g[0][1] != 'longue'])   # toutes, dans leur ordre
        self.assertEqual([x[0][6] for x in out if x[0][1] == 'longue'], list(range(60)))
        self.assertGreaterEqual(noms[:40].count('longue'), 24)                                  # 8 seulement avant
        notes = [x[1] for x in out]
        self.assertEqual(notes, sorted(notes, reverse=True))

    def test_peu_de_fenetres_ou_aucune_piece_courte(self):
        gardes = [(self.ligne('courte-%d' % n), 1.0, 'index') for n in range(15)] + [(self.ligne('longue'), .5, 'index')]
        self.assertEqual(len(P._meler(gardes, [self.ligne('longue', 1)], {'longue'})), 16)
        self.assertEqual(len(P._meler(gardes[-1:], [self.ligne('longue', n) for n in range(4)], {'longue'})), 4)


class Traduction(unittest.TestCase):
    """La question n'est traduite que par l'IA locale, pour les langues des longues pièces du dossier."""

    def setUp(self):
        T.R._MEMOIRE.clear()
        T.R._LENT.clear()
        p = patch.object(T.Model, '__init__', lambda self, cfg: setattr(self, 'cfg', cfg))
        p.start()
        self.addCleanup(p.stop)

    def test_traduite_une_fois_dans_les_langues_utiles(self):
        with patch.object(T.Model, 'complete', return_value='{"fi": "Kuka allekirjoitti?", "es": " ¿Quién  firmó? "}') as appel:
            attendu = {'es': '¿Quién firmó?', 'fi': 'Kuka allekirjoitti?'}
            for _ in range(2):
                self.assertEqual(T.R.traductions(T.modele(), T.Q, ['es', 'fi', 'es', 'xx']), attendu)
            self.assertEqual(T.R.traductions(T.modele(), T.Q, []), {})
        self.assertEqual(appel.call_count, 1)

    def test_ia_exterieure_panne_ou_arret(self):
        with patch.object(T.Model, 'complete') as appel:
            self.assertEqual(T.R.traductions(T.modele(provider_type='openai_local', url='https://exemple.test'), T.Q, ['es']), {})
        appel.assert_not_called()
        for effet in (Stop('ia_indisponible'), ValueError('x')):
            with patch.object(T.Model, 'complete', side_effect=effet):
                self.assertEqual(T.R.traductions(T.modele(), T.Q, ['es']), {})
        from agent.arret5643 import STOP_CODES
        with patch.object(T.Model, 'complete', side_effect=Stop(sorted(STOP_CODES)[0])):
            self.assertRaises(Stop, T.R.traductions, T.modele(), T.Q, ['es'])

    def test_langue_des_longues_pieces(self):
        i = Reconstruire.index(self)
        i.put_source(MID, '/Dossiers/DEMO/Informe.pdf', 'El perito comprobó que la avería se debe a una pieza que no fue cambiada por el taller en la fecha prevista. ' * 400, 'v1', '2026-10-01')
        i.put_source(MID, '/Dossiers/DEMO/Expertise.pdf', expertise(40, 27), 'v1', '2026-10-01')
        i.put_source(MID, '/Dossiers/DEMO/Carta.txt', 'El cliente ha pagado.', 'v1', '2026-10-01')
        self.assertEqual(sorted(P.langues(i, MID).values()), ['es', 'fr'])


class Reconstruire(unittest.TestCase):
    """L'index n'est jamais la source de vérité : refait depuis les pièces, il rend la même chose."""

    def index(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        i = Index(d.name, rag={'enabled': True})
        self.addCleanup(i.db.close)
        i._embedder = Empreintes()
        return i

    def remplir(self, i, sens=1):
        pieces = [('Expertise.pdf', expertise(40, 27)), ('Conclusions.docx', expertise(36, 9)), ('Lettre.txt', 'Le garage est fermé depuis mars.')]
        for nom, texte in pieces[::sens]:
            i.put_source(MID, '/Dossiers/DEMO/' + nom, texte, 'v1', '2026-10-01')
        while i.ensure_embeddings(MID, 200)['pending']:
            pass
        self.assertEqual(P.completer(i, MID)['restantes'], 0)

    def contenu(self, i):
        return {t: sorted(map(repr, i.db.execute('SELECT %s FROM %s WHERE matter=?' % (c, t), (MID,)))) for t, c in (
            ('knowledge_chunks', 'source_id,chunk_no,text'), ('fenetres133', 'source_id,model,version,chunk_no,debut,fin,vecteur'))}

    def test_index_refait_a_l_identique(self):
        a, b = self.index(), self.index()
        self.remplir(a)
        self.remplir(b, -1)                                          # autre ordre d'arrivée
        self.assertTrue(self.contenu(a)['fenetres133'])
        self.assertEqual(self.contenu(a), self.contenu(b))

    def test_un_autre_modele_ou_une_autre_version_ne_se_melange_pas(self):
        i = self.index()
        self.remplir(i)
        q = i._embedder.embed_query('fuite humidité')
        sources = [r[0] for r in i.db.execute('SELECT DISTINCT source_id FROM fenetres133')]
        self.assertTrue(P.classer(i, MID, sources, [q]))
        i.modele_embeddings = lambda: 'autre'
        self.assertEqual(P.classer(i, MID, sources, [q]), [])        # anciennes empreintes jamais comparées aux nouvelles
        self.assertTrue(D.VERSION and P.VERSION)


if __name__ == '__main__':
    unittest.main()
