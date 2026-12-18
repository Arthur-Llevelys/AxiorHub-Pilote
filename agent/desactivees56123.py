"""5.6.123 : Paramètres › Démarrer › « Fonctions désactivées » — un tableau unique (demande de l'avocat du 17 décembre 2026).

Chaque fonction encore éteinte CHEZ CE CABINET (ou pour cette personne) apparaît avec la raison et une action :
- « Activer » : réglage simple, écrit aussitôt (révision augmentée quand le réglage en porte une), journal d'audit ;
- « Configurer » : la fonction attend une condition qu'un bouton ne peut pas remplir (clé à enregistrer et tester, lieu à choisir,
  déclaration d'éligibilité, installation) : lien vers l'écran où la remplir ;
- aucune action : fonction prévue dans une version ultérieure (dite).
Les valeurs par défaut sont activées depuis la 5.6.123 : une ligne n'apparaît donc que si quelqu'un l'a désactivée, ou si une condition
manque. Rien n'est désactivé d'ici ; aucune garde (politique des données, pseudonymisation, confirmation avant envoi) n'est levée.
Route : ``POST /api440/m56123/desactivees/activer`` ({id}) — administrateur pour un réglage du cabinet, chacun pour ses réglages personnels.
"""
from html import escape as e
import json

from .common import Stop

PREFIXE = 'm56123/desactivees/'
PREVU_5_6_124 = 'Prévu en 5.6.124 : sera activé avec cette version.'


def _dict(desk, cle):
    v = desk.settings(cle, None)
    return v if isinstance(v, dict) else None


def _vrai(desk, cle, defaut=True):
    return desk.settings(cle, defaut) is not False


def _champ(desk, cle, champ, defaut=True):
    v = _dict(desk, cle)
    return defaut if v is None or champ not in v else v.get(champ) is True


def _activer_champ(desk, cle, champ, valeur=True, revision=('revision', 'version')):
    v = dict(_dict(desk, cle) or {})
    v[champ] = valeur
    for r in revision:
        if r in v and type(v[r]) is int:
            v[r] += 1
    desk.setting(cle, v)


