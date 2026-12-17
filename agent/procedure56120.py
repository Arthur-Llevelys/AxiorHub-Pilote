"""5.6.120 (lot P) : documents de procédure depuis l'assistant — dates sourcées, agendas cochés, brouillons d'information ; dominus litis.

Demande type : « Analyse les documents de procédure ci-joints, note les dates dans mes agendas Nextcloud et Google Agenda, et rédige et
affiche les mails d'information à envoyer à mes clients et au dominus litis. »

**P1 — Lancement depuis l'assistant.**
- L'intention fermée « documents_procedure » est reconnue par le CODE (``executeur56118.procedure_demandee`` : documents joints, cochés ou
  nommés + demande d'agenda ou d'information), jamais par un modèle seul. Variantes sans agenda (aucune case d'agenda) et sans dominus litis.
- Plan dit avant toute action (``plan``) : documents lus, agendas visés avec leur état (prêt, non connecté, désactivé, et le lien de
  réglage : assistant Google pas à pas pour Google Agenda), destinataires (rôle, adresse, accord du client pour le dominus litis). Il est
  rendu dans l'aperçu du volet (``apercu``, branché sur ``pilote5613.preview``), en tête de la carte, et dans la conversation
  (``depuis_conversation`` : plan seulement, rien n'est fait depuis la conversation).
- Volet ou page Missions (``depuis_assistant``, branché dans ``missions567.create``) : pièces jointes au volet (même contrôle que les
  pièces jointes de l'assistant : portée du dossier, empreintes des parties) et documents cochés du dossier (sous le chemin du dossier) sont
  lus EN ENTIER par la mission existante ``procedure5632.start`` (dates sourcées par ``procedure568.source_events``, jamais par le
  modèle). La mission rend UNE carte « Résultat à valider » (``carte`` : données communes de ``resultat56118.carte``) : dates proposées
  avec leur passage source, à cocher par agenda, puis un brouillon par destinataire, à relire, chacun avec « Déposer dans Brouillons ».
- Aucune inscription ni aucun dépôt avant le geste de l'avocat : ``inscrire`` (dates cochées → ``procedure5632.decide`` puis ``apply`` :
  un effet par agenda, une cible en échec reprise seule) et ``deposer`` (un brouillon → ``procedure5632.drafts`` : dépôt IMAP relu, sinon
  conservation locale signalée). Rien ne part jamais.

**P2 — Destinataire « dominus litis ».** Rôle ``dominus_litis`` de la fiche du dossier (onglet Parties : assureur de protection juridique,
mandant, société mère…, nom, courriel, référence de sinistre ou de dossier facultative) et des correspondants du dossier. Case « le client
autorise l'information du dominus litis » (``regler_accord`` ; table ``dominus56120_accords``), décochée par défaut : sans elle, le
brouillon est préparé mais signalé « Accord du client à confirmer » (objet et première ligne) et ne contient que les dates de procédure ;
avec elle, s'y ajoutent les documents reçus et les diligences à venir (``texte_dominus``). Un brouillon par client et par dominus litis.

Routes (``web5632``) : ``m5632/dp/carte`` (GET), ``m5632/dp/inscrire``, ``m5632/dp/deposer``, ``m5632/dp/accord`` (POST : avocat ou
administrateur). Carte relue par ``m567/mission?id=p120-…`` (``carte_mission``).
"""
from datetime import datetime, timezone
import hashlib
import json
import re
import sqlite3
import uuid

from .common import Stop, load_matters, matter_display

KIND = 'procedure56120'
PREFIXE_ID = 'p120-'
INTENTION = 'documents_procedure'
LIBELLE = 'Documents de procédure : dates et informations'
TITRE = 'Résultat à valider'
ROLES_DESTINATAIRES = ('client', 'dominus_litis', 'confrere')
LIBELLES_ROLES = {'client': 'Client', 'dominus_litis': 'Dominus litis', 'confrere': 'Confrère'}
FOURNISSEURS = {'nextcloud': 'Nextcloud', 'google': 'Google Agenda', 'caldav': 'Agenda CalDAV'}
LIENS = {'nextcloud': '/parametres?rubrique=connexions#nextcloud56120', 'google': '/parametres?rubrique=connexions#assistant-google56120',
         'caldav': '/parametres?rubrique=connexions#caldav56123'}   # 5.6.120 : cartes du lot CX ; 5.6.123 : carte « Agendas CalDAV » (tout fournisseur)
ETATS_AGENDA = {'pret': 'Prêt', 'non_connecte': 'Non connecté', 'desactive': 'Désactivé'}
ETATS_BROUILLON = {'a_relire': 'À relire', 'imap_verified': 'Déposé dans vos Brouillons et relu', 'local': 'Conservé dans AxiorHub (messagerie indisponible)'}
ACCORD_A_CONFIRMER = 'Accord du client à confirmer'
NOTE = 'Rien n’est inscrit ni déposé avant votre geste ; aucun courriel ne part : vous envoyez vous-même depuis vos Brouillons.'
PREFIXE_PIECE = 'Pièce jointe : '
MAX_DOCUMENTS = 20
# Diligences à venir, par nature d'échéance (texte du cabinet, jamais rédigé par un modèle) : dans le seul brouillon autorisé du dominus litis.
DILIGENCES = {'conclusions': 'préparer et déposer les conclusions', 'audience': 'préparer l’audience et y assister', 'plaidoirie': 'préparer la plaidoirie et y assister',
              'renvoi': 'préparer l’audience de renvoi', 'cloture': 'vérifier l’état du dossier avant la clôture',
              'delibere': 'prendre connaissance de la décision et vous en informer'}
