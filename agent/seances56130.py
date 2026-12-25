"""5.6.130 (lot NS) : Haiku et Hector AI par le navigateur supervisé.

La demande est préparée et pseudonymisée par ``integrations56129`` (service activé après lecture de ses conditions, décision D3), gardée,
puis montrée mot pour mot. « Autoriser » ouvre une séance du navigateur supervisé (vue en direct, prise de main, arrêt : mécanismes communs
de ``navigateur5673``) : l'avocat se connecte lui-même, AxiorHub écrit la demande une seule fois et relève le texte de la réponse. La réponse
est relue et corrigée par l'avocat avant d'être rangée dans le dossier, avec le nom du service qui l'a écrite.

Les pages de ces services sont derrière une connexion : leurs contrôles ne sont pas connus. Rien n'est donc supposé — un champ ou un bouton
qui n'est pas reconnu SANS ambiguïté rend la main à l'avocat, et une réponse non reconnue se colle dans la carte. Une demande partie n'est
jamais renvoyée. Aucun identifiant ni mot de passe n'est saisi par AxiorHub.
"""
from html import escape as e
import hashlib
import json
import os
import re
import threading
import time
from urllib.parse import urlsplit

from . import integrations56129 as IG
from .common import Stop
from .ordalie56113 import PiloteNavigateur

PREFIXE = 'm56130/seances/'
SERVICES = ('haiku', 'hector')
DOMAINES = {'haiku': 'haiku.fr', 'hector': 'hector.legal'}
ESSAI_ENV = 'AXIORHUB_SEANCE_ESSAI_URL'
ATTENTE_AVOCAT = 30 * 60
DELAI_MAX = 10 * 60
STABLE = 20
CHAMP = r'(?i)(?!.*(recherch|search|mail|identifiant|mot de passe|password|code|titre|dossier)).*'
ENVOI = r'(?i)(envoyer|send)( (le |un |mon )?(message|prompt)| (la |ma )?(question|demande))?|soumettre|submit|poser (la|ma) question'
OCCUPE = r'(?i)(arr[êe]ter|stop)( la)?( g[ée]n[ée]ration| la r[ée]ponse| generating)?'
TECHNIQUES = re.compile('|'.join(x.replace('(?i)', '') for x in (ENVOI, OCCUPE)) + r'|copier|copy|r[ée]g[ée]n[ée]rer', re.I)   # libellés de boutons
SCHEMA = """CREATE TABLE IF NOT EXISTS seances56130_demandes(id INTEGER PRIMARY KEY AUTOINCREMENT, owner TEXT NOT NULL, role TEXT NOT NULL,
 service TEXT NOT NULL, dossier TEXT NOT NULL DEFAULT '', question TEXT NOT NULL, envoye TEXT NOT NULL, remplacements TEXT NOT NULL DEFAULT '[]',
 etat TEXT NOT NULL, motif TEXT NOT NULL DEFAULT '', seance TEXT NOT NULL DEFAULT '', parti TEXT NOT NULL DEFAULT '',
 reponse TEXT NOT NULL DEFAULT '', cree TEXT NOT NULL, modifie TEXT NOT NULL)"""
EXPORT = (('dossiers', 'demandes_aux_ia_juridiques', 'seances56130_demandes', 'desk.sqlite3', 'dossier'),)
ETATS = {'a_autoriser': 'À autoriser', 'en_cours': 'Séance en cours', 'a_relire': 'Réponse à relire', 'rangee': 'Rangée dans le dossier',
         'refusee': 'Refusée : rien n’est parti', 'ecartee': 'Réponse écartée', 'arretee': 'Arrêtée : rien n’est parti', 'echec': 'Interrompue : rien n’est parti'}
