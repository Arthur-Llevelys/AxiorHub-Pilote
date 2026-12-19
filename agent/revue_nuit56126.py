"""5.6.126 (lots RN et CR) : revue nocturne des dossiers — « ce qui devrait bouger » — et compte rendu honnête du travail de la nuit.

**Revue (RN)** : une fois par nuit (heure locale réglable, 2 h par défaut), travail ``revue_nuit56126`` sur les dossiers ACTIFS. Les
constats se font SANS IA, chacun avec sa preuve :

1. ``adverse`` : écriture adverse reçue (``delta56100_events``) depuis plus de N jours (7) sans aucun document préparé depuis dans le
   dossier → réponse préparée (« Confiez un travail », ``bureau56121.confier``, au nom du responsable du dossier) ;
2. ``echeance`` : échéance de procédure confirmée (``deadlines450``) dans moins de N jours (15) sans acte préparé (``act_prepared``) →
   projet préparé de même ;
3. ``client`` : courriel d'un contact rattaché au dossier comme client (``contact_links5636``), toujours à traiter (``work_items``) depuis
   plus de N jours (3) → brouillon de réponse (travail ``prepare_draft``, rien n'est envoyé) ;
4. ``peremption`` (droit français seulement, dossier en instance : numéro RG) : aucune diligence connue (acte de procédure de l'une ou
   l'autre partie, audience tenue) depuis 18 mois (alerte) ou 22 mois (urgent). C.p.c., art. 386 : « L'instance est périmée lorsque aucune
   des parties n'accomplit de diligences pendant deux ans » (vérifié le 18 décembre 2026). Rappel joint : Cass. 2e civ., 7 mars 2024,
   n° 21-19.761 et 21-23.230 (publiés), jurisprudence constante depuis — en appel avec mise en état, la péremption ne court plus contre les
   parties qui ont accompli toutes leurs charges procédurales, sauf calendrier fixé par le conseiller de la mise en état. ALERTE seulement :
   « risque à vérifier », jamais une conclusion ; aucune préparation automatique.

Plafond de préparations par nuit (10), échéances d'abord. Un même constat n'est préparé qu'une fois (clé du constat). IA en pause, aucun
modèle, dossier sans responsable, confirmation d'IA externe exigée : rien ne part, le constat le dit (« non fait ») ou devient une
QUESTION à une réponse en un clic.

**Compte rendu (CR)** : carte « Cette nuit » en tête d'Aujourd'hui — préparé (lien vers « À relire »), tenté sans succès (motif),
non fait (motif), alertes ; questions bloquantes regroupées, chaque réponse relance la tâche. Seuls les dossiers que la personne peut lire.
"""
from datetime import date, datetime, timedelta, timezone
from html import escape as e
import json
import uuid

from .common import Stop

JOB = 'revue_nuit56126'
REGLAGES = 'revue_nuit56126:reglages'
DERNIERE = 'revue_nuit56126:derniere_nuit'
DEFAUTS = {'active': True, 'heure': 2, 'plafond': 10, 'jours_adverse': 7, 'jours_echeance': 15, 'jours_client': 3, 'mois_alerte': 18, 'mois_urgent': 22}
GENRES = {'adverse': 'Écritures adverses sans réponse', 'echeance': 'Échéance sans acte préparé', 'client': 'Client sans réponse',
          'peremption': 'Risque de péremption d’instance', 'texte': 'Texte cité modifié'}
ETATS = {'prepare': 'Préparé', 'lance': 'En préparation', 'echec': 'Tenté sans succès', 'non_fait': 'Non fait', 'alerte': 'Alerte',
         'question': 'Question', 'ecarte': 'Écarté'}
PEREMPTION = ('C.p.c., art. 386 : l’instance est périmée lorsque aucune des parties n’accomplit de diligences pendant deux ans. À vérifier : '
              'en appel avec mise en état, la péremption ne court plus contre les parties qui ont accompli toutes leurs charges procédurales, '
              'sauf calendrier fixé par le conseiller de la mise en état (Cass. 2e civ., 7 mars 2024, n° 21-19.761 et 21-23.230, publiés).')
