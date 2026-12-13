"""5.6.121 (lot AG, et OT5) : créer un agent en quelques mots, avec une galerie d'exemples.

Un agent est une **routine personnalisée** (``routines5652``, type ``agent``) : même définition versionnée, même planification, mêmes pause,
reprise, duplication, suppression et occurrences ; aucun second registre. Ce qui s'ajoute : la liste des outils du registre ``outils56121``
qu'il emploie (niveaux « lire » et « préparer » seulement, gardée dans ``permissions_json``), la galerie d'exemples, la fiche proposée à
partir d'une phrase, et l'essai sans effet.

- **AG1. Galerie** « Agents prêts à l'emploi » : chaque carte dit ce que fait l'agent, quand il passe, ce qu'il lit, ce qu'il produit ;
  « Utiliser cet agent » remplit la fiche, réglable ensuite.
- **AG2. Une phrase → une fiche** : le modèle propose la fiche dans un schéma FERMÉ (fréquences, jours, heure, outils en énumération) ; le code
  la normalise (calendrier des routines, outils « agir » écartés et signalés). Sans modèle, une lecture par règles propose une fiche simple.
  L'avocat corrige la fiche avant de l'enregistrer ; rien n'est créé par le modèle.
- **AG3. Essayer maintenant** : un passage sur un dossier choisi, canal « essai » : les lectures sont faites, les préparations seulement
  décrites (« aurait préparé »), aucune action ; résultat affiché, rien d'enregistré. Puis la carte de l'agent montre son dernier résultat,
  son prochain passage, « Mettre en pause », « Modifier », « Dupliquer ».
- **AG4. Garde-fous inchangés** : droits du compte et dossiers réservés relus à chaque passage (``outils56121.Contexte``), politique des
  données (modèle local pour un dossier exclu), journal des appels, durée et nombre d'appels affichés ; aucun outil du registre ne crée,
  ne modifie ni ne lance un agent ou une routine : un agent ne crée jamais un autre agent.
"""
from datetime import datetime, timezone
from html import escape as e
import json
import re

from . import outils56121 as ot
from .common import Stop, load_matters, matter_display

MESSAGES = {
    'ag56121_phrase_requise': 'Décrivez en une phrase ce que l’agent doit faire (10 à 600 caractères).',
    'ag56121_outil_interdit': 'Un agent n’utilise que des outils de lecture et de préparation du registre.',
    'ag56121_outils_requis': 'Choisissez au moins un outil pour l’agent.',
    'ag56121_galerie_inconnue': 'Exemple inconnu.',
    'ag56121_agent_absent': 'Agent introuvable.',
    'ag56121_role': 'Seuls un avocat ou un administrateur créent ou modifient un agent.',
}
TYPE = 'agent'
VALIDATION = ('Ce que l’agent prépare reste à relire ou à valider (brouillons, notes, factures proposées, projets de relance, événements) ; '
              'il n’envoie, ne supprime, ne dépose et ne signe jamais rien.')
