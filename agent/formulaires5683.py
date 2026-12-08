"""5.6.83 : formulaires officiels : fiche par formulaire, téléchargement depuis la source officielle, remplissage des champs autorisés (cahier complément § 8).

Aucun PDF n'est livré dans le dépôt. La fiche conserve URL officielle, millésime, empreinte, format et applicabilité. Le PDF téléchargé est comparé à
l'empreinte relevée : s'il diffère, il est signalé « version à vérifier » et l'avocat confirme avant usage. La date imprimée ne suffit pas à déclarer un
formulaire périmé. Le remplissage passe par pypdf (copie embarquée), sur une copie déposée dans le dossier ; le vierge n'est jamais modifié.

Formats relevés le 31 octobre 2026 : 2672-SD, 2676-SD et 2759-SD ont de vrais champs ; les autres sont des PDF plats. Pour un PDF plat, aucun Cerfa
approximatif n'est redessiné : une fiche des données à recopier est produite, avec le lien du service officiel guidé quand il existe.

Les noms techniques des champs ne disent rien (« a1 ») : le libellé est retrouvé d'après la position du texte voisin. Le rapprochement se fait d'abord par
mots-clés. Pour les champs restants, le modèle de langage ne reçoit QUE des libellés et des noms de clés, jamais une donnée du dossier."""
from datetime import date
from html import escape as e
from io import BytesIO
import hashlib
import json
from pathlib import Path
import re
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
import uuid
import zipfile

from .common import Stop, clean_path, fold, load_matters

CATALOGUE = Path(__file__).parent / 'data' / 'formulaires5683.json'
HOSTS = ('www.impots.gouv.fr', 'www.formulaires.service-public.gouv.fr')
MAX_PDF = 20_000_000
SETTING = 'formulaires5683:etat'
KEYS = {'client_nom': 'Nom du client', 'client_adresse': 'Adresse du client', 'client_email': 'Courriel du client', 'adverse_nom': 'Nom de la partie adverse', 'juridiction': 'Juridiction',
        'numero_rg': 'Numéro RG', 'reference_dossier': 'Référence du dossier', 'cabinet_nom': 'Cabinet', 'societe_nom': 'Dénomination de la société', 'societe_forme': 'Forme de la société',
        'societe_siren': 'SIREN', 'societe_siege': 'Siège', 'societe_capital': 'Capital', 'cedant_nom': 'Cédant', 'cessionnaire_nom': 'Acquéreur', 'nombre_titres': 'Nombre de titres cédés',
        'total_titres': 'Nombre total de titres', 'prix_total': 'Prix total', 'date_cession': 'Date de la cession', 'base_taxable': 'Base nette taxable', 'droits': 'Droits calculés'}
PATTERNS = (('societe_siren', r'\bsiren\b'), ('date_cession', r'date de la cession'), ('total_titres', r'nombre total de droits'), ('nombre_titres', r'nombre et numeros des droits'),
            ('societe_siege', r'siege de la societe'), ('societe_nom', r'forme et (denomination|designation)'), ('juridiction', r'juridiction|tribunal'), ('numero_rg', r'\brg\b'),
            ('client_email', r'courriel'), ('client_adresse', r'adresse'))


class _SameHosts(HTTPRedirectHandler):
    """Une redirection hors des sites officiels est refusée."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urlsplit(newurl).hostname not in HOSTS or urlsplit(newurl).scheme != 'https':
            raise Stop('formulaire_hote_refuse')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _get(url, limit=MAX_PDF):
    parts = urlsplit(url)
    if parts.scheme != 'https' or parts.hostname not in HOSTS:
        raise Stop('formulaire_hote_refuse')
    opener = build_opener(_SameHosts)
    from .passerelle5689 import presenter as _presenter113
    _presenter113('GET', url)   # 5.6.113 (RGPD) : journal des envois vers l'extérieur
    try:
        with opener.open(Request(url, headers={'User-Agent': 'Mozilla/5.0 (AxiorHub Pilote)'}), timeout=40) as r:
            data = r.read(limit + 1)
    except (HTTPError, URLError, TimeoutError, OSError):
        raise Stop('formulaire_indisponible') from None
    if len(data) > limit:
        raise Stop('formulaire_trop_volumineux')
    return data


def catalogue():
    return json.loads(CATALOGUE.read_text(encoding='utf-8'))


def form_of(fid):
    form = next((f for f in catalogue()['formulaires'] if f['id'] == fid), None)
    if not form:
        raise Stop('formulaire_inconnu')
    return form


def _pdf_url(form, getter):
    """Fiche impots.gouv.fr : le lien du PDF courant est lu sur la page officielle. Cerfa : l'adresse pérenne du formulaire."""
    if urlsplit(form['page']).hostname != 'www.impots.gouv.fr':
        return form['page']
    html = getter(form['page'], 2_000_000).decode('utf-8', 'replace')
    links = re.findall(r'href="(/sites/default/files/formulaires/[^"]+\.pdf)"[^>]*>\s*(?:<[^>]+>\s*)*([^<]*)', html)
    if not links:
        raise Stop('formulaire_indisponible')
    wanted = 'A1' if form['id'] == '2072-s-a1-sd' else ''
    return urljoin(form['page'], next((a for a, b in links if wanted and wanted in b), links[0][0]))


def _cache(desk, form):
    folder = Path(desk.c['state_dir']) / 'formulaires5683'
    folder.mkdir(parents=True, exist_ok=True)
    return folder / (form['id'] + '.pdf')


