"""5.6.128 (P14) : exporter ET importer toutes les données et réglages (Paramètres › Données), décision D5.

**Export** (option de l'export intégral ``export5688``) : en plus des tables, l'archive contient
- ``reglages/reglages.json`` : les réglages du cabinet (table ``settings``), lisibles, valeurs secrètes retirées comme dans les tables ;
- ``reglages/tables.json`` : à quelle table du logiciel correspond chaque fichier JSON (pour l'import) ;
- ``reglages/secrets.chiffres`` : les secrets (fichiers du coffre, valeurs complètes des réglages qui portaient un secret, clé du sceau du
  journal) chiffrés en AES-256-GCM par une clé tirée par scrypt d'une **phrase de passe choisie à l'export** — jamais en clair, jamais gardée
  par le logiciel (ni en base, ni dans la file des travaux, ni au journal) ;
- ``reglages/LISEZMOI-reglages.txt``.
La phrase est demandée dans la requête : le paquet des réglages est chiffré tout de suite, déposé dans le dossier privé des exports (0600),
puis joint au ZIP par le travail d'export et effacé.

**Import** : archive déposée (navigateur, 20 Mo au plus) ou placée dans le dossier ``imports56128`` de l'état (gros exports) ;
1. **vérification** : manifeste (taille et empreinte de chaque fichier, ``export5688.verifier_manifeste``), format, version ;
2. **aperçu** : par table et pour les réglages, lignes à ajouter, à remplacer (même clé, contenu différent), identiques (ignorées) ; secrets
   déchiffrables ou non (phrase absente ou fausse : « à ressaisir ») ; ce qui n'est jamais importé (comptes, configuration du poste, registre
   des dossiers reconstruit depuis Nextcloud) ;
3. **import** confirmé expressément et lié à l'empreinte de l'aperçu vu : **copie de sécurité de la base** d'abord, puis « fusionner »
   (seules les lignes nouvelles ; une ligne déjà présente est conservée) ou « remplacer » (les lignes de même clé sont remplacées) ; jamais
   de suppression, jamais une table hors de la liste fermée de l'export ; un réglage qui portait un secret n'est jamais remplacé par sa
   version sans secret ; rapport après import.
"""
import base64
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import sqlite3
import uuid
import zipfile

from .common import Stop

PREFIXE = 'm56128/donnees/'
DOSSIER = 'imports56128'
FORMAT = 1
PHRASE_MIN = 12
MAX_DEPOT = 20_000_000
AAD = b'axiorhub-reglages-56128'
TECHNIQUES = re.compile(r'(checkpoint|:travail$|:dernier$|:cache|heartbeat|session|:verrou|:jeton|csrf|:etat_job|_ops$)', re.I)
NE_JAMAIS = ('clé du journal local (conservée sur le poste)', 'comptes et accès (sessions, jetons, mots de passe des comptes)', 'configuration propre au poste (chemins, ports, adresses)',
             'registre des dossiers (reconstruit depuis Nextcloud au premier relevé)')
MESSAGES = {'phrase_trop_courte': 'Phrase de passe trop courte : %d caractères au moins.' % PHRASE_MIN,
            'phrase_differente': 'Les deux saisies de la phrase de passe diffèrent.',
            'phrase_incorrecte': 'Phrase de passe incorrecte : les secrets ne peuvent pas être lus.',
            'archive_introuvable': 'Archive introuvable.', 'archive_invalide': 'Ce fichier n’est pas un export d’AxiorHub (ZIP avec MANIFEST.json).',
            'archive_alteree': 'Archive altérée : un fichier ne correspond pas au manifeste. Rien n’a été importé.',
            'archive_trop_grande': 'Archive trop volumineuse pour le navigateur : placez-la dans le dossier d’import du poste puis actualisez.',
            'version_incompatible': 'Export d’un format inconnu de cette version : mettez AxiorHub à jour avant d’importer.',
            'confirmation_requise': 'Cochez la confirmation après avoir relu l’aperçu.',
            'apercu_perime': 'L’archive ou la phrase a changé depuis l’aperçu : relancez l’aperçu.',
            'sauvegarde_import_invalide': 'La copie de sécurité a échoué au contrôle. Import annulé avant écriture.',
            'conflit_import': 'Conflit de données ou de schéma. Import annulé, aucune ligne modifiée. Vérifiez les clés et les contraintes.',
            'mode_invalide': 'Choisissez « fusionner » ou « remplacer ».', 'role_insuffisant': 'Réservé à l’administrateur.',
            'introuvable': 'Action inconnue.', 'import_en_cours': 'Un import est déjà en cours.'}


