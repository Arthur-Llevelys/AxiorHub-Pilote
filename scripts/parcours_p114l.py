"""5.6.114 (lot L4) : parcours P114l du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun réseau, **faux uv
et faux Open WebUI** : rien n'est téléchargé ni installé par ce parcours ; l'essai réel est décrit dans le CHANGELOG 5.6.114).

P114l-openwebui-poste :
- le banc est une version serveur : la carte « Open WebUI sur ce poste » n'y apparaît pas (vérifié d'abord) ; le parcours déclare ensuite
  le banc « poste » (``openwebui_poste56114.est_poste`` remplacée) et remplace ``_lancer`` (faux uv), ``_telecharger`` (fausse archive d'uv,
  empreinte vérifiée), ``sonde`` (faux superviseur : l'instance répond quand elle est choisie), le client d'Open WebUI (faux : compte, clé)
  et le réglage complet (relevé) ;
- Paramètres › Open WebUI : carte en tête de la rubrique, choix « Open WebUI du cabinet (serveur) » coché, « Open WebUI de ce poste »
  grisé ; « Installer Open WebUI sur ce poste » déplie l'annonce (taille, durée, emplacement, téléchargements) ; rien ne part avant
  « Confirmer l'installation » ;
- clic : étapes suivies par ``v56114-openwebui-poste.js``, page rechargée à la fin : Open WebUI de la version livrée (``VERSION``), adresse 127.0.0.1, compte local,
  choix « Open WebUI de ce poste » coché, boutons « Régler à nouveau », « Exporter les conversations », « Désinstaller… » ;
- retour à « Open WebUI du cabinet (serveur) », puis désinstallation (confirmation acceptée) : programmes retirés, données gardées ;
- thèmes clair et sombre, aucun défilement horizontal à 375 × 812 ; aucune erreur JavaScript ni CSP, aucune requête externe.
Lancement seul : ``python scripts/parcours_p114l.py [--navigateur msedge] [--sortie DOSSIER]``.
"""
from pathlib import Path
import hashlib
import io
import sys
import time
import zipfile
from parcours_delai import facteur as _facteur_delai   # noqa: E402 — 5.6.119 (lot 0, 0.9) : délais × AXIORHUB_FACTEUR_DELAI

ROOT = Path(__file__).resolve().parent.parent
NAV = None
SANS_DEFILEMENT = 'document.documentElement.scrollWidth <= window.innerWidth + 1'
CARTE = '#openwebui-poste56114'


def _nav():
    if NAV is not None:
        return NAV
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def attendre(p, condition, delai):
    fin, texte = time.monotonic() + delai * _facteur_delai(), ''
    while time.monotonic() < fin:
        try:
            texte = p.inner_text(CARTE, timeout=2000)
            if condition(texte):
                return texte
        except Exception:   # noqa: BLE001 — rechargement en cours : on relit
            pass
        time.sleep(0.3)
    verifier(False, 'attente dépassée ; carte : %s' % texte[:400])


