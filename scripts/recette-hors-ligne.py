#!/usr/bin/env python3
"""5.6.120 (lot PV1) : recette mesurée « continuité sans IA et hors ligne » (cahier 5.6.120, § 4 nonies, PV1).

Promesse à démontrer : « Votre cabinet continue de fonctionner indépendamment de la disponibilité d'un fournisseur d'IA. » La recette
monte un cabinet FICTIF dans un dossier temporaire (jamais l'installation réelle : ni ``%LOCALAPPDATA%\\AxiorHub Pilote``, ni le port 8769),
puis :

1. **arrête l'IA** (pause générale du cabinet, ``arret5643.pause_all``) et vérifie qu'aucun appel au modèle ne passe ;
2. **coupe le réseau** : résolution de noms et connexions sortantes refusées pour tout hôte autre que 127.0.0.1, localhost et ::1
   (coupure simulée dans le processus) — ou, avec ``--reseau-coupe-par-le-systeme``, vérifie que le système l'a réellement coupé
   (Ubuntu : ``unshare -rn``, aucune route par défaut) ;
3. exerce les **fonctions locales** par les services du logiciel : dossiers, documents locaux, édition, classement, agenda, facturation
   (émission numérotée et règlement), OCR et index locaux ;
4. vérifie que les **recherches distantes** (registres : Recherche d'entreprises, veille BODACC) sont indisponibles ET dites comme telles à
   l'écran, sans erreur brute ;
5. écrit un **rapport mesuré** (fonction, état, temps), lisible par l'avocat : ``recette-hors-ligne.md`` et ``recette-hors-ligne.json``.

Chaque tentative de connexion vers l'extérieur est relevée (hôte, fonction en cours) : une fonction locale qui en ferait une est en échec.
Données fictives (DURAND, MARTIN, KERVILAC, ZORVAL, DOS-001, example.test). Aucun service réel n'est contacté. Procédure Ubuntu :
``docs/RECETTE-HORS-LIGNE-5.6.120.md``.

    python scripts/recette-hors-ligne.py --sortie recette
    unshare -rn python3 scripts/recette-hors-ligne.py --reseau-coupe-par-le-systeme --sortie /tmp/recette     # Ubuntu
"""
import argparse
import base64
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
import errno
import hashlib
import io
import json
import os
import platform
from pathlib import Path
import shutil
import socket
import sys
import tempfile
import time
import traceback
import uuid
import zipfile

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

LOCAUX = ('127.0.0.1', 'localhost', '::1')
DOSSIER = 'DOS-001'
CHEMIN = '/Dossiers/DOS-001 - DURAND c. ZORVAL'
ADMIN = ('recette-admin@example.test', 'administrateur')
AVOCAT = ('recette-avocate@example.test', 'avocat')
ETATS = {'fonctionne': 'Fonctionne', 'indisponible_annonce': 'Indisponible, annoncé comme tel', 'absent': 'Outil absent sur ce poste',
         'echec': 'Échec'}
GENRES = {'controle': 'Préalable', 'locale': 'Fonction locale', 'distante': 'Recherche distante'}
# Mots d'une erreur brute : jamais à l'écran de l'avocat.
BRUTS = ('Traceback', 'Errno', 'gaierror', 'getaddrinfo', 'URLError', 'OSError', 'Exception', 'connexion_http_indisponible',
         'source_registre_indisponible', 'urlopen', 'socket')
ENTITE = {'nom': 'Cabinet ZORVAL (fictif)', 'barreau': 'Valbrune', 'adresse_ligne1': '1 rue de l’Exemple', 'code_postal': '75001', 'ville': 'Valbrune',
          'pays': 'FR', 'siren': '000010017', 'tva': 'FR00000010017', 'email': 'cabinet@example.test', 'iban': 'FR7600000000000000000000000',
          'regime_cabinet': 'normal', 'categorie_entreprise': 'micro', 'delai_paiement_jours': '30'}
CLIENT = {'nom': 'M. DURAND (fictif)', 'kind': 'professionnel', 'adresse_ligne1': '2 avenue Fictive', 'code_postal': '69001', 'ville': 'Valbrune',
          'country': 'FR', 'siren': '000010025', 'email': 'durand@example.test'}


