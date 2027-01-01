"""5.6.120 (lot P) : documents de procédure depuis l'assistant (P1) et destinataire « dominus litis » (P2).

Phrase type reconnue par le code (et variantes sans agenda, sans dominus litis) ; un modèle seul ne déclenche rien ; aucune écriture
avant le geste de l'avocat ; Nextcloud et Google cochés ensemble, échec de Google repris seul (faux agendas) ; brouillon au dominus litis
sans l'accord du client signalé « Accord du client à confirmer » ; un brouillon par client et par dominus litis ; dépôt dans Brouillons sur
un faux serveur IMAP, jamais d'envoi (SMTP interdit) ; ``socket.getaddrinfo`` bloqué hors localhost ; routes, fiche du dossier, export.

Aucun service réel, aucun modèle réel ; données fictives seulement (DURAND, MARTIN, KERVILAC, ZORVAL, DOS-001, example.test)."""
import io
import json
import smtplib
import socket
import unittest
import uuid
from unittest.mock import patch

from dates_relatives import jour, texte_date
from fake_imap440 import FakeIMAP
from test_v5697_dossiers import ADMIN, AVOCATE, JETON, ORIGINE, Base

from agent import dossiers5697 as D, executeur56118 as X, fiche5698 as F, improvements36, missions567, notices440, procedure5632
from agent import procedure56120 as P
from agent.common import Stop, private_json

PHRASE = ('Analyse les documents de procédure ci-joints, note les dates dans mes agendas Nextcloud et Google Agenda, et rédige et affiche les '
          'mails d’information à envoyer à mes clients et au dominus litis.')
SANS_AGENDA = 'Analyse l’avis ci-joint et rédige les mails d’information à mes clients.'
SANS_DOMINUS = 'Analyse les documents de procédure ci-joints, note les dates dans mon agenda Nextcloud et prépare les courriels d’information au client.'
AVIS = ('TRIBUNAL JUDICIAIRE DE VALBRUNE\nRG n° 24/01234 — DURAND c. MARTIN\n\nAVIS DE RENVOI\n\n'
        'L’affaire est renvoyée à l’audience de plaidoirie du %s à 14 heures.\n\n'
        'Calendrier : la clôture de l’instruction est fixée au %s.\n') % (texte_date(jour(90)), texte_date(jour(60)))
NC = {'id': 'nc-cabinet', 'owner': 'cabinet', 'label': 'Nextcloud · cabinet', 'provider': 'nextcloud',
      'config': {'url': 'https://cloud.example.test/remote.php/dav/calendars/cabinet/cabinet/'}, 'enabled': True}
GG = {'id': 'gg-principal', 'owner': 'cabinet', 'label': 'Google · principal', 'provider': 'google',
      'config': {'calendar_id': 'primary', 'external_approved': True}, 'enabled': True}
LOCAUX = ('127.0.0.1', 'localhost', '::1')
_GETADDRINFO = socket.getaddrinfo


def _reseau_interdit(*a, **k):
    raise AssertionError('appel réseau non simulé')


def _resolution(hote, *a, **k):
    if str(hote) not in LOCAUX:
        raise AssertionError('résolution de nom hors localhost : %s' % hote)
    return _GETADDRINFO(hote, *a, **k)


def setUpModule():
    global _rustines
    _rustines = [patch.object(socket.socket, 'connect', _reseau_interdit), patch.object(socket, 'create_connection', _reseau_interdit),
                 patch.object(socket, 'getaddrinfo', _resolution), patch.object(smtplib.SMTP, 'connect', _reseau_interdit),
                 patch.object(smtplib.SMTP, 'send_message', _reseau_interdit), patch.object(smtplib.SMTP, 'sendmail', _reseau_interdit)]   # aucun envoi
    for r in _rustines:
        r.start()


def tearDownModule():
    for r in _rustines:
        r.stop()


class FauxAgendas:
    """Écritures d'agenda simulées : chaque appel est noté ; Google peut être en panne (puis rétabli)."""

    def __init__(self):
        self.appels, self.panne_google = [], False

    def __call__(self, desk, owner, matter, ev, target):
        self.appels.append((target['id'], ev['key']))
        if target['provider'] == 'google' and self.panne_google:
            raise Stop('http_503')
        return {'verified_at': 'essai', 'target': target['label'], 'provider': target['provider'], 'uid': ev['key'][:12]}


