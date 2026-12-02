"""5.6.116 (lot L4, cahier § 2, P1 à P3) : projets Open WebUI tenus d'après les dossiers du cabinet.

Open WebUI traite un dossier comme un « projet » : des instructions propres (``data.system_prompt``, ajoutées à chaque conversation du
projet) et des connaissances attachées (``data.files``). Formes relevées dans le code public d'Open WebUI : ``GET /api/v1/folders/`` (liste
sans ``data``), ``GET /api/v1/folders/{id}`` (avec ``data``), ``POST /api/v1/folders/`` (``{name}``), ``POST /api/v1/folders/{id}/update``
(``{name?, data?}`` ; ``data`` fusionné clé par clé avec l'existant : envoyer seulement ``system_prompt`` laisse ``files`` intact).

- P1. Chaque dossier EN COURS (registre unique, statut actif, ni clôturé ni archivé, ni dépôt) que la personne peut consulter
  (``dossiers5697.lister`` puis ``openwebui_liens56113.peut_lire``) a son projet dans l'Open WebUI de la personne, créé avec SA clé
  (jamais la clé d'administrateur), nommé « référence - client » comme depuis la 5.6.113 (même table ``openwebui_dossiers_v56113`` :
  aucun doublon, un projet de même nom à la racine est repris). Idempotent. Un projet n'est JAMAIS supprimé. Nom du dossier changé :
  le projet est renommé seulement s'il porte encore le nom posé par AxiorHub. Un projet supprimé à la main dans Open WebUI n'est pas
  recréé par ce passage (choix de la personne) ; il revient si elle ouvre la conversation du dossier depuis AxiorHub.
- P2. Instructions : AxiorHub n'écrit qu'entre ``<!-- AxiorHub début -->`` et ``<!-- AxiorHub fin -->`` (référence, client, partie
  adverse, juridiction, prochaines échéances confirmées, consigne d'emploi de l'outil AxiorHub). Le texte écrit à la main autour est gardé
  à l'octet près ; un repère incomplet (début sans fin) : rien n'est écrit. Écriture seulement si le texte change (empreinte gardée ;
  instructions relues au plus une fois par jour sinon). Aucun secret, aucune pièce, aucun courriel (P4 exclu : rien n'est copié dans les
  connaissances). Dossier devenu inaccessible à la personne : sa partie est remplacée par une mention neutre (le projet reste).
- P3 (``openwebui_liens56113.balayer``) : une conversation déplacée d'un projet à l'autre suit au passage suivant.
- Rythme : avant chaque balayage des conversations (travail ``openwebui_liens56113`` : affichage des pages, puis toutes les 15 minutes par
  ``tick``, appelé par le processus de travail). Open WebUI injoignable, version sans projets, droits refusés : jamais bloquant ; état
  noté (Paramètres › Open WebUI, et page Conversations IA en cas d'erreur).
- Réglage administrateur (``openwebui56116:projets``, activé par défaut) : coupe P1 et P2.
"""
from datetime import date, datetime, timezone
import hashlib
from html import escape as e
import json
import time
from urllib.parse import quote

from .common import Stop

REGLAGE = 'openwebui56116:projets'          # administrateur : {'actif': bool}
ETAT = 'openwebui56116:projets:etat:'       # + empreinte du compte : dernier passage (sans contenu)
SUIVI = 'openwebui56116:projets:suivi:'     # + empreinte du compte : {origine|dossier: {folder_id, empreinte, etat, verifie}}
DEFAUT = {'actif': True}
DEBUT = '<!-- AxiorHub début -->'
FIN = '<!-- AxiorHub fin -->'
REVERIFICATION = 86400
PERIODE = 900
SONDE = 60
ECHEANCES_MAX = 3
ECRITURES_MAX = 200                         # écritures au plus par passage (le reste attend le suivant)
MESSAGES = {'inactif': 'Projets Open WebUI coupés par l’administrateur.',
            'sans_cle': 'Votre clé d’API Open WebUI n’est pas enregistrée : vos dossiers ne peuvent pas y apparaître comme projets.',
            'personne_inconnue': 'Compte inconnu d’AxiorHub : aucun projet créé.',
            'openwebui_injoignable': 'Open WebUI ne répond pas : vos projets seront mis à jour au prochain passage.',
            'cle_refusee': 'Open WebUI refuse votre clé d’API : enregistrez-la de nouveau (Conversations IA › Conversation propre à chaque dossier).',
            'droits_openwebui': 'Open WebUI n’autorise pas votre compte à gérer des dossiers : voyez avec l’administrateur d’Open WebUI.',
            'sans_projets': 'Cette version d’Open WebUI ne gère pas les instructions des projets : vos dossiers y figurent, sans instructions.',
            'reponse_inattendue': 'Open WebUI a répondu de façon inattendue : nouvel essai au prochain passage.',
            'registre_illisible': 'Liste des dossiers illisible : aucun projet créé à ce passage.',
            'bloc_altere': 'Les instructions d’un projet ont un repère AxiorHub incomplet : elles ne sont pas modifiées.'}
