"""5.6.120 (lot QA, socle de la version Québec) : droit applicable du cabinet et du dossier, et profil de juridiction.

Interface publique (pour les lots suivants : délais, facturation, sources, registres, Loi 25, procédure) :

- ``droit_cabinet(desk)`` → ``'FR'`` ou ``'CA-QC'`` : droit applicable du cabinet (Paramètres › Cabinet › Droit applicable). Source unique :
  elle remplace le repli ``'FR'`` de ``bibliotheque5639.default_law()``. Sans réglage : l'ancien réglage de la bibliothèque des modèles
  (``bibliotheque5640:droit``) s'il désigne un droit pris en charge, sinon le droit français.
- ``droit_dossier(desk, matter_id)`` → droit réglé sur la fiche du dossier, ``''`` s'il suit le cabinet.
- ``droit(desk, matter_id=None)`` → droit du dossier, sinon celui du cabinet. C'est lui qui pilote les délais, les sources, les modèles et le
  masquage d'un dossier. Facturation : la devise et les taxes des documents suivent le droit du cabinet (``droit_cabinet``, voir
  ``facturation5653._regime_ca``) ; les relances graduées (mentions, recouvrement, format des dates) suivent le droit du dossier
  (``facturation56121.qualite_client``).
- ``profil(desk, matter_id=None)`` → dict des valeurs PAR DÉFAUT du droit retenu (voir ``PROFILS`` : fuseau, devise, taxes, fériés, règles
  de délais, registres, familles de sources, motifs de masquage, formats, fonds des clients, renseignements personnels) ; ``source`` dit
  d'où vient le droit (``dossier`` ou ``cabinet``). Chaque valeur reste modifiable dans sa rubrique : le profil ne donne que le défaut.
- ``profil_du_droit(code)`` → même dict pour un code, sans bureau.
- ``fuseau(desk=None, owner=None)`` → nom IANA du fuseau du cabinet (ou de la personne) : réglage propre à la personne
  (``proactive568:profile:<compte>``) si ``owner`` est donné, puis ``calendar.timezone``, puis le fuseau du profil du cabinet. Ne lève
  jamais ; sans bureau : fuseau du droit par défaut. ``zone(desk=None, owner=None)`` rend le ``ZoneInfo`` correspondant.
- ``fuseau_du_droit(code)`` ; ``FUSEAU_PAR_DEFAUT`` (fuseau du droit par défaut, pour un code qui n'a aucun bureau sous la main).
- ``poser(desk)`` / ``retirer(jeton)`` : fuseau du cabinet pour la requête ou le travail en cours (``zone()`` sans bureau l'emploie).
- ``familles_masquage(desk=None, matter_id=None)`` → familles de motifs de masquage, celle du droit retenu d'abord ; les deux familles sont
  TOUJOURS appliquées (``masquage56120``) : un cabinet québécois masque aussi les formats français, et inversement.
- 5.6.120 (lot QA2) : ``controles_francais(desk, matter_id=None)`` → règle UNIQUE des contrôles propres au droit français (SIREN, TVA,
  IBAN, débours du CGI) : vrais pour un cabinet ET un dossier de droit français seulement ; ``vocabulaire(desk, cle, matter_id, code)`` →
  mandat, services professionnels, débours, fidéicommis (aucun terme de procédure). Profil du cabinet et profil territorial du dossier :
  ``profil56120`` (actions ``profil-cabinet`` et ``profil-dossier/<id>`` de cette API, section et carte ajoutées aux points de montage).

5.6.132 : droits OUVERTS (``DROITS_OUVERTS`` : BE, CH, DE, ES, FI, UK-EAW — Angleterre et pays de Galles, même code que la bibliothèque des
modèles ``droits56108``, alias GB-EAW des packs —, CA-ON, CA-FED) : leur profil donne taxes, jours fériés, règles de délais et registres, lus
dans le pack livré ; la note est « règles tirées des textes officiels, à vérifier » et rien n'est bloqué. ``droit_ouvert(code)`` ;
``sans_modules_nationaux(code)`` : ouvert ou « cadrage seulement » (les écrans propres à la France et au Québec restent masqués).

5.6.121 (lot CJ, CJ2) : droits « cadrage seulement » (``DROITS_CADRAGE`` : US — État à préciser —, autres provinces et territoires du Canada) : choisis expressément pour le cabinet ou un dossier, ils ne règlent que le
cadrage de l'IA (``cadrage56121``), la langue, le fuseau et la devise par défaut ; aucun module métier (pas de taxes, de jours fériés, de délais, de
registres ni de contrôles propres au droit français) ; l'écran « ce qui change » le dit : « assistance générale, aucun module vérifié pour ce
droit ». La reprise de l'ancien réglage de la bibliothèque ne retient jamais l'un d'eux (seuls FR et CA-QC) : aucun changement silencieux.
``libelle_affiche(code)`` : libellé long (CA-QC : « Droit québécois et canadien (fédéral) »).

Écritures (administrateur pour le cabinet ; avocat ou administrateur pour un dossier) : version attendue (409), clé d'idempotence, point de
contrôle de la pause, journal d'audit. Le changement du droit du cabinet passe d'abord par l'écran « ce qui change / ce qui ne change pas »
(``apercu``) : ``confirme`` est exigé. Il ne modifie aucun dossier, aucune facture, aucun document existant.

Fuseau : le réglage ``calendar.timezone`` est écrit par l'installation avec le fuseau du droit français (``FUSEAU_INSTALLATION``) et ne se
modifie pas dans Paramètres. Pour un cabinet d'un autre droit, cette valeur d'installation ne vaut pas choix : le fuseau du profil
s'applique (America/Toronto pour le Québec) ; toute autre valeur de ``calendar.timezone`` est un choix du cabinet et l'emporte toujours.
La configuration n'est jamais réécrite. Le fuseau propre à une personne (préférences) reste prioritaire quand ``owner`` est donné.
"""
from contextvars import ContextVar
from datetime import datetime, timezone as _tz
from html import escape as e
import json
import re
import secrets
from urllib.parse import quote
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .common import Stop

SETTING = 'juridiction56120:cabinet'
SETTING_ANCIEN = 'bibliotheque5640:droit'   # réglage « droit par défaut » de la bibliothèque des modèles (5.6.40), repris à la migration
PREFIXE = 'm56120/juridiction/'
DROIT_PAR_DEFAUT = 'FR'
DROITS_PRIS_EN_CHARGE = ('FR', 'CA-QC')     # les autres systèmes de ``droits56108.SYSTEMES`` restent dans la bibliothèque des modèles
# 5.6.132 : droits OUVERTS (décision du propriétaire du logiciel : un pays s'ouvre sans attendre la relecture d'un avocat de ce pays). Taxes,
# jours fériés, règles de délais et registres viennent du pack livré ; rien n'est bloqué, la mention « à vérifier » reste visible.
DROITS_OUVERTS = ('BE', 'CH', 'DE', 'ES', 'FI', 'UK-EAW', 'CA-ON', 'CA-FED')
DROITS_TELECHARGEABLES = ('CA-BC', 'CA-AB', 'CA-SK', 'CA-MB', 'CA-NB', 'CA-NS', 'CA-PE', 'CA-NL', 'CA-YT', 'CA-NT', 'CA-NU')
DROITS_CADRAGE = ('US',) + DROITS_TELECHARGEABLES   # 5.6.121 (lot CJ, CJ2) : cadrage de l'IA seulement, aucun module métier vérifié
DROITS_CABINET = DROITS_PRIS_EN_CHARGE + DROITS_OUVERTS + DROITS_CADRAGE   # choix exprès possibles (cabinet, dossier)
NOTE_CADRAGE = 'assistance générale, aucun module vérifié pour ce droit'
NOTE_OUVERT = 'règles tirées des textes officiels, à vérifier'
# 5.6.121 (lot PE) : écrans propres au Québec et à la France (profil territorial, inscriptions aux taxes canadiennes, registres, Charte de la
# langue française) masqués pour un droit « cadrage seulement » ; la limite est dite.
NOTE_PROFIL_MASQUE = ('Le profil détaillé du cabinet (province, inscriptions aux taxes, identifiants d’entreprise, langue et formats) est propre '
                      'au droit français et au droit québécois : il n’est pas proposé pour ce droit.')
NOTE_DOSSIER_MASQUE = ('Profil territorial, registres des entreprises et délais : aucun module vérifié pour ce droit. Les rubriques propres au droit '
                       'français et au droit québécois ne sont pas proposées pour ce dossier.')
NOTE_DOSSIER_OUVERT = ('Règles tirées des textes officiels, non relues par un avocat du pays : à vérifier. Les rubriques propres au droit français et au droit '
                       'québécois ne sont pas proposées pour ce dossier.')
CALCULATEUR = '/modele-cabinet?vue=cabinet132&section=pays'   # « Délais de procédure » : calculateur unique (``delais132``)

