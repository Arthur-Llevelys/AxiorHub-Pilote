"""5.6.89 : jetons de l'interface (audit 5.6.88, §§ 15 et 16). Une seule palette, aucune par page.

Les valeurs viennent du paquet verrouillé ``@carbon/themes`` (fichier généré ``ui_jetons_carbon5689``) : Gray 10 en clair, Gray 100 en sombre. Trois repères de la charte passent
devant le thème (succès, IA, avertissement écrit) ; ils sont déclarés ici, et leurs contrastes sont contrôlés par ``tests/test_v5689_carbon.py``.

Les pages non migrées suivent sans modification : les variables CSS existantes (``--ws-*``, ``--ax-*``…) reçoivent une valeur de jeton. La feuille ne s'applique que sous
``body[data-carbon]`` : éteindre le drapeau du thème rend la présentation d'origine, sans rien retirer. Elle est générée par ``scripts/build-css.py`` dans ``v5689-carbon-jetons.css``.

Couleurs personnelles (``tableau5688``) : la palette fermée de la 5.6.88 est reprise comme jeton de marque, après contrôle de contraste sur les fonds de chaque thème.
Une couleur qui échoue n'est pas émise : la personne garde le bleu d'origine plutôt qu'un texte illisible.
"""
from pathlib import Path
import re

from .ui_jetons_carbon5689 import THEMES

STATIC = Path(__file__).resolve().parent / 'static'
CLAIR, SOMBRE = 'g10', 'g100'
# Charte du chapitre 16, par-dessus le thème Carbon. Le texte de succès Carbon en clair (#24a148) ne passe pas 4,5:1 sur Gray 10 ; le repère #198038 du cahier, si.
CHARTE = {CLAIR: {'support-success': '#198038', 'text-error': '#da1e28', 'support-error': '#da1e28', 'link-primary': '#0f62fe', 'interactive': '#0f62fe',
                  'ui-ia': '#6929c4', 'ui-ia-doux': '#f6f2ff', 'ui-action-doux': '#edf5ff', 'ui-succes-doux': '#defbe6', 'ui-erreur-doux': '#fff1f1', 'ui-attention-doux': '#fcf4d6',
                  'ui-attention-texte': '#684e00', 'ui-nav': '#161616', 'ui-nav-bord': '#393939', 'ui-nav-texte': '#f4f4f4', 'ui-nav-actif': '#393939', 'ui-nav-accent': '#78a9ff', 'ui-sur-action': '#ffffff'},
          SOMBRE: {'support-success': '#42be65', 'text-error': '#ff8389', 'support-error': '#ff8389', 'link-primary': '#78a9ff', 'interactive': '#78a9ff',
                   'ui-ia': '#be95ff', 'ui-ia-doux': '#31135e', 'ui-action-doux': '#001d6c', 'ui-succes-doux': '#022d0d', 'ui-erreur-doux': '#520408', 'ui-attention-doux': '#302400',
                   'ui-attention-texte': '#f1c21b', 'ui-nav': '#262626', 'ui-nav-bord': '#525252', 'ui-nav-texte': '#f4f4f4', 'ui-nav-actif': '#393939', 'ui-nav-accent': '#78a9ff', 'ui-sur-action': '#161616'}}
# Jetons de contexte : Carbon les pose par couche ; la page reste sur la couche 1, le champ de saisie sur la couche 2 (blanc sur blanc serait invisible).
CONTEXTE = {'layer': 'layer-01', 'layer-hover': 'layer-hover-01', 'layer-active': 'layer-active-01', 'layer-selected': 'layer-selected-01', 'layer-selected-hover': 'layer-selected-hover-01',
            'layer-accent': 'layer-accent-01', 'layer-background': 'layer-background-01', 'field': 'field-02', 'field-hover': 'field-hover-02', 'border-subtle': 'border-subtle-01',
            'border-strong': 'border-strong-01', 'border-tile': 'border-tile-01', 'popover-background-color': 'layer-01', 'popover-text-color': 'text-primary'}
