"""5.6.121 (lot SG, SG4) : acte d'avocat électronique préparé sur la plateforme de la profession par le NAVIGATEUR SUPERVISÉ, dans la
session ouverte par l'avocat lui-même — **à qualifier sur la vraie plateforme**.

Décision de l'avocat (2026-12-12) : adresse donnée par l'avocat (``ADRESSE_DEFAUT``) ; AxiorHub crée les signataires, importe les documents,
puis PROPOSE l'envoi en signature ; il ne clique JAMAIS lui-même sur l'envoi, ne saisit JAMAIS d'identifiant, de mot de passe ni de code de
l'avocat ; chaque étape est visible (fenêtre du navigateur et liste des étapes) et interruptible (« Arrêter », relu avant chaque action).

- **Parcours déclaré** (``etapes``) : ouvrir la plateforme → constater la session de l'avocat (page de connexion, champ de mot de passe ou de
  code : la main est rendue, rien n'est saisi) → créer l'acte → objet → un bloc par signataire (nom, prénom, adresse, téléphone) → un import
  par document → proposer l'envoi (le bouton d'envoi est SIGNALÉ dans la page, jamais actionné). Les repères (libellés des boutons et des
  champs, ``PROFIL``) décrivent la structure ATTENDUE, écrite pour AxiorHub : aucun code ni texte de la vraie plateforme n'est recopié ; ils
  sont essayés sur un faux site local (``tests/faux_eacte56121``) et devront être relevés sur la plateforme réelle (``PROFIL['qualifie']``).
- **Garde-fous du pilote** (``Pilote``) : clic refusé sur tout libellé de la liste ``INTERDITS`` (envoyer, signer, payer, supprimer…), avant
  tout événement envoyé à la page ; saisie refusée dans un champ de mot de passe, de code à usage unique ou de fichier ; fichier joint
  seulement depuis la copie figée par son empreinte (relue juste avant) ; chaque action précédée du contrôle « arrêté ? ».
- **Politique des données** : ``data_policy5689.exiger`` (outil ``signature_lien``, finalité ``document_tiers``, destination
  ``e_acte_avocat``) avant toute ouverture ; correspondance confidentielle entre avocats et dossier réservé refusés d'office.
- **Après l'envoi par l'avocat** : « J'ai envoyé l'acte moi-même » constitue le coffre de preuve (documents remis, journal des étapes,
  niveau annoncé) ; l'accusé de la plateforme s'y ajoute ensuite (``coffre_preuve56121.ajouter_accuse``).
"""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import time
from urllib.parse import urlsplit
import uuid

from .common import Stop

ADRESSE_DEFAUT = 'https://nouvel.e-aa.avocat.fr/eassp/e-acts/eassp'
ESSAI_ENV = 'AXIORHUB_EACTE_ESSAI_URL'           # banc d'essai seulement (faux site local), jamais un réglage
NIVEAU = 'acte d’avocat électronique (signature sur la plateforme de la profession ; niveau annoncé par la plateforme, à vérifier)'
PROFIL = {
    'id': 'e-acte-avocat', 'version': '0.1.0', 'qualifie': False,
    'note': 'Repères écrits pour AxiorHub d’après la structure attendue (acte, signataires, documents, envoi) ; à relever sur la vraie plateforme.',
    'connexion': ('input[type=password]', 'input[autocomplete="one-time-code"]', 'input[autocomplete="current-password"]'),
    'session': 'Nouvel acte',
    'nouvel_acte': 'Nouvel acte', 'objet': 'Objet de l’acte',
    'ajouter_signataire': 'Ajouter un signataire',
    'champs_signataire': (('prenom', 'Prénom'), ('nom', 'Nom'), ('courriel', 'Adresse électronique'), ('telephone', 'Téléphone portable')),
    'valider_signataire': 'Enregistrer le signataire',
    'importer': 'Importer un document', 'champ_fichier': 'Document à importer', 'valider_document': 'Ajouter le document',
    'envoi_final': 'Envoyer en signature',
}
INTERDITS = ('envoyer', 'signer', 'payer', 'supprimer', 'transmettre', 'valider et envoyer', 'soumettre', 'déposer')
ETATS = {'prepare': 'Préparé : rien n’a encore été saisi sur la plateforme', 'en_cours': 'En cours sur la plateforme',
         'connexion_requise': 'Connectez-vous vous-même dans la fenêtre du navigateur, puis « Reprendre »',
         'pret_a_envoyer': 'Prêt : le bouton d’envoi est signalé dans la page ; c’est à vous de cliquer',
         'arrete': 'Arrêté par vous : rien d’autre n’est fait', 'echec': 'Étape en échec : voir le détail', 'envoye_par_avocat': 'Envoyé par vous'}
