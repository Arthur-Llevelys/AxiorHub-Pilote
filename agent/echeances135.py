"""5.6.135 — les échéances que le dossier impose, même si personne ne les demande : l'intimé qui veut relire « fin janvier » a trois mois depuis les conclusions adverses.

Une ligne n'existe que si trois choses sont réunies : l'article a été lu dans la copie officielle, sa durée y est écrite, et l'évènement qui la fait partir est daté dans une pièce.
Le programme compte ; l'avocat confirme le point de départ. Fonctions pures : ni base, ni réseau, ni IA."""
import datetime as dt
import re

from .calculs133 import JOURS, decaler, dire
from .delais135 import _date, _dire_duree, dates, reporte
from .fiabilite135 import _plat, durees, preuves

CPC, TRAVAIL, COMMERCE, PI = 'Code de procédure civile', 'Code du travail', 'Code de commerce', 'Code de la propriété intellectuelle'
# article, durée, ce qu'il faut faire, évènement (nom montré, motif suivi ou précédé de sa date) ; ``si`` / ``sauf`` : dossier entier ; ``demande`` / ``pas_demande`` : demande seule ;
# ``proc`` : reportée au premier jour ouvrable (art. 642 CPC) ; ``derniere`` : la dernière date de la phrase (« signification du jugement du 8 décembre, remise le 17 »)
REGLES = (
    {'article': (CPC, '909'), 'duree': (3, 'mois'), 'quoi': 'conclusions de l’intimé et appel incident', 'depart': 'notification des conclusions de l’appelant', 'proc': True, 'si': r'\bintimee?s?\b', 'pas_demande': r'\bappelante?s?\b(?!.{0,40}intim)',
     'motif': r"notifi\w+(?=.{0,220}conclusions d.appelante?)|conclusions d.appelante?s?\b(?=[^.;]{0,15}\b(?:notifi\w+|recues?|signifi\w+|du|en date du)\b)"},
    {'article': (CPC, '908'), 'duree': (3, 'mois'), 'quoi': 'conclusions de l’appelant', 'depart': 'déclaration d’appel', 'proc': True, 'demande': r"\bappelante?s?\b|notre appel|nous avons fait appel", 'pas_demande': r'\bintimee?s?\b', 'motif': r"declaration d.appel"},
    {'article': (CPC, '538'), 'duree': (1, 'mois'), 'quoi': 'appel du jugement', 'depart': 'signification du jugement', 'proc': True, 'derniere': True, 'sauf': r"prud.?hom|ordonnance de refere|declaration d.appel|cour d.appel de",
     'motif': r"signifi\w+(?=[^.;]{0,80}\b(?:jugement|decision))|\bjugement\b(?=[^.;]{0,80}signifi)"},
    {'article': (CPC, '490'), 'duree': (15, 'jour'), 'quoi': 'appel de l’ordonnance de référé', 'depart': 'signification de l’ordonnance', 'proc': True, 'derniere': True, 'sauf': r"declaration d.appel",
     'motif': r"signifi\w+(?=[^.;]{0,80}ordonnance de refere)|ordonnance de refere(?=[^.;]{0,80}signifi)"},
    {'article': (TRAVAIL, 'R1461-1'), 'duree': (1, 'mois'), 'quoi': 'appel du jugement prud’homal', 'depart': 'notification du jugement', 'proc': True, 'derniere': True, 'si': r"prud.?hom", 'sauf': r"declaration d.appel",
     'motif': r"notifi\w+(?=[^.;]{0,80}\bjugement)|\bjugement\b(?=[^.;]{0,80}(?:notifi|recu le))"},
    {'article': (CPC, '1416'), 'duree': (1, 'mois'), 'quoi': 'opposition à l’injonction de payer', 'depart': 'signification de l’ordonnance', 'proc': True, 'derniere': True,
     'motif': r"signifi\w+(?=[^.;]{0,100}injonction de payer)|injonction de payer(?=[^.;]{0,100}signifi)"},
    {'article': (TRAVAIL, 'L1471-1'), 'duree': (12, 'mois'), 'quoi': 'action contre le licenciement', 'depart': 'notification du licenciement', 'lettre': r"notifi\w+ (?:par la presente )?(?:votre|son|le) licenciement|votre licenciement pour",
     'sauf': r"declaration d.appel|jugement du conseil|requete (?:deposee|enregistree|recue)|saisi le conseil|a saisi le conseil|protocole|accord transactionnel|transaction", 'motif': r"licenciement notifie|licenciee? (?=(?:le|par lettre) )|notifi\w+ (?:de |le |son )?licenciement"},
    {'article': (TRAVAIL, 'L1237-13'), 'duree': (15, 'jour'), 'quoi': 'rétractation de la rupture conventionnelle', 'depart': 'signature de la convention', 'motif': r"rupture conventionnelle(?=[^.;]{0,80}sign)|sign\w+(?=[^.;]{0,80}rupture conventionnelle)"},
    {'article': (TRAVAIL, 'L1237-14'), 'duree': (12, 'mois'), 'quoi': 'contestation de la rupture conventionnelle', 'depart': 'homologation', 'si': r'rupture conventionnelle', 'motif': r"\bhomolog\w+"},
    {'article': (PI, 'L712-4'), 'duree': (2, 'mois'), 'quoi': 'opposition à la demande de marque', 'depart': 'publication de la demande', 'si': r"\bmarques?\b.*\b(?:opposition|demande d.enregistrement|demande de marque)|\b(?:opposition|demande d.enregistrement|demande de marque)\b.*\bmarques?\b", 'motif': r"\bpubli(?:cation|ee?)\b"},
    {'article': (COMMERCE, 'L232-13'), 'duree': (9, 'mois'), 'quoi': 'mise en paiement des dividendes', 'depart': 'clôture de l’exercice', 'si': r'\bdividendes?\b', 'derniere': True, 'motif': r"\bexercices? (?=[^.;]{0,50}\d)|\bclos(?:e|es)? (?:le|au)\b|\bcloture\b"},
    {'article': (COMMERCE, 'L223-26'), 'duree': (6, 'mois'), 'quoi': 'assemblée d’approbation des comptes', 'depart': 'clôture de l’exercice', 'si': r"\b(?:sarl|eurl|responsabilite limitee)\b", 'demande': r"\bcomptes?\b|assemblee", 'derniere': True, 'motif': r"\bexercices? (?=[^.;]{0,50}\d)|\bclos(?:e|es)? (?:le|au)\b|\bcloture\b"},
    {'article': (COMMERCE, 'R622-24'), 'duree': (2, 'mois'), 'quoi': 'déclaration de la créance', 'depart': 'publication du jugement d’ouverture', 'si': r"redressement judiciaire|liquidation judiciaire|sauvegarde", 'motif': r"\bbodacc\b|\bpubli\w+(?=[^.;]{0,80}(?:jugement|ouverture))|(?:jugement|ouverture)(?=[^.;]{0,80}\bpublie)"},
    {'article': ('Code civil', '1648'), 'duree': (24, 'mois'), 'quoi': 'action en garantie des vices cachés', 'depart': 'découverte du vice', 'si': r"vices? caches?", 'motif': r"\bdecouv\w+"},
    {'article': ('Code des procédures civiles d\'exécution', 'R211-11'), 'duree': (1, 'mois'), 'quoi': 'contestation de la saisie', 'depart': 'dénonciation de la saisie', 'proc': True, 'derniere': True, 'motif': r"denonc\w+(?=[^.;]{0,80}saisie)|saisie.attribution(?=[^.;]{0,100}denonc)"},
    {'article': (COMMERCE, 'L145-41'), 'duree': (1, 'mois'), 'quoi': 'régularisation après le commandement', 'depart': 'commandement', 'si': r"bail commercial|local commercial", 'motif': r"\bcommandement\b(?=[^.;]{0,60}(?:signifi|delivre|de payer|du \d|le \d))"},
    {'article': ('Loi 65-557', '42'), 'duree': (2, 'mois'), 'quoi': 'contestation de l’assemblée de copropriété', 'depart': 'notification du procès-verbal', 'si': r"copropriet", 'derniere': True, 'motif': r"notifi\w+(?=[^.;]{0,100}(?:proces.verbal|assemblee))|proces.verbal(?=[^.;]{0,100}(?:notifi|recu))"},
)


