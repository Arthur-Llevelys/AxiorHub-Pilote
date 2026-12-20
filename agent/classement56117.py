"""5.6.117 (lot G) : page Courriels — « Classer automatiquement » les courriels cochés, « Derniers classements » et leur annulation ; suivi
des réponses demandées par « Répondre par IA ».

Demande de l'avocat (4 décembre 2026) : dans la barre de la page Courriels, des boutons pour résumer les courriels choisis, répondre par
l'IA et classer automatiquement dans le dossier et le sous-dossier correspondants, avec un bouton d'annulation. Le résumé reste celui de la
5.6.106 (``lecteur56106``) et « Répondre par IA » le service de la 5.6.70 (``traitement5670``) : ce module n'ajoute que le classement, son
annulation et le suivi des brouillons demandés.

**Classer automatiquement** (aucune IA : règles et historique, donc possible IA en pause) :

- Dossier client déterminé dans cet ordre ; la première règle qui désigne UN seul dossier décide :
  1. le courriel ou son fil déjà classé (registre des classements ``message_dossier5697``, rattachements ``portfolio_mail_links`` et
     ``messages5697``, classements faits ici) ;
  2. le correspondant rattaché à un seul dossier (correspondants du dossier, parties du registre) ;
  3. la référence d'un seul dossier dans l'objet (``portfolio._matter_signals``) ;
  4. la proposition existante d'après l'objet et l'expéditeur (``boite5625._guess_matter``).
  Les règles 1 à 3 donnent un cas « sûr », coché d'office, sauf si une autre règle désigne un autre dossier (alors « à confirmer ») ; la
  règle 4 donne un cas « à confirmer » ; aucun dossier : « à choisir ». Rien d'incertain n'est classé sans le geste de l'avocat.
- Sous-dossier : celui de messagerie du dossier (``boite56106.sous_dossier``, créé sous « Dossiers clients » s'il manque), puis le
  sous-dossier thématique quand le cabinet en a défini (réglage ``classement56117:themes`` : nom et mots repérés dans l'objet ou le début
  du texte, le premier qui correspond l'emporte).
- « Classer (n) » : sélection en écriture, UIDVALIDITY comparée à la liste affichée, droits relus, présence vérifiée, une commande de
  déplacement par sous-dossier, effet constaté au serveur ; chaque courriel est ensuite retrouvé dans sa destination par son Message-ID
  et rattaché au dossier (``portfolio_mail_links`` confirmé ; registre ``message_dossier5697`` quand le dossier y est inscrit). Aucun
  courriel n'est supprimé ni copié hors de la messagerie du cabinet.

**Annuler** (lots de la personne, 7 jours) : chaque courriel est retrouvé dans le sous-dossier où il a été rangé (Message-ID, à défaut
UID et UIDVALIDITY notés) puis remis dans son dossier d'origine ; un courriel qui n'y est plus (déplacé depuis ailleurs, supprimé) n'est pas
touché et l'écran le dit ; les rattachements créés par ce lot (et eux seuls) sont retirés ; un sous-dossier créé par ce lot n'est supprimé
que s'il est resté vide. Le journal (qui, quand, quels courriels, d'où, vers où, ce qui a été remis) n'est jamais effacé automatiquement :
au-delà de 7 jours, un lot n'est simplement plus proposé à l'annulation.

**Suivi de « Répondre par IA »** : état des travaux ``prepare_reply`` désignés (droits relus sur chaque courriel) : prêt, en préparation,
en attente (pause de l'IA), à décider, échec ; aucun contenu du brouillon n'est rendu.

Garde-fous communs : rôles avocat et administrateur (réglage des thèmes : administrateur), ``check_post``, clé d'idempotence sur chaque
effet (``boite56106_operations`` : même clé, même demande, même réponse), révision du réglage des thèmes (409), ``pause5629.checkpoint``
avant chaque effet, journal d'audit, réponses ``Cache-Control: private, no-store``. Aucune écriture pendant une lecture ; schéma créé au
démarrage (``Desk``). Limites : 50 courriels par classement ; un courriel sans Message-ID déplacé puis renuméroté par le serveur ne peut
pas être retrouvé pour l'annulation (il est alors dit « non touché »).
"""
from datetime import datetime, timedelta, timezone
import json
import re
import secrets

from .common import Stop, digest, fold, load_matters, matter_display
from . import mailbox as mbx

PREFIXE = 'm56117/courriels/'
ROLES = ('administrateur', 'avocat')
ROUTES_GET = ('suivi', 'classements', 'themes')
ROUTES_POST = ('classer/apercu', 'classer/appliquer', 'classements/annuler', 'themes', 'classements/verifie')
MAX_CLASSER = 50
MAX_SUIVI = 25
JOURS_ANNULATION = 7
REGLAGE_THEMES = 'classement56117:themes'
MAX_THEMES, MAX_MOTS = 12, 20
SOURCE = 'classement_automatique'
NEUTRES = ('introuvable', 'message_imap_disparu', 'uidvalidity_modifiee', 'lecture_imap_echouee', 'dossier_messagerie_inconnu')

SCHEMA = '''
CREATE TABLE IF NOT EXISTS classement56117_lots(id TEXT PRIMARY KEY, compte TEXT NOT NULL, role TEXT NOT NULL, compte_imap TEXT NOT NULL,
  origine TEXT NOT NULL, etat TEXT NOT NULL, demandes INTEGER NOT NULL, classes INTEGER NOT NULL, echecs INTEGER NOT NULL,
  cree_le TEXT NOT NULL, annule_le TEXT NOT NULL DEFAULT '', annule_par TEXT NOT NULL DEFAULT '', bilan TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS classement56117_lots_compte ON classement56117_lots(compte, cree_le);
CREATE TABLE IF NOT EXISTS classement56117_elements(lot TEXT NOT NULL, rang INTEGER NOT NULL, message_id TEXT NOT NULL DEFAULT '',
  objet TEXT NOT NULL DEFAULT '', expediteur TEXT NOT NULL DEFAULT '', matter TEXT NOT NULL DEFAULT '', theme TEXT NOT NULL DEFAULT '',
  raison TEXT NOT NULL DEFAULT '', origine TEXT NOT NULL, origine_validite TEXT NOT NULL, origine_uid TEXT NOT NULL,
  cible TEXT NOT NULL DEFAULT '', cible_validite TEXT NOT NULL DEFAULT '', cible_uid TEXT NOT NULL DEFAULT '',
  lien_portefeuille TEXT NOT NULL DEFAULT '', lien_registre TEXT NOT NULL DEFAULT '', etat TEXT NOT NULL, motif TEXT NOT NULL DEFAULT '',
  modifie_le TEXT NOT NULL, PRIMARY KEY(lot, rang));
CREATE INDEX IF NOT EXISTS classement56117_elements_mid ON classement56117_elements(message_id);
CREATE TABLE IF NOT EXISTS classement56117_dossiers(lot TEXT NOT NULL, nom_imap TEXT NOT NULL, genre TEXT NOT NULL, matter TEXT NOT NULL DEFAULT '',
  etat TEXT NOT NULL DEFAULT 'cree', modifie_le TEXT NOT NULL, PRIMARY KEY(lot, nom_imap));
'''
# 5.6.117 (lot G) : export du cabinet — journal des classements (le lot n'a pas de dossier : il ne contient ni objet ni adresse) ;
# courriels classés et sous-dossiers créés, filtrés par dossier (un dossier réservé reste hors de l'export d'une autre personne).
EXPORT = (('courriels', 'classements_automatiques', 'classement56117_lots', 'desk.sqlite3', None),
          ('courriels', 'courriels_classes_automatiquement', 'classement56117_elements', 'desk.sqlite3', 'matter'),
          ('courriels', 'sous_dossiers_crees_par_le_classement', 'classement56117_dossiers', 'desk.sqlite3', 'matter'))

