"""5.6.122 (lot HV, HV1) : « Relire comme le confrère adverse » — bouton dans chaque document Word du cabinet.

L'acte est relu comme le ferait l'avocat de la partie adverse. Les objections sont COURTES, classées par effet (critique, important,
suggestion) et rangées sous quatre contrôles ; le cinquième temps est la correction, toujours décidée par l'avocat.

- **Faits et preuves** : dates contradictoires, montants sans pièce ni fait validé, pièce citée absente du bordereau, affirmation
  catégorique sans pièce (relecture contradictoire de la 4.7.0, ``adversarial470``, réutilisée telle quelle), pièce citée sans sa page,
  nature de la phrase (observation, déclaration, déduction, fait contesté) : une déduction ou une simple déclaration présentée comme un
  fait établi est signalée.
- **Fondement** : article cité sans son texte ; texte comparé entre la date utile (date des faits du dossier, ou saisie) et aujourd'hui
  par les sources locales du contrôle A1 (``controles56122.versions_a_date``) — une version différente est critique et la question
  transitoire est posée, jamais tranchée ; une version introuvable reste « non vérifiée » ; argument de la pièce adverse sans réponse
  apparente (heuristique lexicale, dite comme telle).
- **Jurisprudence** : chaque décision citée est à confronter (motifs de la juridiction et non arguments des parties, décision contraire,
  limites de transposition) ; une citation entre guillemets attribuée à la juridiction est à relire sur la décision elle-même.
- **Demandes** : montant du dispositif absent des motifs, demande développée dans les motifs et absente du dispositif, total d'un décompte
  différent de la somme de ses postes, pièce du bordereau jamais invoquée.
- **Correction** (par objection) : « Modifier » (texte de remplacement de l'extrait, proposé quand il se calcule — total d'un décompte —,
  sinon écrit par l'avocat), « Demander un justificatif » (élément noté, à demander au client depuis le dossier ; rien n'est envoyé),
  « Conserver avec un motif interne » (motif obligatoire, JAMAIS écrit dans le document). Aucun justificatif n'est fabriqué : une
  proposition de l'IA qui invoque une pièce absente de l'acte est écartée.
- **Appliquer dans Word** : les modifications retenues deviennent des propositions de la vue scindée (``vue_scindee56122``) ; chacune est
  écrite en MODIFICATION SUIVIE (révision Word) seulement au clic « Appliquer », et l'original n'est jamais remplacé.
- **Relecture approfondie par l'IA** (facultative, travail de fond ``relecture_adverse56122``) : moteur choisi par les réglages du cabinet
  (mêmes règles que la rédaction) ; une objection n'est gardée que si son extrait est recopié À L'IDENTIQUE d'un paragraphe ; une référence
  apportée par l'IA et absente de l'acte est marquée « à relire ».

Accès : page ``/documents/edit?vue=adverse&path=…`` (mêmes droits que la vue scindée ; dossier réservé : refus) ; API
``m56122/adverse/*`` (vue en GET ; relire, decider, appliquer, ia en POST, CSRF, trois rôles). Une relecture n'est visible que de la
personne qui l'a lancée. Journal d'audit : ni le texte de l'acte, ni les objections.
"""
from datetime import date
from decimal import Decimal
from html import escape as e
import hashlib
import json
from pathlib import PurePosixPath
import re
import uuid

from .common import Stop, fold
from . import suite56122 as Suite

PREFIXE = 'm56122/adverse/'
JOB = 'relecture_adverse56122'
ROLES = ('administrateur', 'avocat', 'assistant')
ROUTES_GET = ('vue',)
ROUTES_AVOCAT = ('versions', 'comparer', 'revision')
ROUTES_POST = ('relire', 'decider', 'appliquer', 'ia')
GRAVITES = (('critique', 'Critique'), ('important', 'Important'), ('suggestion', 'Suggestion'))
RANG = {g: i for i, (g, _) in enumerate(GRAVITES)}
CONTROLES = (('faits', 'Faits et preuves'), ('fondement', 'Fondement'), ('jurisprudence', 'Jurisprudence'), ('demandes', 'Demandes'))
NATURES = {'observation': 'Observation', 'declaration': 'Déclaration', 'deduction': 'Déduction', 'fait_conteste': 'Fait contesté'}
DECISIONS = {'modifier': 'Modifier', 'justificatif': 'Demander un justificatif', 'conserver': 'Conserver avec un motif interne',
             'reporter': 'Reporter : à trancher avant la remise'}      # 5.6.133 (DOC-03) : chaque objection est traitée, reportée ou écartée
PAR_CONTROLE = 12          # objections au plus par contrôle (les plus graves d'abord)
IA_MAX = 8
TEXTE_MAX = 2000
SCHEMA = '''
CREATE TABLE IF NOT EXISTS ra56122_relectures(id TEXT PRIMARY KEY, owner TEXT NOT NULL, path TEXT NOT NULL, matter TEXT NOT NULL DEFAULT '',
    source_sha TEXT NOT NULL, date_utile TEXT NOT NULL DEFAULT '', objections TEXT NOT NULL, ia_etat TEXT NOT NULL DEFAULT '', ia_resume TEXT NOT NULL DEFAULT '',
    session TEXT NOT NULL DEFAULT '', created TEXT NOT NULL, updated TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS ra56122_decisions(relecture TEXT NOT NULL, objection TEXT NOT NULL, matter TEXT NOT NULL DEFAULT '', decision TEXT NOT NULL,
    texte TEXT NOT NULL DEFAULT '', motif_interne TEXT NOT NULL DEFAULT '', etat TEXT NOT NULL DEFAULT 'retenue', acteur TEXT NOT NULL, created TEXT NOT NULL,
    PRIMARY KEY(relecture, objection));
'''
EXPORT = (('dossiers', 'relectures_adverses', 'ra56122_relectures', 'desk.sqlite3', 'matter'),
          ('dossiers', 'decisions_relecture_adverse', 'ra56122_decisions', 'desk.sqlite3', 'matter'))

MESSAGES = {
    'document_vide': 'Ce document ne contient aucun texte à relire.',
    'relecture_introuvable': 'Relecture introuvable : relancez « Relire ».',
    'objection_introuvable': 'Objection introuvable : relancez « Relire ».',
    'decision_relecture_invalide': 'Choisissez : modifier, demander un justificatif, conserver avec un motif interne ou reporter.',
    'texte_trop_long': 'Texte trop long (2 000 caractères au plus).',
    'objection_sans_ancre': 'Cette objection ne vise aucun passage précis de l’acte : modifiez le document vous-même, ou conservez-le avec un motif.',
    'correction_vide': 'Écrivez le texte qui remplacera l’extrait.',
    'justificatif_vide': 'Indiquez le justificatif à demander.',
    'motif_interne_requis': 'Indiquez le motif interne (il n’est jamais écrit dans le document).',
    'aucune_correction_retenue': 'Aucune correction retenue à appliquer : choisissez « Modifier » sur une objection.',
    'relecture_ia_en_cours': 'La relecture par l’IA est déjà en cours.',
    'reponse_illisible': 'Réponse de l’IA illisible : rien n’a été ajouté.',
    'date_invalide': 'Date utile au format AAAA-MM-JJ.',
}


MESSAGES.update({
    'fusion_manuelle':'Écart de structure ou paragraphe complexe. Comparer les originaux dans Word.',
    'validation_ou_version':'Les documents ont changé ou la validation manque. Relancer la comparaison.',
    'revision_fr_seule':'Cette comparaison juridique nécessite un dossier en droit français uniquement.',
    'reglages_word_a_controler':'Les réglages Word doivent être vérifiés manuellement.',
    'ecart_apres_revision':'Les textes divergent après révision. Aucune copie remise.',
})


def message(code):
    from .erreurs5634 import explain
    from .vue_scindee56122 import MESSAGES as MESSAGES_VS
    return MESSAGES.get(code) or MESSAGES_VS.get(code) or Suite.ERREURS.get(code) or explain(code)


