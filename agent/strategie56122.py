"""5.6.122 (lot HV, HV8) : « Recommandation stratégique » — ce qui ferait changer d'avis, au plus trois décisions.

Relie trois fonctions existantes, sans aucun appel à un modèle :
- **Cadre du dossier** (carte « Objectif et mandat » de la Synthèse) : l'objectif du client, la limite qu'il a fixée et l'instruction qui
  fait foi. La limite est réservée à l'avocat et à l'administrateur (l'assistant voit seulement qu'elle est renseignée) ; elle n'est jamais
  écrite dans un document, jamais au journal, et « Vérifier avant remise » (HV7) bloque un envoi qui en contient le montant.
- **Décisions** (en tête de « Relire comme le confrère adverse », HV1) : les objections encore sans décision sont regroupées par question,
  classées par conséquence (gravité, enjeu, nombre), et seules les trois premières sont présentées. Chaque décision associe une
  recommandation, l'objection la plus sérieuse et son passage, ce qui pourrait la faire changer (pièce ou autorité), les pièces du dossier
  déjà rapprochées, et la prochaine action proposée.
- **Demande de pièce** : une décision dont l'action est un justificatif devient un brouillon au client, écrit par le code avec le contexte
  du dossier (rien n'est à redire) ; l'avocat le relit, le brouillon est déposé dans la messagerie, JAMAIS envoyé ; les objections
  concernées reçoivent la décision « Demander un justificatif » de la relecture.

Accès : la relecture reste propre à la personne qui l'a lancée ; le dossier est relu à chaque appel (dossier réservé : refus). API
``m56122/strategie/*`` (POST, CSRF, trois rôles). Journal d'audit : ni l'objectif, ni la limite, ni l'instruction, ni le texte du brouillon.
"""
from datetime import datetime, timezone
from email import policy as email_policy
from email.message import EmailMessage
from email.utils import format_datetime, formataddr
from html import escape as e
import hashlib
import json
import re
import uuid

from .common import Stop

PREFIXE = 'm56122/strategie/'
ROLES = ('administrateur', 'avocat', 'assistant')
ROLES_LIMITE = ('administrateur', 'avocat')
ROUTES_POST = ('cadre', 'demande', 'brouillon')
MAX_DECISIONS = 3
MAX_TEXTE = 1000
SCHEMA = '''
CREATE TABLE IF NOT EXISTS hv8_cadres(matter TEXT PRIMARY KEY, objectif TEXT NOT NULL DEFAULT '', limite TEXT NOT NULL DEFAULT '',
    instruction TEXT NOT NULL DEFAULT '', version INTEGER NOT NULL DEFAULT 0, auteur TEXT NOT NULL DEFAULT '', maj TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS hv8_demandes(id TEXT PRIMARY KEY, relecture TEXT NOT NULL, question TEXT NOT NULL, matter TEXT NOT NULL,
    owner TEXT NOT NULL, objections TEXT NOT NULL, le TEXT NOT NULL);
'''
EXPORT = (('dossiers', 'cadres_strategiques', 'hv8_cadres', 'desk.sqlite3', 'matter'),
          ('dossiers', 'demandes_pieces_strategie', 'hv8_demandes', 'desk.sqlite3', 'matter'))
ACTIONS = {'justificatif': 'Préparer la demande au client', 'modifier': 'Corriger les passages', 'verifier': 'Vérifier les sources'}
PROPOSITIONS = {'justificatif': 'Je propose de demander la pièce au client.', 'modifier': 'Je propose de corriger les passages concernés.',
                'verifier': 'Je propose de vérifier les sources avant la remise.'}