GALERIE = (
    {'id': 'veille_dossier', 'nom': 'Veille d’un dossier', 'fait': 'Relève chaque matin les nouvelles écritures, décisions et échéances du dossier.',
     'quand': {'freq': 'jours', 'days': '12345', 'time': '07:45'}, 'lit': 'Fiche et mémoire du dossier, échéances, veille juridique',
     'produit': 'Un compte rendu des nouveautés', 'outils': ('fiche_dossier', 'memoire_dossier', 'echeances', 'veille_juridique'),
     'consigne': 'Relève les nouveautés du dossier depuis le dernier passage : nouvelles pièces et écritures, décisions, échéances proches. Signale ce qui demande une décision.'},
    {'id': 'pieces_manquantes', 'nom': 'Relance des pièces manquantes', 'fait': 'Liste les pièces attendues par dossier et prépare des courriels à relire.',
     'quand': {'freq': 'hebdomadaire', 'days': '1', 'time': '09:00'}, 'lit': 'Fiche du dossier, recherche dans les pièces et courriels',
     'produit': 'La liste des pièces manquantes et des projets de courriels (Brouillons, jamais envoyés)', 'outils': ('fiche_dossier', 'chercher', 'preparer_brouillon'),
     'consigne': 'Repère les pièces demandées au client et non reçues ; prépare un courriel de relance courtois à relire, sans l’envoyer.'},
    {'id': 'preparation_audience', 'nom': 'Préparation d’audience la veille', 'fait': 'La veille d’une audience : pièces, chronologie, points à plaider.',
     'quand': {'freq': 'jours', 'days': '12345', 'time': '17:00'}, 'lit': 'Échéances et agenda, fiche et mémoire du dossier',
     'produit': 'Une note de préparation d’audience (Word, à relire)', 'outils': ('echeances', 'fiche_dossier', 'memoire_dossier', 'deposer_note'),
     'consigne': 'Si une audience a lieu demain, prépare une note : pièces utiles, chronologie sourcée, points à plaider. Sinon, ne prépare rien.'},
    {'id': 'suivi_impayes', 'nom': 'Suivi des impayés', 'fait': 'Relances graduées des factures échues : projets seulement.',
     'quand': {'freq': 'hebdomadaire', 'days': '1', 'time': '08:30'}, 'lit': 'Factures, impayés et relances en attente',
     'produit': 'Des projets de relance à relire (paliers du cabinet)', 'outils': ('factures_a_suivre', 'preparer_relances'),
     'consigne': 'Fais le point des impayés échus et prépare les projets de relance du jour, à relire ; n’envoie rien.'},
    {'id': 'surveillance_marque', 'nom': 'Surveillance d’une marque', 'fait': 'Rappelle les recherches de marques et les pistes à revoir.',
     'quand': {'freq': 'hebdomadaire', 'days': '2', 'time': '09:00'}, 'lit': 'Registres de propriété industrielle (recherches récentes)',
     'produit': 'Un compte rendu des pistes à vérifier', 'outils': ('registres_pi',),
     'consigne': 'Fais le point des recherches de marques récentes et des pistes à vérifier sur les registres officiels ; une nouvelle recherche se lance depuis sa page.'},
    {'id': 'synthese_client', 'nom': 'Synthèse hebdomadaire au client', 'fait': 'Chaque vendredi, un projet de point d’avancement pour le client.',
     'quand': {'freq': 'hebdomadaire', 'days': '5', 'time': '16:00'}, 'lit': 'Fiche et mémoire du dossier, échéances',
     'produit': 'Un projet de courriel au client (Brouillons, à relire)', 'outils': ('fiche_dossier', 'memoire_dossier', 'echeances', 'preparer_brouillon'),
     'consigne': 'Rédige un point d’avancement clair pour le client : ce qui a été fait cette semaine, les prochaines étapes et les dates utiles ; dépose-le en brouillon.'},
    {'id': 'tri_courriels', 'nom': 'Tri des courriels d’un dossier', 'fait': 'Repère les courriels du dossier qui attendent une réponse et prépare des brouillons.',
     'quand': {'freq': 'jours', 'days': '12345', 'time': '08:00'}, 'lit': 'Courriels indexés du dossier',
     'produit': 'Des réponses en brouillon, à relire', 'outils': ('chercher', 'lire_document', 'preparer_brouillon'),
     'consigne': 'Repère les courriels reçus du dossier qui attendent une réponse ; prépare pour chacun une réponse en brouillon, à relire.'},
    {'id': 'veille_jurisprudence', 'nom': 'Veille jurisprudentielle d’une matière', 'fait': 'Décisions nouvelles d’une matière, sourcées.',
     'quand': {'freq': 'jours', 'days': '12345', 'time': '07:30'}, 'lit': 'Veille juridique et sources juridiques reliées',
     'produit': 'Un compte rendu sourcé des décisions nouvelles', 'outils': ('veille_juridique', 'recherche_juridique'),
     'consigne': 'Relève les décisions nouvelles de la matière suivie, avec leur source et leur date ; distingue décision et commentaire.'},
)
GALERIE_PAR_ID = {g['id']: g for g in GALERIE}
JOURS = {'lundi': '1', 'mardi': '2', 'mercredi': '3', 'jeudi': '4', 'vendredi': '5', 'samedi': '6', 'dimanche': '7'}


def message(code):
    return MESSAGES.get(str(code or '').split(':')[0]) or ot.message(code)


def _rt():
    from . import routines5652
    return routines5652


def outils_permis():
    return {o['nom'] for o in ot.outils_agent()}


