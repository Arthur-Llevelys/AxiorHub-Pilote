"""5.6.117 (lot F, F4 ; lot C, C3) : signer ou faire signer électroniquement un ou plusieurs PDF d'un dossier — un seul circuit, cinq prestataires.

Demande de l'avocat (2026-12-04) : « signer ou faire signer électroniquement avec Certificat24 ou Documenso ou DocuSign… les documents PDF
présents dans un répertoire d'un dossier client ». Ce module ÉTEND le circuit des connexions (``connexions5652`` : préparer → fiche relue →
valider → envoyer → suivre → récupérer) au lieu d'en écrire un second :

- **Prestataires** : Youtrust (Yousign) et DocuSign (adaptateurs existants, étendus à plusieurs PDF), **Documenso** (C3, API v2 « enveloppes »)
  et **Certificat24** (application Nextcloud Certificate24, struktur AG) ajoutés ici comme fiches de connexion à part (même registre, même coffre,
  mêmes états, mêmes opérations ``connexion_ops5652``), et SignaturePDF (``signaturepdf56108``, signature par lien) appelé tel quel. Seuls les
  prestataires connectés ET testés, capacité d'envoi activée, sont proposés ; un prestataire par défaut se règle dans Paramètres › Connexions.
- **Deux parcours** : « Je signe » (l'avocat seul signataire) et « Faire signer » (signataires dans l'ordre choisi, proposés depuis les parties
  du dossier — ``fiche5698.parties`` — ou saisis ; chaque adresse est contrôlée ; l'avocat peut s'ajouter).
- **Plusieurs PDF** : une seule demande chez Yousign, DocuSign et Documenso ; une demande PAR PDF chez Certificat24 (l'application ne traite
  qu'un fichier par demande), ce que la fenêtre annonce ; un lien par PDF chez SignaturePDF.
- **Emplacement** : par défaut en bas à droite de la dernière page, déplaçable sur l'aperçu de la page (fractions de la page, origine en haut à
  gauche) ; converti côté serveur en points PDF (Yousign, DocuSign, Certificat24) ou en pourcentage (Documenso) d'après la taille réelle de la page.
- **Envoi** : chaque PDF est relu dans sa source de fichiers (``fichiers56103.ouvrir`` : droits, dossier réservé, même 404 neutre), figé par son
  empreinte SHA-256 ; le récapitulatif (fiche de chaque opération + empreintes) porte une empreinte d'ensemble ; « Valider et envoyer » exige la
  relecture cochée, la même empreinte et la même version ; les PDF sont relus juste avant l'envoi : un PDF changé ANNULE le récapitulatif
  (opérations « à revoir », rien n'est transmis). Validation par un compte qui a le droit « envoyer » (contrôle de ``connexions5652.validate``).
- **Politique des données** (la même que SignaturePDF vers une instance tierce) : correspondance confidentielle entre avocats et dossier réservé
  refusés d'office, puis ``data_policy5689.exiger`` (outil ``signature_lien``, finalité ``document_tiers``, destination = prestataire ; mode local
  strict : refus).
- **Suivi** : le relevé périodique des opérations (``connexions5652.poll``, tâche de surveillance) ne lit que les demandes en cours ; Documenso peut
  aussi prévenir par notification : le secret reçu est comparé en temps constant (``hmac.compare_digest``) au secret du coffre, l'état est RELU
  auprès de Documenso, et les fichiers ne sont téléchargés que par l'API (jamais depuis une adresse fournie par la notification).
- **Résultat** : PDF signé rangé à côté de l'original sous « <nom> - signé.pdf » (création exclusive, « (2) », « (3) »… si le nom est pris), preuve
  à côté (« <nom> - preuve de signature.pdf » : piste d'audit Yousign, certificat DocuSign ; relevé JSON pour Documenso et Certificat24) ; l'original
  n'est jamais remplacé. ``etats(desk, source, chemins)`` donne à l'explorateur l'état de chaque fichier (badge).
- **Niveau de signature** affiché tel qu'il est configuré : « signature électronique simple » pour Certificat24, SignaturePDF et Yousign
  (niveau ``electronic_signature`` envoyé) ; Documenso : la valeur saisie dans sa fiche, « simple » par défaut, jamais « qualifiée » par défaut.

Limites (à qualifier sans compte réel ; aucun appel réel pendant le développement, faux serveurs locaux seulement) :
- Documenso : routes et champs relevés le 2026-12-04 dans la documentation publique (``/api/v2/envelope/create`` en multipart ``payload`` +
  ``files``, ``/envelope/distribute``, ``/envelope/{id}``, ``/envelope/item/{id}/download?version=signed``, en-tête ``X-Documenso-Secret``) ;
  l'ordre des signataires (``meta.signingOrder``) et la forme exacte de la réponse de création restent à confirmer ; l'expiration se règle dans
  Documenso (aucune clé d'API documentée), elle n'est donc pas proposée.
- Certificat24 : formats lus dans le dépôt public de l'application (``appinfo/routes.php``, ``ApiController``, ``schema/request_metadata.json``) ;
  l'UNITÉ des coordonnées des champs n'y est pas écrite : AxiorHub envoie des points PDF, origine en haut à gauche (``UNITE_CERTIFICAT24``), à
  vérifier sur la première vraie demande ; la route de téléchargement du signé (``/apps/certificate24/download/signed/{id}``) attend
  l'identifiant de la demande (supposé) ; une réponse perdue n'est pas rapprochée automatiquement (aucune référence externe dans l'API).
- Emplacement des champs : rendu par chaque prestataire à vérifier sur un vrai envoi (taille minimale imposée par Yousign : 85 × 37 points).
"""
import base64
from datetime import date, datetime, timedelta, timezone
from html import escape as e
import hashlib
import hmac
import io
import json
from pathlib import PurePosixPath
import re
import secrets
import sqlite3
from urllib.parse import quote, urlencode, urlsplit
import uuid

from .adaptateurs5652 import Adapter
from .common import Stop, clean_path, load_matters, matter_display, under

PREFIXE = 'm56117/signature/'
ROUTE_NOTIFICATION = '/signature/documenso/notification'
SETTING_DEFAUT = 'signature56117:prestataire_defaut'
PRESTATAIRES = ('youtrust', 'docusign', 'documenso', 'certificat24', 'signaturepdf', 'docuseal')   # 5.6.121 (lot SG, SG1) : DocuSeal auto-hébergé
LIBELLES = {'youtrust': 'Yousign', 'docusign': 'DocuSign', 'documenso': 'Documenso', 'certificat24': 'Certificat24', 'signaturepdf': 'SignaturePDF (lien)',
            'docuseal': 'DocuSeal (serveur du cabinet)'}
SIMPLE = 'signature électronique simple'
NIVEAUX_DOCUMENSO = {'': SIMPLE + ' (réglage par défaut de Documenso)', 'simple': SIMPLE, 'avancee': 'signature électronique avancée',
                     'avancée': 'signature électronique avancée', 'qualifiee': 'signature électronique qualifiée', 'qualifiée': 'signature électronique qualifiée'}
PLUSIEURS = ('youtrust', 'docusign', 'documenso', 'docuseal')   # une demande pour tous les PDF
EXPIRATION = ('youtrust', 'docusign', 'docuseal')             # date d'expiration transmise
# 5.6.121 (lot SG, SG3) : niveau choisi par l'avocat pour la demande, parmi ceux que propose le prestataire (« avancée » et « qualifiée » :
# activées par le prestataire sur le compte du cabinet, à qualifier sur un envoi réel) ; DocuSeal, Certificat24, Documenso et SignaturePDF :
# signature simple seulement (jamais « qualifiée »).
NIVEAUX = {'simple': SIMPLE, 'avancee': 'signature électronique avancée', 'qualifiee': 'signature électronique qualifiée (eIDAS)'}
NIVEAUX_PROPOSES = {'youtrust': ('simple', 'avancee', 'qualifiee'), 'docusign': ('simple', 'avancee', 'qualifiee'), 'certificat24': ('simple',),
                    'documenso': ('simple',), 'docuseal': ('simple',), 'signaturepdf': ('simple',)}
TELEPHONE = re.compile(r'^\+[1-9]\d{7,14}$')
UNITE_CERTIFICAT24 = 'points'                               # à qualifier : points PDF, origine en haut à gauche
CHAMP_DEFAUT = {'x': 0.58, 'y': 0.84, 'l': 0.32, 'h': 0.08}  # bas à droite de la dernière page (fractions, origine en haut à gauche)
PAGE_A4 = (595.0, 842.0)
MAX_FICHIERS = 20
MAX_SIGNATAIRES = 10
MAX_PDF = 25 * 1024 * 1024
MAX_PAGES_LUES = 2000
EXPIRATION_MAX_JOURS = 365
COURRIEL = re.compile(r'^[^@\s<>"(),;:]{1,64}@[A-Za-z0-9](?:[A-Za-z0-9-]{0,62}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,62}[A-Za-z0-9])?)+$')
CLE = re.compile(r'^[A-Za-z0-9_.:-]{8,80}$')
ROLES = ('administrateur', 'avocat', 'assistant')
ETATS = {'a_preparer': 'À préparer', 'pret': 'Prêt (à valider)', 'en_cours': 'En cours de signature', 'partiellement_signe': 'Partiellement signé',
         'termine': 'Signé', 'refuse': 'Refusé', 'expire': 'Expiré', 'annule': 'Annulé', 'inconnu': 'État inconnu (à vérifier)', 'signe': 'PDF signé'}
ETATS_DEMANDE = {'preparee': 'Préparée : récapitulatif à valider', 'envoyee': 'Envoyée', 'partielle': 'Envoyée en partie (voir chaque PDF)',
                 'a_revoir': 'PDF modifié : récapitulatif annulé', 'annulee': 'Annulée'}
F = lambda name, label, secret=False, required=True, help='': {'name': name, 'label': label, 'secret': secret, 'required': required, 'help': help}
CAPS = {'signature.prepare': ('Préparer une signature', 'lecture', None), 'signature.send_approved': ('Envoyer pour signature (validée)', 'ecriture', 'envoyer'),
        'signature.status': ('Suivre la signature', 'lecture', None), 'signature.signed_document': ('Récupérer le signé et la preuve', 'lecture', None)}