POIDS_GRAVITE = {'critique': 300, 'important': 200, 'suggestion': 100}
# (question, codes de la relecture, enjeu, recommandation, ce qui pourrait la faire changer, action)
QUESTIONS = (
    ('lecture', ('lecture_partielle',), 20,
     'Contrôler les originaux dont la lecture est incomplète avant remise',
     'Une extraction complète et contrôlée des pages concernées', 'verifier'),
    ('mission', ('mission_technique',), 28,
     'Limiter la mission aux points techniques et réserver le droit au juge',
     'Le dispositif révisé et relu', 'modifier'),
    ('ecarts', ('pieces_rapprochees',), 18,
     'Vérifier chaque affirmation au regard du passage exact et de sa portée',
     'Une pièce datée qui départage les versions ou les hypothèses', 'verifier'),
    ('calculs', ('decompte_total', 'montant_different', 'dispositif_sans_motif'), 30,
     'Mettre les sommes de l’acte en concordance (décompte, faits validés, motifs et dispositif)',
     'Un décompte corrigé ou une pièce qui fixe un autre montant', 'modifier'),
    ('contresens', ('contresens_jurisprudence', 'citation_moyen', 'citation_motifs_attaques', 'citation_non_retrouvee'), 30,
     'Ne prêter à la juridiction que ce qu’elle a retenu elle-même dans ses motifs',
     'Le passage des motifs où la juridiction retient elle-même cette thèse', 'modifier'),
    ('montants', ('montant_non_retrouve',), 30,
     'Ne demander que les sommes établies par une pièce ou un fait validé du dossier',
     'Une pièce chiffrée (facture, décompte signé, relevé) établissant la somme', 'justificatif'),
    ('fondement', ('texte_a_date_different', 'article_sans_texte', 'texte_a_date_non_verifie', 'date_utile_absente'), 25,
     'Fonder la demande sur la version du texte applicable à la date des faits',
     'La version du texte à la date des faits et, s’il y a lieu, sa disposition transitoire', 'verifier'),
    ('dispositif', ('motif_sans_dispositif',), 25,
     'Reprendre au dispositif chaque demande développée dans les motifs',
     'Le dispositif lui-même : le juge ne statue que sur les prétentions qu’il reprend', 'modifier'),
    ('chronologie', ('incoherence_date',), 20,
     'Arrêter une seule date pour chaque événement avant la remise',
     'La pièce qui date l’événement (courrier, constat, accusé de réception)', 'modifier'),
    ('pieces', ('piece_manquante', 'bordereau_absent', 'piece_sans_page', 'piece_non_citee'), 20,
     'Aligner l’acte sur le bordereau : chaque pièce citée est communiquée et utile',
     'La preuve de la communication de la pièce (bordereau, accusé de remise)', 'modifier'),
    ('preuve', ('affirmation_sans_piece', 'deduction_sans_piece', 'declaration_seule'), 15,
     'Appuyer chaque fait contesté sur une pièce, ou le présenter comme une déduction',
     'Une pièce extérieure aux parties (constat, attestation, document daté)', 'justificatif'),
    ('contradiction', ('argument_non_repondu',), 15,
     'Répondre à l’argument adverse avant qu’il soit dit non contesté',
     'Une pièce ou une autorité qui contredit l’argument adverse', 'modifier'),
    ('jurisprudence', ('citation_a_relire', 'decision_a_confronter'), 10,
     'Ne citer la décision qu’après lecture de ses motifs et recherche d’une décision contraire',
     'Une décision contraire plus récente, ou des motifs qui ne disent pas ce que l’acte leur prête', 'verifier'),
)
PAR_CODE = {code: q[0] for q in QUESTIONS for code in q[1]}
PAR_CONTROLE = {'faits': 'preuve', 'fondement': 'fondement', 'jurisprudence': 'jurisprudence', 'demandes': 'montants'}   # objections de l'IA
QUESTION = {q[0]: q for q in QUESTIONS}
MESSAGES = {
    'strategie_cadre_invalide': 'Vérifiez les champs signalés : rien n’a été enregistré.',
    'strategie_question_introuvable': 'Cette décision n’est plus à prendre : la relecture a changé. Rechargez la page.',
    'strategie_pas_de_demande': 'Cette décision ne demande aucune pièce au client.',
    'strategie_destinataire': 'Indiquez au moins un destinataire.',
    'strategie_brouillon_vide': 'Le brouillon est vide.',
}
STATUTS = {'role_insuffisant': '403 Forbidden', 'origine_ou_csrf_refuse': '403 Forbidden', 'introuvable': '404 Not Found',
           'route_inconnue': '404 Not Found', 'relecture_introuvable': '404 Not Found', 'strategie_question_introuvable': '409 Conflict',
           'version_perimee': '409 Conflict', 'dossier_reserve': '403 Forbidden'}


