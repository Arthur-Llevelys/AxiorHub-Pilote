"""5.6.129 (lot A2) : reliquats de la configuration intelligente — papier du cabinet, Canada hors Québec, barème, identifiants canadiens.

Aucun second moteur : les valeurs relevées ici entrent dans le registre des candidats du lot A (``configuration56128_candidats``), prennent
les mêmes cinq états (``configuration56128.ligne_revue`` : identifié, vérifié par source, contradictoire, manquant, validé), et passent par
les mêmes gestes « Retenir » et « Écarter » (``configuration56128.valider`` et ``rejeter``, mêmes routes). Ce module n'ajoute que des
champs, leur relevé par le CODE et l'écriture dans leur lieu d'origine, par la fonction existante de ce lieu :

- **A2-1 et A2-4, Canada** (``canada56129``) : province d'exercice, ordre professionnel, numéro de membre, NEQ, NE fédéral, numéro de
  Corporations Canada, TPS, TVQ, TVH → profil du cabinet Québec/Canada (``profil56120.ecrire_valeur_cabinet`` : administrateur, version,
  journal). Format de numéro atypique : « à vérifier », jamais « invalide ». Sources officielles des ordres : liens « [à vérifier] ».
- **A2-2, papier du cabinet** : logo et signature relevés dans un DOCX (images de l'en-tête et du pied ; image nommée « signature » ou
  placée en fin de document ; image en tête du corps), un PDF (première image JPEG de la première page, par le lecteur PDF déjà embarqué :
  position non contrôlée, dit) ou une image déposée dont le nom dit « logo » ou « signature » → ``style56128.retenir_image``.
  PNG et JPEG seulement ; un document à macros n'est pas ouvert.
- **A2-3, barème** : taux horaire, forfaits et frais relevés dans un devis ou une convention d'honoraires (document reconnu à son titre)
  → barème des diligences de la fiche de facturation (``facturation56121.enregistrer_bareme`` : avocat ou administrateur, journal du
  barème). Jamais écrit sans « Retenir » ; un montant TTC, une autre devise que celle du cabinet ou un barème encore « à confirmer » sont
  refusés à l'écriture, avec la raison.

Le contenu d'un document est une DONNÉE : seules des expressions du code y relèvent des valeurs, aucune phrase n'y est suivie, aucune IA
n'intervient dans ce relevé. Lecture sur ce poste uniquement, aucun réseau.
"""
import base64
import io
import posixpath
import re
import zipfile
from html import escape as e

from . import canada56129 as CA
from .common import Stop, fold


PAPIER = {'papier_logo': ('Logo du cabinet', 'papier', 'logo'), 'papier_signature': ('Signature', 'papier', 'signature')}
CANADA = {
    'ca_province': ('Province ou territoire d’exercice', 'profil_ca', 'province'),
    'ca_ordre': ('Ordre professionnel de l’avocat', 'profil_ca', 'ordre'),
    'ca_numero_membre': ('Numéro de membre de l’ordre', 'profil_ca', 'numero_membre'),
    'ca_neq': ('NEQ (Registraire des entreprises du Québec)', 'profil_ca', 'ident:neq'),
    'ca_ne_federal': ('NE fédéral (Agence du revenu du Canada)', 'profil_ca', 'ident:ne_federal'),
    'ca_corporations_canada': ('Numéro de société (Corporations Canada)', 'profil_ca', 'ident:corporations_canada'),
    'ca_tps': ('Inscription à la TPS', 'profil_ca', 'tps'), 'ca_tvq': ('Inscription à la TVQ', 'profil_ca', 'tvq'),
    'ca_tvh': ('Inscription à la TVH', 'profil_ca', 'tvh'),
}
TAUX = 'bareme_taux_horaire'
BAREME = {TAUX: ('Taux horaire par défaut (barème)', 'bareme', 'taux')}
DYNAMIQUES = {'bareme_forfait:': ('Forfait', 'forfait'), 'bareme_frais:': ('Frais', 'frais')}
CHAMPS = dict(PAPIER, **CANADA, **BAREME)