ETATS_ETAPE = {'a_faire': 'À faire', 'en_cours': 'En cours', 'fait': 'Fait', 'echec': 'En échec', 'arrete': 'Arrêtée', 'a_vous': 'À vous'}
MAX_DOCS = 10
MAX_SIGNATAIRES = 10
MAX_PDF = 25 * 1024 * 1024
DELAI_ETAPE = 15.0
COURRIEL = re.compile(r'^[^@\s<>"(),;:]{1,64}@[A-Za-z0-9](?:[A-Za-z0-9-]{0,62}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,62}[A-Za-z0-9])?)+$')
TELEPHONE = re.compile(r'^\+?[0-9]{8,15}$')
ROLES = ('administrateur', 'avocat')
MESSAGES = {
    'introuvable': 'Acte introuvable.', 'role_insuffisant': 'Réservé aux avocats du cabinet.',
    'navigateur_poste_seulement': 'Le navigateur supervisé s’ouvre sur le poste de l’avocat (Windows ou Ubuntu) : lancez ce parcours depuis votre poste.',
    'aucun_document': 'Choisissez au moins un PDF.', 'trop_de_documents': 'Dix documents au plus.',
    'aucun_signataire': 'Ajoutez au moins un signataire.', 'trop_de_signataires': 'Dix signataires au plus.',
    'signataire_invalide': 'Chaque signataire demande un nom, un prénom et une adresse électronique valide (téléphone au format +33…).',
    'objet_requis': 'Indiquez l’objet de l’acte.', 'pdf_requis': 'Seuls les PDF peuvent être importés.',
    'correspondance_confidentielle': 'Correspondance confidentielle entre avocats : elle ne part pas sur une plateforme de signature.',
    'dossier_reserve_tiers': 'Dossier réservé : ses documents ne partent pas sur une plateforme de signature.',
    'mode_local_strict': 'Mode local strict : rien ne part sur la plateforme.',
    'arrete': 'Parcours arrêté : rien d’autre n’est fait.', 'deja_pret': 'Le parcours est terminé : l’envoi est à vous.',
    'connexion_requise': 'La plateforme demande une connexion : connectez-vous vous-même dans la fenêtre, puis cliquez sur « Reprendre ».',
    'repere_absent': 'Un repère attendu est absent de la page : la plateforme a peut-être changé (parcours à qualifier). Rien n’a été envoyé.',
    'action_interdite': 'Action réservée à l’avocat (envoi, signature, paiement, suppression) : AxiorHub ne la fait jamais.',
    'champ_secret': 'Champ d’identifiant, de mot de passe ou de code : AxiorHub n’y saisit jamais rien.',
    'document_modifie': 'Un document a changé depuis la préparation : préparez un nouvel acte.',
    'adresse_invalide': 'Adresse de la plateforme invalide (https://…).', 'etat_incompatible': 'Action impossible à cette étape.',
    'version_en_conflit': 'L’acte a changé entre-temps : rechargez la page.',
    'procedure_francaise_seulement': 'L’acte d’avocat électronique est une procédure du droit français : il n’est pas proposé pour un dossier ou un '
                                     'cabinet d’un autre droit.',
}
SCHEMA = '''
CREATE TABLE IF NOT EXISTS eacte56121(id TEXT PRIMARY KEY, owner TEXT NOT NULL, dossier TEXT NOT NULL DEFAULT '', objet TEXT NOT NULL, adresse TEXT NOT NULL,
  etat TEXT NOT NULL, rang INTEGER NOT NULL DEFAULT 0, etapes_json TEXT NOT NULL, documents_json TEXT NOT NULL, signataires_json TEXT NOT NULL,
  profil TEXT NOT NULL, coffre TEXT NOT NULL DEFAULT '', version INTEGER NOT NULL DEFAULT 1, cree_le TEXT NOT NULL, maj_le TEXT NOT NULL);
'''
EXPORT = (('dossiers', 'actes_d_avocat_electroniques', 'eacte56121', 'desk.sqlite3', 'dossier'),)
PILOTE_FABRIQUE = None          # essais : fabrique du pilote (faux site) ; production : navigateur supervisé du poste
_PRET = set()