# ------------------------------------------------------------------------------------------------ chiffrement (phrase → scrypt → AES-256-GCM)
def _cle(phrase, sel):
    from .sauvegarde5688 import SCRYPT, deriver
    return deriver(phrase, sel, **SCRYPT), dict(SCRYPT)


def chiffrer(objet, phrase):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    sel, nonce = os.urandom(16), os.urandom(12)
    cle, kdf = _cle(phrase, sel)
    donnees = AESGCM(cle).encrypt(nonce, json.dumps(objet, ensure_ascii=False).encode('utf-8'), AAD)
    return json.dumps({'format': FORMAT, 'chiffrement': 'AES-256-GCM', 'derivation': {'nom': 'scrypt', 'sel': base64.b64encode(sel).decode(), **kdf},
                       'nonce': base64.b64encode(nonce).decode(), 'donnees': base64.b64encode(donnees).decode()}).encode()


def dechiffrer(brut, phrase):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from .sauvegarde5688 import deriver
    try:
        t = json.loads(brut)
        d = t['derivation']
        n, r, p = int(d['n']), int(d['r']), int(d['p'])
        if t.get('chiffrement') != 'AES-256-GCM' or n > 2 ** 20 or r > 16 or p > 4:
            raise ValueError
        cle = deriver(phrase, base64.b64decode(d['sel']), n, r, p)
        return json.loads(AESGCM(cle).decrypt(base64.b64decode(t['nonce']), base64.b64decode(t['donnees']), AAD).decode('utf-8'))
    except Exception:   # noqa: BLE001 — phrase fausse ou paquet altéré : même réponse, rien n'est déchiffré
        raise Stop('phrase_incorrecte') from None


# ------------------------------------------------------------------------------------------------ export
def _secrets_fichiers(desk):
    """{chemin relatif à l'état: valeur en clair} des fichiers du coffre (``*.secret``) et de la clé du sceau ; jamais la clé du coffre."""
    from . import vault567
    racine = Path(desk.c['state_dir'])
    out = {}
    for p in sorted(racine.rglob('*.secret')):
        rel = p.relative_to(racine).as_posix()
        if rel.startswith(('exports', DOSSIER, 'sauvegardes')) or p.is_symlink():
            continue
        try:
            out[rel] = vault567.decrypt(p, p.read_text(encoding='utf-8').strip())
        except Exception:   # noqa: BLE001 — secret illisible : signalé, jamais inventé
            out[rel] = None
    try:
        from .sceau56128 import FICHIER_CLE
        p = racine / FICHIER_CLE
        if p.is_file():
            out['fichier:' + FICHIER_CLE] = p.read_text(encoding='utf-8')
    except Exception:   # noqa: BLE001
        pass
    return out


def reglages(desk):
    """(réglages lisibles {clé: valeur sans secret}, secrets {clé: valeur complète}) ; réglages techniques écartés."""
    from .export5688 import Nettoyage
    lisibles, secrets = {}, {}
    for cle, brut in desk.db.execute('SELECT key, value FROM settings ORDER BY key'):
        if TECHNIQUES.search(str(cle)):
            continue
        try:
            valeur = json.loads(brut)
        except (TypeError, ValueError):
            valeur = brut
        net = Nettoyage()
        propre = net.valeur(valeur)
        lisibles[cle] = propre
        if net.retires or propre != valeur:
            secrets['reglage:' + cle] = valeur
    return lisibles, secrets