MESSAGES = {
    'dossier_a_choisir': 'Choisissez d’abord le dossier dans le volet de l’assistant, puis renvoyez la demande : les documents et les destinataires '
                         'sont ceux de ce dossier.',
    'documents_a_joindre': 'Joignez les documents de procédure (trombone du volet) ou cochez-les dans la liste des documents du dossier, puis renvoyez '
                           'la demande. Aucun document n’est choisi à votre place.',
    'mission_absente': 'Mission introuvable, ou vous n’y avez pas accès.',
    'mission_modifiee_recharger': 'La carte a changé depuis l’affichage : rechargez-la puis cochez de nouveau.',
    'aucune_date_cochee': 'Cochez au moins un agenda pour une date, ou « Ne pas inscrire ».',
    'evenement_absent': 'Cette date n’est plus proposée : rechargez la carte.',
    'agenda_cible_requis': 'Choisissez au moins un agenda prêt pour cette date.',
    'destinataire_non_confirme': 'Ce destinataire n’est pas inscrit dans la fiche du dossier : ajoutez-le (onglet Parties) avant de préparer son brouillon.',
    'adresse_destinataire_a_choisir': 'Adresse de courriel manquante ou invalide : complétez la fiche du dossier (onglet Parties).',
    'aucun_evenement_a_communiquer': 'Aucune date à communiquer : toutes les dates sont écartées.',
    'role_destinataire_invalide': 'Destinataire inconnu pour ce brouillon.',
    'role_insuffisant': 'Votre rôle ne permet pas cette action : demandez à l’avocat du dossier.',
    'dossier_absent': 'Dossier introuvable, ou vous n’y avez pas accès.',
    'source_mission_autre_dossier': 'Un document coché n’appartient pas à ce dossier : décochez-le ou choisissez son dossier.',
    'piece_assistant_autre_contexte': 'Une pièce jointe a été importée pour un autre dossier : joignez-la de nouveau après avoir choisi le dossier.',
    'piece_assistant_expiree': 'Une pièce jointe est trop ancienne (plus de 90 jours) : joignez-la de nouveau.',
    'piece_assistant_invalide': 'Pièce jointe inconnue : joignez-la de nouveau.',
    'piece_extraite_incomplete': 'Le texte d’une pièce jointe est incomplet : joignez-la de nouveau.',
    'piece_extraite_alteree': 'Le texte d’une pièce jointe a changé depuis son import : joignez-la de nouveau.',
    'requete_reutilisee_avec_autres_donnees': 'Cette demande a déjà été reçue avec un autre texte : envoyez-la comme une nouvelle demande.',
    'identifiant_requete_invalide': 'Demande mal formée : rechargez la page puis renvoyez-la.',
    'accord_valeur_invalide': 'Cochez ou décochez la case, puis enregistrez.',
    'requete_trop_longue': 'Demande trop volumineuse.',
}
STATUTS = {'mission_absente': '404 Not Found', 'dossier_absent': '404 Not Found', 'role_insuffisant': '403 Forbidden',
           'mission_modifiee_recharger': '409 Conflict', 'requete_trop_longue': '413 Payload Too Large'}
SCHEMA = '''
CREATE TABLE IF NOT EXISTS procedure56120(id TEXT PRIMARY KEY, auteur TEXT NOT NULL, cle TEXT NOT NULL, mission TEXT NOT NULL, dossier TEXT NOT NULL,
  instruction TEXT NOT NULL, demande_json TEXT NOT NULL DEFAULT '{}', documents_json TEXT NOT NULL DEFAULT '[]', cree_le TEXT NOT NULL, maj_le TEXT NOT NULL,
  UNIQUE(auteur, cle));
CREATE INDEX IF NOT EXISTS procedure56120_d ON procedure56120(dossier, cree_le);
CREATE TABLE IF NOT EXISTS dominus56120_accords(dossier TEXT PRIMARY KEY, accord INTEGER NOT NULL DEFAULT 0, par TEXT NOT NULL DEFAULT '',
  le TEXT NOT NULL DEFAULT '', version INTEGER NOT NULL DEFAULT 1);
'''
# Réversibilité (``export5688.MODULES_DECLARANTS``) : demandes de la mission et accords du client, rangés par dossier.
EXPORT = (('procedure', 'demandes_documents_de_procedure', 'procedure56120', 'desk.sqlite3', 'dossier'),
          ('dossiers', 'accords_information_dominus_litis', 'dominus56120_accords', 'desk.sqlite3', 'dossier'))
_PRET = set()


def _maintenant():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def _sha(texte):
    return hashlib.sha256(str(texte).encode('utf-8')).hexdigest()


def ensure_schema(desk):
    """Migration additive et rejouable (aucune table réécrite ni supprimée)."""
    cle = (str(desk.c.get('state_dir')), id(desk.db))   # une clé par connexion ouverte (jamais st_ctime)
    if cle in _PRET:
        return
    if desk.db.in_transaction:
        desk.db.commit()
    desk.db.executescript(SCHEMA)
    desk.db.commit()
    if len(_PRET) > 256:
        _PRET.clear()
    _PRET.add(cle)


def message(code):
    code = str(code or '').split(':')[0]
    if code in MESSAGES:
        return MESSAGES[code]
    from .erreurs5634 import explain
    return explain(code)


def detecter(texte, documents=0):
    """Intention fermée reconnue par le code (``executeur56118.procedure_demandee``) ; ``None`` sinon."""
    from .executeur56118 import procedure_demandee
    return procedure_demandee(texte, documents)


