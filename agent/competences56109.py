"""Compléments métier 5.6.109 : sélection déterministe, sans appel de modèle.

Les ressources courtes complètent la méthode du cabinet. Elles n'accordent aucun
droit ni capacité réseau et passent par le registre/budget/traçage existants.

5.6.119 (lot C, C5) : compétences du cabinet mieux retrouvées.
- **Index local** limité au nom, à la description et aux phrases déclencheuses (situations d'emploi, mots-clés) de chaque compétence du
  cabinet approuvée (activée) ; le corps (``instructions``) n'est jamais lu pour l'index : il n'est chargé qu'une fois la compétence choisie.
- **Égalité** : si les deux meilleures compétences ont des scores à moins de 0,06 l'une de l'autre, aucune n'est choisie d'office :
  l'assistant demande laquelle utiliser (``reponse_ambiguite``), sans appel de modèle. Une demande qui nomme la compétence la départage.
- **Contrôle de qualité à l'approbation** (non bloquant) : description de moins de 40 caractères, une seule phrase déclencheuse,
  déclencheurs identiques à ceux d'une autre compétence.
- **Version épinglée** : à l'approbation, l'empreinte du contenu (instructions et manifeste) de la version approuvée est gardée ; un contenu
  qui ne correspond plus à l'empreinte n'est pas transmis (``contenu_epingle``).
"""
from datetime import datetime, timezone
import hashlib
import json
import math
import re
from html import escape
from .common import Stop, fold

# 5.6.109 (lot K, F06) : méthodes de CRÉATION d'un acte. En phase d'analyse, elles ne sont chargées que si la vraie consigne demande de
# préparer l'acte : « Analyser l'assignation reçue » ne charge pas la méthode qui sert à en rédiger une (mot « assignation » trop large).
CREATION = frozenset(('builtin.metier109.assignation_generale', 'builtin.metier109.assignation_jex', 'builtin.metier109.assignation_refere',
                      'builtin.metier109.assignation_commerce', 'builtin.metier109.requete_speciale'))
VERBES_CREATION = ('redige', 'rediger', 'redigez', 'prepare', 'preparer', 'preparez', 'etablis', 'etablir', 'ecris', 'ecrire', 'cree', 'creer',
                   'dresse', 'dresser', 'projet', 'trame', 'modele')
# Ce que fait chaque méthode, dit à l'avocat dans l'écran Compétences existant avant toute activation (texte du logiciel, pas du paquet).
DESCRIPTIONS = {
    'builtin.metier109.analyse_dossier': 'Inventaire des pièces, chronologie et contradictions du dossier ; sépare actes, preuves, allégations '
                                         'et données administratives, et dit ce qui n’a pas été lu.',
    'builtin.metier109.conclusions_adverses': 'Tableau contradictoire des conclusions adverses (prétention, moyen, pièce, faiblesse, réplique) ; '
                                              'mesure aussi la solidité adverse au lieu d’amplifier chaque faiblesse.',
    'builtin.metier109.strategie_contentieuse': 'Compare les options et les objections des deux parties ; recommandations conditionnelles, '
                                                'chacune reliée à ses sources.',
    'builtin.metier109.simulation_decision': 'Prépare un avis contradictoire sur l’issue possible ; les probabilités restent au service statistique, '
                                             'jamais un pourcentage inventé par le modèle.',
    'builtin.metier109.assignation_generale': 'Qualifie la demande avant la trame d’une assignation : juridiction, mentions et délais vérifiés ; '
                                              'aucune voie de saisine universelle.',
    'builtin.metier109.assignation_jex': 'Branche dédiée au juge de l’exécution : mesure, titre exécutoire et objet contesté, avec les textes utiles.',
    'builtin.metier109.assignation_refere': 'Distingue les fondements et conditions du référé judiciaire ; aucun référé n’est traité comme une urgence unique.',
    'builtin.metier109.assignation_commerce': 'Contentieux commercial et tribunal des activités économiques : juridiction, ressort, objet et régime '
                                              'identifiés avant les mentions.',
    'builtin.metier109.requete_speciale': 'Requêtes devant le juge des contentieux de la protection, les prud’hommes ou en tutelle : branches et '
                                          'pièces propres à chaque saisine.',
    'builtin.metier109.comptes_annuels': 'Contrôle des documents d’approbation des comptes selon la forme et les statuts ; chiffres contrôlés, '
                                         'modèles réellement installés.',
    'builtin.metier109.politique_rgpd': 'Cadre une politique de confidentialité à partir des traitements réels ; signale les ressources absentes.',
    'builtin.metier109.relecture_francaise': 'Corrections de langue ciblées ; préserve citations, montants, faits, qualifications et renvois. '
                                             'Ne certifie pas le contenu juridique.',
    'builtin.metier109.rentabilite': 'Budget et rentabilité d’un dossier à partir de la convention, du catalogue et des calculs du logiciel ; '
                                     'estimation, temps passé, facture et règlement restent distincts.',
}
PHASES_LIBELLES = {'decision': 'décision', 'analyse': 'analyse', 'redaction_courriel': 'rédaction d’un courriel',
                   'redaction_document': 'rédaction d’un document', 'controle': 'contrôle'}


