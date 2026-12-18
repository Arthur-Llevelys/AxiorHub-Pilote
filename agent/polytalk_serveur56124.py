"""5.6.124 (lot 5) : PolyTalk (traduction en direct, AGPL-3.0) installé « par boutons » sur le serveur installé par paquet — côté
interface (Paramètres › IA et automatisations › « Traduction en direct », administrateur).

Même principe que Fonoster (``fonoster_serveur56120``) et SearXNG (``searxng_serveur56121``) : l'interface n'a aucun droit root et n'en
aura jamais ; elle dépose une demande que le lanceur root ``configure-polytalk-serveur.py`` (unités ``axiorhub-polytalk-demande.path`` et
``.service``) traite en ne retenant qu'une liste fermée d'actions (relue ici par ``importlib`` : ``valider_demande``, aucune copie) ; elle
lit l'état qu'il écrit (``etat.json``, sans secret). Trois étapes à l'écran :

1. **Préparer** : le serveur vérifie Docker, Docker Compose (2.24.4 ou plus), Ollama, l'espace disque, la mémoire, la carte graphique
   (facultative) et un port local libre ; récapitulatif (version figée, révision, empreinte SHA-256 attendue de l'archive, images de base,
   hôtes contactés, port, disque) avant toute action ;
2. **Installer** : l'empreinte montrée part avec la demande ; le lanceur télécharge l'archive figée, la contrôle, construit les conteneurs
   avec la configuration fermée de la commande d'administration (127.0.0.1 seulement, réseaux sans sortie, Ollama du serveur, audio en
   mémoire, ``save_media: false``) et écrit ``polytalk.json`` ;
3. **Configurer et tester** : modèle Ollama et port (« Appliquer »), état de ``polytalk.json``, activation de la page, « Tester PolyTalk »
   et « Tester une phrase » (``traduction56113.tester``, rien n'est gardé).

**Bientôt disponible** : tant que le lanceur n'est pas qualifié sur un vrai serveur (``QUALIFIE`` faux, raisons dans
``RESTE_A_QUALIFIER``), la section l'écrit et n'affiche AUCUN bouton ; ``demander`` refuse toute demande (``polytalk_non_qualifie``).

**Postes Windows et macOS** : rien n'est installé automatiquement ; la section dit si Docker Desktop est présent (fichier du client
``docker``, sans rien lancer) et, sinon, donne le lien d'installation officiel.

Sorties réseau : faites par le lanceur root (archive sur GitHub, images de base sur Docker Hub, bibliothèques Python, modèles de voix) ;
avant le dépôt d'une demande qui télécharge, ``sortie_permise`` applique la règle du mode local strict (refus sauf hôtes admis au registre)
puis ``data_policy5689.exiger`` ; les hôtes sont inscrits au registre des prestataires, non admis. Aucun appel réseau à l'affichage ; aucune
écriture pendant une lecture.
"""
from html import escape as e
import importlib.util
import json
import os
from pathlib import Path
import secrets

from .common import Stop

ROOT = Path(__file__).resolve().parents[1]
NOM_DOSSIER = 'polytalk-serveur'
CLE_TYPE = 'polytalk56124_installation'     # « paquet », « conteneur » ou « poste » forcé (essais)
ACTIONS_RESEAU = ('installer', 'mettre_a_jour')
PRESTATAIRES = (('github_com', 'GitHub (archive officielle de PolyTalk)', 'github.com'),
                ('docker_hub', 'Docker Hub (images de base de PolyTalk)', 'registry-1.docker.io'),
                ('pypi_org', 'PyPI (bibliothèques Python de PolyTalk)', 'pypi.org'),
                ('pypi_fichiers', 'Fichiers des paquets Python', 'files.pythonhosted.org'),
                ('huggingface_co', 'Hugging Face (modèles de reconnaissance et de voix de PolyTalk)', 'huggingface.co'))
