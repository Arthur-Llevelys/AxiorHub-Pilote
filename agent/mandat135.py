"""5.6.135 (ERR-3) — un écrit qui part engage le client : il ne dit pas le contraire de ce que le client a demandé, ni ne se trompe de débiteur.

Contrôle sans IA, sur les mots du client et des factures. Rien n'est réécrit ici : l'écrit est arrêté et l'avocat voit la phrase, la consigne et la source.
Rend [(motif, passage de l'écrit, ce que dit le dossier, source)]."""
import re

from .controles134 import _phrases, _rares, _simple, conditions, partager, reserves_perdues
from .fiabilite135 import _plat, valeurs

MOTIFS = {'reserve': 'l’accord du client est donné sans sa condition', 'refus': 'le client a refusé ce point', 'plafond': 'la somme dépasse ce que le client accepte de payer',
          'plancher': 'la somme est inférieure à ce que le client accepte de recevoir', 'engagement': 'aucune consigne du client ne l’autorise', 'parties': 'le débiteur et le créancier sont inversés'}
_CLIENT = r"(?:notre|mon|la|le|ma) (?:client\w*|mandant\w*|cliente?)|mes? clients?|nos clients?"
_ACCEPTE = re.compile(r"\b(?:accept\w+|consent\w*|s'engag\w+|est (?:d'accord|dispose\w*|prete?)|donne son accord|propos\w+|offr\w+|consentir\w*)\b")
_ENGAGE = re.compile(r"\b(?:reconnai\w+ (?:devoir|sa (?:dette|responsabilite|faute)|etre (?:redevable|responsable))|renonc\w+ (?:a|au|aux)\b|s'engag\w+ (?:a|au|irrevocablement)\b|se porte (?:garant|caution)|"
                     r"garanti\w* (?:le paiement|la bonne)|accept\w+ (?:la resiliation|de payer|de verser|de quitter|de ceder))")
_NEGATION = re.compile(r"\b(?:ne|n')\s?\w+(?: \w+)? (?:pas|point|aucun\w*|nullement|jamais)\b|\bsans (?:reconnaitre|reconnaissance|renoncer|s'engager)\b|\brefus\w+|\bni\b")
_REFUS = re.compile(r"\b(?:refus\w+|ne (?:veu\w+|souhait\w+|accept\w+) pas|n'accept\w+ pas|ne (?:veu\w+|souhait\w+|accept\w+) (?:aucun\w*|jamais))\b")
_MAX = re.compile(r"\b(?:au (?:maximum|plus)|maximum|plafond|jusqu'a|pas plus de|pas (?:au[- ]dela|davantage))\b")
_MIN = re.compile(r"\b(?:au (?:minimum|moins)|minimum|plancher|pas moins de|pas (?:en dessous|au-dessous))\b")
_PAYER = re.compile(r"\b(?:pay\w+|vers\w+|regl\w+|indemni\w+|propos\w+|offr\w+)\b")
_RECEVOIR = re.compile(r"\b(?:recev\w+|accept\w+|percev\w+|transig\w+|solde de tout compte|contre paiement|contre le versement)\b")


def _sommes(texte):
    return {float(v.split()[0]) for v in valeurs(texte) if v.endswith(' e')}


def parties(pieces):
    """(créancier, débiteur) que nomment les factures, quand elles s'accordent toutes ; ('', '') sinon."""
    emis, recus = {}, {}
    for p in pieces:
        t = str(p.get('texte') or '')
        if not re.search(r'\bfacture\b', _plat('%s %s' % (p.get('titre') or '', t[:80]))):
            continue
        for motif, ou in ((r'(?:^|\n)\s*(?:[ÉE]metteur|Vendeur|Prestataire|Fournisseur|[ÉE]mise par)\s*:\s*([^\n;,]{3,80})', emis), (r'\b(?:Client|Factur[ée]e? [àa]|Destinataire|Acheteur)\s*:\s*([^\n;,]{3,80})', recus)):
            m = re.search(motif, t, re.I)
            if m:
                nom = re.split(r'\.(?:\s|$)', m[1])[0].strip()
                ou.setdefault(_simple(nom), nom)
    return (next(iter(emis.values())) if len(emis) == 1 else '', next(iter(recus.values())) if len(recus) == 1 else '')


