"""5.6.134 (lot AZ) : écrans de la conduite — une ligne par dossier, le plan d'un dossier, la base de la conduite — et les gestes de l'avocat.

La file commune « À décider » (``file5651``) reste la seule : ``queue_items`` y ajoute les étapes qui attendent quelqu'un, une carte par dossier.
Chaque geste porte la révision affichée, l'empreinte du projet affiché et un numéro d'opération : un double clic ne compte qu'une fois, un écran
dépassé est refusé. Dossier inaccessible : la même réponse neutre qu'un dossier inexistant."""
from html import escape
import json
import uuid
from pathlib import Path
from urllib.parse import quote

from . import az134 as A, base134 as B, execution134 as X, file134 as F, migration134 as M, passerelle134 as P, rendu133
from .common import Stop, load_matters, matter_display

PAGE = '/conduite'
PREFIXE = 'm56134/conduite/'
ROLES = ('administrateur', 'avocat', 'assistant')
VALIDEURS = ('administrateur', 'avocat')
DECISIONS = ('valider', 'corriger', 'refuser', 'montant', 'montant-ajouter', 'mode', 'profil', 'revenir', 'remettre', 'terminer', 'word')      # avocat ou administrateur
PREPARATIONS = ('preparer', 'arreter', 'attendre', 'reporter', 'ecarter', 'ajouter', 'deplacer', 'confier', 'dater', 'vu', 'suspendre', 'reprendre')
REGLAGES = ('base-essayer', 'base-creer', 'base-passer', 'base-integree', 'base-continuer', 'base-reprendre', 'base-discussions', 'modes')                                       # administrateur
HONORAIRES = ('honoraires', 'cloture')
CONFLITS = ('plan134_depasse', 'apercu134_depasse', 'operation134_differente', 'etape134_etat', 'base134_migration', 'base134_travail_en_cours', 'base134_cible_pleine', 'fils134_pleine', 'fils134_reponse',
            'fils134_migration')
STATUTS = {**{c: '409 Conflict' for c in CONFLITS}, 'introuvable': '404 Not Found', 'route_inconnue': '404 Not Found', 'role_insuffisant': '403 Forbidden',
           'verification_humaine_requise': '403 Forbidden', 'droit_insuffisant': '403 Forbidden', 'origine_ou_csrf_refuse': '403 Forbidden',
           'base134_indisponible': '503 Service Unavailable', 'base134_a_regler': '503 Service Unavailable', 'fils134_indisponible': '503 Service Unavailable'}
TITRE = 'Conduite des dossiers'


def e(v, quote=True):   # noqa: A002
    return escape(str(v if v is not None else ''), quote=quote)


def _nom(v):
    """Texte venu du dossier : jamais traduit."""
    return '<span translate="no">%s</span>' % e(v)


def _jour(iso):
    from .pieces56117 import date_fr
    return date_fr(str(iso)[:10]) if iso else ''


def message(code):
    code = str(code or '').split(':')[0]
    propres = {'introuvable': 'Ce dossier est introuvable.', 'role_insuffisant': 'Cette action est réservée à un avocat ou à un administrateur.',
               'verification_humaine_requise': 'Seule une personne du cabinet peut prendre cette décision.', 'droit_insuffisant': 'Votre compte n’a pas ce droit.',
               'route_inconnue': 'Action inconnue.', 'origine_ou_csrf_refuse': 'Votre session a changé. Rechargez la page.',
               'producteur134_absent': 'Cette étape se fait à la main.', 'profil134_engage': 'Le type ne change plus une fois une décision prise.'}
    if code in propres:
        return propres[code]
    if code in A.MESSAGES or code in B.MESSAGES or code in X.MESSAGES:
        return X.expliquer(code)
    return 'Action impossible. Rechargez la page et recommencez.'


# ------------------------------------------------------------------------------------------------ lecture
def _voit_honoraires(desk, acteur):
    from .gestion5697 import droit
    if acteur[1] not in ROLES:
        return False
    try:
        droit(desk, acteur, 'voir_honoraires')               # lève un refus ; ne rend rien quand le droit est là
        return True
    except Stop:
        return False


def _sans_honoraires(plan):
    """Plan montré à qui n'a pas le droit de voir les honoraires : ces étapes n'existent pas pour lui."""
    caches = {x['id'] for x in plan['etapes'] if x['nature'] in HONORAIRES}
    return {**plan, 'etapes': [{**x, 'avant': [a for a in x['avant'] if a not in caches]} for x in plan['etapes'] if x['id'] not in caches]}


def lignes(desk, acteur, vite=True):
    """Une ligne par dossier visible, la plus pressée d'abord. Lève ``Stop('base134_…')`` si la base ne répond pas."""
    from .acces5697 import masques
    caches, honoraires = masques(desk, acteur), _voit_honoraires(desk, acteur)
    noms = {str(m['id']): matter_display(m) for m in load_matters(desk.c)}
    out = []
    with B.base(desk, vite) as b:
        travaux, signaux = F.tous_les_travaux(b), {}
        for s in b.tous("SELECT dossier,etapes,titre,gravite FROM az134_signal WHERE cabinet=? AND etat='ouvert'", b.cabinet):
            signaux.setdefault(s['dossier'], []).append({**s, 'etapes': json.loads(s['etapes'])})
        plans = b.tous('SELECT dossier,revision,profil,mode,etat,contenu FROM az134_plan WHERE cabinet=?', b.cabinet)
    for r in plans:
        mid = r['dossier']
        if mid not in noms or mid in caches:
            continue
        plan = json.loads(r['contenu'])
        plan = plan if honoraires else _sans_honoraires(plan)
        s = signaux.get(mid, [])
        x = A.ligne(plan, travaux.get(mid), A.alertes(s))
        if r['etat'] != 'actif':
            x.update(poids=1 if any(y['gravite'] == 'apres_cloture' for y in s) else 9, action='Lire le message reçu après la clôture' if s else '', qui='Avocat' if s else '')
        out.append({**x, 'dossier': mid, 'nom': noms[mid], 'revision': r['revision'], 'mode': r['mode'], 'profil': r['profil'], 'etat_plan': r['etat'], 'signaux': len(s)})
    out.sort(key=lambda x: (x['poids'], x['date_limite'] or '9999', x['nom'].lower()))
    return out


def vue(desk, acteur, mid):
    """Tout ce que montre la page d'un dossier."""
    with B.base(desk, True) as b:
        r = A.lire(b, mid)
        if not r:
            return None
        if not _voit_honoraires(desk, acteur):
            r['plan'] = _sans_honoraires(r['plan'])
        r['signaux'] = A.signaux(b, mid)
        r['travaux'] = F.du_dossier(b, mid)
        r['projets'] = X.projets(b, mid, r['plan'])
        r['retour'] = A.precedent(b, mid) is not None
    r['alertes'] = A.alertes(r['signaux'])
    r['ligne'] = A.ligne(r['plan'], r['travaux'], r['alertes'])
    return r


