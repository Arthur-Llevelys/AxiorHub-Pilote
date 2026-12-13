"""5.6.117 (lot C, C1) : questionnaire natif → convention d'honoraires et lettre de mission d'une mission de conseil.

Décision (cahier 5.6.117, C1, validé par l'avocat le 2026-12-04) : première mission complète « convention d'honoraires + lettre de
mission » pour une mission de conseil, sur la fiche du dossier (vue ``mission-conseil``, ouverte depuis l'onglet Gestion). Aucune page
indépendante, aucune deuxième gestion des dossiers.

**Préremplissage sourcé, calculé à la lecture (aucune écriture pendant l'affichage)** : fiche du dossier (client, référence, avocat
responsable), Parties du dossier (``fiche5698`` : clients, type de personne, SIREN, adresse, courriel), Contacts reliés (CRM ``crm5636``) et
leurs champs de registre confirmés (``fiche_registre5688``), demande de mission (``mission5697`` : objet), profil du cabinet
(``cabinet_profile5689``), barème du cabinet (``catalogue56109`` : prestation de conseil publiée et en vigueur, calcul déterministe ; à
défaut le taux horaire CONFIRMÉ de ``honoraires5653``), et, si l'administrateur l'a réglé, les réponses reprises d'un questionnaire
Docassemble approuvé (``docassemble56117``). Chaque valeur montre sa source.

**Règles** :
- deux sources qui donnent deux valeurs différentes ne sont jamais départagées : la valeur est « contradictoire » et devient une question ;
- seules les questions manquantes (ou contradictoires) sont posées ; les autres valeurs sont reprises et peuvent être corrigées ;
- une réponse de l'avocat est gardée à part (``questionnaire56117.reponses``) et prime toujours : un nouveau préremplissage (nouvelle
  partie, fiche CRM modifiée, barème republié) ne l'écrase jamais ; l'écart avec la source est seulement signalé. Seul l'avocat la retire ;
- les plusieurs clients d'un dossier : le client retenu (réponse ou valeur unique) filtre les autres données du client ;
- honoraires : jamais calculés par un modèle ; une prestation à compléter pose ses critères comme questions ; « à chiffrer » ou une
  convention déjà signée sont dits, rien n'est inventé.

**Production** (avocat ou administrateur, contrôle de version de la fiche, clé d'idempotence, audit) : pour chaque document choisi, le
MODÈLE WORD DU CABINET validé de ce type (``modele_docx56109`` : zones « axh:… » remplies dans une copie, styles, numérotation, en-têtes et
pieds conservés, contrôle avant écriture, création exclusive dans le dossier, relecture et second contrôle, registre commun des
livrables). Puis le PDF : conversion par LibreOffice (``pieces510.docx_to_pdf``), PDF rouvert (pages comptées, texte relu : chaque valeur
remplie doit s'y retrouver), écrit à côté du Word sous un nom libre (aucun fichier existant n'est remplacé), relu et inscrit au registre des
livrables. Le document n'est jamais envoyé : l'avocat le relit, puis peut lancer « Préparer la signature » existante
(``connexions5652``, opération préparée puis validée sur sa fiche).

Tout fonctionne IA en pause (aucun appel à un modèle). Dossier absent ou réservé : même 404 neutre. Limites : la mise en page du PDF
dépend de LibreOffice et des polices du poste ; une conversion indisponible laisse le Word produit et le dit ; les trames d'exemple
(``trames56117``) ne sont pas des actes conformes.
"""
from datetime import date
from html import escape as e
import hashlib
import io
import json
from pathlib import PurePosixPath
import re
import sqlite3
import uuid

from .common import Stop, fold

PREFIXE = 'm56117/questionnaire/'
VUE = 'mission-conseil'
MISSION = 'conseil'
SERVICE = 'questionnaire56117'
LECTURES = ('etat',)
ECRITURES = ('repondre', 'effacer', 'produire', 'trame')
ROLES_ACTION = ('administrateur', 'avocat')
CLE = re.compile(r'^[A-Za-z0-9_.:-]{8,64}$')
MAX_POST = 60_000
PDF = 'application/pdf'
TYPES_DOC = {'convention_honoraires': 'Convention d’honoraires', 'lettre_mission': 'Lettre de mission'}
GROUPES = (('client', 'Client'), ('mission', 'Mission'), ('honoraires', 'Honoraires'), ('cabinet', 'Cabinet et signature'))
TYPES_PERSONNE = {'physique': 'Personne physique', 'morale': 'Personne morale'}


def _c(cle, libelle, groupe, type_='texte', requis=False, aide='', options=None, maxi=300):
    return {'cle': cle, 'libelle': libelle, 'groupe': groupe, 'type': type_, 'requis': requis, 'aide': aide, 'options': options or {}, 'maxi': maxi}


CHAMPS = (
    _c('client_nom', 'Nom ou dénomination du client', 'client', requis=True),
    _c('client_type', 'Personne physique ou morale', 'client', 'choix', options=TYPES_PERSONNE),
    _c('client_forme', 'Forme juridique', 'client', maxi=120),
    _c('client_siren', 'SIREN', 'client', maxi=11, aide='Neuf chiffres (personne morale).'),
    _c('client_adresse', 'Adresse du client', 'client', 'zone', requis=True, maxi=400),
    _c('client_courriel', 'Courriel du client', 'client', 'courriel', maxi=160),
    _c('client_representant', 'Représenté par (nom et qualité)', 'client', maxi=200),
    _c('objet_mission', 'Objet de la mission', 'mission', 'zone', requis=True, maxi=2000),
    _c('perimetre', 'Diligences comprises', 'mission', 'zone', requis=True, maxi=4000, aide='Une diligence par ligne.'),
    _c('exclusions', 'Diligences non comprises', 'mission', 'zone', maxi=4000, aide='Une diligence par ligne.'),
    _c('date_debut', 'Date de début de la mission', 'mission', 'date', maxi=10),
    _c('droit_applicable', 'Droit applicable', 'mission', maxi=120),
    _c('prestation', 'Prestation du barème', 'honoraires', 'prestation'),
    _c('honoraires_mode', 'Mode de calcul des honoraires', 'honoraires', requis=True, maxi=200),
    _c('honoraires_montant', 'Montant des honoraires', 'honoraires', requis=True, maxi=300),
    _c('honoraires_detail', 'Détail du calcul', 'honoraires', 'zone', maxi=4000),
    _c('honoraires_tva', 'TVA', 'honoraires', maxi=300),
    _c('provision', 'Provision', 'honoraires', maxi=300),
    _c('modalites_paiement', 'Modalités de paiement', 'honoraires', 'zone', maxi=1000),
    _c('cabinet_nom', 'Nom du cabinet', 'cabinet', requis=True, maxi=200),
    _c('cabinet_barreau', 'Barreau', 'cabinet', maxi=120),
    _c('cabinet_adresse', 'Adresse du cabinet', 'cabinet', 'zone', maxi=400),
    _c('avocat_nom', 'Avocat en charge de la mission', 'cabinet', requis=True, maxi=200),
    _c('lieu_signature', 'Lieu de signature', 'cabinet', maxi=120),
)
PAR_CLE = {c['cle']: c for c in CHAMPS}
CALCULEES = {'dossier_reference': 'Référence du dossier', 'dossier_titre': 'Intitulé du dossier', 'date_document': 'Date du document',
             'honoraires_source': 'Origine du montant des honoraires'}
ZONES = tuple(c['cle'] for c in CHAMPS if c['cle'] != 'prestation') + tuple(CALCULEES)
CHAMPS_CLIENT = ('client_type', 'client_forme', 'client_siren', 'client_adresse', 'client_courriel', 'client_representant')
SOURCES = {'dossier': 'Fiche du dossier', 'partie': 'Parties du dossier', 'crm': 'Contacts (CRM)', 'registre': 'Registre des entreprises',
           'demande': 'Demande de mission', 'cabinet': 'Paramètres › Cabinet', 'bareme': 'Barème du cabinet',
           'taux': 'Paramètres › Prestations et honoraires', 'docassemble': 'Questionnaire Docassemble'}
ORIGINES = {'avocat': 'Réponse de l’avocat', 'source': 'Repris du dossier', 'contradiction': 'Valeurs contradictoires', 'manquant': 'À compléter',
            'attente': 'Repris du client choisi'}
ETATS_PDF = {'verifie': 'PDF vérifié', 'a_relire': 'PDF produit : textes à relire', 'indisponible': 'Conversion PDF indisponible sur ce poste',
             'non_conforme': 'PDF illisible : non retenu', 'a_verifier': 'Écriture du PDF non confirmée'}
MOIS = ('janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août', 'septembre', 'octobre', 'novembre', 'décembre')

EXPORT = (('dossiers', 'questionnaires_de_mission', 'questionnaire56117', 'desk.sqlite3', 'matter'),
          ('dossiers', 'historique_des_questionnaires', 'questionnaire56117_historique', 'desk.sqlite3', 'matter'),
          ('dossiers', 'documents_de_mission_produits', 'questionnaire56117_productions', 'desk.sqlite3', 'matter'))
EXPORT_EXCLUES = (('questionnaire56117_ops', 'Suivi technique du logiciel (reçus d’idempotence du questionnaire), sans contenu propre au cabinet.'),)

SCHEMA = '''
CREATE TABLE IF NOT EXISTS questionnaire56117(matter TEXT NOT NULL, mission TEXT NOT NULL, reponses TEXT NOT NULL DEFAULT '{}',
  revision INTEGER NOT NULL DEFAULT 0, cree_par TEXT NOT NULL, cree_le TEXT NOT NULL, maj_par TEXT NOT NULL, maj_le TEXT NOT NULL,
  PRIMARY KEY(matter, mission));
CREATE TABLE IF NOT EXISTS questionnaire56117_historique(id INTEGER PRIMARY KEY AUTOINCREMENT, matter TEXT NOT NULL, mission TEXT NOT NULL,
  champ TEXT NOT NULL, avant TEXT NOT NULL DEFAULT '', apres TEXT NOT NULL DEFAULT '', source_retenue TEXT NOT NULL DEFAULT '',
  acteur TEXT NOT NULL, le TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS questionnaire56117_historique_m ON questionnaire56117_historique(matter, mission, id);
CREATE TABLE IF NOT EXISTS questionnaire56117_productions(id TEXT PRIMARY KEY, matter TEXT NOT NULL, mission TEXT NOT NULL, acteur TEXT NOT NULL,
  cle TEXT NOT NULL, type_acte TEXT NOT NULL, revision INTEGER NOT NULL, modele_id TEXT NOT NULL, modele_version INTEGER NOT NULL,
  production_id TEXT NOT NULL DEFAULT '', etat_docx TEXT NOT NULL DEFAULT '', docx_chemin TEXT NOT NULL DEFAULT '', docx_sha256 TEXT NOT NULL DEFAULT '',
  pdf_chemin TEXT NOT NULL DEFAULT '', pdf_sha256 TEXT NOT NULL DEFAULT '', pdf_pages INTEGER NOT NULL DEFAULT 0, etat_pdf TEXT NOT NULL DEFAULT '',
  controle_pdf TEXT NOT NULL DEFAULT '{}', valeurs TEXT NOT NULL DEFAULT '{}', provenance TEXT NOT NULL DEFAULT '{}', titre TEXT NOT NULL DEFAULT '',
  cree_le TEXT NOT NULL, maj_le TEXT NOT NULL, UNIQUE(acteur, cle, type_acte));
CREATE INDEX IF NOT EXISTS questionnaire56117_productions_m ON questionnaire56117_productions(matter, cree_le);
CREATE TABLE IF NOT EXISTS questionnaire56117_ops(acteur TEXT NOT NULL, cle TEXT NOT NULL, empreinte TEXT NOT NULL, etat TEXT NOT NULL,
  resultat TEXT NOT NULL DEFAULT '{}', le TEXT NOT NULL, PRIMARY KEY(acteur, cle));
'''
STATUTS = {'introuvable': '404 Not Found', 'role_insuffisant': '403 Forbidden', 'origine_ou_csrf_refuse': '403 Forbidden', 'version_perimee': '409 Conflict',
           'cle_reutilisee': '409 Conflict', 'operation_en_cours': '409 Conflict', 'questionnaire_incomplet': '409 Conflict', 'modele_a_valider': '409 Conflict',
           'zones_inconnues': '409 Conflict', 'modele_modifie': '409 Conflict', 'controle_docx_echoue': '409 Conflict',
           'requete_trop_longue': '413 Payload Too Large', 'controle_acces_indisponible': '503 Service Unavailable'}
