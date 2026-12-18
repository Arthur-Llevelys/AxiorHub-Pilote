"""5.6.114 (lot L2 : B3, B4, B6, B9) : réglage de l'Open WebUI du cabinet.

- B3 : dictée d'Open WebUI plafonnée (``base`` par défaut, ``small`` au plus sans carte graphique) ; « Tester la dictée d'Open WebUI » (son
  synthétique, durée mesurée, message si trop lent ou en panne).
- B4 : outil « AxiorHub essentiel » (une quinzaine de fonctions) attaché par défaut, outil complet gardé ; sorties compactes (20 éléments,
  « N autres » et la suite, empreintes retirées, textes tronqués) ; 60 s par appel ; erreur 500 d'AxiorHub lisible avec sa référence.
- B6 : modèle de base choisi, « Imposer “AxiorHub Avocat” comme modèle par défaut » (décochée : le choix du cabinet est gardé).
- B9 : « Tester l'affichage » propose UNE règle avec toutes les adresses d'AxiorHub connues.

Services réels (``conversations56112``, ``openwebui_reglage56112``, ``openwebui_reglage56114``, routage ``web440.api``,
``standalone_auth.allowed``) ; Open WebUI est le faux de la 5.6.112 (formes de la 0.13.5) posé comme ``Client.TRANSPORT`` ; l'outil est
chargé tel qu'il est distribué, avec un faux ``urlopen``. Aucun réseau, aucun service réel ; données fictives (example.test).
"""
import email.message
import inspect
import io
import json
from pathlib import Path
import socket
import sys
import types
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from agent import conversations56112 as CV, openwebui_reglage56112 as R, openwebui_reglage56114 as R114, standalone_auth, web440
from agent.desk import Desk
from agent.vault567 import write
import test_agent as fx
from test_v56112_openwebui import FauxOpenWebUI

ROOT = Path(__file__).resolve().parent.parent
PREFIX = '/agent-courriel'
ORIGINE, JETON = 'https://cabinet.example.test', 'jeton-csrf-fictif'
ADMIN = ('cabinet', 'administrateur')
AVOCAT = ('durand@example.test', 'avocat')
ADMIN_CLE = 'cle-fictive-administrateur-0123'
JETON_OUTIL = 'jeton-outil-fictif-' + 'y' * 30
CLE_A = 'a' * 64
CLE_B = 'b' * 16 + 'c' * 48


def _reseau_interdit(*a, **k):
    raise AssertionError('appel réseau non simulé')


def setUpModule():
    global _p1, _p2
    _p1 = patch.object(socket.socket, 'connect', _reseau_interdit)
    _p2 = patch.object(socket, 'create_connection', _reseau_interdit)
    _p1.start()
    _p2.start()


def tearDownModule():
    _p1.stop()
    _p2.stop()


def outil(source=None):
    """Outil Open WebUI tel qu'il est distribué (ou la source donnée) ; pydantic simulé s'il n'est pas installé (recette Linux minimale)."""
    if 'pydantic' not in sys.modules:
        try:
            import pydantic  # noqa: F401
        except ImportError:
            fake = types.ModuleType('pydantic')
            fake.BaseModel = type('BaseModel', (), {})
            fake.Field = lambda default=None, **kw: default
            sys.modules['pydantic'] = fake
    module = types.ModuleType('outil_openwebui_56114')
    texte = source if source is not None else (ROOT / 'integrations' / 'openwebui' / 'axiorhub_tool.py').read_text(encoding='utf-8')
    exec(compile(texte, 'axiorhub_tool.py', 'exec'), module.__dict__)
    return module


def publiques(module):
    return sorted(n for n, f in vars(module.Tools).items() if callable(f) and not n.startswith('_') and n != 'Valves')


def description(module):
    """Ce qu'Open WebUI transmet au modèle pour chaque fonction : nom, description et paramètres (taille comparée)."""
    out = []
    for nom in publiques(module):
        f = getattr(module.Tools, nom)
        params = [p for p in inspect.signature(f).parameters if p not in ('self', '__user__', '__metadata__')]
        out.append({'name': nom, 'description': inspect.getdoc(f) or '', 'parameters': params})
    return json.dumps(out, ensure_ascii=False)


