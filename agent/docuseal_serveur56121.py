"""5.6.121 (lot SG, SG1) : DocuSeal installé en quelques clics sur le serveur installé par paquet — côté interface (Paramètres › Connexions,
famille « Signer et envoyer », administrateur).

Même modèle que SearXNG (``searxng_serveur56121``) : l'interface n'a aucun droit root ; elle dépose une demande que le lanceur root
``configure-docuseal-serveur.py`` (unités ``axiorhub-docuseal-demande.path`` et ``.service``) traite en ne retenant qu'une liste fermée
d'actions (relue ici par ``importlib`` : ``valider_demande``, aucune copie) ; elle lit l'état qu'il écrit (``etat.json``, sans secret).
Récapitulatif avant toute action (« Préparer l'installation » : version figée, image et empreinte relevée sur le registre, taille du
téléchargement, mémoire et disque, port local, exposition, licence AGPL-3.0, exemple de configuration du mandataire), puis « Installer »
(l'empreinte montrée part avec la demande ; empreinte « à relever » : installation refusée), « Démarrer », « Arrêter », « Changer
l'exposition », « Mettre à jour », « Désinstaller » (données gardées sauf case cochée, confirmation exigée), « Annuler », journal.

« Relier AxiorHub à cette instance » : la fiche de connexion DocuSeal reçoit l'adresse locale (et l'adresse publique en mode mandataire) et
la clé d'API que l'administrateur a créée dans DocuSeal (premier compte : dans DocuSeal même, jamais par AxiorHub), puis le test neutre.

**Postes Windows et macOS** : DocuSeal n'y est pas proposé (il s'installe sur le serveur Linux du cabinet, joignable par les signataires) ;
la section le dit et renvoie aux autres voies (prestataire qualifié, acte d'avocat électronique, SignaturePDF).

Sorties réseau : faites par le lanceur root (image officielle sur Docker Hub, à l'installation et à la mise à jour) ; avant le dépôt d'une
demande qui télécharge, ``sortie_permise`` applique le mode local strict (refus sauf hôte admis) puis ``data_policy5689.exiger``. Aucun appel
réseau à l'affichage ; aucune écriture pendant une lecture.
"""
from html import escape as e
import importlib.util
import json
import os
from pathlib import Path
import secrets

from .common import Stop

ROOT = Path(__file__).resolve().parents[1]
NOM_DOSSIER = 'docuseal-serveur'
ACTIONS_RESEAU = ('installer', 'mettre_a_jour')
PRESTATAIRES = (('docker_hub', 'Docker Hub (images officielles)', 'registry-1.docker.io'),)
ROUTES = ('admin/docuseal/demander', 'admin/docuseal/annuler', 'admin/docuseal/relier', 'admin/docuseal/etat')
ETATS = {'actif': 'En marche', 'arrete': 'Arrêté', 'absent': 'Non installé'}
ETATS_OPERATION = {'en_cours': 'en cours', 'reussie': 'réussie', 'refusee': 'refusée', 'echec': 'en échec', 'annulee': 'annulée'}
LIBELLES_ACTION = {'preparer': 'Préparer l’installation', 'installer': 'Installer', 'regler': 'Changer l’exposition', 'demarrer': 'Démarrer',
                   'arreter': 'Arrêter', 'mettre_a_jour': 'Mettre à jour', 'desinstaller': 'Désinstaller'}
