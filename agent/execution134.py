"""5.6.134 (lot AZ) : exécuter la conduite — relais vidé, étapes prêtes programmées, projets préparés et publiés.

Deux travaux du logiciel : ``conduite134`` (sans IA : il tourne aussi quand l'IA est en pause) et ``conduite134_ia`` (une rédaction, dossier par
dossier). Les droits sont contrôlés avant de lire et de nouveau avant de publier ; un travail arrêté, dépassé ou repris ailleurs ne publie rien.
Préparer n'est jamais décider : tout résultat attend l'avocat."""
from contextlib import closing
import json
import time
import uuid

from . import az134 as A, base134 as B, file134 as F, passerelle134 as P, producteurs134 as X
from .common import Stop

TRAVAIL, TRAVAIL_IA = 'conduite134', 'conduite134_ia'
DUREE = 240                               # secondes : au-delà, le passage suivant continue
ABSENTE = frozenset({'moteur_ollama_injoignable', 'modele_ollama_absent', 'fournisseur_ia_inactif', 'fournisseur_ia_injoignable', 'modele_fournisseur_absent',
                     'modele_ou_route_fournisseur_absent', 'modele_local_requis', 'modele_distant_refuse', 'fournisseur_externe_non_autorise', 'quota_fournisseur_depasse',
                     'credit_fournisseur_epuise', 'connexion_http_indisponible', 'traitement_deja_en_cours'})
DEFINITIFS = frozenset({'pieces_absentes134', 'producteur134_inconnu', 'conflit_a_examiner', 'dossier_decline_conflit', 'introuvable', 'acces_retire134'})
MESSAGES = {
    **X.MESSAGES,
    'travail134_interrompu': 'L’ordinateur s’est arrêté pendant la préparation. Elle reprend.',
    'travail134_perdu': 'Cette préparation a été arrêtée.',
    'erreur134': 'La préparation a échoué. Relancez-la, ou faites cette étape à la main.',
    'ia_absente134': 'L’IA n’est pas disponible. La préparation attend son retour.',
    'pause134': 'La préparation est en pause. Elle reprendra avec l’IA.',
    'acces_retire134': 'La personne qui a demandé cette préparation n’a plus accès au dossier.',
    'element_nouveau134': 'Un élément nouveau est arrivé : la préparation repart avec lui.',
    'arret134': 'Arrêtée par l’avocat.',
    'dossier_clos134': 'Le dossier est clos.',
    'reponse_ia_vide': 'L’IA n’a rien rendu. Relancez la préparation.',
    'introuvable': 'Ce dossier est introuvable.',
}


def expliquer(code):
    """Motif lisible ; un code inconnu donne une phrase honnête, jamais le code nu."""
    code = str(code or '').split(':')[0]
    if not code:
        return ''
    for m in (MESSAGES, A.MESSAGES, B.MESSAGES):
        if code in m:
            return m[code]
    from .arret5643 import STOP_CODES
    if code in STOP_CODES:
        return MESSAGES['pause134']
    if code in ABSENTE:
        return MESSAGES['ia_absente134']
    return MESSAGES['erreur134']


# ------------------------------------------------------------------------------------------------ programmer
def en_pause(desk):
    from .pause5629 import PAUSE_KEY
    return {str(x) for x in (desk.settings(PAUSE_KEY, {}) or {})}


def programmer_etape(b, dossier, e, demandeur=None, relancer=False):
    return F.programmer(b, dossier, e['id'], e['sortie'], A.cle_travail(dossier, e), {'tour': e['tour'], 'demandeur': list(demandeur) if demandeur else []}, ia=e['ia'], relancer=relancer)


