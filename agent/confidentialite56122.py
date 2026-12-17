"""5.6.122 (lot IE) : IA externe — secret professionnel, pertinence juridique et conservation locale.

**Principe (demande de l'avocat, 2026-12-14)** : préserver l'intégralité des informations nécessaires au raisonnement juridique,
sélectionner une infrastructure de traitement compatible avec leur niveau de confidentialité, empêcher leur divulgation aux destinataires non
autorisés ; aucune protection ne dégrade SILENCIEUSEMENT la pertinence de l'analyse. Les identités restent pseudonymisées (``pseudo540``) ;
qualités, relations, chronologie, dates, montants, prétentions, objectifs et stratégie restent dans la demande : c'est le choix du moteur qui
protège, jamais leur suppression.

- **Niveau de la demande** (``niveau_demande``), calculé LOCALEMENT sur le texte prêt à partir (aucune détection confiée à une IA distante) :
  1 recherche générale, 2 rédaction générique, 3 analyse d'un dossier pseudonymisé (identités remplacées ou dossier en contexte), 4 analyse
  stratégique confidentielle (plafond ou concession du client, « l'adversaire ignore », faiblesses, consignes « ne jamais révéler »),
  5 informations hautement sensibles d'un dossier (santé, pénal, enregistrement d'entretien, secret industriel). Les indices rares (« le
  seul … de la commune ») sont signalés et portent la demande au niveau 3 au moins.
- **Niveau du fournisseur** (``plafond``), d'après sa fiche de validation (``CONTROLES``, Paramètres › Intelligence artificielle ›
  « Confidentialité et secret professionnel ») : moteur local 5 ; abonnement personnel (ChatGPT relié) 2 ; fournisseur sans fiche complète :
  3 s'il a été autorisé par l'administrateur à recevoir des données de clients, 2 sinon ; fiche complète : 3 ; fiche complète avec
  conservation zéro, traitement dans l'Union européenne et interdiction de bascule : 4 (OpenRouter, intermédiaire : 3 au plus). Un
  fournisseur externe n'atteint jamais 5. Ce qui n'est pas vérifiable automatiquement est affiché « non vérifié ».
- **Garde** (``garde``), au point unique d'envoi externe (``model.Model._feuille``, après la pseudonymisation, avant le relevé et le
  réseau) : niveau de la demande > niveau du fournisseur → rien ne part (``confidentialite_niveau_insuffisant``), avec l'avertissement et
  les quatre choix. Comme la garde porte sur ce qui part réellement, une pièce ajoutée, une reprise, un secours ou une bascule de
  fournisseur sont contrôlés à leur tour : aucune bascule ne contourne le niveau.
- **Relevé** (``releve56121``) : copie du texte transmis désactivée par défaut ; si l'administrateur l'active, il fixe une durée en jours,
  et ce réglage vaut accord d'effacement du texte à l'échéance (la ligne du relevé, ses nombres et son empreinte restent).
"""
from html import escape as e
import json
from pathlib import Path
import re
import sqlite3

from .common import Stop

REGLAGE = 'confidentialite56122'
EXPORT = (('gouvernance', 'derogations_confidentialite', 'confidentialite56122_derogations', 'desk.sqlite3', None),)   # qui, quel fournisseur, jusqu'à quand
EXPORT_EXCLUES = (('confidentialite56122_refus', 'Refus techniques avant un envoi externe (fournisseur, niveaux, libellés des motifs) : aucun contenu, '
                   'utilisés seulement pour proposer la dérogation.'),)
NIVEAUX = {1: 'Recherche juridique générale', 2: 'Rédaction juridique générique', 3: 'Analyse d’un dossier pseudonymisé',
           4: 'Analyse stratégique confidentielle', 5: 'Informations hautement sensibles'}
TRAITEMENTS = {1: 'Toute IA autorisée', 2: 'Toute IA autorisée', 3: 'IA professionnelle qualifiée',
               4: 'Infrastructure suffisamment protégée après qualification spécifique', 5: 'IA locale ou infrastructure privée maîtrisée'}
CONTROLES = (('entrainement', 'Entraînement des modèles désactivé'), ('conditions', 'Conditions contractuelles vérifiées'),
             ('dpa', 'Accord de traitement des données vérifié lorsque nécessaire'), ('localisation', 'Traitement et stockage dans l’Union européenne vérifiés'),
             ('conservation', 'Durée de conservation vérifiée'), ('zdr', 'Conservation zéro confirmée'),
             ('pseudonymisation', 'Pseudonymisation obligatoire activée'), ('automatiques', 'Autorisation distincte des traitements automatiques'),
             ('bascule', 'Interdiction de basculer silencieusement vers un autre fournisseur'))
