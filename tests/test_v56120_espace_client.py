"""5.6.120, lot EC : espace client (version serveur).

Identifiants des scénarios : EC1_xx (rôle client, invitation, double authentification, contrôle d'accès par objet, « Voir comme ce client »),
EC2_xx (Accueil, Documents, versions publiées, révocation), EC3_xx (échanges écrits et vocaux, transcription locale, propositions internes),
EC4_xx (pièces demandées, informations, commentaires, trois boutons distincts), EC5_xx (honoraires, rendez-vous), ECX (export, rôles).

Données fictives (DURAND, MARTIN, ZORVAL, KERVILAC, DOS-001, DOS-002, example.test). Stockage local temporaire ; tout appel HTTP non simulé
fait échouer l'essai (``test_v5697_gestion``) et toute résolution de nom hors de 127.0.0.1 / localhost / ::1 est refusée ; l'envoi de courriel
est remplacé par un relevé ; aucun modèle d'IA réel (modèle simulé injecté) ; aucun moteur de transcription réel (transcripteur simulé).
"""
import hashlib
import io
import json
import re
import socket
import unittest
from datetime import date, timedelta
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import dates_relatives
import test_v56109_partage_client as tp
from test_v5697_gestion import ADMIN, ASSISTANT, AVOCAT, CLIENT_MAIL, MID, MID2
from agent import espace_client56120 as E, export5688, livrables5689 as liv, partage_client56109 as P, remises5697 as rem, totp5688 as T
from agent.common import Stop, private_json

ORIGINE = 'https://cabinet.example.test'
AUTH = {'origin': ORIGINE, 'csrf': 'jeton', 'prefix': '/p'}
DIRIGEANT = 'kervilac.dirigeant@example.test'
SALARIE = 'kervilac.salarie@example.test'
_resoudre = socket.getaddrinfo


def _local_seulement(hote, *a, **k):
    if str(hote) not in ('127.0.0.1', 'localhost', '::1'):
        raise AssertionError('résolution de nom hors banc refusée : %s' % hote)
    return _resoudre(hote, *a, **k)


class Navigateur:
    """Client HTTP minimal de l'espace client : cookies, formulaires, multipart (appel direct de ``handle``)."""

    def __init__(self, essai):
        self.essai, self.cookies = essai, {}

    def requete(self, methode, chemin, form=None, fichiers=None, origine=ORIGINE, cookies=None):
        chemin, _, query = chemin.partition('?')
        if fichiers is not None:
            limite = 'ec120limite'
            morceaux = []
            for k, v in (form or {}).items():
                morceaux.append(('--%s\r\nContent-Disposition: form-data; name="%s"\r\n\r\n%s\r\n' % (limite, k, v)).encode('utf-8'))
            for k, (nom, raw) in fichiers.items():
                morceaux.append(('--%s\r\nContent-Disposition: form-data; name="%s"; filename="%s"\r\nContent-Type: application/octet-stream\r\n\r\n' % (
                    limite, k, nom)).encode('utf-8') + raw + b'\r\n')
            corps = b''.join(morceaux) + ('--%s--\r\n' % limite).encode()
            ctype = 'multipart/form-data; boundary=' + limite
        else:
            from urllib.parse import urlencode
            corps = urlencode(form or {}).encode() if form is not None else b''
            ctype = 'application/x-www-form-urlencoded'
        jar = dict(self.cookies if cookies is None else cookies)
        env = {'REQUEST_METHOD': methode, 'PATH_INFO': chemin, 'QUERY_STRING': query, 'REMOTE_ADDR': '127.0.0.1',
               'HTTP_COOKIE': '; '.join('%s=%s' % kv for kv in jar.items()), 'CONTENT_LENGTH': str(len(corps)), 'CONTENT_TYPE': ctype,
               'wsgi.input': io.BytesIO(corps)}
        if origine:
            env['HTTP_ORIGIN'] = origine
        out = E.handle(env, AUTH, self.essai.desk.c, '/p', chemin, self.essai.desk)
        for nom, valeur in out.get('headers', []):
            if nom == 'Set-Cookie':
                c, _, reste = valeur.partition(';')
                k, _, v = c.partition('=')
                if 'Max-Age=0' in reste:
                    self.cookies.pop(k, None)
                else:
                    self.cookies[k] = v
        out['location'] = dict(out.get('headers', [])).get('Location', '')
        if isinstance(out.get('body'), str):
            out['texte'] = out['body']
        return out

    def get(self, chemin, **k):
        return self.requete('GET', chemin, **k)

    def post(self, chemin, form=None, **k):
        return self.requete('POST', chemin, form or {}, **k)

    def jeton(self, page):
        m = re.search(r'name="jeton" value="([^"]+)"', page['texte'])
        return m.group(1) if m else ''


class Base(tp.Base):
    def setUp(self):
        super().setUp()
        p = patch('socket.getaddrinfo', side_effect=_local_seulement)
        p.start()
        self.addCleanup(p.stop)
        self.courriels = []
        p = patch('agent.connexion5648.send_mail', side_effect=lambda cfg, to, sujet, corps: self.courriels.append((to, sujet, corps)) or True)
        p.start()
        self.addCleanup(p.stop)
        self.pas = 10_000_000
        p = patch.object(T, 'step_of', lambda at=None: self.pas)
        p.start()
        self.addCleanup(p.stop)
        E.ensure_schema(self.desk)
        self.desk.setting(E.REGLAGE, {'actif': True})
        # KERVILAC : deux personnes d'une même société, contacts du dossier DOS-001 (dirigeant) et DOS-002 (salarié)
        matters = json.loads(open(self.f.matter_file, encoding='utf-8').read())
        matters[0]['correspondents'] += [{'email': DIRIGEANT, 'role': 'client', 'name': 'KERVILAC Dirigeant'}]
        matters[1]['correspondents'] += [{'email': SALARIE, 'role': 'client', 'name': 'KERVILAC Salarié'}, {'email': DIRIGEANT, 'role': 'client'}]
        matters[1].pop('reserve', None)
        private_json(self.f.matter_file, matters)
        from agent import membres5650
        membres5650.set_reserve(self.f.c['state_dir'], MID2, [])

    # ------------------------------------------------------------------ cabinet
    def inviter(self, courriel=CLIENT_MAIL, mid=MID, rubriques=None, qui=AVOCAT, **extra):
        rub = rubriques or {'accueil': True, 'echanges': True, 'documents': True, 'honoraires': True, 'rendezvous': True}
        return E.inviter(self.desk, qui, mid, {'courriel': courriel, 'rubriques': rub, **extra}, self.cle())

    def envoyer(self, inv, canal='courriel', qui=AVOCAT):
        return E.envoyer_invitation(self.desk, qui, inv['id'], {'version': inv['version'], 'canal': canal}, AUTH, '/p')

    def code(self, personne_id, decalage=0):
        db = E.comptes(self.desk.c['state_dir'])
        try:
            secret = T._read_secret(db, E.proprietaire(personne_id))
        finally:
            db.close()
        return T.hotp(T.key_of(secret), self.pas + decalage)

    def client_actif(self, courriel=CLIENT_MAIL, mid=MID, mdp='Valbrune-fictif-2026-cle', **extra):
        """Invitation envoyée, lien ouvert, mot de passe, double authentification : rend (navigateur connecté, invitation, ligne d'accès)."""
        inv = self.inviter(courriel, mid, **extra)
        self.envoyer(inv)
        lien = re.search(r'https://\S+', self.courriels[-1][2]).group(0)
        nav = Navigateur(self)
        chemin = urlsplit(lien).path[len('/p'):] + '?' + urlsplit(lien).query
        page = nav.get(chemin)
        self.assertEqual(page['status'], '200 OK', page.get('texte', '')[:400])
        r = nav.post(chemin, {'password': mdp, 'again': mdp})
        self.assertEqual(r['status'], '303 See Other', r.get('texte', '')[:600])
        self.assertTrue(r['location'].endswith('/espace-client/activation'))
        page = nav.get('/espace-client/activation')
        self.assertIn('<svg', page['texte'])
        self.pas += 1
        r = nav.post('/espace-client/activation', {'jeton': nav.jeton(page), 'code': self.code(inv['personne_id'])})
        self.assertEqual(r['status'], '200 OK', r.get('texte', '')[:600])
        self.assertIn(E.COOKIE, nav.cookies)
        acces = self.desk.db.execute('SELECT * FROM ec_acces56120 WHERE id=?', (inv['acces_id'],)).fetchone()
        return nav, inv, dict(acces)

    def publier(self, acces, doc=None, qui=AVOCAT, **extra):
        doc = doc or self.livrable(mid=acces['matter_id'])
        data = {'document_id': doc[0], 'version_id': doc[1], 'categorie': 'a_lire', **extra}
        return E.publier(self.desk, qui, acces['id'], data, self.cle()), doc

    def personne(self, inv):
        return dict(self.desk.db.execute('SELECT * FROM ec_personnes56120 WHERE id=?', (inv['personne_id'],)).fetchone())


