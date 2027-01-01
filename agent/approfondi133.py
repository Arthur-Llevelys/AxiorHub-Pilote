"""5.6.133 (lot HV) : « Travail complet » demandé dans la discussion d'un dossier.

« Rédige la mise en demeure », « résume le rapport », « peut-il imposer cette mutation, et la date est-elle tenable ? » : la demande part en
travail de fond. L'IA locale lit les pièces utiles en entier, analyse, rédige, puis contrôle (``travail133``) ; les délais et les
montants sont calculés par le programme. Le résultat revient dans la même discussion, avec ce qui reste à vérifier et, pour un acte demandé, un
document Word rangé « à relire » dans le dossier. Une question simple garde la réponse immédiate.

Les pièces sont choisies par ``workspace.chat`` (droits, dossiers réservés, catégories fermées à l'IA, connecteurs) : ce module n'élargit rien, il
remplace seulement un extrait par le texte entier de la MÊME pièce. IA externe (5.6.135) : même travail si l'avocat a fixé sa dépense maximale, confidences
triées ici avant tout envoi (``externe135``) ; sinon le parcours habituel, en un seul appel."""
import json
import re

from . import modeles134 as M
from .common import Stop
from .modeles134 import JETONS_REPONSE
from .navigation133 import tr

TRAVAIL = 'travail133'
_LIGNES = {'type': 'array', 'maxItems': 500, 'items': {'type': 'string', 'maxLength': 60_000}}
REPONSE = {'type': 'object', 'properties': {'answer': {'type': 'string', 'maxLength': 400_000}, 'source_ids': _LIGNES, 'limits': _LIGNES, 'proposed_actions': _LIGNES},
           'required': ['answer', 'source_ids', 'limits', 'proposed_actions'], 'additionalProperties': False}      # résultat d'un travail complet
ACTIF = 'approfondi133:actif'
SOUS_DOSSIER = 'Projets AxiorHub'
_VERBE = re.compile(r"\b(?:r[ée]dige(?:[rz]|s)?|pr[ée]pare(?:[rz])?|[ée]cri(?:s|re|vez)|[ée]tabli(?:s|r|ssez)|dresse[rz]?|r[ée]sume[rz]?|synth[ée]tise[rz]?|reli(?:s|re|sez)|"
                    r"r[ée]vise[rz]?|analyse[rz]?|compare[rz]?|fai(?:s|re|tes)(?:[- ]moi)?\s+(?:une?|le|la|les)\s+(?:note|synth[èe]se|chronologie|r[ée]sum[ée]|analyse|"
                    r"consultation|tableau|point|fiche|projet))\b", re.I)
_VITE = re.compile(r"\b(?:r[ée]ponse\s+rapide|rapidement|vite|en\s+(?:deux|quelques)\s+mots|en\s+une\s+phrase)\b", re.I)
_COMPLET = re.compile(r"\b(?:travail\s+(?:complet|approfondi)|analyse\s+(?:compl[èe]te|approfondie)|en\s+profondeur|prends\s+(?:ton|le)\s+temps)\b", re.I)
# Autres parcours, déjà servis ailleurs : agenda, envois, appels, factures, courriels.
_AILLEURS = re.compile(r"\b(?:rendez[- ]vous\s+(?:le|avec|pour)|agenda|t[âa]che|rappel|relance[rz]?|factur\w+|envoie|envoyez|appelle|appeler|sms|whatsapp|"
                       r"(?:mail|e-?mail|courriel)s?\s+(?:[àa]|au|aux|pour|de\s+r[ée]ponse))\b|\br[ée]ponds?\b.{0,30}\b(?:mail|e-?mail|courriel)", re.I)
# 5.6.135 : un acte ou une lettre demandés sont un travail complet, même s'ils parlent d'une facture, d'un rappel ou d'une tâche (« la mise en demeure de payer la facture »).
_ECRIT = re.compile(r"^\W*(?:(?:moi|nous)\W+)?(?:(?:une?|le|la|les|des|mes|nos|ma|mon|notre|cet?|cette|ces|l[’'])\s*)?(?:(?:projet|mod[èe]le|brouillon|texte)s?\s+(?:de\s+(?:la\s+)?|d[’']))?"
                    r"(?:(?:nouvel(?:le)?s?|premi[èe]re?s?|courte?s?|deuxi[èe]me|seconde?)\s+)?(?:mises?\s+en\s+demeure|sommation|assignation|requ[êe]te|conclusions|m[ée]moire|plainte|saisine|protocole|transaction|contrat|bail|baux|avenant|"
                    r"statuts|pacte|convention|accord|cession|promesse|proc[èe]s[- ]verbal|r[ée]siliation|cong[ée]|consultation|note|synth[èe]se|chronologie|"
                    r"(?:lettre|courrier)s?(?!\s+(?:[ée]lectronique|de\s+(?:relance|rappel|transmission)|d[’']envoi)))\b", re.I)
MESSAGES = {
    'debut': 'Je prépare ce travail à partir des pièces du dossier : lecture, analyse, rédaction, puis contrôle point par point. Comptez quelques minutes ; '
             'le résultat arrivera ici. Pour une réponse immédiate, ajoutez « réponse rapide ».',
    'cadre': 'Ce que je retiens avant de commencer (corrigez et relancez si un point est faux) :',
    'calculs': 'Calculs faits par AxiorHub :',
    'a_verifier': 'À vérifier avant usage :',
    'echec': 'Ce travail n’a pas pu être terminé : l’IA locale n’a pas répondu. Relancez la demande, ou ajoutez « réponse rapide ».',
    'retiree': 'Une pièce utilisée a été retirée du dossier pendant ce travail : le résultat n’est pas affiché. Relancez la demande.',
    'word': 'Document Word à relire : %s',
    'word_echec': 'Le document Word n’a pas pu être créé.',
    'duree': 'Avec cette IA, comptez environ %d minutes.',
    'autre': 'Contrôlé point par point par une autre IA, et calculs refaits par AxiorHub.',
    'meme': 'Relu point par point par la même IA, et calculs refaits par AxiorHub.',
    'droit_panne': 'La recherche juridique n’a pas abouti : travail fondé sur les pièces seulement.',
    'droit_vide': 'Aucun texte ni décision trouvé dans les bases interrogées.',
    'droit_absent': 'Aucune base juridique n’est connectée ou autorisée pour ce travail.',
    'decisions_absentes': 'Jurisprudence non consultée : ni arrêts sur ce poste, ni source active et autorisée pour les analyses (page Sources juridiques).',
    'decisions_sans': 'Aucun arrêt publié au Bulletin ne répond à ces questions dans la copie de votre poste. Les arrêts inédits et ceux des cours d’appel n’y sont pas.',
    'decisions_vides': 'Aucune décision lue en entier pour ce dossier dans les sources interrogées : jurisprudence à rechercher.',
    'decisions_panne': 'La recherche de jurisprudence n’a pas abouti : elle reste à faire.',
    'sans_texte': 'Aucun texte de loi n’a été lu pour ce travail. Si une règle de droit y figure, elle vient de la mémoire de l’IA et peut être fausse : vérifiez-la avant tout usage.',
    'incomplet': 'Contrôle incomplet : %s.',
    'non_controle': 'Pas de contrôle point par point : %s.',
}
LIGNES_A_VERIFIER = 15
GENRES_DROIT = ('question', 'acte', 'regle')      # les autres travaux restent dans les pièces
PART_DROIT = .35                                  # part des caractères disponibles pour les textes de loi et décisions
PART_DROIT_LARGE = .6                              # … quand les pièces sont courtes et que rien d'autre n'est cherché ensuite
MOTIFS = {'texte_vide': 'aucun texte rendu', 'texte_coupe': 'texte coupé', 'liste_absente': 'liste des points attendus absente', 'controle_partiel': 'des points n’ont pas pu être vérifiés',
          'points_restants': 'des points restent à corriger', 'source_insuffisante': 'une source ne suffit pas à trancher', 'sans_texte': 'aucun texte de loi lu', 'anomalies': 'des éléments restent à vérifier',
          'elements_ecartes': 'trop de points pour tout contrôler', 'mode_rapide': 'mode Rapide', 'regard_absent': 'la seconde lecture n’a pas abouti',
          'contradictions': 'des contrôles se contredisent', 'controle_perime': 'le texte a changé depuis le contrôle', 'citations': 'des textes cités restent à vérifier', 'questions': 'des questions de droit restent sans réponse appuyée sur un texte lu',
          'relecture': 'une erreur trouvée à la relecture reste à corriger'}