_TICK = {'t': 0.0}


# ------------------------------------------------------------------------------------------------ réglage, état
def _h(owner):
    return hashlib.sha256(('openwebui56116:' + str(owner or '')).encode('utf-8')).hexdigest()[:32]


def reglage(desk):
    brut = desk.settings(REGLAGE, None)
    out = dict(DEFAUT)
    if isinstance(brut, dict) and type(brut.get('actif')) is bool:
        out['actif'] = brut['actif']
    return out


def etat(desk, owner):
    brut = desk.settings(ETAT + _h(owner), None)
    return brut if isinstance(brut, dict) else {}


def _fin(desk, owner, out):
    avant = etat(desk, owner)
    nouveau = {k: int(out.get(k) or 0) for k in ('crees', 'renommes', 'instructions', 'inchanges', 'ecartes', 'alteres', 'retires')}
    nouveau.update(at=desk.now(), etat=out.get('etat'), erreur=out.get('erreur') or '',
                   reussi=desk.now() if out.get('etat') == 'fait' else avant.get('reussi', ''))
    desk.setting(ETAT + _h(owner), nouveau)
    return out


def _suivi(desk, owner):
    brut = desk.settings(SUIVI + _h(owner), None)
    return dict(brut) if isinstance(brut, dict) else {}


# ------------------------------------------------------------------------------------------------ instructions (partie délimitée)
def remplacer_bloc(ancien, bloc):
    """Instructions où seule la partie d'AxiorHub est remplacée (ajoutée à la fin si absente) ; ``None`` si un repère est incomplet."""
    ancien = ancien if isinstance(ancien, str) else ''
    i = ancien.find(DEBUT)
    if i < 0:
        if FIN in ancien:
            return None
        return (ancien.rstrip() + '\n\n' + bloc) if ancien.strip() else bloc
    j = ancien.find(FIN, i + len(DEBUT))
    if j < 0:
        return None
    return ancien[:i] + bloc + ancien[j + len(FIN):]


def _propre(valeur, maxi=200):
    """Valeur d'une ligne : une seule ligne, sans repère ni balise de commentaire, bornée."""
    v = ' '.join(str(valeur or '').replace('<!--', ' ').replace('-->', ' ').split())
    return v[:maxi]


def _adverses(desk, mid):
    try:
        if not desk.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='dossier_parties5697'").fetchone():
            return [], []
        rows = desk.db.execute("SELECT nom, role FROM dossier_parties5697 WHERE dossier_id=? AND role IN ('adverse','juridiction') ORDER BY nom_norm",
                               (str(mid),)).fetchall()
    except Exception:   # noqa: BLE001 — parties illisibles : lignes omises
        return [], []
    return [r[0] for r in rows if r[1] == 'adverse'], [r[0] for r in rows if r[1] == 'juridiction']


def _echeances(desk, mid, aujourd_hui=None):
    """Prochaines échéances CONFIRMÉES (moteur de délais ; jamais une date à confirmer) : « 12/01/2027 — libellé »."""
    try:
        if not desk.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='deadlines450'").fetchone():
            return []
        jour = (aujourd_hui or date.today()).isoformat()
        rows = desk.db.execute("SELECT * FROM deadlines450 WHERE matter=? AND status IN ('confirmee','manuel') AND due>=? ORDER BY due, id LIMIT ?",
                               (str(mid), jour, ECHEANCES_MAX)).fetchall()
    except Exception:   # noqa: BLE001
        return []
    out = []
    for r in rows:
        try:
            from .echeances450 import public
            libelle = public(dict(r)).get('rule_label') or ''
        except Exception:   # noqa: BLE001
            libelle = ''
        try:
            quand = date.fromisoformat(str(r['due'])).strftime('%d/%m/%Y')
        except ValueError:
            continue
        out.append(quand + ((' — ' + _propre(libelle, 120)) if libelle else ''))
    return out