SOCLE = ('entrainement', 'conditions', 'dpa', 'conservation', 'pseudonymisation')
RENFORCE = ('zdr', 'localisation', 'bascule')
PERTINENCE = (('qualifications', 'Préserver les qualifications juridiques'), ('relations', 'Préserver les relations entre les parties'),
              ('chronologie', 'Préserver la chronologie'), ('dates', 'Préserver les dates nécessaires au calcul des délais'),
              ('montants', 'Préserver les montants nécessaires aux calculs'), ('pretentions', 'Préserver les prétentions et moyens des parties'),
              ('objectifs', 'Préserver les objectifs et instructions de l’avocat'),
              ('communicables', 'Distinguer les informations internes des informations communicables à l’adversaire'),
              ('moteur', 'Sélectionner un moteur compatible avec la confidentialité requise'),
              ('signaler', 'Signaler toute suppression susceptible d’altérer le raisonnement'))
ENCADRE = (
    'L’utilisation d’une intelligence artificielle externe peut entraîner la transmission et la conservation temporaire de données auprès '
    'd’un prestataire tiers, y compris en dehors de l’Espace économique européen.',
    'AxiorHub Pilote applique des mécanismes de pseudonymisation avant transmission. Ces mécanismes ne garantissent pas la suppression de '
    'toutes les informations permettant une identification indirecte ni celle des informations couvertes par le secret professionnel.',
    'Il appartient à l’avocat de vérifier les conditions contractuelles du prestataire, la localisation des traitements, les durées de '
    'conservation, l’absence de réutilisation des données à des fins d’entraînement et la compatibilité du traitement envisagé avec ses '
    'obligations professionnelles.',
    'Les informations confidentielles ou stratégiques qui ne peuvent être suffisamment protégées doivent demeurer dans l’environnement '
    'maîtrisé du cabinet.')
RECOMMANDATION = (
    'Pour un cabinet français sans ordinateur assez puissant pour une IA locale : Mistral API (hébergement dans l’Union européenne par '
    'défaut), entraînement refusé au niveau de l’organisation, conservation zéro (ZDR) demandée au support au titre du secret professionnel '
    'de l’avocat et vérifiée dans les paramètres d’administration ; modèles « Labs » et « Preview » exclus. OpenAI et Anthropic restent '
    'possibles, au niveau que leurs garanties effectivement obtenues permettent.')
AVERTISSEMENT = (
    'Certaines informations confidentielles sont indispensables à l’analyse juridique demandée. Leur suppression risquerait de compromettre '
    'la pertinence de la réponse. Le fournisseur actuellement sélectionné ne présente pas les garanties configurées pour ce niveau de '
    'confidentialité. Rien n’a été transmis.')
CHOIX = ('Utiliser une IA locale', 'Utiliser un fournisseur professionnel autorisé (Paramètres › Intelligence artificielle)',
         'Consulter et modifier les informations à transmettre', 'Poursuivre avec une analyse juridique générale (demande sans le dossier)')

_P = r"(?:mon|notre|ma|nos|la|le|sa|son)\s+client(?:e)?"
STRATEGIQUES = (
    (r"\baccept\w*\s+de\s+(?:verser|payer|transiger|c[ée]der|r[ée]gler|ramener|descendre|monter)\b[^.\n]{0,80}?(?:au\s+maximum|au\s+plus|jusqu.?(?:à|a)|maximum)",
     'Montant maximal accepté par le client'),
    (r"\b(?:plafond|enveloppe|limite)\s+(?:de\s+(?:la\s+)?(?:transaction|n[ée]gociation|r[eè]glement)|autoris[ée]e?|du\s+client|de\s+mon\s+client)", 'Plafond de transaction'),
    (r"\b(?:transiger|r[ée]gler|payer|verser)\s+jusqu.?(?:à|a)\s+\d", 'Montant maximal accepté par le client'),
    (r"\bne\s+(?:jamais|pas)\s+(?:r[ée]v[ée]ler|divulguer|communiquer|indiquer|mentionner)\b", 'Consigne de confidentialité'),
    (r"\b(?:l.adversaire|la\s+partie\s+adverse|l.autre\s+partie|le\s+d[ée]fendeur|le\s+demandeur)\s+(?:ignore|ne\s+sait\s+pas|n.a\s+pas\s+connaissance)", 'Information ignorée de l’adversaire'),
    (r"\b(?:points?\s+faibles?|faiblesses?)\s+(?:du\s+dossier|de\s+(?:notre|mon)\s+(?:dossier|client|position))", 'Faiblesses du dossier'),
    (r"\bdifficult[ée]s\s+(?:de\s+tr[ée]sorerie|financi[eè]res)", 'Situation financière confidentielle du client'),
    (r"\bpourrai(?:t|ent)\s+(?:[ée]tablir|engager|retenir|reconna[iî]tre)\s+(?:sa|leur|notre|la)\s+responsabilit[ée]", 'Risque de responsabilité du client'),
    (r"\b(?:position|marge|solution)\s+de\s+(?:repli|n[ée]gociation)\b|\bprix\s+plancher\b|\bconcessions?\s+(?:possibles?|acceptables?|envisageables?)",
     'Marge de négociation ou concession'),
    (r"\b(?:strictement\s+)?confidentiel(?:le)?\s*(?:,|:)?\s*(?:interne|[àa]\s+ne\s+pas)", 'Mention « confidentiel »'),
)
SENSIBLES = (
    (r"\b(?:dossier|certificat|rapport|compte[- ]rendu)\s+m[ée]dica|\bdiagnostic\b|\bpathologie|\bs[ée]ropositi|\bVIH\b|\bpsychiatri|\bgrossesse\b|\bIVG\b|\bth[ée]rapie\b",
     'Données de santé'),
    (r"\bgarde\s+[àa]\s+vue\b|\bmise?\s+en\s+examen\b|\bcasier\s+judiciaire\b|\bcondamnation\s+p[ée]nale\b|\bplainte\s+p[ée]nale\b|\bd[ée]tention\s+provisoire\b",
     'Procédure pénale'),
    (r"\b(?:enregistrement|transcription)\s+(?:de\s+l.|d.un\s+|d.une\s+)?(?:entretien|conversation|rendez-vous)", 'Enregistrement d’entretien'),
    (r"\bsecret\s+(?:de\s+fabrication|industriel|des\s+affaires)\b|\bsavoir-faire\s+(?:secret|confidentiel)|\bcode\s+source\s+confidentiel", 'Secret industriel ou des affaires'),
)
RARES = r"\b(?:le\s+seul|la\s+seule|l.unique|le\s+premier|la\s+premi[eè]re|le\s+dernier|la\s+derni[eè]re)\b[^.\n]{0,80}?\b(?:de\s+la\s+commune|du\s+village|de\s+la\s+ville|du\s+d[ée]partement|du\s+canton|de\s+la\s+r[ée]gion|de\s+france|du\s+pays|de\s+l.[îi]le)\b"
_COMPILE = re.IGNORECASE | re.UNICODE


