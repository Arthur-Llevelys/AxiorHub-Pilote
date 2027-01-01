"""5.6.134 (J134-22) : le citateur. Une référence juste ne suffit pas : le texte cité doit dire ce que la phrase lui fait dire.

Après la rédaction, chaque phrase qui cite un article ou une décision est comparée au texte lu à la source. L'avis de l'IA ne compte que si elle recopie le passage du texte qui
le montre ; sinon la référence reste « à vérifier ». Un texte cité que personne n'a lu, même recopié dans une pièce adverse, est dit « non lu », jamais « vérifié ».
Fonctions pures : le modèle arrive par ``appeler(systeme, utilisateur, schema)``, les textes par ``lus`` ([{'id', 'titre', 'reference', 'texte'}])."""
import re

from .references56108 import Connues, extraire

MAX_PHRASES = 20
TAILLE_TEXTE = 24_000          # au-delà, le texte n'est pas coupé pour tenir : la référence reste à vérifier
AVIS = {'appuie': 'verifiee', 'en_partie': 'approximative', 'dit_autre_chose': 'contraire'}
SCHEMA = {'type': 'object', 'required': ['citations'], 'properties': {'citations': {'type': 'array', 'maxItems': MAX_PHRASES, 'items': {
    'type': 'object', 'required': ['numero', 'extrait', 'avis', 'correction'], 'properties': {
        'numero': {'type': 'integer'}, 'extrait': {'type': 'string'}, 'avis': {'type': 'string', 'enum': [*AVIS, 'ne_sait_pas']}, 'correction': {'type': 'string'}}}}}}


def _phrases(texte):
    """[(début, fin, phrase)] : une ligne, coupée aux fins de phrase ; « art. L. 441-10 » n'en est pas une."""
    for ligne in re.finditer(r'[^\n]+', texte):
        debut = ligne.start()
        for m in re.finditer(r'(?<=[.;!?])\s+(?=[«"A-ZÀ-Ü])', ligne.group()):
            if re.search(r'\b(?:art|al|L|R|D|A|n°|cass|civ|com|soc|crim|ch|M|Me|Mme|c|p)\.$', ligne.group()[:m.start()], re.I):
                continue
            yield debut, ligne.start() + m.start(), texte[debut:ligne.start() + m.start()]
            debut = ligne.start() + m.end()
        yield debut, ligne.end(), texte[debut:ligne.end()]


_INTERNE = re.compile(r'art::D\d{1,2}')
_NOTRE_NUMERO = re.compile(r'\s*[,;(]\s*(?:D\d{1,2}\b[\s,;)]*)*$')
_SUSPENDU = re.compile(r"\s+(?:du|des?|de la|de l['’]|d['’])\s*$", re.I)      # « article 64-1 du » : le texte s'arrêtait avant le nom du décret


_PROCEDURE = re.compile(r"jugement d.ouverture|\bouvert\w* par|signifi|notifi|injonction de payer|redressement|liquidation|sauvegarde|proc[ée]dure collective", re.I)


def fait_du_dossier(phrase, ref, pieces):
    """Le jugement qui ouvre la procédure du dossier, ou l'ordonnance signifiée, figure dans les pièces : c'est un fait, pas une jurisprudence invoquée. Un pourvoi numéroté, une
    décision de la Cour de cassation ou du Conseil d'État n'entrent jamais ici, même recopiés dans une pièce."""
    return bool(ref.get('type') == 'decision' and str(ref.get('cle')).startswith('date:') and ref.get('code') not in ('cass', 'ce', 'cc', 'cedh', 'cjue') and _PROCEDURE.search(phrase)
                and any(r['cle'] == ref['cle'] for p in pieces for r in extraire(str(p.get('texte') or ''))))


_CLAUSE = re.compile(r"(?:articles?|art\.|clauses?)\s*(?:n°\s*)?\d[\d.\-]*(?:\s*(?:,|et|ou)\s*\d[\d.\-]*)*\s+(?:du|de la|des|de l[’']|de (?:ce|cet|cette|ces|son|sa|ses|leur|leurs|notre|votre|mon|ma))\s*(?:pr[ée]sente?s?\s+|m[êe]me\s+|dite?\s+)?"
                     r"(?:contrat|bail|statuts|convention|pacte|protocole|avenant|accord|transaction|conditions|r[èe]glement (?:int[ée]rieur|de copropri[ée]t[ée])|compromis|promesse|devis|police|acte|cahier des charges|cgv|cgu)(?!\s+collecti)", re.I)


