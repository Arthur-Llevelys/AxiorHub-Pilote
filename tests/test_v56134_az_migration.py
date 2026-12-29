"""5.6.134 (lot AZ) : changement de base dans les deux sens, copie de sauvegarde et reprise. Sans serveur, une seconde base SQLite joue le rôle de
PostgreSQL ; avec ``AXIORHUB_PG_ESSAI``, les mêmes essais tournent sur un vrai serveur."""
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from agent import az134 as A, base134 as B, file134 as F, migration134 as M
from agent.common import Stop
from test_v56134_az import Faux, essai_pg


class Migration(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(t.cleanup)
        self.dossier = Path(t.name)
        self.desk = Faux(self.dossier, 'cab-' + os.urandom(6).hex())
        self.desk.audits = []
        self.desk.audit = lambda action, data: self.desk.audits.append((action, data))
        B.installer(self.desk, False)
        with B.base(self.desk) as b:
            for n in range(3):
                with b.transaction():
                    A.ouvrir_plan(b, 'D%d é' % n, 'impaye', 'preparation', 'axiorhub', 'dos-ouvrir')
                    A.signaler(b, 'D%d é' % n, 'evt-%d' % n, 'piece', 'Pièce « nouvelle »', '2026-10-01', 'p', n)
                F.programmer(b, 'D%d é' % n, 'pieces', 'inventaire', A.sha(n), {'a': [1, 'é']})
        self.cible()

    def reglage_de(self, desk):
        return self.reglage

    def cible(self):
        self.reglage = {'moteur': 'postgresql', 'hote': '127.0.0.1', 'port': 5432, 'base': 'essai', 'utilisateur': 'essai', 'secret': ''}
        autre = self.dossier / 'faux-serveur.sqlite3'
        for p in (patch('agent.base134.ouvrir_postgresql', lambda desk, r: B.ouvrir_sqlite(desk, autre)), patch('agent.base134.essayer', lambda desk, r: {'ok': True})):
            p.start()
            self.addCleanup(p.stop)

    def contenu(self):
        with B.base(self.desk) as b:
            return M.empreintes(b)

    def refus(self, code, f, *a, **k):
        with self.assertRaises(Stop) as r:
            f(*a, **k)
        self.assertEqual(str(r.exception), code)

    def test_aller_et_retour_ligne_a_ligne(self):
        avant = self.contenu()
        self.assertEqual(avant['az134_plan'][0], 3)
        r = M.basculer(self.desk, self.reglage, par='admin')
        self.assertEqual(r['lignes'], sum(n for n, _ in avant.values()))
        self.assertTrue((self.dossier / r['copie']).is_file())
        self.assertEqual((B.choix(self.desk)['moteur'], self.contenu()), ('postgresql', avant))
        with B.base(self.desk) as b, b.transaction():
            A.ouvrir_plan(b, 'NOUVEAU', 'conseil', 'observation', 'axiorhub', 'dos-ouvrir')
        apres = self.contenu()
        M.basculer(self.desk, {'moteur': 'sqlite'}, True, 'admin')
        self.assertEqual((B.choix(self.desk)['moteur'], self.contenu()), ('sqlite', apres))
        self.refus('base134_cible_pleine', M.basculer, self.desk, self.reglage)              # l'ancienne base n'a pas été effacée : remplacement à confirmer
        self.assertEqual((B.choix(self.desk)['moteur'], self.contenu()), ('sqlite', apres))
        M.basculer(self.desk, self.reglage, True)
        self.assertEqual(self.contenu(), apres)

    def test_un_ecart_ne_change_rien(self):
        avant = self.contenu()
        vrai = M.empreintes
        with patch('agent.migration134.empreintes', lambda b: {**vrai(b), 'az134_plan': (3, os.urandom(4).hex())}):
            self.refus('base134_copie_differente', M.basculer, self.desk, self.reglage)
        self.assertEqual((B.choix(self.desk)['moteur'], self.contenu()), ('sqlite', avant))
        self.assertFalse(B.en_migration(self.desk))
        M.basculer(self.desk, self.reglage)                                                  # la copie manquée n'a rien laissé derrière elle
        self.assertEqual(self.contenu(), avant)

    def test_travail_en_cours_refuse_puis_pause_pendant_le_changement(self):
        with B.base(self.desk) as b:
            r, _ = F.reserver(b)
        self.refus('base134_travail_en_cours', M.basculer, self.desk, self.reglage)
        with B.base(self.desk) as b:
            F.reporter(b, r, 'pause134', 0)
        self.desk.setting(B.MIGRATION, __import__('time').time())
        self.refus('base134_migration', B.ouvrir, self.desk)
        self.refus('base134_migration', M.basculer, self.desk, self.reglage)
        self.desk.setting(B.MIGRATION, 1.0)                                                  # ordinateur éteint au milieu : la marque se périme
        self.assertIsNotNone(self.contenu())

    def test_page_ouverte_avant_le_changement(self):
        """Une connexion ouverte avant le changement n'écrit jamais dans l'ancienne base : elle attend, puis elle est refusée."""
        with closing(B.ouvrir(self.desk)) as vieille:
            vrai, essais = M.empreintes, []

            def pendant(b):                                                                  # la copie est faite, le choix n'est pas encore changé
                if not essais:
                    essais.append(1)
                    autre = B.ouvrir_choix(self.desk, {'moteur': 'sqlite'})
                    autre.cn.execute('PRAGMA busy_timeout=50')
                    with closing(autre), self.assertRaises(sqlite3.OperationalError), autre.transaction():
                        self.fail('écriture acceptée pendant la copie')
                return vrai(b)
            with patch('agent.migration134.empreintes', pendant):
                M.basculer(self.desk, self.reglage)
            self.assertTrue(essais)
            with self.assertRaises(Stop) as r, vieille.transaction():
                A.ouvrir_plan(vieille, 'PERDU', 'conseil', 'observation', 'axiorhub', 'dos-ouvrir')
            self.assertEqual(str(r.exception), 'base134_migration')
        with B.base(self.desk) as b, b.transaction():                                        # la nouvelle base travaille
            A.ouvrir_plan(b, 'APRES', 'conseil', 'observation', 'axiorhub', 'dos-ouvrir')
        with closing(B.ouvrir(self.desk)) as vieille:
            M.basculer(self.desk, {'moteur': 'sqlite'}, True)
            with self.assertRaises(Stop), vieille.transaction():
                pass
        with B.base(self.desk) as b, b.transaction():                                        # retour : l'ancienne base reprend, avec ce qui a suivi
            self.assertIsNotNone(b.un("SELECT 1 AS v FROM az134_plan WHERE cabinet=? AND dossier='APRES'", b.cabinet))
            A.ouvrir_plan(b, 'RETOUR', 'conseil', 'observation', 'axiorhub', 'dos-ouvrir')
        with closing(B.ouvrir_choix(self.desk, {'moteur': 'sqlite'})) as b, b.transaction():
            b.quitter('postgresql')                                                          # sauvegarde restaurée : la base choisie n'est jamais bloquée
        with B.base(self.desk) as b, b.transaction():
            self.assertFalse(b.quittee())

    def test_un_autre_cabinet_du_meme_serveur_ne_bouge_pas(self):
        M.basculer(self.desk, self.reglage)
        (self.dossier / 'voisin').mkdir()
        voisin = Faux(self.dossier / 'voisin', 'cab-' + os.urandom(6).hex())
        voisin.audit = lambda *a: None
        B.installer(voisin, False)
        with B.base(voisin) as b, b.transaction():
            A.ouvrir_plan(b, 'D0 é', 'conseil', 'observation', 'axiorhub', 'dos-ouvrir')     # même nom de dossier, autre cabinet
        with B.base(voisin) as b:
            chez_lui = M.empreintes(b)
        avant = self.contenu()
        M.basculer(voisin, self.reglage_de(voisin))
        self.assertEqual(self.contenu(), avant)
        with B.base(voisin) as b:
            self.assertEqual(M.empreintes(b), chez_lui)
            self.assertEqual(A.lire(b, 'D0 é')['profil'], 'conseil')
        M.basculer(self.desk, {'moteur': 'sqlite'}, True)
        with B.base(voisin) as b, b.transaction():                                           # le départ de l'un ne ferme pas la base à l'autre
            self.assertEqual(M.empreintes(b), chez_lui)

    def test_sauvegarde_puis_reprise(self):
        self.assertIsNone(M.copie_de_sauvegarde(self.desk))                                  # base intégrée : son fichier est déjà dans la sauvegarde
        M.basculer(self.desk, self.reglage)
        avant = self.contenu()
        self.assertEqual(M.copie_de_sauvegarde(self.desk), sum(n for n, _ in avant.values()))
        self.assertEqual(M.copie_connue(self.desk)[1], 3)
        with closing(sqlite3.connect(self.dossier / M.COPIE)) as db:
            self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
        with B.base(self.desk) as b, b.transaction():
            A.ouvrir_plan(b, 'APRES', 'conseil', 'observation', 'axiorhub', 'dos-ouvrir')
        self.refus('base134_cible_pleine', M.reprendre_copie, self.desk)
        M.reprendre_copie(self.desk, True)
        self.assertEqual(self.contenu(), avant)

    def test_serveur_perdu_continuer_sur_la_base_integree(self):
        M.basculer(self.desk, self.reglage)
        avant = self.contenu()
        M.copie_de_sauvegarde(self.desk)

        def absent(desk, r):
            raise Stop('base134_indisponible')
        with patch('agent.base134.ouvrir_postgresql', absent):
            self.refus('base134_indisponible', M.copie_de_sauvegarde, self.desk)              # la sauvegarde le dit ; l'ancienne copie reste
            self.assertEqual(M.copie_connue(self.desk)[1], 3)
            r = M.continuer_integree(self.desk, 'admin')
            self.assertEqual((r['perimee'], B.choix(self.desk)['moteur']), (True, 'sqlite'))
            self.assertEqual(self.contenu(), avant)


@unittest.skipUnless(os.environ.get('AXIORHUB_PG_ESSAI'), 'aucun serveur PostgreSQL d’essai (AXIORHUB_PG_ESSAI)')
class MigrationPostgreSQL(Migration):
    def cible(self):
        self.reglage = self.reglage_de(self.desk)

    def reglage_de(self, desk):
        r, mdp = essai_pg()
        return {'moteur': 'postgresql', **B.regler(desk, {**r, 'port': str(r['port']), 'mot_de_passe': mdp})}      # chaque cabinet garde son mot de passe


if __name__ == '__main__':
    unittest.main()
