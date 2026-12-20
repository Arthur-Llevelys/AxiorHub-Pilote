"""5.6.127 (lot MC, point 1 ; décision D5 de l'avocat du 19 décembre 2026 : S/MIME) — signer, chiffrer et vérifier les courriels.

S/MIME (certificat X.509) est lu par Outlook, Apple Mail, Thunderbird et les téléphones.

- **Identité du compte** : l'avocat importe son certificat et sa clé privée (fichier ``.p12`` / ``.pfx`` protégé par sa phrase de passe).
  La clé privée est rangée au coffre chiffré d'AxiorHub (``vault567``), jamais en clair, jamais affichée, jamais envoyée ; la phrase de
  passe n'est pas gardée ; le certificat (public) est dans la base. Seuls l'administrateur et l'avocat importent ou retirent une identité.
  L'IA n'a aucun accès à cette fonction.
- **Envoi** (``appliquer``, appelé par le circuit d'envoi sur le message construit, avant le journal et le SMTP) : selon l'option du
  brouillon (en-tête interne ``X-AxiorHub-SMIME`` : ``signer``, ``signer_chiffrer`` ou ``aucun``) ou, à défaut, le réglage « signer tous
  mes courriels » du compte. Signature détachée (``multipart/signed``, SHA-256), lisible même sans S/MIME. Chiffrement : seulement si
  le certificat de CHAQUE destinataire est au carnet ; sinon RIEN ne part (``smime_certificat_destinataire_absent``) — jamais un envoi
  en clair à la place d'un envoi chiffré. Le cabinet chiffre aussi pour lui-même (copie dans Envoyés lisible).
- **Réception** (``verifier``) : « signé par … » (signature valide), « signature invalide » (contenu modifié ou signature fausse),
  « non signé », « chiffré » (déchiffré avec la clé du compte quand elle est présente). La confiance est dite telle qu'elle est :
  certificat ajouté au carnet par le cabinet, ou « chaîne de confiance non vérifiée ». Un certificat reçu avec une signature valide entre
  au carnet (il sert à chiffrer les réponses) ; on peut l'en retirer.
- Un courriel chiffré n'est jamais transmis à une IA externe (règle du niveau 3) : ``est_chiffre`` le dit aux contrôles de sortie.

``cryptography`` (déjà livrée) signe, chiffre et déchiffre ; elle ne vérifie pas une signature CMS : ``_verifier_cms`` lit la structure
SignedData (RFC 5652) avec un petit lecteur DER et contrôle l'empreinte du contenu puis la signature avec la clé publique du certificat.
"""
import base64
from datetime import datetime, timezone
import email
from email import policy
from email.message import EmailMessage
from email.utils import parseaddr
import hashlib
from pathlib import Path
import re

from .common import Stop

# 5.6.127 : export de réversibilité (``export5688.MODULES_DECLARANTS``)
EXPORT = (('cabinet', 'certificats_smime_du_cabinet', 'smime56127_identites', 'desk.sqlite3', None),
          ('cabinet', 'carnet_des_certificats_smime', 'smime56127_carnet', 'desk.sqlite3', None))   # certificats publics ; la clé privée reste au coffre
SCHEMA = '''CREATE TABLE IF NOT EXISTS smime56127_identites(compte TEXT PRIMARY KEY, certificat TEXT NOT NULL, sujet TEXT NOT NULL, courriel TEXT NOT NULL,
  emetteur TEXT NOT NULL, valide_du TEXT NOT NULL, valide_au TEXT NOT NULL, empreinte TEXT NOT NULL, secret TEXT NOT NULL, importe_par TEXT NOT NULL,
  importe_le TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS smime56127_carnet(courriel TEXT PRIMARY KEY, certificat TEXT NOT NULL, sujet TEXT NOT NULL, empreinte TEXT NOT NULL,
  valide_au TEXT NOT NULL, source TEXT NOT NULL, ajoute_le TEXT NOT NULL)'''