MESSAGES = {
    'introuvable': 'Dossier introuvable, ou non accessible avec vos droits.',
    'role_insuffisant': 'Seuls l’avocat et l’administrateur répondent au questionnaire et produisent les documents.',
    'origine_ou_csrf_refuse': 'Session expirée ou origine refusée : rechargez la page.',
    'version_perimee': 'Le questionnaire a changé entre-temps : rechargez la page. Rien n’a été modifié.',
    'cle_reutilisee': 'Cette demande a déjà servi pour une autre action : rechargez la page.',
    'cle_requise': 'Demande incomplète : rechargez la page.',
    'operation_en_cours': 'Cette action est déjà en cours : patientez puis rechargez la page.',
    'champ_inconnu': 'Question inconnue : rechargez la page.',
    'valeur_invalide': 'Valeur invalide : vérifiez la saisie.',
    'aucune_reponse': 'Aucune réponse saisie.',
    'questionnaire_incomplet': 'Questions obligatoires sans réponse : complétez-les avant de produire les documents.',
    'documents_requis': 'Choisissez au moins un document à produire.',
    'modele_a_valider': 'Aucun modèle Word validé pour ce document : importez le modèle du cabinet (ou la trame d’exemple) puis faites-le valider par un avocat dans Produire › Modèles.',
    'zones_inconnues': 'Le modèle Word contient des zones que le questionnaire ne connaît pas : renommez-les ou ajoutez-les au modèle (liste ci-dessous).',
    'modele_modifie': 'La copie du modèle a changé hors de l’application : rien n’a été produit.',
    'controle_docx_echoue': 'Le document rempli n’a pas passé le contrôle : rien n’a été écrit.',
    'type_inconnu': 'Type de document inconnu.',
    'requete_trop_longue': 'Demande trop longue.',
    'controle_acces_indisponible': 'Contrôle des accès indisponible : réessayez dans un instant.',
}


# ------------------------------------------------------------------------------------------------ schéma, accès, idempotence
def ensure_schema(desk):
    """Démarrage (``Desk._prepare``) ; filet de sécurité des écritures. Sans changement : aucune écriture."""
    noms = re.findall(r'CREATE\s+(?:TABLE|INDEX)\s+IF\s+NOT\s+EXISTS\s+(\w+)', SCHEMA)
    existants = {r[0] for r in desk.db.execute('SELECT name FROM sqlite_master')}
    if any(n not in existants for n in noms):
        if desk.db.in_transaction:
            desk.db.commit()
        desk.db.executescript(SCHEMA)
        desk.db.commit()


def message(code):
    return MESSAGES.get(code, 'Demande refusée.')


def _acces(desk, acteur, mid):
    """(acteur normalisé, identifiant courant, ligne du registre) ; dossier absent, réservé ou illisible : le même 404 neutre."""
    from . import acces5697, fiche5698
    mid = str(mid or '')[:120]
    try:
        a = acces5697.exiger(desk, acteur, dossier_id=mid)
        did = fiche5698._dossier(desk, a, mid)
        row = desk.db.execute('SELECT * FROM dossiers5697 WHERE id=?', (did,)).fetchone()
    except Stop as ex:
        if str(ex) == 'controle_acces_indisponible':
            raise
        raise Stop('introuvable') from None
    if not row:
        raise Stop('introuvable')
    return a, did, dict(row)


def _acces_lecture(desk, acteur, mid):
    """5.6.118 (lot H, H1) : accès sans aucune écriture, pour la carte « Informations à compléter » du lecteur commun (lecture des volets
    et d'« À relire » : rien n'est écrit, pas même une migration du registre des dossiers). Registre absent ou dossier inconnu : le même 404
    neutre (la carte se passe alors du questionnaire)."""
    from . import acces5697
    mid = str(mid or '')[:120]
    try:
        a = acces5697.exiger(desk, acteur, dossier_id=mid)
    except Stop as ex:
        if str(ex) == 'controle_acces_indisponible':
            raise
        raise Stop('introuvable') from None
    if not _table(desk, 'dossiers5697'):
        raise Stop('introuvable')
    row = desk.db.execute('SELECT * FROM dossiers5697 WHERE id=?', (mid,)).fetchone()
    if not row:
        raise Stop('introuvable')
    return a, mid, dict(row)


def _parties_lecture(desk, did):
    """Parties du registre lues telles quelles (aucune migration) ; registre pas encore préparé : aucune partie."""
    from . import fiche5698
    if not _table(desk, 'dossier_parties5697'):
        return []
    try:
        rows = desk.db.execute('SELECT * FROM dossier_parties5697 WHERE dossier_id=?', (did,)).fetchall()
        noms = {r['id']: r['nom'] for r in rows}
        return [fiche5698._vue_partie(r, noms) for r in rows]
    except (IndexError, KeyError, sqlite3.Error):   # colonnes ajoutées par la fiche pas encore créées : rien n'est lu, rien n'est écrit
        return []


