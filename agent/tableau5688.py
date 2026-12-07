"""5.6.88 : page Aujourd'hui personnalisable, pour chaque personne : ordre et masquage des blocs, couleur d'accent, retour aux réglages d'origine.

Le serveur range réellement les blocs dans l'ordre choisi : l'ordre du code est celui de la lecture au clavier et au lecteur d'écran (pas d'ordre
visuel en CSS). Les bandeaux d'alerte (plafond de l'IA, modèle injoignable) ne sont pas des blocs : ils ne se masquent pas.
Les couleurs forment une palette fermée : le contraste de chacune est contrôlé en clair et en sombre (``tests/test_v5688_crm.py``), et une
couleur hors de la liste est refusée par le serveur. Les valeurs sont reprises à l'identique dans ``static/v5688-crm.css``.
"""
from datetime import datetime, timezone
from html import escape as e
import json
import re

from .common import Stop

BLOCS = (('actuellement', 'Actuellement'), ('routines', 'Comptes rendus — Mes routines | Mes agents IA'), ('style', 'Style du cabinet'), ('file', 'À décider / À relire'), ('activite', 'Ce que fait l’agent'),
         ('journee', 'Ma journée'), ('veille', 'Veille juridique'), ('societes', 'Veille des sociétés'), ('memoire', 'À retenir'), ('reprise', 'Reprendre là où j’en étais'))
IDS = tuple(k for k, _ in BLOCS)
LARGES = ('actuellement', 'file', 'veille', 'societes', 'memoire', 'reprise')     # toute la largeur quand les blocs sont réordonnés
TETE = ('actuellement',)   # 5.6.95 (A03) : bloc ajouté en tête ; absent d'un ordre enregistré avant lui, il reste premier (déplaçable et masquable ensuite)
# Début de chaque bloc dans le gabarit de ``cockpit530.page`` ; sa fin est le repère <!--/b88:id-->.
DEBUTS = {'actuellement': '<section class="c530-card ax95" id="ax95-actuellement"', 'routines': '<section class="c530-card" id="c530-routines"', 'style': '<section class="c530-card" id="c530-style"', 'file': '<div class="c5662-file" id="c5656-file">',
          'activite': '<section class="c530-card" id="c530-feed"', 'journee': '<section class="c530-card" id="c530-day"', 'veille': '<section class="c530-card c5656-wide" id="c5632-veille"',
          'reprise': '<div class="c5656-wide c5662-reprise">'}
# nom : (libellé, clair : accent, survol, fond doux ; sombre : accent, survol, fond doux). Texte sur l'accent : blanc en clair, ENCRE_SOMBRE en sombre.
ACCENTS = {'': ('Bleu d’origine', None, None),
           'violet': ('Violet', ('#5b34b8', '#472a91', '#efeafb'), ('#c4adff', '#ddd0ff', '#332a52')),
           'vert': ('Vert', ('#136c4a', '#0e5238', '#e4f4ec'), ('#63d3a4', '#9be6c6', '#1f3d33')),
           'bordeaux': ('Bordeaux', ('#96244b', '#771a3b', '#fbe9ef'), ('#ffa3bd', '#ffc9d8', '#4a2433')),
           'ardoise': ('Ardoise', ('#3f5569', '#2f4254', '#e9eef3'), ('#adc4da', '#cfdeec', '#2c3a48')),
           'cuivre': ('Cuivre', ('#8f4a12', '#723a0d', '#f9ecdf'), ('#f2b47c', '#f8d2ae', '#46301e'))}
ENCRE_SOMBRE = '#0b1220'
# 5.6.96 (lot affichage, U02, U03) : densité de la page Aujourd'hui et police de l'interface, choisies par la personne dans le même réglage.
# La police vaut pour toutes les pages (``<html data-police>``, ``affichage5696``) ; Figtree par défaut (décision du cabinet).
DENSITES = ('confort', 'compacte')
POLICES = ('figtree', 'plex', 'systeme')
# 5.6.118 (lot H, H2) : nombre de lignes du rang « À décider / À relire » d'Aujourd'hui, choisi par la personne (borné ; 3 par défaut)
LIGNES = (3, 4, 5)
SCHEMA = 'CREATE TABLE IF NOT EXISTS tableau5688(owner TEXT PRIMARY KEY, data TEXT NOT NULL, modifie TEXT NOT NULL)'


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def ensure_schema(desk):
    """5.6.101 (lot P) : une fois par affichage (GET) et par connexion ; toujours refaite hors affichage."""
    from .affichage5696 import une_fois
    return une_fois(desk.db, 'tableau5688.schema', lambda: _ensure_schema(desk))


