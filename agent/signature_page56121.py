"""5.6.121 (lot SG) : page unique « Signature électronique » — solution hybride décidée par l'avocat le 2026-12-12.

Une seule page (Toutes les fonctions, et lien depuis la fiche du dossier : ``/signature-electronique?dossier=<id>``) : document(s) du dossier,
voie et niveau, « Voir ce qui part », puis signataires et emplacement dans la fenêtre commune de signature (``signature56117``), suivi, preuve.

Voies :
- **DocuSeal** (SG1) : instance du serveur du cabinet (``docuseal56121``), signature électronique simple ; non proposée sur un poste
  Windows ou macOS (l'écran dit pourquoi) ;
- **prestataire qualifié** (SG3) : Yousign, DocuSign, Certificat24 — niveau choisi par l'avocat parmi ceux du prestataire, affiché sur la
  fiche et dans la preuve ;
- **acte d'avocat électronique** (SG4, ``eacte56121``) : plateforme de la profession, navigateur supervisé, session de l'avocat, envoi
  cliqué par l'avocat lui-même ;
- **SignaturePDF** (lien, ``signaturepdf56108``).

Règles : rien n'est envoyé en signature sans geste explicite (« Valider et envoyer » de la fenêtre commune, relecture cochée ; e-acte : clic
de l'avocat sur la plateforme) ; « Voir ce qui part » avant tout envoi externe (``apercu`` : destination, documents et empreintes,
signataires, niveau, verdict de ``data_policy5689`` — sans réseau, sans journal de décision) ; ``data_policy5689.exiger`` à chaque sortie
(préparation de la demande, horodatage, e-acte). Preuve (SG2, SG5) : « Constituer la preuve », « Horodater », « Vérifier », « Exporter ».
"""
import base64
import binascii
from html import escape as e
import json
from pathlib import PurePosixPath
from urllib.parse import quote, urlsplit

from .common import Stop, load_matters, matter_display

PAGE = '/signature-electronique'
PREFIXE = 'm56121/signature/'
ROLES = ('administrateur', 'avocat', 'assistant')
LECTURES = ('etat', 'coffre', 'coffre/archive', 'eacte')
ECRITURES = ('apercu', 'preuve/constituer', 'preuve/horodater', 'preuve/verifier', 'preuve/accuse', 'horodatage/regler', 'horodatage/tester',
             'eacte/preparer', 'eacte/apercu', 'eacte/etape', 'eacte/reprendre', 'eacte/arreter', 'eacte/envoye', 'actualiser',
             'admin/docuseal/demander', 'admin/docuseal/annuler', 'admin/docuseal/relier', 'admin/docuseal/etat',
             'ebarreau/rattacher', 'ebarreau/ecarter', 'ebarreau/expediteurs')
VOIES = {'docuseal': 'DocuSeal (serveur du cabinet)', 'prestataire': 'Prestataire qualifié (Yousign, DocuSign, Certificat24)',
         'eacte': 'Acte d’avocat électronique (plateforme de la profession)', 'signaturepdf': 'SignaturePDF (lien de signature)'}
QUALIFIES = ('youtrust', 'docusign', 'certificat24')
MESSAGES = {
    'route_inconnue': 'Action inconnue.', 'role_insuffisant': 'Votre rôle ne permet pas cette action.', 'introuvable': 'Élément introuvable.',
    'voie_inconnue': 'Choisissez une voie de signature.', 'voie_indisponible': 'Cette voie n’est pas disponible ici (voir la raison affichée).',
    'aucun_fichier': 'Choisissez au moins un PDF.', 'accuse_invalide': 'Accusé illisible : choisissez le fichier remis par la plateforme.',
    'docuseal_poste': 'DocuSeal n’est pas proposé sur un poste Windows ou macOS : il s’installe sur le serveur Linux du cabinet, que les signataires '
                      'doivent pouvoir joindre. Les autres voies restent disponibles.',
    'docuseal_absent': 'DocuSeal n’est pas installé ou pas relié : administrateur, Paramètres › Connexions › « DocuSeal sur ce serveur ».',
    'qualifie_absent': 'Aucun prestataire qualifié connecté et testé (Yousign, DocuSign, Certificat24) : Paramètres › Connexions.',
    'signaturepdf_absent': 'SignaturePDF n’est pas réglé et testé : Paramètres › Connexions › « SignaturePDF ».',
    'procedure_francaise_seulement': 'Procédure propre au droit français (acte d’avocat électronique, e-Barreau) : elle n’est pas proposée pour un '
                                     'dossier ou un cabinet d’un autre droit.',
}
# 5.6.121 (lot QC) : cadre de la signature électronique pour le droit québécois et canadien (fédéral) — textes relus le 2026-12-12 sur
# LégisQuébec (C-1.1, art. 39) et sur laws-lois.justice.gc.ca (P-8.6, partie 2, art. 43). Mention neutre : rien n'est déduit pour un acte.
LIBELLE_QC = 'Droit québécois et canadien (fédéral)'
LCCJTI_LIEN = 'https://www.legisquebec.gouv.qc.ca/fr/document/lc/C-1.1'
LPRPDE_LIEN = 'https://laws-lois.justice.gc.ca/fra/lois/P-8.6/'
CADRE_QC = ('Québec : Loi concernant le cadre juridique des technologies de l’information (RLRQ, c. C-1.1). Selon son article 39, la signature '
            'apposée à un document technologique est opposable à la personne lorsque l’intégrité du document est assurée et que le lien entre '
            'la signature et le document est maintenu depuis la signature.')
