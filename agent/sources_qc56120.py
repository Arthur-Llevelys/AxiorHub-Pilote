"""5.6.120 (lot QD, Q5 ; cahier Québec § 7, § 13.2, § 13.3, § 15.9) : sources du droit pour un dossier québécois ou canadien.

Conditions de réutilisation relues dans ``quebec-sources-2026-12-08.md`` (rubrique 1 et « Risques et conditions bloquantes ») :

- **Lois et règlements fédéraux** (Justice Canada) : Licence du gouvernement ouvert – Canada et décret TR/97-5 : index local permis
  (``fonds_cafed5697``, synchronisation qualifiée), copie présentée comme NON officielle ;
- **LégisQuébec** (lois et règlements du Québec) : CC BY-NC-ND 4.0 et droits du gouvernement du Québec : **liens seulement** tant que
  l'autorisation écrite des Publications du Québec n'est pas obtenue (demande préparée, à envoyer par l'éditeur). ``fonds_caqc5697`` reste
  fermé (``SYNC_QUALIFIEE = False``) ; aucun texte n'est téléchargé ni indexé ici ;
- **CanLII** : conditions du site (§ 5.1 : ni téléchargement systématique, y compris par connecteur, ni stockage hors de la recherche de
  l'utilisateur) : **liens seulement** ; la clé du cabinet (demandée par le cabinet) se range au coffre depuis Paramètres › Sources, et
  **aucun appel n'est fait tant qu'elle n'est pas saisie** (``exiger_cle_canlii`` ; l'adaptateur le revérifie). L'API ne rend que des
  métadonnées ; rien n'est conservé ni indexé ;
- **SOQUIJ** : lien seulement ; une décision isolée peut être déposée par l'avocat dans le dossier, avec sa source.

Les liens se construisent à partir d'une référence publique (chapitre, article, citation neutre) : aucun texte libre ni donnée de dossier
n'entre jamais dans une adresse. Chaque extrait est rendu avec sa source, sa date et l'avertissement de version officielle (``mention``).
Les sources du droit applicable au dossier sont séparées des sources comparatives (``separer``) ; le droit applicable n'est jamais déduit de
la langue ni de l'adresse (profil territorial du dossier, ``profil56120`` ; à défaut, droit du dossier ou du cabinet, signalé « à confirmer »).
"""
from datetime import date
from html import escape as e
import json
import re
import secrets
from urllib.parse import quote

from .common import Stop

PREFIXE = 'm56120/sources-qc/'
AUTORISATION_PUBLICATIONS_QUEBEC = False   # passe à vrai seulement sur autorisation écrite reçue (décision de l'avocat, § 13.2)
LEGISQUEBEC = 'https://www.legisquebec.gouv.qc.ca'
LOIS_FEDERALES = 'https://laws-lois.justice.gc.ca'
CANLII = 'https://www.canlii.org'
SOQUIJ = 'https://citoyens.soquij.qc.ca/'