def fetch(desk, fid, getter=None):
    """Télécharge le vierge officiel. Une empreinte différente n'est pas une erreur : c'est une version à vérifier, jamais remplacée en silence."""
    form = form_of(fid)
    getter = getter or _get
    raw = getter(_pdf_url(form, getter), MAX_PDF)
    if raw[:5] != b'%PDF-':
        raise Stop('formulaire_indisponible')
    sha = hashlib.sha256(raw).hexdigest()
    _cache(desk, form).write_bytes(raw)
    state = dict(desk.settings(SETTING, {}) or {})
    state[fid] = {'sha256': sha, 'le': date.today().isoformat(), 'etat': 'version_verifiee' if sha == form['sha256'] else 'version_a_verifier', 'confirme_par': ''}
    desk.setting(SETTING, state)
    desk.audit('formulaire5683_telecharge', {'id': fid, 'etat': state[fid]['etat']})
    return state[fid]


def confirm_version(desk, fid, owner):
    state = dict(desk.settings(SETTING, {}) or {})
    if fid not in state:
        raise Stop('formulaire_a_telecharger')
    state[fid] = {**state[fid], 'etat': 'version_confirmee', 'confirme_par': str(owner)}
    desk.setting(SETTING, state)
    desk.audit('formulaire5683_version', {'id': fid, 'owner': owner, 'sha256': state[fid]['sha256'][:16]})
    return {'message': 'Version confirmée pour ce formulaire.'}


def blank(desk, fid):
    """Vierge utilisable : présent et de version vérifiée ou confirmée par l'avocat."""
    form = form_of(fid)
    state = (desk.settings(SETTING, {}) or {}).get(fid)
    path = _cache(desk, form)
    if not state or not path.is_file():
        raise Stop('formulaire_a_telecharger')
    if state['etat'] == 'version_a_verifier':
        raise Stop('formulaire_version_a_verifier')
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != state['sha256']:
        raise Stop('formulaire_version_a_verifier')
    return form, raw


def fields(raw):
    """Champs réels, avec le libellé retrouvé d'après la position : texte le plus proche à gauche ou au-dessus du champ."""
    from ._vendor.pypdf import PdfReader
    reader = PdfReader(BytesIO(raw))
    if reader.is_encrypted:
        raise Stop('formulaire_chiffre')
    out, seen = [], set()
    for number, page in enumerate(reader.pages, 1):
        spans = []

        def visit(text, cm, tm, fd, size):
            if text.strip():
                spans.append((float(tm[4]), float(tm[5]), re.sub(r'\s+', ' ', text).strip()))
        page.extract_text(visitor_text=visit)
        for annot in page.get('/Annots') or []:
            widget = annot.get_object()
            if widget.get('/Subtype') != '/Widget':
                continue
            parent = widget.get('/Parent').get_object() if widget.get('/Parent') else {}
            name = _full_name(widget)
            kind = str(widget.get('/FT') or parent.get('/FT') or '')
            if not name or name in seen or kind not in ('/Tx', '/Btn', '/Ch'):
                continue
            seen.add(name)
            rect = [float(x) for x in widget.get('/Rect')]
            tip = str(widget.get('/TU') or parent.get('/TU') or '')
            out.append({'name': name, 'type': {'/Tx': 'texte', '/Btn': 'case', '/Ch': 'choix'}[kind], 'page': number, 'label': (tip or _nearest(spans, rect))[:160]})
    return out


def _full_name(widget):
    parts, node = [], widget
    while node is not None:
        if node.get('/T'):
            parts.append(str(node.get('/T')))
        parent = node.get('/Parent')
        node = parent.get_object() if parent else None
    return '.'.join(reversed(parts))


def _nearest(spans, rect):
    x, y = rect[0], (rect[1] + rect[3]) / 2
    best, score = '', 1e9
    for sx, sy, text in spans:
        if sx > rect[2] or len(text) < 3:
            continue
        dy, dx = abs(sy - y), max(0.0, x - sx)
        if sy < y - 8 or dy > 60:      # le libellé est sur la ligne du champ ou au-dessus, jamais nettement en dessous
            continue
        value = dy * 3 + dx * 0.2
        if value < score:
            best, score = text, value
    return best


def matter_values(desk, mid, extra=None):
    """Données du dossier, par clé connue : une valeur absente reste absente ; rien n'est supposé."""
    from . import modele5651
    matter = next((m for m in load_matters(desk.c) if m['id'] == mid), None)
    if not matter:
        raise Stop('dossier_inconnu')
    out = {'client_nom': matter.get('client_name') or '', 'reference_dossier': matter.get('reference') or matter['id'], 'cabinet_nom': (desk.c.get('cabinet') or {}).get('name') or ''}
    try:
        rows = modele5651.parties(desk, mid)
        adverse = next((p for p in rows if not p.get('client')), None)
        out['adverse_nom'] = adverse['display_name'] if adverse else ''
        ref = modele5651.reference_procedure(desk, mid)
        if ref:
            out.update(juridiction=ref.get('juridiction') or '', numero_rg=ref.get('rg') or '')
    except Exception:   # noqa: BLE001 — fiche du dossier pas encore construite : champs laissés vides
        pass
    out.update({k: str(v) for k, v in (extra or {}).items() if v not in (None, '')})
    return {k: v for k, v in out.items() if str(v).strip()}


