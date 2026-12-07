"""5.6.118 (lot M) : Open WebUI réglé depuis AxiorHub (``agent/openwebui_integrations56118.py``, ``agent/openwebui_reglage56112.py``,
``agent/conversations56112.py``, ``configure-openwebui.py``).

- M1 : serveurs d'outils MCP marqués « axiorhub-… » tenus à jour (jeton changé → remplacé ; connecteur coupé ou retiré → désactivé, jamais
  supprimé) ; serveur ajouté par le cabinet jamais touché ; réglage fait à la main jamais défait ; relance sans doublon ; liste de Paramètres
  › Open WebUI (état de chaque connecteur, date de la dernière synchronisation).
- M2 : connecteurs OAuth jamais recopiés ; la liste dit lesquels relier soi-même, avec l'adresse à saisir.
- M3 : AxiorHub proposé comme serveur d'outils MCP (OAuth 2.1), désactivé tant que la qualification n'est pas faite ; « Préparer la
  qualification » (faux Open WebUI 0.13.5) ; activation refusée tant qu'un point vérifiable d'ici n'est pas conforme.
- M4 : sources juridiques et registres jamais recopiés ; AUCUNE clé de registre dans les requêtes vers Open WebUI (toutes les requêtes du
  faux Open WebUI sont relues) ; une requête qui en contiendrait une n'est pas envoyée ; phrase de Paramètres.
- M5 : moteur local retenu → connexion « compatible OpenAI » (adresse vue depuis Open WebUI, clé lue au coffre, jamais affichée), Ollama
  gardée (désactivée seulement sur choix), « AxiorHub Avocat » rebasé, variante Qwen de l'invite, ``enable_tools: false`` par les paramètres du
  modèle ; invite modifiée par l'administrateur gardée ; retour à Ollama sans rien supprimer.
- Carte de Paramètres traduite (en, de, es) sans texte français restant.

Faux Open WebUI de la 5.6.112 (formes relevées sur la 0.13.5), complété : connexions par adresse (modèles du moteur local proposés quand sa
connexion est active et sa clé juste), ``/api/version``, ``/api/v1/configs/tool_servers/verify``. Aucun réseau (connexions refusées), aucun
service réel ; données fictives (example.test, DURAND, KERVILAC).
"""
import io
import json
import socket
import unittest
from unittest.mock import patch

from agent import conversations56112 as CV, ecrans5632 as E, openwebui_integrations56118 as R118, openwebui_reglage56112 as R, web440
from agent.desk import Desk
from agent.vault567 import write
import test_agent as fx
from test_v56107_langues import reste_francais, visibles
from faux_openwebui56118 import FauxOWUI

PREFIX = '/agent-courriel'
ORIGINE, JETON = 'https://cabinet.example.test', 'jeton-csrf-fictif'
ADMIN = ('cabinet', 'administrateur')
AVOCAT = ('durand@example.test', 'avocat')
ADMIN_CLE = 'cle-fictive-administrateur-0123'
CLE_MOTEUR = 'sk' + '-unsloth-fictif-0123456789'          # clé fictive, assemblée (analyse des secrets du dépôt)
MODELE_MOTEUR = 'Qwen3.5-9B-Q4_K_M'
REGISTRES = ('cle-pappers-fictive-KERVILAC-01', 'secret-piste-fictif-ZORVAL-02', 'jeton-pappers-mcp-fictif-03')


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


def _connecteur(cid, nom, url, auth='bearer', actif=True, **k):
    return dict({'id': cid, 'kind': 'connector', 'enabled': actif, 'endpoint': url, 'auth_type': auth, 'name': nom}, **k)


def _entrees(**k):
    e = {'systeme': '# Consignes fictives', 'fournisseurs': [], 'cles_fournisseurs': {}, 'ollama_url': '', 'connecteurs': [], 'cles_mcp': {},
         'ecartes_mcp': [], 'competences': [], 'modele_prefere': ''}
    e.update(k)
    return e


