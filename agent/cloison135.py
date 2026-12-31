"""5.6.135 — deux espaces de travail. L'analyse lit tout le dossier ; la rédaction d'un écrit destiné à un tiers ne reçoit que ce qui peut sortir.

Une phrase des notes du client ou du cabinet reste retenue tant que rien n'établit qu'elle peut être dite. L'IA désigne celles qui peuvent l'être ; le programme garde le dernier mot :
une phrase confiée, un plafond ou une somme connue de nous seuls ne passe pas, quoi que l'IA réponde. La confidence n'est donc plus retirée après coup : le rédacteur ne l'a jamais lue."""
import re

MAX_PHRASES, MAX_CONSIGNES = 90, 6
SCHEMA = {'type': 'object', 'required': ['communicables', 'consignes'], 'properties': {
    'communicables': {'type': 'array', 'items': {'type': 'integer'}},
    'consignes': {'type': 'array', 'maxItems': MAX_CONSIGNES, 'items': {'type': 'object', 'required': ['numero', 'consigne'], 'properties': {
        'numero': {'type': 'integer'}, 'consigne': {'type': 'string'}}}}}}


def concerne(consigne, pieces):
    """Faut-il deux espaces ? Oui dès qu'un écrit part à un tiers et que le dossier contient une note interne. Une note séparée demandée dans le même travail doit pouvoir tout dire."""
    from . import controles134 as R
    return bool(R.pour_un_tiers(consigne) and not R._NOTE_DEMANDEE.search(str(consigne)) and partager(pieces, consigne)[0])      # noqa: SLF001


def partager(pieces, consigne=''):
    """Comme ``controles134.partager`` ; le message du client à son avocat, même sans le mot « confidentiel », est trié phrase par phrase lui aussi."""
    from . import controles134 as R
    from .sortie135 import confiee
    a_lui = [p for p in pieces if not p.get('ouverte') and not p.get('reservee') and confiee(p, consigne)]
    internes, connues = R.partager([p for p in pieces if p not in a_lui])
    return internes + a_lui, connues


def phrases(pieces, consigne=''):
    """[{'numero', 'piece', 'texte', 'tue'}] des notes internes. ``tue`` : confiée ou chiffrée par le seul client ; aucune réponse de l'IA ne l'ouvre."""
    from . import controles134 as R
    from .fiabilite135 import valeurs
    internes, connues = partager(pieces, consigne)
    dits = valeurs(' '.join('%s %s' % (p.get('titre') or '', p.get('texte') or '') for p in connues))
    out = []
    for p in internes:
        siennes = R._phrases(p.get('texte'))      # noqa: SLF001
        confiees = set(R._confidences(p.get('texte'), p.get('titre')))      # noqa: SLF001
        for x in siennes:
            limite = bool(_LIMITE.search(x) and valeurs(x) - dits)
            out.append({'numero': len(out) + 1, 'piece': p, 'texte': x, 'tue': x in confiees or limite or bool(R._LIGNE_ENTETE.search(x))})      # noqa: SLF001
    return out


_LIMITE = re.compile(r"\b(?:maximum|minimum|plafond|plancher|limite|au plus|au moins|jusqu.[àa]|pas (?:plus|moins)|d[ée]passer|descendre|monter|au pire|budget)\b", re.I)


def invite(consigne, liste):
    return ('Consigne de l’avocat :\n%s\n\nPHRASES DES NOTES INTERNES (client ou cabinet) :\n%s\n\n'
            'Un écrit va partir à un tiers. Il faut séparer ce qui peut y figurer de ce qui doit rester au cabinet.\n'
            '- « communicables » : les numéros des phrases dont le contenu peut être dit à ce tiers : identité et adresse utiles à l’acte, faits que l’écrit a pour objet d’exposer (contrat, prestation, livraison, impayé, dates et montants dus), '
            'demande que le client adresse au tiers.\n'
            '- Ne mets jamais dans « communicables » : limite de négociation, crainte, santé, situation financière, projet, doute, aveu, preuve manquante, avis du client sur le tribunal ou sur le droit, remarque faite à l’avocat. En cas de doute, ne la mets pas.\n'
            '- « consignes » : pour une phrase non communicable qui impose quelque chose au document, ce que le document doit faire ou ne pas faire, en quinze mots au plus, sans la raison, sans chiffre et sans rien révéler '
            '(exemple : « Ne proposer aucun échéancier »). Sinon, liste vide.' % (consigne, '\n'.join('%d. %s' % (x['numero'], x['texte']) for x in liste)))


