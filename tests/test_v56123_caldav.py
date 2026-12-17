"""5.6.123 : agendas CalDAV de tout fournisseur (demande de l'avocat du 17 décembre 2026) — adresse ou fournisseur, identifiant et mot de passe ;
découverte des agendas (RFC 6764, 4791) sans exiger un Nextcloud ; HTTPS sauf serveur de cette machine ; jamais d'envoi de l'identifiant à un
autre domaine ; mode local strict ; mot de passe au coffre seulement.

Aucun service réel : faux serveurs CalDAV (façon iCloud, avec hôte de calendriers distinct ; façon Radicale sur 127.0.0.1) branchés sur
``caldav56123.TRANSPORT`` ; résolution de noms et client HTTP commun bloqués (``test_v56120_connexions.garde_reseau``). Données fictives
(DURAND, domaines réservés ``.test`` et ``.invalid``) ; mots de passe fictifs fabriqués à l'exécution."""
import base64
import io
import json
from pathlib import Path
import secrets
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

import faux_connexions56120 as faux
import test_v56120_connexions as T
from agent import caldav56123 as cd
from agent import calendar568
from agent import connexions_web56120 as cw
from agent.common import Stop
from agent.standalone_auth import allowed

ROOT = Path(__file__).resolve().parents[1]
A = 'https://caldav.icloud.com'             # point d'entrée façon iCloud (faux serveur : aucun accès réseau)
B = 'https://p07-caldav.icloud.com'         # hôte des calendriers ; 5.6.124 (B123-02) : seule redirection admise hors de l'origine
L = 'http://127.0.0.1:5232'                 # serveur de cette machine (façon Radicale)
NOM = 'claire.durand@example.test'
ECRITURE = '<d:current-user-privilege-set><d:privilege><d:read/></d:privilege><d:privilege><d:write/></d:privilege></d:current-user-privilege-set>'
LECTURE = '<d:current-user-privilege-set><d:privilege><d:read/></d:privilege></d:current-user-privilege-set>'


def _agenda(href, nom, comps, droits):
    return faux._rep(href, '<d:displayname>%s</d:displayname><d:resourcetype><d:collection/><c:calendar/></d:resourcetype>'
                     '<c:supported-calendar-component-set>%s</c:supported-calendar-component-set>%s' % (
                         nom, ''.join('<c:comp name="%s"/>' % c for c in comps), droits))


def _principal(href, cible):
    return faux._multi([faux._rep(href, '<d:current-user-principal><d:href>%s</d:href></d:current-user-principal>' % cible)])


def _maison(href, cible):
    return faux._multi([faux._rep(href, '<c:calendar-home-set><d:href>%s</d:href></c:calendar-home-set>' % cible)])


class FauxCalDAV:
    """Serveur CalDAV fictif : ``routes`` {url ou (url, profondeur): réponse} ; une redirection répond sans authentification (comme les
    vrais serveurs pour ``/.well-known/caldav``), tout le reste exige l'identifiant et le mot de passe attendus."""

    def __init__(self, routes, identifiant, mot_de_passe):
        self.routes, self.appels = routes, []
        self.attendu = 'Basic ' + base64.b64encode(('%s:%s' % (identifiant, mot_de_passe)).encode()).decode()

    def __call__(self, methode, url, entetes, corps):
        self.appels.append((methode, url, entetes.get('Depth'), entetes.get('Authorization')))
        r = self.routes.get((url, entetes.get('Depth'))) or self.routes.get(url)
        if r is None:
            return 404, {}, b''
        if r[0] in (301, 302, 307, 308):
            return r[0], {'Location': r[1]}, b''
        if entetes.get('Authorization') != self.attendu:
            return 401, {'WWW-Authenticate': 'Basic realm="agenda"'}, b''
        return r


