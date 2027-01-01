"""5.6.122 (lot HN) : conduite vérifiée d'un travail juridique — AxiorHub conduit, le moteur exécute, le code vérifie.

Objectif : la pertinence juridique. Une seconde lecture par le même modèle reproduit ses erreurs ; ici chaque affirmation de l'IA est
RELUE PAR LE CODE avant d'être montrée (citation recopiée à l'identique d'un paragraphe du document, position existante, montant
présent dans une source, limite du mandat jamais exposée). Ce qui ne passe pas est écarté et compté ; le résultat dit ce qu'il n'a
pas pu vérifier. Rien n'est envoyé ni écrit dans un document : le résultat est à relire, la décision reste celle de l'avocat.

Premier parcours — **retour d'un contrat en négociation** (page « Mémoire des négociations », HV11), en quatre étapes :

1. **Contrôle déterministe** : ``negociation56122.examiner`` (refus réapparu mot pour mot, modifications adverses, définition ou annexe
   modifiée sous une clause identique) ;
2. **Contrôle sémantique par l'IA** : reformulation d'un refus (« entité concurrente » → « rivaux du secteur »), contournement,
   contradiction implicite, concession étendue ; un rapprochement n'est gardé que si sa citation est recopiée À L'IDENTIQUE du paragraphe
   désigné et si la position existe dans la mémoire du dossier ;
3. **Contrôle contradictoire** : pour chaque point critique, les arguments que soutiendrait l'autre partie et les faiblesses de notre
   refus ; une référence absente du contrat est marquée « à relire » ;
4. **Recommandation stratégique** : décision motivée (maintenir le refus, accepter avec aménagement, soumettre à l'avocat), rédaction
   alternative, projet de message au confrère (texte seul, jamais envoyé ; un envoi passe par « Vérifier avant remise »). Une rédaction
   qui reprend le refus, ou un texte qui expose un montant d'une limite du mandat, est retiré par le code.

Les limites du mandat (``hv11_positions`` nature « limite ») ne sont JAMAIS transmises au modèle : elles servent au contrôle du code.

**Moteurs** (réglage ``conduite56122:moteur``, administrateur) : ``interne`` (défaut : modèle et routage de la rédaction du cabinet,
mêmes contrôles que toute demande — pause, politique des données, niveaux de confidentialité, budget) ; ``harness`` (PRÉVERSION, DeepSeek
Harness par son SDK Python officiel ``deepseek_harness``, installé par l'administrateur ; voir ``MoteurHarness``). Le moteur est
remplaçable : les étapes, les contrôles et le résultat ne dépendent pas de lui. Chaque travail garde ses mesures (durée, appels,
affirmations écartées par le code, points retenus) pour comparer les moteurs sur les mêmes documents (``mesures``).

**Travail de fond** (``conduite56122``) : arrêt réel (« Arrêter » : génération incrémentée, le moteur est fermé, aucun résultat tardif
publié) ; reprise après une panne sans doublon (étapes terminées conservées, appel rejoué seulement pour l'étape interrompue, rien
d'externe n'est déclenché par ces étapes) ; livraison contrôlée (le résultat n'est « prêt » que si le document examiné est toujours
celui qui a été lu — empreinte relue — sinon « à revoir »).

Second parcours — **nouvelle pièce** (page « Reprise après une nouvelle pièce », HV2) : 1. la pièce est lisible (segments relus) ;
2. incidence : passages du projet touchés (mesure HV2, références à la pièce et au projet) ; 3. préparation : pour chaque passage NON
encore tranché par l'avocat, une rédaction, son motif, la nature de l'appui (fait établi, allégation, hypothèse) et la phrase de la pièce
qui l'appuie, ou une question précise s'il manque une information ; objectif et instruction du dossier (HV8) transmis, jamais la limite ;
4. contrôle par le code : un « fait établi » dont l'appui n'est pas recopié à l'identique de la pièce devient une hypothèse ; un montant
absent de la pièce et du passage, ou un montant d'une limite du mandat, impose UNE correction ciblée, puis le retrait ; une référence
absente de la pièce et du projet est « à relire » ; 5. restitution : propositions affichées sous chaque passage, « Reprendre ce texte »
passe par le choix « Modifier » de la reprise (geste de l'avocat ; écriture en modification suivie par la vue scindée).

API ``m56122/conduite/*`` (POST, CSRF ; lancer, etat, arreter : trois rôles, la personne qui a lancé le travail ou un administrateur ;
moteur : administrateur). Journal d'audit : ni formulations, ni limites, ni textes.
"""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import time
import uuid

from .common import Stop, fold

PREFIXE = 'm56122/conduite/'
JOB = 'conduite56122'
ROLES = ('administrateur', 'avocat', 'assistant')
ROUTES_POST = ('lancer', 'etat', 'arreter', 'moteur')
REGLAGE = 'conduite56122:moteur'
MOTEURS = {'interne': 'Moteur interne d’AxiorHub (recommandé)', 'harness': 'DeepSeek Harness — préversion, modèle local seulement'}
ETAPES = (('deterministe', 'Contrôle déterministe'), ('semantique', 'Contrôle sémantique par l’IA'),
          ('contradictoire', 'Contrôle contradictoire'), ('recommandation', 'Recommandation stratégique'))
RELATIONS = {'reprend': 'Reprend le refus sous une autre formulation', 'contourne': 'Contourne le refus (effet équivalent)',
             'contredit': 'Contredit implicitement la position', 'etend': 'Va au-delà de la concession accordée'}
DECISIONS = {'maintenir_refus': 'Maintenir le refus', 'accepter_amenagement': 'Accepter avec un aménagement', 'soumettre_avocat': 'À trancher par l’avocat'}
ETAPES_REPRISE = (('examiner', 'Examiner la pièce'), ('incidence', 'Mesurer son incidence'), ('preparer', 'Préparer les modifications'),
                  ('controler', 'Contrôler'), ('restituer', 'Restituer'))