MESSAGES = {
    'demande_deja_decidee': 'Cette demande a déjà été traitée. Rechargez la page.',
    'demande_changee': 'Le texte affiché n’est plus celui de la demande. Rechargez la page avant d’autoriser.',
    'navigateur_reserve_au_poste': 'Le navigateur supervisé fonctionne seulement dans l’application installée sur votre poste.',
    'une_seance_est_deja_en_cours': 'Une séance du navigateur est déjà en cours. Terminez-la, puis autorisez de nouveau.',
    'fenetre_normale_ouverte': 'Fermez d’abord la fenêtre ordinaire du navigateur, puis autorisez de nouveau.',
    'ia_en_pause': 'L’IA est en pause. Reprenez-la, puis autorisez de nouveau.',
    'arrete_par_l_avocat': 'Séance arrêtée par vous.',
    'delai_de_decision_depasse': 'Séance fermée : aucune reprise pendant trente minutes.',
    'site_inattendu': 'La page ouverte n’est pas celle du service. La séance a été fermée.',
    'service_redemarre': 'L’application a été fermée pendant la séance.',
    'reponse_a_coller': 'La réponse n’a pas pu être relevée. Copiez-la depuis la fenêtre du service, puis collez-la ci-dessous.',
    'reponse_partielle': 'Le service écrivait encore après dix minutes. Vérifiez que la réponse est complète.',
    'dossier_requis': 'Choisissez le dossier où ranger la réponse.',
}


def ensure_schema(desk):
    desk.db.execute(SCHEMA)
    desk.db.commit()


def _now():
    return IG._maintenant().isoformat(timespec='seconds')


def origine(service):
    """Adresse du service ; une page simulée locale seulement pour le banc d'essai (variable d'environnement, jamais un réglage)."""
    essai = os.environ.get(ESSAI_ENV, '').strip()
    return essai if essai.startswith(('http://127.0.0.1:', 'http://localhost:')) else IG.SERVICES[service]['origine']


def chez_le_service(service, url):
    """La demande n'est écrite que sur le site du service (jamais sur une page de connexion ou de redirection d'un tiers)."""
    a, b = urlsplit(str(url or '')), urlsplit(origine(service))
    if b.hostname in ('127.0.0.1', 'localhost'):
        return (a.scheme, a.netloc) == (b.scheme, b.netloc)
    hote = (a.hostname or '').lower()
    return a.scheme == 'https' and (hote == DOMAINES[service] or hote.endswith('.' + DOMAINES[service]))


def actifs(desk):
    return [s for s in SERVICES if IG.autorise(desk, s)]


def _controler(desk, me, role, row):
    """Droits, accord du cabinet, arrêt d'urgence et réserve du dossier relus au moment d'agir."""
    if role not in IG.ROLES_IA:
        raise Stop('role_insuffisant')
    if not IG.autorise(desk, row['service']):
        raise Stop('service_inactif')
    if IG.arret_enclenche(desk):
        raise Stop('arret_urgence')
    if desk.settings('missions567:pause', False):
        raise Stop('ia_en_pause')
    IG.controle_dossier(desk, me, role, row['dossier'])


def empreinte(row):
    return hashlib.sha256(json.dumps([row['service'], row['dossier'], row['envoye']], ensure_ascii=False).encode()).hexdigest()


def _ligne(desk, me, ident):
    ensure_schema(desk)
    row = None
    if str(ident or '').isdigit():
        row = desk.db.execute('SELECT * FROM seances56130_demandes WHERE id=? AND owner=?', (int(ident), str(me))).fetchone()
    if row is None:
        raise Stop('introuvable')
    return row


def _changer(desk, ident, depuis, vers, **champs):
    """Changement d'état atomique : vrai seulement pour le premier geste (double clic, deux onglets)."""
    n = desk.db.execute('UPDATE seances56130_demandes SET etat=?, modifie=?%s WHERE id=? AND etat=?' % ''.join(', %s=?' % k for k in champs),
                        (vers, _now(), *champs.values(), int(ident), depuis)).rowcount
    desk.db.commit()
    return n == 1


def preparer(desk, me, role, service, question, dossier=''):
    if service not in SERVICES:
        raise Stop('service_inconnu')
    p = IG.preparer(desk, me, role, service, question, dossier)
    ensure_schema(desk)
    cur = desk.db.execute('INSERT INTO seances56130_demandes(owner,role,service,dossier,question,envoye,remplacements,etat,cree,modifie) '
                          "VALUES(?,?,?,?,?,?,?,'a_autoriser',?,?)",
                          (str(me), role, service, p['dossier'], str(question).strip(), p['texte_envoye'],
                           json.dumps(p['remplacements'], ensure_ascii=False), _now(), _now()))
    desk.db.commit()
    return {'id': cur.lastrowid, 'etat': 'a_autoriser', 'goto': '?seance=%d' % cur.lastrowid,
            'message': 'Demande préparée : lisez ce qui partira, puis autorisez.'}