def _ensure_schema(desk):
    desk.db.execute(SCHEMA)


def _ordre(valeurs, tete=False):
    """Ordre complet : identifiants connus dans l'ordre donné, puis les blocs absents à leur place d'origine (un bloc ajouté par une version future reste visible).
    ``tete`` (lecture d'un réglage enregistré) : un bloc de ``TETE`` absent de l'ordre enregistré, donc ajouté depuis, passe en premier."""
    known = [v for v in dict.fromkeys(str(x) for x in valeurs) if v in IDS]
    missing = [k for k in IDS if k not in known]
    first = [k for k in missing if k in TETE] if tete and known else []
    return first + known + [k for k in missing if k not in first]


def charger(desk, owner):
    """Réglages de la personne : tolérant à un contenu ancien ou abîmé (retour aux réglages d'origine, jamais d'erreur sur Aujourd'hui).
    5.6.101 (lot P, P02) : lus une fois par affichage (GET) ; chaque appelant reçoit sa copie. Hors affichage, toujours relus."""
    import copy
    from .affichage5696 import memo_requete
    return copy.deepcopy(memo_requete(('tableau5688.charger', str(desk.c.get('state_dir', '')), str(owner)), lambda: _charger(desk, owner)))


def _charger(desk, owner):
    ensure_schema(desk)
    row = desk.db.execute('SELECT data FROM tableau5688 WHERE owner=?', (str(owner),)).fetchone()
    try:
        raw = json.loads(row[0]) if row else {}
    except (ValueError, TypeError):
        raw = {}
    raw = raw if isinstance(raw, dict) else {}
    accent = raw.get('accent') if raw.get('accent') in ACCENTS else ''
    masques = [m for m in (raw.get('masques') if isinstance(raw.get('masques'), list) else []) if m in IDS]
    ordre = _ordre(raw.get('ordre') if isinstance(raw.get('ordre'), list) else [], tete=True)
    densite = raw.get('densite') if raw.get('densite') in DENSITES else DENSITES[0]
    police = raw.get('police') if raw.get('police') in POLICES else POLICES[0]
    lignes = raw.get('lignes') if raw.get('lignes') in LIGNES else LIGNES[0]
    return {'ordre': ordre, 'masques': masques, 'accent': accent, 'perso': ordre != list(IDS) or bool(masques), 'densite': densite, 'police': police,
            'lignes': lignes}


def enregistrer(desk, owner, data):
    accent = str(data.get('accent') or '')
    if accent not in ACCENTS:
        raise Stop('couleur_hors_palette')
    ordre = data.get('ordre')
    ordre = ordre if isinstance(ordre, list) else re.split(r'[,\s]+', str(ordre or ''))
    masques = [k for k in IDS if data.get('voir:' + k) is False]
    if isinstance(data.get('masques'), list):
        masques = [k for k in IDS if k in data['masques']]
    courant = charger(desk, owner)   # 5.6.96 : densité et police absentes de la demande (ancien formulaire) : valeurs de la personne conservées
    densite = str(data.get('densite') or courant['densite'])
    if densite not in DENSITES:
        raise Stop('densite_inconnue')
    police = str(data.get('police') or courant['police'])
    if police not in POLICES:
        raise Stop('police_inconnue')
    try:
        lignes = int(data.get('lignes') or courant.get('lignes') or LIGNES[0])
    except (TypeError, ValueError):
        raise Stop('lignes_hors_bornes') from None
    if lignes not in LIGNES:
        raise Stop('lignes_hors_bornes')
    ensure_schema(desk)
    desk.db.execute('INSERT OR REPLACE INTO tableau5688 VALUES(?,?,?)', (str(owner), json.dumps({'ordre': _ordre(ordre), 'masques': masques, 'accent': accent,
                                                                                            'densite': densite, 'police': police, 'lignes': lignes}), _now()))
    desk.db.commit()
    from .affichage5696 import oublier_police
    oublier_police(desk.c.get('state_dir', ''), owner)   # la page suivante relit le choix
    return {'message': 'Votre page Aujourd’hui est enregistrée.'}


