"""5.6.122 : réglages des routines qui ont désormais un effet réel.

- « Mode vacances jusqu'au » : notifications et relances non urgentes du suivi proactif retenues jusqu'au lendemain de la date, puis émises ;
  les échéances urgentes (audience, conclusions adverses, échéance du jour ou du lendemain) passent toujours ; sans date, rien ne change.
- « Début/Fin de tranquillité » : plage qui peut passer minuit ; notifications non urgentes retenues puis émises à la fin, jamais perdues.
- « Signature des brouillons » (Réglages des routines) : ajoutée une seule fois aux brouillons de réponse produits par les routines.
- Veille du matin : la « Veille juridique planifiée » fait foi ; la case des Routines reflète son activation, pas de collecte en double.

Données fictives (DURAND, MARTIN, DOS-001, example.test) ; heure figée (``settings568.maintenant``) ; aucun service réel contacté.
"""
from datetime import datetime, timezone
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
import unittest
from unittest.mock import patch

from agent.common import Stop
from agent.mailbox import Mail
from agent import settings568, proactive568, veille5632, routines520
import test_v568 as base568


def instant(texte):
    """Instant UTC figé (« 2027-01-05T10:00 »)."""
    return datetime.fromisoformat(texte).replace(tzinfo=timezone.utc)


class Fige:
    """Fige l'heure vue par le suivi proactif."""
    def __init__(self, texte):
        self.patch = patch('agent.settings568.maintenant', return_value=instant(texte))

    def __enter__(self):
        return self.patch.__enter__()

    def __exit__(self, *exc):
        return self.patch.__exit__(*exc)


class Base(base568.Base):
    def setUp(self):
        super().setUp()
        settings568.save(self.desk, {'timezone': 'Europe/Paris', 'quiet_start': '20:00', 'quiet_end': '08:00'})

    def emis(self, eid):
        return bool(self.desk.db.execute('SELECT 1 FROM live_events_v430 WHERE dedupe=?', ('event568-' + eid,)).fetchone())

    def retenues(self):
        if not self.desk.db.execute("SELECT 1 FROM sqlite_master WHERE name='notifications_retenues568'").fetchone():
            return []
        return [dict(r) for r in self.desk.db.execute('SELECT * FROM notifications_retenues568 ORDER BY retenue_le')]


