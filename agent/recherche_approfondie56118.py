"""5.6.118 (lot O, O4 et O5) : recherche approfondie à plusieurs agents pour la mission « conclusions en réponse ».

Principe (précision de l'avocat du 2026-12-05) : la mission principale est découpée PAR LE CODE en six sous-missions confiées à des agents
spécialisés ; chacune a son entrée, son schéma de sortie fermé, ses sources citées et son état (prévu, en cours, fait, à vérifier).

Aucun second moteur : chaque sous-mission est un groupe de tâches du parcours CONCLUSIONS (``parcours5614``) exécutées par ``taches5614``
(dépendances explicites, travaux de fond « task5614 », bail et génération, budget d'appels, pause, reprise après coupure, annulation et
correction ciblée valent pour l'ensemble). Les sous-missions indépendantes sont mises en file en même temps par ``taches5614.advance``
(plafond « concurrency ») ; avec un seul modèle local, le moteur les traite l'une après l'autre (file d'attente). Les tâches existantes sont
reprises telles quelles ; ce module n'ajoute que ce qui manquait :

1. **Analyse de l'adversaire** — C03, C05, C06, C07 existantes + C22 (fiche fermée : prétentions, dispositif, moyens numérotés, fins de
   non-recevoir et exceptions, demandes chiffrées dont article 700 et dépens, pièces invoquées et manquantes, parties adverses).
2. **Analyse de notre dossier** — C02, C04 existantes + C23 (lecture de nos pièces) et C24 (courriels du client) par les exécuteurs
   existants, + C25 (fiche fermée : chronologie datée et sourcée, pièces utiles, points faibles, éléments à demander au client).
3. **Droit et jurisprudence** — C08, C09 existantes (``legal_research.research_enabled_mcp`` : question pseudonymisée, connecteurs MCP
   configurés, seules les références revérifiées sur une source officielle sont citables) ; la question reçoit les questions de droit des
   moyens adverses (``questions_juridiques``), sans nom ni numéro.
4. **Recherches complémentaires** (facultatives) — C26 : registres publics (``registres5688`` : API Recherche d'entreprises, BODACC) pour
   les SIREN des parties adverses inscrits au dossier ou lus dans une pièce, sous la politique de sortie (``data_policy5689.exiger``,
   mode local strict : rien ne part) ; chaque transport est inscrit au journal des échanges du lot I2 (``echanges56118``). Aucune
   recherche internet n'est lancée sans la confirmation du texte exact par l'avocat (règle de ``recherche_publique5696``).
5. **Rédaction** — C10 à C17, C19 à C21 existantes (modèles et style du cabinet, réponse point par point, dispositif, bordereau à
   numérotation continue, pièces tamponnées, PDF, projet RPVA) ; elles reçoivent les fiches C22 et C25.
6. **Relecture contradictoire** — C27, par un agent DISTINCT (rôle « contrôleur », fonction de modèle « control », consigne propre de
   relecteur adverse) : tableau moyen adverse → réponse (tout moyen absent du tableau est inscrit « sans réponse » par le code), cohérence
   des chiffres, références citées vérifiées, pièces citées présentes au bordereau, calendrier de procédure, correspondance entre avocats
   jamais produite (contrôles déterministes, jamais confiés au seul modèle).

O5 — C28 (sans appel au modèle) : note de synthèse pour l'avocat (choix faits, risques, points à arbitrer), projet de questions au client
(jamais envoyé), comparaison avec la version précédente des conclusions (nos dernières écritures et la version précédente du projet),
chaque paragraphe relié à ses sources (pièce, texte, décision), mode local strict dit de bout en bout avec la liste de ce qui n'a pas pu
être vérifié. Ces éléments entrent dans la carte « Résultat à valider » (``pour_carte``, appelé par ``taches5614._carte_package``) et
dans son empreinte ; l'avancement des sous-missions est relu à chaque affichage (``avancement``).

**Schémas fermés** : définis ici, envoyés avec la demande par le transport existant (``Model.complete(json_schema=…)``), relus par
l'analyseur strict et ``qualification56118.valider_schema`` (types, énumérations, champs obligatoires, aucune propriété en plus,
longueurs). **Une seule reprise** sur écart de format, puis résultat partiel signalé (« à vérifier », jamais caché). Tous les appels au
modèle passent par ``taches5614._model`` (``Model``, point d'insertion unique) ; aucun transport réseau direct dans ce module.
Rien n'est envoyé, déposé ni signé.
"""
from datetime import date, datetime, timezone
import difflib
import hashlib
import json
import re

from .common import Stop, digest, fold

# ------------------------------------------------------------------------------------------------ sous-missions (carte et avancement)
SOUS_MISSIONS = (
    {'code': 'adversaire', 'libelle': 'Analyse de l’adversaire', 'agent': 'Analyste de l’adversaire', 'taches': ('C03', 'C05', 'C06', 'C07', 'C22'), 'principale': 'C22',
     'entree': 'Dernières conclusions adverses (ou assignation) et leurs pièces',
     'sortie': 'Fiche fermée : prétentions, dispositif, moyens numérotés, fins de non-recevoir et exceptions, demandes chiffrées (article 700, dépens), pièces invoquées et manquantes'},
    {'code': 'dossier', 'libelle': 'Analyse de notre dossier', 'agent': 'Analyste du dossier', 'taches': ('C02', 'C04', 'C23', 'C24', 'C25'), 'principale': 'C25',
     'entree': 'Nos pièces, nos conclusions précédentes, les courriels du client, les notes et l’agenda du dossier',
     'sortie': 'Fiche fermée : chronologie datée et sourcée, pièces utiles, points faibles, éléments à demander au client'},
    {'code': 'droit', 'libelle': 'Droit et jurisprudence', 'agent': 'Chercheur juridique', 'taches': ('C08', 'C09'), 'principale': 'C09',
     'entree': 'Question pseudonymisée : objectif, procédure, questions de droit des moyens adverses',
     'sortie': 'Références revérifiées sur une source officielle ; une référence non retrouvée n’est jamais citée'},
    {'code': 'complementaires', 'libelle': 'Recherches complémentaires', 'agent': 'Chercheur (registres publics)', 'taches': ('C26',), 'principale': 'C26',
     'entree': 'SIREN des parties adverses inscrits au dossier ou lus dans une pièce',
     'sortie': 'Fiche du registre et annonces du BODACC avec leur source ; aucune recherche internet sans votre accord'},
    {'code': 'redaction', 'libelle': 'Rédaction', 'agent': 'Rédacteur', 'taches': ('C10', 'C11', 'C12', 'C13', 'C14', 'C15', 'C16', 'C17', 'C19', 'C20', 'C21'),
     'principale': 'C16', 'entree': 'Fiches des sous-missions, modèle et style du cabinet',
     'sortie': 'Conclusions Word et PDF, réponse à chaque moyen, dispositif, bordereau à numérotation continue, pièces tamponnées, projet RPVA'},
    {'code': 'relecture', 'libelle': 'Relecture contradictoire', 'agent': 'Relecteur contradictoire (agent distinct du rédacteur)', 'taches': ('C27',), 'principale': 'C27',
     'entree': 'Conclusions assemblées, fiche de l’adversaire, bordereau, recherche',
     'sortie': 'Tableau moyen adverse → réponse ; contrôles des chiffres, des références, des pièces, du calendrier et de la correspondance entre avocats'},
)
ETATS = {'prevu': 'Prévu', 'en_cours': 'En cours', 'fait': 'Fait', 'a_verifier': 'À vérifier'}
AGENTS = {'analyse_adverse': ('Analyste de l’adversaire', 'Tu analyses les DERNIÈRES écritures adverses pour préparer une réponse : relève tout, sans '
                              'rien juger ni répondre. Chaque moyen est numéroté dans l’ordre des écritures, y compris en dernière page ; un montant est '
                              'recopié tel qu’il est écrit ; une pièce adverse invoquée est relevée avec son numéro.'),
          'analyse_dossier': ('Analyste du dossier', 'Tu analyses NOTRE dossier (pièces, précédentes conclusions, courriels du client, notes, agenda) : '
                              'chronologie des faits datée, chaque événement avec ses source_ids ; pièces utiles ; points faibles de notre position, dits '
                              'franchement ; informations à demander au client, formulées comme des questions simples.'),
          'relecture_contradictoire': ('Relecteur contradictoire', 'Tu n’es PAS le rédacteur : tu relis le projet de conclusions comme le ferait l’avocat '
                                       'adverse puis le juge. Pour chaque moyen adverse numéroté, dis si le projet y répond (repondu, partiel, sans_reponse) et '
                                       'où ; relève les risques. Tu ne réécris rien et tu n’ajoutes aucune référence juridique.')}
REPRISE = ('Ta réponse précédente n’est pas conforme au format attendu (motif : %s). Réponds uniquement par l’objet JSON conforme au schéma, '
           'sans texte autour.')
NATURES_MOYEN = ['fond', 'procedure', 'fin_de_non_recevoir', 'exception', 'demande_reconventionnelle', 'autre']
CATEGORIES_DEMANDE = ['principal', 'dommages_interets', 'article_700', 'depens', 'interets', 'autre']
GRAVITES = ['eleve', 'moyen', 'faible']
LIBELLES_CATEGORIE = {'principal': 'principal', 'dommages_interets': 'dommages et intérêts', 'article_700': 'article 700', 'depens': 'dépens',
                      'interets': 'intérêts', 'autre': 'autre'}
LIBELLES_GRAVITE = {'eleve': 'élevé', 'moyen': 'moyen', 'faible': 'faible'}
STATUTS_COUVERTURE = ['repondu', 'partiel', 'sans_reponse']
LIBELLES_COUVERTURE = {'repondu': 'Répondu', 'partiel': 'Réponse partielle', 'sans_reponse': 'Sans réponse', 'a_verifier': 'À vérifier'}
LIBELLES_CONTROLE = {'ok': 'Conforme', 'a_verifier': 'À vérifier', 'ko': 'À corriger'}
ARRETS = ('mandat_revoque', 'tentative_perimee')     # arrêt demandé : jamais converti en résultat partiel


# ------------------------------------------------------------------------------------------------ schémas fermés (dans le code)
def _chaine(n):
    return {'type': 'string', 'maxLength': n}


