"""5.6.124, lot 6 : Speakr installé par boutons (Paramètres › Réunions) et utilisé par la page « Réunions ».

Lanceur root exercé sur une machine simulée (faux ``docker``, ``systemctl``, ``ss``, ``nvidia-smi`` ; aucune commande réelle, rien de
téléchargé, jamais root) ; interface : liste fermée, récapitulatif exigé, « Bientôt disponible » tant que non qualifié, jeton Hugging Face et
clé d'API au coffre et jamais rendus ; page « Réunions » : Speakr simulé sur la BOUCLE LOCALE (serveur HTTP de l'essai, 127.0.0.1), repli sur
la transcription locale, intervenants renommés et gardés, adresse non locale refusée. Aucun réseau. Données fictives (DURAND, DOS-001,
example.test, jetons fictifs).
"""
import importlib.util
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from agent import reunions56113 as R, speakr56124 as SK, speakr_serveur56124 as SS
from agent.common import Stop
from test_v56109_historique import ADMIN, DURAND, PREFIX
from test_v56113_reunions import Commun

ROOT = Path(__file__).resolve().parents[1]
CLE_FICTIVE = 'cle-fictive-speakr-0123456789abcdef'
JETON_HF = 'hf_' + 'Fictif0123456789abcdefXYZ' + 'q' * 9


def racine_lanceur():
    spec = importlib.util.spec_from_file_location('configure_speakr_essai', str(ROOT / 'configure-speakr-serveur.py'))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


# ================================================================================================ lanceur root (machine simulée)
class Machine:
    def __init__(self, gpu=False):
        self.appels = []
        self.ecoute = []
        self.gpu = gpu
        self.R = racine_lanceur()

    def executer(self, args):
        self.appels.append(args)
        if args[:2] == ['docker', 'version']:
            return 0, '27.0.0'
        if args[:1] == ['nvidia-smi']:
            return (0, 'Carte fictive RTX\n') if self.gpu else (127, '')
        if args[:2] == ['docker', 'info']:
            return 0, '{"nvidia":{},"runc":{}}' if self.gpu else '{"runc":{}}'
        if args[:2] == ['ss', '-Hltn']:
            return 0, '\n'.join('LISTEN 0 128 %s:%d 0.0.0.0:*' % (a, p) for a, p in self.ecoute)
        if args[:3] == ['docker', 'image', 'inspect']:
            ref = args[-1]
            emp = self.R.EMPREINTE_SPEAKR if 'speakr:' in ref else self.R.EMPREINTE_ASR
            return 0, json.dumps([ref.split(':')[0] + '@sha256:' + emp])
        if args[:3] == ['docker', 'network', 'inspect']:
            return 1, ''
        if args[:2] == ['systemctl', 'enable']:
            self.ecoute.append(('127.0.0.1', 8760))
        return 0, ''