def reinitialiser(desk, owner):
    ensure_schema(desk)
    desk.db.execute('DELETE FROM tableau5688 WHERE owner=?', (str(owner),))
    desk.db.commit()
    from .affichage5696 import oublier_police
    oublier_police(desk.c.get('state_dir', ''), owner)
    return {'message': 'Réglages d’origine rétablis.'}


def _sans_reperes(html):
    return re.sub(r'<!--/?(?:b88:\w+|t88-\w+)-->', '', html)


def _bloc(html, ident):
    start = html.find(DEBUTS[ident])
    end = html.find('<!--/b88:%s-->' % ident)
    return html[start:end] if 0 <= start < end else ''


def appliquer(desk, html, owner, extras, role='administrateur'):
    """Range les blocs de la page. ``extras`` : {id: html} des blocs facultatifs. Sans personnalisation, la page garde sa disposition en colonnes."""
    prefs = charger(desk, owner)
    panel = panneau(prefs, role, desk)
    accent = (' data-accent="%s"' % e(prefs['accent'], quote=True)) if prefs['accent'] else ''
    html = html.replace('<div class="c530" id="c530"', '<div class="c530" id="c530"' + accent, 1)
    if not prefs['perso']:
        return _sans_reperes(html.replace('<!--t88-extra-->', ''.join(v for k, v in extras.items() if k in IDS)).replace('<!--t88-panneau-->', panel))
    blocs = {k: _bloc(html, k) for k in DEBUTS}
    blocs.update(extras)
    rows = ''.join('<div class="t88-item%s" data-bloc="%s">%s</div>' % (' t88-large' if k in LARGES else '', k, blocs[k])
                   for k in prefs['ordre'] if k not in prefs['masques'] and blocs.get(k))
    note = ('<p class="c530-note">%d bloc(s) masqué(s) sur cette page. Vous pouvez les rétablir dans « Personnaliser cette page ».</p>' % len(prefs['masques'])) if prefs['masques'] else ''
    for debut, fin, contenu in (('<!--t88-haut-->', '<!--/t88-haut-->', ''), ('<!--t88-bas-->', '<!--/t88-bas-->', note + '<div class="t88-grid">' + rows + '</div>')):
        start, end = html.find(debut), html.find(fin)
        if 0 <= start < end:
            html = html[:start] + contenu + html[end + len(fin):]
    return _sans_reperes(html.replace('<!--t88-panneau-->', panel))


def panneau(prefs, role='administrateur', desk=None):
    """Pli « Personnaliser cette page » complet (contenu compris)."""
    return '<details class="t88-panel t95-panel" id="t88-panel"><summary>Personnaliser cette page</summary>%s</details>' % panneau_contenu(prefs, role, desk)


