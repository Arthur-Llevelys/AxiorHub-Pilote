"""5.6.121 (lot RG, cahier § 9.5) : registre RGPD vu depuis chaque dossier ; demandes des personnes suivies jusqu'à la réponse validée.

Existant réutilisé, sans second registre :
- « Données et conservation » (``conservation56113``) : durées INFORMATIVES par catégorie, éléments échus (jamais de suppression
  automatique) ; la durée « Dossiers et leurs pièces » donne l'échéance du dossier (dernière activité + durée) ;
- « Données d'une personne » (``personnes56113``) : recherche, export ZIP, aperçu puis effacement ou anonymisation par l'administrateur,
  journal sans contenu ; c'est le SEUL endroit où un effacement s'exécute ;
- relevé « ce qui part » (``releve56121``, lot PS) et journal des envois (``sorties56113``) : destinataires réels du dossier (fournisseurs
  d'IA et services externes), lus sans contenu ;
- fiche de registre du cabinet (``rgpd56113``, ``docs/RGPD-REGISTRE.md``) : mêmes bases légales, proposées ici dossier par dossier.

Registre du dossier (``registre_dossier``) : catégories de données présentes (tables du dossier, rangées par module comme dans « Données
d'une personne » ; nombres seulement, jamais le contenu), base légale (proposée, validée par l'avocat), durée de conservation et échéance,
éléments déjà échus (à examiner), destinataires dont les fournisseurs d'IA.

Demandes des personnes (table ``rgpd_demandes56121``, additive ; aucune suppression, ni automatique ni manuelle) : accès (art. 15),
rectification (art. 16), effacement (art. 17), opposition (art. 21). Délai : un mois à compter de la réception, prolongeable de deux mois
compte tenu de la complexité et du nombre de demandes, la personne étant informée de la prolongation et de ses motifs dans le premier mois
(art. 12, paragraphe 3 du RGPD, texte relu le 2026-12-12 sur EUR-Lex). Étapes : réception → réponse préparée (projet à relire) → réponse
validée par un avocat ou l'administrateur (texte figé par son empreinte) → réponse envoyée (date notée par une personne ; AxiorHub n'envoie
rien) ; export des données de la personne par « Données d'une personne » (les termes cherchés ne sont jamais gardés ici).

Effacement : une PROPOSITION, jamais exécutée par l'IA ni par ce module. L'administrateur décide (accepter ou refuser avec motif, par
exemple art. 17, paragraphe 3, b ou e — obligation légale de conservation, défense de droits en justice) ; l'exécution reste son geste dans
« Données d'une personne » (aperçu, confirmation, journal), relié ensuite à la demande. Chaque étape est tracée (journal sans contenu et
journal d'audit).
"""
from datetime import date, datetime, timedelta, timezone
import calendar
import hashlib
from html import escape as e
import json
import re
import secrets
from urllib.parse import urlencode

from .common import Stop

PREFIXE = 'm56121/rgpd/'
PAGE_REGISTRE = '/registre-rgpd'
PAGE_DEMANDES = '/demandes-personnes'
ROLES = ('administrateur', 'avocat')
MOIS_DELAI = 1
MOIS_PROLONGATION = 2
ALERTE_JOURS = 7
SOURCE_DELAI = 'Art. 12, paragraphe 3 du RGPD : un mois à compter de la réception, prolongeable de deux mois (personne informée dans le premier mois, avec les motifs).'

SCHEMA = '''
CREATE TABLE IF NOT EXISTS rgpd_demandes56121(id TEXT PRIMARY KEY, numero TEXT NOT NULL, type TEXT NOT NULL, reference TEXT NOT NULL DEFAULT '',
  dossier TEXT NOT NULL DEFAULT '', canal TEXT NOT NULL DEFAULT '', recue_le TEXT NOT NULL, echeance TEXT NOT NULL, prolongee INTEGER NOT NULL DEFAULT 0,
  echeance_finale TEXT NOT NULL DEFAULT '', motif_prolongation TEXT NOT NULL DEFAULT '', prolongation_informee_le TEXT NOT NULL DEFAULT '',
  reponse TEXT NOT NULL DEFAULT '', reponse_sha TEXT NOT NULL DEFAULT '', reponse_preparee_par TEXT NOT NULL DEFAULT '', reponse_preparee_le TEXT NOT NULL DEFAULT '',
  reponse_validee_par TEXT NOT NULL DEFAULT '', reponse_validee_le TEXT NOT NULL DEFAULT '', repondue_le TEXT NOT NULL DEFAULT '',
  export_id TEXT NOT NULL DEFAULT '', export_le TEXT NOT NULL DEFAULT '',
  mesure TEXT NOT NULL DEFAULT '', mesure_proposee_par TEXT NOT NULL DEFAULT '', mesure_proposee_le TEXT NOT NULL DEFAULT '', mesure_motif TEXT NOT NULL DEFAULT '',
  mesure_decidee_par TEXT NOT NULL DEFAULT '', mesure_decidee_le TEXT NOT NULL DEFAULT '', mesure_decision_motif TEXT NOT NULL DEFAULT '',
  mesure_executee_le TEXT NOT NULL DEFAULT '', mesure_journal INTEGER,
  version INTEGER NOT NULL DEFAULT 1, cle TEXT NOT NULL DEFAULT '', saisi_par TEXT NOT NULL DEFAULT '', saisi_le TEXT NOT NULL DEFAULT '',
  modifie_le TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS rgpd_demandes56121_journal(id INTEGER PRIMARY KEY, demande TEXT NOT NULL, at TEXT NOT NULL, par TEXT NOT NULL DEFAULT '',
  role TEXT NOT NULL DEFAULT '', action TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '{}');
CREATE TABLE IF NOT EXISTS rgpd_dossiers56121(dossier TEXT PRIMARY KEY, bases_json TEXT NOT NULL DEFAULT '[]', sensibles INTEGER NOT NULL DEFAULT 0,
  infractions INTEGER NOT NULL DEFAULT 0, note TEXT NOT NULL DEFAULT '', validee_par TEXT NOT NULL DEFAULT '', validee_le TEXT NOT NULL DEFAULT '',
  version INTEGER NOT NULL DEFAULT 0, cle TEXT NOT NULL DEFAULT '');
'''
TABLES = ('rgpd_demandes56121', 'rgpd_demandes56121_journal', 'rgpd_dossiers56121')
# Réversibilité (``export5688.MODULES_DECLARANTS``) : registres du cabinet, sans contenu de dossier ni terme de recherche
EXPORT = (('cabinet', 'rgpd_demandes_des_personnes', 'rgpd_demandes56121', 'desk.sqlite3', 'dossier'),
          ('cabinet', 'rgpd_demandes_des_personnes_journal', 'rgpd_demandes56121_journal', 'desk.sqlite3', None),
          ('dossiers', 'rgpd_registre_des_dossiers', 'rgpd_dossiers56121', 'desk.sqlite3', 'dossier'))

TYPES = {'acces': 'Accès (art. 15)', 'rectification': 'Rectification (art. 16)', 'effacement': 'Effacement (art. 17)', 'opposition': 'Opposition (art. 21)'}
CANAUX = {'courrier': 'Courrier', 'courriel': 'Courriel', 'remise': 'Remise en main propre', 'autre': 'Autre'}
ETAPES = {'recue': 'Reçue', 'preparee': 'Réponse préparée (à relire)', 'validee': 'Réponse validée', 'repondue': 'Réponse envoyée'}
MESURES = {'': '', 'proposee': 'Effacement proposé (rien n’est effacé)', 'acceptee': 'Accepté par l’administrateur : à exécuter dans « Données d’une personne »',
           'refusee': 'Refusé par l’administrateur (motif écrit)', 'executee': 'Exécuté par l’administrateur'}
# Bases légales proposées (mêmes formulations que la fiche de registre du cabinet ``docs/RGPD-REGISTRE.md``).
# Art. 6, paragraphe 1, b, c, f et art. 9, paragraphe 2, f relus le 2026-12-12 sur EUR-Lex ; art. 10 et loi du 6 janvier 1978 : à vérifier.
BASES = {'contrat': 'Exécution de la convention d’honoraires ou de la lettre de mission (art. 6, paragraphe 1, b du RGPD)',
         'obligation_legale': 'Obligations légales et déontologiques du cabinet, notamment de conservation et de vigilance (art. 6, paragraphe 1, c)',
         'interet_legitime': 'Intérêt légitime du cabinet pour les personnes qui ne sont pas clientes : parties adverses, confrères, correspondants (art. 6, paragraphe 1, f)',
         'droits_en_justice': 'Données sensibles : constatation, exercice ou défense de droits en justice (art. 9, paragraphe 2, f)',
         'infractions': 'Données relatives aux infractions : traitement par un auxiliaire de justice pour sa mission de défense (art. 10 du RGPD, loi du 6 janvier 1978 — à vérifier)'}
BASES_PROPOSEES = ('contrat', 'obligation_legale', 'interet_legitime')
# Module de « Données d'une personne » → catégorie de durée de « Données et conservation » (les autres suivent la durée du dossier)
CONSERVATION_MODULE = {'courriels': 'courriels', 'agent': 'conversations', 'notes': 'notes', 'reunions': 'reunions', 'openwebui': 'openwebui',
                       'ordalie': 'externes', 'journaux': 'journaux'}
MODULES_EXCLUS = ('comptes', 'reglages')
# Tables que le classement par motifs de « Données d'une personne » range dans « Autres » alors que leur nature est connue
TABLES_MODULE = {'work_items': 'courriels'}
REFUS_EFFACEMENT = ('Art. 17, paragraphe 3, b : obligation légale de conservation (dossier, comptabilité).',
                    'Art. 17, paragraphe 3, e : constatation, exercice ou défense de droits en justice.')

