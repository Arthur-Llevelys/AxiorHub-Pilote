"""5.6.121 (lot SG, SG5) : coffre de preuve par signature — document signé, empreintes, jetons d'horodatage, journal des identifications,
accusés et niveau de signature ; exportable en archive avec une notice de vérification hors d'AxiorHub.

- **Un coffre par signature** (``UNIQUE(origine, origine_id)``) : demande de signature (``signature56117`` : DocuSeal, prestataire qualifié,
  SignaturePDF) ou acte d'avocat électronique (``eacte56121``). Constitution par un geste de l'avocat (« Constituer la preuve ») : les fichiers
  signés et la preuve du prestataire sont RELUS dans la source de fichiers (mêmes droits, 404 neutre), copiés dans le coffre et figés par leur
  empreinte SHA-256 ; le journal des étapes de l'envoi et le relevé du prestataire forment le journal des identifications.
- **Écriture seule** : chaque fichier du coffre est créé une fois (création exclusive), jamais réécrit ni supprimé ; un nouvel horodatage
  ajoute un manifeste numéroté (``manifeste-N.json`` et son jeton). **Aucune suppression automatique**, aucune route de suppression.
- **Horodatage** (``horodatage56121``) : un jeton RFC 3161 par document signé (``<nom>.tsr``) puis un jeton du manifeste (liste de tous les
  éléments, empreintes, niveau, voie) : le dossier de preuve entier est daté.
- **Export** : archive ZIP (fichiers, manifestes, jetons, ``SHA256SUMS``, chaîne du prestataire, ``NOTICE-VERIFICATION.txt``) vérifiable avec
  des outils courants (``sha256sum``, ``openssl ts -verify``, lecteur PDF pour les signatures du prestataire) sans AxiorHub.
- **Vérification** : empreintes recalculées depuis les fichiers du coffre, jetons revérifiés (``horodatage56121.verifier``).
"""
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import uuid
import zipfile

from .common import Stop

DOSSIER = 'coffre-preuve-56121'
NATURES = {'document_signe': 'Document signé', 'document': 'Document remis', 'journal_audit': 'Journal d’audit ou certificat du prestataire',
           'journal_identifications': 'Journal des identifications', 'accuse': 'Accusé', 'jeton': 'Jeton d’horodatage', 'manifeste': 'Manifeste du dossier de preuve',
           'releve': 'Relevé du prestataire'}
HORODATABLES = ('document_signe', 'document')
ETATS = {'constitue': 'Constitué (non horodaté)', 'horodate': 'Horodaté', 'a_completer': 'À compléter (accusé attendu)'}
MAX_FICHIER = 50 * 1024 * 1024
MAX_ELEMENTS = 200
ROLES = ('administrateur', 'avocat', 'assistant')
MESSAGES = {
    'introuvable': 'Coffre de preuve introuvable.', 'role_insuffisant': 'Votre rôle ne permet pas cette action.',
    'signature_non_terminee': 'La signature n’est pas terminée : aucun document signé n’est encore rangé.',
    'aucun_document_signe': 'Aucun document signé n’a été trouvé : actualisez le suivi de la signature.',
    'fichier_trop_volumineux': 'Fichier trop volumineux pour le coffre (50 Mo au plus).',
    'trop_d_elements': 'Le coffre est plein (200 éléments).', 'nom_invalide': 'Nom de fichier refusé.',
    'controle_acces_indisponible': 'Contrôle des accès indisponible : rien n’a été fait.', 'stockage_injoignable': 'Stockage des fichiers injoignable : réessayez.',
    'coffre_altere': 'Un fichier du coffre ne correspond plus à son empreinte : signalez-le à l’administrateur (rien n’a été modifié par AxiorHub).',
    'rien_a_horodater': 'Tout est déjà horodaté.',
}
SCHEMA = '''
CREATE TABLE IF NOT EXISTS coffre_preuve56121(id TEXT PRIMARY KEY, origine TEXT NOT NULL, origine_id TEXT NOT NULL, dossier TEXT NOT NULL DEFAULT '',
  owner TEXT NOT NULL, titre TEXT NOT NULL DEFAULT '', voie TEXT NOT NULL DEFAULT '', prestataire TEXT NOT NULL DEFAULT '', niveau TEXT NOT NULL DEFAULT '',
  etat TEXT NOT NULL, cree_le TEXT NOT NULL, maj_le TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1, UNIQUE(origine, origine_id));
CREATE TABLE IF NOT EXISTS coffre_preuve56121_elements(coffre TEXT NOT NULL, rang INTEGER NOT NULL, nature TEXT NOT NULL, nom TEXT NOT NULL,
  fichier TEXT NOT NULL, sha256 TEXT NOT NULL, taille INTEGER NOT NULL, cible INTEGER NOT NULL DEFAULT -1, verification_json TEXT NOT NULL DEFAULT '{}',
  ajoute_le TEXT NOT NULL, PRIMARY KEY(coffre, rang));
CREATE INDEX IF NOT EXISTS coffre_preuve56121_dossier ON coffre_preuve56121(dossier);
'''
EXPORT = (('dossiers', 'coffres_de_preuve_de_signature', 'coffre_preuve56121', 'desk.sqlite3', 'dossier'),)
EXPORT_EXCLUES = (('coffre_preuve56121_elements', 'Éléments des coffres de preuve : exportés avec leurs fichiers, empreintes et jetons par l’archive de chaque coffre '
                   '(page « Signature électronique », « Exporter »).'),)
