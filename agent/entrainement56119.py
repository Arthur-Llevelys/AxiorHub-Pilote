"""5.6.119 (lot F, F6) : entraînement simplifié d'un modèle au style et aux trames du cabinet (Paramètres › IA, serveur installé par paquet).

AxiorHub vérifie que la machine le permet, fait installer ce qu'il faut (action root ``activer_entrainement``), prépare un jeu de données
PSEUDONYMISÉ, choisit les réglages, fait entraîner en tâche de fond, compare au modèle d'origine et ne propose l'adoption que si le modèle
entraîné ne fait moins bien sur aucune tâche qualifiée.

- **F6.1 Capacité mesurée** : verdict par carte (``capacite`` du module root voisin, appelé ici en lecture seule sur la mesure du lanceur),
  taille maximale entraînable affichée (« jusqu'à 14 milliards de paramètres en QLoRA sur une carte de 16 Go »).
- **F6.2** : « Activer l'entraînement » (récapitulatif : plusieurs Go à télécharger, durée ; progression, Annuler) ; en cas d'échec le
  lanceur revient seul à l'installation précédente et l'écran dit « L'entraînement ne peut pas être activé sur ces cartes : <raison> ».
- **F6.3 Données** : sources cochées par l'administrateur (décision 11 : modèles d'actes, trames et corrections apprises cochés ; livrables
  validés décochés ; réponses types décochées) ; exclus d'office : dossiers réservés, dossiers exclus des envois (politique du cabinet),
  correspondance entre avocats et pièces confidentielles (``confidentiel5664``), pièces adverses, tout document non validé, et tout si la
  mémoire est coupée par le réglage du cabinet ; pseudonymisation existante (``pseudo540.Pseudonymizer``) avant l'écriture, puis contrôle
  final qui REFUSE le jeu si un nom connu, une adresse électronique, un numéro (téléphone, IBAN, SIREN) ou une adresse postale reste en
  clair. Aperçu (exemples par type, dix tirés au hasard, taille), « Valider ce jeu de données ». Jeu gardé dans le dossier d'état
  (``entrainement56119/jeux/<id>``) avec la liste des documents sources ; jamais envoyé hors du serveur. Une part des exemples (un sur dix)
  est mise de côté dès la préparation et n'est jamais donnée à l'entraînement.
- **F6.4 Réglages et lancement** : modèle de base choisi par le code (le meilleur du catalogue qualifié qui tient en QLoRA sur une carte, de
  la même famille que le modèle de conversation si possible) ; rang, longueur des séquences, époques, taux, taille de lot déduits de la
  mémoire et du nombre d'exemples (``reglages_auto``, règles écrites et testées), modifiables dans « Réglages avancés » ; « Lancer cette
  nuit » (22 h – 6 h par défaut, décision 12) ou tout de suite. Pendant l'entraînement, les rôles Rapide et Complexe passent sur Ollama
  (« Entraînement en cours : réponses par Ollama jusqu'à 06 h 00 ») et sont remis à la fin (``terminer``).
- **F6.5 Comparaison** : cinquante cas fictifs de la qualification et exemples mis de côté, pour le modèle de base et le modèle entraîné ;
  tableau « Avant / Après » par tâche avec des réponses côte à côte ; « Adopter ce modèle » seulement si aucun score ne baisse ; versions
  gardées, « Revenir au modèle précédent » ; fiche du modèle (date, sources, réglages, scores). Rien n'est supprimé.

5.6.120 (lot AU, audit 5.6.119) :
- B119-03 : les livrables validés sont lus par le lecteur du format (Word : ``bibliotheque_word5640.docx_text`` ; PDF : lecteur PDF du produit
  ``offre56109.texte_pdf``, et un PDF qui porte du texte caché (``pdfmasque5677``) est écarté ; texte et Markdown : UTF-8 strict) ; tout autre
  format est ignoré (jamais des octets décodés comme du texte).
- B119-04 : une comparaison n'est exploitable que si les deux évaluations portent sur les mêmes tâches, avec des scores numériques finis
  entre 0 et 1 (jamais un booléen, une valeur absente, NaN ou un infini) ; l'adoption exige aucune baisse ET un gain sur au moins une tâche.
  Chaque nouvelle comparaison, même inexploitable, remplace l'admissibilité précédente de sa version. Les comparaisons sont marquées
  ``validation_version`` : une comparaison antérieure (sans ce marqueur) n'autorise plus l'adoption ; elle reste affichée et gardée, avec
  « Comparer à nouveau » (rien n'est effacé).

À vérifier sur une vraie installation : l'API d'entraînement, de suivi et d'export d'Unsloth Studio, et l'appel du modèle entraîné avant
adoption (nom ``cabinet-v<n>``) ; l'évaluation passe par une fonction injectable (``evaluer``).
"""
from html import escape as e
import json
import math
from pathlib import Path
import random
import re
import secrets

from . import masquage56120
from .common import Stop

CLE = 'entrainement56119:etat'
SOURCES = {'trames': 'Modèles d’actes et trames', 'corrections': 'Corrections apprises', 'livrables': 'Livrables validés par un avocat',
           'reponses': 'Réponses types'}
COCHEES_DEFAUT = ('trames', 'corrections')        # décision 11 (2026-12-07)
VERDICTS = {'possible': 'Entraînement possible', 'compatibilite': 'Possible avec réglage de compatibilité', 'impossible': 'Impossible sur cette machine'}
VALIDATION = 1                                    # B119-04 : version du contrôle des scores (comparaison sans ce marqueur : à refaire)
EXTENSIONS_LIVRABLES = ('.docx', '.pdf', '.txt', '.md')   # B119-03 : formats lus par un lecteur qualifié ; tout autre format est ignoré
PART_MISE_DE_COTE = 10                            # un exemple sur dix, jamais vu à l'entraînement
NUIT = ('22:00', '06:00')                          # décision 12 (2026-12-07)
TACHES_HORS_QUALIF = {'mis_de_cote': 'Exemples du cabinet mis de côté'}
MESSAGES = {
    'entrainement_impossible': 'L’entraînement ne peut pas être activé sur ces cartes : %s',
    'entrainement_non_active': 'Activez d’abord l’entraînement.',
    'politique_entrainement_illisible': 'Impossible de vérifier les exclusions du cabinet. Préparation suspendue.',
    'jeu_introuvable': 'Jeu de données introuvable.',
    'jeu_non_valide': 'Validez d’abord ce jeu de données.',
    'jeu_vide': 'Aucun exemple utilisable dans les sources cochées.',
    'jeu_identifiant_en_clair': 'Jeu de données refusé : une donnée identifiante reste en clair après la pseudonymisation (%s).',
    'source_inconnue': 'Source inconnue.',
    'aucune_source': 'Cochez au moins une source.',
    'aucun_entrainement': 'Aucun entraînement en cours.',
    'comparaison_requise': 'Comparez d’abord le modèle entraîné au modèle d’origine.',
    'adoption_refusee': 'Adoption refusée : le modèle entraîné fait moins bien sur au moins une tâche qualifiée.',
    'comparaison_incomplete': 'Comparaison inexploitable : des scores sont absents, invalides ou portent sur des tâches différentes. Le modèle en service est conservé.',
    'comparaison_sans_gain': 'Aucune amélioration mesurée : le modèle en service est conservé.',
    'comparaison_avec_gain': 'Amélioration mesurée sans baisse sur les tâches comparées : vous pouvez adopter ce modèle.',
    'comparaison_a_refaire': 'Cette comparaison a été faite avant le contrôle actuel des scores : comparez à nouveau avant d’adopter ce modèle.',
    'aucun_modele_adopte': 'Aucun modèle entraîné n’est en service.',
    'version_inconnue': 'Version inconnue.',
    'base_hors_capacite': 'Ce modèle de base ne tient pas en QLoRA sur une carte de cette machine.',
}
IDENTIFIANTS = (('adresse électronique', re.compile(r'[\w.+-]+@[\w-]+(?:\.[\w-]+)+')),
                ('téléphone', masquage56120.TELEPHONE_FR_LARGE),   # 5.6.120 (lot QA, Q1) : motif partagé
                ('IBAN', re.compile(r'\bFR\d{2}(?:\s?[0-9A-Z]{4}){5,6}\b')),
                ('adresse postale', re.compile(r'(?i)\b\d{1,4}(?:\s?(?:bis|ter))?,?\s+(?:rue|avenue|av\.|boulevard|bd|chemin|place|allée|impasse|quai|route)\s+\w+')))


