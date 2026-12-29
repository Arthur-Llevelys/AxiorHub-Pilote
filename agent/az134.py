"""5.6.134 (lot AZ) : conduire un dossier de A à Z — le plan du dossier et ce qu'on a le droit d'y changer.

Un plan est une liste d'étapes ; chacune a une branche, un responsable, ses préalables, une date éventuelle avec son origine, un projet préparé et
une décision. Tout est modifiable : ajouter, déplacer, confier, mettre sans objet, attendre, suspendre, revenir au plan précédent.

- **AxiorHub prépare, l'avocat décide.** Seule une personne valide, corrige, refuse ou choisit une voie. Valider n'envoie et ne dépose rien.
- **On valide ce qu'on a vu** : la validation porte l'empreinte du projet affiché ; si le projet a changé depuis, elle est refusée.
- **Un événement ne touche que ce qui le concerne** : seules les étapes dont le contenu en dépend passent « À revoir » ; leur projet reste lisible.
- **Une alerte ne retient que ses étapes** : le reste du dossier avance.
- **Même demande, même effet** : une opération rejouée ne change rien une seconde fois ; chaque changement garde l'état d'avant.

Les fonctions sur ``plan`` sont pures ; ``changer`` les enregistre."""
from copy import deepcopy
from datetime import date
import difflib
import hashlib
import json
import re

from .common import Stop
from .file134 import maintenant, relancer_avec

NATURES = {                    # nature : (titre, producteur, passe par l'IA)
    'ouverture': ('Vérifier l’ouverture du dossier', 'controle_entree', False),
    'pieces': ('Inventorier les pièces', 'inventaire', False),
    'synthese': ('Établir la chronologie', 'chronologie', False),
    'delais': ('Contrôler les délais', 'fiche_dates', False),
    'analyse': ('Analyser le dossier', 'analyse', True),
    'strategie': ('Choisir la stratégie', 'options', False),
    'acte': ('Préparer l’acte', 'projet', True),
    'audience': ('Préparer l’audience', 'kit_audience', False),
    'suites': ('Suivre les suites', 'note_suites', False),
    'honoraires': ('Préparer les honoraires', 'prefacture', False),
    'cloture': ('Préparer la clôture', 'controle_final', False),
    'libre': ('Étape ajoutée', '', False),
}
ETATS = {'a_preparer': 'À préparer', 'en_attente': 'En attente', 'a_decider': 'À décider', 'a_revoir': 'À revoir', 'ecartee': 'Sans objet', 'terminee': 'Terminée'}
CLOS = ('ecartee', 'terminee')
PROFILS = {'impaye': 'Impayé commercial', 'contentieux': 'Contentieux', 'conseil': 'Conseil'}
ESSAYES = ('impaye',)                                   # types essayés de bout en bout : préparation automatique sur les dossiers nouveaux
MODES = {'preparation': 'Préparation automatique', 'observation': 'Observation'}
VOIES = {'justificatif': 'Demander un justificatif', 'amiable': 'Voie amiable', 'procedure': 'Procédure', 'declaration': 'Déclarer la créance'}      # la dernière : débiteur en procédure collective
SORTES = {'creance': 'Créance', 'paiement': 'Paiement reçu', 'avoir': 'Avoir'}
# Ce qu'un événement concerne : natures d'étapes dont le contenu en dépend.
CONCERNE = {
    'piece': ('pieces', 'synthese', 'delais', 'analyse', 'strategie', 'acte', 'audience'),
    'conclusions': ('pieces', 'synthese', 'delais', 'analyse', 'strategie', 'acte', 'audience'),
    'audience': ('delais', 'audience'),
    'montant': ('strategie', 'acte', 'suites', 'cloture'),
    'decision': ('delais', 'suites'),
    'facturation': ('honoraires', 'cloture'),
    'courriel': (), 'archive': (), 'autre': (),
}
MAX_ETAPES = 60
STRUCTURE = ('ajouter', 'deplacer', 'confier', 'ecarter', 'remettre', 'profil', 'renommer')       # ce que « Revenir au plan précédent » défait
MESSAGES = {
    'etape134_inconnue': 'Cette étape n’existe plus. Rechargez la page.',
    'etape134_titre': 'Donnez un nom à cette étape.',
    'etape134_ordre': 'Cet ordre est impossible : une étape passerait avant ce dont elle dépend.',
    'etape134_trop': 'Ce plan compte déjà trop d’étapes.',
    'etape134_etat': 'Cette étape a changé. Rechargez la page.',
    'plan134_absent': 'Ce dossier n’a pas encore de plan.',
    'plan134_depasse': 'Le plan a changé depuis l’affichage. Relisez-le avant de décider.',
    'plan134_suspendu': 'Ce plan est suspendu. Reprenez-le d’abord.',
    'plan134_clos': 'Ce dossier est clos. Rouvrez-le d’abord.',
    'plan134_sans_retour': 'Il n’y a pas de plan précédent à reprendre.',
    'apercu134_depasse': 'Le projet a changé depuis l’affichage. Relisez-le avant de valider.',
    'alerte134_ouverte': 'Un élément nouveau concerne cette étape. Lisez-le et marquez-le « Vu » avant de valider.',
    'prealable134_ouvert': 'Une décision attendue avant cette étape n’est pas encore prise.',
    'humain134_requis': 'Seule une personne du cabinet peut prendre cette décision.',
    'voie134_inconnue': 'Choisissez une des voies proposées.',
    'motif134_requis': 'Indiquez en quelques mots pourquoi.',
    'date134_invalide': 'Indiquez une date.',
    'montant134_invalide': 'Indiquez un montant en euros et sa source.',
    'texte134_vide': 'Le texte est vide.',
    'operation134_invalide': 'Demande illisible. Rechargez la page.',
    'operation134_differente': 'Cette demande a déjà servi à autre chose. Rechargez la page.',
}