REGLAGES = 'smime56127:reglages'
EN_TETE = 'X-AxiorHub-SMIME'
OPTIONS = ('aucun', 'signer', 'signer_chiffrer')
ROLES = ('administrateur', 'avocat')
MAX_P12 = 64 * 1024
MESSAGES = {
    'smime_fichier_illisible': 'Fichier illisible ou phrase de passe inexacte.',
    'smime_identite_incomplete': 'Le fichier doit contenir le certificat ET la clé privée (format .p12 ou .pfx).',
    'smime_certificat_expire': 'Ce certificat n’est plus (ou pas encore) en vigueur.',
    'smime_usage_refuse': 'Ce certificat n’est pas prévu pour signer des courriels.',
    'smime_identite_absente': 'Aucun certificat S/MIME n’est installé pour ce compte : importez-le dans Paramètres › Courriels.',
    'smime_certificat_destinataire_absent': 'Chiffrement impossible : le certificat d’un destinataire manque au carnet. Rien n’est parti.',
    'smime_chiffrement_indisponible': 'Le chiffrement S/MIME n’est pas disponible sur cette installation (bibliothèque trop ancienne). Rien n’est parti.',
    'smime_option_invalide': 'Option de signature inconnue.', 'role_insuffisant': 'Votre rôle ne permet pas cette action.',
}


def _now():
    return datetime.now(timezone.utc)


def schema(desk):
    for instruction in SCHEMA.split(';'):
        if instruction.strip():
            desk.db.execute(instruction)


def message(code):
    return MESSAGES.get(str(code).split(':')[0], code)


def compte(desk):
    cfg = desk.c.get('mail') or {}
    return str(cfg.get('from_address') or ((cfg.get('username') or '') + '@' + (cfg.get('host') or ''))).strip().lower()


# ---------------------------------------------------------------------------------------------------------------- certificats
def _courriels_du_certificat(cert):
    from cryptography import x509
    from cryptography.x509.oid import NameOID
    out = []
    try:
        san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        out += [str(x).lower() for x in san.get_values_for_type(x509.RFC822Name)]
    except x509.ExtensionNotFound:
        pass
    out += [str(a.value).lower() for a in cert.subject.get_attributes_for_oid(NameOID.EMAIL_ADDRESS)]
    return list(dict.fromkeys(out))


def _nom(name):
    from cryptography.x509.oid import NameOID
    for oid in (NameOID.COMMON_NAME, NameOID.ORGANIZATION_NAME, NameOID.EMAIL_ADDRESS):
        vals = name.get_attributes_for_oid(oid)
        if vals:
            return str(vals[0].value)[:200]
    return name.rfc4514_string()[:200]


def _dates(cert):
    debut = getattr(cert, 'not_valid_before_utc', None) or cert.not_valid_before.replace(tzinfo=timezone.utc)
    fin = getattr(cert, 'not_valid_after_utc', None) or cert.not_valid_after.replace(tzinfo=timezone.utc)
    return debut, fin


def _empreinte(cert):
    from cryptography.hazmat.primitives import hashes
    return cert.fingerprint(hashes.SHA256()).hex()


def _pem(cert):
    from cryptography.hazmat.primitives.serialization import Encoding
    return cert.public_bytes(Encoding.PEM).decode('ascii')


def _charger_pem(texte):
    from cryptography import x509
    return x509.load_pem_x509_certificate(texte.encode('ascii'))


def _peut_signer(cert):
    from cryptography import x509
    from cryptography.x509.oid import ExtendedKeyUsageOID
    try:
        ku = cert.extensions.get_extension_for_class(x509.KeyUsage).value
        if not (ku.digital_signature or ku.content_commitment):
            return False
    except x509.ExtensionNotFound:
        pass
    try:
        eku = cert.extensions.get_extension_for_class(x509.ExtendedKeyUsage).value
        if ExtendedKeyUsageOID.EMAIL_PROTECTION not in eku and ExtendedKeyUsageOID.ANY_EXTENDED_KEY_USAGE not in eku:
            return False
    except x509.ExtensionNotFound:
        pass
    return True


def chiffrement_disponible():
    from cryptography.hazmat.primitives.serialization import pkcs7
    return hasattr(pkcs7, 'PKCS7EnvelopeBuilder') and hasattr(pkcs7, 'pkcs7_decrypt_der')


# ---------------------------------------------------------------------------------------------------------------- identité du compte
def _dossier_coffre(desk):
    p = Path(desk.c['state_dir']) / 'vault' / 'smime56127'
    p.mkdir(parents=True, exist_ok=True, mode=0o700)
    return p


