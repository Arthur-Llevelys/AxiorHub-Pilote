"""5.6.52 (audit 5.6.51, I01 à I15) : adaptateurs des connexions API — un contrat d'authentification, des capacités, des erreurs normalisées.

Chaque adaptateur reçoit un contexte (paramètres non secrets, accès aux secrets au dernier moment, environnement) et expose :
``identity()`` (lecture de test, sans effet) et ``call(capacité, paramètres)``. Aucun secret ne sort d'un adaptateur ; aucune adresse
n'est choisie par le modèle (hôtes fixés par fournisseur et environnement). Les contrats suivent les documentations officielles
consultées le 16 octobre 2026 ; les éléments non publiés (Maileva, production AR24, envoi SuperPDP, Chorus Pro) sont signalés
« à qualifier » et restent réglables. Aucun appel authentifié réel n'a été fait pendant le développement.
"""
import base64
from datetime import datetime, timedelta, timezone
import hashlib
import json
import re
import secrets
import time
from urllib.parse import quote, urlencode, urlsplit
from zoneinfo import ZoneInfo

from .common import HTTP, Stop
from . import juridiction56120   # 5.6.120 (lot QA) : fuseau du cabinet (calendar.timezone, puis profil de juridiction)

# Hôtes officiels par fournisseur et environnement (« test » = bac à sable / démonstration, « production »).
ENV_URLS = {
    'ar24': {'test': 'https://sandbox.ar24.fr/api', 'production': 'https://app.ar24.fr/api'},
    'youtrust': {'test': 'https://api-sandbox.yousign.app/v3', 'production': 'https://api.yousign.app/v3'},
    'legifrance_piste': {'test': 'https://sandbox-api.piste.gouv.fr/dila/legifrance/lf-engine-app', 'production': 'https://api.piste.gouv.fr/dila/legifrance/lf-engine-app'},
    'judilibre_piste': {'test': 'https://sandbox-api.piste.gouv.fr/cassation/judilibre/v1.0', 'production': 'https://api.piste.gouv.fr/cassation/judilibre/v1.0'},
    'piste_oauth': {'test': 'https://sandbox-oauth.piste.gouv.fr/api/oauth/token', 'production': 'https://oauth.piste.gouv.fr/api/oauth/token'},
    'pappers_justice': {'test': 'https://api-justice.pappers.fr/v1', 'production': 'https://api-justice.pappers.fr/v1'},
    'pennylane': {'test': 'https://app.pennylane.com/api/external/v2', 'production': 'https://app.pennylane.com/api/external/v2'},
    'docusign': {'test': 'https://account-d.docusign.com', 'production': 'https://account.docusign.com'},
    'superpdp': {'test': 'https://api.superpdp.tech', 'production': 'https://api.superpdp.tech'},
    'b2brouter': {'test': 'https://api-staging.b2brouter.net', 'production': 'https://api.b2brouter.net'},
    'gocardless': {'test': 'https://api-sandbox.gocardless.com', 'production': 'https://api.gocardless.com'},
    'chorus_pro': {'test': 'https://sandbox-api.piste.gouv.fr', 'production': 'https://api.piste.gouv.fr'},
    'maileva': {'test': 'https://api.sandbox.maileva.net/mail/v2', 'production': 'https://api.maileva.com/mail/v2'},
    'maileva_auth': {'test': 'https://connexion.sandbox.maileva.net/auth/realms/services/protocol/openid-connect/token',
                     'production': 'https://connexion.maileva.com/auth/realms/services/protocol/openid-connect/token'},
    'microsoft_graph': {'test': 'https://graph.microsoft.com/v1.0', 'production': 'https://graph.microsoft.com/v1.0'},
    'microsoft_login': {'test': 'https://login.microsoftonline.com', 'production': 'https://login.microsoftonline.com'},
    'google_workspace': {'test': 'https://www.googleapis.com', 'production': 'https://www.googleapis.com'},
    'axonaut': {'test': 'https://axonaut.com/api/v2', 'production': 'https://axonaut.com/api/v2'},
    'recherche_entreprises': {'test': 'https://recherche-entreprises.api.gouv.fr', 'production': 'https://recherche-entreprises.api.gouv.fr'},
    'eurlex_cellar': {'test': 'https://publications.europa.eu/webapi/rdf/sparql', 'production': 'https://publications.europa.eu/webapi/rdf/sparql'},   # 5.6.128 (P8)
    # 5.6.88 : la préproduction de l'INPI a ses propres comptes : un compte du cabinet n'y entre pas ; même hôte pour les deux environnements
    'inpi_rne': {'test': 'https://registre-national-entreprises.inpi.fr', 'production': 'https://registre-national-entreprises.inpi.fr'},
    # 5.6.109 (lot S, G19 et G21) : services étrangers (pas de bac à sable : même hôte) ; documentations relues le 23 novembre 2026, aucun appel réel
    'uk_companies_house': {'test': 'https://api.company-information.service.gov.uk', 'production': 'https://api.company-information.service.gov.uk'},
    'opencorporates': {'test': 'https://api.opencorporates.com/v0.4', 'production': 'https://api.opencorporates.com/v0.4'},
    'ca_canlii': {'test': 'https://api.canlii.org/v1', 'production': 'https://api.canlii.org/v1'},
    'us_courtlistener': {'test': 'https://www.courtlistener.com/api/rest/v4', 'production': 'https://www.courtlistener.com/api/rest/v4'},
    'us_sec': {'test': 'https://data.sec.gov', 'production': 'https://data.sec.gov'},
    'pappers_international': {'test': 'https://api.pappers.in', 'production': 'https://api.pappers.in'},
}
GOOGLE_HOSTS = ('https://www.googleapis.com', 'https://gmail.googleapis.com', 'https://oauth2.googleapis.com', 'https://openidconnect.googleapis.com')


def url_of(key, env):
    return ENV_URLS[key]['production' if env == 'production' else 'test']


class Context:
    """Contexte d'un appel : paramètres non secrets, lecture des secrets au dernier moment, jetons OAuth et fabrique HTTP."""

    def __init__(self, provider, env, params, secret, token=None, save_token=None, http=None, timezone_name=juridiction56120.FUSEAU_PAR_DEFAUT):
        self.provider, self.env, self.params = provider, env, dict(params or {})
        self._secret, self._token, self._save_token = secret, token, save_token
        self._http = http
        self.tz = timezone_name
        self._clients = {}

    def secret(self, name):
        value = self._secret(name)
        if not value:
            raise Stop('secret_manquant:' + name)
        return value

    def optional_secret(self, name):
        try:
            return self._secret(name) or ''
        except Stop:
            return ''

    def http(self, base):
        parts = urlsplit(base)
        origin = '%s://%s' % (parts.scheme, parts.netloc)
        if self._http:
            return self._http(origin)
        if origin not in self._clients:
            self._clients[origin] = HTTP(origin, timeout=60)
        return self._clients[origin]

    def oauth_token(self):
        return self._token() if self._token else None

    def store_token(self, tok):
        if self._save_token:
            self._save_token(tok)


def _multipart(fields, files):
    boundary = 'axh' + secrets.token_hex(12)
    out = []
    for name, value in fields.items():
        out.append(('--%s\r\nContent-Disposition: form-data; name="%s"\r\n\r\n%s\r\n' % (boundary, name, value)).encode('utf-8'))
    for name, (filename, data, ctype) in files.items():
        out.append(('--%s\r\nContent-Disposition: form-data; name="%s"; filename="%s"\r\nContent-Type: %s\r\n\r\n' % (
            boundary, name, filename.replace('"', ''), ctype)).encode('utf-8') + data + b'\r\n')
    out.append(('--%s--\r\n' % boundary).encode())
    return b''.join(out), 'multipart/form-data; boundary=' + boundary


class Adapter:
    provider = ''
    base_key = ''
    auth = 'bearer'
    version = '1'      # 5.6.89 : version retenue dans chaque preuve de capacité ; la changer périme les preuves de cet adaptateur

    def __init__(self, ctx):
        self.ctx = ctx

    @property
    def base(self):
        return url_of(self.base_key or self.provider, self.ctx.env)

    def headers(self):
        return {}

    def request(self, method, path, body=None, form=None, multipart=None, raw=False, headers=None, url=None, limit=20_000_000, accept='application/json'):
        target = url or (self.base + path)
        hdr = {'Accept': accept, **self.headers(), **(headers or {})}
        data = None
        if body is not None:
            data = json.dumps(body).encode('utf-8')
            hdr['Content-Type'] = 'application/json'
        elif form is not None:
            data = urlencode(form).encode()
            hdr['Content-Type'] = 'application/x-www-form-urlencoded'
        elif multipart is not None:
            data, hdr['Content-Type'] = _multipart(*multipart)
        out = self.ctx.http(target).request(method, target, data, hdr, limit)
        if raw:
            return out
        if not out:
            return {}
        try:
            return json.loads(out)
        except ValueError:
            raise Stop('reponse_fournisseur_invalide') from None

    def identity(self):
        raise Stop('test_non_disponible')

    def call(self, capability, params):
        fn = getattr(self, 'cap_' + capability.replace('.', '_'), None)
        if not fn:
            raise Stop('capacite_non_codee')
        return fn(params or {})


# ------------------------------------------------------------------------------------------------ OAuth commun
def pkce_pair():
    verifier = secrets.token_urlsafe(64)[:96]
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('=')
    return verifier, challenge


class OAuthCodeMixin:
    """Jetons d'accès obtenus par consentement (code + PKCE) ; renouvelés par le service des connexions sous verrou."""
    token_url = ''
    authorize_url = ''

    def bearer(self):
        tok = self.ctx.oauth_token()
        if not tok or not tok.get('access_token'):
            raise Stop('connexion_a_autoriser')
        return tok['access_token']

    def headers(self):
        return {'Authorization': 'Bearer ' + self.bearer()}

    def exchange(self, form):
        client_secret = self.ctx.optional_secret('client_secret')
        if client_secret:
            form = {**form, 'client_secret': client_secret}
        out = self.ctx.http(self.token_url).request('POST', self.token_url, urlencode(form).encode(),
                                                   {'Content-Type': 'application/x-www-form-urlencoded', 'Accept': 'application/json'}, 500_000)
        try:
            tok = json.loads(out)
        except ValueError:
            raise Stop('reponse_fournisseur_invalide') from None
        if not tok.get('access_token'):
            raise Stop('autorisation_refusee')
        tok['obtained'] = time.time()
        return tok


class ClientCredentialsMixin:
    """Jeton applicatif (client_credentials) mis en cache le temps de sa validité."""
    token_url = ''
    _cache = {}

    def client_token(self, scope='openid'):
        key = (self.provider, self.ctx.env, self.ctx.params.get('client_id', ''))
        cached = self._cache.get(key)
        if cached and cached[1] > time.time() + 30:
            return cached[0]
        form = {'grant_type': 'client_credentials', 'client_id': self.ctx.params.get('client_id', ''), 'client_secret': self.ctx.secret('client_secret')}
        if scope:
            form['scope'] = scope
        out = self.ctx.http(self.token_url).request('POST', self.token_url, urlencode(form).encode(),
                                                   {'Content-Type': 'application/x-www-form-urlencoded', 'Accept': 'application/json'}, 500_000)
        try:
            data = json.loads(out)
            token = data['access_token']
        except (ValueError, KeyError, TypeError):
            raise Stop('jeton_fournisseur_invalide') from None
        self._cache[key] = (token, time.time() + int(data.get('expires_in', 1800)))
        return token