_JOUR_MOIS = re.compile(r"\b(lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche) (\d{1,2})(er)? (janvier|f[ée]vrier|mars|avril|mai|juin|juillet|ao[ûu]t|septembre|octobre|novembre|d[ée]cembre)\b(?! \d{4})", re.I)


def _avec_annee(texte, piece):
    """« lundi 11 janvier » écrit dans un message du 28 décembre 2026 : l'en-tête reste au cabinet, l'année part avec le fait. Seulement si le jour de la semaine le confirme."""
    import datetime as dt
    from .delais135 import dates
    dits = dates(str(piece.get('titre') or '')) or dates(str(piece.get('texte') or '')[:400])
    if not dits:
        return texte
    envoi, mois = dits[0][0], ('jan', 'fev', 'mar', 'avr', 'mai', 'juin', 'juil', 'aou', 'sep', 'oct', 'nov', 'dec')
    jours = ('lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi', 'dimanche')

    def dire(m):
        nom = m[4].lower().replace('é', 'e').replace('û', 'u')
        n = next(i for i, x in enumerate(mois, 1) if nom.startswith(x))
        for annee in (envoi.year, envoi.year + 1, envoi.year - 1):
            try:
                d = dt.date(annee, n, int(m[2]))
            except ValueError:
                continue
            if abs((d - envoi).days) <= 200 and jours[d.weekday()] == m[1].lower():
                return '%s %d' % (m[0], annee)
        return m[0]
    return _JOUR_MOIS.sub(dire, texte)


def separer(reponse, pieces, liste, consigne=''):
    """(pièces du rédacteur, pièces classées pour les contrôles, consignes neutres). Sans réponse lisible, rien ne s'ouvre."""
    from .fiabilite135 import valeurs
    numeros = {n for n in reponse.get('communicables') or [] if isinstance(n, int) and not isinstance(n, bool)}
    ouvertes = [x for x in liste if x['numero'] in numeros and not x['tue']]
    tues = [x for x in liste if x not in ouvertes]
    # une phrase ouverte ne livre pas la somme qu'une phrase tue porte seule
    secret = set().union(*(valeurs(x['texte']) for x in tues if x['tue'])) if tues else set()
    _, connues = partager(pieces, consigne)
    secret -= valeurs(' '.join(str(p.get('texte') or '') for p in connues))
    for x in [x for x in ouvertes if valeurs(x['texte']) & secret]:
        ouvertes.remove(x)
        tues.append(x)
    par_piece, gardees = {}, {}
    for x in ouvertes:
        par_piece.setdefault(id(x['piece']), []).append(_avec_annee(x['texte'], x['piece']))
    for x in tues:
        gardees.setdefault(id(x['piece']), []).append(x['texte'])
    visibles, classees = list(connues), list(connues)
    for x in {id(x['piece']): x['piece'] for x in liste}.values():
        if id(x) in par_piece:
            p = {**x, 'titre': 'Faits indiqués par le client', 'texte': '\n'.join(par_piece[id(x)]), 'ouverte': True}
            visibles.append(p)
            classees.append(p)
        if id(x) in gardees:
            classees.append({**x, 'texte': '\n'.join(gardees[id(x)]), 'reservee': True})
    par_numero, consignes = {x['numero']: x for x in tues}, []
    for x in reponse.get('consignes') or []:
        if not isinstance(x, dict) or x.get('numero') not in par_numero:
            continue
        dite = ' '.join(str(x.get('consigne') or '').split())
        if dite and len(dite.split()) <= 22 and not re.search(r'\d|%|€', dite) and not valeurs(dite) and not trahit(dite, classees):
            consignes.append(dite)
    return visibles, classees, list(dict.fromkeys(consignes))[:MAX_CONSIGNES]


def trahit(texte, classees):
    """Ce texte apprend-il quelque chose de réservé ? Même contrôle que pour l'écrit final."""
    from .fiabilite135 import retirer_confidences
    return bool(retirer_confidences(str(texte or ''), classees, 'Rédige une lettre à la partie adverse.')[1])


