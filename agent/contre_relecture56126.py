"""5.6.126 (lot CA) : contre-relecture adverse D'OFFICE avant la remise d'un acte ou d'une consultation.

La relecture « comme le confrère adverse » (``relecture_adverse56122``, lot HV1) existait sur demande. Elle tourne désormais d'office dans
« Vérifier avant remise » (``controle_envoi56122``) pour chaque fichier Word joint qui est un acte ou une consultation :
- **contrôles déterministes** (faits et preuves, fondement, jurisprudence, demandes, et désormais prescription non traitée) : aucun modèle,
  aucun coût, quelques dixièmes de seconde, durée affichée ;
- **résultat** : une liste COURTE des faiblesses (critiques et importantes, au plus ``MAX_FAIBLESSES``), chacune avec l'endroit du texte
  (extrait) et, quand elle se calcule, une proposition ; jamais une réécriture silencieuse : le constat est « à confirmer », la décision
  reste celle de l'avocat, et la relecture complète (avec corrections en révisions suivies) s'ouvre depuis le document ;
- **débrayable dossier par dossier** (``regler``) par l'avocat ou l'administrateur ; réglage journalisé ;
- **angles du pack « contrôle des écrits »** (MikeOSS, s'il est activé) : leurs méthodes s'ajoutent à la relecture approfondie par l'IA
  (``angles``), facultative et annoncée avec son coût, comme avant.
Un fichier qui n'est ni un acte ni une consultation (lettre simple, tableau) n'est pas relu ici.
"""
import time

from .common import Stop, fold

REGLAGE = 'contre_relecture56126:desactivee:'
MAX_FAIBLESSES = 5
PACK_ANGLES = 'legal-verification'
_ACTE = ('par ces motifs', 'plaise au', 'plaise a', 'a ces causes', 'dispositif', 'conclusions', 'assignation', 'requete', 'consultation',
         'memoire', 'note en delibere', 'avis juridique', 'sur la competence', 'en droit', 'discussion')


def active(desk, matter):
    if not matter:
        return True
    try:
        return not bool(desk.settings(REGLAGE + str(matter), False))
    except Exception:   # noqa: BLE001
        return True


def regler(desk, owner, role, matter, actif):
    if role not in ('administrateur', 'avocat'):
        raise Stop('role_insuffisant')
    if not str(matter or '').strip():
        raise Stop('dossier_requis')
    desk.setting(REGLAGE + str(matter), not bool(actif))
    desk.audit('contre_relecture56126_reglage', {'dossier': str(matter), 'active': bool(actif), 'par': owner})
    return {'ok': True, 'active': bool(actif)}


def est_acte(blocs):
    """Acte ou consultation : marques de structure dans les premiers et derniers paragraphes (dispositif, titre de l'écrit, discussion)."""
    tete = ' '.join(str(b.get('text') or '') for b in blocs[:15] + blocs[-25:])
    t = ' ' + fold(tete).lower() + ' '
    return sum(1 for m in _ACTE if ' ' + m in t) >= 1 and len(blocs) >= 5


def relire(desk, matter, raw, horloge=time.monotonic):
    """``{'faiblesses': [...], 'total': n, 'duree_s': x}`` ou ``None`` si le fichier n'est pas un acte. Jamais d'écriture."""
    from . import docx_suivi56122 as D, relecture_adverse56122 as RA
    debut = horloge()
    blocs = [b for b in D.blocs(raw) if str(b.get('text') or '').strip()]
    if not est_acte(blocs):
        return None
    date_utile = RA.date_utile_du_dossier(desk, matter)
    objections = RA.analyser_blocs(desk, matter, blocs, date_utile)
    graves = [o for o in objections if o['gravite'] in ('critique', 'important')]
    faiblesses = [{'gravite': o['gravite'], 'objection': o['objection'], 'detail': o.get('detail') or '',
                   'extrait': ((o.get('ancre') or {}).get('extrait') or '')[:160], 'proposition': o.get('proposition') or ''}
                  for o in graves[:MAX_FAIBLESSES]]
    return {'faiblesses': faiblesses, 'total': len(graves), 'duree_s': round(horloge() - debut, 2)}


def constat(desk, matter, nom, raw):
    """Constat « à confirmer » de « Vérifier avant remise », ou ``None`` (rien à dire, réglage coupé, fichier hors champ)."""
    if not active(desk, matter):
        return None
    try:
        r = relire(desk, matter, raw)
    except Exception:   # noqa: BLE001 — la contre-relecture n'empêche jamais la remise
        return None
    if not r or not r['faiblesses']:
        return None
    lignes = []
    for i, f in enumerate(r['faiblesses'], 1):
        ligne = '%d) %s%s' % (i, f['objection'], (' (%s)' % f['detail']) if f['detail'] else '')
        if f['extrait']:
            ligne += ' — « %s »' % f['extrait']
        if f['proposition']:
            ligne += ' — proposition : %s' % f['proposition'][:120]
        lignes.append(ligne)
    reste = r['total'] - len(r['faiblesses'])
    detail = ' '.join(lignes) + (' (et %d autre(s))' % reste if reste > 0 else '') + ' — relu d’office en %.1f s, sans IA, sans coût.' % r['duree_s']
    return {'libelle': 'Contre-relecture adverse : %d faiblesse(s) à examiner' % r['total'], 'detail': detail}


def angles(desk, owner='cabinet'):
    """Méthodes du pack « contrôle des écrits » activé (attaque par le confrère adverse, première lecture du juge, revue contradictoire),
    pour la relecture approfondie par l'IA ; ``''`` si le pack n'est pas activé."""
    try:
        from . import competences5632 as c
        from .packs_competences56126 import ids_du_pack
        ids = set(ids_du_pack(PACK_ANGLES))
        lignes = [s for s in c.listing(desk, owner) if s['enabled'] and s['id'] in ids]
        if not lignes:
            return ''
        choisies = [{'id': s['id'], 'version': s['version'], 'mode': 'automatique', 'reason': 'Angle de la contre-relecture'} for s in lignes[:3]]
        return c.instructions_for(desk, choisies, budget=5000, query='relecture adverse', phase='controle')
    except Exception:   # noqa: BLE001
        return ''