MODELES = {
    'acces': ('Objet : votre demande d’accès à vos données personnelles (référence {numero})\n\nMadame, Monsieur,\n\n'
              'Nous avons bien reçu le {recue} votre demande d’accès aux données personnelles vous concernant.\n\n'
              'Vous trouverez ci-joint la copie des données que le cabinet détient à votre sujet, avec les informations sur leur traitement : '
              'finalités, catégories de données, destinataires, durée de conservation et droits dont vous disposez.\n\n'
              '[À compléter par l’avocat : éléments non communiqués (secret professionnel, droits de tiers) et motif.]\n\n'
              'Nous vous prions d’agréer, Madame, Monsieur, nos salutations distinguées.'),
    'rectification': ('Objet : votre demande de rectification (référence {numero})\n\nMadame, Monsieur,\n\n'
                      'Nous avons bien reçu le {recue} votre demande de rectification des données personnelles vous concernant.\n\n'
                      '[À compléter par l’avocat : données rectifiées ou complétées, ou motif pour lequel elles ne le sont pas.]\n\n'
                      'Nous vous prions d’agréer, Madame, Monsieur, nos salutations distinguées.'),
    'effacement': ('Objet : votre demande d’effacement (référence {numero})\n\nMadame, Monsieur,\n\n'
                   'Nous avons bien reçu le {recue} votre demande d’effacement des données personnelles vous concernant.\n\n'
                   '[À compléter par l’avocat après la décision de l’administrateur : données effacées, ou données conservées et motif '
                   '(obligation légale de conservation, défense de droits en justice).]\n\n'
                   'Nous vous prions d’agréer, Madame, Monsieur, nos salutations distinguées.'),
    'opposition': ('Objet : votre opposition au traitement de vos données (référence {numero})\n\nMadame, Monsieur,\n\n'
                   'Nous avons bien reçu le {recue} votre opposition au traitement des données personnelles vous concernant.\n\n'
                   '[À compléter par l’avocat : suite donnée à l’opposition, ou motifs qui justifient la poursuite du traitement.]\n\n'
                   'Nous vous prions d’agréer, Madame, Monsieur, nos salutations distinguées.'),
}

MESSAGES = {
    'rgpd56121_role': 'Réservé à un avocat ou à l’administrateur du cabinet.',
    'rgpd56121_role_admin': 'Réservé à l’administrateur du cabinet : la décision et l’exécution d’un effacement sont ses gestes.',
    'rgpd56121_humain_requis': 'Une réponse se valide par une personne du cabinet (avocat ou administrateur), jamais par l’IA.',
    'rgpd56121_introuvable': 'Demande introuvable.',
    'rgpd56121_dossier_introuvable': 'Dossier introuvable ou réservé.',
    'rgpd56121_version_perimee': 'La demande a changé depuis l’affichage : rechargez la page. Rien n’a été modifié.',
    'rgpd56121_cle_requise': 'Demande incomplète : rechargez la page.',
    'rgpd56121_champs_invalides': 'Certains champs sont à corriger : voyez les messages sous les champs. Rien n’a été enregistré.',
    'rgpd56121_prolongation_tardive': 'Le délai d’un mois est déjà dépassé : la prolongation devait être décidée et la personne informée, avec les motifs, '
                                      'dans le premier mois (art. 12, paragraphe 3).',
    'rgpd56121_deja_prolongee': 'Cette demande a déjà été prolongée.',
    'rgpd56121_deja_repondue': 'La réponse a déjà été envoyée : la demande est close.',
    'rgpd56121_reponse_vide': 'La réponse préparée est vide.',
    'rgpd56121_reponse_validee': 'La réponse est validée : elle ne se modifie plus. « Reprendre la réponse » retire la validation.',
    'rgpd56121_reponse_non_preparee': 'Préparez d’abord la réponse.',
    'rgpd56121_reponse_modifiee': 'La réponse a changé depuis l’affichage : relisez-la avant de la valider.',
    'rgpd56121_reponse_non_validee': 'La réponse doit être validée par un avocat ou l’administrateur avant d’être notée comme envoyée.',
    'rgpd56121_mesure_impossible': 'L’effacement ne se propose que pour une demande d’effacement.',
    'rgpd56121_mesure_absente': 'Aucun effacement n’est proposé pour cette demande.',
    'rgpd56121_mesure_deja_decidee': 'L’administrateur a déjà décidé de cette proposition.',
    'rgpd56121_motif_requis': 'Indiquez le motif du refus (il figurera dans la réponse).',
    'rgpd56121_mesure_non_acceptee': 'L’effacement n’a pas été accepté par l’administrateur.',
    'rgpd56121_execution_introuvable': 'Aucun effacement ni anonymisation fait par vous dans « Données d’une personne » depuis la décision : '
                                       'exécutez-le d’abord là (aperçu, puis confirmation).',
    'rgpd56121_requete_trop_longue': 'Demande trop longue.',
    'rgpd56121_dossier_loi25': 'Ce dossier relève du droit québécois et canadien : les renseignements personnels se suivent dans le registre de la '
                               'Loi 25 (Paramètres › Cabinet › Confidentialité ; demandes d’accès et de rectification à traiter dans les 30 jours), '
                               'pas dans un registre RGPD parallèle.',
    'origine_ou_csrf_refuse': 'Session expirée ou origine refusée : rechargez la page.',
}
STATUTS_HTTP = {'rgpd56121_role': '403 Forbidden', 'rgpd56121_role_admin': '403 Forbidden', 'rgpd56121_humain_requis': '403 Forbidden',
                'origine_ou_csrf_refuse': '403 Forbidden', 'rgpd56121_introuvable': '404 Not Found', 'rgpd56121_dossier_introuvable': '404 Not Found',
                'rgpd56121_version_perimee': '409 Conflict', 'rgpd56121_reponse_modifiee': '409 Conflict', 'rgpd56121_requete_trop_longue': '413 Payload Too Large'}

_PRETS = set()


class Invalide(Stop):
    def __init__(self, champs):
        super().__init__('rgpd56121_champs_invalides')
        self.champs = champs


# ------------------------------------------------------------------------------------------------ schéma, outils
def _cle_schema(desk):
    return getattr(desk, '_schema_key', None) or id(getattr(desk, 'db', None))


def ensure_schema(desk):
    cle = _cle_schema(desk)
    if cle in _PRETS:
        return
    desk.db.executescript(SCHEMA)
    desk.db.commit()
    if len(_PRETS) > 256:
        _PRETS.clear()
    _PRETS.add(cle)


def _maintenant():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def aujourdhui(desk):
    """Jour du cabinet (fuseau de l'agenda), jamais la date de la machine."""
    try:
        from .portefeuille5697 import aujourd_hui
        return aujourd_hui(desk)
    except Exception:   # noqa: BLE001
        return datetime.now(timezone.utc).date()


def ajouter_mois(jour, n):
    """Même quantième ``n`` mois plus tard ; dernier jour du mois quand ce quantième n'existe pas (31 janvier + 1 mois : fin février)."""
    mois = jour.month - 1 + n
    annee, mois = jour.year + mois // 12, mois % 12 + 1
    return date(annee, mois, min(jour.day, calendar.monthrange(annee, mois)[1]))


def _jour(v):
    v = str(v or '').strip()
    if not v:
        return ''
    try:
        return date.fromisoformat(v).isoformat()
    except ValueError:
        return None


def _texte(v, maxi=400):
    return re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f]', '', str(v or '')).strip()[:maxi]


def _ident(v):
    v = str(v or '').strip().lower()
    return v if re.fullmatch(r'[a-z0-9][a-z0-9_.:-]{0,79}', v) else ''


def _cle_ok(cle):
    return bool(re.fullmatch(r'[A-Za-z0-9_.:-]{8,80}', str(cle or '')))


def _sha(texte):
    return hashlib.sha256(str(texte or '').encode('utf-8')).hexdigest()


def _role(role, admin=False):
    if role not in ROLES:
        raise Stop('rgpd56121_role')
    if admin and role != 'administrateur':
        raise Stop('rgpd56121_role_admin')


def _acces(desk, owner, role, mid):
    try:
        from .juridiction56120 import _acces_dossier
        return _acces_dossier(desk, owner, role, mid)
    except Stop:
        raise Stop('rgpd56121_dossier_introuvable') from None


# ------------------------------------------------------------------------------------------------ 5.6.121 (lot QC) : droit du dossier
LIEN_LOI25 = '/parametres?rubrique=cabinet#l25-demandes'


def droit_du(desk, mid=''):
    """Droit retenu (dossier, sinon cabinet) : registre RGPD pour le droit français ; renvoi à la Loi 25 pour le droit québécois et canadien ;
    registre tenu avec une note neutre pour un autre droit (régime de protection des données à vérifier)."""
    from .vocabulaire_qc56120 import droit_retenu
    return droit_retenu(desk, mid)


def _refuser_loi25(desk, mid):
    if mid and droit_du(desk, mid) == 'CA-QC':
        raise Stop('rgpd56121_dossier_loi25')