CADRE_FEDERAL = ('Fédéral : partie 2 (« Documents électroniques ») de la Loi sur la protection des renseignements personnels et les documents '
                 'électroniques (L.C. 2000, ch. 5) ; son article 43 ne vise que les exigences de signature des textes fédéraux inscrits à ses '
                 'annexes 2 ou 3.')
CADRE_NOTE = 'Le choix du procédé et sa preuve restent à apprécier par l’avocat.'
STATUTS = {'introuvable': '404 Not Found', 'role_insuffisant': '403 Forbidden', 'version_en_conflit': '409 Conflict', 'controle_acces_indisponible': '503 Service Unavailable',
           'stockage_injoignable': '503 Service Unavailable', 'demande_en_cours': '409 Conflict', 'recapitulatif_perime': '409 Conflict', 'coffre_altere': '409 Conflict'}


def message(code):
    code = str(code).split(':')[0]
    if code in MESSAGES:
        return MESSAGES[code]
    import importlib
    for nom in ('eacte56121', 'ebarreau56121', 'coffre_preuve56121', 'horodatage56121', 'docuseal_serveur56121', 'docuseal56121', 'signature56117'):
        mod = importlib.import_module('.' + nom, __package__)
        if code in getattr(mod, 'MESSAGES', {}):
            return mod.MESSAGES[code]
    from . import signature56117 as S
    return S.message(code)


def _poste():
    try:
        from .chatgpt5697 import est_poste
        return est_poste()
    except Exception:   # noqa: BLE001
        return False


def _acteur(acteur):
    if isinstance(acteur, (tuple, list)) and len(acteur) == 2 and str(acteur[0] or '').strip() and acteur[1] in ROLES:
        return str(acteur[0]).strip()[:200], str(acteur[1])
    raise Stop('role_insuffisant')


def droit_de(desk, dossier=''):
    """Droit retenu pour l'écran (celui du dossier choisi, sinon celui du cabinet) ; jamais d'exception."""
    from .vocabulaire_qc56120 import droit_retenu
    return droit_retenu(desk, dossier)


def francais(desk, dossier=''):
    """Vrai seulement pour le droit français : l'acte d'avocat électronique et e-Barreau ne sont proposés qu'à ce droit."""
    return droit_de(desk, dossier) == 'FR'


def exiger_francais(desk, dossier=''):
    if not francais(desk, dossier):
        raise Stop('procedure_francaise_seulement')


def cadre_html(desk, dossier=''):
    """Mention neutre du cadre légal de la signature électronique pour le droit québécois et canadien ; rien pour les autres droits."""
    if droit_de(desk, dossier) != 'CA-QC':
        return ''
    return ('<section class="ax-card sg121-carte" id="sg121-cadre" data-sg121-cadre="CA-QC"><h2>Cadre légal — %s</h2><ul class="sg121-cadre">'
            '<li>%s <a href="%s" target="_blank" rel="noopener noreferrer">LégisQuébec</a></li><li>%s <a href="%s" target="_blank" '
            'rel="noopener noreferrer">Lois du Canada</a></li></ul><p class="sg121-note">%s</p></section>') % (
        e(LIBELLE_QC), e(CADRE_QC), e(LCCJTI_LIEN, quote=True), e(CADRE_FEDERAL), e(LPRPDE_LIEN, quote=True), e(CADRE_NOTE))


def _admin(desk, acteur):
    if acteur[1] != 'administrateur':
        raise Stop('role_insuffisant')


