"""5.6.129 (lot RC) : recentrer la surface — fonctions du cœur, modules, et liste PROPOSÉE à l'avocat.

Décision de l'avocat (22 décembre 2026) : la décision du 17 décembre (5.6.123) est gardée — les fonctions expérimentales restent activées
par défaut, y compris pour un cabinet neuf. Ce module ne cache ni ne retire rien : il classe et il propose.

- **Cœur** (cahier 5.6.129, lot RC) : courriels, dossiers, pièces, échéances, rédaction, recherche — chacun avec ses parcours navigateur
  et ses mesures de qualité (``docs/SURFACE.md``, contrôlé par ``tests/test_v56129_surface.py``).
- **Modules** : tout le reste du registre ``fonctions5631``, avec sa maturité (``socle56122``).
- **Proposition** : fonctions non ouvertes depuis ``usage56101.SEUIL`` jours (compteur d'usage local, s'il est actif) ou classées
  « expérimental » ; pour chacune, ce qui est suggéré (garder, ou décocher dans Paramètres › Démarrer › Fonctions du cabinet). Rien n'est
  retiré sans le geste de l'administrateur, et une fonction du socle reste toujours accessible par son adresse.
"""
from html import escape as e

COEUR = (
    ('courriels', 'Courriels', ('courriels', 'a_relire')),
    ('dossiers', 'Dossiers', ('dossiers', 'fichiers')),
    ('pieces', 'Pièces', ('fichiers', 'livrables')),
    ('echeances', 'Échéances', ('echeances', 'planning')),
    ('redaction', 'Rédaction', ('documents', 'production', 'projets')),
    ('recherche', 'Recherche', ('recherche', 'recherche_juridique')),
)


def fonctions_du_coeur():
    return sorted({fid for _cle, _lib, fids in COEUR for fid in fids})


def proposition(desk):
    """Lecture seule : [{'id', 'libelle', 'maturite', 'raisons', 'suggestion'}] — jamais d'écriture."""
    from . import fonctions5631 as reg, socle56122 as soc
    coeur = set(fonctions_du_coeur())
    try:
        from .usage56101 import releve
        r = releve(desk)
        inutilisees = {l['id']: l for l in r['lignes']} if r.get('actif') and not r.get('jeune') else {}
    except Exception:   # noqa: BLE001 — compteur absent ou désactivé : seule la maturité compte
        inutilisees = {}
    out = []
    for fid, *_ in reg.FUNCTIONS:
        if fid in coeur:
            continue
        maturite = soc.maturite(fid)
        raisons = []
        if fid in inutilisees:
            d = inutilisees[fid]['derniere']
            raisons.append('non ouverte depuis plus de %d jours%s' % (_seuil(), (' (dernière ouverture : %s)' % d) if d else ''))
        if maturite == 'experimental':
            raisons.append('expérimentale')
        if not raisons:
            continue
        suggestion = ('à garder si vous l’utilisez ; sinon décochez-la (elle reste accessible par son adresse)'
                      if fid not in soc.SOCLE else 'dans le socle : toujours accessible ; à garder ou à signaler si elle vous gêne')
        out.append({'id': fid, 'libelle': _libelle(fid), 'maturite': maturite, 'raisons': raisons, 'suggestion': suggestion})
    return out


def _seuil():
    try:
        from .usage56101 import SEUIL
        return SEUIL
    except Exception:   # noqa: BLE001
        return 60


def _libelle(fid):
    try:
        from . import i18n5631
        return i18n5631.t('fn.%s.label' % fid) or fid
    except Exception:   # noqa: BLE001
        return fid


def section_html(desk, prefix, role):
    """Paramètres › Démarrer : la liste proposée (administrateur et avocat la lisent ; seul l'administrateur règle le menu)."""
    if role not in ('administrateur', 'avocat'):
        return ''
    lignes = proposition(desk)
    corps = ''.join('<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>' % (
        e(x['libelle']), e({'stable': 'Stable', 'essai': 'À l’essai', 'experimental': 'Expérimental'}.get(x['maturite'], x['maturite'])),
        e(', '.join(x['raisons'])), e(x['suggestion'])) for x in lignes)
    return ('<section class="ax-card" id="surface56129"><h2>Fonctions peu utilisées ou fragiles : proposition</h2><p>Liste proposée, '
            'pour alléger votre menu : <strong>rien n’est retiré sans votre geste</strong>. Les fonctions du cœur (courriels, dossiers, pièces, '
            'échéances, rédaction, recherche) n’y figurent jamais. Pour retirer une fonction du menu, décochez-la dans « Fonctions du cabinet » '
            'ci-dessus (administrateur) ; elle reste accessible par son adresse.</p><table class="vf-table"><thead><tr><th>Fonction</th>'
            '<th>Maturité</th><th>Pourquoi</th><th>Suggestion</th></tr></thead><tbody>%s</tbody></table></section>') % (
        corps or '<tr><td colspan="4">Aucune fonction à signaler.</td></tr>')