SPECS = {
    'documenso': {
        'label': 'Documenso', 'family': 'signer_envoyer', 'sans_bac_a_sable': True,
        'auth': 'Jeton d’API de l’équipe Documenso (en-tête Authorization), gardé dans le coffre du serveur',
        'access': 'https://app.documenso.com/', 'access_label': 'Créer ou gérer mon compte Documenso',
        'docs': 'https://docs.documenso.com/docs/developers/api/documents', 'docs_label': 'Documentation de l’API',
        'fields': [F('adresse', 'Adresse de l’instance (https://app.documenso.com ou celle du cabinet)'), F('jeton', 'Jeton d’API', True),
                   F('secret_notification', 'Secret des notifications (facultatif)', True, False),
                   F('niveau', 'Niveau de signature réglé dans Documenso (facultatif : simple, avancée)', required=False)],
        'caps': dict(CAPS),
        'usage': 'Signature électronique de un ou plusieurs PDF dans une même enveloppe ; suivi par relevé périodique ou par notification.',
        'note': 'Aucun appel réel n’a été fait pendant le développement : premier envoi à qualifier sur l’instance du cabinet.'},
    'certificat24': {
        'label': 'Certificat24 (Certificate24 dans Nextcloud)', 'family': 'signer_envoyer', 'sans_bac_a_sable': True,
        'auth': 'Connexion Nextcloud déjà réglée, ou mot de passe d’application Nextcloud dédié à la signature (facultatif, gardé dans le coffre)',
        'access': 'https://www.certificate24.com', 'access_label': 'Créer ou gérer mon compte Certificate24',
        'docs': 'https://github.com/strukturag/nextcloud-certificate24', 'docs_label': 'Documentation de l’application',
        'fields': [F('compte', 'Compte Nextcloud de la clé d’accès (facultatif : par défaut celui de la connexion Nextcloud)', required=False),
                   F('cle_acces', 'Clé d’accès d’AxiorHub (mot de passe d’application Nextcloud dédié, facultatif)', True, False)],
        'caps': dict(CAPS),
        'usage': 'Signature électronique simple d’un PDF rangé dans Nextcloud ; une demande par PDF.',
        'note': 'L’identifiant et le secret du compte Certificate24 restent dans les réglages de l’application sur Nextcloud : AxiorHub n’en a pas besoin.'},
}
from .docuseal56121 import SPEC as _SPEC_DOCUSEAL   # noqa: E402 — 5.6.121 (lot SG, SG1) : fiche DocuSeal, même registre et même coffre
SPECS['docuseal'] = _SPEC_DOCUSEAL
MESSAGES = {
    'introuvable': 'Fichier ou dossier introuvable.', 'pdf_requis': 'Seuls les fichiers PDF peuvent être signés.', 'pdf_invalide': 'Ce fichier n’est pas un PDF lisible.',
    'fichier_trop_volumineux': 'PDF trop volumineux (25 Mo au plus).', 'aucun_fichier': 'Choisissez au moins un PDF.',
    'trop_de_fichiers': 'Vingt PDF au plus par demande.', 'fichier_en_double': 'Le même PDF figure deux fois.',
    'prestataire_indisponible': 'Ce prestataire n’est pas connecté et testé : réglez-le dans Paramètres › Connexions.',
    'aucun_signataire': 'Ajoutez au moins un signataire.', 'trop_de_signataires': 'Dix signataires au plus.',
    'courriel_invalide': 'Adresse électronique invalide : vérifiez chaque signataire.', 'signataire_en_double': 'La même adresse figure deux fois parmi les signataires.',
    'nom_signataire_requis': 'Indiquez le prénom et le nom de chaque signataire.', 'mon_courriel_requis': 'Indiquez votre adresse électronique pour signer vous-même.',
    'expiration_invalide': 'Date d’expiration invalide : une date à venir, dans l’année.', 'titre_requis': 'Indiquez l’objet de la demande.',
    'champ_invalide': 'Emplacement de signature invalide : replacez-le sur la page.', 'cle_requise': 'Demande incomplète : rechargez la page.',
    'cle_reutilisee': 'Demande déjà reçue avec un autre contenu : rechargez la page.', 'relecture_requise': 'Cochez la case : vous avez relu le récapitulatif.',
    'recapitulatif_modifie': 'Le récapitulatif a changé depuis son affichage : relisez-le avant de valider.',
    'document_modifie_depuis_validation': 'Un PDF a changé depuis la préparation : le récapitulatif est annulé. Préparez une nouvelle demande.',
    'version_en_conflit': 'La demande a changé entre-temps : rechargez-la.', 'demande_annulee': 'Cette demande est annulée.',
    'operation_deja_transmise': 'Une partie de la demande est déjà transmise au prestataire : AxiorHub ne la retire pas. Annulez-la chez le prestataire.',
    'correspondance_confidentielle': 'Correspondance confidentielle entre avocats : elle n’est jamais envoyée en signature.',
    'dossier_reserve_tiers': 'Dossier réservé : ses documents ne partent pas chez un prestataire de signature.',
    'mode_local_strict': 'Mode local strict : aucun envoi vers un prestataire de signature.',
    'controle_acces_indisponible': 'Contrôle des accès indisponible : rien n’a été fait.', 'stockage_injoignable': 'Stockage des fichiers injoignable : réessayez.',
    'role_insuffisant': 'Votre rôle ne permet pas cette action.', 'droit_envoyer_requis': 'Votre compte n’a pas le droit « envoyer » : demandez à un avocat du cabinet.',
    'certificat24_nextcloud_seulement': 'Certificat24 ne signe que les fichiers rangés dans Nextcloud.',
    'certificat24_nextcloud_requis': 'Adresse Nextcloud absente : réglez la connexion Nextcloud dans Paramètres.',
    'certificat24_identifiant_absent': 'Nextcloud n’a pas donné l’identifiant de ce fichier : vérifiez qu’il est bien dans Nextcloud.',
    'certificat24_unconfigured': 'Certificate24 n’est pas réglée sur Nextcloud : ouvrez « Réglages de Certificate24 dans Nextcloud ».',
    'certificat24_non_reglee': 'Certificate24 n’est pas réglée sur Nextcloud (ou le compte ne correspond pas) : ouvrez ses réglages dans Nextcloud.',
    'certificat24_invalid_account': 'Le compte Certificate24 réglé sur Nextcloud ne correspond plus : vérifiez ses réglages dans Nextcloud.',
    'certificat24_no_recipients': 'Certificate24 : aucun destinataire.', 'certificat24_invalid_email': 'Certificate24 refuse une adresse électronique.',
    'certificat24_duplicate_email': 'Certificate24 : la même adresse figure deux fois.', 'certificat24_unknown_user': 'Certificate24 : utilisateur Nextcloud inconnu.',
    'certificat24_invalid_metadata': 'Certificate24 refuse l’emplacement des signatures : replacez-les sur la page.',
    'certificat24_unknown_file': 'Certificate24 ne trouve pas ce fichier dans Nextcloud.', 'certificat24_error_accessing_file': 'Certificate24 ne peut pas lire ou modifier ce fichier.',
    'certificat24_invalid_filetype': 'Certificate24 n’accepte que les PDF.', 'certificat24_error_connecting': 'Certificate24 ne joint pas son service : réessayez plus tard.',
    'certificat24_introuvable': 'Demande inconnue de Certificate24.', 'certificat24_acces_refuse': 'Nextcloud refuse l’accès : vérifiez la clé d’accès d’AxiorHub.',
    'certificat24_demande_refusee': 'Certificate24 refuse la demande (adresse, doublon ou emplacement des signatures).',
    'certificat24_un_fichier_par_demande': 'Certificat24 traite un PDF par demande.',
    'adresse_documenso_invalide': 'Adresse Documenso invalide : https://… (http seulement pour une instance sur ce poste).',
    'signaturepdf_dossier_serveur_requis': 'SignaturePDF ne prend que les PDF d’un dossier client rangé sur le serveur.',
    'confirmation_tiers_requise': 'Cochez la seconde case : le PDF est déposé tel quel chez un tiers.',
    'secret_notification_refuse': 'Notification refusée.', 'notification_invalide': 'Notification illisible.',
    'niveau_non_propose': 'Ce prestataire ne propose pas ce niveau de signature : choisissez-en un autre.',
    'telephone_requis': 'Ce niveau demande le téléphone portable de chaque signataire (code par SMS, format +33…) : renseignez-le.'}
STATUTS = {'introuvable': '404 Not Found', 'role_insuffisant': '403 Forbidden', 'droit_envoyer_requis': '403 Forbidden', 'origine_ou_csrf_refuse': '403 Forbidden',
           'version_en_conflit': '409 Conflict', 'cle_reutilisee': '409 Conflict', 'recapitulatif_modifie': '409 Conflict',
           'document_modifie_depuis_validation': '409 Conflict', 'operation_deja_transmise': '409 Conflict', 'demande_annulee': '409 Conflict',
           'fichier_trop_volumineux': '413 Payload Too Large', 'controle_acces_indisponible': '503 Service Unavailable', 'stockage_injoignable': '503 Service Unavailable'}
SCHEMA = '''
CREATE TABLE IF NOT EXISTS signature56117(id TEXT PRIMARY KEY, owner TEXT NOT NULL, role TEXT NOT NULL, cle TEXT NOT NULL, empreinte_requete TEXT NOT NULL,
  dossier TEXT NOT NULL DEFAULT '', prestataire TEXT NOT NULL, connexion TEXT NOT NULL DEFAULT '', parcours TEXT NOT NULL, titre TEXT NOT NULL DEFAULT '',
  etat TEXT NOT NULL, signataires_json TEXT NOT NULL DEFAULT '[]', options_json TEXT NOT NULL DEFAULT '{}', erreur TEXT NOT NULL DEFAULT '',
  version INTEGER NOT NULL DEFAULT 1, cree_le TEXT NOT NULL, maj_le TEXT NOT NULL, UNIQUE(owner, cle));
CREATE TABLE IF NOT EXISTS signature56117_fichiers(demande TEXT NOT NULL, rang INTEGER NOT NULL, dossier TEXT NOT NULL DEFAULT '', source TEXT NOT NULL,
  chemin TEXT NOT NULL, nom TEXT NOT NULL, sha TEXT NOT NULL, taille INTEGER NOT NULL DEFAULT 0, pages INTEGER NOT NULL DEFAULT 0, fileid TEXT NOT NULL DEFAULT '',
  champs_json TEXT NOT NULL DEFAULT '[]', operation TEXT NOT NULL DEFAULT '', signe_chemin TEXT NOT NULL DEFAULT '', preuve_chemin TEXT NOT NULL DEFAULT '',
  maj_le TEXT NOT NULL, PRIMARY KEY(demande, rang));
CREATE INDEX IF NOT EXISTS signature56117_fichiers_chemin ON signature56117_fichiers(source, chemin);
CREATE INDEX IF NOT EXISTS signature56117_fichiers_signe ON signature56117_fichiers(source, signe_chemin);
'''
MIGRATIONS = (('signature56117_fichiers', 'releve_chemin', "ALTER TABLE signature56117_fichiers ADD COLUMN releve_chemin TEXT NOT NULL DEFAULT ''"),)   # 5.6.121 (lot SG)
EXPORT = (('dossiers', 'demandes_de_signature', 'signature56117', 'desk.sqlite3', 'dossier'),
          ('dossiers', 'fichiers_des_demandes_de_signature', 'signature56117_fichiers', 'desk.sqlite3', 'dossier'))


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _h(value):
    return hashlib.sha256(str(value or '').encode('utf-8')).hexdigest()[:16]


_PRET = set()


def ensure_schema(desk):
    cle = (str(desk.c.get('state_dir')) if isinstance(getattr(desk, 'c', None), dict) else '', id(desk.db))
    if cle in _PRET:
        return
    if desk.db.in_transaction:
        desk.db.commit()
    desk.db.executescript(SCHEMA)
    for table, colonne, sql in MIGRATIONS:   # 5.6.121 (lot SG) : migration additive (relevé du prestataire rangé à côté de sa preuve)
        if colonne not in {r[1] for r in desk.db.execute('PRAGMA table_info(%s)' % table)}:
            desk.db.execute(sql)
    desk.db.commit()
    if len(_PRET) > 256:   # 5.6.119 (R2) : une clé par connexion ouverte (id) : ensemble borné, préparation rejouable refaite une fois
        _PRET.clear()
    _PRET.add(cle)


# ================================================================================================ adaptateurs (Documenso, Certificat24)
def _multipart_fichiers(champs, fichiers):
    """Corps multipart avec un même nom de champ répété (``files`` de Documenso) : [(nom, nom_fichier, octets, type)]."""
    borne = 'axh' + secrets.token_hex(12)
    out = []
    for nom, valeur in champs.items():
        out.append(('--%s\r\nContent-Disposition: form-data; name="%s"\r\n\r\n%s\r\n' % (borne, nom, valeur)).encode('utf-8'))
    for nom, fichier, octets, type_ in fichiers:
        out.append(('--%s\r\nContent-Disposition: form-data; name="%s"; filename="%s"\r\nContent-Type: %s\r\n\r\n' % (
            borne, nom, re.sub(r'["\r\n\\]', '', fichier), type_)).encode('utf-8') + octets + b'\r\n')
    out.append(('--%s--\r\n' % borne).encode())
    return b''.join(out), 'multipart/form-data; boundary=' + borne


def adresse_documenso(valeur):
    """Adresse d'instance HTTPS sans chemin ni paramètre ; http seulement vers l'adresse de bouclage (instance sur ce poste)."""
    v = str(valeur or 'https://app.documenso.com').strip().rstrip('/')
    p = urlsplit(v)
    boucle = p.hostname in ('127.0.0.1', 'localhost')
    if p.scheme not in ('https', 'http') or not p.netloc or p.query or p.fragment or p.username or p.password or (p.scheme == 'http' and not boucle) \
            or p.path not in ('', '/'):
        raise Stop('adresse_documenso_invalide')
    return '%s://%s' % (p.scheme, p.netloc)