SOURCES = {
    'ca_federal': {'nom': 'Lois et règlements fédéraux (Justice Canada)', 'zones': ('CA-FED',), 'mode': 'index_local',
                   'licence': 'Licence du gouvernement ouvert – Canada ; décret sur la reproduction de la législation fédérale (TR/97-5)',
                   'hote': 'laws-lois.justice.gc.ca', 'editeur': 'Lois et règlements du Canada (ministère de la Justice)',
                   'avertissement': 'Copie non officielle (décret TR/97-5) : seule la version publiée par le ministère de la Justice du Canada a valeur officielle.'},
    'legisquebec': {'nom': 'LégisQuébec (lois et règlements du Québec)', 'zones': ('CA-QC',), 'mode': 'liens',
                    'licence': 'CC BY-NC-ND 4.0 et droits du gouvernement du Québec : ni usage commercial, ni œuvre dérivée, ni stockage sans autorisation',
                    'hote': 'www.legisquebec.gouv.qc.ca', 'editeur': 'LégisQuébec (Éditeur officiel du Québec)',
                    'avertissement': 'Seule la version publiée par l’Éditeur officiel du Québec fait foi.'},
    'canlii': {'nom': 'CanLII (décisions et lois canadiennes)', 'zones': ('CA-QC', 'CA-FED'), 'mode': 'liens',
               'licence': 'Conditions d’utilisation de CanLII : ni téléchargement systématique (y compris par connecteur), ni stockage hors de votre recherche',
               'hote': 'www.canlii.org', 'editeur': 'CanLII',
               'avertissement': 'Métadonnées seulement : lisez la décision sur CanLII ou sur le site du tribunal ; rien n’est conservé.'},
    'soquij': {'nom': 'SOQUIJ (décisions des tribunaux québécois)', 'zones': ('CA-QC',), 'mode': 'liens',
               'licence': 'Conditions de SOQUIJ : ni indexation externe ni téléchargement massif ; une décision isolée peut être reproduite avec sa source',
               'hote': 'citoyens.soquij.qc.ca', 'editeur': 'SOQUIJ',
               'avertissement': 'Texte non officiel ; décision déposée par l’avocat seulement, avec sa source.'},
}
MODES = {'index_local': 'Index local permis par la licence', 'liens': 'Liens seulement', 'api_metadonnees': 'Liens et métadonnées par la clé du cabinet'}
# Zones des droits cochés sur le profil territorial du dossier (``profil56120.DROITS_DOSSIER``).
ZONES_DROITS = {'CA-QC': ('CA-QC',), 'CA-FED': ('CA-FED',), 'CA-ON': ('CA-ON',), 'CA-AUTRE': ('CA-AUTRE',), 'FR': ('FR', 'CEDH'), 'UE': ('UE',),
                'AUTRE': ()}
ZONES_DROIT_PRINCIPAL = {'CA-QC': ('CA-QC',), 'FR': ('FR', 'UE', 'CEDH')}
# Tribunaux reconnus dans une citation neutre (cahier § 7) ; une autre forme reste « à vérifier » sans lien construit.
TRIBUNAUX = {'QCCA': 'Cour d’appel du Québec', 'QCCS': 'Cour supérieure du Québec', 'QCCQ': 'Cour du Québec', 'QCTAQ': 'Tribunal administratif du Québec',
             'QCTDP': 'Tribunal des droits de la personne', 'CSC': 'Cour suprême du Canada', 'SCC': 'Supreme Court of Canada',
             'CAF': 'Cour d’appel fédérale', 'FCA': 'Federal Court of Appeal', 'CF': 'Cour fédérale', 'FC': 'Federal Court'}
CITATION_NEUTRE = re.compile(r'\b((?:19|20)\d{2}) (%s) (\d{1,6})\b' % '|'.join(sorted(TRIBUNAUX, key=len, reverse=True)))
RLRQ = re.compile(r'\b(?:RLRQ|CQLR),? c(?:hap)?\.? ?([A-Z][A-Z0-9]{0,9}(?:-[0-9]{1,4}(?:\.[0-9]{1,3}){0,3})?(?:, r\. ?[0-9.]{1,12})?)(?:,? (?:art|a|s)\. ?([0-9]{1,5}(?:\.[0-9]{1,3})?))?')
CODE_QC = re.compile(r'\b(?:art(?:icles?)?\.? ?)([0-9]{1,4}(?:\.[0-9]{1,2})?) ?(C\.c\.Q\.|C\.p\.c\.|CcQ|Cpc)')
LRC = re.compile(r'\bL\.R\.C\.? (?:\(?(\d{4})\)?),? c\.? ?([A-Z]{1,4}-[0-9]{1,3}(?:\.[0-9]{1,3})?)(?:,? art\. ?([0-9]{1,4}(?:\.[0-9]{1,2})?))?')
CODES_QC = {'C.c.Q.': 'CCQ-1991', 'CcQ': 'CCQ-1991', 'C.p.c.': 'C-25.01', 'Cpc': 'C-25.01'}

MESSAGES = {
    'cle_canlii_absente': 'Aucune clé CanLII n’est enregistrée : aucune recherche n’est faite sur CanLII (liens seulement). L’administrateur la range dans '
                          'Paramètres › Recherche juridique et veille, une fois la clé obtenue par le cabinet.',
    'cle_canlii_invalide': 'Clé CanLII mal formée (lettres, chiffres et tirets, 8 à 200 caractères).',
    'reference_qc_invalide': 'Référence non reconnue : indiquez un chapitre (par exemple CCQ-1991) et, au besoin, un article.',
    'sources_role_insuffisant': 'Réservé à un administrateur.',
    'sources_introuvable': 'Action introuvable.',
    'requete_trop_longue': 'Demande trop longue.',
    'cle_canlii_enregistree': 'Clé CanLII rangée au coffre du serveur ; aucun appel n’a été fait. Le test se lance depuis Paramètres › Connexions.',
}


