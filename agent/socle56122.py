"""5.6.122 (§ 0 Adoption, AD5 et AD6) : un socle activé par défaut, le reste activé volontairement ; la maturité dite fonction par fonction.

- **Socle** (``SOCLE``) : messagerie, dossiers, rédaction, agenda et délais, plus les pages qui font marcher le logiciel (Aujourd'hui,
  Paramètres, aide, état et dépannage, compte). Toujours visible.
- **Mode** : ``socle`` (le reste est caché du panneau « Toutes les fonctions », des onglets et de la recherche tant qu'il n'est pas
  activé) ou ``tout`` (comme avant). Une installation EXISTANTE reste en ``tout`` (rien ne disparaît après une mise à jour) ; un cabinet
  NEUF (premier écran montré : ``premier56121.redirection``) démarre en ``socle``. Les pages restent accessibles par leur adresse : on
  allège le menu, on ne retire rien.
- **Maturité** (``MATURITE``) : ``stable``, ``essai`` (à l'essai) ou ``experimental`` (expérimental), affichée dans le panneau et dans
  Paramètres › Démarrer › Fonctions du cabinet. Une fonction non classée est « à l'essai ».
- **Réglage** : administrateur seulement, route ``m56122/socle/enregistrer`` (cases « Activer », bouton « Tout afficher ») ; fichier privé
  ``<state_dir>/socle56122.json`` (lisible sans la base : le panneau le lit à chaque page, mise en cache par date de modification).
Délais : le logiciel n'est jamais la seule source ; le rappel figure dans la maturité de la fonction « Délais » (AD5).
"""
from html import escape as e
import json
import os
from pathlib import Path
import threading
import time

from .common import Stop

FICHIER = 'socle56122.json'
PREFIXE = 'm56122/socle/'
MODES = ('socle', 'tout')
SOCLE = frozenset((
    # messagerie
    'courriels', 'a_relire', 'contacts',
    # dossiers
    'dossiers', 'fichiers',
    # rédaction (avec la recherche qui la nourrit)
    'documents', 'production', 'projets', 'livrables', 'modeles_word', 'modeles_actes', 'assistant', 'missions', 'recherche',
    'recherche_juridique', 'verification',
    # agenda et délais
    'planning', 'taches', 'mes_taches', 'rendez_vous', 'echeances', 'prescriptions',
    # ce qui fait marcher le logiciel
    'aujourdhui', 'parametres', 'mon_compte', 'guide_installation', 'guide_utilisation', 'mise_en_service', 'diagnostic', 'etat_systeme',
    'a_propos', 'securite_serveur', 'journal_audit', 'administration', 'prereglages', 'ce_que_je_retiens', 'vue_ia',
    # 5.6.123 (décision de l'avocat) : activées par défaut pour un cabinet neuf aussi
    'accueil_administratif', 'navigateur', 'signature_electronique', 'reunions', 'agents', 'agents_ia', 'agents_documents', 'orchestrateur',
    'complement_word', 'mcp', 'mes_connecteurs', 'routage', 'mobile',
))
STABLE = frozenset((
    'aujourdhui', 'dossiers', 'fichiers', 'courriels', 'a_relire', 'planning', 'taches', 'mes_taches', 'documents', 'production', 'projets',
    'livrables', 'echeances', 'recherche', 'contacts', 'modeles_word', 'parametres', 'mon_compte', 'guide_installation', 'guide_utilisation',
    'mise_en_service', 'diagnostic', 'etat_systeme', 'a_propos', 'journal_audit', 'securite_serveur', 'administration',
))
EXPERIMENTAL = frozenset((
    'talk', 'accueil_administratif', 'telephonie_bland', 'traduction_directe', 'mobile', 'navigateur', 'signature_electronique',
    'orchestrateur', 'initiatives', 'agents_ia', 'agents', 'agents_documents', 'ecosysteme', 'contribution', 'banc_essai', 'evaluations',
    'studio', 'reunions', 'autonomie', 'apprentissage', 'complement_word', 'mcp', 'mes_connecteurs', 'routage',
))
NIVEAUX = {'stable': 'Stable', 'essai': 'À l’essai', 'experimental': 'Expérimental'}
EXPLICATIONS = {
    'stable': 'utilisée chaque jour au cabinet, comportement établi',
    'essai': 'utilisable, à vérifier sur vos cas ; signalez ce qui cloche',
    'experimental': 'premier jet : à essayer sur des données fictives, jamais seule source',
}
NOTES = {'echeances': 'Le logiciel n’est jamais la seule source de vos délais : exportez-les dans votre agenda et gardez un double contrôle.',
         'prescriptions': 'Le logiciel n’est jamais la seule source de vos délais : exportez-les dans votre agenda et gardez un double contrôle.'}