# ================================================================================================ voies
def voies(desk, owner, role, config=None, dossier=''):
    """Voies proposées, avec leur disponibilité, leur raison et les niveaux offerts. Aucun réseau, aucune écriture. L'acte d'avocat électronique
    (procédure française) n'est proposé que si le droit retenu (dossier, sinon cabinet) est le droit français ; la raison de DocuSeal ne
    présente eIDAS comme cadre que pour ce droit."""
    droit = droit_de(desk, dossier)
    from . import eacte56121 as EA, signature56117 as S
    offres = {p['id']: p for p in S.prestataires(desk, owner, role)}
    poste = str((config or desk.c).get('docuseal56121_installation') or '') == 'poste' or (not (config or desk.c).get('docuseal56121_installation') and _poste())
    out = []
    if poste:
        out.append({'id': 'docuseal', 'libelle': VOIES['docuseal'], 'disponible': False, 'raison': MESSAGES['docuseal_poste'], 'prestataires': []})
    elif 'docuseal' in offres:
        from .docuseal56121 import explication_niveau
        out.append({'id': 'docuseal', 'libelle': VOIES['docuseal'], 'disponible': True, 'raison': explication_niveau(droit),
                    'prestataires': [{'id': 'docuseal', 'libelle': S.LIBELLES['docuseal'], 'niveaux': ['simple']}]})
    else:
        out.append({'id': 'docuseal', 'libelle': VOIES['docuseal'], 'disponible': False, 'raison': MESSAGES['docuseal_absent'], 'prestataires': []})
    q = [{'id': p, 'libelle': S.LIBELLES[p], 'niveaux': offres[p].get('niveaux') or ['simple']} for p in QUALIFIES if p in offres]
    out.append({'id': 'prestataire', 'libelle': VOIES['prestataire'], 'disponible': bool(q), 'prestataires': q,
                'raison': ('Niveau choisi par vous parmi ceux du prestataire ; « avancée » et « qualifiée » doivent être activées par le prestataire sur '
                           'le compte du cabinet.') if q else MESSAGES['qualifie_absent']})
    ok = EA.disponible()
    if droit == 'FR':
        out.append({'id': 'eacte', 'libelle': VOIES['eacte'], 'disponible': ok, 'prestataires': [],
                    'raison': ('Navigateur supervisé, dans VOTRE session : AxiorHub crée les signataires et importe les documents, puis vous propose '
                               'l’envoi ; il ne clique jamais sur l’envoi et ne saisit aucun identifiant ni code. Parcours à qualifier sur la vraie plateforme.')
                    if ok else EA.MESSAGES['navigateur_poste_seulement']})
    sp = 'signaturepdf' in offres
    out.append({'id': 'signaturepdf', 'libelle': VOIES['signaturepdf'], 'disponible': sp,
                'prestataires': [{'id': 'signaturepdf', 'libelle': S.LIBELLES['signaturepdf'], 'niveaux': ['simple']}] if sp else [],
                'raison': 'Un lien par PDF, que vous adressez vous-même ; signature électronique simple.' if sp else MESSAGES['signaturepdf_absent']})
    return out


def _destination(desk, prestataire):
    from . import connexions5652 as cx, signature56117 as S
    if prestataire == 'signaturepdf':
        from . import signaturepdf56108 as sp
        return urlsplit(sp.reglages(desk)['adresse']).hostname or ''
    try:
        row = next((r for r in cx._connections_for(desk, 'signature.send_approved', '') if r['provider'] == prestataire), None)
    except Exception:   # noqa: BLE001
        row = None
    params = json.loads(row['params_json'] or '{}') if row is not None else {}
    if prestataire == 'docuseal':
        return 'serveur du cabinet (%s)%s' % (urlsplit(params.get('adresse') or '').netloc, (' ; liens publiés sur ' + urlsplit(params['adresse_publique']).netloc)
                                               if params.get('adresse_publique') else '')
    if prestataire == 'certificat24':
        return urlsplit(str((desk.c.get('nextcloud') or {}).get('url') or '')).netloc + ' (Nextcloud du cabinet, Certificate24)'
    try:
        from .adaptateurs5652 import url_of
        return urlsplit(url_of(prestataire, row['environment'] if row is not None else 'production')).netloc
    except Exception:   # noqa: BLE001
        return S.LIBELLES.get(prestataire, prestataire)