# ------------------------------------------------------------------------------------------------ état des sources
def fonds_quebec_ferme():
    """Le fonds LégisQuébec reste fermé : ni synchronisation ni lecture réseau tant que l'autorisation n'est pas reçue."""
    from .fonds_caqc5697 import SYNC_QUALIFIEE
    return not SYNC_QUALIFIEE and not AUTORISATION_PUBLICATIONS_QUEBEC


def fonds_federal_permis():
    """Licence du gouvernement ouvert – Canada et décret TR/97-5 : stockage et index local permis (copie non officielle)."""
    from .fonds_cafed5697 import SYNC_QUALIFIEE
    return bool(SYNC_QUALIFIEE)


def _row_dict(cur, row):
    return dict(zip([d[0] for d in cur.description], row))


def cle_canlii(desk):
    """Vrai si une clé CanLII du cabinet est rangée au coffre (connexion ``ca_canlii`` de ``connexions5652``). Ne lit pas la clé."""
    try:
        from . import connexions5652 as C
        C.ensure_schema(desk)
        cur = desk.db.execute("SELECT id, secrets_json FROM connexions5652 WHERE provider='ca_canlii'")
        for r in cur.fetchall():
            r = _row_dict(cur, r) if not hasattr(r, 'keys') else dict(r)
            if 'api_key' in json.loads(r['secrets_json'] or '{}') and C._vault(desk, r['id'], 'api_key').is_file():
                return True
    except Exception:   # noqa: BLE001 — registre des connexions illisible : aucune clé, donc aucun appel
        return False
    return False


def exiger_cle_canlii(desk):
    """Avant tout appel à CanLII : sans clé saisie, refus lisible, AUCUN appel réseau."""
    if not cle_canlii(desk):
        raise Stop('cle_canlii_absente')
    return True


def mode_effectif(desk, sid):
    if sid == 'canlii' and cle_canlii(desk):
        return 'api_metadonnees'
    if sid == 'legisquebec' and not fonds_quebec_ferme():
        return 'index_local'
    return SOURCES[sid]['mode']


def etat(desk):
    return [{'id': sid, **{k: v for k, v in s.items()}, 'mode_effectif': mode_effectif(desk, sid),
             'mode_libelle': MODES[mode_effectif(desk, sid)]} for sid, s in SOURCES.items()]


def enregistrer_cle_canlii(desk, owner, role, data):
    """La clé va au même coffre que les autres connexions (``connexions5652.save``) ; aucun test ni appel ici."""
    if role != 'administrateur':
        raise Stop('sources_role_insuffisant')
    cle = str(data.get('cle_canlii') or '').strip()
    if not re.fullmatch(r'[A-Za-z0-9_-]{8,200}', cle):
        raise Stop('cle_canlii_invalide')
    from . import connexions5652 as C
    C.save(desk, owner, role, {'provider': 'ca_canlii', 'portee': 'cabinet', 'environment': 'production', 'api_key': cle})
    desk.audit('sources_qc56120_cle_canlii', {'owner': str(owner or '')[:120]})   # jamais la clé
    return {'ok': True, 'cle': True, 'message': MESSAGES['cle_canlii_enregistree']}


# ------------------------------------------------------------------------------------------------ liens (aucun réseau)
def lien_legisquebec(identifiant, article='', langue='fr'):
    from .fonds_caqc5697 import IDENT_RE
    identifiant = str(identifiant or '').strip()
    if not re.fullmatch(IDENT_RE, identifiant) or langue not in ('fr', 'en'):
        raise Stop('reference_qc_invalide')
    article = str(article or '').strip()
    if article and not re.fullmatch(r'[0-9]{1,5}(\.[0-9]{1,3})?', article):
        raise Stop('reference_qc_invalide')
    lien = '%s/%s/document/%s/%s' % (LEGISQUEBEC, langue, 'lc' if langue == 'fr' else 'cs', quote(identifiant, safe='-.,'))
    return lien + ('#se:%s' % article.replace('.', '_') if article else '')


