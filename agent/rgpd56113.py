"""5.6.113 (RGPD) : documents pour le cabinet — fiche de registre, trame d'AIPD, clause d'information de la lettre de mission, note de
confidentialité — remplis au moment du téléchargement avec les réglages du cabinet, en Markdown ou en Word.

Les modèles vivent dans ``docs/`` (``RGPD-REGISTRE.md``, ``RGPD-AIPD.md``, ``RGPD-CLAUSE-LETTRE-MISSION.md``, ``CONFIDENTIALITE.md``) et ne
contiennent aucune donnée réelle : des marqueurs ``{{…}}`` y sont remplacés par le nom du cabinet, les services externes activés
(fournisseurs d'IA, Ordalie, Open WebUI, stockage, connecteurs juridiques, téléphonie), les transferts hors UE qui en découlent, les
durées du tableau « Données et conservation » et les mesures de sécurité réellement en place. Chaque document s'ouvre sur la mention
« aide à adapter et à valider par le cabinet (responsable du traitement) ».

Décision du cabinet : aucune mention, case ni texte fondé sur une obligation de transparence du règlement européen sur l'IA (les contenus
sont relus et validés par l'avocat, sous sa responsabilité éditoriale) ; aucune mention imposée sur les documents remis aux clients.
Le téléchargement est réservé à l'administrateur (route ``/api440/m56113/donnees/document``) et journalisé sans contenu.
"""
from datetime import datetime
from pathlib import Path
import re
from urllib.parse import quote

from .common import Stop

DOCS = Path(__file__).resolve().parents[1] / 'docs'
MODELES = {'registre': ('RGPD-REGISTRE.md', 'registre-des-traitements'), 'aipd': ('RGPD-AIPD.md', 'analyse-d-impact-aipd'),
           'clause': ('RGPD-CLAUSE-LETTRE-MISSION.md', 'clause-information-lettre-de-mission'), 'confidentialite': ('CONFIDENTIALITE.md', 'confidentialite')}
DOCX_MIME = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
A_COMPLETER = 'à compléter'
# fournisseurs d'IA : nom lisible et pays du siège (indicatif ; les garanties restent à vérifier dans le contrat de chacun)
TYPES_IA = {'openai': ('OpenAI', 'États-Unis'), 'chatgpt': ('OpenAI (abonnement ChatGPT)', 'États-Unis'), 'anthropic': ('Anthropic', 'États-Unis'),
            'openrouter': ('OpenRouter (intermédiaire vers plusieurs fournisseurs)', 'États-Unis'), 'mistral': ('Mistral AI', 'France (UE)')}
HORS_UE = ('États-Unis',)


def _sur(f, defaut):
    try:
        return f()
    except Exception:   # noqa: BLE001 — un réglage illisible ne bloque jamais le document : la ligne reste « à compléter »
        return defaut


def cabinet(desk):
    def lire():
        from .cabinet_profile5689 import lire as profil
        return profil(desk)['identite']
    ident = _sur(lire, {}) or {}
    return (str(ident.get('nom_cabinet') or '').strip() or '[nom du cabinet — %s]' % A_COMPLETER,
            str(ident.get('barreau') or '').strip() or '[barreau — %s]' % A_COMPLETER)


def services(desk):
    """Services externes activés dans les réglages : nom, usage, données transmises, localisation (indicative)."""
    out = []

    def ia():
        from .ai_gateway import provider_registry
        for pid, cfg in sorted(provider_registry(desk.c).items()):
            if cfg.get('type') == 'ollama' or not cfg.get('enabled', True):
                continue
            nom, lieu = TYPES_IA.get(str(cfg.get('type') or ''), (str(cfg.get('type') or pid), A_COMPLETER))
            donnees = ('extraits de dossiers pseudonymisés (noms, adresses, numéros remplacés par des marqueurs)' if cfg.get('external_data_allowed')
                       else 'aucune donnée de dossier (envoi non autorisé dans les réglages)')
            out.append({'nom': nom, 'usage': 'modèle d’IA externe', 'donnees': donnees, 'lieu': lieu})
    _sur(ia, None)

    def ordalie():
        from .ordalie56113 import reglages
        if reglages(desk)['actif']:
            out.append({'nom': 'Ordalie', 'usage': 'recherche et rédaction juridiques par le navigateur supervisé',
                        'donnees': 'questions et pièces choisies par l’avocat, pseudonymisées si l’option est cochée', 'lieu': A_COMPLETER})
    _sur(ordalie, None)

    def openwebui():
        from .conversations56112 import adresse
        if adresse(desk):
            out.append({'nom': 'Open WebUI (instance du cabinet)', 'usage': 'conversations IA du cabinet', 'donnees': 'conversations des membres du cabinet',
                        'lieu': 'hébergeur choisi par le cabinet — %s' % A_COMPLETER})
    _sur(openwebui, None)

    def stockage():
        from .cloud5688 import KEY, actif
        if actif(desk.c):
            fournisseur = next((desk.c[s].get(KEY) for s in ('nextcloud', 'nextcloud_documents') if isinstance(desk.c.get(s), dict) and desk.c[s].get(KEY)), '')
            out.append({'nom': 'Stockage des documents : %s' % fournisseur, 'usage': 'conservation des dossiers et des pièces', 'donnees': 'documents des dossiers',
                        'lieu': A_COMPLETER})
    _sur(stockage, None)

    def juridiques():
        from .juridique5649 import connectors
        for c in connectors(desk):
            if c['utilise']:
                out.append({'nom': c['name'], 'usage': 'recherche juridique', 'donnees': 'requêtes courtes anonymisées, sans pièce', 'lieu': A_COMPLETER})
    _sur(juridiques, None)

    def bland():
        from .bland56109 import utilisable   # 5.6.123 : activé par défaut ≠ utilisé ; déclaré seulement une fois la connexion prête
        if utilisable(desk):
            out.append({'nom': 'Bland', 'usage': 'téléphonie (appels supervisés)', 'donnees': 'voix et transcription des appels', 'lieu': 'États-Unis'})
    _sur(bland, None)
    return out


