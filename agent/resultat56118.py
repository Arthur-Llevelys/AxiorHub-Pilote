"""5.6.118 (lot O, O1 et O2) : carte commune « Résultat à valider » — une mission, un résultat complet relu ensemble.

Principe (demande de l'avocat du 2026-12-05) : la mission rend un résultat complet et définitif, prêt à valider ; l'avocat valide
l'ensemble puis envoie lui-même. Ce module ne produit rien : il décrit, relit et valide ce que les producteurs ont écrit (missions
complexes ``taches5614``, devis et factures ``factures56118``, et les sous-missions de la recherche approfondie du lot O4, ``recherche_approfondie56118``).

- **Manifeste** (``element``, ``carte``) : chaque fichier produit avec son rôle (conclusions Word, PDF rouvert, bordereau, pièce tamponnée,
  projet RPVA…), son chemin, son empreinte SHA-256, un aperçu (texte relu, pages) et son état (« prêt », « à vérifier », « non produit »).
  Chaque élément dit de quelle **partie** il vient (``partie``) : une correction relance seulement cette partie.
- **Reste à vérifier** : liste toujours affichée (jamais repliée ni cachée), alimentée par les producteurs (réserves du contrôle,
  pièces manquantes, PDF non produit, profil e-Barreau absent…).
- **Questions bloquantes regroupées** (``questions_de``) : toutes les décisions ouvertes de la mission dans un seul formulaire, présenté
  comme la carte « Informations à compléter » du lecteur commun (lot H, ``completer56118``) : trois à cinq champs d'abord, le reste replié,
  « Indispensable pour cette étape » / « Facultatif », suggestions en boutons, champ libre. Le registre du lot H est propre au dossier
  (questionnaire, questions ciblées) ; les questions d'une mission lui appartiennent : seules la présentation et les libellés sont repris.
- **Empreinte d'ensemble** (``empreinte``) : rôles, parties, chemins, empreintes et états de TOUS les éléments, plus le reste à vérifier.
  La validation porte sur cette empreinte ; tout changement (fichier modifié, nouvelle version, partie corrigée) l'invalide.
- **Relecture avant validation** (``relire``) : chaque fichier est relu à son chemin et son empreinte recomparée ; un écart rend la
  validation « à renouveler ».
- **O2 — aucun envoi** : la carte porte ``envoye: False`` ; aucun appel d'envoi, de dépôt ni de signature n'existe dans ce module. Le projet
  RPVA reste un projet (``envoi_portail56111``, état « projet ») jusqu'à la validation ; le certificat et le PIN restent à l'avocat.

Routes ``/api440/m56118/resultat/<action>`` : ``carte`` et ``fichier`` (GET, trois rôles), ``repondre`` et ``corriger`` (POST, trois rôles),
``valider`` (POST, avocat ou administrateur). Réponses ``no-store`` ; mission, propriétaire et empreinte relus par le service.
"""
import hashlib
import json
import re
import sqlite3

from .common import Stop

PREFIXE = 'm56118/resultat/'
ROLES = ('administrateur', 'avocat', 'assistant')
VALIDEURS = ('administrateur', 'avocat')
TITRE = 'Résultat à valider'
MAX_POST = 40_000
OUVERTS_MAX = 5
ROLES_ELEMENT = {
    'acte_word': 'Conclusions (Word)', 'acte_pdf': 'Conclusions (PDF rouvert)', 'bordereau_word': 'Bordereau de communication de pièces (Word)',
    'bordereau_pdf': 'Bordereau de communication de pièces (PDF)', 'piece': 'Pièce numérotée et tamponnée', 'pieces_fusion': 'Pièces réunies en un PDF',
    'envoi_ebarreau': 'Envoi e-Barreau (10 Mo au plus)', 'compte_rendu': 'Compte rendu de préparation des pièces', 'projet_rpva': 'Projet de message RPVA',
    # 5.6.118 (lots O4 et O5) : éléments de la recherche approfondie (sans fichier : leur empreinte est celle de leur contenu)
    'note_synthese': 'Note de synthèse pour l’avocat', 'questions_client': 'Projet de questions au client (jamais envoyé)',
    'relecture': 'Relecture contradictoire',
    'brouillon_facture': 'Brouillon dans l’outil de facturation', 'pdf_facture': 'PDF du brouillon', 'projet_courriel': 'Projet de courriel au client',
    # 5.6.118 (lot O, cas 3) : rôles génériques d'une formalité (le libellé peut être précisé par le producteur : ``role_libelle``)
    'formalite_donnees': 'Données de la formalité', 'formalite_piece': 'Pièce jointe à la formalité', 'formalite_navigateur': 'Étape du navigateur confiée au poste',
    'formalite_recapitulatif': 'Récapitulatif de la formalité',
    'document': 'Document'}