# ================================================================================================ P1 : reconnaissance par le code
class Reconnaissance(unittest.TestCase):
    def test_phrase_type_et_variantes(self):
        d = X.procedure_demandee(PHRASE)
        self.assertEqual(d, {'agenda': True, 'fournisseurs': ('nextcloud', 'google'), 'informer': True, 'roles': ('client', 'dominus_litis')})
        self.assertEqual(X.intention_par_motifs(PHRASE), 'documents_procedure')
        sans_agenda = X.procedure_demandee(SANS_AGENDA)
        self.assertEqual((sans_agenda['agenda'], sans_agenda['informer'], sans_agenda['roles']), (False, True, ('client',)))
        sans_dominus = X.procedure_demandee(SANS_DOMINUS)
        self.assertEqual((sans_dominus['fournisseurs'], sans_dominus['roles']), (('nextcloud',), ('client',)))
        agenda_seul = X.procedure_demandee('Inscris les dates dans l’agenda', documents=1)   # pièce jointe au volet : document désigné
        self.assertEqual((agenda_seul['agenda'], agenda_seul['informer'], agenda_seul['roles']), (True, False, ()))
        self.assertEqual(X.procedure_demandee('Analyse ces documents et informe l’assureur de protection juridique', 2)['roles'], ('dominus_litis',))

    def test_ce_qui_n_est_pas_reconnu(self):
        for question, documents in (('Quelles sont les dates dans ce jugement ?', 1),           # une question n'est pas une action
                                    ('Inscris les dates dans l’agenda', 0),                     # aucun document joint ni nommé
                                    ('Écris un courriel à M. Exemple pour lui expliquer simplement son jugement : ce qu’il doit payer, quand, et s’il peut faire appel', 0),      # 5.6.135 : une lettre
                                    ('Rédige une lettre à mon confrère sur le jugement ci-joint', 1),
                                    ('Résume ce jugement ci-joint', 1),                         # ni agenda ni information
                                    ('Prépare un devis d’analyse de CGV à 800 € HT pour DURAND', 1), ('', 3)):
            self.assertIsNone(X.procedure_demandee(question, documents), question)

    def test_intention_fermee_jamais_par_le_modele_seul(self):
        self.assertIn('documents_procedure', X.INTENTIONS)
        self.assertNotIn('documents_procedure', X.INTENTIONS_ACTION)
        self.assertEqual(X.valider_intention('{"intention": "documents_procedure"}'), 'documents_procedure')

        class Modele:
            nom, local, appels = 'double', True, 0

            def classer(self, question, checkpoint):
                Modele.appels += 1
                return '{"intention": "documents_procedure"}'
        # demande sans document ni agenda : le modèle qui choisit l'intention ne déclenche ni plan ni mission
        self.assertIsNone(X.proposer('Va sur le site infogreffe.fr', courriel=False, etats_api_de=lambda a: {}, nav=X.EtatNavigateur(poste=True, sites=()),
                                     moteur=Modele()))
        self.assertEqual(Modele.appels, 1)


