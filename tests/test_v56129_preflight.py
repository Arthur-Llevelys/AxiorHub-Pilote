"""5.6.129 (lot SV) : serveur minimal — contrôle préalable (fonctions pures), rapport texte et JSON, page en lecture seule, fichiers de
déploiement (compose minimal sans Nextcloud ni OnlyOffice par défaut, exemple d'environnement sans secret).

Aucun réseau, aucun Docker, aucun script d'installation exécuté : les faits (résolution DNS, ports, mémoire, disque, Docker) sont
injectés. Les adresses d'essai sont celles réservées à la documentation (RFC 5737, RFC 3849) ; comme elles ne sont pas « publiques »
au sens d'ipaddress, ``publiques_d_essai`` les fait passer pour publiques le temps d'un essai. Noms : *.example.test seulement.
"""
import contextlib
import io
import ipaddress
import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from agent import preflight56129 as P

RACINE = Path(__file__).resolve().parents[1]
MINIMAL = RACINE / 'deploy' / 'minimal56129'
NOM = 'axiorhub.example.test'
IP_SERVEUR = '192.0.2.10'
IP_AILLEURS = '198.51.100.7'
IP6_AILLEURS = '2001:db8::7'


def _publique_essai(valeur):
    ip = P._ip(valeur)
    if ip is None:
        return False
    essais = (ipaddress.ip_network('192.0.2.0/24'), ipaddress.ip_network('198.51.100.0/24'), ipaddress.ip_network('203.0.113.0/24'),
              ipaddress.ip_network('2001:db8::/32'))
    return ip.is_global or any(ip in n for n in essais if n.version == ip.version)


def publiques_d_essai():
    return patch.object(P, 'adresse_publique', side_effect=_publique_essai)


def nom_public_d_essai():
    """Le nom d'essai *.example.test est traité comme un nom public (sinon refusé, à juste titre, pour Let's Encrypt)."""
    return patch.object(P, 'domaine_reserve', return_value=False)


def faits(**k):
    f = {'domaine': NOM, 'mode': 'caddy', 'tls': 'acme', 'options': [],
         'systeme': {'id': 'debian', 'version': '12', 'arch': 'x86_64', 'root': True},
         'docker': {'present': True, 'demon': True, 'compose': True, 'version': '27.0'},
         'dns': {'adresses': [IP_SERVEUR], 'erreur': ''}, 'adresses_serveur': ['10.0.0.5', IP_SERVEUR], 'ip_publique': '',
         'ports': {80: {'etat': 'libre', 'par': ''}, 443: {'etat': 'libre', 'par': ''}, 8626: {'etat': 'libre', 'par': ''}},
         'port_axiorhub': 8626, 'deja_installe': False, 'memoire_mo': 7900, 'swap_mo': 0, 'disque_libre_mo': 40000,
         'disque_chemin': '/var/lib/docker'}
    f.update(k)
    return f


def par_id(rapport, ident):
    return next(c for c in rapport['controles'] if c['id'] == ident)