# 5.6.118 (lot O, cas 2) : « acte_word » et « acte_pdf » d'un autre parcours que les conclusions (acte, contrat, protocole…) : libellé générique
ROLES_ACTE_GENERIQUES = {'acte_word': 'Acte (Word)', 'acte_pdf': 'Acte (PDF rouvert)'}
ETATS_ELEMENT = {'pret': 'Prêt', 'a_verifier': 'À vérifier', 'indisponible': 'Non produit', 'manquant': 'Manquant'}
ETATS_VALIDATION = {'a_valider': 'À valider', 'validee': 'Validé par l’avocat (rien n’est envoyé)', 'a_renouveler': 'Validation à renouveler : un élément a changé',
                    'en_preparation': 'En préparation', 'questions': 'Questions à trancher', 'a_completer': 'À compléter par vous'}
NIVEAUX_LIBELLES = {'indispensable': 'Indispensable pour cette étape', 'facultatif': 'Facultatif'}
STATUTS = {'introuvable': '404 Not Found', 'mission_absente': '404 Not Found', 'role_insuffisant': '403 Forbidden', 'origine_ou_csrf_refuse': '403 Forbidden',
           'empreinte_perimee': '409 Conflict', 'resultat_modifie_depuis_presentation': '409 Conflict', 'validation_non_demandee': '409 Conflict',
           'decision_deja_traitee': '409 Conflict', 'partie_inconnue': '422 Unprocessable Entity', 'requete_trop_longue': '413 Payload Too Large'}
MESSAGES = {
    'introuvable': 'Mission ou fichier introuvable, ou vous n’y avez pas accès.',
    'mission_absente': 'Mission introuvable, ou vous n’y avez pas accès.',
    'role_insuffisant': 'Votre rôle ne permet pas cette action.',
    'empreinte_requise': 'Rechargez la carte puis validez de nouveau.',
    'empreinte_perimee': 'Le résultat a changé depuis l’affichage : relisez la nouvelle version avant de valider.',
    'resultat_modifie_depuis_presentation': 'Un fichier a changé depuis la présentation : la validation est à renouveler.',
    'validation_non_demandee': 'Le résultat n’est pas encore prêt à valider.',
    'decision_deja_traitee': 'Cette question a déjà reçu une réponse : rechargez la carte.',
    'partie_inconnue': 'Choisissez la partie à corriger.',
    'instruction_revision_requise': 'Décrivez la correction attendue.',
    'mission_droit_ouvert': 'Une règle de droit de ce document n’a pas de texte lu : il ne peut pas être validé ici. Complétez le Word vous-même, ou installez les codes officiels (Paramètres › Recherche) puis relancez le travail.',
    'validation_malgre_blocage_motif_requis': 'Le contrôle a relevé un blocage : indiquez le motif de votre validation.',
    'reponse_invalide': 'Une réponse est mal formée : rechargez la carte.',
    'requete_trop_longue': 'Demande trop volumineuse.',
}


def _sha(data):
    return hashlib.sha256(data if isinstance(data, (bytes, bytearray)) else str(data).encode('utf-8')).hexdigest()


def _canon(valeur):
    return json.dumps(valeur, ensure_ascii=False, sort_keys=True, separators=(',', ':'), default=str)


# ------------------------------------------------------------------------------------------------ manifeste
def libelle_role(role, parcours=''):
    """Libellé d'un rôle ; pour un acte qui n'est pas des conclusions, « Acte (Word) » / « Acte (PDF rouvert) »."""
    if parcours and parcours != 'conclusions' and role in ROLES_ACTE_GENERIQUES:
        return ROLES_ACTE_GENERIQUES[role]
    return ROLES_ELEMENT.get(role, ROLES_ELEMENT['document'])