def clause_d_une_piece(texte, debut):
    """« l'article 9 de ce contrat », « article 4 des statuts » : une clause du dossier, pas un texte de loi à lire."""
    return bool(_CLAUSE.match(str(texte)[debut:debut + 140]))


def citations(texte):
    """[{'phrase', 'references': [réf.]}] : une ligne par phrase qui cite au moins une source juridique."""
    refs, out = extraire(texte), []
    for a, b, phrase in _phrases(str(texte or '')):
        ici = list({r['cle']: r for r in refs if a <= r['debut'] < b and not _INTERNE.fullmatch(r['cle']) and not clause_d_une_piece(texte, r['debut'])}.values())      # « art. L. 1232-2, D1 » : D1 est notre numéro, pas un article
        if ici:
            out.append({'phrase': phrase.strip(), 'references': ici})
    return out


_ENTRE_GUILLEMETS = re.compile(r'[«“"]\s*([^«»“”"]{12,}?)\s*[»”"]')


def _nu(t):
    return ' '.join(re.sub(r'[^\w%,]+|,(?!\d)', ' ', str(t or '').casefold()).split())


def clauses(texte, pieces):
    """[(phrase, [pièce])] : phrase qui recopie, entre guillemets, un passage d'une pièce : clause d'un contrat, phrase d'une lettre."""
    plats, out = [(p, ' %s ' % _nu(p.get('texte'))) for p in pieces], []
    for _, _, phrase in _phrases(str(texte or '')):
        ici = [p for q in _ENTRE_GUILLEMETS.findall(phrase) if len(_nu(q).split()) >= 3 for p, t in plats if ' %s ' % _nu(q) in t]
        if ici:
            out.append((phrase.strip(), list({p['id']: p for p in ici}.values())))
    return out


def lu(ref, lus):
    """Le texte lu qui porte cette référence dans son titre ; None s'il n'a pas été lu. Un texte qui la cite seulement ne compte pas."""
    return next((d for d in lus if Connues([str(d.get('reference') or ''), str(d.get('titre') or '')]).connue(ref)), None)


def non_lues(texte, lus):
    """Références du texte dont la source n'a pas été lue, sans doublon."""
    return list({r['cle']: r for c in citations(texte) for r in c['references'] if not lu(r, lus)}.values())


def invite(lot):
    textes = list({d['id']: d for _, _, ds in lot for d in ds}.values())
    return ('TEXTES LUS À LA SOURCE :\n%s\n\nPHRASES À CONTRÔLER :\n%s\n\nPour chaque phrase, compare ce qu’elle fait dire à la source et ce que la source dit vraiment. Vérifie la condition, la durée, le point de '
            'départ, le montant, la personne visée, l’exception, l’alinéa. Pour une clause, vérifie quel manquement elle vise et qui doit la somme : une clause sur le retard de paiement du client ne répond pas à un '
            'retard de livraison du vendeur. Une phrase qui énonce la règle générale reste juste même si elle ne cite pas une exception prévue pour un autre cas : ne la corrige que si elle affirme quelque chose que '
            'l’exception dément. Ne juge pas les faits de l’affaire : la source ne les connaît pas tous.\n'
            '« numero » : le numéro de la phrase ; « extrait » : le passage de la source qui le montre, recopié mot pour mot ; « avis » : appuie si la source dit bien cela ; en_partie si la phrase oublie une '
            'condition ou une limite qui change la solution ; dit_autre_chose si la source dit le contraire ou ne parle pas de cela ; ne_sait_pas si le texte ne permet pas de trancher. « correction » : si l’avis '
            'est en_partie ou dit_autre_chose, la phrase entière réécrite pour être exacte, avec les mêmes faits ; sinon vide.'
            % ('\n\n'.join('%s : %s\n<<<\n%s\n>>>' % (d['id'], d['titre'], d['texte']) for d in textes),
               '\n'.join('%d. (%s) %s' % (n, ', '.join(d['id'] for d in ds), c['phrase']) for n, c, ds in lot)))