def _liste(item, n):
    return {'type': 'array', 'items': item, 'maxItems': n}


def _objet(props):
    return {'type': 'object', 'properties': props, 'required': list(props), 'additionalProperties': False}


_SOURCES = _liste(_chaine(120), 20)
_CITE = _objet({'texte': _chaine(600), 'source_ids': _SOURCES})
_MOYEN_FNR = _objet({'texte': _chaine(600), 'fondement': _chaine(300), 'source_ids': _SOURCES})
FICHE_ADVERSE = _objet({
    'pretentions': _liste(_CITE, 40),
    'dispositif': _liste(_CITE, 40),
    'moyens': _liste(_objet({'intitule': _chaine(300), 'resume': _chaine(800), 'nature': {'type': 'string', 'enum': NATURES_MOYEN},
                             'question_juridique': _chaine(300), 'pieces_invoquees': _liste(_chaine(20), 30), 'source_ids': _SOURCES}), 60),
    'fins_de_non_recevoir': _liste(_MOYEN_FNR, 20),
    'exceptions': _liste(_MOYEN_FNR, 20),
    'demandes_chiffrees': _liste(_objet({'objet': _chaine(300), 'montant': _chaine(60), 'categorie': {'type': 'string', 'enum': CATEGORIES_DEMANDE},
                                         'fondement': _chaine(300), 'source_ids': _SOURCES}), 40),
    'pieces_invoquees': _liste(_objet({'numero': _chaine(20), 'intitule': _chaine(300), 'source_ids': _SOURCES}), 150),
    'pieces_manquantes': _liste(_objet({'numero': _chaine(20), 'intitule': _chaine(300), 'motif': _chaine(300)}), 60),
    'parties_adverses': _liste(_objet({'nom': _chaine(200), 'qualite': _chaine(200), 'siren': _chaine(20), 'source_ids': _SOURCES}), 10),
    'summary': _chaine(1200)})
FICHE_DOSSIER = _objet({
    'chronologie': _liste(_objet({'date': _chaine(40), 'evenement': _chaine(600), 'statut': {'type': 'string', 'enum': ['etabli', 'allegue', 'a_discuter']},
                                  'source_ids': _SOURCES}), 120),
    'pieces_utiles': _liste(_objet({'numero': _chaine(20), 'intitule': _chaine(300), 'apport': _chaine(400), 'source_ids': _SOURCES}), 80),
    'points_faibles': _liste(_objet({'texte': _chaine(600), 'gravite': {'type': 'string', 'enum': GRAVITES}, 'source_ids': _SOURCES}), 30),
    'elements_a_demander': _liste(_objet({'question': _chaine(400), 'motif': _chaine(400)}), 30),
    'summary': _chaine(1200)})
RELECTURE = _objet({
    'couverture': _liste(_objet({'numero': {'type': 'integer', 'minimum': 1, 'maximum': 500}, 'statut': {'type': 'string', 'enum': STATUTS_COUVERTURE},
                                 'passage': _chaine(300), 'observation': _chaine(600)}), 80),
    'risques': _liste(_objet({'texte': _chaine(600), 'gravite': {'type': 'string', 'enum': GRAVITES}}), 30),
    'observations': _liste(_chaine(600), 30),
    'summary': _chaine(1200)})


# ------------------------------------------------------------------------------------------------ outils
def _t():
    from . import taches5614
    return taches5614


def _sha(valeur):
    return hashlib.sha256(json.dumps(valeur, ensure_ascii=False, sort_keys=True, separators=(',', ':'), default=str).encode('utf-8')).hexdigest()


def _court(texte, n=300):
    t = re.sub(r'\s+', ' ', str(texte or '')).strip()
    return t if len(t) <= n else t[:n - 1].rstrip() + '…'


def _cle(texte):
    return re.sub(r'[^a-z0-9]+', ' ', fold(str(texte or ''))).strip()[:90]


def _lire_json(texte):
    """Un seul objet JSON, sans clé dupliquée ni constante non JSON (mêmes crochets que ``qualification56118.lire_json``), jusqu'à 200 000
    caractères : une fiche d'adversaire complète dépasse le plafond des cas de qualification."""
    from .qualification56118 import FormatInvalide, lire_json
    if not isinstance(texte, str) or len(texte) <= 20_000:
        return lire_json(texte)
    if len(texte) > 200_000:
        raise FormatInvalide('reponse_trop_longue')
    from .decision56109 import ErreurMoteur, _constante, _objet_sans_doublons
    brut = re.sub(r'^\s*```(?:json)?\s*|\s*```\s*$', '', texte.strip())
    brut = re.sub(r'(?s)^\s*<think>.*?</think>\s*', '', brut)
    try:
        obj = json.loads(brut, object_pairs_hook=_objet_sans_doublons, parse_constant=_constante)
    except ErreurMoteur:
        raise FormatInvalide('cle_dupliquee') from None
    except (ValueError, TypeError):
        raise FormatInvalide('json_invalide') from None
    if not isinstance(obj, dict):
        raise FormatInvalide('objet_attendu')
    return obj


def demander(desk, mission, task, genre, payload, schema, max_tokens=6000):
    """Un appel à schéma fermé, AU PLUS une reprise sur écart de format (le motif est dit au modèle), jamais de relance sans fin.
    Mandat relu avant et après chaque appel ; chaque appel compte dans le budget de la mission (``Budget`` remonte : mission suspendue)."""
    from .qualification56118 import FormatInvalide, valider_schema
    T = _t()
    agent, consigne = AGENTS[genre]
    T._mandate_check(desk, mission, task, task.get('generation'))
    corps = json.dumps(payload, ensure_ascii=False)
    if len(corps) > T.limits(desk)['max_payload_chars']:
        raise Stop('entrees_tache_depassent_contexte_decouper')
    model, route = T._model(desk, mission, task['role'])
    systeme = T.SYSTEM_BASE % agent + ' ' + consigne
    if mission.get('extra_instructions'):
        systeme += ' Consignes complémentaires de l’avocat (à respecter, sans étendre le mandat) : ' + ' | '.join(str(x)[:400] for x in mission['extra_instructions'][-5:])
    messages = [{'role': 'system', 'content': systeme}, {'role': 'user', 'content': corps}]
    erreurs = []
    for tentative in (0, 1):
        T._count_call(desk, mission, task)
        brut = model.complete(messages, temperature=0, max_tokens=max_tokens, json_schema=schema)
        T._mandate_check(desk, mission, task, task.get('generation'))   # une réponse arrivée après annulation ou pause n'est pas exploitée
        try:
            return {'statut': 'ok', 'valeur': valider_schema(_lire_json(brut), schema), 'reprises': tentative, 'erreurs': erreurs, 'route': {**route, 'agent': agent}}
        except FormatInvalide as ex:
            erreurs.append(str(ex)[:120])
            if tentative:
                break
            # la reprise est un objet JSON (consigne + motif) : le transport et les moteurs de test lisent toujours un objet
            messages = messages + [{'role': 'assistant', 'content': str(brut or '')[:2000]},
                                   {'role': 'user', 'content': json.dumps({'reprise': REPRISE % str(ex).split(':')[0], 'motif': str(ex)[:120]}, ensure_ascii=False)}]
    return {'statut': 'format', 'valeur': None, 'reprises': 1, 'erreurs': erreurs, 'route': {**route, 'agent': agent}}