def importer(desk, acteur, contenu, phrase):
    """Import d'un ``.p12`` : clé privée au coffre (DER PKCS#8, chiffré par le coffre), certificat en base ; la phrase n'est pas gardée."""
    owner, role = acteur
    if role not in ROLES:
        raise Stop('role_insuffisant')
    from cryptography.hazmat.primitives.serialization import pkcs12, Encoding, PrivateFormat, NoEncryption
    if not contenu or len(contenu) > MAX_P12:
        raise Stop('smime_fichier_illisible')
    try:
        cle, cert, _autres = pkcs12.load_key_and_certificates(contenu, (phrase or '').encode('utf-8') or None)
    except (ValueError, TypeError):
        raise Stop('smime_fichier_illisible') from None
    if cle is None or cert is None:
        raise Stop('smime_identite_incomplete')
    debut, fin = _dates(cert)
    if not debut <= _now() <= fin:
        raise Stop('smime_certificat_expire')
    if not _peut_signer(cert):
        raise Stop('smime_usage_refuse')
    der = cle.private_bytes(Encoding.DER, PrivateFormat.PKCS8, NoEncryption())
    from .vault567 import write
    import uuid
    chemin = _dossier_coffre(desk) / ('%s.secret' % uuid.uuid4().hex)
    write(chemin, base64.b64encode(der).decode('ascii'))
    schema(desk)
    c = compte(desk)
    ancien = desk.db.execute('SELECT secret FROM smime56127_identites WHERE compte=?', (c,)).fetchone()
    courriels = _courriels_du_certificat(cert)
    desk.db.execute('INSERT OR REPLACE INTO smime56127_identites VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                    (c, _pem(cert), _nom(cert.subject), ','.join(courriels), _nom(cert.issuer), debut.isoformat(), fin.isoformat(), _empreinte(cert),
                     str(chemin), str(owner)[:120], _now().isoformat(timespec='seconds')))
    desk.db.commit()
    if ancien and ancien[0] != str(chemin):
        _effacer_secret(desk, ancien[0])
    desk.audit('smime56127_import', {'compte': c, 'empreinte': _empreinte(cert)[:16]})
    avis = '' if c in courriels else ' Attention : l’adresse du certificat (%s) diffère de celle du compte (%s).' % (', '.join(courriels) or 'aucune', c)
    return {'ok': True, 'message': 'Certificat de %s installé, en vigueur jusqu’au %s.%s' % (_nom(cert.subject), fin.strftime('%d/%m/%Y'), avis)}


def _effacer_secret(desk, chemin):
    """Ancienne clé remplacée ou retirée : seulement un fichier du dossier S/MIME du coffre."""
    try:
        p = Path(chemin).resolve()
        if p.parent == _dossier_coffre(desk).resolve() and p.suffix == '.secret':
            p.unlink()
    except OSError:
        pass


def retirer(desk, acteur):
    if acteur[1] not in ROLES:
        raise Stop('role_insuffisant')
    schema(desk)
    c = compte(desk)
    row = desk.db.execute('SELECT secret FROM smime56127_identites WHERE compte=?', (c,)).fetchone()
    if row:
        desk.db.execute('DELETE FROM smime56127_identites WHERE compte=?', (c,))
        desk.db.commit()
        _effacer_secret(desk, row[0])
        desk.audit('smime56127_retrait', {'compte': c})
    return {'ok': True, 'message': 'Certificat retiré de ce compte.'}


def identite(desk):
    """``{certificat, cle}`` du compte, ou None."""
    schema(desk)
    row = desk.db.execute('SELECT * FROM smime56127_identites WHERE compte=?', (compte(desk),)).fetchone()
    if not row:
        return None
    from cryptography.hazmat.primitives.serialization import load_der_private_key
    from .common import read_secret
    cle = load_der_private_key(base64.b64decode(read_secret(row['secret'])), None)
    return {'certificat': _charger_pem(row['certificat']), 'cle': cle}


def reglages(desk):
    r = desk.settings(REGLAGES, {}) or {}
    return {'signer_par_defaut': bool((r if isinstance(r, dict) else {}).get('signer_par_defaut'))}


def regler(desk, acteur, data):
    if acteur[1] not in ROLES:
        raise Stop('role_insuffisant')
    r = {'signer_par_defaut': str(data.get('signer_par_defaut') or '').lower() in ('1', 'on', 'true', 'oui')}
    desk.setting(REGLAGES, r)
    return {'ok': True, 'reglages': r, 'message': 'Réglage enregistré.'}


