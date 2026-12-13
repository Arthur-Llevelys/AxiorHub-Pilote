"""5.6.121 (lot OW) : qualification d'Open WebUI 0.14.0 et mises à jour suivantes, côté interface (carte Open WebUI des Paramètres).

- OW5, veille des versions : une fois par semaine (``tick``, travail du serveur), le serveur lit la liste PUBLIQUE des versions d'Open WebUI
  (API des versions du dépôt GitHub du projet), seulement si le pilotage d'Open WebUI est installé, si la veille n'est pas coupée
  (réglage ``openwebui56121:veille_active``) et hors du mode local strict (aucune tentative alors). Passage par
  ``data_policy5689.exiger`` (outil ``mise_a_jour``), prestataire inscrit au registre (``github_versions``, jamais admis d'office), requête
  par ``common.HTTP`` (passerelle des sorties, journal des échanges) et trace au journal d'audit, sans contenu. Une version plus récente
  que celle installée est montrée « non encore essayée avec AxiorHub » ou « correctif de sécurité » — seulement si sa note de version le
  dit (``SECURITE_RX``). AUCUNE installation automatique : l'installation reste le geste de l'administrateur (bouton « Mettre à jour »).
- OW7, catalogue signé : la même veille récupère ``openwebui-versions.json`` et sa signature ``.sig`` publiés sur la page des versions du
  dépôt public d'AxiorHub Pilote (``CATALOGUE_URL``), vérifie la signature SSHSIG (espace de noms ``axiorhub-release``, clé livrée
  ``agent/data/maj-signataires`` ou celle du serveur, ``signature5661``), la forme de chaque entrée et l'empreinte de chaque image (la même
  validation que le lanceur root, ``openwebui-root.valider_catalogue``), puis le dépose pour le lanceur root, qui le revérifie lui-même avant
  toute installation. Non signé, signature fausse, altéré, plus ancien que le dernier retenu : ignoré, avec un message dans la carte.
- OW3 : explication, dans la carte, des fonctions d'Open WebUI qui doublent AxiorHub et sont éteintes par défaut.
- OW8 : retour automatique signalé dans la carte (état écrit par le lanceur root).

Routes (aiguillées par ``openwebui_maj56113`` sous ``/api440/m56113/openwebui/maj/…``) : ``maj/veille`` (POST ``{cle, active}``) et
``maj/verifier-versions`` (POST ``{cle}``) ; administrateur seulement, CSRF, clé d'idempotence.
"""
from datetime import datetime, timedelta, timezone
from html import escape as e
import json
import os
from pathlib import Path
import re
import secrets

from .common import Stop

VEILLE = 'openwebui56121:veille'
VEILLE_ACTIVE = 'openwebui56121:veille_active'
INTERVALLE = timedelta(days=7)
RELEASES_ORIGINE = 'https://api.github.com'
RELEASES_URL = RELEASES_ORIGINE + '/repos/open-webui/open-webui/releases?per_page=10'
CATALOGUE_URL = 'https://github.com/Arthur-Llevelys/AxiorHub-Pilote/releases/download/openwebui-catalogue/openwebui-versions.json'
PRESTATAIRE = 'github_versions'
DEPOT_OFFICIEL = 'ghcr.io/open-webui/open-webui'
CATALOGUE_SIGNE = 'catalogue-signe.json'
MAX_RELEASES = 2_000_000
MAX_CATALOGUE = 200_000
VERSION_RX = re.compile(r'^\d{1,3}\.\d{1,3}\.\d{1,3}$')
TAG_RX = re.compile(r'^v(\d{1,3}\.\d{1,3}\.\d{1,3})$')
# « correctif de sécurité » seulement si la note de version le dit : correctifs, avis de sécurité, identifiants CVE ou GHSA, vulnérabilité ;
# jamais la phrase générique « … performance, stability, and security ».
SECURITE_RX = re.compile(r'security\W{0,4}(?:fix|advisor|patch|vulnerab|issue)|\bCVE-\d{4}-\d{4,}\b|\bGHSA-[0-9a-z]{4}-|vulnerabilit|'
                         r'correctif de sécurité|faille', re.I)