def refuser(desk, me, role, ident):
    row = _ligne(desk, me, ident)
    if not _changer(desk, row['id'], 'a_autoriser', 'refusee'):
        raise Stop('demande_deja_decidee')
    return {'id': row['id'], 'etat': 'refusee', 'message': ETATS['refusee'] + '.'}


def autoriser(desk, me, role, ident, vue, auth=None, pilote=None):
    row = _ligne(desk, me, ident)
    if row['etat'] != 'a_autoriser':
        raise Stop('demande_deja_decidee')
    if str(vue or '') != empreinte(row):
        raise Stop('demande_changee')
    _controler(desk, me, role, row)
    from . import navigateur5673 as nv
    if pilote is None and not nv.available(auth):
        raise Stop('navigateur_reserve_au_poste')
    mgr = nv.manager(desk.c)
    with mgr.lock:
        if mgr.session is not None and mgr.session.state not in nv.FINALS:
            raise Stop('une_seance_est_deja_en_cours')
        if mgr.normale_ouverte():
            raise Stop('fenetre_normale_ouverte')
        s = nv.Session(mgr, me, '%s : demande autorisée' % IG.SERVICES[row['service']]['nom'], row['dossier'], role)
        if not _changer(desk, row['id'], 'a_autoriser', 'en_cours', seance=s.id):
            raise Stop('demande_deja_decidee')
        mgr.session = s
        mission = Mission(desk.c, row['id'], s, pilote)
        mgr.thread = threading.Thread(target=mission.executer, name='seances56130', daemon=True)
        mgr.thread.start()
    desk.audit('seances56130_autorisee', {'demande': row['id'], 'service': row['service'], 'dossier': row['dossier'], 'par': str(me)[:80]})
    return {'id': row['id'], 'etat': 'en_cours', 'message': 'Séance ouverte. Connectez-vous vous-même dans la fenêtre du navigateur si le service le demande.'}


def ranger(desk, me, role, ident, texte, dossier='', word=False):
    """Réponse relue et corrigée par l'avocat → note du dossier (``integrations56129.rapporter`` : droits et accord relus)."""
    row = _ligne(desk, me, ident)
    if row['etat'] != 'a_relire':
        raise Stop('demande_deja_decidee')
    dossier = row['dossier'] or str(dossier or '')
    if not dossier:
        raise Stop('dossier_requis')
    texte = str(texte or '').strip()
    if not 1 <= len(texte) <= IG.MAX_REPONSE:
        raise Stop('reponse_invalide')
    IG.controle_dossier(desk, me, role, dossier)
    if not _changer(desk, row['id'], 'a_relire', 'rangee', dossier=dossier):   # d'abord l'état : jamais deux notes pour un double clic
        raise Stop('demande_deja_decidee')
    try:
        out = IG.rapporter(desk, me, role, row['service'], dossier, texte)     # noms déjà rétablis à l'affichage
    except Exception:
        _changer(desk, row['id'], 'rangee', 'a_relire', dossier=row['dossier'])
        raise
    message = out['message']
    if word:                                  # 5.6.133 (lot NAV) : le texte relu devient aussi un document Word du dossier
        from . import navigation133 as N
        try:
            nom, _ = N.type_document(row['question']) or ('Document', True)
            raw, _ = N.word(desk, N.cadrer(N.blocs_de_texte(IG.retablir(texte, json.loads(row['remplacements'] or '[]')))), nom)
            doc = N.deposer(desk, {'id': row['id'], 'dossier': dossier, 'owner': str(me)}, '%s (projet).docx' % nom, raw, 'seances56130')
            message += ' Document Word créé, à relire : ' + doc['chemin']
        except Exception:   # noqa: BLE001 — la note est déjà rangée : l'échec du Word est dit, rien n'est perdu
            message += ' Le document Word n’a pas pu être créé.'
    return {'id': row['id'], 'etat': 'rangee', 'message': message}