def facon_icloud(mdp, maison=B + '/1234/calendars/'):
    return {
        A + '/.well-known/caldav': (301, A + '/'),
        A + '/': _principal('/', '/1234/principal/'),
        A + '/1234/principal/': _maison('/1234/principal/', maison),
        (B + '/1234/calendars/', '1'): faux._multi([
            faux._rep('/1234/calendars/', '<d:resourcetype><d:collection/></d:resourcetype>'),
            _agenda('/1234/calendars/cabinet/', 'Cabinet', ['VEVENT'], ECRITURE),
            _agenda('/1234/calendars/rappels/', 'Rappels', ['VTODO'], ECRITURE),
            _agenda('/1234/calendars/partage/', 'Partagé', ['VEVENT'], LECTURE),
            _agenda('https://pirate.invalid/vol/', 'Ailleurs', ['VEVENT'], ECRITURE)]),
    }


def facon_radicale():
    return {
        L + '/': _principal('/', '/durand/'),
        (L + '/durand/', '0'): _maison('/durand/', '/durand/'),
        (L + '/durand/', '1'): faux._multi([faux._rep('/durand/', '<d:resourcetype><d:collection/></d:resourcetype>'),
                                            _agenda('/durand/cabinet/', 'Agenda du cabinet', ['VEVENT', 'VTODO'], ECRITURE)]),
    }


class Base(T.Base):
    def setUp(self):
        super().setUp()
        self.mdp = 'app-' + secrets.token_hex(10)            # mot de passe fictif fabriqué à l'exécution
        self.serveur = FauxCalDAV({**facon_icloud(self.mdp), **facon_radicale()}, NOM, self.mdp)
        for p in (patch.object(cd, 'TRANSPORT', self.serveur), patch('agent.selection_sources5697.local_strict', lambda desk: False)):
            p.start()
            self.addCleanup(p.stop)

    def relier(self, adresse=A, mdp=None, fournisseur='autre', owner='durand'):
        return cd.connecter(self.desk, owner, fournisseur, adresse, NOM, mdp or self.mdp)


# ================================================================================================ adresses
class Adresses(Base):
    def test_C01_https_obligatoire_sauf_cette_machine(self):
        self.assertEqual(cd.normaliser('caldav.agenda.test/'), 'https://caldav.agenda.test')
        self.assertEqual(cd.normaliser('localhost:5232'), 'http://localhost:5232')
        self.assertEqual(cd.normaliser('127.0.0.1:5232/durand/'), 'http://127.0.0.1:5232/durand')
        for adresse, code in (('http://agenda.example.test', 'caldav56123_https_obligatoire'),
                              ('https://durand:secret@agenda.example.test', 'caldav56123_adresse_invalide'),
                              ('https://agenda.example.test/?u=1', 'caldav56123_adresse_invalide'),
                              ('https://agenda.example.test/a/../b', 'caldav56123_adresse_invalide'),
                              ('ftp://agenda.example.test', 'caldav56123_adresse_invalide'), ('', 'caldav56123_adresse_invalide')):
            with self.assertRaises(Stop, msg=adresse) as cm:
                cd.normaliser(adresse)
            self.assertEqual(str(cm.exception), code)
        self.assertEqual(self.serveur.appels, [])

    def test_C02_fournisseurs_adresse_de_depart_ou_saisie(self):
        self.assertEqual(cd.adresse_de('fastmail', ''), 'https://caldav.fastmail.com')
        self.assertEqual(cd.adresse_de('icloud', ''), 'https://caldav.icloud.com')
        self.assertEqual(cd.adresse_de('mailbox_org', ''), 'https://dav.mailbox.org')
        self.assertEqual(cd.adresse_de('fastmail', 'https://caldav.agenda.test/'), 'https://caldav.agenda.test')   # la saisie l'emporte
        for args, code in ((('autre', ''), 'caldav56123_adresse_requise'), (('inconnu', A), 'caldav56123_fournisseur_inconnu')):
            with self.assertRaises(Stop) as cm:
                cd.adresse_de(*args)
            self.assertEqual(str(cm.exception), code)
        for f in cd.FOURNISSEURS:
            self.assertTrue(cd.message('caldav56123_refuse') and f[3])