DOUBLONS = (('ENABLE_CALENDAR_CALDAV', 'synchronisation des agendas dans les deux sens (CalDAV)'),
            ('ENABLE_AUTOMATIONS', 'automatisations programmables'),
            ('ENABLE_AUTOMATION_WEBHOOKS', 'automatisations déclenchées de l’extérieur (webhooks)'),
            ('ENABLE_TASKS', 'tâches des dossiers'), ('ENABLE_TEAMS', 'équipes et partage avec des équipes'))
MESSAGES = {'veille_coupee': 'La veille des versions d’Open WebUI est coupée : rallumez-la pour vérifier.',
            'mode_local_strict': 'Mode local strict : aucune vérification des versions n’est tentée.',
            'pilotage_non_installe': 'Le pilotage d’Open WebUI depuis les Paramètres n’est pas installé sur ce serveur.',
            'liste_illisible': 'La liste des versions d’Open WebUI n’a pas pu être lue.',
            'catalogue_absent': 'Aucun catalogue signé publié pour le moment.',
            'catalogue_non_signe': 'Catalogue des versions publié sans signature : ignoré.',
            'catalogue_signature_invalide': 'Signature du catalogue des versions invalide : catalogue ignoré.',
            'catalogue_altere': 'Catalogue des versions altéré ou mal formé : ignoré.',
            'catalogue_plus_ancien': 'Catalogue des versions plus ancien que celui déjà retenu : ignoré.',
            'cle_de_signature_absente': 'Clé de signature des versions absente : catalogue ignoré.'}
STATUTS = {'veille_coupee': '409 Conflict', 'mode_local_strict': '409 Conflict', 'pilotage_non_installe': '409 Conflict'}


def _maintenant():
    return datetime.now(timezone.utc).replace(microsecond=0)


def _vt(v):
    return tuple(int(x) for x in str(v).split('.')) if VERSION_RX.fullmatch(str(v or '')) else (0, 0, 0)


def _dossier(desk):
    from .openwebui_maj56113 import dossier
    return dossier(desk)


def veille_active(desk):
    return (desk.settings(VEILLE_ACTIVE, True) is not False)


def etat(desk):
    brut = desk.settings(VEILLE, {}) or {}
    return brut if isinstance(brut, dict) else {}


def _local_strict(desk):
    from .data_policy5689 import PolitiqueIllisible, charger
    try:
        return charger(desk.c.get('state_dir'))['mode'] == 'local_strict'
    except PolitiqueIllisible:
        return True    # politique illisible : rien ne part


def _inscrire_prestataire(desk):
    """Registre des prestataires : la source est visible, jamais admise d'office (aucune valeur inventée)."""
    try:
        from .data_policy5689 import _ouvrir
        db = _ouvrir(desk.c['state_dir'])
        try:
            db.execute('INSERT OR IGNORE INTO prestataires5689(id,nom,hote,nature,public,saisi_le) VALUES(?,?,?,?,?,?)',
                       (PRESTATAIRE, 'GitHub (listes publiques des versions : Open WebUI, catalogue signé d’AxiorHub)', 'api.github.com',
                        'prestataire', 1, _maintenant().isoformat()))
            db.commit()
        finally:
            db.close()
    except Exception:   # noqa: BLE001 — registre indisponible : la décision de la politique reste exigée
        pass


# ------------------------------------------------------------------------------------------------ lectures externes
def _lire_releases():
    from .common import HTTP
    return HTTP(RELEASES_ORIGINE, timeout=20).request('GET', RELEASES_URL, headers={'Accept': 'application/vnd.github+json'},
                                                     limit=MAX_RELEASES)