LIEN_DOCKER_DESKTOP = 'https://www.docker.com/products/docker-desktop/'
ROUTES = ('installation/demander', 'installation/annuler', 'installation/etat')
ETATS = {'actif': 'En marche', 'arrete': 'Arrêté', 'absent': 'Non installé'}
ETATS_OPERATION = {'en_cours': 'en cours', 'reussie': 'réussie', 'refusee': 'refusée', 'echec': 'en échec', 'annulee': 'annulée'}
LIBELLES_ACTION = {'preparer': 'Préparer l’installation', 'installer': 'Installer', 'configurer': 'Appliquer la configuration', 'demarrer': 'Démarrer',
                   'arreter': 'Arrêter', 'mettre_a_jour': 'Mettre à jour', 'desinstaller': 'Désinstaller'}
MESSAGES = {
    'polytalk_non_qualifie': 'L’installation de PolyTalk depuis AxiorHub sera proposée après son essai sur un vrai serveur ; d’ici là, '
                             'la commande d’administration décrite dans le guide reste le moyen de l’installer.',
    'installation_poste': 'Sur un poste Windows ou macOS, PolyTalk n’est pas installé automatiquement : il demande Docker Desktop, puis une '
                          'installation à part (voir le guide de l’essai).',
    'installation_conteneur': 'Ce serveur fait tourner AxiorHub en conteneur : l’installation de PolyTalk en quelques clics n’est proposée que '
                              'sur un serveur installé par paquet.',
    'pilotage_non_installe': 'Le pilotage de PolyTalk depuis les Paramètres n’est pas encore installé sur ce serveur : il l’est à la prochaine '
                             'mise à jour d’AxiorHub.',
    'demande_en_cours': 'Une opération sur PolyTalk est déjà en cours : attendez sa fin.',
    'etat_illisible': 'État de l’installation de PolyTalk indisponible pour le moment.',
    'recapitulatif_requis': 'Lisez d’abord le récapitulatif (« Préparer l’installation »), puis cliquez sur « Installer ».',
    'recapitulatif_perime': 'Le récapitulatif a changé ou date de plus de 24 heures : préparez de nouveau l’installation, relisez-le, puis cliquez de nouveau.',
    'empreinte_non_figee': 'L’empreinte de l’archive de PolyTalk n’est pas encore figée dans cette version d’AxiorHub : installation refusée.',
    'telechargement_local_strict': 'Mode local strict : admettez github.com, registry-1.docker.io, pypi.org, files.pythonhosted.org et huggingface.co '
                                   'au registre des prestataires (Paramètres › Confidentialité) avant d’installer PolyTalk.',
    'confirmation_requise': 'Cochez « Je confirme la désinstallation » pour désinstaller PolyTalk.',
    'action_inconnue': 'Action inconnue.',
    'valeur_invalide': 'Valeur refusée.',
    'parametre_manquant': 'Réglage manquant.',
    'demande_refusee': 'Demande refusée.',
    'aucune_operation': 'Aucune opération en cours.',
    'docker_absent': 'Docker n’est pas installé (ou pas démarré) sur le serveur.',
    'docker_compose_absent': 'Docker Compose n’est pas installé sur le serveur.',
    'docker_compose_trop_ancien': 'Docker Compose 2.24.4 ou plus est nécessaire : mettez-le à jour sur le serveur, puis préparez de nouveau.',
    'ollama_injoignable': 'Ollama ne répond pas sur ce serveur (127.0.0.1:11434) : la traduction en a besoin.',
    'modele_requis': 'Choisissez le modèle Ollama qui traduira (nom d’un modèle de ce serveur).',
    'modele_absent': 'Ce modèle n’est pas dans Ollama sur ce serveur : choisissez-en un de la liste du récapitulatif.',
    'ports_illisibles': 'Les ports occupés n’ont pas pu être lus (commande ss).',
    'aucun_port_libre': 'Aucun port local libre entre 9100 et 9119 pour PolyTalk.',
    'port_pris': 'Ce port est déjà pris sur le serveur : choisissez-en un autre.',
    'espace_insuffisant': 'Espace disque insuffisant pour construire PolyTalk (voir le récapitulatif).',
    'archive_inattendue': 'L’archive téléchargée n’a pas le contenu attendu : rien n’a été installé.',
    'empreinte_archive_differente': 'L’archive téléchargée n’a pas l’empreinte figée : rien n’a été installé.',
    'empreinte_differente_du_recapitulatif': 'L’empreinte ne correspond pas au récapitulatif : rien n’a été installé. Préparez de nouveau l’installation.',
    'source_non_officielle': 'Adresse de téléchargement refusée (GitHub seulement).',
    'redirection_refusee': 'Le téléchargement a été redirigé hors de GitHub : refusé.',
    'surcharge_refusee': 'Docker Compose a refusé la configuration fermée de PolyTalk : rien n’a été démarré (voir le journal).',
    'construction_echouee': 'La construction des conteneurs de PolyTalk a échoué : voir le journal du serveur.',
    'preparation_inachevee': 'La préparation de PolyTalk (téléchargement des modèles de voix) n’a pas abouti : relancez l’installation.',
    'polytalk_ne_repond_pas': 'PolyTalk a démarré mais ne répond pas sur la boucle locale : voir le journal.',
    'demarrage_polytalk_echoue': 'PolyTalk n’a pas démarré : voir le journal.',
    'arret_polytalk_echoue': 'PolyTalk ne s’est pas arrêté : voir le journal.',
    'polytalk_non_installe': 'PolyTalk n’est pas installé par les boutons sur ce serveur.',
    'operation_annulee': 'Opération annulée : ce qui était fait est gardé ; relancez quand vous voulez.',
    'autre_operation_en_cours': 'Une autre opération système (mise à jour) est en cours : réessayez dans quelques minutes.',
    'code_modifiable_par_un_autre_compte': 'Le lanceur de PolyTalk est modifiable par un autre compte que root : opération refusée.',
    'lien_refuse': 'Un lien symbolique a été trouvé à la place d’un fichier attendu : opération refusée.',
    'route_inconnue': 'Action inconnue.',
}
STATUTS = {'demande_en_cours': '409 Conflict', 'recapitulatif_perime': '409 Conflict', 'route_inconnue': '404 Not Found'}
_RACINE = {}