def cession_values(desk, did):
    """Données d'une fiche de cession, reprises telles quelles, avec le décompte déterministe des droits."""
    from . import corporate5636 as co, operations5683 as ops
    dos = ops._row(desk, did)
    c = co.company(desk, dos['company'])
    d = dos['data']
    t = ops.taxes(desk, dos)
    price, qty = co._dec(d.get('prix_unitaire')), co._dec(d.get('nombre'))
    return dos['matter'], {'societe_nom': c['denomination'], 'societe_forme': c['forme'], 'societe_siren': c['siren'], 'societe_siege': c['siege'], 'societe_capital': c['capital'], 'cedant_nom': d.get('cedant'),
                           'cessionnaire_nom': d.get('cessionnaire_nom'), 'nombre_titres': d.get('nombre'), 'total_titres': ops.co.holdings(desk, dos['company'])[1] or '',
                           'prix_total': str(price * qty) if price is not None and qty is not None else '', 'date_cession': (d.get('dates') or {}).get('date_signature') or d.get('date_cession'),
                           'droits': t.get('droits') if t['etat'] == 'calcule' else ''}


def propose(rows, values):
    """Rapprochement déterministe par mots-clés : chaque proposition reste à relire ; un champ sans correspondance reste vide."""
    out = {}
    for row in rows:
        label = fold(row['label'])
        key = next((k for k, pattern in PATTERNS if re.search(pattern, label)), '')
        if key and row['type'] == 'texte' and values.get(key):
            out[row['name']] = {'cle': key, 'valeur': values[key], 'origine': 'mots-clés'}
    return out


def ai_mapping(model, rows, known, max_fields=120):
    """Champs non rapprochés : le modèle reçoit seulement les libellés et les noms de clés, jamais une valeur. Réponse hors contrat : une seule réparation,
    puis rien (SK10). Une correspondance vers une clé ou un champ inconnu est ignorée."""
    todo = [{'champ': r['name'], 'libelle': r['label']} for r in rows if r['type'] == 'texte' and r['label'] and r['name'] not in known][:max_fields]
    if not todo:
        return {}
    keys = {k: v for k, v in KEYS.items()}
    system = ('Associe chaque champ d’un formulaire administratif français à une clé de la liste. Réponds uniquement par un objet JSON {"champ": "clé"}. '
              'Laisse de côté tout champ sans clé évidente. N’invente aucune clé.')
    ask = json.dumps({'cles': keys, 'champs': todo}, ensure_ascii=False)
    messages = [{'role': 'system', 'content': system}, {'role': 'user', 'content': ask}]
    names = {t['champ'] for t in todo}
    for attempt in (0, 1):
        raw = str(model.complete(messages, temperature=0, max_tokens=2000) or '')
        try:
            data = json.loads(raw[raw.index('{'):raw.rindex('}') + 1])
            if isinstance(data, dict):
                return {str(k): str(v) for k, v in data.items() if str(k) in names and str(v) in keys}
        except ValueError:
            pass
        messages = messages + [{'role': 'assistant', 'content': raw[:2000]}, {'role': 'user', 'content': 'Réponse illisible : renvoie uniquement l’objet JSON demandé.'}]
    return {}


def fill(raw, values):
    """Copie remplie : seuls les champs existants et autorisés sont écrits ; l'affichage est recalculé par le lecteur. Retourne (octets, écrits, vides)."""
    from ._vendor.pypdf import PdfReader, PdfWriter
    from ._vendor.pypdf.generic import BooleanObject, DictionaryObject, NameObject
    rows = fields(raw)
    known = {r['name']: r for r in rows}
    wanted = {k: str(v) for k, v in values.items() if k in known and known[k]['type'] == 'texte' and str(v).strip()}
    writer = PdfWriter(clone_from=PdfReader(BytesIO(raw)))
    acro = writer._root_object.get('/AcroForm')
    if acro is not None and '/DR' not in acro.get_object():      # formulaire sans table de polices : pypdf en a besoin pour écrire la valeur
        acro.get_object()[NameObject('/DR')] = DictionaryObject()
    for page in writer.pages:
        writer.update_page_form_field_values(page, wanted, auto_regenerate=False)
    writer.set_need_appearances_writer(True)
    if acro is not None:
        acro.get_object()[NameObject('/NeedAppearances')] = BooleanObject(True)
    buffer = BytesIO()
    writer.write(buffer)
    return buffer.getvalue(), sorted(wanted), sorted(r['name'] for r in rows if r['name'] not in wanted)


def data_sheet(form, values):
    """PDF plat : fiche des données à recopier, sans imiter le formulaire. Word, modifiable."""
    from .document_projects import _blank_docx, _docx
    lines = ['# %s — données à recopier' % form['numero'], form['titre'], '',
             'Ce document n’est pas le formulaire officiel : il rassemble les données du dossier pour les recopier dans le formulaire.']
    if form.get('service_guide'):
        lines.append('Service officiel guidé : ' + form['service_guide'])
    lines += ['Formulaire officiel : ' + form['page'], '', '# Données']
    lines += ['%s : %s' % (KEYS.get(k, k), v) for k, v in values.items()] or ['Aucune donnée disponible dans le dossier.']
    lines += ['', 'Toute donnée manquante reste à compléter à la main.']
    return _docx(_blank_docx(), [(x.lstrip('# '), x.startswith('# ')) for x in lines])


def _folder(desk, mid, client):
    matter = next((m for m in load_matters(desk.c) if m['id'] == mid), None)
    if not matter:
        raise Stop('dossier_inconnu')
    folder = matter['path'].rstrip('/') + '/FORMULAIRES'
    client.ensure_folder(folder, matter['path'])
    return folder


def _put(client, path, raw, kind):
    stem, ext = path.rsplit('.', 1)
    for n in range(1, 40):
        target = path if n == 1 else '%s (%d).%s' % (stem, n, ext)
        try:
            client.put_file(target, raw, kind)
            return target
        except Stop as exc:
            if str(exc) != 'http_412':
                raise
    raise Stop('fichier_nom_indisponible')


