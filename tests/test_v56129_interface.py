"""5.6.129 (lot B, étape 4) : interface de la messagerie multicomptes.

Garde centrale (un compte ajouté n'atteint que les routes qui savent travailler depuis lui), boîte de réception unifiée (tous les comptes
ou certains, badge du compte, même numéro dans deux comptes, compte en panne isolé), actions groupées compte par compte, identité de la
rédaction (choix demandé si plusieurs adresses du compte ont reçu le message), brouillon et envoi par l'adresse ``?compte=``, liste des
comptes pour l'écran (aucun secret ; droits du serveur et du poste de travail), alias ajoutés et confirmés depuis la carte Comptes.

Faux IMAP (``fake_imap440``) : un seul serveur simulé, donc la réception du compte ajouté est la même boîte INBOX que celle du compte
historique — exactement le cas de deux comptes qui ont un message de même numéro. Adresses fictives en .test ; aucun réseau.
"""
from email import policy
from email.message import EmailMessage
from io import BytesIO
import json
from pathlib import Path
import unittest

from agent import boite56106, comptes56129 as CP, web440, web5625, webmail5628 as W
from agent.common import Stop
from fake_imap440 import FakeIMAP
from test_v490 import SendBase
from test_v56129_envoi import ADRESSE, Prepa

ALIAS = 'contentieux@exemple-cabinet.test'
AUTH = {'origin': 'http://poste.test', 'csrf': 'jeton-fictif'}


def recu(to=ADRESSE, cc=''):
    m = EmailMessage(policy=policy.SMTP)
    m['From'] = 'Confrère <confrere@example.test>'
    m['To'] = to
    if cc:
        m['Cc'] = cc
    m['Subject'] = 'Calendrier de procédure'
    m['Message-ID'] = '<recu-129@example.test>'
    m['Date'] = 'Fri, 02 Oct 2026 08:00:00 +0200'
    m.set_content('Bonjour Maître, voici le calendrier.')
    return m.as_bytes()


def env(role='avocat', corps=None):
    e = {'HTTP_X_AXIORHUB_USER': 'avocat1', 'HTTP_X_AXIORHUB_ROLE': role}
    if corps is not None:
        brut = json.dumps(corps).encode('utf-8')
        e.update({'HTTP_ORIGIN': AUTH['origin'], 'HTTP_X_CSRF_TOKEN': AUTH['csrf'], 'CONTENT_TYPE': 'application/json',
                  'CONTENT_LENGTH': str(len(brut)), 'wsgi.input': BytesIO(brut), 'REQUEST_METHOD': 'POST'})
    return e


def corps(reponse):
    return json.loads(reponse['body'])


class Base(Prepa, SendBase):
    def setUp(self):
        super().setUp()
        self.ident = self.preparer_compte()
        self.hist = CP.compte_historique(self.f.c)
        self.vue = CP.vue(self.desk, self.ident)


class Garde(Base):
    def test_compte_ajoute_seulement_vers_les_routes_par_compte(self):
        for route in ('m5625/boite/liste', 'm5625/boite/courriel', 'm5628/modele', 'm5628/brouillon', 'm56106/boite/actions',
                      'm5625/boite/repondre'):   # étape 5 : réponse préparée par l'IA depuis le compte (si l'IA y est permise)
            CP.garde_route(self.desk, route, {'compte': self.ident})
        for route in ('m56106/lecteur/resume', 'm56106/envoi/relance', 'm5697/classer'):
            with self.assertRaisesRegex(Stop, 'compte_ajoute_non_pris_en_charge'):
                CP.garde_route(self.desk, route, {'compte': self.ident})
        for valeur in ('', self.hist, '*'):   # compte du cabinet, ou boîte unifiée (servie par la liste seulement)
            CP.garde_route(self.desk, 'm56106/lecteur/resume', {'compte': valeur})

    def test_routeur_central_refuse_lisiblement(self):
        r = web440.api(env(), self.desk, AUTH, '', 'm56106/lecteur/resume', {'compte': self.ident}, 'GET')
        self.assertEqual(r['status'], '422 Unprocessable Entity')
        self.assertEqual(corps(r)['error'], 'compte_ajoute_non_pris_en_charge')
        self.assertIn('compte ajouté', corps(r)['message'])
        r = web440.api(env(), self.desk, AUTH, '', 'm5625/boite/liste', {'compte': 'compte-retire@hote.test'}, 'GET')
        self.assertEqual(corps(r)['error'], 'compte_inconnu')


