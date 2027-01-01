"""5.6.135 — ALJE, les réflexes juridiques du cabinet : ce qu'un avocat vérifie avant d'écrire, et que l'IA oublie.

1. ``declenches`` : le programme repère, par les mots du dossier, les réflexes possibles (``data/reflexes135.json``). 2. Leurs articles sont lus dans la copie officielle.
3. ``qualifier`` : l'IA dit pour chacun si ses conditions sont réunies, avec un extrait que le programme retrouve dans les pièces, sinon rien n'est tenu pour établi.
4. ``pour_rediger`` : la conduite est imposée au projet. 5. ``controler`` : la règle est cherchée dans le projet fini ; absente ou contredite, elle est corrigée une fois, puis
signalée, et l'acte est suspendu si la faute ferait perdre un droit. Fonctions pures : l'IA arrive par ``appeler(systeme, utilisateur, schema)``."""
from contextvars import ContextVar
import json
import os
import re
from pathlib import Path

from .client135 import DOUTE as DOUTE_CLIENT, TITRE as CLIENT
from .fiabilite135 import _plat, normative

NIVEAUX = ('critique', 'majeur', 'a_verifier', 'mineur')
MAX = 12                 # réflexes vérifiés pour un travail ; au-delà l'IA les survole
LARGE = 36               # réflexes repérés par les mots du dossier, avant le tri
AUTRES_MAX = 3
# Familles de risques à passer en revue, d'après le cahier « Garde juridique » de l'avocat : des questions à se poser, pas des règles de droit. '' : toujours ; sinon les travaux concernés.
RISQUES = (
    ('', 'Qui est le client, le demandeur, le défendeur, et qui a qualité pour agir ou pour signer ?'),
    ('', 'L’acte suppose-t-il un mandat, une renonciation ou une décision du client que rien n’établit ?'),
    ('', 'L’acte peut-il nuire au client : aveu, reconnaissance de dette, renonciation, engagement que rien n’impose ?'),
    ('', 'Quels faits décisifs manquent, se contredisent ou ne sont que des affirmations d’une partie ?'),
    ('', 'Un délai, une prescription ou une forclusion court-il ? De quel événement prouvé part-il ?'),
    ('', 'Chaque somme est-elle justifiée par une pièce, déduction faite des avoirs et des paiements ?'),
    ('mise_en_demeure assignation conclusions relecture_contrat redaction_contrat consultation', 'Chaque partie est-elle consommateur, professionnel, commerçant ou salarié ? Le régime en dépend.'),
    ('assignation conclusions consultation mise_en_demeure', 'Quelle juridiction, quel lieu, quel juge, avec quelle démarche préalable obligatoire ?'),
    ('assignation conclusions mise_en_demeure consultation protocole', 'Une procédure collective empêche-t-elle l’action ou le paiement demandé ?'),
    ('mise_en_demeure relecture_contrat redaction_contrat consultation conclusions', 'La résiliation ou la résolution envisagée respecte-t-elle la clause, la mise en demeure et la gravité exigées ?'),
    ('protocole correspondance mise_en_demeure relecture_contrat', 'L’écrit laisse-t-il deviner une limite de négociation, ou accorde-t-il une concession sans accord établi ?'),
    ('creation_societe approbation_comptes redaction_contrat protocole', 'Pouvoirs, autorisations, majorités, formalités et publicité sont-ils réunis ?'),
    ('correspondance conclusions assignation', 'Une lettre entre avocats est-elle citée ou produite alors qu’elle est confidentielle ?'),
)
ESSAI = 'AXIORHUB_ALJE_ESSAI'     # « 1 » : les mesures emploient aussi les réflexes qu'aucun avocat n'a encore validés
MAINTENUES = ContextVar('alje135_maintenues', default=frozenset())      # règles qu'un avocat a décidé d'écarter, motif écrit (``maintien135``) ; l'écrire dans la demande ne suffit pas
CONFIRME = re.compile(r"\bje confirme\b")                             # l'avocat accepte le projet conforme à la règle


def _charger():
    try:
        return json.loads((Path(__file__).parent / 'data' / 'reflexes135.json').read_text(encoding='utf-8'))['reflexes']
    except (OSError, ValueError, KeyError):
        return []


