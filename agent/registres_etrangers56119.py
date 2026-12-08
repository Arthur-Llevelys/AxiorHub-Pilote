"""5.6.119 (lot C, C7) : écrans des registres étrangers (Norvège, Tchéquie) — fiches de Paramètres › Sources et lecture depuis
« Vérifier les parties ».

- **Paramètres › Sources** : une fiche par registre (« Registre norvégien », « Registre tchèque ») : désactivé par défaut, « Activer » /
  « Désactiver » (administrateur), format du numéro, conditions de réutilisation et mention de la source ; « Bloqué : mode local strict »
  quand la politique l'impose. Ces registres n'ont pas d'index : lecture à la demande, cache de 24 heures (``registres5688``).
- **Vérifier les parties** : pour une partie dont l'adresse est à l'étranger, la fenêtre propose les registres étrangers ACTIVÉS ; le pays
  est choisi par la personne, le numéro saisi ; la fiche lue est affichée à côté de la partie, à reporter par la personne (rien n'est
  écrit d'office sur la fiche de la partie).
- Routes : ``/api440/m5632/admin/sources56119/registre`` (POST, administrateur, raccordée par ``web5632.api``) ; lecture d'une fiche par
  ``/api440/m56117/parties/<dossier>/registre-etranger`` (POST, droits du dossier relus par ``parties56117``). Chaque refus a un message lisible.
"""
from html import escape as e

from .common import Stop

MESSAGES_ECRAN = {
    'role_insuffisant': 'Réservé à un administrateur.',
    'route_inconnue': 'Action introuvable.',
}


def message(code):
    from .registres5688 import MESSAGES
    code = str(code or '').split(':')[0]
    return MESSAGES.get(code) or MESSAGES_ECRAN.get(code) or 'Action impossible.'


def _form(route, champs, bouton, reload=True):
    from .web5632 import _form as form5632
    return form5632(route, champs, bouton, reload=reload)


def _cache(nom, valeur):
    return '<input type="hidden" name="%s" value="%s">' % (e(nom, quote=True), e(str(valeur), quote=True))


def section_html(desk):
    """Fiches des registres étrangers (Paramètres › Sources) ; aucun code interne affiché."""
    from . import registres5688 as R
    strict = R._local_strict(desk)
    reglages = R.reglages_etrangers(desk)
    titres = {'NO': 'Registre norvégien', 'CZ': 'Registre tchèque'}
    cartes = ''
    for pays, info in R.ETRANGERS.items():
        etat = reglages[pays]
        actif = bool(etat.get('actif'))
        corps = ['<p class="s119-meta">%s · numéro : %s</p>' % (e(info['libelle']), e(info['format'])),
                 '<p class="s119-meta">Conditions : %s. %s</p>' % (e(info['licence']), e(info['mention'])),
                 '<p class="s119-meta">Lecture à la demande, depuis « Vérifier les parties » d’un dossier (mise en cache 24 heures) : aucun index à mettre à jour.</p>']
        if strict:
            corps.append('<p class="s119-bloque"><strong>Bloqué : mode local strict.</strong> Aucun appel à ce registre.</p>')
        if actif:
            corps.append('<p class="s119-etat"><strong>Activé</strong> par %s le %s.</p>' % (e(str(etat.get('par') or '')), e(str(etat.get('le') or '')[:10])))
            corps.append(_form('admin/sources56119/registre', _cache('pays', pays) + _cache('on', '0'), 'Désactiver'))
        else:
            corps.append('<p class="s119-etat"><strong>Désactivé</strong> (par défaut).</p>')
            if not strict:
                corps.append(_form('admin/sources56119/registre', _cache('pays', pays) + _cache('on', '1'), 'Activer'))
        lien = '<a href="%s" target="_blank" rel="noopener noreferrer">Conditions de la source</a>' % e(info['conditions'], quote=True)
        cartes += '<article class="s5632-card s119-carte" id="s119-registre-%s"><h3>%s</h3>%s<p>%s</p></article>' % (
            e(pays.lower(), quote=True), e(titres[pays]), ''.join(corps), lien)
    return ('<section class="s5697-zone s119-registres" data-zone="REGISTRES-ETRANGERS"><h3>Registres d’entreprises étrangers</h3>'
            '<p class="s119-meta">Désactivés par défaut ; jamais interrogés en mode local strict.</p><div class="s5632-grid">%s</div></section>') % cartes


def _oui(v):
    return v is True or str(v).lower() in ('1', 'true', 'oui', 'on')


def api_admin(desk, route, data, owner, role):
    """``admin/sources56119/registre`` : activation par un administrateur (refus lisible sinon)."""
    from . import registres5688 as R
    from .web440 import json_out
    try:
        if route == 'admin/sources56119/registre':
            on = _oui(data.get('on'))
            R.activer_etranger(desk, owner, role, str(data.get('pays') or ''), on)
            return json_out({'message': 'Registre activé.' if on else 'Registre désactivé.'})
        raise Stop('route_inconnue')
    except Stop as ex:
        code = str(ex).split(':')[0]
        return json_out({'error': code, 'message': message(code)}, '403 Forbidden' if code == 'role_insuffisant' else '422 Unprocessable Entity')


def disponibles(desk):
    """Registres étrangers proposés dans « Vérifier les parties » : activés, hors mode local strict."""
    from . import registres5688 as R
    if R._local_strict(desk):
        return []
    return [{'pays': p, 'libelle': '%s — %s' % (i['pays'], i['libelle']), 'format': i['format']} for p, i in R.ETRANGERS.items() if R.etranger_actif(desk, p)]


def lire(desk, pays, numero):
    """Lecture d'une fiche pour l'écran : ``{'etat': 'lu'|'inconnu'|'indisponible', 'fiche', 'message'}`` ; un refus lève ``Stop``."""
    from . import registres5688 as R
    try:
        fiche = R.entreprise_etrangere(desk, pays, numero)
    except R.SourceIndisponible:
        return {'etat': 'indisponible', 'fiche': None, 'message': R.MESSAGES['source_registre_indisponible']}
    if fiche is None:
        return {'etat': 'inconnu', 'fiche': None, 'message': 'Le registre ne connaît pas ce numéro.'}
    return {'etat': 'lu', 'fiche': fiche, 'message': 'Fiche lue le %s (%s). À reporter vous-même sur la fiche de la partie.' % (fiche['date_lecture'][:10], fiche['source'])}