def message(code):
    code = str(code).split(':')[0]
    if code in MESSAGES:
        return MESSAGES[code]
    try:
        from .erreurs5634 import explain
        return explain(code)
    except Exception:   # noqa: BLE001
        return 'Action impossible.'


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def _sha(b):
    return hashlib.sha256(b).hexdigest()


def ensure_schema(desk):
    cle = (str(desk.c.get('state_dir')), id(desk.db))
    if cle in _PRET:
        return
    if desk.db.in_transaction:
        desk.db.commit()
    desk.db.executescript(SCHEMA)
    desk.db.commit()
    if len(_PRET) > 256:
        _PRET.clear()
    _PRET.add(cle)


def _acteur(acteur):
    if isinstance(acteur, (tuple, list)) and len(acteur) == 2 and str(acteur[0] or '').strip() and acteur[1] in ROLES:
        return str(acteur[0]).strip()[:200], str(acteur[1])
    raise Stop('role_insuffisant')


def adresse_plateforme():
    essai = os.environ.get(ESSAI_ENV, '').strip()
    return essai or ADRESSE_DEFAUT


def etapes(n_signataires, n_documents):
    """Liste déclarée des étapes (identifiant, libellé), dans l'ordre ; la dernière ne fait que PROPOSER l'envoi."""
    out = [('ouvrir', 'Ouvrir la plateforme de l’acte d’avocat électronique'), ('session', 'Constater votre session (vous vous connectez vous-même)'),
           ('nouvel_acte', 'Créer un nouvel acte'), ('objet', 'Renseigner l’objet de l’acte')]
    out += [('signataire:%d' % i, 'Créer le signataire %d' % (i + 1)) for i in range(n_signataires)]
    out += [('document:%d' % j, 'Importer le document %d' % (j + 1)) for j in range(n_documents)]
    out.append(('proposer_envoi', 'Vous proposer l’envoi en signature (vous cliquez vous-même)'))
    return out


# ================================================================================================ pilote (navigateur)
BIBLIO = r'''(function (op, a) {
  function norm(s) { return String(s || '').replace(/\s+/g, ' ').trim().toLowerCase(); }
  function visible(el) { var r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0; }
  function libelle(el) { return norm(el.textContent || el.value || el.getAttribute('aria-label') || ''); }
  function bouton(lib) {
    lib = norm(lib);
    var liste = Array.prototype.slice.call(document.querySelectorAll('button, [role=button], input[type=submit], input[type=button], a'));
    for (var i = 0; i < liste.length; i++) { if (visible(liste[i]) && libelle(liste[i]).indexOf(lib) === 0) { return liste[i]; } }
    return null;
  }
  function champ(lib) {
    lib = norm(lib);
    var labels = Array.prototype.slice.call(document.querySelectorAll('label'));
    for (var i = 0; i < labels.length; i++) {
      if (norm(labels[i].textContent).indexOf(lib) === 0) {
        var c = labels[i].control || (labels[i].htmlFor && document.getElementById(labels[i].htmlFor)) || labels[i].querySelector('input,textarea,select');
        if (c) { return c; }
      }
    }
    return null;
  }
  function secret(c) { return c.type === 'password' || /one-time-code|password/.test(c.getAttribute('autocomplete') || ''); }
  if (op === 'etat') {
    var connexion = (a.connexion || []).some(function (s) { var x = document.querySelector(s); return !!(x && visible(x)); });
    return { url: location.href, connexion: connexion, pret: document.readyState === 'complete' };
  }
  if (op === 'presence') { return !!(a.bouton ? bouton(a.bouton) : champ(a.champ)); }
  if (op === 'cliquer') {
    var b = bouton(a.libelle);
    if (!b) { return { ok: false, motif: 'repere_absent' }; }
    var t = libelle(b);
    if ((a.interdits || []).some(function (x) { return t.indexOf(norm(x)) === 0; })) { return { ok: false, motif: 'action_interdite' }; }
    b.click();
    return { ok: true };
  }
  if (op === 'remplir') {
    var c = champ(a.libelle);
    if (!c) { return { ok: false, motif: 'repere_absent' }; }
    if (secret(c) || c.type === 'file') { return { ok: false, motif: 'champ_secret' }; }
    var proto = Object.getPrototypeOf(c), d = Object.getOwnPropertyDescriptor(proto, 'value');
    if (d && d.set) { d.set.call(c, a.valeur); } else { c.value = a.valeur; }
    c.dispatchEvent(new Event('input', { bubbles: true }));
    c.dispatchEvent(new Event('change', { bubbles: true }));
    return { ok: true };
  }
  if (op === 'marquer_fichier') {
    var f = champ(a.libelle);
    if (!f || f.type !== 'file') { return { ok: false, motif: 'repere_absent' }; }
    f.setAttribute('data-axh-fichier', a.marque);
    return { ok: true };
  }
  if (op === 'signaler') {
    var s = bouton(a.libelle);
    if (!s) { return { ok: false, motif: 'repere_absent' }; }
    s.style.outline = '4px solid #c2410c'; s.style.outlineOffset = '3px';
    if (s.scrollIntoView) { s.scrollIntoView({ block: 'center' }); }
    var n = document.createElement('div');
    n.setAttribute('data-axh-proposition', ''); n.setAttribute('role', 'status'); n.textContent = a.texte;
    n.style.cssText = 'position:fixed;top:12px;left:50%;transform:translateX(-50%);z-index:2147483647;background:#fff7ed;color:#7c2d12;' +
      'border:2px solid #c2410c;padding:10px 16px;font:15px sans-serif;max-width:90vw';
    document.body.appendChild(n);
    return { ok: true };
  }
  return { ok: false, motif: 'operation_inconnue' };
})'''