def message(code):
    code = str(code).split(':')[0]
    return MESSAGES.get(code) or code.replace('_', ' ')


def racine():
    """Module ``configure-polytalk-serveur.py`` du dépôt : liste fermée, validation, version figée (rien n'y est exécuté en root)."""
    chemin = ROOT / 'configure-polytalk-serveur.py'
    cle = (str(chemin), chemin.stat().st_mtime_ns)
    if cle not in _RACINE:
        spec = importlib.util.spec_from_file_location('configure_polytalk_serveur56124', str(chemin))
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        _RACINE.clear()
        _RACINE[cle] = m
    return _RACINE[cle]


def type_installation(config=None):
    """« paquet », « conteneur » ou « poste » ; réglable (``polytalk56124_installation``) pour les essais."""
    force = str((config or {}).get(CLE_TYPE) or '')
    if force in ('paquet', 'conteneur', 'poste'):
        return force
    from .chatgpt5697 import est_poste
    if est_poste():
        return 'poste'
    from .unsloth_serveur56119 import type_installation as t
    return t(config)


def docker_desktop_present():
    """Poste : client ``docker`` trouvé (``PATH`` ou emplacement habituel de Docker Desktop), sans rien lancer."""
    try:
        from .documents56110 import executable
        return bool(executable())
    except Exception:   # noqa: BLE001 — en cas de doute : absent (le lien est montré)
        return False


def dossier(desk):
    return Path(str(desk.c['state_dir'])) / NOM_DOSSIER


def pilotage_installe(desk):
    d = dossier(desk)
    return d.is_dir() and not d.is_symlink()


def disponible(desk):
    """(proposée, code) : poste d'abord (aucune installation automatique), puis qualification, serveur installé par paquet, pilotage installé."""
    genre = type_installation(desk.c)
    if genre == 'poste':
        return False, 'installation_poste'
    if not racine().QUALIFIE:
        return False, 'polytalk_non_qualifie'
    if genre != 'paquet':
        return False, 'installation_conteneur'
    if not pilotage_installe(desk):
        return False, 'pilotage_non_installe'
    return True, ''


