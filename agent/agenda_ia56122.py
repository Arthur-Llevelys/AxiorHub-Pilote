"""5.6.122 (lot AGD, cahier 5.6.122 § 00) : « inscris dans mon agenda … » — l'assistant inscrit vraiment l'événement.

Signalement de l'avocat (2026-12-13) : à la demande « inscris dans mon agenda l'événement d'envoyer les pièces … », le panneau de
l'assistant lançait une mission de RECHERCHE qui lisait l'agenda et rendait la liste brute des événements (« le modèle d'IA est occupé
ou trop lent… »), ou le modèle local répondait qu'il n'avait « aucun outil d'agenda » ; aucun événement n'était créé, même avec un gros
modèle.

Ici, sans aucun appel au modèle (le plus petit modèle local suffit donc, et même aucun) :
- AGD1 ``intention`` : la demande d'inscription (« inscris / ajoute / note / programme … dans mon agenda », « fixe un rendez-vous … » ;
  aussi en allemand, anglais et espagnol) est reconnue par des règles, AVANT la mission ; une question sur l'agenda (« qu'ai-je demain ? »)
  n'en est pas une ;
- AGD2 ``proposer`` : titre, date (absolue, relative ou proposée : prochain jour ouvré, annoncée « à vérifier »), heure, durée, lieu, notes
  (la demande entière), dossier (celui choisi dans le panneau, sinon un dossier visible dont le nom figure dans la demande), agendas où
  l'on peut écrire (Agenda personnel local et calendriers en ligne inscriptibles du compte) ;
- AGD4 suites proposées (courriel, lettre recommandée, frais à refacturer) : de simples instructions remises dans la zone de saisie, jamais
  une action faite sans geste.
Rien n'est écrit ici : l'inscription passe par la route existante ``m5689/agenda/evenements`` (``agenda5697.creer`` : CSRF, droit
« Gérer l'agenda », dossier visible, clé d'idempotence, calendrier inscriptible vérifié) ; l'annulation d'un événement local par
``m5634/agenda/annuler`` (conservé dans l'historique). Journal d'audit : ni la demande, ni le titre.
"""
from datetime import date, timedelta
import json
import re
import unicodedata

from .common import Stop

PREFIXE = 'm56122/agenda-ia/'
ROLES = ('administrateur', 'avocat', 'assistant')
ROUTES_POST = ('proposer',)
TEXTE_MAX = 4000
TITRE_MAX = 120
DUREE_DEFAUT = 30
HEURE_PROPOSEE = '09:00'
STATUTS = {'role_insuffisant': '403 Forbidden', 'origine_ou_csrf_refuse': '403 Forbidden', 'route_inconnue': '404 Not Found'}
MESSAGES = {'texte_vide': 'Écrivez d’abord votre demande.', 'texte_trop_long': 'Demande trop longue pour une inscription à l’agenda.',
            'role_insuffisant': 'Votre rôle ne permet pas cette action.', 'route_inconnue': 'Action inconnue.'}


_APOS = {'\u2019': "'", '\u2018': "'", '`': "'", '\u00b4': "'", '\u2013': '-', '\u2014': '-', '\u00a0': ' ', '\u202f': ' '}


def _meme(texte):
    """Minuscules sans accents, MÊME LONGUEUR que le texte (un caractère pour un caractère) : les positions trouvées valent pour le texte
    affiché. Pour reconnaître, jamais pour afficher."""
    out = []
    for c in str(texte or ''):
        c = _APOS.get(c, c)
        n = unicodedata.normalize('NFKD', c).encode('ascii', 'ignore').decode('ascii').lower()
        out.append(n[0] if n else ' ')
    return ''.join(out)


def _plat(texte):
    return re.sub(r'\s+', ' ', _meme(texte)).strip()