def element(role, libelle='', partie='', chemin='', sha256='', taille=0, pages=0, apercu='', etat='pret', motif='', numero='', origine='', role_libelle='', parcours=''):
    """Un élément du résultat. ``partie`` : la partie qui l'a produit (cible d'une correction ciblée). ``role_libelle`` (facultatif) précise le
    libellé du rôle ; ``parcours`` donne le libellé générique d'un acte qui n'est pas des conclusions."""
    if role not in ROLES_ELEMENT:
        role = 'document'
    if etat not in ETATS_ELEMENT:
        etat = 'a_verifier'
    nom_role = str(role_libelle or libelle_role(role, parcours))[:120]
    return {'role': role, 'role_libelle': nom_role, 'libelle': str(libelle or nom_role)[:300], 'partie': str(partie or '')[:40],
            'chemin': str(chemin or '')[:1000], 'nom': str(chemin or '').rsplit('/', 1)[-1][:300], 'sha256': str(sha256 or '')[:64], 'taille': int(taille or 0),
            'pages': int(pages or 0), 'apercu': apercu_texte(apercu), 'etat': etat, 'etat_libelle': ETATS_ELEMENT[etat], 'motif': str(motif or '')[:300],
            'numero': str(numero or '')[:20], 'origine': str(origine or '')[:120]}


def apercu_texte(texte, n=320):
    t = re.sub(r'\s+', ' ', str(texte or '')).strip()
    return t if len(t) <= n else t[:n - 1].rstrip() + '…'


def empreinte(elements, reste_a_verifier=()):
    """Empreinte d'ensemble : ce que l'avocat valide. Tout changement d'un élément (contenu, chemin, état) ou du reste à vérifier la change."""
    corps = [[e.get('role'), e.get('partie'), e.get('numero'), e.get('chemin'), e.get('sha256'), e.get('etat')] for e in elements]
    return _sha(_canon({'elements': corps, 'reste': [str(x) for x in reste_a_verifier]}))


def carte(titre, elements, reste_a_verifier=(), questions=(), parties=(), etat='a_valider', validation=None, source='', objet='', resume='', extra=None,
          controle=None):
    """Carte « Résultat à valider » (données) : manifeste, reste à vérifier, questions regroupées, parties corrigeables, empreinte d'ensemble.
    ``extra`` (lot O4) : sections propres au producteur (``approfondie`` : note de synthèse, couverture…), sans effet sur les clés communes.
    ``controle`` (5.6.119, lot C1) : ``{'texte', 'sources'}`` — le texte produit est contrôlé avant restitution (``citations56119``) : chaque
    phrase portant une référence absente des sources récupérées est listée « À relire » et la référence dans « Ce qui n'a pas pu être vérifié »
    (lignes du reste à vérifier, toujours affichées, comprises dans l'empreinte) ; section ``citations`` de la carte."""
    ordre = list(ROLES_ELEMENT)
    elements = sorted((dict(e) for e in elements), key=lambda e: ordre.index(e['role']) if e.get('role') in ordre else len(ordre))   # tri stable : acte, PDF, bordereau, pièces…
    reste = [str(x) for x in reste_a_verifier if str(x or '').strip()]
    citations = None
    if controle and str(controle.get('texte') or '').strip():
        from . import citations56119
        verdict = citations56119.controler_reponse(controle.get('texte'), controle.get('sources') or (), controle.get('contexte') or ())
        reste = citations56119.lignes_carte(verdict) + reste
        citations = citations56119.resume_carte(verdict)
    qs = [dict(q) for q in questions]
    ouvertes = [i for i, q in enumerate(qs) if q.get('niveau') == 'indispensable'][:OUVERTS_MAX]   # trois à cinq champs d'abord (lot H)
    ouvertes += [i for i, q in enumerate(qs) if i not in ouvertes][:max(0, 3 - len(ouvertes))]
    for i, q in enumerate(qs):
        q['ouverte'] = i in ouvertes
    comptes = {}
    for e in elements:
        comptes[e['role']] = comptes.get(e['role'], 0) + 1
    out = {'titre': TITRE if not titre else str(titre)[:200], 'source': source, 'objet': objet, 'etat': etat, 'etat_libelle': ETATS_VALIDATION.get(etat, etat),
            'resume': str(resume or '')[:600], 'elements': elements, 'comptes': comptes, 'reste_a_verifier': reste, 'questions': qs,
            'parties': [dict(p) for p in parties], 'empreinte': empreinte(elements, reste), 'validation': validation or None,
            'envoye': False, 'depose': False, 'signe': False,
            'note': 'Rien n’a été envoyé, déposé ni signé par AxiorHub : vous validez l’ensemble, puis vous envoyez vous-même (certificat et code PIN).'}
    if citations is not None:
        out['citations'] = citations
    for k, v in (extra or {}).items():
        if k not in out:
            out[k] = v
    return out


