"""5.6.121 (lot OS) : FAUX services des « Recherches ouvertes » sur 127.0.0.1, pour les essais et les parcours seulement.

Un seul serveur HTTP local répond, aux formes des documentations publiques :
- ``/iana/rdap/dns.json`` : amorce RDAP de l'IANA (RFC 9224) ; l'extension ``test`` y renvoie vers un faux registre ;
- ``/rdap/domain/<nom>`` : réponse RDAP d'un domaine (RFC 9083) ; un nom inconnu répond 404 ;
- ``/wayback/available`` : API de disponibilité de la Wayback Machine (``archived_snapshots.closest``) ;
- ``/crtsh/?q=…&output=json`` : liste de certificats au format de crt.sh ;
- ``/entreprises/search`` et ``/bodacc/…`` : API Recherche d'entreprises et BODACC (pour la fiche entreprise) ;
- ``/site/…`` : page d'accueil du site visé (en-têtes, générateur, mentions légales), lue par le transport des essais.

Aucun appel vers les vrais services : le client des essais remplace les adresses officielles par ce serveur (même chemin, mêmes paramètres)
et refuse toute autre adresse. Données fictives seulement (ZORVAL, KERVILAC, DURAND, domaine example.test) ; le SIREN fictif est construit à
l'exécution.
"""
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import re
import threading
from urllib.parse import parse_qs, urlsplit

SIREN = ''.join(('9', '0' * 7, '1'))          # SIREN fictif construit à l'exécution
DOMAINE = 'zorval.example.test'
REGISTRE = 'rdap.registre.example.test'

PAGE_SITE = ('<!doctype html><html><head><title>ZORVAL — boutique fictive</title><meta name="generator" content="WordPress 6.0 (fictif)">'
             '<script src="/wp-content/themes/fictif/app.js"></script></head><body><h1>ZORVAL</h1>'
             '<a href="/mentions-legales">Mentions légales</a></body></html>').encode('utf-8')


def _rdap(nom):
    return {'objectClassName': 'domain', 'ldhName': nom, 'status': ['active', 'client transfer prohibited'],
            'events': [{'eventAction': 'registration', 'eventDate': '2019-03-04T10:00:00Z'}, {'eventAction': 'expiration', 'eventDate': '2031-03-04T10:00:00Z'},
                       {'eventAction': 'last changed', 'eventDate': '2025-01-10T10:00:00Z'}],
            'entities': [{'roles': ['registrar'], 'handle': 'R-FICTIF', 'publicIds': [{'type': 'IANA Registrar ID', 'identifier': '9999'}],
                          'vcardArray': ['vcard', [['version', {}, 'text', '4.0'], ['fn', {}, 'text', 'Bureau d’enregistrement fictif']]]},
                         {'roles': ['registrant'], 'vcardArray': ['vcard', [['version', {}, 'text', '4.0'], ['org', {}, 'text', 'ZORVAL SAS (fictive)']]]}],
            'nameservers': [{'ldhName': 'NS1.HEBERGEUR.EXAMPLE.TEST'}, {'ldhName': 'ns2.hebergeur.example.test'}],
            'secureDNS': {'delegationSigned': False},
            'links': [{'rel': 'self', 'href': 'https://%s/domain/%s' % (REGISTRE, nom)}]}