def _matter(desk, dossier):
    m = next((x for x in load_matters(desk.c) if str(x['id']) == str(dossier or '')), None)
    if not m:
        raise Stop('dossier_absent')
    return m


# ======================================================================================== dominus litis : accord du client
def accord_client(desk, dossier):
    """Accord du client pour l'information du dominus litis : décoché par défaut (aucune ligne, ou table pas encore créée = aucun accord).
    Lecture seule : aucune table créée ni transaction validée ici (appelé aussi pendant le traitement d'un avis, ``notices440``)."""
    try:
        row = desk.db.execute('SELECT * FROM dominus56120_accords WHERE dossier=?', (str(dossier or ''),)).fetchone()
    except sqlite3.OperationalError:
        row = None
    if not row:
        return {'accord': False, 'par': '', 'le': '', 'version': 0}
    return {'accord': bool(row['accord']), 'par': row['par'], 'le': row['le'], 'version': row['version']}


def regler_accord(desk, owner, role, dossier, valeur):
    """Case « le client autorise l'information du dominus litis » (avocat ou administrateur) ; tracée (auteur, date, journal)."""
    if role not in ('administrateur', 'avocat'):
        raise Stop('role_insuffisant')
    if not isinstance(valeur, bool):
        raise Stop('accord_valeur_invalide')
    m = _matter(desk, dossier)
    from .membres5650 import hidden_for
    if m['id'] in hidden_for(desk.c['state_dir'], owner, role):
        raise Stop('dossier_absent')
    ensure_schema(desk)
    quand = _maintenant()
    desk.db.execute('INSERT INTO dominus56120_accords(dossier,accord,par,le,version) VALUES(?,?,?,?,1) ON CONFLICT(dossier) DO UPDATE SET '
                    'accord=excluded.accord, par=excluded.par, le=excluded.le, version=dominus56120_accords.version+1', (m['id'], int(valeur), owner, quand))
    desk.db.commit()
    desk.audit('dominus56120_accord', {'dossier': m['id'], 'accord': valeur})
    return {**accord_client(desk, m['id']), 'dossier': m['id'],
            'message': 'Accord du client enregistré : le dominus litis peut être informé.' if valeur else
                       'Accord du client retiré : les brouillons au dominus litis seront signalés « Accord du client à confirmer ».'}


# ======================================================================================== destinataires du dossier
_ROLES_FICHE = {'client': ('client',), 'dominus_litis': ('dominus_litis',), 'confrere': ('avocat_client', 'avocat_postulant', 'conseil_adverse')}
_ROLES_CORRESPONDANTS = {'client': ('client',), 'dominus_litis': ('dominus_litis',), 'confrere': ('tiers', 'confrere_adverse')}
_COURRIEL = re.compile(r'[^\s@<>,;"]+@[^\s@<>,;"]+\.[^\s@<>,;"]+')


def _parties(desk, dossier):
    try:
        colonnes = {r[1] for r in desk.db.execute('PRAGMA table_info(dossier_parties5697)')}
        if not colonnes:
            return []
        return [dict(r) for r in desk.db.execute('SELECT * FROM dossier_parties5697 WHERE dossier_id=? ORDER BY nom_norm, role', (dossier,))]
    except sqlite3.Error:
        return []


def destinataires(desk, matter, roles=ROLES_DESTINATAIRES):
    """Destinataires inscrits au dossier (fiche : onglet Parties ; correspondants du dossier ; confrère du profil du dossier), jamais devinés.
    Un par adresse ; un rôle demandé sans personne inscrite donne une ligne « absent » (le plan le dit)."""
    accord = accord_client(desk, matter['id'])['accord']
    parties = _parties(desk, matter['id'])
    out, vus = [], set()

    def ajouter(role, nom, email, reference=''):
        email = str(email or '').strip().lower()
        if email and (role, email) in vus:
            return
        if email:
            vus.add((role, email))
        etat, texte = 'pret', ''
        if not email or not _COURRIEL.fullmatch(email):
            etat, texte = 'adresse_a_completer', 'Adresse de courriel à compléter dans la fiche du dossier (onglet Parties).'
            email = ''
        elif role == 'dominus_litis' and not accord:
            etat, texte = 'accord_a_confirmer', ACCORD_A_CONFIRMER + ' : cochez « le client autorise l’information du dominus litis » dans la fiche du dossier.'
        out.append({'role': role, 'role_libelle': LIBELLES_ROLES[role], 'nom': str(nom or email or '')[:160], 'email': email, 'reference': str(reference or '')[:80],
                    'accord': accord if role == 'dominus_litis' else None, 'etat': etat, 'message': texte})

    for role in roles:
        if role not in ROLES_DESTINATAIRES:
            continue
        avant = len(out)
        for p in parties:
            if p.get('role') in _ROLES_FICHE[role]:
                ajouter(role, p.get('nom'), p.get('courriel'), p.get('reference_sinistre') or '')
        for c in matter.get('correspondents') or []:
            if isinstance(c, dict) and c.get('role') in _ROLES_CORRESPONDANTS[role]:
                ajouter(role, c.get('name') or c.get('email'), c.get('email'), c.get('reference') or '')
        if role == 'confrere':
            try:
                from .notices440 import matter_profile
                profil = matter_profile(desk, matter['id'])
                if profil.get('partner_email'):
                    ajouter(role, profil.get('partner_name') or profil['partner_email'], profil['partner_email'])
            except Exception:   # noqa: BLE001 — profil illisible : aucun confrère ajouté
                pass
        if len(out) == avant:
            out.append({'role': role, 'role_libelle': LIBELLES_ROLES[role], 'nom': '', 'email': '', 'reference': '', 'accord': None, 'etat': 'absent',
                        'message': 'Aucun %s inscrit dans la fiche du dossier (onglet Parties) : aucun brouillon pour ce rôle.' % (
                            {'client': 'client', 'dominus_litis': 'dominus litis', 'confrere': 'confrère'}[role])})
    return out