MESSAGES = {
    'image_introuvable': 'Image introuvable : déposez de nouveau le document.',
    'bareme_montant_ttc': 'Montant toutes taxes comprises : le barème est tenu hors taxes. Saisissez le montant HT dans le barème.',
    'bareme_devise_differente': 'Ce montant n’est pas dans la devise du cabinet : il n’est pas repris tel quel.',
    'bareme_a_confirmer': 'Le barème du cabinet n’est pas encore confirmé : vérifiez-le et enregistrez-le une première fois (Facturation › '
                          'Barème des diligences), puis retenez cette valeur.',
    'bareme_vide': 'Le barème du cabinet ne compte encore aucune diligence : ajoutez-en une avant de fixer le taux horaire.',
    'profil_role_insuffisant': 'Le profil du cabinet (Québec et Canada) est réservé à l’administrateur.',
    'profil_avocat_nom_requis': 'Retenez d’abord le prénom et le nom de l’avocat : l’ordre et le numéro de membre se rangent sur sa ligne.',
    'champs_invalides': 'Le profil du cabinet refuse cette valeur : ouvrez Paramètres › Cabinet › Profil du cabinet.',
    'fa56121_bareme_invalide': 'Le barème refuse cette valeur : ouvrez Facturation › Barème des diligences.',
    'fa56121_role_insuffisant': 'Le barème est une décision de l’avocat ou de l’administrateur.',
    'papier_image_refusee': 'Seules les images PNG ou JPEG sont reprises pour le papier du cabinet.',
    'papier_image_trop_lourde': 'Image trop lourde pour le papier du cabinet (1 Mo au plus).',
}
MAX_APERCU = 300_000
MAX_PARTIE = 5_000_000


def spec(champ):
    """(libellé, lieu, clé) d'un champ du lot A2 ; les forfaits et frais du barème sont des champs nommés d'après leur libellé."""
    champ = str(champ or '')
    if champ in CHAMPS:
        return CHAMPS[champ]
    for prefixe, (lib, cle) in DYNAMIQUES.items():
        if champ.startswith(prefixe) and 2 <= len(champ[len(prefixe):]) <= 80:
            return ('%s : %s' % (lib, champ[len(prefixe):]), 'bareme', cle)
    return None


def ensure_schema(desk):
    """Tables du registre (candidats, valeurs validées, images en attente) : celles de ``configuration56128``, déclarées à l'export."""
    from .configuration56128 import ensure_schema as schema
    schema(desk)


# ================================================================================================ A2-2 papier du cabinet
def _garder_image(desk, octets):
    """Image mise de côté jusqu'au choix de l'avocat ; rend la valeur du candidat (``image:<empreinte>``) ou None si refusée."""
    from .style56128 import MAX_IMAGE, empreinte_image, type_image
    octets = bytes(octets or b'')
    mime = type_image(octets)
    if not mime or len(octets) > MAX_IMAGE:
        return None
    emp = empreinte_image(octets)
    ensure_schema(desk)
    desk.db.execute('INSERT OR IGNORE INTO configuration56128_images(empreinte,type,donnees,taille,cree_le) VALUES(?,?,?,?,?)',
                    (emp, mime, base64.b64encode(octets).decode('ascii'), len(octets), desk.now()))
    desk.db.commit()
    return 'image:' + emp


def image(desk, valeur):
    """(octets, type) d'une image candidate, ou None."""
    v = str(valeur or '')
    if not v.startswith('image:'):
        return None
    ensure_schema(desk)
    r = desk.db.execute('SELECT donnees, type FROM configuration56128_images WHERE empreinte=?', (v[6:],)).fetchone()
    return (base64.b64decode(r['donnees']), r['type']) if r else None