def _telecharger(url, limite=MAX_CATALOGUE):
    """Fichier de la page des versions d'AxiorHub (redirigé par GitHub vers son stockage, toujours en https) ; ``None`` si absent (404)."""
    import urllib.error
    import urllib.request
    if not url.startswith('https://github.com/'):
        raise Stop('adresse_refusee')
    from .passerelle5689 import presenter
    presenter('GET', url, controler=True)
    req = urllib.request.Request(url, headers={'User-Agent': 'AxiorHub-Pilote-openwebui'})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            if not r.geturl().startswith('https://'):
                raise Stop('redirection_non_https')
            brut = r.read(limite + 1)
    except urllib.error.HTTPError as ex:
        if ex.code == 404:
            return None
        raise
    if len(brut) > limite:
        raise Stop('fichier_trop_volumineux')
    return brut


def analyser_releases(brut):
    """Versions publiées (ni brouillon, ni préversion), de la plus récente à la plus ancienne : ``[{version, publiee, securite, url}]``."""
    data = json.loads(brut.decode('utf-8') if isinstance(brut, (bytes, bytearray)) else str(brut))
    if not isinstance(data, list):
        raise ValueError('liste attendue')
    out = []
    for r in data:
        if not isinstance(r, dict) or r.get('draft') or r.get('prerelease'):
            continue
        m = TAG_RX.fullmatch(str(r.get('tag_name') or ''))
        if not m:
            continue
        url = str(r.get('html_url') or '')
        out.append({'version': m.group(1), 'publiee': str(r.get('published_at') or '')[:20],
                    'securite': bool(SECURITE_RX.search(str(r.get('body') or ''))),
                    'url': url if url.startswith('https://github.com/open-webui/open-webui/releases/') else ''})
    out.sort(key=lambda x: _vt(x['version']), reverse=True)
    return out[:10]


def valider_catalogue(data, livre=None):
    """Même contrôle que le lanceur root : dépôt officiel, révision, empreintes ``sha256:`` ; une version du catalogue livré garde son
    empreinte. Rend ``(revision, [entrées])`` ou lève ``Stop('catalogue_altere')``."""
    if not isinstance(data, dict) or data.get('depot') != DEPOT_OFFICIEL or type(data.get('revision')) is not int or data['revision'] < 1:
        raise Stop('catalogue_altere')
    versions = data.get('versions')
    if not isinstance(versions, list) or not versions or len(versions) > 200:
        raise Stop('catalogue_altere')
    vues, out = set(), []
    for v in versions:
        if (not isinstance(v, dict) or not VERSION_RX.fullmatch(str(v.get('version') or ''))
                or not re.fullmatch(r'sha256:[0-9a-f]{64}', str(v.get('empreinte') or '')) or v['version'] in vues):
            raise Stop('catalogue_altere')
        if livre and v['version'] in livre and livre[v['version']] != v['empreinte']:
            raise Stop('catalogue_altere')
        vues.add(v['version'])
        out.append({'version': str(v['version']), 'empreinte': str(v['empreinte']), 'essayee_avec': str(v.get('essayee_avec') or '')[:40],
                    'essai': 'reel' if v.get('essai') == 'reel' else 'banc', 'notes': str(v.get('notes') or '')[:400], 'origine': 'signe'})
    return data['revision'], out


def verifier_catalogue(corps, signature, signataires=None):
    """Signature SSHSIG (``axiorhub-release``) PUIS forme ; ``Stop`` à la moindre anomalie."""
    from . import signature5661 as S
    from .openwebui_maj56113 import empreintes_livrees
    if not signature:
        raise Stop('catalogue_non_signe')
    cles = S.trusted_keys(signataires)
    if not cles:
        raise Stop('cle_de_signature_absente')
    try:
        if S.verify_bytes(corps, signature, cles) is not True:
            raise Stop('catalogue_signature_invalide')
    except S.SignatureError:
        raise Stop('catalogue_signature_invalide') from None
    try:
        data = json.loads(corps.decode('utf-8'))
    except ValueError:
        raise Stop('catalogue_altere') from None
    return valider_catalogue(data, empreintes_livrees())