REFLEXES = _charger()


def actifs():
    """Un réflexe ne sert qu'une fois validé par un avocat : ``valide`` porte son nom et la date. Sans validation, le logiciel travaille comme s'il n'existait pas."""
    return REFLEXES if os.environ.get(ESSAI) == '1' else [r for r in REFLEXES if r.get('valide')]


def norme(texte):
    """Le texte tel que les motifs le lisent : minuscules, sans accent, une espace à la place des apostrophes."""
    return ' '.join(re.sub(r"['’]", ' ', _plat(re.sub(r"['’]", ' ', str(texte or '')))).split())


def vaut(r, demande, tout):
    return ((not r.get('demande') or re.search(r['demande'], demande)) and all(re.search(x, tout) for x in r['si'])
            and not (r.get('sauf') and re.search(r['sauf'], tout)))


def declenches(question, pieces, travail='', reflexes=None, limite=MAX):
    """Réflexes à vérifier dans ce dossier, les plus graves d'abord ; celui que la demande heurte passe en tête."""
    q = norme(question)
    tout = q + ' \n ' + norme(' \n '.join('%s \n %s' % (p.get('titre') or '', p.get('texte') or '') for p in pieces))
    out = []
    for n, r in enumerate(actifs() if reflexes is None else reflexes):
        if r.get('travaux') and travail not in r['travaux'] or not vaut(r, q, tout):
            continue
        heurte = bool(r.get('contredit') and re.search(r['contredit'], q))
        propre = bool(r.get('demande')) + bool(r.get('travaux')) + len(r['si']) / 4      # un réflexe qui exige davantage d'indices parle davantage de ce dossier
        out.append((not heurte, NIVEAUX.index(r['niveau']), -propre, n, r))
    return [x[-1] for x in sorted(out, key=lambda x: x[:4])][:limite]


SCHEMA_TRI = {'type': 'object', 'required': ['numeros'], 'properties': {'numeros': {'type': 'array', 'maxItems': MAX, 'items': {'type': 'integer'}}}}


def invite_tri(cadre, reflexes):
    liste = '\n'.join('%d. %s [%s] — si : %s' % (n, r['titre'], r['niveau'], ' ; '.join(r['conditions'])) for n, r in enumerate(reflexes, 1))
    return ('%s\n\nTRI AVANT RÉDACTION. N’écris pas le document demandé. Voici des points de droit repérés par mots-clés ; beaucoup ne concernent pas ce dossier.\n%s\n\n'
            'Rends dans « numeros » les %d points au plus dont les conditions peuvent être réunies ici, le plus dangereux à oublier d’abord. Un point critique qui reste possible est gardé ; '
            'un point dont une condition manque clairement est laissé.' % (cadre, liste, MAX))