# ---------------------------------------------------------------------------------------------------------------- carnet
def carnet_ajouter(desk, cert, source='recu'):
    schema(desk)
    _debut, fin = _dates(cert)
    for adresse in _courriels_du_certificat(cert):
        desk.db.execute('INSERT OR REPLACE INTO smime56127_carnet VALUES (?,?,?,?,?,?,?)',
                        (adresse, _pem(cert), _nom(cert.subject), _empreinte(cert), fin.isoformat(), source, _now().isoformat(timespec='seconds')))
    desk.db.commit()


def carnet(desk):
    schema(desk)
    return [dict(r) for r in desk.db.execute('SELECT courriel, sujet, empreinte, valide_au, source, ajoute_le FROM smime56127_carnet ORDER BY courriel')]


def carnet_retirer(desk, acteur, adresse):
    if acteur[1] not in ROLES:
        raise Stop('role_insuffisant')
    schema(desk)
    desk.db.execute('DELETE FROM smime56127_carnet WHERE courriel=?', (str(adresse or '').lower(),))
    desk.db.commit()
    return {'ok': True, 'message': 'Certificat retiré du carnet.'}


def _certificat_de(desk, adresse):
    schema(desk)
    row = desk.db.execute('SELECT certificat, valide_au FROM smime56127_carnet WHERE courriel=?', (adresse.lower(),)).fetchone()
    if not row or row['valide_au'] < _now().isoformat():
        return None
    return _charger_pem(row['certificat'])


# ---------------------------------------------------------------------------------------------------------------- envoi
ENTETES_EXTERIEURS = ('from', 'to', 'cc', 'subject', 'date', 'message-id', 'reply-to', 'in-reply-to', 'references', 'sender',
                      'importance', 'priority', 'x-priority', 'disposition-notification-to', 'return-receipt-to')
ENTETES_CONTENU = ('content-type', 'content-transfer-encoding', 'content-disposition', 'content-id', 'content-language', 'content-description')


def _separer(msg):
    """(en-têtes extérieurs, entité MIME intérieure en octets CRLF) : ce qui est signé ou chiffré est le corps avec ses en-têtes de contenu."""
    exterieurs = [(k, str(v)) for k, v in msg.items() if k.lower() in ENTETES_EXTERIEURS]
    interieur = email.message_from_bytes(msg.as_bytes(policy=policy.SMTP), policy=policy.SMTP)
    for k in list(dict.fromkeys(interieur.keys())):
        if k.lower() not in ENTETES_CONTENU:
            del interieur[k]
    return exterieurs, interieur.as_bytes(policy=policy.SMTP)


def _recomposer(exterieurs, mime_bytes):
    """Message final : en-têtes extérieurs d'origine, puis l'entité S/MIME produite telle quelle (octets inchangés)."""
    tete = ''.join('%s: %s\r\n' % (k, v) for k, v in exterieurs).encode('utf-8')
    corps = re.sub(rb'\r?\n', b'\r\n', mime_bytes)
    return email.message_from_bytes(tete + corps, policy=policy.SMTP)


def signer_message(msg, cert, cle):
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.serialization import Encoding, pkcs7
    exterieurs, interieur = _separer(msg)
    signe = (pkcs7.PKCS7SignatureBuilder().set_data(interieur).add_signer(cert, cle, hashes.SHA256())
             .sign(Encoding.SMIME, [pkcs7.PKCS7Options.DetachedSignature]))
    return _recomposer(exterieurs, signe)


def chiffrer_message(msg, certificats):
    if not chiffrement_disponible():
        raise Stop('smime_chiffrement_indisponible')
    from cryptography.hazmat.primitives.serialization import Encoding, pkcs7
    exterieurs, interieur = _separer(msg)
    b = pkcs7.PKCS7EnvelopeBuilder().set_data(interieur)
    for c in certificats:
        b = b.add_recipient(c)
    return _recomposer(exterieurs, b.encrypt(Encoding.SMIME, []))


def option_du_brouillon(desk, brouillon):
    valeur = str(brouillon.get(EN_TETE, '') if brouillon is not None else '').strip().lower()
    if valeur in OPTIONS:
        return valeur
    if valeur:
        raise Stop('smime_option_invalide')
    return 'signer' if reglages(desk)['signer_par_defaut'] else 'aucun'