# ============================================================================================== EC1
class Invitation(Base):
    def test_EC1_01_espace_desactive_par_defaut(self):
        self.desk.setting(E.REGLAGE, {})
        self.assertTrue(E.reglages(self.desk)['actif'])                  # 5.6.123 : activé par défaut (décision de l'avocat)
        self.desk.setting(E.REGLAGE, {'actif': False})                   # désactivé par l'administrateur : tout reste fermé
        self.assertFalse(E.reglages(self.desk)['actif'])
        with self.assertRaisesRegex(Stop, 'espace_client_desactive'):
            self.inviter()
        r = Navigateur(self).get('/espace-client/connexion')
        self.assertEqual(r['status'], '404 Not Found')

    def test_EC1_02_inviter_prepare_sans_rien_envoyer_et_seulement_un_contact_du_dossier(self):
        inv = self.inviter()
        self.assertEqual(inv['etat'], 'preparee')
        self.assertIn('{lien}', inv['corps'])
        self.assertEqual(self.courriels, [])
        with self.assertRaisesRegex(Stop, 'personne_hors_contacts'):
            self.inviter('inconnu@example.test')
        with self.assertRaisesRegex(Stop, 'personne_hors_contacts'):
            self.inviter(SALARIE, MID)                    # contact d'un autre dossier
        with self.assertRaisesRegex(Stop, 'role_insuffisant'):
            self.inviter(qui=ASSISTANT)
        with patch.object(self.desk, 'origin_context', 'automatic', create=True):
            with self.assertRaisesRegex(Stop, 'action_reservee_a_une_personne'):
                self.inviter()

    def test_EC1_03_courriel_relu_puis_envoye_jeton_hache_seulement(self):
        inv = self.inviter()
        corps = 'Bonjour DURAND,\nVotre espace : {lien}\nCabinet fictif'
        out = E.envoyer_invitation(self.desk, AVOCAT, inv['id'], {'version': inv['version'], 'objet': 'Espace client DOS-001', 'corps': corps}, AUTH, '/p')
        self.assertEqual(out['etat'], 'envoyee')
        to, sujet, texte = self.courriels[-1]
        self.assertEqual((to, sujet), (CLIENT_MAIL, 'Espace client DOS-001'))
        lien = re.search(r'https://\S+', texte).group(0)
        self.assertTrue(lien.startswith(ORIGINE + '/p/espace-client/activer?j='))   # adresse calculée depuis la configuration
        jeton = parse_qs(urlsplit(lien).query)['j'][0]
        db = E.comptes(self.desk.c['state_dir'])
        try:
            lignes = [dict(r) for r in db.execute('SELECT * FROM invitations')]
        finally:
            db.close()
        self.assertEqual(lignes[0]['token_hash'], hashlib.sha256(jeton.encode()).hexdigest())
        self.assertNotIn(jeton, json.dumps(lignes))
        self.assertNotIn(jeton, json.dumps([dict(r) for r in self.desk.db.execute('SELECT * FROM ec_invitations56120')]))
        with self.assertRaisesRegex(Stop, 'invitation_deja_envoyee'):
            self.envoyer(E.invitation_vue(self.desk, inv['id']))
        inv2 = self.inviter()
        with self.assertRaisesRegex(Stop, 'lien_absent_du_courriel'):
            E.envoyer_invitation(self.desk, AVOCAT, inv2['id'], {'version': inv2['version'], 'corps': 'sans lien'}, AUTH, '/p')

    def test_EC1_04_lien_a_transmettre_rendu_une_fois_sans_courriel(self):
        inv = self.inviter()
        out = self.envoyer(inv, canal='lien')
        self.assertIn('/p/espace-client/activer?j=', out['lien_unique'])
        self.assertEqual(self.courriels, [])

    def test_EC1_05_activation_usage_unique_et_double_authentification_obligatoire(self):
        nav, inv, acces = self.client_actif()
        self.assertEqual(self.personne(inv)['etat'], 'active')
        # le même lien ne sert plus
        lien = re.search(r'https://\S+', self.courriels[-1][2]).group(0)
        r = Navigateur(self).get(urlsplit(lien).path[len('/p'):] + '?' + urlsplit(lien).query)
        self.assertEqual(r['status'], '404 Not Found')
        self.assertIn('plus valable', r['texte'])

    def test_EC1_06_lien_expire_refuse(self):
        inv = self.inviter()
        self.envoyer(inv)
        lien = re.search(r'https://\S+', self.courriels[-1][2]).group(0)
        db = E.comptes(self.desk.c['state_dir'])
        db.execute("UPDATE invitations SET expire='2000-01-01T00:00:00+00:00'")
        db.commit()
        db.close()
        r = Navigateur(self).get(urlsplit(lien).path[len('/p'):] + '?' + urlsplit(lien).query)
        self.assertEqual(r['status'], '404 Not Found')

    def test_EC1_07_mot_de_passe_seul_n_ouvre_aucune_session(self):
        nav, inv, acces = self.client_actif()
        nouveau = Navigateur(self)
        r = nouveau.post('/espace-client/connexion', {'ident': CLIENT_MAIL, 'password': 'Valbrune-fictif-2026-cle'})
        self.assertTrue(r['location'].endswith('/espace-client/code'))
        self.assertNotIn(E.COOKIE, nouveau.cookies)                     # aucune session avant le code
        self.assertEqual(nouveau.get('/espace-client/a/%s/accueil' % acces['id'])['status'], '303 See Other')
        page = nouveau.get('/espace-client/code')
        r = nouveau.post('/espace-client/code', {'jeton': nouveau.jeton(page), 'code': '000000'})
        self.assertEqual(r['status'], '401 Unauthorized')
        self.assertNotIn(E.COOKIE, nouveau.cookies)
        self.pas += 1
        r = nouveau.post('/espace-client/code', {'jeton': nouveau.jeton(page), 'code': self.code(inv['personne_id'])})
        self.assertEqual(r['status'], '303 See Other')
        self.assertIn(E.COOKIE, nouveau.cookies)
        self.assertEqual(nouveau.get('/espace-client/a/%s/accueil' % acces['id'])['status'], '200 OK')

    def test_EC1_08_tentatives_limitees_et_reponse_identique_compte_inconnu(self):
        self.client_actif()
        nav = Navigateur(self)
        r1 = nav.post('/espace-client/connexion', {'ident': CLIENT_MAIL, 'password': 'faux-mot-de-passe-123'})
        r2 = nav.post('/espace-client/connexion', {'ident': 'personne@example.test', 'password': 'faux-mot-de-passe-123'})
        self.assertEqual(r1['status'], r2['status'])
        self.assertEqual(r1['texte'].replace(CLIENT_MAIL, 'X'), r2['texte'].replace('personne@example.test', 'X'))
        for _ in range(5):
            r = nav.post('/espace-client/connexion', {'ident': CLIENT_MAIL, 'password': 'faux-mot-de-passe-123'})
        self.assertEqual(r['status'], '429 Too Many Requests')

    def test_EC1_09_formulaire_d_une_autre_origine_refuse(self):
        r = Navigateur(self).post('/espace-client/connexion', {'ident': CLIENT_MAIL, 'password': 'x'}, origine='https://autre.example.test')
        self.assertEqual(r['status'], '403 Forbidden')
        r = Navigateur(self).post('/espace-client/connexion', {'ident': CLIENT_MAIL, 'password': 'x'}, origine=None)
        self.assertEqual(r['status'], '403 Forbidden')

    def test_EC1_10_session_fermee_par_reinitialisation_2fa_revocation_ou_inactivite(self):
        nav, inv, acces = self.client_actif()
        url = '/espace-client/a/%s/accueil' % acces['id']
        self.assertEqual(nav.get(url)['status'], '200 OK')
        db = E.comptes(self.desk.c['state_dir'])
        db.execute("UPDATE sessions SET vu='2000-01-01T00:00:00+00:00'")
        db.commit()
        db.close()
        self.assertEqual(nav.get(url)['status'], '303 See Other')            # 30 minutes d'inactivité
        nav = Navigateur(self)
        nav.post('/espace-client/connexion', {'ident': CLIENT_MAIL, 'password': 'Valbrune-fictif-2026-cle'})
        page = nav.get('/espace-client/code')
        self.pas += 1
        nav.post('/espace-client/code', {'jeton': nav.jeton(page), 'code': self.code(inv['personne_id'])})
        self.assertEqual(nav.get(url)['status'], '200 OK')
        E.reinitialiser_2fa(self.desk, ADMIN, inv['personne_id'], {})
        self.assertEqual(nav.get(url)['status'], '303 See Other')            # double authentification réinitialisée : session fermée
        self.assertEqual(self.personne(inv)['etat'], 'invitee')

    def test_EC1_11_cookie_client_limite_a_l_espace_client(self):
        nav, inv, acces = self.client_actif()
        db = E.comptes(self.desk.c['state_dir'])
        try:
            n = db.execute('SELECT COUNT(*) FROM sessions').fetchone()[0]
        finally:
            db.close()
        self.assertEqual(n, 1)
        page = nav.get('/espace-client/a/%s/accueil' % acces['id'])
        self.assertNotIn('axh_session', json.dumps(page['headers']))
        nav2 = Navigateur(self)
        r = nav2.requete('POST', '/espace-client/activation', {'code': '1'})   # aucune étape : retour à la connexion
        self.assertEqual(r['status'], '303 See Other')
        # le cookie du client n'est posé que pour /espace-client (chemin), HttpOnly, SameSite=Strict
        inv2 = self.inviter(DIRIGEANT)
        self.envoyer(inv2)
        lien = re.search(r'https://\S+', self.courriels[-1][2]).group(0)
        n3 = Navigateur(self)
        ch = urlsplit(lien).path[len('/p'):] + '?' + urlsplit(lien).query
        r = n3.post(ch, {'password': 'mot-de-passe-fictif-KERVILAC', 'again': 'mot-de-passe-fictif-KERVILAC'})
        etape = [v for k, v in r['headers'] if k == 'Set-Cookie'][0]
        self.assertIn('Path=/p/espace-client', etape)
        self.assertIn('HttpOnly', etape)
        self.assertIn('SameSite=Strict', etape)
        self.assertIn('Secure', etape)


