"""5.6.122 (lots PT1 et PT4, cahier 5.6.122 « Packs téléchargeables, Aujourd'hui par défaut, Paramètres rangés ») : rubrique
Paramètres › « Droit applicable et packs ».

- **PT4 — le droit choisi règle les outils** : selon le droit du cabinet (et son pack), le logiciel PROPOSE d'activer ou de désactiver les
  compétences (skills) et les sources ou connecteurs (MCP, registres, données publiques) adaptés ; il liste aussi les connaissances du pack
  (sources officielles, trames). Règles :
  * rien ne change avant le geste « Appliquer ces changements » de l'administrateur, sur l'aperçu montré (empreinte vérifiée : un aperçu
    périmé est refusé) ;
  * un choix fait à la main par le cabinet (compétence : ``user_choice`` ; source : ``activation_origine == 'utilisateur'``) n'est JAMAIS
    remplacé ; il est montré « choix du cabinet » ;
  * une source du droit choisi qui demande une connexion, une clé ou un test reste « à régler » : rien n'est activé, aucun appel ;
  * une compétence ou une source d'un AUTRE droit, activée sans choix exprès, est proposée à la désactivation (B04, B05 du cahier joint :
    jamais un registre français ni une compétence espagnole pour un dossier québécois) ; une compétence française reste (méthode générale) ;
  * chaque application est inscrite au journal (avant, après) et se défait (« Revenir à l'état précédent ») ; un élément modifié depuis
    par une personne n'est pas touché par le retour, et le dit.
- **PT1 — packs** : liste des packs installés (version, relecture), « Télécharger depuis le catalogue signé (GitHub) » et import de fichier
  (page ``/packs-de-droit`` : signature et empreintes vérifiées, rien d'automatique), « Désactiver » / « Réactiver » un pack sans le
  supprimer (le pack français et un droit utilisé par le cabinet ou un dossier ne se désactivent pas).
"""
from html import escape as e
import hashlib
import json
import uuid

from .common import Stop

PREFIXE = 'm56122/droit/'
ROUTES_GET = ('apercu',)
ROUTES_POST = ('appliquer', 'revenir', 'pack-actif')
CLE_DESACTIVES = 'packs56122:desactives'
SCHEMA = '''
CREATE TABLE IF NOT EXISTS droit56122_journal(id TEXT PRIMARY KEY, code TEXT NOT NULL, acteur TEXT NOT NULL, quand TEXT NOT NULL, changements TEXT NOT NULL,
    etat TEXT NOT NULL DEFAULT 'applique', annule_par TEXT NOT NULL DEFAULT '', annule_le TEXT NOT NULL DEFAULT '');
'''
EXPORT = ()
EXPORT_EXCLUES = (('droit56122_journal', 'journal technique des réglages d’outils changés selon le droit du cabinet (aucun contenu de dossier)'),)
# champs couverts par droit (codes de ``sources5632.PROVIDERS['…']['territories']``) ; « INT » : neutre, jamais changé
ZONES = {'FR': ('FR', 'UE', 'CEDH'), 'CA-QC': ('CA-QC', 'CA-FED'), 'CA-FED': ('CA-FED',), 'DE': ('DE-BUND', 'DE', 'UE'), 'ES': ('ES-ETAT', 'ES', 'UE'),
         'UK-EAW': ('GB-EAW', 'GB'), 'US': ('US',), 'BE': ('BE', 'UE', 'CEDH'), 'CH': ('CH',), 'FI': ('FI', 'UE', 'CEDH')}
NEUTRES = ('INT',)
LIBELLE_ETAT = {'a_appliquer': 'Proposé', 'choix_du_cabinet': 'Choix du cabinet, conservé', 'a_regler': 'À régler (connexion, clé ou test)'}
MESSAGES = {'apercu_perime': 'Les réglages ont changé depuis l’aperçu : relisez la liste puis appliquez de nouveau.',
            'rien_a_appliquer': 'Aucun changement à appliquer pour ce droit.', 'journal_introuvable': 'Changement introuvable ou déjà défait.',
            'pack_francais_toujours_actif': 'Le pack français reste toujours actif (droit livré avec le logiciel).',
            'pack_utilise': 'Ce droit est utilisé par le cabinet ou par un dossier : il ne peut pas être désactivé.',
            'pack_inconnu': 'Pack inconnu.', 'role_insuffisant': 'Réservé à l’administrateur du cabinet.', 'route_inconnue': 'Action inconnue.'}