def reste_a_qualifier():
    return list(racine().RESTE_A_QUALIFIER)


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


# ================================================================================================ sorties réseau (faites par le lanceur)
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
            exiger(desk.c, 'mise_a_jour', h, finalite='installation_polytalk_serveur', local=False)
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
                                               'finalites': ['installation_polytalk_serveur'], 'categories': []}, acteur)
    except Exception:   # noqa: BLE001 — l'inscription est une commodité ; la politique des données reste appliquée
        pass


# ================================================================================================ demandes
def _normaliser(data):
    """Valeurs des formulaires (chaînes, cases) mises au type attendu par ``valider_demande`` ; rien d'autre n'est transmis."""
    R = racine()
    action = data.get('action')
    out = {'action': action}
    for nom in R.PARAMETRES_ACTION.get(action, ()):
        v = data.get(nom)
        if v is None or v == '':
            continue
        genre = R.PARAMETRES[nom]
        if genre == 'bool':
            v = v is True or str(v).strip().lower() in ('1', 'true', 'on', 'oui')
        elif genre == 'port':
            try:
                v = int(str(v).strip())
            except ValueError:
                raise Stop('valeur_invalide') from None
        else:
            v = str(v).strip()
        out[nom] = v
    return out


def demander(desk, acteur, data):
    """Dépose UNE demande pour le lanceur root (mêmes contrôles qu'à la lecture par le lanceur, faits ici avant tout dépôt)."""
    ok, code = disponible(desk)
    if not ok:
        raise Stop(code)
    data = data if isinstance(data, dict) else {}
    R = racine()
    if data.get('action') == 'desinstaller' and data.get('confirmer') not in (True, 'true', '1', 'on'):
        raise Stop('confirmation_requise')
    try:
        demande = R.valider_demande(_normaliser(data))
    except R.Refus as ex:
        raise Stop(str(ex)) from None
    action = demande['action']
    etat = _etat_sur(desk)
    if action in ('installer', 'mettre_a_jour'):
        recap = etat.get('recapitulatif') or {}
        motif = R.recapitulatif_valide(recap)
        if motif:
            raise Stop(motif)
        if recap.get('empreinte') != demande['empreinte']:
            raise Stop('recapitulatif_perime')
        if not R.HEX64.fullmatch(R.EMPREINTE_ARCHIVE):
            raise Stop('empreinte_non_figee')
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
    desk.audit('polytalk56124_demande', {'action': action, 'modele': demande.get('modele') or '', 'port': demande.get('port') or '',
                                         'par': str(acteur)[:120]})
    textes = {'preparer': 'Récapitulatif demandé : le serveur vérifie Docker, Ollama, le port local et l’espace disque (rien n’est téléchargé ni installé).',
              'installer': 'Installation demandée : le serveur télécharge l’archive figée, vérifie son empreinte, construit et démarre PolyTalk '
                           '(la première fois, comptez de longues minutes).',
              'mettre_a_jour': 'Mise à jour demandée.', 'configurer': 'Nouvelle configuration demandée (PolyTalk redémarre).',
              'demarrer': 'Démarrage demandé.', 'arreter': 'Arrêt demandé.', 'desinstaller': 'Désinstallation demandée.'}
    return {'ok': True, 'demande': ident, 'action': action, 'message': textes.get(action, 'Demande transmise au serveur.') +
            ' Cliquez sur « Actualiser l’état » pour suivre les étapes.'}


def annuler(desk, acteur=''):
    if not en_cours(desk):
        raise Stop('aucune_operation')
    p = dossier(desk) / 'annulation'
    if not os.path.lexists(p):
        fd = os.open(str(p), os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0), 0o640)
        os.close(fd)
    desk.audit('polytalk56124_annulation', {'par': str(acteur)[:120]})
    return {'ok': True, 'message': 'Annulation demandée : le serveur s’arrête à la fin de l’étape en cours.'}