def interdit(libelle):
    t = re.sub(r'\s+', ' ', str(libelle or '')).strip().lower()
    return any(t.startswith(x) for x in INTERDITS)


class Pilote:
    """Actions élémentaires sur l'onglet du navigateur supervisé (``navigateur5673.Tab``), toutes précédées de ``controle()`` (arrêté ?)."""

    def __init__(self, tab, controle=lambda: None, facteur=1.0):
        self.tab = tab
        self.controle = controle
        self.facteur = facteur

    def _js(self, op, **args):
        self.controle()
        return self.tab.evaluate('%s(%s, %s)' % (BIBLIO, json.dumps(op), json.dumps(args, ensure_ascii=False)))

    def aller(self, url):
        self.controle()
        self.tab.navigate(url)

    def etat(self):
        return self._js('etat', connexion=list(PROFIL['connexion'])) or {}

    def attendre(self, bouton='', champ='', delai=DELAI_ETAPE):
        fin = time.monotonic() + delai * self.facteur
        while True:
            if self._js('presence', bouton=bouton, champ=champ):
                return True
            if time.monotonic() > fin:
                raise Stop('repere_absent')
            time.sleep(0.25)

    def cliquer(self, libelle):
        if interdit(libelle):                                    # refus AVANT tout événement envoyé à la page
            raise Stop('action_interdite')
        out = self._js('cliquer', libelle=libelle, interdits=list(INTERDITS)) or {}
        if not out.get('ok'):
            raise Stop(out.get('motif') or 'repere_absent')

    def remplir(self, libelle, valeur):
        out = self._js('remplir', libelle=libelle, valeur=str(valeur)) or {}
        if not out.get('ok'):
            raise Stop(out.get('motif') or 'repere_absent')

    def joindre(self, libelle, chemin):
        marque = uuid.uuid4().hex[:12]
        out = self._js('marquer_fichier', libelle=libelle, marque=marque) or {}
        if not out.get('ok'):
            raise Stop(out.get('motif') or 'repere_absent')
        self.controle()
        cdp, session = self.tab.cdp, self.tab.session
        racine = cdp.send('DOM.getDocument', {'depth': 0}, session=session)['root']['nodeId']
        noeud = cdp.send('DOM.querySelector', {'nodeId': racine, 'selector': '[data-axh-fichier="%s"]' % marque}, session=session).get('nodeId')
        if not noeud:
            raise Stop('repere_absent')
        cdp.send('DOM.setFileInputFiles', {'files': [str(chemin)], 'nodeId': noeud}, session=session)

    def signaler(self, libelle, texte):
        out = self._js('signaler', libelle=libelle, texte=texte) or {}
        if not out.get('ok'):
            raise Stop(out.get('motif') or 'repere_absent')


def _pilote(desk, controle):
    if PILOTE_FABRIQUE is not None:
        return PILOTE_FABRIQUE(controle)
    from . import navigateur5673 as nv
    if not nv.available():
        raise Stop('navigateur_poste_seulement')
    mgr = nv.manager(desk.c)
    browser = mgr._browser()
    return Pilote(nv.Tab(browser.cdp), controle, nv.facteur_delai())


