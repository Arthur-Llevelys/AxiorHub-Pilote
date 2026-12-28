"""5.6.134 (lot AZ) : ce qu'AxiorHub prépare à chaque étape d'un dossier.

Un producteur lit ce que le dossier contient déjà (pièces lues, échéances, audiences, facturation, contrôles de clôture) et rend un projet à relire.
Il n'envoie rien, ne dépose rien, ne confirme rien et ne crée aucune donnée ailleurs que dans la conduite.

- L'analyse du dossier et la rédaction d'un acte passent par l'IA (``approfondi133``) ; tout le reste est lu et calculé, et marche IA éteinte.
- Un montant trouvé dans une pièce est PROPOSÉ : il ne compte dans le solde qu'une fois confirmé par l'avocat.
- Ce qui manque est dit en clair, jamais comblé."""
from contextlib import closing
from datetime import date, timedelta
from difflib import SequenceMatcher
import re

from . import az134 as A, lecture_pieces134 as L, verifs134 as V
from .citations134 import nommer_textes, sans_numeros_internes
from .grille134 import tableau
from .common import Stop, fold, load_matters, matter_display
from .controles134 import consignes

SYSTEME = ('axiorhub', 'administrateur')      # lectures internes seulement ; l'affichage refait le contrôle des droits de chacun
MESSAGES = {
    'pieces_absentes134': 'Aucune pièce lue dans ce dossier. Ajoutez une pièce, puis relancez.',
    'piece_retiree133': 'Une pièce a été retirée du dossier pendant la préparation. Relancez.',
    'conflit_a_examiner': 'La recherche de conflit d’intérêts de ce dossier est à examiner d’abord.',
    'dossier_decline_conflit': 'Ce dossier a été décliné pour conflit d’intérêts.',
    'producteur134_inconnu': 'Cette étape se prépare à la main.',
}
_MONTANT = r'(\d{1,3}(?:[ .]\d{3})+(?:,\d{1,2})?|\d+(?:[.,]\d{1,2})?)\s*(?:€|eur(?:os?)?\b)'
_TOTAL = re.compile(r'(?:net a payer|total (?:a payer|t\.?\s?t\.?\s?c\.?)|montant (?:total )?t\.?\s?t\.?\s?c\.?)[^\d\n]{0,40}' + _MONTANT)
_PAIEMENT = re.compile(r'\b(?:virement|paiement|versement|reglement|acompte)\b[^\n]{0,90}?' + _MONTANT)
_FUTUR = re.compile(r'\b(?:a (?:payer|regler|effectuer)|sera|seront|proposons|propose|sous huit|a venir|attendu|demandons|mise en demeure|impaye|en attente|a la (?:commande|signature|livraison)|deja (?:deduit|pris en compte))\b')
_AVANT_CONTRAT = re.compile(r'\A\s*(?:devis|bon de commande|contrat|ouverture de compte|conditions generales|proposition|offre)\b')
_REFERENCE = re.compile(r'\b(?:facture|avoir)\s*(?:n\s?[°ºo]\s*)?:?\s*([a-z]{0,5}[-/]?\d[\w/-]{1,24})')
ATTENDUES = (                       # impayé commercial : ce qu'on cherche dans les pièces
    ('commande', 'Contrat, devis accepté ou commande', r'\b(devis|bon de commande|contrat|commande|ouverture de compte|conditions (?:generales|particulieres))\b'),
    ('facture', 'Facture', r'\bfacture\b'),
    ('livraison', 'Preuve de livraison ou d’exécution', r'\b(bons? de (?:livraison|retrait|enlevement|reception|travail|intervention)|fiches? de (?:passage|presence|travail)|bordereaux? de livraison|proces-verbal de reception|pv de reception|recepisse|livres? et poses?|(?:rapport|fiche|compte rendu)s? d.interventions?|feuilles? de temps)\b'),
    ('relance', 'Relance ou mise en demeure', r'\b(relance|mise en demeure)\b'),
    ('reponse', 'Réponse ou contestation du débiteur', r'\b(conteste\w*|contestation|reclamation|malfacon\w*|non conforme\w*|nous ne (?:paierons|reglerons)|refus\w* de (?:payer|regler)|(?:je|nous) (?:retiens|retenons|bloque|bloquons|suspends|suspendons) (?:cette somme|ces sommes|\w+ (?:paiement|reglement)s?|tous? \w+ (?:paiement|reglement)s?))\b'),
)


class Contexte:
    """Ce dont un producteur dispose ; rien n'est écrit par lui."""

    def __init__(self, desk, mid, plan, etape, precedents=None, profil='contentieux', aujourdhui=None):
        self.desk, self.mid, self.plan, self.etape, self.precedents, self.profil = desk, mid, plan, etape, precedents or {}, profil
        self.jour = aujourdhui or date.today()
        self.dossier = next((m for m in load_matters(desk.c, unfiltered=True) if str(m['id']) == str(mid)), None)
        if self.dossier is None:
            raise Stop('introuvable')
        self._pieces = None

    def index(self):
        from .index import DocumentIndex
        return DocumentIndex(self.desk.c['state_dir'], self.desk.c.get('rag'), self.desk.c.get('ollama'))

    def pieces(self):
        """Pièces lues du dossier, sans celles que l'avocat a retirées ni les projets d'AxiorHub."""
        if self._pieces is None:
            from .passerelle134 import produit_par_axiorhub
            from .recherche5695 import pieces_ecartees
            ecartees = pieces_ecartees(self.desk, self.mid)
            with closing(self.index().db) as db:
                lignes = db.execute('SELECT path,etag,modified,text,error FROM docs WHERE matter=? ORDER BY path', (self.mid,)).fetchall()
            self._pieces = [{'chemin': p, 'nom': p.rsplit('/', 1)[-1], 'etag': e or '', 'texte': t or '', 'erreur': x or ''} for p, e, _m, t, x in lignes
                            if p not in ecartees and not produit_par_axiorhub(p)]
        return self._pieces

    def table(self, nom):
        return bool(self.desk.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (nom,)).fetchone())


def _fr(iso):
    from .pieces56117 import date_fr
    return date_fr(iso) if iso else ''


def _rendu(titre, lignes, a_verifier=(), sources=(), **plus):
    return {'titre': titre, 'texte': '\n'.join(lignes), 'a_verifier': [x for x in a_verifier if x], 'sources': list(sources), 'montants': [], **plus}


def _sources(pieces):
    return [{'chemin': p['chemin'], 'etag': p['etag']} for p in pieces]


def trouvees(pieces):
    """{famille: [noms]} d'après le nom, le titre ou le début du texte. Un courriel échangé entre l'avocat et son client ne prouve rien contre l'autre partie."""
    out = {}
    for p in pieces:
        nom, t = fold(p['nom'].replace('_', ' ').replace('-', ' ')), fold(p['texte'][:1500])
        if re.search(r'\ba (?:son|mon|l.) ?avocat|\ba maitre\b', t[:300]):
            continue
        contrat = _AVANT_CONTRAT.search(t)                                   # ses clauses parlent de mise en demeure et de livraison sans rien prouver
        for cle, _, motif in ATTENDUES:
            if (not contrat or cle == 'commande') and re.search(motif, nom + ' \n' + (t[:30] if cle in ('commande', 'facture') else t)):
                out.setdefault(cle, []).append(p['nom'])
    return out


_COLLECTIVE = re.compile(r'\b(?:redressement|liquidation) judiciaire|\bprocedure de sauvegarde|\bmandataire judiciaire|\bliquidateur judiciaire|\bdeclar\w+ (?:de |leurs? |votre |sa )creances?')
_EVENTUELLE = re.compile(r'\ben cas d|\bau cas ou|\bdans l.hypothese|\bs.il (?:fait|faisait)|\bsi (?:le|la|l.)\s?\w+ (?:fait|faisait|est|etait)|\bne fait (?:pas )?l.objet d.aucune|\baucune? (?:procedure|redressement|liquidation)')


