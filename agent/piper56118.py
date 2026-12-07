"""5.6.118 (lot N2) : voix naturelles Piper, homme et femme, en français, anglais, espagnol et allemand, téléchargées à la demande.

Décision de l'avocat (2026-12-05) : les voix (63 à 77 Mo chacune, environ 530 Mo les huit) ne sont pas dans l'installateur ; l'administrateur
les installe depuis Paramètres › Voix. Chaque fichier vient du dépôt officiel ``rhasspy/piper-voices`` à une RÉVISION FIGÉE et n'est gardé que
si son empreinte sha256 est celle du catalogue ci-dessous (relevée et vérifiée le 2026-12-05 ; genre de chaque voix contrôlé à l'écoute par
la hauteur fondamentale). Le MODEL_CARD de chaque voix est conservé à côté d'elle (exigence du projet Piper) et les crédits sont affichés.

Licences (doctrine du projet Piper : LICENSING.md et COMMERCIAL_USE.md de OHF-Voice/piper1-gpl ; chaîne d'affinage entière vérifiée) :
toutes ces voix sont utilisables à titre professionnel ; crédits requis là où la licence le demande (CC BY, CC BY-SA, Hi-Fi TTS).
Moteur : paquet ``piper-tts`` (GPL-3.0-or-later, compatible avec l'AGPL-3.0 d'AxiorHub ; espeak-ng intégré) ; s'il est absent de
l'installation, les voix restent installables et la lecture le dit (``moteur_piper_absent``).

Le téléchargement est un travail en file (``JOB``), présenté à la passerelle des sorties (politique du cabinet, journal) ; jamais pendant
l'affichage d'une page. Rien d'autre n'est téléchargé, aucune voix n'est choisie par le modèle d'IA.
"""
import hashlib
import json
import os
import threading
from pathlib import Path

from .common import Stop