def applicable(desk, dossier=''):
    """5.6.121 (lot QC) : vrai seulement si le droit retenu (dossier, sinon cabinet) est le droit français."""
    from .vocabulaire_qc56120 import droit_retenu
    return droit_retenu(desk, dossier) == 'FR'


def _exiger_applicable(desk, dossier=''):
    if not applicable(desk, dossier):
        raise Stop('procedure_francaise_seulement')


def disponible():
    if PILOTE_FABRIQUE is not None:
        return True
    try:
        from . import navigateur5673 as nv
        return bool(nv.available())
    except Exception:   # noqa: BLE001
        return False


# ================================================================================================ préparation
def _dossier_copie(desk, aid):
    d = Path(str(desk.c['state_dir'])) / 'eacte56121' / aid
    d.mkdir(parents=True, exist_ok=True, mode=0o700)
    return d


def _signataires(brut):
    liste = [x for x in (brut or []) if isinstance(x, dict)]
    if not liste:
        raise Stop('aucun_signataire')
    if len(liste) > MAX_SIGNATAIRES:
        raise Stop('trop_de_signataires')
    out = []
    for x in liste:
        s = {k: re.sub(r'\s+', ' ', str(x.get(k) or '')).strip()[:160] for k in ('prenom', 'nom', 'courriel', 'telephone')}
        s['telephone'] = re.sub(r'[\s.]', '', s['telephone'])
        if not s['nom'] or not s['prenom'] or not COURRIEL.match(s['courriel']) or (s['telephone'] and not TELEPHONE.match(s['telephone'])):
            raise Stop('signataire_invalide')
        out.append(s)
    return out