def _texte(messages):
    out = []
    for m in messages or ():
        if isinstance(m, dict):
            c = m.get('content')
            out.append(c if isinstance(c, str) else json.dumps(c, ensure_ascii=False, default=str))
    return '\n'.join(out)


def _extrait(texte, m):
    debut, fin = max(0, m.start() - 30), min(len(texte), m.end() + 30)
    return ' '.join(texte[debut:fin].split())[:160]


def niveau_demande(messages, identites=None, dossier=False, finalite=''):
    """Niveau 1 à 5 et motifs (``[(niveau, libellé, extrait)]``) ; ``identites`` : catégories remplacées par la pseudonymisation."""
    texte = _texte(messages) if not isinstance(messages, str) else messages
    # 5.6.124 : un montant masqué n'est pas une identité (il ne fait pas, seul, d'une question générale l'analyse d'un dossier)
    personnel = bool(dossier) or any(int(v or 0) for k, v in (identites or {}).items() if k != 'MONTANT')
    motifs, rares = [], []
    for motif, libelle in STRATEGIQUES:
        m = re.search(motif, texte, _COMPILE)
        if m:
            motifs.append((4, libelle, _extrait(texte, m)))
    if personnel:
        for motif, libelle in SENSIBLES:
            m = re.search(motif, texte, _COMPILE)
            if m:
                motifs.append((5, libelle, _extrait(texte, m)))
    for m in re.finditer(RARES, texte, _COMPILE):
        rares.append(_extrait(texte, m))
    if rares:
        motifs.append((3, 'Indice rare permettant une identification indirecte', rares[0]))
    if personnel:
        motifs.append((3, 'Dossier pseudonymisé', ''))
    base = 1 if 'recherche' in str(finalite or '').lower() or str(finalite or '') in ('research', 'veille') else 2
    niveau = max([base] + [n for n, _l, _x in motifs])
    return {'niveau': niveau, 'libelle': NIVEAUX[niveau], 'motifs': motifs, 'indices_rares': rares}


# ======================================================================================== réglages (lus aussi depuis le moteur, sans « desk »)
def defauts():
    return {'fiches': {}, 'pertinence': {k: True for k, _l in PERTINENCE}, 'releve_texte': False, 'releve_jours': 0}


def _fusion(brut):
    r = defauts()
    if isinstance(brut, dict):
        if isinstance(brut.get('fiches'), dict):
            r['fiches'] = {str(k): v for k, v in brut['fiches'].items() if isinstance(v, dict)}
        if isinstance(brut.get('pertinence'), dict):
            r['pertinence'].update({k: bool(v) for k, v in brut['pertinence'].items() if k in r['pertinence']})
        r['releve_texte'] = bool(brut.get('releve_texte'))
        try:
            r['releve_jours'] = max(0, min(3650, int(brut.get('releve_jours') or 0)))
        except (TypeError, ValueError):
            r['releve_jours'] = 0
    return r


