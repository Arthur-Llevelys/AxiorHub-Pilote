"""5.6.118 (lot N1) : la voix suit l'avatar et la langue de l'interface.

Défaut signalé par l'avocat (2026-12-05) : un avatar homme parlait avec une voix de jeune fille. Cause : le catalogue des avatars ne disait
pas quel type de voix va avec quel visage, et Brindille (voix du navigateur, française, féminine) lisait pour tous.

Règles :
- chaque avatar livré porte un type de voix (``avatars56117.VOIX``) : homme, femme ou neutre (robots : voix claire, décision 10) ;
  « Mon image » : type choisi par la personne (``avatar_voix``) ; la personne peut aussi forcer Homme ou Femme (``voix_genre``) ;
- la voix est choisie selon ce type et la langue de l'interface, parmi les moteurs réellement disponibles ;
- une voix de l'AUTRE genre n'est jamais choisie quand une voix du bon genre existe ; s'il n'en existe aucune sur l'installation, la voix
  par défaut lit le texte (la lecture n'échoue pas) et ``note`` le dit à l'écran, avec la marche à suivre (Paramètres › Voix) ;
- un fournisseur imposé par le cabinet (ElevenLabs, Chatterbox avec sa voix réglée) est respecté tel quel.
Aucun appel réseau ici : seulement le catalogue, le réglage et la présence locale des moteurs.
"""
import re

GENRES = ('homme', 'femme', 'neutre')
CHOIX_GENRE = ('auto', 'homme', 'femme')
LANGUES = ('fr', 'en', 'es', 'de')
NOMS_LANGUES = {'fr': 'français', 'en': 'anglais', 'es': 'espagnol', 'de': 'allemand'}
# Voix Kokoro par langue et genre (Kokoro n'a pas d'allemand, et une seule voix française, féminine)
KOKORO = {('fr', 'femme'): 'ff_siwis', ('en', 'femme'): 'af_heart', ('en', 'homme'): 'am_michael', ('es', 'femme'): 'ef_dora',
          ('es', 'homme'): 'em_alex'}
# eSpeak NG : variantes de timbre (voix de synthèse simple, toujours locale)
ESPEAK = {'homme': '+m3', 'femme': '+f3', 'neutre': ''}
ESPEAK_VOIX = re.compile(r'(?:fr|en|es|de)(?:\+[mf]\d)?')


def langue_courte(langue):
    code = str(langue or 'fr').lower()[:2]
    return code if code in LANGUES else 'fr'


def genre_voulu(profil):
    """Genre de voix attendu pour ce compte : choix forcé, sinon celui de l'avatar (``Mon image`` : choix de la personne)."""
    from .avatars56117 import MON_IMAGE, VOIX
    profil = profil or {}
    force = str(profil.get('voix_genre') or 'auto')
    if force in ('homme', 'femme'):
        return force
    avatar = str(profil.get('avatar') or '')
    if avatar == MON_IMAGE:
        valeur = str(profil.get('avatar_voix') or 'neutre')
        return valeur if valeur in GENRES else 'neutre'
    return VOIX.get(avatar, 'neutre')


def _espeak_present():
    from .portable import which
    return bool(which('espeak-ng'))


def _piper(desk, langue, genre):
    """Voix Piper installée pour (langue, genre) — lot N2 ; None tant qu'aucune n'est installée."""
    try:
        from . import piper56118
    except ImportError:
        return None
    try:
        return piper56118.voix_installee(desk, langue, genre)
    except Exception:   # noqa: BLE001 — un catalogue illisible ne bloque pas la lecture
        return None


def _serveur(desk, langue, genre, kokoro_ok):
    """Première voix du serveur disponible pour (langue, genre) : Piper, puis Kokoro, puis eSpeak. Rend (fournisseur, voix) ou None."""
    voix = _piper(desk, langue, genre)
    if voix:
        return 'piper', voix
    if kokoro_ok and (langue, genre) in KOKORO:
        return 'kokoro', KOKORO[(langue, genre)]
    if genre != 'neutre' and _espeak_present():
        return 'espeak', langue + ESPEAK[genre]
    return None


def _notes(*parties):
    """5.6.124 : la raison du choix de voix (voix choisie dans une autre langue) d'abord, puis ce qui manque."""
    return ' '.join(p for p in parties if p)