MESSAGES = {
    'role_insuffisant': 'Action réservée aux avocats et aux administrateurs.',
    'reglage_reserve_administrateur': 'Seul un administrateur peut régler les sous-dossiers thématiques.',
    'introuvable': 'Courriel ou classement introuvable : actualisez la liste.',
    'aucun_courriel': 'Cochez au moins un courriel.',
    'trop_de_courriels_a_classer': '50 courriels au plus par classement automatique.',
    'courriel_invalide': 'Courriel mal désigné : actualisez la liste.',
    'aucun_courriel_a_classer': 'Aucun courriel coché n’a de dossier choisi : choisissez le dossier des cas « à choisir », puis cochez-les.',
    'dossier_a_choisir': 'Choisissez le dossier client.',
    'theme_inconnu': 'Ce sous-dossier thématique n’est pas défini par le cabinet.',
    'element_a_verifier': 'Un de ces courriels est encore « à vérifier » depuis un classement interrompu : regardez « Plus » › « Derniers '
                          'classements », vérifiez où il se trouve, puis « J’ai vérifié » avant de le classer de nouveau.',
    'boite_reindexee': 'La boîte a changé depuis l’affichage de la liste (réindexée par le serveur) : rien n’a été fait. Actualisez la liste.',
    'cle_idempotence_requise': 'Page incomplète : rechargez-la.',
    'cle_idempotence_deja_utilisee': 'Cette demande a déjà été traitée avec d’autres valeurs : rechargez la page.',
    'classement_trop_ancien': 'Ce classement a plus de 7 jours : il n’est plus proposé à l’annulation (son journal reste consultable).',
    'revision_perimee': 'Le réglage a été modifié entre-temps : rechargez-le avant d’enregistrer.',
    'themes_invalides': 'Réglage illisible : un nom par ligne, suivi de « : » et des mots repérés, séparés par des virgules.',
    'trop_de_themes': '12 sous-dossiers thématiques au plus.',
    'controle_indisponible': 'Contrôle des droits momentanément indisponible : rien n’a été fait, réessayez.',
    'dossier_messagerie_inconnu': 'Dossier de messagerie introuvable : actualisez la liste.',
    'route_inconnue': 'Route inconnue.', 'requete_trop_longue': 'Demande trop longue.',
    'creation_dossier_refusee': 'Le serveur de messagerie a refusé la création du sous-dossier : rien n’a été déplacé.',
    'imap_delai_depasse': 'La messagerie ne répond pas : réessayez dans un instant.',
    'connexion_imap_interrompue': 'La connexion à la messagerie a été interrompue : réessayez dans un instant.',
}
STATUTS = {'role_insuffisant': '403 Forbidden', 'reglage_reserve_administrateur': '403 Forbidden', 'origine_ou_csrf_refuse': '403 Forbidden', 'introuvable': '404 Not Found',
           'route_inconnue': '404 Not Found', 'dossier_messagerie_inconnu': '404 Not Found', 'boite_reindexee': '409 Conflict', 'element_a_verifier': '409 Conflict',
           'cle_idempotence_deja_utilisee': '409 Conflict', 'revision_perimee': '409 Conflict', 'classement_trop_ancien': '409 Conflict',
           'controle_indisponible': '503 Service Unavailable', 'requete_trop_longue': '413 Payload Too Large'}
CONFIANCES = {'sure': 'Sûr', 'probable': 'À confirmer', 'aucune': 'À choisir'}


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def ensure_schema(desk):
    """Création idempotente, au démarrage (``Desk``) seulement — jamais pendant une lecture."""
    desk.db.executescript(SCHEMA)
    desk.db.commit()


def _table(desk, nom):
    try:
        return bool(desk.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (nom,)).fetchone())
    except Exception:   # noqa: BLE001
        return False


def _compte(cfg):
    from .messages5697 import compte_de
    return compte_de(cfg)


# ------------------------------------------------------------------------------------------------ sous-dossiers thématiques (réglage)
def themes(desk):
    """Réglage du cabinet : {'revision', 'themes': [{'nom', 'mots'}]} ; absent ou illisible : aucun thème (jamais une erreur)."""
    try:
        valeur = desk.settings(REGLAGE_THEMES, None)
    except Exception:   # noqa: BLE001
        valeur = None
    if not isinstance(valeur, dict) or not isinstance(valeur.get('themes'), list):
        return {'revision': 0, 'themes': []}
    out = []
    for t in valeur['themes'][:MAX_THEMES]:
        if isinstance(t, dict) and isinstance(t.get('nom'), str) and t['nom'].strip():
            out.append({'nom': t['nom'].strip()[:60], 'mots': [str(m).strip()[:60] for m in (t.get('mots') or []) if str(m).strip()][:MAX_MOTS]})
    return {'revision': int(valeur.get('revision') or 0), 'themes': out}


def regler_themes(desk, acteur, data):
    """Réglage des thèmes (administrateur) : ``{'themes': [{'nom', 'mots'}], 'revision'}`` ; révision lue exigée (409 sinon)."""
    if acteur[1] != 'administrateur':
        raise Stop('reglage_reserve_administrateur')
    actuel = themes(desk)
    if str(data.get('revision', '')) != str(actuel['revision']):
        raise Stop('revision_perimee')
    brut = data.get('themes')
    if not isinstance(brut, list):
        raise Stop('themes_invalides')
    if len(brut) > MAX_THEMES:
        raise Stop('trop_de_themes')
    from .boite56106 import nom_sur
    propres, vus = [], set()
    for t in brut:
        if not isinstance(t, dict):
            raise Stop('themes_invalides')
        nom = nom_sur(t.get('nom') or '')[:60]
        mots = t.get('mots') if isinstance(t.get('mots'), list) else []
        mots = [re.sub(r'\s+', ' ', str(m)).strip()[:60] for m in mots if str(m).strip()][:MAX_MOTS]
        if not nom or not mots or fold(nom) in vus:
            raise Stop('themes_invalides')
        vus.add(fold(nom))
        propres.append({'nom': nom, 'mots': mots})
    valeur = {'revision': actuel['revision'] + 1, 'themes': propres, 'par': str(acteur[0])[:80], 'le': _now()}
    desk.setting(REGLAGE_THEMES, valeur)
    desk.audit('classement56117_themes', {'themes': len(propres), 'revision': valeur['revision'], 'par': str(acteur[0])[:80]})
    return {'revision': valeur['revision'], 'themes': propres, 'modifiable': True,
            'message': ('%d sous-dossier(s) thématique(s) enregistré(s).' % len(propres)) if propres else 'Aucun sous-dossier thématique : les courriels vont dans le sous-dossier du dossier.'}


def theme_de(liste, texte):
    """Premier thème dont un mot apparaît (mot entier, sans accents ni casse) dans le texte ; '' sinon."""
    plie = ' ' + re.sub(r'[^a-z0-9]+', ' ', fold(texte)) + ' '
    for t in liste:
        for mot in t['mots']:
            m = re.sub(r'[^a-z0-9]+', ' ', fold(mot)).strip()
            if m and (' ' + m + ' ') in plie:
                return t['nom']
    return ''