def message(code):
    from .erreurs5634 import explain
    return MESSAGES.get(code) or explain(code)


def schema(desk):
    desk.db.executescript(SCHEMA)


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


# ---------------------------------------------------------------------------------------------------- cadre du dossier
def _matter(desk, acteur, matter):
    """Identifiant courant du dossier visible par l'acteur (registre unique) ; sinon ``introuvable`` (absent et réservé : même réponse)."""
    from . import fiche5698 as F
    return F._dossier(desk, F._acteur(acteur), str(matter or ''))


def _cle(desk, matter):
    """Identifiant du registre (un ancien identifiant ou un alias se résout vers l'affaire courante) ; sinon l'identifiant tel quel."""
    try:
        from . import dossiers5697 as D
        return D.resoudre(desk, matter) or matter
    except Exception:   # noqa: BLE001 — registre absent
        return matter


def _ligne(desk, matter):
    schema(desk)
    matter = _cle(desk, matter)
    row = desk.db.execute('SELECT * FROM hv8_cadres WHERE matter=?', (matter,)).fetchone()
    return dict(row) if row else {'matter': matter, 'objectif': '', 'limite': '', 'instruction': '', 'version': 0, 'auteur': '', 'maj': ''}


def cadre(desk, matter, role):
    """Cadre tel qu'il s'affiche pour ce rôle (la limite n'est montrée qu'à l'avocat et à l'administrateur)."""
    c = _ligne(desk, matter)
    c['limite_renseignee'] = bool(c['limite'])
    if role not in ROLES_LIMITE:
        c['limite'] = ''
    c['renseigne'] = bool(c['objectif'] or c['instruction'] or c['limite_renseignee'])
    return c


def enregistrer(desk, acteur, matter, donnees):
    owner, role = acteur
    mid = _matter(desk, acteur, matter)
    actuel = _ligne(desk, mid)
    champs, valeurs = {}, {}
    for nom in ('objectif', 'instruction', 'limite'):
        if nom not in donnees:
            continue
        if nom == 'limite' and role not in ROLES_LIMITE:
            champs[nom] = 'Seuls l’avocat et l’administrateur fixent la limite.'
            continue
        v = re.sub(r'[ \t]+', ' ', str(donnees.get(nom) or '').replace('\r\n', '\n')).strip()
        if len(v) > MAX_TEXTE or '\x00' in v:
            champs[nom] = 'Texte trop long (%d caractères au plus).' % MAX_TEXTE
            continue
        valeurs[nom] = v
    try:
        attendue = int(donnees.get('version'))
    except (TypeError, ValueError):
        attendue = actuel['version']
    if attendue != actuel['version']:
        raise Stop('version_perimee')
    if champs:
        ex = Stop('strategie_cadre_invalide')
        ex.champs = champs
        raise ex
    modifies = sorted(k for k, v in valeurs.items() if v != actuel[k])
    if not modifies:
        return {'message': 'Aucun changement.', 'version': actuel['version']}
    nouveau = dict(actuel, **valeurs)
    version = actuel['version'] + 1
    desk.db.execute('INSERT OR REPLACE INTO hv8_cadres(matter,objectif,limite,instruction,version,auteur,maj) VALUES(?,?,?,?,?,?,?)',
                    (mid, nouveau['objectif'], nouveau['limite'], nouveau['instruction'], version, str(owner), _now()))
    desk.db.commit()
    desk.audit('strategie56122_cadre', {'matter': mid, 'version': version, 'champs': modifies})   # jamais le contenu
    return {'message': 'Objectif et mandat enregistrés.', 'version': version}


def montants_limite(desk, matter):
    """Montants (centimes) de la limite fixée par le client, pour le contrôle avant remise ; ensemble vide sans limite."""
    if not matter:
        return set()
    try:
        from .controle_envoi56122 import _montants
        return {c for _g, c in _montants(_ligne(desk, matter)['limite'])}
    except Exception:   # noqa: BLE001 — table absente : aucune limite connue
        return set()