class Echec(Exception):
    """Constat d'échec d'une fonction, dit en français."""


# ================================================================================================ coupure du réseau
class CoupureReseau:
    """Coupure simulée dans le processus : toute résolution de nom et toute connexion vers un hôte autre que l'adresse de bouclage échoue
    comme sur un poste sans Internet (``socket.gaierror`` EAI_AGAIN, ``OSError`` ENETUNREACH). Les tentatives sont relevées."""

    def __init__(self, simulee=True):
        self.simulee = simulee
        self.tentatives = []
        self.fonction = ''

    def _noter(self, hote, port, genre):
        self.tentatives.append({'hote': str(hote), 'port': port, 'genre': genre, 'fonction': self.fonction})

    def __enter__(self):
        if not self.simulee:
            return self
        self._orig = (socket.getaddrinfo, socket.socket.connect, socket.socket.connect_ex, socket.create_connection)
        getaddrinfo, connect, connect_ex, _cc = self._orig
        coupure = self

        def resolution(host, port, *a, **k):
            h = host.decode() if isinstance(host, bytes) else host
            if h is None or str(h) in LOCAUX:
                return getaddrinfo(host, port, *a, **k)
            coupure._noter(h, port, 'résolution de nom')
            raise socket.gaierror(socket.EAI_AGAIN if hasattr(socket, 'EAI_AGAIN') else -3, 'Résolution de nom refusée (recette hors ligne)')

        def _local(adresse):
            return not isinstance(adresse, tuple) or str(adresse[0]) in LOCAUX

        def connexion(sock, adresse, *a, **k):
            if _local(adresse):
                return connect(sock, adresse, *a, **k)
            coupure._noter(adresse[0], adresse[1] if len(adresse) > 1 else '', 'connexion')
            raise OSError(errno.ENETUNREACH, 'Réseau inaccessible (recette hors ligne)')

        def connexion_ex(sock, adresse, *a, **k):
            if _local(adresse):
                return connect_ex(sock, adresse, *a, **k)
            coupure._noter(adresse[0], adresse[1] if len(adresse) > 1 else '', 'connexion')
            return errno.ENETUNREACH

        def creer(adresse, *a, **k):
            if str(adresse[0]) not in LOCAUX:
                try:                                   # comme sur un poste sans Internet : le nom n'est pas résolu
                    socket.inet_pton(socket.AF_INET6 if ':' in str(adresse[0]) else socket.AF_INET, str(adresse[0]))
                except OSError:
                    resolution(adresse[0], adresse[1])
                coupure._noter(adresse[0], adresse[1], 'connexion')
                raise OSError(errno.ENETUNREACH, 'Réseau inaccessible (recette hors ligne)')
            return _cc(adresse, *a, **k)
        socket.getaddrinfo, socket.socket.connect, socket.socket.connect_ex, socket.create_connection = resolution, connexion, connexion_ex, creer
        return self

    def __exit__(self, *exc):
        if self.simulee:
            socket.getaddrinfo, socket.socket.connect, socket.socket.connect_ex, socket.create_connection = self._orig
        return False


def route_par_defaut():
    """Linux : une route par défaut hors de l'interface de bouclage existe-t-elle ? (``/proc/net/route`` ; aucune requête réseau). ``None``
    si le système ne le dit pas (autre système)."""
    chemin = Path('/proc/net/route')
    if not chemin.is_file():
        return None
    for ligne in chemin.read_text(encoding='ascii', errors='replace').splitlines()[1:]:
        champs = ligne.split()
        if len(champs) > 2 and champs[1] == '00000000' and champs[0] != 'lo':
            return champs[0]
    for ligne in (Path('/proc/net/ipv6_route').read_text(encoding='ascii', errors='replace').splitlines() if Path('/proc/net/ipv6_route').is_file() else []):
        champs = ligne.split()
        if len(champs) >= 10 and champs[0] == '0' * 32 and champs[1] == '00' and champs[-1] != 'lo':
            return champs[-1]
    return ''