def sha(*parties):
    return hashlib.sha256(json.dumps(parties, ensure_ascii=False, sort_keys=True, default=str).encode('utf-8', 'replace')).hexdigest()


def texte(v, maxi=300):
    return ' '.join(str(v or '').split())[:maxi]


def jour(v, vide=True):
    v = str(v or '').strip()
    if not v and vide:
        return ''
    try:
        return date.fromisoformat(v).isoformat()
    except ValueError:
        raise Stop('date134_invalide') from None


# ------------------------------------------------------------------------------------------------ plan type
def _etape(ident, nature, branche='principal', avant=(), titre='', decision=False, origine='modele'):
    t, sortie, ia = NATURES[nature]
    return {'id': ident, 'nature': nature, 'titre': titre or t, 'branche': branche, 'avant': list(avant), 'sortie': sortie, 'ia': ia, 'decision': decision,
            'responsable': '', 'etat': 'a_preparer', 'motif': '', 'attend': '', 'rappel': '', 'echeance': '', 'echeance_source': '', 'echeance_sure': False,
            'projet': None, 'valide': None, 'tour': 1, 'tenu': False, 'consigne': '', 'origine': origine, 'activite': ''}


def plan_type(profil):
    if profil not in PROFILS:
        raise Stop('profil134_inconnu')
    e = [_etape('ouverture', 'ouverture'), _etape('pieces', 'pieces', avant=['ouverture']), _etape('synthese', 'synthese', avant=['pieces']),
         _etape('delais', 'delais', avant=['pieces']), _etape('analyse', 'analyse', avant=['pieces']), _etape('strategie', 'strategie', avant=['synthese'], decision=True)]
    if profil != 'impaye':                       # impayé : les étapes suivantes naissent de la voie choisie
        e.append(_etape('acte', 'acte', avant=['strategie'], titre='Préparer l’acte' if profil == 'contentieux' else 'Préparer la consultation'))
        if profil == 'contentieux':
            e.append(_etape('audience', 'audience', avant=['acte']))
        e.append(_etape('suites', 'suites', avant=['acte']))
    suite = ['suites'] if profil != 'impaye' else ['strategie']
    e += [_etape('honoraires', 'honoraires', avant=suite), _etape('cloture', 'cloture', avant=['honoraires'])]
    return {'etapes': e, 'voies': [], 'compte': [], 'vus': {}}


def etape(plan, ident):
    e = next((x for x in plan['etapes'] if x['id'] == ident), None)
    if e is None:
        raise Stop('etape134_inconnue')
    return e


def _ordonner(plan):
    """Refuse un cycle, un préalable inconnu ou une étape placée avant ce dont elle dépend."""
    vues = set()
    for e in plan['etapes']:
        if any(a not in vues for a in e['avant']):
            raise Stop('etape134_ordre')
        vues.add(e['id'])
    if len(vues) != len(plan['etapes']):
        raise Stop('etape134_ordre')
    if len(plan['etapes']) > MAX_ETAPES:
        raise Stop('etape134_trop')


