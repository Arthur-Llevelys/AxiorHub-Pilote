"""5.6.130 : courriels envoyés dans l'atelier de rédaction, reprise après un arrêt brutal, sauvegarde. Données fictives (.test)."""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path, PurePosixPath
import sqlite3
import tempfile
import time
import unittest
from unittest.mock import patch

from agent import atelier129 as A, calcul129 as K, corpus129 as C, sauvegarde5688 as S, verrou130 as V
from agent.common import Stop, digest
from test_v56119_unsloth_serveur import Base

CORPS = 'Madame,\n\nVotre dossier avance normalement, variante %s.\n\nBien cordialement,\nMe Exemple\nhttps://cabinet.test'


def jour(n):
    return (datetime.now(timezone.utc) - timedelta(days=n)).isoformat()


class Courriels(Base):
    def setUp(self):
        super().setUp()
        self.desk.c['mail'] = {'username': 'cabinet@exemple.test', 'host': 'imap.exemple.test'}
        self.compte = digest('cabinet@exemple.test@imap.exemple.test')
        from agent.memory import SentMemory
        SentMemory(self.desk.c).db.close()          # schéma réel de la mémoire des envois

    def base(self):
        return sqlite3.connect(Path(self.desk.c['state_dir']) / 'sent-memory.sqlite3')

    def envoi(self, cle, dossier='D1', role='client', corps=None, projet='', age=1, compte=None):
        db = self.base()
        db.execute('INSERT INTO examples_v2 VALUES (?,?,?,?,?,?,?,?,?,?)',
                   (cle, dossier + '@' + digest('/' + dossier), '[]', jour(age), corps or CORPS % cle, projet, '{}', 'sent_example',
                    compte or self.compte, json.dumps([['x@client.test', role]]) if role else '[]'))
        db.commit()
        db.close()

    def oter(self, sql, *args):
        db = self.base()
        db.execute(sql, args)
        db.commit()
        db.close()

    def valider(self, ids=('D1',)):
        corpus, _ = C.fabrique(self.desk, ['courriels'], list(ids))
        return A.version(self.desk, 'a', A.sauvegarder(self.desk, 'a', dict(
            source=['courriels'], dossier=list(ids), accord='oui', garder=list(corpus), empreinte=C.empreinte(corpus))))

    def test_filtres(self):
        self.envoi('bon')
        self.envoi('confrere', role='confrere_adverse')
        self.envoi('sans-role', role='')
        self.envoi('vieux', age=120)
        self.envoi('autre-compte', compte='x')
        self.envoi('ecarte')
        self.envoi('autre-dossier', dossier='D2')
        self.oter("INSERT INTO excluded_examples VALUES('ecarte','','')")
        self.assertEqual(C.dossiers(self.desk), ['D1', 'D2'])
        corpus, _ = C.fabrique(self.desk, ['courriels'], ['D1'])
        self.assertEqual(len(corpus), 1)
        _, genre, (demande, reponse) = next(iter(corpus.values()))
        self.assertEqual(genre, 'courriels')
        self.assertIn('à un client', demande['content'])
        self.assertIn('variante bon', reponse['content'])
        for reste in ('Me Exemple', 'cabinet.test', 'x@client.test'):
            self.assertNotIn(reste, str(corpus))

    def test_projet_retouche(self):
        self.envoi('retouche', projet='Bonjour, projet initial du message.')
        demande = next(iter(C.fabrique(self.desk, ['courriels'], ['D1'])[0].values()))[2][0]['content']
        self.assertIn('projet initial du message', demande)

    def test_dossier_obligatoire_reserve_et_memoire_coupee(self):
        self.envoi('un')
        with self.assertRaisesRegex(Stop, 'dossiers'):
            C.fabrique(self.desk, ['courriels'], [])
        from agent.membres5650 import set_reserve
        d = self.valider()
        set_reserve(self.desk.c['state_dir'], 'D1', ['cabinet'])
        with self.assertRaisesRegex(Stop, 'dossiers'):
            C.fabrique(self.desk, ['courriels'], ['D1'])
        with self.assertRaises(Stop):
            A.revalider(self.desk, d)
        set_reserve(self.desk.c['state_dir'], 'D1', [])
        self.desk.setting('memoire5688:actif', False)
        with self.assertRaisesRegex(Stop, 'memoire'):
            C.fabrique(self.desk, ['courriels'], ['D1'])

    def test_nouvel_envoi_ne_bloque_pas_le_jeu_valide(self):
        self.envoi('un')
        self.envoi('deux')
        d = self.valider()
        self.envoi('trois')
        A.revalider(self.desk, d)

    def test_fin_de_conservation_toleree_mais_pas_un_oubli(self):
        self.envoi('un', age=89)
        self.envoi('deux')
        d = self.valider()
        fiche = K.lire(d / 'fiche.json')
        self.assertEqual(len(fiche['courriels']), 2)
        self.oter("DELETE FROM examples_v2 WHERE key='un'")
        with self.assertRaisesRegex(Stop, 'change'):       # disparu avant son terme : effacé à la main
            A.revalider(self.desk, d)
        for origine in fiche['courriels'].values():
            if origine[0] == 'un':
                origine[2] = jour(91)
        K.ecrire(d / 'fiche.json', fiche)
        A.revalider(self.desk, d)
        self.oter("INSERT INTO forgotten VALUES('un')")
        with self.assertRaisesRegex(Stop, 'change'):
            A.revalider(self.desk, d)

    def test_jeu_modifie_refuse(self):
        self.envoi('un')
        d = self.valider()
        with (d / 'train.jsonl').open('ab') as f:
            f.write(b'{}\n')
        with self.assertRaisesRegex(Stop, 'change'):
            A.revalider(self.desk, d)


