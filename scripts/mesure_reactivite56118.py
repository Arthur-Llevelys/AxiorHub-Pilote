#!/usr/bin/env python3
"""5.6.118 (lot L, L3 / U03) : mesure de la RÉACTIVITÉ des lectures locales dans un vrai navigateur (Edge par Playwright), sans aucun
service réel. Complète ``scripts/mesure_ouverture56118.py`` (ouverture des pages, à froid et à chaud) par les trois objectifs de recette
du cahier : retour en moins de 300 ms (95e centile), écran local utile en moins de 500 ms, première sélection en moins de 200 ms. Ce sont
des OBJECTIFS mesurés sur un poste donné, jamais des promesses ; le protocole est écrit dans ``docs/MESURE-REACTIVITE-5.6.118.md``.

Outil du poste de développement seulement (jamais le serveur du cabinet, jamais l'installation réelle ni son port) : il réutilise
le banc de ``scripts/parcours-navigateur.py`` (application servie par ``waitress`` sur 127.0.0.1 et un port libre, dossier d'état
temporaire, faux fournisseur de modèle, navigateur sans accès à une autre adresse que le banc) et les services simulés de
``scripts/mesure_ouverture56118.py`` (faux IMAP et faux Nextcloud LENTS : ``--latence-min`` / ``--latence-max`` ms par commande).

Ce qui est mesuré (``--repetitions`` fois chacun, dans la même session, après une première ouverture à froid comptée à part) :
- ``ecran_local_aujourdhui`` / ``ecran_local_a_relire`` : premier contenu utile (sélecteur de la page sondé toutes les 10 ms,
  ``performance.now()`` depuis le début de la navigation) ; objectif 500 ms ;
- ``premiere_selection`` : clic sur une ligne d'« À relire » → sujet et texte du projet affichés dans le lecteur (mesuré dans la page,
  du ``pointerdown`` à l'affichage) ; objectif 200 ms ;
- ``retour_liste`` (390 px, un panneau à la fois) : « Retour à la liste » → liste visible, position rendue ; objectif 300 ms ;
- ``retour_navigateur`` : depuis « Aujourd'hui », bouton Retour du navigateur vers « À relire » → liste visible (horloge du banc,
  surcoût de Playwright compris) ; objectif 300 ms ;
- ``ecran_courriels`` : liste de Courriels (données DISTANTES, faux IMAP lent) : relevé à titre d'information, sans objectif local.
IA : ``--ia active`` (faux fournisseur qui répond) ou ``--ia pause`` (défaut : « Mettre l'IA en pause » enregistrée et modèle arrêté, port
de bouclage fermé). Le relevé dit pour chaque mesure si un appel IMAP, Nextcloud ou au modèle a eu lieu pendant la lecture (journal du
banc) : une lecture locale ne doit en attendre aucun.

Usage : ``python scripts/mesure_reactivite56118.py [--repetitions 20] [--a-relire 40] [--courriels 2000] [--latence-min 400]
[--latence-max 800] [--ia pause|active] [--sortie DOSSIER] [--voir]``. Rapport : ``rapport.json`` et ``rapport.txt`` (nombres, routes,
noms de fichiers seulement).
"""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import shutil
import socket
import sys
import tempfile
import threading
import time

ROOT = Path(__file__).resolve().parent.parent
OBJECTIFS = {'ecran_local_aujourdhui': 500, 'ecran_local_a_relire': 500, 'premiere_selection': 200, 'retour_liste': 300, 'retour_navigateur': 300}
UTILE_RELIRE = """() => { const v = [...document.querySelectorAll('a[data-review-id]')].filter(x => x.getClientRects().length && x.getBoundingClientRect().height > 0);
  return v.length ? performance.now() : 0; }"""


def _module(nom, chemin):
    spec = importlib.util.spec_from_file_location(nom, chemin)
    module = importlib.util.module_from_spec(spec)
    sys.modules[nom] = module
    spec.loader.exec_module(module)
    return module