# Libellés, gravité et raisonnement adverse de chaque constat (voix du confrère, sans référence d'article : rien d'invérifiable n'est affirmé)
CONSTATS = {
    # 5.6.126 (lot CA) : faits anciens sans un mot sur la prescription
    'prescription_non_traitee': ('fondement', 'important', 'Des faits datent de plus de cinq ans et la prescription n’est pas traitée.',
                                 'Le confrère soulèvera la prescription (délai de droit commun de cinq ans, article 2224 du code civil, sauf '
                                 'délai spécial) ; l’acte ne dit ni le point de départ, ni une interruption ou une suspension.'),
    'incoherence_date': ('faits', 'critique', 'Le même événement est daté de deux façons.',
                         'Le confrère relèvera la contradiction pour contester toute la chronologie et la crédibilité de l’acte.'),
    'montant_different': ('faits', 'critique', 'Le montant de l’acte diffère du fait validé du dossier.',
                          'Il opposera le chiffre retenu au dossier et soutiendra que la somme demandée n’est pas justifiée.'),
    'montant_non_retrouve': ('faits', 'important', 'Montant sans pièce ni fait validé du dossier.',
                             'Il soutiendra que la somme n’est établie par aucune pièce et en demandera le rejet.'),
    'bordereau_absent': ('faits', 'important', 'Pièces invoquées sans bordereau dans l’acte.',
                         'Il contestera la communication des pièces et pourra demander qu’elles soient écartées.'),
    'piece_manquante': ('faits', 'critique', 'Pièce citée absente du bordereau.',
                        'Il soutiendra que la pièce ne lui a pas été communiquée et demandera qu’elle soit écartée des débats.'),
    'affirmation_sans_piece': ('faits', 'important', 'Affirmation catégorique sans pièce.',
                               'Il contestera le fait : celui qui l’allègue doit le prouver, et le ton catégorique ne remplace pas une pièce.'),
    'deduction_sans_piece': ('faits', 'suggestion', 'Déduction présentée comme un fait établi.',
                             'Il distinguera ce qui est constaté de ce qui est déduit, et contestera le raisonnement faute de pièce.'),
    'declaration_seule': ('faits', 'suggestion', 'Fait reposant sur une simple déclaration.',
                          'Il contestera la force probante d’une déclaration de la partie ou d’un proche, sans élément extérieur.'),
    'piece_sans_page': ('faits', 'suggestion', 'Pièce citée sans sa page.',
                        'Il soutiendra que le passage invoqué ne se trouve pas dans la pièce ; citer la page coupe court.'),
    'argument_non_repondu': ('fondement', 'important', 'Argument de la pièce adverse sans réponse apparente.',
                             'Il reprendra cet argument en soulignant qu’il n’a pas été contredit (rapprochement lexical, à vérifier à la lecture).'),
    'article_sans_texte': ('fondement', 'important', 'Article cité sans le texte dont il relève.',
                           'Il relèvera l’imprécision et discutera le fondement : un article sans son code ou sa loi ne se vérifie pas.'),
    'texte_a_date_different': ('fondement', 'critique', 'Le texte cité a changé entre la date utile et aujourd’hui.',
                               'Il soutiendra que la version citée n’était pas applicable aux faits.'),
    'texte_a_date_non_verifie': ('fondement', 'suggestion', 'Version du texte à la date utile non vérifiée.',
                                 'Il vérifiera la version applicable à la date des faits ; aucune source locale ne permet de le faire ici.'),
    'date_utile_absente': ('fondement', 'suggestion', 'Date utile non renseignée.',
                           'Sans date des faits, la version applicable des textes cités ne peut pas être contrôlée.'),
    'decision_a_confronter': ('jurisprudence', 'suggestion', 'Décision citée : portée à confronter.',
                              'Il distinguera les motifs de la juridiction des arguments des parties reproduits dans la décision, cherchera une '
                              'décision contraire plus récente et contestera la transposition aux faits de l’espèce.'),
    'citation_a_relire': ('jurisprudence', 'important', 'Citation entre guillemets attribuée à une juridiction.',
                          'Il vérifiera que la phrase figure bien dans les motifs et non dans l’exposé des moyens d’une partie.'),
    'dispositif_sans_motif': ('demandes', 'important', 'Montant demandé au dispositif sans justification dans les motifs.',
                              'Il soutiendra que la demande n’est pas motivée et en demandera le rejet.'),
    'motif_sans_dispositif': ('demandes', 'important', 'Demande développée dans les motifs, absente du dispositif.',
                              'Il fera valoir que le juge ne statue que sur les prétentions reprises au dispositif.'),
    'decompte_total': ('demandes', 'critique', 'Total du décompte différent de la somme de ses postes.',
                       'Il relèvera l’erreur de calcul pour contester l’ensemble du décompte.'),
    'piece_non_citee': ('demandes', 'suggestion', 'Pièce du bordereau jamais invoquée.',
                        'Il s’interrogera sur la pièce omise ; une pièce utile non invoquée ne sert pas la demande.'),
    # 5.6.122 (HV9) : la décision elle-même, lue au dossier (raisonnement56122) — présence, portée, sources contraires
    'contresens_jurisprudence': ('jurisprudence', 'critique', 'La décision citée écarte la thèse que l’acte lui prête.',
                                 'Il produira la décision et lira le passage : la juridiction y rejette précisément ce que l’acte lui attribue.'),
    'citation_moyen': ('jurisprudence', 'important', 'Le passage cité est l’argument d’une partie, non la réponse de la juridiction.',
                       'Il relèvera que l’acte prête à la juridiction ce qui n’était qu’un moyen soutenu devant elle.'),
    'citation_motifs_attaques': ('jurisprudence', 'important', 'Le passage cité vient de la décision attaquée, non de la juridiction qui statue.',
                                 'Il distinguera les motifs de la décision attaquée de ceux de la juridiction dont l’acte invoque l’autorité.'),
    'citation_non_retrouvee': ('jurisprudence', 'important', 'Le passage cité ne figure pas dans la décision produite.',
                               'Il demandera où la juridiction a écrit cette phrase ; une citation introuvable affaiblit tout l’argument.'),
    'objection_ia': ('faits', 'important', '', ''),
}
DEDUCTION = re.compile(r"(?i)\b(il en r[ée]sulte|il s[’']ensuit|d[èe]s lors|n[ée]cessairement|par cons[ée]quent|ce qui d[ée]montre|d[ée]montre que|"
                       r"prouve que|ce qui [ée]tablit|il est donc)\b")
DECLARATION = re.compile(r"(?i)(?:\bselon (?:le|la|les|mme|monsieur|madame)\b|\bselon m\.|\bd[’']apr[èe]s (?:le|la|les|mme)\b|\bd[’']apr[èe]s m\.|"
                         r"\ba d[ée]clar[ée]\b|\bd[ée]clare que\b|\batteste que\b|\battestation de\b|\bt[ée]moign\w*)")
CONTESTE = re.compile(r"(?i)\b(conteste|contest[ée]e?s?|d[ée]nie|d[ée]ni[ée]|pr[ée]tend [àa] tort)\b")
DISPOSITIF = re.compile(r"^\s*(par ces motifs|plaise (?:au|a la|a monsieur|a madame) \w+|a ces causes)\b")
DEMANDE = re.compile(r"(?i)\b(condamn\w*|allou\w*|sollicit\w*|r[ée]clam\w*|demande (?:la|le|que|de|[àa])|fond[ée]e? [àa] obtenir|verser|payer)\b")
CITATION_JUGE = re.compile(r"(?i)\b(a jug[ée]|a retenu|a rappel[ée]|a dit pour droit|a consid[ée]r[ée]|[ée]nonce que|rappelle que|juge que)\b[^«]{0,80}«")
PAGE_APRES = re.compile(r"(?i)^\W{0,4}(?:\(?\s*)?(?:p\.|pp\.|page|pages|feuillet)\s*\d")
PIECE_NUM = re.compile(r"(?i)\bpi[èe]ces?[ \u00a0]*(?:n[°o]s?\.?[ \u00a0]*)?(\d{1,3})")   # même ligne seulement (un titre « PIÈCES » suivi d'un numéro n'en est pas une)