def message(code, detail=''):
    texte = MESSAGES.get(str(code).split(':')[0], str(code).replace('_', ' '))
    return texte % detail if '%s' in texte else texte


def _U():
    from . import unsloth_serveur56119 as U
    return U


def etat(desk):
    v = desk.settings(CLE, None)
    return dict(v) if isinstance(v, dict) else {'jeux': {}, 'comparaisons': {}}


def _poser(desk, valeur):
    desk.setting(CLE, valeur)
    return valeur


def dossier_jeux(desk):
    return Path(str(desk.c['state_dir'])) / 'entrainement56119' / 'jeux'


# ================================================================================================ F6.1 capacité
def capacite(desk, etat_moteur=None):
    U = _U()
    R = U.racine()
    etat_moteur = U._etat_sur(desk) if etat_moteur is None else etat_moteur
    machine = dict((etat_moteur.get('recapitulatif') or {}).get('machine') or {})
    direct = U.cartes_en_direct(desk)
    if direct and all(c.get('vram_total') for c in direct):
        machine['cartes'] = direct
    return R.entrainement().capacite(R, machine)


def base_choisie(cap, famille=''):
    """Meilleur modèle du catalogue qualifié qui tient en QLoRA sur une carte (``milliards`` au plus la capacité), de la même famille que
    le modèle de conversation quand c'est possible ; '' si aucun."""
    R = _U().racine()
    tiennent = [(k, m) for k, m in R.CATALOGUE.items() if m['milliards'] <= cap.get('milliards_max', 0)]
    if not tiennent:
        return ''
    tiennent.sort(key=lambda km: ((km[1].get('famille') == famille) if famille else 0, km[1]['milliards']), reverse=True)
    return tiennent[0][0]


def reglages_auto(vram_octets, n_exemples, milliards):
    """Règles écrites : rang LoRA 16 (8 sous 12 Go ou pour un modèle de plus de 12 milliards sur 16 Go), séquences 2 048 (1 024 sous 12 Go),
    époques 3 sous 500 exemples, 2 sous 5 000, 1 au-delà ; taux 2e-4 (1e-4 au-delà de 5 000 exemples) ; lot 2 (1 sous 12 Go ou au-delà de
    12 milliards)."""
    gio = float(vram_octets or 0) / 1024 ** 3
    petite = gio < 12
    gros = milliards > 12
    return {'rang': 8 if petite or (gros and gio < 20) else 16, 'sequence': 1024 if petite else 2048,
            'epoques': 3 if n_exemples < 500 else (2 if n_exemples < 5000 else 1), 'taux': 2e-4 if n_exemples < 5000 else 1e-4,
            'lot': 1 if petite or gros else 2}


# ================================================================================================ F6.3 données
def _caches(desk):
    from .corrections56119 import _reserves, _exclus_politique
    from .membres5650 import viewer_hidden
    reserves, exclus = _reserves(desk), _exclus_politique(desk)
    if reserves is None or exclus is None:
        raise Stop('politique_entrainement_illisible')
    return reserves | exclus | set(viewer_hidden())


def _confidentiel(nom, texte):
    try:
        from .confidentiel5664 import is_confidential
        return bool(is_confidential(nom, texte[:20000]))
    except Exception:   # noqa: BLE001 — doute : exclu
        return True


def _texte_xml(xml):
    xml = re.sub(r'</w:p>', '\n', xml)
    return re.sub(r'\s+\n', '\n', re.sub(r'<[^>]+>', '', xml)).strip()


def collecter_trames(desk):
    from . import trames56117 as T
    out = []
    for type_acte, (nom, fn) in T.TRAMES.items():
        try:
            texte = _texte_xml(fn())
        except Exception:   # noqa: BLE001
            continue
        out.append({'type': 'trames', 'source': 'trame:%s' % type_acte, 'dossier': '', 'nom': nom,
                    'instruction': 'Rédige la trame « %s » du cabinet.' % nom, 'sortie': texte})
    return out


def texte_livrable(nom, brut):
    """B119-03 : texte d'un livrable par le lecteur de son format ; ``''`` si le format n'est pas pris en charge ou si le fichier ne se lit
    pas (PDF sans texte, chiffré ou portant du texte caché ; texte qui n'est pas de l'UTF-8). Jamais d'exception."""
    extension = Path(str(nom or '')).suffix.lower()
    if extension not in EXTENSIONS_LIVRABLES or not brut:
        return ''
    try:
        if extension == '.docx':
            from .bibliotheque_word5640 import docx_text
            return docx_text(brut) or ''
        if extension == '.pdf':
            if not brut.startswith(b'%PDF-'):
                return ''
            from .offre56109 import texte_pdf
            texte = texte_pdf(brut)
            if not texte or not texte.strip():
                return ''
            from .pdfmasque5677 import hidden_pages
            if hidden_pages(brut):              # texte invisible pour l'avocat : jamais appris (piège possible)
                return ''
            return texte.replace('\x00', '')
        return brut.decode('utf-8-sig')         # texte et Markdown : UTF-8 strict, jamais de caractères de remplacement
    except Exception:   # noqa: BLE001 — fichier illisible : ignoré
        return ''