# (id, libellé, raison quand éteinte, portée, lire(desk, owner) -> actif, activer(desk, owner) | None, lien de configuration | '')
def _entrees():
    from . import bland56109, meteo5696, sources_us56117, vieprivee_ca56121, traduction56113
    from . import appels_avocat56124, cendoj56124, mcp_internationaux5697 as mi, pilotage56124   # 5.6.124 (lots 1, 2, 4)
    out = [
        ('agenda_perso', 'Modification de vos agendas et tâches personnels par l’assistant', 'Désactivée dans les réglages du cabinet.', 'cabinet',
         lambda d, o: _vrai(d, 'agenda520:edit_personal'), lambda d, o: d.setting('agenda520:edit_personal', True), ''),
        ('repondre_a_tous', 'Répondre à tous (brouillons Gmail)', 'Désactivé : seul l’expéditeur reçoit la réponse.', 'cabinet',
         lambda d, o: _vrai(d, 'gmail5697:repondre_a_tous'), lambda d, o: d.setting('gmail5697:repondre_a_tous', True), ''),
        ('gmail', 'Gmail comme messagerie', 'Désactivé pour le cabinet.', 'cabinet',
         lambda d, o: _vrai(d, 'gmail5697:fournisseur'), lambda d, o: d.setting('gmail5697:fournisseur', True), ''),
        ('vision_auto', 'Lecture automatique des images par le modèle local', 'Désactivée dans Paramètres › IA.', 'cabinet',
         lambda d, o: _champ(d, 'ai:vision56106', 'lecture_auto_locale'), lambda d, o: _activer_champ(d, 'ai:vision56106', 'lecture_auto_locale'), ''),
        ('second_avis', 'Second avis local sur un courriel signalé', 'Désactivé dans les réglages de vigilance.', 'cabinet',
         lambda d, o: _champ(d, 'fraude56106:reglages', 'ia_second_avis'), lambda d, o: _activer_champ(d, 'fraude56106:reglages', 'ia_second_avis'), ''),
        ('reperage_modele', 'Repérage par le modèle (« Ce que je retiens »)', 'Désactivé dans les réglages de la mémoire.', 'cabinet',
         lambda d, o: _vrai(d, 'memoire5688:modele'), lambda d, o: d.setting('memoire5688:modele', True), ''),
        ('organisation', 'Organisation locale des demandes', 'Désactivée ou en simple observation.', 'cabinet',
         lambda d, o: (_dict(d, 'decision56109:reglage') or {}).get('mode', 'actif') == 'actif',
         lambda d, o: _activer_champ(d, 'decision56109:reglage', 'mode', 'actif'), ''),
        ('vue_pilote', 'Vue « À traiter avec le Pilote » dans Courriels', 'Désactivée pour le cabinet.', 'cabinet',
         lambda d, o: _vrai(d, 'courriels5696:vue_assistee'), lambda d, o: d.setting('courriels5696:vue_assistee', True), ''),
        ('accompagnement', 'Accompagnement', 'Désactivé pour le cabinet.', 'cabinet',
         lambda d, o: _champ(d, 'accompagnement56120:actif', 'actif'), lambda d, o: _activer_champ(d, 'accompagnement56120:actif', 'actif'), ''),
        ('espace_client', 'Espace client', 'Désactivé pour le cabinet.', 'cabinet',
         lambda d, o: _champ(d, 'espace_client56120:reglages', 'actif'), lambda d, o: _activer_champ(d, 'espace_client56120:reglages', 'actif'), ''),
        ('google_agenda', 'Google Agenda', 'Désactivé pour le cabinet.', 'cabinet',
         lambda d, o: _champ(d, 'agenda5697:google', 'actif'), lambda d, o: _activer_champ(d, 'agenda5697:google', 'actif'), ''),
        ('salons_talk', 'Salons Talk des rendez-vous', 'Désactivés par défaut : ils demandent Nextcloud sur le serveur du cabinet.', 'cabinet',
         lambda d, o: _champ(d, 'agenda5697:talk', 'actif', defaut=False), lambda d, o: _activer_champ(d, 'agenda5697:talk', 'actif'), ''),
        ('routage_hybride', 'IA externe (routage hybride, données pseudonymisées)', 'Le cabinet a choisi l’IA locale seulement.', 'cabinet',
         lambda d, o: (_dict(d, 'ai:hybrid') or {}).get('mode', 'hybrid') != 'local',
         lambda d, o: _activer_champ(d, 'ai:hybrid', 'mode', 'hybrid'), '/parametres?rubrique=ia'),
        ('vie_privee_ca', 'Source « vie privée au Canada »', 'Désactivée pour le cabinet.', 'cabinet',
         lambda d, o: vieprivee_ca56121.reglage(d)['actif'], lambda d, o: _activer_champ(d, vieprivee_ca56121.REGLAGE, 'actif'), ''),
        ('traduction', 'Traduction en direct (PolyTalk)',
         'Désactivée, ou PolyTalk n’est pas installé sur le serveur.', 'cabinet',
         lambda d, o: traduction56113.reglage(d)['actif'] and bool(traduction56113.installation()),
         lambda d, o: _activer_champ(d, traduction56113.CLE_REGLAGE, 'actif'), ''),
        ('details_techniques', 'Détails techniques (Mon compte)', 'Désactivés pour vous.', 'personne',
         lambda d, o: _vrai(d, 'details56115:compte:' + o), lambda d, o: d.setting('details56115:compte:' + o, True), ''),
        ('bland', 'Téléphonie Bland', 'Désactivée, ou sa clé n’est pas encore enregistrée et testée.', 'cabinet',
         lambda d, o: bland56109.utilisable(d), None, '/parametres?rubrique=connexions'),
        ('meteo', 'Météo d’Aujourd’hui', 'Il manque une clé OpenWeather testée ou le lieu du cabinet.', 'cabinet',
         lambda d, o: meteo5696.configuration(d)['enabled'], None, '/parametres?rubrique=interface'),
    ]
    for p, nom in ((sources_us56117.P_SYFERT, 'Syfert'), (sources_us56117.P_DINGDUFF, 'DingDuff'), (sources_us56117.P_HARVEY, 'Harvey'),
                   (sources_us56117.P_LEGALMCP, 'LegalMCP')):
        out.append(('us_' + p, 'Source américaine ' + nom, 'Activée dès que sa connexion est testée (et, selon le cas, outils qualifiés ou '
                    'déclaration d’éligibilité) ; ou désactivée par l’administrateur.', 'cabinet',
                    (lambda prov: lambda d, o: sources_us56117.actif(d, prov))(p), None, '/sources'))
    out += [
        ('finlex', 'Synchronisation Finlex (Finlande)', 'Désactivée par défaut : un administrateur l’active, puis la lance dans Sources juridiques.',
         'cabinet', lambda d, o: mi.etat_synchronisation(d, 'fi_finlex')['active'], lambda d, o: mi.regler_synchronisation(d, 'fi_finlex', True, o), ''),
        ('cendoj', 'CENDOJ (Espagne)', 'Désactivé par défaut : à activer après un essai de recherche manuel (adaptateur des pages de recherche '
         'officielles, non encore éprouvé sur le site réel).', 'cabinet', lambda d, o: cendoj56124.actif(d), lambda d, o: cendoj56124.regler(d, True, o), ''),
        ('pilotage_poste', 'Pilotage de l’ordinateur (voix ou agent)', 'Désactivé pour vous : à autoriser dans Paramètres › Voix (arrêt d’urgence '
         'pour tout le cabinet ; essais réels sur Windows, Ubuntu et macOS à faire).', 'personne', lambda d, o: pilotage56124.personnel(d, o), None,
         '/parametres?rubrique=voix#pilotage124'),
        ('appels_avocat', 'Appels de l’assistant (mission bloquée, briefing du matin)', 'Désactivés pour vous : numéro et code personnel à '
         'renseigner dans Paramètres › Voix ; les appels passent par Fonoster sur le serveur du cabinet.', 'personne',
         lambda d, o: (lambda v: v['decision'] or v['briefing'])(appels_avocat56124.reglages(d, o)), None, '/parametres?rubrique=voix#appels124'),
        ('craft_ia', 'Commandes de l’IA dans les éditeurs Craft (tableur, PDF, présentations)',
         'Désactivées : les commandes prévues ne correspondent pas encore à celles des applications (à réécrire avant activation). Les '
         'éditeurs eux-mêmes sont actifs.', 'cabinet', lambda d, o: False, None, ''),
    ]
    return out


