"""5.6.129 (lot B, étape 5) : OpenPGP/MIME (RFC 3156) par GnuPG — aucune cryptographie écrite ici.

Interface du dossier technique (§ 10.2) : ``peut_chiffrer(destinataires)``, ``signer``, ``chiffrer``, ``dechiffrer``, ``verifier``.

**GnuPG seul fait la cryptographie** : AxiorHub appelle le programme ``gpg`` (Gpg4win sous Windows, GnuPG de la distribution sous Linux et
macOS ; chemin forcé possible par ``AXIORHUB_GPG``) avec un trousseau propre au cabinet (``<état>/gnupg56129``, droits 0700). Sans GnuPG,
l'écran le dit et rien n'est chiffré ni signé — jamais de repli en clair quand le chiffrement est demandé.

**Confiance** : une clé publique importée n'est utilisée qu'après **validation de son empreinte** par l'administrateur ou l'avocat
(lue avec le correspondant par un autre canal). Avant chaque usage, GnuPG relit la clé : révoquée, expirée, désactivée ou sans usage de
chiffrement → refus. Le modèle de confiance de GnuPG n'intervient pas : seule la validation du cabinet compte (``--trust-model always``
appliqué aux SEULES empreintes validées, désignées par leur empreinte complète, jamais par une adresse).

**Destinataires en copie cachée** : chiffrés avec ``--hidden-recipient`` (aucun identifiant de clé dans le message) : les autres
destinataires ne peuvent pas savoir qui d'autre peut lire. L'identité qui envoie est ajoutée (copie lisible dans Envoyés).

**Clé privée** (signature, déchiffrement) : importée dans le trousseau, protégée par sa phrase de passe ; la phrase est rangée au coffre
du poste (``vault/pgp56129``), jamais en base, jamais affichée. Un message déchiffré n'est jamais analysé automatiquement (§ 10.3) :
``dechiffrer`` n'est appelé que sur un geste de lecture.
"""
from datetime import datetime, timezone
import email
from email import policy
import os
from pathlib import Path
import re
import shutil
import subprocess
import uuid

from .common import Stop

EN_TETE = 'X-AxiorHub-PGP'
OPTIONS = ('aucun', 'signer', 'chiffrer', 'signer_chiffrer')
DELAI = 60
MAX_CLE = 200_000
SCHEMA = '''CREATE TABLE IF NOT EXISTS pgp56129_cles(empreinte TEXT NOT NULL, courriel TEXT NOT NULL, nature TEXT NOT NULL, compte TEXT NOT NULL DEFAULT '',
  secret TEXT NOT NULL DEFAULT '', valide_par TEXT NOT NULL DEFAULT '', valide_le TEXT NOT NULL DEFAULT '', importe_le TEXT NOT NULL,
  PRIMARY KEY(empreinte, courriel, nature))'''
EXPORT = (('reglages', 'cles_openpgp', 'pgp56129_cles', 'desk.sqlite3', None),)
ROLES = ('administrateur', 'avocat')
MESSAGES = {
    'pgp_indisponible': 'GnuPG n’est pas installé sur ce poste (Gpg4win sous Windows) : rien n’est chiffré ni signé.',
    'pgp_option_invalide': 'Option OpenPGP inconnue.',
    'pgp_cle_illisible': 'Clé OpenPGP illisible : collez le bloc « BEGIN PGP PUBLIC KEY BLOCK » complet.',
    'pgp_cle_destinataire_absente': 'Aucune clé OpenPGP validée et en vigueur pour %s : rien n’est parti (jamais d’envoi en clair à la place).',
    'pgp_cle_inutilisable': 'La clé OpenPGP de %s est révoquée, expirée ou ne permet pas de chiffrer : rien n’est parti.',
    'pgp_identite_absente': 'Aucune clé privée OpenPGP pour l’adresse d’envoi : la signature est impossible, rien n’est parti.',
    'pgp_et_smime': 'Choisissez OpenPGP ou S/MIME, pas les deux.',
    'pgp_echec': 'GnuPG a refusé l’opération : rien n’est parti.',
    'pgp_empreinte_inconnue': 'Empreinte inconnue dans le trousseau du cabinet.',
    'role_insuffisant': 'Votre rôle ne permet pas cette action.',
}