def programmer_pretes(desk, b, dossier=''):
    """Dossiers en préparation automatique : les étapes dont les préalables sont remplis entrent en file. En observation : rien."""
    if not P.actif(desk):
        return 0
    n, pauses, locale = 0, en_pause(desk), X.ia_locale(desk)
    for r in b.tous("SELECT dossier,contenu FROM az134_plan WHERE cabinet=? AND mode='preparation' AND etat='actif'" + (' AND dossier=?' if dossier else ''),
                    *((b.cabinet, dossier) if dossier else (b.cabinet,))):
        if r['dossier'] in pauses:
            continue
        for e in A.a_programmer(json.loads(r['contenu'])):
            if e['nature'] == 'analyse' and not locale:      # IA externe : à la demande de l'avocat, jamais seule
                continue
            t = programmer_etape(b, r['dossier'], e)
            if t['etat'] == 'annule' and t['motif'] in ('dossier_clos134', 'plan134_suspendu'):     # dossier rouvert, plan repris : la préparation reprend
                t = programmer_etape(b, r['dossier'], e, relancer=True)
            n += int(t['nouveau'])
    return n


# ------------------------------------------------------------------------------------------------ préparer une étape
def _autorise(desk, travail):
    """Droits relus à chaque fois : la personne qui a demandé doit encore voir le dossier."""
    demandeur = travail['args'].get('demandeur') or []
    if demandeur:
        from .acces5697 import peut_lire_dossier
        if not peut_lire_dossier(desk, tuple(demandeur), travail['dossier']):
            raise Stop('acces_retire134')


def projets(b, dossier, plan):
    """Dernier projet de chaque étape : {étape: {'texte', 'nature', 'titre', 'valide', …}}."""
    ids = {e['projet']['id']: e for e in plan['etapes'] if e['projet']}
    out = {}
    for r in b.tous('SELECT * FROM az134_projet WHERE cabinet=? AND dossier=?', b.cabinet, dossier):
        e = ids.get(r['id'])
        if e:
            out[e['id']] = {**r, 'donnees': json.loads(r['donnees'] or '{}'), 'nature': e['nature'], 'valide': bool(e['valide'])}
    return out


def ecrire_projet(b, dossier, e, titre, texte, genere, donnees, auteur):
    """Nouvelle version, sauf si le texte est exactement celui de la dernière : jamais deux copies du même projet."""
    empreinte = A.sha(titre, texte)
    r = b.un('SELECT id,version,empreinte,auteur FROM az134_projet WHERE cabinet=? AND dossier=? AND etape=? ORDER BY version DESC LIMIT 1', b.cabinet, dossier, e['id'])
    if r and r['empreinte'] == empreinte:
        b.x('UPDATE az134_projet SET genere=?,donnees=? WHERE cabinet=? AND id=?', genere, json.dumps(donnees, ensure_ascii=False), b.cabinet, r['id'])
    else:
        r = {'id': uuid.uuid4().hex, 'version': int(r['version']) + 1 if r else 1, 'auteur': auteur}
        b.x('INSERT INTO az134_projet(cabinet,id,dossier,etape,version,titre,texte,genere,empreinte,donnees,auteur,cree) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)', b.cabinet, r['id'], dossier,
            e['id'], r['version'], titre, texte, genere, empreinte, json.dumps(donnees, ensure_ascii=False), auteur, F.maintenant())
    return {'id': r['id'], 'version': int(r['version']), 'empreinte': empreinte, 'titre': titre, 'auteur': r['auteur'], 'points': len(donnees.get('a_verifier') or []),
            'voies': bool(donnees.get('voies')), 'conflits': len(donnees.get('conflits') or [])}