def appliquer(desk, message_sortant, brouillon, destinataires):
    """Message prêt pour le SMTP : inchangé (``aucun``), signé, ou signé puis chiffré. Toute impossibilité arrête l'envoi (rien ne part)."""
    option = option_du_brouillon(desk, brouillon)
    if option == 'aucun':
        return message_sortant
    ident = identite(desk)
    if not ident:
        raise Stop('smime_identite_absente')
    debut, fin = _dates(ident['certificat'])
    if not debut <= _now() <= fin:
        raise Stop('smime_certificat_expire')
    if option == 'signer_chiffrer' and not chiffrement_disponible():
        raise Stop('smime_chiffrement_indisponible')
    certificats = [ident['certificat']]
    if option == 'signer_chiffrer':
        for adresse in dict.fromkeys(str(a).lower() for a in destinataires):
            c = _certificat_de(desk, adresse)
            if c is None:
                raise Stop('smime_certificat_destinataire_absent:%s' % adresse)
            certificats.append(c)
    signe = signer_message(message_sortant, ident['certificat'], ident['cle'])
    return signe if option == 'signer' else chiffrer_message(signe, certificats)


# ---------------------------------------------------------------------------------------------------------------- lecteur DER minimal
class _Der:
    def __init__(self, data):
        self.data = data

    def lire(self, pos):
        """(tag, début du contenu, fin) de l'élément qui commence à ``pos``."""
        d = self.data
        tag, n = d[pos], d[pos + 1]
        pos += 2
        if n & 0x80:
            k = n & 0x7f
            if not 1 <= k <= 4:
                raise ValueError('longueur DER')
            n = int.from_bytes(d[pos:pos + k], 'big')
            pos += k
        if pos + n > len(d):
            raise ValueError('DER tronqué')
        return tag, pos, pos + n

    def enfants(self, debut, fin):
        """[(tag, début du contenu, fin, début de l'élément)]"""
        out, pos = [], debut
        while pos < fin:
            tag, a, b = self.lire(pos)
            out.append((tag, a, b, pos))
            pos = b
        return out