def schema(desk):
    desk.db.executescript(SCHEMA)


def zones(code):
    code = str(code or '')
    if code in ZONES:
        return ZONES[code]
    if code.startswith('CA-'):
        return (code, 'CA-FED')
    return (code,)


def _compatible(territoires, code):
    t = set(territoires or ())
    return not t or bool(t & set(NEUTRES)) or bool(t & set(zones(code)))


def _pratiques(desk, code):
    """5.6.122 (lot DM, DM1) : le droit examiné et les droits secondaires pratiqués par le cabinet ; leurs sources et compétences ne sont
    jamais proposées à la désactivation."""
    try:
        from .juridiction56120 import droits_secondaires_cabinet
        autres = [c for c in droits_secondaires_cabinet(desk) if c != code]
    except Exception:   # noqa: BLE001
        autres = []
    return [code] + autres


# ------------------------------------------------------------------------------------------------ aperçu (aucune écriture)
def _competences(desk, code):
    from . import competences5632 as c
    from .packs56121 import dossier_du_code
    out = []
    try:
        rows = c.listing(desk, 'cabinet')
    except Exception:   # noqa: BLE001 — registre illisible : rien n'est proposé, l'aperçu le dit
        return [], 'Compétences illisibles : aucun changement proposé.'
    for s in rows:
        st = desk.db.execute('SELECT * FROM skill_state5632 WHERE id=?', (s['id'],)).fetchone()
        if not st or st['scope'] != 'cabinet' or str(s['id']).startswith('builtin.'):
            continue                                   # compétences livrées : leurs propres règles (droit étranger, méthode générale)
        manifest = json.loads(c._row(desk, s['id'], s['version'])['manifest'])
        zones_skill = manifest.get('jurisdictions') or []
        if isinstance(zones_skill, str):
            zones_skill = [zones_skill]
        if not zones_skill:
            continue                                   # compétence générale : jamais changée par le droit
        propre = any(dossier_du_code(z) == dossier_du_code(x) for z in zones_skill for x in _pratiques(desk, code))
        francaise = 'FR' in zones_skill
        actif = bool(st['enabled'])
        voulu = actif
        if propre and not actif and not francaise:   # les méthodes françaises livrées éteintes le restent : leur activation est un choix
            voulu, motif = True, 'compétence déclarée pour ce droit'
        elif not propre and not francaise and actif:
            voulu, motif = False, 'compétence déclarée pour un autre droit (%s)' % ', '.join(zones_skill)
        else:
            continue
        out.append({'type': 'competence', 'id': s['id'], 'libelle': s.get('name') or s['id'], 'avant': actif, 'apres': voulu, 'motif': motif,
                    'etat': 'choix_du_cabinet' if st['user_choice'] else 'a_appliquer'})
    return out, ''


def _sources(desk, code):
    from . import sources5632 as S
    out = []
    for pid, p in S.PROVIDERS.items():
        item = S._item(desk, pid) or {}
        actif = bool(item.get('enabled'))
        compatible = any(_compatible(p.get('territories'), x) for x in _pratiques(desk, code))
        neutre = bool(set(p.get('territories') or ()) & set(NEUTRES))
        explicite = item.get('activation_origine') == 'utilisateur'
        libelle = '%s (%s)' % (p.get('name') or pid, ', '.join(p.get('territories') or ()))
        if actif and not compatible:
            out.append({'type': 'source', 'id': pid, 'libelle': libelle, 'avant': True, 'apres': False, 'motif': 'source d’un autre droit',
                        'etat': 'choix_du_cabinet' if explicite else 'a_appliquer'})
        elif not actif and compatible and not neutre and p.get('category', 'droit') == 'droit':
            test = item.get('last_test') or {}
            pret = bool(item) and p.get('qualified') and test.get('status') == 'ok' and int(test.get('secret_version') or 0) == int(item.get('secret_version') or 0)
            if explicite:
                etat = 'choix_du_cabinet'
            else:
                etat = 'a_appliquer' if pret else 'a_regler'
            out.append({'type': 'source', 'id': pid, 'libelle': libelle, 'avant': False, 'apres': True,
                        'motif': 'source de ce droit' + ('' if pret else ' : connexion et test à faire dans Paramètres › Recherche juridique'), 'etat': etat})
    return out