# ------------------------------------------------------------------------------------------------ AGD1 : intention
_LIEU_AGENDA = r"(?:dans|sur|a|en|au|aux)\s+(?:mon|ma|mes|l'|le|la|notre|nos|votre|vos|ton|ta)\s*(?:agenda|calendrier|planning|emploi du temps)"
_VERBES_FR = (r"inscri(?:s|re|vez|vons)|ajoute(?:r|z)?|rajoute(?:r|z)?|note(?:r|z)?|mets|mettez|mettre|met|place(?:r|z)?|programme(?:r|z)?|"
              r"planifie(?:r|z)?|cale(?:r|z)?|bloque(?:r|z)?|enregistre(?:r|z)?|cree(?:r|z)?|reserve(?:r|z)?|porte(?:r|z)?|fixe(?:r|z)?|"
              r"prevois|prevoir|prevoyez|rappelle-moi|rappelle moi")
INTENTION_FR = re.compile(r"\b(?:" + _VERBES_FR + r")\b[^.?!\n]{0,160}?" + _LIEU_AGENDA + r"\b")
INTENTION_FR_INV = re.compile(r"\b(?:a|pour)\s+(?:inscrire|ajouter|noter|mettre|programmer|planifier)\s+" + _LIEU_AGENDA + r"\b")
OBJET_FR = re.compile(r"^(?:merci de |peux-tu |pourrais-tu |pouvez-vous |veuillez |stp |svp )?(?:" + _VERBES_FR +
                      r")\b(?:\s+(?:moi|nous))?\s+(?:un|une|le|la|l'|mon|ma|notre)?\s*(?:nouveau |nouvel |nouvelle )?"
                      r"(?:rendez-vous|rendez vous|rdv|reunion|evenement|audience|rappel|creneau|visio|conference telephonique|appel)\b")
INTENTION_DE = re.compile(r"\b(?:trag\w*|eintrag\w*|fug\w*|hinzufug\w*|setz\w*|notier\w*|plan\w*|vermerk\w*|leg\w*)\b[^.?!\n]{0,160}?"
                          r"\b(?:in|im|zu|zum|ins)\s+(?:meinen|meinem|meine|den|dem|unseren|unserem|ihren|ihrem)?\s*(?:termin)?kalender\b")
INTENTION_EN = re.compile(r"\b(?:add|put|schedule|book|enter|note|create|set up|block|pencil)\b[^.?!\n]{0,160}?"
                          r"\b(?:to|in|on|into)\s+(?:my|the|our|your)\s+(?:calendar|agenda|diary|schedule)\b")
INTENTION_ES = re.compile(r"\b(?:anota\w*|apunta\w*|anade\w*|agrega\w*|pon|ponga\w*|programa\w*|agenda\w*|inscribe\w*|crea\w*|registra\w*|"
                          r"reserva\w*|bloquea\w*)\b[^.?!\n]{0,160}?\b(?:en|a)\s+(?:mi|la|el|nuestra|nuestro|su|tu)\s+(?:agenda|calendario)\b")
QUESTION = re.compile(r"^(?:qu'?est-ce|qu'ai|qu'y a|quels?|quelles?|ai-je|y a-t-il|est-ce|combien|quand|ou|what|when|which|do i|is there|"
                      r"was|wann|welche|habe ich|que tengo|cuando|cuales|tengo)\b")


def intention(texte):
    """Vrai si la demande est d'INSCRIRE quelque chose dans l'agenda (et non de le consulter)."""
    t = _plat(texte)
    if not t or len(t) > TEXTE_MAX:
        return False
    if t.endswith('?') and QUESTION.search(t):   # « est-ce inscrit dans mon agenda ? », « qu'ai-je dans mon agenda ? »
        return False
    return bool(INTENTION_FR.search(t) or INTENTION_FR_INV.search(t) or OBJET_FR.search(t) or INTENTION_DE.search(t)
                or INTENTION_EN.search(t) or INTENTION_ES.search(t))