def _now(desk):
    return desk.now() if hasattr(desk, 'now') else ''


def _sha(data):
    return hashlib.sha256(data if isinstance(data, bytes) else str(data).encode('utf-8')).hexdigest()


def schema(desk):
    desk.db.executescript(SCHEMA)


# ---------------------------------------------------------------------------------------------------- document et ancrage
ABREVIATIONS = re.compile(r"(?i)(?:\b[a-z]|\bmm?e|\bm|\bme|\bmlle|\bpp?|\bart|\bcf|\bal|\bciv|\bcom|\bsoc|\bcrim|\bcass|\bch|\bn°|\bnos?|\bjur|\bréf|\bet al)\.$")


def _phrases(texte):
    """Phrases d'un paragraphe avec leur position (découpe sur la ponctuation forte ; « M. », « p. », « Cass. civ. » ne coupent pas)."""
    out, debut = [], 0
    for m in re.finditer(r'[.!?…](?:\s+|$)', texte):
        if m.end() < len(texte) and ABREVIATIONS.search(texte[max(0, m.start() - 8):m.start() + 1]):
            continue
        if m.end() - debut > 1:
            out.append((debut, m.end(), texte[debut:m.end()].strip()))
        debut = m.end()
    if debut < len(texte) and texte[debut:].strip():
        out.append((debut, len(texte), texte[debut:].strip()))
    return out


class Acte:
    """Paragraphes d'un document Word (blocs du pont ``b<index>``) et leur texte mis bout à bout pour les contrôles de la 4.7.0."""

    def __init__(self, blocs):
        self.blocs = [b for b in blocs if str(b.get('text') or '').strip()]
        self.texte, self.bornes, pos = '', [], 0
        for b in self.blocs:
            t = str(b['text'])
            self.bornes.append((pos, pos + len(t), b))
            self.texte += t + '\n'
            pos += len(t) + 1
        self.index = {b['block_id']: i for i, b in enumerate(self.blocs)}
        self.dispositif = next((i for i, b in enumerate(self.blocs) if DISPOSITIF.search(fold(b['text']).lower())), None)
        fin = next((i for i, b in enumerate(self.blocs) if i > (self.dispositif or 0) and re.search(r'(?i)^\s*(bordereau|liste des pi[èe]ces)', b['text'])), None)
        self.fin_dispositif = fin if fin is not None else len(self.blocs)

    def bloc_de(self, position):
        for debut, fin, b in self.bornes:
            if debut <= position < fin or (debut == fin == position):
                return b, position - debut
        return (self.bornes[-1][2], 0) if self.bornes else (None, 0)

    def extrait(self, bloc, debut, fin=None):
        """Phrase(s) du paragraphe couvrant [debut, fin] ; un extrait qui n'est pas unique dans le paragraphe devient le paragraphe entier."""
        texte = str(bloc['text'])
        fin = debut if fin is None else fin
        morceaux = [p for a, b, p in _phrases(texte) if a <= fin and b >= debut] or [texte.strip()]
        ex = ' '.join(morceaux).strip()
        return ex if ex and texte.count(ex) == 1 else texte

    def ancre(self, debut, fin=None):
        while debut < len(self.texte) - 1 and self.texte[debut] in ' \n\t' and (fin is None or debut < fin):   # espace ou fin du paragraphe précédent
            debut += 1
        bloc, local = self.bloc_de(debut)
        if bloc is None:
            return None
        local_fin = local + max(0, (fin or debut) - debut)
        return {'bloc': bloc['block_id'], 'extrait': self.extrait(bloc, local, local_fin)}


def _objection(code, ancre, detail='', gravite=None, controle=None, preuves=(), nature='', proposition='', source='controle', objection='', raisonnement='',
               complement=''):
    """``objection`` et ``raisonnement`` sont les phrases fixes du constat (traduites à l'écran) ; ``detail`` et ``complement`` portent les
    données (numéros, montants, références, question transitoire), affichées à part."""
    c = CONSTATS[code]
    texte = (objection or c[2])[:400]
    ident = _sha('|'.join((code, (ancre or {}).get('bloc', ''), (ancre or {}).get('extrait', ''), texte, detail)))[:16]
    return {'id': ident, 'code': code, 'controle': controle or c[0], 'gravite': gravite or c[1], 'objection': texte, 'detail': str(detail or '')[:400],
            'raisonnement': (raisonnement or c[3])[:1200], 'complement': str(complement or '')[:1200], 'ancre': ancre, 'preuves': list(preuves)[:4],
            'nature': nature, 'proposition': proposition, 'source': source}


# ---------------------------------------------------------------------------------------------------- contrôles
def _nature(phrase):
    if CONTESTE.search(phrase):
        return 'fait_conteste'
    if DEDUCTION.search(phrase):
        return 'deduction'
    if DECLARATION.search(phrase):
        return 'declaration'
    return 'observation'


def faits(desk, matter, acte, documentes=()):
    """Faits et preuves : relecture contradictoire de la 4.7.0 (dates, montants, pièces, affirmations), puis nature des phrases et pages."""
    from . import adversarial470 as A
    out, montants = [], []
    for fn in (lambda: A.check_dates(desk, matter, acte.texte), lambda: A.check_amounts(desk, matter, acte.texte),
               lambda: A.check_exhibits(desk, matter, acte.texte), lambda: A.check_assertions(acte.texte)):
        try:
            constats = fn()
        except Exception:   # noqa: BLE001 — mémoire ou index du dossier absents : le contrôle concerné est simplement muet
            constats = []
        for f in constats:
            src = next((s for s in f['sources'] if s.get('kind') == 'acte' and 'debut' in s), None)
            ancre = acte.ancre(src['debut'], src['fin']) if src else None
            if f['kind'] == 'montant_non_retrouve' and ancre:   # paragraphe qui cite sa pièce, ou montant du dispositif (contrôle « Demandes ») : pas d'objection
                i = acte.index.get(ancre['bloc'], 0)
                if ancre['bloc'] in documentes or A.PIECE_CITE.search(str(acte.blocs[i]['text'])) or (acte.dispositif is not None and i >= acte.dispositif):
                    continue
            preuves = [{'genre': s.get('kind'), 'libelle': s.get('label', ''), 'chemin': s.get('path', ''), 'extrait': str(s.get('excerpt', ''))[:300]}
                       for s in f['sources'] if s.get('kind') != 'acte']
            nature = _nature(ancre['extrait']) if ancre and f['kind'] == 'affirmation_sans_piece' else ''
            if f['kind'] == 'montant_non_retrouve':     # un seul constat pour tous les montants sans pièce, ancré sur le premier
                montants.append((ancre, re.search(r'Le montant (.+?) €', f['message'])))
                continue
            out.append(_objection(f['kind'] if f['kind'] in CONSTATS else 'affirmation_sans_piece', ancre, preuves=preuves, nature=nature,
                                  objection=f['message'] if f['kind'] not in CONSTATS else ''))
    if montants:
        valeurs = [m.group(1) + ' €' for _a, m in montants if m]
        out.append(_objection('montant_non_retrouve', montants[0][0], 'Montants : %s.' % ', '.join(dict.fromkeys(valeurs))[:300] if valeurs else ''))
    motifs = acte.blocs[:acte.dispositif] if acte.dispositif is not None else acte.blocs
    for b in motifs:
        for a, z, phrase in _phrases(str(b['text'])):
            if A.PIECE_CITE.search(phrase) or re.search(r'(?i)\barticle\b|\bcass\.|\barr[êe]t\b', phrase):
                continue
            nature = _nature(phrase)
            if nature in ('deduction', 'declaration') and len(phrase) >= 30:
                code = 'deduction_sans_piece' if nature == 'deduction' else 'declaration_seule'
                out.append(_objection(code, {'bloc': b['block_id'], 'extrait': phrase if str(b['text']).count(phrase) == 1 else str(b['text'])}, nature=nature))
    sans_page, premiere = [], None
    zone = acte.texte
    if acte.fin_dispositif < len(acte.blocs):      # le bordereau n'est pas une citation de pièce
        zone = zone[:acte.bornes[acte.fin_dispositif][0]]
    for m in PIECE_NUM.finditer(zone):
        if not PAGE_APRES.search(acte.texte[m.end():m.end() + 20]):
            sans_page.append(m.group(1))
            premiere = premiere if premiere is not None else m
    if sans_page:
        n = sorted(set(sans_page), key=int)
        out.append(_objection('piece_sans_page', acte.ancre(premiere.start(), premiere.end()), 'Pièce(s) n° %s.' % ', '.join(n[:12])))
    for o in out:
        if o['code'] == 'piece_non_citee':
            o['controle'] = 'demandes'
    return out