# ================================================================================================ cabinet fictif
def preparer(racine):
    """Cabinet fictif dans ``racine`` : base d'état, stockage local des documents (dossier de travail local), un dossier DOS-001."""
    from agent.common import private_json
    (racine / 'state').mkdir(parents=True, exist_ok=True)
    stockage = racine / 'stockage'
    (stockage / CHEMIN.lstrip('/')).mkdir(parents=True, exist_ok=True)
    private_json(racine / 'matters.json', [{'id': DOSSIER, 'client_name': 'M. DURAND', 'path': CHEMIN, 'references': [DOSSIER], 'aliases': ['DURAND'],
                                            'correspondents': [{'email': 'durand@example.test', 'role': 'client'}]}])
    return {'mode': 'drafts', 'state_dir': str(racine / 'state'), 'matters_file': str(racine / 'matters.json'),
            'mail': {'host': 'mail.example.test', 'username': 'cabinet@example.test', 'own_addresses': ['cabinet@example.test'], 'from_address': 'cabinet@example.test'},
            'nextcloud': {'url': 'https://cloud.example.test', 'local_path': str(stockage), 'roots': ['/Dossiers'], 'matter_roots': ['/Dossiers']},
            'documents': {}, 'ollama': {'url': 'http://127.0.0.1:11434', 'model': 'recette-hors-ligne'},
            'calendar': {'urls': [], 'timezone': 'Europe/Paris'}}


def _membres(desk):
    from agent import membres5650
    membres5650.directory(desk)
    for owner, role in (ADMIN, AVOCAT):
        desk.db.execute('INSERT OR IGNORE INTO membres5650(owner,name,role,first_seen,last_seen) VALUES(?,?,?,?,?)', (owner, owner.split('@')[0], role, 'x', 'x'))
    desk.db.commit()


def _cle(prefixe='recette'):
    return '%s-%s' % (prefixe, uuid.uuid4().hex[:24])


def _message(ex):
    """Message lisible d'un refus du logiciel (jamais le code brut seul)."""
    from agent.common import Stop
    if isinstance(ex, Stop):
        from agent.erreurs5634 import explain
        return explain(str(ex).split(':')[0])
    return 'Erreur inattendue (%s).' % type(ex).__name__