def renvoi_loi25_html(desk, prefix, mid, titre_niveau='h2'):
    """Renvoi vers le registre et les demandes de la Loi 25 (``loi25_56120``) pour un dossier québécois, au lieu d'un registre RGPD."""
    from . import loi25_56120 as L
    note = '' if L.quebecois(desk) else (
        '<p class="ax-muted" data-rg121-loi25-cabinet="non">Les registres de la Loi 25 s’ouvrent quand le droit applicable du cabinet est le droit '
        'québécois (Paramètres › Cabinet › Droit applicable) ; en attendant, notez les demandes et leurs dates dans le dossier.</p>')
    return ('<section class="d97-section rg121-bloc" id="rg121-dossier" data-rg121-dossier="%s" data-rg121-loi25="1"><%s>Renseignements personnels du '
            'dossier (Loi 25)</%s><p>Ce dossier relève du droit québécois et canadien : le registre des renseignements personnels, les incidents et les '
            'demandes d’accès et de rectification suivent la Loi sur la protection des renseignements personnels dans le secteur privé (Loi 25), avec '
            'une réponse attendue dans les %d jours de la réception. Aucun registre RGPD parallèle n’est tenu pour ce dossier.</p>%s'
            '<p><a class="ax-btn ghost" href="%s">Ouvrir le registre et les demandes de la Loi 25</a></p></section>') % (
        e(str(mid), quote=True), titre_niveau, titre_niveau, L.DELAI_DEMANDE_JOURS, note, e(prefix + LIEN_LOI25, quote=True))


def _delai_loi25():
    from .loi25_56120 import DELAI_DEMANDE_JOURS
    return DELAI_DEMANDE_JOURS


def _note_autre_droit(droit):
    if droit in ('FR', 'CA-QC'):
        return ''
    return ('<p class="ax-muted" data-rg121-autre-droit="%s">Droit du dossier autre que le droit français : vérifiez le régime de protection des données '
            'qui s’applique (le RGPD pour un État de l’Union européenne) avant d’utiliser les délais et les bases légales proposés ici.</p>') % e(droit, quote=True)


# ------------------------------------------------------------------------------------------------ registre vu depuis le dossier
def categories_presentes(desk, mid):
    """{module: {'libelle', 'nombre', 'tables'}} : lignes rattachées au dossier dans la base du cabinet (nombres seulement)."""
    from . import personnes56113 as P
    out = {}
    db = desk.db
    for table, _cols, _cle, colonne, virtuelle in P._tables(db):
        if not colonne or virtuelle or table in TABLES:
            continue
        module = TABLES_MODULE.get(table) or P.module_de(table)
        if module in MODULES_EXCLUS:
            continue
        try:
            n = db.execute('SELECT COUNT(*) FROM %s WHERE %s=?' % (P._q(table), P._q(colonne)), (mid,)).fetchone()[0]
        except Exception:   # noqa: BLE001 — table illisible : ignorée, jamais une erreur de la page
            continue
        if n:
            ligne = out.setdefault(module, {'libelle': P.LIBELLES.get(module, module), 'nombre': 0, 'tables': 0})
            ligne['nombre'] += n
            ligne['tables'] += 1
    return out


def _derniere_activite(desk, mid):
    try:
        r = desk.db.execute('SELECT last_external_activity, last_mail_activity, last_document_activity, updated FROM matter_portfolio WHERE matter=?',
                            (mid,)).fetchone()
    except Exception:   # noqa: BLE001
        r = None
    if not r:
        return ''
    return max(str(x or '') for x in tuple(r))[:10]


def conservation(desk, mid, presentes):
    """Durée et échéance du dossier ; pour chaque catégorie présente, durée appliquée et éléments du dossier déjà échus (à examiner)."""
    from . import conservation56113 as C
    regl = C.reglage(desk)
    duree_dossier = regl['durees'].get('dossiers')
    derniere = _derniere_activite(desk, mid)
    echeance = ''
    if derniere and duree_dossier:
        try:
            echeance = (date.fromisoformat(derniere) + timedelta(days=duree_dossier)).isoformat()
        except ValueError:
            echeance = ''
    lignes = []
    vues = set()
    for module in presentes:
        cat = CONSERVATION_MODULE.get(module, 'dossiers')
        if cat in vues:
            continue
        vues.add(cat)
        echus = 0
        if cat != 'dossiers':
            try:
                echus = sum(1 for x in C.elements(desk, cat, regl=regl) if str(x.get('dossier') or '') == mid)
            except Exception:   # noqa: BLE001
                echus = 0
        lignes.append({'categorie': cat, 'libelle': C.PAR_CLE[cat][1], 'duree': regl['durees'].get(cat), 'duree_texte': C._duree_texte(regl['durees'].get(cat)),
                       'echus': echus, 'suit_le_dossier': cat == 'dossiers'})
    return {'derniere_activite': derniere, 'duree_dossier': duree_dossier, 'duree_dossier_texte': C._duree_texte(duree_dossier),
            'echeance': echeance, 'echeance_depassee': bool(echeance) and echeance < aujourdhui(desk).isoformat(), 'categories': lignes,
            'suppression': 'Aucune suppression automatique : à l’échéance, AxiorHub signale ; l’administrateur décide.'}


def destinataires(desk, mid):
    """Destinataires du dossier lus dans le relevé « ce qui part » (fournisseurs d'IA) et le journal des envois ; jamais le contenu."""
    ia, services = [], []
    try:
        from .releve56121 import ensure_schema as releve_schema
        releve_schema(desk)
        for r in desk.db.execute("SELECT fournisseur, modele, COUNT(*) AS n, MAX(at) AS dernier FROM releves56121 WHERE nature='envoi' AND dossiers LIKE ? "
                                 'GROUP BY fournisseur, modele ORDER BY dernier DESC', ('%' + json.dumps(mid) + '%',)):
            ia.append({'fournisseur': r[0] or '', 'modele': r[1] or '', 'envois': r[2], 'dernier': str(r[3] or '')[:10]})
    except Exception:   # noqa: BLE001 — relevé indisponible : la vue le dit, rien n'est inventé
        pass
    try:
        from . import sorties56113 as S
        S.ensure_schema(desk)
        for r in desk.db.execute("SELECT service, COUNT(*) AS n, MAX(at) AS dernier FROM sorties56113 WHERE decision='admis' AND (','||dossiers||',') LIKE ? "
                                 'GROUP BY service ORDER BY dernier DESC', ('%,' + mid + ',%',)):
            fiche = S.INDEX.get(r[0])
            services.append({'service': r[0], 'nom': fiche[1] if fiche else r[0], 'lieu': fiche[3] if fiche else S.AVERIFIER, 'envois': r[1],
                             'dernier': str(r[2] or '')[:10]})
    except Exception:   # noqa: BLE001
        pass
    reserve = False
    try:
        from .personnes56113 import _reserves
        reserve = mid in _reserves(desk)
    except Exception:   # noqa: BLE001
        pass
    internes = ('Membres du cabinet désignés pour ce dossier réservé' if reserve else 'Membres du cabinet habilités, selon leur rôle')
    return {'internes': internes, 'reserve': reserve, 'ia': ia, 'services': services,
            'externes_necessaires': 'Juridictions, confrères, commissaires de justice et autres destinataires nécessaires au dossier (selon les actes)'}


def bases_dossier(desk, mid):
    ensure_schema(desk)
    r = desk.db.execute('SELECT * FROM rgpd_dossiers56121 WHERE dossier=?', (mid,)).fetchone()
    if not r:
        return {'dossier': mid, 'bases': list(BASES_PROPOSEES), 'sensibles': False, 'infractions': False, 'note': '', 'validee_par': '', 'validee_le': '',
                'version': 0, 'proposee': True}
    d = dict(r)
    try:
        bases = [b for b in json.loads(d['bases_json'] or '[]') if b in BASES]
    except ValueError:
        bases = []
    return {'dossier': mid, 'bases': bases, 'sensibles': bool(d['sensibles']), 'infractions': bool(d['infractions']), 'note': d['note'],
            'validee_par': d['validee_par'], 'validee_le': d['validee_le'], 'version': int(d['version']), 'proposee': False}


def registre_dossier(desk, owner, role, mid):
    _role(role)
    mid = _acces(desk, owner, role, mid)
    _refuser_loi25(desk, mid)
    presentes = categories_presentes(desk, mid)
    return {'dossier': mid, 'categories': presentes, 'bases': bases_dossier(desk, mid), 'conservation': conservation(desk, mid, presentes),
            'destinataires': destinataires(desk, mid), 'demandes': demandes(desk, dossier=mid),
            'libelles_bases': BASES}


def regler_bases(desk, owner, role, data):
    """Bases légales du dossier choisies et validées par un avocat ou l'administrateur (version, clé d'idempotence, audit)."""
    _role(role)
    _humain(owner)
    mid = _acces(desk, owner, role, data.get('dossier'))
    _refuser_loi25(desk, mid)
    actuel = bases_dossier(desk, mid)
    cle = str(data.get('cle') or '')
    if not _cle_ok(cle):
        raise Stop('rgpd56121_cle_requise')
    ligne = desk.db.execute('SELECT cle FROM rgpd_dossiers56121 WHERE dossier=?', (mid,)).fetchone()
    if ligne and ligne[0] == cle:
        return {**actuel, 'message': 'Bases légales enregistrées.'}
    try:
        if int(data.get('version') or 0) != actuel['version']:
            raise Stop('rgpd56121_version_perimee')
    except (TypeError, ValueError):
        raise Stop('rgpd56121_version_perimee') from None
    brut = data.get('bases')
    if isinstance(brut, dict):
        choisies = [k for k in BASES if brut.get(k) is True]
    else:
        choisies = [k for k in BASES if k in (brut or [])]
    if not choisies:
        raise Invalide({'bases': 'Choisissez au moins une base légale.'})
    sensibles, infractions = data.get('sensibles') is True, data.get('infractions') is True
    if sensibles and 'droits_en_justice' not in choisies:
        choisies.append('droits_en_justice')
    if infractions and 'infractions' not in choisies:
        choisies.append('infractions')
    from .pause5629 import checkpoint
    checkpoint(desk)
    desk.db.execute('INSERT INTO rgpd_dossiers56121(dossier,bases_json,sensibles,infractions,note,validee_par,validee_le,version,cle) VALUES(?,?,?,?,?,?,?,?,?) '
                    'ON CONFLICT(dossier) DO UPDATE SET bases_json=excluded.bases_json, sensibles=excluded.sensibles, infractions=excluded.infractions, '
                    'note=excluded.note, validee_par=excluded.validee_par, validee_le=excluded.validee_le, version=excluded.version, cle=excluded.cle',
                    (mid, json.dumps(choisies), int(sensibles), int(infractions), _texte(data.get('note'), 600), str(owner or '')[:120], _maintenant(),
                     actuel['version'] + 1, cle))
    desk.db.commit()
    desk.audit('rgpd56121_bases_dossier', {'dossier': mid, 'bases': choisies, 'version': actuel['version'] + 1})
    return {**bases_dossier(desk, mid), 'message': 'Bases légales du dossier validées.'}


