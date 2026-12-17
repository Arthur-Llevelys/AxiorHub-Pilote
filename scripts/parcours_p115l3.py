"""5.6.115 (lot L3) : parcours P115q à P115t du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun réseau).

- P115q : Aujourd'hui défilée (fenêtre et colonne), volets ouverts, flux en direct coupé, 75 s d'attente pendant lesquelles les données
  changent (nouveau projet, nouveau travail) : la page a bien été relue, mais la position de la fenêtre, celle de la colonne et les volets
  ouverts n'ont pas bougé ; une saisie en cours n'est jamais remplacée.
- P115r : Aujourd'hui tient dans 1920 × 1080 (la page entière ne défile pas, chaque bloc défile seul, première décision et pied visibles) ;
  mesure rapportée à 1366 × 768 (défilement restant écrit dans ``P115r-mesures.json``) ; 390 px sans défilement horizontal.
- P115s : Conversations IA avec un Open WebUI fictif qui refuse le cadre (en-têtes simulés dans le processus du banc) : explication, règle
  à coller et « Ouvrir dans un nouvel onglet » affichés sans clic, sans cadre gris ; contrôle gardé (un seul appel pour deux affichages) ;
  Open WebUI injoignable : le cadre reste, avec son aide.
- P115t : mode simple puis « Afficher les détails techniques » coché (Mon compte) sur Aujourd'hui : compteurs techniques et mode de calcul
  masqués, puis affichés ; aucune action masquée.
Lancement seul : ``python scripts/parcours_p115l3.py [--navigateur msedge] [--parcours P115q] [--sortie DOSSIER]``.
"""
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parent.parent
NAV = None
OWUI = 'https://ia.cabinet.example.test'
SANS_DEFILEMENT_H = 'document.documentElement.scrollWidth <= window.innerWidth + 1'
DEFILEMENT_PAGE = '() => Math.max(0, document.scrollingElement.scrollHeight - window.innerHeight)'
VISIBLE = """(sel) => { const n = Array.from(document.querySelectorAll(sel)).find(x => x.getClientRects().length);
  if (!n) return false; const r = n.getBoundingClientRect(); return r.width > 0 && r.height > 0 && r.top >= 0 && r.bottom <= window.innerHeight + 1
  && getComputedStyle(n).visibility !== 'hidden'; }"""
AFFICHE = "(sel) => { const n = document.querySelector(sel); return !!n && n.getClientRects().length > 0; }"
STYLE_AFFICHE = "(sel) => { const n = document.querySelector(sel); return !!n && getComputedStyle(n).display !== 'none'; }"   # règle propre de l'élément


def _nav():
    if NAV is not None:
        return NAV
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _semer(banc):
    import parcours_p108a
    parcours_p108a.NAV = _nav()
    parcours_p108a.semer(banc)


def _travail_en_file(banc):
    """Un travail en file (aucun travailleur dans le banc : il y reste) : l'en-tête d'Aujourd'hui change."""
    with banc.desk() as d:
        d.enqueue('build_daily_dashboard', {})


def _mode_simple(s):
    """5.6.123 : les détails techniques sont affichés par défaut ; le mode simple s'éprouve après les avoir masqués dans Mon compte."""
    p = s.page
    s.aller('/mon-compte')
    case = p.locator('#d115-details input[name=details]')
    if case.is_checked():
        case.uncheck()
        _nav().envoyer(p, 'm56106/details', lambda: p.click('#d115-details button[type=submit]'), 'l’enregistrement du mode simple')


def _couper_flux(p):
    """Flux en direct coupé (5.6.115, C3) : la page retombe sur ses relectures périodiques (20 s), le cas le plus mouvant."""
    p.route('**/live/events*', lambda route: route.fulfill(status=204, body=''))   # 204 : le flux ne se reconnecte pas (sans erreur en console)