PROFILS = {
    'FR': {
        'droit': 'FR', 'libelle': 'Droit français', 'pays': 'FR', 'subdivision': '',
        'fuseau': 'Europe/Paris', 'devise': 'EUR', 'locale': 'fr-FR',
        'taxes': ({'code': 'TVA', 'libelle': 'TVA', 'taux': '20'},), 'taxes_libelle': 'TVA (taux normal 20 %)',
        'feries': 'FR', 'feries_libelle': 'Jours fériés de France',
        'regles_delais': 'FR', 'regles_delais_libelle': 'Code de procédure civile français',
        'registres': ('bodacc', 'inpi', 'infogreffe'), 'registres_libelle': 'BODACC, INPI, Infogreffe',
        'familles_sources': ('france', 'ue', 'registres'), 'famille_par_defaut': ('france', 'FR'),
        'sources_libelle': 'Légifrance, Judilibre, EUR-Lex',
        'masquage': ('FR', 'CA'),
        'formats': {'telephone': '0X XX XX XX XX', 'code_postal': '75001', 'date': 'JJ/MM/AAAA', 'banque': 'IBAN'},
        'fonds_clients': 'CARPA', 'donnees_personnelles': 'RGPD',
        # 5.6.120 (lot QA2) : vocabulaire là où le libellé dépend du profil (jamais les termes de procédure : « conclusions » reste tel quel)
        'vocabulaire': {'mission': 'Lettre de mission', 'prestations': 'Honoraires', 'debours': 'Débours', 'fonds_clients': 'Fonds CARPA'},
        'controles_fr': True, 'pays_adresse': 'FR',
    },
    'CA-QC': {
        'droit': 'CA-QC', 'libelle': 'Droit québécois', 'pays': 'CA', 'subdivision': 'QC',
        'fuseau': 'America/Toronto', 'devise': 'CAD', 'locale': 'fr-CA',
        'taxes': ({'code': 'TPS', 'libelle': 'TPS', 'taux': '5'}, {'code': 'TVQ', 'libelle': 'TVQ', 'taux': '9.975', 'base': 'prix hors TPS'}),
        'taxes_libelle': 'TPS 5 % et TVQ 9,975 %',
        'feries': 'CA-QC', 'feries_libelle': 'Jours fériés du Québec (art. 82 C.p.c.)',
        'regles_delais': 'CA-QC', 'regles_delais_libelle': 'Code de procédure civile du Québec',
        'registres': ('corporations_canada', 'req'), 'registres_libelle': 'Corporations Canada, Registraire des entreprises du Québec (lien)',
        'familles_sources': ('etranger', 'registres'), 'famille_par_defaut': ('etranger', 'CA'),
        'sources_libelle': 'Lois fédérales, liens LégisQuébec, CanLII si le cabinet a sa clé',
        'masquage': ('CA', 'FR'),
        'formats': {'telephone': '514 555-0100', 'code_postal': 'H0H 0H0', 'date': 'AAAA-MM-JJ', 'banque': 'transit, institution, compte'},
        'fonds_clients': 'fidéicommis', 'donnees_personnelles': 'Loi 25',
        'vocabulaire': {'mission': 'Mandat', 'prestations': 'Services professionnels', 'debours': 'Débours', 'fonds_clients': 'Compte en fidéicommis'},
        'controles_fr': False, 'pays_adresse': 'CA',
    },
}
PROFILS['CA-QC']['libelle_affiche'] = 'Droit québécois et canadien (fédéral)'   # 5.6.121 : les deux ordres (provincial et fédéral)


def _profil_cadrage(code, libelle_, pays, fuseau_, devise, locale, donnees, langue):
    """5.6.121 (lot CJ, CJ2) : profil minimal d'un droit « cadrage seulement » — mêmes clés que les autres (aucun module n'échoue), valeurs
    neutres : aucune taxe, aucun jour férié, aucune règle de délais, aucun registre, aucun contrôle propre au droit français."""
    return {'droit': code, 'libelle': libelle_, 'pays': pays, 'subdivision': '', 'fuseau': fuseau_, 'devise': devise, 'locale': locale,
            'taxes': (), 'taxes_libelle': 'à régler par le cabinet (aucun module)', 'feries': '', 'feries_libelle': 'aucun module (à vérifier par l’avocat)',
            'regles_delais': '', 'regles_delais_libelle': 'aucun module (à vérifier par l’avocat)', 'registres': (), 'registres_libelle': 'aucun module',
            'familles_sources': ('etranger',), 'famille_par_defaut': ('etranger', pays), 'sources_libelle': 'sources générales du droit étranger',
            'masquage': ('FR', 'CA'), 'formats': {'telephone': '—', 'code_postal': '—', 'date': 'AAAA-MM-JJ', 'banque': '—'},
            'fonds_clients': '—', 'donnees_personnelles': donnees,
            'vocabulaire': {'mission': 'Lettre de mission', 'prestations': 'Honoraires', 'debours': 'Débours', 'fonds_clients': 'Fonds des clients'},
            'controles_fr': False, 'pays_adresse': pays, 'cadrage_seulement': True, 'langue': langue}


PROFILS.update({
    'BE': _profil_cadrage('BE', 'Droit belge', 'BE', 'Europe/Brussels', 'EUR', 'fr-BE', 'RGPD et droit belge à vérifier', 'fr'),
    'CH': _profil_cadrage('CH', 'Droit suisse', 'CH', 'Europe/Zurich', 'CHF', 'fr-CH', 'LPD et régime cantonal à vérifier', 'fr'),
    'CA-ON': _profil_cadrage('CA-ON', 'Droit de l’Ontario (Canada)', 'CA', 'America/Toronto', 'CAD', 'en-CA', 'Régime territorial et fédéral à vérifier', 'en'),
    'CA-BC': _profil_cadrage('CA-BC', 'Droit de la Colombie-Britannique (Canada)', 'CA', 'America/Vancouver', 'CAD', 'en-CA', 'Régime territorial et fédéral à vérifier', 'en'),
    'CA-AB': _profil_cadrage('CA-AB', 'Droit de l’Alberta (Canada)', 'CA', 'America/Edmonton', 'CAD', 'en-CA', 'Régime territorial et fédéral à vérifier', 'en'),
    'CA-SK': _profil_cadrage('CA-SK', 'Droit de la Saskatchewan (Canada)', 'CA', 'America/Regina', 'CAD', 'en-CA', 'Régime territorial et fédéral à vérifier', 'en'),
    'CA-MB': _profil_cadrage('CA-MB', 'Droit du Manitoba (Canada)', 'CA', 'America/Winnipeg', 'CAD', 'en-CA', 'Régime territorial et fédéral à vérifier', 'en'),
    'CA-NB': _profil_cadrage('CA-NB', 'Droit du Nouveau-Brunswick (Canada)', 'CA', 'America/Moncton', 'CAD', 'en-CA', 'Régime territorial et fédéral à vérifier', 'en'),
    'CA-NS': _profil_cadrage('CA-NS', 'Droit de la Nouvelle-Écosse (Canada)', 'CA', 'America/Halifax', 'CAD', 'en-CA', 'Régime territorial et fédéral à vérifier', 'en'),
    'CA-PE': _profil_cadrage('CA-PE', 'Droit de l’Île-du-Prince-Édouard (Canada)', 'CA', 'America/Halifax', 'CAD', 'en-CA', 'Régime territorial et fédéral à vérifier', 'en'),
    'CA-NL': _profil_cadrage('CA-NL', 'Droit de Terre-Neuve-et-Labrador (Canada)', 'CA', 'America/St_Johns', 'CAD', 'en-CA', 'Régime territorial et fédéral à vérifier', 'en'),
    'CA-YT': _profil_cadrage('CA-YT', 'Droit du Yukon (Canada)', 'CA', 'America/Whitehorse', 'CAD', 'en-CA', 'Régime territorial et fédéral à vérifier', 'en'),
    'CA-NT': _profil_cadrage('CA-NT', 'Droit des Territoires du Nord-Ouest (Canada)', 'CA', 'America/Yellowknife', 'CAD', 'en-CA', 'Régime territorial et fédéral à vérifier', 'en'),
    'CA-NU': _profil_cadrage('CA-NU', 'Droit du Nunavut (Canada)', 'CA', 'America/Iqaluit', 'CAD', 'en-CA', 'Régime territorial et fédéral à vérifier', 'en'),
    'CA-FED': _profil_cadrage('CA-FED', 'Droit fédéral canadien (périmètre fédéral seulement)', 'CA', 'America/Toronto', 'CAD', 'en-CA', 'Régime territorial et fédéral à vérifier', 'en'),
    'DE': _profil_cadrage('DE', 'Droit allemand', 'DE', 'Europe/Berlin', 'EUR', 'de-DE', 'RGPD', 'de'),
    'ES': _profil_cadrage('ES', 'Droit espagnol', 'ES', 'Europe/Madrid', 'EUR', 'es-ES', 'RGPD', 'es'),
    'UK-EAW': _profil_cadrage('UK-EAW', 'Droit anglais (Angleterre et pays de Galles)', 'GB', 'Europe/London', 'GBP', 'en-GB', 'UK GDPR', 'en'),
    'US': _profil_cadrage('US', 'Droit des États-Unis (État à préciser)', 'US', 'America/New_York', 'USD', 'en-US', 'selon l’État et le domaine', 'en'),
    'FI': _profil_cadrage('FI', 'Droit finlandais', 'FI', 'Europe/Helsinki', 'EUR', 'fi-FI', 'RGPD', 'fi'),   # 5.6.122 (lot FI)
})


