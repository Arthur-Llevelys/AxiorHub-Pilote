"""5.6.134 (ALRE-6) : ColBERT. Le modèle réel n'est pas nécessaire : un faux moteur donne une empreinte par mot ; aucun réseau."""
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import random
import tempfile
import unittest
from unittest import mock

from agent import colbert134 as C, entiere134 as E, reglages134 as G
from agent.common import Stop
from test_v56134_alre import MID, DocumentIndex, Socle

NUMPY = importlib.util.find_spec('numpy') is not None
CLE = 'Le preneur renonce à donner congé à l’issue de la première période.'
REMPLI = ' '.join('Clause ordinaire numéro %d, écrite pour remplir la pièce.' % n for n in range(120))


class FauxMoteur:
    """Même forme que le vrai : une ligne de 128 nombres par mot ; deux mots identiques ont la même empreinte."""
    textes = 0

    def encoder(self, textes, question=False):
        import numpy as np
        FauxMoteur.textes += len(textes)
        sortie = []
        for t in textes:
            m = np.zeros((max(1, len(t.split())), C.DIMENSIONS), np.int8)
            for i, mot in enumerate(t.lower().split()):
                m[i, int(hashlib.sha256(mot.encode()).hexdigest(), 16) % C.DIMENSIONS] = 127
            sortie.append(m)
        return sortie


@unittest.skipUnless(NUMPY, 'numpy absent')
class Recherche(Socle):
    def setUp(self):
        super().setUp()
        self.i = DocumentIndex(self.desk.c['state_dir'], rag=self.desk.c['rag'])
        self.addCleanup(self.i.db.close)
        self.i.db.execute('DELETE FROM knowledge_chunks')
        for nom, texte in {'Bail.txt': REMPLI + ' ' + CLE + ' ' + REMPLI, 'Note.txt': 'Compte rendu du rendez-vous.', 'Retiree.txt': CLE}.items():
            self.poser(nom, texte)
        FauxMoteur.textes = 0
        p = mock.patch.object(C, 'moteur', lambda etat: FauxMoteur())
        p.start()
        self.addCleanup(p.stop)

    def poser(self, nom, texte, etag='v1'):
        self.i.put_source({'id': MID, 'path': '/D', 'name': 'Demo'}, '/D/' + nom, texte, etag, '2026-01-01', 'document', {})
        self.i.db.commit()

    def lignes(self, sql, *a):
        db = C._ouvrir_base(self.desk.c['state_dir'])
        try:
            return db.execute(sql, a).fetchall()
        finally:
            db.close()

    def test_la_phrase_arrive_avec_sa_piece_et_la_piece_retiree_reste_dehors(self):
        bilan = {}
        p = C.proches(self.i, MID, 'Le preneur renonce à donner congé', ecartees={'/D/Retiree.txt'}, bilan=bilan)
        self.assertEqual((p[0][0][2], p[0][2]), ('/D/Bail.txt', 'fenetre'))
        self.assertIn('renonce à donner congé', p[0][0][7])
        self.assertNotIn('/D/Retiree.txt', {g[0][2] for g in p})
        self.assertEqual(bilan['restants'], 0)
        self.assertNotIn('/D/Retiree.txt', {r[0] for r in self.lignes('SELECT DISTINCT source_id FROM mots134')})

    def test_aucun_texte_range_et_rien_n_est_recalcule(self):
        C.proches(self.i, MID, 'Une question')
        fait = FauxMoteur.textes
        C.proches(self.i, MID, 'Une question')
        self.assertLess(FauxMoteur.textes - fait, fait)          # la question et les vues seulement
        brut = (Path(self.desk.c['state_dir']) / C.DOSSIER / 'empreintes.sqlite3').read_bytes()
        self.assertNotIn('preneur'.encode(), brut)
        self.assertNotIn(b'Bail.txt', brut)

    def test_piece_remplacee_ou_retiree(self):
        C.proches(self.i, MID, 'Une question')
        avant = len(self.lignes('SELECT 1 FROM mots134'))
        sid = self.i.db.execute("SELECT source_id FROM knowledge_chunks WHERE path='/D/Bail.txt'").fetchone()[0]
        self.i.remove_knowledge(MID, sid)
        self.i.db.commit()
        self.assertLess(len(self.lignes('SELECT 1 FROM mots134')), avant)
        self.assertEqual(self.lignes('SELECT 1 FROM mots134 WHERE source_id=?', sid), [])
        self.poser('Note.txt', 'Le bailleur accepte la cession du fonds.', 'v2')
        self.assertIn('cession', C.proches(self.i, MID, 'la cession du fonds')[0][0][7])

    def test_temps_compte_puis_reprise(self):
        with mock.patch.object(C, 'SECONDES', 0):
            db = C._ouvrir_base(self.desk.c['state_dir'])
            lignes = self.i.db.execute('SELECT * FROM knowledge_chunks WHERE matter=?', (MID,)).fetchall()
            try:
                self.assertEqual(C.completer(self.i, MID, FauxMoteur(), db, lignes, secondes=-1), len(lignes))
                self.assertEqual(C.completer(self.i, MID, FauxMoteur(), db, lignes, secondes=60), 0)
            finally:
                db.close()

    def test_les_dossiers_anciens_sont_vides_au_dela_du_plafond(self):
        db = C._ouvrir_base(self.desk.c['state_dir'])
        try:
            for mid in ('ancien', 'recent'):
                db.execute('INSERT INTO mots134 VALUES (?,?,?,?,?,?,?,?)', (mid, 's', 0, 0, 9, C.VERSION, 'x', b'0' * 100))
            with mock.patch.object(C, 'PLAFOND', 150), mock.patch.object(C.time, 'time', side_effect=[1.0, 2.0]):
                C._alleger(db, 'ancien')
                C._alleger(db, 'recent')
            self.assertEqual([r[0] for r in db.execute('SELECT matter FROM mots134')], ['recent'])
        finally:
            db.close()

    def test_panne_ou_reference_precise(self):
        class Casse:
            def encoder(self, *a, **k):
                raise MemoryError
        bilan = {}
        with mock.patch.object(C, 'moteur', lambda etat: Casse()):
            self.assertEqual(C.proches(self.i, MID, 'Une question', bilan=bilan), [])
        self.assertEqual(bilan['panne'], 'MemoryError')
        with mock.patch.object(C, 'moteur', lambda etat: None):
            self.assertEqual(C.proches(self.i, MID, 'Une question'), [])

    def test_dans_la_recherche_complete(self):
        from agent import recherche5695 as R

        class Relit:
            cfg = {}

            def complete(self, messages, **k):
                import re
                n = [int(m[1]) for m in re.finditer(r'\[(\d+)\]([^\[]*)', messages[1]['content']) if 'renonce à donner' in m[2]]
                return json.dumps({'numeros': n, 'manque': [], 'elements': []})
        trace = {}
        plan = {'reformuler': False, 'relire': True, 'liste': False, 'tours': 1, 'lecteur': Relit(), 'lus': 40, 'trace': trace}
        gardes, _ = R._reunis(self.desk, self.i, MID, 'Le preneur renonce à donner congé', None, None, False, None, 10, None, None, None, relire=plan)
        self.assertGreater(trace['proches'], 0)
        self.assertIn('renonce à donner', gardes[0][0][7])
        with mock.patch.object(C, 'proches') as p:      # jugement du 29 décembre 2026 : jamais avec la lecture entière
            R._reunis(self.desk, self.i, MID, 'Le preneur renonce à donner congé', None, None, False, None, 10, None, None, None, relire={**plan, 'entieres': 3})
        self.assertFalse(p.called)


