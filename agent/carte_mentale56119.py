"""5.6.119 (C8.2) : structure d'un dossier en carte mentale (format Freeplane ``.mm``).

``exporter(desk, acteur, dossier)`` écrit dans le répertoire du dossier un fichier ``<référence> - carte mentale.mm`` (XML Freeplane produit avec
``xml.etree``, texte échappé, caractères interdits en XML retirés), relu après écriture ; ``contenu`` rend les mêmes octets sans rien écrire
(copie téléchargeable). Nœud racine : la référence du dossier ; branches Parties, Pièces (numéro et intitulé), Échéances, Actes et livrables,
Notes. Seuls des intitulés y figurent : aucun contenu de pièce, de note ni de document. Droits du dossier appliqués avant toute lecture
(dossier réservé : même réponse « introuvable » qu'un dossier absent). Aucun appel au modèle ; aucune nouvelle table ; un fichier existant
n'est jamais remplacé (nom libre suivant).
"""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import PurePosixPath
import re
import sqlite3
import xml.etree.ElementTree as ET

from .common import Stop

PREFIXE = 'm56119/carte/'
ROLES = ('administrateur', 'avocat', 'assistant')
VERSION_FREEPLANE = 'freeplane 1.9.13'
MIME = 'application/x-freemind'
LIMITE = 300                       # éléments par branche
BRANCHES = ('Parties', 'Pièces', 'Échéances', 'Actes et livrables', 'Notes')
MESSAGES = {
    'enregistree': 'Carte mentale enregistrée dans le dossier : %s',
    'introuvable': 'Élément introuvable.',
    'role_insuffisant': 'Action réservée.',
    'droit_exporter_requis': 'Votre compte n’a pas le droit « Exporter des données ».',
    'carte_non_relue': 'La carte mentale écrite n’a pas pu être relue à l’identique : vérifiez le stockage du dossier.',
    'chemin_carte_invalide': 'Fichier demandé invalide : relancez l’export de la carte mentale.',
    'stockage_indisponible': 'Stockage du dossier indisponible : la carte n’a pas été enregistrée. Réessayez dans un instant.',
    'dossier_sans_repertoire': 'Ce dossier n’a pas de répertoire de stockage : la carte ne peut pas y être enregistrée.',
}
STATUTS = {'introuvable': '404 Not Found', 'role_insuffisant': '403 Forbidden', 'droit_exporter_requis': '403 Forbidden',
           'origine_ou_csrf_refuse': '403 Forbidden', 'stockage_indisponible': '503 Service Unavailable'}
_INTERDITS = re.compile('[\x00-\x08\x0b\x0c\x0e-\x1f￾￿]')


def _propre(texte, longueur=300):
    """Texte d'un nœud : une ligne, sans caractère interdit en XML 1.0 ; l'échappement (& < > ") est fait par ``xml.etree``."""
    return re.sub(r'\s+', ' ', _INTERDITS.sub('', str(texte or ''))).strip()[:longueur]


def _date_fr(texte):
    m = re.match(r'(\d{4})-(\d{2})-(\d{2})', str(texte or ''))
    return '%s/%s/%s' % (m.group(3), m.group(2), m.group(1)) if m else ''


# ================================================================================================ lecture du dossier (après la garde)
def _dossier(desk, acteur, dossier):
    from .acces5697 import NEUTRE, acteur_de, peut_lire_dossier
    from .common import load_matters
    a = acteur_de(acteur)
    ident = str(dossier or '').strip()
    m = next((x for x in load_matters(desk.c) if str(x['id']) == ident), None)
    if not ident or m is None or not peut_lire_dossier(desk, a, ident):
        raise Stop(NEUTRE)
    return a, m


def _lignes(desk, sql, args):
    try:
        return [dict(r) for r in desk.db.execute(sql, args).fetchall()]
    except sqlite3.OperationalError:        # registre pas encore créé : branche vide
        return []