def collecter_livrables(desk, selection=None):
    """Livrables VALIDÉS par un avocat (registre des documents préparés, relecture « reviewed », version courante), texte lu sur le disque
    par le lecteur de son format (``texte_livrable``)."""
    out = []
    try:
        rows = desk.db.execute("SELECT document_id,matter_id,kind,title,path FROM prepared_items5689 WHERE review_state='reviewed' AND lifecycle='current'").fetchall()
    except Exception:   # noqa: BLE001 — registre absent
        return out
    racine = Path(str((desk.c.get('nextcloud') or {}).get('local_path') or ''))
    if not racine.is_absolute() or not racine.is_dir():
        return []
    racine = racine.resolve()
    for r in rows:
        if selection is not None and r['matter_id'] not in selection:
            continue
        try:
            chemin = (racine / str(r['path']).lstrip('/')).resolve(strict=True)
        except (OSError, ValueError, RuntimeError):
            continue
        if not chemin.is_relative_to(racine):
            continue
        if chemin.suffix.lower() not in EXTENSIONS_LIVRABLES:
            continue                            # aucun ZIP, image ou tableur lu comme une suite de caractères
        try:
            brut = chemin.read_bytes() if chemin.is_file() and chemin.stat().st_size < 20_000_000 else b''
        except OSError:
            brut = b''
        texte = texte_livrable(chemin.name, brut)
        if texte.strip():
            if selection is not None and len(out) >= 300:
                raise Stop('limite')
            out.append({'type': 'livrables', 'source': 'livrable:%s' % r['document_id'], 'dossier': r['matter_id'] or '', 'nom': r['title'],
                        'chemin': str(r['path']), 'genre': r['kind'], 'instruction': 'Rédige « %s » (%s).' % (r['title'], r['kind']), 'sortie': texte})
    return out


def collecter_reponses(desk):
    """Réponses types : réponses relues et validées par un avocat avant dépôt (``manual_drafts``, ``decided_by``)."""
    out = []
    try:
        rows = desk.db.execute('SELECT mail_key,data FROM manual_drafts').fetchall()
    except Exception:   # noqa: BLE001
        return out
    for r in rows:
        try:
            data = json.loads(r['data'] or '{}')
        except ValueError:
            continue
        corps = str(((data.get('result') or {}).get('body')) or '')
        if data.get('decided_by') and (data.get('result') or {}).get('requires_decision') is False and corps.strip():
            out.append({'type': 'reponses', 'source': 'reponse:%s' % r['mail_key'][:16], 'dossier': str(data.get('matter') or ''),
                        'nom': str(data.get('subject') or 'réponse'), 'instruction': 'Réponds au courriel « %s ».' % str(data.get('subject') or ''),
                        'sortie': corps})
    return out


def collecter_corrections(desk):
    """Paires « avant / après » des corrections apprises (lot B1, ``corrections56119``) quand le module est présent."""
    try:
        from . import corrections56119 as C
        paires = C.paires_pour_entrainement(desk)
    except Exception:   # noqa: BLE001 — lot B1 absent de cette version : aucune paire
        return []
    return [{'type': 'corrections', 'source': 'correction:%s' % p.get('id', ''), 'dossier': str(p.get('dossier') or ''), 'nom': 'correction',
             'instruction': 'Corrige ce passage selon l’usage du cabinet :\n' + str(p.get('avant') or ''), 'sortie': str(p.get('apres') or '')}
            for p in paires or () if isinstance(p, dict) and p.get('avant') and p.get('apres')]


COLLECTEURS = {'trames': collecter_trames, 'corrections': collecter_corrections, 'livrables': collecter_livrables, 'reponses': collecter_reponses}


def exclure(desk, exemples):
    """(gardés, exclus par motif) : dossiers réservés ou exclus, confidentiel ou correspondance entre avocats, pièces adverses, mémoire coupée."""
    caches = _caches(desk)
    try:
        from .memoire5688 import reglages
        memoire = reglages(desk)['actif']
    except Exception:   # noqa: BLE001
        memoire = False
    gardes, exclus = [], {}

    def ex(motif):
        exclus[motif] = exclus.get(motif, 0) + 1
    from .banc_missions56120 import MARQUE as banc_missions   # 5.6.120 (PV4) : les cas du banc de missions sont réservés à l'évaluation
    for x in exemples:
        nom = '%s %s' % (x.get('nom') or '', x.get('chemin') or '')
        if banc_missions in '%s %s %s' % (nom, x.get('instruction') or '', x.get('sortie') or ''):
            ex('cas réservé à l’évaluation (banc de missions)')
        elif not memoire and x['type'] != 'trames':
            ex('mémoire coupée par le réglage du cabinet')
        elif x.get('dossier') and x['dossier'] in caches:
            ex('dossier réservé ou exclu')
        elif re.search(r'(?i)advers|pi[eè]ces?[ _-]?adverse', nom) or x.get('genre') in ('piece_adverse', 'pieces_adverses'):
            ex('pièce adverse')
        elif _confidentiel(nom, (x.get('instruction') or '') + '\n' + (x.get('sortie') or '')):
            ex('confidentiel ou correspondance entre avocats')
        else:
            gardes.append(x)
    return gardes, exclus


def _luhn(chiffres):
    total = 0
    for i, c in enumerate(reversed(chiffres)):
        n = int(c) * (2 if i % 2 else 1)
        total += n - 9 if n > 9 else n
    return total % 10 == 0


def controle_final(desk, textes, connus=None):
    """Motifs des données identifiantes restées en clair (vide : bon). Noms et sociétés connus du cabinet, adresses électroniques,
    téléphones, IBAN, SIREN (clé de Luhn), adresses postales."""
    if connus is None:
        try:
            from .pseudo540 import known_entities
            connus = [str(t[0]) for t in known_entities(desk.c) if t and len(str(t[0])) >= 3]
        except Exception:   # noqa: BLE001 — registre illisible : refus prudent
            return ['registre des identités illisible']
    motifs = set()
    for t in textes:
        for libelle, rx in IDENTIFIANTS:
            if rx.search(t):
                motifs.add(libelle)
        for _, _, m in masquage56120.reperer(t, ('CA',), seulement=True):   # 5.6.120 (lot QA, Q1) : formats canadiens, toujours cumulés
            if m.nom != 'nas':       # neuf chiffres validés par Luhn : déjà relevés ci-dessous (« SIREN »)
                motifs.add(masquage56120.LIBELLES.get(m.nom, m.nom))
        for m in re.finditer(r'(?<!\d)(\d{3})\s?(\d{3})\s?(\d{3})(?!\d)', t):
            if _luhn(''.join(m.groups())):
                motifs.add('SIREN')
        bas = t.lower()
        for n in connus:
            if re.search(r'(?<![\w])' + re.escape(n.lower()) + r'(?![\w])', bas):
                motifs.add('nom connu du cabinet')
                break
    return sorted(motifs)