# ------------------------------------------------------------------------------------------------ détermination du dossier
def _dossiers_visibles(desk, acteur):
    from .acces_courriel56100 import masques
    caches = masques(desk, acteur)
    return {str(m['id']): m for m in load_matters(desk.c) if str(m['id']) not in caches}


def _mids_du_fil(mail):
    return [m for m in dict.fromkeys([x for x in mail.refs if x]) if m != mail.mid][:40]


def _deja_classes(desk, cfg, mail, visibles):
    """Règle 1 : dossiers du courriel lui-même (registres du serveur) puis de son fil (Message-ID des références)."""
    from . import dossiers5697
    from .messages5697 import dossiers_par_cle
    compte = _compte(cfg)
    propres = set()
    try:
        d = dossiers5697.dossier_du_message(desk, compte, mail.mailbox, mail.uidvalidity, mail.uid, mail.mid)
        if d:
            propres.add(str(d))
        propres |= {str(x) for x in dossiers_par_cle(desk, [mail.key(compte)]).get(mail.key(compte), ())}
    except Stop:
        pass
    propres = {x for x in propres if x in visibles}
    if propres:
        return propres, 'déjà rattaché à ce dossier'
    fil = _mids_du_fil(mail)
    if not fil:
        return set(), ''
    trouves = set()
    refs = []
    for mid in fil:
        try:
            refs.append(dossiers5697.reference_message(compte, '', '', '', mid))
        except Stop:
            continue
    marques = ','.join('?' * len(refs))
    if refs:
        trouves |= {r[0] for r in desk.db.execute('SELECT dossier_id FROM message_dossier5697 WHERE message_ref IN (%s)' % marques, refs)}
    marques = ','.join('?' * len(fil))
    try:
        trouves |= {r[0] for r in desk.db.execute("SELECT DISTINCT matter FROM portfolio_mail_links WHERE status IN ('automatic','confirmed') "
                                                  'AND (message_id IN (%s) OR thread_root IN (%s))' % (marques, marques), fil + fil)}
    except Exception:   # noqa: BLE001 — table absente sur une installation incomplète : règle sans effet
        pass
    trouves |= {r[0] for r in desk.db.execute("SELECT DISTINCT matter FROM classement56117_elements WHERE etat='classe' AND message_id IN (%s)" % marques, fil)}
    trouves = {str(x) for x in trouves if str(x) in visibles}
    return trouves, ('fil déjà classé dans ce dossier' if trouves else '')


def _participants(cfg, mail):
    propres = {a.lower() for a in mbx.own_addresses(cfg)}
    expediteur = (mail.sender or '').lower()
    if expediteur and expediteur not in propres:
        return [expediteur]
    return [a for a in mbx.addresses(str(mail.msg.get('To', '')) + ',' + str(mail.msg.get('Cc', ''))) if a not in propres]


def _correspondants(desk, cfg, mail, visibles):
    """Règle 2 : dossiers dont un correspondant (fiche du dossier ou parties du registre) est l'expéditeur (ou, pour un courriel du
    cabinet, un destinataire extérieur)."""
    gens = set(_participants(cfg, mail))
    if not gens:
        return set(), ''
    trouves = {mid for mid, m in visibles.items() if any(str(c.get('email') or '').lower() in gens for c in (m.get('correspondents') or []) if isinstance(c, dict))}
    try:
        marques = ','.join('?' * len(gens))
        trouves |= {str(r[0]) for r in desk.db.execute('SELECT DISTINCT p.dossier_id FROM dossier_parties5697 p JOIN dossiers5697 d ON d.id=p.dossier_id '
                                                         "WHERE lower(p.courriel) IN (%s) AND d.statut='actif'" % marques, sorted(gens))}
    except Exception:   # noqa: BLE001 — registre absent : seules les fiches des dossiers comptent
        pass
    trouves = {x for x in trouves if x in visibles}
    return trouves, ('correspondant rattaché à ce dossier' if trouves else '')


def _references(mail, visibles):
    """Règle 3 : référence d'un dossier (identifiant ou référence de la fiche) écrite dans l'objet."""
    from .portfolio import _matter_signals
    explicites, _ = _matter_signals(mail, list(visibles.values()))
    trouves = {str(m['id']) for m, _ in explicites}
    return trouves, ('référence du dossier dans l’objet' if trouves else '')


def _proposition(desk, mail, visibles):
    """Règle 4 : proposition existante du lecteur (rapport de l'agent, ou d'après l'objet et l'expéditeur)."""
    from . import boite5625
    try:
        from .desk import report_for
        rapport = report_for(desk.c, mail.key(_compte(desk.c['mail'])))
    except Stop:
        rapport = None
    try:
        mid, motif = boite5625._guess_matter(desk, mail, rapport)
    except Exception:   # noqa: BLE001 — proposition indisponible : la règle ne donne rien
        return set(), ''
    if mid and str(mid) in visibles:
        return {str(mid)}, (motif or 'proposé d’après l’objet et l’expéditeur')
    return set(), ''


def determiner(desk, cfg, mail, visibles, avec_proposition=True):
    """(dossier, raison, confiance, candidats) — première règle qui désigne un seul dossier ; « sûr » pour les règles 1 à 3 sans
    contradiction, « à confirmer » pour la règle 4 ou une contradiction, « à choisir » sinon (candidats des règles ambiguës)."""
    from .rattachement56127 import regle_numeros   # 5.6.127 (lot RC) : numéro RG ou référence du dossier dans l'objet ou le texte
    regles = [_deja_classes(desk, cfg, mail, visibles), _correspondants(desk, cfg, mail, visibles), _references(mail, visibles),
              regle_numeros(desk, mail, visibles)]
    if avec_proposition:
        regles.append(_proposition(desk, mail, visibles))
    proposition = len(regles) - 1 if avec_proposition else -1
    choix, raison, rang = '', '', -1
    for n, (trouves, motif) in enumerate(regles):
        if len(trouves) == 1:
            choix, raison, rang = next(iter(trouves)), motif, n
            break
    candidats = []
    for trouves, _ in regles:
        candidats += [x for x in sorted(trouves) if x not in candidats]
    if not choix:
        return '', 'aucune règle ne désigne un seul dossier' if candidats else 'aucun indice de dossier', 'aucune', candidats[:8]
    autres = {next(iter(t)) for t, _ in regles if len(t) == 1} - {choix}
    contredit = any(choix not in t for t, _ in regles[:rang] if t)   # une règle prioritaire ambiguë qui n'inclut pas ce dossier
    if rang == proposition or autres or contredit:
        if autres:
            raison += ' ; une autre règle désigne un autre dossier'
        return choix, raison, 'probable', candidats[:8]
    return choix, raison, 'sure', candidats[:8]


# ------------------------------------------------------------------------------------------------ aperçu
def _uids(items, maximum=MAX_CLASSER):
    if not isinstance(items, list) or not items:
        raise Stop('aucun_courriel')
    if len(items) > maximum:
        raise Stop('trop_de_courriels_a_classer')
    out = []
    for x in items:
        u = str((x.get('uid') if isinstance(x, dict) else x) or '')
        if not re.fullmatch(r'\d{1,12}', u):
            raise Stop('courriel_invalide')
        out.append(u)
    return list(dict.fromkeys(out))