def _table(entetes, lignes):
    def cellule(x):
        return str(x).replace('|', '/').replace('\n', ' ')
    return '\n'.join(['| ' + ' | '.join(entetes) + ' |', '|' + '---|' * len(entetes)] + ['| ' + ' | '.join(cellule(x) for x in l) + ' |' for l in lignes])


def _sous_traitants(liste):
    lignes = [['Messagerie du cabinet', 'réception et brouillons des courriels', 'courriels', 'hébergeur choisi par le cabinet — %s' % A_COMPLETER],
              ['Hébergement du serveur AxiorHub', 'serveur du cabinet', 'toutes les données traitées', A_COMPLETER]]
    lignes += [[s['nom'], s['usage'], s['donnees'], s['lieu']] for s in liste]
    return _table(['Service', 'Usage', 'Données transmises', 'Localisation (indicative)'], lignes)


def _transferts(liste):
    hors = sorted({s['nom'] for s in liste if s['lieu'] in HORS_UE})
    if not hors:
        return ('Aucun service externe situé hors de l’Union européenne n’est activé dans les réglages actuels (à confirmer pour les hébergeurs '
                'choisis par le cabinet et pour les services marqués « à compléter »).')
    return ('Services activés dont le siège est hors de l’Union européenne : %s. Pour chacun, vérifier le fondement du transfert (adhésion au cadre '
            'de protection des données UE–États-Unis, ou clauses contractuelles types et mesures complémentaires), la localisation effective du '
            'traitement et l’engagement de ne pas réutiliser les données.' % ', '.join(hors))


def _durees(desk):
    from . import conservation56113 as C
    regl = C.reglage(desk)
    lignes = [[c[1], C._duree_texte(regl['durees'][c[0]]), 'jamais' if c[0] in C.JAMAIS_SUPPRIMES or c[5] is None
               else ('oui (cochée par l’administrateur)' if regl['auto'][c[0]] else 'non')] for c in C.CATEGORIES]
    return _table(['Catégorie', 'Durée indicative', 'Purge automatique'], lignes)


def _mesures(desk):
    def sauvegarde():
        from .sauvegarde5688 import alerte
        return {'': 'en place, réussie depuis moins de 48 heures', 'ancienne': 'en place, mais aucune réussite depuis plus de 48 heures',
                'non_configuree': 'non configurée (%s)' % A_COMPLETER}.get(alerte(desk), A_COMPLETER)
    return '\n'.join('- ' + x for x in (
        'Logiciel installé sur le serveur du cabinet ; aucune donnée transmise à l’éditeur du logiciel (ni télémétrie, ni compte en ligne).',
        'Modèle d’IA local par défaut ; un service d’IA externe n’est utilisé qu’après activation par l’administrateur.',
        'Pseudonymisation réversible de tout texte adressé à une IA externe, avec aperçu de ce qui part ; table de correspondance gardée en '
        'mémoire sur le serveur le temps de la requête.',
        'Comptes nominatifs, rôles (administrateur, avocat, collaborateur, assistant), dossiers réservés cloisonnés.',
        'Contrôle d’origine et jeton anti-falsification sur chaque écriture ; HTTPS ; secrets dans des fichiers locaux à accès restreint, '
        'jamais dans les journaux.',
        'Journal d’audit des opérations (références et nombres, jamais le contenu).',
        'Sauvegarde automatique chiffrée : %s.' % _sur(sauvegarde, A_COMPLETER),
        'Suppression des données seulement sur décision confirmée de l’administrateur (ou de l’auteur pour ses propres notes et réunions).',
        'Enregistrement d’une réunion ou d’une séance de traduction seulement après la case « Les participants ont été informés ».',
        'Mises à jour du logiciel vérifiées par signature.'))


