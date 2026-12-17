"""Rapprochements français en relecture adverse. Une alerte appelle une vérification humaine."""

from collections import defaultdict
from datetime import date
import json
from pathlib import PurePosixPath
import re

from .common import fold

DOUTE = re.compile(
    r'\b(?:ne permet(?:tent)? pas de (?:trancher|conclure|departager)|(?:deux|plusieurs|2) (?:causes|hypotheses)|'
    r'origine (?:[^.!?;]{0,80} )?indeterminee|causes? possibles?|sans pouvoir conclure|'
    r'ne (?:peut|peuvent) (?:pas )?etre exclu(?:e|es|s)?|(?:cause|origine) (?:reste |est )?incertaine)\b'
)
THEME = re.compile(
    r'\b(?:infiltrations?|humidite|desordres?|raccords?|facades?|etancheite|fuites?|condensation|fissures?)\b'
)
CAUSE = re.compile(
    r'\b(?:provien(?:t|nent)|resulte(?:nt)?|imputables?|cause certaine|a pour cause|ont pour cause|'
    r'est causee? par|sont causee?s par|est due? a|sont due?s a)\b'
)
RESERVE = re.compile(
    r'\b(?:pourrait|pourraient|hypotheses?|semble|possibles?|eventuel|peut|peuvent|a verifier|incertain|pas|aucun|aucune|ni|ne|selon|contestee?)\b'
)
LIEU = re.compile(
    r'\b(batiment|bloc|lot|escalier|appartement)\s+(?:n[°ºo]\s*)?([a-z]\d{0,4}|\d+[a-z]?)(?![\w/-])'
)
AMBIGU = re.compile(
    r'\b(?:batiments|blocs|lots|escaliers|appartements)\b|\b(?:[a-z]|\d+)\s+(?:et|ou|a)\s+(?:[a-z]|\d+)\b'
)
MOIS = 'janvier fevrier mars avril mai juin juillet aout septembre octobre novembre decembre'.split()
DATE = re.compile(
    r'\b(\d{1,2})(?:er)?(?: (' + '|'.join(MOIS) + r') |[/-](\d{1,2})[/-])(\d{4})\b'
)
EVENEMENT = re.compile(
    r'\b(reception|premier signalement|livraison|levee des reserves) du lot (?:n[°ºo]\s*)?(\d+[a-z]?)(?![\w/-])'
)
DOCUMENT = re.compile(
    r'\b(devis|facture|avoir) (?:n[°ºo]|numero|ref(?:erence)?)\s*([a-z0-9]+(?:[-_/][a-z0-9]+)*)(?![\w./-])'
)
INCERTAIN = re.compile(
    r'\b(?:ni|ne|pas|sans|aucun|prevu[e]?|estimee?|provisoire|annulee?|acompte|solde|partiel|hausse|baisse|ecart|reduction|remise|conteste[e]?|pourrait|serait|hypothese)\b'
)
MISSION = re.compile(
    r'\b(?:dire|determiner|designer|identifier|fixer|trancher|se prononcer sur)\b.{0,125}?\b(?:juridiquement responsable[s]?|(?:les? |la )?responsabilites? (?:civiles?|juridiques?|contractuelles?|decennales?))\b'
)
EXPERTISE = re.compile(r'\brefere[\s-]+expertise\b')


def _lieu(t):
    """La portée vide n'est compatible qu'avec une phrase elle-même non localisée."""
    cles = tuple(sorted(set(LIEU.findall(t))))
    if AMBIGU.search(t) or len(dict(cles)) != len(cles):
        return None
    if len(cles) != len(
        re.findall(r'\b(?:batiment|bloc|lot|escalier|appartement)\b', t)
    ):
        return None
    return cles


def _fait(t, f):
    """Un seul fait daté ou chiffré sans ambiguïté. Ignorer les dates de l'en-tête."""
    evenements = list(EVENEMENT.finditer(t))
    documents = list(DOCUMENT.finditer(t))
    if len(evenements) + len(documents) != 1:
        return
    m = (evenements or documents)[0]
    nature, ref = m.groups()
    suite = t[m.end() :]
    if INCERTAIN.search(t) or '?' in t:
        return
    if evenements:
        if len(re.findall(r'\blots?\b', t)) != 1 or re.match(
            r'\s*(?:et|ou|a) \d', suite
        ):
            return
        dates = DATE.findall(suite)
        if len(dates) != 1:
            return
        jour, nom, mois, an = dates[0]
        try:
            val = date(int(an), MOIS.index(nom) + 1 if nom else int(mois), int(jour))
        except ValueError:
            return
        return ('date', nature, ref, ''), val
    # Extraire le montant après la référence (qui peut elle-même contenir un tiret et des chiffres).
    if not any(c.isdigit() for c in ref) or re.match(r'\s*(?:et|ou)\b', suite):
        return
    val = f._valeur(suite, 'eur')
    taxes = re.findall(r'\b(ht|ttc|hors taxes|toutes taxes comprises)\b', suite)
    if val and len(taxes) == 1:
        unite = 'HT' if taxes[0] in ('ht', 'hors taxes') else 'TTC'
        return ('montant', nature, ref, unite), val[0]