class Lanceur(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.m = Machine()
        self.R = self.m.R
        self.cles = []
        self.systeme = self.R.Systeme(self.tmp, executer=self.m.executer, sonder=lambda port, chemin='/login': 200, attendre=lambda s: None,
                                      memoire=32 * 1024 ** 3, creer_cle=lambda port, courriel, mdp: self.cles.append((port, courriel)) or CLE_FICTIVE)

    def qualifie(self):
        p = patch.object(self.R, 'QUALIFIE', True)
        p.start()
        self.addCleanup(p.stop)

    def test_liste_fermee_et_parametres_types(self):
        R = self.R
        self.assertFalse(R.QUALIFIE)                       # non qualifié tant que l'essai réel n'est pas fait
        self.assertTrue(R.empreintes_relevees())
        for mauvaise in ({'action': 'executer'}, {'action': 'installer', 'empreinte_speakr': 'abc', 'empreinte_asr': 'a' * 64},
                         {'action': 'installer', 'empreinte_speakr': 'a' * 64}, {'action': 'preparer', 'modele_whisper': 'enorme'},
                         {'action': 'preparer', 'gpu': 'oui'}, {'action': 'configurer', 'adresse_ollama': 'http://host.docker.internal:11434'},
                         {'action': 'configurer', 'adresse_ollama': 'http://8.8.8.8:11434', 'modele_texte': 'mistral'},
                         {'action': 'configurer', 'adresse_ollama': 'http://127.0.0.1:11434', 'modele_texte': 'mistral'},
                         {'action': 'configurer', 'adresse_ollama': 'https://host.docker.internal:11434', 'modele_texte': 'mistral'},
                         {'action': 'configurer', 'adresse_ollama': 'http://host.docker.internal:11434/x', 'modele_texte': 'mistral'},
                         {'action': 'configurer', 'adresse_ollama': 'http://172.17.0.1:11434', 'modele_texte': 'a b'},
                         {'action': 'diarisation'}, 'pas un objet'):
            with self.assertRaises(R.Refus, msg=str(mauvaise)):
                R.valider_demande(mauvaise)
        d = R.valider_demande({'action': 'configurer', 'adresse_ollama': 'http://172.17.0.1:11434', 'modele_texte': 'qwen2.5:7b',
                               'commande': 'rm -rf /', 'jeton_hf': JETON_HF})
        self.assertEqual(d['adresse_ollama'], 'http://172.17.0.1:11434')
        self.assertNotIn('commande', d)
        self.assertNotIn('jeton_hf', d)                    # aucun secret ne voyage dans la demande
        self.assertEqual(R.valider_demande({'action': 'diarisation', 'activer': True})['activer'], True)

    def test_non_qualifie_refuse_tout(self):
        for action in self.R.ACTIONS:
            with self.assertRaisesRegex(self.R.Refus, 'speakr_non_qualifie'):
                self.R.traiter(self.systeme, {'action': action}, {}, lambda t: None, lambda: False)
        self.assertEqual(self.m.appels, [])

    def test_unites_boucle_locale_et_transcription_sans_port(self):
        unite = self.R.contenu_unite(8760)
        self.assertIn('--publish 127.0.0.1:8760:8899', unite)
        self.assertIn('--pull never', unite)
        self.assertIn('learnedmachine/speakr:0.12.5-lite@sha256:' + self.R.EMPREINTE_SPEAKR, unite)
        asr = self.R.contenu_unite_asr(False)
        self.assertNotIn('--publish', asr)
        self.assertNotIn('--gpus', asr)
        self.assertIn('--network axiorhub-speakr', asr)
        self.assertIn('--gpus all', self.R.contenu_unite_asr(True))
        env = self.R.contenu_env_speakr('a' * 64, 'M' * 32)
        self.assertIn('TEXT_MODEL_BASE_URL=http://127.0.0.1:9/v1', env)       # avant « Configurer » : rien ne peut partir
        self.assertIn('ASR_BASE_URL=http://axiorhub-speakr-asr:9000', env)
        self.assertIn('ALLOW_REGISTRATION=false', env)
        self.assertNotIn('TRANSCRIPTION_API_KEY', env)
        with self.assertRaises(self.R.Refus):
            self.R.contenu_env_asr(False, 'medium', 'pas-un-jeton')

    def test_parcours_complet_sur_machine_simulee(self):
        self.qualifie()
        etapes = []
        prive = self.R.traiter(self.systeme, {'action': 'preparer'}, {}, etapes.append, lambda: False)
        recap = prive['recapitulatif']
        self.assertEqual((recap['port'], recap['gpu'], recap['modele_whisper']), (8760, False, 'medium'))
        self.assertEqual((recap['empreinte_speakr'], recap['empreinte_asr']), (self.R.EMPREINTE_SPEAKR, self.R.EMPREINTE_ASR))
        self.assertFalse(any(a[:2] == ['docker', 'pull'] for a in self.m.appels))            # préparer : rien n'est téléchargé
        with self.assertRaisesRegex(self.R.Refus, 'empreinte_differente'):
            self.R.traiter(self.systeme, {'action': 'installer', 'empreinte_speakr': 'f' * 64, 'empreinte_asr': recap['empreinte_asr']},
                           prive, etapes.append, lambda: False)
        with self.assertRaisesRegex(self.R.Refus, 'recapitulatif_requis'):
            self.R.traiter(self.systeme, {'action': 'installer', 'empreinte_speakr': recap['empreinte_speakr'], 'empreinte_asr': recap['empreinte_asr']},
                           {}, etapes.append, lambda: False)
        prive = self.R.traiter(self.systeme, {'action': 'installer', 'empreinte_speakr': recap['empreinte_speakr'],
                                              'empreinte_asr': recap['empreinte_asr']}, prive, etapes.append, lambda: False)
        self.assertTrue(prive['installe'])
        self.assertEqual(sum(1 for a in self.m.appels if a[:2] == ['docker', 'pull']), 2)
        self.assertIn(['docker', 'network', 'create', '--driver', 'bridge', 'axiorhub-speakr'], self.m.appels)
        env = (self.tmp / 'etc/axiorhub-mail-agent/speakr.env').read_text(encoding='utf-8')
        public = json.dumps(self.R.etat_public(self.systeme, prive, {'etapes': etapes}), ensure_ascii=False)
        mdp = [x for x in env.splitlines() if x.startswith('ADMIN_PASSWORD=')][0].split('=', 1)[1]
        for secret in (mdp, [x for x in env.splitlines() if x.startswith('SECRET_KEY=')][0].split('=', 1)[1]):
            self.assertNotIn(secret, public)
        livre = []
        prive = self.R.traiter(self.systeme, {'action': 'configurer', 'adresse_ollama': 'http://host.docker.internal:11434', 'modele_texte': 'mistral'},
                               prive, etapes.append, lambda: False, livrer=livre.append)
        env = (self.tmp / 'etc/axiorhub-mail-agent/speakr.env').read_text(encoding='utf-8')
        self.assertIn('TEXT_MODEL_BASE_URL=http://host.docker.internal:11434/v1', env)
        self.assertIn('ADMIN_PASSWORD=' + mdp, env)                                      # même compte : mot de passe gardé
        self.assertEqual(livre[0]['cle'], CLE_FICTIVE)
        self.assertEqual(self.cles, [(8760, self.R.COURRIEL_SPEAKR)])
        self.assertTrue(prive['configure'])
        self.assertNotIn(CLE_FICTIVE, json.dumps(self.R.etat_public(self.systeme, prive, {'etapes': etapes})))
        with self.assertRaisesRegex(self.R.Refus, 'jeton_hf_absent'):
            self.R.traiter(self.systeme, {'action': 'diarisation', 'activer': True}, prive, etapes.append, lambda: False)
        prive = self.R.traiter(self.systeme, {'action': 'diarisation', 'activer': True}, prive, etapes.append, lambda: False, jeton_hf=JETON_HF)
        asr = (self.tmp / 'etc/axiorhub-mail-agent/speakr-asr.env').read_text(encoding='utf-8')
        self.assertIn('HF_TOKEN=' + JETON_HF, asr)
        self.assertIn('DEVICE=cpu', asr)
        self.assertNotIn(JETON_HF, json.dumps(self.R.etat_public(self.systeme, prive, {'etapes': etapes})))
        self.assertNotIn(JETON_HF, ' '.join(etapes))
        prive = self.R.traiter(self.systeme, {'action': 'diarisation', 'activer': False}, prive, etapes.append, lambda: False)
        self.assertNotIn('HF_TOKEN', (self.tmp / 'etc/axiorhub-mail-agent/speakr-asr.env').read_text(encoding='utf-8'))
        prive = self.R.traiter(self.systeme, {'action': 'desinstaller'}, prive, etapes.append, lambda: False)
        self.assertFalse(any(a[:2] == ['rm', '-rf'] for a in self.m.appels))                  # données gardées par défaut
        self.assertIn('desinstalle_le', prive)

    def test_carte_graphique_absente(self):
        self.qualifie()
        prive = self.R.traiter(self.systeme, {'action': 'preparer', 'gpu': True}, {}, lambda t: None, lambda: False)
        self.assertFalse(prive['recapitulatif']['gpu'])                                      # demandée mais absente : processeur
        recap = prive['recapitulatif']
        with self.assertRaisesRegex(self.R.Refus, 'carte_graphique_absente'):
            self.R.installer(self.systeme, prive, {'action': 'installer', 'empreinte_speakr': recap['empreinte_speakr'],
                                                   'empreinte_asr': recap['empreinte_asr'], 'gpu': True}, lambda t: None, lambda: False)
        m = Machine(gpu=True)
        s = self.R.Systeme(self.tmp, executer=m.executer, memoire=None)
        self.assertTrue(self.R.preparer(s, {}, {'gpu': True}, lambda t: None, lambda: False)['recapitulatif']['gpu'])

    def test_empreinte_a_relever_bloque(self):
        self.qualifie()
        with patch.object(self.R, 'EMPREINTE_ASR', 'à relever'):
            prive = self.R.traiter(self.systeme, {'action': 'preparer'}, {}, lambda t: None, lambda: False)
            self.assertEqual(prive['recapitulatif']['empreinte_asr'], '')
            with self.assertRaisesRegex(self.R.Refus, 'empreinte_a_relever'):
                self.R.installer(self.systeme, prive, {'action': 'installer', 'empreinte_speakr': 'a' * 64, 'empreinte_asr': 'a' * 64},
                                 lambda t: None, lambda: False)

    def test_appliquer_demande_a_blanc(self):
        dossier = self.tmp / 'demandes'
        dossier.mkdir()
        (dossier / 'demande.json').write_text(json.dumps({'action': 'preparer', 'id': 'essai01', 'par': 'cabinet'}), encoding='utf-8')
        r = self.R.appliquer_demande(dossier, self.systeme, verrou_chemin=self.tmp / 'absent' / 'verrou')
        self.assertEqual((r['etat'], r['motif']), ('refusee', 'speakr_non_qualifie'))
        self.assertFalse((dossier / 'demande.json').exists())
        self.qualifie()
        (dossier / 'demande.json').write_text(json.dumps({'action': 'preparer', 'id': 'essai02', 'par': 'cabinet'}), encoding='utf-8')
        (dossier / self.R.REFERENCE_HF).write_text(json.dumps({'chemin': '/ailleurs/jeton.secret'}), encoding='utf-8')
        r = self.R.appliquer_demande(dossier, self.systeme, verrou_chemin=self.tmp / 'absent' / 'verrou')
        self.assertEqual(r['etat'], 'reussie')
        etat = json.loads((dossier / 'etat.json').read_text(encoding='utf-8'))
        self.assertEqual(etat['recapitulatif']['port'], 8760)
        self.assertFalse(etat['qualifie'] is None)
        self.assertFalse((dossier / self.R.REFERENCE_HF).exists())                            # référence au coffre retirée après chaque demande
        self.assertEqual(self.R.jeton_hf_du_coffre(dossier, self.tmp), '')                    # hors du dossier d'état ou absent : aucun jeton

    def test_pilotage_installe_par_la_mise_a_jour(self):
        appels = []
        systemd, lanceurs, dossier = self.tmp / 'systemd', self.tmp / 'lanceurs', self.tmp / 'demandes'
        systemd.mkdir()
        out = self.R.installer_pilotage(source=ROOT, lanceurs=lanceurs, systemd=systemd, dossier=dossier, executer=appels.append, sortie=lambda *a: None)
        self.assertTrue((lanceurs / 'configure-speakr-serveur.py').is_file())
        self.assertIn(['systemctl', 'enable', '--now', 'axiorhub-speakr-demande.path'], appels)
        self.assertIn('/usr/local/lib/axiorhub-mail-agent/configure-speakr-serveur.py --appliquer-demande',
                      (systemd / 'axiorhub-speakr-demande.service').read_text(encoding='utf-8'))
        self.assertIn('PathExists=/var/lib/axiorhub-mail-agent/speakr-serveur/demande.json',
                      (systemd / 'axiorhub-speakr-demande.path').read_text(encoding='utf-8'))
        self.assertTrue(out['active'])


# ================================================================================================ faux Speakr (boucle locale de l'essai)
class FauxSpeakr:
    """Speakr simulé sur 127.0.0.1 : envoi multipart, état (deux relectures avant la fin), transcription à deux intervenants, suppression."""

    def __init__(self, cle=CLE_FICTIVE, segments=None, statuts=('PROCESSING', 'COMPLETED')):
        self.cle, self.recus, self.supprimes, self.entetes = cle, [], [], []
        self.statuts = list(statuts)
        self.segments = segments if segments is not None else [
            {'speaker_label': 'SPEAKER_00', 'speaker': 'SPEAKER_00', 'start_time': 0.5, 'end_time': 1.5, 'text': 'Bonjour, point sur le bail ZORVAL.'},
            {'speaker_label': 'SPEAKER_01', 'speaker': 'SPEAKER_01', 'start_time': 1.6, 'end_time': 2.5, 'text': 'Le bailleur répondra avant le 20.'},
            {'speaker_label': 'SPEAKER_00', 'speaker': 'SPEAKER_00', 'start_time': 2.6, 'end_time': 3.5, 'text': 'Nous préparons la mise en demeure.'}]
        faux = self

        class Gestion(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _repondre(self, code, data):
                corps = json.dumps(data).encode()
                self.send_response(code)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(corps)))
                self.end_headers()
                self.wfile.write(corps)

            def _autorise(self):
                faux.entetes.append(dict(self.headers))
                if self.headers.get('Authorization') != 'Bearer ' + faux.cle:
                    self._repondre(401, {'error': 'unauthorized'})
                    return False
                return True

            def do_GET(self):
                if not self._autorise():
                    return
                if self.path == '/api/v1/capabilities':
                    return self._repondre(200, {'speakr_version': '0.12.5', 'api_version': 'v1'})
                if self.path.endswith('/status'):
                    st = faux.statuts.pop(0) if len(faux.statuts) > 1 else faux.statuts[0]
                    return self._repondre(200, {'id': 41, 'status': st, 'progress': 50})
                if '/transcript' in self.path:
                    return self._repondre(200, {'format': 'json', 'kind': 'segments', 'segments': faux.segments})
                self._repondre(404, {'error': 'not_found'})

            def do_POST(self):
                if not self._autorise():
                    return
                n = int(self.headers.get('Content-Length') or 0)
                corps = self.rfile.read(n)
                if self.path != '/api/v1/recordings/upload' or 'multipart/form-data; boundary=' not in self.headers.get('Content-Type', ''):
                    return self._repondre(400, {'error': 'bad_request'})
                faux.recus.append(corps)
                self._repondre(202, {'id': 41, 'title': 'x', 'status': 'PENDING'})

            def do_DELETE(self):
                if not self._autorise():
                    return
                faux.supprimes.append(self.path)
                self._repondre(200, {'success': True})

        self.serveur = ThreadingHTTPServer(('127.0.0.1', 0), Gestion)
        self.port = self.serveur.server_address[1]
        self.fil = threading.Thread(target=self.serveur.serve_forever, daemon=True)
        self.fil.start()

    @property
    def adresse(self):
        return 'http://127.0.0.1:%d' % self.port

    def arreter(self):
        if self.fil is not None:
            self.serveur.shutdown()
            self.serveur.server_close()
            self.fil = None


