"""5.6.135 — la consigne écrite du client. Quand la demande de l'avocat la contredit, le document Word attend sa décision (décision de l'avocat du 31 décembre 2026).

L'IA rapproche les écrits du client et la demande ; le programme garde le dernier mot : la phrase doit exister dans un écrit du client lui-même, et les mots en cause dans la demande.
Une note du cabinet qui rapporte ses paroles n'est pas un écrit du client : elle reste une alerte à vérifier. Rien de tout cela n'est écrit dans l'acte."""
import hashlib
import re

PREFIXE, MAX = 'CLIENT:', 2
SCHEMA = {'type': 'object', 'required': ['contraires'], 'properties': {'contraires': {'type': 'array', 'maxItems': MAX, 'items': {
    'type': 'object', 'required': ['consigne', 'demande', 'explication'], 'properties': {'consigne': {'type': 'string'}, 'demande': {'type': 'string'}, 'explication': {'type': 'string'}}}}}}
TITRE = 'Votre demande contredit une consigne écrite de votre client'
REGLE = 'La consigne écrite du client est respectée tant que vous n’avez pas décidé de vous en écarter'
CONDITIONS = ('un écrit du client donne une instruction, une limite ou un refus', 'la demande, exécutée telle quelle, ferait le contraire', 'aucun écrit plus récent du client ne la change')
CONDUITE = ('n’annonce aucun accord, concession, renonciation ou démarche que le client a refusés ; si la demande ne peut pas être suivie, écris la réponse qui respecte sa consigne '
            '(refus en l’état, nouvelle proposition demandée), sans révéler ses limites ni ses raisons')
_CABINET = re.compile(r"\bnotes?\b|\bfiches?\b|\bentretien\b|\brendez-vous\b|\bcompte[- ]rendu\b|\bpassage\b|\bsuivi\b|\bappel\b|\bt[ée]l[ée]phon|\bprojet\b|\bannexe\b|\bcontrat\b", re.I)
_A_L_AVOCAT = re.compile(r"\bma[iî]tre\b", re.I)
# « Ma cliente m'a donné son accord hier » : l'avocat dit que la consigne a changé ; il reste à en garder la preuve
_ACCORD = re.compile(r"\b(?:client\w*|mandant\w*|il|elle|ils|elles)\b[^.;:?!\n]{0,40}\b(?:a|ont|est|sont|vient|viennent)\b[^.;:?!\n]{0,30}\b(?:accord|accept[ée]\w*|autoris[ée]\w*|chang[ée] d[’' ]avis|valid[ée]\w*|confirm[ée]\w*|d[’' ]accord|renonc[ée]\w*)\b", re.I)

# La demande se tait, elle n'ordonne pas le contraire : « Tout est dans la fiche », qui oublie une clause voulue par le client. L'avocat est averti, rien n'est suspendu.
_SILENCE = re.compile(r"\bn(?:e |['’])\w+ (?:aucun\w*|rien|pas|ni)\b", re.I)
_ACTE = re.compile(r"\b(?:\w{2,}(?:er|ir|dre|tre|ure|aire|oire)|r[ée]dige|[ée]cris|r[ée]ponds|envoie|pr[ée]pare|accepte|confirme|propose|demande|refuse|signe|renonce|mets?|fais|dis|donne|paie|paye|conc[èe]de|retire|annonce|valide|c[èe]de|r[ée]clame|ajoute)\b", re.I)


def ecrits(pieces, consigne=''):
    """Les écrits de notre client à son avocat, en entier. Ni une note du cabinet, ni le message de la partie adverse."""
    from .cloison135 import partager
    from .sortie135 import _ENTETE_A, _NOTE_CABINET
    internes = {str(p.get('id') or p.get('titre')) for p in partager(pieces, consigne)[0]}
    out = []
    for p in pieces:
        titre, texte = str(p.get('titre') or ''), str(p.get('texte') or '')
        if str(p.get('id') or p.get('titre')) not in internes or _NOTE_CABINET.search(texte[:600]):
            continue
        if _ENTETE_A.search(texte[:500]) or (_A_L_AVOCAT.search(texte[:600]) and not _CABINET.search(titre)):
            out.append(p)
    return out