# ------------------------------------------------------------------------------------------------------------------------ DNS
class Dns(unittest.TestCase):
    def test_dns_juste(self):
        with publiques_d_essai():
            c = P.controle_dns(NOM, {'adresses': [IP_SERVEUR]}, ['10.0.0.5', IP_SERVEUR])
        self.assertEqual(c['niveau'], 'ok')
        self.assertIn(IP_SERVEUR, c['detail'])

    def test_dns_faux_pointe_ailleurs(self):
        with publiques_d_essai():
            c = P.controle_dns(NOM, {'adresses': [IP_AILLEURS]}, ['10.0.0.5', IP_SERVEUR])
        self.assertEqual(c['niveau'], 'echec')
        self.assertIn(IP_AILLEURS, c['detail'])
        self.assertIn('enregistrement A', c['reparation'])
        self.assertIn(IP_SERVEUR, c['reparation'])          # la valeur juste à saisir est donnée

    def test_dns_absent(self):
        with publiques_d_essai():
            c = P.controle_dns(NOM, {'adresses': [], 'erreur': 'nom inconnu'}, [IP_SERVEUR])
        self.assertEqual(c['niveau'], 'echec')
        self.assertIn('pas encore déclaré', c['detail'])
        self.assertIn('registraire', c['reparation'])
        self.assertIn('relancez', c['reparation'])

    def test_dns_aaaa_en_trop(self):
        with publiques_d_essai():
            c = P.controle_dns(NOM, {'adresses': [IP_SERVEUR, IP6_AILLEURS]}, [IP_SERVEUR])
        self.assertEqual(c['niveau'], 'attention')
        self.assertIn(IP6_AILLEURS, c['reparation'])

    def test_dns_adresse_privee_refusee_pour_un_certificat_public(self):
        c = P.controle_dns(NOM, {'adresses': ['10.1.2.3']}, ['10.1.2.3'], tls='acme')
        self.assertEqual(c['niveau'], 'echec')
        self.assertIn('--tls-interne', c['reparation'])
        with nom_public_d_essai():
            self.assertEqual(P.controle_dns(NOM, {'adresses': ['10.1.2.3']}, ['10.1.2.3'], tls='interne')['niveau'], 'ok')

    def test_dns_serveur_derriere_une_box_sans_adresse_publique(self):
        with publiques_d_essai():
            c = P.controle_dns(NOM, {'adresses': [IP_SERVEUR]}, ['10.0.0.5'])
        self.assertEqual(c['niveau'], 'attention')
        self.assertIn('--ip-publique', c['reparation'])

    def test_dns_adresse_publique_donnee_par_l_installateur(self):
        with publiques_d_essai():
            r = P.evaluer(faits(adresses_serveur=['10.0.0.5'], ip_publique=IP_SERVEUR))
        self.assertEqual(par_id(r, 'dns')['niveau'], 'ok')

    def test_nom_invalide_ou_d_essai(self):
        self.assertEqual(P.controle_domaine('', 'acme')['niveau'], 'echec')
        self.assertEqual(P.controle_domaine('axiorhub example', 'acme')['niveau'], 'echec')
        self.assertEqual(P.controle_dns('axiorhub example', {'adresses': []}, [])['niveau'], 'echec')
        reserve = P.controle_domaine(NOM, 'acme')
        self.assertEqual(reserve['niveau'], 'echec')
        self.assertIn('--tls-interne', reserve['reparation'])
        self.assertEqual(P.controle_domaine(NOM, 'interne')['niveau'], 'ok')
        self.assertEqual(P.normaliser_domaine('https://AxiorHub.Example.Test/agent'), NOM)


# ---------------------------------------------------------------------------------------------------------------------- ports
class Ports(unittest.TestCase):
    def test_port_libre(self):
        self.assertEqual(P.controle_port(80, {'etat': 'libre'})['niveau'], 'ok')

    def test_port_pris_par_apache(self):
        c = P.controle_port(443, {'etat': 'pris', 'par': 'apache2'})
        self.assertEqual(c['niveau'], 'echec')
        self.assertIn('Apache', c['detail'])
        self.assertIn('--apache-existant', c['reparation'])
        self.assertIn('systemctl disable --now apache2', c['reparation'])

    def test_port_pris_par_nginx_ou_inconnu(self):
        self.assertIn('nginx', P.controle_port(80, {'etat': 'pris', 'par': 'nginx'})['detail'])
        c = P.controle_port(80, {'etat': 'pris', 'par': ''})
        self.assertEqual(c['niveau'], 'echec')
        self.assertIn("ss -ltnp", c['reparation'])

    def test_port_non_verifiable(self):
        self.assertEqual(P.controle_port(80, {'etat': 'inconnu'})['niveau'], 'attention')
        self.assertEqual(P.controle_port(80, None)['niveau'], 'attention')

    def test_installation_existante_relancee(self):
        self.assertEqual(P.controle_port(443, {'etat': 'pris', 'par': 'docker-proxy'}, deja_installe=True)['niveau'], 'ok')
        self.assertEqual(P.controle_port(443, {'etat': 'pris', 'par': 'docker-proxy'}, deja_installe=False)['niveau'], 'echec')

    def test_mode_apache_existant(self):
        self.assertEqual(P.controle_port(80, {'etat': 'pris', 'par': 'apache2'}, mode='apache')['niveau'], 'ok')
        self.assertEqual(P.controle_port(80, {'etat': 'libre'}, mode='apache')['niveau'], 'attention')
        with publiques_d_essai(), nom_public_d_essai():
            r = P.evaluer(faits(mode='apache', ports={80: {'etat': 'pris', 'par': 'apache2'}, 443: {'etat': 'pris', 'par': 'apache2'},
                                                      8626: {'etat': 'pris', 'par': 'python3'}}))
        self.assertEqual(par_id(r, 'port_8626')['niveau'], 'echec')     # le port local d'AxiorHub doit être libre
        self.assertEqual(r['resultat'], 'a_corriger')