def _oid(data):
    vals, n = [], 0
    for octet in data:
        n = (n << 7) | (octet & 0x7f)
        if not octet & 0x80:
            vals.append(n)
            n = 0
    premier = min(vals[0] // 40, 2)
    return '.'.join(str(x) for x in [premier, vals[0] - 40 * premier] + vals[1:])


HACHAGES = {'2.16.840.1.101.3.4.2.1': 'SHA256', '2.16.840.1.101.3.4.2.2': 'SHA384', '2.16.840.1.101.3.4.2.3': 'SHA512', '1.3.14.3.2.26': 'SHA1'}
SIG_RSA = ('1.2.840.113549.1.1.1', '1.2.840.113549.1.1.11', '1.2.840.113549.1.1.12', '1.2.840.113549.1.1.13', '1.2.840.113549.1.1.5')
SIG_EC = ('1.2.840.10045.2.1', '1.2.840.10045.4.3.2', '1.2.840.10045.4.3.3', '1.2.840.10045.4.3.4')
OID_SIGNED_DATA = '1.2.840.113549.1.7.2'
OID_MESSAGE_DIGEST = '1.2.840.113549.1.9.4'


def _verifier_cms(der, contenu):
    """Vérifie une SignedData (détachée si ``contenu`` est donné, sinon contenu encapsulé). Rend ``(ok, certificat)``."""
    from cryptography import x509
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa
    p = _Der(der)
    _t, a, b = p.lire(0)
    ci = p.enfants(a, b)
    if _oid(der[ci[0][1]:ci[0][2]]) != OID_SIGNED_DATA:
        raise ValueError('pas une SignedData')
    _t, a, b = p.lire(ci[1][1])                       # [0] EXPLICIT → SignedData
    sd = p.enfants(a, b)                              # version, digestAlgorithms, encapContentInfo, [0] certificats, [1] crls, signerInfos
    encap = p.enfants(sd[2][1], sd[2][2])
    if contenu is None:
        if len(encap) < 2:
            raise ValueError('contenu absent')
        _t, ea, eb = p.lire(encap[1][1])              # [0] EXPLICIT OCTET STRING
        contenu = der[ea:eb]
    certificats, infos = [], None
    for tag, ca, cb, _deb in sd[3:]:
        if tag == 0xA0:
            certificats = [x509.load_der_x509_certificate(der[d:f]) for _t2, _a2, f, d in p.enfants(ca, cb)]
        elif tag == 0x31:
            infos = p.enfants(ca, cb)
    if not infos:
        raise ValueError('signataire absent')
    si = p.enfants(infos[0][1], infos[0][2])         # version, sid, digestAlgorithm, [0] signedAttrs, signatureAlgorithm, signature
    sid = p.enfants(si[1][1], si[1][2])               # IssuerAndSerialNumber
    serie = int.from_bytes(der[sid[1][1]:sid[1][2]], 'big', signed=True)
    cert = next((c for c in certificats if c.serial_number == serie), None)
    if cert is None:
        raise ValueError('certificat du signataire absent')
    alg_h = p.enfants(si[2][1], si[2][2])[0]
    nom_h = HACHAGES.get(_oid(der[alg_h[1]:alg_h[2]]))
    if not nom_h:
        raise ValueError('hachage non pris en charge')
    h = getattr(hashes, nom_h)()
    pos, attributs = 3, None
    if si[pos][0] == 0xA0:
        attributs, pos = si[pos], pos + 1
    alg_s = p.enfants(si[pos][1], si[pos][2])[0]
    algo = _oid(der[alg_s[1]:alg_s[2]])
    signature = der[si[pos + 1][1]:si[pos + 1][2]]
    digest = hashlib.new(nom_h.lower(), contenu).digest()
    if attributs is not None:
        attendu = None
        for _t, aa, ab, _d in p.enfants(attributs[1], attributs[2]):
            at = p.enfants(aa, ab)
            if _oid(der[at[0][1]:at[0][2]]) == OID_MESSAGE_DIGEST:
                v = p.enfants(at[1][1], at[1][2])[0]
                attendu = der[v[1]:v[2]]
        if attendu != digest:
            return False, cert
        a_signer = b'\x31' + der[attributs[3] + 1:attributs[2]]   # [0] IMPLICIT réencodé en SET OF (RFC 5652, § 5.4)
    else:
        a_signer = contenu
    cle = cert.public_key()
    try:
        if isinstance(cle, rsa.RSAPublicKey) and algo in SIG_RSA:
            cle.verify(signature, a_signer, padding.PKCS1v15(), h)
        elif isinstance(cle, ec.EllipticCurvePublicKey) and algo in SIG_EC:
            cle.verify(signature, a_signer, ec.ECDSA(h))
        else:
            raise ValueError('algorithme de signature non pris en charge')
    except InvalidSignature:
        return False, cert
    return True, cert


# ---------------------------------------------------------------------------------------------------------------- réception
def _corps_brut(brut):
    m = re.search(rb'\r*\n\r*\n', brut)
    return brut[m.end():] if m else b''


def _parties_brutes(corps, frontiere):
    """Octets EXACTS des parties d'un multipart : la vérification porte sur ce qui a été reçu, jamais sur une réécriture."""
    sep = re.escape(b'--' + frontiere.encode('ascii', 'replace'))
    positions = [m for m in re.finditer(rb'(?:^|\r?\n)' + sep + rb'(--)?[ \t]*(?:\r?\n|$)', corps)]
    parties = []
    for m1, m2 in zip(positions, positions[1:]):
        if m1.group(1):
            break
        parties.append(corps[m1.end():m2.start()])
    return parties


def _crlf(octets):
    """Forme canonique (RFC 5751, § 3.1.1) : chaque fin de ligne en CRLF ; des retours chariot répétés avant le saut de ligne (outils
    Windows qui convertissent deux fois) comptent pour un."""
    return re.sub(rb'\r*\n', b'\r\n', octets)


def est_chiffre(msg):
    return msg.get_content_type() in ('application/pkcs7-mime', 'application/x-pkcs7-mime') and \
        'enveloped' in str(msg.get_param('smime-type') or '').lower()


def verifier(desk, brut):
    """État S/MIME d'un message reçu (octets bruts) : ``{etat, libelle, signataire, courriel, confiance, avis}``.
    États : ``non_signe``, ``signe_valide``, ``signature_invalide``, ``chiffre`` (illisible ici) ; ``dechiffre`` vrai si déchiffré."""
    msg = email.message_from_bytes(brut, policy=policy.default)
    out = {'etat': 'non_signe', 'libelle': 'Non signé', 'signataire': '', 'courriel': '', 'confiance': '', 'avis': '', 'dechiffre': False}
    expediteur = parseaddr(str(msg.get('From', '')))[1].lower()
    corps = _corps_brut(brut)
    if est_chiffre(msg):
        try:
            ident = identite(desk) if chiffrement_disponible() else None
        except Exception:   # noqa: BLE001 — clé illisible : comme absente
            ident = None
        if not ident:
            return dict(out, etat='chiffre', libelle='Chiffré : clé du compte absente, contenu illisible ici')
        try:
            from cryptography.hazmat.primitives.serialization import pkcs7
            clair = pkcs7.pkcs7_decrypt_der(msg.get_payload(decode=True) or b'', ident['certificat'], ident['cle'], [])
        except Exception:   # noqa: BLE001
            return dict(out, etat='chiffre', libelle='Chiffré pour un autre certificat : contenu illisible ici')
        msg = email.message_from_bytes(clair, policy=policy.default)
        corps = _corps_brut(_crlf(clair))
        out['dechiffre'] = True
        out['libelle'] = 'Chiffré, non signé'
    if msg.get_content_type() == 'multipart/signed' and 'pkcs7-signature' in str(msg.get_param('protocol') or ''):
        parties = _parties_brutes(corps, str(msg.get_boundary() or ''))
        if len(parties) < 2:
            return dict(out, etat='signature_invalide', libelle='Signature invalide (message mal formé)')
        der = email.message_from_bytes(parties[1], policy=policy.default).get_payload(decode=True) or b''
        contenu = _crlf(parties[0])
    elif msg.get_content_type() in ('application/pkcs7-mime', 'application/x-pkcs7-mime') and \
            'signed' in str(msg.get_param('smime-type') or '').lower():
        der, contenu = msg.get_payload(decode=True) or b'', None
    else:
        return out
    try:
        ok, cert = _verifier_cms(der, contenu)
    except (ValueError, IndexError, TypeError):
        return dict(out, etat='signature_invalide', libelle='Signature invalide (illisible ou format non pris en charge)')
    courriels = _courriels_du_certificat(cert)
    out.update(signataire=_nom(cert.subject), courriel=', '.join(courriels))
    if not ok:
        return dict(out, etat='signature_invalide', libelle='Signature invalide : le message a été modifié ou la signature est fausse')
    debut, fin = _dates(cert)
    avis = []
    if not debut <= _now() <= fin:
        avis.append('certificat hors de sa période de validité')
    if expediteur and courriels and expediteur not in courriels:
        avis.append('l’adresse de l’expéditeur (%s) n’est pas celle du certificat' % expediteur)
    schema(desk)
    connu = desk.db.execute("SELECT 1 FROM smime56127_carnet WHERE empreinte=? AND source<>'recu'", (_empreinte(cert),)).fetchone()
    confiance = 'carnet' if connu else 'non_verifiee'
    if not avis and not connu:
        carnet_ajouter(desk, cert, 'recu')
    libelle = 'Signé par %s%s' % (out['signataire'], (' <%s>' % courriels[0]) if courriels else '')
    return dict(out, etat='signe_valide', confiance=confiance, avis='; '.join(avis),
                libelle=libelle + ('' if confiance == 'carnet' else ' — chaîne de confiance non vérifiée'))


# ---------------------------------------------------------------------------------------------------------------- page
def _date_fr(iso):
    try:
        return datetime.fromisoformat(iso).strftime('%d/%m/%Y')
    except ValueError:
        return ''


def section_html(desk, prefix, role):
    from html import escape as e
    if role not in ROLES:
        return ''
    schema(desk)
    row = desk.db.execute('SELECT * FROM smime56127_identites WHERE compte=?', (compte(desk),)).fetchone()
    r = reglages(desk)
    if row:
        etat = ('<p>Certificat installé : <strong>%s</strong> (%s), émis par %s, en vigueur jusqu’au %s.</p>'
                '<p><label><input type="checkbox" value="on"%s data-smime127-defaut> Signer tous mes courriels par défaut</label></p>'
                '<p><button type="button" class="ax-btn ghost" data-smime127-retirer>Retirer ce certificat</button></p>') % (
            e(row['sujet']), e(row['courriel']), e(row['emetteur']), e(_date_fr(row['valide_au'])), ' checked' if r['signer_par_defaut'] else '')
    else:
        etat = '<p>Aucun certificat installé pour ce compte.</p>'
    lignes = ''.join('<li>%s — %s, jusqu’au %s <button type="button" class="ax-btn ghost" data-smime127-oublier="%s">Retirer</button></li>' % (
        e(x['courriel']), e(x['sujet']), e(_date_fr(x['valide_au'])), e(x['courriel'], quote=True)) for x in carnet(desk))
    return ('<section class="ax-card" id="smime56127" data-smime127><h2>Signature et chiffrement des courriels (S/MIME)</h2>'
            '<p>Votre certificat signe vos courriels (Outlook, Apple Mail, Thunderbird et les téléphones savent le vérifier). La clé privée reste '
            'au coffre chiffré d’AxiorHub : elle n’est jamais affichée ni envoyée, et la phrase de passe n’est pas gardée.</p>%s'
            '<form data-smime127-import><p><label>Fichier .p12 ou .pfx <input type="file" name="fichier" accept=".p12,.pfx" required></label> '
            '<label>Phrase de passe <input type="password" name="phrase" autocomplete="off"></label> '
            '<button type="submit" class="ax-btn">Installer</button></p></form><p role="status" data-smime127-statut></p>'
            '<h3>Carnet des certificats des correspondants</h3><p>Un certificat reçu avec une signature valide y entre ; il permet de chiffrer '
            'vos réponses.%s</p><ul>%s</ul></section><script defer src="%s/static/v56127-smime.js"></script>') % (
        etat, '' if chiffrement_disponible() else ' Le chiffrement n’est pas disponible sur cette installation : seule la signature l’est.',
        lignes or '<li class="ax-muted">Carnet vide.</li>', e(prefix, quote=True))


# ---------------------------------------------------------------------------------------------------------------- API
PREFIXE = 'm56127/smime/'
ROUTES_POST = ('importer', 'retirer', 'oublier', 'regler')
STATUTS = {'introuvable': '404 Not Found', 'role_insuffisant': '403 Forbidden', 'origine_ou_csrf_refuse': '403 Forbidden'}


def allowed(role, method, api):
    route = str(api or '').split('?', 1)[0]
    route = route[len(PREFIXE):] if route.startswith(PREFIXE) else ''
    return method == 'POST' and route in ROUTES_POST and role in ROLES


def _out(valeur, status='200 OK'):
    import json
    return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(valeur, ensure_ascii=False, default=str),
            'headers': [('Cache-Control', 'private, no-store')]}