class Ecran(Socle):
    def test_seul_l_administrateur_installe_ou_retire(self):
        from agent import ecran_alre134 as A
        with mock.patch.object(C, 'installer') as i, mock.patch.object(C, 'retirer') as r:
            for geste in ('colbert_installer', 'colbert_retirer'):
                with self.assertRaisesRegex(Stop, 'role'):
                    A._geste(self.desk, 'claire', False, 'avocat', {'geste': geste}, {}, None)
            self.assertFalse(i.called or r.called)
            A._geste(self.desk, 'claire', True, 'administrateur', {'geste': 'colbert_installer'}, {}, None)
            i.assert_called_once()


class Comparer(unittest.TestCase):
    def test_sans_ajout_l_ia_n_est_pas_appelee(self):
        self.assertEqual(E.comparer(object(), 'q', ['a', 'b'], str, [], ()), ['a', 'b'])
        self.assertEqual(E.comparer(object(), 'q', [], str, ['x']), [])

    def test_les_modes_qui_relisent_seulement(self):
        self.assertFalse(G.QUESTION['relire'] or G.NIVEAUX['rapide']['relire'])


@unittest.skipUnless(NUMPY, 'numpy absent')
class Mots(unittest.TestCase):
    def test_decoupage(self):
        voc = {'<pad>': 0, '<eos>': 1, '<bos>': 2, '<unk>': 3, '<mask>': 4, '\u2581': 5, 'a': 6, 'b': 7, 'ab': 8, '\u2581ab': 9, 'ba': 10, **{'<0x%02X>' % i: 100 + i for i in range(256)}}
        d = {'model': {'vocab': voc, 'merges': [['b', 'a'], ['a', 'b'], ['\u2581', 'ab']]}, 'added_tokens': [{'id': 4, 'content': '<mask>'}, {'id': 50, 'content': '\n\n'}]}
        with tempfile.TemporaryDirectory() as t:
            s, c = Path(t) / 'tokenizer.json', Path(t) / C.MOTS
            s.write_text(json.dumps(d), encoding='utf-8')
            C.Decoupe.preparer(s, c)
            D = C.Decoupe(c)
            self.assertEqual(D.numeros('ab ab'), [9, 9])
            self.assertEqual(D.numeros('aba'), [5, 6, 10])                       # la fusion apprise d'abord passe d'abord
            self.assertEqual(D.numeros('é'), [5, 100 + 0xC3, 100 + 0xA9])        # lettre inconnue : ses octets
            self.assertEqual(D.numeros('a\n\nb'), [5, 6, 50, 5, 7])
            self.assertEqual(D.numeros('a <mask>'), [5, 6, 4])
            self.assertEqual(D.numeros(''), [])
            self.assertEqual([p.name for p in Path(t).glob('*.part*')], [])

    def test_tranches(self):
        t = 'mot ' * 900
        T = C.tranches(t)
        self.assertEqual((T[0][0], T[-1][1]), (0, len(t)))
        self.assertTrue(all(a[1] > b[0] for a, b in zip(T, T[1:])))
        for n, mot in [(n, 'phrase courte. ') for n in range(1100, 3000)] + [(n, 'x' * 400 + ' ') for n in range(1100, 3000, 7)]:      # ni trou, ni doublon, ni fin trop courte
            t = (mot * 300)[:n]
            T = C.tranches(t)
            self.assertEqual((T[0][0], T[-1][1]), (0, len(t)))
            self.assertTrue(all(x[1] >= y[0] and x[0] < y[0] for x, y in zip(T, T[1:])), (n, T))
            self.assertTrue(all(y - x >= C.TRANCHE - 1 for x, y in T), (n, T))
        self.assertEqual(C.tranches('   '), [])
        r = random.Random(3)
        for _ in range(4000):                              # textes au hasard, avec des « mots » très longs : jamais de doublon ni de trou
            t = ''.join(r.choice(['x', 'yy', ' ', '\n', 'mot ', 'z' * r.randint(1, 1900)]) for _ in range(r.randint(1, 60)))[:5000].strip()
            T = C.tranches(t)
            self.assertEqual(len({a for a, _ in T}), len(T))
            self.assertTrue(not T or (T[0][0], T[-1][1]) == (0, len(t)))
            self.assertTrue(all(x[1] >= y[0] and x[0] < y[0] for x, y in zip(T, T[1:])))