def procedure_collective(pieces):
    """[(pièce, phrase)] où le débiteur paraît en procédure collective ; une clause « en cas de redressement judiciaire » n'en dit rien."""
    out = []
    for p in pieces:
        for phrase in re.split(r'\n|(?<=[.;!?])\s+(?=[A-ZÀ-Ü])', p['texte']):
            f = fold(phrase)
            if _COLLECTIVE.search(f) and not _EVENTUELLE.search(f):
                out.append((not re.search(r'\bjugement|\bouver|\bplace|\bprononc', f), p['nom'], ' '.join(phrase.split())[:300]))
    return [(nom, phrase) for _, nom, phrase in sorted(out, key=lambda x: x[0])]      # la phrase du jugement d'abord


def limite_declaration(pieces):
    """(date limite ISO, date de publication ISO) : deux mois après la publication au BODACC lue dans une pièce ; ('', '') si elle n'y est pas."""
    from .pieces56117 import dates_du_texte
    for p in pieces:
        for phrase in re.split(r'\n|(?<=[.;!?])\s+(?=[A-ZÀ-Ü])', p['texte']):
            f = fold(phrase)
            m = re.search(r'\bbodacc\b', f)
            if m and _COLLECTIVE.search(fold(p['texte'])):
                jours = dates_du_texte(phrase[m.start():] if len(f) == len(phrase) else phrase) or dates_du_texte(phrase)
                if jours:
                    return _plus_mois(jours[0], 2), jours[0]
    return '', ''


def exigible(texte, le):
    """Date d'exigibilité lue dans la facture : « payable le… », « échéance… », « à trente jours » ; sa date sinon."""
    from .pieces56117 import dates_du_texte
    for phrase in re.split(r'\n|(?<=[.;!?])\s+(?=[A-ZÀ-Ü])', str(texte or '')):
        f = fold(phrase)
        if re.search(r'\b(?:payable|echeance|a regler avant|exigible)\b', f):
            jours = [d for d in dates_du_texte(phrase) if d >= le]
            if jours:
                return jours[-1]
            m = re.search(r'\b(trente|quarante-cinq|soixante|\d{1,2}) jours\b(?! fin)', f)
            if m:
                return (date.fromisoformat(le) + timedelta(days={'trente': 30, 'quarante-cinq': 45, 'soixante': 60}.get(m[1]) or int(m[1]))).isoformat()
    return le


def _plus_mois(iso, mois):
    from calendar import monthrange
    d = date.fromisoformat(iso)
    an, m = divmod(d.year * 12 + d.month - 1 + mois, 12)
    return date(an, m + 1, min(d.day, monthrange(an, m + 1)[1])).isoformat()


REGLE_ANTERIEURE = ('Une créance est antérieure si la commande et la livraison précèdent le jugement, même quand la facture est datée après. Ne mêle jamais, dans une somme ou un total, créances antérieures '
                    'et créances postérieures : les premières se déclarent, les secondes se réclament à l’échéance. L’indemnité forfaitaire de 40 € ne se réclame pas quand la procédure interdit de payer la facture à son échéance '
                    '(art. L. 441-10 du code de commerce).')
SECRET_AVOCATS = ('Lettre entre avocats sans la mention « officielle » : %s. Elle est couverte par le secret professionnel (art. 66-5 de la loi n° 71-1130 du 31 décembre 1971). Elle ne se cite pas, ne se produit pas '
                  'et ne prouve rien devant un juge : aucune demande ni aucune option ne peut reposer sur elle.')
REGLE_COLLECTIVE = ('Créance née avant le jugement : ni paiement, ni poursuite, ni mise en demeure utile (art. L. 622-7 et L. 622-21 du code de commerce). Elle se déclare au mandataire judiciaire ou au liquidateur, '
                    'dans les deux mois de la publication au BODACC (art. L. 622-24 et R. 622-24).')


def _reference(texte):
    m = _REFERENCE.search(fold(texte))
    return m.group(1).upper() if m else ''


def factures_reunies(texte):
    """Un même fichier contient souvent plusieurs factures ou avoirs à la suite : une part par facture, si chacune a son numéro et son total. Sinon, le texte entier."""
    parts = []
    for ligne in str(texte or '').split('\n'):
        if not parts or re.match(r'\s*(?:facture|avoir)\b', fold(ligne)):
            parts.append([])
        parts[-1].append(ligne)
    out = []
    for part in ('\n'.join(x) for x in parts):
        if out and (not _TOTAL.search(fold(out[-1])) or not _reference(out[-1]) or _reference(part) == _reference(out[-1])):
            out[-1] += '\n' + part                      # titre seul, renvoi à une autre facture, page suivante de la même
        else:
            out.append(part)
    while len(out) > 1 and not (_reference(out[-1]) and _TOTAL.search(fold(out[-1]))):
        fin = out.pop()
        out[-1] += '\n' + fin
    return out


def factures_melees(texte):
    """Plusieurs numéros et plusieurs totaux, mais aucune séparation sûre : le compte ne peut pas être cru sans relecture."""
    t = fold(str(texte or ''))
    return bool(re.search(r'(?:^|\n)\s*(?:facture|avoir)\b', t[:600])) and any(len(set(_REFERENCE.findall(fold(x)))) > 1 and len(set(_TOTAL.findall(fold(x)))) > 1 for x in factures_reunies(texte))


def montants_du_texte(texte, nom):
    """Montants proposés par une pièce : total d'une facture, avoir, paiement constaté. Jamais une somme annoncée ou demandée."""
    from .pieces56117 import dates_du_texte
    parts = factures_reunies(texte)
    if len(parts) > 1:                          # le nom du fichier ne dit pas laquelle est un avoir : chaque part le dit elle-même
        return [{**m, 'source': nom} for x in parts for m in montants_du_texte(x, '')][:20]
    t = fold(str(texte or ''))
    dates = dates_du_texte(texte)
    le = dates[0] if dates else ''
    out, debut = [], t[:600]
    ref = _REFERENCE.search(t)
    ref = ref.group(1).upper() if ref else ''
    est_avoir = bool(re.search(r'(?:^|\n)\s*(?:facture d.)?avoir\b', debut)) or 'avoir' in fold(nom).split('.')[0].split()
    est_facture = not est_avoir and (bool(re.search(r'(?:^|\n)\s*facture\b', debut)) or fold(nom).startswith('facture'))
    if (est_facture or est_avoir) and le:
        totaux = _TOTAL.findall(t)
        if totaux:
            out.append({'sorte': 'avoir' if est_avoir else 'creance', 'centimes': A.montant(totaux[-1].replace('.', '') if re.search(r'\.\d{3}', totaux[-1]) else totaux[-1]), 'le': le,
                        'reference': ref, 'source': nom})
        return out
    if _AVANT_CONTRAT.search(t):                # un devis annonce un acompte, il ne prouve pas qu'il a été payé
        return out
    for ligne in re.split(r'\n|(?<=[.;!?])\s+(?=[A-ZÀ-Ü])', str(texte or '')):
        f = fold(ligne)
        if _FUTUR.search(f):
            continue
        for m in _PAIEMENT.finditer(f):
            # la date du paiement est celle de SA phrase : juste après la somme, sinon la dernière avant elle, sinon celle de la pièce
            coupe = m.end() if len(f) == len(ligne) else 0
            jour = (dates_du_texte(ligne[coupe:])[:1] or dates_du_texte(ligne[:coupe])[-1:] or [le])[0]
            brut = m.group(1)
            if jour:
                out.append({'sorte': 'paiement', 'centimes': A.montant(brut.replace('.', '') if re.search(r'\.\d{3}', brut) else brut), 'le': jour, 'reference': '', 'source': nom})
    return out[:20]