def preparer(desk, acteur, data, collecteurs=None):
    """Prépare un jeu de données : collecte des sources cochées, exclusions, pseudonymisation, contrôle final, mise de côté d'un exemple
    sur dix, écriture dans le dossier d'état. Rend l'aperçu."""
    from .pseudo540 import Pseudonymizer
    choisies = [s for s in SOURCES if data.get(s) in (True, '1', 'on', 'oui', 'true')]
    if any(k not in SOURCES for k in data.get('sources') or ()):
        raise Stop('source_inconnue')
    choisies = choisies or [s for s in (data.get('sources') or ()) if s in SOURCES]
    if not choisies:
        raise Stop('aucune_source')
    collecteurs = collecteurs or COLLECTEURS
    brut = []
    for s in choisies:
        brut += collecteurs[s](desk)
    gardes, exclus = exclure(desk, brut)
    if not gardes:
        raise Stop('jeu_vide')
    ps = Pseudonymizer(desk.c)
    lignes = []
    for x in gardes:
        lignes.append({'type': x['type'], 'source': x['source'], 'instruction': ps.text(x['instruction']), 'sortie': ps.text(x['sortie'])})
    restes = controle_final(desk, [l['instruction'] + '\n' + l['sortie'] for l in lignes])
    if restes:
        desk.audit('entrainement56119_jeu_refuse', {'motifs': restes, 'par': str(acteur)[:120]})
        raise Stop('jeu_identifiant_en_clair:' + ', '.join(restes))
    ident = secrets.token_hex(16)
    alea = random.Random(ident)
    alea.shuffle(lignes)
    cote = lignes[::PART_MISE_DE_COTE] if len(lignes) >= 2 else []
    entr = [l for i, l in enumerate(lignes) if i % PART_MISE_DE_COTE != 0] if cote else lignes
    d = dossier_jeux(desk) / ident
    d.mkdir(parents=True, exist_ok=True)

    def jsonl(rows):
        return ''.join(json.dumps({'messages': [{'role': 'user', 'content': r['instruction']}, {'role': 'assistant', 'content': r['sortie']}],
                                   'type': r['type']}, ensure_ascii=False) + '\n' for r in rows)
    (d / 'train.jsonl').write_text(jsonl(entr), encoding='utf-8', newline='\n')
    (d / 'test.jsonl').write_text(jsonl(cote), encoding='utf-8', newline='\n')
    (d / 'sources.json').write_text(json.dumps({'sources': sorted({x['source'] for x in gardes}), 'exclus': exclus, 'categories': choisies},
                                               ensure_ascii=False, indent=1), encoding='utf-8', newline='\n')
    par_type = {}
    for l in lignes:
        par_type[l['type']] = par_type.get(l['type'], 0) + 1
    fiche = {'id': ident, 'statut': 'a_valider', 'le': desk.now(), 'par': str(acteur)[:120], 'categories': choisies, 'par_type': par_type,
             'exemples': len(entr), 'mis_de_cote': len(cote), 'taille': (d / 'train.jsonl').stat().st_size, 'exclus': exclus}
    v = etat(desk)
    v.setdefault('jeux', {})[ident] = fiche
    _poser(desk, v)
    desk.audit('entrainement56119_jeu_prepare', {'jeu': ident, 'exemples': len(entr), 'exclus': exclus, 'par': str(acteur)[:120]})
    return {'ok': True, 'jeu': ident, 'apercu': apercu(desk, ident),
            'message': 'Jeu de données préparé : %d exemple(s) pseudonymisé(s), %d mis de côté pour la comparaison. Relisez l’aperçu puis validez.' % (len(entr), len(cote))}


def apercu(desk, ident, n=10):
    fiche = (etat(desk).get('jeux') or {}).get(ident)
    if not fiche or not re.fullmatch(r'[0-9a-f]{32}', ident):
        raise Stop('jeu_introuvable')
    try:
        lignes = [json.loads(l) for l in (dossier_jeux(desk) / ident / 'train.jsonl').read_text(encoding='utf-8').splitlines() if l.strip()]
    except (OSError, ValueError):
        raise Stop('jeu_introuvable') from None
    tires = random.Random(ident + 'apercu').sample(lignes, min(n, len(lignes)))
    return {'fiche': fiche, 'exemples': [{'type': x.get('type'), 'question': x['messages'][0]['content'][:600], 'reponse': x['messages'][1]['content'][:1200]}
                                         for x in tires]}


def valider(desk, acteur, ident):
    v = etat(desk)
    fiche = (v.get('jeux') or {}).get(str(ident or ''))
    if not fiche:
        raise Stop('jeu_introuvable')
    fiche.update(statut='valide', valide_le=desk.now(), valide_par=str(acteur)[:120])
    _poser(desk, v)
    desk.audit('entrainement56119_jeu_valide', {'jeu': ident, 'par': str(acteur)[:120]})
    return {'ok': True, 'message': 'Jeu de données validé : il peut servir à l’entraînement.'}


# ================================================================================================ F6.4 lancement, rôles, suivi
def _roles_vers_ollama(desk, acteur):
    from . import moteur56118 as M
    avant = M.roles_actuels(desk.c)
    sauve = {r: avant[r]['modele'] for r in ('rapide', 'complexe') if avant[r]['sur_moteur']}
    for r in sauve:
        M.appliquer_role(desk, acteur, {'role': r, 'moteur': 'ollama', 'modele': ''})
    return sauve


def lancer(desk, acteur, data):
    U = _U()
    em = U._etat_sur(desk)
    ent = etat_effectif(desk, em.get('entrainement') or {})
    if ent.get('etat') not in ('active', 'termine', 'annule', 'adopte'):
        raise Stop('entrainement_non_active')
    v = etat(desk)
    jeu = str(data.get('jeu') or '')
    fiche = (v.get('jeux') or {}).get(jeu)
    if not fiche:
        raise Stop('jeu_introuvable')
    if fiche.get('statut') != 'valide':
        raise Stop('jeu_non_valide')
    cap = capacite(desk, em)
    base = str(data.get('base') or '') or base_choisie(cap, U.racine().CATALOGUE.get(em.get('modele') or '', {}).get('famille', ''))
    if not base or U.racine().CATALOGUE.get(base, {}).get('milliards', 999) > cap.get('milliards_max', 0):
        raise Stop('base_hors_capacite')
    vram = max([c['vram_total'] for c in cap['cartes'] if c['verdict'] != 'impossible'] or [0])
    regl = reglages_auto(vram, fiche['exemples'], U.racine().CATALOGUE[base]['milliards'])
    for k in regl:                      # « Réglages avancés » : valeurs modifiées par l'administrateur, validées par le lanceur root
        if data.get(k) not in (None, ''):
            regl[k] = data[k]
    nuit = data.get('nuit') not in (False, '0', 'non', 'false', None) if 'nuit' in data else True
    corps = dict(regl, action='entrainer', base=base, jeu=jeu, nuit=bool(nuit), debut=str(data.get('debut') or NUIT[0]), fin=str(data.get('fin') or NUIT[1]),
                 cle=data.get('cle'))
    out = U.demander(desk, (acteur, 'administrateur'), corps)
    sauve = _roles_vers_ollama(desk, acteur) if not nuit else {}
    v = etat(desk)
    v['en_cours'] = {'jeu': jeu, 'base': base, 'reglages': regl, 'nuit': bool(nuit), 'roles_sauves': sauve, 'debut': corps['debut'], 'fin': corps['fin'],
                     'lance_le': desk.now()}
    _poser(desk, v)
    desk.audit('entrainement56119_lance', {'jeu': jeu, 'base': base, 'nuit': bool(nuit), 'par': str(acteur)[:120]})
    out['message'] = ('Entraînement programmé cette nuit (%s – %s) : les rôles passeront sur Ollama pendant ce temps.' % (corps['debut'], corps['fin'])
                      if nuit else 'Entraînement lancé : réponses par Ollama jusqu’à la fin.')
    return out