SCHEMA = '''
CREATE TABLE IF NOT EXISTS revue_nuit56126(id TEXT PRIMARY KEY, nuit TEXT NOT NULL, dossier TEXT NOT NULL, genre TEXT NOT NULL, cle TEXT NOT NULL,
    constat TEXT NOT NULL, preuve TEXT NOT NULL DEFAULT '', etat TEXT NOT NULL, motif TEXT NOT NULL DEFAULT '', job_id INTEGER, mission TEXT NOT NULL DEFAULT '',
    question TEXT NOT NULL DEFAULT '', reponse TEXT NOT NULL DEFAULT '', le TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS revue_nuit56126_nuit ON revue_nuit56126(nuit, dossier);
CREATE INDEX IF NOT EXISTS revue_nuit56126_cle ON revue_nuit56126(cle);
'''
EXPORT = (('dossiers', 'revue_nocturne', 'revue_nuit56126', 'desk.sqlite3', 'dossier'),)


def schema(desk):
    desk.db.executescript(SCHEMA)
    desk.db.commit()


def reglages(desk):
    r = desk.settings(REGLAGES, {}) or {}
    return {**DEFAUTS, **{k: v for k, v in (r if isinstance(r, dict) else {}).items() if k in DEFAUTS}}


def regler(desk, role, valeurs):
    if role not in ('administrateur', 'avocat'):
        raise Stop('droit_insuffisant')
    r = reglages(desk)
    for k, v in (valeurs or {}).items():
        if k == 'active':
            r[k] = bool(v)
        elif k in DEFAUTS:
            try:
                r[k] = max(0, min(int(v), 365))
            except (TypeError, ValueError):
                raise Stop('reglage_invalide') from None
    desk.setting(REGLAGES, r)
    return r


def _table(desk, nom):
    return bool(desk.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (nom,)).fetchone())


def _jour(valeur):
    try:
        return date.fromisoformat(str(valeur)[:10])
    except ValueError:
        return None


def _dossiers(desk):
    if not _table(desk, 'dossiers5697'):
        return []
    return [dict(r) for r in desk.db.execute("SELECT id, titre, responsable, juridiction, rg FROM dossiers5697 WHERE statut='actif' ORDER BY id")]


def _droit(desk, dossier):
    try:
        from .trames_defaut56121 import droit_de
        return droit_de(desk, dossier) or 'FR'
    except Exception:   # noqa: BLE001 — droit illisible : on ne conclut rien de propre au droit français
        return ''