def _compte(plan):
    lignes = []
    for x in plan['compte']:
        if not x['ecarte']:
            lignes.append('- %s du %s : %s (%s)%s' % (A.SORTES[x['sorte']], _fr(x['le']), A.euros(x['centimes']), ', '.join(x['sources']), '' if x['confirme'] else ' — à confirmer'))
    s = A.solde(plan)
    if s['connu']:
        lignes.append(A.solde_dit(s))
    return lignes


def _doutes(plan):
    n = sum(1 for x in plan['compte'] if not x['confirme'] and not x['ecarte'])
    s = A.solde(plan)
    return ([A.solde_dit(s)] if s['connu'] and s['solde'] < 0 else []) + (['%d montant(s) à confirmer avant de compter dans le solde.' % n] if n else [])


# ------------------------------------------------------------------------------------------------ étapes sans IA
def controle_entree(c):
    from .approfondi133 import parties
    client, procedure = parties(c.desk, c.mid)
    adverses = []
    if c.table('dossier_parties5697'):
        cols = {r[1] for r in c.desk.db.execute('PRAGMA table_info(dossier_parties5697)')}
        if {'dossier_id', 'nom', 'role'} <= cols:
            adverses = [r['nom'] for r in c.desk.db.execute("SELECT nom,role FROM dossier_parties5697 WHERE dossier_id=?", (c.mid,)) if r['role'] == 'adverse']
    nommee = L.adverse_des_factures(c.pieces(), client or '') if c.profil == 'impaye' and not adverses else ''
    lignes = ['Dossier : %s' % matter_display(c.dossier), 'Client : %s' % (client or 'non renseigné'), 'Partie adverse : %s' % (', '.join(adverses) or ('non renseignée ; les factures nomment %s' % nommee if nommee else 'non renseignée'))]
    if procedure:
        lignes.append('Procédure : %s' % procedure)
    lignes.append('Type : %s' % A.PROFILS[c.profil])
    from .conflicts500 import matter_gate_state
    e = matter_gate_state(c.desk, c.mid)
    conflit = 'à examiner' if e['gated'] else ('examiné' if e['status'] == 'examine' else 'aucune recherche enregistrée')
    lignes += ['Conflit d’intérêts : %s' % conflit, 'Pièces lues : %d' % len([p for p in c.pieces() if p['texte']])]
    return _rendu('Contrôle d’ouverture', lignes, [None if client else 'Le client n’est pas renseigné.', None if adverses else 'Partie adverse à confirmer : %s, d’après les factures.' % nommee if nommee else 'La partie adverse n’est pas renseignée.',
                                                   None if e['status'] == 'examine' else 'Vérifiez l’absence de conflit d’intérêts.', 'Vérifiez l’identité du client et la convention d’honoraires.'])


def inventaire(c):
    from .pieces56117 import dates_du_texte
    pieces, lignes, montants = c.pieces(), [], []
    for n, p in enumerate(pieces, 1):
        d = dates_du_texte(p['texte'][:4000])
        lignes.append('%d. %s%s%s' % (n, p['nom'], ' — ' + _fr(d[0]) if d else '', '' if p['texte'] else ' — texte non lu'))
        montants += montants_du_texte(p['texte'], p['nom'])
    vus, manque = trouvees(pieces), ['%s : plusieurs factures semblent réunies dans ce fichier. Vérifiez chaque montant.' % p['nom'] for p in pieces if factures_melees(p['texte'])]
    if c.profil == 'impaye':
        lignes += ['', 'Pièces utiles à un impayé']
        for cle, libelle, _ in ATTENDUES:
            lignes.append('- %s : %s' % (libelle, ', '.join(vus.get(cle, [])[:4]) or 'non trouvée'))
        manque += ['%s : non trouvée dans le dossier.' % libelle for cle, libelle, _ in ATTENDUES if cle in ('commande', 'facture', 'livraison') and cle not in vus]
    illisibles = [p['nom'] for p in pieces if not p['texte']]
    r = _rendu('Inventaire des pièces', lignes if pieces else ['Aucune pièce dans ce dossier.'],
               manque + (['Texte non lu : %s.' % ', '.join(illisibles[:8])] if illisibles else []), _sources(pieces))
    r['montants'] = montants
    return r


def chronologie(c):
    from .pieces56117 import dates_du_texte
    faits = {}
    for p in c.pieces():
        for phrase in re.split(r'\n+|(?<=[.;])\s+(?=[A-ZÀ-Ü])', p['texte'][:200_000]):
            phrase = ' '.join(phrase.split())
            if 12 <= len(phrase) <= 420:
                for d in dates_du_texte(L.sans_dates_de_textes(phrase))[:2]:
                    faits.setdefault((d, fold(phrase)[:160]), (phrase, []))[1].append(p['nom'])
    lignes = ['%s — %s (%s)' % (_fr(d), phrase, ', '.join(sorted(set(noms))[:3])) for (d, _), (phrase, noms) in sorted(faits.items())]
    return _rendu('Chronologie', lignes[:300] or ['Aucune date trouvée dans les pièces lues.'],
                  ['Phrases reprises des pièces : retenez celles qui comptent.', '%d autres dates ne sont pas affichées.' % (len(lignes) - 300) if len(lignes) > 300 else None], _sources(c.pieces()))


def _delai(x):
    return '%s : %s. Départ retenu : %s (%s). À vérifier' % (x['titre'], x['regle'], _fr(x['depart']), x['piece'])


_TRANSPORTEUR = re.compile(r'\b(?:transporteur|voiturier|lettres? de voiture|contrat de transport|conditions (?:generales )?de transport|l\. ?133-6)\b')
_COURSE = re.compile(r'(?<!frais de )(?<!franco de )\btransports? (?:de |d[’\']|du |des |par |vers )')


def _transport(c, facture, le):
    """Jour de la livraison d'une facture de transport de marchandises (celui de la facture s'il n'est pas dit) ; '' pour toute autre facture. L'action s'éteint en un an, pas en cinq."""
    from .pieces56117 import dates_du_texte
    corps = [x for x in re.split(r'\n|(?<=[.;!?])\s+(?=[A-ZÀ-Ü])', str(facture or '')) if _COURSE.search(fold(x))]
    if not corps or not _TRANSPORTEUR.search(fold(' '.join(p['texte'] for p in c.pieces()))):
        return ''
    return min((d for x in corps if re.search(r'\blivr|\bremis', fold(x)) for d in dates_du_texte(x) if d <= le), default=le)


def _facture_de(c, m):
    """Le texte de cette facture, même si la pièce en réunit plusieurs."""
    parts = factures_reunies(next((p['texte'] for p in c.pieces() if p['nom'] in m['sources']), ''))
    return next((x for x in parts if re.sub(r'\W+', '', _reference(x)) == m['reference']), parts[0])


def _factures(c):
    """[(montant, date d'exigibilité, date de prescription)] pour chaque facture du compte."""
    out = []
    for m in c.plan['compte']:
        if m['sorte'] == 'creance' and m.get('le') and not m['ecarte']:
            facture = _facture_de(c, m)
            terme, livree = exigible(facture, m['le']), _transport(c, facture, m['le'])
            out.append((m, terme, _plus_mois(livree, 12) if livree else _plus_mois(terme, 60)))
    return out