def relire(client, elements):
    """Relit chaque fichier du manifeste et compare son empreinte ; rend la liste des écarts (vide : tout est identique)."""
    ecarts = []
    for e in elements:
        if not e.get('chemin') or not e.get('sha256') or e.get('etat') == 'indisponible':
            continue
        try:
            raw = client.download(client.stat(e['chemin']))
        except Stop:
            ecarts.append('%s : fichier introuvable (%s)' % (e.get('role_libelle') or e.get('role'), e.get('nom') or e['chemin']))
            continue
        if _sha(raw) != e['sha256']:
            ecarts.append('%s : fichier modifié (%s)' % (e.get('role_libelle') or e.get('role'), e.get('nom') or e['chemin']))
    return ecarts


# ------------------------------------------------------------------------------------------------ questions regroupées
def question(ident, libelle, niveau='indispensable', suggestions=(), valeur='', etape='', aide='', type_='texte'):
    return {'id': str(ident)[:80], 'libelle': str(libelle)[:300], 'niveau': niveau if niveau in NIVEAUX_LIBELLES else 'facultatif',
            'niveau_libelle': NIVEAUX_LIBELLES.get(niveau, NIVEAUX_LIBELLES['facultatif']), 'suggestions': [dict(s) for s in suggestions][:8],
            'valeur': str(valeur or '')[:400], 'etape': str(etape or '')[:80], 'aide': str(aide or '')[:300], 'type': type_}


def questions_de(decisions):
    """Décisions ouvertes d'une mission → questions regroupées (une entrée par champ, rattachée à sa décision)."""
    out = []
    for d in decisions:
        p = d.get('payload') or {}
        base = {'decision': d['id'], 'genre': d.get('kind', '')}
        if isinstance(p.get('questions'), list) and p['questions']:
            for q in p['questions']:
                if isinstance(q, dict) and q.get('id'):
                    out.append({**question(q['id'], q.get('libelle', ''), q.get('niveau', 'indispensable'), q.get('suggestions') or (), q.get('valeur', ''),
                                           q.get('etape', ''), q.get('aide', ''), q.get('type', 'texte')), **base})
            continue
        if d.get('kind') == 'validation':
            continue
        options = p.get('options') or []
        if d.get('kind') == 'ecritures_ambigues' and p.get('candidates'):   # écritures à sélectionner : les fichiers candidats en boutons
            for champ, libelle, cote, aide in (('ecritures_notres', 'Nos dernières conclusions déposées dans cette instance', 'nôtres',
                                                'Choisissez « Aucune » si le cabinet n’a encore déposé aucune conclusion (premières conclusions, souvent en défense).'),
                                               ('ecritures_adverses', 'Dernier acte de l’adversaire (ses conclusions, ou l’assignation)', 'adverse',
                                                'C’est l’acte auquel nos conclusions répondent.')):
                sugg = sorted(p['candidates'], key=lambda c: c.get('suggested_side') != cote)[:6]
                choix = [{'valeur': c['path'], 'libelle': c['name']} for c in sugg]
                if champ == 'ecritures_notres':   # 5.6.123
                    choix = [{'valeur': 'aucune', 'libelle': 'Aucune : ce sont nos premières conclusions'}] + choix
                out.append({**question(champ, libelle, 'indispensable', choix, etape=d.get('label', ''), aide=aide, type_='choix'), **base})
            continue
        if p.get('fields'):
            from .procedure56123 import question_claire   # 5.6.123 : une vraie question, une aide, jamais le nom technique seul
            for f in p['fields'][:12]:
                libelle, aide = question_claire(f)
                out.append({**question(f, libelle, 'indispensable', etape=d.get('label', ''), aide=aide), **base})
        elif options:
            out.append({**question('choix', d.get('question', ''), 'indispensable', [{'valeur': o, 'libelle': str(o).replace('_', ' ')} for o in options],
                                   etape=d.get('label', ''), type_='choix'), **base})
        else:
            out.append({**question('reponse', d.get('question', ''), 'indispensable', etape=d.get('label', ''), type_='info'), **base})
    return out


