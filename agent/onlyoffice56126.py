"""5.6.126 (lot OO) : panneau AxiorHub dans ONLYOFFICE et Euro-Office (plugin VISIBLE, à côté du complément Word).

Existant : éditeur intégré (``office440``, moteurs onlyoffice et euro-office) et plugin d'arrière-plan (``office5684``, pont d'édition).
Ajout : un plugin visible, panneau latéral, au format des plugins ONLYOFFICE (``config.json``, ``index.html``, ``code.js``, icône) :

- le panneau affiche l'interface compacte d'AxiorHub (page ``/mobile`` de CE serveur : « À relire », « Confiez un travail ») ;
- deux gestes dans le document : « Copier la sélection » (texte sélectionné → zone du panneau, pour le confier à AxiorHub) et
  « Insérer au curseur » (texte de la zone → document, à l'endroit du curseur, en modification suivie si le suivi est actif) ;
- rien ne part ailleurs que vers ce serveur AxiorHub.

**Paquet** ``axiorhub-plugin-onlyoffice-<version>.plugin`` (archive zip, fichiers à la racine), joint à la publication avec son empreinte et
sa signature (``scripts/build-plugin-onlyoffice.py``) ; l'adresse du serveur est écrite à l'installation (marque ``{{AXIORHUB_BASE}}``).

**Installation d'un clic** (avocat, administrateur ; poste où tourne AxiorHub) : ONLYOFFICE Desktop lit les plugins du dossier
``sdkjs-plugins`` de l'utilisateur (Windows ``%LOCALAPPDATA%\\ONLYOFFICE\\DesktopEditors\\data\\sdkjs-plugins``, macOS
``~/Library/Application Support/asc.onlyoffice.ONLYOFFICE/data/sdkjs-plugins``, Linux ``~/.local/share/onlyoffice/desktopeditors/sdkjs-plugins``),
dans un dossier nommé d'après le GUID. **Euro-Office Desktop** ne lit aujourd'hui que le dossier d'installation (droits administrateur ;
Euro-Office/DesktopEditors, ticket 128, refonte des plugins en cours) : la procédure est affichée, AxiorHub ne demande jamais d'élévation.
**Serveur de documents** (ONLYOFFICE Docs, Euro-Office serveur) : procédure pour l'administrateur (dossier ``sdkjs-plugins`` du serveur).
"""
from datetime import datetime, timezone
from html import escape as e
import io
import json
import os
from pathlib import Path
import shutil
import sys
import zipfile

from .common import Stop

GUID = 'asc.{6a1e2c3d-56f1-4b26-9a12-0f5612600126}'
DOSSIER_GUID = GUID[4:]
PAQUET = 'axiorhub-plugin-onlyoffice-{v}.plugin'
ROLES = ('administrateur', 'avocat')
ETAT = 'onlyoffice56126:etat'
MARQUE = '{{AXIORHUB_BASE}}'
ICONE = Path(__file__).resolve().parent / 'office5684' / 'icon.png'

CONFIG = {'name': 'AxiorHub', 'nameLocale': {'fr': 'AxiorHub', 'de': 'AxiorHub', 'es': 'AxiorHub'}, 'guid': GUID, 'version': '0.0.0',
          'variations': [{'description': 'AxiorHub : travail confié, brouillons à relire, sélection copiée et texte inséré au curseur.',
                          'descriptionLocale': {'fr': 'AxiorHub : travail confié, brouillons à relire, sélection copiée et texte inséré au curseur.'},
                          'url': 'index.html', 'icons': ['icon.png', 'icon.png'], 'isViewer': False, 'EditorsSupport': ['word', 'cell', 'slide'],
                          'isVisual': True, 'isModal': False, 'isInsideMode': True, 'initDataType': 'none', 'initData': '', 'isUpdateOleOnResize': False,
                          'buttons': []}]}