# ================================================================================================ M1, M2, M4 (étapes seules)
class Connecteurs(unittest.TestCase):
    def setUp(self):
        self.o = FauxOWUI()
        self.c = R.Client('https://ia.example.test', 'cle-fictive-admin-123', transport=self.o)

    def regler(self, ext, cles=None):
        cons, ec = R.connecteurs_mcp(ext)
        return R.regler(self.c, _entrees(connecteurs=cons, cles_mcp=cles or {}, ecartes_mcp=ec), etapes=('mcp',))[0]

    def ecritures(self):
        return [x for x in self.o.ecritures if x[0] == '/api/v1/configs/tool_servers']

    def test_M1_ajout_relance_jeton_remplace_coupe_retire_jamais_supprime(self):
        self.o.serveurs = {'TOOL_SERVER_CONNECTIONS': [{'url': 'https://outils.example.test/mcp', 'type': 'mcp', 'info': {'id': 'outils-du-cabinet'}}]}
        ext = {'a': _connecteur('kervilac', 'KERVILAC MCP', 'https://kervilac.example.test/mcp'),
               'b': _connecteur('zorval', 'ZORVAL MCP', 'https://zorval.example.test/mcp', auth='none')}
        r = self.regler(ext, {'kervilac': 'jeton-kervilac-fictif-1'})
        self.assertEqual(r['etat'], 'fait')
        self.assertEqual(r['elements'], {'kervilac': {'etat': 'actif', 'actif': True}, 'zorval': {'etat': 'actif', 'actif': True}})
        k = self.o.serveur('axiorhub-kervilac')
        self.assertEqual((k['url'], k['auth_type'], k['key'], k['config']['enable']), ('https://kervilac.example.test/mcp', 'bearer', 'jeton-kervilac-fictif-1', True))
        self.assertNotIn('jeton-kervilac-fictif-1', json.dumps(k['info']))                 # le souvenir ne garde que des empreintes
        # relance : aucun doublon, aucune écriture
        n = len(self.ecritures())
        self.assertEqual(self.regler(ext, {'kervilac': 'jeton-kervilac-fictif-1'})['etat'], 'a_jour')
        self.assertEqual(len(self.ecritures()), n)
        self.assertEqual(len(self.o.serveurs['TOOL_SERVER_CONNECTIONS']), 3)
        # jeton changé dans AxiorHub → remplacé
        r = self.regler(ext, {'kervilac': 'jeton-kervilac-fictif-2'})
        self.assertEqual((r['etat'], r['elements']['kervilac']['etat']), ('fait', 'jeton_remplace'))
        self.assertEqual(self.o.serveur('axiorhub-kervilac')['key'], 'jeton-kervilac-fictif-2')
        # connecteur coupé dans AxiorHub → désactivé, jamais supprimé
        ext['a']['enabled'] = False
        r = self.regler(ext, {'kervilac': 'jeton-kervilac-fictif-2'})
        self.assertIn('Désactivés', r['detail'])
        self.assertFalse(self.o.serveur('axiorhub-kervilac')['config']['enable'])
        self.assertEqual(r['retires'], [{'id': 'axiorhub-kervilac', 'nom': 'KERVILAC MCP', 'actif': False, 'etat': 'desactive'}])
        # réactivé dans AxiorHub → réactivé
        ext['a']['enabled'] = True
        self.regler(ext, {'kervilac': 'jeton-kervilac-fictif-2'})
        self.assertTrue(self.o.serveur('axiorhub-kervilac')['config']['enable'])
        # retiré d'AxiorHub → désactivé ; le serveur du cabinet n'a jamais changé
        del ext['b']
        self.regler(ext, {'kervilac': 'jeton-kervilac-fictif-2'})
        self.assertFalse(self.o.serveur('axiorhub-zorval')['config']['enable'])
        self.assertEqual(len(self.o.serveurs['TOOL_SERVER_CONNECTIONS']), 3)
        self.assertEqual(self.o.serveurs['TOOL_SERVER_CONNECTIONS'][0], {'url': 'https://outils.example.test/mcp', 'type': 'mcp', 'info': {'id': 'outils-du-cabinet'}})

    def test_M1_reglage_a_la_main_jamais_defait_et_serveur_du_cabinet_meme_adresse(self):
        ext = {'a': _connecteur('kervilac', 'KERVILAC MCP', 'https://kervilac.example.test/mcp'),
               'c': _connecteur('durand', 'DURAND MCP', 'https://outils.example.test/mcp', auth='none')}
        self.o.serveurs = {'TOOL_SERVER_CONNECTIONS': [{'url': 'https://outils.example.test/mcp', 'type': 'mcp', 'config': {'enable': False},
                                                         'info': {'id': 'serveur-du-cabinet'}}]}
        r = self.regler(ext, {'kervilac': 'jeton-kervilac-fictif-1'})
        self.assertEqual(r['elements']['durand']['etat'], 'cabinet')                       # même adresse ajoutée par le cabinet : non touchée
        self.assertEqual(len(self.o.serveurs['TOOL_SERVER_CONNECTIONS']), 2)
        k = self.o.serveur('axiorhub-kervilac')
        k['config']['enable'] = False                                                       # l'administrateur le désactive dans Open WebUI
        k['key'] = 'jeton-saisi-a-la-main'
        n = len(self.ecritures())
        r = self.regler(ext, {'kervilac': 'jeton-kervilac-fictif-1'})
        self.assertEqual(r['elements']['kervilac'], {'etat': 'garde_cabinet', 'actif': False})
        self.assertEqual(len(self.ecritures()), n)                                          # rien réécrit
        self.assertEqual((self.o.serveur('axiorhub-kervilac')['key'], self.o.serveur('axiorhub-kervilac')['config']['enable']), ('jeton-saisi-a-la-main', False))
        self.assertEqual(self.o.serveurs['TOOL_SERVER_CONNECTIONS'][0]['config'], {'enable': False})

    def test_M1_serveur_cree_par_la_5_6_112_repris_une_fois(self):
        self.o.serveurs = {'TOOL_SERVER_CONNECTIONS': [{'url': 'https://kervilac.example.test/mcp', 'path': '', 'type': 'mcp', 'auth_type': 'none', 'key': '',
                                                         'config': {'enable': False}, 'info': {'id': 'axiorhub-kervilac', 'name': 'KERVILAC MCP'}}]}
        ext = {'a': _connecteur('kervilac', 'KERVILAC MCP', 'https://kervilac.example.test/mcp')}
        r = self.regler(ext, {'kervilac': 'jeton-kervilac-fictif-1'})
        k = self.o.serveur('axiorhub-kervilac')
        self.assertEqual((r['etat'], k['key'], k['config']['enable'], len(self.o.serveurs['TOOL_SERVER_CONNECTIONS'])), ('fait', 'jeton-kervilac-fictif-1', True, 1))
        self.assertIn('axiorhub', k['info'])
        self.assertEqual(self.regler(ext, {'kervilac': 'jeton-kervilac-fictif-1'})['etat'], 'a_jour')

    def test_M2_oauth_jamais_recopie_et_liste_avec_l_adresse(self):
        ext = {'o': _connecteur('agenda', 'Agenda KERVILAC', 'https://agenda.example.test/mcp', auth='oauth2')}
        r = self.regler(ext)
        self.assertEqual(self.o.serveurs['TOOL_SERVER_CONNECTIONS'], [])
        self.assertIn('Connecteurs OAuth à relier dans Open WebUI : Agenda KERVILAC', r['detail'])
        self.assertEqual(R118.oauth(ext), [{'id': 'agenda', 'nom': 'Agenda KERVILAC', 'url': 'https://agenda.example.test/mcp'}])

    def test_M4_sources_juridiques_jamais_recopiees_et_ancienne_copie_desactivee(self):
        ext = {'p': _connecteur('lawve-pappers', 'Pappers', 'https://mcp.pappers.fr/mcp', provider='pappers_mcp', secret_file='x'),
               'j': _connecteur('lawve-de-bund', 'Bund', 'integre:de_bund', auth='none', provider='de_bund'),
               'l': _connecteur('legifrance', 'Légifrance (passerelle)', 'https://passerelle.example.test/mcp', auth='none')}
        self.assertEqual(R.connecteurs_mcp(ext), ([], []))
        self.assertEqual({c['genre'] for c in R118.inventaire(ext)}, {'source'})
        self.o.serveurs = {'TOOL_SERVER_CONNECTIONS': [{'url': 'https://mcp.pappers.fr/mcp', 'type': 'mcp', 'auth_type': 'bearer', 'key': 'jeton-ancien',
                                                         'config': {'enable': True}, 'info': {'id': 'axiorhub-lawve-pappers', 'name': 'Pappers'}}]}
        self.regler(ext)
        self.assertFalse(self.o.serveur('axiorhub-lawve-pappers')['config']['enable'])     # copie de la 5.6.112 : désactivée, jamais supprimée
        self.assertEqual(len(self.o.serveurs['TOOL_SERVER_CONNECTIONS']), 1)

    def test_M4_requete_contenant_une_cle_de_registre_jamais_envoyee(self):
        e = _entrees(fournisseurs=R.fournisseurs_compatibles({'mistral': {'type': 'mistral'}}), cles_fournisseurs={'mistral': REGISTRES[0]},
                     _interdites={REGISTRES[0]})
        r = R.regler(self.c, e, etapes=('connexions', 'invites'))
        self.assertEqual([x['etat'] for x in r], ['echec', 'fait'])
        self.assertIn('rien n’a été envoyé', r[0]['detail'])
        self.assertNotIn(REGISTRES[0], json.dumps(self.o.requetes))