def mesurer(args):
    sys.path.insert(0, str(ROOT))
    sys.path.insert(0, str(ROOT / 'scripts'))
    nav = _module('parcours_navigateur', ROOT / 'scripts' / 'parcours-navigateur.py')
    sys.modules['parcours_navigateur_banc56118'] = nav
    import parcours_p109h
    parcours_p109h.NAV = nav
    import parcours_p118u as U
    ouv = _module('mesure_ouverture56118_outils', ROOT / 'scripts' / 'mesure_ouverture56118.py')
    import logging
    logging.getLogger('waitress').setLevel(logging.CRITICAL)
    sortie = Path(args.sortie)
    sortie.mkdir(parents=True, exist_ok=True)
    rapport = {'protocole': protocole(args, ouv), 'mesures': {}, 'froid': {}, 'appels_pendant_lectures': {}}
    base = tempfile.mkdtemp(prefix='axh-reactivite56118-')
    banc = nav.Banc(base)
    nc = None
    try:
        banc.preparer()
        latence = ouv.Latence(args.latence_min, args.latence_max)
        nc = ouv.FauxNextcloud(latence, ['DOS-%03d' % i for i in range(1, 4)])
        secret_nc = Path(base) / 'donnees' / 'nextcloud.secret'
        secret_nc.write_text('mot-de-passe-fictif-nextcloud', encoding='utf-8')
        banc.config['nextcloud'] = {'url': nc.url, 'username': 'cabinet', 'password_file': str(secret_nc), 'roots': ['/Dossiers'], 'matter_roots': ['/Dossiers']}
        banc.config['calendar'] = {'urls': [nc.url + '/remote.php/dav/calendars/cabinet/personnel/'], 'timezone': 'Europe/Paris', 'notice_hours': 0}
        if args.ia == 'pause':
            with socket.socket() as sonde:
                sonde.bind(('127.0.0.1', 0))
                banc.config['ollama']['url'] = 'http://127.0.0.1:%d' % sonde.getsockname()[1]   # modèle arrêté (port fermé)
        from agent.common import private_json
        private_json(banc.config_path, banc.config)
        imap = ouv.preparer_messagerie(banc, args.courriels, latence)
        ids = U.semer_relire(banc, args.a_relire, 'mesure118')
        banc.demarrer()
        if args.ia == 'pause':
            with banc.desk() as d:
                d.setting('missions567:pause', True)
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=not args.voir, args=['--host-resolver-rules=' + nav.regles_resolution()],
                                         **({'channel': 'msedge'} if args.navigateur == 'msedge' else {}))
            try:
                context = browser.new_context(viewport={'width': 1366, 'height': 900}, locale='fr-FR')
                s = nav.Session(banc, context)
                p = s.page
                s.connecter()
                compteurs = lambda: (len(imap.journal_lent), len(nc.journal), banc.modele.nombre())   # noqa: E731

                def ouvrir(chemin, utile_js):
                    avant = compteurs()
                    p.goto(banc.url + chemin, wait_until='commit')
                    utile = p.wait_for_function(utile_js, timeout=30000, polling=10).json_value()
                    apres = compteurs()
                    nav.attendre_calme(p, calme=300, maximum=20000)
                    return utile, [b - a for a, b in zip(avant, apres)]
                aujourdhui_js = ouv.PAGES['aujourdhui'][1]
                for nom, chemin, js in (('ecran_local_aujourdhui', '/aujourdhui', aujourdhui_js), ('ecran_local_a_relire', '/a-relire', UTILE_RELIRE),
                                        ('ecran_courriels', '/courriels', ouv.PAGES['courriels'][1])):
                    valeurs, appels_vus = [], [0, 0, 0]
                    for n in range(1 + args.repetitions):
                        ms, delta = ouvrir(chemin, js)
                        if n == 0:
                            rapport['froid'][nom] = round(ms, 1)
                        else:
                            valeurs.append(ms)
                        appels_vus = [x + y for x, y in zip(appels_vus, delta)]
                    rapport['mesures'][nom] = ouv.resume(valeurs)
                    rapport['appels_pendant_lectures'][nom] = dict(zip(('imap', 'nextcloud', 'modele'), appels_vus))
                # première sélection (1366 px : liste et lecteur côte à côte)
                valeurs = []
                for n in range(args.repetitions):
                    ouvrir('/a-relire', UTILE_RELIRE)
                    ligne = p.locator('a[data-review-id]').nth(n % 20)
                    attendu = ligne.locator('strong').first.inner_text().strip()
                    p.evaluate("""() => { window.__t0 = 0; document.addEventListener('pointerdown', e => { if (e.target.closest('a[data-review-id]')) window.__t0 = performance.now(); }, true); }""")
                    ligne.click()
                    valeurs.append(p.wait_for_function("""(t) => { const s = document.querySelector('[data-ax100-sujet]'), x = document.querySelector('[data-ax100-texte]');
                        return window.__t0 && s && s.textContent.trim() === t && x && x.value.length > 20 ? performance.now() - window.__t0 : 0; }""",
                                                       arg=attendu, timeout=15000, polling=10).json_value())
                rapport['mesures']['premiere_selection'] = ouv.resume(valeurs)
                # retour du navigateur : Aujourd'hui → précédent (À relire)
                valeurs = []
                for n in range(args.repetitions):
                    ouvrir('/a-relire', UTILE_RELIRE)
                    ouvrir('/aujourdhui', aujourdhui_js)
                    t0 = time.perf_counter()
                    p.go_back(wait_until='commit')
                    p.wait_for_function(UTILE_RELIRE, timeout=15000, polling=10)
                    valeurs.append((time.perf_counter() - t0) * 1000)
                    nav.attendre_calme(p, calme=300, maximum=20000)
                rapport['mesures']['retour_navigateur'] = ouv.resume(valeurs)
                # « Retour à la liste » à 390 px (un panneau à la fois)
                p.set_viewport_size({'width': 390, 'height': 844})
                valeurs = []
                for n in range(args.repetitions):
                    ouvrir('/a-relire?item=' + ids[n % len(ids)], "() => { const t = document.querySelector('[data-ax100-texte]'); return t && t.value.length > 20 ? 1 : 0; }")
                    p.evaluate("""() => { window.__t0 = 0; document.addEventListener('pointerdown', e => { if (e.target.closest('[data-ax100-retour]')) window.__t0 = performance.now(); }, true); }""")
                    p.locator('[data-ax100-retour]').first.click()
                    valeurs.append(p.wait_for_function("""() => { const l = document.querySelector('.ax100-liste'); return window.__t0 && l && l.offsetParent !== null ? performance.now() - window.__t0 : 0; }""",
                                                       timeout=15000, polling=10).json_value())
                rapport['mesures']['retour_liste'] = ouv.resume(valeurs)
                rapport['erreurs_console'] = s.erreurs[:10]
                rapport['externes'] = s.externes[:5]
                context.close()
            finally:
                browser.close()
        rapport['appels_modele_total'] = banc.modele.nombre()
    finally:
        try:
            banc.arreter()
        except Exception:   # noqa: BLE001
            pass
        if nc is not None:
            nc.arreter()
        shutil.rmtree(base, ignore_errors=True)
    rapport['objectifs_ms'] = OBJECTIFS
    rapport['verdicts'] = {k: ('atteint' if (rapport['mesures'].get(k) or {}).get('p95') is not None and rapport['mesures'][k]['p95'] < v else 'non atteint')
                           for k, v in OBJECTIFS.items()}
    rapport['protocole']['etalon_apres_ms'] = ouv.etalon()
    (sortie / 'rapport.json').write_text(json.dumps(rapport, ensure_ascii=False, indent=1), encoding='utf-8')
    (sortie / 'rapport.txt').write_text(texte(rapport), encoding='utf-8')
    print(texte(rapport))
    return rapport