def valeurs(desk, maintenant=None):
    nom, barreau = cabinet(desk)
    liste = services(desk)
    hors = any(s['lieu'] in HORS_UE for s in liste)
    clause = '\n'.join('- %s : %s.' % (s['nom'], s['usage']) for s in liste) or \
        '- Aucun service externe n’est activé à ce jour ; le cabinet informera le client de tout changement.'
    return {'date': (maintenant or datetime.now()).strftime('%d/%m/%Y'), 'cabinet': nom, 'barreau': barreau, 'sous_traitants': _sous_traitants(liste),
            'transferts': _transferts(liste), 'durees': _sur(lambda: _durees(desk), A_COMPLETER), 'mesures': _mesures(desk), 'services_clause': clause,
            'transferts_clause': ('Certains de ces services sont situés hors de l’Union européenne ; ces transferts sont encadrés par les garanties prévues '
                                  'aux articles 44 et suivants du RGPD.') if hors else ''}


def markdown(desk, genre, maintenant=None):
    if genre not in MODELES:
        raise Stop('document_inconnu')
    chemin = DOCS / MODELES[genre][0]
    if not chemin.is_file():
        raise Stop('document_inconnu')
    texte = chemin.read_text(encoding='utf-8')
    v = valeurs(desk, maintenant)
    if genre == 'confidentialite':   # note générale du logiciel, suivie des réglages actuels du cabinet
        texte = ('> **Aide à adapter et à valider par le cabinet, responsable du traitement.** Note du logiciel complétée par les réglages du '
                 '%s.\n\n' % v['date']) + texte.rstrip() + ('\n\n## Réglages actuels du cabinet\n\n### Services externes\n\n%s\n\n### Transferts hors de '
                                                             'l’Union européenne\n\n%s\n\n### Durées de conservation (indicatives)\n\n%s\n' % (
                                                                 v['sous_traitants'], v['transferts'], v['durees']))
    return re.sub(r'[ \t]+\n', '\n', re.sub(r'\{\{(\w+)\}\}', lambda m: v.get(m.group(1), m.group(0)), texte))


def _brut(texte):
    texte = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', texte)
    return texte.replace('**', '').replace('`', '').strip()


def paragraphes(md):
    """Markdown simple → paragraphes du générateur Word existant (``bibliotheque5639.build_docx``)."""
    out = []
    for ligne in md.splitlines():
        s = ligne.strip()
        if not s or re.fullmatch(r'\|?[\s:|-]+\|?', s) and '-' in s:
            continue
        if s.startswith('# '):
            out.append((_brut(s[2:]), 'titre'))
        elif s.startswith('#'):
            out.append((_brut(s.lstrip('#')), 'article'))
        elif s.startswith(('- ', '* ')):
            out.append((_brut(s[2:]), 'liste'))
        elif s.startswith('|'):
            out.append((' — '.join(_brut(c) for c in s.strip('|').split('|')), 'liste'))
        elif s.startswith('>'):
            if out and out[-1][1] == 'note':
                out[-1] = (out[-1][0] + ' ' + _brut(s.lstrip('> ')), 'note')
            else:
                out.append((_brut(s.lstrip('> ')), 'note'))
        else:
            out.append((_brut(s), 'texte'))
    return out


def docx(desk, genre, maintenant=None):
    from .bibliotheque5639 import build_docx
    return build_docx(paragraphes(markdown(desk, genre, maintenant)), 'fr', notice=False)


def telecharger(desk, prefix, genre, fmt):
    if genre not in MODELES or fmt not in ('md', 'docx'):
        raise Stop('document_inconnu')
    nom = MODELES[genre][1] + ('.docx' if fmt == 'docx' else '.md')
    corps = docx(desk, genre) if fmt == 'docx' else markdown(desk, genre).encode('utf-8')
    desk.audit('rgpd56113_document', {'document': genre, 'format': fmt})
    return {'status': '200 OK', 'kind': DOCX_MIME if fmt == 'docx' else 'text/markdown; charset=utf-8', 'body': corps,
            'headers': [('Cache-Control', 'private, no-store'), ('Content-Disposition', "attachment; filename*=UTF-8''" + quote(nom))]}
