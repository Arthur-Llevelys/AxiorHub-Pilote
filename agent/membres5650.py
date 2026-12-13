"""5.6.50 : membres du cabinet, droits réglables compte par compte et dossiers réservés.

- **Annuaire** : les comptes de la version serveur (page de connexion 5.6.48), de la distribution autonome et les membres déjà vus
  (application Nextcloud, ExApp) ; nom et rôle affichés dans la messagerie interne.
- **Droits par compte** : sur la base du rôle (administrateur, avocat, assistant(e)), l'administrateur accorde ou retire six droits
  à un compte avocat ou assistant(e) : envoyer des courriels, déposer des brouillons, valider les décisions et productions, gérer
  l'agenda, facturation et temps, réglages du cabinet. Un administrateur garde tous ses droits ; la gestion des comptes et des droits
  reste réservée aux administrateurs, quel que soit le réglage.
- **Droits par action** (5.6.88) : exporter, supprimer, valider un modèle, transmettre une facture, gérer les comptes, voir les honoraires.
  Sans réglage propre au compte, la règle du rôle s'applique exactement comme avant la mise à jour : rien n'est retiré, rien n'est ouvert.
  Un droit retiré refuse ; un droit accordé ouvre la route de travail de l'avocat. « Gérer les comptes » ne donne jamais accès à un
  compte administrateur ni au registre des droits.
- **Dossiers réservés** (facultatif) : un dossier peut être réservé à certains comptes ; les autres comptes (hors administrateurs) ne
  le voient plus dans les listes, les recherches, l'assistant et la messagerie, et toute requête qui le désigne est refusée.
  Les travaux de l'agent (en arrière-plan, pour le cabinet) ne sont pas cloisonnés.
- Stockage : ``acces5650.json`` (dossier d'état, privé, relu à chaque changement), lisible par les trois passerelles (serveur,
  distribution autonome, ExApp) ; journal des changements dans ``audit``.
"""
from contextvars import ContextVar
from html import escape as e
import json
import os
from pathlib import Path
import re
import threading
import time
from urllib.parse import parse_qs

from .common import Stop, private_json

FILE = 'acces5650.json'
RIGHTS = (('envoyer', 'Envoyer des courriels'), ('deposer', 'Déposer des brouillons dans la messagerie'),
          ('valider', 'Valider les décisions et les productions'), ('agenda', 'Gérer l’agenda et les tâches'),
          ('facturation', 'Facturation et temps passé'), ('reglages', 'Réglages du cabinet'))
# 5.6.88 : droits fins des actions sensibles. Ils s'ajoutent aux six droits par famille, sans en changer le sens.
FINE_RIGHTS = (('exporter', 'Exporter des données (CSV, archives)'), ('supprimer', 'Supprimer définitivement'),
               ('valider_modele', 'Valider un modèle de document'), ('transmettre_facture', 'Transmettre une facture'),
               ('gerer_comptes', 'Gérer les comptes (hors administrateurs)'), ('voir_honoraires', 'Voir les honoraires, factures et temps passés'))
FINE_IDS = tuple(r for r, _ in FINE_RIGHTS)
RIGHTS = RIGHTS + FINE_RIGHTS
RIGHT_IDS = tuple(r for r, _ in RIGHTS)
ROLES = {'administrateur': 'Administrateur', 'avocat': 'Avocat', 'assistant': 'Assistant(e)'}
# Droits de chaque rôle avant tout réglage (mêmes règles que standalone_auth.allowed).
ROLE_DEFAULTS = {'administrateur': {r: True for r in RIGHT_IDS},
                 'avocat': {'envoyer': True, 'deposer': True, 'valider': True, 'agenda': True, 'facturation': True, 'reglages': False,
                            'exporter': True, 'supprimer': True, 'valider_modele': True, 'transmettre_facture': True, 'gerer_comptes': False,
                            'voir_honoraires': True},
                 'assistant': {'envoyer': False, 'deposer': False, 'valider': False, 'agenda': True, 'facturation': False, 'reglages': False,
                               'exporter': True, 'supprimer': False, 'valider_modele': False, 'transmettre_facture': False, 'gerer_comptes': False,
                               'voir_honoraires': True}}
SEND_API = frozenset({'send/prepare', 'send/confirm', 'send/matter', 'm5628/envoyer', 'm5628/envoyer/confirmer'})
DEPOSIT_API = frozenset({'m5628/brouillon', 'm5625/boite/repondre'})
DEPOSIT_ACTIONS = frozenset({'deposit_draft', 'prepare_reply', 'prepare_draft'})
VALIDATE_API = frozenset({'fact/validate', 'fact/reject', 'deadline/confirm', 'deadline/correct', 'deadline/close', 'deadline/agenda', 'm500/limitation/confirm',
                          'm500/limitation/correct', 'm500/limitation/close', 'm500/conflicts/decide', 'm5634/decision/annuler',
                          'm568/profils/approve', 'm568/profils/revoke', 'm568/mission5614/control', 'm568/mission5614/decide',
                          'm568/decision/defer', 'm568/automatismes/pause',
                          'm5644/dossier/corriger', 'm5644/dossier/annuler-correction'}   # 5.6.51 (audit B02)
                         | {'m5651/' + r for r in ('information', 'information/ajouter', 'partie', 'partie/ajouter', 'partie/fusion', 'partie/separer',
                                                    'partie/annuler-fusion', 'procedure', 'decision-cabinet', 'decision-cabinet/retirer', 'file/decider',
                                                    'file/lot', 'relecture/decider', 'relecture/appliquer', 'preparation', 'regle')})
VALIDATE_ACTIONS = frozenset({'approve_cabinet_confirmation_batch', 'approve_cabinet_template', 'approve_project', 'approve_work_plan',
                              'validate_act', 'validate_fact', 'validate_matrix_row', 'validate_memory', 'validate_strategy',
                              'reject_document_project', 'reject_group', 'reject_hearing', 'reject_word_project', 'reject_work_plan',
                              'confirm_matter', 'review_cabinet_decision', 'resolve_conflict', 'trust_document410'})
AGENDA_PREFIXES = ('m5625/agenda/', 'm5634/agenda/', 'm530/event/', 'm568/calendars/', 'm5689/agenda/')   # 5.6.97 : grille et éditeur compact
AGENDA_ACTIONS = frozenset({'create_agenda_event', 'edit_agenda_event', 'cancel_agenda_event', 'edit_personal_event', 'sync_caldav_tasks',
                            'confirm_event'})
BILLING_PREFIXES = ('m500/invoice/', 'm500/time/', 'm568/ninja/')
BILLING_ACTIONS = frozenset({'link_invoice_client', 'billing_review35', 'record_provision'})
# Gestion des comptes et des droits : jamais accordée par un réglage (pas d'élévation de privilège).
ACCOUNT_ROUTES = ('m5688cloud/', 'm5636/comptes/', 'm5636/compte/', 'm5650/droits', 'm5650/reserve', 'm5650/restaurer', 'm5688s/admin/', 'm5688s/journal')
MATTER_KEYS = ('matter', 'matter_id', 'dossier', 'mid')
MATTER_ID_PATHS = ('/dossier', '/fiche', '/chronologie', '/pieces')

_viewer = ContextVar('axiorhub_viewer5650', default=None)
_viewer_role = ContextVar('axiorhub_viewer_role5689', default='')
_author = ContextVar('axiorhub_auteur5688', default='')          # 5.6.88 : auteur du journal d'audit pour la requête en cours
_ai_denied = ContextVar('axiorhub_vue_ia5688', default=frozenset())   # 5.6.88 : ce que la personne ne peut pas ouvrir, donc l'assistant non plus
_lock = threading.Lock()
_seen = {}