def dominus_pour(desk, dossier, email):
    """Dominus litis inscrit au dossier pour cette adresse (nom, référence, accord du client), ou ``None``."""
    m = _matter(desk, dossier)
    email = str(email or '').strip().lower()
    return next((d for d in destinataires(desk, m, ('dominus_litis',)) if d['email'] and d['email'] == email), None)


def texte_dominus(desk, matter, vue, email, lignes):
    """Brouillon au dominus litis : faits de procédure et échéances, diligences à venir, référence du sinistre en objet. Sans l'accord du
    client : seulement les dates, objet et première ligne « Accord du client à confirmer ». Aucune note interne ni stratégie."""
    info = dominus_pour(desk, matter['id'], email)
    if info is None:
        raise Stop('destinataire_non_confirme')
    accord, ref = bool(info['accord']), info['reference']
    objet = 'Dossier %s%s — faits de procédure et échéances' % (matter_display(matter), (' — réf. ' + ref) if ref else '')
    corps = ''
    if not accord:
        objet = '[%s] %s' % (ACCORD_A_CONFIRMER, objet)
        corps = ('À RETIRER AVANT ENVOI — %s : le client n’a pas encore autorisé l’information du dominus litis ; ce projet ne contient que les dates '
                 'de procédure.\n\n' % ACCORD_A_CONFIRMER)
    corps += 'Madame, Monsieur,\n\n'
    corps += 'En votre qualité de dominus litis%s, nous vous informons des faits de procédure du dossier en référence.\n\n' % (
        (' (référence ' + ref + ')') if ref else '')
    if accord:
        noms = [str(s.get('path') or '').rsplit('/', 1)[-1].replace(PREFIXE_PIECE, '') for s in vue.get('sources') or []]
        noms = [n for n in noms if n]
        if noms:
            corps += 'Documents de procédure reçus : %s.\n\n' % ', '.join(noms)
    corps += 'Échéances :\n' + '\n'.join(lignes) + '\n'
    if accord:
        diligences = []
        for ev in vue.get('events') or []:
            if ev.get('decision') == 'ignore':
                continue
            d = DILIGENCES.get(str(ev.get('kind') or ''))
            if d and d not in diligences:
                diligences.append(d)
        if diligences:
            corps += '\nDiligences à venir : ' + ' ; '.join(diligences) + '.\n'
    corps += '\nNous restons à votre disposition pour tout complément.\n\nBien cordialement,\n'
    return objet, corps


# ======================================================================================== agendas visés
def agendas(desk, owner, demande):
    """Agendas visés par la demande et leur état : prêt (cibles autorisées), non connecté ou désactivé (lien de réglage). Sans demande
    d'agenda : aucun (variante « sans agenda »)."""
    if not demande or not demande.get('agenda'):
        return []
    from . import calendar568
    try:
        prets = calendar568.effective_targets(desk, owner)
    except Exception:   # noqa: BLE001 — aucun agenda configuré
        prets = []
    try:
        tous = calendar568.targets(desk, owner)
    except Exception:   # noqa: BLE001
        tous = []
    relie = bool(desk.settings('calendar568:google:' + owner, {}))
    fournisseurs = tuple(demande.get('fournisseurs') or ())
    if not fournisseurs:
        fournisseurs = tuple(f for f in ('nextcloud', 'google', 'caldav') if any(t['provider'] == f for t in prets)) or ('nextcloud', 'google')
    out = []
    for f in fournisseurs:
        cibles = [{'id': t['id'], 'label': t['label']} for t in prets if t['provider'] == f and (f != 'google' or relie)]
        nom = FOURNISSEURS.get(f, f)
        if cibles:
            etat, texte, lien = 'pret', ', '.join(c['label'] for c in cibles) + '.', ''
        elif any(t['provider'] == f and not t['enabled'] for t in tous):
            etat, texte, lien = 'desactive', '%s désactivé : réactivez-le dans Paramètres › Agendas.' % nom, LIENS[f]
        elif f == 'google':
            etat, texte, lien = 'non_connecte', 'Google Agenda non connecté : suivez l’assistant pas à pas de Paramètres › Connexions › Google.', LIENS[f]
        else:
            etat, texte, lien = 'non_connecte', '%s non connecté : réglez-le dans Paramètres › Agendas.' % nom, LIENS[f]
        out.append({'fournisseur': f, 'libelle': nom, 'etat': etat, 'etat_libelle': ETATS_AGENDA[etat], 'message': texte, 'lien': lien, 'cibles': cibles})
    return out


def plan(desk, owner, matter, demande, documents):
    """Ce qui sera fait, dit avant toute action : documents lus, agendas visés, destinataires, et ce qui n'est jamais fait sans geste."""
    ag = agendas(desk, owner, demande)
    dest = destinataires(desk, matter, demande.get('roles') or ()) if demande.get('informer') else []
    etapes = ['Lire en entier %d document(s) : %s.' % (len(documents), ', '.join(documents) or 'à joindre')]
    if ag:
        etapes.append('Proposer chaque date avec son passage source, à cocher par agenda : %s.' % ' ; '.join(
            '%s (%s)' % (a['libelle'], a['etat_libelle'].lower()) for a in ag))
    else:
        etapes.append('Proposer chaque date avec son passage source (aucun agenda demandé : rien ne sera inscrit).')
    if dest:
        etapes.append('Préparer un brouillon par destinataire, à relire : %s.' % ' ; '.join(
            '%s %s%s' % (d['role_libelle'].lower(), d['nom'] or '(aucun inscrit)', (' — ' + ACCORD_A_CONFIRMER.lower()) if d['etat'] == 'accord_a_confirmer' else '')
            for d in dest))
    etapes.append(NOTE)
    return {'intention': INTENTION, 'libelle': LIBELLE, 'documents': list(documents), 'agendas': ag, 'destinataires': dest, 'etapes': etapes,
            'dossier': matter['id'], 'dossier_libelle': matter_display(matter)}