def _metier_ouvert(code):
    """5.6.132 : valeurs du profil d'un droit ouvert lues dans ``metier.json`` de son pack ; ``None`` si la pièce est absente ou écartée (le
    droit garde alors les valeurs neutres, et le dit)."""
    from .packs56121 import piece
    m = piece(None, code, 'metier.json')
    if not m:
        return None
    t = m.get('taxes') or {}
    nom, taux = str(t.get('nom') or ''), str(t.get('taux_standard') or '')
    noms = [str(r['nom']) for r in m.get('registres') or [] if isinstance(r, dict) and r.get('nom')]
    return {'taxes': ({'code': nom, 'libelle': nom, 'taux': taux},) if nom and taux else (),
            'taxes_libelle': '%s (taux normal %s %%)' % (nom, taux.replace('.', ',')) if nom and taux else 'à régler par le cabinet (aucun module)',
            'feries': code, 'feries_libelle': 'Jours fériés du pack de droit (%s)' % NOTE_OUVERT,
            'regles_delais': code, 'regles_delais_libelle': 'Délais de procédure du pays (%s)' % NOTE_OUVERT,
            'registres': tuple(noms), 'registres_libelle': ', '.join(noms) or 'aucun module', 'cadrage_seulement': False, 'ouvert': True}


def _depuis_les_packs():
    """5.6.121 (lots CJ et PK) : profil minimal des droits « cadrage seulement » lu dans ``agent/data/packs/<CODE>/profil.json`` (validé ;
    un pack absent ou invalide laisse les valeurs ci-dessus). FR et CA-QC gardent leur profil complet (modules métier). 5.6.132 : les droits
    ouverts y ajoutent leurs taxes, jours fériés, délais et registres (``metier.json``)."""
    try:
        from .cadrage56121 import lire_piece
    except Exception:   # noqa: BLE001
        return
    for code in DROITS_OUVERTS + DROITS_CADRAGE:
        if code in DROITS_TELECHARGEABLES:
            continue
        if code in DROITS_OUVERTS:
            try:
                PROFILS[code].update(_metier_ouvert(code) or {})
            except Exception:   # noqa: BLE001 — pack illisible : valeurs neutres
                pass
        try:
            p = lire_piece(code, 'profil')
        except Exception:   # noqa: BLE001
            p = None
        if not p:
            continue
        PROFILS[code].update(libelle=p['libelles']['fr'], pays=p['pays'], fuseau=p['fuseau'], devise=p['devise'], locale=p['locale'],
                             donnees_personnelles=p['donnees_personnelles'], langue=p['langues'][0], pays_adresse=p['pays'],
                             formats={k: p['formats'][k] for k in ('telephone', 'code_postal', 'date', 'banque')},
                             sources_libelle=', '.join(x['nom'] for x in p['sources']), pack_version=p['version'])


_depuis_les_packs()
PROFILS['FR']['langue'] = 'fr'
PROFILS['CA-QC']['langue'] = 'fr'
FUSEAU_PAR_DEFAUT = PROFILS[DROIT_PAR_DEFAUT]['fuseau']
# Valeur écrite par l'installation dans ``calendar.timezone`` (``setup.py``), que Paramètres ne permet pas de modifier : pour un cabinet
# dont le droit n'est pas le droit français, elle ne vaut pas choix du cabinet et le fuseau du profil s'applique.
FUSEAU_INSTALLATION = FUSEAU_PAR_DEFAUT
FAMILLES_MASQUAGE = ('FR', 'CA')
LIBELLES_FORMATS = {'telephone': 'Téléphone', 'code_postal': 'Code postal', 'date': 'Date', 'banque': 'Coordonnées bancaires'}

EXPORT = (('dossiers', 'droit_applicable_des_dossiers', 'juridiction56120_dossiers', 'desk.sqlite3', 'matter'),)
SCHEMA = '''CREATE TABLE IF NOT EXISTS juridiction56120_dossiers(matter TEXT PRIMARY KEY, droit TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1,
  modifie_par TEXT NOT NULL DEFAULT '', modifie_le TEXT NOT NULL DEFAULT '', cle TEXT NOT NULL DEFAULT '');'''

MESSAGES = {
    'role_insuffisant': 'Votre rôle ne permet pas de modifier le droit applicable.',
    'droit_non_pris_en_charge': 'Droit non pris en charge pour le cabinet : choisissez le droit français ou le droit québécois.',
    'apercu_requis': 'Vérifiez d’abord « ce qui change » avant d’enregistrer le droit applicable.',
    'version_perimee': 'Le réglage a changé depuis l’affichage : rechargez la page. Rien n’a été modifié.',
    'cle_requise': 'Demande incomplète : rechargez la page.',
    'introuvable': 'Dossier introuvable, ou non accessible avec vos droits.',
    'requete_trop_longue': 'Demande trop longue.',
    'droit_inchange': 'Ce droit est déjà celui du cabinet : rien n’a été modifié.',
    'trop_de_droits': 'Trois droits secondaires au plus.',
    'second_droit_identique': 'Le second droit doit être différent du premier.',
}
STATUTS = {'role_insuffisant': '403 Forbidden', 'profil_role_insuffisant': '403 Forbidden', 'origine_ou_csrf_refuse': '403 Forbidden', 'introuvable': '404 Not Found',
           'version_perimee': '409 Conflict', 'requete_trop_longue': '413 Payload Too Large'}

_PRETS = set()
_ZONES = {}
# Fuseau du cabinet de la requête ou du travail en cours, posé par ``poser`` (raccord web et worker) : les mises en forme qui n'ont pas de
# bureau sous la main (``zone()`` sans argument) l'emploient ; hors requête, fuseau du droit par défaut.
_COURANT = ContextVar('axiorhub_fuseau56120', default=None)
# 5.6.121 (lot PE) : droit du cabinet de la requête en cours, posé avec le fuseau ; sert aux formats de sortie (dates des États-Unis :
# AAAA-MM-JJ du profil plutôt que JJ/MM/AAAA, illisible pour un avocat américain). Aucun droit posé : '' (rien ne change).
_DROIT_COURANT = ContextVar('axiorhub_droit56121', default='')


# ------------------------------------------------------------------------------------------------ schéma et migration
def _cle_schema(desk):
    return getattr(desk, '_schema_key', None) or id(getattr(desk, 'db', None))


def ensure_schema(desk):
    """Table additive des droits par dossier ; reprise de l'ancien réglage de la bibliothèque (une fois, rien n'est réécrit ni supprimé)."""
    cle = _cle_schema(desk)
    if cle in _PRETS:
        # Un bureau recréé peut réutiliser la clé d’une connexion fermée.
        # Contrôler la structure réelle avant d'utiliser l'indicateur en mémoire.
        presentes = {r[1] for r in desk.db.execute('PRAGMA table_info(juridiction56120_dossiers)')}
        if {'matter', 'droit', 'version', 'secondaire'} <= presentes:
            return
        _PRETS.discard(cle)
    desk.db.executescript(SCHEMA)
    try:   # 5.6.122 (lot DM, DM2) : second droit d'un dossier mixte (colonne additive, vide = un seul droit)
        colonnes = {r[1] for r in desk.db.execute('PRAGMA table_info(juridiction56120_dossiers)')}
        if 'secondaire' not in colonnes:
            desk.db.execute("ALTER TABLE juridiction56120_dossiers ADD COLUMN secondaire TEXT NOT NULL DEFAULT ''")
    except Exception:   # noqa: BLE001 — base en lecture seule : le dossier garde un seul droit
        pass
    try:
        if desk.settings(SETTING, None) is None:
            etat = _etat(desk)
            desk.db.execute('INSERT OR IGNORE INTO settings VALUES (?,?)', (SETTING, json.dumps(etat, ensure_ascii=False)))
    except Exception:   # noqa: BLE001 — bureau sans table de réglages (outils, essais) : la lecture continue de déduire le droit
        pass
    desk.db.commit()
    if len(_PRETS) > 256:
        _PRETS.clear()
    _PRETS.add(cle)


def _migrer(code):
    try:
        from .droits56108 import migrer
        return migrer(str(code or ''))
    except Exception:   # noqa: BLE001
        return str(code or '')


def _etat(desk):
    """État enregistré du réglage du cabinet ; à défaut, celui que la migration retient (ancien réglage de la bibliothèque)."""
    brut = None
    try:
        brut = desk.settings(SETTING, None)
    except Exception:   # noqa: BLE001 — bureau sans réglages : droit par défaut
        brut = None
    if isinstance(brut, dict) and brut.get('droit') in DROITS_CABINET:   # choix exprès ; la reprise ci-dessous : FR ou CA-QC seulement
        return {'droit': brut['droit'], 'version': int(brut.get('version') or 0) if str(brut.get('version') or '0').isdigit() else 0,
                'cle': str(brut.get('cle') or ''), 'modifie_par': str(brut.get('modifie_par') or ''), 'modifie_le': str(brut.get('modifie_le') or ''),
                'migre_de': str(brut.get('migre_de') or '')}
    ancien = ''
    try:
        ancien = _migrer(desk.settings(SETTING_ANCIEN, '') or '')
    except Exception:   # noqa: BLE001
        ancien = ''
    return {'droit': ancien if ancien in DROITS_PRIS_EN_CHARGE else DROIT_PAR_DEFAUT, 'version': 0, 'cle': '', 'modifie_par': '', 'modifie_le': '',
            'migre_de': ancien}


