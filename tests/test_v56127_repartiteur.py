"""5.6.127 (lot RP) : répartiteur du travail de l'IA.

Recette : un travail lourd automatique est repoussé pendant que l'avocat travaille (raison notée, repris seul), part la nuit ou dans un
temps mort, jamais pendant une mise à jour ni sur batterie, dans la limite du plafond du créneau ; un travail lourd demandé par l'avocat part
tout de suite ; la mise à jour de nuit attend la fin d'un travail lourd ; l'attente d'une question est estimée d'après les étapes de fond
mesurées ; la mémoire est rendue après le délai réglé (Ollama) ; le moteur local mis en veille redémarre à la demande. Aucun modèle, aucun réseau.
"""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import socket
import time
import unittest
from unittest.mock import patch

from agent import repartiteur56127 as R
from agent.common import Stop
from agent.desk import Desk
import test_agent as fx


def _refuse(*_a, **_k):
    raise OSError('réseau interdit dans les tests')


class Base(unittest.TestCase):
    def setUp(self):
        self.f = fx.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        for cible, nom in ((socket.socket, 'connect'), (socket, 'create_connection'), (socket, 'getaddrinfo')):
            p = patch.object(cible, nom, _refuse)
            p.start()
            self.addCleanup(p.stop)
        p = patch.object(R, 'sur_secteur', lambda: True)
        p.start()
        self.addCleanup(p.stop)
        self.d = Desk(self.f.c)
        self.addCleanup(self.d.db.close)
        self.sd = self.d.c['state_dir']

    def lourd(self, origin='automatic'):
        jid = self.d.enqueue('index_all', {}, priority=60, origin=origin)
        row = self.d.db.execute('SELECT * FROM jobs WHERE id=?', (jid,)).fetchone()
        return jid, row

    def sans_nuit(self):
        R.regler(self.d, 'administrateur', {'nuit_debut': '12:00', 'nuit_fin': '12:00'})   # plage vide : seuls les temps morts comptent

    def vieillir_demande(self, minutes):
        p = Path(self.sd) / R.F_DEMANDE
        p.touch()
        t = time.time() - minutes * 60
        os.utime(p, (t, t))


class Creneaux(Base):
    def test_nuit_a_cheval_sur_minuit(self):
        r = dict(R.DEFAUTS)
        self.assertEqual(R.debut_nuit(r, datetime(2026, 12, 19, 23, 30)), datetime(2026, 12, 19, 20, 0))
        self.assertEqual(R.debut_nuit(r, datetime(2026, 12, 20, 6, 59)), datetime(2026, 12, 19, 20, 0))
        self.assertIsNone(R.debut_nuit(r, datetime(2026, 12, 20, 7, 0)))      # fin exclue
        self.assertIsNone(R.debut_nuit(r, datetime(2026, 12, 20, 14, 0)))
        self.assertEqual(R.debut_nuit(dict(r, nuit_debut='01:00', nuit_fin='05:00'), datetime(2026, 12, 20, 3, 0)), datetime(2026, 12, 20, 1, 0))

    def test_avocat_au_travail_puis_temps_mort(self):
        self.sans_nuit()
        R.noter_demande(self.sd)
        c = R.creneau(self.d)
        self.assertFalse(c['ok'])
        self.assertEqual(c['raison'], 'avocat')
        self.vieillir_demande(20)
        c = R.creneau(self.d)
        self.assertTrue(c['ok'])
        self.assertEqual(c['type'], 'creux')

    def test_nuit_ouverte_meme_si_l_avocat_vient_de_demander(self):
        R.noter_demande(self.sd)
        c = R.creneau(self.d, datetime(2026, 12, 19, 23, 0))
        self.assertTrue(c['ok'])
        self.assertEqual(c['type'], 'nuit')

    def test_batterie_et_mise_a_jour_ferment_le_creneau(self):
        with patch.object(R, 'sur_secteur', lambda: False):
            self.assertEqual(R.creneau(self.d, datetime(2026, 12, 19, 23, 0))['raison'], 'batterie')
            R.regler(self.d, 'administrateur', {'secteur': ''})
            self.assertTrue(R.creneau(self.d, datetime(2026, 12, 19, 23, 0))['ok'])   # réglage décoché : la batterie n'arrête plus
        self.d.enqueue('maj_local5661', {'version': '9.9.9'}, priority=0, origin='user')
        self.assertEqual(R.creneau(self.d, datetime(2026, 12, 19, 23, 0))['raison'], 'maj')

    def test_plafond_du_creneau(self):
        R.regler(self.d, 'administrateur', {'plafond_nuit_min': 15})
        R.schema(self.d)
        nuit = 'nuit:2026-12-19T20:00'
        jid, _row = self.lourd()
        debut = (datetime.now(timezone.utc) - timedelta(minutes=20)).isoformat()
        self.d.db.execute('INSERT INTO repartiteur56127_lourds VALUES (?,?,?,?)', (jid, 'index_all', debut, nuit))
        self.d.db.commit()
        c = R.creneau(self.d, datetime(2026, 12, 19, 23, 0))
        self.assertFalse(c['ok'])
        self.assertEqual(c['raison'], 'plafond')

    def test_desactive_laisse_tout_passer(self):
        R.regler(self.d, 'administrateur', {'actif': ''})
        R.noter_demande(self.sd)
        self.assertTrue(R.creneau(self.d)['ok'])