def connaissances(code):
    """Connaissances du pack (information) : sources officielles, trames, fiches à relire."""
    from .routage56122 import canon
    try:
        from .routage56122 import catalogue
        info = catalogue().get(canon(code), {}) or catalogue().get(code, {})
    except Exception:   # noqa: BLE001 — registre du routage illisible
        info = {}
    return {'sources': [s for s in info.get('sources') or [] if isinstance(s, dict)][:12], 'trames': sorted((info.get('tasks') or {}).keys()),
            'etat': info.get('state') or '', 'version': info.get('version') or ''}


def _empreinte(changements):
    return hashlib.sha256(json.dumps([(c['type'], c['id'], c['avant'], c['apres'], c['etat']) for c in changements], sort_keys=True).encode()).hexdigest()[:24]


def apercu(desk, code=None):
    from .juridiction56120 import droit_cabinet, libelle
    code = code or droit_cabinet(desk)
    comp, note = _competences(desk, code)
    changements = comp + _sources(desk, code)
    return {'code': code, 'libelle': libelle(code), 'changements': changements, 'empreinte': _empreinte(changements),
            'a_appliquer': sum(1 for c in changements if c['etat'] == 'a_appliquer'), 'note': note, 'connaissances': connaissances(code)}


# ------------------------------------------------------------------------------------------------ appliquer, revenir
def _ecrire(desk, c, valeur, retour=False):
    from . import sources5632 as S
    from . import extensions364 as ext
    if c['type'] == 'competence':
        cur = desk.db.execute('UPDATE skill_state5632 SET enabled=?, updated=? WHERE id=? AND user_choice=0', (1 if valeur else 0, desk.now(), c['id']))
        return bool(cur.rowcount)
    item = S._item(desk, c['id'])
    if not item or item.get('activation_origine') == 'utilisateur':
        return False
    if valeur:
        try:   # activation : qualification et test exigés ; retour à l'état d'avant : la source était déjà qualifiée et active
            if retour:
                ext.set_enabled(desk, S.item_id(c['id']), True, reviewed=True)
            else:
                S.enable(desk, c['id'], True)
        except Stop:
            return False
        item = S._item(desk, c['id'])
        item['activation_demandee'] = True
    else:
        ext.set_enabled(desk, S.item_id(c['id']), False, reviewed=True)
        item = S._item(desk, c['id']) or item
        item['activation_demandee'] = False
    item['activation_origine'] = 'pack56122'
    S._save(desk, item)
    return True


def appliquer(desk, acteur, empreinte):
    schema(desk)
    a = apercu(desk)
    if str(empreinte or '') != a['empreinte']:
        raise Stop('apercu_perime')
    faits = []
    for c in a['changements']:
        if c['etat'] == 'a_appliquer' and _ecrire(desk, c, c['apres']):
            faits.append({k: c[k] for k in ('type', 'id', 'libelle', 'avant', 'apres', 'motif')})
    if not faits:
        raise Stop('rien_a_appliquer')
    jid = uuid.uuid4().hex
    desk.db.execute('INSERT INTO droit56122_journal(id,code,acteur,quand,changements) VALUES(?,?,?,?,?)',
                    (jid, a['code'], str(acteur[0]), desk.now(), json.dumps(faits, ensure_ascii=False)))
    desk.db.commit()
    desk.audit('droit56122_applique', {'id': jid, 'code': a['code'], 'changements': len(faits)})
    return {'id': jid, 'message': '%d changement(s) appliqué(s) pour le %s. Vous pouvez revenir à l’état précédent depuis le journal.' % (len(faits), a['libelle'])}


def _etat_actuel(desk, c):
    from . import sources5632 as S
    if c['type'] == 'competence':
        st = desk.db.execute('SELECT enabled, user_choice FROM skill_state5632 WHERE id=?', (c['id'],)).fetchone()
        return (bool(st['enabled']), bool(st['user_choice'])) if st else (None, True)
    item = S._item(desk, c['id']) or {}
    return bool(item.get('enabled')), item.get('activation_origine') == 'utilisateur'


