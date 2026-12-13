"""5.6.121 (lot SG, SG2) : horodatage qualifié RFC 3161 de chaque document signé et du dossier de preuve, fait par AxiorHub.

Décision de l'avocat (2026-12-12) : horodatage par un **prestataire qualifié choisi et réglé par le cabinet** (adresse, identifiants au
coffre, chaîne de certificats du prestataire), réalisé par AxiorHub avec **pyHanko** (MIT ; dépendance épinglée par version et empreinte :
``scripts/pyhanko-requirements.txt``) ; vérification du jeton et de la chaîne du prestataire.

- **Ce qui part** : l'empreinte SHA-256 du fichier (32 octets) et un nombre aléatoire (``nonce``), jamais le document ni son nom. La requête
  ``TimeStampReq`` (RFC 3161 § 2.4.1, ``certReq`` vrai) est construite ici en DER (quelques lignes, sans dépendance) ; la réponse
  ``TimeStampResp`` est lue, son statut contrôlé (0 ou 1 : accordé), le jeton (``ContentInfo`` / ``SignedData``) gardé tel quel.
- **Sortie réseau** : ``data_policy5689.exiger`` (outil ``horodatage``, finalité ``horodatage``, destination = hôte du prestataire ; mode
  local strict : refus, aucune tentative), registre des prestataires (fiche inscrite au réglage), journal des échanges (client HTTP commun).
  HTTPS obligatoire (http seulement vers la boucle locale : essais).
- **Vérification** (``verifier``), toujours faite par AxiorHub, avec ou sans pyHanko :
  empreinte du jeton = empreinte attendue, nonce identique (à la réception), ``messageDigest`` des attributs signés = empreinte du
  ``TSTInfo``, signature du prestataire vérifiée sur les attributs signés (RSA PKCS#1 v1.5, RSA-PSS, ECDSA ; bibliothèque ``cryptography``),
  certificat du signataire porteur de l'usage « horodatage » (1.3.6.1.5.5.7.3.8), chaîne remontée jusqu'à un certificat de la chaîne
  réglée par le cabinet (signatures et validité à la date du jeton). **Quand pyHanko est installé**, sa validation (``validate_tst_signed_data``
  avec ``pyhanko_certvalidator``, sans aucune recherche en ligne : ``allow_fetching=False``) est faite EN PLUS et son verdict est joint.
  La révocation n'est pas vérifiée hors ligne : la notice de vérification du coffre de preuve l'explique.
- Aucun appel réel pendant le développement : un faux horodateur RFC 3161 local (``tests/faux_horodateur56121.py``) signe avec une
  autorité fictive créée à l'exécution.
"""
from datetime import datetime, timezone
import hashlib
from html import escape as e
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
from urllib.parse import urlsplit

from .common import Stop

CLE = 'horodatage56121:reglages'
DOSSIER_SECRETS = ('vault', 'horodatage56121')
FICHIER_CHAINE = 'horodatage56121-chaine.pem'
PRESTATAIRE_ID = 'horodateur_rfc3161'
OUTIL = 'horodatage'
MAX_REPONSE = 256 * 1024
MAX_CHAINE = 64 * 1024
OID_SHA256 = '2.16.840.1.101.3.4.2.1'
OID_SIGNED_DATA = '1.2.840.113549.1.7.2'
OID_TST_INFO = '1.2.840.113549.1.9.16.1.4'
OID_CONTENT_TYPE = '1.2.840.113549.1.9.3'
OID_MESSAGE_DIGEST = '1.2.840.113549.1.9.4'
OID_SIGNING_CERT_V2 = '1.2.840.113549.1.9.16.2.47'
OID_SIGNING_CERT = '1.2.840.113549.1.9.16.2.12'
OID_EKU_HORODATAGE = '1.3.6.1.5.5.7.3.8'
HACHAGES = {'2.16.840.1.101.3.4.2.1': 'sha256', '2.16.840.1.101.3.4.2.2': 'sha384', '2.16.840.1.101.3.4.2.3': 'sha512', '1.3.14.3.2.26': 'sha1'}
SIG_RSA = {'1.2.840.113549.1.1.1': None, '1.2.840.113549.1.1.11': 'sha256', '1.2.840.113549.1.1.12': 'sha384', '1.2.840.113549.1.1.13': 'sha512',
           '1.2.840.113549.1.1.5': 'sha1'}