def _montants(c, declaration=False):
    """Ce que l'IA doit employer : le compte confirmé, puis ce qui est échu aujourd'hui, l'indemnité par facture en retard et ce qui risque d'être prescrit. Calculé ici, jamais par elle."""
    jour = c.jour.isoformat()
    vues = [x for x in _factures(c) if x[0]['confirme']]
    echues, futures = [x for x in vues if x[1] < jour], [x for x in vues if x[1] >= jour]
    lignes = [x for x in _compte(c.plan) if 'à confirmer' not in x]
    if declaration:                      # au jour du jugement, tout se déclare : l'échu et l'à échoir ; l'indemnité de recouvrement dépend de la date du jugement (L. 441-10)
        return '\n'.join(lignes + ['- Facture du %s : exigible le %s.' % (_fr(m['le']), _fr(t)) for m, t, _ in vues])
    lignes += ['- Facture du %s : exigible le %s, donc pas encore due au %s. Ne la réclame pas comme échue et ne la compte pas dans la somme à payer maintenant ; rappelle seulement son échéance.' % (_fr(m['le']), _fr(t), _fr(jour)) for m, t, _ in futures]
    if futures:
        lignes.append('Somme échue au %s : %s' % (_fr(jour), A.euros(max(0, A.solde(c.plan)['solde'] - sum(m['centimes'] for m, _, _ in futures)))))
    if echues:
        lignes.append('Indemnité forfaitaire de recouvrement, entre professionnels seulement : 40,00 € × %d facture%s payée%s en retard ou impayée%s à ce jour = %s' % (
            len(echues), *('s' if len(echues) > 1 else '',) * 3, A.euros(4000 * len(echues))))
    for m, t, fin in echues:
        if fin < jour:
            lignes.append('- Facture du %s : exigible depuis le %s, prescription peut-être acquise depuis le %s.' % (_fr(m['le']), _fr(t), _fr(fin)))
        elif fin <= _plus_mois(jour, 3):
            lignes.append('- URGENT. Facture du %s : exigible depuis le %s, prescrite le %s. Seule une action en justice ou une reconnaissance de dette l’évite ; une mise en demeure ne suffit pas.' % (_fr(m['le']), _fr(t), _fr(fin)))
    return '\n'.join(lignes)


def fiche_dates(c):
    from .echeances450 import listing
    lignes, doute, prochaines = [], [], []
    for d in listing(c.desk, c.mid):
        if d.get('due'):
            prochaines.append((d['due'], '%s — %s' % (d.get('rule_label') or 'Échéance', d.get('status_label') or ''), 'Échéance calculée du dossier'))
        else:
            doute.append('Échéance sans date : %s.' % (d.get('rule_label') or ''))
    if c.table('deadline_candidates5689'):
        n = c.desk.db.execute("SELECT COUNT(*) FROM deadline_candidates5689 WHERE matter=? AND statut='propose'", (c.mid,)).fetchone()[0]
        if n:
            doute.append('%d délai(s) proposé(s) à valider dans l’agenda du dossier.' % n)
    if c.table('audiences5688'):
        for a in c.desk.db.execute("SELECT title,juridiction,starts FROM audiences5688 WHERE matter=? AND starts<>'' AND statut='a_venir' ORDER BY starts", (c.mid,)):
            prochaines.append((str(a['starts'])[:10], 'Audience — %s' % (a['juridiction'] or a['title'] or 'juridiction à préciser'), 'Audience du dossier'))
    collective = procedure_collective(c.pieces()) if c.profil == 'impaye' else []
    if collective:
        limite, publiee = limite_declaration(c.pieces())
        if limite:
            prochaines.append((limite, 'Déclarer la créance : deux mois après la publication au BODACC du %s (art. R. 622-24 du code de commerce)' % _fr(publiee), 'Calculée depuis les pièces, à vérifier'))
        doute.append('Procédure collective mentionnée dans %s%s.' % (collective[0][0], '' if limite else ' : cherchez la date de publication au BODACC, le délai pour déclarer la créance court depuis elle'))
    for x in L.delais_courts(c.pieces(), c.jour):
        prochaines.append((x['le'], _delai(x), 'Calculée depuis les pièces, à vérifier'))
        doute.append('Délai à vérifier : %s — %s.' % (_fr(x['le']), x['titre']))
    prochaines.sort()
    lignes = ['%s — %s' % (_fr(d), t) for d, t, _ in prochaines] or ['Aucune échéance enregistrée pour ce dossier.']
    if c.profil == 'impaye':
        for m, terme, fin in _factures(c):
            if terme >= c.jour.isoformat():
                doute.append('Facture du %s : exigible le %s seulement, elle ne peut pas encore être réclamée.' % (_fr(m['le']), _fr(terme)))
            else:
                quand, livree = ('peut-être acquise depuis le' if fin < c.jour.isoformat() else 'le', _fr(fin)), _transport(c, _facture_de(c, m), m['le'])
                if livree:
                    doute.append('Facture de transport du %s : prescription %s %s (un an depuis la livraison, le %s au plus tard, art. L. 133-6 du code de commerce). Une reconnaissance écrite de la dette fait repartir ce délai ; une simple relance, non.' % (
                        _fr(m['le']), *quand, _fr(livree)))
                else:
                    doute.append('Facture du %s, exigible le %s : prescription %s %s (cinq ans, art. L. 110-4 du code de commerce ; deux ans seulement si le débiteur est un consommateur).' % (_fr(m['le']), _fr(terme), *quand))
    if not prochaines:
        doute.append('Aucun délai enregistré ne veut pas dire qu’aucun délai ne court.')
    futures = [x for x in prochaines if x[0] >= c.jour.isoformat()] or prochaines[-1:]
    return _rendu('Délais du dossier', lignes, doute, echeance=futures[0][0] if futures else '', echeance_source=futures[0][2] if futures else '')


def options(c):
    from .strategie56122 import cadre
    try:
        objectif = cadre(c.desk, c.mid, 'agent')['objectif']                # la limite de négociation, confidentielle, n'est jamais reprise
    except Exception:   # noqa: BLE001 — cadre jamais ouvert
        objectif = ''
    dits = [] if objectif else L.souhaits(c.pieces())
    lignes = ['Objectif du client : %s' % (objectif or ('non renseigné. Ce que le client vous écrit :' if dits else 'non renseigné'))] + ['- « %s » (%s)' % x for x in dits]
    if any(e['nature'] == 'analyse' for e in c.plan['etapes']):
        lignes.append('Options comparées et conseil : voir l’étape « Analyser le dossier », partie 6.')
    if c.profil != 'impaye':
        lignes += ['', 'Points à trancher', '- le résultat visé et le délai acceptable ;', '- la voie : amiable, au fond, en urgence ;', '- les pièces qui manquent encore.']
        delais = L.delais_courts(c.pieces(), c.jour)
        if delais:
            lignes += ['', 'À trancher d’abord : un délai court'] + ['- %s — %s' % (_fr(x['le']), _delai(x)) for x in delais]
        return _rendu('Points de stratégie', lignes, [None if objectif else 'Objectif lu dans la lettre du client : confirmez-le.' if dits else 'L’objectif du client n’est pas renseigné.'], _sources(c.pieces()))
    vus = trouvees(c.pieces())
    lignes += ['', 'Compte'] + (_compte(c.plan) or ['Aucun montant relevé.'])
    livree, contestee = 'livraison' in vus, 'reponse' in vus
    collective = procedure_collective(c.pieces())
    if collective:
        limite, _ = limite_declaration(c.pieces())
        lignes += ['', 'À lire d’abord : procédure collective', '« %s » (%s)' % (collective[0][1], collective[0][0]), REGLE_COLLECTIVE,
                   'Date limite calculée : %s.' % _fr(limite) if limite else 'Date de publication non trouvée dans les pièces : cherchez-la au BODACC.',
                   'La voie amiable et l’action en paiement ne restent utiles que contre une caution, un codébiteur, ou pour une créance née après le jugement.']
    lignes += ['', '1. Demander un justificatif',
               'Utile %s.' % ('si une pièce doit encore être complétée' if livree else 'ici : aucune preuve de livraison ou d’exécution repérée au dossier'),
               '', '2. Voie amiable', 'Lettre de mise en demeure, avec un délai de paiement. %s' % ('La contestation trouvée au dossier appelle une réponse sur le fond.' if contestee else 'Aucune contestation repérée dans les pièces.'),
               '', '3. Procédure', '%s' % ('Les pièces trouvées permettent de préparer une action en paiement.' if livree and 'facture' in vus else 'Preuves encore incomplètes : une action serait fragile en l’état.')]
    r = _rendu('Déclarer la créance, ou trois autres voies' if collective else 'Trois voies possibles', lignes, _doutes(c.plan) + [None if objectif else 'Objectif lu dans la lettre du client : confirmez-le.' if dits else 'L’objectif du client n’est pas renseigné.',
                                                                  'Une contestation figure au dossier : lisez-la avant de choisir.' if contestee else None], _sources(c.pieces()))
    r['voies'] = ['declaration', 'justificatif', 'amiable', 'procedure'] if collective else True
    return r