# ================================================================================================ base : dossier DOS-001, pièce jointe, faux agendas
class ProcedureBase(Base):
    def setUp(self):
        super().setUp()
        F.ensure_schema(self.desk)
        self.agendas = FauxAgendas()
        for r in (patch('agent.calendar568.effective_targets', lambda desk, owner: [dict(NC), dict(GG)]),
                  patch('agent.calendar568.targets', lambda desk, owner, private=False: [dict(NC), dict(GG)])):
            r.start()
            self.addCleanup(r.stop)
        self.desk.setting('calendar568:google:cabinet', {'connected': 'essai'})
        FakeIMAP.reset()   # faux serveur IMAP (même API qu'imaplib) : aucune connexion, aucune résolution de nom
        r = patch('agent.mailbox.imaplib.IMAP4_SSL', FakeIMAP)
        r.start()
        self.addCleanup(r.stop)
        secret = self.f.base / 'imap.secret'
        secret.write_text('mot-de-passe-fictif')
        secret.chmod(0o600)                       # sous Linux, un secret lisible par d'autres est refusé (comme en production)
        self.f.c['mail'].update({'password_file': str(secret), 'username': 'cabinet'})

    def piece(self, texte=AVIS, nom='avis-renvoi.txt', dossier='DOS-001'):
        return improvements36.upload_attachment(self.desk, texte.encode('utf-8'), nom, matter=dossier)['attachment_id']

    def mission(self, phrase=PHRASE, pieces=None, cle=None, dossier='DOS-001'):
        pieces = [self.piece()] if pieces is None else pieces
        return missions567.create(self.desk, {'instruction': phrase, 'matter': dossier, 'attachments': pieces, 'request_key': cle or uuid.uuid4().hex[:24],
                                              'context': {}}, 'cabinet', 'administrateur')

    def dominus(self, nom='Assurances KERVILAC', courriel='sinistres@kervilac.example.test', reference='SIN-2026-0042', dossier='DOS-001'):
        D.ensure_schema(self.desk)
        D._ajouter_partie(self.desk, dossier, {'nom': nom, 'role': 'dominus_litis', 'courriel': courriel})
        self.desk.db.execute('UPDATE dossier_parties5697 SET reference_sinistre=? WHERE dossier_id=? AND courriel=?', (reference, dossier, courriel))
        self.desk.db.commit()

    def carte(self, m):
        return m['procedure120']['resultat']

    def comptes(self):
        return {t: self.desk.db.execute('SELECT COUNT(*) FROM ' + t).fetchone()[0] for t in ('dp_effects5632', 'dp_drafts5632')}

    def appendes(self):
        return [x for x in FakeIMAP.log if x and x[0] == 'APPEND']

    def brouillons_imap(self):
        return {uid: (m['flags'], m['raw'], m['date']) for uid, m in FakeIMAP.folders['Drafts'].items()}

    def envoyes(self):
        return FakeIMAP.folders['Sent']