# Codes d'une réflexion sans fin : une seconde tentative plus courte, puis une rédaction sans réflexion. Un texte coupé n'est jamais rendu.
SANS_FIN = ('generation_ia_incomplete', 'reponse_ia_vide', 'boucle_ia', 'generation_ia_delai_depasse')
CONSTATS = {'lettre_absente': 'La lettre demandée manque : seule la note a été écrite. Relancez, ou demandez la lettre seule.', 'secret': '« %s » ne figure que dans vos notes confidentielles : à retirer si le document part à un tiers.', 'note': 'Une note interne est restée dans le document : à retirer avant envoi.',
            'condition': 'Le client a posé une condition, absente du texte : « %s »', 'jour': '« %s » : cette date est un %s.', 'heures': '« %s » : entre ces heures, il y a %s.', 'duree': '« %s » : %s. À choisir selon la règle applicable.',
            'total': 'Total « %s » : la somme de la colonne est %s.', 'liste': 'Total « %s » : la somme de la liste est %s.', 'double': '« %s » a deux valeurs dans le texte : %s.',
            'citation': 'Passage cité introuvable dans les pièces : « %s »', 'report': 'Report à corriger : « %s » est un %s.',
            'ferme': 'Échéance le « %s » : %s. Vérifiez la règle de report.', 'delai': 'Délai à recompter : « %s ». Le calcul donne %s.',
            'minimum': 'Délai minimal : « %s ». Le calcul donne %s.', 'penalite': 'Pénalités « %s » : elles partent du lendemain de l’échéance, le %s (article L. 441-10 du code de commerce).',
            'abandon': 'Cette phrase abandonne des pénalités ou des indemnités, sans que votre client l’ait demandé : « %s ». Comparez l’échéance de chaque facture à la date du jugement.',
            'notre_delai': 'Cette phrase dit à l’autre partie jusqu’à quand notre client peut agir : « %s ». Retirez-la, sauf raison contraire.',
            'bareme': '« %s » : cette fourchette est celle du licenciement sans cause réelle et sérieuse (article L. 1235-3 du code du travail). L’indemnité de licenciement (article L. 1234-9) est une autre somme, à chiffrer à part.',
            'oubli': 'Somme due que le document ne demande pas : %s. Vérifiez si la convention collective ou le contrat donne plus.',
            'legale': 'Indemnité légale de licenciement à recompter : %s.',
            'forfait': 'Montant laissé en blanc : %s.',
            'effectif': '« %s » : le minimum est plus bas si l’employeur a moins de onze salariés (article L. 1235-3 du code du travail). Vérifiez l’effectif.',
            'confidence': '« %s » vient seulement de vos notes confidentielles : vérifiez que le client veut l’écrire.',
            'vote': '« %s » : le vote rejette cette résolution, mais le texte la dit décidée. À corriger avant signature.',
            'depot': 'Comptes non approuvés : le délai de dépôt n’a pas commencé. Phrase à revoir : « %s »',
            'confie': 'Cette phrase reprend une confidence : « %s »', 'mot': 'Mot étranger dans le texte : « %s ».'}
CITATIONS = {'corrigee': 'Phrase corrigée d’après le texte de %s, qui dit : « %s ».', 'contraire': '%s : le texte cité ne dit pas cela. Phrase : « %s ». Le texte : « %s ».',
             'approximative': '%s : la phrase oublie une condition du texte. Phrase : « %s ». Le texte : « %s ».', 'non_lue': '%s : texte cité mais non lu à la source. Vérifiez-le avant de l’employer.',
             'a_verifier': '%s : texte lu, mais la phrase « %s » n’a pas pu être comparée.'}
# 5.6.134 (J134-19) : deux lectures faites à part ne disent pas la même chose ; c'est là qu'il faut relire en premier
DIVERGENCES = {'corrige': 'Deux lectures différentes, texte corrigé : « %s » ; retenu : %s', 'projet': 'Deux lectures différentes, texte gardé : « %s » ; autre lecture : %s',
               'indecis': 'Deux lectures différentes, à trancher : « %s » ; autre lecture : %s'}


def demande(question):
    """La consigne appelle un travail complet : un document ou une étude à produire, ou une question à plusieurs branches."""
    q = ' '.join(str(question or '').split())
    if not q or _VITE.search(q):
        return False
    if _COMPLET.search(q):
        return True
    m = _VERBE.search(q)
    if _AILLEURS.search(q) and not (m and _ECRIT.search(q[m.end():])):
        return False
    if m and not re.search(r"\b(?:ne|n[’'])\s*$", q[:m.start()], re.I) and len(q) >= 25:
        return True
    return len(q) >= 140 and '?' in q


def actif(desk):
    return bool(desk.settings(ACTIF, True))


def depuis_l_agent(desk, args, route, matter, fil, message, question):
    """Texte d'attente si le travail est mis en file, sinon None (réponse habituelle)."""
    from .maintien135 import reponse_breve
    breve = reponse_breve(desk, fil, question)      # 5.6.135 : « je maintiens » se décide sous la réponse suspendue
    if breve:
        return breve
    from . import fils134
    from .moteur56118 import est_local
    from .rapide5680 import is_voice
    if not matter or args.get('key') or is_voice(args.get('purpose')) or not actif(desk) or not demande(question):
        return None
    if place(route) < 9000 or not fils134.fils(desk).execute('SELECT 1 FROM assistant_threads WHERE id=?', (fil,)).fetchone():
        return None
    if not _pieces_lues(desk, matter) and not args.get('attachment_ids') and not (args.get('page_context') or {}).get('selected_documents'):
        return None
    from . import externe135 as E, ia_travaux134 as T
    travail, annonce = T.config(desk, args.get('purpose') or 'assistant', route), ''      # Muse en arrière-plan si la carte et la règle le permettent
    p = M.plan(travail.get('model'), fenetre(travail), M.mode(desk))
    if not est_local(travail):      # 5.6.135 : IA externe : plafond fixé par l'avocat, coût annoncé, aucune confidence dans la demande ; sinon rien n'est lancé
        lancer, annonce = E.avant(desk, travail, question, min(place(travail), _caracteres(desk, matter)), p)
        if not lancer:
            return annonce or None
    garde = {k: args[k] for k in ('matter', 'attachment_id', 'attachment_ids', 'page_context', 'purpose', 'auteur', 'demandeur', 'masques', 'vue_ia') if k in args}
    force = str(args.get('mission_id') or args.get('forcages134') or '')      # l'IA que l'avocat a choisie pour cette question fait aussi le travail de fond
    desk.enqueue(TRAVAIL, {**garde, 'fil133': fil, 'message133': message, **({'forcages134': force} if force else {})})
    points = cadre(desk, matter, question) + T.ligne(desk, route, travail) + conseil_ia(desk, travail, question)
    return tr(MESSAGES['debut']) + ' ' + tr(MESSAGES['duree']) % T.minutes(travail, p['minutes']) + ('\n\n' + annonce if annonce else '') + ('\n\n' + tr(MESSAGES['cadre']) + '\n' + '\n'.join('- ' + x for x in points) if points else '')


