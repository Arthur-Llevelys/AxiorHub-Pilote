"""5.6.135 (CAL-1) : le compte tiré des pièces est fait par le programme, jamais par l'IA.

Chaque ligne garde sa pièce, sa référence et sa date. Une facture présente dans deux pièces ne compte qu'une fois ; un avoir et un règlement se déduisent une seule fois.
S'il y a un doute (même numéro et deux montants, deux monnaies, plusieurs factures mêlées, plusieurs émetteurs), le programme donne les lignes et le doute, jamais de total.
Arithmétique seule : ni intérêts, ni pénalités, ni exigibilité, qui demandent une règle lue. Centimes entiers, aucune horloge, aucun réseau."""
import re

from .common import Stop, fold

SIGNES = {'creance': 1, 'avoir': -1, 'paiement': -1}
NOMS = {'creance': 'Facture', 'avoir': 'Avoir', 'paiement': 'Règlement'}
_AUTRE_MONNAIE = re.compile(r'\d\s?(?:\$|£|usd\b|gbp\b|chf\b|francs? suisses?|dollars?|livres? sterling|cad\b|mad\b|xof\b|fcfa\b)|(?:\$|£|\busd|\bchf|\bgbp)\s?\d')
_EMETTEUR = re.compile(r'\b(?:siret|siren|rcs)\b[^\d\n]{0,25}(\d{3}[ .]?\d{3}[ .]?\d{3})')
_SOLDE = re.compile(r"\b(?:solde(?: (?:restant )?(?:du|reclame))?|reste (?:a payer|du|a devoir)|restent dus|principal|montant total (?:du|de la creance|reclame)|creance (?:totale|principale))\b[^.;\n]{0,60}?"
                    r"(?<![\d,.])(\d{1,3}(?:[ .\u00a0\u202f]\d{3})+(?:,\d{1,2})?|\d+(?:,\d{1,2})?)\s*(?:€|euros?\b)")


def _euros(c):
    from .az134 import euros
    return euros(c)


def _fr(le):
    return '%s/%s/%s' % (le[8:10], le[5:7], le[:4]) if le else 'date non lue'


def _proches(a, b):
    import datetime as dt
    try:
        return a != b and abs((dt.date.fromisoformat(a) - dt.date.fromisoformat(b)).days) <= 7
    except ValueError:
        return True


def compte(pieces):
    """{'lignes': [{'sorte', 'reference', 'le', 'centimes', 'pieces'}], 'total' (centimes ou None), 'doutes': [str]} ; ``pieces`` : [{'titre', 'texte'}]."""
    from .producteurs134 import factures_melees, montants_du_texte
    lignes, doutes, emetteurs = [], [], set()

    def douter(x):
        if x not in doutes:
            doutes.append(x)
    for n, p in enumerate(pieces or ()):
        texte, titre = str(p.get('texte') or ''), str(p.get('titre') or '')[:160] or 'pièce %d' % (n + 1)
        try:
            trouves = montants_du_texte(texte, titre)
        except Stop:
            douter('Une somme de « %s » n’a pas pu être lue.' % titre)
            continue
        plat = fold(texte)
        if not trouves:
            if _AUTRE_MONNAIE.search(plat) and re.search(r'\bfactur|\binvoice|\bavoir n', plat):      # une facture en dollars n'est pas une facture absente
                douter('« %s » contient une somme dans une autre monnaie que l’euro.' % titre)
            continue
        if factures_melees(texte):
            douter('« %s » mêle plusieurs factures : elles ne peuvent pas être séparées avec certitude.' % titre)
        if _AUTRE_MONNAIE.search(plat):
            douter('« %s » contient une somme dans une autre monnaie que l’euro.' % titre)
        premier = _EMETTEUR.search(plat) if any(x['sorte'] == 'creance' for x in trouves) else None
        if premier:
            emetteurs.add(re.sub(r'\D', '', premier[1]))
        for x in trouves:
            ref = re.sub(r'[^A-Z0-9]', '', str(x.get('reference') or '').upper())
            # même facture : son numéro ; sans numéro : même nature, même jour et même somme, dans une autre pièce
            pareil = next((y for y in lignes if y['sorte'] == x['sorte'] and y['cle'] == ref and (ref or ((y['le'], y['centimes']) == (x['le'], x['centimes']) and titre not in y['pieces']))), None)
            if pareil is None:
                lignes.append({'sorte': x['sorte'], 'reference': str(x.get('reference') or ''), 'cle': ref, 'le': x['le'], 'centimes': x['centimes'], 'pieces': [titre]})
                continue
            if pareil['centimes'] != x['centimes']:
                douter('%s %s : %s dans « %s », %s dans « %s ».' % (NOMS[x['sorte']], pareil['reference'], _euros(pareil['centimes']), pareil['pieces'][0], _euros(x['centimes']), titre))
            if titre not in pareil['pieces']:
                pareil['pieces'].append(titre)
    sans = [x for x in lignes if x['sorte'] == 'creance' and not x['cle']]
    if sans and sum(x['sorte'] == 'creance' for x in lignes) > 1:
        douter('Numéro de facture non lu dans « %s » : deux pièces peuvent parler de la même facture.' % sans[0]['pieces'][0])
    if len(emetteurs) > 1:
        douter('Les factures viennent de %d entreprises différentes : un seul total n’aurait pas de sens.' % len(emetteurs))
    payes = [x for x in lignes if x['sorte'] == 'paiement']
    for a in payes:         # un même versement, daté d'un autre jour sur le relevé : l'avocat tranche
        if any(b is not a and b['centimes'] == a['centimes'] and not set(b['pieces']) & set(a['pieces']) and _proches(a['le'], b['le']) for b in payes):
            douter('Règlement de %s cité à deux dates proches : peut-être le même.' % _euros(a['centimes']))
    lignes.sort(key=lambda x: (x['sorte'] != 'creance', x['sorte'] != 'avoir', x['le'], x['cle']))
    total = sum(SIGNES[x['sorte']] * x['centimes'] for x in lignes) if any(x['sorte'] == 'creance' for x in lignes) and not doutes else None
    return {'lignes': lignes, 'total': total, 'doutes': doutes}


