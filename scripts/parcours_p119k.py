"""5.6.119 (lot D, D2) : parcours P119k du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun service réel).

Paramètres › Connexions API, famille « Droit américain (désactivé par défaut) », fiche « LegalMCP » :
1. fiche présente, désactivée, « Non installé. », outils PACER « Désactivés jusqu'à un essai réel encadré » avec le coût estimé, outils Clio
   listés un par un, aucun code interne à l'écran ;
2. « Installer LegalMCP » : révision proposée préremplie ; une empreinte mal formée est refusée par un message lisible (rien n'est téléchargé :
   aucune requête hors du banc) ;
3. « Activer » un outil Clio sans jeton Clio enregistré : message lisible, rien n'est activé ;
4. installation fictive désignée par le banc (aucun fichier de LegalMCP) : « Installé : révision … » ;
5. 390 px sans défilement horizontal ; thème sombre ; captures.
LegalMCP n'est jamais installé ni lancé par ce parcours.
"""
import json
from pathlib import Path
import re

import parcours_delai

CODE_BRUT = r'\b[a-z]+_[a-z_]+\b'
SANS_DEFILEMENT = 'document.documentElement.scrollWidth <= window.innerWidth + 1'
CARTE = '#cx52-us_legalmcp'


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _attendre_texte(p, texte, delai=10000):
    p.wait_for_function('(t) => document.body.innerText.includes(t)', arg=texte, timeout=int(delai * parcours_delai.facteur()))


def p119k_legalmcp(banc, s):
    p = s.page
    sortie = Path(getattr(banc, 'sortie', '.') or '.')
    from agent import legalmcp56119 as LM, sources_us56117 as US
    p.set_viewport_size({'width': 1440, 'height': 950})
    s.connecter()
    s.aller('/parametres?rubrique=connexions&famille=droit_americain&etape=1#cx52')
    carte = p.locator(CARTE)
    verifier(carte.count() == 1, 'fiche LegalMCP absente de la famille « Droit américain »')
    texte = carte.inner_text()
    for attendu in ('LegalMCP — décisions américaines (logiciel local)', 'Désactivé', 'Non installé.', 'Désactivés jusqu’à un essai réel encadré.',
                    '0,10 USD', 'Lire l’agenda Clio', 'l’adaptateur CourtListener reste la voie par défaut', 'Recherche de décisions'):
        verifier(attendu in texte, 'fiche LegalMCP : « %s » absent' % attendu)
    verifier(not re.search(CODE_BRUT, texte), 'code interne à l’écran : %s' % (re.findall(CODE_BRUT, texte)[:5],))
    verifier(carte.locator('button:has-text("Activer")').count() == len(LM.OUTILS_CLIO), 'un bouton « Activer » par outil Clio attendu')
    s.capture(sortie / 'P119k-legalmcp-1440.png')
    s.propre('Fiche LegalMCP (1440 px)')

    # ------------------------------------------------------------------ 2. installation : empreinte mal formée refusée, rien de téléchargé
    carte.locator('summary:has-text("Installer LegalMCP")').click()
    champ = carte.locator('input[name="revision"]')
    verifier(champ.input_value() == LM.REVISION_PROPOSEE, 'révision proposée non préremplie')
    carte.locator('input[name="empreinte"]').fill('abc')
    p.once('dialog', lambda d: d.accept())
    with p.expect_response(lambda r: '/m56117/us/legalmcp/installer' in r.url, timeout=int(15000 * parcours_delai.facteur())) as rep:
        carte.locator('button:has-text("Installer")').click()
    verifier(rep.value.status == 422 and rep.value.json().get('error') == 'empreinte_invalide', 'refus attendu : %s' % rep.value.text()[:200])
    _attendre_texte(p, LM.MESSAGES['empreinte_invalide'])
    with banc.desk() as d:
        verifier(LM.installation(d) is None, 'une installation a été désignée malgré le refus')
    s.erreurs[:] = [x for x in s.erreurs if 'status of 422' not in x]   # seul le refus VOULU est écarté du contrôle de la console
    s.propre('Installation refusée (empreinte mal formée)')

    # ------------------------------------------------------------------ 3. outil Clio sans jeton : refus lisible
    s.aller('/parametres?rubrique=connexions&famille=droit_americain&etape=2#cx52')
    ligne = p.locator(CARTE + ' .us119-lm-clio li', has_text='Lire l’agenda Clio')
    with p.expect_response(lambda r: '/m56117/us/legalmcp/outil' in r.url, timeout=int(15000 * parcours_delai.facteur())) as rep:
        ligne.locator('button:has-text("Activer")').click()
    verifier(rep.value.json().get('error') == 'jeton_clio_requis', 'refus Clio attendu : %s' % rep.value.text()[:200])
    _attendre_texte(p, LM.MESSAGES['jeton_clio_requis'])
    with banc.desk() as d:
        verifier(not LM.outil_actif(d, 'get_calendar'), 'outil Clio activé sans jeton')
        verifier(not US.actif(d, US.P_LEGALMCP), 'LegalMCP activé')
    s.erreurs[:] = [x for x in s.erreurs if 'status of 422' not in x]   # refus VOULU
    s.propre('Outil Clio sans jeton')

    # ------------------------------------------------------------------ 4. installation fictive désignée par le banc
    with banc.desk() as d:
        racine = Path(d.c['state_dir']) / LM.DOSSIER
    racine.mkdir(parents=True, exist_ok=True)
    (racine / 'installation.json').write_text(json.dumps({'revision': 'b' * 40, 'empreinte': 'c' * 64, 'le': '2026-12-07T10:00:00+00:00',
                                                          'par': 'cabinet', 'licence': 'MIT'}), encoding='utf-8')
    s.aller('/parametres?rubrique=connexions&famille=droit_americain&etape=3#cx52')
    texte = p.locator(CARTE).inner_text()
    verifier('Installé' in texte and 'révision bbbbbbbbbbbb' in texte, 'installation non affichée : %r' % texte[texte.find('Logiciel distinct'):][:600])
    verifier('Mettre à jour l’installation' in texte, 'action « Mettre à jour l’installation » absente')
    s.propre('Fiche LegalMCP installée')

    # ------------------------------------------------------------------ 5. 390 px, thème sombre
    p.set_viewport_size({'width': 390, 'height': 844})
    s.aller('/parametres?rubrique=connexions&famille=droit_americain&etape=4#cx52')
    verifier(p.evaluate(SANS_DEFILEMENT), 'défilement horizontal à 390 px (fiche LegalMCP)')
    p.locator(CARTE).scroll_into_view_if_needed()
    s.capture(sortie / 'P119k-legalmcp-390.png')
    p.emulate_media(color_scheme='dark')
    p.set_viewport_size({'width': 1440, 'height': 950})
    s.aller('/parametres?rubrique=connexions&famille=droit_americain&etape=5#cx52')
    s.capture(sortie / 'P119k-legalmcp-sombre.png')
    p.emulate_media(color_scheme='light')
    s.propre('Fiche LegalMCP : 390 px et sombre')
    (racine / 'installation.json').unlink()


PARCOURS = (('P119k', 'Paramètres › Connexions : LegalMCP (logiciel local) désactivé, PACER désactivés jusqu’à un essai encadré, Clio un par un, '
             'installation refusée sans empreinte valide, 390 px, sombre', p119k_legalmcp),)