def reglages(desk):
    return _fusion(desk.settings(REGLAGE, {}))


def reglages_moteur(cfg):
    """Réglages lus depuis la base du cabinet (``state_dir``) ; défauts prudents si elle est illisible."""
    state = str((cfg or {}).get('state_dir') or '')
    if not state or not (Path(state) / 'desk.sqlite3').is_file():
        return defauts()
    try:
        db = sqlite3.connect(Path(state) / 'desk.sqlite3', timeout=5)
        try:
            row = db.execute('SELECT value FROM settings WHERE key=?', (REGLAGE,)).fetchone()
        finally:
            db.close()
        return _fusion(json.loads(row[0])) if row else defauts()
    except (sqlite3.Error, ValueError, OSError):
        return defauts()


def _local(cfg):
    from .moteur56118 import est_local
    return str(cfg.get('provider_type') or cfg.get('type') or 'ollama') in ('ollama',) or est_local(cfg)


def plafond(cfg, regl=None):
    """Niveau maximal admis par le fournisseur de ``cfg`` et l'explication affichée."""
    regl = regl or defauts()
    if _local(cfg):
        return 5, 'Moteur local du cabinet'
    kind = str(cfg.get('provider_type') or cfg.get('type') or '')
    pid = str(cfg.get('provider_id') or cfg.get('id') or kind)
    fiche = regl['fiches'].get(pid) or {}
    if kind == 'chatgpt' and fiche.get('offre') != 'business':
        return 2, 'Abonnement personnel : questions générales seulement'
    if not all(fiche.get(k) for k in SOCLE):
        if cfg.get('external_data_allowed'):
            return 3, 'Autorisé par l’administrateur ; fiche de validation non vérifiée'
        return 2, 'Fiche de validation non vérifiée'
    if kind == 'openrouter':
        return 3, 'Intermédiaire (OpenRouter) : analyse de dossier pseudonymisé au plus'
    if all(fiche.get(k) for k in RENFORCE):
        return 4, 'Fiche complète, conservation zéro et traitement dans l’Union européenne'
    return 3, 'Fiche vérifiée, sans conservation zéro ou hors Union européenne'


NIVEAU_LOCAL_STRICT = 2   # 5.6.124 : niveau envoyé sans clic à une IA externe choisie en mode local strict


def _local_strict(cfg):
    from .data_policy5689 import charger
    policy_config = cfg.get('external_policy_config') if isinstance(cfg.get('external_policy_config'), dict) else {}
    try:
        return charger(cfg.get('state_dir') or policy_config.get('state_dir'))['mode'] == 'local_strict'
    except Exception:   # noqa: BLE001 — politique illisible : prudence (confirmation demandée)
        return True


class NiveauInsuffisant(Stop):
    def __init__(self, detail):
        super().__init__('confidentialite_niveau_insuffisant')
        self.detail = detail


def garde(cfg, messages, identites=None):
    """Au point d'envoi externe : refuse (rien ne part) si le niveau de la demande dépasse celui du fournisseur. Rend le bilan sinon."""
    regl = reglages_moteur(cfg)
    dossier = bool(cfg.get('external_context'))
    bilan = niveau_demande(messages, identites, dossier, cfg.get('purpose') or '')
    maxi, raison = plafond(cfg, regl)
    if cfg.get('forcage56119') and not _local(cfg) and _local_strict(cfg) and maxi > NIVEAU_LOCAL_STRICT:
        # 5.6.124 (principe de l'avocat du 17 décembre 2026) : en mode local strict, une IA externe choisie par l'utilisateur reçoit sans clic
        # une demande générale (niveaux 1-2) ; au-delà, l'utilisateur confirme (« Confier quand même ») — jamais un blocage sans choix
        maxi, raison = NIVEAU_LOCAL_STRICT, 'Mode local strict choisi par le cabinet : au-delà d’une demande générale, confirmez l’envoi à l’IA externe'
    bilan.update(plafond=maxi, plafond_raison=raison)
    if regl['pertinence'].get('moteur', True) and bilan['niveau'] > maxi:
        fournisseur = str(cfg.get('provider_id') or cfg.get('id') or cfg.get('provider_type') or '')
        derogation = derogation_active(cfg, fournisseur, bilan['niveau'])
        if derogation:   # l'avocat a choisi de passer outre, sous sa responsabilité : la demande part telle quelle (identités toujours pseudonymisées)
            bilan.update(derogation=derogation)
            return bilan
        motifs = [{'niveau': n, 'libelle': l, 'extrait': x} for n, l, x in bilan['motifs'] if n > maxi]
        _noter_refus(cfg, fournisseur, bilan['niveau'], maxi, motifs)
        raise NiveauInsuffisant({'niveau': bilan['niveau'], 'niveau_libelle': bilan['libelle'], 'plafond': maxi, 'plafond_raison': raison,
                                 'fournisseur': fournisseur, 'motifs': motifs, 'avertissement': AVERTISSEMENT, 'choix': list(CHOIX)})
    return bilan


