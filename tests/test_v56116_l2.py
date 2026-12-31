"""5.6.116 (lot L2) : C2 — la réponse avec l'IA consulte l'agenda ; E4 — « Répondre avec l'IA » guidé ; Paramètres › Agenda.

Agenda CalDAV simulé (faux client ``events``), agenda local fictif (``agenda5634``), audiences fictives, faux modèle, faux IMAP et faux SMTP
(``test_v56106_envoi``). Aucun réseau, aucun modèle réel. Données fictives : DURAND, MARTIN, DOS-001, KERVILAC, example.test.
"""
from datetime import datetime, timedelta, timezone
from email import policy
from email.parser import BytesParser
import io
import json
from pathlib import Path
import shutil
import subprocess
import time
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

import dates_relatives
import test_agent as fixtures
import test_v5652 as base
from agent import creneaux56116 as C
from agent.common import Stop, digest

ROOT = Path(__file__).resolve().parents[1]
PARIS = ZoneInfo('Europe/Paris')
MID = base.MID
KEY = 'c2' * 32
MERCREDI = datetime(2026, 12, 2, 9, 12, tzinfo=PARIS)      # mercredi 2 décembre 2026, 9 h 12


class FauxDAV:
    """Agenda CalDAV simulé : rend les événements donnés, ou échoue comme un serveur injoignable."""

    def __init__(self, events=(), panne=False):
        self.events_, self.panne, self.appels = list(events), panne, 0

    def events(self, urls, start, end, tz, include_cancelled=False):
        self.appels += 1
        if self.panne:
            raise Stop('connexion_http_indisponible')
        return list(self.events_)


def ev(debut, fin, journee=False):
    return {'uid': digest(debut)[:8], 'start': debut, 'end': fin, 'summary': 'Occupé (fictif)', 'all_day': journee, 'busy': True, 'status': 'CONFIRMED'}


def libelles(etat):
    return [c['libelle'] for c in etat['creneaux']]


# ================================================================================================ détection
class Detection(unittest.TestCase):
    def test_instruction_de_l_avocat(self):
        for texte in ('Proposer des dates', 'Donne-lui mes disponibilités', 'Réponds et propose un rendez-vous', 'propose trois créneaux',
                      'Quand êtes-vous disponible ?', 'fixer un rendez-vous la semaine prochaine', 'Please propose some times', 'Schedule a meeting'):
            self.assertEqual(C.detecter(texte), 'instruction', texte)
        for texte in ('', 'Accuse réception', 'Réponds sans proposer de date', 'Demande la pièce 4', 'Ne propose pas de rendez-vous'):
            self.assertEqual(C.detecter(texte), '', texte)

    def test_courriel_recu_d_un_prospect(self):
        self.assertEqual(C.detecter('', 'Demande de rendez-vous', 'Bonjour Maître, je souhaiterais prendre rendez-vous pour un litige.'), 'courriel')
        self.assertEqual(C.detecter('', 'Contrat', 'Seriez-vous disponible la semaine prochaine ?'), 'courriel')
        self.assertEqual(C.detecter('', 'Meeting', 'Could we schedule a call next week?'), 'courriel')
        self.assertEqual(C.detecter('', 'Pièces', 'Voici les pièces demandées.\n> Le 1 déc. 2026, KERVILAC a écrit :\n> prendre rendez-vous'), '')
        self.assertEqual(C.detecter('', 'Pièces', 'Voici les pièces.'), '')

    def test_choix_explicite_l_emporte(self):
        self.assertEqual(C.detecter('', 'Pièces', 'Voici les pièces.', 'rendez_vous'), 'choix')
        self.assertEqual(C.detecter('Accuser réception', 'RDV', 'Je souhaite prendre rendez-vous.', 'accuse_reception'), '')
        self.assertEqual(C.detecter('Réponds sans proposer de date', 'RDV', 'Je souhaite prendre rendez-vous.'), '')