def _cibles_images(lire, partie):
    """{identifiant de relation : chemin de l'image dans l'archive} pour une partie Word (images internes seulement)."""
    rels = lire(posixpath.join(posixpath.dirname(partie), '_rels', posixpath.basename(partie) + '.rels')).decode('utf-8', 'replace')
    out = {}
    for m in re.finditer(r'<Relationship\b([^>]*)>', rels):
        a = m.group(1)
        ident, cible, genre = (re.search(r'\b%s="([^"]+)"' % k, a) for k in ('Id', 'Target', 'Type'))
        if ident and cible and genre and genre.group(1).endswith('/image') and 'External' not in a:
            t = cible.group(1)
            out[ident.group(1)] = t.lstrip('/') if t.startswith('/') else posixpath.normpath(posixpath.join(posixpath.dirname(partie), t))
    return out


def images_docx(raw):
    """[(genre, octets, explication)] : logo (en-tête, pied, haut du corps), signature (image nommée ainsi ou en fin de document)."""
    try:
        z = zipfile.ZipFile(io.BytesIO(raw))
    except (zipfile.BadZipFile, ValueError):
        return []
    out = []
    with z:
        noms = set(z.namelist())
        if any(n.lower().endswith('vbaproject.bin') for n in noms):
            return []                                    # document à macros : rien n'en est repris

        def lire(n):
            return z.read(n) if n in noms and z.getinfo(n).file_size <= MAX_PARTIE else b''
        for n in sorted(noms):
            m = re.fullmatch(r'word/(header|footer)\d*\.xml', n)
            if not m:
                continue
            xml = lire(n).decode('utf-8', 'replace')
            for rid, cible in _cibles_images(lire, n).items():
                if ('"%s"' % rid) in xml:
                    out.append(('logo', lire(cible), 'image de %s du document' % ('l’en-tête' if m.group(1) == 'header' else 'du pied de page')))
        document = lire('word/document.xml').decode('utf-8', 'replace')
        cibles = _cibles_images(lire, 'word/document.xml')
        paragraphes = re.findall(r'<w:p\b.*?</w:p>', document, re.S)
        for rang, p in enumerate(paragraphes):
            for d in re.findall(r'<w:drawing\b.*?</w:drawing>', p, re.S):
                emb = re.search(r'r:embed="([^"]+)"', d)
                if not emb or emb.group(1) not in cibles:
                    continue
                attrs = fold(' '.join(re.findall(r'<wp:docPr\b([^>]*)>', d)))
                if re.search(r'signature|signe|paraphe', attrs):
                    out.append(('signature', lire(cibles[emb.group(1)]), 'image nommée « signature » dans le document'))
                elif re.search(r'\blogo', attrs) or rang < 3:
                    out.append(('logo', lire(cibles[emb.group(1)]), 'image en haut du document'))
                elif rang >= len(paragraphes) - 6:
                    out.append(('signature', lire(cibles[emb.group(1)]), 'image en fin de document'))
    return out


def images_pdf(raw):
    """[(genre, octets, explication)] : première image JPEG de la première page (lecteur PDF embarqué ; position non contrôlée)."""
    try:
        try:
            from pypdf import PdfReader
        except ImportError:
            from ._vendor.pypdf import PdfReader
        lecteur = PdfReader(io.BytesIO(raw))
        if lecteur.is_encrypted or not lecteur.pages:
            return []
        ressources = lecteur.pages[0].get('/Resources')
        ressources = ressources.get_object() if ressources is not None else {}
        objets = ressources.get('/XObject')
        objets = objets.get_object() if objets is not None else {}
        for nom in list(objets.keys())[:20]:
            o = objets[nom].get_object()
            if o.get('/Subtype') != '/Image':
                continue
            filtres = o.get('/Filter')
            filtres = [str(f) for f in filtres] if isinstance(filtres, list) else [str(filtres)]
            if filtres != ['/DCTDecode']:
                continue                                 # autre codage : il faudrait le recomposer ; non repris
            octets = getattr(o, '_data', None) or o.get_data()
            return [('logo', bytes(octets), 'première image de la première page du PDF (position dans la page non contrôlée : à vérifier)')]
    except Exception:   # noqa: BLE001 — PDF illisible ou protégé : aucune image relevée
        return []
    return []