def panneau_contenu(prefs, role='administrateur', desk=None):
    """Réglages : case à cocher, Monter et Descendre au clavier ; glisser-déposer en plus à la souris (v5688-crm.js).
    5.6.95 (A04) : liste en Carbon ; la case et le nom du bloc sur la même ligne, Monter et Descendre groupés juste après le nom (pas en bout de
    ligne), le nom du bloc dans le libellé accessible de chaque bouton ; le rang est un compteur CSS (il n'entre pas dans le texte lu)."""
    from .ui_components5689 import ICONES
    from .i18n5631 import t
    labels = dict(BLOCS, actuellement=t('a95.titre'))
    # 5.6.118 : une seule définition de la flèche (symbole), réutilisée par chaque bouton Monter / Descendre (page Aujourd'hui plus légère)
    premier = [True]

    def fleche(classe):
        corps = '<use href="#t95-fleche"/>'
        if premier[0]:
            premier[0] = False
            corps = '<defs><symbol id="t95-fleche" viewBox="0 0 32 32">%s</symbol></defs>%s' % (ICONES['retour'], corps)
        return '<svg class="ui89-icone %s" width="16" height="16" fill="currentColor" focusable="false" aria-hidden="true">%s</svg>' % (classe, corps)
    rows = ''.join(('<li class="t88-row t95-row" data-bloc="%s" draggable="true"><label class="t95-voir"><input type="checkbox" name="voir:%s"%s><span class="t95-nom">%s</span></label>'
                    '<span class="t88-moves t95-moves" role="group" aria-label="%s">'
                    '<button type="button" class="ax-btn ghost t95-move" data-t88-move="-1" aria-label="Monter : %s">%s<span>Monter</span></button>'
                    '<button type="button" class="ax-btn ghost t95-move" data-t88-move="1" aria-label="Descendre : %s">%s<span>Descendre</span></button></span></li>') % (
        k, k, '' if k in prefs['masques'] else ' checked', e(labels[k]), e(t('a95.perso.position', nom=labels[k]), quote=True), e(labels[k], quote=True), fleche('t95-haut'),
        e(labels[k], quote=True), fleche('t95-bas')) for k in prefs['ordre'])
    colors = ''.join('<label class="t88-color t95-couleur"><input type="radio" name="accent" value="%s"%s><span class="t88-swatch" data-swatch="%s" aria-hidden="true"></span><span>%s</span></label>' % (
        e(k, quote=True), ' checked' if k == prefs['accent'] else '', e(k or 'origine', quote=True), e(v[0])) for k, v in ACCENTS.items())
    # 5.6.96 (U02, U03) : densité d'Aujourd'hui et police de l'interface, mémorisées pour la personne
    densites = ''.join('<label class="t88-color t95-couleur"><input type="radio" name="densite" value="%s"%s><span>%s</span></label>' % (
        k, ' checked' if k == prefs.get('densite', DENSITES[0]) else '', e(t('a96.densite.' + k))) for k in DENSITES)
    polices = ''.join('<label class="t88-color t95-couleur"><input type="radio" name="police" value="%s"%s><span>%s</span></label>' % (
        k, ' checked' if k == prefs.get('police', POLICES[0]) else '', e(t('a96.police.' + k))) for k in POLICES)
    reglages96 = ('<fieldset class="t88-colors t95-couleurs"><legend>%s</legend>%s</fieldset>'
                  '<fieldset class="t88-colors t95-couleurs"><legend>%s</legend>%s<p class="ax-muted">%s</p></fieldset>') % (
        e(t('a96.densite')), densites, e(t('a96.police')), polices, e(t('a96.police.aide')))
    # 5.6.118 (lot H, H2) : lignes visibles dans « À décider / À relire » avant « Voir la suite »
    # (liste courte : la page Aujourd'hui a une taille maximale de contenu)
    reglages96 += '<p class="t118-lignes"><label for="t118-lignes">Lignes affichées dans « À décider / À relire »</label> <select id="t118-lignes" name="lignes">%s</select></p>' % ''.join(
        '<option%s>%d</option>' % (' selected' if n == prefs.get('lignes', LIGNES[0]) else '', n) for n in LIGNES)
    memoire = ''
    if role == 'administrateur' and desk is not None:
        from .memoire5688 import reglage_html
        memoire = reglage_html(desk)
        try:   # 5.6.113 (lot 8) : quota des pièces des notes par compte
            from .notes56113 import reglage_html as reglage_notes56113
            memoire += reglage_notes56113(desk)
        except Exception:   # noqa: BLE001 — le panneau s'affiche toujours
            pass
    return ('<form class="m5-form t95-form" data-api="m5688/tableau/enregistrer" data-reload="1"><input type="hidden" name="ordre" id="t88-ordre" value="%s">'
            '<fieldset class="t95-blocs"><legend>%s</legend>'
            '<p class="ax-muted" id="t95-aide">Cochez les blocs à afficher. Monter et Descendre changent leur ordre ; à la souris, vous pouvez aussi les glisser.</p>'
            '<ol class="t88-list t95-list" id="t88-list" aria-describedby="t95-aide">%s</ol></fieldset>'
            '<fieldset class="t88-colors t95-couleurs"><legend>Couleur d’accent</legend>%s</fieldset>%s<p id="t88-status" role="status" class="c530-sr"></p>'
            '<div class="t95-boutons"><button class="ax-btn" type="submit">Enregistrer</button></div></form>'
            '<form class="m5-form m5-inline t95-form" data-api="m5688/tableau/reinitialiser" data-reload="1"><button class="ax-btn ghost" type="submit">Revenir aux réglages d’origine</button></form>%s') % (
        e(','.join(prefs['ordre']), quote=True), e(t('a95.perso.blocs')), rows, colors, reglages96, memoire)
