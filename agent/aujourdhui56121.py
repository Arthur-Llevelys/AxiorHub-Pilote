"""5.6.121 (lot UI, UI1 à UI3) : page Aujourd'hui en présentation « Essentiel » (par défaut pour tous les comptes) ou « Complet ».

Décision de l'avocat (2026-12-12) : « Essentiel » par défaut pour TOUS les comptes ; un bouton dédié, toujours visible, « Affichage complet »
(et, dans la présentation complète, « Essentiel ») ; le choix est mémorisé par personne.

- Préférence : ``aujourdhui56121:presentation:<compte>`` (table ``settings`` existante, propre au compte) ; absente : « Essentiel ».
  Le paramètre ``?affichage=complet`` (ou ``essentiel``) choisit la présentation pour un seul affichage, sans rien écrire (lien valable sans
  script) ; les vues historiques (``?file=…``, ``?mes=1``) s'ouvrent en « Complet » pour cet affichage.
- Essentiel : en tête l'avatar (grand, vivant) et UNE phrase écrite par le code, jamais par l'IA, avec les vrais compteurs (décisions à
  prendre, prochaine audience, urgences) ; « Me résumer ma journée » (lecture vocale par le mécanisme existant ``window.axiorhubVoix`` :
  jamais de micro) ; trois cartes au plus (À décider, Ma journée, Prêt pour vous) ; la Situation du cabinet en une ligne de compteurs ;
  « Tout voir » déplie, dans la même page, tout le reste (rendu par le serveur et masqué : mêmes identifiants, mêmes scripts) ; « Affichage
  complet » change la présentation de la personne. Aucune fonction retirée : chacune reste à deux clics au plus.
- 5.6.121 (lot PB, § 10.00 et § 10.4) : bureau de l'avocat. En tête, un champ unique « Confiez un travail » (``bureau56121.confier`` : le
  résultat arrive dans « À relire ») ; « Ma journée » devient une ligne discrète ; trois listes À décider · À relire · Terminé, dont chaque
  ligne est une carte qui ouvre directement le brouillon, le document ou la décision (zoom sobre, aucun avec « moins d'animations ») ;
  « Terminé » seulement avec preuve (``bureau56121.preuve_livrable``), sinon « Terminé, à vérifier ». Douze éléments cliquables au plus au
  premier écran : deux lignes par liste, la suite dans « Tout voir ».
- Les données viennent des services existants (``accueil56100.classer``, agenda lu avec les droits de la personne, ``situation56120``) :
  aucun calcul nouveau, aucune IA, aucune écriture pendant l'affichage ; une source illisible est dite, jamais un zéro.

Le texte est en français ; la page est traduite à la sortie (``ecrans5632``) : chaque morceau de phrase est dans sa propre balise.
"""
from datetime import date, datetime, time as dtime, timedelta, timezone
from html import escape as e
from urllib.parse import urlencode

from .common import Stop

PRESENTATIONS = ('essentiel', 'complet')
DEFAUT = 'essentiel'
CLE = 'aujourdhui56121:presentation:'
CLE_CABINET = 'aujourdhui56121:presentation_cabinet'   # défaut du cabinet, sans écran (banc des parcours) ; absent : « Essentiel »
PARAMETRE = 'affichage'
VUES_COMPLETES = ('file', 'mes')         # vues historiques d'Aujourd'hui servies dans la page complète
CARTE_LIGNES = 3                         # lignes de chaque carte
DECIDER = ('echeance', 'decision', 'a_verifier')
SCRIPT = 'v56121-aujourdhui.js'
ENTREE = 'v56121-entree.js'           # première ouverture de la session (apparition, une fois)
FEUILLE = 'v56121-aujourdhui.css'      # raccord BUNDLE (shell501)
MOIS = ('janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août', 'septembre', 'octobre', 'novembre', 'décembre')
MESSAGES = {
    'presentation_inconnue': 'Présentation inconnue : choisissez « Essentiel » ou « Affichage complet ».',
    'essentiel': 'Présentation « Essentiel » enregistrée pour vous.',
    'complet': 'Présentation complète enregistrée pour vous.',
}
# Textes lus par le script (posés cachés dans la page pour être traduits comme le reste, jamais écrits dans le script)
TEXTES_SCRIPT = (('explication', 'Ce que j’ai fait et pourquoi'),   # 5.6.126 (lot IU)
                 ('resumer', 'Me résumer ma journée'), ('arreter', 'Arrêter la lecture'), ('lecture', 'Lecture de votre journée…'),
                 ('fin', 'Lecture terminée.'), ('indisponible', 'Lecture vocale indisponible sur cette page.'),
                 ('tout_voir', 'Tout voir'), ('masquer', 'Masquer le détail'),
                 # 5.6.121 (lot PB) : « Confiez un travail »
                 ('envoi', 'Travail en cours d’envoi…'), ('erreur', 'Le travail n’a pas pu être confié pour l’instant : réessayez dans un moment.'),
                 ('choisir', 'Confier dans ce dossier'), ('dossier', 'Dossier'), ('ouvrir', 'Ouvrir le résultat'), ('plan', 'Voir le plan de travail'),
                 ('plan_attente', 'Préparation du plan…'), ('fermer', 'Fermer'), ('configurer', 'Configurer l’IA'))