class Reponse:
    def __init__(self, data):
        self.brut = json.dumps(data).encode()

    def read(self):
        return self.brut

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FauxAxiorHub:
    """API d'AxiorHub vue par l'outil : réponses par chemin, ou une exception à lever."""

    def __init__(self, reponses):
        self.reponses, self.vus = reponses, []

    def __call__(self, req, timeout=None):
        chemin = req.full_url.split('/api/v1', 1)[1]
        self.vus.append((req.get_method(), chemin, timeout, json.loads(req.data) if req.data else None))
        for prefixe, rep in self.reponses.items():
            if chemin.startswith(prefixe):
                if isinstance(rep, BaseException):
                    raise rep
                return Reponse(rep(chemin) if callable(rep) else rep)
        raise HTTPError(req.full_url, 404, 'Not Found', email.message.Message(), io.BytesIO(b'{"error":"introuvable"}'))


# ================================================================================================ B4 : sorties compactes, délai, erreurs
class Sorties(unittest.TestCase):
    def setUp(self):
        self.m = outil()
        self.t = self.m.Tools()
        self.t.valves.AXIORHUB_API_TOKEN = JETON_OUTIL

    def appeler(self, reponses, fn, *a, **k):
        faux = FauxAxiorHub(reponses)
        with patch.object(self.m, 'urlopen', faux):
            return getattr(self.t, fn)(*a, **k), faux

    def test_courriels_a_traiter_compacts_cle_abregee_et_suite(self):
        items = [{'mail_key': '%064x' % i, 'state': 'needs_action', 'source_status': 'imap', 'source_reason': 'x' * 300, 'matter': 'DOS-001',
                  'subject': 'Relance DURAND n°%d ' % i + 'z' * 400, 'sender': 'martin@example.test', 'received': '2026-11-%02dT08:00:00+00:00' % (i % 28 + 1),
                  'updated': '2026-11-30T08:00:00', 'resolved': None} for i in range(1, 46)]
        out, faux = self.appeler({'/work-items': {'items': items}}, 'lister_les_courriels_a_traiter')
        self.assertEqual((out['total'], len(out['elements']), out['affiches']), (45, 20, '1 à 20'))
        premier = out['elements'][0]
        self.assertEqual(set(premier), {'cle', 'etat', 'dossier', 'objet', 'expediteur', 'recu'})
        self.assertEqual(len(premier['cle']), 16)
        self.assertLess(len(premier['objet']), 200)
        self.assertIn('lister_les_courriels_a_traiter(a_partir_de=20)', out['suite'])
        self.assertNotIn('%064x' % 1, json.dumps(out))                                      # aucune clé de 64 caractères rendue
        self.assertLess(len(json.dumps(out, ensure_ascii=False)), len(json.dumps({'items': items}, ensure_ascii=False)) / 5)
        suite, _ = self.appeler({'/work-items': {'items': items}}, 'lister_les_courriels_a_traiter', a_partir_de=40)
        self.assertEqual((len(suite['elements']), suite['affiches']), (5, '41 à 45'))
        self.assertNotIn('suite', suite)

    def test_cle_abregee_retrouvee_jamais_devinee(self):
        items = {'items': [{'mail_key': CLE_A}, {'mail_key': CLE_B}]}
        out, faux = self.appeler({'/work-items': items, '/supervision/drafts': {'id': 'demande-fictive', 'code': '123456'}},
                                 'preparer_un_brouillon_de_reponse', CLE_B[:16], 'Réponse courtoise')
        self.assertEqual(faux.vus[-1][3]['mail_key'], CLE_B)
        out, faux = self.appeler({'/work-items': items}, 'preparer_un_brouillon_de_reponse', 'dddddddddddddddd', 'x')
        self.assertIn('inconnue', out['error'])
        self.assertEqual([v[1] for v in faux.vus], ['/work-items?limit=200'])                # aucune demande créée
        out, faux = self.appeler({'/supervision/drafts': {'id': 'demande-fictive'}}, 'preparer_un_brouillon_de_reponse', CLE_A, 'x')
        self.assertEqual([v[1] for v in faux.vus], ['/supervision/drafts'])                  # clé complète : aucune recherche

    def test_listes_generiques_coupees_empreintes_retirees_textes_tronques(self):
        rep = {'results': [{'path': '/Dossiers/DOS-001/piece-%d.pdf' % i, 'sha256': 'f' * 64, 'excerpt': 'KERVILAC ' * 400} for i in range(30)],
               'content_hash': 'e' * 64, 'id': 'd' * 64}
        out, _ = self.appeler({'/search': rep}, 'rechercher_dans_le_cabinet', 'KERVILAC')
        self.assertEqual((len(out['results']), out['results_autres']), (20, 10))
        self.assertIn('10 autre(s)', out['suite'])
        self.assertNotIn('sha256', out['results'][0])
        self.assertNotIn('content_hash', out)
        self.assertEqual(out['id'], 'd' * 64)                                                 # identifiant utile gardé
        self.assertIn('[tronqué', out['results'][0]['excerpt'])
        # registre des pièces : les empreintes sont l'objet même de la fonction, gardées
        out, _ = self.appeler({'/matters/DOS-001/exhibits': {'exhibits': [{'name': 'Pièce 1', 'sha256': 'f' * 64}]}},
                              'consulter_le_registre_des_pieces', 'DOS-001')
        self.assertEqual(out['exhibits'][0]['sha256'], 'f' * 64)

    def test_erreur_500_lisible_avec_reference(self):
        corps = io.BytesIO(json.dumps({'error': 'interface_indisponible', 'message': 'Erreur interne du service.', 'reference': 'ERR-7F3A'}).encode())
        erreur = HTTPError('https://cabinet.example.test/api/v1/dashboard', 500, 'Internal Server Error', email.message.Message(), corps)
        out, _ = self.appeler({'/dashboard': erreur}, 'afficher_le_tableau_de_bord')
        self.assertEqual(out['status'], 500)
        self.assertIn('erreur interne (500)', out['error'])
        self.assertIn('référence ERR-7F3A', out['error'])
        self.assertEqual(out['reference'], 'ERR-7F3A')
        sans = HTTPError('https://cabinet.example.test/api/v1/dashboard', 502, 'Bad Gateway', email.message.Message(), io.BytesIO(b'<html>'))
        out, _ = self.appeler({'/dashboard': sans}, 'afficher_le_tableau_de_bord')
        self.assertIn('erreur interne (502)', out['error'])
        self.assertNotIn('reference', out)
        refus = HTTPError('https://cabinet.example.test/api/v1/dashboard', 403, 'Forbidden', email.message.Message(), io.BytesIO(b'{"error":"acces_refuse"}'))
        out, _ = self.appeler({'/dashboard': refus}, 'afficher_le_tableau_de_bord')
        self.assertEqual((out['error'], out['details']), ('AxiorHub a refusé la demande', 'acces_refuse'))   # forme 5.6.113 gardée

    def test_delai_de_60_s_par_appel(self):
        out, faux = self.appeler({'/dashboard': TimeoutError('timed out')}, 'afficher_le_tableau_de_bord')
        self.assertTrue(out['delai_depasse'])
        self.assertIn('délai de 60 s', out['error'])
        self.assertLessEqual(faux.vus[0][2], 60)
        out, _ = self.appeler({'/dashboard': URLError(TimeoutError('timed out'))}, 'afficher_le_tableau_de_bord')
        self.assertTrue(out['delai_depasse'])
        out, _ = self.appeler({'/dashboard': URLError(ConnectionRefusedError())}, 'afficher_le_tableau_de_bord')
        self.assertEqual(out['error'], 'API AxiorHub momentanément indisponible')

    def test_attente_d_une_operation_bornee_par_l_appel(self):
        horloge = [1000.0]
        lectures = []

        def job(chemin):
            lectures.append(horloge[0])
            return {'id': 17, 'status': 'running'}
        faux = FauxAxiorHub({'/matters/DOS-001/strategy': {'job_id': 17, 'status': 'queued'}, '/jobs/17': job})

        def dormir(s):
            horloge[0] += s
        with patch.object(self.m, 'urlopen', faux), patch.object(self.m.time, 'monotonic', lambda: horloge[0]), \
                patch.object(self.m.time, 'sleep', dormir):
            out = self.t.demander_une_analyse_strategique('DOS-001', 'Évaluer le risque')
        self.assertEqual((out['etat'], out['job_id']), ('en_cours', 17))
        self.assertLessEqual(horloge[0] - 1000.0, 60)                                         # rendu avant 60 s (240 s d'attente permise)
        self.assertIn('verifier_une_operation(numero=17)', out['message'])
        self.assertTrue(all(v[2] <= 60 for v in faux.vus))                                    # chaque lecture bornée par l'échéance
        self.assertEqual(self.t.valves.JOB_WAIT_SECONDS, 240)

    def test_signature_et_contexte_toujours_poses(self):
        self.assertIn('__metadata__', inspect.signature(self.t.lister_les_courriels_a_traiter).parameters)
        self.assertIn('a_partir_de', inspect.signature(self.t.lister_les_courriels_a_traiter).parameters)
        self.assertEqual(len(publiques(self.m)), 112)                                         # l'outil complet garde toutes ses fonctions (5.6.124 : navigateur supervisé)