# ------------------------------------------------------------------------------------------------ demandes des personnes
def _humain(owner):
    """Validation ou décision : une personne du cabinet, jamais l'IA ni un travail automatique."""
    o = str(owner or '').strip().lower()
    if not o or o in ('ia', 'agent', 'assistant-ia', 'automate', 'travail', 'mission') or o.startswith(('ia:', 'agent:', 'mission:')):
        raise Stop('rgpd56121_humain_requis')


def _journal(desk, demande, owner, role, action, detail=None):
    desk.db.execute('INSERT INTO rgpd_demandes56121_journal(demande,at,par,role,action,detail) VALUES(?,?,?,?,?,?)',
                    (demande, _maintenant(), str(owner or '')[:120], str(role or '')[:20], action, json.dumps(detail or {}, ensure_ascii=False, sort_keys=True)))


def journal(desk, demande):
    ensure_schema(desk)
    return [dict(r) for r in desk.db.execute('SELECT * FROM rgpd_demandes56121_journal WHERE demande=? ORDER BY id', (demande,))]


def _enrichir(desk, d, jour=None):
    jour = (jour or aujourdhui(desk)).isoformat()
    d = dict(d)
    limite = d['echeance_finale'] or d['echeance']
    d['limite'] = limite
    d['etape'] = ('repondue' if d['repondue_le'] else 'validee' if d['reponse_validee_le'] else 'preparee' if d['reponse'] else 'recue')
    d['etape_libelle'] = ETAPES[d['etape']]
    d['ouverte'] = not d['repondue_le']
    d['en_retard'] = d['ouverte'] and limite < jour
    try:
        reste = (date.fromisoformat(limite) - date.fromisoformat(jour)).days
    except ValueError:
        reste = 0
    d['jours_restants'] = reste
    d['proche'] = d['ouverte'] and 0 <= reste <= ALERTE_JOURS
    d['prolongation_possible'] = d['ouverte'] and not d['prolongee'] and d['echeance'] >= jour
    d['type_libelle'] = TYPES.get(d['type'], d['type'])
    d['mesure_libelle'] = MESURES.get(d['mesure'], d['mesure'])
    d['reponse_conforme'] = not d['reponse_validee_le'] or d['reponse_sha'] == _sha(d['reponse'])
    return d


def demandes(desk, dossier=None, ouvertes=False):
    ensure_schema(desk)
    sql, args = 'SELECT * FROM rgpd_demandes56121', []
    if dossier:
        sql += ' WHERE dossier=?'
        args.append(dossier)
    jour = aujourdhui(desk)
    out = [_enrichir(desk, r, jour) for r in desk.db.execute(sql + ' ORDER BY recue_le DESC, numero DESC', args)]
    return [d for d in out if d['ouverte']] if ouvertes else out


def demande(desk, ident):
    ensure_schema(desk)
    r = desk.db.execute('SELECT * FROM rgpd_demandes56121 WHERE id=?', (str(ident or ''),)).fetchone()
    if not r:
        raise Stop('rgpd56121_introuvable')
    return _enrichir(desk, r)


def _numero(desk):
    annee = aujourdhui(desk).year
    n = desk.db.execute('SELECT COUNT(*) FROM rgpd_demandes56121 WHERE numero LIKE ?', ('DRP-%d-%%' % annee,)).fetchone()[0]
    return 'DRP-%d-%03d' % (annee, n + 1)


def _verrou(desk, data, actuel):
    """Version attendue (409) et clé d'idempotence ; rend vrai si la même clé a déjà été appliquée (rejeu)."""
    cle = str(data.get('cle') or '')
    if not _cle_ok(cle):
        raise Stop('rgpd56121_cle_requise')
    if actuel.get('cle') == cle:
        return True
    try:
        attendue = int(data.get('version'))
    except (TypeError, ValueError):
        raise Stop('rgpd56121_version_perimee') from None
    if attendue != int(actuel['version']):
        raise Stop('rgpd56121_version_perimee')
    return False


def _maj(desk, ident, actuel, data, valeurs, owner, role, action, detail=None):
    from .pause5629 import checkpoint
    checkpoint(desk)
    valeurs = dict(valeurs, version=int(actuel['version']) + 1, cle=str(data.get('cle')), modifie_le=_maintenant())
    desk.db.execute('UPDATE rgpd_demandes56121 SET %s WHERE id=?' % ', '.join('%s=?' % k for k in valeurs), list(valeurs.values()) + [ident])
    _journal(desk, ident, owner, role, action, detail)
    desk.db.commit()
    desk.audit('rgpd56121_' + action, dict(detail or {}, id=ident, version=valeurs['version'], par=str(owner or '')[:120]))
    return demande(desk, ident)


def inscrire(desk, owner, role, data):
    """Réception d'une demande : type, date de réception, référence interne (pas le nom complet), dossier facultatif. Échéance calculée."""
    _role(role)
    ensure_schema(desk)
    err = {}
    type_ = str(data.get('type') or '')
    if type_ not in TYPES:
        err['type'] = 'Choisissez le type de demande.'
    recue = _jour(data.get('recue_le'))
    if not recue:
        err['recue_le'] = 'Date de réception au format AAAA-MM-JJ.'
    elif recue > aujourdhui(desk).isoformat():
        err['recue_le'] = 'La date de réception ne peut pas être dans le futur.'
    reference = _texte(data.get('reference'), 160)
    if not reference:
        err['reference'] = 'Indiquez une référence interne (évitez le nom complet de la personne).'
    canal = str(data.get('canal') or 'courriel')
    if canal not in CANAUX:
        err['canal'] = 'Canal inconnu.'
    dossier = str(data.get('dossier') or '').strip()
    if dossier:
        try:
            dossier = _acces(desk, owner, role, dossier)
        except Stop:
            err['dossier'] = 'Dossier introuvable ou réservé.'
    if err:
        raise Invalide(err)
    _refuser_loi25(desk, dossier)
    cle = str(data.get('cle') or '')
    if not _cle_ok(cle):
        raise Stop('rgpd56121_cle_requise')
    deja = desk.db.execute('SELECT id FROM rgpd_demandes56121 WHERE cle=? AND version=1', (cle,)).fetchone()
    if deja:
        return {**demande(desk, deja[0]), 'message': 'Demande déjà inscrite.'}
    from .pause5629 import checkpoint
    checkpoint(desk)
    ident = 'drp-' + secrets.token_hex(8)
    echeance = ajouter_mois(date.fromisoformat(recue), MOIS_DELAI).isoformat()
    numero = _numero(desk)
    desk.db.execute('INSERT INTO rgpd_demandes56121(id,numero,type,reference,dossier,canal,recue_le,echeance,version,cle,saisi_par,saisi_le,modifie_le) '
                    'VALUES(?,?,?,?,?,?,?,?,1,?,?,?,?)', (ident, numero, type_, reference, dossier, canal, recue, echeance, cle, str(owner or '')[:120],
                                                         _maintenant(), _maintenant()))
    _journal(desk, ident, owner, role, 'reception', {'type': type_, 'echeance': echeance})
    desk.db.commit()
    desk.audit('rgpd56121_reception', {'id': ident, 'type': type_, 'echeance': echeance})
    return {**demande(desk, ident), 'message': 'Demande %s inscrite : réponse attendue au plus tard le %s (un mois).' % (numero, echeance)}


def prolonger(desk, owner, role, data):
    """Prolongation de deux mois : motif écrit et date d'information de la personne, décidées dans le premier mois."""
    _role(role)
    actuel = demande(desk, data.get('id'))
    if _verrou(desk, data, actuel):
        return actuel
    if actuel['repondue_le']:
        raise Stop('rgpd56121_deja_repondue')
    if actuel['prolongee']:
        raise Stop('rgpd56121_deja_prolongee')
    jour = aujourdhui(desk).isoformat()
    if actuel['echeance'] < jour:
        raise Stop('rgpd56121_prolongation_tardive')
    err = {}
    motif = _texte(data.get('motif'), 600)
    if not motif:
        err['motif'] = 'Indiquez les motifs (complexité, nombre de demandes) : ils sont communiqués à la personne.'
    informee = _jour(data.get('informee_le'))
    if not informee:
        err['informee_le'] = 'Date d’information de la personne au format AAAA-MM-JJ.'
    elif informee > actuel['echeance']:
        err['informee_le'] = 'La personne doit être informée dans le premier mois (au plus tard le %s).' % actuel['echeance']
    if err:
        raise Invalide(err)
    finale = ajouter_mois(date.fromisoformat(actuel['recue_le']), MOIS_DELAI + MOIS_PROLONGATION).isoformat()
    out = _maj(desk, actuel['id'], actuel, data, {'prolongee': 1, 'echeance_finale': finale, 'motif_prolongation': motif, 'prolongation_informee_le': informee},
               owner, role, 'prolongation', {'echeance_finale': finale})
    return {**out, 'message': 'Délai prolongé de deux mois : réponse au plus tard le %s.' % finale}