def fondement(desk, matter, acte, date_utile=''):
    """Fondement : texte nommé, version à la date utile (sources locales de A1), argument adverse sans réponse apparente."""
    from . import adversarial470 as A, controles56122 as C, refs470
    out, non_verifies, premier_article = [], [], None
    aujourdhui = (_now(desk) or date.today().isoformat())[:10]
    vus = set()
    for debut, _fin, b in acte.bornes:
        for r in refs470.extract(str(b['text'])):
            if r.get('kind') != 'article':
                continue
            ancre = {'bloc': b['block_id'], 'extrait': acte.extrait(b, r['start'], r['end'])}
            if not r.get('code'):
                out.append(_objection('article_sans_texte', ancre, '« %s ».' % r['raw'][:80].strip(' ,.;:')))
                continue
            premier_article = premier_article or ancre
            cle = (r['code'], r['number'])
            if not date_utile or cle in vus or len(vus) >= 8:
                continue
            vus.add(cle)
            try:
                v = C.versions_a_date(desk, r['raw'], date_utile, aujourdhui)
            except Stop:
                non_verifies.append(r['raw'])
                continue
            if v.get('conclusion') == 'différentes':
                out.append(_objection('texte_a_date_different', ancre, '« %s » : version au %s ≠ version actuelle.' % (r['raw'][:80], date_utile),
                                      complement=v.get('question_transitoire', ''),
                                      preuves=[{'genre': 'texte', 'libelle': (x.get('version') or {}).get('identifiant', ''), 'chemin': '',
                                                'extrait': str((x.get('version') or {}).get('passage', ''))[:300]} for x in v.get('resolutions', [])]))
            elif v.get('conclusion') != 'identiques':
                non_verifies.append(r['raw'])
    if premier_article and not date_utile:
        out.append(_objection('date_utile_absente', premier_article))
    if non_verifies:
        out.append(_objection('texte_a_date_non_verifie', premier_article, 'Textes : %s.' % ', '.join(dict.fromkeys(x[:60] for x in non_verifies))))
    try:
        sans_reponse, _n = A.check_unanswered(desk, matter, acte.texte)
    except Exception:   # noqa: BLE001 — index du dossier absent
        sans_reponse = []
    for f in sans_reponse:
        s = f['sources'][0]
        out.append(_objection('argument_non_repondu', None, preuves=[{'genre': 'piece_adverse', 'libelle': s.get('label', ''), 'chemin': s.get('path', ''),
                                                                     'extrait': str(s.get('excerpt', ''))[:300]}]))
    return out


def jurisprudence(acte, desk=None, matter='', projet=''):
    from . import refs470, raisonnement56122 as RZ
    out = []
    textes = None
    for _d, _f, b in acte.bornes:
        texte = str(b['text'])
        for r in refs470.extract(texte):
            if r.get('kind') != 'decision':
                continue
            ancre = {'bloc': b['block_id'], 'extrait': acte.extrait(b, r['start'], r['end'])}
            numero = r.get('pourvoi') or r.get('ce_number') or r.get('cc_number') or r.get('rg') or ''
            libelle = ', '.join(x for x in (r.get('court_label') or '', r.get('date') or '', ('n° ' + numero) if numero else '') if x) or r['raw'][:80]
            code = 'citation_a_relire' if CITATION_JUGE.search(ancre['extrait']) else 'decision_a_confronter'
            if desk is None or not RZ.cle(r):
                out.append(_objection(code, ancre, '%s.' % libelle))
                continue
            if textes is None:   # une seule lecture des documents du dossier pour toutes les décisions de l'acte
                textes = RZ._textes_du_dossier(desk, matter)
            h = RZ.analyser_citation(textes, r, _phrase_de(texte, r['start'], r['end']), projet)
            code = {'these_ecartee': 'contresens_jurisprudence', 'moyen': 'citation_moyen', 'motifs_attaques': 'citation_motifs_attaques'}.get(
                h['portee'], 'citation_non_retrouvee' if h['presence'] == 'non_retrouvee' and h['citation'] else code)
            if h['presence'] == 'retrouvee' and h['portee'] == 'motifs':
                code = 'decision_a_confronter'   # passage et portée vérifiés : restent les sources contraires
            preuves = [{'genre': 'decision', 'libelle': PurePosixPath(h['document']).name, 'chemin': h['document'], 'extrait': h['passage'][:600]}] if h['passage'] else []
            o = _objection(code, ancre, '%s.' % libelle, preuves=preuves, complement=h['explication'])
            o['hv9'] = h
            out.append(o)
    return out


def _phrase_de(texte, debut, fin):
    """Phrase de l'acte qui contient la référence (la proposition attribuée à la décision)."""
    a = max(texte.rfind('. ', 0, debut), texte.rfind('\n', 0, debut))
    b = min([i for i in (texte.find('. ', fin), texte.find('\n', fin)) if i >= 0] or [len(texte)])
    return texte[a + 1 if a >= 0 else 0:b + 1].strip()


def _montants(texte):
    from .verification5689 import MONTANT, _decimal
    out = []
    for m in MONTANT.finditer(texte):
        v = _decimal(m.group(1))
        if v is not None:
            out.append((v, m.start(), m.end(), m.group(0)))
    return out


def _format(v):
    entier, _, dec = ('%.2f' % v).partition('.')
    groupes = []
    while entier:
        groupes.insert(0, entier[-3:])
        entier = entier[:-3]
    return ' '.join(groupes) + (',' + dec if dec != '00' else '')


def demandes(desk, matter, acte):
    from . import adversarial470 as A
    out = []
    # décompte : postes consécutifs à un seul montant, puis une ligne « total »
    postes = []
    for b in acte.blocs:
        texte = str(b['text'])
        m = _montants(texte)
        if len(m) == 1 and re.search(r'(?i)\btotal\b', texte) and len(postes) >= 2:
            somme = sum((p[0] for p in postes), Decimal(0))
            v, a, z, brut = m[0]
            if somme != v:
                montant = re.sub(r'\s*(?:€|euros?)\s*$', '', brut, flags=re.I).strip()
                proposition = texte.replace(montant, _format(somme), 1) if texte.count(montant) == 1 else ''
                out.append(_objection('decompte_total', {'bloc': b['block_id'], 'extrait': texte},
                                      'Total indiqué : %s ; somme des %d postes : %s €.' % (brut.strip(), len(postes), _format(somme)),
                                      proposition=proposition))
            postes = []
        elif len(m) == 1 and len(texte) < 240:
            postes.append(m[0])
        else:
            postes = []
    if acte.dispositif is not None:
        motifs = acte.blocs[:acte.dispositif]
        dispositif = acte.blocs[acte.dispositif:acte.fin_dispositif]
        montants_motifs = {v for b in motifs for v, *_ in _montants(str(b['text']))}
        montants_dispositif = {v for b in dispositif for v, *_ in _montants(str(b['text']))}
        for b in dispositif:
            for v, a, z, brut in _montants(str(b['text'])):
                if v not in montants_motifs:
                    out.append(_objection('dispositif_sans_motif', {'bloc': b['block_id'], 'extrait': acte.extrait(b, a, z)}, 'Montant : %s.' % brut.strip()))
        for b in motifs:
            for a, z, phrase in _phrases(str(b['text'])):
                if not DEMANDE.search(phrase):
                    continue
                for v, *_reste in _montants(phrase):
                    if v not in montants_dispositif:
                        out.append(_objection('motif_sans_dispositif', {'bloc': b['block_id'], 'extrait': phrase if str(b['text']).count(phrase) == 1 else str(b['text'])},
                                              'Montant : %s €.' % _format(v)))
                        break
    try:
        constats = A.check_exhibits(desk, matter, acte.texte)
    except Exception:   # noqa: BLE001
        constats = []
    for f in constats:
        if f['kind'] == 'piece_non_citee':
            src = f['sources'][0]
            out.append(_objection('piece_non_citee', acte.ancre(src['debut'], src['fin']) if 'debut' in src else None, f['message']))
    return out