def p114l_openwebui_poste(banc, s):
    from unittest.mock import patch
    from agent import openwebui_poste56114 as P, openwebui_reglage56112 as R
    p = s.page
    p.on('dialog', lambda d: d.accept())
    p.set_viewport_size({'width': 1366, 'height': 900})
    s.connecter()
    s.aller('/parametres?rubrique=openwebui')
    verifier(p.locator(CARTE).count() == 0, 'version serveur : la carte ne doit pas apparaître')
    s.propre('version serveur : pas de carte')

    tampon = io.BytesIO()
    with zipfile.ZipFile(tampon, 'w') as z:
        z.writestr('uv.exe', b'MZ faux uv du banc')
    archive = tampon.getvalue()
    appels, reglages, comptes = [], [], {}

    def faux_uv(args, env, delai, journal, cwd):
        args = [str(a) for a in args]
        appels.append(args[1])
        if args[1] == 'venv':
            py = P.python_env(cwd, Path(args[-1]).name)
            py.parent.mkdir(parents=True, exist_ok=True)
            py.write_text('faux')
        elif args[1] == 'pip':
            env_dir = Path(args[args.index('--python') + 1]).parent.parent
            exe = P.executable(cwd, env_dir.name)
            exe.parent.mkdir(parents=True, exist_ok=True)
            exe.write_text('faux')
        time.sleep(0.6)                         # étapes visibles dans la carte
        return 0

    def sonde(port, delai=3):
        e = P.lire_etat(P.racine_de(banc_state['dir']))
        return bool(e['installe'] and e['choix'] == 'poste' and e['service'] == 'marche')

    class Faux:
        recoit_cle = True

        def __call__(self, methode, chemin, corps, cle):
            if chemin == '/api/v1/auths/signup':
                comptes[corps['email']] = corps['password']
                return 200, {'token': 'jwt-banc-' + 'a' * 30, 'role': 'admin'}
            if chemin == '/api/v1/auths/signin':
                return (200, {'token': 'jwt-banc-' + 'b' * 30, 'role': 'admin'}) if comptes.get(corps['email']) == corps['password'] else (400, None)
            if chemin == '/api/v1/auths/api_key':
                return (404, None) if methode == 'GET' else (200, {'api_key': 'cle-api-fictive-du-banc-0123456789'})
            if chemin == '/api/v1/chats/all':
                return 200, [{'id': 'c1', 'title': 'Dossier DOS-001 — DURAND'}]
            return 200, {}

    def regler(client, entrees, etapes=R.ETAPES, journal=None):
        reglages.append((client.p.geturl(), entrees['api_url']))
        return [{'etape': x, 'etat': 'fait', 'detail': 'ok'} for x in etapes]
    with banc.desk() as d:
        banc_state = {'dir': d.c['state_dir']}
    empreinte = ('uv-x86_64-pc-windows-msvc.zip', len(archive), hashlib.sha256(archive).hexdigest())
    with patch.object(P, 'est_poste', lambda auth: True), patch.object(P, '_lancer', faux_uv), \
            patch.object(P, '_telecharger', lambda url, limite: archive), patch.object(P, 'sonde', sonde), \
            patch.object(P, 'plateforme', lambda: ('windows', 'x86_64')), patch.object(P, 'WINDOWS', True), \
            patch.dict(P.UV_ARCHIVES, {('windows', 'x86_64'): empreinte}), patch.object(R.Client, 'TRANSPORT', Faux()), \
            patch.object(R, 'regler', regler), patch.object(P, '_pause', lambda sec: time.sleep(0.2)):
        s.aller('/parametres?rubrique=openwebui')
        p.wait_for_selector(CARTE, state='attached')
        texte = p.inner_text(CARTE)
        (Path(banc.sortie) / 'P114l-carte.html').write_text(p.inner_html(CARTE), encoding='utf-8')
        verifier('Open WebUI sur ce poste' in texte and 'Open WebUI du cabinet (serveur)' in texte, 'carte : texte inattendu (%s)' % texte[:300])
        verifier(p.is_checked('%s input[name=choix][value=serveur]' % CARTE), 'choix serveur non coché par défaut')
        verifier(p.is_disabled('%s input[name=choix][value=poste]' % CARTE), '« Open WebUI de ce poste » cliquable avant installation')
        ordre = p.evaluate("""() => { const c = document.getElementById('openwebui-poste56114'), a = document.getElementById('cv112-openwebui');
          return !!(c && a && (c.compareDocumentPosition(a) & Node.DOCUMENT_POSITION_FOLLOWING)); }""")
        verifier(ordre, 'la carte n’est pas en tête de la rubrique')
        verifier(not p.locator('%s form[data-api$="installer"] button' % CARTE).is_visible(), 'confirmation visible avant l’annonce')
        p.click('%s details.owp114-installer > summary' % CARTE)
        annonce = p.inner_text('%s details.owp114-installer' % CARTE)
        for attendu in ('Taille sur le disque', 'Durée', 'Mémoire', 'Emplacement', 'openwebui-poste', 'PyPI', 'Hugging Face', '127.0.0.1'):
            verifier(attendu in annonce, 'annonce : « %s » manquant' % attendu)
        verifier(appels == [], 'quelque chose a été lancé avant la confirmation')
        p.locator(CARTE).screenshot(path=str(Path(banc.sortie) / 'P114l-carte-annonce.png'))
        s.propre('annonce avant installation')

        p.click('%s form[data-api="m56114/openwebui-poste/installer"] button[type=submit]' % CARTE)
        vu = attendre(p, lambda t: 'Installation en cours' in t or 'Installation terminée' in t, 30)
        if 'Installation en cours' in vu:
            try:
                p.locator(CARTE).screenshot(path=str(Path(banc.sortie) / 'P114l-carte-etapes.png'))
            except Exception:   # noqa: BLE001
                pass
        attendre(p, lambda t: 'Installation terminée' in t, 90)
        _nav().attendre_calme(p)
        p.wait_for_selector(CARTE, state='attached')
        texte = p.inner_text(CARTE)
        verifier(('Open WebUI ' + P.VERSION) in texte and 'http://127.0.0.1:87' in texte and 'en marche' in texte, 'après installation : %s' % texte[:500])
        verifier(p.is_checked('%s input[name=choix][value=poste]' % CARTE), 'choix « ce poste » non coché après installation')
        for bouton in ('Régler à nouveau', 'Afficher le mot de passe', 'Exporter les conversations (JSON)'):
            verifier(bouton in texte, 'bouton « %s » absent' % bouton)
        verifier(appels == ['python', 'venv', 'pip'], 'commandes uv inattendues : %s' % appels)
        verifier(reglages and reglages[0][1].endswith('/agent-courriel/api/v1') and reglages[0][0].startswith('http://127.0.0.1:'), 'réglage local non fait : %s' % reglages)
        p.locator(CARTE).screenshot(path=str(Path(banc.sortie) / 'P114l-carte-installe.png'))
        s.propre('installation (faux uv, faux Open WebUI)')

        p.check('%s input[name=choix][value=serveur]' % CARTE)
        p.click('%s form[data-api="m56114/openwebui-poste/choisir"] button[type=submit]' % CARTE)
        attendre(p, lambda t: 'arrêté (Open WebUI du cabinet choisi)' in t, 30)
        _nav().attendre_calme(p)
        s.propre('retour au serveur du cabinet')
        p.click('%s details.owp114-desinstaller > summary' % CARTE)
        p.click('%s form[data-api="m56114/openwebui-poste/desinstaller"] button[type=submit]' % CARTE)
        attendre(p, lambda t: 'Désinstallation terminée' in t, 60)
        _nav().attendre_calme(p)
        texte = p.inner_text(CARTE)
        verifier('Installer Open WebUI sur ce poste' in texte, 'après désinstallation : %s' % texte[:400])
        verifier(P.lire_etat(P.racine_de(banc_state['dir']))['donnees_gardees'], 'données non gardées sans la case')
        s.propre('désinstallation (données gardées)')

        for theme in ('light', 'dark'):
            p.evaluate("t => { document.documentElement.dataset.theme = t; }", theme)
            p.wait_for_timeout(100)
            p.locator(CARTE).screenshot(path=str(Path(banc.sortie) / ('P114l-carte-%s.png' % theme)))
        p.set_viewport_size({'width': 375, 'height': 812})
        p.wait_for_timeout(200)
        verifier(p.evaluate(SANS_DEFILEMENT), 'défilement horizontal de Paramètres › Open WebUI à 375 px')
        p.locator(CARTE).screenshot(path=str(Path(banc.sortie) / 'P114l-carte-375.png'))
        s.propre('375 px, thèmes clair et sombre')