# ======================================================================================== dérogation : « Confier quand même, sous ma responsabilité »
# Demande de l'avocat (2026-12-14) : un bouton rouge permet de dépasser EXCEPTIONNELLEMENT le niveau admis par le fournisseur, sous la
# responsabilité de l'avocat. La dérogation vaut pour son compte et CE fournisseur, pendant ``DUREE_DEROGATION`` minutes ; elle est
# journalisée (compte, fournisseur, niveaux, heure, texte accepté, nombre d'envois couverts) et peut être retirée avant son terme. Les
# identités restent pseudonymisées : la dérogation lève le niveau, pas le masquage des noms (qui ne retire rien au raisonnement).
DUREE_DEROGATION = 60
ROLES_DEROGATION = ('administrateur', 'avocat', 'assistant')   # décision de l'avocat : aucun rôle exclu
ENGAGEMENT = ('J’ai pris connaissance du niveau de confidentialité de ma demande et des garanties du fournisseur choisi. Je décide, à titre '
              'exceptionnel et sous ma seule responsabilité professionnelle, de lui confier cette demande pendant %d minutes.' % DUREE_DEROGATION)
# Dérogation DURABLE (décision de l'avocat, 2026-12-14) : pour un fournisseur (ChatGPT personnel en premier lieu), jusqu'à son retrait ;
# avertissement renforcé au clic ; retrait possible à tout moment (Paramètres et liste des dérogations).
DURABLE = '9999-12-31T23:59:59+00:00'
ENGAGEMENT_DURABLE = ('Attention : à partir de maintenant et jusqu’à ce que vous retiriez cette autorisation, toutes vos demandes, y compris '
                      'stratégiques ou sensibles, pourront être confiées à ce fournisseur, quel que soit leur niveau de confidentialité. Les noms '
                      'restent pseudonymisés, mais le fournisseur peut traiter et conserver ces demandes, y compris hors de l’Espace économique '
                      'européen. Je l’autorise durablement, sous ma seule responsabilité professionnelle, et je sais pouvoir retirer cette '
                      'autorisation à tout moment.')
SCHEMA = (
    'CREATE TABLE IF NOT EXISTS confidentialite56122_refus(id INTEGER PRIMARY KEY, at TEXT NOT NULL, compte TEXT NOT NULL DEFAULT \'\', '
    "fournisseur TEXT NOT NULL, niveau INTEGER NOT NULL, plafond INTEGER NOT NULL, motifs TEXT NOT NULL DEFAULT '[]');\n"
    'CREATE TABLE IF NOT EXISTS confidentialite56122_derogations(id INTEGER PRIMARY KEY, compte TEXT NOT NULL, fournisseur TEXT NOT NULL, '
    "niveau INTEGER NOT NULL, plafond INTEGER NOT NULL, accordee_le TEXT NOT NULL, expire_le TEXT NOT NULL, engagement TEXT NOT NULL, "
    "retiree_le TEXT NOT NULL DEFAULT '', envois INTEGER NOT NULL DEFAULT 0)")


def _maintenant():
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).replace(microsecond=0)


def _schema(db):
    for ligne in SCHEMA.split(';\n'):
        db.execute(ligne)


def _base(cfg):
    state = str((cfg or {}).get('state_dir') or '')
    if not state or not Path(state).is_dir():
        return None
    db = sqlite3.connect(Path(state) / 'desk.sqlite3', timeout=10)
    _schema(db)
    return db


def _compte():
    try:
        from .membres5650 import current_author
        return str(current_author() or '')
    except Exception:   # noqa: BLE001
        return ''


def _noter_refus(cfg, fournisseur, niveau, plafond_, motifs):
    try:
        db = _base(cfg)
        if db is None:
            return
        try:
            db.execute('INSERT INTO confidentialite56122_refus(at,compte,fournisseur,niveau,plafond,motifs) VALUES(?,?,?,?,?,?)',
                       (_maintenant().isoformat(), _compte()[:120], fournisseur[:80], int(niveau), int(plafond_),
                        json.dumps([{'libelle': m['libelle']} for m in motifs], ensure_ascii=False)))   # aucun extrait du texte n'est gardé
            db.commit()
        finally:
            db.close()
    except sqlite3.Error:
        pass