# ------------------------------------------------------------------------------------------------ AGD2 : dates, heures, durée
MOIS = {'janvier': 1, 'janv': 1, 'fevrier': 2, 'fevr': 2, 'fev': 2, 'mars': 3, 'avril': 4, 'avr': 4, 'mai': 5, 'juin': 6, 'juillet': 7,
        'juil': 7, 'aout': 8, 'septembre': 9, 'sept': 9, 'octobre': 10, 'oct': 10, 'novembre': 11, 'nov': 11, 'decembre': 12, 'dec': 12,
        'january': 1, 'february': 2, 'march': 3, 'april': 4, 'may': 5, 'june': 6, 'july': 7, 'august': 8, 'september': 9, 'october': 10,
        'november': 11, 'december': 12, 'januar': 1, 'februar': 2, 'marz': 3, 'juni': 6, 'juli': 7, 'oktober': 10, 'dezember': 12,
        'enero': 1, 'febrero': 2, 'marzo': 3, 'abril': 4, 'mayo': 5, 'junio': 6, 'julio': 7, 'agosto': 8, 'septiembre': 9, 'octubre': 10,
        'noviembre': 11, 'diciembre': 12}
JOURS = {'lundi': 0, 'mardi': 1, 'mercredi': 2, 'jeudi': 3, 'vendredi': 4, 'samedi': 5, 'dimanche': 6,
         'monday': 0, 'tuesday': 1, 'wednesday': 2, 'thursday': 3, 'friday': 4, 'saturday': 5, 'sunday': 6,
         'montag': 0, 'dienstag': 1, 'mittwoch': 2, 'donnerstag': 3, 'freitag': 4, 'samstag': 5, 'sonntag': 6,
         'lunes': 0, 'martes': 1, 'miercoles': 2, 'jueves': 3, 'viernes': 4, 'sabado': 5, 'domingo': 6}
NOMBRES = {'un': 1, 'une': 1, 'deux': 2, 'trois': 3, 'quatre': 4, 'cinq': 5, 'six': 6, 'sept': 7, 'huit': 8, 'neuf': 9, 'dix': 10,
           'quinze': 15, 'vingt': 20, 'trente': 30, 'a': 1, 'an': 1, 'one': 1, 'two': 2, 'three': 3, 'ein': 1, 'eine': 1, 'zwei': 2, 'drei': 3,
           'uno': 1, 'una': 1, 'dos': 2, 'tres': 3}
_MOIS_RE = '|'.join(sorted(MOIS, key=len, reverse=True))
_JOURS_RE = '|'.join(sorted(JOURS, key=len, reverse=True))
_NOMBRE_RE = r'\d{1,3}|' + '|'.join(sorted(NOMBRES, key=len, reverse=True))
D_ISO = re.compile(r'\b(20\d{2})-(\d{1,2})-(\d{1,2})\b')
D_NUM = re.compile(r'\b(\d{1,2})[/.](\d{1,2})(?:[/.](\d{2,4}))?\b')
D_TEXTE = re.compile(r'\b(?:(?:' + _JOURS_RE + r')\s+)?(1er|\d{1,2})(?:er|e)?\s+(?:de\s+)?(' + _MOIS_RE + r')\.?(?:\s+(?:de\s+)?(20\d{2}))?\b')
D_TEXTE_EN = re.compile(r'\b(' + _MOIS_RE + r')\s+(\d{1,2})(?:st|nd|rd|th)?(?:,?\s+(20\d{2}))?\b')
D_RELATIF = re.compile(r"\b(apres-demain|apres demain|aujourd'hui|aujourdhui|ce soir|demain|uebermorgen|ubermorgen|morgen|heute|"
                       r"day after tomorrow|tomorrow|today|tonight|pasado manana|manana|hoy|esta tarde)\b")
D_DANS = re.compile(r'\b(?:dans|sous|d\'ici|in|en|binnen)\s+(' + _NOMBRE_RE + r')\s+(jours?|semaines?|mois|days?|weeks?|months?|tagen?|wochen?|'
                    r'monaten?|dias?|semanas?|meses)\b')