APPUIS = {'fait_etabli': 'Fait établi par la pièce', 'allegation': 'Allégation d’une partie', 'hypothese': 'Hypothèse (déduction)'}
LOT_CARACTERES = 24000      # taille d'un lot de paragraphes envoyé au moteur
POINTS_MAX = 12             # points critiques traités aux étapes 3 et 4
CITATION_MIN = 12
SCHEMA = '''
CREATE TABLE IF NOT EXISTS hn_travaux(id TEXT PRIMARY KEY, parcours TEXT NOT NULL, matter TEXT NOT NULL, path TEXT NOT NULL,
    reference TEXT NOT NULL DEFAULT '', source_sha TEXT NOT NULL DEFAULT '', owner TEXT NOT NULL, role TEXT NOT NULL, moteur TEXT NOT NULL,
    etat TEXT NOT NULL, generation INTEGER NOT NULL DEFAULT 0, etapes TEXT NOT NULL DEFAULT '{}', resultat TEXT NOT NULL DEFAULT '{}',
    mesures TEXT NOT NULL DEFAULT '{}', erreur TEXT NOT NULL DEFAULT '', cree TEXT NOT NULL, maj TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS hn_travaux_path ON hn_travaux(path, cree);
'''
EXPORT = (('dossiers', 'conduites_verifiees', 'hn_travaux', 'desk.sqlite3', 'matter'),)
MESSAGES = {
    'conduite_introuvable': 'Travail introuvable.',
    'conduite_en_cours': 'Un contrôle approfondi de ce document est déjà en cours.',
    'conduite_moteur_inconnu': 'Moteur inconnu : choisissez le moteur interne ou Harness.',
    'conduite_moteur_reserve': 'Seul l’administrateur choisit le moteur de conduite.',
    'harness_absent': 'DeepSeek Harness n’est pas installé sur ce poste (paquet officiel « deepseek-harness-sdk », installé par '
                      'l’administrateur). Le moteur interne reste disponible.',
    'harness_moteur_local_requis': 'Harness n’est utilisé qu’avec le moteur local du cabinet (Unsloth ou llama-server sur ce poste) : '
                                   'aucun envoi externe par ce moteur en préversion. Réglez le moteur local, ou gardez le moteur interne.',
    'harness_outil_interdit': 'Harness a tenté d’utiliser un outil (commande, fichier) : travail interrompu, rien n’est retenu.',
    'harness_refus': 'Harness n’a pas abouti pour cette étape.',
    'reponse_illisible': 'Réponse du moteur illisible.',
    'conduite_arretee': 'Travail arrêté : aucun résultat n’est publié.',
    'conduite_piece_illisible': 'La pièce n’a pas de texte lisible : rien n’est proposé. Lancez la lecture (OCR) de la pièce, puis relancez.',
    'conduite_reprise_close': 'Cette reprise est close.',
}
STATUTS = {'conduite_en_cours': '409 Conflict', 'conduite_moteur_reserve': '403 Forbidden', 'conduite_introuvable': '404 Not Found'}

SYSTEME_SEMANTIQUE = (
    'Tu relis, pour un avocat, un contrat revenu de l’autre partie. On te donne des POSITIONS de négociation déjà prises dans le dossier '
    '(refus opposés, concessions accordées) et des PARAGRAPHES numérotés du contrat revenu. Cherche les paragraphes qui reprennent un refus '
    'sous une autre formulation, qui le contournent par un effet équivalent, qui contredisent implicitement une position, ou qui vont '
    'au-delà d’une concession. Ignore les rapprochements fortuits. Pour chaque rapprochement, recopie À L’IDENTIQUE une phrase ou un '
    'passage du paragraphe (au moins 12 caractères) : une citation non retrouvée mot pour mot sera écartée. Réponds en JSON : '
    '{"rapprochements": [{"position": "<id>", "bloc": "<bN>", "citation": "…", "relation": "reprend|contourne|contredit|etend", '
    '"explication": "en une ou deux phrases, en quoi le sens est le même ou contraire"}]}. Aucun rapprochement : liste vide.')
SYSTEME_CONTRADICTOIRE = (
    'Tu es l’avocat de l’autre partie. Pour chaque point, donne les arguments que tu opposerais pour défendre la clause du contrat revenu, '
    'puis les faiblesses de la position de notre cabinet. Sois concret, appuie-toi sur le texte cité ; n’invente ni article ni décision. '
    'Réponds en JSON : {"points": [{"id": "<id>", "arguments_adverses": ["…"], "faiblesses": ["…"]}]}.')
SYSTEME_REPRISE = (
    'Tu aides un avocat après la réception d’une nouvelle pièce. On te donne des SEGMENTS de la pièce, des PASSAGES du projet du cabinet '
    'touchés par elle (texte actuel et raison), l’objectif et les consignes du dossier. Pour chaque passage, propose une nouvelle rédaction '
    'qui tient compte de la pièce, son motif, la nature de son appui (fait_etabli : la pièce le prouve ; allegation : une partie l’affirme ; '
    'hypothese : déduction), et recopie À L’IDENTIQUE la phrase de la pièce qui l’appuie. N’invente ni montant, ni date, ni référence. '
    'S’il manque une information, pose une question précise au lieu de rédiger. Réponds en JSON : {"propositions": [{"passage": "<id>", '
    '"texte": "…", "motif": "…", "appui": "fait_etabli|allegation|hypothese", "citation_piece": "…"}], "questions": [{"passage": "<id>", '
    '"question": "…"}]}.')
SYSTEME_CORRECTION = (
    'Ces propositions ont été refusées par le contrôle pour les défauts indiqués. Corrige-les sans ajouter de montant, de date ni de '
    'référence absents de la pièce ou du passage ; si c’est impossible, renvoie une question. Même format JSON que précédemment.')
SYSTEME_RECOMMANDATION = (
    'Tu conseilles l’avocat du cabinet. Pour chaque point, propose une décision motivée (maintenir_refus, accepter_amenagement ou '
    'soumettre_avocat), une rédaction alternative de la clause qui préserve la position du cabinet, et un court projet de message au '
    'confrère (courtois, précis, sans révéler de marge de négociation). N’invente ni article ni décision. Réponds en JSON : '
    '{"recommandations": [{"id": "<id>", "decision": "…", "motif": "…", "redaction_alternative": "…", "message_confrere": "…"}]}.')


# ---------------------------------------------------------------------------------------------------- outils communs
def message(code):
    return MESSAGES.get(code, '')


def schema(desk):
    desk.db.executescript(SCHEMA)


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _espaces(texte):
    return ' '.join(str(texte or '').replace(' ', ' ').replace(' ', ' ').split())


def cite(texte, citation):
    """Vrai si ``citation`` est recopiée à l'identique de ``texte`` (espaces normalisés seulement) et assez longue pour signifier."""
    c = _espaces(citation)
    return len(c) >= CITATION_MIN and c in _espaces(texte)


def _json(raw):
    texte = re.sub(r'^```(?:json)?\s*|\s*```$', '', str(raw or '').strip())
    debut, fin = texte.find('{'), texte.rfind('}')
    if debut < 0 or fin <= debut:
        raise Stop('reponse_illisible')
    try:
        valeur = json.loads(texte[debut:fin + 1])
    except ValueError:
        raise Stop('reponse_illisible') from None
    if not isinstance(valeur, dict):
        raise Stop('reponse_illisible')
    return valeur


MONTANT = re.compile(r'(?<![\d,.])(\d{1,3}(?:[   .]\d{3})+|\d+)(?:,(\d{1,2}))?\s*(?:€|euros?\b|EUR\b)', re.I)