# ================================================================================================ B4 : outil essentiel
class OutilEssentiel(unittest.TestCase):
    def test_quinze_fonctions_description_bien_plus_courte(self):
        source = (ROOT / 'integrations' / 'openwebui' / 'axiorhub_tool.py').read_text(encoding='utf-8')
        complet, essentiel = outil(), outil(R.source_essentiel(source))
        self.assertEqual(publiques(essentiel), sorted(R.ESSENTIELLES))
        self.assertEqual(len(R.ESSENTIELLES), 15)
        self.assertTrue(set(R.ESSENTIELLES) <= set(publiques(complet)))
        self.assertLess(len(description(essentiel)), len(description(complet)) / 5)
        self.assertIn('title: AxiorHub essentiel', R.source_essentiel(source))
        t = essentiel.Tools()
        t.valves.AXIORHUB_API_TOKEN = JETON_OUTIL
        faux = FauxAxiorHub({'/dashboard': {'counts': {'dossiers': 3}}})
        with patch.object(essentiel, 'urlopen', faux):
            self.assertEqual(t.afficher_le_tableau_de_bord(__user__={'email': 'durand@example.test'}), {'counts': {'dossiers': 3}})
        self.assertEqual(R.source_essentiel(source), R.source_essentiel(source))                 # stable : aucune mise à jour inutile

    def test_installe_a_cote_reglages_recopies_et_attache_par_defaut(self):
        o = FauxOpenWebUI(modeles=('qwen3.8:27b', 'qwen3.5:9b'))
        c = R.Client('https://ia.example.test', 'cle-fictive-admin-123', transport=o)
        source = (ROOT / 'integrations' / 'openwebui' / 'axiorhub_tool.py').read_text(encoding='utf-8')
        self.assertEqual(R.essentiel(c, R.source_essentiel(source))['etat'], 'saute')            # outil complet absent : rien
        R.outil(c, source, 'https://cabinet.example.test/agent-courriel/api/v1', JETON_OUTIL)
        o.valves['axiorhub']['TIMEOUT_SECONDS'] = 45
        r = R.essentiel(c, R.source_essentiel(source))                                            # service : réglages recopiés
        self.assertEqual(r['etat'], 'fait')
        self.assertEqual((o.valves['axiorhub_essentiel']['AXIORHUB_API_TOKEN'], o.valves['axiorhub_essentiel']['TIMEOUT_SECONDS']), (JETON_OUTIL, 45))
        self.assertIn(('outil', 'axiorhub_essentiel', {'access_grants': R.PUBLIC}), o.acces)
        self.assertEqual(R.essentiel(c, R.source_essentiel(source))['etat'], 'a_jour')
        self.assertEqual(sorted(o.outils), ['axiorhub', 'axiorhub_essentiel'])                    # l'outil complet reste installé
        e = {'systeme': '# Consignes fictives', 'source': source}
        R.regler(c, e, ('modele',))
        self.assertEqual(o.modeles['axiorhub-avocat']['meta']['toolIds'], ['axiorhub_essentiel'])
        R.regler(c, dict(e, reglage114={'outil': 'complet'}), ('modele',))
        self.assertEqual(o.modeles['axiorhub-avocat']['meta']['toolIds'], ['axiorhub'])
        self.assertEqual(e.get('_modeles_vus'), ['qwen3.8:27b', 'qwen3.5:9b'])