MESSAGES = {
    'installation_poste': 'Sur un poste Windows ou macOS, DocuSeal n’est pas proposé : il s’installe sur le serveur Linux du cabinet, que les '
                          'signataires doivent pouvoir joindre. Les autres voies restent : prestataire qualifié, acte d’avocat électronique, SignaturePDF.',
    'installation_conteneur': 'Ce serveur fait tourner AxiorHub en conteneur : l’installation de DocuSeal en quelques clics n’est proposée que sur un '
                              'serveur installé par paquet. Ajoutez DocuSeal à votre déploiement Docker, puis renseignez son adresse dans sa fiche.',
    'pilotage_non_installe': 'Le pilotage de DocuSeal depuis les Paramètres n’est pas encore installé sur ce serveur : il l’est à la prochaine mise à jour d’AxiorHub.',
    'demande_en_cours': 'Une opération sur DocuSeal est déjà en cours : attendez sa fin.',
    'etat_illisible': 'État de l’installation de DocuSeal indisponible pour le moment.',
    'recapitulatif_requis': 'Lisez d’abord le récapitulatif (« Préparer l’installation »), puis cliquez sur « Installer ».',
    'recapitulatif_perime': 'Le récapitulatif a changé entre-temps : relisez-le, puis cliquez de nouveau.',
    'telechargement_local_strict': 'Mode local strict : admettez registry-1.docker.io au registre des prestataires (Paramètres › Confidentialité) avant '
                                   'd’installer DocuSeal.',
    'empreinte_a_relever': 'L’empreinte de l’image de DocuSeal n’a pas été relevée pour cette version d’AxiorHub : installation refusée.',
    'adresse_publique_requise': 'Indiquez l’adresse publique (https://…) que le mandataire du cabinet publie pour DocuSeal.',
    'confirmation_requise': 'Cochez « Je confirme la désinstallation » pour désinstaller DocuSeal.',
    'confirmation_donnees_requise': 'Supprimer les données efface les documents signés et journaux d’audit gardés par DocuSeal : cochez aussi « Je sais '
                                    'que c’est définitif ».',
    'docuseal_non_installe': 'DocuSeal n’est pas installé sur ce serveur.',
    'docuseal_deja_installe': 'DocuSeal est déjà installé : utilisez « Mettre à jour » ou « Changer l’exposition ».',
    'cle_api_requise': 'Collez la clé d’API créée dans DocuSeal (Réglages › API).',
    'action_inconnue': 'Action inconnue.', 'valeur_invalide': 'Valeur refusée.', 'parametre_manquant': 'Réglage manquant.',
    'demande_refusee': 'Demande refusée.', 'aucune_operation': 'Aucune opération en cours.',
    'docker_absent': 'Docker n’est pas installé sur le serveur.', 'ports_illisibles': 'Les ports occupés n’ont pas pu être lus (commande ss).',
    'aucun_port_libre': 'Aucun port local libre trouvé pour DocuSeal.', 'port_pris': 'Le port prévu a été pris entre-temps : préparez de nouveau l’installation.',
    'telechargement_image_echoue': 'L’image officielle de DocuSeal n’a pas pu être téléchargée (réseau ou Docker Hub) : rien n’a été installé.',
    'empreinte_image_differente': 'L’image reçue n’a pas l’empreinte attendue : rien n’a été installé.',
    'empreinte_differente_du_recapitulatif': 'L’empreinte ne correspond pas au récapitulatif : rien n’a été installé. Préparez de nouveau l’installation.',
    'demarrage_docuseal_echoue': 'DocuSeal n’a pas démarré : voir le journal.', 'arret_docuseal_echoue': 'DocuSeal ne s’est pas arrêté : voir le journal.',
    'docuseal_ne_repond_pas': 'DocuSeal a démarré mais ne répond pas sur la boucle locale : voir le journal.',
    'ecoute_non_locale': 'DocuSeal écoutait sur une autre adresse que la boucle locale : il a été arrêté par sécurité.',
    'operation_annulee': 'Opération annulée : ce qui était fait est gardé ; relancez quand vous voulez.',
    'autre_operation_en_cours': 'Une autre opération système (mise à jour) est en cours : réessayez dans quelques minutes.',
    'code_modifiable_par_un_autre_compte': 'Le lanceur de DocuSeal est modifiable par un autre compte que root : opération refusée.',
    'lien_refuse': 'Un lien symbolique a été trouvé à la place d’un fichier attendu : opération refusée.', 'route_inconnue': 'Action inconnue.',
    'role_insuffisant': 'Réservé à l’administrateur.',
}
_RACINE = {}


def message(code):
    code = str(code).split(':')[0]
    if code in MESSAGES:
        return MESSAGES[code]
    try:
        from .erreurs5634 import explain
        return explain(code)
    except Exception:   # noqa: BLE001
        return 'Action impossible.'