# ------------------------------------------------------------------------------------------------ gestes
def _apres_montant(b, mid, r, titre):
    """Le solde confirmé a changé : seules les étapes qui le reprennent sont à revoir."""
    natures = A.CONCERNE['montant']
    return A.perimer(r['plan'], {x['id'] for x in r['plan']['etapes'] if x['nature'] in natures}, titre)


def geste(desk, acteur, route, data):
    """Un geste sur le plan d'un dossier. Rend {'message', 'revision'} ; le travail éventuel part en arrière-plan."""
    from .closing56109 import dossier_visible, humain
    a = humain(acteur, route in DECISIONS)
    mid = dossier_visible(desk, a, data.get('id'))
    ident, op = str(data.get('etape') or ''), F.operation_libre(data.get('operation'))
    try:
        revision = int(data.get('revision'))
    except (TypeError, ValueError):
        raise Stop('plan134_depasse') from None
    apercu, qui = str(data.get('apercu') or ''), a[0]
    demande = {k: v for k, v in data.items() if k not in ('operation', 'revision')}
    lancer, relancer, phrase = False, None, 'Enregistré.'
    with B.base(desk) as b:
        with b.transaction():
            ligne = A.lire(b, mid)
            if not ligne:
                raise Stop('plan134_absent')
            if ident:
                cible = A.etape(ligne['plan'], ident)
                if cible['nature'] in HONORAIRES and not _voit_honoraires(desk, a):
                    raise Stop('etape134_inconnue')

            def poser(r):   # noqa: C901 — un geste par ligne
                plan = r['plan']
                if route == 'valider':
                    voie = str(data.get('voie') or '')
                    A.valider(plan, ident, apercu, qui, A.alertes(A.signaux(b, mid)), voie)
                elif route == 'corriger':
                    texte = str(data.get('texte') or '').replace('\r\n', '\n').strip()
                    if not texte:
                        raise Stop('texte134_vide')
                    x = A.etape(plan, ident)
                    ancien = X.projets(b, mid, plan).get(ident)
                    if not ancien:
                        raise Stop('etape134_etat')
                    neuf = X.ecrire_projet(b, mid, x, ancien['titre'], texte[:400_000], ancien['genere'], ancien['donnees'], qui)
                    A.corriger(plan, ident, apercu, {**x['projet'], **neuf})
                elif route == 'refuser':
                    A.refuser(plan, ident, apercu, data.get('motif'))
                elif route == 'preparer':
                    A.redemander(plan, ident, data.get('consigne'))
                elif route == 'arreter':
                    A.etape(plan, ident)['tenu'] = True
                elif route == 'attendre':
                    A.attendre(plan, ident, data.get('qui'), data.get('rappel'))
                elif route == 'reporter':
                    A.reporter(plan, ident, data.get('rappel'))
                elif route == 'ecarter':
                    A.ecarter(plan, ident, data.get('motif'))
                elif route == 'remettre':
                    A.remettre(plan, ident)
                elif route == 'terminer':
                    A.terminer(plan, ident, qui, data.get('motif'))
                elif route == 'ajouter':
                    A.ajouter(plan, data.get('titre'), str(data.get('apres') or ''), data.get('branche'), data.get('responsable'), data.get('echeance'))
                elif route == 'deplacer':
                    A.deplacer(plan, ident, str(data.get('apres') or ''))
                elif route == 'confier':
                    A.confier(plan, ident, data.get('responsable'))
                elif route == 'dater':
                    A.dater(plan, ident, data.get('echeance'))
                elif route in ('montant', 'montant-ajouter'):
                    avant = A.solde(plan)
                    if route == 'montant':
                        A.decider_montant(plan, str(data.get('montant') or ''), str(data.get('garder') or '') == '1')
                    else:
                        A.noter_montant(plan, str(data.get('sorte') or ''), A.montant(data.get('somme')), data.get('le'), data.get('source'), data.get('reference'), True)
                    apres = A.solde(plan)
                    if (avant['solde'], avant['connu']) != (apres['solde'], apres['connu']):
                        return _apres_montant(b, mid, r, 'Le solde a changé : %s.' % A.euros(apres['solde']))
                elif route == 'mode':
                    if data.get('mode') not in A.MODES:
                        raise Stop('mode134_inconnu')
                    r['mode'] = data['mode']
                elif route == 'suspendre':
                    r['etat'] = 'suspendu'
                elif route == 'reprendre':
                    r['etat'] = 'actif'
                elif route == 'profil':
                    if data.get('profil') not in A.PROFILS:
                        raise Stop('profil134_inconnu')
                    if any(x['valide'] or x['origine'] == 'avocat' for x in plan['etapes']):
                        raise Stop('profil134_engage')
                    r['profil'] = data['profil']
                    tour = 1 + max([x['tour'] for x in plan['etapes']] or [0])      # nouveau tour : sans lui, les étapes du nouveau type passaient pour déjà faites
                    r['plan'] = {**A.plan_type(data['profil']), 'compte': plan['compte'], 'vus': plan['vus']}
                    for x in r['plan']['etapes']:
                        x['tour'] = tour
                elif route == 'revenir':
                    avant_ = A.precedent(b, mid)
                    if avant_ is None:
                        raise Stop('plan134_sans_retour')
                    A.restaurer(plan, avant_)
                return []
            if route == 'vu':
                A.vu(b, mid, str(data.get('signal') or ''), qui)
                r = {'revision': ligne['revision'], 'deja': False, 'retour': []}
            else:
                r = A.changer(b, mid, op, qui, route, poser, revision, demande, motif=str(data.get('motif') or data.get('consigne') or ''))
            if not r['deja']:
                plan = A.lire(b, mid)['plan']
                for x in r['retour'] or []:
                    F.relancer_avec(b, mid, x, A.cle_travail(mid, A.etape(plan, x)), A.etape(plan, x)['tour'])
                if route in ('preparer', 'ecarter', 'terminer', 'attendre', 'arreter'):
                    F.annuler(b, mid, ident, 'element_nouveau134' if route == 'preparer' else 'arret134')
                elif route in ('suspendre', 'profil'):
                    F.annuler(b, mid, motif='plan134_suspendu' if route == 'suspendre' else 'arret134')
        if route == 'preparer' and not r['deja']:
            x = A.etape(A.lire(b, mid)['plan'], ident)
            X.programmer_etape(b, mid, x, demandeur=(a[0], a[1]), relancer=True)
            phrase, lancer = 'La préparation est lancée. Vous pouvez continuer à travailler.', True
            relancer = mid if x['ia'] else None
        if route in ('valider', 'corriger', 'mode', 'reprendre', 'profil', 'remettre', 'revenir', 'montant', 'montant-ajouter', 'ecarter', 'terminer'):
            X.programmer_pretes(desk, b, mid)
            lancer, relancer = True, mid
    if not r['deja']:
        desk.audit('conduite134_' + route.replace('-', '_'), {'matter': mid, 'etape': ident, 'par': qui, 'revision': r['revision']})
    if lancer:
        X.reveiller(desk, relancer or '')
    return {'message': phrase, 'revision': r['revision']}