_PRET = set()


def message(code):
    code = str(code).split(':')[0]
    if code in MESSAGES:
        return MESSAGES[code]
    from . import horodatage56121 as H
    return H.message(code)


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def ensure_schema(desk):
    cle = (str(desk.c.get('state_dir')) if isinstance(getattr(desk, 'c', None), dict) else '', id(desk.db))
    if cle in _PRET:
        return
    if desk.db.in_transaction:
        desk.db.commit()
    desk.db.executescript(SCHEMA)
    desk.db.commit()
    if len(_PRET) > 256:
        _PRET.clear()
    _PRET.add(cle)


def _acteur(acteur):
    if isinstance(acteur, (tuple, list)) and len(acteur) == 2 and str(acteur[0] or '').strip() and acteur[1] in ROLES:
        return str(acteur[0]).strip()[:200], str(acteur[1])
    raise Stop('role_insuffisant')


def _racine(desk, cid):
    if not re.fullmatch(r'cp121-[0-9a-f]{20}', str(cid or '')):
        raise Stop('introuvable')
    return Path(str(desk.c['state_dir'])) / DOSSIER / cid


def _masques(desk, owner, role):
    from . import membres5650
    try:
        return set(membres5650.hidden_for(desk.c['state_dir'], owner, role)) | set(membres5650.viewer_hidden() or ())
    except Exception:   # noqa: BLE001 — registre illisible : refus, jamais un accès élargi
        raise Stop('controle_acces_indisponible') from None


def coffre(desk, acteur, cid):
    ensure_schema(desk)
    owner, role = _acteur(acteur)
    r = desk.db.execute('SELECT * FROM coffre_preuve56121 WHERE id=?', (str(cid or ''),)).fetchone()
    if r is None or (r['owner'] != owner and role != 'administrateur') or (r['dossier'] and r['dossier'] in _masques(desk, owner, role)):
        raise Stop('introuvable')
    return dict(r)


def elements(desk, cid):
    return [dict(x) for x in desk.db.execute('SELECT * FROM coffre_preuve56121_elements WHERE coffre=? ORDER BY rang', (cid,))]


def _nom_sur(nom):
    nom = PurePosixPath(str(nom or '').replace('\\', '/')).name
    nom = re.sub(r'[\x00-\x1f<>:"|?*]', '_', nom).strip(' .')[:150]
    if not nom:
        raise Stop('nom_invalide')
    return nom


