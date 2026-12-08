"""5.6.119 (audit de la 5.6.118, R04 « interface et état fiables ») : grammaire commune des cartes.

- **Une seule action principale par carte** : le verbe de ce que la carte attend de l'avocat — compléter, relire ou reprendre — en bouton
  plein (``principale_html``). Une carte qui n'attend rien n'en a pas. Les autres actions restent toutes disponibles, en boutons
  secondaires dans le menu replié « Autres actions » (``menu_html``) : aucune fonction n'est retirée.
- **Détails repliés** : ce qui n'est pas la décision (aperçu, empreinte, taille, formulaires d'action) est dans un ``<details>`` fermé.
- **Même identifiant de livrable partout** : un livrable du registre (``livrables5689``) est désigné par son ``document_id`` ; chaque écran
  (Aujourd'hui, Courriels, Produire, le dossier, la carte « Résultat à valider » du panneau assistant) le porte dans ``data-livrable`` et
  affiche la même référence courte « Réf. XXXX-XXXX » (``reference``), calculée ici seulement. Les fonctions ``document_par_*`` retrouvent
  ce ``document_id`` à partir de ce que chaque écran connaît (chemin du fichier, courriel auquel répond le brouillon, brouillon déposé),
  en lecture seule.
"""
from html import escape as e
import hashlib
import re

ACTIONS = {'completer': 'Compléter', 'relire': 'Relire', 'reprendre': 'Reprendre'}
AUTRES = 'Autres actions'
TITRE_REF = 'Identifiant du livrable, le même sur chaque écran'
ID_MAX = 120


def reference(document_id):
    """Référence courte et stable d'un livrable : « 1A2B-3C4D » (empreinte de son identifiant) ; '' sans identifiant."""
    ident = str(document_id or '').strip()
    if not ident:
        return ''
    h = hashlib.sha256(ident.encode('utf-8')).hexdigest()[:8].upper()
    return '%s-%s' % (h[:4], h[4:])


def reference_html(document_id):
    """« Réf. XXXX-XXXX » avec l'identifiant complet dans ``data-livrable`` ; '' sans identifiant."""
    ident = str(document_id or '').strip()[:ID_MAX]
    if not ident:
        return ''
    return '<span class="i119-ref" data-livrable="%s" title="%s">Réf. %s</span>' % (e(ident, quote=True), e(TITRE_REF, quote=True), reference(ident))


def action_livrable(code):
    """Action principale d'un livrable selon son état réel (``produire56100.etat_reel``) : 'relire', 'completer', 'reprendre' ou ''."""
    return {'a_relire': 'relire', 'a_completer': 'completer', 'echec': 'reprendre'}.get(str(code or ''), '')


def principale_html(action, href, titre='', libelle=''):
    """Le bouton plein de la carte (lien) : « Relire », « Compléter » ou « Reprendre » ; '' si la carte n'attend rien."""
    if action not in ACTIONS or not href:
        return ''
    nom = libelle or ACTIONS[action]
    cache = ('<span class="sr-only"> : %s</span>' % e(titre)) if titre else ''
    return '<a class="ax-btn i119-principale" data-i119-action="%s" href="%s">%s%s</a>' % (action, e(href, quote=True), e(nom), cache)


def menu_html(boutons, libelle=AUTRES):
    """Actions secondaires dans un menu replié (fermé à l'affichage) ; '' sans action."""
    boutons = [b for b in boutons if b]
    if not boutons:
        return ''
    return '<details class="i119-plus"><summary class="ax-btn ghost">%s</summary><div class="i119-plus-corps">%s</div></details>' % (e(libelle), ''.join(boutons))


# ------------------------------------------------------------------------------------------------ retrouver le livrable (lecture seule)
def _table(desk):
    try:
        return bool(desk.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='prepared_items5689'").fetchone())
    except Exception:   # noqa: BLE001 — base indisponible : pas d'identifiant, jamais une erreur d'affichage
        return False


def document_par_chemin(desk, chemin, sha256=''):
    """``document_id`` du livrable courant dont le fichier est ``chemin`` (et, si donnée, l'empreinte ``sha256``) ; '' sinon."""
    chemin = str(chemin or '').strip()
    if not chemin or desk is None or not _table(desk):
        return ''
    variantes = list(dict.fromkeys((chemin, '/' + chemin.lstrip('/'), chemin.lstrip('/'))))
    marques = ','.join('?' for _ in variantes)
    if sha256:
        row = desk.db.execute("SELECT document_id FROM prepared_items5689 WHERE path IN (%s) AND sha256=? ORDER BY lifecycle='current' DESC, version_number DESC LIMIT 1"
                              % marques, variantes + [str(sha256)]).fetchone()
        if row:
            return row['document_id']
        row = desk.db.execute("SELECT r.document_id FROM prepared_representations5689 r WHERE r.path IN (%s) AND r.sha256=? ORDER BY r.created DESC LIMIT 1"
                              % marques, variantes + [str(sha256)]).fetchone()
        if row:
            return row['document_id']
    row = desk.db.execute("SELECT document_id FROM prepared_items5689 WHERE path IN (%s) AND lifecycle='current' ORDER BY version_number DESC LIMIT 1"
                          % marques, variantes).fetchone()
    return row['document_id'] if row else ''


def document_par_reponse(desk, cle):
    """``document_id`` de la réponse préparée au courriel ``cle`` (clé de l'agent) ; '' sinon."""
    cle = str(cle or '').strip()
    if not cle or desk is None or not _table(desk):
        return ''
    row = desk.db.execute("SELECT document_id FROM prepared_items5689 WHERE response_id=? ORDER BY lifecycle='current' DESC, updated DESC LIMIT 1", (cle,)).fetchone()
    return row['document_id'] if row else ''


def document_par_depot(desk, validite, uid):
    """``document_id`` du brouillon déposé dans la messagerie (validité IMAP et UID du brouillon) ; '' sinon."""
    if desk is None or not re.fullmatch(r'\d{1,12}', str(uid or '')) or not _table(desk):
        return ''
    row = desk.db.execute("SELECT document_id FROM prepared_items5689 WHERE source_service='messagerie' AND deposit_ref=? ORDER BY lifecycle='current' DESC, updated DESC LIMIT 1",
                          ('%s:%s' % (validite, uid),)).fetchone()
    return row['document_id'] if row else ''


def livrable(document_id):
    """Forme JSON d'un identifiant de livrable pour les écrans dessinés par script (même référence que le HTML du serveur)."""
    ident = str(document_id or '').strip()[:ID_MAX]
    return {'livrable': ident, 'reference': reference(ident)} if ident else {}