def montants(texte):
    """Montants en euros d'un texte, normalisés en centimes (« 980 000 € », « 980.000 euros », « 1500,50 € »)."""
    out = set()
    for m in MONTANT.finditer(str(texte or '')):
        entier = re.sub(r'[   .]', '', m.group(1))
        out.add(int(entier) * 100 + int((m.group(2) or '0').ljust(2, '0')))
    return out


def _refs(texte):
    try:
        from . import refs470
        return {r['id']: r['raw'] for r in refs470.extract(str(texte or ''))}
    except Exception:   # noqa: BLE001
        return {}


# ---------------------------------------------------------------------------------------------------- moteurs
def moteur_choisi(desk):
    try:
        v = desk.settings(REGLAGE, 'interne')
    except Exception:   # noqa: BLE001
        v = 'interne'
    return v if v in MOTEURS else 'interne'


class MoteurInterne:
    """Modèle et routage de la rédaction du cabinet (``docrequest520._model``) : la chaîne commune des appels au modèle s'applique."""
    nom = 'interne'

    def __init__(self, desk, matter, model=None):
        if model is None:
            from .docrequest520 import _model
            model = _model(desk, matter)
        self.model = model
        self.appels = 0

    def json(self, systeme, contexte, max_tokens=2400):
        self.appels += 1
        return _json(self.model.complete([{'role': 'system', 'content': systeme},
                                          {'role': 'user', 'content': json.dumps(contexte, ensure_ascii=False)}],
                                         temperature=0.1, max_tokens=max_tokens))

    def fermer(self):
        pass


SESSION_LOG_PATCH = '- id: session-log-deepseek\n  config:\n    enabled: false\n'


class MoteurHarness:
    """PRÉVERSION — DeepSeek Harness piloté par son SDK Python officiel (``deepseek_harness.DeepSeekHarness``).

    Garde-fous : modèle LOCAL seulement (moteur local du cabinet, ``moteur56118`` ; adresse de bouclage ou privée déclarée), donc aucun
    envoi externe par ce moteur ; foyer Harness isolé et espace de travail VIDE propres au cabinet (``<état>/harness56122``), aucun
    fichier du dossier n'y est copié : le contenu est passé dans la demande ; journal de session non transmis (``session-log-deepseek``
    désactivé) ; toute notification d'appel d'outil (commande, fichier) interrompt l'étape et rien n'est retenu. Harness étant en
    préversion (compatibilité annoncée comme changeante), cet adaptateur est la seule partie qui dépend de lui."""
    nom = 'harness'
    OUTILS = re.compile(r'tool|bash|pwsh|shell|exec|command/run|file', re.I)

    def __init__(self, desk, matter, travail='essai', fabrique=None):
        from . import moteur56118 as M
        cfg = M.fournisseur(desk.c)
        if not cfg or not M.est_local(cfg):
            raise Stop('harness_moteur_local_requis')
        if fabrique is None:
            try:
                from deepseek_harness import DeepSeekHarness as fabrique   # noqa: N813 — SDK officiel, installé par l'administrateur
            except ImportError:
                raise Stop('harness_absent') from None
        racine = Path(desk.c['state_dir']) / 'harness56122'
        foyer, vide = racine / 'foyer', racine / 'vide' / re.sub(r'[^\w-]', '', str(travail))[:40]
        for d in (foyer, vide):
            d.mkdir(mode=0o700, parents=True, exist_ok=True)
        patch = racine / 'axiorhub.patch.yml'
        patch.write_text(SESSION_LOG_PATCH, encoding='utf-8')
        cle = ''
        try:
            from .ai_gateway import secret_path
            p = secret_path(desk, M.ID)
            cle = p.read_text(encoding='utf-8').strip() if p.is_file() else ''
        except Exception:   # noqa: BLE001
            cle = ''
        self.travail = str(travail)
        self.appels = 0
        self.harness = fabrique(dsh_home=str(foyer), cwd=str(vide), provider='deepseek-official', model=str(cfg.get('model') or ''),
                                profile='sdk-minimal', patches=(str(patch),), base_url=str(cfg.get('url') or '').rstrip('/') + '/v1',
                                api_key=cle or 'local', max_tokens=4096)

    def _garde(self, notification):
        nom = json.dumps(notification, default=str)[:400] if not isinstance(notification, str) else notification[:400]
        if self.OUTILS.search(nom) and 'assistant' not in nom[:40]:
            raise Stop('harness_outil_interdit')

    def json(self, systeme, contexte, max_tokens=2400):
        self.appels += 1
        consigne = systeme + '\nN’utilise aucun outil : réponds directement, en JSON seulement.\n\n' + json.dumps(contexte, ensure_ascii=False)
        r = self.harness.run(consigne, session_id='axh-%s-%d' % (self.travail, self.appels), on_notification=self._garde)
        if getattr(r, 'finish_reason', '') == 'error':
            raise Stop('harness_refus')
        return _json(getattr(r, 'final_response', ''))

    def fermer(self):
        try:
            self.harness.close()
        except Exception:   # noqa: BLE001
            pass


def moteur(desk, matter, travail='essai', nom=None, model=None, fabrique=None):
    nom = nom or moteur_choisi(desk)
    if nom == 'harness':
        return MoteurHarness(desk, matter, travail, fabrique)
    return MoteurInterne(desk, matter, model)


# ---------------------------------------------------------------------------------------------------- étapes du parcours « négociation »
def _positions_ia(memoire):
    """Positions transmissibles au moteur : refus, concessions, accords. Les limites du mandat ne quittent jamais le code."""
    return [{'id': m['id'], 'nature': m['nature'], 'sujet': m['sujet'], 'formulation': m['texte']}
            for m in memoire if m['nature'] in ('refus', 'concession', 'accord') and m['texte']]


def _lots(paras):
    lot, taille = [], 0
    for p in paras:
        n = len(p['texte'])
        if lot and taille + n > LOT_CARACTERES:
            yield lot
            lot, taille = [], 0
        lot.append({'bloc': 'b%d' % p['index'], 'texte': p['texte']})
        taille += n
    if lot:
        yield lot