def kit_audience(c):
    lignes, r = [], None
    if c.table('audiences5688'):
        r = c.desk.db.execute("SELECT title,juridiction,starts FROM audiences5688 WHERE matter=? AND statut='a_venir' ORDER BY starts LIMIT 1", (c.mid,)).fetchone()
    lignes.append('Audience : %s%s' % (r['juridiction'] or r['title'] or 'juridiction à préciser', ' — ' + _fr(str(r['starts'])[:10]) if r['starts'] else '') if r else 'Audience : aucune date enregistrée')
    lignes += ['', 'Pièces à emporter'] + ['- ' + p['nom'] for p in c.pieces()[:80]]
    acte = next((x for x in c.precedents.values() if x['nature'] == 'acte'), None)
    if acte:
        lignes += ['', 'Dernier acte : %s' % acte['titre']]
    if c.profil == 'impaye':
        lignes += ['', 'Compte à l’audience'] + (_compte(c.plan) or ['Aucun montant relevé.'])
    return _rendu('Préparation de l’audience', lignes, [None if r else 'Aucune audience n’est enregistrée dans l’agenda du dossier.', 'Le dossier de plaidoirie se compose dans l’agenda du dossier, « Préparer mon audience ».'],
                  _sources(c.pieces()), echeance=str(r['starts'])[:10] if r and r['starts'] else '', echeance_source='Audience du dossier' if r and r['starts'] else '')


def note_suites(c):
    lignes = []
    if c.profil == 'impaye':
        s = A.solde(c.plan)
        lignes += ['Compte'] + (_compte(c.plan) or ['Aucun montant relevé.'])
        if s['connu']:
            lignes.append(A.solde_dit(s) if s['solde'] < 0 else 'Le compte confirmé est soldé.' if not s['solde'] else 'Reste à recevoir : %s.' % A.euros(s['solde']))
    n = 0
    if c.table('suites56109'):
        for o in c.desk.db.execute("SELECT o.passage,o.echeance FROM suites_obligations56109 o JOIN suites56109 s ON s.id=o.suite WHERE s.matter=? AND s.etat='ouverte' AND o.statut='confirmee' "
                                   'ORDER BY o.echeance LIMIT 60', (c.mid,)):
            lignes.append('- %s%s' % (o['passage'], ' — ' + _fr(o['echeance']) if o['echeance'] else ''))
            n += 1
    return _rendu('Suites du dossier', lignes or ['Aucune décision ni accord enregistré.'], _doutes(c.plan) + [None if n else 'Aucune obligation enregistrée : ajoutez la décision ou l’accord dans les suites du dossier.'])


def prefacture(c):
    from . import facturation56121 as F
    F.detecter(c.desk, mids=[c.mid])
    lignes = []
    for p in F.propositions(c.desk, SYSTEME, c.mid, detecter_avant=False):
        lignes += ['%s : %s HT' % (p['libelle_propose'], A.euros(p['total_ht_cents'] or p['provision_cents'] or 0)), p['motif']]
        lignes += ['- %s : %s' % (e.get('libelle') or '', A.euros(int(e['montant_cents'] or 0))) for e in p['elements'][:40]] + ['']
    return _rendu('Honoraires à préparer', lignes or ['Aucun temps ni forfait à facturer pour ce dossier.'], ['Rien n’est facturé : la facture se prépare et s’émet dans la facturation du dossier.'])


def controle_final(c):
    from .cloture5697 import preparer
    p, lignes, doute = preparer(c.desk, SYSTEME, c.mid), [], []
    for x in p['controles']:
        etat = str(x.get('etat') or '')
        lignes.append('- %s : %s' % (x['libelle'], {'bloquant': 'à régler', 'ok': 'en ordre'}.get(etat, 'à vérifier')))
        if etat == 'bloquant':
            doute.append('%s : à régler avant la clôture.' % x['libelle'])
    if c.profil == 'impaye' and A.solde(c.plan)['connu'] and not A.solde_eteint(c.plan):
        doute.append('Le compte n’est pas soldé : reste %s.' % A.euros(A.solde(c.plan)['solde']))
    return _rendu('Contrôles avant clôture', lignes, doute + ['La clôture se décide dans le dossier : rien n’est clos ici.'])


# ------------------------------------------------------------------------------------------------ rédaction par l'IA
def modele(desk):
    from .ia_travaux134 import config
    from .model import Model
    return Model(config(desk))


def ia_locale(desk):
    """L'IA qui rédigerait est-elle celle du cabinet ? Une analyse part seule en IA locale ; avec une IA externe, il faut le clic de l'avocat."""
    from .model import routed_config
    from .moteur56118 import est_local
    try:
        cfg = routed_config(desk.c, 'assistant')
    except Stop:
        return True                      # aucune IA disponible : la file le dira et attendra
    return est_local(cfg)


ANALYSE = (
    'Analyse ce dossier pour l’avocat qui le traite. C’est une note interne, qui prépare sa décision. Sept parties, avec ces titres :\n'
    '1. L’essentiel : trois phrases au plus. Qui demande quoi à qui, où en est l’affaire, ce qui presse.\n'
    '2. Les faits qui comptent : la date, le fait, la pièce. Seulement ceux qui changent la solution. Dis quand deux pièces se contredisent, et laquelle paraît la plus sûre.\n'
    '3. Les délais : pour chaque délai qui court, l’événement de départ, la durée, la règle ou la clause, la date de fin. Si la règle ne figure ni dans les pièces ni dans les textes joints, écris « règle à vérifier ».\n'
    '4. Ce qu’il faut prouver : chaque condition de la demande%s, la pièce qui la prouve, ou « non prouvé ». Ce que l’autre partie a reconnu par écrit. Puis nos points faibles, franchement, '
    'et chaque erreur du client : une date, une somme, un fait ou un droit que les pièces ou les textes contredisent. Commence chacune par « Erreur du client : ».\n'
    '5. Les arguments de l’autre partie, et ce qu’il faut y opposer.\n'
    '6. Les options : %s. Pour chacune, l’avantage, le risque et ce qu’elle suppose. Puis l’option conseillée, et pourquoi. '
    'Sous le titre « Sommes réclamables », énumère chaque somme que le client peut réclamer avec l’option conseillée, une par une, avec les sommes accessoires ; donne à chacune le nom et la cause que son texte lui donne, et ne compte jamais deux fois le même dommage. '
    'Une somme due par mois, par semaine ou par facture se compte autant de fois : écris le nombre et le calcul. '
    'Sous le titre « Sommes à écarter », mets celles que le client souhaite et qui ne sont pas dues ou que l’option conseillée exclut, avec la raison. '
    'Si le texte qui la fonde n’est pas joint, nomme quand même la somme, sans la chiffrer, et écris « texte à vérifier ».\n'
    '7. Ce qui manque : les pièces à obtenir et les questions à poser au client, la plus utile d’abord.\n'
    'Reprends chaque consigne, limite et condition du client, et dis lesquelles sont confidentielles.\n'
    'Une page et demie au plus. Rien qui ne vienne des pièces ou des textes joints.')