# ------------------------------------------------------------------------------------------------ préférence de la personne
def _args():
    try:
        from . import shell501
        return getattr(shell501._ctx, 'args', None) or {}
    except Exception:   # noqa: BLE001 — hors requête (tests, travailleur) : aucun paramètre
        return {}


def enregistree(desk, owner):
    """Présentation mémorisée pour la personne ; sinon le défaut du cabinet (réglage interne ``CLE_CABINET``, sans écran : le banc des
    parcours y pose « Complet » pour les parcours historiques, comme il pose le style « Classique ») ; sinon « Essentiel »."""
    try:
        valeur = desk.settings(CLE + str(owner or 'cabinet'), None)
        if valeur not in PRESENTATIONS:
            valeur = desk.settings(CLE_CABINET, None)
    except Exception:   # noqa: BLE001 — une base illisible n'empêche jamais l'affichage
        return DEFAUT
    return valeur if valeur in PRESENTATIONS else DEFAUT


def presentation(desk, owner, args=None):
    """Présentation de cet affichage : paramètre ``affichage`` (une fois, sans écriture), vue historique (« Complet »), sinon le choix mémorisé."""
    args = _args() if args is None else (args or {})
    demande = str(args.get(PARAMETRE) or '')
    if demande in PRESENTATIONS:
        return demande
    if any(str(args.get(k) or '') for k in VUES_COMPLETES):
        return 'complet'
    return enregistree(desk, owner)


def enregistrer(desk, owner, valeur):
    """Choix de la personne (route ``accueil/presentation``, POST). Valeur hors liste : refus lisible."""
    valeur = str(valeur or '')
    if valeur not in PRESENTATIONS:
        raise Stop('presentation_inconnue')
    desk.setting(CLE + str(owner or 'cabinet'), valeur)
    return {'ok': True, 'presentation': valeur, 'message': MESSAGES[valeur]}


# ------------------------------------------------------------------------------------------------ données (services existants)
def _memo(cle, calcul):
    from .affichage5696 import memo_requete
    return memo_requete(cle, calcul)


def _fuseau(desk):
    from .accueil56100 import fuseau
    return fuseau(desk)


def actions(desk, prefix, owner, role):
    """Actions d'Aujourd'hui (même ordre et mêmes catégories que le rang : ``accueil56100.classer``), dossiers réservés retirés."""
    from . import accueil56100
    from .accueil_web5696 import _masques

    def calcul():
        return accueil56100.classer(desk, prefix, owner, role, _masques(desk, owner, role))
    try:
        return _memo(('aujourdhui56121.actions', str(desk.c.get('state_dir', '')), str(owner), str(role)), calcul)
    except Exception:   # noqa: BLE001 — l'accueil s'affiche toujours ; la panne est dite
        import logging
        logging.getLogger(__name__).exception('aujourdhui56121 : actions')
        return [], False


def _jour(jour, aujourdhui):
    if jour == aujourdhui:
        return 'aujourd’hui'
    if jour == aujourdhui + timedelta(days=1):
        return 'demain'
    return 'le %d %s' % (jour.day, MOIS[jour.month - 1])