def valider_outils(noms):
    """Liste d'outils d'un agent : connus du registre, de niveau lire ou préparer. Rend la liste propre ; refus lisible sinon."""
    noms = [str(n) for n in (noms or []) if str(n).strip()]
    permis = outils_permis()
    if any(n not in permis for n in noms):
        raise Stop('ag56121_outil_interdit')
    if not noms:
        raise Stop('ag56121_outils_requis')
    return sorted(dict.fromkeys(noms))


def quand_libelle(q):
    from .routines5652 import DAYS, FREQS
    jours = dict(DAYS)
    out = FREQS.get(q.get('freq'), '')
    if q.get('freq') in ('jours', 'hebdomadaire') and q.get('days'):
        out += ' (%s)' % ', '.join(jours.get(d, d) for d in q['days'])
    return '%s à %s' % (out, q.get('time', ''))


def _validation(outils):
    prep = [ot.REGISTRE[n]['titre'] for n in outils if n in ot.REGISTRE and ot.REGISTRE[n]['niveau'] == 'preparer']
    return (('À valider : %s. ' % ', '.join(prep)) if prep else 'Lecture seule : rien n’est préparé. ') + VALIDATION


def fiche_publique(f):
    f = dict(f)
    f['quand_libelle'] = quand_libelle(f['quand'])
    f['validation'] = _validation(f['outils'])
    f['outils_detail'] = [{'nom': n, 'titre': ot.REGISTRE[n]['titre'], 'niveau': ot.REGISTRE[n]['niveau']} for n in f['outils'] if n in ot.REGISTRE]
    return f


def depuis_galerie(gid):
    ot.tous()
    g = GALERIE_PAR_ID.get(str(gid or ''))
    if g is None:
        raise Stop('ag56121_galerie_inconnue')
    return fiche_publique({'nom': g['nom'], 'quand': dict(g['quand']), 'dossiers': [], 'sources': g['lit'], 'resultat': g['produit'], 'outils': list(g['outils']),
                           'consigne': g['consigne'], 'galerie': g['id'], 'ecartes': []})


def galerie():
    ot.tous()
    return [{**{k: g[k] for k in ('id', 'nom', 'fait', 'lit', 'produit', 'consigne')}, 'quand': dict(g['quand']), 'quand_libelle': quand_libelle(g['quand']),
             'outils': [{'nom': n, 'titre': ot.REGISTRE[n]['titre'], 'niveau': ot.REGISTRE[n]['niveau']} for n in g['outils']]} for g in GALERIE]


# ================================================================================================ AG2 : une phrase → une fiche
def fiche_par_regles(phrase):
    """Lecture simple, sans modèle : fréquence, jour, heure et outils reconnus par des mots ; l'avocat corrige ensuite."""
    from .common import fold
    f = fold(phrase)
    quand = {'freq': 'jours', 'days': '12345', 'time': '08:00'}
    jours = [v for k, v in JOURS.items() if k in f]
    if jours and ('chaque' in f or 'tous les' in f):
        quand = {'freq': 'hebdomadaire' if len(jours) == 1 else 'jours', 'days': ''.join(sorted(set(jours))), 'time': '08:00'}
    elif 'chaque semaine' in f or 'hebdomadaire' in f:
        quand = {'freq': 'hebdomadaire', 'days': '1', 'time': '08:00'}
    elif 'chaque mois' in f or 'mensuel' in f:
        quand = {'freq': 'mensuel', 'monthday': 1, 'time': '08:00'}
    elif 'tous les jours' in f or 'chaque jour' in f or 'quotidien' in f:
        quand = {'freq': 'quotidien', 'time': '08:00'}
    h = re.search(r'\b([01]?\d|2[0-3])\s*(?:h|:)\s*([0-5]\d)?\b', f)
    if h:
        quand['time'] = '%02d:%s' % (int(h.group(1)), h.group(2) or '00')
    elif 'soir' in f:
        quand['time'] = '18:00'
    outils = []
    regles = ((('courriel', 'mail', 'client'), ('preparer_brouillon',)), (('impaye', 'factur', 'relance'), ('factures_a_suivre', 'preparer_relances')),
              (('audience',), ('echeances', 'fiche_dossier', 'deposer_note')), (('jurisprudence', 'decision', 'veille'), ('veille_juridique', 'recherche_juridique')),
              (('marque', 'brevet'), ('registres_pi',)), (('piece',), ('fiche_dossier', 'chercher')), (('echeance', 'delai'), ('echeances',)),
              (('nouvelle', 'sans nouvelle', 'dossier'), ('lister_dossiers', 'fiche_dossier')))
    for mots, noms in regles:
        if any(m in f for m in mots):
            outils += [n for n in noms if n not in outils]
    if not outils:
        outils = ['fiche_dossier', 'echeances']
    if 'preparer_brouillon' in outils and not any(n in outils for n in ('fiche_dossier', 'chercher', 'lister_dossiers')):
        outils.insert(0, 'fiche_dossier')
    nom = ' '.join(str(phrase).split()[:6]).rstrip(',.;:')
    return {'nom': (nom[:1].upper() + nom[1:])[:80] or 'Mon agent', 'quand': quand, 'dossiers': [], 'sources': '', 'resultat': 'Un compte rendu à relire',
            'outils': outils, 'consigne': ' '.join(str(phrase).split())[:600], 'galerie': '', 'ecartes': []}


