"""5.6.120 (lot FO) : carte « Accueil téléphonique » — tout le réglage du téléphone de l'accueil administratif au même endroit.

Retour de l'avocat (2026-12-08) : les réglages de Fonoster existaient (``config567``, groupe « Accueil administratif ») mais repliés et mêlés
à Twilio et WhatsApp ; la carte du moteur y renvoyait par « ci-dessus » ; le jeton de liaison demandait une commande sur le serveur. Cette
carte, composant réutilisable (``carte_html``), est rendue dans Paramètres › Connexions (par ``fonoster56119.section_html``), dans le guide
d'installation (étape « Accueil téléphonique », ``carte_guide``) et sur la page /accueil-administratif (section « Réglages »,
``reglages_accueil``). Elle procède par étapes :

1. moteur : Twilio ou Fonoster (boutons ; le choix est enregistré aussitôt) et activation de l'accueil ;
2. pour Fonoster, la ligne SIP (domaine, proxy facultatif, identifiant, mot de passe : champs masqués, saisis par l'avocat, rangés au
   coffre, jamais réaffichés) avec l'aide « où trouver ces valeurs chez OVH » ; pour Twilio, l'adresse de rappel et l'Auth Token ;
3. « Générer le jeton de liaison » : AxiorHub le crée (64 caractères hexadécimaux, ``secrets``), le range au coffre (``config567.save`` :
   même coffre, même révision que Paramètres) ; il ne s'affiche jamais et n'est jamais journalisé ; l'installation le remet au pont
   (``fonoster_serveur56120``) ;
4. voix et reconnaissance ;
5. « Vérifier l'état » et « Appel d'essai » (``fonoster56119.etat`` et ``essai``, inchangés) ;
6. pont et Fonoster sur le serveur (``fonoster_serveur56120`` ; « Bientôt disponible » tant qu'il n'est pas qualifié).

Les champs de Fonoster ne sont montrés que si Fonoster est choisi, ceux de Twilio que si Twilio l'est (attribut ``hidden``, sans style).
Enregistrement par ``config567.save`` (validation, coffre, révision 409) ; aucun appel réseau au rendu ; secrets jamais renvoyés.
Routes : sous ``/api440/m56119/fonoster/`` (``fonoster56119.api`` y délègue ``ROUTES``), POST, administrateur seulement.
"""
from html import escape as e
import json
from pathlib import Path
import secrets

from .common import Stop

# Réglages de ``config567`` que porte cette carte (ils ne sont plus montrés dans la section repliée « Accueil administratif »).
CLES = ('reception.administrative_scope_approved', 'reception.telephone_enabled', 'reception.moteur', 'reception.twilio_callback_url',
        'reception.twilio_auth_token_file', 'reception.speech_external_approved', 'reception.sip_domaine', 'reception.sip_proxy',
        'reception.sip_identifiant_file', 'reception.sip_mot_de_passe_file', 'reception.fonoster_jeton_file', 'reception.telephone_speech_enabled',
        'reception.speech_notice', 'reception.fonoster_voix', 'reception.fonoster_reconnaissance', 'reception.fonoster_vocal_externe_approuve',
        'reception.fonoster_adresse')
