"""5.6.127 (lot QF) : qualifier, en conditions réelles, les fonctions restées à l'état d'essai — page « Maturité des fonctions ».

Le cahier 5.6.127 (point 3, adoption) liste des fonctions livrées mais jamais essayées sur la vraie installation du cabinet : panneau
ONLYOFFICE, Euro-Office, mode Bunker avec la vraie copie des codes (LEGI), pilotage de l'ordinateur sous Ubuntu et sous macOS, PolyTalk et
Speakr (« Bientôt disponible »), adaptateur vocal Fonoster (ligne SIP du cabinet), ExApp Nextcloud (installation réelle par HaRP, migration
depuis une installation serveur).

- Chaque fonction a ce qui reste à essayer (``A_ESSAYER``) et un état : **à qualifier**, **qualifiée** (date, auteur et ce qui a été
  réellement essayé, obligatoire) ou **retirée** (motif obligatoire). L'historique des décisions est gardé.
- Les essais se font AVEC l'avocat : clés, ligne SIP et serveur sont les siens ; rien n'est configuré à sa place, et ce registre ne lance
  aucun essai. Il ne change pas non plus le comportement des fonctions : « qualifiée » est la décision qui permettra, dans une version
  suivante, de retirer la mention « Bientôt disponible » ou « version de développement » de la fonction (une ligne de code relue).
- Réglage : administrateur seulement ; affichage : Paramètres › Démarrer, sous « Fonctions du cabinet ».
"""
from datetime import datetime, timezone
from html import escape as e
import json

from .common import Stop

CLE = 'qualification56127:registre'
PREFIXE = 'm56127/qualification/'
ETATS = {'a_qualifier': 'À qualifier', 'qualifiee': 'Qualifiée', 'retiree': 'Retirée'}
FONCTIONS = (
    ('onlyoffice', 'Panneau ONLYOFFICE', 'Ouvrir, modifier et enregistrer un document du cabinet dans le panneau, avec le serveur ONLYOFFICE du cabinet.'),
    ('euro_office', 'Euro-Office', 'Même essai que ONLYOFFICE avec Euro-Office, sur le serveur du cabinet.'),
    ('bunker_legi', 'Mode Bunker avec la copie des codes (LEGI)', 'Télécharger la vraie copie LEGI, couper Internet, retrouver un article et sa version en vigueur.'),
    ('pilotage_ubuntu', 'Pilotage de l’ordinateur sous Ubuntu', 'Tâche simple pilotée sur un poste Ubuntu du cabinet, arrêt d’urgence compris.'),
    ('pilotage_macos', 'Pilotage de l’ordinateur sous macOS', 'Même essai sur un Mac (autorisations d’accessibilité et d’enregistrement d’écran).'),
    ('polytalk', 'PolyTalk (traduction en direct)', 'Lanceur installé sur le serveur, une conversation réelle traduite dans les deux sens.'),
    ('speakr', 'Speakr (Réunions)', 'Lanceur installé sur le serveur, une réunion enregistrée puis transcrite et résumée.'),
    ('fonoster', 'Adaptateur vocal Fonoster', 'Appel réel sur la ligne SIP du cabinet : décroché, message, raccroché, journal.'),
    ('conduite', 'Conduite des dossiers (impayé commercial)', 'Un vrai impayé suivi de l’ouverture à la clôture, chaque projet relu et chaque montant confirmé par l’avocat.'),
    ('postgresql', 'PostgreSQL pour la conduite', 'Passage de la base intégrée à PostgreSQL sur le serveur du cabinet, travail pendant quelques jours, puis essai du retour.'),
    ('exapp', 'ExApp Nextcloud', 'Installation réelle par HaRP, migration depuis une installation serveur, puis décision sur la mention « version de développement ».'),
)
IDS = {f[0] for f in FONCTIONS}
MESSAGES = {'introuvable': 'Fonction introuvable.', 'role_insuffisant': 'Seul un administrateur enregistre une qualification.',
            'essai_requis': 'Dites ce qui a été réellement essayé (10 caractères au moins).', 'motif_requis': 'Donnez le motif du retrait.',
            'etat_invalide': 'État inconnu.', 'origine_ou_csrf_refuse': 'Requête refusée : rechargez la page.'}
STATUTS = {'introuvable': '404 Not Found', 'role_insuffisant': '403 Forbidden', 'origine_ou_csrf_refuse': '403 Forbidden'}


def registre(desk):
    brut = desk.settings(CLE, {}) or {}
    out = {}
    for fid, nom, essai in FONCTIONS:
        r = brut.get(fid) if isinstance(brut, dict) and isinstance(brut.get(fid), dict) else {}
        out[fid] = {'id': fid, 'nom': nom, 'a_essayer': essai, 'etat': r.get('etat') if r.get('etat') in ETATS else 'a_qualifier',
                    'le': str(r.get('le') or ''), 'par': str(r.get('par') or ''), 'essaye': str(r.get('essaye') or ''),
                    'historique': [h for h in (r.get('historique') or []) if isinstance(h, dict)][-20:]}
    return out