POSTURE = (
    '\n\nCet écrit est destiné à un tiers. C’est l’avocat du client qui signe : écris en son nom (« nous », « notre client »), sauf un écrit que la loi fait signer au client lui-même '
    '(convocation ou lettre de licenciement, congé donné par le bailleur) : écris-le alors au nom du client. N’écris jamais que le dossier sera transmis à un avocat. '
    'Ne dis au destinataire ni notre délai pour agir, ni ce qui nous manque. N’annonce aucune instruction, décision ou démarche du client qui ne figure pas dans les pièces, et ne vise jamais la lettre du client à son avocat. Chaque somme demandée a sa propre cause : ne demande pas deux fois la réparation du même dommage. '
    'N’écris pas « à vérifier » dans l’écrit : là où une information manque, laisse un crochet qui la nomme.')


def _rediger(c, question, combien=30, grille=False):
    from .approfondi133 import rediger
    from .conflicts500 import gate
    gate(c.desk, c.mid)
    if not any(p['texte'] for p in c.pieces()):
        raise Stop('pieces_absentes134')
    index = c.index()
    with closing(index.db):
        lisibles = {p['chemin']: p['etag'] for p in c.pieces()}
        from .recherche5695 import pieces_ecartees
        trouve = index.fast_sources(c.dossier, [question], {**(c.desk.c.get('documents') or {}), 'max_documents_per_mail': combien, 'toutes134': True, 'ecartees134': pieces_ecartees(c.desk, c.mid)})
        sources = [s for s in (trouve[0] if trouve else []) if s['path'] in lisibles]
        if not sources:
            raise Stop('pieces_absentes134')
        r = rediger(c.desk, modele(c.desk), question, sources, index, c.dossier, {p['chemin']: n for n, p in enumerate(c.pieces(), 1)}, grille)      # les numéros de l'inventaire
    if not r or not str(r.get('answer') or '').strip():
        raise Stop('reponse_ia_vide')
    return nommer_textes(str(r['answer']).strip(), r.get('droit134')), [r.get('statut134')] + [nommer_textes(x, r.get('droit134')) for x in r.get('limits') or []], {'contre': list(r.get('contradicteur134') or []), 'grille': list(r.get('grille134') or [])}, [{'chemin': x['path'], 'etag': lisibles[x['path']]} for x in sources]


def _couvertes(c):
    return ['P%d %s' % (n, p['nom']) for n, p in enumerate(c.pieces(), 1) if L.entre_avocats(p)]


def _reperes(c):
    """Ce que le programme lit dans les pièces et que l'IA oubliait : lettre entre avocats, procédure collective d'un dossier contentieux."""
    out, secretes = '', _couvertes(c)
    if secretes:
        out += '\n\n' + SECRET_AVOCATS % ', '.join(secretes)
    collective = procedure_collective(c.pieces()) if c.profil == 'contentieux' else []
    if collective:
        limite, _ = limite_declaration(c.pieces())
        out += '\n\nUne procédure collective paraît au dossier (%s). Si notre client est créancier : %s %s' % (collective[0][0], REGLE_COLLECTIVE, REGLE_ANTERIEURE)
        out += ' Date limite calculée depuis la publication lue au dossier : %s.' % _fr(limite) if limite else ''
    return out


def analyse(c):
    collective = procedure_collective(c.pieces()) if c.profil == 'impaye' else []
    voies = 'déclarer la créance au mandataire judiciaire, agir contre une caution s’il y en a une' if collective else 'demander un justificatif au client, mettre en demeure à l’amiable, agir en paiement' if c.profil == 'impaye' else 'celles que les pièces permettent, deux à quatre'
    question = ANALYSE % (' (l’engagement, l’exécution, l’exigibilité, le montant)' if c.profil == 'impaye' else '', voies)
    if c.profil == 'impaye' and A.solde(c.plan)['connu']:
        question += '\n\nMontants retenus par l’avocat, seuls à employer :\n' + _montants(c, bool(collective))
    delais = L.delais_courts(c.pieces(), c.jour)
    if delais:
        question += '\n\nDélais calculés par AxiorHub depuis les pièces, à reprendre dans la partie 3 :\n' + '\n'.join('- %s — %s.' % (_fr(x['le']), _delai(x)) for x in delais)
    if collective:
        question += '\n\nLe débiteur paraît en procédure collective (%s). %s' % (collective[0][0], REGLE_COLLECTIVE)
    question += _reperes(c)
    if c.etape['consigne']:
        question += '\n\nConsigne de l’avocat : ' + c.etape['consigne']
    texte, doute, plus, sources = _rediger(c, question, grille=True)
    lignes, n = [sans_numeros_internes(texte)], 8
    contestes = _ecarts_de_delai(delais, texte) + _sans_redite([x for x in doute if x and re.match(_CONTESTE, x)], texte)
    if c.profil == 'impaye' and not collective and A.solde(c.plan)['connu']:
        contestes = _ecarts_de_compte(c, texte) + contestes
    if contestes:      # la bonne valeur restait au milieu des vérifications, et l'acte reprenait la mauvaise
        lignes[:0] = ['**À lire d’abord : %s par les contrôles (partie %d).**' % ('un point est contesté' if len(contestes) == 1 else '%d points sont contestés' % len(contestes), n), '']
        lignes += ['', '**%d. Points à trancher avant de valider**' % n, ''] + ['- ' + x for x in contestes]
        n += 1
    dites = consignes(c.pieces())
    if dites:      # mot pour mot : une consigne ne dépend pas de ce que l'IA en a retenu
        lignes += ['', '**%d. Ce que le client demande ou vous confie (à ne pas révéler)**' % n, ''] + ['- « %s » (%s)' % x for x in dites]
        n += 1
    if plus['grille']:      # l'avocat relit et corrige ici ; une fois l'analyse validée, ces parties guident l'acte
        lignes += ['', '**%d. Grille des preuves**' % n, '', tableau(plus['grille'])]
        n += 1
    if plus['contre']:
        lignes += ['', '**%d. Lecture à la place de l’autre partie, à vérifier**' % n, ''] + ['- ' + x for x in plus['contre']]
    return _rendu('Analyse du dossier', lignes, doute, sources)


_CONTESTE = r'Deux (?:lectures différentes, à trancher|corrections se contredisent|contrôles se contredisent)|Correction non posée'
_SOMMES = re.compile(r'^\W*sommes? (?:r[ée]clam|due|demand|que )', re.I)


def sommes_de_l_analyse(texte):
    """[(nom, ligne)] : les sommes que l'analyse validée dit réclamables, une par ligne de la liste. L'acte les reprend toutes, ou l'avocat sait laquelle manque."""
    out, dedans = [], False
    for x in str(texte or '').split('\n'):
        nu = re.sub(r'\*\*|__', '', x).strip()
        if re.match(r'\W*sommes?\b.*(?:[ée]cart|non due|pas due|exclu)', nu, re.I) and not re.match(r'[-*•–]\s', nu):
            dedans = False
        elif _SOMMES.match(nu) and not re.match(r'[-*•–]\s', nu):
            dedans = True
        elif dedans and re.match(r'(?:[-*•–]|\d{1,2}[.)])\s+', nu) and not x.strip().startswith('**'):
            if re.match(r'\W*(?:aucune somme|n[ée]ant|sans objet)', nu, re.I):      # « Aucune somme n'est réclamable » : rien à reprendre dans l'acte
                continue
            ligne = re.sub(r'^(?:[-*•–]|\d{1,2}[.)])\s+', '', nu)
            out.append((re.split(r'\s*[(:]', ligne)[0].strip()[:120], ligne[:400]))
        elif dedans and nu:
            break
    return out[:12]