# ================================================================================================ M3
class ServeurMCP(unittest.TestCase):
    def setUp(self):
        self.o = FauxOWUI()
        self.c = R.Client('https://ia.example.test', 'cle-fictive-admin-123', transport=self.o)
        self.url = ORIGINE + PREFIX + '/claude/mcp'

    def etape(self, **s):
        return R.regler(self.c, _entrees(serveur_mcp=dict({'url': self.url}, **s)), etapes=('serveur_mcp',))

    def test_M3_propose_desactive_puis_qualifie_puis_retire_jamais_supprime(self):
        self.assertEqual(self.etape(proposer=False), [])                                    # rien proposé, rien à dire
        r = self.etape(proposer=True, qualifie=False)[0]
        s = self.o.serveur(R118.SERVEUR_ID)
        self.assertEqual((s['url'], s['type'], s['auth_type'], s['key'], s['config']['enable']), (self.url, 'mcp', 'oauth_2.1', '', False))
        self.assertEqual(r['serveur'], {'etat': 'propose', 'actif': False})
        self.assertEqual(self.etape(proposer=True, qualifie=False)[0]['etat'], 'a_jour')
        self.assertEqual(len(self.o.serveurs['TOOL_SERVER_CONNECTIONS']), 1)
        self.etape(proposer=True, qualifie=True)
        self.assertTrue(self.o.serveur(R118.SERVEUR_ID)['config']['enable'])
        r = self.etape(proposer=False)[0]
        self.assertFalse(self.o.serveur(R118.SERVEUR_ID)['config']['enable'])
        self.assertEqual((r['serveur']['etat'], len(self.o.serveurs['TOOL_SERVER_CONNECTIONS'])), ('non_propose', 1))

    def test_M3_jamais_desactive_par_les_connecteurs(self):
        self.etape(proposer=True, qualifie=True)
        R.regler(self.c, _entrees(), etapes=('mcp',))                                        # aucun connecteur : la marque du serveur MCP est à part
        self.assertTrue(self.o.serveur(R118.SERVEUR_ID)['config']['enable'])


