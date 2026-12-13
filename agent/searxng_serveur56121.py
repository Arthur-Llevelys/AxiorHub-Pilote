"""5.6.121 (lot SX) : SearXNG installé en quelques clics sur le serveur installé par paquet — côté interface (Paramètres › Recherche
juridique et veille, administrateur).

Même principe qu'Unsloth Studio (``unsloth_serveur56119``) et Fonoster (``fonoster_serveur56120``) : l'interface n'a aucun droit root et
n'en aura jamais ; elle dépose une demande que le lanceur root ``configure-searxng-serveur.py`` (unités ``axiorhub-searxng-demande.path``
et ``.service``) traite en ne retenant qu'une liste fermée d'actions (relue ici par ``importlib`` : ``valider_demande``, aucune copie) ;
elle lit l'état qu'il écrit (``etat.json``, sans secret). Récapitulatif avant toute action (« Préparer l'installation » : version figée,
révision, empreinte de l'image, port local, moteurs choisis, réglages sûrs), puis « Installer » (l'empreinte montrée part avec la demande),
« Démarrer », « Arrêter », « Changer les moteurs », « Mettre à jour » (vers la version figée par cette version d'AxiorHub), « Désinstaller »
(réglages et image gardés sauf case cochée), « Annuler » entre deux étapes, journal de la dernière opération.

**Adresse renseignée automatiquement** : « Relier AxiorHub à cette instance » écrit l'adresse locale (``http://127.0.0.1:<port>``) dans les
réglages SearXNG (``searxng56106.enregistrer`` : registre des prestataires « auto-hébergé », admis) puis fait le test neutre ; aucun jeton
n'est nécessaire (boucle locale). L'activation reste un geste de l'administrateur (case « Activer SearXNG » ou case de ce bouton). Après une
désinstallation, le premier geste suivant de l'administrateur désactive l'adresse qui avait été renseignée automatiquement.

**Postes Windows et macOS** : SearXNG n'y est pas installé (il demande Linux ou un conteneur) ; la section le dit et renvoie à la
métarecherche intégrée (``metarecherche56121``). Serveur en conteneur : renvoi au guide Docker.

Sorties réseau : faites par le lanceur root (image officielle sur Docker Hub, à l'installation et à la mise à jour) ; avant le dépôt d'une
demande qui télécharge, ``sortie_permise`` applique la règle du mode local strict (refus sauf hôte admis au registre) puis
``data_policy5689.exiger`` ; l'hôte est inscrit au registre des prestataires, non admis. Aucun appel réseau à l'affichage ; aucune écriture
pendant une lecture.
"""
from html import escape as e
import importlib.util
import json
import os
from pathlib import Path
import secrets

from .common import Stop

ROOT = Path(__file__).resolve().parents[1]
NOM_DOSSIER = 'searxng-serveur'
CLE_AUTO = 'searxng56121:adresse_auto'      # adresse écrite par « Relier » (pour la désactiver après une désinstallation)
ACTIONS_RESEAU = ('installer', 'mettre_a_jour')
PRESTATAIRES = (('docker_hub', 'Docker Hub (images officielles)', 'registry-1.docker.io'),)
ROUTES = ('admin/searxng_serveur/demander', 'admin/searxng_serveur/annuler', 'admin/searxng_serveur/relier', 'admin/searxng_serveur/etat')
ETATS = {'actif': 'En marche', 'arrete': 'Arrêté', 'absent': 'Non installé'}
ETATS_OPERATION = {'en_cours': 'en cours', 'reussie': 'réussie', 'refusee': 'refusée', 'echec': 'en échec', 'annulee': 'annulée'}
LIBELLES_ACTION = {'preparer': 'Préparer l’installation', 'installer': 'Installer', 'regler': 'Changer les moteurs', 'demarrer': 'Démarrer',
                   'arreter': 'Arrêter', 'mettre_a_jour': 'Mettre à jour', 'desinstaller': 'Désinstaller'}