# Variables existantes -> jeton. Les pages anciennes les lisent sans le savoir. ``--ws-accent`` sert à la fois de fond de bouton et de couleur de texte : en sombre, c'est une teinte claire, avec une encre sombre dessus.
HERITAGE = {'--ws-paper': 'background', '--ws-surface': 'layer-01', '--ws-surface-alt': 'layer-02', '--ws-card': 'layer-01', '--ws-panel': 'layer-01', '--ws-soft': 'layer-02', '--ws-ink': 'text-primary', '--ws-text': 'text-primary',
            '--ws-muted': 'text-secondary', '--ws-accent': 'interactive', '--ws-accent-hover': 'link-primary-hover', '--ws-accent-soft': 'ui-action-doux', '--ws-border': 'border-subtle-01', '--ws-line': 'border-subtle-01',
            '--ws-outline': 'focus', '--ws-sidebar': 'ui-nav', '--ws-sidebar-border': 'ui-nav-bord', '--ws-sidebar-text': 'ui-nav-texte', '--ws-ai-blue': 'interactive', '--ui-text': 'text-primary', '--ui-secondary-text': 'text-secondary',
            '--ax-bg': 'background', '--ax-card': 'layer-01', '--ax-surface': 'layer-01', '--ax-surface-2': 'layer-02', '--ax-ink': 'text-primary', '--ax-text': 'text-primary', '--ax-mute': 'text-secondary', '--ax-muted': 'text-secondary',
            '--ax-muted-text': 'text-secondary', '--ax-line': 'border-subtle-01', '--ax-border': 'border-subtle-01', '--ax-accent': 'interactive', '--ax-accent-ink': 'ui-sur-action', '--ax-ok': 'support-success', '--ax-bad': 'text-error',
            '--ax-warn': 'ui-attention-texte', '--ax-soft': 'ui-action-doux', '--v391-blue': 'interactive', '--v391-blue-soft': 'ui-action-doux', '--v391-line': 'border-subtle-01', '--ux392-accent': 'interactive', '--ux392-accent-soft': 'ui-action-doux',
            '--ux392-line': 'border-subtle-01', '--ux392-muted': 'text-secondary',
            # Alias calculés une fois pour toutes sur la racine par v430.css et v363.css : les jetons étant posés sur <body>, ils sont repris ici.
            '--ink': 'text-primary', '--accent': 'interactive', '--paper': 'background', '--background': 'background', '--panel': 'layer-01', '--surface': 'layer-01', '--surface-2': 'layer-02', '--text': 'text-primary',
            '--border': 'border-subtle-01', '--muted': 'text-secondary'}
# 5.6.96 (lot affichage, U03) : typographie centralisée. Figtree par défaut (décision du cabinet du 9 novembre 2026, fichier local, aucun CDN),
# IBM Plex Sans et la police du système en variantes (``<html data-police="plex|systeme">``, préférence par compte dans ``tableau5688``).
# Chaque pile se termine par les polices du système : un fichier absent ou bloqué laisse un texte lisible. Tailles en rem (15 px de corps,
# 14 px au plus petit, titres hiérarchisés), deux graisses seulement (400 et 600), interlignage 1,5.
REPLI = '"Segoe UI", system-ui, -apple-system, Roboto, "Helvetica Neue", Arial, sans-serif'
POLICES = {'figtree': '"Figtree", ' + REPLI, 'plex': '"IBM Plex Sans", ' + REPLI, 'systeme': REPLI}
POLICE_DEFAUT = 'figtree'
TAILLES = {'corps': '.9375rem', 'petit': '.875rem', 'titre-1': '1.5rem', 'titre-2': '1.125rem', 'titre-3': '1rem', 'interligne': '1.5'}
# (famille, graisses déclarées, fichier) : le fichier Figtree est variable (300 à 900) ; Plex a un fichier par graisse.
FICHIERS_POLICE = (('Figtree', '300 900', 'figtree-latin.woff2'), ('IBM Plex Sans', '400', 'plex-sans-400.woff2'), ('IBM Plex Sans', '600', 'plex-sans-600.woff2'),
                   ('Inter', '100 900', 'inter-variable.woff2'))   # 5.6.113 (lot 7) : Inter 4.1, fichier variable officiel (rsms/inter), style « Épuré »