# ------------------------------------------------------------------------------------------------ P115q
def p115q_position(banc, s):
    p = s.page
    sortie = Path(banc.sortie)
    _semer(banc)
    _couper_flux(p)
    p.set_viewport_size({'width': 1366, 'height': 768})
    s.connecter()
    s.aller('/aujourdhui')
    p.wait_for_timeout(1500)
    # volets ouverts : détail des routines (colonne de gauche) et un pli de la colonne de droite
    p.locator('.r99-detail > summary').click()
    verifier(p.locator('.r99-detail[open]').count() == 1, '« Détail » des routines ne s’ouvre pas')
    plis = p.locator('.a89-cote details:not([open]) > summary')
    ouvert_cote = plis.count() > 0
    if ouvert_cote:
        plis.first.click()
    colonne = '.a89-layout > .a89-cote'
    p.evaluate("(sel) => { const c = document.querySelector(sel); c.scrollTop = Math.min(120, c.scrollHeight - c.clientHeight); }", colonne)
    p.evaluate('() => window.scrollTo(0, document.scrollingElement.scrollHeight)')
    p.wait_for_timeout(300)
    etat_js = """(sel) => ({y: Math.round(window.scrollY), col: Math.round(document.querySelector(sel).scrollTop),
        ouverts: Array.from(document.querySelectorAll('#c530 details[open]')).map(d => d.id || d.className || d.querySelector('summary')?.textContent.trim().slice(0, 30)),
        entete: document.querySelector('#c530-header')?.textContent.trim(), actu: document.querySelector('#ax95-heure')?.textContent.trim(),
        docs: document.querySelector('#ax95-zone li[data-rubrique="documents"] .ax95-nombre')?.textContent.trim()})"""
    avant = p.evaluate(etat_js, colonne)
    print('    P115q avant :', avant)
    verifier(avant['y'] > 0 or p.evaluate(DEFILEMENT_PAGE) == 0, 'la page n’a pas pu être défilée')
    # pendant l'attente, les données changent : un projet de plus (Actuellement, Travail préparé) et un travail en file (en-tête)
    semis = _nav()._semis5695()
    time.sleep(5)
    with banc.desk() as d:
        semis.prepare(d, 'banc-pr115', 'Projet fictif KERVILAC ajouté pendant l’attente', 'contrat', 'DOS-003', '', 1)
        d.db.commit()
    _travail_en_file(banc)
    p.wait_for_timeout(70000)
    apres = p.evaluate(etat_js, colonne)
    print('    P115q après 75 s :', apres)
    s.capture(sortie / 'P115q-apres-75s.png')
    verifier(abs(apres['y'] - avant['y']) <= 1, 'la page a bougé seule : %s → %s' % (avant['y'], apres['y']))
    verifier(abs(apres['col'] - avant['col']) <= 1, 'la colonne de droite a bougé seule : %s → %s' % (avant['col'], apres['col']))
    verifier(apres['ouverts'] == avant['ouverts'], 'volets refermés ou ouverts seuls : %s → %s' % (avant['ouverts'], apres['ouverts']))
    verifier(apres['actu'] != avant['actu'] or apres['docs'] != avant['docs'] or apres['entete'] != avant['entete'],
             'aucune relecture pendant l’attente (essai sans portée) : %s' % apres)
    s.propre('Aujourd’hui après 75 s')
    # saisie en cours : la zone de l'en-tête n'est pas relue tant que le champ des options d'accueil a le focus et a été modifié
    p.evaluate('() => window.scrollTo(0, 0)')
    p.locator('.f96-options > summary').click()
    champ = p.locator('#f96-prenom')
    champ.fill('Claire-Anne')
    valeur = champ.input_value()
    with banc.desk() as d:
        semis.prepare(d, 'banc-pr115b', 'Second projet fictif ZORVAL', 'contrat', 'DOS-003', '', 1)
        d.db.commit()
    p.wait_for_timeout(25000)
    verifier(champ.input_value() == valeur and p.evaluate("document.activeElement && document.activeElement.id === 'f96-prenom'"),
             'la saisie a été perdue ou a perdu le focus pendant une relecture')
    s.propre('saisie pendant les relectures')