def projet(desk, d):
    """Projet de réponse (modèle par type, à relire et compléter par l'avocat ; aucun texte de loi recopié)."""
    return MODELES[d['type']].format(numero=d['numero'], recue=_date_fr(d['recue_le']))


def preparer_reponse(desk, owner, role, data):
    """Enregistre la réponse préparée (texte saisi, ou projet du modèle si vide). Une réponse validée ne se modifie plus."""
    _role(role)
    actuel = demande(desk, data.get('id'))
    if _verrou(desk, data, actuel):
        return actuel
    if actuel['repondue_le']:
        raise Stop('rgpd56121_deja_repondue')
    if actuel['reponse_validee_le']:
        raise Stop('rgpd56121_reponse_validee')
    texte = _texte(data.get('reponse'), 20000) if data.get('reponse') is not None else ''
    if not texte:
        texte = projet(desk, actuel)
    out = _maj(desk, actuel['id'], actuel, data, {'reponse': texte, 'reponse_preparee_par': str(owner or '')[:120], 'reponse_preparee_le': _maintenant()},
               owner, role, 'reponse_preparee', {'caracteres': len(texte)})
    return {**out, 'message': 'Réponse préparée : à relire, puis à valider par un avocat ou l’administrateur.'}


def valider_reponse(desk, owner, role, data):
    """Validation par une personne (avocat ou administrateur) du texte EXACT affiché (empreinte) ; le texte est alors figé."""
    _role(role)
    _humain(owner)
    actuel = demande(desk, data.get('id'))
    if _verrou(desk, data, actuel):
        return actuel
    if actuel['repondue_le']:
        raise Stop('rgpd56121_deja_repondue')
    if not actuel['reponse']:
        raise Stop('rgpd56121_reponse_non_preparee')
    if actuel['reponse_validee_le']:
        raise Stop('rgpd56121_reponse_validee')
    if str(data.get('empreinte') or '') != _sha(actuel['reponse']):
        raise Stop('rgpd56121_reponse_modifiee')
    out = _maj(desk, actuel['id'], actuel, data, {'reponse_sha': _sha(actuel['reponse']), 'reponse_validee_par': str(owner or '')[:120],
                                                  'reponse_validee_le': _maintenant()}, owner, role, 'reponse_validee', {'empreinte': _sha(actuel['reponse'])[:16]})
    return {**out, 'message': 'Réponse validée. Envoyez-la à la personne, puis notez la date d’envoi.'}


def reprendre_reponse(desk, owner, role, data):
    _role(role)
    actuel = demande(desk, data.get('id'))
    if _verrou(desk, data, actuel):
        return actuel
    if actuel['repondue_le']:
        raise Stop('rgpd56121_deja_repondue')
    out = _maj(desk, actuel['id'], actuel, data, {'reponse_sha': '', 'reponse_validee_par': '', 'reponse_validee_le': ''}, owner, role, 'reponse_reprise')
    return {**out, 'message': 'Validation retirée : la réponse peut être modifiée.'}


def noter_envoi(desk, owner, role, data):
    _role(role)
    _humain(owner)
    actuel = demande(desk, data.get('id'))
    if _verrou(desk, data, actuel):
        return actuel
    if actuel['repondue_le']:
        raise Stop('rgpd56121_deja_repondue')
    if not actuel['reponse_validee_le'] or not actuel['reponse_conforme']:
        raise Stop('rgpd56121_reponse_non_validee')
    envoi = _jour(data.get('repondue_le'))
    if not envoi:
        raise Invalide({'repondue_le': 'Date d’envoi au format AAAA-MM-JJ.'})
    if envoi > aujourdhui(desk).isoformat():
        raise Invalide({'repondue_le': 'La date d’envoi ne peut pas être dans le futur.'})
    hors_delai = envoi > actuel['limite']
    out = _maj(desk, actuel['id'], actuel, data, {'repondue_le': envoi}, owner, role, 'reponse_envoyee', {'hors_delai': hors_delai})
    return {**out, 'message': 'Réponse notée comme envoyée le %s%s.' % (envoi, ' (après l’échéance du %s)' % actuel['limite'] if hors_delai else '')}


def exporter(desk, owner, role, data):
    """Export des données de la personne par « Données d'une personne » (administrateur) ; les termes ne sont pas gardés ici."""
    _role(role, admin=True)
    actuel = demande(desk, data.get('id'))
    if _verrou(desk, data, actuel):
        return actuel
    from . import personnes56113 as P
    res = P.exporter(desk, (owner, role), {'termes': data.get('termes'), 'modules': data.get('modules') or []})
    out = _maj(desk, actuel['id'], actuel, data, {'export_id': res['id'], 'export_le': _maintenant()}, owner, role, 'export',
               {'octets': res['taille'], 'partiel': res['partiel']})
    return {**out, 'url': res['url'], 'export': {'id': res['id'], 'taille': res['taille'], 'partiel': res['partiel']},
            'message': 'Export prêt (archive ZIP) : téléchargez-le et joignez-le à la réponse.'}


def proposer_effacement(desk, owner, role, data, par_ia=False):
    """Effacement PROPOSÉ (par une personne ou par l'IA) : rien n'est effacé ; l'administrateur décidera."""
    if not par_ia:
        _role(role)
    actuel = demande(desk, data.get('id'))
    if not par_ia and _verrou(desk, data, actuel):
        return actuel
    if actuel['type'] != 'effacement':
        raise Stop('rgpd56121_mesure_impossible')
    if actuel['mesure'] in ('acceptee', 'refusee', 'executee'):
        raise Stop('rgpd56121_mesure_deja_decidee')
    if par_ia:
        data = {'cle': 'ia-' + secrets.token_hex(8), 'version': actuel['version'], 'motif': data.get('motif')}
    out = _maj(desk, actuel['id'], actuel, data, {'mesure': 'proposee', 'mesure_proposee_par': 'IA (proposition)' if par_ia else str(owner or '')[:120],
                                                  'mesure_proposee_le': _maintenant(), 'mesure_motif': _texte(data.get('motif'), 600)},
               'ia' if par_ia else owner, 'ia' if par_ia else role, 'effacement_propose', {'par_ia': par_ia})
    return {**out, 'message': 'Effacement proposé : rien n’est effacé. L’administrateur décide, puis exécute lui-même dans « Données d’une personne ».'}


def proposer_effacement_ia(desk, ident, motif=''):
    """Point d'entrée de l'IA : une proposition seulement, jamais une décision ni une exécution."""
    return proposer_effacement(desk, 'ia', 'ia', {'id': ident, 'motif': motif}, par_ia=True)


def decider(desk, owner, role, data):
    """Décision de l'administrateur sur l'effacement proposé (ou sur l'opposition) : accepter, ou refuser avec un motif écrit."""
    _role(role, admin=True)
    _humain(owner)
    actuel = demande(desk, data.get('id'))
    if _verrou(desk, data, actuel):
        return actuel
    choix = str(data.get('decision') or '')
    if choix not in ('acceptee', 'refusee'):
        raise Invalide({'decision': 'Choisissez « Accepter » ou « Refuser ».'})
    if actuel['type'] == 'effacement':
        if actuel['mesure'] != 'proposee':
            raise Stop('rgpd56121_mesure_deja_decidee' if actuel['mesure'] else 'rgpd56121_mesure_absente')
    elif actuel['type'] == 'opposition':
        if actuel['mesure'] in ('acceptee', 'refusee'):
            raise Stop('rgpd56121_mesure_deja_decidee')
    else:
        raise Stop('rgpd56121_mesure_impossible')
    motif = _texte(data.get('motif'), 800)
    if choix == 'refusee' and not motif:
        raise Stop('rgpd56121_motif_requis')
    out = _maj(desk, actuel['id'], actuel, data, {'mesure': choix, 'mesure_decidee_par': str(owner or '')[:120], 'mesure_decidee_le': _maintenant(),
                                                  'mesure_decision_motif': motif}, owner, role, 'decision', {'decision': choix, 'type': actuel['type']})
    if choix == 'acceptee' and actuel['type'] == 'effacement':
        message = 'Effacement accepté. Exécutez-le vous-même dans « Données d’une personne » (aperçu, puis confirmation), puis reliez-le ici.'
    elif choix == 'acceptee':
        message = 'Opposition acceptée : le traitement concerné est à cesser ; notez-le dans la réponse.'
    else:
        message = 'Refus enregistré avec son motif.'
    return {**out, 'message': message}


def noter_execution(desk, owner, role, data):
    """Relie à la demande l'effacement (ou l'anonymisation) que l'administrateur a lui-même exécuté dans « Données d'une personne »."""
    _role(role, admin=True)
    _humain(owner)
    actuel = demande(desk, data.get('id'))
    if _verrou(desk, data, actuel):
        return actuel
    if actuel['type'] != 'effacement' or actuel['mesure'] != 'acceptee':
        raise Stop('rgpd56121_mesure_non_acceptee')
    from . import personnes56113 as P
    desk.db.execute(P.SCHEMA)
    r = desk.db.execute("SELECT id, at FROM personnes56113_demandes WHERE type IN ('effacer','anonymiser') AND statut='fait' AND par=? AND at>=? "
                        'ORDER BY id DESC LIMIT 1', (str(owner or '')[:120], actuel['mesure_decidee_le'])).fetchone()
    if not r:
        raise Stop('rgpd56121_execution_introuvable')
    out = _maj(desk, actuel['id'], actuel, data, {'mesure': 'executee', 'mesure_executee_le': str(r[1]), 'mesure_journal': int(r[0])}, owner, role,
               'effacement_execute', {'journal_personnes': int(r[0])})
    return {**out, 'message': 'Exécution reliée à la demande (journal de « Données d’une personne » n° %d).' % int(r[0])}