class FauxOsint:
    """Serveur local ; ``requetes`` : (service, méthode, chemin complet) ; ``erreur`` : {service: code HTTP} pour simuler un refus."""

    def __init__(self):
        self.requetes = []
        self.erreur = {}
        faux = self

        class Gestion(BaseHTTPRequestHandler):
            def log_message(self, *a):
                return

            def _envoyer(self, code, corps, ctype='application/json', entetes=()):
                brut = corps if isinstance(corps, bytes) else json.dumps(corps).encode()
                self.send_response(code)
                self.send_header('Content-Type', ctype)
                self.send_header('Content-Length', str(len(brut)))
                for k, v in entetes:
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(brut)

            def do_GET(self):
                u = urlsplit(self.path)
                service = u.path.split('/')[1]
                faux.requetes.append((service, 'GET', self.path, self.headers.get('Host', '')))
                code = faux.erreur.get(service)
                if code:
                    return self._envoyer(code, {'error': 'refus simulé'})
                q = {k: v[0] for k, v in parse_qs(u.query).items()}
                if u.path == '/iana/rdap/dns.json':
                    return self._envoyer(200, {'version': '1.0', 'publication': '2026-12-01T00:00:00Z',
                                               'services': [[['test'], ['http://%s/' % REGISTRE, 'https://%s/' % REGISTRE]], [['exemple'], ['https://rdap.autre.example.test/']]]})
                if u.path.startswith('/rdap/domain/'):
                    nom = u.path[len('/rdap/domain/'):]
                    if nom == DOMAINE or nom == 'kervilac.example.test':
                        return self._envoyer(200, _rdap(nom), 'application/rdap+json')
                    return self._envoyer(404, {'errorCode': 404, 'title': 'Not Found'}, 'application/rdap+json')
                if u.path == '/wayback/available':
                    ts = q.get('timestamp', '')
                    if 'inconnu' in q.get('url', ''):
                        return self._envoyer(200, {'url': q.get('url'), 'archived_snapshots': {}})
                    stamp = '20190405120000' if ts == '19960101' else ('20240615090000' if ts else '20261201080000')
                    return self._envoyer(200, {'url': q.get('url'), 'archived_snapshots': {'closest': {
                        'available': True, 'status': '200', 'timestamp': stamp, 'url': 'http://web.archive.org/web/%s/https://%s/' % (stamp, q.get('url', ''))}}})
                if u.path == '/crtsh/':
                    if q.get('output') != 'json':
                        return self._envoyer(400, {'error': 'format'})
                    d = q.get('q', '')
                    return self._envoyer(200, [
                        {'id': 1000000001, 'issuer_name': 'C=FR, O=Autorite Fictive, CN=Fictive CA', 'common_name': d, 'name_value': '%s\nwww.%s' % (d, d),
                         'not_before': '2019-03-05T00:00:00', 'not_after': '2019-06-03T00:00:00', 'entry_timestamp': '2019-03-05T01:00:00'},
                        {'id': 1000000002, 'issuer_name': 'C=FR, O=Autorite Fictive, CN=Fictive CA', 'common_name': d, 'name_value': '%s\nboutique.%s' % (d, d),
                         'not_before': '2026-10-01T00:00:00', 'not_after': '2026-12-30T00:00:00', 'entry_timestamp': '2026-10-01T01:00:00'},
                        {'id': 1000000002, 'issuer_name': 'C=FR, O=Autorite Fictive, CN=Fictive CA', 'common_name': d, 'name_value': d,
                         'not_before': '2026-10-01T00:00:00', 'not_after': '2026-12-30T00:00:00', 'entry_timestamp': '2026-10-01T01:00:00'}])
                if u.path == '/entreprises/search':
                    t = q.get('q', '').upper()
                    if 'ZORVAL' in t or SIREN in t:
                        return self._envoyer(200, {'results': [faux._entreprise()], 'total_results': 1})
                    if 'KERVILAC' in t:
                        return self._envoyer(200, {'results': [dict(faux._entreprise(), siren=SIREN[:-1] + '2', nom_raison_sociale='KERVILAC SARL (fictive)'),
                                                               dict(faux._entreprise(), siren=SIREN[:-1] + '3', nom_raison_sociale='KERVILAC HOLDING (fictive)')]})
                    return self._envoyer(200, {'results': [], 'total_results': 0})
                if u.path.startswith('/bodacc/'):
                    return self._envoyer(200, {'total_count': 1, 'results': [{
                        'id': 'A202600010001', 'dateparution': '2026-01-10', 'familleavis': 'modification', 'familleavis_lib': 'Modifications diverses',
                        'typeavis': 'annonce', 'typeavis_lib': 'Avis initial', 'commercant': 'ZORVAL SAS (fictive)', 'ville': 'Lyon', 'tribunal': 'Greffe fictif',
                        'registre': [SIREN[:3] + ' ' + SIREN[3:6] + ' ' + SIREN[6:], SIREN], 'url_complete': 'https://www.bodacc.fr/pages/annonces-commerciales-detail/?q.id=id:A202600010001'}]})
                if u.path.startswith('/site/'):
                    return self._envoyer(200, PAGE_SITE, 'text/html; charset=utf-8',
                                         (('Server', 'nginx'), ('X-Powered-By', 'PHP/8 (fictif)'), ('Set-Cookie', 'PHPSESSID=essai; Path=/'),
                                          ('Strict-Transport-Security', 'max-age=31536000')))
                return self._envoyer(404, {'error': 'inconnu'})

        self.serveur = ThreadingHTTPServer(('127.0.0.1', 0), Gestion)
        self.port = self.serveur.server_address[1]
        self.fil = threading.Thread(target=self.serveur.serve_forever, daemon=True)
        self.fil.start()

    @staticmethod
    def _entreprise():
        return {'siren': SIREN, 'nom_raison_sociale': 'ZORVAL SAS (fictive)', 'nom_complet': 'ZORVAL SAS (fictive)', 'nature_juridique': '5710',
                'etat_administratif': 'A', 'date_creation': '2019-02-01', 'activite_principale': '47.91B',
                'siege': {'siret': SIREN + '00011', 'adresse': '1 rue Fictive 69000 Lyon', 'code_postal': '69000', 'libelle_commune': 'Lyon'},
                'dirigeants': [{'nom': 'DURAND', 'prenoms': 'Alix', 'qualite': 'Président'}]}

    def services(self):
        return [r[0] for r in self.requetes]

    def arreter(self):
        self.serveur.shutdown()
        self.serveur.server_close()