# ---------------------------------------------------------------------------------------------------------------- détecteurs (sans IA)
def detecter(desk, aujourdhui=None, r=None):
    """Constats du jour : liste de {dossier, genre, cle, constat, preuve, preparer (texte pour « Confiez un travail ») | brouillon (clé
    de courriel) | alerte (urgence)}."""
    aujourdhui = aujourdhui or date.today()
    r = r or reglages(desk)
    out = []
    dossiers = {d['id']: d for d in _dossiers(desk)}
    if not dossiers:
        return out
    # 2. échéances (priorité)
    if _table(desk, 'deadlines450'):
        limite = (aujourdhui + timedelta(days=r['jours_echeance'])).isoformat()
        for x in desk.db.execute("SELECT id, matter, rule_id, due, source_excerpt FROM deadlines450 WHERE status IN ('confirmee','manuel') "
                                 "AND act_prepared=0 AND due<>'' AND due>=? AND due<=? ORDER BY due", (aujourdhui.isoformat(), limite)):
            if x['matter'] in dossiers:
                out.append({'dossier': x['matter'], 'genre': 'echeance', 'cle': 'echeance:%s' % x['id'],
                            'constat': 'Échéance du %s (%s) sans acte préparé.' % (x['due'], x['rule_id']),
                            'preuve': (x['source_excerpt'] or '')[:300],
                            'preparer': 'Prépare l’acte attendu pour l’échéance du %s (%s) dans ce dossier.' % (x['due'], x['rule_id'])})
    # 1. écritures adverses sans réponse
    if _table(desk, 'delta56100_events'):
        seuil = int((datetime.combine(aujourdhui, datetime.min.time(), timezone.utc) - timedelta(days=r['jours_adverse'])).timestamp())
        for x in desk.db.execute("SELECT id, dossier, titre, created FROM delta56100_events WHERE etat NOT IN ('remplace','annule') AND created<=? "
                                 "ORDER BY created", (seuil,)):
            if x['dossier'] not in dossiers:
                continue
            recu = datetime.fromtimestamp(int(x['created']), timezone.utc).isoformat()
            if _table(desk, 'prepared_items5689') and desk.db.execute(
                    "SELECT 1 FROM prepared_items5689 WHERE matter_id=? AND created>? AND lifecycle='current' LIMIT 1", (x['dossier'], recu)).fetchone():
                continue
            out.append({'dossier': x['dossier'], 'genre': 'adverse', 'cle': 'adverse:%s' % x['id'],
                        'constat': 'Écriture adverse reçue le %s sans réponse préparée depuis.' % recu[:10], 'preuve': (x['titre'] or '')[:300],
                        'preparer': 'Prépare la réponse aux dernières écritures adverses reçues (%s) dans ce dossier.' % ((x['titre'] or 'écriture adverse')[:120])})
    # 3. client sans réponse
    if _table(desk, 'work_items') and _table(desk, 'contact_links5636') and _table(desk, 'contacts5636'):
        seuil = (datetime.combine(aujourdhui, datetime.min.time(), timezone.utc) - timedelta(days=r['jours_client'])).isoformat()
        for x in desk.db.execute(
                "SELECT w.mail_key, w.matter, w.subject, w.received FROM work_items w JOIN contact_links5636 l ON l.matter=w.matter AND l.role='client' "
                "JOIN contacts5636 c ON c.id=l.contact AND c.email<>'' AND lower(w.sender) LIKE '%' || lower(c.email) || '%' "
                "WHERE w.state IN ('needs_action','needs_confirmation') AND w.received<>'' AND w.received<=? GROUP BY w.mail_key ORDER BY w.received", (seuil,)):
            if x['matter'] in dossiers:
                out.append({'dossier': x['matter'], 'genre': 'client', 'cle': 'client:%s' % x['mail_key'],
                            'constat': 'Courriel du client reçu le %s, toujours sans réponse.' % str(x['received'])[:10], 'preuve': (x['subject'] or '')[:300],
                            'brouillon': x['mail_key']})
    # 4. péremption (droit français, dossier en instance)
    for d in dossiers.values():
        if not (d.get('rg') or '').strip() or _droit(desk, d['id']) != 'FR':
            continue
        derniere = _derniere_diligence(desk, d['id'], aujourdhui)
        if derniere is None:
            continue
        mois = (aujourdhui.year - derniere.year) * 12 + aujourdhui.month - derniere.month - (1 if aujourdhui.day < derniere.day else 0)
        if mois >= r['mois_alerte']:
            urgent = mois >= r['mois_urgent']
            echeance = _deux_ans(derniere)
            out.append({'dossier': d['id'], 'genre': 'peremption', 'cle': 'peremption:%s:%s' % (d['id'], derniere.isoformat()),
                        'constat': '%sAucune diligence connue depuis le %s (%d mois) : péremption possible le %s — risque à vérifier.'
                                   % ('URGENT — ' if urgent else '', derniere.isoformat(), mois, echeance.isoformat()),
                        'preuve': PEREMPTION, 'alerte': 'urgent' if urgent else 'alerte'})
    return out


def _deux_ans(j):
    try:
        return j.replace(year=j.year + 2)
    except ValueError:   # 29 février
        return j.replace(year=j.year + 2, day=28)


def _derniere_diligence(desk, dossier, aujourdhui):
    dates = []
    if _table(desk, 'source_versions5689'):
        for (v,) in desk.db.execute("SELECT document_date FROM source_versions5689 WHERE matter=? AND categorie='acte_procedure' AND etat='courante' "
                                    "AND document_date<>''", (dossier,)):
            j = _jour(v)
            if j and j <= aujourdhui:
                dates.append(j)
    if _table(desk, 'audiences5688'):
        for (v,) in desk.db.execute("SELECT starts FROM audiences5688 WHERE matter=? AND starts<>''", (dossier,)):
            j = _jour(v)
            if j and j <= aujourdhui:
                dates.append(j)
    return max(dates) if dates else None


