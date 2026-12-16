"""5.6.120 (lot AV) : l'avatar sur la page Aujourd'hui, pour parler à l'assistant (demande de l'avocat du 2026-12-08).

Une carte grise, de même style que la carte météo et à côté d'elle (en-tête d'Aujourd'hui, zone ``avatar`` de la grille), montre l'avatar
choisi par la personne (galerie de la 5.6.117 : ``avatars56117``, robot par défaut) et son prénom.

- **Clic sur l'avatar** (bouton natif : Entrée et Espace au clavier) : la conversation vocale existante (``v568.js``, même dictée locale, mêmes
  droits, même voix, même ``purpose='voice_conversation'``) démarre **sans ouvrir la fenêtre flottante** ; l'avatar dit « Bonjour » ou
  « Bonsoir » selon l'heure du compte, puis « sur quel dossier ou quelle question voulez-vous travailler ? », et le micro écoute.
  **Second clic** : conversation arrêtée, micro coupé. Aucun démarrage automatique du micro : seul un geste de la personne l'ouvre.
- **Témoin** en haut à droite : micro barré et diode rouge, « Micro coupé » ; micro et diode verte, « À l'écoute » (écoute ou parole). Le texte
  et la forme de l'icône disent l'état : jamais la couleur seule.
- **« + »** en bas à droite : ouvre la fenêtre flottante de la conversation vocale (fil, transcription), sans redémarrer le micro.
- La conversation démarrée par la carte est en mode « discussion » (réponses seulement, aucune mission préparée, aucune action sans
  validation) ; le mode « IA locale uniquement », la pause de l'IA et la politique des données s'appliquent comme pour la conversation du volet.
- La carte se masque dans « Options d'accueil » (préférence propre au compte ``avatar_accueil_masque``, comme la météo) ; masquée : rien.
- « Aucun avatar » choisi : une carte discrète « Choisir un avatar » mène au réglage (Paramètres › Voix).
- Conversation vocale indisponible (dictée locale absente, micro refusé ou absent) : la carte le dit, diode rouge (``v56120-avatar.js``).

Ici seulement le rendu (aucune requête, aucun modèle, aucune écriture) ; la préférence passe par la route existante ``accueil/options``.
"""
from html import escape as e

SCRIPT = 'v56120-avatar.js'
REGLAGE = '/parametres?rubrique=voix#v94-voix'
# Textes de la carte, en français : la page est traduite à la sortie (``ecrans5632``) ; les phrases dites à voix haute sont posées dans des
# éléments cachés pour être traduites de la même façon, puis lues par le script (jamais écrites dans le script).
PHRASES = (('bonjour', 'Bonjour'), ('bonsoir', 'Bonsoir'), ('question', 'sur quel dossier ou quelle question voulez-vous travailler ?'))
MESSAGES = {
    'repos': 'Cliquez sur l’avatar pour lui parler.',
    'masquer': 'Afficher la carte de l’avatar',
    'choisir': 'Choisir un avatar',
    'choisir_aide': 'pour parler à l’assistant depuis cette page',
    'parler': 'Parler à l’assistant (conversation vocale)',
    'ouvrir': 'Ouvrir la conversation vocale en fenêtre',
    'sous_titre': 'Assistant vocal',
    'micro': 'Couper ou reprendre l’écoute (la demande en cours se poursuit)',
    'coupe': 'Micro coupé',
    'ecoute': 'À l’écoute',
}
# Micro (dessin simple, trait de la couleur du texte) ; barré quand la conversation est arrêtée
_MICRO = ('<svg class="f120-av-micro" viewBox="0 0 16 16" width="16" height="16" aria-hidden="true" focusable="false">'
          '<rect x="5.5" y="1.5" width="5" height="8" rx="2.5" fill="none" stroke="currentColor" stroke-width="1.4"/>'
          '<path d="M3.5 7.5a4.5 4.5 0 0 0 9 0M8 12v2.5M5.5 14.5h5" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/>'
          '<path class="f120-av-barre" d="M2.5 2.5l11 11" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/></svg>')


def masquee(desk, owner):
    from .assistant567 import profile
    return bool(profile(desk, owner).get('avatar_accueil_masque'))


def avatar_du_compte(desk, owner):
    """(clé effective, prénom, version de « Mon image ») ; clé « aucun » si la personne a choisi « Aucun avatar »."""
    from . import avatars56117
    from .assistant567 import profile
    profil = profile(desk, owner)
    image = avatars56117.meta(desk, owner)
    cle = avatars56117.effectif(str(profil.get('avatar') or ''), bool(image))
    if cle == 'aucun':
        return 'aucun', '', 0
    return cle, avatars56117.prenoms(profil)[cle], int(image['version']) if (image and cle == avatars56117.MON_IMAGE) else 0


