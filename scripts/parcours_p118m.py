"""5.6.118 (lot M) : parcours P118m du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun réseau).

Faux Open WebUI 0.13.5 (``tests/faux_openwebui56118.FauxOWUI``) posé comme transport du client d'Open WebUI, dans le processus du banc (aucune
requête ne sort : l'adresse ``https://ia.example.test/`` n'est jamais jointe). Données : connecteur KERVILAC (jeton accepté), connecteur OAuth
« Agenda ZORVAL », source juridique Pappers (clé fictive), moteur local Unsloth retenu pour l'assistant (clé fictive), AxiorHub proposé comme
serveur d'outils MCP. Une synchronisation est faite, puis Paramètres › Open WebUI :
- « Connecteurs, AxiorHub et moteur local dans Open WebUI » : phrase M4 (clés des registres jamais recopiées), date de la dernière
  synchronisation, KERVILAC « Recopié, actif dans Open WebUI », Pappers « Reste dans AxiorHub », « À relier vous-même » avec l'adresse à
  saisir ;
- serveur MCP d'AxiorHub « Proposé, désactivé… » ; « Préparer la qualification » : points relevés (version 0.13.5 vérifiée, adresse de retour
  OAuth non admise) ;
- moteur local : Unsloth Studio retenu, adresse vue depuis Open WebUI, « enable_tools: false » ; « Désactiver la connexion Ollama » coché puis
  « Enregistrer et appliquer » : la connexion Ollama du faux Open WebUI est désactivée (jamais supprimée) ;
- aucune clé (moteur, registre, jeton) dans la page ; aucune clé de registre dans les requêtes reçues par le faux Open WebUI ;
- captures 1920 × 1080 et 390 px ; aucun défilement horizontal ; aucune erreur JavaScript ni requête hors du banc.
"""
import json
from pathlib import Path
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
OWUI = 'https://ia.example.test/'
CLE_MOTEUR = 'sk' + '-unsloth-fictif-0123456789'          # clé fictive, assemblée (analyse des secrets du dépôt)
MODELE = 'Qwen3.5-9B-Q4_K_M'
JETON = 'jeton-kervilac-fictif-banc-1'
REGISTRES = ('cle-pappers-fictive-KERVILAC-banc', 'jeton-pappers-mcp-fictif-banc')
URL_SERVEUR = 'https://cabinet.example.test/agent-courriel/claude/mcp'
SANS_DEFILEMENT = '() => document.documentElement.scrollWidth <= window.innerWidth + 1'


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _semer(banc):
    from agent import conversations56112 as CV, moteur56118 as M, openwebui_integrations56118 as R118
    from agent.vault567 import write
    with banc.desk() as d:
        etat = d.c['state_dir']
        d.setting('workstation:url:openwebui', OWUI)
        write(CV._chemin_cle_admin(d), 'cle-fictive-administrateur-banc', limit=512)
        d.setting(CV.ACCORD, {'cles': True})
        write(Path(etat) / 'vault' / 'connexions5652' / 'pappers' / 'api_key.secret', REGISTRES[0])
        items = {'lawve-kervilac': {'id': 'lawve-kervilac', 'kind': 'connector', 'enabled': True, 'endpoint': 'https://kervilac.example.test/mcp',
                                    'auth_type': 'bearer', 'name': 'KERVILAC MCP',
                                    'secret_file': write(Path(etat) / 'vault' / 'extensions' / 'kervilac.secret', JETON)},
                 'lawve-agenda': {'id': 'lawve-agenda', 'kind': 'connector', 'enabled': True, 'endpoint': 'https://agenda.example.test/mcp',
                                  'auth_type': 'oauth2', 'name': 'Agenda ZORVAL'},
                 'lawve-pappers': {'id': 'lawve-pappers', 'kind': 'connector', 'enabled': True, 'endpoint': 'https://mcp.pappers.fr/mcp',
                                   'auth_type': 'bearer', 'name': 'Pappers', 'provider': 'pappers_mcp',
                                   'secret_file': write(Path(etat) / 'vault' / 'extensions' / 'pappers.secret', REGISTRES[1])}}
        for k, v in items.items():
            d.setting('lawve:item:' + k, v)
        M.enregistrer(d, {'famille': 'unsloth', 'adresse': 'http://127.0.0.1:8888', 'cle': CLE_MOTEUR, 'modele': MODELE, 'active': True}, 'banc')
        d.setting('ai:choix_modele56109', {'version': 1, 'fonctions': {'assistant': {'connexion': 'moteur_local', 'modele': MODELE,
                                                                                    'origine': 'explicite', 'contexte': 'normal'}}})
        d.setting(R118.CLE_CHOIX, dict(R118.CHOIX_DEFAUT, proposer=True, url_serveur=URL_SERVEUR, revision=1))
        CV.synchroniser(d)


def _section(p):
    p.locator('#cv118-openwebui').scroll_into_view_if_needed()
    return p.locator('#cv118-openwebui')