# ================================================================================================ B6 : modèle de base, défaut imposé
class ModeleParDefaut(unittest.TestCase):
    def setUp(self):
        self.o = FauxOpenWebUI(modeles=('qwen3.5:9b', 'qwen3.8:27b'))
        self.c = R.Client('https://ia.example.test', 'cle-fictive-admin-123', transport=self.o)

    def test_defaut_du_cabinet_garde_tant_que_la_case_n_est_pas_cochee(self):
        self.o.config_modeles['DEFAULT_MODELS'] = 'qwen3.5:9b'
        e = {'systeme': '# Consignes fictives', 'reglage114': {'base': 'qwen3.8:27b', 'imposer': False}}
        R.regler(self.c, e, ('modele',))
        self.assertEqual(self.o.modeles['axiorhub-avocat']['base_model_id'], 'qwen3.8:27b')     # modèle de base choisi
        self.assertEqual(self.o.config_modeles['DEFAULT_MODELS'], 'qwen3.5:9b')
        r = R.regler(self.c, dict(e, reglage114={'base': 'qwen3.8:27b', 'imposer': True}), ('modele',))[0]
        self.assertEqual(self.o.config_modeles['DEFAULT_MODELS'], 'axiorhub-avocat')
        self.assertIn('imposé comme modèle par défaut', r['detail'])
        self.assertEqual(R.regler(self.c, dict(e, reglage114={'base': 'qwen3.8:27b', 'imposer': True}), ('modele',))[0]['etat'], 'a_jour')

    def test_base_absente_choix_automatique(self):
        R.regler(self.c, {'systeme': '#', 'modele_prefere': 'qwen3.8:27b', 'reglage114': {'base': 'absent:1b'}}, ('modele',))
        self.assertEqual(self.o.modeles['axiorhub-avocat']['base_model_id'], 'qwen3.8:27b')