def _deposer(dossier, nom, contenu):
    """Fichier déposé pour le lanceur root (0640), écrit à côté puis renommé ; jamais à travers un lien."""
    tmp = dossier / ('.%s-%s' % (nom, secrets.token_hex(6)))
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0), 0o640)
    with os.fdopen(fd, 'wb') as f:
        f.write(contenu)
    os.replace(str(tmp), str(dossier / nom))


def catalogue_retenu(desk, signataires=None):
    """Entrées du catalogue signé déposé, revérifiées à chaque lecture (``[]`` s'il n'y en a pas ou s'il ne passe plus)."""
    d = _dossier(desk)
    corps, sig = d / CATALOGUE_SIGNE, d / (CATALOGUE_SIGNE + '.sig')
    try:
        if not corps.is_file() or corps.is_symlink() or corps.stat().st_size > MAX_CATALOGUE:
            return []
        brut = corps.read_bytes()
        signe = sig.read_bytes() if sig.is_file() and not sig.is_symlink() else b''
        return verifier_catalogue(brut, signe, signataires)[1]
    except (OSError, Stop):
        return []


# ------------------------------------------------------------------------------------------------ veille
def verifier(desk, lire_releases=None, telecharger=None, signataires=None, force=False):
    """Veille hebdomadaire (``force`` : « Vérifier maintenant »). Ne lève que pour un refus lisible (réglage coupé, local strict, pilotage
    absent) ; une panne réseau est notée dans l'état, sans détail technique."""
    if not veille_active(desk):
        raise Stop('veille_coupee')
    if _local_strict(desk):
        raise Stop('mode_local_strict')
    d = _dossier(desk)
    if not d.is_dir() or d.is_symlink():
        raise Stop('pilotage_non_installe')
    precedent = etat(desk)
    if not force and precedent.get('verifie_le'):
        try:
            if _maintenant() - datetime.fromisoformat(precedent['verifie_le']) < INTERVALLE:
                return precedent
        except ValueError:
            pass
    _inscrire_prestataire(desk)
    from .data_policy5689 import exiger
    exiger(desk.c, 'mise_a_jour', PRESTATAIRE, finalite='veille_versions_openwebui', acteur='serveur')
    neuf = {'verifie_le': _maintenant().isoformat(), 'erreur': '', 'publiees': precedent.get('publiees') or [],
            'catalogue': precedent.get('catalogue') or {}}
    try:
        neuf['publiees'] = analyser_releases((lire_releases or _lire_releases)())
    except Exception as ex:   # noqa: BLE001 — serveur sans Internet, GitHub indisponible : avis simplement absent
        neuf['erreur'] = 'liste_illisible'
        neuf['erreur_type'] = type(ex).__name__[:60]
    neuf['catalogue'] = _recuperer_catalogue(desk, d, telecharger or _telecharger, signataires, precedent.get('catalogue') or {})
    desk.setting(VEILLE, neuf)
    desk.audit('openwebui56121_veille', {'publiees': [x['version'] for x in neuf['publiees']][:5], 'erreur': neuf['erreur'],
                                         'catalogue': neuf['catalogue'].get('etat', ''), 'force': bool(force)})
    return neuf


def _recuperer_catalogue(desk, dossier, telecharger, signataires, precedent):
    out = {'at': _maintenant().isoformat(), 'revision_retenue': int(precedent.get('revision_retenue') or 0)}
    try:
        corps = telecharger(CATALOGUE_URL)
        if corps is None:
            out.update(etat='absent', message=MESSAGES['catalogue_absent'])
            return out
        signature = telecharger(CATALOGUE_URL + '.sig')
        revision, entrees = verifier_catalogue(corps, signature, signataires)
        if revision < out['revision_retenue']:
            raise Stop('catalogue_plus_ancien')
        _deposer(dossier, CATALOGUE_SIGNE + '.sig', signature)
        _deposer(dossier, CATALOGUE_SIGNE, corps)
        out.update(etat='retenu', revision=revision, revision_retenue=revision, versions=[x['version'] for x in entrees],
                   message='Catalogue signé des versions retenu (révision %d).' % revision)
    except Stop as ex:
        code = str(ex).split(':')[0]
        out.update(etat='ignore', motif=code, message=MESSAGES.get(code, MESSAGES['catalogue_altere']))
    except Exception as ex:   # noqa: BLE001 — réseau : le catalogue déjà retenu reste valable
        out.update(etat='illisible', motif=type(ex).__name__[:60], message='Catalogue signé des versions non joint : réessai à la prochaine vérification.')
    return out