def message(code, detail=''):
    base = MESSAGES.get(code, code)
    return base % detail if '%s' in base else base


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def schema(desk):
    desk.db.execute(SCHEMA)


# ---------------------------------------------------------------------------------------------------------------- GnuPG
def binaire():
    """Programme ``gpg`` : ``AXIORHUB_GPG``, puis le PATH, puis les emplacements habituels de Gpg4win et de Homebrew."""
    force = os.environ.get('AXIORHUB_GPG', '')
    if force and Path(force).is_file():
        return force
    trouve = shutil.which('gpg') or shutil.which('gpg2')
    if trouve:
        return trouve
    for p in (r'C:\Program Files (x86)\GnuPG\bin\gpg.exe', r'C:\Program Files\GnuPG\bin\gpg.exe', '/opt/homebrew/bin/gpg', '/usr/local/bin/gpg'):
        if Path(p).is_file():
            return p
    return ''


def disponible():
    return bool(binaire())


def _chemin(gpg, chemin):
    """GnuPG de MSYS (celui de Git pour Windows) attend un chemin « /c/... » ; Gpg4win et les autres, le chemin natif."""
    chemin = str(chemin)
    if os.name == 'nt' and re.search(r'[\\/]usr[\\/]bin[\\/]gpg', gpg, re.I) and re.match(r'^[A-Za-z]:', chemin):
        return '/' + chemin[0].lower() + chemin[2:].replace('\\', '/')
    return chemin


def dossier(desk):
    p = Path(desk.c['state_dir']) / 'gnupg56129'
    p.mkdir(parents=True, exist_ok=True, mode=0o700)
    return p


def _gpg(desk, args, entree=b'', phrase=None):
    """Appel de GnuPG en mode lot ; rend (sortie, journal d'état). Échec : ``pgp_echec`` (le texte de GnuPG n'est pas montré tel quel)."""
    gpg = binaire()
    if not gpg:
        raise Stop('pgp_indisponible')
    base = [gpg, '--homedir', _chemin(gpg, dossier(desk)), '--batch', '--no-tty', '--quiet', '--status-fd', '2']
    if phrase is not None:
        base += ['--pinentry-mode', 'loopback', '--passphrase-fd', '0']
        entree = phrase.encode('utf-8') + b'\n' + (entree or b'')
    try:
        r = subprocess.run(base + list(args), input=entree, capture_output=True, timeout=DELAI)
    except (OSError, subprocess.TimeoutExpired):
        raise Stop('pgp_echec') from None
    etat = r.stderr.decode('utf-8', 'replace')
    if r.returncode != 0:
        raise Stop('pgp_echec')
    return r.stdout, etat


def cles(desk, secretes=False):
    """Clés du trousseau, relues par GnuPG : ``{empreinte: {validite, expire, usages, courriels}}`` (format ``--with-colons``)."""
    sortie, _e = _gpg(desk, ['--with-colons', '--fixed-list-mode', '--list-secret-keys' if secretes else '--list-keys'])
    out, courante = {}, None
    for ligne in sortie.decode('utf-8', 'replace').splitlines():
        f = ligne.split(':')
        if f[0] in ('pub', 'sec'):
            courante = {'validite': f[1], 'expire': f[6], 'usages': f[11] if len(f) > 11 else '', 'courriels': []}
        elif f[0] == 'fpr' and courante is not None and 'empreinte' not in courante:
            courante['empreinte'] = f[9]
            out[f[9]] = courante
        elif f[0] == 'uid' and courante is not None:
            courante['courriels'] += [m.lower() for m in re.findall(r'<([^<>\s]+@[^<>\s]+)>', f[9])]
    return out