def _executer(desk, compte, cle, parametres, fn):
    """Une commande = un effet : même clé et mêmes paramètres → même reçu ; autre usage de la clé → ``cle_reutilisee`` (409)."""
    cle = str(cle or '')
    if not CLE.match(cle):
        raise Stop('cle_requise')
    trace = hashlib.sha256(json.dumps(parametres, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()
    row = desk.db.execute('SELECT empreinte, etat, resultat FROM questionnaire56117_ops WHERE acteur=? AND cle=?', (compte, cle)).fetchone()
    if row:
        if row[0] != trace:
            raise Stop('cle_reutilisee')
        if row[1] == 'fait':
            return {**json.loads(row[2]), 'rejoue': True}
        raise Stop('operation_en_cours')
    desk.db.execute("INSERT INTO questionnaire56117_ops(acteur,cle,empreinte,etat,le) VALUES(?,?,?,'en_cours',?)", (compte, cle, trace, desk.now()))
    desk.db.commit()
    try:
        out = fn()
    except BaseException:
        if desk.db.in_transaction:
            desk.db.rollback()
        desk.db.execute('DELETE FROM questionnaire56117_ops WHERE acteur=? AND cle=?', (compte, cle))   # refus : rien n'a été fait, la clé reste utilisable
        desk.db.commit()
        raise
    desk.db.execute("UPDATE questionnaire56117_ops SET etat='fait', resultat=? WHERE acteur=? AND cle=?", (json.dumps(out, ensure_ascii=False, default=str), compte, cle))
    desk.db.commit()
    return out


def _lire(desk, did, lecture=False):
    if lecture and not _table(desk, 'questionnaire56117'):   # 5.6.118 (lot H, H1) : lecture sans écriture, aucune table créée
        return {'reponses': {}, 'revision': 0, 'maj_par': '', 'maj_le': ''}
    if not lecture:
        ensure_schema(desk)
    row = desk.db.execute('SELECT reponses, revision, maj_par, maj_le FROM questionnaire56117 WHERE matter=? AND mission=?', (did, MISSION)).fetchone()
    if not row:
        return {'reponses': {}, 'revision': 0, 'maj_par': '', 'maj_le': ''}
    try:
        reponses = json.loads(row['reponses'] or '{}')
    except ValueError:
        reponses = {}
    return {'reponses': reponses if isinstance(reponses, dict) else {}, 'revision': int(row['revision']), 'maj_par': row['maj_par'], 'maj_le': row['maj_le']}


# ------------------------------------------------------------------------------------------------ valeurs : normalisation et formats
def norme(valeur, cle=''):
    """Forme de comparaison (jamais affichée) : casse, accents, ponctuation et espaces neutralisés ; SIREN réduit à ses chiffres."""
    texte = str(valeur or '')
    if cle == 'client_siren':
        return re.sub(r'\D', '', texte)
    return re.sub(r'[\W_]+', ' ', fold(texte)).strip()


def date_fr(valeur):
    try:
        d = date.fromisoformat(str(valeur or '')[:10])
    except ValueError:
        return str(valeur or '')
    return '%d%s %s %d' % (d.day, 'er' if d.day == 1 else '', MOIS[d.month - 1], d.year)


def _siren_valide(texte):
    chiffres = re.sub(r'\D', '', texte)
    if len(chiffres) != 9:
        return False
    total = 0
    for i, ch in enumerate(reversed(chiffres)):
        n = int(ch) * (2 if i % 2 else 1)
        total += n - 9 if n > 9 else n
    return total % 10 == 0


def valider_valeur(champ, valeur, options=None):
    """Valeur saisie par l'avocat, contrôlée selon le type de la question ; rend le texte retenu ou lève ``valeur_invalide``."""
    if not isinstance(valeur, (str, int, float)) or isinstance(valeur, bool):
        raise Stop('valeur_invalide')
    texte = str(valeur).replace('\r\n', '\n').strip()
    spec = PAR_CLE.get(champ)
    maxi = spec['maxi'] if spec else 300
    if not texte or len(texte) > maxi or any(ord(c) < 32 and c not in '\n\t' for c in texte) or any(0xD800 <= ord(c) <= 0xDFFF for c in texte):
        raise Stop('valeur_invalide')
    type_ = spec['type'] if spec else 'texte'
    if type_ != 'zone' and '\n' in texte:
        raise Stop('valeur_invalide')
    if type_ == 'date':
        try:
            date.fromisoformat(texte)
        except ValueError:
            raise Stop('valeur_invalide') from None
    elif type_ == 'courriel' and not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+', texte):
        raise Stop('valeur_invalide')
    elif type_ == 'choix' and texte not in spec['options']:
        raise Stop('valeur_invalide')
    elif type_ == 'prestation' and texte not in (options or {}):
        raise Stop('valeur_invalide')
    elif champ == 'client_siren' and not _siren_valide(texte):
        raise Stop('valeur_invalide')
    return texte


def affichage(champ, valeur):
    """Texte montré à l'écran et écrit dans le document (dates en toutes lettres, type de personne en clair)."""
    spec = PAR_CLE.get(champ) or {}
    if valeur in (None, ''):
        return ''
    if spec.get('type') == 'date':
        return date_fr(valeur)
    if spec.get('type') == 'choix':
        return spec['options'].get(valeur, valeur)
    return str(valeur)


# ------------------------------------------------------------------------------------------------ sources du dossier
def _table(desk, nom):
    return bool(desk.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (nom,)).fetchone())


def _jour(texte):
    return date_fr(str(texte or '')[:10]) if re.match(r'\d{4}-\d{2}-\d{2}', str(texte or '')) else ''


def candidats(desk, a, did, dossier, lecture=False):
    """{champ: [{valeur, source, libelle, client}]} : chaque valeur trouvée avec sa source. Lecture seule ; une source illisible est sautée
    (elle n'invente rien et n'empêche pas les autres). 5.6.118 (lot H, H1) : ``lecture`` — parties lues sans passer par la fiche (aucune
    migration du registre) ; Docassemble lu seulement si ses tables existent."""
    out = {}

    def ajouter(champ, valeur, source, detail='', client=None):
        texte = str(valeur or '').strip()
        if not texte or champ not in PAR_CLE:
            return
        if champ == 'client_type' and texte not in TYPES_PERSONNE:
            return
        libelle = SOURCES[source] + ((' — ' + detail) if detail else '')
        liste = out.setdefault(champ, [])
        if not any(c['source'] == source and c['libelle'] == libelle and c['valeur'] == texte for c in liste):
            liste.append({'valeur': texte, 'source': source, 'libelle': libelle, 'client': client})

    if dossier.get('client'):
        ajouter('client_nom', dossier['client'], 'dossier', 'client inscrit sur la fiche')
    try:   # 5.6.120 (lot QA) : « Droit applicable » de la fiche du dossier (juridiction56120), le même champ pour toutes les clés droit_applicable
        from . import juridiction56120 as J
        propre = J.droit_dossier(desk, did)
        if propre:
            ajouter('droit_applicable', J.libelle(propre), 'dossier', 'droit applicable du dossier')
        elif J.droit_cabinet(desk) != J.DROIT_PAR_DEFAUT:
            ajouter('droit_applicable', J.libelle(J.droit_cabinet(desk)), 'cabinet', 'droit applicable du cabinet')
    except Exception:   # noqa: BLE001 — réglage illisible : la question reste posée
        pass
    resp = str(dossier.get('responsable') or '')
    if resp and '@' not in resp:
        ajouter('avocat_nom', resp, 'dossier', 'avocat responsable')
    contacts = set()
    try:
        from . import fiche5698
        for p in (_parties_lecture(desk, did) if lecture else fiche5698.parties(desk, a, did)['parties']):
            if p.get('role') != 'client':
                continue
            detail = 'lue dans une pièce, validée par le cabinet' if p.get('provenance') == 'piece' else 'saisie du cabinet'
            nom = p.get('nom') or ''
            ajouter('client_nom', nom, 'partie', detail, nom)
            ajouter('client_type', p.get('type_personne'), 'partie', detail, nom)
            ajouter('client_siren', p.get('siren'), 'partie', detail, nom)
            ajouter('client_adresse', p.get('adresse'), 'partie', detail, nom)
            ajouter('client_courriel', p.get('courriel'), 'partie', detail, nom)
            if p.get('contact_id'):
                contacts.add(p['contact_id'])
    except Stop:
        pass
    if _table(desk, 'contact_links5636') and _table(desk, 'contacts5636'):
        for r in desk.db.execute("SELECT contact FROM contact_links5636 WHERE matter=? AND role='client'", (did,)):
            contacts.add(r['contact'])
        for cid in sorted(contacts)[:20]:
            c = desk.db.execute('SELECT * FROM contacts5636 WHERE id=? AND archived=0', (cid,)).fetchone()
            if not c:
                continue
            nom = (c['company'] if c['kind'] == 'societe' and c['company'] else ' '.join(x for x in (c['first_name'], c['name']) if x)).strip() or c['name']
            detail = 'fiche mise à jour le %s' % _jour(c['updated']) if _jour(c['updated']) else ''
            ajouter('client_nom', nom, 'crm', detail, nom)
            ajouter('client_type', {'societe': 'morale', 'personne': 'physique'}.get(c['kind'], ''), 'crm', detail, nom)
            ajouter('client_siren', c['siren'], 'crm', detail, nom)
            ajouter('client_adresse', c['address'], 'crm', detail, nom)
            ajouter('client_courriel', c['email'], 'crm', detail, nom)
            if _table(desk, 'fiche_registre5688'):
                for f in desk.db.execute('SELECT * FROM fiche_registre5688 WHERE contact=?', (cid,)):
                    cible = {'nom': 'client_nom', 'siren': 'client_siren', 'adresse': 'client_adresse', 'forme_juridique': 'client_forme'}.get(f['champ'])
                    if cible:
                        d = 'lu le %s, confirmé par le cabinet' % _jour(f['lu_le']) if _jour(f['lu_le']) else 'confirmé par le cabinet'
                        ajouter(cible, f['valeur'], 'registre', d, nom)
                        if cible == 'client_forme':
                            ajouter('client_type', 'morale', 'registre', d, nom)
    if _table(desk, 'demande_mission5697'):
        for r in desk.db.execute('SELECT objet, client_nom, cree_le FROM demande_mission5697 WHERE dossier_id=? ORDER BY cree_le DESC LIMIT 3', (did,)):
            detail = 'du %s' % _jour(r['cree_le']) if _jour(r['cree_le']) else ''
            ajouter('objet_mission', r['objet'], 'demande', detail)
            ajouter('client_nom', r['client_nom'], 'demande', detail, r['client_nom'] or None)
    try:
        from . import cabinet_profile5689
        profil = cabinet_profile5689.lire(desk)
        ident, coord = profil.get('identite') or {}, profil.get('coordonnees') or {}
        ajouter('cabinet_nom', ident.get('nom_cabinet'), 'cabinet')
        ajouter('cabinet_barreau', ident.get('barreau'), 'cabinet')
        ajouter('cabinet_adresse', coord.get('adresse'), 'cabinet')
    except Exception:   # noqa: BLE001 — profil illisible : les champs du cabinet deviennent des questions
        pass
    try:
        from . import docassemble56117
        if lecture and not _table(desk, 'docassemble56117_resultats'):
            raise LookupError('docassemble56117 jamais ouvert')
        for champ, valeur, detail in docassemble56117.valeurs_dossier(desk, did):
            ajouter(champ, valeur, 'docassemble', detail)
    except Exception:   # noqa: BLE001 — Docassemble facultatif : son absence ne change rien au formulaire natif
        pass
    return out


def _grouper(cands, cle):
    """Valeurs distinctes (après normalisation), chacune avec ses sources, dans l'ordre de première apparition."""
    groupes = []
    for c in cands:
        n = norme(c['valeur'], cle)
        g = next((x for x in groupes if x['norme'] == n), None)
        if g is None:
            groupes.append({'norme': n, 'valeur': c['valeur'], 'sources': [c['libelle']]})
        elif c['libelle'] not in g['sources']:
            g['sources'].append(c['libelle'])
    return groupes


def resoudre(cle, cands, reponse):
    """État d'une question : réponse de l'avocat (prime toujours ; écart avec les sources signalé), valeur unique reprise, valeurs
    contradictoires (question), ou manquante (question). Jamais départagé par la date ni par l'ordre des sources."""
    groupes = _grouper(cands, cle)
    if isinstance(reponse, dict) and str(reponse.get('valeur') or '').strip():
        v = str(reponse['valeur'])
        ecarts = [g for g in groupes if g['norme'] != norme(v, cle)]
        return {'origine': 'avocat', 'valeur': v, 'groupes': groupes, 'ecarts': ecarts, 'par': reponse.get('par', ''), 'le': reponse.get('le', ''),
                'source_retenue': reponse.get('source_retenue', '')}
    if len(groupes) == 1:
        return {'origine': 'source', 'valeur': groupes[0]['valeur'], 'groupes': groupes, 'ecarts': []}
    if len(groupes) > 1:
        return {'origine': 'contradiction', 'valeur': '', 'groupes': groupes, 'ecarts': []}
    return {'origine': 'manquant', 'valeur': '', 'groupes': [], 'ecarts': []}


# ------------------------------------------------------------------------------------------------ honoraires : barème des Paramètres
def _euros(cents):
    from .catalogue56109 import fmt
    return fmt(cents)


def honoraires(desk, a, did, reponses):
    """Prestations de conseil publiées et en vigueur (``catalogue56109``), prestation retenue, calcul déterministe et valeurs proposées ;
    à défaut, le taux horaire CONFIRMÉ du cabinet. Lecture seule. Rend aussi les critères manquants de la prestation (questions)."""
    from . import catalogue56109 as CAT
    out = {'offres': {}, 'offre': None, 'resultat': None, 'explication': [], 'criteres': [], 'message': '', 'candidats': {}, 'source_texte': ''}
    try:
        liste = CAT.lister(desk, a, {'type_mission': 'conseil', 'etat': 'publie'})['prestations']
    except Stop as ex:
        out['message'] = ('Votre compte ne voit pas le barème (droit « voir les honoraires ») : saisissez les honoraires convenus.'
                          if str(ex) in ('role_insuffisant', 'droit_insuffisant') else 'Barème illisible pour le moment : saisissez les honoraires convenus.')
        return out
    applicables = {}
    for v in liste:
        try:
            o = CAT.offre_applicable(desk, v['id'])
        except Stop:
            continue
        applicables[v['id']] = o
    out['offres'] = {k: '%s (version %d)' % (o.get('libelle') or k, o['version']) for k, o in applicables.items()}
    choix = str((reponses.get('prestation') or {}).get('valeur') or '')
    if choix not in applicables:
        choix = next(iter(applicables)) if len(applicables) == 1 else ''
    if len(applicables) == 1:
        k = next(iter(applicables))
        out['candidats']['prestation'] = [{'valeur': k, 'source': 'bareme', 'libelle': SOURCES['bareme'] + ' — seule prestation de conseil en vigueur', 'client': None}]
    elif len(applicables) > 1:
        out['candidats']['prestation'] = [{'valeur': k, 'source': 'bareme', 'libelle': SOURCES['bareme'] + ' — prestation de conseil en vigueur', 'client': None}
                                          for k in applicables]
    if choix:
        offre = applicables[choix]
        donnees = {'donnee_' + k[len('critere_'):]: str(v.get('valeur')) for k, v in reponses.items()
                   if k.startswith('critere_') and isinstance(v, dict) and str(v.get('valeur') or '')}
        try:
            s = CAT.simuler(desk, a, choix, donnees, did)
        except Stop as ex:
            out['message'] = 'Calcul du barème impossible (%s) : vérifiez les critères ou saisissez les honoraires convenus.' % message(str(ex)).rstrip('.')
            return out
        r = s['resultat']
        out.update(offre={'id': choix, 'libelle': offre.get('libelle') or choix, 'version': offre['version'], 'debut': offre.get('debut') or '',
                          'valide_par': offre.get('valide_par') or ''},
                   resultat=r, explication=list(s['explication']))
        if r['statut'] == 'a_completer':
            champs = offre.get('champs') or {}
            out['criteres'] = [{'cle': 'critere_' + q['champ'], 'question': q['question'], 'type': (champs.get(q['champ']) or {}).get('type', 'entier'),
                                'valeurs': list((champs.get(q['champ']) or {}).get('valeurs') or [])} for q in r['questions']]
            out['message'] = 'Le barème a besoin de précisions pour calculer le montant.'
        elif r['statut'] == 'a_chiffrer':
            out['message'] = (r.get('motif') or 'Prestation à chiffrer.') + ' Aucun montant n’est proposé : saisissez les honoraires convenus.'
        elif r['statut'] == 'accord_existant':
            out['message'] = r.get('message') or 'Une convention signée existe déjà pour ce dossier.'
        elif r['statut'] == 'proposition':
            src = 'version %d%s' % (offre['version'], (', en vigueur depuis le ' + date_fr(offre['debut'])) if offre.get('debut') else '')
            out['source_texte'] = 'Barème du cabinet : « %s », %s ; montant calculé par le logiciel le %s.' % (offre.get('libelle') or choix, src, date_fr(s['au']))

            def prop(champ, valeur):
                if str(valeur or '').strip():
                    out['candidats'].setdefault(champ, []).append({'valeur': str(valeur).strip(), 'source': 'bareme',
                                                                   'libelle': SOURCES['bareme'] + ' — « %s », %s' % (offre.get('libelle') or choix, src), 'client': None})
            prop('honoraires_mode', CAT.MODES.get(r['mode'], r['mode']))
            temps = [l for l in r['lignes'] if l.get('nature') == 'temps']
            if r['mode'] == 'temps' and temps:
                prop('honoraires_montant', '%s HT de l’heure (temps prévisionnel : %s, soit %s HT)' % (
                    _euros(temps[0]['taux_ht_cents']), _duree(temps[0]['minutes']), _euros(r['total_ht_cents'])))
            else:
                prop('honoraires_montant', '%s HT' % _euros(r['total_ht_cents']))
            prop('honoraires_detail', '\n'.join(l for l in s['explication'] if not l.startswith(('TVA', 'Provision', 'Hypothèse'))))
            if r.get('ttc_cents') is not None:
                prop('honoraires_tva', 'TVA %s %% : %s ; total TTC : %s' % (r['tva_pct'], _euros(r['tva_cents']), _euros(r['ttc_cents'])))
            if r.get('provision_ht_cents') is not None:
                prop('provision', '%s HT, à verser à la signature' % _euros(r['provision_ht_cents']))
            prop('modalites_paiement', r.get('modalites'))
            prop('perimetre', '\n'.join(r.get('inclus') or []))
            prop('exclusions', '\n'.join(r.get('exclus') or []))
        return out
    if not applicables:
        from . import honoraires5653 as H
        if H.tarifs_confirmes(desk):
            taux = H.settings(desk)['taux_horaire']
            lib = SOURCES['taux'] + ' — taux horaire du cabinet (confirmé)'
            out['candidats']['honoraires_mode'] = [{'valeur': 'Au temps passé', 'source': 'taux', 'libelle': lib, 'client': None}]
            out['candidats']['honoraires_montant'] = [{'valeur': '%s HT de l’heure' % _euros(H.cents(H.dec(taux))), 'source': 'taux', 'libelle': lib, 'client': None}]
            out['source_texte'] = 'Taux horaire du cabinet (Paramètres › Prestations et honoraires, confirmé).'
            out['message'] = 'Aucune prestation de conseil publiée : le taux horaire confirmé du cabinet est proposé.'
        else:
            out['message'] = ('Aucune prestation de conseil publiée ni taux horaire confirmé (Paramètres › Cabinet › Prestations et honoraires) : '
                              'saisissez les honoraires convenus.')
    else:
        out['message'] = 'Plusieurs prestations de conseil sont en vigueur : choisissez celle qui s’applique.'
    return out


def _duree(minutes):
    h, m = divmod(int(minutes), 60)
    return ('%d h %02d' % (h, m)) if m else ('%d h' % h)


# ------------------------------------------------------------------------------------------------ état complet du questionnaire
def etat(desk, acteur, mid, lecture=False):
    """Questionnaire du dossier : chaque question avec sa valeur, son origine et ses sources ; questions à poser ; honoraires ; modèles
    Word ; documents produits. Lecture seule (aucune écriture pendant l'affichage). 5.6.118 (lot H, H1) : ``lecture`` — aucune instruction
    d'écriture du tout, même de migration (carte du lecteur commun)."""
    a, did, dossier = (_acces_lecture if lecture else _acces)(desk, acteur, mid)
    q = _lire(desk, did, lecture)
    reponses = q['reponses']
    cands = candidats(desk, a, did, dossier, lecture)
    hon = honoraires(desk, a, did, reponses)
    for champ, liste in hon['candidats'].items():
        cands.setdefault(champ, []).extend(liste)
    champs = {}
    champs['client_nom'] = resoudre('client_nom', cands.get('client_nom', []), reponses.get('client_nom'))
    retenu = norme(champs['client_nom']['valeur'], 'client_nom') if champs['client_nom']['valeur'] else ''
    for spec in CHAMPS:
        cle = spec['cle']
        if cle in champs:
            continue
        liste = cands.get(cle, [])
        if cle in CHAMPS_CLIENT and retenu:   # le client retenu filtre les données des autres clients du dossier
            liste = [c for c in liste if not c.get('client') or norme(c['client'], 'client_nom') == retenu]
        champs[cle] = resoudre(cle, liste, reponses.get(cle))
    if champs['client_nom']['origine'] == 'contradiction':   # client à choisir : ses autres données attendent ce choix (jamais posées pour deux clients)
        for cle in CHAMPS_CLIENT:
            clients = {norme(c['client'], 'client_nom') for c in cands.get(cle, []) if c.get('client')}
            if champs[cle]['origine'] == 'contradiction' and len(clients) > 1:
                champs[cle] = {**champs[cle], 'origine': 'attente'}
    if not hon['offres']:   # aucune prestation de conseil en vigueur : la question du barème n'a pas d'objet (jamais posée)
        champs['prestation'] = {'origine': 'sans_objet', 'valeur': '', 'groupes': [], 'ecarts': []}
    vues = []
    for spec in CHAMPS:
        r = champs[spec['cle']]
        options = hon['offres'] if spec['type'] == 'prestation' else spec['options']
        vues.append({**spec, 'options': options, **r, 'affichage': affichage(spec['cle'], r['valeur']) if spec['type'] != 'prestation' else options.get(r['valeur'], r['valeur'])})
    criteres = []
    for c in hon['criteres']:
        rep = reponses.get(c['cle'])
        criteres.append({**c, 'valeur': str((rep or {}).get('valeur') or '')})
    pas_de_bareme = not hon['offres']
    manquants = [v['cle'] for v in vues if v['requis'] and v['origine'] in ('manquant', 'contradiction')]
    if hon['offres'] and champs['prestation']['origine'] in ('manquant', 'contradiction') and not any(champs[k]['origine'] == 'avocat' for k in ('honoraires_mode', 'honoraires_montant')):
        manquants.append('prestation')
    return {'dossier': did, 'reference': dossier.get('ref') or did, 'titre': dossier.get('titre') or '', 'revision': q['revision'], 'maj_par': q['maj_par'],
            'maj_le': q['maj_le'], 'champs': vues, 'criteres': criteres, 'honoraires': {k: v for k, v in hon.items() if k != 'candidats'},
            'sans_bareme': pas_de_bareme, 'questions': [v['cle'] for v in vues if v['origine'] in ('manquant', 'contradiction')] + [c['cle'] for c in criteres],
            'manquants_requis': manquants, 'complet': not manquants, 'peut_agir': a.role in ROLES_ACTION, 'role': a.role, 'compte': a.compte}


def valeurs_zones(desk, et):
    """Valeur de chaque zone connue (``ZONES``) d'après l'état résolu : texte affiché des questions, référence et intitulé du dossier, date du
    jour du cabinet, origine des honoraires. Une question sans valeur donne une zone vide (jamais une valeur d'exemple)."""
    from .catalogue56109 import jour_cabinet
    par = {v['cle']: v for v in et['champs']}
    out = {k: (par[k]['affichage'] or '') for k in ZONES if k in par}
    hon = et['honoraires']
    avocat_hon = any(par[k]['origine'] == 'avocat' for k in ('honoraires_mode', 'honoraires_montant'))
    out.update(dossier_reference=str(et['reference'] or ''), dossier_titre=str(et['titre'] or ''), date_document=date_fr(jour_cabinet(desk)),
               honoraires_source=('Honoraires convenus et saisis par l’avocat.' if avocat_hon else (hon.get('source_texte') or '')))
    return out


# ------------------------------------------------------------------------------------------------ écritures : réponses de l'avocat
def _historique(desk, did, champ, avant, apres, source, acteur):
    desk.db.execute('INSERT INTO questionnaire56117_historique(matter,mission,champ,avant,apres,source_retenue,acteur,le) VALUES(?,?,?,?,?,?,?,?)',
                    (did, MISSION, champ, str(avant or '')[:4000], str(apres or '')[:4000], str(source or '')[:300], acteur, desk.now()))


def _ecrire(desk, did, compte, nouvelles, revision):
    """Écriture sous révision attendue (``BEGIN IMMEDIATE`` puis ``UPDATE … WHERE revision=?``) : rien n'est écrasé sans avoir été lu."""
    if desk.db.in_transaction:
        desk.db.commit()
    desk.db.execute('BEGIN IMMEDIATE')
    try:
        row = desk.db.execute('SELECT revision FROM questionnaire56117 WHERE matter=? AND mission=?', (did, MISSION)).fetchone()
        courante = int(row['revision']) if row else 0
        if courante != revision:
            raise Stop('version_perimee')
        quand = desk.now()
        texte = json.dumps(nouvelles, ensure_ascii=False, sort_keys=True)
        if row:
            cur = desk.db.execute('UPDATE questionnaire56117 SET reponses=?, revision=revision+1, maj_par=?, maj_le=? WHERE matter=? AND mission=? AND revision=?',
                                  (texte, compte, quand, did, MISSION, revision))
            if not cur.rowcount:
                raise Stop('version_perimee')
        else:
            desk.db.execute('INSERT INTO questionnaire56117(matter,mission,reponses,revision,cree_par,cree_le,maj_par,maj_le) VALUES(?,?,?,1,?,?,?,?)',
                            (did, MISSION, texte, compte, quand, compte, quand))
        return courante + 1
    except BaseException:
        desk.db.rollback()
        raise


def repondre(desk, acteur, mid, valeurs, autres, version, cle, meta=None):
    """Réponses de l'avocat (seules les questions déclarées ; valeur contrôlée par type ; un choix parmi des valeurs contradictoires garde la
    source retenue). Écriture sous révision attendue (409 sinon), clé d'idempotence, historique et audit. Une réponse vide est ignorée.
    5.6.118 (lot H, H1) : ``meta`` (portée ``mission`` ou ``dossier``, mission, source) est gardée dans le JSON de la réponse, à côté de la
    valeur ; aucune autre clé n'est acceptée (une réponse ne devient jamais une règle du cabinet)."""
    a, did, dossier = _acces(desk, acteur, mid)
    if a.role not in ROLES_ACTION:
        raise Stop('role_insuffisant')
    try:
        version = int(version)
    except (TypeError, ValueError):
        raise Stop('version_perimee') from None
    valeurs = valeurs if isinstance(valeurs, dict) else {}
    autres = autres if isinstance(autres, dict) else {}
    et = etat(desk, a, did)
    par = {v['cle']: v for v in et['champs']}
    criteres = {c['cle']: c for c in et['criteres']}
    saisies = {}
    for cle_champ in set(valeurs) | set(autres):
        brut = autres.get(cle_champ) if str(autres.get(cle_champ) or '').strip() else valeurs.get(cle_champ)
        if brut in (None, ''):
            continue
        if cle_champ in criteres:
            c = criteres[cle_champ]
            texte = str(brut).strip()
            if not texte or len(texte) > 60 or (c['valeurs'] and c['type'] == 'choix' and texte not in c['valeurs']):
                raise Stop('valeur_invalide')
            saisies[cle_champ] = (texte, '')
            continue
        if cle_champ not in par:
            raise Stop('champ_inconnu')
        texte = valider_valeur(cle_champ, brut, par[cle_champ]['options'])
        source = ''
        if not str(autres.get(cle_champ) or '').strip():   # valeur choisie parmi celles des sources : la source retenue est gardée
            g = next((g for g in par[cle_champ]['groupes'] if norme(g['valeur'], cle_champ) == norme(texte, cle_champ)), None)
            source = ' ; '.join(g['sources']) if g else ''
        saisies[cle_champ] = (texte, source)
    if not saisies:
        raise Stop('aucune_reponse')
    extra = {k: str(v)[:300] for k, v in (meta or {}).items() if k in ('portee', 'mission', 'source', 'origine') and v not in (None, '')}
    if extra.get('portee', 'dossier') not in ('mission', 'dossier'):
        raise Stop('portee_refusee')

    def faire():
        courant = _lire(desk, did)
        nouvelles = dict(courant['reponses'])
        quand = desk.now()
        for k, (texte, source) in saisies.items():
            avant = (nouvelles.get(k) or {}).get('valeur', '')
            nouvelles[k] = {**extra, 'valeur': texte, 'par': a.compte, 'le': quand, 'source_retenue': source}
            _historique(desk, did, k, avant, texte, source, a.compte)
        revision = _ecrire(desk, did, a.compte, nouvelles, version)
        desk.db.commit()
        desk.audit('questionnaire56117_reponses', {'dossier': did, 'champs': sorted(saisies), 'revision': revision, 'par': a.compte})
        return {'dossier': did, 'revision': revision, 'champs': sorted(saisies), 'message': '%d réponse(s) enregistrée(s).' % len(saisies)}
    return _executer(desk, a.compte, cle, {'op': 'repondre', 'd': did, 'v': version, 's': {k: v[0] for k, v in saisies.items()}, **({'m': extra} if extra else {})}, faire)


def effacer(desk, acteur, mid, champ, version, cle):
    """Retire la réponse de l'avocat pour une question (geste de l'avocat seulement) : la valeur des sources redevient visible."""
    a, did, _dossier = _acces(desk, acteur, mid)
    if a.role not in ROLES_ACTION:
        raise Stop('role_insuffisant')
    try:
        version = int(version)
    except (TypeError, ValueError):
        raise Stop('version_perimee') from None
    champ = str(champ or '')
    if champ not in PAR_CLE and not champ.startswith('critere_'):
        raise Stop('champ_inconnu')

    def faire():
        courant = _lire(desk, did)
        nouvelles = dict(courant['reponses'])
        if champ not in nouvelles:
            raise Stop('champ_inconnu')
        avant = nouvelles.pop(champ).get('valeur', '')
        _historique(desk, did, champ, avant, '', 'réponse retirée par l’avocat', a.compte)
        revision = _ecrire(desk, did, a.compte, nouvelles, version)
        desk.db.commit()
        desk.audit('questionnaire56117_reponse_retiree', {'dossier': did, 'champ': champ, 'revision': revision, 'par': a.compte})
        return {'dossier': did, 'revision': revision, 'message': 'Réponse retirée : la valeur reprise du dossier est de nouveau proposée.'}
    return _executer(desk, a.compte, cle, {'op': 'effacer', 'd': did, 'v': version, 'c': champ}, faire)


# ------------------------------------------------------------------------------------------------ modèles Word du cabinet
def modeles(desk):
    """Modèle Word VALIDÉ le plus récent de chaque type (ou ``None``), et état des autres versions (à valider)."""
    from . import modele_docx56109 as M
    out = {}
    for t in TYPES_DOC:
        rows = [r for r in M.lister(desk) if r['type_acte'] == t]
        valide = next((r for r in rows if r['etat'] == 'valide'), None)
        out[t] = {'valide': M._public(valide) if valide else None, 'a_valider': [M._public(r) for r in rows if r['etat'] == 'brouillon']}
    return out


def importer_trame(desk, acteur, type_acte, cle):
    """Trame d'exemple (``trames56117``) importée comme modèle « à valider » (marqué exemple) : jamais validée d'office."""
    from . import acces5697, modele_docx56109 as M, trames56117
    a = acces5697.acteur_de(acteur)
    if a.role not in ROLES_ACTION:
        raise Stop('role_insuffisant')
    if type_acte not in TYPES_DOC:
        raise Stop('type_inconnu')
    from .trames_defaut56121 import droit_de   # 5.6.121 (lot QB, QB3) : trame d'exemple du droit du cabinet (Québec : Letter, NEQ, TPS et TVQ)
    droit = droit_de(desk)
    nom, raw = trames56117.trame(type_acte, droit)
    out = M.importer(desk, a.compte, a.role, raw, nom, type_acte, droit, '', 'exemple', str(cle or ''), exemple=True)
    return {'modele': {k: out[k] for k in ('id', 'nom', 'type_acte', 'version', 'etat', 'etat_label', 'champs')}, 'replayed': out.get('replayed', False),
            'message': 'Trame d’exemple importée : à relire puis valider par un avocat dans Produire › Modèles.'}


# ------------------------------------------------------------------------------------------------ PDF : conversion, relecture, rangement
def verifier_pdf(pdf, valeurs):
    """PDF rouvert : signature, pages comptées, texte extrait ; chaque ligne non vide des valeurs remplies doit s'y retrouver (comparaison sans
    lettres sans accent et chiffres seulement : l'extraction du texte d'un PDF dont la police a été substituée déforme les accents). Rend
    ``{ok, pages, lisible, manquants}`` ; un PDF illisible n'est jamais déclaré vérifié."""
    if not isinstance(pdf, (bytes, bytearray)) or not bytes(pdf).startswith(b'%PDF-'):
        return {'ok': False, 'lisible': False, 'pages': 0, 'manquants': []}
    try:
        from ._vendor.pypdf import PdfReader
        lecteur = PdfReader(io.BytesIO(bytes(pdf)))
        pages = len(lecteur.pages)
        texte = ''.join((p.extract_text() or '') for p in lecteur.pages)
    except Exception:   # noqa: BLE001 — PDF illisible, quelle qu'en soit la raison
        return {'ok': False, 'lisible': False, 'pages': 0, 'manquants': []}

    def plat(s):   # texte extrait d'un PDF : seules les lettres (sans accent) et les chiffres sont comparés ; l'extraction d'une police substituée déforme les accents et insère des caractères parasites
        return re.sub(r'[^a-z0-9]+', '', fold(str(s)))
    corps = plat(texte)
    manquants = []
    for cle, valeur in sorted(valeurs.items()):
        for ligne in str(valeur or '').splitlines():
            if len(ligne.strip()) >= 2 and plat(ligne) not in corps:
                manquants.append(cle)
                break
    return {'ok': pages > 0 and not manquants, 'lisible': pages > 0, 'pages': pages, 'manquants': manquants}


def _chemin_libre(client, chemin):
    from .common import clean_path
    dossier, nom = chemin.rsplit('/', 1)
    tige, _, ext = nom.rpartition('.')
    for n in range(1, 40):
        cible = clean_path('%s/%s' % (dossier, nom if n == 1 else '%s (%d).%s' % (tige, n, ext)))
        try:
            client.stat(cible)
        except Stop as ex:
            if str(ex).split(':')[0] in ('http_404', 'fichier_nextcloud_introuvable'):
                return cible
            raise
    raise Stop('fichier_nom_indisponible')


def pdf_rouvert(desk, client, docx, chemin_docx, valeurs, livrable=None):
    """5.6.118 (lot O) : fonction commune « Word → PDF rouvert et contrôlé », pour tout acte (convention, lettre de mission, conclusions…).

    Conversion par LibreOffice local (``pieces510.docx_to_pdf``), relecture du PDF produit (``verifier_pdf`` : signature, pages, chaque
    valeur attendue retrouvée), écriture sous un nom LIBRE à côté du Word (jamais d'écrasement), relecture du fichier écrit (empreinte
    comparée) ; ``livrable`` (champs de ``livrables5689.Sortie`` : service, objet, matter, kind, title, provenance, owner, label) inscrit le
    PDF au registre des livrables et constate le fichier relu. Rend ``{etat_pdf, pdf_chemin, pdf_sha256, pdf_pages, controle_pdf}`` ;
    ``etat_pdf`` : ``verifie`` / ``a_relire`` (valeur non retrouvée) / ``a_verifier`` (écriture non confirmée) / ``indisponible`` /
    ``non_conforme`` (PDF illisible)."""
    from . import livrables5689 as liv
    from .pieces510 import docx_to_pdf
    pdf = docx_to_pdf(docx)
    if not pdf:
        return {'etat_pdf': 'indisponible', 'controle_pdf': {'motif': 'LibreOffice absent ou conversion impossible sur ce poste'}}
    controle = verifier_pdf(pdf, valeurs)
    if not controle['lisible']:
        return {'etat_pdf': 'non_conforme', 'controle_pdf': controle}
    cible = _chemin_libre(client, (chemin_docx[:-5] if chemin_docx.lower().endswith('.docx') else chemin_docx) + '.pdf')
    sha = hashlib.sha256(pdf).hexdigest()
    sortie = None
    if livrable:
        champs = dict(livrable)
        sortie = liv.Sortie(desk, champs.pop('service'), champs.pop('objet'), sha, path=cible, mime=PDF, sha256=sha, **champs)
    try:
        client.put_file(cible, pdf, PDF)
        info = client.stat(cible)
        relu = client.download({**info, 'path': cible})
    except Stop:
        return {'etat_pdf': 'a_verifier', 'pdf_chemin': cible, 'pdf_sha256': sha, 'controle_pdf': {**controle, 'motif': 'ecriture_non_confirmee'}}
    if hashlib.sha256(relu).hexdigest() != sha:
        return {'etat_pdf': 'a_verifier', 'pdf_chemin': cible, 'pdf_sha256': sha, 'controle_pdf': {**controle, 'motif': 'fichier_ecrit_different'}}
    if sortie is not None:
        sortie.constater(client, cible, relu)
    return {'etat_pdf': 'verifie' if controle['ok'] else 'a_relire', 'pdf_chemin': cible, 'pdf_sha256': sha, 'pdf_pages': controle['pages'], 'controle_pdf': controle,
            'livrable': (sortie.item or {}).get('document_id', '') if sortie is not None and isinstance(sortie.item, dict) else ''}


def _pdf(desk, prod, docx, valeurs, client, compte):
    """Conversion, relecture du PDF produit, écriture sous un nom libre à côté du Word, relecture du fichier écrit, registre des livrables
    (5.6.118, lot O : par la fonction commune ``pdf_rouvert``)."""
    out = pdf_rouvert(desk, client, docx, prod['docx_chemin'], valeurs, livrable={
        'service': SERVICE, 'objet': prod['id'], 'matter': prod['matter'], 'kind': 'convention', 'title': prod['titre'] + ' (PDF)',
        'provenance': {'producteur': SERVICE, 'docx': prod['docx_chemin'], 'docx_sha256': prod['docx_sha256'], 'modele': prod['modele_id'],
                       'modele_version': prod['modele_version']}, 'owner': compte, 'label': '%s (PDF, questionnaire de mission)' % TYPES_DOC[prod['type_acte']]})
    out.pop('livrable', None)
    return out


def produire(desk, acteur, mid, types, version, cle, client=None):
    """Convention et/ou lettre de mission avec le modèle Word validé du cabinet, puis PDF vérifié ; rien n'est envoyé ni signé ici."""
    from . import modele_docx56109 as M
    from .membres5650 import viewer_hidden
    a, did, _dossier = _acces(desk, acteur, mid)
    if a.role not in ROLES_ACTION:
        raise Stop('role_insuffisant')
    try:
        version = int(version)
    except (TypeError, ValueError):
        raise Stop('version_perimee') from None
    types = [t for t in (types or []) if t in TYPES_DOC] if isinstance(types, list) else []
    if not types:
        raise Stop('documents_requis')
    et = etat(desk, a, did)
    if et['revision'] != version:
        raise Stop('version_perimee')
    if not et['complet']:
        raise Stop('questionnaire_incomplet')
    valeurs = valeurs_zones(desk, et)
    mods = modeles(desk)
    choisis = {}
    for t in types:
        m = mods[t]['valide']
        if not m:
            raise Stop('modele_a_valider')
        inconnues = sorted(set(m['champs']) - set(valeurs))
        if inconnues:
            raise Stop('zones_inconnues:' + ','.join(inconnues)[:300])
        choisis[t] = m
    provenance = {v['cle']: {'origine': v['origine'], 'sources': [s for g in v['groupes'] if norme(g['valeur'], v['cle']) == norme(v['valeur'], v['cle'])
                                                                 for s in g['sources']]} for v in et['champs'] if v['valeur']}

    def faire():
        resultats = []
        for t, m in choisis.items():
            zones = {k: valeurs[k] for k in m['champs']}
            client_nom = next(v['affichage'] for v in et['champs'] if v['cle'] == 'client_nom')
            titre = ('%s — %s' % (TYPES_DOC[t], client_nom))[:160]
            # le registre des modèles préfixe déjà le nom du fichier par le type d'acte : seul le client y est ajouté
            res = M.produire(desk, a.compte, a.role, viewer_hidden() or frozenset(), m['id'], did, zones, client_nom[:160], ('%s.%s' % (cle, t[:4]))[:80], client)
            row = desk.db.execute('SELECT chemin, sha256 FROM modeles_productions56109 WHERE id=?', (res['production_id'],)).fetchone()
            # reprise après une coupure (même clé) : la ligne déjà inscrite est reprise, jamais doublée ; un PDF déjà rangé n'est pas refait
            desk.db.execute('INSERT OR IGNORE INTO questionnaire56117_productions(id,matter,mission,acteur,cle,type_acte,revision,modele_id,modele_version,production_id,'
                            'etat_docx,docx_chemin,docx_sha256,valeurs,provenance,titre,cree_le,maj_le) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                            (uuid.uuid4().hex, did, MISSION, a.compte, cle, t, version, m['id'], m['version'], res['production_id'], res['etat'],
                             row['chemin'] if row else '', row['sha256'] if row else '', json.dumps(zones, ensure_ascii=False),
                             json.dumps(provenance, ensure_ascii=False), titre, desk.now(), desk.now()))
            desk.db.commit()
            ligne = dict(desk.db.execute('SELECT * FROM questionnaire56117_productions WHERE acteur=? AND cle=? AND type_acte=?', (a.compte, cle, t)).fetchone())
            pid = ligne['id']
            desk.db.execute('UPDATE questionnaire56117_productions SET etat_docx=?, production_id=?, docx_chemin=?, docx_sha256=? WHERE id=?',
                            (res['etat'], res['production_id'], row['chemin'] if row else '', row['sha256'] if row else '', pid))
            desk.db.commit()
            prod = {'id': pid, 'matter': did, 'type_acte': t, 'titre': titre, 'modele_id': m['id'], 'modele_version': m['version'],
                    'docx_chemin': row['chemin'] if row else '', 'docx_sha256': row['sha256'] if row else ''}
            maj = {'etat_pdf': ''}
            if ligne['pdf_chemin'] and ligne['etat_pdf'] in ('verifie', 'a_relire'):
                maj = {}
            elif res['etat'] == 'pret' and prod['docx_chemin']:
                cl = client or M._client(desk)
                try:
                    info = cl.stat(prod['docx_chemin'])
                    docx = cl.download({**info, 'path': prod['docx_chemin']})
                    if hashlib.sha256(docx).hexdigest() != prod['docx_sha256']:
                        raise Stop('fichier_ecrit_different')
                    maj = _pdf(desk, prod, docx, zones, cl, a.compte)
                except Stop as ex:
                    maj = {'etat_pdf': 'a_verifier', 'controle_pdf': {'motif': str(ex).split(':')[0]}}
            champs = {k: (json.dumps(v, ensure_ascii=False) if k == 'controle_pdf' else v) for k, v in maj.items()}
            champs['maj_le'] = desk.now()
            desk.db.execute('UPDATE questionnaire56117_productions SET %s WHERE id=?' % ', '.join(k + '=?' for k in champs), tuple(champs.values()) + (pid,))
            desk.db.commit()
            resultats.append(_production_publique(dict(desk.db.execute('SELECT * FROM questionnaire56117_productions WHERE id=?', (pid,)).fetchone())))
        desk.audit('questionnaire56117_produit', {'dossier': did, 'types': list(choisis), 'revision': version, 'par': a.compte,
                                                 'etats': [(r['type_acte'], r['etat_docx'], r['etat_pdf']) for r in resultats]})
        return {'dossier': did, 'productions': resultats,
                'message': 'Documents produits dans le dossier, à relire. Rien n’a été envoyé.' if all(r['pret'] for r in resultats) else
                           'Production terminée avec des points à vérifier (voir chaque document). Rien n’a été envoyé.'}
    return _executer(desk, a.compte, cle, {'op': 'produire', 'd': did, 'v': version, 't': sorted(types), 'z': valeurs}, faire)