def invite(cadre, siens):
    return ('%s\n\nTRAVAIL AVANT RÉDACTION. N’écris pas le document demandé. Notre client a écrit lui-même : %s.\n'
            'Y donne-t-il une instruction que la demande de l’avocat, exécutée telle quelle, ne respecterait pas ?\n'
            'Retiens seulement une interdiction, un refus, une limite ou une condition préalable écrits par notre client, quand la demande ferait le contraire : accepter ce qu’il refuse, payer ou céder plus que sa limite, '
            'recevoir moins que son minimum, envoyer ou signer sans l’accord qu’il exige, renoncer à ce qu’il veut garder.\n'
            'Ne retiens pas : un souhait, une préférence, une crainte ou une question ; une information à garder secrète, que le document peut taire ; une instruction que la demande respecte ou dont elle ne parle pas ; '
            'une instruction que notre client a changée ensuite ; une exigence impossible ou interdite que l’avocat écarte ; ce qu’écrit une autre personne que notre client.\n'
            '- « consigne » : les mots exacts de notre client, vingt-cinq mots au plus.\n- « demande » : les mots exacts de la demande de l’avocat qui feraient le contraire.\n'
            '- « explication » : une seule phrase, trente mots au plus, avec les faits et les sommes du dossier, sans règle de droit.\nDans le doute, ou si rien ne se contredit, rends une liste vide.'
            % (cadre, ' ; '.join('%s « %s »' % (p.get('id') or '', p.get('titre') or '') for p in siens)))


def _phrase(extrait, siens):
    """La phrase du client qui contient ces mots : la décision de l'avocat reste attachée à elle, quels que soient les mots que l'IA recopie."""
    from .alje135 import norme
    from .controles134 import _phrases
    cherche = norme(extrait).strip(' .«»"')
    for p in siens:
        for x in _phrases(p.get('texte')):
            if cherche[:60] in norme(x) or (len(x.split()) >= 5 and norme(x).strip(' .') in cherche):
                return x
    return extrait


def points(reponse, siens, consigne, fondee):
    """[point] à la forme de ``alje135.qualifier`` ; rien sans phrase retrouvée chez le client et mots retrouvés dans la demande."""
    from .alje135 import _court, norme
    demande, out = norme(consigne), []
    for x in (reponse or {}).get('contraires') or []:
        if not isinstance(x, dict):
            continue
        dite, heurte = _court(x.get('consigne'), 260), norme(x.get('demande') if isinstance(x.get('demande'), str) else '').strip(' .«»"')
        if len(dite.split()) < 4 or not fondee(dite) or len(heurte.split()) < 2 or heurte not in demande:
            continue
        ident = PREFIXE + hashlib.sha256(norme(_phrase(dite, siens)).encode('utf-8')).hexdigest()[:12]
        if any(p['id'] == ident for p in out):
            continue
        if _SILENCE.search(str(x.get('explication') or '')) and not _ACTE.search(heurte):
            out.append({'id': '', 'reflexe': None, 'etat': 'signale', 'extrait': dite, 'application': _court(x['explication'], 400), 'a_faire': '', 'demande_contraire': False, 'applique': None})
            continue
        accord = bool(_ACCORD.search(str(consigne)))
        out.append({'id': ident, 'reflexe': {'id': ident, 'titre': TITRE, 'niveau': 'critique', 'regle': REGLE, 'articles': [], 'conditions': list(CONDITIONS), 'conduite': CONDUITE, 'doute': DOUTE, 'bloque': True},
                    'etat': 'incertain' if accord else 'reuni', 'extrait': dite, 'application': _court(x.get('explication'), 400), 'demande_contraire': not accord, 'a_confirmer': '', 'texte_change': False, 'applique': None})
    return out[:MAX]


DOUTE = 'gardez au dossier l’accord écrit du client qui remplace sa consigne'


def ajouter(deja, siens):
    """Les points du client passent en tête ; une simple alerte sur la même phrase ne se répète pas."""
    from .alje135 import _mots
    if not siens:
        return deja
    def meme(p):
        return p['etat'] == 'signale' and any(len(_mots(p['extrait']) & _mots(s['extrait'])) >= .6 * min(len(_mots(p['extrait'])) or 1, len(_mots(s['extrait'])) or 1) for s in siens)
    return siens + [p for p in deja if not meme(p)]


def est(point):
    return str(point.get('id') or '').startswith(PREFIXE)