# ------------------------------------------------------------------------------------------------ API
def allowed(role, method, api):
    reste = str(api or '').split('?', 1)[0]
    if not reste.startswith(PREFIXE):
        return False
    action = reste[len(PREFIXE):].strip('/')
    if method in ('GET', 'HEAD'):
        return action in ('carte', 'fichier') and role in ROLES
    if method == 'POST':
        return (action in ('repondre', 'corriger') and role in ROLES) or (action == 'valider' and role in VALIDEURS)
    return False


def message(code):
    from .erreurs5634 import explain
    return MESSAGES.get(code) or explain(code)


def livrables(desk, carte):
    """5.6.119 (R04) : chaque fichier du manifeste inscrit au registre des livrables porte son identifiant (``livrable``) et la même
    référence courte que Produire, Aujourd'hui et le dossier (``reference``). Lecture seule ; un fichier non inscrit n'en a pas."""
    from .interface56119 import document_par_chemin, livrable
    for e in (carte.get('elements') or []) if isinstance(carte, dict) else ():
        if e.get('chemin'):
            try:
                e.update(livrable(document_par_chemin(desk, e['chemin'], e.get('sha256') or '')))
            except sqlite3.Error:
                continue
    return carte


def _avancement(desk, carte, owner, admin):
    """Lot O4 : avancement des sous-missions de la recherche approfondie (état, sources, échanges), relu à chaque réponse de la route.
    5.6.119 (R04) : identifiants des livrables du manifeste (``livrables``)."""
    livrables(desk, carte)
    if isinstance(carte, dict) and carte.get('mission') and carte.get('source') == 'mission5614':
        try:
            from .recherche_approfondie56118 import avancement
            carte['sous_missions'] = avancement(desk, carte['mission'], owner, admin)
        except Stop:
            carte['sous_missions'] = None
    return carte


def api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor
    from . import taches5614

    def out(data, status='200 OK'):
        return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(data, ensure_ascii=False, default=str),
                'headers': [('Cache-Control', 'private, no-store')]}
    owner, role = actor(env)
    try:
        if not allowed(role, method, name):
            raise Stop('role_insuffisant' if str(name).split('?', 1)[0].startswith(PREFIXE) else 'route_inconnue')
        action = str(name).split('?', 1)[0][len(PREFIXE):].strip('/')
        admin = role == 'administrateur'
        if method in ('GET', 'HEAD'):
            ident = str((args or {}).get('mission') or '')
            if action == 'carte':
                return out(_avancement(desk, taches5614.carte_resultat(desk, ident, owner, admin, prefix), owner, admin))
            nom, raw, type_ = taches5614.fichier_resultat(desk, ident, owner, admin, str((args or {}).get('n') or ''))
            return {'status': '200 OK', 'kind': type_, 'body': raw, 'headers': [
                ('Cache-Control', 'private, no-store'), ('X-Content-Type-Options', 'nosniff'),
                ('Content-Disposition', 'attachment; filename="%s"' % re.sub(r'[^A-Za-z0-9._ -]', '-', nom)[:150])]}
        length = int(env.get('CONTENT_LENGTH') or 0) if str(env.get('CONTENT_LENGTH') or '0').isdigit() else 0
        if length > MAX_POST:
            raise Stop('requete_trop_longue')
        from .web440 import check_post
        data = check_post(env, auth)
        ident = str(data.get('mission') or '')
        if action == 'repondre':
            return out(_avancement(desk, taches5614.repondre_resultat(desk, ident, data.get('reponses') or {}, owner, admin, prefix), owner, admin))
        if action == 'corriger':
            return out(_avancement(desk, taches5614.corriger_resultat(desk, ident, str(data.get('partie') or ''), str(data.get('instruction') or ''), owner, admin, prefix),
                                   owner, admin))
        return out(_avancement(desk, taches5614.valider_resultat(desk, ident, str(data.get('empreinte') or ''), str(data.get('motif') or ''), owner, admin, prefix),
                               owner, admin))
    except sqlite3.OperationalError:
        return out({'error': 'base_occupee', 'message': 'Mission en cours d’écriture : nouvel essai dans un instant.'}, '503 Service Unavailable')
    except Stop as ex:
        code = str(ex).split(':')[0]
        return out({'error': code, 'message': message(code), 'detail': str(ex).split(':', 1)[1][:200] if ':' in str(ex) else ''},
                   STATUTS.get(code, '422 Unprocessable Entity'))