def word(desk, acteur, data):
    """Le projet affiché, en Word, rangé dans le dossier. Seulement sur demande ; rien n'est envoyé."""
    from .closing56109 import dossier_visible, humain
    from .navigation133 import blocs_de_texte, cadrer, word as en_word
    from .ordalie56113 import ranger_fichier
    a = humain(acteur, True)
    mid, ident = dossier_visible(desk, a, data.get('id')), str(data.get('etape') or '')
    with B.base(desk) as b:
        r = A.lire(b, mid)
        if not r:
            raise Stop('plan134_absent')
        x = A.etape(r['plan'], ident)
        if x['nature'] in HONORAIRES and not _voit_honoraires(desk, a):
            raise Stop('etape134_inconnue')
        p = X.projets(b, mid, r['plan']).get(ident)
    if not p or p['empreinte'] != str(data.get('apercu') or ''):
        raise Stop('apercu134_depasse')
    octets = en_word(desk, cadrer(blocs_de_texte(p['texte'])), p['titre'])[0]
    range_ = ranger_fichier(desk, {'id': int(p['id'][:12], 16), 'dossier': mid, 'dossier_local': ''}, '%s v%d.docx' % (p['titre'], p['version']), octets, a[0],
                            sous_dossier='Projets AxiorHub', producteur='az134')
    desk.audit('conduite134_word', {'matter': mid, 'etape': ident, 'par': a[0], 'version': p['version']})
    return {'message': 'Le document Word est rangé dans le dossier, « Projets AxiorHub ». Rien n’est envoyé.', 'chemin': range_.get('chemin', '')}


def _discussions(fait):
    d = fait.get('discussions')
    if not d:
        return ''
    if d.get('code'):
        return ' Vos discussions avec l’IA restent dans la base intégrée. ' + message(d['code'])
    return ' Vos discussions avec l’IA ont suivi : %d discussion(s), %d message(s).' % (d['discussions'], d['messages'])


def _continuees(fait):
    d = fait.get('discussions')
    if not d or 'du' not in d:                              # PostgreSQL a répondu, ou n'avait jamais servi : copie complète, pas une reprise
        return _discussions(fait)
    return (' Vos discussions aussi, telles qu’elles étaient le %s. Celles écrites depuis restent dans PostgreSQL.' % _jour(d['du'])) if d['du'] else ' Vos discussions aussi.'


def reglage(desk, acteur, route, data):
    """Base de la conduite et modes par type : administrateur seul."""
    from .closing56109 import humain
    a = humain(acteur, True)
    if a[1] != 'administrateur':
        raise Stop('role_insuffisant')
    if route == 'modes':
        desk.setting(P.MODES, {p: ('preparation' if data.get('mode_' + p) == 'preparation' else 'observation') for p in A.PROFILS})
        desk.setting(P.ACTIF, str(data.get('actif') or '1') == '1')
        desk.audit('conduite134_modes', {'par': a[0], **P.modes(desk)})
        return {'message': 'Réglage enregistré. Il vaut pour les nouveaux dossiers.'}
    if route in ('base-essayer', 'base-creer', 'base-passer'):
        secret, ancien = Path(desk.c['state_dir']).joinpath(*B.SECRET), None
        actuel = B.choix(desk)
        actif = actuel['moteur'] == 'postgresql' and actuel.get('etat') == 'actif'
        if actif and any(str(data.get(k) or '').strip() != str(actuel.get(k) or '') for k in ('hote', 'port', 'base', 'utilisateur')):
            raise Stop('base134_deja')                       # même serveur seulement : nouveau mot de passe ou nouveau certificat
        if secret.is_file():
            ancien = secret.read_bytes()

        def remettre():
            """Un essai, réussi ou non, ne laisse rien derrière lui : le mot de passe d'avant revient."""
            if ancien is not None:
                from .vault567 import _private_write
                _private_write(secret, ancien)
            elif secret.is_file():
                secret.unlink()
        if route == 'base-creer':
            if actif:
                raise Stop('base134_deja')
            from .base134_creer import creer
            data = {**creer(desk, data), 'remplacer': data.get('remplacer')}
            desk.audit('conduite134_base_creee', {'base': data['base'], 'par': a[0]})
        du_serveur = str(data.get('installation') or '') == '1'
        r = B.decrit_par_installation(desk) if du_serveur else B.regler(desk, data)
        if not r:
            raise Stop('base134_reglage')
        try:
            essai = B.essayer(desk, r)
            if route == 'base-essayer':
                remettre()
                return {'message': 'La base répond (PostgreSQL %s, liaison %s). Rien n’a encore changé.' % (essai['version'].split(' ')[0], 'chiffrée' if essai['chiffree'] else 'locale')}
            if actif:
                B.noter_choix(desk, {**actuel, **r})
                B.oublier_panne(desk)
                desk.audit('conduite134_base', {'de': 'postgresql', 'vers': 'postgresql', 'reglage': 'connexion', 'par': a[0]})
                X.reveiller(desk)
                return {'message': 'La connexion à PostgreSQL est mise à jour. Aucune donnée n’a changé.'}
            fait = M.basculer(desk, {'moteur': 'postgresql', **r}, str(data.get('remplacer') or '') == '1', a[0])
        except Exception:
            remettre()
            raise
        X.reveiller(desk)
        return {'message': 'La conduite des dossiers utilise maintenant PostgreSQL. %d ligne(s) copiée(s) et comparée(s).' % fait['lignes'] + _discussions(fait)}
    if route == 'base-integree':
        fait = M.basculer(desk, {'moteur': 'sqlite'}, True, a[0])
        X.reveiller(desk)
        return {'message': 'La conduite des dossiers utilise maintenant la base intégrée. %d ligne(s) copiée(s) et comparée(s).' % fait['lignes'] + _discussions(fait)}
    if route == 'base-continuer':
        fait = M.continuer_integree(desk, a[0])
        X.reveiller(desk)
        return {'message': 'La conduite continue sur la base intégrée%s.' % (', à partir de la dernière copie de sauvegarde' if fait['perimee'] else '') + _continuees(fait)}
    if route == 'base-discussions':
        from .migration_fils134 import vers_postgresql
        fait = {'discussions': vers_postgresql(desk, str(data.get('remplacer') or '') == '1', a[0])}
        X.reveiller(desk)
        return {'message': _discussions(fait).strip()}
    n = M.reprendre_copie(desk, str(data.get('remplacer') or '') == '1', a[0])
    return {'message': '%d ligne(s) reprise(s) de la copie de sauvegarde et comparée(s).' % n}