def _utilisable(cle, usage='E'):
    """Ni révoquée (r), ni expirée (e), ni désactivée (d), ni invalide (i, n) ; usage global (E chiffrer, S signer) présent."""
    return cle['validite'] not in ('r', 'e', 'd', 'i', 'n') and usage in cle['usages']


# ---------------------------------------------------------------------------------------------------------------- trousseau du cabinet
def importer(desk, acteur, texte):
    """Import d'une clé publique : rangée « à valider » ; jamais utilisée avant la validation de son empreinte."""
    if acteur[1] not in ROLES:
        raise Stop('role_insuffisant')
    texte = str(texte or '')
    if len(texte) > MAX_CLE or 'BEGIN PGP PUBLIC KEY BLOCK' not in texte or 'PRIVATE KEY' in texte:
        raise Stop('pgp_cle_illisible')
    _s, etat = _gpg(desk, ['--import'], texte.encode('utf-8'))
    empreintes = re.findall(r'\[GNUPG:\] IMPORT_OK \d+ ([0-9A-F]{40,64})', etat)
    if not empreintes:
        raise Stop('pgp_cle_illisible')
    connues = cles(desk)
    schema(desk)
    for fpr in dict.fromkeys(empreintes):
        for courriel in (connues.get(fpr) or {}).get('courriels') or []:
            desk.db.execute("INSERT OR IGNORE INTO pgp56129_cles(empreinte, courriel, nature, importe_le) VALUES(?,?,'publique',?)", (fpr, courriel, _now()))
    desk.db.commit()
    desk.audit('pgp56129_import', {'cles': len(set(empreintes))})
    return {'empreintes': sorted(set(empreintes)), 'message': 'Clé importée : vérifiez son empreinte avec le correspondant, puis validez-la.'}


def valider(desk, acteur, empreinte):
    """Validation de l'empreinte par le cabinet (lue avec le correspondant par un autre canal)."""
    if acteur[1] not in ROLES:
        raise Stop('role_insuffisant')
    schema(desk)
    empreinte = re.sub(r'\s+', '', str(empreinte or '')).upper()
    n = desk.db.execute("UPDATE pgp56129_cles SET valide_par=?, valide_le=? WHERE empreinte=? AND nature='publique'",
                        (str(acteur[0])[:120], _now(), empreinte)).rowcount
    if not n:
        raise Stop('pgp_empreinte_inconnue')
    desk.db.commit()
    desk.audit('pgp56129_validation', {'empreinte': empreinte[-16:]})
    return {'message': 'Empreinte validée : cette clé peut servir à chiffrer.'}


def importer_privee(desk, acteur, texte, phrase, compte=''):
    """Clé privée de l'identité d'envoi (signature, déchiffrement) : importée au trousseau, phrase au coffre (jamais en base)."""
    if acteur[1] != 'administrateur':
        raise Stop('role_insuffisant')
    texte = str(texte or '')
    if len(texte) > MAX_CLE or 'BEGIN PGP PRIVATE KEY BLOCK' not in texte:
        raise Stop('pgp_cle_illisible')
    _s, etat = _gpg(desk, ['--import'], texte.encode('utf-8'), phrase=str(phrase or ''))
    empreintes = list(dict.fromkeys(re.findall(r'\[GNUPG:\] IMPORT_OK \d+ ([0-9A-F]{40,64})', etat)))
    if not empreintes:
        raise Stop('pgp_cle_illisible')
    return _ranger_privee(desk, acteur, empreintes[0], str(phrase or ''), compte)