JETON_CLE = 'reception.fonoster_jeton_file'
ROUTES = ('enregistrer', 'moteur', 'jeton', 'installation/etat', 'installation/demander', 'installation/annuler')
ANCRE = 'telephonie56120'
LIEN_OVH = 'https://docs.ovhcloud.com/fr/guides/web-cloud/phone-and-fax/voip/register-sip-softphone'
LIEN_OVH_MDP = 'https://docs.ovhcloud.com/fr/guides/web-cloud/phone-and-fax/voip/modifier-mot-de-passe-ligne-sip'
LIEN_OVH_IP = 'https://docs.ovhcloud.com/fr/guides/web-cloud/phone-and-fax/voip/sip-ip-restriction'
# (clé, libellé, genre, bloc) ; bloc : activation, twilio, sip, voix, voix_twilio, voix_fonoster
CHAMPS = (
    ('reception.administrative_scope_approved', 'Autoriser l’accueil administratif entrant (téléphone et WhatsApp : demandes administratives seulement, aucun conseil juridique)', 'bool', 'activation'),
    ('reception.telephone_enabled', 'Activer l’accueil téléphonique', 'bool', 'activation'),
    ('reception.twilio_callback_url', 'Adresse de rappel Twilio (HTTPS, se termine par /reception567/twilio)', 'url', 'twilio'),
    ('reception.twilio_auth_token_file', 'Auth Token Twilio (vérifie que chaque appel vient de Twilio)', 'secret', 'twilio'),
    ('reception.sip_domaine', 'Domaine de la ligne (« Domain / Registrar » chez OVH)', 'sip_hote', 'sip'),
    ('reception.sip_proxy', 'Proxy sortant (facultatif ; chez OVH, la même valeur que le domaine)', 'sip_hote', 'sip'),
    ('reception.sip_identifiant_file', 'Identifiant de la ligne (« Identifiant » chez OVH)', 'secret', 'sip'),
    ('reception.sip_mot_de_passe_file', 'Mot de passe SIP de la ligne', 'secret', 'sip'),
    ('reception.telephone_speech_enabled', 'Accueil conversationnel : l’appelant parle (motifs fermés, deux questions au plus) ; décoché : clavier seulement', 'bool', 'voix'),
    ('reception.speech_notice', 'Annonce lue à l’appelant avant toute écoute (facultative, une phrase par ligne ; texte sous votre responsabilité)', 'lines', 'voix'),
    ('reception.speech_external_approved', 'J’accepte que la voix de l’appelant soit transcrite par Twilio (service externe payant)', 'bool', 'voix_twilio'),
    ('reception.fonoster_voix', 'Voix de l’accueil (voix Piper installée sur le serveur)', 'fonoster_voix', 'voix_fonoster'),
    ('reception.fonoster_reconnaissance', 'Reconnaissance de la parole', 'fonoster_reconnaissance', 'voix_fonoster'),
    ('reception.fonoster_vocal_externe_approuve', 'J’accepte qu’un service vocal externe configuré dans Fonoster transcrive ou lise les appels (prestataire à admettre au registre)', 'bool', 'voix_fonoster'),
    ('reception.fonoster_adresse', 'Adresse locale de Fonoster sur le serveur (par exemple http://127.0.0.1:8450 ; jamais une adresse publique)', 'fonoster_adresse', 'voix_fonoster'),
)
SAISIES = {c for c, _l, _g, _b in CHAMPS}
GENRES = {c: g for c, _l, g, _b in CHAMPS}
MESSAGES = {
    'role_insuffisant': 'Réservé à l’administrateur.',
    'introuvable': 'Action inconnue.',
    'requete_trop_longue': 'Demande trop longue.',
    'configuration_modifiee_recharger': 'La configuration a été modifiée par un autre écran depuis l’affichage : rechargez la page, puis recommencez.',
    'reglage_inconnu': 'Réglage inconnu pour l’accueil téléphonique.',
    'aucun_changement': 'Aucun changement à enregistrer.',
    'jeton_deja_present': 'Un jeton de liaison est déjà enregistré : confirmez pour le remplacer (le pont devra recevoir le nouveau).',
    'configuration_non_inscriptible': 'La configuration du serveur n’est pas modifiable par l’interface : voir l’aide de la mise en service.',
    'moteur_reception_invalide': 'Moteur téléphonique inconnu : choisissez Twilio ou Fonoster.',
    'secret_invalide': 'Valeur secrète refusée (une seule ligne, 4 096 caractères au plus).',
    'hote_sip_invalide': 'Nom du serveur SIP invalide (nom d’hôte seul, sans « sip: », sans port ni chemin).',
    'adresse_fonoster_non_locale': 'Fonoster doit être joint à une adresse locale du serveur du cabinet (boucle locale, réseau privé ou service Docker).',
    'https_obligatoire': 'L’adresse de rappel Twilio doit commencer par https://.',
    'url_connexion_invalide': 'Adresse invalide.',
    'reglage_booleen_invalide': 'Case à cocher invalide.',
}
STATUTS = {'role_insuffisant': '403 Forbidden', 'introuvable': '404 Not Found', 'configuration_modifiee_recharger': '409 Conflict',
           'jeton_deja_present': '409 Conflict', 'requete_trop_longue': '413 Payload Too Large'}