def apercu(desk, auth, acteur, data):
    """« Voir ce qui part » : destination, documents (empreintes), niveau et verdict de la politique des données ; aucun réseau."""
    from . import data_policy5689 as dp, signature56117 as S
    from .confidentiel5664 import is_confidential
    acteur = _acteur(acteur)
    voie = str(data.get('voie') or '')
    if voie not in VOIES:
        raise Stop('voie_inconnue')
    if voie == 'eacte':
        exiger_francais(desk, data.get('dossier'))
    v = next((x for x in voies(desk, *acteur, dossier=data.get('dossier') or '') if x['id'] == voie), None)
    if v is None:
        raise Stop('procedure_francaise_seulement')
    if not v['disponible']:
        raise Stop('voie_indisponible')
    fichiers = [f for f in (data.get('fichiers') or []) if isinstance(f, dict)]
    if not fichiers:
        raise Stop('aucun_fichier')
    docs = []
    for f in fichiers[:S.MAX_FICHIERS]:
        s, ch = S._ouvrir(desk, auth, acteur, f.get('source'), f.get('chemin'))
        octets = S._lire(s, ch)
        docs.append({'nom': PurePosixPath(ch).name, 'taille': len(octets), 'sha256': S._sha(octets), 'source': s.ident, 'chemin': ch})
    mid, _m = S._dossier(desk, acteur, data.get('dossier'), [(x['source'], x['chemin']) for x in docs])
    if voie == 'eacte':
        from . import eacte56121 as EA
        exiger_francais(desk, mid)
        prestataire, destination, niveau = 'e_acte_avocat', urlsplit(EA.adresse_plateforme()).hostname or '', EA.NIVEAU
    else:
        prestataire = str(data.get('prestataire') or (v['prestataires'][0]['id'] if v['prestataires'] else ''))
        offre = next((p for p in v['prestataires'] if p['id'] == prestataire), None)
        if offre is None:
            raise Stop('prestataire_indisponible')
        code, niveau = S.niveau_demande(prestataire, data.get('niveau') or '', '')
        destination = _destination(desk, prestataire)
    motifs = []
    if any(is_confidential(x['nom']) for x in docs):
        motifs.append('correspondance_confidentielle')
    decision = dp.evaluer(desk.c, 'signature_lien', prestataire, finalite='document_tiers', dossiers=(mid,) if mid else (), labels=('dossier', 'documents'),
                          acteur=acteur[0], role=acteur[1], local=False, journal=False)
    motifs += [str(m).split(':')[0] for m in decision['denial_reasons']]
    return {'voie': voie, 'voie_libelle': VOIES[voie], 'prestataire': prestataire, 'destination': destination, 'niveau': niveau,
            'documents': [{k: x[k] for k in ('nom', 'taille', 'sha256')} for x in docs], 'dossier': mid,
            'part': ['le contenu complet de chaque document ci-dessus', 'le nom, le prénom et l’adresse électronique de chaque signataire (et le téléphone '
                     'pour un code par SMS)', 'l’objet et le message de la demande'],
            'ne_part_pas': ['les autres pièces et notes du dossier', 'vos identifiants (gardés au coffre du serveur ou saisis par vous seul)',
                            'pour l’horodatage : seule l’empreinte SHA-256 de chaque fichier part, jamais le document'],
            'autorise': not motifs, 'motifs': [message(m) for m in motifs]}


# ================================================================================================ écran
def _dossiers(desk, owner, role):
    from . import signature56117 as S
    try:
        return S._visibles(desk, owner, role)
    except Stop:
        return []


def _pdfs(desk, auth, acteur, m):
    """PDF du dossier : registre des documents (``modele5651``), sinon lecture du répertoire du dossier (droits relus, lecture seule)."""
    from . import modele5651
    try:
        out = [{'path': d['path'], 'name': d['name']} for d in modele5651.documents(desk, str(m.get('id'))) if str(d.get('path') or '').lower().endswith('.pdf')]
    except Exception:   # noqa: BLE001
        out = []
    if out:
        return out[:300]
    from . import fichiers56103 as FI
    from .common import clean_path
    vus = []
    for racine in [m.get('path')] + list(m.get('paths') or []):
        if not racine:
            continue
        try:
            liste = FI.lister(desk, auth, acteur, 'nextcloud', clean_path(racine))
        except Exception:   # noqa: BLE001 — stockage injoignable ou dossier réservé : liste vide
            continue
        vus += [{'path': x['chemin'], 'name': x['nom']} for x in liste['entrees'] if not x['dossier'] and x['nom'].lower().endswith('.pdf')]
    return vus[:300]


def _suivi_html(desk, owner, role, mid):
    from . import coffre_preuve56121 as C, signature56117 as S
    try:
        demandes = S.demandes(desk, (owner, role), 40)
    except Stop:
        demandes = []
    lignes = []
    for d in demandes:
        row = S._demande(desk, (owner, role), d['demande'])
        if mid and row['dossier'] != mid:
            continue
        signes = [f for f in d['fichiers'] if f['signe']]
        coffre = C.de_origine(desk, 'signature56117', d['demande'])
        action = ''
        if coffre:
            action = '<a class="ax-btn ghost" href="#sg121-coffre-%s">Voir la preuve</a>' % e(coffre, quote=True)
        elif signes:
            action = ('<button type="button" class="ax-btn" data-sg121-action="preuve/constituer" data-demande="%s">Constituer la preuve</button>'
                      % e(d['demande'], quote=True))
        if d['etat'] in ('envoyee', 'partielle'):
            action += ('<button type="button" class="ax-btn ghost" data-sg121-action="actualiser" data-demande="%s">Actualiser le suivi</button>'
                       % e(d['demande'], quote=True))
        etats = ', '.join(sorted({f['etat_libelle'] for f in d['fichiers']}))
        lignes.append('<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td class="sg121-actions">%s</td></tr>' % (
            e(d['titre'] or '—'), e(d['prestataire_libelle']), e(d['niveau']), e(etats), action))
    if not lignes:
        return '<p class="sg121-vide">Aucune demande de signature pour l’instant.</p>'
    return ('<div class="table"><table class="vf-table sg121-suivi"><thead><tr><th scope="col">Objet</th><th scope="col">Voie</th><th scope="col">Niveau</th>'
            '<th scope="col">État</th><th scope="col">Actions</th></tr></thead><tbody>%s</tbody></table></div>') % ''.join(lignes)