# ------------------------------------------------------------------------------------------------ lecture
def libelle_affiche(code):
    """Libellé long, pour les écrans qui présentent le droit (5.6.121 : « Droit québécois et canadien (fédéral) »)."""
    p = PROFILS.get(str(code or ''))
    return (p.get('libelle_affiche') or p['libelle']) if p else libelle(code)


def cadrage_seulement(code):
    """Vrai pour un droit déclaré « cadrage seulement » (aucun module métier vérifié)."""
    return str(code or '') in DROITS_CADRAGE


def droit_ouvert(code):
    """5.6.132 : vrai pour un droit ouvert (règles tirées des textes officiels, non relues par un avocat du pays)."""
    return str(code or '') in DROITS_OUVERTS


def sans_modules_nationaux(code):
    """5.6.132 : vrai pour tout droit sans les modules propres à la France ou au Québec (ouvert ou « cadrage seulement »)."""
    return droit_ouvert(code) or cadrage_seulement(code)


def note_droit(code):
    """Note affichée à côté du droit : ``NOTE_OUVERT``, ``NOTE_CADRAGE`` ou ``''`` (France, Québec)."""
    return NOTE_OUVERT if droit_ouvert(code) else NOTE_CADRAGE if cadrage_seulement(code) else ''


def libelle(code):
    if code in PROFILS:
        return PROFILS[code]['libelle']
    try:
        from .droits56108 import libelle as lib
        return lib(code)
    except Exception:   # noqa: BLE001
        return str(code or '')


def droit_cabinet(desk):
    """Droit applicable du cabinet (``'FR'`` ou ``'CA-QC'``) ; ne lève jamais."""
    try:
        return _etat(desk)['droit']
    except Exception:   # noqa: BLE001
        return DROIT_PAR_DEFAUT


def droit_dossier(desk, matter_id):
    """Droit réglé sur la fiche du dossier, ``''`` s'il suit celui du cabinet (ou si la table n'existe pas encore)."""
    mid = str(matter_id or '').strip()
    if not mid:
        return ''
    try:
        row = desk.db.execute('SELECT droit FROM juridiction56120_dossiers WHERE matter=?', (mid,)).fetchone()
    except Exception:   # noqa: BLE001 — table absente (jamais réglée) ou base de test : le dossier suit le cabinet
        return ''
    code = str((row[0] if row else '') or '')
    return code if code in DROITS_CABINET else ''


def droit(desk, matter_id=None):
    """Droit qui s'applique : celui du dossier, sinon celui du cabinet."""
    return droit_dossier(desk, matter_id) or droit_cabinet(desk)


# ------------------------------------------------------------------------------------------------ 5.6.122 (lot DM) : deux droits
SETTING_SECONDAIRES = 'juridiction56122:secondaires'
MAX_SECONDAIRES = 3


def _secondaires_bruts(desk):
    try:
        brut = desk.settings(SETTING_SECONDAIRES, None)
    except Exception:   # noqa: BLE001
        brut = None
    brut = brut if isinstance(brut, dict) else {}
    codes = [str(c) for c in brut.get('codes') or [] if isinstance(c, str)]
    version = int(brut.get('version') or 0) if str(brut.get('version') or '0').isdigit() else 0
    return {'codes': codes, 'version': version, 'cle': str(brut.get('cle') or ''), 'modifie_par': str(brut.get('modifie_par') or ''),
            'modifie_le': str(brut.get('modifie_le') or '')}


def droits_secondaires_cabinet(desk):
    """DM1 : droits pratiqués en plus du droit principal (analyses, recherches, dossiers mixtes). La devise, les taxes, la facturation et le
    fuseau suivent toujours le droit principal. Un droit devenu indisponible (pack retiré ou désactivé) n'est plus rendu ; rien n'est effacé."""
    principal = droit_cabinet(desk)
    out = []
    for c in _secondaires_bruts(desk)['codes']:
        if c != principal and c not in out and disponible(desk, c):
            out.append(c)
    return out[:MAX_SECONDAIRES]


def droits_pratiques(desk):
    """Droit principal puis droits secondaires du cabinet."""
    return [droit_cabinet(desk)] + droits_secondaires_cabinet(desk)


def droit_secondaire_dossier(desk, matter_id):
    """DM2 : second droit d'un dossier mixte (``''`` : un seul droit)."""
    mid = str(matter_id or '').strip()
    if not mid:
        return ''
    try:
        row = desk.db.execute('SELECT secondaire FROM juridiction56120_dossiers WHERE matter=?', (mid,)).fetchone()
    except Exception:   # noqa: BLE001 — colonne ou table absente : un seul droit
        return ''
    code = str((row[0] if row else '') or '')
    return code if code in DROITS_CABINET and code != droit(desk, mid) and disponible(desk, code) else ''


def droits(desk, matter_id=None):
    """Droits qui s'appliquent au dossier : ``[principal]`` ou ``[principal, second]`` (dossier mixte)."""
    premier = droit(desk, matter_id)
    second = droit_secondaire_dossier(desk, matter_id) if matter_id else ''
    return [premier, second] if second else [premier]


def enregistrer_droits_secondaires(desk, owner, role, data):
    """Administrateur ; ``data`` : ``codes`` (liste, au plus trois), ``version`` (attendue), ``cle`` (idempotence)."""
    if role != 'administrateur':
        raise Stop('role_insuffisant')
    cle = str(data.get('cle') or '')
    if not _cle_ok(cle):
        raise Stop('cle_requise')
    actuel = _secondaires_bruts(desk)
    brut = data.get('codes')
    if isinstance(data.get('pratique'), dict):   # formulaire : une case par droit (``pratique.ES`` cochée)
        brut = [c for c in DROITS_CABINET if data['pratique'].get(c) is True]
    if isinstance(brut, str):
        brut = [x for x in brut.split(',') if x]
    if not isinstance(brut, list):
        brut = []
    principal = droit_cabinet(desk)
    codes = []
    for c in brut:
        c = str(c or '').strip()
        if not c or c == principal or c in codes:
            continue
        if not disponible(desk, c):
            raise Stop('droit_non_pris_en_charge')
        codes.append(c)
    if len(codes) > MAX_SECONDAIRES:
        raise Stop('trop_de_droits')
    if actuel['cle'] == cle:
        if actuel['codes'] != codes or actuel['modifie_par'] != str(owner or '')[:120]:
            raise Stop('version_perimee')
        return {'codes': codes, 'version': actuel['version'], 'message': _message_secondaires(codes)}
    try:
        attendue = int(data.get('version'))
    except (TypeError, ValueError):
        raise Stop('version_perimee') from None
    if attendue != actuel['version']:
        raise Stop('version_perimee')
    from .pause5629 import checkpoint
    checkpoint(desk)
    etat = {'codes': codes, 'version': actuel['version'] + 1, 'cle': cle, 'modifie_par': str(owner or '')[:120], 'modifie_le': _maintenant()}
    desk.db.execute('INSERT OR REPLACE INTO settings VALUES (?,?)', (SETTING_SECONDAIRES, json.dumps(etat, ensure_ascii=False)))
    desk.db.commit()
    desk.audit('juridiction56122_droits_secondaires', {'avant': actuel['codes'], 'apres': codes, 'version': etat['version'], 'owner': owner})
    return {'codes': codes, 'version': etat['version'], 'message': _message_secondaires(codes)}


def _message_secondaires(codes):
    if not codes:
        return 'Droits pratiqués : droit principal seulement.'
    return 'Droits secondaires enregistrés : %s. La devise, les taxes, la facturation et le fuseau suivent le droit principal.' % ', '.join(
        libelle(c) for c in codes)


def profil_du_droit(code):
    """Copie du profil d'un droit pris en charge (droit par défaut pour un code inconnu)."""
    base = PROFILS.get(str(code or ''), PROFILS[DROIT_PAR_DEFAUT])
    return json.loads(json.dumps(base))


def profil(desk, matter_id=None):
    """Profil de juridiction (valeurs par défaut) du dossier, sinon du cabinet ; ``source`` : ``dossier`` ou ``cabinet``."""
    propre = droit_dossier(desk, matter_id) if matter_id else ''
    code = propre or droit_cabinet(desk)
    p = profil_du_droit(code)
    p['source'] = 'dossier' if propre else 'cabinet'
    p['droit_cabinet'] = droit_cabinet(desk) if propre else code
    return p


def fuseau_du_droit(code):
    return PROFILS.get(str(code or ''), PROFILS[DROIT_PAR_DEFAUT])['fuseau']


def _valide(nom):
    if not nom or not isinstance(nom, str) or len(nom) > 100:
        return ''
    if nom in _ZONES:
        return nom if _ZONES[nom] else ''
    try:
        ZoneInfo(nom)
        ok = True
    except (ZoneInfoNotFoundError, ValueError, TypeError, OSError):
        ok = False
    if len(_ZONES) > 256:
        _ZONES.clear()
    _ZONES[nom] = ok
    return nom if ok else ''