def _lots(suivis):
    """Phrases groupées par texte cité, sans dépasser ``TAILLE_TEXTE`` caractères de textes par appel."""
    lot, pris = [], {}
    for x in sorted(suivis, key=lambda x: [d['id'] for d in x[2]]):
        neufs = {d['id']: len(d['texte']) for d in x[2] if d['id'] not in pris}
        if lot and sum(pris.values()) + sum(neufs.values()) > TAILLE_TEXTE:
            yield lot
            lot, pris, neufs = [], {}, {d['id']: len(d['texte']) for d in x[2]}
        lot.append(x)
        pris.update(neufs)
    if lot:
        yield lot


_COLLECTIVE = re.compile(r"sauvegarde|redressement|liquidation judiciaire|proc[ée]dure collective", re.I)
_OUVERTE = re.compile(r"\bbodacc\b|mandataire judiciaire|administrateur judiciaire|\bliquidateur\b|d[ée]claration de cr[ée]ance|jugement[^.\n]{0,160}(?:sauvegarde|redressement|liquidation)|"
                      r"(?:plac[ée]e?|admise?) en (?:sauvegarde|redressement|liquidation)", re.I)
_RESERVE = re.compile(r"\s*[,;(]?\s*\b(?:sauf|sous r[ée]serve|[àa] moins|hors)\b[^.;]*?(?:sauvegarde|redressement|liquidation judiciaire|proc[ée]dure collective)[^.;]*", re.I)


def sans_exception_etrangere(phrase, correction, pieces):
    """La correction, sans la réserve « sauf redressement judiciaire… » qu'elle ajoute quand aucune pièce ne parle d'une telle procédure : la loi la prévoit, l'affaire non, et la lettre
    offrirait un argument au débiteur. '' si, sans elle, il ne reste rien à corriger."""
    if not correction or not pieces or _COLLECTIVE.search(phrase) or not _COLLECTIVE.search(correction) or any(_OUVERTE.search(p['titre'] + ' ' + p['texte']) for p in pieces if str(p.get('id'))[:1] != 'D'):
        return correction
    def mots(x):
        return re.findall(r'\w+', x.lower())
    allegee = _RESERVE.sub('', correction)
    if set(mots(phrase)) - set(mots(allegee)) and len(mots(allegee)) < len(mots(phrase)):      # la réserve était au milieu : la suite de la phrase serait perdue
        return ''
    return '' if mots(allegee) == mots(phrase) else allegee