# ------------------------------------------------------------------------------------------------ stockage
# 5.6.51 (audit B05) : une installation jamais configurée n'a aucune restriction ; un registre DÉJÀ ACTIF devenu absent, illisible ou
# invalide n'est jamais lu comme « aucune restriction » : la copie de même version est utilisée si elle existe, sinon le contrôle
# refuse (Stop « controle_acces_indisponible ») et seul l'administrateur garde l'accès (diagnostic et restauration).
MIRROR = 'acces5650.copie.json'
MARKER = 'acces5650.actif'
LOCK = 'acces5650.verrou'


def _path(state_dir):
    return Path(str(state_dir)) / FILE


def _strict(raw):
    """Contrôle complet du schéma : objets attendus, listes de chaînes, vrais booléens (jamais bool("false"))."""
    if not isinstance(raw, dict):
        raise ValueError('objet')
    version = raw.get('version', 0)
    if not isinstance(version, int) or isinstance(version, bool) or version < 0:
        raise ValueError('version')
    droits, reserves = raw.get('droits', {}), raw.get('reserves', {})
    if not isinstance(droits, dict) or not isinstance(reserves, dict):
        raise ValueError('rubriques')
    out_d = {}
    for owner, rights in droits.items():
        if not isinstance(owner, str) or not isinstance(rights, dict):
            raise ValueError('droits')
        for right, value in rights.items():
            if right not in RIGHT_IDS or not isinstance(value, bool):
                raise ValueError('droit')
        out_d[owner] = dict(rights)
    out_r = {}
    for matter, owners in reserves.items():
        if not isinstance(matter, str) or not isinstance(owners, list) or not all(isinstance(o, str) for o in owners):
            raise ValueError('reserves')
        if owners:
            out_r[matter] = sorted(set(owners))
    # 5.6.120 (lot AB) : comptes désignés comme confrères de suppléance (``situation56120``) : cloisonnés à leurs délégations actives
    confreres = raw.get('confreres', [])
    if not isinstance(confreres, list) or not all(isinstance(o, str) and o.strip() for o in confreres):
        raise ValueError('confreres')
    return {'version': version, 'droits': out_d, 'reserves': out_r, 'confreres': sorted(set(confreres))}


def _read(path):
    return _strict(json.loads(path.read_text(encoding='utf-8')))


def _marker(state_dir):
    try:
        return int((Path(str(state_dir)) / MARKER).read_text(encoding='ascii').strip() or '0')
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        return -1   # indicateur illisible : registre réputé actif, version inconnue


def load(state_dir):
    """{'version', 'droits': {compte: {droit: bool}}, 'reserves': {dossier: [comptes]}} — relu à chaque appel (petit fichier)."""
    path = _path(state_dir)
    active = _marker(state_dir)
    try:
        record = _read(path)
        if active is None:   # registre de la 5.6.50 (sans indicateur) : désormais réputé actif
            try:
                (Path(str(state_dir)) / MARKER).write_text(str(record['version']), encoding='ascii')
            except OSError:
                pass
        return record
    except FileNotFoundError:
        if active is None:
            return {'version': 0, 'droits': {}, 'reserves': {}, 'confreres': []}   # jamais configuré
    except (OSError, ValueError, UnicodeError):
        if active is None and not (Path(str(state_dir)) / MIRROR).exists():
            raise Stop('controle_acces_indisponible') from None   # fichier présent mais illisible : jamais « aucune restriction »
    try:   # registre actif : copie de MÊME version seulement (une copie plus ancienne pourrait rouvrir un accès révoqué)
        mirror = _read(Path(str(state_dir)) / MIRROR)
        if active is not None and active >= 0 and mirror['version'] == active:
            return mirror
    except (OSError, ValueError, UnicodeError):
        pass
    raise Stop('controle_acces_indisponible')


def diagnose(state_dir):
    """Pour l'administrateur : état du registre, de sa copie et de l'indicateur."""
    out = {'indicateur': _marker(state_dir)}
    for label, name in (('registre', FILE), ('copie', MIRROR)):
        target = Path(str(state_dir)) / name
        try:
            out[label] = {'etat': 'valide', 'version': _read(target)['version']}
        except FileNotFoundError:
            out[label] = {'etat': 'absent'}
        except (OSError, ValueError, UnicodeError) as ex:
            out[label] = {'etat': 'invalide', 'cause': type(ex).__name__}
    return out