def bloc_instructions(desk, d, aujourd_hui=None):
    """Partie d'AxiorHub des instructions du projet : ce qui sert à l'IA, rien de plus (ni secret, ni pièce, ni courriel)."""
    ref = _propre(d.get('reference') or d.get('ref') or d.get('id'), 80)
    adverses, juridictions = _adverses(desk, d.get('id'))
    juridiction = _propre(d.get('juridiction') or ', '.join(juridictions))
    rg = _propre(d.get('rg'), 60)
    lignes = [DEBUT, 'Dossier du cabinet (partie tenue à jour par AxiorHub ; votre texte hors de cette partie est conservé) :',
              '- Référence : ' + ref]
    if _propre(d.get('client')):
        lignes.append('- Client : ' + _propre(d.get('client')))
    if adverses:
        lignes.append('- Partie adverse : ' + _propre(', '.join(adverses), 300))
    if juridiction or rg:
        lignes.append('- Juridiction : ' + (juridiction or 'non renseignée') + ((' (RG ' + rg + ')') if rg else ''))
    echeances = _echeances(desk, d.get('id'), aujourd_hui)
    lignes.append('- Prochaines échéances : ' + ('; '.join(echeances) if echeances else 'aucune échéance confirmée'))
    ident = _propre(d.get('id'), 80)
    lignes.append('Pour les pièces, l’agenda et les courriels de ce dossier, utilisez l’outil AxiorHub avec ce dossier (référence %s%s).'
                  % (ref, (', identifiant ' + ident) if ident and ident != ref else ''))
    lignes.append(FIN)
    return '\n'.join(lignes)


BLOC_RETIRE = DEBUT + '\nDossier qui n’est plus accessible dans AxiorHub pour ce compte : informations retirées.\n' + FIN


# ------------------------------------------------------------------------------------------------ dossiers en cours de la personne
def _archives(desk):
    from .cloture5697 import _archives as archives
    return archives(desk)


def dossiers_en_cours(desk, owner, role):
    """Dossiers en cours que la personne peut consulter : [{id, reference, client, juridiction, rg, nom}]. Illisible : ``Stop``."""
    from . import openwebui_liens56113 as L
    from .common import load_matters
    from .dossiers5697 import lister
    try:
        vues = lister(desk, (owner, role), {'statut': 'actif'}, limite=5000)
        archives = _archives(desk)
        registre = {str(m.get('id')): m for m in load_matters(desk.c, unfiltered=True)}
    except Stop:
        raise Stop('registre_illisible') from None
    except Exception:   # noqa: BLE001
        raise Stop('registre_illisible') from None
    out = []
    for v in vues:
        mid = str(v.get('id') or '')
        if not mid or mid in archives or v.get('statut') not in (None, 'actif') or not L.peut_lire(desk, owner, role, mid):
            continue
        m = registre.get(mid) or {'id': mid, 'references': [v.get('reference') or mid], 'client_name': v.get('client') or ''}
        out.append(dict(v, id=mid, nom=L.nom_dossier(m)))
    return out


# ------------------------------------------------------------------------------------------------ appels à Open WebUI (clé de la personne)
def _controle(statut):
    from .openwebui_reglage56112 import ErreurOpenWebUI
    if statut == 401:
        raise ErreurOpenWebUI('cle_refusee')
    if statut == 403:
        raise ErreurOpenWebUI('droits_openwebui')
    if statut >= 500:
        raise ErreurOpenWebUI('openwebui_injoignable')


def _lister_projets(c):
    statut, liste = c.appel('GET', '/api/v1/folders/')
    _controle(statut)
    if statut in (404, 405):
        raise Stop('sans_projets')   # version d'Open WebUI sans dossiers
    if statut != 200 or not isinstance(liste, list):
        raise Stop('reponse_inattendue')
    return {str(f['id']): f for f in liste if isinstance(f, dict) and f.get('id')}