def tick(desk, **options):
    """Travail du serveur (au plus une lecture par semaine) ; jamais bloquant, jamais une installation."""
    try:
        if veille_active(desk) and _dossier(desk).is_dir():
            verifier(desk, **options)
    except Exception:   # noqa: BLE001
        pass


def regler(desk, qui, data):
    from .openwebui_comptes56113 import une_fois
    active = data.get('active') is True or str(data.get('active') or '') in ('1', 'true', 'on')

    def faire():
        desk.setting(VEILLE_ACTIVE, bool(active))
        desk.audit('openwebui56121_veille_reglage', {'active': bool(active), 'par': str(qui[0])[:120]})
        return {'active': bool(active), 'message': 'Veille des versions d’Open WebUI rallumée.' if active else
                'Veille des versions d’Open WebUI coupée : aucune lecture de la liste des versions.'}
    return une_fois(desk, qui[0], data.get('cle'), 'openwebui56121_veille_reglage', {'active': bool(active)}, faire)


def verifier_maintenant(desk, qui, data):
    from .openwebui_comptes56113 import une_fois

    def faire():
        r = verifier(desk, force=True)
        texte = 'Liste des versions lue.' if not r.get('erreur') else MESSAGES['liste_illisible']
        cat = r.get('catalogue') or {}
        if cat.get('message'):
            texte += ' · ' + cat['message']
        return {'veille': r, 'message': texte}
    return une_fois(desk, qui[0], data.get('cle'), 'openwebui56121_verifier', {}, faire)


# ------------------------------------------------------------------------------------------------ carte
def nouveautes(desk, actuelle, catalogue):
    """Versions publiées plus récentes que l'installée, avec leur qualification (au plus 5)."""
    connues = {v['version']: v for v in catalogue}
    out = []
    for r in etat(desk).get('publiees') or []:
        if not isinstance(r, dict) or _vt(r.get('version')) <= _vt(actuelle):
            continue
        c = connues.get(r['version'])
        out.append(dict(r, essayee=bool(c and c.get('essai', 'reel') == 'reel'), au_banc=bool(c and c.get('essai') == 'banc')))
    return out[:5]


def _formulaire(api, champs, bouton):
    return ('<form class="m5-form cv121-ow" data-api="m56113/openwebui/' + e(api, quote=True) + '" data-reload>'
            '<input type="hidden" name="cle" value="' + e(secrets.token_urlsafe(18), quote=True) + '">' + champs +
            '<button class="ax-btn ghost" type="submit">' + e(bouton) + '</button></form>')