def fuseau(desk=None, owner=None):
    """Fuseau IANA : réglage de la personne (si ``owner``), ``calendar.timezone``, puis le profil du droit du cabinet. Ne lève jamais."""
    if desk is None:
        return _COURANT.get() or FUSEAU_PAR_DEFAUT
    if owner and owner != 'cabinet':
        try:
            brut = desk.settings('proactive568:profile:' + str(owner), {}) or {}
            nom = _valide(brut.get('timezone')) if isinstance(brut, dict) else ''
            if nom:
                return nom
        except Exception:   # noqa: BLE001 — réglage illisible : fuseau du cabinet
            pass
    try:
        agenda = (getattr(desk, 'c', None) or {}).get('calendar')
        nom = _valide(agenda.get('timezone')) if isinstance(agenda, dict) else ''
    except Exception:   # noqa: BLE001
        nom = ''
    if nom and nom != FUSEAU_INSTALLATION:
        return nom                   # fuseau choisi par le cabinet : il l'emporte toujours
    code = droit_cabinet(desk)
    if nom and code == DROIT_PAR_DEFAUT:
        return nom
    return fuseau_du_droit(code)


def poser(desk):
    """Pose le fuseau du cabinet pour la requête ou le travail en cours ; rend le jeton à passer à ``retirer`` (ne lève jamais)."""
    try:
        _DROIT_COURANT.set(droit_cabinet(desk))   # 5.6.121 (lot PE)
    except Exception:   # noqa: BLE001
        _DROIT_COURANT.set('')
    try:
        return _COURANT.set(fuseau(desk))
    except Exception:   # noqa: BLE001
        return None


def droit_courant(config=None):
    """5.6.121 (lot PE) : droit du cabinet posé pour la requête en cours (``poser``) ; à défaut, si ``config`` est donnée, droit lu dans sa
    base (``droit_de_config``) ; '' sinon. Ne lève jamais."""
    return _DROIT_COURANT.get() or (droit_de_config(config) if config else '')


_DROIT_CONFIG = {}


def droit_de_config(config, duree=10.0):
    """5.6.121 (lot PE) : droit choisi du cabinet lu en lecture seule dans ``<state_dir>/desk.sqlite3`` (réglage ``juridiction56120:cabinet``),
    gardé ``duree`` secondes ; '' si absent ou illisible (aucune écriture, aucune migration). Sert aux mises en forme de sortie des pages qui
    ne posent pas le droit (``poser``)."""
    import sqlite3
    import time
    try:
        rep = str((config or {}).get('state_dir') or '')
    except AttributeError:
        return ''
    if not rep:
        return ''
    maintenant = time.monotonic()
    connu = _DROIT_CONFIG.get(rep)
    if connu and maintenant - connu[1] < duree:
        return connu[0]
    code = ''
    try:
        from pathlib import Path
        chemin = Path(rep) / 'desk.sqlite3'
        if chemin.is_file():
            db = sqlite3.connect('file:%s?mode=ro' % chemin.as_posix(), uri=True, timeout=1)
            try:
                row = db.execute('SELECT value FROM settings WHERE key=?', (SETTING,)).fetchone()
            finally:
                db.close()
            brut = json.loads(row[0]) if row else None
            code = brut.get('droit') if isinstance(brut, dict) and brut.get('droit') in DROITS_CABINET else ''
    except Exception:   # noqa: BLE001
        code = ''
    if len(_DROIT_CONFIG) > 256:
        _DROIT_CONFIG.clear()
    _DROIT_CONFIG[rep] = (code, maintenant)
    return code


def effacer():
    """Aucun fuseau posé pour ce fil (début de requête, fin de travail) : ``zone()`` sans bureau revient au droit par défaut."""
    _COURANT.set(None)
    _DROIT_COURANT.set('')   # 5.6.121 (lot PE)


def retirer(jeton):
    if jeton is not None:
        try:
            _COURANT.reset(jeton)
        except (ValueError, LookupError):
            _COURANT.set(None)


def zone(desk=None, owner=None):
    """``ZoneInfo`` du fuseau du cabinet (ou de la personne) ; ne lève jamais."""
    try:
        return ZoneInfo(fuseau(desk, owner))
    except (ZoneInfoNotFoundError, ValueError, TypeError, OSError):
        return ZoneInfo(FUSEAU_PAR_DEFAUT)


def familles_masquage(desk=None, matter_id=None):
    """Familles de motifs de masquage, celle du droit retenu d'abord ; toujours les deux (motifs cumulés)."""
    code = droit(desk, matter_id) if desk is not None else DROIT_PAR_DEFAUT
    premier = PROFILS.get(code, PROFILS[DROIT_PAR_DEFAUT])['masquage']
    return tuple(dict.fromkeys(tuple(premier) + FAMILLES_MASQUAGE))


def controles_francais(desk=None, matter_id=None):
    """5.6.120 (lot QA2, § 15.2) : vrai si les contrôles propres au droit français s'appliquent (SIREN ou SIRET exigé, TVA intracommunautaire,
    IBAN, mentions fiscales françaises, débours de l'article 267 du CGI) : cabinet de droit français ET dossier (s'il y en a un) de droit
    français. Un dossier ou une facture canadienne n'est jamais bloqué par eux. Sans bureau ou en cas de panne : vrai (comportement d'avant)."""
    if desk is None:
        return True
    try:
        cab = droit_cabinet(desk)
        dos = droit(desk, matter_id) if matter_id else cab
        return bool(PROFILS.get(cab, PROFILS[DROIT_PAR_DEFAUT])['controles_fr'] and PROFILS.get(dos, PROFILS[DROIT_PAR_DEFAUT])['controles_fr'])
    except Exception:   # noqa: BLE001
        return True


def vocabulaire(desk=None, cle=None, matter_id=None, code=None):
    """5.6.120 (lot QA2) : vocabulaire du profil (dict, ou le libellé de ``cle``) — mandat, services professionnels, débours, fidéicommis pour
    le Québec. ``code`` : droit imposé ; sinon droit du dossier s'il est donné, sinon celui du cabinet (la facturation suit le cabinet).
    Ne renomme jamais un terme de procédure (« conclusions », « assignation »…) : aucun texte n'est réécrit ici."""
    if not code:
        code = (droit(desk, matter_id) if matter_id else droit_cabinet(desk)) if desk is not None else DROIT_PAR_DEFAUT
    voc = dict(PROFILS.get(code, PROFILS[DROIT_PAR_DEFAUT])['vocabulaire'])
    return voc.get(cle, cle) if cle else voc


# ------------------------------------------------------------------------------------------------ « ce qui change »
def _fuseau_apres(desk, actuel, nouveau):
    """(fuseau avant, fuseau après, personnalisé) pour un changement de droit du cabinet."""
    avant = fuseau(desk)
    try:
        brut = ((getattr(desk, 'c', None) or {}).get('calendar') or {}).get('timezone')
    except Exception:   # noqa: BLE001
        brut = ''
    personnalise = bool(_valide(brut)) and brut != FUSEAU_INSTALLATION
    return avant, (avant if personnalise else fuseau_du_droit(nouveau)), personnalise


def disponible(desk, code):
    if code not in DROITS_CABINET:
        return False
    if code != 'FR' and desk is not None:   # 5.6.122 (lot PT1) : un pack désactivé n'est plus proposé (rien n'est supprimé)
        try:
            from .droit56122 import desactives
            if code in desactives(desk):
                return False
        except Exception:   # noqa: BLE001 — réglage illisible : le pack reste proposé
            pass
    if code not in DROITS_TELECHARGEABLES:
        return True
    from . import packs56121 as P
    return P._complet(P.origine(desk, code))


def apercu(desk, nouveau):
    """Écran « ce qui change / ce qui ne change pas » pour passer le cabinet au droit ``nouveau`` (aucune écriture)."""
    if not disponible(desk, nouveau):
        raise Stop('droit_non_pris_en_charge')
    actuel = droit_cabinet(desk)
    a, n = profil_du_droit(actuel), profil_du_droit(nouveau)
    f_avant, f_apres, perso = _fuseau_apres(desk, actuel, nouveau)
    lignes = [('Droit applicable du cabinet', a['libelle'], n['libelle'], ''),
              ('Fuseau horaire', f_avant, f_apres, 'fuseau choisi par le cabinet : conservé' if perso else 'un fuseau personnel choisi dans les préférences reste prioritaire'),
              ('Devise', a['devise'], n['devise'], 'nouvelles factures seulement'),
              ('Taxes', a['taxes_libelle'], n['taxes_libelle'], 'nouvelles factures seulement'),
              ('Jours fériés', a['feries_libelle'], n['feries_libelle'], ''),
              ('Délais de procédure', a['regles_delais_libelle'], n['regles_delais_libelle'], 'toujours à vérifier par l’avocat'),
              ('Sources activées par défaut', a['sources_libelle'], n['sources_libelle'], ''),
              ('Registres des entreprises', a['registres_libelle'], n['registres_libelle'], ''),
              ('Masquage avant un envoi externe', 'Formats français, puis canadiens', 'Formats canadiens, puis français' if nouveau == 'CA-QC' else
               'Formats français, puis canadiens', 'les deux familles de formats restent toujours masquées'),
              ('Fonds des clients', a['fonds_clients'], n['fonds_clients'], ''),
              ('Renseignements personnels', a['donnees_personnelles'], n['donnees_personnelles'], '')]
    for k, lib in LIBELLES_FORMATS.items():
        lignes.append(('Format : ' + lib.lower(), a['formats'][k], n['formats'][k], ''))
    if n.get('cadrage_seulement'):   # 5.6.121 (lot CJ, CJ2) : dit d'emblée, en tête de « ce qui change »
        lignes.insert(1, ('Modules métier', 'modules du droit actuel' if not a.get('cadrage_seulement') else NOTE_CADRAGE, NOTE_CADRAGE,
                          'cadrage de l’IA seulement : aucune fonction propre au droit français n’est proposée'))
    elif n.get('ouvert'):   # 5.6.132 : droit ouvert, dit d'emblée aussi
        lignes.insert(1, ('Modules métier', note_droit(actuel) or 'modules du droit actuel', NOTE_OUVERT,
                          'délais, jours fériés, taxes et registres fournis ; aucune fonction propre au droit français n’est proposée'))
    change = [{'rubrique': r, 'avant': x, 'apres': y, 'note': note} for r, x, y, note in lignes if x != y]
    pareil = [{'rubrique': r, 'valeur': x, 'note': note} for r, x, y, note in lignes if x == y]
    ne_change_pas = ['Dossiers existants : leur contenu, leurs échéances et le droit applicable réglé sur leur fiche.',
                     'Factures déjà émises : devise, taxes et mentions conservées.',
                     'Documents existants : modèles, actes, pièces et courriels.',
                     'Réglages déjà personnalisés (fuseau de l’agenda, sources, registres) : conservés.']
    return {'actuel': actuel, 'nouveau': nouveau, 'actuel_libelle': a['libelle'], 'nouveau_libelle': n['libelle'],
            'change': change, 'identique': pareil, 'ne_change_pas': ne_change_pas, 'version': _etat(desk)['version']}