def _libelle(cle):
    type_, nom, ref, unite = cle
    if type_ == 'date':
        return (
            ('Réception' if nom == 'reception' else nom.capitalize())
            + ' du lot '
            + ref.upper()
        )
    if type_ == 'montant':
        return f'{nom.capitalize()} {ref.upper()} {unite}'
    return nom


def _valeur(cle, v):
    if cle[0] == 'date':
        return v.strftime('%d/%m/%Y')
    return f'{v:,.2f}'.replace(',', ' ').replace('.', ',') + ' € ' + cle[-1]


def _citation(row, debut, phrase):
    from . import citations56117 as C

    texte = row['extrait']
    # Le début de phrase fourni par le découpeur précède les espaces initiaux.
    i = texte.find(phrase, debut)
    j = i + len(phrase)
    if i < 0 or C.ancrer_texte(texte, phrase, i, j) != (i, j):
        return None
    return dict(
        libelle='%s · %s %s · v. %s'
        % (
            PurePosixPath(row['path']).name,
            row['locator_kind'],
            row['locator'],
            row['version_id'][:10],
        ),
        chemin=row['path'],
        extrait=phrase,
        hv_version=row['version_id'],
        sha256=row['sha256'],
        ordre=row['ordre'],
        repere=row['locator'],
        genre=row['locator_kind'],
        debut=i,
        fin=j,
    )


def _missions(acte, blocs, ra):
    if acte.dispositif is None or not EXPERTISE.search(fold(acte.texte).lower()):
        return []
    out = []
    for b in blocs:
        if not acte.dispositif <= acte.index[b['block_id']] < acte.fin_dispositif:
            continue
        t = ' '.join(fold(b['text']).lower().split())
        if MISSION.search(t) and not re.search(
            r"\b(?:sans|ne|pas|ni|exclure|interdit|s'abstenir|s’abstenir)\b", t
        ):
            o = ra._objection(
                'affirmation_sans_piece',
                dict(bloc=b['block_id'], extrait=b['text']),
                controle='demandes',
                objection='La mission demande-t-elle à l’expert de trancher une question de droit ?',
                detail='Article 238 du code de procédure civile français. Vérifier la mission avant signification.',
                raisonnement='Demander les constatations, les causes techniques et les éléments de fait utiles au juge. Réserver au juge l’appréciation juridique des responsabilités.',
            )
            o.update(code='mission_technique')
            out.append(o)
    return out


def _lecture(desk, mid, projet, racines, f, limites):
    # Une ligne sentinelle par document sans texte. Les bornes portent sur les segments ET les sentinelles.
    lignes = desk.db.execute(
        """SELECT v.version_id,v.sha256,v.path,v.pages,s.ordre,s.locator_kind,s.locator,substr(s.texte,1,8001) AS extrait
        FROM source_versions5689 v LEFT JOIN source_segments5689 s USING(version_id)
        WHERE v.matter=? AND v.etat='courante' AND v.categorie NOT IN ('projet','note_recherche','saisie','interne')
        AND v.path<>? ORDER BY v.importe_le DESC,v.version_id,s.ordre LIMIT 241""",
        (mid, projet),
    )
    pages = {}
    for n, row in enumerate(lignes):
        if n == 240:
            limites.append('Limite de 240 passages atteinte.')
            break
        if not f._appartient(racines, mid, row['path']):
            continue
        t = row['extrait'] or ''
        if row['pages'] and str(row['path']).lower().endswith('.pdf'):
            _, lus = pages.setdefault(row['version_id'], (row, set()))
            if row['locator_kind'] == 'pdf_page' and t.strip():
                lus.add(row['locator'].split(',')[0])
        if len(t) > 8000:
            limites.append('Passage limité à 8 000 caractères.')
            t = t[:8000]
        if t.strip():
            yield row, t
    for row, lus in pages.values():
        manque = row['pages'] - len(lus)
        if manque > 0:
            limites.append(
                f"{PurePosixPath(row['path']).name[:80]} · {manque} page(s) sans texte examiné sur {row['pages']}."
            )


