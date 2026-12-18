"""5.6.122 (lot MT6) : « Dossier des modèles du cabinet » — les modèles du cabinet entrent par défaut, sans import à la main.

L'avocat (ou l'administrateur) désigne UN dossier de ce poste ou du serveur (par exemple le dossier « Modèles » synchronisé par Nextcloud).
Un travail de fond (``modeles56122_dossier``) le parcourt, sous-dossiers compris, et importe chaque NOUVEAU fichier (.docx, .doc, .rtf,
.odt, .pdf) dans « Importer vos modèles » : analyse, puis « à relire » ; rien n'est utilisé avant la validation de l'avocat (lot MC). Le nom
du sous-dossier aide à reconnaître le type (série d'actes). Doublons écartés (empreinte : un fichier déjà importé ne l'est jamais deux fois),
fichiers vides, trop lourds ou temporaires de Word comptés à part ; RIEN n'est modifié, déplacé ni supprimé dans le dossier source. Le
dossier est relu à la demande (« Importer maintenant ») et, si l'avocat le veut, une fois par jour. Les modèles restent dans l'installation
du cabinet : rien n'est envoyé ailleurs.
"""
import hashlib
import os
from pathlib import Path
import re
import time

from .common import Stop

CLE = 'modeles56122:dossier'
CLE_BILAN = 'modeles56122:bilan'
JOB = 'modeles56122_dossier'
FOURNIS = Path(__file__).resolve().parent / 'data' / 'modeles_fournis56122'   # pack public : modèles anonymisés validés par leur auteur
MAX_FICHIERS = 500                 # par passage ; le reste au passage suivant
LOT = 20
INTERVALLE = 86400


def reglage(desk):
    r = desk.settings(CLE, {}) or {}
    return {'chemin': str(r.get('chemin') or ''), 'auto': bool(r.get('auto')), 'par': str(r.get('par') or ''), 'role': str(r.get('role') or ''),
            'le': str(r.get('le') or '')}


def bilan(desk):
    return desk.settings(CLE_BILAN, {}) or {}


def _valider_chemin(chemin):
    chemin = str(chemin or '').strip().strip('"')
    if not chemin:
        return ''
    if len(chemin) > 400 or any(ord(c) < 32 for c in chemin):
        raise Stop('dossier_modeles_invalide')
    p = Path(chemin)
    if not p.is_absolute():
        raise Stop('dossier_modeles_relatif')
    try:
        p = p.resolve(strict=True)
    except (OSError, RuntimeError):
        raise Stop('dossier_modeles_introuvable') from None
    if not p.is_dir():
        raise Stop('dossier_modeles_introuvable')
    if p.parent == p:                                   # racine d'un disque : trop large
        raise Stop('dossier_modeles_trop_large')
    return str(p)


def enregistrer(desk, acteur, data):
    from .modeles_cadre56121 import ROLES_DECISION, _acteur
    a = _acteur(acteur)
    if a.role not in ROLES_DECISION:
        raise Stop('role_insuffisant')
    chemin = _valider_chemin(data.get('chemin'))
    valeur = {'chemin': chemin, 'auto': bool(data.get('auto')) and bool(chemin), 'par': a.compte[:160], 'role': a.role,
              'le': time.strftime('%Y-%m-%dT%H:%M:%S')}
    desk.setting(CLE, valeur)
    desk.audit('modeles56122_dossier_regle', {'auto': valeur['auto'], 'defini': bool(chemin), 'owner': a.compte})
    return {**reglage(desk), 'message': ('Dossier enregistré : ses nouveaux modèles seront importés %s.' % (
        'chaque jour et à la demande' if valeur['auto'] else 'à la demande')) if chemin else 'Dossier des modèles retiré.'}


def lancer(desk, acteur):
    """« Importer maintenant » : met le passage en file (travail de fond, l'analyse peut prendre quelques minutes)."""
    from .modeles_cadre56121 import ROLES_DECISION, _acteur
    a = _acteur(acteur)
    if a.role not in ROLES_DECISION:
        raise Stop('role_insuffisant')
    if not reglage(desk)['chemin']:
        raise Stop('dossier_modeles_absent')
    job = desk.enqueue(JOB, {'par': a.compte[:160], 'role': a.role})
    return {'job': job, 'message': 'Import du dossier lancé : les nouveaux modèles apparaîtront « à relire » au fur et à mesure.'}


def fournis():
    """Fichiers du pack « Modèles fournis avec AxiorHub » (vide tant qu'aucun modèle n'a été validé pour le partage)."""
    return fichiers(str(FOURNIS)) if FOURNIS.is_dir() else []