# --------------------------------------------------------------------------------------------------- mémoire, disque, système
class Ressources(unittest.TestCase):
    def test_memoire_insuffisante(self):
        c = P.controle_memoire(1500)
        self.assertEqual(c['niveau'], 'echec')
        self.assertIn('il faut au moins', c['detail'])
        self.assertIn('swapfile', c['reparation'])                        # dépannage proposé quand il n'y a pas de fichier d'échange
        self.assertNotIn('swapfile', P.controle_memoire(1500, swap_mo=2048)['reparation'])

    def test_memoire_juste_puis_suffisante(self):
        self.assertEqual(P.controle_memoire(3000)['niveau'], 'attention')
        self.assertEqual(P.controle_memoire(8000)['niveau'], 'ok')
        self.assertEqual(P.controle_memoire(None)['niveau'], 'attention')

    def test_options_augmentent_les_besoins(self):
        self.assertEqual(P.controle_memoire(4000)['niveau'], 'ok')
        c = P.controle_memoire(4000, ('nextcloud', 'onlyoffice'))
        self.assertEqual(c['niveau'], 'echec')
        self.assertIn('Nextcloud et OnlyOffice', c['detail'])
        self.assertEqual(P.besoins(('nextcloud',))['memoire_mo'], (2900, 5800))

    def test_disque(self):
        self.assertEqual(P.controle_disque(5000)['niveau'], 'echec')
        self.assertEqual(P.controle_disque(15000)['niveau'], 'attention')
        self.assertEqual(P.controle_disque(30000, chemin='/var/lib/docker')['niveau'], 'ok')
        self.assertEqual(P.controle_disque(30000, ('nextcloud',))['niveau'], 'attention')

    def test_docker(self):
        self.assertIn('--installer-docker', P.controle_docker({'present': False})['reparation'])
        self.assertIn('systemctl enable --now docker', P.controle_docker({'present': True, 'demon': False})['reparation'])
        self.assertIn('docker-compose-plugin', P.controle_docker({'present': True, 'demon': True, 'compose': False})['reparation'])
        self.assertEqual(P.controle_docker({'present': True, 'demon': True, 'compose': True})['niveau'], 'ok')

    def test_systeme(self):
        self.assertEqual(P.controle_systeme({'id': 'debian', 'version': '12', 'arch': 'x86_64', 'root': False})['niveau'], 'echec')
        self.assertEqual(P.controle_systeme({'id': 'ubuntu', 'version': '24.04', 'arch': 'riscv64', 'root': True})['niveau'], 'echec')
        self.assertEqual(P.controle_systeme({'id': 'fedora', 'version': '41', 'arch': 'x86_64', 'root': True})['niveau'], 'attention')
        self.assertEqual(P.controle_systeme({'id': 'ubuntu', 'version': '24.04', 'arch': 'aarch64', 'root': True})['niveau'], 'ok')