# 5.6.113 (lot 7) : style « Épuré », inspiré d'Open WebUI (dépôt public, src/app.css et src/tailwind.css : gris neutres, police Inter, boutons
# noir et blanc). On reprend un style, jamais le nom, le logo ni des fichiers d'Open WebUI. Les jetons ci-dessous passent devant le thème
# Carbon sous ``<html data-style="epure">`` (feuille générée) ; HERITAGE les diffuse vers les anciennes variables. Contrastes contrôlés par
# ``tests/test_v56113_epure.py`` : texte 4,5:1 au moins, contrôles et focus 3:1 au moins, en clair et en sombre.
GRIS = {'50': '#f8f8f8', '100': '#ebebeb', '200': '#e4e4e4', '300': '#cecece', '400': '#b4b4b4', '500': '#9b9b9b', '600': '#666666', '700': '#4d4d4d',
        '800': '#333333', '850': '#262626', '900': '#161616', '950': '#0d0d0d'}
POLICE_EPURE = '"Inter", ' + REPLI
# Bord des champs : le gris-400 d'Open WebUI ne donne pas 3:1 sur blanc (2,0:1) ; #8a8a8a (3,4:1) et #6e6e6e sur #171717 (3,4:1) le donnent.
EPURE_CLAIR = {
    'background': '#ffffff', 'layer-01': '#ffffff', 'layer-02': GRIS['50'], 'layer-03': '#ffffff', 'layer-background-01': '#ffffff',
    'layer-hover-01': GRIS['50'], 'layer-hover-02': GRIS['100'], 'layer-active-01': GRIS['200'], 'layer-selected-01': GRIS['100'],
    'layer-selected-hover-01': GRIS['200'], 'layer-accent-01': GRIS['100'], 'field-01': '#ffffff', 'field-02': '#ffffff', 'field-hover-02': GRIS['50'],
    'border-subtle': GRIS['100'], 'border-subtle-00': GRIS['100'], 'border-subtle-01': GRIS['100'], 'border-subtle-02': GRIS['200'], 'border-tile-01': GRIS['200'],
    'border-strong': '#8a8a8a', 'border-strong-01': '#8a8a8a', 'border-strong-02': '#8a8a8a', 'border-interactive': GRIS['900'],
    'text-primary': GRIS['900'], 'text-secondary': GRIS['600'], 'text-helper': GRIS['600'], 'text-placeholder': GRIS['600'],
    'icon-primary': GRIS['900'], 'icon-secondary': GRIS['600'], 'interactive': GRIS['900'], 'link-primary': GRIS['900'], 'link-primary-hover': GRIS['700'],
    'focus': GRIS['900'], 'button-primary': GRIS['900'], 'button-primary-hover': GRIS['800'], 'button-primary-active': GRIS['700'],
    'notification-background-info': GRIS['50'], 'ui-action-doux': GRIS['50'],
    'ui-nav': GRIS['50'], 'ui-nav-texte': GRIS['900'], 'ui-nav-actif': GRIS['100'], 'ui-nav-bord': GRIS['100'], 'ui-nav-accent': GRIS['900'], 'ui-sur-action': '#ffffff'}
EPURE_SOMBRE = {
    'background': '#171717', 'layer-01': '#171717', 'layer-02': GRIS['850'], 'layer-03': GRIS['800'], 'layer-background-01': '#171717',
    'layer-hover-01': GRIS['850'], 'layer-hover-02': GRIS['800'], 'layer-active-01': GRIS['700'], 'layer-selected-01': GRIS['850'],
    'layer-selected-hover-01': GRIS['800'], 'layer-accent-01': GRIS['800'], 'field-01': '#171717', 'field-02': '#171717', 'field-hover-02': GRIS['850'],
    'border-subtle': GRIS['800'], 'border-subtle-00': GRIS['800'], 'border-subtle-01': GRIS['800'], 'border-subtle-02': GRIS['700'], 'border-tile-01': GRIS['800'],
    'border-strong': '#6e6e6e', 'border-strong-01': '#6e6e6e', 'border-strong-02': '#6e6e6e', 'border-interactive': GRIS['50'],
    'text-primary': GRIS['50'], 'text-secondary': GRIS['400'], 'text-helper': GRIS['400'], 'text-placeholder': GRIS['500'],
    'icon-primary': GRIS['50'], 'icon-secondary': GRIS['400'], 'interactive': GRIS['50'], 'link-primary': GRIS['50'], 'link-primary-hover': GRIS['300'],
    'focus': GRIS['50'], 'button-primary': GRIS['700'], 'button-primary-hover': GRIS['600'], 'button-primary-active': GRIS['800'],
    'notification-background-info': GRIS['850'], 'ui-action-doux': GRIS['850'],
    'ui-nav': GRIS['950'], 'ui-nav-texte': GRIS['50'], 'ui-nav-actif': GRIS['850'], 'ui-nav-bord': GRIS['850'], 'ui-nav-accent': GRIS['50'], 'ui-sur-action': GRIS['900']}