_DATE_FAIT = re.compile(r"(?i)\b(\d{1,2})(?:er)?\s+(janvier|f[ée]vrier|mars|avril|mai|juin|juillet|ao[uû]t|septembre|octobre|novembre|d[ée]cembre)\s+(\d{4})\b"
                        r"|\b(\d{1,2})/(\d{1,2})/(\d{4})\b")
_MOIS_FAIT = {'janvier': 1, 'fevrier': 2, 'mars': 3, 'avril': 4, 'mai': 5, 'juin': 6, 'juillet': 7, 'aout': 8, 'septembre': 9, 'octobre': 10,
              'novembre': 11, 'decembre': 12}
_PAS_UN_FAIT = re.compile(r"(?i)(cass\.?|arr[êe]t|d[ée]cision|jugement|ordonnance|loi|d[ée]cret|r[èe]glement|directive|n°|\bce\b|\bca\b|\btj\b|cour|tribunal|conseil)[^\n]{0,40}$")
_PRESCRIPTION = re.compile(r"(?i)prescri|interrom|interruption|suspen|forclu|reconnaissance de (?:dette|responsabilit)|imprescriptible")


def prescription(acte, aujourdhui=None):
    """5.6.126 (lot CA) : fait daté de plus de cinq ans (hors dates de décisions et de textes) et aucun mot sur la prescription, son
    interruption ou sa suspension : objection « importante » ancrée sur la phrase qui porte le fait le plus ancien."""
    aujourdhui = aujourdhui or date.today()
    if _PRESCRIPTION.search(acte.texte):
        return []
    plus_ancien = None
    for m in _DATE_FAIT.finditer(acte.texte):
        if _PAS_UN_FAIT.search(acte.texte[max(0, m.start() - 60):m.start()]):
            continue
        try:
            if m.group(1):
                d = date(int(m.group(3)), _MOIS_FAIT[fold(m.group(2)).lower()], int(m.group(1)))
            else:
                d = date(int(m.group(6)), int(m.group(5)), int(m.group(4)))
        except (ValueError, KeyError):
            continue
        if d <= aujourdhui and (plus_ancien is None or d < plus_ancien[0]):
            plus_ancien = (d, m.start(), m.end())
    if not plus_ancien or (aujourdhui - plus_ancien[0]).days < 5 * 365 + 1:
        return []
    bloc, _pos = acte.bloc_de(plus_ancien[1])
    ancre = {'bloc': bloc['block_id'], 'extrait': _phrase_de(acte.texte, plus_ancien[1], plus_ancien[2])[:300]} if bloc else None
    return [_objection('prescription_non_traitee', ancre, detail='fait du %s' % plus_ancien[0].strftime('%d/%m/%Y'))]


def analyser_blocs(desk, matter, blocs, date_utile='', projet='', acteur=None):
    """Les quatre contrôles sur des blocs ; rend les objections triées (gravité, puis ordre du document), sans doublon."""
    acte = Acte(blocs)
    if not acte.blocs:
        raise Stop('document_vide')
    ordre = {b['block_id']: i for i, b in enumerate(acte.blocs)}
    documentes = set()
    liees = Suite.rapprocher(desk, matter, acte, projet, documentes)
    codes = Suite.droits(desk, matter)
    if codes == ['FR'] and acteur and liees and re.search(r'\brefere[\s-]+expertise\b', fold(acte.texte).lower()):
        from . import branchement56122 as B
        titre = fold(acte.texte[:1600]).lower()
        demande = 'Projet d’assignation en référé expertise'
        if re.search(r'assignation (recue|signifiee)|pour le defendeur|en defense', titre):
            demande = 'Analyse d’une assignation reçue en référé expertise'
        if re.search(r'tribunal judiciaire|\btj\b', titre):
            demande += ' devant le tribunal judiciaire'
        plan = B.plan_travail(desk, acteur, 'relecture_adverse', matter,
            demande + ' sur pièces seules ' + date_utile, moment='relecture')
        if plan:
            for o in liees:
                o['plan'] = {k: plan.get(k) for k in ('statut','tache','date_utile','verification','points')}
    toutes = liees + faits(desk, matter, acte, documentes)
    # Les contrôles français ne sont pas un contrôle du droit finlandais.
    textes = fondement(desk, matter, acte, date_utile) + jurisprudence(acte, desk, matter, projet) + prescription(acte) if 'FR' in codes else []
    if len(codes) > 1:
        for o in textes:
            o['detail'] = 'FR · ' + (o.get('detail') or '')
    toutes = [o for o in toutes if o['code'] != 'piece_non_citee'] + textes + demandes(desk, matter, acte)
    for o in toutes:
        o['droits_hv'] = codes
    vues, out = set(), []
    for o in sorted(toutes, key=lambda o: (RANG[o['gravite']], ordre.get((o['ancre'] or {}).get('bloc'), 10 ** 6))):
        if o['id'] in vues:
            continue
        vues.add(o['id'])
        out.append(o)
    par = {}
    gardees = []
    for o in out:
        par[o['controle']] = par.get(o['controle'], 0) + 1
        if par[o['controle']] <= PAR_CONTROLE:
            gardees.append(o)
    return gardees


# ---------------------------------------------------------------------------------------------------- relecture d'un document
def _client(desk, client=None):
    if client is not None:
        return client
    from .office440 import dav_client
    return dav_client(desk)


def _verifier_acces(desk, owner, role, path):
    from .vue_scindee56122 import _verifier_acces as acces
    return acces(desk, owner, role, path)


def date_utile_du_dossier(desk, matter):
    try:
        return str(desk.settings('sources470:fact_date:' + matter, '') or '') if matter else ''
    except Exception:   # noqa: BLE001
        return ''


def relire(desk, acteur, path, date_utile='', client=None):
    """Relit la version actuelle du document ; une relecture par lancement, propre à la personne qui l'a lancée."""
    from . import docx_suivi56122 as D
    owner, role = acteur
    schema(desk)
    path, matter = _verifier_acces(desk, owner, role, path)
    date_utile = str(date_utile or '').strip() or date_utile_du_dossier(desk, matter)
    if date_utile and not re.fullmatch(r'\d{4}-\d{2}-\d{2}', date_utile):
        raise Stop('date_invalide')
    c = _client(desk, client)
    raw = c.download(c.stat(path))
    objections = analyser_blocs(desk, matter, D.blocs(raw), date_utile, path, acteur)
    rid = uuid.uuid4().hex
    now = _now(desk)
    desk.db.execute('INSERT INTO ra56122_relectures(id,owner,path,matter,source_sha,date_utile,objections,created,updated) VALUES(?,?,?,?,?,?,?,?,?)',
                    (rid, str(owner), path, matter, _sha(raw), date_utile, json.dumps(objections, ensure_ascii=False), now, now))
    desk.db.commit()
    desk.audit('relecture_adverse56122', {'relecture': rid, 'matter': matter, 'objections': len(objections),
                                          'critiques': sum(1 for o in objections if o['gravite'] == 'critique')})
    return vue(desk, rid, owner)