class ControleAcces(Base):
    def test_EC1_20_client_A_ne_voit_rien_de_B_refus_identique(self):
        nav_a, inv_a, acc_a = self.client_actif(CLIENT_MAIL, MID)
        nav_b, inv_b, acc_b = self.client_actif(SALARIE, MID2, mdp='mot-de-passe-fictif-KERVILAC-2')
        pub_b, _ = self.publier(acc_b)
        inexistant = nav_a.get('/espace-client/a/ecacc-000000000000000000000000/accueil')
        for chemin in ('/espace-client/a/%s/accueil' % acc_b['id'], '/espace-client/a/%s/documents' % acc_b['id'],
                       '/espace-client/a/%s/doc/%s' % (acc_b['id'], pub_b['id']), '/espace-client/a/%s/doc/%s' % (acc_a['id'], pub_b['id']),
                       '/espace-client/a/%s/doc/%s/fichier?mode=telecharger' % (acc_a['id'], pub_b['id']),
                       '/espace-client/a/%s/doc/%s/fichier?mode=telecharger' % (acc_b['id'], pub_b['id'])):
            r = nav_a.get(chemin)
            self.assertEqual(r['status'], '404 Not Found', chemin)
            self.assertEqual(r['texte'], inexistant['texte'], chemin)          # « inexistant » et « interdit » : même page
        r = nav_a.post('/espace-client/a/%s/message' % acc_b['id'], {'jeton': nav_a.jeton(nav_a.get('/espace-client/a/%s/accueil' % acc_a['id'])), 'texte': 'intrus'})
        self.assertEqual(r['status'], '404 Not Found')
        self.assertEqual(self.desk.db.execute('SELECT COUNT(*) FROM ec_messages56120').fetchone()[0], 0)

    def test_EC1_21_deux_personnes_d_une_meme_societe_acces_separes(self):
        nav_d, inv_d, acc_d = self.client_actif(DIRIGEANT, MID, mdp='mot-de-passe-fictif-dirigeant', societe='KERVILAC SAS (fictive)')
        nav_s, inv_s, acc_s = self.client_actif(SALARIE, MID2, mdp='mot-de-passe-fictif-salarie', societe='KERVILAC SAS (fictive)')
        pub_s, _ = self.publier(acc_s)
        # le dirigeant n'a aucun accès au dossier prud'homal du salarié, même société
        self.assertEqual(nav_d.get('/espace-client/a/%s/accueil' % acc_s['id'])['status'], '404 Not Found')
        self.assertEqual([a['id'] for a in E.acces_de_la_personne(self.desk, inv_d['personne_id'])], [acc_d['id']])
        # inviter le dirigeant sur DOS-002 crée un accès À PART ; les publications du salarié restent invisibles
        inv2 = self.inviter(DIRIGEANT, MID2)
        self.assertEqual(inv2['personne_id'], inv_d['personne_id'])
        self.assertNotEqual(inv2['acces_id'], acc_s['id'])
        acc_d2 = E.acces_client(self.desk, inv_d['personne_id'], inv2['acces_id'], 'documents')
        self.assertEqual(E.publications_visibles(self.desk, acc_d2), [])
        self.assertEqual(nav_d.get('/espace-client/a/%s/doc/%s' % (inv2['acces_id'], pub_s['id']))['status'], '404 Not Found')

    def test_EC1_22_revocation_immediate_relue(self):
        nav, inv, acces = self.client_actif()
        url = '/espace-client/a/%s/accueil' % acces['id']
        self.assertEqual(nav.get(url)['status'], '200 OK')
        with self.assertRaisesRegex(Stop, 'motif_requis'):
            E.revoquer_acces(self.desk, AVOCAT, acces['id'], {'version': acces['version']})
        out = E.revoquer_acces(self.desk, AVOCAT, acces['id'], {'version': acces['version'], 'motif': 'Fin de la relation'})
        self.assertEqual(out['etat'], 'revoque')
        self.assertEqual(nav.get(url)['status'], '404 Not Found')
        evts = [r['evenement'] for r in self.desk.db.execute('SELECT evenement FROM ec_journal56120')]
        self.assertIn('acces_revoque', evts)

    def test_EC1_23_rubrique_non_accordee_refusee(self):
        nav, inv, acces = self.client_actif(rubriques={'accueil': True, 'documents': True})
        self.assertEqual(nav.get('/espace-client/a/%s/honoraires' % acces['id'])['status'], '404 Not Found')
        self.assertEqual(nav.get('/espace-client/a/%s/echanges' % acces['id'])['status'], '404 Not Found')
        self.assertNotIn('Honoraires', nav.get('/espace-client/a/%s/accueil' % acces['id'])['texte'].split('</nav>')[0])

    def test_EC1_24_fin_de_mission_et_documents_gardes(self):
        nav, inv, acces = self.client_actif()
        gardee, _ = self.publier(acces, garder_apres_fin=True)
        autre, _ = self.publier(acces, self.livrable('Note fictive ZORVAL'))
        hier = (P.jour_cabinet(self.desk) - timedelta(days=1)).isoformat()
        demain = (P.jour_cabinet(self.desk) + timedelta(days=30)).isoformat()
        acces = dict(self.desk.db.execute('SELECT * FROM ec_acces56120 WHERE id=?', (acces['id'],)).fetchone())
        E.regler_acces(self.desk, AVOCAT, acces['id'], {'version': acces['version'], 'fin_le': hier, 'documents_jusqu_au': demain})
        self.assertEqual(nav.get('/espace-client/a/%s/accueil' % acces['id'])['status'], '404 Not Found')
        docs = nav.get('/espace-client/a/%s/documents' % acces['id'])
        self.assertEqual(docs['status'], '200 OK')
        self.assertIn('La mission est terminée', docs['texte'])
        self.assertEqual(nav.get('/espace-client/a/%s/doc/%s' % (acces['id'], gardee['id']))['status'], '200 OK')
        self.assertEqual(nav.get('/espace-client/a/%s/doc/%s' % (acces['id'], autre['id']))['status'], '404 Not Found')
        acces = dict(self.desk.db.execute('SELECT * FROM ec_acces56120 WHERE id=?', (acces['id'],)).fetchone())
        E.regler_acces(self.desk, AVOCAT, acces['id'], {'version': acces['version'], 'documents_jusqu_au': ''})
        self.assertEqual(nav.get('/espace-client/a/%s/documents' % acces['id'])['status'], '404 Not Found')

    def test_EC1_25_voir_comme_ce_client_exact_lecture_seule_sans_session(self):
        nav, inv, acces = self.client_actif()
        self.publier(acces)
        E.rediger_etat(self.desk, AVOCAT, acces['id'], {'etape': 'Assignation délivrée à ZORVAL ; audience fixée.', 'prochaine': 'Rédiger les conclusions.'})
        db = E.comptes(self.desk.c['state_dir'])
        sessions = db.execute('SELECT COUNT(*) FROM sessions').fetchone()[0]
        db.close()
        self.desk.db.execute("UPDATE ec_visites56120 SET derniere='2000-01-01T00:00:00+00:00'")
        self.desk.db.commit()
        visites = [dict(r) for r in self.desk.db.execute('SELECT * FROM ec_visites56120')]
        for rubrique in ('accueil', 'documents'):
            vu = E.apercu(self.desk, AVOCAT, acces['id'], rubrique, '/p')
            self.assertIn('Assignation délivrée à ZORVAL' if rubrique == 'accueil' else 'Chronologie DURAND', vu)
            self.assertNotIn('<form', vu)
            self.assertIn('inert', vu)
        db = E.comptes(self.desk.c['state_dir'])
        self.assertEqual(db.execute('SELECT COUNT(*) FROM sessions').fetchone()[0], sessions)       # aucune session ouverte
        db.close()
        self.assertEqual([dict(r) for r in self.desk.db.execute('SELECT * FROM ec_visites56120')], visites)   # aucune visite comptée
        self.assertIn('apercu', [r['evenement'] for r in self.desk.db.execute('SELECT evenement FROM ec_journal56120')])
        # accès révoqué : l'aperçu montre ce que voit la personne (rien)
        acces = dict(self.desk.db.execute('SELECT * FROM ec_acces56120 WHERE id=?', (acces['id'],)).fetchone())
        E.revoquer_acces(self.desk, AVOCAT, acces['id'], {'version': acces['version'], 'motif': 'Essai'})
        self.assertIn(E.NEUTRE, E.apercu(self.desk, AVOCAT, acces['id'], 'accueil', '/p'))

    def test_EC1_26_apercu_meme_texte_que_le_client(self):
        nav, inv, acces = self.client_actif()
        self.publier(acces)
        nav.get('/espace-client/a/%s/accueil' % acces['id'])
        texte = lambda h: re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', h)).strip()
        client = nav.get('/espace-client/a/%s/documents' % acces['id'])['texte']
        contenu = client.split('id="contenu">')[1].split('</main>')[0]
        vu = E.apercu(self.desk, AVOCAT, acces['id'], 'documents', '/p')
        vu = vu.split('</p>', 1)[1]
        self.assertEqual(texte(vu.replace('</div>', '')), texte(contenu))

    def test_EC1_27_cabinet_ne_voit_que_ses_dossiers(self):
        nav, inv, acces = self.client_actif(SALARIE, MID2, mdp='mot-de-passe-fictif-salarie')
        from agent import membres5650
        membres5650.set_reserve(self.f.c['state_dir'], MID2, [AVOCAT[0]])
        autre = ('autre.avocat@example.test', 'avocat')
        with self.assertRaisesRegex(Stop, 'introuvable'):
            E.apercu(self.desk, autre, acces['id'], 'accueil', '/p')
        with self.assertRaisesRegex(Stop, 'introuvable'):
            E.revoquer_acces(self.desk, autre, acces['id'], {'version': 1, 'motif': 'essai'})

    def test_EC1_28_roles_sans_route_client(self):
        self.assertFalse(E.allowed('client', 'GET', 'm56120/espace/dossier/DOS-001'))
        self.assertTrue(E.allowed('assistant', 'GET', 'm56120/espace/dossier/DOS-001'))
        self.assertFalse(E.allowed('assistant', 'POST', 'm56120/espace/acces/x/publier'))
        self.assertTrue(E.allowed('assistant', 'POST', 'm56120/espace/acces/x/repondre'))
        self.assertTrue(E.allowed('avocat', 'POST', 'm56120/espace/acces/x/publier'))
        self.assertFalse(E.allowed('avocat', 'POST', 'm56120/espace/reglages'))
        self.assertFalse(E.allowed('avocat', 'POST', 'm56120/espace/acces/x/inconnu'))
        self.assertFalse(E.allowed('avocat', 'DELETE', 'm56120/espace/dossier/DOS-001'))

    def test_EC1_29_api_du_cabinet_refus_neutre(self):
        out = self.http(E, 'acces/ecacc-inconnu/apercu')
        self.assertEqual(out['status'], '404 Not Found')
        out = self.http(E, 'dossier/%s/inviter' % MID, {'courriel': CLIENT_MAIL, 'rubriques.accueil': True, 'cle': self.cle()}, who=ASSISTANT)
        self.assertEqual(out['status'], '403 Forbidden')
        out = self.http(E, 'dossier/%s/inviter' % MID, {'courriel': CLIENT_MAIL, 'rubriques.accueil': True, 'rubriques.documents': True, 'cle': self.cle()})
        self.assertEqual(out['status'], '200 OK', out['json'])
        self.assertEqual(out['json']['etat'], 'preparee')
        self.assertIn('private, no-store', json.dumps(out['headers']))