def message(code):
    code = str(code).split(':')[0]
    if code in MESSAGES:
        return MESSAGES[code]
    from . import fonoster56119, fonoster_serveur56120
    if code in fonoster56119.MESSAGES:
        return fonoster56119.MESSAGES[code]
    if code in fonoster_serveur56120.MESSAGES:
        return fonoster_serveur56120.MESSAGES[code]
    try:
        from .web440 import human
        return human(code)
    except Exception:   # noqa: BLE001
        return 'Opération refusée.'


# ================================================================================================ lecture
def _cfg(desk):
    return desk.c.get('reception') or {}


def _secret_present(cfg, cle):
    from .fonoster56119 import _secret
    return bool(_secret(cfg, cle.split('.', 1)[1]))


def revision(desk, env=None):
    """Révision publiée de la configuration (fichier lu si l'adresse est connue) : un enregistrement avec une révision dépassée répond 409."""
    try:
        from .config567 import _path, _read_text
        chemin = _path(env) if (env or {}).get('axiorhub.config_path') else Path(desk.c['_path'])
        return int(json.loads(_read_text(chemin)).get('config_revision567', 0))
    except Exception:   # noqa: BLE001
        return int(desk.c.get('config_revision567', 0) or 0)


def resume(desk):
    """État affiché en tête de la carte (aucun secret, aucun appel réseau)."""
    from .fonoster56119 import moteur
    cfg = _cfg(desk)
    return {'moteur': moteur(cfg), 'active': bool(cfg.get('telephone_enabled') and cfg.get('administrative_scope_approved')),
            'jeton': _secret_present(cfg, JETON_CLE),
            'sip': bool(cfg.get('sip_domaine') and _secret_present(cfg, 'reception.sip_identifiant_file')
                        and _secret_present(cfg, 'reception.sip_mot_de_passe_file'))}


# ================================================================================================ écran
def _champ(desk, cle, libelle, genre):
    cfg = _cfg(desk)
    nom = cle.split('.', 1)[1]
    valeur = cfg.get(nom)
    ident = 't120-' + nom.replace('_', '-')
    attrs = ' id="%s" data-t120="%s"' % (ident, e(cle, quote=True))
    if genre == 'bool':
        return '<label class="t120-case"><input type="checkbox"%s%s> %s</label>' % (attrs, ' checked' if valeur else '', e(libelle))
    if genre == 'secret':
        present = _secret_present(cfg, cle)
        indice = 'Enregistré ; laisser vide pour le conserver' if present else 'À saisir'
        return ('<div class="t120-champ"><label for="%s">%s</label><input type="password" autocomplete="new-password" spellcheck="false"%s '
                'placeholder="%s" data-t120-secret="1"><small class="ax-muted" data-t120-etat-secret="%s">%s</small></div>') % (
            ident, e(libelle), attrs, e(indice, quote=True), e(cle, quote=True), 'Enregistré (jamais réaffiché).' if present else 'Non enregistré.')
    if genre in ('fonoster_voix', 'fonoster_reconnaissance'):
        from .fonoster56119 import options
        defaut = 'fr-femme' if genre == 'fonoster_voix' else 'locale'
        choix = ''.join('<option value="%s"%s>%s</option>' % (e(v, quote=True), ' selected' if str(valeur or defaut) == v else '', e(l))
                        for v, l in options(genre))
        return '<div class="t120-champ"><label for="%s">%s</label><select%s>%s</select></div>' % (ident, e(libelle), attrs, choix)
    if genre == 'lines':
        texte = '\n'.join(valeur or []) if isinstance(valeur, list) else str(valeur or '')
        return ('<div class="t120-champ"><label for="%s">%s</label><textarea rows="3" data-no-dictation%s>%s</textarea></div>'
                % (ident, e(libelle), attrs, e(texte)))
    texte = '' if valeur is None or 'example.com' in str(valeur) else str(valeur)
    return '<div class="t120-champ"><label for="%s">%s</label><input type="text" spellcheck="false"%s value="%s"></div>' % (
        ident, e(libelle), attrs, e(texte, quote=True))