def _eactes_html(desk, owner, role, mid):
    from . import eacte56121 as EA
    if role not in EA.ROLES:
        return ''
    try:
        liste = EA.actes(desk, (owner, role), mid)
    except Stop:
        liste = []
    blocs = []
    for a in liste:
        etapes = ''.join('<li data-etat="%s"><span class="sg121-etape-etat">%s</span> %s%s</li>' % (
            e(x['etat'], quote=True), e(x['etat_libelle']), e(x['libelle']), (' — <span class="sg121-detail">%s</span>' % e(x['detail'])) if x['detail'] else '')
            for x in a['etapes'])
        boutons = ''
        if a['etat'] in ('prepare', 'en_cours'):
            boutons = ('<button type="button" class="ax-btn" data-sg121-eacte="etape" data-acte="%(i)s">Étape suivante</button>'
                       '<button type="button" class="ax-btn ghost" data-sg121-eacte="tout" data-acte="%(i)s">Dérouler les étapes</button>'
                       '<button type="button" class="ax-btn ghost danger" data-sg121-eacte="arreter" data-acte="%(i)s">Arrêter</button>')
        elif a['etat'] in ('connexion_requise', 'echec'):
            boutons = ('<button type="button" class="ax-btn" data-sg121-eacte="reprendre" data-acte="%(i)s">Reprendre</button>'
                       '<button type="button" class="ax-btn ghost danger" data-sg121-eacte="arreter" data-acte="%(i)s">Arrêter</button>')
        elif a['etat'] == 'pret_a_envoyer':
            boutons = ('<button type="button" class="ax-btn" data-sg121-eacte="envoye" data-acte="%(i)s">J’ai envoyé l’acte moi-même</button>'
                       '<button type="button" class="ax-btn ghost danger" data-sg121-eacte="arreter" data-acte="%(i)s">Arrêter</button>')
        boutons = boutons % {'i': e(a['acte'], quote=True)}
        blocs.append(('<article class="sg121-eacte" id="sg121-eacte-%s" data-etat="%s"><h3>%s</h3><p class="sg121-etat" role="status">%s</p>'
                      '<p class="sg121-note">Plateforme : %s — profil %s%s</p><ol class="sg121-etapes">%s</ol><div class="sg121-actions">%s</div></article>') % (
            e(a['acte'], quote=True), e(a['etat'], quote=True), e(a['objet']), e(a['etat_libelle']), e(a['hote']), e(a['profil']),
            '' if a['qualifie'] else ' (à qualifier sur la vraie plateforme)', etapes, boutons))
    return ''.join(blocs) or '<p class="sg121-vide">Aucun acte d’avocat électronique en préparation.</p>'


def _coffres_html(desk, prefix, owner, role, mid):
    from . import coffre_preuve56121 as C
    try:
        liste = C.coffres(desk, (owner, role), mid)
    except Stop:
        liste = []
    blocs = []
    for c in liste:
        lignes = ''.join('<tr><td>%s</td><td>%s</td><td><code>%s…</code></td><td>%s</td></tr>' % (
            e(x['libelle']), e(x['fichier']), e(x['sha256'][:16]), e(x['horodatage'])) for x in c['elements'])
        blocs.append((
            '<article class="sg121-coffre" id="sg121-coffre-%(id)s"><h3>%(titre)s</h3><p class="sg121-etat">%(etat)s — niveau : %(niveau)s — voie : %(voie)s</p>'
            '<div class="table"><table class="vf-table"><thead><tr><th scope="col">Élément</th><th scope="col">Fichier</th><th scope="col">Empreinte SHA-256</th>'
            '<th scope="col">Horodatage</th></tr></thead><tbody>%(lignes)s</tbody></table></div><div class="sg121-actions">'
            '<button type="button" class="ax-btn" data-sg121-action="preuve/horodater" data-coffre="%(id)s">Horodater</button>'
            '<button type="button" class="ax-btn ghost" data-sg121-action="preuve/verifier" data-coffre="%(id)s">Vérifier</button>'
            '<a class="ax-btn ghost" href="%(prefix)s/api440/%(pref)scoffre/archive?id=%(id)s" download>Exporter (archive et notice)</a>'
            '<label class="ax-btn ghost sg121-fichier">Ajouter un accusé<input type="file" data-sg121-accuse data-coffre="%(id)s" hidden></label></div>'
            '<p class="sg121-sortie" role="status" aria-live="polite"></p></article>') % {
            'id': e(c['coffre'], quote=True), 'titre': e(c['titre'] or c['coffre']), 'etat': e(c['etat_libelle']), 'niveau': e(c['niveau'] or '—'),
            'voie': e(VOIES.get(c['voie'], c['voie'] or '—')), 'lignes': lignes, 'prefix': e(prefix, quote=True), 'pref': e(PREFIXE, quote=True)})
    return ''.join(blocs) or '<p class="sg121-vide">Aucun coffre de preuve pour l’instant.</p>'