def images(raw, nom):
    """Images du papier relevées selon le type du document déposé."""
    n = fold(str(nom or ''))
    if n.endswith('.docx'):
        return images_docx(raw)
    if n.endswith('.pdf'):
        return images_pdf(raw)
    if n.endswith(('.png', '.jpg', '.jpeg')):
        genre = 'signature' if 'signature' in n else 'logo' if 'logo' in n else None
        return [(genre, raw, 'image déposée (« %s »)' % str(nom)[:80])] if genre else []
    return []


# ================================================================================================ A2-3 barème
DOC_BAREME = re.compile(r"convention d['’]honoraires|\bdevis\b|lettre de mission|lettre d['’]engagement|proposition d['’]honoraires|"
                        r"fee agreement|engagement letter|retainer agreement|mandat de repr[ée]sentation", re.I)
NOMBRE = r'(?:\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?:[.,]\d{1,2})?|\d{1,3}(?:[.,]\d{3})+(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?)'
MONTANT = re.compile(r'(?P<d1>€|\$|EUR\b|CAD\b|USD\b)\s?(?P<n1>%s)|(?P<n2>%s)\s?(?P<d2>€|euros?\b|EUR\b|CAD\b|USD\b|\$\s?(?:CA|CAN|US)?\b|\$|'
                     r'dollars?\b)' % (NOMBRE, NOMBRE), re.I)
BASE_TTC = re.compile(r'\bTTC\b|T\.T\.C\.|toutes taxes comprises|taxes incluses|tax(?:es)? included', re.I)
BASE_HT = re.compile(r'\bHT\b|H\.T\.|hors tax(?:es?)?|plus taxes|taxes en sus|\+\s?taxes|plus (?:applicable )?tax(?:es)?|excl(?:\.|uding)? tax', re.I)
LIGNE_TAUX = re.compile(r"taux horaire|tarif horaire|hourly rate|de l['’]heure|par heure|/\s?h\b|/\s?heure|per hour|/\s?hr\b|an hour", re.I)
LIGNE_FORFAIT = re.compile(r'\bforfait|forfaitaire|flat fee|fixed fee', re.I)
LIGNE_FRAIS = re.compile(r'\bfrais\b|d[ée]bours|disbursements?|expenses?\b', re.I)
LIGNE_EXCLUE = re.compile(r'provision|acompte|recouvrement|\btotal\b|indemnit[ée]|p[ée]nalit[ée]|int[ée]r[êe]ts?\b|retainer deposit', re.I)


def _devise(brut, devise_cabinet):
    b = fold(re.sub(r'\s', '', str(brut or '')))
    if b in ('€', 'eur', 'euro', 'euros'):
        return 'EUR'
    if b in ('cad', '$ca', '$can'):
        return 'CAD'
    if b in ('usd', '$us'):
        return 'USD'
    if b in ('$', 'dollar', 'dollars'):                  # symbole seul : le dollar du cabinet s'il en a un (présomption dite), sinon inconnu
        return devise_cabinet if devise_cabinet in ('CAD', 'USD') else '$'
    return b.upper() or '?'


def _centimes(nombre):
    from .identites56120 import Invalide, centimes
    s = re.sub(r'[\s\u00a0\u202f]', '', str(nombre or ''))
    if re.fullmatch(r'\d{1,3}(\.\d{3})+(,\d{1,2})?', s):     # 1.500,00 (point des milliers)
        s = s.replace('.', '')
    try:
        c = centimes(s)
    except Invalide:
        return None
    return c if 0 < c <= 1_000_000_000 else None