class Prise(Base):
    def test_lourd_automatique_repousse_avec_raison_puis_repris(self):
        self.sans_nuit()
        R.noter_demande(self.sd)
        jid, row = self.lourd()
        self.assertFalse(R.examiner(self.d, row))
        self.d.db.commit()
        apres = self.d.db.execute('SELECT status, not_before FROM jobs WHERE id=?', (jid,)).fetchone()
        self.assertEqual(apres['status'], 'pending')                    # jamais perdu : reste en file
        self.assertGreater(apres['not_before'], datetime.now(timezone.utc).isoformat())
        etat = R.etat(self.d)
        self.assertEqual([x['id'] for x in etat['repousses']], [jid])
        self.assertEqual(etat['repousses'][0]['raison'], R.RAISONS['avocat'])
        self.vieillir_demande(30)
        row = self.d.db.execute('SELECT * FROM jobs WHERE id=?', (jid,)).fetchone()
        self.assertTrue(R.examiner(self.d, row))
        self.d.db.commit()
        self.assertEqual(R.etat(self.d)['repousses'], [])
        self.assertEqual(self.d.db.execute('SELECT cle FROM repartiteur56127_lourds WHERE job_id=?', (jid,)).fetchone()[0][:6], 'creux:')

    def test_lourd_demande_par_l_avocat_part_tout_de_suite(self):
        self.sans_nuit()
        R.noter_demande(self.sd)
        _jid, row = self.lourd(origin='user')
        self.assertTrue(R.examiner(self.d, row))

    def test_travail_ordinaire_jamais_retenu(self):
        self.sans_nuit()
        R.noter_demande(self.sd)
        jid = self.d.enqueue('health', {}, priority=60, origin='automatic')
        row = self.d.db.execute('SELECT * FROM jobs WHERE id=?', (jid,)).fetchone()
        self.assertTrue(R.examiner(self.d, row))

    def test_work_once_passe_au_suivant(self):
        self.sans_nuit()
        R.noter_demande(self.sd)
        jid, _row = self.lourd()
        self.assertTrue(self.d.work_once())          # repoussé : le tour continue
        self.assertEqual(self.d.db.execute('SELECT status FROM jobs WHERE id=?', (jid,)).fetchone()[0], 'pending')
        self.assertFalse(self.d.work_once())         # plus rien de prêt
        self.assertFalse(self.d.db.in_transaction)

    def test_mise_a_jour_de_nuit_attend_un_travail_lourd(self):
        from agent import maj5661
        jid, _row = self.lourd()
        self.d.db.execute("UPDATE jobs SET status='running' WHERE id=?", (jid,))
        self.d.db.commit()
        self.assertTrue(R.lourd_en_cours(self.d))
        with patch.object(maj5661, 'automatique', lambda _d: True), patch.object(maj5661, 'available', lambda _d: '9.9.9'), \
                patch.object(maj5661, 'request', side_effect=AssertionError('mise à jour lancée pendant un travail lourd')):
            self.assertIsNone(maj5661.auto_tick(self.d, datetime(2026, 12, 20, 3, 0)))
            self.assertEqual(self.d.settings(maj5661.TRIED, ''), '')   # la tentative de la version n'est pas consommée