# ----------------------------------------------------------------------------------------------------------------- rapport
class Rapport(unittest.TestCase):
    def evaluer(self, **k):
        with publiques_d_essai(), nom_public_d_essai():
            return P.evaluer(faits(**k), '2026-12-22T10:00:00+01:00')

    def test_serveur_pret(self):
        r = self.evaluer()
        self.assertEqual(r['resultat'], 'pret')
        self.assertEqual((r['echecs'], r['attentions']), (0, 0))
        self.assertEqual([c['id'] for c in r['controles']], ['systeme', 'docker', 'domaine', 'dns', 'port_80', 'port_443', 'memoire', 'disque'])

    def test_resultats(self):
        self.assertEqual(self.evaluer(memoire_mo=3000)['resultat'], 'pret_avec_reserves')
        r = self.evaluer(ports={80: {'etat': 'pris', 'par': 'apache2'}})      # port 443 non relevé : à surveiller
        self.assertEqual(r['resultat'], 'a_corriger')
        self.assertEqual((r['echecs'], r['attentions']), (1, 1))
        self.assertEqual(par_id(r, 'port_443')['niveau'], 'attention')

    def test_echecs_identifies(self):
        r = self.evaluer(dns={'adresses': [IP_AILLEURS]}, memoire_mo=1500, ports={80: {'etat': 'pris', 'par': 'apache2'},
                                                                                     443: {'etat': 'libre'}})
        echecs = {c['id'] for c in r['controles'] if c['niveau'] == 'echec'}
        self.assertEqual(echecs, {'dns', 'port_80', 'memoire'})
        self.assertEqual(r['echecs'], 3)
        self.assertEqual(P.ids_a_reparer(r).splitlines(), ['dns echec', 'port_80 echec', 'memoire echec'])

    def test_rapport_json(self):
        r = self.evaluer(dns={'adresses': [IP_AILLEURS]})
        texte = P.rapport_json(r)
        relu = json.loads(texte)
        self.assertEqual(relu, json.loads(json.dumps(r)))
        self.assertEqual(set(relu), {'version', 'genere_le', 'domaine', 'mode', 'tls', 'options', 'controles', 'echecs', 'attentions',
                                     'resultat', 'message'})
        for c in relu['controles']:
            self.assertEqual(set(c), {'id', 'titre', 'niveau', 'detail', 'reparation'})
            self.assertIn(c['niveau'], P.NIVEAUX)
        self.assertEqual(P.valider_rapport(relu)['controles'], relu['controles'])
        self.assertNotRegex(texte.lower(), r'password|mot de passe|secret|token')

    def test_rapport_texte_lisible(self):
        t = P.rapport_texte(self.evaluer(dns={'adresses': [IP_AILLEURS]}, memoire_mo=3000))
        self.assertIn('Contrôle préalable du serveur AxiorHub', t)
        self.assertIn('[ÉCHEC] DNS', t)
        self.assertIn('[ATTENTION] Mémoire', t)
        self.assertIn('Réparation :', t)
        self.assertIn('Installation suspendue', t)
        self.assertIn('HTTPS automatique (Caddy)', t)

    def test_analyseurs(self):
        self.assertEqual(P.analyser_meminfo('MemTotal:        3995684 kB\nSwapTotal:       2097148 kB\n'), (3902, 2047))
        self.assertEqual(P.analyser_os_release('ID=debian\nVERSION_ID="12"\n'), {'id': 'debian', 'version': '12'})
        ss = ('LISTEN 0 511 0.0.0.0:80 0.0.0.0:* users:(("apache2",pid=101,fd=4))\n'
              'LISTEN 0 4096 127.0.0.1:8080 0.0.0.0:* users:(("docker-proxy",pid=202,fd=7))\n')
        self.assertEqual(P.analyser_ss(ss, 80), 'apache2')
        self.assertIsNone(P.analyser_ss(ss, 443))
        self.assertEqual(P.analyser_ss('LISTEN 0 511 [::]:443 [::]:*\n', 443), '')
        self.assertEqual(P.analyser_adresses('10.0.0.5 127.0.0.1 fe80::1 2001:db8::5 10.0.0.5'), ['10.0.0.5', '2001:db8::5'])

    def test_releve_avec_entrees_injectees_sans_reseau(self):
        import socket
        commandes = {('ss', '-ltnpH'): 'LISTEN 0 511 0.0.0.0:80 0.0.0.0:* users:(("nginx",pid=9,fd=6))\n',
                     ('docker', '--version'): 'Docker version 27.0\n', ('docker', 'version', '--format', '{{.Server.Version}}'): '27.0\n',
                     ('docker', 'compose', 'version'): 'Docker Compose version v2\n', ('hostname', '-I'): '10.0.0.5 192.0.2.10\n'}
        fichiers = {'/etc/os-release': 'ID=ubuntu\nVERSION_ID="24.04"\n', '/proc/meminfo': 'MemTotal: 2000000 kB\nSwapTotal: 0 kB\n'}
        vus = []

        def getaddrinfo(nom, *a):
            vus.append(nom)
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, '', (IP_SERVEUR, 0))]
        with patch('socket.socket', side_effect=AssertionError('aucune socket réelle')):
            f = P.relever_faits(NOM, getaddrinfo=getaddrinfo, essai_port=lambda p: 'pris' if p == 80 else 'libre',
                                executer=lambda c: commandes.get(tuple(c)), lire=fichiers.get, libre_mo=lambda chemin: 12000,
                                machine=lambda: 'x86_64', est_root=lambda: True)
        self.assertEqual(vus, [NOM])
        self.assertEqual(f['ports'][80], {'etat': 'pris', 'par': 'nginx'})
        self.assertEqual(f['memoire_mo'], 1953)
        self.assertEqual(f['systeme'], {'id': 'ubuntu', 'version': '24.04', 'arch': 'x86_64', 'root': True})
        self.assertTrue(f['docker']['compose'])
        with publiques_d_essai(), nom_public_d_essai():
            r = P.evaluer(f)
        self.assertEqual({c['id'] for c in r['controles'] if c['niveau'] == 'echec'}, {'port_80'})
        self.assertEqual(par_id(r, 'memoire')['niveau'], 'attention')
        self.assertEqual(par_id(r, 'dns')['niveau'], 'ok')

    def test_ligne_de_commande(self):
        with tempfile.TemporaryDirectory() as tmp:
            chemin = Path(tmp) / 'axiorhub' / P.NOM_RAPPORT
            for donnees, attendu in ((faits(), 0), (faits(memoire_mo=1000), 1)):
                sortie = io.StringIO()
                with publiques_d_essai(), nom_public_d_essai(), patch.object(P, 'relever_faits', return_value=donnees), \
                        contextlib.redirect_stdout(sortie):
                    code = P.main(['--domaine', NOM, '--ecrire', str(chemin)])
                self.assertEqual(code, attendu)
                self.assertIn('Résultat :', sortie.getvalue())
                self.assertEqual(json.loads(chemin.read_text(encoding='utf-8'))['echecs'], attendu)
            sortie = io.StringIO()
            with patch.object(P, 'relever_faits', return_value=faits(memoire_mo=1000)), contextlib.redirect_stdout(sortie), \
                    publiques_d_essai(), nom_public_d_essai():
                P.main(['--domaine', NOM, '--format', 'ids'])
            self.assertEqual(sortie.getvalue().split(), ['memoire', 'echec'])