# ---------------------------------------------------------------------------------------------------------------- travail de nuit
def _deja(desk, cle):
    return desk.db.execute("SELECT 1 FROM revue_nuit56126 WHERE cle=? AND etat IN ('prepare','lance','ecarte') LIMIT 1", (cle,)).fetchone() is not None


def _noter(desk, nuit, c, etat, motif='', job_id=None, mission='', question=None):
    desk.db.execute('INSERT INTO revue_nuit56126(id,nuit,dossier,genre,cle,constat,preuve,etat,motif,job_id,mission,question,le) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',
                    (uuid.uuid4().hex, nuit, c['dossier'], c['genre'], c['cle'], c['constat'], c.get('preuve', ''), etat, motif[:500], job_id, mission[:80],
                     json.dumps(question, ensure_ascii=False) if question else '', datetime.now(timezone.utc).isoformat(timespec='seconds')))


def _responsable(desk, dossier):
    r = desk.db.execute('SELECT responsable FROM dossiers5697 WHERE id=?', (dossier,)).fetchone()
    return (r['responsable'] if r else '') or ''


def preparer(desk, c, confier=None):
    """Lance la préparation d'un constat ; rend (état, motif, job_id, mission, question)."""
    if c.get('alerte'):
        return 'alerte', '', None, '', None
    try:   # 5.6.126 (lot AC) : un travail « sur demande » est proposé, jamais lancé la nuit
        from .confiance56126 import niveau
        sur_demande = niveau(desk, 'reponse' if c.get('brouillon') else 'mission') == 'sur_demande'
    except Exception:   # noqa: BLE001 — réglage illisible : prudence
        sur_demande = True
    if sur_demande:
        return 'question', 'Travail réglé « sur demande » (page Autonomie).', None, '', {
            'texte': 'Préparer maintenant ? %s' % c['constat'][:160], 'choix': [['preparer', 'Préparer'], ['ecarter', 'Ne pas préparer']]}
    if c.get('brouillon'):
        try:
            job = desk.enqueue('prepare_draft', {'key': c['brouillon']}, priority=40, origin='automatic')
            return 'lance', '', job if isinstance(job, int) else None, '', None
        except Stop as ex:
            return 'non_fait', 'Brouillon non lancé (%s).' % ex, None, '', None
    owner = _responsable(desk, c['dossier'])
    if not owner:
        return 'question', 'Dossier sans responsable désigné.', None, '', {'texte': 'Qui prépare ce travail ? Le dossier n’a pas de responsable.',
                                                                            'choix': [['ecarter', 'Ne pas préparer']]}
    if confier is None:
        from .bureau56121 import confier
    try:
        out = confier(desk, owner, 'avocat', {'texte': c['preparer'], 'dossier': c['dossier']})
    except Stop as ex:
        code = str(ex).split(':')[0]
        if 'confirm' in code or 'externe' in code:
            return 'question', 'L’IA externe demande votre confirmation.', None, '', {
                'texte': 'Préparer « %s » avec l’IA externe (données pseudonymisées) ?' % c['constat'][:120],
                'choix': [['preparer', 'Oui, préparer'], ['ecarter', 'Non']]}
        if code in ('bureau_ia_en_pause', 'bureau_ia_absente'):
            return 'non_fait', 'IA en pause ou aucun modèle réglé.', None, '', None
        return 'echec', 'Préparation refusée (%s).' % code, None, '', None
    return 'lance', '', None, str((out or {}).get('mission') or (out or {}).get('id') or ''), None