def carte_html(desk, etat_root, catalogue):
    """Veille, catalogue signé, retour automatique et fonctions éteintes (lecture seule : aucun appel réseau à l'affichage)."""
    actuelle = str(etat_root.get('version') or '')
    corps = ''
    retour = etat_root.get('retour_automatique') if isinstance(etat_root.get('retour_automatique'), dict) else None
    if retour:
        corps += ('<div class="cv121-retour" role="alert"><p><strong>Retour automatique effectué.</strong> <span>Version essayée :</span> <code>' +
                  e(str(retour.get('version_essayee') or '')) + '</code> <span>— le contrôle des fonctions employées par AxiorHub a échoué ; version '
                  'remise en service avec ses données sauvegardées :</span> <code>' + e(str(retour.get('version_remise') or '')) + '</code></p>')
        ecarts = [str(x) for x in (retour.get('routes_en_ecart') or [])][:8]
        if ecarts:
            corps += '<p class="cv112-aide">Écarts relevés :</p><ul class="cv113-maj-etapes">' + ''.join('<li><code>' + e(x) + '</code></li>' for x in ecarts) + '</ul>'
        corps += '</div>'
    v = etat(desk)
    active = veille_active(desk)
    corps += '<h4>Nouvelles versions d’Open WebUI</h4>'
    if not active:
        corps += '<p class="cv112-aide">Veille coupée : la liste des versions n’est pas lue.</p>'
    elif _local_strict(desk):
        corps += '<p class="cv112-aide">' + e(MESSAGES['mode_local_strict']) + '</p>'
    elif v.get('verifie_le'):
        corps += '<p class="cv112-aide">Liste publique des versions lue le <code>' + e(str(v['verifie_le'])[:10]) + '</code> (une fois par semaine).</p>'
        if v.get('erreur'):
            corps += '<p class="cv112-aide">' + e(MESSAGES['liste_illisible']) + '</p>'
    else:
        corps += '<p class="cv112-aide">Liste des versions pas encore lue (une fois par semaine).</p>'
    liste = nouveautes(desk, actuelle, catalogue) if active else []
    if liste:
        corps += '<ul class="cv121-versions">'
        for r in liste:
            qualif = []
            if r['securite']:
                qualif.append('<strong>correctif de sécurité</strong>')
            if r['essayee']:
                qualif.append('<span>essayée avec AxiorHub</span>')
            elif r['au_banc']:
                qualif.append('<span>essayée au banc avec AxiorHub ; essai réel à faire sur un serveur d’essai</span>')
            else:
                qualif.append('<span>non encore essayée avec AxiorHub</span>')
            lien = (' <a href="' + e(r['url'], quote=True) + '" target="_blank" rel="noopener noreferrer">note de version</a>') if r.get('url') else ''
            corps += ('<li data-version="' + e(r['version'], quote=True) + '"><code>' + e(r['version']) + '</code> — ' + ' · '.join(qualif) + lien + '</li>')
        corps += '</ul><p class="cv112-aide">Rien n’est installé automatiquement : la mise à jour reste votre geste (bouton « Mettre à jour »).</p>'
    elif active and v.get('verifie_le') and not v.get('erreur'):
        corps += '<p class="cv112-aide">Aucune version plus récente que celle installée.</p>'
    cat = v.get('catalogue') if isinstance(v.get('catalogue'), dict) else {}
    if cat.get('message'):
        corps += '<p class="cv112-aide" data-cv121-catalogue="' + e(str(cat.get('etat') or ''), quote=True) + '">' + e(cat['message']) + '</p>'
    cs = etat_root.get('catalogue_signe') if isinstance(etat_root.get('catalogue_signe'), dict) else {}
    if cs.get('etat') == 'ecarte':
        corps += ('<p class="cv112-aide"><span>Le lanceur du serveur a écarté le catalogue signé :</span> <span>' +
                  e(MESSAGES.get(str(cs.get('motif') or ''), MESSAGES['catalogue_altere'])) + '</span></p>')
    if active:
        corps += _formulaire('maj/verifier-versions', '', 'Vérifier maintenant')
        corps += _formulaire('maj/veille', '<input type="hidden" name="active" value="0">', 'Couper la veille des versions')
    else:
        corps += _formulaire('maj/veille', '<input type="hidden" name="active" value="1">', 'Rallumer la veille des versions')
    corps += ('<h4>Fonctions d’Open WebUI qui doublent AxiorHub</h4><p class="cv112-aide">Depuis Open WebUI 0.14, certaines fonctions font '
              'double emploi avec AxiorHub : ' + e(', '.join(x[1] for x in DOUBLONS)) + '. AxiorHub les éteint par défaut, pour que l’agenda, '
              'les tâches et les missions du cabinet restent tenus à un seul endroit : Open WebUI n’écrit dans aucun agenda ni aucune tâche du '
              'cabinet sans votre choix. Pour en rallumer une, cochez-la dans « Réglages d’Open WebUI » ; AxiorHub ne la rééteindra pas.</p>')
    return '<div class="cv121-openwebui" id="cv121-openwebui">' + corps + '</div>'