def preparer(desk, phrase, confirmation):
    """Paquet des réglages chiffré dans la requête (la phrase ne quitte jamais cette fonction) ; rend le nom du fichier déposé (0600)."""
    phrase = str(phrase or '')
    if len(phrase) < PHRASE_MIN:
        raise Stop('phrase_trop_courte')
    if phrase != str(confirmation or ''):
        raise Stop('phrase_differente')
    from .export5688 import _racine, tables_exportees
    lisibles, secrets = reglages(desk)
    secrets.update(_secrets_fichiers(desk))
    tables = {'%s/%s.json' % (dom, nom): table for dom, nom, table, _b, _f in tables_exportees()}
    paquet = {'reglages': lisibles, 'tables': tables, 'secrets': chiffrer(secrets, phrase).decode(), 'nombre_secrets': len(secrets)}
    nom = 'reglages-%s.json' % uuid.uuid4().hex
    chemin = _racine(desk) / nom
    fd = os.open(chemin, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'wb') as f:
        f.write(json.dumps(paquet, ensure_ascii=False).encode('utf-8'))
    return nom


LISEZMOI = ('Réglages du cabinet (AxiorHub 5.6.128)\n\n'
            '- reglages.json : réglages lisibles ; les valeurs secrètes en sont retirées.\n'
            '- secrets.chiffres : mots de passe, clés et jetons, chiffrés en AES-256-GCM par une clé tirée par scrypt de la phrase de passe '
            'choisie à l’export. Sans cette phrase, ils ne peuvent pas être lus ; l’import ramène tout le reste et les secrets sont à ressaisir.\n'
            '- tables.json : table du logiciel de chaque fichier JSON de l’export (utilisé par « Importer »).\n'
            'Jamais dans cette archive : comptes et sessions, configuration propre au poste, clé du coffre.\n')


