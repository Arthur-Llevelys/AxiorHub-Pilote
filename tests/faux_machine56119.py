"""5.6.119 (lot F) : machine simulée pour les essais d'Unsloth Studio sur le serveur (tests ``test_v56119_unsloth_serveur``,
``test_v56119_entrainement`` et parcours P119o, P119p, P119q). Le lanceur root ``configure-moteur-serveur.py`` n'est JAMAIS exécuté en root
ni contre le vrai système : on lui donne un ``Systeme`` dont

- la racine des fichiers est un dossier temporaire (``/sys/class/drm/card*/device`` fictif, ``/proc/meminfo``, ``/opt/unsloth``…) ;
- les commandes sont simulées ici (faux ``vulkaninfo``, ``rocminfo``, ``nvidia-smi``, ``ss``, ``bwrap``, ``useradd``, ``systemctl``,
  ``journalctl``, script officiel) et notées dans ``commandes`` ;
- le HTTP de bouclage va vers un FAUX Unsloth et un FAUX Ollama, vrais serveurs sur 127.0.0.1 à un port libre (le port 8890 choisi par le
  lanceur et le port 11434 d'Ollama sont traduits vers eux) ;
- les téléchargements écrivent de petits fichiers fictifs (aucun réseau).

Cas réel reproduit (fictif) : deux Radeon RX 7600 XT de 16 Go (gfx1102, sans ROCm complet, Vulkan qui marche), Ollama sur 11434 avec un
gros modèle chargé, port 8888 déjà pris, AppArmor qui bloque bubblewrap, mot de passe initial dans ``auth/.bootstrap_password``, commande
hors PATH, journal du moteur avec des lignes ``load_tensors``.
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import http.client
import json
from pathlib import Path
import secrets
import threading

import faux_moteur56118 as FM

GIO = 1024 ** 3
MIO = 1024 ** 2
SCRIPT_FICTIF = b'#!/bin/sh\n# script d\'installation fictif (essai, aucun effet)\necho installation fictive\n'
VULKANINFO = 'GPU0:\n\tdeviceName = AMD Radeon RX 7600 XT (RADV GFX1102)\nGPU1:\n\tdeviceName = AMD Radeon RX 7600 XT (RADV GFX1102)\n'
ROCMINFO_GFX1102 = 'Agent 2\n  Name:                    gfx1102\n  Marketing Name:          AMD Radeon RX 7600 XT\n'


class FauxUnsloth(FM.FauxMoteur):
    """Unsloth Studio fictif : API compatible OpenAI (``FauxMoteur``, saveur Unsloth) et API d'administration supposée (``API_UNSLOTH`` du
    lanceur, à vérifier sur une vraie installation) : connexion, changement de mot de passe, création de clé, chargement d'un modèle (qui
    écrit des lignes ``load_tensors`` dans le journal fictif), entraînement (F6)."""

    def __init__(self, mot_de_passe, api_cle=True, api_mot_de_passe=True, api_charger=True, **kw):
        self.mot_de_passe, self.api_cle, self.api_mot_de_passe, self.api_charger = mot_de_passe, api_cle, api_mot_de_passe, api_charger
        self.cles, self.jetons, self.journal_moteur, self.charges = [], set(), [], []
        self.placement = None        # fonction (reglages) → lignes de journal du chargement
        self.entrainement, self.pas = {}, 5
        super().__init__(famille='unsloth', modeles=('Qwen4-35B-A3B-UD-Q4_K_M',), vision=False, **kw)

    def _autorise(self, h):
        auth = h.headers.get('Authorization') or ''
        return auth[7:] in self.cles if auth.startswith('Bearer ') else False

    def get(self, h):
        if h.path.startswith('/api/train/status'):
            if not self._autorise(h):
                return h._json({'error': 'non autorisé'}, 401)
            e = self.entrainement
            if e.get('etat') == 'en_cours':           # faux entraînement de quelques lectures : une étape par lecture
                e['etape'] = min(e['etapes'], e['etape'] + self.pas)
                e['perte'] = round(2.4 - 0.15 * e['etape'], 2)
                e['reste_s'] = (e['etapes'] - e['etape']) * 3
                if e['etape'] >= e['etapes']:
                    e['etat'] = 'termine'
            return h._json({k: v for k, v in (e or {'etat': 'aucun'}).items() if k != 'reglages'})
        if h.path == '/' or h.path.startswith('/login'):
            brut = b'<!doctype html><html><body><a href="/settings">Settings</a><script src="/assets/app.js"></script></body></html>'
            h.send_response(200)
            h.send_header('Content-Type', 'text/html; charset=utf-8')
            h.send_header('Content-Length', str(len(brut)))
            h.end_headers()
            h.wfile.write(brut)
            return None
        return super().get(h)

    def post(self, h, corps):
        if h.path == '/api/auth/login':
            if corps.get('password') != self.mot_de_passe:
                return h._json({'error': 'mot de passe'}, 401)
            jeton = secrets.token_hex(8)
            self.jetons.add(jeton)
            return h._json({'access_token': jeton})
        jeton = (h.headers.get('Authorization') or '')[7:]
        if h.path == '/api/auth/change-password':
            if not self.api_mot_de_passe or jeton not in self.jetons or corps.get('current_password') != self.mot_de_passe:
                return h._json({'error': 'non pris en charge'}, 404 if not self.api_mot_de_passe else 401)
            self.mot_de_passe = corps.get('new_password')
            return h._json({'ok': True})
        if h.path == '/api/auth/api-keys':
            if not self.api_cle or jeton not in self.jetons:
                return h._json({'error': 'non pris en charge'}, 404 if not self.api_cle else 401)
            cle = 'sk' + '-unsloth-' + secrets.token_hex(16)
            self.cles.append(cle)
            return h._json({'key': cle})
        if h.path in ('/api/inference/load', '/api/inference/unload'):
            if not self._autorise(h):
                return h._json({'error': 'non autorisé'}, 401)
            if not self.api_charger:
                return h._json({'error': 'non pris en charge'}, 404)
            if h.path.endswith('/load'):
                self.charges.append(corps)
                if self.placement:
                    self.journal_moteur.extend(self.placement(corps))
            return h._json({'ok': True})
        if h.path.startswith('/api/train/') or h.path.startswith('/api/export/'):
            if not self._autorise(h):
                return h._json({'error': 'non autorisé'}, 401)
            return h._json(self.entrainer(h.path, corps))
        return super().post(h, corps)

    def entrainer(self, chemin, corps):
        if chemin == '/api/train/start':
            self.entrainement = {'etat': 'en_cours', 'etape': 0, 'etapes': 10, 'perte': 2.4, 'reglages': corps}
            return {'ok': True, 'id': 'entrainement-fictif'}
        if chemin in ('/api/train/pause', '/api/train/resume', '/api/train/stop') and self.entrainement:
            self.entrainement['etat'] = {'/api/train/pause': 'pause', '/api/train/resume': 'en_cours', '/api/train/stop': 'annule'}[chemin]
            return {'ok': True}
        if chemin == '/api/export/gguf':
            return {'ok': True, 'fichier': 'cabinet-fictif.gguf'}
        return {'ok': True}


class FauxOllamaPs:
    """Ollama fictif (``/api/ps``, ``/api/tags``, ``/api/generate`` avec ``keep_alive: 0``) qui libère la mémoire des cartes simulées."""

    def __init__(self, machine, charges, installes):
        self.machine, self.charges, self.installes = machine, list(charges), list(installes)
        self.dechargements, self.verrou = [], threading.Lock()
        faux = self

        class Gestion(BaseHTTPRequestHandler):
            def log_message(self, *_a):
                pass

            def _json(self, valeur, code=200):
                brut = json.dumps(valeur).encode()
                self.send_response(code)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(brut)))
                self.end_headers()
                self.wfile.write(brut)

            def do_GET(self):
                if self.path == '/api/ps':
                    return self._json({'models': [{'name': n, 'size': t, 'size_vram': v} for n, t, v in faux.charges]})
                if self.path == '/api/tags':
                    return self._json({'models': [{'name': n, 'size': t} for n, t in faux.installes]})
                return self._json({'error': 'introuvable'}, 404)

            def do_POST(self):
                corps = json.loads(self.rfile.read(int(self.headers.get('Content-Length') or 0)) or b'{}')
                if self.path == '/api/generate' and corps.get('keep_alive') == 0:
                    with faux.verrou:
                        faux.dechargements.append(corps.get('model'))
                        for n, t, v in list(faux.charges):
                            if n == corps.get('model'):
                                faux.charges.remove((n, t, v))
                                faux.machine.liberer_vram(v)
                    return self._json({'done': True})
                return self._json({'error': 'introuvable'}, 404)
        self.serveur = ThreadingHTTPServer(('127.0.0.1', 0), Gestion)
        self.serveur.daemon_threads = True
        self.port = self.serveur.server_address[1]
        threading.Thread(target=self.serveur.serve_forever, daemon=True).start()

    def arreter(self):
        self.serveur.shutdown()
        self.serveur.server_close()


def lignes_chargement(cartes_mio, cpu_mio, couches):
    """Lignes fictives du journal de llama.cpp pour un chargement (``load_tensors``)."""
    out = ['llama_model_load: chargement fictif du modèle']
    for n, mio in enumerate(cartes_mio):
        out.append('load_tensors:      Vulkan%d model buffer size = %.2f MiB' % (n, mio))
    out.append('load_tensors:  Vulkan_Host model buffer size = 0.00 MiB')
    out.append('load_tensors:          CPU model buffer size = %.2f MiB' % cpu_mio)
    out.append('load_tensors: offloaded %d/%d layers to GPU' % couches)
    return out


class FausseMachine:
    """Serveur simulé (deux RX 7600 XT de 16 Go par défaut). ``systeme(R)`` rend le ``Systeme`` du lanceur branché sur cette machine."""

    def __init__(self, base, cartes=(('0x1002', '0x7480', 16 * GIO, 512 * MIO), ('0x1002', '0x7480', 16 * GIO, 512 * MIO)), rocminfo='',
                 rocm_complet=False, vulkan=True, nvidia=None, ports=(22, 80, 443, 8888, 11434), bwrap=False, ram=94 * 10 ** 9,
                 reset_cli=False, api_cle=True, api_mot_de_passe=True, api_charger=True, ollama_charges=(), ollama_installes=(),
                 installation_ok=True, torch=(True, 2), installation_torch_ok=True):
        self.base = Path(base)
        self.rocminfo, self.vulkan_ok, self.nvidia, self.ports, self.bwrap = rocminfo, vulkan, nvidia, set(ports), bwrap
        self.reset_cli, self.installation_ok = reset_cli, installation_ok
        self.torch, self.installation_torch_ok = torch, installation_torch_ok
        self.commandes, self.envs, self.entrees = [], [], []
        self.comptes, self.service_actif = set(), False
        self.mot_de_passe_initial = 'initial-' + secrets.token_hex(6)
        self.cartes = []
        for n, (vendeur, device, total, utilisee) in enumerate(cartes):
            d = self.base / 'sys' / 'class' / 'drm' / ('card%d' % n) / 'device'
            d.mkdir(parents=True, exist_ok=True)
            (d / 'vendor').write_text(vendeur + '\n', encoding='utf-8')
            (d / 'device').write_text(device + '\n', encoding='utf-8')
            if vendeur == '0x1002':
                (d / 'mem_info_vram_total').write_text('%d\n' % total, encoding='utf-8')
                (d / 'mem_info_vram_used').write_text('%d\n' % utilisee, encoding='utf-8')
            self.cartes.append(d)
        (self.base / 'sys' / 'class' / 'drm' / 'renderD128').mkdir(parents=True, exist_ok=True)
        (self.base / 'proc').mkdir(parents=True, exist_ok=True)
        (self.base / 'proc' / 'meminfo').write_text('MemTotal:       %d kB\nMemAvailable:   %d kB\n' % (ram // 1024, ram * 8 // 10 // 1024), encoding='utf-8')
        if rocm_complet:
            (self.base / 'opt' / 'rocm' / 'llvm' / 'bin').mkdir(parents=True, exist_ok=True)
            (self.base / 'opt' / 'rocm' / 'llvm' / 'bin' / 'clang').write_text('', encoding='utf-8')
        self.unsloth = FauxUnsloth(self.mot_de_passe_initial, api_cle=api_cle, api_mot_de_passe=api_mot_de_passe, api_charger=api_charger)
        self.ollama = FauxOllamaPs(self, ollama_charges, ollama_installes)
        for _n, _t, v in ollama_charges:
            self.occuper_vram(v)
        self.port_unsloth = None

    # ------------------------------------------------------------------------------------------ mémoire des cartes simulée
    def _vram(self):
        out = []
        for d in self.cartes:
            p = d / 'mem_info_vram_used'
            if p.is_file():
                out.append((p, int(p.read_text(encoding='utf-8'))))
        return out

    def occuper_vram(self, octets):
        cartes = self._vram()
        for p, u in cartes:
            p.write_text('%d\n' % (u + octets // max(1, len(cartes))), encoding='utf-8')

    def liberer_vram(self, octets):
        cartes = self._vram()
        for p, u in cartes:
            p.write_text('%d\n' % max(0, u - octets // max(1, len(cartes))), encoding='utf-8')

    def arreter(self):
        self.unsloth.arreter()
        self.ollama.arreter()

    # ------------------------------------------------------------------------------------------ commandes simulées
    def executer(self, args, entree=None, env=None):
        self.commandes.append(list(args))
        if env:
            self.envs.append(dict(env))
        a = list(args)
        if a[:2] == ['getent', 'passwd']:
            return (0, '%s:x:990:990::/opt/unsloth:/usr/sbin/nologin\n' % a[2]) if a[2] in self.comptes else (2, '')
        if a[0] == 'useradd':
            self.comptes.add(a[-1])
            return 0, ''
        if a[0] in ('usermod', 'chown'):
            return 0, ''
        if a[0] == 'apt-get':
            self.vulkan_ok = True
            return 0, ''
        if a[0] == 'rocminfo':
            return (0, self.rocminfo) if self.rocminfo else (127, '')
        if a[0] == 'vulkaninfo':
            return (0, VULKANINFO) if self.vulkan_ok else (127, '')
        if a[0] == 'nvidia-smi':
            if not self.nvidia:
                return 127, ''
            if '-L' in a:
                return 0, 'GPU 0: NVIDIA GeForce RTX 4090 (fictive)\n'
            return 0, '%s, %d, %d\n' % self.nvidia
        if a[:2] == ['ss', '-ltnH']:
            return 0, ''.join('LISTEN 0 4096 127.0.0.1:%d 0.0.0.0:*\n' % p for p in sorted(self.ports))
        if 'bwrap' in a:
            return (0, '') if self.bwrap else (1, 'bwrap: setting up uid map: Permission denied\n')
        if a[:5] == ['runuser', '-u', 'unsloth', '--', 'env'] and a[-2:] == ['sh', '-s']:
            self.entrees.append(entree)
            env_script = {x.split('=', 1)[0]: x.split('=', 1)[1] for x in a[5:-2]}
            self.envs.append(env_script)
            if not self.installation_ok or ('UNSLOTH_NO_TORCH' not in env_script and not self.installation_torch_ok):
                return 1, 'échec fictif'
            studio = self.base / 'opt' / 'unsloth' / 'studio'
            (studio / 'bin').mkdir(parents=True, exist_ok=True)
            (studio / 'bin' / 'unsloth').write_text('#!/bin/sh\n', encoding='utf-8')
            (studio / 'auth').mkdir(parents=True, exist_ok=True)
            (studio / 'auth' / '.bootstrap_password').write_text(self.mot_de_passe_initial + '\n', encoding='utf-8')
            return 0, 'installation fictive terminée'
        if '-c' in a and any('import torch' in x for x in a):
            return 0, '%s %d' % self.torch + chr(10)
        if 'unsloth_cli.export' in a or 'unsloth_cli.train' in a:
            return 0, ''
        if 'reset-password' in a:
            if self.reset_cli:
                self.unsloth.mot_de_passe = (entree or '').strip()
                return 0, ''
            return 2, 'commande inconnue'
        if a[0] == 'systemctl':
            if a[1] in ('start', 'restart', 'enable') and (a[1] != 'enable' or '--now' in a):
                self.service_actif = True
                if a[1] == 'restart' and self.unsloth.charges and self.unsloth.placement:
                    self.unsloth.journal_moteur.extend(self.unsloth.placement(self.unsloth.charges[-1]))
            if a[1] == 'stop' or (a[1] == 'disable' and '--now' in a):
                self.service_actif = False
            if a[1] == 'is-active':
                return (0, 'active\n') if self.service_actif else (3, 'inactive\n')
            return 0, ''
        if a[0] == 'journalctl':
            return 0, '\n'.join(self.unsloth.journal_moteur) + '\n'
        if a[0] == 'systemd-run':
            return 0, ''
        return 127, ''

    # ------------------------------------------------------------------------------------------ HTTP de bouclage
    def http(self, methode, port, chemin, corps, entetes):
        if port == 11434:
            cible = self.ollama.port
        elif self.port_unsloth is not None and port == self.port_unsloth:
            if not self.service_actif:
                return 0, None
            cible = int(self.unsloth.url.rsplit(':', 1)[1])
        else:
            return 0, None
        conn = http.client.HTTPConnection('127.0.0.1', cible, timeout=10)
        try:
            brut = json.dumps(corps).encode() if corps is not None else None
            h = dict(entetes or {})
            if brut is not None:
                h['Content-Type'] = 'application/json'
            conn.request(methode, chemin, body=brut, headers=h)
            r = conn.getresponse()
            data = r.read()
            try:
                return r.status, (json.loads(data.decode('utf-8')) if data else None)
            except ValueError:
                return r.status, None
        finally:
            conn.close()

    def telecharger(self, url, cible, hotes, taille, sha256):
        cible.parent.mkdir(parents=True, exist_ok=True)
        if url.endswith('install.sh'):
            cible.write_bytes(SCRIPT_FICTIF)
        else:
            cible.write_bytes(b'GGUF fictif ' + url.rsplit('/', 1)[-1].encode())
        import hashlib
        return hashlib.sha256(cible.read_bytes()).hexdigest()

    def systeme(self, R, port_unsloth=None):
        self.port_unsloth = port_unsloth or R.PORT_DEBUT
        return R.Systeme(racine=str(self.base), executer=self.executer, http=self.http, telecharger=self.telecharger,
                         attendre=lambda s: None)