def parties(desk, acteur, m):
    out = []
    try:
        from .fiche5698 import parties as registre
        for _cle, libelle, membres in registre(desk, acteur, m['id'])['groupes']:
            for p in membres:
                out.append('%s — %s' % (_propre(p.get('nom')), _propre(p.get('role_libelle') or libelle)))
    except Stop:                            # dossier absent du registre des fiches : client du dossier seulement
        pass
    except sqlite3.OperationalError:
        pass
    if not out and m.get('client_name'):
        out.append('%s — Client' % _propre(m['client_name']))
    return out[:LIMITE]


def pieces(desk, mid):
    rows = _lignes(desk, "SELECT numero, cote, titre FROM contentieux_exhibits5689 WHERE matter=? AND statut='actif' ORDER BY numero_cle, numero", (mid,))
    return ['Pièce n° %s — %s' % (_propre(r['numero'], 40), _propre(r['titre']) or 'sans intitulé') for r in rows][:LIMITE]


def echeances(desk, mid):
    try:
        from .resume5659 import dates
        confirmees, proposees = dates(desk, mid)
    except Exception:   # noqa: BLE001 — module des dates indisponible : branche vide, la carte reste exportable
        return []
    out = ['%s%s — %s' % (_date_fr(x['date']), (' ' + x['heure']) if x.get('heure') else '', _propre(x['titre'])) for x in confirmees]
    if proposees:
        out.append('%d date%s proposée%s à vérifier' % (proposees, 's' if proposees > 1 else '', 's' if proposees > 1 else ''))
    return out[:LIMITE]


def actes(desk, mid):
    out = ['%s — %s' % (_propre(r['label']), _propre(r['statut'], 40)) for r in
           _lignes(desk, 'SELECT label, statut FROM filings5683 WHERE dossier=? ORDER BY updated', (mid,))]
    vus = set()
    for r in _lignes(desk, "SELECT title, path FROM prepared_items5689 WHERE matter_id=? AND lifecycle='current' ORDER BY title", (mid,)):
        nom = _propre(r['title'] or PurePosixPath(r['path'] or '').name)
        if nom and nom not in vus:
            vus.add(nom)
            out.append(nom)
    for r in _lignes(desk, 'SELECT path, state FROM deliverables5683 WHERE dossier=? ORDER BY at', (mid,)):
        nom = _propre(PurePosixPath(r['path'] or '').name)
        if nom and nom not in vus:
            vus.add(nom)
            out.append('%s — %s' % (nom, _propre(r['state'], 40)))
    return out[:LIMITE]


def notes(desk, compte, mid):
    """Titres des notes du dossier : notes partagées au dossier et notes personnelles de la personne (jamais celles d'un autre)."""
    rows = _lignes(desk, "SELECT titre FROM notes56113 WHERE dossier=? AND (partage='dossier' OR auteur=?) ORDER BY modifie DESC", (mid, compte))
    return [_propre(r['titre']) or 'Note sans titre' for r in rows][:LIMITE]


def structure(desk, acteur, dossier):
    """Référence et branches du dossier (intitulés seulement)."""
    a, m = _dossier(desk, acteur, dossier)
    mid = str(m['id'])
    refs = [x for x in (m.get('references') or []) if x]
    return {'dossier': mid, 'reference': _propre(refs[0] if refs else mid, 120), 'client': _propre(m.get('client_name'), 200), 'chemin': m.get('path') or '',
            'branches': [('Parties', parties(desk, a, m)), ('Pièces', pieces(desk, mid)), ('Échéances', echeances(desk, mid)),
                         ('Actes et livrables', actes(desk, mid)), ('Notes', notes(desk, a.compte, mid))]}