def ecarter(desk, me, role, ident):
    row = _ligne(desk, me, ident)
    if not _changer(desk, row['id'], 'a_relire', 'ecartee'):
        raise Stop('demande_deja_decidee')
    return {'id': row['id'], 'etat': 'ecartee', 'message': 'Réponse écartée : rien n’a été rangé dans le dossier.'}


def _assainir(desk):
    """Une demande « en cours » sans séance vivante (application fermée) : jamais renvoyée ; déjà partie, sa réponse reste à coller."""
    rows = desk.db.execute("SELECT id, seance, parti FROM seances56130_demandes WHERE etat='en_cours'").fetchall()
    if not rows:
        return
    from . import navigateur5673 as nv
    s = nv.manager(desk.c).session
    for r in rows:
        if s is None or s.id != r['seance'] or s.state in nv.FINALS:
            _changer(desk, r['id'], 'en_cours', 'a_relire' if r['parti'] else 'echec', motif='reponse_a_coller' if r['parti'] else 'service_redemarre')


# ------------------------------------------------------------------------------------------------ séance
class Pilote(PiloteNavigateur):
    def texte(self):
        return self.tab.text(200000)


def extraire(page, avant, envoye):
    """Texte apparu après la demande. Vide si la demande n'est pas retrouvée dans la page : on ne devine pas. Première occurrence retenue :
    un titre de conversation en trop se retire à la relecture, un passage perdu ne se verrait pas."""
    lignes = [x.strip() for x in str(page or '').splitlines()]
    voulu = [x.strip() for x in str(envoye).splitlines() if x.strip()]
    if not voulu:
        return ''
    fin = next((i for i, x in enumerate(lignes) if x.endswith(voulu[-1])), None)
    if fin is None:
        return ''
    anciennes = {x.strip() for x in str(avant or '').splitlines() if x.strip()}   # menus et pied de page, déjà là avant l'envoi
    garde = [x for x in lignes[fin + 1:] if x not in anciennes and x not in voulu and not TECHNIQUES.fullmatch(x)]
    return re.sub(r'\n{3,}', '\n\n', '\n'.join(garde)).strip()