def _ebarreau_html(desk, owner, role, mid):
    if not francais(desk, mid):   # 5.6.121 (lot QC) : suivi e-Barreau (RPVA) réservé au droit français
        return ''
    try:
        from . import ebarreau56121
        return ebarreau56121.section_html(desk, (owner, role), mid)
    except Exception:   # noqa: BLE001 — la page reste utilisable
        return ''


def page_html(desk, prefix, args, owner, role, auth=None):
    from . import horodatage56121 as H, signature56117 as S
    owner, role = _acteur((owner, role))
    dossiers = _dossiers(desk, owner, role)
    mid = str(args.get('dossier') or '')
    if mid and not any(str(m.get('id')) == mid for m in dossiers):
        mid = ''
    options = ''.join('<option value="%s"%s>%s</option>' % (e(str(m.get('id')), quote=True), ' selected' if str(m.get('id')) == mid else '',
                                                            e(matter_display(m))) for m in dossiers[:500])
    choix = ('<form class="sg121-dossier" method="get" action="%s%s"><label>Dossier<select name="dossier" data-sg121-dossier>'
             '<option value="">Choisir un dossier…</option>%s</select></label><button class="ax-btn ghost" type="submit">Ouvrir</button></form>') % (
        e(prefix, quote=True), PAGE, options)
    droit = droit_de(desk, mid)
    fr = droit == 'FR'
    vs = voies(desk, owner, role, dossier=mid)
    radios = ''.join(
        '<label class="sg121-voie%s"><input type="radio" name="voie" value="%s"%s%s> <strong>%s</strong><span class="sg121-raison">%s</span></label>' % (
            '' if v['disponible'] else ' sg121-indisponible', e(v['id'], quote=True), '' if v['disponible'] else ' disabled',
            ' checked' if v['disponible'] and v['id'] == next((x['id'] for x in vs if x['disponible']), '') else '', e(v['libelle']), e(v['raison']))
        for v in vs)
    if mid:
        pdfs = _pdfs(desk, auth, (owner, role), next(m for m in dossiers if str(m.get('id')) == mid))
        cases = ''.join('<li><label><input type="checkbox" data-sg121-fichier data-source="nextcloud" data-chemin="%s" data-nom="%s"> %s</label></li>' % (
            e(d['path'], quote=True), e(d['name'], quote=True), e(d['name'])) for d in pdfs) or '<li class="sg121-vide">Aucun PDF dans ce dossier.</li>'
        documents = '<fieldset class="sg121-documents"><legend>1. Documents à signer</legend><ul class="sg121-cases">%s</ul></fieldset>' % cases
    else:
        documents = '<p class="sg121-vide">Choisissez d’abord le dossier : ses PDF s’afficheront ici.</p>'
    eacte_form = '' if not fr else ('<fieldset class="sg121-eacte-saisie" hidden><legend>Acte d’avocat électronique : objet et signataires</legend>'
                  '<label>Objet de l’acte<input name="objet" maxlength="200"></label><ol class="sg121-signataires"></ol>'
                  '<button type="button" class="ax-btn ghost" data-sg121-ajouter-signataire>Ajouter un signataire</button></fieldset>')
    peut_regler = role == 'administrateur'
    if not peut_regler:
        try:
            from .membres5650 import effective_rights
            peut_regler = bool(effective_rights(desk.c['state_dir'], owner, role).get('reglages'))
        except Exception:   # noqa: BLE001
            peut_regler = False
    corps = (
        '<section class="sg121" data-sg121-page data-dossier="%(mid)s" data-voies="%(voies)s">'
        '<h1>Signature électronique</h1>'
        '<p class="sg121-lede">Choisissez les documents, la voie et le niveau. Rien n’est envoyé sans votre geste : « Voir ce qui part » d’abord, puis '
        '« Valider et envoyer » dans la fenêtre de signature%(lede_eacte)s.</p>'
        '%(choix)s'
        '<form class="sg121-nouvelle" data-sg121-nouvelle>%(documents)s'
        '<fieldset class="sg121-voies"><legend>2. Voie de signature</legend>%(radios)s</fieldset>'
        '<fieldset class="sg121-niveau"><legend>3. Prestataire et niveau</legend><label>Prestataire<select name="prestataire"></select></label>'
        '<label>Niveau de signature<select name="niveau"></select></label><p class="sg121-note" data-sg121-niveau-note></p></fieldset>'
        '%(eacte_form)s'
        '<div class="sg121-actions"><button type="button" class="ax-btn ghost" data-sg121-apercu>Voir ce qui part</button>'
        '<button type="button" class="ax-btn" data-sg121-continuer disabled>Continuer : signataires et envoi…</button></div>'
        '<div class="sg121-apercu" data-sg121-apercu-zone hidden></div><p class="sg121-sortie" role="status" aria-live="polite"></p></form>'
        '<section class="ax-card sg121-carte"><h2>Suivi des signatures</h2>%(suivi)s</section>'
        '%(eactes)s%(cadre)s'
        '<section class="ax-card sg121-carte"><h2>Coffres de preuve</h2><p class="sg121-note">Document signé, empreintes, jetons d’horodatage, journal des '
        'identifications, accusés et niveau : exportables avec une notice de vérification hors d’AxiorHub. Rien n’est jamais supprimé automatiquement.</p>%(coffres)s</section>'
        '%(ebarreau)s%(horodatage)s'
        '<p class="sg121-note">Réglages : <a href="%(prefix)s/parametres?rubrique=connexions&amp;famille=signer_envoyer#cx52">Paramètres › Connexions › Signer et envoyer</a> '
        '(prestataires, DocuSeal sur le serveur, horodatage).</p></section>') % {
        'mid': e(mid, quote=True), 'voies': e(json.dumps(vs, ensure_ascii=False), quote=True), 'choix': choix, 'documents': documents, 'radios': radios,
        'eacte_form': eacte_form, 'suivi': _suivi_html(desk, owner, role, mid),
        'eactes': ('<section class="ax-card sg121-carte"><h2>Actes d’avocat électroniques</h2>%s</section>' % _eactes_html(desk, owner, role, mid)) if fr else '',
        'lede_eacte': ' (ou votre clic sur la plateforme de l’acte d’avocat électronique)' if fr else '', 'cadre': cadre_html(desk, mid),
        'coffres': _coffres_html(desk, prefix, owner, role, mid), 'ebarreau': _ebarreau_html(desk, owner, role, mid), 'horodatage': H.section_html(desk, peut_regler, droit), 'prefix': e(prefix, quote=True)}
    return corps + S.ressources(prefix)