def lien_lois_federales(identifiant, article='', langue='fr'):
    from .fonds_cafed5697 import IDENT_RE
    identifiant = str(identifiant or '').strip()
    if not re.fullmatch(IDENT_RE, identifiant) or langue not in ('fr', 'en'):
        raise Stop('reference_qc_invalide')
    article = str(article or '').strip()
    if article and not re.fullmatch(r'[0-9]{1,4}(\.[0-9]{1,2})?', article):
        raise Stop('reference_qc_invalide')
    base = '%s/%s/%s' % (LOIS_FEDERALES, 'fra/lois' if langue == 'fr' else 'eng/acts', identifiant)
    return '%s/%s-%s.html' % (base, 'article' if langue == 'fr' else 'section', article) if article else base + '/index.html'


def lien_canlii(citation, langue='fr'):
    """Recherche CanLII d'une citation NEUTRE (référence publique), dans le fragment de l'adresse : aucun texte libre n'y entre."""
    m = CITATION_NEUTRE.fullmatch(str(citation or '').strip())
    if not m or langue not in ('fr', 'en'):
        raise Stop('reference_qc_invalide')
    return '%s/%s/#search/text=%s' % (CANLII, langue, quote('%s %s %s' % m.groups()))


def references(texte):
    """Références québécoises et canadiennes reconnues dans un texte : type, texte, source, lien officiel construit, statut « à vérifier ».
    Une référence n'est JAMAIS présentée comme vérifiée : le lien mène à la source officielle, l'avocat lit le texte."""
    texte = str(texte or '')[:20000]
    out, vus = [], set()

    def ajouter(type_, brut, source, lien):
        if brut in vus:
            return
        vus.add(brut)
        out.append({'type': type_, 'texte': brut, 'source': source, 'lien': lien, 'statut': 'a_verifier',
                    'note': 'Référence à vérifier sur la source officielle (lien), jamais tenue pour vérifiée d’après la mémoire de l’IA.'})
    for m in CITATION_NEUTRE.finditer(texte):
        ajouter('citation_neutre', m.group(0), 'canlii', lien_canlii(m.group(0)))
    for m in RLRQ.finditer(texte):
        try:
            ajouter('loi_quebec', m.group(0), 'legisquebec', lien_legisquebec(m.group(1).replace(' ', ''), m.group(2) or ''))
        except Stop:
            continue
    for m in CODE_QC.finditer(texte):
        ajouter('code_quebec', m.group(0), 'legisquebec', lien_legisquebec(CODES_QC[m.group(2)], m.group(1)))
    for m in LRC.finditer(texte):
        try:
            ajouter('loi_federale', m.group(0), 'ca_federal', lien_lois_federales(m.group(2), m.group(3) or ''))
        except Stop:
            continue
    return out


# ------------------------------------------------------------------------------------------------ mention des extraits
def mention(source_id, a_jour_au='', consulte_le='', langue='fr'):
    """Mention obligatoire d'un extrait : source, date de mise à jour du texte, date de consultation, avertissement de version officielle."""
    s = SOURCES.get(source_id)
    if s is None:
        raise Stop('reference_qc_invalide')
    consulte_le = consulte_le or date.today().isoformat()
    morceaux = ['Source : %s' % s['editeur']]
    if a_jour_au:
        morceaux.append('à jour au %s' % a_jour_au)
    morceaux.append('consulté le %s' % consulte_le)
    return ' — '.join(morceaux) + '. ' + s['avertissement']


def presenter_extrait(source_id, extrait, lien='', a_jour_au='', consulte_le=''):
    """Extrait prêt à afficher ou à citer : texte, source, dates, lien officiel et mention ; LégisQuébec et CanLII : jamais plus qu'un passage."""
    s = SOURCES.get(source_id)
    if s is None:
        raise Stop('reference_qc_invalide')
    limite = 1200 if s['mode'] == 'index_local' else 600
    return {'source': source_id, 'source_libelle': s['nom'], 'extrait': str(extrait or '')[:limite], 'lien': lien, 'a_jour_au': a_jour_au,
            'consulte_le': consulte_le or date.today().isoformat(), 'mention': mention(source_id, a_jour_au, consulte_le), 'officiel': False}