MESSAGES = {
    'installation_poste': 'Sur un poste Windows ou macOS, SearXNG n’est pas installé (il demande Linux ou un conteneur) : la recherche web passe par la '
                          'métarecherche intégrée ci-dessous, ou par l’instance du serveur du cabinet si son adresse est renseignée.',
    'installation_conteneur': 'Ce serveur fait tourner AxiorHub en conteneur : l’installation de SearXNG en quelques clics n’est proposée que sur un serveur '
                              'installé par paquet. Ajoutez SearXNG à votre déploiement Docker, puis renseignez son adresse ci-dessus.',
    'pilotage_non_installe': 'Le pilotage de SearXNG depuis les Paramètres n’est pas encore installé sur ce serveur : il l’est à la prochaine mise à jour d’AxiorHub.',
    'demande_en_cours': 'Une opération sur SearXNG est déjà en cours : attendez sa fin.',
    'etat_illisible': 'État de l’installation de SearXNG indisponible pour le moment.',
    'recapitulatif_requis': 'Lisez d’abord le récapitulatif (« Préparer l’installation »), puis cliquez sur « Installer ».',
    'recapitulatif_perime': 'Le récapitulatif a changé entre-temps : relisez-le, puis cliquez de nouveau.',
    'telechargement_local_strict': 'Mode local strict : admettez registry-1.docker.io au registre des prestataires (Paramètres › Confidentialité) avant '
                                   'd’installer SearXNG.',
    'moteurs_requis': 'Choisissez au moins un moteur.',
    'confirmation_requise': 'Cochez « Je confirme la désinstallation » pour désinstaller SearXNG.',
    'searxng_non_installe': 'SearXNG n’est pas installé sur ce serveur.',
    'searxng_deja_installe': 'SearXNG est déjà installé : utilisez « Mettre à jour » ou « Changer les moteurs ».',
    'action_inconnue': 'Action inconnue.',
    'valeur_invalide': 'Valeur refusée.',
    'parametre_manquant': 'Réglage manquant.',
    'demande_refusee': 'Demande refusée.',
    'aucune_operation': 'Aucune opération en cours.',
    'docker_absent': 'Docker n’est pas installé sur le serveur.',
    'ports_illisibles': 'Les ports occupés n’ont pas pu être lus (commande ss).',
    'aucun_port_libre': 'Aucun port local libre trouvé pour SearXNG.',
    'port_pris': 'Le port prévu a été pris entre-temps : préparez de nouveau l’installation.',
    'telechargement_image_echoue': 'L’image officielle de SearXNG n’a pas pu être téléchargée (réseau ou Docker Hub) : rien n’a été installé.',
    'empreinte_image_differente': 'L’image reçue n’a pas l’empreinte attendue : rien n’a été installé.',
    'empreinte_differente_du_recapitulatif': 'L’empreinte ne correspond pas au récapitulatif : rien n’a été installé. Préparez de nouveau l’installation.',
    'demarrage_searxng_echoue': 'SearXNG n’a pas démarré : voir le journal.',
    'arret_searxng_echoue': 'SearXNG ne s’est pas arrêté : voir le journal.',
    'searxng_ne_repond_pas': 'SearXNG a démarré mais ne répond pas sur la boucle locale : voir le journal.',
    'ecoute_non_locale': 'SearXNG écoutait sur une autre adresse que la boucle locale : il a été arrêté par sécurité.',
    'operation_annulee': 'Opération annulée : ce qui était fait est gardé ; relancez quand vous voulez.',
    'autre_operation_en_cours': 'Une autre opération système (mise à jour) est en cours : réessayez dans quelques minutes.',
    'code_modifiable_par_un_autre_compte': 'Le lanceur de SearXNG est modifiable par un autre compte que root : opération refusée.',
    'lien_refuse': 'Un lien symbolique a été trouvé à la place d’un fichier attendu : opération refusée.',
    'route_inconnue': 'Action inconnue.',
}
_RACINE = {}


def message(code):
    code = str(code).split(':')[0]
    if code in MESSAGES:
        return MESSAGES[code]
    from . import searxng56106 as sx
    return sx.message(code)