# ------------------------------------------------------------------------------------------------ API
def allowed(role, method, api):
    route = str(api or '').split('?', 1)[0]
    route = route[len(PREFIXE):] if route.startswith(PREFIXE) else ''
    if method != 'POST':
        return False
    return (route in PREPARATIONS and role in ROLES) or (route in DECISIONS and role in VALIDEURS) or (route in REGLAGES and role == 'administrateur')


def _out(valeur, status='200 OK'):
    return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(valeur, ensure_ascii=False, default=str), 'headers': [('Cache-Control', 'private, no-store')]}


def api(env, desk, auth, prefix, name, args, method):
    from .web440 import check_post
    from .web567 import actor
    try:
        acteur = actor(env)
        route = str(name or '')[len(PREFIXE):].split('?', 1)[0]
        if route not in PREPARATIONS + DECISIONS + REGLAGES or method != 'POST':
            raise Stop('route_inconnue')
        if not allowed(acteur[1], method, PREFIXE + route):
            raise Stop('role_insuffisant')
        data = check_post(env, auth)
        if route in REGLAGES:
            return _out(reglage(desk, acteur, route, data))
        if route == 'word':
            return _out(word(desk, acteur, data))
        return _out(geste(desk, acteur, route, data), '202 Accepted' if route == 'preparer' else '200 OK')
    except Stop as ex:
        code = str(ex).split(':')[0]
        return _out({'error': code, 'message': message(code)}, STATUTS.get(code, '422 Unprocessable Entity'))


# ------------------------------------------------------------------------------------------------ file commune
def queue_items(desk, prefix='', actor='cabinet', role='administrateur'):
    """File « À décider » : une carte par dossier qui attend une personne. Base arrêtée : une seule carte, qui le dit."""
    try:
        attendent = [x for x in lignes(desk, (actor, role)) if x['poids'] <= 2]
    except Stop as ex:
        code = str(ex).split(':')[0]
        if not code.startswith('base134_') or code == 'base134_a_regler' or role != 'administrateur':
            return []                                        # premier réglage : dit sur Aujourd'hui (``a_regler_html``), ce n'est pas une décision de dossier
        return [{'class': 'conduite', 'object': 'conduite134:base', 'revision': A.sha(code)[:20], 'matter': '', 'when': '',
                 'title': 'La conduite des dossiers est arrêtée', 'consequence': message(code) + ' Le reste d’AxiorHub fonctionne.',
                 'href': '%s%s?vue=base' % (prefix, PAGE), 'choices': ('ouvrir', 'reporter'), 'priority': 'haute', 'priority_reason': ''}]
    out = []
    for x in attendent[:80]:
        cons = ' '.join(t for t in (X.expliquer(x['motif']) if x['motif'] in X.MESSAGES or '134' in x['motif'] else x['motif'],
                                    'Date limite : %s%s.' % (_jour(x['date_limite']), '' if x['echeance_sure'] or x['date_limite'] != x['echeance'] else ', à vérifier') if x['date_limite'] else '',
                                    'Rien n’est envoyé sans votre accord.') if t)
        out.append({'class': 'conduite', 'object': 'conduite134:' + x['dossier'], 'revision': A.sha(x['etape'], x['action'], x['revision'])[:20], 'matter': x['dossier'], 'matter_name': x['nom'],
                    'when': '', 'title': '%s : %s' % (x['action'], x['titre']) if x['titre'] else x['action'], 'consequence': cons,
                    'href': '%s%s?id=%s#e-%s' % (prefix, PAGE, quote(x['dossier']), quote(x['etape'])), 'choices': ('ouvrir', 'reporter'),
                    'priority': 'haute' if x['poids'] == 0 else 'normale', 'priority_reason': 'Date ou élément nouveau à vérifier' if x['poids'] == 0 else ''})
    return out


def a_regler_html(desk, prefix, role):
    """Aujourd'hui, installation neuve sans PostgreSQL : l'administrateur voit le choix qui reste à faire (un lien dans l'en-tête, la page tient sur un écran)."""
    c = B.choix(desk) if role == 'administrateur' else {}
    if c.get('moteur') != 'postgresql' or c.get('etat') != 'a_regler':
        return ''
    return '<a class="ax-btn ghost" href="%s%s?vue=base" title="%s">Choisir la base de la conduite des dossiers</a>' % (e(prefix), PAGE, e(message('base134_a_regler'), quote=True))


# ------------------------------------------------------------------------------------------------ rendu
def _form(route, bouton, champs, corps='', confirmer='', ghost=False, recharger=True):
    return '<form class="c134-form" data-c5671="%s%s"%s%s>%s%s<button class="ax-btn%s" type="submit">%s</button></form>' % (
        PREFIXE, route, ' data-reload' if recharger else '', ' data-confirm="%s"' % e(confirmer) if confirmer else '',
        ''.join('<input type="hidden" name="%s" value="%s">' % (e(k), e(v)) for k, v in champs.items()), corps, ' ghost' if ghost else '', e(bouton))


def _champ(nom, libelle, genre='text', valeur='', requis=True, autres=''):
    return '<label>%s <input type="%s" name="%s" value="%s"%s%s></label>' % (e(libelle), genre, nom, e(valeur), ' required' if requis else '', autres)


def _liste(nom, libelle, choix, actuel=''):
    return '<label>%s <select name="%s">%s</select></label>' % (e(libelle), nom, ''.join(
        '<option value="%s"%s>%s</option>' % (e(v), ' selected' if v == actuel else '', e(t)) for v, t in choix))


def _volet(titre, corps, ouvert=False):
    return '<details class="c134-volet"%s><summary>%s</summary>%s</details>' % (' open' if ouvert else '', e(titre), corps)