def lancer_fournis(desk, acteur):
    """« Ajouter les modèles fournis » : ils entrent « à relire », comme ceux du cabinet ; rien n'est utilisé avant validation."""
    from .modeles_cadre56121 import ROLES_DECISION, _acteur
    a = _acteur(acteur)
    if a.role not in ROLES_DECISION:
        raise Stop('role_insuffisant')
    if not fournis():
        raise Stop('modeles_fournis_absents')
    job = desk.enqueue(JOB, {'par': a.compte[:160], 'role': a.role, 'source': 'fournis'})
    return {'job': job, 'message': 'Modèles fournis en cours d’ajout : ils apparaîtront « à relire ».'}


def _chemin_long(chemin):
    """5.6.124 (correctif) : sous Windows, forme étendue ``\\\\?\\`` du dossier parcouru : les modèles fournis (noms longs) installés sous
    un nom de compte long dépassaient 260 caractères et devenaient « illisibles » quand les chemins longs ne sont pas activés."""
    texte = str(chemin)
    if os.name != 'nt' or texte.startswith('\\\\?\\'):
        return Path(texte)
    texte = os.path.abspath(texte)
    if texte.startswith('\\\\'):
        return Path('\\\\?\\UNC\\' + texte[2:])
    return Path('\\\\?\\' + texte)


def fichiers(chemin):
    """(chemin, nom du sous-dossier) de chaque fichier admissible, dans l'ordre, sans suivre les liens ; fichiers cachés et temporaires
    de Word (« ~$… ») ignorés."""
    from .modeles_cadre56121 import FORMATS_IMPORT
    out = []
    racine = _chemin_long(chemin)
    for d, sous, noms in os.walk(racine, followlinks=False):
        sous[:] = sorted(s for s in sous if not s.startswith('.'))
        for n in sorted(noms):
            if n.startswith(('~$', '.')):
                continue
            ext = n.rsplit('.', 1)[-1].lower() if '.' in n else ''
            if ext not in FORMATS_IMPORT:
                continue
            p = Path(d) / n
            if p.is_symlink():
                continue
            out.append((p, '' if Path(d) == racine else Path(d).name))
    return out


def executer(desk, args=None):
    """Travail ``modeles56122_dossier`` : un passage sur le dossier ; bilan enregistré (et rendu)."""
    from . import modeles_cadre56121 as MC
    r = reglage(desk)
    args = args or {}
    compte, role = str(args.get('par') or r['par']), str(args.get('role') or r['role'])
    source_fournie = args.get('source') == 'fournis'
    if not source_fournie and not r['chemin']:
        return {'skipped': 'dossier_modeles_absent'}
    b = {'quand': time.strftime('%Y-%m-%dT%H:%M:%S'), 'importes': 0, 'deja': 0, 'vides': 0, 'trop_lourds': 0, 'refus': {}, 'reste': 0}
    try:
        liste = fournis() if source_fournie else fichiers(_valider_chemin(r['chemin']))
    except Stop as ex:
        b['erreur'] = str(ex).split(':')[0]
        desk.setting(CLE_BILAN, b)
        return b
    b['reste'] = max(0, len(liste) - MAX_FICHIERS)
    lot, dans_lot = MC.nouveau_lot(), 0
    for chemin, sous in liste[:MAX_FICHIERS]:
        try:
            taille = chemin.stat().st_size
            if taille == 0:
                b['vides'] += 1
                continue
            if taille > MC.MAX_DOCX:
                b['trop_lourds'] += 1
                continue
            raw = chemin.read_bytes()
        except OSError:
            b['refus']['illisible'] = b['refus'].get('illisible', 0) + 1
            continue
        if dans_lot >= LOT:
            lot, dans_lot = MC.nouveau_lot(), 0
        cle = 'auto-' + hashlib.sha256(raw).hexdigest()[:48]
        try:
            x = MC.importer(desk, (compte, role), raw, chemin.name, lot, cle, sous)
        except Stop as ex:
            code = str(ex).split(':')[0]
            b['refus'][code] = b['refus'].get(code, 0) + 1
            continue
        except Exception:   # noqa: BLE001 — un fichier abîmé n'arrête pas le passage
            b['refus']['erreur'] = b['refus'].get('erreur', 0) + 1
            continue
        if x.get('rejoue'):
            b['deja'] += 1
        else:
            b['importes'] += 1
            dans_lot += 1
    if not source_fournie:
        desk.setting(CLE_BILAN, b)
    desk.audit('modeles56122_dossier_passe', {**{k: v for k, v in b.items() if k != 'quand'}, 'source': 'fournis' if source_fournie else 'cabinet'})
    return b