# ================================================================================================ service : synchronisation, Paramètres, routes
class Base(unittest.TestCase):
    def setUp(self):
        self.f = fx.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.d = Desk(self.f.c)
        self.addCleanup(self.d.db.close)
        self.auth = {'origin': ORIGINE, 'csrf': JETON, 'prefix': PREFIX}
        self.o = FauxOWUI(modeles=('qwen3.8:27b',))
        self.o.proprietaires = {'qwen3.8:27b': 'ollama'}
        self.o.audio_500 = False
        p = patch.object(R.Client, 'TRANSPORT', self.o)
        p.start()
        self.addCleanup(p.stop)
        p2 = patch.object(CV, 'synchroniser_si_change', lambda desk, delai=600: False)   # aucune synchronisation en arrière-plan ici
        p2.start()
        self.addCleanup(p2.stop)
        self.d.setting('workstation:url:openwebui', 'https://ia.example.test/')
        write(CV._chemin_cle_admin(self.d), ADMIN_CLE, limit=512)
        self.d.c['ollama'] = {'url': 'http://127.0.0.1:11434', 'model': 'qwen3.8:27b'}
        self.d.c.setdefault('model_routing', {})['assistant'] = {'provider': 'ollama', 'model': 'qwen3.8:27b'}

    def appel(self, action, data=None, qui=ADMIN):
        corps = json.dumps(data or {}).encode()
        env = {'HTTP_X_AXIORHUB_USER': qui[0], 'HTTP_X_AXIORHUB_ROLE': qui[1], 'HTTP_ORIGIN': ORIGINE, 'HTTP_X_CSRF_TOKEN': JETON,
               'CONTENT_TYPE': 'application/json', 'CONTENT_LENGTH': str(len(corps)), 'wsgi.input': io.BytesIO(corps), 'REQUEST_METHOD': 'POST',
               'HTTP_HOST': 'cabinet.example.test'}
        out = web440.api(env, self.d, self.auth, PREFIX, CV.PREFIXE + action, {}, 'POST')
        out['json'] = json.loads(out['body'])
        out['code'] = out['status'][:3]
        return out

    def connecteurs(self):
        etat = self.d.c['state_dir']
        items = {'lawve-kervilac': _connecteur('lawve-kervilac', 'KERVILAC MCP', 'https://kervilac.example.test/mcp',
                                               secret_file=write(f'{etat}/vault/extensions/kervilac.secret', 'jeton-kervilac-fictif-1')),
                 'lawve-agenda': _connecteur('lawve-agenda', 'Agenda ZORVAL', 'https://agenda.example.test/mcp', auth='oauth2'),
                 'lawve-pappers': _connecteur('lawve-pappers', 'Pappers', 'https://mcp.pappers.fr/mcp', provider='pappers_mcp',
                                              secret_file=write(f'{etat}/vault/extensions/pappers.secret', REGISTRES[2]))}
        for k, v in items.items():
            self.d.setting('lawve:item:' + k, v)

    def moteur(self, famille='unsloth'):
        from agent import moteur56118 as M
        M.enregistrer(self.d, {'famille': famille, 'adresse': 'http://127.0.0.1:8888', 'cle': CLE_MOTEUR, 'modele': MODELE_MOTEUR, 'active': True}, 'cabinet')
        self.d.setting('ai:choix_modele56109', {'version': 1, 'fonctions': {'assistant': {'connexion': 'moteur_local', 'modele': MODELE_MOTEUR,
                                                                                         'origine': 'explicite', 'contexte': 'normal'}}})
        self.o.par_connexion['http://host.docker.internal:8888/v1'] = (CLE_MOTEUR, (MODELE_MOTEUR,))

    def retour_ollama(self):
        self.d.setting('ai:choix_modele56109', {'version': 2, 'fonctions': {}})