def avis(consignes):
    """Remplace la liste des pièces réservées : le rédacteur n'en connaît ni le contenu ni le titre."""
    return ('\n\nLes « Faits indiqués par le client » ne sont pas une pièce : ne les cite pas, ne leur donne pas de numéro et ne les mets pas au bordereau. Si un de ces faits n’est prouvé par aucune pièce, écris « [À COMPLÉTER : justificatif] ».'
            '\nN’écris pas que notre dossier manque d’un élément, que le client hésite, ni qu’une information est réservée : ce point est pour l’avocat, pas pour l’écrit.'
            + ('\nInstructions de l’avocat pour cet écrit, à suivre sans les expliquer ni les mentionner :\n%s' % '\n'.join('- ' + x for x in consignes) if consignes else ''))


def points_du_redacteur(points, classees):
    """Les points vérifiés avant rédaction, sans les mots qui livreraient une confidence. La règle et la conduite à tenir restent ; l'original, complet, reste à l'avocat."""
    from . import client135
    out = []
    for p in points:
        q = dict(p)
        for cle in ('application', 'a_confirmer', 'a_faire'):
            if q.get(cle) and (client135.est(p) or trahit(q[cle], classees)):
                q[cle] = ''
        if p['etat'] == 'signale' and not q['application']:
            continue
        out.append(q)
    return out


# ------------------------------------------------------------------------------------------------ ce qui se devine
_FRACTIONS = {'moitie': (1, 2), 'demi': (1, 2), 'tiers': (1, 3), 'quart': (1, 4), 'quarts': (1, 4), 'cinquieme': (1, 5), 'cinquiemes': (1, 5), 'sixieme': (1, 6), 'sixiemes': (1, 6), 'huitieme': (1, 8), 'huitiemes': (1, 8),
              'dixieme': (1, 10), 'dixiemes': (1, 10)}
_NOMBRES = {'un': 1, 'une': 1, 'deux': 2, 'trois': 3, 'quatre': 4, 'cinq': 5, 'six': 6, 'sept': 7, 'huit': 8, 'neuf': 9}
_FRACTION = re.compile(r"\b(?:(un|une|deux|trois|quatre|cinq|six|sept|huit|neuf|la|le) )?(moitie|tiers|quarts?|cinquiemes?|sixiemes?|huitiemes?|dixiemes?)\b(?! (?:arbitre|personne|saisi|detenteur|payeur|payant|des creanciers))|\b(\d) ?/ ?(\d{1,2})\b(?! ?/)")


def parts(texte):
    """{0.6} : fractions et pourcentages d'une phrase. « Trois cinquièmes », « la moitié », « 3/5 », « 40 % »."""
    from .fiabilite135 import _plat, valeurs
    out = {round(float(v.split()[0]) / 100, 4) for v in valeurs(texte) if v.endswith('%')}
    for m in _FRACTION.finditer(_plat(texte)):
        if m[3]:
            a, b = int(m[3]), int(m[4])
            if 0 < a < b:
                out.add(round(a / b, 4))
        elif m[2] != 'tiers' or m[1]:      # « un tiers » : la part, ou la personne ; seul un nombre au-dessus de un lève le doute
            a, (n, d) = _NOMBRES.get(m[1] or '', 1), _FRACTIONS[m[2]]
            if not (m[2] == 'tiers' and a == 1 and not re.search(r'\b(?:du|de la|des|de votre|de notre|de ce) (?:prix|somme|creance|dette|montant|solde|total|principal)', _plat(texte)[m.end():m.end() + 25])) and a * n < d:
                out.add(round(a * n / d, 4))
    return out


def deduit(phrase, secrets, connues):
    """La somme réservée que cette phrase permet de retrouver avec une somme connue du destinataire : part, remise ou différence. '' si aucune."""
    from .fiabilite135 import valeurs
    def sommes(vs):
        return {float(v.split()[0]) for v in vs if v.endswith(' e')}
    dites, siennes = parts(phrase), sommes(valeurs(phrase))
    if not dites and not siennes:
        return ''
    for s in sorted(sommes(secrets)):
        for k in sommes(connues):
            if not 0 < s < k:
                continue
            if any(abs(x - s / k) < .0051 or abs(x - (1 - s / k)) < .0051 for x in dites) or any(abs(x - (k - s)) < .01 for x in siennes if '%.2f e' % x not in connues):
                return '%.2f e' % s
    return ''