def a_faire(desk):
    """Demandes ouvertes en retard ou proches de l'échéance (rappel), et effacements proposés en attente de l'administrateur."""
    out = []
    try:
        for d in demandes(desk, ouvertes=True):
            if d['en_retard']:
                out.append('Demande %s : échéance du %s dépassée.' % (d['numero'], d['limite']))
            elif d['proche']:
                out.append('Demande %s : réponse attendue au plus tard le %s.' % (d['numero'], d['limite']))
            if d['mesure'] == 'proposee':
                out.append('Demande %s : effacement proposé, décision de l’administrateur attendue.' % d['numero'])
    except Exception:   # noqa: BLE001 — un rappel ne bloque jamais une page
        return []
    return out


# ------------------------------------------------------------------------------------------------ affichage
def _date_fr(iso):
    try:
        j = date.fromisoformat(str(iso)[:10])
    except ValueError:
        return str(iso or '')
    mois = ('janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août', 'septembre', 'octobre', 'novembre', 'décembre')
    return '%d %s %d' % (j.day, mois[j.month - 1], j.year)


def _form(action, corps, bouton, version=0, cache='', classe='', apres='recharger'):
    return ('<form class="d97-form d98-form rg121-form %s" data-d97-api="%s%s" data-d97-apres="%s" novalidate>'
            '<input type="hidden" name="cle" value="%s"><input type="hidden" name="version" value="%d">%s%s'
            '<div class="d98-actions"><button class="ax-btn" type="submit">%s</button><span class="d97-statut" role="status" aria-live="polite"></span></div></form>') % (
        e(classe, quote=True), e(PREFIXE, quote=True), e(action, quote=True), e(apres, quote=True), secrets.token_hex(12), version, cache, corps, e(bouton))


def _cache(nom, valeur):
    return '<input type="hidden" name="%s" value="%s">' % (e(nom, quote=True), e(str(valeur), quote=True))


def _champ(lib, nom, valeur='', aide='', maxi=300, zone=False, date_=False, lignes=3):
    aide_html = '<span class="rg121-aide">%s</span>' % e(aide) if aide else ''
    if zone:
        controle = '<textarea name="%s" maxlength="%d" rows="%d">%s</textarea>' % (e(nom, quote=True), maxi, lignes, e(valeur))
    else:
        controle = '<input type="text" name="%s" value="%s" maxlength="%d"%s>' % (
            e(nom, quote=True), e(valeur, quote=True), maxi, ' inputmode="numeric" placeholder="AAAA-MM-JJ" pattern="\\d{4}-\\d{2}-\\d{2}"' if date_ else '')
    return '<label class="d98-champ rg121-champ">%s%s%s<span class="d97-erreur" data-erreur="%s" role="alert"></span></label>' % (
        e(lib), aide_html, controle, e(nom, quote=True))


def _select(lib, nom, valeurs, actuel=''):
    opts = ''.join('<option value="%s"%s>%s</option>' % (e(k, quote=True), ' selected' if k == actuel else '', e(v)) for k, v in valeurs.items())
    return '<label class="d98-champ rg121-champ">%s<select name="%s">%s</select><span class="d97-erreur" data-erreur="%s" role="alert"></span></label>' % (
        e(lib), e(nom, quote=True), opts, e(nom, quote=True))


def _feuille(prefix):
    try:
        from .shell501 import BUNDLE
        if 'v56121-rgpd.css' in BUNDLE:
            return ''
    except Exception:   # noqa: BLE001
        pass
    return '<link rel="stylesheet" href="%s/static/v56121-rgpd.css">' % e(prefix, quote=True)


def bloc_dossier(desk, prefix, m, acteur=None):
    """Résumé dans l'onglet Gestion du dossier (avocat et administrateur) ; lien vers le registre complet."""
    if acteur is None:
        from .membres5650 import current_author, viewer_role
        acteur = (current_author() or 'cabinet', viewer_role())
    if acteur[1] not in ROLES:
        return ''
    mid = str(m.get('id') if isinstance(m, dict) else m)
    if droit_du(desk, mid) == 'CA-QC':
        return renvoi_loi25_html(desk, prefix, mid)
    presentes = categories_presentes(desk, mid)
    cons = conservation(desk, mid, presentes)
    dest = destinataires(desk, mid)
    ouvertes = [d for d in demandes(desk, dossier=mid) if d['ouverte']]
    ia = ', '.join(sorted({x['fournisseur'] for x in dest['ia'] if x['fournisseur']})) or 'aucun envoi relevé'
    return ('<section class="d97-section rg121-bloc" id="rg121-dossier" data-rg121-dossier="%s"><h2>Registre RGPD du dossier</h2>'
            '<p>%d catégorie(s) de données présentes ; échéance de conservation : <strong data-rg121-echeance>%s</strong> ; fournisseurs d’IA : %s ; '
            '%d demande(s) de personne en cours.</p><p><a class="ax-btn ghost" href="%s">Ouvrir le registre du dossier</a></p></section>') % (
        e(mid, quote=True), len(presentes), e(_date_fr(cons['echeance']) if cons['echeance'] else 'non calculée (aucune activité relevée)'), e(ia),
        len(ouvertes), e(prefix + PAGE_REGISTRE + '?' + urlencode({'dossier': mid}), quote=True))


def _table(entetes, lignes, legende, attr=''):
    if not lignes:
        return ''
    return ('<div class="rg121-table"><table%s><caption>%s</caption><thead><tr>%s</tr></thead><tbody>%s</tbody></table></div>') % (
        attr, e(legende), ''.join('<th scope="col">%s</th>' % e(t) for t in entetes),
        ''.join('<tr>%s</tr>' % ''.join('<td>%s</td>' % c for c in l) for l in lignes))


def registre_html(desk, prefix, owner, role, args):
    _role(role)
    mid = str((args or {}).get('dossier') or '')
    if not mid:
        return ('<section class="rg121" aria-labelledby="rg121-titre"><h1 id="rg121-titre">Registre RGPD du dossier</h1>'
                '<p>Ouvrez ce registre depuis l’onglet Gestion d’un dossier.</p><p><a href="%s">Demandes des personnes</a></p>%s</section>') % (
            e(prefix + PAGE_DEMANDES, quote=True), _feuille(prefix))
    mid_vu = _acces(desk, owner, role, mid)
    if droit_du(desk, mid_vu) == 'CA-QC':
        return ('<section class="rg121" aria-labelledby="rg121-titre"><h1 id="rg121-titre">Renseignements personnels du dossier %s</h1>%s'
                '<p><a class="ax-btn ghost" href="%s">Retour au dossier</a></p>%s</section>') % (
            e(mid_vu), renvoi_loi25_html(desk, prefix, mid_vu, 'h2'), e(prefix + '/dossier?' + urlencode({'id': mid_vu, 'vue': 'gestion'}), quote=True),
            _feuille(prefix))
    r = registre_dossier(desk, owner, role, mid)
    mid = r['dossier']
    cats = _table(('Catégorie', 'Lignes rattachées au dossier'), [(e(v['libelle']), '<span data-rg121-cat="%s">%d</span>' % (e(k, quote=True), v['nombre']))
                                                                  for k, v in sorted(r['categories'].items(), key=lambda x: x[1]['libelle'])],
                  'Catégories de données présentes (nombres seulement)') or '<p class="ax-muted">Aucune donnée rattachée à ce dossier dans la base du cabinet.</p>'
    b = r['bases']
    etat_bases = ('<p class="rg121-proposee" data-rg121-bases="proposee">Bases proposées, à valider par l’avocat.</p>' if b['proposee'] else
                  '<p data-rg121-bases="validee">Validées par %s le %s.</p>' % (e(b['validee_par']), e(_date_fr(b['validee_le']))))
    cases = ''.join('<label class="rg121-case"><input type="checkbox" name="bases.%s"%s> <span>%s</span></label>' % (
        e(k, quote=True), ' checked' if k in b['bases'] else '', e(v)) for k, v in BASES.items())
    bases = etat_bases + '<ul class="rg121-bases">%s</ul>' % ''.join('<li>%s</li>' % e(BASES[k]) for k in b['bases'])
    bases += '<details class="rg121-sous"><summary>Choisir et valider les bases légales</summary>%s</details>' % _form(
        'bases', _cache('dossier', mid) + '<fieldset class="rg121-groupe"><legend>Bases légales</legend>%s<span class="d97-erreur" data-erreur="bases" role="alert"></span></fieldset>' % cases
        + '<label class="rg121-case"><input type="checkbox" name="sensibles"%s> <span>Le dossier contient des données sensibles (santé, opinions…)</span></label>' % (' checked' if b['sensibles'] else '')
        + '<label class="rg121-case"><input type="checkbox" name="infractions"%s> <span>Le dossier contient des données relatives aux infractions</span></label>' % (' checked' if b['infractions'] else '')
        + _champ('Note', 'note', b['note'], maxi=600, zone=True), 'Valider les bases légales', b['version'])
    c = r['conservation']
    cons = ('<p>Dernière activité : <strong>%s</strong> ; durée « Dossiers et leurs pièces » : %s ; échéance : <strong data-rg121-echeance>%s</strong>%s.</p>'
            '<p class="ax-muted">%s Durées réglées dans <a href="%s">Données et conservation</a>.</p>') % (
        e(_date_fr(c['derniere_activite']) if c['derniere_activite'] else 'non relevée'), e(c['duree_dossier_texte']),
        e(_date_fr(c['echeance']) if c['echeance'] else 'non calculée'), ' — <span class="rg121-retard">dépassée, à examiner</span>' if c['echeance_depassee'] else '',
        e(c['suppression']), e(prefix + '/parametres?rubrique=donnees', quote=True))
    cons += _table(('Catégorie de durée', 'Durée', 'Éléments du dossier déjà échus'), [
        (e(x['libelle']), e(x['duree_texte']), '<span data-rg121-echus="%s">%d</span>' % (e(x['categorie'], quote=True), x['echus'])) for x in c['categories']],
        'Durées appliquées')
    d = r['destinataires']
    dest = '<ul class="rg121-dest"><li>%s</li><li>%s</li></ul>' % (e(d['internes']), e(d['externes_necessaires']))
    dest += _table(('Fournisseur d’IA', 'Modèle', 'Envois', 'Dernier envoi'), [
        ('<span data-rg121-ia="%s">%s</span>' % (e(x['fournisseur'], quote=True), e(x['fournisseur'])), e(x['modele'] or '—'), str(x['envois']), e(x['dernier']))
        for x in d['ia']], 'Fournisseurs d’IA (relevé « ce qui part » : texte masqué avant l’envoi)') or \
        '<p class="ax-muted" data-rg121-aucune-ia>Aucun envoi à une IA externe relevé pour ce dossier.</p>'
    dest += _table(('Service', 'Lieu', 'Envois', 'Dernier envoi'), [(e(x['nom']), e(x['lieu']), str(x['envois']), e(x['dernier'])) for x in d['services']],
                   'Autres services externes (journal des envois)')
    dem = _liste_demandes_html(prefix, r['demandes']) or '<p class="ax-muted">Aucune demande de personne rattachée à ce dossier.</p>'
    return ('<section class="rg121" aria-labelledby="rg121-titre" data-rg121-registre="%s"><h1 id="rg121-titre">Registre RGPD du dossier %s</h1>'
            '<p class="ax-muted">Vue du registre des traitements du cabinet depuis ce dossier. Aide à l’organisation : le cabinet, responsable du traitement, '
            'valide les bases légales et les durées. Aucune suppression n’est faite depuis cette page.</p>%s'
            '<h2>Catégories de données</h2>%s<h2>Base légale</h2>%s<h2>Conservation</h2>%s<h2>Destinataires</h2>%s'
            '<h2>Demandes des personnes</h2>%s<p><a class="ax-btn ghost" href="%s">Inscrire une demande pour ce dossier</a> '
            '<a class="ax-btn ghost" href="%s">Retour au dossier</a></p>%s</section>') % (
        e(mid, quote=True), e(mid), _note_autre_droit(droit_du(desk, mid)), cats, bases, cons, dest, dem, e(prefix + PAGE_DEMANDES + '?' + urlencode({'dossier': mid}), quote=True),
        e(prefix + '/dossier?' + urlencode({'id': mid, 'vue': 'gestion'}), quote=True), _feuille(prefix))