def _depot(desk, client, form, fid, mid, owner, path, raw, kind):
    """5.6.89 : réservation au registre commun, dépôt exclusif, relecture. Un formulaire préparé reste à relire et n'est déposé nulle part."""
    from . import livrables5689
    sortie = livrables5689.Sortie(desk, 'formulaires5683', '%s:%s' % (fid, mid), uuid.uuid4().hex, matter=mid, title=str(form.get('titre') or form.get('nom') or fid), kind='formulaire', path=path, mime=kind, owner=owner,
                                  provenance={'producteur': 'formulaires5683', 'formulaire': fid, 'millesime': form.get('millesime', '')}, reserve_note='Formulaire à relire avant usage.')
    target = _put(client, path, raw, kind)
    sortie.constater(client, target, raw)
    return target


def generate(desk, data, owner, client=None):
    """Dépose la copie remplie ou la fiche de données dans le dossier. Le vierge n'est pas modifié ; rien n'est déposé à une administration."""
    from .dav import DAV
    fid = str(data.get('formulaire') or '')
    mid = str(data.get('matter') or '')
    form = form_of(fid)
    dav = client or DAV(desk.c.get('nextcloud_documents') or desk.c['nextcloud'])
    extra = {}
    if str(data.get('dossier') or ''):
        mid, extra = cession_values(desk, str(data['dossier']))
    values = matter_values(desk, mid, extra)
    stem = re.sub(r'[\\/:*?"<>|]', '_', '%s - %s' % (date.today().isoformat(), form['numero']))
    if form['format'] == 'plat':
        try:   # 5.6.119 (lot C, C4) : zones validées pour ce millésime : surimpression sur une copie du vierge
            vierge = blank(desk, fid)[1]
        except Stop:
            vierge = None
        gardees = zones_validees(desk, vierge) if vierge else []
        if gardees:
            raw, written, empty = remplir_par_zones(vierge, gardees, values)
            path = _depot(desk, dav, form, fid, mid, owner, '%s/%s.pdf' % (_folder(desk, mid, dav), stem), raw, 'application/pdf')
            desk.audit('formulaire56119_surimpression', {'id': fid, 'matter': mid, 'owner': owner, 'ecrits': len(written), 'vides': len(empty)})
            return {'path': path, 'format': 'zones', 'ecrits': len(written), 'vides': len(empty),
                    'message': '%d zone(s) remplie(s) par surimpression, %d laissée(s) vide(s) : relisez le formulaire avant usage.' % (len(written), len(empty))}
        raw = data_sheet(form, values)
        path = _depot(desk, dav, form, fid, mid, owner, '%s/%s - données à recopier.docx' % (_folder(desk, mid, dav), stem), raw, 'application/vnd.openxmlformats-officedocument.wordprocessingml.document')
        desk.audit('formulaire5683_fiche', {'id': fid, 'matter': mid, 'owner': owner})
        return {'path': path, 'format': 'plat', 'message': 'PDF sans champs : fiche des données à recopier déposée dans le dossier.', 'service_guide': form.get('service_guide', '')}
    form, blank_raw = blank(desk, fid)
    rows = fields(blank_raw)
    chosen = {str(k)[6:]: str(v) for k, v in data.items() if str(k).startswith('champ:')}
    if not chosen:
        chosen = {k: v['valeur'] for k, v in propose(rows, values).items()}
        if str(data.get('ia') or '') in ('1', 'on', 'true', 'True'):      # demandé par l'utilisateur : libellés seulement, puis valeurs du dossier ici
            from .docrequest520 import _model
            for name, key in ai_mapping(_model(desk, mid), rows, chosen).items():
                if values.get(key):
                    chosen[name] = values[key]
    raw, written, empty = fill(blank_raw, chosen)
    path = _depot(desk, dav, form, fid, mid, owner, '%s/%s.pdf' % (_folder(desk, mid, dav), stem), raw, 'application/pdf')
    desk.audit('formulaire5683_rempli', {'id': fid, 'matter': mid, 'owner': owner, 'ecrits': len(written), 'vides': len(empty)})
    return {'path': path, 'format': 'champs', 'ecrits': len(written), 'vides': len(empty), 'message': '%d champ(s) remplis, %d laissés vides : relisez le formulaire avant usage.' % (len(written), len(empty))}


STATES = {'version_verifiee': 'Version vérifiée', 'version_a_verifier': 'Version à vérifier', 'version_confirmee': 'Version confirmée par l’avocat'}


def _zones_connues(desk, fid):
    try:
        return bool(zones_validees(desk, blank(desk, fid)[1]))
    except Stop:
        return False