# ------------------------------------------------------------------------------------------------ gestes de structure
def ajouter(plan, titre, apres='', branche='', responsable='', echeance=''):
    titre = texte(titre, 160)
    if not titre:
        raise Stop('etape134_titre')
    n = 1 + max([int(x['id'][6:]) for x in plan['etapes'] if re.fullmatch(r'ajout-\d+', x['id'])] or [0])
    e = _etape('ajout-%d' % n, 'libre', texte(branche, 60) or 'principal', [apres] if apres else [], titre, origine='avocat')
    e['responsable'], e['echeance'] = texte(responsable, 120), jour(echeance)
    e['echeance_source'], e['echeance_sure'] = ('Saisie par l’avocat', True) if e['echeance'] else ('', False)
    rang = plan['etapes'].index(etape(plan, apres)) + 1 if apres else len(plan['etapes'])
    plan['etapes'].insert(rang, e)
    _ordonner(plan)
    return e


def deplacer(plan, ident, apres=''):
    """Place l'étape juste après une autre (ou en tête). Les préalables restent : un ordre impossible est refusé."""
    e = etape(plan, ident)
    if apres == ident:
        raise Stop('etape134_ordre')
    plan['etapes'].remove(e)
    plan['etapes'].insert(plan['etapes'].index(etape(plan, apres)) + 1 if apres else 0, e)
    _ordonner(plan)


def confier(plan, ident, responsable):
    etape(plan, ident)['responsable'] = texte(responsable, 120)


def dater(plan, ident, echeance, source='', sure=True):
    e = etape(plan, ident)
    e['echeance'] = jour(echeance)
    e['echeance_source'], e['echeance_sure'] = (texte(source, 200) or 'Saisie par l’avocat', bool(sure)) if e['echeance'] else ('', False)


def ecarter(plan, ident, motif):
    e, motif = etape(plan, ident), texte(motif)
    if len(motif) < 3:
        raise Stop('motif134_requis')
    e.update(etat='ecartee', motif=motif, attend='', rappel='')


def remettre(plan, ident):
    """« Sans objet » ou « Terminée » n'est pas définitif : l'étape revient. Son projet est encore à jour : il est à décider ; sinon il est refait."""
    e = etape(plan, ident)
    if e['etat'] not in CLOS:
        raise Stop('etape134_etat')
    a_jour = bool(e['projet']) and e['etat'] == 'terminee' and not e['motif']
    e.update(etat='a_decider' if a_jour else 'a_revoir' if e['projet'] else 'a_preparer', motif='', valide=None, tenu=False, tour=e['tour'] + int(not a_jour))


def restaurer(plan, avant):
    """Reprend la structure d'avant (ordre, branches, noms, responsables, étapes sans objet) sans perdre un travail fait depuis, ni les étapes
    nées d'une voie choisie depuis."""
    anciens, courants = {e['id'] for e in avant['etapes']}, {e['id']: e for e in plan['etapes']}
    neuf = []
    for a in avant['etapes']:
        c = courants.get(a['id'])
        if c is None:
            neuf.append(deepcopy(a))
            continue
        lies = [x for x in c['avant'] if x not in anciens and courants[x]['origine'] == 'modele']
        c = {**c, 'titre': a['titre'], 'branche': a['branche'], 'avant': list(a['avant']) + lies, 'responsable': a['responsable']}
        if (a['etat'] == 'ecartee') != (c['etat'] == 'ecartee'):
            c.update(etat=a['etat'], motif=a['motif'])
        neuf.append(c)
    for c in plan['etapes']:
        if c['id'] in anciens or (c['origine'] == 'avocat' and not c['projet']):
            continue
        if c['origine'] == 'avocat':                                    # ajoutée depuis, mais elle porte un travail : gardée, sans objet
            c = {**c, 'avant': [], 'etat': 'ecartee', 'motif': 'Retour au plan précédent'}
        rang = max([i for i, x in enumerate(neuf) if x['id'] in c['avant']] or [len(neuf) - 1]) + 1
        neuf.insert(rang, c)
    plan['etapes'] = neuf
    _ordonner(plan)


# ------------------------------------------------------------------------------------------------ préparation et décision
def pret(plan, e):
    """L'étape peut-elle être préparée ? Ses préalables ont un résultat ; un point de décision, lui, doit être tranché."""
    for a in e['avant']:
        p = etape(plan, a)
        if p['etat'] in CLOS:
            continue
        if p['decision'] or p['etat'] not in ('a_decider',):
            return False
    return True


def a_programmer(plan):
    """Étapes qu'AxiorHub peut préparer seul, dans l'ordre du plan."""
    return [e for e in plan['etapes'] if e['sortie'] and not e['tenu'] and e['etat'] in ('a_preparer', 'a_revoir') and pret(plan, e)]