# ------------------------------------------------------------------------------------------------ I01 AR24
class AR24(Adapter):
    """Jeton (paramètre ``token``) et clé privée distincts ; la date signée (AES-256-CBC) est envoyée dans l'en-tête ``signature`` ;
    les réponses réussies sont chiffrées (clé = SHA-256(date + clé privée)[:32]) ; un HTTP 200 ne prouve pas le succès : le corps est
    contrôlé. La date suit l'heure de Paris. Hôte de production à confirmer avec AR24 lors de l'ouverture de l'accès."""
    provider = 'ar24'

    def _date(self):
        return datetime.now(ZoneInfo(juridiction56120.fuseau_du_droit('FR'))).strftime('%Y-%m-%d %H:%M:%S')   # service français : heure de Paris imposée

    @staticmethod
    def signature(private_key, date):
        from cryptography.hazmat.primitives import padding
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
        hashed = hashlib.sha256(private_key.encode()).hexdigest()
        iv = hashlib.sha256(hashed.encode()).hexdigest()[:16].encode()
        padder = padding.PKCS7(128).padder()
        data = padder.update(date.encode()) + padder.finalize()
        enc = Cipher(algorithms.AES(hashed[:32].encode()), modes.CBC(iv)).encryptor()
        return base64.b64encode(enc.update(data) + enc.finalize()).decode()

    @staticmethod
    def decrypt(private_key, date, payload):
        from cryptography.hazmat.primitives import padding
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
        key = hashlib.sha256((date + private_key).encode()).hexdigest()[:32].encode()
        iv = hashlib.sha256(hashlib.sha256(private_key.encode()).hexdigest().encode()).hexdigest()[:16].encode()
        dec = Cipher(algorithms.AES(key), modes.CBC(iv)).decryptor()
        raw = dec.update(base64.b64decode(payload)) + dec.finalize()
        unpad = padding.PKCS7(128).unpadder()
        return unpad.update(raw) + unpad.finalize()

    def ar24(self, method, path, params=None, files=None):
        date = self._date()
        pk = self.ctx.secret('private_key')
        query = {'token': self.ctx.secret('token'), 'date': date, **(params or {})}
        hdr = {'signature': self.signature(pk, date), 'Accept': 'application/json'}
        if method == 'GET':
            out = self.ctx.http(self.base).request('GET', self.base + path + '?' + urlencode(query), None, hdr, 20_000_000)
        else:
            data, ctype = _multipart(query, files or {}) if files else (urlencode(query).encode(), 'application/x-www-form-urlencoded')
            out = self.ctx.http(self.base).request('POST', self.base + path, data, {**hdr, 'Content-Type': ctype}, 20_000_000)
        try:
            body = json.loads(out)
        except ValueError:
            body = None
        if isinstance(body, dict) and body.get('status') in ('maintenance', 'ERROR', 'error'):
            raise Stop('ar24_' + str(body.get('slug') or body.get('status'))[:60])
        if isinstance(body, dict) and 'result' in body and isinstance(body['result'], (dict, list)):
            return body['result']
        payload = body.get('result') if isinstance(body, dict) else out.decode('utf-8', 'replace').strip().strip('"')
        try:
            return json.loads(self.decrypt(pk, date, payload))
        except Exception:   # noqa: BLE001 — réponse illisible : aucune conclusion de succès
            raise Stop('reponse_fournisseur_invalide') from None

    def identity(self):
        user = self.ar24('GET', '/user', {'email': self.ctx.params.get('sender_account', '')})
        return {'compte': user.get('email') or user.get('name') or '', 'id_user': str(user.get('id') or ''), 'societe': user.get('company') or ''}

    def cap_registered_mail_send_approved(self, p):
        """Envoi d'une LRE validée : pièce jointe déposée, puis envoi ; référence distante et état retournés."""
        ident = self.identity()
        files = {}
        att = self.ar24('POST', '/attachment', {'id_user': ident['id_user']}, {'file': (p['filename'], p['content'], 'application/pdf')})
        fields = {'id_user': ident['id_user'], 'to_email': p['to_email'], 'dest_statut': p.get('dest_statut', 'professionnel'),
                  'attachment[0]': str(att.get('file_id') or ''), 'ref_dossier': p.get('reference', '')[:60]}
        if fields['dest_statut'] == 'particulier':
            fields.update(to_lastname=p.get('to_lastname', ''), to_firstname=p.get('to_firstname', ''))
        else:
            fields['to_company'] = p.get('to_company', '')
        if p.get('content_text'):
            fields['content'] = p['content_text'][:5000]
        if p.get('eidas'):
            fields['eidas'] = '1'
        mail = self.ar24('POST', '/mail', fields, files)
        return {'remote_ref': str(mail.get('id') or ''), 'etat': str(mail.get('status') or 'sent'), 'brut': {k: mail.get(k) for k in ('id', 'status', 'date')}}

    def cap_registered_mail_status(self, p):
        mail = self.ar24('GET', '/mail', {'id': p['remote_ref']})
        proofs = {k: mail.get(k) for k in ('proof_ev_url', 'proof_ar_url', 'proof_ng_url', 'proof_rf_url', 'proof_bc_url') if mail.get(k)}
        return {'etat': str(mail.get('status') or ''), 'preuves': proofs}

    def cap_registered_mail_proofs(self, p):
        status = self.cap_registered_mail_status(p)
        out = {}
        for name, link in status['preuves'].items():
            if urlsplit(link).netloc != urlsplit(self.base).netloc:
                continue                                    # hôte de téléchargement non choisi par le fournisseur courant : refusé
            out[name] = self.ctx.http(link).request('GET', link, None, {}, 20_000_000)
        return {'etat': status['etat'], 'fichiers': out}


# ------------------------------------------------------------------------------------------------ I02 Youtrust (Yousign v3)
# 5.6.121 (lot SG, SG3) : niveau choisi par l'avocat → (signature_level, signature_authentication_mode) de Yousign v3 (documentation publique
# relevée le 2026-12-12 : avancée avec code par SMS, qualifiée sans mode d'authentification ; niveaux activés par Yousign sur le compte, à qualifier).
YOUSIGN_NIVEAUX = {'simple': ('electronic_signature', 'otp_email'), 'avancee': ('advanced_electronic_signature', 'otp_sms'),
                   'qualifiee': ('qualified_electronic_signature', None)}
# DocuSign : fournisseurs de signature « standards » (recipientSignatureProviders) ; noms relevés dans les guides publics de DocuSign, à confirmer
# pour le compte du cabinet (AccountSignatureProviders::List) : réglables dans la fiche (paramètres ``fournisseur_aes`` et ``fournisseur_qes``).
DOCUSIGN_FOURNISSEURS = {'avancee': 'UniversalSignaturePen_OpenTrust_Hash_TSP', 'qualifiee': 'docusign_eu_qualified_idnow_tsp'}
class Youtrust(Adapter):
    provider = 'youtrust'

    def headers(self):
        return {'Authorization': 'Bearer ' + self.ctx.secret('api_key')}

    def identity(self):
        out = self.request('GET', '/signature_requests?limit=1')
        return {'compte': 'clé API valide', 'demandes_visibles': len(out.get('data') or [])}

    def cap_signature_send_approved(self, p):
        """Une demande, un ou plusieurs PDF. 5.6.117 (lot F, F4) : ``documents`` = [{nom, contenu, champs}] (champs en points PDF, origine en
        haut à gauche, un par signataire et par document) ; date d'expiration facultative ; signataires dans l'ordre (``ordered_signers``).
        Sans ``documents``, comportement d'origine (un PDF, emplacement par défaut)."""
        step = p.get('_step') or (lambda *a, **k: None)      # 5.6.53 (F04) : chaque étape réussie est journalisée aussitôt
        body = {'name': p['title'][:128], 'delivery_mode': 'email', 'external_id': p['reference'][:128], 'timezone': self.ctx.tz}
        if p.get('expiration'):
            body['expiration_date'] = str(p['expiration'])[:10]
        if p.get('documents') and len(p.get('signers') or []) > 1 and p.get('ordre_impose'):
            body['ordered_signers'] = True
        req = self.request('POST', '/signature_requests', body)
        rid = req['id']
        step('creation', rid)
        docs = p.get('documents') or [{'nom': p['filename'], 'contenu': p['content'], 'champs': []}]
        ids = []
        for d in docs:
            doc = self.request('POST', '/signature_requests/%s/documents' % rid,
                               multipart=({'nature': 'signable_document', 'parse_anchors': 'false'}, {'file': (d['nom'], d['contenu'], 'application/pdf')}))
            step('document', doc.get('id', ''))
            ids.append(doc['id'])
        niveau = YOUSIGN_NIVEAUX.get(str(p.get('niveau_demande') or 'simple'), YOUSIGN_NIVEAUX['simple'])   # 5.6.121 (lot SG, SG3)
        for i, s in enumerate(p['signers']):
            fields = [{'document_id': ids[j], 'type': 'signature', 'page': int(c['page']), 'x': int(c['x']), 'y': int(c['y']),
                       'width': max(85, int(c['largeur'])), 'height': max(37, int(c['hauteur']))}
                      for j, d in enumerate(docs) for c in d.get('champs') or [] if int(c.get('signataire', -1)) == i]
            if not fields:
                fields = [{'document_id': ids[0], 'type': 'signature', 'page': int(p.get('page', 1)), 'x': 70 + 160 * (i % 3), 'y': 700}]
            info = {'first_name': s['first_name'], 'last_name': s['last_name'], 'email': s['email'], 'locale': 'fr'}
            if s.get('telephone'):
                info['phone_number'] = s['telephone']
            mode = s.get('authentication', 'otp_email') if niveau[1] == 'otp_email' else niveau[1]
            out = self.request('POST', '/signature_requests/%s/signers' % rid, {
                'info': info, 'signature_level': niveau[0], 'signature_authentication_mode': mode, 'fields': fields})
            step('signataire', (out or {}).get('id', ''), s['email'])
        act = self.request('POST', '/signature_requests/%s/activate' % rid, {})
        step('activation', rid)
        return {'remote_ref': rid, 'etat': act.get('status') or 'ongoing', 'documents_distants': ids}

    def cap_signature_status(self, p):
        out = self.request('GET', '/signature_requests/' + quote(p['remote_ref']))
        signers = [{'id': s.get('id'), 'etat': s.get('status')} for s in (out.get('signers') or [])]
        etat = out.get('status', '')
        if etat == 'ongoing' and p.get('detail') and any(s['etat'] == 'signed' for s in signers):   # 5.6.117 (lot F) : partiellement signé
            etat = 'partiel'
        return {'etat': etat, 'signataires': signers}

    def cap_signature_signed_document(self, p):
        st = self.cap_signature_status(p)
        if st['etat'] != 'done':
            raise Stop('signature_non_terminee')
        if p.get('documents_distants'):   # 5.6.117 (lot F) : un PDF signé par document, piste d'audit de la demande
            files = {'%d/document_signe.pdf' % j: self.request('GET', '/signature_requests/%s/documents/%s/download' % (quote(p['remote_ref']), quote(str(d))),
                                                               raw=True, accept='application/pdf') for j, d in enumerate(p['documents_distants'])}
            files['preuve.pdf'] = self.request('GET', '/signature_requests/%s/audit_trails/download' % quote(p['remote_ref']), raw=True, accept='application/pdf')
            return {'etat': 'done', 'fichiers': files}
        return {'etat': 'done', 'fichiers': {'document_signe.pdf': self.request('GET', '/signature_requests/%s/documents/download' % quote(p['remote_ref']), raw=True,
                                                                                accept='application/pdf'),
                                            'piste_audit.pdf': self.request('GET', '/signature_requests/%s/audit_trails/download' % quote(p['remote_ref']), raw=True,
                                                                            accept='application/pdf')}}

    def find_by_reference(self, reference):
        out = self.request('GET', '/signature_requests?external_id=' + quote(reference))
        items = [x for x in out.get('data') or [] if x.get('external_id') == reference]
        return items[0]['id'] if items else ''


