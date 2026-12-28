"""5.6.134 : ce que les pièces disent, lu sans IA et mot pour mot, pour la conduite d'un dossier.

- L'objectif du client, tel qu'il l'écrit à son avocat ; l'autre partie, telle que les factures la nomment. Proposés, jamais enregistrés.
- Les délais courts pour saisir un juge, quand la pièce qui les fait courir est au dossier. La date rendue est la plus proche possible, « à vérifier ».
- La lettre confidentielle du client n'est jamais visée comme pièce dans un écrit qui sort du cabinet."""
from datetime import date, timedelta
import re

from .common import fold
from .controles134 import _phrases, _nu

_MOIS = r'(?:janvier|f[ée]vrier|mars|avril|mai|juin|juillet|ao[ûu]t|septembre|octobre|novembre|d[ée]cembre)'
_DATE_DE_TEXTE = re.compile(r"\b(?:lois?|d[ée]crets?|directives?|r[èe]glements?\s+\(?(?:ue|ce)\)?|ordonnances?(?=\s+n))(?:\s+(?:modifi[ée]e?|n\s?[°ºo]\s*[\d/-]+))*\s+du\s+(?:1er|\d{1,2})\s+%s\s+\d{4}" % _MOIS, re.I)
_AU_CONSEIL = re.compile(r"\bconfidentiel|[àa] (?:son|sa|leur|notre|mon|l[’'])\s?(?:avocat|conseil)", re.I)
_VEUT = re.compile(r"\bje (?:veux|souhaite|demande|voudrais|tiens [àa]|pr[ée]f[èe]re|refuse)\b|\bnous (?:voulons|souhaitons|demandons|pr[ée]f[ée]rons|tenons [àa])\b|"
                   r"^\W*(?:assignez|r[ée]clamez|demandez|faites|contestez|obtenez|attaquez|poursuivez|r[ée]pondez|r[ée]digez|pr[ée]parez|[ée]crivez|d[ée]fendez|r[ée]cup[ée]rez)\b", re.I)
_SECRET = re.compile(r"\bentre nous\b|\bconfidentiel|\b[àa] vous seule?\b|\bpour vous seule?\b|\bne (?:le|la|les|lui|leur|m[’'])\b", re.I)


def sans_dates_de_textes(phrase):
    """« la loi du 6 juillet 1989 » est le nom d'un texte, pas un fait du dossier."""
    return _DATE_DE_TEXTE.sub('', str(phrase or ''))


_CONFRERE = re.compile(r"\b(?:mon |ma |tr[èe]s )?(?:ch[eè]re?s? )(?:confr[èe]re|cons[œo]e?ur)|\bvotre (?:bien )?(?:d[ée]vou[ée]e? )?(?:confr[èe]re|cons[œo]e?ur)\b|\bconfraternel", re.I)


def entre_avocats(piece):
    """Lettre entre avocats sans la mention « officielle » : couverte par le secret professionnel (art. 66-5 de la loi du 31 décembre 1971)."""
    t = piece['texte'][:20_000]
    return bool(_CONFRERE.search(t) and not re.search(r'\bofficiel(?:le)?s?\b', piece['nom'] + ' ' + t, re.I))


def au_conseil(piece):
    """Lettre ou note confidentielle du client à son avocat, d'après son nom ou ses premiers mots."""
    return bool(_AU_CONSEIL.search('%s \n%s' % (piece['nom'], piece['texte'][:200])))


def souhaits(pieces, limite=4):
    """[(phrase, pièce)] : ce que le client écrit vouloir, mot pour mot, sans ce qu'il confie."""
    out = []
    for p in pieces:
        if au_conseil(p):
            for x in (y.strip(' «»"“”') for y in _phrases(p['texte'])):
                if _VEUT.search(x) and not _SECRET.search(x) and 8 <= len(x) <= 400 and all(x != y for y, _ in out):
                    out.append((x, p['nom']))
    return out[:limite]


