"""5.6.117 (lot M) : parcours P117Ma et P117Mb du banc ``scripts/parcours-navigateur.py`` — écrans propres au poste macOS, sur un Mac
SIMULÉ (vrai navigateur, données fictives, aucun réseau, aucun Ollama ni Open WebUI réel).

Le banc tourne sous Windows ou Linux : le parcours remplace seulement la réponse à « sur quel système suis-je ? »
(``agent.macos56117.plateforme_poste``) et, pour la machine, une sonde fictive (``tests/faux_ollama56108.FausseSonde``).

- P117Ma — Paramètres › IA, « Configurer l'IA locale » sur un Mac : Ollama absent → « n'est pas installé sur ce Mac », lien du site
  officiel, aucune commande Ubuntu (ni ``apt``, ni ``curl … | sh``, ni ``systemctl``) ; Ollama installé mais arrêté → « ouvrez
  l'application Ollama (dossier Applications) », toujours aucune commande Linux ; aucun code interne à l'écran ; 390 px sans
  défilement horizontal, thème sombre.
- P117Mb — Paramètres › Open WebUI, carte « Open WebUI sur ce poste » sur un Mac : fonction sans équivalent macOS dite à l'écran
  (message clair, renvoi vers l'Open WebUI du cabinet), aucun bouton « Installer Open WebUI sur ce poste » ; 390 px, thème sombre.
Lancement seul : ``python scripts/parcours_p117m.py [--navigateur msedge|chromium|webkit] [--sortie DOSSIER]``.
"""
from pathlib import Path
import json
import re
import socket
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
NAV = None
SANS_DEFILEMENT = 'document.documentElement.scrollWidth <= window.innerWidth + 1'
CODE_BRUT = re.compile(r'\b[a-z]+_[a-z_]{3,}\b')
LINUX = ('apt-get', 'systemctl', 'install.sh', 'sudo ')


def _nav():
    if NAV is not None:
        return NAV
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _port_ferme():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def _ollama_injoignable(banc):
    """Adresse d'Ollama réglée sur un port local fermé : « cet ordinateur », jamais joignable, aucun vrai Ollama appelé."""
    from agent.common import private_json
    cfg = json.loads(Path(banc.config_path).read_text(encoding='utf-8'))
    cfg['ollama'] = {**(cfg.get('ollama') or {}), 'url': 'http://127.0.0.1:%d' % _port_ferme()}
    private_json(Path(banc.config_path), cfg)


def _petit_et_sombre(s, selecteur, lieu):
    p = s.page
    p.set_viewport_size({'width': 390, 'height': 844})
    p.emulate_media(color_scheme='dark')
    p.wait_for_timeout(300)
    verifier(p.evaluate(SANS_DEFILEMENT), '%s : défilement horizontal à 390 px' % lieu)
    p.locator(selecteur).screenshot(path=str(Path(_nav_sortie(s)) / ('%s-390-sombre.png' % lieu.split(' ')[0])))
    p.emulate_media(color_scheme='light')
    p.set_viewport_size({'width': 1366, 'height': 900})


def _nav_sortie(s):
    return getattr(s.banc, 'sortie', None) or '.'


def _detection(p):
    p.evaluate("(() => { const s = document.getElementById('ia-locale56108'); const d = s && s.closest('details'); if (d) d.open = true; })()")
    p.wait_for_function("() => { const n = document.getElementById('l108-detection'); return !!n && n.innerText.indexOf('Recherche') < 0 "
                        "&& n.innerText.trim().length > 0; }", timeout=20000)
    return p.locator('#l108-detection').inner_text()