def job(desk, args=None):
    schema(desk)
    r = reglages(desk)
    try:   # 5.6.126 (lot AC) : retouches répétées → retour « sur demande » avant la revue
        from .confiance56126 import reevaluer
        reevaluer(desk)
    except Exception:   # noqa: BLE001 — la revue se fait quand même
        pass
    nuit = str((args or {}).get('nuit') or date.today().isoformat())
    constats = detecter(desk, _jour(nuit) or date.today(), r)
    ordre = {'echeance': 0, 'adverse': 1, 'client': 2, 'peremption': 3}
    constats.sort(key=lambda c: ordre[c['genre']])
    prepares, bilan = 0, {k: 0 for k in ETATS}
    for c in constats:
        if _deja(desk, c['cle']) or desk.db.execute('SELECT 1 FROM revue_nuit56126 WHERE cle=? AND nuit=?', (c['cle'], nuit)).fetchone():
            continue
        if not c.get('alerte') and prepares >= r['plafond']:
            _noter(desk, nuit, c, 'non_fait', 'Plafond de %d préparations par nuit atteint : à reprendre la nuit suivante.' % r['plafond'])
            bilan['non_fait'] += 1
            continue
        etat, motif, job_id, mission, question = preparer(desk, c)
        if etat == 'lance':
            prepares += 1
        _noter(desk, nuit, c, etat, motif, job_id, mission, question)
        bilan[etat] += 1
    desk.db.commit()
    try:   # 5.6.126 (lot AT) : textes cités dans les actes validés qui ont changé
        from .textes_cites56126 import surveiller
        from .textes_verifies56126 import connecteur_du_cabinet
        bilan['alerte'] += surveiller(desk, connecteur_du_cabinet(desk), nuit, _jour(nuit) or date.today())
    except Exception:   # noqa: BLE001 — la revue garde ses constats
        pass
    return {'nuit': nuit, 'constats': len(constats), **bilan}


def schedule(desk, now_ts=None):
    """Boucle des automatismes : une fois par nuit, à partir de l'heure réglée (heure locale)."""
    r = reglages(desk)
    if not r['active']:
        return False
    maintenant = datetime.fromtimestamp(now_ts) if now_ts else datetime.now()
    if maintenant.hour < r['heure'] or maintenant.hour >= 7:
        return False
    nuit = maintenant.date().isoformat()
    if desk.settings(DERNIERE, '') == nuit:
        return False
    desk.enqueue(JOB, {'nuit': nuit}, priority=50, origin='automatic')
    desk.setting(DERNIERE, nuit)
    return True


# ---------------------------------------------------------------------------------------------------------------- compte rendu
def _etat_reel(desk, ligne):
    """Un travail lancé devient « préparé » ou « tenté sans succès » selon l'issue du travail (file des travaux)."""
    if ligne['etat'] != 'lance' or not ligne['job_id']:
        return ligne['etat'], ligne['motif']
    j = desk.db.execute('SELECT status, result FROM jobs WHERE id=?', (ligne['job_id'],)).fetchone()
    if not j:
        return 'lance', ''
    if j['status'] == 'done':
        return 'prepare', ''
    if j['status'] in ('failed', 'error', 'cancelled'):
        return 'echec', (str(j['result'] or '')[:200] or 'Le travail a échoué.')
    return 'lance', ''


def compte_rendu(desk, acteur=None, nuit=None):
    schema(desk)
    nuit = nuit or (desk.db.execute('SELECT MAX(nuit) FROM revue_nuit56126').fetchone()[0] or '')
    if not nuit:
        return {'nuit': '', 'lignes': [], 'questions': []}
    lignes = [dict(x) for x in desk.db.execute('SELECT * FROM revue_nuit56126 WHERE nuit=? ORDER BY le', (nuit,))]
    if acteur is not None:
        from .acces5697 import peut_lire_dossier
        lignes = [x for x in lignes if peut_lire_dossier(desk, acteur, x['dossier'])]
    for x in lignes:
        x['etat'], motif = _etat_reel(desk, x)
        x['motif'] = x['motif'] or motif
    questions = [x for x in lignes if x['etat'] == 'question' and not x['reponse']]
    return {'nuit': nuit, 'lignes': lignes, 'questions': questions}