def adverse_des_factures(pieces, client=''):
    """Le débiteur que nomment les factures (« Client : … »), s'il n'y en a qu'un et si ce n'est pas notre client."""
    noms = {}
    for p in pieces:
        if re.search(r'\bfacture\b', fold(p['nom'] + ' ' + p['texte'][:40])):
            m = re.search(r'\bClient\s*:\s*([^\n;,]{3,80}?)(?=\s*(?:[,;\n]|\.(?:\s|$)|$))', p['texte'])
            if m:
                noms.setdefault(fold(m[1]).strip(), m[1].strip())
    if len(noms) != 1:
        return ''
    cle, nom = next(iter(noms.items()))
    return '' if client and (cle in fold(client) or fold(client).strip() in cle) else nom


# (clé, le dossier en parle, la phrase qui fait courir, mois, jours, « … », règle). La date rendue est la plus proche des dates soutenables.
_DELAIS = (
    ('copropriete', r'\bcopropri', r'proces[- ]verbal[^.]{0,60}(?:premiere presentation|notifi|remis|recu)', 2, 0, 'Contester l’assemblée générale devant le tribunal judiciaire',
     'deux mois à compter de la notification du procès-verbal, à peine de déchéance (art. 42 de la loi du 10 juillet 1965). Le jour de la première présentation de la lettre recommandée compte, pas son retrait : art. 64-1 du décret du 17 mars 1967. Une lettre au syndic n’arrête pas ce délai'),
    ('injonction', r'\binjonction de payer', r'injonction de payer[^.]{0,80}signifi|signifi[^.]{0,80}injonction de payer|\bsignifi[^.]{0,40}\bordonnance\b(?! de refere)', 1, 0, 'Former opposition à l’injonction de payer',
     'un mois à compter de la signification (art. 1416 du code de procédure civile ; départ différent si elle n’a pas été faite à personne)'),
    ('refere', r'', r'ordonnance de refere[^.]{0,80}signifi|signifi[^.]{0,80}ordonnance de refere', 0, 15, 'Faire appel de l’ordonnance de référé', 'quinze jours à compter de la signification (art. 490 du code de procédure civile)'),
    ('appel', r'', r'jugement[^.]{0,80}signifi|signifi[^.]{0,80}jugement', 1, 0, 'Faire appel du jugement', 'un mois à compter de la signification (art. 538 du code de procédure civile ; quinze jours en matière gracieuse et devant certains juges)'),
    ('rupture', r'', r'lettre de licenciement|licenci[^.]{0,60}notifi|notifi[^.]{0,60}licenci', 12, 0, 'Saisir le conseil de prud’hommes sur la rupture du contrat', 'douze mois à compter de la notification de la rupture (art. L. 1471-1 du code du travail)'),
    ('administratif', r'\b(?:prefet|prefecture|maire|mairie|tribunal administratif|recteur|ministre)\b', r'(?:decision|arrete|refus)[^.]{0,80}notifi|notifi[^.]{0,80}(?:decision|arrete|refus)', 2, 0,
     'Saisir le tribunal administratif', 'deux mois à compter de la notification (art. R. 421-1 du code de justice administrative ; plus court pour certaines décisions, dont l’obligation de quitter le territoire)'),
    ('bail_commercial', r'\bbail commercial|\bbaux commerciaux|\bl\. ?145-41', r'commandement[^.]{0,120}(?:signifi|delivr|remis)|(?:signifi|delivr|remis)[^.]{0,80}commandement', 1, 0,
     'Payer, ou saisir le juge pour obtenir des délais et la suspension de la clause résolutoire',
     'un mois à compter du commandement (art. L. 145-41 du code de commerce). Une lettre de contestation n’arrête pas ce délai'),
    ('parfait_achevement', r'\b(?:travaux|chantier|ouvrage|maitre d[’\' ]ouvre)', r'reception (?:des travaux|du chantier|de l[’\' ]ouvrage)|proces[- ]verbal de reception|travaux[^.]{0,60}\breceptionnes|\breception[^.]{0,30}(?:avec|sans|sous) reserve', 12, 0,
     'Assigner au titre de la garantie de parfait achèvement',
     'un an à compter de la réception (art. 1792-6 du code civil). Une mise en demeure n’arrête pas ce délai : il faut une demande en justice, même en référé'),
)


