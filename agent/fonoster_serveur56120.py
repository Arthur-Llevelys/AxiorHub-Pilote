"""5.6.120 (lot FO) : pont AxiorHub ↔ Fonoster et Fonoster installés en quelques clics sur le serveur installé par paquet — côté interface.

Même principe que l'installation d'Unsloth Studio (``unsloth_serveur56119``, 5.6.119 lot F) : l'interface n'a aucun droit root et n'en
aura jamais ; elle dépose une demande que le lanceur root ``configure-fonoster-serveur.py`` (unités ``axiorhub-fonoster-demande.path`` et
``.service``) traite en ne retenant qu'une liste fermée d'actions (relue ici par ``importlib`` : ``valider_demande``, aucune copie) ; elle
lit l'état qu'il écrit (``etat.json``, sans secret). Récapitulatif avant toute action (``preparer`` : version figée, empreinte de
l'archive officielle, images, ports, espace disque), puis Installer (l'empreinte montrée part avec la demande), Démarrer, Arrêter, Mettre
à jour, Désinstaller (données gardées sauf case cochée), et transmission du jeton de liaison au pont.

**Jeton de liaison** : généré et rangé au coffre par ``telephonie56120`` ; ici, seul le CHEMIN du fichier du coffre est déposé pour le
lanceur (``jeton-coffre.json``), qui le lit sans suivre de lien et le remet au pont (fichier 0600 lu par systemd). Le jeton n'est jamais
affiché, journalisé ni écrit dans ``etat.json``.

**Bientôt disponible** : tant que le lanceur n'est pas qualifié sur un vrai serveur avec la ligne SIP du cabinet (``QUALIFIE`` faux,
raisons dans ``RESTE_A_QUALIFIER``), la section l'écrit et n'affiche AUCUN bouton ; ``demander`` refuse toute demande
(``fonoster_non_qualifie``).

Sorties réseau : faites par le lanceur root (archive officielle de Fonoster sur GitHub, images Docker) ; avant le dépôt d'une demande qui
télécharge, ``sortie_permise`` applique la règle du mode local strict puis ``data_policy5689.exiger`` ; les hôtes sont inscrits au
registre des prestataires, non admis. Aucun appel réseau à l'affichage ; aucune écriture pendant une lecture.
"""
from html import escape as e
import importlib.util
import json
import os
from pathlib import Path
import secrets

from .common import Stop

ROOT = Path(__file__).resolve().parents[1]
NOM_DOSSIER = 'fonoster-serveur'
ACTIONS_RESEAU = ('preparer', 'installer', 'mettre_a_jour')
PRESTATAIRES = (('github_com', 'GitHub (archive officielle de Fonoster)', 'github.com'),
                ('docker_hub', 'Docker Hub (images de Fonoster)', 'registry-1.docker.io'))
