"""5.6.120 (lot ST) : secrétariat téléphonique par l'IA — standard du cabinet (``agent/standard56120.py``, ``agent/standard_web56120.py``).

Données fictives seulement (DURAND, MARTIN, DOS-001, example.test ; numéros de la tranche fictive +33 1 00 00 00 xx construits à
l'exécution). Aucun service réel : toute résolution de nom hors de la boucle locale lève une erreur, le HTTP sortant d'AxiorHub et SMTP
sont interdits ; Talk et le courriel sont remplacés par des faux qui notent ce qu'ils reçoivent ; la dictée locale est remplacée par une
file de textes (« transcription simulée ») ; les appels passent par le pont factice local (événements signés, en mémoire).
"""
from datetime import datetime, timedelta, timezone
import io
import json
import logging
from pathlib import Path
import socket
import unittest
from unittest.mock import patch
import zipfile

from agent import standard56120 as S, standard_web56120 as W, agenda5634, crm5636, export5688 as X, vault567
from agent.common import Stop, private_json
from agent.desk import Desk
import test_agent as fixtures

LUNDI_10H = datetime(2026, 12, 14, 9, 0, tzinfo=timezone.utc)        # lundi 10 h à Paris (heures d'ouverture)
DIMANCHE = datetime(2026, 12, 13, 9, 0, tzinfo=timezone.utc)
CSRF = 'csrf-fictif-st'
ORIGINE = 'https://cabinet.example.test'
_vrai_getaddrinfo = socket.getaddrinfo


def _getaddrinfo_local(host, *a, **k):
    if str(host) not in ('127.0.0.1', 'localhost', '::1'):
        raise OSError('résolution interdite dans les essais : %s' % host)
    return _vrai_getaddrinfo(host, *a, **k)


def interdit(*a, **k):
    raise AssertionError('réseau interdit dans les essais')


class FauxTalk:
    envoyes = []

    def __init__(self, cfg):
        self.cfg = cfg
        outer = self

        class Http:
            base = 'https://cloud.example.test'

            def request(self, methode, url, corps, entetes, limite):
                outer.envoyes.append((methode, url, corps.decode('utf-8')))
                return b'{"ocs":{"meta":{"statuscode":200},"data":{}}}'
        self.http = Http()

    def find(self, nom):
        return ''

    def create(self, nom):
        return 'salonfictif42'


