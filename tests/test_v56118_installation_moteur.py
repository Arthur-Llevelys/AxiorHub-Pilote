"""5.6.118 (lot E, point E2, volet 2) : installation et pilotage du moteur local (llama-server et modèle GGUF) sur le poste.

Récapitulatif (taille, espace disque, durée), espace insuffisant, empreinte fausse, coupure puis reprise (``Range``), annulation, extraction
sûre (chemins sortants, liens, fichiers spéciaux), clé jamais en clair, processus démarré, arrêté, redémarré avec un FAUX binaire
(``faux_llama_server56118.py``), un seul processus, port occupé, superviseur du poste (démarrage avec AxiorHub, arrêt à la fermeture,
relances bornées), mode local strict sans prestataires admis, serveur Ubuntu (rien installé), désinstallation sur clic seulement.

Aucun téléchargement réel (``urlopen`` remplacé par un faux serveur de fichiers), aucun vrai binaire ; port de bouclage 8795 (jamais 8888).
Données fictives (DOS-001, example.test).
"""
import hashlib
import io
import json
import re
import os
from pathlib import Path
import socket
import sys
import tarfile
import time
import unittest
from unittest.mock import patch
import zipfile

import test_agent as fixtures
from agent import installation_moteur56118 as I
from agent import moteur56118 as M
from agent import pilote_moteur56118 as P
from agent.common import Stop, load_config, private_json
from agent.desk import Desk

ROOT = Path(__file__).resolve().parents[1]
FAUX = ROOT / 'tests' / 'faux_llama_server56118.py'
PORT_ESSAI = 8795
ADMIN = ('admin@example.test', 'administrateur')
AVOCAT = ('martin@example.test', 'avocat')
ORIGINE = 'https://cabinet.example.test'
GGUF_FICTIF = b'GGUF' + b'modele-fictif-DOS-001' * 5000
VISION_FICTIVE = b'GGUF' + b'projecteur-fictif' * 300


def sha(b):
    return hashlib.sha256(b).hexdigest()


def tar_gz(membres):
    """membres : [(nom, octets | ('lien', cible) | ('lien_dur', cible) | ('fifo',), mode)]"""
    tampon = io.BytesIO()
    with tarfile.open(fileobj=tampon, mode='w:gz') as t:
        for nom, contenu, mode in membres:
            ti = tarfile.TarInfo(nom)
            ti.mode = mode
            if isinstance(contenu, tuple):
                ti.type = {'lien': tarfile.SYMTYPE, 'lien_dur': tarfile.LNKTYPE, 'fifo': tarfile.FIFOTYPE, 'dossier': tarfile.DIRTYPE}[contenu[0]]
                if contenu[0] in ('lien', 'lien_dur'):
                    ti.linkname = contenu[1]
                t.addfile(ti)
            else:
                ti.size = len(contenu)
                t.addfile(ti, io.BytesIO(contenu))
    return tampon.getvalue()


ARCHIVE_LINUX = tar_gz([('llama-b13023', ('dossier',), 0o755), ('llama-b13023/llama-server', b'\x7fELF faux binaire', 0o755),
                        ('llama-b13023/libllama.so.0.0.13023', b'\x7fELF fausse bibliotheque', 0o644),
                        ('llama-b13023/libllama.so.0', ('lien', 'libllama.so.0.0.13023'), 0o777),
                        ('llama-b13023/libllama.so', ('lien', 'libllama.so.0'), 0o777),
                        ('llama-b13023/LICENSE', b'MIT License (texte fictif pour l essai)', 0o644)])


def zip_octets(membres):
    tampon = io.BytesIO()
    with zipfile.ZipFile(tampon, 'w') as z:
        for nom, contenu, lien in membres:
            zi = zipfile.ZipInfo(nom)
            if lien:
                zi.external_attr = (0o120777 << 16)
            z.writestr(zi, contenu)
    return tampon.getvalue()


ARCHIVE_WINDOWS = zip_octets([('llama-server.exe', b'MZ faux binaire', False), ('ggml-base.dll', b'MZ fausse dll', False), ('LICENSE', b'MIT', False)])


class FausseReponse(io.BytesIO):
    def __init__(self, data, url, status=200, entetes=None):
        super().__init__(data)
        self.url, self.status, self.headers = url, status, dict(entetes or {})

    def geturl(self):
        return self.url

    def getcode(self):
        return self.status

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