def revenir(desk, acteur, jid):
    schema(desk)
    row = desk.db.execute("SELECT * FROM droit56122_journal WHERE id=? AND etat='applique'", (str(jid or ''),)).fetchone()
    if not row:
        raise Stop('journal_introuvable')
    rendus, laisses = 0, []
    for c in json.loads(row['changements']):
        actuel, explicite = _etat_actuel(desk, c)
        if explicite or actuel != c['apres']:
            laisses.append(c['libelle'])                 # modifié depuis par une personne : jamais écrasé
            continue
        if _ecrire(desk, dict(c, etat='a_appliquer'), c['avant'], retour=True):
            rendus += 1
    desk.db.execute("UPDATE droit56122_journal SET etat='annule', annule_par=?, annule_le=? WHERE id=?", (str(acteur[0]), desk.now(), row['id']))
    desk.db.commit()
    desk.audit('droit56122_annule', {'id': row['id'], 'rendus': rendus, 'laisses': len(laisses)})
    return {'message': '%d réglage(s) remis comme avant.' % rendus + (' Laissés tels quels car modifiés depuis : %s.' % ', '.join(laisses) if laisses else '')}


def journal(desk, limite=10):
    schema(desk)
    return [dict(r, changements=json.loads(r['changements'])) for r in desk.db.execute('SELECT * FROM droit56122_journal ORDER BY quand DESC LIMIT ?', (limite,))]


# ------------------------------------------------------------------------------------------------ PT1 : désactiver un pack
def desactives(desk):
    try:
        return set(desk.settings(CLE_DESACTIVES, []) or [])
    except Exception:   # noqa: BLE001
        return set()


def _utilises(desk):
    from .juridiction56120 import droit_cabinet
    out = {droit_cabinet(desk)}
    try:
        out |= {r[0] for r in desk.db.execute("SELECT DISTINCT droit FROM juridiction56120_dossiers WHERE droit<>''")}
    except Exception:   # noqa: BLE001 — table absente : aucun dossier réglé
        pass
    return out


def pack_actif(desk, acteur, code, actif):
    from .juridiction56120 import DROITS_CABINET
    code = str(code or '')
    if code not in DROITS_CABINET:
        raise Stop('pack_inconnu')
    if code == 'FR' and not actif:
        raise Stop('pack_francais_toujours_actif')
    if not actif and code in _utilises(desk):
        raise Stop('pack_utilise')
    liste = desactives(desk)
    liste = (liste - {code}) if actif else (liste | {code})
    desk.setting(CLE_DESACTIVES, sorted(liste))
    desk.audit('droit56122_pack', {'code': code, 'actif': bool(actif), 'par': str(acteur[0])})
    return {'message': ('Pack réactivé : il est de nouveau proposé.' if actif else 'Pack désactivé : il n’est plus proposé ; rien n’est supprimé.')}