def racine():
    """Module ``configure-searxng-serveur.py`` du dépôt : liste fermée, validation, version figée (rien n'y est exécuté en root)."""
    chemin = ROOT / 'configure-searxng-serveur.py'
    cle = (str(chemin), chemin.stat().st_mtime_ns)
    if cle not in _RACINE:
        spec = importlib.util.spec_from_file_location('configure_searxng_serveur56121', str(chemin))
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        _RACINE.clear()
        _RACINE[cle] = m
    return _RACINE[cle]


def type_installation(config=None):
    """« paquet », « conteneur » ou « poste » ; réglable (``searxng56121_installation``) pour les essais."""
    force = str((config or {}).get('searxng56121_installation') or '')
    if force in ('paquet', 'conteneur', 'poste'):
        return force
    from .chatgpt5697 import est_poste
    if est_poste():
        return 'poste'
    from .unsloth_serveur56119 import type_installation as t
    return t(config)


def dossier(desk):
    return Path(str(desk.c['state_dir'])) / NOM_DOSSIER


def pilotage_installe(desk):
    d = dossier(desk)
    return d.is_dir() and not d.is_symlink()


def disponible(desk):
    """(proposée, code) : l'installation en quelques clics n'est proposée que sur un serveur installé par paquet, pilotage installé."""
    genre = type_installation(desk.c)
    if genre != 'paquet':
        return False, 'installation_poste' if genre == 'poste' else 'installation_conteneur'
    if not pilotage_installe(desk):
        return False, 'pilotage_non_installe'
    return True, ''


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
            exiger(desk.c, 'mise_a_jour', h, finalite='installation_searxng_serveur', local=False)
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
                                               'finalites': ['installation_searxng_serveur'], 'categories': []}, acteur)
    except Exception:   # noqa: BLE001 — l'inscription est une commodité ; la politique des données reste appliquée
        pass