def ajouter_au_paquet(desk, paquet, options):
    """Appelé par ``export5688.construire`` : joint le paquet préparé, puis l'efface. Rend les informations du manifeste."""
    from .export5688 import _racine
    nom = str(options.get('reglages_fichier') or '')
    if not re.fullmatch(r'reglages-[0-9a-f]{32}\.json', nom):
        return {}
    chemin = _racine(desk) / nom
    try:
        donnees = json.loads(chemin.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {'reglages_inclus': False}
    try:
        with paquet.fichier('reglages/reglages.json', domaine='reglages') as s:
            s.write(json.dumps(donnees['reglages'], ensure_ascii=False, indent=1, sort_keys=True, default=str).encode('utf-8'))
        with paquet.fichier('reglages/tables.json', domaine='reglages') as s:
            s.write(json.dumps(donnees['tables'], ensure_ascii=False, indent=1, sort_keys=True).encode('utf-8'))
        with paquet.fichier('reglages/secrets.chiffres', domaine='reglages') as s:
            s.write(donnees['secrets'].encode('utf-8'))
        with paquet.fichier('reglages/LISEZMOI-reglages.txt', domaine='reglages') as s:
            s.write(LISEZMOI.encode('utf-8'))
    finally:
        chemin.unlink(missing_ok=True)
    return {'reglages_inclus': True, 'secrets_chiffres': int(donnees.get('nombre_secrets') or 0)}


# ------------------------------------------------------------------------------------------------ import : archives et lecture
def dossier(desk):
    d = Path(desk.c['state_dir']) / DOSSIER
    d.mkdir(parents=True, exist_ok=True, mode=0o700)
    return d


def archives(desk):
    return [{'nom': p.name, 'taille': p.stat().st_size} for p in sorted(dossier(desk).glob('*.zip'), key=lambda x: x.stat().st_mtime, reverse=True)][:20]


def deposer(desk, brut):
    if not brut or len(brut) > MAX_DEPOT:
        raise Stop('archive_trop_grande')
    if not brut.startswith(b'PK'):
        raise Stop('archive_invalide')
    nom = 'depose-%s.zip' % uuid.uuid4().hex[:16]
    fd = os.open(dossier(desk) / nom, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'wb') as f:
        f.write(brut)
    return {'nom': nom, 'message': 'Archive déposée : lancez l’aperçu.'}


def _chemin(desk, nom):
    nom = PurePosixPath(str(nom or '')).name
    p = dossier(desk) / nom
    if not nom.endswith('.zip') or not p.is_file():
        raise Stop('archive_introuvable')
    return p


def _lire(desk, nom, phrase=''):
    from .export5688 import verifier_manifeste
    p = _chemin(desk, nom)
    try:
        controle = verifier_manifeste(p)
    except Exception:   # noqa: BLE001
        raise Stop('archive_invalide') from None
    if not controle.get('ok'):
        raise Stop('archive_alteree')
    with zipfile.ZipFile(p) as z:
        try:
            manifeste = json.loads(z.read('MANIFEST.json'))
        except (KeyError, ValueError):
            raise Stop('archive_invalide') from None
        from .export5688 import FORMAT as FORMAT_EXPORT
        if str(manifeste.get('format')) != str(FORMAT_EXPORT):
            raise Stop('version_incompatible')
        noms = set(z.namelist())
        # Les exports ordinaires sans réglages n'ont pas de tables.json.
        from .export5688 import tables_exportees
        connues = {'%s/%s.json' % (dom, nom_table): t for dom, nom_table, t, base, _ in tables_exportees() if base == 'desk.sqlite3'}
        tables = json.loads(z.read('reglages/tables.json')) if 'reglages/tables.json' in noms else connues
        if not isinstance(tables, dict) or any(t != connues.get(fichier) for fichier, t in tables.items() if fichier in noms):
            raise Stop('version_incompatible')
        regl = json.loads(z.read('reglages/reglages.json')) if 'reglages/reglages.json' in noms else {}
        secrets, etat_secrets = {}, 'absents'
        if 'reglages/secrets.chiffres' in noms:
            if phrase:
                secrets, etat_secrets = dechiffrer(z.read('reglages/secrets.chiffres'), phrase), 'dechiffres'
            else:
                etat_secrets = 'phrase_absente'
        donnees = {}
        for fichier, table in tables.items():
            if fichier in noms:
                lignes = json.loads(z.read(fichier))
                if not isinstance(lignes, list) or not all(isinstance(ligne, dict) for ligne in lignes):
                    raise Stop('archive_invalide')
                donnees[table] = lignes
    empreinte = hashlib.sha256((hashlib.sha256(p.read_bytes()).hexdigest() + '|' + hashlib.sha256(str(phrase).encode()).hexdigest()).encode()).hexdigest()
    return {'manifeste': manifeste, 'tables': donnees, 'reglages': regl, 'secrets': secrets, 'etat_secrets': etat_secrets, 'empreinte': empreinte,
            'fichiers_sans_table': sorted(f for f in noms if f.endswith('.json') and f.split('/')[0] not in ('reglages', 'dictionnaire', 'rapports')
                                          and f not in tables and f != 'MANIFEST.json')}


def _valeur(v):
    if isinstance(v, dict) and set(v) == {'base64'}:
        return base64.b64decode(v['base64'])
    if isinstance(v, (dict, list)):
        return json.dumps(v, ensure_ascii=False)
    return v


def _structure(db, table):
    info = db.execute('PRAGMA table_info("%s")' % table.replace('"', '""')).fetchall()
    return [r[1] for r in info], [r[1] for r in sorted(info, key=lambda r: r[5]) if r[5]]


def _plan_table(db, table, lignes):
    colonnes, cles = _structure(db, table)
    out = {'table': table, 'lignes': len(lignes), 'ajouter': 0, 'remplacer': 0, 'identiques': 0, 'sans_cle': not cles, 'absente': not colonnes}
    if not colonnes:
        return out, []
    plan = []
    for ligne in lignes:
        valeurs = {c: _valeur(ligne[c]) for c in colonnes if c in ligne}
        if not cles or any(c not in valeurs for c in cles):
            existe = None
        else:
            existe = db.execute('SELECT * FROM "%s" WHERE %s' % (table.replace('"', '""'), ' AND '.join('"%s"=?' % c for c in cles)),
                                [valeurs[c] for c in cles]).fetchone()
        if existe is None:
            out['ajouter'] += 1
            plan.append(('ajouter', valeurs))
        elif all(existe[colonnes.index(c)] == v for c, v in valeurs.items()):
            out['identiques'] += 1
        else:
            out['remplacer'] += 1
            plan.append(('remplacer', valeurs))
    return out, plan


def apercu(desk, nom, phrase=''):
    """Ce que l'import ferait, sans rien écrire."""
    from .export5688 import tables_exportees
    lu = _lire(desk, nom, phrase)
    permises = {t for _d, _n, t, _b, _f in tables_exportees()}
    tables, refusees = [], []
    for table, lignes in sorted(lu['tables'].items()):
        if table not in permises or not isinstance(lignes, list):
            refusees.append(table)
            continue
        resume, _plan = _plan_table(desk.db, table, lignes)
        tables.append(resume)
    regl = {'ajouter': 0, 'remplacer': 0, 'identiques': 0, 'a_ressaisir': 0}
    for cle, valeur in lu['reglages'].items():
        if TECHNIQUES.search(cle):
            continue
        actuel = desk.settings(cle, None)
        voulu = lu['secrets'].get('reglage:' + cle, valeur)
        if ('reglage:' + cle) not in lu['secrets'] and lu['etat_secrets'] == 'phrase_absente' and _a_un_secret(valeur, actuel):
            regl['a_ressaisir'] += 1
        elif actuel is None:
            regl['ajouter'] += 1
        elif actuel == voulu:
            regl['identiques'] += 1
        else:
            regl['remplacer'] += 1
    secrets = {'etat': lu['etat_secrets'], 'nombre': len([k for k in lu['secrets'] if not k.startswith(('reglage:', 'fichier:'))])}
    return {'archive': PurePosixPath(nom).name, 'cree': lu['manifeste'].get('cree'), 'version': lu['manifeste'].get('version'),
            'tables': tables, 'tables_refusees': refusees, 'reglages': regl, 'secrets': secrets, 'jamais': list(NE_JAMAIS),
            'empreinte': lu['empreinte'], 'total_ajouter': sum(t['ajouter'] for t in tables), 'total_remplacer': sum(t['remplacer'] for t in tables)}


def _a_un_secret(valeur, actuel):
    from .export5688 import RETIRE
    return RETIRE in json.dumps(valeur, ensure_ascii=False, default=str) or (actuel is not None and actuel != valeur)


def importer(desk, owner, nom, mode, phrase, confirmation, empreinte):
    """Import confirmé : copie de sécurité de la base, puis écritures d'une seule transaction ; rapport."""
    from .export5688 import tables_exportees
    from .sauvegarde5688 import copie_sqlite
    from . import vault567
    if mode not in ('fusionner', 'remplacer'):
        raise Stop('mode_invalide')
    if confirmation not in (True, 'on', '1', 'true'):
        raise Stop('confirmation_requise')
    lu = _lire(desk, nom, phrase)
    if str(empreinte or '') != lu['empreinte']:
        raise Stop('apercu_perime')
    copie = dossier(desk) / ('avant-import-%s-%s.sqlite3' % (desk.now()[:19].replace(':', '-'), uuid.uuid4().hex))
    permises = {t for _d, _n, t, _b, _f in tables_exportees()}
    rapport = {'tables': {}, 'reglages': {'ajoutes': 0, 'remplaces': 0, 'conserves': 0, 'a_ressaisir': 0},
               'secrets': {'ecrits': 0, 'conserves': 0, 'echecs': 0},
               'copie_de_securite': copie.name, 'mode': mode}
    if desk.db.in_transaction:
        desk.db.commit()
    desk.db.execute('BEGIN IMMEDIATE')
    try:
        # Pas d'écriture concurrente entre l'instantané SQLite et la fusion.
        try:
            if not copie_sqlite(Path(desk.c['state_dir']) / 'desk.sqlite3', copie):
                raise Stop('sauvegarde_import_invalide')
            os.chmod(copie, 0o600)
        except (OSError, sqlite3.Error):
            raise Stop('sauvegarde_import_invalide') from None
        for table, lignes in sorted(lu['tables'].items()):
            if table not in permises or not isinstance(lignes, list):
                continue
            resume, plan = _plan_table(desk.db, table, lignes)
            if resume['absente'] and lignes:
                rapport.setdefault('tables_absentes', {})[table] = len(lignes)
                continue
            if not plan:
                rapport['tables'][table] = {'ajoutees': 0, 'remplacees': 0, 'conservees': 0}
                continue
            _, cles = _structure(desk.db, table)
            cible_sql = '"' + table.replace('"', '""') + '"'
            r = {'ajoutees': 0, 'remplacees': 0, 'conservees': 0}
            for action, valeurs in plan:
                if action == 'remplacer' and mode == 'fusionner':
                    r['conservees'] += 1
                    continue
                if not valeurs:
                    raise Stop('conflit_import')
                # REPLACE efface puis réinsère et peut supprimer une autre ligne sur conflit UNIQUE.
                # Ne mettre à jour que les champs fournis. Une contrainte refusée annule la transaction.
                if action == 'remplacer':
                    modifier = [c for c in valeurs if c not in cles]
                    affectations = ','.join('"%s"=?' % c.replace('"', '""') for c in modifier)
                    ou = ' AND '.join('"%s"=?' % c.replace('"', '""') for c in cles)
                    cur = desk.db.execute('UPDATE OR ABORT %s SET %s WHERE %s' % (cible_sql, affectations, ou),
                                          [valeurs[c] for c in modifier + cles])
                else:
                    cols = ','.join('"%s"' % c.replace('"', '""') for c in valeurs)
                    cur = desk.db.execute('INSERT OR ABORT INTO %s(%s) VALUES(%s)' % (cible_sql, cols, ','.join('?' * len(valeurs))),
                                          list(valeurs.values()))
                if cur.rowcount != 1:
                    raise Stop('conflit_import')
                r['ajoutees' if action == 'ajouter' else 'remplacees'] += 1
            rapport['tables'][table] = r
        for cle, valeur in lu['reglages'].items():
            if TECHNIQUES.search(cle):
                continue
            actuel = desk.settings(cle, None)
            secret = lu['secrets'].get('reglage:' + cle)
            if secret is None and lu['etat_secrets'] == 'phrase_absente' and _a_un_secret(valeur, actuel):
                rapport['reglages']['a_ressaisir'] += 1
                continue
            voulu = secret if secret is not None else valeur
            if actuel is None:
                rapport['reglages']['ajoutes'] += 1
            elif actuel == voulu:
                continue
            elif mode == 'fusionner':
                rapport['reglages']['conserves'] += 1
                continue
            else:
                rapport['reglages']['remplaces'] += 1
            desk.db.execute('INSERT OR REPLACE INTO settings VALUES (?,?)', (cle, json.dumps(voulu)))
        desk.db.commit()
    except sqlite3.IntegrityError:
        if desk.db.in_transaction:
            desk.db.rollback()
        raise Stop('conflit_import') from None
    except BaseException:
        if desk.db.in_transaction:
            desk.db.rollback()
        raise
    racine = Path(desk.c['state_dir'])
    for rel, valeur in lu['secrets'].items():
        if rel.startswith('reglage:'):
            continue
        if rel.startswith('fichier:'):
            # L'export logique exclut le journal source. Le journal de destination garde
            # sa propre clé. Sur un poste vierge, desk.audit initialise son propre sceau.
            rapport['secrets']['conserves'] += 1
            continue
        rel_sur = PurePosixPath(rel)
        if valeur is None or rel_sur.is_absolute() or '..' in rel_sur.parts or not rel.endswith('.secret'):
            rapport['secrets']['echecs'] += 1
            continue
        cible = racine.joinpath(*rel_sur.parts)
        if cible.exists() and mode == 'fusionner':
            rapport['secrets']['conserves'] += 1
            continue
        try:
            vault567.write(cible, valeur)
        except (OSError, Stop, ValueError):
            # La transaction SQL a déjà abouti. Ne pas annoncer un échec global, ni exposer le secret.
            rapport['secrets']['echecs'] += 1
            continue
        rapport['secrets']['ecrits'] += 1
    rapport['secrets']['etat'] = lu['etat_secrets']
    desk.audit('donnees56128_import', {'archive': PurePosixPath(nom).name, 'mode': mode, 'copie': copie.name, 'par': str(owner)[:80],
                                       'tables': len(rapport['tables']), 'secrets_ecrits': rapport['secrets']['ecrits'],
                                       'secrets_en_echec': rapport['secrets']['echecs'], 'tables_absentes': len(rapport.get('tables_absentes', {}))})
    rapport['message'] = ('Import terminé (%s). Copie de sécurité de la base avant import : %s. %d ligne(s) ajoutée(s), %d remplacée(s), %d '
                          'conservée(s) ; %d réglage(s) ajouté(s), %d remplacé(s)%s.') % (
        mode, copie.name, sum(t['ajoutees'] for t in rapport['tables'].values()), sum(t['remplacees'] for t in rapport['tables'].values()),
        sum(t['conservees'] for t in rapport['tables'].values()), rapport['reglages']['ajoutes'], rapport['reglages']['remplaces'],
        ' ; secrets à ressaisir (phrase non donnée)' if lu['etat_secrets'] == 'phrase_absente' else '')
    if rapport.get('tables_absentes') or rapport['secrets']['echecs']:
        rapport['message'] = rapport['message'].replace('Import terminé', 'Import partiel', 1)
    if rapport.get('tables_absentes'):
        rapport['message'] += ' Tables absentes de la cible : ' + ', '.join(sorted(rapport['tables_absentes'])) + '.'
    if rapport['secrets']['echecs']:
        rapport['message'] += ' Base déjà importée. %d secret(s) du coffre à ressaisir. Vérifiez les connexions.' % rapport['secrets']['echecs']
    return rapport


# ------------------------------------------------------------------------------------------------ écran (Paramètres › Données)
def champs_export():
    """Champs ajoutés au formulaire de l'export intégral (``reversibilite5688.export_html``)."""
    return ('<fieldset class="rev88-choix"><legend>Réglages et secrets (5.6.128)</legend>'
            '<label class="rev88-coche"><input type="checkbox" name="reglages"> Inclure les réglages du cabinet, et les secrets chiffrés par une phrase '
            'de passe (mots de passe, clés et jetons ; jamais en clair)</label>'
            '<label class="rev88-champ"><span>Phrase de passe (%d caractères au moins)</span><input type="password" name="phrase_reglages" '
            'autocomplete="new-password"></label><label class="rev88-champ"><span>Phrase de passe, à nouveau</span><input type="password" '
            'name="phrase_reglages_confirmation" autocomplete="new-password"></label><small class="ax-muted">Elle n’est gardée nulle part : sans elle, '
            'l’import ramène tout le reste et les secrets sont à ressaisir.</small></fieldset>') % PHRASE_MIN


def import_html(desk, prefix):
    from html import escape as e
    liste = ''.join('<option value="%s">%s (%d Mo)</option>' % (e(a['nom'], quote=True), e(a['nom']), max(1, round(a['taille'] / 1e6)))
                    for a in archives(desk))
    return ('<section class="ax-card dn128" id="import56128" data-dn128><h2>Importer des données et réglages</h2>'
            '<p class="ax-muted">Archive d’un export d’AxiorHub : vérification du manifeste, aperçu de ce qui sera ajouté ou remplacé, copie de sécurité '
            'de la base avant toute écriture. Rien n’est supprimé. Les gros exports se placent dans le dossier « %s » du poste.</p>'
            '<p><label>Archive de 20 Mo au plus <input type="file" accept=".zip" data-dn128-fichier></label> '
            '<button type="button" class="ax-btn ghost" data-dn128="deposer">Déposer</button></p>'
            '<p><label>Archive <select data-dn128-archive>%s</select></label> <label>Phrase de passe (si les secrets ont été exportés) '
            '<input type="password" data-dn128-phrase autocomplete="off"></label> <button type="button" class="ax-btn" data-dn128="apercu">Voir l’aperçu'
            '</button></p><div data-dn128-apercu hidden></div><p class="dn128-statut" role="status" aria-live="polite"></p></section>'
            '<script defer src="%s/static/v56128-donnees.js"></script>') % (
        DOSSIER, liste or '<option value="">aucune archive déposée</option>', e(prefix, quote=True))


def statiques():
    return {'/static/v56128-donnees.js': 'text/javascript'}


def allowed(role, method, api):
    reste = str(api or '').split('?', 1)[0]
    reste = reste[len(PREFIXE):].strip('/') if reste.startswith(PREFIXE) else ''
    if role != 'administrateur':
        return False
    return (method in ('GET', 'HEAD') and reste == 'archives') or (method == 'POST' and reste in ('deposer', 'apercu', 'importer'))


def _json(data, status='200 OK'):
    return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(data, ensure_ascii=False, default=str),
            'headers': [('Cache-Control', 'private, no-store')]}