def _alerte(ra, r, acte, bloc, cle, valeurs):
    type_ = cle[0]
    cause = type_ == 'cause'
    pieces = [preuve for preuve, _ in valeurs.values()][:4]
    detail = 'Texte retrouvé. Portée à vérifier avec le cabinet.'
    if cause:
        titre = 'La cause est-elle établie ?'
        question = 'Quel constat permet de départager les causes, et a-t-il été discuté contradictoirement ?'
        impact = 'Vérifier si la mission demandée couvre les hypothèses concurrentes avant toute imputation.'
    else:
        titre = _libelle(cle) + ' à rapprocher'
        question = 'S’agit-il de la même obligation, de la même période et de la version acceptée ?'
        impact = 'Vérifier la priorité des documents avant de corriger le projet.'
        if type_ in ('date', 'montant'):
            detail = 'Valeurs relevées dans les pièces à vérifier · ' + ' / '.join(
                dict.fromkeys(_valeur(cle, v) for _, v in list(valeurs.values())[:4])
            )
            question = (
                'Le procès-verbal ou le registre date-t-il le même événement que le projet ?'
                if type_ == 'date'
                else 'La pièce porte-t-elle sur le même périmètre et la même version, avec le même traitement de TVA ?'
            )
    ancre = dict(bloc=bloc, extrait=acte.blocs[acte.index[bloc]]['text'])
    o = ra._objection(
        'affirmation_sans_piece',
        ancre,
        detail=detail,
        preuves=pieces,
        nature='deduction',
        objection=titre,
        raisonnement=question,
        complement=impact,
    )
    o.update(
        code='pieces_rapprochees',
        question=question,
        effet_demande=impact,
        appui='a_verifier',
        rapprochement=type_,
        id=r._sha(
            json.dumps(
                [
                    o['id'],
                    cle,
                    [(s['hv_version'], s['ordre'], s['debut']) for s in pieces],
                ]
            )
        )[:16],
    )
    return o


def rapprocher(desk, mid, acte, projet='', documentes=None):
    """Indexer le projet une fois. Compare les clés identiques avant de limiter les citations."""
    from . import (
        confronter56122 as f,
        relecture_adverse56122 as ra,
        reprise56122 as r,
        suite56122 as s,
    )

    blocs = [b for b in acte.blocs[:300] if len(b['text']) <= 3000]
    limites = []
    if len(blocs) < len(acte.blocs):
        limites.append(
            'Projet hors limite de 300 paragraphes ou 3 000 caractères par paragraphe.'
        )
    out = _missions(acte, blocs, ra) if s.droits(desk, mid) == ['FR'] else []
    if not r._table(desk, 'source_segments5689'):
        return out
    index = defaultdict(list)
    causes = defaultdict(list)
    anciens = False
    for b in blocs:
        bid = b['block_id']
        texte = b['text']
        for _, _, norm in f._phrases(texte):
            if (
                THEME.search(norm)
                and CAUSE.search(norm)
                and not RESERVE.search(norm)
                and '?' not in norm
            ):
                lieu = _lieu(norm)
                if lieu is not None:
                    causes[lieu].append(bid)
            fait = _fait(norm, f)
            if fait:
                index[fait[0]].append((bid, fait[1]))
        for label, (v, unite), _, _ in f._faits(texte):
            anciens = True
            index[('champ', label, '', unite)].append((bid, v))
    groupes = defaultdict(dict)
    contextes = {}
    racines = f._racines(desk)
    for row, t in _lecture(desk, mid, projet, racines, f, limites):
        faits = {}
        for pos, original, norm in f._phrases(t):
            if causes and THEME.search(norm):
                lieu = _lieu(norm)
                if lieu in causes:
                    doute = DOUTE.search(norm)
                    if doute or not lieu:
                        citation = _citation(row, pos, original)
                        if citation and doute:
                            for bid in causes[lieu]:
                                groupes[bid, ('cause', lieu, '', '')].setdefault(
                                    row['sha256'], (citation, None)
                                )
                        elif citation and not lieu and len(contextes) < 4:
                            contextes.setdefault(row['sha256'], (citation, None))
            fait = _fait(norm, f)
            if fait and fait[0] in index:
                cle, v = fait
                if cle in faits and faits[cle][0] != v:
                    faits[cle] = (None, 0, '')
                else:
                    faits[cle] = (v, pos, original)
        if anciens:
            for label, (v, unite), pos, original in f._faits(t):
                cle = ('champ', label, '', unite)
                if cle in faits and faits[cle][0] != v:
                    faits[cle] = (None, 0, '')
                else:
                    faits[cle] = (v, pos, original)
        for cle, (v, pos, original) in faits.items():
            if v is None or cle not in index:
                continue
            citation = _citation(row, pos, original)
            if not citation:
                continue
            for bid, attendu in index[cle]:
                if cle[0] == 'montant' and documentes is not None:
                    texte = acte.blocs[acte.index[bid]]['text']
                    if len(f.EUROS.findall(texte)) == 1:
                        documentes.add(bid)
                if attendu != v:
                    groupe = groupes[bid, cle]
                    if len(groupe) < 4:
                        groupe.setdefault(row['sha256'], (citation, v))
    if limites:
        o = ra._objection(
            'affirmation_sans_piece',
            None,
            detail=' '.join(dict.fromkeys(limites))[:395],
            gravite='critique',
            objection='Lecture partielle des pièces ou du projet.',
            raisonnement='Ouvrir les originaux, contrôler les pages image ou hors limite, puis relancer après extraction. Aucune conclusion à tirer du silence du contrôle.',
        )
        o.update(code='lecture_partielle')
        out.append(o)
    for (bloc, cle), pieces in groupes.items():
        if cle[0] == 'cause' and not cle[1]:
            for sha, pair in contextes.items():
                pieces.setdefault(sha, pair)
        out.append(_alerte(ra, r, acte, bloc, cle, pieces))
    return out