# ================================================================================================ demandes
def _normaliser(data):
    out = {'action': data.get('action')}
    R = racine()
    for nom in R.PARAMETRES_ACTION.get(data.get('action'), ()):
        if nom not in data or data[nom] in (None, ''):
            continue
        v = data[nom]
        if R.PARAMETRES[nom] == 'bool':
            v = v is True or str(v).strip().lower() in ('1', 'true', 'on', 'oui')
        elif R.PARAMETRES[nom] == 'moteurs':
            v = [str(x) for x in v] if isinstance(v, list) else [x.strip() for x in str(v).split(',') if x.strip()]
            if not v:
                raise Stop('moteurs_requis')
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
        if not recap.get('empreinte'):
            raise Stop('recapitulatif_requis')
        if recap.get('empreinte') != demande['empreinte'] or recap.get('version') != R.VERSION_SEARXNG:
            raise Stop('recapitulatif_perime')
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
    desk.audit('searxng56121_demande', {'action': action, 'moteurs': demande.get('moteurs') or [], 'par': str(acteur)[:120]})
    textes = {'preparer': 'Récapitulatif demandé : le serveur vérifie Docker, le port local et l’espace disque (rien n’est téléchargé ni installé).',
              'installer': 'Installation demandée : le serveur télécharge l’image officielle, vérifie son empreinte et démarre SearXNG.',
              'mettre_a_jour': 'Mise à jour demandée.', 'regler': 'Changement des moteurs demandé (SearXNG redémarre).',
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
    desk.audit('searxng56121_annulation', {'par': str(acteur)[:120]})
    return {'ok': True, 'message': 'Annulation demandée : le serveur s’arrête à la fin de l’étape en cours.'}


def relier(desk, acteur, activer=False, http=None):
    """Adresse locale de l'instance installée écrite dans les réglages SearXNG (registre : auto-hébergé, admis), puis test neutre."""
    from . import searxng56106 as sx
    etat = lire_etat(desk)
    adresse = str(etat.get('adresse') or '')
    if not etat.get('installe') or not adresse:
        raise Stop('searxng_non_installe')
    reg = sx.reglages(desk)
    data = {k: reg[k] for k in ('entete', 'langue', 'categories', 'safesearch', 'plafond_horaire', 'pages_lues', 'assistant', 'veille')}
    data.update(version=reg['version'], url=adresse, enabled=bool(reg['enabled'] or activer), moteurs='')
    sx.enregistrer(desk, data, acteur)
    desk.setting(CLE_AUTO, adresse)
    test = sx.tester(desk, acteur, http=http)
    actif = sx.reglages(desk)['enabled']
    return {'ok': True, 'test': test, 'message': 'Adresse renseignée : %s (instance du serveur, boucle locale, admise au registre). %s %s' % (
        adresse, test['message'], 'SearXNG est activé.' if actif else 'Cochez « Activer SearXNG » ci-dessus pour l’utiliser.')}


def synchroniser(desk, acteur):
    """Après une désinstallation : l'adresse renseignée automatiquement est désactivée au premier geste suivant de l'administrateur."""
    from . import searxng56106 as sx
    auto = desk.settings(CLE_AUTO, '') or ''
    etat = _etat_sur(desk)
    if not auto or etat.get('installe') or not etat.get('desinstalle_le'):
        return False
    reg = sx.reglages(desk)
    if reg['url'] != auto or not reg['enabled']:
        return False
    data = {k: reg[k] for k in ('entete', 'langue', 'categories', 'moteurs', 'safesearch', 'plafond_horaire', 'pages_lues', 'assistant', 'veille')}
    data.update(version=reg['version'], url=reg['url'], enabled=False)
    sx.enregistrer(desk, data, acteur)
    desk.audit('searxng56121_desactive_apres_desinstallation', {'par': str(acteur)[:120]})
    return True


def api(desk, route, data, acteur, http=None):
    """Routes ``m5632/admin/searxng_serveur/*`` (administrateur, POST)."""
    data = data if isinstance(data, dict) else {}
    try:
        synchroniser(desk, acteur)
    except Stop:
        pass
    if route == 'admin/searxng_serveur/demander':
        return demander(desk, acteur, data)
    if route == 'admin/searxng_serveur/annuler':
        return annuler(desk, acteur)
    if route == 'admin/searxng_serveur/relier':
        return relier(desk, acteur, data.get('activer') in (True, 'true', '1', 'on'), http=http)
    if route == 'admin/searxng_serveur/etat':
        etat = lire_etat(desk)
        der = etat.get('derniere_action') or {}
        texte = 'État relu.'
        if der:
            texte = 'Dernière opération : %s, %s.' % (LIBELLES_ACTION.get(der.get('action'), der.get('action') or ''), ETATS_OPERATION.get(der.get('etat'), der.get('etat') or ''))
        return {'ok': True, 'message': texte}
    raise Stop('route_inconnue')


# ================================================================================================ écran
def _form(route, corps, bouton, classe='', reload=True, ident=''):
    return ('<form class="f5632 sx121-form" data-m5632="%s"%s%s>%s<button type="submit" class="ax-btn %s">%s</button>'
            '<p class="f5632-out m50-text" role="status" aria-live="polite"></p></form>') % (
        e(route, quote=True), ' data-reload="1"' if reload else '', (' id="%s"' % e(ident, quote=True)) if ident else '', corps, e(classe, quote=True), e(bouton))


def _action(action, corps=''):
    return '<input type="hidden" name="action" value="%s">%s' % (e(action, quote=True), corps)


def _cases_moteurs(choisis):
    R = racine()
    cases = ''.join('<label class="f5632-check"><input type="checkbox" name="moteurs" value="%s"%s> %s%s</label>' % (
        e(nom, quote=True), ' checked' if nom in choisis else '', e(libelle),
        ' <span class="ax-muted">(lit les pages de résultats : vérifiez les conditions du moteur)</span>' if nature == 'pages' else '')
        for nom, libelle, nature in R.MOTEURS)
    return '<fieldset><legend>Moteurs interrogés par l’instance</legend>%s</fieldset>' % cases


def _octets(n):
    try:
        n = float(n)
    except (TypeError, ValueError):
        return '—'
    return ('%.1f Go' % (n / 1e9)).replace('.', ',') if n >= 1e9 else '%.0f Mo' % (n / 1e6)


def _recapitulatif_html(recap):
    R = racine()
    libelles = {m: l for m, l, _n in R.MOTEURS}
    lignes = [('Version', '%s (révision %s du dépôt de SearXNG)' % (recap.get('version'), recap.get('revision'))),
              ('Image officielle', str(recap.get('image') or '')),
              ('Empreinte attendue', 'sha256:%s — %s ; vérifiée par Docker au téléchargement, puis relue' % (recap.get('empreinte'), recap.get('releve') or '')),
              ('Taille estimée', _octets(recap.get('taille_estimee'))),
              ('Adresse', '%s (boucle locale seulement, aucun accès depuis l’extérieur)' % (recap.get('adresse') or '')),
              ('Moteurs', ', '.join(libelles.get(m, m) for m in recap.get('moteurs') or [])),
              ('Réglages sûrs', 'aucun journal des requêtes (journaux du conteneur coupés), métriques coupées, API JSON pour AxiorHub, moteurs en échec '
                                'suspendus, limiteur : plafond horaire d’AxiorHub (seul client), conteneur sans privilège'),
              ('Docker', str(recap.get('docker') or '—')),
              ('Espace disque libre', _octets(recap.get('disque_libre')) + ('' if recap.get('disque_suffisant', True) else ' — insuffisant')),
              ('Durée estimée', 'environ %s minutes' % (recap.get('duree_estimee_min') or 5))]
    if recap.get('moteurs_pages'):
        lignes.append(('À savoir', 'Ces moteurs sont lus par leurs pages de résultats, ce que leurs conditions peuvent interdire : %s.'
                       % ', '.join(libelles.get(m, m) for m in recap['moteurs_pages'])))
    corps = ''.join('<tr><th scope="row">%s</th><td>%s</td></tr>' % (e(a), e(str(b))) for a, b in lignes)
    return '<div class="table"><table class="vf-table sx121-recap"><caption>Récapitulatif (rien n’a encore été installé)</caption><tbody>%s</tbody></table></div>' % corps


def _journal_html(der):
    if not der:
        return ''
    etapes = ''.join('<li>%s</li>' % e(x) for x in (der.get('etapes') or [])[-30:])
    tete = 'Dernière opération : %s — %s' % (LIBELLES_ACTION.get(der.get('action'), der.get('action') or ''), ETATS_OPERATION.get(der.get('etat'), der.get('etat') or ''))
    motif = '<p class="ax-alert" role="status">%s</p>' % e(message(der['motif'])) if der.get('motif') else ''
    return '<details class="sx121-journal"%s><summary>%s</summary>%s<ol>%s</ol></details>' % (
        ' open' if der.get('etat') in ('en_cours', 'echec', 'refusee') else '', e(tete), motif, etapes)


def section_html(desk):
    """Bloc « SearXNG sur ce serveur » (aucun appel réseau, aucune écriture)."""
    titre = '<h3>SearXNG sur ce serveur (installation en quelques clics)</h3>'
    ok, code = disponible(desk)
    if not ok:
        return '<div class="sx121-serveur" data-sx121-installation="%s">%s<p class="f5632-hint">%s</p></div>' % (e(code, quote=True), titre, e(message(code)))
    try:
        etat = lire_etat(desk)
    except Stop as ex:
        return '<div class="sx121-serveur">%s<p class="ax-alert" role="status">%s</p></div>' % (titre, e(message(ex)))
    R = racine()
    installe = bool(etat.get('installe'))
    service = etat.get('service') or 'absent'
    libelles = {m: l for m, l, _n in R.MOTEURS}
    lignes = [('État', ETATS.get(service, 'Non installé')), ('Version', etat.get('version') or '—'), ('Adresse', etat.get('adresse') or '—'),
              ('Moteurs', ', '.join(libelles.get(m, m) for m in etat.get('moteurs') or []) or '—')]
    tableau = ''.join('<tr><th scope="row">%s</th><td>%s</td></tr>' % (e(a), e(str(b))) for a, b in lignes)
    occupe = en_cours(desk, etat)
    recap = etat.get('recapitulatif') or {}
    blocs = []
    if occupe:
        blocs.append('<p class="f5632-hint" role="status">Opération en cours sur le serveur.</p>' + _form('admin/searxng_serveur/annuler', '', 'Annuler', 'ghost'))
    else:
        choisis = etat.get('moteurs') or recap.get('moteurs') or list(R.MOTEURS_DEFAUT)
        if not installe:
            blocs.append(_form('admin/searxng_serveur/demander', _action('preparer', _cases_moteurs(choisis)), 'Préparer l’installation', 'ghost', ident='sx121-preparer'))
            if recap.get('empreinte') and recap.get('version') == R.VERSION_SEARXNG:
                blocs.append(_recapitulatif_html(recap) + _form('admin/searxng_serveur/demander', _action('installer', '<input type="hidden" name="empreinte" value="%s">' % e(
                    recap['empreinte'], quote=True) + '<input type="hidden" name="moteurs" value="%s">' % e(','.join(recap.get('moteurs') or []), quote=True)),
                    'Installer', '', ident='sx121-installer'))
        else:
            blocs.append(_form('admin/searxng_serveur/demander', _action('demarrer'), 'Démarrer', 'ghost', ident='sx121-demarrer') +
                         _form('admin/searxng_serveur/demander', _action('arreter'), 'Arrêter', 'ghost', ident='sx121-arreter'))
            blocs.append(_form('admin/searxng_serveur/relier', '<label class="f5632-check"><input type="checkbox" name="activer"> Activer aussi SearXNG pour les '
                               'recherches</label>', 'Relier AxiorHub à cette instance (adresse renseignée, puis test)', '', ident='sx121-relier'))
            blocs.append(_form('admin/searxng_serveur/demander', _action('regler', _cases_moteurs(etat.get('moteurs') or [])), 'Changer les moteurs', 'ghost',
                               ident='sx121-regler'))
            if etat.get('version') != R.VERSION_SEARXNG:
                if recap.get('mise_a_jour') and recap.get('version') == R.VERSION_SEARXNG:
                    blocs.append(_recapitulatif_html(recap) + _form('admin/searxng_serveur/demander', _action('mettre_a_jour', '<input type="hidden" name="empreinte" value="%s">'
                                                                                                         % e(recap['empreinte'], quote=True)), 'Mettre à jour', '', ident='sx121-maj'))
                else:
                    blocs.append('<p class="f5632-hint">Version %s disponible (figée par cette version d’AxiorHub).</p>' % e(R.VERSION_SEARXNG) +
                                 _form('admin/searxng_serveur/demander', _action('preparer'), 'Préparer la mise à jour', 'ghost', ident='sx121-preparer-maj'))
            blocs.append(_form('admin/searxng_serveur/demander', _action('desinstaller', '<label class="f5632-check"><input type="checkbox" name="confirmer"> Je confirme la '
                               'désinstallation</label><label class="f5632-check"><input type="checkbox" name="supprimer_donnees"> Supprimer aussi les réglages, la clé de '
                               'l’instance et l’image (définitif)</label>'), 'Désinstaller', 'ghost danger', ident='sx121-desinstaller'))
    blocs.append(_form('admin/searxng_serveur/etat', '', 'Actualiser l’état', 'ghost'))
    aide = ('<p class="f5632-hint">Aucune commande à taper : chaque bouton dépose une demande que le serveur applique avec les droits prévus (liste fermée '
            'd’actions). Version figée : SearXNG %s, image vérifiée par son empreinte. L’instance n’écoute que sur la boucle locale du serveur ; '
            'aucune requête n’est journalisée.</p>' % e(R.VERSION_SEARXNG))
    return ('<div class="sx121-serveur" data-sx121-installation="proposee">%s%s<div class="table"><table class="vf-table sx121-etat"><tbody>%s</tbody></table></div>%s%s</div>'
            % (titre, aide, tableau, ''.join(blocs), _journal_html(etat.get('derniere_action') or {})))