D_SEMAINE = re.compile(r'\b(?:la semaine prochaine|semaine prochaine|next week|nachste woche|naechste woche|la semana que viene|la proxima semana)\b')
D_JOUR = re.compile(r'\b(?:(?:ce|cette|next|nachsten|naechsten|am|el|on|le)\s+)?(' + _JOURS_RE + r')\b(\s+(?:prochain|qui vient|next|que viene))?')
H_PLAGE = re.compile(r'\b(?:de|from|von|desde|entre)\s+(\d{1,2})\s*(?:h|:|heures?|uhr)\s*(\d{2})?\s*(?:a|à|-|to|bis|hasta|et)\s*(\d{1,2})\s*(?:h|:|heures?|uhr)\s*(\d{2})?')
H_SIMPLE = re.compile(r'(?<![\d/.])(\d{1,2})\s*(?:h|:|heures?\b|uhr\b)\s*(\d{2})?(?![\d/])')
H_AMPM = re.compile(r'\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b')
H_MIDI = re.compile(r'\b(midi|noon|mittag|mediodia)\b')
DUREE = re.compile(r'\b(?:pendant|durant|duree(?: de)?|for|fur|durante|sur)\s+(\d{1,2})\s*(?:h|heures?|hours?|stunden?|horas?)\s*(\d{2})?'
                   r'|\b(?:pendant|durant|duree(?: de)?|for|fur|durante)\s+(\d{1,3})\s*(?:min|minutes?|minuten|minutos?)\b')
LIEU = re.compile(r"\b(?:lieu|adresse|place|ort|lugar)\s*:\s*([^\n;]{3,160})", re.I)


def _annee_pour(jour_mois, aujourd_hui):
    """Une date sans année est la prochaine occurrence (aujourd'hui compris)."""
    mois, jour = jour_mois
    for annee in (aujourd_hui.year, aujourd_hui.year + 1):
        try:
            d = date(annee, mois, jour)
        except ValueError:
            continue
        if d >= aujourd_hui:
            return d
    return None


def _nombre(valeur):
    v = str(valeur)
    return int(v) if v.isdigit() else NOMBRES.get(v, 0)


def _dates(t, aujourd_hui):
    """(date, plage de texte reconnue) ; None si aucune date n'est écrite."""
    m = D_ISO.search(t)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3))), m.span()
        except ValueError:
            pass
    m = D_TEXTE.search(t)
    if m:
        jour = 1 if m.group(1) == '1er' else int(m.group(1))
        mois = MOIS[m.group(2)]
        try:
            d = date(int(m.group(3)), mois, jour) if m.group(3) else _annee_pour((mois, jour), aujourd_hui)
        except ValueError:
            d = None
        if d:
            return d, m.span()
    m = D_TEXTE_EN.search(t)
    if m:
        try:
            mois, jour = MOIS[m.group(1)], int(m.group(2))
            d = date(int(m.group(3)), mois, jour) if m.group(3) else _annee_pour((mois, jour), aujourd_hui)
        except ValueError:
            d = None
        if d:
            return d, m.span()
    for m in D_NUM.finditer(t):
        jour, mois = int(m.group(1)), int(m.group(2))
        if not (1 <= jour <= 31 and 1 <= mois <= 12):
            continue
        annee = m.group(3)
        try:
            if annee:
                annee = int(annee) + (2000 if len(annee) == 2 else 0)
                d = date(annee, mois, jour)
            else:
                d = _annee_pour((mois, jour), aujourd_hui)
        except ValueError:
            d = None
        if d:
            return d, m.span()
    m = D_RELATIF.search(t)
    if m:
        mot = m.group(1)
        if mot in ('apres-demain', 'apres demain', 'uebermorgen', 'ubermorgen', 'day after tomorrow', 'pasado manana'):
            return aujourd_hui + timedelta(days=2), m.span()
        if mot in ('demain', 'morgen', 'tomorrow', 'manana'):
            return aujourd_hui + timedelta(days=1), m.span()
        return aujourd_hui, m.span()
    m = D_DANS.search(t)
    if m:
        n, unite = _nombre(m.group(1)), m.group(2)
        if n:
            if unite.startswith(('sem', 'week', 'woch')):
                return aujourd_hui + timedelta(days=7 * n), m.span()
            if unite.startswith(('mois', 'month', 'monat', 'mes')):
                mois = aujourd_hui.month - 1 + n
                annee, mois = aujourd_hui.year + mois // 12, mois % 12 + 1
                jour = min(aujourd_hui.day, [31, 29 if annee % 4 == 0 and (annee % 100 or annee % 400 == 0) else 28, 31, 30, 31, 30, 31, 31, 30,
                                             31, 30, 31][mois - 1])
                return date(annee, mois, jour), m.span()
            return aujourd_hui + timedelta(days=n), m.span()
    m = D_SEMAINE.search(t)
    if m:
        return aujourd_hui + timedelta(days=7 - aujourd_hui.weekday()), m.span()
    m = D_JOUR.search(t)
    if m:
        ecart = (JOURS[m.group(1)] - aujourd_hui.weekday()) % 7 or 7     # le jour nommé est toujours à venir
        return aujourd_hui + timedelta(days=ecart), m.span()
    return None