class Documenso(Adapter):
    """API v2 (enveloppes) : création (multipart ``payload`` + ``files``), distribution, lecture de l'enveloppe, téléchargement par l'API."""
    provider = 'documenso'
    version = '56117-1'

    @property
    def base(self):
        return adresse_documenso(self.ctx.params.get('adresse')) + '/api/v2'

    def headers(self):
        return {'Authorization': self.ctx.secret('jeton')}

    def identity(self):
        out = self.request('GET', '/envelope?' + urlencode({'page': 1, 'perPage': 1}))
        return {'compte': 'jeton Documenso reconnu', 'instance': urlsplit(self.base).netloc, 'enveloppes_visibles': int(out.get('count') or 0) if isinstance(out, dict) else 0}

    def cap_signature_send_approved(self, p):
        step = p.get('_step') or (lambda *a, **k: None)
        docs = p.get('documents') or []
        if not docs:
            raise Stop('aucun_fichier')
        signers = p.get('signers') or []
        recipients = []
        for i, s in enumerate(signers):
            fields = [{'identifier': j, 'type': 'SIGNATURE', 'page': int(c['page']), 'positionX': round(float(c['fx']) * 100, 2),
                       'positionY': round(float(c['fy']) * 100, 2), 'width': round(float(c['fl']) * 100, 2), 'height': round(float(c['fh']) * 100, 2)}
                      for j, d in enumerate(docs) for c in d.get('champs') or [] if int(c.get('signataire', -1)) == i]
            recipients.append({'email': s['email'], 'name': ('%s %s' % (s.get('first_name', ''), s.get('last_name', ''))).strip(), 'role': 'SIGNER',
                               'signingOrder': i + 1, 'fields': fields})
        meta = {'subject': str(p.get('title') or '')[:255], 'signingOrder': 'SEQUENTIAL' if p.get('ordre_impose') and len(signers) > 1 else 'PARALLEL'}
        if p.get('message'):
            meta['message'] = str(p['message'])[:1000]
        payload = {'type': 'DOCUMENT', 'title': str(p.get('title') or '')[:255], 'externalId': str(p.get('reference') or '')[:120], 'recipients': recipients, 'meta': meta}
        corps, type_ = _multipart_fichiers({'payload': json.dumps(payload, ensure_ascii=False)}, [('files', d['nom'], d['contenu'], 'application/pdf') for d in docs])
        cible = self.base + '/envelope/create'
        brut = self.ctx.http(cible).request('POST', cible, corps, {'Accept': 'application/json', **self.headers(), 'Content-Type': type_}, 2_000_000)
        try:
            out = json.loads(brut or b'{}')
        except ValueError:
            raise Stop('reponse_fournisseur_invalide') from None
        ident = str(out.get('id') or out.get('envelopeId') or (out.get('envelope') or {}).get('id') or (out.get('document') or {}).get('envelopeId') or '')
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,120}', ident):
            raise Stop('reponse_fournisseur_invalide')
        step('creation', ident)
        self.request('POST', '/envelope/distribute', {'envelopeId': ident})
        step('activation', ident)
        return {'remote_ref': ident, 'etat': 'pending'}

    def _enveloppe(self, ref):
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,120}', str(ref or '')):
            raise Stop('reference_invalide')
        return self.request('GET', '/envelope/' + quote(str(ref)))

    def cap_signature_status(self, p):
        out = self._enveloppe(p['remote_ref'])
        statut = str(out.get('status') or '').upper()
        dest = [{'nom': str(r.get('name') or '')[:120], 'courriel': str(r.get('email') or '')[:160], 'etat': str(r.get('signingStatus') or ''),
                 'signe_le': str(r.get('signedAt') or '')} for r in out.get('recipients') or [] if isinstance(r, dict)]
        etat = {'DRAFT': 'draft', 'COMPLETED': 'completed', 'REJECTED': 'rejected', 'CANCELLED': 'cancelled'}.get(statut, 'pending' if statut == 'PENDING' else 'inconnu')
        if etat == 'pending' and any(d['etat'] == 'SIGNED' for d in dest):
            etat = 'partiel'
        if etat == 'pending' and any(str(r.get('expired') or r.get('expirationStatus') or '').upper() in ('TRUE', 'EXPIRED') for r in out.get('recipients') or [] if isinstance(r, dict)):
            etat = 'expired'
        items = sorted([x for x in out.get('envelopeItems') or [] if isinstance(x, dict)], key=lambda x: (int(x.get('order') or 0)))
        return {'etat': etat, 'signataires': dest, 'elements': [str(x.get('id') or '') for x in items], 'termine_le': str(out.get('completedAt') or '')}

    def cap_signature_signed_document(self, p):
        st = self.cap_signature_status(p)
        if st['etat'] != 'completed':
            raise Stop('signature_non_terminee')
        fichiers = {}
        for j, item in enumerate(st['elements']):
            if not re.fullmatch(r'[A-Za-z0-9_-]{1,120}', item):
                raise Stop('reponse_fournisseur_invalide')
            pdf = self.request('GET', '/envelope/item/%s/download?version=signed' % quote(item), raw=True, accept='application/pdf')
            if not pdf.startswith(b'%PDF'):
                raise Stop('reponse_fournisseur_invalide')
            fichiers['%d/document_signe.pdf' % j] = pdf
        fichiers['releve.json'] = json.dumps({'prestataire': 'Documenso', 'enveloppe': p['remote_ref'], 'etat': 'COMPLETED', 'termine_le': st['termine_le'],
                                              'signataires': st['signataires'], 'releve_le': _now()}, ensure_ascii=False, indent=2).encode('utf-8')
        return {'etat': 'completed', 'fichiers': fichiers}

    def find_by_reference(self, reference):
        out = self.request('GET', '/envelope?' + urlencode({'page': 1, 'perPage': 50}))
        for x in (out.get('data') or []) if isinstance(out, dict) else []:
            if isinstance(x, dict) and x.get('externalId') == reference and re.fullmatch(r'[A-Za-z0-9_-]{1,120}', str(x.get('id') or '')):
                return str(x['id'])
        return ''


ERREURS_C24 = ('unconfigured', 'invalid_account', 'no_recipients', 'invalid_email', 'duplicate_email', 'unknown_user', 'invalid_metadata', 'unknown_file',
               'error_accessing_file', 'invalid_filetype', 'error_connecting')


def _erreur_c24(ex):
    """Erreur OCS de Certificate24 → code d'AxiorHub. Les 5xx et 401 gardent leur code (réponse incertaine, accès expiré)."""
    code = str(ex).split(':')[0]
    detail = getattr(ex, 'detail', None) or {}
    fournisseur = str((detail.get('provider_error') or {}).get('oauth') or (detail.get('provider_error') or {}).get('code') or '')
    if fournisseur in ERREURS_C24 and code != 'http_401' and not code.startswith('http_5'):
        return 'certificat24_' + fournisseur
    return {'http_412': 'certificat24_non_reglee', 'http_404': 'certificat24_introuvable', 'http_403': 'certificat24_acces_refuse',
            'http_400': 'certificat24_demande_refusee'}.get(code, code)


class Certificat24(Adapter):
    """Application Nextcloud Certificate24 par OCS (``/ocs/v2.php/apps/certificate24/api/v1``), sur le Nextcloud du cabinet ; un PDF par demande."""
    provider = 'certificat24'
    version = '56117-1'

    def __init__(self, ctx, nextcloud=None):
        super().__init__(ctx)
        self.nc_cfg = dict(nextcloud or {})

    @property
    def base(self):
        url = str(self.nc_cfg.get('url') or '').strip().rstrip('/')
        if not url:
            raise Stop('certificat24_nextcloud_requis')
        return url

    def _compte(self):
        return str(self.ctx.params.get('compte') or self.nc_cfg.get('username') or '').strip()

    def headers(self):
        h = {'OCS-APIRequest': 'true'}
        cle = self.ctx.optional_secret('cle_acces')
        if cle:
            compte = self._compte()
            if not compte:
                raise Stop('certificat24_compte_requis')
            h['Authorization'] = 'Basic ' + base64.b64encode(('%s:%s' % (compte, cle)).encode('utf-8')).decode()
            return h
        from .exapp5642 import nextcloud_http
        try:
            http = nextcloud_http(self.base, self.nc_cfg)
        except (KeyError, OSError):
            raise Stop('certificat24_nextcloud_requis') from None
        h.update({k: v for k, v in http.headers.items() if k.lower() != 'user-agent'})
        return h

    def _ocs(self, method, chemin, corps=None):
        url = self.base + '/ocs/v2.php/apps/certificate24/api/v1' + chemin + ('&' if '?' in chemin else '?') + 'format=json'
        try:
            out = self.request(method, '', corps, url=url)
        except Stop as ex:
            raise Stop(_erreur_c24(ex)) from None
        data = (out.get('ocs') or {}).get('data') if isinstance(out, dict) else None
        return data if isinstance(data, (dict, list)) else {}

    def identity(self):
        self._ocs('POST', '/settings/account/check')
        return {'compte': 'Certificate24 réglée sur Nextcloud', 'nextcloud': urlsplit(self.base).netloc}

    def fileid(self, chemin):
        """``oc:fileid`` d'un fichier par WebDAV (PROPFIND de profondeur 0) — dossier local synchronisé avec Nextcloud."""
        compte = self._compte()
        if not compte:
            raise Stop('certificat24_compte_requis')
        url = self.base + '/remote.php/dav/files/' + quote(compte, safe='') + quote(clean_path(chemin), safe='/')
        corps = b'<d:propfind xmlns:d="DAV:" xmlns:oc="http://owncloud.org/ns"><d:prop><oc:fileid/></d:prop></d:propfind>'
        try:
            brut = self.ctx.http(url).request('PROPFIND', url, corps, {**self.headers(), 'Depth': '0', 'Content-Type': 'application/xml; charset=utf-8'}, 500_000)
        except Stop as ex:
            raise Stop('introuvable' if str(ex) == 'http_404' else _erreur_c24(ex)) from None
        from .common import xml_bytes
        racine = xml_bytes(brut)
        valeur = racine.findtext('.//{http://owncloud.org/ns}fileid', '') or ''
        if not re.fullmatch(r'\d{1,20}', valeur):
            raise Stop('certificat24_identifiant_absent')
        return valeur

    def cap_signature_send_approved(self, p):
        step = p.get('_step') or (lambda *a, **k: None)
        docs = p.get('documents') or []
        if len(docs) != 1:
            raise Stop('certificat24_un_fichier_par_demande')
        d = docs[0]
        if not re.fullmatch(r'\d{1,20}', str(d.get('fileid') or '')):
            raise Stop('certificat24_identifiant_absent')
        dest = []
        for s in p.get('signers') or []:
            nom = ('%s %s' % (s.get('first_name', ''), s.get('last_name', ''))).strip()
            if s.get('nextcloud'):
                dest.append({'type': 'user', 'value': s['nextcloud'], 'display_name': nom})
            else:
                dest.append({'type': 'email', 'value': s['email'], 'display_name': nom})
        champs = []
        for k, c in enumerate(d.get('champs') or []):
            champ = {'id': 'axh-%d' % (k + 1), 'type': 'signature', 'page': int(c['page']), 'x': round(float(c['x']), 2), 'y': round(float(c['y']), 2),
                     'width': round(float(c['largeur']), 2), 'height': round(float(c['hauteur']), 2)}
            if len(dest) > 1:
                champ['recipient_idx'] = int(c['signataire'])
            champs.append(champ)
        corps = {'file_id': int(d['fileid']), 'recipients': dest, 'options': {'signed_save_mode': 'none'},
                 'metadata': {'version': '1.0', 'signature_fields': champs}}
        data = self._ocs('POST', '/share', corps)
        ident = str((data or {}).get('request_id') or '') if isinstance(data, dict) else ''
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,120}', ident):
            raise Stop('reponse_fournisseur_invalide')
        step('creation', ident)
        return {'remote_ref': ident, 'etat': 'ongoing'}

    def cap_signature_status(self, p):
        ref = str(p.get('remote_ref') or '')
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,120}', ref):
            raise Stop('reference_invalide')
        try:
            data = self._ocs('GET', '/share/' + quote(ref))
        except Stop as ex:
            if str(ex) == 'certificat24_introuvable':
                return {'etat': 'supprimee', 'signataires': []}
            raise
        dest = [{'nom': str(r.get('display_name') or r.get('value') or '')[:160], 'signe_le': str(r.get('signed') or '')}
                for r in (data.get('recipients') or []) if isinstance(r, dict)] if isinstance(data, dict) else []
        faits = [x for x in dest if x['signe_le']]
        etat = 'completed' if (isinstance(data, dict) and data.get('signed')) or (dest and len(faits) == len(dest)) else ('partiel' if faits else 'ongoing')
        return {'etat': etat, 'signataires': dest, 'signe_le': str(data.get('signed') or '') if isinstance(data, dict) else ''}

    def cap_signature_signed_document(self, p):
        st = self.cap_signature_status(p)
        if st['etat'] != 'completed':
            raise Stop('signature_non_terminee')
        url = self.base + '/index.php/apps/certificate24/download/signed/' + quote(str(p['remote_ref']))
        try:
            pdf = self.request('GET', '', url=url, raw=True, accept='application/pdf')
        except Stop as ex:
            raise Stop(_erreur_c24(ex)) from None
        if not pdf.startswith(b'%PDF'):
            raise Stop('reponse_fournisseur_invalide')
        releve = json.dumps({'prestataire': 'Certificate24', 'demande': p['remote_ref'], 'niveau': SIMPLE, 'signe_le': st.get('signe_le', ''),
                             'signataires': st['signataires'], 'releve_le': _now()}, ensure_ascii=False, indent=2).encode('utf-8')
        return {'etat': 'completed', 'fichiers': {'0/document_signe.pdf': pdf, 'releve.json': releve}}

    def find_by_reference(self, reference):
        return ''        # l'API n'a pas de référence externe : une réponse perdue se vérifie dans Certificate24


def adaptateur(desk, ctx):
    if ctx.provider == 'docuseal':   # 5.6.121 (lot SG, SG1)
        from .docuseal56121 import DocuSeal
        return DocuSeal(ctx)
    if ctx.provider == 'documenso':
        return Documenso(ctx)
    return Certificat24(ctx, (desk.c.get('nextcloud') or {}) if isinstance(getattr(desk, 'c', None), dict) else {})