def derogation_active(cfg, fournisseur, niveau):
    """Identifiant de la dérogation en cours pour ce compte et ce fournisseur (et compte l'envoi), sinon 0."""
    try:
        db = _base(cfg)
        if db is None:
            return 0
        try:
            compte = _compte()
            comptes = (compte,) if compte else ('', 'cabinet')
            row = db.execute('SELECT id FROM confidentialite56122_derogations WHERE fournisseur=? AND compte IN (%s) AND retiree_le=\'\' AND expire_le>? '
                             'AND niveau>=? ORDER BY id DESC LIMIT 1' % ','.join('?' * len(comptes)),
                             (fournisseur, *comptes, _maintenant().isoformat(), int(niveau))).fetchone()
            if not row:
                return 0
            db.execute('UPDATE confidentialite56122_derogations SET envois=envois+1 WHERE id=?', (row[0],))
            db.commit()
            return int(row[0])
        finally:
            db.close()
    except sqlite3.Error:
        return 0


def deroger(desk, acteur, fournisseur='', durable=False):
    """Bouton rouge : dérogation pour le dernier refus de ce compte (ou le fournisseur indiqué), au niveau 5, ``DUREE_DEROGATION`` minutes ;
    ``durable`` : jusqu'à son retrait."""
    from datetime import timedelta
    compte, role = str(acteur[0] or ''), str(acteur[1] or '')
    if role not in ROLES_DEROGATION:
        raise Stop('derogation_reservee_avocat')
    _schema(desk.db)
    if not fournisseur:
        row = desk.db.execute('SELECT fournisseur, plafond FROM confidentialite56122_refus WHERE compte IN (?,?,?) ORDER BY id DESC LIMIT 1',
                              (compte, '', 'cabinet')).fetchone()
        if not row:
            raise Stop('derogation_sans_refus')
        fournisseur, plafond_ = str(row[0]), int(row[1])
    else:
        if fournisseur not in {f['id'] for f in fournisseurs(desk)}:
            raise Stop('fournisseur_ia_inactif')
        plafond_ = 0
    debut = _maintenant()
    fin = DURABLE if durable else (debut + timedelta(minutes=DUREE_DEROGATION)).isoformat()
    if durable:   # une seule autorisation durable par compte et fournisseur
        desk.db.execute("UPDATE confidentialite56122_derogations SET retiree_le=? WHERE compte=? AND fournisseur=? AND expire_le=? AND retiree_le=''",
                        (debut.isoformat(), compte[:120], fournisseur[:80], DURABLE))
    ident = desk.db.execute('INSERT INTO confidentialite56122_derogations(compte,fournisseur,niveau,plafond,accordee_le,expire_le,engagement) '
                            'VALUES(?,?,?,?,?,?,?)', (compte[:120], fournisseur[:80], 5, plafond_, debut.isoformat(), fin,
                                                      ENGAGEMENT_DURABLE if durable else ENGAGEMENT)).lastrowid
    desk.db.commit()
    desk.audit('confidentialite56122_derogation', {'fournisseur': fournisseur, 'par': compte[:80], 'jusqua': 'retrait' if durable else fin})
    if durable:
        message = ('Autorisation durable enregistrée sous votre responsabilité pour « %s » : elle vaut jusqu’à son retrait (Paramètres › '
                   'Intelligence artificielle › Confidentialité et secret professionnel). Relancez votre demande.' % fournisseur)
    else:
        message = 'Dérogation enregistrée sous votre responsabilité pour « %s » pendant %d minutes : relancez votre demande.' % (fournisseur, DUREE_DEROGATION)
    return {'derogation': ident, 'fournisseur': fournisseur, 'expire_le': fin, 'durable': bool(durable), 'message': message}


def retirer(desk, acteur, ident):
    _schema(desk.db)
    row = desk.db.execute('SELECT compte FROM confidentialite56122_derogations WHERE id=?', (int(ident or 0),)).fetchone()
    if not row:
        raise Stop('introuvable')
    if row[0] != str(acteur[0] or '') and acteur[1] != 'administrateur':
        raise Stop('role_insuffisant')
    desk.db.execute("UPDATE confidentialite56122_derogations SET retiree_le=? WHERE id=? AND retiree_le=''", (_maintenant().isoformat(), int(ident)))
    desk.db.commit()
    desk.audit('confidentialite56122_derogation_retiree', {'derogation': int(ident), 'par': str(acteur[0] or '')[:80]})
    return {'message': 'Dérogation retirée.'}


def derogations(desk, actives=True):
    _schema(desk.db)
    sql = 'SELECT id, compte, fournisseur, accordee_le, expire_le, retiree_le, envois FROM confidentialite56122_derogations'
    args = ()
    if actives:
        sql += " WHERE retiree_le='' AND expire_le>?"
        args = (_maintenant().isoformat(),)
    return [dict(zip(('id', 'compte', 'fournisseur', 'accordee_le', 'expire_le', 'retiree_le', 'envois'), r))
            for r in desk.db.execute(sql + ' ORDER BY id DESC LIMIT 50', args)]


def allowed(role, method, api):
    return str(api or '').startswith('m56122/confidentialite/') and method == 'POST' and role in ROLES_DEROGATION