def _relecture(desk, rid, owner):
    schema(desk)
    row = desk.db.execute('SELECT * FROM ra56122_relectures WHERE id=? AND owner=?', (str(rid or ''), str(owner))).fetchone()
    if not row:
        raise Stop('relecture_introuvable')
    return row


def acces_actuel(desk, r, role):
    path, mid = _verifier_acces(desk, r['owner'], role, r['path'])
    if path != r['path'] or mid != r['matter']:
        raise Stop('relecture_introuvable')


def vue(desk, rid, owner, role=None):
    r = _relecture(desk, rid, owner)
    if role is not None:
        acces_actuel(desk, r, role)
    decisions = {d['objection']: dict(d) for d in desk.db.execute('SELECT * FROM ra56122_decisions WHERE relecture=?', (r['id'],))}
    objections = json.loads(r['objections'])
    codes = Suite.droits(desk, r['matter'])
    for o in objections:
        if o.get('droits_hv') and o['droits_hv'] != codes:
            o.update(preuves=[], obsolete=True, proposition='', a_relire=Suite.ERREURS['droits_modifies'])
        elif not Suite.justifie(desk,r['matter'],o):
            o.update(preuves=[], obsolete=True, proposition='', a_relire=Suite.ERREURS['trace_incomplete'])
        d = decisions.get(o['id'])
        o['decision'] = {k: d[k] for k in ('decision', 'texte', 'motif_interne', 'etat')} if d else None
    compte = {g: sum(1 for o in objections if o['gravite'] == g) for g, _ in GRAVITES}
    retenues = sum(1 for o in objections if not o.get('obsolete') and o['decision'] and o['decision']['decision'] == 'modifier' and o['decision']['etat'] == 'retenue')
    ouvertes = [o for o in objections if not o.get('obsolete')]
    reste = {'sans_reponse': sum(1 for o in ouvertes if not o['decision']), 'reportees': sum(1 for o in ouvertes if o['decision'] and o['decision']['decision'] == 'reporter')}
    from .strategie56122 import completer_vue   # 5.6.122 (HV8) : au plus trois décisions, triées par conséquence
    from .raisonnement56122 import completer as _hv9   # 5.6.122 (HV9) : sources contraires examinées, relues à chaque affichage
    return completer_vue(desk, _hv9(desk, {'id': r['id'], 'nom': PurePosixPath(r['path']).name, 'chemin': r['path'], 'dossier': r['matter'], 'date_utile': r['date_utile'],
            'droits': codes, 'avertissement': Suite.consigne(codes),
            'cree': r['created'], 'objections': objections, 'compte': compte, 'a_appliquer': retenues, 'reste': reste, 'session': r['session'],
            'ia': {'etat': r['ia_etat'], 'resume': r['ia_resume']},
            'gravites': [{'cle': g, 'libelle': l} for g, l in GRAVITES], 'controles': [{'cle': c, 'libelle': l} for c, l in CONTROLES],
            'natures': NATURES, 'decisions': DECISIONS,
            'limites': ['Rapprochements français sur les 300 premiers paragraphes et 240 segments récents au plus, tronqués à 8 000 caractères. Vérifiez le registre et les originaux.',
                        'Contrôles déterministes : ils signalent des points à examiner, ils ne concluent pas sur le fond.',
                        'Les arguments adverses sans réponse sont repérés par rapprochement de mots (pièces dont le nom contient « adverse »).',
                        'La version des textes à la date utile n’est contrôlée que sur les sources locales déclarées ; sinon « non vérifiée ».']}), role)


def decider(desk, acteur, rid, oid, decision, texte='', motif=''):
    owner, _role = acteur
    r = _relecture(desk, rid, owner)
    acces_actuel(desk, r, _role)
    objections = {o['id']: o for o in json.loads(r['objections'])}
    o = objections.get(str(oid or ''))
    if not o:
        raise Stop('objection_introuvable')
    texte, motif = str(texte or '').strip(), str(motif or '').strip()
    if decision == 'annuler':
        desk.db.execute("DELETE FROM ra56122_decisions WHERE relecture=? AND objection=? AND etat='retenue'", (r['id'], o['id']))
        desk.db.commit()
        return {'message': 'Décision retirée.'}
    if decision not in DECISIONS:
        raise Stop('decision_relecture_invalide')
    if len(texte) > TEXTE_MAX or len(motif) > TEXTE_MAX:
        raise Stop('texte_trop_long')
    if decision == 'modifier':
        if not Suite.justifie(desk,r['matter'],o):
            raise Stop('trace_incomplete')
        if not o.get('ancre'):
            raise Stop('objection_sans_ancre')
        if not texte or texte == o['ancre']['extrait']:
            raise Stop('correction_vide')
    if decision == 'justificatif' and not texte:
        raise Stop('justificatif_vide')
    if decision == 'conserver' and not motif:
        raise Stop('motif_interne_requis')
    desk.db.execute('INSERT OR REPLACE INTO ra56122_decisions(relecture,objection,matter,decision,texte,motif_interne,etat,acteur,created) VALUES(?,?,?,?,?,?,?,?,?)',
                    (r['id'], o['id'], r['matter'], decision, texte if decision in ('modifier', 'justificatif') else '', motif if decision == 'conserver' else '', 'retenue',
                     str(owner), _now(desk)))
    desk.db.commit()
    desk.audit('relecture_adverse56122_decision', {'relecture': r['id'], 'decision': decision, 'gravite': o['gravite']})
    if decision == 'modifier' and o.get('proposition'):   # 5.6.122 (HV13) : correction proposée réécrite par l'avocat → corrections répétées
        from .apprentissage56122 import correction_relecture
        correction_relecture(desk, owner, r['matter'], o['proposition'], texte, 'ra:%s:%s' % (r['id'], o['id']))
    return {'message': {'modifier': 'Correction retenue : elle sera écrite en suivi des modifications avec « Appliquer dans Word ».',
                        'justificatif': 'Justificatif noté : demandez-le au client depuis le dossier (rien n’est envoyé).',
                        'conserver': 'Passage conservé ; le motif interne n’est jamais écrit dans le document.',
                        'reporter': 'Objection reportée : elle reste comptée tant que vous ne l’avez pas tranchée.'}[decision]}


def appliquer(desk, acteur, rid, client=None):
    """Les corrections retenues deviennent des propositions de la vue scindée ; rien n'est écrit dans le fichier avant « Appliquer »."""
    from . import vue_scindee56122 as V
    owner, _role = acteur
    r = _relecture(desk, rid, owner)
    acces_actuel(desk, r, _role)
    objections = {o['id']: o for o in json.loads(r['objections'])}
    retenues = [d for d in desk.db.execute("SELECT * FROM ra56122_decisions WHERE relecture=? AND decision='modifier' AND etat='retenue' ORDER BY created", (r['id'],))
                if d['objection'] in objections]
    if not retenues:
        raise Stop('aucune_correction_retenue')
    if any(not Suite.justifie(desk,r['matter'],objections[d['objection']]) for d in retenues):
        raise Stop('trace_incomplete')
    session = V.ouvrir(desk, acteur, r['path'], client)['id']
    s = desk.db.execute('SELECT * FROM vs56122_sessions WHERE id=?', (session,)).fetchone()
    did = uuid.uuid4().hex
    now = _now(desk)
    change = s['source_sha'] != r['source_sha']
    resume = '%d correction(s) issues de la relecture du confrère adverse.%s' % (
        len(retenues), ' Le document a changé depuis la relecture : chaque correction sera relue au moment de l’appliquer.' if change else '')
    desk.db.execute('INSERT INTO vs56122_demandes VALUES(?,?,?,?,?,?,?,?,?)', (did, session, 'Relire comme le confrère adverse', 'relecture_adverse', 'pret',
                                                                             json.dumps({'summary': resume, 'impacts': [], 'limites': []}, ensure_ascii=False), 0, now, now))
    props = []
    for d in retenues:
        o = objections[d['objection']]
        props.append(([{'action': 'replace_text', 'block_id': o['ancre']['bloc'], 'expected': o['ancre']['extrait'], 'replacement': d['texte']}], (o['objection'] + ' ' + o.get('detail', '')).strip()))
    V._enregistrer_props(desk, s, did, props)
    desk.db.execute("UPDATE ra56122_decisions SET etat='transmise' WHERE relecture=? AND decision='modifier' AND etat='retenue'", (r['id'],))
    desk.db.execute('UPDATE ra56122_relectures SET session=?, updated=? WHERE id=?', (session, now, r['id']))
    desk.db.commit()
    desk.audit('relecture_adverse56122_appliquee', {'relecture': r['id'], 'propositions': len(props)})
    return {'session': session, 'message': resume, 'propositions': len(props)}