def _consigne(text):
    return ' '+re.sub(r'[^a-z0-9]+',' ',fold(str(text or ''))).strip()+' '


def usage_admis(manifest, text, phase=''):
    """Ne pas choisir un parcours de création pour une simple pièce citée.

    Filtre de méthode seulement ; l'autorisation d'action reste dans le service.
    Le texte est la consigne réelle, pas le contenu du document examiné.
    5.6.109 (lot K) : en phase d'analyse, une méthode de création (``CREATION``) exige une consigne de préparation.
    """
    sid=manifest.get('id','')
    if sid in CREATION and phase == 'analyse':
        hay = _consigne(text)
        if not any(' ' + v + ' ' in hay for v in VERBES_CREATION):
            return False
    if not sid.startswith('builtin.parcours109.'):
        return True
    hay=' '+re.sub(r'[^a-z0-9]+',' ',fold(str(text))).strip()+' '
    if sid.endswith(('inpi', 'infogreffe', 'carpa_rib', 'pappers_documents', 'international')):
        # Demande de parcours explicite, jamais un mandat lu dans une pièce.
        verbs = ('connecte', 'connecter', 'prepare', 'preparer', 'effectue', 'effectuer',
                 'recupere', 'recuperer', 'telecharge', 'telecharger', 'obtiens', 'obtenir',
                 'demande', 'demander', 'commande', 'commander', 'remplis', 'remplir')
        if sid.endswith('international'):
            verbs+=('consulte', 'consulter', 'recherche', 'rechercher')
        return any(' '+v+' ' in hay for v in verbs)
    verbs=(('prepare','preparer','redige','rediger','reponds','repondre','cree','creer','joins','joindre','propose','proposer')
           if sid.endswith('offre_brouillon') else
           ('connecte','connecter','recupere','recuperer','telecharge','telecharger','consulte','consulter','collecte','collecter'))
    return any(' '+v+' ' in hay for v in verbs)


def candidats(desk, text, phase, kind, rows):
    from . import competences5632 as c
    normaliser=lambda x:re.sub(r'[^a-z0-9]+',' ',fold(str(x))).strip()
    hay = ' ' + normaliser(text or '') + ' '
    scored = []
    for s in rows:
        if not s['id'].startswith(('builtin.metier109.', 'builtin.parcours109.')):
            continue
        m = json.loads(c._row(desk, s['id'], s['version'])['manifest'])
        if (m.get('role') != 'specialisation' or c.perimee(m)
                or phase not in (m.get('allowed_phases') or []) or not usage_admis(m,text,phase)):
            continue
        tags = [normaliser(x) for x in m.get('auto_select_tags') or [] if x]
        hits = sorted({t for t in tags if re.search(r'(?<![a-z0-9])'+re.escape(t)+r'(?![a-z0-9])', hay)})
        cible = kind in (m.get('target_kinds') or [])
        if not cible and not hits:
            continue
        # Les expressions longues/spécifiques l'emportent sur « assignation ».
        score = (int(cible), max((len(t.split()) for t in hits), default=0), len(hits))
        raison = 'Complément du type de travail « '+kind+' »' if cible else 'Expressions métier : '+', '.join(hits[:5])
        scored.append((score, s['id'], {'id':s['id'],'version':s['version'],
                       'mode':'specialisation','reason':raison}))
    scored.sort(key=lambda x:(tuple(-v for v in x[0]), x[1]))
    return [x[2] for x in scored]