# ================================================================================================ vacances
class Vacances(Base):
    def setUp(self):
        super().setUp()
        settings568.save(self.desk, {'vacation_until': '2027-01-10'})

    def test_notification_non_urgente_retenue_puis_emise_au_retour(self):
        with Fige('2027-01-05T10:00:00'):
            eid = self.event(subject='DOS-001 : projet pour DURAND')
            self.assertFalse(self.emis(eid))
            self.assertEqual(len(self.retenues()), 1)
            self.assertEqual(self.retenues()[0]['motif'], 'vacances')
            self.assertEqual(proactive568.liberer(self.desk), 0)            # toujours en vacances : rien n'est émis
        with Fige('2027-01-10T22:30:00'):                                    # dernier jour (23 h 30 à Paris) : encore en pause
            self.assertEqual(proactive568.liberer(self.desk), 0)
        with Fige('2027-01-11T09:00:00'):
            proactive568.schedule(self.desk, instant('2027-01-11T09:00:00').timestamp())
            self.assertTrue(self.emis(eid))
        lignes = self.retenues()
        self.assertEqual(len(lignes), 1)                                     # conservée, datée : jamais effacée
        self.assertTrue(lignes[0]['liberee_le'])
        with Fige('2027-01-12T09:00:00'):
            self.assertEqual(proactive568.liberer(self.desk), 0)            # une seule émission

    def test_echeances_urgentes_jamais_masquees(self):
        with Fige('2027-01-05T10:00:00'):
            audience = self.event(kind='E10', title='Audience DURAND c/ MARTIN')
            adverses = proactive568.record(self.desk, 'cabinet', 'document', 'k-adv', 'v1', 'E06', {'title': 'Conclusions adverses MARTIN'}, 'DEMO')
            proche = proactive568.record(self.desk, 'cabinet', 'sent', 'k-due', 'v1', 'E02', {'subject': 'DOS-001', 'due': '2027-01-06'}, 'DEMO')
            critique = proactive568.record(self.desk, 'cabinet', 'sent', 'k-crit', 'v1', 'E08', {'title': 'Délai', 'critique': True}, 'DEMO')
            lointaine = proactive568.record(self.desk, 'cabinet', 'sent', 'k-loin', 'v1', 'E02', {'subject': 'DOS-001', 'due': '2027-03-01'}, 'DEMO')
            relance = proactive568.record(self.desk, 'cabinet', 'followup', 'k-rel', '2027-01-04', 'E05', {'title': 'Relance', 'due': '2027-01-04'}, 'DEMO')
        for eid in (audience, adverses, proche, critique):
            self.assertTrue(self.emis(eid))
        self.assertFalse(self.emis(lointaine))
        self.assertFalse(self.emis(relance))                                 # une relance n'est jamais urgente

    def test_etat_du_suivi_en_pause(self):
        with Fige('2027-01-05T10:00:00'):
            v = proactive568.pulse(self.desk)
            self.assertEqual(v['pause_until'], '2027-01-10')
            self.assertEqual(v['etat'], 'en pause jusqu’au 10/01/2027')
            self.assertEqual(settings568.mode(self.desk, 'cabinet', 'DEMO'), 'observe')
        with Fige('2027-01-11T10:00:00'):
            v = proactive568.pulse(self.desk)
            self.assertEqual((v['pause_until'], v['etat']), ('', ''))
            self.assertNotEqual(settings568.mode(self.desk, 'cabinet', 'DEMO'), 'observe')

    def test_relances_reportees_pendant_les_vacances_puis_reprises(self):
        with patch('agent.followup568.due') as due, patch('agent.proactive568._relances115') as r115, \
                patch('agent.proactive568.advance_all'), patch('agent.proactive568.process', return_value={}), \
                patch('agent.procedure568.update_waiting') as attente:
            with Fige('2027-01-05T10:00:00'):
                proactive568.perform(self.desk, 'proactive568_cycle', {'owner': 'cabinet'})
                self.assertFalse(due.called)
                self.assertFalse(r115.called)
                self.assertTrue(attente.called)                              # le suivi des délais de procédure continue
            with Fige('2027-01-11T10:00:00'):
                proactive568.perform(self.desk, 'proactive568_cycle', {'owner': 'cabinet'})
                self.assertTrue(due.called)
                self.assertTrue(r115.called)

    def test_relance_en_file_reportee_sans_passer_en_erreur(self):
        with Fige('2027-01-05T10:00:00'), patch('agent.followup568.prepare', side_effect=AssertionError('aucune préparation')):
            r = proactive568.perform(self.desk, 'followup568_prepare', {'owner': 'cabinet', 'event': 'e-1'})
        self.assertEqual(r['reporte'], 'vacances')
        self.assertIn('10/01/2027', r['message'])

    def test_sans_date_comportement_inchange(self):
        settings568.save(self.desk, {'vacation_until': ''})
        with Fige('2027-01-05T10:00:00'):
            eid = self.event(subject='DOS-001 : projet pour DURAND')
            self.assertTrue(self.emis(eid))
            self.assertEqual(proactive568.pulse(self.desk)['etat'], '')
        self.assertEqual(self.retenues(), [])