_CACHE = {}
_VERROU = threading.Lock()


def maturite(fid):
    return 'stable' if fid in STABLE else 'experimental' if fid in EXPERIMENTAL else 'essai'


def _chemin(cfg):
    state = str((cfg or {}).get('state_dir') or '')
    return Path(state) / FICHIER if state else None


def lire(cfg):
    """``{'mode', 'activees'}`` ; sans fichier (installation existante, essais) : ``tout``."""
    p = _chemin(cfg)
    if p is None:
        return {'mode': 'tout', 'activees': []}
    try:
        mtime = p.stat().st_mtime_ns
    except OSError:
        return {'mode': 'tout', 'activees': []}
    cle = str(p)
    deja = _CACHE.get(cle)
    if deja and deja[0] == mtime:
        return deja[1]
    try:
        data = json.loads(p.read_text(encoding='utf-8'))
        v = {'mode': data['mode'] if data.get('mode') in MODES else 'tout',
             'activees': sorted({str(x) for x in data.get('activees') or [] if isinstance(x, str)})}
    except (OSError, ValueError, TypeError, KeyError):
        v = {'mode': 'tout', 'activees': []}
    _CACHE[cle] = (mtime, v)
    return v


def _ecrire(cfg, valeur):
    p = _chemin(cfg)
    if p is None:
        raise Stop('configuration_introuvable')
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + '.%d.tmp' % os.getpid())
    with _VERROU:
        tmp.write_text(json.dumps(valeur, ensure_ascii=False, indent=1), encoding='utf-8')
        os.replace(tmp, p)
        _CACHE.pop(str(p), None)                 # relu au prochain affichage, même si la date de modification n'a pas bougé


def initialiser(cfg):
    """Cabinet NEUF : démarre sur le socle (une seule fois ; jamais pour une installation qui a déjà un réglage)."""
    p = _chemin(cfg)
    if p is None or p.exists():
        return False
    _ecrire(cfg, {'mode': 'socle', 'activees': [], 'le': time.strftime('%Y-%m-%dT%H:%M:%S'), 'par': 'premier_lancement'})
    return True


def active(cfg, fid):
    """La fonction figure-t-elle dans le menu (panneau, onglets, recherche) ?"""
    return active_selon(lire(cfg), fid)


def active_selon(r, fid):
    """Même règle sur un réglage déjà lu (``lire``) : le menu le lit UNE fois par page, pas une fois par fonction."""
    return r['mode'] == 'tout' or fid in SOCLE or fid in r['activees']


def enregistrer(cfg, role, data):
    if role != 'administrateur':
        raise Stop('role_insuffisant')
    from .fonctions5631 import INDEX
    mode = str(data.get('mode') or 'socle')
    if mode not in MODES:
        raise Stop('mode_inconnu')
    activees = sorted(k[2:] for k, v in (data or {}).items() if k.startswith('f:') and v is True and k[2:] in INDEX and k[2:] not in SOCLE)
    _ecrire(cfg, {'mode': mode, 'activees': activees, 'le': time.strftime('%Y-%m-%dT%H:%M:%S'), 'par': 'administrateur'})
    if mode == 'tout':
        return {'mode': mode, 'activees': activees, 'message': 'Toutes les fonctions sont affichées dans le menu.'}
    return {'mode': mode, 'activees': activees,
            'message': 'Socle enregistré : %d fonction(s) activée(s) en plus du socle. Les autres restent accessibles par leur adresse.' % len(activees)}


def badge_html(fid):
    m = maturite(fid)
    if m == 'stable':
        return ''
    return '<span class="soc122-badge soc122-%s" title="%s">%s</span>' % (m, e(EXPLICATIONS[m], quote=True), e(NIVEAUX[m]))