def carte(s):
    """5.6.109 (lot K, F06) : bloc de la carte d'une méthode complémentaire dans l'écran Compétences existant (``competences5632.carte56108``).

    Dit ce qu'elle fait, à quelles étapes elle peut servir, qu'elle complète la méthode générale sans la remplacer et qu'elle est désactivée
    tant que l'avocat ne l'active pas (bouton « Activer » de la carte). Texte échappé ; aucune écriture, aucun script."""
    if s.get('role') != 'specialisation':
        return ''
    sid = str(s.get('id') or '')
    fait = DESCRIPTIONS.get(sid) or str(s.get('description') or '')
    phases = ', '.join(PHASES_LIBELLES.get(p, p) for p in s.get('phases_permises') or [])
    etat = ('Activée par le cabinet : elle peut compléter la méthode générale aux étapes indiquées.' if s.get('enabled') else
            ('Proposée à l’activation, désactivée : rien n’est transmis au modèle tant que vous ne l’activez pas.' if s.get('activation_suggeree') else
             'Désactivée : à activer seulement après relecture, pour les dossiers concernés.'))
    creation = ('<p class="f5632-hint">Méthode de création d’un acte : en analyse, elle ne sert que si la consigne demande de préparer l’acte.</p>'
                if sid in CREATION else '')
    return ('<div class="k56109-methode"><p><strong>Ce qu’elle fait :</strong> <span>%s</span></p><p class="f5632-hint">Étapes : %s.</p>'
            '<p class="f5632-hint">Elle complète la méthode générale du cabinet (Assistant juridique par défaut) sans la remplacer ; deux méthodes au plus '
            'par travail. Elle n’accorde aucun droit, aucun accès ni aucune action.</p>%s<p class="k5632-partial">%s</p></div>') % (
        escape(fait), escape(phases or '—'), creation, escape(etat))


# ================================================================================================ 5.6.119 (lot C, C5)
# 5.6.119 (C5) : export de réversibilité : versions épinglées exportées ; index reconstruit depuis les compétences (aucune donnée propre)
EXPORT = (('competences', 'versions_epinglees_des_competences', 'competences56119_epingles', 'desk.sqlite3', None),)
EXPORT_EXCLUES = (('competences56119_index', 'Index de recherche reconstruit depuis les compétences du cabinet (nom, description, phrases '
                   'déclenchantes) : aucune donnée qui ne soit déjà exportée avec les compétences.'),)

MESSAGES = {
    'competence_absente': 'Compétence introuvable.',
    'competence_modifiee_depuis_approbation': 'Le contenu de cette compétence ne correspond plus à la version approuvée : elle n’est pas utilisée. '
                                              'Relisez-la puis approuvez-la de nouveau.',
}
ECART_EGALITE = 0.06
SCORE_MIN = 0.15
DESCRIPTION_MIN = 40
ORIGINES_CABINET = ('import', 'personal', 'copy')       # compétences du cabinet (les méthodes fournies ont leur propre sélection)
VIDES = frozenset('''a au aux avec ce ces cet cette d dans de des du elle en et il je la le les leur lui ma mais me mes moi mon ne nos notre nous on ou
par pas pour qu que qui sa se ses son sur ta te tes toi ton tu un une vos votre vous y est sont faire fais faites peux pouvez merci stp svp
moi nous l s n m j c t'''.split())
SCHEMA_C5 = '''
CREATE TABLE IF NOT EXISTS competences56119_index(id TEXT PRIMARY KEY, version TEXT NOT NULL, sha256 TEXT NOT NULL, nom TEXT NOT NULL, termes TEXT NOT NULL,
  declencheurs TEXT NOT NULL, signature TEXT NOT NULL, maj TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS competences56119_epingles(id TEXT NOT NULL, version TEXT NOT NULL, empreinte TEXT NOT NULL, par TEXT NOT NULL, le TEXT NOT NULL,
  avertissements TEXT NOT NULL DEFAULT '[]', PRIMARY KEY(id, version));
'''
_PRET = set()