def page_html(desk, prefix, args, role='avocat'):
    if str((args or {}).get('zones') or ''):       # 5.6.119 (lot C, C4) : écran des zones d'un formulaire sans champs
        return ecran_zones_html(desk, prefix, str(args['zones']))
    cat = catalogue()
    state = desk.settings(SETTING, {}) or {}
    matters = sorted(((m['id'], m.get('client_name') or m['id']) for m in load_matters(desk.c)), key=lambda x: x[1].casefold())
    options = ''.join('<option value="%s">%s</option>' % (e(k, quote=True), e(v)) for k, v in matters)
    cards = ''
    for f in cat['formulaires']:
        st = state.get(f['id']) or {}
        label = STATES.get(st.get('etat'), 'À télécharger')
        ident = '<input type="hidden" name="formulaire" value="%s">' % e(f['id'], quote=True)
        zk = f['format'] == 'plat' and st.get('etat') in ('version_verifiee', 'version_confirmee') and _zones_connues(desk, f['id'])
        actions = '<form class="m5-form m5-inline" data-api="m5683/formulaire/telecharger" data-reload="1">%s<button class="ax-btn ghost" type="submit">Télécharger depuis le site officiel</button></form>' % ident
        if st.get('etat') == 'version_a_verifier':
            actions += ('<form class="m5-form m5-inline" data-api="m5683/formulaire/confirmer" data-reload="1">%s<button class="ax-btn ghost" type="submit">Confirmer cette version</button></form>' % ident)
        actions += ('<form class="m5-form m5-inline" data-api="m5683/formulaire/generer">%s<label>Dossier<select name="matter" required>%s</select></label>%s<button class="ax-btn" type="submit">%s</button></form>' % (
            ident, options, '' if f['format'] == 'plat' else '<label class="e5636-switch"><input type="checkbox" name="ia" value="1"> Compléter avec l’IA (elle ne reçoit que les libellés)</label>',
            'Préparer la fiche de données' if f['format'] == 'plat' and not zk else 'Remplir depuis le dossier'))
        if f['format'] == 'plat' and st.get('etat') in ('version_verifiee', 'version_confirmee'):   # 5.6.119 (lot C, C4) : zones d'un PDF sans champs
            actions += '<a class="ax-btn ghost f119-lien" href="%s">%s</a>' % (e(prefix + '/formulaires?zones=' + f['id'], quote=True),
                                                                          'Ajuster les zones' if zk else 'Repérer les zones à remplir')
        guide = ' · <a href="%s" target="_blank" rel="noopener noreferrer">Service officiel guidé</a>' % e(f['service_guide'], quote=True) if f.get('service_guide') else ''
        cards += ('<li class="ax-card o83-form"><h3>%s <small>%s</small></h3><p>%s</p><p class="ax-muted">%s · %s · relevé le %s · <a href="%s" target="_blank" rel="noopener noreferrer">Fiche officielle</a>%s</p>'
                  '<p class="ax-muted">%s</p>%s</li>') % (
            e(f['numero']), e(' '.join(x for x in (f['cerfa'], f['millesime']) if x)), e(f['titre']), e(label), 'champs remplissables' if f['format'] == 'champs' else 'PDF sans champs : fiche de données à recopier',
            e(f['releve_le']), e(f['page'], quote=True), guide, e(f['applicabilite']), actions)
    missing = ''.join('<li><strong>%s</strong> : %s</li>' % (e(x['demande']), e(x['note'])) for x in cat['non_identifies'])
    return ('<div class="o83"><h1>Formulaires officiels</h1><p class="ax-muted">Remplissage depuis les données du dossier, sur une copie déposée dans le dossier. Relecture obligatoire : rien n’est transmis à '
            'une administration.</p><ul class="o83-forms">%s</ul><section class="ax-card"><h2>Formulaires non identifiés</h2><ul>%s</ul></section></div>') % (cards, missing)


# ================================================================================================ 5.6.119 (lot C, C4)
# Formulaires PDF sans champs remplissables : zones repérées dans le dessin de la page (cadres, lignes de saisie, cases) et le texte voisin
# (libellés), proposées à l'avocat qui les ajuste sur l'aperçu et les valide UNE FOIS PAR MILLÉSIME (zones gardées avec l'empreinte du PDF) ;
# remplissage par surimpression sur une copie (le vierge n'est jamais modifié). Aucun modèle ni moteur chargé depuis un CDN (aperçu : PDF.js
# embarqué). Pas d'OCR : un PDF fait d'images n'a ni tracé ni texte, il est signalé et reste sur la fiche de données à recopier.
MESSAGES = {
    'formulaire_inconnu': 'Formulaire inconnu.',
    'formulaire_a_telecharger': 'Téléchargez d’abord le formulaire depuis le site officiel.',
    'formulaire_version_a_verifier': 'Version du formulaire à vérifier : confirmez-la avant usage.',
    'formulaire_chiffre': 'Ce PDF est protégé : ses zones ne peuvent pas être repérées.',
    'formulaire_a_champs': 'Ce formulaire a déjà des champs remplissables : les zones ne servent qu’aux PDF sans champs.',
    'zones_invalides': 'Zones invalides : vérifiez la page, la position et la taille de chaque zone.',
    'zones_absentes': 'Aucune zone à valider : gardez au moins une zone.',
    'formulaire_image': 'Ce PDF est fait d’images (aucun tracé ni texte lisible) : remplissez la fiche des données à recopier.',
}
ZONES = 'formulaires5683:zones'
MAX_ZONES = 400
CASE = (5.0, 18.0)            # côté d'une case à cocher, en points
HAUTEUR_CADRE = (8.0, 48.0)   # hauteur d'un cadre de saisie
LIGNE_MIN = 36.0              # longueur minimale d'une ligne de saisie
HAUTEUR_LIGNE = 13.0          # zone posée au-dessus d'une ligne de saisie


def _mul(a, b):
    return [a[0] * b[0] + a[1] * b[2], a[0] * b[1] + a[1] * b[3], a[2] * b[0] + a[3] * b[2], a[2] * b[1] + a[3] * b[3],
            a[4] * b[0] + a[5] * b[2] + b[4], a[4] * b[1] + a[5] * b[3] + b[5]]


def _pt(m, x, y):
    return m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]


def _rect(m, x, y, w, h):
    xs, ys = zip(*(_pt(m, a, b) for a, b in ((x, y), (x + w, y), (x, y + h), (x + w, y + h))))
    return [min(xs), min(ys), max(xs), max(ys)]