def _ranger_privee(desk, acteur, empreinte, phrase, compte=''):
    from .vault567 import write
    coffre = Path(desk.c['state_dir']) / 'vault' / 'pgp56129'
    coffre.mkdir(parents=True, exist_ok=True, mode=0o700)
    chemin = coffre / ('%s.secret' % uuid.uuid4().hex)
    write(chemin, phrase)
    schema(desk)
    courriels = (cles(desk, secretes=True).get(empreinte) or {}).get('courriels') or []
    for courriel in courriels:
        desk.db.execute("INSERT OR REPLACE INTO pgp56129_cles(empreinte, courriel, nature, compte, secret, valide_par, valide_le, importe_le) "
                        "VALUES(?,?,'privee',?,?,?,?,?)", (empreinte, courriel, str(compte), str(chemin), str(acteur[0])[:120], _now(), _now()))
    desk.db.commit()
    desk.audit('pgp56129_cle_privee', {'empreinte': empreinte[-16:], 'courriels': len(courriels)})
    return {'empreinte': empreinte, 'message': 'Clé privée installée pour %s ; sa phrase de passe est rangée au coffre de ce poste.' % ', '.join(courriels)}


def _cle_validee(desk, adresse, usage='E'):
    """Empreinte validée et utilisable pour ``adresse`` (relue par GnuPG à chaque usage), ou le motif du refus."""
    schema(desk)
    lignes = desk.db.execute("SELECT empreinte FROM pgp56129_cles WHERE courriel=? AND nature='publique' AND valide_le<>''",
                             (str(adresse).lower(),)).fetchall()
    if not lignes:
        return None, 'pgp_cle_destinataire_absente'
    trousseau = cles(desk)
    for (fpr,) in lignes:
        if fpr in trousseau and _utilisable(trousseau[fpr], usage):
            return fpr, ''
    return None, 'pgp_cle_inutilisable'


def peut_chiffrer(desk, destinataires):
    """Adresses sans clé validée et utilisable (liste vide : chiffrement possible pour tous)."""
    if not disponible():
        return list(destinataires)
    return [a for a in dict.fromkeys(str(x).lower() for x in destinataires) if not _cle_validee(desk, a)[0]]


def _identite(desk, adresse):
    schema(desk)
    row = desk.db.execute("SELECT empreinte, secret FROM pgp56129_cles WHERE courriel=? AND nature='privee'", (str(adresse).lower(),)).fetchone()
    if not row:
        raise Stop('pgp_identite_absente')
    from .common import read_secret
    return row[0], read_secret(row[1])


# ---------------------------------------------------------------------------------------------------------------- MIME (RFC 3156)
def _frontiere():
    return '=_axh129_%s' % uuid.uuid4().hex


def signer(desk, msg, adresse):
    """``multipart/signed`` (``application/pgp-signature``, signature détachée sur l'entité intérieure telle que transmise)."""
    from .smime56127 import _recomposer, _separer
    exterieurs, interieur = _separer(msg)
    interieur = re.sub(rb'\r?\n', b'\r\n', interieur)
    fpr, phrase = _identite(desk, adresse)
    sig, _e = _gpg(desk, ['--armor', '--detach-sign', '--digest-algo', 'SHA256', '--local-user', fpr], interieur, phrase=phrase)
    f = _frontiere().encode()
    corps = (b'Content-Type: multipart/signed; micalg=pgp-sha256; protocol="application/pgp-signature"; boundary="' + f + b'"\r\n\r\n'
             + b'--' + f + b'\r\n' + interieur + b'\r\n--' + f + b'\r\n'
             + b'Content-Type: application/pgp-signature; name="signature.asc"\r\nContent-Disposition: attachment; filename="signature.asc"\r\n\r\n'
             + re.sub(rb'\r?\n', b'\r\n', sig) + b'\r\n--' + f + b'--\r\n')
    return _recomposer(exterieurs, corps)