def _liste_demandes_html(prefix, liste):
    lignes = []
    for d in liste:
        statut = d['etape_libelle']
        if d['en_retard']:
            statut += ' — en retard'
        elif d['proche']:
            statut += ' — échéance proche'
        lignes.append(('<a href="%s">%s</a>' % (e(prefix + PAGE_DEMANDES + '?' + urlencode({'id': d['id']}), quote=True), e(d['numero'])), e(d['type_libelle']),
                       e(d['reference']), e(_date_fr(d['recue_le'])),
                       '<span data-rg121-limite="%s"%s>%s%s</span>' % (e(d['limite'], quote=True), ' class="rg121-retard"' if d['en_retard'] else '',
                                                                      e(_date_fr(d['limite'])), ' (prolongée)' if d['prolongee'] else ''),
                       '<span data-rg121-etape="%s">%s</span>' % (e(d['etape'], quote=True), e(statut))))
    return _table(('Numéro', 'Type', 'Référence', 'Reçue le', 'Réponse au plus tard', 'État'), lignes, 'Demandes des personnes')


def demandes_html(desk, prefix, owner, role, args):
    _role(role)
    args = args or {}
    if args.get('id'):
        return demande_html(desk, prefix, owner, role, str(args['id']))
    dossier = str(args.get('dossier') or '')
    if dossier:
        try:
            dossier = _acces(desk, owner, role, dossier)
        except Stop:
            dossier = ''
    droit = droit_du(desk, dossier)
    if droit == 'CA-QC':
        bandeau = renvoi_loi25_html(desk, prefix, dossier, 'h2') if dossier else (
            '<p class="rg121-loi25" role="note" data-rg121-loi25="cabinet">Cabinet de droit québécois et canadien : les demandes relevant de la Loi 25 '
            '(réponse dans les %d jours) se suivent dans <a href="%s">Paramètres › Cabinet › Confidentialité</a>. Cette page reste pour les demandes '
            'relevant du RGPD (activité dans l’Union européenne).</p>') % (_delai_loi25(), e(prefix + LIEN_LOI25, quote=True))
    else:
        bandeau = _note_autre_droit(droit)
    rappels = a_faire(desk)
    rap = ('<div class="rg121-rappels" role="status" data-rg121-a-faire="%d"><h2>À traiter</h2><ul>%s</ul></div>' % (
        len(rappels), ''.join('<li>%s</li>' % e(x) for x in rappels))) if rappels else ''
    form = _form('inscrire', _select('Type de demande', 'type', {'': 'Choisir…', **TYPES}) + _champ('Reçue le', 'recue_le', aujourdhui(desk).isoformat(), maxi=10, date_=True)
                 + _select('Canal', 'canal', CANAUX, 'courriel')
                 + _champ('Référence interne', 'reference', '', 'Évitez le nom complet ; la personne se retrouve par « Données d’une personne ».', maxi=160)
                 + _champ('Dossier (facultatif)', 'dossier', dossier, maxi=80), 'Inscrire la demande', 0, '', 'rg121-inscrire', 'recharger')
    return ('<section class="rg121" aria-labelledby="rg121-titre"><h1 id="rg121-titre">Demandes des personnes</h1>'
            '<p>Accès, rectification, effacement, opposition : réception, délai d’un mois suivi (prolongation possible signalée), réponse préparée puis validée '
            'par un avocat ou l’administrateur, export des données de la personne. Aucune suppression sans décision de l’administrateur.</p>'
            '<p class="ax-muted rg121-source">%s</p>%s%s<h2>Inscrire une demande reçue</h2>%s<h2>Demandes</h2>%s'
            '<p><a href="%s">Données d’une personne</a> (recherche, export, effacement par l’administrateur)</p>%s</section>') % (
        e(SOURCE_DELAI), bandeau, rap, form, _liste_demandes_html(prefix, demandes(desk)) or '<p class="ax-muted" data-rg121-aucune>Aucune demande inscrite.</p>',
        e(prefix + '/donnees-personne', quote=True), _feuille(prefix))