# ================================================================================================ fichier Freeplane
def xml_carte(s, maintenant=None):
    """Octets du fichier ``.mm`` : racine = référence, une branche par rubrique (à droite puis à gauche), feuilles = intitulés."""
    stamp = str(int((maintenant or datetime.now(timezone.utc)).timestamp() * 1000))
    carte = ET.Element('map', {'version': VERSION_FREEPLANE})
    racine = ET.SubElement(carte, 'node', {'TEXT': s['reference'], 'ID': 'ID_racine', 'CREATED': stamp, 'MODIFIED': stamp})
    if s['client']:
        ET.SubElement(racine, 'attribute', {'NAME': 'Client', 'VALUE': s['client']})
    for i, (titre, elements) in enumerate(s['branches']):
        branche = ET.SubElement(racine, 'node', {'TEXT': titre, 'ID': 'ID_b%d' % i, 'POSITION': 'right' if i < 3 else 'left', 'FOLDED': 'false',
                                                 'CREATED': stamp, 'MODIFIED': stamp})
        if not elements:
            ET.SubElement(branche, 'node', {'TEXT': '(aucun élément)', 'ID': 'ID_b%d_vide' % i, 'CREATED': stamp, 'MODIFIED': stamp})
        for k, texte in enumerate(elements):
            ET.SubElement(branche, 'node', {'TEXT': texte, 'ID': 'ID_b%d_%d' % (i, k), 'CREATED': stamp, 'MODIFIED': stamp})
    return b'<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(carte, encoding='utf-8', xml_declaration=False) + b'\n'


def contenu(desk, acteur, dossier, maintenant=None):
    """Octets de la carte (aucune écriture)."""
    return xml_carte(structure(desk, acteur, dossier), maintenant)


def nom_fichier(reference):
    base = re.sub(r'[\\/:*?"<>|#%\x00-\x1f]+', '-', reference).strip(' .-') or 'dossier'
    return '%s - carte mentale.mm' % base[:80]


def _client(desk, client=None):
    if client is not None:
        return client
    from .office440 import dav_client
    return dav_client(desk)


def exporter(desk, acteur, dossier, client=None, maintenant=None):
    """Écrit la carte dans le répertoire du dossier (nom libre, aucun fichier remplacé), la relit, et rend le chemin."""
    from .common import clean_path
    from .livrables_export5689 import _chemin_libre
    s = structure(desk, acteur, dossier)
    if not s['chemin']:
        raise Stop('dossier_sans_repertoire')
    data = xml_carte(s, maintenant)
    client = _client(desk, client)
    dossier_chemin = clean_path(s['chemin'])
    try:
        chemin = _chemin_libre(client, dossier_chemin, nom_fichier(s['reference']))
        client.put_file(chemin, data, MIME)
        relu = client.download({**client.stat(chemin), 'path': chemin})
    except Stop as ex:
        if str(ex) in ('introuvable', 'fichier_nom_indisponible'):
            raise
        raise Stop('stockage_indisponible') from None
    if hashlib.sha256(relu).hexdigest() != hashlib.sha256(data).hexdigest():
        raise Stop('carte_non_relue')
    from .acces5697 import acteur_de
    desk.audit('carte_mentale56119_exportee', {'dossier': s['dossier'], 'par': acteur_de(acteur).compte, 'octets': len(data)})
    return {'dossier': s['dossier'], 'chemin': chemin, 'nom': PurePosixPath(chemin).name, 'octets': len(data),
            'branches': {t: len(e) for t, e in s['branches']}, 'message': MESSAGES['enregistree'] % PurePosixPath(chemin).name}


def telecharger(desk, acteur, dossier, chemin, client=None):
    """Copie téléchargée d'une carte enregistrée : chemin relu sous le répertoire du dossier, extension ``.mm`` seulement."""
    from .common import clean_path, under
    _a, m = _dossier(desk, acteur, dossier)
    try:
        chemin = clean_path(str(chemin or ''))
    except Stop:
        raise Stop('chemin_carte_invalide') from None
    if not m.get('path') or not under(chemin, m['path']) or not chemin.endswith('.mm'):
        raise Stop('chemin_carte_invalide')
    client = _client(desk, client)
    try:
        return PurePosixPath(chemin).name, client.download({**client.stat(chemin), 'path': chemin})
    except Stop:
        raise Stop('introuvable') from None