def par_lots(desk, mission, task, genre, base, entrees, schema, label, max_tokens=6000):
    """Entrées volumineuses traitées par lots (fragments nommés, aucune coupe silencieuse), chaque lot à schéma fermé ; les listes sont
    réunies dans l'ordre des lots. Un lot réussi est enregistré (``batches5614``) et réutilisé après une coupure, sans nouvel appel ;
    un lot non conforme après sa reprise est compté (résultat partiel, jamais caché)."""
    T = _t()
    T._mandate_check(desk, mission, task, task.get('generation'))   # arrêt demandé (annulation, pause, révision) : rien n'est produit, même sans entrée
    tableaux = [k for k, v in schema['properties'].items() if v.get('type') == 'array']
    if not entrees:   # rien à analyser : aucun appel au modèle (la sous-mission le dit)
        return dict({k: [] for k in tableaux}, summary=''), {'lots': 0, 'reussis': 0, 'en_echec': 0, 'repris_sans_appel': 0, 'reprises': 0, 'erreurs': [],
                                                             'aucune_entree': True}, {'purpose': 'aucune_entree'}
    lim = T.limits(desk)
    budget = lim['max_payload_chars'] - len(json.dumps(base, ensure_ascii=False)) - 2000
    if budget < 4000:
        raise Stop('consignes_trop_longues_pour_le_contexte')
    lots, courant, taille = [], [], 0
    for e in entrees:
        s = len(json.dumps(e, ensure_ascii=False))
        if s > budget:
            texte = str(e.get('texte', ''))
            pas = max(2000, budget - 800)
            nb = (len(texte) + pas - 1) // pas
            for i in range(0, len(texte), pas):
                part = {**e, 'texte': texte[i:i + pas], 'fragment': '%d/%d' % (i // pas + 1, nb)}
                ps = len(json.dumps(part, ensure_ascii=False))
                if courant and taille + ps > budget:
                    lots.append(courant)
                    courant, taille = [], 0
                courant.append(part)
                taille += ps
            continue
        if courant and taille + s > budget:
            lots.append(courant)
            courant, taille = [], 0
        courant.append(e)
        taille += s
    if courant or not lots:
        lots.append(courant)
    reuni = {k: [] for k in tableaux}
    resumes, stats, route = [], {'lots': len(lots), 'reussis': 0, 'en_echec': 0, 'repris_sans_appel': 0, 'reprises': 0, 'erreurs': []}, {}
    empreinte = digest(json.dumps(entrees, sort_keys=True, ensure_ascii=False, default=str))[:16]
    for n, lot in enumerate(lots, 1):
        bid = digest('lot56118|%s|%s|%s|%d|%d' % (task.get('id', ''), label, empreinte, n, len(lots)))[:32]
        deja = desk.db.execute("SELECT result FROM batches5614 WHERE id=? AND state='ok'", (bid,)).fetchone()
        if deja:
            valeur = json.loads(deja['result'])
            stats['repris_sans_appel'] += 1
        else:
            out = demander(desk, mission, task, genre, {**base, 'lot': '%d/%d' % (n, len(lots)), 'entrees': lot}, schema, max_tokens)
            route = out['route']
            stats['reprises'] += out['reprises']
            stats['erreurs'] += out['erreurs']
            if out['statut'] != 'ok':
                stats['en_echec'] += 1
                continue
            valeur = out['valeur']
            desk.db.execute('INSERT OR REPLACE INTO batches5614 VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                            (bid, mission['id'], task.get('id', ''), label, n, len(lots), empreinte, json.dumps(valeur, ensure_ascii=False),
                             digest(json.dumps(valeur, sort_keys=True, ensure_ascii=False))[:16], 'ok', T._now_iso()))
            desk.db.commit()
        stats['reussis'] += 1
        for k in tableaux:
            reuni[k] += [dict(x, lot=n) if isinstance(x, dict) else x for x in (valeur.get(k) or [])]
        if valeur.get('summary'):
            resumes.append(str(valeur['summary']))
    reuni['summary'] = ' '.join(resumes)[:2000]
    return reuni, stats, route


def _textes_lus(desk, mission, contents, types=('extraits',)):
    """Textes intégraux enregistrés (``readings5614``) des lectures transmises en entrée : jamais l'aperçu seul."""
    if not mission.get('snapshot'):
        return []
    ids = []
    for c in contents:
        if c['type'] in types and isinstance(c['contenu'], dict):
            ids += [(it.get('source_id'), it.get('name') or it.get('path') or '') for it in c['contenu'].get('items') or [] if isinstance(it, dict) and it.get('source_id')]
    out, vus = [], set()
    for sid, nom in ids:
        if sid in vus:
            continue
        vus.add(sid)
        r = desk.db.execute("SELECT text FROM readings5614 WHERE snapshot=? AND source_id=? AND text<>''", (mission['snapshot'], sid)).fetchone()
        if r:
            out.append({'source_id': sid, 'nom': str(nom).rsplit('/', 1)[-1], 'texte': r['text']})
    return out


def _robuste(executeur):
    """Sous-mission facultative : une erreur la rend « non aboutie » (résultat bloqué, motif conservé), la mission continue. L'arrêt
    demandé (annulation, pause, révision), le budget atteint et les décisions de l'avocat remontent tels quels."""
    def f(desk, mission, task):
        try:
            return executeur(desk, mission, task)
        except Stop as ex:
            if str(ex).startswith(ARRETS):
                raise
            code = str(ex).split(':')[0][:80]
            desk.db.execute('UPDATE tasks5614 SET error=? WHERE id=?', (('sous_mission_non_aboutie:' + code)[:200], task['id']))
            return ({'summary': 'Sous-mission non aboutie (%s) : résultat à vérifier ; la mission continue.' % code, 'erreur': code, 'etat_sous_mission': 'a_verifier',
                     'items': []}, 'bloque', [], {'route': {'purpose': 'non_aboutie'}, 'erreur': code})
    f.__name__ = getattr(executeur, '__name__', 'sous_mission')
    return f


def journalise(executeur):
    """Journal des échanges du lot I2 : les transports d'une tâche (modèle, sources juridiques, registres) sont inscrits sous la mission
    (``echanges56118.definir_mission``), y compris ceux des tâches existantes du parcours."""
    def f(desk, mission, task):
        from . import echanges56118
        jeton = echanges56118.definir_mission(mission.get('id', ''))
        try:
            return executeur(desk, mission, task)
        finally:
            echanges56118._MISSION.reset(jeton)
    f.__name__ = getattr(executeur, '__name__', 'executeur')
    f.journalise56118 = True
    return f


def _filtrer(desk, mission, contents, listes):
    T = _t()
    permis = T._allowed_sources(desk, mission, contents)
    refusees = set()
    for liste in listes:
        refusees.update(T._filter_sources(liste, permis))
    return sorted(refusees)


def _hors_delai(mission):
    """Durée de la mission (échéance posée à la création) : passée, les sous-missions facultatives ne sont pas lancées (signalé)."""
    fin = str(mission.get('deadline') or '')[:10]
    try:
        return bool(fin) and date.fromisoformat(fin) < date.today()
    except ValueError:
        return False


def _numero_piece(texte):
    m = re.search(r'(\d{1,3})', str(texte or ''))
    return str(int(m.group(1))) if m else ''


# ------------------------------------------------------------------------------------------------ 1. analyse de l'adversaire (C22)
def executer_adversaire(desk, mission, task):
    T = _t()
    refs, contents = T._inputs(desk, mission, task)
    textes = _textes_lus(desk, mission, contents)
    entrees = [{'origine': 'lecture des conclusions adverses', 'source_id': t['source_id'], 'nom': t['nom'], 'texte': t['texte']} for t in textes]
    extraits = [it for c in contents if c['type'] == 'matrice' and isinstance(c['contenu'], dict) for it in c['contenu'].get('items') or [] if isinstance(it, dict)]
    if extraits:
        entrees.append({'origine': 'moyens adverses extraits (C06)', 'texte': json.dumps(extraits, ensure_ascii=False)})
    comparaison = next((c['contenu'] for c in contents if c['type'] == 'comparaison'), None)
    if comparaison:
        entrees.append({'origine': 'comparaison avec la version antérieure (C07)', 'texte': json.dumps(comparaison.get('items') or comparaison, ensure_ascii=False)[:20000]})
    base = {'tache': task['code'], 'consigne': task['instruction'], 'objectif': mission['objective'], 'references_entrees': refs,
            'regles': ['chaque élément cite ses source_ids parmi les identifiants fournis', 'un montant est recopié tel qu’il est écrit, sans calcul',
                       'un SIREN n’est relevé que s’il figure dans le texte', 'aucun moyen omis, y compris en dernière page']}
    reuni, stats, route = par_lots(desk, mission, task, 'analyse_adverse', base, entrees, FICHE_ADVERSE, 'fiche_adverse')
    partiel = stats['en_echec'] > 0
    motif = (' — aucune écriture adverse lue : moyens repris de l’extraction (C06)' if stats.get('aucune_entree')
             else ' — résultat partiel (format non conforme après une reprise)')
    if not stats['reussis']:   # aucun lot exploitable après reprise : résultat partiel tiré des moyens déjà extraits (C06)
        reuni['moyens'] = [{'intitule': _court(it.get('texte'), 300), 'resume': _court(it.get('detail') or it.get('texte'), 800), 'nature': 'autre',
                            'question_juridique': '', 'pieces_invoquees': [], 'source_ids': list(it.get('source_ids') or [])} for it in extraits]
    moyens, vus = [], set()
    for m in reuni['moyens']:
        cle = _cle(m.get('intitule'))
        if cle and cle in vus:
            continue
        vus.add(cle)
        moyens.append({**m, 'numero': len(moyens) + 1})
    reuni['moyens'] = moyens
    refusees = _filtrer(desk, mission, contents, [reuni[k] for k in ('pretentions', 'dispositif', 'moyens', 'fins_de_non_recevoir', 'exceptions', 'demandes_chiffrees',
                                                                    'pieces_invoquees', 'parties_adverses')])
    manquantes = _pieces_adverses_absentes(desk, mission, reuni['pieces_invoquees'])
    for p in manquantes:
        if not any(_numero_piece(x.get('numero')) == p['numero'] for x in reuni['pieces_manquantes']):
            reuni['pieces_manquantes'].append(p)
    items = [{'texte': 'Moyen n° %d — %s%s' % (m['numero'], m.get('intitule', ''), (' : ' + m['resume']) if m.get('resume') else ''), 'statut': 'moyen_' + m.get('nature', 'autre'),
              'source_ids': m.get('source_ids', []), 'detail': m.get('question_juridique', ''), 'numero': m['numero']} for m in moyens]
    items += [{'texte': 'Fin de non-recevoir — ' + x.get('texte', ''), 'statut': 'fin_de_non_recevoir', 'source_ids': x.get('source_ids', []), 'detail': x.get('fondement', '')}
              for x in reuni['fins_de_non_recevoir']]
    items += [{'texte': 'Exception — ' + x.get('texte', ''), 'statut': 'exception', 'source_ids': x.get('source_ids', []), 'detail': x.get('fondement', '')}
              for x in reuni['exceptions']]
    items += [{'texte': 'Demande chiffrée (%s) — %s%s' % (LIBELLES_CATEGORIE.get(x.get('categorie'), ''), x.get('objet', ''), (' : ' + x['montant']) if x.get('montant') else ''),
               'statut': 'demande_chiffree',
               'montant': x.get('montant', ''), 'source_ids': x.get('source_ids', []), 'detail': x.get('fondement', '')} for x in reuni['demandes_chiffrees']]
    items += [{'texte': 'Dispositif adverse — ' + x.get('texte', ''), 'statut': 'dispositif', 'source_ids': x.get('source_ids', [])} for x in reuni['dispositif']]
    a_verifier = partiel or not stats['reussis'] or bool(refusees) or not moyens
    result = {**{k: reuni[k] for k in FICHE_ADVERSE['properties'] if k != 'summary'}, 'items': items, 'format': stats, 'sources_refusees': refusees[:100],
              'etat_sous_mission': 'a_verifier' if a_verifier else 'fait', 'partiel': partiel or not stats['reussis'],
              'summary': ('%d moyen(s) adverse(s) numéroté(s), %d demande(s) chiffrée(s), %d fin(s) de non-recevoir ou exception(s), %d pièce(s) adverse(s) invoquée(s), '
                          '%d manquante(s)%s' % (len(moyens), len(reuni['demandes_chiffrees']), len(reuni['fins_de_non_recevoir']) + len(reuni['exceptions']),
                                                 len(reuni['pieces_invoquees']), len(reuni['pieces_manquantes']),
                                                 motif if partiel or not stats['reussis'] else ''))}
    sources = sorted({s for k in ('moyens', 'pretentions', 'dispositif', 'demandes_chiffrees') for x in reuni[k] for s in (x.get('source_ids') or [])})
    return result, ('reserves' if a_verifier else 'accepte'), sources[:200], {'route': route, 'format': stats}


def _pieces_adverses_absentes(desk, mission, invoquees):
    """Pièces adverses invoquées absentes des pièces adverses reçues : seulement si le dossier a un dossier « pièces adverses » numérotées."""
    if not mission.get('snapshot') or not invoquees:
        return []
    try:
        from . import sources5614
        snap = sources5614.get_snapshot(desk, mission['snapshot'])
    except Stop:
        return []
    recues = set()
    for f in snap.get('files', []):
        if re.search(r'advers', fold(f.get('path', ''))) and re.match(r'\s*(?:pi[eè]ce\s*)?(\d{1,3})\b', fold(f['name'])):
            recues.add(str(int(re.match(r'\s*(?:piece\s*)?(\d{1,3})\b', fold(f['name'])).group(1))))
    if not recues:
        return []
    out = []
    for p in invoquees:
        n = _numero_piece(p.get('numero'))
        if n and n not in recues:
            out.append({'numero': n, 'intitule': p.get('intitule', ''), 'motif': 'invoquée par l’adversaire, absente des pièces adverses reçues au dossier'})
    return out


def questions_juridiques(question, fiche, plafond=2800):
    """Question de recherche enrichie des questions de droit des moyens adverses (déjà générales, sans nom) ; tout long numéro est retiré
    avant la pseudonymisation commune (``legal_research.anonymize_query``)."""
    ajouts = []
    for m in (fiche or {}).get('moyens') or []:
        q = re.sub(r'\d{5,}', '', str(m.get('question_juridique') or '')).strip()
        if q and q not in ajouts:
            ajouts.append(_court(q, 240))
        if len(ajouts) >= 6:
            break
    if not ajouts:
        return question
    out = question + ' Questions de droit soulevées par les moyens adverses : ' + ' ; '.join(ajouts)
    return out[:plafond]


# ------------------------------------------------------------------------------------------------ 2. analyse de notre dossier (C25)
def _date_tri(texte):
    t = str(texte or '')
    m = re.search(r'(\d{4})-(\d{2})-(\d{2})', t)
    if m:
        return m.group(0)
    m = re.search(r'(\d{1,2})[/.](\d{1,2})[/.](\d{4})', t)
    if m:
        return '%s-%02d-%02d' % (m.group(3), int(m.group(2)), int(m.group(1)))
    m = re.search(r'\b(19|20)\d{2}\b', t)
    return m.group(0) + '-99' if m else '9999'


def executer_dossier(desk, mission, task):
    T = _t()
    refs, contents = T._inputs(desk, mission, task)
    entrees = [{'origine': 'lecture', 'source_id': t['source_id'], 'nom': t['nom'], 'texte': t['texte']} for t in _textes_lus(desk, mission, contents)]
    for c in contents:
        cont = c['contenu'] if isinstance(c['contenu'], dict) else {}
        if c['type'] == 'echanges':
            entrees += [{'origine': 'courriel', 'source_id': it.get('source_id', ''), 'date': it.get('date', ''), 'objet': it.get('subject', ''), 'texte': it.get('texte', '')}
                        for it in cont.get('items') or [] if isinstance(it, dict) and it.get('texte')]
        elif c['type'] == 'inventaire':
            if cont.get('events'):
                entrees.append({'origine': 'agenda du dossier (dates indicatives)', 'texte': json.dumps([{'source_id': e.get('id'), 'titre': e.get('title'), 'date': e.get('starts')}
                                                                                                      for e in cont['events']], ensure_ascii=False)})
            if cont.get('notes'):
                entrees.append({'origine': 'notes de l’inventaire', 'texte': json.dumps(cont['notes'], ensure_ascii=False)})
    base = {'tache': task['code'], 'consigne': task['instruction'], 'objectif': mission['objective'], 'references_entrees': refs,
            'regles': ['chaque événement daté cite au moins un source_id fourni', 'une date de l’agenda reste indicative tant qu’aucune pièce ne la confirme',
                       'les questions au client sont simples, sans jargon, et ne contiennent aucune information d’un autre dossier']}
    reuni, stats, route = par_lots(desk, mission, task, 'analyse_dossier', base, entrees, FICHE_DOSSIER, 'fiche_dossier')
    refusees = _filtrer(desk, mission, contents, [reuni['chronologie'], reuni['pieces_utiles'], reuni['points_faibles']])
    for ev in reuni['chronologie']:
        ev['sans_source'] = not ev.get('source_ids')
    reuni['chronologie'].sort(key=lambda e: _date_tri(e.get('date')))
    questions, vues = [], set()
    for q in reuni['elements_a_demander']:
        if _cle(q.get('question')) not in vues:
            vues.add(_cle(q.get('question')))
            questions.append(q)
    reuni['elements_a_demander'] = questions
    items = [{'texte': '%s — %s' % (e.get('date', ''), e.get('evenement', '')), 'date': e.get('date', ''), 'statut': e.get('statut', ''), 'source_ids': e.get('source_ids', [])}
             for e in reuni['chronologie']]
    items += [{'texte': 'Point faible (%s) — %s' % (LIBELLES_GRAVITE.get(p.get('gravite'), ''), p.get('texte', '')), 'statut': 'point_faible', 'source_ids': p.get('source_ids', [])}
              for p in reuni['points_faibles']]
    items += [{'texte': 'Pièce utile n° %s — %s : %s' % (p.get('numero', ''), p.get('intitule', ''), p.get('apport', '')), 'statut': 'piece_utile', 'source_ids': p.get('source_ids', [])}
              for p in reuni['pieces_utiles']]
    sans_source = sum(1 for e in reuni['chronologie'] if e['sans_source'])
    partiel = stats['en_echec'] > 0 or not stats['reussis']
    a_verifier = partiel or bool(refusees) or bool(sans_source)
    result = {**{k: reuni[k] for k in FICHE_DOSSIER['properties'] if k != 'summary'}, 'items': items, 'format': stats, 'sources_refusees': refusees[:100],
              'sans_source': sans_source, 'etat_sous_mission': 'a_verifier' if a_verifier else 'fait', 'partiel': partiel,
              'summary': '%d événement(s) daté(s) (%d sans source), %d point(s) faible(s), %d élément(s) à demander au client%s' % (
                  len(reuni['chronologie']), sans_source, len(reuni['points_faibles']), len(questions),
                  ' — résultat partiel (format non conforme après une reprise)' if partiel else '')}
    sources = sorted({s for k in ('chronologie', 'pieces_utiles', 'points_faibles') for x in reuni[k] for s in (x.get('source_ids') or [])})
    return result, ('reserves' if a_verifier else 'accepte'), sources[:200], {'route': route, 'format': stats}


# ------------------------------------------------------------------------------------------------ 4. recherches complémentaires (C26)
def _sirens(desk, mission, contents):
    """SIREN des parties adverses : registre des parties du dossier (``fiche5698``, rôle « adverse »), puis SIREN relevés par la fiche
    adverse et présents TEXTUELLEMENT dans une pièce lue (jamais un numéro proposé par le modèle seul)."""
    from .registres5688 import norm_siren
    T = _t()
    out = {}
    try:
        from . import fiche5698
        for p in fiche5698.parties(desk, T._acteur_mission(desk, mission), mission['matter'])['parties']:
            if p.get('role') == 'adverse' and p.get('siren'):
                try:
                    out.setdefault(norm_siren(p['siren']), {'nom': p.get('nom', ''), 'origine': 'Fiche des parties du dossier'})
                except Stop:
                    pass
    except Exception:   # noqa: BLE001 — dossier non inscrit au registre des parties : seules les pièces lues servent
        pass
    fiche = next((c['contenu'] for c in contents if c['type'] == 'fiche_adverse'), None) or {}
    candidats = []
    for p in fiche.get('parties_adverses') or []:
        try:
            candidats.append((norm_siren(p.get('siren')), p))
        except Stop:
            continue
    if candidats and mission.get('snapshot'):   # textes lus parcourus seulement s'il y a un SIREN à confirmer
        restants = {sir for sir, _ in candidats if sir not in out}
        for r in desk.db.execute("SELECT text FROM readings5614 WHERE snapshot=? AND text<>''", (mission['snapshot'],)):
            chiffres = re.sub(r'[\s.\xa0]', '', r['text'])
            for sir, p in candidats:
                if sir in restants and sir in chiffres:
                    out.setdefault(sir, {'nom': p.get('nom', ''), 'origine': 'Lu dans une pièce du dossier'})
                    restants.discard(sir)
            if not restants:
                break
    return dict(list(out.items())[:3])


def executer_complementaires(desk, mission, task):
    from . import registres5688 as RG
    from .selection_sources5697 import local_strict
    T = _t()
    refs, contents = T._inputs(desk, mission, task)
    internet = 'Recherche internet : non lancée — une recherche publique exige votre confirmation du texte exact de la requête.'
    if str((mission.get('answers') or {}).get('recherches_complementaires') or '') == 'non':
        return ({'statut': 'non_demandee', 'items': [], 'registres': [], 'internet': internet, 'etat_sous_mission': 'fait',
                 'summary': 'Recherches complémentaires écartées par l’avocat.'}, 'accepte', [], {'route': {'purpose': 'aucun_appel'}})
    if _hors_delai(mission):
        return ({'statut': 'hors_delai', 'items': [], 'registres': [], 'internet': internet, 'etat_sous_mission': 'a_verifier',
                 'summary': 'Échéance de la mission dépassée : recherches complémentaires non lancées.'}, 'reserves', [], {'route': {'purpose': 'aucun_appel'}})
    if local_strict(desk):
        return ({'statut': 'mode_local_strict', 'items': [], 'registres': [], 'internet': internet, 'etat_sous_mission': 'a_verifier', 'local_strict': True,
                 'summary': 'Mode local strict : registres publics et internet non consultés (rien n’est parti).'}, 'reserves', [], {'route': {'purpose': 'aucun_appel'}})
    sirens = _sirens(desk, mission, contents)
    if not sirens:
        return ({'statut': 'non_utile', 'items': [], 'registres': [], 'internet': internet, 'etat_sous_mission': 'fait',
                 'summary': 'Aucune partie adverse identifiée par un SIREN au dossier : aucune recherche de registre utile.'}, 'accepte', [], {'route': {'purpose': 'aucun_appel'}})
    registres, items, sources, echecs = [], [], [], 0
    for siren, info in sirens.items():
        T._mandate_check(desk, mission, task, task.get('generation'))
        ligne = {'siren': siren, 'nom_dossier': info['nom'], 'origine': info['origine'], 'source_id': 'registre-' + siren}
        try:
            fiche = RG.entreprise(desk, siren)
            ligne.update(etat='lu' if fiche else 'inconnu', fiche={k: (fiche or {}).get(k, '') for k in ('nom', 'etat', 'nature_juridique', 'date_creation', 'date_fermeture',
                                                                                                         'ville', 'activite', 'forme_juridique', 'rcs')},
                         source=(fiche or {}).get('source', RG.SOURCES['entreprises']), lien=RG.ANNUAIRE_URL + siren, date_lecture=(fiche or {}).get('date_lecture', ''))
            coll = RG.annonces(desk, siren, familles=('collective',), limit=10)
            ligne['procedures_collectives'] = [{'date': a['date'], 'type': a.get('type_libelle') or a.get('famille_libelle'), 'tribunal': a.get('tribunal', ''), 'lien': a.get('url', '')}
                                               for a in coll.get('annonces') or []][:10]
            ligne['source_bodacc'] = coll.get('source', RG.SOURCES['bodacc'])
        except RG.SourceIndisponible as ex:
            ligne.update(etat='indisponible', motif=str(ex)[:80])
            echecs += 1
        except Stop as ex:
            if str(ex).startswith(ARRETS):
                raise
            ligne.update(etat='refuse', motif=str(ex).split(':')[0][:80])   # politique de sortie : refus avant envoi, rien n'est parti
            echecs += 1
        registres.append(ligne)
        if ligne['etat'] == 'lu':
            sources.append(ligne['source_id'])
            f = ligne['fiche']
            texte = '%s (SIREN %s) : %s%s' % (f.get('nom') or info['nom'], siren, 'active' if f.get('etat') == 'A' else ('cessée' if f.get('etat') == 'C' else (f.get('etat') or 'état inconnu')),
                                              (', ' + str(len(ligne['procedures_collectives'])) + ' annonce(s) de procédure collective au BODACC') if ligne['procedures_collectives'] else '')
            items.append({'texte': texte, 'statut': 'registre', 'source_ids': [ligne['source_id']], 'detail': ligne['lien']})
    statut = 'fait' if not echecs else ('partiel' if items else 'indisponible')
    result = {'statut': statut, 'items': items, 'registres': registres, 'internet': internet, 'etat_sous_mission': 'fait' if not echecs else 'a_verifier',
              'summary': '%d SIREN recherché(s) : %d fiche(s) lue(s), %d non consultée(s) (source indisponible ou politique de sortie).' % (len(registres), len(items), echecs)}
    return result, ('accepte' if not echecs else 'reserves'), sources, {'route': {'purpose': 'registres_publics'}, 'sirens': len(registres)}


# ------------------------------------------------------------------------------------------------ 6. relecture contradictoire (C27)
REF_ARTICLE = re.compile(r"\barticles?\s+((?:[LRDA]\.?\s?)?\d[\d\-]*(?:\.\d+)*)(?:\s+et\s+suivants|\s+à\s+[LRDA]?\.?\s?\d[\d\-.]*)?\s+du\s+code\s+"
                         r"((?:(?:de|du|des|la|général|generale|générale)\s+)*)([a-zàâçéèêëîïôûùüÿ’'\-]+)", re.I)
REF_POURVOI = re.compile(r"\b(?:n°\s?|pourvoi\s+(?:n°\s?)?)(\d{2}[-.]\d{2}[.\-]\d{3})\b", re.I)
MONTANT = re.compile(r"(\d{1,3}(?:[ \u00a0\u202f.]\d{3})+(?:,\d{1,2})?|\d+(?:,\d{1,2})?)\s?(?:€|euros?\b)", re.I)


def _cle_ref(texte):
    return re.sub(r'[^a-z0-9]', '', fold(str(texte or '')))


def references_citees(texte):
    """Références juridiques citées dans un texte (articles d'un code, numéros de pourvoi), avec leur clé de rapprochement : numéro de
    l'article et premier mot significatif du code (« civil », « commerce », « procédure »…)."""
    out, vues = [], set()
    for m in REF_ARTICLE.finditer(texte or ''):
        mot = re.sub(r"^l[’']", '', fold(m.group(3)))
        num, code = _cle_ref(m.group(1)), _cle_ref(mot)
        cle = num + '|' + code
        if num and cle not in vues:
            vues.add(cle)
            out.append({'texte': _court(m.group(0), 160), 'cle': cle, 'genre': 'texte', 'numero': num, 'code': code})
    for m in REF_POURVOI.finditer(texte or ''):
        cle = _cle_ref(m.group(1))
        if cle not in vues:
            vues.add(cle)
            out.append({'texte': _court(m.group(0), 160), 'cle': cle, 'genre': 'decision', 'numero': cle, 'code': ''})
    return out


def reference_verifiee(ref, verifiees):
    """Une référence citée est vérifiée si une source juridique revérifiée (C09) porte le même numéro (et le même code pour un article)."""
    for v in verifiees:
        k = _cle_ref(' '.join(str(v.get(x) or '') for x in ('reference', 'title', 'identifier')))
        if ref['numero'] and ref['numero'] in k and (ref['genre'] == 'decision' or not ref['code'] or ref['code'] in k):
            return v
    return None


def _montants(texte):
    out = set()
    for m in MONTANT.finditer(texte or ''):
        v = re.sub(r'[   .]', '', m.group(1)).replace(',', '.')
        try:
            out.add('%.2f' % float(v))
        except ValueError:
            pass
    return out


def _euros(valeur):
    return ('{:,.2f}'.format(float(valeur))).replace(',', ' ').replace('.', ',') + ' €'


def _sections(desk, mission_id):
    T = _t()
    out = []
    for t in T._tasks(desk, mission_id):
        if t['task_type'] == 'section' and t['artifact']:
            a = T.artifact(desk, t['artifact'])
            if a:
                out.append({'code': t['code'], 'titre': t['title'], 'position': t['position'], 'contenu': a['content']})
    return sorted(out, key=lambda s: s['position'])


def _evenements(desk, mission):
    if not mission.get('snapshot'):
        return []
    try:
        from . import sources5614
        return sources5614.get_snapshot(desk, mission['snapshot']).get('events', [])
    except Stop:
        return []


def controles_deterministes(desk, mission, texte, fiche, bordereau, recherche, demandes, sections):
    """Contrôles faits par le code (jamais par le seul modèle) : chiffres, références, pièces, calendrier, correspondance entre avocats."""
    from .controle5614 import PIECE
    out = []
    # chiffres : un montant du dispositif doit se retrouver dans la discussion ou les demandes maintenues
    dispositif = ' '.join(s['contenu'].get('text', '') for s in sections if 'dispositif' in fold(s['titre']))
    reste_texte = ' '.join(s['contenu'].get('text', '') for s in sections if 'dispositif' not in fold(s['titre'])) + ' ' + json.dumps(demandes or {}, ensure_ascii=False)
    seuls = sorted(_montants(dispositif) - _montants(reste_texte))
    out.append({'code': 'chiffres', 'libelle': 'Cohérence des chiffres', 'statut': 'a_verifier' if seuls else 'ok',
                'detail': ('Montant(s) du dispositif absent(s) de la discussion et des demandes maintenues : %s.' % ', '.join(_euros(x) for x in seuls[:8]))
                if seuls else ('Montants du dispositif retrouvés dans la discussion.' if _montants(dispositif) else 'Aucun montant chiffré au dispositif.')})
    # références : toute référence citée doit avoir été revérifiée sur une source officielle (C09) ; sinon elle ne doit pas être citée
    verifiees = list((recherche or {}).get('sources_juridiques') or [])
    citees = references_citees(texte)
    non = [r for r in citees if not reference_verifiee(r, verifiees)]
    out.append({'code': 'references', 'libelle': 'Références citées vérifiées', 'statut': 'ko' if non else 'ok', 'non_verifiees': [r['texte'] for r in non][:30],
                'detail': ('%d référence(s) citée(s) sans vérification sur une source officielle : à vérifier ou retirer (%s).' % (len(non), ' ; '.join(r['texte'] for r in non[:5])))
                if non else ('%d référence(s) citée(s), toutes vérifiées.' % len(citees) if citees else 'Aucune référence juridique citée.')})
    # pièces : citées dans le texte = présentes au bordereau (numérotation continue), aucune manquante, à choisir ou exclue
    items = (bordereau or {}).get('items') or []
    au_bordereau = {str(i['numero']) for i in items}
    citees_p = sorted({str(int(m.group(1))) for m in PIECE.finditer(texte or '')}, key=int)
    hors = [n for n in citees_p if n not in au_bordereau and n not in {str(x['numero']) for x in (bordereau or {}).get('exclues') or []}]
    douteuses = [i for i in items if i.get('statut') in ('manquante', 'a_choisir')]
    nums = sorted(int(n) for n in au_bordereau if n.isdigit())
    trous = [n for n in range(1, nums[-1] + 1) if n not in nums] if nums else []
    detail = []
    if hors:
        detail.append('pièce(s) citée(s) absente(s) du bordereau : n° %s' % ', '.join(hors))
    if douteuses:
        detail.append('pièce(s) du bordereau sans fichier sûr : n° %s' % ', '.join(str(i['numero']) for i in douteuses))
    if trous:
        detail.append('numérotation non continue (n° %s absent(s))' % ', '.join(str(n) for n in trous[:10]))
    out.append({'code': 'pieces', 'libelle': 'Pièces citées présentes au bordereau', 'statut': 'ko' if hors or douteuses else ('a_verifier' if trous else 'ok'),
                'detail': (('; '.join(detail) + '.')[:1].upper() + ('; '.join(detail) + '.')[1:]) if detail else '%d pièce(s) citée(s), toutes au bordereau.' % len(citees_p)})
    # calendrier de procédure : date de clôture et audience lues dans l'agenda du dossier (indicatives tant qu'aucune pièce ne les confirme)
    evts = _evenements(desk, mission)
    aujourd = date.today().isoformat()
    clotures = [e for e in evts if re.search(r'cloture|mise en etat|ordonnance de cloture', fold(e.get('title', '')))]
    audiences = [e for e in evts if re.search(r'audience|plaidoirie|delibere', fold(e.get('title', '')))]
    passees = [e for e in clotures if str(e.get('starts', ''))[:10] and str(e.get('starts', ''))[:10] < aujourd]
    if passees:
        cal = ('ko', 'Date de clôture inscrite à l’agenda déjà passée (%s) : vérifier la recevabilité de nouvelles conclusions (révocation de l’ordonnance de clôture).'
               % str(passees[-1]['starts'])[:10])
    elif clotures:
        cal = ('a_verifier', 'Clôture inscrite à l’agenda le %s (date indicative, à confirmer par l’avis du greffe) ; conclusions à notifier avant.' % str(clotures[0]['starts'])[:10])
    else:
        cal = ('a_verifier', 'Aucune date de clôture ni d’audience trouvée dans l’agenda du dossier : vérifier le calendrier de procédure et les délais.')
    out.append({'code': 'calendrier', 'libelle': 'Délais et calendrier de procédure', 'statut': cal[0], 'detail': cal[1] + (
        (' Audience : %s.' % str(audiences[0]['starts'])[:10]) if audiences else '')})
    # correspondance entre avocats et notes internes : jamais produites
    exclues = (bordereau or {}).get('exclues') or []
    mention = re.search(r"\b(?:lettre|courrier|correspondance)s?\s+(?:officieuse|confidentielle|entre avocats)", fold(texte or ''))
    out.append({'code': 'correspondance', 'libelle': 'Correspondance entre avocats jamais produite',
                'statut': 'ko' if exclues else ('a_verifier' if mention else 'ok'),
                'detail': ('Pièce(s) n° %s citée(s) mais non communicable(s) (correspondance entre avocats ou note interne) : retirer la citation.'
                           % ', '.join(str(x['numero']) for x in exclues)) if exclues else (
                    'Le texte mentionne une correspondance confidentielle : vérifier qu’elle n’est ni citée ni produite.' if mention
                    else 'Aucune correspondance entre avocats ni note interne au bordereau.')})
    return out


def executer_relecture(desk, mission, task):
    T = _t()
    refs, contents = T._inputs(desk, mission, task)
    par = {c['type']: c['contenu'] for c in contents}
    assemble = par.get('assemblage') or {}
    texte = str(assemble.get('text') or '')
    fiche = par.get('fiche_adverse') or {}
    moyens = [{'numero': m['numero'], 'intitule': _court(m.get('intitule'), 300), 'resume': _court(m.get('resume'), 300)} for m in fiche.get('moyens') or []]
    sections = _sections(desk, mission['id'])
    controles = controles_deterministes(desk, mission, texte, fiche, par.get('bordereau'), par.get('recherche'), par.get('demandes_maintenues'), sections)
    couverture, risques, observations, stats, route = [], [], [], {'lots': 0, 'reussis': 0, 'en_echec': 0}, {'purpose': 'relecture_deterministe'}
    hors_delai = _hors_delai(mission)
    if texte and moyens and not hors_delai:
        base = {'tache': task['code'], 'consigne': task['instruction'] + ' Relecture contradictoire : pour chaque moyen adverse ci-dessous, statut et passage du projet.',
                'moyens_adverses': moyens, 'regles': ['un moyen absent du projet est « sans_reponse »', 'tu ne cites aucune référence juridique', 'tu ne réécris pas le projet']}
        reuni, stats, route = par_lots(desk, mission, task, 'relecture_contradictoire', base, [{'origine': 'projet de conclusions', 'texte': texte}], RELECTURE, 'relecture')
        rang = {'repondu': 2, 'partiel': 1, 'sans_reponse': 0}
        meilleur = {}
        for c in reuni['couverture']:
            n = int(c.get('numero') or 0)
            if n and (n not in meilleur or rang[c['statut']] > rang[meilleur[n]['statut']]):
                meilleur[n] = c
        risques, observations = reuni['risques'], reuni['observations']
        for m in moyens:
            c = meilleur.get(m['numero'])
            couverture.append({'numero': m['numero'], 'intitule': m['intitule'], 'statut': c['statut'] if c else ('a_verifier' if not stats['reussis'] else 'sans_reponse'),
                               'passage': (c or {}).get('passage', ''), 'observation': (c or {}).get('observation', '') or ('' if c else (
                                   'Relecture du modèle non exploitable : à vérifier.' if not stats['reussis'] else 'Absent du tableau de la relecture : aucune réponse identifiée.'))})
    else:
        for m in moyens:
            couverture.append({'numero': m['numero'], 'intitule': m['intitule'], 'statut': 'a_verifier', 'passage': '',
                               'observation': 'Échéance dépassée : relecture par le modèle non lancée.' if hors_delai else 'Projet non disponible : à vérifier.'})
    sans = [c for c in couverture if c['statut'] in ('sans_reponse', 'a_verifier')]
    controles.insert(0, {'code': 'couverture', 'libelle': 'Chaque moyen adverse a sa réponse',
                         'statut': 'ko' if any(c['statut'] == 'sans_reponse' for c in couverture) else ('a_verifier' if sans or not moyens else 'ok'),
                         'detail': ('%d moyen(s) adverse(s) : %d répondu(s), %d partiel(s), %d sans réponse ou à vérifier.' % (
                             len(couverture), sum(1 for c in couverture if c['statut'] == 'repondu'), sum(1 for c in couverture if c['statut'] == 'partiel'), len(sans)))
                         if moyens else 'Aucun moyen adverse numéroté (fiche de l’adversaire absente ou partielle) : couverture à vérifier.'})
    ko = [c for c in controles if c['statut'] == 'ko']
    partiel = bool(moyens) and texte and not hors_delai and stats['reussis'] < max(1, stats['lots'])
    result = {'couverture': couverture, 'controles': controles, 'risques': risques, 'observations': observations, 'format': stats, 'partiel': bool(partiel),
              'agent': AGENTS['relecture_contradictoire'][0], 'redacteur_distinct': True,
              'etat_sous_mission': 'a_verifier' if ko or partiel else 'fait',   # un contrôle « à vérifier » est un point à arbitrer de la note, pas un défaut
              'items': [{'texte': 'Moyen n° %d — %s : %s' % (c['numero'], c['intitule'], LIBELLES_COUVERTURE.get(c['statut'], c['statut'])), 'statut': c['statut'], 'source_ids': []}
                        for c in couverture],
              'summary': 'Relecture contradictoire : %d contrôle(s) à corriger, %d à vérifier ; %s' % (len(ko), sum(1 for c in controles if c['statut'] == 'a_verifier'),
                                                                                                     controles[0]['detail'])}
    return result, ('accepte' if not ko and not partiel else 'reserves'), [], {'route': route, 'format': stats}


# ------------------------------------------------------------------------------------------------ O5 : note de synthèse (C28, sans modèle)
def _libelles_sources(desk, mission, tasks_par_code):
    """Identifiant de source → (libellé, genre) : pièces et courriels de l'instantané, décisions et textes revérifiés, registres, artefacts."""
    T = _t()
    lib = {}
    if mission.get('snapshot'):
        try:
            from . import sources5614
            snap = sources5614.get_snapshot(desk, mission['snapshot'])
            for f in snap.get('files', []):
                lib[f['id']] = (f['name'], 'piece')
            for m in snap.get('mails', []):
                lib[m['id']] = ('Courriel du %s' % str(m.get('date', ''))[:10], 'courriel')
            for e in snap.get('events', []):
                lib[e['id']] = ('Agenda : %s (%s)' % (e.get('title', ''), str(e.get('starts', ''))[:10]), 'agenda')
        except Stop:
            pass
    for code, t in tasks_par_code.items():
        lib['artefact-' + code] = ('Analyse %s — %s' % (code, t['title']), 'analyse')
        if t['task_type'] == 'recherche' and t['artifact']:
            a = T.artifact(desk, t['artifact'])
            for s in (a['content'] if a else {}).get('sources_juridiques') or []:
                lib['authority-' + str(s.get('authority_id', ''))[:20]] = (str(s.get('reference') or s.get('title') or ''), 'decision' if s.get('kind') == 'decision' else 'texte')
        if t['task_type'] == 'recherche_complementaire' and t['artifact']:
            a = T.artifact(desk, t['artifact'])
            for r in (a['content'] if a else {}).get('registres') or []:
                lib[r['source_id']] = ('Registre public : %s (SIREN %s)' % ((r.get('fiche') or {}).get('nom') or r.get('nom_dossier', ''), r['siren']), 'registre')
    return lib


def _phrases(texte):
    out = []
    for p in re.split(r'(?<=[.!?;])\s+|\n+', str(texte or '')):
        p = re.sub(r'\s+', ' ', p).strip()
        if len(p) >= 12:
            out.append(p)
    return out


def comparer(ancien, nouveau, libelle):
    """Comparaison de deux versions : phrases ajoutées et retirées, demandes du dispositif, pièces citées."""
    from .controle5614 import PIECE
    if not ancien:
        return {'precedente': libelle, 'disponible': False, 'resume': 'Aucune version précédente lue (%s).' % libelle}
    a, n = _phrases(ancien), _phrases(nouveau)
    ka, kn = {_cle(x): x for x in a}, {_cle(x): x for x in n}
    ajouts = [kn[k] for k in kn if k not in ka]
    retraits = [ka[k] for k in ka if k not in kn]
    def dispositif(t):
        i = fold(t).find('par ces motifs')
        return _phrases(t[i:]) if i >= 0 else []
    da, dn = {_cle(x): x for x in dispositif(ancien)}, {_cle(x): x for x in dispositif(nouveau)}
    pa = {str(int(m.group(1))) for m in PIECE.finditer(ancien)}
    pn = {str(int(m.group(1))) for m in PIECE.finditer(nouveau)}
    ratio = difflib.SequenceMatcher(None, [_cle(x) for x in a], [_cle(x) for x in n], autojunk=False).ratio()
    return {'precedente': libelle, 'disponible': True, 'phrases_ajoutees': [_court(x, 220) for x in ajouts[:20]], 'phrases_retirees': [_court(x, 220) for x in retraits[:20]],
            'nb_ajouts': len(ajouts), 'nb_retraits': len(retraits), 'demandes_ajoutees': [_court(dn[k], 220) for k in dn if k not in da][:10],
            'demandes_retirees': [_court(da[k], 220) for k in da if k not in dn][:10], 'pieces_ajoutees': sorted(pn - pa, key=int), 'pieces_retirees': sorted(pa - pn, key=int),
            'proximite': round(ratio, 2),
            'resume': '%s : %d phrase(s) ajoutée(s), %d retirée(s) ; demandes du dispositif : %d ajoutée(s), %d retirée(s) ; pièces citées : %d ajoutée(s), %d retirée(s).' % (
                libelle, len(ajouts), len(retraits), len([k for k in dn if k not in da]), len([k for k in da if k not in dn]), len(pn - pa), len(pa - pn))}


def executer_synthese(desk, mission, task):
    """Note de synthèse, projet de questions au client, comparaisons, paragraphes reliés à leurs sources, local strict : sans appel au modèle."""
    from .controle5614 import PIECE
    from .selection_sources5697 import local_strict
    T = _t()
    refs, contents = T._inputs(desk, mission, task)
    tasks = T._tasks(desk, mission['id'])
    par_code = {t['code']: t for t in tasks}
    contenu = lambda typ: next((T.artifact(desk, t['artifact'])['content'] for t in tasks if t['task_type'] == typ and t['artifact'] and T.artifact(desk, t['artifact'])), {}) or {}
    fiche, dossier, rech, comp = contenu('analyse_adverse'), contenu('analyse_dossier'), contenu('recherche'), contenu('recherche_complementaire')
    relu, assemble, bord, sel = contenu('relecture_contradictoire'), contenu('assemblage'), contenu('bordereau'), contenu('selection_ecritures')
    t11 = next((t for t in tasks if t['output_type'] == 'demandes_maintenues' and t['artifact']), None)
    demandes = ((T.artifact(desk, t11['artifact']) or {}).get('content') if t11 else None) or {}
    lib = _libelles_sources(desk, mission, par_code)
    strict = local_strict(desk)
    verifiees = list(rech.get('sources_juridiques') or [])
    # ------------------------------------------------ paragraphes reliés à leurs sources
    numeros_bord = {str(i['numero']): i for i in bord.get('items') or []}
    paragraphes = []
    for s in _sections(desk, mission['id']):
        for n, p in enumerate(s['contenu'].get('paragraphes') or [], 1):
            texte = str(p.get('texte') or '')
            srcs = [{'id': sid, 'libelle': lib.get(sid, (sid, 'autre'))[0], 'genre': lib.get(sid, (sid, 'autre'))[1]} for sid in (p.get('source_ids') or [])]
            for num in sorted({str(int(m.group(1))) for m in PIECE.finditer(texte)}, key=int):
                i = numeros_bord.get(num)
                srcs.append({'id': 'piece-%s' % num, 'libelle': 'Pièce n° %s — %s' % (num, (i or {}).get('intitule') or 'absente du bordereau'), 'genre': 'piece',
                             'etat': (i or {}).get('statut', 'absente')})
            for r in references_citees(texte):
                v = reference_verifiee(r, verifiees)
                srcs.append({'id': r['cle'], 'libelle': r['texte'], 'genre': r['genre'], 'etat': 'verifiee' if v else 'non_verifiee'})
            paragraphes.append({'section': s['titre'], 'code': s['code'], 'n': n, 'extrait': _court(texte, 180), 'sources': srcs[:12], 'sans_source': not srcs,
                                'reference_non_verifiee': any(x.get('etat') == 'non_verifiee' for x in srcs)})
    # ------------------------------------------------ comparaisons
    ancien = ''
    if sel.get('ours') and mission.get('snapshot'):
        from . import sources5614
        r = desk.db.execute("SELECT text FROM readings5614 WHERE snapshot=? AND source_id=?", (mission['snapshot'], sources5614.source_id(mission['matter'], sel['ours']))).fetchone()
        ancien = r['text'] if r else ''
    nouveau = str(assemble.get('text') or '')
    comparaisons = [comparer(ancien, nouveau, 'Nos dernières conclusions (%s)' % str(sel.get('ours', '')).rsplit('/', 1)[-1] if sel.get('ours') else 'Nos dernières conclusions')]
    t16 = next((t for t in tasks if t['task_type'] == 'assemblage'), None)
    if t16:
        prec = desk.db.execute("SELECT content FROM artifacts5614 WHERE task=? AND state='remplace' ORDER BY version DESC LIMIT 1", (t16['id'],)).fetchone()
        if prec:
            comparaisons.append(comparer(str((json.loads(prec['content']) or {}).get('text') or ''), nouveau, 'Version précédente du projet'))
    # ------------------------------------------------ questions au client (projet, jamais envoyé)
    questions = [{'question': q.get('question', ''), 'motif': q.get('motif', ''), 'origine': 'Analyse de notre dossier'} for q in dossier.get('elements_a_demander') or []]
    for c in relu.get('couverture') or []:
        if c['statut'] == 'sans_reponse':
            questions.append({'question': 'Avez-vous des éléments (documents, faits datés) pour répondre à l’argument adverse : « %s » ?' % _court(c['intitule'], 160),
                              'motif': 'Moyen adverse n° %d sans réponse dans le projet' % c['numero'], 'origine': 'Relecture contradictoire'})
    vues, qs = set(), []
    for q in questions:
        if q['question'] and _cle(q['question']) not in vues:
            vues.add(_cle(q['question']))
            qs.append(q)
    # ------------------------------------------------ note de synthèse
    choix, risques, arbitrages = [], [], []
    if sel.get('ours') or sel.get('theirs'):
        choix.append({'texte': 'Écritures retenues : nos conclusions « %s » et les conclusions adverses « %s »%s.' % (
            str(sel.get('ours', '')).rsplit('/', 1)[-1], str(sel.get('theirs', '')).rsplit('/', 1)[-1], ' (retenues d’office, un seul candidat de chaque côté)' if sel.get('automatique') else ''),
            'sources': ['artefact-C03']})
    if mission.get('profile'):
        choix.append({'texte': 'Procédure retenue : %s.' % mission['profile'], 'sources': ['artefact-C08']})
    if fiche.get('moyens'):
        choix.append({'texte': 'Réponse organisée sur les %d moyen(s) adverse(s) numéroté(s) de la fiche de l’adversaire.' % len(fiche['moyens']), 'sources': ['artefact-C22']})
    if demandes.get('items') and t11:
        choix.append({'texte': 'Demandes de nos précédentes écritures reprises : voir l’analyse C11 (%s).' % _court(demandes.get('summary', ''), 160), 'sources': ['artefact-' + t11['code']]})
    if bord.get('items'):
        choix.append({'texte': 'Bordereau à numérotation continue : %d pièce(s) (registre des pièces du dossier, puis numéro du fichier).' % len(bord['items']), 'sources': ['artefact-C15']})
    for x in (fiche.get('fins_de_non_recevoir') or []) + (fiche.get('exceptions') or []):
        risques.append({'texte': 'Fin de non-recevoir ou exception adverse : %s' % _court(x.get('texte'), 240), 'sources': list(x.get('source_ids') or [])})
    for x in fiche.get('demandes_chiffrees') or []:
        risques.append({'texte': 'Demande adverse chiffrée (%s) : %s%s' % (LIBELLES_CATEGORIE.get(x.get('categorie'), ''), _court(x.get('objet'), 160),
                                                                           (' — ' + x['montant']) if x.get('montant') else ''), 'sources': list(x.get('source_ids') or [])})
    for p in dossier.get('points_faibles') or []:
        risques.append({'texte': 'Point faible (%s) : %s' % (LIBELLES_GRAVITE.get(p.get('gravite'), ''), _court(p.get('texte'), 240)), 'sources': list(p.get('source_ids') or [])})
    for r in relu.get('risques') or []:
        risques.append({'texte': 'Relecture contradictoire (%s) : %s' % (LIBELLES_GRAVITE.get(r.get('gravite'), ''), _court(r.get('texte'), 240)), 'sources': ['artefact-C27']})
    for c in relu.get('controles') or []:
        if c['statut'] != 'ok':
            arbitrages.append({'texte': '%s : %s' % (c['libelle'], c['detail']), 'sources': ['artefact-C27']})
    for c in relu.get('couverture') or []:
        if c['statut'] in ('sans_reponse', 'partiel'):
            arbitrages.append({'texte': 'Moyen adverse n° %d (%s) : %s — répondre, ou décider de ne pas répondre.' % (c['numero'], _court(c['intitule'], 120),
                                                                                                            LIBELLES_COUVERTURE[c['statut']].lower()), 'sources': ['artefact-C22', 'artefact-C27']})
    for d in desk.db.execute("SELECT question FROM decisions5614 WHERE mission=? AND state='a_decider' AND kind<>'validation'", (mission['id'],)):
        arbitrages.append({'texte': 'Décision en attente : ' + _court(d['question'], 240), 'sources': []})
    if qs:
        arbitrages.append({'texte': '%d question(s) au client à relire avant tout envoi par vos soins (projet).' % len(qs), 'sources': ['artefact-C25']})
    for groupe in (choix, risques, arbitrages):
        for x in groupe:
            x['sources'] = [{'id': s, 'libelle': lib.get(s, (s, 'autre'))[0], 'genre': lib.get(s, (s, 'autre'))[1]} for s in x['sources']][:8]
    # ------------------------------------------------ mode local strict et ce qui n'a pas pu être vérifié
    non_verifie = []
    if rech.get('status') not in ('completed', 'partial') or not rech.get('verified_count'):
        non_verifie.append('Droit et jurisprudence : aucune référence revérifiée sur une source officielle (%s).' % (
            'mode local strict' if strict else _court(rech.get('summary') or 'connecteurs absents ou indisponibles', 160)))
    for x in next((c.get('non_verifiees') for c in relu.get('controles') or [] if c['code'] == 'references'), []) or []:
        non_verifie.append('Référence citée non vérifiée : « %s » — à vérifier ou retirer.' % x)
    if comp.get('statut') in ('mode_local_strict', 'indisponible', 'partiel', 'hors_delai'):
        non_verifie.append('Registres publics : %s' % _court(comp.get('summary'), 200))
    non_verifie.append(comp.get('internet') or 'Recherche internet : non lancée sans votre accord.')
    note = {'choix': choix, 'risques': risques[:30], 'arbitrages': arbitrages[:30]}
    result = {'note': note, 'questions_client': qs[:30], 'questions_client_etat': 'projet', 'envoye': False, 'comparaisons': comparaisons, 'paragraphes': paragraphes[:300],
              'paragraphes_sans_source': sum(1 for p in paragraphes if p['sans_source']), 'local_strict': strict, 'non_verifie': non_verifie[:40],
              'etat_sous_mission': 'fait',
              'summary': 'Note de synthèse : %d choix, %d risque(s), %d point(s) à arbitrer ; %d question(s) au client (projet) ; %d paragraphe(s) reliés à leurs sources (%d sans source)%s.' % (
                  len(choix), len(risques), len(arbitrages), len(qs), len(paragraphes), sum(1 for p in paragraphes if p['sans_source']), ' ; mode local strict' if strict else '')}
    return result, 'accepte', [], {'route': {'purpose': 'synthese_sans_modele'}}


EXECUTEURS = {'analyse_adverse': _robuste(executer_adversaire), 'lecture_dossier': None, 'lecture_echanges_client': None,
              'analyse_dossier': _robuste(executer_dossier), 'recherche_complementaire': _robuste(executer_complementaires),
              'relecture_contradictoire': _robuste(executer_relecture), 'synthese_avocat': _robuste(executer_synthese)}


def enregistrer(executors):
    """Branche les sous-missions dans ``taches5614.EXECUTORS`` : lectures de notre dossier par les exécuteurs existants (rendues facultatives),
    puis journal des échanges du lot I2 posé autour de CHAQUE exécuteur (une seule fois)."""
    executors.update({k: v for k, v in EXECUTEURS.items() if v is not None})
    executors['lecture_dossier'] = _robuste(executors['lecture_pieces'])
    executors['lecture_echanges_client'] = _robuste(executors['lecture_echanges'])
    for k, v in list(executors.items()):
        if not getattr(v, 'journalise56118', False):
            executors[k] = journalise(v)
    return executors


# ------------------------------------------------------------------------------------------------ carte « Résultat à valider »
def pour_carte(desk, mission, tasks, by_type):
    """Éléments, « Reste à vérifier » et section « Recherche approfondie » ajoutés à la carte par ``taches5614._carte_package``. Rien si la
    mission n'a pas de sous-missions (autres parcours)."""
    from . import resultat56118 as R
    first = lambda typ: (by_type.get(typ) or [(None, {})])[0][1] or {}
    if not any(t['task_type'] in ('analyse_adverse', 'synthese_avocat', 'relecture_contradictoire') for t in tasks):
        return {'elements': [], 'reste': [], 'section': None}
    fiche, dossier, relu, synth, comp = first('analyse_adverse'), first('analyse_dossier'), first('relecture_contradictoire'), first('synthese_avocat'), first('recherche_complementaire')
    elements, reste = [], []
    if synth.get('note'):
        note = synth['note']
        elements.append(R.element('note_synthese', 'Note de synthèse pour l’avocat', 'acte', '', _sha(note), apercu=' · '.join(x['texte'] for x in (note['choix'] + note['arbitrages'])[:3]),
                                  etat='a_verifier' if synth.get('local_strict') or note['arbitrages'] else 'pret',
                                  motif='%d choix, %d risque(s), %d point(s) à arbitrer' % (len(note['choix']), len(note['risques']), len(note['arbitrages']))))
        if synth.get('questions_client'):
            elements.append(R.element('questions_client', 'Projet de questions au client (jamais envoyé)', 'acte', '', _sha(synth['questions_client']),
                                      apercu=' · '.join(q['question'] for q in synth['questions_client'][:3]), etat='a_verifier',
                                      motif='Projet : AxiorHub ne l’envoie pas ; à relire puis à adresser par vos soins.'))
    if relu.get('couverture') is not None and 'relecture_contradictoire' in by_type:
        cov = relu['couverture']
        elements.append(R.element('relecture', 'Relecture contradictoire : tableau moyen adverse → réponse', 'acte', '', _sha({'c': cov, 'k': relu.get('controles')}),
                                  apercu='%d moyen(s) : %d répondu(s), %d partiel(s), %d sans réponse ou à vérifier' % (
                                      len(cov), sum(1 for c in cov if c['statut'] == 'repondu'), sum(1 for c in cov if c['statut'] == 'partiel'),
                                      sum(1 for c in cov if c['statut'] in ('sans_reponse', 'a_verifier'))),
                                  etat='pret' if relu.get('etat_sous_mission') == 'fait' else 'a_verifier'))
        for c in cov:
            if c['statut'] == 'sans_reponse':
                reste.append('Moyen adverse n° %d (%s) : aucune réponse identifiée dans les conclusions.' % (c['numero'], _court(c['intitule'], 120)))
        for c in relu.get('controles') or []:
            if c['statut'] == 'ko' and c['code'] != 'couverture':
                reste.append('Relecture contradictoire — %s : %s' % (c['libelle'], c['detail']))
    for nom, contenu in (('Analyse de l’adversaire', fiche), ('Analyse de notre dossier', dossier), ('Relecture contradictoire', relu)):
        if contenu.get('partiel'):
            reste.append('%s : résultat partiel (réponse du modèle non conforme au format après une reprise) — à vérifier.' % nom)
        if contenu.get('erreur'):
            reste.append('%s : sous-mission non aboutie (%s) — à vérifier.' % (nom, contenu['erreur']))
    if fiche.get('pieces_manquantes'):
        reste.append('Pièce(s) adverse(s) invoquée(s) et non communiquée(s) : n° %s — à réclamer à l’adversaire si utile.' % ', '.join(
            str(p.get('numero')) for p in fiche['pieces_manquantes'][:12]))
    if synth.get('local_strict'):
        reste.append('Mode local strict : aucune source externe consultée (droit, registres, internet) ; la note liste ce qui n’a pas pu être vérifié.')
    if synth.get('questions_client'):
        reste.append('Questions au client : projet seulement, jamais envoyé par AxiorHub.')
    if comp.get('statut') == 'indisponible':
        reste.append('Recherches complémentaires : registres publics indisponibles — à refaire.')
    section = {'note': synth.get('note'), 'questions_client': synth.get('questions_client') or [], 'couverture': relu.get('couverture') or [],
               'controles': relu.get('controles') or [], 'comparaisons': synth.get('comparaisons') or [], 'paragraphes': synth.get('paragraphes') or [],
               'paragraphes_sans_source': synth.get('paragraphes_sans_source', 0), 'local_strict': bool(synth.get('local_strict')), 'non_verifie': synth.get('non_verifie') or [],
               'complementaires': {k: comp.get(k) for k in ('statut', 'summary', 'internet')} if comp else None,
               'adversaire': {k: fiche.get(k) for k in ('summary', 'demandes_chiffrees', 'fins_de_non_recevoir', 'exceptions', 'pieces_manquantes')} if fiche else None}
    return {'elements': elements, 'reste': reste, 'section': section}


# ------------------------------------------------------------------------------------------------ avancement (relu à chaque affichage)
def _etat_groupe(taches, principale):
    utiles = [t for t in taches if not (t['task_type'] == 'correction' and t['run_state'] in ('a_preparer', 'en_attente'))]
    if not utiles:
        return 'prevu'
    if any(t['run_state'] == 'en_erreur' for t in utiles):
        return 'a_verifier'
    if any(t['run_state'] == 'en_cours' for t in utiles):
        return 'en_cours'
    finies = [t for t in utiles if t['run_state'] in ('terminee', 'annulee')]
    if not finies:
        return 'prevu'
    if len(finies) < len(utiles):
        return 'en_cours'
    p = next((t for t in utiles if t['code'] == principale), None)
    contenu = ((p or {}).get('result') or {}).get('content') or {}
    if contenu.get('etat_sous_mission') == 'a_verifier':
        return 'a_verifier'
    for t in utiles:
        if t['result_outcome'] in ('bloque', 'perime', 'incomplet') and (t['required'] or t['code'] == principale):
            return 'a_verifier'
        if t['result_outcome'] == 'reserves' and t['code'] == principale:
            return 'a_verifier'
    return 'fait'


def avancement(desk, mission_id, owner='cabinet', admin=False):
    """Sous-missions de la recherche approfondie d'une mission : état (prévu, en cours, fait, à vérifier), tâches, sources citées, schéma de
    sortie ; budget, échéance et état de l'ensemble ; journal des échanges du lot I2. ``None`` si la mission n'a pas de sous-missions."""
    T = _t()
    m = T.get(desk, mission_id, owner, admin)
    par_code = {t['code']: t for t in m['tasks']}
    if not any(t['task_type'] == 'analyse_adverse' for t in m['tasks']):
        return None
    lib = _libelles_sources(desk, m, par_code)
    liste = []
    for sm in SOUS_MISSIONS:
        taches = [par_code[c] for c in sm['taches'] if c in par_code]
        if not taches:
            continue
        etat = _etat_groupe(taches, sm['principale'])
        ids = []
        for t in taches:
            ids += [s for s in ((t.get('result') or {}).get('sources') or []) if s not in ids]
        p = par_code.get(sm['principale'])
        contenu = ((p or {}).get('result') or {}).get('content') or {}
        liste.append({'code': sm['code'], 'libelle': sm['libelle'], 'agent': sm['agent'], 'entree': sm['entree'], 'sortie': sm['sortie'], 'etat': etat,
                      'etat_libelle': ETATS[etat], 'resume': _court(contenu.get('summary') or ((p or {}).get('result') or {}).get('summary') or '', 300),
                      'taches': [{'code': t['code'], 'titre': t['title'], 'etat': t['run_state'], 'etat_libelle': t['label'], 'resultat': t['outcome_label']} for t in taches],
                      'sources': [{'id': s, 'libelle': lib.get(s, (s, 'autre'))[0], 'genre': lib.get(s, (s, 'autre'))[1]} for s in ids[:8]], 'nb_sources': len(ids)})
    try:
        from . import echanges56118
        echanges = echanges56118.synthese(desk, m['id'])['segments']
    except Exception:   # noqa: BLE001 — journal indisponible : la ligne le dit, rien n'est inventé
        echanges = ['Journal des échanges indisponible']
    return {'liste': liste, 'mission_etat': m['state'], 'mission_libelle': m['label'], 'budget': m['budget'], 'echeance': m.get('deadline') or '',
            'echanges': echanges, 'file': 'Sous-missions indépendantes mises en file ensemble ; un seul modèle local les traite l’une après l’autre.',
            'fait': sum(1 for x in liste if x['etat'] == 'fait'), 'total': len(liste)}