def _maintenant():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def _schema_c5(desk):
    try:
        from .desk import _schema_key
        cle = _schema_key(desk.c)
    except Exception:   # noqa: BLE001
        cle = None
    if cle is not None and cle in _PRET:
        return
    if desk.db.in_transaction:
        for instruction in SCHEMA_C5.split(';'):
            if instruction.strip():
                desk.db.execute(instruction)
    else:
        desk.db.executescript(SCHEMA_C5)
    if cle is not None:
        if len(_PRET) >= 256:
            _PRET.clear()
        _PRET.add(cle)


def racine(mot):
    """Racine grossière et déterministe : pluriel retiré, six premières lettres (« assignation », « assigner » → « assign »)."""
    mot = mot[:-1] if len(mot) > 4 and mot.endswith(('s', 'x')) else mot
    return mot[:6]


def termes(texte):
    return [racine(m) for m in re.findall(r'[a-z0-9]+', fold(str(texte or ''))) if m not in VIDES and len(m) > 1]


def _phrase(texte):
    return ' '.join(termes(texte))


def declencheurs_de(manifest):
    vus, out = set(), []
    for x in list(manifest.get('situations') or []) + list(manifest.get('auto_select_tags') or []):
        p = _phrase(x)
        if p and p not in vus:
            vus.add(p)
            out.append(p)
    return out


def _lignes(desk, owner):
    """Compétences du cabinet approuvées et visibles : métadonnées seulement (jamais la colonne ``instructions``)."""
    from . import competences5632 as c
    c.schema(desk)
    rows = desk.db.execute('''SELECT s.id, s.version, s.name, s.description, s.manifest, s.sha256, st.scope, st.owner FROM skill_state5632 st
                               JOIN skills5632 s ON s.id=st.id AND s.version=st.active_version WHERE st.enabled=1 ORDER BY s.id''').fetchall()
    return [r for r in rows if r['scope'] == 'cabinet' or r['owner'] == owner]


def indexer(desk, owner='cabinet'):
    """Index local (table ``competences56119_index``), refait pour une compétence dont la version ou l'empreinte a changé."""
    _schema_c5(desk)
    out = []
    presents = set()
    for r in _lignes(desk, owner):
        try:
            m = json.loads(r['manifest'] or '{}')
        except ValueError:
            m = {}
        if m.get('origin', 'import') not in ORIGINES_CABINET and not str(r['id']).startswith(('import.', 'perso.', 'copie.')):
            continue
        presents.add(r['id'])
        signature = '%s|%s' % (r['version'], r['sha256'])
        connu = desk.db.execute('SELECT * FROM competences56119_index WHERE id=?', (r['id'],)).fetchone()
        if not connu or connu['signature'] != signature:
            decl = declencheurs_de(m)
            t = termes(' '.join([r['name'], r['description']] + list(m.get('situations') or []) + list(m.get('auto_select_tags') or [])))
            desk.db.execute('INSERT OR REPLACE INTO competences56119_index(id,version,sha256,nom,termes,declencheurs,signature,maj) VALUES(?,?,?,?,?,?,?,?)',
                            (r['id'], r['version'], r['sha256'], r['name'], json.dumps(t), json.dumps(decl, ensure_ascii=False), signature, _maintenant()))
            connu = desk.db.execute('SELECT * FROM competences56119_index WHERE id=?', (r['id'],)).fetchone()
        out.append({'id': connu['id'], 'version': connu['version'], 'nom': connu['nom'], 'termes': json.loads(connu['termes']),
                    'declencheurs': json.loads(connu['declencheurs'])})
    if not desk.db.in_transaction:
        desk.db.commit()
    return out