def page_route(env, cfg, auth, prefix, path, args, shell):
    from .desk import Desk
    from .web440 import page_out
    from .web567 import actor
    owner, role = actor(env)
    desk = Desk(cfg)
    try:
        try:
            corps = page_html(desk, prefix, args, owner, role, auth)
        except Stop as ex:
            corps = '<section class="sg121"><h1>Signature électronique</h1><p class="ax-alert" role="status">%s</p></section>' % e(message(ex))
    finally:
        desk.db.close()
    head = '<script defer src="%s/static/v56121-signature.js"></script>' % e(prefix, quote=True)
    try:
        from .shell501 import BUNDLE
        if 'v56121-signature.css' not in BUNDLE:   # tant que la feuille n'est pas réunie (raccord BUNDLE), elle est servie à part
            head += '<link rel="stylesheet" href="%s/static/v56121-signature.css">' % e(prefix, quote=True)
    except ImportError:
        pass
    out = page_out(shell('Signature électronique', corps, prefix, auth['csrf'], PAGE, head=head))
    out['headers'] = [h for h in out.get('headers', []) if h[0].lower() != 'cache-control'] + [('Cache-Control', 'private, no-store')]
    return out


def lien_dossier_html(prefix, mid):
    """Lien depuis la fiche du dossier."""
    return '<a class="ax-btn ghost sg121-lien" href="%s%s?dossier=%s">Signature électronique</a>' % (e(prefix, quote=True), PAGE, e(quote(str(mid), safe=''), quote=True))


def parametres_html(desk, owner, role):
    """Paramètres › Connexions (Signer et envoyer) : DocuSeal sur ce serveur (administrateur) et horodatage qualifié."""
    from . import docuseal_serveur56121 as DS, horodatage56121 as H
    out = ''
    if role == 'administrateur':
        try:
            out += DS.section_html(desk)
        except Exception:   # noqa: BLE001 — la page des Paramètres reste lisible
            out += '<p class="ax-alert" role="status">Section DocuSeal indisponible pour le moment.</p>'
    peut = role == 'administrateur'
    if not peut:
        try:
            from .membres5650 import effective_rights
            peut = bool(effective_rights(desk.c['state_dir'], owner, role).get('reglages'))
        except Exception:   # noqa: BLE001
            peut = False
    return out + H.section_html(desk, peut)


# ================================================================================================ routes
def allowed(role, method, api_):
    reste = str(api_ or '').split('?', 1)[0]
    if not reste.startswith(PREFIXE) or role not in ROLES:
        return False
    action = reste[len(PREFIXE):].strip('/')
    if method in ('GET', 'HEAD'):
        return action in LECTURES
    return method == 'POST' and action in ECRITURES


def _sortie(data, status='200 OK'):
    return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(data, ensure_ascii=False, default=str),
            'headers': [('Cache-Control', 'private, no-store')]}