def _heures(t):
    """(début « HH:MM », fin « HH:MM » ou '', plages reconnues)."""
    m = H_PLAGE.search(t)
    if m:
        a, b = (int(m.group(1)), int(m.group(2) or 0)), (int(m.group(3)), int(m.group(4) or 0))
        if a[0] < 24 and b[0] < 24 and a[1] < 60 and b[1] < 60 and b > a:
            return '%02d:%02d' % a, '%02d:%02d' % b, [m.span()]
    m = H_AMPM.search(t)
    if m:
        h = int(m.group(1)) % 12 + (12 if m.group(3) == 'pm' else 0)
        if h < 24:
            return '%02d:%02d' % (h, int(m.group(2) or 0)), '', [m.span()]
    for m in H_SIMPLE.finditer(t):
        h, mn = int(m.group(1)), int(m.group(2) or 0)
        avant = t[max(0, m.start() - 12):m.start()]
        if re.search(r'(?:pendant|durant|duree|duree de|for|fur|durante|sur)\s*$', avant):
            continue        # « pendant 2 h » est une durée
        if h < 24 and mn < 60:
            return '%02d:%02d' % (h, mn), '', [m.span()]
    m = H_MIDI.search(t)
    if m:
        return '12:00', '', [m.span()]
    return '', '', []


def _duree(t):
    m = DUREE.search(t)
    if not m:
        return 0, None
    if m.group(3):
        return int(m.group(3)), m.span()
    return int(m.group(1)) * 60 + int(m.group(2) or 0), m.span()


def jour_ouvre_suivant(desk, aujourd_hui):
    """Prochain jour ouvré après aujourd'hui (week-ends et jours fériés du droit du cabinet écartés)."""
    try:
        from .creneaux56119 import _feries
        feries = _feries(aujourd_hui, aujourd_hui + timedelta(days=40), desk)
    except Exception:   # noqa: BLE001 — calendrier des fériés illisible : week-ends seulement
        feries = set()
    d = aujourd_hui + timedelta(days=1)
    while d.weekday() >= 5 or d in feries:
        d += timedelta(days=1)
    return d


# ------------------------------------------------------------------------------------------------ titre et suites
_COMMANDE_FR = re.compile(r"^\s*(?:merci de |peux-tu |pourrais-tu |pouvez-vous |veuillez |stp |svp )?(?:" + _VERBES_FR + r")\b(?:\s+(?:moi|nous))?"
                          r"(?:\s+" + _LIEU_AGENDA + r")?\s*", re.I)
_LIEU_SEUL = re.compile(r"\s*" + _LIEU_AGENDA + r"\s*", re.I)
_TETE_TITRE = re.compile(r"^(?:\s|:|,|-|l'|le |la |les |un |une |que |qu'|de |d'|du |des |pour |afin de |um |a las |las |at |on |am |el |a |à |vers |des |"
                         r"(?:nouvel |nouveau |nouvelle )?(?:evenement|evenements|entree|ligne|tache|echeance)\s+(?:de |d'|du |pour |:)|"
                         r"il faut |je dois |nous devons |on doit )+", re.I)
_COMMANDE_AUTRES = re.compile(r"^\s*(?:please |bitte |por favor )?(?:add|put|schedule|book|enter|note|create|set up|block|pencil in|pencil|"
                              r"trag\w*|eintrag\w*|fug\w*|hinzufug\w*|setz\w*|notier\w*|plan\w*|vermerk\w*|leg\w*|"
                              r"anota\w*|apunta\w*|anade\w*|agrega\w*|pon|ponga\w*|programa\w*|agenda\w*|inscribe\w*|crea\w*|registra\w*|"
                              r"reserva\w*|bloquea\w*)\b\s*", re.I)