def delais_courts(pieces, aujourdhui):
    """[{'le', 'texte', 'piece'}] : délais pour saisir un juge que les pièces font courir. Rien si la phrase ne porte pas de date."""
    from .pieces56117 import dates_du_texte
    from .producteurs134 import _plus_mois
    out, tout = [], fold(' '.join(p['texte'] for p in pieces))
    for cle, contexte, motif, mois, jours, titre, regle in _DELAIS:
        if contexte and not re.search(contexte, tout):
            continue
        vues = []
        for p in pieces:
            if au_conseil(p):                # le client se trompe souvent de point de départ : la preuve est ailleurs
                continue
            for phrase in _phrases(p['texte']):
                f = fold(phrase)
                m = re.search(motif, f)
                if m and not re.search(r'\bsera (?:notifi|signifi)|\ba (?:notifier|signifier)\b', f):
                    coupe = m.end() if len(f) == len(phrase) else 0
                    dates = dates_du_texte(sans_dates_de_textes(phrase[coupe:])) or dates_du_texte(sans_dates_de_textes(phrase))
                    vues += [(d, p['nom']) for d in dates[:1] if d <= aujourdhui.isoformat()]
        if vues:
            depart, nom = max(vues)
            fin = _plus_mois(depart, mois) if mois else (date.fromisoformat(depart) + timedelta(days=jours)).isoformat()
            if fin >= (aujourdhui - timedelta(days=365)).isoformat():
                out.append({'cle': cle, 'le': fin, 'depart': depart, 'titre': titre, 'regle': regle, 'piece': nom})
    return sorted(out, key=lambda x: x['le'])


def conseil(texte):
    """L'option que l'analyse conseille, avec sa raison : l'acte doit la suivre."""
    lignes = str(texte or '').split('\n')
    for i, x in enumerate(lignes):
        nu = re.sub(r'[*_#]', '', x).strip(' -•')
        m = re.match(r'(?:l[’\'])?option (?:conseill[ée]e|recommand[ée]e)\s*(?::|—|-)?\s*(.*)', nu, re.I)
        if m:
            suite = [m[1]] if m[1] else []
            for y in lignes[i + 1:]:
                plat = re.sub(r'[*_#]', '', y).strip()
                if not plat and suite:
                    break
                if re.match(r'\d{1,2}\.\s|sommes?\b', plat, re.I) and suite:
                    break
                if plat:
                    suite.append(plat)
            return ' '.join(' '.join(suite).split())[:900]
    return ''


def _reference(n):
    return r'(?:pi[èe]ces?\s*(?:n\s?[°ºo]\s*)?|P)%d(?!\d)' % n


def sans_lettre_du_client(texte, pieces, couverte=au_conseil):
    """(texte, [phrase]) : un écrit destiné à un tiers ne vise jamais la lettre confidentielle du client. Le renvoi est retiré ; la phrase est montrée à l'avocat, qui voit ce qu'elle appuyait.
    ``couverte`` : même traitement pour une lettre entre avocats."""
    vues = []
    for n in (i for i, p in enumerate(pieces, 1) if couverte(p)):
        ref = re.compile(_reference(n), re.I)
        lignes = []
        for x in str(texte or '').split('\n'):
            if not ref.search(x):
                lignes.append(x)
                continue
            if re.match(r'^\W*%s\s*(?:[:.–—-]|\*\*)' % _reference(n), x, re.I) and len(x) < 240:      # une ligne du bordereau
                vues.append(' '.join(_nu(x).split()))
                continue

            def groupe(m):
                gardes = [y.strip() for y in re.split(r'\s*[,;]\s*|\s+et\s+', m[1]) if y.strip() and not ref.search(y)]
                return m[0][:len(m[0]) - len(m[0].lstrip())] + '(' + ', '.join(gardes) + ')' if gardes else ''
            vues += [' '.join(_nu(y).split()) for y in re.split(r'(?<=[.;!?])\s+(?=[A-ZÀ-Þ«*])', x) if ref.search(y)]
            lignes.append(re.sub(r'\s*\(([^()]*%s[^()]*)\)' % _reference(n), groupe, x, flags=re.I))
        texte = '\n'.join(lignes)
    return texte, list(dict.fromkeys(vues))