def chiffrer(desk, msg, visibles, caches, expediteur=''):
    """``multipart/encrypted`` ; ``caches`` (copie cachée) : ``--hidden-recipient`` — aucun identifiant de leur clé dans le message."""
    from .smime56127 import _recomposer, _separer
    exterieurs, interieur = _separer(msg)
    args = ['--armor', '--encrypt', '--trust-model', 'always']
    for liste, option in ((visibles, '--recipient'), (caches, '--hidden-recipient')):
        for a in dict.fromkeys(str(x).lower() for x in liste):
            fpr, motif = _cle_validee(desk, a)
            if not fpr:
                raise Stop('%s:%s' % (motif, a))
            args += [option, fpr]
    if expediteur:   # copie lisible par le cabinet dans Envoyés (sa propre clé, si elle existe)
        try:
            args += ['--hidden-recipient', _identite(desk, expediteur)[0]]
        except Stop:
            pass
    chiffre, _e = _gpg(desk, args, re.sub(rb'\r?\n', b'\r\n', interieur))
    f = _frontiere().encode()
    corps = (b'Content-Type: multipart/encrypted; protocol="application/pgp-encrypted"; boundary="' + f + b'"\r\n\r\n'
             + b'--' + f + b'\r\nContent-Type: application/pgp-encrypted\r\nContent-Description: PGP/MIME version\r\n\r\nVersion: 1\r\n\r\n'
             + b'--' + f + b'\r\nContent-Type: application/octet-stream; name="encrypted.asc"\r\nContent-Disposition: inline; filename="encrypted.asc"\r\n\r\n'
             + re.sub(rb'\r?\n', b'\r\n', chiffre) + b'\r\n--' + f + b'--\r\n')
    return _recomposer(exterieurs, corps)


def dechiffrer(desk, brut, adresse):
    """Geste de lecture seulement (jamais d'analyse automatique d'un message déchiffré) : entité intérieure en octets."""
    msg = email.message_from_bytes(brut, policy=policy.SMTP)
    if msg.get_content_type() != 'multipart/encrypted':
        raise Stop('pgp_echec')
    parties = list(msg.iter_parts())
    if len(parties) != 2:
        raise Stop('pgp_echec')
    _fpr, phrase = _identite(desk, adresse)
    clair, _e = _gpg(desk, ['--decrypt'], parties[1].get_payload(decode=True) or b'', phrase=phrase)
    return clair


def verifier(desk, brut):
    """Signature d'un ``multipart/signed`` : ``{'valide', 'empreinte', 'validee'}`` (validee : empreinte validée par le cabinet)."""
    import tempfile
    msg = email.message_from_bytes(brut, policy=policy.SMTP)
    m = re.search(rb'boundary="?([^";\r\n]+)"?', brut)
    if msg.get_content_type() != 'multipart/signed' or not m:
        return {'valide': False, 'empreinte': '', 'validee': False}
    f = b'--' + m.group(1)
    morceaux = brut.split(f)
    if len(morceaux) < 3:
        return {'valide': False, 'empreinte': '', 'validee': False}
    signe = morceaux[1][2:] if morceaux[1].startswith(b'\r\n') else morceaux[1].lstrip(b'\n')
    signe = signe[:-2] if signe.endswith(b'\r\n') else signe
    sig = email.message_from_bytes(morceaux[2].lstrip(b'\r\n'), policy=policy.SMTP).get_payload(decode=True) or b''
    with tempfile.TemporaryDirectory() as d:
        ps, pd = Path(d) / 'sig.asc', Path(d) / 'donnees'
        ps.write_bytes(sig)
        pd.write_bytes(signe)
        gpg = binaire()
        try:
            _s, etat = _gpg(desk, ['--verify', _chemin(gpg, ps), _chemin(gpg, pd)])
        except Stop:
            return {'valide': False, 'empreinte': '', 'validee': False}
    v = re.search(r'\[GNUPG:\] VALIDSIG ([0-9A-F]{40,64})', etat)
    if not v:
        return {'valide': False, 'empreinte': '', 'validee': False}
    schema(desk)
    validee = bool(desk.db.execute("SELECT 1 FROM pgp56129_cles WHERE empreinte=? AND valide_le<>''", (v.group(1),)).fetchone())
    return {'valide': True, 'empreinte': v.group(1), 'validee': validee}


# ---------------------------------------------------------------------------------------------------------------- envoi
def option_du_brouillon(brouillon):
    valeur = str(brouillon.get(EN_TETE, '') if brouillon is not None else '').strip().lower()
    if valeur and valeur not in OPTIONS:
        raise Stop('pgp_option_invalide')
    return valeur or 'aucun'