class Synchronisation(Base):
    def test_M1_M2_M4_synchronisation_complete_aucune_cle_de_registre_et_liste_des_parametres(self):
        etat = self.d.c['state_dir']
        write(f'{etat}/vault/connexions5652/pappers/api_key.secret', REGISTRES[0])
        write(f'{etat}/secrets/piste_client_secret', REGISTRES[1])
        self.d.setting(CV.ACCORD, {'cles': True})
        self.connecteurs()
        res = CV.synchroniser(self.d)
        self.assertFalse([r for r in res if r['etat'] == 'echec'], res)
        texte = json.dumps(self.o.requetes, ensure_ascii=False)
        for cle in REGISTRES:
            self.assertNotIn(cle, texte)                                                    # aucune clé de registre vers Open WebUI
        self.assertIn('jeton-kervilac-fictif-1', texte)                                     # jeton accepté d'un connecteur ordinaire
        self.assertEqual([(s['info']['id'], s['config']['enable']) for s in self.o.serveurs['TOOL_SERVER_CONNECTIONS']], [('axiorhub-lawve-kervilac', True)])
        html = CV.carte_admin_html(self.d, PREFIX)
        self.assertIn('Les clés des registres et des bases juridiques (Pappers, Infogreffe, Légifrance, Judilibre…) ne sont jamais recopiées', html)
        self.assertIn('Dernière synchronisation : ', html)
        self.assertIn('data-cv118-connecteur="lawve-kervilac" data-cv118-etat="actif"', html)
        self.assertIn('data-cv118-connecteur="lawve-pappers" data-cv118-etat="source"', html)
        self.assertIn('<li><strong>Agenda ZORVAL</strong> — Adresse à saisir : <code>https://agenda.example.test/mcp</code></li>', html)
        for cle in REGISTRES + ('jeton-kervilac-fictif-1',):
            self.assertNotIn(cle, html)
        # relance : aucun doublon ni réécriture des serveurs d'outils
        n = len([x for x in self.o.ecritures if x[0] == '/api/v1/configs/tool_servers'])
        CV.synchroniser(self.d)
        self.assertEqual(len([x for x in self.o.ecritures if x[0] == '/api/v1/configs/tool_servers']), n)
        # connecteur coupé dans AxiorHub : désactivé dans Open WebUI, la liste le dit
        item = self.d.settings('lawve:item:lawve-kervilac')
        self.d.setting('lawve:item:lawve-kervilac', dict(item, enabled=False))
        CV.synchroniser(self.d)
        self.assertFalse(self.o.serveurs['TOOL_SERVER_CONNECTIONS'][0]['config']['enable'])
        self.assertIn('data-cv118-etat="coupe"', CV.carte_admin_html(self.d, PREFIX))

    def test_M5_moteur_retenu_puis_reglage_manuel_garde_puis_retour_a_ollama(self):
        self.moteur('unsloth')
        res = {r['etape']: r for r in CV.synchroniser(self.d)}
        self.assertEqual(res['moteur']['etat'], 'fait', res['moteur'])
        cfg = self.o.openai
        i = cfg['OPENAI_API_BASE_URLS'].index('http://host.docker.internal:8888/v1')         # adresse vue depuis le conteneur d'Open WebUI
        self.assertEqual((cfg['OPENAI_API_KEYS'][i], cfg['OPENAI_API_CONFIGS'][str(i)]['enable']), (CLE_MOTEUR, True))
        self.assertNotIn(CLE_MOTEUR, json.dumps(cfg['OPENAI_API_CONFIGS']))                  # souvenir : empreintes seulement
        self.assertEqual(self.o.ollama['OLLAMA_BASE_URLS'], ['http://host.docker.internal:11434'])
        self.assertNotIn('enable', json.dumps(self.o.ollama['OLLAMA_API_CONFIGS']))           # Ollama ni supprimée ni modifiée
        m = self.o.modeles['axiorhub-avocat']
        self.assertEqual(m['base_model_id'], MODELE_MOTEUR)
        self.assertIn(R118.MARQUE_VARIANTE, m['params']['system'])
        self.assertEqual(m['params']['custom_params'], {'chat_template_kwargs': '{"enable_thinking": false}', 'enable_tools': 'false',
                                                        'enable_thinking': 'false'})
        self.assertEqual(self.o.modeles[MODELE_MOTEUR]['params']['custom_params']['enable_tools'], 'false')   # modèle de base aussi
        html = CV.carte_admin_html(self.d, PREFIX)
        self.assertIn('data-cv118-moteur="actif"', html)
        self.assertIn('http://host.docker.internal:8888/v1', html)
        self.assertIn('« enable_tools: false » est envoyé par les paramètres du modèle', html)
        self.assertNotIn(CLE_MOTEUR, html)
        # relance : rien de réécrit
        avant = len([x for x in self.o.ecritures if not x[0].endswith('/access/update')])
        CV.synchroniser(self.d)
        self.assertEqual(len([x for x in self.o.ecritures if not x[0].endswith('/access/update')]), avant)
        # l'administrateur modifie l'invite dans Open WebUI : gardée, et la carte le dit
        self.o.modeles['axiorhub-avocat']['params']['system'] = 'Invite du cabinet DURAND'
        res = {r['etape']: r for r in CV.synchroniser(self.d)}
        self.assertEqual(self.o.modeles['axiorhub-avocat']['params']['system'], 'Invite du cabinet DURAND')
        self.assertTrue(res['modele']['modele']['systeme_garde'])
        self.assertIn('data-cv118-invite>Invite système modifiée par l’administrateur', CV.carte_admin_html(self.d, PREFIX))
        # retour à Ollama : connexion du moteur désactivée (gardée), « AxiorHub Avocat » rebasé, rien supprimé
        self.retour_ollama()
        CV.synchroniser(self.d)
        self.assertEqual(self.o.openai['OPENAI_API_BASE_URLS'][i], 'http://host.docker.internal:8888/v1')
        self.assertFalse(self.o.openai['OPENAI_API_CONFIGS'][str(i)]['enable'])
        self.assertEqual(self.o.modeles['axiorhub-avocat']['base_model_id'], 'qwen3.8:27b')
        self.assertEqual(self.o.modeles['axiorhub-avocat']['params']['system'], 'Invite du cabinet DURAND')
        self.assertIn(MODELE_MOTEUR, self.o.modeles)
        self.assertIn('data-cv118-moteur="ollama"', CV.carte_admin_html(self.d, PREFIX))

    def test_M5_ollama_desactivee_seulement_sur_choix_puis_reactivee(self):
        self.moteur('llama_server')
        out = self.appel('integrations', {'revision': '0', 'desactiver_ollama': True})
        self.assertEqual(out['code'], '200', out['body'])
        self.assertIn('appliqués dans Open WebUI', out['json']['message'])
        self.assertEqual(self.o.ollama['OLLAMA_API_CONFIGS']['0']['enable'], False)
        self.assertEqual(self.o.ollama['OLLAMA_BASE_URLS'], ['http://host.docker.internal:11434'])
        self.assertEqual(self.o.modeles['axiorhub-avocat']['params']['custom_params'],
                         {'chat_template_kwargs': '{"enable_thinking": false}'})                  # llama-server : pas d'outils intégrés à couper
        self.assertIn('llama-server n’a pas d’outils intégrés', CV.carte_admin_html(self.d, PREFIX))
        self.retour_ollama()
        CV.synchroniser(self.d)
        self.assertIs(self.o.ollama['OLLAMA_API_CONFIGS']['0']['enable'], True)

    def test_M5_modele_pas_encore_propose_base_gardee(self):
        CV.synchroniser(self.d)
        self.assertEqual(self.o.modeles['axiorhub-avocat']['base_model_id'], 'qwen3.8:27b')
        self.moteur('unsloth')
        self.o.par_connexion.clear()                                                        # Open WebUI ne propose pas encore le modèle
        res = {r['etape']: r for r in CV.synchroniser(self.d)}
        self.assertEqual(res['modele']['etat'], 'saute')
        self.assertIn('pas encore proposé par Open WebUI', res['modele']['detail'])
        self.assertEqual(self.o.modeles['axiorhub-avocat']['base_model_id'], 'qwen3.8:27b')

    def test_M5_adresse_vue_depuis_open_webui(self):
        self.assertEqual(R118.adresse_vue('http://127.0.0.1:8888'), 'http://host.docker.internal:8888/v1')
        self.assertEqual(R118.adresse_vue('http://moteur-local:8080'), 'http://moteur-local:8080/v1')
        self.assertEqual(R118.adresse_vue('http://127.0.0.1:8888', 'http://172.18.0.1:8888/v1'), 'http://172.18.0.1:8888/v1')
        out = self.appel('integrations', {'revision': '0', 'adresse_vue': 'http://u:p@hote.example.test:1'})
        self.assertEqual((out['code'], out['json']['error']), ('400', 'adresse_invalide'))

    def test_M3_qualification_preparee_activation_refusee_et_routes_reservees(self):
        with patch('agent.claude5675.available', lambda a: True):
            out = self.appel('integrations', {'revision': '0', 'proposer': True})
            self.assertEqual(out['code'], '200', out['body'])
            s = self.o.serveur(R118.SERVEUR_ID)
            self.assertEqual((s['url'], s['config']['enable']), (ORIGINE + PREFIX + '/claude/mcp', False))
            out = self.appel('qualifier-mcp')
            self.assertEqual(out['code'], '200', out['body'])
        points = {p['id']: p['etat'] for p in out['json']['points']}
        self.assertEqual(points, {'version': 'ok', 'verification': 'ok', 'connecteur': 'echec', 'retour': 'echec', 'outils': 'manuel', 'droits': 'manuel'})
        verifie = [c for _m, chemin, c in self.o.requetes if chemin == '/api/v1/configs/tool_servers/verify']
        self.assertEqual([(c['url'], c['auth_type'], c['key']) for c in verifie], [(ORIGINE + PREFIX + '/claude/mcp', 'oauth_2.1', '')])
        out = self.appel('integrations', {'revision': '2', 'proposer': True, 'qualifie': True})
        self.assertEqual((out['code'], out['json']['error']), ('409', 'qualification_incomplete'))
        self.assertFalse(self.o.serveur(R118.SERVEUR_ID)['config']['enable'])
        html = CV.carte_admin_html(self.d, PREFIX)
        self.assertIn('data-cv118-point="retour" data-cv118-point-etat="echec"', html)
        self.assertIn('n’admet aujourd’hui que les adresses de retour de Claude', html)
        self.assertEqual(self.appel('integrations', {'revision': '2'}, qui=AVOCAT)['code'], '403')
        self.assertEqual(self.appel('qualifier-mcp', qui=AVOCAT)['code'], '403')
        self.assertEqual(self.appel('integrations', {'revision': '0'})['code'], '409')       # vieil onglet

    def test_M3_proposition_refusee_sans_serveur_mcp(self):
        self.auth = dict(self.auth, poste=True)                                             # version poste : pas de serveur MCP d'AxiorHub
        out = self.appel('integrations', {'revision': '0', 'proposer': True})
        self.assertEqual((out['code'], out['json']['error']), ('409', 'serveur_non_disponible'))
        self.assertEqual(self.o.serveurs['TOOL_SERVER_CONNECTIONS'], [])

    def test_carte_sans_appel_et_traduite_sans_francais_restant(self):
        self.connecteurs()
        self.moteur('unsloth')
        CV.synchroniser(self.d)
        with patch('agent.claude5675.available', lambda a: True):
            self.appel('integrations', {'revision': '0', 'proposer': True})
            self.appel('qualifier-mcp')
        n = len(self.o.requetes)
        html = R118.carte_html(self.d, PREFIX)
        self.assertEqual(len(self.o.requetes), n)                                           # aucun appel à Open WebUI à l'affichage
        self.assertTrue(reste_francais(visibles(html)))                                     # page française : le détecteur voit le français
        for lang in ('en', 'de', 'es'):
            self.assertEqual(reste_francais(visibles(E.translate_html(html, lang))), [], lang)
        for code in list(R118.MESSAGES.values()) + list(R118.TEXTES.values()):
            for lang in ('en', 'de', 'es'):
                self.assertIsNotNone(E.phrase(code, E.dictionary(lang)), (lang, code))


class Configuration(unittest.TestCase):
    def test_configure_openwebui_memes_etapes_et_entrees_du_lot_m(self):
        import importlib.util
        from pathlib import Path
        racine = Path(__file__).resolve().parent.parent
        spec = importlib.util.spec_from_file_location('configure_openwebui_118', racine / 'configure-openwebui.py')
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        self.assertEqual(m.ETAPES, R.ETAPES)
        e = m.entrees118({'state_dir': ''}, {R118.CLE_CHOIX: {'proposer': True, 'url_serveur': ORIGINE + PREFIX + '/claude/mcp'}})
        self.assertEqual(e['serveur_mcp'], {'proposer': True, 'qualifie': False, 'url': ORIGINE + PREFIX + '/claude/mcp'})
        self.assertEqual((e['moteur']['actif'], e['_interdites']), (False, set()))


if __name__ == '__main__':
    unittest.main()