class _Locked:
    """Verrou entre processus (fichier exclusif) autour du cycle lecture–modification–écriture."""

    def __init__(self, state_dir):
        self.path = Path(str(state_dir)) / LOCK

    def __enter__(self):
        deadline = time.time() + 5
        while True:
            try:
                fd = os.open(str(self.path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                os.close(fd)
                return self
            except FileExistsError:
                try:
                    if time.time() - self.path.stat().st_mtime > 30:   # verrou abandonné par un processus arrêté
                        self.path.unlink()
                        continue
                except OSError:
                    pass
                if time.time() > deadline:
                    raise Stop('registre_acces_occupe') from None
                time.sleep(0.05)

    def __exit__(self, *exc):
        try:
            self.path.unlink()
        except OSError:
            pass


def _update(state_dir, change):
    """Modification transactionnelle : lecture stricte, version + 1, registre puis copie puis indicateur."""
    with _Locked(state_dir):
        current = load(state_dir)
        data = change({'droits': dict(current['droits']), 'reserves': dict(current['reserves']), 'confreres': list(current.get('confreres') or [])})
        record = _strict({'version': current['version'] + 1, 'droits': data['droits'], 'reserves': data['reserves'],
                          'confreres': data.get('confreres', current.get('confreres') or [])})
        private_json(_path(state_dir), record)
        private_json(Path(str(state_dir)) / MIRROR, record)
        marker = Path(str(state_dir)) / MARKER
        marker.write_text(str(record['version']), encoding='ascii')
        try:
            marker.chmod(0o600)
        except OSError:
            pass
        return record


def restore(state_dir, choice):
    """Administrateur : « copie » (dernière copie valide, quelle que soit sa version) ou « vide » (aucune restriction)."""
    with _Locked(state_dir):
        if choice == 'copie':
            record = _read(Path(str(state_dir)) / MIRROR)
        elif choice == 'vide':   # 5.6.120 (lot AB) : « aucune restriction » ne rouvre jamais tout à un confrère désigné (désignation gardée si lisible)
            try:
                garde = _read(Path(str(state_dir)) / MIRROR).get('confreres') or []
            except (OSError, ValueError, UnicodeError):
                garde = []
            record = {'version': 0, 'droits': {}, 'reserves': {}, 'confreres': garde}
        else:
            raise Stop('restauration_invalide')
        version = max(record['version'], (_marker(state_dir) or 0)) + 1
        record = {**record, 'version': version}
        private_json(_path(state_dir), record)
        private_json(Path(str(state_dir)) / MIRROR, record)
        (Path(str(state_dir)) / MARKER).write_text(str(version), encoding='ascii')
        return record


def effective_rights(state_dir, owner, role):
    base = dict(ROLE_DEFAULTS.get(role, ROLE_DEFAULTS['assistant']))
    if role == 'administrateur':
        return base
    record = load(state_dir)
    if str(owner) in (record.get('confreres') or ()):   # 5.6.120 (lot AB) : confrère désigné — droits de ses délégations actives seulement
        from .situation56120 import droits_confrere
        return droits_confrere(state_dir, owner, role)
    base.update(record['droits'].get(str(owner), {}))
    return base


def is_confrere(state_dir, owner):
    """5.6.120 (lot AB) : compte désigné comme confrère de suppléance (registre relu à chaque appel ; illisible : Stop)."""
    return bool(state_dir) and str(owner or '') in (load(state_dir).get('confreres') or ())


def set_confrere(state_dir, owner, present):
    """5.6.120 (lot AB) : inscrit ou retire un compte de la rubrique « confrères » (même transaction et même copie que les droits)."""
    owner = str(owner or '').strip()
    if not owner:
        raise Stop('droits_compte_invalide')

    def change(data):
        actuels = set(data.get('confreres') or [])
        if present:
            actuels.add(owner)
        else:
            actuels.discard(owner)
        data['confreres'] = sorted(actuels)
        return data
    _update(state_dir, change)
    return present


def set_rights(state_dir, actor, owner, role, values):
    if role not in ('avocat', 'assistant'):
        raise Stop('droits_administrateur_non_modifiables')
    if not owner or owner == actor:
        raise Stop('droits_compte_invalide')
    if any(not isinstance(values[r], bool) for r in RIGHT_IDS if r in values):
        raise Stop('droit_invalide')
    defaults = ROLE_DEFAULTS[role]
    overrides = {r: values[r] for r in RIGHT_IDS if r in values and values[r] != defaults[r]}

    def change(data):
        if overrides:
            data['droits'][owner] = overrides
        else:
            data['droits'].pop(owner, None)
        return data
    _update(state_dir, change)
    return effective_rights(state_dir, owner, role)


def set_reserve(state_dir, matter, owners):
    owners = sorted({str(o).strip() for o in owners or [] if str(o).strip()})[:200]

    def change(data):
        if owners:
            data['reserves'][str(matter)] = owners
        else:
            data['reserves'].pop(str(matter), None)
        return data
    _update(state_dir, change)
    from .cache_extraction5689 import sur_droits   # 5.6.89 : une révocation invalide les extractions de ce dossier
    sur_droits(state_dir, matter)
    return owners


# ------------------------------------------------------------------------------------------------ droits
def category(method, path, action=''):
    """Droit concerné par une requête (None : aucun droit réglable n'est en jeu)."""
    from .standalone_auth import ADMIN_ACTIONS, ADMIN_API, ADMIN_PATHS, normalize
    path = normalize(path) or ''
    path = path.rstrip('/') or '/'
    api = path[len('/api440/'):] if path.startswith('/api440/') else ''
    if api.startswith(ACCOUNT_ROUTES):
        return 'comptes'
    if (path not in ('/parametres/assistant', '/parametres/proactivite', '/parametres/agents', '/parametres/agendas') and
            (any(path == p or path.startswith(p + '/') for p in ADMIN_PATHS) or path in ('/installation', '/comptes'))):
        return 'reglages'
    if api == 'm5689/budget/mission':
        return None
    if api.startswith(ADMIN_API) or action in ADMIN_ACTIONS:
        return 'reglages'
    if api.startswith('m5653/') and method not in ('GET', 'HEAD'):   # 5.6.53 : facturation et honoraires
        route5653 = api[len('m5653/'):].split('?', 1)[0]
        if route5653 in ('cabinet/enregistrer', 'honoraires/reglages', 'logo/importer', 'bibliotheque/importer', 'taxes/inscrire', 'fideicommis/compte'):   # 5.6.120 (lot QC)
            return 'reglages'
        if route5653 not in ('estimation/calculer', 'epingler'):
            return 'facturation'
    if api.startswith(('m5689/dossiers/', 'm5689/assertions/', 'm5689/missions', 'm5689/playbooks', 'm5689/accords')) and method not in ('GET', 'HEAD'):   # 5.6.89 : valider un élément, publier un playbook, enregistrer un accord
        from .dossier_web5689 import droit_requis
        droit = droit_requis(api[len('m5689/'):])
        return droit if droit in ('valider', 'valider_modele') else None
    if api.startswith(('m5689/benchmarks', 'm5689/fonctions')) and method not in ('GET', 'HEAD'):   # 5.6.89 : banc d'essai = réglage du cabinet ; avis de relecteur = valider
        from .qualif_web5689 import droit_requis
        return droit_requis(api[len('m5689/'):], method)
    if api.startswith('m5689/cabinet/') and method not in ('GET', 'HEAD'):   # 5.6.89 : profil et assistant du cabinet = réglage ; la démonstration fictive n'engage rien
        return None if api.startswith('m5689/cabinet/demonstration') else 'reglages'
    if api.startswith('m5689/contentieux/') and method not in ('GET', 'HEAD'):   # 5.6.89 : valider une prétention, une date, une règle ou autoriser un paquet = valider
        from .contentieux_web5689 import VALIDATIONS
        if api.split('?', 1)[0][len('m5689/'):] in VALIDATIONS:
            return 'valider'
    if api.startswith(('m5689/demandes/', 'm5689/portefeuille/')) and method not in ('GET', 'HEAD'):   # 5.6.97 (lot documents-mission) : décider, ouvrir le dossier = valider
        from .mission_web5697 import droit_requis as _droit5697m
        cat5697m = _droit5697m(api[len('m5689/'):])
        if cat5697m:
            return cat5697m
    if api.startswith('m5689/gestion/') and method not in ('GET', 'HEAD'):   # 5.6.97 (lot gestion) : droit déclaré par route
        from .gestion_web5697 import droit_requis as _droit5697
        cat5697 = _droit5697(api[len('m5689/'):])
        if cat5697:
            return cat5697
    if api.startswith(('m5673/sites', 'm5673/ressources', 'm5673/origines')) and method not in ('GET', 'HEAD'):   # 5.6.73 / 5.6.118 (lot C) : réglages du cabinet
        return 'reglages'
    if api.startswith('m5671/reponse/'):   # 5.6.71 : déposer ou écarter une réponse préparée = dépôt de brouillons
        return 'deposer'
    if api.startswith('m5671/reglage/') and method not in ('GET', 'HEAD'):
        return 'reglages'
    if api.startswith('m5670/courriels/'):   # 5.6.70 : « Traiter avec l'IA » = dépôt de brouillons (comme « Répondre avec l'IA »)
        return 'deposer'
    if api.startswith('m56121/redaction/demarrer'):   # 5.6.121 (lot RD) : « Rédiger la réponse » en direct = même droit que « Répondre avec l'IA »
        return 'deposer'
    if api.startswith('m5689/courriels/preparer'):   # 5.6.96 : « Préparer une réponse » de la vue assistée = même droit que « Répondre avec l'IA »
        return 'deposer'
    if api.startswith('m5689/gmail/') and method not in ('GET', 'HEAD'):   # 5.6.97 (lot gmail) : déposer, envoyer (clic explicite), option du cabinet
        from .gmail_web5697 import droit_requis as _droit5697
        droit5697 = _droit5697(api[len('m5689/'):])
        if droit5697:
            return droit5697
    if api.startswith('m5670/efacture/'):   # 5.6.70 : facturation électronique
        return 'facturation'
    if api.startswith(('m5670/visio/reglage', 'm5670/visio/tester', 'm5670/securite/')) and method not in ('GET', 'HEAD'):
        return 'reglages'
    if api.startswith('m5689/horaires') and method not in ('GET', 'HEAD'):   # 5.6.89 : horaires de l'IA et dérogation = réglage du cabinet
        return 'reglages'
    if api.startswith('m5689/charge') and method not in ('GET', 'HEAD'):   # 5.6.93 : fréquence de surveillance des documents = réglage du cabinet
        return 'reglages'
    if api.startswith(('m5689/agenda/reglages/talk', 'm5689/agenda/reglages/google')) and method not in ('GET', 'HEAD'):   # 5.6.97 : intégrations de l'agenda = réglage du cabinet
        return 'reglages'
    if api.startswith('m5668/budget/') and method not in ('GET', 'HEAD'):   # 5.6.68 : plafond de l'IA = réglage du cabinet
        return 'reglages'
    if api.startswith('m5668/proactivite/') and method not in ('GET', 'HEAD'):   # 5.6.68 : comme Écarter une mission
        return None
    if api.startswith('m5667/corrections/'):   # 5.6.67 : correction récurrente → règle (comme les règles « toujours faire comme ça »)
        return None
    if api.startswith('m5667/') and method not in ('GET', 'HEAD'):   # 5.6.67 : modèles et banc d'essai = réglage du cabinet
        return 'reglages'
    if api.startswith('m56108/ia-locale/') and method not in ('GET', 'HEAD'):   # 5.6.108 (lot L) : configurer l'IA locale = réglage du cabinet
        return 'reglages'
    if api.startswith('m5662/') and method not in ('GET', 'HEAD'):   # 5.6.62 : connexion ChatGPT = réglage du cabinet
        return 'reglages'
    if api.startswith('m5661/file/'):   # 5.6.61 : Relancer / Écarter un travail de l'agent (comme m567/mission/control)
        return None
    if api.startswith('m5661/') and method not in ('GET', 'HEAD'):   # 5.6.61 : mise à jour = réglage du cabinet
        return 'reglages'
    if api.startswith('m5659/') and method not in ('GET', 'HEAD'):   # 5.6.59 : droit déclaré par route
        from .web5659 import CATEGORIES as _cat5659
        cat5659 = _cat5659.get(api[len('m5659/'):].split('?', 1)[0])
        if cat5659:
            return cat5659
    if api.startswith('m5657/') and method not in ('GET', 'HEAD'):   # 5.6.57 : droit déclaré par route
        from .web5657 import CATEGORIES as _cat5657
        cat5657 = _cat5657.get(api[len('m5657/'):].split('?', 1)[0])
        if cat5657:
            return cat5657
    if api.startswith('m5652/'):                             # 5.6.53 (F08) : capacité métier déclarée par route
        cat5652 = M5652_CATEGORIES.get(api[len('m5652/'):].split('?', 1)[0])
        if cat5652:
            return cat5652
    if method in ('GET', 'HEAD'):
        return None
    if api in SEND_API:
        return 'envoyer'
    if api.startswith('m56106/envoi/'):   # 5.6.106 (lot E) : effets sur la file d'envoi = droit « envoyer » ; délai d'annulation = réglage personnel
        from .envoi56106 import droit_requis as _droit56106e
        return _droit56106e(api, method)
    if api.startswith('m56106/lecteur/'):   # 5.6.106 (lot V) : courriel → tâche ou événement = droit « agenda » ; affichage, résumé, note : aucun droit réglable
        from .lecteur56106 import droit_requis as _droit56106v
        return _droit56106v(api)
    if api in DEPOSIT_API or action in DEPOSIT_ACTIONS:
        return 'deposer'
    if api in VALIDATE_API or action in VALIDATE_ACTIONS:
        return 'valider'
    if api.startswith(AGENDA_PREFIXES) or action in AGENDA_ACTIONS:
        return 'agenda'
    if (api.startswith(BILLING_PREFIXES) and api != 'm500/time/bareme') or action in BILLING_ACTIONS:
        return 'facturation'
    return None


M5652_CATEGORIES = {'connexion/enregistrer': 'reglages', 'connexion/secret': 'reglages', 'connexion/effacer-secret': 'reglages',
                    'connexion/deconnecter': 'reglages', 'connexion/capacites': 'reglages', 'connexion/oauth/debut': 'reglages',
                    'file/decider': 'valider', 'operation/valider': 'operation', 'operation/reprendre': 'operation'}


# 5.6.88 : droits fins. Reconnus par la forme de la route : une nouvelle exportation ou suppression est couverte sans autre écriture.
EXPORT_ROUTE = re.compile(r'(^|/)(export|csv)$')
DELETE_ROUTE = re.compile(r'(^|/)(supprimer|delete)$')
LIVRABLE_EXPORT = re.compile(r'^m5689/livrables/[^/]+/(telecharger|exporter)$')   # 5.6.89 : sortie d'un document vers le poste ou une autre destination
TEMPLATE_ACTIONS = frozenset({'approve_cabinet_template'})
TEMPLATE_API = frozenset({'m5684/modele/etat'})
INVOICE_SEND_API = frozenset({'m5653/document/transmettre'})
FEES_API = ('m5653/', 'm500/time/', 'm500/invoice/', 'm500/report/', 'm568/ninja/', 'm5670/efacture/', 'm5636/relances', 'm5689/gestion/honoraires')   # 5.6.97 : indicateurs d'honoraires
FEES_PAGES = ('/facturation', '/honoraires', '/relances', '/pilotage-mensuel', '/contribution')
FEES_V1 = ('/api/v1/invoice-ninja/', '/api/v1/cabinet/provisions', '/api/v1/autonomy/billing', '/api/v1/assistance/billing')
WIDENING = ('supprimer', 'valider_modele', 'transmettre_facture')
DELEGATED_ACCOUNTS = ('m5636/comptes/ajouter', 'm5636/comptes/modifier')
API_MATTER = re.compile(r'/api/v1/matters/([A-Za-z0-9_-]{1,80})(?:/|$)')


def fine_rights(method, path, action=''):
    """Droits fins en jeu dans une requête (plusieurs possibles : exporter des temps passés relève aussi des honoraires)."""
    from .standalone_auth import normalize
    path = normalize(path) or ''
    path = path.rstrip('/') or '/'
    api = path[len('/api440/'):].split('?', 1)[0] if path.startswith('/api440/') else ''
    out = []
    if api and (EXPORT_ROUTE.search(api) or LIVRABLE_EXPORT.search(api)):
        out.append('exporter')
    if (api and DELETE_ROUTE.search(api) and method not in ('GET', 'HEAD')) or str(action).startswith('delete_'):
        out.append('supprimer')
    if action in TEMPLATE_ACTIONS or (api in TEMPLATE_API and method not in ('GET', 'HEAD')):
        out.append('valider_modele')
    if api in INVOICE_SEND_API:
        out.append('transmettre_facture')
    if api.startswith(FEES_API) or path in FEES_PAGES or path.startswith(FEES_V1):
        out.append('voir_honoraires')
    return out


def can_manage_accounts(state_dir, owner, role):
    """Délégation expresse seulement : aucun rôle autre qu'administrateur ne l'a par défaut."""
    if role == 'administrateur':
        return True
    try:
        if is_confrere(state_dir, owner):   # 5.6.120 (lot AB) : jamais pour un confrère désigné
            return False
        return load(state_dir)['droits'].get(str(owner), {}).get('gerer_comptes') is True
    except Stop:
        return False


def allowed(state_dir, owner, role, method, path, action=''):
    """5.6.88 : règle par famille (``family_allowed``), puis droits fins. Sans réglage propre au compte, le résultat est celui d'avant la
    mise à jour, quelle que soit la valeur affichée par défaut : aucun droit ne se retire ni ne s'ouvre tout seul."""
    from .standalone_auth import allowed as role_allowed, normalize
    if role != 'administrateur' and owner and state_dir:   # 5.6.120 (lot AB) : confrère désigné — pages et routes de suppléance seulement
        try:
            if is_confrere(state_dir, owner):
                from .situation56120 import route_permise
                if not route_permise(state_dir, owner, method, path, action):
                    return False
        except Stop:
            return False
    base = family_allowed(state_dir, owner, role, method, path, action)
    if role == 'administrateur' or not owner or not state_dir:
        return base
    fine = fine_rights(method, path, action)
    clean = (normalize(path) or '').rstrip('/')
    delegated = clean[len('/api440/'):] in DELEGATED_ACCOUNTS if clean.startswith('/api440/') else False
    if not fine and not delegated:
        return base
    try:
        own = load(state_dir)['droits'].get(str(owner), {})
    except Stop:
        return False
    if delegated:
        return bool(base) or own.get('gerer_comptes') is True
    if any(own.get(r) is False for r in fine):
        return False
    if base:
        return True
    return any(own.get(r) is True for r in fine if r in WIDENING) and role_allowed('avocat', method, path, action)


def family_allowed(state_dir, owner, role, method, path, action=''):
    """Règle du rôle (standalone_auth.allowed), puis droit EFFECTIF du compte (5.6.51, audit B02 : un droit faux refuse, qu'il vienne
    du rôle ou d'un réglage ; un droit accordé au-delà du rôle n'ouvre qu'une route de travail connue, jamais la gestion des comptes).
    Registre des accès illisible : refus pour tout compte qui n'est pas administrateur (audit B05)."""
    from .standalone_auth import allowed as role_allowed
    base = role_allowed(role, method, path, action)
    if role == 'administrateur' or not owner or not state_dir:
        return base
    cat = category(method, path, action)
    if cat in (None, 'comptes'):
        return base
    try:
        rights = effective_rights(state_dir, owner, role)
    except Stop:
        return False
    if cat == 'operation':                                  # le service contrôle ensuite le droit précis (envoyer ou facturation)
        if not (rights.get('envoyer') or rights.get('facturation')):
            return False
        return bool(base)
    if not rights.get(cat):
        return False
    if base:
        return True
    return role_allowed('avocat', method, path, action) or (cat == 'reglages' and role_allowed('administrateur', method, path, action))


# ------------------------------------------------------------------------------------------------ dossiers réservés
def hidden_for(state_dir, owner, role):
    if role == 'administrateur' or not state_dir:
        return frozenset()
    record = load(state_dir)
    reserves = record['reserves']
    hidden = frozenset(m for m, owners in reserves.items() if str(owner) not in owners)
    if str(owner) in (record.get('confreres') or ()):   # 5.6.120 (lot AB) : tout est masqué sauf les dossiers des délégations actives (relu à chaque appel)
        from .situation56120 import masques_confrere
        hidden = hidden | masques_confrere(state_dir, str(owner))
    # 5.6.120 (lot QB, cahier Québec § 10, Code de déontologie des avocats art. 75) : cloisonnement d'un compte pour un dossier ; registre
    # illisible : ``Stop('controle_acces_indisponible')`` (jamais « aucune restriction »)
    from .mandat_qc56120 import exclus_pour
    return hidden | exclus_pour(state_dir, owner)


def viewer_hidden():
    """Dossiers masqués pour l'utilisateur de la requête en cours (ensemble vide hors requête : travaux de l'agent)."""
    value = _viewer.get()
    return value if value else frozenset()


def set_viewer(hidden):
    _viewer.set(frozenset(hidden) if hidden else None)


def clear():
    _viewer.set(None)
    _author.set('')
    _viewer_role.set('')
    _ai_denied.set(frozenset())
    from .juridiction56120 import effacer   # 5.6.120 (lot QA) : aucun fuseau hérité de la requête précédente de ce fil
    effacer()


def new_job():
    _author.set('')
    _ai_denied.set(frozenset())


def current_author():
    return _author.get()


def viewer_role():
    """5.6.89 : rôle de la requête, pour décider d'afficher un bouton. Le service refait son contrôle. Sans requête : installation à authentification serveur."""
    return _viewer_role.get() or 'administrateur'


def set_viewer_role(role):
    _viewer_role.set(str(role or ''))


def set_author(owner):
    _author.set(str(owner or ''))


def ai_denied():
    return _ai_denied.get()


def set_ai_denied(categories):
    _ai_denied.set(frozenset(categories or ()))


def ai_limits(state_dir, owner, role):
    """Catégories que les droits de cette personne lui ferment : l'assistant n'ouvre jamais ce qu'elle ne peut pas ouvrir."""
    if role == 'administrateur' or not state_dir:
        return frozenset()
    return frozenset() if effective_rights(state_dir, owner, role).get('voir_honoraires') else frozenset(('factures', 'temps'))


INDIRECT_KEYS = ('lien', 'link_id', 'request', 'mission', 'mission_id', 'project', 'task', 'job', 'job_id')
PATH_KEYS = ('path', 'chemin', 'fichier', 'document', 'source_path')
INDIRECT_SQL = {
    'lien': ("SELECT matter_id FROM mail_archive_links WHERE id=?",),
    'link_id': ("SELECT matter_id FROM mail_archive_links WHERE id=?",),
    'request': ("SELECT matter FROM docreq520 WHERE id=?",),
    'mission': ("SELECT matter FROM missions_v567 WHERE id=?", "SELECT matter FROM missions5614 WHERE id=?"),
    'mission_id': ("SELECT matter FROM missions_v567 WHERE id=?", "SELECT matter FROM missions5614 WHERE id=?"),
    'project': ("SELECT matter FROM document_projects_v220 WHERE id=?",),
    'task': ("SELECT matter FROM work_tasks_v211 WHERE id=?",),
}
# 5.6.52 (audit 5.6.51, F01) : objets désignés par un identifiant propre à une route ; leur dossier réel est lu sur le serveur, jamais
# déduit du dossier déclaré par le navigateur. Une règle de style (sans dossier) relève du contrôle de propriétaire du service.
ROUTE_OBJECTS = {
    'm5651/regle': (('id', 'SELECT matter FROM d51_learned WHERE id=?'),),
    'm5651/information': (('id', 'SELECT matter FROM d51_assertions WHERE id=?'), ('avec', 'SELECT matter FROM d51_assertions WHERE id=?')),
    'm5651/partie': (('id', 'SELECT matter FROM d51_parties WHERE id=?'),),
    'm5651/partie/fusion': (('a', 'SELECT matter FROM d51_parties WHERE id=?'), ('b', 'SELECT matter FROM d51_parties WHERE id=?')),
    'm5651/partie/separer': (('a', 'SELECT matter FROM d51_parties WHERE id=?'), ('b', 'SELECT matter FROM d51_parties WHERE id=?')),
    'm5651/partie/annuler-fusion': (('decision', 'SELECT matter FROM d51_party_decisions WHERE id=?'),),
    'm5651/procedure': (('id', 'SELECT matter FROM d51_procedures WHERE id=?'),),
    'm5651/decision-cabinet': (('remplace', 'SELECT matter FROM d51_cabinet_decisions WHERE id=?'),),
    'm5651/decision-cabinet/retirer': (('id', 'SELECT matter FROM d51_cabinet_decisions WHERE id=?'),),
    'm5651/lacune': (('id', 'SELECT matter FROM d51_gaps WHERE id=?'),),
    'm5651/relecture/decider': (('id', 'SELECT matter FROM d51_proposals WHERE id=?'),),
    'm5651/relecture/appliquer': (('session', 'SELECT matter FROM d51_review_sessions WHERE id=?'),),
    'm5651/file/decider': (('key', 'SELECT matter FROM d51_queue WHERE key=?'),),
    **{'m5652/routine/' + r: (('id', 'SELECT matter_scope FROM routines5652 WHERE id=?'),)
       for r in ('modifier', 'activer', 'dupliquer', 'supprimer', 'lancer', 'historique')},
    'm5652/outil/appeler': (('operation', 'SELECT matter FROM connexion_ops5652 WHERE id=?'),),
    # 5.6.65 (audit 5.6.64, R12) : une ressource de savoir-faire tirée d'un dossier réservé, désignée par son identifiant
    **{'m5659/savoir/' + r: (('resource', "SELECT origin_matter FROM s59_versions WHERE resource=? AND origin_matter<>'' ORDER BY version DESC LIMIT 1"),)
       for r in ('proposer', 'decider', 'retirer')},
    'm5652/operation/valider': (('id', 'SELECT matter FROM connexion_ops5652 WHERE id=?'),),
    'm5652/operation/annuler': (('id', 'SELECT matter FROM connexion_ops5652 WHERE id=?'),),
    # 5.6.121 (audit 5.6.120, B120-01) : un rendez-vous modifié ou annulé par son identifiant est rattaché à son dossier réel
    'm5634/agenda/modifier': (('id', 'SELECT matter FROM agenda5634 WHERE id=?'),),
    'm5634/agenda/annuler': (('id', 'SELECT matter FROM agenda5634 WHERE id=?'),),
}


def route_objects(state_dir, path, args):
    """Dossiers réels des objets désignés par identifiant dans une route connue (lecture seule ; objet inconnu : rien)."""
    api = str(path or '').split('/api440/', 1)[-1].split('?', 1)[0].rstrip('/') if '/api440/' in str(path or '') else ''
    specs = ROUTE_OBJECTS.get(api)
    if not specs:
        return set()
    import sqlite3
    found = set()
    try:
        db = sqlite3.connect('file:%s?mode=ro' % (Path(str(state_dir)) / 'desk.sqlite3').as_posix(), uri=True, timeout=2)
    except sqlite3.Error:
        return found
    try:
        for key, sql in specs:
            value = str(args.get(key) or '')
            if not value:
                continue
            try:
                row = db.execute(sql, (value,)).fetchone()
            except sqlite3.Error:
                continue
            if row and row[0]:
                for m in str(row[0]).split(','):
                    if m.strip():
                        found.add(m.strip())
    finally:
        db.close()
    return found


def _cles_objets(path):
    api = str(path or '').split('/api440/', 1)[-1].split('?', 1)[0].rstrip('/') if '/api440/' in str(path or '') else ''
    return tuple(k for k, _sql in ROUTE_OBJECTS.get(api, ()))


def _api_de(path):
    return str(path or '').split('/api440/', 1)[-1].split('?', 1)[0].rstrip('/') if '/api440/' in str(path or '') else ''


def _cles_depot(path):
    """5.6.121 (B120-01) : clé du courriel désigné par un dépôt (``/action`` : ``key`` ; brouillon de la messagerie : ``mail_key`` ou ``key``)."""
    if str(path or '').split('?', 1)[0].rstrip('/') == '/action':
        return ('key',)
    return ('mail_key', 'key') if _api_de(path) in DEPOSIT_API else ()


def _dossiers_du_depot(state_dir, path, action, pairs):
    """5.6.121 (B120-01) : dossiers réels du courriel désigné par un dépôt (``/action`` de ``DEPOSIT_ACTIONS`` ou brouillon de la messagerie),
    lus sur le serveur ; ``None`` si le registre est illisible (refus)."""
    from .situation56120 import dossiers_du_courriel
    chemin = str(path or '').split('?', 1)[0].rstrip('/')
    if chemin == '/action' and action not in DEPOSIT_ACTIONS:
        return set()
    out = set()
    for cle in dict.fromkeys(v for k, v in pairs if k in _cles_depot(path)):
        trouves = dossiers_du_courriel(state_dir, cle)
        if trouves is None:
            return None
        out |= trouves
    return out


def _objets_designes(state_dir, path, args, pairs):
    """Dossiers réels des objets désignés par la route, que leur identifiant soit dans l'adresse ou dans le corps (chaque valeur résolue)."""
    found = route_objects(state_dir, path, args)
    cles = set(_cles_objets(path))
    for key, value in dict.fromkeys((k, v) for k, v in pairs if k in cles):
        found |= route_objects(state_dir, path, {key: value})
    return found


def _request_values(env, path, args):
    """(clé, valeur) de la requête : dossier désigné directement, objets indirects et chemins (requête et corps JSON ou formulaire)."""
    # 5.6.121 (audit 5.6.120, B120-01) : les identifiants propres à la route (``ROUTE_OBJECTS``) et l'action d'un formulaire sont lus aussi
    # dans le corps, pas seulement dans l'adresse : l'objet désigné est rattaché à son dossier réel avant la décision.
    keys = tuple(dict.fromkeys(MATTER_KEYS + INDIRECT_KEYS + PATH_KEYS + _cles_objets(path) + ('action',) + _cles_depot(path)))
    pairs = [(k, str(args.get(k) or '')) for k in keys]
    if path.rstrip('/') in MATTER_ID_PATHS:
        pairs.append(('matter', str(args.get('id') or '')))
    if 'mission' in path:
        pairs.append(('mission', str(args.get('id') or '')))
    method = env.get('REQUEST_METHOD', 'GET')
    if method in ('POST', 'PUT', 'PATCH'):
        ctype = str(env.get('CONTENT_TYPE') or '').split(';')[0].strip()
        try:
            length = int(env.get('CONTENT_LENGTH') or 0)
        except ValueError:
            length = 0
        if ctype in ('application/json', 'application/x-www-form-urlencoded') and 0 < length <= 2_000_000:
            from io import BytesIO
            raw = env['wsgi.input'].read(length)
            env['wsgi.input'] = BytesIO(raw)
            try:
                if ctype == 'application/json':
                    data = json.loads(raw.decode('utf-8') or '{}')
                    if isinstance(data, dict):
                        pairs += [(k, str(data.get(k) or '')) for k in keys if not isinstance(data.get(k), (dict, list))]
                else:
                    form = parse_qs(raw.decode('utf-8', 'replace'), max_num_fields=400)
                    pairs += [(k, str((form.get(k) or [''])[0])) for k in keys]
            except (ValueError, UnicodeError):
                pass
    return [(k, v) for k, v in pairs if v]


def _matters_of(state_dir, pairs, matter_paths):
    """Dossiers désignés par la requête, objets indirects résolus sur le serveur (jamais d'après le navigateur)."""
    from .common import clean_path, under
    found = {v for k, v in pairs if k in MATTER_KEYS}
    lookups = [(k, v) for k, v in pairs if k in INDIRECT_KEYS]
    if lookups:
        import sqlite3
        db = sqlite3.connect('file:%s?mode=ro' % (Path(str(state_dir)) / 'desk.sqlite3').as_posix(), uri=True, timeout=2)
        try:
            for key, value in lookups:
                if key in ('job', 'job_id'):
                    try:
                        row = db.execute('SELECT args FROM jobs WHERE id=?', (value,)).fetchone()
                        if row:
                            found.add(str((json.loads(row[0] or '{}') or {}).get('matter') or ''))
                    except (sqlite3.Error, ValueError):
                        pass
                    continue
                for sql in INDIRECT_SQL.get(key, ()):
                    try:
                        row = db.execute(sql, (value,)).fetchone()
                    except sqlite3.Error:
                        continue
                    if row and row[0]:
                        found.add(str(row[0]))
        finally:
            db.close()
    paths = [v for k, v in pairs if k in PATH_KEYS]
    if paths and matter_paths:
        for value in paths:
            try:
                target = clean_path(value)
            except Stop:
                continue
            for mid, root in matter_paths().items():
                if root and under(target, clean_path(root)):
                    found.add(mid)
    found.discard('')
    return found


def gate(env, state_dir, path, args, matter_paths=None):
    """Contrôle central (toutes versions) : présence du membre, dossiers masqués de la requête, refus d'une requête qui désigne un
    dossier réservé — directement ou par un objet indirect (lien d'archive, demande, mission, projet, tâche, travail, chemin).
    Renvoie None (requête autorisée) ou le code d'erreur ; registre illisible : Stop (refus, sauf administrateur)."""
    from .web567 import actor
    owner, role = actor(env)
    if str(owner).strip().lower() == 'pilote':   # 5.6.102 (lot M) : identité réservée au participant IA, jamais une session ni un membre vu
        set_viewer(frozenset())
        return 'identite_reservee'
    hidden = hidden_for(state_dir, owner, role)
    set_viewer(hidden)
    set_viewer_role(role)
    set_ai_denied(ai_limits(state_dir, owner, role))
    service = str(env.get('HTTP_AUTHORIZATION') or '').startswith('Bearer ') and not env.get('HTTP_X_AXIORHUB_USER') and not env.get('axiorhub.jeton5688')
    set_author('jeton_service' if service else owner)   # 5.6.88 : le jeton de service n'a pas d'identité : il est nommé comme tel
    _presence(state_dir, owner, role, env)
    named = API_MATTER.match(str(path or ''))   # 5.6.88 : l'API désigne un dossier dans son adresse
    confrere = role != 'administrateur' and is_confrere(state_dir, owner)
    if hidden and named and named.group(1) in hidden:
        return 'introuvable' if confrere else 'dossier_reserve'
    if hidden or confrere:
        pairs = _request_values(env, path, args)
        designes = _matters_of(state_dir, pairs, matter_paths) | _objets_designes(state_dir, path, args, pairs)
        if designes & hidden:
            return 'introuvable' if confrere else 'dossier_reserve'
        if confrere:   # 5.6.120 (lot AB) : un chemin hors des dossiers délégués est refusé ; chaque demande du confrère est consignée
            from .situation56120 import consigner_acces, operation_requise, operation_sur_dossiers
            # 5.6.121 (B120-01) : une écriture déléguée s'autorise par couple opération–dossier (droits actuels du titulaire, retraits propres
            # au confrère) ; dossier indéterminé, ou formulaire ``/action`` dont le corps n'a pas été lu ici : refus neutre, jamais servie.
            methode = env.get('REQUEST_METHOD', 'GET')
            action = next((v for k, v in reversed(pairs) if k == 'action'), '') if _corps_lu(env) else ''   # celle du corps, lue comme le contrôle des droits
            operation = operation_requise(methode, path, action)
            if operation == 'deposer':   # dépôt : dossier déclaré ET dossiers du courriel désigné (relus sur le serveur)
                du_courriel = _dossiers_du_depot(state_dir, path, action, pairs)
                if du_courriel is None:
                    return 'introuvable'
                designes |= du_courriel
                if not designes and _api_de(path) == 'm5628/brouillon':
                    # courriel désigné par son identité IMAP (compte de la boîte inconnu ici), ou corps non lu : la décision par couple
                    # (« deposer », dossier) est prise par le service au moment de l'effet (``situation56120.controler_depot``), avec refus neutre
                    operation = ''
            if operation and not operation_sur_dossiers(state_dir, owner, operation, designes):
                return 'introuvable'
            if matter_paths and _chemin_hors_dossiers(pairs, matter_paths, hidden):
                return 'introuvable'
            if not consigner_acces(state_dir, owner, env, path, args, designes):
                return 'controle_acces_indisponible'
    return None


def reponse_neutre(env, prefix, path):
    """5.6.120 (lot AB) : refus d'une route à un confrère désigné, identique à la réponse d'une route inexistante (aucune existence divulguée) :
    API → 400 « route_inconnue » ; page → 404 « Page introuvable » ; la racine (liste des courriels du cabinet) renvoie vers Aujourd'hui."""
    from .standalone_auth import normalize
    chemin = (normalize(path) or '').split('?', 1)[0].rstrip('/') or '/'
    methode = str(env.get('REQUEST_METHOD') or 'GET')
    if chemin == '/' and methode in ('GET', 'HEAD'):
        return {'status': '303 See Other', 'kind': 'text/html; charset=utf-8', 'body': '', 'headers': [('Location', (prefix or '') + '/aujourdhui')]}
    try:
        from .web import REASONS
    except Exception:   # noqa: BLE001
        REASONS = {}
    if chemin.startswith(('/api', '/live/')) or methode not in ('GET', 'HEAD'):
        from .web440 import human   # même message qu'une route inconnue de l'API
        return {'status': '400 Bad Request', 'kind': 'application/json; charset=utf-8',
                'body': json.dumps({'error': 'route_inconnue', 'message': human('route_inconnue')}, ensure_ascii=False)}
    from .erreurs_pages5639 import refused
    status, body = refused(env, 'page_absente', REASONS.get('page_absente', 'page absente'), '', prefix, '')
    return {'status': status, 'kind': 'text/html; charset=utf-8', 'body': body}


def refus_neutre(env, state_dir, owner, role, prefix, path):
    """5.6.120 (lot AB) : réponse neutre pour un confrère désigné ; None pour tout autre compte (réponse habituelle du refus)."""
    try:
        if role == 'administrateur' or not is_confrere(state_dir, owner):
            return None
    except Stop:
        return None
    return reponse_neutre(env, prefix, path)


def _corps_lu(env):
    """Vrai si le corps de la requête a été lu par ``_request_values`` (formulaire ou JSON, taille admise) : seule l'action qu'il porte compte."""
    ctype = str(env.get('CONTENT_TYPE') or '').split(';')[0].strip()
    try:
        length = int(env.get('CONTENT_LENGTH') or 0)
    except ValueError:
        return False
    return ctype in ('application/json', 'application/x-www-form-urlencoded') and 0 < length <= 2_000_000


def _chemin_hors_dossiers(pairs, matter_paths, hidden):
    """5.6.120 (lot AB) : vrai si un chemin de la requête n'est dans aucun dossier visible (un confrère n'ouvre aucun fichier hors délégation)."""
    from .common import clean_path, under
    chemins = [v for k, v in pairs if k in PATH_KEYS]
    if not chemins:
        return False
    racines = {mid: root for mid, root in matter_paths().items() if root and mid not in hidden}
    for value in chemins:
        try:
            target = clean_path(value)
        except Stop:
            return True
        if not any(under(target, clean_path(root)) for root in racines.values()):
            return True
    return False


def _presence(state_dir, owner, role, env):
    """Annuaire des membres vus (au plus une écriture toutes les 5 minutes par membre)."""
    key = (str(state_dir), owner, role)
    now = time.time()
    if _seen.get(key, 0) > now - 300:
        return
    _seen[key] = now
    user = env.get('axiorhub.user') or {}
    name = str(user.get('name') or env.get('HTTP_X_AXIORHUB_NAME') or '')[:120]
    try:
        import sqlite3
        db = sqlite3.connect(str(Path(state_dir) / 'desk.sqlite3'), timeout=0.3)
        try:
            db.execute(SCHEMA)
            db.execute('INSERT INTO membres5650(owner,name,role,first_seen,last_seen) VALUES(?,?,?,?,?) ON CONFLICT(owner) DO UPDATE SET '
                       "role=excluded.role,last_seen=excluded.last_seen,name=CASE WHEN excluded.name<>'' THEN excluded.name ELSE membres5650.name END",
                       (owner, name, role, _iso(), _iso()))
            db.commit()
        finally:
            db.close()
    except Exception:   # noqa: BLE001 — la présence est facultative (base occupée : écriture sautée)
        _seen.pop(key, None)


def _iso():
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


SCHEMA = ('CREATE TABLE IF NOT EXISTS membres5650(owner TEXT PRIMARY KEY, name TEXT NOT NULL DEFAULT \'\', role TEXT NOT NULL DEFAULT \'avocat\', '
          'first_seen TEXT NOT NULL, last_seen TEXT NOT NULL)')


# ------------------------------------------------------------------------------------------------ annuaire
def directory(desk, auth=None):
    """Membres du cabinet : {owner: {'owner', 'name', 'role', 'source'}} — comptes de la version serveur, de la distribution autonome,
    puis membres vus (Nextcloud, ExApp)."""
    out = {}
    desk.db.execute(SCHEMA)
    for r in desk.db.execute('SELECT owner,name,role FROM membres5650'):
        out[r['owner']] = {'owner': r['owner'], 'name': r['name'] or r['owner'], 'role': r['role'], 'source': 'vu'}
    auth = auth or {}
    try:
        from . import connexion5648
        if connexion5648.enabled(auth):
            out['cabinet'] = {'owner': 'cabinet', 'name': str(auth.get('username') or 'admin'), 'role': 'administrateur', 'source': 'compte'}
            db = connexion5648.connect(desk.c['state_dir'])
            try:
                for u in connexion5648.list_users(db):
                    if u['active']:
                        out[u['ident']] = {'owner': u['ident'], 'name': u['name'] or u['ident'], 'role': u['role'], 'source': 'compte'}
                    else:
                        out.pop(u['ident'], None)
            finally:
                db.close()
    except Exception:   # noqa: BLE001
        pass
    try:
        from .comptes5642 import standalone
        if standalone():
            import sqlite3
            from .missions567 import auth_root
            db = sqlite3.connect(str(auth_root() / 'users.sqlite3'), timeout=2)
            db.row_factory = sqlite3.Row
            try:
                for u in db.execute('SELECT email,name,role,active FROM users'):
                    if u['active']:
                        out[u['email']] = {'owner': u['email'], 'name': u['name'] or u['email'], 'role': u['role'], 'source': 'compte'}
                    else:
                        out.pop(u['email'], None)
            finally:
                db.close()
    except Exception:   # noqa: BLE001
        pass
    for owner in [o for o in out if str(o).strip().lower() == 'pilote']:   # 5.6.102 (lot M) : jamais un membre à droits
        out.pop(owner, None)
    return out


def label(member):
    return '%s (%s)' % (member.get('name') or member.get('owner'), ROLES.get(member.get('role'), member.get('role') or ''))


# ------------------------------------------------------------------------------------------------ page Paramètres › Droits et accès
def page_html(desk, auth, prefix, args):
    state = desk.c['state_dir']
    known = directory(desk, auth)
    members = sorted(known.values(), key=lambda m: (m['role'] != 'administrateur', (m['name'] or '').lower()))
    cards = []
    for m in members:
        head = '<h3>%s <small>%s · %s</small></h3>' % (e(m['name'] or m['owner']), e(ROLES.get(m['role'], m['role'])), e(m['owner']))
        if m['role'] == 'administrateur':
            cards.append('<article class="m50-member">%s<p class="ax-muted">Tous les droits (administrateur).</p></article>' % head)
            continue
        rights = effective_rights(state, m['owner'], m['role'])
        defaults = ROLE_DEFAULTS.get(m['role'], ROLE_DEFAULTS['assistant'])
        checks = ''.join('<label class="m50-check"><input type="checkbox" name="%s"%s> %s%s</label>' % (
            r, ' checked' if rights[r] else '', e(lbl), ' <small>(réglage propre à ce compte)</small>' if rights[r] != defaults[r] else '')
            for r, lbl in RIGHTS if r not in FINE_IDS)
        fine = ''.join('<label class="m50-check"><input type="checkbox" name="%s"%s> %s%s</label>' % (
            r, ' checked' if rights[r] else '', e(lbl), ' <small>(réglage propre à ce compte)</small>' if rights[r] != defaults[r] else '')
            for r, lbl in FINE_RIGHTS)
        checks += '<p class="m50-fine"><strong>Actions sensibles</strong></p>' + fine
        cards.append('<article class="m50-member">%s<form class="m5-form" data-api="m5650/droits" data-reload>'
                     '<input type="hidden" name="owner" value="%s"><input type="hidden" name="role" value="%s"><div class="m50-checks">%s</div>'
                     '<button class="ax-btn ghost" type="submit">Enregistrer les droits</button><p role="status" class="m5-status"></p></form></article>' % (
                         head, e(m['owner'], quote=True), e(m['role'], quote=True), checks))
    reserves = load(state)['reserves']
    from .common import load_matters, matter_display
    names = {m['id']: matter_display(m) for m in load_matters(desk.c)}
    res_rows = ''.join('<li><strong>%s</strong> — réservé à : %s · <a href="%s">Modifier</a></li>' % (
        e(names.get(mid, mid)), e(', '.join(label(known.get(o, {'owner': o})) for o in owners)),
        e(prefix + '/dossier?id=' + mid + '#acces-dossier', quote=True)) for mid, owners in sorted(reserves.items()))
    return ('<h1>Droits et accès</h1>'
            '<p class="ax-muted">Chaque compte reçoit les droits de son rôle ; vous pouvez en accorder ou en retirer compte par compte. Un administrateur '
            'garde tous ses droits ; la gestion des comptes et des droits lui reste réservée.</p>'
            '<section class="ax-card"><h2>Droits par compte</h2><div class="m50-members">%s</div>'
            '<p class="ax-muted">Un membre apparaît ici dès la création de son compte (page de connexion, distribution autonome) ou à sa première '
            'connexion (application Nextcloud).</p></section>'
            '<section class="ax-card" id="dossiers-reserves"><h2>Dossiers réservés</h2>'
            '<p class="ax-muted">Un dossier réservé n’est visible que des comptes choisis et des administrateurs : listes, recherches, assistant, '
            'messagerie. La réservation se règle dans la page du dossier (rubrique « Accès au dossier »).</p>%s</section>') % (
        ''.join(cards) or '<p>Aucun membre connu pour l’instant.</p>',
        ('<ul>%s</ul>' % res_rows) if res_rows else '<p>Aucun dossier réservé : tous les comptes voient tous les dossiers.</p>') + _confreres120(desk, auth, prefix)


def _confreres120(desk, auth, prefix):
    """5.6.120 (lot AB) : « Confrères désignés et règles de délégation » (une erreur retire la section, jamais la page)."""
    try:
        from .situation_web56120 import parametres_html
        return parametres_html(desk, auth, prefix, viewer_role(), current_author() or 'cabinet')
    except Exception:   # noqa: BLE001
        import logging
        logging.getLogger(__name__).exception('confrères désignés 5.6.120')
        return ''


def access_card(desk, auth, prefix, mid, role):
    """Page du dossier : rubrique « Accès au dossier » (administrateur)."""
    if role != 'administrateur':
        return ''
    owners = load(desk.c['state_dir'])['reserves'].get(mid, [])
    members = [m for m in directory(desk, auth).values() if m['role'] != 'administrateur']
    checks = ''.join('<label class="m50-check"><input type="checkbox" name="%s"%s> %s</label>' % (
        e('compte:' + m['owner'], quote=True), ' checked' if m['owner'] in owners else '', e(label(m)))
        for m in sorted(members, key=lambda m: (m['name'] or '').lower()))
    note88 = ''
    if (desk.c.get('nextcloud') or {}).get('stockage_cloud'):   # 5.6.88 : la réservation ne ferme pas seule l'accès chez le fournisseur
        note88 = '<p class="ax-muted">Cette réservation vaut dans AxiorHub. Chez le fournisseur du stockage, les accès restent ceux d’avant : <a href="%s">voir ce qui changerait et le répercuter</a>.</p>' % e(prefix + '/parametres?rubrique=stockage#cloisonnement', quote=True)
    return ('<section class="ax-card" id="acces-dossier"><h2>Accès au dossier</h2><p class="ax-muted">%s</p>' + note88 +
            '<form class="m5-form" data-api="m5650/reserve" data-reload><input type="hidden" name="matter" value="%s"><div class="m50-checks">%s</div>'
            '<button class="ax-btn ghost" type="submit">Enregistrer l’accès</button><p role="status" class="m5-status"></p></form></section>') % (
        e('Réservé aux comptes cochés et aux administrateurs.' if owners else 'Tous les comptes du cabinet voient ce dossier. Cochez des comptes pour le leur réserver.'),
        e(mid, quote=True), checks or '<p>Aucun compte avocat ou assistant(e) connu.</p>')


def _slug(value):
    return re.sub(r'[^A-Za-z0-9_-]', '_', str(value))[:60]