ETATS = {'actif': 'En marche', 'arrete': 'Arrêté', 'absent': 'Non installé'}
MESSAGES = {
    'fonoster_non_qualifie': 'L’installation du pont et de Fonoster depuis AxiorHub sera proposée après l’essai réel avec la ligne SIP du cabinet.',
    'installation_conteneur': 'Ce serveur fait tourner AxiorHub en conteneur : l’installation de Fonoster en quelques clics n’est proposée que sur un serveur installé par paquet.',
    'pilotage_non_installe': 'Le pilotage de Fonoster depuis les Paramètres n’est pas encore installé sur ce serveur : il l’est à la prochaine mise à jour d’AxiorHub.',
    'demande_en_cours': 'Une opération sur Fonoster est déjà en cours : attendez sa fin.',
    'etat_illisible': 'État de l’installation de Fonoster indisponible pour le moment.',
    'recapitulatif_requis': 'Lisez d’abord le récapitulatif (« Préparer l’installation »), puis cliquez sur « Installer ».',
    'recapitulatif_perime': 'Le récapitulatif a changé entre-temps : relisez-le, puis cliquez de nouveau.',
    'telechargement_local_strict': 'Mode local strict : admettez github.com et registry-1.docker.io au registre des prestataires (Paramètres › Confidentialité) avant d’installer Fonoster.',
    'jeton_absent': 'Générez d’abord le jeton de liaison (étape 3).',
    'action_inconnue': 'Action inconnue.',
    'valeur_invalide': 'Valeur refusée.',
    'parametre_manquant': 'Réglage manquant.',
    'demande_refusee': 'Demande refusée.',
    'aucune_operation': 'Aucune opération en cours.',
    'docker_absent': 'Docker n’est pas installé sur le serveur.',
    'docker_compose_absent': 'Docker Compose n’est pas installé sur le serveur.',
    'ports_illisibles': 'Les ports occupés n’ont pas pu être lus (commande ss).',
    'aucun_port_libre': 'Aucun port local libre trouvé pour Fonoster.',
    'archive_inattendue': 'L’archive téléchargée ne contient pas les fichiers de déploiement attendus : rien n’a été installé.',
    'empreinte_differente_du_recapitulatif': 'L’archive a changé depuis le récapitulatif : rien n’a été installé. Préparez de nouveau l’installation.',
    'compte_non_cree': 'Le compte système du pont n’a pas pu être créé.',
    'initialisation_fonoster_echouee': 'La préparation des secrets de Fonoster (init.sh) a échoué : voir le journal.',
    'demarrage_fonoster_echoue': 'Fonoster n’a pas démarré : voir le journal.',
    'arret_fonoster_echoue': 'Fonoster ne s’est pas arrêté : voir le journal.',
    'fonoster_non_installe': 'Fonoster n’est pas installé sur ce serveur.',
    'operation_annulee': 'Opération annulée : ce qui était fait est gardé ; relancez quand vous voulez.',
    'autre_operation_en_cours': 'Une autre opération système (mise à jour) est en cours : réessayez dans quelques minutes.',
    'code_modifiable_par_un_autre_compte': 'Le lanceur de Fonoster est modifiable par un autre compte que root : opération refusée.',
}
_RACINE = {}


def message(code):
    code = str(code).split(':')[0]
    return MESSAGES.get(code) or code.replace('_', ' ')


def racine():
    """Module ``configure-fonoster-serveur.py`` du dépôt : liste fermée et validation (rien n'y est exécuté en root)."""
    chemin = ROOT / 'configure-fonoster-serveur.py'
    cle = (str(chemin), chemin.stat().st_mtime_ns)
    if cle not in _RACINE:
        spec = importlib.util.spec_from_file_location('configure_fonoster_serveur56120', str(chemin))
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        _RACINE.clear()
        _RACINE[cle] = m
    return _RACINE[cle]


def type_installation(config=None):
    from .unsloth_serveur56119 import type_installation as t
    return t(config)


def dossier(desk):
    return Path(str(desk.c['state_dir'])) / NOM_DOSSIER


def pilotage_installe(desk):
    d = dossier(desk)
    return d.is_dir() and not d.is_symlink()


def lire_etat(desk):
    p = dossier(desk) / 'etat.json'
    if not os.path.lexists(p):
        return {}
    try:
        if p.is_symlink() or p.stat().st_size > 500_000:
            raise ValueError
        data = json.loads(p.read_text(encoding='utf-8'))
        if not isinstance(data, dict):
            raise ValueError
    except (OSError, ValueError):
        raise Stop('etat_illisible') from None
    return data


def _etat_sur(desk):
    try:
        return lire_etat(desk)
    except Stop:
        return {}


def en_cours(desk, etat=None):
    etat = _etat_sur(desk) if etat is None else etat
    return os.path.lexists(dossier(desk) / 'demande.json') or ((etat.get('derniere_action') or {}).get('etat') == 'en_cours')


def disponible(desk):
    """(proposée, code) : l'installation en quelques clics n'est proposée que qualifiée, sur un serveur installé par paquet, pilotage installé."""
    if not racine().QUALIFIE:
        return False, 'fonoster_non_qualifie'
    if type_installation(desk.c) != 'paquet':
        return False, 'installation_conteneur'
    if not pilotage_installe(desk):
        return False, 'pilotage_non_installe'
    return True, ''


def reste_a_qualifier():
    return list(racine().RESTE_A_QUALIFIER)


def deposer_reference_jeton(desk, chemin):
    """Chemin (seul, aucun secret) du jeton rangé au coffre, pour le lanceur root ; rien si le pilotage n'est pas installé."""
    if not chemin or not pilotage_installe(desk):
        return False
    d = dossier(desk)
    tmp = d / ('.jeton-coffre-%s.json' % secrets.token_hex(6))
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0), 0o640)
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        f.write(json.dumps({'chemin': str(chemin)}))
    os.replace(str(tmp), str(d / 'jeton-coffre.json'))
    return True