def _panne_html(prefix, role, code):
    boutons = ''
    if role == 'administrateur':
        boutons = '<a class="ax-btn" href="%s%s?vue=base">Régler la base</a>' % (e(prefix), PAGE)
        if code == 'base134_a_regler':            # poste neuf sans serveur : un clic suffit
            boutons = _form('base-continuer', 'Utiliser la base intégrée', {}) + '<a class="ax-btn ghost" href="%s%s?vue=base">Régler PostgreSQL</a>' % (e(prefix), PAGE)
        else:
            boutons = '<a class="ax-btn" href="">Réessayer</a>' + _form('base-continuer', 'Continuer sur la base intégrée', {}, ghost=True, confirmer=(
                'Continuer sur la base intégrée ? La conduite et les discussions reprennent à partir de la dernière copie de sauvegarde. Ce qui a été fait depuis reste dans PostgreSQL.')) + boutons.replace('ax-btn"', 'ax-btn ghost"')
    return ('<section class="ax-card c134-panne" role="alert"><h2>%s</h2><p>%s</p><p class="ax-muted">Vos dossiers, documents et courriels ne sont pas touchés : seule la conduite des '
            'dossiers attend. Aucun événement n’est perdu.</p><div class="c134-gestes">%s</div></section>') % (
        'Choisissez la base de la conduite' if code == 'base134_a_regler' else 'La conduite des dossiers est arrêtée', e(message(code)), boutons)


def _date(x):
    return '%s%s' % (_jour(x['echeance']), '' if x['echeance_sure'] else ' <em>à vérifier</em>') if x['echeance'] else ''


def cabinet_html(desk, prefix, acteur):
    try:
        toutes = lignes(desk, acteur)
    except Stop as ex:
        if not str(ex).startswith('base134_'):
            raise
        return _panne_html(prefix, acteur[1], str(ex).split(':')[0])
    rangs = ''.join('<tr><td><a href="%s%s?id=%s">%s</a></td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%d sur %d</td></tr>' % (
        e(prefix), PAGE, e(quote(x['dossier'])), _nom(x['nom']), _nom(x['titre']) if x['titre'] else {'clos': 'Dossier clos', 'suspendu': 'Plan suspendu'}.get(x['etat_plan'], 'Terminé'),
        e(x['action']), e(x['qui']) if x['qui'] in ('Avocat', 'AxiorHub') else _nom(x['qui']),
        (_jour(x['date_limite']) + ('' if x['echeance_sure'] or x['date_limite'] != x['echeance'] else ' <em>à vérifier</em>')) if x['date_limite'] else '—', x['faites'], x['total'])
        for x in toutes)
    corps = ('<div class="c134-table"><table><thead><tr><th scope="col">Dossier</th><th scope="col">Étape</th><th scope="col">Prochaine action</th><th scope="col">Qui agit</th>'
             '<th scope="col">Date limite</th><th scope="col">Avancement</th></tr></thead><tbody>%s</tbody></table></div>' % rangs) if rangs else (
        '<p class="ax-muted">Aucun plan pour l’instant. Un plan s’ouvre avec chaque dossier.</p>')
    modes = ''
    if acteur[1] == 'administrateur':
        m = P.modes(desk)
        modes = _volet('Réglages des nouveaux dossiers', '<p class="ax-muted">En préparation automatique, AxiorHub prépare les étapes ; vous décidez de chacune. En observation, il ne prépare rien '
                       'sans votre demande. Seul l’impayé commercial a été essayé de bout en bout.</p>' + _form('modes', 'Enregistrer', {}, ''.join(
                           _liste('mode_' + p, t, tuple(A.MODES.items()), m[p]) for p, t in A.PROFILS.items()) + _liste(
                               'actif', 'Préparations automatiques du cabinet', (('1', 'Actives'), ('0', 'Arrêtées')), '1' if P.actif(desk) else '0')))
        modes += '<p><a href="%s%s?vue=base">Base de la conduite</a></p>' % (e(prefix), PAGE)
    return '<p class="ax-muted">Une ligne par dossier : où il en est, ce qu’il faut faire, qui agit et quand.</p>%s%s' % (corps, modes)


def _projet_html(texte):
    """Titres, listes et tableaux mis en forme (la grille des preuves est un tableau) ; un texte simple reste tel quel."""
    riche = rendu133.html(texte)
    return '<div class="c134-texte%s" translate="no">%s</div>' % (' c134-riche' if riche else '', riche or e(texte))