def _heure(moment):
    return '%d h' % moment.hour if not moment.minute else '%d h %02d' % (moment.hour, moment.minute)


def _instant(valeur, z):
    try:
        d = datetime.fromisoformat(str(valeur).replace('Z', '+00:00'))
    except (TypeError, ValueError):
        return None
    return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).astimezone(z)


def resume(desk, prefix, owner, role, maintenant=None):
    """Compteurs de la phrase et des cartes, calculés par le code à partir des registres (aucune IA)."""
    z = _fuseau(desk)
    now = (maintenant or datetime.now(timezone.utc)).astimezone(z)
    aujourdhui = now.date()
    liste, complet = actions(desk, prefix, owner, role)
    decider = [a for a in liste if a.get('categorie') in DECIDER]
    travaux = [a for a in liste if a.get('categorie') == 'travail']
    from . import suite56122
    travaux = suite56122.ouvrir_word(desk, prefix, travaux, (owner, role))
    audiences = [a for a in liste if a.get('categorie') == 'evenement']
    urgents = 0
    echeances_jour = 0
    for a in liste:
        if a.get('categorie') == 'echeance':
            try:
                jour = date.fromisoformat(str((a.get('tri') or ('',))[0])[:10])
            except ValueError:
                continue
            if jour <= aujourdhui + timedelta(days=1):       # dépassée, du jour ou du lendemain
                urgents += 1
            if jour == aujourdhui:
                echeances_jour += 1
        elif a.get('categorie') == 'decision' and a.get('_priorite') == 'haute':
            urgents += 1
    audience = None
    for a in audiences:
        moment = _instant((a.get('tri') or ('',))[0], z)
        if moment is not None:
            audience = dict(a, moment=moment)
            break
    return {'decider': decider, 'travaux': travaux, 'audience': audience, 'urgents': urgents, 'echeances_jour': echeances_jour,
            'complet': complet, 'aujourdhui': aujourdhui, 'maintenant': now, 'fuseau': z}


def rendez_vous(desk, owner, role, r):
    """Prochain rendez-vous de l'agenda (aujourd'hui ou demain, fuseau du cabinet), lu avec les droits de la personne ; ``None`` : rien ;
    ``False`` : lecture impossible (dite comme telle, jamais un agenda vide)."""
    from .agenda_lecture5697 import evenements_en_ligne
    debut = datetime.combine(r['aujourdhui'], dtime.min, r['fuseau'])
    try:
        rows = evenements_en_ligne(desk, (owner or 'cabinet', role or 'administrateur'), debut, debut + timedelta(days=2))
    except Exception:   # noqa: BLE001
        return False
    instant = r['maintenant'].astimezone(timezone.utc).isoformat()
    for row in rows:
        if str(row.get('ends') or '') > instant:
            moment = _instant(row.get('starts'), r['fuseau'])
            if moment is not None:
                return {'moment': moment, 'titre': str(row.get('title') or '') or 'Événement', 'journee': moment.time() == dtime.min}
    return None


# ------------------------------------------------------------------------------------------------ phrase d'accueil (code, jamais l'IA)
def morceaux_phrase(desk, owner, r):
    """Morceaux de la phrase d'accueil, chacun traduit à part : salutation, décisions, prochaine audience, urgences."""
    from . import accueil_web5696 as acc
    s = acc.salutation(desk, owner, maintenant=r['maintenant'])
    mot = acc.T('formule.' + s['formule'])
    salut = '%s %s.' % (mot, s['prenom']) if s['prenom'] else '%s.' % mot
    n = len(r['decider'])
    decisions = 'Aucune décision ne vous attend' if not n else ('1 décision vous attend' if n == 1 else '%d décisions vous attendent' % n)
    if not r['complet'] and not n:
        decisions = 'Liste des décisions incomplète (une source n’a pas pu être lue)'
    a = r['audience']
    if a:
        quand = _jour(a['moment'].date(), r['aujourdhui'])
        audience = 'une audience %s à %s' % (quand, _heure(a['moment']))
    else:
        audience = 'aucune audience dans les 7 prochains jours'
    u = r['urgents']
    urgence = 'rien d’urgent.' if not u else ('1 point urgent.' if u == 1 else '%d points urgents.' % u)
    return [salut, decisions, audience, urgence]