def option_html(desk, owner):
    """Case de « Options d'accueil » (formulaire ``data-f96-options`` de ``accueil_web5696``)."""
    return '<label class="f96-case"><input type="checkbox" name="avatar_visible"%s> %s</label>' % (
        '' if masquee(desk, owner) else ' checked', e(MESSAGES['masquer']))


def carte_html(desk, owner, role, prefix):
    """Carte de l'en-tête d'Aujourd'hui (vide si masquée par la personne). Une erreur ne cache jamais la page : rien n'est alors rendu."""
    if masquee(desk, owner):
        return ''
    cle, prenom, version = avatar_du_compte(desk, owner)
    if cle == 'aucun':
        return ('<div class="f120-avatar f120-avatar-off" data-f120-avatar="choisir"><a href="%s">%s</a> <span class="f120-av-aide">%s</span></div>') % (
            e(prefix + REGLAGE, quote=True), e(MESSAGES['choisir']), e(MESSAGES['choisir_aide']))
    from . import avatars56117
    apercu = ''
    if cle in avatars56117.IMAGES:      # image livrée : visible tout de suite (le script la remplace par le portrait animé)
        apercu = '<img src="%s" alt="" width="160" height="160" decoding="async">' % e('%s/static/avatars117/%s-160.webp' % (prefix, avatars56117.IMAGES[cle]), quote=True)
    phrases = ''.join('<span hidden data-f120-phrase="%s">%s</span>' % (k, e(v)) for k, v in PHRASES)
    # 5.6.121 (lot UI, UI2) : ``data-f121-vivant`` : l'avatar vit aussi au repos (respiration, clignements, regard, geste d'accueil), jamais
    # avec « moins d'animations », suspendu quand l'onglet est caché (``v56120-avatar.js``, ``v56121-aujourdhui.css``)
    return ('<section class="f120-avatar" id="f120-avatar" data-f120-avatar="carte" data-etat="arrete" data-f121-vivant data-cle="%s" data-prenom="%s" data-version="%d" '
            'aria-labelledby="f120-avatar-nom">'
            '<button type="button" class="f120-av-bouton" data-f120-parler aria-pressed="false" aria-describedby="f120-avatar-etat">'
            '<span class="f120-av-portrait" data-f120-portrait aria-hidden="true">%s</span><span class="sr-only">%s</span></button>'
            '<div class="f120-av-corps"><div class="f120-av-haut"><p class="f120-av-titre"><span class="f120-av-nom" id="f120-avatar-nom">%s</span> '
            '<span class="f120-av-sous">%s</span></p>'
            # 5.6.122 : le micro est un bouton : il coupe ou reprend l'écoute seulement (la demande en cours se poursuit et sa réponse est lue)
            '<p class="f120-av-temoin" data-f120-temoin data-etat="arrete"><button type="button" class="f120-av-micro-bouton" data-f120-micro '
            'aria-pressed="false" title="%s">%s<span class="f120-av-diode" aria-hidden="true"></span>'
            '<span class="f120-av-temoin-texte" data-f120-temoin-texte>%s</span></button></p></div>'
            '<div class="f120-av-bas"><p class="f120-av-etat" id="f120-avatar-etat" role="status" data-f120-etat>%s</p>'
            '<button type="button" class="f120-av-plus" data-f120-ouvrir aria-label="%s" title="%s" aria-controls="ws-ai-dock">'
            '<svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true" focusable="false"><path d="M8 3v10M3 8h10" fill="none" stroke="currentColor" '
            'stroke-width="1.8" stroke-linecap="round"/></svg></button></div></div>'
            '<span hidden data-f120-phrase="temoin_coupe">%s</span><span hidden data-f120-phrase="temoin_ecoute">%s</span>%s</section>') % (
        e(cle, quote=True), e(prenom, quote=True), version, apercu, e(MESSAGES['parler']), e(prenom), e(MESSAGES['sous_titre']),
        e(MESSAGES['micro'], quote=True), _MICRO,
        e(MESSAGES['coupe']), e(MESSAGES['repos']), e(MESSAGES['ouvrir'], quote=True), e(MESSAGES['ouvrir'], quote=True),
        e(MESSAGES['coupe']), e(MESSAGES['ecoute']), phrases)


def script_html(prefix):
    return '<script defer src="%s"></script>' % e(prefix + '/static/' + SCRIPT, quote=True)