# ======================================================================================== lecture des documents
def _pages(texte):
    """Texte extrait d'une pièce jointe (marques « [Page n] » des PDF et Word) → pages citables."""
    morceaux = re.split(r'\[Page (\d+)\]\n', texte)
    if len(morceaux) == 1:
        return [{'page': 1, 'label': 'section logique 1', 'text': texte, 'extraction': 'text', 'citation_kind': 'logical_section'}]
    pages = []
    for i in range(1, len(morceaux) - 1, 2):
        pages.append({'page': int(morceaux[i]), 'label': 'p. ' + morceaux[i], 'text': morceaux[i + 1], 'extraction': 'text', 'citation_kind': 'page'})
    return pages


def _documents(desk, matter, pieces, coches, lecteur_dossier=None):
    """Chemins de la mission et lecteur : pièces jointes (portée du dossier, intégrité des parties contrôlée) et documents cochés (sous
    le chemin du dossier, lus en entier par ``procedure5632._read``)."""
    from .common import clean_path, under
    from .improvements36 import attachment_parts, attachment_source
    chemins, par_piece, noms = [], {}, []
    for ident in pieces:
        source = attachment_source(desk, ident, matter['id'], '')
        nom = PREFIXE_PIECE + str(source['path'] or 'document')[:150]
        n, base = 2, nom
        while nom in par_piece:
            nom, n = '%s (%d)' % (base, n), n + 1
        par_piece[nom] = ident
        chemins.append(nom)
        noms.append(nom[len(PREFIXE_PIECE):])
    for chemin in coches:
        chemin = clean_path(chemin)
        if not under(chemin, matter['path']):
            raise Stop('source_mission_autre_dossier')
        chemins.append(chemin)
        noms.append(chemin.rsplit('/', 1)[-1])

    def lire(d, chemin):
        if chemin in par_piece:
            source, rows, _meta = attachment_parts(d, par_piece[chemin], matter['id'], '')
            texte = ''.join(r['excerpt'] for r in rows) if rows else source['excerpt']
            return _pages(texte), source['sha256'], ''
        if lecteur_dossier is not None:
            return lecteur_dossier(d, chemin)
        from .procedure5632 import _read
        return _read(d, chemin)
    return chemins, noms, lire


# ======================================================================================== mission depuis l'assistant (volet, page Missions)
def depuis_assistant(desk, data, owner, role=None, lecteur_dossier=None):
    """Demande reçue par le volet ou la page Missions : lecture complète, dates sourcées, plan, carte unique ; AUCUNE écriture externe."""
    from .missions567 import carte_fil, _role
    texte = str(data.get('instruction') or '').strip()
    cle = str(data.get('request_key') or '')
    if not re.fullmatch(r'[A-Za-z0-9-]{16,80}', cle):
        raise Stop('identifiant_requete_invalide')
    role = role or _role(desk, owner)
    ensure_schema(desk)
    deja = desk.db.execute('SELECT * FROM procedure56120 WHERE auteur=? AND cle=?', (owner, cle)).fetchone()
    if deja is not None:
        if deja['instruction'] != texte:
            raise Stop('requete_reutilisee_avec_autres_donnees')
        return carte(desk, deja)
    ctx = data.get('context') if isinstance(data.get('context'), dict) else {}
    pieces = [str(a) for a in (data.get('attachments') or []) if re.fullmatch(r'[a-f0-9]{32}', str(a or ''))][:MAX_DOCUMENTS]
    coches = [str(p) for p in (ctx.get('selected_documents') or []) if str(p or '').strip()][:MAX_DOCUMENTS - len(pieces)]
    demande = detecter(texte, len(pieces) + len(coches))
    if demande is None:
        return None
    matters = {str(m['id']): m for m in load_matters(desk.c)}
    dossier = str(data.get('matter') or '')
    if dossier and dossier not in matters:
        raise Stop('dossier_absent')
    if not dossier:
        from .docrequest520 import rattachement
        trouve = rattachement(desk, texte)
        dossier = trouve['dossier']['id'] if trouve.get('dossier') else ''
    if not dossier:
        return carte_fil(texte, MESSAGES['dossier_a_choisir'], data, perimetre='dossier')
    from .membres5650 import hidden_for
    if dossier in hidden_for(desk.c['state_dir'], owner, role):
        raise Stop('dossier_absent')
    m = matters[dossier]
    if not pieces and not coches:
        return carte_fil(texte, MESSAGES['documents_a_joindre'], data, perimetre='dossier')
    from . import procedure5632
    try:
        chemins, noms, lire = _documents(desk, m, pieces, coches, lecteur_dossier)
        vue = procedure5632.start(desk, owner, dossier, chemins, texte, reader=lire)
    except Stop as ex:
        code = str(ex).split(':')[0]
        if code in ('dossier_absent', 'identifiant_requete_invalide'):
            raise
        return carte_fil(texte, 'Documents non lus : ' + message(code) + ' Rien n’a été inscrit ni déposé.', data, perimetre='dossier')
    ident, quand = uuid.uuid4().hex[:24], _maintenant()
    desk.db.execute('INSERT INTO procedure56120(id,auteur,cle,mission,dossier,instruction,demande_json,documents_json,cree_le,maj_le) VALUES(?,?,?,?,?,?,?,?,?,?)',
                    (ident, owner, cle, vue['id'], dossier, texte, json.dumps(demande, ensure_ascii=False), json.dumps(noms, ensure_ascii=False), quand, quand))
    desk.db.commit()
    desk.audit('procedure56120_mission', {'id': ident, 'dossier': dossier, 'documents': len(chemins), 'dates': len(vue['events']),
                                          'agenda': bool(demande['agenda']), 'roles': list(demande['roles'])})
    return carte(desk, _row(desk, ident))


