"""5.6.118 (lot K1) : affichage des profils de sites du navigateur supervisé, en LECTURE SEULE.

- Paramètres › IA et automatisations › « Profils de sites » (``section_html``) : pour chaque site, sa version, son état d'essai, ce que
  l'agent peut faire, ce qui est réservé à l'avocat, les étapes de connexion humaines, les preuves attendues, le contrôle déterminant et
  les avertissements (société étrangère comprise) ;
- route ``m56118/profils`` (GET : tous les profils) et ``m56118/profils/<identifiant>`` (GET : un profil ; 404 neutre) pour les autres
  écrans et modules ; aucune écriture (un profil est une donnée livrée et versionnée avec le logiciel, jamais modifiée depuis l'écran).
"""
from html import escape as e
import json
import re

from .common import Stop

PREFIXE = 'm56118/profils'
ROLES = ('administrateur', 'avocat', 'assistant')
GENRES_PREUVE = {'page': 'Page enregistrée', 'fichier': 'Fichier téléchargé', 'releve': 'Passage relevé'}


def allowed(role, method, api):
    """Lecture seule, trois rôles ; toute écriture est refusée."""
    reste = str(api or '').split('?', 1)[0]
    if not (reste == PREFIXE or reste.startswith(PREFIXE + '/')):
        return False
    return role in ROLES and method in ('GET', 'HEAD')


def _sortie(data, status='200 OK'):
    return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(data, ensure_ascii=False, default=str),
            'headers': [('Cache-Control', 'private, no-store')]}


def api(env, desk, auth, prefix, name, args, method):
    from . import profils_sites56118 as PS
    from .web567 import actor
    role = actor(env)[1]
    reste = str(name).split('?', 1)[0]
    try:
        if not allowed(role, method, reste):
            raise Stop('methode_refusee' if role in ROLES and method not in ('GET', 'HEAD') else 'introuvable')
        ident = reste[len(PREFIXE):].strip('/')
        if not ident:
            return _sortie({'profils': PS.liste()})
        if not re.fullmatch(r'[a-z0-9][a-z0-9-]{1,39}', ident):
            raise Stop('introuvable')
        p = PS.par_id(ident)
        if p is None:
            raise Stop('introuvable')
        return _sortie({'profil': PS.resume(p)})
    except PS.ProfilInvalide:
        return _sortie({'error': 'profils_illisibles', 'message': 'Profils de sites illisibles : le navigateur supervisé s’arrête par prudence.'},
                       '503 Service Unavailable')
    except Stop as ex:
        code = str(ex).split(':')[0]
        if code == 'methode_refusee':
            return _sortie({'error': code, 'message': 'Les profils de sites se consultent seulement.'}, '405 Method Not Allowed')
        return _sortie({'error': 'introuvable', 'message': 'Profil introuvable.'}, '404 Not Found')


def _liste(items, cls=''):
    return '<ul%s>%s</ul>' % (' class="%s"' % cls if cls else '', ''.join('<li>%s</li>' % e(x) for x in items))


def _profil_html(r):
    lignes = [
        ('Parcours', '<p>%s</p>' % e(r['parcours'])),
        ('L’agent peut', _liste(r['agent_peut'], 'p118k-peut')),
        ('Réservé à l’avocat', _liste(r['reserve_avocat'], 'p118k-reserve')),
        ('Connexion, par la personne', _liste(r['connexion'])),
        ('Preuves attendues', '<ul>%s</ul>' % ''.join('<li><span class="p118k-genre">%s</span> : <span>%s</span></li>' % (
            e(GENRES_PREUVE[x['genre']]), e(x['libelle'])) for x in r['preuves']) if r['preuves'] else '<p>Aucune preuve exigée.</p>'),
        ('Contrôle déterminant', '<p>%s</p>' % e(r['controle'])),
        ('Sites', '<p class="p118k-origines">%s</p>' % ' '.join('<code>%s</code>' % e(o.replace(':443', '')) for o in r['origines'])),
        ('API', '<p>%s</p>' % e(r['api'])),
    ]
    if r['avertissements']:
        lignes.append(('À retenir', _liste(r['avertissements'], 'p118k-avert')))
    if r['etranger']:
        lignes.append(('Société étrangère', '<p>%s</p>' % e(r['etranger'])))
    corps = ''.join('<div class="p118k-ligne"><dt>%s</dt><dd>%s</dd></div>' % (e(t), v) for t, v in lignes)
    return ('<details class="p118k-profil" data-profil="%s"><summary><strong>%s</strong><span class="p118k-version">Version %s</span>'
            '<span class="p118k-etat" data-etat="%s">%s</span></summary><dl class="p118k-detail">%s</dl></details>') % (
        e(r['id'], quote=True), e(r['nom']), e(r['version']), e(r['etat'], quote=True), e(r['etat_lisible']), corps)


def section_html(desk, prefix, role=''):
    """Paramètres › IA et automatisations › « Profils de sites » (lecture seule)."""
    from . import profils_sites56118 as PS
    try:
        profils = PS.liste()
    except PS.ProfilInvalide:
        return ('<section class="ax-card p118k" id="profils-sites"><h2>Profils de sites</h2><p class="ax-alert" role="status">Profils de '
                'sites illisibles : le navigateur supervisé s’arrête par prudence.</p></section>')
    intro = ('<p class="ax-muted">Chaque site connu du navigateur supervisé a un profil versionné, livré avec AxiorHub. Sur ces sites, l’agent '
             'prépare : il ne soumet, ne dépose et ne paie jamais. Une opération réservée à l’avocat est refusée avant tout clic, et la main '
             'vous est rendue. Les connexions (mot de passe, FranceConnect+, certificat et code PIN) sont faites par vous.</p>')
    return '<section class="ax-card p118k" id="profils-sites"><h2>Profils de sites</h2>%s<div class="p118k-liste">%s</div></section>' % (
        intro, ''.join(_profil_html(r) for r in profils))
