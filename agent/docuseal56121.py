"""5.6.121 (lot SG, SG1) : connecteur DocuSeal (AGPL-3.0, auto-hébergé sur le serveur du cabinet) pour les signatures courantes.

DocuSeal devient un prestataire de plus du circuit commun (``signature56117`` et ``connexions5652`` : préparer → récapitulatif relu → valider
→ envoyer → suivre → récupérer le signé et la preuve), avec sa fiche dans Paramètres › Connexions (famille « Signer et envoyer »).

API publique de DocuSeal relevée le 2026-12-12 (https://www.docuseal.com/docs/api ; instance auto-hébergée : ``<adresse>/api``, en-tête
``X-Auth-Token``) :
- **modèle** : ``POST /templates/pdf`` (``name``, ``external_id``, ``documents`` [{``name``, ``file`` en base64, ``fields`` [{``name``,
  ``type`` = ``signature``, ``role``, ``required``, ``areas`` [{``x``, ``y``, ``w``, ``h``, ``page``}]}]}]) → ``id`` du modèle ;
- **envoi** : ``POST /submissions`` (``template_id``, ``send_email``, ``order`` = ``preserved`` ou ``random``, ``expire_at``, ``message``
  {``subject``, ``body``}, ``submitters`` [{``role``, ``email``, ``name``, ``external_id``, ``require_email_2fa`` = vrai}]) → liste des
  signataires portant ``submission_id`` ;
- **suivi** : ``GET /submissions/{id}`` (``status``, ``submitters`` [{``status``, ``completed_at``, ``opened_at``…}], ``submission_events``,
  ``audit_log_url``) ;
- **récupération** : ``GET /submissions/{id}/documents`` (``documents`` [{``name``, ``url``}]) ; fichiers et journal d'audit téléchargés
  SEULEMENT depuis l'adresse de l'instance réglée (ou son adresse publique déclarée) : une autre adresse est refusée.

**Identification des signataires** par code à usage unique envoyé à leur adresse électronique (``require_email_2fa``), toujours demandé.
**Niveau affiché : « signature électronique simple »** : DocuSeal scelle le document avec le certificat de l'instance, pas avec un
certificat propre à chaque signataire ; les critères de la signature avancée (règlement eIDAS, art. 26 : liée au signataire de manière
univoque, permettant de l'identifier, créée avec des données sous son contrôle exclusif, liée aux données signées de sorte que toute
modification soit détectable) ne sont pas réunis par défaut. Jamais « qualifiée ».

À qualifier sur l'instance du cabinet (aucun appel réel pendant le développement ; faux DocuSeal local dans les essais) : unité des
coordonnées ``areas`` (fractions de la page supposées, ``UNITE_AREAS``), forme exacte de la réponse de création, champs du journal
d'événements.
"""
import base64
from datetime import datetime, timezone
import ipaddress
import json
import re
from urllib.parse import quote, urlsplit

from .adaptateurs5652 import Adapter
from .common import Stop

PROVIDER = 'docuseal'
SIMPLE = 'signature électronique simple'
UNITE_AREAS = 'fractions'          # à qualifier : fractions de la page (0 à 1), origine en haut à gauche
EXPLICATION_NIVEAU = ('Signature électronique simple : DocuSeal scelle le document avec le certificat du serveur du cabinet, pas avec un certificat '
                      'propre à chaque signataire ; les quatre critères de la signature avancée (eIDAS, art. 26) ne sont donc pas réunis. Les '
                      'signataires sont identifiés par un code à usage unique envoyé à leur adresse électronique. Jamais « qualifiée » : pour un acte à '
                      'fort enjeu, choisissez un prestataire qualifié.')