def planifier(desk, now_ts=None):
    """Appelé par le planificateur : un passage par jour quand l'avocat l'a demandé."""
    r = reglage(desk)
    if not (r['chemin'] and r['auto']):
        return False
    now_ts = now_ts or time.time()
    if now_ts - (desk.settings('auto:' + JOB, 0) or 0) < INTERVALLE:
        return False
    desk.enqueue(JOB, {'par': r['par'], 'role': r['role']}, priority=75)
    desk.setting('auto:' + JOB, now_ts)
    return True


MESSAGES = {
    'dossier_modeles_invalide': 'Chemin de dossier invalide.',
    'dossier_modeles_relatif': 'Indiquez le chemin complet du dossier (par exemple celui du dossier Nextcloud synchronisé sur ce poste).',
    'dossier_modeles_introuvable': 'Dossier introuvable sur ce poste ou ce serveur.',
    'dossier_modeles_trop_large': 'Choisissez un dossier de modèles, pas la racine d’un disque.',
    'dossier_modeles_absent': 'Indiquez d’abord le dossier des modèles du cabinet.',
    'modeles_fournis_absents': 'Aucun modèle fourni avec cette version.',
}


def section_html(desk, role):
    from html import escape as e
    from .modeles_cadre56121 import ROLES_DECISION
    r, b = reglage(desk), bilan(desk)
    if b:
        refus = sum((b.get('refus') or {}).values())
        resume = ('Dernier passage %s : %d importé(s), %d déjà présent(s)%s%s%s%s.' % (
            e(str(b.get('quand', ''))[:16].replace('T', ' à ')), b.get('importes', 0), b.get('deja', 0),
            ', %d vide(s) (non synchronisé ?)' % b['vides'] if b.get('vides') else '', ', %d trop lourd(s)' % b['trop_lourds'] if b.get('trop_lourds') else '',
            ', %d refusé(s)' % refus if refus else '', ', %d au prochain passage' % b['reste'] if b.get('reste') else ''))
        if b.get('erreur'):
            resume = 'Dernier passage impossible : %s' % e(MESSAGES.get(b['erreur'], b['erreur']))
    else:
        resume = 'Aucun passage pour l’instant.'
    if role not in ROLES_DECISION:
        return ('<section class="mc121-dossier" aria-labelledby="mc122-dossier-t"><h2 id="mc122-dossier-t">Dossier des modèles du cabinet</h2>'
                '<p class="ax-muted">%s</p><p class="ax-muted">%s</p></section>') % (
            e(r['chemin'] or 'Non défini (avocat ou administrateur).'), resume)
    n_fournis = len(fournis())
    bloc_fournis = ('<p>Modèles fournis avec AxiorHub : %d modèle(s) anonymisé(s), partagé(s) par leur auteur. <button type="button" '
                    'class="ax-btn ghost" data-mc122-fournis>Ajouter les modèles fournis</button></p>' % n_fournis) if n_fournis else ''
    return ('<section class="mc121-dossier" aria-labelledby="mc122-dossier-t"><h2 id="mc122-dossier-t">Dossier des modèles du cabinet</h2>' + bloc_fournis +
            '<p class="ax-muted">Désignez le dossier où le cabinet range ses modèles (par exemple le dossier « Modèles » synchronisé par '
            'Nextcloud) : ses nouveaux fichiers entrent ici, « à relire », sans import à la main. Rien n’est modifié ni supprimé dans ce dossier.</p>'
            '<form class="mc121-dossier-form" data-mc122-dossier><p><label for="mc122-chemin">Chemin du dossier</label>'
            '<input id="mc122-chemin" name="chemin" maxlength="400" value="%s"></p>'
            '<p><label><input type="checkbox" name="auto"%s> Importer automatiquement les nouveaux modèles (une fois par jour)</label></p>'
            '<p><button type="submit" class="ax-btn">Enregistrer</button> <button type="button" class="ax-btn ghost" data-mc122-importer%s>'
            'Importer maintenant</button></p><p class="mc121-statut" role="status" aria-live="polite" data-mc122-statut></p>'
            '<p class="ax-muted" data-mc122-bilan>%s</p></form></section>') % (
        e(r['chemin'], quote=True), ' checked' if r['auto'] else '', '' if r['chemin'] else ' disabled', resume)
