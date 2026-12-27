"""5.6.134 : « quels courriels sont urgents ? auxquels dois-je répondre ? » : le programme trie avant l'IA.

Constat (27 décembre 2026) : une question de ce genre n'ouvrait pas la messagerie (« répondre » la faisait passer pour une rédaction) et, quand la
boîte était lue, seuls les douze courriels les plus récents arrivaient à l'IA, publicités comprises. Ici, chaque courriel de la période
reçoit des motifs vérifiables (déjà répondu, envoi automatique, dossier du cabinet, délai ou convocation dans l'objet…) ; les textes lus en
entier sont ceux qui comptent ; un courriel signalé par le programme et absent de la réponse de l'IA est rappelé à la suite. Rien n'est
inventé : un motif vient d'un en-tête ou du suivi du cabinet, jamais d'une supposition."""
import re

from .common import fold

FORTS = re.compile(r'\b(urgent\w*|urgence|mise en demeure|convocation|convoque\w*|audience|delibere|assignation|assigne\w*|signification|'
                   r'commandement|refere|saisie|expulsion|garde a vue|jugement|ordonnance|appel|dernier rappel|dernier avis|forclusion|'
                   r'prescription|caducite|irrecevabilite|sous (?:24|48|72) h\w*|avant le \d{1,2}|date limite|echeance|delai)\b')
SUITE = re.compile(r'\b(relance\w*|rappel|attente de (?:votre|ta) (?:reponse|retour)|conclusions|pieces?|bordereau|question|demande|devis|rendez vous|rdv|'
                   r'reponse attendue|sans nouvelles|besoin)\b')
AUTOMATIQUE = re.compile(r'^(?:no[-_.]?reply|ne[-_.]?pas[-_.]?repondre|newsletter|notifications?|mailer-daemon|postmaster|info[-_.]?lettre|marketing)\b', re.I)
TRAITES = {'drafted': 'brouillon de réponse déjà préparé', 'draft_ready': 'brouillon de réponse déjà préparé', 'handled': 'déjà traité', 'archived': 'archivé'}


def _mots(texte):
    return re.sub(r'[^0-9a-z]+', ' ', fold(str(texte or ''))).strip()


def automatique(mail):
    """Envoi en nombre ou automatique, d'après les en-têtes et l'adresse ; ces courriels n'attendent pas de réponse."""
    if mail.msg.get('List-Id') or mail.msg.get('List-Unsubscribe'):
        return True
    auto = str(mail.msg.get('Auto-Submitted', '')).strip().lower()
    return bool(auto and auto != 'no') or bool(AUTOMATIQUE.match(str(getattr(mail, 'sender', '') or '')))


def noter(ligne):
    """(points, motifs) d'une ligne lue ; les points ne servent qu'au classement et ne sont jamais affichés."""
    points, motifs, objet = 0, [], _mots(ligne.get('objet'))
    fort = FORTS.search(objet)
    if ligne.get('copie'):
        return -50, ['copie d’un envoi du cabinet']
    if ligne.get('repondu'):
        return -40, ['réponse déjà envoyée']
    if ligne.get('automatique') and not fort:
        return -30, ['envoi automatique ou en nombre']
    if fort:
        points += 30
        motifs.append('objet : « %s »' % fort[0])
    elif SUITE.search(objet):
        points += 12
        motifs.append('objet : « %s »' % SUITE.search(objet)[0])
    if ligne.get('dossier'):
        points += 15
        motifs.append('dossier du cabinet')
    if ligne.get('automatique'):
        points -= 10
        motifs.append('envoi automatique')
    traite = TRAITES.get(str(ligne.get('etat') or ''))
    if traite:
        points -= 8 if ligne['etat'] in ('drafted', 'draft_ready') else 30
        motifs.append(traite)
    return points, motifs


def classer(lignes):
    """Pose les motifs sur chaque ligne et rend les lignes à lire en premier (ordre de lecture ; la liste garde l'ordre des dates)."""
    notes = []
    for rang, ligne in enumerate(lignes):
        points, motifs = noter(ligne)
        ligne['motifs'], ligne['a_voir'] = motifs, points > -20
        ligne['prioritaire'] = points >= 25
        notes.append((-points, rang, ligne))
    notes.sort(key=lambda x: x[:2])
    return [ligne for _, _, ligne in notes if ligne['a_voir']]


def consigne():
    return ('La question demande un tri. Réponds directement : 1) « À traiter en priorité » : pour chaque courriel, la date, l’expéditeur, l’objet, ce qui est '
            'demandé et jusqu’à quand si le texte le dit, puis pourquoi il passe devant ; 2) « Peut attendre » : une ligne par courriel ; 3) une '
            'phrase sur ce qui n’appelle pas de réponse. Sers-toi des motifs indiqués dans la liste. Un courriel dont seul l’en-tête est lu : '
            'dis-le, sans deviner son contenu. N’écris jamais que tu ne peux pas répondre lorsque la liste est fournie.')


def oublies(reponse, lignes):
    """Courriels signalés par le programme dont l'IA ne parle pas (ni l'objet, ni l'expéditeur avec la date)."""
    dit, out = _mots(reponse), []
    for ligne in lignes:
        if not ligne.get('prioritaire'):
            continue
        objet = _mots(re.sub(r'^\s*(?:(?:re|tr|fwd?)\s*:\s*)+', '', str(ligne.get('objet') or ''), flags=re.I))
        nom = _mots(re.sub(r'<[^>]*>', '', str(ligne.get('de') or '')))
        if objet and objet in dit:
            continue
        if nom and len(nom) >= 4 and nom in dit:
            continue
        out.append(ligne)
    return out


def rappel(reponse, lignes, date_fr):
    manque = oublies(reponse, lignes)
    if not manque:
        return ''
    return 'À voir aussi (signalés par leur objet ou leur dossier) :\n' + '\n'.join(
        '- %s, %s : « %s » (%s)' % (date_fr(x['date']), x['de'], x['objet'], ' ; '.join(x.get('motifs') or [])) for x in manque[:15])


def tableau(lignes, date_fr):
    """Tri rendu sans IA (IA occupée ou absente) : même classement, sans prétendre avoir lu les textes."""
    voir = classer(lignes)
    devant = [x for x in voir if x['prioritaire']]
    ligne = lambda x: '- %s, %s : « %s »%s' % (date_fr(x['date']), x['de'], x['objet'], ' (%s)' % ' ; '.join(x['motifs']) if x.get('motifs') else '')
    parts = []
    if devant:
        parts.append('À traiter en priorité\n' + '\n'.join(ligne(x) for x in devant))
    reste = [x for x in voir if not x['prioritaire']]
    if reste:
        parts.append('À parcourir\n' + '\n'.join(ligne(x) for x in reste))
    if len(lignes) > len(voir):
        parts.append('%d autre(s) courriel(s) sans réponse attendue (déjà répondus, envois automatiques, copies du cabinet).' % (len(lignes) - len(voir)))
    return '\n\n'.join(parts)