# ------------------------------------------------------------------------------------------------ I03 / I04 PISTE
class PisteLegal(ClientCredentialsMixin, Adapter):
    @property
    def token_url(self):
        return url_of('piste_oauth', self.ctx.env)

    def headers(self):
        return {'Authorization': 'Bearer ' + self.client_token('openid')}


class Legifrance(PisteLegal):
    provider = 'legifrance_piste'

    def identity(self):
        out = self.cap_law_verify_reference({'code': 'Code civil', 'number': '1240'})
        if not out.get('trouve'):
            raise Stop('lecture_test_sans_resultat')
        return {'compte': 'application PISTE', 'lecture': 'article 1240 du Code civil lu'}

    def cap_law_search(self, p):
        body = {'fond': 'CODE_DATE', 'recherche': {'champs': [{'typeChamp': 'ALL', 'operateur': 'ET', 'criteres': [
            {'typeRecherche': 'UN_DES_MOTS', 'valeur': p['query'][:200], 'operateur': 'ET'}]}],
            'filtres': ([{'facette': 'NOM_CODE', 'valeurs': [p['code']]}] if p.get('code') else []) +
                       ([{'facette': 'DATE_VERSION', 'singleDate': int(datetime.fromisoformat(p['date']).timestamp() * 1000)}] if p.get('date') else []),
            'pageNumber': 1, 'pageSize': min(int(p.get('limit', 5)), 10), 'operateur': 'ET', 'sort': 'PERTINENCE', 'typePagination': 'ARTICLE'}}
        out = self.request('POST', '/search', body)
        res = []
        for r in out.get('results') or []:
            for s in r.get('sections') or []:
                for x in s.get('extracts') or []:
                    res.append({'id': x.get('id'), 'titre': '%s, article %s' % ((r.get('titles') or [{}])[0].get('title', ''), x.get('num', '')),
                                'extrait': str(x.get('values') or '')[:400], 'url': 'https://www.legifrance.gouv.fr/codes/article_lc/' + str(x.get('id', ''))})
        return {'resultats': res[:10], 'total': out.get('totalResultNumber')}

    def cap_law_read_version(self, p):
        out = self.request('POST', '/consult/getArticle', {'id': p['id']})
        a = out.get('article') or {}
        return {'id': a.get('id'), 'numero': a.get('num'), 'etat': a.get('etat'), 'texte': str(a.get('texte') or '')[:20000],
                'debut': a.get('dateDebut'), 'fin': a.get('dateFin'), 'url': 'https://www.legifrance.gouv.fr/codes/article_lc/' + str(a.get('id', ''))}

    def cap_law_verify_reference(self, p):
        """Article identifié par (code, numéro) : recherche exacte du numéro filtrée sur le code, puis lecture de ses versions."""
        import re
        from .common import fold
        search = {'fond': 'CODE_DATE', 'recherche': {
            'champs': [{'typeChamp': 'NUM_ARTICLE', 'operateur': 'ET', 'criteres': [{'typeRecherche': 'EXACTE', 'valeur': p['number'], 'operateur': 'ET'}]}],
            'filtres': [{'facette': 'NOM_CODE', 'valeurs': [p['code']]}], 'pageNumber': 1, 'pageSize': 10, 'operateur': 'ET', 'sort': 'PERTINENCE',
            'typePagination': 'ARTICLE'}}
        found = self.request('POST', '/search', search)
        ids = [x['id'] for r in found.get('results') or [] for s in r.get('sections') or [] for x in s.get('extracts') or []
               if x.get('id') and fold(str(x.get('num', '')).replace(' ', '')) == fold(str(p['number']))]
        if not ids:
            return {'trouve': False, 'versions': [], 'date_source': datetime.now(timezone.utc).date().isoformat()}
        art = self.request('POST', '/consult/getArticle', {'id': ids[0]}).get('article') or {}
        # 5.6.131 : la version en vigueur d'abord ; Légifrance ne joint le texte qu'à l'article lu, pas à la liste de ses versions
        liste = sorted(art.get('articleVersions') or [art], key=lambda v: str(v.get('etat', '')).upper() not in ('VIGUEUR', 'ABROGE_DIFF'))
        versions = [{'id': v.get('id'), 'etat': str(v.get('etat', '')).upper(), 'debut': v.get('dateDebut'), 'fin': v.get('dateFin'),
                     'texte': re.sub(r'<[^>]+>', ' ', str(v.get('texte') or (art.get('texte') if v.get('id') == art.get('id') else '') or ''))[:4000],
                     'url': 'https://www.legifrance.gouv.fr/codes/article_lc/' + str(v.get('id', ''))} for v in liste]
        return {'trouve': True, 'versions': versions[:5], 'date_source': datetime.now(timezone.utc).date().isoformat()}

    # 5.6.128 (P8) : concordances (renumérotation), convention collective par IDCC, jours sans Journal officiel
    def cap_law_concordances(self, p):
        from .piste56128 import concordances
        return concordances(self.request, p.get('id'))

    def cap_law_collective_agreement(self, p):
        from .piste56128 import convention_collective
        return convention_collective(self.request, p.get('idcc'))

    def cap_law_days_without_jo(self, p):
        from .piste56128 import jours_sans_jo
        return jours_sans_jo(self.request, p.get('annee'))


class Judilibre(PisteLegal):
    provider = 'judilibre_piste'

    def identity(self):
        out = self.request('GET', '/healthcheck')
        return {'compte': 'application PISTE', 'service': str(out.get('status') or 'disponible')}

    def cap_case_law_search(self, p):
        out = self.request('GET', '/search?' + urlencode({'query': p['query'][:200], 'page_size': min(int(p.get('limit', 5)), 10)}))
        return {'resultats': [{'id': r.get('id'), 'juridiction': r.get('jurisdiction'), 'chambre': r.get('chamber'), 'date': r.get('decision_date'),
                               'numero': r.get('number'), 'sommaire': str(r.get('summary') or '')[:500],
                               'url': 'https://www.courdecassation.fr/decision/' + str(r.get('id', ''))} for r in out.get('results') or []],
                'total': out.get('total'), 'limite': 'Décisions disponibles en données ouvertes seulement ; une absence de résultat ne prouve pas l’inexistence.'}

    def cap_case_law_read(self, p):
        r = self.request('GET', '/decision?' + urlencode({'id': p['id']}))
        from .decisions56128 import par_zones, zones_de   # 5.6.128 (P10) : la décision rangée par zones (motivation distincte des moyens)
        from .piste56128 import liens_decision   # 5.6.128 (P8) : textes visés, décision attaquée, suite, rapprochements
        texte = str(r.get('text') or '')[:60000]
        zones = zones_de(r, texte)
        return {'id': r.get('id'), 'juridiction': r.get('jurisdiction'), 'date': r.get('decision_date'), 'numero': r.get('number'),
                'texte': texte, 'url': 'https://www.courdecassation.fr/decision/' + str(r.get('id', '')),
                'zones': [{k: z[k] for k in ('zone', 'libelle', 'debut', 'fin')} for z in zones],
                'par_zones': par_zones(texte, zones),
                'liens': liens_decision(r),
                'lecture': 'Seules la motivation et le dispositif expriment la position de la juridiction ; les moyens sont ceux des parties.'}

    # 5.6.128 (P8) : arrêts rendus au visa d'un article ; décisions créées, modifiées ou retirées depuis une date
    def cap_case_law_by_visa(self, p):
        from .piste56128 import au_visa
        return au_visa(self.request, p.get('code'), p.get('numero'), p.get('limit') or 10)

    def cap_case_law_history(self, p):
        from .piste56128 import historique
        return historique(self.request, p.get('depuis'), p.get('ids') or ())

    def cap_case_law_verify_reference(self, p):
        """Décision retrouvée par son numéro exact (pourvoi ou RG) ; jamais par sa seule date."""
        number = str(p.get('pourvoi') or p.get('rg') or '').strip()
        if not number:
            raise Stop('identifiant_decision_requis')
        out = self.request('GET', '/search?' + urlencode({'query': '"%s"' % number, 'page_size': 10}))
        matches = [r for r in out.get('results') or [] if number in {str(n).replace(' ', '') for n in [r.get('number', '')] + list(r.get('numbers') or [])}]
        return {'trouve': bool(matches), 'decisions': [{'id': r.get('id'), 'date': r.get('decision_date'), 'chambre': r.get('chamber'),
                                                        'url': 'https://www.courdecassation.fr/decision/' + str(r.get('id', ''))} for r in matches[:5]]}


# ------------------------------------------------------------------------------------------------ I05 Pappers Justice
class PappersJustice(Adapter):
    provider = 'pappers_justice'

    def headers(self):
        return {'Authorization': 'Bearer ' + self.ctx.secret('api_key')}

    def identity(self):
        out = self.request('GET', '/recherche/article?' + urlencode({'q': 'article 1240 code civil', 'par_page': 1}))
        return {'compte': 'clé API valide', 'resultats_test': len(out.get('resultats') or [])}

    def cap_legal_search(self, p):
        if p.get('kind') == 'article':
            out = self.request('GET', '/recherche/article?' + urlencode({'q': p['query'][:300], 'par_page': min(int(p.get('limit', 5)), 10)}))
        else:
            out = self.request('GET', '/recherche/decision?' + urlencode({'q': p['query'][:300]}))
        return {'resultats': (out.get('resultats') or [])[:10], 'total': out.get('total')}

    def cap_legal_read(self, p):
        path = '/article/' if p.get('kind') == 'article' else '/decision/'
        return self.request('GET', path + quote(str(p['id'])))

    def cap_external_legal_ai_ask_authorized(self, p):
        out = self.request('POST', '/question-juridique/generer', {'question': p['question'][:5000], 'mode': p.get('mode', 'short')})
        out['statut'] = 'réponse d’une IA externe (Pappers Justice) : à vérifier sur les sources citées ; pas une source primaire'
        return out


# ------------------------------------------------------------------------------------------------ I06 Pennylane
class Pennylane(Adapter):
    provider = 'pennylane'

    def headers(self):
        return {'Authorization': 'Bearer ' + self.ctx.secret('api_token')}

    def identity(self):
        me = self.request('GET', '/me')
        company = me.get('company') or {}
        expected = str(self.ctx.params.get('company_id') or '')
        if expected and str(company.get('id') or '') != expected:
            raise Stop('societe_incorrecte')
        return {'compte': (me.get('user') or {}).get('email', ''), 'societe': company.get('name', ''), 'societe_id': str(company.get('id') or '')}

    def cap_billing_clients(self, p):
        flt = json.dumps([{'field': 'name', 'operator': 'search', 'value': p['query'][:120]}]) if p.get('query') else ''
        out = self.request('GET', '/customers' + ('?filter=' + quote(flt) if flt else ''))
        return {'clients': [{'id': c.get('id'), 'nom': c.get('name'), 'reference': c.get('external_reference')} for c in out.get('items') or []][:20]}

    def cap_billing_prepare(self, p):
        """Facture en BROUILLON (``draft: true``) ; aucune émission définitive depuis AxiorHub."""
        out = self.request('POST', '/customer_invoices', {'customer_id': p['customer_id'], 'date': p['date'], 'deadline': p['deadline'],
                                                          'invoice_lines': p['lines'], 'external_reference': p['reference'][:60], 'draft': True})
        return {'remote_ref': str(out.get('id') or ''), 'etat': out.get('status', 'draft'), 'montant': out.get('currency_amount')}

    def cap_billing_read_status(self, p):
        out = self.request('GET', '/customer_invoices/' + quote(str(p['remote_ref'])))
        return {'etat': out.get('status'), 'montant': out.get('currency_amount'), 'reste_du': out.get('remaining_amount'), 'numero': out.get('invoice_number')}

    def cap_billing_read_payments(self, p):
        out = self.request('GET', '/customer_invoices/%s/matched_transactions' % quote(str(p['remote_ref'])))
        return {'paiements': [{'date': t.get('date'), 'montant': t.get('amount'), 'libelle': t.get('label')} for t in out.get('items') or []]}