# ------------------------------------------------------------------------------------------------ P115r
MESURE = """() => { const b = s => { const n = document.querySelector(s); if (!n) return null; const r = n.getBoundingClientRect();
    return {haut: Math.round(r.top), bas: Math.round(r.bottom), defile: n.scrollHeight > n.clientHeight + 1, hauteur: Math.round(r.height)}; };
  return {page: Math.max(0, document.scrollingElement.scrollHeight - innerHeight), largeur: document.documentElement.scrollWidth - innerWidth,
          entete: b('#c530 > .c530-top'), actuellement: b('#ax95-actuellement'), gauche: b('.f96-rang > .f98-gauche'), journee: b('.f96-rang > .t88-item[data-bloc="journee"]') || b('.f96-rang > .f120-droite'),
          principal: b('.a89-layout > .a89-principal'), cote: b('.a89-layout > .a89-cote'), pied: b('#c530 > .a115-pied')}; }"""


def p115r_un_ecran(banc, s):
    p = s.page
    sortie = Path(banc.sortie)
    _semer(banc)
    mesures = {}
    p.set_viewport_size({'width': 1920, 'height': 1080})
    s.connecter()
    s.aller('/aujourdhui')
    p.wait_for_timeout(1200)
    m = mesures['1920x1080'] = p.evaluate(MESURE)
    print('    P115r 1920 × 1080 :', m)
    verifier(m['page'] == 0, 'la page entière défile à 1920 × 1080 (%d px)' % m['page'])
    verifier(m['largeur'] <= 1, 'défilement horizontal à 1920 × 1080')
    for nom in ('actuellement', 'gauche', 'journee', 'principal', 'cote', 'pied'):
        verifier(m[nom] and m[nom]['bas'] <= 1080 + 1 and m[nom]['hauteur'] > 40, 'bloc « %s » hors de l’écran ou écrasé : %s' % (nom, m[nom]))
    verifier(m['gauche']['defile'] or m['principal']['defile'] or m['cote']['defile'], 'aucun bloc à défilement propre (données semées pourtant longues)')
    verifier(p.evaluate(VISIBLE, '#f96-lignes-zone li.f96-ligne .f96-ligne-bouton'), 'première décision invisible sans défiler')
    for sel in ('#a92-pause', '.a89-mission', '#t88-panel > summary', '.f96-options > summary'):
        verifier(p.evaluate(VISIBLE, sel), 'commande invisible à 1920 × 1080 : %s' % sel)
    verifier(p.locator('.f96-options[open]').count() == 0 and p.locator('#t88-panel[open]').count() == 0, 'options d’accueil dépliées')
    suite = p.locator('a[data-f100-suite]')
    if suite.count():
        verifier('vue=file' in (suite.first.get_attribute('href') or ''), '« Voir la suite » n’ouvre pas la page de la file')
    s.capture(sortie / 'P115r-1920x1080.png')
    # le pli « Personnaliser » ouvert reste dans l'écran (pied à hauteur bornée)
    p.locator('#t88-panel > summary').click()
    p.wait_for_timeout(200)
    verifier(p.evaluate(DEFILEMENT_PAGE) == 0, 'ouvrir « Personnaliser cette page » fait défiler la page entière')
    p.locator('#t88-panel > summary').click()
    s.propre('Aujourd’hui à 1920 × 1080')
    p.set_viewport_size({'width': 1366, 'height': 768})
    s.aller('/aujourdhui')
    p.wait_for_timeout(1000)
    m = mesures['1366x768'] = p.evaluate(MESURE)
    print('    P115r 1366 × 768 : défilement restant %d px' % m['page'], m)
    verifier(m['largeur'] <= 1, 'défilement horizontal à 1366 × 768')
    verifier(m['page'] <= 320, 'trop de défilement à 1366 × 768 : %d px' % m['page'])
    s.capture(sortie / 'P115r-1366x768.png')
    s.propre('Aujourd’hui à 1366 × 768')
    p.set_viewport_size({'width': 390, 'height': 844})
    s.aller('/aujourdhui')
    verifier(p.evaluate(SANS_DEFILEMENT_H), 'défilement horizontal à 390 px')
    mesures['390x844'] = p.evaluate(MESURE)
    s.propre('Aujourd’hui à 390 px')
    (sortie / 'P115r-mesures.json').write_text(json.dumps(mesures, ensure_ascii=False, indent=1), encoding='utf-8')