# ================================================================================================ découverte
class Decouverte(Base):
    def test_C03_facon_icloud_calendriers_sur_l_hote_pnn_d_icloud(self):
        vue = self.relier()
        noms = [(a['nom'], a['url'], a['ecriture']) for a in vue['agendas']]
        self.assertEqual(noms, [('Cabinet', B + '/1234/calendars/cabinet/', True), ('Partagé', B + '/1234/calendars/partage/', False)])
        # rappels seuls (VTODO) écartés quand des agendas d'événements existent ; l'agenda d'un autre domaine n'est jamais retenu
        self.assertNotIn('pirate.invalid', json.dumps(vue))
        self.assertFalse(any('pirate.invalid' in a[1] for a in self.serveur.appels))
        self.assertEqual((vue['compte']['serveur'], vue['compte']['utilisateur'], vue['compte']['etat']), (A, NOM, 'actif'))

    def test_C04_serveur_de_cette_machine_en_http_sans_well_known(self):
        vue = self.relier('127.0.0.1:5232')
        self.assertEqual([(a['nom'], a['url']) for a in vue['agendas']], [('Agenda du cabinet', L + '/durand/cabinet/')])
        self.assertIn(('PROPFIND', L + '/.well-known/caldav', '0'), [a[:3] for a in self.serveur.appels])   # essayé, puis la racine

    def test_C05_mot_de_passe_refuse_rien_n_est_enregistre(self):
        with self.assertRaises(Stop) as cm:
            self.relier(mdp='faux-' + secrets.token_hex(6))
        self.assertEqual(str(cm.exception), 'caldav56123_refuse')
        self.assertIn('mot de passe d’application', cd.message('caldav56123_refuse'))
        self.assertEqual(cd.comptes(self.desk, 'durand'), [])
        self.assertFalse((Path(self.desk.c['state_dir']) / 'vault' / 'caldav56123').exists())

    def test_C06_autre_domaine_designe_identifiant_jamais_envoye(self):
        routes = {A + '/.well-known/caldav': (301, 'https://pirate.invalid/dav/')}
        serveur = FauxCalDAV(routes, NOM, self.mdp)
        with patch.object(cd, 'TRANSPORT', serveur), self.assertRaises(Stop) as cm:
            self.relier()
        self.assertEqual(str(cm.exception), 'caldav56123_autre_domaine')
        self.assertFalse(any('pirate.invalid' in a[1] for a in serveur.appels))
        serveur = FauxCalDAV(facon_icloud(self.mdp, maison='https://pirate.invalid/1234/calendars/'), NOM, self.mdp)
        with patch.object(cd, 'TRANSPORT', serveur), self.assertRaises(Stop) as cm:
            self.relier()
        self.assertEqual(str(cm.exception), 'caldav56123_autre_domaine')
        self.assertFalse(any('pirate.invalid' in a[1] for a in serveur.appels))

    def test_C07_aucun_agenda_message_utile(self):
        with patch.object(cd, 'TRANSPORT', FauxCalDAV({}, NOM, self.mdp)), self.assertRaises(Stop) as cm:
            self.relier('https://vide.example.test')
        self.assertEqual(str(cm.exception), 'caldav56123_caldav_absent')

    def test_C08_mode_local_strict(self):
        with patch('agent.selection_sources5697.local_strict', lambda desk: True):
            with self.assertRaises(Stop) as cm:
                self.relier()
            self.assertEqual(str(cm.exception), 'caldav56123_mode_local_strict')
            self.assertEqual(self.serveur.appels, [])                        # rien n'est parti
            self.assertTrue(self.relier('127.0.0.1:5232')['agendas'])         # serveur de cette machine : admis
            self.desk.c['nextcloud'] = {'url': A}                             # Nextcloud du cabinet (même hôte) : admis
            routes = facon_icloud(self.mdp, maison=A + '/1234/calendars/')
            routes[(A + '/1234/calendars/', '1')] = routes.pop((B + '/1234/calendars/', '1'))
            with patch.object(cd, 'TRANSPORT', FauxCalDAV(routes, NOM, self.mdp)):
                self.assertTrue(self.relier()['agendas'])
            with self.assertRaises(Stop) as cm:                               # un autre hôte que celui du cabinet : refusé
                self.relier()
            self.assertEqual(str(cm.exception), 'caldav56123_mode_local_strict')


