"""5.6.120 (lot QB, cahier Québec § 15.4) : qualification des trames d'actes québécois de la bibliothèque UNIQUE et régime corporatif explicite.

Pas de second registre : les trames sont dans ``bibliotheque_droits56108.TEMPLATES56120`` (donc dans ``bibliotheque5639.BUILTIN``), leur cycle
de vie dans ``modeles5684`` (brouillon, à relire, validé…), leurs questionnaires au format ``axiorhub-questionnaire-1``
(``questionnaires56108``). Ce module LIT ces registres :

- ``qualification(desk, ident)`` : territoire, matière, langue, version, date de révision et RELECTEUR identifié (la personne qui a validé la
  version dans ``modeles5684`` ; jamais une IA) ; sans relecteur, la trame est « expérimentale ». Une trame de structure n'est jamais présentée
  comme un texte juridique qualifié ;
- ``catalogue(desk)`` : toutes les trames québécoises avec leur qualification ;
- ``drapeaux_regime(regime)`` / ``controle_regime(drapeaux)`` : le régime de constitution (LSAQ provincial, LCSA fédéral) est un CHOIX
  explicite ; il n'est jamais déduit de l'adresse du siège, du code postal ni de la langue. Absent : refus ; les deux : refus.
"""
from .common import Stop

REGIMES = {'LSAQ': 'Régime provincial : Loi sur les sociétés par actions (Québec)', 'LCSA': 'Régime fédéral : Loi canadienne sur les sociétés par actions'}
STATUTS = {'experimental': 'Expérimental : aucun relecteur identifié', 'relu': 'Relu et validé'}
MESSAGES = {
    'regime_constitution_a_choisir': 'Choisissez explicitement le régime de constitution de la société : LSAQ (provincial) ou LCSA (fédéral). Il n’est '
                                     'jamais déduit de l’adresse du siège.',
    'regime_constitution_double': 'Un seul régime de constitution : LSAQ (provincial) ou LCSA (fédéral), pas les deux.',
    'trame_inconnue': 'Trame québécoise inconnue.',
}


def identifiants():
    from .bibliotheque_droits56108 import TEMPLATES56120
    return [t['id'] for t in TEMPLATES56120]


def _trame(ident):
    from .bibliotheque_droits56108 import TEMPLATES56120
    t = next((x for x in TEMPLATES56120 if x['id'] == ident), None)
    if not t:
        raise Stop('trame_inconnue')
    return t


def corporative(ident):
    return any(k == 'lsaq' for k, _lab, _on, _a in _trame(ident)['clauses'])


def qualification(desk, ident):
    """Métadonnées affichées d'une trame québécoise ; « relu » seulement si une PERSONNE a validé la version courante."""
    from . import droits56108 as D, modeles5684
    t = _trame(ident)
    row = modeles5684.current(desk, ident)
    relecteur = str(row.get('validated_by') or '') if row.get('state') == 'validated' else ''
    if relecteur and D.est_identite_ia(relecteur):
        relecteur = ''
    statut = 'relu' if relecteur else 'experimental'
    return {'id': ident, 'titre': t['titre'], 'territoire': t.get('territoire') or 'CA-QC', 'matiere': t.get('matiere') or '', 'langue': t['langue'],
            'version': int(row.get('version') or 1), 'redaction_le': t.get('redaction_le') or '', 'date_revision': str(row.get('review_date') or '') if relecteur else '',
            'relecteur': relecteur, 'etat_registre': str(row.get('state') or ''), 'statut': statut,
            'statut_libelle': STATUTS[statut] if statut == 'experimental' else 'Relu et validé par %s le %s (version %d)' % (
                relecteur, row.get('review_date') or '', int(row.get('version') or 1)),
            'corporative': corporative(ident), 'sources': list(t['sources']), 'type_acte': t['type_acte'], 'categorie': t['categorie']}


def catalogue(desk):
    return [qualification(desk, i) for i in identifiants()]


def drapeaux_regime(regime):
    """``{'lsaq': bool, 'lcsa': bool}`` d'après le CHOIX de l'avocat (« LSAQ » ou « LCSA ») ; rien d'autre n'est lu."""
    r = str(regime or '').strip().upper()
    if r not in REGIMES:
        raise Stop('regime_constitution_a_choisir')
    return {'lsaq': r == 'LSAQ', 'lcsa': r == 'LCSA'}


def controle_regime(drapeaux):
    """Contrôle avant un document corporatif final : exactement un régime coché."""
    lsaq, lcsa = bool((drapeaux or {}).get('lsaq')), bool((drapeaux or {}).get('lcsa'))
    if lsaq and lcsa:
        raise Stop('regime_constitution_double')
    if not (lsaq or lcsa):
        raise Stop('regime_constitution_a_choisir')
    return 'LSAQ' if lsaq else 'LCSA'


def apercu(ident, valeurs=None, drapeaux=None, final=False):
    """Texte de la trame (lecture seule) ; ``final`` : pour une trame corporative, le régime doit être choisi (sinon refus)."""
    from . import bibliotheque5639 as B
    t = B.BUILTIN[_trame(ident)['id']]
    flags = {**B.flags_for(t, {}), **{k: bool(v) for k, v in (drapeaux or {}).items()}}
    if final and corporative(ident):
        controle_regime(flags)
    return B.plain_text(B.render(t, B.values_for(t, valeurs or {}), flags))
