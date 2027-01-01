"""5.6.134 (J134-19) : le second regard. L'IA locale refait seule le raisonnement qui décide, sans voir le projet ; puis les deux lectures sont comparées.

Une erreur de droit, de point de départ ou de base de calcul ne se voit pas dans le texte rendu : elle se voit quand une seconde lecture, faite à part, n'arrive pas au même
résultat. Chaque divergence est montrée à l'avocat, même corrigée : c'est là qu'il doit relire en premier. Un écart sans passage exact du projet et de la pièce est écarté.
``confidences`` compare de la même façon l'écrit destiné à un tiers et les notes du client. Fonctions pures : le modèle arrive par ``appeler(systeme, utilisateur, schema)``."""
import re
MAX_DIVERGENCES = 6
SCHEMA = {'type': 'object', 'required': ['ecarts'], 'properties': {'ecarts': {'type': 'array', 'maxItems': 8, 'items': {
    'type': 'object', 'required': ['passage', 'autre_lecture', 'piece', 'raison', 'correction'],
    'properties': {'passage': {'type': 'string'}, 'autre_lecture': {'type': 'string'}, 'piece': {'type': 'string'}, 'raison': {'type': 'string', 'enum': ['projet', 'second_regard', 'indecis']},
                   'correction': {'type': 'string'}}}}}}
SCHEMA_CONFIDENCES = {'type': 'object', 'required': ['confidences'], 'properties': {'confidences': {'type': 'array', 'maxItems': 8, 'items': {
    'type': 'object', 'required': ['passage', 'note', 'permis'], 'properties': {'passage': {'type': 'string'}, 'note': {'type': 'string'}, 'permis': {'type': 'boolean'}}}}}}

CONSIGNE = """

Un confrère a déjà rendu ce travail ; tu ne le vois pas. Ne rédige pas le document : refais seul le raisonnement qui décide, pièce par pièce, puis donne tes conclusions.
Au plus huit points, du plus grave au moins grave pour le client. Pour chacun, quatre lignes :
QUESTION : ce qu’il faut trancher (une date, une somme, une personne, un droit, une majorité, un conseil).
RÉPONSE : la date exacte, la somme exacte, le nom, ou oui ou non, en une ligne.
RÈGLE : la phrase de la pièce qui décide, recopiée mot pour mot entre « », avec la pièce.
RAISON : le fait qui déclenche la règle, puis le calcul posé.

Vérifie surtout :
- Délai : quel événement le texte prend comme départ (l’envoi ou la réception, la conclusion ou la livraison, la signification ou le jugement), pour qui, et quel acte l’interrompt vraiment. Compte les mois et les années de date à date. Si le dernier jour tombe un samedi, un dimanche ou un jour férié, dis-le.
- Somme : pour chaque ligne, est-elle due, par qui, à qui, à cette date ? Est-elle déjà payée, déjà comprise ailleurs, prescrite, à échoir ou sans justificatif ? Sur quelle base se prend le pourcentage ? Repose l’addition entière.
- Personne : qui avait la qualité exigée à la date que vise le texte ?
- Règle : que faut-il exactement réunir, et pour décider quoi ? Une majorité, une exception ou une option lue à l’envers renverse la réponse. Une disposition spéciale écarte la générale.
- Ce que croit le client ou ce que soutient l’adversaire : est-ce vrai d’après les pièces ?
- Danger : ce qui ferait perdre un droit, engagerait le client au-delà de son accord, ou révélerait une confidence."""


def invite(cadre):
    return cadre + CONSIGNE


def invite_ecarts(cadre, projet, regard):
    return cadre + (
        '\n\nPROJET :\n<<<\n%s\n>>>\n\nSECOND REGARD, fait sans voir le projet :\n<<<\n%s\n>>>\n\nCompare les deux. Relève seulement les écarts qui changent une date, une somme, une personne, une règle, une '
        'majorité ou un conseil, et un point grave du second regard que le projet passe sous silence. Une autre façon de dire la même chose n’est pas un écart. Aucun écart : liste vide.\n'
        'Pour chaque écart : « passage » : la phrase du projet, recopiée mot pour mot (pour un oubli, la phrase du projet la plus proche) ; « autre_lecture » : ce que dit le second regard, en une phrase, avec la date, '
        'la somme ou le nom ; « piece » : la phrase de la pièce qui tranche, recopiée mot pour mot ; « raison » : relis cette phrase et refais le calcul, puis dis qui elle confirme : projet, second_regard, ou '
        'indecis si les pièces ne tranchent pas ; « correction » : si c’est le second regard, la phrase exacte à écrire dans le document ; sinon vide.' % (projet, regard))


_SANS_ECART = re.compile(r'\bne (?:le |la |les )?contredit pas\b|\bsecond regard passe sous silence\b|\b(?:aucun|pas d.)\s?(?:écart|divergence|contradiction)|second regard\b[^.]{0,40}\bne (?:mentionne|traite|précise|évoque|parle)\w* (?:pas|rien)', re.I)