def api(env, desk, auth, prefix, name, args, method):
    """``m56122/confidentialite/deroger`` et ``…/retirer`` (POST, CSRF, avocat et administrateur)."""
    from .web440 import check_post
    from .web567 import actor

    def out(data, status='200 OK'):
        return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(data, ensure_ascii=False),
                'headers': [('Cache-Control', 'private, no-store')]}
    acteur = actor(env)
    try:
        if not allowed(acteur[1], method, name):
            raise Stop('derogation_reservee_avocat')
        data = check_post(env, auth)
        action = name[len('m56122/confidentialite/'):].strip('/')
        if action == 'deroger':
            if data.get('engagement') is not True:
                raise Stop('derogation_engagement_requis')
            return out(deroger(desk, acteur, str(data.get('fournisseur') or ''), durable=data.get('durable') is True))
        if action == 'retirer':
            return out(retirer(desk, acteur, data.get('derogation')))
        raise Stop('route_inconnue')
    except Stop as ex:
        from .erreurs5634 import explain
        code = str(ex).split(':')[0]
        return out({'error': code, 'message': explain(code)}, '403 Forbidden' if code in ('derogation_reservee_avocat', 'role_insuffisant') else '422 Unprocessable Entity')


def releve_texte(cfg):
    """(copier le texte transmis ?, durée en jours) — désactivé par défaut."""
    r = reglages_moteur(cfg)
    return r['releve_texte'], r['releve_jours']


# ======================================================================================== Paramètres (administrateur)
def fournisseurs(desk):
    from .ai_gateway import provider_registry
    out = []
    for pid, cfg in sorted(provider_registry(desk.c).items()):
        if pid == 'ollama' or _local(cfg):
            continue
        out.append({'id': pid, 'type': str(cfg.get('type') or ''), 'cfg': dict(cfg, provider_id=pid, provider_type=cfg.get('type'))})
    return out


def _case(nom, libelle, coche, actif=True):
    return '<label class="v122-case"><input type="checkbox" name="%s"%s%s> %s</label>' % (
        e(nom, quote=True), ' checked' if coche else '', '' if actif else ' disabled', e(libelle))


def section_html(desk, prefix, role):
    from .web5632 import _form
    regl = reglages(desk)
    admin = role == 'administrateur'
    niveaux = ''.join('<tr><th scope="row">%d</th><td>%s</td><td>%s</td></tr>' % (n, e(NIVEAUX[n]), e(TRAITEMENTS[n])) for n in NIVEAUX)
    cartes = []
    for f in fournisseurs(desk):
        fiche = regl['fiches'].get(f['id']) or {}
        maxi, raison = plafond(f['cfg'], regl)
        # 5.6.122 : chaque phrase dans son élément, pour être traduite à la sortie
        etats = ''.join('<li><span>%s :</span> <strong>%s</strong></li>' % (e(lib), 'vérifié' if fiche.get(k) else 'non vérifié') for k, lib in CONTROLES)
        corps = ('<p><span>Niveau admis :</span> <strong>%d — <span>%s</span></strong> (<span>%s</span>).</p><ul class="v122-controles-liste">%s</ul>'
                 % (maxi, e(NIVEAUX[maxi]), e(raison), etats))
        if fiche.get('par'):
            corps += '<p class="ax-muted">Fiche remplie par %s le %s.</p>' % (e(str(fiche['par'])), e(str(fiche.get('le') or '')[:10]))
        if maxi < 5:
            corps += ('<p><button type="button" class="ax-btn v122-derogation" data-v122-durable="%s">Autoriser durablement ce fournisseur, sous ma '
                      'responsabilité</button></p>') % e(f['id'], quote=True)
        if admin:
            champs = '<input type="hidden" name="fournisseur" value="%s">' % e(f['id'], quote=True)
            champs += ''.join(_case(k, lib, fiche.get(k)) for k, lib in CONTROLES)
            if f['type'] == 'chatgpt':
                champs += _case('business', 'Offre professionnelle (ChatGPT Business), et non un abonnement personnel', fiche.get('offre') == 'business')
            corps += _form('admin/confidentialite56122/fiche', champs, 'Enregistrer la fiche', reload=True)
        cartes.append('<article class="s5632-card v122-fiche" data-fournisseur="%s"><h3>%s</h3>%s</article>' % (e(f['id'], quote=True), e(f['id']), corps))
    pertinence = ''.join(_case(k, lib, regl['pertinence'].get(k, True), admin) for k, lib in PERTINENCE)
    if admin:
        pertinence = _form('admin/confidentialite56122/pertinence', pertinence, 'Enregistrer', reload=True)
        releve = _form('admin/confidentialite56122/releve', _case('releve_texte', 'Copier le texte transmis dans le relevé « ce qui part »', regl['releve_texte']) +
                       '<label class="v122-champ"><span>Durée de conservation du texte (jours)</span><input type="number" name="releve_jours" min="1" max="3650" value="%s"></label>'
                       % e(str(regl['releve_jours'] or '')), 'Enregistrer', reload=True)
    else:
        releve = '<p>%s</p>' % ('Copie du texte : activée, %d jours.' % regl['releve_jours'] if regl['releve_texte'] else 'Copie du texte : désactivée.')
    return ('<section class="ax-card v122-confidentialite" id="confidentialite56122"><h2>Confidentialité et secret professionnel</h2>'
            '<div class="v122-encadre" role="note"><h3>Utilisation d’une intelligence artificielle externe</h3>%s</div>'
            '<p class="v122-reco"><strong>Recommandation.</strong> %s</p>'
            '<h3>Niveaux de confidentialité</h3><p>Chaque demande reçoit un niveau, calculé sur le poste ; elle ne part que vers un fournisseur admis à '
            'ce niveau. Les informations utiles au raisonnement ne sont pas retirées : c’est le choix du moteur qui les protège.</p>'
            '<table class="v122-table"><thead><tr><th>Niveau</th><th>Nature de la demande</th><th>Traitement</th></tr></thead><tbody>%s</tbody></table>'
            '<h3>Dérogations sous la responsabilité de l’utilisateur</h3><p>Quand une demande dépasse le niveau admis, le bouton rouge « Confier quand '
            'même, sous ma responsabilité » permet, à titre exceptionnel, de la confier au fournisseur choisi pendant %d minutes ; « Autoriser '
            'durablement » vaut jusqu’à son retrait. Chaque dérogation est journalisée et peut être retirée à tout moment.</p>%s'
            '<h3>Fiches de validation des fournisseurs</h3>%s'
            '<h3>Préservation de la pertinence juridique</h3>%s'
            '<h3>Relevé « ce qui part »</h3><p class="ax-muted">Par défaut, le relevé garde les catégories masquées, les tailles et l’empreinte, sans le '
            'texte. Si la copie est activée, le texte est effacé du relevé à l’échéance fixée ici.</p>%s</section>') % (
        ''.join('<p>%s</p>' % e(x) for x in ENCADRE), e(RECOMMANDATION), niveaux, DUREE_DEROGATION, _derogations_html(desk, role),
        ''.join(cartes) or '<p class="ax-muted">Aucun fournisseur externe n’est configuré : tout reste dans le cabinet.</p>', pertinence, releve)