def api(env, desk, auth, prefix, name, args, method):
    from . import coffre_preuve56121 as C, eacte56121 as EA, horodatage56121 as H, signature56117 as S
    from .web567 import actor
    acteur = actor(env)
    try:
        if not allowed(acteur[1], method, name):
            raise Stop('role_insuffisant')
        acteur = _acteur(acteur)
        route = name[len(PREFIXE):].split('?', 1)[0].strip('/')
        if method in ('GET', 'HEAD'):
            if route == 'etat':
                mid = str(args.get('dossier') or '')
                return _sortie({'voies': voies(desk, *acteur, dossier=mid), 'coffres': C.coffres(desk, acteur, mid), 'droit': droit_de(desk, mid),
                                'actes': EA.actes(desk, acteur, mid) if acteur[1] in EA.ROLES and francais(desk, mid) else []})
            if route == 'coffre':
                return _sortie(C.etat(desk, acteur, args.get('id', '')))
            if route == 'eacte':
                return _sortie(EA.vue(desk, acteur, args.get('id', '')))
            if route == 'coffre/archive':
                nom, octets = C.exporter(desk, acteur, args.get('id', ''))
                return {'status': '200 OK', 'kind': 'application/zip', 'body': octets if method == 'GET' else b'',
                        'headers': [('Cache-Control', 'private, no-store'), ('Content-Disposition', "attachment; filename*=UTF-8''" + quote(nom))]}
            raise Stop('route_inconnue')
        from .web440 import check_post
        data = check_post(env, auth)
        if route == 'apercu':
            return _sortie(apercu(desk, auth, acteur, data))
        if route == 'actualiser':
            return _sortie(S.actualiser(desk, acteur, data))
        if route == 'preuve/constituer':
            return _sortie({**C.constituer_depuis_signature(desk, auth, acteur, data.get('demande')), 'message': 'Coffre de preuve constitué.'})
        if route == 'preuve/horodater':
            return _sortie({**C.horodater(desk, acteur, data.get('coffre')), 'message': 'Documents et dossier de preuve horodatés.'})
        if route == 'preuve/verifier':
            return _sortie(C.verifier(desk, acteur, data.get('coffre')))
        if route == 'preuve/accuse':
            try:
                octets = base64.b64decode(str(data.get('contenu') or ''), validate=True)
            except (binascii.Error, ValueError):
                raise Stop('accuse_invalide') from None
            if not octets:
                raise Stop('accuse_invalide')
            return _sortie({**C.ajouter_accuse(desk, acteur, data.get('coffre'), data.get('nom') or 'accuse', octets), 'message': 'Accusé ajouté au coffre.'})
        if route == 'horodatage/regler':
            return _sortie(H.enregistrer(desk, acteur, data))
        if route == 'horodatage/tester':
            return _sortie(H.tester(desk, acteur))
        if route == 'eacte/preparer':
            return _sortie({**EA.preparer(desk, auth, acteur, data), 'message': 'Acte préparé : rien n’a encore été saisi sur la plateforme.'})
        if route == 'eacte/apercu':
            return _sortie(EA.apercu(desk, acteur, data.get('acte')))
        if route == 'eacte/etape':
            return _sortie(EA.etape(desk, acteur, data.get('acte')))
        if route == 'eacte/reprendre':
            return _sortie(EA.reprendre(desk, acteur, data.get('acte')))
        if route == 'eacte/arreter':
            return _sortie({**EA.arreter(desk, acteur, data.get('acte')), 'message': 'Parcours arrêté.'})
        if route == 'eacte/envoye':
            return _sortie({**EA.envoye(desk, acteur, data.get('acte')), 'message': 'Envoi enregistré ; ajoutez l’accusé de la plateforme au coffre.'})
        if route.startswith('ebarreau/'):   # cahier § 9.3 : suivi du dépôt e-Barreau par les avis du RPVA (aucun pilotage du portail)
            from . import ebarreau56121 as EB
            if route == 'ebarreau/rattacher':
                return _sortie(EB.rattacher(desk, acteur, data.get('avis'), data.get('envoi')))
            if route == 'ebarreau/ecarter':
                return _sortie(EB.ecarter(desk, acteur, data.get('avis')))
            return _sortie(EB.regler_expediteurs(desk, acteur, data.get('expediteurs')))
        if route.startswith('admin/docuseal/'):
            _admin(desk, acteur)
            from . import docuseal_serveur56121 as DS
            return _sortie(DS.api(desk, route, data, acteur[0]))
        raise Stop('route_inconnue')
    except Stop as ex:
        code = str(ex).split(':')[0]
        return _sortie({'error': code, 'message': message(code)}, STATUTS.get(code, '422 Unprocessable Entity'))
    except Exception as ex:   # noqa: BLE001 — jamais une erreur brute
        import sqlite3
        if isinstance(ex, sqlite3.OperationalError):
            return _sortie({'error': 'base_occupee', 'message': 'Base momentanément occupée : réessayez dans un instant.'}, '503 Service Unavailable')
        raise