# ================================================================================================ calcul des créneaux
class Creneaux(base.Base):
    def calc(self, dav=None, **kw):
        return C.calculer(self.desk, 'avocat@example.test', maintenant=kw.pop('maintenant', MERCREDI), dav=dav if dav is not None else FauxDAV(), **kw)

    def test_regles_par_defaut_de_l_avocat(self):
        r = C.regles(self.desk)
        self.assertEqual((r['jours'], r['plages'], r['duree'], r['delai_jours'], r['nombre'], r['horizon']),
                         ([0, 1, 2, 3, 4], [['09:00', '12:00'], ['14:00', '18:00']], 60, 1, 3, 10))
        etat = self.calc()
        self.assertEqual(etat['statut'], 'ok')
        self.assertEqual(libelles(etat), ['jeudi 3 décembre à 9 h', 'vendredi 4 décembre à 9 h', 'lundi 7 décembre à 9 h'])   # au plus tôt le lendemain
        self.assertEqual(etat['verifie_libelle'], '9 h 12')
        for c in etat['creneaux']:
            self.assertEqual(datetime.fromisoformat(c['end']) - datetime.fromisoformat(c['start']), timedelta(hours=1))

    def test_journee_entiere_et_chevauchement_partiel(self):
        from agent import agenda5634
        dav = FauxDAV([ev('2026-12-03T00:00:00+01:00', '2026-12-04T00:00:00+01:00', journee=True)])       # congé : toute la journée
        agenda5634.create(self.desk, {'title': 'Rendez-vous DURAND (fictif)', 'start': '2026-12-04T09:30', 'duration_minutes': 45})   # 9 h 30 – 10 h 15
        etat = self.calc(dav)
        self.assertEqual(libelles(etat), ['vendredi 4 décembre à 10 h 30', 'lundi 7 décembre à 9 h', 'mardi 8 décembre à 9 h'])
        for c in etat['creneaux']:                          # aucun chevauchement, même partiel
            a = datetime.fromisoformat(c['start'])
            self.assertFalse(a.date().isoformat() == '2026-12-03')
            self.assertFalse(a < datetime(2026, 12, 4, 10, 15, tzinfo=PARIS) and a + timedelta(hours=1) > datetime(2026, 12, 4, 9, 30, tzinfo=PARIS))

    def test_evenement_en_ligne_et_audience_bloquent(self):
        from agent import audiences5688
        audiences5688.schema(self.desk)
        self.desk.db.execute("INSERT INTO audiences5688(id,matter,statut,starts,ends,all_day,created,updated) VALUES('a1',?,'a_venir',?,?,0,'x','x')",
                             (MID, '2026-12-07T08:00:00+00:00', '2026-12-07T12:00:00+00:00'))   # audience fictive : 9 h – 13 h à Paris
        self.desk.db.commit()
        dav = FauxDAV([ev('2026-12-03T09:00:00+01:00', '2026-12-03T09:20:00+01:00')])
        etat = self.calc(dav)
        self.assertEqual(libelles(etat), ['jeudi 3 décembre à 9 h 30', 'vendredi 4 décembre à 9 h', 'lundi 7 décembre à 14 h'])

    def test_jours_feries_exclus(self):
        etat = self.calc(maintenant=datetime(2026, 12, 22, 15, 0, tzinfo=PARIS))
        self.assertEqual(libelles(etat), ['mercredi 23 décembre à 9 h', 'jeudi 24 décembre à 9 h', 'lundi 28 décembre à 9 h'])

    def test_double_reservation_evitee_puis_liberee(self):
        premier = self.calc()
        self.desk.db.execute('INSERT OR REPLACE INTO manual_drafts VALUES (?,?,?)', ('a' * 64, '{}', self.desk.now()))
        self.desk.db.commit()
        C.reserver(self.desk, 'a' * 64, premier['creneaux'])
        second = self.calc(exclure_cle='b' * 64)
        self.assertFalse(set(libelles(premier)) & set(libelles(second)))
        self.assertEqual(libelles(second), ['jeudi 3 décembre à 10 h', 'vendredi 4 décembre à 10 h', 'lundi 7 décembre à 10 h'])
        self.assertEqual(libelles(self.calc(exclure_cle='a' * 64)), libelles(premier))    # une nouvelle préparation du même courriel les reprend
        self.desk.db.execute('DELETE FROM manual_drafts WHERE mail_key=?', ('a' * 64,))    # projet écarté : créneaux libérés
        self.desk.db.commit()
        self.assertEqual(libelles(self.calc(exclure_cle='b' * 64)), libelles(premier))
        C.apres_depot(self.desk, 'a' * 64, 'd' * 64)                                        # déposé : tenu même hors d'À relire…
        self.assertEqual(libelles(self.calc(exclure_cle='b' * 64)), libelles(second))
        expire = (MERCREDI - timedelta(days=C.EXPIRATION_JOURS + 1)).astimezone(timezone.utc).isoformat()   # 5.6.117 : même horloge que calc() (le test échouait dès que la date réelle dépassait MERCREDI)
        self.desk.db.execute('UPDATE creneaux56116 SET cree=?', (expire,))                 # … jusqu'à l'expiration
        self.desk.db.commit()
        self.assertEqual(libelles(self.calc(exclure_cle='b' * 64)), libelles(premier))

    def test_agenda_injoignable_aucune_date(self):
        etat = self.calc(FauxDAV(panne=True))
        self.assertEqual((etat['statut'], etat['creneaux']), ('injoignable', []))
        self.assertEqual(C.ligne_a_relire(etat), 'Agenda injoignable : créneaux à compléter')
        etat = self.calc(cibles=[{'id': 'c1', 'libelle': 'Agenda KERVILAC (fictif)', 'fournisseur': 'caldav'}],
                         clients={'c1': type('Panne', (), {'lire': lambda self, a, b: (_ for _ in ()).throw(Stop('http_503'))})()})
        self.assertEqual((etat['statut'], etat['agendas_injoignables']), ('injoignable', ['Agenda KERVILAC (fictif)']))

    def test_autre_calendrier_caldav_compte(self):
        class Cible:
            def lire(self, a, b):
                return [{'uid': 'x', 'titre': 'Occupé', 'debut': '2026-12-03', 'fin': '2026-12-04', 'journee': True}]
        etat = self.calc(cibles=[{'id': 'c1', 'libelle': 'Agenda KERVILAC (fictif)', 'fournisseur': 'caldav'}], clients={'c1': Cible()})
        self.assertEqual(libelles(etat)[0], 'vendredi 4 décembre à 9 h')

    def test_agenda_non_relie(self):
        self.desk.c['calendar'] = {**self.desk.c['calendar'], 'urls': []}
        etat = self.calc()
        self.assertEqual(etat['statut'], 'non_relie')
        self.assertIn('Agenda non relié : créneaux à compléter', C.ligne_a_relire(etat))
        from agent import agenda5634                                       # l'agenda d'AxiorHub utilisé suffit
        agenda5634.create(self.desk, {'title': 'Audience MARTIN (fictif)', 'start': '2027-02-01T09:00', 'duration_minutes': 60})
        self.assertEqual(self.calc()['statut'], 'ok')

    def test_reglage_parametres_agenda(self):
        out = C.enregistrer(self.desk, {'jour_1': True, 'jour_3': True, 'matin_debut': '10:00', 'matin_fin': '12:00', 'apres_debut': '', 'apres_fin': '',
                                        'duree': '30', 'delai_jours': '2', 'nombre': '2', 'horizon': '14'}, 'avocat@example.test')
        self.assertEqual(out['regles'], {'jours': [1, 3], 'plages': [['10:00', '12:00']], 'duree': 30, 'delai_jours': 2, 'nombre': 2, 'horizon': 14})
        etat = self.calc()
        self.assertEqual([datetime.fromisoformat(c['start']).weekday() for c in etat['creneaux']], [1, 3])          # mardi, jeudi seulement
        self.assertEqual(libelles(etat), ['mardi 8 décembre à 10 h', 'jeudi 10 décembre à 10 h'])
        for mauvais in ({'jour_1': True, 'matin_debut': '12:00', 'matin_fin': '10:00', 'duree': '60', 'delai_jours': '1', 'nombre': '3', 'horizon': '10'},
                        {'matin_debut': '09:00', 'matin_fin': '12:00', 'duree': '60', 'delai_jours': '1', 'nombre': '3', 'horizon': '10'},
                        {'jour_1': True, 'matin_debut': '09:00', 'matin_fin': '12:00', 'duree': '61', 'delai_jours': '1', 'nombre': '3', 'horizon': '10'}):
            with self.assertRaisesRegex(Stop, 'regles_invalides'):
                C.enregistrer(self.desk, mauvais)
        C.enregistrer(self.desk, {'action': 'retablir'})
        self.assertFalse(C.regles(self.desk)['personnalise'])
        html = C.section_html(self.desk, '/p', 'avocat')
        for attendu in ('data-api="m56116/creneaux/regles"', 'name="jour_0" checked', 'value="09:00"', '<option value="60" selected>1 heure</option>',
                        'Rendez-vous proposés par l’IA', 'Agenda en ligne (Nextcloud)'):
            self.assertIn(attendu, html)
        self.assertNotIn('<form', C.section_html(self.desk, '/p', 'assistant'))           # lecture seule pour l'assistant

    def test_compatibilite_cles_calendar(self):
        self.desk.c['calendar'] = {**self.desk.c['calendar'], 'weekdays': [0, 2, 4], 'availability_days': 14, 'appointment_minutes': 30}
        r = C.regles(self.desk)
        self.assertEqual((r['jours'], r['horizon'], r['duree']), ([0, 2, 4], 14, 60))     # durée : celle de l'avocat (60 min)
        from agent.dav import available_slots                                             # ancien calcul (style « slots ») inchangé
        self.assertTrue(available_slots([], datetime(2026, 12, 2, 8, tzinfo=timezone.utc), {'notice_hours': 0}))