def etat_ecran(desk):
    """État pour l'écran (aucun secret) : proposée ou non, et ce que le lanceur a écrit."""
    ok, code = disponible(desk)
    out = {'disponible': ok, 'motif': code, 'message': message(code) if code else ''}
    if ok:
        etat = lire_etat(desk)
        out.update({k: etat.get(k) for k in ('installe', 'version', 'port', 'modele', 'service', 'recapitulatif', 'derniere_action', 'maj')})
        out['en_cours'] = en_cours(desk, etat)
        der = etat.get('derniere_action') or {}
        if der:
            out['message'] = 'Dernière opération : %s, %s.' % (LIBELLES_ACTION.get(der.get('action'), der.get('action') or ''),
                                                              ETATS_OPERATION.get(der.get('etat'), der.get('etat') or ''))
            if der.get('motif'):
                out['message'] += ' ' + message(der['motif'])
        else:
            out['message'] = 'État relu.'
    return out


def api(desk, route, data, acteur):
    """Routes ``m56113/traduction/installation/*`` (administrateur, POST, CSRF : contrôlés par ``traduction56113.api``)."""
    data = data if isinstance(data, dict) else {}
    if route == 'installation/demander':
        return demander(desk, acteur, data)
    if route == 'installation/annuler':
        return annuler(desk, acteur)
    if route == 'installation/etat':
        return etat_ecran(desk)
    raise Stop('route_inconnue')


# ================================================================================================ écran
def _form(action, corps, bouton, classe='', route='installation/demander'):
    return ('<form class="m5-form p124-form" data-api="m56113/traduction/%s" data-reload>%s%s<button class="ax-btn %s" type="submit">%s</button>'
            '<p role="status" class="m5-status"></p></form>') % (
        e(route, quote=True), ('<input type="hidden" name="action" value="%s">' % e(action, quote=True)) if action else '', corps, e(classe, quote=True), e(bouton))


def _octets(n):
    try:
        n = float(n)
    except (TypeError, ValueError):
        return '—'
    return ('%.1f Go' % (n / 1e9)).replace('.', ',') if n >= 1e9 else '%.0f Mo' % (n / 1e6)


def _recapitulatif_html(recap):
    figee = bool(recap.get('empreinte_figee'))
    lignes = [('Version', '%s (publiée le %s, révision %s du dépôt officiel)' % (recap.get('version'), recap.get('publiee_le') or '—', recap.get('revision') or '—')),
              ('Archive officielle', str(recap.get('source') or '')),
              ('Empreinte SHA-256 attendue', recap.get('empreinte') if figee else 'à relever à la qualification (installation refusée d’ici là)'),
              ('Licence', str(recap.get('licence') or '')),
              ('Images de base', '%s — non figées par empreinte (construction par Docker)' % ', '.join(recap.get('images_de_base') or [])),
              ('Hôtes contactés pendant l’installation', ', '.join(recap.get('hotes') or [])),
              ('Docker / Docker Compose', '%s / %s' % (recap.get('docker') or '—', recap.get('compose') or '—')),
              ('Ollama (127.0.0.1:11434)', 'répond ; modèle de traduction : %s%s' % (recap.get('modele') or '—', '' if recap.get('modele_present') else
                                                                                       ' — absent d’Ollama, choisissez-en un autre')),
              ('Adresse de PolyTalk', 'http://127.0.0.1:%s (boucle locale seulement ; ports possibles %s)' % (recap.get('port'), recap.get('ports') or '')),
              ('Carte graphique', '%s (facultative ; cette installation calcule sur le processeur)' % (recap.get('gpu') or 'aucune détectée')),
              ('Espace disque libre', _octets(recap.get('disque_libre')) + ('' if recap.get('disque_suffisant', True) else ' — insuffisant (20 Go conseillés)')),
              ('Mémoire', _octets(recap.get('memoire')) + ('' if recap.get('memoire_suffisante', True) else ' — faible (8 Go conseillés)')),
              ('Durée estimée', 'environ %s minutes la première fois (modèles de reconnaissance et de voix téléchargés une seule fois)'
               % (recap.get('duree_estimee_min') or 45)),
              ('Réglages sûrs', '127.0.0.1 seulement, réseaux Docker sans sortie après la préparation, traduction par l’Ollama du serveur, contexte '
                                'visuel éteint, audio en mémoire (save_media : non)')]
    if recap.get('reprise_manuelle'):
        lignes.append(('À savoir', 'Une installation faite à la main existe : elle est reprise (même projet Docker, modèles gardés).'))
    corps = ''.join('<tr><th scope="row">%s</th><td>%s</td></tr>' % (e(a), e(str(b))) for a, b in lignes)
    return ('<div class="table"><table class="vf-table p124-recap"><caption>Récapitulatif (rien n’a encore été téléchargé ni installé ; le %s)</caption>'
            '<tbody>%s</tbody></table></div>') % (e(str(recap.get('le') or '')[:16].replace('T', ' ')), corps)