# ================================================================================================ Paramètres › Open WebUI
class FauxAvecDictee(FauxOpenWebUI):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.dictee = (200, {'text': '', 'filename': 'x.wav'})
        self.recus = []

    def __call__(self, methode, chemin, corps):
        if chemin == '/api/v1/audio/transcriptions':
            self.recus.append(corps)
            if isinstance(self.dictee, BaseException):
                raise self.dictee
            return self.dictee
        return super().__call__(methode, chemin, corps)


class BaseParametres(unittest.TestCase):
    def setUp(self):
        self.f = fx.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.d = Desk(self.f.c)
        self.addCleanup(self.d.db.close)
        self.auth = {'origin': ORIGINE, 'csrf': JETON, 'prefix': PREFIX}
        self.o = FauxAvecDictee(modeles=('qwen3.5:9b', 'qwen3.8:27b'))
        self.o.audio_500 = False
        p = patch.object(R.Client, 'TRANSPORT', self.o)
        p.start()
        self.addCleanup(p.stop)
        self.d.setting('workstation:url:openwebui', 'https://ia.example.test/')
        write(CV._chemin_cle_admin(self.d), ADMIN_CLE, limit=512)
        source = (ROOT / 'integrations' / 'openwebui' / 'axiorhub_tool.py').read_text(encoding='utf-8')
        R.outil(R.Client('https://ia.example.test', ADMIN_CLE), source, ORIGINE + PREFIX + '/api/v1', JETON_OUTIL)   # posé par root

    def appel(self, action, data=None, qui=ADMIN, origine=ORIGINE):
        corps = json.dumps(data or {}).encode()
        env = {'HTTP_X_AXIORHUB_USER': qui[0], 'HTTP_X_AXIORHUB_ROLE': qui[1], 'HTTP_ORIGIN': origine, 'HTTP_X_CSRF_TOKEN': JETON,
               'CONTENT_TYPE': 'application/json', 'CONTENT_LENGTH': str(len(corps)), 'wsgi.input': io.BytesIO(corps), 'REQUEST_METHOD': 'POST',
               'HTTP_HOST': 'cabinet.example.test'}
        auth = dict(self.auth, origin=origine)
        out = web440.api(env, self.d, auth, PREFIX, CV.PREFIXE + action, {}, 'POST')
        out['json'] = json.loads(out['body'])
        out['code'] = out['status'][:3]
        return out