def _plan_sous_dossier(desk, cfg, matter, fiche, noms, sep, pref):
    """Sous-dossier de messagerie prévu pour le dossier : (nom, à créer)."""
    from .boite56106 import PARENT_CLIENTS, dossier_existant, nom_libre, nom_sur
    row = desk.db.execute('SELECT nom_imap FROM boite56106_sous_dossiers WHERE matter_id=? AND compte_imap=?', (matter, _compte(cfg))).fetchone()
    if row and row['nom_imap'] in noms:
        return row['nom_imap'], False
    parent = pref + PARENT_CLIENTS
    libelle = nom_sur(' - '.join(x for x in (str(fiche.get('client_name') or ''), str(fiche['id'])) if x), sep) or nom_sur(fiche['id'], sep) or 'Dossier'
    trouve = dossier_existant(noms, parent, libelle, fiche['id'], sep)   # 5.6.118 : déjà présent (autre poste, lien perdu) : repris
    if trouve:
        return trouve, False
    return nom_libre(noms, parent, libelle, sep), True


def lisible(nom, sep, pref):
    court = nom[len(pref):] if pref and nom.startswith(pref) else nom
    return court.replace(sep, ' › ') if sep else court


def apercu(desk, acteur, data, box=None):
    """Proposition pour chaque courriel coché (lecture seule : rien n'est écrit, ni dans la base ni dans la messagerie)."""
    from . import boite5625
    from .acces_courriel56100 import lire_imap
    from .boite56106 import lister_imap, separateur, prefixe_personnel, nom_sur
    uids = _uids(data.get('items'))
    cfg = desk.c['mail']
    own = box is None
    box = box or mbx.Mailbox(cfg)
    try:
        dossier = boite5625._folder(box, cfg, data.get('dossier') or None)
        lignes_imap = lister_imap(box)
        sep, noms = separateur(lignes_imap), [x['name'] for x in lignes_imap]
        pref = prefixe_personnel(lignes_imap, sep)
        validite = box.select(dossier)
        if str(data.get('uidvalidity') or '') and str(data['uidvalidity']) != str(validite):
            raise Stop('boite_reindexee')
        visibles = _dossiers_visibles(desk, acteur)
        liste_themes = themes(desk)['themes']
        out = []
        for u in uids:
            try:
                mail = lire_imap(desk, acteur, box, cfg, dossier, u, validite)[0]
            except Stop as ex:
                if str(ex).split(':')[0] in NEUTRES:
                    out.append({'uid': u, 'etat': 'introuvable', 'coche': False, 'objet': '', 'expediteur': '',
                                'raison': 'courriel introuvable (déplacé, supprimé ou réservé)', 'confiance': 'aucune', 'candidats': []})
                    continue
                raise
            matter, raison, confiance, candidats = determiner(desk, cfg, mail, visibles)
            ligne = {'uid': u, 'objet': mail.subject[:200] or '(sans objet)', 'expediteur': str(mail.msg.get('From', ''))[:200],
                     'date': mail.timestamp.isoformat(), 'matter': matter, 'raison': raison, 'confiance': confiance,
                     'confiance_libelle': CONFIANCES[confiance], 'candidats': [{'id': c, 'label': matter_display(visibles[c])} for c in candidats],
                     'theme': theme_de(liste_themes, mail.subject + '\n' + mail.text[:3000]) if liste_themes else '', 'etat': 'a_classer'}
            if matter:
                ligne['matter_label'] = matter_display(visibles[matter])
                nom, a_creer = _plan_sous_dossier(desk, cfg, matter, visibles[matter], noms, sep, pref)
                cible = nom + sep + nom_sur(ligne['theme'], sep) if ligne['theme'] else nom
                ligne.update({'sous_dossier': lisible(nom, sep, pref), 'a_creer': a_creer, 'cible': cible, 'cible_lisible': lisible(cible, sep, pref)})
                if cible == dossier:
                    ligne.update({'etat': 'deja', 'raison': 'déjà dans ce sous-dossier'})
            ligne['coche'] = ligne['etat'] == 'a_classer' and confiance == 'sure'
            out.append(ligne)
        return {'dossier': dossier, 'uidvalidity': validite, 'lignes': out, 'themes': [t['nom'] for t in liste_themes],
                'dossiers': [{'id': k, 'label': matter_display(m)} for k, m in sorted(visibles.items(), key=lambda kv: matter_display(kv[1]).casefold())],
                'sures': sum(1 for x in out if x['coche']), 'a_choisir': sum(1 for x in out if x['etat'] == 'a_classer' and not x['coche'])}
    finally:
        if own:
            box.close()


# ------------------------------------------------------------------------------------------------ application
def _constat_deplacement(box, origine, validite, uid, mid, cible):
    """5.6.118 (lot B) : après une erreur de déplacement, lectures seules. Toujours là (même UIDVALIDITY) : non fait. Parti de l'origine
    (même UIDVALIDITY) ET présent dans la destination (Message-ID) : fait. Le Message-ID seul ne suffit jamais ; tout le reste : None."""
    from . import boite56106 as B
    from .drafts440 import _select
    if str(_select(box, origine, False)) != str(validite):
        return None
    if B._presents(box, [uid]):
        return 'non_fait'
    if not mid:
        return None
    try:
        box.select(cible)
        return 'fait' if _trouver(box, mid) else None
    finally:
        _select(box, origine, False)


def _trouver(box, mid, preferes=()):
    """UID du message portant ce Message-ID dans la boîte sélectionnée (le plus récent si plusieurs) ; '' si absent."""
    if not mid or not mid.isascii():
        return ''
    status, res = box.conn.uid('SEARCH', None, 'UNDELETED', 'HEADER', 'Message-ID', mbx.imap_quote(mid))
    if status != 'OK':
        raise Stop('recherche_imap_echouee')
    trouves = res[0].decode().split() if res and res[0] else []
    for u in preferes:
        if u and u in trouves:
            return u
    return max(trouves, key=int) if trouves else ''


def _rattacher(desk, acteur, cfg, mail, matter, cible, validite, uid):
    """Rattachement au dossier AxiorHub du courriel à sa nouvelle place : lien confirmé (``portfolio_mail_links``) et, si le dossier est
    inscrit au registre, classement ``message_dossier5697`` (provenance « détecté »). Rend (id du lien créé, référence créée) ; '' pour ce
    qui existait déjà (rien ne sera retiré à l'annulation)."""
    from . import dossiers5697
    from .messages5697 import cle_canonique
    compte = _compte(cfg)
    cle = cle_canonique(compte, cible, validite, uid)
    identite = digest(cle + '|' + matter)
    lien = ''
    if not desk.db.execute('SELECT 1 FROM portfolio_mail_links WHERE id=?', (identite,)).fetchone():
        destinataires = mbx.addresses(mail.msg.get('To', '')) + mbx.addresses(mail.msg.get('Cc', ''))
        desk.db.execute('INSERT INTO portfolio_mail_links VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                        (identite, cle, mail.mid, mail.root, cible, str(uid), matter, 100, 'certain', SOURCE, mail.sender, json.dumps(destinataires),
                         mail.timestamp.isoformat(), 'confirmed', _now()))
        lien = identite
    registre = ''
    if mail.mid and dossiers5697.resoudre(desk, matter) == matter:
        a = dossiers5697._acteur(acteur)
        message = dossiers5697._message_normalise(desk, {'compte': compte, 'boite': cible, 'uidvalidity': validite, 'uid': uid, 'message_id': mail.mid,
                                                         'sujet': mail.subject, 'expediteur': str(mail.msg.get('From', '')), 'date': mail.timestamp.isoformat()})
        if not desk.db.execute('SELECT 1 FROM message_dossier5697 WHERE message_ref=?', (message['message_ref'],)).fetchone():
            dossiers5697._inserer_lien(desk, a, matter, message, _now(), {}, provenance='detecte')
            registre = message['message_ref']
    return lien, registre