def _bloc(desk, bloc):
    return ''.join(_champ(desk, c, l, g) for c, l, g, b in CHAMPS if b == bloc)


def _aide_ovh():
    """Où trouver les valeurs de la ligne chez OVH (documentation officielle d'OVHcloud, guides mis à jour le 18 novembre 2026)."""
    return ('<details class="t120-aide"><summary>Où trouver ces valeurs chez OVH</summary><ol>'
            '<li>Console OVHcloud : « Web Cloud » › « Téléphonie », puis votre ligne SIP ; onglet « Paramètres de ligne », section « Informations SIP ».</li>'
            '<li><strong>Identifiant</strong> : la valeur « Identifiant » (le numéro de la ligne au format international).</li>'
            '<li><strong>Domaine</strong> : la valeur « Domain / Registrar » ; OVH indique la même valeur pour le proxy sortant.</li>'
            '<li><strong>Mot de passe SIP</strong> : « Informations SIP » › « Mot de passe » › « Modifier le mot de passe ». Il est distinct du mot de '
            'passe de votre espace client.</li>'
            '<li>Une ligne fournie avec un téléphone OVHcloud ne peut pas être utilisée ainsi : il faut une ligne SIP sans téléphone.</li>'
            '<li>Sécurité : « Sécurité et blocage » › « Ajouter une restriction IP » ; indiquez l’adresse publique du serveur du cabinet.</li>'
            '</ol><p class="ax-muted">Guides d’OVHcloud : <a href="%s" target="_blank" rel="noopener noreferrer">configuration d’une ligne SIP</a>, '
            '<a href="%s" target="_blank" rel="noopener noreferrer">mot de passe SIP</a>, <a href="%s" target="_blank" rel="noopener noreferrer">'
            'restriction IP</a>.</p></details>') % (e(LIEN_OVH, quote=True), e(LIEN_OVH_MDP, quote=True), e(LIEN_OVH_IP, quote=True))


def _etat_tableau(r):
    from .fonoster56119 import MOTEURS
    lignes = (('Moteur choisi', dict(MOTEURS)[r['moteur']], ''), ('Accueil téléphonique', 'activé' if r['active'] else 'désactivé', ''),
              ('Jeton de liaison', 'enregistré' if r['jeton'] else 'non enregistré', ' id="t120-etat-jeton" data-t120-pour="fonoster"'),
              ('Ligne SIP', 'renseignée' if r['sip'] else 'à renseigner', ' data-t120-pour="fonoster"'),
              ('État de Fonoster', 'non vérifié', ' data-t120-pour="fonoster"'))
    return ''.join('<tr%s><th scope="row">%s</th><td%s>%s</td></tr>' % (
        attrs if r['moteur'] == 'fonoster' or not attrs else attrs + ' hidden', e(a),
        ' id="f119-joignable" data-etat="inconnu"' if a == 'État de Fonoster' else '', e(b)) for a, b, attrs in lignes)