def etat_effectif(desk, ent):
    """État de l'entraînement vu par l'interface : « termine » dès que la fin a été constatée ici (le lanceur ne le sait pas encore)."""
    ent = dict(ent or {})
    dernier = etat(desk).get('dernier') or {}
    if ent.get('etat') in ('en_cours', 'pause') and dernier.get('version') and dernier.get('version') == ent.get('version'):
        ent['etat'] = 'termine'
    return ent


def annonce(desk):
    """Message de l'assistant pendant l'entraînement (« Entraînement en cours : réponses par Ollama jusqu'à 06 h 00 »), ou ''."""
    U = _U()
    ent = etat_effectif(desk, U._etat_sur(desk).get('entrainement') or {})
    if ent.get('etat') not in ('en_cours', 'pause'):
        return ''
    fin = str((etat(desk).get('en_cours') or {}).get('fin') or NUIT[1])
    return 'Entraînement en cours : réponses par Ollama jusqu’à %s.' % fin.replace(':', ' h ')


def progression(desk, http=None):
    """Suivi (étape, perte, temps restant) lu sur Unsloth (127.0.0.1, clé au coffre) ; None si indisponible."""
    from . import moteur56118 as M
    f = M.fournisseur(desk.c)
    if not f:
        return None
    try:
        d = (http or M.client(f, 10)).json('GET', '/api/train/status')
    except Stop:
        return None
    if not isinstance(d, dict):
        return None
    try:
        etapes = max(0, int(d.get('etapes') or 0))
        fait = max(0, int(d.get('etape') or 0))
    except (TypeError, ValueError, OverflowError):
        return None
    return {'etat': str(d.get('etat') or ''), 'etape': fait, 'etapes': etapes, 'pourcent': min(100, fait * 100 // etapes) if etapes else 0,
            'perte': d.get('perte'), 'reste_s': d.get('reste_s')}


def terminer(desk, acteur, prog=None):
    """Fin constatée : rôles remis sur Unsloth comme avant l'entraînement ; rend True si quelque chose a été remis."""
    from . import moteur56118 as M
    prog = progression(desk) if prog is None else prog
    v = etat(desk)
    en = v.get('en_cours') or {}
    if not en or not prog or prog.get('etat') not in ('termine', 'echec', 'annule'):
        return False
    for role, modele in (en.get('roles_sauves') or {}).items():
        M.appliquer_role(desk, acteur, {'role': role, 'moteur': M.ID, 'modele': modele})
    v['dernier'] = dict(en, fin_le=desk.now(), resultat=prog.get('etat'),
                        version=((_U()._etat_sur(desk).get('entrainement') or {}).get('version')))
    v['en_cours'] = {}
    _poser(desk, v)
    desk.audit('entrainement56119_termine', {'resultat': prog.get('etat'), 'roles_remis': sorted(en.get('roles_sauves') or {}), 'par': str(acteur)[:120]})
    return True


# ================================================================================================ F6.5 comparaison, adoption, retour
def _evaluer_par_defaut(desk, modele, cas_qualif, mis_de_cote):
    """Score par tâche d'un modèle servi par Unsloth (à vérifier : nom du modèle entraîné avant adoption) : qualification56118 sur les
    cinquante cas fictifs, et recouvrement des mots pour les exemples mis de côté."""
    from . import moteur56118 as M
    from . import qualification56118 as Q
    f = M.fournisseur(desk.c)
    http = M.client(f, 240)

    def appeler(messages, schema=None, sortie_max=600):
        corps = {'model': modele, 'messages': messages, 'stream': False, 'temperature': 0, 'max_tokens': sortie_max or 600}
        if schema:
            corps['response_format'] = {'type': 'json_schema', 'json_schema': {'name': 'reponse', 'schema': schema}}
        if f.get('famille') == 'unsloth':
            corps['enable_tools'] = False
        d = http.json('POST', '/v1/chat/completions', corps)
        return str(d['choices'][0]['message'].get('content') or '')
    scores, exemples = {}, []
    mesure = Q.mesurer(cas_qualif, appeler)
    for tache, s in (mesure.get('taches') or {}).items():      # part de cas justes, par tâche (mesurée, jamais estimée)
        scores[tache] = round(s['justes'] / s['cas'], 3) if s.get('cas') else 0.0
    total = 0.0
    for x in mis_de_cote:
        sortie = appeler(x['messages'][:1])
        attendu = set(x['messages'][1]['content'].lower().split())
        obtenu = set(sortie.lower().split())
        total += len(attendu & obtenu) / max(1, len(attendu | obtenu))
        if len(exemples) < 3:
            exemples.append({'question': x['messages'][0]['content'][:300], 'reponse': sortie[:600]})
    scores['mis_de_cote'] = round(total / max(1, len(mis_de_cote)), 3)
    return scores, exemples


def _score(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) and 0 <= x <= 1


def verdict(avant, apres):
    """B119-04 : ``(lignes, adoption_permise, motif)``. Exploitable seulement si les deux évaluations sont des dictionnaires non vides sur les
    mêmes tâches, aux scores numériques finis entre 0 et 1 ; adoption permise si aucune tâche ne baisse et qu'au moins une progresse."""
    if (not isinstance(avant, dict) or not isinstance(apres, dict) or not avant or set(avant) != set(apres)
            or not all(_score(x) for x in list(avant.values()) + list(apres.values()))):
        lignes = []
        if isinstance(avant, dict) and isinstance(apres, dict):     # affichage seulement (valeurs non numériques montrées « — »)
            lignes = [{'tache': str(t), 'avant': avant.get(t) if _score(avant.get(t)) else None, 'apres': apres.get(t) if _score(apres.get(t)) else None,
                       'baisse': False} for t in sorted(set(avant) | set(apres), key=str)]
        return lignes, False, 'comparaison_incomplete'
    lignes = [{'tache': t, 'avant': avant[t], 'apres': apres[t], 'baisse': apres[t] < avant[t]} for t in sorted(avant)]
    if any(l['baisse'] for l in lignes):
        return lignes, False, 'adoption_refusee'
    if not any(l['apres'] > l['avant'] for l in lignes):
        return lignes, False, 'comparaison_sans_gain'
    return lignes, True, 'comparaison_avec_gain'


def comparaison_valide(comp):
    """Comparaison faite avec le contrôle actuel des scores (B119-04) ; une comparaison antérieure reste gardée mais n'autorise rien."""
    return isinstance(comp, dict) and comp.get('validation_version') == VALIDATION


def comparer(desk, acteur, version, evaluer=None):
    """Tableau « Avant / Après » par tâche (modèle de base contre modèle entraîné), réponses côte à côte ; adoption permise seulement si
    la comparaison est exploitable, qu'aucun score ne baisse et qu'au moins un progresse (``verdict``). La comparaison remplace toujours
    l'admissibilité précédente de sa version, même inexploitable."""
    U = _U()
    em = U._etat_sur(desk)
    v_ent = next((x for x in em.get('versions_entrainees') or [] if x.get('version') == version), None)
    if not v_ent:
        raise Stop('version_inconnue')
    # Une exception pendant la nouvelle mesure ne doit pas laisser
    # l'autorisation de la précédente mesure en vigueur.
    tentative = secrets.token_hex(16)
    v = etat(desk)
    v.setdefault('comparaisons', {})[str(version)] = dict(
        le=desk.now(), lignes=[], adoption_permise=False, tentative=tentative,
        motif='comparaison_incomplete', validation_version=VALIDATION, exemples=[])
    _poser(desk, v)
    from . import qualification56118 as Q
    cas = Q.charger_jeu()
    try:
        cote = [json.loads(l) for l in (dossier_jeux(desk) / v_ent['jeu'] / 'test.jsonl').read_text(encoding='utf-8').splitlines() if l.strip()]
    except (OSError, ValueError):
        cote = []
    evaluer = evaluer or _evaluer_par_defaut
    base = U.racine().CATALOGUE[v_ent['base']]['alias']
    avant, ex_avant = evaluer(desk, base, cas, cote)
    apres, ex_apres = evaluer(desk, 'cabinet-v%d' % version, cas, cote)
    lignes, permis, motif = verdict(avant, apres)
    try:
        exemples = list(zip(ex_avant or [], ex_apres or []))[:3]
    except TypeError:
        exemples = []
    v = etat(desk)
    if v.get('comparaisons', {}).get(str(version), {}).get('tentative') != tentative:
        raise Stop('comparaison_incomplete')
    v.setdefault('comparaisons', {})[str(version)] = {'le': desk.now(), 'lignes': lignes, 'adoption_permise': permis, 'motif': motif,
                                                      'validation_version': VALIDATION, 'exemples': exemples}
    _poser(desk, v)
    desk.audit('entrainement56119_compare', {'version': version, 'adoption_permise': permis, 'motif': motif, 'par': str(acteur)[:120]})
    return {'ok': True, 'adoption_permise': permis, 'lignes': lignes, 'motif': motif, 'message': MESSAGES[motif]}


def adopter(desk, acteur, version, data=None):
    """Adoption : seulement sur une comparaison faite avec le contrôle actuel (``comparaison_valide``) et qui la permet."""
    comp = (etat(desk).get('comparaisons') or {}).get(str(version))
    if not comp:
        raise Stop('comparaison_requise')
    if not comparaison_valide(comp):
        raise Stop('comparaison_a_refaire')
    if comp.get('adoption_permise') is not True:
        motif = comp.get('motif')
        raise Stop(motif if motif in ('comparaison_incomplete', 'comparaison_sans_gain') else 'adoption_refusee')
    out = _U().demander(desk, (acteur, 'administrateur'), {'action': 'adopter', 'version': int(version), 'cle': (data or {}).get('cle')})
    v = etat(desk)
    v.setdefault('fiches', {})[str(version)] = fiche_modele(desk, version)
    _poser(desk, v)
    out['message'] = 'Adoption demandée : le serveur exporte le modèle entraîné (GGUF) et le charge pour la conversation.'
    return out


def revenir(desk, acteur, data=None):
    em = _U()._etat_sur(desk)
    if not em.get('modele_adopte'):
        raise Stop('aucun_modele_adopte')
    out = _U().demander(desk, (acteur, 'administrateur'), {'action': 'revenir_modele', 'cle': (data or {}).get('cle')})
    out['message'] = 'Retour au modèle précédent demandé.'
    return out


def fiche_modele(desk, version):
    em = _U()._etat_sur(desk)
    v_ent = next((x for x in em.get('versions_entrainees') or [] if x.get('version') == int(version)), {})
    jeu = (etat(desk).get('jeux') or {}).get(v_ent.get('jeu') or '', {})
    comp = (etat(desk).get('comparaisons') or {}).get(str(version), {})
    return {'version': int(version), 'date': v_ent.get('le', ''), 'base': v_ent.get('base', ''), 'categories': jeu.get('categories', []),
            'par_type': jeu.get('par_type', {}), 'reglages': v_ent.get('reglages', {}), 'scores': comp.get('lignes', [])}


# ================================================================================================ routes (m56118/moteur/serveur/entrainement/<action>)
def api(desk, acteur, action, data):
    U = _U()
    U.recevoir_remises(desk, acteur[0])
    if action == 'activer':
        return U.demander(desk, acteur, {'action': 'activer_entrainement', 'cle': data.get('cle')})
    if action == 'preparer':
        return preparer(desk, acteur[0], data)
    if action == 'valider':
        return valider(desk, acteur[0], data.get('jeu'))
    if action == 'lancer':
        return lancer(desk, acteur[0], data)
    if action in ('pause', 'reprendre', 'annuler'):
        return U.demander(desk, acteur, {'action': {'pause': 'entrainement_pause', 'reprendre': 'entrainement_reprendre',
                                                    'annuler': 'entrainement_annuler'}[action], 'cle': data.get('cle')})
    if action == 'terminer':
        fait = terminer(desk, acteur[0])
        return {'ok': True, 'message': 'Rôles remis sur Unsloth.' if fait else 'L’entraînement n’est pas terminé.'}
    if action == 'comparer':
        return comparer(desk, acteur[0], int(str(data.get('version') or '0') or 0))
    if action == 'adopter':
        return adopter(desk, acteur[0], int(str(data.get('version') or '0') or 0), data)
    if action == 'revenir':
        return revenir(desk, acteur[0], data)
    raise Stop('introuvable')


# ================================================================================================ écran
def _f(action, contenu, bouton, confirmation='', classe='ghost', id_=''):
    return ('<form class="m5-form m5-inline m119u-form" data-api="m56118/moteur/serveur/entrainement/%s" data-reload="1"%s%s>'
            '<input type="hidden" name="cle" value="%s">%s<button class="ax-btn %s" type="submit">%s</button></form>') % (
        action, (' data-confirm="%s"' % e(confirmation, quote=True)) if confirmation else '', (' id="%s"' % id_) if id_ else '',
        e(secrets.token_urlsafe(18), quote=True), contenu, classe, e(bouton))


def section_html(desk, prefix, etat_moteur):
    """Bloc « Entraînement » de la section du serveur (lecture seule : état du lanceur, réglage, fichiers du jeu ; aucun réseau)."""
    R = _U().racine()
    cap = capacite(desk, etat_moteur)
    ent = etat_effectif(desk, etat_moteur.get('entrainement') or {})
    v = etat(desk)
    lignes = ''.join('<tr><th scope="row">%s</th><td><span class="m118-badge m119e-%s">%s</span></td><td>%s</td></tr>' % (
        e('%s %s' % (c['fabricant'].upper(), c['gfx'] or c['carte'])), c['verdict'], e(VERDICTS[c['verdict']]),
        e(('jusqu’à %d milliards de paramètres en QLoRA sur une carte de %d Go' % (c['milliards_max'], round(c['vram_total'] / 1024 ** 3)))
          if c['verdict'] != 'impossible' else c['raison'])) for c in cap['cartes'])
    corps = ('<p class="ax-muted">Adapter un modèle au style et aux trames du cabinet : données pseudonymisées, entraînement en tâche de fond, comparaison '
             'avec le modèle d’origine avant toute adoption. Rien ne quitte le serveur.</p><div class="table"><table class="vf-table m118-table m119e-capacite">'
             '<thead><tr><th scope="col">Carte</th><th scope="col">Verdict</th><th scope="col">Détail</th></tr></thead><tbody>%s</tbody></table></div>') % (
        lignes or '<tr><td colspan="3">Aucune carte mesurée.</td></tr>')
    if cap['verdict'] != 'impossible':
        corps += '<p class="m119e-max" data-m119e-max="%d">Jusqu’à %d milliards de paramètres en QLoRA sur une carte de cette machine.</p>' % (
            cap['milliards_max'], cap['milliards_max'])
    if ent.get('etat') == 'impossible':
        corps += '<p class="ax-alert" role="status" data-m119e-impossible>%s</p>' % e(message('entrainement_impossible', ent.get('raison') or cap['raison']))
    if ent.get('etat') in (None, 'impossible') or not ent:
        if cap['verdict'] != 'impossible':
            corps += ('<p class="ax-muted">« Activer l’entraînement » réinstalle Unsloth Studio avec PyTorch (%s, plusieurs Go à télécharger, '
                      'environ 20 à 40 minutes) ; la conversation continue sur le moteur actuel et revient seule à l’installation précédente en cas '
                      'd’échec.</p>%s') % (e(cap['torch'].upper() or 'ROCm'), _f('activer', '', 'Activer l’entraînement', classe='', id_='m119e-activer'))
        return '<div class="m119u-carte" id="m119e"><h4>Entraînement</h4>%s</div>' % corps
    corps += '<p class="m119e-etat" data-m119e-etat="%s"><strong>%s</strong>%s</p>' % (
        e(str(ent.get('etat')), quote=True), e({'active': 'Entraînement activé', 'en_cours': 'Entraînement en cours', 'pause': 'Entraînement en pause',
                                                 'programme': 'Entraînement programmé cette nuit', 'termine': 'Entraînement terminé',
                                                 'annule': 'Entraînement annulé', 'adopte': 'Modèle entraîné en service'}.get(ent.get('etat'), 'Entraînement')),
        (' · %d carte(s) vue(s) par PyTorch' % ent['cartes_vues']) if ent.get('cartes_vues') else '')
    annonce_ = annonce(desk)
    if annonce_:
        corps += '<p class="ax-alert m119e-annonce" role="status">%s</p>' % e(annonce_)
    # données
    cases = ''.join('<label class="m118-case"><input type="checkbox" name="%s"%s> %s</label>' % (k, ' checked' if k in COCHEES_DEFAUT else '', e(l))
                    for k, l in SOURCES.items())
    corps += ('<h5>Données d’entraînement</h5><p class="ax-muted">Exclus d’office : dossiers réservés ou confidentiels, correspondance entre avocats, '
              'dossiers exclus par la politique du cabinet, pièces adverses, tout document non validé. Pseudonymisation obligatoire, puis contrôle '
              'final : un nom, un numéro ou une adresse restés en clair font refuser le jeu.</p>%s') % _f('preparer', cases, 'Préparer le jeu de données',
                                                                                                          id_='m119e-preparer')
    for ident, fiche in sorted((v.get('jeux') or {}).items(), key=lambda kv: kv[1].get('le', ''), reverse=True)[:3]:
        try:
            ap = apercu(desk, ident)
        except Stop:
            continue
        types = ' · '.join('%s : %d' % (SOURCES.get(t, t), n) for t, n in sorted(fiche['par_type'].items()))
        exclus = ' · '.join('%s : %d' % (k, n) for k, n in sorted((fiche.get('exclus') or {}).items())) or 'aucun'
        ex = ''.join('<li><strong>%s</strong><pre>%s</pre><pre>%s</pre></li>' % (e(SOURCES.get(x['type'], x['type'])), e(x['question'][:300]), e(x['reponse'][:500]))
                     for x in ap['exemples'])
        action = (_f('valider', '<input type="hidden" name="jeu" value="%s">' % ident, 'Valider ce jeu de données', classe='', id_='m119e-valider')
                  if fiche['statut'] == 'a_valider' else '<span class="m118-badge m118-ce_moteur">Validé</span>')
        lancer_ = ''
        if fiche['statut'] == 'valide' and ent.get('etat') in ('active', 'termine', 'annule', 'adopte'):
            em_base = base_choisie(cap, R.CATALOGUE.get(etat_moteur.get('modele') or '', {}).get('famille', ''))
            vram = max([c['vram_total'] for c in cap['cartes'] if c['verdict'] != 'impossible'] or [0])
            rg = reglages_auto(vram, fiche['exemples'], R.CATALOGUE[em_base]['milliards'] if em_base else 0)
            avances = ''.join('<label class="m118-l">%s<input name="%s" value="%s" inputmode="decimal" maxlength="8"></label>' % (e(l), k, e(str(rg[k]), quote=True))
                              for k, l in (('rang', 'Rang LoRA'), ('sequence', 'Longueur des séquences'), ('epoques', 'Époques'),
                                           ('taux', 'Taux d’apprentissage'), ('lot', 'Taille de lot')))
            lancer_ = ('<p class="ax-muted">Modèle de base : %s (QLoRA). Réglages calculés : rang %s, séquences %s, %s époque(s), taux %s, lot %s.</p>' % (
                e(R.CATALOGUE[em_base]['nom'] if em_base else '—'), rg['rang'], rg['sequence'], rg['epoques'], ('%g' % rg['taux']).replace('.', ','), rg['lot']) +
                _f('lancer', '<input type="hidden" name="jeu" value="%s"><input type="hidden" name="base" value="%s">'
                   '<label class="m118-case"><input type="checkbox" name="nuit" checked> Lancer cette nuit (%s – %s)</label>'
                   '<details class="m119e-avances"><summary>Réglages avancés</summary>%s</details>' % (ident, e(em_base, quote=True), NUIT[0], NUIT[1], avances),
                   'Lancer l’entraînement', classe='', id_='m119e-lancer'))
        corps += ('<div class="m119e-jeu" data-m119e-jeu="%s"><p><strong>Jeu du %s</strong> · %d exemple(s) · %d mis de côté · %s</p>'
                  '<p class="ax-muted">Par type : %s. Exclus : %s.</p><details><summary>Dix exemples à relire</summary><ol class="m119e-exemples">%s</ol></details>'
                  '%s%s</div>') % (ident, e(fiche['le'][:16].replace('T', ' ')), fiche['exemples'], fiche['mis_de_cote'],
                                   e(('%.1f Ko' % (fiche['taille'] / 1024)).replace('.', ',')), e(types), e(exclus), ex, action, lancer_)
    if ent.get('etat') in ('en_cours', 'pause'):     # suivi lu sur Unsloth (bouclage seulement, délai court)
        try:
            from . import moteur56118 as M
            f = M.fournisseur(desk.c)
            prog = progression(desk, M.client(f, 3)) if f else None
        except Stop:
            prog = None
        if prog and prog.get('etapes'):
            corps += ('<div class="m119e-suivi" data-m119e-suivi="%s"><progress max="100" value="%d" aria-label="Avancement de l’entraînement"></progress>'
                      '<p class="m5-status" role="status">Étape %d sur %d%s%s</p></div>') % (
                e(prog['etat'], quote=True), prog['pourcent'], prog['etape'], prog['etapes'],
                (' · perte %s' % prog['perte']) if prog.get('perte') is not None else '',
                (' · environ %d min restantes' % max(1, round(prog['reste_s'] / 60))) if prog.get('reste_s') else '')
    if ent.get('etat') in ('en_cours', 'pause', 'programme'):
        corps += '<div class="m118-boutons">%s%s%s</div>' % (
            _f('reprendre' if ent.get('etat') == 'pause' else 'pause', '', 'Reprendre' if ent.get('etat') == 'pause' else 'Pause'),
            _f('annuler', '', 'Annuler', 'Annuler l’entraînement ? Les fichiers sont gardés.'), _f('terminer', '', 'Constater la fin', id_='m119e-terminer'))
    versions = etat_moteur.get('versions_entrainees') or []
    adopte = (etat_moteur.get('modele_adopte') or {}).get('version')
    for x in sorted(versions, key=lambda x: x['version'], reverse=True)[:5]:
        comp = (v.get('comparaisons') or {}).get(str(x['version']))
        comp = comp if isinstance(comp, dict) else None
        bloc = '<div class="m119e-version" data-m119e-version="%d"><p><strong>Version %d</strong> · %s · base %s%s</p>' % (
            x['version'], x['version'], e(str(x.get('le', ''))[:16].replace('T', ' ')), e(R.CATALOGUE.get(x['base'], {}).get('nom', x['base'])),
            ' · <span class="m118-badge m118-ce_moteur">en service</span>' if adopte == x['version'] else '')
        if comp:
            valide = comparaison_valide(comp)
            lt = ''.join('<tr><th scope="row">%s</th><td>%s</td><td>%s</td><td>%s</td></tr>' % (
                e(str(_libelle_tache(str(l.get('tache') or '')))), e(_pc(l.get('avant'))), e(_pc(l.get('apres'))),
                '—' if not (_score(l.get('avant')) and _score(l.get('apres'))) else 'baisse' if l.get('baisse') else 'stable ou meilleur')
                for l in comp.get('lignes') or [] if isinstance(l, dict))
            cote = ''.join('<tr><td><pre>%s</pre></td><td><pre>%s</pre></td></tr>' % (e(a.get('reponse', '')), e(b.get('reponse', ''))) for a, b in comp.get('exemples') or [])
            bloc += ('<div class="table"><table class="vf-table m118-table m119e-comparaison"><thead><tr><th scope="col">Tâche</th><th scope="col">Avant</th>'
                     '<th scope="col">Après</th><th scope="col">Écart</th></tr></thead><tbody>%s</tbody></table></div>') % lt
            if cote:
                bloc += ('<details><summary>Réponses côte à côte</summary><div class="table"><table class="vf-table m118-table"><thead><tr><th scope="col">Modèle '
                         'd’origine</th><th scope="col">Modèle entraîné</th></tr></thead><tbody>%s</tbody></table></div></details>') % cote
            recomparer = _f('comparer', '<input type="hidden" name="version" value="%d">' % x['version'], 'Comparer à nouveau', id_='m119e-recomparer')
            if adopte == x['version']:
                pass                            # modèle en service : « Revenir au modèle précédent » plus bas
            elif not valide:                    # B119-04 : comparaison antérieure gardée et montrée, jamais une autorisation
                bloc += '<p class="ax-alert" role="status" data-m119e-a-refaire>%s</p>%s' % (e(MESSAGES['comparaison_a_refaire']), recomparer)
            elif comp.get('adoption_permise') is True:
                bloc += _f('adopter', '<input type="hidden" name="version" value="%d">' % x['version'], 'Adopter ce modèle', classe='', id_='m119e-adopter')
            else:
                bloc += '<p class="ax-alert" role="status" data-m119e-refus>%s</p>%s' % (
                    e(MESSAGES.get(comp.get('motif')) or MESSAGES['adoption_refusee']), recomparer)
        elif x.get('etat') != 'en_cours' or ent.get('etat') in ('termine', 'active', 'adopte'):
            bloc += _f('comparer', '<input type="hidden" name="version" value="%d">' % x['version'], 'Comparer au modèle d’origine', id_='m119e-comparer')
        bloc += '</div>'
        corps += bloc
    if adopte:
        corps += _f('revenir', '', 'Revenir au modèle précédent', 'Revenir au modèle précédent ? Le modèle entraîné reste gardé.', id_='m119e-revenir')
    return '<div class="m119u-carte" id="m119e"><h4>Entraînement</h4>%s</div>' % corps


def _pc(x):
    return '%d %%' % round(float(x) * 100) if _score(x) else '—'      # absent, NaN ou hors bornes (comparaisons anciennes) : « — »


def _libelle_tache(t):
    try:
        from .qualification56118 import TACHES
        return TACHES.get(t) or TACHES_HORS_QUALIF.get(t, t)
    except Exception:   # noqa: BLE001
        return TACHES_HORS_QUALIF.get(t, t)