# ------------------------------------------------------------------------------------------------ I07 DocuSign
class DocuSign(OAuthCodeMixin, Adapter):
    provider = 'docusign'

    @property
    def token_url(self):
        return self.base + '/oauth/token'

    @property
    def authorize_url(self):
        return self.base + '/oauth/auth'

    def userinfo(self):
        return self.request('GET', '/oauth/userinfo')

    def _account(self):
        info = self.userinfo()
        wanted = str(self.ctx.params.get('account_id') or '')
        accounts = info.get('accounts') or []
        acc = next((a for a in accounts if not wanted or a.get('account_id') == wanted), None) or (accounts[0] if accounts else None)
        if not acc or urlsplit(acc.get('base_uri', '')).scheme != 'https' or not urlsplit(acc.get('base_uri', '')).netloc.endswith('docusign.net'):
            raise Stop('compte_docusign_introuvable')
        return acc['account_id'], acc['base_uri'].rstrip('/') + '/restapi/v2.1/accounts/' + acc['account_id']

    def identity(self):
        info = self.userinfo()
        return {'compte': info.get('email', ''), 'comptes_docusign': [a.get('account_name') for a in info.get('accounts') or []]}

    def cap_signature_send_approved(self, p):
        """5.6.117 (lot F, F4) : plusieurs PDF dans une enveloppe (``documents``), emplacements choisis (points PDF, origine en haut à gauche),
        expiration en jours (``expiration_jours``) ; sans ``documents``, comportement d'origine."""
        _, api = self._account()
        docs = p.get('documents') or [{'nom': p['filename'], 'contenu': p['content'], 'champs': []}]

        def tabs(i):
            out = [{'documentId': str(j + 1), 'pageNumber': str(int(c['page'])), 'xPosition': str(int(c['x'])), 'yPosition': str(int(c['y']))}
                   for j, d in enumerate(docs) for c in d.get('champs') or [] if int(c.get('signataire', -1)) == i]
            return out or [{'documentId': '1', 'pageNumber': str(p.get('page', 1)), 'xPosition': str(70 + 160 * (i % 3)), 'yPosition': '700'}]
        env = {'emailSubject': p['title'][:100], 'status': 'sent',
               'documents': [{'documentBase64': base64.b64encode(d['contenu']).decode(), 'name': d['nom'], 'fileExtension': 'pdf', 'documentId': str(j + 1)}
                             for j, d in enumerate(docs)],
               'recipients': {'signers': [dict({'email': s['email'], 'name': '%s %s' % (s['first_name'], s['last_name']), 'recipientId': str(i + 1),
                                                'routingOrder': str(s.get('order', 1)), 'tabs': {'signHereTabs': tabs(i)}}, **self._fournisseur(p, s))
                                           for i, s in enumerate(p['signers'])]},
               'customFields': {'textCustomFields': [{'name': 'axiorhub_reference', 'value': p['reference'][:100], 'show': 'false'}]}}
        if p.get('expiration_jours'):
            env['notification'] = {'useAccountDefaults': 'false', 'expirations': {'expireEnabled': 'true', 'expireAfter': str(int(p['expiration_jours'])), 'expireWarn': '0'}}
        out = self.request('POST', '', env, url=api + '/envelopes')
        return {'remote_ref': out.get('envelopeId', ''), 'etat': out.get('status', 'sent'), 'documents_distants': [str(j + 1) for j in range(len(docs))]}

    def _fournisseur(self, p, s):
        """5.6.121 (lot SG, SG3) : signature avancée ou qualifiée par un fournisseur « standards » de DocuSign (à qualifier sur le compte)."""
        code = str(p.get('niveau_demande') or '')
        if code not in DOCUSIGN_FOURNISSEURS:
            return {}
        nom = str(self.ctx.params.get('fournisseur_' + ('aes' if code == 'avancee' else 'qes')) or DOCUSIGN_FOURNISSEURS[code])
        fournisseur = {'signatureProviderName': nom}
        if s.get('telephone'):
            fournisseur['signatureProviderOptions'] = {'sms': s['telephone']}
        return {'recipientSignatureProviders': [fournisseur]}

    def cap_signature_status(self, p):
        _, api = self._account()
        out = self.request('GET', '', url=api + '/envelopes/' + quote(p['remote_ref']))
        return {'etat': out.get('status', '')}

    def cap_signature_signed_document(self, p):
        _, api = self._account()
        st = self.cap_signature_status(p)
        if st['etat'] != 'completed':
            raise Stop('signature_non_terminee')
        if p.get('documents_distants'):   # 5.6.117 (lot F) : un PDF signé par document, certificat de l'enveloppe
            ref = quote(p['remote_ref'])
            files = {'%d/document_signe.pdf' % j: self.request('GET', '', url=api + '/envelopes/%s/documents/%s' % (ref, quote(str(d))), raw=True, accept='application/pdf')
                     for j, d in enumerate(p['documents_distants'])}
            files['preuve.pdf'] = self.request('GET', '', url=api + '/envelopes/%s/documents/certificate' % ref, raw=True, accept='application/pdf')
            return {'etat': 'completed', 'fichiers': files}
        return {'etat': 'completed', 'fichiers': {
            'document_signe.pdf': self.request('GET', '', url=api + '/envelopes/%s/documents/combined' % quote(p['remote_ref']), raw=True, accept='application/pdf'),
            'certificat.pdf': self.request('GET', '', url=api + '/envelopes/%s/documents/certificate' % quote(p['remote_ref']), raw=True, accept='application/pdf')}}


# ------------------------------------------------------------------------------------------------ I08 SuperPDP
class SuperPDP(ClientCredentialsMixin, Adapter):
    """API bêta : OAuth 2.1 (identifiants client pour les données de l'entreprise). Formats et cycle de vie à qualifier."""
    provider = 'superpdp'

    @property
    def token_url(self):
        return self.base + '/oauth2/token'

    def headers(self):
        return {'Authorization': 'Bearer ' + self.client_token('')}

    def identity(self):
        me = self.request('GET', '/v1.beta/companies/me')
        return {'compte': me.get('name') or me.get('legal_name') or '', 'siren': me.get('siren') or ''}

    def cap_einvoice_receive(self, p):
        out = self.request('GET', '/v1.beta/invoices?' + urlencode({'direction': 'in', 'limit': min(int(p.get('limit', 20)), 50)}))
        return {'factures': (out.get('data') or out.get('items') or out if isinstance(out, list) else [])[:50]}

    def cap_einvoice_receive_detail(self, p):
        """5.6.70 : factures reçues avec leur contenu EN 16931 (numéro, date, vendeur, totaux), les plus récentes d'abord."""
        query = [('direction', 'in'), ('order', 'desc'), ('limit', str(min(int(p.get('limit', 100)), 1000))), ('expand[]', 'en_invoice')]
        out = self.request('GET', '/v1.beta/invoices?' + urlencode(query))
        data = out.get('data') if isinstance(out, dict) else out
        return {'factures': (data or [])[:1000]}

    def cap_ereporting_list(self, p):
        """5.6.70 : e-reportings transmis à l'administration (PPF), vendeur et acheteur, les plus récents d'abord."""
        out = self.request('GET', '/v1.beta/ereportings?' + urlencode({'order': 'desc', 'limit': min(int(p.get('limit', 100)), 1000)}))
        return {'rapports': (out.get('data') if isinstance(out, dict) else out) or []}

    def cap_einvoice_status(self, p):
        out = self.request('GET', '/v1.beta/invoice_events?' + urlencode({'invoice_id': p['remote_ref']}))
        return {'evenements': (out.get('data') if isinstance(out, dict) else out) or []}

    def cap_einvoice_download(self, p):
        return {'fichiers': {'facture': self.request('GET', '/v1.beta/invoices/%s/download' % quote(str(p['remote_ref'])), raw=True, accept='*/*')}}

    def cap_einvoice_send_approved(self, p):
        ref = str(p.get('reference') or '')[:36]   # 5.6.70 : identifiant externe (rapprochement, pas de double dépôt)
        out = self.ctx.http(self.base).request('POST', self.base + '/v1.beta/invoices' + (('?' + urlencode({'external_id': ref})) if ref else ''), p['content'],
                                               {**self.headers(), 'Content-Type': p.get('content_type', 'application/xml'), 'Accept': 'application/json'}, 5_000_000)
        data = json.loads(out or b'{}')
        return {'remote_ref': str(data.get('id') or ''), 'etat': data.get('status') or 'deposee'}


# ------------------------------------------------------------------------------------------------ I09 B2Brouter
class B2Brouter(Adapter):
    provider = 'b2brouter'

    def headers(self):
        h = {'X-B2B-API-Key': self.ctx.secret('api_key')}
        if self.ctx.params.get('api_version'):
            h['X-B2B-API-Version'] = self.ctx.params['api_version']
        return h

    def identity(self):
        out = self.request('GET', '/accounts')
        accounts = out.get('accounts') or []
        wanted = str(self.ctx.params.get('account_id') or '')
        if wanted and not any(str(a.get('identifier') or a.get('id')) == wanted for a in accounts):
            raise Stop('compte_b2brouter_introuvable')
        return {'compte': ', '.join(str(a.get('name') or a.get('identifier')) for a in accounts[:3]), 'comptes': len(accounts)}

    def cap_einvoice_send_approved(self, p):
        acc = self.ctx.params.get('account_id', '')
        if p.get('content'):   # 5.6.70 : facture Factur-X émise par AxiorHub, importée telle quelle puis envoyée par B2Brouter
            hdr = {**self.headers(), 'Content-Type': 'application/octet-stream', 'Accept': 'application/json'}
            target = self.base + '/accounts/%s/invoices/import?%s' % (quote(acc), urlencode({'send_after_import': 'true', 'issued': 'true'}))
            raw = self.ctx.http(target).request('POST', target, p['content'], hdr, 5_000_000)
            inv = (json.loads(raw or b'{}').get('invoice') or json.loads(raw or b'{}'))
            return {'remote_ref': str(inv.get('id') or ''), 'etat': inv.get('state') or 'sending'}
        out = self.request('POST', '/accounts/%s/invoices' % quote(acc), {'invoice': p['invoice'], 'send_after_import': False})
        inv = out.get('invoice') or {}
        self.request('POST', '/invoices/send_invoice/%s' % quote(str(inv.get('id'))), {})
        return {'remote_ref': str(inv.get('id') or ''), 'etat': 'envoyee'}

    def cap_einvoice_status(self, p):
        inv = (self.request('GET', '/invoices/' + quote(str(p['remote_ref']))).get('invoice') or {})
        return {'etat': inv.get('state'), 'numero': inv.get('number')}

    def cap_einvoice_receive(self, p):
        acc = self.ctx.params.get('account_id', '')
        out = self.request('GET', '/accounts/%s/invoices?%s' % (quote(acc), urlencode({'type': 'ReceivedInvoice', 'limit': min(int(p.get('limit', 20)), 50)})))
        return {'factures': [{'id': i.get('id'), 'numero': i.get('number'), 'date': i.get('date'), 'etat': i.get('state')} for i in out.get('invoices') or []]}

    def cap_einvoice_receive_detail(self, p):
        """5.6.70 : factures reçues (fournisseur, montants, état) — liste réduite de l'API."""
        acc = self.ctx.params.get('account_id', '')
        out = self.request('GET', '/accounts/%s/invoices?%s' % (quote(acc), urlencode({'type': 'ReceivedInvoice', 'limit': min(int(p.get('limit', 100)), 500)})))
        return {'factures': out.get('invoices') or []}

    def cap_ereporting_list(self, p):
        """5.6.70 : comptes rendus fiscaux (tax reports) transmis par B2Brouter."""
        acc = self.ctx.params.get('account_id', '')
        out = self.request('GET', '/accounts/%s/tax_reports?%s' % (quote(acc), urlencode({'limit': min(int(p.get('limit', 100)), 500)})))
        return {'rapports': out.get('tax_reports') or []}

    def cap_einvoice_download(self, p):
        return {'fichiers': {'facture.pdf': self.request('GET', '/invoices/%s/as/pdf.invoice' % quote(str(p['remote_ref'])), raw=True, accept='*/*')}}