# ================================================================================================ outils
def _acteur(acteur):
    if isinstance(acteur, (tuple, list)) and len(acteur) == 2 and str(acteur[0] or '').strip() and acteur[1] in ROLES:
        return str(acteur[0]).strip()[:200], str(acteur[1])
    raise Stop('role_insuffisant')


def _bool(v):
    return v in (True, 1, '1', 'true', 'on', 'oui')


def _sources(desk, auth, acteur):
    from . import fichiers56103 as FI
    return FI.sources(desk, auth, acteur)


def _ouvrir(desk, auth, acteur, source, chemin, sources_=None):
    """(source, chemin autorisé) d'un PDF ; absent, réservé ou hors racine : même 404 neutre (contrôle de ``fichiers56103``)."""
    from . import fichiers56103 as FI
    try:
        s, ch = FI.ouvrir(desk, auth, acteur, str(source or ''), str(chemin or ''), sources_)
    except Stop as ex:
        code = str(ex).split(':')[0]
        raise Stop(code if code in ('controle_acces_indisponible', 'stockage_injoignable') else 'introuvable') from None
    if PurePosixPath(ch).suffix.lower() != '.pdf':
        raise Stop('pdf_requis')
    return s, ch


def _lire(s, chemin):
    try:
        octets = s.lire(chemin, MAX_PDF)
    except Stop as ex:
        code = str(ex).split(':')[0]
        if code in ('fichier_trop_volumineux', 'piece_trop_volumineuse'):
            raise Stop('fichier_trop_volumineux') from None
        if code in ('introuvable', 'http_404', 'fichier_nextcloud_introuvable', 'chemin_est_un_dossier'):
            raise Stop('introuvable') from None
        raise Stop('stockage_injoignable') from None
    if not isinstance(octets, (bytes, bytearray)) or not bytes(octets[:5]).startswith(b'%PDF'):
        raise Stop('pdf_invalide')
    return bytes(octets)


def formats_pages(octets):
    """[(largeur, hauteur)] en points, rotation comprise ; [] si le PDF ne se lit pas (aperçu indisponible, taille A4 supposée)."""
    try:
        try:
            from pypdf import PdfReader
        except ImportError:
            from ._vendor.pypdf import PdfReader
        lecteur = PdfReader(io.BytesIO(octets))
        if lecteur.is_encrypted:
            return []
        out = []
        for page in list(lecteur.pages)[:MAX_PAGES_LUES]:
            boite = page.mediabox
            l, h = abs(float(boite.width)), abs(float(boite.height))
            if int(page.get('/Rotate') or 0) % 180 == 90:
                l, h = h, l
            out.append((round(l, 2) or PAGE_A4[0], round(h, 2) or PAGE_A4[1]))
        return out
    except Exception:   # noqa: BLE001 — PDF illisible par pypdf : l'aperçu du navigateur reste possible
        return []


def _visibles(desk, owner, role):
    from . import membres5650
    try:
        masques = set(membres5650.hidden_for(desk.c['state_dir'], owner, role)) | set(membres5650.viewer_hidden() or ())
        return [m for m in load_matters(desk.c) if str(m.get('id')) not in masques]
    except Stop:
        raise Stop('controle_acces_indisponible') from None
    except Exception:   # noqa: BLE001
        raise Stop('controle_acces_indisponible') from None


def _dossier(desk, acteur, dossier, fichiers):
    """Dossier AxiorHub des fichiers : celui indiqué (visible, et chaque fichier Nextcloud sous son répertoire) ou celui que révèle le chemin.
    Rend (id, dossier de ``load_matters`` ou None)."""
    owner, role = acteur
    matters = _visibles(desk, owner, role)
    dossier = str(dossier or '').strip()
    m = None
    if dossier:
        m = next((x for x in matters if str(x.get('id')) == dossier), None)
        if m is None:
            try:
                from . import fiche5698
                fiche5698._dossier(desk, fiche5698._acteur(acteur), dossier)
            except Stop:
                raise Stop('introuvable') from None
            except Exception:   # noqa: BLE001
                raise Stop('introuvable') from None
            return dossier, None
    racines = lambda x: [clean_path(r) for r in [x.get('path')] + list(x.get('paths') or []) if r]
    if m is not None:
        for source, chemin in fichiers:
            if source == 'nextcloud' and not any(under(chemin, r) for r in racines(m)):
                raise Stop('introuvable')
        return str(m['id']), m
    candidats = [x for x in matters if fichiers and all(src == 'nextcloud' and any(under(ch, r) for r in racines(x)) for src, ch in fichiers)]
    if candidats:
        m = max(candidats, key=lambda x: max(len(r) for r in racines(x)))
        return str(m['id']), m
    return '', None


def _moi(desk, auth, owner):
    nom = owner
    try:
        from .membres5650 import directory
        nom = (directory(desk, auth).get(owner) or {}).get('name') or owner
    except Exception:   # noqa: BLE001
        pass
    courriel = owner if COURRIEL.match(owner or '') else ''
    parts = str(nom or '').split()
    if courriel and nom == owner:
        parts = []
    return {'prenom': parts[0] if len(parts) > 1 else '', 'nom': ' '.join(parts[1:]) if len(parts) > 1 else (parts[0] if parts else ''), 'courriel': courriel}


def _proposes(desk, acteur, dossier):
    """Parties et contacts du dossier qui ont une adresse électronique (registre unique ``fiche5698.parties``), sans recopie."""
    if not dossier:
        return []
    try:
        from . import fiche5698
        data = fiche5698.parties(desk, acteur, dossier)
    except Exception:   # noqa: BLE001 — dossier hors registre ou registre indisponible : saisie manuelle
        return []
    out = []
    for p in data.get('parties') or []:
        courriel = str(p.get('courriel') or '').strip()
        if not COURRIEL.match(courriel):
            continue
        nom = str(p.get('nom') or '').strip()
        mots = nom.split()
        physique = p.get('type_personne') == 'physique'
        out.append({'nom_complet': nom, 'prenom': mots[0] if physique and len(mots) > 1 else '', 'nom': ' '.join(mots[1:]) if physique and len(mots) > 1 else nom,
                    'courriel': courriel, 'role': str(p.get('role_libelle') or '')})
    return out[:60]


def niveau(prestataire, row=None):
    if prestataire == 'documenso':
        valeur = ''
        if row is not None:
            try:
                valeur = str(json.loads(row['params_json'] or '{}').get('niveau') or '').strip().lower()
            except (ValueError, TypeError, KeyError, IndexError):
                valeur = ''
        return NIVEAUX_DOCUMENSO.get(valeur, valeur or NIVEAUX_DOCUMENSO[''])
    if prestataire == 'docusign':
        return 'selon le réglage du compte DocuSign (signature électronique simple par défaut)'
    return SIMPLE


def niveau_demande(prestataire, code, offre_niveau=''):
    """5.6.121 (lot SG, SG3) : (code, libellé) du niveau choisi par l'avocat ; sans choix : niveau d'origine du prestataire."""
    code = str(code or '').strip().lower()
    if not code:
        return '', offre_niveau or niveau(prestataire)
    if code not in NIVEAUX_PROPOSES.get(prestataire, ('simple',)):
        raise Stop('niveau_non_propose')
    return code, NIVEAUX[code]


def prestataires(desk, owner, role):
    """Prestataires proposés : connexions vérifiées dont l'envoi est activé (``_connections_for``), et SignaturePDF réglé et testé."""
    from . import connexions5652 as cx
    out = []
    vus = set()
    try:
        lignes = cx._connections_for(desk, 'signature.send_approved', owner)
    except Exception:   # noqa: BLE001 — connexions illisibles : aucun prestataire distant
        lignes = []
    for row in lignes:
        p = row['provider']
        if p not in PRESTATAIRES or p in vus:
            continue
        vus.add(p)
        out.append({'id': p, 'libelle': LIBELLES[p], 'connexion': row['id'], 'environnement': row['environment'], 'niveau': niveau(p, row),
                    'niveaux': list(NIVEAUX_PROPOSES.get(p, ('simple',))),
                    'plusieurs': p in PLUSIEURS, 'une_par_pdf': p == 'certificat24', 'expiration': p in EXPIRATION, 'emplacement': True,
                    'nextcloud_seulement': p == 'certificat24',
                    'remarque': {'certificat24': 'Une demande par PDF ; fichiers rangés dans Nextcloud seulement.',
                                 'documenso': 'Expiration réglée dans Documenso.',
                                 'docuseal': 'Instance DocuSeal du cabinet ; signataires identifiés par un code envoyé à leur adresse.'}.get(p, '')})
    try:
        from . import signaturepdf56108 as sp
        if sp.configure(desk) and role in sp.SIGNATAIRES:
            out.append({'id': 'signaturepdf', 'libelle': LIBELLES['signaturepdf'], 'connexion': '', 'environnement': '', 'niveau': SIMPLE, 'plusieurs': False,
                        'une_par_pdf': True, 'expiration': False, 'emplacement': False, 'lien': True, 'niveaux': ['simple'], 'cabinet': bool(sp.reglages(desk)['cabinet']),
                        'remarque': 'Un lien par PDF, à copier et adresser vous-même ; les signataires placent eux-mêmes leur signature.'})
    except Exception:   # noqa: BLE001
        pass
    return out


def defaut(desk):
    valeur = desk.settings(SETTING_DEFAUT, '')
    return valeur if valeur in PRESTATAIRES else ''


# ================================================================================================ fenêtre : contexte
def contexte(desk, auth, acteur, data):
    """Contenu de la fenêtre (lecture seule) : PDF retenus (droits relus), formats des pages, prestataires, signataires proposés."""
    ensure_schema(desk)
    acteur = _acteur(acteur)
    fichiers = data.get('fichiers') if isinstance(data.get('fichiers'), list) else []
    if not fichiers:
        raise Stop('aucun_fichier')
    if len(fichiers) > MAX_FICHIERS:
        raise Stop('trop_de_fichiers')
    toutes = _sources(desk, auth, acteur)
    vus, lignes = set(), []
    for f in fichiers:
        if not isinstance(f, dict):
            raise Stop('introuvable')
        s, ch = _ouvrir(desk, auth, acteur, f.get('source'), f.get('chemin'), toutes)
        if (s.ident, ch) in vus:
            raise Stop('fichier_en_double')
        vus.add((s.ident, ch))
        octets = _lire(s, ch)
        pages = formats_pages(octets)
        from .confidentiel5664 import is_confidential
        lignes.append({'source': s.ident, 'chemin': ch, 'nom': PurePosixPath(ch).name, 'taille': len(octets), 'pages': len(pages) or None,
                       'formats': [list(x) for x in pages[:MAX_PAGES_LUES]], 'confidentiel': is_confidential(PurePosixPath(ch).name),
                       'etat': etats(desk, s.ident, [ch]).get(ch)})
    did, m = _dossier(desk, acteur, data.get('dossier'), [(x['source'], x['chemin']) for x in lignes])
    liste = prestataires(desk, *acteur)
    d = defaut(desk)
    return {'fichiers': lignes, 'dossier': {'id': did, 'nom': matter_display(m) if m else did} if did else None, 'prestataires': liste,
            'defaut': d if any(p['id'] == d for p in liste) else (liste[0]['id'] if liste else ''), 'proposes': _proposes(desk, acteur, did),
            'moi': _moi(desk, auth, acteur[0]), 'champ_defaut': CHAMP_DEFAUT, 'max_signataires': MAX_SIGNATAIRES,
            'parametres': 'parametres?rubrique=connexions&famille=signer_envoyer#cx52'}


def pdf(desk, auth, acteur, source, chemin):
    """PDF d'aperçu (emplacement des signatures), après le même contrôle des droits ; aucune écriture."""
    acteur = _acteur(acteur)
    s, ch = _ouvrir(desk, auth, acteur, source, chemin)
    return PurePosixPath(ch).name, _lire(s, ch)


# ================================================================================================ préparation
def _signataires(data, parcours, moi, prestataire):
    if parcours == 'moi':
        s = data.get('moi') if isinstance(data.get('moi'), dict) else {}
        liste = [{'prenom': s.get('prenom') or moi.get('prenom'), 'nom': s.get('nom') or moi.get('nom'), 'courriel': s.get('courriel') or moi.get('courriel'), 'moi': True}]
        if not COURRIEL.match(str(liste[0]['courriel'] or '').strip()):
            raise Stop('mon_courriel_requis')
    else:
        liste = [x for x in (data.get('signataires') or []) if isinstance(x, dict)]
    if not liste:
        raise Stop('aucun_signataire')
    if len(liste) > MAX_SIGNATAIRES:
        raise Stop('trop_de_signataires')
    out, vus = [], set()
    for x in liste:
        prenom, nom = str(x.get('prenom') or '').strip()[:80], str(x.get('nom') or '').strip()[:80]
        courriel = str(x.get('courriel') or '').strip()[:160]
        if not COURRIEL.match(courriel):
            raise Stop('courriel_invalide')
        if not nom or (prestataire in ('youtrust', 'docusign') and not prenom):
            raise Stop('nom_signataire_requis')
        if courriel.casefold() in vus:
            raise Stop('signataire_en_double')
        vus.add(courriel.casefold())
        out.append({'prenom': prenom, 'nom': nom, 'courriel': courriel, 'moi': bool(x.get('moi'))})
    return out