def _traces(page):
    """Rectangles et segments tracés (peints : S, s, f, F, f*, B, b…), dans le repère de la page."""
    try:
        contenu = page.get_contents()
        ops = contenu.operations if contenu is not None else []
    except Exception:   # noqa: BLE001 — contenu illisible : aucune zone
        return [], []
    pile, ctm = [], [1.0, 0.0, 0.0, 1.0, 0.0, 0.0]
    rects, segs, courant, chemin = [], [], None, []
    for operandes, op in ops:
        op = op.decode('latin-1') if isinstance(op, bytes) else str(op)
        try:
            if op == 'q':
                pile.append(list(ctm))
            elif op == 'Q':
                ctm = pile.pop() if pile else ctm
            elif op == 'cm' and len(operandes) == 6:
                ctm = _mul([float(v) for v in operandes], ctm)
            elif op == 're' and len(operandes) == 4:
                chemin.append(('re', _rect(ctm, *[float(v) for v in operandes])))
            elif op == 'm' and len(operandes) == 2:
                courant = _pt(ctm, float(operandes[0]), float(operandes[1]))
            elif op == 'l' and len(operandes) == 2 and courant is not None:
                fin = _pt(ctm, float(operandes[0]), float(operandes[1]))
                chemin.append(('l', (courant, fin)))
                courant = fin
            elif op in ('S', 's', 'f', 'F', 'f*', 'B', 'B*', 'b', 'b*'):
                for genre, valeur in chemin:
                    (rects if genre == 're' else segs).append(valeur)
                chemin, courant = [], None
            elif op == 'n':
                chemin, courant = [], None
        except (TypeError, ValueError, IndexError):
            chemin, courant = [], None
    return rects, segs


def _spans(page):
    """Texte de la page et sa position. Particularité de pypdf : un texte qui suit un autre sur la même ligne arrive sans position, la
    position venant au rappel suivant (texte vide) : il est alors placé à cette position."""
    spans, attente = [], []

    def visit(text, cm, tm, fd, size):
        m = _mul([float(v) for v in tm], [float(v) for v in cm])
        place = bool(float(tm[4]) or float(tm[5]))
        if text.strip() and place:
            spans.append((m[4], m[5], re.sub(r'\s+', ' ', text).strip()))
        elif text.strip():
            attente[:] = [text]
        elif attente and place:
            spans.append((m[4], m[5], re.sub(r'\s+', ' ', attente[0]).strip()))
            attente[:] = []
    try:
        page.extract_text(visitor_text=visit)
    except Exception:   # noqa: BLE001
        pass
    return spans


def _libelle(spans, rect, case=False):
    """Case : le texte à sa droite, sur la même ligne ; cadre ou ligne : le texte à gauche ou juste au-dessus (comme ``_nearest``)."""
    if case:
        y = (rect[1] + rect[3]) / 2
        proches = [(sx - rect[2], t) for sx, sy, t in spans if sx >= rect[2] - 1 and abs(sy - y) <= 8 and len(t) >= 2]
        return min(proches)[1][:160] if proches else ''
    return _nearest(spans, rect)[:160]


def _chevauche(a, b):
    ix = min(a[2], b[2]) - max(a[0], b[0])
    iy = min(a[3], b[3]) - max(a[1], b[1])
    if ix <= 0 or iy <= 0:
        return False
    return ix * iy >= 0.6 * min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1]))


def zones(raw):
    """Zones proposées pour un PDF SANS champs : [{'id', 'page', 'type' ('texte' | 'case'), 'rect' [x0, y0, x1, y1] en points, 'label'}]."""
    from ._vendor.pypdf import PdfReader
    reader = PdfReader(BytesIO(raw))
    if reader.is_encrypted:
        raise Stop('formulaire_chiffre')
    out = []
    for numero, page in enumerate(reader.pages, 1):
        rects, segs = _traces(page)
        spans = _spans(page)
        trouvees = []
        for r in rects:
            w, h = r[2] - r[0], r[3] - r[1]
            if CASE[0] <= w <= CASE[1] and CASE[0] <= h <= CASE[1] and abs(w - h) <= 3:
                trouvees.append(('case', r))
            elif w >= 30 and HAUTEUR_CADRE[0] <= h <= HAUTEUR_CADRE[1]:
                trouvees.append(('texte', r))
        for (x1, y1), (x2, y2) in segs:
            if abs(y1 - y2) <= 0.8 and abs(x2 - x1) >= LIGNE_MIN:
                y = min(y1, y2)
                trouvees.append(('texte', [min(x1, x2), y + 0.5, max(x1, x2), y + HAUTEUR_LIGNE]))
        gardees = []
        for genre, r in sorted(trouvees, key=lambda t: (-t[1][3], t[1][0])):      # de haut en bas, de gauche à droite
            if any(_chevauche(r, g[1]) for g in gardees):
                continue                                   # bord d'un cadre déjà retenu (ligne du bas, double trait)
            gardees.append((genre, r))
        for genre, r in gardees:
            out.append({'id': 'z%d' % (len(out) + 1), 'page': numero, 'type': genre, 'rect': [round(v, 1) for v in r],
                        'label': _libelle(spans, r, genre == 'case')})
            if len(out) >= MAX_ZONES:
                return out
    return out


def pages_du_pdf(raw):
    from ._vendor.pypdf import PdfReader
    reader = PdfReader(BytesIO(raw))
    return [{'numero': i, 'largeur': float(p.mediabox.width), 'hauteur': float(p.mediabox.height)} for i, p in enumerate(reader.pages, 1)]


def _est_image(raw):
    """PDF sans aucun tracé ni texte : vraisemblablement une numérisation (OCR non fait ici)."""
    from ._vendor.pypdf import PdfReader
    for page in PdfReader(BytesIO(raw)).pages:
        rects, segs = _traces(page)
        if rects or segs or _spans(page):
            return False
    return True