def phrase_html(morceaux):
    salut, reste = morceaux[0], morceaux[1:]
    return '<span>%s</span> %s' % (e(salut), ', '.join('<span>%s</span>' % e(m) for m in reste))


def phrase_texte(morceaux):
    return '%s %s' % (morceaux[0], ', '.join(morceaux[1:]))


# ------------------------------------------------------------------------------------------------ cartes (5.6.121, lot PB : trois listes)
def _lien_action(a, classe='ax-btn u121-agir'):
    """Bouton d'action directe : même adresse et mêmes attributs que le rang (fenêtre de travail ou volet, sinon la page du détail)."""
    from .accueil_web5696 import NATURES
    data = ''
    if a.get('nature') in NATURES:
        data = ' data-f96-action="%s" data-f96-cle="%s" data-f96-titre="%s" data-f96-dossier="%s"' % (
            e(a['nature'], quote=True), e(a.get('cle') or '', quote=True), e(a.get('objet') or '', quote=True), e(a.get('dossier') or '', quote=True))
    return '<a class="%s" href="%s"%s aria-label="%s">%s</a>' % (classe, e(a.get('href') or '', quote=True), data,
                                                                 e('%s : %s' % (a.get('bouton') or 'Ouvrir', a.get('dossier') or a.get('objet') or ''), quote=True),
                                                                 e(a.get('bouton') or 'Ouvrir'))


def _element(a, haut, bas, dire=False, preuve=None):
    """5.6.121 (lot PB, PB2) : une ligne = UNE carte cliquable qui ouvre directement le brouillon, le document ou la décision (même fenêtre
    de travail que le rang pour les natures ouvrables, sinon la page du détail) ; effet de zoom à l'ouverture (v56121-aujourdhui.js)."""
    from .accueil_web5696 import NATURES
    data = ''
    if a.get('nature') in NATURES and a.get('cle'):
        data = ' data-f96-action="%s" data-f96-cle="%s" data-f96-titre="%s" data-f96-dossier="%s"' % (
            e(a['nature'], quote=True), e(a.get('cle') or '', quote=True), e(a.get('objet') or '', quote=True), e(a.get('dossier') or '', quote=True))
    marque = ''
    if preuve is not None:
        marque = '<span class="u121-preuve" data-u121-preuve="%s">%s</span>' % ('ok' if preuve['termine'] else 'verifier', e(preuve['libelle']))
    return ('<li class="u121-ligne"><a class="u121-element" href="%s"%s data-u121-ouvrir%s><span class="u121-dossier">%s</span>'
            '<span class="u121-raison">%s<span>%s</span></span></a></li>') % (e(a.get('href') or '', quote=True), data, ' data-u121-dire' if dire else '', e(haut), marque, e(bas))


def _suite(n, montrees):
    reste = n - montrees
    if reste <= 0:
        return ''
    return '<p class="u121-suite">%s</p>' % e('et 1 de plus dans « Tout voir »' if reste == 1 else 'et %d de plus dans « Tout voir »' % reste)


def _panne():
    return '<p class="u121-panne" role="status">Une source n’a pas pu être lue : la liste peut être incomplète (ce n’est pas un zéro).</p>'


def carte_decider(prefix, r):
    from .bureau56121 import LIGNES
    liste = r['decider']
    n = LIGNES['decider']
    if liste:
        corps = '<ol class="u121-lignes">%s</ol>%s' % (''.join(_element(a, a.get('dossier') or 'Sans dossier', a.get('raison') or a.get('objet') or '', dire=True)
                                                               for a in liste[:n]), _suite(len(liste), min(len(liste), n)))
    elif r['complet']:
        corps = '<p class="u121-vide">Rien à décider pour l’instant.</p>'
    else:
        corps = _panne()
    return _carte('decider', 'À décider', len(liste), corps, '', 'vigilance', dire=bool(liste))