def _ecrire_instructions(c, fid, bloc, matter):
    """'ecrit' | 'inchange' | 'altere' | 'sans_projets' | 'absent'. Seul ``data.system_prompt`` est envoyé (``files`` jamais touché)."""
    statut, f = c.appel('GET', '/api/v1/folders/' + quote(fid, safe=''))
    if statut == 404:
        return 'absent'
    _controle(statut)
    if statut != 200 or not isinstance(f, dict):
        raise Stop('reponse_inattendue')
    if 'data' not in f:
        return 'sans_projets'   # version d'Open WebUI dont les dossiers n'ont pas d'instructions
    data = f.get('data') if isinstance(f.get('data'), dict) else {}
    ancien = data.get('system_prompt') if isinstance(data.get('system_prompt'), str) else ''
    nouveau = remplacer_bloc(ancien, bloc)
    if nouveau is None:
        return 'altere'
    if nouveau == ancien:
        return 'inchange'
    from . import sorties56113
    with sorties56113.contexte('Projets Open WebUI : informations du dossier', [matter] if matter else ()):
        statut, _r = c.appel('POST', '/api/v1/folders/%s/update' % quote(fid, safe=''), {'data': {'system_prompt': nouveau}})
    if statut == 200:
        return 'ecrit'
    if statut == 404:
        return 'absent'
    _controle(statut)
    if statut in (400, 422):
        return 'sans_projets'
    raise Stop('reponse_inattendue')


def _creer_projet(c, nom, matter):
    from . import sorties56113
    with sorties56113.contexte('Projets Open WebUI : création du projet du dossier', [matter]):
        statut, cree = c.appel('POST', '/api/v1/folders/', {'name': nom})
    _controle(statut)
    fid = str((cree or {}).get('id') or '') if statut == 200 and isinstance(cree, dict) else ''
    return fid