def enregistrer(desk, acteur, data):
    owner, role = acteur
    if role != 'administrateur':
        raise Stop('role_insuffisant')
    fid = str(data.get('fonction') or '')
    if fid not in IDS:
        raise Stop('introuvable')
    etat = str(data.get('etat') or '')
    if etat not in ETATS:
        raise Stop('etat_invalide')
    texte = ' '.join(str(data.get('essaye') or '').split())[:1500]
    if etat == 'qualifiee' and len(texte) < 10:
        raise Stop('essai_requis')
    if etat == 'retiree' and len(texte) < 3:
        raise Stop('motif_requis')
    brut = desk.settings(CLE, {}) or {}
    brut = brut if isinstance(brut, dict) else {}
    courant = registre(desk)[fid]
    le = datetime.now(timezone.utc).isoformat(timespec='seconds')
    historique = courant['historique'] + ([{k: courant[k] for k in ('etat', 'le', 'par', 'essaye')}] if courant['le'] else [])
    brut[fid] = {'etat': etat, 'le': le, 'par': str(owner)[:120], 'essaye': texte, 'historique': historique[-20:]}
    desk.setting(CLE, brut)
    desk.audit('qualification56127', {'fonction': fid, 'etat': etat})
    return {'ok': True, 'message': '%s : %s.' % (dict((f[0], f[1]) for f in FONCTIONS)[fid], ETATS[etat].lower())}


def _date_fr(iso):
    try:
        return datetime.fromisoformat(iso).strftime('%d/%m/%Y')
    except ValueError:
        return ''


def section_html(desk, prefix, role):
    r = registre(desk)
    admin = role == 'administrateur'
    lignes = ''
    for fid, nom, _essai in FONCTIONS:
        x = r[fid]
        etat = '<span class="soc122-niveau qf127-%s">%s</span>' % (x['etat'], e(ETATS[x['etat']]))
        detail = ''
        if x['etat'] != 'a_qualifier':
            detail = '<br><small>%s le %s par %s : %s</small>' % (e(ETATS[x['etat']]), e(_date_fr(x['le'])), e(x['par']), e(x['essaye']))
        form = ''
        if admin:
            form = ('<details><summary>Enregistrer le résultat</summary><form data-qf127 data-fonction="%s">'
                    '<label><input type="radio" name="etat" value="qualifiee" required> Qualifiée</label> '
                    '<label><input type="radio" name="etat" value="retiree"> Retirée</label> '
                    '<label><input type="radio" name="etat" value="a_qualifier"> À qualifier de nouveau</label><br>'
                    '<label>Ce qui a été réellement essayé (ou motif du retrait)<br><textarea name="essaye" rows="2" maxlength="1500"></textarea></label><br>'
                    '<button type="submit" class="ax-btn ghost">Enregistrer</button> <span role="status" data-qf127-statut></span></form></details>'
                    ) % e(fid, quote=True)
        lignes += '<li><strong>%s</strong> %s<br><small>À essayer : %s</small>%s%s</li>' % (e(nom), etat, e(x['a_essayer']), detail, form)
    qualifiees = sum(1 for x in r.values() if x['etat'] == 'qualifiee')
    return ('<details class="p5621-section p5660-sec" id="maturite56127"><summary>Maturité des fonctions : qualification en conditions réelles '
            '(%d sur %d qualifiées)</summary><section class="ax-card"><p>Ces fonctions sont livrées mais n’ont pas encore été essayées sur la '
            'vraie installation du cabinet. Chaque essai se fait avec vous (vos clés, votre ligne, votre serveur) ; rien n’est configuré à votre '
            'place. Une fonction « qualifiée » porte la date et ce qui a été réellement essayé.</p><ul class="qf127">%s</ul></section></details>'
            '<script defer src="%s/static/v56127-qualification.js"></script>') % (qualifiees, len(FONCTIONS), lignes, e(prefix, quote=True))


def allowed(role, method, api):
    route = str(api or '').split('?', 1)[0]
    route = route[len(PREFIXE):] if route.startswith(PREFIXE) else ''
    return method == 'POST' and route == 'enregistrer' and role == 'administrateur'


def _out(valeur, status='200 OK'):
    return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(valeur, ensure_ascii=False, default=str),
            'headers': [('Cache-Control', 'private, no-store')]}


def api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor
    try:
        owner, role = actor(env)
        if not allowed(role, method, name):
            raise Stop('introuvable')
        from .web440 import check_post
        return _out(enregistrer(desk, (owner, role), check_post(env, auth)))
    except Stop as ex:
        code = str(ex).split(':')[0]
        return _out({'error': code, 'message': MESSAGES.get(code, code)}, STATUTS.get(code, '400 Bad Request'))