# ------------------------------------------------------------------------------------------------ rubrique de Paramètres
def section_html(desk, prefix, role):
    from .juridiction56120 import DROITS_CABINET, DROITS_TELECHARGEABLES, disponible, droit_cabinet, libelle
    admin = role == 'administrateur'
    actuel = droit_cabinet(desk)
    tete = ('<details class="p5621-section p5660-sec" id="droit-cabinet"><summary>Droit du cabinet</summary><section class="ax-card">'
            '<p>Droit applicable du cabinet : <strong>%s</strong>. <a href="%s">Changer le droit du cabinet</a> (écran « ce qui change » avant '
            'd’enregistrer). Un dossier peut relever d’un autre droit : réglage sur sa fiche.</p><p class="ax-muted">Par défaut : droit français.</p>'
            '</section></details>') % (e(libelle(actuel)), e(prefix + '/parametres?rubrique=cabinet#juridiction56120', quote=True))
    # PT1 — packs
    lignes, off = '', desactives(desk)
    for code in DROITS_CABINET:
        installe = disponible(desk, code) or code in off
        if not installe:
            # 5.6.124 (constat de l'avocat : droit canadien hors Québec introuvable) : un pack publié au catalogue signé mais pas encore
            # installé est montré, avec le lien de téléchargement (rien n'est téléchargé sans l'action de l'administrateur)
            if code in DROITS_TELECHARGEABLES:
                lien = ('<a class="ax-btn ghost" href="%s">Télécharger</a>' % e(prefix + '/packs-de-droit?pack=' + code, quote=True)) if admin else \
                    '<span class="ax-muted">À télécharger par l’administrateur</span>'
                lignes += '<tr class="d124-catalogue"><th scope="row">%s</th><td>disponible au catalogue signé (cadrage, à relire)</td><td>%s</td></tr>' % (
                    e(libelle(code)), lien)
            continue
        etat = 'désactivé' if code in off else 'actif'
        bouton = ''
        if admin and code != 'FR':
            bouton = ('<form class="m5-form m5-inline" data-api="%spack-actif" data-reload><input type="hidden" name="code" value="%s">'
                      '<input type="hidden" name="actif" value="%s"><button class="ax-btn ghost" type="submit">%s</button></form>') % (
                PREFIXE, e(code, quote=True), '1' if code in off else '', 'Réactiver' if code in off else 'Désactiver')
        lignes += '<tr><th scope="row">%s</th><td>%s</td><td>%s</td></tr>' % (e(libelle(code)), e(etat), bouton)
    packs = ('<details class="p5621-section p5660-sec" id="packs-droit"><summary>Packs de droit</summary><section class="ax-card">'
             '<p>Un pack décrit un droit (cadrage de l’IA, jours fériés, taxes, registres, trames, fonctions). Le pack français est livré avec le '
             'logiciel ; les autres se téléchargent depuis le catalogue signé publié sur GitHub, ou s’importent depuis un fichier, sans connexion. '
             'Signature et empreintes sont vérifiées avant toute installation ; rien n’est téléchargé automatiquement ; une mise à jour garde les '
             'adaptations du cabinet.</p>'
             '<p><a class="ax-btn" href="%s">Télécharger ou mettre à jour depuis le catalogue signé (GitHub)</a> <a class="ax-btn ghost" href="%s">'
             'Importer un pack depuis un fichier</a></p>'
             '<table class="ax-table"><thead><tr><th scope="col">Droit</th><th scope="col">État</th><th scope="col">Action</th></tr></thead><tbody>%s</tbody></table>'
             '<p class="ax-muted">Désactiver un pack ne supprime rien : il n’est plus proposé pour le cabinet ni pour les dossiers. Le droit du '
             'cabinet ou d’un dossier ne se désactive pas.</p></section></details>') % (
        e(prefix + '/packs-de-droit', quote=True), e(prefix + '/packs-de-droit#imports', quote=True), lignes)
    # PT4 — outils réglés par le droit
    a = apercu(desk, actuel)
    corps = ''
    for c in a['changements']:
        corps += '<tr class="d122-%s"><th scope="row">%s</th><td>%s</td><td>%s → %s</td><td>%s</td><td>%s</td></tr>' % (
            c['etat'], e(c['libelle']), 'Compétence' if c['type'] == 'competence' else 'Source ou connecteur', 'activé' if c['avant'] else 'désactivé',
            'activé' if c['apres'] else 'désactivé', e(c['motif']), e(LIBELLE_ETAT[c['etat']]))
    tableau = ('<table class="ax-table"><thead><tr><th scope="col">Élément</th><th scope="col">Type</th><th scope="col">Changement</th>'
               '<th scope="col">Pourquoi</th><th scope="col">État</th></tr></thead><tbody>%s</tbody></table>' % corps) if corps else \
        '<p>Les compétences et sources activées correspondent déjà au %s.</p>' % e(a['libelle'])
    action = ''
    if admin and a['a_appliquer']:
        action = ('<form class="m5-form" data-api="%sappliquer" data-reload><input type="hidden" name="empreinte" value="%s">'
                  '<button class="ax-btn" type="submit">Appliquer ces %d changement(s)</button></form>') % (PREFIXE, e(a['empreinte'], quote=True), a['a_appliquer'])
    k = a['connaissances']
    savoirs = ''.join('<li><a href="%s" target="_blank" rel="noopener noreferrer">%s</a></li>' % (e(s.get('url', ''), quote=True), e(s.get('nom', '')))
                      for s in k['sources'] if str(s.get('url', '')).startswith('https://'))
    savoirs = ('<p>Connaissances du pack (%s%s) : sources officielles ci-dessous%s.</p><ul>%s</ul>' % (
        'version %s' % k['version'] if k['version'] else 'version livrée', ', ' + k['etat'] if k['etat'] else '',
        ' et %d trame(s) de travail à relire' % len(k['trames']) if k['trames'] else '', savoirs)) if savoirs else ''
    hist = ''
    for j in journal(desk):
        retour = ''
        if admin and j['etat'] == 'applique':
            retour = ('<form class="m5-form m5-inline" data-api="%srevenir" data-reload><input type="hidden" name="id" value="%s">'
                      '<button class="ax-btn ghost" type="submit">Revenir à l’état précédent</button></form>') % (PREFIXE, e(j['id'], quote=True))
        hist += '<li>%s — %s : %d changement(s) par %s%s %s</li>' % (
            e(j['quand'][:16].replace('T', ' ')), e(libelle(j['code'])), len(j['changements']), e(j['acteur']),
            ' (défait le %s)' % e(j['annule_le'][:16].replace('T', ' ')) if j['etat'] == 'annule' else '', retour)
    outils = ('<details class="p5621-section p5660-sec" id="outils-du-droit"><summary>Ce que le droit active ou désactive</summary><section class="ax-card">'
              '<p>Pour le <strong>%s</strong>, voici les compétences et les sources (connecteurs MCP, registres, données publiques) à activer ou à '
              'désactiver. Rien ne change avant votre clic ; un choix fait à la main par le cabinet n’est jamais remplacé ; une source qui demande '
              'une connexion ou une clé reste « à régler » et n’est jamais appelée ; tout changement se défait depuis le journal.</p>%s%s%s%s'
              '<h3>Journal</h3>%s</section></details>') % (
        e(a['libelle']), '<p class="ax-alert">%s</p>' % e(a['note']) if a['note'] else '', tableau, action, savoirs,
        '<ul class="d122-journal">%s</ul>' % hist if hist else '<p class="ax-muted">Aucun changement appliqué pour l’instant.</p>')
    cadrage = ('<details class="p5621-section p5660-sec" id="cadrage-ia"><summary>Cadrage de l’IA</summary><section class="ax-card"><p>Texte qui '
               'cadre l’IA selon le droit et la nature de l’acte : <a href="%s">Paramètres du cadrage</a>.</p></section></details>') % e(prefix + '/cadrage-ia', quote=True)
    return tete + packs + outils + cadrage