def cite_un_avocat(texte, pieces):
    """[phrase] : l'écrit rapporte une lettre entre avocats non officielle, même sans donner le numéro de la pièce."""
    from .pieces56117 import dates_du_texte
    dates = {d for p in pieces if entre_avocats(p) for d in dates_du_texte(p['texte'][:1500])[:1]}
    out = []
    for x in re.split(r'(?<=[.;!?])\s+(?=[A-ZÀ-Þ«*])|\n', str(texte or '')) if dates else []:
        if re.search(r"\b(?:lettre|courrier|courriel|correspondance|reconnai\w+)\b", x, re.I) and re.search(r"\bconseil\b|\bavocate?\b|\bconfr[èe]re\b|\bMe\b|\bma[îi]tre\b", x, re.I) and dates & set(dates_du_texte(x)):
            out.append(' '.join(_nu(x).split()))
    return out


_A_TAIRE = re.compile(r"\bentre nous\b|\bconfidentiel|\b[àa] vous seule?\b|\bpour vous seule?\b|\bgard(?:ez|er|e)[- ](?:le|la|les|[çc]a|cela)\b[^.;]{0,20}\bpour vous\b"
                      r"|\bsans (?:le |la |les )?(?:leur|lui) (?:dire|r[ée]v[ée]ler)|\bne (?:le |la |les |lui |leur )?(?:dites|r[ée]v[ée]lez|communiquez|montrez|parlez)\b|\bn[’']en (?:dites|parlez)\b", re.I)
_OFFRE = re.compile(r"\bpropos|\boffr|\btransaction|\bdispos[ée]e?s?\b|\bpr[êe]te?s? [àa]\b|\bvers(?:er|e|ement)\b|\baccept|\bconsent|\bgeste\b", re.I)


def _sommes(texte):
    from . import calculs133 as K
    from .verifs134 import _EUROS
    return {K._nombre(m[1]): ' '.join(m[0].split()) for m in _EUROS.finditer(_nu(texte))}      # noqa: SLF001


def sans_confidence(texte, pieces):
    """(texte, [phrase], [somme]) : une somme que le client confie à son avocat en demandant de la taire quitte l'écrit, avec la phrase qui l'offre à l'autre partie.
    Les autres sommes lues dans la seule lettre du client sont signalées."""
    siennes, autres = [p for p in pieces if au_conseil(p)], _sommes('\n'.join(p['texte'] for p in pieces if not au_conseil(p)))
    tues = {}
    for p in siennes:
        phrases = _phrases(p['texte'])
        for i, x in enumerate(phrases):      # « J'irais jusqu'à 2 000 €. Ne leur dites pas. » : la demande de silence suit souvent la somme
            suite = phrases[i + 1] if i + 1 < len(phrases) else ''
            if _A_TAIRE.search(x) or len(suite) < 90 and not _sommes(suite) and _A_TAIRE.search(suite):
                tues.update(_sommes(x))

    def revele(y):
        return bool(_OFFRE.search(y) and any(v in tues for v in _sommes(y)))      # l'offre révèle la limite ; le même chiffre peut être un total dû
    retirees, lignes = [], []
    for ligne in str(texte or '').split('\n') if tues else []:
        phrases = re.split(r'(?<=[.;!?])\s+(?=[A-ZÀ-Þ«*])', ligne)
        if any(revele(y) for y in phrases):
            retirees += [' '.join(_nu(y).split()) for y in phrases if revele(y)]
            ligne = ' '.join(y for y in phrases if not revele(y))
        lignes.append(ligne)
    texte = '\n'.join(lignes) if tues else texte
    confiees = _sommes('\n'.join(p['texte'] for p in siennes))
    return texte, list(dict.fromkeys(retirees)), [x for v, x in _sommes(texte).items() if v in confiees and v not in autres]


_DECISION = re.compile(r"[^.;\n]*\b(?:instructions?|mandat|d[ée]cid[ée]e?s?)\b[^.;\n]*\b(?:engager|assigner|saisir|plainte|proc[ée]dure|poursui\w+)\b[^.;\n]*[.;]?", re.I)


def decisions_annoncees(texte, pieces):
    """[phrase] : l'écrit annonce une décision du client (assigner, porter plainte) ; seul le client peut l'avoir prise."""
    dit = fold(' '.join(p['texte'] for p in pieces if au_conseil(p)))
    return [] if re.search(r'\b(?:assignez|j.ai decide|je veux (?:maintenant )?(?:les |l.|le |la )?(?:assigner|poursuivre))\b', dit) else [' '.join(m[0].split())[:300] for m in _DECISION.finditer(_nu(texte)) if 'notre client' in m[0].lower()][:3]