def carte_html(desk, prefix, role='', contexte='parametres', env=None):
    """Composant « Accueil téléphonique » (Paramètres, guide, page /accueil-administratif). ``contexte='guide'`` : les champs de Twilio
    restent ceux du formulaire du guide (la carte les masque ou les montre selon le moteur)."""
    from .fonoster56119 import TEXTE_ECRAN, NUMERO_BANC, masquer
    tete = '<section class="ax-card t120" id="%s" data-contexte="%s"><h2>Accueil téléphonique</h2>' % (ANCRE, e(contexte, quote=True))
    if role != 'administrateur':
        return tete + '<p class="ax-alert" role="status">Réservé à l’administrateur.</p></section>'
    r = resume(desk)
    fon = r['moteur'] == 'fonoster'

    def cache(pour):
        return '' if (pour == 'fonoster') == fon else ' hidden'
    bouton = lambda m, l: '<button type="button" class="ax-btn t120-moteur" data-t120-moteur="%s" aria-pressed="%s">%s</button>' % (
        m, 'true' if r['moteur'] == m else 'false', e(l))
    twilio = '' if contexte == 'guide' else (
        '<div class="t120-bloc" data-t120-pour="twilio"%s><h3>2. Twilio</h3><p class="ax-muted">Dans la console Twilio : numéro › Voice › « A call '
        'comes in » = l’adresse de rappel ci-dessous.</p>%s</div>') % (cache('twilio'), _bloc(desk, 'twilio'))
    html = tete + (
        '<p class="ax-muted">Tout l’accueil téléphonique se règle ici, étape par étape. Les identifiants et le jeton sont rangés au coffre et ne '
        'sont jamais réaffichés.</p>'
        '<div class="table"><table class="t120-etat"><tbody>%s</tbody></table></div>'
        '<div class="t120-bloc"><h3>1. Moteur téléphonique</h3><p class="t120-choix" role="group" aria-label="Moteur téléphonique">%s %s</p>'
        '<p class="ax-muted"><strong>%s</strong> Twilio reste le moteur par défaut et le repli ; avec Fonoster, l’accueil tourne sur le serveur du '
        'cabinet et aucun appel n’est enregistré.</p>%s</div>%s'
        '<div class="t120-bloc" data-t120-pour="fonoster"%s><h3>2. Ligne SIP</h3><p class="ax-muted">Saisissez les valeurs de votre ligne '
        '(opérateur SIP, par exemple OVH). Elles sont rangées au coffre et ne sont jamais réaffichées.</p>%s%s</div>'
        '<div class="t120-bloc" data-t120-pour="fonoster"%s><h3>3. Jeton de liaison</h3><p class="ax-muted">Le jeton relie le pont du serveur à '
        'AxiorHub : chaque événement d’appel est signé avec lui. AxiorHub le crée et le range au coffre ; il ne s’affiche jamais et '
        'l’installation sur le serveur le remet au pont : rien à copier.</p><p><span id="t120-jeton-etat" data-present="%s">%s</span></p>'
        '<p class="p5621-links"><button type="button" class="ax-btn" data-t120-jeton="1">%s</button></p></div>'
        '<div class="t120-bloc"><h3 data-t120-titre-voix>%s</h3>%s<div data-t120-pour="twilio"%s>%s</div>'
        '<div data-t120-pour="fonoster"%s>%s</div></div>'
        '<p class="p5621-links"><button type="button" class="ax-btn" data-t120-enregistrer="1">Enregistrer l’accueil téléphonique</button></p>'
        '<p class="t120-statut" id="t120-statut" role="status" aria-live="polite"></p>'
        '<div class="t120-bloc" data-t120-pour="fonoster"%s><h3>5. Vérifier</h3><p class="p5621-links"><button type="button" class="ax-btn ghost" '
        'data-f119="etat">Vérifier l’état de Fonoster</button> <button type="button" class="ax-btn" data-f119="essai">Appel d’essai</button></p>'
        '<p class="ax-muted">L’appel d’essai est simulé depuis un numéro fictif du banc (%s) : aucun appel réel, aucune tâche créée.</p>'
        '<div id="f119-resultat" aria-live="polite"></div></div>%s'
        '<script defer src="%s"></script></section>') % (
        _etat_tableau(r), bouton('twilio', 'Twilio Voice'), bouton('fonoster', 'Fonoster (serveur du cabinet)'), e(TEXTE_ECRAN),
        _bloc(desk, 'activation'), twilio, cache('fonoster'), _bloc(desk, 'sip'), _aide_ovh(), cache('fonoster'),
        'oui' if r['jeton'] else 'non', 'Jeton enregistré au coffre.' if r['jeton'] else 'Aucun jeton enregistré.',
        'Générer un nouveau jeton de liaison' if r['jeton'] else 'Générer le jeton de liaison',
        '4. Voix et reconnaissance' if fon else '3. Voix et annonce', _bloc(desk, 'voix'), cache('twilio'), _bloc(desk, 'voix_twilio'),
        cache('fonoster'), _bloc(desk, 'voix_fonoster'), cache('fonoster'), e(masquer(NUMERO_BANC)), _installation(desk, prefix, fon),
        e(prefix + '/static/v56119-fonoster.js', quote=True))
    return html.replace('<section class="ax-card t120"', '<section class="ax-card t120" data-revision="%d" data-moteur="%s"' % (
        revision(desk, env), r['moteur']), 1)