def allowed(role, method, api):
    route = str(api or '').split('?', 1)[0]
    route = route[len(PREFIXE):] if route.startswith(PREFIXE) else ''
    if method == 'GET':
        return role in ('administrateur', 'avocat') and route in ROUTES_GET
    return method == 'POST' and role == 'administrateur' and route in ROUTES_POST


def _out(valeur, status='200 OK'):
    return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(valeur, ensure_ascii=False, default=str),
            'headers': [('Cache-Control', 'private, no-store')]}


def api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor
    try:
        owner, role = actor(env)
        route = str(name or '')[len(PREFIXE):].split('?', 1)[0] if str(name or '').startswith(PREFIXE) else ''
        if not allowed(role, method, PREFIXE + route):
            raise Stop('role_insuffisant' if route in ROUTES_GET + ROUTES_POST else 'route_inconnue')
        if method == 'GET':
            return _out(apercu(desk, str(args.get('code') or '') or None))
        from .web440 import check_post
        data = check_post(env, auth)
        if route == 'appliquer':
            return _out(appliquer(desk, (owner, role), data.get('empreinte')))
        if route == 'revenir':
            return _out(revenir(desk, (owner, role), data.get('id')))
        return _out(pack_actif(desk, (owner, role), data.get('code'), str(data.get('actif') or '') in ('1', 'true', 'on', 'True')))
    except Stop as erreur:
        code = str(erreur).split(':')[0]
        return _out({'error': code, 'message': MESSAGES.get(code) or 'Action impossible (%s).' % code},
                    {'role_insuffisant': '403 Forbidden', 'route_inconnue': '404 Not Found', 'apercu_perime': '409 Conflict'}.get(code, '400 Bad Request'))