class BoiteUnifiee(Base):
    def liste(self, compte, **autres):
        return corps(web5625.api(env(), self.desk, AUTH, '', 'm5625/boite/liste', dict(compte=compte, **autres), 'GET'))

    def test_tous_les_comptes_badge_et_meme_numero(self):
        d = self.liste('*')
        self.assertTrue(d['unifiee'])
        self.assertEqual(sorted(d['comptes']), sorted([self.hist, self.ident]))
        self.assertEqual(len(d['items']), 2)                                      # le même message 1 dans deux comptes
        self.assertEqual({x['compte'] for x in d['items']}, {self.hist, self.ident})
        self.assertEqual(len({x['uid'] for x in d['items']}), 1)
        badge = next(x for x in d['items'] if x['compte'] == self.ident)
        self.assertEqual((badge['compte_libelle'], badge['folder']), ('Administration', 'INBOX'))
        self.assertTrue(badge['uidvalidity'])                                       # génération propre à la ligne, renvoyée par les actions
        self.assertEqual(d['total'], 2)
        self.assertEqual(d['pannes'], [])

    def test_certains_comptes_ou_un_seul(self):
        self.assertTrue(self.liste(self.hist + ',' + self.ident)['unifiee'])
        seul = self.liste(self.ident)
        self.assertNotIn('unifiee', seul)                                           # un seul compte : la liste habituelle, depuis lui
        self.assertEqual(len(seul['items']), 1)
        with self.assertRaisesRegex(Stop, 'compte_inconnu'):
            CP.selection(self.desk, self.hist + ',inconnu@hote.test')

    def test_compte_en_panne_isole(self):
        from agent import boite5625

        def lister(desk, page, query, acteur=None, options=None):
            if CP.compte_de_vue(desk):
                raise Stop('connexion_imap_echouee')
            return boite5625.listing(desk, page, query, acteur=acteur, options=options)
        d = CP.boite_unifiee(self.desk, [self.hist, self.ident], lister=lister, options={})
        self.assertEqual([x['compte'] for x in d['items']], [self.hist])
        self.assertEqual([(p['compte'], p['erreur']) for p in d['pannes']], [(self.ident, 'connexion_imap_echouee')])
        self.assertTrue(d['pannes'][0]['message'])

    def test_compte_suspendu_reste_lisible(self):
        CP.suspendre(self.desk, 'admin', self.ident, False)
        self.assertEqual(len(self.liste(self.ident)['items']), 1)                  # seuls la relève et l'envoi s'arrêtent
        self.assertEqual(len(self.liste('*')['items']), 1)                          # « tous » : les comptes actifs

    def test_actions_groupees_compte_par_compte(self):
        r = boite56106.api(env(corps={'action': 'lu', 'items': [{'uid': '1'}]}), self.desk, AUTH, '', 'm56106/boite/actions', {'compte': '*'}, 'POST')
        self.assertEqual(corps(r)['error'], 'compte_unique_requis')
        self.assertIn('compte par compte', corps(r)['message'])