def semantique(m, paras, memoire, deja, continuer=lambda: True):
    """Étape 2. Rend (points gardés, affirmations écartées). ``deja`` : couples (position, bloc) déjà relevés mot pour mot."""
    positions = _positions_ia(memoire)
    if not positions:
        return [], 0
    par_bloc = {'b%d' % p['index']: p['texte'] for p in paras}
    ids = {x['id']: x for x in positions}
    gardes, ecartees, vus = [], 0, set(deja)
    for lot in _lots([p for p in paras if p['texte'].strip()]):
        if not continuer():
            raise Stop('conduite_arretee')
        reponse = m.json(SYSTEME_SEMANTIQUE, {'positions': positions, 'paragraphes': lot})
        for x in (reponse.get('rapprochements') or [])[:60]:
            if not isinstance(x, dict):
                ecartees += 1
                continue
            pid, bloc, relation = str(x.get('position') or ''), str(x.get('bloc') or ''), str(x.get('relation') or '')
            if pid not in ids or bloc not in par_bloc or relation not in RELATIONS or not cite(par_bloc[bloc], x.get('citation')):
                ecartees += 1
                continue
            if (pid, bloc) in vus:
                continue
            vus.add((pid, bloc))
            pos = ids[pid]
            grave = 'critique' if pos['nature'] == 'refus' and relation in ('reprend', 'contourne') else 'important'
            gardes.append({'id': 'S%d' % (len(gardes) + 1), 'code': 'rapprochement_semantique', 'gravite': grave, 'bloc': bloc,
                           'position': pid, 'sujet': pos['sujet'], 'relation': relation, 'titre': RELATIONS[relation],
                           'citation': _espaces(x['citation'])[:600], 'refuse': pos['formulation'][:400],
                           'explication': str(x.get('explication') or '').strip()[:600], 'source': 'ia_verifiee'})
    return gardes, ecartees


def _points_critiques(deterministes, semantiques):
    points = []
    for c in deterministes:
        if c.get('gravite') == 'critique':
            points.append({'id': 'D%d' % (len(points) + 1), 'bloc': c['bloc'], 'sujet': c.get('sujet', ''), 'clause': c.get('extrait', ''),
                           'position_refusee': c.get('refuse', ''), 'constat': c.get('titre', '')})
    for s in semantiques:
        if s['gravite'] == 'critique':
            points.append({'id': s['id'], 'bloc': s['bloc'], 'sujet': s['sujet'], 'clause': s['citation'], 'position_refusee': s['refuse'],
                           'constat': s['titre']})
    return points[:POINTS_MAX]


def contradictoire(m, points, texte_contrat):
    """Étape 3. Arguments adverses et faiblesses ; une référence absente du contrat est marquée « à relire »."""
    if not points:
        return {}, 0
    reponse = m.json(SYSTEME_CONTRADICTOIRE, {'points': points})
    refs_contrat = set(_refs(texte_contrat))
    ids, out, ecartees = {p['id'] for p in points}, {}, 0
    for x in (reponse.get('points') or [])[:POINTS_MAX * 2]:
        if not isinstance(x, dict) or str(x.get('id') or '') not in ids:
            ecartees += 1
            continue
        arguments = [str(a).strip()[:500] for a in (x.get('arguments_adverses') or []) if str(a).strip()][:5]
        faiblesses = [str(a).strip()[:500] for a in (x.get('faiblesses') or []) if str(a).strip()][:5]
        etrangeres = sorted({raw for t in arguments + faiblesses for k, raw in _refs(t).items() if k not in refs_contrat})
        out[str(x['id'])] = {'arguments_adverses': arguments, 'faiblesses': faiblesses,
                             'a_relire': ('Référence apportée par l’IA, absente du contrat et non vérifiée : %s.' % ', '.join(etrangeres)[:300]) if etrangeres else ''}
    return out, ecartees


def recommandation(m, points, contradictions, interdits, refus_par_point):
    """Étape 4. Décision motivée, rédaction alternative, message au confrère — contrôlés par le code (refus repris, limite exposée)."""
    if not points:
        return {}, 0, []
    from .negociation56122 import _profil, _voisin   # 5.6.123 (ORBE) : rapprochement lexical prudent, jamais un accord
    contexte = {'points': [dict(p, **{k: v for k, v in (contradictions.get(p['id']) or {}).items() if k != 'a_relire'}) for p in points]}
    reponse = m.json(SYSTEME_RECOMMANDATION, contexte, max_tokens=3000)
    interdits = set(interdits)
    ids, out, ecartees, reserves = {p['id'] for p in points}, {}, 0, []
    for x in (reponse.get('recommandations') or [])[:POINTS_MAX * 2]:
        if not isinstance(x, dict) or str(x.get('id') or '') not in ids or str(x.get('decision') or '') not in DECISIONS:
            ecartees += 1
            continue
        pid = str(x['id'])
        alternative = str(x.get('redaction_alternative') or '').strip()[:2000]
        msg = str(x.get('message_confrere') or '').strip()[:2500]
        notes = []
        refus = refus_par_point.get(pid, '')
        if alternative and refus and _voisin(_profil(refus), _profil(alternative)):
            alternative = ''
            notes.append('Rédaction alternative retirée : elle reprenait la formulation refusée.')
        if interdits & (montants(alternative) | montants(msg)):
            if interdits & montants(alternative):
                alternative = ''
            if interdits & montants(msg):
                msg = ''
            notes.append('Texte retiré : il exposait un montant d’une limite du mandat.')
            reserves.append('Une proposition de l’IA exposait une limite du mandat : retirée par le contrôle.')
        out[pid] = {'decision': x['decision'], 'decision_libelle': DECISIONS[x['decision']], 'motif': str(x.get('motif') or '').strip()[:1200],
                    'redaction_alternative': alternative, 'message_confrere': msg, 'notes': notes}
    return out, ecartees, reserves


def _interdits(desk, matter, memoire=None):
    """Montants qui ne doivent jamais sortir : limites notées dans la négociation (HV11) et limite fixée par le client (HV8)."""
    out = set()
    if memoire is None and matter:
        try:
            from .negociation56122 import positions
            memoire = positions(desk, matter, 'avocat')
        except Exception:   # noqa: BLE001
            memoire = []
    for x in memoire or []:
        if x.get('nature') == 'limite':
            out |= montants(x.get('texte'))
    try:
        from .strategie56122 import montants_limite
        out |= set(montants_limite(desk, matter))
    except Exception:   # noqa: BLE001
        pass
    return out