# ================================================================================================ P1 : mission depuis le volet, carte unique
class Mission(ProcedureBase):
    def test_phrase_type_plan_et_carte_unique_sans_aucune_ecriture(self):
        self.dominus()
        m = self.mission()
        self.assertEqual((m['kind'], m['id'][:5], m['state']), ('procedure56120', 'p120-', 'prepared'))
        plan = m['procedure120']['plan']
        self.assertEqual(plan['documents'], ['avis-renvoi.txt'])
        self.assertEqual([(a['fournisseur'], a['etat']) for a in plan['agendas']], [('nextcloud', 'pret'), ('google', 'pret')])
        self.assertEqual([(d['role'], d['etat']) for d in plan['destinataires']], [('client', 'pret'), ('dominus_litis', 'accord_a_confirmer')])
        self.assertIn('Rien n’est inscrit ni déposé avant votre geste', ' '.join(m['plan']['steps']))
        r = self.carte(m)
        self.assertEqual((r['titre'], r['envoye'], r['depose']), ('Résultat à valider', False, False))
        self.assertEqual(sorted(d['titre'] for d in r['dates']), ['Audience de plaidoirie', 'Clôture de la procédure'])
        for d in r['dates']:
            self.assertTrue(d['passage'] and d['source'] == 'avis-renvoi.txt', d)       # passage source affiché
            self.assertEqual(sorted(d['cibles']), ['gg-principal', 'nc-cabinet'])        # proposées cochées, rien d'inscrit
            self.assertEqual(d['effets'], {})
        self.assertEqual([(b['role'], b['etat'], b['deposable']) for b in r['brouillons']],
                         [('client', 'a_relire', True), ('dominus_litis', 'a_relire', True)])
        # aucune écriture : ni agenda, ni messagerie, ni effet, ni brouillon enregistré
        self.assertEqual(self.agendas.appels, [])
        self.assertEqual(self.appendes(), [])
        self.assertEqual(self.comptes(), {'dp_effects5632': 0, 'dp_drafts5632': 0})
        audit = [json.loads(x[0]) for x in self.desk.db.execute("SELECT data FROM audit WHERE action='procedure56120_mission'")]
        self.assertEqual(len(audit), 1)
        self.assertNotIn('plaidoirie', json.dumps(audit))                                # aucun contenu au journal
        # relue par la route du volet, la carte est la même
        from agent import web567
        env = {'HTTP_X_AXIORHUB_USER': 'cabinet', 'HTTP_X_AXIORHUB_ROLE': 'administrateur'}
        relue = json.loads(web567.api(env, self.desk, {}, '/p', 'm567/mission', {'id': m['id']}, 'GET')['body'])
        self.assertEqual(relue, m)

    def test_reprise_meme_cle_et_cle_reutilisee(self):
        piece = self.piece()
        cle = uuid.uuid4().hex[:24]
        m1 = self.mission(pieces=[piece], cle=cle)
        self.assertEqual(self.mission(pieces=[piece], cle=cle)['id'], m1['id'])
        with self.assertRaises(Stop) as refus:
            self.mission(SANS_AGENDA, pieces=[piece], cle=cle)
        self.assertEqual(str(refus.exception), 'requete_reutilisee_avec_autres_donnees')

    def test_sans_document_sans_dossier_et_piece_d_un_autre_dossier(self):
        m = self.mission(pieces=[])
        self.assertEqual(m['kind'], 'question')                                           # rien de nommé ni joint : le parcours habituel
        nomme = missions567.create(self.desk, {'instruction': PHRASE, 'matter': 'DOS-001', 'attachments': [], 'request_key': uuid.uuid4().hex[:24],
                                               'context': {}}, 'cabinet', 'administrateur')
        self.assertEqual(nomme['result']['text'], P.MESSAGES['documents_a_joindre'])     # « ci-joints » sans pièce : la carte le demande
        autre = self.piece(dossier='')                                                    # pièce importée sans dossier
        m = self.mission(pieces=[autre])
        self.assertIn(P.MESSAGES['piece_assistant_autre_contexte'], m['result']['text'])
        self.assertEqual(self.desk.db.execute('SELECT COUNT(*) FROM procedure56120').fetchone()[0], 0)

    def test_variante_sans_agenda_aucune_case(self):
        m = self.mission(SANS_AGENDA)
        self.assertEqual(m['procedure120']['plan']['agendas'], [])
        r = self.carte(m)
        self.assertTrue(r['dates'])
        self.assertEqual({tuple(d['cibles']) for d in r['dates']}, {()})
        self.assertEqual([b['role'] for b in r['brouillons']], ['client'])
        with self.assertRaises(Stop) as refus:
            P.inscrire(self.desk, 'cabinet', m['id'], {d['cle']: ['nc-cabinet'] for d in r['dates']}, [], r['revision'], deposit=self.agendas)
        self.assertEqual(str(refus.exception), 'aucune_date_cochee')                     # agenda non demandé : aucune cible permise
        self.assertEqual(self.agendas.appels, [])

    def test_agenda_non_connecte_ou_desactive_dit_avec_le_lien(self):
        with patch('agent.calendar568.effective_targets', lambda desk, owner: []), \
                patch('agent.calendar568.targets', lambda desk, owner, private=False: [dict(NC, enabled=False)]):
            m = self.mission()
        ag = {a['fournisseur']: a for a in m['procedure120']['plan']['agendas']}
        self.assertEqual((ag['nextcloud']['etat'], ag['nextcloud']['lien']), ('desactive', '/parametres?rubrique=connexions#nextcloud56120'))
        self.assertEqual((ag['google']['etat'], ag['google']['lien']), ('non_connecte', '/parametres?rubrique=connexions#assistant-google56120'))
        self.assertIn('assistant pas à pas', ag['google']['message'])
        self.assertTrue(any('Google Agenda non connecté' in x for x in self.carte(m)['reste_a_verifier']))

    def test_google_relie_requis(self):
        self.desk.setting('calendar568:google:cabinet', {})
        m = self.mission()
        ag = {a['fournisseur']: a['etat'] for a in m['procedure120']['plan']['agendas']}
        self.assertEqual(ag, {'nextcloud': 'pret', 'google': 'non_connecte'})