def _socle(desk):
    """Fonctions cachées du menu par le mode « socle » (cabinet neuf) et non activées."""
    from . import socle56122
    from .fonctions5631 import FUNCTIONS
    r = socle56122.lire(desk.c)
    if r.get('mode') != 'socle':
        return []
    return [f[0] for f in FUNCTIONS if not socle56122.active_selon(r, f[0])]


def lignes(desk, owner='cabinet'):
    out = []
    for ident, libelle, raison, portee, lire, activer, lien in _entrees():
        try:
            actif = bool(lire(desk, owner))
        except Exception:   # noqa: BLE001 — état illisible : montré comme éteint, jamais une page en erreur
            actif = False
        if not actif:
            out.append({'id': ident, 'libelle': libelle, 'raison': raison, 'portee': portee, 'activable': activer is not None, 'lien': lien})
    from .i18n5631 import t as _t
    for fid in _socle(desk):
        libelle = _t('fn.%s.label' % fid)
        out.append({'id': 'socle:' + fid, 'libelle': libelle if libelle and not libelle.startswith('fn.') else fid,
                    'raison': 'Cachée du menu (cabinet démarré sur le socle).',
                    'portee': 'cabinet', 'activable': True, 'lien': ''})
    return out


def activer(desk, owner, role, ident):
    ident = str(ident or '')
    if ident.startswith('socle:'):
        if role != 'administrateur':
            raise Stop('role_insuffisant')
        from . import socle56122
        r = socle56122.lire(desk.c)
        donnees = {'mode': r.get('mode') or 'socle', **{'f:' + i: True for i in list(r.get('activees') or []) + [ident[6:]]}}
        socle56122.enregistrer(desk.c, role, donnees)
        desk.audit('desactivees56123_active', {'id': ident, 'owner': owner})
        return {'message': 'Fonction activée : elle apparaît de nouveau dans le menu.'}
    entree = next((x for x in _entrees() if x[0] == ident), None)
    if entree is None:
        raise Stop('fonction_inconnue')
    _id, libelle, _r, portee, _lire, fonction, _lien = entree
    if fonction is None:
        raise Stop('fonction_a_configurer')
    if portee == 'cabinet' and role != 'administrateur':
        raise Stop('role_insuffisant')
    fonction(desk, owner)
    desk.audit('desactivees56123_active', {'id': ident, 'owner': owner})
    return {'message': 'Activé : %s.' % libelle}