def _row(desk, ident):
    ensure_schema(desk)
    return desk.db.execute('SELECT * FROM procedure56120 WHERE id=?', (str(ident or ''),)).fetchone()


def _acces(desk, owner, ident):
    ident = str(ident or '')
    if ident.startswith(PREFIXE_ID):
        ident = ident[len(PREFIXE_ID):]
    row = _row(desk, ident)
    if row is None or row['auteur'] != owner:
        raise Stop('mission_absente')
    return row


def carte_mission(desk, ident, owner):
    """``m567/mission?id=p120-…`` : la carte telle qu'elle est maintenant."""
    if not str(ident or '').startswith(PREFIXE_ID):
        raise Stop('mission_absente')
    return carte(desk, _acces(desk, owner, ident))


def _quand(ev):
    from .procedure5632 import _fr_date
    return _fr_date(ev)


def resultat(desk, row):
    """Carte unique « Résultat à valider » : plan relu maintenant, dates proposées (passage source, cases par agenda), brouillons à relire."""
    from . import procedure5632, resultat56118 as R
    owner = row['auteur']
    vue = procedure5632.view(desk, owner, row['mission'])
    m = _matter(desk, row['dossier'])
    demande = json.loads(row['demande_json'] or '{}')
    p = plan(desk, owner, m, demande, json.loads(row['documents_json'] or '[]'))
    cibles = [c for a in p['agendas'] if a['etat'] == 'pret' for c in a['cibles']]
    reste = list(vue['warnings'])
    dates = []
    for ev in vue['events']:
        effets = {t: {'etat': x['state'], 'erreur': message(x['error']) if x['error'] else ''} for t, x in (ev.get('effects') or {}).items()}
        coche = list(ev.get('targets') or []) if ev.get('decision') == 'add' else (
            [c['id'] for c in cibles] if ev.get('decision') == 'pending' and not ev.get('requires_clarification') else [])
        source = str(ev.get('source_path') or '').rsplit('/', 1)[-1].replace(PREFIXE_PIECE, '')
        passage = re.sub(r'\s+', ' ', str(ev.get('quote') or '')).strip()[:600]
        if passage and not passage[0].isupper() and not passage[0].isdigit():   # extrait coupé dans un mot : le mot coupé est retiré, la coupe est dite
            passage = '…' + (passage.split(' ', 1)[1] if ' ' in passage else passage)
        if passage and passage[-1] not in '.!?…»':
            passage += '…'
        dates.append({'cle': ev['key'], 'titre': str(ev.get('title') or '').split(' – ')[0], 'quand': _quand(ev), 'debut': ev.get('start', ''),
                      'passage': passage, 'citation': ev.get('citation', ''), 'source': source,
                      'a_preciser': bool(ev.get('requires_clarification')), 'decision': ev.get('decision', 'pending'), 'cibles': coche, 'effets': effets,
                      'duree': ev.get('duration_note', '')})
        if ev.get('requires_clarification'):
            reste.append('%s (%s) : date calculée ou incertaine, à contrôler sur la pièce avant inscription.' % (dates[-1]['titre'], dates[-1]['quand']))
        for t, x in effets.items():
            if x['etat'] == 'failed':
                nom = next((c['label'] for c in cibles if c['id'] == t), t)
                reste.append('%s (%s) : inscription dans %s en échec — %s Cochez de nouveau pour reprendre cet agenda seul.' % (
                    dates[-1]['titre'], dates[-1]['quand'], nom, x['erreur']))
    if not dates:
        reste.append('Aucune date certaine trouvée dans ces documents : rien à inscrire.')
    for a in p['agendas']:
        if a['etat'] != 'pret':
            reste.append(a['message'])
    deposes = {(d['role'], d['recipient']): d for d in vue['drafts']}
    brouillons, elements = [], []
    for d in p['destinataires']:
        if d['etat'] in ('absent', 'adresse_a_completer'):
            reste.append('%s%s : %s' % (d['role_libelle'], (' ' + d['nom']) if d['nom'] else '', d['message']))
            continue
        if d['etat'] == 'accord_a_confirmer':
            reste.append('Dominus litis %s : %s.' % (d['nom'], ACCORD_A_CONFIRMER))
        try:
            objet, corps = procedure5632.compose(desk, owner, row['mission'], d['role'], d['email'])
            erreur = ''
        except Stop as ex:
            objet, corps, erreur = '', '', message(ex)
        fait = deposes.get((d['role'], d['email']))
        etat = fait['state'] if fait else 'a_relire'
        b = {'role': d['role'], 'role_libelle': d['role_libelle'], 'nom': d['nom'], 'email': d['email'], 'reference': d['reference'], 'objet': objet,
             'corps': corps, 'etat': etat, 'etat_libelle': ETATS_BROUILLON.get(etat, etat), 'signalement': ACCORD_A_CONFIRMER if d['etat'] == 'accord_a_confirmer' else '',
             'erreur': erreur, 'deposable': not erreur and etat == 'a_relire'}
        brouillons.append(b)
        if corps:
            elements.append(R.element('projet_courriel', libelle=objet, partie='brouillons', sha256=_sha(corps), apercu=corps,
                                      etat='a_verifier' if b['signalement'] else 'pret', role_libelle='Brouillon : %s %s' % (d['role_libelle'].lower(), d['nom']),
                                      origine=d['role'] + ':' + d['email']))
    resume = '%d date(s) proposée(s), %d brouillon(s) à relire.' % (len(dates), len(brouillons))
    out = R.carte(TITRE, elements, reste, etat='a_valider', source=KIND, objet=p['dossier_libelle'], resume=resume,
                  extra={'dates': dates, 'brouillons': brouillons, 'cibles': cibles, 'revision': vue['revision']})
    out['note'] = NOTE
    return p, out