# ------------------------------------------------------------------------------------------------ écritures
def _maintenant():
    return datetime.now(_tz.utc).isoformat(timespec='seconds')


def _cle_ok(cle):
    return bool(re.fullmatch(r'[A-Za-z0-9_.:-]{8,80}', str(cle or '')))


def _oui(v):
    return v is True or str(v).lower() in ('1', 'true', 'oui', 'on')


def enregistrer_droit_cabinet(desk, owner, role, data):
    """Administrateur ; ``data`` : ``droit``, ``version`` (attendue), ``cle`` (idempotence), ``confirme`` (écran « ce qui change » vu)."""
    if role != 'administrateur':
        raise Stop('role_insuffisant')
    ensure_schema(desk)
    cle = str(data.get('cle') or '')
    if not _cle_ok(cle):
        raise Stop('cle_requise')
    actuel = _etat(desk)
    if actuel['cle'] == cle:
        if actuel['droit'] != data.get('droit') or actuel['modifie_par'] != str(owner or '')[:120]:
            raise Stop('version_perimee')
        return {**actuel, 'message': 'Droit applicable du cabinet : %s.' % libelle(actuel['droit'])}
    nouveau = str(data.get('droit') or '')
    if not disponible(desk, nouveau):
        raise Stop('droit_non_pris_en_charge')
    try:
        attendue = int(data.get('version'))
    except (TypeError, ValueError):
        raise Stop('version_perimee') from None
    if attendue != actuel['version']:
        raise Stop('version_perimee')
    if not _oui(data.get('confirme')):
        raise Stop('apercu_requis')
    if nouveau == actuel['droit']:
        raise Stop('droit_inchange')
    from .pause5629 import checkpoint
    checkpoint(desk)
    f_avant, f_apres, _ = _fuseau_apres(desk, actuel['droit'], nouveau)
    etat = {'droit': nouveau, 'version': actuel['version'] + 1, 'cle': cle, 'modifie_par': str(owner or '')[:120], 'modifie_le': _maintenant(),
            'migre_de': actuel['migre_de']}
    desk.db.execute('INSERT OR REPLACE INTO settings VALUES (?,?)', (SETTING, json.dumps(etat, ensure_ascii=False)))
    # Le « droit par défaut » de la bibliothèque des modèles suit le cabinet quand il valait l'ancien droit (un autre choix y est gardé).
    try:
        if _migrer(desk.settings(SETTING_ANCIEN, '') or '') == actuel['droit']:
            desk.db.execute('INSERT OR REPLACE INTO settings VALUES (?,?)', (SETTING_ANCIEN, json.dumps(nouveau)))
    except Exception:   # noqa: BLE001
        pass
    desk.db.commit()
    desk.audit('juridiction56120_droit_cabinet', {'avant': actuel['droit'], 'apres': nouveau, 'version': etat['version'], 'owner': owner,
                                                  'fuseau_avant': f_avant, 'fuseau_apres': f_apres})
    return {**etat, 'message': 'Droit applicable du cabinet : %s. Les dossiers, factures et documents existants ne sont pas modifiés.' % libelle(nouveau)}


def _acces_dossier(desk, owner, role, mid):
    """Identifiant du dossier visible par ce compte, sinon ``introuvable`` (absent ou réservé : même réponse)."""
    mid = str(mid or '').strip()
    if not mid or len(mid) > 200:
        raise Stop('introuvable')
    try:
        from . import dossiers5697 as D
        courant = D.resoudre(desk, mid)
        if courant:
            if not D._visible(desk, D._acteur((owner, role)), courant):
                raise Stop('introuvable')
            return courant
    except Stop:
        raise
    except Exception:   # noqa: BLE001 — registre des dossiers 5.6.97 absent : registre historique
        pass
    from .common import load_matters
    if any(str(m.get('id')) == mid for m in load_matters(desk.c)):
        return mid
    raise Stop('introuvable')


def etat_dossier(desk, matter_id):
    """``{'droit': code ou '', 'effectif': code, 'version': n}`` du dossier (lecture seule)."""
    try:
        row = desk.db.execute('SELECT droit, version FROM juridiction56120_dossiers WHERE matter=?', (str(matter_id),)).fetchone()
    except Exception:   # noqa: BLE001
        row = None
    propre = str(row[0]) if row and row[0] in DROITS_CABINET else ''
    return {'droit': propre, 'effectif': propre or droit_cabinet(desk), 'version': int(row[1]) if row else 0, 'cabinet': droit_cabinet(desk),
            'secondaire': droit_secondaire_dossier(desk, matter_id)}


def enregistrer_droit_dossier(desk, owner, role, matter_id, data):
    """Avocat ou administrateur ; ``data`` : ``droit`` (``''`` : suivre le cabinet), ``version``, ``cle``. Rien d'autre du dossier ne change."""
    if role not in ('administrateur', 'avocat'):
        raise Stop('role_insuffisant')
    ensure_schema(desk)
    mid = _acces_dossier(desk, owner, role, matter_id)
    cle = str(data.get('cle') or '')
    if not _cle_ok(cle):
        raise Stop('cle_requise')
    row = desk.db.execute('SELECT droit, version, cle, modifie_par, secondaire FROM juridiction56120_dossiers WHERE matter=?', (mid,)).fetchone()
    secondaire = str(data.get('secondaire') or '')      # 5.6.122 (lot DM, DM2) : dossier mixte ; absent : le second droit est retiré
    if row and row[2] == cle:
        if row[0] != (data.get('droit') or '') or row[3] != str(owner or '')[:120] or str(row[4] or '') != secondaire:
            raise Stop('version_perimee')
        return {**etat_dossier(desk, mid), 'message': 'Droit applicable du dossier enregistré.'}
    nouveau = str(data.get('droit') or '')
    if nouveau and not disponible(desk, nouveau):
        raise Stop('droit_non_pris_en_charge')
    if secondaire and (not disponible(desk, secondaire) or secondaire == (nouveau or droit_cabinet(desk))):
        raise Stop('droit_non_pris_en_charge' if not disponible(desk, secondaire) else 'second_droit_identique')
    version = int(row[1]) if row else 0
    try:
        attendue = int(data.get('version', version))
    except (TypeError, ValueError):
        raise Stop('version_perimee') from None
    if attendue != version:
        raise Stop('version_perimee')
    from .pause5629 import checkpoint
    checkpoint(desk)
    avant = str(row[0]) if row else ''
    desk.db.execute('INSERT OR REPLACE INTO juridiction56120_dossiers(matter, droit, version, modifie_par, modifie_le, cle, secondaire) VALUES(?,?,?,?,?,?,?)',
                    (mid, nouveau, version + 1, str(owner or '')[:120], _maintenant(), cle, secondaire))
    desk.db.commit()
    desk.audit('juridiction56120_droit_dossier', {'matter': mid, 'avant': avant or 'cabinet', 'apres': nouveau or 'cabinet', 'owner': owner,
                                                  'secondaire': secondaire})
    effectif = nouveau or droit_cabinet(desk)
    texte = 'Droit applicable du dossier : %s%s.' % (libelle(effectif), '' if nouveau else ' (celui du cabinet)')
    if secondaire:
        texte = 'Dossier mixte : %s et %s.' % (libelle(effectif), libelle(secondaire))
    return {**etat_dossier(desk, mid), 'message': texte}


# ------------------------------------------------------------------------------------------------ écrans
def _options(actuel, avec_cabinet=None, desk=None):
    out = ''
    if avec_cabinet:
        out += '<option value=""%s>Celui du cabinet (%s)</option>' % (' selected' if not actuel else '', e(libelle(avec_cabinet)))
    out += ''.join('<option value="%s"%s>%s</option>' % (c, ' selected' if c == actuel else '', e(PROFILS[c]['libelle'])) for c in DROITS_PRIS_EN_CHARGE)
    out += ''.join('<option value="%s"%s>%s (%s)</option>' % (c, ' selected' if c == actuel else '', e(PROFILS[c]['libelle']), e(note_droit(c)))
                   for c in DROITS_OUVERTS + DROITS_CADRAGE if disponible(desk, c))   # 5.6.121 (lot CJ, CJ2) ; 5.6.132 : droits ouverts
    return out