def cle_travail(dossier, e):
    """Identité d'une préparation : la même étape, au même tour, n'est préparée qu'une fois."""
    return sha('job', dossier, e['id'], e['tour'], e['consigne'])


def deposer(plan, ident, projet):
    """Résultat préparé : à décider par l'avocat."""
    e = etape(plan, ident)
    if e['etat'] in CLOS:
        raise Stop('etape134_etat')
    e.update(projet=projet, etat='a_decider', motif='', valide=None, activite=maintenant())
    if projet.get('echeance') and not e['echeance_sure']:
        e.update(echeance=projet['echeance'], echeance_source=projet.get('echeance_source', ''), echeance_sure=False)


def _derives(plan, ident):
    """Étapes qui s'appuient, de proche en proche, sur celle-ci."""
    touches = {ident}
    for e in plan['etapes']:
        if touches & set(e['avant']):
            touches.add(e['id'])
    return touches - {ident}


def perimer(plan, idents, motif):
    """Ces étapes sont à reprendre ; leur projet reste lisible, une validation déjà donnée ne vaut plus. Rend celles qui changent."""
    out = []
    for e in plan['etapes']:
        if e['id'] not in idents or e['etat'] == 'ecartee':
            continue
        if e['decision'] and e['etat'] == 'terminee':      # un choix de l'avocat n'est jamais défait tout seul : il est prévenu, il décide d'y revenir
            e['motif'] = texte(motif)
            out.append(e['id'])
            continue
        if e['projet'] is None and e['etat'] != 'terminee':
            e['tour'] += 1                         # préparation peut-être en cours : elle repart avec l'élément nouveau
            out.append(e['id'])
            continue
        e.update(etat='a_revoir', motif=texte(motif), valide=None, tour=e['tour'] + 1, tenu=False)
        out.append(e['id'])
    return out


def _ouvert(plan, ident, apercu, alertes=()):
    e = etape(plan, ident)
    if e['etat'] not in ('a_decider', 'a_revoir') or not e['projet']:
        raise Stop('etape134_etat')
    if str(apercu or '') != e['projet']['empreinte']:
        raise Stop('apercu134_depasse')
    if ident in alertes:
        raise Stop('alerte134_ouverte')
    return e


def valider(plan, ident, apercu, acteur, alertes=(), voie=''):
    """Décision de l'avocat sur le projet affiché. Rien n'est envoyé, déposé ni signé."""
    e = _ouvert(plan, ident, apercu, alertes)
    if e['etat'] == 'a_revoir':
        raise Stop('apercu134_depasse')
    for a in e['avant']:
        p = etape(plan, a)
        if p['decision'] and p['etat'] not in CLOS:
            raise Stop('prealable134_ouvert')
    if e['projet'].get('voies'):
        choisir(plan, ident, voie)
    e.update(etat='terminee', motif='', valide={'empreinte': e['projet']['empreinte'], 'par': acteur, 'le': maintenant()}, activite=maintenant())


def terminer(plan, ident, acteur, motif=''):
    """Étape faite par une personne, hors d'AxiorHub (étape ajoutée, attente reçue, acte établi autrement)."""
    e = etape(plan, ident)
    if e['etat'] in CLOS or e['decision']:
        raise Stop('etape134_etat')
    e.update(etat='terminee', motif=texte(motif), attend='', rappel='', valide={'empreinte': '', 'par': acteur, 'le': maintenant()},
             activite=maintenant())


def choisir(plan, ident, voie):
    """Ouvre la branche de la voie choisie ; une seconde voie s'ajoute à la première, elle ne l'efface pas."""
    if voie not in VOIES:
        raise Stop('voie134_inconnue')
    if voie in plan['voies']:
        return
    plan['voies'].append(voie)
    n = lambda x: x + '-' + voie
    if voie == 'justificatif':
        neuves = [_etape(n('demande'), 'acte', voie, [ident], 'Préparer la demande de justificatif')]
        fin = n('demande')
    else:
        neuves = [_etape(n('acte'), 'acte', voie, [ident], {'amiable': 'Préparer la lettre amiable', 'declaration': 'Préparer la déclaration de créance'}.get(voie, 'Préparer l’assignation'))]
        if voie == 'procedure':
            neuves.append(_etape(n('audience'), 'audience', voie, [n('acte')]))
        neuves.append(_etape(n('suites'), 'suites', voie, [neuves[-1]['id']]))
        fin = neuves[-1]['id']
    depart = plan['etapes'].index(etape(plan, ident)) + 1
    h = next((x for x in plan['etapes'][depart:] if x['nature'] in ('honoraires', 'cloture')), None)
    rang = plan['etapes'].index(h) if h else len(plan['etapes'])
    plan['etapes'][rang:rang] = neuves
    if h:
        h['avant'].append(fin)
    _ordonner(plan)