def p118m_openwebui(banc, s):
    nav = _nav()
    sys.path.insert(0, str(ROOT / 'tests'))
    from faux_openwebui56118 import FauxOWUI
    from agent import openwebui_reglage56112 as R
    sortie = Path(getattr(banc, 'sortie', '.') or '.')
    sortie.mkdir(parents=True, exist_ok=True)
    faux = FauxOWUI(modeles=('banc-local',))
    faux.proprietaires = {'banc-local': 'ollama'}
    faux.audio_500 = False
    faux.par_connexion['http://host.docker.internal:8888/v1'] = (CLE_MOTEUR, (MODELE,))
    ollama = R.vu_depuis_conteneur(banc.config['ollama']['url'])               # Ollama du banc, vu depuis le conteneur d'Open WebUI
    faux.ollama = {'ENABLE_OLLAMA_API': True, 'OLLAMA_BASE_URLS': [ollama], 'OLLAMA_API_CONFIGS': {}}
    rustine = patch.object(R.Client, 'TRANSPORT', faux)
    rustine.start()
    try:
        _semer(banc)
        verifier(faux.serveur('axiorhub-lawve-kervilac') and faux.serveur('axiorhub.pilote'), 'P118m : serveurs d’outils non créés par la synchronisation')
        s.connecter()
        p = s.page
        p.set_viewport_size({'width': 1920, 'height': 1080})
        s.aller('/parametres?rubrique=openwebui')
        sec = _section(p)
        texte = sec.inner_text()
        for attendu in ('Connecteurs, AxiorHub et moteur local dans Open WebUI', 'ne sont jamais recopiées dans Open WebUI', 'Dernière synchronisation',
                        'KERVILAC MCP', 'Recopié, actif dans Open WebUI', 'Reste dans AxiorHub', 'À relier vous-même dans Open WebUI',
                        'https://agenda.example.test/mcp', 'Proposé, désactivé tant que la qualification n’est pas faite', 'Moteur local retenu',
                        'Unsloth Studio', 'http://host.docker.internal:8888/v1', 'enable_tools: false', 'Clé : lue au coffre d’AxiorHub, jamais affichée.'):
            verifier(attendu in texte, 'P118m : « %s » absent de la carte : %r' % (attendu, texte[:1500]))
        contenu = p.content()
        for cle in (CLE_MOTEUR, JETON) + REGISTRES:
            verifier(cle not in contenu, 'P118m : une clé apparaît dans la page')
        verifier(p.evaluate(SANS_DEFILEMENT), 'P118m : défilement horizontal (1920 × 1080)')
        s.propre('Paramètres › Open WebUI, lot M (1920 × 1080)')
        nav.envoyer(p, '/m56112/conversations/qualifier-mcp', lambda: sec.locator('form[data-api="m56112/conversations/qualifier-mcp"] button').click(),
                    'Préparer la qualification')
        sec = _section(p)
        points = sec.locator('[data-cv118-points] li')
        verifier(points.count() == 6, 'P118m : points de qualification absents (%d)' % points.count())
        verifier(sec.locator('[data-cv118-point="version"][data-cv118-point-etat="ok"]').count() == 1, 'P118m : version 0.13.5 non vérifiée')
        verifier(sec.locator('[data-cv118-point="retour"][data-cv118-point-etat="echec"]').count() == 1, 'P118m : adresse de retour OAuth jugée admise')
        s.propre('Qualification préparée')
        sec.locator('input[name="desactiver_ollama"]').check()
        nav.envoyer(p, '/m56112/conversations/integrations', lambda: sec.locator('form[data-api="m56112/conversations/integrations"] button[type=submit]').click(),
                    'Enregistrer et appliquer')
        verifier(faux.ollama['OLLAMA_API_CONFIGS'].get('0', {}).get('enable') is False, 'P118m : connexion Ollama non désactivée sur choix')
        verifier(faux.ollama['OLLAMA_BASE_URLS'] == [ollama], 'P118m : connexion Ollama supprimée ou modifiée')
        sec = _section(p)
        verifier('Connexion Ollama : désactivée (choix de l’administrateur), jamais supprimée.' in sec.inner_text(), 'P118m : état d’Ollama non affiché')
        verifier(not [c for c in REGISTRES if c in json.dumps(faux.requetes, ensure_ascii=False)], 'P118m : clé de registre envoyée à Open WebUI')
        verifier(sec.locator('input[name="desactiver_ollama"]').is_checked(), 'P118m : choix non gardé après rechargement')
        s.propre('Choix appliqué dans Open WebUI')
        sec.screenshot(path=str(sortie / 'P118m-openwebui-1920.png'))
        p.set_viewport_size({'width': 390, 'height': 844})
        s.aller('/parametres?rubrique=openwebui')
        sec = _section(p)
        verifier(p.evaluate(SANS_DEFILEMENT), 'P118m : défilement horizontal (390 px)')
        sec.screenshot(path=str(sortie / 'P118m-openwebui-390.png'))
        s.propre('Paramètres › Open WebUI, lot M (390 px)')
    finally:
        rustine.stop()


PARCOURS = (('P118m', 'Paramètres › Open WebUI (lot M) : connecteurs recopiés et leur état, OAuth à relier, clés des registres jamais recopiées, '
                      'AxiorHub serveur MCP et qualification, moteur local et Ollama désactivée sur choix (1920, 390 px)', p118m_openwebui),)