SIG_PSS = '1.2.840.113549.1.1.10'
SIG_ECDSA = {'1.2.840.10045.4.3.2': 'sha256', '1.2.840.10045.4.3.3': 'sha384', '1.2.840.10045.4.3.4': 'sha512'}
STATUTS_PKI = {0: 'accordé', 1: 'accordé avec modifications', 2: 'refusé', 3: 'en attente', 4: 'révocation annoncée', 5: 'révoqué'}
MESSAGES = {
    'horodateur_non_regle': 'Horodatage non réglé : renseignez le prestataire d’horodatage (adresse, identifiants, chaîne de certificats).',
    'adresse_horodateur_invalide': 'Adresse du prestataire invalide : https://… (http seulement pour un service sur ce poste).',
    'chaine_invalide': 'Chaîne de certificats illisible : collez le ou les certificats du prestataire au format PEM.',
    'mode_local_strict': 'Mode local strict : aucun horodatage par un prestataire extérieur.',
    'prestataire_non_admis': 'Le prestataire d’horodatage n’est pas admis au registre des prestataires (Paramètres › Confidentialité).',
    'horodatage_refuse': 'Le prestataire a refusé l’horodatage : vérifiez le réglage et le contrat.',
    'reponse_horodateur_invalide': 'Réponse du prestataire d’horodatage illisible : rien n’a été gardé.',
    'jeton_illisible': 'Jeton d’horodatage illisible.',
    'empreinte_differente': 'Le jeton ne porte pas l’empreinte du document : il ne le prouve pas.',
    'nonce_different': 'Le jeton ne répond pas à la demande envoyée (nombre aléatoire différent) : rien n’a été gardé.',
    'role_insuffisant': 'Votre rôle ne permet pas cette action.', 'version_en_conflit': 'Les réglages ont changé entre-temps : rechargez la page.',
    'identifiants_incomplets': 'Identifiants incomplets : indiquez le compte ET le mot de passe, ou un jeton seul.',
    'secret_absent_ou_permissions_trop_larges': 'Identifiant du coffre illisible : enregistrez-le de nouveau.',
}
NIVEAU_VERIF = {'verifie': 'Jeton vérifié : signature du prestataire et chaîne de certificats contrôlées',
                'signature_seule': 'Signature du prestataire vérifiée ; chaîne non contrôlée (aucun certificat de confiance réglé)',
                'echec': 'Jeton NON vérifié'}
HTTP_FABRIQUE = None          # essais : fabrique HTTP vers le faux horodateur (sinon ``common.HTTP``)


def message(code):
    code = str(code).split(':')[0]
    if code in MESSAGES:
        return MESSAGES[code]
    try:
        from .erreurs5634 import explain
        return explain(code)
    except Exception:   # noqa: BLE001
        return 'Horodatage impossible pour le moment.'


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