def carte_html(desk, auth, prefix, m):
    """Carte « Objectif et mandat » de la Synthèse (formulaire commun ``v5697-dossiers.js`` : JSON, CSRF, erreurs par champ)."""
    from .membres5650 import viewer_role
    role = viewer_role()
    c = cadre(desk, m['id'], role)

    def zone(nom, libelle, aide, valeur, lignes=2, desactive=False):
        return ('<label class="hv8-champ">%s<textarea name="%s" rows="%d" maxlength="%d"%s>%s</textarea><small class="ax-muted">%s</small>'
                '<span class="d97-erreur" data-erreur="%s"></span></label>') % (
            e(libelle), nom, lignes, MAX_TEXTE, ' disabled' if desactive else '', e(valeur), e(aide), nom)
    if role in ROLES_LIMITE:
        limite = zone('limite', 'Limite fixée par le client', 'Interne : jamais écrite dans un document ; « Vérifier avant remise » bloque un envoi '
                      'qui en contient le montant.', c['limite'], 1)
    else:
        limite = '<p class="ax-muted">Limite fixée par le client : %s (visible de l’avocat seul).</p>' % ('renseignée' if c['limite_renseignee'] else 'non renseignée')
    resume = ('Renseigné' if c['renseigne'] else 'À renseigner : il éclaire les décisions proposées par la relecture.')
    return ('<details class="ax-card hv8-cadre" data-hv8-cadre%s><summary>Objectif et mandat <span class="ax-muted">%s</span></summary>'
            '<form class="d97-form hv8-form" data-d97-api="%s" data-d97-apres="recharger">'
            '<input type="hidden" name="matter" value="%s"><input type="hidden" name="version" value="%d">%s%s%s'
            '<div class="hv8-actions"><button type="submit" class="ax-btn">Enregistrer</button><span class="d97-statut ax-muted" role="status" aria-live="polite"></span></div>'
            '</form></details>') % (
        '' if c['renseigne'] else ' open', e(resume), e(PREFIXE + 'cadre', quote=True), e(m['id'], quote=True), c['version'],
        zone('objectif', 'Objectif du client', 'Ce que le client veut obtenir, en une ou deux phrases.', c['objectif']),
        limite,
        zone('instruction', 'Instruction qui fait foi', 'La dernière instruction écrite du client (date et support), à laquelle se reporter.', c['instruction']))


# ---------------------------------------------------------------------------------------------------- décisions
def _question(o):
    if o.get('code') == 'objection_ia':
        return PAR_CONTROLE.get(o.get('controle'), 'preuve')
    return PAR_CODE.get(o.get('code'), '')


def decisions(desk, vue_relecture, role=None):
    """Au plus trois décisions, triées par conséquence, à partir des objections encore sans décision."""
    groupes = {}
    for o in vue_relecture.get('objections') or []:
        if o.get('obsolete') or o.get('decision'):
            continue
        q = _question(o)
        if q:
            groupes.setdefault(q, []).append(o)
    rang = {'critique': 0, 'important': 1, 'suggestion': 2}
    out = []
    for q, objs in groupes.items():
        cle, _codes, enjeu, recommandation, infirmation, action = QUESTION[q]
        objs.sort(key=lambda o: rang.get(o['gravite'], 3))
        principale = objs[0]
        score = POIDS_GRAVITE.get(principale['gravite'], 0) + enjeu + min(len(objs), 9)
        pieces = []
        for o in objs:
            for p in o.get('preuves') or []:
                if p.get('libelle') and p not in pieces and len(pieces) < 3:
                    pieces.append({'libelle': p.get('libelle', ''), 'chemin': p.get('chemin', ''), 'extrait': str(p.get('extrait') or '')[:240]})
        out.append({'cle': cle, 'score': score, 'consequence': principale['gravite'], 'recommandation': recommandation,
                    'objection': {'id': principale['id'], 'texte': principale['objection'], 'detail': principale.get('detail', ''),
                                  'raisonnement': principale.get('raisonnement', ''),
                                  'extrait': (principale.get('ancre') or {}).get('extrait', '')[:400]},
                    'infirmation': infirmation, 'pieces': pieces, 'proposition': PROPOSITIONS[action],
                    'action': {'type': action, 'libelle': ACTIONS[action]}, 'objections': [o['id'] for o in objs], 'nombre': len(objs)})
    out.sort(key=lambda d: (-d['score'], [q[0] for q in QUESTIONS].index(d['cle'])))
    restantes = max(0, len(out) - MAX_DECISIONS)
    return {'decisions': out[:MAX_DECISIONS], 'autres': restantes,
            'cadre': cadre(desk, vue_relecture.get('dossier') or '', role) if vue_relecture.get('dossier') else None}


