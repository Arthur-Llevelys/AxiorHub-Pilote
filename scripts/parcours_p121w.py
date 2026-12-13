"""5.6.121 (lot OW) : parcours P121w du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun service réel).

P121w — carte Open WebUI des Paramètres, partie « qualification d'Open WebUI » :
- état du lanceur root posé à la main (Open WebUI 0.13.5, retour automatique après l'essai de la 0.14.0, routes en écart) et veille des
  versions déjà lue (0.14.1 non encore essayée, 0.14.0 correctif de sécurité) : AUCUNE lecture réelle de la liste des versions (la dernière
  vérification est datée d'aujourd'hui ; rien n'est demandé à GitHub, aucune requête ne sort du banc) ;
- la rubrique Open WebUI montre : le retour automatique et ses écarts, « correctif de sécurité », « non encore essayée avec AxiorHub »,
  « Rien n'est installé automatiquement », la 0.14.0 « essayée au banc » avec son avertissement à cocher (décoché), l'explication des
  fonctions d'Open WebUI qui doublent AxiorHub ;
- « Couper la veille des versions » : la page se recharge, « Veille coupée », bouton « Rallumer la veille des versions », liste des
  versions retirée ; « Rallumer » la remet ;
- 390 px : pas de défilement horizontal ; aucune erreur JavaScript ni CSP, aucune requête hors du banc ; captures.
"""
from datetime import datetime, timezone
import json
from pathlib import Path

ROUTE = '/parametres?rubrique=openwebui'


def _nav():
    import __main__ as nav
    return nav


def _preparer(banc):
    from agent import openwebui_maj56113 as MAJ, openwebui_qualif56121 as Q
    with banc.desk() as d:
        dossier = MAJ.dossier(d)
        dossier.mkdir(parents=True, exist_ok=True)
        (dossier / 'etat.json').write_text(json.dumps({
            'version': '0.13.5', 'precedente': '', 'reglages': {},
            'retour_automatique': {'version_essayee': '0.14.0', 'version_remise': '0.13.5', 'at': '2026-12-12T08:00:00+00:00',
                                   'routes_en_ecart': ['/api/v1/folders/ : statut 404']}}), encoding='utf-8')
        d.setting(Q.VEILLE_ACTIVE, True)
        d.setting(Q.VEILLE, {'verifie_le': datetime.now(timezone.utc).replace(microsecond=0).isoformat(), 'erreur': '',
                             'publiees': [{'version': '0.14.1', 'publiee': '2026-12-15T10:00:00Z', 'securite': False,
                                           'url': 'https://github.com/open-webui/open-webui/releases/tag/v0.14.1'},
                                          {'version': '0.14.0', 'publiee': '2026-12-07T23:23:39Z', 'securite': True,
                                           'url': 'https://github.com/open-webui/open-webui/releases/tag/v0.14.0'}],
                             'catalogue': {'etat': 'absent', 'message': Q.MESSAGES['catalogue_absent']}})


def p121w_qualification(banc, s):
    nav = _nav()
    verifier = nav.verifier
    p = s.page
    sortie = Path(getattr(banc, 'sortie', '.') or '.')
    sortie.mkdir(parents=True, exist_ok=True)
    _preparer(banc)
    s.connecter()
    s.aller(ROUTE)
    carte = p.locator('#cv121-openwebui')
    verifier(carte.count() == 1 and carte.is_visible(), 'P121w : partie « qualification d’Open WebUI » absente de la carte')
    texte = carte.inner_text()
    for attendu in ('Retour automatique effectué', '/api/v1/folders/ : statut 404', 'correctif de sécurité', 'non encore essayée avec AxiorHub',
                    'Rien n’est installé automatiquement', 'Fonctions d’Open WebUI qui doublent AxiorHub', 'Aucun catalogue signé publié'):
        verifier(attendu in texte, 'P121w : « %s » absent' % attendu)
    banc_ = p.locator('form.cv113-maj', has=p.locator('input[name=version][value="0.14.0"]'))
    verifier(banc_.count() == 1 and 'essayée au banc' in banc_.inner_text(), 'P121w : 0.14.0 « essayée au banc » non proposée')
    verifier(not banc_.locator('input[name=confirmation_non_essayee]').is_checked(), 'P121w : avertissement de la 0.14.0 coché d’avance')
    s.propre('Open WebUI, qualification')
    s.capture(sortie / 'P121w-carte.png')
    couper = carte.locator('form[data-api$="maj/veille"] button')
    verifier(couper.inner_text().strip() == 'Couper la veille des versions', 'P121w : bouton « Couper la veille des versions » absent')
    nav.envoyer(p, '/maj/veille', lambda: couper.click(), 'couper la veille')
    carte = p.locator('#cv121-openwebui')
    verifier('Veille coupée' in carte.inner_text() and carte.locator('ul.cv121-versions').count() == 0,
             'P121w : veille coupée non dite, ou liste des versions encore affichée')
    rallumer = carte.locator('form[data-api$="maj/veille"] button')
    verifier(rallumer.inner_text().strip() == 'Rallumer la veille des versions', 'P121w : bouton « Rallumer la veille des versions » absent')
    s.propre('veille coupée')
    nav.envoyer(p, '/maj/veille', lambda: rallumer.click(), 'rallumer la veille')
    verifier(p.locator('#cv121-openwebui ul.cv121-versions li').count() == 2, 'P121w : liste des versions non rétablie')
    s.propre('veille rallumée')
    p.set_viewport_size({'width': 390, 'height': 844})
    s.aller(ROUTE)
    largeur = p.evaluate('() => [document.documentElement.scrollWidth, window.innerWidth]')
    verifier(largeur[0] <= largeur[1] + 1, 'P121w : la carte élargit la page à 390 px (%s)' % largeur)
    s.capture(sortie / 'P121w-390.png')
    s.propre('Open WebUI, 390 px')
    p.set_viewport_size({'width': 1920, 'height': 1080})


PARCOURS = (('P121w', 'Paramètres › Open WebUI — veille des versions, correctif de sécurité, version au banc, retour automatique, fonctions '
             'qui doublent AxiorHub ; couper et rallumer la veille (aucune lecture réelle)', p121w_qualification),)