def sommes_absentes(sommes, texte):
    """[ligne] : aucun montant de cette somme ne figure dans le projet. Une somme non chiffrée est cherchée par son nom."""
    ecrits, plates = {V._centimes(m) for m in V._MONTANT.finditer(texte)}, [fold(x) for x in texte.split('\n')]      # noqa: SLF001

    def nommee(nom):      # « Indemnités de congés payés » et « indemnité compensatrice de congés payés » : la même somme
        mots = [m for m in re.findall(r'[a-z]{4,}', fold(nom)) if not re.match(r'indemnit|somme|montant|compensat|dommages', m)] or [fold(nom)]
        return any(all(m in x for m in mots) for x in plates)
    return [ligne for nom, ligne in sommes if not (
        {V._centimes(m) for m in V._MONTANT.finditer(re.sub(r'\([^()]*(?:×|calcul|x \d)[^()]*\)', '', ligne))} & ecrits if V._MONTANT.search(ligne) else nommee(nom))]      # noqa: SLF001


def _analyse_validee(c):
    return next((x for x in c.precedents.values() if x['nature'] == 'analyse' and x['valide']), None)


def _consigne(c):
    e = c.etape
    if c.profil == 'impaye':
        demande = {'justificatif': 'Rédige la lettre au client du cabinet qui demande les justificatifs manquants, en les nommant.',
                   'amiable': 'Rédige la lettre de mise en demeure amiable adressée au débiteur : rappel des faits prouvés, somme réclamée, réponse mesurée aux contestations, délai de paiement précis. Entre '
                             'professionnels, réclame aussi les pénalités de retard et l’indemnité forfaitaire de 40 € par facture en retard (article L. 441-10 du code de commerce), à part du solde.',
                   'declaration': 'Rédige le projet de déclaration de créance adressé au mandataire judiciaire ou au liquidateur : le créancier, le débiteur, le jugement d’ouverture, la somme due au jour du jugement (échue, à échoir), '
                                  'le mode de calcul des intérêts, les sûretés s’il y en a, les pièces jointes. Ne réclame aucun paiement.',
                   'procedure': 'Rédige le projet d’assignation en paiement : faits prouvés, discussion, demandes chiffrées, pièces visées.'}.get(e['branche'], 'Rédige le projet : %s.' % e['titre'])
        s = A.solde(c.plan)
        if s['connu']:
            demande += '\n\nMontants retenus par l’avocat, seuls à employer :\n' + _montants(c, e['branche'] == 'declaration')
        else:
            demande += '\n\nAucun montant n’est encore confirmé : laisse chaque somme entre crochets.'
    else:
        demande = 'Rédige la consultation demandée dans ce dossier.' if c.profil == 'conseil' else ('Rédige le projet d’acte que demande la stratégie retenue : l’acte de procédure adressé à la juridiction (requête, assignation, conclusions), ou la lettre à l’autre partie. '
                                                                                               'Jamais une lettre au client du cabinet.' if c.profil == 'contentieux' else 'Rédige le projet d’acte de ce dossier : %s.' % e['titre'])
    analysee = _analyse_validee(c)
    if analysee:                         # validée, donc relue et corrigée par l'avocat ; elle guide, elle ne part jamais
        demande += '\n\nAnalyse interne validée par l’avocat. Suis-la ; ne révèle au destinataire ni nos faiblesses ni nos options :\n' + analysee['texte'][:12000]
        demande += '\n\nUn point que l’analyse dit contesté ou à trancher n’est pas acquis : ne l’affirme pas. Une erreur du client ne se reprend pas.'
        sommes = sommes_de_l_analyse(analysee['texte']) if c.profil == 'contentieux' and e['branche'] != 'justificatif' else []
        option = L.conseil(analysee['texte']) if c.profil == 'contentieux' else ''
        if option:                       # le projet reprenait la demande du client, contre l'analyse
            demande += '\n\nOption conseillée par l’analyse, à suivre sauf si la stratégie retenue dit autre chose :\n' + option
        if sommes:                       # la demande principale se perdait dans une longue analyse
            demande += '\n\nSommes de l’analyse. Reprends-les toutes, chacune sous son nom, avec son montant et son calcul, sauf celle que la stratégie retenue, l’option conseillée ou un texte joint écarte :\n' + '\n'.join('- ' + x for _, x in sommes)
    strategie = next((x for x in c.precedents.values() if x['nature'] == 'strategie' and x['valide']), None)
    if strategie:
        demande += '\n\nStratégie retenue par l’avocat :\n' + strategie['texte'][:4000]
    delais = L.delais_courts(c.pieces(), c.jour) if c.profil == 'contentieux' else []
    if delais:
        demande += '\n\nDélai court pour saisir le juge :\n' + '\n'.join('- %s — %s.' % (_fr(x['le']), _delai(x)) for x in delais) + (
            '\nSi c’est à notre client d’agir, l’écrit à rédiger est celui qui saisit la juridiction, pas une lettre.')
    if c.profil != 'conseil' and e['branche'] != 'justificatif':
        demande += POSTURE + _reperes(c)
    if e['consigne']:
        demande += '\n\nConsigne de l’avocat : ' + e['consigne']
    return demande


_MARQUE = re.compile(r'\s*[(\[]\s*(?:texte )?(?:à|a) (?:vérifier|confirmer)[^)\]]{0,240}[)\]]', re.I)


def sans_marques(texte):
    """(texte, [phrase]) : un « (à vérifier) » s'adresse à l'avocat, pas au destinataire. Il quitte l'écrit, et la phrase est montrée à côté."""
    phrases = [' '.join(re.split(r'(?<=[.;!?])\s+|\n', texte[:m.start()])[-1].split()) for m in _MARQUE.finditer(texte)]
    return _MARQUE.sub('', texte), [x for x in dict.fromkeys(phrases) if x]


def _ecrite(centimes, texte):
    """La somme figure dans le texte, avec ou sans centimes, quelle que soit l'espace des milliers."""
    chiffres = re.sub(r'[\s.]', '', fold(texte))
    entier, _, cents = A.euros(centimes).replace('\u202f', '').replace(' €', '').partition(',')
    return bool(re.search(r'(?<!\d)%s,%s' % (entier, cents), chiffres) or cents == '00' and re.search(r'(?<!\d)%s(?:€|euros|,00)' % entier, chiffres))


def _ecarts_de_delai(delais, texte):
    """[constat] : le texte retient, pour un délai calculé depuis les pièces, une date un peu plus tardive. L'avocat voit la plus proche."""
    plat, out = fold(texte), []
    for x in delais:
        fin = date.fromisoformat(x['le'])
        suivantes = [fin + timedelta(days=n) for n in range(1, 11)]
        autres = [j for j in suivantes if fold(_fr(j.isoformat())) in plat or j.strftime('%d/%m/%Y') in plat]
        if autres:
            out.append('%s : AxiorHub retient par prudence le %s ; le texte écrit aussi le %s. Agissez avant la première de ces dates.' % (x['titre'], _fr(x['le']), _fr(autres[0].isoformat())))
    return out