def _departs(regle, pieces):
    """{date} : les dates que les pièces donnent à l'évènement."""
    out = set()
    for p in pieces:
        t = _plat('%s \n %s' % (p.get('titre') or '', p.get('texte') or ''))
        ds = dates(t)
        for m in re.finditer(regle['motif'], t):
            fin = re.search(r'[;]|(?<=[a-z0-9]{3})\.\s(?=\S)', t[m.end():m.end() + 160]) if regle.get('derniere') else None
            borne = m.end() + (fin.start() if fin else 160)      # « M. X » ne finit pas la phrase
            suivantes = [d for d, a, _ in ds if m.start() <= a <= borne]
            if suivantes:
                out.add(max(suivantes) if regle.get('derniere') else suivantes[0])
        if regle.get('lettre') and re.search(regle['lettre'], t):      # la lettre elle-même : sa date, et celle de sa réception
            out |= {d for d, a, _ in ds if re.search(r"(?:,? le|date ?:|du) ?$", t[max(0, a - 8):a]) and a < 420 and not re.search(r"entretien.{0,20}$", t[max(0, a - 30):a])} if not out else set()
            out |= {d for d, a, _ in ds if re.search(r"(?:avis de reception|distribue|presentee?|recue?)\b[^.]{0,50}$", t[max(0, a - 70):a])}
    return out