def carte_relire(prefix, owner, r):
    """À relire : travaux prêts (projets, documents, réponses préparées, notes), chacun ouvert directement ; le nombre de travaux confiés
    encore en préparation est dit, sans lien."""
    from .bureau56121 import LIGNES
    liste = r['travaux']
    n = LIGNES['relire']
    prepa = r.get('en_preparation', 0)
    attente = ''
    if prepa:
        attente = '<p class="u121-attente">%s</p>' % e('1 travail confié en préparation' if prepa == 1 else '%d travaux confiés en préparation' % prepa)
    if liste:
        total = len(liste)
        corps = '<ul class="u121-lignes">%s</ul>%s%s<span hidden data-u121-dire>%s</span>' % (''.join(
            _element(a, a.get('objet') or 'Document', a.get('dossier') or 'Sans dossier') for a in liste[:n]), _suite(total, min(total, n)), attente,
            e('1 document prêt à relire.' if total == 1 else '%d documents prêts à relire.' % total))
    elif r['complet']:
        corps = '<p class="u121-vide">Rien à relire pour l’instant.</p>' + attente
    else:
        corps = _panne() + attente
    return _carte('relire', 'À relire', len(liste), corps, '', 'document')


def carte_termine(prefix, r):
    """Terminé : seulement avec preuve (livrable présent, réouvert, au bon endroit) ; sinon « Terminé, à vérifier » et le motif."""
    from .bureau56121 import LIGNES, JOURS_TERMINES
    liste, complet = r.get('termines', ([], True))
    n = LIGNES['termine']
    liste = sorted(liste, key=lambda a: bool(a['termine']))      # 5.6.133 : ce qui reste à vérifier d'abord
    if liste:
        prouves = sum(1 for a in liste if a['termine'])
        dire = ('1 travail terminé' if len(liste) == 1 else '%d travaux terminés' % len(liste)) + (
            '.' if prouves == len(liste) else (', dont 1 à vérifier.' if len(liste) - prouves == 1 else ', dont %d à vérifier.' % (len(liste) - prouves)))
        corps = '<ul class="u121-lignes">%s</ul>%s<span hidden data-u121-dire>%s</span>' % (''.join(
            _element(a, a.get('objet') or 'Document', a['motifs'][0] if a.get('motifs') else (a.get('dossier') or 'Sans dossier'),
                     preuve={'termine': a['termine'], 'libelle': a['libelle']}) for a in liste[:n]), _suite(len(liste), min(len(liste), n)), e(dire))
    elif complet:
        corps = '<p class="u121-vide">%s</p>' % e('Rien de terminé ces %d derniers jours.' % JOURS_TERMINES)
    else:
        corps = _panne()
    return _carte('termine', 'Terminé', len(liste), corps, '', 'valide')


def _carte(ident, titre, nombre, corps, pied, icone_nom, dire=False):
    """Une carte. ``data-u121-dire`` marque ce que « Me résumer ma journée » lit (environ 20 secondes : phrase, décisions, prochain rendez-vous,
    nombre de documents prêts) ; le reste se lit à l'écran."""
    from .ui_components5689 import icone
    badge = ('<span class="u121-nombre" data-u121-nombre>%d</span>' % nombre) if nombre is not None else ''
    pied_html = '<footer class="u121-carte-pied">%s</footer>' % pied if pied else ''
    return ('<section class="u121-carte" id="u121-%s" aria-labelledby="u121-%s-titre" data-u121-carte="%s"><header class="u121-carte-tete">'
            '<h2 id="u121-%s-titre">%s<span%s>%s</span></h2>%s</header><div class="u121-carte-corps">%s</div>%s</section>') % (
        ident, ident, ident, ident, icone(icone_nom), ' data-u121-dire' if dire else '', e(titre), badge, corps, pied_html)