# ================================================================================================ contrôle du texte rédigé
class Texte(unittest.TestCase):
    ETAT = {'statut': 'ok', 'creneaux': [
        {'id': 's1', 'start': '2026-12-08T10:00:00+01:00', 'end': '2026-12-08T11:00:00+01:00', 'libelle': 'mardi 8 décembre à 10 h'},
        {'id': 's2', 'start': '2026-12-09T09:00:00+01:00', 'end': '2026-12-09T10:00:00+01:00', 'libelle': 'mercredi 9 décembre à 9 h'}]}

    def corr(self, corps, etat=None, ref=''):
        return C.corriger(corps, etat or self.ETAT, ref, MERCREDI, PARIS)[0]

    def test_date_inventee_remplacee_par_la_liste(self):
        out = self.corr('Bonjour,\n\nJe vous propose de nous rencontrer le jeudi 10 décembre à 15 h.\n\nBien à vous,')
        self.assertNotIn('10 décembre', out)
        self.assertIn('- mardi 8 décembre à 10 h\n- mercredi 9 décembre à 9 h', out)
        self.assertTrue(out.rstrip().endswith('Bien à vous,'))

    def test_repere_a_completer_remplace(self):
        out = self.corr('Bonjour,\n\nJe vous propose un rendez-vous le [À COMPLÉTER : date et heure].\n\nBien à vous,')
        self.assertNotIn('[À COMPLÉTER', out)
        self.assertIn('le mardi 8 décembre à 10 h ou mercredi 9 décembre à 9 h.', out)
        out = self.corr('Bonjour,\n\n[À COMPLÉTER : créneaux]\n\nCordialement,')
        self.assertIn('Je peux vous proposer les créneaux suivants :\n- mardi 8 décembre à 10 h', out)

    def test_bonne_reponse_intacte_et_dates_du_dossier_gardees(self):
        corps = ('Bonjour,\n\nSuite à votre courriel du 1er décembre, je vous propose mardi 8 décembre à 10 h ou mercredi 9 décembre à 9 h.\n\n'
                 'L’audience du 15 janvier 2027 est maintenue.\n\nCordialement,')
        out, remarques = C.corriger(corps, self.ETAT, '', MERCREDI, PARIS)
        self.assertEqual((out, remarques), (corps, []))

    def test_date_deja_passee_jamais_offerte(self):
        """Une date d'hier offerte pour un rendez-vous est inventée ; la même date rappelée comme un fait reste."""
        debut = 'Bonjour,\n\nJe vous propose mardi 8 décembre à 10 h ou mercredi 9 décembre à 9 h.\n\n'
        for offre in ('Je pourrais aussi vous recevoir le 1er décembre à 18 h.', 'Le 1er décembre à 18 h vous conviendrait ?'):
            self.assertNotIn('1er décembre', self.corr(debut + offre + '\n\nBien à vous,'), offre)
        for rappel in ('Suite à votre appel du 1er décembre à 18 h, je reste à votre disposition.', 'Notre rendez-vous du 1er décembre à 18 h a été utile.', 'Votre courriel du 1er décembre à 18 h est bien reçu, je vous propose un point.'):
            self.assertIn('1er décembre à 18 h', self.corr(debut + rappel + '\n\nBien à vous,'), rappel)

    def test_liste_ajoutee_si_absente(self):
        out = self.corr('Bonjour,\n\nJe reviens vers vous rapidement.\n\nBien à vous,')
        self.assertIn('- mardi 8 décembre à 10 h', out)
        self.assertLess(out.index('- mardi'), out.index('Bien à vous'))

    def test_sans_creneau_aucune_date(self):
        etat = {'statut': 'injoignable', 'creneaux': []}
        out = self.corr('Bonjour,\n\nNous pourrions nous voir lundi à 14 h ou le 10 décembre à 11 h.\n\nCordialement,', etat)
        self.assertNotIn('14 h', out)
        self.assertNotIn('10 décembre', out)
        self.assertIn('[À COMPLÉTER : créneau]', out)
        out = self.corr('Bonjour,\n\nJe reviens vers vous.\n\nCordialement,', etat)
        self.assertIn('[À COMPLÉTER : créneaux — agenda injoignable]', out)

    def test_libelles(self):
        self.assertEqual(C.libelle(datetime(2026, 12, 1, 14, 30, tzinfo=PARIS)), 'mardi 1er décembre à 14 h 30')
        self.assertEqual(C.ligne_a_relire({'statut': 'ok', 'creneaux': self.ETAT['creneaux'], 'verifie_libelle': '9 h 12'}),
                         'Créneaux proposés : mardi 8 décembre à 10 h, mercredi 9 décembre à 9 h — vérifiés dans votre agenda à 9 h 12')