_LIEU_AUTRES = re.compile(r"\s*\b(?:(?:to|in|on|into)\s+(?:my|the|our|your)\s+(?:calendar|agenda|diary|schedule)|"
                          r"(?:in|im|zu|zum|ins)\s+(?:meinen|meinem|meine|den|dem|unseren|unserem|ihren|ihrem)?\s*(?:termin)?kalender(?:\s+(?:ein|hinzu))?|"
                          r"(?:en|a)\s+(?:mi|la|el|nuestra|nuestro|su|tu)\s+(?:agenda|calendario))\b\s*", re.I)
_COUPURES = re.compile(r"(?:(?<!\b[a-z])(?<!\bmme)(?<!\bme)(?<!\bmm)(?<!\bdr)(?<!\bcf)(?<!\bart)(?<!\bno)\.(?:\s|$)|[?!]|;|\n|\s+en\s+(?:re)?factur|\s+et\s+(?:re)?factur|\s+(?:en|et)\s+refactur|\s+refactur|\s+via\s+|\s+-\s+|"
                       r"\s+(?:adresse|courriel|e-?mail)\s*:)", re.I)
COURRIEL = re.compile(r"\b(?:e-?\s?mails?|courriels?|mails?|par messagerie)\b", re.I)
POSTE = re.compile(r"\b(?:lrar|lr/ar|recommandee?s?|voie postale|courrier postal|par la poste|lettre)\b", re.I)
FRAIS = re.compile(r"\b(?:refactur\w*|frais postaux|frais d'envoi|frais de port|debours|affranchissement)\b", re.I)
MONTANT = re.compile(r'(\d+(?:[.,]\d{1,2})?)\s*(?:€|eur\b|euros?\b)', re.I)


_FIN_VIDE = re.compile(r"(?:\s+|^)(?:le|la|les|du|au|aux|a|pour|vers|de|d'|des|dès|des le|on|at|am|um|el|en|ce|cette|prochain|à|a las|las|ein|hinzu|,|:|-)\s*$", re.I)


def titre_de(texte, plages=()):
    """Titre court tiré de la demande, sans la commande (« inscris dans mon agenda… »), sans les dates et heures lues (``plages`` :
    positions dans le texte aux espaces réduits) ni les précisions d'envoi ou de facturation."""
    brut = re.sub(r'\s+', ' ', str(texte or '')).strip()
    if plages:
        liste = list(brut)
        for a, b in plages:
            liste[a:b] = [' '] * (b - a)
        brut = ''.join(liste)
    meme = _meme(brut)
    debut, fin = 0, len(brut)
    m = _COMMANDE_FR.match(meme)
    if m and m.end() > 0:
        debut = m.end()
    else:
        m = _COMMANDE_AUTRES.match(meme)
        if m and m.end() > 0:
            debut = m.end()
    lieu = _LIEU_SEUL.search(meme, debut) or _LIEU_AUTRES.search(meme, debut)
    trou = None
    if lieu and lieu.start() - debut < 80:     # « … l'envoi des pièces dans mon agenda » : le lieu est retiré, la suite gardée
        trou = lieu.span()
    corps = brut[debut:trou[0]] + ' ' + brut[trou[1]:] if trou else brut[debut:]
    corps = re.sub(r'\s+', ' ', corps).strip()
    tete = _TETE_TITRE.match(_meme(corps))
    if tete:
        corps = corps[tete.end():]
    coupe = _COUPURES.search(_meme(corps))
    if coupe and coupe.start() >= 8:
        corps = corps[:coupe.start()]
    corps = corps.strip(' .,:;-?!')
    for _i in range(4):
        corps = _FIN_VIDE.sub('', corps).strip(' .,:;-?!')
    if len(corps) > TITRE_MAX:
        coupe = corps.rfind(' ', 40, TITRE_MAX)
        corps = corps[:coupe if coupe > 0 else TITRE_MAX].rstrip(' ,;:-') + '…'
    if len(corps) < 2:
        return 'Rappel'
    return corps[0].upper() + corps[1:]