def _production_publique(p):
    controle = json.loads(p.get('controle_pdf') or '{}')
    return {'id': p['id'], 'type_acte': p['type_acte'], 'type_libelle': TYPES_DOC.get(p['type_acte'], p['type_acte']), 'titre': p['titre'],
            'etat_docx': p['etat_docx'], 'docx_nom': PurePosixPath(p['docx_chemin']).name if p['docx_chemin'] else '', 'docx_chemin': p['docx_chemin'],
            'pdf_nom': PurePosixPath(p['pdf_chemin']).name if p['pdf_chemin'] else '', 'pdf_chemin': p['pdf_chemin'], 'pdf_pages': p['pdf_pages'],
            'etat_pdf': p['etat_pdf'], 'etat_pdf_libelle': ETATS_PDF.get(p['etat_pdf'], ''), 'controle_pdf': controle, 'revision': p['revision'],
            'modele_version': p['modele_version'], 'cree_le': p['cree_le'],
            'pret': p['etat_docx'] == 'pret' and p['etat_pdf'] in ('verifie', 'a_relire', 'indisponible')}


def productions(desk, did, limite=10):
    ensure_schema(desk)
    return [_production_publique(dict(r)) for r in desk.db.execute('SELECT * FROM questionnaire56117_productions WHERE matter=? ORDER BY cree_le DESC LIMIT ?',
                                                                    (did, int(limite)))]