def section_html(cfg, prefix, role):
    """Paramètres › Démarrer : « Fonctions du cabinet » — socle, fonctions à activer, maturité de chacune."""
    from . import i18n5631 as i18n
    from .fonctions5631 import FUNCTIONS, FAMILLE
    from . import familles56101 as fam
    r = lire(cfg)
    admin = role == 'administrateur'
    lignes_socle, lignes_autres = [], []
    for fid, _g, _route, _al, _n in FUNCTIONS:
        try:
            nom = i18n.t('fn.%s.label' % fid)
        except Exception:   # noqa: BLE001
            nom = fid
        famille = fam.libelle(FAMILLE.get(fid, ''), None) if FAMILLE.get(fid) else ''
        m = maturite(fid)
        info = '<span class="soc122-niveau soc122-%s">%s</span>' % (m, e(NIVEAUX[m]))
        note = ('<small class="soc122-note">%s</small>' % e(NOTES[fid])) if fid in NOTES else ''
        if fid in SOCLE:
            lignes_socle.append('<li><strong>%s</strong> <small>%s</small> %s%s</li>' % (e(nom), e(famille), info, note))
        else:
            coche = ' checked' if fid in r['activees'] or r['mode'] == 'tout' else ''
            lignes_autres.append('<li><label><input type="checkbox" name="f:%s"%s%s> <strong>%s</strong></label> <small>%s</small> %s%s</li>' % (
                e(fid, quote=True), coche, '' if admin else ' disabled', e(nom), e(famille), info, note))
    legende = ''.join('<li><span class="soc122-niveau soc122-%s">%s</span> : %s</li>' % (k, e(v), e(EXPLICATIONS[k])) for k, v in NIVEAUX.items())
    etat = ('Mode actuel : <strong>toutes les fonctions affichées</strong>.' if r['mode'] == 'tout' else
            'Mode actuel : <strong>socle</strong>, plus %d fonction(s) activée(s).' % len(r['activees']))
    boutons = ('<p><button class="ax-btn" type="submit" data-extra="mode=socle">Enregistrer le socle et mes choix</button> '
               '<button class="ax-btn ghost" type="submit" data-extra="mode=tout">Tout afficher</button></p>') if admin else \
        '<p class="ax-muted">Seul un administrateur change ces réglages.</p>'
    return ('<details class="p5621-section p5660-sec" id="fonctions-cabinet"><summary>Fonctions du cabinet : socle et fonctions à activer</summary>'
            '<section class="ax-card soc122"><p>%s Le socle (messagerie, dossiers, rédaction, agenda et délais) est toujours là ; le reste '
            's’active quand vous en avez besoin. Une fonction non activée reste accessible par son adresse : seul le menu s’allège.</p>'
            '<ul class="soc122-legende">%s</ul><h3>Socle, toujours actif (%d)</h3><ul class="soc122-liste">%s</ul>'
            '<form class="m5-form" data-api="%senregistrer" data-reload><h3>À activer selon vos besoins (%d)</h3><ul class="soc122-liste">%s</ul>%s</form>'
            '</section></details>') % (etat, legende, len(lignes_socle), ''.join(lignes_socle), PREFIXE, len(lignes_autres), ''.join(lignes_autres), boutons)


# ================================================================================================ routes
def allowed(role, method, api):
    route = str(api or '').split('?', 1)[0]
    return method == 'POST' and role == 'administrateur' and route == PREFIXE + 'enregistrer'


def api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor
    owner, role = actor(env)
    try:
        if not allowed(role, method, name):
            raise Stop('role_insuffisant')
        from .web440 import check_post
        data = check_post(env, auth)
        out = enregistrer(desk.c, role, data if isinstance(data, dict) else {})
        desk.audit('socle56122_regle', {'mode': out['mode'], 'activees': len(out['activees']), 'owner': owner})
        return _out(out)
    except Stop as ex:
        code = str(ex).split(':')[0]
        return _out({'error': code, 'message': {'role_insuffisant': 'Réservé à un administrateur.', 'mode_inconnu': 'Choix inconnu.'}.get(
            code, 'Réglage impossible.')}, '403 Forbidden' if code == 'role_insuffisant' else '400 Bad Request')


def _out(valeur, status='200 OK'):
    return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(valeur, ensure_ascii=False, default=str),
            'headers': [('Cache-Control', 'private, no-store')]}