def suites(texte, titre):
    """AGD4 : instructions proposées après l'inscription ; rien n'est fait sans geste."""
    plat = _plat(texte)
    out = []
    if COURRIEL.search(plat):
        out.append({'type': 'courriel', 'libelle': 'Préparer le courriel', 'instruction': 'Prépare le courriel pour : %s' % titre})
    if POSTE.search(plat):
        out.append({'type': 'lettre', 'libelle': 'Préparer la lettre recommandée', 'instruction': 'Prépare la lettre recommandée avec accusé de réception pour : %s' % titre})
    if FRAIS.search(plat):
        montant = MONTANT.search(str(texte or ''))
        somme = (montant.group(1).replace('.', ',') + ' €') if montant else ''
        out.append({'type': 'frais', 'libelle': 'Noter le frais à refacturer' + (' (%s)' % somme if somme else ''),
                    'instruction': 'Note au dossier un frais à refacturer au client%s : frais postaux pour « %s ».' % ((' de ' + somme) if somme else '', titre)})
    return out


RENCONTRE = re.compile(r"\b(?:rendez-vous|rendez vous|rdv|reunion|entretien|visio|meeting|call|appointment|termin|treffen|besprechung|reunion|cita)\b")


def nature_de(texte):
    """« Rendez-vous » pour une rencontre, « Autre » pour une chose à faire (envoi, relance, dépôt)."""
    return 'rendez_vous' if RENCONTRE.search(_plat(texte)) else 'autre'


# ------------------------------------------------------------------------------------------------ dossier et agendas
def _dossier(desk, acteur, choisi, texte):
    """Dossier choisi dans le panneau (s'il est visible), sinon le seul dossier visible dont le client ou le nom figure dans la demande."""
    from .acces5697 import acteur_de, peut_lire_dossier
    from .common import load_matters, matter_display
    a = acteur_de(acteur)
    try:
        fiches = load_matters(desk.c)
    except Exception:   # noqa: BLE001 — liste des dossiers illisible : sans dossier
        return '', ''
    choisi = str(choisi or '').strip()
    if choisi:
        fiche = next((m for m in fiches if str(m.get('id')) == choisi), None)
        if fiche is not None and peut_lire_dossier(desk, a, choisi):
            return choisi, matter_display(fiche)[:160]
        return '', ''
    plat = ' ' + _plat(texte) + ' '
    trouves = []
    for m in fiches:
        noms = {_plat(m.get('client_name') or ''), _plat(m.get('name') or '')}
        if any(len(n) >= 3 and re.search(r'(?<![a-z0-9])' + re.escape(n) + r'(?![a-z0-9])', plat) for n in noms if n):
            trouves.append(m)
        if len(trouves) > 1:
            return '', ''
    if len(trouves) == 1 and peut_lire_dossier(desk, a, str(trouves[0].get('id'))):
        return str(trouves[0]['id']), matter_display(trouves[0])[:160]
    return '', ''


def calendriers(desk, owner):
    """Agendas où l'on peut écrire : l'Agenda personnel (local) et les calendriers en ligne inscriptibles du compte ; défaut : le premier
    calendrier en ligne inscriptible (là où l'avocat lit son agenda), sinon l'agenda local."""
    out = []
    try:
        from .calendriers5697 import cibles
        for c in cibles(desk, owner):
            if c.get('ecriture'):
                out.append({'id': c['id'], 'libelle': '%s (en ligne)' % (c.get('libelle') or 'Calendrier'), 'local': False})
    except Exception:   # noqa: BLE001 — calendriers en ligne illisibles : l'agenda local reste possible
        pass
    out.append({'id': 'local', 'libelle': 'Agenda personnel (local)', 'local': True})
    return out, out[0]['id']


def _aujourd_hui(desk, owner):
    try:
        from .acces5683 import today_of
        return today_of(desk, owner)[0]
    except Exception:   # noqa: BLE001
        return date.today()


