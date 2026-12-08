"""5.6.119 (lot C, C3) : fiches Service-Public et Annuaire de l'administration en index local.

Licence (préalable bloquant du cahier, relu le 2026-12-07 sur data.gouv.fr et service-public.gouv.fr, données et non consignes) : les deux
jeux de la DILA — « Fiches pratiques et ressources de Service-Public.gouv.fr Particuliers » et « Service-Public.fr — Annuaire de
l'administration, base de données locales » — sont publiés sous **Licence Ouverte v2.0 (Etalab)**, qui permet la réutilisation, y compris
dans un logiciel, sous réserve de mentionner la paternité (« Service-Public.gouv.fr / DILA »), l'adresse longue du téléchargement, le nom du
fichier téléchargé et sa date, et de prendre en compte les mises à jour annoncées par la DILA. C3 est donc réalisé ; ces mentions sont
gardées avec l'index et affichées avec chaque résultat.

- **Index local, jamais embarqué** : construit à partir d'un fichier que l'administrateur dépose dans le stockage du cabinet puis importe,
  ou d'un téléchargement qu'il lance depuis Paramètres › Sources (désactivé par défaut ; hôte officiel fixé
  ``lecomarquage.service-public.gouv.fr`` ; politique des données ``data_policy5689.exiger`` ; jamais en mode local strict ; taille bornée).
  Aucun fichier de la DILA n'est livré avec AxiorHub.
- **Remplacement atomique** : un nouvel index est préparé à côté (copie du précédent, partie mise à jour remplacée), validé, puis désigné
  par ``actif.json`` (``os.replace``) ; en cas d'échec, l'index précédent et sa date restent. Rétention : l'index actif et le précédent.
- **Lecture sûre** : XML sans DTD ni entité (refus avant analyse), archives bornées (nombre de fichiers, taille annoncée ET lue), aucun
  chemin absolu ni sortant, aucun lien ; JSON borné.
- **Outils** : ``rechercher_fiche``, ``lire_fiche`` et ``trouver_service(type, commune)`` (juridictions, préfectures, administrations :
  adresse, téléphone, horaires, avec la date de l'index et la mention de la source). Aucune donnée de dossier ne part : la recherche lit
  l'index local.
"""
from datetime import datetime, timezone
from html import escape as e
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import sqlite3
import tarfile
import unicodedata
import uuid
import zipfile

from .common import Stop

HOTE = 'lecomarquage.service-public.gouv.fr'
URLS = {'fiches': 'https://lecomarquage.service-public.gouv.fr/vdd/3.5/part/zip/vosdroits-latest.zip',
        'annuaire': 'https://lecomarquage.service-public.gouv.fr/donnees_locales_v4/all_latest.tar.bz2'}
PAGES_JEUX = {'fiches': 'https://www.data.gouv.fr/datasets/fiches-pratiques-et-ressources-de-service-public-gouv-fr-particuliers',
              'annuaire': 'https://www.data.gouv.fr/fr/datasets/service-public-fr-annuaire-de-l-administration-base-de-donnees-locales/'}
LICENCE = 'Licence Ouverte v2.0 (Etalab)'
PATERNITE = 'Service-Public.gouv.fr / DILA'
PRESTATAIRE = ('service_public_dila', 'Service-Public.gouv.fr (DILA) — fiches et annuaire', HOTE)
RACINE = 'service_public56119'
REGLAGE = 'service_public56119'
MAX_ARCHIVE = {'fiches': 120_000_000, 'annuaire': 300_000_000}
MAX_DECOMPRESSE = 1_500_000_000
MAX_FICHIERS = 60_000
MAX_XML = 8_000_000
MAX_JSON = 600_000_000
MAX_RESULTATS = 20
HOTES_FICHES = ('www.service-public.gouv.fr', 'service-public.gouv.fr', 'www.service-public.fr', 'service-public.fr')
HOTES_ANNUAIRE = ('lannuaire.service-public.gouv.fr',)
TYPES = {'tgi': 'Tribunal judiciaire', 'ti': 'Tribunal de proximité', 'cour_appel': 'Cour d’appel', 'tribunal_commerce': 'Tribunal de commerce',
         'prudhommes': 'Conseil de prud’hommes', 'ta': 'Tribunal administratif', 'caa': 'Cour administrative d’appel', 'prefecture': 'Préfecture',
         'sous_pref': 'Sous-préfecture', 'mairie': 'Mairie', 'mjd': 'Point-justice - Maison de la justice et du droit', 'ordre_avocats': 'Ordre des avocats - Barreau',
         'spip': 'Service pénitentiaire d’insertion et de probation (SPIP)', 'commissariat_police': 'Commissariat de police', 'gendarmerie': 'Brigade de gendarmerie',
         'caf': 'Caisse d’allocations familiales (Caf)', 'cpam': 'Caisse primaire d’assurance maladie (CPAM)', 'france_travail': 'France Travail',
         'sie': 'Service des impôts des entreprises (SIE)', 'sip': 'Service des impôts des particuliers (SIP)'}
JURIDICTIONS = ('tgi', 'ti', 'cour_appel', 'tribunal_commerce', 'prudhommes', 'ta', 'caa')
# 5.6.119 (C3) : index local de données publiques de la DILA (base séparée, reconstruite depuis le fichier importé ou le téléchargement) :
# rien du cabinet, donc hors de l'export de réversibilité
EXPORT = ()
EXPORT_EXCLUES = (('fiches', 'Index local des fiches publiques Service-Public (DILA, Licence Ouverte 2.0), base séparée reconstruite à l’import : aucune donnée du cabinet.'),
                  ('services', 'Index local de l’Annuaire de l’administration (DILA, Licence Ouverte 2.0), base séparée reconstruite à l’import : aucune donnée du cabinet.'))