# ------------------------------------------------------------------------------------------------ P115s
def p115s_conversations(banc, s):
    from unittest.mock import patch
    from agent import conversations56112 as CV
    p = s.page
    sortie = Path(banc.sortie)
    with banc.desk() as d:
        d.setting('workstation:url:openwebui', OWUI + '/')
    appels = []
    reponses = {'mode': 'refus'}

    def fausse_premiere_reponse(url):   # en-têtes d'un Open WebUI fictif, dans le processus du banc : aucun réseau
        appels.append(url)
        if reponses['mode'] == 'panne':
            return [], 'connexion_impossible'
        return [('X-Frame-Options', 'DENY'), ('Content-Security-Policy', "frame-ancestors 'self' http://127.0.0.1:8769")], 'joignable'

    # le cadre gardé en cas de doute charge l'adresse fictive : servie par une route du parcours (jamais une sortie)
    s.context.route(OWUI + '/**', lambda route: route.fulfill(status=200, content_type='text/html; charset=utf-8',
                                                              body='<!doctype html><title>Open WebUI fictif</title><p>Open WebUI fictif</p>'))
    CV.oublier_controles()
    with patch('agent.talk5643.premiere_reponse', fausse_premiere_reponse):
        p.set_viewport_size({'width': 1366, 'height': 768})
        s.connecter()
        _mode_simple(s)   # 5.6.123 : détails techniques affichés par défaut
        s.aller('/conversations-ia')
        verifier(p.locator('iframe.cv112-cadre').count() == 0, 'cadre gris affiché malgré le refus d’Open WebUI')
        verifier(p.evaluate(VISIBLE, '[data-cv115-refus] h2'), 'explication du refus invisible sans clic')
        verifier(p.evaluate(VISIBLE, '[data-cv115-refus] a.cv115-ouvrir'), '« Ouvrir dans un nouvel onglet » invisible sans clic')
        lien = p.locator('[data-cv115-refus] a.cv115-ouvrir')
        verifier(lien.inner_text().strip() == 'Ouvrir dans un nouvel onglet' and lien.get_attribute('target') == '_blank'
                 and (lien.get_attribute('href') or '').startswith(OWUI), 'bouton « Ouvrir dans un nouvel onglet » incorrect')
        regle = p.locator('[data-cv115-refus] .cv115-regle code').inner_text()
        verifier(regle.startswith('CONTENT_SECURITY_POLICY="frame-ancestors \'self\' ') and banc.origine in regle,
                 'règle à coller absente ou sans l’adresse du banc : %r' % regle)
        verifier(not p.evaluate(AFFICHE, '[data-cv115-refus] .cv115-detail'), 'détail technique du contrôle affiché en mode simple')
        s.capture(sortie / 'P115s-refus.png')
        s.propre('Conversations IA, refus')
        s.aller('/conversations-ia')
        verifier(len(appels) == 1, 'contrôle refait à chaque affichage (%d appels)' % len(appels))
        # « Tester l'affichage » reste disponible et donne le même verdict
        with p.expect_response(lambda r: '/conversations/tester' in r.url) as rep:
            p.click('form.cv112-test button[type=submit]')
        verifier(rep.value.json().get('bloque') is True, '« Tester l’affichage » ne confirme pas le refus')
        s.propre('Tester l’affichage')
        # doute : Open WebUI injoignable → le cadre et son aide restent
        CV.oublier_controles()
        reponses['mode'] = 'panne'
        s.aller('/conversations-ia')
        verifier(p.locator('iframe.cv112-cadre').count() == 1, 'cadre retiré alors qu’Open WebUI est seulement injoignable')
        verifier('Tester l’affichage' in p.locator('.cv112-aide').first.inner_text(), 'aide du cadre absente')
        s.capture(sortie / 'P115s-doute.png')
        s.propre('Conversations IA, doute')
    CV.oublier_controles()