def completer_vue(desk, v, role=None):
    """Ajoute à la vue de la relecture le bloc « Décisions » (jamais bloquant : une erreur laisse la relecture intacte)."""
    try:
        v['strategie'] = decisions(desk, v, role)
    except Exception:   # noqa: BLE001
        v['strategie'] = {'decisions': [], 'autres': 0, 'cadre': None}
    return v


# ---------------------------------------------------------------------------------------------------- demande de pièce
def _clients(desk, matter):
    try:
        rows = desk.db.execute("SELECT courriel FROM dossier_parties5697 WHERE dossier_id=? AND role='client' AND courriel<>'' ORDER BY nom", (matter,))
        return [r['courriel'] for r in rows]
    except Exception:   # noqa: BLE001 — registre des parties absent
        return []


def _ligne_demande(o):
    extrait = ' '.join(str((o.get('ancre') or {}).get('extrait') or '').split())
    if len(extrait) > 160:
        extrait = extrait[:157].rsplit(' ', 1)[0] + '…'
    if _question(o) == 'montants':
        detail = str(o.get('detail') or '').strip().rstrip('.')
        if detail.startswith('Montants : '):
            return 'un justificatif des sommes suivantes : %s' % detail[len('Montants : '):]
        if detail.startswith('Montant : '):
            return 'un justificatif de la somme de %s' % detail[len('Montant : '):]
        return 'un justificatif de la somme indiquée : « %s »' % extrait
    return 'une pièce établissant : « %s »' % extrait if extrait else 'une pièce établissant le fait concerné'


def _relecture(desk, acteur, rid):
    from . import relecture_adverse56122 as RA
    owner, role = acteur
    r = RA._relecture(desk, rid, owner)
    RA.acces_actuel(desk, r, role)
    return r, RA.vue(desk, r['id'], owner, role)


def _choisie(desk, v, question):
    d = next((x for x in decisions(desk, v)['decisions'] if x['cle'] == question), None)
    if not d:
        raise Stop('strategie_question_introuvable')
    if d['action']['type'] != 'justificatif':
        raise Stop('strategie_pas_de_demande')
    objs = {o['id']: o for o in v['objections']}
    return d, [objs[i] for i in d['objections'] if i in objs]


def demande(desk, acteur, rid, question):
    """Brouillon proposé (destinataires, objet, corps), écrit par le code avec le contexte du dossier ; rien n'est déposé ici."""
    r, v = _relecture(desk, acteur, rid)
    _d, objs = _choisie(desk, v, question)
    lignes = list(dict.fromkeys(_ligne_demande(o) for o in objs))
    corps = ['Bonjour,', '', 'Pour finaliser « %s », nous avons besoin des éléments suivants :' % v['nom'], '']
    corps += ['- %s ;' % x for x in lignes[:-1]] + ['- %s.' % lignes[-1]]
    corps += ['', 'Pouvez-vous nous les transmettre dès que possible ? Si l’un d’eux n’existe pas, dites-le-nous : nous adapterons l’acte.', '',
              'Bien cordialement,']
    return {'a': ', '.join(_clients(desk, r['matter'])), 'objet': 'Pièces à nous transmettre : %s' % v['nom'], 'corps': '\n'.join(corps),
            'objections': [o['id'] for o in objs]}


def _boite(cfg):
    from .mailbox import Mailbox
    return Mailbox(cfg)