# ================================================================================================ tranquillité
class Tranquillite(Base):
    def test_plage_qui_passe_minuit(self):
        p = settings568.profile(self.desk)
        for heure, attendu in (('2027-01-05T19:30:00', True), ('2027-01-05T22:59:00', True), ('2027-01-06T06:59:00', True),
                               ('2027-01-06T07:00:00', False), ('2027-01-05T11:00:00', False), ('2027-01-05T18:59:00', False)):
            with self.subTest(heure=heure):                                  # Paris = UTC+1 en janvier
                self.assertEqual(settings568.tranquillite(p, instant(heure)), attendu)

    def test_plage_dans_la_journee_et_plage_vide(self):
        p = {**settings568.profile(self.desk), 'quiet_start': '12:00', 'quiet_end': '14:00'}
        self.assertTrue(settings568.tranquillite(p, instant('2027-01-05T12:30:00')))
        self.assertFalse(settings568.tranquillite(p, instant('2027-01-05T13:00:00')))
        p = {**p, 'quiet_end': '12:00'}
        self.assertFalse(settings568.tranquillite(p, instant('2027-01-05T12:30:00')))

    def test_notifications_retenues_puis_emises_a_la_fin(self):
        with Fige('2027-01-05T21:00:00'):                                    # 22 h à Paris
            eid = self.event(subject='DOS-001 : pièces de MARTIN')
            urgent = proactive568.record(self.desk, 'cabinet', 'calendar', 'k-aud', 'v1', 'E10', {'title': 'Audience DURAND'}, 'DEMO')
            self.assertFalse(self.emis(eid))
            self.assertTrue(self.emis(urgent))
            r = settings568.retenue(settings568.profile(self.desk))
            self.assertEqual(r['motif'], 'tranquillite')
            self.assertTrue(r['jusqua'].startswith('2027-01-06T08:00'))
            self.assertEqual(proactive568.pulse(self.desk)['retenues'], 1)
        with Fige('2027-01-06T06:30:00'):                                    # 7 h 30 à Paris : encore dans la plage
            self.assertEqual(proactive568.liberer(self.desk), 0)
        with Fige('2027-01-06T07:05:00'):                                    # 8 h 05 à Paris
            self.assertEqual(proactive568.liberer(self.desk), 1)
            self.assertTrue(self.emis(eid))
            self.assertEqual(proactive568.pulse(self.desk)['retenues'], 0)
        self.assertEqual(len(self.retenues()), 1)

    def test_relance_deposee_la_nuit_annoncee_au_matin(self):
        with Fige('2027-01-05T21:00:00'):
            self.assertEqual(proactive568.notifier(self.desk, 'cabinet', 'produced', 'Brouillon de relance neutre vérifié', 'DEMO', 'followup568-x'),
                             'retenue')
        self.assertFalse(self.desk.db.execute("SELECT 1 FROM live_events_v430 WHERE dedupe='followup568-x'").fetchone())
        with Fige('2027-01-06T08:00:00'):
            proactive568.liberer(self.desk)
        self.assertTrue(self.desk.db.execute("SELECT 1 FROM live_events_v430 WHERE dedupe='followup568-x'").fetchone())
        source = (base568.Path(proactive568.__file__).parent / 'followup568.py').read_text(encoding='utf-8')
        self.assertIn('proactive568.notifier(', source)

    def test_relances_creees_apres_la_plage(self):
        with patch('agent.followup568.due') as due, patch('agent.proactive568._relances115'):
            with Fige('2027-01-05T21:00:00'):
                self.assertEqual(proactive568._relances(self.desk, 'cabinet'), 'tranquillite')
                self.assertFalse(due.called)
            with Fige('2027-01-06T09:00:00'):
                self.assertEqual(proactive568._relances(self.desk, 'cabinet'), '')
                self.assertTrue(due.called)

    def test_page_des_reglages_affiche_l_etat(self):
        from agent import web568
        settings568.save(self.desk, {'vacation_until': '2027-01-10'})
        with Fige('2027-01-05T10:00:00'):
            html = web568.preferences(self.desk, {'csrf': 'x'}, '/p', {}, shell=lambda titre, corps, *a: corps)
        self.assertIn('Suivi en pause jusqu’au 10/01/2027', html)
        self.assertIn('Paramètres › Recherche', html)


# ================================================================================================ signature des brouillons
def courriel():
    m = EmailMessage(policy=policy.SMTP)
    m['From'], m['To'], m['Subject'], m['Message-ID'] = 'DURAND <durand@example.test>', 'cabinet@example.test', 'DOS-001 : pièces', '<arrivee-1@example.test>'
    m.set_content('Bonjour,\n\nTexte fictif.')
    return Mail('8', '5', 'INBOX', set(), datetime(2027, 1, 5, 9, 0, tzinfo=timezone.utc), BytesParser(policy=policy.default).parsebytes(m.as_bytes()))


