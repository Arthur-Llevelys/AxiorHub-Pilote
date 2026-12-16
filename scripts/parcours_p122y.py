"""5.6.122 (lot HV, HV7 suite) : parcours P122y du banc ``scripts/parcours-navigateur.py`` — « Vérifier avant remise » sur un portail.

Vrai navigateur, données fictives (DOS-001, DURAND, example.test), aucun portail réel. Déroulé :
- onglet Juridiction : envoi préparé pour le portail fictif avec un message qui contient une mention interne ;
- le code est recopié : la confirmation est refusée et le panneau « Vérifier avant remise » s'ouvre (ce qui partira : objet, pièces ; mention
  interne à confirmer) ; la case cochée, « Valider la remise » ; la confirmation repart avec le MÊME code et réussit ;
- 390 px : aucun défilement horizontal.
Toute requête vers un autre hôte que le banc fait échouer le parcours. Captures : P122y-portail.png, P122y-390.png.
"""
from pathlib import Path
import sys
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parent.parent
MESSAGE = 'Monsieur le Président,\n\nVeuillez trouver nos conclusions fictives. Notre plafond de négociation reste confidentiel.\n\nMaître fictif'


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _facteur():
    from parcours_delai import facteur
    return facteur()


def p122y_portail(banc, s):
    sys.path.insert(0, str(ROOT / 'scripts'))
    sys.path.insert(0, str(ROOT / 'tests'))
    import parcours_p109h as H
    import parcours_p111p as P111
    f = _facteur()
    semis = P111._semer(banc)
    p = s.page
    p.set_viewport_size({'width': 1920, 'height': 1080})
    s.connecter()
    s.aller('/dossier?' + urlencode({'id': 'DOS-001', 'vue': 'juridiction'}))
    p.click('#p111-preparer > summary')
    p.fill('#p111-preparer [name=destinataire]', 'Tribunal judiciaire de Valbrune — greffe')
    p.fill('#p111-preparer [name=objet]', 'Conclusions fictives (P122y)')
    p.fill('#p111-preparer [name=message]', MESSAGE)
    p.locator('#p111-preparer [data-p111-doc="%s"]' % semis['doc']).fill('1')
    with p.expect_response(lambda r: '/m56111/portail/preparer' in r.url, timeout=20000 * f):
        p.click('#p111-preparer button[type=submit]')
    p.wait_for_selector('[data-p111-code-zone]:not([hidden]) .p111-code', timeout=10000 * f)
    code = p.inner_text('[data-p111-code-zone] .p111-code').strip()
    p.fill('[data-p111-code-zone] input[name=code]', code)
    with p.expect_response(lambda r: '/m56111/portail/confirmer' in r.url, timeout=20000 * f) as rep:
        p.click('[data-p111-code-zone] button[type=submit]')
    verifier(rep.value.status == 422 and rep.value.json().get('error') == 'controle_envoi_a_valider',
             'P122y : la confirmation n’est pas retenue pour vérification (%s)' % rep.value.status)
    s.erreurs[:] = [x for x in s.erreurs if 'status of 422' not in x]   # refus VOULU : contenu à vérifier avant la confirmation
    p.wait_for_selector('[data-p111-code-zone] [data-ce122] .ce122-constat', timeout=15000 * f)
    panneau = p.inner_text('[data-p111-code-zone] [data-ce122]')
    for attendu in ('Ce qui partira', 'Conclusions fictives (P122y)', 'Mention interne ou stratégique'):
        verifier(attendu in panneau, 'P122y : « %s » absent du panneau : %s' % (attendu, panneau[:300]))
    p.locator('[data-p111-code-zone]').screenshot(path=str(Path(banc.sortie) / 'P122y-portail.png'))
    for case in p.locator('[data-p111-code-zone] [data-ce122] input[type=checkbox]').all():
        case.check()
    with p.expect_navigation(timeout=20000 * f):
        p.click('[data-p111-code-zone] [data-ce122-valider]')
    _nav().attendre_calme(p)
    envoi = p.locator('.p111-envoi').first
    verifier('Confirmé : à transmettre par vous dans le portail' in envoi.inner_text(), 'P122y : envoi non confirmé après la vérification')
    s.propre('portail vérifié puis confirmé')
    p.set_viewport_size({'width': 390, 'height': 844})
    p.wait_for_timeout(400 * f)
    verifier(p.evaluate(H.SANS_DEFILEMENT), 'P122y : défilement horizontal à 390 px')
    p.screenshot(path=str(Path(banc.sortie) / 'P122y-390.png'))
    p.set_viewport_size({'width': 1920, 'height': 1080})
    s.propre('P122y')


PARCOURS = (('P122y', 'Vérifier avant remise sur un portail : confirmation retenue, panneau (mention interne), validation, confirmation avec le même '
                      'code, 390 px', p122y_portail),)