def plan(desk, owner='cabinet', langue='fr', profil=None):
    """Voix de cette lecture : ``{'genre', 'langue', 'moteur': 'navigateur'|'serveur', 'provider', 'voice', 'note', 'robot'}``."""
    from . import assistant567
    from .voix5694 import fournisseur, repli
    profil = profil if profil is not None else assistant567.profile(desk, owner)
    langue = langue_courte(langue)
    genre = genre_voulu(profil)
    choisi = fournisseur(desk.c)
    robot = bool(profil.get('voix_robot'))
    base = {'genre': genre, 'langue': langue, 'robot': robot, 'note': ''}
    cfg = (desk.c.get('speech568') or {}) if isinstance(getattr(desk, 'c', None), dict) else {}
    if choisi in ('elevenlabs', 'chatterbox'):        # voix imposée par le cabinet : respectée telle quelle
        return {**base, 'moteur': 'serveur', 'provider': choisi, 'voice': str(cfg.get('voice') or '')}
    # 5.6.124 : voix naturelle choisie par la personne (Paramètres › Voix) : elle prime sur l'avatar et sur Brindille, dans sa langue
    naturelle = str(profil.get('voix_naturelle') or '')
    if naturelle:
        try:
            from . import piper56118
            v = piper56118.CATALOGUE.get(naturelle)
            if v and piper56118.installee(desk, naturelle):
                if v['langue'] == langue:
                    return {**base, 'genre': v['genre'], 'moteur': 'serveur', 'provider': 'piper', 'voice': naturelle}
                base['note'] = 'La voix %s est en %s : l’interface est en %s, la voix est choisie selon l’avatar.' % (
                    v['nom'], NOMS_LANGUES[v['langue']], NOMS_LANGUES[langue])
            else:
                base['note'] = 'La voix naturelle choisie n’est plus installée : voix choisie selon l’avatar. Paramètres › Voix.'
        except Exception:   # noqa: BLE001 — la lecture n'échoue jamais pour un réglage illisible
            pass
    kokoro_ok = choisi == 'kokoro' or repli(desk.c) == 'kokoro'
    if choisi == 'brindille' and langue == 'fr' and genre != 'homme':
        return {**base, 'moteur': 'navigateur', 'provider': 'brindille', 'voice': ''}
    trouve = _serveur(desk, langue, genre if genre != 'neutre' else 'femme', kokoro_ok) or (
        _serveur(desk, langue, 'homme', kokoro_ok) if genre == 'neutre' else None)
    if trouve:
        provider, voice = trouve
        note = ''
        if provider == 'espeak':
            note = 'Voix de synthèse simple (eSpeak) : aucune voix naturelle %s n’est installée en %s. Paramètres › Voix pour en ajouter une.' % (
                'd’homme' if genre == 'homme' else 'de femme' if genre == 'femme' else '', NOMS_LANGUES[langue])
        return {**base, 'moteur': 'serveur', 'provider': provider, 'voice': voice, 'note': _notes(base['note'], ' '.join(note.split()))}
    # aucune voix du bon genre sur l'installation : la voix par défaut lit, et on le dit (jamais en silence)
    if genre == 'homme':
        note = 'Aucune voix d’homme n’est installée en %s : voix par défaut utilisée. Paramètres › Voix pour en ajouter une.' % NOMS_LANGUES[langue]
    else:
        note = 'Aucune voix n’est installée en %s : voix par défaut utilisée. Paramètres › Voix pour en ajouter une.' % NOMS_LANGUES[langue] if langue != 'fr' else ''
    if choisi == 'brindille':
        return {**base, 'moteur': 'navigateur', 'provider': 'brindille', 'voice': '', 'note': _notes(base['note'], note)}
    return {**base, 'moteur': 'serveur', 'provider': choisi, 'voice': str(cfg.get('voice') or ''), 'note': _notes(base['note'], note)}


def voix_espeak(plan_voix):
    """Identifiant eSpeak sûr (liste fermée de motifs) ; français par défaut."""
    v = str((plan_voix or {}).get('voice') or 'fr')
    return v if ESPEAK_VOIX.fullmatch(v) else 'fr'