class Reprise(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        self.d = self.root / ('a' * 24)
        self.d.mkdir()
        K.ecrire(self.d / 'etat.json', dict(phase='entrainement', mode='entrainer'))
        self.verrou = self.root / V.NOM
        self.verrou.mkdir()

    def vieillir(self):
        os.utime(self.verrou, (time.time() - 900,) * 2)

    def test_verrou_abandonne(self):
        K.ecrire(self.root / 'statut130.json', dict(phase='en cours', cle='q35-4'))
        V.noter(self.verrou, 999999)
        self.assertFalse(V.reprendre(self.root))            # encore frais
        self.vieillir()
        with patch('agent.portable.pid_alive', return_value=True):
            self.assertFalse(V.reprendre(self.root))        # calcul orphelin encore vivant
        with patch('agent.portable.pid_alive', return_value=False):
            self.assertTrue(V.reprendre(self.root))
        self.assertFalse(self.verrou.exists())
        self.assertEqual(K.lire(self.d / 'etat.json')['phase'], 'echec')
        self.assertNotEqual(K.lire(self.root / 'statut130.json')['phase'], 'en cours')

    def test_programmation_conservee(self):
        K.ecrire(self.d / 'etat.json', dict(phase='planifie', debut=1))
        self.vieillir()
        self.assertTrue(V.reprendre(self.root))
        self.assertEqual(K.lire(self.d / 'etat.json')['phase'], 'planifie')

    def test_battement(self):
        self.vieillir()
        with patch.object(V, 'BATTEMENT', 0.01), V.battre(self.verrou):
            for _ in range(200):
                if time.time() - self.verrou.stat().st_mtime < 60:
                    break
                time.sleep(0.01)
        self.assertFalse(V.reprendre(self.root))

    def test_sauvegarde(self):
        v = 'atelier129/' + 'a' * 24
        for nom, exclu in ((v + '/train.jsonl', False), (v + '/adaptateur.zip', False), (v + '/cabinet.gguf', True),
                           (v + '/fusion/model.safetensors', True), ('autre/fusion/note.txt', False)):
            self.assertEqual(S._exclu(PurePosixPath(nom)), exclu, nom)

    def test_date_au_fuseau_du_cabinet(self):
        from zoneinfo import ZoneInfo
        with patch('agent.juridiction56120.zone', return_value=ZoneInfo('Europe/Helsinki')):
            self.assertEqual(A.date(None, '2026-12-22T23:11:05+00:00'), '23/12/2026 01:11')
        self.assertEqual(A.date(None, 'illisible'), 'illisible')


if __name__ == '__main__':
    unittest.main()