class Boite:
    def __init__(self):
        self.depots = []

    def find_own_draft(self, mid):
        return any(str(d['Message-ID']) == mid for d in self.depots)

    def append_draft(self, draft):
        self.depots.append(draft)

    def verify_draft(self, draft):
        return {'ok': True}

    def close(self):
        pass


SIGNATURE = 'Maître Claire DURAND\nAvocate — cabinet fictif'


class Signature(unittest.TestCase):
    def setUp(self):
        import test_agent as fixtures
        from agent.desk import Desk
        self.f = fixtures.EngineTests(methodName='test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.desk = Desk(self.f.c)
        self.addCleanup(self.desk.db.close)
        self.desk.c['mode'] = 'drafts'
        self.desk.c['mail']['signature'] = 'Signature de Paramètres (fictive)'
        from agent import routine_message56106 as RM
        self.RM = RM
        RM.ensure_schema(self.desk)

    def regler(self, texte=SIGNATURE):
        self.desk.setting('routines520', {**(self.desk.settings('routines520', {}) or {}), 'signature': texte})

    def ctx(self, boite):
        return {'desk': self.desk, 'mail': courriel(), 'key': 'k' * 64, 'matter': 'DOS-001', 'pid': 'passage-1', 'boite_depot': boite,
                'routine': {'id': 'routine-1', 'version': 1, 'title': 'Accusés'}, 'res': {'produit': [], 'a_decider': [], 'impossible': []},
                'acteur': ('cabinet', 'avocat')}

    def test_signature_ajoutee_une_seule_fois(self):
        self.assertEqual(routines520.signer(self.desk, 'Bonjour,\n\nBien reçu.'), 'Bonjour,\n\nBien reçu.')   # non réglée : inchangé
        self.regler()
        une = routines520.signer(self.desk, 'Bonjour,\n\nBien reçu.')
        self.assertTrue(une.endswith(SIGNATURE))
        self.assertEqual(routines520.signer(self.desk, une), une)                                      # pas de doublon
        deja = 'Bonjour,\n\n' + SIGNATURE.replace('\n', '\n  ') + '\n\nPS : pièce jointe.'
        self.assertEqual(routines520.signer(self.desk, deja), deja)                                    # déjà présente ailleurs

    def test_reglage_enregistre_par_le_formulaire(self):
        with patch('agent.routines5652.migrate'):
            routines520.save_settings(self.desk, {'briefing_enabled': 'yes', 'briefing_time': '07:30', 'briefing_days': '12345',
                                                  'tri_enabled': 'yes', 'tri_time': '07:00', 'tri_days': '12345',
                                                  'bilan_enabled': 'yes', 'bilan_time': '17:30', 'bilan_days': '5', 'signature': SIGNATURE})
        self.assertEqual(routines520.signature_routines(self.desk), SIGNATURE)
        with self.assertRaisesRegex(Stop, 'signature_trop_longue'):
            routines520.save_settings(self.desk, {'briefing_time': '07:30', 'tri_time': '07:00', 'bilan_time': '17:30', 'signature': 'x' * 601})

    def test_brouillon_type_porte_la_signature_des_routines(self):
        self.regler()
        boite = Boite()
        self.RM._action_type(self.ctx(boite), 'type_accuse')
        texte = boite.depots[0].get_body(('plain',)).get_content()
        self.assertEqual(texte.count('Maître Claire DURAND'), 1)
        self.assertNotIn('Signature de Paramètres', texte)

    def test_brouillon_type_sans_reglage_garde_la_signature_par_defaut(self):
        boite = Boite()
        self.RM._action_type(self.ctx(boite), 'type_accuse')
        texte = boite.depots[0].get_body(('plain',)).get_content()
        self.assertIn('Signature de Paramètres (fictive)', texte)
        self.assertNotIn('Maître Claire DURAND', texte)

    def test_projet_de_reponse_signe_sans_doublon(self):
        self.regler()
        ctx = self.ctx(Boite())
        with patch.object(self.RM, '_appel_ia', return_value={'objet': 'Re : pièces', 'corps': 'Bonjour,\n\nBien reçu.\n\n' + SIGNATURE}):
            self.RM._action_reponse(ctx)
        with patch.object(self.RM, '_appel_ia', return_value={'objet': 'Re : pièces', 'corps': 'Bonjour,\n\nNous revenons vers vous.'}):
            self.RM._action_reponse(ctx)
        textes = [r[0] for r in self.desk.db.execute("SELECT texte FROM routines56106_elements WHERE genre='reponse' ORDER BY rowid")]
        self.assertEqual([t.count('Maître Claire DURAND') for t in textes], [1, 1])
        self.assertTrue(textes[1].endswith(SIGNATURE))


    def test_tri_du_matin_prend_la_signature_des_routines(self):
        from agent import intelligence
        defaut = intelligence._signature_depot(self.desk, {'origine': 'tri_matinal'})
        self.assertNotEqual(defaut.get('source'), 'routines')                                         # non réglée : signature habituelle
        self.regler()
        self.assertEqual(intelligence._signature_depot(self.desk, {'origine': 'tri_matinal'})['texte'], SIGNATURE)
        self.assertNotEqual(intelligence._signature_depot(self.desk, {'origine': 'boite5625'}).get('source'), 'routines')   # autre circuit


# ================================================================================================ une seule veille du matin
class VeilleUnique(base568.Base):
    def test_activation_reflechie_dans_les_deux_sens(self):
        settings568.save(self.desk, {'legal_fields': ['bail commercial']})
        settings568.save(self.desk, {'news_enabled': True})
        self.assertTrue(veille5632.profile(self.desk, 'cabinet')['enabled'])
        veille5632.save_profile(self.desk, 'cabinet', {'enabled': False})
        p = settings568.profile(self.desk)
        self.assertFalse(p['news_enabled'])
        self.assertEqual(p['legal_fields'], ['bail commercial'])            # aucun autre réglage touché
        self.assertEqual([t['name'] for t in veille5632.profile(self.desk, 'cabinet')['themes']], ['bail commercial'])

    def test_pas_de_collecte_en_double(self):
        lundi = datetime(2027, 1, 4, 10, 0, tzinfo=timezone.utc).timestamp()   # 11 h à Paris
        brut = {**self.desk.settings('proactive568:profile:cabinet', {}), 'news_enabled': True, 'timezone': 'Europe/Paris'}
        self.desk.setting('proactive568:profile:cabinet', brut)
        jobs = lambda: self.desk.db.execute("SELECT count(*) FROM jobs WHERE kind='news568_collect'").fetchone()[0]
        proactive568.schedule(self.desk, lundi)
        self.assertEqual(jobs(), 1)                                          # sans veille planifiée : ancien comportement
        self.desk.setting('proactive568:news_day:cabinet', '')
        veille5632.save_profile(self.desk, 'cabinet', {'enabled': True})
        proactive568.schedule(self.desk, lundi + 60)
        self.assertEqual(jobs(), 1)                                          # la veille planifiée fait foi : aucune seconde collecte


    def test_briefing_vocal_lit_la_veille_planifiee(self):
        from agent import voice568
        self.assertEqual(voice568._veille_recente(self.desk, 'cabinet'), [])
        veille5632.schema(self.desk)
        self.desk.db.execute("INSERT INTO veille_items5632(id,owner,theme,kind,source_kind,source,url,title,published,decided,consulted,summary,reason,"
                             "content_sha256,status,run_id) VALUES('v1','cabinet','bail','texte','officiel','Légifrance (fictif)','https://example.test/1',"
                             "'Décret fictif sur les baux','2027-01-04','','2027-01-04','','','x','new',1)")
        self.assertEqual([r['title'] for r in voice568._veille_recente(self.desk, 'cabinet')], ['Décret fictif sur les baux'])


if __name__ == '__main__':
    unittest.main()