# ============================================================================================== EC2
class Documents(Base):
    def test_EC2_01_seule_une_version_approuvee_est_publiable(self):
        nav, inv, acces = self.client_actif()
        doc = self.livrable(approuver=False)
        with self.assertRaisesRegex(Stop, 'version_non_approuvee'):
            self.publier(acces, doc)
        with self.assertRaisesRegex(Stop, 'version_hors_dossier'):
            self.publier(acces, self.livrable(mid=MID2))
        with self.assertRaisesRegex(Stop, 'role_insuffisant'):
            self.publier(acces, qui=ASSISTANT)

    def test_EC2_02_version_publiee_inchangee_apres_modification_interne(self):
        nav, inv, acces = self.client_actif()
        doc, ver, path = self.livrable_fichier(data=b'%PDF-1.4 conclusions fictives DURAND v1')
        pub, _ = self.publier(acces, (doc, ver))
        url = '/espace-client/a/%s/doc/%s/fichier?mode=telecharger' % (acces['id'], pub['id'])
        r = nav.get(url)
        self.assertEqual(r['body'], b'%PDF-1.4 conclusions fictives DURAND v1')
        # le projet interne est modifié (nouvelle version au registre) : la version publiée ne change pas
        self.fichier(path, b'%PDF-1.4 conclusions fictives DURAND v2 interne')
        liv.observe(self.desk, {'service': 'essai_g2', 'object': path.lstrip('/'), 'version': 'v2', 'matter': MID, 'kind': 'conclusions', 'title': 'Conclusions DURAND',
                                'path': path, 'sha256': hashlib.sha256(b'%PDF-1.4 conclusions fictives DURAND v2 interne').hexdigest(), 'size': 10, 'state': 'verified'})
        self.desk.db.commit()
        r = nav.get(url)
        self.assertEqual(r['status'], '404 Not Found')    # le fichier stocké ne correspond plus : jamais servi à la place de la version publiée
        self.assertNotEqual(r.get('body'), b'%PDF-1.4 conclusions fictives DURAND v2 interne')

    def test_EC2_03_nouvelle_version_publiee_affichee_comme_telle_ancienne_consultable(self):
        nav, inv, acces = self.client_actif()
        doc, ver = self.livrable()
        pub1, _ = self.publier(acces, (doc, ver))
        ver2 = self.nouvelle_revision(doc)
        liv.relire(self.desk, doc, ver2, 'valide', AVOCAT[0], 'avocat')
        pub2, _ = self.publier(acces, (doc, ver2))
        docs = nav.get('/espace-client/a/%s/documents' % acces['id'])['texte']
        self.assertIn('Nouvelle version', docs)
        self.assertIn('remplacée', docs)
        ancienne = nav.get('/espace-client/a/%s/doc/%s' % (acces['id'], pub1['id']))
        self.assertEqual(ancienne['status'], '200 OK')
        self.assertIn('a été remplacée par une', ancienne['texte'])
        r1 = nav.get('/espace-client/a/%s/doc/%s/fichier?mode=telecharger' % (acces['id'], pub1['id']))
        r2 = nav.get('/espace-client/a/%s/doc/%s/fichier?mode=telecharger' % (acces['id'], pub2['id']))
        self.assertNotEqual(r1['body'], r2['body'])
        rows = {r['id']: r['sha256'] for r in self.desk.db.execute('SELECT id, sha256 FROM ec_publications56120')}
        self.assertEqual(hashlib.sha256(r1['body']).hexdigest(), rows[pub1['id']])

    def test_EC2_04_publication_revoquee_invisible(self):
        nav, inv, acces = self.client_actif()
        pub, _ = self.publier(acces)
        row = self.desk.db.execute('SELECT version FROM ec_publications56120 WHERE id=?', (pub['id'],)).fetchone()
        E.revoquer_publication(self.desk, AVOCAT, pub['id'], {'version': row['version'], 'motif': 'Publiée par erreur'})
        self.assertEqual(nav.get('/espace-client/a/%s/doc/%s' % (acces['id'], pub['id']))['status'], '404 Not Found')
        self.assertNotIn('Chronologie DURAND', nav.get('/espace-client/a/%s/documents' % acces['id'])['texte'])

    def test_EC2_05_notes_internes_correspondances_et_penal_non_publiables_par_defaut(self):
        nav, inv, acces = self.client_actif()
        for rel, nature in (('Dossiers/DURAND/Notes internes/Strategie.pdf', 'note_interne'),
                            ('Dossiers/DURAND/Correspondance confidentielle confrère.pdf', 'correspondance_confreres'),
                            ('Dossiers/DURAND/Procedure penale/PV audition.pdf', 'penal')):
            doc, ver, _ = self.livrable_fichier(rel=rel, data=b'%PDF-1.4 ' + rel.encode())
            with self.assertRaisesRegex(Stop, 'decision_sensible_requise'):
                self.publier(acces, (doc, ver), nature='document')            # déclarer « document » ne suffit pas : détection sur le serveur
            with self.assertRaisesRegex(Stop, 'justification_requise'):
                self.publier(acces, (doc, ver), decision_sensible=True)
            out, _ = self.publier(acces, (doc, ver), decision_sensible=True, justification='Demande expresse du client, relue')
            self.assertIn('Publication faite sur votre décision', out['message'])
            row = self.desk.db.execute('SELECT nature, decision_sensible FROM ec_publications56120 WHERE id=?', (out['id'],)).fetchone()
            self.assertEqual(row['nature'], nature, rel)
            self.assertIn(AVOCAT[0], row['decision_sensible'])
        doc, ver = self.livrable('Autre chronologie')
        with self.assertRaisesRegex(Stop, 'decision_sensible_requise'):
            self.publier(acces, (doc, ver), nature='penal')                   # déclarée sensible : décision exigée aussi

    def test_EC2_06_telechargement_seulement_si_permis_et_historique(self):
        nav, inv, acces = self.client_actif()
        pub, _ = self.publier(acces, telechargeable=False)
        base = '/espace-client/a/%s/doc/%s' % (acces['id'], pub['id'])
        self.assertEqual(nav.get(base + '/fichier?mode=telecharger')['status'], '404 Not Found')
        r = nav.get(base + '/fichier?mode=lire')
        self.assertEqual(r['status'], '200 OK')
        self.assertIn('sandbox', r['csp'])
        page = nav.get(base)
        self.assertNotIn('mode=telecharger', page['texte'])
        evts = [r['evenement'] for r in self.desk.db.execute('SELECT evenement FROM ec_journal56120 WHERE acces_id=?', (acces['id'],))]
        for e_ in ('publication', 'consultation', 'lecture'):
            self.assertIn(e_, evts)

    def test_EC2_07_accueil_quatre_reponses_et_nouveautes(self):
        nav, inv, acces = self.client_actif()
        url = '/espace-client/a/%s/accueil' % acces['id']
        page = nav.get(url)['texte']
        for titre in ('Où en est mon dossier', 'Ce que je dois faire', 'La prochaine étape côté cabinet', 'Nouveau depuis ma dernière visite'):
            self.assertIn(titre, page)
        self.assertIn('Première visite', page)
        self.desk.db.execute("UPDATE ec_visites56120 SET derniere='2000-01-01T00:00:00+00:00'")
        self.desk.db.commit()
        pub, _ = self.publier(acces, accord_demande=True, echeance=(dates_relatives.aujourdhui_cabinet() + timedelta(days=8)).isoformat())
        E.rediger_etat(self.desk, AVOCAT, acces['id'], {'etape': 'Le dossier est en cours d’instruction.', 'prochaine': 'Audience de mise en état.'})
        page = nav.get(url)['texte']
        self.assertIn('Nouveau document : Chronologie DURAND', page)
        self.assertIn('Donner votre accord sur « Chronologie DURAND contre ZORVAL »', page)
        self.assertIn('avant le', page)
        self.assertIn('Le dossier est en cours d’instruction.', page)
        self.assertIn('Audience de mise en état.', page)

    def test_EC2_08_pages_accessibles_et_entetes(self):
        nav, inv, acces = self.client_actif()
        r = nav.get('/espace-client/a/%s/documents' % acces['id'])
        self.assertIn('<html lang="fr">', r['texte'])
        self.assertIn('name="viewport"', r['texte'])
        self.assertIn("frame-ancestors 'none'", r['csp'])
        self.assertIn(('Cache-Control', 'no-store'), r['headers'])
        self.assertNotIn(CLIENT_MAIL, ''.join(re.findall(r'href="([^"]+)"', r['texte'])))   # aucune donnée personnelle dans les adresses
        self.assertNotIn(MID, ''.join(re.findall(r'href="([^"]+)"', r['texte'])))
        css = nav.get('/espace-client/static/v56120-espace-client.css')
        self.assertIn('prefers-color-scheme: dark', css['texte'])