def p117ma_ia_locale_mac(banc, s):
    sys.path.insert(0, str(ROOT / 'tests'))
    from faux_ollama56108 import FausseSonde
    from agent import ia_locale56108 as L, macos56117 as M
    p = s.page
    _ollama_injoignable(banc)
    etat = {'trouve': False}
    rustines = [patch.object(M, 'plateforme_poste', lambda: 'macos'), patch.object(L, 'CANDIDATS', ()),
                patch.object(L, 'Sonde', lambda *a, **k: FausseSonde(plateforme='macos', ram=16.0, coeurs=8, trouve=etat['trouve']))]
    for r in rustines:
        r.start()
    L._SONDES.clear()
    try:
        s.connecter()
        s.aller('/parametres?rubrique=ia')
        texte = _detection(p)
        verifier('Ollama absent' in texte and 'pas installé sur ce Mac' in texte, 'Mac sans Ollama : %r' % texte[:400])
        verifier(p.locator('#l108-detection a[href^="https://ollama.com/"]').count() == 1, 'lien du site officiel absent')
        verifier(not any(x in texte for x in LINUX) and 'curl' not in texte, 'commande Linux montrée sur un Mac : %r' % texte[:400])
        verifier(not CODE_BRUT.search(texte), 'code interne à l’écran : %r' % CODE_BRUT.search(texte).group(0) if CODE_BRUT.search(texte) else '')
        s.propre('IA locale, Mac sans Ollama')
        _petit_et_sombre(s, '#l108-detection', 'P117Ma absent')

        etat['trouve'] = True
        L._SONDES.clear()
        s.aller('/parametres?rubrique=ia')
        texte = _detection(p)
        verifier('installé, arrêté' in texte and 'ouvrez l’application Ollama' in texte, 'Mac avec Ollama arrêté : %r' % texte[:400])
        verifier(not any(x in texte for x in LINUX), 'commande Linux montrée sur un Mac : %r' % texte[:400])
        verifier(not CODE_BRUT.search(texte), 'code interne à l’écran (Ollama arrêté)')
        s.propre('IA locale, Mac avec Ollama arrêté')
        _petit_et_sombre(s, '#l108-detection', 'P117Ma arrete')
    finally:
        for r in rustines:
            r.stop()
        L._SONDES.clear()


def p117mb_openwebui_mac(banc, s):
    from agent import macos56117 as M, openwebui_poste56114 as P
    p = s.page
    s.connecter()
    with patch.object(M, 'plateforme_poste', lambda: 'macos'), patch.object(P, 'est_poste', lambda auth: True):
        s.aller('/parametres?rubrique=openwebui')
        p.wait_for_selector('#openwebui-poste56114', state='attached', timeout=15000)
        carte = p.inner_text('#openwebui-poste56114')
        verifier(p.locator('#owp114-macos').count() == 1, 'message « sans équivalent macOS » absent : %r' % carte[:400])
        verifier('pas encore proposé sous macOS' in carte and 'Open WebUI du cabinet' in carte, 'message macOS : %r' % carte[:400])
        verifier(p.locator('#openwebui-poste56114 details.owp114-installer').count() == 0, 'bouton d’installation montré sur un Mac')
        verifier(not CODE_BRUT.search(carte), 'code interne à l’écran : %r' % carte[:300])
        p.locator('#owp114-macos').scroll_into_view_if_needed()
        s.propre('Open WebUI du poste sur un Mac')
        _petit_et_sombre(s, '#openwebui-poste56114', 'P117Mb openwebui')


PARCOURS = (('P117Ma', 'Mac simulé : Configurer l’IA locale (Ollama absent puis arrêté, aucune commande Linux, 390 px, sombre)', p117ma_ia_locale_mac),
            ('P117Mb', 'Mac simulé : Open WebUI sur ce poste dit « pas encore proposé sous macOS » (aucun bouton d’installation, 390 px, sombre)',
             p117mb_openwebui_mac))


def main(argv=None):
    """Lancement seul : banc chargé comme module, parcours ajoutés s'ils n'y sont pas déjà."""
    global NAV
    import argparse
    import importlib.util
    import tempfile
    parser = argparse.ArgumentParser()
    parser.add_argument('--sortie', default=str(Path(tempfile.gettempdir()) / 'axiorhub-parcours-p117m'))
    parser.add_argument('--navigateur', default='chromium')
    args = parser.parse_args(argv)
    sys.path.insert(0, str(ROOT))
    sys.path.insert(0, str(ROOT / 'scripts'))
    spec = importlib.util.spec_from_file_location('parcours_navigateur', str(ROOT / 'scripts' / 'parcours-navigateur.py'))
    NAV = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(NAV)
    connus = {i for i, _, _ in NAV.PARCOURS}
    NAV.PARCOURS = NAV.PARCOURS + tuple(x for x in PARCOURS if x[0] not in connus)
    return NAV.lancer(args.navigateur, args.sortie, tuple(i for i, _, _ in PARCOURS))


if __name__ == '__main__':
    sys.exit(main())