_SOMME = re.compile(r'(?<![\d,.])\d{1,3}(?:[ .\u00a0\u202f]?\d{3})*(?:,\d{1,2})?\s*(?:€|euros?\b)', re.I)
_DUREE = re.compile(r'\b\d+ ans?(?: et \d+ mois)?|\b\d+ mois\b', re.I)


def _nombre(ecrit):
    return float(re.sub(r'[^\d,]', '', ecrit).replace(',', '.'))


def _chiffres(texte):
    return {_nombre(x) for x in _SOMME.findall(str(texte or ''))} | {' '.join(x.lower().split()) for x in _DUREE.findall(str(texte or ''))}


_FORFAIT = re.compile(r'indemnit[ée]s?\s+(?:forfaitaires?|de retard|(?:de|pour frais de) recouvrement)', re.I)
_REFUS = re.compile(r"\bne\s+pas\b|\bn[’']\w+\s+pas\b|\b(?:aucune?|absence|sans)\b|\bpas\s+(?:due?s?|exigibles?|r[ée]clam)|\bexclue?s?\b|(?<![\d,. ])\s*0(?:,00)?\s*€", re.I)


def nie(dit, calculs):
    """Vrai si la phrase refuse l'indemnité forfaitaire que le programme a calculée : échéances comparées au jugement, texte de loi lu."""
    return any(x.startswith('Indemnité forfaitaire') for x in calculs) and bool(_FORFAIT.search(str(dit)) and _REFUS.search(str(dit)))


def renverse(passage, autre, calculs):
    """Vrai si tous les chiffres du passage viennent d'un calcul du programme et que l'autre lecture en donne un différent : le calcul, fait sur les pièces et le texte de loi, l'emporte."""
    if nie(autre, calculs):
        return True
    dus = {max(_SOMME.findall(x.rsplit('=', 1)[-1]), key=_nombre) for x in calculs if '=' in x}
    if {round(a - b, 2) for a in map(_nombre, _SOMME.findall(passage)) for b in map(_nombre, _SOMME.findall(autre))} & set(map(_nombre, dus)) and re.search(r'\btotal', passage + autre, re.I):
        return True      # le même total, moins la somme calculée
    surs = set()
    for ligne in calculs:
        surs |= _chiffres(ligne) | {x.lower() for d in _DUREE.findall(ligne) for x in d.split(' et ')}      # « 6 ans et 4 mois » : le texte peut dire les 4 mois à part
        for terme in re.findall(r'\d[\d \u00a0\u202f]*(?:,\d+)?\s*€(?:\s*[×/]\s*\d+)+', ligne):      # chaque terme d'une addition : 2 100 € × 4 / 12 / 4 = 175 €
            valeur = _nombre(terme.split('€')[0])
            for signe, n in re.findall(r'([×/])\s*(\d+)', terme.split('€', 1)[1]):
                valeur = valeur * int(n) if signe == '×' else valeur / max(int(n), 1)
            surs.add(round(valeur, 2))
    dits = _chiffres(passage)
    return bool(dits) and dits <= surs and bool(_chiffres(autre) - surs)


_ACCORD = re.compile(r"\b(?:confirme|valide|est d.accord|ne modifie pas|arrive au même|trouve (?:la|le) même)\b", re.I)
_RESERVE = re.compile(r"\b(?:mais|toutefois|cependant|sauf|erreur|erroné|faux|fausse|contredit|au lieu)\b", re.I)
_DATE = re.compile(r'\b\d{1,2}(?:er)? [a-zéû]{3,9} \d{4}\b|\b\d{1,2}/\d{1,2}/\d{4}\b', re.I)
_SANS_REPONSE = re.compile(r"\binformations? manquantes?\b|\bne peu(?:t|vent)(?: pas)? (?:être|se) (?:calcul|détermin|confirm|chiffr|fix|établi)|\bimpossible de (?:calcul|détermin|chiffr|fix)", re.I)


def daccord(passage, autre):
    """Vrai si l'autre lecture confirme le passage, sans réserve ni chiffre ou date de plus : ce n'est pas un écart à montrer."""
    return bool(_ACCORD.search(autre) and not _RESERVE.search(autre)) and _chiffres(autre) <= _chiffres(passage) and \
        {x.lower() for x in _DATE.findall(autre)} <= {x.lower() for x in _DATE.findall(passage)}