def _etape_html(r, x, base, ctx):   # noqa: C901
    p, travail = r['projets'].get(x['id']), r['travaux'].get(x['id']) or {}
    code, libelle, motif = A.etats(r['plan'], r['travaux'])[x['id']]
    champs = {**base, 'etape': x['id'], 'operation': uuid.uuid4().hex}
    ouverte, valideur, alerte = x['etat'] not in A.CLOS, ctx['valideur'], x['id'] in r['alertes']
    if motif:
        motif = X.expliquer(motif) if motif in X.MESSAGES or motif in A.MESSAGES or motif in B.MESSAGES or motif == 'erreur134' else motif
    tete = '<h3>%s <span class="c134-etat c134-%s">%s</span></h3>' % (_nom(x['titre']) if x['origine'] == 'avocat' else e(x['titre']), e(code), e(libelle))
    infos = [t for t in ('Date limite : ' + _date(x) + (' — ' + e(x['echeance_source']) if x['echeance_source'] else '') if x['echeance'] else '',
                         'Confiée à ' + _nom(x['responsable']) if x['responsable'] else '', 'On attend : ' + _nom(x['attend']) + ', à revoir le ' + _jour(x['rappel']) if x['attend'] else '',
                         'Validée par ' + _nom(x['valide']['par']) + ' le ' + _jour(x['valide']['le']) if x['valide'] else '') if t]
    out = tete + ''.join('<p class="c134-info">%s</p>' % t for t in infos) + ('<p class="c134-motif">%s</p>' % e(motif) if motif else '')
    if alerte:
        out += '<p class="c134-alerte">Un élément nouveau concerne cette étape. Lisez-le en haut de page avant de valider.</p>'
    if p:
        d = p['donnees']
        verif = '<h4>À vérifier</h4><ul>%s</ul>' % ''.join('<li>%s</li>' % e(t) for t in d.get('a_verifier') or []) if d.get('a_verifier') else ''
        sources = '<h4>Pièces utilisées</h4><ul>%s</ul>' % ''.join('<li>%s</li>' % _nom(s['chemin'].rsplit('/', 1)[-1]) for s in (d.get('sources') or [])[:60]) if d.get('sources') else ''
        out += _volet('%s, version %d' % (p['titre'], p['version']), '%s%s%s' % (_projet_html(p['texte']), verif, sources), x['etat'] in ('a_decider', 'a_revoir'))
        champs['apercu'] = p['empreinte']
    gestes, plus = '', ''
    if not ctx['ferme'] and ouverte:
        if p and x['etat'] == 'a_decider' and valideur and not alerte:
            if d.get('voies'):
                gestes += ''.join(_form('valider', t, {**champs, 'voie': v, 'operation': uuid.uuid4().hex}) for v, t in ((v, A.VOIES[v]) for v in (d['voies'] if isinstance(d['voies'], list) else ('justificatif', 'amiable', 'procedure'))))
            else:
                gestes += _form('valider', 'Valider', champs)
        if p and x['etat'] in ('a_decider', 'a_revoir') and valideur:
            gestes += _volet('Corriger', _form('corriger', 'Enregistrer ma version', champs, '<label>Votre texte <textarea name="texte" rows="16" required translate="no">%s</textarea></label>' % e(p['texte'])))
            gestes += _volet('Refuser', _form('refuser', 'Refuser ce projet', champs, _champ('motif', 'Pourquoi ?', autres=' maxlength="300"')))
        if code in ('en_cours', 'en_file'):
            gestes += _form('arreter', 'Arrêter', champs, ghost=True)
        elif x['sortie'] and A.pret(r['plan'], x):
            gestes += _volet('Préparer' if not p else 'Préparer de nouveau', _form('preparer', 'Lancer la préparation', champs, _champ(
                'consigne', 'Consigne (facultatif)', valeur='', requis=False, autres=' maxlength="600"')))
        if p and valideur:
            gestes += _form('word', 'Mettre en Word', champs, ghost=True, recharger=False)
        if valideur and not x['decision'] and x['etat'] != 'a_decider':
            plus += _form('terminer', 'Déjà fait', champs, ghost=True)
        plus += _form('attendre', 'Mettre en attente', champs, _champ('qui', 'Qui attend-on ?') + _champ('rappel', 'Y revenir le', 'date'), ghost=True)
        plus += _form('confier', 'Confier', champs, _champ('responsable', 'À qui ?', valeur=x['responsable'], requis=False), ghost=True)
        plus += _form('dater', 'Fixer la date', champs, _champ('echeance', 'Date limite', 'date', x['echeance'], False), ghost=True)
        plus += _form('deplacer', 'Déplacer', champs, _liste('apres', 'Placer après', [('', 'Au début')] + [(y['id'], y['titre']) for y in r['plan']['etapes'] if y['id'] != x['id']]), ghost=True)
        plus += _form('ecarter', 'Sans objet', champs, _champ('motif', 'Pourquoi ?', valeur='La créance est réglée.' if x['nature'] == 'audience' and A.solde_eteint(r['plan']) else ''), ghost=True)
    elif not ctx['ferme'] and valideur:
        gestes += _form('remettre', 'Reprendre cette étape', champs, ghost=True)
    if x['nature'] == 'cloture' and p:
        gestes += '<a class="ax-btn ghost" href="%s">Ouvrir la clôture du dossier</a>' % e(ctx['cloture'])
    if x['nature'] == 'honoraires' and p:
        gestes += '<a class="ax-btn ghost" href="%s">Ouvrir la facturation du dossier</a>' % e(ctx['facturation'])
    if travail.get('detail') and code == 'echec' and ctx['admin']:
        plus += '<p class="ax-muted" translate="no">%s</p>' % e(travail['detail'])
    return '<li id="e-%s" class="ax-card c134-etape">%s<div class="c134-gestes">%s</div>%s</li>' % (e(x['id']), out, gestes, _volet('Autres actions', plus) if plus else '')


def _compte_html(r, base, ctx):
    plan = r['plan']
    if r['profil'] != 'impaye' and not plan['compte']:
        return ''
    rangs = ''
    for m in plan['compte']:
        etat = 'Écarté' if m['ecarte'] else ('Confirmé' if m['confirme'] else 'À confirmer')
        boutons = ''
        if ctx['valideur'] and not ctx['ferme']:
            for garder, t, montrer in (('1', 'Confirmer', not m['confirme']), ('0', 'Écarter', not m['ecarte'])):
                if montrer:
                    boutons += _form('montant', t, {**base, 'montant': m['id'], 'garder': garder, 'operation': uuid.uuid4().hex}, ghost=garder == '0')
        rangs += '<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td class="c134-gestes">%s</td></tr>' % (
            A.SORTES[m['sorte']], _jour(m['le']), A.euros(m['centimes']), _nom(', '.join(m['sources'])), etat, boutons)
    s = A.solde(plan)
    ajout = _volet('Ajouter une somme', _form('montant-ajouter', 'Ajouter', {**base, 'operation': uuid.uuid4().hex}, _liste('sorte', 'Nature', tuple(A.SORTES.items())) + _champ(
        'somme', 'Montant en euros', autres=' inputmode="decimal"') + _champ('le', 'Date', 'date') + _champ('source', 'Pièce ou source') + _champ('reference', 'Référence (facultatif)', requis=False))) if \
        ctx['valideur'] and not ctx['ferme'] else ''
    return '<section class="ax-card"><h2>Compte de la créance</h2><p><strong>%s</strong></p>%s%s</section>' % (
        A.solde_dit(s) if s['connu'] else 'Aucune créance confirmée.',
        '<div class="c134-table"><table><thead><tr><th scope="col">Nature</th><th scope="col">Date</th><th scope="col">Montant</th><th scope="col">Source</th><th scope="col">État</th>'
        '<th scope="col">Décision</th></tr></thead><tbody>%s</tbody></table></div>' % rangs if rangs else '', ajout)