def _champs(brut, nb_signataires, formats):
    """Un emplacement par signataire : page (1…n), fractions bornées ; points PDF calculés sur la taille réelle de la page."""
    brut = brut if isinstance(brut, list) else []
    pages = max(1, len(formats))
    out = []
    for i in range(nb_signataires):
        c = next((x for x in brut if isinstance(x, dict) and str(x.get('signataire')) == str(i)), None) or {}
        try:
            page = int(c.get('page') or pages)
            fx, fy = float(c.get('x', CHAMP_DEFAUT['x'] - 0.34 * (i % 2))), float(c.get('y', CHAMP_DEFAUT['y'] - 0.1 * (i // 2)))
            fl, fh = float(c.get('l', CHAMP_DEFAUT['l'])), float(c.get('h', CHAMP_DEFAUT['h']))
        except (TypeError, ValueError):
            raise Stop('champ_invalide') from None
        if not (1 <= page <= pages) or not (0.05 <= fl <= 0.6) or not (0.03 <= fh <= 0.3) or any(v != v for v in (fx, fy, fl, fh)):
            raise Stop('champ_invalide')
        fx, fy = min(max(fx, 0.0), 1.0 - fl), min(max(fy, 0.0), 1.0 - fh)
        l, h = formats[page - 1] if formats else PAGE_A4
        out.append({'signataire': i, 'page': page, 'fx': round(fx, 4), 'fy': round(fy, 4), 'fl': round(fl, 4), 'fh': round(fh, 4),
                    'x': round(fx * l, 2), 'y': round(fy * h, 2), 'largeur': round(fl * l, 2), 'hauteur': round(fh * h, 2)})
    return out


def _expiration(desk, valeur, prestataire):
    valeur = str(valeur or '').strip()
    if not valeur or prestataire not in EXPIRATION:
        return '', 0
    try:
        jour = date.fromisoformat(valeur[:10])
    except ValueError:
        raise Stop('expiration_invalide') from None
    from .acces5683 import today_of
    aujourdhui = today_of(desk)[0]
    ecart = (jour - aujourdhui).days
    if not 1 <= ecart <= EXPIRATION_MAX_JOURS:
        raise Stop('expiration_invalide')
    return jour.isoformat(), ecart


def _politique(desk, mid, noms, acteur, prestataire):
    """Même politique que SignaturePDF vers une instance tierce : correspondance confidentielle et dossier réservé refusés d'office, puis la
    décision commune (outil ``signature_lien``, finalité ``document_tiers``, mode local strict : refus)."""
    from . import data_policy5689 as dp
    from .confidentiel5664 import is_confidential
    if any(is_confidential(n) for n in noms):
        raise Stop('correspondance_confidentielle')
    if mid:
        try:
            from . import membres5650
            reserve = str(mid) in membres5650.load(desk.c['state_dir'])['reserves']
        except Exception:   # noqa: BLE001 — registre illisible : refus, jamais un envoi élargi
            raise Stop('controle_acces_indisponible') from None
        if reserve:
            raise Stop('dossier_reserve_tiers')
    dp.exiger(desk.c, 'signature_lien', prestataire, finalite='document_tiers', dossiers=(mid,) if mid else (), labels=('dossier', 'documents'),
              acteur=acteur[0], role=acteur[1], local=False)


def _fileid(desk, s, chemin, ad):
    """Identifiant Nextcloud du fichier (Certificat24) : propriété WebDAV de la source Nextcloud, ou PROPFIND pour un dossier local synchronisé."""
    from . import fichiers56103 as FI
    if not isinstance(s, FI.SourceNextcloud):
        raise Stop('certificat24_nextcloud_seulement')
    from .dav import DAV
    try:
        dav = s.dav
    except Stop:
        raise Stop('stockage_injoignable') from None
    if type(dav) is DAV and not getattr(dav, 'generic', False):
        valeur = str(s.proprietes(chemin).get('fileid') or '')
        if not re.fullmatch(r'\d{1,20}', valeur):
            raise Stop('certificat24_identifiant_absent')
        return valeur
    if getattr(dav, 'generic', False) or (s.desk.c.get('nextcloud') or {}).get('stockage_cloud'):
        raise Stop('certificat24_nextcloud_seulement')
    return ad.fileid(chemin)                                        # dossier local synchronisé : même chemin sous les fichiers du compte


def _empreinte_requete(data):
    garde = {k: data.get(k) for k in ('dossier', 'fichiers', 'parcours', 'prestataire', 'signataires', 'moi', 'ordre_impose', 'champs', 'titre', 'message', 'expiration')}
    if data.get('niveau_demande'):   # 5.6.121 (lot SG, SG3) : sans choix de niveau, l'empreinte d'origine est inchangée
        garde['niveau_demande'] = data.get('niveau_demande')
    return hashlib.sha256(json.dumps(garde, sort_keys=True, ensure_ascii=False, default=str).encode('utf-8')).hexdigest()


def preparer(desk, auth, acteur, data):
    """Prépare la demande : rien n'est transmis. Chaque PDF est relu (droits), figé par son empreinte ; une opération ``connexion_ops5652``
    (une par PDF pour Certificat24) ; rend le récapitulatif à valider. Même clé, même contenu : même demande."""
    from . import connexions5652 as cx
    ensure_schema(desk)
    acteur = _acteur(acteur)
    owner, role = acteur
    cle = str(data.get('cle') or '')
    if not CLE.fullmatch(cle):
        raise Stop('cle_requise')
    empreinte = _empreinte_requete(data)
    deja = desk.db.execute('SELECT * FROM signature56117 WHERE owner=? AND cle=?', (owner, cle)).fetchone()
    if deja:
        if deja['empreinte_requete'] != empreinte:
            raise Stop('cle_reutilisee')
        return {**recapitulatif(desk, acteur, deja['id']), 'rejoue': True}
    prestataire = str(data.get('prestataire') or '')
    offre = next((p for p in prestataires(desk, owner, role) if p['id'] == prestataire), None)
    if not offre:
        raise Stop('prestataire_indisponible')
    parcours = 'moi' if data.get('parcours') == 'moi' else 'autres'
    code_niveau, libelle_niveau = niveau_demande(prestataire, data.get('niveau_demande'), offre['niveau'])   # 5.6.121 (lot SG, SG3)
    titre = re.sub(r'\s+', ' ', str(data.get('titre') or '')).strip()[:120]
    if not titre and prestataire != 'signaturepdf':
        raise Stop('titre_requis')
    fichiers = data.get('fichiers') if isinstance(data.get('fichiers'), list) else []
    if not fichiers:
        raise Stop('aucun_fichier')
    if len(fichiers) > MAX_FICHIERS:
        raise Stop('trop_de_fichiers')
    toutes = _sources(desk, auth, acteur)
    lus, vus = [], set()
    for f in fichiers:
        if not isinstance(f, dict):
            raise Stop('introuvable')
        s, ch = _ouvrir(desk, auth, acteur, f.get('source'), f.get('chemin'), toutes)
        if (s.ident, ch) in vus:
            raise Stop('fichier_en_double')
        vus.add((s.ident, ch))
        octets = _lire(s, ch)
        lus.append({'s': s, 'source': s.ident, 'chemin': ch, 'nom': PurePosixPath(ch).name, 'sha': _sha(octets), 'taille': len(octets), 'formats': formats_pages(octets)})
    mid, m = _dossier(desk, acteur, data.get('dossier'), [(x['source'], x['chemin']) for x in lus])
    moi = _moi(desk, auth, owner)
    if prestataire == 'signaturepdf':
        from . import signaturepdf56108 as sp
        sp._peut_signer(desk, owner, role)
        if m is None or any(x['source'] != 'nextcloud' for x in lus):
            raise Stop('signaturepdf_dossier_serveur_requis')
        for x in lus:
            sp._chemin(m, x['chemin'])
        signataires = []
    else:
        signataires = _signataires(data, parcours, moi, prestataire)
        if code_niveau == 'avancee' and prestataire in ('youtrust', 'docusign'):   # 5.6.121 (lot SG, SG3) : code par SMS
            brut = [x for x in (data.get('signataires') or [data.get('moi') or {}]) if isinstance(x, dict)]
            for s, b in zip(signataires, brut):
                tel = re.sub(r'[\s.]', '', str(b.get('telephone') or ''))
                if not TELEPHONE.match(tel):
                    raise Stop('telephone_requis')
                s['telephone'] = tel
        _politique(desk, mid, [x['nom'] for x in lus], acteur, prestataire)
    expiration, jours = _expiration(desk, data.get('expiration'), prestataire)
    champs_brut = data.get('champs') if isinstance(data.get('champs'), dict) else {}
    for k, x in enumerate(lus):
        x['champs'] = _champs(champs_brut.get(str(k)) or champs_brut.get(x['chemin']), len(signataires), x['formats']) if signataires else []
    did = 's117-' + uuid.uuid4().hex[:20]
    ad = None
    if prestataire == 'certificat24':
        row = cx._row(desk, offre['connexion'])
        ad = cx.adapter(desk, row)
        for x in lus:
            x['fileid'] = _fileid(desk, x['s'], x['chemin'], ad)
    now = _now()
    mid_cx = str(m['id']) if m is not None else ''
    options = {'expiration': expiration, 'ordre_impose': _bool(data.get('ordre_impose')) and len(signataires) > 1, 'message': str(data.get('message') or '')[:1000],
               'niveau': libelle_niveau, 'niveau_code': code_niveau, 'connexion': offre['connexion']}
    desk.db.execute('INSERT INTO signature56117(id,owner,role,cle,empreinte_requete,dossier,prestataire,connexion,parcours,titre,etat,signataires_json,options_json,'
                    'cree_le,maj_le) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                    (did, owner, role, cle, empreinte, mid, prestataire, offre['connexion'], parcours, titre, 'preparee',
                     json.dumps(signataires, ensure_ascii=False), json.dumps(options, ensure_ascii=False), now, now))
    for k, x in enumerate(lus):
        desk.db.execute('INSERT INTO signature56117_fichiers(demande,rang,dossier,source,chemin,nom,sha,taille,pages,fileid,champs_json,maj_le) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                        (did, k, mid, x['source'], x['chemin'], x['nom'], x['sha'], x['taille'], len(x['formats']), x.get('fileid', ''),
                         json.dumps(x['champs']), now))
    desk.db.commit()
    if prestataire != 'signaturepdf':
        signers = [{'first_name': s['prenom'] or '-', 'last_name': s['nom'], 'email': s['courriel'], 'order': (i + 1) if options['ordre_impose'] else 1,
                    **({'telephone': s['telephone']} if s.get('telephone') else {})} for i, s in enumerate(signataires)]
        if prestataire == 'certificat24' and parcours == 'moi' and ad is not None and ad._compte() and not COURRIEL.match(ad._compte()):
            signers[0]['nextcloud'] = ad._compte()                    # « Je signe » : l'avocat signe dans son propre Nextcloud
        groupes = [[x] for x in lus] if prestataire == 'certificat24' else [lus]
        try:
            for groupe in groupes:
                payload = {'title': titre, 'message': options['message'], 'signers': signers, 'ordre_impose': options['ordre_impose'], 'parcours': parcours,
                           'niveau': libelle_niveau, 'niveau_demande': code_niveau, 'demande56117': did, 'expiration': expiration, 'expiration_jours': jours,
                           'documents56117': [{'source': x['source'], 'chemin': x['chemin'], 'nom': x['nom'], 'sha': x['sha'], 'taille': x['taille'],
                                               'fileid': x.get('fileid', ''), 'champs': x['champs']} for x in groupe]}
                op = cx.prepare(desk, owner, role, 'signature.preparer', {**payload, 'matter': mid_cx, 'connection': offre['connexion'], 'declencheur': 'fenetre_signature'})
                for x in groupe:
                    desk.db.execute('UPDATE signature56117_fichiers SET operation=? WHERE demande=? AND chemin=? AND source=?', (op['id'], did, x['chemin'], x['source']))
            desk.db.commit()
        except Stop:
            desk.db.execute("UPDATE signature56117 SET etat='annulee', erreur='preparation_impossible', maj_le=? WHERE id=?", (_now(), did))
            desk.db.commit()
            raise
    desk.audit('signature56117_preparee', {'demande': did, 'prestataire': prestataire, 'fichiers': len(lus), 'signataires': len(signataires), 'dossier': _h(mid)})
    return recapitulatif(desk, acteur, did)


# ================================================================================================ récapitulatif, validation, suivi
def _demande(desk, acteur, did):
    ensure_schema(desk)
    row = desk.db.execute('SELECT * FROM signature56117 WHERE id=?', (str(did or ''),)).fetchone()
    if not row:
        raise Stop('introuvable')
    owner, role = acteur
    if row['owner'] != owner and role != 'administrateur':
        raise Stop('introuvable')
    if row['dossier']:                                     # dossier devenu réservé pour ce compte : même 404 neutre
        try:
            from . import membres5650
            masques = set(membres5650.hidden_for(desk.c['state_dir'], owner, role)) | set(membres5650.viewer_hidden() or ())
        except Exception:   # noqa: BLE001 — registre illisible : refus, jamais un accès élargi
            raise Stop('controle_acces_indisponible') from None
        if row['dossier'] in masques:
            raise Stop('introuvable')
    return dict(row)


def _fichiers(desk, did):
    return [dict(r) for r in desk.db.execute('SELECT * FROM signature56117_fichiers WHERE demande=? ORDER BY rang', (did,))]


def _op(desk, op_id):
    if not op_id or op_id.startswith('sp:'):
        return None
    r = desk.db.execute('SELECT * FROM connexion_ops5652 WHERE id=?', (op_id,)).fetchone()
    return dict(r) if r else None


def etat_operation(op, prestataire=''):
    """État de signature d'une opération (vocabulaire commun de la fenêtre et des badges)."""
    if op is None:
        return 'a_preparer'
    st, distant = op['state'], str(op.get('remote_status') or '').lower()
    if st in ('a_valider', 'echec_avant_envoi'):
        return 'pret'
    if st in ('a_revalider', 'a_revalider_compte'):
        return 'a_preparer'
    if st in ('annulee', 'remplacee'):
        return 'annule'
    if st in ('terminee', 'archivage_a_reprendre', 'archivage_en_echec'):
        return 'termine'
    if st == 'refusee_distante':
        if distant in ('declined', 'rejected'):
            return 'refuse'
        if distant == 'expired':
            return 'expire'
        return 'annule'
    if st in ('envoyee', 'envoi_en_cours', 'validee'):
        return 'partiellement_signe' if distant in ('partiel', 'partially_signed') else 'en_cours'
    return 'inconnu'


def _etat_signaturepdf(desk, ident):
    try:
        r = desk.db.execute('SELECT state FROM signaturepdf56108 WHERE id=?', (ident,)).fetchone()
    except sqlite3.Error:
        return 'inconnu'
    if not r:
        return 'inconnu'
    return {'lien_cree': 'en_cours', 'manuel': 'en_cours', 'rangement_en_cours': 'en_cours', 'signe_range': 'termine', 'close': 'annule',
            'echec': 'inconnu', 'resultat_a_verifier': 'inconnu', 'depot_en_cours': 'en_cours'}.get(r['state'], 'inconnu')


def _etat_fichier(desk, demande, f):
    if demande['etat'] == 'annulee' and not f['operation']:
        return 'annule'
    if demande['prestataire'] == 'signaturepdf':
        if f['operation'].startswith('sp:'):
            return _etat_signaturepdf(desk, f['operation'][3:])
        return 'annule' if demande['etat'] == 'annulee' else ('a_preparer' if demande['etat'] == 'a_revoir' else 'pret')
    return etat_operation(_op(desk, f['operation']), demande['prestataire'])


def recapitulatif(desk, acteur, did):
    """Ce qui ENGAGE le cabinet, relu avant validation : compte, environnement, niveau, PDF et empreintes, signataires et ordre, emplacements,
    expiration. L'empreinte d'ensemble couvre la fiche de chaque opération (``connexions5652.sheet``) et les empreintes des PDF."""
    from . import connexions5652 as cx
    acteur = _acteur(acteur)
    d = _demande(desk, acteur, did)
    fichiers = _fichiers(desk, did)
    opts = json.loads(d['options_json'] or '{}')
    ops, fiches = [], []
    for op_id in dict.fromkeys(f['operation'] for f in fichiers if f['operation'] and not f['operation'].startswith('sp:')):
        try:
            fiche = cx.sheet(desk, acteur[0], acteur[1], op_id)
        except Stop:
            continue
        fiches.append(fiche['empreinte'])
        ops.append({'id': op_id, 'etat': fiche['etat'], 'etat_libelle': fiche['etat_libelle'], 'version': fiche['version'], 'compte': fiche['compte'],
                    'documents': fiche.get('documents') or [], 'erreur': fiche['erreur'], 'empreinte': fiche['empreinte']})
    lignes = []
    for f in fichiers:
        etat = _etat_fichier(desk, d, f)
        lignes.append({'rang': f['rang'], 'source': f['source'], 'chemin': f['chemin'], 'nom': f['nom'], 'empreinte': f['sha'], 'taille': f['taille'],
                       'pages': f['pages'], 'champs': json.loads(f['champs_json'] or '[]'), 'operation': f['operation'], 'etat': etat,
                       'etat_libelle': ETATS.get(etat, etat), 'signe': PurePosixPath(f['signe_chemin']).name if f['signe_chemin'] else '',
                       'preuve': PurePosixPath(f['preuve_chemin']).name if f['preuve_chemin'] else ''})
    total = hashlib.sha256(json.dumps({'fiches': fiches, 'fichiers': [(x['chemin'], x['empreinte']) for x in lignes], 'prestataire': d['prestataire'],
                                       'signataires': d['signataires_json'], 'options': opts, 'titre': d['titre']}, sort_keys=True).encode()).hexdigest()
    avertissements = []
    if d['prestataire'] == 'certificat24' and len(lignes) > 1:
        avertissements.append('Certificat24 traite un PDF par demande : %d demandes seront envoyées.' % len(lignes))
    if d['prestataire'] == 'signaturepdf':
        avertissements.append('Un lien de signature par PDF : AxiorHub ne l’envoie à personne, vous l’adressez vous-même.')
        try:
            from . import signaturepdf56108 as sp
            if not sp.reglages(desk)['cabinet']:
                avertissements.append(sp.AVERTISSEMENT_TIERS)
        except Exception:   # noqa: BLE001
            pass
    return {'demande': d['id'], 'version': d['version'], 'etat': d['etat'], 'etat_libelle': ETATS_DEMANDE.get(d['etat'], d['etat']), 'prestataire': d['prestataire'],
            'prestataire_libelle': LIBELLES.get(d['prestataire'], d['prestataire']), 'niveau': opts.get('niveau') or SIMPLE, 'parcours': d['parcours'],
            'titre': d['titre'], 'message': opts.get('message', ''), 'expiration': opts.get('expiration', ''), 'ordre_impose': bool(opts.get('ordre_impose')),
            'signataires': json.loads(d['signataires_json'] or '[]'), 'fichiers': lignes, 'operations': ops, 'empreinte': total,
            'avertissements': avertissements, 'erreur': d['erreur'], 'tiers': d['prestataire'] == 'signaturepdf' and any('tiers' in a for a in avertissements)}


def _maj(desk, did, version, **champs):
    champs['maj_le'] = _now()
    cur = desk.db.execute('UPDATE signature56117 SET %s, version=version+1 WHERE id=? AND version=?' % ', '.join(k + '=?' for k in champs),
                          tuple(champs.values()) + (did, version))
    desk.db.commit()
    if not cur.rowcount:
        raise Stop('version_en_conflit')
    return version + 1


def _a_revoir(desk, did, version, ops):
    for op_id in ops:
        desk.db.execute("UPDATE connexion_ops5652 SET state='a_revalider',error='document_modifie_depuis_validation',locked_until='',version=version+1,updated=? "
                        "WHERE id=? AND state IN ('a_valider','echec_avant_envoi')", (_now(), op_id))
    desk.db.commit()
    try:
        _maj(desk, did, version, etat='a_revoir', erreur='document_modifie_depuis_validation')
    except Stop:
        pass
    desk.audit('signature56117_a_revoir', {'demande': did})


def valider(desk, auth, acteur, data):
    """« Valider et envoyer » : relecture cochée, même empreinte du récapitulatif, même version ; PDF relus juste avant l'envoi (un PDF changé
    annule le récapitulatif) ; puis UNE validation par opération (``connexions5652.validate`` : droit « envoyer », compte inchangé, bail,
    étapes journalisées). Second clic : la demande déjà envoyée est rendue, rien n'est renvoyé."""
    from . import connexions5652 as cx, pause5629
    acteur = _acteur(acteur)
    owner, role = acteur
    d = _demande(desk, acteur, data.get('demande'))
    if d['etat'] in ('envoyee', 'partielle'):
        return {**recapitulatif(desk, acteur, d['id']), 'rejoue': True}
    if d['etat'] == 'annulee':
        raise Stop('demande_annulee')
    if d['etat'] == 'a_revoir':
        raise Stop('document_modifie_depuis_validation')
    if not _bool(data.get('relu')):
        raise Stop('relecture_requise')
    try:
        version = int(data.get('version'))
    except (TypeError, ValueError):
        raise Stop('version_en_conflit') from None
    if version != d['version']:
        raise Stop('version_en_conflit')
    recap = recapitulatif(desk, acteur, d['id'])
    if str(data.get('empreinte') or '') != recap['empreinte']:
        raise Stop('recapitulatif_modifie')
    fichiers = _fichiers(desk, d['id'])
    ops = list(dict.fromkeys(f['operation'] for f in fichiers if f['operation'] and not f['operation'].startswith('sp:')))
    if d['prestataire'] == 'signaturepdf':
        from . import signaturepdf56108 as sp
        sp._peut_signer(desk, owner, role)
    else:
        from .membres5650 import effective_rights
        try:
            droits = effective_rights(desk.c['state_dir'], owner, role)
        except Stop:
            droits = {'envoyer': True} if role == 'administrateur' else {}
        if not droits.get('envoyer'):
            raise Stop('droit_envoyer_requis')
    toutes = _sources(desk, auth, acteur)
    contenus = {}
    for f in fichiers:                                         # relecture de chaque PDF : rien ne part si un seul a changé
        try:
            s, ch = _ouvrir(desk, auth, acteur, f['source'], f['chemin'], toutes)
            octets = _lire(s, ch)
        except Stop as ex:
            if str(ex) in ('introuvable', 'pdf_invalide'):
                _a_revoir(desk, d['id'], d['version'], ops)
                raise Stop('document_modifie_depuis_validation') from None
            raise
        if _sha(octets) != f['sha']:
            _a_revoir(desk, d['id'], d['version'], ops)
            raise Stop('document_modifie_depuis_validation')
        contenus[(f['source'], f['chemin'])] = octets
    if d['parcours'] != 'moi':   # 5.6.122 (HV7) : PDF exacts relus ci-dessus, vérifiés avant tout envoi à d'autres signataires
        from . import controle_envoi56122 as hv7
        if hv7.actif(desk):
            hv7.exiger(desk, *_manifeste_demande(d, fichiers, contenus))
    if d['parcours'] != 'moi':   # 5.6.121 (lot CO) : envoi à d'autres signataires : versions exactes validées au dernier niveau (inactif sans circuit)
        from .collab56121 import exiger_validation
        exiger_validation(desk, 'signature', d['dossier'], [f['sha'] for f in fichiers], owner)
    pause5629.checkpoint(desk)
    version = _maj(desk, d['id'], d['version'], erreur='')
    erreurs = []
    if d['prestataire'] == 'signaturepdf':
        from . import signaturepdf56108 as sp
        liens = []
        for f in fichiers:
            try:
                out = sp.preparer(desk, {'cle': ('%s-%d' % (d['id'], f['rang']))[:80], 'matter': d['dossier'], 'chemin': f['chemin'], 'confirmer': True,
                                         'confirmer_tiers': data.get('confirmer_tiers')}, owner, role, auth)
            except Stop as ex:
                erreurs.append(str(ex).split(':')[0])
                continue
            desk.db.execute('UPDATE signature56117_fichiers SET operation=?, maj_le=? WHERE demande=? AND rang=?', ('sp:' + out['demande'], _now(), d['id'], f['rang']))
            desk.db.commit()
            liens.append({'nom': f['nom'], 'lien': out.get('lien') or '', 'message': out.get('message', '')})
        _maj(desk, d['id'], version, etat='envoyee' if not erreurs else ('partielle' if liens else 'preparee'), erreur=erreurs[0] if erreurs else '')
        desk.audit('signature56117_envoyee', {'demande': d['id'], 'prestataire': 'signaturepdf', 'erreurs': len(erreurs)})
        if erreurs and not liens:
            raise Stop(erreurs[0])
        return {**recapitulatif(desk, acteur, d['id']), 'liens': liens}
    par_op = {}
    for f in fichiers:
        par_op.setdefault(f['operation'], []).append(f)

    def chargeur(liste):
        def documents(op, payload):
            out = []
            for x in payload.get('documents56117') or []:
                octets = contenus.get((x['source'], x['chemin']))
                if octets is None or _sha(octets) != x.get('sha'):
                    desk.db.execute("UPDATE connexion_ops5652 SET state='a_revalider',error='document_modifie_depuis_validation',locked_until='',updated=? WHERE id=?",
                                    (_now(), op['id']))
                    desk.db.commit()
                    raise Stop('document_modifie_depuis_validation')
                out.append({'nom': x['nom'], 'contenu': octets, 'champs': x.get('champs') or [], 'fileid': x.get('fileid', '')})
            return out
        return documents
    envoyees = 0
    for op_id in ops:
        op = _op(desk, op_id)
        fiche = next((o for o in recap['operations'] if o['id'] == op_id), None)
        if op is None or fiche is None:
            erreurs.append('operation_absente')
            continue
        try:
            out = cx.validate(desk, owner, role, op_id, op['version'], fiche['empreinte'], documents=chargeur(par_op.get(op_id, [])))
            if out['state'] in ('envoyee', 'terminee'):
                envoyees += 1
        except Stop as ex:
            erreurs.append(str(ex).split(':')[0])
    if 'document_modifie_depuis_validation' in erreurs and not envoyees:
        _a_revoir(desk, d['id'], version, ops)
        raise Stop('document_modifie_depuis_validation')
    etat = 'envoyee' if not erreurs else ('partielle' if envoyees else 'preparee')
    _maj(desk, d['id'], version, etat=etat, erreur=erreurs[0] if erreurs else '')
    desk.audit('signature56117_envoyee', {'demande': d['id'], 'prestataire': d['prestataire'], 'operations': len(ops), 'envoyees': envoyees, 'erreurs': len(erreurs)})
    if erreurs and not envoyees:
        raise Stop(erreurs[0])
    return recapitulatif(desk, acteur, d['id'])


def _manifeste_demande(d, fichiers, contenus):
    from .controle_envoi56122 import manifeste_fichiers
    signataires = [x for x in json.loads(d['signataires_json'] or '[]') if isinstance(x, dict)]
    m = manifeste_fichiers([{'nom': f['nom'], 'octets': contenus[(f['source'], f['chemin'])]} for f in fichiers], 'signature',
                           [str(x.get('courriel') or '') for x in signataires if not x.get('moi')], 'Demande de signature', '')
    return m, d['dossier'] or '', 'signature:' + d['id']


def manifeste_controle(desk, auth, acteur, did):
    """5.6.122 (HV7) : PDF de la demande relus dans leur source (empreinte comparée) et signataires, pour « Vérifier avant remise »."""
    acteur = _acteur(acteur)
    d = _demande(desk, acteur, did)
    if d['parcours'] == 'moi':
        raise Stop('controle_envoi_source')
    toutes = _sources(desk, auth, acteur)
    fichiers = _fichiers(desk, d['id'])
    contenus = {}
    for f in fichiers:
        s, ch = _ouvrir(desk, auth, acteur, f['source'], f['chemin'], toutes)
        octets = _lire(s, ch)
        if _sha(octets) != f['sha']:
            raise Stop('document_modifie_depuis_validation')
        contenus[(f['source'], f['chemin'])] = octets
    return _manifeste_demande(d, fichiers, contenus)


def annuler(desk, acteur, data):
    """Annule une demande non transmise (opérations « à valider » annulées) ; une demande déjà transmise n'est pas retirée par AxiorHub."""
    from . import connexions5652 as cx
    acteur = _acteur(acteur)
    d = _demande(desk, acteur, data.get('demande'))
    if d['etat'] == 'annulee':
        return recapitulatif(desk, acteur, d['id'])
    if d['etat'] in ('envoyee', 'partielle'):
        raise Stop('operation_deja_transmise')
    for f in _fichiers(desk, d['id']):
        if f['operation'].startswith('sp:'):
            raise Stop('operation_deja_transmise')
        op = _op(desk, f['operation'])
        if op and op['state'] in ('a_valider', 'a_revalider', 'a_revalider_compte', 'echec_avant_envoi'):
            cx.cancel(desk, acteur[0], acteur[1], op['id'])
    desk.db.execute("UPDATE signature56117 SET etat='annulee', version=version+1, maj_le=? WHERE id=?", (_now(), d['id']))
    desk.db.commit()
    desk.audit('signature56117_annulee', {'demande': d['id']})
    return recapitulatif(desk, acteur, d['id'])


def actualiser(desk, acteur, data):
    """Relit l'état des opérations transmises de la demande auprès du prestataire (relevé ciblé) ; aucun nouvel effet."""
    from . import connexions5652 as cx
    acteur = _acteur(acteur)
    d = _demande(desk, acteur, data.get('demande'))
    for op_id in dict.fromkeys(f['operation'] for f in _fichiers(desk, d['id']) if f['operation'] and not f['operation'].startswith('sp:')):
        try:
            cx.poll(desk, limit=1, op_id=op_id)
        except Stop:
            pass
    return recapitulatif(desk, acteur, d['id'])


def demandes(desk, acteur, limite=20):
    acteur = _acteur(acteur)
    ensure_schema(desk)
    sql = 'SELECT id FROM signature56117' + ('' if acteur[1] == 'administrateur' else ' WHERE owner=?') + ' ORDER BY cree_le DESC LIMIT ?'
    out = []
    for r in desk.db.execute(sql, ((limite,) if acteur[1] == 'administrateur' else (acteur[0], limite))).fetchall():
        try:
            out.append(recapitulatif(desk, acteur, r['id']))
        except Stop:
            continue
    return out


# ================================================================================================ états pour l'explorateur
def etats(desk, source, chemins):
    """{chemin: {'etat', 'libelle', 'prestataire'}} — dernière demande de signature de chaque PDF (badge de l'explorateur) ; un PDF signé rangé
    par AxiorHub porte l'état « PDF signé ». Lecture seule ; l'appelant a déjà contrôlé les droits sur la liste affichée."""
    chemins = [str(c) for c in (chemins or []) if c][:2000]
    if not chemins:
        return {}
    try:
        ensure_schema(desk)
    except sqlite3.Error:
        return {}
    out = {}
    for i in range(0, len(chemins), 400):
        lot = chemins[i:i + 400]
        marques = ','.join('?' * len(lot))
        for r in desk.db.execute('SELECT f.*, d.prestataire, d.etat AS etat_demande, d.cree_le, d.id AS did FROM signature56117_fichiers f JOIN signature56117 d '
                                 'ON d.id=f.demande WHERE f.source=? AND f.chemin IN (%s) ORDER BY d.cree_le' % marques, [str(source)] + lot).fetchall():
            demande = {'etat': r['etat_demande'], 'prestataire': r['prestataire']}
            etat = _etat_fichier(desk, demande, dict(r))
            if etat == 'annule' and r['chemin'] in out:
                continue                                       # une demande annulée ne masque pas une demande plus ancienne encore suivie
            out[r['chemin']] = {'etat': etat, 'libelle': ETATS.get(etat, etat), 'prestataire': LIBELLES.get(r['prestataire'], r['prestataire']), 'demande': r['did']}
        for r in desk.db.execute('SELECT f.signe_chemin, d.prestataire FROM signature56117_fichiers f JOIN signature56117 d ON d.id=f.demande '
                                 'WHERE f.source=? AND f.signe_chemin IN (%s)' % marques, [str(source)] + lot).fetchall():
            out[r['signe_chemin']] = {'etat': 'signe', 'libelle': ETATS['signe'], 'prestataire': LIBELLES.get(r['prestataire'], r['prestataire'])}
    return out


# ================================================================================================ rangement du signé et de la preuve
def _nom_libre(s, cible, octets):
    """Création exclusive : « (2) », « (3) »… si le nom est pris ; un fichier déjà là avec le même contenu vaut rangement (réponse perdue)."""
    base, ext = cible[:-len(PurePosixPath(cible).suffix)] if PurePosixPath(cible).suffix else cible, PurePosixPath(cible).suffix
    sha = _sha(octets)
    for n in range(1, 40):
        essai = cible if n == 1 else '%s (%d)%s' % (base, n, ext)
        try:
            s.ecrire(essai, octets, None)
            return essai
        except Stop as ex:
            if str(ex).split(':')[0] not in ('deja_existant', 'http_412', 'http_405'):
                raise
            try:
                if _sha(s.lire(essai, MAX_PDF)) == sha:
                    return essai
            except Stop:
                pass
    raise Stop('fichier_nom_indisponible')


def archiver_preuves(desk, op, ad, ref, result):
    """Fin confirmée par le prestataire : chaque PDF signé est rangé à côté de son original (« <nom> - signé.pdf »), la preuve à côté du premier ;
    tâches durables (``connexion_artifacts5653`` : opération, nature, référence distante) ; un échec garde l'opération « archivage à reprendre »."""
    from . import connexions5652 as cx, fichiers56103 as FI
    payload = json.loads(op['payload_json'] or '{}')
    docs = payload.get('documents56117') or []
    res = json.loads(op['result_json'] or '{}')
    d = desk.db.execute('SELECT * FROM signature56117 WHERE id=?', (str(payload.get('demande56117') or ''),)).fetchone()
    acteur = ((op['validated_by'] or op['owner']), (d['role'] if d is not None else 'avocat'))
    params = {'remote_ref': ref}
    if res.get('documents_distants'):
        params['documents_distants'] = res['documents_distants']
    erreur, fichiers = '', {}
    try:
        fichiers = ad.call('signature.signed_document', params).get('fichiers') or {}
    except Stop as ex:
        erreur = str(ex).split(':')[0]
    attendus = ['signe:%d' % j for j in range(len(docs))] + ['preuve']
    if fichiers:
        try:
            toutes = FI.sources(desk, None, acteur)
        except Exception:   # noqa: BLE001
            toutes, erreur = {}, 'stockage_injoignable'
        preuve = fichiers.get('preuve.pdf') or fichiers.get('releve.json')
        a_ranger = [('signe:%d' % j, x, fichiers.get('%d/document_signe.pdf' % j), ' - signé.pdf') for j, x in enumerate(docs)]
        if docs and preuve:
            a_ranger.append(('preuve', docs[0], preuve, ' - preuve de signature' + ('.pdf' if 'preuve.pdf' in fichiers else '.json')))
        if docs and 'preuve.pdf' in fichiers and fichiers.get('releve.json'):   # 5.6.121 (lot SG) : relevé (événements, identifications) gardé aussi
            a_ranger.append(('releve', docs[0], fichiers['releve.json'], ' - relevé de signature.json'))
        for kind, x, octets, suffixe in a_ranger:
            if not isinstance(octets, (bytes, bytearray)) or not octets:
                continue
            prev = desk.db.execute('SELECT state FROM connexion_artifacts5653 WHERE operation=? AND kind=? AND remote_version=?', (op['id'], kind, ref)).fetchone()
            if prev and prev['state'] == 'archive':
                continue
            cible, etat, err = '', 'a_reprendre', ''
            try:
                s, ch = FI.ouvrir(desk, None, acteur, x['source'], x['chemin'], toutes)
                from .pause5629 import checkpoint
                checkpoint(desk)
                cible = _nom_libre(s, str(PurePosixPath(ch).parent / (PurePosixPath(ch).stem[:150] + suffixe)), bytes(octets))
                etat = 'archive'
            except Stop as ex:
                err = str(ex).split(':')[0]
            desk.db.execute('INSERT INTO connexion_artifacts5653(operation,kind,remote_version,path,sha256,state,attempts,last_error,updated) VALUES(?,?,?,?,?,?,1,?,?) '
                            'ON CONFLICT(operation,kind,remote_version) DO UPDATE SET path=excluded.path,sha256=excluded.sha256,state=excluded.state,'
                            'attempts=attempts+1,last_error=excluded.last_error,updated=excluded.updated',
                            (op['id'], kind, ref, cible, _sha(bytes(octets)), etat, err, _now()))
            if etat == 'archive' and d is not None:
                colonne = 'preuve_chemin' if kind == 'preuve' else 'signe_chemin'
                if kind == 'releve':
                    desk.db.execute('UPDATE signature56117_fichiers SET releve_chemin=?, maj_le=? WHERE demande=? AND operation=?', (cible, _now(), d['id'], op['id']))
                elif kind == 'preuve':
                    desk.db.execute('UPDATE signature56117_fichiers SET preuve_chemin=?, maj_le=? WHERE demande=? AND operation=?', (cible, _now(), d['id'], op['id']))
                else:
                    desk.db.execute('UPDATE signature56117_fichiers SET %s=?, maj_le=? WHERE demande=? AND source=? AND chemin=?' % colonne,
                                    (cible, _now(), d['id'], x['source'], x['chemin']))
            elif err and not erreur:
                erreur = err
        desk.db.commit()
    archives = {a['kind'] for a in cx._artifacts(desk, op['id']) if a['state'] == 'archive'}
    result['archives'] = [a for a in cx._artifacts(desk, op['id']) if a['state'] == 'archive']
    if set(attendus) <= archives:
        desk.db.execute("UPDATE connexion_ops5652 SET archive_status='complet',next_attempt_at='' WHERE id=?", (op['id'],))
        desk.audit('signature56117_rangee', {'operation': op['id'], 'fichiers': len(docs)})
        return 'terminee', ''
    tentatives = (op['attempt'] or 0) + 1
    if tentatives >= cx.MAX_ARCHIVE_ATTEMPTS:
        desk.db.execute("UPDATE connexion_ops5652 SET archive_status='echec',attempt=? WHERE id=?", (tentatives, op['id']))
        return 'archivage_en_echec', erreur or 'preuves_incompletes'
    delai = 0 if tentatives <= 3 else 60 * 2 ** (tentatives - 3)
    suivant = (datetime.now(timezone.utc) + timedelta(seconds=delai)).isoformat(timespec='seconds') if delai else ''
    desk.db.execute("UPDATE connexion_ops5652 SET archive_status='a_reprendre',attempt=?,next_attempt_at=? WHERE id=?", (tentatives, suivant, op['id']))
    return 'archivage_a_reprendre', erreur or 'preuves_incompletes'


# ================================================================================================ notification Documenso
def notification_documenso(desk, env, corps):
    """Notification de Documenso : secret comparé en temps constant à celui de chaque connexion Documenso ; seule la référence de l'enveloppe est
    lue ; l'état est RELU auprès de Documenso (relevé ciblé) ; aucune adresse de la notification n'est suivie. Rend (statut HTTP, corps)."""
    from . import connexions5652 as cx
    from .common import read_secret
    recu = str(env.get('HTTP_X_DOCUMENSO_SECRET') or '')
    cx.ensure_schema(desk)
    reconnu = None
    for row in desk.db.execute("SELECT * FROM connexions5652 WHERE provider='documenso' AND disconnected=0").fetchall():
        chemin = cx._vault(desk, row['id'], 'secret_notification')
        try:
            attendu = read_secret(str(chemin)) if chemin.is_file() else ''
        except Stop:
            attendu = ''
        if attendu and recu and hmac.compare_digest(recu.encode('utf-8'), attendu.encode('utf-8')):
            reconnu = row
    if reconnu is None:
        try:
            desk.audit('signature56117_notification_refusee', {'raison': 'secret'})
        except Exception:   # noqa: BLE001
            pass
        return '403 Forbidden', {'error': 'secret_notification_refuse'}
    try:
        data = json.loads(corps or b'{}')
        charge = data.get('payload') if isinstance(data.get('payload'), dict) else {}
    except (ValueError, UnicodeError, AttributeError):
        return '400 Bad Request', {'error': 'notification_invalide'}
    references = {str(charge.get(k) or '') for k in ('envelopeId', 'id', 'externalId') if re.fullmatch(r'[A-Za-z0-9_-]{1,120}', str(charge.get(k) or ''))}
    if not references:
        return '200 OK', {'ok': True}
    marques = ','.join('?' * len(references))
    lignes = desk.db.execute("SELECT id FROM connexion_ops5652 WHERE provider='documenso' AND connection=? AND (remote_ref IN (%s) OR id IN (%s)) "
                             "AND state IN ('envoyee','resultat_a_verifier','archivage_a_reprendre','preparation_distante_incomplete')" % (marques, marques),
                             [reconnu['id']] + sorted(references) * 2).fetchall()
    for r in lignes:
        desk.db.execute("UPDATE connexion_ops5652 SET next_attempt_at='' WHERE id=?", (r['id'],))
        desk.db.commit()
        try:
            cx.poll(desk, limit=1, op_id=r['id'])
        except Stop:
            pass
    desk.audit('signature56117_notification', {'evenement': str(data.get('event') or '')[:40], 'operations': len(lignes)})
    return '200 OK', {'ok': True}


# ================================================================================================ Paramètres
def _adresse_nextcloud(desk):
    url = str((desk.c.get('nextcloud') or {}).get('url') or '').strip().rstrip('/')
    p = urlsplit(url)
    return url if p.scheme in ('https', 'http') and p.netloc and not p.query else ''


def carte_html(desk, pid, redirect=''):
    """Liens et étapes de la fiche (aucun secret) : Certificat24 (liens construits sur l'adresse Nextcloud enregistrée) ; Documenso (adresse de
    notification à déclarer dans Documenso, niveau affiché)."""
    if pid == 'certificat24':
        nc = _adresse_nextcloud(desk)
        liens = ['<a href="https://www.certificate24.com" target="_blank" rel="noopener noreferrer">Créer ou gérer mon compte Certificate24</a>']
        if nc:
            liens.append('<a href="%s" target="_blank" rel="noopener noreferrer">Réglages de Certificate24 dans Nextcloud</a>' % e(nc + '/index.php/settings/admin/certificate24', quote=True))
            liens.append('<a href="%s" target="_blank" rel="noopener noreferrer">Créer un mot de passe d’application</a>' % e(nc + '/index.php/settings/user/security', quote=True))
        etapes = ('Créer le compte sur le portail Certificate24, puis saisir son identifiant et son secret dans les réglages de l’application sur Nextcloud.',
                  'Facultatif : créer dans Nextcloud un mot de passe d’application dédié à la signature et le coller dans « Clé d’accès d’AxiorHub ».',
                  'Cocher « Envoyer pour signature (validée) », enregistrer, puis « Tester » : l’essai vérifie que l’application répond et que le compte est réglé, sans aucun effet.')
        return ('<div class="cx52-links v117s-liens">%s</div>%s<ol class="cx52-note v117s-etapes">%s</ol><p class="cx52-note">Niveau affiché : %s. Les PDF doivent '
                'être rangés dans Nextcloud.</p>') % (''.join(liens), '' if nc else '<p class="cx52-note">Adresse Nextcloud non enregistrée : réglez d’abord la connexion Nextcloud.</p>',
                                                       ''.join('<li>%s</li>' % e(x) for x in etapes), e(SIMPLE))
    if pid == 'docuseal':   # 5.6.121 (lot SG, SG1)
        from .docuseal56121 import carte_html as carte_docuseal
        return carte_docuseal(desk)
    if pid == 'documenso':
        adresse = ''
        p = urlsplit(str(redirect or ''))
        if p.scheme in ('https', 'http') and p.netloc:
            chemin = p.path.rsplit('/connexions-retour', 1)[0] if p.path.endswith('connexions-retour') else ''
            adresse = '%s://%s%s%s' % (p.scheme, p.netloc, chemin.rstrip('/'), ROUTE_NOTIFICATION)
        return ('<p class="cx52-note">Notifications (facultatif) : dans Documenso, Équipe › Webhooks, déclarez %s avec le même secret que ci-dessous. Sans adresse '
                'joignable depuis Internet, AxiorHub relit périodiquement les seules enveloppes en cours. Le niveau de signature affiché est celui saisi ici ; « simple » '
                'par défaut, jamais « qualifiée » par défaut.</p>') % (('<code>%s</code>' % e(adresse)) if adresse else 'l’adresse de notification d’AxiorHub')
    return ''


def reglage_defaut_html(desk, owner, role):
    """Choix du prestataire proposé par défaut (administrateur ou droit « réglages »)."""
    courant = defaut(desk)
    options = ''.join('<option value="%s"%s>%s</option>' % (p, ' selected' if p == courant else '', e(LIBELLES[p])) for p in PRESTATAIRES)
    return ('<section class="cx52-etrangers v117s-defaut" aria-label="Signature électronique"><h3>Signature électronique : prestataire par défaut</h3>'
            '<p class="cx52-note">Proposé en premier dans la fenêtre « Signer électroniquement » quand il est connecté et testé ; l’avocat peut en choisir un autre.</p>'
            '<form class="m5-form" data-api="m56117/signature/defaut" data-reload><label>Prestataire<select name="prestataire"><option value="">Aucun</option>%s</select></label>'
            '<button class="ax-btn" type="submit">Enregistrer</button><p role="status" class="m5-status"></p></form></section>') % options


def regler_defaut(desk, acteur, data):
    owner, role = _acteur(acteur)
    if role != 'administrateur':
        from .membres5650 import effective_rights
        try:
            ok = bool(effective_rights(desk.c['state_dir'], owner, role).get('reglages'))
        except Stop:
            ok = False
        if not ok:
            raise Stop('role_insuffisant')
    valeur = str(data.get('prestataire') or '')
    if valeur and valeur not in PRESTATAIRES:
        raise Stop('prestataire_indisponible')
    desk.setting(SETTING_DEFAUT, valeur)
    desk.audit('signature56117_defaut', {'prestataire': valeur})
    return {'prestataire': valeur, 'message': 'Prestataire par défaut enregistré.' if valeur else 'Aucun prestataire par défaut.'}


# ================================================================================================ routes
def allowed(role, method, api):
    reste = str(api or '').split('?', 1)[0]
    if not reste.startswith(PREFIXE):
        return False
    return method in ('GET', 'HEAD', 'POST') and role in ROLES


def _sortie(data, status='200 OK'):
    return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(data, ensure_ascii=False, default=str),
            'headers': [('Cache-Control', 'private, no-store')]}