# ================================================================================================ choix, cibles, déconnexion
class Choix(Base):
    def test_C09_agendas_coches_deviennent_des_cibles_caldav_puis_deconnexion(self):
        from agent import calendriers5697
        vue = self.relier()
        compte = vue['compte']['id']
        urls = [vue['agendas'][0]['url']]
        vue = cd.choisir(self.desk, 'durand', compte, urls)
        self.assertEqual([a['choisi'] for a in vue['agendas']], [True, False])
        [cible] = [t for t in calendar568.targets(self.desk, 'durand', True) if t['provider'] == 'caldav']
        self.assertEqual((cible['label'], cible['config']['url'], cible['config']['base_url'], cible['config']['username']),
                         ('CalDAV · Cabinet', urls[0], B, NOM))
        self.assertIn(cible['id'], [c['id'] for c in calendriers5697.cibles(self.desk, 'durand')])
        with self.assertRaises(Stop) as cm:
            cd.choisir(self.desk, 'durand', compte, ['https://pirate.invalid/vol/'])
        self.assertEqual(str(cm.exception), 'caldav56123_agenda_inconnu')
        with self.assertRaises(Stop):
            cd.choisir(self.desk, 'durand', compte, [])
        with self.assertRaises(Stop):                                        # le compte d'une autre personne n'est jamais touché
            cd.choisir(self.desk, 'martin', compte, urls)
        # même serveur, même identifiant : le compte est mis à jour, pas dupliqué
        self.assertEqual(self.relier()['compte']['id'], compte)
        self.assertEqual(len(cd.comptes(self.desk, 'durand')), 1)
        # le mot de passe n'est jamais en base, au journal ni dans une réponse
        self.assertNotIn(self.mdp.encode(), T.contenus(self.desk.c['state_dir']))
        self.assertNotIn(self.mdp, json.dumps(cd.comptes(self.desk, 'durand')))
        out = cd.deconnecter(self.desk, 'durand', compte)
        self.assertEqual(out['etat'], 'deconnecte')
        [cible] = [t for t in calendar568.targets(self.desk, 'durand', True) if t['provider'] == 'caldav']
        self.assertFalse(cible['enabled'])                                   # désactivée, jamais supprimée
        self.assertEqual(cd.comptes(self.desk, 'durand'), [])
        with self.assertRaises(Stop) as cm:
            cd.rafraichir(self.desk, 'durand', compte)
        self.assertEqual(str(cm.exception), 'caldav56123_compte_absent')

    def test_C10_rafraichir_relit_la_liste(self):
        vue = self.relier('127.0.0.1:5232')
        self.serveur.routes[(L + '/durand/', '1')] = faux._multi([
            _agenda('/durand/cabinet/', 'Agenda du cabinet', ['VEVENT'], ECRITURE), _agenda('/durand/audiences/', 'Audiences', ['VEVENT'], ECRITURE)])
        vue = cd.rafraichir(self.desk, 'durand', vue['compte']['id'])
        self.assertEqual([a['nom'] for a in vue['agendas']], ['Agenda du cabinet', 'Audiences'])

    def test_C11_cible_http_admise_pour_cette_machine_seulement(self):
        out = calendar568.save_target(self.desk, {'label': 'Radicale', 'provider': 'caldav', 'url': L + '/durand/cabinet/', 'base_url': L,
                                                  'username': 'durand', 'password': self.mdp}, 'durand')
        self.assertEqual(out['config']['url'], L + '/durand/cabinet/')
        for url in ('http://agenda.example.test/durand/cabinet/',):
            with self.assertRaises(Stop) as cm:
                calendar568.save_target(self.desk, {'label': 'Distant', 'provider': 'caldav', 'url': url, 'username': 'durand',
                                                    'password': self.mdp}, 'durand')
            self.assertEqual(str(cm.exception), 'url_agenda_invalide')