def carte(desk, row):
    m = next((x for x in load_matters(desk.c) if str(x['id']) == row['dossier']), None)
    p, r = resultat(desk, row)
    return {'id': PREFIXE_ID + row['id'], 'kind': KIND, 'state': 'prepared', 'label': LIBELLE, 'title': row['instruction'], 'instruction': row['instruction'],
            'matter': row['dossier'], 'matter_label': matter_display(m) if m else '', 'request_key': row['cle'], 'created': row['cree_le'],
            'updated': row['maj_le'], 'panneau': {'code': 'projet_a_relire', 'libelle': 'Résultat à valider : cochez les dates, relisez les brouillons'},
            'lignes': {'demande': 'Résultat attendu : dates proposées à inscrire et brouillons d’information à relire — rien n’est inscrit, déposé ni envoyé '
                                  'sans votre geste', 'prepare': '', 'depot': '', 'echec': ''},
            'plan': {'deliverable': LIBELLE, 'steps': p['etapes'], 'restrictions': ['Aucune inscription sans votre geste', 'Aucun dépôt sans votre geste',
                                                                                    'Aucun envoi']},
            'exceptions': [], 'context': {}, 'result': {'message': r['resume']},
            'procedure120': {'id': row['id'], 'mission': row['mission'], 'revision': r['revision'], 'plan': p, 'resultat': r}}


# ======================================================================================== gestes de l'avocat
def inscrire(desk, owner, ident, choix, ignorer=(), revision=None, deposit=None):
    """Dates cochées → décision par date (agendas prêts seulement), puis écriture cible par cible (``procedure5632.apply`` : une cible
    déjà prouvée n'est jamais réécrite ; une cible en échec est reprise seule)."""
    from . import procedure5632
    row = _acces(desk, owner, ident)
    _p, r = resultat(desk, row)
    if revision is None or str(revision) != str(r['revision']):
        raise Stop('mission_modifiee_recharger')
    cles = {d['cle'] for d in r['dates']}
    permis = {c['id'] for c in r['cibles']}
    ignorer = [str(k) for k in (ignorer or [])]
    choix = {str(k): [str(t) for t in (v if isinstance(v, list) else []) if str(t) in permis]   # agendas prêts et demandés seulement
             for k, v in (choix if isinstance(choix, dict) else {}).items()}
    for cle in list(choix) + ignorer:
        if cle not in cles:
            raise Stop('evenement_absent')
    choix = {k: v for k, v in choix.items() if v and k not in ignorer}
    if not choix and not ignorer:
        raise Stop('aucune_date_cochee')
    for cle, cibles in choix.items():
        procedure5632.decide(desk, owner, row['mission'], cle, 'add', cibles)
    for cle in ignorer:
        procedure5632.decide(desk, owner, row['mission'], cle, 'ignore')
    out = procedure5632.apply(desk, owner, row['mission'], deposit=deposit)
    desk.db.execute('UPDATE procedure56120 SET maj_le=? WHERE id=?', (_maintenant(), row['id']))
    desk.db.commit()
    desk.audit('procedure56120_inscription', {'id': row['id'], 'inscrites': out.get('written', 0), 'echecs': out.get('failed', 0)})
    return {**carte(desk, _row(desk, row['id'])), 'inscrites': out.get('written', 0), 'echecs': out.get('failed', 0)}


def deposer(desk, owner, ident, role, email, box=None):
    """« Déposer dans Brouillons » pour UN destinataire inscrit au dossier ; dépôt relu, jamais envoyé."""
    from . import procedure5632
    row = _acces(desk, owner, ident)
    m = _matter(desk, row['dossier'])
    email = str(email or '').strip().lower()
    if role not in ROLES_DESTINATAIRES:
        raise Stop('role_destinataire_invalide')
    connus = destinataires(desk, m, (role,))
    if not any(d['email'] and d['email'] == email for d in connus):
        raise Stop('destinataire_non_confirme')
    out = procedure5632.drafts(desk, owner, row['mission'], [{'role': role, 'email': email}], box=box)
    desk.db.execute('UPDATE procedure56120 SET maj_le=? WHERE id=?', (_maintenant(), row['id']))
    desk.db.commit()
    etat = out['drafts'][0]['state'] if out['drafts'] else ''
    desk.audit('procedure56120_brouillon', {'id': row['id'], 'role': role, 'etat': etat})
    return {**carte(desk, _row(desk, row['id'])), 'depot': etat, 'envoye': False}