class Parametres(BaseParametres):
    def test_carte_affichee_sans_appel_a_open_webui(self):
        avant = len(self.o.ecritures)
        html = CV.carte_admin_html(self.d, PREFIX)
        self.assertIn('data-api="m56112/conversations/reglage-openwebui"', html)
        self.assertIn('Imposer « AxiorHub Avocat » comme modèle par défaut pour tout le cabinet', html)
        self.assertIn('name="imposer">', html)                                                    # décochée par défaut
        self.assertIn('data-api="m56112/conversations/tester-dictee"', html)
        self.assertIn('<option value="base" selected>', html)
        self.assertIn('http://127.0.0.1:8769', html)
        self.assertIn('placeholder="ex. qwen3.8:27b', html)                                       # liste pas encore vue : saisie libre
        self.assertEqual(len(self.o.ecritures), avant)

    def test_enregistrer_applique_aussitot_puis_liste_des_modeles(self):
        self.o.config_modeles['DEFAULT_MODELS'] = 'qwen3.5:9b'
        out = self.appel('reglage-openwebui', {'revision': '0', 'base': 'qwen3.8:27b', 'imposer': False, 'outil': 'essentiel', 'dictee': 'small',
                                               'carte_graphique': False, 'adresses': 'http://127.0.0.1:8769\nhttps://poste-martin.example.test:8443'})
        self.assertEqual(out['code'], '200', out['body'])
        self.assertIn('appliqué dans Open WebUI', out['json']['message'])
        m = self.o.modeles['axiorhub-avocat']
        self.assertEqual((m['base_model_id'], m['meta']['toolIds']), ('qwen3.8:27b', ['axiorhub_essentiel']))
        self.assertEqual(self.o.config_modeles['DEFAULT_MODELS'], 'qwen3.5:9b')                  # case décochée : choix du cabinet gardé
        self.assertEqual(self.o.audio['stt']['WHISPER_MODEL'], 'small')
        self.assertEqual(self.o.valves['axiorhub_essentiel']['AXIORHUB_API_TOKEN'], JETON_OUTIL)
        html = R114.carte_html(self.d, PREFIX)
        self.assertIn('<option value="qwen3.8:27b" selected>', html)                             # liste vue à l'application
        out = self.appel('reglage-openwebui', {'revision': '1', 'base': 'qwen3.8:27b', 'imposer': True, 'outil': 'essentiel', 'dictee': 'base',
                                               'carte_graphique': False, 'adresses': ''})
        self.assertEqual(out['code'], '200', out['body'])
        self.assertEqual(self.o.config_modeles['DEFAULT_MODELS'], 'axiorhub-avocat')
        self.assertEqual(self.o.audio['stt']['WHISPER_MODEL'], 'base')
        self.assertEqual(R114.lire(self.d)['adresses'], [])

    def test_refus_avant_tout_appel(self):
        avant = len([x for x in self.o.ecritures if not x[0].endswith('/access/update')])
        base = {'revision': '0', 'base': '', 'outil': 'essentiel', 'dictee': 'base', 'adresses': ''}
        out = self.appel('reglage-openwebui', dict(base, dictee='large-v3-turbo'))
        self.assertEqual((out['code'], out['json']['error']), ('400', 'dictee_sans_carte'))
        self.assertIn('limitée à « small »', out['json']['message'])
        self.assertEqual(self.appel('reglage-openwebui', dict(base, adresses='javascript:alert(1)'))['json']['error'], 'adresse_invalide')
        self.assertEqual(self.appel('reglage-openwebui', dict(base, outil='tout'))['json']['error'], 'valeur_invalide')
        self.assertEqual(self.appel('reglage-openwebui', dict(base, base='modele inconnu'))['json']['error'], 'valeur_invalide')
        self.assertEqual(self.appel('reglage-openwebui', dict(base, base='absent:1b'))['json']['error'], 'modele_inconnu')
        self.assertEqual(self.appel('reglage-openwebui', dict(base, revision='7'))['code'], '409')
        self.assertEqual(self.appel('reglage-openwebui', base, qui=AVOCAT)['code'], '403')
        self.assertFalse(standalone_auth.allowed('avocat', 'POST', 'm56112/conversations/tester-dictee'))
        self.assertTrue(standalone_auth.allowed('administrateur', 'POST', 'm56112/conversations/reglage-openwebui'))
        self.assertEqual(len([x for x in self.o.ecritures if not x[0].endswith('/access/update')]), avant)
        ok = self.appel('reglage-openwebui', dict(base, dictee='large-v3-turbo', carte_graphique=True))
        self.assertEqual(ok['code'], '200', ok['body'])
        self.assertEqual(self.o.audio['stt']['WHISPER_MODEL'], 'large-v3-turbo')

    def test_open_webui_injoignable_reglage_garde_et_reporte(self):
        def panne(methode, chemin, corps):
            raise R.ErreurOpenWebUI('openwebui_injoignable')
        with patch.object(R.Client, 'TRANSPORT', panne):
            out = self.appel('reglage-openwebui', {'revision': '0', 'base': '', 'imposer': True, 'outil': 'essentiel', 'dictee': 'tiny', 'adresses': ''})
        self.assertEqual(out['code'], '200', out['body'])
        self.assertIn('prochaine synchronisation', out['json']['message'])
        self.assertEqual((R114.lire(self.d)['revision'], R114.lire(self.d)['dictee']), (1, 'tiny'))
        e = CV.entrees_service(self.d)
        self.assertEqual(e['reglage114']['imposer'], True)                                         # empreinte changée : synchronisation relancée

    def test_synchronisation_reporte_le_reglage(self):
        self.d.setting(R114.CLE, {'base': 'qwen3.8:27b', 'imposer': True, 'outil': 'essentiel', 'dictee': 'tiny', 'revision': 3})
        CV.synchroniser(self.d)
        self.assertEqual(self.o.config_modeles['DEFAULT_MODELS'], 'axiorhub-avocat')
        self.assertEqual(self.o.audio['stt']['WHISPER_MODEL'], 'tiny')
        self.assertEqual(self.o.modeles['axiorhub-avocat']['meta']['toolIds'], ['axiorhub_essentiel'])
        self.assertEqual(self.d.settings(R114.MODELES_VUS), ['qwen3.5:9b', 'qwen3.8:27b'])

    def test_tester_la_dictee(self):
        temps = iter([0.0, 2.4])
        with patch.object(R114.time, 'monotonic', lambda: next(temps)):
            out = self.appel('tester-dictee')['json']
        self.assertEqual((out['statut'], out['duree'], out['modele']), ('ok', 2.4, 'base'))
        self.assertIn('2,4 s', out['message'])
        self.assertEqual(self.o.recus[-1]['type'], 'audio/wav')
        self.assertGreater(self.o.recus[-1]['taille'], 40_000)                                    # 1,5 s de son synthétique
        self.assertIn('Dernier test', R114.carte_html(self.d, PREFIX))
        for fin, statut, mot in ((14.0, 'lent', 'lentement'), (45.0, 'trop_lent', 'trop lentement')):
            temps = iter([0.0, fin])
            with patch.object(R114.time, 'monotonic', lambda: next(temps)):
                out = self.appel('tester-dictee')['json']
            self.assertEqual(out['statut'], statut)
            self.assertIn(mot, out['message'])
            self.assertIn('« base »', out['message'])
        self.o.dictee = (500, {'detail': 'Whisper model could not be loaded'})
        out = self.appel('tester-dictee')['json']
        self.assertEqual(out['statut'], 'en_panne')
        self.assertIn('en panne', out['message'])
        self.o.dictee = R.ErreurOpenWebUI('openwebui_injoignable')
        temps = iter([0.0, 60.0])
        with patch.object(R114.time, 'monotonic', lambda: next(temps)):
            out = self.appel('tester-dictee')['json']
        self.assertEqual(out['statut'], 'trop_lent')
        self.assertIn('n’a pas répondu en 60 s', out['message'])
        self.assertEqual(self.appel('tester-dictee', qui=AVOCAT)['code'], '403')

    def test_son_de_test_wav_synthetique(self):
        import wave
        son = R114.son_de_test()
        with wave.open(io.BytesIO(son)) as w:
            self.assertEqual((w.getnchannels(), w.getframerate(), w.getnframes()), (1, 16000, 24000))