def _docx(lignes):
    corps = ''.join('<w:p><w:r><w:t xml:space="preserve">%s</w:t></w:r></w:p>' % l.replace('&', '&amp;').replace('<', '&lt;') for l in lignes)
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml', '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        z.writestr('_rels/.rels', '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
        z.writestr('word/document.xml', '<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                   '<w:body>%s</w:body></w:document>' % corps)
    return out.getvalue()


# ================================================================================================ fonctions éprouvées
def f_ia(ctx):
    from agent.arret5643 import PAUSE_GLOBAL, before_model_call, pause_all
    from agent.common import Stop
    pause_all(ctx.desk, True, ADMIN[0])
    if not ctx.desk.settings(PAUSE_GLOBAL, False):
        raise Echec('La pause de l’IA n’a pas été enregistrée.')
    try:
        before_model_call(ctx.desk.c)
    except Stop as ex:
        return 'fonctionne', 'IA arrêtée : tout appel au modèle est refusé (%s)' % _message(ex).rstrip('.')
    raise Echec('Un appel au modèle n’a pas été bloqué par la pause.')


def f_reseau(ctx):
    if not ctx.coupure.simulee:
        route = route_par_defaut()
        if route is None:
            raise Echec('Ce système ne permet pas de vérifier la coupure : lancez la recette sans --reseau-coupe-par-le-systeme.')
        if route:
            raise Echec('Le réseau n’est pas coupé (route par défaut par %s) : coupez-le d’abord (voir la procédure).' % route)
        return 'fonctionne', 'Réseau coupé par le système : aucune route par défaut hors de l’adresse de bouclage.'
    avant = len(ctx.coupure.tentatives)
    try:
        socket.getaddrinfo('recherche-entreprises.api.gouv.fr', 443)
        raise Echec('Une résolution de nom extérieure a abouti.')
    except socket.gaierror:
        pass
    try:
        socket.create_connection(('192.0.2.10', 443), timeout=2)      # adresse réservée à la documentation (aucun service réel)
        raise Echec('Une connexion sortante a abouti.')
    except OSError:
        pass
    if len(ctx.coupure.tentatives) - avant != 2:
        raise Echec('La coupure du réseau ne relève pas les tentatives.')
    return 'fonctionne', 'Résolution de noms et connexions sortantes refusées hors de 127.0.0.1, localhost et ::1.'


def f_dossiers(ctx):
    from agent import dossiers5697 as D
    D.migrer(ctx.desk, ADMIN, simulation=False)
    liste = D.lister(ctx.desk, AVOCAT)
    refs = {d.get('reference') for d in (liste.get('dossiers') or [])} if isinstance(liste, dict) else set()
    recu = D.creer(ctx.desk, AVOCAT, {'titre': 'MARTIN c. KERVILAC (fictif)', 'client': 'Mme MARTIN', 'nature': 'contentieux'}, _cle('dossier'))
    D.traiter_rangements(ctx.desk)
    nouveau = D.lire(ctx.desk, AVOCAT, recu['id'])
    dossier_local = ctx.stockage / str(nouveau.get('chemin') or '').lstrip('/')
    if not nouveau.get('chemin') or not dossier_local.is_dir():
        raise Echec('Le répertoire du nouveau dossier n’a pas été créé sur le poste.')
    ctx.nouveau_dossier = nouveau
    return 'fonctionne', 'Dossiers listés (%s) et nouveau dossier « %s » créé, répertoire préparé sur le poste.' % (
        ', '.join(sorted(r for r in refs if r)) or DOSSIER, nouveau.get('reference') or nouveau.get('titre'))


def f_documents(ctx):
    from agent.office440 import dav_client
    client = dav_client(ctx.desk)
    raw = _docx(['Note fictive du dossier DOS-001', 'Le contrat entre M. DURAND et la société ZORVAL prévoit une livraison.',
                 'Mot repère pour la recherche locale : KERVILAC.'])
    chemin = CHEMIN + '/10_Pieces/Note DURAND (recette).docx'
    client.ensure_folder(CHEMIN + '/10_Pieces', CHEMIN)
    client.put_file(chemin, raw)
    relu = client.download(client.stat(chemin))
    if hashlib.sha256(relu).hexdigest() != hashlib.sha256(raw).hexdigest():
        raise Echec('Le document relu diffère du document écrit.')
    noms = [x.get('name') or Path(str(x.get('path', ''))).name for x in client.list_folder(CHEMIN + '/10_Pieces')]
    if 'Note DURAND (recette).docx' not in noms:
        raise Echec('Le document n’apparaît pas dans le répertoire du dossier.')
    ctx.document = chemin
    return 'fonctionne', 'Document écrit, relu à l’identique (empreinte) et listé dans le dossier.'


def f_edition(ctx):
    from agent import documents5697 as docs
    from agent.docrequest520 import FOLDER_GROUPS, folders
    from agent.office440 import dav_client
    sous = folders(ctx.desk)[FOLDER_GROUPS['courrier']]          # plan de classement du cabinet : sous-dossier des courriers
    dav_client(ctx.desk).ensure_folder(CHEMIN + '/' + sous, CHEMIN)
    ctx.sous_dossier_courrier = sous
    cree = docs.creer(ctx.desk, AVOCAT, {'dossier': DOSSIER, 'mode': 'vierge', 'type': 'courrier', 'titre': 'Courrier à la société ZORVAL (recette)',
                                         'valeurs': {'destinataire': 'Société ZORVAL', 'objet': 'Livraison'}}, _cle('doc'))
    if cree.get('etat') not in (None, 'verifie', 'fait') and not cree.get('document_id'):
        raise Echec('Le document n’a pas été créé : %s' % cree.get('message', ''))
    vue = docs.ouvrir(ctx.desk, AVOCAT, cree['document_id'])
    v2 = docs.enregistrer(ctx.desk, AVOCAT, cree['document_id'], vue['version'], _cle('ver'), lignes=list(vue['paragraphes']) + ['Paragraphe ajouté hors ligne (recette).'])
    relu = docs.ouvrir(ctx.desk, AVOCAT, cree['document_id'])
    if 'Paragraphe ajouté hors ligne (recette).' not in relu['paragraphes'] or relu['version'] == vue['version']:
        raise Echec('La modification n’a pas été enregistrée dans une nouvelle version.')
    ctx.courrier = v2.get('chemin') or cree.get('chemin') or ''
    return 'fonctionne', 'Courrier créé sans IA, modifié et enregistré : version %s (la précédente est conservée).' % relu['version']


def f_classement(ctx):
    if not getattr(ctx, 'courrier', ''):
        raise Echec('Aucun document à classer (l’édition a échoué).')
    attendu = CHEMIN + '/' + ctx.sous_dossier_courrier + '/'
    if not ctx.courrier.startswith(attendu):
        raise Echec('Courrier rangé ailleurs que dans le sous-dossier « %s » du plan de classement : %s' % (ctx.sous_dossier_courrier, ctx.courrier))
    if not (ctx.stockage / ctx.courrier.lstrip('/')).is_file():
        raise Echec('Le courrier classé est absent du disque du poste.')
    return 'fonctionne', 'Courrier classé d’office dans le sous-dossier « %s » du plan de classement du cabinet, sur le poste.' % ctx.sous_dossier_courrier


def f_agenda(ctx):
    from agent import agenda5634, agenda5697
    jour = (date.today() + timedelta(days=10)).isoformat()
    rdv = agenda5697.creer(ctx.desk, AVOCAT, {'cle': _cle('rdv'), 'titre': 'Audience DURAND c. ZORVAL (recette)', 'objet': 'evenement', 'dossier': DOSSIER,
                                              'debut': '%sT10:00' % jour, 'fin': '%sT11:00' % jour, 'calendrier': 'local'})
    if rdv.get('http', 201) not in (200, 201, 202):
        raise Echec('Événement non créé (%s).' % rdv.get('http'))
    debut = datetime.fromisoformat(jour + 'T00:00:00+00:00')
    trouves = [x for x in agenda5634.listing(ctx.desk, debut - timedelta(days=1), debut + timedelta(days=2)) if 'Audience DURAND' in str(x.get('title') or x.get('titre') or '')]
    if not trouves:
        raise Echec('L’événement créé n’est pas relu dans l’agenda local.')
    return 'fonctionne', 'Événement inscrit dans l’agenda local du cabinet et relu (%s, 10 h).' % jour


def f_facturation(ctx):
    from agent import facturation5653 as fact, honoraires5697 as hon
    fact.save_entity(ctx.desk, *ADMIN, ENTITE)
    fact.save_client(ctx.desk, *AVOCAT, DOSSIER, CLIENT)
    jalon = hon.ajouter_jalon(ctx.desk, AVOCAT, DOSSIER, {'cle': _cle('jal'), 'libelle': 'Forfait de la recette hors ligne', 'montant_ht': '1000'})
    hon.jalon_atteint(ctx.desk, AVOCAT, jalon['id'], jalon['revision'])
    brouillon = hon.preparer_brouillon(ctx.desk, AVOCAT, DOSSIER, {'cle': _cle('fac')})
    appr = fact.approve(ctx.desk, *AVOCAT, brouillon['id'], brouillon['version'])
    f = fact.issue(ctx.desk, *AVOCAT, appr['id'], _cle('emission'))
    if not f.get('number'):
        raise Echec('Facture non numérotée.')
    ttc = f['snapshot']['totaux']['ttc_cents']
    fact.record_payment(ctx.desk, *AVOCAT, f['id'], '%d.%02d' % divmod(ttc, 100), date.today().isoformat(), 'virement', 'VIR-RECETTE-1')
    solde = fact.invoice_balance(ctx.desk, f['id'])
    reste = solde.get('balance_cents', solde.get('solde_cents', 0)) if isinstance(solde, dict) else solde
    if reste:
        raise Echec('Le règlement n’a pas soldé la facture.')
    return 'fonctionne', 'Facture %s émise (numérotation locale), %s TTC, règlement enregistré : solde nul.' % (f['number'], fact.fees.fmt(ttc) if hasattr(fact, 'fees') else ttc)


def f_ocr(ctx):
    from agent import documents, outils_ocr56106
    if not outils_ocr56106.chemin('tesseract'):
        return 'absent', 'Tesseract n’est pas installé sur ce poste : la lecture des scans (locale, sans réseau) demande son installation.'
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        return 'absent', 'Bibliothèque d’images absente de cet environnement : image d’essai non produite (Tesseract est présent).'
    image = Image.new('L', (1400, 260), 255)
    dessin = ImageDraw.Draw(image)
    police = None
    for nom in ('arial.ttf', 'DejaVuSans.ttf', '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 'LiberationSans-Regular.ttf'):
        try:
            police = ImageFont.truetype(nom, 72)
            break
        except OSError:
            continue
    if police is None:
        try:
            police = ImageFont.load_default(size=72)
        except TypeError:
            police = ImageFont.load_default()
    dessin.text((40, 80), 'KERVILAC DURAND 2026', fill=0, font=police)
    tampon = io.BytesIO()
    image.save(tampon, format='PNG')
    texte = documents.extract(tampon.getvalue(), 'Scan recette.png', ctx.desk.c)
    texte = texte if isinstance(texte, str) else str(texte)
    if 'KERVILAC' not in texte.upper():
        raise Echec('Le texte du scan n’a pas été reconnu (lu : %r).' % texte[:80])
    return 'fonctionne', 'Scan lu sur le poste par Tesseract : « KERVILAC » reconnu.'


def f_index(ctx):
    from agent import search490
    from agent.common import load_matters
    from agent.index import DocumentIndex
    from agent.office440 import dav_client
    idx = DocumentIndex(ctx.desk.c['state_dir'])
    try:
        matter = next(m for m in load_matters(ctx.desk.c, unfiltered=True) if m['id'] == DOSSIER)
        idx.sync(dav_client(ctx.desk), matter, ctx.desk.c, budget=50)
    finally:
        idx.db.close()
    res = search490.search(ctx.desk, 'KERVILAC')
    lignes = res.get('results') or res.get('resultats') or []
    if not any('Note DURAND' in json.dumps(r, ensure_ascii=False) for r in lignes):
        raise Echec('Le document indexé n’est pas retrouvé par la recherche locale.')
    return 'fonctionne', 'Document indexé sur le poste et retrouvé par la recherche locale (%d résultat(s)).' % len(lignes)


def _sans_brut(html):
    trouves = [m for m in BRUTS if m.lower() in html.lower()]
    if trouves:
        raise Echec('Erreur brute à l’écran : %s' % ', '.join(trouves))


def f_registres(ctx):
    from agent import crm5688, registres5688
    try:
        registres5688.chercher(ctx.desk, 'KERVILAC')
        raise Echec('La recherche dans les registres a répondu : le réseau n’est pas coupé.')
    except registres5688.SourceIndisponible as ex:
        hors_ligne = ex.hors_ligne
    html = crm5688.fiche_html(ctx.desk, '/p', {'id': 'contact-recette', 'siren': ''}, {'registre': 'KERVILAC'})
    _sans_brut(html)
    message = registres5688.MESSAGES['source_registre_hors_ligne'] if hors_ligne else 'Le registre ne répond pas'
    if message.replace('’', '&#x27;') not in html and message not in html.replace('&#x27;', '’'):
        raise Echec('L’écran ne dit pas que la recherche est indisponible.')
    return 'indisponible_annonce', 'Écran : « %s »' % message


def f_bodacc(ctx):
    from agent import crm5688
    crm5688.suivre(ctx.desk, AVOCAT[0], {'siren': '000010017', 'nom': 'SAS KERVILAC (fictive)', 'evenements': list(crm5688.EVENEMENTS)})
    out = crm5688.verifier(ctx.desk, attente=lambda _s: None)
    if out.get('en_panne') != 1 or out.get('lues'):
        raise Echec('La veille BODACC n’a pas constaté la panne : %s' % out)
    html = crm5688.today_html(ctx.desk, '/p')
    _sans_brut(html)
    if 'Lecture BODACC incomplète ou indisponible' not in html:
        raise Echec('Aujourd’hui ne dit pas que la veille BODACC est indisponible.')
    return 'indisponible_annonce', 'Aujourd’hui : « Lecture BODACC incomplète ou indisponible… Aucune conclusion à en tirer » ; rien n’est écrit pour la société.'


FONCTIONS = (('ia', 'Arrêt de l’IA (pause)', 'controle', f_ia), ('reseau', 'Coupure du réseau', 'controle', f_reseau),
             ('dossiers', 'Dossiers', 'locale', f_dossiers), ('documents', 'Documents locaux', 'locale', f_documents),
             ('edition', 'Édition d’un document', 'locale', f_edition), ('classement', 'Classement des documents', 'locale', f_classement),
             ('agenda', 'Agenda', 'locale', f_agenda), ('facturation', 'Facturation (émission et règlement)', 'locale', f_facturation),
             ('ocr', 'OCR local (lecture des scans)', 'locale', f_ocr), ('index', 'Index et recherche locaux', 'locale', f_index),
             ('registres', 'Recherche dans les registres (Recherche d’entreprises)', 'distante', f_registres),
             ('bodacc', 'Veille BODACC', 'distante', f_bodacc))
ATTENDUS = {'controle': ('fonctionne',), 'locale': ('fonctionne', 'absent'), 'distante': ('indisponible_annonce',)}
HOTES_DISTANTS = {'registres': ('recherche-entreprises.api.gouv.fr',), 'bodacc': ('bodacc-datadila.opendatasoft.com',), 'reseau': ('recherche-entreprises.api.gouv.fr', '192.0.2.10')}


class Contexte:
    def __init__(self, desk, racine, coupure):
        self.desk, self.racine, self.coupure = desk, racine, coupure
        self.stockage = racine / 'stockage'


def executer(racine, reseau_systeme=False, seulement=None):
    """Recette complète dans ``racine`` (dossier vide ou absent) ; rend le rapport (dict). Aucune donnée réelle, aucun service réel."""
    racine = Path(racine)
    cfg = preparer(racine)
    from agent.desk import Desk
    debut = time.monotonic()
    lignes = []
    with CoupureReseau(simulee=not reseau_systeme) as coupure:
        desk = Desk(cfg)
        try:
            _membres(desk)
            ctx = Contexte(desk, racine, coupure)
            for code, libelle, genre, fonction in FONCTIONS:
                if seulement and code not in seulement and genre != 'controle':
                    continue
                coupure.fonction = code
                t0 = time.monotonic()
                avant = len(coupure.tentatives)
                try:
                    etat, detail = fonction(ctx)
                except Echec as ex:
                    etat, detail = 'echec', str(ex)
                except Exception as ex:   # noqa: BLE001 — une fonction qui casse est un échec dit en français, détail technique dans le JSON
                    etat, detail = 'echec', _message(ex)
                    ctx.__dict__.setdefault('traces', {})[code] = traceback.format_exc()[-1500:]
                ms = int((time.monotonic() - t0) * 1000)
                hotes = sorted({t['hote'] for t in coupure.tentatives[avant:]})
                imprevus = [h for h in hotes if h not in HOTES_DISTANTS.get(code, ())]
                if imprevus and etat != 'echec':
                    etat, detail = 'echec', 'Tentative de connexion extérieure imprévue (%s) : %s' % (', '.join(imprevus), detail)
                lignes.append({'code': code, 'fonction': libelle, 'genre': genre, 'genre_libelle': GENRES[genre], 'etat': etat, 'etat_libelle': ETATS[etat],
                               'attendu': etat in ATTENDUS[genre], 'temps_ms': ms, 'detail': detail, 'tentatives_exterieures': hotes,
                               'trace': getattr(ctx, 'traces', {}).get(code, '')})
        finally:
            desk.db.close()
            from agent import membres5650
            membres5650.clear()                       # annuaire des membres du cabinet fictif : rien ne reste en mémoire
    locales = [l for l in lignes if l['genre'] == 'locale']
    distantes = [l for l in lignes if l['genre'] == 'distante']
    rapport = {'format': 'axiorhub-recette-hors-ligne-1', 'le': datetime.now(timezone.utc).isoformat(timespec='seconds'), 'version': _version(),
               'systeme': '%s %s (Python %s)' % (platform.system(), platform.release(), platform.python_version()),
               'coupure': 'système' if reseau_systeme else 'simulée dans le processus', 'duree_ms': int((time.monotonic() - debut) * 1000),
               'lignes': lignes, 'tentatives': coupure.tentatives,
               'bilan': {'locales_ok': sum(l['etat'] == 'fonctionne' for l in locales), 'locales': len(locales),
                         'locales_absentes': sum(l['etat'] == 'absent' for l in locales),
                         'distantes_annoncees': sum(l['etat'] == 'indisponible_annonce' for l in distantes), 'distantes': len(distantes),
                         'reussie': all(l['attendu'] for l in lignes)}}
    rapport['resume'] = resume(rapport)
    return rapport


def _version():
    try:
        from agent import __version__
        return __version__
    except Exception:   # noqa: BLE001
        return 'inconnue'


def resume(r):
    b = r['bilan']
    phrase = ('Sur ce poste, l’IA arrêtée et Internet coupé (%s) : %d fonction(s) locale(s) sur %d fonctionnent%s ; %d recherche(s) distante(s) sur %d '
              'indisponible(s) et annoncée(s) comme telle(s) à l’écran.') % (r['coupure'], b['locales_ok'], b['locales'],
                                                                           (' (%d outil(s) absent(s) sur ce poste)' % b['locales_absentes']) if b['locales_absentes'] else '',
                                                                           b['distantes_annoncees'], b['distantes'])
    return phrase + (' Recette réussie.' if b['reussie'] else ' Recette NON réussie : voir les lignes en échec.')


def markdown(r):
    def ms(v):
        return ('%d ms' % v) if v < 1000 else ('%.1f s' % (v / 1000)).replace('.', ',')
    out = ['# Recette « continuité sans IA et hors ligne »', '', r['resume'], '',
           '- Date : %s' % r['le'], '- Version d’AxiorHub : %s' % r['version'], '- Système : %s' % r['systeme'], '- Coupure du réseau : %s' % r['coupure'],
           '- Durée totale : %s' % ms(r['duree_ms']), '', '| Fonction | Nature | État | Temps | Constat |', '|---|---|---|---|---|']
    for l in r['lignes']:
        out.append('| %s | %s | %s%s | %s | %s |' % (l['fonction'], l['genre_libelle'], l['etat_libelle'], '' if l['attendu'] else ' ⚠', ms(l['temps_ms']),
                                                   l['detail'].replace('|', '/')))
    out += ['', 'Tentatives de connexion vers l’extérieur (toutes refusées) : %d.' % len(r['tentatives'])]
    for t in r['tentatives']:
        out.append('- %s (%s, port %s) pendant « %s »' % (t['hote'], t['genre'], t['port'], next((l['fonction'] for l in r['lignes'] if l['code'] == t['fonction']), t['fonction'])))
    out += ['', 'Le fonctionnement local reste sécurisé et vérifié ; il ne garantit pas, à lui seul, la confidentialité.', '']
    return '\n'.join(out)


def main(argv=None):
    a = argparse.ArgumentParser(description='Recette mesurée : continuité sans IA et hors ligne (cabinet fictif, aucun service réel).')
    a.add_argument('--sortie', default='recette-hors-ligne', help='dossier du rapport (créé au besoin)')
    a.add_argument('--reseau-coupe-par-le-systeme', action='store_true', help='le réseau est déjà coupé par le système (Ubuntu : unshare -rn)')
    a.add_argument('--garder', action='store_true', help='garder le cabinet fictif après la recette (dans le dossier du rapport)')
    args = a.parse_args(argv)
    sortie = Path(args.sortie)
    sortie.mkdir(parents=True, exist_ok=True)
    racine = Path(tempfile.mkdtemp(prefix='cabinet-fictif-', dir=str(sortie) if args.garder else None))
    try:
        r = executer(racine, reseau_systeme=args.reseau_coupe_par_le_systeme)
    finally:
        if not args.garder:
            shutil.rmtree(racine, ignore_errors=True)
    (sortie / 'recette-hors-ligne.json').write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding='utf-8')
    (sortie / 'recette-hors-ligne.md').write_text(markdown(r), encoding='utf-8')
    print(markdown(r))
    return 0 if r['bilan']['reussie'] else 1


if __name__ == '__main__':
    sys.exit(main())