def message(code):
    if code in MESSAGES:
        return MESSAGES[code]
    if str(code).startswith('collab56121_'):   # 5.6.121 (lot CO) : envoi en signature refusé avant le dernier niveau de validation
        from .collab56121 import message as _m121co
        return _m121co(code)
    try:
        from .erreurs5634 import explain
        return explain(code)
    except Exception:   # noqa: BLE001
        return 'Action impossible.'


def api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor
    acteur = actor(env)
    try:
        if not allowed(acteur[1], method, name):
            raise Stop('role_insuffisant')
        route = name[len(PREFIXE):].split('?', 1)[0].strip('/')
        if method in ('GET', 'HEAD'):
            if route == 'pdf':
                nom, octets = pdf(desk, auth, acteur, args.get('source', ''), args.get('chemin', ''))
                return {'status': '200 OK', 'kind': 'application/pdf', 'body': octets if method == 'GET' else b'',
                        'headers': [('Cache-Control', 'private, no-store'), ('Content-Disposition', "inline; filename*=UTF-8''" + quote(nom))],
                        'csp': "default-src 'none'; sandbox"}
            if route == 'demande':
                return _sortie(recapitulatif(desk, acteur, args.get('id', '')))
            if route == 'demandes':
                return _sortie({'demandes': demandes(desk, acteur)})
            raise Stop('route_inconnue')
        from .web440 import check_post
        data = check_post(env, auth)
        if route == 'contexte':
            return _sortie(contexte(desk, auth, acteur, data))
        if route == 'etats':
            source = str(data.get('source') or '')
            chemins = [c for c in (data.get('chemins') or []) if isinstance(c, str)][:2000]
            from . import fichiers56103 as FI
            toutes = FI.sources(desk, auth, acteur)
            if source not in toutes:
                raise Stop('introuvable')
            visibles = []
            for c in chemins:
                try:
                    visibles.append(toutes[source].autoriser(c, acteur))
                except Stop:
                    continue
            return _sortie({'etats': etats(desk, source, visibles)})
        if route == 'preparer':
            return _sortie(preparer(desk, auth, acteur, data))
        if route == 'valider':
            return _sortie(valider(desk, auth, acteur, data))
        if route == 'annuler':
            return _sortie(annuler(desk, acteur, data))
        if route == 'actualiser':
            return _sortie(actualiser(desk, acteur, data))
        if route == 'defaut':
            return _sortie(regler_defaut(desk, acteur, data))
        raise Stop('route_inconnue')
    except sqlite3.OperationalError:
        return _sortie({'error': 'base_occupee', 'message': 'Base momentanément occupée : réessayez dans un instant.'}, '503 Service Unavailable')
    except Stop as ex:
        code = str(ex).split(':')[0]
        return _sortie({'error': code, 'message': message(code)}, STATUTS.get(code, '422 Unprocessable Entity'))