def appliquer(desk, acteur, data, owner='cabinet'):
    """« Classer (n) » : ``{'dossier', 'uidvalidity', 'cle', 'lignes': [{'uid', 'matter', 'theme'}]}``. Bilan exact, lot annulable."""
    from . import boite5625, pause5629
    from . import boite56106 as B
    from .drafts440 import _select
    lignes = data.get('lignes') if isinstance(data.get('lignes'), list) else []
    if not lignes:
        raise Stop('aucun_courriel_a_classer')
    if len(lignes) > MAX_CLASSER:
        raise Stop('trop_de_courriels_a_classer')
    choix = {}
    for x in lignes:
        x = x if isinstance(x, dict) else {}
        u, matter, theme = str(x.get('uid') or ''), str(x.get('matter') or ''), str(x.get('theme') or '')
        if not re.fullmatch(r'\d{1,12}', u):
            raise Stop('courriel_invalide')
        if not matter:
            raise Stop('dossier_a_choisir')
        choix[u] = (matter, theme[:60])
    corps = {'op': 'classement56117', 'dossier': str(data.get('dossier') or ''), 'uidvalidity': str(data.get('uidvalidity') or ''),
             'lignes': sorted([u, m, t] for u, (m, t) in choix.items())}
    cle = str(data.get('cle') or '')
    deja = B._recu(desk, owner, cle, corps)
    if deja is not None:
        return deja
    cfg = desk.c['mail']
    noms_themes = {t['nom'] for t in themes(desk)['themes']}
    if any(t and t not in noms_themes for _, t in choix.values()):
        raise Stop('theme_inconnu')
    visibles = _dossiers_visibles(desk, acteur)
    if any(m not in visibles for m, _ in choix.values()):
        raise Stop('introuvable')                         # dossier absent ou réservé : même réponse
    box = mbx.Mailbox(cfg)
    lot, maintenant = secrets.token_hex(16), _now()
    elements, crees, echecs = [], [], []
    try:
        dossier = boite5625._folder(box, cfg, data.get('dossier') or None)
        validite = str(_select(box, dossier, False))
        if corps['uidvalidity'] and corps['uidvalidity'] != validite:
            raise Stop('boite_reindexee')
        uids = list(choix)
        autorises = set(B._autorises(desk, acteur, box, cfg, dossier, validite, uids))
        presents = set(B._presents(box, [u for u in uids if u in autorises]))
        echecs += [{'uid': u, 'motif': B.MOTIFS['absent']} for u in uids if u not in presents]
        entetes = box.entetes(dossier, sorted(presents, key=int), expected_validity=validite) if presents else {}
        lignes_imap = B.lister_imap(box)
        sep = B.separateur(lignes_imap)
        pref = B.prefixe_personnel(lignes_imap, sep)
        groupes = {}
        for u in uids:
            if u in presents and u in entetes:
                groupes.setdefault(choix[u], []).append(u)
            elif u in presents:
                echecs.append({'uid': u, 'motif': B.MOTIFS['absent']})
        interruption = ''
        # 5.6.118 (lot B) : journal d'intentions par courriel (UIDVALIDITY et UID) ; un courriel encore « à vérifier » bloque la relance
        from . import intentions56118 as I
        compte_imap = _compte(cfg)
        cle_el = {u: 'imap:%s:%s:%s:%s' % (compte_imap, dossier, validite, u) for g in groupes.values() for u in g}
        I.exiger_libres(desk, str(owner), list(cle_el.values()))
        ordre = [u for g in groupes.values() for u in g]
        rang_de = {u: i for i, u in enumerate(ordre)}
        op = I.ouvrir(desk, str(owner), 'g117_classer', 'g117:%s:%s' % (owner, cle),
                      [(cle_el[u], {'origine': dossier, 'validite': validite, 'uid': u, 'mid': entetes[u].mid,
                                    'objet': entetes[u].subject[:120], 'matter': choix[u][0]}) for u in ordre])
        try:   # 5.6.118 (audit B08) : un arrêt en cours de lot garde ce qui a été déplacé (journal, annulation) ; jamais un lot perdu
            for (matter, theme), groupe in groupes.items():
                pause5629.checkpoint(desk)
                sd = B.sous_dossier(desk, acteur, owner, matter, box=box)
                if sd['cree']:
                    crees.append((sd['dossier'], 'dossier', matter))
                cible = sd['dossier']
                if theme:
                    nom = cible + sep + B.nom_sur(theme, sep)
                    if nom not in {x['name'] for x in B.lister_imap(box)}:
                        B._creer(desk, box, nom)
                        crees.append((nom, 'theme', matter))
                    cible = nom
                _select(box, dossier, False)                      # la création a pu changer la sélection : rétablie, UIDVALIDITY recontrôlée
                if str(box.validity) != validite:
                    raise Stop('boite_reindexee')
                if cible == dossier:
                    echecs += [{'uid': u, 'motif': 'déjà dans ce sous-dossier'} for u in groupe]
                    continue
                pause5629.checkpoint(desk)
                for u in groupe:                                  # écrit et validé avant l'effet
                    I.noter(desk, op, rang_de[u], 'commence', cible=cible)
                erreur, verdicts = None, {}
                try:
                    accepte = B._deplacer(box, groupe, cible)
                except Exception as ex:   # noqa: BLE001 — constat (lectures seules) ; un courriel constaté déplacé est journalisé et annulable
                    verdicts = {u: I.conclure(desk, op, rang_de[u], lambda u=u: _constat_deplacement(box, dossier, validite, u, entetes[u].mid, cible))
                                for u in groupe}
                    if 'confirme' not in verdicts.values():
                        raise
                    erreur, accepte = ex, True
                restants = set(B._presents(box, groupe)) | {u for u, v in verdicts.items() if v != 'confirme'}
                for u in groupe:
                    if verdicts.get(u) in ('incertain', 'non_fait'):
                        continue                                  # constat déjà inscrit : jamais réécrit en « fait »
                    I.noter(desk, op, rang_de[u], 'non_fait' if u in restants else 'confirme',
                            'toujours dans le dossier d’origine' if u in restants else '')
                partis = [u for u in groupe if u not in restants]
                echecs += [{'uid': u, 'motif': B.MOTIFS['refuse' if not accepte else 'non_constate']} for u in groupe if u in restants]
                if not partis:
                    continue
                B._suivre_deplacement(desk, cfg, dossier, partis, cible)
                cible_validite = str(box.select(cible))           # lecture seule : retrouver chaque courriel à sa nouvelle place
                pris = set()
                for u in partis:
                    mail = entetes[u]
                    nouveau = _trouver(box, mail.mid)
                    if nouveau in pris:
                        nouveau = ''
                    pris.add(nouveau)
                    lien, registre = _rattacher(desk, acteur, cfg, mail, matter, cible, cible_validite, nouveau) if nouveau else ('', '')
                    elements.append({'uid': u, 'mid': mail.mid, 'objet': mail.subject[:300], 'expediteur': str(mail.msg.get('From', ''))[:300], 'matter': matter,
                                     'theme': theme, 'raison': '', 'cible': cible, 'cible_validite': cible_validite, 'cible_uid': nouveau, 'lien': lien,
                                     'registre': registre, 'mail': mail})
                _select(box, dossier, False)
                if str(box.validity) != validite:
                    raise Stop('boite_reindexee')
                if erreur is not None:                            # ce groupe est journalisé : l'erreur d'origine arrête la suite du lot
                    raise erreur
        except Exception as ex:   # noqa: BLE001 — rien de fait : l'erreur d'origine remonte telle quelle
            if not elements and not crees:
                raise
            interruption = str(ex).split(':')[0] if isinstance(ex, Stop) else 'erreur_inattendue'
            echecs.append({'uid': '', 'motif': 'lot interrompu, vérifier les courriels restants avant de relancer'})
        finally:
            I.clore(desk, op)
        # raison notée au journal : règles 1 à 3 relues sur les en-têtes (la règle 4 lit le texte : « choix confirmé par l'avocat »)
        for el in elements:
            proposee, raison, confiance, _ = determiner(desk, cfg, el['mail'], visibles, avec_proposition=False)
            el['raison'] = (raison if confiance == 'sure' else 'confirmé par l’avocat (%s)' % raison) if proposee == el['matter'] else 'choix confirmé par l’avocat'
        for rang, el in enumerate(elements):
            desk.db.execute('INSERT INTO classement56117_elements(lot,rang,message_id,objet,expediteur,matter,theme,raison,origine,origine_validite,origine_uid,'
                            'cible,cible_validite,cible_uid,lien_portefeuille,lien_registre,etat,modifie_le) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                            (lot, rang, el['mid'], el['objet'], el['expediteur'], el['matter'], el['theme'], el['raison'], dossier, validite, el['uid'],
                             el['cible'], el['cible_validite'], el['cible_uid'], el['lien'], el['registre'], 'classe', maintenant))
        for nom, genre, matter in crees:
            desk.db.execute('INSERT OR IGNORE INTO classement56117_dossiers(lot,nom_imap,genre,matter,etat,modifie_le) VALUES(?,?,?,?,?,?)',
                            (lot, nom, genre, matter, 'cree', maintenant))
        if elements or crees:
            desk.db.execute('INSERT INTO classement56117_lots(id,compte,role,compte_imap,origine,etat,demandes,classes,echecs,cree_le) VALUES(?,?,?,?,?,?,?,?,?,?)',
                            (lot, str(owner), str(acteur[1]), _compte(cfg), dossier, 'classe', len(uids), len(elements), len(echecs), maintenant))
        desk.db.commit()
        n = len(elements)
        message = ('%d courriel%s classé%s' % (n, 's' if n > 1 else '', 's' if n > 1 else '')) if n else 'Aucun courriel classé'
        if echecs:
            message += ', %d non classé%s (%s)' % (len(echecs), 's' if len(echecs) > 1 else '', ', '.join(sorted({e['motif'] for e in echecs}))[:200])
        message += '.'
        if crees:
            message += ' Sous-dossier%s créé%s : %s.' % ('s' if len(crees) > 1 else '', 's' if len(crees) > 1 else '',
                                                        ', '.join('« %s »' % lisible(c[0], sep, pref) for c in crees)[:300])
        out = {'partiel': bool(interruption), 'erreur_code': interruption, 'lot': lot if (elements or crees) else '', 'classes': n, 'uids_classes': [el['uid'] for el in elements], 'echecs': echecs,
               'crees': [lisible(c[0], sep, pref) for c in crees], 'message': message,
               'annulable_jusqu_au': (datetime.now(timezone.utc) + timedelta(days=JOURS_ANNULATION)).isoformat(timespec='seconds') if n else ''}
        desk.audit('classement56117_lot', {'lot': lot, 'demandes': len(uids), 'classes': n, 'echecs': len(echecs), 'sous_dossiers_crees': len(crees),
                                          'par': str(owner)[:80]})
        B._garder(desk, owner, cle, corps, out)
        return out
    finally:
        box.close()