def _installation(desk, prefix, fon):
    try:
        from .fonoster_serveur56120 import section_html
        html = section_html(desk, prefix)
    except Exception:   # noqa: BLE001 — la carte reste utilisable ; l'absence est dite
        html = ('<div class="t120-bloc" data-t120-pour="fonoster"><h3>6. Pont et Fonoster sur le serveur</h3><p class="ax-alert" role="status">'
                'Section indisponible pour le moment.</p></div>')
    return html if fon else html.replace('data-t120-pour="fonoster"', 'data-t120-pour="fonoster" hidden', 1)


def carte_guide(desk, env, prefix, admin=False):
    """Guide d'installation, étape « Accueil téléphonique » : la même carte (``guide5631.CARTES['telephonie']``)."""
    return carte_html(desk, prefix, 'administrateur' if admin else '', contexte='guide', env=env)


def reglages_accueil(desk, prefix, role, env=None):
    """Page /accueil-administratif : section « Réglages » (administrateur seulement ; rien pour les autres comptes)."""
    if role != 'administrateur':
        return ''
    return '<section class="t120-reglages" id="reglages-accueil"><h2>Réglages</h2>%s</section>' % carte_html(desk, prefix, role, 'accueil', env)


# ================================================================================================ écritures
def _enregistrer_config(desk, env, rev, valeurs, acteur, nature):
    from .config567 import save
    try:
        out = save(desk, {'revision': rev, 'values': valeurs}, env)
    except Stop:
        raise
    desk.audit('telephonie56120_' + nature, {'champs': sorted(valeurs), 'par': str(acteur)[:120]})   # noms des champs seulement
    return out


def _revision_demandee(data):
    try:
        return int(data.get('revision'))
    except (TypeError, ValueError):
        raise Stop('configuration_modifiee_recharger') from None


def enregistrer(desk, env, acteur, data):
    """Champs de la carte : seulement ceux de ``CHAMPS`` ; un secret vide conserve le secret ; jamais le jeton (généré, pas saisi)."""
    valeurs = data.get('valeurs')
    if not isinstance(valeurs, dict) or any(k not in SAISIES for k in valeurs):
        raise Stop('reglage_inconnu')
    propres = {}
    for cle, valeur in valeurs.items():
        genre = GENRES[cle]
        if genre == 'secret':
            if str(valeur or '').strip():
                propres[cle] = str(valeur)
            continue
        if genre == 'bool':
            propres[cle] = valeur is True
        elif genre == 'lines':
            propres[cle] = [x.strip() for x in str(valeur or '').splitlines() if x.strip()][:20]
        else:
            propres[cle] = str(valeur or '').strip()
    if not propres:
        raise Stop('aucun_changement')
    out = _enregistrer_config(desk, env, _revision_demandee(data), propres, acteur, 'enregistre')
    return {'ok': True, 'revision': out['revision'], 'message': 'Accueil téléphonique enregistré.',
            'secrets': sorted(k for k in propres if GENRES[k] == 'secret')}