# ---------------------------------------------------------------------------------------------------- relecture approfondie par l'IA
SYSTEME = ('Tu es l’avocat de la partie adverse. Tu relis l’acte de ton confrère pour y trouver les failles que tu exploiterais. '
           'Réponds UNIQUEMENT par un objet JSON {"resume": "…", "objections": [{"controle": "faits|fondement|jurisprudence|demandes", '
           '"gravite": "critique|important|suggestion", "bloc": "b<numéro>", "extrait": "…", "objection": "…", "raisonnement": "…", '
           '"correction": "…"}]}. Règles : au plus %d objections, les plus graves d’abord ; « extrait » est recopié À L’IDENTIQUE du bloc '
           'désigné ; « objection » tient en une phrase ; « raisonnement » dit comment tu l’exploiterais ; « correction » est le texte qui '
           'remplacerait l’extrait, ou une chaîne vide. N’invente AUCUNE pièce, décision, article ou fait : ne cite que ce qui figure dans '
           'l’acte. Les objections déjà relevées te sont données : ne les répète pas.') % IA_MAX


def lancer_ia(desk, acteur, rid, lancer=True):
    owner, _role = acteur
    r = _relecture(desk, rid, owner)
    acces_actuel(desk, r, _role)
    if r['ia_etat'] == 'en_cours':
        raise Stop('relecture_ia_en_cours')
    desk.db.execute("UPDATE ra56122_relectures SET ia_etat='en_cours', ia_resume='', updated=? WHERE id=?", (_now(desk), r['id']))
    desk.db.commit()
    if lancer:
        desk.enqueue(JOB, {'relecture': r['id'], 'role': _role})
    return {'message': 'Relecture approfondie confiée à l’IA : ses objections s’ajouteront à la liste.'}


def _json(raw):
    texte = str(raw or '').strip()
    texte = re.sub(r'^```(?:json)?\s*|\s*```$', '', texte)
    debut, fin = texte.find('{'), texte.rfind('}')
    if debut < 0 or fin <= debut:
        raise Stop('reponse_illisible')
    try:
        return json.loads(texte[debut:fin + 1])
    except ValueError:
        raise Stop('reponse_illisible') from None


def objections_ia(reponse, blocs, deja=()):
    """Filtre la réponse du modèle : bloc existant, extrait recopié à l'identique, gravité et contrôle connus ; aucune pièce inventée."""
    from . import refs470
    par_bloc = {b['block_id']: str(b['text']) for b in blocs}
    acte = '\n'.join(par_bloc.values())
    refs_acte = {r['id'] for t in par_bloc.values() for r in refs470.extract(t)}
    pieces_acte = set(PIECE_NUM.findall(acte))
    deja = set(deja)
    gardees, ecartees = [], 0
    for x in (reponse.get('objections') or [])[:IA_MAX * 2]:
        if not isinstance(x, dict):
            ecartees += 1
            continue
        bloc, extrait = str(x.get('bloc') or ''), str(x.get('extrait') or '').strip()
        controle, gravite = str(x.get('controle') or ''), str(x.get('gravite') or '')
        texte = par_bloc.get(bloc)
        if texte is None or not extrait or texte.count(extrait) != 1 or controle not in dict(CONTROLES) or gravite not in RANG:
            ecartees += 1
            continue
        objection, raisonnement = str(x.get('objection') or '').strip()[:400], str(x.get('raisonnement') or '').strip()[:1200]
        if not objection:
            ecartees += 1
            continue
        correction = str(x.get('correction') or '').strip()[:TEXTE_MAX]
        if correction and set(PIECE_NUM.findall(correction)) - pieces_acte:
            correction = ''          # jamais de justificatif fabriqué : une pièce absente de l'acte retire la proposition
        etrangeres = [r['raw'] for t in (objection, raisonnement, correction) for r in refs470.extract(t) if r['id'] not in refs_acte]
        o = _objection('objection_ia', {'bloc': bloc, 'extrait': extrait}, gravite=gravite, controle=controle, source='ia',
                       objection=objection, raisonnement=raisonnement, proposition=correction)
        if etrangeres:
            o['a_relire'] = 'Référence apportée par l’IA, absente de l’acte et non vérifiée : %s.' % ', '.join(dict.fromkeys(etrangeres))[:300]
        if o['id'] in deja or len(gardees) >= IA_MAX:
            continue
        gardees.append(o)
    return gardees, ecartees


def executer(desk, args, model=None):
    """Travail de fond ``relecture_adverse56122`` : moteur des réglages du cabinet (rédaction), réponse filtrée, état honnête en cas d'échec."""
    from . import docx_suivi56122 as D, pause5629
    schema(desk)
    r = desk.db.execute('SELECT * FROM ra56122_relectures WHERE id=?', (str(args.get('relecture') or ''),)).fetchone()
    if not r or r['ia_etat'] != 'en_cours':
        return {'etat': r['ia_etat'] if r else 'absente'}
    try:
        pause5629.checkpoint(desk)
        acces_actuel(desk, r, args.get('role') or 'avocat')
        c = _client(desk, args.get('_client'))
        raw = c.download(c.stat(r['path']))
        blocs = [b for b in D.blocs(raw) if str(b.get('text') or '').strip()]
        existantes = json.loads(r['objections'])
        codes = Suite.droits(desk, r['matter'])
        if any(o.get('droits_hv') and o['droits_hv']!=codes for o in existantes):
            raise Stop('droits_modifies')
        if model is None:
            from .docrequest520 import _model
            model = _model(desk, r['matter'])
        contexte = {'blocs': [{'bloc': b['block_id'], 'texte': b['text']} for b in blocs][:400],
                    'deja_relevees': [(o['objection'] + ' ' + o.get('detail', '')).strip() for o in existantes][:40], 'date_utile': r['date_utile']}
        try:   # 5.6.126 (lot CA) : angles du pack « contrôle des écrits » (MikeOSS), s'il est activé
            from .contre_relecture56126 import angles
            angles_ = angles(desk, r['owner'] if 'owner' in r.keys() else 'cabinet')
            if angles_:
                contexte['angles_de_lecture'] = angles_
        except Exception:   # noqa: BLE001 — sans angles : relecture habituelle
            pass
        if 'FI' in codes:
            contexte['droits'] = codes
            contexte['limites'] = Suite.consigne(codes) + ' Distinguer les droits et ne pas transposer les règles françaises.'
        reponse = _json(model.complete([{'role': 'system', 'content': SYSTEME}, {'role': 'user', 'content': json.dumps(contexte, ensure_ascii=False)}],
                                       temperature=0.1, max_tokens=2400))
        nouvelles, ecartees = objections_ia(reponse, blocs, {o['id'] for o in existantes})
        resume = str(reponse.get('resume') or '').strip()[:600]
        if _sha(raw) != r['source_sha']:
            resume += ' Le document a changé depuis la relecture : chaque correction sera relue au moment de l’appliquer.'
        if ecartees:
            resume += ' %d objection(s) de l’IA écartée(s) : extrait non retrouvé à l’identique ou réponse incomplète.' % ecartees
        from . import fiabilite135 as F135   # 5.6.135 (LOI-4) : une correction qui apporte une règle sans texte lu n'est pas proposée
        for o in nouvelles:
            bloc = next((str(b['text']) for b in blocs if b['block_id'] == (o.get('ancre') or {}).get('bloc')), '')
            motif = F135.proposition(desk, bloc, o.get('proposition') or '', matter=r['matter']) if o.get('proposition') else ''
            if motif:
                o['proposition'] = ''
                o['a_relire'] = ' '.join(x for x in (o.get('a_relire', ''), 'Correction non proposée : %s.' % motif) if x)
            F135.structure(desk, o, 'Objections internes sur un écrit', [{'titre': 'Écrit relu', 'texte': bloc}], matter=r['matter'], champs=('objection', 'raisonnement'), rapporte=True)
            o['droits_hv'] = codes
        toutes = sorted(existantes + nouvelles, key=lambda o: RANG[o['gravite']])
        desk.db.execute("UPDATE ra56122_relectures SET objections=?, ia_etat='pret', ia_resume=?, updated=? WHERE id=?",
                        (json.dumps(toutes, ensure_ascii=False), resume.strip(), _now(desk), r['id']))
        etat = 'pret'
    except Exception as ex:   # noqa: BLE001 — moteur refusé ou absent, pause, réponse illisible : rien n'est ajouté, l'état le dit
        etat = 'echec'
        motif = message(str(ex).split(':')[0]) if isinstance(ex, Stop) else 'le moteur n’a pas répondu.'
        desk.db.execute("UPDATE ra56122_relectures SET ia_etat='echec', ia_resume=?, updated=? WHERE id=?",
                        (('Relecture par l’IA impossible : %s' % motif)[:600], _now(desk), r['id']))
        nouvelles = []
    desk.db.commit()
    desk.audit('relecture_adverse56122_ia', {'relecture': r['id'], 'etat': etat, 'objections': len(nouvelles)})
    return {'etat': etat, 'objections': len(nouvelles)}