def controler(texte, lus, appeler, systeme, objet, fondee, deja=(), pieces=()):
    """[{'phrase', 'reference', 'etat': 'verifiee' | 'approximative' | 'contraire' | 'non_lue' | 'a_verifier', 'extrait', 'correction'}]. ``deja`` : verdicts d'une version précédente,
    gardés pour les seules phrases restées identiques. ``objet(réponse)`` : dictionnaire lu ; ``fondee(extrait, texte)`` : le passage existe vraiment.
    ``pieces`` : une clause recopiée d'une pièce est contrôlée de la même façon ; ces lignes portent ``piece`` et ne comptent pas comme des textes de droit."""
    connus, out, suivis = {x['phrase']: x for x in deja}, [], []
    for c in citations(texte):
        if c['phrase'] in connus:
            out.append(connus[c['phrase']])
            continue
        c = {**c, 'references': [r for r in c['references'] if not fait_du_dossier(c['phrase'], r, pieces)]}
        if not c['references']:
            continue
        trouves = [(r, lu(r, lus)) for r in c['references']]
        manque = [_NOTRE_NUMERO.sub('', r['brut']) for r, d in trouves if not d]
        ligne = {'phrase': c['phrase'], 'reference': ', '.join(dict.fromkeys(manque or [_SUSPENDU.sub('', _NOTRE_NUMERO.sub('', r['brut'])) for r in c['references']])), 'etat': 'non_lue' if manque else 'a_verifier', 'extrait': '', 'correction': ''}
        out.append(ligne)
        textes = list({d['id']: d for _, d in trouves if d}.values())
        if not manque and sum(len(d['texte']) for d in textes) <= TAILLE_TEXTE and len(suivis) < MAX_PHRASES:
            suivis.append((len(suivis) + 1, c, textes, ligne))
    prises = {x['phrase'] for x in out}
    for phrase, ds in clauses(texte, pieces):
        if phrase in prises:
            continue
        ligne = connus.get(phrase) or {'phrase': phrase, 'reference': ', '.join(d['titre'] for d in ds), 'etat': 'a_verifier', 'extrait': '', 'correction': '', 'piece': True}
        out.append(ligne)
        if phrase not in connus and sum(len(d['texte']) for d in ds) <= TAILLE_TEXTE and len(suivis) < MAX_PHRASES:
            suivis.append((len(suivis) + 1, {'phrase': phrase}, ds, ligne))
    par_numero = {n: (ds, ligne) for n, _, ds, ligne in suivis}
    for lot in _lots([x[:3] for x in suivis]):
        for x in objet(appeler(systeme, invite(lot), SCHEMA)).get('citations') or []:
            if not isinstance(x, dict) or x.get('numero') not in {n for n, _, _ in lot} or x.get('avis') not in AVIS:
                continue
            ds, ligne = par_numero[x['numero']]
            extrait = ' '.join(str(x.get('extrait') or '').split())
            if not any(fondee(extrait, d['texte']) for d in ds):      # sans passage exact du texte, l'avis ne vaut rien
                continue
            etat, correction = AVIS[x['avis']], ' '.join(str(x.get('correction') or '').split())
            utile = sans_exception_etrangere(ligne['phrase'], correction, pieces)
            if correction and not utile and etat == 'approximative':      # seul reproche : une exception étrangère à l'affaire
                etat = 'verifiee'
            correction = utile
            ligne.update(etat=etat, extrait=extrait[:400], correction=correction[:900] if etat != 'verifiee' and correction != ligne['phrase'] else '')
    return out


_COMMENTAIRE = re.compile(r"\b(?:relev[ée]|document|pi[èe]ce|texte|extrait|source)s? (?:fourni|transmis|communiqu[ée]|cit[ée])e?s? (?:ne |n[’'])", re.I)
_SOMME = re.compile(r'\d(?:[\d\s.\u00a0\u202f]*\d)?(?:,\d{1,2})?(?=\s*(?:€|euros?\b))')


def _perd(phrase, correction):
    """La correction commente la source, ou retire une somme d’une ligne de liste : une demande ne se vide pas en silence. Elle reste, et l'avocat voit l'écart."""
    sommes = lambda t: {re.sub(r'[\s.\u00a0\u202f]', '', m).removesuffix(',00') for m in _SOMME.findall(t)}      # noqa: E731
    return bool(_COMMENTAIRE.search(correction) and not _COMMENTAIRE.search(phrase)) or bool(re.match(r'\s*(?:[*•-]|\d+[.)])\s', phrase)) and len(sommes(correction)) < len(sommes(phrase))


def reprises(verdicts):
    """Retouches posées par le programme : la phrase fausse est remplacée, jamais laissée à côté de la bonne."""
    out = []
    for x in verdicts:
        if x['correction'] and not _perd(x['phrase'], x['correction']):
            texte, puce = x['correction'], re.match(r'(?:[*•-]|\d+[.)])\s+', x['phrase'])
            if texte.count('**') % 2 != x['phrase'].count('**') % 2:      # un gras ouvert et jamais fermé salit toute la suite
                texte = texte.replace('**', '')
            if puce and not re.match(r'(?:[*•-]|\d+[.)])\s', texte):
                texte = puce[0] + texte
            out.append({'geste': 'remplacer', 'passage': x['phrase'], 'texte': texte})
    return out


_D = r'(?:[Pp]i[èe]ces?\s*(?:n°\s*)?)?D\d+'
_P = r'(?:[Pp]i[èe]ces?\s*(?:n°\s*)?)?P\d+'