# ================================================================================================ points d'accroche de l'interface
def ressources(prefix):
    return ('<link rel="stylesheet" href="%s"><script defer src="%s"></script>' % (
        e(prefix + '/static/v56117-signature.css', quote=True), e(prefix + '/static/v56117-signature.js', quote=True)))


def bouton_travaux_html(desk, prefix, mid, pdfs):
    """Dossier › Travaux : choisir un ou plusieurs PDF du dossier, puis « Signer… » ouvre la fenêtre commune (``window.axiorhubSignature``)."""
    if not pdfs:
        return ''
    cases = ''.join('<li><label class="r52-day"><input type="checkbox" data-v117s-fichier data-source="nextcloud" data-chemin="%s" data-nom="%s"> %s</label></li>' % (
        e(d['path'], quote=True), e(d['name'], quote=True), e(d['name'])) for d in pdfs[:300])
    return ('<details class="v117s-travaux"><summary>Signer électroniquement des PDF</summary><ul class="v117s-cases">%s</ul>'
            '<button type="button" class="ax-btn" data-v117s-ouvrir data-dossier="%s" aria-haspopup="dialog">Signer…</button>'
            '<p class="cx52-note">Yousign, DocuSign, Documenso, Certificat24 ou SignaturePDF, selon les connexions testées. Rien ne part sans votre validation.</p>%s</details>') % (
        cases, e(str(mid), quote=True), ressources(prefix))