MESSAGES = {
    'mode_local_strict': 'Mode local strict : aucun téléchargement depuis service-public.gouv.fr.',
    'telechargement_desactive': 'La mise à jour depuis service-public.gouv.fr est désactivée (elle l’est par défaut) : un administrateur l’autorise d’abord.',
    'role_insuffisant': 'Réservé à un administrateur.',
    'partie_inconnue': 'Choisissez les fiches pratiques ou l’annuaire.',
    'fichier_introuvable': 'Fichier introuvable dans le stockage du cabinet.',
    'fichier_hors_racines': 'Le fichier doit se trouver sous une racine du stockage du cabinet (par exemple /Dossiers/Sources/vosdroits-latest.zip).',
    'chemin_invalide': 'Indiquez le chemin du fichier dans le stockage du cabinet (par exemple /Dossiers/Sources/vosdroits-latest.zip).',
    'archive_trop_volumineuse': 'Fichier trop volumineux : rien n’a été importé, l’index précédent reste en place.',
    'archive_invalide': 'Fichier illisible ou de forme inattendue : rien n’a été importé, l’index précédent reste en place.',
    'archive_chemin_refuse': 'Archive refusée : elle contient un chemin sortant ou un lien. L’index précédent reste en place.',
    'xml_dtd_refusee': 'Document refusé : il déclare une DTD ou une entité. L’index précédent reste en place.',
    'index_vide': 'Aucune fiche ni aucun service reconnu dans ce fichier : l’index précédent reste en place.',
    'index_absent': 'Index Service-Public absent : un administrateur l’importe ou le met à jour dans Paramètres › Sources.',
    'type_service_inconnu': 'Type de service inconnu.',
    'commune_invalide': 'Indiquez une commune (nom, code postal ou code INSEE).',
    'recherche_trop_courte': 'Indiquez au moins trois caractères.',
    'fiche_introuvable': 'Fiche absente de l’index local.',
    'source_indisponible': 'service-public.gouv.fr ne répond pas : réessayez plus tard. L’index précédent reste en place.',
    'route_inconnue': 'Action introuvable.',
}
SCHEMA = '''
CREATE TABLE IF NOT EXISTS meta(cle TEXT PRIMARY KEY, valeur TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS fiches(id TEXT PRIMARY KEY, titre TEXT NOT NULL, description TEXT NOT NULL DEFAULT '', texte TEXT NOT NULL,
  lien TEXT NOT NULL, maj TEXT NOT NULL DEFAULT '', recherche TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS services(id TEXT PRIMARY KEY, nom TEXT NOT NULL, types TEXT NOT NULL, competence TEXT NOT NULL DEFAULT '',
  commune_insee TEXT NOT NULL DEFAULT '', code_postal TEXT NOT NULL DEFAULT '', commune TEXT NOT NULL DEFAULT '', adresse TEXT NOT NULL DEFAULT '',
  telephones TEXT NOT NULL DEFAULT '[]', horaires TEXT NOT NULL DEFAULT '[]', courriel TEXT NOT NULL DEFAULT '', site TEXT NOT NULL DEFAULT '',
  lien TEXT NOT NULL DEFAULT '', maj TEXT NOT NULL DEFAULT '', recherche TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS services_commune ON services(commune_insee);
'''


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def plier(texte):
    t = unicodedata.normalize('NFKD', str(texte or '')).encode('ascii', 'ignore').decode('ascii').lower()
    return re.sub(r'[^a-z0-9]+', ' ', t).strip()


def message(code):
    return MESSAGES.get(str(code or '').split(':')[0]) or 'Action impossible.'


# ------------------------------------------------------------------------------------------------ index (préparé à côté, remplacement atomique)
def _dossier(desk):
    return Path(desk.c['state_dir']) / RACINE