def corriger(plan, ident, apercu, projet):
    """Le texte de l'avocat remplace le projet ; ce qui s'appuyait dessus est à revoir."""
    e = _ouvert(plan, ident, apercu)
    e.update(projet=projet, etat='a_decider', motif='', valide=None, activite=maintenant())
    return perimer(plan, {x for x in _derives(plan, ident) if etape(plan, x)['projet']}, 'Le texte dont dépend cette étape a été corrigé.')


def refuser(plan, ident, apercu, motif):
    e, motif = _ouvert(plan, ident, apercu), texte(motif)
    if len(motif) < 3:
        raise Stop('motif134_requis')
    e.update(etat='a_revoir', motif=motif, consigne=motif, valide=None, tour=e['tour'] + 1, tenu=True, activite=maintenant())


def redemander(plan, ident, consigne=''):
    """Geste « Préparer » : autorise une nouvelle préparation, avec la consigne de l'avocat."""
    e = etape(plan, ident)
    if e['etat'] in CLOS or not e['sortie']:
        raise Stop('etape134_etat')
    if not pret(plan, e):
        raise Stop('prealable134_ouvert')
    if e['etat'] == 'a_decider':
        e['etat'] = 'a_revoir'
    e.update(tour=e['tour'] + 1, tenu=False, attend='', rappel='', consigne=texte(consigne, 600) or e['consigne'])
    if e['etat'] == 'en_attente':
        e['etat'] = 'a_revoir' if e['projet'] else 'a_preparer'
    return e


def attendre(plan, ident, qui, rappel):
    """On attend une réponse : qui, et la date à laquelle y revenir."""
    e = etape(plan, ident)
    if e['etat'] in CLOS:
        raise Stop('etape134_etat')
    qui = texte(qui, 120)
    if not qui:
        raise Stop('motif134_requis')
    e.update(etat='en_attente', attend=qui, rappel=jour(rappel, vide=False), tenu=True)


def reporter(plan, ident, rappel):
    etape(plan, ident)['rappel'] = jour(rappel, vide=False)


# ------------------------------------------------------------------------------------------------ compte de la créance
def montant(v):
    """« 12 000,50 » → centimes."""
    t = re.sub(r'[\s\u00a0\u202f€]', '', str(v or '')).replace(',', '.')
    if not re.fullmatch(r'\d{1,10}(\.\d{1,2})?', t):
        raise Stop('montant134_invalide')
    entier, _, dec = t.partition('.')
    c = int(entier) * 100 + int((dec + '00')[:2])
    if not c:
        raise Stop('montant134_invalide')
    return c


def noter_montant(plan, sorte, centimes, le, source, reference='', confirme=False):
    """Une même opération vue dans deux pièces ne compte qu'une fois : même sorte, même somme, même date, références non contraires.
    Rend (ligne, le solde change-t-il)."""
    if sorte not in SORTES or not isinstance(centimes, int) or centimes <= 0 or not texte(source):
        raise Stop('montant134_invalide')
    le, reference, source = jour(le, vide=False), re.sub(r'\W+', '', str(reference or '')).upper()[:60], texte(source, 300)
    for x in plan['compte']:
        if x['sorte'] == sorte and x['centimes'] == centimes and x['le'] == le and (not reference or not x['reference'] or x['reference'] == reference):
            if source not in x['sources']:
                x['sources'].append(source)
            x['reference'] = x['reference'] or reference
            change = bool(confirme and not x['confirme'])
            x['confirme'] = x['confirme'] or bool(confirme)
            return x, change
    x = {'id': sha(sorte, centimes, le, reference, len(plan['compte']))[:16], 'sorte': sorte, 'centimes': centimes, 'le': le, 'reference': reference,
         'sources': [source], 'confirme': bool(confirme), 'ecarte': False}
    plan['compte'].append(x)
    return x, bool(confirme)


def decider_montant(plan, ident, garder):
    x = next((x for x in plan['compte'] if x['id'] == ident), None)
    if not x:
        raise Stop('montant134_invalide')
    x['confirme'], x['ecarte'] = bool(garder), not garder


def solde(plan):
    """{'solde', 'a_confirmer', 'connu'} en centimes ; ``solde`` ne compte que les sommes confirmées par une personne."""
    def somme(filtre):
        return sum(x['centimes'] * (1 if x['sorte'] == 'creance' else -1) for x in plan['compte'] if not x['ecarte'] and filtre(x))
    return {'solde': somme(lambda x: x['confirme']), 'a_confirmer': somme(lambda x: True), 'connu': any(x['sorte'] == 'creance' and x['confirme'] for x in plan['compte'])}