def nommer_textes(texte, droit):
    """« D3 » devient « art. L. 1234-1 » là où la ligne ne nomme pas déjà cet article : le rédacteur de l'acte ne voit pas nos repères, et sans la règle il en invente une."""
    noms = {}
    for d in droit or ():
        titre = str(d.get('reference') or d.get('title') or d.get('titre') or '')
        m = re.search(r'\b([LRDA])\.?\s?(\d+(?:-\d+)*)', titre)
        nu = None if m else re.search(r'\bart(?:icle|\.)\s*(\d+(?:-\d+)*)', titre, re.I)
        if m:
            noms[d['id']] = ('%s. %s' % (m[1], m[2]), r'\b%s\.?\s?%s(?![\d-])' % (m[1], re.escape(m[2])), '')
        elif nu:                         # « article 48 » ne dit rien sans son code
            s = re.search(r'\b(?:(code)\b[^,;()]*|(loi)\b[^,;()]*|(d[ée]cret)\b[^,;()]*)', titre, re.I)
            source = '' if not s else ' %s %s' % ('de la' if s[2] else 'du', s[0].strip()[0].lower() + s[0].strip()[1:])
            noms[d['id']] = (nu[1], r'\bart(?:icles?|s?\.)\s*%s(?![\d-])' % re.escape(nu[1]), source)

    def ligne(x):
        def nom(m):
            a = noms.get(m[3])
            if not a:
                return m[0]
            deja, coupe = re.search(a[1], x, re.I), ', ' if m[1] else ''
            if deja and not m[2]:
                return m[4] or ''
            return coupe + (m[2] or 'art. ') + a[0] + ('' if m[4] or deja else a[2]) + (m[4] or '')
        x = re.sub(r'(/|\b)((?:[Aa]rt(?:icles?|s?\.)\s*)?)(D\d{1,2})\b(?![-.]?\d)(\s+(?:du\s+|de la\s+)?(?:[Cc]ode|[Ll]oi|[Dd][ée]cret)\b)?', nom, x)
        return re.sub(r'\s*[,;/]\s*(?=\))', '', re.sub(r'\s*\(\s*[/,;]?\s*\)', '', x))
    return '\n'.join(ligne(x) for x in str(texte or '').split('\n')) if noms else str(texte or '')


def sans_numeros_internes(texte, pieces='garder'):
    """« D5 » désigne un texte de loi lu par AxiorHub : le destinataire ne le connaît pas. ``pieces`` : 'garder' les « P2 » ;
    'numero' : « pièce n° 2 » (acte) ; 'retirer' : les renvois entre parenthèses disparaissent (lettre), les autres deviennent « pièce n° 2 »."""
    suite = r'(?:\s*(?:,|;|et)\s*%s)*'
    texte = re.sub(r'\s*[(\[]%s%s[)\]]' % (_D, suite % _D), '', str(texte or ''))
    texte = re.sub(r'\s*(?:,|;|—|-)\s*%s(?=\s*[)\],;.])' % _D, '', texte)
    texte = re.sub(r'([(\[])\s*%s\s*[,;]\s*' % _D, r'\1', texte)
    texte = re.sub(r'(\b(?:articles?|art\.)\s+[LRD]\.?\s?\d[\d-]*(?:\s+(?:du|de la)\s+[Cc]ode[^(),.;\n]{0,45}?)?)\s*\((?:[Pp]i[èe]ce\s*n°\s*|P)\d+\)', r'\1', texte)      # un article de loi n'est pas une pièce du dossier
    texte = re.sub(r'(\b(?:articles?|art\.)\s+(?:[LRD]\.?\s?)?\d[\d-]*\s+(?:du|de la|de l[’\'])\s*(?:[Cc]ode|[Ll]oi|[Dd][ée]cret|[Oo]rdonnance)\b[^().;\n]{0,80}?)\s*\((?:[Pp]i[èe]ce\s*n°\s*|P)\d+\)', r'\1', texte)
    if pieces == 'garder':
        return texte
    if pieces == 'retirer':
        texte = re.sub(r'\s*[(\[]%s%s[)\]]' % (_P, suite % _P), '', texte)
    texte = re.sub(r'\b(selon|dans|par|d[’\']après) (?=P\d+\b)', r'\1 la ', texte)
    return re.sub(r'\b(?:([Pp])i[èe]ces?\s*(?:n°\s*)?)?P(\d+)\b', lambda m: '%sièce n° %s' % (m[1] or 'p', m[2]), texte)