MESSAGES = {'role_insuffisant': 'Seul l’administrateur active une fonction pour tout le cabinet.',
            'fonction_inconnue': 'Fonction inconnue : rechargez la page.',
            'fonction_a_configurer': 'Cette fonction attend une condition (clé, test, lieu) : ouvrez « Configurer ».'}


def section_html(desk, prefix, owner, role):
    rows = lignes(desk, owner)
    admin = role == 'administrateur'
    if not rows:
        corps = '<p class="ax-muted">Aucune fonction désactivée : tout est activé pour le cabinet.</p>'
    else:
        tr = []
        for x in rows:
            if x['activable'] and (admin or x['portee'] == 'personne'):
                action = '<button type="button" class="ax-btn" data-d123-activer="%s">Activer</button>' % e(x['id'], quote=True)
            elif x['lien']:
                action = '<a class="ax-btn ghost" href="%s">Configurer</a>' % e(prefix + x['lien'], quote=True)
            elif x['activable']:
                action = '<span class="ax-muted">Administrateur</span>'
            else:
                action = '<span class="ax-muted">—</span>'
            tr.append('<tr data-d123-ligne="%s"><th scope="row">%s</th><td>%s</td><td>%s</td></tr>' % (
                e(x['id'], quote=True), e(x['libelle']), e(x['raison']), action))
        corps = ('<table class="d123-table"><caption class="ax-sr">Fonctions désactivées</caption><thead><tr><th scope="col">Fonction</th>'
                 '<th scope="col">Pourquoi elle est désactivée</th><th scope="col">Action</th></tr></thead><tbody>%s</tbody></table>') % ''.join(tr)
    return ('<section class="ax-card d123" id="fonctions-desactivees" aria-labelledby="d123-titre"><h2 id="d123-titre">Fonctions désactivées</h2>'
            '<p class="ax-muted">Les fonctions d’AxiorHub sont activées par défaut. Ce tableau montre celles qui restent éteintes chez vous, '
            'pourquoi, et comment les activer. Les garde-fous (politique des données, pseudonymisation, confirmation avant tout envoi) '
            'restent en place.</p>%s<p class="m5-status" role="status" aria-live="polite" data-d123-statut></p></section>'
            '<script defer src="%s"></script>') % (corps, e(prefix + '/static/v56123-desactivees.js', quote=True))


def allowed(role, method, api):
    route = str(api or '').split('?', 1)[0]
    return method == 'POST' and route == PREFIXE + 'activer' and role in ('administrateur', 'avocat', 'assistant')


def api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor
    owner, role = actor(env)
    try:
        if not allowed(role, method, name):
            raise Stop('role_insuffisant')
        from .web440 import check_post
        data = check_post(env, auth)
        out = activer(desk, owner, role, (data or {}).get('id'))
        return {'status': '200 OK', 'kind': 'application/json; charset=utf-8', 'body': json.dumps(out, ensure_ascii=False),
                'headers': [('Cache-Control', 'private, no-store')]}
    except Stop as ex:
        code = str(ex).split(':')[0]
        statut = '403 Forbidden' if code in ('role_insuffisant', 'origine_ou_csrf_refuse') else '422 Unprocessable Entity'
        return {'status': statut, 'kind': 'application/json; charset=utf-8',
                'body': json.dumps({'error': code, 'message': MESSAGES.get(code, 'Action impossible.')}, ensure_ascii=False),
                'headers': [('Cache-Control', 'private, no-store')]}