def protocole(args, ouv):
    return {'machine': ouv.machine(), 'etalon_avant_ms': ouv.etalon(), 'navigateur': args.navigateur,
            'cabinet_fictif': {'dossiers': 3, 'a_relire': args.a_relire, 'courriels_imap': args.courriels},
            'reseau_simule_ms': [args.latence_min, args.latence_max], 'ia': args.ia, 'repetitions': args.repetitions,
            'cache': 'première ouverture à froid (processus et navigateur neufs, cache HTTP vide) relevée à part ; répétitions à chaud',
            'fenetre': '1366 × 900 (sélection, écrans) ; 390 × 844 (Retour à la liste)'}


def texte(r):
    lignes = ['Réactivité des lectures locales (5.6.118, lot L3) — objectifs de recette, pas des promesses', '',
              'Machine : %s' % json.dumps(r['protocole']['machine'], ensure_ascii=False),
              'Cabinet fictif : %s ; réseau simulé %s ms par commande IMAP / Nextcloud ; IA : %s' % (
                  json.dumps(r['protocole']['cabinet_fictif'], ensure_ascii=False), r['protocole']['reseau_simule_ms'], r['protocole']['ia']), '']
    for k, m in r['mesures'].items():
        obj = r.get('objectifs_ms', OBJECTIFS).get(k)
        lignes.append('%-24s médiane %6s ms  p95 %6s ms  max %6s ms  (n=%s)%s%s' % (
            k, m.get('mediane'), m.get('p95'), m.get('max'), m.get('n'), ('  objectif < %d ms : %s' % (obj, r.get('verdicts', {}).get(k, '?'))) if obj else '  (données distantes, sans objectif)',
            ('  à froid %s ms' % r['froid'][k]) if k in r.get('froid', {}) else ''))
    lignes.append('')
    for k, v in r.get('appels_pendant_lectures', {}).items():
        lignes.append('Appels pendant « %s » : %s' % (k, json.dumps(v, ensure_ascii=False)))
    return '\n'.join(lignes) + '\n'


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--repetitions', type=int, default=20)
    parser.add_argument('--a-relire', type=int, default=40)
    parser.add_argument('--courriels', type=int, default=2000)
    parser.add_argument('--latence-min', type=float, default=400.0)
    parser.add_argument('--latence-max', type=float, default=800.0)
    parser.add_argument('--ia', choices=('pause', 'active'), default='pause')
    parser.add_argument('--navigateur', choices=('msedge', 'chromium'), default='msedge' if os.name == 'nt' else 'chromium')
    parser.add_argument('--voir', action='store_true')
    parser.add_argument('--sortie', default=str(Path(tempfile.gettempdir()) / 'axh-reactivite56118'))
    args = parser.parse_args(argv)
    try:
        import playwright  # noqa: F401
    except ImportError:
        print('Playwright pour Python est absent : pip install playwright, puis python -m playwright install msedge')
        return 2
    mesurer(args)
    return 0


if __name__ == '__main__':
    threading.current_thread().name = 'mesure-reactivite56118'
    sys.exit(main())