INDEX = '''<!DOCTYPE html>
<html lang="fr"><head><meta charset="utf-8"><title>AxiorHub</title>
<script src="../v1/plugins.js"></script>
<script>if (!window.Asc || !window.Asc.plugin) { document.write('<script src="https://onlyoffice.github.io/sdkjs-plugins/v1/plugins.js"><\\/script>'); }</script>
<script src="code.js"></script>
<style>body{margin:0;font:13px system-ui,sans-serif;display:flex;flex-direction:column;height:100vh}#outils{padding:6px;border-bottom:1px solid #ccc}
#outils button{margin:2px 4px 2px 0}textarea{width:100%;box-sizing:border-box;height:70px}iframe{flex:1;border:0;width:100%}</style></head>
<body><div id="outils"><button type="button" id="copier">Copier la sélection</button><button type="button" id="inserer">Insérer au curseur</button>
<textarea id="zone" aria-label="Texte à confier ou à insérer" placeholder="Sélection copiée, ou texte à insérer dans le document"></textarea></div>
<iframe id="axiorhub" title="AxiorHub" src="{{AXIORHUB_BASE}}/mobile"></iframe></body></html>
'''
CODE = '''(function (window) {
  // AxiorHub 5.6.126 (lot OO) : copier la sélection dans la zone ; insérer le texte de la zone au curseur. Rien n'est envoyé ailleurs.
  window.Asc.plugin.init = function () {
    document.getElementById('copier').onclick = function () {
      window.Asc.plugin.executeMethod('GetSelectedText', [{ Numbering: false, Math: false, TableCellSeparator: '\\n', ParaSeparator: '\\n' }], function (t) {
        document.getElementById('zone').value = t || '';
      });
    };
    document.getElementById('inserer').onclick = function () {
      var t = document.getElementById('zone').value;
      if (t) { window.Asc.plugin.executeMethod('PasteText', [t]); }
    };
  };
  window.Asc.plugin.button = function () { this.executeCommand('close', ''); };
})(window);
'''
NOTICE = ('AxiorHub — panneau pour ONLYOFFICE et Euro-Office\n\nInstallation d’un clic depuis AxiorHub (page « Panneau ONLYOFFICE ») pour ONLYOFFICE '
          'Desktop. Manuellement : décompresser ce paquet dans un dossier nommé %s, placé dans le dossier sdkjs-plugins de l’éditeur (utilisateur pour '
          'ONLYOFFICE Desktop ; dossier d’installation pour Euro-Office Desktop ; serveur de documents pour ONLYOFFICE Docs), puis remplacer %s dans '
          'index.html par l’adresse de votre serveur AxiorHub.\n' % (DOSSIER_GUID, MARQUE))