def _actif(desk):
    try:
        info = json.loads((_dossier(desk) / 'actif.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    fichier = _dossier(desk) / str(info.get('fichier') or '')
    if not re.fullmatch(r'index-[0-9a-f]{32}\.sqlite3', fichier.name) or not fichier.is_file():
        return None
    return {**info, 'chemin': fichier}


def etat_index(desk):
    """État affiché : présent ou non, et pour chaque partie (fiches, annuaire) : date, fichier, adresse, nombre, origine."""
    info = _actif(desk)
    if not info:
        return {'present': False, 'fiches': None, 'annuaire': None}
    return {'present': True, 'date': info.get('date', ''), 'fiches': info.get('fiches'), 'annuaire': info.get('annuaire')}


def _ouvrir_lecture(desk):
    info = _actif(desk)
    if not info:
        raise Stop('index_absent')
    db = sqlite3.connect('file:%s?mode=ro' % info['chemin'].as_posix(), uri=True)
    db.row_factory = sqlite3.Row
    return db, info


def construire(desk, partie, lignes, provenance):
    """Prépare un nouvel index (copie de l'actif, ``partie`` remplacée par ``lignes``), le valide, puis le désigne. ``provenance`` :
    fichier, adresse, date du fichier, origine. L'actif reste en cas d'échec."""
    if partie not in ('fiches', 'annuaire'):
        raise Stop('partie_inconnue')
    dossier = _dossier(desk)
    dossier.mkdir(parents=True, exist_ok=True)
    precedent = _actif(desk)
    nouveau = dossier / ('index-%s.sqlite3' % uuid.uuid4().hex)
    try:
        db = sqlite3.connect(str(nouveau))
        try:
            if precedent:
                source = sqlite3.connect('file:%s?mode=ro' % precedent['chemin'].as_posix(), uri=True)
                try:
                    source.backup(db)
                finally:
                    source.close()
            db.executescript(SCHEMA)
            table = 'fiches' if partie == 'fiches' else 'services'
            db.execute('DELETE FROM %s' % table)
            n = 0
            for ligne in lignes:
                if partie == 'fiches':
                    db.execute('INSERT OR REPLACE INTO fiches(id,titre,description,texte,lien,maj,recherche) VALUES(?,?,?,?,?,?,?)',
                               (ligne['id'], ligne['titre'], ligne['description'], ligne['texte'], ligne['lien'], ligne['maj'],
                                plier(' '.join((ligne['titre'], ligne['description'], ligne['texte'][:4000])))))
                else:
                    db.execute('INSERT OR REPLACE INTO services(id,nom,types,competence,commune_insee,code_postal,commune,adresse,telephones,horaires,courriel,site,lien,maj,recherche) '
                               'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                               (ligne['id'], ligne['nom'], ' %s ' % ' '.join(ligne['types']), ' %s ' % ' '.join(ligne['competence']), ligne['commune_insee'],
                                ligne['code_postal'], ligne['commune'], ligne['adresse'], json.dumps(ligne['telephones'], ensure_ascii=False),
                                json.dumps(ligne['horaires'], ensure_ascii=False), ligne['courriel'], ligne['site'], ligne['lien'], ligne['maj'],
                                plier(' '.join((ligne['nom'], ligne['commune'])))))
                n += 1
            if not n:
                raise Stop('index_vide')
            if db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                raise Stop('archive_invalide')
            date = _now()
            db.execute('INSERT OR REPLACE INTO meta VALUES(?,?)', (partie, json.dumps({**provenance, 'nombre': n, 'indexe_le': date}, ensure_ascii=False)))
            db.commit()
            parties = {k: json.loads(v) for k, v in db.execute("SELECT cle, valeur FROM meta WHERE cle IN ('fiches','annuaire')")}
        finally:
            db.close()
    except BaseException:
        try:
            nouveau.unlink()
        except OSError:
            pass
        raise
    info = {'fichier': nouveau.name, 'date': date, 'fiches': parties.get('fiches'), 'annuaire': parties.get('annuaire'),
            'precedent': precedent['fichier'] if precedent else ''}
    temporaire = dossier / ('actif-%s.json' % uuid.uuid4().hex)
    temporaire.write_text(json.dumps(info, ensure_ascii=False), encoding='utf-8')
    os.replace(temporaire, dossier / 'actif.json')
    garder = {nouveau.name, info['precedent']}
    for ancien in dossier.glob('index-*.sqlite3'):          # rétention : l'index actif et le précédent (jamais d'autre fichier)
        if ancien.name not in garder:
            try:
                ancien.unlink()
            except OSError:
                pass
    return etat_index(desk)


# ------------------------------------------------------------------------------------------------ lecture sûre des fichiers de la DILA
def _xml(raw):
    from .common import xml_bytes
    raw = bytes(raw or b'')
    if len(raw) > MAX_XML:
        raise Stop('archive_trop_volumineuse')
    if re.search(rb'<!DOCTYPE|<!ENTITY', raw[:4096], re.I):
        raise Stop('xml_dtd_refusee')
    try:
        return xml_bytes(raw)
    except Stop:
        raise
    except Exception:   # noqa: BLE001 — XML illisible
        raise Stop('archive_invalide') from None


def _nom_sur(nom):
    nom = str(nom or '').replace('\\', '/')
    parts = PurePosixPath(nom).parts
    if nom.startswith('/') or re.match(r'^[A-Za-z]:', nom) or '..' in parts:
        raise Stop('archive_chemin_refuse')
    return nom


def _membres_zip(raw):
    """(nom, octets) des fichiers XML d'une archive ZIP : nombre et taille bornés (annoncée ET lue), aucun chemin sortant."""
    try:
        archive = zipfile.ZipFile(io.BytesIO(raw))
    except zipfile.BadZipFile:
        raise Stop('archive_invalide') from None
    infos = archive.infolist()
    if len(infos) > MAX_FICHIERS:
        raise Stop('archive_trop_volumineuse')
    total = 0
    for info in infos:
        nom = _nom_sur(info.filename)
        if info.is_dir() or not nom.lower().endswith('.xml'):
            continue
        total += info.file_size
        if total > MAX_DECOMPRESSE or info.file_size > MAX_XML:
            raise Stop('archive_trop_volumineuse')
        with archive.open(info) as flux:
            data = flux.read(info.file_size + 1)
        if len(data) != info.file_size:
            raise Stop('archive_invalide')
        yield nom, data


def _local(tag):
    return str(tag).rsplit('}', 1)[-1]


def _texte(element):
    return re.sub(r'\s+', ' ', ''.join(element.itertext())).strip() if element is not None else ''


def _lien_officiel(url, hotes):
    from urllib.parse import urlsplit
    p = urlsplit(str(url or ''))
    return str(url) if p.scheme == 'https' and (p.hostname or '').lower() in hotes and not p.username else ''


def fiche_xml(raw):
    """Une fiche (``Publication`` dont l'identifiant commence par F) → ligne normalisée, ou ``None`` (autre ressource)."""
    root = _xml(raw)
    if _local(root.tag) != 'Publication':
        return None
    ident = str(root.get('ID') or '').strip()
    if not re.fullmatch(r'F\d{1,6}', ident):
        return None
    meta = {}
    for n in root:
        if str(n.tag).startswith('{http://purl.org/dc/elements/1.1/}'):
            meta.setdefault(_local(n.tag), _texte(n))
    corps = [_texte(n) for n in root.iter() if _local(n.tag) in ('Introduction', 'Texte', 'ListeSituations') and n is not root]
    texte = '\n'.join(x for x in corps if x)[:200_000] or meta.get('description', '')
    m = re.search(r'(\d{4}-\d{2}-\d{2})', meta.get('date', ''))
    lien = _lien_officiel(root.get('spUrl'), HOTES_FICHES) or 'https://www.service-public.gouv.fr/particuliers/vosdroits/%s' % ident
    if not meta.get('title') or not texte:
        return None
    return {'id': ident, 'titre': meta['title'][:300], 'description': meta.get('description', '')[:2000], 'texte': texte, 'lien': lien,
            'maj': m.group(1) if m else ''}


def _liste(valeur):
    """Champ de l'annuaire : liste, ou liste encodée en JSON dans une chaîne (forme de la base locale v4), sinon vide."""
    if isinstance(valeur, list):
        return valeur
    if isinstance(valeur, str) and valeur.strip().startswith('['):
        try:
            v = json.loads(valeur)
        except ValueError:
            return []
        return v if isinstance(v, list) else []
    return []


def _horaires(plages):
    out = []
    for p in plages:
        if not isinstance(p, dict):
            continue
        jours = str(p.get('nom_jour_debut') or '')
        if p.get('nom_jour_fin') and p.get('nom_jour_fin') != p.get('nom_jour_debut'):
            jours += ' – ' + str(p['nom_jour_fin'])
        heures = ', '.join('%s–%s' % (str(p.get('valeur_heure_debut_%d' % i) or '')[:5], str(p.get('valeur_heure_fin_%d' % i) or '')[:5])
                           for i in (1, 2) if p.get('valeur_heure_debut_%d' % i))
        ligne = ' : '.join(x for x in (jours, heures) if x)
        if p.get('commentaire'):
            ligne += ' (%s)' % str(p['commentaire'])[:200]
        if ligne:
            out.append(ligne[:300])
    return out[:14]


def service(r):
    """Un enregistrement de la base locale de l'annuaire → ligne normalisée, ou ``None``."""
    if not isinstance(r, dict) or not r.get('id') or not r.get('nom'):
        return None
    pivots = [p for p in _liste(r.get('pivot')) if isinstance(p, dict)]
    types = sorted({str(p.get('type_service_local') or '') for p in pivots} - {''})
    competence = sorted({str(c) for p in pivots for c in (p.get('code_insee_commune') or []) if re.fullmatch(r'[0-9AB]{5}', str(c))})
    adresses = [a for a in _liste(r.get('adresse')) if isinstance(a, dict)]
    adr = next((a for a in adresses if a.get('type_adresse') == 'Adresse'), adresses[0] if adresses else {})
    adresse = ', '.join(x for x in (str(adr.get('complement1') or ''), str(adr.get('complement2') or ''), str(adr.get('numero_voie') or ''),
                                    ' '.join(x for x in (str(adr.get('code_postal') or ''), str(adr.get('nom_commune') or '')) if x)) if x.strip())
    tels = [str(t.get('valeur') or '')[:30] + ((' (%s)' % str(t['description'])[:60]) if t.get('description') else '')
            for t in _liste(r.get('telephone')) if isinstance(t, dict) and t.get('valeur')][:5]
    sites = [str(s.get('valeur') or '') for s in _liste(r.get('site_internet')) if isinstance(s, dict)]
    site = next((s for s in sites if s.startswith('https://')), '')
    courriels = r.get('adresse_courriel')
    courriel = courriels if isinstance(courriels, str) and '@' in courriels and not courriels.strip().startswith('[') else \
        next((str(c) for c in _liste(courriels) if isinstance(c, str)), '')
    return {'id': str(r['id'])[:80], 'nom': str(r['nom'])[:300], 'types': types, 'competence': competence,
            'commune_insee': str(r.get('code_insee_commune') or '')[:5], 'code_postal': str(adr.get('code_postal') or '')[:5],
            'commune': str(adr.get('nom_commune') or '')[:120], 'adresse': adresse[:400], 'telephones': tels, 'horaires': _horaires(_liste(r.get('plage_ouverture'))),
            'courriel': courriel[:200], 'site': site[:300], 'lien': _lien_officiel(r.get('url_service_public'), HOTES_ANNUAIRE),
            'maj': str(r.get('date_modification') or '')[:19]}


def _enregistrements(donnees):
    if isinstance(donnees, list):
        return donnees
    if isinstance(donnees, dict):
        for cle in ('service', 'services', 'results', 'records'):
            if isinstance(donnees.get(cle), list):
                return donnees[cle]
        if donnees.get('id') and donnees.get('nom'):
            return [donnees]
    return []


def _json_annuaire(raw):
    if len(raw) > MAX_JSON:
        raise Stop('archive_trop_volumineuse')
    try:
        return _enregistrements(json.loads(raw.decode('utf-8-sig')))
    except (ValueError, UnicodeError):
        raise Stop('archive_invalide') from None


def lignes_annuaire(raw):
    """Annuaire : archive ``.tar.bz2`` (un ou plusieurs fichiers JSON, forme de la base locale v4) ou fichier JSON seul."""
    raw = bytes(raw)
    if raw[:3] == b'BZh' or raw[:2] == b'\x1f\x8b':
        try:
            archive = tarfile.open(fileobj=io.BytesIO(raw), mode='r:*')
            membres = archive.getmembers()
        except (tarfile.TarError, OSError, EOFError):
            raise Stop('archive_invalide') from None
        if len(membres) > MAX_FICHIERS:
            raise Stop('archive_trop_volumineuse')
        total = 0
        for m in membres:
            _nom_sur(m.name)
            if not (m.isfile() or m.isdir()):
                raise Stop('archive_chemin_refuse')
            total += max(0, m.size)
            if total > MAX_DECOMPRESSE:
                raise Stop('archive_trop_volumineuse')
        for m in membres:
            if not m.isfile() or not m.name.lower().endswith('.json'):
                continue
            flux = archive.extractfile(m)
            data = flux.read(m.size + 1) if flux is not None else b''
            if len(data) != m.size:
                raise Stop('archive_invalide')
            for r in _json_annuaire(data):
                ligne = service(r)
                if ligne:
                    yield ligne
        return
    for r in _json_annuaire(raw):
        ligne = service(r)
        if ligne:
            yield ligne


def lignes_fiches(raw):
    raw = bytes(raw)
    if raw[:2] == b'PK':
        for _, data in _membres_zip(raw):
            ligne = fiche_xml(data)
            if ligne:
                yield ligne
        return
    ligne = fiche_xml(raw)
    if ligne:
        yield ligne


def partie_de(nom, raw):
    nom = str(nom or '').lower()
    if bytes(raw[:2]) == b'PK' or nom.endswith('.xml'):
        return 'fiches'
    return 'annuaire'


def importer(desk, partie, raw, provenance):
    """Import d'un fichier (déposé ou téléchargé) : lignes lues puis index préparé à côté ; tout échec laisse l'index précédent."""
    raw = bytes(raw or b'')
    if partie not in MAX_ARCHIVE:
        raise Stop('partie_inconnue')
    if len(raw) > MAX_ARCHIVE[partie]:
        raise Stop('archive_trop_volumineuse')
    lignes = lignes_fiches(raw) if partie == 'fiches' else lignes_annuaire(raw)
    return construire(desk, partie, lignes, provenance)


# ------------------------------------------------------------------------------------------------ réglages, téléchargement, import d'un fichier déposé
def reglages(desk):
    r = desk.settings(REGLAGE, {}) or {}
    return {'telechargement': bool(r.get('telechargement')), 'par': r.get('par', ''), 'le': r.get('le', ''), 'derniere': r.get('derniere') or {}}


def _local_strict(desk):
    from .selection_sources5697 import local_strict
    return local_strict(desk)


def autoriser_telechargement(desk, acteur, role, on):
    if role != 'administrateur':
        raise Stop('role_insuffisant')
    if on and _local_strict(desk):
        raise Stop('mode_local_strict')
    r = desk.settings(REGLAGE, {}) or {}
    r.update({'telechargement': bool(on), 'par': str(acteur)[:120], 'le': _now()})
    desk.setting(REGLAGE, r)
    desk.audit('service_public56119_telechargement_' + ('autorise' if on else 'refuse'), {'par': acteur})
    return reglages(desk)


def _noter(desk, partie, resultat, code=''):
    r = desk.settings(REGLAGE, {}) or {}
    r['derniere'] = {**(r.get('derniere') or {}), partie: {'le': _now(), 'resultat': resultat, 'erreur': code}}
    desk.setting(REGLAGE, r)


def _inscrire_prestataire(desk, acteur):
    try:
        from .data_policy5689 import _ouvrir, enregistrer_prestataire
        db = _ouvrir(desk.c['state_dir'])
        try:
            connu = db.execute('SELECT 1 FROM prestataires5689 WHERE id=?', (PRESTATAIRE[0],)).fetchone() is not None
        finally:
            db.close()
        if not connu:
            enregistrer_prestataire(desk, {'id': PRESTATAIRE[0], 'nom': PRESTATAIRE[1], 'hote': PRESTATAIRE[2], 'nature': 'source_publique', 'public': True,
                                           'admis': False, 'finalites': ['synchronisation_service_public'], 'categories': []}, acteur)
    except Exception:   # noqa: BLE001 — registre indisponible : la politique de sortie décide seule
        pass


def _telecharger(url, maximum):
    from urllib.parse import urlsplit
    from .common import HTTP
    p = urlsplit(url)
    if p.scheme != 'https' or p.hostname != HOTE:
        raise Stop('source_non_officielle')
    client = HTTP('https://' + HOTE, timeout=300)
    return client.request('GET', url, None, {'Accept': 'application/zip, application/x-bzip2, application/octet-stream'}, maximum)


TELECHARGEUR = None   # essais : fausse fonction (url, maximum) → octets ; jamais réglée par une donnée reçue


def mettre_a_jour(desk, acteur, role, partie, telecharger=None):
    """« Mettre à jour » (administrateur) : téléchargement depuis l'hôte officiel, autorisé au préalable, jamais en mode local strict."""
    from .data_policy5689 import exiger
    from .pause5629 import checkpoint
    if role != 'administrateur':
        raise Stop('role_insuffisant')
    if partie not in URLS:
        raise Stop('partie_inconnue')
    if _local_strict(desk):
        raise Stop('mode_local_strict')
    if not reglages(desk)['telechargement']:
        raise Stop('telechargement_desactive')
    _inscrire_prestataire(desk, acteur)
    exiger(desk.c, 'recherche_web', PRESTATAIRE[0], finalite='synchronisation_service_public', requete=URLS[partie], acteur=acteur, role=role)
    checkpoint(desk)
    try:
        raw = bytes((telecharger or TELECHARGEUR or _telecharger)(URLS[partie], MAX_ARCHIVE[partie] + 1))
    except Stop as ex:
        _noter(desk, partie, 'echec', str(ex).split(':')[0])
        raise Stop('source_indisponible') from None
    except Exception:   # noqa: BLE001 — délai, coupure : l'index précédent reste
        _noter(desk, partie, 'echec', 'source_indisponible')
        raise Stop('source_indisponible') from None
    provenance = {'fichier': URLS[partie].rsplit('/', 1)[-1], 'adresse': URLS[partie], 'date_fichier': _now()[:10], 'origine': 'telechargement',
                  'par': str(acteur)[:120]}
    try:
        etat = importer(desk, partie, raw, provenance)
    except Stop as ex:
        _noter(desk, partie, 'echec', str(ex).split(':')[0])
        raise
    _noter(desk, partie, 'ok')
    desk.audit('service_public56119_mise_a_jour', {'partie': partie, 'par': acteur})
    return etat


def importer_fichier(desk, acteur, role, chemin, date_fichier='', lecteur=None):
    """Import d'un fichier que l'administrateur a déposé dans le stockage du cabinet (aucun réseau). La partie est déduite du fichier."""
    from .common import clean_path
    if role != 'administrateur':
        raise Stop('role_insuffisant')
    chemin = str(chemin or '').strip()
    if not chemin.startswith('/') or len(chemin) > 400:
        raise Stop('chemin_invalide')
    try:
        chemin = clean_path(chemin)
    except Stop:
        raise Stop('chemin_invalide') from None
    nom = chemin.rsplit('/', 1)[-1]
    if not re.search(r'\.(zip|xml|json|tar\.bz2|bz2)$', nom.lower()):
        raise Stop('archive_invalide')
    try:
        if lecteur is not None:
            raw = lecteur(chemin, max(MAX_ARCHIVE.values()) + 1)
        else:
            from .dav import DAV
            raw = DAV(desk.c['nextcloud']).read_archive(chemin, max(MAX_ARCHIVE.values()) + 1)
    except Stop as ex:
        code = str(ex).split(':')[0]
        raise Stop('archive_trop_volumineuse' if code in ('reponse_trop_volumineuse', 'archive_trop_volumineuse') else
                   'fichier_hors_racines' if code == 'fichier_hors_racines' else 'fichier_introuvable') from None
    except OSError:
        raise Stop('fichier_introuvable') from None
    raw = bytes(raw or b'')
    partie = partie_de(nom, raw)
    date = date_fichier if re.fullmatch(r'\d{4}-\d{2}-\d{2}', str(date_fichier or '')) else _now()[:10]
    provenance = {'fichier': nom, 'adresse': URLS[partie], 'date_fichier': date, 'origine': 'fichier_depose', 'par': str(acteur)[:120]}
    try:
        etat = importer(desk, partie, raw, provenance)
    except Stop as ex:
        _noter(desk, partie, 'echec', str(ex).split(':')[0])
        raise
    _noter(desk, partie, 'ok')
    desk.audit('service_public56119_import', {'partie': partie, 'fichier': nom[:120], 'par': acteur})
    return etat


# ------------------------------------------------------------------------------------------------ outils
def mention(info, partie):
    p = (info or {}).get(partie) or {}
    if not p:
        return ''
    return 'Source : %s — %s — fichier « %s » du %s (%s).' % (PATERNITE, p.get('adresse', ''), p.get('fichier', ''), p.get('date_fichier', ''), LICENCE)


def rechercher_fiche(desk, texte, limite=8):
    mots = [m for m in plier(texte).split() if len(m) >= 3][:8]
    if not mots:
        raise Stop('recherche_trop_courte')
    limite = max(1, min(int(limite or 8), MAX_RESULTATS))
    db, info = _ouvrir_lecture(desk)
    try:
        lignes = db.execute('SELECT id,titre,description,lien,maj,recherche FROM fiches WHERE %s LIMIT 500' % ' OR '.join(['recherche LIKE ?'] * len(mots)),
                            ['%' + m + '%' for m in mots]).fetchall()
    finally:
        db.close()
    notes = sorted(((sum(1 for m in mots if m in r['recherche']) + sum(2 for m in mots if m in plier(r['titre'])), r) for r in lignes), key=lambda x: (-x[0], x[1]['id']))
    return {'resultats': [{'id': r['id'], 'titre': r['titre'], 'description': r['description'][:400], 'lien': r['lien'], 'maj': r['maj']} for _, r in notes[:limite]],
            'index_du': ((info.get('fiches') or {}).get('indexe_le') or '')[:10], 'mention': mention(info, 'fiches')}


def lire_fiche(desk, ident):
    ident = str(ident or '').strip().upper()
    if not re.fullmatch(r'F\d{1,6}', ident):
        raise Stop('fiche_introuvable')
    db, info = _ouvrir_lecture(desk)
    try:
        r = db.execute('SELECT * FROM fiches WHERE id=?', (ident,)).fetchone()
    finally:
        db.close()
    if r is None:
        raise Stop('fiche_introuvable')
    return {'id': r['id'], 'titre': r['titre'], 'description': r['description'], 'texte': r['texte'][:60_000], 'lien': r['lien'], 'maj': r['maj'],
            'index_du': ((info.get('fiches') or {}).get('indexe_le') or '')[:10], 'mention': mention(info, 'fiches')}


def _codes_commune(db, commune):
    """Codes INSEE d'une commune donnée par son code INSEE, son code postal ou son nom (lus dans l'index de l'annuaire)."""
    c = str(commune or '').strip()
    if re.fullmatch(r'[0-9]{2}[0-9AB]?[0-9]{2}|2[AB][0-9]{3}', c.upper()) and len(c) == 5:
        codes = {c.upper()}
        codes |= {r[0] for r in db.execute("SELECT DISTINCT commune_insee FROM services WHERE code_postal=? AND commune_insee<>''", (c,))}
        return codes
    nom = plier(c)
    if len(nom) < 2:
        raise Stop('commune_invalide')
    return {r[0] for r in db.execute("SELECT DISTINCT commune_insee, commune FROM services WHERE commune_insee<>''") if plier(r[1]) == nom}


def trouver_service(desk, type_service, commune, limite=5):
    """Services d'un type compétents pour une commune (compétence de l'annuaire), sinon situés dans cette commune ; avec la date de
    l'index et la mention de la source. Aucune donnée ne part : lecture de l'index local."""
    if type_service not in TYPES:
        raise Stop('type_service_inconnu')
    if not str(commune or '').strip():
        raise Stop('commune_invalide')
    db, info = _ouvrir_lecture(desk)
    try:
        codes = _codes_commune(db, commune)
        lignes = []
        if codes:
            motif = ' OR '.join(['competence LIKE ?'] * len(codes))
            lignes = db.execute('SELECT * FROM services WHERE types LIKE ? AND (%s) ORDER BY nom LIMIT 50' % motif,
                                ['% ' + type_service + ' %'] + ['% ' + c + ' %' for c in sorted(codes)]).fetchall()
            if not lignes:
                lignes = db.execute('SELECT * FROM services WHERE types LIKE ? AND commune_insee IN (%s) ORDER BY nom LIMIT 50' % ','.join('?' * len(codes)),
                                    ['% ' + type_service + ' %'] + sorted(codes)).fetchall()
    finally:
        db.close()
    annuaire = info.get('annuaire') or {}
    return {'type': type_service, 'type_libelle': TYPES[type_service], 'commune': str(commune)[:80],
            'resultats': [{'id': r['id'], 'nom': r['nom'], 'adresse': r['adresse'], 'telephones': json.loads(r['telephones']), 'horaires': json.loads(r['horaires']),
                           'courriel': r['courriel'], 'site': r['site'], 'lien': r['lien'], 'maj': r['maj']} for r in lignes[:max(1, min(int(limite), 10))]],
            'index_du': (annuaire.get('indexe_le') or '')[:10], 'mention': mention(info, 'annuaire')}


# ------------------------------------------------------------------------------------------------ écrans
def _form(route, champs, bouton, confirmer=''):
    from .web5632 import _form as form5632
    extra = ''
    corps = champs
    if confirmer:
        corps += '<input type="hidden" name="confirmation" value="1">'
    return form5632(route, corps, bouton, reload=True, extra=extra)


def section_html(desk):
    """Paramètres › Sources : fiche « Service-Public (DILA) » — date de chaque partie de l'index, « Mettre à jour », import d'un fichier
    déposé, licence et mention de la source. Aucun code interne affiché."""
    etat, r = etat_index(desk), reglages(desk)
    strict = _local_strict(desk)
    lignes = []
    for partie, titre in (('fiches', 'Fiches pratiques'), ('annuaire', 'Annuaire de l’administration')):
        p = etat.get(partie) if etat.get('present') else None
        if p:
            lignes.append('<li><strong>%s</strong> : index du %s, %s élément(s), fichier « %s » du %s.</li>' % (
                e(titre), e(str(p.get('indexe_le', ''))[:10]), e(str(p.get('nombre', ''))), e(str(p.get('fichier', ''))), e(str(p.get('date_fichier', '')))))
        else:
            lignes.append('<li><strong>%s</strong> : pas encore d’index sur ce serveur.</li>' % e(titre))
        echec = (r['derniere'].get(partie) or {})
        if echec.get('resultat') == 'echec':
            lignes.append('<li class="s119-bloque">Dernière mise à jour échouée le %s : %s</li>' % (e(str(echec.get('le', ''))[:10]), e(message(echec.get('erreur')))))
    corps = ['<p class="s119-meta">Données de la DILA sous %s : la source (« %s »), le fichier et sa date accompagnent chaque résultat. '
             'Aucun fichier de la DILA n’est livré avec AxiorHub.</p>' % (e(LICENCE), e(PATERNITE)),
             '<ul class="s119-liste">%s</ul>' % ''.join(lignes)]
    if strict:
        corps.append('<p class="s119-bloque"><strong>Bloqué : mode local strict.</strong> Import d’un fichier déposé seulement.</p>')
    elif r['telechargement']:
        corps.append('<p class="s119-etat">Mise à jour depuis service-public.gouv.fr <strong>autorisée</strong> par %s le %s.</p>' % (e(r['par']), e(str(r['le'])[:10])))
        corps.append(_form('admin/sources56119/service-public/mettre-a-jour', '<input type="hidden" name="partie" value="fiches">', 'Mettre à jour les fiches'))
        corps.append(_form('admin/sources56119/service-public/mettre-a-jour', '<input type="hidden" name="partie" value="annuaire">', 'Mettre à jour l’annuaire'))
        corps.append(_form('admin/sources56119/service-public/telechargement', '<input type="hidden" name="on" value="0">', 'Ne plus autoriser la mise à jour'))
    else:
        corps.append('<p class="s119-etat">Mise à jour depuis service-public.gouv.fr <strong>désactivée</strong> (par défaut).</p>')
        corps.append(_form('admin/sources56119/service-public/telechargement', '<input type="hidden" name="on" value="1">', 'Autoriser la mise à jour'))
    corps.append(_form('admin/sources56119/service-public/importer',
                       '<label>Fichier déposé dans le stockage du cabinet<input name="chemin" maxlength="400" placeholder="/Dossiers/Sources/vosdroits-latest.zip" spellcheck="false"></label>'
                       '<label>Date du fichier<input type="date" name="date_fichier"></label>', 'Importer ce fichier'))
    liens = ' · '.join('<a href="%s" target="_blank" rel="noopener noreferrer">%s</a>' % (e(u, quote=True), e(t)) for u, t in (
        (PAGES_JEUX['fiches'], 'Jeu des fiches pratiques (data.gouv.fr)'), (PAGES_JEUX['annuaire'], 'Jeu de l’annuaire (data.gouv.fr)')))
    return ('<section class="s5697-zone s119-service-public" data-zone="SERVICE-PUBLIC"><h3>Service-Public et Annuaire de l’administration</h3>'
            '<div class="s5632-grid"><article class="s5632-card s119-carte" id="s119-service-public"><h3>Service-Public (DILA)</h3>%s<p>%s</p></article></div></section>') % (
        ''.join(corps), liens)


def composant_html(prefix, dossier='', commune='', type_service='tgi'):
    """« Coordonnées de la juridiction » (page d'un dossier) : composant rempli par ``static/v56119-service-public.js`` (aucun HTML venant
    du serveur n'est injecté : textContent seulement) ; feuille et script chargés avec lui (servis par ``web440.STATIC``)."""
    options = ''.join('<option value="%s"%s>%s</option>' % (e(k, quote=True), ' selected' if k == type_service else '', e(v)) for k, v in TYPES.items())
    ressources = '<link rel="stylesheet" href="%s"><script defer src="%s"></script>' % (
        e(prefix + '/static/v56119-sources.css', quote=True), e(prefix + '/static/v56119-service-public.js', quote=True))
    return ('<div class="sp119" data-sp119 data-dossier="%s"><form class="sp119-form"><label>Service<select name="type">%s</select></label>'
            '<label>Commune (nom, code postal ou code INSEE)<input name="commune" value="%s" maxlength="80" autocomplete="off"></label>'
            '<button class="ax-btn ghost" type="submit">Coordonnées de la juridiction</button></form>'
            '<div class="sp119-resultats" aria-live="polite"></div></div>%s') % (e(str(dossier), quote=True), options, e(str(commune), quote=True), ressources)


def raccorde():
    """Vrai quand le script et la feuille du composant sont servis (``web440.STATIC``)."""
    try:
        from .web440 import STATIC
    except Exception:   # noqa: BLE001
        return False
    return '/static/v56119-service-public.js' in STATIC and '/static/v56119-sources.css' in STATIC


def montage_fiche(desk, acteur, prefix, m):
    """Onglet Juridiction d'un dossier (``fiche_ui5698.juridiction_html``) : bloc « Coordonnées de la juridiction » ; ne lève jamais."""
    try:
        if not raccorde():
            return ''          # script et feuille pas encore servis (raccord ``web440.STATIC`` de la réunion) : bloc absent, aucune erreur
        etat = etat_index(desk)
        note = ('<p class="ax-muted">Index local de l’annuaire du %s ; aucune donnée du dossier n’est envoyée.</p>' % e(str((etat.get('annuaire') or {}).get('indexe_le', ''))[:10])
                if etat.get('present') and etat.get('annuaire') else
                '<p class="ax-muted">Index de l’annuaire absent : un administrateur l’importe dans Paramètres › Sources.</p>')
        return ('<section class="d79-card sp119-carte" aria-labelledby="sp119-t"><div class="d79-card-head"><h2 id="sp119-t">Coordonnées de la juridiction</h2></div>'
                '%s%s</section>') % (note, composant_html(prefix, str((m or {}).get('id') or '')))
    except Exception:   # noqa: BLE001 — le reste de l'onglet reste utilisable
        return ''


# ------------------------------------------------------------------------------------------------ routes (raccordées par web5632.api)
def _sortie(data, status='200 OK'):
    from .web440 import json_out
    out = json_out(data, status)
    out['headers'] = [('Cache-Control', 'private, no-store')]
    return out


def _oui(v):
    return v is True or str(v).lower() in ('1', 'true', 'oui', 'on')


def api_admin(desk, route, data, owner, role):
    try:
        action = route[len('admin/sources56119/service-public/'):]
        if action == 'telechargement':
            on = _oui(data.get('on'))
            autoriser_telechargement(desk, owner, role, on)
            return _sortie({'message': 'Mise à jour depuis service-public.gouv.fr autorisée.' if on else 'Mise à jour depuis service-public.gouv.fr désactivée.'})
        if action == 'mettre-a-jour':
            etat = mettre_a_jour(desk, owner, role, str(data.get('partie') or ''))
            return _sortie({'index': etat, 'message': 'Index mis à jour.'})
        if action == 'importer':
            etat = importer_fichier(desk, owner, role, data.get('chemin'), data.get('date_fichier'))
            return _sortie({'index': etat, 'message': 'Fichier importé : index mis à jour.'})
        raise Stop('route_inconnue')
    except Stop as ex:
        code = str(ex).split(':')[0]
        return _sortie({'error': code, 'message': message(code)}, '403 Forbidden' if code == 'role_insuffisant' else
                       '409 Conflict' if code == 'mode_local_strict' else '422 Unprocessable Entity')


def api_lecture(desk, route, args):
    """GET ``sources56119/service-public/trouver`` (type, commune), ``…/fiches`` (q) et ``…/fiche`` (id) : lecture de l'index local."""
    try:
        action = route[len('sources56119/service-public/'):]
        if action == 'trouver':
            return _sortie(trouver_service(desk, str(args.get('type') or ''), str(args.get('commune') or '')))
        if action == 'fiches':
            return _sortie(rechercher_fiche(desk, str(args.get('q') or '')))
        if action == 'fiche':
            return _sortie(lire_fiche(desk, str(args.get('id') or '')))
        raise Stop('route_inconnue')
    except Stop as ex:
        code = str(ex).split(':')[0]
        return _sortie({'error': code, 'message': message(code)}, '404 Not Found' if code in ('route_inconnue', 'fiche_introuvable') else '422 Unprocessable Entity')