CORRESPONDANCES = ((r'^https://data\.iana\.org(/rdap/dns\.json)$', '/iana\\1'),
                   (r'^https://rdap\.registre\.example\.test(/.*)$', '/rdap\\1'),
                   (r'^https://archive\.org(/wayback/available\?.*)$', '\\1'),
                   (r'^https://crt\.sh(/\?.*)$', '/crtsh\\1'),
                   (r'^https://recherche-entreprises\.api\.gouv\.fr(/search\?.*)$', '/entreprises\\1'),
                   (r'^https://bodacc-datadila\.opendatasoft\.com(/.*)$', '/bodacc\\1'))


class Client:
    """Client HTTP des essais (``recherches_ouvertes56121.HTTP_FACTORY`` et ``registres5688.HTTP_FACTORY``) : adresse officielle → faux serveur
    local ; le vrai transport ``common.HTTP`` fait l'appel (127.0.0.1 seulement) ; toute autre adresse fait échouer l'essai."""

    def __init__(self, faux):
        from agent.common import HTTP
        self.faux = faux
        self.http = HTTP('http://127.0.0.1:%d' % faux.port, timeout=5)
        self.adresses = []

    @property
    def last_headers(self):
        return self.http.last_headers

    def request(self, method, url, data=None, headers=None, limit=12_000_000):
        self.adresses.append(url)
        for motif, local in CORRESPONDANCES:
            if re.match(motif, url):
                return self.http.request(method, 'http://127.0.0.1:%d' % self.faux.port + re.sub(motif, local, url), data, headers, limit)
        raise AssertionError('adresse inattendue : ' + url)


def fabrique(faux):
    client = Client(faux)
    fn = lambda origine: client   # noqa: E731
    fn.client = client
    return fn


def transport_site(faux, attendu=DOMAINE):
    """Transport du site visé (``recherches_ouvertes56121.TRANSPORT_SITE``) : même contrat que ``searxng56106._transport_page`` ; la page est
    servie par le faux serveur local ; toute autre adresse fait échouer l'essai."""
    vus = []

    def transport(adresse, url, delai, limite):
        p = urlsplit(url)
        if p.scheme != 'https' or p.hostname != attendu:
            raise AssertionError('site inattendu : ' + url)
        vus.append((adresse, url))
        conn = http.client.HTTPConnection('127.0.0.1', faux.port, timeout=5)
        try:
            conn.request('GET', '/site' + (p.path or '/'), headers={'Host': p.hostname})
            rep = conn.getresponse()
            entetes = {k.lower(): v for k, v in rep.getheaders()}
            corps = rep.read(limite + 1)
            return rep.status, entetes, corps[:limite], len(corps) > limite
        finally:
            conn.close()
    transport.vus = vus
    return transport


ADRESSE_PUBLIQUE_FICTIVE = '.'.join(('100', '64', '0', '10'))   # adresse « publique » des essais (jamais jointe : le transport est local)


def resoudre(nom):
    """Résolution des essais : le domaine fictif → une adresse « publique » fictive ; ``prive.example.test`` → bouclage (refus attendu)."""
    if nom == 'prive.example.test':
        return ['127.0.0.1']
    return [ADRESSE_PUBLIQUE_FICTIVE]


FAUX_OUTIL = r'''
import json, sys
args = sys.argv[1:]
pseudo = args[0] if args else ''
print(json.dumps({
    "SocialFictif": {"url_user": "https://social.example.test/" + pseudo, "status": {"status": "Claimed"}},
    "ForumFictif": {"url_user": "https://forum.example.test/u/" + pseudo, "status": {"status": "Available"}},
    "args": {"url": "", "status": "Claimed"}
}))
'''
