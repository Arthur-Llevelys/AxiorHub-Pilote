"""5.6.134 (lot AZ) : ce qu'AxiorHub prépare à chaque étape d'un dossier.

Un producteur lit ce que le dossier contient déjà (pièces lues, échéances, audiences, facturation, contrôles de clôture) et rend un projet à relire.
Il n'envoie rien, ne dépose rien, ne confirme rien et ne crée aucune donnée ailleurs que dans la conduite.

- Seule la rédaction d'un acte passe par l'IA (``approfondi133``) ; tout le reste est lu et calculé, et marche IA éteinte.
- Un montant trouvé dans une pièce est PROPOSÉ : il ne compte dans le solde qu'une fois confirmé par l'avocat.
- Ce qui manque est dit en clair, jamais comblé."""
from contextlib import closing
from datetime import date
import re

from . import az134 as A
from .common import Stop, fold, load_matters, matter_display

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
_FUTUR = re.compile(r'\b(?:a (?:payer|regler|effectuer)|sera|seront|proposons|propose|sous huit|a venir|attendu|demandons|mise en demeure|impaye|en attente)\b')
_REFERENCE = re.compile(r'\b(?:facture|avoir)\s*(?:n\s?[°ºo]\s*)?:?\s*([a-z]{0,5}[-/]?\d[\w/-]{1,24})')
ATTENDUES = (                       # impayé commercial : ce qu'on cherche dans les pièces
    ('commande', 'Contrat, devis accepté ou commande', r'\b(devis|bon de commande|contrat|commande)\b'),
    ('facture', 'Facture', r'\bfacture\b'),
    ('livraison', 'Preuve de livraison ou d’exécution', r'\b(bon de livraison|bordereau de livraison|proces-verbal de reception|pv de reception|recepisse)\b'),
    ('relance', 'Relance ou mise en demeure', r'\b(relance|mise en demeure)\b'),
    ('reponse', 'Réponse ou contestation du débiteur', r'\b(conteste\w*|contestation|reclamation|malfacon\w*)\b'),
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
    """{famille: [noms]} d'après le nom ou le début du texte."""
    out = {}
    for p in pieces:
        t = fold(p['nom'].replace('_', ' ').replace('-', ' ') + ' ' + p['texte'][:1500])
        for cle, _, motif in ATTENDUES:
            if re.search(motif, t):
                out.setdefault(cle, []).append(p['nom'])
    return out


def montants_du_texte(texte, nom):
    """Montants proposés par une pièce : total d'une facture, avoir, paiement constaté. Jamais une somme annoncée ou demandée."""
    from .pieces56117 import dates_du_texte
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
        lignes.append('Solde confirmé : %s' % A.euros(s['solde']))
    return lignes


def _doutes(plan):
    n = sum(1 for x in plan['compte'] if not x['confirme'] and not x['ecarte'])
    return ['%d montant(s) à confirmer avant de compter dans le solde.' % n] if n else []


# ------------------------------------------------------------------------------------------------ étapes sans IA
def controle_entree(c):
    from .approfondi133 import parties
    client, procedure = parties(c.desk, c.mid)
    adverses = []
    if c.table('dossier_parties5697'):
        cols = {r[1] for r in c.desk.db.execute('PRAGMA table_info(dossier_parties5697)')}
        if {'dossier_id', 'nom', 'role'} <= cols:
            adverses = [r['nom'] for r in c.desk.db.execute("SELECT nom,role FROM dossier_parties5697 WHERE dossier_id=?", (c.mid,)) if r['role'] == 'adverse']
    lignes = ['Dossier : %s' % matter_display(c.dossier), 'Client : %s' % (client or 'non renseigné'), 'Partie adverse : %s' % (', '.join(adverses) or 'non renseignée')]
    if procedure:
        lignes.append('Procédure : %s' % procedure)
    lignes.append('Type : %s' % A.PROFILS[c.profil])
    from .conflicts500 import matter_gate_state
    e = matter_gate_state(c.desk, c.mid)
    conflit = 'à examiner' if e['gated'] else ('examiné' if e['status'] == 'examine' else 'aucune recherche enregistrée')
    lignes += ['Conflit d’intérêts : %s' % conflit, 'Pièces lues : %d' % len([p for p in c.pieces() if p['texte']])]
    return _rendu('Contrôle d’ouverture', lignes, [None if client else 'Le client n’est pas renseigné.', None if adverses else 'La partie adverse n’est pas renseignée.',
                                                   None if e['status'] == 'examine' else 'Vérifiez l’absence de conflit d’intérêts.', 'Vérifiez l’identité du client et la convention d’honoraires.'])


def inventaire(c):
    from .pieces56117 import dates_du_texte
    pieces, lignes, montants = c.pieces(), [], []
    for n, p in enumerate(pieces, 1):
        d = dates_du_texte(p['texte'][:4000])
        lignes.append('%d. %s%s%s' % (n, p['nom'], ' — ' + _fr(d[0]) if d else '', '' if p['texte'] else ' — texte non lu'))
        montants += montants_du_texte(p['texte'], p['nom'])
    vus, manque = trouvees(pieces), []
    if c.profil == 'impaye':
        lignes += ['', 'Pièces utiles à un impayé']
        for cle, libelle, _ in ATTENDUES:
            lignes.append('- %s : %s' % (libelle, ', '.join(vus.get(cle, [])[:4]) or 'non trouvée'))
        manque = ['%s : non trouvée dans le dossier.' % libelle for cle, libelle, _ in ATTENDUES if cle in ('commande', 'facture', 'livraison') and cle not in vus]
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
                for d in dates_du_texte(phrase)[:2]:
                    faits.setdefault((d, fold(phrase)[:160]), (phrase, []))[1].append(p['nom'])
    lignes = ['%s — %s (%s)' % (_fr(d), phrase, ', '.join(sorted(set(noms))[:3])) for (d, _), (phrase, noms) in sorted(faits.items())]
    return _rendu('Chronologie', lignes[:300] or ['Aucune date trouvée dans les pièces lues.'],
                  ['Phrases reprises des pièces : retenez celles qui comptent.', '%d autres dates ne sont pas affichées.' % (len(lignes) - 300) if len(lignes) > 300 else None], _sources(c.pieces()))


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
    prochaines.sort()
    lignes = ['%s — %s' % (_fr(d), t) for d, t, _ in prochaines] or ['Aucune échéance enregistrée pour ce dossier.']
    if c.profil == 'impaye':
        doute.append('Vérifiez la prescription de la créance à partir de la date d’exigibilité de chaque facture.')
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
    lignes = ['Objectif du client : %s' % (objectif or 'non renseigné')]
    if c.profil != 'impaye':
        lignes += ['', 'Points à trancher', '- le résultat visé et le délai acceptable ;', '- la voie : amiable, au fond, en urgence ;', '- les pièces qui manquent encore.']
        return _rendu('Points de stratégie', lignes, [None if objectif else 'L’objectif du client n’est pas renseigné.'], _sources(c.pieces()))
    vus = trouvees(c.pieces())
    lignes += ['', 'Compte'] + (_compte(c.plan) or ['Aucun montant relevé.'])
    livree, contestee = 'livraison' in vus, 'reponse' in vus
    lignes += ['', '1. Demander un justificatif',
               'Utile %s.' % ('si une pièce doit encore être complétée' if livree else 'ici : la preuve de livraison n’est pas au dossier'),
               '', '2. Voie amiable', 'Lettre de mise en demeure, avec un délai de paiement. %s' % ('La contestation trouvée au dossier appelle une réponse sur le fond.' if contestee else 'Aucune contestation trouvée au dossier.'),
               '', '3. Procédure', '%s' % ('Les pièces trouvées permettent de préparer une action en paiement.' if livree and 'facture' in vus else 'Preuves encore incomplètes : une action serait fragile en l’état.')]
    r = _rendu('Trois voies possibles', lignes, _doutes(c.plan) + [None if objectif else 'L’objectif du client n’est pas renseigné.',
                                                                  'Une contestation figure au dossier : lisez-la avant de choisir.' if contestee else None], _sources(c.pieces()))
    r['voies'] = True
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
            lignes.append('Le compte confirmé est soldé.' if s['solde'] <= 0 else 'Reste à recevoir : %s.' % A.euros(s['solde']))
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
    from .model import Model, routed_config
    return Model(routed_config(desk.c, 'assistant'))


def _consigne(c):
    e = c.etape
    if c.profil == 'impaye':
        demande = {'justificatif': 'Rédige la lettre au client du cabinet qui demande les justificatifs manquants, en les nommant.',
                   'amiable': 'Rédige la lettre de mise en demeure amiable adressée au débiteur : rappel des faits prouvés, somme réclamée, réponse mesurée aux contestations, délai de paiement.',
                   'procedure': 'Rédige le projet d’assignation en paiement : faits prouvés, discussion, demandes chiffrées, pièces visées.'}.get(e['branche'], 'Rédige le projet : %s.' % e['titre'])
        s = A.solde(c.plan)
        if s['connu']:
            demande += '\n\nMontants retenus par l’avocat, seuls à employer :\n' + '\n'.join(x for x in _compte(c.plan) if 'à confirmer' not in x)
        else:
            demande += '\n\nAucun montant n’est encore confirmé : laisse chaque somme entre crochets.'
    else:
        demande = 'Rédige la consultation demandée dans ce dossier.' if c.profil == 'conseil' else 'Rédige le projet d’acte de ce dossier : %s.' % e['titre']
    strategie = next((x for x in c.precedents.values() if x['nature'] == 'strategie' and x['valide']), None)
    if strategie:
        demande += '\n\nStratégie retenue par l’avocat :\n' + strategie['texte'][:4000]
    if e['consigne']:
        demande += '\n\nConsigne de l’avocat : ' + e['consigne']
    return demande


def projet(c):
    from .approfondi133 import rediger
    from .conflicts500 import gate
    gate(c.desk, c.mid)
    if not any(p['texte'] for p in c.pieces()):
        raise Stop('pieces_absentes134')
    question, index = _consigne(c), c.index()
    with closing(index.db):
        trouve = index.fast_sources(c.dossier, [question], {**(c.desk.c.get('documents') or {}), 'max_documents_per_mail': 12})
        lisibles = {p['chemin']: p['etag'] for p in c.pieces()}
        sources = [s for s in (trouve[0] if trouve else []) if s['path'] in lisibles]
        if not sources:
            raise Stop('pieces_absentes134')
        r = rediger(c.desk, modele(c.desk), question, sources, index, c.dossier)
    if not r or not str(r.get('answer') or '').strip():
        raise Stop('reponse_ia_vide')
    texte, s = str(r['answer']).strip(), A.solde(c.plan)
    doute = [r.get('statut134')] + list(r.get('limits') or [])
    if c.profil == 'impaye' and c.etape['branche'] in ('amiable', 'procedure') and s['connu']:
        chiffres = re.sub(r'[\s.]', '', fold(texte))
        entier, _, cents = A.euros(s['solde']).replace('\u202f', '').replace(' €', '').partition(',')
        if entier + ',' + cents not in chiffres and (cents != '00' or not re.search(r'(?<!\d)%s(?:€|euros|,00)' % entier, chiffres)):
            doute.insert(0, 'Le solde confirmé (%s) ne figure pas dans le texte.' % A.euros(s['solde']))
    return _rendu(c.etape['titre'], [texte], doute + _doutes(c.plan), [{'chemin': x['path'], 'etag': lisibles[x['path']]} for x in sources])


PRODUCTEURS = {f.__name__: f for f in (controle_entree, inventaire, chronologie, fiche_dates, options, projet, kit_audience, note_suites, prefacture, controle_final)}


def produire(contexte):
    f = PRODUCTEURS.get(contexte.etape['sortie'])
    if f is None:
        raise Stop('producteur134_inconnu')
    return f(contexte)
