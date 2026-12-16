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


# ================================================================================ 5.6.122 (lot CJ5, ticket A2) : Suisse, Belgique, États-Unis
# Aucun de ces registres n'est interrogé par le logiciel (décisions R05 à R07 du lot CJ6) : la personne relit le registre officiel et
# recopie la fiche (« relevé manuel »). Le numéro est contrôlé (clé), l'adresse de la page doit être celle du registre officiel du pays.
# Un champ non relevé reste « non relevé » : jamais un zéro, jamais un défaut de pouvoir.
IDENTIFIANTS = {
    'CH': {'pays': 'Suisse', 'libelle': 'IDE', 'format': 'CHE-123.456.789',
           'registres': ('zefix.ch', 'www.zefix.ch', 'uid.admin.ch', 'www.uid.admin.ch', 'shab.ch', 'www.shab.ch'),
           'champs': (('nom', 'Raison sociale'), ('adresse', 'Siège'), ('canton', 'Canton (registre cantonal)'), ('forme', 'Forme juridique'),
                      ('etat', 'Statut'), ('pouvoirs', 'Pouvoirs de signature'))},
    'BE': {'pays': 'Belgique', 'libelle': 'BCE', 'format': '0123.456.789',
           'registres': ('kbopub.economie.fgov.be', 'consult.cbso.nbb.be', 'www.nbb.be', 'www.ejustice.just.fgov.be', 'ejustice.just.fgov.be'),
           'champs': (('nom', 'Dénomination'), ('adresse', 'Siège'), ('forme', 'Forme juridique'), ('etat', 'Situation'),
                      ('pouvoirs', 'Pouvoirs publiés (Moniteur belge)'), ('comptes', 'Comptes annuels BNB (exercice)'), ('rectificatif', 'Rectificatif des comptes'))},
    'US': {'pays': 'États-Unis', 'libelle': 'CIK (SEC EDGAR)', 'format': '0000123456',
           'registres': ('www.sec.gov', 'sec.gov', 'efts.sec.gov'),
           'champs': (('nom', 'Déposant'), ('adresse', 'Adresse'), ('canton', 'État d’immatriculation'), ('periode', 'Période du dépôt'),
                      ('date_depot', 'Date du dépôt'), ('unite', 'Unité des montants'), ('perimetre', 'Périmètre (consolidé ou non)'))},
}
CHAMPS_REPORTABLES = {'nom': 'Nom ou dénomination', 'adresse': 'Adresse du siège'}
MESSAGES_RELEVE = {
    'identifiant_invalide': 'Numéro refusé : vérifiez le format et la clé de contrôle.',
    'pays_non_couvert': 'Pays non couvert par ce relevé (Suisse, Belgique ou États-Unis).',
    'source_non_officielle': 'L’adresse de la page doit être celle du registre officiel de ce pays.',
    'releve_vide': 'Recopiez au moins la dénomination lue sur le registre.',
    'date_invalide': 'Indiquez la date de lecture au format AAAA-MM-JJ.',
}


def _chiffres(numero):
    import re
    return re.sub(r'\D', '', str(numero or ''))


def identifiant(pays, numero):
    """Numéro normalisé (« CHE-123.456.789 », « 0123.456.789 », CIK sur dix chiffres) ; format ou clé faux : ``Stop``."""
    pays = str(pays or '').upper()
    if pays not in IDENTIFIANTS:
        raise Stop('pays_non_couvert')
    d = _chiffres(numero)
    if pays == 'CH':
        if not str(numero or '').strip().upper().startswith('CHE') or len(d) != 9:
            raise Stop('identifiant_invalide')
        reste = 11 - sum(int(c) * p for c, p in zip(d[:8], (5, 4, 3, 2, 7, 6, 5, 4))) % 11
        cle = 0 if reste == 11 else reste
        if cle == 10 or cle != int(d[8]):
            raise Stop('identifiant_invalide')
        return 'CHE-%s.%s.%s' % (d[:3], d[3:6], d[6:])
    if pays == 'BE':
        d = d.zfill(10) if len(d) == 9 else d
        if len(d) != 10 or d[0] not in '01' or 97 - int(d[:8]) % 97 != int(d[8:]):
            raise Stop('identifiant_invalide')
        return '%s.%s.%s' % (d[:4], d[4:7], d[7:])
    if not d or len(d) > 10 or int(d) == 0:
        raise Stop('identifiant_invalide')
    return d.zfill(10)