# ============================================================================================== EC3
class Echanges(Base):
    def test_EC3_01_message_ecrit_reponse_brouillon_puis_envoyee(self):
        nav, inv, acces = self.client_actif()
        url = '/espace-client/a/%s/echanges' % acces['id']
        page = nav.get(url)
        r = nav.post('/espace-client/a/%s/message' % acces['id'], {'jeton': nav.jeton(page), 'texte': 'Bonjour, ZORVAL m’a écrit hier.'})
        self.assertIn('fait=envoye', r['location'])
        msg = self.desk.db.execute("SELECT * FROM ec_messages56120 WHERE sens='client'").fetchone()
        self.assertEqual(msg['etat'], 'recu')
        brouillon = E.repondre(self.desk, ASSISTANT, acces['id'], {'texte': 'Merci, nous examinons ce courrier.', 'en_reponse_a': msg['id']}, self.cle())
        self.assertNotIn('nous examinons', nav.get(url)['texte'])            # brouillon invisible du client
        with self.assertRaisesRegex(Stop, 'role_insuffisant'):
            E.envoyer_reponse(self.desk, ASSISTANT, brouillon['id'], {'version': 1})
        E.envoyer_reponse(self.desk, AVOCAT, brouillon['id'], {'version': 1})
        page = nav.get(url)['texte']
        self.assertIn('nous examinons', page)
        self.assertIn('Réponse du cabinet', page)

    def test_EC3_02_vocal_transcrit_localement_etats_visibles(self):
        nav, inv, acces = self.client_actif()
        url = '/espace-client/a/%s/echanges' % acces['id']
        page = nav.get(url)
        wav = b'RIFF' + (36).to_bytes(4, 'little') + b'WAVEfmt ' + b'\x10\x00\x00\x00\x01\x00\x01\x00\x80>\x00\x00\x00}\x00\x00\x02\x00\x10\x00data\x00\x00\x00\x00'
        with patch.object(E, '_lancer_transcription', lambda cfg: None):
            r = nav.post('/espace-client/a/%s/vocal' % acces['id'], {'jeton': nav.jeton(page)}, fichiers={'audio': ('message.wav', wav)})
        self.assertIn('fait=envoye', r['location'])
        self.assertIn('Reçu', nav.get(url)['texte'])
        # sans moteur local : « le cabinet écoutera l'enregistrement »
        n = E.transcrire_en_attente(self.desk, transcrire=lambda cfg, raw: 'Je confirme le rendez-vous avec KERVILAC.')
        self.assertEqual(n, 1)
        page = nav.get(url)['texte']
        self.assertIn('Transcription automatique', page)
        self.assertIn('Je confirme le rendez-vous avec KERVILAC.', page)
        msg = self.desk.db.execute("SELECT * FROM ec_messages56120 WHERE genre='vocal'").fetchone()
        audio = nav.get('/espace-client/a/%s/vocal/%s' % (acces['id'], msg['id']))
        self.assertEqual(audio['body'], wav)
        # fichier qui n'est pas un WAV : refusé
        r = nav.post('/espace-client/a/%s/vocal' % acces['id'], {'jeton': nav.jeton({'texte': page})}, fichiers={'audio': ('message.wav', b'MZ executable')})
        self.assertIn('erreur=audio_invalide', r['location'])

    def test_EC3_03_transcription_indisponible_sans_moteur(self):
        nav, inv, acces = self.client_actif()
        E.deposer_vocal(self.desk, {'id': inv['personne_id']}, acces['id'], b'RIFF\x00\x00\x00\x00WAVEfmt ')
        with patch('agent.dictee56110.active', return_value=False):
            E.transcrire_en_attente(self.desk)
        self.assertEqual(self.desk.db.execute("SELECT etat FROM ec_messages56120").fetchone()[0], 'transcription_indisponible')

    def test_EC3_04_propositions_internes_ia_en_pause_et_jamais_envoyees(self):
        nav, inv, acces = self.client_actif()
        E.ecrire_message(self.desk, {'id': inv['personne_id']}, acces['id'], 'MARTIN m’a appelé : il propose un accord à 5 000 euros.')
        appels = []

        def modele(source):
            appels.append(source)
            return json.dumps({'resume': 'Proposition d’accord transmise par le client.', 'classement': 'information',
                               'faits': ['MARTIN propose 5 000 euros (déclaré par le client)'], 'questions': ['Par écrit ?'],
                               'projet_reponse': 'Merci, nous revenons vers vous.'})
        self.desk.setting('missions567:pause', True)
        self.assertEqual(E.proposer_en_attente(self.desk, modele=modele), 0)
        self.assertEqual(appels, [])                                      # IA en pause : aucun appel
        self.desk.setting('missions567:pause', False)
        self.assertEqual(E.proposer_en_attente(self.desk, modele=modele), 1)
        genres = {r['genre'] for r in self.desk.db.execute('SELECT genre FROM ec_propositions56120')}
        self.assertEqual(genres, set(E.GENRES_PROPOSITION))
        self.assertEqual(self.desk.db.execute("SELECT COUNT(*) FROM ec_messages56120 WHERE sens='cabinet'").fetchone()[0], 0)   # rien n'est parti
        self.assertNotIn('nous revenons vers vous', nav.get('/espace-client/a/%s/echanges' % acces['id'])['texte'])
        prop = self.desk.db.execute("SELECT id FROM ec_propositions56120 WHERE genre='faits'").fetchone()
        E.decider_proposition(self.desk, AVOCAT, prop['id'], {'decision': 'retenue'})
        self.assertEqual(self.desk.db.execute("SELECT COUNT(*) FROM ec_messages56120 WHERE sens='cabinet'").fetchone()[0], 0)