def choisir_moteur(desk, env, acteur, data):
    from .fonoster56119 import valider_reglage
    moteur = valider_reglage('reception_moteur', str(data.get('moteur') or ''))
    out = _enregistrer_config(desk, env, _revision_demandee(data), {'reception.moteur': moteur}, acteur, 'moteur')
    return {'ok': True, 'revision': out['revision'], 'moteur': moteur,
            'message': 'Moteur choisi : Fonoster, sur le serveur du cabinet.' if moteur == 'fonoster' else 'Moteur choisi : Twilio Voice.'}


def generer_jeton(desk, env, acteur, data):
    """Jeton de liaison : 64 caractères hexadécimaux (``secrets.token_hex(32)``), rangé au coffre ; JAMAIS renvoyé, affiché ni journalisé.
    Remplacer un jeton existant demande ``remplacer: true``. Le chemin du coffre (seul) est déposé pour le lanceur root, qui le remettra au pont."""
    cfg = _cfg(desk)
    present = _secret_present(cfg, JETON_CLE)
    if present and data.get('remplacer') is not True:
        raise Stop('jeton_deja_present')
    jeton = secrets.token_hex(32)
    out = _enregistrer_config(desk, env, _revision_demandee(data), {JETON_CLE: jeton}, acteur, 'jeton')
    del jeton
    transmis = False
    try:
        from .config567 import _path, _read_text
        chemin = (json.loads(_read_text(_path(env))).get('reception') or {}).get('fonoster_jeton_file') or ''
        from . import fonoster_serveur56120 as S
        transmis = S.deposer_reference_jeton(desk, chemin)
        if transmis and present and (S.lire_etat(desk) or {}).get('installe') and S.disponible(desk)[0]:
            S.demander(desk, acteur, {'action': 'transmettre_jeton'}, jeton_present=True)
    except Exception:   # noqa: BLE001 — le jeton est au coffre ; la remise au pont se fera à l'installation
        transmis = False
    return {'ok': True, 'revision': out['revision'], 'jeton': 'enregistré', 'remplace': present,
            'message': ('Nouveau jeton de liaison généré et rangé au coffre (jamais affiché).' if present else
                        'Jeton de liaison généré et rangé au coffre (jamais affiché).') +
                       ' L’installation sur le serveur le remet au pont : rien à copier.'}


# ================================================================================================ API
def api(env, desk, auth, route, data, acteur):
    """Routes de la carte (appelées par ``fonoster56119.api`` après le contrôle du rôle et du jeton CSRF)."""
    from . import fonoster_serveur56120 as S
    if route == 'enregistrer':
        return enregistrer(desk, env, acteur, data)
    if route == 'moteur':
        return choisir_moteur(desk, env, acteur, data)
    if route == 'jeton':
        return generer_jeton(desk, env, acteur, data)
    if route == 'installation/etat':
        return S.etat_ecran(desk)
    if route == 'installation/demander':
        return S.demander(desk, acteur, data, jeton_present=_secret_present(_cfg(desk), JETON_CLE))
    if route == 'installation/annuler':
        return S.annuler(desk)
    raise Stop('introuvable')


def renvoi_html(prefix):
    """Ligne affichée dans la section repliée « Accueil administratif » de Paramètres › Connexions (lien direct vers la carte)."""
    return ('<p class="ax-muted cfg567-help t120-renvoi">Le téléphone (moteur Twilio ou Fonoster, ligne SIP, jeton de liaison, voix) et '
            'l’autorisation de l’accueil administratif se règlent dans la carte <a href="%s">Accueil téléphonique</a>.</p>'
            % e(prefix + '/parametres?rubrique=connexions#' + ANCRE, quote=True))