# Feuilles des écrans les plus vus dont les couleurs bleutées écrites en dur passent par ``var(--ep-RRGGBB, #RRGGBB)`` (scripts/epure-couleurs.py) :
# en Classique la variable n'existe pas et la valeur d'origine s'applique telle quelle ; en Épuré, elle vaut le gris de même luminance
# (même contraste avec tout ce qui l'entoure, donc rien de moins lisible).
FEUILLES_EPUREES = ('v320.css', 'v520.css', 'v530.css', 'v5625.css', 'v5628.css', 'v5631.css', 'v5651.css', 'v5653.css', 'v5695-aujourdhui.css', 'v5696-accueil.css',
                    'v5696-courriels.css', 'v5696-affichage.css', 'v5697-dossiers.css', 'v5697-agenda.css', 'v56100-accueil.css', 'v56100-dossiers.css',
                    'v56100-produire.css', 'v56101-aujourdhui.css', 'v56101-familles.css', 'v56101-volet.css', 'v56102-navigation.css', 'v56106-liste.css',
                    'v56106-lecteur.css', 'v56108-accueil.css', 'v56108-agenda.css', 'v56109-produire.css', 'v56109-historique.css')


def jetons(theme):
    """Valeurs complètes d'un thème : Carbon verrouillé, puis la charte, puis les jetons de contexte."""
    table = {**THEMES[theme], **CHARTE[theme]}
    table.update({k: table[v] for k, v in CONTEXTE.items()})
    return table


def jetons_epure(theme):
    """5.6.113 (lot 7) : thème Carbon, charte, puis les jetons « Épuré », puis les jetons de contexte recalculés."""
    table = {**THEMES[theme], **CHARTE[theme], **(EPURE_CLAIR if theme == CLAIR else EPURE_SOMBRE)}
    table.update({k: table[v] for k, v in CONTEXTE.items()})
    return table


def gris_equivalent(couleur):
    """Gris neutre de même luminance relative (au plus près) : le contraste avec tout voisin reste celui de la couleur d'origine."""
    cible = luminance(couleur)
    v = min(range(256), key=lambda n: abs(luminance('#%02x%02x%02x' % (n, n, n)) - cible))
    return '#%02x%02x%02x' % (v, v, v)


def bleutee(couleur):
    """Couleur « de marque » à neutraliser en Épuré : teinte entre 180 et 260 degrés (bleus, bleus-gris, ardoises) et saturation visible.
    Les rouges, jaunes, verts et violets (erreur, attention, succès, IA) gardent leur sens et leur couleur."""
    import colorsys
    c = couleur.lstrip('#').lower()
    if len(c) == 3:
        c = ''.join(x * 2 for x in c)
    if not re.fullmatch(r'[0-9a-f]{6}', c):
        return False
    h, l, s_ = colorsys.rgb_to_hls(*(int(c[i:i + 2], 16) / 255 for i in (0, 2, 4)))
    return s_ >= .08 and 180 <= h * 360 <= 260 and 0 < l < 1


def _variables_ep():
    """Variables ``--ep-RRGGBB`` réellement employées par les feuilles épurées, avec leur gris équivalent."""
    vues = set()
    for nom in FEUILLES_EPUREES:
        chemin = STATIC / nom
        if chemin.is_file():
            vues.update(re.findall(r'var\(--ep-([0-9a-f]{6}),', chemin.read_text(encoding='utf-8')))
    return ';'.join('--ep-%s:%s' % (h, gris_equivalent('#' + h)) for h in sorted(vues))