class Base(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        private_json(self.f.base / 'config.json', self.f.c)
        self.desk = Desk(self.f.c)
        self.addCleanup(self.desk.db.close)
        self.dictees = []
        self.courriels = []
        FauxTalk.envoyes = []
        for p in (patch('socket.getaddrinfo', side_effect=_getaddrinfo_local),
                  patch('agent.common.HTTP.request', side_effect=interdit),
                  patch('smtplib.SMTP', side_effect=interdit), patch('smtplib.SMTP_SSL', side_effect=interdit),
                  patch('agent.audio.dictate', side_effect=self._dicter),
                  patch('agent.talk568.Talk', FauxTalk),
                  patch('agent.connexion5648.send_mail', side_effect=self._courriel),
                  patch('agent.workplan._calendar_urls', return_value=[])):
            p.start()
            self.addCleanup(p.stop)
        S.ensure_schema(self.desk)
        crm5636.schema(self.desk)
        agenda5634.schema(self.desk)

    # ------------------------------------------------------------------ outils
    def _dicter(self, config, brut, genre):
        self.assertEqual(genre, 'audio/wav')
        return {'text': self.dictees.pop(0) if self.dictees else ''}

    def _courriel(self, cfg, a, sujet, texte):
        self.courriels.append((a, sujet, texte))
        return True

    def pont(self, maintenant=LUNDI_10H):
        return S.PontFactice(self.desk, simulation=False, maintenant=maintenant)

    def dire(self, pont, texte):
        self.dictees.append(texte)
        return pont.dire(texte)

    def textes(self, out):
        return [a['texte'] for a in out['actions'] if a['action'] == 'dire']

    def appel(self, ident):
        return self.desk.db.execute('SELECT * FROM standard56120_appels WHERE id=?', (ident,)).fetchone()

    def regler(self, role='administrateur', **valeurs):
        r = S.reglages(self.desk)
        data = {'version': r['version'], **valeurs}
        return S.enregistrer_reglages(self.desk, 'admin@example.test', role, data)

    def message_complet(self, pont, transcription='Bonjour, ici Paul MARTIN, rappelez-moi au sujet du dossier DOS-001.'):
        out = pont.appel_entrant()
        fiche = out['fiche']
        self.dire(pont, 'Je voudrais laisser un message pour maître DURAND')
        self.dire(pont, 'Je m’appelle Paul MARTIN')
        self.dire(pont, 'oui')
        self.dire(pont, 'non')
        rep = self.dire(pont, 'oui')
        self.dictees.append(transcription)
        fin = pont.laisser_message()
        return fiche, rep, fin

    def contact(self, nom='DURAND', n=11):
        numero = S.numero_fictif(n)
        crm5636.save(self.desk, {'kind': 'personne', 'category': 'client', 'name': nom, 'first_name': 'Jeanne', 'phone': numero, 'email': 'jeanne@example.test'})
        return self.desk.db.execute('SELECT id FROM contacts5636 WHERE name=?', (nom,)).fetchone()['id'], numero


# ================================================================================================ accueil au nom du cabinet
class Accueil(Base):
    def test_annonce_ia_explicite_puis_question(self):
        out = self.pont().appel_entrant()
        premier = out['actions'][0]
        self.assertEqual(premier['action'], 'dire')
        for morceau in ('assistante virtuelle du cabinet', 'assistant automatique', 'non une personne', 'aucun conseil juridique'):
            self.assertIn(morceau, premier['texte'])
        self.assertFalse(premier['interruptible'], 'l’annonce de l’IA est lue en entier')
        self.assertEqual(out['actions'][-1]['action'], 'ecouter')
        self.assertTrue(out['actions'][-1]['interruptible'])
        self.assertFalse(out['enregistrement_conversation'])
        self.assertEqual(self.appel(out['fiche'])['annonce_ia'], 1)

    def test_prise_de_message_enregistree_et_transcrite_localement(self):
        fiche, rep, fin = self.message_complet(self.pont())
        actions = [a['action'] for a in rep['actions']]
        self.assertEqual(actions[-1], 'enregistrer')
        annonce = rep['actions'][actions.index('enregistrer') - 1]
        self.assertEqual(annonce['action'], 'dire')
        for morceau in ('enregistré pour être transmis', '30 jours', 'tapez 1', 'transcrit sur le serveur du cabinet'):
            self.assertIn(morceau, annonce['texte'])
        self.assertEqual(rep['actions'][-1]['touche_refus'], '1')
        self.assertEqual(fin['actions'][-1]['action'], 'raccrocher')
        m = self.desk.db.execute('SELECT * FROM standard56120_messages WHERE appel=?', (fiche,)).fetchone()
        self.assertEqual(m['transcription'], 'Bonjour, ici Paul MARTIN, rappelez-moi au sujet du dossier DOS-001.')
        self.assertEqual((m['transcription_source'], m['transcription_etat'], m['audio_present']), ('locale', 'faite', 1))
        fichiers = list((Path(self.f.c['state_dir']) / 'standard56120' / 'audio').iterdir())
        self.assertEqual([p.name for p in fichiers], [m['audio_fichier']], 'seul le message est enregistré, jamais la conversation')
        a = self.appel(fiche)
        self.assertEqual((a['nom'], a['motif'], a['etat']), ('Paul MARTIN', 'message', 'a_rappeler'))
        self.assertEqual(a['numero_rappel'], S.numero_fictif(42))
        conv = json.loads(a['conversation'])
        self.assertTrue(any(t['qui'] == 'appelant' and 'Paul MARTIN' in t['texte'] for t in conv))
        tache = self.desk.db.execute('SELECT title, status FROM tasks WHERE id=?', (a['tache'],)).fetchone()
        self.assertEqual(tache['status'], 'open')
        self.assertNotIn(S.numero_fictif(42), tache['title'], 'numéro masqué dans le titre de la tâche')

    def test_dossier_probable_propose_jamais_rattache_sans_geste(self):
        pont = self.pont()
        fiche = pont.appel_entrant()['fiche']
        self.dire(pont, 'Je souhaite un rappel')
        self.dire(pont, 'Paul MARTIN')
        self.dire(pont, 'oui')
        self.dire(pont, 'C’est pour le dossier DOS-001')
        a = self.appel(fiche)
        self.assertEqual((a['dossier_propose'], a['dossier']), ('DOS-001', ''))
        with self.assertRaises(Stop) as ctx:
            S.rattacher(self.desk, 'avocat@example.test', 'avocat', fiche, 'DOS-999')
        self.assertEqual(str(ctx.exception), 'dossier_introuvable')
        S.rattacher(self.desk, 'avocat@example.test', 'avocat', fiche, 'DOS-001')
        self.assertEqual(self.appel(fiche)['dossier'], 'DOS-001')

    def test_appel_d_un_dossier_masque_introuvable(self):
        pont = self.pont()
        fiche = pont.appel_entrant()['fiche']
        pont.raccrocher()
        S.rattacher(self.desk, 'admin@example.test', 'administrateur', fiche, 'DOS-001')
        with patch.object(S, '_visibles', return_value=frozenset({'DOS-001'})):
            for action in (lambda: S.creer_tache(self.desk, 'assistant@example.test', 'assistant', fiche),
                           lambda: S.marquer_traite(self.desk, 'assistant@example.test', 'assistant', fiche)):
                with self.assertRaises(Stop) as ctx:
                    action()
                self.assertEqual(str(ctx.exception), 'appel_introuvable')
            self.assertEqual(S.appels(self.desk, 'assistant@example.test', 'assistant'), [])

    def test_aucun_conseil_aucun_secret_detresse(self):
        pont = self.pont()
        pont.appel_entrant()
        out = self.dire(pont, 'Est-ce que je peux licencier mon salarié ?')
        self.assertIn(S.PAS_DE_CONSEIL, self.textes(out))
        pont2 = self.pont()
        pont2.appel_entrant(S.numero_fictif(43))
        out = self.dire(pont2, 'Où en est le dossier de monsieur ZORVAL, est-il client ?')
        self.assertIn(S.SECRET, self.textes(out))
        self.assertFalse(any('ZORVAL' in t for t in self.textes(out)), 'l’assistante ne confirme jamais un client')
        pont3 = self.pont()
        fiche3 = pont3.appel_entrant(S.numero_fictif(44))['fiche']
        out = self.dire(pont3, 'Au secours, je suis en danger')
        self.assertIn(S.DETRESSE, self.textes(out))
        self.assertEqual(self.appel(fiche3)['urgence'], 1)

    def test_informations_publiques_reglees(self):
        self.regler(informations={'adresse': '1 rue KERVILAC, 75000 Paris', 'horaires': '', 'acces': '', 'pieces': ''})
        pont = self.pont()
        pont.appel_entrant()
        out = self.dire(pont, 'Quelle est votre adresse ?')
        self.assertTrue(any('1 rue KERVILAC' in t for t in self.textes(out)))
        self.assertIn(S.QUESTION_NOM, self.textes(out))

    def test_touche_0_clavier_et_touche_1_rappel_sans_message(self):
        pont = self.pont()
        pont.appel_entrant()
        out = pont.touche('0')
        self.assertEqual(out['actions'][-1]['source'], 'touches')
        out = pont.touche('2')
        self.assertEqual(out['actions'][-1]['action'], 'enregistrer')
        out = pont.touche('1')
        self.assertIn(S.RAPPEL_SANS_MESSAGE, self.textes(out))
        self.assertEqual(self.desk.db.execute('SELECT COUNT(*) FROM standard56120_messages').fetchone()[0], 0)

    def test_texte_deja_transcrit_refuse_hors_pont_factice(self):
        pont = self.pont()
        pont.appel_entrant()
        with self.assertRaises(Stop) as ctx:
            pont.envoyer({'type': 'tour', 'texte_simule': 'transcrit ailleurs'})
        self.assertEqual(str(ctx.exception), 'evenement_invalide')

    def test_signature_et_origine_controlees(self):
        pont = self.pont()
        with self.assertRaises(Stop) as ctx:
            pont.envoyer({'type': 'appel', 'de': S.numero_fictif(45)}, jeton='0' * 64)
        self.assertEqual(str(ctx.exception), 'signature_fonoster_refusee')


# ================================================================================================ créneau « à confirmer »
class Creneaux(Base):
    def setUp(self):
        super().setUp()
        agenda5634.create(self.desk, {'title': 'Audience KERVILAC', 'kind': 'audience', 'reminders': []}, 'cabinet',
                          when=(LUNDI_10H + timedelta(days=10), LUNDI_10H + timedelta(days=10, hours=1), False))

    def demander(self, n):
        pont = self.pont()
        fiche = pont.appel_entrant(S.numero_fictif(n))['fiche']
        self.dire(pont, 'Je voudrais un rendez-vous')
        self.dire(pont, 'MARTIN')
        self.dire(pont, 'oui')
        out = self.dire(pont, 'non')
        return pont, fiche, out

    def test_creneau_libre_propose_note_a_confirmer_et_plus_propose(self):
        pont, fiche, out = self.demander(50)
        propose = [t for t in self.textes(out) if t.startswith('Je peux vous proposer un rendez-vous')]
        self.assertEqual(len(propose), 1)
        out = self.dire(pont, 'oui, ça me va')
        self.assertIn(S.CRENEAU_NOTE, self.textes(out))
        c = self.desk.db.execute('SELECT * FROM standard56120_creneaux WHERE appel=?', (fiche,)).fetchone()
        self.assertEqual(c['etat'], 'a_confirmer')
        ev = self.desk.db.execute('SELECT title, status FROM agenda5634 WHERE id=?', (c['evenement'],)).fetchone()
        self.assertTrue(ev['title'].startswith('À confirmer'))
        _p2, _f2, out2 = self.demander(51)
        propose2 = [t for t in self.textes(out2) if t.startswith('Je peux vous proposer un rendez-vous')]
        self.assertEqual(len(propose2), 1)
        self.assertNotIn(c['libelle'], propose2[0], 'un créneau « à confirmer » n’est plus proposé à un autre appelant')

    def test_l_avocat_confirme_ou_refuse(self):
        pont, fiche, _out = self.demander(52)
        self.dire(pont, 'oui')
        c = self.desk.db.execute('SELECT * FROM standard56120_creneaux WHERE appel=?', (fiche,)).fetchone()
        with self.assertRaises(Stop) as ctx:
            S.decider_creneau(self.desk, 'assistant@example.test', 'assistant', c['id'], 'confirmer')
        self.assertEqual(str(ctx.exception), 'role_insuffisant')
        S.decider_creneau(self.desk, 'avocat@example.test', 'avocat', c['id'], 'confirmer')
        ev = self.desk.db.execute('SELECT title, status FROM agenda5634 WHERE id=?', (c['evenement'],)).fetchone()
        self.assertEqual((ev['title'], ev['status']), ('Rendez-vous pris par téléphone (MARTIN)', 'actif'))
        with self.assertRaises(Stop):
            S.decider_creneau(self.desk, 'avocat@example.test', 'avocat', c['id'], 'refuser')
        pont2, fiche2, _ = self.demander(53)
        self.dire(pont2, 'oui')
        c2 = self.desk.db.execute('SELECT * FROM standard56120_creneaux WHERE appel=?', (fiche2,)).fetchone()
        S.decider_creneau(self.desk, 'avocat@example.test', 'avocat', c2['id'], 'refuser')
        self.assertNotEqual(self.desk.db.execute('SELECT status FROM agenda5634 WHERE id=?', (c2['evenement'],)).fetchone()['status'], 'actif')
        self.assertIsNotNone(self.desk.db.execute('SELECT 1 FROM agenda5634 WHERE id=?', (c2['evenement'],)).fetchone(), 'annulé, jamais effacé')

    def test_agenda_injoignable_aucun_creneau(self):
        with patch('agent.workplan._calendar_urls', return_value=['/calendar/']), patch('agent.workplan._dav', side_effect=Stop('agenda_injoignable')):
            _p, _f, out = self.demander(54)
        self.assertIn(S.SANS_CRENEAU, self.textes(out))


# ================================================================================================ urgence
class Urgence(Base):
    def configurer(self, sms=False):
        self.desk.c['nextcloud'] = {'url': 'https://cloud.example.test', 'username': 'cabinet', 'roots': ['/Dossiers']}
        self.desk.c['smtp'] = {'enabled': True, 'host': 'smtp.example.test'}
        self.regler(notification={'talk': True, 'courriel': 'avocat@example.test', 'sms': sms})

    def test_urgence_previent_par_talk_et_courriel_une_seule_fois_sans_sms(self):
        self.configurer()
        pont = self.pont()
        fiche = pont.appel_entrant()['fiche']
        out = self.dire(pont, 'C’est urgent, mon fils est en garde à vue')
        self.assertIn(S.URGENCE_NOTEE, self.textes(out))
        self.dire(pont, 'Paul MARTIN, c’est vraiment urgent')
        self.assertEqual(len(FauxTalk.envoyes), 1, 'l’avocat est prévenu une seule fois par appel')
        methode, url, corps = FauxTalk.envoyes[0]
        from urllib.parse import parse_qs
        corps = parse_qs(corps)['message'][0]
        self.assertTrue(url.startswith('https://cloud.example.test/ocs/v2.php/apps/spreed/api/v1/chat/salonfictif42'))
        self.assertIn('Appel urgent', corps)
        self.assertIn('garde à vue', corps)
        self.assertIn(S.numero_fictif(42), corps, 'le numéro de rappel est donné à l’avocat')
        self.assertEqual(len(self.courriels), 1)
        self.assertEqual(self.courriels[0][0], 'avocat@example.test')
        self.assertIn('accueil-administratif', self.courriels[0][2])
        notifs = {r['canal']: r['etat'] for r in self.desk.db.execute('SELECT * FROM standard56120_notifications WHERE appel=?', (fiche,))}
        self.assertEqual(notifs, {'talk': 'envoye', 'courriel': 'envoye'}, 'aucun SMS sans réglage')
        a = self.appel(fiche)
        self.assertEqual(a['urgence'], 1)
        self.assertIn('garde_a_vue', json.loads(a['urgence_motifs']))

    def test_sms_seulement_si_regle(self):
        self.configurer(sms=True)
        pont = self.pont()
        fiche = pont.appel_entrant()['fiche']
        self.dire(pont, 'urgent')
        notifs = {r['canal']: r['etat'] for r in self.desk.db.execute('SELECT * FROM standard56120_notifications WHERE appel=?', (fiche,))}
        self.assertEqual(notifs['sms'], 'non_regle', 'aucun service SMS réglé : rien ne part')
        envoyes = []
        with patch.object(S, 'service_sms', return_value='bland'), \
                patch.object(S, '_envoyer_sms', side_effect=lambda d, n, t, c: envoyes.append((n, t)) or ('prepare', '')):
            pont2 = self.pont()
            fiche2 = pont2.appel_entrant(S.numero_fictif(46))['fiche']
            self.dire(pont2, 'urgence')
        self.assertEqual(len(envoyes), 1)
        notifs2 = {r['canal']: r['etat'] for r in self.desk.db.execute('SELECT * FROM standard56120_notifications WHERE appel=?', (fiche2,))}
        self.assertEqual(notifs2['sms'], 'prepare')

    def test_mots_declares_par_le_cabinet(self):
        self.configurer()
        self.regler(mots_urgence=['référé KERVILAC'], regles_urgence=[])
        self.assertEqual(S.urgences(self.desk, 'c’est urgent'), [], 'règle intégrée décochée')
        self.assertEqual(S.urgences(self.desk, 'Il y a un référé Kervilac demain'), ['mot:référé KERVILAC'])

    def test_urgence_dans_le_message_enregistre(self):
        self.configurer()
        fiche, _rep, fin = self.message_complet(self.pont(), transcription='Mon audience est demain matin, c’est urgent.')
        self.assertEqual(self.appel(fiche)['urgence'], 1)
        self.assertEqual(len(FauxTalk.envoyes), 1)
        self.assertIn(S.URGENCE_NOTEE, self.textes(fin))

    def test_politique_des_donnees_refuse_le_courriel_en_local_strict(self):
        self.configurer()
        from agent import data_policy5689 as dp
        with patch.object(dp, 'charger', return_value={'mode': 'local_strict', 'revision': 1, 'regions_admises': [], 'categories_fermees': [],
                                                         'repli_externe': False, 'confidentiel_local': False, 'qualite_minimale': 60,
                                                         'perimetre': '', 'journal_contenu': None, 'explicite': True}):
            pont = self.pont()
            fiche = pont.appel_entrant()['fiche']
            self.dire(pont, 'urgent')
        notifs = {r['canal']: (r['etat'], r['motif']) for r in self.desk.db.execute('SELECT * FROM standard56120_notifications WHERE appel=?', (fiche,))}
        self.assertEqual(notifs['courriel'], ('refuse', 'mode_local_strict'))
        self.assertEqual(self.courriels, [])
        self.assertEqual(notifs['talk'][0], 'envoye', 'Talk : Nextcloud du cabinet (destination locale)')


# ================================================================================================ IA en pause, heures
class Pause(Base):
    def test_ia_en_pause_message_enregistre_sans_conversation(self):
        self.desk.setting('missions567:pause', True)
        self.regler(message_accueil='Bonjour, cabinet DURAND, répondeur.')
        pont = self.pont()
        out = pont.appel_entrant()
        actions = [a['action'] for a in out['actions']]
        self.assertEqual(actions, ['dire', 'dire', 'enregistrer'])
        self.assertEqual(out['actions'][0]['texte'], 'Bonjour, cabinet DURAND, répondeur.')
        self.assertNotIn('ecouter', actions, 'aucune conversation quand l’IA est en pause')
        self.assertEqual(self.appel(out['fiche'])['mode'], 'message')
        self.dictees.append('Rappelez-moi, merci.')
        fin = pont.laisser_message()
        self.assertEqual(fin['actions'][-1]['action'], 'raccrocher')
        self.assertEqual(self.desk.db.execute('SELECT transcription FROM standard56120_messages').fetchone()[0], 'Rappelez-moi, merci.')

    def test_hors_heures_d_ouverture_message_seul(self):
        out = self.pont(DIMANCHE).appel_entrant()
        self.assertEqual([a['action'] for a in out['actions']], ['dire', 'dire', 'enregistrer'])
        self.assertEqual(json.loads(self.appel(out['fiche'])['contexte'])['raison_message'], 'hors_horaires')

    def test_simulateur_pendant_les_heures_par_defaut(self):
        out = S.simulation_demarrer(self.desk, 'avocat@example.test', 'avocat', maintenant=DIMANCHE)
        self.assertEqual(out['actions'][-1]['action'], 'ecouter')
        self.assertEqual(self.appel(out['fiche'])['simulation'], 1)
        with self.assertRaises(Stop):
            S.simulation_demarrer(self.desk, 'assistant@example.test', 'assistant')


# ================================================================================================ conservation
class Conservation(Base):
    def test_conservation_proposee_jamais_executee_seule(self):
        fiche, _r, _f = self.message_complet(self.pont())
        m = self.desk.db.execute('SELECT * FROM standard56120_messages WHERE appel=?', (fiche,)).fetchone()
        chemin = Path(self.f.c['state_dir']) / 'standard56120' / 'audio' / m['audio_fichier']
        plus_tard = datetime.now(timezone.utc) + timedelta(days=31)
        self.assertEqual(S.echeances(self.desk), [])
        self.assertEqual([x['id'] for x in S.echeances(self.desk, plus_tard)], [m['id']])
        with patch.object(S, '_maintenant', return_value=plus_tard):   # affichages et lectures après l'échéance : rien n'est supprimé
            for vue in ('appels', 'messages', 'appeler', 'reglages'):
                W.page(self.desk, {'csrf': CSRF}, '/p', {'HTTP_X_AXIORHUB_ROLE': 'administrateur', 'HTTP_X_AXIORHUB_USER': 'admin@example.test'}, {'vue': vue})
            S.etat(self.desk, 'admin@example.test', 'administrateur')
        self.assertTrue(chemin.is_file(), 'aucune suppression automatique')
        with self.assertRaises(Stop) as ctx:
            S.supprimer_audios(self.desk, 'admin@example.test', 'administrateur', [m['id']], confirme=False, maintenant=plus_tard)
        self.assertEqual(str(ctx.exception), 'confirmation_requise')
        with self.assertRaises(Stop) as ctx:
            S.supprimer_audios(self.desk, 'avocat@example.test', 'avocat', [m['id']], confirme=True, maintenant=plus_tard)
        self.assertEqual(str(ctx.exception), 'reserve_administrateur')
        with self.assertRaises(Stop) as ctx:
            S.supprimer_audios(self.desk, 'admin@example.test', 'administrateur', [m['id']], confirme=True)
        self.assertEqual(str(ctx.exception), 'audio_non_echu')
        self.assertTrue(chemin.is_file())
        out = S.supprimer_audios(self.desk, 'admin@example.test', 'administrateur', [m['id']], confirme=True, maintenant=plus_tard)
        self.assertEqual(out['supprimes'], 1)
        self.assertFalse(chemin.exists())
        apres = self.desk.db.execute('SELECT * FROM standard56120_messages WHERE id=?', (m['id'],)).fetchone()
        self.assertEqual((apres['audio_present'], apres['transcription']), (0, m['transcription']), 'la transcription reste')

    def test_duree_reglable_7_a_365_et_garder_avec_le_dossier(self):
        for mauvais in (6, 366):
            with self.assertRaises(Stop) as ctx:
                self.regler(conservation_jours=mauvais)
            self.assertEqual(str(ctx.exception), 'conservation_invalide')
        self.regler(conservation_jours=7)
        fiche, _r, _f = self.message_complet(self.pont())
        mid = self.desk.db.execute('SELECT id FROM standard56120_messages WHERE appel=?', (fiche,)).fetchone()[0]
        huit = datetime.now(timezone.utc) + timedelta(days=8)
        self.assertEqual(len(S.echeances(self.desk, huit)), 1)
        S.conserver(self.desk, 'avocat@example.test', 'avocat', mid)
        self.assertEqual(S.echeances(self.desk, huit), [], 'gardé avec le dossier : plus proposé')
        with self.assertRaises(Stop):
            self.regler(role='avocat', conservation_jours=30)

    def test_reglages_version_409(self):
        r = S.reglages(self.desk)
        self.regler(conservation_jours=60)
        with self.assertRaises(Stop) as ctx:
            S.enregistrer_reglages(self.desk, 'admin@example.test', 'administrateur', {'version': r['version'], 'conservation_jours': 90})
        self.assertEqual(str(ctx.exception), 'reglages_modifies_recharger')
        self.assertEqual(S.STATUTS['reglages_modifies_recharger'], '409 Conflict')


# ================================================================================================ appels programmés
class Programmes(Base):
    def donnees(self, **extra):
        jour = LUNDI_10H.date().isoformat()
        return {'objet': 'confirmer_rdv', 'texte': 'Le cabinet confirme votre rendez-vous de jeudi à 15 heures.', 'date': jour,
                'debut': '09:30', 'fin': '12:00', 'essais': 2, **extra}

    def test_refus_sans_objet_valide_ni_numero_connu(self):
        cid, numero = self.contact()
        with self.assertRaises(Stop) as ctx:
            S.creer_programme(self.desk, 'avocat@example.test', 'avocat', self.donnees(numero=S.numero_fictif(77)))
        self.assertEqual(str(ctx.exception), 'demarchage_interdit')
        with self.assertRaises(Stop) as ctx:
            S.creer_programme(self.desk, 'avocat@example.test', 'avocat', self.donnees(contact=cid, objet=''))
        self.assertEqual(str(ctx.exception), 'objet_requis')
        with self.assertRaises(Stop) as ctx:
            S.creer_programme(self.desk, 'avocat@example.test', 'avocat', self.donnees(contact=cid, texte='court'))
        self.assertEqual(str(ctx.exception), 'texte_requis')
        with self.assertRaises(Stop) as ctx:
            S.creer_programme(self.desk, 'avocat@example.test', 'avocat', self.donnees(contact=cid, debut='07:00'))
        self.assertEqual(str(ctx.exception), 'plage_invalide')
        pid = S.creer_programme(self.desk, 'assistant@example.test', 'assistant', self.donnees(contact=cid))['programme']
        with self.assertRaises(Stop) as ctx:
            S.lancer_programme(self.desk, 'avocat@example.test', 'avocat', pid, maintenant=LUNDI_10H)
        self.assertEqual(str(ctx.exception), 'appel_non_valide')
        with self.assertRaises(Stop) as ctx:
            S.valider_programme(self.desk, 'assistant@example.test', 'assistant', pid)
        self.assertEqual(str(ctx.exception), 'role_insuffisant')
        S.valider_programme(self.desk, 'avocat@example.test', 'avocat', pid)
        self.desk.db.execute("UPDATE standard56120_programmes SET texte='Texte modifié après la validation de l’avocat.' WHERE id=?", (pid,))
        self.desk.db.commit()
        with self.assertRaises(Stop) as ctx:
            S.lancer_programme(self.desk, 'avocat@example.test', 'avocat', pid, maintenant=LUNDI_10H)
        self.assertEqual(str(ctx.exception), 'validation_perimee')

    def test_lancement_simule_annonce_ia_et_compte_rendu(self):
        cid, numero = self.contact()
        pid = S.creer_programme(self.desk, 'avocat@example.test', 'avocat', self.donnees(contact=cid))['programme']
        S.valider_programme(self.desk, 'avocat@example.test', 'avocat', pid)
        with self.assertRaises(Stop) as ctx:
            S.lancer_programme(self.desk, 'avocat@example.test', 'avocat', pid, simulation=False, maintenant=LUNDI_10H)
        self.assertEqual(str(ctx.exception), 'conversation_non_qualifiee')
        out = S.lancer_programme(self.desk, 'avocat@example.test', 'avocat', pid, reponses=['Oui, je serai là jeudi.', 'non'], maintenant=LUNDI_10H)
        self.assertIn('assistante virtuelle', out['compte_rendu'])
        self.assertIn('assistant automatique', out['compte_rendu'])
        self.assertIn('Oui, je serai là jeudi.', out['compte_rendu'])
        self.assertIn('Le cabinet confirme votre rendez-vous', out['compte_rendu'])
        p = self.desk.db.execute('SELECT * FROM standard56120_programmes WHERE id=?', (pid,)).fetchone()
        self.assertEqual((p['etat'], p['essais']), ('termine', 1))
        a = self.appel(p['appel'])
        self.assertEqual((a['sens'], a['simulation'], a['annonce_ia']), ('sortant', 1, 1))

    def test_plage_horaire_et_arret_sur_demande(self):
        cid, numero = self.contact()
        pid = S.creer_programme(self.desk, 'avocat@example.test', 'avocat', self.donnees(contact=cid))['programme']
        S.valider_programme(self.desk, 'avocat@example.test', 'avocat', pid)
        p = self.desk.db.execute('SELECT * FROM standard56120_programmes WHERE id=?', (pid,)).fetchone()
        with self.assertRaises(Stop) as ctx:
            S.verifier_lancement(self.desk, p, DIMANCHE)
        self.assertEqual(str(ctx.exception), 'hors_plage_appels')
        S.verifier_lancement(self.desk, p, LUNDI_10H)
        out = S.lancer_programme(self.desk, 'avocat@example.test', 'avocat', pid, reponses=['Stop, ne m’appelez plus.'], maintenant=LUNDI_10H)
        self.assertIn(S.SORTANT_OPPOSITION, out['compte_rendu'])


# ================================================================================================ pilotage réel, écran, API
class Ecran(Base):
    def env(self, role='administrateur', corps=None):
        brut = json.dumps(corps or {}).encode('utf-8')
        env = {'REQUEST_METHOD': 'POST', 'CONTENT_TYPE': 'application/json', 'CONTENT_LENGTH': str(len(brut)), 'wsgi.input': io.BytesIO(brut),
               'HTTP_ORIGIN': ORIGINE, 'HTTP_X_CSRF_TOKEN': CSRF, 'HTTP_X_AXIORHUB_ROLE': role, 'HTTP_X_AXIORHUB_USER': role + '@example.test'}
        return env

    def api(self, route, corps=None, role='administrateur', methode='POST', args=None):
        rep = W.api(self.env(role, corps), self.desk, {'origin': ORIGINE, 'csrf': CSRF}, '/p', S.PREFIXE + route, args or {}, methode)
        return rep['status'], (json.loads(rep['body']) if 'json' in rep['kind'] else rep['body'])

    def test_conversation_reelle_bientot_disponible(self):
        self.assertFalse(S.QUALIFIE)
        self.assertFalse(S.qualifie())
        from agent import fonoster56119 as F
        self.desk.c['reception'] = {'telephone_enabled': True, 'administrative_scope_approved': True, 'moteur': 'fonoster'}
        env = F._requete_interne('a' * 64, {'version': 1, 'type': 'appel', 'appel': 'reel-0001', 'de': S.numero_fictif(9)})
        rep = S.webhook(self.desk, env)
        self.assertEqual(rep['status'], '503 Service Unavailable')
        self.assertEqual(json.loads(rep['body'])['error'], 'conversation_non_qualifiee')
        self.assertEqual(self.desk.db.execute('SELECT COUNT(*) FROM standard56120_appels').fetchone()[0], 0)
        statut, corps = self.api('appeler', {'numero': S.numero_fictif(9)}, role='avocat')
        self.assertEqual((statut, corps['error']), ('503 Service Unavailable', 'conversation_non_qualifiee'))

    def test_page_quatre_rubriques_et_bientot_disponible(self):
        auth = {'csrf': CSRF}
        envadm = {'HTTP_X_AXIORHUB_ROLE': 'administrateur', 'HTTP_X_AXIORHUB_USER': 'admin@example.test'}
        html = W.page(self.desk, auth, '/p', envadm, {})
        for libelle in ('Appels', 'Messages', 'Appeler', 'Réglages'):
            self.assertIn('>%s</a>' % libelle, html)
        self.assertIn('Bientôt disponible', html)
        self.assertIn('st120-simulateur', html)
        reg = W.vue_reglages(self.desk, 'admin@example.test', 'administrateur', '/p', envadm)
        self.assertIn('id="telephonie56120"', reg, 'carte « Accueil téléphonique » du lot FO')
        self.assertIn('id="st120-reglages"', reg)
        self.assertIn('Réservé à l’administrateur.', W.vue_reglages(self.desk, 'assistant@example.test', 'assistant', '/p', {}))
        self.assertNotIn('st120-simulateur', W.vue_appels(self.desk, 'assistant@example.test', 'assistant', '/p'))

    def test_droits_des_routes(self):
        self.assertTrue(W.allowed('assistant', 'GET', S.PREFIXE + 'appels'))
        self.assertTrue(W.allowed('assistant', 'POST', S.PREFIXE + 'programme/creer'))
        self.assertFalse(W.allowed('assistant', 'POST', S.PREFIXE + 'programme/valider'))
        self.assertFalse(W.allowed('assistant', 'POST', S.PREFIXE + 'simulation/demarrer'))
        self.assertFalse(W.allowed('avocat', 'POST', S.PREFIXE + 'conservation/supprimer'))
        self.assertFalse(W.allowed('avocat', 'POST', S.PREFIXE + 'reglages'))
        self.assertTrue(W.allowed('administrateur', 'POST', S.PREFIXE + 'reglages'))
        statut, corps = self.api('simulation/demarrer', {}, role='assistant')
        self.assertEqual(statut, '403 Forbidden')
        self.assertTrue(corps['message'])

    def test_simulation_par_l_api_et_audio(self):
        statut, d = self.api('simulation/demarrer', {'ignorer_horaires': True}, role='avocat')
        self.assertEqual(statut, '200 OK')
        fiche = d['fiche']
        for texte in ('Je laisse un message', 'MARTIN', 'oui', 'non', 'oui'):
            statut, d = self.api('simulation/tour', {'fiche': fiche, 'texte': texte}, role='avocat')
            self.assertEqual(statut, '200 OK', d)
        statut, d = self.api('simulation/tour', {'fiche': fiche, 'message': 'Message fictif pour DURAND.'}, role='avocat')
        self.assertTrue(d['termine'])
        m = self.desk.db.execute('SELECT * FROM standard56120_messages').fetchone()
        self.assertEqual((m['transcription'], m['transcription_source']), ('Message fictif pour DURAND.', 'simulation'))
        self.assertEqual(self.dictees, [])
        rep = W.api({'HTTP_X_AXIORHUB_ROLE': 'assistant', 'HTTP_X_AXIORHUB_USER': 'assistant@example.test'}, self.desk, {'csrf': CSRF}, '/p',
                    S.PREFIXE + 'audio', {'id': m['id']}, 'GET')
        self.assertEqual(rep['kind'], 'audio/wav')
        self.assertTrue(rep['body'].startswith(b'RIFF'))
        a = self.appel(fiche)
        self.assertEqual((a['simulation'], a['tache']), (1, ''), 'appel simulé : aucune tâche créée')


# ================================================================================================ secrets, journaux, export
class Secrets(Base):
    def test_secrets_absents_des_journaux_et_de_l_export(self):
        coffre = Path(self.f.c['state_dir']) / 'vault' / 'connectors567'
        sip_id, sip_mdp, jeton = 'identifiant-sip-fictif-st', 'motdepasse-sip-fictif-st', 'b' * 64
        self.desk.c['reception'] = {'moteur': 'fonoster', 'sip_domaine': 'sip.example.test',
                                    'sip_identifiant_file': vault567.write(coffre / 'sip-id.secret', sip_id),
                                    'sip_mot_de_passe_file': vault567.write(coffre / 'sip-mdp.secret', sip_mdp),
                                    'fonoster_jeton_file': vault567.write(coffre / 'jeton.secret', jeton)}
        portable = S.numero_fictif(88)
        self.desk.c['nextcloud'] = {'url': 'https://cloud.example.test', 'username': 'cabinet', 'roots': ['/Dossiers']}
        self.desk.c['smtp'] = {'enabled': True, 'host': 'smtp.example.test'}
        self.regler(notification={'talk': True, 'courriel': 'avocat@example.test', 'sms': True, 'sms_numero': portable})
        self.assertNotIn(portable, json.dumps(S.reglages(self.desk)), 'portable rangé au coffre, jamais en clair dans les réglages')
        traces = io.StringIO()
        gestionnaire = logging.StreamHandler(traces)
        racine = logging.getLogger()
        ancien = racine.level
        racine.addHandler(gestionnaire)
        racine.setLevel(logging.DEBUG)
        try:
            pont = self.pont()
            fiche = pont.appel_entrant()['fiche']
            self.dire(pont, 'C’est urgent')
            self.dire(pont, 'Paul MARTIN')
            self.dire(pont, 'oui')
            self.dire(pont, 'non')
            self.dire(pont, 'oui')
            self.dictees.append('Message fictif.')
            pont.laisser_message()
        finally:
            racine.removeHandler(gestionnaire)
            racine.setLevel(ancien)
        self.assertEqual(self.appel(fiche)['urgence'], 1)
        appelant = S.numero_fictif(42)
        audit = ' '.join(json.dumps(json.loads(r[0]), ensure_ascii=False) for r in self.desk.db.execute('SELECT data FROM audit'))
        self.assertIn('standard56120_appel', ' '.join(r[0] for r in self.desk.db.execute('SELECT action FROM audit')))
        for secret in (sip_id, sip_mdp, jeton, portable, appelant):
            self.assertNotIn(secret, audit)
            self.assertNotIn(secret, traces.getvalue())
        self.assertIn(S.masquer(appelant), audit, 'numéro masqué dans le journal')
        html = W.page(self.desk, {'csrf': CSRF}, '/p', {'HTTP_X_AXIORHUB_ROLE': 'administrateur'}, {'vue': 'reglages'})
        for secret in (sip_id, sip_mdp, jeton, portable):
            self.assertNotIn(secret, html)
        dest = Path(self.f.base) / 'export-st.zip'
        meta, _ = X.construire(self.desk, dest, {'documents': False, 'dossiers_reserves': 'exclure'})
        with zipfile.ZipFile(dest) as z:
            noms = z.namelist()
            contenu = b''.join(z.read(n) for n in noms)
        self.assertIn('accueil_telephonique/appels_du_standard.json', noms)
        self.assertIn('accueil_telephonique/messages_du_standard.json', noms)
        self.assertTrue(any(n.startswith('accueil_telephonique/audio/') for n in noms), 'audio exporté (règle « inclure » par défaut)')
        self.assertIn('Message fictif.'.encode('utf-8'), contenu, 'transcription exportée')
        for secret in (sip_id, sip_mdp, jeton, portable):
            self.assertNotIn(secret.encode('utf-8'), contenu)
        self.assertEqual(meta['audios_du_standard_non_inclus'], [])
        self.regler(audio_export='exclure')
        dest2 = Path(self.f.base) / 'export-st-2.zip'
        X.construire(self.desk, dest2, {'documents': False, 'dossiers_reserves': 'exclure'})
        with zipfile.ZipFile(dest2) as z:
            self.assertFalse(any(n.startswith('accueil_telephonique/audio/') for n in z.namelist()), 'règle « exclure » : pas d’audio')
            self.assertIn('accueil_telephonique/messages_du_standard.json', z.namelist())

    def test_numero_fictif_construit(self):
        self.assertEqual(S.numero_fictif(5), '+' + '33' + '1' + '0' * 6 + '05')


if __name__ == '__main__':
    unittest.main()