def mention_fonds(pid, a_jour_au=''):
    """Pour ``mcp_internationaux5697`` : mention des extraits des fonds canadiens (``ca_federal``, ``ca_quebec``) ; ``''`` pour les autres."""
    if pid == 'ca_federal':
        return mention('ca_federal', a_jour_au)
    if pid == 'ca_quebec':
        return mention('legisquebec', a_jour_au)
    return ''


# ------------------------------------------------------------------------------------------------ applicables et comparatives
def zones_applicables(desk, matter_id=None):
    """``(zones, confirme)`` : zones des droits cochés sur le profil territorial du dossier ; à défaut, zones du droit principal (du dossier,
    sinon du cabinet), ``confirme`` faux. Jamais déduit de la langue ni de l'adresse."""
    droits = []
    if matter_id:
        try:
            from .profil56120 import profil_dossier
            droits = profil_dossier(desk, matter_id)['droits']
        except Exception:   # noqa: BLE001
            droits = []
    if droits:
        zones = []
        for d in droits:
            zones += [z for z in ZONES_DROITS.get(d, ()) if z not in zones]
        return tuple(zones), True
    from .juridiction56120 import droit
    return ZONES_DROIT_PRINCIPAL.get(droit(desk, matter_id), ()), False


def separer(desk, matter_id, sources):
    """``{'applicables', 'comparatives', 'confirme', 'zones', 'question'}`` : une source (dict avec ``zone`` ou ``zones``) relève du droit
    applicable si l'une de ses zones est applicable au dossier ; sinon elle est comparative. Droits non cochés : ``question`` à poser."""
    zones, confirme = zones_applicables(desk, matter_id)
    applicables, comparatives = [], []
    for s in sources or ():
        zs = s.get('zones') or ((s.get('zone'),) if s.get('zone') else ())
        (applicables if set(zs) & set(zones) else comparatives).append(s)
    question = '' if confirme else ('Droits applicables non cochés sur le profil du dossier : la séparation suit le droit principal (%s), à confirmer '
                                    'par l’avocat.' % (', '.join(zones) or 'inconnu'))
    return {'applicables': applicables, 'comparatives': comparatives, 'confirme': confirme, 'zones': list(zones), 'question': question}


# ------------------------------------------------------------------------------------------------ Paramètres › Recherche juridique
def section_html(desk, prefix, role):
    lignes = ''.join('<tr data-sqc-source="%s"><th scope="row">%s</th><td>%s</td><td data-sqc-mode="%s">%s</td><td>%s</td></tr>' % (
        e(x['id'], quote=True), e(x['nom']), e(', '.join(x['zones'])), e(x['mode_effectif'], quote=True), e(x['mode_libelle']), e(x['licence']))
        for x in etat(desk))
    cle = cle_canlii(desk)
    canlii = ('<p data-sqc-canlii="%s">Clé CanLII du cabinet : <strong>%s</strong>.%s</p>' % (
        '1' if cle else '0', 'enregistrée au coffre' if cle else 'non saisie',
        ' Recherches ponctuelles de métadonnées possibles (résultats affichés, jamais conservés).' if cle else ' Aucun appel n’est fait : liens seulement.'))
    if role == 'administrateur':
        canlii += ('<form class="d97-form d98-form sqc-form" data-d97-api="%scle-canlii" data-d97-apres="recharger" novalidate autocomplete="off">'
                   '<input type="hidden" name="cle" value="%s"><label class="d98-champ">Clé CanLII (obtenue par le cabinet auprès de CanLII)'
                   '<input type="password" name="cle_canlii" maxlength="200" autocomplete="new-password"><span class="d97-erreur" data-erreur="cle_canlii" role="alert">'
                   '</span></label><div class="d98-actions"><button class="ax-btn" type="submit">Ranger la clé au coffre</button>'
                   '<span class="d97-statut" role="status" aria-live="polite"></span></div></form>') % (e(PREFIXE, quote=True), secrets.token_hex(12))
    pq = ('<p data-sqc-legisquebec="%s">LégisQuébec : <strong>%s</strong>. %s</p>' % (
        'ferme' if fonds_quebec_ferme() else 'ouvert', 'liens seulement' if fonds_quebec_ferme() else 'autorisation reçue',
        'L’autorisation écrite des Publications du Québec a été demandée ; en attendant, aucun texte n’est téléchargé ni indexé, '
        'et chaque référence renvoie à la version officielle.' if fonds_quebec_ferme() else ''))
    return ('<section class="ax-card sqc" id="sources-qc56120" aria-labelledby="sqc-titre"><h2 id="sqc-titre">Sources du Québec et du Canada</h2>'
            '<p class="ax-muted">Choisies selon le droit du dossier. Les sources du droit applicable au dossier sont présentées à part des sources '
            'comparatives ; chaque extrait porte sa source, sa date et l’avertissement de version officielle.</p>'
            '<div class="l25-table-zone"><table class="vf-table"><caption>Sources et conditions de réutilisation</caption><thead><tr><th scope="col">Source</th>'
            '<th scope="col">Territoire</th><th scope="col">Usage permis</th><th scope="col">Licence et conditions</th></tr></thead><tbody>%s</tbody></table></div>'
            '%s%s%s</section>') % (lignes, pq, canlii, _vie_privee_ca(desk, prefix, role))