PARCOURS = (('P114l-openwebui-poste', 'Open WebUI sur ce poste : annonce, installation, choix, désinstallation (faux uv, faux Open WebUI), 375 px',
             p114l_openwebui_poste),)


def main(argv=None):
    """Lancement seul (sans inscription dans ``PARCOURS`` du banc)."""
    global NAV
    import argparse
    import importlib.util
    import tempfile
    parser = argparse.ArgumentParser()
    parser.add_argument('--sortie', default=str(Path(tempfile.gettempdir()) / 'axiorhub-parcours-p114l'))
    parser.add_argument('--navigateur', default='chromium')
    parser.add_argument('--parcours', default=','.join(i for i, _, _ in PARCOURS))
    args = parser.parse_args(argv)
    sys.path.insert(0, str(ROOT))
    sys.path.insert(0, str(ROOT / 'scripts'))
    spec = importlib.util.spec_from_file_location('parcours_navigateur', str(ROOT / 'scripts' / 'parcours-navigateur.py'))
    NAV = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(NAV)
    if not any(ident == PARCOURS[0][0] for ident, _, _ in NAV.PARCOURS):
        NAV.PARCOURS = NAV.PARCOURS + PARCOURS
    return NAV.lancer(args.navigateur, args.sortie, tuple(x for x in args.parcours.split(',') if x), continuer=True)


if __name__ == '__main__':
    sys.exit(main())