# ------------------------------------------------------------------------------------------------ derniers classements et annulation
def _limite():
    return (datetime.now(timezone.utc) - timedelta(days=JOURS_ANNULATION)).isoformat(timespec='seconds')


def classements(desk, acteur):
    """Lots de la personne des 7 derniers jours (le plus récent d'abord), avec leurs courriels : d'où, vers où, état. Lecture seule."""
    from . import intentions56118 as I
    # 5.6.118 (lot B) : courriels d'un classement interrompu dont la place n'a pas pu être constatée (jamais redéplacés d'office)
    verifier = [{'id': x['id'], 'objet': x['element'].get('objet', ''), 'origine': x['element'].get('origine', ''),
                 'cible': x['element'].get('cible', ''), 'le': x['maj_le']} for x in I.a_verifier(desk, str(acteur[0]), 'g117_classer')]
    if not _table(desk, 'classement56117_lots'):
        return {'lots': [], 'jours': JOURS_ANNULATION, 'a_verifier': verifier}
    cfg = desk.c.get('mail') or {}
    visibles = None
    lots = []
    for r in desk.db.execute('SELECT * FROM classement56117_lots WHERE compte=? AND compte_imap=? AND cree_le>=? ORDER BY cree_le DESC LIMIT 50',
                             (str(acteur[0]), _compte(cfg), _limite())).fetchall():
        if visibles is None:
            visibles = _dossiers_visibles(desk, acteur)
        elements = []
        for x in desk.db.execute('SELECT * FROM classement56117_elements WHERE lot=? ORDER BY rang', (r['id'],)):
            reserve = x['matter'] not in visibles
            elements.append({'objet': '' if reserve else x['objet'], 'expediteur': '' if reserve else x['expediteur'],
                             'dossier': '' if reserve else matter_display(visibles[x['matter']]), 'reserve': reserve, 'origine': x['origine'],
                             'cible': x['cible'], 'etat': x['etat'], 'motif': x['motif'], 'raison': x['raison']})
        dossiers = [dict(d) for d in desk.db.execute('SELECT nom_imap, genre, etat FROM classement56117_dossiers WHERE lot=? ORDER BY genre, nom_imap', (r['id'],))]
        lots.append({'id': r['id'], 'cree_le': r['cree_le'], 'etat': r['etat'], 'classes': r['classes'], 'echecs': r['echecs'], 'origine': r['origine'],
                     'annule_le': r['annule_le'], 'bilan': json.loads(r['bilan']) if r['bilan'] else None, 'elements': elements, 'dossiers': dossiers,
                     'annulable': r['etat'] == 'classe'})
    return {'lots': lots, 'jours': JOURS_ANNULATION, 'a_verifier': verifier}