def classer(desk, texte, owner='cabinet'):
    """[{'id', 'version', 'nom', 'score'}] du plus proche au moins proche (score de 0 à 1, au moins ``SCORE_MIN``).

    Score : 0,6 × meilleure couverture d'une phrase déclencheuse (part de ses mots présents dans la demande) + 0,4 × proximité des mots
    (cosinus pondéré par la rareté des mots dans l'index). Une demande qui nomme la compétence lui donne 1."""
    index = indexer(desk, owner)
    if not index:
        return []
    demande = set(termes(texte))
    nom_demande = ' %s ' % _phrase(texte)
    n = len(index)
    frequence = {}
    for x in index:
        for t in set(x['termes']):
            frequence[t] = frequence.get(t, 0) + 1
    poids = {t: math.log(1 + n / f) for t, f in frequence.items()}
    out = []
    for x in index:
        nom = _phrase(x['nom'])
        if nom and len(nom.split()) >= 2 and ' %s ' % nom in nom_demande:
            out.append({'id': x['id'], 'version': x['version'], 'nom': x['nom'], 'score': 1.0})
            continue
        couverture = 0.0
        for d in x['declencheurs']:
            mots = set(d.split())
            if mots:
                couverture = max(couverture, len(mots & demande) / len(mots))
        vec = set(x['termes'])
        commun = sum(poids.get(t, 0) ** 2 for t in vec & demande)
        norme = math.sqrt(sum(poids.get(t, 0) ** 2 for t in vec)) * math.sqrt(sum(poids.get(t, math.log(1 + n)) ** 2 for t in demande) or 1)
        cosinus = commun / norme if norme else 0.0
        score = round(0.6 * couverture + 0.4 * cosinus, 4)
        if score >= SCORE_MIN:
            out.append({'id': x['id'], 'version': x['version'], 'nom': x['nom'], 'score': score})
    out.sort(key=lambda y: (-y['score'], y['id']))
    return out


def departager(desk, texte, owner='cabinet'):
    """{'choix': compétence ou None, 'ambigu': bool, 'candidats': [deux meilleures]} : égalité si l'écart est inférieur à 0,06."""
    rang = classer(desk, texte, owner)
    if not rang:
        return {'choix': None, 'ambigu': False, 'candidats': []}
    if len(rang) >= 2 and rang[0]['score'] - rang[1]['score'] < ECART_EGALITE:
        return {'choix': None, 'ambigu': True, 'candidats': rang[:2]}
    return {'choix': rang[0], 'ambigu': False, 'candidats': rang[:2]}


def question_ambiguite(candidats):
    a, b = candidats[0]['nom'], candidats[1]['nom']
    return ('Deux compétences du cabinet conviennent à cette demande : « %s » et « %s ». Laquelle utiliser ? '
            'Reprenez votre demande en précisant « avec %s » ou « avec %s ».') % (a, b, a, b)


def reponse_ambiguite(desk, texte, owner='cabinet'):
    """Réponse de l'assistant sans modèle quand deux compétences du cabinet sont à égalité ; ``None`` sinon."""
    try:
        tri = departager(desk, texte, owner)
    except Exception:   # noqa: BLE001 — un index illisible n'empêche jamais la réponse
        return None
    if not tri['ambigu']:
        return None
    desk.audit('competences56119_egalite', {'candidats': [x['id'] for x in tri['candidats']], 'scores': [x['score'] for x in tri['candidats']]})
    return {'answer': question_ambiguite(tri['candidats']), 'sources': [], 'proposed_actions': [], 'conversation': True,
            'competences_a_choisir': [{'id': x['id'], 'nom': x['nom']} for x in tri['candidats']]}