# ------------------------------------------------------------------------------------------------ interface (vue de la fiche du dossier)
def _cle():
    return uuid.uuid4().hex


def _api(route):
    return e(PREFIXE + route, quote=True)


def _formulaire(route, corps, bouton, apres='recharger', secondaire=False, cls=''):
    return ('<form class="d97-form q117-form%s" data-d97-api="%s" data-d97-apres="%s" novalidate><input type="hidden" name="cle" value="%s">%s'
            '<div class="q117-actions"><button class="ax-btn%s" type="submit">%s</button><span class="d97-statut" role="status" aria-live="polite"></span>'
            '</div></form>') % ((' ' + cls) if cls else '', _api(route), apres, _cle(), corps, ' ghost' if secondaire else '', e(bouton))


def _erreur(champ):
    return '<span class="d97-erreur" data-erreur="%s" role="alert"></span>' % e(champ, quote=True)


def _saisie(v, nom, ident, valeur=''):
    """Champ de saisie selon le type de la question (étiquette portée par l'appelant)."""
    if v['type'] in ('choix', 'prestation'):
        opts = ''.join('<option value="%s"%s>%s</option>' % (e(k, quote=True), ' selected' if k == valeur else '', e(l)) for k, l in v['options'].items())
        return '<select id="%s" name="%s"><option value="">Choisir…</option>%s</select>' % (ident, nom, opts)
    if v['type'] == 'zone':
        return '<textarea id="%s" name="%s" rows="3" maxlength="%d">%s</textarea>' % (ident, nom, v['maxi'], e(valeur))
    typ = {'date': 'date', 'courriel': 'email'}.get(v['type'], 'text')
    return '<input id="%s" name="%s" type="%s" maxlength="%d" value="%s">' % (ident, nom, typ, v['maxi'], e(valeur, quote=True))