def proposer(desk, acteur, data, aujourd_hui=None):
    """Proposition d'événement (aucun effet). ``{'agenda': False}`` quand la demande n'est pas une inscription."""
    owner = acteur[0]
    texte = str(data.get('texte') or '').strip()
    if not texte:
        raise Stop('texte_vide')
    if len(texte) > TEXTE_MAX:
        raise Stop('texte_trop_long')
    if not intention(texte):
        return {'agenda': False}
    jour = aujourd_hui or _aujourd_hui(desk, owner)
    plat = _meme(re.sub(r'\s+', ' ', texte).strip())     # même longueur que le texte aux espaces réduits : positions utilisables pour le titre
    trouve = _dates(plat, jour)
    debut, fin, plages_h = _heures(plat)
    minutes, _plage_d = _duree(plat)
    a_verifier = []
    if trouve:
        le_jour = trouve[0]
        if le_jour < jour:
            a_verifier.append('La date lue est passée : vérifiez-la.')
    else:
        le_jour = jour_ouvre_suivant(desk, jour)
        a_verifier.append('Aucune date dans la demande : le prochain jour ouvré est proposé, modifiez-le si besoin.')
    journee = False
    if not debut:
        debut = HEURE_PROPOSEE
        a_verifier.append('Aucune heure dans la demande : %s est proposé.' % HEURE_PROPOSEE.replace(':', ' h '))
    if fin:
        h1, m1 = map(int, debut.split(':'))
        h2, m2 = map(int, fin.split(':'))
        minutes = (h2 * 60 + m2) - (h1 * 60 + m1)
    if not 5 <= minutes <= 1440:
        minutes = DUREE_DEFAUT
    titre = titre_de(texte, [p for p in [trouve[1] if trouve else None] + plages_h + [_plage_d] if p])
    lieu = LIEU.search(texte)
    dossier, nom_dossier = _dossier(desk, acteur, data.get('dossier'), texte)
    cals, defaut = calendriers(desk, owner)
    desk.audit('agenda_ia56122_propose', {'date_lue': bool(trouve), 'heure_lue': bool(plages_h), 'dossier': dossier, 'calendrier': defaut})
    return {'agenda': True,
            'proposition': {'titre': titre, 'date': le_jour.isoformat(), 'heure': debut, 'duree_minutes': minutes, 'journee_entiere': journee,
                            'lieu': lieu.group(1).strip()[:200] if lieu else '', 'notes': texte[:2000], 'dossier': dossier,
                            'dossier_libelle': nom_dossier, 'calendrier': defaut, 'nature': nature_de(texte)},
            'date_lue': bool(trouve), 'heure_lue': bool(plages_h), 'a_verifier': a_verifier, 'calendriers': cals,
            'suites': suites(texte, titre), 'aujourd_hui': jour.isoformat(),
            'message': 'Vérifiez l’événement puis inscrivez-le : rien n’est enregistré avant votre clic.'}


# ================================================================================================ routes
def allowed(role, method, api):
    route = str(api or '').split('?', 1)[0]
    route = route[len(PREFIXE):] if route.startswith(PREFIXE) else ''
    return method == 'POST' and role in ROLES and route in ROUTES_POST


def _out(valeur, status='200 OK'):
    return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(valeur, ensure_ascii=False, default=str),
            'headers': [('Cache-Control', 'private, no-store')]}


def api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor
    try:
        owner, role = actor(env)
        route = str(name or '')[len(PREFIXE):].split('?', 1)[0] if str(name or '').startswith(PREFIXE) else ''
        if not allowed(role, method, PREFIXE + route):
            raise Stop('role_insuffisant' if route in ROUTES_POST else 'route_inconnue')
        from .web440 import check_post
        data = check_post(env, auth)
        return _out(proposer(desk, (owner, role), data))
    except Stop as erreur:
        code = str(erreur).split(':')[0]
        return _out({'error': code, 'message': MESSAGES.get(code) or 'La demande n’a pas pu être préparée.'}, STATUTS.get(code, '400 Bad Request'))


def script_html(prefix):
    from html import escape
    return '<script defer src="%s/static/v56122-agenda-ia.js"></script>' % escape(prefix, quote=True)