def brouillon(desk, acteur, rid, question, destinataires, objet, corps):
    """Dépose le brouillon dans la messagerie (jamais envoyé) et note « Demander un justificatif » sur les objections concernées."""
    from . import relecture_adverse56122 as RA
    from .drafts440 import parse_recipients
    from .sens5643 import check_recipients
    owner, _role = acteur
    r, v = _relecture(desk, acteur, rid)
    _d, objs = _choisie(desk, v, question)
    corps = str(corps or '').replace('\r\n', '\n').strip()
    objet = re.sub(r'[\r\n]+', ' ', str(objet or '')).strip()[:300]
    if not corps:
        raise Stop('strategie_brouillon_vide')
    if len(corps) > 20000:
        raise Stop('texte_trop_long')
    cfg = desk.c['mail']
    to = parse_recipients(destinataires, 'destinataires')
    if not to:
        raise Stop('strategie_destinataire')
    check_recipients(to, [], cfg)
    key = hashlib.sha256(('strategie56122|%s|%s|%s' % (r['id'], question, uuid.uuid4().hex)).encode()).hexdigest()
    msg = EmailMessage(policy=email_policy.SMTP)
    msg['From'] = formataddr((cfg.get('from_name') or '', cfg['from_address']))
    msg['To'] = to
    msg['Subject'] = objet or '(sans objet)'
    msg['Date'] = format_datetime(datetime.now(timezone.utc))
    msg['Message-ID'] = '<axiorhub-strategie-%s@mail-agent.local>' % key[:40]
    msg['X-AxiorHub-Draft-Key'] = key
    msg['X-AxiorHub-Origine'] = 'strategie56122'
    from .verify470 import gate_for_config, mark_message
    checked, marked, _rapport = gate_for_config(desk.c, corps, r['matter'], 'mail', key)
    from .signature56102 import effective, poser
    poser(msg, checked, effective(desk, owner))
    mark_message(msg, marked)
    from .courrier5632 import add_agent_bcc
    msg = add_agent_bcc(desk.c['state_dir'], msg)
    box = _boite(cfg)
    try:
        box.append_draft(msg)
        box.verify_draft(msg)
    finally:
        box.close()
    for o in objs:
        RA.decider(desk, acteur, r['id'], o['id'], 'justificatif', _ligne_demande(o))
    schema(desk)
    desk.db.execute('INSERT INTO hv8_demandes(id,relecture,question,matter,owner,objections,le) VALUES(?,?,?,?,?,?,?)',
                    (uuid.uuid4().hex, r['id'], question, r['matter'], str(owner), json.dumps([o['id'] for o in objs]), _now()))
    desk.db.commit()
    desk.audit('strategie56122_demande', {'relecture': r['id'], 'matter': r['matter'], 'question': question, 'objections': len(objs), 'envoi': False})
    return {'message': 'Brouillon déposé : relisez-le et envoyez-le depuis la messagerie. Rien n’a été envoyé.', 'dossier_messagerie': cfg.get('drafts') or ''}


# ---------------------------------------------------------------------------------------------------- API
def allowed(role, method, api_):
    route = str(api_ or '').split('?', 1)[0]
    route = route[len(PREFIXE):] if route.startswith(PREFIXE) else ''
    return method == 'POST' and role in ROLES and route in ROUTES_POST


def api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor

    def out(valeur, status='200 OK'):
        return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(valeur, ensure_ascii=False, default=str),
                'headers': [('Cache-Control', 'private, no-store')]}
    try:
        owner, role = actor(env)
        route = str(name or '')[len(PREFIXE):].split('?', 1)[0] if str(name or '').startswith(PREFIXE) else ''
        if not allowed(role, method, PREFIXE + route):
            raise Stop('role_insuffisant' if route in ROUTES_POST else 'route_inconnue')
        from .web440 import check_post
        data = check_post(env, auth)
        acteur = (owner, role)
        if route == 'cadre':
            return out(enregistrer(desk, acteur, data.get('matter'), data))
        if route == 'demande':
            return out(demande(desk, acteur, data.get('id'), str(data.get('question') or '')))
        return out(brouillon(desk, acteur, data.get('id'), str(data.get('question') or ''), data.get('a'), data.get('objet'), data.get('corps')))
    except Stop as ex:
        code = str(ex).split(':')[0]
        corps = {'error': code, 'message': message(code)}
        if getattr(ex, 'champs', None):
            corps['champs'] = ex.champs
        return out(corps, STATUTS.get(code, '422 Unprocessable Entity'))