# ================================================================================================ P1 : gestes de l'avocat
class Gestes(ProcedureBase):
    def test_nextcloud_et_google_ensemble_echec_de_google_repris_seul(self):
        m = self.mission()
        r = self.carte(m)
        choix = {d['cle']: ['nc-cabinet', 'gg-principal'] for d in r['dates']}
        self.agendas.panne_google = True
        apres = P.inscrire(self.desk, 'cabinet', m['id'], choix, [], r['revision'], deposit=self.agendas)
        self.assertEqual((apres['inscrites'], apres['echecs']), (2, 2))
        for d in self.carte(apres)['dates']:
            self.assertEqual({t: x['etat'] for t, x in d['effets'].items()}, {'nc-cabinet': 'done', 'gg-principal': 'failed'})
        self.assertTrue(any('en échec' in x and 'Google' in x for x in self.carte(apres)['reste_a_verifier']))
        self.agendas.appels.clear()
        self.agendas.panne_google = False
        r2 = self.carte(apres)
        final = P.inscrire(self.desk, 'cabinet', m['id'], {d['cle']: d['cibles'] for d in r2['dates']}, [], r2['revision'], deposit=self.agendas)
        self.assertEqual(sorted(t for t, _ in self.agendas.appels), ['gg-principal', 'gg-principal'])   # Nextcloud jamais réécrit
        self.assertEqual((final['inscrites'], final['echecs']), (2, 0))
        self.assertEqual(self.appendes(), [])                                              # aucun brouillon déposé par l'inscription

    def test_revision_perimee_et_date_inconnue(self):
        m = self.mission()
        r = self.carte(m)
        with self.assertRaises(Stop) as refus:
            P.inscrire(self.desk, 'cabinet', m['id'], {r['dates'][0]['cle']: ['nc-cabinet']}, [], r['revision'] + 5, deposit=self.agendas)
        self.assertEqual(str(refus.exception), 'mission_modifiee_recharger')
        with self.assertRaises(Stop) as refus:
            P.inscrire(self.desk, 'cabinet', m['id'], {'inconnue': ['nc-cabinet']}, [], r['revision'], deposit=self.agendas)
        self.assertEqual(str(refus.exception), 'evenement_absent')
        # une date écartée et une autre inscrite dans Nextcloud seulement
        une, autre = r['dates']
        apres = P.inscrire(self.desk, 'cabinet', m['id'], {une['cle']: ['nc-cabinet', 'agenda-invente']}, [autre['cle']], r['revision'], deposit=self.agendas)
        self.assertEqual(self.agendas.appels, [('nc-cabinet', une['cle'])])
        self.assertEqual({d['cle']: d['decision'] for d in self.carte(apres)['dates']}, {une['cle']: 'add', autre['cle']: 'ignore'})
        self.assertEqual(P.message('mission_modifiee_recharger'), P.MESSAGES['mission_modifiee_recharger'])

    def test_deposer_dans_brouillons_faux_imap_jamais_envoye(self):
        self.dominus()
        m = self.mission()
        r = self.carte(m)
        client = next(b for b in r['brouillons'] if b['role'] == 'client')
        apres = P.deposer(self.desk, 'cabinet', m['id'], 'client', client['email'])
        self.assertEqual((apres['depot'], apres['envoye']), ('imap_verified', False))
        self.assertEqual(len(self.appendes()), 1)
        uid, (drapeaux, brut, _quand) = next(iter(self.brouillons_imap().items()))
        self.assertIn('\\Draft', drapeaux)
        self.assertIn(b'To: client@example.test', brut)
        self.assertEqual(self.envoyes(), {})                         # rien d'envoyé
        b = next(x for x in self.carte(apres)['brouillons'] if x['role'] == 'client')
        self.assertEqual((b['etat'], b['deposable']), ('imap_verified', False))
        P.deposer(self.desk, 'cabinet', m['id'], 'client', client['email'])                   # second geste : aucun doublon
        self.assertEqual(len(self.appendes()), 1)
        with self.assertRaises(Stop) as refus:
            P.deposer(self.desk, 'cabinet', m['id'], 'dominus_litis', 'inconnu@example.test')
        self.assertEqual(str(refus.exception), 'destinataire_non_confirme')
        with self.assertRaises(Stop) as refus:   # même par l'ancienne route : jamais une adresse de dominus litis devinée
            procedure5632.drafts(self.desk, 'cabinet', m['procedure120']['mission'], [{'role': 'dominus_litis', 'email': 'inconnu@example.test'}])
        self.assertEqual(str(refus.exception), 'destinataire_non_confirme')