# ------------------------------------------------------------------------------------------------ I10 GoCardless
class GoCardless(Adapter):
    provider = 'gocardless'

    def headers(self):
        return {'Authorization': 'Bearer ' + self.ctx.secret('access_token'), 'GoCardless-Version': '2015-07-06'}

    def identity(self):
        out = self.request('GET', '/creditors?limit=1')
        cred = (out.get('creditors') or [{}])[0]
        return {'compte': cred.get('name', ''), 'creancier': cred.get('id', '')}

    def cap_payment_prepare_mandate(self, p):
        br = self.request('POST', '/billing_requests', {'billing_requests': {'mandate_request': {'scheme': 'sepa_core'},
                                                                              'metadata': {'axiorhub': p['reference'][:40]}}},
                          headers={'Idempotency-Key': p['idempotency_key']})['billing_requests']
        flow = self.request('POST', '/billing_request_flows', {'billing_request_flows': {'links': {'billing_request': br['id']}}},
                            headers={'Idempotency-Key': p['idempotency_key'] + '-flux'})['billing_request_flows']
        return {'remote_ref': br['id'], 'etat': br.get('status'), 'lien_autorisation': flow.get('authorisation_url')}

    def cap_payment_submit_authorized(self, p):
        pay = self.request('POST', '/payments', {'payments': {'amount': int(p['amount_cents']), 'currency': 'EUR', 'description': p['description'][:100],
                                                             'links': {'mandate': p['mandate']}, 'metadata': {'axiorhub': p['reference'][:40]}}},
                           headers={'Idempotency-Key': p['idempotency_key']})['payments']
        return {'remote_ref': pay['id'], 'etat': pay.get('status')}

    def cap_payment_status(self, p):
        ref = str(p['remote_ref'])
        if ref.startswith('BRQ'):
            br = self.request('GET', '/billing_requests/' + quote(ref))['billing_requests']
            return {'etat': br.get('status'), 'mandat': (br.get('links') or {}).get('mandate_request_mandate', '')}
        pay = self.request('GET', '/payments/' + quote(ref))['payments']
        return {'etat': pay.get('status'), 'montant': pay.get('amount')}


# ------------------------------------------------------------------------------------------------ I11 Chorus Pro
class ChorusPro(PisteLegal):
    """Raccordement PISTE + compte technique (en-tête ``cpro-account``). Mode de raccordement et charges utiles à qualifier."""
    provider = 'chorus_pro'

    def headers(self):
        login = '%s:%s' % (self.ctx.params.get('technical_login', ''), self.ctx.secret('technical_password'))
        return {'Authorization': 'Bearer ' + self.client_token('openid'), 'cpro-account': base64.b64encode(login.encode()).decode()}

    def identity(self):
        out = self.request('GET', '/cpro/transverses/v1/health-check')
        return {'compte': self.ctx.params.get('technical_login', ''), 'service': str(out.get('codeRetour', out.get('status', 'disponible')))}

    def cap_public_invoice_prepare(self, p):
        out = self.request('POST', '/cpro/structures/v1/rechercher', {'structure': {'identifiantStructure': p['siret'], 'typeIdentifiantStructure': 'SIRET'}})
        return {'structures': out.get('listeStructures') or [], 'code_retour': out.get('codeRetour')}

    def cap_public_invoice_submit_approved(self, p):
        out = self.request('POST', '/cpro/factures/v1/soumettre', p['facture'])
        return {'remote_ref': str(out.get('identifiantFactureCPP') or ''), 'etat': out.get('statutFacture') or out.get('libelle', ''),
                'code_retour': out.get('codeRetour')}

    def cap_public_invoice_status(self, p):
        out = self.request('POST', '/cpro/factures/v1/consulter/fournisseur', {'identifiantFactureCPP': int(p['remote_ref'])})
        return {'etat': out.get('statutFacture') or out.get('libelleStatut', ''), 'code_retour': out.get('codeRetour')}


# ------------------------------------------------------------------------------------------------ I12 Maileva
class Maileva(Adapter):
    """Courrier papier (Mail v2) : jeton par identifiants du contrat ; options, coût et preuves selon l'offre — à qualifier."""
    provider = 'maileva'
    _cache = {}

    def _token(self):
        key = (self.ctx.env, self.ctx.params.get('client_id', ''), self.ctx.params.get('username', ''))
        cached = self._cache.get(key)
        if cached and cached[1] > time.time() + 30:
            return cached[0]
        url = url_of('maileva_auth', self.ctx.env)
        form = {'grant_type': 'password', 'client_id': self.ctx.params.get('client_id', ''), 'client_secret': self.ctx.secret('client_secret'),
                'username': self.ctx.params.get('username', ''), 'password': self.ctx.secret('password')}
        out = json.loads(self.ctx.http(url).request('POST', url, urlencode(form).encode(), {'Content-Type': 'application/x-www-form-urlencoded'}, 500_000))
        if not out.get('access_token'):
            raise Stop('jeton_fournisseur_invalide')
        self._cache[key] = (out['access_token'], time.time() + int(out.get('expires_in', 600)))
        return out['access_token']

    def headers(self):
        return {'Authorization': 'Bearer ' + self._token()}

    def identity(self):
        out = self.request('GET', '/sendings?start_index=1&count=1')
        return {'compte': self.ctx.params.get('username', ''), 'envois_visibles': out.get('count', len(out.get('sendings') or []))}

    def cap_paper_mail_send_approved(self, p):
        s = self.request('POST', '/sendings', {'name': p['title'][:100]})
        sid = s['id']
        self.request('POST', '/sendings/%s/documents' % sid, multipart=({'metadata': json.dumps({'priority': 1, 'name': p['filename']})},
                                                                         {'document': (p['filename'], p['content'], 'application/pdf')}))
        self.request('POST', '/sendings/%s/recipients' % sid, p['address'])
        self.request('PATCH', '/sendings/%s' % sid, {'postage_type': p.get('postage_type', 'ECONOMIC'), 'color_printing': bool(p.get('color')),
                                                    'duplex_printing': bool(p.get('duplex', True))})
        self.request('POST', '/sendings/%s/submit' % sid, {})
        return {'remote_ref': sid, 'etat': 'soumis'}

    def cap_paper_mail_status(self, p):
        out = self.request('GET', '/sendings/' + quote(str(p['remote_ref'])))
        return {'etat': out.get('status'), 'cout': out.get('price') or out.get('billed_price')}

    def cap_paper_mail_proofs(self, p):
        return {'fichiers': {'preuve_de_depot.pdf': self.request('GET', '/sendings/%s/download_deposit_proof' % quote(str(p['remote_ref'])), raw=True,
                                                                 accept='application/pdf')}}


# ------------------------------------------------------------------------------------------------ I13 Microsoft Graph
GRAPH_SCOPES = {'calendar.read': 'Calendars.Read', 'mail.read': 'Mail.Read', 'mail.create_draft': 'Mail.ReadWrite', 'contacts.read': 'Contacts.Read',
                'documents.read_selected': 'Files.Read'}


class MicrosoftGraph(OAuthCodeMixin, Adapter):
    provider = 'microsoft_graph'

    @property
    def token_url(self):
        return '%s/%s/oauth2/v2.0/token' % (url_of('microsoft_login', self.ctx.env), quote(self.ctx.params.get('tenant') or 'common'))

    @property
    def authorize_url(self):
        return '%s/%s/oauth2/v2.0/authorize' % (url_of('microsoft_login', self.ctx.env), quote(self.ctx.params.get('tenant') or 'common'))

    @staticmethod
    def scopes(capabilities):
        return ' '.join(['offline_access', 'User.Read'] + sorted({GRAPH_SCOPES[c] for c in capabilities if c in GRAPH_SCOPES}))

    def identity(self):
        me = self.request('GET', '/me?$select=userPrincipalName,displayName')
        return {'compte': me.get('userPrincipalName') or me.get('displayName') or ''}

    def cap_calendar_read(self, p):
        start = p.get('start') or datetime.now(timezone.utc).isoformat()
        end = p.get('end') or (datetime.now(timezone.utc) + timedelta(days=14)).isoformat()
        out = self.request('GET', '/me/calendarview?' + urlencode({'startDateTime': start, 'endDateTime': end, '$top': 50, '$select': 'subject,start,end,location'}))
        return {'evenements': [{'titre': x.get('subject'), 'debut': (x.get('start') or {}).get('dateTime'), 'fin': (x.get('end') or {}).get('dateTime')}
                               for x in out.get('value') or []]}

    def cap_mail_read(self, p):
        out = self.request('GET', '/me/messages?' + urlencode({'$top': min(int(p.get('limit', 10)), 25), '$select': 'subject,from,receivedDateTime,bodyPreview,internetMessageId'}))
        return {'messages': [{'objet': m.get('subject'), 'de': ((m.get('from') or {}).get('emailAddress') or {}).get('address'), 'date': m.get('receivedDateTime'),
                              'apercu': m.get('bodyPreview'), 'message_id': m.get('internetMessageId')} for m in out.get('value') or []]}

    def cap_mail_create_draft(self, p):
        out = self.request('POST', '/me/messages', {'subject': p['subject'][:200], 'body': {'contentType': 'Text', 'content': p['body'][:50000]},
                                                    'toRecipients': [{'emailAddress': {'address': a}} for a in p.get('to', [])[:20]]})
        return {'remote_ref': out.get('id', ''), 'etat': 'brouillon'}

    def test_relire(self, ref, marque):
        """5.6.89 : réouverture du brouillon de test ; ``changeKey`` change dès qu'une personne le modifie."""
        out = self.request('GET', '/me/messages/%s?$select=subject,isDraft,changeKey,toRecipients' % quote(str(ref), safe=''))
        return {'empreinte': str(out.get('changeKey') or ''), 'conforme': bool(out.get('isDraft')) and marque in str(out.get('subject') or '') and not out.get('toRecipients')}

    def test_retirer(self, ref):
        self.request('POST', '/me/messages/%s/move' % quote(str(ref), safe=''), {'destinationId': 'deleteditems'})    # corbeille de la boîte
        return {'corbeille': True}

    def test_chercher(self, marque):
        out = self.request('GET', '/me/mailFolders/drafts/messages?' + urlencode({'$search': '"%s"' % marque, '$select': 'id,subject', '$top': 2}))
        rows = [m for m in out.get('value') or [] if marque in str(m.get('subject') or '')]
        if len(rows) > 1:
            raise Stop('plusieurs_ressources_de_test')
        return rows[0].get('id', '') if rows else ''

    def cap_contacts_read(self, p):
        out = self.request('GET', '/me/contacts?' + urlencode({'$top': 25, '$select': 'displayName,emailAddresses,companyName'}))
        return {'contacts': [{'nom': c.get('displayName'), 'societe': c.get('companyName')} for c in out.get('value') or []]}

    def cap_documents_read_selected(self, p):
        folder = str(self.ctx.params.get('drive_folder') or '').strip('/')
        if not folder:
            raise Stop('dossier_onedrive_non_choisi')
        out = self.request('GET', '/me/drive/root:/%s:/children?$top=50' % quote(folder))
        return {'fichiers': [{'id': f.get('id'), 'nom': f.get('name'), 'modifie': f.get('lastModifiedDateTime'), 'version': f.get('eTag')} for f in out.get('value') or []]}