_DESTINATAIRE = re.compile(r"\b(?:destin[ée]e?s?|adress[ée]e?s?|envoyer|adresser|[ée]crire|transmettre)\s+((?:à|au|aux)\s+[^.,;:?!\n]{2,60})", re.I)


def parties(desk, matter):
    """(client et sa qualité, procédure) tels que le dossier les connaît ; '' si rien n'est enregistré, jamais deviné."""
    client = procedure = ''
    try:
        from .personnes5689 import projection
        client = ' ; '.join(p['nom'] + (' (%s)' % ', '.join(p['roles']) if p['roles'] else '') for p in projection(desk, matter) if p['client'])
        if not client:
            from .common import load_matters
            client = next((str(m.get('client_name') or '') for m in load_matters(desk.c) if str(m['id']) == str(matter)), '')
    except Exception:   # noqa: BLE001 — le cadre aide, il n'empêche pas le travail
        pass
    try:
        from .fiche_condensee56127 import _procedure
        procedure = ' ; '.join(x['texte'] for x in _procedure(desk, matter))
    except Exception:   # noqa: BLE001
        pass
    return client[:240], procedure[:240]


def cadre(desk, matter, question):
    """5.6.133 (DOC-01) : client et qualité, procédure, destinataire, demande, pièces. Ce qui manque est dit."""
    from .navigation133 import type_document
    client, procedure = parties(desk, matter)
    inconnu, genre, vers = tr('à préciser'), type_document(question), _DESTINATAIRE.search(question)
    demande_ = ' '.join(question.split())
    from .travaux135 import reconnaitre
    travail = reconnaitre(question)
    return [tr('Client et qualité : %s') % (client or inconnu), tr('Procédure : %s') % (procedure or inconnu), tr('Destinataire : %s') % (vers.group(1).strip() if vers else inconnu),
            tr('Demande : %s') % ((genre[0] + ' — ' if genre else '') + demande_[:200] + ('…' if len(demande_) > 200 else '')),
            tr('Pièces : les plus utiles des pièces lues (%d) ; leur liste sera jointe au résultat.') % _pieces_lues(desk, matter)] + ([tr('Méthode du cabinet suivie : %s.') % tr(travail['titre'])] if travail else [])


def conseil_ia(desk, route, question):
    """HV-3 : une autre IA installée ici réussit nettement mieux ce travail dans nos mesures ; proposé, jamais imposé."""
    try:
        from .ia_locale56108 import modeles_installes
        from .mesures133 import conseil, mesure
        if not mesure(route.get('model')):
            return []
        r = conseil(route.get('model'), [m['nom'] for m in modeles_installes(route['url']) if m['local'] and not m['embedding']], question)
    except Exception:   # noqa: BLE001 — un conseil manquant n'arrête pas le travail
        return []
    return [tr('IA : %s fait mieux que %s pour ce type de travail dans nos mesures ; elle se choisit dans Paramètres › IA.') % (r[0], route['model'])] if r else []


def _caracteres(desk, matter):
    from .index import DocumentIndex
    index = DocumentIndex(desk.c['state_dir'], desk.c.get('rag'), desk.c.get('ollama'))
    return int(index.db.execute('SELECT COALESCE(SUM(LENGTH(text)),0) FROM docs WHERE matter=?', (matter,)).fetchone()[0])


def _pieces_lues(desk, matter):
    from .index import DocumentIndex
    try:
        index = DocumentIndex(desk.c['state_dir'], desk.c.get('rag'), desk.c.get('ollama'))
        return int(index.db.execute("SELECT COUNT(*) FROM docs WHERE matter=? AND text<>''", (matter,)).fetchone()[0])
    except Exception:   # noqa: BLE001 — index absent : réponse habituelle
        return 0


def fenetre(cfg, limite=None):
    """Jetons de contexte : ceux du moteur local quand il les a dits, sinon le réglage."""
    from .profil5634 import context_window
    dite = limite or (cfg.get('essai') or {}).get('contexte') if str(cfg.get('provider_type') or cfg.get('type') or 'ollama') != 'ollama' else None
    if isinstance(dite, int) and dite > 0:
        return dite
    try:
        return int(context_window({'context_mode': cfg.get('context_mode', 'fixe'), 'num_ctx': cfg.get('num_ctx', 32768)}, limite) or 32768)
    except (TypeError, ValueError):
        return 32768


def place(cfg, plan=None, limite=None):
    """Caractères disponibles pour les pièces : fenêtre du modèle, moins la réponse, la réflexion, l'analyse, les listes et les consignes."""
    from .moteur56118 import est_local
    if not est_local(cfg):
        from .externe135 import place as admise
        return admise(cfg, _place(cfg, plan, limite))
    return _place(cfg, plan, limite)


def _place(cfg, plan, limite):
    n = fenetre(cfg, limite)
    if plan and plan['methode'] != 'etapes':      # pas de notes ni de premier jet à redonner ; la liste des points et le projet comptent au contrôle
        return min(90_000, (n - 256 - JETONS_REPONSE - max(plan['reserve'], JETONS_REPONSE)) * 3 - 9_000)
    return min(90_000, (n - 256 - JETONS_REPONSE) * 3 - (36_000 if n >= 24_576 else 26_000))      # notes, listes, premier jet et phrases oubliées