# ============================================================================================== EC4
class Actions(Base):
    def test_EC4_01_piece_demandee_deposee_en_quarantaine_declaree_par_le_client(self):
        nav, inv, acces = self.client_actif()
        rem.demander(self.desk, AVOCAT, MID, {'elements': ['Kbis de moins de trois mois'], 'destinataire': CLIENT_MAIL, 'revoir_le': (dates_relatives.aujourdhui_cabinet() + timedelta(days=7)).isoformat()})
        page = nav.get('/espace-client/a/%s/documents' % acces['id'])
        self.assertIn('Kbis de moins de trois mois', page['texte'])
        ref = re.search(r'name="ref" value="([^"]+)"', page['texte']).group(1)
        self.assertIn('Transmettre : Kbis', nav.get('/espace-client/a/%s/accueil' % acces['id'])['texte'])
        r = nav.post('/espace-client/a/%s/deposer' % acces['id'], {'jeton': nav.jeton(page), 'ref': ref},
                     fichiers={'fichier': ('../../Kbis KERVILAC<script>.pdf', b'%PDF-1.4 kbis fictif')})
        self.assertIn('fait=depose', r['location'])
        q = dict(self.desk.db.execute('SELECT * FROM partages_client_quarantaine56109').fetchone())
        self.assertEqual((q['etat'], q['partage_id'], q['demande_id']), ('quarantaine', acces['id'], ref))
        self.assertNotIn('/', q['nom_neutralise'])
        self.assertNotIn('<', q['nom_neutralise'])
        prov = json.loads(q['provenance'])
        self.assertTrue(prov['declare_par_client'])
        self.assertIn('Déclaré par le client', prov['mention'])
        # rien dans le dossier tant qu'un avocat n'a pas classé
        self.assertFalse(any('Kbis' in x for x in self.arbre()))
        page = nav.get('/espace-client/a/%s/documents' % acces['id'])['texte']
        self.assertIn('en cours de vérification par le cabinet', page)
        self.assertNotIn('Transmettre : Kbis', nav.get('/espace-client/a/%s/accueil' % acces['id'])['texte'])
        # classement par la route existante de la quarantaine
        out = P.classer(self.desk, AVOCAT, q['id'], {'cle': self.cle(), 'version': q['version'], 'destination': 'nos_pieces'})
        self.assertIn('chemin', out)

    def test_EC4_02_fichier_piege_refuse(self):
        nav, inv, acces = self.client_actif()
        page = nav.get('/espace-client/a/%s/documents' % acces['id'])
        for nom, raw in (('facture.pdf', b'MZ\x90\x00 executable deguise'), ('photo.png', b'%PDF-1.4 faux png'), ('script.exe', b'MZ'), ('page.html', b'<html>')):
            r = nav.post('/espace-client/a/%s/deposer' % acces['id'], {'jeton': nav.jeton(page)}, fichiers={'fichier': (nom, raw)})
            self.assertIn('erreur=type_fichier_refuse', r['location'], nom)
        r = nav.post('/espace-client/a/%s/deposer' % acces['id'], {'jeton': nav.jeton(page)}, fichiers={'fichier': ('gros.pdf', b'%PDF-' + b'0' * (E.MAX_FICHIER + 1))})
        self.assertIn('erreur=fichier_trop_volumineux', r['location'])
        self.assertEqual(self.desk.db.execute('SELECT COUNT(*) FROM partages_client_quarantaine56109').fetchone()[0], 0)
        with patch.object(E, 'MAX_DEPOTS_JOUR', 2):
            for i in range(2):
                E.deposer(self.desk, {'id': inv['personne_id']}, acces['id'], '', 'p%d.pdf' % i, b'%PDF-1.4 ' + bytes([i]))
            with self.assertRaisesRegex(Stop, 'trop_de_fichiers'):
                E.deposer(self.desk, {'id': inv['personne_id']}, acces['id'], '', 'p9.pdf', b'%PDF-1.4 9')

    def test_EC4_03_jeton_du_formulaire_obligatoire(self):
        nav, inv, acces = self.client_actif()
        r = nav.post('/espace-client/a/%s/message' % acces['id'], {'jeton': 'faux', 'texte': 'x'})
        self.assertEqual(r['status'], '403 Forbidden')
        self.assertEqual(self.desk.db.execute('SELECT COUNT(*) FROM ec_messages56120').fetchone()[0], 0)

    def test_EC4_04_trois_boutons_distincts(self):
        nav, inv, acces = self.client_actif()
        E.publier_informations(self.desk, AVOCAT, acces['id'], {'champs': 'Nom : DURAND\nAdresse : 1 rue de l’Exemple, Valbrune'})
        pub, doc = self.publier(acces, accord_demande=True, categorie='a_signer')
        docs = nav.get('/espace-client/a/%s/documents' % acces['id'])['texte']
        page = nav.get('/espace-client/a/%s/doc/%s' % (acces['id'], pub['id']))['texte']
        self.assertIn('Confirmer mes informations', docs)
        self.assertIn('Donner mon accord sur ce projet', page)
        self.assertNotIn('>Signer<', page)                                 # pas de signature sans envoi par le circuit signature56117
        self.assertNotIn('Confirmer mes informations', page)
        # 1. confirmer ses informations (version exacte)
        empreinte = re.search(r'name="empreinte" value="([^"]+)"', docs).group(1)
        r = nav.post('/espace-client/a/%s/informations/confirmer' % acces['id'], {'jeton': nav.jeton({'texte': docs}), 'empreinte': empreinte})
        self.assertIn('fait=ok', r['location'])
        # 2. accord sur la version exacte affichée
        sha = re.search(r'name="sha256" value="([^"]+)"', page).group(1)
        r = nav.post('/espace-client/a/%s/doc/%s/accord' % (acces['id'], pub['id']), {'jeton': nav.jeton({'texte': page}), 'sha256': '0' * 64})
        self.assertIn('erreur=version_perimee', r['location'])
        r = nav.post('/espace-client/a/%s/doc/%s/accord' % (acces['id'], pub['id']), {'jeton': nav.jeton({'texte': page}), 'sha256': sha})
        self.assertIn('fait=accord', r['location'])
        genres = [r['genre'] for r in self.desk.db.execute('SELECT genre FROM ec_actes56120 ORDER BY quand')]
        self.assertEqual(sorted(genres), ['accord', 'confirmation'])
        accord = self.desk.db.execute("SELECT * FROM ec_actes56120 WHERE genre='accord'").fetchone()
        self.assertEqual(accord['sha256'], sha)
        self.assertIn('pas une signature', accord['texte'])
        # 3. « Signer » n'apparaît que si le document est envoyé en signature (circuit signature56117)
        from agent import signature56117 as S
        S.ensure_schema(self.desk)
        self.desk.db.execute("INSERT INTO signature56117(id,owner,role,cle,empreinte_requete,dossier,prestataire,parcours,etat,cree_le,maj_le) "
                             "VALUES('sig1','avocate@example.test','avocat','cle-sig-0001','x',?,'documenso','faire_signer','envoyee','2026-12-08','2026-12-08')", (MID,))
        self.desk.db.execute("INSERT INTO signature56117_fichiers(demande,rang,dossier,source,chemin,nom,sha,maj_le) VALUES('sig1',1,?,'cabinet','/x.pdf','x.pdf',?,'2026-12-08')",
                             (MID, sha))
        self.desk.db.commit()
        with patch.object(S, '_etat_fichier', lambda desk, demande, f: 'en_cours'):
            page = nav.get('/espace-client/a/%s/doc/%s' % (acces['id'], pub['id']))['texte']
            self.assertIn('>Signer<', page)
            self.assertIn('Documenso', page)
            self.assertIn('Signer « Chronologie DURAND', nav.get('/espace-client/a/%s/accueil' % acces['id'])['texte'])

    def test_EC4_05_commentaire_rattache_au_passage_et_correction_declaree(self):
        nav, inv, acces = self.client_actif()
        pub, _ = self.publier(acces)
        page = nav.get('/espace-client/a/%s/doc/%s' % (acces['id'], pub['id']))
        nav.post('/espace-client/a/%s/doc/%s/commentaire' % (acces['id'], pub['id']), {'jeton': nav.jeton(page), 'passage': 'page 2, § 3', 'texte': 'La date est le 3 mars.'})
        c = self.desk.db.execute("SELECT * FROM ec_actes56120 WHERE genre='commentaire'").fetchone()
        self.assertEqual((c['passage'], c['origine'], c['publication_id']), ('page 2, § 3', 'client', pub['id']))
        self.assertIn('Déclaré par le client', nav.get('/espace-client/a/%s/doc/%s' % (acces['id'], pub['id']))['texte'])
        bloc = E.bloc_dossier(self.desk, '/p', {'id': MID}, AVOCAT)
        self.assertIn('Commentaire sur un projet', bloc)
        self.assertIn('La date est le 3 mars.', bloc)
        self.assertIn('Déclaré par le client', bloc)
        self.assertEqual(self.desk.db.execute("SELECT COUNT(*) FROM ec_ia_attente56120 WHERE source_genre='acte'").fetchone()[0], 1)

    def test_EC4_06_accord_impossible_sur_une_version_remplacee(self):
        nav, inv, acces = self.client_actif()
        doc, ver = self.livrable()
        pub1, _ = self.publier(acces, (doc, ver), accord_demande=True)
        ver2 = self.nouvelle_revision(doc)
        liv.relire(self.desk, doc, ver2, 'valide', AVOCAT[0], 'avocat')
        self.publier(acces, (doc, ver2), accord_demande=True)
        page = nav.get('/espace-client/a/%s/doc/%s' % (acces['id'], pub1['id']))['texte']
        self.assertNotIn('Donner mon accord sur ce projet', page)