def plan_html(desk, prefix, acteur, mid):
    from .closing56109 import dossier_visible
    mid = dossier_visible(desk, acteur, mid)
    nom = next(matter_display(m) for m in load_matters(desk.c) if str(m['id']) == mid)
    tete = '<p><a href="%s%s">← Tous les dossiers</a> · <a href="%s/dossier?id=%s">Ouvrir le dossier</a></p><h2>%s</h2>' % (e(prefix), PAGE, e(prefix), e(quote(mid)), _nom(nom))
    try:
        r = vue(desk, acteur, mid)
    except Stop as ex:
        if not str(ex).startswith('base134_'):
            raise
        return tete + _panne_html(prefix, acteur[1], str(ex).split(':')[0])
    if r is None:
        return tete + '<section class="ax-card"><p>Le plan de ce dossier s’ouvre dans quelques minutes.</p></section>'
    ferme, base = r['etat'] == 'clos', {'id': mid, 'revision': r['revision']}
    ctx = {'valideur': acteur[1] in VALIDEURS, 'admin': acteur[1] == 'administrateur', 'ferme': r['etat'] != 'actif',
           'cloture': '%s/dossier?id=%s&vue=cloture' % (prefix, quote(mid)), 'facturation': '%s/dossier?id=%s&vue=facturation' % (prefix, quote(mid))}
    op = lambda: {**base, 'operation': uuid.uuid4().hex}   # noqa: E731
    entete = '<p>%s · %s</p>' % (A.PROFILS[r['profil']], {'clos': 'Dossier clos', 'suspendu': 'Plan suspendu'}.get(r['etat'], A.MODES[r['mode']]))
    entete += '<p class="ax-muted">AxiorHub prépare. Vous décidez de chaque étape. Rien n’est envoyé, déposé ni signé.</p>'
    gestes = ''
    if not ferme:
        if ctx['valideur']:
            autre = 'observation' if r['mode'] == 'preparation' else 'preparation'
            gestes += _form('mode', 'Passer en observation' if autre == 'observation' else 'Activer la préparation automatique', {**op(), 'mode': autre}, ghost=True)
            if r['retour']:
                gestes += _form('revenir', 'Revenir au plan précédent', op(), ghost=True)
        gestes += _form('reprendre' if r['etat'] == 'suspendu' else 'suspendre', 'Reprendre le plan' if r['etat'] == 'suspendu' else 'Suspendre le plan', op(), ghost=True)
        if ctx['valideur'] and not any(x['valide'] or x['origine'] == 'avocat' for x in r['plan']['etapes']):
            gestes += _volet('Changer le type de dossier', _form('profil', 'Changer', op(), _liste('profil', 'Type', tuple(A.PROFILS.items()), r['profil']), confirmer='Le plan repart de l’étape d’ouverture. Continuer ?'))
    signaux = ''.join('<li>%s <span class="ax-muted">%s%s</span>%s</li>' % (
        _nom(s['titre']), _jour(s['survenu']), ' · reçu après la clôture' if s['gravite'] == 'apres_cloture' else '', _form('vu', 'Vu', {**op(), 'signal': s['id']}, ghost=True)) for s in r['signaux'][:30])
    signaux = '<section class="ax-card c134-signaux"><h2>Éléments nouveaux</h2><ul>%s</ul></section>' % signaux if signaux else ''
    eteint = '<p class="c134-alerte">Le compte confirmé est soldé. Vérifiez si les étapes restantes ont encore un objet.</p>' if r['profil'] == 'impaye' and A.solde_eteint(r['plan']) else ''
    ajout = _volet('Ajouter une étape', _form('ajouter', 'Ajouter', op(), _champ('titre', 'Étape') + _liste('apres', 'Placer après', [('', 'À la fin')] + [(x['id'], x['titre']) for x in r['plan']['etapes']]) + _champ(
        'branche', 'Branche (facultatif)', requis=False) + _champ('responsable', 'Confiée à (facultatif)', requis=False) + _champ('echeance', 'Date limite (facultatif)', 'date', requis=False))) if not ctx['ferme'] else ''
    branches = {}
    for x in r['plan']['etapes']:
        branches.setdefault(x['branche'], []).append(x)
    noms = {'principal': 'Étapes du dossier', **A.VOIES}
    etapes = ''.join('<section class="c134-branche"><h2>%s</h2><ol>%s</ol></section>' % (
        e(noms[n]) if n in noms else _nom(n), ''.join(_etape_html(r, x, base, ctx) for x in l)) for n, l in branches.items())
    return tete + '<section class="ax-card">%s<div class="c134-gestes">%s</div>%s</section>' % (entete, gestes, eteint) + signaux + _compte_html(r, base, ctx) + etapes + ajout


def _creer_html():
    """« Préparer la base pour moi » : le compte d'administration sert une fois, AxiorHub crée le reste."""
    from .base134_creer import detecter
    port = detecter()
    vu = ('<p>PostgreSQL répond sur cet ordinateur (port %d).</p>' % port if port else
          '<p>Aucun PostgreSQL ne répond sur cet ordinateur. Il ne fait pas partie d’AxiorHub : installez-le, ou indiquez l’adresse d’un autre serveur.</p>'
          '<p><a href="https://www.postgresql.org/download/" target="_blank" rel="noopener noreferrer">Télécharger PostgreSQL (site officiel)</a></p>')
    champs = (_champ('hote', 'Adresse du serveur', valeur='127.0.0.1') + _champ('port', 'Port', valeur=port or 5432, autres=' inputmode="numeric"')
              + _champ('admin', 'Compte d’administration', valeur='postgres', autres=' autocomplete="off"')
              + _champ('admin_mot_de_passe', 'Mot de passe de ce compte', 'password', requis=False, autres=' autocomplete="off"')
              + '<label>Certificat de l’autorité (facultatif) <textarea name="certificat" rows="3" data-dictation-ready="1" spellcheck="false" placeholder="-----BEGIN CERTIFICATE-----"></textarea></label>')
    return ('<section class="ax-card"><h3>Préparer PostgreSQL pour moi</h3>%s<p>AxiorHub crée sa base et son utilisateur, essaie la connexion, puis copie et compare tout. '
            'Le mot de passe d’administration sert une seule fois : il n’est pas gardé.</p>%s</section>') % (vu, _form(
                'base-creer', 'Préparer et utiliser PostgreSQL', {}, champs + _liste(
                    'remplacer', 'Si cette base contient déjà une conduite', (('', 'M’arrêter et me prévenir'), ('1', 'La remplacer, après copie'))),
                confirmer='Créer la base d’AxiorHub sur ce serveur PostgreSQL et l’utiliser pour la conduite des dossiers ?'))