JOB = 'voix_piper56118'
REVISION = '0e65c26a78e9a841beb05f417d0240aca74d38cb'
DEPOT = 'https://huggingface.co/rhasspy/piper-voices/resolve/%s/' % REVISION
HOTES = ('huggingface.co', '.huggingface.co', '.hf.co')   # le dépôt sert les gros fichiers depuis son réseau de diffusion
HIFI = 'Hi-Fi TTS (NVIDIA, CC BY 4.0, lecteur 92)'
CATALOGUE = {
    'fr-femme': {'nom': 'SIWIS', 'langue': 'fr', 'genre': 'femme', 'dossier': 'fr/fr_FR/siwis/medium', 'modele': 'fr_FR-siwis-medium',
                 'taille': 63221984, 'locuteur': None,
                 'sha_onnx': 'b1d946fd68d0347155fa59bce0a018924abbef3c1561181db45ca463d83963ef',
                 'sha_json': '3b3efdbcdcae930c40d8255527170ec5c87bf05e510b67f53d75fd028df40f43',
                 'sha_carte': 'f75d76ec577b5e7a49a7462883d31ef65383022387818a9a0b75bdaf90b9010c',
                 'licence': 'CC BY 4.0', 'credits': 'Corpus SIWIS (Université d’Édimbourg, CC BY 4.0) ; affinée depuis ' + HIFI},
    'fr-homme': {'nom': 'Pierre (UPMC)', 'langue': 'fr', 'genre': 'homme', 'dossier': 'fr/fr_FR/upmc/medium', 'modele': 'fr_FR-upmc-medium',
                 'taille': 76753841, 'locuteur': 1,
                 'sha_onnx': '5fb1f33170653efe62f5d209d7c89743c5402e24e6010cb0b66cd39ec836e315',
                 'sha_json': 'ee6df9a4ee72b042c0f8dc666bf3045c8a0c126c71b7bc5e45d2c61bcbdf8954',
                 'sha_carte': 'a2bfe31ce1df02777c4e9e7c29f2cb212ad23f6f7cfd582e39e5b486c499b055',
                 'licence': 'CC BY-SA 4.0', 'credits': 'Corpus UPMC Pierre (MaryTTS, CC BY-SA 4.0) ; affinée depuis ' + HIFI},
    'de-femme': {'nom': 'Kerstin', 'langue': 'de', 'genre': 'femme', 'dossier': 'de/de_DE/kerstin/medium', 'modele': 'de_DE-kerstin-medium',
                 'taille': 63221984, 'locuteur': None,
                 'sha_onnx': 'c56d70475fb99248a20e60dafbcd107475e60d7e01deec18ba65201d288d015d',
                 'sha_json': 'cf620f4fa16400f7e49d16b08fda3979d50f12d245870c0657e3b2e7ebf05081',
                 'sha_carte': '839e83403012b52b1507510f28da2e782654b25d618aa99cabae5ae1a5e1a3b3',
                 'licence': 'CC0', 'credits': 'Corpus Kerstin (CC0) ; affinée depuis ' + HIFI},
    'de-homme': {'nom': 'Thorsten', 'langue': 'de', 'genre': 'homme', 'dossier': 'de/de_DE/thorsten/medium', 'modele': 'de_DE-thorsten-medium',
                 'taille': 63221984, 'locuteur': None,
                 'sha_onnx': 'fd270eb3d1ebf91d763f8a0f949b1b1bebdfefaea18c3aaf8577dd34536e064f',
                 'sha_json': 'e5bb7410dcbbcc0be6f4544f6bc66612b315ab5cb3099ec44bb46d860bc7cca9',
                 'sha_carte': 'c638118fb06eb07d59e60270097c250cf2de81a037320a8a6306fec652ad13b0',
                 'licence': 'CC0', 'credits': 'Thorsten-Voice (CC0) ; base rdh (CC0)'},
    'es-femme': {'nom': 'Sharvard (F)', 'langue': 'es', 'genre': 'femme', 'dossier': 'es/es_ES/sharvard/medium', 'modele': 'es_ES-sharvard-medium',
                 'taille': 76753841, 'locuteur': 1,
                 'sha_onnx': '234dc4cf0fdb53ccb76b9b2c4d7ef1330364762674c1b78c1b62d8608c528a54',
                 'sha_json': 'c3d92a576c2fb5ac5120c9feeb6dd09e6577a564e20c75b91981ee1ceb441a90',
                 'sha_carte': '05d80690fb21967f301e69a86c61b3c2320002f941a0d7f9423c805ae653b59f',
                 'licence': 'CC BY 3.0', 'credits': 'Corpus Sharvard (Université d’Édimbourg, CC BY 3.0) ; affinée depuis ' + HIFI},
    'es-homme': {'nom': 'Davefx', 'langue': 'es', 'genre': 'homme', 'dossier': 'es/es_ES/davefx/medium', 'modele': 'es_ES-davefx-medium',
                 'taille': 63221984, 'locuteur': None,
                 'sha_onnx': 'd2c9224e122321aac3c33343957fff4d0f465226cb74c66b0f520ca3f8c0dd07',
                 'sha_json': '7d82d069eccca0f87963bd23c33166fe1ef6d24a6b231543931bfe692397f256',
                 'sha_carte': '2d55d0d84100cde9d9ed88866c2625c89d333a45507d88aa8bae40f6de94c134',
                 'licence': 'CC0', 'credits': 'Corpus Davefx (CC0) ; base rdh (CC0)'},
    'en-femme': {'nom': 'Kathleen', 'langue': 'en', 'genre': 'femme', 'dossier': 'en/en_US/kathleen/medium', 'modele': 'en_US-kathleen-medium',
                 'taille': 63221984, 'locuteur': None,
                 'sha_onnx': '173115e17ff8efb7aa895a4957fb0bccf7c6d9048d82f8c5821902a68f959cc3',
                 'sha_json': '9cb87b28715abfe6d73a70df52283fe29849950ecce74d2c36556db91d93c124',
                 'sha_carte': 'd3b55579642e55fede59e8ba0c5c6463d0ce09841fbffad4f657b77db8f11320',
                 'licence': 'CC0', 'credits': 'Corpus Kathleen (CC0) ; affinée depuis ' + HIFI},
    'en-homme': {'nom': 'Joe', 'langue': 'en', 'genre': 'homme', 'dossier': 'en/en_US/joe/medium', 'modele': 'en_US-joe-medium',
                 'taille': 63221984, 'locuteur': None,
                 'sha_onnx': 'abf4b998e34045cbd00eaf050de2de620f81ded6eb8b85a24b022a1c2b3f08d2',
                 'sha_json': '9b91a652090ffa8a49e36569afa9acc8ead2b3a22a950e8e6ca11914f3e85d56',
                 'sha_carte': '4b319248135916e8f5433ce7a9fe5271026b05cb598bab05807b22cb17fd129b',
                 'licence': 'CC0', 'credits': 'Corpus Joe (CC0) ; base rdh (CC0)'},
}
MARQUE = 'installee.json'
_VOIX = {}
_VERROU = threading.Lock()


def racine(desk):
    return Path(desk.c['state_dir']) / 'voix56118'


def _fichiers(cle):
    v = CATALOGUE[cle]
    return ((v['modele'] + '.onnx', v['sha_onnx'], v['taille']), (v['modele'] + '.onnx.json', v['sha_json'], 64 * 1024),
            ('MODEL_CARD', v['sha_carte'], 64 * 1024))