# ============================================================================================== EC5
class HonorairesRendezVous(Base):
    def test_EC5_01_honoraires_lus_tels_quels_dans_l_outil_de_reference(self):
        nav, inv, acces = self.client_actif()
        from agent import honoraires5697 as hon
        hon._schemas(self.desk)
        with patch.object(hon, 'etat_sources', lambda desk, entite='cabinet': {'source': 'invoice_ninja', 'libelle': 'Invoice Ninja', 'verifiable': True,
                                                                              'derniere_synchro': '2026-12-08T10:00:00+00:00', 'perime': False, 'anomalies': []}):
            self.desk.db.execute("INSERT INTO fin_externes5697(source,entite,objet,id_externe,matter,document,numero,montant_cents,solde_cents,devise,jour,echeance,etat,liens,empreinte,vu_le) "
                                 "VALUES('invoice_ninja','cabinet','facture','inv-1',?,'','NJ-0007',123457,23456,'EUR','2026-11-02','2026-12-02','sent','[]','x','2026-12-08')", (MID,))
            self.desk.db.commit()
            page = nav.get('/espace-client/a/%s/honoraires' % acces['id'])['texte']
        self.assertIn('NJ-0007', page)
        self.assertIn('1 234,57 €', page)
        self.assertIn('234,56 €', page)                     # reste dû tel que donné par l'outil
        self.assertIn('Invoice Ninja', page)
        self.assertIn('Le paiement en ligne n’est pas proposé', page)

    def test_EC5_02_creneau_demande_puis_confirme(self):
        nav, inv, acces = self.client_actif()
        debut = (dates_relatives.aujourdhui_cabinet() + timedelta(days=3)).isoformat() + 'T10:00'
        fin = (dates_relatives.aujourdhui_cabinet() + timedelta(days=3)).isoformat() + 'T11:00'
        cr = E.ouvrir_creneau(self.desk, AVOCAT, acces['id'], {'debut': debut, 'fin': fin, 'mode': 'visio', 'lieu': 'https://nuage.example.test/call/abc'})
        page = nav.get('/espace-client/a/%s/rendezvous' % acces['id'])
        self.assertIn('Demander ce créneau', page['texte'])
        nav.post('/espace-client/a/%s/creneau/%s' % (acces['id'], cr['id']), {'jeton': nav.jeton(page)})
        self.assertIn('en attente de confirmation', nav.get('/espace-client/a/%s/rendezvous' % acces['id'])['texte'])
        E.confirmer_creneau(self.desk, AVOCAT, cr['id'], {'version': 2})
        page = nav.get('/espace-client/a/%s/rendezvous' % acces['id'])['texte']
        self.assertIn('Rejoindre la visioconférence', page)
        with self.assertRaisesRegex(Stop, 'creneau_invalide'):
            E.ouvrir_creneau(self.desk, AVOCAT, acces['id'], {'debut': '2000-01-01T10:00', 'fin': '2000-01-01T11:00'})