def annuler(desk, acteur, data, owner='cabinet'):
    """« Annuler » un lot de la personne (7 jours) : courriels remis dans leur dossier d'origine, rattachements créés retirés, sous-dossiers
    créés supprimés s'ils sont restés vides ; un courriel qui n'est plus là où il avait été rangé n'est pas touché."""
    from . import pause5629, dossiers5697
    from . import boite56106 as B
    from .drafts440 import _select
    ident = str(data.get('lot') or '')
    if not re.fullmatch(r'[0-9a-f]{32}', ident):
        raise Stop('introuvable')
    corps = {'op': 'annuler56117', 'lot': ident}
    cle = str(data.get('cle') or '')
    deja = B._recu(desk, owner, cle, corps)
    if deja is not None:
        return deja
    cfg = desk.c['mail']
    lot = desk.db.execute('SELECT * FROM classement56117_lots WHERE id=? AND compte=? AND compte_imap=?', (ident, str(owner), _compte(cfg))).fetchone()
    if not lot:
        raise Stop('introuvable')
    if lot['etat'] != 'classe':
        out = {'lot': ident, 'remis': 0, 'non_touches': [], 'message': 'Ce classement a déjà été annulé.'}
        B._garder(desk, owner, cle, corps, out)
        return out
    if lot['cree_le'] < _limite():
        raise Stop('classement_trop_ancien')
    elements = desk.db.execute("SELECT * FROM classement56117_elements WHERE lot=? AND etat='classe' ORDER BY rang", (ident,)).fetchall()
    box = mbx.Mailbox(cfg)
    remis, non_touches, maintenant = [], [], _now()

    def noter(el, etat, motif):
        desk.db.execute('UPDATE classement56117_elements SET etat=?, motif=?, modifie_le=? WHERE lot=? AND rang=?', (etat, motif[:200], maintenant, ident, el['rang']))
        if etat != 'annule':
            non_touches.append({'objet': el['objet'][:200], 'motif': motif})

    try:
        lignes_imap = B.lister_imap(box)
        noms = {x['name'] for x in lignes_imap}
        sep = B.separateur(lignes_imap)
        pref = B.prefixe_personnel(lignes_imap, sep)
        par_cible = {}
        for el in elements:
            par_cible.setdefault(el['cible'], []).append(el)
        for cible, groupe in par_cible.items():
            if cible not in noms:
                for el in groupe:
                    noter(el, 'non_touche', 'le sous-dossier « %s » n’existe plus : courriel non touché' % lisible(cible, sep, pref))
                continue
            validite = str(_select(box, cible, False))
            places = {}
            for el in groupe:
                u = _trouver(box, el['message_id'], (el['cible_uid'],)) if el['message_id'] else (
                    el['cible_uid'] if el['cible_uid'] and el['cible_validite'] == validite and B._presents(box, [el['cible_uid']]) else '')
                if not u or u in places.values():
                    noter(el, 'non_touche', 'n’est plus dans « %s » (déplacé depuis ailleurs ou supprimé) : non touché' % lisible(cible, sep, pref))
                    continue
                places[el['rang']] = u
            if places:
                autorises = set(B._autorises(desk, acteur, box, cfg, cible, validite, list(places.values())))
                for el in groupe:
                    if el['rang'] in places and places[el['rang']] not in autorises:
                        noter(el, 'non_touche', 'courriel réservé : non touché')
                        places.pop(el['rang'])
            par_origine = {}
            for el in groupe:
                if el['rang'] in places:
                    if el['origine'] not in noms:
                        noter(el, 'non_touche', 'le dossier d’origine « %s » n’existe plus : courriel laissé dans « %s »' % (
                            lisible(el['origine'], sep, pref), lisible(cible, sep, pref)))
                        continue
                    par_origine.setdefault(el['origine'], []).append(el)
            for origine, els in par_origine.items():
                uids = [places[el['rang']] for el in els]
                pause5629.checkpoint(desk)
                _select(box, cible, False)
                accepte = B._deplacer(box, uids, origine)
                restants = set(B._presents(box, uids))
                for el, u in zip(els, uids):
                    if u in restants:
                        noter(el, 'annulation_echouee', 'refusé par le serveur' if not accepte else 'effet non constaté chez le serveur')
                        continue
                    if el['lien_portefeuille']:
                        desk.db.execute('DELETE FROM portfolio_mail_links WHERE id=? AND source=?', (el['lien_portefeuille'], SOURCE))
                    if el['lien_registre']:
                        n = desk.db.execute("DELETE FROM message_dossier5697 WHERE message_ref=? AND dossier_id=? AND provenance='detecte' AND version=1",
                                            (el['lien_registre'], el['matter'])).rowcount
                        if n:
                            dossiers5697._journal(desk, el['matter'], str(owner), 'courriel_declasse', {'message_ref': el['lien_registre'],
                                                                                                         'motif': 'annulation du classement automatique'})
                    B._suivre_deplacement(desk, cfg, cible, [u], origine)
                    noter(el, 'annule', 'remis dans « %s »' % lisible(origine, sep, pref))
                    remis.append(el['rang'])
            desk.db.commit()
        # sous-dossiers créés par ce lot : supprimés seulement s'ils sont restés vides (le thème d'abord, puis le sous-dossier du dossier)
        supprimes, gardes = [], []
        for d in desk.db.execute("SELECT * FROM classement56117_dossiers WHERE lot=? AND etat='cree' ORDER BY genre DESC, length(nom_imap) DESC", (ident,)).fetchall():
            noms = {x['name'] for x in B.lister_imap(box)}
            if d['nom_imap'] not in noms:
                desk.db.execute("UPDATE classement56117_dossiers SET etat='absent', modifie_le=? WHERE lot=? AND nom_imap=?", (maintenant, ident, d['nom_imap']))
                continue
            vide = not any(n.startswith(d['nom_imap'] + sep) for n in noms)
            if vide:
                box.select(d['nom_imap'])
                status, res = box.conn.uid('SEARCH', None, 'ALL')
                vide = status == 'OK' and not (res and res[0] and res[0].split())
            if not vide:
                desk.db.execute("UPDATE classement56117_dossiers SET etat='garde', modifie_le=? WHERE lot=? AND nom_imap=?", (maintenant, ident, d['nom_imap']))
                gardes.append(lisible(d['nom_imap'], sep, pref))
                continue
            pause5629.checkpoint(desk)
            box.conn.select(mbx.imap_quote(mbx.modified_utf7(cfg['inbox'])), readonly=True)   # le dossier à supprimer n'est plus sélectionné
            box.selected = ''
            status, _ = box.conn.delete(mbx.imap_quote(mbx.modified_utf7(d['nom_imap'])))
            if status != 'OK' or d['nom_imap'] in {x['name'] for x in B.lister_imap(box)}:
                desk.db.execute("UPDATE classement56117_dossiers SET etat='garde', modifie_le=? WHERE lot=? AND nom_imap=?", (maintenant, ident, d['nom_imap']))
                gardes.append(lisible(d['nom_imap'], sep, pref))
                continue
            if d['genre'] == 'dossier':
                desk.db.execute('DELETE FROM boite56106_sous_dossiers WHERE matter_id=? AND compte_imap=? AND nom_imap=?', (d['matter'], _compte(cfg), d['nom_imap']))
            desk.db.execute("UPDATE classement56117_dossiers SET etat='supprime', modifie_le=? WHERE lot=? AND nom_imap=?", (maintenant, ident, d['nom_imap']))
            supprimes.append(lisible(d['nom_imap'], sep, pref))
        etat = 'annule' if not non_touches else 'annule_en_partie'
        message = '%d courriel%s remis dans %s dossier d’origine.' % (len(remis), 's' if len(remis) > 1 else '', 'leur' if len(remis) > 1 else 'son')
        if non_touches:
            message += ' %d non touché%s (%s).' % (len(non_touches), 's' if len(non_touches) > 1 else '', '; '.join(sorted({x['motif'] for x in non_touches}))[:300])
        if supprimes:
            pl = 's' if len(supprimes) > 1 else ''
            message += ' Sous-dossier%s vide%s supprimé%s : %s.' % (pl, pl, pl, ', '.join('« %s »' % x for x in supprimes))
        if gardes:
            pl = 's' if len(gardes) > 1 else ''
            message += ' Sous-dossier%s gardé%s car non vide%s : %s.' % (pl, pl, pl, ', '.join('« %s »' % x for x in gardes))
        bilan = {'remis': len(remis), 'non_touches': non_touches, 'sous_dossiers_supprimes': supprimes, 'sous_dossiers_gardes': gardes}
        desk.db.execute('UPDATE classement56117_lots SET etat=?, annule_le=?, annule_par=?, bilan=? WHERE id=?',
                        (etat, maintenant, str(owner)[:120], json.dumps(bilan, ensure_ascii=False), ident))
        desk.db.commit()
        desk.audit('classement56117_annulation', {'lot': ident, 'remis': len(remis), 'non_touches': len(non_touches), 'supprimes': len(supprimes),
                                                  'par': str(owner)[:80]})
        out = {'lot': ident, 'remis': len(remis), 'non_touches': non_touches, 'sous_dossiers_supprimes': supprimes, 'sous_dossiers_gardes': gardes,
               'etat': etat, 'message': message}
        B._garder(desk, owner, cle, corps, out)
        return out
    finally:
        box.close()