def trier(reponse, reflexes, question=''):
    """Les réflexes gardés par l'IA, dans son ordre ; celui que la demande heurte, ou dont elle dit déjà tous les indices, n'est jamais écarté. Réponse illisible : l'ordre du programme."""
    q = norme(question)
    gardes = [r for r in reflexes if r.get('contredit') and re.search(r['contredit'], q)] + [r for r in reflexes if r['niveau'] == 'critique' and all(re.search(x, q) for x in r['si'])][:MAX // 2]
    choisis = [reflexes[n - 1] for n in reponse.get('numeros') or [] if isinstance(n, int) and not isinstance(n, bool) and 1 <= n <= len(reflexes)]
    out = []
    for r in gardes + (choisis or list(reflexes)):
        if all(r['id'] != x['id'] for x in out):
            out.append(r)
    return out[:MAX]


def articles(reflexes):
    """[(code, numéro)] à lire : le texte décisif de chacun, puis les autres."""
    return list(dict.fromkeys([tuple(r['articles'][0]) for r in reflexes] + [tuple(a) for r in reflexes for a in r['articles'][1:]]))


def _nom(a):
    return 'article %s du %s' % (a[1], a[0]) if a[0].startswith('Code') or a[0] == 'RGPD' else 'article %s, %s' % (a[1], a[0])


def _lu(reflexe, textes):
    code, num = reflexe['articles'][0]
    cle = re.sub(r'[^a-z0-9]', '', norme(num))
    return next((d for d in textes or () if re.search(r'(?<![a-z0-9])%s(?![a-z0-9-])' % re.escape(cle), re.sub(r'(?<=[lrda])[. ]+(?=\d)', '', norme(d.get('reference') or d.get('titre'))).replace('-', '')) and norme(code)[:12] in
               norme('%s %s' % (d.get('reference') or '', d.get('titre') or ''))), None)


def lus(reflexe, textes):
    """L'article décisif a-t-il été lu pour ce travail ? Sans lui, rien n'est tenu pour établi."""
    return _lu(reflexe, textes) is not None


def change(reflexe, textes):
    """Le texte lu n'est plus celui sur lequel le réflexe a été écrit : loi modifiée depuis, ou version plus ancienne applicable au dossier. Le réflexe ne conclut plus."""
    lu = re.search(r'LEGIARTI\d+', str((_lu(reflexe, textes) or {}).get('url') or ''))
    relues = reflexe.get('version') or ()      # une seule version, ou toutes celles que l'avocat a relues
    return bool(lu and relues and lu[0] not in ([relues] if isinstance(relues, str) else relues))


# ------------------------------------------------------------------------------------------------ avant la rédaction
SCHEMA = {'type': 'object', 'required': ['ecartes', 'reflexes', 'autres'], 'properties': {
    'ecartes': {'type': 'array', 'items': {'type': 'object', 'required': ['numero', 'manque'], 'properties': {'numero': {'type': 'integer'}, 'manque': {'type': 'string'}}}},
    'reflexes': {'type': 'array', 'items': {'type': 'object', 'required': ['numero', 'etat', 'extrait', 'application', 'demande_contraire', 'a_confirmer'], 'properties': {
        'numero': {'type': 'integer'}, 'etat': {'type': 'string', 'enum': ['reuni', 'incertain']}, 'extrait': {'type': 'string'}, 'application': {'type': 'string'},
        'demande_contraire': {'type': 'string'}, 'a_confirmer': {'type': 'string'}}}},
    'autres': {'type': 'array', 'maxItems': AUTRES_MAX, 'items': {'type': 'object', 'required': ['probleme', 'extrait', 'a_faire'], 'properties': {
        'probleme': {'type': 'string'}, 'extrait': {'type': 'string'}, 'a_faire': {'type': 'string'}}}}}}


def risques(travail=''):
    return [q for travaux, q in RISQUES if not travaux or not travail or travail in travaux.split()]


def invite(cadre, reflexes, jour='', travail=''):
    points = []
    for n, r in enumerate(reflexes, 1):
        points.append('%d. %s\n   Règle (%s) : %s\n   Conditions, toutes nécessaires : %s\n   Ne vaut pas : %s%s' % (
            n, r['titre'], _nom(r['articles'][0]), r['regle'], ' ; '.join(r['conditions']), ' ; '.join(r['exceptions']) or 'aucune exception connue',
            '\n   À établir par une pièce : ' + ' ; '.join(r['verifier']) if r.get('verifier') else ''))
    return ('%s\n\nTRAVAIL AVANT RÉDACTION%s. N’écris pas le document demandé. Vérifie seulement si chacun de ces points concerne ce dossier.\n\n%s\n\n'
            '« ecartes » : les points auxquels il manque clairement une condition ; « manque » : cette condition absente du dossier, en huit mots au plus. Un point dont toutes les conditions peuvent être réunies n’est jamais écarté, '
            'même si la demande n’en parle pas ou si le document paraît simple.\n'
            '« reflexes » : seulement les autres numéros, avec :\n- « etat » : « reuni » si les pièces établissent toutes les conditions et aucune exception ; « incertain » si les pièces ne permettent pas de le dire.\n'
            '- « extrait » : les mots exacts d’une pièce ou de la demande qui le montrent, recopiés sans rien changer, quinze mots au plus.\n'
            '- « application » : une seule phrase, trente mots au plus, qui applique la règle aux faits avec les dates, personnes et montants du dossier.\n'
            '- « demande_contraire » : seulement si exécuter la demande de l’avocat violerait cette règle, les mots exacts de sa demande qui la violent ; sinon vide. Une demande simplement incomplète ne viole rien.\n'
            '- « a_confirmer » : ce qu’aucune pièce n’établit parmi « À établir par une pièce », en quinze mots au plus ; vide si tout est établi ou s’il n’y a rien à établir.\n'
            '« autres » : passe d’abord en revue ces questions :\n%s\nPuis relève %d problèmes au plus que la liste numérotée oublie et qui feraient commettre une faute grave : demande impossible ou dangereuse, délai qui expire, '
            'pièces qui se contredisent, chiffre faux dans une pièce, instruction du client à ne pas suivre. Dis seulement le fait qui pose problème, sans énoncer aucune règle de droit. Ne répète aucun point de la liste. Rien si tu n’en vois pas.' % (cadre, ' (nous sommes le %s)' % jour if jour else '', '\n'.join(points) or '(aucun point préparé)', '\n'.join('- ' + q for q in risques(travail)), AUTRES_MAX))


def _court(texte, n=600):
    texte = ' '.join(str(texte or '').split())
    return texte if len(texte) <= n else texte[:n].rsplit(' ', 1)[0] + '…'


def _mots(texte):
    return set(re.findall(r'\w{3,}', norme(texte)))


def qualifier(reponse, reflexes, textes, fondee, demande=''):
    """[point] : ce que l'IA a répondu, ramené à ce que le programme peut vérifier. Une réponse absente laisse le point « incertain » : un oubli n'écarte rien."""
    dits, out, demande = {}, [], norme(demande)
    for x in reponse.get('reflexes') or []:
        if isinstance(x, dict) and isinstance(x.get('numero'), int):
            dits.setdefault(x['numero'], x)
    for x in reponse.get('ecartes') or []:
        n, manque = (x.get('numero'), _court(x.get('manque'), 120).strip(' .')) if isinstance(x, dict) else (None, '')
        if isinstance(n, int) and len(manque) > 2:      # écarter sans dire ce qui manque n'écarte rien ; écarté et décrit à la fois : la description l'emporte
            dits.setdefault(n, {'etat': 'ecarte', 'manque': manque})
    for n, r in enumerate(reflexes, 1):
        x = dits.get(n) or {}
        etat = x.get('etat') if x.get('etat') in ('reuni', 'ecarte', 'incertain') else 'incertain'
        if etat == 'ecarte':
            if r['niveau'] == 'critique' and x.get('manque'):      # l'avocat voit quelle règle grave a été écartée, et pourquoi
                out.append({'id': r['id'], 'reflexe': r, 'etat': 'ecarte', 'manque': x['manque'], 'extrait': '', 'application': '', 'demande_contraire': False, 'a_confirmer': '', 'applique': None})
            continue
        extrait = _court(x.get('extrait'), 260)
        extrait = extrait if fondee(extrait) else next((m for m in sorted((m.strip(' .«»"') for m in re.split(r'…|\.\.\.|\[|\]| ; | / ', extrait)), key=len, reverse=True) if len(m.split()) >= 4 and fondee(m)), extrait)      # deux passages recopiés bout à bout : chacun se lit
        neuf = change(r, textes)
        if etat == 'reuni' and (neuf or not (lus(r, textes) and fondee(extrait))):
            etat = 'incertain'
        heurte = norme(x.get('demande_contraire') if isinstance(x.get('demande_contraire'), str) else '').strip(' .«»"')
        out.append({'id': r['id'], 'reflexe': r, 'etat': etat, 'extrait': extrait if fondee(extrait) else '', 'application': _court(x.get('application'), 500),
                    'demande_contraire': etat == 'reuni' and len(heurte.split()) >= 2 and heurte in demande, 'a_confirmer': _court(x.get('a_confirmer'), 160) if r.get('verifier') else '', 'texte_change': neuf,
                    'applique': None})
    from .actes135 import heures_fausses
    for x in (reponse.get('autres') or [])[:AUTRES_MAX]:
        if isinstance(x, dict) and heures_fausses(str(x.get('probleme') or '').rstrip(' .') + ', ' + str(x.get('extrait') or '')):
            continue      # le problème repose sur un écart d'heures mal compté
        if isinstance(x, dict) and x.get('probleme') and fondee(x.get('extrait')) and not normative(_court(x['probleme'], 400)):      # une règle que personne n'a lue ne passe pas par cette porte
            mots = _mots(x['extrait'])
            if any(len(mots & _mots(p['extrait'])) >= .8 * min(len(mots), len(_mots(p['extrait'])) or 1) for p in out if p['extrait']):
                continue      # le même passage a déjà son point
            out.append({'id': '', 'reflexe': None, 'etat': 'signale', 'extrait': _court(x['extrait'], 260), 'application': _court(x['probleme'], 400), 'a_faire': '' if normative(_court(x.get('a_faire'), 300)) else _court(x.get('a_faire'), 300),
                        'demande_contraire': False, 'applique': None})
    return out


def reserver(points, tout):
    """Une réserve que l'avocat a posée en validant la fiche : le programme la rappelle dès que le dossier entre dans son cas. Quand le raisonnement repose sur elle (``porte``), le point ne conclut plus ; les autres branches restent."""
    tout = norme(tout)
    for p in points:
        if p['etat'] not in ('reuni', 'incertain') or not p['reflexe']:
            continue
        vues = []
        for x in p['reflexe'].get('reserves') or ():
            if all(re.search(m, tout) for m in x['si']):
                vues.append(x)
                if x.get('seule'):
                    break
        if vues:
            p['reserves'] = vues
            if any(not x.get('porte') or re.search(x['porte'], norme(p['application'])) for x in vues):
                p.update(etat='incertain', demande_contraire=False, reservee=True)
    return points


def tranche(points, motif):
    """Une règle réunie, lue et appliquée porte-t-elle déjà sur ce sujet ? Une alerte générale qui la contredit se tait alors."""
    return any(p['etat'] == 'reuni' and p['applique'] is not False and re.search(motif, norme(p['reflexe']['titre'] + ' ' + p['reflexe']['regle'])) for p in points)


def pour_rediger(points, question=''):
    """Ajouté à la demande de rédaction. Le projet suit la règle, pas l'instruction qui la viole ; l'alerte, elle, va à l'avocat et jamais dans l'acte."""
    lignes, maintenues = [], MAINTENUES.get()
    for p in points:
        r = p['reflexe']
        lignes += ['- %s\n  %s %s' % (r['titre'], x['texte'], x.get('ecrire') or 'N’affirme rien sur ce point et ne choisis pas à la place de l’avocat ; si le document en dépend, laisse-le entre crochets.') for x in p.get('reserves') or ()]
        if p.get('reservee'):
            continue
        if p['id'] and p['id'] in maintenues:
            lignes.append('- %s\n  L’avocat connaît cette règle et maintient sa demande : suis la demande, sans affirmer que la règle ne s’applique pas.' % r['titre'])
        elif p['etat'] == 'reuni':
            lignes.append('- %s\n  Règle : %s%s.%s\n  À faire : %s%s' % (
                r['titre'], r['regle'], ' (%s)' % ' ; '.join(_nom(a) for a in r['articles'][:2]) if r['articles'] else '', '\n  Dans ce dossier : %s' % p['application'] if p['application'] else '', r['conduite'],
                ('\n  Pas encore établi, à ne pas affirmer : %s' % p['a_confirmer'] if p.get('a_confirmer') else '')
                + ('\n  La demande se heurte à cette règle : écris le document conforme à la règle, pas à la demande.' if p['demande_contraire'] else '')))
        elif p['etat'] == 'incertain' and r['articles'] and r['niveau'] in ('critique', 'majeur'):
            lignes.append('- %s\n  Règle : %s (%s).\n  Une condition n’est pas établie : n’affirme pas qu’elle l’est. Si le document oblige à choisir (juridiction, délai, montant, demande), retiens le choix prudent que cette règle appelle, et laisse entre crochets seulement ce qui manque.' % (r['titre'], r['regle'], _nom(r['articles'][0])))
        elif p['etat'] == 'signale':      # le fait seul : la conduite que l'IA imagine n'a été lue dans aucun texte ; l'avocat la voit, le rédacteur non
            lignes.append('- %s' % p['application'])
    if not lignes:
        return ''
    return ('\n\nPOINTS VÉRIFIÉS AVANT RÉDACTION. Ils l’emportent sur la trame et sur la demande.\n%s\nN’écris pas ces points comme une liste ni comme une mise en garde dans le document : applique-les en silence. '
            'La date de prescription d’une créance, un risque, une hésitation ou la raison de ton choix ne se met jamais dans un acte, une lettre ou une déclaration. '
            'Dans un écrit destiné à l’adversaire ou à un juge, ne révèle jamais un délai qui nous menace ni une faiblesse de notre client.' % '\n'.join(lignes))


# ------------------------------------------------------------------------------------------------ après la rédaction
SCHEMA_CONTROLE = {'type': 'object', 'required': ['points'], 'properties': {'points': {'type': 'array', 'items': {
    'type': 'object', 'required': ['numero', 'etat', 'passage', 'correction'], 'properties': {
        'numero': {'type': 'integer'}, 'etat': {'type': 'string', 'enum': ['appliquee', 'absente', 'contraire', 'sans_objet']}, 'passage': {'type': 'string'}, 'correction': {'type': 'string'}}}}}}


def a_controler(points):
    return [p for p in points if p['etat'] == 'reuni' and p['reflexe']['niveau'] != 'mineur' and p['id'] not in MAINTENUES.get()]


def invite_controle(cadre, points, projet):
    liste = '\n'.join('%d. %s\n   Règle : %s\n   Dans ce dossier : %s\n   Attendu : %s' % (n, p['reflexe']['titre'], p['reflexe']['regle'], p['application'], p['reflexe']['conduite']) for n, p in enumerate(points, 1))
    return ('%s\n\nPROJET À CONTRÔLER :\n<<<\n%s\n>>>\n\nChaque règle ci-dessous a-t-elle été réellement appliquée aux faits dans ce projet ?\n%s\n\n'
            'Pour chaque numéro : « etat » = « appliquee » si le projet en tire la conséquence exacte (bonne juridiction, bon montant, bon délai, bonne demande) ; « contraire » si le projet dit ou fait l’inverse ; « absente » si le '
            'projet devait en tenir compte et ne le fait pas ; « sans_objet » si ce document n’a pas à en parler, notamment parce que ce serait révéler à l’adversaire une faiblesse ou un délai de notre client.\n'
            '« passage » : les mots exacts du projet en cause, quinze mots au plus ; vide si « absente » ou « sans_objet ». « correction » : la phrase exacte à écrire ; vide si « appliquee » ou « sans_objet ».' % (cadre, projet, liste))


def lire_controle(reponse, points, fondee_projet):
    """Reporte l'état sur chaque point ; ce que l'IA n'a pas su dire reste None (« à vérifier »). Renvoie les corrections demandées."""
    corrections = []
    for x in reponse.get('points') or []:
        n = x.get('numero') if isinstance(x, dict) else None
        if not isinstance(n, int) or not 1 <= n <= len(points):
            continue
        p, etat = points[n - 1], x.get('etat')
        if etat == 'contraire' and not fondee_projet(x.get('passage')):
            etat = 'absente'
        if etat == 'appliquee' and x.get('passage') and not fondee_projet(x['passage']):      # une preuve introuvable ne prouve rien
            etat = None
        p['applique'], p['passage'] = {'appliquee': True, 'sans_objet': True, 'absente': False, 'contraire': False}.get(etat), _court(x.get('passage'), 260) if etat == 'contraire' else ''
        if p['applique'] is False:
            p['correction'] = _court(x.get('correction'), 500)
            corrections.append('%s : le projet %s cette règle (%s). À écrire : %s' % (
                '« %s »' % p['passage'] if p['passage'] else p['reflexe']['titre'], 'contredit' if etat == 'contraire' else 'n’applique pas', p['reflexe']['regle'], p['correction'] or p['reflexe']['conduite']))
    return corrections


# ------------------------------------------------------------------------------------------------ ce que l'avocat voit
TRIBUNAUX = {'PRO-01': 'judiciaire', 'PRO-02': 'commerce', 'PRO-04': 'prud’hommes', 'PRO-05': 'judiciaire', 'BAI-16': 'judiciaire', 'NUM-07': 'spécialisé', 'CON-13': 'spécialisé'}


def arbitrage(points):
    """Deux règles de compétence réunies qui désignent des juridictions différentes : le programme ne choisit pas."""
    vues = {}
    for p in points:
        if p['etat'] == 'reuni' and p['id'] in TRIBUNAUX:
            vues.setdefault(TRIBUNAUX[p['id']], p['reflexe'])
    if len(vues) < 2:
        return []
    return [{'id': '', 'niveau': 'a_verifier', 'titre': ARBITRAGE, 'passage': '', 'probleme': ' ; '.join(r['titre'] for r in vues.values()), 'regle': '', 'source': '',
             'proposition': ARBITRER, 'bloque': False}]


def _chiffres(texte):
    """{'90 jours'} : durées, sommes et taux dits en chiffres."""
    return {re.sub(r'\s', '', a) + ' ' + u[:4] for a, u in re.findall(r'(\d+(?:[  ]\d{3})*(?:,\d+)?) ?(jours?|mois|ans?|annees?|euros?|€|%)', norme(texte))}


def alertes(points, question=''):
    """[{'niveau', 'titre', 'passage', 'probleme', 'regle', 'source', 'proposition', 'bloque'}], les plus graves d'abord. Une règle appliquée sans heurt n'est pas une alerte."""
    maintenues, confirme, out = MAINTENUES.get(), bool(CONFIRME.search(norme(question))), []
    for p in points:
        r = p['reflexe']
        if r is None:
            out.append({'niveau': 'a_verifier', 'titre': '', 'passage': p['extrait'], 'probleme': p['application'], 'regle': '', 'source': '', 'proposition': p['a_faire'], 'bloque': False})
            continue
        if p['etat'] == 'ecarte':
            continue
        source = ' ; '.join(_nom(a) for a in r['articles'][:2])
        out += [{'niveau': 'a_verifier', 'a_qualifier': True, 'reserve': True, 'titre': r['titre'], 'passage': p['extrait'], 'probleme': x['texte'], 'regle': r['regle'], 'source': source, 'proposition': x['faire'], 'bloque': False} for x in p.get('reserves') or ()]
        if r.get('suspend_doute') and (p['etat'] == 'incertain' or p.get('a_confirmer')) and not p['demande_contraire'] and p['applique'] is not False:      # la filiation, l'accord des parents : ce qui n'est pas établi retient le document, jusqu'à la décision de l'avocat
            ecartee = r['id'] in maintenues
            out.append({'id': r['id'], 'maintenu': ecartee, 'a_qualifier': True, 'conditions': r.get('conditions') or [], 'niveau': 'critique', 'titre': r['titre'], 'passage': p['extrait'], 'probleme': CHANGE if p.get('texte_change') else p['application'], 'regle': r['regle'],
                        'source': source, 'suivie': False, 'a_confirmer': p.get('a_confirmer') or '', 'proposition': r['doute'], 'bloque': bool(r.get('bloque')) and not ecartee})
            continue
        if p['etat'] == 'incertain':
            chiffre = r['niveau'] == 'majeur' and _chiffres(question) & _chiffres(p['application'])      # « 90 jours » demandés, et la règle en parle : le projet a pu s'en écarter, l'avocat doit le savoir
            if not p.get('reservee') and (chiffre or r['niveau'] == 'critique'):      # un doute sur le reste ne dérange pas l'avocat
                out.append({'niveau': 'a_verifier', 'a_qualifier': True, 'titre': r['titre'], 'passage': p['extrait'], 'probleme': CHANGE if p.get('texte_change') else p['application'], 'regle': r['regle'], 'source': source, 'proposition': r['doute'], 'bloque': False})
            continue
        if not p['demande_contraire'] and (p['applique'] is True or r['niveau'] == 'mineur'):
            continue
        respectee = re.search(r'(?<!ne )\brespect(?:e|ent)\b|\best conforme|\breste sous le plafond', norme(p['application'])) and not re.search(r'\bne respect|\bnon conforme|\bdepass|\bexced|\bmais\b|\bcependant\b|\btoutefois\b', norme(p['application']))      # l'IA dit elle-même que la règle est respectée : un rappel, pas une faute
        faute, ecartee = p['demande_contraire'] or p['applique'] is False and not respectee, r['id'] in maintenues
        suivie = p['applique'] is True
        out.append({'id': r['id'], 'maintenu': ecartee, 'conditions': r.get('conditions') or [], 'niveau': r['niveau'] if faute else 'a_verifier', 'titre': r['titre'], 'passage': p.get('passage') or p['extrait'], 'probleme': p['application'], 'regle': r['regle'], 'source': source,
                    'suivie': suivie, 'a_confirmer': p.get('a_confirmer') or '', 'proposition': p.get('correction') or r['conduite'], 'bloque': bool(faute and r.get('bloque') and not ecartee and not (confirme and suivie))})
    out += arbitrage(points)
    vus, uniques = set(), []
    for x in sorted(out, key=lambda x: (not x['bloque'], NIVEAUX.index(x['niveau']))):      # deux points tirés du même article et restés douteux : un seul suffit
        cle = x['source'].split(' ; ')[0] if x['niveau'] == 'a_verifier' else ''
        if cle and cle in vus and not x.get('reserve'):
            continue
        vus.add(cle or x['source'].split(' ; ')[0])
        uniques.append(x)
    return uniques


ARBITRAGE = 'Deux règles de compétence se rencontrent'
ARBITRER = 'choisissez vous-même la juridiction ; le logiciel ne tranche pas entre ces règles'
LIBELLES = {'a_qualifier': 'À QUALIFIER', 'maintenu': 'MAINTIEN MALGRÉ ALERTE', 'critique': 'CRITIQUE', 'majeur': 'MAJEUR', 'a_verifier': 'À VÉRIFIER', 'mineur': 'MINEUR'}
CHANGE = 'Le texte lu n’est pas la version sur laquelle ce point a été préparé : relisez l’article avant de conclure.'
SUIVIE = 'Votre demande s’y heurte ; le projet suit la règle.'
SUSPENDU = 'Document Word suspendu : un point critique attend votre décision, sous cette réponse. Vous pouvez continuer à modifier le projet.'


def ecartees(points, tr=lambda x: x):
    """Une seule ligne : les règles graves repérées par le programme et que l'IA a écartées, avec la condition qui manquerait."""
    vues = ['%s (%s)' % (p['reflexe']['titre'].split(' : ')[0], p['manque']) for p in points if p['etat'] == 'ecarte']
    return [tr('Règles graves examinées puis écartées, avec ce qui manquerait au dossier : %s.') % ' ; '.join(vues[:8])] if vues else []


ABSENTE = 'Cette mention obligatoire est absente de l’acte.'
NON_CONFIRMEE = 'Cette mention semble absente de l’acte. Le texte de loi n’a pas pu être confirmé sur ce poste : vérifiez-le avant de conclure.'


def lignes(liste, tr=lambda x: x):
    out = []
    for a in liste:
        corps = [x for x in (tr(a['titre']) if a['titre'] in (ARBITRAGE, CLIENT) else a['titre'], tr(a['probleme']) if a['probleme'] in (CHANGE, ABSENTE, NON_CONFIRMEE) else a['probleme'], a['source'] and a['source'][0].upper() + a['source'][1:], a['passage'] and tr('Passage : « %s »') % a['passage'],
                             tr(SUIVIE) if a.get('suivie') else a['proposition'] and tr('À faire : %s') % (tr(a['proposition']) if a['proposition'] in (ARBITRER, DOUTE_CLIENT) else a['proposition']), a.get('a_confirmer') and tr('À confirmer : %s') % a['a_confirmer']) if x]
        out.append('%s — %s' % (tr(LIBELLES['maintenu' if a.get('maintenu') else 'a_qualifier' if a.get('a_qualifier') else a['niveau']]), ' '.join(x.rstrip('.') + '.' for x in corps)))
    return ([tr(SUSPENDU)] if any(a['bloque'] for a in liste) else []) + out