def demande_html(desk, prefix, owner, role, ident):
    d = demande(desk, ident)
    admin = role == 'administrateur'
    v = d['version']
    cache = _cache('id', d['id'])
    entete = ('<dl class="rg121-resume"><div><dt>Type</dt><dd>%s</dd></div><div><dt>Référence</dt><dd>%s</dd></div><div><dt>Reçue le</dt><dd>%s</dd></div>'
              '<div><dt>Réponse au plus tard</dt><dd data-rg121-limite="%s"%s>%s</dd></div><div><dt>État</dt><dd data-rg121-etape="%s">%s</dd></div>%s</dl>') % (
        e(d['type_libelle']), e(d['reference']), e(_date_fr(d['recue_le'])), e(d['limite'], quote=True), ' class="rg121-retard"' if d['en_retard'] else '',
        e(_date_fr(d['limite']) + (' — en retard' if d['en_retard'] else '')), e(d['etape'], quote=True), e(d['etape_libelle']),
        ('<div><dt>Dossier</dt><dd><a href="%s">%s</a></dd></div>' % (e(prefix + PAGE_REGISTRE + '?' + urlencode({'dossier': d['dossier']}), quote=True), e(d['dossier'])))
        if d['dossier'] else '')
    blocs = []
    # délai
    if d['prolongee']:
        blocs.append('<p data-rg121-prolongee>Délai prolongé jusqu’au %s (personne informée le %s). Motifs : %s</p>' % (
            e(_date_fr(d['echeance_finale'])), e(_date_fr(d['prolongation_informee_le'])), e(d['motif_prolongation'])))
    elif d['prolongation_possible']:
        blocs.append('<details class="rg121-sous" data-rg121-prolongation-possible><summary>Prolongation possible de deux mois (à décider avant le %s)</summary>%s</details>' % (
            e(_date_fr(d['echeance'])), _form('prolonger', _champ('Motifs (complexité, nombre de demandes)', 'motif', '', maxi=600, zone=True)
                                              + _champ('Personne informée le', 'informee_le', aujourdhui(desk).isoformat(), maxi=10, date_=True),
                                              'Prolonger le délai', v, cache)))
    # réponse
    if d['repondue_le']:
        blocs.append('<p data-rg121-envoyee>Réponse envoyée le %s.</p><pre class="rg121-reponse">%s</pre>' % (e(_date_fr(d['repondue_le'])), e(d['reponse'])))
    elif d['reponse_validee_le']:
        blocs.append(('<p data-rg121-validee>Réponse validée par %s le %s (empreinte %s).</p><pre class="rg121-reponse">%s</pre>' % (
            e(d['reponse_validee_par']), e(_date_fr(d['reponse_validee_le'])), e(d['reponse_sha'][:16]), e(d['reponse'])))
            + _form('envoyee', _champ('Envoyée le', 'repondue_le', aujourdhui(desk).isoformat(), maxi=10, date_=True), 'Noter l’envoi', v, cache)
            + _form('reprendre', '', 'Reprendre la réponse', v, cache, 'rg121-secondaire'))
    else:
        texte = d['reponse'] or projet(desk, d)
        blocs.append(_form('reponse', _champ('Réponse (projet à relire et compléter)', 'reponse', texte, maxi=20000, zone=True, lignes=12),
                           'Enregistrer la réponse préparée', v, cache))
        if d['reponse']:
            blocs.append(_form('valider', _cache('empreinte', _sha(d['reponse'])), 'Valider la réponse enregistrée', v, cache, 'rg121-valider'))
    # export
    if admin:
        blocs.append('<details class="rg121-sous"><summary>Exporter les données de la personne</summary><p class="ax-muted">Les termes servent à la recherche '
                     'dans « Données d’une personne » ; ils ne sont pas gardés avec la demande.%s</p>%s</details>' % (
                         (' Dernier export : %s.' % e(_date_fr(d['export_le']))) if d['export_le'] else '',
                         _form('exporter', _champ('Personne : nom, adresse, téléphone ou référence (un terme par ligne)', 'termes', '', maxi=700, zone=True),
                               'Préparer l’export', v, cache, '', 'ouvrir')))
    # effacement / opposition
    if d['type'] == 'effacement':
        mes = '<p data-rg121-mesure="%s">%s</p>' % (e(d['mesure'] or 'aucune', quote=True), e(d['mesure_libelle'] or 'Aucun effacement proposé.'))
        if d['mesure_motif']:
            mes += '<p class="ax-muted">Motif de la proposition (%s) : %s</p>' % (e(d['mesure_proposee_par']), e(d['mesure_motif']))
        if d['mesure_decision_motif']:
            mes += '<p class="ax-muted">Motif de la décision : %s</p>' % e(d['mesure_decision_motif'])
        if not d['mesure']:
            mes += _form('proposer', _champ('Motif', 'motif', '', maxi=600, zone=True), 'Proposer l’effacement', v, cache)
        if d['mesure'] == 'proposee' and admin:
            mes += _form('decider', _select('Décision', 'decision', {'': 'Choisir…', 'acceptee': 'Accepter', 'refusee': 'Refuser'})
                         + _champ('Motif (obligatoire en cas de refus)', 'motif', '', ' '.join(REFUS_EFFACEMENT), maxi=800, zone=True), 'Enregistrer la décision', v, cache)
        if d['mesure'] == 'acceptee' and admin:
            mes += ('<p>Exécutez l’effacement dans <a href="%s">Données d’une personne</a> (aperçu, puis confirmation), puis :</p>%s') % (
                e(prefix + '/donnees-personne', quote=True), _form('execution', '', 'Relier l’exécution à la demande', v, cache))
        if d['mesure'] == 'executee':
            mes += '<p data-rg121-executee>Exécuté le %s (journal de « Données d’une personne » n° %s).</p>' % (e(_date_fr(d['mesure_executee_le'])), e(str(d['mesure_journal'])))
        blocs.append('<h2>Effacement</h2>' + mes)
    if d['type'] == 'opposition':
        mes = '<p data-rg121-mesure="%s">%s</p>' % (e(d['mesure'] or 'aucune', quote=True), e({'acceptee': 'Opposition acceptée', 'refusee': 'Opposition refusée (motif écrit)'}.get(d['mesure'], 'Décision de l’administrateur attendue')))
        if admin and d['mesure'] not in ('acceptee', 'refusee'):
            mes += _form('decider', _select('Décision', 'decision', {'': 'Choisir…', 'acceptee': 'Accepter', 'refusee': 'Refuser'})
                         + _champ('Motif (obligatoire en cas de refus)', 'motif', '', maxi=800, zone=True), 'Enregistrer la décision', v, cache)
        blocs.append('<h2>Opposition</h2>' + mes)
    hist = ''.join('<li>%s · %s · %s</li>' % (e(str(x['at'])[:16].replace('T', ' ')), e(x['action']), e(x['par'])) for x in journal(desk, d['id']))
    return ('<section class="rg121" aria-labelledby="rg121-titre" data-rg121-demande="%s"><h1 id="rg121-titre">Demande %s</h1>%s'
            '<p class="ax-muted rg121-source">%s</p>%s<details class="rg121-sous"><summary>Historique</summary><ul class="rg121-historique">%s</ul></details>'
            '<p><a href="%s">← Toutes les demandes</a></p>%s</section>') % (
        e(d['id'], quote=True), e(d['numero']), entete, e(SOURCE_DELAI), ''.join(blocs), hist, e(prefix + PAGE_DEMANDES, quote=True), _feuille(prefix))


def carte_html(desk, prefix):
    """Carte de la rubrique « Données et conservation » (point d'extension ``donnees_extensions56113`` ; administrateur déjà vérifié)."""
    ouvertes = demandes(desk, ouvertes=True)
    retard = sum(1 for d in ouvertes if d['en_retard'])
    return ('<section class="ax-card" id="rg121-carte"><h2>Demandes des personnes</h2><p>Accès, rectification, effacement, opposition : délai d’un '
            'mois suivi, réponse validée par un avocat ou l’administrateur. <span data-rg121-ouvertes="%d">%d demande(s) en cours</span>%s.</p>'
            '<p><a class="ax-btn ghost" href="%s">Ouvrir « Demandes des personnes »</a></p></section>') % (
        len(ouvertes), len(ouvertes), (', dont %d en retard' % retard) if retard else '', e(prefix + PAGE_DEMANDES, quote=True))


def page(desk, auth, prefix, env, args, path):
    """Rendu des pages ``/registre-rgpd`` et ``/demandes-personnes`` (avocat et administrateur)."""
    from .web567 import actor
    owner, role = actor(env)
    if role not in ROLES:
        raise Stop('rgpd56121_role')
    if path == PAGE_REGISTRE:
        return registre_html(desk, prefix, owner, role, args)
    return demandes_html(desk, prefix, owner, role, args)


# ------------------------------------------------------------------------------------------------ routes
LECTURES = ('dossier', 'demandes', 'demande')
ECRITURES = {'inscrire': inscrire, 'prolonger': prolonger, 'reponse': preparer_reponse, 'valider': valider_reponse, 'reprendre': reprendre_reponse,
             'envoyee': noter_envoi, 'exporter': exporter, 'proposer': proposer_effacement, 'decider': decider, 'execution': noter_execution,
             'bases': regler_bases}
ADMIN = ('exporter', 'decider', 'execution')


def message(code):
    if code in MESSAGES:
        return MESSAGES[code]
    try:
        from .personnes56113 import MESSAGES as MP
        if code in MP:
            return MP[code]
    except Exception:   # noqa: BLE001
        pass
    return 'Demande refusée.'


def allowed(role, method, api_):
    reste = str(api_ or '').split('?', 1)[0]
    if not reste.startswith(PREFIXE) or role not in ROLES:
        return False
    action = reste[len(PREFIXE):].strip('/')
    if method in ('GET', 'HEAD'):
        return action in LECTURES
    if method != 'POST' or action not in ECRITURES:
        return False
    return role == 'administrateur' or action not in ADMIN


def api(env, desk, auth, prefix, name, args, method):
    """``/api440/m56121/rgpd/<action>`` : ``dossier?id=``, ``demandes``, ``demande?id=`` (GET) ; ``inscrire``, ``prolonger``, ``reponse``, ``valider``,
    ``reprendre``, ``envoyee``, ``proposer``, ``bases`` (POST, avocat et administrateur) ; ``exporter``, ``decider``, ``execution`` (POST,
    administrateur). CSRF, version (409), clé d'idempotence, no-store ; chaque refus a un message lisible."""
    from .web567 import actor
    owner, role = actor(env)

    def out(data, status='200 OK'):
        return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(data, ensure_ascii=False, default=str),
                'headers': [('Cache-Control', 'private, no-store')]}
    try:
        action = str(name).split('?', 1)[0][len(PREFIXE):].strip('/')
        if action not in LECTURES and action not in ECRITURES:
            raise Stop('rgpd56121_introuvable')
        if not allowed(role, method, name):
            raise Stop('rgpd56121_role_admin' if role == 'avocat' and action in ADMIN else 'rgpd56121_role')
        args = args or {}
        if method in ('GET', 'HEAD'):
            if action == 'dossier':
                return out(registre_dossier(desk, owner, role, args.get('id')))
            if action == 'demande':
                return out({**demande(desk, args.get('id')), 'journal': journal(desk, str(args.get('id') or ''))})
            return out({'demandes': demandes(desk), 'a_faire': a_faire(desk)})
        length = str(env.get('CONTENT_LENGTH') or '0')
        if length.isdigit() and int(length) > 40000:
            raise Stop('rgpd56121_requete_trop_longue')
        from .web440 import check_post
        data = check_post(env, auth)
        rendu = ECRITURES[action](desk, owner, role, data)
        if action == 'exporter' and rendu.get('url'):
            rendu['url'] = prefix + '/api440/' + rendu['url']
        return out(rendu)
    except Stop as ex:
        code = str(ex).split(':')[0]
        corps = {'error': code, 'message': message(code)}
        if isinstance(getattr(ex, 'champs', None), dict) and ex.champs:
            corps['champs'] = ex.champs
        return out(corps, STATUTS_HTTP.get(code, '422 Unprocessable Entity'))