# 5.6.121 (lot QC) : formulation neutre hors du droit français (le règlement eIDAS, texte de l'Union, n'est présenté comme le cadre que pour
# le droit français).
EXPLICATION_NIVEAU_NEUTRE = ('Signature électronique simple : DocuSeal scelle le document avec le certificat du serveur du cabinet, pas avec un certificat '
                         'propre à chaque signataire. Les signataires sont identifiés par un code à usage unique envoyé à leur adresse électronique ; '
                         'le journal d’audit et l’empreinte du document servent à montrer son intégrité et le lien avec la signature. Pour un acte à '
                         'fort enjeu, choisissez un prestataire qui offre une identification renforcée.')


def explication_niveau(droit='FR'):
    """Explication du niveau de DocuSeal : référence eIDAS pour le droit français seulement ; formulation neutre pour tout autre droit."""
    return EXPLICATION_NIVEAU if droit == 'FR' else EXPLICATION_NIVEAU_NEUTRE


F = lambda name, label, secret=False, required=True, help='': {'name': name, 'label': label, 'secret': secret, 'required': required, 'help': help}
CAPS = {'signature.prepare': ('Préparer une signature', 'lecture', None), 'signature.send_approved': ('Envoyer pour signature (validée)', 'ecriture', 'envoyer'),
        'signature.status': ('Suivre la signature', 'lecture', None), 'signature.signed_document': ('Récupérer le signé et le journal d’audit', 'lecture', None)}
SPEC = {
    'label': 'DocuSeal (auto-hébergé)', 'family': 'signer_envoyer', 'sans_bac_a_sable': True,
    'auth': 'Clé d’API de DocuSeal (en-tête X-Auth-Token), gardée dans le coffre du serveur',
    'access': 'https://www.docuseal.com/docs/api', 'access_label': 'Où trouver la clé d’API (DocuSeal › Réglages › API)',
    'docs': 'https://www.docuseal.com/docs/api', 'docs_label': 'Documentation de l’API',
    'fields': [F('adresse', 'Adresse de l’instance (http://127.0.0.1:<port> sur le serveur, ou https://… du mandataire du cabinet)'),
               F('adresse_publique', 'Adresse publique des liens de signature (facultatif : https://… publiée par le mandataire)', required=False),
               F('jeton', 'Clé d’API', True)],
    'caps': dict(CAPS),
    'usage': 'Signatures courantes (lettres de mission, conventions d’honoraires, accusés) sur l’instance DocuSeal du cabinet ; signataires identifiés par code.',
    'note': 'Niveau : signature électronique simple (jamais qualifiée). Aucun appel réel n’a été fait pendant le développement : premier envoi à qualifier.'}
MESSAGES = {
    'adresse_docuseal_invalide': 'Adresse DocuSeal invalide : https://… (http seulement vers l’instance installée sur ce serveur, 127.0.0.1).',
    'docuseal_jamais_qualifiee': 'DocuSeal ne propose pas la signature qualifiée : choisissez un prestataire qualifié (Yousign, DocuSign, Certificat24).',
    'docuseal_adresse_fichier_refusee': 'DocuSeal a donné une adresse de fichier hors de l’instance réglée : rien n’a été téléchargé.',
}
ETATS = {'completed': 'completed', 'declined': 'declined', 'expired': 'expired', 'archived': 'archived', 'pending': 'pending'}


def _boucle(hote):
    try:
        return hote == 'localhost' or ipaddress.ip_address(hote or '').is_loopback
    except ValueError:
        return False


def adresse(valeur, publique=False):
    """Origine sans chemin ni paramètre ; https, ou http vers la boucle locale (instance installée sur ce serveur)."""
    v = str(valeur or '').strip().rstrip('/')
    p = urlsplit(v)
    if p.scheme not in ('https', 'http') or not p.hostname or p.query or p.fragment or p.username or p.password or p.path not in ('', '/') \
            or (p.scheme == 'http' and (publique or not _boucle(p.hostname))):
        raise Stop('adresse_docuseal_invalide')
    return '%s://%s' % (p.scheme, p.netloc)


def _origine(url):
    p = urlsplit(str(url or ''))
    return (p.scheme, p.netloc)