def feuille_epure(employes):
    """Bloc « Épuré » de la feuille des jetons : clair, sombre (choix de la personne, sinon le système), gris des couleurs écrites en dur,
    police Inter. Tout est sous ``:root[data-style=epure]`` : sans l'attribut (style Classique), aucune de ces règles ne s'applique."""
    clair = _declarations(jetons_epure(CLAIR), employes)
    sombre = _declarations(jetons_epure(SOMBRE), employes)
    ep = _variables_ep()
    fonds = (':root[data-style=epure]{background:%s}\n:root[data-style=epure][data-theme=dark]{background:%s}\n'   # sous le corps d'une page courte
             '@media (prefers-color-scheme:dark){:root[data-style=epure]:not([data-theme=light]){background:%s}}\n') % (
        EPURE_CLAIR['background'], EPURE_SOMBRE['background'], EPURE_SOMBRE['background'])
    return ((':root[data-style=epure]{%s}\n' % ep if ep else '') + fonds +
            ':root[data-style=epure] body[data-carbon]{--ui-police:' + POLICE_EPURE + ';' + clair + '}\n'
            ':root[data-style=epure][data-theme=dark] body[data-carbon]{' + sombre + '}\n'
            '@media (prefers-color-scheme:dark){:root[data-style=epure]:not([data-theme=light]) body[data-carbon]{' + sombre + '}}\n')


def _canal(valeur):
    valeur /= 255
    return valeur / 12.92 if valeur <= .03928 else ((valeur + .055) / 1.055) ** 2.4


def luminance(couleur):
    couleur = couleur.lstrip('#')
    if len(couleur) == 3:
        couleur = ''.join(c * 2 for c in couleur)
    rouge, vert, bleu = (int(couleur[i:i + 2], 16) for i in (0, 2, 4))
    return .2126 * _canal(rouge) + .7152 * _canal(vert) + .0722 * _canal(bleu)


def contraste(a, b):
    """Rapport WCAG entre deux couleurs hexadécimales opaques."""
    haut, bas = sorted((luminance(a), luminance(b)), reverse=True)
    return (haut + .05) / (bas + .05)


def accent_conforme(nom):
    """Une couleur personnelle ne devient jeton de marque que si elle se lit partout où elle sert : texte sur les deux fonds de page, et texte posé sur elle (bouton)."""
    from .tableau5688 import ACCENTS, ENCRE_SOMBRE
    clair, sombre = ACCENTS[nom][1], ACCENTS[nom][2]
    if not clair:
        return True
    fonds = jetons(CLAIR), jetons(SOMBRE)
    return all(contraste(clair[i], fonds[0]['layer-01']) >= 4.5 and contraste(clair[i], fonds[0]['background']) >= 4.5 and contraste(clair[i], '#ffffff') >= 4.5 for i in (0, 1)) and all(
        contraste(sombre[i], fonds[1]['layer-01']) >= 4.5 and contraste(sombre[i], fonds[1]['background']) >= 4.5 and contraste(sombre[i], ENCRE_SOMBRE) >= 4.5 for i in (0, 1))


def _employes():
    """Jetons réellement lus par les composants embarqués ou nos feuilles : le reste n'est pas émis."""
    texte = ''
    for name in ('carbon5682.js', 'v5689-carbon.css'):
        path = STATIC / name
        if path.is_file():
            texte += path.read_text(encoding='utf-8')
    return set(re.findall(r'var\(--cds-([a-z0-9-]+)', texte))


def _declarations(table, employes):
    cds = ';'.join('--cds-%s:%s' % (k, table[k]) for k in sorted(employes) if k in table)
    propres = ';'.join('--%s:%s' % (k, v) for k, v in sorted(table.items()) if k.startswith('ui-'))
    anciens = ';'.join('%s:%s' % (k, table[v]) for k, v in sorted(HERITAGE.items()))
    return cds + ';' + propres + ';' + anciens + ';--ws-hero:' + table['layer-01']