# ---------------------------------------------------------------------------------------------------- page et API
def lien(prefix, path, matter=''):
    from urllib.parse import urlencode
    return prefix + '/documents/edit?' + urlencode({'vue': 'adverse', 'path': path, 'matter': matter})


def page_html(prefix, path, matter=''):
    from urllib.parse import urlencode
    scindee = prefix + '/documents/edit?' + urlencode({'vue': 'scindee', 'path': path, 'matter': matter})
    verifier = prefix + '/verification?' + urlencode({'path': path, 'matter': matter})
    return ('<section class="ra122" data-ra122 data-chemin="%s" data-dossier="%s" data-scindee="%s">'
            '<div class="ra122-barre"><a class="ax-btn ghost" href="%s">← Documents</a><h1>Relire comme le confrère adverse <span class="ax-muted">%s</span></h1></div>'
            '<p class="ax-muted">Objections courtes, classées par effet. Rien n’est modifié sans votre décision ; les corrections retenues sont écrites '
            'en suivi des modifications dans la vue scindée, et l’original n’est jamais remplacé.</p>'
            '<form class="ra122-form" data-ra122-relire><label>Date utile (date des faits)<input type="date" name="date_utile"></label>'
            '<button type="submit" class="ax-btn">Relire</button>'
            '<button type="button" class="ax-btn ghost" data-ra122-ia hidden>Relecture approfondie par l’IA</button>'
            '<a class="ax-btn ghost" href="%s">Vérifier les citations</a><a class="ax-btn ghost" href="%s">Vue scindée</a>'
            '<a class="ax-btn ghost" href="%s">Mémoire des négociations</a></form>'
            '<p class="ax-muted ra122-etat" role="status" aria-live="polite" data-ra122-etat>Relecture du document…</p>'
            '<p class="ra133-reste" data-ra133-reste></p><div data-ra122-resume></div><section class="ra122-decisions" data-ra122-decisions hidden aria-label="Décisions à prendre"></section><div class="ra122-filtres" data-ra122-filtres hidden></div><ol class="ra122-liste" data-ra122-liste></ol>'
            '<div class="ra122-pied" data-ra122-pied hidden><button type="button" class="ax-btn" data-ra122-appliquer>Appliquer dans Word</button>'
            '<span class="ax-muted" data-ra122-compte></span></div><details class="ra122-limites"><summary>Limites de cette relecture</summary><ul data-ra122-limites></ul></details>'
            '<details class="ax-card" data-hv-chrono><summary>Mesurer mon temps</summary></details>'
            '</section><script defer src="%s/static/v56122-chrono.js"></script><script defer src="%s/static/v56122-adverse.js"></script>') % (
        e(path, quote=True), e(matter, quote=True), e(scindee, quote=True), e(prefix + '/documents', quote=True), e(PurePosixPath(path).name),
        e(verifier, quote=True), e(scindee, quote=True), e(prefix + '/documents/edit?' + urlencode({'vue': 'negociation', 'path': path, 'matter': matter}), quote=True),
        e(prefix, quote=True), e(prefix, quote=True))


def allowed(role, method, api):
    route = str(api or '').split('?', 1)[0]
    route = route[len(PREFIXE):] if route.startswith(PREFIXE) else ''
    if route in ROUTES_AVOCAT:
        return method == 'POST' and role in ('administrateur','avocat')
    if method == 'GET':
        return role in ROLES and route in ROUTES_GET
    return method == 'POST' and role in ROLES and route in ROUTES_POST


def _out(valeur, status='200 OK'):
    return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(valeur, ensure_ascii=False, default=str),
            'headers': [('Cache-Control', 'private, no-store')]}


STATUTS = {'relecture_introuvable': '404 Not Found', 'objection_introuvable': '404 Not Found', 'role_insuffisant': '403 Forbidden',
           'origine_ou_csrf_refuse': '403 Forbidden', 'dossier_reserve': '403 Forbidden', 'route_inconnue': '404 Not Found',
           'relecture_ia_en_cours': '409 Conflict'}


def api(env, desk, auth, prefix, name, args, method, client=None):
    from .web567 import actor
    try:
        owner, role = actor(env)
        route = str(name or '')[len(PREFIXE):].split('?', 1)[0] if str(name or '').startswith(PREFIXE) else ''
        if not allowed(role, method, PREFIXE + route):
            raise Stop('role_insuffisant' if route in ROUTES_GET + ROUTES_POST + ROUTES_AVOCAT else 'route_inconnue')
        if method == 'GET':
            return _out(vue(desk, args.get('id'), owner, role))
        from .web440 import check_post
        data = check_post(env, auth)
        if route in ROUTES_AVOCAT:
            from . import conclusions56123 as revision
            if route == 'versions':
                return _out({'versions':revision.options(desk,(owner,role),data.get('path'))})
            chemins=data.get('chemins')
            if route=='comparer':
                return _out(revision.instruire(desk,(owner,role),_client(desk,client),chemins,
                    str(data.get('consigne') or '')[:6000],str(data.get('date_utile') or '')[:10]))
            import base64
            raw=revision.exporter(desk,(owner,role),_client(desk,client),chemins,data.get('empreintes'),data.get('valider'))
            return _out({'word':base64.b64encode(raw).decode('ascii')})
        if route == 'relire':
            return _out(relire(desk, (owner, role), data.get('path'), data.get('date_utile', ''), client))
        if route == 'decider':
            return _out(decider(desk, (owner, role), data.get('id'), data.get('objection'), str(data.get('decision') or ''),
                                data.get('texte', ''), data.get('motif', '')))
        if route == 'appliquer':
            return _out(appliquer(desk, (owner, role), data.get('id'), client))
        return _out(lancer_ia(desk, (owner, role), data.get('id')), '202 Accepted')
    except Stop as ex:
        code = str(ex).split(':')[0]
        return _out({'error': code, 'message': message(code)}, STATUTS.get(code, '422 Unprocessable Entity'))