# ======================================================================================== plan avant l'envoi (aperçu) et conversation
def apercu(desk, data, owner, out):
    """Aperçu du volet (``pilote5613.preview``) : la demande reconnue est annoncée avec son plan (documents, agendas, destinataires)."""
    ctx = data.get('context') if isinstance(data.get('context'), dict) else {}
    n = len([a for a in (data.get('attachments') or []) if a]) + len([p for p in (ctx.get('selected_documents') or []) if p])
    demande = detecter(str(data.get('instruction') or ''), n)
    if demande is None:
        return {}
    extra = {'label': LIBELLE, 'procedure120': True, 'needs_matter': not out.get('matter')}
    if out.get('matter'):
        try:
            m = _matter(desk, out['matter'])
            p = plan(desk, owner, m, demande, ['%d document(s)' % n] if n else [])
            extra['reasons'] = p['etapes'][1:]
            extra['procedure120'] = {'agendas': p['agendas'], 'destinataires': p['destinataires']}
        except Stop:
            pass
    else:
        extra['reasons'] = [MESSAGES['dossier_a_choisir']]
    return extra


def depuis_conversation(desk, args, demande, matter, pieces=(), coches=()):
    """Conversation (``executeur56118.depuis_conversation``) : plan dit, rien n'est lu, inscrit ni déposé depuis la conversation ; la
    carte « Résultat à valider » se lance depuis le volet de l'assistant (ou la page Missions)."""
    from .executeur56118 import VERSION
    owner = str(args.get('auteur') or getattr(desk, 'mission_owner567', '') or 'cabinet')
    noms = []
    for ident in list(pieces)[:MAX_DOCUMENTS]:
        try:
            from .improvements36 import attachment_source
            noms.append(attachment_source(desk, str(ident), matter['id'] if matter else '', str(args.get('key') or ''))['path'])
        except Stop:
            noms.append('pièce jointe')
    noms += [str(c).rsplit('/', 1)[-1] for c in list(coches)[:MAX_DOCUMENTS]]
    questions = []
    if matter:
        p = plan(desk, owner, matter, demande, noms)
        etapes = p['etapes']
    else:
        p = None
        etapes = ['Lire en entier les documents de procédure du dossier.', NOTE]
        questions.append(MESSAGES['dossier_a_choisir'])
    if not noms:
        questions.append(MESSAGES['documents_a_joindre'])
    texte = '%s — plan proposé (rien n’est encore fait) :\n%s' % (LIBELLE, '\n'.join('%d. %s' % (i, e) for i, e in enumerate(etapes, 1)))
    if questions:
        texte += '\n\nAvant de continuer :\n' + '\n'.join('- ' + q for q in questions)
    texte += ('\n\nPour obtenir la carte « Résultat à valider » (dates à cocher par agenda, brouillons à relire), envoyez cette demande depuis le volet de '
              'l’assistant, documents joints.')
    public = {'version': VERSION, 'intention': INTENTION, 'statut': 'a_completer' if questions else 'a_lancer_depuis_le_volet', 'etapes': [],
              'questions': questions, 'procedure120': {'agendas': p['agendas'] if p else [], 'destinataires': p['destinataires'] if p else [],
                                                        'documents': noms}}
    try:
        desk.audit('procedure56120_plan', {'documents': len(noms), 'agenda': bool(demande.get('agenda')), 'roles': list(demande.get('roles') or ())})
    except Exception:   # noqa: BLE001 — le journal ne bloque jamais la réponse
        pass
    return {'answer': texte, 'source_ids': [], 'limits': [NOTE], 'proposed_actions': [], 'sources': [], 'conversation': True, 'connecteur': True,
            'plan56118': public}


# ======================================================================================== routes (raccordées par ``web5632``)
ROUTES = ('m5632/dp/carte', 'm5632/dp/inscrire', 'm5632/dp/deposer', 'm5632/dp/accord')
MAX_POST = 40_000


def api(env, desk, auth, prefix, name, args, method):
    from .web440 import check_post, json_out as _json
    from .web567 import actor

    def json_out(valeur, statut='200 OK'):
        return {**_json(valeur, statut), 'headers': [('Cache-Control', 'private, no-store')]}
    owner, role = actor(env)
    try:
        if method in ('GET', 'HEAD'):
            if name != 'm5632/dp/carte':
                raise Stop('route_inconnue')
            return json_out(carte_mission(desk, str((args or {}).get('mission') or ''), owner))
        if method != 'POST':
            raise Stop('methode_refusee')
        longueur = str(env.get('CONTENT_LENGTH') or '0')
        if longueur.isdigit() and int(longueur) > MAX_POST:
            raise Stop('requete_trop_longue')
        if role not in ('administrateur', 'avocat'):
            raise Stop('role_insuffisant')
        data = check_post(env, auth)
        if name == 'm5632/dp/inscrire':
            return json_out(inscrire(desk, owner, str(data.get('mission') or ''), data.get('choix') if isinstance(data.get('choix'), dict) else {},
                                     data.get('ignorer') if isinstance(data.get('ignorer'), list) else [], data.get('revision')))
        if name == 'm5632/dp/deposer':
            return json_out(deposer(desk, owner, str(data.get('mission') or ''), str(data.get('role') or ''), str(data.get('email') or '')))
        if name == 'm5632/dp/accord':
            return json_out(regler_accord(desk, owner, role, str(data.get('dossier') or ''), data.get('accord')))
        raise Stop('route_inconnue')
    except Stop as ex:
        code = str(ex).split(':')[0]
        if code in ('route_inconnue', 'methode_refusee', 'origine_ou_csrf_refuse', 'csrf_invalide'):
            raise
        return json_out({'error': code, 'message': message(code)}, STATUTS.get(code, '422 Unprocessable Entity'))