def solde_dit(s):
    """Un solde négatif n'est jamais présenté comme un résultat : le plus souvent, une facture manque au compte."""
    if s['solde'] < 0:
        return 'Compte à compléter : les paiements confirmés dépassent les factures lues de %s. Une facture manque, ou un paiement est en trop.' % euros(-s['solde'])
    return 'Solde confirmé : %s' % euros(s['solde'])


def euros(c):
    signe, c = ('-' if c < 0 else ''), abs(int(c))
    return '%s%s,%02d €' % (signe, format(c // 100, ',').replace(',', '\u202f'), c % 100)


# ------------------------------------------------------------------------------------------------ lecture
def fusionner(genere, avocat, neuf):
    """Nouveau projet après une correction : un paragraphe écrit ou modifié par l'avocat est gardé mot pour mot ; ailleurs, le nouveau texte.
    Rend (texte, paragraphes gardés alors que le nouveau projet les changeait aussi)."""
    base, mien, autre = ([p for p in str(t or '').split('\n') if p.strip()] for t in (genere, avocat, neuf))
    if mien == base:
        return str(neuf or ''), []
    garde = {}                          # rang dans la base → ce que l'avocat en a fait
    inserts = {}
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, base, mien, autojunk=False).get_opcodes():
        if op == 'insert':
            inserts[i1] = mien[j1:j2]
        elif op != 'equal':
            garde[i1] = (i2, mien[j1:j2])
    touches = {i for i, (fin, _) in garde.items() for i in range(i, fin)}
    out, conflits, poses = [], [], set()
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, base, autre, autojunk=False).get_opcodes():
        if op == 'insert':
            out += autre[j1:j2]
        change = op in ('replace', 'delete')
        libres = change and not any(i in touches for i in range(i1, i2))
        for i in range(i1, i2):
            if i in inserts and i not in poses:
                out += inserts[i]
                poses.add(i)
            if i in garde:
                out += garde[i][1]
                if change:
                    conflits += garde[i][1]
            elif i not in touches and not change:
                out.append(base[i])
        if libres:
            out += autre[j1:j2]
        elif op == 'replace':           # l'avocat a repris une partie de ce bloc : le nouveau texte est ajouté derrière, à lui de choisir
            out += [p for p in autre[j1:j2] if p not in out]
    for i in sorted(set(inserts) - poses):
        out += inserts[i]
    return '\n'.join(out), conflits


def solde_eteint(plan):
    s = solde(plan)
    return s['connu'] and s['solde'] <= 0


def etats(plan, travaux=None):
    """État montré de chaque étape, travail en cours et échec compris."""
    out = {}
    for e in plan['etapes']:
        t = (travaux or {}).get(e['id']) or {}
        if e['etat'] in ('a_preparer', 'a_revoir') and t.get('etat') == 'en_cours':
            out[e['id']] = ('en_cours', 'En cours', '')
        elif e['etat'] in ('a_preparer', 'a_revoir') and t.get('etat') == 'attente':
            out[e['id']] = ('en_file', 'Programmée', t.get('motif') or e['motif'])
        elif e['etat'] in ('a_preparer', 'a_revoir') and t.get('etat') == 'echec':
            out[e['id']] = ('echec', 'Non préparée', t.get('motif') or '')
        else:
            out[e['id']] = (e['etat'], ETATS[e['etat']], e['motif'])
    return out