def repondre(desk, owner, role, ident, choix):
    schema(desk)
    x = desk.db.execute('SELECT * FROM revue_nuit56126 WHERE id=?', (str(ident or ''),)).fetchone()
    if not x or x['etat'] != 'question' or x['reponse']:
        raise Stop('question_introuvable')
    from .acces5697 import Acteur, peut_lire_dossier
    if not peut_lire_dossier(desk, Acteur(owner, role), x['dossier']):
        raise Stop('dossier_inaccessible')
    valides = [c[0] for c in (json.loads(x['question'] or '{}').get('choix') or [])]
    if choix not in valides:
        raise Stop('choix_invalide')
    if choix == 'ecarter':
        desk.db.execute("UPDATE revue_nuit56126 SET reponse=?, etat='ecarte' WHERE id=?", (choix, x['id']))
        desk.db.commit()
        return {'etat': 'ecarte'}
    if x['genre'] == 'client':   # brouillon de réponse au courriel du client (rien n'est envoyé)
        job_id = desk.enqueue('prepare_draft', {'key': x['cle'].split(':', 1)[1]}, priority=0, origin='user')
        desk.db.execute("UPDATE revue_nuit56126 SET reponse=?, etat='lance', job_id=? WHERE id=?", (choix, job_id, x['id']))
        desk.db.commit()
        return {'etat': 'lance', 'message': 'Brouillon en préparation : il arrivera « À relire ».'}
    c = {'dossier': x['dossier'], 'genre': x['genre'], 'cle': x['cle'], 'constat': x['constat'],
         'preparer': 'Prépare le travail suivant dans ce dossier : %s' % x['constat']}
    from .bureau56121 import confier
    try:
        out = confier(desk, owner, role, {'texte': c['preparer'], 'dossier': x['dossier'], 'confirmer_externe': True})
    except Stop as ex:
        raise Stop('preparation_refusee:%s' % ex) from None
    desk.db.execute("UPDATE revue_nuit56126 SET reponse=?, etat='lance', mission=? WHERE id=?", (choix, str((out or {}).get('mission') or '')[:80], x['id']))
    desk.db.commit()
    return {'etat': 'lance'}


def carte_html(desk, prefix, owner, role):
    try:
        from .acces5697 import Acteur
        cr = compte_rendu(desk, Acteur(owner, role))
    except Exception:   # noqa: BLE001 — l'accueil s'affiche toujours
        return ''
    if not cr['lignes']:
        return ''
    groupes = {}
    for x in cr['lignes']:
        groupes.setdefault(x['etat'], []).append(x)
    titres = (('prepare', 'Préparé — à relire'), ('lance', 'En préparation'), ('alerte', 'Alertes'), ('echec', 'Tenté sans succès'),
              ('non_fait', 'Non fait'), ('question', 'Questions pour vous'))
    corps = []
    for etat, titre in titres:
        lignes = groupes.get(etat) or []
        if not lignes:
            continue
        items = []
        for x in lignes[:12]:
            lien = '%s/dossiers/%s' % (prefix, e(x['dossier'], quote=True))
            boutons = ''
            if etat == 'question' and not x['reponse']:
                q = json.loads(x['question'] or '{}')
                boutons = '<span class="rn126-q">%s</span> %s' % (e(q.get('texte') or ''), ' '.join(
                    '<button type="button" class="ax-btn ghost m5-post rn126-rep" data-api="m5636/revue-nuit/repondre" data-corps="%s">%s</button>'
                    % (e(json.dumps({'id': x['id'], 'choix': c[0]}), quote=True), e(c[1])) for c in q.get('choix') or []))
            items.append('<li><a href="%s">%s</a> — %s%s %s</li>' % (lien, e(GENRES.get(x['genre'], x['genre'])), e(x['constat']),
                                                                     (' <em>%s</em>' % e(x['motif'])) if x['motif'] else '', boutons))
        corps.append('<h3>%s (%d)</h3><ul>%s</ul>' % (e(titre), len(lignes), ''.join(items)))
    return ('<section class="rn126 carte" aria-label="Cette nuit"><h2>Cette nuit</h2><p class="rn126-nuit">Revue des dossiers du %s : %d constat(s). '
            'Rien n’a été envoyé.</p>%s</section>' % (e(cr['nuit']), len(cr['lignes']), ''.join(corps)))