def cle_proposee(label):
    """Donnée du dossier proposée pour une zone d'après son libellé (mêmes motifs que les champs ; rien sinon)."""
    f = fold(label or '')
    return next((k for k, rx in PATTERNS if re.search(rx, f)), '') or next((k for k, v in KEYS.items() if fold(v) in f), '')


def zones_du_formulaire(desk, fid):
    """Ce que montre l'écran des zones : zones validées pour CE millésime (empreinte du vierge), sinon zones proposées."""
    form, raw = blank(desk, fid)
    if form['format'] != 'plat' and fields(raw):
        raise Stop('formulaire_a_champs')
    sha = hashlib.sha256(raw).hexdigest()
    gardees = (desk.settings(ZONES, {}) or {}).get(sha)
    if gardees:
        return {'formulaire': fid, 'sha256': sha, 'millesime': form.get('millesime', ''), 'pages': pages_du_pdf(raw), 'zones': gardees['zones'],
                'validees': True, 'valide_par': gardees['valide_par'], 'valide_le': gardees['valide_le'], 'image': False}
    proposees = zones(raw)
    for z in proposees:
        z['cle'] = cle_proposee(z['label'])
    return {'formulaire': fid, 'sha256': sha, 'millesime': form.get('millesime', ''), 'pages': pages_du_pdf(raw), 'zones': proposees,
            'validees': False, 'valide_par': '', 'valide_le': '', 'image': not proposees and _est_image(raw)}


def valider_zones(desk, fid, zones_ajustees, owner):
    """Zones ajustées par l'avocat, gardées avec l'empreinte du vierge : valables pour ce millésime (un nouveau PDF les redemande)."""
    form, raw = blank(desk, fid)
    sha = hashlib.sha256(raw).hexdigest()
    pages = {p['numero']: p for p in pages_du_pdf(raw)}
    propres = []
    for z in list(zones_ajustees or [])[:MAX_ZONES]:
        try:
            page = int(z.get('page'))
            x0, y0, x1, y1 = (float(v) for v in z.get('rect'))
        except (TypeError, ValueError, AttributeError):
            raise Stop('zones_invalides') from None
        p = pages.get(page)
        if not p or not (0 <= x0 < x1 <= p['largeur'] + 0.5 and 0 <= y0 < y1 <= p['hauteur'] + 0.5) or x1 - x0 < 3 or y1 - y0 < 3:
            raise Stop('zones_invalides')
        genre = 'case' if z.get('type') == 'case' else 'texte'
        cle = str(z.get('cle') or '')
        propres.append({'id': 'z%d' % (len(propres) + 1), 'page': page, 'type': genre, 'rect': [round(x0, 1), round(y0, 1), round(x1, 1), round(y1, 1)],
                        'label': re.sub(r'\s+', ' ', str(z.get('label') or '')).strip()[:160], 'cle': cle if cle in KEYS else ''})
    if not propres:
        raise Stop('zones_absentes')
    etat = dict(desk.settings(ZONES, {}) or {})
    etat[sha] = {'formulaire': fid, 'millesime': form.get('millesime', ''), 'zones': propres, 'valide_par': str(owner)[:160],
                 'valide_le': date.today().isoformat()}
    desk.setting(ZONES, etat)
    desk.audit('formulaire56119_zones', {'id': fid, 'zones': len(propres), 'sha256': sha[:16]})
    return {'zones': len(propres), 'message': '%d zone(s) validée(s) pour ce millésime du formulaire.' % len(propres)}


def _pdf_texte(texte):
    brut = str(texte).encode('cp1252', 'replace')
    return b'(' + brut.replace(b'\\', b'\\\\').replace(b'(', b'\\(').replace(b')', b'\\)').replace(b'\r', b' ').replace(b'\n', b' ') + b')'


def remplir_par_zones(raw, zones_validees, valeurs):
    """Copie surimprimée : texte dans les zones « texte », croix dans les cases demandées. Rend (octets, écrites, vides)."""
    from ._vendor.pypdf import PdfReader, PdfWriter
    from ._vendor.pypdf.generic import ArrayObject, DecodedStreamObject, DictionaryObject, NameObject
    writer = PdfWriter(clone_from=PdfReader(BytesIO(raw)))
    par_page, ecrites, vides = {}, [], []
    for z in zones_validees:
        v = valeurs.get(z['id'])
        if v is None and z.get('cle'):
            v = valeurs.get(z['cle'])
        v = '' if v is None else str(v).strip()
        if not v or (z['type'] == 'case' and v.lower() not in ('1', 'oui', 'x', 'true', 'on')):
            vides.append(z['id'])
            continue
        x0, y0, x1, y1 = z['rect']
        if z['type'] == 'case':
            taille = max(6.0, min(12.0, (y1 - y0) * 0.9))
            ligne = b'BT /F119 %.1f Tf %.1f %.1f Td (X) Tj ET' % (taille, x0 + (x1 - x0 - taille * 0.6) / 2, y0 + (y1 - y0 - taille * 0.7) / 2)
        else:
            taille = max(6.0, min(10.0, (y1 - y0) * 0.7))
            largeur = max(1, int((x1 - x0 - 4) / (taille * 0.5)))     # coupe prudente : le texte ne sort pas de la zone
            ligne = b'BT /F119 %.1f Tf %.1f %.1f Td %s Tj ET' % (taille, x0 + 2, y0 + max(1.5, (y1 - y0 - taille) / 2), _pdf_texte(v[:largeur]))
        par_page.setdefault(z['page'], []).append(ligne)
        ecrites.append(z['id'])
    for numero, lignes in par_page.items():
        page = writer.pages[numero - 1]
        flux = DecodedStreamObject()
        flux.set_data(b'q 0 0 0.55 rg ' + b' '.join(lignes) + b' Q')
        ressources = page.get('/Resources')
        ressources = ressources.get_object() if ressources is not None else DictionaryObject()
        polices = ressources.get('/Font')
        polices = polices.get_object() if polices is not None else DictionaryObject()
        polices[NameObject('/F119')] = DictionaryObject({NameObject('/Type'): NameObject('/Font'), NameObject('/Subtype'): NameObject('/Type1'),
                                                        NameObject('/BaseFont'): NameObject('/Helvetica'), NameObject('/Encoding'): NameObject('/WinAnsiEncoding')})
        ressources[NameObject('/Font')] = polices
        page[NameObject('/Resources')] = ressources
        contenus = page.get('/Contents')
        tableau = ArrayObject()
        if contenus is not None:
            obj = contenus.get_object()
            if isinstance(obj, ArrayObject):
                tableau.extend(obj)
            else:
                tableau.append(contenus if hasattr(contenus, 'idnum') else writer._add_object(obj))
        tableau.append(writer._add_object(flux))
        page[NameObject('/Contents')] = tableau
    sortie = BytesIO()
    writer.write(sortie)
    return sortie.getvalue(), ecrites, vides