def _ecrire(desk, cid, nom, octets):
    """Création exclusive dans le dossier du coffre ; un nom déjà pris reçoit « (2) », « (3) »… ; rend le nom sur disque."""
    d = _racine(desk, cid)
    d.mkdir(parents=True, exist_ok=True, mode=0o700)
    if d.is_symlink():
        raise Stop('stockage_injoignable')
    base = _nom_sur(nom)
    souche, ext = (base.rsplit('.', 1) + [''])[:2] if '.' in base else (base, '')
    for n in range(1, 60):
        essai = base if n == 1 else '%s (%d)%s' % (souche, n, ('.' + ext) if ext else '')
        try:
            fd = os.open(str(d / essai), os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_BINARY', 0), 0o600)
        except FileExistsError:
            continue
        with os.fdopen(fd, 'wb') as f:
            f.write(octets)
        return essai
    raise Stop('nom_invalide')


def ajouter(desk, cid, nature, nom, octets, cible=-1, verification=None):
    """Ajoute un élément (fichier créé une fois, empreinte gardée) ; rend son rang."""
    if nature not in NATURES:
        raise Stop('valeur_invalide')
    octets = bytes(octets or b'')
    if len(octets) > MAX_FICHIER:
        raise Stop('fichier_trop_volumineux')
    n = desk.db.execute('SELECT COUNT(*) FROM coffre_preuve56121_elements WHERE coffre=?', (cid,)).fetchone()[0]
    if n >= MAX_ELEMENTS:
        raise Stop('trop_d_elements')
    fichier = _ecrire(desk, cid, nom, octets)
    rang = (desk.db.execute('SELECT COALESCE(MAX(rang),-1) FROM coffre_preuve56121_elements WHERE coffre=?', (cid,)).fetchone()[0]) + 1
    desk.db.execute('INSERT INTO coffre_preuve56121_elements(coffre,rang,nature,nom,fichier,sha256,taille,cible,verification_json,ajoute_le) VALUES(?,?,?,?,?,?,?,?,?,?)',
                    (cid, rang, nature, _nom_sur(nom), fichier, _sha(octets), len(octets), int(cible),
                     json.dumps(verification or {}, ensure_ascii=False, sort_keys=True), _now()))
    desk.db.execute('UPDATE coffre_preuve56121 SET maj_le=?, version=version+1 WHERE id=?', (_now(), cid))
    desk.db.commit()
    return rang


def creer(desk, acteur, origine, origine_id, dossier='', titre='', voie='', prestataire='', niveau='', etat='constitue'):
    """Coffre d'une signature (un seul par origine) ; rend (coffre, cree)."""
    ensure_schema(desk)
    owner, role = _acteur(acteur)
    deja = desk.db.execute('SELECT id FROM coffre_preuve56121 WHERE origine=? AND origine_id=?', (origine, origine_id)).fetchone()
    if deja:
        return coffre(desk, (owner, role), deja['id']), False
    cid = 'cp121-' + uuid.uuid4().hex[:20]
    desk.db.execute('INSERT INTO coffre_preuve56121(id,origine,origine_id,dossier,owner,titre,voie,prestataire,niveau,etat,cree_le,maj_le) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                    (cid, origine, origine_id, dossier or '', owner, str(titre or '')[:200], voie, prestataire, str(niveau or '')[:200], etat, _now(), _now()))
    desk.db.commit()
    desk.audit('coffre_preuve56121_cree', {'coffre': cid, 'origine': origine, 'voie': voie})
    return coffre(desk, (owner, role), cid), True


# ================================================================================================ constitution depuis une demande de signature
def _lire_source(desk, auth, acteur, source, chemin):
    from . import fichiers56103 as FI
    try:
        s, ch = FI.ouvrir(desk, auth, acteur, source, chemin)
        return s.lire(ch, MAX_FICHIER)
    except Stop as ex:
        code = str(ex).split(':')[0]
        raise Stop(code if code in ('controle_acces_indisponible', 'stockage_injoignable', 'fichier_trop_volumineux') else 'introuvable') from None


def _journal_identifications(desk, demande, fichiers, releves):
    """Signataires et mode d'identification, étapes de l'envoi (journal des opérations), événements relevés chez le prestataire."""
    from . import connexions5652 as cx
    etapes = []
    for op in dict.fromkeys(f['operation'] for f in fichiers if f['operation'] and not f['operation'].startswith('sp:')):
        for s in cx.steps(desk, op):
            etapes.append({'operation': op, 'etape': s['step'], 'reference_distante': s['remote_id'], 'detail': s['detail'], 'le': s['at']})
    signataires = json.loads(demande.get('signataires_json') or '[]')
    mode = {'docuseal': 'code à usage unique envoyé à l’adresse électronique du signataire (DocuSeal)',
            'youtrust': 'code à usage unique (Yousign, selon le niveau choisi)', 'docusign': 'selon le réglage du compte DocuSign',
            'certificat24': 'lien envoyé à l’adresse du signataire (Certificate24)', 'documenso': 'lien envoyé à l’adresse du signataire (Documenso)',
            'signaturepdf': 'lien adressé par l’avocat (SignaturePDF)'}.get(demande['prestataire'], '')
    return {'demande': demande['id'], 'prestataire': demande['prestataire'], 'niveau': json.loads(demande.get('options_json') or '{}').get('niveau', ''),
            'identification': mode, 'signataires': [{'prenom': s.get('prenom', ''), 'nom': s.get('nom', ''), 'courriel': s.get('courriel', '')} for s in signataires],
            'etapes_envoi': etapes, 'releves_prestataire': releves, 'releve_le': _now()}


def constituer_depuis_signature(desk, auth, acteur, demande_id):
    """« Constituer la preuve » d'une demande terminée : documents signés, preuve du prestataire, journal des identifications, niveau."""
    from . import signature56117 as S
    acteur = _acteur(acteur)
    d = S._demande(desk, acteur, demande_id)
    fichiers = S._fichiers(desk, d['id'])
    signes = [f for f in fichiers if f['signe_chemin']]
    if not signes:
        raise Stop('signature_non_terminee' if d['etat'] in ('envoyee', 'partielle', 'preparee') else 'aucun_document_signe')
    opts = json.loads(d['options_json'] or '{}')
    voie = 'docuseal' if d['prestataire'] == 'docuseal' else ('signaturepdf' if d['prestataire'] == 'signaturepdf' else 'prestataire')
    c, cree = creer(desk, acteur, 'signature56117', d['id'], d['dossier'], d['titre'], voie, S.LIBELLES.get(d['prestataire'], d['prestataire']), opts.get('niveau', ''))
    if not cree and elements(desk, c['id']):
        return etat(desk, acteur, c['id'])
    releves, vus = [], set()
    for f in signes:
        ajouter(desk, c['id'], 'document_signe', PurePosixPath(f['signe_chemin']).name, _lire_source(desk, auth, acteur, f['source'], f['signe_chemin']))
        if f['preuve_chemin'] and f['preuve_chemin'] not in vus:
            vus.add(f['preuve_chemin'])
            brut = _lire_source(desk, auth, acteur, f['source'], f['preuve_chemin'])
            nature = 'releve' if f['preuve_chemin'].lower().endswith('.json') else 'journal_audit'
            ajouter(desk, c['id'], nature, PurePosixPath(f['preuve_chemin']).name, brut)
            if nature == 'releve':
                try:
                    releves.append(json.loads(brut.decode('utf-8')))
                except (ValueError, UnicodeDecodeError):
                    pass
    journal = _journal_identifications(desk, d, fichiers, releves)
    ajouter(desk, c['id'], 'journal_identifications', 'journal-identifications.json', json.dumps(journal, ensure_ascii=False, indent=2).encode('utf-8'))
    desk.audit('coffre_preuve56121_constitue', {'coffre': c['id'], 'documents': len(signes)})
    return etat(desk, acteur, c['id'])


def ajouter_accuse(desk, acteur, cid, nom, octets):
    acteur = _acteur(acteur)
    c = coffre(desk, acteur, cid)
    rang = ajouter(desk, c['id'], 'accuse', nom, octets)
    if c['etat'] == 'a_completer':
        desk.db.execute("UPDATE coffre_preuve56121 SET etat='constitue', maj_le=? WHERE id=?", (_now(), c['id']))
        desk.db.commit()
    desk.audit('coffre_preuve56121_accuse', {'coffre': c['id'], 'rang': rang})
    return etat(desk, acteur, c['id'])


# ================================================================================================ horodatage, manifeste
def _lire_element(desk, cid, el):
    p = _racine(desk, cid) / el['fichier']
    if p.is_symlink() or not p.is_file():
        raise Stop('coffre_altere')
    data = p.read_bytes()
    if _sha(data) != el['sha256']:
        raise Stop('coffre_altere')
    return data


def manifeste(desk, c, els):
    return {'format': 'axiorhub-coffre-preuve/1', 'coffre': c['id'], 'titre': c['titre'], 'voie': c['voie'], 'prestataire': c['prestataire'],
            'niveau_de_signature': c['niveau'], 'origine': c['origine'], 'reference': c['origine_id'], 'etabli_le': _now(),
            'elements': [{'rang': x['rang'], 'nature': x['nature'], 'libelle': NATURES.get(x['nature'], x['nature']), 'fichier': x['fichier'],
                          'sha256': x['sha256'], 'taille': x['taille'], 'horodate': x['cible']} for x in els]}


def horodater(desk, acteur, cid):
    """Un jeton par document signé non encore horodaté, puis un jeton du manifeste (dossier de preuve entier). Geste de l'avocat."""
    from . import horodatage56121 as H
    acteur = _acteur(acteur)
    c = coffre(desk, acteur, cid)
    H.politique_sortie(desk, acteur, c['dossier'])                 # avant toute tentative : réglage, local strict, registre, dossier
    els = elements(desk, c['id'])
    faits = {x['cible'] for x in els if x['nature'] == 'jeton'}
    a_faire = [x for x in els if x['nature'] in HORODATABLES and x['rang'] not in faits]
    if not a_faire and any(x['nature'] == 'manifeste' for x in els) and c['etat'] == 'horodate':
        raise Stop('rien_a_horodater')
    for x in a_faire:
        data = _lire_element(desk, c['id'], x)
        out = H.horodater(desk, acteur, hashlib.sha256(data).digest(), c['dossier'])
        ajouter(desk, c['id'], 'jeton', x['fichier'] + '.tsr', out['jeton'], cible=x['rang'], verification=out['verification'])
    els = elements(desk, c['id'])
    n = sum(1 for x in els if x['nature'] == 'manifeste') + 1
    texte = json.dumps(manifeste(desk, c, els), ensure_ascii=False, indent=2).encode('utf-8')
    rang = ajouter(desk, c['id'], 'manifeste', 'manifeste-%d.json' % n, texte)
    out = H.horodater(desk, acteur, hashlib.sha256(texte).digest(), c['dossier'])
    fichier = elements(desk, c['id'])[-1]['fichier']
    ajouter(desk, c['id'], 'jeton', fichier + '.tsr', out['jeton'], cible=rang, verification=out['verification'])
    desk.db.execute("UPDATE coffre_preuve56121 SET etat='horodate', maj_le=? WHERE id=?", (_now(), c['id']))
    desk.db.commit()
    desk.audit('coffre_preuve56121_horodate', {'coffre': c['id'], 'jetons': len(a_faire) + 1})
    return etat(desk, acteur, c['id'])


def verifier(desk, acteur, cid):
    """Empreintes recalculées et jetons revérifiés ; rien n'est modifié."""
    from . import horodatage56121 as H
    acteur = _acteur(acteur)
    c = coffre(desk, acteur, cid)
    els = elements(desk, c['id'])
    par_rang = {x['rang']: x for x in els}
    ancres = H.ancres(desk)
    lignes = []
    for x in els:
        try:
            data = _lire_element(desk, c['id'], x)
            ok, detail = True, ''
        except Stop:
            data, ok, detail = None, False, 'empreinte différente ou fichier absent'
        if ok and x['nature'] == 'jeton' and x['cible'] in par_rang:
            try:
                cible = _lire_element(desk, c['id'], par_rang[x['cible']])
                v = H.verifier(data, hashlib.sha256(cible).digest(), ancres)
                ok, detail = v['niveau'] != 'echec', H.resume(v)
            except Stop:
                ok, detail = False, 'jeton illisible ou document absent'
        lignes.append({'rang': x['rang'], 'fichier': x['fichier'], 'nature': NATURES.get(x['nature'], x['nature']), 'ok': ok, 'detail': detail})
    desk.audit('coffre_preuve56121_verifie', {'coffre': c['id'], 'ok': all(x['ok'] for x in lignes)})
    return {'coffre': c['id'], 'ok': all(x['ok'] for x in lignes), 'lignes': lignes,
            'message': 'Coffre intact : empreintes et jetons vérifiés.' if all(x['ok'] for x in lignes) else MESSAGES['coffre_altere']}


# ================================================================================================ export
NOTICE = '''NOTICE DE VÉRIFICATION — coffre de preuve de signature (AxiorHub Pilote)
=====================================================================

Ce dossier se vérifie SANS AxiorHub, avec des outils courants.

Contenu
-------
- les documents signés (PDF) et, le cas échéant, le journal d’audit ou le certificat remis par le prestataire de signature ;
- journal-identifications.json : signataires, mode d’identification, étapes de l’envoi et événements relevés chez le prestataire ;
- les accusés éventuels ;
- un fichier « .tsr » par document horodaté : jeton d’horodatage RFC 3161 (réponse du prestataire d’horodatage, format DER) ;
- manifeste-N.json : liste de tous les éléments avec leur empreinte SHA-256, la voie et le niveau de signature ; son propre jeton
  « manifeste-N.json.tsr » date le dossier de preuve entier ;
- SHA256SUMS : empreinte de chaque fichier ;
- chaine-horodateur.pem (si le cabinet l’a réglée) : certificats du prestataire d’horodatage.

1. Intégrité des fichiers
   Linux ou macOS :      sha256sum -c SHA256SUMS        (macOS : shasum -a 256 -c SHA256SUMS)
   Windows (PowerShell) : Get-FileHash -Algorithm SHA256 <fichier>   puis comparer avec la ligne de SHA256SUMS

2. Jetons d’horodatage (OpenSSL 1.1 ou plus récent)
   openssl ts -reply -in "<fichier>.tsr" -text                       (date, politique, numéro de série du jeton)
   openssl ts -verify -data "<fichier>" -in "<fichier>.tsr" -CAfile chaine-horodateur.pem
   « Verification: OK » prouve que le fichier existait sous cette forme exacte à la date du jeton. Sans chaine-horodateur.pem, récupérez
   la chaîne de certificats du prestataire sur la liste de confiance de l’Union européenne (https://eidas.ec.europa.eu/efda/tl-browser/).
   La révocation du certificat du prestataire se vérifie en ligne (liste de révocation ou OCSP indiquées dans son certificat).

3. Signatures des documents
   Ouvrez chaque PDF signé dans un lecteur qui affiche les signatures (Adobe Acrobat Reader : panneau « Signatures » ;
   Linux : pdfsig <document.pdf>). Le niveau de signature (simple, avancée ou qualifiée) indiqué dans le manifeste est celui choisi par
   l’avocat et annoncé par le prestataire ; une signature « qualifiée » se contrôle aussi sur https://ec.europa.eu/digital-building-blocks/DSS/webapp-demo/validation.

4. Ce que ce dossier ne prouve pas seul
   - le consentement des signataires résulte du procédé du prestataire (journal d’audit, identification) : lisez son journal ;
   - un jeton d’horodatage prouve l’existence d’un fichier à une date, pas son contenu juridique.
'''


# 5.6.121 (lot QC) : la liste de confiance et le service de validation de l'Union européenne (eIDAS) ne sont cités que pour le droit français ;
# pour tout autre droit, la notice reste neutre (la chaîne du prestataire se demande au prestataire d'horodatage).
_EIDAS_LISTE = '''la chaîne de certificats du prestataire sur la liste de confiance de l’Union européenne (https://eidas.ec.europa.eu/efda/tl-browser/).'''
_NEUTRE_LISTE = '''la chaîne de certificats auprès du prestataire d’horodatage (page de ses certificats ou de sa politique d’horodatage).'''
_EIDAS_VALIDATION = '''l’avocat et annoncé par le prestataire ; une signature « qualifiée » se contrôle aussi sur https://ec.europa.eu/digital-building-blocks/DSS/webapp-demo/validation.'''
_NEUTRE_VALIDATION = '''l’avocat et annoncé par le prestataire ; le journal d’audit du prestataire indique le mode d’identification des signataires.'''


def notice(droit='FR'):
    """Notice de vérification du coffre : renvois eIDAS pour le droit français seulement, formulation neutre pour tout autre droit."""
    if droit == 'FR':
        return NOTICE
    return NOTICE.replace(_EIDAS_LISTE, _NEUTRE_LISTE).replace(_EIDAS_VALIDATION, _NEUTRE_VALIDATION)


def exporter(desk, acteur, cid):
    """(nom, octets) de l'archive ZIP du coffre ; lecture seule (rien n'est modifié ni supprimé)."""
    from . import horodatage56121 as H
    acteur = _acteur(acteur)
    c = coffre(desk, acteur, cid)
    els = elements(desk, c['id'])
    buf = io.BytesIO()
    sommes = []
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        for x in els:
            data = _lire_element(desk, c['id'], x)
            z.writestr(x['fichier'], data)
            sommes.append('%s  %s' % (x['sha256'], x['fichier']))
        pem = H.chaine_pem(desk)
        if pem:
            z.writestr('chaine-horodateur.pem', pem)
            sommes.append('%s  %s' % (_sha(pem.encode('ascii')), 'chaine-horodateur.pem'))
        z.writestr('SHA256SUMS', '\n'.join(sommes) + '\n')
        from .vocabulaire_qc56120 import droit_retenu
        z.writestr('NOTICE-VERIFICATION.txt', notice(droit_retenu(desk, c['dossier'])))
    desk.audit('coffre_preuve56121_exporte', {'coffre': c['id'], 'elements': len(els)})
    nom = 'preuve-%s.zip' % re.sub(r'[^A-Za-z0-9_-]+', '-', c['titre'] or c['id'])[:60].strip('-')
    return nom or 'preuve.zip', buf.getvalue()


# ================================================================================================ lecture pour l'écran
def etat(desk, acteur, cid):
    from . import horodatage56121 as H
    c = coffre(desk, acteur, cid)
    els = elements(desk, c['id'])
    par_cible = {x['cible']: x for x in els if x['nature'] == 'jeton'}
    lignes = []
    for x in els:
        v = json.loads(par_cible[x['rang']]['verification_json']) if x['rang'] in par_cible else None
        lignes.append({'rang': x['rang'], 'nature': x['nature'], 'libelle': NATURES.get(x['nature'], x['nature']), 'fichier': x['fichier'], 'sha256': x['sha256'],
                       'taille': x['taille'], 'horodatage': H.resume(v) if v else ('' if x['nature'] not in HORODATABLES + ('manifeste',) else 'Non horodaté.')})
    return {'coffre': c['id'], 'titre': c['titre'], 'voie': c['voie'], 'prestataire': c['prestataire'], 'niveau': c['niveau'], 'etat': c['etat'],
            'etat_libelle': ETATS.get(c['etat'], c['etat']), 'dossier': c['dossier'], 'elements': lignes, 'cree_le': c['cree_le'], 'origine': c['origine'],
            'origine_id': c['origine_id']}


def coffres(desk, acteur, dossier='', limite=30):
    ensure_schema(desk)
    owner, role = _acteur(acteur)
    masques = _masques(desk, owner, role)
    sql, p = 'SELECT id FROM coffre_preuve56121 WHERE 1=1', []
    if role != 'administrateur':
        sql += ' AND owner=?'
        p.append(owner)
    if dossier:
        sql += ' AND dossier=?'
        p.append(dossier)
    out = []
    for r in desk.db.execute(sql + ' ORDER BY cree_le DESC LIMIT ?', p + [int(limite)]).fetchall():
        try:
            c = coffre(desk, (owner, role), r['id'])
        except Stop:
            continue
        if c['dossier'] in masques:
            continue
        out.append(etat(desk, (owner, role), r['id']))
    return out


def de_origine(desk, origine, origine_id):
    ensure_schema(desk)
    r = desk.db.execute('SELECT id FROM coffre_preuve56121 WHERE origine=? AND origine_id=?', (origine, origine_id)).fetchone()
    return r['id'] if r else ''