def sortie_permise(desk):
    from .selection_sources5697 import local_strict
    hotes = {h for _i, _n, h in PRESTATAIRES}
    if local_strict(desk):
        try:
            from .passerelle5689 import _admis
            if not hotes <= _admis(desk.c.get('state_dir'))[0]:
                return False, 'telechargement_local_strict'
        except Exception:   # noqa: BLE001 — registre illisible : refus
            return False, 'telechargement_local_strict'
    try:
        from .data_policy5689 import exiger
        for h in sorted(hotes):
            exiger(desk.c, 'mise_a_jour', h, finalite='installation_fonoster_serveur', local=False)
    except Stop as ex:
        return False, str(ex).split(':')[0]
    return True, ''


def inscrire_prestataires(desk, acteur):
    try:
        from .data_policy5689 import _ouvrir, enregistrer_prestataire
        db = _ouvrir(desk.c['state_dir'])
        try:
            connus = {r['id'] for r in db.execute('SELECT id FROM prestataires5689').fetchall()}
        finally:
            db.close()
        for ident, nom, hote in PRESTATAIRES:
            if ident not in connus:
                enregistrer_prestataire(desk, {'id': ident, 'nom': nom, 'hote': hote, 'nature': 'logiciel', 'public': True, 'admis': False,
                                               'finalites': ['installation_fonoster_serveur'], 'categories': []}, acteur)
    except Exception:   # noqa: BLE001 — l'inscription est une commodité ; la politique des données reste appliquée
        pass


def demander(desk, acteur, data, jeton_present=False):
    """Dépose UNE demande pour le lanceur root (mêmes contrôles qu'à la lecture par le lanceur, faits ici avant tout dépôt)."""
    ok, code = disponible(desk)
    if not ok:
        raise Stop(code)
    R = racine()
    try:
        demande = R.valider_demande({k: data.get(k) for k in ('action', 'empreinte', 'supprimer_donnees') if k in data})
    except R.Refus as ex:
        raise Stop(str(ex)) from None
    action = demande['action']
    etat = _etat_sur(desk)
    if action in ('installer', 'mettre_a_jour'):
        recap = etat.get('recapitulatif') or {}
        if not recap.get('empreinte'):
            raise Stop('recapitulatif_requis')
        if recap.get('empreinte') != demande['empreinte']:
            raise Stop('recapitulatif_perime')
    if action in ('installer', 'mettre_a_jour', 'transmettre_jeton') and not jeton_present:
        raise Stop('jeton_absent')
    if action in ACTIONS_RESEAU:
        inscrire_prestataires(desk, acteur)
        permis, code = sortie_permise(desk)
        if not permis:
            raise Stop(code)
    if en_cours(desk, etat):
        raise Stop('demande_en_cours')
    ident = secrets.token_hex(8)
    d = dossier(desk)
    tmp = d / ('.demande-%s.json' % ident)
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0), 0o640)
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        f.write(json.dumps(dict(demande, id=ident, par=str(acteur)[:80], at=desk.now()), ensure_ascii=False))
    os.replace(str(tmp), str(d / 'demande.json'))
    try:
        os.unlink(str(d / 'annulation'))
    except OSError:
        pass
    desk.audit('fonoster56120_demande', {'action': action, 'par': str(acteur)[:120]})
    textes = {'preparer': 'Récapitulatif demandé : le serveur vérifie Docker, les ports et l’espace disque, et télécharge l’archive officielle.',
              'installer': 'Installation demandée : le serveur l’applique étape par étape.', 'mettre_a_jour': 'Mise à jour demandée.',
              'demarrer': 'Démarrage demandé.', 'arreter': 'Arrêt demandé.', 'desinstaller': 'Désinstallation demandée.',
              'transmettre_jeton': 'Nouveau jeton transmis au pont (il redémarre).'}
    return {'ok': True, 'demande': ident, 'action': action, 'message': textes.get(action, 'Demande transmise au serveur.')}