# ============================================================================================== compléments (cahier Québec § 15.10, § 15.3)
class Complements(Base):
    def test_ECQ_01_langue_choisie_par_le_client_libelles_seulement(self):
        nav, inv, acces = self.client_actif()
        pub, _ = self.publier(acces)
        avant = nav.get('/espace-client/a/%s/documents' % acces['id'])
        self.assertIn('<html lang="fr">', avant['texte'])
        r = nav.post('/espace-client/langue', {'jeton': nav.jeton(avant), 'langue': 'en'})
        self.assertEqual(r['status'], '303 See Other')
        self.assertEqual(self.personne(inv)['langue'], 'en')
        apres = nav.get('/espace-client/a/%s/documents' % acces['id'])
        self.assertIn('<html lang="en">', apres['texte'])
        # rien n'est déduit de la langue : mêmes droits, mêmes publications
        acc = E.acces_client(self.desk, inv['personne_id'], acces['id'])
        self.assertEqual([p['id'] for p in E.publications_visibles(self.desk, acc)], [pub['id']])
        self.assertEqual(acc['rub'], {k: True for k in E.RUBRIQUES})
        r = nav.post('/espace-client/langue', {'jeton': nav.jeton(apres), 'langue': 'de'})
        self.assertEqual(self.personne(inv)['langue'], 'en')                 # langue non proposée : ignorée
        from agent.i18n5631 import set_lang
        set_lang('fr')

    def designer(self, courriel, qualite, mid=MID, autorisation='', qui=AVOCAT, nom='ZORVAL Mandataire (fictif)'):
        return E.designer(self.desk, qui, mid, {'courriel': courriel, 'qualite': qualite, 'nom': nom, 'autorisation': autorisation}, self.cle())

    def test_ECQ_02_representant_autorise_et_tiers_concerne_droits_propres(self):
        mandataire, tiers = 'zorval.mandataire@example.test', 'kervilac.tiers@example.test'
        # rien d'autre que les correspondants « client » et les personnes désignées par l'avocat
        with self.assertRaisesRegex(Stop, 'personne_hors_contacts'):
            self.inviter(mandataire)
        with self.assertRaisesRegex(Stop, 'autorisation_requise'):
            self.designer(mandataire, 'representant')
        with self.assertRaisesRegex(Stop, 'qualite_inconnue'):
            self.designer(mandataire, 'proche')
        with self.assertRaisesRegex(Stop, 'deja_contact_client'):
            self.designer(CLIENT_MAIL, 'tiers')
        with self.assertRaisesRegex(Stop, 'role_insuffisant'):
            self.designer(mandataire, 'representant', autorisation='Délégation du 01/12/2026 (fictive)', qui=ASSISTANT)
        self.designer(mandataire, 'representant', autorisation='Délégation de pouvoir du 01/12/2026 (fictive)')
        with self.assertRaisesRegex(Stop, 'qualite_non_designee'):
            self.inviter(mandataire, qualite='client')
        nav, inv, acces = self.client_actif(mandataire, mdp='mot-de-passe-fictif-mandataire')
        self.assertEqual((acces['qualite'], acces['autorisation']), ('representant', 'Délégation de pouvoir du 01/12/2026 (fictive)'))
        pub, _ = self.publier(acces)
        page = nav.get('/espace-client/a/%s/doc/%s' % (acces['id'], pub['id']))
        nav.post('/espace-client/a/%s/doc/%s/commentaire' % (acces['id'], pub['id']), {'jeton': nav.jeton(page), 'texte': 'Remarque du représentant.'})
        self.assertIn('Déclaré par le représentant autorisé du client', nav.get('/espace-client/a/%s/doc/%s' % (acces['id'], pub['id']))['texte'])
        self.assertEqual(self.desk.db.execute("SELECT origine FROM ec_actes56120").fetchone()[0], 'representant')
        # tiers concerné : Échanges et Honoraires fermés par défaut ; ni accord, ni confirmation, ni commentaire de projet
        self.designer(tiers, 'tiers', mid=MID2, nom='KERVILAC Tiers (fictif)')
        nav_t, inv_t, acc_t = self.client_actif(tiers, MID2, mdp='mot-de-passe-fictif-tiers')
        self.assertEqual(acc_t['qualite'], 'tiers')
        rub = json.loads(acc_t['rubriques'])
        self.assertFalse(rub['echanges'] or rub['honoraires'])
        self.assertEqual(nav_t.get('/espace-client/a/%s/honoraires' % acc_t['id'])['status'], '404 Not Found')
        self.assertEqual(nav_t.get('/espace-client/a/%s/echanges' % acc_t['id'])['status'], '404 Not Found')
        pub_t, _ = self.publier(acc_t, accord_demande=True)
        page = nav_t.get('/espace-client/a/%s/doc/%s' % (acc_t['id'], pub_t['id']))['texte']
        self.assertNotIn('Donner mon accord sur ce projet', page)
        self.assertNotIn('Envoyer mon commentaire', page)
        with self.assertRaisesRegex(Stop, 'action_reservee_au_client'):
            E.donner_accord(self.desk, {'id': inv_t['personne_id']}, acc_t['id'], pub_t['id'], '0' * 64)
        # l'avocat ouvre Échanges pour CET accès ; Honoraires reste fermé
        E.regler_acces(self.desk, AVOCAT, acc_t['id'], {'version': acc_t['version'], 'rubriques': {'documents': True, 'echanges': True, 'honoraires': True}})
        rub = json.loads(self.desk.db.execute('SELECT rubriques FROM ec_acces56120 WHERE id=?', (acc_t['id'],)).fetchone()[0])
        self.assertTrue(rub['echanges'])
        self.assertFalse(rub['honoraires'])
        self.assertEqual(nav_t.get('/espace-client/a/%s/echanges' % acc_t['id'])['status'], '200 OK')
        # retrait de la désignation : accès révoqué dans le même geste
        d = self.desk.db.execute('SELECT * FROM ec_designations56120 WHERE courriel=?', (tiers,)).fetchone()
        E.retirer_designation(self.desk, AVOCAT, d['id'], {'version': d['version'], 'motif': 'Fin de l’intervention du tiers'})
        self.assertEqual(nav_t.get('/espace-client/a/%s/documents' % acc_t['id'])['status'], '404 Not Found')
        with self.assertRaisesRegex(Stop, 'personne_hors_contacts'):
            self.inviter(tiers, MID2)

    def test_ECQ_06_courriel_d_invitation_soumis_a_la_politique_des_donnees(self):
        from agent import data_policy5689 as dp
        # 1. politique héritée (aucun mode choisi) : le courriel part, la décision est inscrite au journal des décisions
        inv = self.inviter()
        out = self.envoyer(inv)
        self.assertEqual(out['etat'], 'envoyee')
        self.assertEqual(len(self.courriels), 1)
        # 2. local strict choisi par le cabinet : refus, rien ne part, message lisible ; la variante « lien à transmettre » reste possible
        dp.enregistrer(self.desk, {'mode': 'local_strict', 'perimetre': 'Serveur du cabinet', 'version': self.desk.settings(dp.KEY, {}).get('revision', 0)}, AVOCAT[0])
        inv = self.inviter(DIRIGEANT)
        with self.assertRaisesRegex(Stop, 'courriel_refuse:mode_local_strict'):
            self.envoyer(inv)
        self.assertEqual(len(self.courriels), 1)                           # rien n'est parti
        self.assertEqual(E.invitation_vue(self.desk, inv['id'])['etat'], 'preparee')
        r = self.http(E, 'invitation/%s/envoyer' % inv['id'], {'version': inv['version'], 'cle': self.cle()})
        self.assertEqual(r['status'], '409 Conflict')
        self.assertIn('rien n’est parti', r['json']['message'])
        self.assertIn('afficher le lien à transmettre', r['json']['message'])
        self.assertIn('mode local strict', r['json']['message'])
        lien = self.envoyer(inv, canal='lien')
        self.assertIn('/p/espace-client/activer?j=', lien['lien_unique'])
        self.assertEqual(len(self.courriels), 1)
        self.assertIn('invitation_refusee_politique', [x['evenement'] for x in self.desk.db.execute('SELECT evenement FROM ec_journal56120')])
        # 3. cloud choisi : la messagerie du cabinet doit être admise au registre des prestataires
        dp.enregistrer(self.desk, {'mode': 'cloud', 'version': self.desk.settings(dp.KEY, {}).get('revision', 0)}, AVOCAT[0])
        dp.synchroniser(self.desk)
        inv = self.inviter(DIRIGEANT)
        with self.assertRaisesRegex(Stop, 'courriel_refuse:prestataire_non_admis'):
            self.envoyer(inv)
        rev = next(x['revision'] for x in dp.synchroniser(self.desk) if x['id'] == 'messagerie_cabinet')
        dp.enregistrer_prestataire(self.desk, {'id': 'messagerie_cabinet', 'admis': True, 'version': rev}, AVOCAT[0])
        self.assertEqual(self.envoyer(E.invitation_vue(self.desk, inv['id']))['etat'], 'envoyee')
        self.assertEqual(len(self.courriels), 2)

    def test_ECQ_03_factures_et_avances_toujours_distinguees(self):
        nav, inv, acces = self.client_actif()
        from agent import honoraires5697 as hon
        hon._schemas(self.desk)
        ligne = ("INSERT INTO fin_externes5697(source,entite,objet,id_externe,matter,document,numero,montant_cents,solde_cents,devise,jour,echeance,etat,liens,empreinte,vu_le) "
                 "VALUES('invoice_ninja','cabinet',?,?,?,'',?,?,?,'EUR','2026-11-02','',?,?,'x','2026-12-08')")
        self.desk.db.execute(ligne, ('facture', 'inv-1', MID, 'NJ-0007', 120000, 20000, 'sent', '[]'))
        self.desk.db.execute(ligne, ('reglement', 'pay-1', MID, 'RG-0001', 100000, 0, 'recu', json.dumps([{'facture': 'inv-1', 'montant': '1000.00'}])))
        self.desk.db.execute(ligne, ('reglement', 'pay-2', MID, 'AV-0002', 50000, 0, 'recu', '[]'))
        self.desk.db.commit()
        with patch.object(hon, 'etat_sources', lambda desk, entite='cabinet': {'source': 'invoice_ninja', 'libelle': 'Invoice Ninja', 'verifiable': True,
                                                                              'derniere_synchro': '2026-12-08T10:00:00+00:00', 'perime': False, 'anomalies': []}):
            page = nav.get('/espace-client/a/%s/honoraires' % acces['id'])['texte']
        avances = page.split('data-ec120="avances"')[1].split('</table>')[0]
        reglements = page.split('data-ec120="reglements"')[1].split('</table>')[0]
        factures = page.split('data-ec120="factures"')[1].split('</table>')[0]
        self.assertIn('AV-0002', avances)
        self.assertNotIn('AV-0002', reglements + factures)                   # une avance n'est jamais le règlement d'une facture
        self.assertIn('RG-0001', reglements)
        self.assertIn('NJ-0007', reglements)
        self.assertNotIn('RG-0001', avances)

    def test_ECQ_04_etats_proceduraux_soumis_n_est_pas_accepte(self):
        nav, inv, acces = self.client_actif()
        out = E.etat_procedure(self.desk, AVOCAT, acces['id'], {'libelle': 'Conclusions en défense', 'etat': 'soumis'})
        page = nav.get('/espace-client/a/%s/accueil' % acces['id'])['texte']
        bloc = page.split('data-ec120="procedure"')[1].split('</ul>')[0]
        self.assertIn('en attente d’acceptation par le greffe', bloc)
        self.assertNotIn('Accepté par le greffe', bloc)
        E.etat_procedure(self.desk, AVOCAT, acces['id'], {'id': out['id'], 'version': 1, 'libelle': 'Conclusions en défense', 'etat': 'accepte'})
        bloc = nav.get('/espace-client/a/%s/accueil' % acces['id'])['texte'].split('data-ec120="procedure"')[1].split('</ul>')[0]
        self.assertIn('Accepté par le greffe', bloc)
        with self.assertRaisesRegex(Stop, 'role_insuffisant'):
            E.etat_procedure(self.desk, ASSISTANT, acces['id'], {'libelle': 'x', 'etat': 'accepte'})
        # dépôt de pièce : « transmis » n'est jamais présenté comme accepté
        self.assertEqual(E.ETATS_DEPOT['quarantaine'], 'Reçu : en cours de vérification par le cabinet')

    def test_ECQ_05_conservation_reglable_sans_suppression(self):
        nav, inv, acces = self.client_actif()
        pub, _ = self.publier(acces)
        E.enregistrer_reglages(self.desk, ADMIN, {'conservation_jours': '30'})
        self.assertEqual(E.reglages(self.desk)['conservation_jours'], 30)
        self.assertEqual(nav.get('/espace-client/a/%s/doc/%s' % (acces['id'], pub['id']))['status'], '200 OK')
        self.desk.db.execute("UPDATE ec_publications56120 SET publie_le='2020-01-01T00:00:00+00:00'")
        self.desk.db.commit()
        self.assertEqual(nav.get('/espace-client/a/%s/doc/%s' % (acces['id'], pub['id']))['status'], '404 Not Found')
        self.assertEqual(self.desk.db.execute('SELECT COUNT(*) FROM ec_publications56120').fetchone()[0], 1)   # rien de supprimé
        with self.assertRaisesRegex(Stop, 'conservation_invalide'):
            E.enregistrer_reglages(self.desk, ADMIN, {'conservation_jours': '-1'})
        with self.assertRaisesRegex(Stop, 'role_insuffisant'):
            E.enregistrer_reglages(self.desk, AVOCAT, {'conservation_jours': '10'})


# ============================================================================================== ECX
class Reversibilite(Base):
    def test_ECX_01_tables_declarees_pour_l_export_sans_secret(self):
        exportees = {t[2] for t in export5688.tables_exportees()}
        exclues = export5688.tables_exclues()
        for table in E.TABLES:
            self.assertTrue(table in exportees or export5688.motif_exclusion(table, exclues), table)
        tables = {r[0] for r in self.desk.db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for secrete in ('identifiants', 'invitations', 'etapes', 'codes_courriel', 'totp5688', 'secours5688'):
            self.assertNotIn(secrete, tables)                              # base des comptes du client à part, jamais exportée
        cols = ' '.join(r[1] for t in E.TABLES for r in self.desk.db.execute('PRAGMA table_info(%s)' % t))
        self.assertNotIn('empreinte_mdp', cols)
        self.assertNotIn('token', cols)

    def test_ECX_02_aucune_suppression_automatique(self):
        nav, inv, acces = self.client_actif()
        pub, _ = self.publier(acces)
        avant = self.desk.db.execute('SELECT COUNT(*) FROM ec_journal56120').fetchone()[0]
        E.traiter_en_attente(self.desk)
        self.assertGreaterEqual(self.desk.db.execute('SELECT COUNT(*) FROM ec_journal56120').fetchone()[0], avant)
        self.assertEqual(self.desk.db.execute('SELECT COUNT(*) FROM ec_publications56120').fetchone()[0], 1)

    def test_ECX_03_bloc_du_dossier_inviter_et_voir_comme(self):
        bloc = E.bloc_dossier(self.desk, '/p', {'id': MID}, AVOCAT)
        self.assertIn('Inviter le client', bloc)
        self.assertIn(CLIENT_MAIL, bloc)
        self.assertNotIn(SALARIE, bloc)                                    # contacts de CE dossier seulement
        nav, inv, acces = self.client_actif()
        bloc = E.bloc_dossier(self.desk, '/p', {'id': MID}, AVOCAT)
        self.assertIn('Voir comme ce client', bloc)
        self.assertIn('Publier une version', bloc)
        bloc_assistant = E.bloc_dossier(self.desk, '/p', {'id': MID}, ASSISTANT)
        self.assertNotIn('Publier une version', bloc_assistant)
        self.assertNotIn('Inviter le client', bloc_assistant)


if __name__ == '__main__':
    unittest.main()