def releve(pays, numero, champs, url, lu_le):
    """Fiche recopiée par la personne depuis le registre officiel : numéro contrôlé, page du registre du pays, champs connus seulement."""
    from datetime import date
    from urllib.parse import urlparse
    pays = str(pays or '').upper()
    num = identifiant(pays, numero)
    info = IDENTIFIANTS[pays]
    u = urlparse(str(url or '').strip())
    if u.scheme != 'https' or (u.hostname or '').lower() not in info['registres']:
        raise Stop('source_non_officielle')
    try:
        jour = date.fromisoformat(str(lu_le or '')[:10])
    except ValueError:
        raise Stop('date_invalide') from None
    champs = champs if isinstance(champs, dict) else {}
    lus = {cle: ' '.join(str(champs.get(cle) or '').split())[:500] for cle, _lib in info['champs']}
    if not lus.get('nom'):
        raise Stop('releve_vide')
    avertissements = []
    if not lus.get('pouvoirs') and any(c == 'pouvoirs' for c, _l in info['champs']):
        avertissements.append('Pouvoirs non relevés : ce n’est pas un défaut de pouvoir ; à lire sur le registre avant toute signature.')
    if pays == 'BE' and lus.get('comptes') and not lus.get('rectificatif'):
        avertissements.append('Comptes annuels : vérifier sur la Centrale des bilans qu’aucun rectificatif n’a été déposé pour cet exercice.')
    if pays == 'US':
        manquent = [lib for c, lib in info['champs'] if c in ('periode', 'date_depot', 'unite', 'perimetre') and not lus.get(c)]
        if manquent:
            avertissements.append('Montants EDGAR non rapprochables tant que manquent : %s.' % ', '.join(manquent))
    return {'pays': pays, 'pays_libelle': info['pays'], 'numero': num, 'identifiant_libelle': info['libelle'], 'champs': lus,
            'libelles': dict(info['champs']), 'source': 'relevé manuel sur %s' % u.hostname, 'url': u.geturl(), 'lu_le': jour.isoformat(),
            'avertissements': avertissements}


def comparer(partie, fiche):
    """Fiche du dossier et registre côte à côte, champ par champ ; « different » seulement si les deux sont renseignés et diffèrent."""
    from .common import fold
    out = []
    for cle, libelle in fiche['libelles'].items():
        actuel = str(partie.get(cle) or '').strip() if cle in CHAMPS_REPORTABLES else ''
        lu = fiche['champs'].get(cle) or ''
        out.append({'champ': cle, 'libelle': libelle, 'fiche': actuel, 'registre': lu,
                    'different': bool(cle in CHAMPS_REPORTABLES and lu and fold(' '.join(actuel.split())) != fold(lu))})
    return out


def homonymes(candidats):
    """Candidats ``[{'nom', 'canton', 'numero'}]`` : deux entités de même nom dans des cantons ou États différents imposent un choix."""
    from .common import fold
    groupes = {}
    for c in candidats if isinstance(candidats, list) else []:
        if isinstance(c, dict) and str(c.get('nom') or '').strip():
            groupes.setdefault(fold(' '.join(str(c['nom']).split())), []).append(
                {'nom': str(c['nom']).strip(), 'canton': str(c.get('canton') or '').strip(), 'numero': str(c.get('numero') or '').strip()})
    ambigus = [g for g in groupes.values() if len({fold(x['canton']) for x in g}) > 1]
    return {'choix_requis': bool(ambigus), 'groupes': ambigus}