class Identite(Base):
    def setUp(self):
        super().setUp()
        CP.ajouter_identite(self.desk, 'admin', self.ident, ALIAS, 'Pôle contentieux')
        CP.confirmer_identite(self.desk, 'admin', self.ident, ALIAS)

    def reponse(self, uid, **autres):
        return dict({'mode': 'repondre', 'source_uid': uid, 'source_folder': 'INBOX', 'to': 'confrere@example.test', 'subject': 'Re : calendrier',
                     'html': '<p>Bien reçu.</p>'}, **autres)

    def test_plusieurs_adresses_ont_recu_choix_demande(self):
        uid = FakeIMAP.add('INBOX', recu(to=ADRESSE, cc=ALIAS))
        t = W.template(self.vue, 'repondre', uid, 'INBOX')
        self.assertTrue(t['identite_a_choisir'])
        self.assertEqual(sorted(t['candidates']), sorted([ADRESSE, ALIAS]))
        self.assertEqual(t['compte'], self.ident)
        with self.assertRaisesRegex(Stop, 'identite_a_choisir'):                   # envoi refusé tant que l'avocat n'a pas choisi
            W.build_detail(self.vue, self.reponse(uid, intent='envoyer'))
        msg, _, _ = W.build_detail(self.vue, self.reponse(uid))                    # brouillon : enregistré, adresse du compte
        self.assertIn(ADRESSE, str(msg['From']))
        msg, _, _ = W.build_detail(self.vue, self.reponse(uid, intent='envoyer', identite=ALIAS))
        self.assertEqual(str(msg['From']), 'Pôle contentieux <%s>' % ALIAS)
        self.assertEqual(str(msg['In-Reply-To']), '<recu-129@example.test>')
        with self.assertRaisesRegex(Stop, 'identite_inconnue'):
            W.build_detail(self.vue, self.reponse(uid, identite='inconnu@ailleurs.test'))

    def test_l_adresse_qui_a_recu_repond(self):
        uid = FakeIMAP.add('INBOX', recu(to=ALIAS))
        t = W.template(self.vue, 'repondre', uid, 'INBOX')
        self.assertEqual((t['identite'], t['identite_a_choisir']), (ALIAS, False))
        self.assertIn(ALIAS, t['from'])
        msg, _, _ = W.build_detail(self.vue, self.reponse(uid, intent='envoyer'))   # sans choix : l'adresse qui a reçu
        self.assertIn(ALIAS, str(msg['From']))

    def test_nouveau_message_identite_par_defaut(self):
        CP.ajouter_identite(self.desk, 'admin', self.ident, 'pas-encore@exemple-cabinet.test')
        t = W.template(self.vue, 'nouveau')
        self.assertEqual(t['identite'], ADRESSE)
        self.assertEqual(sorted(i['adresse'] for i in t['identites']), sorted([ADRESSE, ALIAS]))   # alias à confirmer : jamais proposé
        self.assertEqual(t['compte_libelle'], 'Administration')

    def test_repondre_a_tous_sans_les_adresses_du_compte(self):
        uid = FakeIMAP.add('INBOX', recu(to=ADRESSE, cc=ALIAS + ', autre@example.test'))
        t = W.template(self.vue, 'repondre_tous', uid, 'INBOX')
        self.assertIn('autre@example.test', t['cc'])
        self.assertNotIn(ALIAS, t['cc'])
        self.assertNotIn(ADRESSE, t['cc'] + t['to'])

    def test_compte_historique_inchange(self):
        t = W.template(self.desk, 'nouveau')
        self.assertEqual((t['compte'], t['identite']), ('', 'cabinet@example.test'))


class RedactionParAdresse(Base):
    def test_brouillon_et_envoi_designent_le_compte_de_l_adresse(self):
        self.enable()
        uid = FakeIMAP.add('INBOX', recu(to=ADRESSE))
        donnees = {'mode': 'repondre', 'source_uid': uid, 'source_folder': 'INBOX', 'source_uidvalidity': str(FakeIMAP.validity['INBOX']),
                   'to': 'confrere@example.test', 'subject': 'Re', 'html': '<p>Bien reçu.</p>'}
        r = corps(web440.api(env(corps=donnees), self.desk, AUTH, '', 'm5628/brouillon', {'compte': self.ident}, 'POST'))
        self.assertTrue(r.get('uid'), r)
        self.assertEqual(len(FakeIMAP.folders['Brouillons']), 1)                    # Brouillons du compte ajouté
        self.assertEqual(len(FakeIMAP.folders['Drafts']), 1)                        # celui du cabinet : seulement le brouillon du montage
        r = corps(web440.api(env(corps=dict(donnees, compte='')), self.desk, AUTH, '', 'm5628/envoyer', {'compte': self.ident}, 'POST'))
        self.assertEqual((r.get('compte'), r.get('expediteur')), (self.ident, ADRESSE))   # le compte de l'adresse prime sur le corps