# ------------------------------------------------------------------------------------------------------- page (lecture seule)
class Page(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        etat = Path(self.tmp.name) / 'state'
        etat.mkdir()
        self.desk = SimpleNamespace(c={'state_dir': str(etat)})
        self.chemin = Path(self.tmp.name) / P.NOM_RAPPORT
        self.env = patch.dict('os.environ', {}, clear=False)
        self.env.start()
        self.addCleanup(self.env.stop)
        import os
        os.environ.pop('AXIORHUB_PREFLIGHT_REPORT', None)
        # le web ne lance JAMAIS de commande système
        for cible in ('subprocess.run', 'subprocess.Popen', 'os.system'):
            p = patch(cible, side_effect=AssertionError('commande système depuis le web'))
            p.start()
            self.addCleanup(p.stop)

    def ecrire(self, **k):
        with publiques_d_essai(), nom_public_d_essai():
            r = P.evaluer(faits(**k), '2026-12-22T10:00:00+01:00')
        self.chemin.write_text(P.rapport_json(r), encoding='utf-8')
        return r

    def test_chemin_du_rapport(self):
        self.assertEqual(P.chemin_rapport(self.desk.c, {}), self.chemin)
        self.assertEqual(P.chemin_rapport(self.desk.c, {'AXIORHUB_PREFLIGHT_REPORT': '/srv/r.json'}), Path('/srv/r.json'))
        self.assertIsNone(P.chemin_rapport({}, {}))

    def test_reserve_a_l_administrateur(self):
        self.ecrire()
        for role in ('avocat', 'collaborateur', 'assistant', ''):
            self.assertEqual(P.section_html(self.desk, '', role), '')
        self.assertIn('Serveur : contrôle préalable', P.section_html(self.desk, '', 'administrateur'))

    def test_sans_rapport_montre_la_commande(self):
        h = P.section_html(self.desk, '', 'administrateur')
        self.assertIn('Aucun rapport', h)
        self.assertIn('installer.sh --controle-seul', h)
        self.assertIn('pas un prérequis', h)

    def test_rapport_affiche_et_echappe(self):
        self.ecrire(dns={'adresses': [IP_AILLEURS]})
        brut = json.loads(self.chemin.read_text(encoding='utf-8'))
        brut['controles'][0]['detail'] = '<script>alert(1)</script>'
        self.chemin.write_text(json.dumps(brut), encoding='utf-8')
        h = P.section_html(self.desk, '/agent', 'administrateur')
        self.assertNotIn('<script>', h)
        self.assertIn('&lt;script&gt;', h)
        self.assertIn('Réparation :', h)
        self.assertIn('/agent/api440/m56129/preflight/rapport', h)
        self.assertIn('Installation suspendue', h)

    def test_rapport_illisible(self):
        self.chemin.write_text('{pas du json', encoding='utf-8')
        self.assertIn('illisible', P.section_html(self.desk, '', 'administrateur'))
        self.chemin.write_text(json.dumps({'version': 1, 'controles': [{'niveau': 'inconnu'}]}), encoding='utf-8')
        self.assertEqual(P.lire_rapport(self.chemin), {'erreur': 'rapport_illisible'})
        self.chemin.write_text(' ' * (P.TAILLE_MAX_RAPPORT + 1), encoding='utf-8')
        self.assertEqual(P.lire_rapport(self.chemin), {'erreur': 'rapport_illisible'})

    def test_droits(self):
        self.assertTrue(P.allowed('administrateur', 'GET', 'm56129/preflight/rapport'))
        self.assertTrue(P.allowed('administrateur', 'GET', 'm56129/preflight/rapport.txt?x=1'))
        self.assertFalse(P.allowed('avocat', 'GET', 'm56129/preflight/rapport'))
        for methode in ('POST', 'PUT', 'DELETE'):           # aucun geste : le contrôle ne se relance pas depuis le web
            self.assertFalse(P.allowed('administrateur', methode, 'm56129/preflight/rapport'))
        self.assertFalse(P.allowed('administrateur', 'GET', 'm56129/preflight/relancer'))
        self.assertFalse(P.allowed('administrateur', 'GET', 'm56129/comptes/liste'))

    def test_api(self):
        with patch('agent.web567.actor', return_value=('admin', 'administrateur')):
            self.assertEqual(P.api({}, self.desk, None, '', 'm56129/preflight/rapport', {}, 'GET')['status'], '404 Not Found')
            self.ecrire(memoire_mo=1500)
            out = P.api({}, self.desk, None, '', 'm56129/preflight/rapport', {}, 'GET')
            self.assertEqual(out['status'], '200 OK')
            self.assertEqual(json.loads(out['body'])['resultat'], 'a_corriger')
            txt = P.api({}, self.desk, None, '', 'm56129/preflight/rapport.txt', {}, 'GET')
            self.assertIn('[ÉCHEC] Mémoire', txt['body'].decode('utf-8'))
            self.assertEqual(P.api({}, self.desk, None, '', 'm56129/preflight/rapport', {}, 'POST')['status'], '403 Forbidden')
        with patch('agent.web567.actor', return_value=('a', 'avocat')):
            self.assertEqual(P.api({}, self.desk, None, '', 'm56129/preflight/rapport', {}, 'GET')['status'], '403 Forbidden')


# ------------------------------------------------------------------------------------------------- fichiers de déploiement
def services_compose(texte):
    """Services du compose et leurs profils (lecture simple de NOTRE fichier : deux espaces par niveau)."""
    services, courant, dans = {}, None, False
    for ligne in texte.splitlines():
        if not ligne.strip() or ligne.lstrip().startswith('#'):
            continue
        if not ligne.startswith(' '):
            dans = ligne.startswith('services:')
            courant = None
            continue
        if not dans:
            continue
        m = re.match(r'^  ([A-Za-z0-9_-]+):\s*$', ligne)
        if m:
            courant = m.group(1)
            services[courant] = []
            continue
        m = re.match(r'^    profiles:\s*\[(.*)\]\s*$', ligne)
        if m and courant:
            services[courant] = [x.strip().strip('"\'') for x in m.group(1).split(',') if x.strip()]
    return services


def env_exemple():
    out = {}
    for ligne in (MINIMAL / 'env.example').read_text(encoding='utf-8').splitlines():
        if ligne.strip() and not ligne.lstrip().startswith('#'):
            cle, _, valeur = ligne.partition('=')
            out[cle.strip()] = valeur.strip()
    return out


class Deploiement(unittest.TestCase):
    def test_compose_minimal_sans_nextcloud_ni_onlyoffice_par_defaut(self):
        texte = (MINIMAL / 'compose.yml').read_text(encoding='utf-8')
        services = services_compose(texte)
        defaut = {s for s, profils in services.items() if not profils}
        self.assertEqual(defaut, {'axiorhub', 'axiorhub-travaux', 'axiorhub-veille'})
        self.assertEqual(services['caddy'], ['https'])
        for s in ('nextcloud', 'nextcloud-db', 'nextcloud-redis', 'nextcloud-cron'):
            self.assertEqual(services[s], ['nextcloud'])
        self.assertEqual(services['onlyoffice'], ['onlyoffice'])
        actifs = set(env_exemple()['COMPOSE_PROFILES'].split(','))
        self.assertEqual(actifs, {'https'})
        demarres = {s for s, profils in services.items() if not profils or set(profils) & actifs}
        self.assertEqual(demarres, {'axiorhub', 'axiorhub-travaux', 'axiorhub-veille', 'caddy'})
        self.assertNotIn(':?', texte)                 # aucune variable obligatoire : le démarrage par défaut ne dépend d'aucun secret
        self.assertNotIn('env_file', texte)           # les secrets des options ne sont pas transmis à AxiorHub
        self.assertNotIn('apache', ' '.join(services))
        try:
            import yaml
        except ImportError:
            yaml = None
        if yaml is not None:
            d = yaml.safe_load(texte)
            self.assertEqual({s: v.get('profiles', []) for s, v in d['services'].items()}, services)
            self.assertEqual(d['services']['axiorhub']['ports'], ['127.0.0.1:${AXIORHUB_PORT:-8626}:8626'])

    def test_exemple_d_environnement_sans_secret(self):
        env = env_exemple()
        for cle, valeur in env.items():
            if re.search(r'PASSWORD|SECRET|TOKEN|_KEY\b', cle):
                self.assertEqual(valeur, '', cle)
            if not valeur.startswith('/'):                                  # un chemin n'est pas une clé
                self.assertNotRegex(valeur, r'[A-Za-z0-9+/=_-]{24,}', cle)  # rien qui ressemble à une clé
            for ip in re.findall(r'\b\d{1,3}(?:\.\d{1,3}){3}\b', valeur):
                self.assertTrue(ipaddress.ip_address(ip).is_private, cle)
            for hote in re.findall(r'(?:https?://)?([a-z0-9-]+(?:\.[a-z0-9-]+)+)', valeur.lower()):
                if not re.fullmatch(r'[\d.]+(/\d+)?', hote) and hote not in ('host.docker.internal',):
                    self.assertTrue(hote.endswith('.test'), '%s=%s' % (cle, valeur))
        self.assertEqual(env['AXH_MODE'], 'caddy')
        self.assertEqual(env['AXH_SAUVEGARDE_GARDER'], '0')     # aucune suppression automatique par défaut
        self.assertEqual(env['AXH_PROXY_DE_CONFIANCE'], env['AXH_CADDY_IP'])
        self.assertIn(ipaddress.ip_address(env['AXH_CADDY_IP']), ipaddress.ip_network(env['AXH_SOUS_RESEAU']))

    def test_aucun_nom_ni_adresse_reels(self):
        services = ('letsencrypt.org', 'download.docker.com', 'docs.docker.com', 'api.ipify.org')
        fichiers = [p for p in MINIMAL.rglob('*') if p.is_file()] + [RACINE / 'docs' / 'SERVEUR-MINIMAL.md',
                                                                       RACINE / 'agent' / 'preflight56129.py']
        for p in fichiers:
            texte = p.read_text(encoding='utf-8')
            self.assertNotIn('rai' + 'nio', texte.lower(), p.name)
            for hote in re.findall(r'https?://([^/\s"\'<>`)|}]+)', texte):
                hote = hote.split(':')[0]
                if any(c in hote for c in '$<{%'):
                    continue
                self.assertTrue(hote.endswith('.test') or hote in services or hote in ('127.0.0.1', 'host.docker.internal'),
                                '%s : %s' % (p.name, hote))
            for ip in re.findall(r'(?<![\d.])\d{1,3}(?:\.\d{1,3}){3}(?![\d.])', texte):
                a = ipaddress.ip_address(ip)
                self.assertFalse(a.is_global, '%s : %s' % (p.name, ip))

    def test_caddy_et_options(self):
        c = (MINIMAL / 'Caddyfile').read_text(encoding='utf-8')
        self.assertIn('{$AXH_DOMAINE}', c)
        self.assertIn('reverse_proxy axiorhub:8626', c)
        self.assertIn('flush_interval -1', c)
        self.assertIn('import /etc/caddy/options/*.caddy', c)
        self.assertIn('tls internal', c)
        self.assertIn('{$AXH_DOMAINE_CLOUD}', (MINIMAL / 'modeles-caddy' / 'nextcloud.caddy').read_text(encoding='utf-8'))
        self.assertIn('{$AXH_DOMAINE_OFFICE}', (MINIMAL / 'modeles-caddy' / 'onlyoffice.caddy').read_text(encoding='utf-8'))
        apache = (MINIMAL / 'apache-existant.example.conf').read_text(encoding='utf-8')
        self.assertIn('ProxyPass / http://127.0.0.1:8626/', apache)
        self.assertIn('EXEMPLE', apache)

    def test_installateur(self):
        s = (MINIMAL / 'installer.sh').read_text(encoding='utf-8')
        self.assertIn('set -euo pipefail', s)
        self.assertIn('python3 -m agent.preflight56129', s)
        self.assertIn('--controle-seul', s)
        self.assertIn('letsencrypt.org/repository', s)
        self.assertNotIn('--agree-tos', s)                                # jamais d'acceptation des conditions à la place du cabinet
        self.assertNotRegex(s, r'curl[^\n|]*\|\s*(sudo\s+)?(ba)?sh')       # aucun script téléchargé puis exécuté
        self.assertIn('axiorhub-minimal-sauvegarde.timer', s)
        self.assertIn('ajouter-option.sh', s)
        self.assertIn('Persistent=true', (MINIMAL / 'axiorhub-minimal-sauvegarde.timer').read_text(encoding='utf-8'))
        self.assertIn('__ICI__/sauvegarde.sh', (MINIMAL / 'axiorhub-minimal-sauvegarde.service').read_text(encoding='utf-8'))
        sv = (MINIMAL / 'sauvegarde.sh').read_text(encoding='utf-8')
        self.assertIn('verify-backup.py', sv)
        self.assertIn('trap remettre EXIT', sv)                         # services redémarrés même en cas d'erreur
        ajout = (MINIMAL / 'ajouter-option.sh').read_text(encoding='utf-8')
        self.assertIn('secrets.token_urlsafe', ajout)
        self.assertIn('COMPOSE_PROFILES', ajout)

    def test_syntaxe_des_scripts(self):
        try:
            essai = subprocess.run(['bash', '-c', 'exit 0'], capture_output=True, timeout=30)
        except (OSError, subprocess.SubprocessError):
            essai = None
        if shutil.which('bash') is None or essai is None or essai.returncode != 0:
            self.skipTest('bash indisponible sur ce poste')
        for nom in ('installer.sh', 'ajouter-option.sh', 'sauvegarde.sh'):   # « bash -n » : lecture seule, rien n'est exécuté
            r = subprocess.run(['bash', '-n', str(MINIMAL / nom)], capture_output=True, text=True, timeout=30)
            self.assertEqual(r.returncode, 0, '%s : %s' % (nom, r.stderr))

    def test_documentation(self):
        d = (RACINE / 'docs' / 'SERVEUR-MINIMAL.md').read_text(encoding='utf-8')
        self.assertIn('sudo bash deploy/minimal56129/installer.sh', d)
        self.assertIn('ajouter-option.sh nextcloud', d)
        self.assertIn('ajouter-option.sh onlyoffice', d)
        self.assertIn('recommandation de\nprudence', d)
        self.assertIn('pas un prérequis', d)


if __name__ == '__main__':
    unittest.main()