# ------------------------------------------------------------------------------------------------ passage
def synchroniser(desk, owner, c=None, aujourd_hui=None):
    """Un passage pour ``owner`` (P1, P2) ; rend un résumé sans contenu. Jamais de suppression ; erreurs rendues, jamais levées."""
    from . import openwebui_liens56113 as L
    from .conversations56112 import adresse, cle_api, client, origine
    if not reglage(desk)['actif']:
        return {'etat': 'inactif'}
    base = adresse(desk)
    if not base or not owner:
        return {'etat': 'non_configure'}
    cle = cle_api(desk, owner)
    if not cle:
        return _fin(desk, owner, {'etat': 'sans_cle', 'erreur': 'sans_cle'})
    role = L.personne(desk, owner=owner)[1]
    if not role:
        return _fin(desk, owner, {'etat': 'erreur', 'erreur': 'personne_inconnue'})
    o = origine(base)
    L.ensure_schema(desk)
    resume = {'crees': 0, 'renommes': 0, 'instructions': 0, 'inchanges': 0, 'ecartes': 0, 'alteres': 0, 'retires': 0}
    suivi = _suivi(desk, owner)
    avertissement = ''
    try:
        c = c or client(base, cle)
        dossiers = dossiers_en_cours(desk, owner, role)
        distants = _lister_projets(c)
        connus = {r['matter']: (r['folder_id'], r['nom']) for r in desk.db.execute(
            'SELECT matter, folder_id, nom FROM %s WHERE owner=? AND origin=?' % L.DOSSIERS, (owner, o))}
        limite = datetime.fromtimestamp(time.time() - REVERIFICATION, timezone.utc).isoformat()
        ecritures = 0
        for d in dossiers:
            mid, nom = d['id'], d['nom']
            cle_suivi = o + '|' + mid
            s = suivi.get(cle_suivi) or {}
            fid = (connus.get(mid) or ('', ''))[0]
            if fid and fid not in distants:   # supprimé à la main dans Open WebUI : jamais recréé par ce passage
                L._oublier_dossier(desk, owner, o, mid)
                suivi[cle_suivi] = {'folder_id': fid, 'empreinte': '', 'etat': 'ecarte', 'verifie': desk.now()}
                resume['ecartes'] += 1
                continue
            if not fid:
                if s.get('etat') == 'ecarte':
                    resume['ecartes'] += 1
                    continue
                if ecritures >= ECRITURES_MAX:
                    continue
                fid = next((i for i, f in distants.items() if str(f.get('name') or '') == nom and not f.get('parent_id')), '')
                if not fid:
                    fid = _creer_projet(c, nom, mid)
                    ecritures += 1
                    if not fid:   # refus (nom déjà pris entre-temps…) : la liste est relue au prochain passage
                        continue
                    distants[fid] = {'id': fid, 'name': nom, 'parent_id': None}
                    resume['crees'] += 1
                desk.db.execute('INSERT OR REPLACE INTO %s VALUES(?,?,?,?,?,?)' % L.DOSSIERS, (owner, o, mid, fid, nom, desk.now()))
                desk.db.commit()
                connus[mid] = (fid, nom)
            pose = connus[mid][1]
            if nom != pose and str(distants[fid].get('name') or '') == pose and ecritures < ECRITURES_MAX:
                # P1 : renommé seulement s'il porte encore le nom posé par AxiorHub (un nom choisi par la personne est gardé)
                statut, _r = c.appel('POST', '/api/v1/folders/%s/update' % quote(fid, safe=''), {'name': nom})
                ecritures += 1
                _controle(statut)
                if statut == 200:
                    desk.db.execute('UPDATE %s SET nom=? WHERE owner=? AND origin=? AND matter=?' % L.DOSSIERS, (nom, owner, o, mid))
                    desk.db.commit()
                    distants[fid]['name'] = nom
                    resume['renommes'] += 1
            bloc = bloc_instructions(desk, d, aujourd_hui)
            empreinte = hashlib.sha256(bloc.encode('utf-8')).hexdigest()
            if (s.get('folder_id') == fid and s.get('empreinte') == empreinte and s.get('etat') == 'actif' and str(s.get('verifie') or '') > limite):
                resume['inchanges'] += 1
                continue
            if ecritures >= ECRITURES_MAX:
                continue
            res = _ecrire_instructions(c, fid, bloc, mid)
            if res == 'ecrit':
                ecritures += 1
                resume['instructions'] += 1
            elif res == 'inchange':
                resume['inchanges'] += 1
            elif res == 'altere':
                resume['alteres'] += 1
                avertissement = avertissement or 'bloc_altere'
                continue
            elif res == 'sans_projets':
                avertissement = 'sans_projets'
                continue
            elif res == 'absent':
                L._oublier_dossier(desk, owner, o, mid)
                suivi[cle_suivi] = {'folder_id': fid, 'empreinte': '', 'etat': 'ecarte', 'verifie': desk.now()}
                resume['ecartes'] += 1
                continue
            suivi[cle_suivi] = {'folder_id': fid, 'empreinte': empreinte, 'etat': 'actif', 'verifie': desk.now()}
        # dossiers suivis devenus inaccessibles à la personne : partie d'AxiorHub remplacée par une mention neutre (projet gardé)
        en_cours = {d['id'] for d in dossiers}
        archives = _archives(desk)
        for cle_suivi, s in list(suivi.items()):
            orig, _sep, mid = cle_suivi.partition('|')
            if orig != o or mid in en_cours or s.get('etat') != 'actif' or mid in archives or L.peut_lire(desk, owner, role, mid):
                continue
            fid = str(s.get('folder_id') or '')
            if fid in distants and _ecrire_instructions(c, fid, BLOC_RETIRE, '') in ('ecrit', 'inchange'):
                resume['retires'] += 1
            suivi[cle_suivi] = dict(s, etat='retire', empreinte='', verifie=desk.now())
    except Stop as ex:
        desk.setting(SUIVI + _h(owner), suivi)
        code = str(ex).split(':')[0] or 'reponse_inattendue'
        return _fin(desk, owner, dict(resume, etat='erreur', erreur=code))
    desk.setting(SUIVI + _h(owner), suivi)
    out = dict(resume, etat='fait', erreur=avertissement)
    if resume['crees'] or resume['renommes'] or resume['instructions'] or resume['retires']:
        desk.audit('openwebui56116_projets', {'owner': owner, **resume})
    return _fin(desk, owner, out)


# ------------------------------------------------------------------------------------------------ rythme (processus de travail)
def _personnes(desk):
    out = set()
    try:
        from .openwebui_synchro56114 import personnes
        out |= set(personnes(desk))
    except Exception:   # noqa: BLE001
        pass
    try:
        from .membres5650 import directory
        out |= set(directory(desk))
    except Exception:   # noqa: BLE001
        pass
    return sorted(x for x in out if x)


def tick(desk, maintenant=None):
    """Appelé par le processus de travail : au plus toutes les ``SONDE`` secondes, met en file le balayage (projets puis conversations)
    des personnes qui ont une clé, au plus une fois par ``PERIODE``. Open WebUI de ce poste : seulement à l'affichage des pages (un seul
    compte local). Jamais d'erreur."""
    maintenant = time.time() if maintenant is None else maintenant
    if maintenant - _TICK['t'] < SONDE:
        return []
    _TICK['t'] = maintenant
    lances = []
    try:
        if not reglage(desk)['actif']:
            return []
        from . import openwebui_liens56113 as L
        from .conversations56112 import _poste114, adresse_cabinet, cle_api_cabinet
        if _poste114('adresse_locale', desk) or not adresse_cabinet(desk):
            return []
        for owner in _personnes(desk):
            if cle_api_cabinet(desk, owner) and L.planifier_balayage(desk, owner, PERIODE):
                lances.append(owner)
    except Exception:   # noqa: BLE001 — jamais bloquant pour la file
        pass
    return lances