# ================================================================================================ interface et page « Réunions »
class Interface(Commun):
    def setUp(self):
        super().setUp()
        self.d.c['speakr56124_installation'] = 'paquet'

    def qualifie(self):
        p = patch.object(SS.racine(), 'QUALIFIE', True)
        p.start()
        self.addCleanup(p.stop)
        SS.dossier(self.d).mkdir(exist_ok=True)

    def etat(self, **valeurs):
        SS.dossier(self.d).mkdir(exist_ok=True)
        (SS.dossier(self.d) / 'etat.json').write_text(json.dumps(valeurs), encoding='utf-8')

    def faux(self, **kw):
        f = FauxSpeakr(**kw)
        self.addCleanup(f.arreter)
        return f

    def speakr_configure(self, **kw):
        f = self.faux(**kw)
        self.etat(installe=True, configure=True, adresse=f.adresse, service='actif')
        SK.ranger_secret(self.d, SK.CLE_API, CLE_FICTIVE)
        return f

    def admin(self, route, data, qui=ADMIN):
        return self.post(route, data, qui=qui)

    # ------------------------------------------------------------------------ installation par boutons
    def test_bientot_disponible_sans_bouton(self):
        html = SS.section_html(self.d)
        self.assertIn('Bientôt disponible', html)
        self.assertIn('data-sk124-installation="bientot"', html)
        self.assertNotIn('<form', html)
        self.assertNotIn('<button', html)
        with self.assertRaisesRegex(Stop, 'speakr_non_qualifie'):
            SS.demander(self.d, ADMIN[0], {'action': 'preparer'})
        out = self.admin('speakr/demander', {'action': 'preparer'})
        self.assertEqual((out['status'], out['json']['error']), ('422 Unprocessable Entity', 'speakr_non_qualifie'))
        out = self.post('speakr/demander', {'action': 'preparer'}, qui=DURAND)
        self.assertEqual((out['status'], out['json']['error']), ('403 Forbidden', 'role_insuffisant'))
        out = self.admin('speakr/inconnue', {})
        self.assertEqual(out['status'], '403 Forbidden')
        self.assertFalse(R.allowed('avocat', 'POST', R.PREFIXE + 'speakr/demander'))
        self.assertTrue(R.allowed('administrateur', 'POST', R.PREFIXE + 'speakr/demander'))

    def test_demandes_validees_et_recapitulatif_exige(self):
        self.qualifie()
        self.d.c['speakr56124_installation'] = 'poste'
        self.assertIn('Windows ou macOS', SS.section_html(self.d))
        self.d.c['speakr56124_installation'] = 'paquet'
        out = self.admin('speakr/demander', {'action': 'preparer', 'gpu': 'on', 'modele_whisper': 'small', 'commande': 'rm'})
        self.assertEqual(out['status'], '200 OK', out['json'])
        demande = json.loads((SS.dossier(self.d) / 'demande.json').read_text(encoding='utf-8'))
        self.assertEqual((demande['action'], demande['gpu'], demande['modele_whisper']), ('preparer', True, 'small'))
        self.assertNotIn('commande', demande)
        self.assertEqual(self.admin('speakr/demander', {'action': 'preparer'})['json']['error'], 'demande_en_cours')
        (SS.dossier(self.d) / 'demande.json').unlink()
        R2 = SS.racine()
        emp = {'empreinte_speakr': R2.EMPREINTE_SPEAKR, 'empreinte_asr': R2.EMPREINTE_ASR}
        self.assertEqual(self.admin('speakr/demander', dict(emp, action='installer'))['json']['error'], 'recapitulatif_requis')
        self.assertEqual(self.admin('speakr/demander', {'action': 'executer'})['json']['error'], 'action_inconnue')
        self.assertEqual(self.admin('speakr/demander', {'action': 'installer', 'empreinte_speakr': 'x'})['json']['error'], 'valeur_invalide')
        self.assertEqual(self.admin('speakr/demander', {'action': 'desinstaller'})['json']['error'], 'confirmation_requise')
        self.assertEqual(self.admin('speakr/demander', {'action': 'desinstaller', 'confirmer': True, 'supprimer_donnees': True})['json']['error'],
                         'confirmation_donnees_requise')
        self.etat(recapitulatif=dict(emp, version=R2.VERSION_SPEAKR, empreinte_speakr='e' * 64, port=8760, adresse='http://127.0.0.1:8760'))
        self.assertEqual(self.admin('speakr/demander', dict(emp, action='installer'))['json']['error'], 'recapitulatif_perime')
        self.etat(recapitulatif=dict(emp, version=R2.VERSION_SPEAKR, port=8760, adresse='http://127.0.0.1:8760', modele_whisper='medium',
                                     releve=R2.RELEVE, taille_estimee=R2.TAILLE_ESTIMEE, sorties=['registry-1.docker.io']))
        html = SS.section_html(self.d)
        for texte in ('Préparer l’installation', 'Récapitulatif (rien n’a encore été installé)', R2.EMPREINTE_ASR, 'data-api="m56113/reunions/speakr/demander"'):
            self.assertIn(texte, html)
        with patch.object(SS, 'sortie_permise', return_value=(False, 'telechargement_local_strict')):
            self.assertEqual(self.admin('speakr/demander', dict(emp, action='installer'))['json']['error'], 'telechargement_local_strict')
        self.assertFalse((SS.dossier(self.d) / 'demande.json').exists())
        with patch.object(SS, 'sortie_permise', return_value=(True, '')):
            out = self.admin('speakr/demander', dict(emp, action='installer'))
        self.assertEqual(out['status'], '200 OK', out['json'])

    def test_cle_api_et_jeton_hf_au_coffre_jamais_rendus(self):
        self.qualifie()
        f = self.faux()
        self.etat(installe=True, configure=True, adresse=f.adresse, service='actif', gpu=False)
        (SS.dossier(self.d) / SS.racine().LIVRAISON).write_text(json.dumps({'cle': CLE_FICTIVE, 'adresse': f.adresse}), encoding='utf-8')
        out = self.admin('speakr/relier', {})
        self.assertEqual(out['status'], '200 OK', out['json'])
        self.assertIn('Speakr relié', out['json']['message'])
        self.assertNotIn(CLE_FICTIVE, out['body'])
        self.assertFalse((SS.dossier(self.d) / SS.racine().LIVRAISON).exists())              # remise effacée
        coffre = SK.chemin_coffre(self.d, SK.CLE_API)
        self.assertTrue(coffre.is_file())
        self.assertNotIn(CLE_FICTIVE, coffre.read_text(encoding='utf-8'))                   # chiffrée au coffre
        self.assertEqual(SK.configuration(self.d)['cle'], CLE_FICTIVE)
        html = SS.section_html(self.d)
        self.assertNotIn(CLE_FICTIVE, html)
        self.assertIn('au coffre (jamais affichée)', html)
        self.assertIn('Lancer l’essai fictif', html)
        # diarisation : conditions acceptées par l'avocat lui-même, jeton au coffre, seul le chemin est déposé
        self.assertEqual(self.admin('speakr/diarisation', {'jeton_hf': JETON_HF})['json']['error'], 'licence_hf_requise')
        self.assertEqual(self.admin('speakr/diarisation', {'licence_acceptee': True, 'jeton_hf': 'pas-un-jeton'})['json']['error'], 'jeton_hf_invalide')
        self.assertEqual(self.admin('speakr/diarisation', {'licence_acceptee': True})['json']['error'], 'jeton_hf_absent')
        with patch.object(SS, 'sortie_permise', return_value=(True, '')):
            out = self.admin('speakr/diarisation', {'licence_acceptee': 'on', 'jeton_hf': JETON_HF, 'activer': 'true'})
        self.assertEqual(out['status'], '200 OK', out['json'])
        self.assertIn('lente', out['json']['message'])                                      # sans carte graphique : dit
        self.assertNotIn(JETON_HF, out['body'])
        hf = SK.chemin_coffre(self.d, SK.JETON_HF)
        self.assertNotIn(JETON_HF, hf.read_text(encoding='utf-8'))
        ref = json.loads((SS.dossier(self.d) / SS.racine().REFERENCE_HF).read_text(encoding='utf-8'))
        self.assertEqual(ref, {'chemin': str(hf)})
        demande = (SS.dossier(self.d) / 'demande.json').read_text(encoding='utf-8')
        self.assertNotIn(JETON_HF, demande)
        self.assertEqual(json.loads(demande)['action'], 'diarisation')
        self.assertNotIn(JETON_HF, SS.section_html(self.d))
        journal = ' '.join(str(tuple(x)) for x in self.d.db.execute('SELECT * FROM audit').fetchall())
        self.assertIn('speakr56124_jeton_hf', journal)
        for secret in (JETON_HF, CLE_FICTIVE):
            self.assertNotIn(secret, journal)

    def test_essai_sur_enregistrement_fictif(self):
        f = self.speakr_configure(statuts=('PROCESSING', 'COMPLETED'))
        out = self.admin('speakr/essai', {})
        self.assertEqual(out['status'], '200 OK', out['json'])
        self.assertTrue(f.recus[0].count(b'RIFF') == 1 and b'Essai' not in f.recus[0])      # WAV fictif, titre neutre
        self.assertIn('en cours', self.admin('speakr/essai-resultat', {})['json']['message'])
        out = self.admin('speakr/essai-resultat', {})
        self.assertIn('Essai réussi', out['json']['message'])
        self.assertIn('2 intervenant(s)', out['json']['message'])
        self.assertEqual(len(f.supprimes), 1)                                                # copie de l'essai retirée de Speakr
        self.assertEqual(self.admin('speakr/essai-resultat', {})['json']['error'], 'speakr_aucun_essai')

    # ------------------------------------------------------------------------ page « Réunions »
    def test_reunion_transcrite_par_speakr_intervenants_renommes(self):
        f = self.speakr_configure()
        self.assertIn('data-r113-moteur="speakr"', R.page_html(self.d, self.auth, PREFIX, {'HTTP_X_AXIORHUB_ROLE': 'avocat', 'HTTP_X_AXIORHUB_USER': DURAND[0]}, {}))
        rid = self.reunion()
        self.morceau(rid, 0)
        self.morceau(rid, 1)
        self.terminer(rid, 2)
        attentes = []
        with patch('agent.dictee56110.audio_actif', return_value=False):                    # Speakr ne dépend pas de la dictée du poste
            out = R.transcrire(self.d, {'reunion': rid}, dicter=self.fail_dicter, attendre=attentes.append)
        self.assertTrue(out['speakr'])
        self.assertEqual(attentes, [R.SPEAKR_ATTENTE_S])                                     # une relecture avant la fin
        self.assertEqual(len(f.recus), 1)
        corps = f.recus[0]
        self.assertIn(b'name="idempotency_key"', corps)
        self.assertIn(b'R\xc3\xa9union AxiorHub ' + rid[:12].encode(), corps)
        self.assertNotIn(b'Rendez-vous DURAND', corps)                                       # titre neutre : pas le titre de la réunion
        self.assertEqual(corps.count(b'RIFF'), 1)                                            # un seul enregistrement, morceaux bout à bout
        self.assertTrue(all(h.get('Authorization') == 'Bearer ' + CLE_FICTIVE for h in f.entetes))
        self.assertEqual(f.supprimes, ['/api/v1/recordings/41'])                             # copie retirée de Speakr
        r = self.get('reunion', {'id': rid})['json']['reunion']
        self.assertEqual(r['etat'], 'resume')
        self.assertTrue(r['speakr'])
        self.assertEqual([(x['etiquette'], x['nom'], x['prises']) for x in r['intervenants']],
                         [('SPEAKER_00', 'Intervenant 1', 2), ('SPEAKER_01', 'Intervenant 2', 1)])
        self.assertEqual(r['transcription'][1]['texte'], 'Intervenant 2 : Le bailleur répondra avant le 20.')
        self.assertEqual(r['transcription'][2]['debut_ms'], 60000 + 600)                     # replacé sur l'horloge de la réunion (2e morceau)
        appels = self.resumer(rid)
        self.assertIn('Intervenant 1 : Bonjour, point sur le bail ZORVAL.', appels[0][1]['transcription_et_notes'])
        out = self.post('intervenants', {'id': rid, 'revision': self.rev(rid), 'noms': {'SPEAKER_00': 'Me DURAND', 'SPEAKER_01': ''}, 'cle': self.cle()})
        self.assertEqual(out['status'], '200 OK', out['json'])
        self.assertEqual(out['json']['intervenants'], [{'etiquette': 'SPEAKER_00', 'nom': 'Me DURAND'}, {'etiquette': 'SPEAKER_01', 'nom': 'Intervenant 2'}])
        self.assertEqual(json.loads(self.d.db.execute('SELECT intervenants FROM reunions56113 WHERE id=?', (rid,)).fetchone()[0]), {'SPEAKER_00': 'Me DURAND'})
        r = self.get('reunion', {'id': rid})['json']['reunion']
        self.assertEqual(r['transcription'][0]['texte'], 'Me DURAND : Bonjour, point sur le bail ZORVAL.')
        self.assertIn('Me DURAND : Nous préparons', R.texte_reunion(self.d, rid))
        for mauvais in ({'SPEAKER_09': 'X'}, {'SPEAKER_00': 'A' * 81}, {'SPEAKER_00': 'Ligne\ncachée'}, {}, 'texte'):
            out = self.post('intervenants', {'id': rid, 'revision': self.rev(rid), 'noms': mauvais, 'cle': self.cle()})
            self.assertEqual(out['json'].get('error'), 'intervenant_invalide', mauvais)
        self.assertEqual(self.post('intervenants', {'id': rid, 'revision': 1, 'noms': {'SPEAKER_00': 'Y'}, 'cle': self.cle()})['status'], '409 Conflict')
        self.assertEqual(self.post('intervenants', {'id': rid, 'revision': self.rev(rid), 'noms': {'SPEAKER_00': 'Y'}, 'cle': self.cle()}, qui=ADMIN)['status'],
                         '404 Not Found')                                                    # réunion d'une autre personne : 404 neutre
        out = self.post('valider', {'id': rid, 'revision': self.rev(rid), 'compte_rendu': {'resume': 'Point sur le bail ZORVAL.'}, 'cle': self.cle()})
        self.assertEqual(out['status'], '200 OK', out['json'])
        ligne = dict(self.d.db.execute('SELECT * FROM reunions56113 WHERE id=?', (rid,)).fetchone())
        doc = R.lignes_document(self.d, ligne)
        self.assertIn('Transcription automatique avec intervenants identifiés (à vérifier)', doc)
        self.assertIn('[01:00] Me DURAND : Nous préparons la mise en demeure.', doc)
        self.assertNotIn('IA', ' '.join(doc).replace('ZORVAL', ''))

    def fail_dicter(self, *a, **k):
        raise AssertionError('la transcription locale ne doit pas servir quand Speakr est configuré')

    def test_repli_sur_la_transcription_locale(self):
        rid = self.reunion()                                                                 # aucun Speakr : transcription locale inchangée
        self.morceau(rid, 0)
        self.terminer(rid, 1)
        self.transcrire(rid)
        r = self.get('reunion', {'id': rid})['json']['reunion']
        self.assertEqual((r['etat'], r['speakr'], r.get('intervenants')), ('resume', False, None))
        self.assertEqual(r['transcription'][0]['texte'], 'Phrase 1 de la réunion.')
        page = R.page_html(self.d, self.auth, PREFIX, {'HTTP_X_AXIORHUB_ROLE': 'avocat', 'HTTP_X_AXIORHUB_USER': DURAND[0]}, {})
        self.assertIn('Les intervenants ne sont pas identifiés', page)
        self.assertEqual(self.post('intervenants', {'id': rid, 'revision': self.rev(rid), 'noms': {'SPEAKER_00': 'X'}, 'cle': self.cle()})['json']['error'],
                         'intervenants_absents')
        f = self.speakr_configure()                                                          # Speakr configuré, mais déjà transcrite localement
        self.d.db.execute("UPDATE reunions56113 SET etat='transcription' WHERE id=?", (rid,))
        self.d.db.commit()
        self.transcrire(rid)
        self.assertEqual(f.recus, [])
        SK.chemin_coffre(self.d, SK.CLE_API).unlink()                                         # clé absente du coffre : pas de Speakr
        self.assertIsNone(SK.configuration(self.d))
        self.etat(installe=True, configure=False, adresse=f.adresse)
        SK.ranger_secret(self.d, SK.CLE_API, CLE_FICTIVE)
        self.assertIsNone(SK.configuration(self.d))                                          # installé mais pas configuré : pas de Speakr

    def test_adresse_non_locale_refusee(self):
        for adresse in ('http://192.168.1.10:8760', 'https://127.0.0.1:8760', 'http://127.0.0.1:8760/api', 'http://u:p' + chr(64) + '127.0.0.1:8760',
                        'http://speakr.example.test:8760', 'http://127.0.0.1', 'http://127.0.0.1:8760?x=1', 'ftp://127.0.0.1:21'):
            with self.assertRaisesRegex(Stop, 'speakr_adresse_non_locale', msg=adresse):
                SK.adresse_locale(adresse)
        self.assertEqual(SK.adresse_locale('http://127.0.0.1:8760/'), 'http://127.0.0.1:8760')
        appels = []
        with patch.object(SK, 'HTTP_FABRIQUE', lambda base: appels.append(base)):
            with self.assertRaisesRegex(Stop, 'speakr_adresse_non_locale'):
                SK.tester({'adresse': 'http://10.0.0.5:8760', 'cle': CLE_FICTIVE})
        self.assertEqual(appels, [])                                                          # refus avant toute connexion
        self.etat(installe=True, configure=True, adresse='http://10.0.0.5:8760')
        SK.ranger_secret(self.d, SK.CLE_API, CLE_FICTIVE)
        self.assertIsNone(SK.configuration(self.d))                                          # adresse non locale : transcription locale gardée
        rid = self.reunion()
        self.morceau(rid, 0)
        self.terminer(rid, 1)
        self.transcrire(rid)
        self.assertEqual(self.get('reunion', {'id': rid})['json']['reunion']['etat'], 'resume')

    def test_speakr_injoignable_envoi_garde_puis_reprise(self):
        f = self.speakr_configure(statuts=('PROCESSING',))
        rid = self.reunion()
        self.morceau(rid, 0)
        self.terminer(rid, 1)

        def couper(_s):
            f.arreter()
        with self.assertRaisesRegex(Stop, 'speakr_injoignable'):
            R.transcrire(self.d, {'reunion': rid}, attendre=couper)
        ligne = self.d.db.execute('SELECT speakr_id, erreur, etat FROM reunions56113 WHERE id=?', (rid,)).fetchone()
        self.assertEqual((ligne['speakr_id'], ligne['etat']), ('41', 'transcription'))       # envoi gardé : pas de second envoi à la reprise
        self.assertIn('Reprendre', ligne['erreur'])
        g = self.faux(statuts=('COMPLETED',))
        self.etat(installe=True, configure=True, adresse=g.adresse, service='actif')
        out = R.transcrire(self.d, {'reunion': rid}, attendre=lambda s: None)
        self.assertTrue(out['speakr'])
        self.assertEqual(g.recus, [])                                                         # aucun nouvel envoi
        self.assertEqual(g.supprimes, ['/api/v1/recordings/41'])


if __name__ == '__main__':
    unittest.main()