# ================================================================================================ menu, routes
def entrees_menu(dossier_id, prefix=''):
    """Entrées du menu « … » de la fiche du dossier (rendues par ``dossiers_ui5697.actions_fiche``) : boutons gérés par ``v56119-dossier.js``,
    dont la balise est incluse ici (les pages de ``web.py`` ne chargent que les scripts de leur contenu ; le script ne se branche qu'une fois)."""
    from html import escape as e
    d = e(str(dossier_id), quote=True)
    return ('<span class="d119-rubrique" aria-hidden="true">Exporter</span>'
            '<button type="button" class="d119-entree" data-v56119-carte="%s">Carte mentale (Freeplane)</button>'
            '<span class="d119-rubrique" aria-hidden="true">Outils</span>'
            '<button type="button" class="d119-entree" data-v56119-impot="%s">Impôt latent par enveloppe</button>'
            '<script defer src="%s/static/v56119-dossier.js"></script>') % (d, d, e(prefix, quote=True))


def message(code):
    if code in MESSAGES:
        return MESSAGES[code]
    try:
        from .erreurs5634 import explain
        return explain(code, None)
    except Exception:   # noqa: BLE001
        return 'Demande refusée.'


def allowed(role, method, api_):
    reste = str(api_ or '').split('?', 1)[0]
    if not reste.startswith(PREFIXE) or role not in ROLES:
        return False
    action = reste[len(PREFIXE):].strip('/')
    return (method in ('GET', 'HEAD') and action == 'telecharger') or (method == 'POST' and action == 'exporter')


def _json(data, status='200 OK'):
    return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(data, ensure_ascii=False, default=str),
            'headers': [('Cache-Control', 'private, no-store')]}


def _peut_exporter(desk, owner, role):
    from .membres5650 import effective_rights
    return role == 'administrateur' or bool(effective_rights(desk.c['state_dir'], owner, role).get('exporter'))


def api(env, desk, auth, prefix, name, args, method):
    """``POST exporter`` (CSRF : écrit la carte dans le dossier) ; ``GET telecharger?dossier=…&chemin=…`` (copie, droit « Exporter »)."""
    from urllib.parse import quote
    from .web567 import actor
    owner, role = actor(env)
    try:
        action = str(name).split('?', 1)[0][len(PREFIXE):].strip('/')
        if action not in ('exporter', 'telecharger'):
            raise Stop('introuvable')
        if not allowed(role, method, name):
            raise Stop('role_insuffisant')
        if method in ('GET', 'HEAD'):
            if not _peut_exporter(desk, owner, role):
                raise Stop('droit_exporter_requis')
            nom, data = telecharger(desk, (owner, role), (args or {}).get('dossier'), (args or {}).get('chemin'))
            desk.audit('carte_mentale56119_telechargee', {'dossier': str((args or {}).get('dossier') or '')[:80], 'par': owner})
            return {'status': '200 OK', 'kind': MIME, 'body': data,
                    'headers': [('Cache-Control', 'private, no-store'), ('X-Content-Type-Options', 'nosniff'),
                                ('Content-Disposition', "attachment; filename=\"carte-mentale.mm\"; filename*=UTF-8''%s" % quote(nom))]}
        from .web440 import check_post
        data = check_post(env, auth)
        r = exporter(desk, (owner, role), data.get('dossier'))
        r['telechargement'] = '%s/api440/%stelecharger?dossier=%s&chemin=%s' % (prefix, PREFIXE, quote(r['dossier']), quote(r['chemin']))
        r['peut_telecharger'] = _peut_exporter(desk, owner, role)
        return _json(r, '201 Created')
    except Stop as ex:
        code = str(ex).split(':')[0]
        return _json({'error': code, 'message': message(code)}, STATUTS.get(code, '422 Unprocessable Entity'))