def racine():
    """Module ``configure-docuseal-serveur.py`` du dépôt : liste fermée, validation, version figée (rien n'y est exécuté en root)."""
    chemin = ROOT / 'configure-docuseal-serveur.py'
    cle = (str(chemin), chemin.stat().st_mtime_ns)
    if cle not in _RACINE:
        spec = importlib.util.spec_from_file_location('configure_docuseal_serveur56121', str(chemin))
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        _RACINE.clear()
        _RACINE[cle] = m
    return _RACINE[cle]


def type_installation(config=None):
    """« paquet », « conteneur » ou « poste » ; réglable (``docuseal56121_installation``) pour les essais."""
    force = str((config or {}).get('docuseal56121_installation') or '')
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
            exiger(desk.c, 'mise_a_jour', h, finalite='installation_docuseal_serveur', local=False)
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
                                               'finalites': ['installation_docuseal_serveur'], 'categories': []}, acteur)
    except Exception:   # noqa: BLE001 — commodité ; la politique des données reste appliquée
        pass


def _vrai(v):
    return v is True or str(v).strip().lower() in ('1', 'true', 'on', 'oui')


def _normaliser(data):
    out = {'action': data.get('action')}
    R = racine()
    for nom in R.PARAMETRES_ACTION.get(data.get('action'), ()):
        if nom not in data or data[nom] in (None, ''):
            continue
        v = data[nom]
        if R.PARAMETRES[nom] == 'bool':
            v = _vrai(v)
        out[nom] = v.strip() if isinstance(v, str) else v
    return out