class Installation(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.d = t.name

    def petits(self, contenus):
        return mock.patch.object(C, 'FICHIERS', {n: (len(b), hashlib.sha256(b).hexdigest()) for n, b in contenus.items()})

    def test_fichier_verifie_puis_installe(self):
        bons = {'model_int8.onnx': b'modele', 'tokenizer.json': b'{}'}
        demandes = []

        def ouvrir(url, delai):
            demandes.append(url)
            return io.BytesIO(bons[url.rsplit('/', 1)[-1]])
        with self.petits(bons), mock.patch.object(C.Decoupe, 'preparer', staticmethod(lambda s, c: Path(c).write_bytes(b'x'))):
            self.assertFalse(C.installe(self.d))
            C.telecharger(self.d, ouvrir)
            self.assertTrue(C.installe(self.d))
        self.assertTrue(all(u.startswith('https://huggingface.co/lightonai/mLateOn/resolve/' + C.REVISION) for u in demandes))

    def test_fichier_altere_refuse_sans_reste(self):
        with self.petits({'model_int8.onnx': b'modele'}):
            for recu in (b'modelX', b'mod', b'modele et la suite'):
                with self.assertRaisesRegex(Stop, 'empreinte_incorrecte'):
                    C.telecharger(self.d, lambda u, t, r=recu: io.BytesIO(r))
        self.assertEqual(list((Path(self.d) / C.DOSSIER).iterdir()), [])

    def test_jamais_dans_une_sauvegarde(self):
        from agent import sauvegarde5688 as S
        self.assertIn(C.DOSSIER, S.EXCLUS_DOSSIERS)

    def test_sans_modele_rien_ne_change(self):
        self.assertIsNone(C.moteur(self.d))
        self.assertIsNone(C.moteur(''))
        C.oublier_piece(self.d, 'm', 's')
        self.assertFalse((Path(self.d) / C.DOSSIER).exists())


if __name__ == '__main__':
    unittest.main()