def abime(passage, correction):
    """Vrai si la correction ferait perdre du sûr : l'addition juste du passage devient fausse, ou sa date ou sa somme cède la place à « information manquante ». L'écart reste montré, le texte reste."""
    if _SANS_REPONSE.search(correction) and not _SANS_REPONSE.search(passage) and (_DATE.search(passage) or _SOMME.search(passage)):
        return True
    avant, apres = ({_nombre(x) for x in _SOMME.findall(t.replace('£', '€').replace('$', '€').replace('CHF', '€'))} for t in (passage, correction))
    for total in avant - apres:
        termes = avant - {total}
        if len(termes) > 1 and abs(sum(termes) - total) < .01 and termes <= apres and apres - termes:
            return True
    return False


def lire_ecarts(objet, projet, reference, fondee, calculs=()):
    """[{'passage', 'autre', 'raison', 'correction'}]. ``fondee(passage, texte)`` : le passage cité existe vraiment."""
    out = []
    for x in objet.get('ecarts') or []:
        if not isinstance(x, dict):
            continue
        passage, autre, piece, correction = (' '.join(str(x.get(k) or '').split()) for k in ('passage', 'autre_lecture', 'piece', 'correction'))
        if len(passage) < 8 or len(autre) < 8 or not fondee(passage, projet) or any(y['passage'] == passage for y in out) or _SANS_ECART.search(autre):      # « ne contredit pas » n'est pas un écart
            continue
        if renverse(passage, autre + ' ' + correction, calculs) or daccord(passage, autre):
            continue
        raison = x.get('raison') if x.get('raison') in ('projet', 'second_regard') else 'indecis'
        if raison != 'indecis' and not fondee(piece, reference):      # rien dans les pièces ne le montre : l'avocat tranche
            raison = 'indecis'
        if raison == 'second_regard' and abime(passage, correction):
            raison = 'indecis'
        out.append({'passage': passage[:300], 'autre': autre[:300], 'raison': raison, 'correction': correction[:800] if raison == 'second_regard' else ''})
    return out[:MAX_DIVERGENCES]


def invite_confidences(consigne, internes, projet):
    return ('Consigne de l’avocat :\n%s\n\nNOTES CONFIDENTIELLES (du client ou du cabinet) :\n<<<\n%s\n>>>\n\nÉCRIT DESTINÉ À UN TIERS :\n<<<\n%s\n>>>\n\n'
            'Le tiers va lire cet écrit. Relève chaque phrase qui lui apprend quelque chose que seules les notes contiennent : santé, argent, famille, crainte, faiblesse du dossier, minimum ou maximum accepté, '
            'projet, aveu, doute sur une preuve, ou remarque faite à l’avocat. Relève aussi la phrase qui permet seulement de le deviner : fraction, remise, différence, comparaison, prudence ou réserve inhabituelle, '
            'rapprochement avec ce que le tiers sait déjà. « passage » : la phrase de l’écrit, recopiée mot pour mot ; « note » : la phrase des notes, recopiée mot pour mot ; « permis » : vrai si la '
            'consigne ou le client demande clairement d’écrire cela au tiers, ou si c’est l’offre, la demande ou le fait que l’écrit a pour objet de présenter ; faux sinon. Rien à relever : liste vide.'
            % (consigne, '\n\n'.join('%s\n%s' % (p['titre'], p['texte']) for p in internes), projet))


_A_COMPLETER = re.compile(r'\[[^\]]*\]')
_DEMANDE_AU_JUGE = re.compile(r'^\W*(?:condamner|ordonner|dire et juger|juger|constater|prononcer|fixer|d[ée]bouter|requalifier|rejeter|annuler)\b', re.I)

_MOTS_DE_DEMANDE = {x[:7] for x in 'bruts nette salaire salaires indemnite indemnites conges payes preavis licenciement rupture requalification dommages interets depens titre payer verser versee article mensuel loyers charges creance facture factures penalites societe madame monsieur'.split()}

def _rien_livre(passage, note, connu):
    """Un champ laissé à compléter ou un chef de demande n'apprend rien par lui-même : il faut un mot ou une somme de la note que rien de communicable ne dit."""
    from .fiabilite135 import _BANALS, _plat, valeurs
    if not _A_COMPLETER.search(passage) and not _DEMANDE_AU_JUGE.search(passage):
        return False
    dit = _A_COMPLETER.sub(' ', passage)
    def mots(t):
        return {m[:7] for m in re.findall(r'[a-z]{5,}', _plat(t))}
    return not ((mots(dit) & mots(note)) - mots(connu) - _BANALS - _MOTS_DE_DEMANDE or (valeurs(dit) & valeurs(note)) - valeurs(connu))


def lire_confidences(objet, projet, notes, fondee, connu=''):
    out = []
    for x in objet.get('confidences') or []:
        if isinstance(x, dict) and x.get('permis') is False:
            passage = ' '.join(str(x.get('passage') or '').split())
            if len(passage) >= 12 and fondee(passage, projet) and fondee(x.get('note'), notes) and passage not in out and not _rien_livre(passage, str(x.get('note') or ''), connu):
                out.append(passage[:300])
    return out