class Mission:
    def __init__(self, cfg, ident, seance, pilote=None):
        self.cfg, self.ident, self.s, self.pilote = cfg, int(ident), seance, pilote
        self.horloge, self.dormir = time.monotonic, time.sleep   # points d'injection des essais
        self.pas = 2.0

    def _desk(self):
        from .desk import Desk
        return Desk(self.cfg)

    def garde(self):
        """Avant chaque geste : arrêt, main prise par l'avocat, puis accord, pause, arrêt d'urgence et réserve relus."""
        while True:
            if self.s.stop_flag:
                raise Stop('arrete_par_l_avocat')
            if not self.s.hold:
                break
            self.dormir(0.3)
        d = self._desk()
        try:
            _controler(d, self.row['owner'], self.row['role'], self.row)
        finally:
            d.db.close()

    def main(self, question, detail, kind='question'):
        self.s.note('Main à l’avocat', question)
        self.s.wait({'kind': kind, 'question': question, 'description': detail}, delai=ATTENTE_AVOCAT)
        self.s.state = 'en_cours'
        self.garde()

    def ouvrir(self, p):
        url = origine(self.row['service'])
        self.garde()
        p.ouvrir(url)
        self.s.url = url
        # Toujours une fois la main à l'avocat : sa page est inconnue (accueil public, formulaire de contact) et une conversation déjà ouverte
        # mêlerait deux dossiers. Il ouvre lui-même la conversation vide où la demande sera écrite.
        self.main('Ouvrez une nouvelle conversation dans %s' % self.nom, 'Connectez-vous vous-même si besoin, ouvrez une conversation vide, puis '
                  '« Reprendre ». AxiorHub y écrira la demande.', 'connexion')
        for _ in range(5):
            if p.verification():
                self.main('Vérification demandée par le site', 'Répondez-y vous-même dans la fenêtre du navigateur, puis « Reprendre ».')
            elif p.connexion_refusee() or p.connexion_requise():
                self.main('Connectez-vous à %s' % self.nom, 'Saisissez vous-même vos identifiants dans la fenêtre du navigateur, ouvrez une '
                          'conversation vide, puis « Reprendre ».', 'connexion')
            elif not chez_le_service(self.row['service'], p.adresse()):
                self.main('Page inattendue', 'Revenez sur la page de %s dans la fenêtre du navigateur, puis « Reprendre ».' % self.nom)
            else:
                return
        raise Stop('site_inattendu')

    def parti(self):
        """Noté AVANT le geste d'envoi : en cas de coupure, la demande est tenue pour partie et n'est jamais renvoyée."""
        d = self._desk()
        try:
            d.db.execute('UPDATE seances56130_demandes SET parti=?, modifie=? WHERE id=?', (_now(), _now(), self.ident))
            d.db.commit()
        finally:
            d.db.close()
        self.envoyee = True

    def envoyer(self, p):
        self.garde()
        if not chez_le_service(self.row['service'], p.adresse()):
            raise Stop('site_inattendu')
        if p.compter(('textbox',), CHAMP) != 1:
            self.parti()
            self.main('Collez la demande vous-même', 'Le champ de %s n’a pas été reconnu. Copiez « Ce qui partira » depuis la page Navigateur supervisé, collez-le '
                      'dans le champ, envoyez, puis « Reprendre ».' % self.nom)
            return
        p.saisir(('textbox',), CHAMP, self.row['envoye'])
        self.garde()
        if not chez_le_service(self.row['service'], p.adresse()):
            raise Stop('site_inattendu')
        if p.compter(('button',), ENVOI) != 1:
            self.parti()
            self.main('Envoyez la demande vous-même', 'La demande est écrite, mais le bouton d’envoi n’a pas été reconnu. Envoyez-la dans la fenêtre du '
                      'navigateur, puis « Reprendre ».')
            return
        self.parti()
        p.cliquer(('button',), ENVOI)
        self.s.note('Envoi', 'Demande envoyée une fois')

    def attendre(self, p, avant):
        debut = change = self.horloge()
        vu, texte = None, ''
        while True:
            self.garde()
            page = p.texte()
            texte = extraire(page, avant, self.row['envoye'])
            maintenant = self.horloge()
            if page != vu:
                vu, change = page, maintenant
            occupe = p.compter(('button',), OCCUPE) > 0
            if maintenant - debut >= DELAI_MAX:
                return texte, 'reponse_partielle' if texte else 'reponse_a_coller'
            if not occupe and maintenant - change >= (STABLE if texte else 5 * STABLE):
                return texte, '' if texte else 'reponse_a_coller'
            self.dormir(self.pas)

    def executer(self):
        self.envoyee, reponse, motif, etat = False, '', '', 'echec'
        d = self._desk()
        try:
            self.row = dict(d.db.execute('SELECT * FROM seances56130_demandes WHERE id=?', (self.ident,)).fetchone())
        finally:
            d.db.close()
        self.nom = IG.SERVICES[self.row['service']]['nom']
        try:
            p = self.pilote or self._pilote_reel()
            self.s.state = 'en_cours'
            self.s.note('Démarrage', self.nom)
            self.ouvrir(p)
            avant = p.texte()
            self.envoyer(p)
            reponse, motif = self.attendre(p, avant)
            etat = 'a_relire'
        except Stop as ex:
            motif = str(ex).split(':')[0]
            etat = 'arretee' if motif == 'arrete_par_l_avocat' else 'echec'
        except Exception as ex:   # noqa: BLE001 — la séance s'arrête proprement, la demande garde un motif
            motif = type(ex).__name__
        if self.envoyee and etat != 'a_relire':     # partie quand même : la réponse reste à relever à la main, jamais un second envoi
            etat, motif = 'a_relire', 'reponse_a_coller'
        try:
            d = self._desk()
            try:
                _changer(d, self.ident, 'en_cours', etat, motif=motif, reponse=reponse[:IG.MAX_REPONSE])
                d.audit('seances56130_fin', {'demande': self.ident, 'service': self.row['service'], 'etat': etat, 'motif': motif})
            finally:
                d.db.close()
        finally:
            self.s.pending, self.s.hold = None, False
            self.s.summary = ETATS[etat]
            self.s.error = motif if etat == 'echec' else ''
            self.s.state = {'a_relire': 'termine', 'arretee': 'arrete'}.get(etat, 'erreur')
            self.s.manager.persist(self.s)

    def _pilote_reel(self):
        from . import navigateur5673 as nv
        browser = self.s.manager._browser()
        return Pilote(nv.Tab(browser.cdp), browser, self.s.manager)