def section_html(desk, prefix, role, args=None):
    """Paramètres › Cabinet › Droit applicable. Lecture seule pour les autres rôles. ``args['droit56120']`` : écran « ce qui change »."""
    args = args or {}
    etat = _etat(desk)
    actuel = etat['droit']
    p = profil_du_droit(actuel)
    resume = ('<dl class="j120-resume"><div><dt>Droit applicable</dt><dd data-j120-droit="%s">%s</dd></div><div><dt>Fuseau horaire</dt><dd>%s</dd></div>'
              '<div><dt>Devise</dt><dd>%s</dd></div><div><dt>Taxes</dt><dd>%s</dd></div></dl>') % (
        e(actuel, quote=True), e(p['libelle']), e(fuseau(desk)), e(p['devise']), e(p['taxes_libelle']))
    note = ('<p class="ax-muted">Le droit du cabinet donne les valeurs par défaut (fuseau, devise, taxes, jours fériés, sources, registres, formats) ; '
            'chacune reste modifiable dans sa rubrique. Un dossier peut relever d’un autre droit : réglez-le sur sa fiche (onglet Juridiction). '
            'Les autres systèmes juridiques restent proposés dans la bibliothèque des modèles.</p>')
    corps = ''
    if role == 'administrateur':
        demande = str(args.get('droit56120') or '')
        corps += ('<form class="j120-choix" method="get" action="%s#juridiction56120"><input type="hidden" name="rubrique" value="cabinet">'
                  '<label>Droit applicable du cabinet <select name="droit56120">%s</select></label>'
                  '<button class="ax-btn ghost" type="submit">Voir ce qui change</button></form>') % (
            e(prefix + '/parametres', quote=True), _options(demande if disponible(desk, demande) else actuel, desk=desk))
        corps += '<a class="ax-btn ghost" href="%s">Télécharger les packs de droit depuis GitHub</a>' % e(prefix + '/packs-de-droit', quote=True)
        if disponible(desk, demande) and demande != actuel:
            a = apercu(desk, demande)
            lignes = ''.join('<tr><th scope="row">%s</th><td>%s</td><td>%s</td><td>%s</td></tr>' % (
                e(x['rubrique']), e(x['avant']), e(x['apres']), e(x['note'])) for x in a['change'])
            pareil = ''.join('<li>%s</li>' % e(x) for x in a['ne_change_pas'])
            corps += ('<div class="j120-apercu" data-j120-apercu="%s" role="region" aria-labelledby="j120-apercu-t"><h3 id="j120-apercu-t">Ce qui change en passant au %s</h3>'
                      '<table class="vf-table j120-table"><caption>Valeurs par défaut du cabinet</caption><thead><tr><th scope="col">Rubrique</th>'
                      '<th scope="col">Aujourd’hui</th><th scope="col">Après</th><th scope="col">Précision</th></tr></thead><tbody>%s</tbody></table>'
                      '<h3>Ce qui ne change pas</h3><ul class="j120-pareil">%s</ul>'
                      '<form class="d97-form j120-confirmer" data-d97-api="%scabinet" data-d97-apres="recharger" novalidate>'
                      '<input type="hidden" name="cle" value="%s"><input type="hidden" name="droit" value="%s"><input type="hidden" name="version" value="%d">'
                      '<input type="hidden" name="confirme" value="1"><div class="d98-actions"><button class="ax-btn" type="submit">Confirmer : %s</button>'
                      '<a class="ax-btn ghost" href="%s">Annuler</a><span class="d97-statut" role="status" aria-live="polite"></span></div></form></div>') % (
                e(demande, quote=True), e(a['nouveau_libelle'].lower()), lignes, pareil, e(PREFIXE, quote=True),
                secrets.token_hex(12), e(demande, quote=True), a['version'], e(a['nouveau_libelle']),
                e(prefix + '/parametres?rubrique=cabinet#juridiction56120', quote=True))
    else:
        corps += '<p class="ax-muted">Seul un administrateur peut changer le droit applicable du cabinet.</p>'
    corps += pratiques_html(desk, role)   # 5.6.122 (lot DM, DM1)
    if sans_modules_nationaux(actuel):   # 5.6.121 (lot PE) : limite annoncée ; profil du cabinet (Québec, France) et Charte de la langue française masqués
        from .premiere_impression56121 import bandeau_html as _bandeau121
        return ('<section class="ax-card j120" id="juridiction56120"><h2>Droit applicable</h2>%s%s%s%s<p class="ax-muted" data-pe121-masque="profil">%s</p>'
                '</section>') % (_bandeau121(desk, 'parametres', code=actuel), resume, note, corps, e(NOTE_PROFIL_MASQUE))
    try:   # 5.6.120 (lot QA2, § 15.1) : profil du cabinet (province d'exercice, ordres et numéros de membre, langues, inscriptions, bureaux)
        from .profil56120 import section_html as _profil_cabinet
        suite = _profil_cabinet(desk, prefix, role)
    except Exception:   # noqa: BLE001 — la section du droit reste utilisable ; l'absence est dite
        suite = ('<section class="ax-card" id="profil56120"><h2>Profil du cabinet</h2><p class="ax-alert" role="status">Section indisponible pour le '
                 'moment.</p></section>')
    try:   # 5.6.120 (lot QD, Q9) : langue et formats (locale fr-CA / en-CA, variantes québécoises, Charte de la langue française)
        from .langue56120 import section_html as _langue120
        suite += _langue120(desk, role)
    except Exception:   # noqa: BLE001
        pass
    if role == 'admin':   # 5.6.121 (lot PK) : profil, jours fériés, taxes, registres, fonctions et trames de chaque droit
        corps += '<p><a class="ax-btn ghost" href="%s">Packs de droit</a></p>' % e(prefix + '/packs-de-droit', quote=True)
    return ('<section class="ax-card j120" id="juridiction56120"><h2>Droit applicable</h2>%s%s%s</section>') % (resume, note, corps) + suite


def pratiques_html(desk, role):
    """DM1 : « Droits pratiqués » — droit principal (devise, taxes, facturation, fuseau) et droits secondaires (analyses et recherches)."""
    principal = droit_cabinet(desk)
    actuels = droits_secondaires_cabinet(desk)
    candidats = [c for c in DROITS_CABINET if c != principal and disponible(desk, c)]
    lib = lambda c: PROFILS[c]['libelle'] if c in PROFILS else libelle(c)   # noqa: E731
    resume = ('<p data-j122-pratiques="%s"><span>Droit principal : %s.</span> <span>%s</span></p>') % (
        e(','.join([principal] + actuels), quote=True), e(lib(principal)),
        e('Droits secondaires : %s.' % ', '.join(lib(c) for c in actuels)) if actuels else e('Aucun droit secondaire.'))
    aide = ('<p class="ax-muted">Un droit secondaire sert aux analyses, aux recherches et aux dossiers mixtes (par exemple un cabinet '
            'franco-espagnol). La devise, les taxes, la facturation et le fuseau suivent toujours le droit principal.</p>')
    formulaire = ''
    if role == 'administrateur' and candidats:
        cases = ''.join('<label class="j122-case"><input type="checkbox" name="pratique.%s"%s> %s</label><small class="ax-muted j122-aide">%s</small>' % (
            e(c, quote=True), ' checked' if c in actuels else '', e(lib(c)),
            e(note_droit(c)[:1].upper() + note_droit(c)[1:] if sans_modules_nationaux(c) else 'Modules vérifiés pour ce droit (délais, sources, modèles)'))
            for c in candidats)
        formulaire = ('<form class="d97-form j122-pratiques" data-d97-api="%spratiques" data-d97-apres="recharger" novalidate>'
                      '<input type="hidden" name="cle" value="%s"><input type="hidden" name="version" value="%d">'
                      '<fieldset><legend>Droits secondaires (trois au plus)</legend>%s</fieldset>'
                      '<div class="d98-actions"><button class="ax-btn" type="submit">Enregistrer les droits pratiqués</button>'
                      '<span class="d97-statut" role="status" aria-live="polite"></span></div></form>') % (
            e(PREFIXE, quote=True), secrets.token_hex(12), _secondaires_bruts(desk)['version'], cases)
    return '<div class="j122-bloc" id="droits-pratiques56122"><h3>Droits pratiqués</h3>%s%s%s</div>' % (resume, aide, formulaire)


def _options_second(actuel, premier, desk):
    out = '<option value=""%s>Aucun (un seul droit)</option>' % (' selected' if not actuel else '')
    for c in DROITS_CABINET:
        if c != premier and disponible(desk, c):
            out += '<option value="%s"%s>%s</option>' % (c, ' selected' if c == actuel else '', e(PROFILS[c]['libelle'] if c in PROFILS else libelle(c)))
    return out