# ================================================================================================ B9 : règle unique
class FauxPageOpenWebUI:
    entetes = []

    def __init__(self, hote, port=443, timeout=None, context=None):
        pass

    def request(self, *a, **k):
        pass

    def getresponse(self):
        entetes = FauxPageOpenWebUI.entetes

        class R_:
            status = 200

            def getheaders(self):
                return list(entetes)

            def read(self, n=-1):
                return b''
        return R_()

    def close(self):
        pass


class RegleUnique(BaseParametres):
    def setUp(self):
        super().setUp()
        p = patch('http.client.HTTPSConnection', FauxPageOpenWebUI)
        p.start()
        self.addCleanup(p.stop)

    def test_toutes_les_adresses_connues_dans_une_seule_regle(self):
        FauxPageOpenWebUI.entetes = [('Content-Security-Policy', "frame-ancestors 'self' http://127.0.0.1:8769 https://autre-serveur.example.test")]
        self.appel('tester', origine='http://127.0.0.1:8769')                                     # vue depuis un poste
        out = self.appel('tester')['json']                                                         # depuis le serveur
        self.assertTrue(out['bloque'])
        self.assertIn('CONTENT_SECURITY_POLICY="frame-ancestors \'self\' https://cabinet.example.test http://127.0.0.1:8769 '
                      'https://autre-serveur.example.test"', out['message'])
        self.assertIn('remplace la liste entière', out['message'])
        self.assertEqual(out['adresses'], ['https://cabinet.example.test', 'http://127.0.0.1:8769', 'https://autre-serveur.example.test'])
        self.d.setting(R114.CLE, {'adresses': ['http://127.0.0.1:8770'], 'revision': 1})
        FauxPageOpenWebUI.entetes = [('Content-Security-Policy', "frame-ancestors 'self' https://cabinet.example.test")]
        out = self.appel('tester')['json']
        self.assertFalse(out['bloque'])
        self.assertIn('Affichage autorisé', out['message'])
        self.assertIn('n’admet pas encore http://127.0.0.1:8769, http://127.0.0.1:8770', out['message'])   # poste vu, poste déclaré

    def test_origine_vue_a_l_ouverture_et_adresse_mal_formee_ignoree(self):
        R114.noter_origine(self.d, 'https://cabinet.example.test/chemin?x=1')
        R114.noter_origine(self.d, "https://x.example.test' 'unsafe-inline")
        self.assertEqual(self.d.settings(R114.ORIGINES_VUES, {}), {})
        R114.noter_origine(self.d, 'HTTP://127.0.0.1:8769/')
        self.assertEqual(list(self.d.settings(R114.ORIGINES_VUES, {})), ['http://127.0.0.1:8769'])
        self.assertEqual(R114.regle_csp([]), 'CONTENT_SECURITY_POLICY="frame-ancestors \'self\' https://<adresse d’AxiorHub>"')


if __name__ == '__main__':
    unittest.main()