def moteur_present():
    import importlib.util
    try:
        return importlib.util.find_spec('piper_tts') is not None
    except (ImportError, ValueError):
        return False


def installee(desk, cle):
    """Voix complète sur ce serveur : marque écrite après le contrôle des trois empreintes, fichiers présents à la bonne taille."""
    if cle not in CATALOGUE:
        return False
    d = racine(desk) / cle
    try:
        marque = json.loads((d / MARQUE).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return False
    v = CATALOGUE[cle]
    onnx = d / (v['modele'] + '.onnx')
    return marque.get('revision') == REVISION and marque.get('sha_onnx') == v['sha_onnx'] and onnx.is_file() and onnx.stat().st_size == v['taille']


def voix_installee(desk, langue, genre):
    """Clé de la voix installée pour (langue, genre), utilisable maintenant (moteur présent) ; None sinon."""
    cle = '%s-%s' % (langue, genre)
    return cle if cle in CATALOGUE and moteur_present() and installee(desk, cle) else None


def etat(desk):
    travail = desk.settings('voix56118:travail', None) or {}
    return {'moteur': moteur_present(), 'revision': REVISION, 'travail': travail,
            'voix': [{'cle': cle, 'nom': v['nom'], 'langue': v['langue'], 'genre': v['genre'], 'taille_mo': round(v['taille'] / 1e6),
                      'licence': v['licence'], 'credits': v['credits'], 'installee': installee(desk, cle)} for cle, v in CATALOGUE.items()]}


# ------------------------------------------------------------------------------------------------ installation (administrateur)
def demander(desk, owner, role, cles):
    """« Installer » : travail en file (téléchargement hors de la requête). Administrateur seulement ; liste fermée de clés."""
    if role != 'administrateur':
        raise Stop('role_insuffisant')
    cles = [c for c in dict.fromkeys(str(x) for x in (cles or ())) if c in CATALOGUE and not installee(desk, c)]
    if not cles:
        raise Stop('voix_deja_installees')
    en_cours = desk.db.execute("SELECT id FROM jobs WHERE kind=? AND status IN ('pending','running','suspended') LIMIT 1", (JOB,)).fetchone()
    if en_cours:
        raise Stop('installation_voix_en_cours')
    desk.db.execute('BEGIN IMMEDIATE')
    try:
        job = desk.enqueue(JOB, {'cles': cles, 'par': str(owner)[:120]}, transactional=True, origin='user')
        desk.db.commit()
    except BaseException:
        desk.db.rollback()
        raise
    desk.notify_queued(job, {'cles': cles})
    desk.setting('voix56118:travail', {'job': job, 'cles': cles, 'etat': 'en_file', 'faites': [], 'erreur': ''})
    desk.audit('voix56118_installation_demandee', {'voix': cles, 'par': str(owner)[:80]})
    total = sum(CATALOGUE[c]['taille'] for c in cles)
    return {'ok': True, 'job': job, 'message': 'Téléchargement de %d voix (environ %d Mo) mis en file : vous pouvez continuer à travailler.' % (
        len(cles), round(total / 1e6))}


def _hote_permis(url):
    from urllib.parse import urlsplit
    p = urlsplit(url)
    hote = (p.hostname or '').lower()
    return p.scheme == 'https' and any(hote == h.lstrip('.') or (h.startswith('.') and hote.endswith(h)) for h in HOTES)


def _telecharger(url, cible, attendu, plafond, verifier=None):
    """Fichier téléchargé dans ``cible.part`` puis renommé seulement si l'empreinte est exacte ; redirections vers le seul dépôt."""
    import urllib.request
    from .passerelle5689 import presenter
    presenter('GET', url, controler=True)   # passerelle des sorties : politique du cabinet, journal des envois
    tmp = cible.with_name(cible.name + '.part')
    h, taille = hashlib.sha256(), 0
    req = urllib.request.Request(url, headers={'User-Agent': 'AxiorHub-Pilote-voix'})
    try:
        with urllib.request.urlopen(req, timeout=120) as r, open(tmp, 'wb') as out:
            if not _hote_permis(r.geturl()):
                raise Stop('redirection_refusee')
            while True:
                if verifier:
                    verifier()
                bloc = r.read(1 << 20)
                if not bloc:
                    break
                taille += len(bloc)
                if taille > plafond:
                    raise Stop('fichier_trop_volumineux')
                h.update(bloc)
                out.write(bloc)
        if h.hexdigest() != attendu:
            raise Stop('empreinte_voix_differente')
        os.replace(tmp, cible)
    finally:
        if tmp.exists():
            tmp.unlink()


def job(desk, args):
    """Travail « voix_piper56118 » : chaque voix demandée, fichier par fichier ; une voix n'est déclarée installée qu'entière et contrôlée."""
    from .pause5629 import checkpoint
    cles = [c for c in args.get('cles') or () if c in CATALOGUE]
    faites, erreur = [], ''
    suivi = desk.settings('voix56118:travail', None) or {}
    for cle in cles:
        v = CATALOGUE[cle]
        d = racine(desk) / cle
        d.mkdir(parents=True, exist_ok=True)
        desk.setting('voix56118:travail', {**suivi, 'etat': 'en_cours', 'voix': cle, 'faites': faites, 'erreur': ''})
        try:
            for nom, sha, plafond in _fichiers(cle):
                cible = d / nom
                if cible.is_file() and nom != v['modele'] + '.onnx' and hashlib.sha256(cible.read_bytes()).hexdigest() == sha:
                    continue
                _telecharger(DEPOT + v['dossier'] + '/' + nom, cible, sha, plafond + 1024, verifier=lambda: checkpoint(desk))
            (d / MARQUE).write_text(json.dumps({'revision': REVISION, 'sha_onnx': v['sha_onnx'], 'par': args.get('par', '')}), encoding='utf-8')
            faites.append(cle)
            desk.audit('voix56118_installee', {'voix': cle})
        except Stop as ex:
            erreur = str(ex)
            break
        except OSError as ex:
            erreur = 'reseau_ou_disque:%s' % type(ex).__name__
            break
    etat_final = 'termine' if not erreur else ('partiel' if faites else 'echec')
    desk.setting('voix56118:travail', {**suivi, 'etat': etat_final, 'voix': '', 'faites': faites, 'erreur': erreur})
    if erreur:
        raise Stop(erreur)
    return {'installees': faites}


def retirer(desk, owner, role, cle):
    """« Retirer » (administrateur) : fichiers téléchargés de cette voix supprimés ; aucune autre donnée n'est touchée."""
    if role != 'administrateur':
        raise Stop('role_insuffisant')
    if cle not in CATALOGUE:
        raise Stop('voix_inconnue')
    d = racine(desk) / cle
    with _VERROU:
        _VOIX.pop(cle, None)
    for nom, _, _ in _fichiers(cle):
        (d / nom).unlink(missing_ok=True)
    (d / MARQUE).unlink(missing_ok=True)
    desk.audit('voix56118_retiree', {'voix': cle, 'par': str(owner)[:80]})
    return {'ok': True, 'message': 'Voix %s retirée de ce serveur.' % CATALOGUE[cle]['nom']}


# ------------------------------------------------------------------------------------------------ synthèse
EXEMPLES = {'fr': 'Bonjour Maître, voici le résumé du dossier : l’audience est fixée à mardi, quatorze heures.',
            'en': 'Good morning, here is the case summary: the hearing is set for Tuesday at two in the afternoon.',
            'es': 'Buenos días, aquí está el resumen del expediente: la vista está fijada el martes a las dos de la tarde.',
            'de': 'Guten Tag, hier ist die Zusammenfassung der Akte: Die Verhandlung ist für Dienstag um vierzehn Uhr angesetzt.'}


def essai(desk, cle, vitesse=1.0):
    """« Écouter » une voix installée : phrase d'exemple FIXE dans sa langue (aucun texte venu de la requête)."""
    if cle not in CATALOGUE:
        raise Stop('voix_inconnue')
    return synthetiser(desk, EXEMPLES[CATALOGUE[cle]['langue']], cle, vitesse)


def synthetiser(desk, texte, cle, vitesse=1.0):
    """WAV de la phrase dans la voix ``cle`` (installée et contrôlée) ; vitesse 0,7 à 1,5."""
    import io
    import wave
    if not moteur_present():
        raise Stop('moteur_piper_absent')
    if cle not in CATALOGUE or not installee(desk, cle):
        raise Stop('voix_non_installee')
    from piper_tts import PiperVoice, SynthesisConfig
    v = CATALOGUE[cle]
    with _VERROU:
        voix = _VOIX.get(cle)
        if voix is None:
            voix = _VOIX[cle] = PiperVoice.load(racine(desk) / cle / (v['modele'] + '.onnx'))
    vitesse = max(0.7, min(1.5, float(vitesse or 1.0)))
    tampon = io.BytesIO()
    with _VERROU:   # une synthèse à la fois par processus : session ONNX partagée
        with wave.open(tampon, 'wb') as w:
            voix.synthesize_wav(str(texte), w, syn_config=SynthesisConfig(speaker_id=v['locuteur'], length_scale=1.0 / vitesse))
    raw = tampon.getvalue()
    if not raw.startswith(b'RIFF') or len(raw) > 32_000_000:
        raise Stop('audio_synthese_invalide')
    return raw