# ------------------------------------------------------------------------------------------------ P115t
def p115t_details(banc, s):
    p = s.page
    sortie = Path(banc.sortie)
    _semer(banc)
    _travail_en_file(banc)
    p.set_viewport_size({'width': 1920, 'height': 1080})
    s.connecter()
    s.aller('/aujourdhui')
    verifier(p.locator('body[data-details-techniques]').count() == 1, 'détails techniques non affichés par défaut (5.6.123)')
    _mode_simple(s)
    s.aller('/aujourdhui')
    verifier(p.locator('body[data-details-techniques]').count() == 0, 'détails techniques affichés après « mode simple »')
    verifier(p.evaluate(AFFICHE, '#c530-header .a115-simple'), 'phrase simple de l’en-tête absente')
    verifier(not p.evaluate(AFFICHE, '#c530-header .ax-technique'), 'compteurs techniques affichés en mode simple')
    verifier(not p.evaluate(AFFICHE, '.ax95-pied'), 'mode de calcul d’« Actuellement » affiché en mode simple')
    note = p.locator('#c530-feed p.c530-note.ax-technique').count()   # présente seulement si un travail est listé dans « Ce que fait l'agent »
    verifier(not note or not p.evaluate(STYLE_AFFICHE, '#c530-feed p.c530-note.ax-technique'), 'compteurs techniques de « Ce que fait l’agent » affichés en mode simple')
    texte = p.locator('#c530-header').inner_text()
    verifier('en attente de calcul' not in texte and 'prochain contrôle' not in texte, 'libellé technique dans l’en-tête : %r' % texte)
    actions = ['#a92-pause', '.a89-mission', '[data-ax95="actualiser"]', '[data-ax95="auto"]', '#t88-panel > summary']
    for sel in actions:
        verifier(p.evaluate(AFFICHE, sel), 'action masquée en mode simple : %s' % sel)
    s.capture(sortie / 'P115t-simple.png')
    s.propre('Aujourd’hui en mode simple')
    s.aller('/mon-compte')
    case = p.locator('#d115-details input[name=details]')
    case.check()
    _nav().envoyer(p, 'm56106/details', lambda: p.click('#d115-details button[type=submit]'), 'l’enregistrement du réglage')
    s.aller('/aujourdhui')
    verifier(p.locator('body[data-details-techniques]').count() == 1, 'réglage « Afficher les détails techniques » sans effet')
    verifier(p.evaluate(AFFICHE, '#c530-header .ax-technique') and not p.evaluate(AFFICHE, '#c530-header .a115-simple'),
             'compteurs techniques de l’en-tête non affichés avec les détails')
    verifier(not note or p.evaluate(STYLE_AFFICHE, '#c530-feed p.c530-note.ax-technique'), 'compteurs techniques de « Ce que fait l’agent » masqués avec les détails')
    for sel in actions:
        verifier(p.evaluate(AFFICHE, sel), 'action absente avec les détails : %s' % sel)
    s.capture(sortie / 'P115t-details.png')
    s.propre('Aujourd’hui avec les détails techniques')


PARCOURS = (('P115q', 'Aujourd’hui : 75 s sans mouvement (position, colonne, volets), saisie jamais remplacée, flux coupé', p115q_position),
            ('P115r', 'Aujourd’hui tient dans 1920 × 1080 (blocs à défilement propre), mesure à 1366 × 768, 390 px', p115r_un_ecran),
            ('P115s', 'Conversations IA : refus du cadre détecté à l’ouverture, explication et « Ouvrir dans un nouvel onglet » sans clic', p115s_conversations),
            ('P115t', 'Aujourd’hui : mode simple, puis « Afficher les détails techniques » coché', p115t_details))


def main(argv=None):
    """Lancement seul (sans inscription dans ``PARCOURS`` du banc)."""
    global NAV
    import argparse
    import importlib.util
    import tempfile
    parser = argparse.ArgumentParser()
    parser.add_argument('--sortie', default=str(Path(tempfile.gettempdir()) / 'axiorhub-parcours-p115l3'))
    parser.add_argument('--navigateur', default='msedge')
    parser.add_argument('--parcours', default=','.join(i for i, _, _ in PARCOURS))
    args = parser.parse_args(argv)
    sys.path.insert(0, str(ROOT))
    sys.path.insert(0, str(ROOT / 'scripts'))
    spec = importlib.util.spec_from_file_location('parcours_navigateur', str(ROOT / 'scripts' / 'parcours-navigateur.py'))
    NAV = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(NAV)
    return NAV.lancer(args.navigateur, args.sortie, tuple(x for x in args.parcours.split(',') if x), continuer=True)


if __name__ == '__main__':
    sys.exit(main())