def controle_qualite(desk, sid, nom, description, manifest, owner='cabinet'):
    """Avertissements non bloquants (liste de phrases) pour une compétence que l'on approuve."""
    out = []
    if len(re.sub(r'\s+', ' ', str(description or '')).strip()) < DESCRIPTION_MIN:
        out.append('Description trop courte (moins de %d caractères) : l’assistant la retrouvera mal.' % DESCRIPTION_MIN)
    decl = [d for d in (_phrase(x) for x in list(manifest.get('situations') or [])) if d]
    if len(set(decl)) <= 1:
        out.append('Une seule phrase déclencheuse : ajoutez d’autres situations d’emploi pour qu’elle soit retrouvée.')
    mien = set(declencheurs_de(manifest))
    if mien:
        for x in indexer(desk, owner):
            if x['id'] != sid and mien == set(x['declencheurs']):
                out.append('Déclencheurs identiques à ceux de la compétence « %s » : l’assistant devra demander laquelle utiliser.' % x['nom'])
    return out


def empreinte_contenu(instructions, manifest_json):
    return hashlib.sha256(('%s\n\x00%s' % (instructions or '', manifest_json or '')).encode('utf-8')).hexdigest()


def approuver(desk, owner, sid, version=None):
    """Activation (« Activer » de la page Compétences) avec contrôle de qualité non bloquant et version épinglée."""
    from . import competences5632 as c
    _schema_c5(desk)
    res = c.set_enabled(desk, owner, sid, True, version)
    row = c._row(desk, sid, version)
    try:
        manifest = json.loads(row['manifest'] or '{}')
    except ValueError:
        manifest = {}
    avert = controle_qualite(desk, sid, row['name'], row['description'], manifest, owner)
    emp = empreinte_contenu(row['instructions'], row['manifest'])
    desk.db.execute('INSERT OR REPLACE INTO competences56119_epingles(id,version,empreinte,par,le,avertissements) VALUES(?,?,?,?,?,?)',
                    (sid, row['version'], emp, str(owner)[:160], _maintenant(), json.dumps(avert, ensure_ascii=False)))
    desk.db.commit()
    desk.audit('competences56119_approbation', {'id': sid, 'version': row['version'], 'avertissements': len(avert)})
    message = 'Compétence activée (version %s épinglée).' % row['version']
    if avert:
        message += ' À améliorer : ' + ' '.join(avert)
    return dict(res, version=row['version'], empreinte=emp, avertissements=avert, message=message)


def epingle(desk, sid, version):
    _schema_c5(desk)
    r = desk.db.execute('SELECT * FROM competences56119_epingles WHERE id=? AND version=?', (sid, version)).fetchone()
    return dict(r, avertissements=json.loads(r['avertissements'] or '[]')) if r else None


def contenu_epingle(desk, sid, version):
    """Instructions de la version approuvée, seulement si elles correspondent à l'empreinte épinglée (sinon refus lisible).
    Une compétence activée avant la 5.6.119 (sans épingle) est rendue telle quelle."""
    from . import competences5632 as c
    row = c._row(desk, sid, version)
    e_ = epingle(desk, sid, row['version'])
    if e_ and e_['empreinte'] != empreinte_contenu(row['instructions'], row['manifest']):
        raise Stop('competence_modifiee_depuis_approbation')
    return row['instructions']


def qualite_html(desk, s):
    """Bloc de la carte d'une compétence du cabinet (page Compétences) : version épinglée et avertissements de qualité (texte échappé)."""
    if not s.get('enabled'):
        return ''
    e_ = epingle(desk, str(s.get('id') or ''), str(s.get('version') or ''))
    if not e_:
        return ''
    morceaux = '<p class="f5632-hint c119-epingle">Version %s épinglée à l’approbation (empreinte %s).</p>' % (escape(e_['version']), escape(e_['empreinte'][:12]))
    if e_['avertissements']:
        morceaux += '<ul class="k5632-partial c119-qualite">%s</ul>' % ''.join('<li>%s</li>' % escape(a) for a in e_['avertissements'])
    return morceaux