class Attente(Base):
    def test_etape_de_fond_mesuree_et_annoncee(self):
        job = {'state_dir': self.sd, 'job_id': 7, 'automatic': True}
        for duree in (40, 60, 50):
            debut = R.debut_appel(job)
            self.assertIsNotNone(R.etape_de_fond(self.sd))
            R.fin_appel(job, None, debut - duree)
        self.assertIsNone(R.etape_de_fond(self.sd))
        R.debut_appel(job)
        etape = R.etape_de_fond(self.sd)
        self.assertGreaterEqual(etape['estimation'], 45)      # médiane des étapes mesurées (50 s) moins le temps déjà écoulé
        jid = self.d.enqueue('assistant_answer', {'matter': ''}, priority=0, origin='user')
        row = self.d.db.execute('SELECT * FROM jobs WHERE id=?', (jid,)).fetchone()
        self.d.active_job_id = jid
        texte = R.annoncer_attente(self.d, row)
        self.assertIn('environ', texte)
        self.assertEqual(self.d.db.execute('SELECT progress FROM jobs WHERE id=?', (jid,)).fetchone()[0], texte)

    def test_appel_de_l_avocat_note_comme_demande(self):
        self.assertIsNone(R._age(self.sd, R.F_DEMANDE))
        self.assertIsNone(R.debut_appel(None, {'state_dir': self.sd}))
        self.assertLess(R._age(self.sd, R.F_DEMANDE), 5)
        self.assertIsNone(R.etape_de_fond(self.sd))

    def test_interruptible_note_l_appel(self):
        from agent import arret5643
        with patch('agent.rapide5680.yield_to_questions', lambda job: 0):
            self.assertEqual(arret5643.interruptible(lambda: 'ok', {'state_dir': self.sd}), 'ok')
        self.assertLess(R._age(self.sd, R.F_APPEL), 5)


class Memoire(Base):
    def test_keep_alive_suit_le_reglage(self):
        self.assertEqual(R.keep_alive(self.sd), '15m')
        R.regler(self.d, 'administrateur', {'liberer_min': 5})
        self.assertEqual(R.keep_alive(self.sd), '5m')
        self.assertEqual(R.keep_alive(''), '30m')

    def test_veille_et_reveil_du_moteur(self):
        from agent import pilote_moteur56118 as P
        R.regler(self.d, 'administrateur', {'veille_moteur': 'on', 'liberer_min': 2})
        p = Path(self.sd) / R.F_APPEL
        p.touch()
        t = time.time() - 600
        os.utime(p, (t, t))
        appels = []
        with patch.object(P, 'installation', lambda _s: {'binaire': 'x', 'modele_actif': 'y'}), \
                patch.object(P, 'pilotage', lambda _s: {'voulu': 'marche', 'defaut': '', 'generation': 0, 'le': ''}), \
                patch.object(P, 'processus', lambda _s, _i='principal': (1234, None)), \
                patch.object(P, 'arreter', lambda s, voulu='arret': appels.append(('arret', voulu)) or {'arrete': True}):
            Path(P.racine(self.sd)).mkdir(parents=True, exist_ok=True)
            self.assertTrue(R.surveiller(self.d))
        self.assertEqual(appels, [('arret', 'veille')])
        self.assertTrue(R.en_veille(self.sd))
        self.assertIsNone(P.surveiller(self.f.c['_path'] if self.f.c.get('_path') else '/inexistant'))
        with patch.object(P, 'demarrer', lambda s, par='': appels.append(('demarrer', par)) or {'pid': 1}), \
                patch.object(P, 'attendre_pret', lambda s, delai=600: True):
            self.assertTrue(R.reveiller(self.sd))
        self.assertEqual(appels[-1], ('demarrer', 'repartiteur'))
        self.assertFalse(R.en_veille(self.sd))
        self.assertFalse(R.reveiller(self.sd))       # pas en veille : rien à faire

    def test_veille_jamais_sans_le_reglage(self):
        self.assertFalse(R.surveiller(self.d))


class Reglages(Base):
    def test_bornes_et_droits(self):
        with self.assertRaises(Stop):
            R.regler(self.d, 'avocat', {'liberer_min': 10})
        for mauvais in ({'liberer_min': 1}, {'inactivite_min': 'x'}, {'nuit_debut': '25:00'}, {'plafond_nuit_min': 9999}):
            with self.assertRaises(Stop):
                R.regler(self.d, 'administrateur', mauvais)
        r = R.regler(self.d, 'administrateur', {'nuit_debut': '21:30', 'inactivite_min': 30})
        self.assertEqual((r['nuit_debut'], r['inactivite_min']), ('21:30', 30))

    def test_routes(self):
        self.assertTrue(R.allowed('assistant', 'GET', 'm56127/repartiteur/etat'))
        self.assertFalse(R.allowed('avocat', 'POST', 'm56127/repartiteur/regler'))
        self.assertTrue(R.allowed('administrateur', 'POST', 'm56127/repartiteur/regler'))
        self.assertFalse(R.allowed('collaborateur_externe', 'GET', 'm56127/repartiteur/etat'))
        self.assertFalse(R.allowed('administrateur', 'GET', 'm56127/repartiteur/regler'))

    def test_section(self):
        avocat = R.section_html(self.d, '', 'avocat')
        self.assertIn('Ce que fait l’IA', avocat)
        self.assertNotIn('data-rp127-regler', avocat)
        self.assertIn('data-rp127-regler', R.section_html(self.d, '', 'administrateur'))
        self.assertEqual(R.section_html(self.d, '', 'collaborateur_externe'), '')


if __name__ == '__main__':
    unittest.main()