# ------------------------------------------------------------------------------------------------ I14 Google Workspace
GOOGLE_SCOPES = {'calendar.read': 'https://www.googleapis.com/auth/calendar.readonly', 'calendar.write': 'https://www.googleapis.com/auth/calendar.events',
                 'mail.read': 'https://www.googleapis.com/auth/gmail.readonly',
                 'mail.create_draft': 'https://www.googleapis.com/auth/gmail.compose', 'documents.read_selected': 'https://www.googleapis.com/auth/drive.readonly',
                 'documents.export': 'https://www.googleapis.com/auth/drive.readonly'}


class GoogleWorkspace(OAuthCodeMixin, Adapter):
    provider = 'google_workspace'
    token_url = 'https://oauth2.googleapis.com/token'
    authorize_url = 'https://accounts.google.com/o/oauth2/v2/auth'

    @staticmethod
    def scopes(capabilities):
        return ' '.join(['openid', 'email'] + sorted({GOOGLE_SCOPES[c] for c in capabilities if c in GOOGLE_SCOPES}))

    def identity(self):
        me = self.request('GET', '', url='https://openidconnect.googleapis.com/v1/userinfo')
        return {'compte': me.get('email', '')}

    def cap_calendar_read(self, p):
        cal = quote(self.ctx.params.get('calendar_id') or 'primary')
        out = self.request('GET', '/calendar/v3/calendars/%s/events?%s' % (cal, urlencode({'timeMin': datetime.now(timezone.utc).isoformat(), 'maxResults': 50,
                                                                                              'singleEvents': 'true', 'orderBy': 'startTime'})))
        return {'evenements': [{'titre': x.get('summary'), 'debut': (x.get('start') or {}).get('dateTime') or (x.get('start') or {}).get('date')}
                               for x in out.get('items') or []]}

    def _event_path(self, ident=''):
        cal = quote(self.ctx.params.get('calendar_id') or 'primary', safe='')
        return '/calendar/v3/calendars/%s/events%s' % (cal, '/' + quote(str(ident), safe='') if ident else '')

    def cap_calendar_write(self, p):
        """5.6.88 : copie des audiences (propagation5688 seulement ; cette capacité n'est pas un outil de l'agent). Aucun invité, aucune
        notification (sendUpdates=none) ; création à identifiant choisi par AxiorHub : une reprise ne crée pas de doublon ; modification et
        suppression conditionnelles (If-Match) : Google refuse (http_412) si l'événement a changé depuis la lecture."""
        action, ident = p.get('action'), str(p.get('id') or '')
        match = {'If-Match': p['etag']} if p.get('etag') else None
        if action == 'lire':
            try:
                return {'evenement': self.request('GET', self._event_path(ident))}
            except Stop as ex:
                if str(ex).split(':')[0] in ('http_404', 'http_410'):
                    return {'evenement': None}
                raise
        if action == 'creer':
            try:
                return {'evenement': self.request('POST', self._event_path() + '?sendUpdates=none', {**p['corps'], 'id': ident})}
            except Stop as ex:
                if str(ex).split(':')[0] != 'http_409':
                    raise
                return {'evenement': self.request('GET', self._event_path(ident))}
        if action == 'modifier':
            return {'evenement': self.request('PATCH', self._event_path(ident) + '?sendUpdates=none', p['corps'], headers=match)}
        if action == 'supprimer':
            try:
                self.request('DELETE', self._event_path(ident) + '?sendUpdates=none', headers=match)
            except Stop as ex:
                if str(ex).split(':')[0] not in ('http_404', 'http_410'):
                    raise
            return {'evenement': None}
        raise Stop('action_agenda_inconnue')

    def cap_mail_read(self, p):
        out = self.request('GET', '', url='https://gmail.googleapis.com/gmail/v1/users/me/messages?' + urlencode({'maxResults': min(int(p.get('limit', 10)), 25)}))
        return {'messages': [{'id': m.get('id'), 'fil': m.get('threadId')} for m in out.get('messages') or []]}

    def cap_mail_create_draft(self, p):
        from email.message import EmailMessage
        msg = EmailMessage()
        msg['To'] = ', '.join(p.get('to', [])[:20])
        msg['Subject'] = p['subject'][:200]
        msg.set_content(p['body'][:50000])
        raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
        out = self.request('POST', '', {'message': {'raw': raw}}, url='https://gmail.googleapis.com/gmail/v1/users/me/drafts')
        return {'remote_ref': out.get('id', ''), 'etat': 'brouillon'}

    def test_relire(self, ref, marque):
        """5.6.89 : réouverture du brouillon de test ; l'empreinte couvre objet, destinataires et extrait."""
        out = self.request('GET', '', url='https://gmail.googleapis.com/gmail/v1/users/me/drafts/%s?format=metadata' % quote(str(ref), safe=''))
        message = out.get('message') or {}
        heads = {str(h.get('name', '')).lower(): str(h.get('value', '')) for h in (message.get('payload') or {}).get('headers') or []}
        sujet = heads.get('subject', '')
        trace = '|'.join((sujet, heads.get('to', ''), str(message.get('snippet') or '')))
        return {'empreinte': hashlib.sha256(trace.encode('utf-8')).hexdigest(), 'conforme': marque in sujet and not heads.get('to')}

    def test_retirer(self, ref):
        """La portée « compose » ne donne pas accès à la corbeille de Gmail : seul CE brouillon est supprimé, après relecture de son empreinte."""
        self.request('DELETE', '', url='https://gmail.googleapis.com/gmail/v1/users/me/drafts/%s' % quote(str(ref), safe=''))
        return {'corbeille': False}

    def test_chercher(self, marque):
        out = self.request('GET', '', url='https://gmail.googleapis.com/gmail/v1/users/me/drafts?' + urlencode({'q': 'subject:' + marque, 'maxResults': 2}))
        rows = out.get('drafts') or []
        if len(rows) > 1:
            raise Stop('plusieurs_ressources_de_test')
        return rows[0].get('id', '') if rows else ''

    def cap_documents_read_selected(self, p):
        folder = str(self.ctx.params.get('drive_folder_id') or '')
        if not folder:
            raise Stop('dossier_drive_non_choisi')
        out = self.request('GET', '/drive/v3/files?' + urlencode({'q': "'%s' in parents and trashed=false" % folder.replace("'", ''), 'pageSize': 50,
                                                                 'fields': 'files(id,name,mimeType,modifiedTime,version)'}))
        return {'fichiers': out.get('files') or []}

    def cap_documents_export(self, p):
        fid = quote(str(p['id']))
        meta = self.request('GET', '/drive/v3/files/%s?fields=id,name,mimeType,version' % fid)
        if str(meta.get('mimeType', '')).startswith('application/vnd.google-apps.'):
            data = self.request('GET', '/drive/v3/files/%s/export?mimeType=application/pdf' % fid, raw=True, accept='*/*')
            name = meta.get('name', 'document') + '.pdf'
        else:
            data = self.request('GET', '/drive/v3/files/%s?alt=media' % fid, raw=True, accept='*/*')
            name = meta.get('name', 'document')
        return {'fichiers': {name: data}, 'version': meta.get('version'), 'id': meta.get('id')}


# ------------------------------------------------------------------------------------------------ I15 Axonaut
class Axonaut(Adapter):
    provider = 'axonaut'

    def headers(self):
        return {'userApiKey': self.ctx.secret('api_key')}

    def identity(self):
        me = self.request('GET', '/me')
        return {'compte': me.get('email') or me.get('name') or '', 'societe': (me.get('company') or {}).get('name', '') if isinstance(me.get('company'), dict) else ''}

    def cap_crm_lookup(self, p):
        q = {'siret': p['siret']} if p.get('siret') else {'search': p['query'][:120]}
        out = self.request('GET', '/companies?' + urlencode(q))
        items = out if isinstance(out, list) else out.get('companies') or []
        return {'societes': [{'id': c.get('id'), 'nom': c.get('name'), 'siret': c.get('siret'), 'client': c.get('is_customer')} for c in items[:20]]}

    def cap_billing_prepare_when_supported(self, p):
        out = self.request('POST', '/quotations', p['quotation'])
        return {'remote_ref': str(out.get('id') or ''), 'etat': 'devis_brouillon'}


# ------------------------------------------------------------------------------------------------ données publiques (sans clé)
class RechercheEntreprises(Adapter):
    """API Recherche d'entreprises (données publiques, sans authentification) : premier rapprochement d'un SIREN."""
    provider = 'recherche_entreprises'

    def identity(self):
        return {'compte': 'service public sans authentification'}

    def cap_company_lookup(self, p):
        q = str(p.get('siren') or p.get('query') or '').strip()
        out = self.request('GET', '/search?' + urlencode({'q': q[:120], 'page': 1, 'per_page': 5}))
        res = []
        for r in out.get('results') or []:
            siege = r.get('siege') or {}
            voie = ' '.join(str(siege.get(k)) for k in ('numero_voie', 'indice_repetition', 'type_voie', 'libelle_voie') if siege.get(k))
            res.append({'siren': r.get('siren'), 'nom': r.get('nom_complet') or r.get('nom_raison_sociale'), 'siege': siege.get('adresse'),
                        'siret': siege.get('siret'), 'adresse_ligne1': voie or None, 'code_postal': siege.get('code_postal'),
                        'ville': siege.get('libelle_commune'), 'etat': r.get('etat_administratif'), 'dirigeants': [d.get('nom') or d.get('denomination') for d in (r.get('dirigeants') or [])][:5]})
        return {'resultats': res, 'source': 'API Recherche d’entreprises (data.gouv.fr)', 'date': datetime.now(timezone.utc).date().isoformat(),
                'limite': 'Données d’annuaire : elles ne prouvent pas le pouvoir de signer de la personne qui engage le client.'}


class EurLexCellar(Adapter):
    """5.6.128 (P8) : EUR-Lex, point SPARQL public de Cellar (sans authentification) : transposition d'une directive, arrêts de la CJUE."""
    provider = 'eurlex_cellar'

    def identity(self):
        return {'compte': 'service public sans authentification'}

    def cap_eu_law_transposition(self, p):
        from .piste56128 import directive_de, transposition
        return transposition(self.request, p.get('celex') or directive_de(p.get('reference')) or '', p.get('pays') or 'FRA')

    def cap_eu_law_case_law(self, p):
        from .piste56128 import arrets_cjue
        return arrets_cjue(self.request, p.get('celex'), p.get('limit') or 10)