def ligne(plan, travaux=None, alertes=(), aujourdhui=None):
    """Une ligne pour tout le dossier : étape, prochaine action, qui agit, date limite, nombre de branches ouvertes. L'ordre : urgences et dates
    dépassées, puis dates incertaines et blocages, puis projets à décider, puis le reste."""
    aujourdhui = (aujourdhui or date.today()).isoformat()
    vus, choix_ = etats(plan, travaux), []
    ouvertes = [e for e in plan['etapes'] if e['etat'] not in CLOS]
    for rang, e in enumerate(ouvertes):
        code, _, motif = vus[e['id']]
        if e['rappel'] and e['rappel'] > aujourdhui and not (e['echeance'] and e['echeance'] <= aujourdhui) and e['id'] not in alertes:
            poids, action, qui = 6, 'Revenir sur cette étape', e['attend'] or e['responsable'] or 'Avocat'
        elif e['id'] in alertes:
            poids, action, qui = 0, 'Lire l’élément nouveau', e['responsable'] or 'Avocat'
        elif e['echeance'] and e['echeance'] < aujourdhui:
            poids, action, qui = 0, 'Date dépassée : vérifier', e['responsable'] or 'Avocat'
        elif code == 'echec':
            poids, action, qui = 1, 'Relancer ou faire autrement', e['responsable'] or 'Avocat'
        elif e['etat'] == 'en_attente':
            poids, action, qui = 1, 'Relancer la personne attendue', e['responsable'] or 'Avocat'
        elif code == 'a_decider':
            poids, action, qui = 2, 'Choisir la voie' if e['decision'] else 'Relire et décider', e['responsable'] or 'Avocat'
        elif code in ('en_cours', 'en_file'):
            poids, action, qui = 4, 'Préparation en cours' if code == 'en_cours' else 'Préparation programmée', 'AxiorHub'
        elif pret(plan, e):
            poids, action, qui = 3, 'Préparer cette étape' if e['sortie'] else 'Faire cette étape', e['responsable'] or 'Avocat'
        else:
            continue
        choix_.append((poids, e['echeance'] or '9999', rang, {'etape': e['id'], 'titre': e['titre'], 'action': action, 'qui': qui, 'motif': motif, 'echeance': e['echeance'],
                                                              'echeance_sure': e['echeance_sure'], 'etat': vus[e['id']][1]}))
    choix_.sort(key=lambda x: x[:3])
    base = {'etape': '', 'titre': '', 'action': '', 'qui': '', 'motif': '', 'echeance': '', 'echeance_sure': False, 'etat': ''}
    dates = sorted(e['echeance'] for e in ouvertes if e['echeance'])
    return {**(choix_[0][3] if choix_ else base), 'poids': choix_[0][0] if choix_ else 9, 'date_limite': dates[0] if dates else '',
            'branches': len({e['branche'] for e in ouvertes}), 'faites': len(plan['etapes']) - len(ouvertes), 'total': len(plan['etapes'])}


# ------------------------------------------------------------------------------------------------ enregistrement
def lire(b, dossier, verrou=False):
    r = b.un('SELECT * FROM az134_plan WHERE cabinet=? AND dossier=?' + (' FOR UPDATE' if verrou and b.pg else ''), b.cabinet, dossier)
    if r:
        r['plan'] = json.loads(r.pop('contenu'))
    return r


def ouvrir_plan(b, dossier, profil, mode, acteur, operation, activer=()):
    """Crée le plan, une seule fois ; déjà là, il est rendu tel quel. S'emploie dans une transaction ouverte."""
    b.verrou('plan|' + dossier)
    r = lire(b, dossier, True)
    if r:
        return r, False
    if mode not in MODES:
        raise Stop('mode134_inconnu')
    contenu, t = json.dumps(plan_type(profil), ensure_ascii=False), maintenant()
    b.x("INSERT INTO az134_plan(cabinet,dossier,revision,profil,mode,etat,contenu,cree,modifie) VALUES(?,?,1,?,?,'actif',?,?,?)", b.cabinet, dossier, profil, mode, contenu, t, t)
    b.x('INSERT INTO az134_trace(cabinet,dossier,revision,operation,empreinte,acteur,action,motif,contenu,le) VALUES(?,?,1,?,?,?,?,?,?,?)', b.cabinet, dossier, operation,
        sha('ouvrir', profil, mode), acteur, 'ouvrir', '', '', t)
    return lire(b, dossier, True), True


def changer(b, dossier, operation, acteur, action, fonction, revision=None, demande=None, motif='', clos=False):
    """Applique ``fonction(ligne)`` au plan, dans une transaction DÉJÀ ouverte. ``ligne`` porte 'plan', 'mode', 'etat', 'profil', modifiables.
    Rend {'revision', 'deja', 'retour'}. Même opération, même demande : rien ne change une seconde fois."""
    b.verrou('plan|' + dossier)
    r = lire(b, dossier, True)
    if not r:
        raise Stop('plan134_absent')
    signature = sha(action, demande)
    vieux = b.un('SELECT revision,empreinte FROM az134_trace WHERE cabinet=? AND dossier=? AND operation=?', b.cabinet, dossier, operation)
    if vieux:
        if vieux['empreinte'] != signature:
            raise Stop('operation134_differente')
        return {'revision': r['revision'], 'deja': True, 'retour': None}
    if revision is not None and int(revision) != r['revision']:
        raise Stop('plan134_depasse')
    if r['etat'] == 'clos' and not clos:
        raise Stop('plan134_clos')
    avant = json.dumps(r['plan'], ensure_ascii=False)
    retour, t = fonction(r), maintenant()
    apres = json.dumps(r['plan'], ensure_ascii=False)
    b.x('UPDATE az134_plan SET revision=?,profil=?,mode=?,etat=?,contenu=?,modifie=? WHERE cabinet=? AND dossier=? AND revision=?', r['revision'] + 1, r['profil'], r['mode'],
        r['etat'], apres, t, b.cabinet, dossier, r['revision'])
    b.x('INSERT INTO az134_trace(cabinet,dossier,revision,operation,empreinte,acteur,action,motif,contenu,le) VALUES(?,?,?,?,?,?,?,?,?,?)', b.cabinet, dossier, r['revision'] + 1,
        operation, signature, acteur, action, texte(motif), avant, t)
    return {'revision': r['revision'] + 1, 'deja': False, 'retour': retour}