def demander(desk, acteur, data):
    ok, code = disponible(desk)
    if not ok:
        raise Stop(code)
    data = data if isinstance(data, dict) else {}
    R = racine()
    if data.get('action') == 'desinstaller':
        if not _vrai(data.get('confirmer')):
            raise Stop('confirmation_requise')
        if _vrai(data.get('supprimer_donnees')) and not _vrai(data.get('confirmer_donnees')):
            raise Stop('confirmation_donnees_requise')
    if data.get('action') in ACTIONS_RESEAU and not R.empreinte_relevee():
        raise Stop('empreinte_a_relever')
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
        if recap.get('empreinte') != demande['empreinte'] or recap.get('version') != R.VERSION_DOCUSEAL:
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
    desk.audit('docuseal56121_demande', {'action': action, 'exposition': demande.get('exposition', ''), 'par': str(acteur)[:120]})
    textes = {'preparer': 'Récapitulatif demandé : le serveur vérifie Docker, le port local, la mémoire et l’espace disque (rien n’est téléchargé ni installé).',
              'installer': 'Installation demandée : le serveur télécharge l’image officielle, vérifie son empreinte et démarre DocuSeal.',
              'mettre_a_jour': 'Mise à jour demandée.', 'regler': 'Changement d’exposition demandé (DocuSeal redémarre).',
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
    desk.audit('docuseal56121_annulation', {'par': str(acteur)[:120]})
    return {'ok': True, 'message': 'Annulation demandée : le serveur s’arrête à la fin de l’étape en cours.'}


def relier(desk, acteur, data):
    """Fiche de connexion DocuSeal renseignée (adresse locale, adresse publique, clé d'API au coffre), puis test neutre."""
    from . import connexions5652 as cx
    etat = lire_etat(desk)
    if not etat.get('installe') or not etat.get('adresse'):
        raise Stop('docuseal_non_installe')
    cle = str((data or {}).get('jeton') or '').strip()
    cx.ensure_schema(desk)
    deja = desk.db.execute("SELECT id FROM connexions5652 WHERE provider='docuseal' AND owner='cabinet'").fetchone()
    if not cle and not deja:
        raise Stop('cle_api_requise')
    corps = {'provider': 'docuseal', 'portee': 'cabinet', 'adresse': etat['adresse'], 'adresse_publique': etat.get('adresse_publique') or '',
             'cap_signature_send_approved': True}
    if cle:
        corps['jeton'] = cle
    vue = cx.save(desk, acteur, 'administrateur', corps)
    try:   # registre des prestataires : instance auto-hébergée du cabinet, admise (comme SearXNG relié)
        from .data_policy5689 import REGION_CABINET, _ouvrir, enregistrer_prestataire
        db = _ouvrir(desk.c['state_dir'])
        try:
            ligne = db.execute("SELECT revision FROM prestataires5689 WHERE id='docuseal'").fetchone()
        finally:
            db.close()
        enregistrer_prestataire(desk, {'id': 'docuseal', 'nom': 'DocuSeal (serveur du cabinet)', 'hote': '127.0.0.1', 'nature': 'auto_heberge', 'public': False,
                                       'admis': True, 'region_inference': REGION_CABINET, 'region_stockage': REGION_CABINET, 'finalites': ['document_tiers'],
                                       'categories': [], 'version': ligne['revision'] if ligne is not None else None}, acteur)
    except Exception:   # noqa: BLE001 — commodité ; la politique des données reste appliquée à chaque envoi
        pass
    test = cx.test(desk, acteur, 'administrateur', vue['id'])
    return {'ok': bool(test.get('ok')), 'message': 'Fiche DocuSeal renseignée (%s). %s' % (
        etat['adresse'], 'Test réussi : DocuSeal est proposé sur la page « Signature électronique ».' if test.get('ok') else
        'Test en échec : vérifiez la clé d’API dans la fiche DocuSeal.')}


def api(desk, route, data, acteur):
    data = data if isinstance(data, dict) else {}
    if route == 'admin/docuseal/demander':
        return demander(desk, acteur, data)
    if route == 'admin/docuseal/annuler':
        return annuler(desk, acteur)
    if route == 'admin/docuseal/relier':
        return relier(desk, acteur, data)
    if route == 'admin/docuseal/etat':
        etat = lire_etat(desk)
        der = etat.get('derniere_action') or {}
        texte = 'État relu.'
        if der:
            texte = 'Dernière opération : %s, %s.' % (LIBELLES_ACTION.get(der.get('action'), der.get('action') or ''), ETATS_OPERATION.get(der.get('etat'), der.get('etat') or ''))
        return {'ok': True, 'message': texte}
    raise Stop('route_inconnue')


# ================================================================================================ écran
def _form(route, corps, bouton, classe='', ident='', confirmer=''):
    return ('<form class="m5-form sg121-form" data-api="m56121/signature/%s" data-reload%s%s>%s<button type="submit" class="ax-btn %s">%s</button>'
            '<p class="m5-status" role="status" aria-live="polite"></p></form>') % (
        e(route, quote=True), (' id="%s"' % e(ident, quote=True)) if ident else '', (' data-confirm="%s"' % e(confirmer, quote=True)) if confirmer else '',
        corps, e(classe, quote=True), e(bouton))


def _action(action, corps=''):
    return '<input type="hidden" name="action" value="%s">%s' % (e(action, quote=True), corps)


def _octets(n):
    try:
        n = float(n)
    except (TypeError, ValueError):
        return '—'
    return ('%.1f Go' % (n / 1e9)).replace('.', ',') if n >= 1e9 else '%.0f Mo' % (n / 1e6)


def _exposition(choix='boucle', publique=''):
    return ('<fieldset><legend>Exposition</legend>'
            '<label class="f5632-check"><input type="radio" name="exposition" value="boucle"%s> Boucle locale seulement (essais : les signataires '
            'extérieurs ne peuvent pas ouvrir les liens)</label>'
            '<label class="f5632-check"><input type="radio" name="exposition" value="mandataire"%s> Publiée par le mandataire du cabinet (https)</label>'
            '<label>Adresse publique (mandataire)<input name="adresse_publique" value="%s" placeholder="https://signature.example.test" maxlength="253"></label>'
            '</fieldset>') % (' checked' if choix != 'mandataire' else '', ' checked' if choix == 'mandataire' else '', e(publique or '', quote=True))


def _recapitulatif_html(recap):
    lignes = [('Version', 'DocuSeal %s — %s' % (recap.get('version'), racine().LICENCE)),
              ('Image officielle', str(recap.get('image') or '')),
              ('Empreinte attendue', ('sha256:%s — %s ; vérifiée par Docker au téléchargement, puis relue' % (recap.get('empreinte'), recap.get('releve') or ''))
               if recap.get('empreinte') else 'à relever : installation refusée'),
              ('Téléchargement', 'environ %s (compressé)' % _octets(recap.get('taille_estimee'))),
              ('Mémoire', 'conteneur borné à %s ; mémoire du serveur : %s%s' % (recap.get('memoire_conteneur') or '2g', _octets(recap.get('memoire')),
                                                                               '' if recap.get('memoire_suffisante', True) else ' — moins de 2 Go : déconseillé')),
              ('Espace disque libre', _octets(recap.get('disque_libre')) + ('' if recap.get('disque_suffisant', True) else ' — insuffisant (3 Go conseillés)')),
              ('Adresse locale', '%s (boucle locale seulement)' % (recap.get('adresse') or '')),
              ('Exposition', 'mandataire du cabinet : %s' % recap.get('adresse_publique') if recap.get('exposition') == 'mandataire' else 'boucle locale seulement'),
              ('Données', '%s (documents signés, journaux d’audit ; gardées à la désinstallation)' % (recap.get('donnees') or '')),
              ('Docker', str(recap.get('docker') or '—')), ('Durée estimée', 'environ %s minutes' % (recap.get('duree_estimee_min') or 10))]
    corps = ''.join('<tr><th scope="row">%s</th><td>%s</td></tr>' % (e(a), e(str(b))) for a, b in lignes)
    mand = ('<details><summary>Exemple de configuration du mandataire (à appliquer par l’administrateur)</summary><pre>%s</pre></details>' % e(recap['mandataire'])
            if recap.get('mandataire') else '')
    return ('<div class="table"><table class="vf-table sg121-recap"><caption>Récapitulatif (rien n’a encore été installé)</caption><tbody>%s</tbody></table></div>%s'
            % (corps, mand))


def _journal_html(der):
    if not der:
        return ''
    etapes = ''.join('<li>%s</li>' % e(x) for x in (der.get('etapes') or [])[-30:])
    tete = 'Dernière opération : %s — %s' % (LIBELLES_ACTION.get(der.get('action'), der.get('action') or ''), ETATS_OPERATION.get(der.get('etat'), der.get('etat') or ''))
    motif = '<p class="ax-alert" role="status">%s</p>' % e(message(der['motif'])) if der.get('motif') else ''
    return '<details class="sg121-journal"%s><summary>%s</summary>%s<ol>%s</ol></details>' % (
        ' open' if der.get('etat') in ('en_cours', 'echec', 'refusee') else '', e(tete), motif, etapes)


def section_html(desk):
    """Bloc « DocuSeal sur ce serveur » (aucun appel réseau, aucune écriture)."""
    titre = '<h3>DocuSeal sur ce serveur (signatures courantes, installation en quelques clics)</h3>'
    ok, code = disponible(desk)
    if not ok:
        return '<section class="sg121-serveur" id="sg121-docuseal" data-sg121-installation="%s">%s<p class="cx52-note">%s</p></section>' % (
            e(code, quote=True), titre, e(message(code)))
    try:
        etat = lire_etat(desk)
    except Stop as ex:
        return '<section class="sg121-serveur" id="sg121-docuseal">%s<p class="ax-alert" role="status">%s</p></section>' % (titre, e(message(ex)))
    R = racine()
    installe = bool(etat.get('installe'))
    lignes = [('État', ETATS.get(etat.get('service') or 'absent', 'Non installé')), ('Version', etat.get('version') or '—'),
              ('Adresse locale', etat.get('adresse') or '—'), ('Adresse publique', etat.get('adresse_publique') or '—')]
    tableau = ''.join('<tr><th scope="row">%s</th><td>%s</td></tr>' % (e(a), e(str(b))) for a, b in lignes)
    recap = etat.get('recapitulatif') or {}
    blocs = []
    if en_cours(desk, etat):
        blocs.append('<p class="cx52-note" role="status">Opération en cours sur le serveur.</p>' + _form('admin/docuseal/annuler', '', 'Annuler', 'ghost'))
    elif not installe:
        blocs.append(_form('admin/docuseal/demander', _action('preparer', _exposition(recap.get('exposition') or 'boucle', recap.get('adresse_publique') or '')),
                           'Préparer l’installation', 'ghost', ident='sg121-ds-preparer'))
        if recap and recap.get('version') == R.VERSION_DOCUSEAL:
            if recap.get('empreinte'):
                cache = ('<input type="hidden" name="empreinte" value="%s"><input type="hidden" name="exposition" value="%s">'
                         '<input type="hidden" name="adresse_publique" value="%s">') % (e(recap['empreinte'], quote=True), e(recap.get('exposition') or 'boucle', quote=True),
                                                                                       e(recap.get('adresse_publique') or '', quote=True))
                blocs.append(_recapitulatif_html(recap) + _form('admin/docuseal/demander', _action('installer', cache), 'Installer', '', ident='sg121-ds-installer'))
            else:
                blocs.append(_recapitulatif_html(recap) + '<p class="ax-alert" role="status">%s</p>' % e(MESSAGES['empreinte_a_relever']))
    else:
        blocs.append(_form('admin/docuseal/demander', _action('demarrer'), 'Démarrer', 'ghost', ident='sg121-ds-demarrer') +
                     _form('admin/docuseal/demander', _action('arreter'), 'Arrêter', 'ghost', ident='sg121-ds-arreter'))
        blocs.append(_form('admin/docuseal/relier', '<label>Clé d’API créée dans DocuSeal (Réglages › API)<input type="password" name="jeton" autocomplete="off"></label>',
                           'Relier AxiorHub à cette instance (fiche renseignée, puis test)', '', ident='sg121-ds-relier'))
        blocs.append(_form('admin/docuseal/demander', _action('regler', _exposition(etat.get('exposition') or 'boucle', etat.get('adresse_publique') or '')),
                           'Changer l’exposition', 'ghost', ident='sg121-ds-regler'))
        if etat.get('version') != R.VERSION_DOCUSEAL:
            if recap.get('mise_a_jour') and recap.get('version') == R.VERSION_DOCUSEAL and recap.get('empreinte'):
                blocs.append(_recapitulatif_html(recap) + _form('admin/docuseal/demander', _action('mettre_a_jour', '<input type="hidden" name="empreinte" value="%s">'
                                                                                                   % e(recap['empreinte'], quote=True)), 'Mettre à jour', '', ident='sg121-ds-maj'))
            else:
                blocs.append('<p class="cx52-note">Version %s disponible (figée par cette version d’AxiorHub).</p>' % e(R.VERSION_DOCUSEAL) +
                             _form('admin/docuseal/demander', _action('preparer'), 'Préparer la mise à jour', 'ghost', ident='sg121-ds-preparer-maj'))
        blocs.append(_form('admin/docuseal/demander', _action('desinstaller', '<label class="f5632-check"><input type="checkbox" name="confirmer"> Je confirme la '
                           'désinstallation</label><label class="f5632-check"><input type="checkbox" name="supprimer_donnees"> Supprimer aussi les données de DocuSeal '
                           '(documents signés, journaux d’audit), la clé et l’image</label><label class="f5632-check"><input type="checkbox" name="confirmer_donnees"> '
                           'Je sais que la suppression des données est définitive</label>'), 'Désinstaller', 'ghost danger', ident='sg121-ds-desinstaller'))
    blocs.append(_form('admin/docuseal/etat', '', 'Actualiser l’état', 'ghost'))
    aide = ('<p class="cx52-note">Aucune commande à taper : chaque bouton dépose une demande que le serveur applique avec les droits prévus (liste fermée '
            'd’actions). Version figée : DocuSeal %s (AGPL-3.0), image vérifiée par son empreinte. DocuSeal n’écoute que sur la boucle locale du serveur ; '
            'le mandataire du cabinet le publie pour les signataires. Niveau affiché : signature électronique simple.</p>' % e(R.VERSION_DOCUSEAL))
    return ('<section class="sg121-serveur" id="sg121-docuseal" data-sg121-installation="proposee">%s%s<div class="table"><table class="vf-table sg121-etat"><tbody>%s'
            '</tbody></table></div>%s%s</section>' % (titre, aide, tableau, ''.join(blocs), _journal_html(etat.get('derniere_action') or {})))