def _derogations_html(desk, role):
    lignes = derogations(desk)
    if not lignes:
        return '<p class="ax-muted">Aucune dérogation en cours.</p>'
    corps = ''.join('<li data-v122-derogation="%d">%s — %s, <span>%s</span> <span>(%d envoi(s))</span> <button type="button" class="ax-btn ghost" data-v122-retirer="%d">Retirer</button></li>' % (
        d['id'], e(d['fournisseur']), e(d['compte'] or 'cabinet'),
        '<strong>autorisation durable, jusqu’à son retrait</strong>' if d['expire_le'] == DURABLE else 'jusqu’à %s' % e(d['expire_le'][11:16]),
        d['envois'], d['id']) for d in lignes)
    return '<ul class="v122-derogations">%s</ul>' % corps


def _oui(v):
    return v is True or str(v).lower() in ('1', 'true', 'oui', 'on')


def api_admin(desk, route, data, owner, role):
    """``admin/confidentialite56122/fiche|pertinence|releve`` (administrateur)."""
    from datetime import datetime, timezone
    from .web440 import json_out
    if role != 'administrateur':
        raise Stop('role_insuffisant')
    regl = reglages(desk)
    if route.endswith('/fiche'):
        pid = str(data.get('fournisseur') or '')
        if pid not in {f['id'] for f in fournisseurs(desk)}:
            raise Stop('fournisseur_ia_inactif')
        fiche = {k: _oui(data.get(k)) for k, _l in CONTROLES}
        fiche.update(offre='business' if _oui(data.get('business')) else 'personnel', par=str(owner or '')[:120],
                     le=datetime.now(timezone.utc).replace(microsecond=0).isoformat())
        regl['fiches'][pid] = fiche
        message = 'Fiche enregistrée.'
    elif route.endswith('/pertinence'):
        regl['pertinence'] = {k: _oui(data.get(k)) for k, _l in PERTINENCE}
        message = 'Préférences enregistrées.'
    elif route.endswith('/releve'):
        regl['releve_texte'] = _oui(data.get('releve_texte'))
        try:
            jours = int(data.get('releve_jours') or 0)
        except (TypeError, ValueError):
            jours = 0
        if regl['releve_texte'] and not 1 <= jours <= 3650:
            raise Stop('releve_duree_requise')
        regl['releve_jours'] = jours if regl['releve_texte'] else 0
        message = 'Relevé réglé.'
    else:
        raise Stop('route_inconnue')
    desk.setting(REGLAGE, regl)
    desk.audit('confidentialite56122', {'route': route.rsplit('/', 1)[-1], 'par': str(owner or '')[:80]})
    return json_out({'message': message})