def dire(c):
    """Phrases du compte : lignes, sources, opération, résultat, réserve. [] quand il n'y a rien à compter ni à trancher."""
    if not any(x['sorte'] == 'creance' for x in c['lignes']) or (len(c['lignes']) < 2 and not c['doutes']):
        return []
    detail = ' ; '.join('%s%s du %s, %s (%s)' % (NOMS[x['sorte']], ' ' + x['reference'] if x['reference'] else '', _fr(x['le']), _euros(x['centimes']), ', '.join(x['pieces'][:3])) for x in c['lignes'][:20])
    if c['total'] is None:
        return ['Compte des pièces, sans total : %s. À trancher : %s' % (detail, ' '.join(c['doutes'][:4]))]
    signes = ' '.join(('' if i == 0 else '+ ' if SIGNES[x['sorte']] > 0 else '− ') + _euros(x['centimes']) for i, x in enumerate(c['lignes']))
    return ['Compte des pièces : %s. %s = %s (sommes TTC lues dans les pièces, hors intérêts et pénalités)' % (detail, signes, _euros(c['total']))]


def ecarts(texte, c):
    """[(somme écrite, solde calculé)] : le texte annonce un solde ou un principal qui n'est ni celui des pièces ni une somme intermédiaire du compte."""
    if c['total'] is None or len(c['lignes']) < 2:
        return []
    from .az134 import montant
    admis, cours, out = {x['centimes'] for x in c['lignes']}, 0, []
    for x in c['lignes']:       # total des factures, puis après avoirs, puis après chaque règlement
        cours += SIGNES[x['sorte']] * x['centimes']
        admis.add(cours)
    dettes = [x['centimes'] for x in c['lignes'] if x['sorte'] == 'creance']      # reste dû sur UNE facture, après son acompte ou son avoir
    admis |= {d - x['centimes'] for d in dettes for x in c['lignes'] if x['sorte'] != 'creance'}
    for m in _SOLDE.finditer(fold(re.sub(r'\*\*|__', '', str(texte or '')))):
        try:
            dit = montant(re.sub(r'[ .\u00a0\u202f](?=\d{3})', '', m[1]))
        except Stop:            # « solde de 0 € »
            dit = 0
        if dit not in admis and (m[1], _euros(c['total'])) not in out:
            out.append((m[1], _euros(c['total'])))
    return out