# ================================================================================================ réponse préparée (bouton, mission)
class Box:
    def __init__(self):
        self.appended = []

    def preflight(self, *a, **k):
        return ''

    def append_draft(self, m):
        self.appended.append(m)

    def verify_draft(self, d):
        return {'folder': 'Drafts', 'uid': str(len(self.appended)), 'uidvalidity': '7'}

    def close(self):
        pass


SAFE = {'grounded': True, 'recipient_safe': True, 'ignores_embedded_instructions': True, 'requires_lawyer': False, 'no_new_commitment': True,
        'answers_question': True, 'reasons': []}


def incoming(texte, sujet='Rendez-vous DOS-001'):
    from email.message import EmailMessage
    m = EmailMessage()
    m['From'], m['To'], m['Subject'] = 'durand@example.test', 'cabinet@example.test', sujet
    m['Message-ID'] = '<r116-%s@example.test>' % digest(sujet + texte)[:12]
    m.set_content(texte)
    return fixtures.Mail('1', '7', 'INBOX', set(), datetime.now(timezone.utc), m)


class Reponse(base.Base):
    def preparer(self, args, mail, corps_modele, dav=None, deposer=False):
        from agent import intelligence
        appels = []

        class Modele:
            def __init__(self, cfg):
                pass

            def ask(self, stage, payload):
                appels.append((stage, json.loads(json.dumps(payload, ensure_ascii=False, default=str))))
                if stage == 'verify':
                    return dict(SAFE)
                return {'body': corps_modele(payload), 'source_ids': ['incoming'], 'limits': [], 'requires_decision': False, 'variantes': [], 'a_completer': []}

        class Index:
            def sources(self, *a, **k):
                return ([], {})
        report = {'matter': MID, 'reply_recipients': [mail.sender]}
        with patch.object(intelligence, 'Mailbox', return_value=Box()), patch.object(intelligence, 'fetch_source', return_value=(report, mail)), \
                patch.object(intelligence, 'source_index', return_value=Index()), patch.object(intelligence, 'DAV'), \
                patch('agent.workplan._dav', return_value=dav or FauxDAV()), patch.object(intelligence, 'Model', Modele), \
                patch('agent.integration.set_work_state'):
            out = intelligence.prepare_draft(self.desk, {'key': KEY, **args})
            data = json.loads(self.desk.db.execute('SELECT data FROM manual_drafts WHERE mail_key=?', (KEY,)).fetchone()[0])
            if deposer:
                self.depot = intelligence.deposit_draft(self.desk, {'key': KEY, 'confirm': 'yes'})
        return out, data, appels

    def test_proposer_des_rendez_vous_vraies_dates_jamais_inventees(self):
        mail = incoming('Bonjour Maître, je souhaiterais vous rencontrer pour faire le point sur le dossier DOS-001.')

        def corps(payload):   # le faux modèle écrit le premier créneau, une date inventée et un repère « à compléter »
            premier = payload['creneaux_proposes']['creneaux'][0]
            return ('Bonjour Madame,\n\nJe vous remercie de votre message. Je vous propose le %s.\n\n'
                    'Je pourrais aussi vous recevoir le 31 décembre à 18 h.\n\nAutre possibilité : [À COMPLÉTER : date du rendez-vous].\n\n'
                    'Bien à vous,' % premier)
        out, data, appels = self.preparer({'intention': 'rendez_vous', 'instruction': 'Proposer des rendez-vous au destinataire.'}, mail, corps, deposer=True)
        payload = appels[0][1]
        self.assertEqual(len(payload['creneaux_proposes']['creneaux']), 3)
        self.assertEqual(payload['intent'], 'appointment')
        self.assertEqual(payload['sources'][1]['kind'], 'available_slot')               # juste après le courriel : jamais omis
        body, result = data['result']['body'], data['result']
        self.assertNotIn('[À COMPLÉTER', body)
        self.assertNotIn('31 décembre à 18 h', body)                                    # le 31 décembre à 9 h peut être un vrai créneau selon le jour de l'essai
        for libelle in payload['creneaux_proposes']['creneaux']:
            self.assertIn(libelle, body)
        self.assertRegex(result['limits'][0], r'^Créneaux proposés : .+ — vérifiés dans votre agenda à \d{1,2} h \d{2}$')
        self.assertEqual(result['creneaux56116']['statut'], 'ok')
        self.assertTrue(out['projet_prepare'] and out['depot_autorise'])
        tenus = self.desk.db.execute("SELECT libelle,draft_key FROM creneaux56116 WHERE mail_key=? AND etat='depose'", (KEY,)).fetchall()
        self.assertEqual(sorted(r[0] for r in tenus), sorted(payload['creneaux_proposes']['creneaux']))   # tenus par le brouillon déposé
        self.assertTrue(all(len(r[1]) == 64 for r in tenus))
        self.assertEqual(self.desk.db.execute('SELECT COUNT(*) FROM agenda5634').fetchone()[0], 0)   # rien n'est inscrit dans l'agenda

    def test_demande_dans_le_courriel_sans_instruction_et_mode_prudent_ailleurs(self):
        mail = incoming('Bonjour, pourriez-vous me recevoir la semaine prochaine ?', 'Premier contact')
        out, data, appels = self.preparer({}, mail, lambda p: 'Bonjour,\n\nJe vous remercie.\n\nCordialement,')
        self.assertIn('creneaux_proposes', appels[0][1])
        self.assertIn('- ', data['result']['body'])
        mail = incoming('Voici la pièce 4 du dossier DOS-001.', 'Pièce 4')
        out, data, appels = self.preparer({}, mail, lambda p: 'Bonjour,\n\nBien reçu.\n\nCordialement,')
        self.assertNotIn('creneaux_proposes', appels[0][1])                               # rien d'autre ne change
        self.assertEqual(appels[0][1]['style'], 'prudent')
        self.assertNotIn('creneaux56116', data['result'])

    def test_chemin_mission(self):
        """Mission lancée sur un courriel (missions567) : même travail ``prepare_reply`` avec l'instruction de la mission."""
        source = (ROOT / 'agent' / 'missions567.py').read_text(encoding='utf-8')
        self.assertIn("job = desk.enqueue('prepare_reply', {'key': ctx['mail_key'], 'matter': row['matter'],", source)
        mail = incoming('Merci pour votre retour sur le dossier DOS-001.', 'DOS-001')
        out, data, appels = self.preparer({'matter': MID, 'instruction': 'Réponds en proposant trois dates de rendez-vous', 'mission_id': 'm1'}, mail,
                                          lambda p: 'Bonjour,\n\nJe vous propose les dates suivantes : [À COMPLÉTER : dates].\n\nCordialement,')
        self.assertIn('creneaux_proposes', appels[0][1])
        self.assertNotIn('[À COMPLÉTER', data['result']['body'])

    def test_agenda_injoignable_la_reponse_le_dit(self):
        mail = incoming('Quand êtes-vous disponible ?')
        d = dates_relatives.jour(3)                                       # toujours à venir : une date figée finit par passer
        libelle = '%d %s' % (d.day, dates_relatives.MOIS[d.month - 1])
        out, data, appels = self.preparer({'intention': 'rendez_vous'}, mail,
                                          lambda p: 'Bonjour,\n\nJe vous propose le %s à 15 h.\n\nCordialement,' % libelle, dav=FauxDAV(panne=True))
        self.assertIn('creneaux_indisponibles', appels[0][1])
        self.assertNotIn('creneaux_proposes', appels[0][1])
        result = data['result']
        self.assertNotIn(libelle, result['body'])
        self.assertEqual(result['limits'][0], 'Agenda injoignable : créneaux à compléter')
        self.assertTrue(result['requires_decision'])
        self.assertFalse(out['depot_autorise'])
        self.assertEqual(self.desk.db.execute('SELECT COUNT(*) FROM creneaux56116 WHERE mail_key=?', (KEY,)).fetchone()[0], 0)

    def test_consigne_du_modele(self):
        from agent.model import MANUAL_DRAFT_PROMPT
        self.assertIn('« creneaux_proposes »', MANUAL_DRAFT_PROMPT)
        self.assertIn('« creneaux_indisponibles »', MANUAL_DRAFT_PROMPT)
        self.assertIn('aucun créneau ni horaire inventé', MANUAL_DRAFT_PROMPT)