def _journal_html(der):
    if not der:
        return ''
    etapes = ''.join('<li>%s</li>' % e(x) for x in (der.get('etapes') or [])[-30:])
    tete = 'Dernière opération : %s — %s' % (LIBELLES_ACTION.get(der.get('action'), der.get('action') or ''), ETATS_OPERATION.get(der.get('etat'), der.get('etat') or ''))
    motif = '<p class="ax-alert" role="status">%s</p>' % e(message(der['motif'])) if der.get('motif') else ''
    return '<details class="p124-journal"%s><summary>%s</summary>%s<ol>%s</ol></details>' % (
        ' open' if der.get('etat') in ('en_cours', 'echec', 'refusee') else '', e(tete), motif, etapes)


def _poste_html():
    if docker_desktop_present():
        return ('<p class="ax-muted" data-p124-docker="present">Docker Desktop est présent sur ce poste. PolyTalk n’y est pas installé '
                'automatiquement : suivez le guide de l’essai, puis activez la page ci-dessous.</p>')
    return ('<p class="ax-muted" data-p124-docker="absent">Docker Desktop n’est pas installé sur ce poste ; PolyTalk en a besoin. '
            '<a href="%s" target="_blank" rel="noopener noreferrer">Installer Docker Desktop (site officiel de Docker)</a> — rien n’est '
            'installé automatiquement.</p>') % e(LIEN_DOCKER_DESKTOP, quote=True)