# ------------------------------------------------------------------------------------------------ Paramètres › Open WebUI
def enregistrer(desk, qui, data):
    """Administrateur (contrôlé par la route) : projets Open WebUI activés ou coupés."""
    v = data.get('actif')
    if type(v) is bool:
        actif = v
    elif v in (None, '', '0', 'false', 'off'):
        actif = False
    elif v in ('1', 'true', 'on'):
        actif = True
    else:
        raise Stop('valeur_invalide')
    desk.setting(REGLAGE, {'actif': actif})
    desk.audit('openwebui56116_projets_reglage', {'actif': actif, 'auteur': qui[0]})
    return {'noreload': True, 'message': 'Réglage enregistré : projets Open WebUI %s.' % ('activés' if actif else 'coupés')}


def _lignes_etat(st):
    quand = str(st.get('reussi') or '')[:16].replace('T', ' ')
    lignes = ['Dernière mise à jour réussie de vos projets : %s.' % (e(quand) + ' (UTC)' if quand else 'aucune')]
    if st.get('at'):
        lignes.append('Projets créés : %d ; instructions mises à jour : %d ; projets supprimés dans Open WebUI (non recréés) : %d.'
                      % (int(st.get('crees') or 0), int(st.get('instructions') or 0), int(st.get('ecartes') or 0)))
    if st.get('erreur'):
        lignes.append(e(MESSAGES.get(st['erreur'], 'Open WebUI a répondu de façon inattendue : nouvel essai au prochain passage.')))
    return lignes


def carte_html(desk, owner, admin=True):
    """Carte « Projets Open WebUI » (Paramètres › Open WebUI) : lecture de la base seulement, aucun appel réseau."""
    from .conversations56112 import PREFIXE
    r = reglage(desk)
    try:
        st = etat(desk, owner)
    except Exception:   # noqa: BLE001
        st = {}
    corps = ('<section class="cv112-admin" id="cv116-projets"><h3>Projets Open WebUI</h3>'
             '<p class="cv112-aide">Chaque dossier en cours apparaît comme un projet dans l’Open WebUI de chaque personne qui peut le consulter, '
             'avec ses informations (référence, client, partie adverse, juridiction, prochaines échéances). Le texte écrit à la main dans '
             'les instructions du projet est conservé. Aucune pièce n’est copiée ; aucun projet n’est supprimé.</p>')
    if r['actif']:
        corps += '<p class="cv112-aide" data-cv116-projets-etat>' + '<br>'.join(_lignes_etat(st)) + '</p>'
    else:
        corps += '<p class="cv112-aide" data-cv116-projets-etat>' + e(MESSAGES['inactif']) + '</p>'
    if admin:
        corps += ('<form class="m5-form cv114-form" data-api="' + PREFIXE + 'projets"><label class="cv114-case"><input type="checkbox" name="actif"' +
                  (' checked' if r['actif'] else '') + '> Créer un projet Open WebUI pour chaque dossier en cours</label>'
                  '<button class="ax-btn ghost" type="submit">Enregistrer</button></form>')
    return corps + '</section>'


def alerte_html(desk, owner):
    """Page Conversations IA : une ligne seulement si le dernier passage a échoué (rien sinon)."""
    try:
        if not reglage(desk)['actif']:
            return ''
        st = etat(desk, owner)
    except Exception:   # noqa: BLE001
        return ''
    code = str(st.get('erreur') or '')
    if not code or code not in MESSAGES or code in ('inactif', 'sans_cle'):
        return ''
    return ('<p class="cv112-aide" role="status" data-cv116-projets-alerte><strong>Projets Open WebUI :</strong> <span>' + e(MESSAGES[code]) +
            '</span></p>')


def api(desk, action, qui, data):
    if action == 'projets':
        return enregistrer(desk, qui, data)
    raise Stop('introuvable')


def resume_json(out):
    """Résumé sans contenu pour le résultat du travail."""
    return json.loads(json.dumps({k: v for k, v in (out or {}).items() if k in ('etat', 'erreur', 'crees', 'instructions', 'ecartes')}))