def _sources_html(groupes):
    return ''.join('<li><span class="q117-val">%s</span> <span class="q117-src">%s</span></li>' % (e(g['valeur']), e(' · '.join(g['sources']))) for g in groupes)


def _question_html(v):
    ident = 'q117-' + v['cle']
    aide = ('<span class="q117-aide">%s</span>' % e(v['aide'])) if v['aide'] else ''
    oblig = ' <span class="q117-oblig">(%s)</span>' % ('obligatoire' if v['requis'] else 'facultatif')
    if v['origine'] == 'contradiction':
        choix = ''.join('<label class="q117-choix"><input type="radio" name="reponses.%s" value="%s"> <span class="q117-val">%s</span> '
                        '<span class="q117-src">%s</span></label>' % (e(v['cle'], quote=True), e(g['valeur'], quote=True),
                                                                      e(v['options'].get(g['valeur'], g['valeur']) if v['type'] in ('choix', 'prestation') else g['valeur']),
                                                                      e(' · '.join(g['sources']))) for g in v['groupes'])
        autre = '' if v['type'] in ('choix', 'prestation') else '<label class="q117-autre" for="%s-autre">Autre valeur %s</label>' % (
            ident, _saisie(v, 'autre.' + v['cle'], ident + '-autre'))
        suite = ('<p class="q117-aide">Les autres données du client (adresse, SIREN, courriel…) seront reprises du client choisi.</p>'
                 if v['cle'] == 'client_nom' else '')
        return ('<fieldset class="q117-q q117-contradiction"><legend>%s%s</legend><p class="q117-alerte" role="note">Valeurs contradictoires dans le dossier : '
                'choisissez celle qui s’applique (aucune n’est retenue d’office).</p>%s%s%s%s%s</fieldset>') % (
            e(v['libelle']), oblig, choix, autre, suite, aide, _erreur(v['cle']))
    return '<div class="q117-q"><label for="%s">%s%s</label>%s%s%s</div>' % (ident, e(v['libelle']), oblig, _saisie(v, 'reponses.' + v['cle'], ident), aide, _erreur(v['cle']))


