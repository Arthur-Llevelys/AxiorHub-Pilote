"""5.6.134 (J134-31) : la grille des preuves. Pour chaque demande du client : la condition à prouver, la pièce qui la prouve, ce qui manque.

L'IA propose la grille avant de rédiger ; le programme la vérifie. « Prouvée » exige une phrase exacte de la pièce nommée : sans elle, ou si la phrase vient d'une autre pièce, la ligne
devient « à vérifier » ou change de pièce. Une affirmation du seul client ne prouve pas : la ligne le dit. Fonctions pures."""
import re

MAX_LIGNES = 14
ETATS = {'prouvee': 'Prouvée', 'partielle': 'En partie', 'contestee': 'Contestée', 'manquante': 'Manque', 'a_verifier': 'À vérifier'}
SCHEMA = {'type': 'object', 'required': ['lignes'], 'properties': {'lignes': {'type': 'array', 'maxItems': MAX_LIGNES, 'items': {
    'type': 'object', 'required': ['demande', 'condition', 'etat', 'piece', 'extrait', 'manque', 'qui'], 'properties': {
        'demande': {'type': 'string'}, 'condition': {'type': 'string'}, 'etat': {'type': 'string', 'enum': ['prouvee', 'partielle', 'contestee', 'manquante']},
        'piece': {'type': 'string'}, 'extrait': {'type': 'string'}, 'manque': {'type': 'string'}, 'qui': {'type': 'string', 'enum': ['client', 'autre_partie', 'tiers', 'personne']}}}}}}
QUI = {'client': 'à demander au client', 'autre_partie': 'à demander à l’autre partie', 'tiers': 'à demander à un tiers', 'personne': ''}


def invite(cadre):
    return cadre + (
        '\n\nAvant toute rédaction, dresse la grille des preuves. Pour chaque demande que le client peut faire, ou chaque défense qu’il peut opposer, écris une ligne par condition à prouver. '
        'Tire les conditions des textes joints et des clauses du contrat ; à défaut, de la règle commune, sans citer d’article.\n'
        '« demande » : en quelques mots. « condition » : ce qu’il faut prouver, en une phrase courte. « etat » : prouvee, si une pièce suffit ; partielle, si elle ne suffit pas ; contestee, si l’autre partie '
        'le conteste ; manquante, si aucune pièce ne le prouve. « piece » : le numéro de la meilleure pièce (P1, P2…), vide si aucune. « extrait » : la phrase de cette pièce qui le prouve, recopiée mot pour mot. '
        '« manque » : la pièce précise à obtenir, vide si rien ne manque. « qui » : à qui la demander. Ce que le client affirme seul ne suffit pas à prouver. Au plus %d lignes, les plus utiles d’abord.' % MAX_LIGNES)


def _mots(x, cle, n):
    return ' '.join(str(x.get(cle) or '').split())[:n]


def lire(objet, pieces, fondee, client=()):
    """[{'demande', 'condition', 'etat', 'piece', 'extrait', 'manque', 'qui'}]. ``fondee(extrait, texte)`` ; ``client`` : numéros des pièces qui viennent du seul client du cabinet."""
    par, out, vues = {p['id']: p for p in pieces}, [], set()
    for x in objet.get('lignes') or []:
        if not isinstance(x, dict) or x.get('etat') not in ETATS:
            continue
        ligne = {'demande': _mots(x, 'demande', 120), 'condition': _mots(x, 'condition', 240), 'etat': x['etat'], 'piece': '', 'extrait': _mots(x, 'extrait', 260), 'manque': _mots(x, 'manque', 240),
                 'qui': x.get('qui') if x.get('qui') in QUI else 'personne'}
        cle = (ligne['demande'].lower(), ligne['condition'].lower())
        if len(ligne['condition']) < 6 or cle in vues:
            continue
        vues.add(cle)
        nom = re.search(r'P\d+', str(x.get('piece') or '').upper())
        dite = nom[0] if nom and nom[0] in par else ''
        exacte = next((i for i in ([dite] if dite else []) + [i for i in par if i != dite] if ligne['extrait'] and fondee(ligne['extrait'], par[i]['texte'])), '')
        ligne['piece'] = exacte or dite
        if not exacte:
            ligne['extrait'] = ''
            if ligne['etat'] in ('prouvee', 'partielle'):
                ligne['etat'] = 'a_verifier'
        elif ligne['etat'] == 'prouvee' and exacte in client:
            ligne['etat'] = 'partielle'
            ligne['manque'] = ligne['manque'] or 'Une pièce qui ne vienne pas du seul client.'
        out.append(ligne)
    return out[:MAX_LIGNES]


def pour_rediger(lignes):
    """La grille vérifiée, donnée à l'IA qui rédige : elle ne dit pas « prouvé » là où la grille dit autre chose."""
    if not lignes:
        return ''
    return ('\n\nGRILLE DES PREUVES, vérifiée par le programme :\n%s\nNe présente pas comme prouvé ce que cette grille ne dit pas prouvé. Elle peut être incomplète. Ne la recopie pas : elle est jointe à ton travail.'
            % tableau(lignes))


def tableau(lignes):
    """Tableau « condition à prouver, pièce, manque » : lisible à l'écran et dans Word, et corrigeable dans le texte."""
    def case(t):
        return ' '.join(str(t).split()).replace('|', '/')
    out = ['| Demande | Condition à prouver | Pièce | Ce qui manque |', '|---|---|---|---|']
    for x in lignes:
        piece = '%s%s' % (x['piece'], ' : « %s »' % x['extrait'] if x['extrait'] else '') if x['piece'] else 'Aucune'
        manque = '%s%s' % (x['manque'], ' (%s)' % QUI[x['qui']] if QUI[x['qui']] and x['manque'] else '') or ('Rien' if x['etat'] == 'prouvee' else 'À préciser')
        out.append('| %s | %s | **%s**. %s | %s |' % (case(x['demande']), case(x['condition']), ETATS[x['etat']], case(piece), case(manque)))
    return '\n'.join(out)