def schema_fiche():
    from .routines5652 import FREQS
    return {'type': 'object', 'additionalProperties': False, 'required': ['nom', 'frequence', 'heure', 'outils', 'consigne'],
            'properties': {'nom': {'type': 'string', 'maxLength': 80}, 'frequence': {'type': 'string', 'enum': sorted(FREQS)},
                           'jours': {'type': 'string', 'maxLength': 7, 'description': 'chiffres 1 (lundi) à 7 (dimanche)'},
                           'heure': {'type': 'string', 'maxLength': 5, 'description': 'HH:MM'},
                           'sources': {'type': 'string', 'maxLength': 300}, 'resultat': {'type': 'string', 'maxLength': 300},
                           'outils': {'type': 'array', 'maxItems': 8, 'items': {'type': 'string', 'enum': sorted(o['nom'] for o in ot.tous())}},
                           'consigne': {'type': 'string', 'maxLength': 1500}}}


def proposer_fiche(desk, owner, role, phrase, modele=None):
    """Fiche proposée (jamais enregistrée ici) : le modèle remplit un schéma fermé ; le code normalise ; sans modèle, lecture par règles."""
    phrase = ' '.join(str(phrase or '').split())
    if not 10 <= len(phrase) <= 600:
        raise Stop('ag56121_phrase_requise')
    ot.tous()
    rt = _rt()
    base = fiche_par_regles(phrase)
    source = 'regles'
    try:
        from . import assistant56121 as asst, chaine5689
        modele = modele or asst.modele_pour(desk, '', False)
        systeme = ('Tu proposes la fiche d’un agent d’un cabinet d’avocats, d’après la phrase de l’avocat. Un agent lit et prépare seulement '
                   '(jamais d’envoi, de suppression, de dépôt ni de signature). Choisis la fréquence, les jours (1 = lundi … 7 = dimanche), l’heure, '
                   'les outils utiles parmi ceux fournis (de niveau lire ou preparer), ce qu’il lit et ce qu’il produit, et une consigne claire. '
                   'Réponds uniquement par l’objet JSON demandé.')
        charge = {'phrase': phrase, 'outils': [{'nom': o['nom'], 'niveau': o['niveau'], 'description': o['description'][:240]} for o in ot.outils_agent()]}
        data = chaine5689.appeler(desk, 'fiche_agent56121', systeme, charge, '', modele=modele, purpose='assistant', max_tokens=900, schema=schema_fiche(),
                                  owner=owner, role=role, labels=())
        quand = {'freq': str(data.get('frequence') or 'jours'), 'days': re.sub(r'[^1-7]', '', str(data.get('jours') or '')), 'time': str(data.get('heure') or '08:00')}
        if quand['freq'] == 'mensuel':
            quand['monthday'] = 1
        try:
            quand = rt.normalize_schedule(quand)
        except Stop:
            quand = base['quand']
        base = {'nom': str(data.get('nom') or base['nom'])[:80], 'quand': quand, 'dossiers': [], 'sources': str(data.get('sources') or '')[:300],
                'resultat': str(data.get('resultat') or base['resultat'])[:300], 'outils': [str(n) for n in data.get('outils') or []] or base['outils'],
                'consigne': str(data.get('consigne') or phrase)[:1500], 'galerie': '', 'ecartes': []}
        source = 'modele'
    except Stop:
        pass
    permis = outils_permis()
    ecartes = [n for n in base['outils'] if n not in permis]
    base['outils'] = [n for n in dict.fromkeys(base['outils']) if n in permis] or ['fiche_dossier']
    base['ecartes'] = [{'nom': n, 'motif': 'Outil d’action : jamais employé par un agent (proposition seulement, depuis l’assistant).'
                        if n in ot.REGISTRE else 'Outil inconnu.'} for n in ecartes]
    try:
        base['quand'] = rt.normalize_schedule(base['quand'])
    except Stop:
        base['quand'] = {'freq': 'jours', 'days': '12345', 'time': '08:00'}
    out = fiche_publique(base)
    out['source'] = source
    return out