# ------------------------------------------------------------------------------------------------ carte de la page « Navigateur supervisé »
def liste(desk, me, limite=6):
    ensure_schema(desk)
    _assainir(desk)
    return desk.db.execute('SELECT * FROM seances56130_demandes WHERE owner=? ORDER BY id DESC LIMIT ?', (str(me), limite)).fetchall()


def signature(rows):
    return ' '.join('%d:%s' % (r['id'], r['etat']) for r in rows)


def _motif(code):
    return MESSAGES.get(code) or IG.MESSAGES.get(code) or ('Séance interrompue par une erreur du navigateur.' if code else '')


def _bouton(route, ident, libelle, discret=False, cache=''):
    return ('<form class="m5-form m5-inline" data-api="%s" data-reload="1"><input type="hidden" name="id" value="%d">%s<button class="ax-btn%s" '
            'type="submit">%s</button></form>') % (PREFIXE + route, ident, cache, ' ghost' if discret else '', e(libelle))


def _coche_word(r):
    from .navigation133 import type_document
    return ' checked' if type_document(r['question']) else ''


def _demande_html(r, options):
    nom = IG.SERVICES[r['service']]['nom']
    table = json.loads(r['remplacements'] or '[]')
    corps = '<p class="ax-muted">%s</p>' % e(_motif(r['motif'])) if r['motif'] else ''
    if r['etat'] in ('a_autoriser', 'en_cours'):
        corps += '<h4>Ce qui partira</h4><pre class="o113-texte se130-texte" tabindex="0">%s</pre>' % e(r['envoye'])
        if table:
            corps += '<details><summary>Noms remplacés (%d)</summary><ul class="se130-table">%s</ul></details>' % (
                len(table), ''.join('<li><code>%s</code> : <code>%s</code></li>' % (e(str(x.get('jeton') or '')), e(str(x.get('original') or ''))) for x in table))
    if r['etat'] == 'a_autoriser':
        corps += '<div class="ax-actions">%s%s</div>' % (
            _bouton('autoriser', r['id'], 'Autoriser cet envoi', cache='<input type="hidden" name="vue" value="%s">' % empreinte(r)),
            _bouton('refuser', r['id'], 'Refuser', True))
    if r['etat'] == 'en_cours':
        corps += '<p>Suivez la séance en haut de cette page. Vous pouvez prendre la main ou l’arrêter à tout moment.</p>'
    if r['etat'] == 'a_relire':
        choix = '' if r['dossier'] else ('<label>Dossier<select name="dossier" required><option value="">— choisir —</option>%s</select></label>' % options)
        corps += ('<form class="m5-form" data-api="%sranger" data-reload="1"><input type="hidden" name="id" value="%d"><label>Réponse, à relire et corriger'
                  '<textarea name="reponse" rows="12" maxlength="%d" required>%s</textarea></label>%s<label class="m5-check"><input type="checkbox" name="word"%s> Créer aussi un document Word</label><button class="ax-btn" type="submit">Ranger dans le '
                  'dossier</button></form>%s') % (PREFIXE, r['id'], IG.MAX_REPONSE, e(IG.retablir(r['reponse'], table)), choix, _coche_word(r),
                                                  _bouton('ecarter', r['id'], 'Ne pas garder', True))
        corps = ('<p>Réponse écrite par une IA externe. Comparez-la à celle de la fenêtre du service et vérifiez chaque source avant tout '
                 'usage.</p>') + corps
    return ('<details class="o113-demande se130-demande" id="seance-%d" data-etat="%s"%s><summary><strong>%s</strong> <span class="ax-badge">%s</span> '
            '<code>%s</code></summary>%s</details>') % (r['id'], r['etat'], ' open' if r['etat'] in ('a_autoriser', 'en_cours', 'a_relire') else '',
                                                        e(nom), e(ETATS[r['etat']]), e(r['question'][:90]), corps)


