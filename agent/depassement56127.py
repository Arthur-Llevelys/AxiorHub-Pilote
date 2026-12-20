"""5.6.127 (lot CP) : « Cette tâche dépasse l'IA de ce poste » — le dire AVANT de commencer, et proposer quoi faire.

Un modèle local lit une quantité de texte bornée (fenêtre de contexte). Pour un dossier volumineux, AxiorHub travaille déjà par étapes
(relevés des pièces, puis travail sur les relevés) : le résultat vient, mais plus lentement et avec moins de vue d'ensemble. Ce module
estime, sans IA et sans rien lire de nouveau, si le dossier tient dans la fenêtre du modèle local :

- **tient** : rien n'est affiché ;
- **par étapes** (plus grand que la fenêtre) : la carte « Travailler avec l'agent » le dit avant toute demande ;
- **dépasse** (plus de huit fenêtres) : idem, plus nettement.

Solutions proposées, dans cet ordre (cahier 5.6.127, lot CP) : 1) **le poste puissant du cabinet** (moteur partagé du serveur, lot P12),
s'il est relié ; 2) **en second choix seulement, une IA externe**, si une connexion est réglée et que la politique du cabinet l'admet —
toujours pseudonymisée et annoncée, comme partout dans AxiorHub ; 3) **découper le travail** (une pièce, une rubrique, une question à la
fois). Aucune solution n'est appliquée d'office : l'avocat choisit.

Les tailles viennent de l'index des pièces déjà lu (``documents.sqlite3``) ; un dossier non indexé n'est pas évalué (« inconnu »).
"""
from html import escape as e
from pathlib import Path
import sqlite3

CARACTERES_PAR_JETON = 3.2           # texte juridique français, estimation prudente
CARACTERES_PAR_PAGE = 2000
RESERVE_JETONS = 4000                # consignes, réponse, contexte du dossier
FENETRE_DEFAUT = 32768
FACTEUR_DEPASSE = 8


def taille_dossier(state_dir, mid):
    """Caractères du texte des pièces du dossier déjà lues par l'index, ou None (index absent ou illisible)."""
    chemin = Path(state_dir or '') / 'documents.sqlite3'
    if not mid or not chemin.exists():
        return None
    try:
        db = sqlite3.connect(chemin.resolve().as_uri() + '?mode=ro', uri=True, timeout=2)
        try:
            row = db.execute("SELECT COUNT(*), COALESCE(SUM(LENGTH(text)),0) FROM docs WHERE matter=? AND COALESCE(error,'')=''", (mid,)).fetchone()
        finally:
            db.close()
    except sqlite3.Error:
        return None
    return int(row[1]) if row and row[0] else None


def fenetre_locale(config):
    """Jetons que le modèle local lit d'un coup (réglage d'Ollama, ou du moteur local s'il porte la rédaction)."""
    try:
        from .model import routed_config
        cfg = routed_config(config, 'document_drafting')
        if cfg.get('provider_type') in ('ollama', 'openai_local') or cfg.get('provider_id') in ('ollama', 'moteur_local'):
            n = int(cfg.get('num_ctx') or cfg.get('contexte') or 0)
            if n:
                return n
    except Exception:   # noqa: BLE001 — estimation seulement
        pass
    return int((config.get('ollama') or {}).get('num_ctx') or FENETRE_DEFAUT)


def evaluer(desk, mid, caracteres=None):
    """``{niveau, pages, fenetre_pages}`` ; niveau : 'tient', 'etapes', 'depasse' ou 'inconnu'."""
    caracteres = taille_dossier(desk.c.get('state_dir'), mid) if caracteres is None else caracteres
    fenetre = fenetre_locale(desk.c)
    utile = max(2000, fenetre - RESERVE_JETONS)
    if caracteres is None:
        return {'niveau': 'inconnu', 'pages': 0, 'fenetre_pages': int(utile * CARACTERES_PAR_JETON // CARACTERES_PAR_PAGE)}
    jetons = caracteres / CARACTERES_PAR_JETON
    niveau = 'tient' if jetons <= utile else ('etapes' if jetons <= utile * FACTEUR_DEPASSE else 'depasse')
    return {'niveau': niveau, 'pages': int(round(caracteres / CARACTERES_PAR_PAGE)),
            'fenetre_pages': int(utile * CARACTERES_PAR_JETON // CARACTERES_PAR_PAGE)}


def options(desk):
    """Solutions proposées, dans l'ordre du cahier : poste puissant, IA externe (second choix), découper."""
    out = []
    try:
        from .moteur_serveur56121 import etat_poste
        poste = etat_poste(desk)
        if poste.get('relie'):
            out.append({'cle': 'poste_puissant', 'texte': 'Confier ce travail au poste puissant du cabinet' + ('' if poste.get('disponible') else
                        ' (actuellement indisponible : %s)' % poste.get('message', '')), 'disponible': bool(poste.get('disponible'))})
    except Exception:   # noqa: BLE001
        pass
    try:
        from .ai_gateway import public_providers
        from .selection_sources5697 import local_strict
        externes = [p for p in public_providers(desk.c) if p['id'] not in ('ollama', 'moteur_local') and p['enabled'] and p['secret_configured']
                    and p['external_data_allowed']]
        if externes and not local_strict(desk):
            out.append({'cle': 'ia_externe', 'texte': 'En second choix : une IA externe (%s), données pseudonymisées et envoi annoncé avant de partir'
                        % ', '.join(sorted({p['id'] for p in externes})[:3]), 'disponible': True})
    except Exception:   # noqa: BLE001
        pass
    out.append({'cle': 'decouper', 'texte': 'Découper le travail : une pièce, une rubrique ou une question à la fois', 'disponible': True})
    return out


def avis_html(desk, mid, prefix=''):
    """Encadré de la carte « Travailler avec l'agent » ; '' si le dossier tient dans la fenêtre (ou n'est pas encore indexé)."""
    try:
        ev = evaluer(desk, mid)
    except Exception:   # noqa: BLE001 — jamais d'échec de la page pour cet avis
        return ''
    if ev['niveau'] in ('tient', 'inconnu'):
        return ''
    if ev['niveau'] == 'depasse':
        tete = ('Ce dossier (environ %d pages lues) dépasse nettement ce que l’IA de ce poste lit d’un coup (environ %d pages) : '
                'un travail sur l’ensemble du dossier sera long et moins sûr.' % (ev['pages'], ev['fenetre_pages']))
    else:
        tete = ('Ce dossier (environ %d pages lues) dépasse ce que l’IA de ce poste lit d’un coup (environ %d pages) : '
                'un travail sur l’ensemble du dossier se fera par étapes, plus lentement.' % (ev['pages'], ev['fenetre_pages']))
    items = ''.join('<li>%s</li>' % e(o['texte']) for o in options(desk))
    lien = ('<p><a href="%s">Paramètres › IA</a></p>' % e(prefix + '/parametres?rubrique=ia', quote=True)) if prefix is not None else ''
    return ('<div class="d27-depassement" role="note" data-cp127="%s"><p><strong>%s</strong></p><p>Vous pouvez :</p><ol>%s</ol>%s</div>'
            % (e(ev['niveau'], quote=True), e(tete), items, lien))


def explication():
    """Complément du message ``contexte_ia_insuffisant`` (erreurs5634)."""
    return (' Ce travail dépasse ce que l’IA de ce poste lit d’un coup : confiez-le au poste puissant du cabinet s’il est relié, '
            'ou, en second choix, à une IA externe (données pseudonymisées, envoi annoncé), ou découpez-le (une pièce, une rubrique à la fois).')