def preparer(desk, auth, acteur, data):
    """Acte préparé : documents relus (droits), copiés sur le poste et figés par leur empreinte ; signataires contrôlés ; rien n'est ouvert."""
    from . import signature56117 as S
    from .confidentiel5664 import is_confidential
    ensure_schema(desk)
    acteur = _acteur(acteur)
    _exiger_applicable(desk, data.get('dossier'))
    objet = re.sub(r'\s+', ' ', str(data.get('objet') or '')).strip()[:200]
    if not objet:
        raise Stop('objet_requis')
    fichiers = [f for f in (data.get('fichiers') or []) if isinstance(f, dict)]
    if not fichiers:
        raise Stop('aucun_document')
    if len(fichiers) > MAX_DOCS:
        raise Stop('trop_de_documents')
    signataires = _signataires(data.get('signataires'))
    lus = []
    for f in fichiers:
        s, ch = S._ouvrir(desk, auth, acteur, f.get('source'), f.get('chemin'))
        octets = S._lire(s, ch)
        lus.append({'source': s.ident, 'chemin': ch, 'nom': PurePosixPath(ch).name, 'octets': octets})
    mid, _m = S._dossier(desk, acteur, data.get('dossier'), [(x['source'], x['chemin']) for x in lus])
    _exiger_applicable(desk, mid)
    if any(is_confidential(x['nom']) for x in lus):
        raise Stop('correspondance_confidentielle')
    aid = 'ea121-' + uuid.uuid4().hex[:20]
    d = _dossier_copie(desk, aid)
    docs = []
    for j, x in enumerate(lus):
        cible = d / ('%02d-%s' % (j + 1, re.sub(r'[^\w .-]', '_', x['nom'])[:120]))
        fd = os.open(str(cible), os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_BINARY', 0), 0o600)
        with os.fdopen(fd, 'wb') as fh:
            fh.write(x['octets'])
        docs.append({'source': x['source'], 'chemin': x['chemin'], 'nom': x['nom'], 'sha256': _sha(x['octets']), 'taille': len(x['octets']), 'copie': str(cible)})
    liste = [{'id': i, 'libelle': l, 'etat': 'a_faire', 'detail': '', 'le': ''} for i, l in etapes(len(signataires), len(docs))]
    desk.db.execute('INSERT INTO eacte56121(id,owner,dossier,objet,adresse,etat,etapes_json,documents_json,signataires_json,profil,cree_le,maj_le) '
                    'VALUES(?,?,?,?,?,?,?,?,?,?,?,?)', (aid, acteur[0], mid, objet, adresse_plateforme(), 'prepare', json.dumps(liste, ensure_ascii=False),
                                                       json.dumps(docs, ensure_ascii=False), json.dumps(signataires, ensure_ascii=False),
                                                       '%s %s' % (PROFIL['id'], PROFIL['version']), _now(), _now()))
    desk.db.commit()
    desk.audit('eacte56121_prepare', {'acte': aid, 'documents': len(docs), 'signataires': len(signataires)})
    return vue(desk, acteur, aid)


def _acte(desk, acteur, aid):
    ensure_schema(desk)
    owner, role = _acteur(acteur)
    r = desk.db.execute('SELECT * FROM eacte56121 WHERE id=?', (str(aid or ''),)).fetchone()
    if r is None or (r['owner'] != owner and role != 'administrateur'):
        raise Stop('introuvable')
    if r['dossier']:
        from . import membres5650
        try:
            masques = set(membres5650.hidden_for(desk.c['state_dir'], owner, role)) | set(membres5650.viewer_hidden() or ())
        except Exception:   # noqa: BLE001
            raise Stop('controle_acces_indisponible') from None
        if r['dossier'] in masques:
            raise Stop('introuvable')
    return dict(r)


def vue(desk, acteur, aid):
    a = _acte(desk, acteur, aid)
    liste = json.loads(a['etapes_json'])
    for x in liste:
        x['etat_libelle'] = ETATS_ETAPE.get(x['etat'], x['etat'])
    docs = json.loads(a['documents_json'])
    return {'acte': a['id'], 'objet': a['objet'], 'etat': a['etat'], 'etat_libelle': ETATS.get(a['etat'], a['etat']), 'etapes': liste, 'rang': a['rang'],
            'documents': [{'nom': d['nom'], 'sha256': d['sha256'], 'taille': d['taille']} for d in docs], 'signataires': json.loads(a['signataires_json']),
            'adresse': a['adresse'], 'hote': urlsplit(a['adresse']).hostname or '', 'profil': a['profil'], 'qualifie': PROFIL['qualifie'], 'coffre': a['coffre'],
            'version': a['version'], 'dossier': a['dossier'], 'niveau': NIVEAU}


def apercu(desk, acteur, aid):
    """« Voir ce qui part » : plateforme, documents (empreintes), signataires ; aucun réseau."""
    v = vue(desk, acteur, aid)
    return {'destination': v['hote'], 'adresse': v['adresse'], 'documents': v['documents'], 'signataires': v['signataires'], 'objet': v['objet'],
            'ne_part_pas': 'Ni vos identifiants, ni vos codes, ni les autres pièces du dossier : vous vous connectez vous-même et cliquez vous-même sur l’envoi.'}


# ================================================================================================ exécution pas à pas
def _ecrire(desk, a, liste, **champs):
    champs['etapes_json'] = json.dumps(liste, ensure_ascii=False)
    champs['maj_le'] = _now()
    cur = desk.db.execute('UPDATE eacte56121 SET %s, version=version+1 WHERE id=? AND version=?' % ', '.join(k + '=?' for k in champs),
                          tuple(champs.values()) + (a['id'], a['version']))
    desk.db.commit()
    if not cur.rowcount:
        raise Stop('version_en_conflit')
    a['version'] += 1


def _politique(desk, a, acteur):
    from . import data_policy5689 as dp
    _exiger_applicable(desk, a['dossier'])   # droit relu avant toute ouverture de la plateforme (le dossier a pu changer de droit)
    if a['dossier']:
        try:
            from . import membres5650
            reserve = str(a['dossier']) in membres5650.load(desk.c['state_dir'])['reserves']
        except Exception:   # noqa: BLE001
            raise Stop('controle_acces_indisponible') from None
        if reserve:
            raise Stop('dossier_reserve_tiers')
    dp.exiger(desk.c, 'signature_lien', 'e_acte_avocat', finalite='document_tiers', dossiers=(a['dossier'],) if a['dossier'] else (),
              labels=('dossier', 'documents'), acteur=acteur[0], role=acteur[1], local=False)


def _executer(desk, a, pil, ident):
    docs = json.loads(a['documents_json'])
    sigs = json.loads(a['signataires_json'])
    if ident == 'ouvrir':
        pil.aller(a['adresse'])
        return 'Page ouverte : %s' % (urlsplit(a['adresse']).hostname or '')
    if ident == 'session':
        fin = time.monotonic() + DELAI_ETAPE * pil.facteur
        while True:
            e = pil.etat()
            if e.get('connexion'):
                raise Stop('connexion_requise')
            if pil._js('presence', bouton=PROFIL['session'], champ=''):
                return 'Session de l’avocat constatée (aucun identifiant saisi par AxiorHub).'
            if time.monotonic() > fin:
                raise Stop('repere_absent')
            time.sleep(0.25)
    if ident == 'nouvel_acte':
        pil.cliquer(PROFIL['nouvel_acte'])
        pil.attendre(champ=PROFIL['objet'])
        return 'Acte créé (non envoyé).'
    if ident == 'objet':
        pil.remplir(PROFIL['objet'], a['objet'])
        return 'Objet renseigné.'
    if ident.startswith('signataire:'):
        s = sigs[int(ident.split(':')[1])]
        pil.cliquer(PROFIL['ajouter_signataire'])
        pil.attendre(champ=PROFIL['champs_signataire'][0][1])
        for cle, libelle in PROFIL['champs_signataire']:
            if s.get(cle):
                pil.remplir(libelle, s[cle])
        pil.cliquer(PROFIL['valider_signataire'])
        return 'Signataire créé : %s %s' % (s['prenom'], s['nom'])
    if ident.startswith('document:'):
        d = docs[int(ident.split(':')[1])]
        p = Path(d['copie'])
        if p.is_symlink() or not p.is_file() or _sha(p.read_bytes()) != d['sha256']:
            raise Stop('document_modifie')
        pil.cliquer(PROFIL['importer'])
        pil.attendre(champ=PROFIL['champ_fichier'])
        pil.joindre(PROFIL['champ_fichier'], str(p))
        pil.cliquer(PROFIL['valider_document'])
        return 'Document importé : %s (sha256 %s…)' % (d['nom'], d['sha256'][:12])
    if ident == 'proposer_envoi':
        pil.attendre(bouton=PROFIL['envoi_final'])
        pil.signaler(PROFIL['envoi_final'], 'AxiorHub a préparé l’acte. Vérifiez-le, puis cliquez vous-même sur « %s ».' % PROFIL['envoi_final'])
        return 'Envoi proposé : le bouton est signalé dans la page ; AxiorHub ne clique pas.'
    raise Stop('etat_incompatible')


def etape(desk, acteur, aid):
    """Exécute l'étape suivante (une seule) ; rend la vue. « Arrêter » est relu avant chaque action élémentaire."""
    acteur = _acteur(acteur)
    a = _acte(desk, acteur, aid)
    if a['etat'] == 'arrete':
        raise Stop('arrete')
    if a['etat'] in ('pret_a_envoyer', 'envoye_par_avocat'):
        raise Stop('deja_pret')
    liste = json.loads(a['etapes_json'])
    if a['rang'] >= len(liste):
        raise Stop('deja_pret')
    if a['etat'] == 'prepare':
        _politique(desk, a, acteur)
    x = liste[a['rang']]
    x.update(etat='en_cours', le=_now(), detail='')
    _ecrire(desk, a, liste, etat='en_cours')

    def controle():
        r = desk.db.execute('SELECT etat FROM eacte56121 WHERE id=?', (a['id'],)).fetchone()
        if r is None or r['etat'] == 'arrete':
            raise Stop('arrete')
        try:
            from .pause5629 import checkpoint
            checkpoint(desk)
        except ImportError:
            pass
    try:
        pil = _pilote(desk, controle)
        detail = _executer(desk, a, pil, x['id'])
    except Stop as ex:
        code = str(ex).split(':')[0]
        a = _acte(desk, acteur, aid)
        liste = json.loads(a['etapes_json'])
        x = liste[a['rang']]
        if code == 'arrete':
            x.update(etat='arrete', detail=MESSAGES['arrete'])
            _ecrire(desk, a, liste)
        elif code == 'connexion_requise':
            x.update(etat='a_vous', detail=MESSAGES['connexion_requise'])
            _ecrire(desk, a, liste, etat='connexion_requise')
        else:
            x.update(etat='echec', detail=message(code))
            _ecrire(desk, a, liste, etat='echec')
        desk.audit('eacte56121_etape', {'acte': a['id'], 'etape': x['id'], 'resultat': code})
        if code == 'connexion_requise':          # un état, pas une erreur : la main est rendue à la personne
            return {**vue(desk, acteur, aid), 'message': MESSAGES['connexion_requise']}
        raise
    a = _acte(desk, acteur, aid)
    liste = json.loads(a['etapes_json'])
    liste[a['rang']].update(etat='a_vous' if x['id'] == 'proposer_envoi' else 'fait', detail=detail, le=_now())
    fin = a['rang'] + 1 >= len(liste)
    _ecrire(desk, a, liste, rang=a['rang'] + 1, etat='pret_a_envoyer' if fin else 'en_cours')
    desk.audit('eacte56121_etape', {'acte': a['id'], 'etape': x['id'], 'resultat': 'fait'})
    return vue(desk, acteur, aid)


def reprendre(desk, acteur, aid):
    """Après la connexion de l'avocat (ou une étape en échec) : l'étape courante sera refaite au prochain « Étape suivante »."""
    acteur = _acteur(acteur)
    a = _acte(desk, acteur, aid)
    if a['etat'] not in ('connexion_requise', 'echec'):
        raise Stop('etat_incompatible')
    liste = json.loads(a['etapes_json'])
    liste[a['rang']].update(etat='a_faire', detail='')
    _ecrire(desk, a, liste, etat='en_cours')
    return vue(desk, acteur, aid)


def arreter(desk, acteur, aid):
    acteur = _acteur(acteur)
    a = _acte(desk, acteur, aid)
    if a['etat'] in ('envoye_par_avocat',):
        raise Stop('etat_incompatible')
    liste = json.loads(a['etapes_json'])
    for x in liste:
        if x['etat'] in ('a_faire', 'en_cours'):
            x['etat'] = 'arrete'
    desk.db.execute("UPDATE eacte56121 SET etat='arrete', etapes_json=?, version=version+1, maj_le=? WHERE id=?", (json.dumps(liste, ensure_ascii=False), _now(), a['id']))
    desk.db.commit()
    desk.audit('eacte56121_arrete', {'acte': a['id']})
    return vue(desk, acteur, aid)


def envoye(desk, acteur, aid):
    """L'avocat déclare avoir envoyé l'acte lui-même : coffre de preuve constitué (documents remis, journal des étapes) ; accusé attendu."""
    from . import coffre_preuve56121 as C
    acteur = _acteur(acteur)
    a = _acte(desk, acteur, aid)
    if a['etat'] != 'pret_a_envoyer':
        raise Stop('etat_incompatible')
    c, cree = C.creer(desk, acteur, 'eacte56121', a['id'], a['dossier'], a['objet'], 'eacte', 'Plateforme de l’acte d’avocat électronique', NIVEAU,
                      etat='a_completer')
    if cree:
        for d in json.loads(a['documents_json']):
            p = Path(d['copie'])
            data = p.read_bytes() if p.is_file() and not p.is_symlink() else b''
            if _sha(data) != d['sha256']:
                raise Stop('document_modifie')
            C.ajouter(desk, c['id'], 'document', d['nom'], data)
        journal = {'acte': a['id'], 'plateforme': a['adresse'], 'profil': a['profil'], 'profil_qualifie': PROFIL['qualifie'],
                   'signataires': json.loads(a['signataires_json']), 'etapes': json.loads(a['etapes_json']), 'envoi': 'cliqué par l’avocat lui-même',
                   'declare_le': _now()}
        C.ajouter(desk, c['id'], 'journal_identifications', 'journal-acte-electronique.json', json.dumps(journal, ensure_ascii=False, indent=2).encode('utf-8'))
    liste = json.loads(a['etapes_json'])
    _ecrire(desk, a, liste, etat='envoye_par_avocat', coffre=c['id'])
    desk.audit('eacte56121_envoye_par_avocat', {'acte': a['id'], 'coffre': c['id']})
    return vue(desk, acteur, aid)


def actes(desk, acteur, dossier='', limite=20):
    ensure_schema(desk)
    owner, role = _acteur(acteur)
    sql, p = 'SELECT id FROM eacte56121 WHERE 1=1', []
    if role != 'administrateur':
        sql += ' AND owner=?'
        p.append(owner)
    if dossier:
        sql += ' AND dossier=?'
        p.append(dossier)
    out = []
    for r in desk.db.execute(sql + ' ORDER BY cree_le DESC LIMIT ?', p + [int(limite)]).fetchall():
        try:
            out.append(vue(desk, (owner, role), r['id']))
        except Stop:
            continue
    return out