def _critere_html(c):
    ident = 'q117-' + c['cle']
    if c['type'] == 'booleen':
        champ = '<select id="%s" name="reponses.%s"><option value="">Choisir…</option><option value="oui">Oui</option><option value="non">Non</option></select>' % (
            ident, e(c['cle'], quote=True))
    elif c['type'] == 'choix' and c['valeurs']:
        champ = '<select id="%s" name="reponses.%s"><option value="">Choisir…</option>%s</select>' % (
            ident, e(c['cle'], quote=True), ''.join('<option value="%s">%s</option>' % (e(x, quote=True), e(x)) for x in c['valeurs']))
    else:
        champ = '<input id="%s" name="reponses.%s" inputmode="numeric" maxlength="20">' % (ident, e(c['cle'], quote=True))
    return '<div class="q117-q"><label for="%s">%s <span class="q117-src">(critère du barème)</span></label>%s%s</div>' % (ident, e(c['question']), champ, _erreur(c['cle']))


def _ligne_reprise(v, mid, revision, peut):
    valeur = v['affichage']
    if v['origine'] == 'avocat':
        origine = 'Réponse de l’avocat' + ((' (%s)' % _jour(v['le'])) if _jour(v['le']) else '')
        if v['source_retenue']:
            origine += ' — source retenue : ' + v['source_retenue']
        sources = ''
        if v['ecarts']:
            sources = ('<p class="q117-ecart" role="note">Différent de : %s. Votre réponse est conservée ; elle n’est jamais remplacée par une '
                       'nouvelle lecture du dossier.</p>') % e(' ; '.join('%s (%s)' % (g['valeur'], ' · '.join(g['sources'])) for g in v['ecarts']))
        retirer = ''
        if peut:
            retirer = _formulaire('effacer', '<input type="hidden" name="d" value="%s"><input type="hidden" name="version" value="%d">'
                                  '<input type="hidden" name="champ" value="%s">' % (e(mid, quote=True), revision, e(v['cle'], quote=True)),
                                  'Retirer ma réponse', secondaire=True, cls='q117-mini')
    else:
        origine = ' · '.join(v['groupes'][0]['sources']) if v['groupes'] else ''
        sources, retirer = '', ''
    corriger = ''
    if peut:
        corriger = ('<details class="q117-corriger"><summary>Corriger</summary>%s</details>') % _formulaire(
            'repondre', '<input type="hidden" name="d" value="%s"><input type="hidden" name="version" value="%d"><div class="q117-q"><label for="q117-c-%s">%s</label>%s%s</div>' % (
                e(mid, quote=True), revision, e(v['cle'], quote=True), e(v['libelle']), _saisie(v, 'reponses.' + v['cle'], 'q117-c-' + v['cle'], v['valeur']), _erreur(v['cle'])),
            'Enregistrer la correction')
    return ('<div class="q117-ligne" data-q117-champ="%s"><dt>%s</dt><dd><span class="q117-valeur">%s</span><span class="q117-origine q117-o-%s">%s</span>%s%s%s</dd></div>') % (
        e(v['cle'], quote=True), e(v['libelle']), e(valeur).replace('\n', '<br>'), e(v['origine']), e(origine), sources, corriger, retirer)


def _signature_html(desk, prefix, mid, p, client_nom, courriel):
    """« Préparer la signature » existante (``connexions5652``) sur le PDF produit : opération préparée seulement, validée ensuite sur sa fiche."""
    try:
        from . import connexions5652 as CX
        from .membres5650 import current_author
        lignes = CX._connections_for(desk, CX.TOOLS['signature.preparer'][0], current_author() or 'cabinet')
    except Exception:   # noqa: BLE001 — registre des connexions illisible : on renvoie vers les Paramètres
        lignes = []
    if not lignes:
        return ('<p class="q117-note">Pour faire signer ce PDF, réglez un prestataire de signature dans <a href="%s">Paramètres › Connexions</a>, '
                'puis revenez ici.</p>') % e(prefix + '/parametres?rubrique=connexions#cx52', quote=True)
    prenom, _, nom = (client_nom or '').partition(' ') if ' ' in (client_nom or '') else ('', '', client_nom or '')
    return ('<details class="q117-signature"><summary>Préparer la signature</summary><form class="m5-form" data-api="m5652/outil/preparer" data-reload>'
            '<input type="hidden" name="matter" value="%s"><input type="hidden" name="outil" value="signature.preparer"><input type="hidden" name="document" value="%s">'
            '<label>Objet<input name="title" maxlength="128" required value="%s"></label><fieldset><legend>Signataire</legend>'
            '<label>Prénom<input name="first_name" maxlength="80" value="%s"></label><label>Nom<input name="last_name" maxlength="80" value="%s"></label>'
            '<label>Courriel<input name="email" type="email" maxlength="160" value="%s"></label></fieldset>'
            '<p class="q117-note">Préparation seulement : rien n’est envoyé. L’envoi se valide ensuite sur la fiche de l’opération, par un compte habilité, '
            'document figé par son empreinte.</p><button class="ax-btn" type="submit">Préparer la signature</button><p role="status" class="m5-status"></p></form></details>') % (
        e(mid, quote=True), e(p['pdf_chemin'], quote=True), e(p['titre'][:128], quote=True), e(prenom, quote=True), e(nom, quote=True), e(courriel or '', quote=True))


def _production_html(desk, prefix, mid, p, et):
    from .fiche460 import doc_href
    par = {v['cle']: v for v in et['champs']}
    lignes = ['<li class="q117-prod"><strong>%s</strong> <span class="q117-meta">%s · modèle v%d</span><ul>' % (
        e(p['type_libelle']), e(_jour(p['cree_le'])), p['modele_version'])]
    if p['docx_chemin']:
        lignes.append('<li>Word : <a href="%s">%s</a> — %s</li>' % (e(prefix + doc_href(p['docx_chemin'], mid), quote=True), e(p['docx_nom']),
                                                                   e('rouvert et contrôlé' if p['etat_docx'] == 'pret' else 'à vérifier')))
    if p['pdf_chemin']:
        detail = '%d page(s), texte relu' % p['pdf_pages'] if p['pdf_pages'] else ''
        if p['controle_pdf'].get('manquants'):
            detail += ' — non retrouvé : ' + ', '.join(PAR_CLE.get(k, {}).get('libelle') or CALCULEES.get(k, k) for k in p['controle_pdf']['manquants'])
        lignes.append('<li>PDF : <a href="%s">%s</a> — %s%s</li>' % (e(prefix + doc_href(p['pdf_chemin'], mid), quote=True), e(p['pdf_nom']),
                                                                     e(p['etat_pdf_libelle']), (' (%s)' % e(detail)) if detail else ''))
    elif p['etat_pdf']:
        lignes.append('<li>PDF : %s</li>' % e(p['etat_pdf_libelle']))
    lignes.append('</ul>')
    if p['pdf_chemin'] and p['etat_pdf'] in ('verifie', 'a_relire') and et['peut_agir']:
        lignes.append(_signature_html(desk, prefix, mid, p, par['client_nom']['affichage'], par['client_courriel']['affichage']))
    lignes.append('</li>')
    return ''.join(lignes)


def _docassemble_html(desk, prefix, et):
    try:
        from . import docassemble56117
        return docassemble56117.panneau_html(desk, prefix, et)
    except Exception:   # noqa: BLE001 — Docassemble est facultatif : le formulaire natif reste complet
        import logging
        logging.getLogger(__name__).exception('questionnaire56117 : panneau Docassemble')
        return ''


def vue_html(desk, acteur, prefix, m, args=None):
    """Contenu de la vue ``mission-conseil`` de la fiche du dossier. Ne lève jamais : un défaut n'empêche pas la fiche."""
    try:
        return _vue_html(desk, acteur, prefix, m)
    except Stop as ex:
        if str(ex) in ('introuvable', 'controle_acces_indisponible'):
            return '<p class="d97-avis" role="status">%s</p>' % e(message(str(ex)))
        return '<p class="d97-avis" role="status">Questionnaire momentanément indisponible.</p>'
    except Exception:   # noqa: BLE001
        import logging
        logging.getLogger(__name__).exception('questionnaire56117 : vue')
        return '<p class="d97-avis" role="status">Questionnaire momentanément indisponible.</p>'