class EcranEtDroits(Base):
    def test_liste_des_comptes_sans_secret(self):
        r = CP.api(env(), self.desk, AUTH, '', CP.PREFIXE + 'liste', {}, 'GET')
        self.assertEqual(r['status'], '200 OK')
        d = corps(r)
        self.assertEqual(sorted(c['id'] for c in d['comptes']), sorted([self.hist, self.ident]))
        self.assertEqual(set(d['preferences']), {'new_fullscreen', 'reply_fullscreen'})
        self.assertNotIn('mot-de-passe-fictif', r['body'])
        self.assertNotIn('config', r['body'])
        self.assertFalse({'port', 'hote_imap', 'hote_smtp', 'utilisateur'} & {k for c in d['comptes'] for k in c})

    def test_droits_serveur_et_poste_de_travail(self):
        from agent.standalone_auth import allowed
        for role, attendu in (('administrateur', True), ('avocat', True), ('assistant', False)):
            self.assertIs(CP.allowed(role, 'GET', CP.PREFIXE + 'liste'), attendu)
            self.assertTrue(allowed(role, 'GET', '/api440/' + CP.PREFIXE + 'liste'))   # poste : lectures ouvertes, le module tranche
            statut = CP.api(env(role), self.desk, AUTH, '', CP.PREFIXE + 'liste', {}, 'GET')['status']
            self.assertEqual(statut, '200 OK' if attendu else '403 Forbidden')
        self.assertFalse(CP.allowed('administrateur', 'POST', CP.PREFIXE + 'liste'))
        for geste in ('identite/ajouter', 'identite/confirmer'):
            self.assertTrue(allowed('administrateur', 'POST', '/api440/' + CP.PREFIXE + geste))
            self.assertFalse(allowed('avocat', 'POST', '/api440/' + CP.PREFIXE + geste))

    def test_alias_depuis_la_carte_comptes(self):
        CP.ajouter_identite(self.desk, 'admin', self.ident, ALIAS)
        html = CP.section_html(self.desk, '/api/', 'admin', 'administrateur')
        self.assertIn(CP.PREFIXE + 'identite/ajouter', html)
        self.assertIn(CP.PREFIXE + 'identite/confirmer', html)
        self.assertIn('à confirmer', html)
        avocat = CP.section_html(self.desk, '/api/', 'avocat1', 'avocat')
        self.assertIn(ALIAS, avocat)                                                 # visible, mais sans geste
        self.assertNotIn('identite/ajouter', avocat)
        self.assertNotIn('identite/confirmer', avocat)

    def test_script_de_l_ecran_charge_avant_la_liste(self):
        from agent.ui_helpers import enhance
        html = enhance('<html><head></head><body></body></html>', '/p', 'jeton', False)
        self.assertLess(html.index('v56129-messagerie.js'), html.index('/static/v5625.js'))
        self.assertLess(html.index('v56129-messagerie.js'), html.index('/static/v5628.js'))
        self.assertEqual(web440.STATIC['/static/v56129-messagerie.js'], 'text/javascript')
        js = (Path(web440.__file__).parent / 'static' / 'v56129-messagerie.js').read_text(encoding='utf-8')
        self.assertNotIn('innerHTML', js)                                            # rien du serveur n'est injecté tel quel
        for attendu in ('compte=', 'new_fullscreen', 'reply_fullscreen', 'Tous les comptes', 'Compte affiché'):
            self.assertIn(attendu, js)

    def test_compte_de_chaque_appel_dans_une_page_simulee(self):
        import shutil
        import subprocess
        node = shutil.which('node')
        if not node:
            self.skipTest('Node absent')
        racine = Path(__file__).resolve().parent.parent
        r = subprocess.run([node, str(racine / 'tests' / 'messagerie56129.cjs'), str(racine)], capture_output=True, text=True, timeout=60)
        self.assertEqual((r.returncode, r.stdout.strip()), (0, 'ok'), r.stderr)


if __name__ == '__main__':
    unittest.main()