_SAISINE = re.compile(r'\bplaise (?:au|a la|a)\b|\bl.an deux mille|^[\W_]*(?:projet d.\s?|acte d.\s?)?(?:assignation|requete|conclusions|declaration (?:d.appel|de creance|d.opposition)|opposition a )', re.M)
_AU_GREFFE = re.compile(r'\b(?:greffe|greffier|greffiere)\b')


def _lettre_sans_effet(delais, texte, jour):
    """[constat] : un délai pour saisir le juge court encore, et le projet n'est qu'une lettre."""
    tete = fold(texte)[:1500]      # une opposition se forme aussi par une lettre au greffe : l'adresse et l'objet le disent
    if _SAISINE.search(tete) or re.search(r'\bpar ces motifs\b', fold(texte)) or _AU_GREFFE.search(tete[:250]):
        return []
    return ['Ce projet est une lettre : elle n’arrête pas le délai qui finit le %s (%s). Préparez aussi l’acte qui saisit le juge, ou faites payer avant cette date.' % (_fr(x['le']), x['titre'])
            for x in delais if x['le'] >= jour.isoformat()]


_INACHEVE = re.compile(r'\b(?:le|la|les) (?:relev[ée]|document|pi[èe]ce|texte|extrait|source)s? (?:fourni|transmis|communiqu[ée])e?s? ne (?:mentionn|pr[ée]cis|indiqu|di)\w* (?:ni|pas|aucun)\b|\b(?:la source|les pi[èe]ces (?:lues|fournies|du dossier)|les (?:éléments|elements|informations) (?:fournie?s|du dossier)) ne (?:permet(?:tent)?|pr[ée]cisent?|dit|disent) pas\b', re.I)


def _notes_restees(texte):
    """[phrase] : une remarque de travail laissée dans l'écrit, que l'autre partie lirait."""
    return [' '.join(x.split())[:300] for x in re.split(r'(?<=[.;!?])\s+|\n', texte) if _INACHEVE.search(x)]


def _sans_redite(points, texte):
    """Les points à trancher, une fois chacun. Une correction proposée qui n'apporte ni date ni somme nouvelle répète l'analyse : elle reste dans les vérifications."""
    out, vus, lectures = [], set(), []
    connus = set(re.findall(r'\d+(?:[.,]\d+)?', texte))
    for x in points:
        phrase, _, autre = x.partition(' » ; ')
        cle = re.sub(r'[^a-z0-9]', '', fold(phrase.partition('«')[2]))[:80]
        lecture = re.sub(r'[^a-z0-9]', '', fold(autre.partition(':')[2]))
        if x.startswith('Correction') and (cle in vus or cle and lecture.startswith(cle[:60]) and not set(re.findall(r'\d+(?:[.,]\d+)?', autre)) - connus):
            continue
        if lecture and any(SequenceMatcher(None, lecture, y).ratio() > 0.85 for y in lectures):
            continue
        out.append(x)
        vus.add(cle)
        lectures.append(lecture)
    return out


def _ecarts_de_compte(c, texte):
    """[constat] : ce que le programme calcule depuis les factures confirmées et que le texte ne dit pas."""
    jour, vues, du = c.jour.isoformat(), [x for x in _factures(c) if x[0]['confirme']], A.solde(c.plan)['solde']
    futures, echues = [x for x in vues if x[1] >= jour], sum(1 for x in vues if x[1] < jour)
    out = []
    if futures:
        du = max(0, du - sum(m['centimes'] for m, _, _ in futures))
    if not _ecrite(du, texte):
        out.append('%s (%s) ne figure pas dans le texte.' % ('La somme échue au %s' % _fr(jour) if futures else 'Le solde confirmé', A.euros(du)))
    if echues and re.search(r'indemnite forfaitaire', fold(texte)) and not _ecrite(4000 * echues, texte):
        out.append('Indemnité forfaitaire : 40,00 € par facture en retard, soit %s pour %d facture(s) échue(s). Le texte dit autre chose.' % (A.euros(4000 * echues), echues))
    return out + ['La facture du %s n’est exigible que le %s : elle ne peut pas encore être réclamée comme échue.' % (_fr(m['le']), _fr(x)) for m, x, _ in futures]


def projet(c):
    texte, doute, plus, sources = _rediger(c, _consigne(c))
    texte, marques = sans_marques(texte)
    doute += ['À vérifier avant l’envoi : « %s »' % x for x in marques]
    if c.etape['branche'] != 'justificatif' and c.profil != 'conseil':      # la lettre qui demande un justificatif part au client lui-même
        texte, visees = L.sans_lettre_du_client(texte, c.pieces())
        doute[:0] = ['Le projet visait la lettre confidentielle du client. Le renvoi est retiré ; vérifiez que cette phrase peut sortir du cabinet : « %s »' % x[:400] for x in visees]
        texte, secretes = L.sans_lettre_du_client(texte, c.pieces(), L.entre_avocats)
        doute[:0] = ['Le projet s’appuyait sur une lettre entre avocats non officielle, couverte par le secret professionnel. Supprimez ce qu’il en rapporte : « %s »' % x[:400] for x in dict.fromkeys(secretes + L.cite_un_avocat(texte, c.pieces()))]
        texte, tues, siennes = L.sans_confidence(texte, c.pieces())
        doute[:0] = ['« %s » n’est écrit que dans la lettre du client à son avocat. Vérifiez qu’il veut le dire à l’autre partie.' % x for x in siennes]
        doute[:0] = ['Phrase retirée du projet : elle révélait une somme que le client vous a demandé de taire. « %s »' % x[:400] for x in tues]
        doute[:0] = ['Remarque de travail restée dans le projet, à retirer avant l’envoi : « %s »' % x for x in _notes_restees(texte)]
        doute[:0] = ['Le projet annonce une décision du client qui n’est pas au dossier : « %s »' % x for x in L.decisions_annoncees(texte, c.pieces())]
    texte = sans_numeros_internes(texte, 'retirer' if c.etape['branche'] in ('justificatif', 'amiable') else 'numero')
    s = A.solde(c.plan)
    if c.etape['branche'] in ('amiable', 'procedure') and procedure_collective(c.pieces()):
        doute.insert(0, 'Le débiteur paraît en procédure collective : ce projet n’est utile que contre une caution ou pour une créance née après le jugement.')
    if c.profil == 'impaye' and c.etape['branche'] in ('amiable', 'procedure', 'declaration') and s['connu']:
        if c.etape['branche'] != 'declaration':
            doute[:0] = _ecarts_de_compte(c, texte)
        elif not _ecrite(s['solde'], texte):
            doute.insert(0, 'Le solde confirmé (%s) ne figure pas dans le texte.' % A.euros(s['solde']))
    if c.profil == 'contentieux' and c.etape['branche'] != 'justificatif' and _analyse_validee(c):
        doute[:0] = _ecarts_de_delai(L.delais_courts(c.pieces(), c.jour), texte)
        doute[:0] = _lettre_sans_effet(L.delais_courts(c.pieces(), c.jour), texte, c.jour)
        doute[:0] = ['Somme de l’analyse absente du projet : %s' % x for x in sommes_absentes(sommes_de_l_analyse(_analyse_validee(c)['texte']), texte)]
    rappel = ['Avant l’envoi, consigne du client : « %s » (%s)' % x for x in consignes(c.pieces())] if c.etape['branche'] != 'justificatif' else []
    return _rendu(c.etape['titre'], [texte], doute + rappel + plus['contre'] + _doutes(c.plan), sources)


PRODUCTEURS = {f.__name__: f for f in (controle_entree, inventaire, chronologie, fiche_dates, analyse, options, projet, kit_audience, note_suites, prefacture, controle_final)}


def produire(contexte):
    f = PRODUCTEURS.get(contexte.etape['sortie'])
    if f is None:
        raise Stop('producteur134_inconnu')
    return f(contexte)
