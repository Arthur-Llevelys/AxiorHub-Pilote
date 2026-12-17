"""5.6.124 (audit B123-11) : pauses de l'IA cumulées — un travail suspendu reste retenu tant qu'UNE pause le concerne encore (pause de l'IA,
pause de son dossier, plage programmée), quel que soit le motif qui l'a suspendu ; seule la fin de toutes les pauses le remet en file ;
un travail annulé n'est jamais relancé. Aucun modèle ; données fictives (dossier de test, example.test)."""
from datetime import datetime, timedelta, timezone
import unittest
from unittest.mock import patch

import test_v5652 as base
from agent import arret5643


def iso(**delta):
    return (datetime.now(timezone.utc) + timedelta(**delta)).isoformat()


class PausesCumulees(base.Base):
    def suspendu(self, raison, matter=None):
        jid = self.desk.enqueue('assistant_answer', {'question': 'Question fictive'}, origin='user')
        self.desk.db.execute("UPDATE jobs SET status='suspended',stop_reason=?,created=?,matter_ref=? WHERE id=?",
                             (raison, iso(minutes=-5), matter, jid))
        self.desk.db.commit()
        return self.desk.db.execute('SELECT * FROM jobs WHERE id=?', (jid,)).fetchone()

    def pause_ia(self, active):
        self.desk.setting(arret5643.PAUSE_GLOBAL, bool(active))

    def pause_dossier(self, active):
        self.desk.setting(arret5643.PAUSE_MATTERS, {base.MID: {'par': 'avocat@example.test'}} if active else {})

    def retenu(self, row, plage=False):
        with patch.object(arret5643, '_held_by_schedule', lambda *a, **k: plage):
            return arret5643.pause_in_effect(self.desk, row)

    def test_table_de_l_audit(self):
        cas = (  # (motif de suspension, pause IA, pause du dossier, plage programmée) → retenu ?
            ('pause', True, False, False, True),                    # pause manuelle activée
            ('pause_dossier', False, True, False, True),            # pause du dossier activée
            ('pause', False, True, False, True),                    # pause manuelle levée, pause du dossier active : aucune reprise
            ('pause_dossier', True, False, False, True),            # pause du dossier levée, pause manuelle active : aucune reprise
            ('pause', False, False, True, True),                    # pause manuelle levée pendant la plage programmée : aucune reprise
            (arret5643.PAUSE_HORAIRE, False, True, False, True),
            ('pause', False, False, False, False),                  # fin de toutes les pauses : reprise
            ('pause_dossier', False, False, False, False),
            (arret5643.PAUSE_HORAIRE, False, False, False, False),
            ('stop', True, True, True, False),                      # motif qui n'est pas une pause : jamais retenu par une pause
        )
        for raison, ia, dossier, plage, attendu in cas:
            with self.subTest(raison=raison, ia=ia, dossier=dossier, plage=plage):
                self.pause_ia(ia)
                self.pause_dossier(dossier)
                self.assertEqual(self.retenu(self.suspendu(raison, base.MID), plage), attendu)

    def test_lever_la_pause_de_l_ia_ne_relance_pas_un_dossier_en_pause(self):
        row = self.suspendu('pause', base.MID)
        self.pause_ia(False)
        self.pause_dossier(True)
        arret5643.release_stale(self.desk)
        self.assertEqual(self.desk.db.execute('SELECT status FROM jobs WHERE id=?', (row['id'],)).fetchone()[0], 'suspended')
        self.pause_dossier(False)
        arret5643.release_stale(self.desk)
        self.assertEqual(self.desk.db.execute('SELECT status FROM jobs WHERE id=?', (row['id'],)).fetchone()[0], 'pending')

    def test_travail_annule_pendant_une_pause_jamais_relance(self):
        row = self.suspendu('pause', base.MID)
        self.desk.db.execute("UPDATE jobs SET status='cancelled' WHERE id=?", (row['id'],))
        self.desk.db.commit()
        self.pause_ia(False)
        self.pause_dossier(False)
        arret5643.release_stale(self.desk)
        self.assertEqual(self.desk.db.execute('SELECT status FROM jobs WHERE id=?', (row['id'],)).fetchone()[0], 'cancelled')


if __name__ == '__main__':
    unittest.main()