class DocuSeal(Adapter):
    provider = PROVIDER
    version = '56121-1'

    @property
    def racine(self):
        return adresse(self.ctx.params.get('adresse'))

    @property
    def base(self):
        return self.racine + '/api'

    def origines_admises(self):
        out = {_origine(self.racine)}
        if self.ctx.params.get('adresse_publique'):
            out.add(_origine(adresse(self.ctx.params['adresse_publique'], publique=True)))
        return out

    def headers(self):
        return {'X-Auth-Token': self.ctx.secret('jeton')}

    def identity(self):
        out = self.request('GET', '/templates?limit=1')
        n = len(out.get('data') or []) if isinstance(out, dict) else (len(out) if isinstance(out, list) else 0)
        return {'compte': 'clé d’API DocuSeal reconnue', 'instance': urlsplit(self.racine).netloc, 'modeles_visibles': n}

    def cap_signature_send_approved(self, p):
        step = p.get('_step') or (lambda *a, **k: None)
        if str(p.get('niveau_demande') or 'simple') not in ('simple', ''):
            raise Stop('docuseal_jamais_qualifiee')
        docs = p.get('documents') or []
        if not docs:
            raise Stop('aucun_fichier')
        signers = p.get('signers') or []
        roles = ['Signataire %d' % (i + 1) for i in range(len(signers))]
        documents = []
        for j, d in enumerate(docs):
            champs = []
            for i in range(len(signers)):
                zones = [{'x': round(float(c['fx']), 4), 'y': round(float(c['fy']), 4), 'w': round(float(c['fl']), 4), 'h': round(float(c['fh']), 4),
                          'page': int(c['page'])} for c in d.get('champs') or [] if int(c.get('signataire', -1)) == i]
                if zones:
                    champs.append({'name': 'Signature %d' % (i + 1), 'type': 'signature', 'role': roles[i], 'required': True, 'areas': zones})
            documents.append({'name': str(d['nom'])[:150], 'file': base64.b64encode(d['contenu']).decode('ascii'), 'fields': champs})
        modele = self.request('POST', '/templates/pdf', {'name': str(p.get('title') or '')[:200], 'external_id': str(p.get('reference') or '')[:120],
                                                         'documents': documents})
        tid = modele.get('id') if isinstance(modele, dict) else None
        if not isinstance(tid, int) and not (isinstance(tid, str) and tid.isdigit()):
            raise Stop('reponse_fournisseur_invalide')
        step('creation', str(tid))
        corps = {'template_id': int(tid), 'send_email': True, 'order': 'preserved' if p.get('ordre_impose') and len(signers) > 1 else 'random',
                 'submitters': [{'role': roles[i], 'email': s['email'], 'name': ('%s %s' % (s.get('first_name', ''), s.get('last_name', ''))).strip(' -'),
                                 'external_id': '%s-%d' % (str(p.get('reference') or '')[:100], i + 1), 'require_email_2fa': True}
                                for i, s in enumerate(signers)]}
        if p.get('expiration'):
            corps['expire_at'] = str(p['expiration'])[:10] + 'T23:59:59Z'
        if p.get('title') or p.get('message'):
            corps['message'] = {'subject': str(p.get('title') or 'Document à signer')[:200], 'body': (str(p.get('message') or '') + '\n\n{{submitter.link}}').strip()[:2000]}
        out = self.request('POST', '/submissions', corps)
        liste = out if isinstance(out, list) else (out.get('submitters') or []) if isinstance(out, dict) else []
        ref = next((str(x.get('submission_id')) for x in liste if isinstance(x, dict) and str(x.get('submission_id') or '').isdigit()), '')
        if not ref:
            raise Stop('reponse_fournisseur_invalide')
        step('activation', ref)
        return {'remote_ref': ref, 'etat': 'pending', 'documents_distants': [str(tid)]}

    def _soumission(self, ref):
        if not re.fullmatch(r'\d{1,18}', str(ref or '')):
            raise Stop('reference_invalide')
        out = self.request('GET', '/submissions/' + quote(str(ref)))
        if not isinstance(out, dict):
            raise Stop('reponse_fournisseur_invalide')
        return out

    def cap_signature_status(self, p):
        out = self._soumission(p['remote_ref'])
        statut = str(out.get('status') or '').lower()
        dest = [{'nom': str(s.get('name') or '')[:120], 'courriel': str(s.get('email') or '')[:160], 'etat': str(s.get('status') or ''),
                 'ouvert_le': str(s.get('opened_at') or ''), 'signe_le': str(s.get('completed_at') or ''), 'refuse_le': str(s.get('declined_at') or '')}
                for s in out.get('submitters') or [] if isinstance(s, dict)]
        etat = ETATS.get(statut, 'inconnu')
        if etat == 'pending' and any(d['signe_le'] for d in dest):
            etat = 'partiel'
        return {'etat': etat, 'signataires': dest, 'termine_le': str(out.get('completed_at') or ''), 'audit': str(out.get('audit_log_url') or ''),
                'evenements': [{'type': str(x.get('event_type') or '')[:60], 'le': str(x.get('event_timestamp') or '')[:40], 'signataire': x.get('submitter_id'),
                                'donnees': {k: str(v)[:200] for k, v in (x.get('data') or {}).items()} if isinstance(x.get('data'), dict) else {}}
                               for x in (out.get('submission_events') or [])[:500] if isinstance(x, dict)]}

    def _telecharger(self, url):
        if _origine(url) not in self.origines_admises():
            raise Stop('docuseal_adresse_fichier_refusee')
        return self.ctx.http(url).request('GET', url, None, {'Accept': 'application/pdf', **self.headers()}, 50_000_000)

    def cap_signature_signed_document(self, p):
        st = self.cap_signature_status(p)
        if st['etat'] != 'completed':
            raise Stop('signature_non_terminee')
        out = self.request('GET', '/submissions/%s/documents' % quote(str(p['remote_ref'])))
        docs = (out.get('documents') or []) if isinstance(out, dict) else []
        fichiers = {}
        for j, d in enumerate(docs):
            pdf = self._telecharger(str((d or {}).get('url') or ''))
            if not pdf.startswith(b'%PDF'):
                raise Stop('reponse_fournisseur_invalide')
            fichiers['%d/document_signe.pdf' % j] = pdf
        if not fichiers:
            raise Stop('reponse_fournisseur_invalide')
        if st['audit']:
            audit = self._telecharger(st['audit'])
            if audit.startswith(b'%PDF'):
                fichiers['preuve.pdf'] = audit
        fichiers['releve.json'] = json.dumps({'prestataire': 'DocuSeal', 'soumission': p['remote_ref'], 'etat': 'completed', 'niveau': SIMPLE,
                                              'identification': 'code à usage unique envoyé à l’adresse électronique (require_email_2fa)',
                                              'termine_le': st['termine_le'], 'signataires': st['signataires'], 'evenements': st['evenements'],
                                              'releve_le': datetime.now(timezone.utc).isoformat(timespec='seconds')}, ensure_ascii=False, indent=2).encode('utf-8')
        return {'etat': 'completed', 'fichiers': fichiers}

    def find_by_reference(self, reference):
        out = self.request('GET', '/submissions?limit=50')
        for x in (out.get('data') or []) if isinstance(out, dict) else []:
            for s in x.get('submitters') or []:
                if isinstance(s, dict) and str(s.get('external_id') or '').startswith(str(reference) + '-') and str(x.get('id') or '').isdigit():
                    return str(x['id'])
        return ''


def carte_html(desk):
    from html import escape as e
    return ('<p class="cx52-note">%s</p><p class="cx52-note">Installer DocuSeal sur le serveur : Paramètres › Connexions, section « DocuSeal sur ce '
            'serveur ». Signer avec DocuSeal : page « Signature électronique ».</p>') % e(explication_niveau(_droit_cabinet(desk)))


def _droit_cabinet(desk):
    from .vocabulaire_qc56120 import droit_retenu
    return droit_retenu(desk)