# ------------------------------------------------------------------------------------------------ suivi de « Répondre par IA »
ETATS_SUIVI = {
    'pret': 'Brouillon prêt : dans « À relire » et dans le dossier Brouillons de la messagerie. Rien n’est envoyé.',
    'a_decider': 'Réponse préparée qui attend votre décision : ouvrez « À relire ».',
    'en_cours': 'En préparation…',
    'attente': 'En attente : l’IA est en pause ou hors de ses horaires ; la préparation reprendra seule.',
    'echec': 'La réponse n’a pas pu être préparée : rouvrez le courriel et utilisez « Générer une réponse avec l’IA dans les projets à relire ».',
    'annule': 'Préparation annulée ou écartée.',
}


def suivi(desk, acteur, valeur):
    """État des travaux ``prepare_reply`` désignés ; un travail d'un autre genre ou sur un courriel que la personne ne voit pas est absent."""
    from .acces_courriel56100 import filtrer
    ids = [x for x in re.split(r'[,\s]+', str(valeur or '')) if re.fullmatch(r'\d{1,12}', x)][:MAX_SUIVI]
    out = []
    for jid in dict.fromkeys(ids):
        r = desk.db.execute('SELECT id, kind, status, args, result FROM jobs WHERE id=?', (int(jid),)).fetchone()
        if not r or r['kind'] != 'prepare_reply':
            continue
        try:
            args = json.loads(r['args'] or '{}')
        except ValueError:
            continue
        cle = str(args.get('key') or '')
        if not cle or not filtrer(desk, acteur, [cle]):
            continue
        try:
            resultat = json.loads(r['result'] or '{}') if r['result'] else {}
        except ValueError:
            resultat = {}
        statut = r['status']
        if statut == 'done':
            etat = 'pret' if resultat.get('projet_prepare') and resultat.get('depot_autorise') is not False else 'a_decider'
        elif statut in ('pending', 'running', 'cancel_requested'):
            etat = 'en_cours'
        elif statut == 'suspended':
            etat = 'attente'
        elif statut == 'error':
            etat = 'echec'
        else:
            etat = 'annule'
        out.append({'job': int(jid), 'etat': etat, 'libelle': ETATS_SUIVI[etat]})
    return {'travaux': out, 'a_relire': '/a-relire'}


# ------------------------------------------------------------------------------------------------ page et API
def tete_html(prefix, desk=None, owner='cabinet'):
    """Feuille et script de la barre « Résumer / Répondre par IA / Classer automatiquement » (nouvelle interface seulement)."""
    from html import escape
    if desk is not None:
        from .interface56100 import active
        if not active(desk, owner):
            return ''
    p = escape(prefix, quote=True)
    return '<link rel="stylesheet" href="%s/static/v56117-courriels.css"><script defer src="%s/static/v56117-courriels.js"></script>' % (p, p)


def allowed(role, method, api):
    reste = str(api or '').split('?', 1)[0][len(PREFIXE):].strip('/') if str(api or '').startswith(PREFIXE) else ''
    if method in ('GET', 'HEAD'):
        return reste in ROUTES_GET and role in ROLES
    return method == 'POST' and reste in ROUTES_POST and role in ROLES


def message(code):
    if code in MESSAGES:
        return MESSAGES[code]
    from .boite56106 import message as message56106
    return message56106(code)


def _prive(out):
    out['headers'] = [h for h in out.get('headers', []) if h[0].lower() != 'cache-control'] + [('Cache-Control', 'private, no-store')]
    return out


def api(env, desk, auth, prefix, name, args, method):
    import imaplib
    import socket
    import ssl
    from .web440 import check_post, json_out
    from .web567 import actor
    owner, role = actor(env)
    reste = str(name).split('?', 1)[0][len(PREFIXE):].strip('/')
    try:
        try:
            if reste not in ROUTES_GET + ROUTES_POST:
                raise Stop('route_inconnue')
            if role not in ROLES:
                raise Stop('role_insuffisant')
            acteur = (owner, role)
            if method in ('GET', 'HEAD'):
                if reste == 'suivi':
                    return _prive(json_out(suivi(desk, acteur, args.get('jobs'))))
                if reste == 'classements':
                    return _prive(json_out(classements(desk, acteur)))
                if reste == 'themes':
                    return _prive(json_out(dict(themes(desk), modifiable=role == 'administrateur')))
                raise Stop('route_inconnue')
            if method != 'POST':
                raise Stop('route_inconnue')
            if int(env.get('CONTENT_LENGTH') or 0) > 64 * 1024:
                raise Stop('requete_trop_longue')
            data = check_post(env, auth)
            if reste == 'classer/apercu':
                return _prive(json_out(apercu(desk, acteur, data)))
            if reste == 'classer/appliquer':
                return _prive(json_out(appliquer(desk, acteur, data, owner)))
            if reste == 'classements/annuler':
                return _prive(json_out(annuler(desk, acteur, data, owner)))
            if reste == 'classements/verifie':   # 5.6.118 (lot B) : la personne a regardé les deux dossiers ; rien n'est déplacé
                from . import intentions56118 as I
                return _prive(json_out(I.verifie(desk, owner, data.get('id'), data.get('cle'))))
            if reste == 'themes':
                return _prive(json_out(regler_themes(desk, acteur, data)))
            raise Stop('route_inconnue')
        except (TimeoutError, socket.timeout):
            raise Stop('imap_delai_depasse') from None
        except (imaplib.IMAP4.error, ssl.SSLError, ConnectionError, EOFError):
            raise Stop('connexion_imap_interrompue') from None
    except Stop as ex:
        code = str(ex).split(':')[0]
        if code in NEUTRES:
            code = 'introuvable' if code != 'dossier_messagerie_inconnu' else code
        return _prive(json_out({'error': code, 'message': message(code)}, STATUTS.get(code, '400 Bad Request')))