def _accents():
    from .tableau5688 import ACCENTS, ENCRE_SOMBRE
    regles = []
    for nom, (_, clair, sombre) in ACCENTS.items():
        if not clair or not accent_conforme(nom):
            continue
        for portee, teinte, encre in ((':root', clair, '#ffffff'), (':root[data-theme=dark]', sombre, ENCRE_SOMBRE)):
            valeurs = ('--ui-marque:%s;--ui-marque-survol:%s;--ui-marque-doux:%s;--ui-sur-marque:%s;--ws-accent:%s;--ws-accent-hover:%s;--ws-accent-soft:%s;--ax-accent:%s;--ax-accent-ink:%s;'
                       '--ax-soft:%s;--cds-link-primary:%s;--cds-interactive:%s') % (teinte[0], teinte[1], teinte[2], encre, teinte[0], teinte[1], teinte[2], teinte[0], encre, teinte[2], teinte[0], teinte[0])
            regles.append('%s body[data-carbon] .c530[data-accent=%s]{%s}' % (portee, nom, valeurs))
    return regles


def feuille():
    """Texte de ``v5689-carbon-jetons.css``. Le thème sombre suit le réglage de la personne, sinon celui du système (même règle que ``v320.js``)."""
    employes = _employes() | set(CONTEXTE)
    clair = _declarations(jetons(CLAIR), employes)
    sombre = _declarations(jetons(SOMBRE), employes)
    faces, typo, piles = polices()   # 5.6.96 (U03) : la typographie entre dans le bloc des jetons ; les variantes suivent les thèmes
    return ('/* 5.6.89 : fichier généré par scripts/build-css.py depuis agent/ui_tokens5689.py. Ne pas modifier : modifier le module. */\n' + faces +
            'body[data-carbon]{color-scheme:light;' + typo + '--ui-marque:var(--cds-interactive);--ui-marque-survol:var(--cds-link-primary-hover);--ui-marque-doux:var(--ui-action-doux);--ui-sur-marque:var(--ui-sur-action);' + clair + '}\n'
            ':root[data-theme=dark] body[data-carbon]{color-scheme:dark;' + sombre + '}\n'
            '@media (prefers-color-scheme:dark){:root:not([data-theme=light]) body[data-carbon]{color-scheme:dark;' + sombre + '}}\n' +
            feuille_epure(employes) + piles + '\n'.join(_accents()) + '\n')   # 5.6.113 (lot 7) : « Épuré » avant les choix personnels (police, accent)


def version_fichier(nom):
    """5.6.96 (U07) : empreinte de contenu d'un fichier statique (12 caractères de sha256) : l'adresse change avec le fichier, jamais sans lui."""
    from hashlib import sha256
    return sha256((STATIC / nom).read_bytes()).hexdigest()[:12]


def polices():
    """5.6.96 (U03, U07) : déclarations ``@font-face`` aux adresses versionnées par le contenu (cache privé immuable, comme les ``?v=``),
    puis les déclarations de la pile par défaut (``--ui-police``) et des tailles (``--ui-taille-*``), posées dans le bloc ``body[data-carbon]``
    des jetons, et les variantes (``<html data-police>``). Retour : (faces, déclarations, variantes)."""
    faces = ''.join('@font-face{font-family:"%s";font-style:normal;font-weight:%s;font-display:swap;src:url(%s?v=%s) format("woff2")}\n' % (
        famille, graisses, nom, version_fichier(nom)) for famille, graisses, nom in FICHIERS_POLICE)
    tailles = ';'.join('--ui-%s:%s' % (k if k == 'interligne' else 'taille-' + k, v) for k, v in TAILLES.items())
    piles = ''.join(':root[data-police=%s] body[data-carbon]{--ui-police:%s}\n' % (k, v) for k, v in POLICES.items() if k != POLICE_DEFAUT)
    return faces, '--ui-police:%s;%s;' % (POLICES[POLICE_DEFAUT], tailles), piles


def ecrire():
    (STATIC / 'v5689-carbon-jetons.css').write_text(feuille(), encoding='utf-8', newline='\n')