def pieces(sources, texte_entier, budget):
    """[{'id','titre','texte'}] dans l'ordre de pertinence. Une pièce trop longue garde ses extraits ; rien n'est coupé sans le dire."""
    out, reste = [], budget
    for s in sources:
        extrait = str(s.get('excerpt') or '').strip()
        if not extrait and not s.get('path'):
            continue
        entier = str(texte_entier(s) or '').strip() if s.get('kind') == 'document' and s.get('path') else ''
        titre = str(s.get('title') or s.get('subject') or s.get('path') or s.get('reference') or s.get('kind') or 'Source').rsplit('/', 1)[-1]
        if entier and len(entier) <= max(reste - 2500 * (len(sources) - len(out) - 1), reste // 2):
            texte = entier
        else:
            texte = extrait[:max(0, reste)]
            titre += ' (extraits)' if entier or s.get('partial') else ''
        if len(texte) < 20:
            continue
        reste -= len(texte)
        out.append({'id': 'P%d' % (len(out) + 1), 'titre': titre[:160], 'texte': texte, 'source': s['id']})
        if reste < 500:
            break
    return out


def numeroter(lues, sources, numeros):
    """Les numéros de l'inventaire du dossier, quand il y en a un : « P3 » désigne la même pièce dans l'analyse, dans l'acte et à l'écran."""
    if not numeros:
        return lues
    chemins, libre = {s['id']: s.get('path') for s in sources}, max(numeros.values())
    for p in lues:
        n = numeros.get(chemins.get(p['source']))
        if n is None:
            libre += 1
        p['id'] = 'P%d' % (n or libre)
    return lues


def non_lues(desk, index, matter, sources, lues):
    """5.6.134 (J134-21) : les pièces du dossier que l'IA n'a pas reçues, nommées ; rien si le travail ne portait pas sur des pièces."""
    prises = {p['source'] for p in lues}
    chemins = {s['path'] for s in sources if s['id'] in prises and s.get('path')}
    if index is None or not chemins:
        return []
    from .passerelle134 import produit_par_axiorhub
    from .recherche5695 import dossiers_masques, pieces_ecartees
    if matter['id'] in dossiers_masques(desk):
        return []
    ecartees = pieces_ecartees(desk, matter['id'])
    reste = [p.rsplit('/', 1)[-1] for (p,) in index.db.execute("SELECT path FROM docs WHERE matter=? AND text<>'' ORDER BY path", (matter['id'],))
             if p not in chemins and p not in ecartees and not produit_par_axiorhub(p)]
    return [tr('Pièces du dossier non lues pour ce travail : %s.') % (' ; '.join(reste[:12]) + (' ; … (%d)' % len(reste) if len(reste) > 12 else ''))] if reste else []


def rediger(desk, modele, question, sources, index, matter, numeros=None, grille=False):
    """Appelé par ``workspace.chat`` à la place de la réponse en un seul appel ; même forme de résultat."""
    from . import travail133 as T

    def texte_entier(s):
        ligne = index.db.execute('SELECT text FROM docs WHERE matter=? AND path=?', (matter['id'], s['path'])).fetchone() if index is not None else None
        return ligne[0] if ligne else ''
    limite = getattr(modele, 'context_limit', None)
    limite = limite if isinstance(limite, int) else None
    plan = M.plan(modele.cfg.get('model'), fenetre(modele.cfg, limite), M.mode(desk))
    libre = place(modele.cfg, plan, limite)
    from . import duree135, ia_travaux134
    duree135.preciser('%s|%s|%s' % (TRAVAIL, modele.cfg.get('model'), M.mode(desk)), 60 * ia_travaux134.minutes(modele.cfg, plan['minutes']))
    duree135.etape('lecture')
    lues = pieces(sources, texte_entier, libre)
    if not lues:
        return None
    lues = numeroter(lues, sources, numeros)
    from . import externe135 as E
    separe, dossier = E.separer(desk, question, lues) if E.externe(modele.cfg) else None, lues      # 5.6.135 : à partir d'ici, ``lues`` est ce que l'IA a le droit de lire
    if separe:
        lues = separe['visibles']
        if not lues:
            raise Stop('externe135_rien')
    essais = [plan, M.prudent(plan), {**plan, 'reserve': 0}]

    def passer(ia, reglage, messages, schema):
        from . import pause5629
        pause5629.checkpoint(desk)
        with M.pendant(reglage, reflechir=not schema and plan['methode'] == 'reflexion'):
            try:
                return ia.complete(messages, temperature=0, max_tokens=JETONS_REPONSE, json_schema=schema)
            except Stop as ex:
                if str(ex).split(':')[0] not in E.MARQUEURS:
                    raise
                return ia.complete(messages, temperature=0, max_tokens=JETONS_REPONSE, json_schema=schema)

    def appeler(systeme, utilisateur, schema, ia=modele):
        messages = [{'role': 'system', 'content': systeme}, {'role': 'user', 'content': utilisateur}]
        if schema or plan['methode'] != 'reflexion':
            return passer(ia, plan, messages, schema)
        while True:
            try:
                return passer(ia, essais[0], messages, schema)
            except Stop as ex:
                if str(ex).split(':')[0] not in SANS_FIN or len(essais) == 1:
                    raise
                desk.audit('approfondi134_reflexion_relancee', {'motif': str(ex).split(':')[0], 'modele': modele.cfg.get('model')})
                essais.pop(0)
    def reflechir(systeme, utilisateur):
        """Second regard : une réponse coupée ou vide ne vaut rien ; le travail est rendu sans elle, et le statut le dit."""
        from . import pause5629
        pause5629.checkpoint(desk)
        try:
            with M.pendant({**plan, 'reserve': plan['regard'], 'temperature': plan['temperature_regard']}, reflechir=True):
                return modele.complete([{'role': 'system', 'content': systeme}, {'role': 'user', 'content': utilisateur}], temperature=0, max_tokens=JETONS_REPONSE)
        except Stop as ex:
            if str(ex).split(':')[0] not in SANS_FIN:
                raise
            desk.audit('second_regard134_absent', {'motif': str(ex).split(':')[0], 'modele': modele.cfg.get('model')})
            return ''
    second = controleur(desk, modele) if plan['controle'] else None
    client, procedure = parties(desk, matter['id'])       # de quel côté l'on écrit : le dossier le sait, les pièces ne le disent pas toujours
    connu = ''.join('\n%s : %s' % x for x in (('Client du cabinet', client), ('Procédure', procedure)) if x[1])
    from .mesures133 import genre
    droit, suite_droit, douteux = [], [], []
    from . import travaux135
    from . import relecture135
    from .fiabilite135 import _aujourdhui, appelle_du_droit
    travail = travaux135.preparer(desk, question, lues, matter, place_du_droit(libre, lues, not plan['controle']), rapide=not plan['controle'], modele=modele, appeler=appeler)      # 5.6.135 : fiche du travail, et ses textes lus dans tous les modes
    if plan['controle'] and appelle_du_droit(question):      # 5.6.135 (P0-03) : une révision de contrat aussi suppose des textes
        with M.pendant(plan, reflechir=False):
            droit, suite_droit, douteux = textes_de_loi(desk, modele, question, lues, matter, libre, travail['droit'])
    elif travail['droit']:
        droit, suite_droit, douteux = [*travail['droit']], [tr('Textes et décisions lus :') + ' ' + ' ; '.join('%s = %s' % (d['id'], d['titre']) for d in travail['droit']) + '.'], [d['reference'] for d in travail['droit'] if not d['sur']]
    if travail['questions'] and appelle_du_droit(question):      # 5.6.135 : les arrêts publiés copiés sur le poste, puis les sources juridiques du cabinet, dans tous les modes
        decisions, lignes_decisions = jurisprudence(desk, modele, question, travail['questions'], lues, matter, droit, libre, appeler)
        droit, suite_droit, douteux = droit + decisions, suite_droit + lignes_decisions, douteux + [d['reference'] or d['titre'] for d in decisions if not d['sur']]
    if droit or travail['trame']:
        pris = sum(len(d['texte']) + len(d['titre']) for d in droit) + len(travail['trame'])
        if pris and sum(len(p['texte']) for p in lues) + pris > libre:      # les textes de loi prennent leur place aux pièces les plus longues, rendues alors par extraits
            dossier = numeroter(pieces(sources, texte_entier, libre - pris), sources, numeros) or dossier
            lues = _visibles(dossier, separe, question) if separe else dossier
    r = T.rediger(appeler, question + ('\n\nDonnées du dossier :' + connu if connu else ''), lues + [{k: d[k] for k in ('id', 'titre', 'texte')} for d in droit], methode=plan['methode'], genre=genre(question), controle_ia=plan['controle'],
                  controler=(lambda s, u, f: appeler(s, u, f, second)) if second else None, reflechir=reflechir if plan['regard'] else None,
                  textes=droit, lire_textes=lambda refs: textes_cites(desk, modele, question, refs, lues, matter, len(droit)), contredire=genre(question) in ('question', 'acte'), grille=grille, fiche=travail, separe=separe,
                  opposer=lambda critiques: relecture135.articles(desk.c, question, critiques, _aujourdhui()))
    if not r['texte']:
        return None
    r['sans_texte'] = sans_texte(r, droit, question)
    if douteux or r['sans_texte']:      # texte coupé, version non datée, ou aucun texte lu : le travail n'est pas dit « contrôlé »
        from .controles134 import statut
        r['sources_non_verifiees'] = douteux
        r['statut'] = statut(r)
    from .recherche5695 import pieces_ecartees      # IDX-06 : une pièce retirée pendant le travail ne revient pas par la réponse
    if {s.get('path') for s in sources if s['id'] in {p['source'] for p in dossier}} & pieces_ecartees(desk, matter['id']):
        raise Stop('piece_retiree133')
    noms = {p['id']: p['titre'] for p in dossier}
    reserve = (separe['lignes'] + [tr(E.MESSAGES['condition']) % x for x in separe.get('a_voir') or ()]) if separe else []
    opposees, nuisibles = lignes_contradicteur(r)
    if genre(question) != 'acte':      # une note interne peut dire nos faiblesses : seul un écrit qui part est relu ainsi
        nuisibles = []
    if genre(question) == 'acte':
        from .citations134 import sans_numeros_internes
        r['texte'] = sans_numeros_internes(r['texte'])
    return {'contradicteur134': opposees, 'grille134': r.get('grille') or [], 'answer': r['texte'], 'source_ids': [p['source'] for p in dossier] + [d['id'] for d in droit], 'limits': avis_sans_texte(r) + relecture135.lignes(r.get('relecture'), tr) + questions_ouvertes(r, droit) + reserve + travaux135.ligne_manque(travail, tr) + nuisibles + points_a_verifier(r) + suite_droit + [tr('Pièces lues :') + ' ' + ' ; '.join('%s = %s' % x for x in noms.items()) + '.'] + non_lues(desk, index, matter, sources, dossier),
            'controle135': {'classees': [{k: p.get(k) for k in ('titre', 'texte', 'ouverte', 'reservee')} for p in r.get('classees') or ()] if any(p.get('reservee') or p.get('ouverte') for p in r.get('classees') or ()) else [], 'textes': droit, 'verdicts': r.get('citations') or [], 'constats': r.get('constats') or [], 'pieces': [{k: p[k] for k in ('titre', 'texte')} for p in lues], 'alje': r.get('alje') or [], 'francais': travail['mentions']},
            'proposed_actions': [], 'droit134': [{'id': d['id'], 'kind': 'droit', 'title': d['titre'], 'reference': d['reference'], 'excerpt': d['texte'], 'url': d['url']} for d in droit],
            'calculs133': r['calculs'], 'statut134': phrase_statut(r['statut'], rapide=not plan['controle'])}


def _visibles(dossier, separe, consigne=''):
    """Pièces raccourcies pour faire place aux textes de loi : le tri déjà fait vaut toujours, phrase par phrase."""
    from .cloison135 import partager
    numeros = {p['source']: p['id'] for p in dossier}      # une pièce écartée faute de place ne revient pas par ses phrases ouvertes
    return partager(dossier, consigne)[1] + [{**p, 'id': numeros[p['source']]} for p in separe['visibles'] if p.get('ouverte') and p['source'] in numeros]


def place_du_droit(libre, lues, rapide):
    """Caractères pour les textes de loi. Des pièces courtes laissent leur place aux textes, sans jamais descendre sous la part habituelle ; en mode complet, le reste sert aux décisions."""
    part = libre * PART_DROIT
    return max(part, min(libre * PART_DROIT_LARGE, libre - sum(len(p['texte']) for p in lues))) if rapide else part


def textes_de_loi(desk, modele, question, lues, matter, libre, fixes=()):
    """5.6.134 (J134-08) : (textes et décisions lus par le programme, lignes pour l'avocat, références non vérifiées). Jamais un texte coupé pour tenir : il est laissé de côté et dit.
    Recherche non permise ou en panne : le travail continue sur les pièces, et la ligne le dit. ``fixes`` : textes de la fiche de travail, déjà lus ; ils passent d'abord."""
    from .recherche134 import preparer
    try:
        r = preparer(desk, modele, question, [{k: p[k] for k in ('id', 'titre', 'texte')} for p in lues], matter)
    except Stop as ex:
        from .references56108 import controle
        if controle(ex):
            raise
        r = None
    except Exception as ex:   # noqa: BLE001 — la recherche aide ; elle n'arrête pas le travail
        desk.audit('recherche134_echec', {'motif': type(ex).__name__})
        r = None
    if r is None:
        return list(fixes), [tr(MESSAGES['droit_panne'])], []
    reste, gardes, trop, trace = int(libre * PART_DROIT) - sum(len(d['texte']) for d in fixes), [], [], r['trace']
    for s in r['sources']:
        if len(s['texte']) > reste:
            trop.append(s['reference'] or s['titre'])
            continue
        reste -= len(s['texte'])
        gardes.append({'id': 'D%d' % (len(gardes) + 1), 'titre': '%s%s' % (s['titre'] or s['reference'], ' (' + s['version'] + ')' if s['version'] else ''), 'texte': s['texte'],
                       'reference': s['reference'], 'url': s['url'], 'sur': bool(s['lu_en_entier'] and (s['version_verifiee'] or s['sorte'] != 'article')), 'message': s['message']})
    from .compagnons134 import completer
    if fixes:
        from .travaux135 import reunir
        gardes = reunir(fixes, gardes)
    gardes = completer(gardes, lambda refs, deja: textes_cites(desk, modele, question, refs, lues, matter, deja), reste)
    lignes = [tr('%s : %s') % (d['reference'] or d['titre'], d['message'] or tr('version non datée par la source, à vérifier.')) for d in gardes if not d['sur']]
    if gardes:
        lignes.append(tr('Textes et décisions lus :') + ' ' + ' ; '.join('%s = %s' % (d['id'], d['titre']) for d in gardes) + '.')
        if not trace['contraire'].get('trouvee'):
            lignes.append(tr(trace['contraire']['message']))
    else:
        lignes.append(tr(MESSAGES['droit_vide' if trace['permise'] else 'droit_absent']))
    lignes += [tr('Non trouvé dans les bases interrogées : %s.') % x for x in [str(n.get('reference') if isinstance(n, dict) else n) for n in trace['non_trouvees']][:4]]
    lignes += [tr('Trop long pour être lu ici : %s.') % x for x in trop[:3]]
    return gardes, lignes, [d['reference'] or d['titre'] for d in gardes if not d['sur']]


DECISIONS_QUESTIONS, DECISIONS_LUES, PART_DECISIONS, APPELS_DECISIONS, SECONDES_DECISIONS = 3, 4, .15, 12, 45.0


def arrets_du_poste(desk, question, questions, lues, droit, place, appeler):
    """Arrêts publiés, cherchés et lus sur le poste (``juris135``) ; l'IA choisit ceux qui tranchent. Une panne n'arrête pas le travail."""
    from . import droit135, juris135, travail133 as T
    from .arret5643 import STOP_CODES
    from .fiabilite135 import _aujourdhui
    refs = [(m[2], m[1]) for m in (re.match(r"article (\S+?),? (?:du |de la |de l['’])?(.+)", str(d.get('reference') or ''), re.I) for d in droit) if m]
    try:
        retenus = juris135.pour_le_dossier(desk.c, T._cadre(question, lues), questions, refs, appeler, T.SYSTEME, _aujourdhui(), droit135.Sens(desk.c, 8))
    except Exception as ex:   # noqa: BLE001 — la jurisprudence aide ; une pause ou un arrêt demandé, eux, remontent
        if isinstance(ex, Stop) and str(ex).split(':')[0] in STOP_CODES:
            raise
        desk.audit('jurisprudence135_echec', {'motif': str(ex).split(':')[0][:60] if isinstance(ex, Stop) else type(ex).__name__})
        return []
    part = place // max(1, len(retenus))
    return [s for s in (juris135.en_source(d, part) for d in retenus) if s]


def jurisprudence(desk, modele, question, questions, lues, matter, droit, libre, appeler=None):
    """5.6.135 : ([décision lue], lignes pour l'avocat). Les arrêts publiés copiés sur le poste d'abord (``arrets_du_poste``), sans rien envoyer.
    Puis les premières questions de droit du dossier, dites sans aucun fait, vont aux sources juridiques que le cabinet a autorisées ; les noms
    des pièces sont encore retirés avant l'envoi. Des décisions déjà lues par la recherche complète suffisent. Sans source active : une ligne le dit, et rien ne part."""
    from .recherche134 import Budget, preparer
    from .references56108 import controle
    if any('article' not in str(d.get('reference') or '').lower() and re.search(r'pourvoi|n° ?\d{2}|cass|cour |conseil d', str(d.get('reference') or d.get('titre') or ''), re.I) for d in droit):
        return [], []
    from .juris135 import cherchable
    place = int(libre * PART_DECISIONS)
    out = [{**d, 'id': 'D%d' % (len(droit) + n)} for n, d in enumerate(arrets_du_poste(desk, question, questions, lues, droit, place, appeler), 1)]
    place -= sum(len(d['texte']) for d in out)
    formulaire = {'questions': [q['question'] for q in questions if q['question']][:DECISIONS_QUESTIONS], 'textes': [], 'decisions': [], 'juridictions': [], 'these': '', 'these_contraire': '', 'origine': 'questions135'}
    try:
        r = preparer(desk, modele, question, [{k: p[k] for k in ('id', 'titre', 'texte')} for p in lues], matter, formulaire=formulaire, budget=Budget(APPELS_DECISIONS, SECONDES_DECISIONS))
    except Stop as ex:
        if controle(ex):
            raise
        r = None
    except Exception as ex:   # noqa: BLE001 — la jurisprudence aide ; une source en panne n'arrête pas le travail
        desk.audit('jurisprudence135_echec', {'motif': type(ex).__name__})
        r = None
    muette = r is not None and bool(r['trace'].get('motif') or not r['trace'].get('requetes'))
    connus = {m for d in out for m in _POURVOI.findall(d['reference'])}
    for s in () if r is None or muette else r['sources']:
        if connus & set(_POURVOI.findall('%s %s' % (s['reference'], s['titre']))):      # le même arrêt, déjà lu sur le poste
            continue
        if s['sorte'] == 'decision' and s['lu_en_entier'] and len(s['texte']) <= place and len(out) < DECISIONS_LUES:
            place -= len(s['texte'])
            out.append({'id': 'D%d' % (len(droit) + len(out) + 1), 'titre': s['titre'] or s['reference'], 'texte': s['texte'], 'reference': s['reference'], 'url': s['url'], 'sur': True, 'message': s['message']})
    if not out:
        return [], [tr(MESSAGES['decisions_panne' if r is None else 'decisions_vides' if not muette else 'decisions_sans' if cherchable(desk.c) else 'decisions_absentes'])]
    lignes = [tr('Jurisprudence lue :') + ' ' + ' ; '.join('%s = %s' % (d['id'], d['titre']) for d in out) + '.']
    textes = articles_des_decisions(desk, question, lues, out, droit, place)      # le juge nomme les textes qu'il applique : ceux que personne n'a lus sont ouverts
    if textes:
        lignes.append(tr('Articles appliqués par ces décisions, lus aussi :') + ' ' + ' ; '.join('%s = %s' % (d['id'], d['titre']) for d in textes) + '.')
    return out + textes, lignes


CITES_FOIS, CITES_LUS = 2, 4
_POURVOI = re.compile(r'\b\d{2}-\d{2}\.?\d{3}\b')
_ACCESSOIRES = re.compile(r'(?i)^(?:code de procédure civile:(?:4|5|12|16|45[0-9]|62[0-9]|70[0-9]|9[78]\d|10\d\d)|code de justice administrative:|code de l.organisation judiciaire:|code de procédure pénale:5[69]\d)')


def articles_des_decisions(desk, question, lues, decisions, droit, place):
    """Les articles que les décisions lues citent plusieurs fois et que personne n'a lus, pris dans la copie officielle du poste (un ancien numéro n'y est plus : il est laissé)."""
    from collections import Counter

    from . import travaux135
    from .references56108 import extraire
    vus = Counter()
    for d in decisions:
        vus.update((r['code'], r['numero']) for r in extraire(d['texte']) if r['type'] == 'article' and r['code'] and not _ACCESSOIRES.match('%s:%s' % (r['code'], r['numero'])))
    refs = [x for x, n in vus.most_common() if n >= CITES_FOIS][:CITES_LUS * 2]
    if not refs or place <= 0:
        return []
    connus = travaux135.reunir(droit, ())
    trouves = travaux135.reunir(droit, travaux135.lire(desk, refs, question, lues, place))[len(connus):][:CITES_LUS]
    return [{**d, 'id': 'D%d' % (len(droit) + len(decisions) + n)} for n, d in enumerate(trouves, 1)]


def textes_cites(desk, modele, question, refs, lues, matter, deja):
    """5.6.134 (J134-22) : les textes que le projet cite et que personne n'a lus. Seules partent les références (code et article, numéro de décision), aux mêmes conditions que la recherche."""
    from .recherche134 import DECISIONS_MAX, TEXTES_MAX, preparer
    from .references56108 import controle
    formulaire = {'questions': [], 'textes': [{'code': x['code'], 'article': x['numero'], 'date': 'contrat'} for x in refs if x['type'] == 'article' and x['code']][:TEXTES_MAX],
                  'decisions': [x['numero'] for x in refs if x['cle'].split(':')[0] in ('pourvoi', 'ce')][:DECISIONS_MAX], 'juridictions': [], 'these': '', 'these_contraire': '', 'origine': 'projet'}
    if not formulaire['textes'] and not formulaire['decisions']:
        return []
    try:
        trouves = preparer(desk, modele, question, [{k: p[k] for k in ('id', 'titre', 'texte')} for p in lues], matter, formulaire=formulaire)['sources']
    except Stop as ex:
        if controle(ex):
            raise
        return []
    except Exception as ex:   # noqa: BLE001 — la référence reste « non lue », et l'avocat le sait
        desk.audit('citations134_echec', {'motif': type(ex).__name__})
        return []
    return [{'id': 'D%d' % (deja + n), 'titre': '%s%s' % (s['titre'] or s['reference'], ' (' + s['version'] + ')' if s['version'] else ''), 'texte': s['texte'], 'reference': s['reference'], 'url': s['url'],
             'sur': bool(s['lu_en_entier'] and (s['version_verifiee'] or s['sorte'] != 'article')), 'message': s['message']} for n, s in enumerate(trouves, 1)]


def controleur(desk, modele):
    """5.6.134 (J134-05) : IA de contrôle distincte, seulement si l'avocat l'a demandée, si elle est locale et si c'est vraiment un autre modèle ; None sinon."""
    from .model import Model, routed_config
    from .moteur56118 import est_local
    if not desk.settings(M.SECOND, False):
        return None
    try:
        cfg = routed_config(desk.c, 'control')
        if not est_local(cfg) or meme_modele(cfg.get('model'), modele.cfg.get('model')):
            return None
        return Model(cfg)
    except Exception as ex:   # noqa: BLE001 — contrôle indisponible : la même IA se relit, et le statut le dit
        desk.audit('controleur134_indisponible', {'motif': type(ex).__name__})
        return None


def meme_modele(a, b):
    """Même modèle sous deux noms : éditeur, format, compression et étiquette ne font pas une autre IA."""
    def coeur(n):
        n = re.sub(r'\A.*/', '', str(n or '').lower())
        n = re.sub(r'(?:[-_.:](?:gguf|latest|instruct|it|ud|iq?\d\w*|q\d\w*|bf16|fp16|xl|[kmsl])(?=[-_.:]|\Z))+', '', n)
        return re.sub(r'[^a-z0-9]', '', n)
    return coeur(a) == coeur(b)


def phrase_statut(s, rapide=False):
    motifs = ['mode_rapide'] if rapide else s['motifs']
    if s['code'] == 'controle':
        return tr(MESSAGES[s['qui']])
    return tr(MESSAGES[s['code']]) % ' ; '.join(tr(MOTIFS[m]) for m in motifs or ['liste_absente'])


# 5.6.134 (J134-20) : aucune correction n'en écrase une autre en silence
CONTRADICTIONS = {'corrections': 'Deux corrections se contredisent, texte gardé : « %s » ; proposées : %s', 'controle': 'Deux contrôles se contredisent sur « %s » : %s',
                  'retrait': 'Correction non posée, elle abîmait un point jugé juste : « %s » ; proposée : %s'}


def divergences(r):
    return [tr(DIVERGENCES['corrige' if x.get('corrige') else 'projet' if x['raison'] == 'projet' else 'indecis']) % (x['passage'][:140], x['autre'][:200]) for x in r.get('divergences') or ()]


def lignes_citations(r):
    ordre = ('contraire', 'approximative', 'non_lue', 'a_verifier')
    posees = {x['extrait'][:120]: x for x in reversed(r.get('citations_corrigees') or ())}      # un même passage de la loi, une seule ligne, même s'il a corrigé trois phrases
    repris = {k for k in posees if len(k) > 40}
    out = [tr(CITATIONS[x['etat']]) % ((x['reference'], x['phrase'][:140], x['extrait'][:160])[:CITATIONS[x['etat']].count('%s')])
           for x in sorted((x for x in r.get('citations') or () if x['etat'] in (ordre[:2] if x.get('piece') else ordre) and not (x['etat'] == 'approximative' and x['extrait'][:120] in repris)), key=lambda x: ordre.index(x['etat']))]
    return [tr(CITATIONS['corrigee']) % (x['reference'], x['extrait'][:200]) for x in reversed(posees.values())] + list(dict.fromkeys(out))


def lignes_contradicteur(r):
    """Pour l'avocat seul : ce que l'autre partie opposera, et les phrases de l'écrit qui l'aident."""
    x = r.get('contradicteur') or {}
    return ([tr('L’autre partie pourra dire : %s Appui : « %s ». Réponse possible : %s') % (o['objection'], o['appui'][:160], o['reponse'] or tr('à préparer')) for o in x.get('objections') or ()],
            [tr('Cette phrase peut aider l’autre partie : « %s ». %s') % (n['passage'][:160], n['raison']) for n in x.get('nuisibles') or ()])


def sans_texte(r, droit, question):
    """Une question ou un acte où aucun texte de loi ni décision n'a été lu, ni avant la rédaction ni pour comparer une citation."""
    from .fiabilite135 import appelle_du_droit, preuves      # 5.6.135 (P0-01 à 03) : un extrait, une version non datée ou une citation « à vérifier » ne prouvent rien
    return appelle_du_droit(question) and not preuves(droit) and not any(not x.get('piece') and x['etat'] == 'verifiee' for x in r.get('citations') or ())


def avis_sans_texte(r):
    return [tr(MESSAGES['sans_texte'])] if r.get('sans_texte') else []


def questions_ouvertes(r, droit):
    """Les questions de droit du dossier que le document laisse ouvertes, en tête des points à vérifier."""
    from .questions135 import lignes
    return lignes(r.get('questions'), {d['id']: d['reference'] or d['titre'] for d in droit}, tr)


def en_tete(texte, limites):
    """(texte de la discussion, limites) : l'avis passe avant la réponse. Jamais dans le document Word, qui peut partir à un tiers."""
    avis = tr(MESSAGES['sans_texte'])
    return ('%s\n\n%s' % (avis, texte), [x for x in limites if x != avis]) if avis in (limites or ()) else (texte, list(limites or ()))


_SOMME_ECRITE = re.compile(r'\d[\d \u00a0\u202f.]*(?:,\d{1,2})? ?(?:€|euros?\b)')


def points_a_verifier(r):
    from .verifs134 import origine_date, origine_montant
    out = lignes_citations(r) + divergences(r) + [tr(CONTRADICTIONS[x['sorte']]) % (x['passage'][:140], x['autre'][:200] or tr('à relire')) for x in r.get('contradictions') or ()]
    grave = {'lettre_absente', 'secret', 'note', 'confie', 'confidence', 'ferme', 'report', 'delai', 'minimum', 'condition', 'citation', 'vote', 'depot'}      # ce qui ferait perdre un droit ou trahirait le client passe avant le reste
    from .alje135 import tranche      # une règle établie dit que ces sommes ne sont pas dues : les avoir écartées n'est pas un abandon
    constats = sorted((x for x in r.get('constats') or () if not (x[0] == 'abandon' and tranche(r.get('alje') or (), r'penalit|indemnite forfaitaire'))), key=lambda x: x[0] not in grave)
    out += [tr(CONSTATS[s]) % (a, b)[:CONSTATS[s].count('%s')] for s, a, b in constats if s in grave]
    out += [tr('Calcul refait par AxiorHub : « %s » remplacé par « %s ».') % x for x in r.get('refaits') or ()]
    for sorte, valeur, juste in ((x + ('',))[:3] for x in map(tuple, r['a_verifier'])):
        origine = origine_date(r.get('texte') or '', valeur) if sorte == 'date' and not juste else ''
        if origine:
            out.append(tr('Date calculée : « %s » = %s. Vérifiez le point de départ et la durée.') % (valeur, origine))
            continue
        origine = origine_montant(valeur, _SOMME_ECRITE.findall(r.get('texte') or ''), r.get('texte') or '') if sorte == 'montant' and not juste else ''
        if origine:
            out.append(tr('Montant calculé : « %s » = %s. Vérifiez l’opération.') % (valeur, origine))
            continue
        out.append(tr('« %s » : le calcul donne %s.') % (valeur, juste) if juste else tr('%s « %s » : introuvable dans les pièces lues.') % (tr({'date': 'Date', 'montant': 'Montant', 'article': 'Article'}[sorte]), valeur))
    out += [tr(CONSTATS[s]) % (a, b)[:CONSTATS[s].count('%s')] for s, a, b in constats if s not in grave]
    for i, (etat, correction) in r['controle'].items():
        if etat in ('absent', 'incomplet', 'faux') and correction:
            out.append(correction)
        elif etat not in ('present', 'invalide'):      # signalé sans phrase proposée : le point attendu est montré, jamais passé sous silence
            out.append(r['exigences'][i - 1]['point'])
    reste = len(out) - LIGNES_A_VERIFIER
    return [x[:400] for x in out[:LIGNES_A_VERIFIER]] + ([tr('%d autre(s) point(s) à vérifier non affiché(s).') % reste] if reste > 0 else [])


def executer(desk, args):
    """Travail de fond : mêmes droits et mêmes masques que la question, résultat ajouté à la discussion."""
    from . import fils134, membres5650
    from .dav import DAV
    from .ia_travaux134 import config
    from .model import Model
    from .workspace import chat
    fil, message = str(args.get('fil133') or ''), int(args.get('message133') or 0)
    ligne = fils134.fils(desk).execute("SELECT content FROM assistant_messages WHERE id=? AND thread_id=? AND role='user'", (message, fil)).fetchone()
    if not ligne:                                          # discussion supprimée entre-temps
        return {'status': 'abstention', 'message': 'Discussion supprimée : travail abandonné.'}
    question, matter = ligne['content'], str(args.get('matter') or '')
    membres5650.set_viewer(args.get('masques') or ())
    membres5650.set_ai_denied(args.get('vue_ia') or ())
    from . import alje135, externe135 as E, maintien135
    dehors, maintenues = False, []
    try:
        cfg = {**E.sans_relais(config(desk, args.get('purpose') or 'assistant')), 'external_context': {'matter': matter}}      # 5.6.135 : local, il reste local ; externe, il ne change pas de service
        dehors, dite, gardees = E.externe(cfg), question, []
        if dehors:      # les réglages ont pu changer depuis la demande : même contrôle qu'au lancement
            lancer, dire = E.avant(desk, cfg, question, min(place(cfg), _caracteres(desk, matter)), M.plan(cfg.get('model'), fenetre(cfg), M.mode(desk)))
            if not lancer:
                dire = dire or tr(E.MESSAGES['sans_plafond_fin'])
                _dire(desk, fil, dire)
                return {'status': 'echec', 'motif': 'externe135_non_permis', 'message': dire}
            dite, gardees, _ = E.consigne(question)
        maintenues.append(alje135.MAINTENUES.set(maintien135.regles_maintenues(desk, args)))      # 5.6.135 : règles écartées par décision motivée de l'avocat, pour ce travail seulement
        with E.cadre(desk, cfg, 'travail133:%s:%s' % (fil, message), gardees):
            r = chat(desk, {**{k: args.get(k) for k in ('matter', 'attachment_id', 'attachment_ids', 'page_context', 'auteur') if args.get(k)}, 'key': '', 'question': dite,
                            'rapide': True, 'purpose': args.get('purpose') or 'assistant', 'fil113': fil, TRAVAIL: True}, DAV(desk.c['nextcloud']), Model(cfg), None, return_result=True)
    except Stop as ex:
        from .arret5643 import STOP_CODES
        code = str(ex).split(':')[0]
        if code not in STOP_CODES and code != 'preparation_suspendue':
            message = E.motif(code) if dehors and code != 'piece_retiree133' else tr(MESSAGES['retiree' if code == 'piece_retiree133' else 'echec'])
            _dire(desk, fil, message)
            desk.audit('approfondi133_echec', {'dossier': matter, 'motif': code})
            return {'status': 'echec', 'motif': code, 'message': message}
        raise
    finally:
        for jeton in maintenues:
            alje135.MAINTENUES.reset(jeton)
        membres5650.clear()
    texte, suite, verrou = str(r['answer']), [], r.get('verrou135') or {}
    if r.get('calculs133'):      # la preuve des dates et des montants : ce que le programme a calculé, pas l'IA
        suite.append(tr(MESSAGES['calculs']) + '\n' + '\n'.join('- ' + str(x)[:300] for x in r['calculs133'][:10]))
    affiche, limites = ('%s\n\n%s' % (verrou['tete'], texte), [x for x in r.get('limits') or () if x != tr(MESSAGES['sans_texte'])]) if verrou.get('tete') else en_tete(texte, r.get('limits'))
    if limites:
        suite.append(tr(MESSAGES['a_verifier']) + '\n' + '\n'.join('- ' + x for x in limites))
    if r.get('statut134'):
        suite.insert(0, r['statut134'])
    if r.get('travail133') and verrou.get('word', True) and inchange135(verrou, texte):      # 5.6.135 (ERR) : un écrit incomplet ne devient pas un document
        doc = _word(desk, {'id': message, 'dossier': matter}, question, texte, str(args.get('auteur') or args.get('demandeur') or ''))
        if doc:
            suite.insert(0, doc)
    maintien135.retenir(desk, args, fil, message, _dire(desk, fil, '\n\n'.join([affiche] + suite), r.get('sources') or []), question, texte, r, bool(r.get('travail133')) and inchange135(verrou, texte))
    desk.audit('approfondi133_rendu', {'dossier': matter, 'sources': len(r.get('sources') or []), 'complet': bool(r.get('travail133'))})
    return {'status': 'done', 'thread_id': fil, 'message': tr('Travail prêt dans la discussion.')}


def inchange135(verrou, texte):
    """5.6.135 (LOI-4) : le document part du texte contrôlé, à la virgule près ; un texte retouché après le contrôle n'en fait pas un."""
    from .fiabilite135 import valable
    return not verrou.get('empreinte') or valable(verrou, texte)


def _word(desk, row, question, texte, owner):
    from . import navigation133 as N, ordalie56113 as O
    genre = N.type_document(question)
    if not genre:
        return ''
    try:
        raw, _ = N.word(desk, N.cadrer(N.blocs_de_texte(texte)), genre[0])
        d = O.ranger_fichier(desk, {**row, 'dossier_local': ''}, '%s (projet).docx' % genre[0], raw, owner, sous_dossier=SOUS_DOSSIER, producteur='approfondi133')
        return tr(MESSAGES['word']) % d['chemin']
    except Exception as ex:   # noqa: BLE001 — le texte complet reste dans la discussion
        desk.audit('approfondi133_word_echec', {'motif': type(ex).__name__})
        return tr(MESSAGES['word_echec'])


def _dire(desk, fil, texte, sources=()):
    from .fils134 import dire
    return dire(desk, fil, texte, sources, patience=(12, 30))