def precedent(b, dossier):
    """Plan d'avant le dernier changement de structure pas encore défait, ou None."""
    defaits = 0
    for r in b.tous("SELECT action,contenu FROM az134_trace WHERE cabinet=? AND dossier=? ORDER BY revision DESC LIMIT 400", b.cabinet, dossier):
        if r['action'] == 'revenir':
            defaits += 1
        elif r['action'] in STRUCTURE:
            if not defaits:
                return json.loads(r['contenu'])
            defaits -= 1
    return None


def signaler(b, dossier, ident, genre, titre, survenu, objet='', version=0, gravite='info'):
    """Événement reçu, dans une transaction ouverte. Une seule fois par identifiant ; une version plus ancienne que celle déjà vue est gardée sans
    effet ; un dossier clos n'est jamais rouvert tout seul. Rend 'deja', 'ancien', 'clos', 'sans_plan' ou 'pris'."""
    if b.un('SELECT 1 AS v FROM az134_signal WHERE cabinet=? AND id=?', b.cabinet, ident):
        return 'deja'
    b.verrou('plan|' + dossier)
    r, issue, touches = lire(b, dossier, True), 'pris', []
    if not r:
        issue = 'sans_plan'
    elif r['etat'] == 'clos':
        issue = 'clos'
    elif objet and int(r['plan']['vus'].get(objet, -1)) > int(version):
        issue = 'ancien'
    if issue == 'pris':
        natures = CONCERNE.get(genre, ())
        concernees = {e['id'] for e in r['plan']['etapes'] if e['nature'] in natures and e['etat'] != 'ecartee'}

        def effet(x):
            if objet:
                x['plan']['vus'][objet] = int(version)
            return perimer(x['plan'], concernees, titre) if concernees else []
        touches = changer(b, dossier, 'signal-' + ident[:60], 'axiorhub', 'evenement', effet, demande=ident, motif=titre)['retour'] or []
        plan = lire(b, dossier)['plan']
        for e in touches:
            relancer_avec(b, dossier, e, cle_travail(dossier, etape(plan, e)), etape(plan, e)['tour'])
        touches = [e for e in touches if etape(plan, e)['projet']]     # alerte : seulement là où l'avocat avait déjà un résultat sous les yeux
    etat = {'pris': 'ouvert' if touches or gravite == 'urgent' or genre == 'courriel' else 'vu', 'clos': 'ouvert'}.get(issue, 'vu')
    b.x("INSERT INTO az134_signal(cabinet,id,dossier,genre,etapes,objet,version,titre,gravite,etat,survenu,recu,vu_par,vu_le) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,'','')", b.cabinet, ident,
        dossier, genre, json.dumps(touches), texte(objet, 400), int(version), texte(titre), 'apres_cloture' if issue == 'clos' else gravite, etat, survenu, maintenant())
    return issue


def signaux(b, dossier, ouverts=True):
    out = b.tous('SELECT id,genre,etapes,titre,gravite,etat,survenu,recu FROM az134_signal WHERE cabinet=? AND dossier=?' + (" AND etat='ouvert'" if ouverts else '') +
                 ' ORDER BY recu DESC,id LIMIT 200', b.cabinet, dossier)
    for s in out:
        s['etapes'] = json.loads(s['etapes'])
    return out


def alertes(liste):
    """Étapes retenues par un élément nouveau pas encore lu."""
    return {e for s in liste for e in s['etapes']}


def vu(b, dossier, ident, acteur):
    n = b.x("UPDATE az134_signal SET etat='vu',vu_par=?,vu_le=? WHERE cabinet=? AND dossier=? AND id=? AND etat='ouvert'", acteur, maintenant(), b.cabinet, dossier, ident).rowcount
    return bool(n)