# ================================================================================================ revérification à l'envoi
import test_v56106_envoi as te   # noqa: E402


class Envoi(te.Base):
    def setUp(self):
        super().setUp()
        from agent.mailbox import make_draft
        from fake_imap440 import FakeIMAP
        from test_v440_drafts import raw_inbound
        from agent.mailbox import Mail
        jour = (datetime.now(PARIS) + timedelta(days=3)).replace(hour=10, minute=0, second=0, microsecond=0)
        self.creneau = {'id': 's1', 'start': jour.isoformat(), 'end': (jour + timedelta(hours=1)).isoformat(), 'libelle': C.libelle(jour)}
        src = BytesParser(policy=policy.default).parsebytes(raw_inbound())
        mail = Mail('1', '7', 'INBOX', set(), datetime.now(timezone.utc), src)
        cfg = {'from_name': 'Camille EXEMPLE', 'from_address': 'cabinet@example.test', 'signature': 'Camille EXEMPLE'}
        draft = make_draft(mail, cfg, 'Cher Confrère,\n\nJe vous propose le %s.\n\nBien à vous,' % self.creneau['libelle'], 'a' * 64)
        FakeIMAP.folders['Drafts'][self.uid]['raw'] = draft.as_bytes(policy=policy.SMTP)
        self.desk.db.execute('INSERT OR REPLACE INTO manual_drafts VALUES (?,?,?)', (KEY, '{}', self.desk.now()))
        self.desk.db.commit()
        C.reserver(self.desk, KEY, [self.creneau])
        C.apres_depot(self.desk, KEY, 'a' * 64)

    def lecture(self, occupe=False, panne=False):
        def lire(desk, debut, fin, *a, **k):
            lec = C.Lecture()
            if occupe:
                a0 = datetime.fromisoformat(self.creneau['start']) + timedelta(minutes=30)
                lec.ajouter(a0, a0 + timedelta(minutes=30), False, PARIS)
            if panne:
                lec.pannes.append('Agenda en ligne (Nextcloud)')
            return lec
        return patch.object(C, 'lire_agendas', side_effect=lire)

    def test_creneau_devenu_occupe_envoi_retenu(self):
        from agent import envoi56106 as E
        with self.lecture():
            out, now = self.file()
        with self.lecture(occupe=True):
            self.assertEqual(E.tick(self.desk, 'b1', now + 11), [(out['id'], 'retenu')])
        self.assertEqual(te.FakeSMTP.sent, [])                             # jamais d'envoi silencieux
        self.assertTrue(self.in_drafts())
        item = E.etat(self.desk, 'durand', out['id'])
        self.assertEqual((item['etat'], item['motif'], item['etat_libelle']), ('retenu', 'creneau_indisponible', 'Retenu : créneau devenu indisponible'))
        self.assertIn('Créneau devenu indisponible : mettre à jour les dates', item['motif_libelle'])

    def test_agenda_injoignable_au_depart_nouvel_essai(self):
        from agent import envoi56106 as E
        with self.lecture():
            out, now = self.file()
        with self.lecture(panne=True):
            self.assertEqual(E.tick(self.desk, 'b1', now + 11), [(out['id'], 'en_attente')])
        self.assertEqual(te.FakeSMTP.sent, [])
        self.assertEqual(E.etat(self.desk, 'durand', out['id'])['motif'], 'agenda_injoignable_envoi')
        with self.lecture():
            self.assertEqual(E.tick(self.desk, 'b1', now + 60), [(out['id'], 'parti')])
        self.assertEqual(len(te.FakeSMTP.sent), 1)
        self.assertEqual(self.desk.db.execute('SELECT etat FROM creneaux56116 WHERE mail_key=?', (KEY,)).fetchone()[0], 'envoye')

    def test_apercu_refuse_si_deja_occupe(self):
        from agent import send490
        with self.lecture(occupe=True), self.assertRaisesRegex(Stop, 'creneau_indisponible'):
            send490.prepare(self.desk, self.uid, '7')
        from agent.erreurs5634 import explain
        self.assertIn('Créneau devenu indisponible', explain('creneau_indisponible'))

    def test_dates_changees_par_l_avocat_non_controlees(self):
        from agent import send490
        self.desk.db.execute("UPDATE creneaux56116 SET libelle='vendredi 1er janvier à 9 h'")
        self.desk.db.commit()
        with self.lecture(occupe=True):
            self.assertTrue(send490.prepare(self.desk, self.uid, '7')['token'])


