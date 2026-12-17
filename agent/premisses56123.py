"""5.6.123 : contester une prémisse de l'utilisateur (demande de l'avocat, 2026-12-16 ; cahier 5.6.123, p. 7 « Ce que l'assistant doit
contester »).

Deux niveaux, complémentaires :
- **Règle de l'IA** (``REGLE``) : ajoutée au cadrage de tout travail de fond (``cadrage56121.couches``, après la primauté du modèle du
  cabinet), aux deux points centraux d'appel au modèle. L'IA examine d'abord les prémisses de l'instruction ; une prémisse contredite par les
  pièces ou le droit, ou plus large que ce que la pièce établit, est signalée EN TÊTE, avec sa source, puis la demande est traitée sur la base
  corrigée (ou sur les deux bases si le doute demeure). Jamais d'accord de complaisance.
- **Repérage immédiat, sans IA** (``reperer``) : dans « Confiez un travail » (``bureau56121.confier``), quelques formulations typiques d'une
  prémisse fragile sont signalées à l'avocat sous forme de questions (sanction présentée comme unique, effet présenté comme automatique, pièce
  tenue pour prouver plus qu'elle ne montre, absence déduite d'une première trace, certitude affirmée). Le travail n'est jamais bloqué ; rien
  n'est réécrit dans la demande ; aucun appel de modèle. Un repérage lexical n'est qu'une alerte : il ne dit pas que la prémisse est fausse.
"""
import re

REGLE = ('Examine d’abord les prémisses de l’instruction. Si elle repose sur un fait que les pièces fournies contredisent ou n’établissent '
         'pas, sur une règle inexacte ou incomplète (une sanction présentée comme la seule possible, une nullité ou une validité présentée '
         'comme automatique), ou si une pièce est tenue pour prouver plus qu’elle ne montre (un devis ne prouve ni l’exécution ni le paiement ; '
         'une première trace retrouvée ne prouve pas l’absence de fait antérieur), dis-le en tête de ta réponse avec la pièce ou la source qui '
         'le montre, propose la correction et ce qu’il faut vérifier, puis traite la demande sur la base corrigée, ou sur les deux bases si le '
         'doute demeure. Ne confirme jamais une prémisse pour complaire.')

MAX_POINTS = 3
_MOTIFS = (
    ('sanction_unique',
     re.compile(r"(?:\b(?:seule?s?|uniquement)\b|\bne\b[^.]{0,30}?\bqu(?:e\b|'))[^.]{0,30}?\b(?:amendes?|sanctions?\s+(?:administrative|pénale|penale)s?)\b", re.I),
     'Sanction présentée comme la seule possible',
     'Le texte spécial exclut-il vraiment les autres conséquences (nullité ou responsabilité selon le droit commun) ?'),
    ('effet_automatique',
     re.compile(r"\b(?:nullit[ée]s?|nul(?:le)?s?|caduque?s?|valables?|valides?|r[ée]put[ée]e?s?\s+non\s+[ée]crites?)\b[^.]{0,25}?"
                r"\b(?:automatique(?:ment)?|de\s+plein\s+droit|forc[ée]ment|n[ée]cessairement|d'office)\b"
                r"|\b(?:automatiquement|forc[ée]ment|n[ée]cessairement)\s+(?:nul(?:le)?s?|caduque?s?|valables?|valides?)\b", re.I),
     'Effet présenté comme automatique',
     'Quelles conditions le juge vérifiera-t-il (importance de l’élément, effet sur le consentement, survie du contrat sans la clause) ?'),
    ('preuve_excessive',
     re.compile(r"\b(?:devis|bons?\s+de\s+commande|factures?|offres?)\b[^.]{0,50}?\b(?:prouve|prouvent|d[ée]montre(?:nt)?|[ée]tabli(?:t|ssent)|justifie(?:nt)?)"
                r"\b[^.]{0,40}?\b(?:paiements?|pay[ée]e?s?|r[èe]glements?|ex[ée]cution|ex[ée]cut[ée]e?s?|r[ée]alis[ée]e?s?|double\s+emploi)", re.I),
     'Pièce tenue pour prouver plus qu’elle ne montre',
     'Un devis ou une facture ne prouve ni l’exécution ni le paiement : quelles pièces (situations, procès-verbaux, photos datées, '
     'paiements) l’établissent ?'),
    ('absence_deduite',
     re.compile(r"\b(?:premi[eè]re?\s+(?:trace|mention|r[ée]clamation|plainte)|jamais\s+(?:r[ée]clam[ée]|contest[ée]|signal[ée]|protest[ée])|"
                r"aucune?\s+(?:r[ée]clamation|grief|plainte|contestation)\s+(?:avant|ant[ée]rieure?s?|auparavant))\b", re.I),
     'Absence de fait antérieur déduite d’une première trace',
     'Une première trace retrouvée ne prouve pas qu’il n’y a rien eu avant : quels échanges, visites ou réclamations antérieurs chercher ?'),
    ('certitude',
     re.compile(r"\b(?:aucun\s+risque|gagn[ée]e?\s+d'avance|c'est\s+certain|sans\s+aucun\s+doute|il\s+est\s+[ée]vident\s+que|"
                r"incontestable(?:ment)?|indiscutable(?:ment)?)\b", re.I),
     'Certitude affirmée',
     'Sur quelles pièces et quelles sources repose cette certitude, et quels arguments contraires l’adversaire peut-il opposer ?'),
)


def reperer(texte):
    """Points à vérifier dans une demande (au plus ``MAX_POINTS``, dans l'ordre du texte) : [{code, motif, question, extrait}].
    L'extrait est le passage repéré de la demande de l'avocat (60 caractères au plus) ; rien d'autre n'est conservé."""
    texte = str(texte or '').replace('’', "'")
    trouves = []
    for code, motif, libelle, question in _MOTIFS:
        m = motif.search(texte)
        if m:
            trouves.append((m.start(), {'code': code, 'motif': libelle, 'question': question, 'extrait': m.group(0)[:60]}))
    return [x for _, x in sorted(trouves, key=lambda t: t[0])][:MAX_POINTS]


def message(points):
    """Phrase courte affichée sous le travail confié ; vide sans point."""
    if not points:
        return ''
    return ('À vérifier dans votre demande : ' + ' '.join('%s. %s' % (p['motif'], p['question']) for p in points)
            + ' L’IA examinera aussi ces prémisses avant de traiter la demande.')