def _adresses(brouillon, nom):
    from .mailbox import addresses
    return [a.lower() for v in (brouillon.get_all(nom) or []) for a in addresses(str(v))]


def controler(desk, brouillon, destinataires):
    """Avant la confirmation : ce qui manque pour l'option choisie (rien ne part si elle est impossible)."""
    option = option_du_brouillon(brouillon)
    if option == 'aucun':
        return {'option': 'aucun'}
    from .smime56127 import EN_TETE as SMIME
    if str(brouillon.get(SMIME, '') or '').strip().lower() not in ('', 'aucun'):
        raise Stop('pgp_et_smime')
    if not disponible():
        raise Stop('pgp_indisponible')
    if 'chiffrer' in option:
        manquantes = peut_chiffrer(desk, destinataires)
        if manquantes:
            raise Stop('pgp_cle_destinataire_absente:%s' % ', '.join(manquantes))
    if 'signer' in option:
        from .mailbox import addresses
        _identite(desk, (addresses(str(brouillon.get('From', ''))) or [''])[0])
    return {'option': option}


def appliquer(desk, message_sortant, brouillon, destinataires):
    """Message prêt pour le SMTP : inchangé, signé, chiffré, ou signé puis chiffré. Toute impossibilité arrête l'envoi (rien ne part)."""
    option = option_du_brouillon(brouillon)
    if option == 'aucun':
        return message_sortant
    controler(desk, brouillon, destinataires)
    from .mailbox import addresses
    expediteur = (addresses(str(brouillon.get('From', ''))) or [''])[0]
    out = message_sortant
    if 'signer' in option:
        out = signer(desk, out, expediteur)
    if 'chiffrer' in option:
        caches = set(_adresses(brouillon, 'Bcc'))
        visibles = [a for a in dict.fromkeys(str(x).lower() for x in destinataires) if a not in caches]
        out = chiffrer(desk, out, visibles, sorted(caches), expediteur)
    return out


# ---------------------------------------------------------------------------------------------------------------- écran et API
PREFIXE = 'm56129/pgp/'
ROUTES = {'importer': ROLES, 'valider': ROLES, 'privee': ('administrateur',)}