# ================================================================================================ enregistrement (routines5652)
def _donnees(fiche):
    q = fiche.get('quand') if isinstance(fiche.get('quand'), dict) else {}
    return {'title': str(fiche.get('nom') or '')[:120], 'objective': str(fiche.get('resultat') or '')[:240], 'instruction': str(fiche.get('consigne') or ''),
            'task_type': TYPE, 'matters': [str(x) for x in (fiche.get('dossiers') or []) if str(x).strip()], 'schedule': q,
            'outils': fiche.get('outils') or [], 'scope': 'personnel'}


def enregistrer(desk, owner, role, fiche, activer=True, cle=''):
    if role not in ('administrateur', 'avocat'):
        raise Stop('ag56121_role')
    data = _donnees(fiche)
    data['enabled'] = 'true' if activer else 'false'
    if cle:
        data['request_key'] = cle
    row = _rt().create(desk, owner, role, data)
    return {'id': row['id'], 'version': row['version'], 'actif': bool(row['enabled']),
            'message': 'Agent enregistré et activé.' if row['enabled'] else 'Agent enregistré, en pause.'}


def modifier(desk, owner, role, rid, fiche, version):
    if role not in ('administrateur', 'avocat'):
        raise Stop('ag56121_role')
    row = _rt().get(desk, rid)
    if row['task_type'] != TYPE:
        raise Stop('ag56121_agent_absent')
    data = _donnees(fiche)
    data.pop('scope', None)
    new = _rt().update(desk, owner, role, rid, data, version)
    return {'id': new['id'], 'version': new['version'], 'message': 'Agent modifié.'}


def fiche_de(desk, owner, role, rid):
    rt = _rt()
    row = rt.get(desk, rid)
    rt.authorize(row, owner, role)
    if row['task_type'] != TYPE:
        raise Stop('ag56121_agent_absent')
    ot.tous()
    perm = json.loads(row['permissions_json'] or '{}')
    f = fiche_publique({'nom': row['title'], 'quand': json.loads(row['schedule_json']), 'dossiers': json.loads(row['matters_json']), 'sources': '',
                        'resultat': row['objective'], 'outils': perm.get('outils') or [], 'consigne': row['instruction'], 'galerie': '', 'ecartes': []})
    f.update(id=row['id'], version=row['version'], actif=bool(row['enabled']))
    return f


# ================================================================================================ exécution (AG3, AG4)
def _role_de(desk, owner):
    if owner == 'cabinet':
        return 'administrateur'
    try:
        r = desk.db.execute('SELECT role FROM membres5650 WHERE owner=?', (owner,)).fetchone()
        return r['role'] if r else 'avocat'
    except Exception:   # noqa: BLE001 — annuaire absent : rôle le plus courant, droits relus par le registre
        return 'avocat'


def passage(desk, owner, role, fiche, dossier='', essai=False, modele=None, prefix='', auth=None, plan=''):
    """Un passage de l'agent : plan sur ses seuls outils, lectures faites, préparations faites (ou décrites en essai), aucune action.
    Rend {'etapes', 'explication', 'compte_rendu', 'duree_s', 'appels', 'essai'}."""
    import time
    from . import assistant56121 as asst
    outils = valider_outils(fiche.get('outils'))
    debut = time.monotonic()
    ctx = ot.Contexte(desk, owner, role, 'essai' if essai else 'agent', prefix=prefix, auth=auth, essai=essai, plan=plan, dossier=dossier)
    if dossier:
        with ot.portee(ctx):
            from .claude5675 import _matter
            ctx.dossier = _matter(ctx, dossier)['id']
    explication, etapes = asst.derouler(desk, ctx, str(fiche.get('consigne') or ''), set(outils), modele)
    duree = round(time.monotonic() - debut, 1)
    lignes = ['# %s%s' % (fiche.get('nom') or 'Agent', (' — dossier %s' % ctx.dossier) if ctx.dossier else ''), '']
    if essai:
        lignes += ['*Essai : rien n’a été créé, déposé ni envoyé.*', '']
    if explication:
        lignes += [explication, '']
    for x in etapes:
        lignes.append('- **%s** (%s) : %s — %s' % (x['titre'], x['niveau_libelle'].lower(), x['etat_libelle'], x['message'] or ''))
    return {'etapes': etapes, 'explication': explication, 'compte_rendu': '\n'.join(lignes), 'duree_s': duree,
            'appels': sum(1 for x in etapes if x['etat'] not in ('a_faire', 'arrete')), 'essai': essai}