class InpiRne(Adapter):
    """Registre national des entreprises (documentations INPI « Actes » v4.0 et « Comptes annuels » v6-1, relues le 2026-11-01 ; aucun appel réel fait pendant le développement).
    Jeton obtenu à chaque passage, gardé dans l'instance seulement ; identifiant et mot de passe ne sortent du coffre que pour cette connexion, et ne vont dans aucune erreur."""
    provider = 'inpi_rne'
    DOCUMENTS = {'acte': 'actes', 'bilan': 'bilans'}

    def __init__(self, ctx):
        super().__init__(ctx)
        self._jeton = ''

    def _connexion(self):
        if self._jeton:
            return self._jeton
        url = self.base + '/api/sso/login'
        corps = json.dumps({'username': self.ctx.secret('username'), 'password': self.ctx.secret('password')}).encode('utf-8')
        out = self.ctx.http(url).request('POST', url, corps, {'Content-Type': 'application/json', 'Accept': 'application/json'}, 2_000_000)
        try:
            self._jeton = str(json.loads(out)['token'])
        except (ValueError, KeyError, TypeError):
            raise Stop('jeton_fournisseur_invalide') from None
        if not self._jeton:
            raise Stop('jeton_fournisseur_invalide')
        return self._jeton

    def headers(self):
        return {'Authorization': 'Bearer ' + self._connexion()}

    def identity(self):
        self._connexion()
        return {'compte': 'compte INPI reconnu'}

    def cap_registre_documents(self, p):
        """Liste brute des actes et des comptes ; aucun fichier n'est lu ici."""
        siren = re.sub(r'\D', '', str(p.get('siren') or ''))
        if len(siren) != 9:
            raise Stop('siren_invalide')
        out = self.request('GET', '/api/companies/%s/attachments' % siren)
        return {'actes': out.get('actes') or [], 'bilans': out.get('bilans') or []} if isinstance(out, dict) else {'actes': [], 'bilans': []}

    def cap_registre_identite(self, p):
        """5.6.117 (lot A, A4) : identité d'une société lue dans le RNE (``/api/companies/{siren}``), capacité distincte des documents et
        « à qualifier » tant qu'aucun compte réel n'a répondu : la réponse est rendue avec ``qualification`` « a_qualifier » et n'est
        jamais présentée comme une identité vérifiée. Champs lus sous les noms de la documentation (formalité, personne morale) ;
        absents : vides, jamais inventés."""
        siren = re.sub(r'\D', '', str(p.get('siren') or ''))
        if len(siren) != 9:
            raise Stop('siren_invalide')
        out = self.request('GET', '/api/companies/%s' % siren)
        if not isinstance(out, dict):
            raise Stop('reponse_fournisseur_invalide')
        contenu = ((out.get('formality') or {}).get('content') or {}) if isinstance(out.get('formality'), dict) else {}
        pm = contenu.get('personneMorale') if isinstance(contenu.get('personneMorale'), dict) else {}
        ident = ((pm.get('identite') or {}).get('entreprise') or {}) if isinstance(pm.get('identite'), dict) else {}
        adresse = ((pm.get('adresseEntreprise') or {}).get('adresse') or {}) if isinstance(pm.get('adresseEntreprise'), dict) else {}
        voie = ' '.join(str(adresse.get(k) or '') for k in ('numVoie', 'typeVoie', 'voie') if adresse.get(k)).strip()
        lieu = ' '.join(str(adresse.get(k) or '') for k in ('codePostal', 'commune') if adresse.get(k)).strip()
        return {'siren': str(out.get('siren') or siren)[:9], 'denomination': str(ident.get('denomination') or '')[:300],
                'forme_juridique': str(ident.get('formeJuridique') or '')[:120], 'adresse': ', '.join(x for x in (voie, lieu) if x)[:300],
                'qualification': 'a_qualifier', 'source': 'INPI, registre national des entreprises (identité à qualifier)'}

    def cap_registre_telecharger(self, p):
        """PDF d'un acte ou d'un compte. La documentation montre une réponse binaire ou un ``data:application/pdf;base64,…`` : les deux sont acceptés, rien d'autre."""
        dossier, ident = self.DOCUMENTS.get(str(p.get('nature') or '')), str(p.get('id') or '')
        if not dossier or not re.fullmatch(r'[\w-]{1,120}', ident):
            raise Stop('document_registre_invalide')
        raw = self.request('GET', '/api/%s/%s/download' % (dossier, quote(ident, safe='')), raw=True, limit=int(p.get('limite') or 30_000_000) * 2, accept='application/pdf, application/json, */*')
        debut = raw[:64].strip().lstrip(b'"')
        if debut.startswith(b'data:application/pdf;base64,'):
            try:
                raw = base64.b64decode(raw.strip().strip(b'"').split(b',', 1)[1], validate=False)
            except ValueError:
                raise Stop('document_registre_illisible') from None
        if not raw.startswith(b'%PDF-'):
            raise Stop('document_registre_illisible')
        if len(raw) > int(p.get('limite') or 30_000_000):
            raise Stop('reponse_trop_volumineuse')
        return {'fichier': raw, 'taille': len(raw)}


# ------------------------------------------------------------------------------------------------ 5.6.109 (lot S, G19 et G21) : services étrangers
# Contrats d'après les documentations officielles (Companies House Public Data et Document API, SEC EDGAR, OpenCorporates, CanLII,
# CourtListener) relues le 23 novembre 2026 ; AUCUN appel réel n'a été fait : les essais passent par de faux transports. Les plans de requête
# viennent de ``international56109`` (numéros textuels, pagination bornée) ; aucune adresse n'est choisie par le modèle.
SONDE_NUMERO_UK = '00000006'     # numéro public neutre pour la sonde « fiche » et « historique » (aucune donnée du cabinet)
SONDE_CIK = '320193'             # déposant public neutre pour la sonde SEC
MAX_PAGES_HISTORIQUE = 10        # 10 pages de 100 dépôts au plus par passage : au-delà, l'historique est dit « incomplet »
MAX_DOCUMENT = 30_000_000


def _format_document(raw, accepte=('application/pdf',)):
    """Format reconnu à l'octet (jamais d'après l'extension seule) ; une page de connexion HTML n'est jamais rangée comme un acte."""
    tete = bytes(raw[:512]).lstrip().lower()
    if tete.startswith(b'%pdf-') and 'application/pdf' in accepte:
        return 'application/pdf'
    if tete.startswith((b'<!doctype html', b'<html')) or b'<html' in tete[:200]:
        if 'text/html' in accepte:
            return 'text/html'
        raise Stop('document_html_recu')
    raise Stop('document_illisible')


class CompaniesHouse(Adapter):
    """Companies House (Royaume-Uni) : Public Data API (recherche, fiche, historique des dépôts) et Document API (métadonnées, contenu).
    Clé de lecture en HTTP Basic (clé comme identifiant, mot de passe vide), envoyée SEULEMENT aux hôtes déclarés ci-dessous ; un 401
    ne déclenche aucun essai avec une autre identité ; un 429 est rendu tel quel (le travail attend). ``company_number`` reste du texte."""
    provider = 'uk_companies_house'
    HOTES_DOCUMENTS = ('frontend-doc-api.company-information.service.gov.uk', 'document-api.company-information.service.gov.uk')

    def headers(self):
        return {'Authorization': 'Basic ' + base64.b64encode((self.ctx.secret('api_key') + ':').encode()).decode()}

    def identity(self):
        self.request('GET', '/search/companies?' + urlencode({'q': 'ZORVAL', 'items_per_page': 1}))
        return {'compte': 'clé Companies House reconnue'}

    def _numero(self, p):
        from .international56109 import requete_historique_uk
        numero = SONDE_NUMERO_UK if p.get('sonde') else p.get('numero')
        requete_historique_uk(numero)            # contrôle de forme : 8 caractères, zéros de tête conservés, jamais un entier
        return numero

    def cap_societe_rechercher(self, p):
        q = 'ZORVAL' if p.get('sonde') else str(p.get('query') or '').strip()[:120]
        out = self.request('GET', '/search/companies?' + urlencode({'q': q, 'items_per_page': 5}))
        return {'resultats': [{'numero': str(r.get('company_number') or ''), 'nom': r.get('title'), 'statut': r.get('company_status')}
                              for r in (out.get('items') or []) if isinstance(r, dict)][:5]}

    def cap_societe_lire(self, p):
        numero = self._numero(p)
        out = self.request('GET', '/company/' + numero)
        return {'societe': {'numero': str(out.get('company_number') or numero), 'nom': out.get('company_name'), 'statut': out.get('company_status'),
                            'juridiction': out.get('jurisdiction'), 'creation': out.get('date_of_creation')}, 'resultats': [numero]}

    def cap_documents_lister(self, p):
        """Historique paginé et borné ; ``complet`` faux si le nombre annoncé n'est pas atteint (jamais présenté comme exhaustif)."""
        from .international56109 import requete_historique_uk
        numero = self._numero(p)
        documents, total, pages = [], None, 1 if p.get('sonde') else min(int(p.get('pages') or MAX_PAGES_HISTORIQUE), MAX_PAGES_HISTORIQUE)
        for page in range(pages):
            r = requete_historique_uk(numero, page=page, taille=100)
            out = self.request('GET', r['url'][len(self.base):] + '?' + urlencode(r['params']))
            items = [x for x in (out.get('items') or []) if isinstance(x, dict)]
            total = int(out.get('total_count') or 0) if total is None else total
            for x in items:
                lien = ((x.get('links') or {}).get('document_metadata') or '')
                documents.append({'reference': str(x.get('transaction_id') or ''), 'date': str(x.get('date') or '')[:10], 'type': str(x.get('type') or ''),
                                  'categorie': str(x.get('category') or ''), 'description': str(x.get('description') or '')[:200],
                                  'revision': str(x.get('barcode') or x.get('date') or '')[:60], 'metadonnees': lien if isinstance(lien, str) else '',
                                  'pages': x.get('pages')})
            if not items or len(documents) >= total:
                break
        return {'documents': documents, 'total': total or 0, 'complet': len(documents) >= (total or 0), 'resultats': documents}

    def _document_url(self, url):
        p = urlsplit(str(url or ''))
        if p.scheme != 'https' or (p.hostname or '') not in self.HOTES_DOCUMENTS or p.username or p.password or p.query or p.fragment:
            raise Stop('adresse_document_refusee')     # la clé ne part jamais vers un hôte non déclaré
        return 'https://%s%s' % (p.hostname, p.path)

    def cap_documents_telecharger(self, p):
        """Métadonnées puis contenu PDF (Document API) ; sonde : métadonnées seulement, aucun fichier lu."""
        if p.get('sonde'):
            liste = self.cap_documents_lister({'sonde': True})['documents']
            lien = next((d['metadonnees'] for d in liste if d['metadonnees']), '')
            if not lien:
                return {'metadonnees': [], 'resultats': []}
            meta = self.request('GET', '', url=self._document_url(lien))
            return {'metadonnees': [sorted((meta.get('resources') or {}).keys())], 'resultats': [1]}
        meta = self.request('GET', '', url=self._document_url(p.get('metadonnees')))
        if 'application/pdf' not in (meta.get('resources') or {}):
            raise Stop('format_document_indisponible')
        contenu = (meta.get('links') or {}).get('document') or ''
        raw = self.request('GET', '', url=self._document_url(contenu if contenu.endswith('/content') else contenu + '/content'), raw=True,
                           limit=MAX_DOCUMENT, accept='application/pdf')
        return {'fichier': raw, 'taille': len(raw), 'format': _format_document(raw)}