def publier(b, travail, resultat):
    """Dans une seule transaction : le travail est encore à nous, l'étape l'attend encore, le projet devient « À décider ». Rend 'publie' ou 'depasse'."""
    dossier, ident = travail['dossier'], travail['etape']
    with b.transaction():
        b.verrou('plan|' + dossier)
        F.tenu(b, travail['id'], travail['jeton'])
        r = A.lire(b, dossier, True)
        e = next((x for x in r['plan']['etapes'] if x['id'] == ident), None) if r and r['etat'] == 'actif' else None
        if e is None or e['etat'] in A.CLOS or A.cle_travail(dossier, e) != travail['empreinte']:
            F.terminer(b, travail, 'depasse')
            return 'depasse'
        texte, genere, conflits = resultat['texte'], resultat['texte'], []
        ancien = projets(b, dossier, r['plan']).get(ident)
        if ancien and ancien['texte'] != ancien['genere']:                    # l'avocat avait corrigé : sa main reste
            texte, conflits = A.fusionner(ancien['genere'], ancien['texte'], genere)
        a_verifier = (['Vos corrections sont gardées. %d passage(s) ont aussi changé dans le nouveau projet : relisez-les.' % len(conflits)] if conflits else []) + resultat['a_verifier']
        donnees = {'a_verifier': a_verifier, 'sources': resultat['sources'], 'voies': resultat.get('voies') or False, 'conflits': conflits}
        projet = ecrire_projet(b, dossier, e, resultat['titre'], texte, genere, donnees, 'axiorhub')
        projet.update(echeance=resultat.get('echeance', ''), echeance_source=resultat.get('echeance_source', ''))

        def poser(x):
            A.deposer(x['plan'], ident, projet)
            for m in resultat['montants']:
                try:
                    A.noter_montant(x['plan'], m['sorte'], m['centimes'], m['le'], m['source'], m['reference'])
                except Stop:
                    pass                                                   # montant illisible : il reste dans la pièce, jamais dans le compte
        A.changer(b, dossier, '%s-%d' % (travail['id'], travail['essais']), 'axiorhub', 'preparer', poser, demande=projet['empreinte'])
        F.terminer(b, travail, projet['id'])
    return 'publie'


def _marquer_echec(b, travail, motif, detail, definitif=False):
    etat = F.echouer(b, travail, motif, detail, definitif)
    return 'attente' if etat == 'attente' else (etat or 'arrete')


def traiter(desk, ia=False, dossier='', bail=F.BAIL):
    """Prend un travail et le mène au bout. Rend None s'il n'y a rien à prendre, sinon l'issue. L'arrêt demandé par l'avocat remonte à la file."""
    from .arret5643 import STOP_CODES
    with B.base(desk) as b:
        travail, perdus = F.reserver(b, ia, bail, dossier, en_pause(desk))
        ligne = A.lire(b, travail['dossier']) if travail else None
        avant = projets(b, travail['dossier'], ligne['plan']) if ligne else {}
    for x in perdus:
        desk.audit('conduite134_echec', {'matter': x['dossier'], 'etape': x['etape'], 'motif': 'travail134_interrompu'})
    if not travail:
        return None
    mid, arret, resultat = travail['dossier'], None, None
    motif = detail = ''
    try:
        with F.Battement(B.ouvreur(desk), travail['id'], travail['jeton'], bail) as battement:
            _autorise(desk, travail)
            e = next((x for x in ligne['plan']['etapes'] if x['id'] == travail['etape']), None) if ligne else None
            if e is None or A.cle_travail(mid, e) != travail['empreinte']:
                resultat = {'titre': '', 'texte': '', 'a_verifier': [], 'sources': [], 'montants': []}      # dépassé : la publication le constatera
            else:
                resultat = X.produire(X.Contexte(desk, mid, ligne['plan'], e, avant, ligne['profil']))
            _autorise(desk, travail)
            if battement.perdu.is_set():
                raise Stop('travail134_perdu')
    except Stop as ex:
        motif, detail = str(ex).split(':')[0], str(ex.__cause__ or '')
        arret = ex if motif in STOP_CODES else None
    except Exception as ex:   # noqa: BLE001 — ce travail échoue seul ; la file continue
        motif, detail = 'erreur134', '%s : %s' % (type(ex).__name__, str(ex)[:200])
    if desk.db.in_transaction:
        desk.db.rollback()
    with B.base(desk) as b:
        if not motif:
            try:
                issue = publier(b, travail, resultat)
            except Stop as ex:
                if str(ex) != 'travail134_perdu':
                    if str(ex).startswith('base134_'):
                        raise
                    motif = str(ex).split(':')[0]
                issue = 'arrete'
            except Exception as ex:   # noqa: BLE001
                if B.panne(ex):
                    raise
                motif, detail = 'erreur134', '%s : %s' % (type(ex).__name__, str(ex)[:200])
        if motif == 'travail134_perdu':
            issue = 'arrete'
        elif arret is not None:
            issue = F.reporter(b, travail, 'pause134', 0) or 'arrete'
        elif motif in ABSENTE:
            issue = F.reporter(b, travail, 'ia_absente134') or 'arrete'
        elif motif:
            issue = _marquer_echec(b, travail, motif, detail, motif in DEFINITIFS)
    if motif and arret is None:
        desk.audit('conduite134_echec', {'matter': mid, 'etape': travail['etape'], 'motif': motif, 'detail': detail[:160], 'issue': issue})
    if arret is not None:
        raise arret
    return issue