def construire_paquet(version):
    """Paquet publié (adresse du serveur à remplir à l'installation) ; octets identiques d'un appel à l'autre."""
    config = dict(CONFIG, version=str(version))
    fichiers = {'config.json': json.dumps(config, ensure_ascii=False, indent=2), 'index.html': INDEX, 'code.js': CODE, 'LISEZMOI.txt': NOTICE}
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        for nom in sorted(fichiers):
            info = zipfile.ZipInfo(nom, date_time=(2026, 12, 18, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, fichiers[nom].encode('utf-8'))
        info = zipfile.ZipInfo('icon.png', date_time=(2026, 12, 18, 0, 0, 0))
        z.writestr(info, ICONE.read_bytes() if ICONE.exists() else b'')
    return out.getvalue()


def lire_paquet(raw):
    try:
        z = zipfile.ZipFile(io.BytesIO(raw))
        fichiers = {n: z.read(n) for n in z.namelist() if '/' not in n and '\\' not in n and n in ('config.json', 'index.html', 'code.js', 'icon.png', 'LISEZMOI.txt')}
        if json.loads(fichiers['config.json'].decode('utf-8')).get('guid') != GUID or MARQUE.encode() not in fichiers['index.html']:
            raise Stop('paquet_invalide')
    except (zipfile.BadZipFile, KeyError, ValueError):
        raise Stop('paquet_invalide') from None
    return fichiers


def remplir(fichiers, base):
    base = str(base or '').rstrip('/')
    if not (base.startswith('http://127.0.0.1') or base.startswith('http://localhost') or base.startswith('https://')):
        raise Stop('adresse_invalide')
    return dict(fichiers, **{'index.html': fichiers['index.html'].replace(MARQUE.encode(), e(base, quote=True).encode())})


def dossier_utilisateur(plateforme=None, env=None):
    plateforme = plateforme or sys.platform
    env = env if env is not None else os.environ
    if plateforme.startswith('win'):
        racine = env.get('LOCALAPPDATA')
        return Path(racine) / 'ONLYOFFICE' / 'DesktopEditors' / 'data' / 'sdkjs-plugins' if racine else None
    if plateforme == 'darwin':
        return Path.home() / 'Library' / 'Application Support' / 'asc.onlyoffice.ONLYOFFICE' / 'data' / 'sdkjs-plugins'
    return Path.home() / '.local' / 'share' / 'onlyoffice' / 'desktopeditors' / 'sdkjs-plugins'


def installer(desk, owner, role, env, prefix, fetch=None, cible=None):
    if role not in ROLES:
        raise Stop('role_insuffisant')
    from .complement_word56126 import plateforme, telecharger_paquet
    if not plateforme() and cible is None:
        raise Stop('complement_poste_seulement')
    from .maj5661 import installed_version
    from .office5636 import base_office
    version = installed_version()
    fichiers = remplir(lire_paquet(telecharger_paquet(desk, version, fetch, nom=PAQUET.format(v=version))), base_office(desk, env, prefix))
    racine = cible or dossier_utilisateur()
    if racine is None:
        raise Stop('dossier_onlyoffice_introuvable')
    dossier = Path(racine) / DOSSIER_GUID
    dossier.mkdir(parents=True, exist_ok=True)
    for nom, data in fichiers.items():
        (dossier / nom).write_bytes(data)
    st = {'chemin': str(dossier), 'version': version, 'le': datetime.now(timezone.utc).replace(microsecond=0).isoformat(), 'par': owner}
    desk.setting(ETAT, st)
    desk.audit('onlyoffice56126_installe', {'version': version})
    return {'ok': True, 'message': 'Panneau installé dans ONLYOFFICE Desktop : rouvrez l’éditeur ; « AxiorHub » apparaît dans l’onglet Modules complémentaires.',
            'etat': st}


def retirer(desk, owner, role):
    if role not in ROLES:
        raise Stop('role_insuffisant')
    st = desk.settings(ETAT, {}) or {}
    chemin = Path(str(st.get('chemin') or ''))
    if st.get('chemin') and chemin.name == DOSSIER_GUID and (chemin / 'config.json').exists():   # seulement le dossier posé par AxiorHub
        shutil.rmtree(chemin)
    desk.setting(ETAT, {})
    desk.audit('onlyoffice56126_retire', {})
    return {'ok': True, 'message': 'Panneau retiré d’ONLYOFFICE Desktop.'}


def page_html(desk, prefix, env, role):
    from .office5636 import base_office
    st = desk.settings(ETAT, {}) or {}
    base = base_office(desk, env or {}, prefix)
    boutons = ''
    if role in ROLES:
        boutons = ('<button type="button" class="ax-btn m5-post" data-api="m5636/office/installer-dans-onlyoffice">Installer dans ONLYOFFICE Desktop</button>'
                   + (' <button type="button" class="ax-btn ghost m5-post" data-api="m5636/office/retirer-de-onlyoffice">Retirer</button>' if st else ''))
    etat = ('<p class="vf-note">Installé le %s (version %s).</p>' % (e(str(st.get('le', ''))[:10]), e(str(st.get('version', '')))) if st else '')
    return ('<h1>Panneau ONLYOFFICE et Euro-Office</h1><p class="ax-muted">AxiorHub dans l’éditeur : « À relire » et « Confiez un travail », la '
            'sélection copiée pour être confiée, un texte inséré au curseur. Le panneau ne parle qu’à ce serveur AxiorHub (<code>%s</code>).</p>'
            '<section class="ax-card"><h2>ONLYOFFICE Desktop (ce poste)</h2>%s%s</section>'
            '<section class="ax-card"><h2>Euro-Office Desktop</h2><p>Euro-Office ne lit aujourd’hui que les modules placés dans son dossier '
            'd’installation : une personne disposant des droits d’administrateur de l’ordinateur décompresse le paquet '
            '<code>%s</code> (publication GitHub de cette version) dans <code>C:\\Program Files\\Euro-Office\\DesktopEditors\\editors\\sdkjs-plugins\\%s</code>, '
            'puis remplace <code>%s</code> par <code>%s</code> dans <code>index.html</code>. AxiorHub ne demande jamais ces droits.</p></section>'
            '<section class="ax-card"><h2>Serveur de documents (ONLYOFFICE Docs, Euro-Office)</h2><p>L’administrateur du serveur copie le même '
            'dossier dans le répertoire <code>sdkjs-plugins</code> du serveur de documents (par exemple <code>/var/www/onlyoffice/documentserver/sdkjs-plugins/</code>), '
            'puis redémarre le service. L’adresse d’AxiorHub doit alors être en HTTPS.</p></section>'
            % (e(base), etat, boutons, e(PAQUET.format(v='<version>')), e(DOSSIER_GUID), e(MARQUE), e(base)))