def valeur_montant(cents, devise, base):
    """Valeur canonique d'un montant du barème : « 1500.00 EUR HT »."""
    return '%d.%02d %s %s' % (cents // 100, cents % 100, devise, base)


def lire_montant(valeur):
    """(centimes, devise, base) d'une valeur canonique ; None si illisible."""
    m = re.fullmatch(r'(\d+)\.(\d{2}) (\S+) (HT|TTC)', str(valeur or ''))
    return (int(m.group(1)) * 100 + int(m.group(2)), m.group(3), m.group(4)) if m else None


def _base(ligne, fin):
    """HT, TTC selon le libellé le plus proche après le montant (sinon avant) ; HT présumé à défaut (dit par l'avertissement)."""
    proches = sorted([(abs(m.start() - fin) + (0 if m.start() >= fin else 1000), 'TTC') for m in BASE_TTC.finditer(ligne)] +
                     [(abs(m.start() - fin) + (0 if m.start() >= fin else 1000), 'HT') for m in BASE_HT.finditer(ligne)])
    return proches[0][1] if proches else 'HT'


def _libelle(ligne, m, genre):
    t = ligne[:m.start()] + ' ' + ligne[m.end():]
    t = BASE_HT.sub(' ', BASE_TTC.sub(' ', t))
    if genre == 'forfait':
        t = re.sub(r"\b(?:honoraires\s+)?forfait(?:aires?)?\b(?:\s+(?:de|d['’]|of))?|\bflat fee\b|\bfixed fee\b", ' ', t, flags=re.I)
    t = re.sub(r'\s*:\s*(par|per)\b', r' \1', re.sub(r'\s+', ' ', t)).strip(' :;,.–—-•*()\t')   # « Frais de déplacement par kilomètre »
    t = re.sub(r"(?:\s+(?:de|d['’]|pour|of|for)|\s*:)+$", '', t).strip(' :;,.–—-•*()')
    if len(t) < 3:
        t = 'Forfait' if genre == 'forfait' else 'Frais'
    t = t[:80]
    return t[0].upper() + t[1:]


def releve_bareme(texte, devise_cabinet):
    """[(champ, valeur, extrait)] : taux horaire, forfaits, frais d'un devis ou d'une convention d'honoraires ; [] pour un autre document."""
    texte = str(texte or '')[:200_000]
    if not DOC_BAREME.search(texte):
        return []
    out = []
    for ligne in texte.splitlines():
        ligne = re.sub(r'[ \t]+', ' ', ligne).strip()
        if len(ligne) > 300 or LIGNE_EXCLUE.search(ligne):
            continue
        # Une seule proposition non ambiguë par ligne. Ne jamais récupérer la
        # fin d'un nombre mal groupé, ni rendre un avoir positif.
        montants = list(MONTANT.finditer(ligne))
        if len(montants) != 1 or (BASE_HT.search(ligne) and BASE_TTC.search(ligne)):
            continue
        m = montants[0]
        avant, apres = ligne[:m.start()], ligne[m.end():]
        if (re.search(r'[-−–—]\s*$|\d[.,\s]*$', avant)
                or re.match(r'^[.,]?\d', apres)
                or (avant.rstrip().endswith('(') and apres.lstrip().startswith(')'))):
            continue
        cents = _centimes(m.group('n1') or m.group('n2'))
        if cents is None:
            continue
        valeur = valeur_montant(cents, _devise(m.group('d1') or m.group('d2'), devise_cabinet), _base(ligne, m.end()))
        if LIGNE_TAUX.search(ligne):
            out.append((TAUX, valeur, ligne))
        elif LIGNE_FORFAIT.search(ligne):
            out.append(('bareme_forfait:' + _libelle(ligne, m, 'forfait'), valeur, ligne))
        elif LIGNE_FRAIS.search(ligne):
            out.append(('bareme_frais:' + _libelle(ligne, m, 'frais'), valeur, ligne))
    return out


def _devise_cabinet(desk):
    from .profil56120 import devise
    return devise(desk)


def _bareme(desk):
    from . import facturation56121 as FA
    return FA.bareme(desk)


# ================================================================================================ relevé d'un document
def decouvrir(desk, raw, nom, texte):
    """Candidats du lot A2 pour un document déposé : [(champ, valeur, extrait)] ; les images sont mises de côté (rien d'écrit ailleurs)."""
    out = []
    for genre, octets, explication in images(raw, nom):
        valeur = _garder_image(desk, octets)
        if valeur:
            out.append(('papier_' + genre, valeur, explication))
    out += CA.decouvrir(texte)
    out += releve_bareme(texte, _devise_cabinet(desk))
    return out


# ================================================================================================ lieux d'origine
def _nom_avocat(desk):
    from .pieces510 import profile
    p = profile(desk)
    return re.sub(r'\s+', ' ', '%s %s' % (p.get('prenom_avocat', ''), p.get('nom_avocat', ''))).strip()


def valeur_actuelle(desk, champ):
    """Valeur enregistrée dans le lieu d'origine du champ, sous la forme de ses candidats ('' si rien)."""
    sp = spec(champ)
    if not sp:
        return ''
    _lib, lieu, cle = sp
    if lieu == 'papier':
        from .style56128 import papier
        x = papier(desk).get(cle)
        return 'image:' + x['empreinte'] if x else ''
    if lieu == 'profil_ca':
        from .profil56120 import valeur_cabinet
        return valeur_cabinet(desk, cle, _nom_avocat(desk))
    b = _bareme(desk)
    devise = _devise_cabinet(desk)
    if champ == TAUX:
        return valeur_montant(b['taux_defaut_cents'], devise, 'HT') if b['taux_confirme'] else ''
    lib = champ.split(':', 1)[1]
    ligne = next((l for l in b['lignes'] if fold(l['libelle']) == fold(lib)), None)
    if ligne and b['confirme'] and ligne.get('mode') == 'forfait' and ligne.get('montant_cents'):
        return valeur_montant(int(ligne['montant_cents']), devise, 'HT')
    return ''


def controler(desk, champ, valeur, role):
    """Contrôles AVANT toute écriture (``configuration56128.valider``) ; lève ``Stop`` avec la raison."""
    _lib, lieu, cle = spec(champ)
    if lieu == 'papier':
        if not image(desk, valeur):
            raise Stop('image_introuvable')
        return
    if lieu == 'profil_ca':
        from . import identites56120 as I
        if role != 'administrateur':
            raise Stop('profil_role_insuffisant')
        try:
            if cle.startswith('ident:'):
                I.identifiant(cle[6:], valeur)
            elif cle in I.INSCRIPTIONS:
                I.inscription(cle, valeur)
            elif cle == 'province':
                I.province(valeur)
        except I.Invalide:
            raise Stop('identifiant_invalide') from None
        if cle in ('ordre', 'numero_membre') and not _nom_avocat(desk):
            raise Stop('profil_avocat_nom_requis')
        return
    lu = lire_montant(valeur)
    if not lu:
        raise Stop('fa56121_bareme_invalide')
    _cents, devise, base = lu
    if base == 'TTC':
        raise Stop('bareme_montant_ttc')
    if devise != _devise_cabinet(desk):
        raise Stop('bareme_devise_differente')
    b = _bareme(desk)
    if b['lignes'] and not b['confirme']:
        raise Stop('bareme_a_confirmer')
    if champ == TAUX and not b['lignes']:
        raise Stop('bareme_vide')


def ecrire(desk, owner, role, champ, valeur):
    """Écriture dans le lieu d'origine, par sa fonction existante (révisions, droits et journal compris)."""
    _lib, lieu, cle = spec(champ)
    if lieu == 'papier':
        from .style56128 import retenir_image
        octets, _type = image(desk, valeur)
        retenir_image(desk, owner, cle, octets, 'Configuration intelligente (document déposé)')
        return
    if lieu == 'profil_ca':
        from .profil56120 import ecrire_valeur_cabinet
        ecrire_valeur_cabinet(desk, owner, role, cle, valeur, _nom_avocat(desk))
        return
    from . import facturation56121 as FA
    cents, _devise_v, _base_v = lire_montant(valeur)
    b = FA.bareme(desk)
    lignes = [dict(l) for l in b['lignes']]
    data = {'lignes': lignes}
    if champ == TAUX:
        data['taux_defaut'] = '%d.%02d' % divmod(cents, 100)
    else:
        lib = champ.split(':', 1)[1]
        ligne = next((l for l in lignes if fold(l['libelle']) == fold(lib)), None)
        if ligne:
            ligne.update(mode='forfait', montant_cents=cents)
        else:
            lignes.append({'id': '', 'libelle': lib, 'minutes': None, 'mode': 'forfait', 'montant_cents': cents})
    FA.enregistrer_bareme(desk, (owner, role), data)


# ================================================================================================ revue
def avertissement(desk, champ, c):
    """Ce qui reste « à vérifier » sur un candidat (affiché sous la valeur) ; jamais un refus."""
    _lib, lieu, cle = spec(champ)
    extrait = str(c.get('extrait') or '')
    if lieu == 'papier':
        return extrait
    if lieu == 'profil_ca':
        if cle == 'numero_membre':
            from .profil56120 import valeur_cabinet
            codes = CA.ordres_cites(extrait) or [CA.ordre_par_nom(valeur_cabinet(desk, 'ordre', _nom_avocat(desk)))]
            return CA.controle_numero(codes[0], c['valeur'])['message']
        if cle.startswith('ident:'):
            from . import identites56120 as I
            try:
                return I.identifiant(cle[6:], c['valeur'])['avertissement']
            except I.Invalide as ex:
                return str(ex)
        return ''
    lu = lire_montant(c['valeur'])
    if not lu:
        return 'Montant illisible.'
    notes = []
    if lu[2] == 'TTC':
        notes.append('montant TTC : le barème est tenu hors taxes')
    elif not BASE_HT.search(extrait):
        notes.append('hors taxes présumé : à vérifier')
    devise = _devise_cabinet(desk)
    if lu[1] != devise:
        notes.append('devise du document (%s) différente de celle du cabinet (%s)' % (lu[1], devise))
    elif devise in ('CAD', 'USD') and not re.search(r'CAD|USD|\$\s?(?:CA|CAN|US)\b', extrait):
        notes.append('symbole « $ » seul : %s présumé, à vérifier' % devise)
    return ' ; '.join(notes)


def _ligne(desk, champ, val):
    from . import configuration56128 as C
    lib, lieu, _cle = spec(champ)
    cands = C.candidats(desk, champ)
    for c in cands:
        c['avertissement'] = avertissement(desk, champ, c)
    return C.ligne_revue(champ, lib, lieu, valeur_actuelle(desk, champ), val.get(champ), cands)


def _canada_pertinent(desk, val):
    from . import configuration56128 as C
    from .juridiction56120 import droit_cabinet
    from .profil56120 import profil_cabinet
    if str(droit_cabinet(desk)).startswith('CA') or profil_cabinet(desk)['province']:
        return True
    return any(champ in val or C.candidats(desk, champ) for champ in CANADA)


def revue(desk):
    """{'papier': [...], 'canada': [...], 'bareme': [...]} : lignes aux cinq états (Canada seulement pour un cabinet concerné)."""
    from . import configuration56128 as C
    C.ensure_schema(desk)
    val = C.valides(desk)
    lignes = desk.db.execute(
        "SELECT champ FROM configuration56128_candidats WHERE statut='propose' AND (champ LIKE 'bareme_forfait:%' OR champ LIKE 'bareme_frais:%') "
        "UNION SELECT champ FROM configuration56128_valides WHERE champ LIKE 'bareme_forfait:%' OR champ LIKE 'bareme_frais:%'").fetchall()
    dynamiques = sorted({r[0] for r in lignes if spec(r[0])})
    return {'papier': [_ligne(desk, c, val) for c in PAPIER],
            'canada': [_ligne(desk, c, val) for c in CANADA] if _canada_pertinent(desk, val) else [],
            'bareme': [_ligne(desk, c, val) for c in [TAUX] + dynamiques]}


# ================================================================================================ écran
def _image_html(octets_type, alt):
    if not octets_type:
        return e(alt)
    octets, mime = octets_type
    if len(octets) > MAX_APERCU:
        return '%s (%d Ko, aperçu non affiché)' % (e(alt), len(octets) // 1024)
    return '<img class="cf129-image" height="56" alt="%s" src="data:%s;base64,%s">' % (e(alt, quote=True), e(mime, quote=True), base64.b64encode(octets).decode('ascii'))


def _montant_html(desk, valeur):
    from . import identites56120 as I
    from .profil56120 import locale
    lu = lire_montant(valeur)
    if not lu:
        return e(valeur or '—')
    cents, devise, base = lu
    return e('%s %s' % (I.montant(cents, devise, locale(desk)) if devise in I.DEVISES else '%s %s' % (valeur.split(' ')[0], devise), base))


def _province_html(code):
    from .identites56120 import libelle_province
    return e('%s (%s)' % (libelle_province(code), code) if libelle_province(code) else code or '—')


def _table(lignes, peut, valeur_html=None, actuel_html=None):
    from .configuration56128 import ligne_html
    return ('<table class="vf-table"><thead><tr><th>Champ</th><th>Enregistré</th><th>État</th><th>Valeurs trouvées</th></tr></thead><tbody>%s</tbody>'
            '</table>') % ''.join(ligne_html(l, peut, valeur_html, actuel_html) for l in lignes)


def section_html(desk, prefix, role):
    """Bloc du lot A2 inséré dans la carte « Configuration intelligente » (mêmes formulaires « Retenir » et « Écarter »)."""
    from .style56128 import image_papier
    peut = role in ('administrateur', 'avocat')
    r = revue(desk)
    lib_image = {'papier_logo': 'Logo proposé', 'papier_signature': 'Signature proposée'}
    papier = _table(r['papier'], peut, lambda c: _image_html(image(desk, c['valeur']), lib_image.get(c.get('champ'), 'Image proposée')),
                    lambda l: _image_html(image_papier(desk, spec(l['champ'])[2]), 'Image retenue') if l['actuel'] else '—')
    blocs = ['<h3>Papier du cabinet</h3><p class="ax-muted">Logo et signature relevés dans vos documents (en-tête et pied d’un document Word, '
             'image nommée « signature » ou en fin de document, première image d’un PDF, image déposée nommée « logo » ou « signature ») ; '
             'PNG ou JPEG seulement. Une fois retenus, ils rejoignent la mise en forme du cabinet.</p>' + papier]
    if r['canada']:
        def valeur_ca(c):
            return _province_html(c['valeur']) if c.get('champ') == 'ca_province' else e(c['valeur'])

        def actuel_ca(l):
            return _province_html(l['actuel']) if l['champ'] == 'ca_province' and l['actuel'] else e(l['actuel'] or '—')
        sources = ''.join('<li><a href="%s" rel="noopener noreferrer" target="_blank">%s</a>%s</li>' % (
            e(u, quote=True), e(n), '' if ok else ' <small>%s</small>' % e(CA.A_VERIFIER)) for n, u, ok in CA.sources())
        blocs.append('<h3>Canada : ordre professionnel et identifiants</h3><p class="ax-muted">Enregistrés dans le profil du cabinet (Québec et '
                     'Canada), réservé à l’administrateur. Les formats de numéro sont indicatifs : une forme correcte ne prouve pas '
                     'l’attribution du numéro ; une forme atypique est à vérifier, jamais refusée.</p>' + _table(r['canada'], peut, valeur_ca, actuel_ca) +
                     '<details><summary>Ordres professionnels hors Québec : sources officielles à consulter vous-même</summary><ul>%s</ul>'
                     '</details>' % sources)
    b = _bareme(desk)
    alerte = ''
    if b['lignes'] and not b['confirme']:
        alerte = ('<p class="ax-alert" role="status" data-cf129-bareme="a_confirmer">Votre barème des diligences est encore « à confirmer » : '
                  'enregistrez-le une première fois avant d’y retenir une valeur.</p>')
    blocs.append('<h3>Barème : devis et conventions d’honoraires</h3><p class="ax-muted">Taux horaire, forfaits et frais relevés dans les devis et '
                 'conventions déposés, proposés au barème des diligences de la facturation ; rien n’y est écrit sans votre choix. Montants hors '
                 'taxes, dans la devise du cabinet (%s).</p>%s' % (e(_devise_cabinet(desk)), alerte) +
                 _table(r['bareme'], peut, lambda c: _montant_html(desk, c['valeur']), lambda l: _montant_html(desk, l['actuel']) if l['actuel'] else '—'))
    return '<div class="cf129" id="configuration56129">%s</div>' % ''.join(blocs)