def annuler(desk):
    if not en_cours(desk):
        raise Stop('aucune_operation')
    p = dossier(desk) / 'annulation'
    if not os.path.lexists(p):
        fd = os.open(str(p), os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0), 0o640)
        os.close(fd)
    return {'ok': True, 'message': 'Annulation demandée : le serveur s’arrête à la fin de l’étape en cours.'}


def etat_ecran(desk):
    """État pour l'écran (aucun secret) : proposée ou non, et ce que le lanceur a écrit."""
    ok, code = disponible(desk)
    out = {'disponible': ok, 'motif': code, 'message': message(code) if code else ''}
    if ok:
        etat = lire_etat(desk)
        out.update({k: etat.get(k) for k in ('installe', 'version', 'pont', 'fonoster', 'port_https', 'recapitulatif', 'derniere_action', 'maj')})
        out['en_cours'] = en_cours(desk, etat)
        der = etat.get('derniere_action') or {}
        if der.get('motif'):
            out['derniere_action'] = dict(der, message=message(der['motif']))
    return out


def section_html(desk, prefix):
    """Étape « Pont et Fonoster sur le serveur » de la carte « Accueil téléphonique » (aucun appel réseau, aucune écriture)."""
    ok, code = disponible(desk)
    titre = '<h3>6. Pont et Fonoster sur le serveur</h3>'
    if not ok:
        if code == 'fonoster_non_qualifie':
            raisons = ''.join('<li>%s</li>' % e(x) for x in reste_a_qualifier())
            return ('<div class="t120-bloc t120-installation" data-t120-pour="fonoster" data-t120-installation="bientot">%s'
                    '<p><span class="t120-badge">Bientôt disponible</span> %s</p>'
                    '<details class="t120-aide"><summary>Ce qui reste à vérifier avec la ligne SIP réelle du cabinet</summary><ul>%s</ul></details>'
                    '<p class="ax-muted">Le jeton de liaison est déjà rangé au coffre : l’installation le remettra elle-même au pont, sans rien '
                    'à copier.</p></div>') % (titre, e(message(code)), raisons)
        return ('<div class="t120-bloc t120-installation" data-t120-pour="fonoster" data-t120-installation="%s">%s<p class="ax-alert" role="status">%s</p></div>'
                % (e(code, quote=True), titre, e(message(code))))
    try:
        etat = lire_etat(desk)
    except Stop as ex:
        return '<div class="t120-bloc t120-installation" data-t120-pour="fonoster">%s<p class="ax-alert" role="status">%s</p></div>' % (titre, e(message(ex)))
    lignes = (('Fonoster', ETATS.get(etat.get('fonoster') or 'absent', 'Non installé')), ('Pont', ETATS.get(etat.get('pont') or 'absent', 'Non installé')),
              ('Version', etat.get('version') or '—'))
    tableau = ''.join('<tr><th scope="row">%s</th><td>%s</td></tr>' % (e(a), e(str(b))) for a, b in lignes)
    installe = bool(etat.get('installe'))
    boutons = [('preparer', 'Préparer l’installation' if not installe else 'Préparer la mise à jour', 'ghost')]
    if installe:
        boutons += [('demarrer', 'Démarrer', 'ghost'), ('arreter', 'Arrêter', 'ghost'), ('mettre_a_jour', 'Mettre à jour', ''),
                    ('desinstaller', 'Désinstaller', 'ghost danger')]
    else:
        boutons += [('installer', 'Installer', '')]
    html = ''.join('<button type="button" class="ax-btn %s" data-t120-installer="%s">%s</button> ' % (c, a, e(l)) for a, l, c in boutons)
    return ('<div class="t120-bloc t120-installation" data-t120-pour="fonoster" data-t120-installation="proposee">%s'
            '<div class="table"><table class="t120-etat"><tbody>%s</tbody></table></div>'
            '<div id="t120-recapitulatif" aria-live="polite"></div>'
            '<label class="t120-case" hidden id="t120-supprimer"><input type="checkbox" data-t120-supprimer> Supprimer aussi les données de Fonoster '
            '(définitif)</label><p class="p5621-links">%s<button type="button" class="ax-btn ghost" data-t120-installer="annuler">Annuler</button></p>'
            '<pre class="t120-journal" id="t120-journal" aria-live="polite"></pre></div>') % (titre, tableau, html)