def _inversees(phrase, creancier, debiteur):
    """« Condamner <créancier> à payer… », « <créancier> reste devoir… à <débiteur> »."""
    p, c = ' %s ' % _simple(phrase), ' %s ' % _simple(creancier)
    if not creancier or c not in p:
        return False
    apres = p.split(c, 1)[1]
    avant = p.split(c, 1)[0]
    if re.search(r'\bcondamn\w+(?: solidairement| in solidum)?(?: la societe| le| la| m| mme| monsieur| madame)*\s*$', avant) and re.match(r'\s*(?:a|au)\b', apres):
        return True
    d = ' %s ' % _simple(debiteur) if debiteur else ''
    doit = re.match(r'\s*(?:reste(?: a ce jour)? (?:devoir|redevable)|doit|est (?:redevable|debitrice?|debiteur)|vous doit)\b', apres)
    return bool(doit and re.search(r'\b(?:somme|euros?|facture|solde|montant|principal)\b', apres) and (not d or d in apres or 'vous' in apres))


def verifier(texte, pieces, consigne=''):
    """Écarts entre un écrit destiné à un tiers et le mandat du client. Sans note du client ni facture, rien à comparer."""
    pieces = [{**p, 'titre': str(p.get('titre') or ''), 'texte': str(p.get('texte') or ''), 'id': p.get('id') or ''} for p in pieces if str(p.get('texte') or '').strip()]
    internes = partager(pieces)[0]
    out, commun = [], ' %s ' % _simple(' '.join(p['texte'] for p in pieces))
    phrases = [(x, _plat(x)) for x in _phrases(texte)]
    dits = [(c['phrase'], next((p['titre'] for p in internes if c['phrase'][:60] in ' '.join(p['texte'].split())), '')) for c in conditions(pieces, 24)]

    def noter(motif, passage, dit, source):
        if all((m, x) != (motif, passage) for m, x, _, _ in out):
            out.append((motif, passage[:240], dit[:240], source))
    for phrase in reserves_perdues(texte, pieces):
        noter('reserve', phrase, phrase, next((s for d, s in dits if d == phrase), ''))
    for dit, source in dits:
        q, mots = _plat(dit), _rares(dit, commun)
        for phrase, p in phrases:
            if not _ACCEPTE.search(p) or _NEGATION.search(p):
                continue
            commun_ici = mots & set(_simple(phrase).split())
            if _REFUS.search(q) and len(mots) and len(commun_ici) >= min(2, len(mots)) and not re.search(r"\bsi\b|\bcondition\b|\bsauf\b", q):
                noter('refus', phrase, dit, source)
            bornes, ici = _sommes(dit), _sommes(phrase)
            if len(bornes) == 1 and ici:
                b = next(iter(bornes))
                if _MAX.search(q) and _PAYER.search(p) and not re.search(r'\bvous (?:propos\w+|offr\w+|accept\w+) de\b', p) and min(ici) > b:
                    noter('plafond', phrase, dit, source)
                elif _MIN.search(q) and _RECEVOIR.search(p) and max(ici) < b:
                    noter('plancher', phrase, dit, source)
    permis = _plat(' '.join([d for d, _ in dits] + [p['texte'] for p in internes] + [str(consigne)]))
    if internes:
        for phrase, p in phrases:
            m = _ENGAGE.search(p)
            if m and re.search(_CLIENT + r"|\b(?:nous|je)\b", p[:m.start() + 5]) and not _NEGATION.search(p) and not re.search(r'\b%s' % re.escape(m[0].split()[0][:7]), permis):
                noter('engagement', phrase, '', '')
    creancier, debiteur = parties(pieces)
    for phrase, _ in phrases:
        if _inversees(phrase, creancier, debiteur):
            noter('parties', phrase, 'Factures : créancier %s, débiteur %s' % (creancier, debiteur or '?'), 'factures')
    return out[:8]