def _vue_html(desk, acteur, prefix, m):
    et = etat(desk, acteur, m['id'])
    mid, rev, peut = et['dossier'], et['revision'], et['peut_agir']
    cache = '<input type="hidden" name="d" value="%s"><input type="hidden" name="version" value="%d">' % (e(mid, quote=True), rev)
    tete = ('<div class="q117-tete"><h2 id="q117-titre">Convention d’honoraires et lettre de mission</h2>'
            '<p class="ax-muted">Mission de conseil. Les données du dossier sont reprises avec leur source ; seules les questions manquantes ou '
            'contradictoires vous sont posées. Vos réponses ne sont jamais remplacées par une nouvelle lecture du dossier. Rien n’est envoyé : '
            'vous relisez le document produit, puis vous pouvez préparer la signature.</p></div>')
    par = {v['cle']: v for v in et['champs']}
    questions = [par[k] for k in et['questions'] if k in par]
    blocs = []
    if questions or et['criteres']:
        corps = []
        for g, libelle in GROUPES:
            qs = sorted((v for v in questions if v['groupe'] == g), key=lambda v: not v['requis'])
            crit = et['criteres'] if g == 'honoraires' else []
            if qs or crit:
                corps.append('<h4 class="q117-groupe">%s</h4>%s%s' % (e(libelle), ''.join(_question_html(v) for v in qs), ''.join(_critere_html(c) for c in crit)))
        n_oblig = len([v for v in questions if v['requis']]) + len(et['criteres'])
        compte = '%d obligatoire(s), %d facultative(s)' % (n_oblig, len(questions) + len(et['criteres']) - n_oblig)
        if peut:
            blocs.append('<section class="q117-bloc" aria-labelledby="q117-t-q"><h3 id="q117-t-q">Questions à compléter (%s)</h3>'
                         '<p class="ax-muted">Une question facultative laissée vide reste vide dans le document.</p>%s</section>' % (
                             compte, _formulaire('repondre', cache + ''.join(corps), 'Enregistrer les réponses')))
        else:
            blocs.append('<section class="q117-bloc"><h3>Questions à compléter (%s)</h3><p class="ax-muted">Seuls l’avocat et l’administrateur '
                         'répondent au questionnaire.</p><ul>%s</ul></section>' % (compte, ''.join('<li>%s</li>' % e(v['libelle']) for v in questions)))
    else:
        blocs.append('<p class="q117-ok" role="status">Toutes les questions ont une réponse.</p>')
    hon = et['honoraires']
    info = ''
    if hon.get('message'):
        info += '<p class="q117-note" role="note">%s</p>' % e(hon['message'])
    if hon.get('offre') and hon.get('explication'):
        info += '<details class="q117-calcul"><summary>Calcul du barème (%s, version %d)</summary><ul>%s</ul></details>' % (
            e(hon['offre']['libelle']), hon['offre']['version'], ''.join('<li>%s</li>' % e(l) for l in hon['explication']))
    reprises = []
    for g, libelle in GROUPES:
        lignes = [_ligne_reprise(v, mid, rev, peut) for v in et['champs'] if v['groupe'] == g and v['origine'] in ('source', 'avocat')]
        if lignes or g == 'honoraires':
            reprises.append('<h4 class="q117-groupe">%s</h4>%s<dl class="q117-liste">%s</dl>' % (e(libelle), info if g == 'honoraires' else '', ''.join(lignes)))
    blocs.append('<section class="q117-bloc" aria-labelledby="q117-t-r"><h3 id="q117-t-r">Données retenues</h3>%s</section>' % ''.join(reprises))
    blocs.append(_docassemble_html(desk, prefix, et))
    mods = modeles(desk)
    lignes_mod = []
    for t, lib in TYPES_DOC.items():
        x = mods[t]
        if x['valide']:
            etat_mod = 'Modèle du cabinet validé : %s (version %d)%s' % (x['valide']['nom'], x['valide']['version'], ' — trame d’exemple' if x['valide']['exemple'] else '')
        elif x['a_valider']:
            etat_mod = 'Modèle importé, à valider par un avocat dans Produire › Modèles'
        else:
            etat_mod = 'Aucun modèle Word pour ce document'
        trame = ''
        if peut and not x['valide'] and not x['a_valider']:
            trame = _formulaire('trame', '<input type="hidden" name="type" value="%s">' % e(t, quote=True), 'Importer la trame d’exemple', secondaire=True, cls='q117-mini')
        lignes_mod.append('<li><strong>%s</strong> : %s%s</li>' % (e(lib), e(etat_mod), trame))
    produire_html = ''
    if peut:
        cases = ''.join('<label class="q117-case"><input type="checkbox" name="type_%s"%s%s> %s</label>' % (
            t, ' checked' if mods[t]['valide'] else '', '' if mods[t]['valide'] else ' disabled', e(lib)) for t, lib in TYPES_DOC.items())
        if et['complet']:
            produire_html = _formulaire('produire', cache + '<fieldset class="q117-docs"><legend>Documents à produire</legend>%s</fieldset>%s' % (cases, _erreur('types')),
                                        'Produire les documents')
        else:
            produire_html = '<p class="q117-note" role="status">Production possible quand les questions obligatoires auront une réponse : %s.</p>' % e(
                ', '.join(par[k]['libelle'] if k in par else k for k in et['manquants_requis']))
    prods = productions(desk, mid)
    liste = ''.join(_production_html(desk, prefix, mid, p, et) for p in prods) or '<li class="ax-muted">Aucun document produit pour l’instant.</li>'
    blocs.append(('<section class="q117-bloc" aria-labelledby="q117-t-p"><h3 id="q117-t-p">Documents</h3><ul class="q117-modeles">%s</ul>%s'
                  '<p class="ax-muted">Modèles Word du cabinet : <a href="%s">Produire › Modèles</a> (styles, numérotation et en-têtes conservés).</p>'
                  '<ul class="q117-prods">%s</ul></section>') % (''.join(lignes_mod), produire_html, e(prefix + '/production?vue=modeles', quote=True), liste))   # 5.6.120 (lot PR) : /produire?vue=modeles n’existait pas (lien mort)
    statiques = '<link rel="stylesheet" href="%s/static/v56117-questionnaire.css"><script defer src="%s/static/v56117-questionnaire.js"></script>' % (
        e(prefix, quote=True), e(prefix, quote=True))
    return '<section class="q117" id="q117" aria-labelledby="q117-titre" data-q117-d="%s" data-q117-revision="%d">%s%s</section>%s' % (
        e(mid, quote=True), rev, tete, ''.join(blocs), statiques)


def page_dossier(desk, auth, prefix, args, shell, m):
    """Vue de la fiche du dossier (même en-tête, même volet d'aperçu et mêmes scripts que les onglets), ouverte depuis Gestion."""
    from . import dossier5679 as P
    from .common import matter_display
    from .membres5650 import current_author, viewer_role
    body = P.header_html(desk, prefix, m, 'gestion')
    retour = '<p><a href="%s">← Retour à Gestion</a></p>' % e(prefix + P._q(m['id'], 'gestion'), quote=True)
    contenu = retour + vue_html(desk, (current_author() or 'cabinet', viewer_role()), prefix, m, args)
    body += '<div class="d79-layout"><div class="d79-main">%s</div>%s</div></div>' % (contenu, P.PREVIEW)
    head = ''.join('<script defer src="%s/static/%s"></script>' % (e(prefix), n) for n in ('v5627.js', 'v5679.js', 'v5698-fiche.js'))
    return shell(matter_display(m), body, prefix, auth['csrf'], '/dossiers', head)


def lien_gestion(prefix, m):
    """Accroche de l'onglet Gestion (``dossier5679.gestion_html``)."""
    from .dossier5679 import _q
    return ('<p><a class="ax-btn ghost" href="%s">Convention d’honoraires et lettre de mission</a> <span class="ax-muted">questionnaire prérempli, '
            'modèle Word du cabinet, PDF vérifié</span></p>') % e(prefix + _q(m['id'], VUE), quote=True)


def statiques():
    return {'/static/v56117-questionnaire.js': 'text/javascript', '/static/v56117-questionnaire.css': 'text/css'}


# ------------------------------------------------------------------------------------------------ routes
def allowed(role, method, api):
    """``standalone_auth.allowed`` : lecture pour tout rôle authentifié (dossier relu par le service) ; écritures : avocat et administrateur."""
    reste = str(api or '').split('?', 1)[0]
    reste = reste[len(PREFIXE):].strip('/') if reste.startswith(PREFIXE) else ''
    if method in ('GET', 'HEAD'):
        return reste in LECTURES
    return method == 'POST' and reste in ECRITURES and role in ROLES_ACTION


def _json(data, status='200 OK'):
    return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(data, ensure_ascii=False, default=str),
            'headers': [('Cache-Control', 'private, no-store')]}


def api(env, desk, auth, prefix, name, args, method, client=None):
    from .web567 import actor
    acteur = actor(env)
    reste = str(name).split('?', 1)[0][len(PREFIXE):].strip('/')
    try:
        if reste not in LECTURES + ECRITURES:
            raise Stop('introuvable')
        if not allowed(acteur[1], method, name):
            raise Stop('role_insuffisant' if method == 'POST' and reste in ECRITURES else 'introuvable')
        if method in ('GET', 'HEAD'):
            return _json(etat(desk, acteur, str(args.get('d') or '')))
        try:
            longueur = int(env.get('CONTENT_LENGTH') or 0)
        except ValueError:
            longueur = MAX_POST + 1
        if longueur > MAX_POST:
            raise Stop('requete_trop_longue')
        from .web440 import check_post
        d = check_post(env, auth)
        mid, cle = str(d.get('d') or ''), d.get('cle')
        if reste == 'repondre':
            return _json(repondre(desk, acteur, mid, d.get('reponses'), d.get('autre'), d.get('version'), cle))
        if reste == 'effacer':
            return _json(effacer(desk, acteur, mid, d.get('champ'), d.get('version'), cle))
        if reste == 'trame':
            return _json(importer_trame(desk, acteur, str(d.get('type') or ''), cle))
        types = d.get('types') if isinstance(d.get('types'), list) else [t for t in TYPES_DOC if d.get('type_' + t) is True]
        return _json(produire(desk, acteur, mid, types, d.get('version'), cle, client))
    except Stop as ex:
        brut = str(ex)
        code = brut.split(':')[0]
        if code in ('dossier_reserve', 'dossier_absent', 'acteur_requis'):
            code = 'introuvable'
        corps = {'error': code, 'message': message(code)}
        if code == 'zones_inconnues':
            corps['message'] += ' ' + brut.split(':', 1)[1].replace(',', ', ')
        if code in ('valeur_invalide', 'champ_inconnu', 'aucune_reponse'):
            corps['champs'] = {}
        if code == 'documents_requis':
            corps['champs'] = {'types': message(code)}
        if code == 'questionnaire_incomplet':
            corps['champs'] = {}
        if code not in STATUTS and code not in MESSAGES:
            from . import modele_docx56109 as M
            corps['message'] = M.MESSAGES.get(code, message(code))
        return _json(corps, STATUTS.get(code, '422 Unprocessable Entity'))