def section_html(desk):
    """Bloc « Installer PolyTalk sur ce serveur » (aucun appel réseau, aucune écriture)."""
    titre = '<h3>Installer PolyTalk sur ce serveur (en quelques clics)</h3>'
    ok, code = disponible(desk)
    if not ok:
        if code == 'installation_poste':
            return '<div class="p124-serveur" data-p124-installation="poste">%s<p class="ax-muted">%s</p>%s</div>' % (titre, e(message(code)), _poste_html())
        if code == 'polytalk_non_qualifie':
            R = racine()
            raisons = ''.join('<li>%s</li>' % e(x) for x in reste_a_qualifier())
            return ('<div class="p124-serveur" data-p124-installation="bientot">%s<p><span class="t120-badge">Bientôt disponible</span> %s</p>'
                    '<p class="ax-muted">Version retenue : PolyTalk %s (révision %s).</p>'
                    '<details class="p124-aide"><summary>Ce qui reste à vérifier sur un vrai serveur</summary><ul>%s</ul></details></div>') % (
                titre, e(message(code)), e(R.VERSION_POLYTALK), e(R.REVISION[:12]), raisons)
        return '<div class="p124-serveur" data-p124-installation="%s">%s<p class="ax-muted">%s</p></div>' % (e(code, quote=True), titre, e(message(code)))
    try:
        etat = lire_etat(desk)
    except Stop as ex:
        return '<div class="p124-serveur">%s<p class="ax-alert" role="status">%s</p></div>' % (titre, e(message(ex)))
    R = racine()
    installe = bool(etat.get('installe'))
    lignes = [('État', ETATS.get(etat.get('service') or 'absent', 'Non installé')), ('Version', etat.get('version') or '—'),
              ('Adresse', 'http://127.0.0.1:%s' % etat['port'] if installe and etat.get('port') else '—'), ('Modèle de traduction', etat.get('modele') or '—')]
    if etat.get('installation_manuelle'):
        lignes.append(('À savoir', 'Installation faite à la main : « Préparer » puis « Installer » la reprend.'))
    tableau = ''.join('<tr><th scope="row">%s</th><td>%s</td></tr>' % (e(a), e(str(b))) for a, b in lignes)
    recap = etat.get('recapitulatif') or {}
    blocs = []
    if en_cours(desk, etat):
        blocs.append('<p class="ax-muted" role="status">Opération en cours sur le serveur.</p>' + _form('', '', 'Annuler', 'ghost', route='installation/annuler'))
    else:
        modele = etat.get('modele') or recap.get('modele') or ''
        champ_modele = ('<label>Modèle Ollama de traduction<input type="text" name="modele" value="%s" maxlength="120" pattern="[A-Za-z0-9._:/-]{1,120}"></label>'
                        % e(modele, quote=True))
        if not installe or etat.get('version') != R.VERSION_POLYTALK:
            preparer = _form('preparer', champ_modele, 'Préparer l’installation' if not installe else 'Préparer la mise à jour', 'ghost')
            blocs.append('<h4>1. Préparer</h4>' + preparer)
        else:
            blocs.append('<p class="ax-muted">PolyTalk %s est à jour (version figée par cette version d’AxiorHub).</p>' % e(R.VERSION_POLYTALK))
        valide = recap and not R.recapitulatif_valide(recap)
        if recap and (not installe or etat.get('version') != R.VERSION_POLYTALK):
            blocs.append(_recapitulatif_html(recap))
            if valide and recap.get('empreinte_figee'):
                action = 'mettre_a_jour' if installe else 'installer'
                caches = '<input type="hidden" name="empreinte" value="%s">' % e(recap['empreinte'], quote=True)
                if not installe:
                    caches += '<input type="hidden" name="modele" value="%s">' % e(recap.get('modele') or '', quote=True)
                blocs.append('<h4>2. %s</h4>' % ('Mettre à jour' if installe else 'Installer') + _form(action, caches, 'Mettre à jour' if installe else 'Installer'))
            elif not valide:
                blocs.append('<p class="ax-alert" role="status">%s</p>' % e(message(R.recapitulatif_valide(recap))))
            else:
                blocs.append('<p class="ax-alert" role="status">%s</p>' % e(message('empreinte_non_figee')))
        if installe:
            options = ''.join('<option value="%d"%s>%d</option>' % (p, ' selected' if p == etat.get('port') else '', p) for p in R.ports_proposes())
            blocs.append('<h4>3. Configurer et tester</h4>' + _form('configurer', champ_modele + '<label>Port local<select name="port">%s</select></label>' % options,
                                                                    'Appliquer la configuration'))
            blocs.append(_form('demarrer', '', 'Démarrer', 'ghost') + _form('arreter', '', 'Arrêter', 'ghost'))
            blocs.append(_form('desinstaller', '<label class="i100-choix"><input type="checkbox" name="confirmer" value="1"> <span>Je confirme la désinstallation</span>'
                               '</label><label class="i100-choix"><input type="checkbox" name="supprimer_donnees" value="1"> <span>Supprimer aussi les images, les '
                               'modèles de voix et les sources (définitif)</span></label>', 'Désinstaller', 'ghost danger'))
    blocs.append(_form('', '', 'Actualiser l’état', 'ghost', route='installation/etat'))
    aide = ('<p class="ax-muted">Aucune commande à taper : chaque bouton dépose une demande que le serveur applique avec les droits prévus (liste '
            'fermée d’actions). Version figée : PolyTalk %s ; l’archive est contrôlée par son empreinte. PolyTalk n’écoute que sur la boucle locale '
            'du serveur ; AxiorHub est son seul client.</p>') % e(R.VERSION_POLYTALK)
    return ('<div class="p124-serveur" data-p124-installation="proposee">%s%s<div class="table"><table class="vf-table p124-etat"><tbody>%s</tbody></table></div>%s%s</div>'
            % (titre, aide, tableau, ''.join(blocs), _journal_html(etat.get('derniere_action') or {})))