def _vie_privee_ca(desk, prefix, role):
    """5.6.121 (lot QL) : source publique « vie privée au Canada » (movahedi.ca), désactivée par défaut, activée ici par l'administrateur."""
    try:
        from .vieprivee_ca56121 import carte_reglage_html
        return carte_reglage_html(desk, prefix, role)
    except Exception:   # noqa: BLE001 — la rubrique reste utilisable
        return ''


# ------------------------------------------------------------------------------------------------ routes
def message(code):
    if code in MESSAGES:
        return MESSAGES[code]
    from .erreurs5634 import explain
    return explain(code)


def allowed(role, method, api_):
    reste = str(api_ or '').split('?', 1)[0]
    if not reste.startswith(PREFIXE) or role not in ('administrateur', 'avocat', 'assistant'):
        return False
    action = reste[len(PREFIXE):].strip('/')
    if method in ('GET', 'HEAD'):
        return action == 'etat'
    if method != 'POST':
        return False
    return action == 'references' or (action == 'cle-canlii' and role == 'administrateur')


def api(env, desk, auth, prefix, name, args, method):
    """``/api440/m56120/sources-qc/<action>`` : ``etat`` (GET, trois rôles) ; ``references`` (POST, trois rôles : références reconnues dans un
    texte et leurs liens, ``dossier`` facultatif pour la séparation) ; ``cle-canlii`` (POST, administrateur). CSRF, no-store, aucun réseau."""
    from .web567 import actor
    owner, role = actor(env)

    def out(data, status='200 OK'):
        return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(data, ensure_ascii=False, default=str),
                'headers': [('Cache-Control', 'private, no-store')]}
    try:
        action = str(name).split('?', 1)[0][len(PREFIXE):].strip('/')
        if action not in ('etat', 'references', 'cle-canlii'):
            raise Stop('sources_introuvable')
        if not allowed(role, method, name):
            raise Stop('sources_role_insuffisant')
        if method in ('GET', 'HEAD'):
            return out({'sources': etat(desk), 'cle_canlii': cle_canlii(desk), 'legisquebec_ferme': fonds_quebec_ferme(),
                        'federal_index_permis': fonds_federal_permis()})
        length = str(env.get('CONTENT_LENGTH') or '0')
        if length.isdigit() and int(length) > 24000:
            raise Stop('requete_trop_longue')
        from .web440 import check_post
        data = check_post(env, auth)
        if action == 'cle-canlii':
            return out(enregistrer_cle_canlii(desk, owner, role, data))
        refs = references(data.get('texte'))
        rendu = {'references': refs}
        mid = str(data.get('dossier') or '')
        if mid:
            from .juridiction56120 import _acces_dossier
            mid = _acces_dossier(desk, owner, role, mid)
            zones_src = {'canlii': ('CA-QC', 'CA-FED'), 'legisquebec': ('CA-QC',), 'ca_federal': ('CA-FED',)}
            rendu['separation'] = separer(desk, mid, [{**r, 'zones': zones_src.get(r['source'], ())} for r in refs])
        return out(rendu)
    except Stop as ex:
        code = str(ex).split(':')[0]
        statut = {'sources_role_insuffisant': '403 Forbidden', 'origine_ou_csrf_refuse': '403 Forbidden', 'sources_introuvable': '404 Not Found',
                  'introuvable': '404 Not Found', 'requete_trop_longue': '413 Payload Too Large'}.get(code, '422 Unprocessable Entity')
        return out({'error': code, 'message': message(code)}, statut)