class Serveur:
    """Faux serveur de fichiers : sert GitHub et Hugging Face par nom de fichier ; ``Range`` honoré (206) sauf si ``sans_reprise`` ;
    ``coupure`` : le prochain envoi de ce fichier s'arrête à la moitié (connexion coupée)."""

    def __init__(self, fichiers, hote=None, sans_reprise=False):
        self.fichiers, self.hote, self.sans_reprise = dict(fichiers), hote, sans_reprise
        self.appels, self.coupures = [], set()

    def __call__(self, req, timeout=None):
        nom = req.full_url.rsplit('/', 1)[-1]
        plage = req.get_header('Range') or ''
        self.appels.append((req.full_url, plage))
        data = self.fichiers[nom]
        hote = self.hote or ('https://objects.githubusercontent.com/' if 'github.com' in req.full_url else 'https://cas-bridge.xethub.hf.co/')
        if nom in self.coupures:
            self.coupures.discard(nom)
            return FausseReponse(data[:len(data) // 2], hote + nom)
        if plage and not self.sans_reprise:
            debut = int(plage.split('=')[1].rstrip('-'))
            return FausseReponse(data[debut:], hote + nom, 206, {'Content-Range': 'bytes %d-%d/%d' % (debut, len(data) - 1, len(data))})
        return FausseReponse(data, hote + nom)


class Base(unittest.TestCase):
    plateforme = 'linux-x64'
    archive = ARCHIVE_LINUX
    nom_archive = 'llama-b13023-bin-ubuntu-x64.tar.gz'

    def setUp(self):
        self.f = fixtures.EngineTests(methodName='test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        c = dict(self.f.c)
        c['moteur56118_version'] = 'poste'
        c['moteur56118_plateforme'] = self.plateforme
        self.config = self.f.base / 'config.json'
        private_json(self.config, c)
        self.desk = Desk(load_config(str(self.config)))
        self.addCleanup(lambda: self.desk.db.close())
        self.state = self.desk.c['state_dir']
        self.trace = self.f.base / 'trace-faux.jsonl'
        os.environ['AXH_FAUX_TRACE'] = str(self.trace)
        self.addCleanup(os.environ.pop, 'AXH_FAUX_TRACE', None)
        self.addCleanup(os.environ.pop, 'AXH_FAUX_ECHEC', None)
        for rustine in (patch.object(M, '_memoire_machine', return_value=('moyenne', 16.0, {})), patch.object(P, 'PORT', PORT_ESSAI),
                        patch.object(P, 'lanceur', lambda binaire: [sys.executable, '-u', str(FAUX)]),
                        patch.dict(I.ARCHIVES, {self.plateforme: {'archive': self.nom_archive, 'taille': len(self.archive), 'sha256': sha(self.archive),
                                                                  'libelle': 'essai'}}),
                        patch.dict(I.GGUF, {'qwen3.5-9b': dict(I.GGUF['qwen3.5-9b'], fichiers=(('Qwen3.5-9B-Q4_K_M.gguf', len(GGUF_FICTIF), sha(GGUF_FICTIF), 'modèle'),),
                                                               vision=('mmproj-F16.gguf', len(VISION_FICTIVE), sha(VISION_FICTIVE)))}),
                        patch('agent.passerelle5689.presenter', lambda *a, **k: self.sorties.append(a))):
            rustine.start()
            self.addCleanup(rustine.stop)
        self.sorties = []
        self.addCleanup(self.arreter_tout)
        self.fichiers = {self.nom_archive: self.archive, 'Qwen3.5-9B-Q4_K_M.gguf': GGUF_FICTIF, 'mmproj-F16.gguf': VISION_FICTIVE}

    def arreter_tout(self):
        try:
            P.arreter(self.state, voulu=None)
        except Exception:   # noqa: BLE001
            pass

    def rac(self):
        return I.racine(self.desk)

    def appel(self, route, corps=None, who=ADMIN):
        raw = json.dumps(corps if corps is not None else {}).encode()
        env = {'HTTP_X_AXIORHUB_USER': who[0], 'HTTP_X_AXIORHUB_ROLE': who[1], 'HTTP_ORIGIN': ORIGINE, 'HTTP_X_CSRF_TOKEN': 'jeton',
               'CONTENT_LENGTH': str(len(raw)), 'CONTENT_TYPE': 'application/json', 'wsgi.input': io.BytesIO(raw), 'axiorhub.config_path': str(self.config)}
        out = M.api(env, self.desk, {'origin': ORIGINE, 'csrf': 'jeton'}, '/p', M.PREFIXE + route, {}, 'POST' if corps is not None else 'GET')
        self.assertIn(('Cache-Control', 'private, no-store'), out['headers'])
        return out['status'], json.loads(out['body'])

    def demander(self, vision=False):
        statut, d = self.appel('installer', {'modele': 'qwen3.5-9b', 'confirme': '1', 'vision': vision})
        self.assertEqual(statut, '200 OK', d)
        return d['job']

    def executer(self, serveur, job=None):
        with patch('urllib.request.urlopen', serveur):
            return I.job(self.desk, {'modele': 'qwen3.5-9b', 'vision': False, 'plateforme': self.plateforme, 'par': ADMIN[0]})

    def secret(self):
        from agent.common import read_secret
        return read_secret(M.fournisseur(self.desk.c)['secret_file'])


class Catalogue(unittest.TestCase):
    def test_publication_et_modeles_figes_et_verifies(self):
        self.assertRegex(I.LLAMA['tag'], r'^b\d{4,6}$')
        self.assertGreaterEqual(int(I.LLAMA['tag'][1:]), int(I.LLAMA['qwen4_depuis'][1:]))      # Qwen4 pris en charge par la publication
        self.assertRegex(I.LLAMA['commit'], r'^[0-9a-f]{40}$')
        # 5.6.127 (D1) : versions pour carte graphique (Vulkan pour AMD et Intel, CUDA pour NVIDIA)
        self.assertEqual(set(I.ARCHIVES), {'windows-x64', 'macos-arm64', 'macos-x64', 'linux-x64', 'windows-x64-vulkan', 'windows-x64-cuda',
                                           'linux-x64-vulkan'})
        for plat, a in I.ARCHIVES.items():
            self.assertIn(I.LLAMA['tag'], a['archive'], plat)
            self.assertRegex(a['sha256'], r'^[0-9a-f]{64}$', plat)
            self.assertTrue(10_000_000 < a['taille'] < (400_000_000 if plat.endswith('-cuda') else 40_000_000), plat)
        c = I.ARCHIVES['windows-x64-cuda']['complement']
        self.assertTrue(c['archive'].startswith('cudart-llama-bin-win-cuda-12.4') and re.match(r'^[0-9a-f]{64}$', c['sha256']))
        self.assertTrue(I.ARCHIVES['windows-x64']['archive'].endswith('-bin-win-cpu-x64.zip'))
        for cle, m in I.GGUF.items():
            self.assertRegex(m['revision'], r'^[0-9a-f]{40}$', cle)
            self.assertTrue(m['depot'].startswith('unsloth/') and m['depot'].endswith('-GGUF'))
            for chemin, taille, empreinte, _role in m['fichiers'] + (m['vision'] + ('',),):
                self.assertRegex(empreinte, r'^[0-9a-f]{64}$', chemin)
                self.assertTrue(chemin.endswith('.gguf') and taille > 100_000_000, chemin)
        self.assertEqual([f[0] for f in I.GGUF['qwen3.5-9b']['fichiers']], ['Qwen3.5-9B-Q4_K_M.gguf'])
        q4 = I.GGUF['qwen4-35b-a3b']['fichiers']
        self.assertEqual(len(q4), 2)                                                             # modèle + table engram
        self.assertTrue(q4[1][0].endswith('-00002-of-00002.gguf') and 'engram' in q4[1][3])
        self.assertEqual(sum(f[1] for f in q4), 35_184_587_040)
        for el in I.elements('qwen4-35b-a3b', True, 'macos-arm64'):
            self.assertTrue(I._hote_permis(el['url'], el['hotes']), el['url'])
            self.assertTrue('/resolve/%s/' % I.GGUF['qwen4-35b-a3b']['revision'] in el['url'] or '/download/%s/' % I.LLAMA['tag'] in el['url'])
        self.assertFalse(I._hote_permis('https://zorval.example.test/x', I.HOTES_HF))
        self.assertFalse(I._hote_permis('http://huggingface.co/x', I.HOTES_HF))

    def test_licence_notices_et_sbom(self):
        licence = (ROOT / 'LICENSES' / 'MIT-llama.cpp.txt').read_text(encoding='utf-8')
        self.assertTrue(licence.startswith('MIT License') and 'The ggml authors' in licence)
        self.assertIn("'LICENSES/MIT-llama.cpp.txt'", (ROOT / 'scripts' / 'privacy-scan.py').read_text(encoding='utf-8'))
        avis = (ROOT / 'THIRD_PARTY_NOTICES.md').read_text(encoding='utf-8')
        self.assertIn('llama.cpp (`llama-server`, téléchargé à la demande) | publication b13023', avis)
        self.assertIn('LICENSES/MIT-llama.cpp.txt', avis)
        sbom = json.loads((ROOT / 'SBOM.cdx.json').read_text(encoding='utf-8'))
        comp = {c.get('bom-ref'): c for c in sbom['components']}
        llama = comp['pkg:github/ggml-org/llama.cpp@b13023']
        self.assertEqual(llama['licenses'][0]['license']['id'], 'MIT')
        self.assertEqual({h['content'] for h in llama['hashes']}, {a['sha256'] for a in I.ARCHIVES.values()}
                         | {a['complement']['sha256'] for a in I.ARCHIVES.values() if a.get('complement')})
        for cle, m in I.GGUF.items():
            ref = 'pkg:huggingface/%s@%s' % (m['depot'], m['revision'])
            self.assertTrue({f[2] for f in m['fichiers']} <= {h['content'] for h in comp[ref]['hashes']}, cle)

    def test_plateformes(self):
        self.assertEqual(I.plateforme({'moteur56118_plateforme': 'macos-arm64'}), 'macos-arm64')
        self.assertEqual(I.plateforme({'moteur56118_plateforme': 'windows-arm64'}), '')          # non livrée : rien de proposé
        self.assertIn(I.plateforme(), tuple(I.ARCHIVES) + ('',))
        # 5.6.127 (D1) : la carte graphique choisit la version
        self.assertEqual(I._variante_carte({'moteur56118_carte': 'nvidia'}, 'windows'), '-cuda')
        self.assertEqual(I._variante_carte({'moteur56118_carte': 'autre'}, 'windows'), '-vulkan')
        self.assertEqual(I._variante_carte({'moteur56118_carte': 'aucune'}, 'windows'), '')
        self.assertEqual(I._variante_carte({'moteur56118_carte': 'nvidia'}, 'linux'), '-vulkan')
        ids = [el['id'] for el in I.elements('gemma4-26b-a4b', False, 'windows-x64-cuda', False)]
        self.assertEqual(ids[:2], ['llama', 'llama_complement'])


class Recapitulatif(Base):
    def test_recapitulatif_puis_demande_reservee_a_l_administrateur(self):
        r = I.recapitulatif(self.desk, 'qwen3.5-9b', True)
        self.assertEqual([x['nom'] for x in r['elements']], [self.nom_archive, 'Qwen3.5-9B-Q4_K_M.gguf', 'mmproj-F16.gguf'])
        self.assertEqual(r['total'], len(self.archive) + len(GGUF_FICTIF) + len(VISION_FICTIVE))
        self.assertTrue(r['peut'] and r['suffisant'] and r['libre'] > r['requis'] > r['reste'])
        self.assertEqual([d[0] for d in r['durees']], ['100 Mbit/s', '20 Mbit/s'])
        html = M.section_html(self.desk, '/p', 'administrateur')
        for morceau in ('Installer et configurer', 'Récapitulatif avant de commencer', 'Espace disque disponible', 'Durée estimée', 'GitHub · ggml-org/llama.cpp',
                        'Hugging Face · unsloth/Qwen3.5-9B-GGUF', 'data-api="m56118/moteur/installer"', 'name="confirme" value="1"'):
            self.assertIn(morceau, html)
        self.assertNotIn('m56118/moteur/installer', M.section_html(self.desk, '/p', 'avocat'))
        statut, d = self.appel('installer', {'modele': 'qwen3.5-9b', 'confirme': '1'}, who=AVOCAT)
        self.assertEqual(statut, '403 Forbidden')
        statut, d = self.appel('installer', {'modele': 'qwen3.5-9b'})
        self.assertEqual(d['error'], 'moteur_recapitulatif_requis')                              # rien sans le récapitulatif
        self.assertEqual(self.desk.db.execute("SELECT COUNT(*) FROM jobs WHERE kind=?", (I.JOB,)).fetchone()[0], 0)
        job = self.demander()
        self.assertEqual((self.desk.settings(I.CLE_TRAVAIL) or {}).get('etat'), 'en_file')
        statut, d = self.appel('installer', {'modele': 'qwen3.5-9b', 'confirme': '1'})
        self.assertEqual((statut, d['error']), ('409 Conflict', 'moteur_installation_en_cours'))   # une seule installation à la fois
        statut, d = self.appel('installation')
        self.assertEqual(d['travail']['job'], job)
        self.assertIn('progression', M.section_html(self.desk, '/p', 'administrateur'))
        self.assertEqual(self.sorties, [])                                                        # aucun téléchargement à la demande

    def test_espace_insuffisant(self):
        with patch.object(I, '_espace_libre', return_value=1_000):
            r = I.recapitulatif(self.desk, 'qwen3.5-9b')
            self.assertIn('moteur_espace_insuffisant', r['motifs'])
            self.assertFalse(r['suffisant'])
            statut, d = self.appel('installer', {'modele': 'qwen3.5-9b', 'confirme': '1'})
            self.assertEqual(d['error'], 'moteur_espace_insuffisant')
            self.assertIn('Espace disque insuffisant', M.section_html(self.desk, '/p', 'administrateur'))

    def test_modele_trop_gros_non_propose_et_inconnu(self):
        statut, d = self.appel('installer', {'modele': 'qwen4-35b-a3b', 'confirme': '1'})
        self.assertEqual(d['error'], 'moteur_modele_non_propose')                                # 16 Go : Qwen4-35B-A3B ne tient pas
        statut, d = self.appel('installer', {'modele': 'zorval', 'confirme': '1'})
        self.assertEqual(d['error'], 'moteur_modele_inconnu')

    def test_mode_local_strict_sans_prestataires_admis(self):
        with patch('agent.selection_sources5697.local_strict', return_value=True), patch('agent.passerelle5689._admis', return_value=({'github.com'}, set())):
            self.assertEqual(I.telechargement_permis(self.desk), (False, 'telechargement_moteur_local_strict'))
            statut, d = self.appel('installer', {'modele': 'qwen3.5-9b', 'confirme': '1'})
            self.assertEqual(d['error'], 'telechargement_moteur_local_strict')
            with self.assertRaises(Stop) as ex, patch('urllib.request.urlopen', side_effect=AssertionError('réseau')):
                I.job(self.desk, {'modele': 'qwen3.5-9b', 'plateforme': self.plateforme})
            self.assertEqual(str(ex.exception), 'telechargement_moteur_local_strict')
        with patch('agent.selection_sources5697.local_strict', return_value=True), \
                patch('agent.passerelle5689._admis', return_value=({'github.com', 'huggingface.co'}, set())):
            self.assertEqual(I.telechargement_permis(self.desk), (True, ''))

    def test_serveur_ubuntu_rien_installe(self):
        self.desk.c['moteur56118_version'] = 'serveur'
        r = I.recapitulatif(self.desk, 'qwen3.5-9b')
        self.assertIn('moteur_installation_serveur', r['motifs'])
        html = M.section_html(self.desk, '/p', 'administrateur')
        self.assertIn('data-m118-etat="serveur"', html)
        self.assertIn('ghcr.io/ggml-org/llama.cpp:server-b13004@sha256:6b0fd6310fcc703a1a28159848a4c34f4342b739c0bbe3d6ad681ed9b561faca', html)
        self.assertNotIn('m56118/moteur/installer', html)
        statut, d = self.appel('installer', {'modele': 'qwen3.5-9b', 'confirme': '1'})
        self.assertEqual(d['error'], 'moteur_installation_serveur')
        guide = (ROOT / 'DOCKER-INSTALLATION.md').read_text(encoding='utf-8')
        for morceau in ('docker-compose.moteur56118.yml', 'sha256sum -c', 'UNSLOTH_NO_TORCH=1', 'UNSLOTH_STUDIO_HOME', 'systemd', '--disable-tools'):
            self.assertIn(morceau, guide)
        compose = (ROOT / 'docker-compose.moteur56118.yml').read_text(encoding='utf-8')
        self.assertIn('@sha256:6b0fd6310fcc703a1a28159848a4c34f4342b739c0bbe3d6ad681ed9b561faca', compose)
        self.assertIn('127.0.0.1:8888:8080', compose)
        self.assertNotIn('--api-key', compose)


class Telechargement(Base):
    def test_empreinte_fausse_rien_garde(self):
        serveur = Serveur(dict(self.fichiers, **{'Qwen3.5-9B-Q4_K_M.gguf': GGUF_FICTIF[:-3] + b'XXX'}))
        with self.assertRaises(Stop) as ex:
            self.executer(serveur)
        self.assertEqual(str(ex.exception), 'empreinte_moteur_differente')
        modeles = self.rac() / 'modeles' / 'qwen3.5-9b'
        self.assertFalse((modeles / 'Qwen3.5-9B-Q4_K_M.gguf').exists())
        self.assertFalse(list(modeles.glob('*.part')))
        self.assertTrue((self.rac() / 'telechargements' / self.nom_archive).is_file())             # l'archive, elle, était exacte
        self.assertEqual((self.desk.settings(I.CLE_TRAVAIL) or {}).get('etat'), 'echec')
        self.assertFalse(P.installation(self.state))
        self.assertEqual(len(self.sorties), 2)                                                     # chaque téléchargement présenté à la passerelle

    def test_redirection_hors_source_refusee(self):
        with self.assertRaises(Stop) as ex:
            self.executer(Serveur(self.fichiers, hote='https://zorval.example.test/'))
        self.assertEqual(str(ex.exception), 'redirection_refusee')

    def test_coupure_puis_reprise(self):
        serveur = Serveur(self.fichiers)
        serveur.coupures.add('Qwen3.5-9B-Q4_K_M.gguf')
        el = I.elements('qwen3.5-9b', False, self.plateforme)[1]
        with patch('urllib.request.urlopen', serveur), self.assertRaises(Stop) as ex:
            I.telecharger(self.rac(), el)
        self.assertEqual(str(ex.exception), 'telechargement_interrompu')
        part = self.rac() / 'modeles' / 'qwen3.5-9b' / 'Qwen3.5-9B-Q4_K_M.gguf.part'
        self.assertEqual(part.stat().st_size, len(GGUF_FICTIF) // 2)                              # gardé pour la reprise
        self.assertEqual(I.recapitulatif(self.desk, 'qwen3.5-9b')['elements'][1]['etat'], 'partiel')
        with patch('urllib.request.urlopen', serveur):
            I.telecharger(self.rac(), el)
        self.assertEqual(serveur.appels[-1][1], 'bytes=%d-' % (len(GGUF_FICTIF) // 2))            # reprise où elle s'était arrêtée
        self.assertEqual(sha((self.rac() / 'modeles' / 'qwen3.5-9b' / 'Qwen3.5-9B-Q4_K_M.gguf').read_bytes()), sha(GGUF_FICTIF))
        self.assertFalse(part.exists())
        self.assertEqual(I._present(self.rac(), el)[0], 'complet')
        n = len(serveur.appels)
        with patch('urllib.request.urlopen', serveur):
            I.telecharger(self.rac(), el)
        self.assertEqual(len(serveur.appels), n)                                                  # déjà contrôlé : rien de retéléchargé

    def test_serveur_sans_reprise_recommence_proprement(self):
        el = I.elements('qwen3.5-9b', False, self.plateforme)[1]
        part = self.rac() / 'modeles' / 'qwen3.5-9b' / 'Qwen3.5-9B-Q4_K_M.gguf.part'
        part.parent.mkdir(parents=True)
        part.write_bytes(GGUF_FICTIF[:1000])
        with patch('urllib.request.urlopen', Serveur(self.fichiers, sans_reprise=True)):
            I.telecharger(self.rac(), el)
        self.assertEqual(sha((self.rac() / 'modeles' / 'qwen3.5-9b' / 'Qwen3.5-9B-Q4_K_M.gguf').read_bytes()), sha(GGUF_FICTIF))

    def test_annulation_garde_les_fichiers_pour_la_reprise(self):
        job = self.demander()
        serveur = Serveur(self.fichiers)
        serveur.coupures.add('Qwen3.5-9B-Q4_K_M.gguf')
        with self.assertRaises(Stop):
            self.executer(serveur)                                                                # coupure : partie gardée
        self.desk.db.execute("UPDATE jobs SET status='running' WHERE id=?", (job,))
        self.desk.db.commit()
        self.desk.active_job_id = job
        statut, d = self.appel('annuler', {}, who=AVOCAT)
        self.assertEqual(statut, '403 Forbidden')
        statut, d = self.appel('annuler', {})
        self.assertEqual(statut, '200 OK', d)
        with self.assertRaises(Stop) as ex:
            self.executer(serveur)
        self.assertEqual(str(ex.exception), 'operation_annulee')
        self.assertEqual((self.desk.settings(I.CLE_TRAVAIL) or {}).get('etat'), 'annule')
        self.assertTrue((self.rac() / 'modeles' / 'qwen3.5-9b' / 'Qwen3.5-9B-Q4_K_M.gguf.part').is_file())
        self.assertTrue((self.rac() / 'telechargements' / self.nom_archive).is_file())
        self.assertIn('Installation annulée', '\n'.join(I.journal_installation(self.desk)))
        self.assertIn('Annulée', M.section_html(self.desk, '/p', 'administrateur'))


class Extraction(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.tmp = Path(tempfile.mkdtemp(prefix='axh-e2-'))
        self.addCleanup(lambda: __import__('shutil').rmtree(self.tmp, ignore_errors=True))
        self.rac = self.tmp / 'moteur56118'
        self.rac.mkdir()

    def archive(self, octets, nom='a.tar.gz'):
        p = self.tmp / nom
        p.write_bytes(octets)
        return p

    def refuse(self, octets, code, nom='a.tar.gz'):
        with self.assertRaises(Stop) as ex:
            I.extraire(self.rac, self.archive(octets, nom))
        self.assertEqual(str(ex.exception), code)
        self.assertFalse((self.rac / 'llama' / I.LLAMA['tag']).exists())
        self.assertEqual([p.name for p in (self.rac / 'llama').iterdir()], [])                    # copie temporaire retirée
        self.assertFalse((self.tmp / 'evil').exists() and (self.tmp / 'passwd').exists())

    def test_archive_saine_liens_remplaces_par_des_copies(self):
        binaire = I.extraire(self.rac, self.archive(ARCHIVE_LINUX))
        self.assertEqual(binaire, 'llama/%s/llama-b13023/llama-server' % I.LLAMA['tag'])
        d = self.rac / 'llama' / I.LLAMA['tag'] / 'llama-b13023'
        for nom in ('libllama.so', 'libllama.so.0'):
            self.assertFalse((d / nom).is_symlink())
            self.assertEqual((d / nom).read_bytes(), b'\x7fELF fausse bibliotheque')
        if os.name == 'posix':
            self.assertTrue(os.access(d / 'llama-server', os.X_OK))

    def test_zip_windows(self):
        self.assertEqual(I.extraire(self.rac, self.archive(ARCHIVE_WINDOWS, 'a.zip')), 'llama/%s/llama-server.exe' % I.LLAMA['tag'])

    def test_chemins_sortants_liens_et_fichiers_speciaux_refuses(self):
        base = [('llama-b13023/llama-server', b'x', 0o755)]
        self.refuse(tar_gz(base + [('../evil', b'x', 0o644)]), 'archive_chemin_refuse')
        self.refuse(tar_gz(base + [('/tmp/evil', b'x', 0o644)]), 'archive_chemin_refuse')
        self.refuse(tar_gz(base + [('C:/evil', b'x', 0o644)]), 'archive_chemin_refuse')
        self.refuse(tar_gz(base + [('llama-b13023/passwd', ('lien', '/etc/passwd'), 0o777)]), 'archive_lien_refuse')
        self.refuse(tar_gz(base + [('llama-b13023/x', ('lien', '../../evil'), 0o777)]), 'archive_lien_refuse')
        self.refuse(tar_gz(base + [('llama-b13023/x', ('lien', 'absent.so'), 0o777)]), 'archive_lien_refuse')
        self.refuse(tar_gz(base + [('llama-b13023/f', ('fifo',), 0o644)]), 'archive_type_refuse')
        self.refuse(tar_gz(base + [('llama-b13023/llama-server', b'y', 0o755)]), 'archive_doublon')
        self.refuse(tar_gz([('llama-b13023/README', b'x', 0o644)]), 'archive_moteur_sans_llama_server')
        self.refuse(zip_octets([('llama-server.exe', b'MZ', False), ('..\\evil.dll', b'x', False)]), 'archive_chemin_refuse', 'a.zip')
        self.refuse(zip_octets([('llama-server.exe', b'MZ', False), ('lien.dll', 'C:/Windows/System32/x.dll', True)]), 'archive_lien_refuse', 'a.zip')
        with patch.object(I, 'PLAFOND_EXTRACTION', 10):
            self.refuse(tar_gz([('llama-b13023/llama-server', b'x' * 64, 0o755)]), 'archive_trop_volumineuse')


class Installation(Base):
    def installer(self, vision=False):
        job = self.demander(vision)
        self.desk.active_job_id = None
        with patch('urllib.request.urlopen', Serveur(self.fichiers)):
            out = I.job(self.desk, {'modele': 'qwen3.5-9b', 'vision': vision, 'plateforme': self.plateforme, 'par': ADMIN[0]})
        self.desk.db.execute("UPDATE jobs SET status='done' WHERE id=?", (job,))   # le travail est fini (le banc l'a exécuté à la main)
        self.desk.db.commit()
        return job, out

    def test_installation_complete_cle_jamais_en_clair_puis_pilotage(self):
        _job, out = self.installer()
        self.assertEqual(out['installe'], 'qwen3.5-9b')
        self.assertTrue(out['essai']['conversation'] and out['essai']['json'])
        self.assertFalse(out['essai']['embeddings'])                                               # llama-server sans --embeddings : reste sur Ollama
        cle = self.secret()
        self.assertGreaterEqual(len(cle), 40)
        f = M.fournisseur(self.desk.c)
        self.assertEqual((f['url'], f['famille'], f['model'], f['enabled']), ('http://127.0.0.1:%d' % PORT_ESSAI, 'llama_server', 'Qwen3.5-9B-Q4_K_M', True))
        self.assertEqual(M.etat_installation(self.desk), 'actif')
        profil = M.profils(self.state)['Qwen3.5-9B-Q4_K_M']
        self.assertEqual((profil['empreinte'], profil['fichier'], profil['quantification']), (sha(GGUF_FICTIF), 'Qwen3.5-9B-Q4_K_M.gguf', 'Q4_K_M'))
        # clé : ni dans la ligne de commande, ni dans la base hors coffre, ni dans les fichiers d'état et journaux, ni dans l'audit
        trace = [json.loads(x) for x in self.trace.read_text(encoding='utf-8').splitlines()]
        self.assertTrue(trace and all(t['cle_presente'] for t in trace))
        self.assertEqual(trace[-1]['llama_env'], ['LLAMA_API_KEY'])                                # aucune variable LLAMA_* héritée
        argv = trace[-1]['argv']
        self.assertNotIn('--api-key', argv)
        self.assertNotIn(cle, ' '.join(argv))
        for option in ('--host', '127.0.0.1', '--port', str(PORT_ESSAI), '--offline', '--no-webui', '--alias', 'Qwen3.5-9B-Q4_K_M'):
            self.assertIn(option, argv)
        self.assertNotIn('--tools', argv)
        self.assertNotIn('--mmproj', argv)
        base = (Path(self.state) / 'desk.sqlite3').read_bytes()
        self.assertNotIn(cle.encode(), base)
        for p in self.rac().rglob('*'):
            if p.is_file() and not p.name.endswith('.gguf'):
                self.assertNotIn(cle, p.read_text(encoding='utf-8', errors='replace'), p)
        self.assertNotIn(cle, M.section_html(self.desk, '/p', 'administrateur'))
        # état réel et pilotage
        e = P.etat(self.state)
        self.assertEqual(e['etat'], 'en_marche')
        html = M.section_html(self.desk, '/p', 'administrateur')
        for morceau in ('data-m118-processus="en_marche"', 'Démarrer le moteur', 'Arrêter le moteur', 'Redémarrer le moteur', 'Désinstaller', 'Installation terminée', 'Installer un autre modèle',
                        'Journal de l’installation'):
            self.assertIn(morceau, html)
        pid = e['pid']
        self.assertTrue(P.demarrer(self.state)['deja'])                                           # un seul processus
        self.assertEqual(P.processus(self.state)[0], pid)
        statut, d = self.appel('arreter', {})
        self.assertEqual(statut, '200 OK', d)
        self.assertEqual(P.etat(self.state)['etat'], 'arrete')
        from agent.portable import pid_alive
        self.assertFalse(pid_alive(pid) and P._PROCS[str(self.state)].poll() is None)
        statut, d = self.appel('demarrer', {})
        self.assertEqual(statut, '200 OK', d)
        P.attendre_pret(self.state, delai=30)
        statut, d = self.appel('redemarrer', {})
        self.assertEqual(statut, '200 OK', d)
        P.attendre_pret(self.state, delai=30)
        self.assertNotEqual(P.processus(self.state)[0], pid)
        self.assertEqual(P.pilotage(self.state)['voulu'], 'marche')
        statut, d = self.appel('arreter', {}, who=AVOCAT)
        self.assertEqual(statut, '403 Forbidden')
        statut, d = self.appel('installation')
        self.assertEqual(d['pilote']['etat'], 'en_marche')
        self.assertNotIn(cle, json.dumps(d))

    def test_port_occupe_signale_rien_lance(self):
        self.installer()
        P.arreter(self.state)
        occupant = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.addCleanup(occupant.close)
        if os.name != 'nt':      # Linux : le port du faux moteur arrêté reste quelques instants en TIME_WAIT (GitHub, run 47624456233)
            occupant.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        limite = time.monotonic() + 15
        while True:              # le faux moteur arrêté peut tenir le port encore un instant : attendre qu'il soit libéré
            try:
                occupant.bind(('127.0.0.1', PORT_ESSAI))
                break
            except OSError:
                if time.monotonic() > limite:
                    raise
                time.sleep(0.2)
        occupant.listen(16)
        self.assertEqual(P.etat(self.state)['etat'], 'port_occupe')
        statut, d = self.appel('demarrer', {})
        self.assertEqual(d['error'], 'moteur_port_occupe')
        self.assertEqual(P.processus(self.state)[0], 0)
        self.assertIn('Le port 8888 est déjà occupé', M.section_html(self.desk, '/p', 'administrateur'))

    def test_erreur_au_demarrage_avec_le_journal(self):
        self.installer()
        P.arreter(self.state)
        os.environ['AXH_FAUX_ECHEC'] = '1'
        P.demarrer(self.state)
        with self.assertRaises(Stop) as ex:
            P.attendre_pret(self.state, delai=20)
        self.assertEqual(str(ex.exception), 'moteur_arrete_au_demarrage')
        e = P.etat(self.state)
        self.assertEqual(e['etat'], 'erreur')
        self.assertIn('failed to load model', '\n'.join(e['journal']))
        self.assertIn('Journal de llama-server', M.section_html(self.desk, '/p', 'administrateur'))

    def test_superviseur_demarre_avec_axiorhub_arrete_a_la_fermeture_relances_bornees(self):
        self.installer()
        P.arreter_service(str(self.config))                                                       # fermeture d'AxiorHub
        self.assertEqual(P.processus(self.state)[0], 0)
        self.assertEqual(P.pilotage(self.state)['voulu'], 'marche')                               # gardé : redémarre avec AxiorHub
        pid = P.surveiller(str(self.config))                                                      # démarrage d'AxiorHub
        self.assertTrue(pid)
        P.attendre_pret(self.state, delai=30)
        self.assertEqual(P.surveiller(str(self.config)), pid)                                     # déjà en marche : rien de doublé
        P.arreter(self.state)                                                                     # arrêt voulu par l'administrateur
        self.assertIsNone(P.surveiller(str(self.config)))
        P.poser(self.state, voulu='marche')
        os.environ['AXH_FAUX_ECHEC'] = '1'
        for _ in range(8):
            P.surveiller(str(self.config))
            fin = time.monotonic() + 10
            while P.processus(self.state)[0] and time.monotonic() < fin:
                time.sleep(0.1)
        self.assertEqual(P.pilotage(self.state)['defaut'], 'arrets_repetes')
        self.assertLessEqual(len(self.trace.read_text(encoding='utf-8').splitlines()), 1 + 1 + 1 + P.RELANCES[0])
        self.assertEqual(P.etat(self.state)['etat'], 'erreur')

    def test_rien_ne_se_lance_sans_installation(self):
        self.assertIsNone(P.surveiller(str(self.config)))
        self.assertEqual(P.etat(self.state)['etat'], 'non_installe')
        with self.assertRaises(Stop) as ex:
            P.demarrer(self.state)
        self.assertEqual(str(ex.exception), 'moteur_non_installe')
        statut, d = self.appel('demarrer', {})
        self.assertEqual(d['error'], 'moteur_non_installe')
        self.assertFalse(self.trace.exists())

    def test_vision_ajoute_le_projecteur(self):
        _job, out = self.installer(vision=True)
        self.assertTrue(out['essai']['vision'])
        self.assertIn('--mmproj', json.loads(self.trace.read_text(encoding='utf-8').splitlines()[-1])['argv'])

    def test_desinstallation_sur_clic_seulement(self):
        self.installer()
        M.appliquer_role(self.desk, ADMIN[0], {'role': 'complexe', 'moteur': M.ID, 'modele': 'Qwen3.5-9B-Q4_K_M'})
        rac = self.rac()
        autre = Path(self.state) / 'temoin-a-garder.txt'
        autre.write_text('DOS-001', encoding='utf-8')
        statut, d = self.appel('desinstaller', {})
        self.assertEqual(d['error'], 'moteur_confirmation_requise')
        statut, d = self.appel('desinstaller', {'confirme': '1'}, who=AVOCAT)
        self.assertEqual(statut, '403 Forbidden')
        self.assertTrue((rac / 'llama').is_dir())                                                  # rien de retiré sans le clic de l'administrateur
        statut, d = self.appel('desinstaller', {'confirme': '1'})
        self.assertEqual(statut, '200 OK', d)
        self.assertEqual(P.processus(self.state)[0], 0)
        self.assertFalse((rac / 'llama').exists() or (rac / 'telechargements').exists() or (rac / 'installation.json').exists())
        self.assertTrue((rac / 'modeles' / 'qwen3.5-9b' / 'Qwen3.5-9B-Q4_K_M.gguf').is_file())    # case non cochée : modèles gardés
        self.assertTrue(autre.is_file() and (Path(self.state) / 'desk.sqlite3').is_file())
        self.assertFalse(M.fournisseur(self.desk.c)['enabled'])
        self.assertEqual(M.roles_actuels(self.desk.c)['complexe']['sur_moteur'], [])            # rôle remis sur Ollama
        self.assertEqual(P.etat(self.state)['etat'], 'non_installe')
        self.assertIn('data-m118-etat="non_installe"', M.section_html(self.desk, '/p', 'administrateur'))
        statut, d = self.appel('desinstaller', {'confirme': '1'})
        self.assertEqual(d['error'], 'moteur_non_installe')
        self.installer()                                                                           # réinstallation : le modèle gardé n'est pas retéléchargé
        statut, d = self.appel('desinstaller', {'confirme': '1', 'modeles': True})
        self.assertFalse((rac / 'modeles').exists())


class Windows(Installation):
    """Même installation avec l'archive Windows (zip, fichiers à la racine)."""
    plateforme = 'windows-x64'
    archive = ARCHIVE_WINDOWS
    nom_archive = 'llama-b13023-bin-win-cpu-x64.zip'

    def test_installation_complete_cle_jamais_en_clair_puis_pilotage(self):
        _job, out = self.installer()
        self.assertTrue(out['essai']['conversation'])
        self.assertTrue(P.installation(self.state)['binaire'].endswith('/llama-server.exe'))

    test_port_occupe_signale_rien_lance = test_erreur_au_demarrage_avec_le_journal = None
    test_superviseur_demarre_avec_axiorhub_arrete_a_la_fermeture_relances_bornees = test_vision_ajoute_le_projecteur = None
    test_desinstallation_sur_clic_seulement = test_rien_ne_se_lance_sans_installation = None


class Integration(Base):
    def test_routes_travail_statiques_sauvegarde_et_guide(self):
        from agent import desk as D, guide5631, sauvegarde5688, web, web440
        self.assertIn(I.JOB, D.JOBS)
        self.assertIn(I.JOB, D.USER_JOBS)
        self.assertIn(I.JOB, web.JOB_LABELS)
        for route in ('installer', 'annuler', 'desinstaller', 'demarrer', 'arreter', 'redemarrer'):
            self.assertTrue(M.allowed('administrateur', 'POST', M.PREFIXE + route))
            self.assertFalse(M.allowed('avocat', 'POST', M.PREFIXE + route))
            self.assertFalse(M.allowed('administrateur', 'GET', M.PREFIXE + route))
        self.assertTrue(M.allowed('administrateur', 'GET', M.PREFIXE + 'installation'))
        self.assertFalse(M.allowed('assistant', 'GET', M.PREFIXE + 'installation'))
        self.assertIn('/static/v56118-moteur.js', web440.STATIC)
        self.assertIn('moteur56118', sauvegarde5688.EXCLUS_DOSSIERS)                               # 36 Go de modèles publics : hors sauvegarde
        self.assertIn('moteur_local', guide5631.CARTES)
        carte = I.carte_guide(self.desk, {}, '/p', admin=True)
        self.assertIn('/p/parametres?rubrique=ia#moteur56118', carte)
        self.assertNotIn('<form', carte)                                                           # jamais un formulaire en double
        js = (ROOT / 'agent' / 'static' / 'v56118-moteur.js').read_text(encoding='utf-8')
        self.assertIn('m56118/moteur/installation', js)
        self.assertNotIn('innerHTML', js)
        poste = (ROOT / 'poste.py').read_text(encoding='utf-8')
        self.assertIn('self._moteur118()', poste)
        self.assertIn('arreter_service(self.p[\'config\'])', poste)

    def test_aucun_transport_hors_passerelle_et_aucune_suppression_hors_du_dossier(self):
        src = (ROOT / 'agent' / 'installation_moteur56118.py').read_text(encoding='utf-8')
        self.assertIn("presenter('GET', el['url'], controler=True)", src)
        pilote = (ROOT / 'agent' / 'pilote_moteur56118.py').read_text(encoding='utf-8')
        for interdit in ('urlopen', 'http.client', 'create_connection', "'--api-key'"):
            self.assertNotIn(interdit, pilote)
        with self.assertRaises(Stop):
            I._supprimer_arbre(Path(self.state), self.rac())                                       # jamais au-delà du dossier du moteur

    def test_section_traduite(self):
        from agent import ecrans5632 as E
        from test_v56107_langues import reste_francais, visibles
        pages = [M.section_html(self.desk, '/p', 'administrateur')]
        self.demander()
        pages.append(M.section_html(self.desk, '/p', 'administrateur'))
        suivi = dict(self.desk.settings(I.CLE_TRAVAIL), etat='echec', erreur='empreinte_moteur_differente')
        self.desk.setting(I.CLE_TRAVAIL, suivi)
        self.desk.db.execute("UPDATE jobs SET status='failed' WHERE kind=?", (I.JOB,))
        self.desk.db.commit()
        pages.append(M.section_html(self.desk, '/p', 'administrateur'))
        with patch.object(I, '_espace_libre', return_value=1_000), patch('agent.selection_sources5697.local_strict', return_value=True):
            pages.append(M.section_html(self.desk, '/p', 'administrateur'))
        self.desk.c['moteur56118_version'] = 'serveur'
        pages.append(M.section_html(self.desk, '/p', 'administrateur'))
        pages.append(I.carte_guide(self.desk, {}, '/p', admin=True))
        self.desk.c['moteur56118_version'] = 'poste'
        pages.append(I.carte_guide(self.desk, {}, '/p', admin=True))
        for lang in ('en', 'de', 'es'):
            table = E.dictionary(lang)
            for page in pages:
                self.assertEqual(reste_francais(visibles(E.translate_html(page, lang))), [], lang)
            for texte in list(I.MESSAGES.values()) + list(I.ETAPES.values()) + list(P.ETATS.values()) + [
                    'Téléchargement : 42 % (2,40 Go sur 5,71 Go).', 'Installation du moteur local mise en file (5,71 Go à télécharger) : vous pouvez continuer à travailler.',
                    'llama-server est déjà en marche.', 'Moteur local désinstallé ; les modèles téléchargés sont gardés.']:
                self.assertIsNotNone(E.phrase(texte, table), (lang, texte))
        self.assertEqual(E.translate_html(pages[0], 'fr'), pages[0])


if __name__ == '__main__':
    unittest.main()