def essayer(desk, owner, role, fiche, dossier='', modele=None, prefix='', auth=None):
    """« Essayer maintenant » : passage d'essai sur un dossier choisi, résultat affiché sans effet ; rien n'est enregistré."""
    fiche = dict(fiche or {})
    fiche['outils'] = valider_outils(fiche.get('outils'))
    if len(str(fiche.get('consigne') or '').strip()) < 5:
        raise Stop('consigne_routine_requise')
    return passage(desk, owner, role, fiche, dossier, True, modele, prefix, auth, plan='essai')


def executer_routine(desk, oid, snap, matters, result):
    """Passage planifié (``routines5652.execute``, type « agent ») : droits du propriétaire relus, un passage par dossier suivi (ou un seul
    sans dossier), compte rendu rangé avec ceux des routines ; préparations à relire signalées « à décider »."""
    from . import routines520
    from .routines5652 import checkpoint
    owner = snap['owner'] if snap['scope'] == 'personnel' else 'cabinet'
    role = _role_de(desk, owner)
    perm = json.loads(snap.get('permissions_json') or '{}')
    fiche = {'nom': snap['title'], 'consigne': snap['instruction'], 'outils': perm.get('outils') or []}
    textes = []
    for mid in (matters or [''])[:int(snap.get('max_matters') or 10)]:
        checkpoint(desk, oid)
        try:
            out = passage(desk, owner, role, fiche, mid, False, plan='ag:' + snap['id'])
        except Stop as ex:
            result['impossible'].append('%s : %s' % ('dossier ' + mid if mid else 'cabinet', message(str(ex).split(':')[0])))
            continue
        textes.append(out['compte_rendu'])
        result['produit'].append('%s : %d appel(s) d’outils en %s s' % ('dossier ' + mid if mid else 'cabinet', out['appels'], out['duree_s']))
        for x in out['etapes']:
            if x['etat'] == 'propose' or (x['niveau'] == 'preparer' and x['etat'] == 'fait'):
                result['a_decider'].append({'dossier': mid, 'action': 'Relire : %s' % x['titre'], 'proposition': x.get('proposition', '')})
            elif x['etat'] == 'refuse':
                result['impossible'].append('%s : %s' % (x['titre'], x['message']))
    texte = '\n\n'.join(textes) or 'Aucun passage n’a pu être fait.'
    return routines520._store(desk, 'r52:' + snap['id'], datetime.now(timezone.utc).date().isoformat(), texte, {'routine': snap['id'], 'agent': True},
                              result['impossible'])


# ================================================================================================ cartes (« Mes routines | Mes agents IA » et la page)
def cartes(desk, owner, role):
    rt = _rt()
    out = []
    for r in rt.listing(desk, owner, role)['routines']:
        if r['task_type'] != TYPE:
            continue
        perm = json.loads(r['permissions_json'] or '{}')
        last = r['last']
        dernier = ''
        duree = ''
        if last:
            dernier = '%s le %s' % (rt.STATES.get(last['state'], last['state']), last['local_label'])
            try:
                d = (datetime.fromisoformat(last['updated']) - datetime.fromisoformat(last['created'])).total_seconds()
                duree = '%d s' % max(0, round(d)) if last['state'] in rt.DONE else ''
            except ValueError:
                duree = ''
        appels = desk.db.execute("SELECT COUNT(*) FROM outils56121_journal WHERE plan=?", ('ag:' + r['id'],)).fetchone()[0] if _journal_pret(desk) else 0
        out.append({'id': r['id'], 'version': r['version'], 'nom': r['title'], 'actif': bool(r['enabled']), 'quand': quand_libelle(r['schedule']),
                    'prochain': r['next'][0]['label'] if r['next'] else '', 'dernier': dernier, 'duree': duree, 'appels': appels,
                    'resultat': ((last or {}).get('result') or {}), 'outils': perm.get('outils') or [], 'editable': r['editable']})
    return out


