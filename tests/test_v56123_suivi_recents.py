"""5.6.123 : « Prochaines diligences d'exécution » (Aujourd'hui) — seulement les actes récents de dossiers vivants.

Constat de l'avocat : « Préparer les suites » proposé pour des jugements de 2011 et 2014, dossiers terminés depuis dix ans (1 119 lignes).
Données fictives (DURAND, MARTIN, DOS-001) ; dates calculées depuis aujourd'hui.
"""
from datetime import date, timedelta
from email.utils import format_datetime
from datetime import datetime, timezone
import unittest
from unittest.mock import patch

from agent import suivi56122 as SV


def il_y_a(jours):
    from dates_relatives import jour
    return jour(-jours)


def webdav(jour):
    return format_datetime(datetime(jour.year, jour.month, jour.day, 10, 0, tzinfo=timezone.utc), usegmt=True)


MOIS = ['janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août', 'septembre', 'octobre', 'novembre', 'décembre']


def jugement(jour):
    return ('TRIBUNAL JUDICIAIRE DE LYON\nJugement du %d %s %d\nDURAND c/ MARTIN\n…\nPAR CES MOTIFS, statuant publiquement, condamne MARTIN.'
            % (jour.day, MOIS[jour.month - 1], jour.year))


class Dates(unittest.TestCase):
    def test_date_de_l_acte(self):
        self.assertEqual(SV.date_de_l_acte(jugement(date(2011, 9, 1))), date(2011, 9, 1))
        self.assertEqual(SV.date_de_l_acte('Fait à Lyon le 03/02/2014. Signé.'), date(2014, 2, 3))
        self.assertEqual(SV.date_de_l_acte('Acte du 2026-03-15'), date(2026, 3, 15))
        self.assertIsNone(SV.date_de_l_acte('Aucune date ici.'))
        self.assertIsNone(SV.date_de_l_acte('Échéance le 31/12/2999'))            # une date future n'est pas la date de l'acte

    def test_fichier_iso_ou_webdav(self):
        self.assertEqual(SV._jour_fichier('2026-12-01T10:00:00'), date(2026, 12, 1))
        self.assertEqual(SV._jour_fichier(webdav(date(2014, 1, 1))), date(2014, 1, 1))
        self.assertIsNone(SV._jour_fichier('illisible'))

    def test_acte_recent(self):
        self.assertTrue(SV.acte_recent(webdav(il_y_a(10)), jugement(il_y_a(20))))
        self.assertFalse(SV.acte_recent(webdav(il_y_a(10)), jugement(date(2011, 9, 1))))   # fichier recopié récemment, jugement de 2011
        self.assertFalse(SV.acte_recent(webdav(il_y_a(800)), jugement(il_y_a(800))))
        self.assertTrue(SV.acte_recent(webdav(il_y_a(30)), 'Décision sans date lisible. PAR CES MOTIFS'))
        self.assertFalse(SV.acte_recent('', 'Aucune date'))


class Candidats(unittest.TestCase):
    class Bureau:
        class DB:
            def execute(self, *a):
                return []
        db = DB()

        def __init__(self, state_dir):
            self.c = {'state_dir': state_dir}

    def candidats(self, docs, archive=False):
        """Documents posés dans un vrai index temporaire (5.6.124 : Aujourd'hui lit l'index une fois pour tous les dossiers)."""
        import tempfile
        from agent.index import DocumentIndex
        with tempfile.TemporaryDirectory() as d:
            i = DocumentIndex(d)
            i.db.executemany('INSERT INTO docs(matter, path, etag, modified, text, error) VALUES(?,?,?,?,?,?)',
                             [('DOS-001', p, e, m, t, '') for p, e, m, t in docs])
            i.db.commit()
            i.db.close()
            SV._ACTES.clear()
            with patch('agent.suites56109.ensure_schema', return_value=None), patch('agent.cloture5697.est_archive', return_value=archive):
                return ([c['nom'] for c in SV.candidats(self.Bureau(d), 'DOS-001', recents=True)],
                        [c['nom'] for c in SV.candidats(self.Bureau(d), 'DOS-001')])

    def test_ancien_jugement_non_propose_mais_toujours_preparable(self):
        docs = [('/Dossiers/DOS-001/Jugement 2011.pdf', 'e1', webdav(il_y_a(5)), jugement(date(2011, 9, 1))),
                ('/Dossiers/DOS-001/Jugement recent.pdf', 'e2', webdav(il_y_a(5)), jugement(il_y_a(6)))]
        recents, tous = self.candidats(docs)
        self.assertEqual(recents, ['Jugement recent.pdf'])
        self.assertEqual(tous, ['Jugement 2011.pdf', 'Jugement recent.pdf'])      # onglet Juridiction : toujours préparable

    def test_dossier_en_sommeil_ou_archive(self):
        vieux = [('/Dossiers/DOS-001/Jugement.pdf', 'e1', webdav(il_y_a(1000)), jugement(il_y_a(1000)))]
        self.assertEqual(self.candidats(vieux)[0], [])
        recent = [('/Dossiers/DOS-001/Jugement.pdf', 'e1', webdav(il_y_a(5)), jugement(il_y_a(6)))]
        self.assertEqual(self.candidats(recent, archive=True)[0], [])
        self.assertEqual(self.candidats(recent)[0], ['Jugement.pdf'])


if __name__ == '__main__':
    unittest.main()