def concernees(question, pieces):
    """[règle, {départs}] : ce que la demande et les pièces font partir."""
    q = _plat(question)
    contexte = q + ' ' + ' '.join(_plat('%s %s' % (p.get('titre') or '', p.get('texte') or '')) for p in pieces)
    out = []
    for r in REGLES:
        if r.get('si') and not re.search(r['si'], contexte) or r.get('sauf') and re.search(r['sauf'], contexte) or r.get('demande') and not re.search(r['demande'], q) or r.get('pas_demande') and re.search(r['pas_demande'], q):
            continue
        departs = _departs(r, pieces)
        if departs:
            out.append((r, departs))
    return out


def articles(question, pieces):
    """[(texte, numéro)] à lire d'abord : sans lui, l'échéance ne sera pas dite."""
    return [r['article'] for r, _ in concernees(question, pieces)]


def _lu(article, textes):
    num = re.sub(r'[^a-z0-9]', '', article[1].lower())
    code = _plat(article[0])
    for d in preuves(textes):
        ref = _plat(d.get('reference') or d.get('titre'))
        m = re.search(r'article\s+(\S+)', ref)
        if m and re.sub(r'[^a-z0-9]', '', m[1]) == num and (code in ref or code.split()[-1] in ref):
            return d
    return None


def calculer(question, pieces, textes, jour=None, limite=4):
    """[{'date', 'quoi', 'depart', 'duree', 'nom', 'report', 'article', 'passee'}] ; la plus proche d'abord. ``textes`` : ce qui a été lu."""
    jour, out = _date(jour) or dt.date.today(), []
    for r, departs in concernees(question, pieces):
        d = _lu(r['article'], textes)
        n, u = r['duree']
        if d is None or (n, u) not in durees(str(d.get('texte') or '')):      # la durée a changé, ou l'article n'est pas lu : rien n'est dit
            continue
        for depart in sorted(departs):
            fin = decaler(depart, n, 'mois' if u == 'mois' else 'jours')
            limite_utile = reporte(fin) if r.get('proc') else fin
            if (jour - limite_utile).days > 370:
                continue
            out.append({'date': fin, 'report': limite_utile if limite_utile != fin else None, 'quoi': r['quoi'], 'depart': depart, 'nom': r['depart'], 'duree': _dire_duree(n, u),
                        'article': 'article %s, %s' % (r['article'][1], r['article'][0]), 'passee': limite_utile < jour})
    return sorted(out, key=lambda x: (x['passee'], x['date']))[:limite]


def lignes(echeances, tr=lambda x: x):
    """Pour l'avocat seul."""
    out = []
    for x in echeances:
        quand = '%s %s' % (JOURS[x['date'].weekday()], dire(x['date']))
        if x['report']:
            quand += ' ' + tr('(reporté au %s)') % ('%s %s' % (JOURS[x['report'].weekday()], dire(x['report'])))
        modele = 'Échéance dépassée, sauf interruption : %s, le %s (%s après le %s, %s ; %s).' if x['passee'] else 'Échéance à ne pas manquer : %s, le %s (%s après le %s, %s ; %s). Confirmez le point de départ.'
        out.append(tr(modele) % (tr(x['quoi']), quand, x['duree'], dire(x['depart']), tr(x['nom']), x['article']))
    return out