# ------------------------------------------------------------------------------------------------ travaux du logiciel
def executer(desk, args=None):
    """Sans IA : événements, plans, étapes à préparer. Une base absente n'est pas une erreur : tout attend dans le relais."""
    compte, fin = {'evenements': 0, 'preparees': 0, 'echecs': 0}, time.monotonic() + DUREE
    P.installer(desk)
    try:
        with B.base(desk) as b:
            P.completer(desk, b)
            compte['evenements'] = P.avancer(desk, b)['pris']
            programmer_pretes(desk, b)
        while time.monotonic() < fin:
            issue = traiter(desk)
            if issue is None:
                with B.base(desk) as b:
                    if not programmer_pretes(desk, b) or not F.en_attente(b, False):
                        break
                continue
            compte['preparees' if issue == 'publie' else 'echecs'] += int(issue in ('publie', 'echec'))
        with B.base(desk) as b:
            programmer_pretes(desk, b)
            for mid in F.en_attente(b, True):
                _lancer_ia(desk, mid)
    except Stop as ex:
        code = str(ex).split(':')[0]
        if not code.startswith('base134_'):
            raise
        return {'status': 'attente', 'message': expliquer(code), **compte}
    return {'status': 'done', 'message': '%d événement(s) reçu(s), %d étape(s) préparée(s).' % (compte['evenements'], compte['preparees']), **compte}


def executer_ia(desk, args):
    """Une rédaction à la fois, pour ce dossier."""
    mid, faites = str((args or {}).get('matter') or ''), 0
    try:
        for _ in range(4):
            issue = traiter(desk, True, mid)
            if issue is None:
                break
            faites += int(issue == 'publie')
    except Stop as ex:
        code = str(ex).split(':')[0]
        if not code.startswith('base134_'):
            raise
        return {'status': 'attente', 'message': expliquer(code)}
    return {'status': 'done', 'message': '%d projet(s) à relire.' % faites}


def _lancer_ia(desk, mid, origine='automatic'):
    try:
        desk.enqueue(TRAVAIL_IA, {'matter': mid}, priority=35 if origine == 'automatic' else 10, origin=origine)
        return True
    except Stop:                          # pause, plage horaire, dossier suspendu : le travail reste dans la file de la conduite
        return False


def reveiller(desk, mid='', origine='user'):
    """Après un geste : la conduite repart tout de suite."""
    try:
        desk.enqueue(TRAVAIL, {}, priority=5 if origine == 'user' else 40, origin=origine)
    except Stop:
        return False
    if mid:
        try:
            with B.base(desk) as b:
                if mid in F.en_attente(b, True):
                    _lancer_ia(desk, mid, origine)
        except Stop:
            return False
    return True


_etat_tick = {}


def tick(desk, maintenant=None):
    """Chaque minute, par le premier travailleur : repart s'il y a quelque chose à faire. PostgreSQL absent : nouvel essai toutes les cinq minutes."""
    t = time.monotonic() if maintenant is None else maintenant
    e = _etat_tick.setdefault(str(desk.c['state_dir']), {'plein': -1e9, 'panne': -1e9})
    if t - e['panne'] < 300:
        return False
    if t - e['plein'] >= 900:
        P.installer(desk)
        e['plein'] = t
        return reveiller(desk, origine='automatic')
    a_faire = P.en_attente(desk) > 0
    try:
        with closing(B.ouvrir(desk)) as b:
            redactions = F.en_attente(b, True)
            a_faire = a_faire or bool(F.en_attente(b, False))
    except Stop:
        e['panne'] = t
        return False
    for mid in redactions:
        _lancer_ia(desk, mid)
    return reveiller(desk, origine='automatic') if a_faire else bool(redactions)