def api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor
    try:
        owner, role = actor(env)
        if not allowed(role, method, name):
            raise Stop('introuvable')
        from .web440 import check_post
        data = check_post(env, auth)
        route = name.split('?', 1)[0][len(PREFIXE):]
        acteur = (owner, role)
        if route == 'importer':
            try:
                contenu = base64.b64decode(str(data.get('fichier') or ''), validate=True)
            except (ValueError, TypeError):
                raise Stop('smime_fichier_illisible') from None
            return _out(importer(desk, acteur, contenu, str(data.get('phrase') or '')))
        if route == 'retirer':
            return _out(retirer(desk, acteur))
        if route == 'oublier':
            return _out(carnet_retirer(desk, acteur, data.get('courriel')))
        return _out(regler(desk, acteur, data))
    except Stop as ex:
        code = str(ex).split(':')[0]
        return _out({'error': code, 'message': message(code)}, STATUTS.get(code, '400 Bad Request'))


def controler(desk, brouillon, destinataires):
    """Aperçu de l'envoi (premier clic) : mêmes refus qu'au départ, dits AVANT la confirmation. Rend l'option retenue."""
    option = option_du_brouillon(desk, brouillon)
    if option == 'aucun':
        return option
    if not identite(desk):
        raise Stop('smime_identite_absente')
    if option == 'signer_chiffrer':
        if not chiffrement_disponible():
            raise Stop('smime_chiffrement_indisponible')
        for adresse in dict.fromkeys(str(a).lower() for a in destinataires):
            if _certificat_de(desk, adresse) is None:
                raise Stop('smime_certificat_destinataire_absent:%s' % adresse)
    return option