def section_html(desk, prefix, role):
    """Paramètres › Messagerie : clés OpenPGP du cabinet (import, empreinte à valider, clé privée de l'identité d'envoi)."""
    from html import escape as e
    if role not in ROLES:
        return ''
    if not disponible():
        return ('<section class="ax-card" id="pgp56129"><h2>Chiffrement OpenPGP</h2><p class="ax-muted">GnuPG n’est pas installé sur ce poste '
                '(Gpg4win sous Windows, paquet « gnupg » sous Linux et macOS) : rien n’est chiffré ni signé en OpenPGP. S/MIME reste '
                'disponible.</p></section>')
    schema(desk)
    try:
        trousseau = cles(desk)
    except Stop:
        trousseau = {}
    lignes = desk.db.execute('SELECT empreinte, courriel, nature, valide_le FROM pgp56129_cles ORDER BY nature, courriel').fetchall()
    rows = []
    for fpr, courriel, nature, valide_le in lignes:
        cle = trousseau.get(fpr) or {}
        etat = ('privée' if nature == 'privee' else ('révoquée ou expirée' if cle and not _utilisable(cle) else
                                                    ('validée' if valide_le else 'à valider')))
        geste = ''
        if nature == 'publique' and not valide_le:
            geste = ('<form class="m5-form m5-inline" data-api="%svalider" data-reload="1" data-confirm="Avez-vous vérifié cette empreinte avec %s '
                     'par un autre canal (téléphone, rendez-vous) ?"><input type="hidden" name="empreinte" value="%s"><button class="ax-btn ghost" '
                     'type="submit">Valider l’empreinte</button></form>') % (PREFIXE, e(courriel, quote=True), e(fpr, quote=True))
        rows.append('<tr><td>%s</td><td><code>%s</code></td><td>%s</td><td>%s</td></tr>' % (
            e(courriel), e(' '.join(fpr[i:i + 4] for i in range(0, len(fpr), 4))), e(etat), geste))
    privee = ''
    if role == 'administrateur':
        privee = ('<details><summary>Clé privée de l’adresse d’envoi (signature, lecture des messages chiffrés)</summary><form class="m5-form" '
                  'data-api="%sprivee" data-reload="1" autocomplete="off"><label>Clé privée (bloc « BEGIN PGP PRIVATE KEY BLOCK ») <textarea '
                  'name="cle" rows="6" cols="70" required spellcheck="false"></textarea></label><label>Phrase de passe <input name="phrase" '
                  'type="password" autocomplete="new-password"></label><p class="ax-muted">La phrase est rangée au coffre de ce poste ; elle '
                  'n’est jamais affichée ni exportée en clair.</p><button class="ax-btn" type="submit">Installer</button><p role="status" '
                  'class="m5-status"></p></form></details>') % PREFIXE
    return ('<section class="ax-card" id="pgp56129"><h2>Chiffrement OpenPGP</h2><p>Le chiffrement est fait par GnuPG sur ce poste. Une clé '
            'importée ne sert qu’après la <strong>validation de son empreinte</strong>, vérifiée avec le correspondant par un autre canal. '
            'Chiffrement demandé et clé absente, expirée ou révoquée : <strong>rien ne part</strong>, jamais d’envoi en clair à la place. '
            'Les destinataires en copie cachée ne sont pas révélés.</p><table class="vf-table"><thead><tr><th>Adresse</th><th>Empreinte</th>'
            '<th>État</th><th></th></tr></thead><tbody>%s</tbody></table><details><summary>Importer la clé publique d’un correspondant</summary>'
            '<form class="m5-form" data-api="%simporter" data-reload="1"><label>Clé publique (bloc « BEGIN PGP PUBLIC KEY BLOCK ») <textarea '
            'name="cle" rows="6" cols="70" required spellcheck="false"></textarea></label><button class="ax-btn" type="submit">Importer</button>'
            '<p role="status" class="m5-status"></p></form></details>%s</section>') % (
        ''.join(rows) or '<tr><td colspan="4">Aucune clé.</td></tr>', PREFIXE, privee)


def allowed(role, method, api):
    route = str(api or '').split('?', 1)[0]
    route = route[len(PREFIXE):] if route.startswith(PREFIXE) else ''
    return method == 'POST' and role in ROUTES.get(route, ())


def api(env, desk, auth, prefix, name, args, method):
    import json
    from .web567 import actor
    owner, role = actor(env)
    route = str(name).split('?', 1)[0][len(PREFIXE):]
    try:
        if not allowed(role, method, name):
            raise Stop('role_insuffisant')
        from .web440 import check_post
        d = check_post(env, auth)
        acteur = (owner, role)
        if route == 'importer':
            out = importer(desk, acteur, d.get('cle'))
        elif route == 'valider':
            out = valider(desk, acteur, d.get('empreinte'))
        else:
            from .comptes56129 import compte_de_vue
            out = importer_privee(desk, acteur, d.get('cle'), d.get('phrase') or '', compte_de_vue(desk))
        return {'status': '200 OK', 'kind': 'application/json; charset=utf-8', 'body': json.dumps(out, ensure_ascii=False),
                'headers': [('Cache-Control', 'private, no-store')]}
    except Stop as ex:
        code, _, detail = str(ex).partition(':')
        statut = '403 Forbidden' if code == 'role_insuffisant' else '404 Not Found' if code == 'pgp_empreinte_inconnue' else '422 Unprocessable Entity'
        return {'status': statut, 'kind': 'application/json; charset=utf-8',
                'body': json.dumps({'error': code, 'message': message(code, detail)}, ensure_ascii=False), 'headers': [('Cache-Control', 'private, no-store')]}