# ================================================================================================ DER (encodage et lecture minimaux)
def _longueur(n):
    if n < 0x80:
        return bytes([n])
    o = n.to_bytes((n.bit_length() + 7) // 8, 'big')
    return bytes([0x80 | len(o)]) + o


def tlv(tag, contenu):
    return bytes([tag]) + _longueur(len(contenu)) + contenu


def seq(*x):
    return tlv(0x30, b''.join(x))


def ensemble(*x):
    return tlv(0x31, b''.join(sorted(x)))      # DER : éléments d'un SET OF triés


def entier(n):
    n = int(n)
    if n == 0:
        return tlv(0x02, b'\x00')
    o = n.to_bytes((n.bit_length() + 8) // 8, 'big', signed=True)
    while len(o) > 1 and ((o[0] == 0 and o[1] < 0x80) or (o[0] == 0xff and o[1] >= 0x80)):
        o = o[1:]
    return tlv(0x02, o)


def oid(texte):
    p = [int(x) for x in str(texte).split('.')]
    out = bytearray([40 * p[0] + p[1]])
    for v in p[2:]:
        pile = [v & 0x7f]
        v >>= 7
        while v:
            pile.append(0x80 | (v & 0x7f))
            v >>= 7
        out += bytes(reversed(pile))
    return tlv(0x06, bytes(out))


def octets(b):
    return tlv(0x04, bytes(b))


def booleen(v):
    return b'\x01\x01' + (b'\xff' if v else b'\x00')


NULL = b'\x05\x00'


def temps_generalise(dt):
    return tlv(0x18, dt.astimezone(timezone.utc).strftime('%Y%m%d%H%M%SZ').encode())


def contexte(n, contenu, construit=True):
    return tlv((0xa0 if construit else 0x80) | n, contenu)


class DER:
    """Élément lu : ``tag``, ``contenu`` (octets), ``brut`` (TLV complet)."""
    __slots__ = ('tag', 'contenu', 'brut')

    def __init__(self, tag, contenu, brut):
        self.tag, self.contenu, self.brut = tag, contenu, brut

    def enfants(self):
        return lire_tous(self.contenu)


def lire(b, i=0):
    """(élément, indice suivant). Forme définie seulement (DER) ; étiquettes sur un octet."""
    if i + 2 > len(b):
        raise Stop('jeton_illisible')
    tag = b[i]
    if tag & 0x1f == 0x1f:
        raise Stop('jeton_illisible')
    n = b[i + 1]
    j = i + 2
    if n & 0x80:
        k = n & 0x7f
        if k == 0 or k > 4 or j + k > len(b):
            raise Stop('jeton_illisible')
        n = int.from_bytes(b[j:j + k], 'big')
        j += k
    if j + n > len(b):
        raise Stop('jeton_illisible')
    return DER(tag, bytes(b[j:j + n]), bytes(b[i:j + n])), j + n


def lire_tous(b):
    out, i = [], 0
    while i < len(b):
        x, i = lire(b, i)
        out.append(x)
    return out


def lire_un(b):
    x, i = lire(b, 0)
    if i != len(b):
        raise Stop('jeton_illisible')
    return x


def oid_texte(contenu):
    if not contenu:
        raise Stop('jeton_illisible')
    p = [contenu[0] // 40 if contenu[0] < 80 else 2, contenu[0] % 40 if contenu[0] < 80 else contenu[0] - 80]
    v = 0
    for c in contenu[1:]:
        v = (v << 7) | (c & 0x7f)
        if not c & 0x80:
            p.append(v)
            v = 0
    return '.'.join(str(x) for x in p)


def entier_lu(contenu):
    return int.from_bytes(contenu, 'big', signed=True)


def _temps(contenu):
    t = contenu.decode('ascii', 'replace')
    m = re.fullmatch(r'(\d{14})(?:\.(\d{1,6}))?Z', t)
    if not m:
        raise Stop('jeton_illisible')
    dt = datetime.strptime(m.group(1), '%Y%m%d%H%M%S').replace(tzinfo=timezone.utc)
    if m.group(2):
        dt = dt.replace(microsecond=int(m.group(2).ljust(6, '0')))
    return dt


# ================================================================================================ requête et réponse RFC 3161
def requete(empreinte, nonce, politique=''):
    """``TimeStampReq`` DER pour une empreinte SHA-256 (32 octets)."""
    if not isinstance(empreinte, (bytes, bytearray)) or len(empreinte) != 32:
        raise Stop('empreinte_invalide')
    corps = [entier(1), seq(seq(oid(OID_SHA256), NULL), octets(empreinte))]
    if politique:
        corps.append(oid(politique))
    corps += [entier(nonce), booleen(True)]
    return seq(*corps)


def lire_reponse(brut):
    """(statut, jeton DER ou b'') d'une ``TimeStampResp``."""
    try:
        racine = lire_un(brut)
        if racine.tag != 0x30:
            raise Stop('reponse_horodateur_invalide')
        parties = racine.enfants()
        info = parties[0].enfants()
        statut = entier_lu(info[0].contenu)
    except (Stop, IndexError):
        raise Stop('reponse_horodateur_invalide') from None
    return statut, (parties[1].brut if len(parties) > 1 else b'')


def analyser(jeton):
    """Structure du jeton : SignedData, TSTInfo et signataire (aucune vérification ici)."""
    try:
        ci = lire_un(jeton).enfants()
        if oid_texte(ci[0].contenu) != OID_SIGNED_DATA or ci[1].tag != 0xa0:
            raise Stop('jeton_illisible')
        sd = lire_un(ci[1].contenu).enfants()
        k = 0
        k += 1                                               # version
        k += 1                                               # digestAlgorithms
        encap = sd[k].enfants()
        k += 1
        if oid_texte(encap[0].contenu) != OID_TST_INFO or encap[1].tag != 0xa0:
            raise Stop('jeton_illisible')
        tst_brut = lire_un(encap[1].contenu).contenu         # [0] EXPLICIT OCTET STRING
        certificats = []
        while sd[k].tag in (0xa0, 0xa1):
            if sd[k].tag == 0xa0:
                certificats = [x.brut for x in sd[k].enfants() if x.tag == 0x30]
            k += 1
        signataires = sd[k].enfants()
        si = signataires[0].enfants()
        j = 1
        sid = si[j]
        j += 1
        algo_hachage = oid_texte(si[j].enfants()[0].contenu)
        j += 1
        attrs = None
        if si[j].tag == 0xa0:
            attrs = si[j]
            j += 1
        algo_sig = si[j].enfants()
        j += 1
        signature = si[j].contenu
        tst = lire_un(tst_brut).enfants()
        t = 1
        politique = oid_texte(tst[t].contenu)
        t += 1
        mi = tst[t].enfants()
        imprint_algo = oid_texte(mi[0].enfants()[0].contenu)
        imprint = mi[1].contenu
        t += 1
        serie = entier_lu(tst[t].contenu)
        t += 1
        date = _temps(tst[t].contenu)
        t += 1
        nonce = None
        tsa = b''
        for x in tst[t:]:
            if x.tag == 0x02:
                nonce = entier_lu(x.contenu)
            elif x.tag == 0xa0:
                tsa = x.contenu
    except (IndexError, ValueError):
        raise Stop('jeton_illisible') from None
    return {'tst_brut': tst_brut, 'certificats': certificats, 'sid': sid, 'algo_hachage': algo_hachage, 'attrs': attrs,
            'algo_sig': oid_texte(algo_sig[0].contenu), 'algo_sig_params': algo_sig[1].brut if len(algo_sig) > 1 else b'', 'signature': signature,
            'politique': politique, 'imprint_algo': imprint_algo, 'imprint': imprint, 'serie': serie, 'date': date, 'nonce': nonce, 'tsa': tsa}


# ================================================================================================ vérification
def _hacher(nom, data):
    return hashlib.new(nom, data).digest()


def _cert(der):
    from cryptography import x509
    return x509.load_der_x509_certificate(der)


def _signataire(a, certs):
    """Certificat du signataire : par émetteur et numéro de série, ou par identifiant de clé ([0])."""
    from cryptography import x509
    sid = a['sid']
    for c in certs:
        if sid.tag == 0x30:
            emetteur, serie = sid.enfants()[0], sid.enfants()[1]
            if c.serial_number == entier_lu(serie.contenu) and c.issuer.public_bytes() == emetteur.brut:
                return c
        elif sid.tag == 0x80:
            try:
                ski = c.extensions.get_extension_for_class(x509.SubjectKeyIdentifier).value.digest
            except x509.ExtensionNotFound:
                continue
            if ski == sid.contenu:
                return c
    return None


def _verifier_signature(cle, a, donnees):
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa
    nom = HACHAGES.get(a['algo_hachage'])
    if nom is None:
        raise Stop('algorithme_non_pris_en_charge')
    h = getattr(hashes, nom.upper())()
    algo = a['algo_sig']
    if isinstance(cle, rsa.RSAPublicKey) and algo in SIG_RSA:
        cle.verify(a['signature'], donnees, padding.PKCS1v15(), h)
    elif isinstance(cle, rsa.RSAPublicKey) and algo == SIG_PSS:
        cle.verify(a['signature'], donnees, padding.PSS(mgf=padding.MGF1(h), salt_length=padding.PSS.AUTO), h)
    elif isinstance(cle, ec.EllipticCurvePublicKey) and algo in SIG_ECDSA:
        cle.verify(a['signature'], donnees, ec.ECDSA(getattr(hashes, SIG_ECDSA[algo].upper())()))
    else:
        raise Stop('algorithme_non_pris_en_charge')


def _validite(c, date):
    avant = getattr(c, 'not_valid_before_utc', None) or c.not_valid_before.replace(tzinfo=timezone.utc)
    apres = getattr(c, 'not_valid_after_utc', None) or c.not_valid_after.replace(tzinfo=timezone.utc)
    return avant <= date <= apres


def charger_chaine(pem):
    """Certificats (DER) d'un texte PEM ; ``Stop('chaine_invalide')`` si rien n'est lisible."""
    from cryptography import x509
    from cryptography.hazmat.primitives.serialization import Encoding
    blocs = re.findall(r'-----BEGIN CERTIFICATE-----[A-Za-z0-9+/=\s]+-----END CERTIFICATE-----', str(pem or ''))
    out = []
    for b in blocs[:10]:
        try:
            out.append(x509.load_pem_x509_certificate(b.encode('ascii')).public_bytes(Encoding.DER))
        except ValueError:
            raise Stop('chaine_invalide') from None
    if not out:
        raise Stop('chaine_invalide')
    return out


def _chaine(signataire, certs, ancres, date):
    """'verifiee' si la chaîne remonte à un certificat de confiance (signatures, validité) ; 'sans_ancre' ; ou 'echec'."""
    if not ancres:
        return 'sans_ancre'
    empreintes = {hashlib.sha256(x).hexdigest() for x in ancres}
    from cryptography.hazmat.primitives.serialization import Encoding
    pool = [_cert(x) for x in ancres] + certs
    courant = signataire
    for _ in range(8):
        if hashlib.sha256(courant.public_bytes(Encoding.DER)).hexdigest() in empreintes:
            return 'verifiee' if _validite(courant, date) else 'echec'
        if not _validite(courant, date):
            return 'echec'
        parent = None
        for c in pool:
            if c.subject == courant.issuer:
                try:
                    courant.verify_directly_issued_by(c)
                except Exception:   # noqa: BLE001 — signature ou extension refusée : autre candidat
                    continue
                parent = c
                break
        if parent is None or parent == courant:
            return 'echec'
        courant = parent
    return 'echec'


def verifier(jeton, empreinte, ancres=(), nonce=None):
    """Verdict lisible du jeton pour une empreinte SHA-256 attendue (octets). Ne lève que pour un jeton illisible."""
    from cryptography import x509
    a = analyser(jeton)
    out = {'date': a['date'].isoformat(), 'politique': a['politique'], 'serie': str(a['serie']), 'moteur': 'AxiorHub (cryptography)',
           'empreinte_ok': a['imprint'] == bytes(empreinte) and a['imprint_algo'] == OID_SHA256, 'nonce_ok': nonce is None or a['nonce'] == nonce,
           'signature_ok': False, 'usage_horodatage': False, 'chaine': 'echec', 'prestataire': '', 'motif': ''}
    certs = []
    for der in a['certificats']:
        try:
            certs.append(_cert(der))
        except ValueError:
            continue
    for der in ancres or ():
        try:
            certs.append(_cert(der))
        except ValueError:
            continue
    sig = _signataire(a, certs)
    if sig is None:
        out['motif'] = 'certificat_du_prestataire_absent'
    else:
        out['prestataire'] = sig.subject.rfc4514_string()[:300]
        try:
            eku = sig.extensions.get_extension_for_class(x509.ExtendedKeyUsage).value
            out['usage_horodatage'] = any(u.dotted_string == OID_EKU_HORODATAGE for u in eku)
        except x509.ExtensionNotFound:
            out['usage_horodatage'] = False
        try:
            attrs = a['attrs']
            if attrs is None:
                raise Stop('attributs_signes_absents')
            digest_attr, ess = None, None
            for at in attrs.enfants():
                p = at.enfants()
                o = oid_texte(p[0].contenu)
                if o == OID_MESSAGE_DIGEST:
                    digest_attr = p[1].enfants()[0].contenu
                elif o in (OID_SIGNING_CERT_V2, OID_SIGNING_CERT):
                    ess = (o, p[1].enfants()[0])
            if ess is not None:                                  # identifiant du certificat signé par le prestataire (RFC 2634, RFC 5035)
                from cryptography.hazmat.primitives.serialization import Encoding
                premier = ess[1].enfants()[0].enfants()[0].enfants()
                algo = 'sha1' if ess[0] == OID_SIGNING_CERT else (HACHAGES.get(oid_texte(premier[0].enfants()[0].contenu)) if premier[0].tag == 0x30 else 'sha256')
                attendu = next(x for x in premier if x.tag == 0x04).contenu
                if algo is None or _hacher(algo, sig.public_bytes(Encoding.DER)) != attendu:
                    raise Stop('certificat_du_prestataire_different')
            out['identifiant_certificat'] = ess is not None
            nom = HACHAGES.get(a['algo_hachage'])
            if nom is None or digest_attr != _hacher(nom, a['tst_brut']):
                raise Stop('contenu_modifie')
            _verifier_signature(sig.public_key(), a, tlv(0x31, attrs.contenu))
            out['signature_ok'] = True
        except Stop as ex:
            out['motif'] = str(ex)
        except Exception:   # noqa: BLE001 — signature refusée par cryptography
            out['motif'] = 'signature_invalide'
        if out['signature_ok']:
            out['chaine'] = _chaine(sig, [_cert(x) for x in a['certificats']], list(ancres or ()), a['date'])
    ok = out['empreinte_ok'] and out['nonce_ok'] and out['signature_ok'] and out['usage_horodatage']
    out['niveau'] = 'verifie' if ok and out['chaine'] == 'verifiee' else ('signature_seule' if ok and out['chaine'] == 'sans_ancre' else 'echec')
    out['libelle'] = NIVEAU_VERIF[out['niveau']]
    out['pyhanko'] = verifier_pyhanko(jeton, empreinte, ancres)
    return out


# 5.6.121 (lot P12, SG6) : serveur Linux — pyHanko dans un environnement séparé (venv sans les paquets du système, sa propre cryptography),
# installé par le paquet Debian (``deploy/pyhanko/installer-pyhanko.py``) ; ``actuel.json`` désigne son Python. Le Python du système n'est
# jamais modifié ; la validation y est faite par ``pyhanko_aide56121.py``, lancé en mode isolé, sans réseau.
ENV_SEPARE = Path('/opt/axiorhub-mail-agent/pyhanko56121')
DELAI_AIDE = 60


def env_separe():
    """Python de l'environnement séparé de pyHanko (serveur Linux), ou ``None`` (absent, illisible ou hors de son dossier)."""
    if os.name == 'nt':
        return None
    try:
        marque = json.loads((ENV_SEPARE / 'actuel.json').read_text(encoding='utf-8'))
        python = Path(str(marque.get('python') or ''))
        racine = ENV_SEPARE.resolve()
        dossier = python.parent.parent
        if not python.is_absolute() or dossier.parent.resolve() != racine or not dossier.name.startswith('env-') or not python.exists():
            return None
        return python
    except (OSError, ValueError, TypeError, AttributeError):
        return None


def pyhanko_disponible():
    try:
        import importlib.util
        if importlib.util.find_spec('pyhanko') is not None and importlib.util.find_spec('pyhanko_certvalidator') is not None:
            return True
    except (ImportError, ValueError):
        pass
    return env_separe() is not None


def _dans_le_processus():
    try:
        import importlib.util
        return importlib.util.find_spec('pyhanko') is not None and importlib.util.find_spec('pyhanko_certvalidator') is not None
    except (ImportError, ValueError):
        return False


def _par_env_separe(python, jeton, empreinte, ancres):
    """Validation par l'aide lancée avec le Python de l'environnement séparé (mode isolé, aucune variable d'AxiorHub transmise)."""
    import base64
    import subprocess
    aide = Path(__file__).resolve().with_name('pyhanko_aide56121.py')
    entree = json.dumps({'jeton': base64.b64encode(bytes(jeton)).decode('ascii'), 'empreinte': base64.b64encode(bytes(empreinte)).decode('ascii'),
                         'ancres': [base64.b64encode(bytes(x)).decode('ascii') for x in ancres or ()]}).encode('utf-8')
    env = {'PATH': '/usr/bin:/bin', 'LANG': 'C.UTF-8', 'PYTHONIOENCODING': 'utf-8'}
    if os.name == 'nt' and os.environ.get('SYSTEMROOT'):   # essais sous Windows : Python exige SYSTEMROOT
        env['SYSTEMROOT'] = os.environ['SYSTEMROOT']
    try:
        r = subprocess.run([str(python), '-I', '-B', str(aide)], input=entree, capture_output=True, timeout=DELAI_AIDE, check=False, env=env)
        out = json.loads((r.stdout or b'').decode('utf-8').strip().splitlines()[-1])
    except (OSError, subprocess.SubprocessError, ValueError, IndexError, UnicodeError):
        return {'disponible': True, 'erreur': 'environnement_separe_injoignable', 'moteur': 'environnement_separe'}
    if not isinstance(out, dict):
        return {'disponible': True, 'erreur': 'reponse_invalide', 'moteur': 'environnement_separe'}
    garde = {k: out[k] for k in ('disponible', 'version', 'intact', 'valide', 'confiance', 'erreur') if k in out}
    garde.update(disponible=True, moteur='environnement_separe')
    return garde


def verifier_pyhanko(jeton, empreinte, ancres=()):
    """Validation par pyHanko (sans recherche en ligne) quand il est installé : {'disponible', 'intact', 'valide', 'confiance', 'version'} ;
    dans le processus (postes, Docker) ou par l'environnement séparé du serveur Linux (SG6)."""
    if _dans_le_processus():
        from .pyhanko_aide56121 import valider
        return valider(jeton, empreinte, ancres)
    python = env_separe()
    if python is None:
        return {'disponible': False}
    return _par_env_separe(python, jeton, empreinte, ancres)


# ================================================================================================ réglages
def _dossier_secrets(desk):
    return Path(str(desk.c['state_dir'])).joinpath(*DOSSIER_SECRETS)


def _chemin_chaine(desk):
    return Path(str(desk.c['state_dir'])) / FICHIER_CHAINE


def adresse(valeur):
    v = str(valeur or '').strip()
    p = urlsplit(v)
    try:
        boucle = p.hostname in ('localhost',) or ipaddress.ip_address(p.hostname or '').is_loopback
    except ValueError:
        boucle = False
    if p.scheme not in ('https', 'http') or not p.hostname or p.username or p.password or p.fragment or (p.scheme == 'http' and not boucle):
        raise Stop('adresse_horodateur_invalide')
    return v


def reglages(desk):
    r = desk.settings(CLE, None) or {}
    out = {'url': str(r.get('url') or ''), 'nom': str(r.get('nom') or ''), 'politique': str(r.get('politique') or ''), 'compte': str(r.get('compte') or ''),
           'qualifie': bool(r.get('qualifie')), 'version': int(r.get('version') or 0), 'regle_le': str(r.get('regle_le') or '')}
    d = _dossier_secrets(desk)
    out['mot_de_passe'] = (d / 'mot_de_passe.secret').is_file()
    out['jeton'] = (d / 'jeton.secret').is_file()
    p = _chemin_chaine(desk)
    out['chaine'] = p.is_file() and not p.is_symlink()
    return out


def regle(desk):
    return bool(reglages(desk)['url'])


def ancres(desk):
    p = _chemin_chaine(desk)
    if not p.is_file() or p.is_symlink() or p.stat().st_size > MAX_CHAINE:
        return []
    try:
        return charger_chaine(p.read_text(encoding='ascii', errors='replace'))
    except Stop:
        return []


def chaine_pem(desk):
    p = _chemin_chaine(desk)
    if not p.is_file() or p.is_symlink() or p.stat().st_size > MAX_CHAINE:
        return ''
    return p.read_text(encoding='ascii', errors='replace')


def _admin(desk, acteur):
    owner, role = acteur
    if role == 'administrateur':
        return
    from .membres5650 import effective_rights
    try:
        if effective_rights(desk.c['state_dir'], owner, role).get('reglages'):
            return
    except Stop:
        pass
    raise Stop('role_insuffisant')


def enregistrer(desk, acteur, data):
    """Réglage versionné : adresse, nom et politique ; identifiants au coffre (jamais réaffichés) ; chaîne PEM ; fiche du registre."""
    from . import vault567
    _admin(desk, acteur)
    actuel = reglages(desk)
    try:
        if int(data.get('version', actuel['version'])) != actuel['version']:
            raise Stop('version_en_conflit')
    except (TypeError, ValueError):
        raise Stop('version_en_conflit') from None
    url = adresse(data.get('url'))
    politique = str(data.get('politique') or '').strip()
    if politique and not re.fullmatch(r'\d+(?:\.\d+){1,30}', politique):
        raise Stop('valeur_invalide')
    compte = str(data.get('compte') or '').strip()[:200]
    mdp, jet = str(data.get('mot_de_passe') or '').strip(), str(data.get('jeton') or '').strip()
    if (mdp and not compte and not actuel['compte']):
        raise Stop('identifiants_incomplets')
    pem = str(data.get('chaine') or '').strip()
    der = charger_chaine(pem) if pem else None
    d = _dossier_secrets(desk)
    if mdp:
        vault567.write(d / 'mot_de_passe.secret', mdp)
    if jet:
        vault567.write(d / 'jeton.secret', jet)
    if der is not None:
        from cryptography.hazmat.primitives.serialization import Encoding
        texte = ''.join(_cert(x).public_bytes(Encoding.PEM).decode('ascii') for x in der)
        p = _chemin_chaine(desk)
        if p.is_symlink():
            raise Stop('chaine_invalide')
        tmp = p.with_name('.' + p.name + '.tmp')
        tmp.write_text(texte, encoding='ascii')
        os.replace(tmp, p)
    neuf = {'url': url, 'nom': str(data.get('nom') or '').strip()[:120] or urlsplit(url).hostname, 'politique': politique, 'compte': compte or actuel['compte'],
            'qualifie': data.get('qualifie') in (True, 'on', '1', 'true', 'oui'), 'version': actuel['version'] + 1, 'regle_le': _now()}
    desk.setting(CLE, neuf)
    try:
        from .data_policy5689 import _ouvrir, enregistrer_prestataire
        db = _ouvrir(desk.c['state_dir'])
        try:
            ligne = db.execute('SELECT revision FROM prestataires5689 WHERE id=?', (PRESTATAIRE_ID,)).fetchone()
        finally:
            db.close()
        enregistrer_prestataire(desk, {'id': PRESTATAIRE_ID, 'nom': 'Horodatage : ' + neuf['nom'], 'hote': urlsplit(url).hostname, 'nature': 'prestataire',
                                       'public': False, 'admis': True, 'finalites': ['horodatage'], 'categories': [],
                                       'preuve': 'Prestataire d’horodatage choisi et réglé par le cabinet (seule l’empreinte des fichiers part).',
                                       'version': ligne['revision'] if ligne is not None else None}, acteur[0])
    except Exception:   # noqa: BLE001 — l'inscription est une commodité ; la politique des données reste appliquée à chaque sortie
        pass
    desk.audit('horodatage56121_regle', {'hote': urlsplit(url).hostname, 'qualifie': neuf['qualifie'], 'chaine': der is not None})
    return {'ok': True, 'version': neuf['version'], 'message': 'Horodatage réglé (identifiants gardés au coffre).'}


# ================================================================================================ demande d'un jeton
def _http(url):
    if HTTP_FABRIQUE is not None:
        return HTTP_FABRIQUE(url)
    from .common import HTTP
    return HTTP(url, timeout=30)


def _entetes(desk):
    import base64
    from .common import read_secret
    d = _dossier_secrets(desk)
    r = reglages(desk)
    h = {'Content-Type': 'application/timestamp-query', 'Accept': 'application/timestamp-reply'}
    if r['jeton']:
        h['Authorization'] = 'Bearer ' + read_secret(str(d / 'jeton.secret'))
    elif r['mot_de_passe'] and r['compte']:
        h['Authorization'] = 'Basic ' + base64.b64encode(('%s:%s' % (r['compte'], read_secret(str(d / 'mot_de_passe.secret')))).encode('utf-8')).decode()
    return h


def politique_sortie(desk, acteur, dossier=''):
    """Décision commune AVANT toute tentative : mode local strict, registre, dossier réservé ou exclu."""
    from . import data_policy5689 as dp
    r = reglages(desk)
    if not r['url']:
        raise Stop('horodateur_non_regle')
    dp.exiger(desk.c, OUTIL, PRESTATAIRE_ID, finalite='horodatage', dossiers=(dossier,) if dossier else (), labels=('empreinte',),
              acteur=acteur[0], role=acteur[1], local=False)
    return r


def horodater(desk, acteur, empreinte, dossier=''):
    """Jeton RFC 3161 pour une empreinte SHA-256 (octets) : {'jeton', 'verification', 'demande_le'} ; rien n'est gardé si le jeton ne
    répond pas exactement à la demande (empreinte, nonce)."""
    r = politique_sortie(desk, acteur, dossier)
    nonce = secrets.randbits(63)
    corps = requete(bytes(empreinte), nonce, r['politique'])
    url = r['url']
    brut = _http(url).request('POST', url, corps, _entetes(desk), MAX_REPONSE)
    if not isinstance(brut, (bytes, bytearray)) or not brut:
        raise Stop('reponse_horodateur_invalide')
    statut, jeton = lire_reponse(bytes(brut))
    if statut not in (0, 1) or not jeton:
        desk.audit('horodatage56121_refuse', {'statut': statut})
        raise Stop('horodatage_refuse')
    try:
        v = verifier(jeton, empreinte, ancres(desk), nonce=nonce)
    except Stop:
        raise Stop('reponse_horodateur_invalide') from None
    if not v['empreinte_ok']:
        raise Stop('empreinte_differente')
    if not v['nonce_ok']:
        raise Stop('nonce_different')
    desk.audit('horodatage56121_jeton', {'niveau': v['niveau'], 'date': v['date'], 'hote': urlsplit(url).hostname})
    return {'jeton': jeton, 'verification': v, 'demande_le': _now(), 'prestataire': r['nom'], 'qualifie_declare': r['qualifie']}


def tester(desk, acteur):
    """Essai : un jeton pour l'empreinte d'un texte fixe (aucune donnée du cabinet) ; certains prestataires le comptent comme un horodatage."""
    _admin(desk, acteur)
    out = horodater(desk, acteur, hashlib.sha256(b'AxiorHub - essai d horodatage').digest())
    v = out['verification']
    return {'ok': v['niveau'] != 'echec', 'niveau': v['niveau'], 'date': v['date'], 'prestataire': v['prestataire'],
            'message': '%s (jeton daté du %s).' % (v['libelle'], v['date'])}


# ================================================================================================ écran (réglage)
MOTEUR_PYHANKO = 'pyHanko installé : sa validation est faite en plus.'
MOTEUR_PYHANKO_SERVEUR = ('Serveur Linux : pyHanko installé dans un environnement séparé (le Python du système n’est pas modifié) : '
                          'sa validation est faite en plus.')
MOTEUR_POSTE = 'pyHanko absent sur ce poste : la vérification d’AxiorHub (signature, empreinte, chaîne) reste faite.'
MOTEUR_SERVEUR = ('Serveur Linux : la vérification se fait sans pyHanko (son environnement séparé n’est pas installé sur ce serveur). '
                  'AxiorHub vérifie lui-même la signature du prestataire, l’empreinte, l’identifiant du certificat et la chaîne réglée ; la révocation se '
                  'vérifie hors ligne avec la notice du coffre.')


def _poste():
    try:
        from .chatgpt5697 import est_poste
        return est_poste()
    except Exception:   # noqa: BLE001
        return False


def section_html(desk, peut_regler, droit=None):
    """Carte « Horodatage » ; ``droit`` (du dossier affiché, sinon du cabinet) : le renvoi à la liste de confiance de l'Union européenne
    (eIDAS) n'est fait que pour le droit français ; formulation neutre pour tout autre droit (5.6.121, lot QC)."""
    if droit is None:
        from .vocabulaire_qc56120 import droit_retenu
        droit = droit_retenu(desk)
    neutre = droit != 'FR'
    r = reglages(desk)
    etat = ('Réglé : %s%s.' % (r['nom'] or r['url'], (' (déclaré fiable par le cabinet)' if neutre else ' (déclaré qualifié par le cabinet)') if r['qualifie'] else '')) \
        if r['url'] else 'Non réglé.'
    if pyhanko_disponible():
        moteur = MOTEUR_PYHANKO if _dans_le_processus() or env_separe() is None else MOTEUR_PYHANKO_SERVEUR
    else:
        moteur = MOTEUR_POSTE if _poste() else MOTEUR_SERVEUR
    tete = ('<section class="ax-card sg121-carte" id="sg121-horodatage"><h2>%s</h2>'
            '<p class="sg121-note">Seule l’empreinte SHA-256 de chaque fichier part chez le prestataire, jamais le document. %s</p>'
            '<p role="status" class="sg121-etat">%s</p>') % ('Horodatage (RFC 3161)' if neutre else 'Horodatage qualifié (RFC 3161)', e(moteur), e(etat))
    if not peut_regler:
        return tete + '</section>'
    return tete + (
        '<details%s><summary>Régler le prestataire d’horodatage</summary>'
        '<form class="m5-form sg121-form" data-api="m56121/signature/horodatage/regler" data-reload><input type="hidden" name="version" value="%d">'
        '<label>Adresse du service (https)<input name="url" value="%s" required maxlength="300" inputmode="url"></label>'
        '<label>Nom du prestataire<input name="nom" value="%s" maxlength="120"></label>'
        '<label class="sg121-case"><input type="checkbox" name="qualifie"%s> %s</label>'
        '<label>Politique d’horodatage (OID, facultatif)<input name="politique" value="%s" maxlength="200"></label>'
        '<label>Compte (facultatif)<input name="compte" value="%s" maxlength="200" autocomplete="off"></label>'
        '<label>Mot de passe (facultatif, gardé au coffre)<input type="password" name="mot_de_passe" autocomplete="new-password" placeholder="%s"></label>'
        '<label>Jeton d’accès (facultatif, gardé au coffre)<input type="password" name="jeton" autocomplete="new-password" placeholder="%s"></label>'
        '<label>Chaîne de certificats du prestataire (PEM)<textarea name="chaine" rows="4" spellcheck="false" placeholder="-----BEGIN CERTIFICATE-----">%s</textarea></label>'
        '<button class="ax-btn" type="submit">Enregistrer</button><p class="m5-status" role="status" aria-live="polite"></p></form>'
        '<form class="m5-form sg121-form" data-api="m56121/signature/horodatage/tester"><button class="ax-btn ghost" type="submit">Tester (un jeton pour un texte fixe)</button>'
        '<p class="m5-status" role="status" aria-live="polite"></p></form></details></section>') % (
        '' if r['url'] else ' open', r['version'], e(r['url'], quote=True), e(r['nom'], quote=True), ' checked' if r['qualifie'] else '',
        e('Prestataire reconnu (qualification ou accréditation vérifiée) — déclaré par le cabinet' if neutre else
          'Prestataire qualifié (inscrit sur la liste de confiance de l’Union) — déclaré par le cabinet'),
        e(r['politique'], quote=True), e(r['compte'], quote=True), 'enregistré' if r['mot_de_passe'] else '', 'enregistré' if r['jeton'] else '', e(chaine_pem(desk)))


def resume(v):
    """Ligne lisible d'un verdict (coffre, écran)."""
    if not v:
        return 'Non horodaté.'
    ph = v.get('pyhanko') or {}
    extra = ''
    if ph.get('disponible') and 'valide' in ph:
        extra = ' ; pyHanko : %s' % ('intact et valide' if ph.get('intact') and ph.get('valide') else 'NON validé')
    return '%s ; date du jeton : %s%s.' % (v.get('libelle') or NIVEAU_VERIF.get(v.get('niveau'), ''), v.get('date', ''), extra)


def to_json(v):
    return json.dumps(v, ensure_ascii=False, sort_keys=True)