def base_html(desk, prefix, acteur):
    if acteur[1] != 'administrateur':
        raise Stop('role_insuffisant')
    s, copie = B.etat(desk), M.copie_connue(desk)
    out = '<p><a href="%s%s">← %s</a></p><h2>Base de la conduite et des discussions</h2>' % (e(prefix), PAGE, TITRE)
    from .fils134 import moteur
    suivies = s['moteur'] == 'sqlite' or moteur(desk) == 'postgresql'
    etat = 'Elle répond.' if s['ok'] else s['message']
    out += ('<section class="ax-card"><p><strong>%s</strong>%s</p><p%s>%s</p><p class="ax-muted">Cette base contient la conduite des dossiers (plans, étapes, projets préparés, décisions, travaux en attente)%s. Tout le reste d’AxiorHub (dossiers, documents, courriels, factures) reste dans la base intégrée.</p>%s</section>') % (
        e(s['libelle']), ' — <span translate="no">%s</span>' % e('%s:%s/%s' % (s['hote'], s['port'], s['base'])) if s['moteur'] == 'postgresql' and s['hote'] else '',
        '' if s['ok'] else ' class="c134-alerte"', e(etat), ' et vos discussions avec l’IA' if suivies else '',
        '<p>Dernière copie de sauvegarde : %s, %d dossier(s).</p>' % (_jour(copie[0]), copie[1]) if copie else '')
    pg_actif = s['moteur'] == 'postgresql' and s['code'] != 'base134_a_regler'
    if pg_actif:
        gestes = '<a class="ax-btn" href="">Réessayer</a>'
        if s['ok']:
            gestes += _form('base-integree', 'Revenir à la base intégrée', {}, ghost=True, confirmer='Revenir à la base intégrée ? Tout est copié et comparé ligne à ligne avant de changer. PostgreSQL garde ses données.')
            if copie:
                gestes += _form('base-reprendre', 'Reprendre la copie de sauvegarde', {'remplacer': '1'}, ghost=True, confirmer=(
                    'Remplacer la conduite et les discussions actuelles par la copie de sauvegarde ? Une copie de l’état actuel est gardée avant.'))
        else:
            gestes += _form('base-continuer', 'Continuer sur la base intégrée', {}, ghost=True, confirmer=(
                'Continuer sur la base intégrée ? La conduite et les discussions reprennent à partir de la dernière copie de sauvegarde. Ce qui a été fait depuis reste dans PostgreSQL.'))
        out += '<div class="c134-gestes">%s</div>' % gestes
        if s['ok'] and not suivies:
            out += '<section class="ax-card"><h3>Vos discussions avec l’IA</h3><p>Elles sont encore dans la base intégrée. Une copie datée est gardée, puis tout est copié et comparé.</p>%s</section>' % _form(
                'base-discussions', 'Ranger aussi les discussions dans PostgreSQL', {}, _liste(
                    'remplacer', 'Si PostgreSQL contient déjà des discussions', (('', 'M’arrêter et me prévenir'), ('1', 'Les remplacer, après copie'))))
        if s['ok'] or B.choix(desk).get('liaison') == 'interne' or str(s['hote']).startswith('/'):      # réglé par l'installation du serveur
            return out
        fixes = {k: s[k] for k in ('hote', 'port', 'base', 'utilisateur')}
        return out + '<section class="ax-card"><h3>Mot de passe ou certificat changé</h3>%s</section>' % _form(
            'base-passer', 'Mettre à jour la connexion', fixes, _champ('mot_de_passe', 'Mot de passe', 'password', requis=False, autres=' autocomplete="new-password"')
            + '<label>Certificat de l’autorité (facultatif) <textarea name="certificat" rows="3" data-dictation-ready="1" spellcheck="false" placeholder="-----BEGIN CERTIFICATE-----"></textarea></label>')
    if B.decrit_par_installation(desk):
        out += '<section class="ax-card"><h3>PostgreSQL de ce serveur</h3><p>Il a été préparé par l’installation : aucun réglage à saisir.</p>%s</section>' % _form(
            'base-passer', 'Utiliser le PostgreSQL de ce serveur', {'installation': '1'}, _liste(
                'remplacer', 'Si cette base contient déjà une conduite', (('', 'M’arrêter et me prévenir'), ('1', 'La remplacer, après copie'))),
            confirmer='Utiliser cette base PostgreSQL pour la conduite des dossiers ?')
    if s['code'] == 'base134_a_regler':
        out += '<section class="ax-card"><h3>Pas de serveur PostgreSQL ?</h3><p>La base intégrée suffit pour un poste ou un petit cabinet. Vous pourrez changer plus tard sans rien perdre.</p>%s</section>' % _form(
            'base-continuer', 'Utiliser la base intégrée', {})
    champs = (_champ('hote', 'Adresse du serveur', valeur=s['hote'] or '127.0.0.1') + _champ('port', 'Port', valeur=s['port'] or 5432, autres=' inputmode="numeric"') + _champ('base', 'Nom de la base', valeur=s['base'])
              + _champ('utilisateur', 'Utilisateur', valeur=s['utilisateur'], autres=' autocomplete="off"') + _champ('mot_de_passe', 'Mot de passe', 'password', requis=False, autres=' autocomplete="new-password"')
              + '<label>Certificat de l’autorité (facultatif) <textarea name="certificat" rows="3" data-dictation-ready="1" spellcheck="false" placeholder="-----BEGIN CERTIFICATE-----"></textarea></label>')
    out += _creer_html()
    return out + ('<section class="ax-card"><h3>Ma base PostgreSQL existe déjà</h3><p>La base et l’utilisateur doivent déjà exister sur votre serveur. Une adresse hors de cet ordinateur exige une liaison chiffrée et un '
                  'certificat valable.</p><p>La liaison est essayée, une copie datée est gardée, puis tout est copié et comparé ligne à ligne. Au moindre écart, rien ne change.</p>%s</section>') % (
        _form('base-passer', 'Passer à PostgreSQL', {}, champs + _liste(
            'remplacer', 'Si cette base contient déjà une conduite', (('', 'M’arrêter et me prévenir'), ('1', 'La remplacer, après copie'))), confirmer='Utiliser cette base PostgreSQL pour la conduite des dossiers ?'))


def bloc_dossier(desk, prefix, acteur, mid):
    """Bloc « Plan du dossier » de la page du dossier : où l'on en est, ce qu'il faut faire, et le lien."""
    lien = '<a class="ax-btn ghost" href="%s%s?id=%s">Ouvrir le plan</a>' % (e(prefix), PAGE, e(quote(str(mid))))
    try:
        r = vue(desk, acteur, str(mid))
    except Stop as ex:
        return '<p>%s</p>%s' % (e(message(str(ex))), lien)
    if r is None:
        return '<p class="ax-muted">Le plan de ce dossier s’ouvre dans quelques minutes.</p>'
    x = r['ligne']
    if r['etat'] != 'actif' or not x['etape']:
        phrase = {'clos': 'Dossier clos.', 'suspendu': 'Plan suspendu.'}.get(r['etat'], 'Toutes les étapes sont terminées.')
        return '<p>%s</p>%s' % (phrase, lien)
    return '<p><strong>%s</strong> — %s</p><p class="ax-muted">%s · %s%s · %d étape(s) sur %d</p>%s' % (
        _nom(x['titre']), e(x['action']), A.MODES[r['mode']], 'Qui agit : ' + (e(x['qui']) if x['qui'] in ('Avocat', 'AxiorHub') else _nom(x['qui'])),
        ' · Date limite : ' + _jour(x['date_limite']) if x['date_limite'] else '', x['faites'], x['total'], lien)


def page_route(env, cfg, auth, prefix, path, args, shell):
    from .desk import Desk
    from .web440 import page_out
    from .web567 import actor
    acteur = actor(env)
    desk = Desk(cfg)
    try:
        if str(args.get('vue') or '') == 'base':
            corps = base_html(desk, prefix, acteur)
        elif args.get('id'):
            corps = plan_html(desk, prefix, acteur, args['id'])
        else:
            corps = cabinet_html(desk, prefix, acteur)
    finally:
        desk.db.close()
    head = '<link rel="stylesheet" href="%s/static/v56134-conduite.css">' % e(prefix)
    out = page_out(shell(TITRE, '<div class="c134">%s</div>' % corps, prefix, auth['csrf'], PAGE, head=head))
    out['headers'] = [h for h in out.get('headers', []) if h[0].lower() != 'cache-control'] + [('Cache-Control', 'private, no-store')]
    return out