def zones_validees(desk, raw):
    return ((desk.settings(ZONES, {}) or {}).get(hashlib.sha256(raw).hexdigest()) or {}).get('zones') or []


def ecran_zones_html(desk, prefix, fid):
    """Écran « Zones du formulaire » : aperçu (PDF.js embarqué) avec les zones superposées, déplaçables ; tableau des zones modifiable ;
    « Valider ces zones ». Lisible sans script : le tableau suffit à ajuster et valider."""
    form = form_of(fid)
    try:
        z = zones_du_formulaire(desk, fid)
    except Stop as ex:
        code = str(ex)
        return ('<div class="o83 f119-zones"><h1>Zones du formulaire %s</h1><p class="ax-alerte" role="alert">%s</p><p><a href="%s">Retour aux formulaires</a></p></div>') % (
            e(form['numero']), e(MESSAGES.get(code, code)), e(prefix + '/formulaires', quote=True))
    options = lambda cle: '<option value="">— aucune —</option>' + ''.join('<option value="%s"%s>%s</option>' % (e(k, quote=True), ' selected' if k == cle else '', e(v)) for k, v in KEYS.items())
    lignes = ''
    for x in z['zones']:
        r = x['rect']
        champ = lambda nom, libelle, valeur, attrs='': '<label class="f119-champ"><span>%s</span><input name="%s" value="%s"%s></label>' % (
            libelle, nom, e(str(valeur), quote=True), attrs)
        lignes += ('<div class="f119-ligne" role="group" aria-label="Zone %s" data-f119-zone="%s"><label class="f119-champ f119-garder"><input type="checkbox" name="garder" checked>'
                   '<span>Garder %s</span></label>%s<label class="f119-champ"><span>Donnée du dossier</span><select name="cle" data-c5670="1">%s</select></label>'
                   '<label class="f119-champ"><span>Type</span><select name="type" data-c5670="1"><option value="texte"%s>Texte</option><option value="case"%s>Case</option></select></label>'
                   '%s%s</div>') % (
            e(x['id'], quote=True), e(x['id'], quote=True), e(x['id']), champ('label', 'Libellé', x.get('label') or ''), options(x.get('cle') or ''),
            ' selected' if x['type'] == 'texte' else '', ' selected' if x['type'] == 'case' else '',
            champ('page', 'Page', int(x['page']), ' type="number" min="1" step="1"'),
            ''.join(champ(n, l, r[i], ' type="number" step="any"') for i, (n, l) in enumerate((('x0', 'Gauche'), ('y0', 'Bas'), ('x1', 'Droite'), ('y1', 'Haut')))))
    etat = ('Zones validées pour ce millésime par %s le %s : elles servent au remplissage. Vous pouvez les ajuster et valider de nouveau.' % (z['valide_par'], z['valide_le'])
            if z['validees'] else 'Zones repérées dans le dessin du formulaire : ajustez-les sur l’aperçu, puis validez. La validation vaut pour ce millésime.')
    if z['image']:
        etat = MESSAGES['formulaire_image']
    return ('<div class="o83 f119-zones" id="f119-zones" data-formulaire="%s" data-pages="%s"><h1>Zones du formulaire %s</h1><p class="ax-muted">%s</p>'
            '<p class="ax-muted" role="status" id="f119-etat">%s</p><div class="f119-apercu" id="f119-apercu" aria-label="Aperçu du formulaire"></div>'
            '<form id="f119-form" class="f119-form" data-f119-api="m5683/formulaire/zones"><input type="hidden" name="formulaire" value="%s">'
            '<h2 class="f119-titre">%d zone(s)</h2><p class="ax-muted">Positions en points depuis le coin bas gauche de la page.</p><div class="f119-tableau">%s</div>'
            '<button class="ax-btn" type="submit">Valider ces zones</button><p class="m5-status" role="status"></p></form>'
            '<p><a href="%s">Retour aux formulaires</a></p></div><script defer src="%s"></script>') % (
        e(fid, quote=True), e(json.dumps(z['pages']), quote=True), e(form['numero']), e(form['titre']), e(etat), e(fid, quote=True), len(z['zones']), lignes,
        e(prefix + '/formulaires', quote=True), e(prefix + '/static/v56119-formulaires.js', quote=True))