# ---------------------------------------------------------------------------------------------------- parcours « nouvelle pièce »
def controler_propositions(propositions, passages, piece, interdits, decides, refus=None):
    """Contrôle par le code. Rend (gardées, à corriger [(proposition, défauts)], écartées, notes)."""
    par_id = {p['id']: p for p in passages}
    texte_piece = '\n'.join(piece)
    refs_piece = set(_refs(texte_piece))
    sources = montants(texte_piece)
    gardees, a_corriger, ecartees = [], [], 0
    for x in propositions:
        if not isinstance(x, dict):
            ecartees += 1
            continue
        pid, texte = str(x.get('passage') or ''), str(x.get('texte') or '').strip()[:4000]
        passage = par_id.get(pid)
        if passage is None or pid in decides or not texte or texte == passage['extrait'] or str(x.get('appui') or '') not in APPUIS:
            ecartees += 1
            continue
        notes, defauts = [], []
        appui = x['appui']
        citation = _espaces(x.get('citation_piece'))
        if appui == 'fait_etabli' and not cite(texte_piece, citation):
            appui = 'hypothese'
            notes.append('Appui non retrouvé mot pour mot dans la pièce : présenté comme une hypothèse.')
        if not cite(texte_piece, citation):
            citation = ''
        nouveaux = montants(texte) - sources - montants(passage['extrait'])
        if nouveaux:
            defauts.append('montant absent de la pièce et du passage')
        if (montants(texte) & interdits) - sources - montants(passage['extrait']):   # un montant de la pièce reste un fait, pas une limite exposée
            defauts.append('montant d’une limite du mandat')
        etrangeres = sorted({raw for k, raw in _refs(texte).items() if k not in refs_piece and k not in _refs(passage['extrait'])})
        if etrangeres:
            notes.append('Référence apportée par l’IA, absente de la pièce et du passage, non vérifiée : %s.' % ', '.join(etrangeres)[:300])
        if refus and refus(passage['extrait'], texte):     # 5.6.135 (LOI-4) : pas de règle nouvelle que personne n'a lue
            defauts.append('règle de droit sans texte de loi lu')
        prop = {'passage': pid, 'texte': texte, 'motif': str(x.get('motif') or '').strip()[:1200], 'appui': appui, 'appui_libelle': APPUIS[appui],
                'citation_piece': citation, 'notes': notes, 'document': passage.get('nom', ''), 'extrait': passage['extrait']}
        if defauts:
            a_corriger.append((prop, defauts))
        else:
            gardees.append(prop)
    return gardees, a_corriger, ecartees


def lancer_reprise(desk, acteur, rid, lancer_file=True):
    """Crée le travail du parcours « nouvelle pièce » pour une reprise HV2 ouverte et le confie à la file."""
    from . import reprise56122 as RP
    owner, role = acteur
    if role not in ROLES:
        raise Stop('role_insuffisant')
    r = RP._acces(desk, acteur, rid)
    if r['etat'] in ('traitee', 'ecartee'):
        raise Stop('conduite_reprise_close')
    schema(desk)
    cle = 'reprise:' + r['id']
    if desk.db.execute("SELECT 1 FROM hn_travaux WHERE path=? AND etat IN ('en_file','en_cours')", (cle,)).fetchone():
        raise Stop('conduite_en_cours')
    tid, nom = uuid.uuid4().hex, moteur_choisi(desk)
    desk.db.execute('INSERT INTO hn_travaux(id,parcours,matter,path,reference,source_sha,owner,role,moteur,etat,cree,maj) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                    (tid, 'nouvelle_piece', r['dossier'] or '', cle, r['id'], _sha((r['effet'] or '').encode() + str(r['sha256'] or '').encode()),
                     str(owner), role, nom, 'en_file', _now(), _now()))
    desk.db.commit()
    if lancer_file:
        desk.enqueue(JOB, {'travail': tid})
    desk.audit('conduite56122_lancee', {'matter': r['dossier'], 'parcours': 'nouvelle_piece', 'moteur': nom})
    return {'id': tid, 'message': 'Préparation confiée à l’IA (%s) : chaque proposition sera vérifiée par le code.' % MOTEURS[nom].split(' —')[0]}


def executer_reprise(desk, r, model=None, client=None, fabrique=None):
    from . import pause5629, reprise56122 as RP, strategie56122 as ST
    gen = r['generation']
    etapes, mesures, debut = json.loads(r['etapes'] or '{}'), json.loads(r['mesures'] or '{}'), time.monotonic()

    def continuer():
        cur = desk.db.execute('SELECT etat, generation FROM hn_travaux WHERE id=?', (r['id'],)).fetchone()
        return bool(cur) and cur['etat'] == 'en_cours' and cur['generation'] == gen

    def terminer(nom, valeur):
        etapes[nom] = {'etat': 'faite', 'fin': _now(), 'valeur': valeur}
        if not _maj(desk, r['id'], gen, etapes=etapes):
            raise Stop('conduite_arretee')

    m = None
    try:
        pause5629.checkpoint(desk)
        rp = RP._acces(desk, (r['owner'], r['role']), r['reference'])
        if rp['etat'] in ('traitee', 'ecartee'):
            raise Stop('conduite_reprise_close')
        # 1. examiner : la pièce doit être lisible
        piece = RP._segments(desk, rp['version_id'])
        if 'examiner' not in etapes:
            if not ''.join(piece).strip():
                raise Stop('conduite_piece_illisible')
            terminer('examiner', {'segments': len(piece)})
        # 2. incidence : passages touchés (mesure HV2, relancée si elle n'a pas encore eu lieu)
        if 'incidence' not in etapes:
            if not json.loads(rp['effet'] or '{}').get('passages'):
                RP.mesurer(desk, rp['id'], client)
                rp = RP._reprise(desk, rp['id'])
            terminer('incidence', {'passages': len(json.loads(rp['effet'] or '{}').get('passages') or []),
                                   'empreinte': _sha((rp['effet'] or '').encode() + str(rp['sha256'] or '').encode())})
        effet = json.loads(rp['effet'] or '{}')
        decides = set(RP._decisions(desk, rp['id']))
        passages = [p for p in effet.get('passages') or [] if p['id'] not in decides][:40]
        interdits = _interdits(desk, rp['dossier'])
        # 3. préparer
        m = moteur(desk, rp['dossier'], r['id'], r['moteur'], model, fabrique)
        if 'preparer' not in etapes:
            cadre = ST.cadre(desk, rp['dossier'], 'assistant') if rp['dossier'] else {}
            contexte = {'piece': {'numero': rp['numero'], 'titre': rp['titre'], 'segments': [s_[:2000] for s_ in piece][:80]},
                        'passages': [{'id': p['id'], 'document': p.get('nom', ''), 'texte': p['extrait'][:2000], 'raison': p.get('raison', ''),
                                      'detail': p.get('detail', '')} for p in passages],
                        'objectif': cadre.get('objectif', ''), 'consignes': cadre.get('instruction', '')}
            reponse = m.json(SYSTEME_REPRISE, contexte, max_tokens=4000) if passages else {'propositions': [], 'questions': []}
            terminer('preparer', {'reponse': reponse})
        reponse = etapes['preparer']['valeur']['reponse']
        # 4. contrôler (code), puis une seule correction ciblée
        if 'controler' not in etapes:
            if not continuer():
                raise Stop('conduite_arretee')
            from .fiabilite135 import proposition as _proposition135
            refus135 = lambda ancien, neuf: _proposition135(desk, ancien, neuf)   # noqa: E731
            gardees, a_corriger, ecartees = controler_propositions(reponse.get('propositions') or [], passages, piece, interdits, decides, refus135)
            retirees, corrigees = [], 0
            if a_corriger:
                pause5629.checkpoint(desk)
                correction = m.json(SYSTEME_CORRECTION, {'propositions': [dict(p, defauts=d) for p, d in a_corriger],
                                                          'piece': [s_[:2000] for s_ in piece][:80]}, max_tokens=3000)
                g2, encore, e2 = controler_propositions(correction.get('propositions') or [], passages, piece, interdits, decides, refus135)
                corrigees = len(g2)
                gardees += [dict(p, notes=p['notes'] + ['Corrigée après contrôle.']) for p in g2]
                retirees = [d for _p, d in encore] + [d for p, d in a_corriger if p['passage'] not in {x['passage'] for x in g2}]
                ecartees += e2
            par_passage = {}
            for g in gardees:
                par_passage.setdefault(g['passage'], g)
            questions = [{'passage': str(q.get('passage') or ''), 'question': str(q.get('question') or '').strip()[:600]}
                         for q in (reponse.get('questions') or []) if isinstance(q, dict) and str(q.get('question') or '').strip()
                         and str(q.get('passage') or '') in {p['id'] for p in passages}][:20]
            reserves = ['Proposition retirée après contrôle (%s).' % ', '.join(sorted(set(d))) for d in retirees]
            terminer('controler', {'propositions': list(par_passage.values()), 'questions': questions, 'reserves': reserves,
                                   'ecartees': ecartees, 'corrigees': corrigees})
        ctl = etapes['controler']['valeur']
        # 5. restituer : livraison contrôlée (la reprise et la pièce n'ont pas changé depuis la lecture)
        rp2 = RP._reprise(desk, rp['id'])
        livre = _sha((rp2['effet'] or '').encode() + str(rp2['sha256'] or '').encode()) == etapes['incidence']['valeur']['empreinte']
        decides2 = set(RP._decisions(desk, rp['id']))
        propositions = [p for p in ctl['propositions'] if p['passage'] not in decides2]   # un passage tranché entre-temps n'est jamais repris
        terminer('restituer', {'propositions': len(propositions)})
        resultat = {'propositions': propositions, 'questions': ctl['questions'], 'reserves': ctl['reserves'],
                    'limites': ['Chaque proposition a été relue par le code (appui recopié de la pièce, montants, références, limite du mandat) ; '
                                'elle reste une proposition à relire.',
                                'Les passages que vous avez déjà tranchés ne sont jamais repris.',
                                'Les limites du mandat ne sont jamais transmises au moteur.']}
        mesures.update(moteur=r['moteur'], duree_s=round(time.monotonic() - debut + float(mesures.get('duree_s') or 0), 1),
                       appels=int(mesures.get('appels') or 0) + m.appels, ecartees=int(ctl.get('ecartees') or 0),
                       corrigees=int(ctl.get('corrigees') or 0), propositions=len(propositions), semantiques=len(propositions))
        etat = 'pret' if livre else 'a_revoir'
        if not _maj(desk, r['id'], gen, etat=etat, resultat=resultat, mesures=mesures, erreur=''):
            raise Stop('conduite_arretee')
    except Exception as ex:   # noqa: BLE001 — même règle que la négociation : rien n'est publié, l'état le dit
        code = str(ex).split(':')[0] if isinstance(ex, Stop) else 'erreur'
        etat = 'arrete' if code == 'conduite_arretee' else 'echec'
        if m is not None:
            mesures['appels'] = int(mesures.get('appels') or 0) + m.appels
        if etat == 'echec':
            _maj(desk, r['id'], gen, etat='echec', erreur=(message(code) or code)[:400], mesures=mesures)
    finally:
        if m is not None:
            m.fermer()
    desk.audit('conduite56122_executee', {'travail': r['id'], 'etat': etat, 'moteur': r['moteur'], 'parcours': 'nouvelle_piece'})
    return {'etat': etat}


