"""5.6.114 (lot interface) : parcours P114i du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun réseau).

P114i — adresse avec ``?p=…``, icône des pages, « État du système » :
- B1 : Dossiers ouvert avec ``?p=2&label=x`` (lien venu d'ailleurs) s'affiche, sans « Interface indisponible » ;
- B2 : la page déclare l'icône d'AxiorHub (une seule fois), et l'icône est servie ; une page d'erreur (adresse inconnue) la déclare aussi ;
- B12 et B13 : « État du système » montre le contrôle d'intégrité des bases (desk.sqlite3 intègre) et les requêtes en cours ;
- 390 px clair et sombre sans défilement horizontal ; aucune erreur JavaScript ni CSP ; captures.
"""
SANS_DEFILEMENT = 'document.documentElement.scrollWidth <= window.innerWidth + 1'
ICONES = "() => Array.from(document.querySelectorAll('link[rel=icon]')).map(l => l.getAttribute('href'))"


def _nav():
    import __main__ as nav
    return nav


def p114i_interface(banc, s):
    nav = _nav()
    verifier, p, sortie = nav.verifier, s.page, banc.sortie
    s.connecter()
    p.set_viewport_size({'width': 1366, 'height': 900})
    r = s.aller('/dossiers?p=2&label=x')
    verifier(r is not None and r.status == 200, 'P114i : /dossiers?p=2&label=x répond %s' % (r.status if r else '?'))
    verifier('Interface indisponible' not in p.inner_text('body'), 'P114i : écran « Interface indisponible » avec ?p=2&label=x')
    icones = p.evaluate(ICONES)
    verifier(len([h for h in icones if h.endswith('axiorhub-icon-192.png')]) == 1, 'P114i : icône 192 px déclarée %r' % icones)
    reponse = p.request.get(banc.origine + icones[0] if icones and icones[0].startswith('/') else banc.url + '/static/axiorhub-icon-192.png')
    verifier(reponse.ok and reponse.body()[:4] == b'\x89PNG', 'P114i : icône non servie (HTTP %d)' % reponse.status)
    s.capture(sortie / 'P114i-dossiers-page-2.png')
    s.propre('Dossiers ?p=2&label=x')
    r = s.aller('/adresse-inconnue-du-banc-114')
    verifier(r is not None and r.status == 404, 'P114i : adresse inconnue : HTTP %s' % (r.status if r else '?'))
    verifier(any(h.endswith('axiorhub-icon-192.png') for h in p.evaluate(ICONES)), 'P114i : page d’erreur sans icône')
    s.capture(sortie / 'P114i-page-erreur.png')
    s.erreurs.clear()   # « Failed to load resource : 404 » de la page d'erreur elle-même, attendu
    s.propre('page d’erreur')
    s.aller('/etat-systeme?integrite=1')
    section = p.locator('#integrite114')
    verifier(section.count() == 1 and 'desk.sqlite3' in section.inner_text() and 'Intègre' in section.inner_text(),
             'P114i : contrôle d’intégrité absent ou base non intègre')
    charge = p.locator('#charge114')
    verifier(charge.count() == 1 and 'En cours' in charge.inner_text(), 'P114i : « Requêtes en cours » absent')
    s.capture(sortie / 'P114i-etat-systeme.png')
    s.propre('État du système')
    for schema in ('light', 'dark'):
        p.emulate_media(color_scheme=schema)
        p.set_viewport_size({'width': 390, 'height': 844})
        s.aller('/etat-systeme')
        verifier(p.evaluate(SANS_DEFILEMENT), 'P114i : défilement horizontal à 390 px (%s)' % schema)
        s.capture(sortie / ('P114i-390-%s.png' % ('clair' if schema == 'light' else 'sombre')))
        s.propre('État du système, 390 px, %s' % schema)
    p.emulate_media(color_scheme='light')
    p.set_viewport_size({'width': 1366, 'height': 900})


PARCOURS = (('P114i', 'Adresse avec ?p=, icône des pages et de la page d’erreur, État du système (intégrité, requêtes en cours), 390 px', p114i_interface),)