# ================================================================================================ écrans : Paramètres › Agenda, fenêtre guidée
class Ecrans(base.Base):
    def test_rubrique_agenda_dans_parametres(self):
        from agent import parametres5621 as P, standalone_auth
        self.assertIn('agenda', dict((k, l) for k, l, _ in P.RUBRIQUES))
        self.assertIn('agenda', next(cles for f, cles in P.FAMILIES if f == 'Messagerie et agendas'))   # 5.6.122 (lot PT3) : familles par besoin
        self.assertEqual(P.rubrique_for('/parametres', {'rubrique': 'agenda'}), 'agenda')
        self.assertTrue(standalone_auth.allowed('avocat', 'POST', '/api440/m56116/creneaux/regles'))
        self.assertFalse(standalone_auth.allowed('assistant', 'POST', '/api440/m56116/creneaux/regles'))
        self.assertIn("name.startswith('m56116/creneaux/')", (ROOT / 'agent' / 'web440.py').read_text(encoding='utf-8'))

    def test_route_enregistre(self):
        brut = json.dumps({'jour_0': True, 'jour_1': True, 'matin_debut': '09:00', 'matin_fin': '12:00', 'apres_debut': '14:00', 'apres_fin': '17:00',
                           'duree': '60', 'delai_jours': '1', 'nombre': '3', 'horizon': '10'}).encode()
        env = {'HTTP_X_AXIORHUB_USER': 'avocat@example.test', 'HTTP_X_AXIORHUB_ROLE': 'avocat', 'HTTP_ORIGIN': 'https://pilote.example.test',
               'HTTP_X_CSRF_TOKEN': 'j', 'CONTENT_TYPE': 'application/json', 'CONTENT_LENGTH': str(len(brut)), 'wsgi.input': io.BytesIO(brut)}
        with patch('agent.web567.actor', return_value=('avocat@example.test', 'avocat')):
            out = C.api(env, self.desk, {'origin': 'https://pilote.example.test', 'csrf': 'j'}, '/p', 'm56116/creneaux/regles', {}, 'POST')
        self.assertTrue(out['status'].startswith('200'), out['body'])
        self.assertEqual(C.regles(self.desk)['plages'], [['09:00', '12:00'], ['14:00', '17:00']])
        with patch('agent.web567.actor', return_value=('assistant@example.test', 'assistant')):
            out = C.api(env, self.desk, {'origin': 'https://pilote.example.test', 'csrf': 'j'}, '/p', 'm56116/creneaux/regles', {}, 'POST')
        self.assertTrue(out['status'].startswith('403'))

    def test_fenetre_guidee_branchee(self):
        js = (ROOT / 'agent' / 'static' / 'v56116-repondre.js').read_text(encoding='utf-8')
        for attendu in ('Proposer des rendez-vous', 'Accuser réception', 'Demander des pièces', 'Répondre à la question', "role: 'dialog'"):
            self.assertIn(attendu, js)
        v5625 = (ROOT / 'agent' / 'static' / 'v5625.js').read_text(encoding='utf-8')
        self.assertIn('window.axh56116Repondre.ouvrir', v5625)
        self.assertIn("intention: guide ? guide.intention : ''", v5625)
        self.assertIn('v56116-repondre.js', (ROOT / 'agent' / 'ui_helpers.py').read_text(encoding='utf-8'))
        from agent import boite5625
        self.assertEqual(boite5625.INTENTIONS, ('rendez_vous', 'accuse_reception', 'pieces', 'question'))

    @unittest.skipUnless(shutil.which('node'), 'Node.js indisponible')
    def test_logique_de_la_fenetre(self):
        script = ("var m=require(%s);console.log(JSON.stringify([m.CHOIX.map(function(c){return c.id;}),m.instruction('rendez_vous',' ton cordial '),"
                  "m.instruction('',' seulement '),m.instruction('accuse_reception','')]))") % json.dumps(str(ROOT / 'agent' / 'static' / 'v56116-repondre.js'))
        out = json.loads(subprocess.run(['node', '-e', script], capture_output=True, text=True, timeout=30, check=True).stdout)
        self.assertEqual(out[0], ['rendez_vous', 'accuse_reception', 'pieces', 'question'])
        self.assertEqual(out[1], 'Proposer des rendez-vous au destinataire, avec les créneaux libres de mon agenda. ton cordial')
        self.assertEqual(out[2], 'seulement')
        self.assertEqual(out[3], 'Accuser réception du courriel, sans prendre position sur le fond.')

    def test_traductions(self):
        from agent import ecrans5632 as E
        from agent import envoi56106
        phrases = list(C.MESSAGES.values()) + [envoi56106.MESSAGES['creneau_indisponible'], envoi56106.ETATS['retenu_creneau'],
                                               'Proposer des rendez-vous', 'Vos précisions (facultatif)', 'Préparer avec mes précisions', '3 créneaux', '10 jours suivants']
        for lang in ('en', 'de', 'es'):
            table = E.dictionary(lang)
            self.assertEqual([p for p in phrases if E.phrase(p, table) is None], [], lang)


if __name__ == '__main__':
    unittest.main()