def ligne_journee(prefix, r, rdv):
    """5.6.121 (lot PB, PB1) : « Ma journée » devient une ligne discrète au-dessus des trois listes (prochain rendez-vous, audience,
    échéances du jour) ; l'agenda complet reste dans « Tout voir » et le menu."""
    parts = []
    if rdv is False:
        parts.append('<span class="u121-panne" role="status">Agenda : lecture impossible pour l’instant (ce n’est pas un agenda vide).</span>')
    elif rdv:
        quand = '%s · %s' % (_jour(rdv['moment'].date(), r['aujourdhui']).capitalize(), 'journée' if rdv['journee'] else _heure(rdv['moment']))
        parts.append('<span class="u121-jour" data-u121-dire><span class="u121-quand">%s</span> <span class="u121-quoi">%s</span></span>' % (e(quand), e(rdv['titre'])))
    else:
        parts.append('<span class="u121-jour u121-vide">Rien à l’agenda aujourd’hui ni demain.</span>')
    a = r['audience']
    if a:
        quand = 'Audience %s à %s' % (_jour(a['moment'].date(), r['aujourdhui']), _heure(a['moment']))
        parts.append('<span class="u121-jour"><span class="u121-quand">%s</span> <span class="u121-quoi">%s</span></span>' % (e(quand), e(a.get('dossier') or '')))
    n = r['echeances_jour']
    parts.append('<span class="u121-jour" data-u121-dire>%s</span>' % e('Aucune échéance confirmée aujourd’hui' if not n else
                                                        ('1 échéance confirmée aujourd’hui' if n == 1 else '%d échéances confirmées aujourd’hui' % n)))
    return '<p class="u121-journee" id="u121-journee" aria-label="Ma journée"><span class="u121-journee-titre">Ma journée</span>%s</p>' % (
        '<span class="u121-sep" aria-hidden="true"> · </span>'.join(parts))


def _relire_href(prefix, owner):
    try:
        from .shell501 import relire_separe
        if relire_separe(owner=owner):
            return prefix + '/a-relire'
    except Exception:   # noqa: BLE001
        pass
    return prefix + '/livrables?' + urlencode({'revue': 'to_review'})


# ------------------------------------------------------------------------------------------------ « Confiez un travail » (§ 10.00)
def confier_html(desk, prefix, dossier=''):
    """Champ unique en tête : l'avocat confie un travail en une phrase ; le résultat (brouillon, document ou décision) arrive dans « À relire ».
    Le bouton « Confier » n'apparaît qu'une fois le travail écrit (Entrée suffit). Sans IA prête : le champ le dit et donne la marche à suivre."""
    from . import bureau56121 as b
    etat = b.ia_prete(desk)
    statut = ''
    if not etat['prete']:
        lien = (' <a class="u121-lien" href="%s">%s</a>' % (e(prefix + etat['lien'], quote=True), e('Configurer l’IA'))) if etat['lien'] else ''
        statut = '<span class="u121-confier-ia" data-u121-ia="%s">%s %s</span>%s' % (e(etat['code'], quote=True), e(etat['message']), e(etat['suite']), lien)
    aide = 'par exemple %s' % ', '.join('« %s »' % x for x in b.EXEMPLES)
    return ('<form class="u121-confier" data-u121-confier data-url="%s" data-preciser="%s" data-plan="%s"%s%s novalidate>'
            '<p class="u121-confier-tete"><label for="u121-travail">Confiez un travail</label> <span class="u121-confier-aide" id="u121-confier-aide">%s</span></p>'
            '<div class="u121-confier-ligne"><input id="u121-travail" name="travail" type="text" maxlength="%d" autocomplete="off" spellcheck="true" '
            'placeholder="%s" aria-describedby="u121-confier-aide u121-confier-etat"%s>'
            '<button type="submit" class="ax-btn u121-confier-ok" data-u121-vide>%s</button>%s</div>'
            '<p class="u121-etats"><span class="u121-confier-etat" id="u121-confier-etat" role="status" data-u121-confier-etat>%s</span>'
            '<span class="u121-lecture" id="u121-lecture" role="status" data-u121-lecture></span></p></form>') % (
        e(prefix + '/api440/m5689/accueil/confier', quote=True), e(prefix + '/api440/m5689/accueil/preciser', quote=True),
        e(prefix + '/api440/m5689/accueil/plan', quote=True), '' if etat['prete'] else ' data-u121-sans-ia',
        (' data-dossier="%s"' % e(str(dossier), quote=True)) if dossier else '', e(aide), b.TEXTE_MAX,
        e('Décrivez le travail à confier…', quote=True), '' if etat['prete'] else ' aria-invalid="false"', e('Confier'),
        '<button type="button" class="ax-btn ghost u121-resumer" data-u121-resumer aria-pressed="false" aria-describedby="u121-lecture">%s</button>' % e('Me résumer ma journée'),
        statut)