# ================================================================================================ P2 : dominus litis
class Dominus(ProcedureBase):
    def test_sans_accord_brouillon_prepare_mais_signale_puis_accord(self):
        self.dominus()
        m = self.mission()
        b = next(x for x in self.carte(m)['brouillons'] if x['role'] == 'dominus_litis')
        self.assertEqual(b['signalement'], 'Accord du client à confirmer')
        self.assertTrue(b['objet'].startswith('[Accord du client à confirmer] '))
        self.assertIn('réf. SIN-2026-0042', b['objet'])                                     # référence du sinistre en objet
        self.assertIn('Audience de plaidoirie', b['corps'])
        for interdit in ('Diligences à venir', 'Documents de procédure reçus', 'avis-renvoi'):   # rien d'autre que les dates sans accord
            self.assertNotIn(interdit, b['corps'])
        self.assertTrue(any('Accord du client à confirmer' in x for x in self.carte(m)['reste_a_verifier']))
        # le dépôt reste possible : le brouillon est signalé en objet et en tête
        P.deposer(self.desk, 'cabinet', m['id'], 'dominus_litis', b['email'])
        _uid, (_d, brut, _q) = next(iter(self.brouillons_imap().items()))
        from email import policy
        from email.parser import BytesParser
        depose = BytesParser(policy=policy.default).parsebytes(brut)
        self.assertTrue(str(depose['Subject']).startswith('[Accord du client à confirmer] '))
        self.assertTrue(depose.get_content().startswith('À RETIRER AVANT ENVOI'))
        # accord donné par l'avocat (fiche du dossier) : brouillon complet, sans signalement
        with self.assertRaises(Stop) as refus:
            P.regler_accord(self.desk, 'assistant@example.test', 'assistant', 'DOS-001', True)
        self.assertEqual(str(refus.exception), 'role_insuffisant')
        P.regler_accord(self.desk, 'cabinet', 'administrateur', 'DOS-001', True)
        b = next(x for x in self.carte(P.carte_mission(self.desk, m['id'], 'cabinet'))['brouillons'] if x['role'] == 'dominus_litis')
        self.assertEqual(b['signalement'], '')
        self.assertFalse(b['objet'].startswith('['))
        self.assertIn('Diligences à venir', b['corps'])
        self.assertIn('Documents de procédure reçus : avis-renvoi.txt', b['corps'])
        self.assertEqual(P.accord_client(self.desk, 'DOS-001')['par'], 'cabinet')

    def test_accord_decoche_par_defaut(self):
        self.assertEqual(P.accord_client(self.desk, 'DOS-001')['accord'], False)
        with self.assertRaises(Stop) as refus:
            P.regler_accord(self.desk, 'cabinet', 'administrateur', 'DOS-001', 'oui')
        self.assertEqual(str(refus.exception), 'accord_valeur_invalide')

    def test_plusieurs_clients_et_dominus_un_brouillon_chacun(self):
        self.dominus()
        self.dominus('Groupe ZORVAL (société mère)', 'juridique@zorval.example.test', '')
        D._ajouter_partie(self.desk, 'DOS-001', {'nom': 'Madame MARTIN', 'role': 'client', 'courriel': 'martin@example.test'})
        self.desk.db.commit()
        m = self.mission()
        r = self.carte(m)
        self.assertEqual(sorted((b['role'], b['email']) for b in r['brouillons']),
                         [('client', 'client@example.test'), ('client', 'martin@example.test'), ('dominus_litis', 'juridique@zorval.example.test'),
                          ('dominus_litis', 'sinistres@kervilac.example.test')])
        for b in r['brouillons']:
            P.deposer(self.desk, 'cabinet', m['id'], b['role'], b['email'])
        self.assertEqual(len(self.brouillons_imap()), 4)
        self.assertEqual(self.desk.db.execute('SELECT COUNT(*) FROM dp_drafts5632').fetchone()[0], 4)
        self.assertEqual(self.envoyes(), {})

    def test_sans_dominus_inscrit_le_plan_le_dit(self):
        m = self.mission()
        dest = m['procedure120']['plan']['destinataires']
        self.assertEqual([(d['role'], d['etat']) for d in dest], [('client', 'pret'), ('dominus_litis', 'absent')])
        self.assertEqual([b['role'] for b in self.carte(m)['brouillons']], ['client'])

    def test_notices440_choisit_le_dominus_et_le_repli_interne(self):
        matter = {'id': 'DOS-001', 'client_name': 'DURAND', 'correspondents': [{'email': 'client@example.test', 'role': 'client'}]}
        profil = notices440.matter_profile(self.desk, 'DOS-001')
        self.assertEqual(notices440._choose_recipient(self.desk, matter, profil)[2], 'interne')
        self.dominus()
        profil = notices440.matter_profile(self.desk, 'DOS-001')
        email, salut, audience = notices440._choose_recipient(self.desk, matter, profil)
        self.assertEqual((email, audience), ('sinistres@kervilac.example.test', 'dominus_litis'))
        from datetime import date
        ev = [{'role': 'plaidoirie', 'roles': ['plaidoirie'], 'date': date.fromisoformat(jour(90).isoformat()), 'time': '14:00', 'specific': True,
               'explicit_year': True}]
        extraction = {'rg': '24/01234', 'jurisdiction': '', 'act_by': ''}
        objet, corps = notices440.compose(self.desk, matter, extraction, ev, 'avis.pdf', 'DURAND', audience, salut, profil)
        self.assertTrue(objet.startswith('[Accord du client à confirmer] '))
        self.assertIn('réf. SIN-2026-0042', objet)
        self.assertIn('À RETIRER AVANT ENVOI', corps)
        P.regler_accord(self.desk, 'cabinet', 'administrateur', 'DOS-001', True)
        profil = notices440.matter_profile(self.desk, 'DOS-001')
        notices440._choose_recipient(self.desk, matter, profil)
        objet, corps = notices440.compose(self.desk, matter, extraction, ev, 'avis.pdf', 'DURAND', 'dominus_litis', salut, profil)
        self.assertFalse(objet.startswith('['))
        self.assertNotIn('À RETIRER AVANT ENVOI', corps)
        self.dominus('Groupe ZORVAL', 'juridique@zorval.example.test', '')                  # deux dominus litis : repli interne
        profil = notices440.matter_profile(self.desk, 'DOS-001')
        self.assertEqual(notices440._choose_recipient(self.desk, matter, profil)[2], 'interne')
        objet, corps = notices440.compose(self.desk, matter, extraction, ev, 'avis.pdf', 'DURAND', 'interne', 'Maître', profil)
        self.assertIn('dominus litis', corps)