# ---------------------------------------------------------------------------------------------------- travail de fond
def _travail(desk, tid):
    schema(desk)
    r = desk.db.execute('SELECT * FROM hn_travaux WHERE id=?', (str(tid or ''),)).fetchone()
    if not r:
        raise Stop('conduite_introuvable')
    return r


def _maj(desk, tid, generation=None, **champs):
    """Écriture conditionnée à la génération : un travail arrêté ou relancé entre-temps n'est jamais écrasé par un résultat tardif."""
    cols = ', '.join('%s=?' % k for k in champs) + ', maj=?'
    vals = [json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v for v in champs.values()] + [_now(), tid]
    sql = 'UPDATE hn_travaux SET %s WHERE id=?' % cols
    if generation is not None:
        sql += ' AND generation=?'
        vals.append(generation)
    cur = desk.db.execute(sql, vals)
    desk.db.commit()
    return cur.rowcount == 1


def lancer(desk, acteur, path, reference='', lancer_file=True, client=None):
    """Crée le travail du parcours « négociation » pour un document Word du dossier et le confie à la file."""
    from .vue_scindee56122 import _verifier_acces
    owner, role = acteur
    if role not in ROLES:
        raise Stop('role_insuffisant')
    path, matter = _verifier_acces(desk, owner, role, path)
    if reference:
        rpath, rmatter = _verifier_acces(desk, owner, role, reference)
        if rmatter != matter:
            raise Stop('introuvable')
        reference = rpath
    schema(desk)
    if desk.db.execute("SELECT 1 FROM hn_travaux WHERE path=? AND etat IN ('en_file','en_cours')", (path,)).fetchone():
        raise Stop('conduite_en_cours')
    c = _client(desk, client)
    sha = _sha(c.download(c.stat(path)))
    tid = uuid.uuid4().hex
    nom = moteur_choisi(desk)
    desk.db.execute('INSERT INTO hn_travaux(id,parcours,matter,path,reference,source_sha,owner,role,moteur,etat,cree,maj) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                    (tid, 'negociation', matter or '', path, reference or '', sha, str(owner), role, nom, 'en_file', _now(), _now()))
    desk.db.commit()
    if lancer_file:
        desk.enqueue(JOB, {'travail': tid})
    desk.audit('conduite56122_lancee', {'matter': matter, 'parcours': 'negociation', 'moteur': nom})
    return {'id': tid, 'message': 'Contrôle approfondi confié à l’IA (%s) : quatre étapes, chacune vérifiée par le code.' % MOTEURS[nom].split(' —')[0]}


def _client(desk, client=None):
    if client is not None:
        return client
    from .office440 import dav_client
    return dav_client(desk)


def executer(desk, args, model=None, client=None, fabrique=None):
    """Travail de fond ``conduite56122`` : étapes 1 à 4 ; reprise à la première étape non terminée ; arrêt et publication conditionnés."""
    from . import docx_suivi56122 as D, negociation56122 as N, pause5629
    r = _travail(desk, (args or {}).get('travail'))
    if r['etat'] not in ('en_file', 'en_cours'):
        return {'etat': r['etat']}
    gen = r['generation']
    if not _maj(desk, r['id'], gen, etat='en_cours'):
        return {'etat': 'arrete'}
    if r['parcours'] == 'nouvelle_piece':
        return executer_reprise(desk, _travail(desk, r['id']), model, client, fabrique)
    etapes = json.loads(r['etapes'] or '{}')
    mesures = json.loads(r['mesures'] or '{}')
    debut = time.monotonic()

    def continuer():
        cur = desk.db.execute('SELECT etat, generation FROM hn_travaux WHERE id=?', (r['id'],)).fetchone()
        return bool(cur) and cur['etat'] == 'en_cours' and cur['generation'] == gen

    def terminer(nom, valeur):
        etapes[nom] = {'etat': 'faite', 'fin': _now(), 'valeur': valeur}
        if not _maj(desk, r['id'], gen, etapes=etapes):
            raise Stop('conduite_arretee')

    m = None
    try:
        pause5629.checkpoint(desk)
        acteur = (r['owner'], r['role'])
        c = _client(desk, client)
        raw = c.download(c.stat(r['path']))
        paras = [p for p in D.paragraphes(D.lire(raw)[1]) if p['texte'].strip()]
        texte_contrat = '\n'.join(p['texte'] for p in paras)
        memoire = N.positions(desk, r['matter'], 'avocat') if r['matter'] else []
        # 1. contrôle déterministe
        if 'deterministe' not in etapes:
            out = N.examiner(desk, acteur, r['path'], r['reference'], client=c)
            terminer('deterministe', {'constats': out['constats'], 'resume': out['resume'], 'limites': out['limites'], 'reference': out.get('reference', '')})
        det = etapes['deterministe']['valeur']
        m = moteur(desk, r['matter'], r['id'], r['moteur'], model, fabrique)
        # 2. contrôle sémantique
        if 'semantique' not in etapes:
            pause5629.checkpoint(desk)
            deja = {(c_['position'], c_['bloc']) for c_ in det['constats'] if c_.get('code') == 'refus_reapparu'}
            sem, ecartees = semantique(m, paras, memoire, deja, continuer)
            terminer('semantique', {'points': sem, 'ecartees': ecartees})
        sem = etapes['semantique']['valeur']
        points = _points_critiques(det['constats'], sem['points'])
        refus_par_point = {p['id']: p['position_refusee'] for p in points}
        # 3. contrôle contradictoire
        if 'contradictoire' not in etapes:
            if not continuer():
                raise Stop('conduite_arretee')
            pause5629.checkpoint(desk)
            contra, ecartees = contradictoire(m, points, texte_contrat)
            terminer('contradictoire', {'points': contra, 'ecartees': ecartees})
        contra = etapes['contradictoire']['valeur']
        # 4. recommandation stratégique
        if 'recommandation' not in etapes:
            if not continuer():
                raise Stop('conduite_arretee')
            pause5629.checkpoint(desk)
            reco, ecartees, reserves = recommandation(m, points, contra['points'], _interdits(desk, r['matter'], memoire), refus_par_point)
            terminer('recommandation', {'points': reco, 'ecartees': ecartees, 'reserves': reserves})
        reco = etapes['recommandation']['valeur']
        # livraison contrôlée : le document doit être celui qui a été lu
        livre = _sha(c.download(c.stat(r['path']))) == r['source_sha']
        resultat = {
            'deterministe': det, 'semantique': sem['points'], 'points': [dict(p, **(contra['points'].get(p['id']) or {}),
                                                                             recommandation=reco['points'].get(p['id'])) for p in points],
            'reserves': list(reco['reserves']) + ([] if livre else ['Le document a changé depuis sa lecture : relancez le contrôle.']),
            'limites': ['Chaque affirmation de l’IA a été relue par le code (citation recopiée à l’identique, position existante) ; une '
                        'affirmation non vérifiable est écartée, pas corrigée.',
                        'L’IA peut manquer une reformulation : relisez le contrat. Les arguments et recommandations sont des propositions.',
                        'Les limites du mandat ne sont jamais transmises au moteur ; elles servent seulement au contrôle.'],
        }
        mesures.update(moteur=r['moteur'], duree_s=round(time.monotonic() - debut + float(mesures.get('duree_s') or 0), 1),
                       appels=int(mesures.get('appels') or 0) + m.appels,
                       ecartees=sum(int(etapes[k]['valeur'].get('ecartees') or 0) for k in ('semantique', 'contradictoire', 'recommandation')),
                       semantiques=len(sem['points']), critiques=len(points),
                       deterministes=sum(1 for x in det['constats'] if x.get('gravite') == 'critique'))
        if not _maj(desk, r['id'], gen, etat='pret' if livre else 'a_revoir', resultat=resultat, mesures=mesures, erreur=''):
            raise Stop('conduite_arretee')
        etat = 'pret' if livre else 'a_revoir'
    except Exception as ex:   # noqa: BLE001 — arrêt, pause, moteur refusé ou absent, réponse illisible : rien n'est publié, l'état le dit
        code = str(ex).split(':')[0] if isinstance(ex, Stop) else 'erreur'
        etat = 'arrete' if code == 'conduite_arretee' else 'echec'
        if m is not None:
            mesures['appels'] = int(mesures.get('appels') or 0) + m.appels
        if etat == 'echec':
            _maj(desk, r['id'], gen, etat='echec', erreur=(message(code) or code)[:400], mesures=mesures)
    finally:
        if m is not None:
            m.fermer()
    desk.audit('conduite56122_executee', {'travail': r['id'], 'etat': etat, 'moteur': r['moteur']})
    return {'etat': etat}


def arreter(desk, acteur, tid):
    owner, role = acteur
    r = _travail(desk, tid)
    if r['owner'] != owner and role != 'administrateur':
        raise Stop('conduite_introuvable')
    if r['etat'] in ('en_file', 'en_cours'):
        desk.db.execute("UPDATE hn_travaux SET etat='arrete', generation=generation+1, maj=? WHERE id=?", (_now(), r['id']))
        desk.db.commit()
    return {'message': 'Travail arrêté : aucun résultat ne sera publié.'}


def vue(desk, acteur, tid=None, path=None):
    owner, role = acteur
    schema(desk)
    if tid:
        r = _travail(desk, tid)
    else:
        r = desk.db.execute('SELECT * FROM hn_travaux WHERE path=? AND (owner=? OR ?=?) ORDER BY cree DESC LIMIT 1',
                            (str(path or ''), owner, role, 'administrateur')).fetchone()
        if not r:
            return {'travail': None}
    if r['owner'] != owner and role != 'administrateur':
        raise Stop('conduite_introuvable')
    etapes = json.loads(r['etapes'] or '{}')
    return {'travail': {'id': r['id'], 'etat': r['etat'], 'moteur': r['moteur'], 'moteur_libelle': MOTEURS.get(r['moteur'], r['moteur']),
                        'parcours': r['parcours'],
                        'etapes': [{'cle': k, 'libelle': lib, 'faite': k in etapes} for k, lib in (ETAPES_REPRISE if r['parcours'] == 'nouvelle_piece' else ETAPES)],
                        'resultat': json.loads(r['resultat'] or '{}') if r['etat'] in ('pret', 'a_revoir') else None,
                        'mesures': json.loads(r['mesures'] or '{}'), 'erreur': r['erreur'], 'cree': r['cree']}}


def comparaison(desk):
    """Mesures par moteur (travaux terminés) : base de la comparaison interne / Harness sur les mêmes documents."""
    schema(desk)
    out = {}
    for r in desk.db.execute("SELECT moteur, mesures FROM hn_travaux WHERE etat IN ('pret','a_revoir')"):
        m = json.loads(r['mesures'] or '{}')
        o = out.setdefault(r['moteur'], {'travaux': 0, 'duree_s': 0.0, 'appels': 0, 'ecartees': 0, 'semantiques': 0})
        o['travaux'] += 1
        for k in ('duree_s', 'appels', 'ecartees', 'semantiques'):
            o[k] += float(m.get(k) or 0) if k == 'duree_s' else int(m.get(k) or 0)
    return out


def regler_moteur(desk, acteur, nom):
    if acteur[1] != 'administrateur':
        raise Stop('conduite_moteur_reserve')
    if nom not in MOTEURS:
        raise Stop('conduite_moteur_inconnu')
    desk.setting(REGLAGE, nom)
    desk.audit('conduite56122_moteur', {'moteur': nom})
    return {'message': 'Moteur de conduite : %s.' % MOTEURS[nom]}


def disponibilite_harness(desk):
    """Ce qui manque pour essayer Harness (rien n'est installé ni lancé ici)."""
    from importlib.util import find_spec
    from . import moteur56118 as M
    manque = []
    if find_spec('deepseek_harness') is None:
        manque.append('Le SDK officiel « deepseek-harness-sdk » n’est pas installé sur ce poste.')
    cfg = M.fournisseur(desk.c)
    if not cfg or not M.est_local(cfg):
        manque.append('Le moteur local du cabinet (Unsloth ou llama-server sur ce poste) n’est pas réglé.')
    return manque


def reglage_html(desk, prefix, role):
    """Carte « Moteur de conduite des travaux » (Paramètres › IA) : choix (administrateur), état de Harness, mesures par moteur."""
    from html import escape as e
    actuel = moteur_choisi(desk)
    manque = disponibilite_harness(desk)
    mesures = comparaison(desk)
    lignes = ''.join('<tr><th scope="row">%s</th><td>%d</td><td>%.0f s</td><td>%d</td><td>%d</td><td>%d</td></tr>' % (
        e(MOTEURS.get(k, k).split(' —')[0]), v['travaux'], v['duree_s'] / max(v['travaux'], 1), v['appels'], v['semantiques'], v['ecartees'])
        for k, v in sorted(mesures.items()))
    tableau = ('<table class="v122-table"><thead><tr><th>Moteur</th><th>Travaux</th><th>Durée moyenne</th><th>Appels au modèle</th>'
               '<th>Rapprochements vérifiés</th><th>Affirmations écartées</th></tr></thead><tbody>%s</tbody></table>' % lignes) if lignes else \
        '<p class="ax-muted">Aucun travail terminé : les mesures s’afficheront ici pour comparer les moteurs sur les mêmes documents.</p>'
    etat_h = ('<p class="ax-muted">Harness indisponible :</p><ul class="ax-muted">%s</ul>' % ''.join('<li>%s</li>' % e(x) for x in manque)) if manque else \
        '<p class="ax-muted">Harness disponible (préversion) avec le moteur local du cabinet.</p>'
    choix = ''
    if role == 'administrateur':
        choix = ('<form class="m5-form" data-api="%s" data-reload><fieldset><legend>Moteur</legend>%s</fieldset>'
                 '<button class="ax-btn" type="submit">Enregistrer</button></form>') % (
            e(PREFIXE + 'moteur', quote=True),
            ''.join('<label class="ec120-case"><input type="radio" name="moteur" value="%s"%s> %s</label>' % (k, ' checked' if k == actuel else '', e(v))
                    for k, v in MOTEURS.items()))
    return ('<section class="ax-card" id="conduite56122"><h2>Moteur de conduite des travaux</h2>'
            '<p>AxiorHub conduit chaque travail approfondi étape par étape et vérifie lui-même ce que l’IA affirme ; le moteur exécute. '
            'Moteur actuel : <strong>%s</strong>.</p><p class="ax-muted">Harness (DeepSeek) est en préversion : utilisé seulement avec le '
            'moteur local du cabinet, dans un espace vide, sans outil ni envoi de journal ; un appel d’outil interrompt le travail.</p>%s%s'
            '<h3>Comparaison des moteurs</h3>%s</section>') % (e(MOTEURS[actuel]), etat_h, choix, tableau)


# ---------------------------------------------------------------------------------------------------- API
def allowed(role, method, api_):
    route = str(api_ or '').split('?', 1)[0]
    route = route[len(PREFIXE):] if route.startswith(PREFIXE) else ''
    return method == 'POST' and role in ROLES and route in ROUTES_POST


def api(env, desk, auth, prefix, name, args, method, client=None):
    from .web567 import actor
    from .erreurs5634 import explain

    def out(valeur, status='200 OK'):
        return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(valeur, ensure_ascii=False, default=str),
                'headers': [('Cache-Control', 'private, no-store')]}
    try:
        owner, role = actor(env)
        route = str(name or '')[len(PREFIXE):].split('?', 1)[0] if str(name or '').startswith(PREFIXE) else ''
        if not allowed(role, method, PREFIXE + route):
            raise Stop('role_insuffisant' if route in ROUTES_POST else 'route_inconnue')
        from .web440 import check_post
        data = check_post(env, auth)
        acteur = (owner, role)
        if route == 'lancer':
            if data.get('reprise'):
                return out(lancer_reprise(desk, acteur, str(data['reprise'])))
            return out(lancer(desk, acteur, str(data.get('path') or ''), str(data.get('reference') or ''), client=client))
        if route == 'etat':
            cle = ('reprise:' + str(data['reprise'])) if data.get('reprise') else str(data.get('path') or '')
            v = vue(desk, acteur, str(data.get('id') or '') or None, cle)
            v['moteur'] = moteur_choisi(desk)
            return out(v)
        if route == 'arreter':
            return out(arreter(desk, acteur, str(data.get('id') or '')))
        return out(regler_moteur(desk, acteur, str(data.get('moteur') or '')))
    except Stop as ex:
        code = str(ex).split(':')[0]
        return out({'error': code, 'message': message(code) or explain(code)},
                   STATUTS.get(code) or {'role_insuffisant': '403 Forbidden', 'introuvable': '404 Not Found', 'route_inconnue': '404 Not Found',
                                         'origine_ou_csrf_refuse': '403 Forbidden'}.get(code, '422 Unprocessable Entity'))