def montage_fiche(desk, acteur, prefix, m):
    """Onglet Juridiction de la fiche du dossier : carte « Droit applicable » ; ne lève jamais (le reste de l'onglet reste utilisable)."""
    try:
        from . import dossiers5697 as D
        a = D._acteur(acteur)
        mid = str((m or {}).get('id') or '')
        if not mid:
            return ''
        etat = etat_dossier(desk, mid)
        # 5.6.121 (lot PE) : libellé tel qu'il s'affiche (seule l'initiale en minuscule : « droit anglais (Angleterre et pays de Galles) ») et
        # deux phrases séparées, chacune traduite à la sortie
        if sans_modules_nationaux(etat['effectif']):
            lib = libelle_affiche(etat['effectif'])
            texte = 'Ce dossier relève du %s.' % (lib[:1].lower() + lib[1:])
            suit = '' if etat['droit'] else ' <span>Il suit le droit du cabinet.</span>'
        else:   # FR et CA-QC : même texte, en deux phrases séparées (5.6.122 : chacune traduite à la sortie, comme ci-dessus)
            texte = 'Ce dossier relève du %s.' % libelle(etat['effectif']).lower()
            suit = '' if etat['droit'] else ' <span>Il suit le droit du cabinet.</span>'
        formulaire = ''
        if a.role in ('administrateur', 'avocat'):
            formulaire = ('<form class="d97-form d98-form j120-dossier" data-d97-api="%s" data-d97-apres="recharger" novalidate>'
                          '<input type="hidden" name="cle" value="%s"><input type="hidden" name="version" value="%d">'
                          '<label class="d98-champ">Droit applicable<select name="droit">%s</select><span class="d97-erreur" data-erreur="droit" role="alert"></span></label>'
                          '<label class="d98-champ">Second droit (dossier mixte)<select name="secondaire">%s</select>'
                          '<span class="d97-erreur" data-erreur="secondaire" role="alert"></span></label>'
                          '<div class="d98-actions"><button class="ax-btn" type="submit">Enregistrer</button>'
                          '<span class="d97-statut" role="status" aria-live="polite"></span></div></form>') % (
                e(PREFIXE + 'dossier/' + quote(mid, safe=''), quote=True), secrets.token_hex(12), etat['version'], _options(etat['droit'], etat['cabinet'], desk),
                _options_second(etat['secondaire'], etat['effectif'], desk))
        bandeau = ''
        if sans_modules_nationaux(etat['effectif']):   # 5.6.121 (lot PE)
            from .premiere_impression56121 import bandeau_html as _bandeau121
            bandeau = _bandeau121(desk, 'dossier', code=etat['effectif'])
        mixte = ''
        if etat['secondaire']:   # 5.6.122 (lot DM, DM2)
            l2 = libelle_affiche(etat['secondaire'])
            mixte = (' <span data-j122-second="%s">Dossier mixte : il relève aussi du %s. Chaque analyse est faite par droit, puis une synthèse '
                     'signale les points de conflit.</span>') % (e(etat['secondaire'], quote=True), e(l2[:1].lower() + l2[1:]))
        carte = ('<section class="d79-card j120-carte" id="juridiction56120-dossier" aria-labelledby="j120-dossier-t"><div class="d79-card-head">'
                 '<h2 id="j120-dossier-t">Droit applicable</h2></div>%s<p data-j120-effectif="%s"><span>%s</span>%s%s</p><p class="ax-muted">Le droit du dossier pilote ses délais, '
                 'ses sources, ses modèles et le masquage avant un envoi externe ; la facturation suit le droit du cabinet.</p>%s</section>') % (
            bandeau, e(etat['effectif'], quote=True), e(texte), suit, mixte, formulaire)
        if droit_ouvert(etat['effectif']):   # 5.6.132 : mêmes rubriques masquées ; les délais du pays sont dans le calculateur
            return carte + ('<p class="ax-muted" data-pe121-masque="dossier">%s</p><p><a class="ax-btn ghost" data-j132-delais href="%s">Délais de procédure</a></p>') % (
                e(NOTE_DOSSIER_OUVERT), e(prefix + CALCULATEUR, quote=True))
        if cadrage_seulement(etat['effectif']):   # 5.6.121 (lot PE) : ni profil territorial canadien, ni registres du Québec, ni délais QC/FR
            return carte + '<p class="ax-muted" data-pe121-masque="dossier">%s</p>' % e(NOTE_DOSSIER_MASQUE)
    except Exception:   # noqa: BLE001
        return ''
    try:   # 5.6.120 (lot QA2, § 15.1) : profil territorial du dossier (droits applicables, juridiction, district, langues, dates) ; ne lève jamais
        from .profil56120 import carte_dossier
        carte += carte_dossier(desk, acteur, prefix, m)
    except Exception:   # noqa: BLE001
        pass
    try:   # 5.6.120 (lot QB, § 15.3, 15.4, 15.8) : délais québécois, actes et dépôt, ouverture de mandat, modèles (rien pour un dossier français)
        from .quebec_web56120 import montage_fiche as _quebec
        carte += _quebec(desk, acteur, prefix, m)
    except Exception:   # noqa: BLE001
        pass
    try:   # 5.6.120 (lot QD, Q6) : registres des entreprises (Québec, Canada) — régime choisi, liens guidés, constats ; ne lève jamais
        from .registres_qc56120 import carte_dossier as _registres120
        carte += _registres120(desk, acteur, prefix, m)
    except Exception:   # noqa: BLE001
        pass
    return carte


# ------------------------------------------------------------------------------------------------ routes
def message(code):
    if code in MESSAGES:
        return MESSAGES[code]
    try:   # 5.6.120 (lot QA2) : messages du profil du cabinet et du dossier
        from .profil56120 import MESSAGES as _messages_profil
        if code in _messages_profil:
            return _messages_profil[code]
    except ImportError:
        pass
    from .erreurs5634 import explain
    return explain(code)


def allowed(role, method, api_):
    reste = str(api_ or '').split('?', 1)[0]
    if not reste.startswith(PREFIXE) or role not in ('administrateur', 'avocat', 'assistant'):
        return False
    action = reste[len(PREFIXE):].strip('/')
    if method in ('GET', 'HEAD'):
        return action == 'profil' or (action == 'apercu' and role == 'administrateur')
    if method != 'POST':
        return False
    if action in ('cabinet', 'profil-cabinet', 'pratiques'):   # 5.6.120 (lot QA2) : profil du cabinet ; 5.6.122 (DM1) : droits pratiqués
        return role == 'administrateur'
    return (action.startswith('dossier/') or action.startswith('profil-dossier/')) and role in ('administrateur', 'avocat')


def api(env, desk, auth, prefix, name, args, method):
    """Routes ``/api440/m56120/juridiction/<action>`` : ``profil`` (GET, trois rôles ; ``?dossier=``) ; ``apercu`` (GET, administrateur ;
    ``?droit=``) ; ``cabinet`` (POST, administrateur) ; ``dossier/<id>`` (POST, avocat ou administrateur). CSRF, 409, no-store."""
    from .web567 import actor
    owner, role = actor(env)

    def out(data, status='200 OK'):
        return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(data, ensure_ascii=False, default=str),
                'headers': [('Cache-Control', 'private, no-store')]}
    try:
        action = str(name).split('?', 1)[0][len(PREFIXE):].strip('/')
        if not allowed(role, method, name):
            raise Stop('role_insuffisant')
        args = args or {}
        if method in ('GET', 'HEAD'):
            if action == 'apercu':
                return out(apercu(desk, str(args.get('droit') or '')))
            mid = str(args.get('dossier') or '')
            if mid:
                mid = _acces_dossier(desk, owner, role, mid)
            rendu = {'profil': profil(desk, mid or None), 'fuseau': fuseau(desk), 'droit_cabinet': droit_cabinet(desk)}
            from . import profil56120 as P   # 5.6.120 (lot QA2) : profil du cabinet et du dossier, champs à demander, consigne de l'assistant
            rendu['cabinet_profil'] = P.resume_cabinet(desk)
            if mid:
                rendu.update(dossier_profil=P.profil_dossier(desk, mid), a_demander=P.manquants_dossier(desk, mid),
                             consigne_assistant=P.consigne_assistant(desk, mid))
            return out(rendu)
        length = str(env.get('CONTENT_LENGTH') or '0')
        if length.isdigit() and int(length) > (24000 if action.startswith('profil-') else 4000):   # 5.6.120 (lot QA2) : formulaires du profil
            raise Stop('requete_trop_longue')
        from .web440 import check_post
        data = check_post(env, auth)
        if action == 'cabinet':
            return out(enregistrer_droit_cabinet(desk, owner, role, data))
        if action == 'pratiques':   # 5.6.122 (lot DM, DM1)
            return out(enregistrer_droits_secondaires(desk, owner, role, data))
        from urllib.parse import unquote
        if action == 'profil-cabinet' or action.startswith('profil-dossier/'):   # 5.6.120 (lot QA2)
            from . import profil56120 as P
            if action == 'profil-cabinet':
                return out(P.enregistrer_profil_cabinet(desk, owner, role, data))
            mid = _acces_dossier(desk, owner, role, unquote(action[len('profil-dossier/'):]))
            return out(P.enregistrer_profil_dossier(desk, owner, role, mid, data))
        return out(enregistrer_droit_dossier(desk, owner, role, unquote(action[len('dossier/'):]), data))
    except Stop as ex:
        code = str(ex).split(':')[0]
        corps = {'error': code, 'message': message(code)}
        if isinstance(getattr(ex, 'champs', None), dict) and ex.champs:   # 5.6.120 (lot QA2) : message par champ (formulaires du profil)
            corps['champs'] = ex.champs
        return out(corps, STATUTS.get(code, '422 Unprocessable Entity'))