def _progres121(desk, prefix, owner):
    """5.6.121 (lot SVB, SV5) : « Vos corrections ont baissé de … % depuis le … » — seulement avec assez de données et une baisse ; sinon rien."""
    try:
        from .preferences_web56121 import progres_ligne_html
        return progres_ligne_html(desk, prefix, owner)
    except Exception:   # noqa: BLE001
        return ''


def situation_ligne(desk, owner, role):
    """La Situation du cabinet en une ligne de compteurs (mêmes nombres que le bloc ; détail dans « Tout voir »). Confrère désigné ou panne : ''."""
    try:
        from . import situation56120 as ab
        from .situation_web56120 import TITRES_COURTS
        a = ab.acteur_de((owner, role))
        if ab.est_confrere(desk.c['state_dir'], a.compte):
            return ''
        sit = _memo(('situation56120.situation', str(desk.c.get('state_dir', '')), str(owner), str(role)), lambda: ab.situation(desk, a))
    except Exception:   # noqa: BLE001 — Aujourd'hui s'affiche toujours
        import logging
        logging.getLogger(__name__).exception('aujourdhui56121 : situation')
        return ''
    parts = ['<span class="u121-compteur" data-u121-rubrique="%s" title="%s"><strong>%d</strong> %s</span>' % (
        e(x['cle'], quote=True), e(x['titre'], quote=True), x['nombre'], e(TITRES_COURTS.get(x['cle'], x['titre']))) for x in sit['rubriques']]
    if sit.get('a_verifier'):
        parts.append('<span class="u121-compteur u121-a-verifier">À vérifier : %d</span>' % sit['a_verifier'])
    return '<p class="u121-situation" aria-label="Situation du cabinet"><span class="u121-situation-titre">Situation du cabinet</span>%s</p>' % (
        '<span class="u121-sep" aria-hidden="true"> · </span>'.join(parts))


# ------------------------------------------------------------------------------------------------ bouton de présentation
def bascule_html(prefix, actuelle):
    """Bouton dédié, toujours visible : « Affichage complet » en Essentiel, « Essentiel » dans la présentation complète. Sans script, le lien
    montre l'autre présentation pour cet affichage ; avec le script, le choix est d'abord enregistré pour la personne."""
    cible = 'complet' if actuelle == 'essentiel' else 'essentiel'
    libelle = 'Affichage complet' if cible == 'complet' else 'Essentiel'
    aide = ('Afficher tous les blocs d’Aujourd’hui (choix mémorisé pour vous)' if cible == 'complet' else
            'Revenir à la présentation simple d’Aujourd’hui (choix mémorisé pour vous)')
    return ('<a class="ax-btn ghost u121-bascule" href="%s" data-u121-bascule="%s" data-url="%s" title="%s">%s</a>') % (
        e(prefix + '/aujourdhui?' + urlencode({PARAMETRE: cible}), quote=True), cible, e(prefix + '/api440/m5689/accueil/presentation', quote=True),
        e(aide, quote=True), e(libelle))


def textes_html():
    return ''.join('<span hidden data-u121-texte="%s">%s</span>' % (k, e(v)) for k, v in TEXTES_SCRIPT)


def script_html(prefix):
    return '<script defer src="%s"></script>' % e(prefix + '/static/' + SCRIPT, quote=True)


# ------------------------------------------------------------------------------------------------ page
def surveillance132(desk, prefix, owner, role):
    """Réutiliser le classement autorisé de la page, sans dévoiler d'autres dossiers."""
    liste, complet = actions(desk, prefix, owner, role)
    a_suivre = [x for x in liste if x.get("categorie") in ("evenement", "echeance")]
    out = ['<details class="u121-surveiller"><summary>À surveiller · %d</summary>' % len(a_suivre)]
    if not complet:
        out.append(_panne())
    if a_suivre:
        out.append('<ul class="u121-lignes">' + ''.join(
            _element(a, a.get("objet") or a.get("dossier") or "Agenda", a.get("raison") or a.get("dossier") or "")
            for a in a_suivre[:8]) + '</ul>')
    if len(a_suivre) > 8:
        out.append(_suite(len(a_suivre), 8))
    out.append('<a class="ax-btn ghost" href="%s">Plan des dossiers</a> ' % e(prefix + "/conduite", quote=True))   # 5.6.134 (lot AZ)
    if role == "administrateur":
        for vue, label in (("suivi", "Pièces et projets à revoir"), ("mission", "Préparer une mission"), ("depart", "Configurer le cabinet en six étapes")):
            url = prefix + "/modele-cabinet?" + urlencode({"vue": "cabinet132", "section": vue})
            out.append('<a class="ax-btn ghost" href="%s">%s</a> ' % (e(url, quote=True), e(label)))
    return "".join(out) + "</details>"