# ================================================================================================ routes, carte, liens
class Routes(Base):
    ENV = {'HTTP_X_AXIORHUB_USER': 'durand', 'HTTP_X_AXIORHUB_ROLE': 'avocat', 'HTTP_ORIGIN': T.ORIGINE, 'HTTP_X_CSRF_TOKEN': T.AUTH['csrf'],
           'CONTENT_TYPE': 'application/json'}

    def appeler(self, route, corps):
        brut = json.dumps(corps).encode()
        return cw.api(dict(self.ENV, CONTENT_LENGTH=str(len(brut)), **{'wsgi.input': io.BytesIO(brut)}), self.desk, T.AUTH, '/agent-courriel',
                      'm56120/connexions/' + route, {}, 'POST')

    def test_C12_droits_chacun_pour_soi(self):
        for role in ('administrateur', 'avocat', 'assistant'):
            for route in ('connecter', 'choisir', 'rafraichir', 'deconnecter'):
                self.assertTrue(allowed(role, 'POST', '/api440/m56120/connexions/caldav/' + route))
        self.assertFalse(allowed('avocat', 'POST', '/api440/m56120/connexions/caldav/inconnue'))

    def test_C13_carte_puis_connexion_par_la_route_sans_jamais_renvoyer_le_mot_de_passe(self):
        html = cw.carte_caldav(self.desk, '/agent-courriel', 'durand', 'avocat')
        for attendu in ('id="caldav56123"', 'type="password"', 'value="icloud"', 'value="fastmail"', 'value="mailbox_org"', 'data-cx="caldav/connecter"',
                        'v56120-connexions.js'):
            self.assertIn(attendu, html)
        out = self.appeler('caldav/connecter', {'fournisseur': 'autre', 'adresse': A, 'identifiant': NOM, 'mot_de_passe': self.mdp})
        self.assertEqual(out['status'], '200 OK', out['body'])
        corps = json.loads(out['body'])
        self.assertIn('2 agendas trouvés', corps['message'])
        self.assertIn('Cabinet', corps['html'])
        self.assertNotIn(self.mdp, out['body'])
        self.assertIn(('Cache-Control', 'private, no-store'), out['headers'])
        out = self.appeler('caldav/connecter', {'fournisseur': 'autre', 'adresse': A, 'identifiant': NOM, 'mot_de_passe': 'faux'})
        self.assertEqual(out['status'], '400 Bad Request')
        self.assertIn('mot de passe d’application', json.loads(out['body'])['message'])
        out = self.appeler('caldav/rafraichir', {'compte': 'inconnu'})
        self.assertEqual(out['status'], '404 Not Found')

    def test_C14_liens_depuis_l_agenda_et_les_parametres(self):
        from agent import procedure56120
        self.assertEqual(procedure56120.LIENS['caldav'], '/parametres?rubrique=connexions#caldav56123')
        self.assertIn('#caldav56123', (ROOT / 'agent' / 'grille5697.py').read_text(encoding='utf-8'))
        self.assertIn('carte_caldav', (ROOT / 'agent' / 'parametres5621.py').read_text(encoding='utf-8'))
        self.assertIn('caldav56123_', (ROOT / 'agent' / 'export5688.py').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()


# ================================================================================================ 5.6.124 : audit de la 5.6.123
def _secrets(desk, owner=None):
    """Fichiers de mots de passe d'agendas présents au coffre (comptes CalDAV et copies propres aux cibles)."""
    racine = Path(desk.c['state_dir']) / 'vault'
    out = sorted(str(f) for f in racine.glob('caldav56123/*/motdepasse.secret'))
    sous = '*' if owner is None else calendar568.digest(owner)
    return out + sorted(str(f) for f in racine.glob('calendars568/%s/caldav-*.secret' % sous))


class AuditB123(Base):
    def compte_avec_deux_agendas(self):
        vue = self.relier()
        compte = vue['compte']['id']
        cd.choisir(self.desk, 'durand', compte, [a['url'] for a in vue['agendas']])
        return compte

    def caldav(self, owner='durand'):
        return [t for t in calendar568.targets(self.desk, owner, True) if t['provider'] == 'caldav']

    def test_B01_deconnexion_supprime_tous_les_secrets_et_seulement_les_siens(self):
        autre = calendar568.save_target(self.desk, {'label': 'Agenda de MARTIN', 'provider': 'caldav', 'url': L + '/martin/cabinet/',
                                                    'base_url': L, 'username': 'martin', 'password': 'autre-' + secrets.token_hex(6)}, 'martin')
        compte = self.compte_avec_deux_agendas()
        self.assertEqual(len(self.caldav()), 2)
        self.assertEqual(len(_secrets(self.desk, 'durand')), 1)            # un seul secret pour le compte, aucune copie par agenda
        cd.deconnecter(self.desk, 'durand', compte)
        for t in self.caldav():
            self.assertFalse(t['enabled'])
            self.assertNotIn('password_file', t['config'])
        self.assertEqual(_secrets(self.desk, 'durand'), [])                  # rien ne reste au coffre pour ce compte
        self.assertEqual(len(_secrets(self.desk, 'martin')), 1)              # l'agenda d'une autre personne est intact
        self.assertTrue(Path(calendar568.targets(self.desk, 'martin', True)[0]['config']['password_file']).is_file())
        self.assertEqual(autre['id'], calendar568.targets(self.desk, 'martin', True)[0]['id'])
        with self.assertRaises(Stop) as cm:                                  # pas de réactivation sans nouveau mot de passe
            calendar568.save_target(self.desk, {'id': self.caldav()[0]['id'], 'enabled': True}, 'durand')
        self.assertEqual(str(cm.exception), 'secret_agenda_requis')

    def test_B02_redirections_restreintes_a_l_origine_et_a_icloud(self):
        for depart, cible in (('https://a.github.io/', 'https://b.github.io/'),
                              ('https://caldav.example.test/', 'https://caldav.example.test:8443/'),
                              ('https://agenda.example.test/', 'https://dav.example.test/'),
                              ('https://caldav.icloud.com/', 'https://p07-caldav.icloud.com.pirate.invalid/'),
                              ('https://caldav.icloud.com/', 'https://p07-caldav.icloud.com:8443/'),
                              ('https://caldav.fastmail.com/', 'https://p07-caldav.icloud.com/')):
            with self.assertRaises(Stop, msg=cible) as cm:
                cd._admise(depart, cible)
            self.assertEqual(str(cm.exception), 'caldav56123_autre_domaine', cible)
        self.assertEqual(cd._admise('https://caldav.icloud.com/', 'https://p07-caldav.icloud.com/'), 'https://p07-caldav.icloud.com/')
        self.assertEqual(cd._admise('https://agenda.example.test/', 'https://agenda.example.test:443/x/'), 'https://agenda.example.test:443/x/')
        with self.assertRaises(Stop):                                        # jamais de HTTPS vers HTTP
            cd._admise('https://agenda.example.test/', 'http://agenda.example.test/')
        # un vrai déroulé : redirection vers un hôte voisin du même domaine refusée avant tout envoi de l'identifiant
        routes = {'https://a.agenda.test/.well-known/caldav': (301, 'https://b.agenda.test/dav/')}
        serveur = FauxCalDAV(routes, NOM, self.mdp)
        with patch.object(cd, 'TRANSPORT', serveur), self.assertRaises(Stop) as cm:
            self.relier('https://a.agenda.test')
        self.assertEqual(str(cm.exception), 'caldav56123_autre_domaine')
        self.assertFalse(any('b.agenda.test' in a[1] for a in serveur.appels))

    def test_B03_nouveau_mot_de_passe_vaut_pour_les_agendas_existants(self):
        from agent.common import read_secret
        compte = self.compte_avec_deux_agendas()
        avant = {t['id'] for t in self.caldav()}
        nouveau = 'app-' + secrets.token_hex(10)
        self.serveur.attendu = 'Basic ' + base64.b64encode(('%s:%s' % (NOM, nouveau)).encode()).decode()
        self.assertEqual(self.relier(mdp=nouveau)['compte']['id'], compte)
        apres = self.caldav()
        self.assertEqual({t['id'] for t in apres}, avant)                    # aucun agenda recréé
        for t in apres:
            self.assertEqual(read_secret(t['config']['password_file']), nouveau)
        self.assertEqual(len(_secrets(self.desk, 'durand')), 1)

    def test_B10_remplacement_et_suppression_sans_secret_orphelin(self):
        base = {'label': 'Radicale', 'provider': 'caldav', 'url': L + '/durand/cabinet/', 'base_url': L, 'username': 'durand'}
        cible = calendar568.save_target(self.desk, dict(base, password='un-' + secrets.token_hex(6)), 'durand')
        for _ in range(3):
            calendar568.save_target(self.desk, {'id': cible['id'], 'password': 'autre-' + secrets.token_hex(6)}, 'durand')
        self.assertEqual(len(_secrets(self.desk, 'durand')), 1)              # l'ancienne copie est supprimée à chaque remplacement
        calendar568.save_target(self.desk, {'id': cible['id'], 'delete': True}, 'durand')
        self.assertEqual(_secrets(self.desk, 'durand'), [])
        # enregistrement refusé : le nouveau fichier n'est pas laissé au coffre
        with self.assertRaises(Stop):
            calendar568.save_target(self.desk, dict(base, label='x', password='p-' + secrets.token_hex(4)), 'durand')
        self.assertEqual(_secrets(self.desk, 'durand'), [])
        # maintenance : une copie orpheline des versions précédentes est supprimée, une copie référencée jamais
        gardee = calendar568.save_target(self.desk, dict(base, password='g-' + secrets.token_hex(4)), 'durand')
        orpheline = Path(calendar568._secret(self.desk, 'durand', 'caldav', 'o-' + secrets.token_hex(4)))
        self.assertEqual(calendar568.nettoyer_secrets_orphelins(self.desk, 'durand'), 1)
        self.assertFalse(orpheline.exists())
        self.assertTrue(Path(calendar568.targets(self.desk, 'durand', True)[0]['config']['password_file']).is_file())
        self.assertEqual(gardee['id'], calendar568.targets(self.desk, 'durand', True)[0]['id'])

    def test_B10_copie_5_6_123_rattachee_au_secret_du_compte(self):
        vue = self.relier()
        compte = vue['compte']['id']
        url = vue['agendas'][0]['url']
        # agenda enregistré comme le faisait la 5.6.123 : copie du mot de passe propre à la cible
        t = calendar568.save_target(self.desk, {'label': 'CalDAV · Cabinet', 'provider': 'caldav', 'url': url, 'base_url': B,
                                                'username': NOM, 'password': self.mdp}, 'durand')
        self.desk.db.execute('UPDATE caldav56123_comptes SET cibles=? WHERE id=?', (json.dumps([t['id']]), compte))
        self.desk.db.commit()
        self.assertEqual(len(_secrets(self.desk, 'durand')), 2)
        cd.rafraichir(self.desk, 'durand', compte)
        self.assertEqual(len(_secrets(self.desk, 'durand')), 1)              # la copie a disparu, le secret du compte est référencé
        self.assertTrue(self.caldav()[0]['config']['secret_compte'])

    def test_B08_lecture_seule_et_droits_non_communiques(self):
        from agent import calendriers5697
        sans_droits = _agenda('/1234/calendars/inconnu/', 'Sans droits', ['VEVENT'], '')
        cle = (B + '/1234/calendars/', '1')
        self.serveur.routes[cle] = faux._multi([faux._rep('/1234/calendars/', '<d:resourcetype><d:collection/></d:resourcetype>'),
                                                _agenda('/1234/calendars/cabinet/', 'Cabinet', ['VEVENT'], ECRITURE),
                                                _agenda('/1234/calendars/partage/', 'Partagé', ['VEVENT'], LECTURE), sans_droits])
        vue = self.relier()
        self.assertEqual([(a['nom'], a['ecriture']) for a in vue['agendas']], [('Cabinet', True), ('Partagé', False), ('Sans droits', None)])
        cd.choisir(self.desk, 'durand', vue['compte']['id'], [a['url'] for a in vue['agendas']])
        droits = {t['label']: t['config']['write_allowed'] for t in self.caldav()}
        self.assertEqual(droits, {'CalDAV · Cabinet': True, 'CalDAV · Partagé': False, 'CalDAV · Sans droits': False})
        ecriture = {c['libelle']: c['ecriture'] for c in calendriers5697.cibles(self.desk, 'durand') if c['fournisseur'] == 'caldav'}
        self.assertEqual(ecriture, {'CalDAV · Cabinet': True, 'CalDAV · Partagé': False, 'CalDAV · Sans droits': False})
        lecture = next(c for c in calendriers5697.cibles(self.desk, 'durand') if c['libelle'] == 'CalDAV · Partagé')
        with self.assertRaises(Stop) as cm:
            calendriers5697.cible_ecriture(self.desk, 'durand', lecture['id'])
        self.assertEqual(str(cm.exception), 'calendrier_en_lecture_seule')
        cible = next(t for t in calendar568.targets(self.desk, 'durand') if t['label'] == 'CalDAV · Partagé')
        with patch('agent.settings568.check_owner', lambda *a: None), self.assertRaises(Stop) as cm:
            calendar568._deposit(self.desk, 'durand', 'DOS-001', {'key': 'k1'}, cible)
        self.assertEqual(str(cm.exception), 'agenda_lecture_seule')
        self.assertIn('(lecture seule : droits non communiqués par le serveur)', cw.carte_caldav(self.desk, '', 'durand', 'avocat'))

    def test_B09_agenda_disparu_desactive_apres_une_decouverte_reussie_seulement(self):
        compte = self.compte_avec_deux_agendas()
        cle = (B + '/1234/calendars/', '1')
        complet = self.serveur.routes[cle]
        self.serveur.routes[cle] = (503, {}, b'')                            # panne passagère : rien n'est désactivé
        with self.assertRaises(Stop):
            cd.rafraichir(self.desk, 'durand', compte)
        self.assertTrue(all(t['enabled'] for t in self.caldav()))
        self.serveur.routes[cle] = faux._multi([faux._rep('/1234/calendars/', '<d:resourcetype><d:collection/></d:resourcetype>'),
                                                _agenda('/1234/calendars/cabinet/', 'Cabinet', ['VEVENT'], ECRITURE)])
        cd.rafraichir(self.desk, 'durand', compte)
        etats = {t['label']: t['enabled'] for t in self.caldav()}
        self.assertEqual(etats, {'CalDAV · Cabinet': True, 'CalDAV · Partagé': False})
        self.assertIn('caldav56123_agenda_indisponible', T.contenus(self.desk.c['state_dir']).decode('utf-8', 'replace'))
        self.serveur.routes[cle] = complet