def _journal_pret(desk):
    ot.ensure_schema(desk)
    return True


def carte_html(c, prefix):
    res = c['resultat'] or {}
    details = ''.join('<li>%s</li>' % e(str(x)) for x in (res.get('produit') or [])[:4]) + ''.join(
        '<li class="ot121-imp">%s</li>' % e(str(x)) for x in (res.get('impossible') or [])[:3])
    gestes = ''
    if c['editable']:
        gestes = ('<form class="m5-form r52-inline" data-api="m5652/routine/activer" data-reload><input type="hidden" name="id" value="%(id)s">'
                  '<input type="hidden" name="version" value="%(v)d"><input type="hidden" name="enabled" value="%(en)s">'
                  '<button class="ax-btn ghost" type="submit" data-ag121-pause>%(pause)s</button></form>'
                  '<a class="ax-btn ghost" href="%(modif)s" data-ag121-modifier>Modifier</a>'
                  '<form class="m5-form r52-inline" data-api="m5652/routine/dupliquer" data-reload><input type="hidden" name="id" value="%(id)s">'
                  '<button class="ax-btn ghost" type="submit" data-ag121-dupliquer>Dupliquer</button></form>') % {
            'id': e(c['id'], quote=True), 'v': c['version'], 'en': 'false' if c['actif'] else 'true', 'pause': 'Mettre en pause' if c['actif'] else 'Activer',
            'modif': e(prefix + '/agents-ia?agent=' + c['id'], quote=True)}
    return ('<article class="ag121-carte r52-card%s" id="r52-%s" data-ag121-agent="%s"><div class="r52-head"><strong>%s</strong>'
            '<span class="r52-badge r52-%s">%s</span></div><p class="ax-muted">%s</p>'
            '<p class="r52-meta"><span>Prochain passage : %s</span> · <span>Dernier résultat : %s</span>%s</p>%s'
            '<div class="ag121-gestes">%s</div></article>') % (
        '' if c['actif'] else ' r52-paused', e(c['id'], quote=True), e(c['id'], quote=True), e(c['nom']), 'on' if c['actif'] else 'off',
        'Activé' if c['actif'] else 'En pause', e(c['quand']), e(c['prochain'] or '—'), e(c['dernier'] or 'aucun passage'),
        (' · <span>Durée : %s · Appels d’outils : %d</span>' % (e(c['duree']), c['appels'])) if c['duree'] else '',
        ('<ul class="ag121-res">%s</ul>' % details) if details else '', gestes)


def monter_cartes(desk, prefix, owner, role, compact, cards, strip):
    """Raccord de ``web5652.routines_block`` : cartes des agents (dernier résultat, prochain passage, pause, modifier, dupliquer)."""
    try:
        liste = cartes(desk, owner, role)
    except Exception:   # noqa: BLE001 — l'affichage d'Aujourd'hui ne dépend jamais des agents
        return
    for c in liste:
        cards.append(carte_html(c, prefix))
        if compact:
            strip.append('<li class="r99-routine%s"><span class="r99-etat">%s</span><span class="r99-nom">%s</span><span class="r99-heure">%s</span>'
                         '<a class="ax-btn ghost r99-voir" href="%s">Voir</a></li>' % (
                             '' if c['actif'] else ' r99-pause', '' if c['actif'] else '⏸', e(c['nom']), e(c['prochain'] or '—'),
                             e(prefix + '/agents-ia?agent=' + c['id'], quote=True)))


def options_dossiers(desk, owner, role, choisi=''):
    from . import membres5650
    caches = membres5650.hidden_for(desk.c['state_dir'], owner, role)
    try:
        dossiers = [m for m in load_matters(desk.c) if m['id'] not in caches]
    except Stop:
        dossiers = []
    return ''.join('<option value="%s"%s>%s</option>' % (e(m['id'], quote=True), ' selected' if m['id'] == choisi else '', e(matter_display(m))) for m in dossiers)