# ================================================================================================ fiche du dossier, routes, conversation, export
class Fiche(ProcedureBase):
    def test_role_reference_et_case_dans_la_fiche(self):
        from agent import fiche_ui5698 as UI
        did = self.creer(titre='DURAND c/ MARTIN', client='DURAND', nature='contentieux')['id']
        self.assertEqual(F.GROUPE_DU_ROLE['dominus_litis'], 'dominus')
        recu = F.ajouter_partie(self.desk, AVOCATE, did, {'nom': 'Assurances KERVILAC', 'role': 'dominus_litis', 'courriel': 'sinistres@kervilac.example.test',
                                                         'reference_sinistre': 'SIN-2026-0042'}, uuid.uuid4().hex)
        p = next(x for x in F.parties(self.desk, ADMIN, did)['parties'] if x['id'] == recu['id'])
        self.assertEqual((p['role_libelle'], p['groupe'], p['reference_sinistre']), ('Dominus litis', 'dominus', 'SIN-2026-0042'))
        with self.assertRaises(D.Refus):
            F.ajouter_partie(self.desk, AVOCATE, did, {'nom': 'Mutuelle ZORVAL', 'role': 'dominus_litis', 'reference_sinistre': 'x' * 81}, uuid.uuid4().hex)
        m = next(x for x in __import__('agent.common', fromlist=['load_matters']).load_matters(self.desk.c) if x['id'] == did)
        html = UI.parties_html(self.desk, ADMIN, '/p', m)
        self.assertIn('Dominus litis', html)
        self.assertIn('Réf. SIN-2026-0042', html)
        self.assertIn('Le client autorise l’information du dominus litis', html)
        self.assertIn('data-d97-api="m5632/dp/accord"', html)
        self.assertNotIn('name="accord" checked', html)                                     # décochée par défaut
        self.assertIn('name="reference_sinistre"', html)

    def appel(self, route, data=None, role='administrateur', args=None, owner='cabinet'):
        from agent import web440
        corps = json.dumps(data or {}).encode()
        env = {'HTTP_X_AXIORHUB_USER': owner, 'HTTP_X_AXIORHUB_ROLE': role, 'HTTP_ORIGIN': ORIGINE, 'HTTP_X_CSRF_TOKEN': JETON, 'CONTENT_TYPE': 'application/json',
               'CONTENT_LENGTH': str(len(corps)), 'wsgi.input': io.BytesIO(corps), 'REQUEST_METHOD': 'GET' if data is None else 'POST'}
        out = web440.api(env, self.desk, {'origin': ORIGINE, 'csrf': JETON}, '/p', 'm5632/dp/' + route, args or {}, env['REQUEST_METHOD'])
        self.assertIn(('Cache-Control', 'private, no-store'), out.get('headers') or [])
        return out['status'][:3], json.loads(out['body'])

    def test_routes_carte_inscrire_deposer_accord(self):
        self.dominus()
        m = self.mission()
        statut, carte = self.appel('carte', args={'mission': m['id']})
        self.assertEqual((statut, carte['id']), ('200', m['id']))
        self.assertEqual(self.appel('carte', args={'mission': m['id']}, owner='autre@example.test')[0], '404')
        r = carte['procedure120']['resultat']
        statut, out = self.appel('inscrire', {'mission': m['id'], 'choix': {d['cle']: ['nc-cabinet'] for d in r['dates']}, 'revision': r['revision']},
                                 role='assistant')
        self.assertEqual((statut, out['error']), ('403', 'role_insuffisant'))
        with patch('agent.calendar568.deposit', self.agendas):
            statut, out = self.appel('inscrire', {'mission': m['id'], 'choix': {d['cle']: ['nc-cabinet'] for d in r['dates']}, 'revision': r['revision']})
        self.assertEqual((statut, out['inscrites']), ('200', 2))
        statut, out = self.appel('inscrire', {'mission': m['id'], 'choix': {}, 'revision': 0})
        self.assertEqual((statut, out['message']), ('409', P.MESSAGES['mission_modifiee_recharger']))
        statut, out = self.appel('deposer', {'mission': m['id'], 'role': 'client', 'email': 'client@example.test'})
        self.assertEqual((statut, out['depot']), ('200', 'imap_verified'))
        statut, out = self.appel('accord', {'dossier': 'DOS-001', 'accord': True, 'cle': uuid.uuid4().hex})
        self.assertEqual((statut, out['accord']), ('200', True))
        statut, out = self.appel('accord', {'dossier': 'DOS-001', 'accord': False}, role='assistant')
        self.assertEqual(statut, '403')
        self.assertTrue(P.accord_client(self.desk, 'DOS-001')['accord'])

    def test_conversation_plan_seulement_rien_n_est_fait(self):
        from agent import workspace
        piece = self.piece()
        with patch('agent.model.Model', side_effect=AssertionError('aucun modèle')):
            out = workspace.chat(self.desk, {'question': PHRASE, 'matter': 'DOS-001', 'attachment_ids': [piece]}, None, None, return_result=True)
        self.assertEqual(out['plan56118']['intention'], 'documents_procedure')
        self.assertIn('plan proposé (rien n’est encore fait)', out['answer'])
        self.assertIn('Google Agenda', out['answer'])
        self.assertIn('volet de l’assistant', out['answer'])
        self.assertEqual(self.desk.db.execute("SELECT COUNT(*) FROM sqlite_master WHERE name='dp_missions5632'").fetchone()[0] and
                         self.desk.db.execute('SELECT COUNT(*) FROM dp_missions5632').fetchone()[0], 0)
        self.assertEqual(self.agendas.appels, [])
        self.assertEqual(self.appendes(), [])

    def test_apercu_du_volet_dit_le_plan_avant_l_envoi(self):
        from agent import pilote5613
        out = pilote5613.preview(self.desk, {'instruction': PHRASE, 'matter': 'DOS-001', 'attachments': ['a' * 32], 'context': {}}, 'cabinet')
        self.assertEqual(out['label'], P.LIBELLE)
        self.assertIn('Google Agenda (prêt)', ' '.join(out['reasons']))
        self.assertIn('client', ' '.join(out['reasons']))
        self.assertEqual(self.agendas.appels, [])

    def test_export_de_reversibilite(self):
        from agent import export5688
        tables = {t[2] for t in export5688.tables_exportees()}
        self.assertTrue({'procedure56120', 'dominus56120_accords', 'dossier_parties5697'} <= tables)

    def test_resolution_de_nom_bloquee_hors_localhost(self):
        with self.assertRaises(AssertionError):
            socket.getaddrinfo('mail.example.test', 993)


if __name__ == '__main__':
    unittest.main()