def barre132():
    onglets = (("briefing","Briefing quotidien"), ("tri","Tri des courriels"), ("bilan","Bilan hebdomadaire"))
    return ('<nav class="u121-raccourcis" aria-label="Raccourcis du jour" data-jour132>'
            + " ".join('<button type="button" class="ax-btn ghost" data-tab-open="%s" aria-haspopup="dialog">%s</button>' % o for o in onglets)
            + ' <a href="#c5614-routines" class="ax-btn ghost" data-routines132>Routines | Agents IA</a></nav>')


def essentiel_html(desk, prefix, owner, role, avatar, raccourcis=""):
    """En-tête (titre, bouton de présentation), accueil (avatar, phrase, champ « Confiez un travail », « Me résumer ma journée »), ligne
    « Ma journée », trois listes (À décider · À relire · Terminé), ligne de la situation et « Tout voir ». ``avatar`` : carte de l'avatar
    déjà rendue (``avatar_accueil56120``) ou ''."""
    from .conduite_web134 import a_regler_html   # 5.6.134 (lot AZ) : base de la conduite encore à choisir
    from . import bureau56121
    from .accueil_web5696 import _masques
    r = resume(desk, prefix, owner, role)
    try:
        r['termines'] = bureau56121.termines(desk, prefix, owner, role, _masques(desk, owner, role))
    except Exception:   # noqa: BLE001 — la panne est dite dans la liste, jamais un zéro
        import logging
        logging.getLogger(__name__).exception('aujourdhui56121 : terminés')
        r['termines'] = ([], False)
    r['en_preparation'] = bureau56121.en_preparation(desk, owner)
    morceaux = morceaux_phrase(desk, owner, r)
    rdv = rendez_vous(desk, owner, role, r)
    cartes = carte_decider(prefix, r) + carte_relire(prefix, owner, r) + carte_termine(prefix, r)
    # v56121-entree.js : sans « defer », AVANT les cartes : la marque de première ouverture est posée avant leur premier affichage (aucun saut)
    return ('<section class="u121" id="u121" aria-labelledby="u121-titre" data-u121><script src="%s"></script>'
            '<header class="u121-tete"><h1 id="u121-titre">Aujourd’hui</h1>%s</header>'
            '<div class="u121-accueil%s">%s<div class="u121-dire">'
            '<p class="u121-phrase" id="u121-phrase" data-u121-phrase data-u121-dire>%s</p>%s</div></div>'
            '%s<div class="u121-cartes">%s</div><section hidden data-revue122-accueil="%s" class="ax-card v122-accueil"></section>%s'
            '<p class="u121-plus"><a class="ax-btn ghost u121-tout" href="%s" data-u121-tout aria-controls="u121-reste" aria-expanded="false">Tout voir</a>'
            '<span class="u121-plus-aide">Actuellement, routines, travail préparé, agenda, veille, liste du jour et tableau détaillé</span></p>%s</section>') % (
        e(prefix + '/static/' + ENTREE, quote=True), bascule_html(prefix, 'essentiel'), '' if avatar else ' u121-sans-avatar', avatar, phrase_html(morceaux),
        confier_html(desk, prefix), raccourcis + ligne_journee(prefix, r, rdv), cartes, e(prefix + '/api440/m56122/scinde/', quote=True),
        a_regler_html(desk, prefix, role) + situation_ligne(desk, owner, role) + surveillance132(desk, prefix, owner, role) + _progres121(desk, prefix, owner), e(prefix + '/aujourdhui?' + urlencode({PARAMETRE: 'complet'}), quote=True), textes_html())