class SecEdgar(Adapter):
    """SEC EDGAR (États-Unis) : déposants couverts seulement (CIK), sans clé ; User-Agent avec le contact déclaré, exigé par la SEC.
    Le CIK n'est pas l'identifiant d'un registre d'État ; les documents gardent leur format d'origine (souvent HTML)."""
    provider = 'us_sec'
    HOTE_ARCHIVES = 'https://www.sec.gov/Archives/edgar/data/'

    def headers(self):
        contact = str(self.ctx.params.get('contact') or '').strip()
        if not contact:
            raise Stop('contact_user_agent_requis')
        return {'User-Agent': 'AxiorHub ' + contact[:200]}

    def identity(self):
        self.headers()
        return {'compte': 'service public sans clé (contact déclaré)'}

    def _soumissions(self, p):
        from .international56109 import requete_sec
        r = requete_sec(SONDE_CIK if p.get('sonde') else p.get('cik'))
        return self.request('GET', '', url=r['url'])

    def cap_societe_lire(self, p):
        out = self._soumissions(p)
        return {'societe': {'cik': str(out.get('cik') or ''), 'nom': out.get('name'), 'etat': out.get('stateOfIncorporation')}, 'resultats': [1]}

    def cap_documents_lister(self, p):
        out = self._soumissions(p)
        rec = ((out.get('filings') or {}).get('recent') or {})
        cik = str(int(str(out.get('cik') or p.get('cik') or SONDE_CIK)))
        docs = []
        colonnes = [list(rec.get(k) or []) for k in ('accessionNumber', 'primaryDocument', 'filingDate', 'form')]
        for acc, prim, date, forme in list(zip(*colonnes))[:200]:     # colonnes de longueurs inégales : seules les lignes complètes sont lues
            acc, prim = str(acc or ''), str(prim or '')
            if not re.fullmatch(r'[0-9-]{10,30}', acc) or not re.fullmatch(r'[\w.-]{1,200}', prim):
                continue
            docs.append({'reference': acc, 'date': str(date or '')[:10], 'type': str(forme or '')[:40], 'revision': acc,
                         'url': self.HOTE_ARCHIVES + cik + '/' + acc.replace('-', '') + '/' + prim, 'description': prim})
        return {'documents': docs, 'total': len(docs), 'complet': True, 'resultats': docs}

    def cap_documents_telecharger(self, p):
        if p.get('sonde'):
            return {'resultats': self.cap_documents_lister({'sonde': True})['documents'][:1]}
        url = str(p.get('url') or '')
        if not url.startswith(self.HOTE_ARCHIVES) or '..' in url or '?' in url:
            raise Stop('adresse_document_refusee')
        raw = self.request('GET', '', url=url, raw=True, limit=MAX_DOCUMENT, accept='text/html, application/pdf')
        return {'fichier': raw, 'taille': len(raw), 'format': _format_document(raw, ('application/pdf', 'text/html'))}


class OpenCorporates(Adapter):
    """OpenCorporates : identité et données de registre (couverture variable selon le pays) ; jamais un acte officiel."""
    provider = 'opencorporates'

    def headers(self):
        return {'X-API-TOKEN': self.ctx.secret('api_key')}

    def identity(self):
        self.request('GET', '/companies/search?' + urlencode({'q': 'ZORVAL', 'per_page': 1}))
        return {'compte': 'clé OpenCorporates reconnue'}

    def cap_societe_rechercher(self, p):
        q = 'ZORVAL' if p.get('sonde') else str(p.get('query') or '').strip()[:120]
        out = self.request('GET', '/companies/search?' + urlencode({'q': q, 'per_page': 5}))
        rows = ((out.get('results') or {}).get('companies') or [])
        return {'resultats': [{'numero': str((c.get('company') or {}).get('company_number') or ''), 'juridiction': (c.get('company') or {}).get('jurisdiction_code'),
                               'nom': (c.get('company') or {}).get('name')} for c in rows if isinstance(c, dict)][:5]}

    def cap_societe_lire(self, p):
        if p.get('sonde'):
            return self.cap_societe_rechercher({'sonde': True})
        jur, num = str(p.get('juridiction') or ''), str(p.get('numero') or '')
        if not re.fullmatch(r'[a-z]{2}(?:_[a-z]{2})?', jur) or not re.fullmatch(r'[A-Za-z0-9-]{1,40}', num):
            raise Stop('identite_societe_a_preciser')
        out = self.request('GET', '/companies/%s/%s' % (jur, quote(num, safe='')))
        c = (out.get('results') or {}).get('company') or {}
        return {'societe': {'numero': str(c.get('company_number') or num), 'nom': c.get('name'), 'juridiction': c.get('jurisdiction_code')}, 'resultats': [1]}


class CanLII(Adapter):
    """CanLII : MÉTADONNÉES de décisions et de textes (adresse et données de référence), jamais le texte intégral. La clé passe dans
    l'adresse (contrat de l'API) : elle est ajoutée en dernier et toute erreur est réduite à son code, sans adresse ni clé."""
    provider = 'ca_canlii'

    def _get(self, chemin):
        try:
            cle = self.ctx.secret('api_key')
        except Stop:
            cle = ''
        if not cle:   # 5.6.120 (lot QD, Q5) : sans clé du cabinet, aucun appel (liens seulement) ; refus lisible, rien ne part
            raise Stop('cle_canlii_absente')
        url = self.base + chemin + ('&' if '?' in chemin else '?') + urlencode({'api_key': cle})
        try:
            return self.request('GET', '', url=url)
        except Stop as ex:
            raise Stop(str(ex).split(':')[0]) from None   # ni l'adresse ni la clé ne remontent dans une erreur ou un journal

    def identity(self):
        self._get('/caseBrowse/fr/')
        return {'compte': 'clé CanLII reconnue'}

    def cap_decisions_metadonnees(self, p):
        if p.get('sonde'):
            out = self._get('/caseBrowse/fr/')
            return {'bases': [d.get('databaseId') for d in (out.get('caseDatabases') or []) if isinstance(d, dict)][:20], 'contenu': 'metadonnees_seulement'}
        from .international56109 import requete_canlii
        r = requete_canlii(p.get('base'), p.get('decision'), p.get('langue') or 'fr')
        out = self._get(r['url'][len(self.base):])
        return {'decision': {k: out.get(k) for k in ('databaseId', 'caseId', 'title', 'citation', 'decisionDate', 'url', 'language')},
                'contenu': 'metadonnees_seulement', 'resultats': [1]}

    def cap_textes_metadonnees(self, p):
        out = self._get('/legislationBrowse/fr/')
        return {'bases': [d.get('databaseId') for d in (out.get('legislationDatabases') or []) if isinstance(d, dict)][:20], 'contenu': 'metadonnees_seulement'}


class CourtListener(Adapter):
    """CourtListener : décisions des fonds couverts selon les droits du compte ; aucune récupération PACER payante (non proposée).

    5.6.117 (lot A, A5) : un « cluster » (l'affaire jugée, ses métadonnées) n'est pas une « opinion » (un texte). Les identifiants sont typés
    (``cluster:123``, ``opinion:456`` ; un nombre seul, ancienne forme rendue par la recherche, est un cluster). Lire un cluster passe par ses
    opinions (``sub_opinions``, adresses de l'API seulement) et choisit l'opinion principale (lead, combined, unanimous, plurality) ; un texte
    vide se dit « texte non disponible dans ce format », jamais une décision lue. La sonde de lecture lit vraiment une opinion."""
    provider = 'us_courtlistener'
    PRINCIPALES = ('020lead', '010combined', '015unamimous', '015unanimous', '025plurality')
    MAX_OPINIONS = 6

    def headers(self):
        return {'Authorization': 'Token ' + self.ctx.secret('api_key')}

    def identity(self):
        self.request('GET', '/search/?' + urlencode({'q': 'contract', 'type': 'o', 'page_size': 1}))
        return {'compte': 'jeton CourtListener reconnu'}

    def cap_decisions_rechercher(self, p):
        q = 'contract' if p.get('sonde') else str(p.get('query') or '').strip()[:200]
        out = self.request('GET', '/search/?' + urlencode({'q': q, 'type': 'o', 'page_size': 5}))
        from .sources_us56117 import decision_recherche   # 5.6.117 (lot D) : une seule normalisation pour les transports REST et MCP
        return {'resultats': [x for x in (decision_recherche(r, 'rest') for r in (out.get('results') or [])) if x][:5]}

    def _ident(self, p):
        """(nature, numéro) : ``cluster`` ou ``opinion`` ; un nombre seul est un cluster (forme rendue par la recherche jusqu'en 5.6.116)."""
        ident = str(p.get('id') or '').strip()
        m = re.fullmatch(r'(?:(cluster|opinion):)?([0-9]{1,12})', ident)
        if not m:
            raise Stop('reference_decision_invalide')
        return (m.group(1) or 'cluster'), m.group(2)

    def cap_decisions_metadonnees(self, p):
        if p.get('sonde'):
            return self.cap_decisions_rechercher({'sonde': True})
        nature, num = self._ident(p)
        if nature != 'cluster':
            raise Stop('reference_decision_invalide')
        out = self.request('GET', '/clusters/%s/' % num)
        return {'decision': {k: out.get(k) for k in ('id', 'case_name', 'date_filed', 'absolute_url')}, 'id': 'cluster:%s' % num, 'resultats': [1]}

    def _opinions_du_cluster(self, num):
        out = self.request('GET', '/clusters/%s/' % num)
        ids = []
        prefixe = self.base + '/opinions/'
        for url in out.get('sub_opinions') or []:
            m = re.fullmatch(re.escape(prefixe) + r'([0-9]{1,12})/?', str(url or ''))
            if m and m.group(1) not in ids:
                ids.append(m.group(1))
        return out, ids[:self.MAX_OPINIONS]

    def _lire_opinion(self, num, cluster=''):
        op = self.request('GET', '/opinions/%s/' % num)
        from .sources_us56117 import decision_opinion   # 5.6.117 (lot D) : une seule normalisation pour les transports REST et MCP
        return decision_opinion({k: op.get(k) for k in ('cluster_id', 'type', 'plain_text', 'absolute_url')} if isinstance(op, dict) else {}, 'rest',
                                numero=num, cluster=cluster)

    def cap_decisions_lire(self, p):
        if p.get('sonde'):           # sonde : une vraie lecture (recherche, cluster, puis opinion principale), pas une simple recherche
            trouves = self.cap_decisions_rechercher({'sonde': True})['resultats']
            if not trouves:
                return {'texte': '', 'etat': 'texte_non_disponible', 'message': 'Aucune décision trouvée pour la sonde.', 'resultats': []}
            p = {'id': trouves[0]['id']}
        nature, num = self._ident(p)
        if nature == 'opinion':
            return self._lire_opinion(num)
        _, ids = self._opinions_du_cluster(num)
        if not ids:
            return {'id': 'cluster:%s' % num, 'cluster': 'cluster:%s' % num, 'texte': '', 'etat': 'texte_non_disponible',
                    'message': 'Texte non disponible dans ce format.', 'resultats': []}
        lues = []
        for oid in ids:
            lue = self._lire_opinion(oid, 'cluster:%s' % num)
            if lue['type'] in self.PRINCIPALES and lue['etat'] == 'lu':
                return lue
            lues.append(lue)
        principale = next((x for x in lues if x['type'] in self.PRINCIPALES), None) or next((x for x in lues if x['etat'] == 'lu'), None) or lues[0]
        return principale


class PappersInternational(Adapter):
    """Pappers International : routes, pays et produits selon l'offre du compte, différents de Pappers France ; adaptateur à qualifier sur
    un compte réel avant tout usage (aucune route supposée)."""
    provider = 'pappers_international'

    def identity(self):
        raise Stop('adaptateur_a_qualifier')

    def call(self, capability, params):
        raise Stop('adaptateur_a_qualifier')


ADAPTERS = {'ar24': AR24, 'youtrust': Youtrust, 'legifrance_piste': Legifrance, 'judilibre_piste': Judilibre, 'pappers_justice': PappersJustice,
            'pennylane': Pennylane, 'docusign': DocuSign, 'superpdp': SuperPDP, 'b2brouter': B2Brouter, 'gocardless': GoCardless,
            'chorus_pro': ChorusPro, 'maileva': Maileva, 'microsoft_graph': MicrosoftGraph, 'google_workspace': GoogleWorkspace, 'axonaut': Axonaut,
            'recherche_entreprises': RechercheEntreprises, 'inpi_rne': InpiRne, 'eurlex_cellar': EurLexCellar,
            'uk_companies_house': CompaniesHouse, 'us_sec': SecEdgar, 'opencorporates': OpenCorporates, 'ca_canlii': CanLII,
            'us_courtlistener': CourtListener, 'pappers_international': PappersInternational}