def api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor
    acteur = actor(env)
    reste = str(name).split('?', 1)[0][len(PREFIXE):].strip('/')
    try:
        if not allowed(acteur[1], method, name):
            raise Stop('role_insuffisant' if acteur[1] != 'administrateur' else 'introuvable')
        if method in ('GET', 'HEAD'):
            return _json({'archives': archives(desk)})
        if reste == 'deposer':
            from .reversibilite5688 import _garde
            _garde(env, auth)
            longueur = int(env.get('CONTENT_LENGTH') or 0)
            if longueur > MAX_DEPOT:
                raise Stop('archive_trop_grande')
            return _json(deposer(desk, env['wsgi.input'].read(longueur)))
        from .web440 import check_post
        d = check_post(env, auth)
        if reste == 'apercu':
            return _json(apercu(desk, d.get('nom'), str(d.get('phrase') or '')))
        return _json(importer(desk, acteur[0], d.get('nom'), str(d.get('mode') or ''), str(d.get('phrase') or ''), d.get('confirmation'),
                              d.get('empreinte')))
    except Stop as ex:
        code = str(ex).split(':')[0]
        statut = {'role_insuffisant': '403 Forbidden', 'introuvable': '404 Not Found', 'archive_introuvable': '404 Not Found',
                  'apercu_perime': '409 Conflict', 'archive_trop_grande': '413 Payload Too Large'}
        return _json({'error': code, 'message': MESSAGES.get(code, 'Import impossible (%s).' % code)}, statut.get(code, '422 Unprocessable Entity'))