def carte_html(desk, prefix, me, role, options=''):
    """Carte « Haiku et Hector AI » ; absente tant qu'aucun des deux n'est activé et qu'aucune demande n'existe. ``options`` : dossiers
    visibles et non réservés (déjà échappés par la page)."""
    if role not in IG.ROLES_IA:
        return ''
    ouverts, rows = actifs(desk), liste(desk, me)
    if not ouverts and not rows:
        return ''
    if ouverts:
        form = ('<form class="m5-form" data-api="%spreparer" data-reload="1"><label>Service<select name="service">%s</select></label>'
                '<label>Dossier<select name="dossier"><option value="">— aucun —</option>%s</select></label><label>Demande<textarea name="question" '
                'rows="4" maxlength="%d" required></textarea></label><button class="ax-btn" type="submit">Préparer</button></form>') % (
            PREFIXE, ''.join('<option value="%s">%s</option>' % (s, e(IG.SERVICES[s]['nom'])) for s in ouverts), options, IG.MAX_QUESTION)
    else:
        form = '<p class="notice">Aucun de ces services n’est activé. Un administrateur les active dans Paramètres › Intégrations.</p>'
    return ('<section class="ax-card se130" id="seances56130" data-se130="%s" data-se130-api="%s"><h2>Haiku et Hector AI</h2><p class="ax-muted">Les noms sont '
            'remplacés avant l’envoi. Vous lisez le texte exact, vous autorisez, puis vous vous connectez vous-même au service.</p>%s%s'
            '<script defer src="%s"></script></section>') % (
        e(signature(rows), quote=True), e(prefix + '/api440/' + PREFIXE + 'etat', quote=True), form, ''.join(_demande_html(r, options) for r in rows),
        e(prefix + '/static/v56130-seances.js', quote=True))


# ------------------------------------------------------------------------------------------------ routes /api440/m56130/seances/*
GESTES = ('preparer', 'autoriser', 'refuser', 'ranger', 'ecarter')
STATUTS = {'role_insuffisant': '403 Forbidden', 'origine_ou_csrf_refuse': '403 Forbidden', 'dossier_reserve': '403 Forbidden',
           'introuvable': '404 Not Found', 'dossier_absent': '404 Not Found', 'service_inconnu': '404 Not Found',
           **{k: '409 Conflict' for k in ('service_inactif', 'arret_urgence', 'ia_en_pause', 'demande_deja_decidee', 'demande_changee',
                                          'navigateur_reserve_au_poste', 'une_seance_est_deja_en_cours', 'fenetre_normale_ouverte')}}


def allowed(role, method, api):
    route = str(api or '').split('?', 1)[0]
    route = route[len(PREFIXE):] if route.startswith(PREFIXE) else ''
    return role in IG.ROLES_IA and (route == 'etat' if method in ('GET', 'HEAD') else method == 'POST' and route in GESTES)


def api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor
    me, role = actor(env)
    route = name.split('?', 1)[0][len(PREFIXE):]
    try:
        if not allowed(role, method, name):
            raise Stop('role_insuffisant')
        if method in ('GET', 'HEAD'):
            return IG._json({'signature': signature(liste(desk, me))})
        from .web440 import check_post
        d = check_post(env, auth)
        if route == 'preparer':
            out = preparer(desk, me, role, str(d.get('service') or ''), d.get('question'), str(d.get('dossier') or ''))
        elif route == 'autoriser':
            out = autoriser(desk, me, role, d.get('id'), d.get('vue'), auth=auth)
        elif route == 'refuser':
            out = refuser(desk, me, role, d.get('id'))
        elif route == 'ranger':
            out = ranger(desk, me, role, d.get('id'), d.get('reponse'), d.get('dossier'), word=d.get('word') in (True, 'true', '1', 'on', 1))
        else:
            out = ecarter(desk, me, role, d.get('id'))
        return IG._json(out)
    except Stop as ex:
        code = str(ex).split(':')[0]
        message = MESSAGES.get(code) or IG.MESSAGES.get(code)
        if not message:
            from .erreurs5634 import explain
            message = explain(code)
        return IG._json({'error': code, 'message': message}, STATUTS.get(code, '422 Unprocessable Entity'))
