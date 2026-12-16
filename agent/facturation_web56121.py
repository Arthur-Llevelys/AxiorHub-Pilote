"""5.6.121 (lot FA) : écrans et routes de la facturation proposée.

- Onglet **« Facturation »** de la fiche du dossier (``onglet_html``) : cartes « Facture prête à relire », en-tête lu de la convention (chaque
  valeur avec sa source), tableau des éléments (filtres non facturés / facturés / tous, période ; totaux par catégorie), gestes Ajuster,
  Préparer la facture, Préparer une demande de provision, Fiche de pré-facturation (aperçu imprimable à relire), diligences du barème,
  chronomètre, réglages de facturation du dossier.
- **Paramètres › Cabinet › Barème des diligences** (``section_bareme_html``).
- **Facturation › Pilotage** (``pilotage_html``) : tableau de bord (FA11, définitions affichées), trésorerie par dossier, relevés bancaires
  CSV et OFX avec rapprochement proposé puis validé (FA12).

Routes ``/api440/m5653/fa56121/…`` (servies par ``web5653``) : les droits sont relus par les services (« facturation », « voir les
honoraires », « réglages » ; ajuster et valider : avocat ou administrateur), 404 neutre pour un dossier réservé.
"""
from contextvars import ContextVar
import functools
from html import escape as e
import json
import secrets
from urllib.parse import urlencode

from .common import Stop
from . import facturation56121 as FA

LECTURE = ('fa56121/elements', 'fa56121/entete', 'fa56121/propositions', 'fa56121/bareme', 'fa56121/chiffrer', 'fa56121/tableau', 'fa56121/banque/propositions',
           'fa56121/tresorerie', 'fa56121/prefacturation', 'fa56121/hors-perimetre', 'fa56121/classements', 'fa56121/groupe')
ECRITURE = {'fa56121/ajuster', 'fa56121/ajustement/annuler', 'fa56121/preparer', 'fa56121/provision', 'fa56121/proposition/preparer', 'fa56121/proposition/ecarter',
            'fa56121/reglages', 'fa56121/diligence', 'fa56121/diligences/proposer', 'fa56121/bareme', 'fa56121/chrono/demarrer', 'fa56121/chrono/arreter',
            'fa56121/banque/importer', 'fa56121/banque/valider', 'fa56121/banque/ignorer', 'fa56121/pennylane/lier', 'fa56121/pennylane/lire',
            'fa56121/relance/suspendre', 'fa56121/suspension/lever', 'fa56121/hp/avenant', 'fa56121/hp/enregistrer', 'fa56121/hp/ecarter',
            'fa56121/courriel/classer', 'fa56121/courriel/confirmer', 'fa56121/courriel/ecarter', 'fa56121/groupe/preparer', 'fa56121/groupe/regler',
            'fa56121/taux-bce', 'fa56121/facture/infos', 'fa56121/recouvrement'}


def allowed(role, route):
    return role in ('administrateur', 'avocat', 'assistant') and (route in LECTURE or route in ECRITURE)


def api(desk, owner, role, route, method, args, data):
    """Point d'entrée des routes ``fa56121/…`` (appelé par ``web5653._api``)."""
    from . import banque56121 as B
    acteur = (owner, role)
    if method == 'GET':
        mid = str(args.get('dossier') or '')
        if route == 'fa56121/elements':
            return FA.elements(desk, acteur, mid, str(args.get('filtre') or 'non_factures'), str(args.get('du') or ''), str(args.get('au') or ''))
        if route == 'fa56121/entete':
            return FA.entete(desk, acteur, mid)
        if route == 'fa56121/propositions':
            return {'propositions': FA.propositions(desk, acteur, mid or None)}
        if route == 'fa56121/bareme':
            return FA.bareme(desk)
        if route == 'fa56121/chiffrer':
            minutes = int(args['minutes']) if str(args.get('minutes') or '').isdigit() else None
            return FA.chiffrer_diligence(desk, mid, str(args.get('ligne') or ''), minutes, str(args.get('intervenant') or ''))
        if route == 'fa56121/tableau':
            return FA.tableau_de_bord(desk, acteur, str(args.get('du') or ''), str(args.get('au') or ''))
        if route == 'fa56121/banque/propositions':
            return {'propositions': B.propositions(desk, acteur)}
        if route == 'fa56121/tresorerie':
            return B.tresorerie(desk, acteur)
        if route == 'fa56121/prefacturation':
            return FA.fiche_prefacturation(desk, acteur, mid)
        if route == 'fa56121/hors-perimetre':
            return {'signaux': FA.hors_perimetre(desk, acteur, mid)}
        if route == 'fa56121/classements':
            return {'classements': FA.classements(desk, acteur, mid)}
        if route == 'fa56121/groupe':
            return FA.groupe(desk, acteur, str(args.get('id') or ''))
        raise Stop('methode_refusee')
    mid = str(data.get('dossier') or '')
    if route == 'fa56121/ajuster':
        return FA.ajuster(desk, acteur, mid, data)
    if route == 'fa56121/ajustement/annuler':
        return FA.annuler_ajustement(desk, acteur, mid, data)
    if route == 'fa56121/preparer':
        ids = [k[3:] for k, v in data.items() if str(k).startswith('el_') and v in (True, 'true', 'on', '1')]
        return FA.preparer_facture(desk, acteur, mid, {'elements': ids} if ids else {'elements': ['__aucun__']} if data.get('selection') else {})
    if route == 'fa56121/provision':
        return FA.preparer_provision(desk, acteur, mid, data)
    if route == 'fa56121/proposition/preparer':
        return FA.preparer_proposition(desk, acteur, data)
    if route == 'fa56121/proposition/ecarter':
        return FA.ecarter_proposition(desk, acteur, data)
    if route == 'fa56121/reglages':
        return FA.enregistrer_reglages_dossier(desk, acteur, mid, data)
    if route == 'fa56121/diligence':
        return FA.ajouter_diligence(desk, acteur, mid, data)
    if route == 'fa56121/diligences/proposer':
        return FA.proposer_diligences(desk, acteur, mid)
    if route == 'fa56121/bareme':
        return FA.enregistrer_bareme(desk, acteur, data)
    if route == 'fa56121/chrono/demarrer':
        return FA.chrono_demarrer(desk, acteur, mid, data)
    if route == 'fa56121/chrono/arreter':
        return FA.chrono_arreter(desk, acteur, data)
    if route == 'fa56121/banque/importer':
        return B.importer(desk, acteur, data)
    if route == 'fa56121/banque/valider':
        if data.get('cible'):                                  # choix parmi plusieurs factures possibles : « source|identifiant »
            source, _, facture = str(data['cible']).partition('|')
            data = dict(data, source=source, facture=facture)
        return B.valider(desk, acteur, data)
    if route == 'fa56121/banque/ignorer':
        return B.ignorer(desk, acteur, data)
    if route == 'fa56121/pennylane/lier':
        return FA.lier_pennylane(desk, acteur, data)
    if route == 'fa56121/pennylane/lire':
        return FA.lire_pennylane(desk, acteur, str(data.get('document') or ''))
    if route == 'fa56121/relance/suspendre':
        return FA.suspendre_relance(desk, acteur, data)
    if route == 'fa56121/suspension/lever':
        return FA.lever_suspension(desk, acteur, data)
    if route == 'fa56121/hp/avenant':
        return FA.proposer_avenant(desk, acteur, data)
    if route == 'fa56121/hp/enregistrer':
        return FA.enregistrer_avenant(desk, acteur, data)
    if route == 'fa56121/hp/ecarter':
        return FA.ecarter_hors_perimetre(desk, acteur, data)
    if route == 'fa56121/courriel/classer':
        return FA.classer_courriel(desk, acteur, mid, data) | {'message': 'Courriel classé : proposition à confirmer (aucun effet avant votre confirmation).'}
    if route == 'fa56121/courriel/confirmer':
        return FA.confirmer_classement(desk, acteur, data)
    if route == 'fa56121/courriel/ecarter':
        return FA.ecarter_classement(desk, acteur, data)
    if route == 'fa56121/groupe/preparer':
        ids = [k[4:] for k, v in data.items() if str(k).startswith('dos_') and v in (True, 'true', 'on', '1')]
        return FA.preparer_groupe(desk, acteur, dict(data, dossiers=ids or data.get('dossiers') or []))
    if route == 'fa56121/groupe/regler':
        return FA.repartir_reglement(desk, acteur, data)
    if route == 'fa56121/taux-bce':
        return FA.enregistrer_taux_bce(desk, acteur, data)
    if route == 'fa56121/facture/infos':
        return FA.enregistrer_infos_facture(desk, acteur, data)
    if route == 'fa56121/recouvrement':
        return FA.proposer_action_recouvrement(desk, acteur, data)
    raise Stop('route_inconnue')


# ------------------------------------------------------------------------------------------------ petites aides
def _form(api_, corps, bouton, cls='', confirm='', reload=True, extra=''):
    return ('<form class="m5-form fa121-form %s" data-api="m5653/%s"%s%s>%s<div class="fa121-actions"><button class="ax-btn" type="submit">%s</button>%s</div>'
            '<p role="status" class="m5-status"></p></form>') % (cls, api_, ' data-reload' if reload else '', (' data-confirm="%s"' % e(confirm, quote=True)) if confirm else '',
                                                               corps, e(bouton), extra)


def _cache(**kw):
    return ''.join('<input type="hidden" name="%s" value="%s">' % (e(k), e(str(v), quote=True)) for k, v in kw.items())


# 5.6.121 (lot QC) : devise et mention de taxes du profil du CABINET (la devise et les taxes des documents suivent le droit du cabinet,
# ``facturation5653._regime_ca``). « € HT » et « TTC » pour le droit français SEULEMENT ; pour tout autre droit : devise du profil
# (``profil56120.devise`` et ``locale`` : CAD et fr-CA au Québec), « avant taxes » et « taxes incluses ». Les libellés des écrans portent des
# jetons (⟦HT⟧, ⟦TTC⟧, ⟦UNITE⟧, ⟦MONNAIE⟧) remplacés à la sortie de chaque écran public.
UNITE_FR = {'droit': 'FR', 'fr': True, 'devise': 'EUR', 'locale': 'fr-FR', 'HT': 'HT', 'TTC': 'TTC', 'UNITE': '€ HT', 'MONNAIE': 'euros HT', 'taxes': ''}
NOMS_DEVISES = {'CAD': 'dollars', 'USD': 'dollars américains', 'EUR': 'euros', 'GBP': 'livres sterling'}
SYMBOLES = {'CAD': '$', 'USD': '$ US', 'EUR': '€', 'GBP': '£'}
_UNITE = ContextVar('axiorhub_unite_fa56121', default=None)


def unite(desk):
    """Devise et mention de taxes du profil du cabinet ; ne lève jamais (panne : droit français, écran d'avant)."""
    try:
        from .vocabulaire_qc56120 import droit_retenu
        droit = droit_retenu(desk)
    except Exception:   # noqa: BLE001
        droit = 'FR'
    if droit == 'FR':
        return dict(UNITE_FR)
    try:
        from . import profil56120 as P
        from .juridiction56120 import profil_du_droit
        devise, locale, taxes = P.devise(desk), P.locale(desk), profil_du_droit(droit).get('taxes_libelle') or ''
        from . import fiscal_pack56121 as fpack
        if fpack.est_pack(desk):                               # 5.6.121 (lot PF) : taxe du pack (non relue) ou du cabinet, jamais celle d'un autre droit
            taxes = fpack.libelle_taxe(fpack.taxe_cabinet(desk))
    except Exception:   # noqa: BLE001
        devise, locale, taxes = 'EUR', 'fr-FR', ''
    devise = str(devise or 'EUR').upper()
    return {'droit': droit, 'fr': False, 'devise': devise, 'locale': locale, 'HT': 'avant taxes', 'TTC': 'taxes incluses',
            'UNITE': '%s, avant taxes' % SYMBOLES.get(devise, devise), 'MONNAIE': '%s, avant taxes' % NOMS_DEVISES.get(devise, devise), 'taxes': taxes}


def _u():
    return _UNITE.get() or UNITE_FR


def _libelles(html):
    """Remplace les jetons de libellé par ceux du profil courant (droit français par défaut)."""
    if not isinstance(html, str) or '⟦' not in html:
        return html
    u = _u()
    for k in ('HT', 'TTC', 'UNITE', 'MONNAIE'):
        html = html.replace('⟦%s⟧' % k, u[k])
    return html


def _avec_unite(fn):
    """Écran public : pose la devise du cabinet pour la durée du rendu, puis remplace les jetons de libellé."""
    @functools.wraps(fn)
    def rendu(desk, *a, **kw):
        jeton = _UNITE.set(unite(desk)) if _UNITE.get() is None else None
        try:
            return _libelles(fn(desk, *a, **kw))
        finally:
            if jeton is not None:
                _UNITE.reset(jeton)
    return rendu


def _m(cents):
    if cents is None:
        return '—'
    u = _u()
    if u['fr']:
        return FA.fmt(cents)
    from .identites56120 import montant
    return montant(int(cents or 0), u['devise'], u['locale'])


def _source(texte):
    return '<small class="fa121-source">%s</small>' % e(texte)


# ------------------------------------------------------------------------------------------------ cartes « Facture prête à relire »
def carte_html(c, prefix, avec_dossier=False):
    return _libelles(_carte_html(c, prefix, avec_dossier))


def _carte_html(c, prefix, avec_dossier=False):
    els = ''.join('<li><span>%s%s</span> <span class="fa121-num">%s</span></li>' % (e(x['libelle'] or '—'), ' <em>(ajusté)</em>' if x.get('ajuste') else '',
                                                                                 e(_m(x['montant_cents']))) for x in c['elements'][:12])
    if len(c['elements']) > 12:
        els += '<li class="ax-muted">… et %d autre(s) élément(s)</li>' % (len(c['elements']) - 12)
    infos = []
    if c['provision_cents'] is not None:
        infos.append('Provision proposée : <strong>%s ⟦HT⟧</strong>' % e(_m(c['provision_cents'])))
    else:
        infos.append('Total proposé : <strong>%s ⟦HT⟧</strong>' % e(_m(c['total_ht_cents'])))
    if c['provisions_a_imputer']:
        infos.append('Provisions à imputer : %s' % e(', '.join('%s (%s ⟦TTC⟧)' % (p['numero'], _m(p['imputable_ttc_cents'])) for p in c['provisions_a_imputer'])))
    if c['solde_connu_cents'] is not None:
        infos.append('Reste dû sur le dossier : %s' % e(_m(c['solde_connu_cents'])))
    if c['ecart_budget_cents'] is not None:
        infos.append('Écart avec le budget : %s%s' % ('+' if c['ecart_budget_cents'] > 0 else '', e(_m(c['ecart_budget_cents']))))
    lien = ('<p><a href="%s">Ouvrir le dossier</a></p>' % e(prefix + '/dossier?' + urlencode({'id': c['matter'], 'vue': 'facturation'}), quote=True)) if avec_dossier else ''
    gestes = (_form('fa56121/proposition/preparer', _cache(id=c['id']), 'Préparer le brouillon' if c['provision_cents'] is None else 'Préparer la demande de provision',
                    cls='fa121-inline') +
              _form('fa56121/proposition/ecarter', _cache(id=c['id']) + '<label class="fa121-motif">Motif (facultatif)<input name="motif" maxlength="200"></label>',
                    'Écarter', cls='fa121-inline ghost'))
    return ('<article class="fa121-carte" data-fa121-proposition="%s" data-fa121-declencheur="%s"><header><h3>Facture prête à relire</h3><span class="fa121-badge">%s</span>'
            '</header><p class="fa121-motif-texte">%s</p><p class="fa121-libelle">Libellé proposé : %s</p><ul class="fa121-liste">%s</ul><p class="fa121-infos">%s</p>'
            '<p class="ax-muted">%s</p>%s<div class="fa121-gestes">%s</div></article>') % (
        e(c['id'], quote=True), e(c['declencheur'], quote=True), e(c['declencheur_libelle']), e(c['motif']), e(c['libelle_propose']), els, ' · '.join(infos),
        e(c['note']), lien, gestes)


def cartes_situation_html(desk, acteur, prefix):
    """Bloc « Factures prêtes à relire » de la Situation du cabinet (vide si aucune, ou sans droit de voir les honoraires)."""
    cartes = FA.factures_pretes(desk, acteur)
    if not cartes:
        return ''
    return '<section class="fa121-situation" aria-labelledby="fa121-sit-t"><h2 id="fa121-sit-t">Factures prêtes à relire (%d)</h2>%s</section>' % (
        len(cartes), ''.join(carte_html(c, prefix, True) for c in cartes[:6]))


# ------------------------------------------------------------------------------------------------ onglet Facturation du dossier
def onglet_html(desk, auth, prefix, m, args):
    from .i18n5631 import role as _role
    owner = str(auth.get('owner') or 'cabinet')
    acteur = (owner, _role() or 'avocat')
    mid = str(m['id'])
    if args.get('fiche'):
        return fiche_html(desk, acteur, prefix, mid)
    filtre = str(args.get('filtre') or 'non_factures')
    if filtre not in ('non_factures', 'factures', 'tous'):
        filtre = 'non_factures'
    du, au = str(args.get('du') or '')[:10], str(args.get('au') or '')[:10]
    try:
        cartes = FA.propositions(desk, acteur, mid)
    except Stop:
        cartes = []
    ent = FA.entete(desk, acteur, mid)
    el = FA.elements(desk, acteur, mid, filtre, du, au)
    out = '<div class="fa121" data-fa121-dossier="%s">' % e(mid, quote=True)
    if cartes:
        out += '<section class="fa121-propositions" aria-label="Propositions de facture">%s</section>' % ''.join(carte_html(c, prefix) for c in cartes)
    out += _entete_html(ent)
    out += _elements_html(prefix, mid, el, filtre, du, au)
    out += _hors_perimetre_html(desk, acteur, mid)
    out += _gestes_html(desk, acteur, prefix, mid, el, ent)
    out += _echanges_html(desk, acteur, mid)
    out += _diligences_html(desk, acteur, mid)
    out += _chrono_html(desk, acteur, mid)
    out += _reglages_html(mid, ent['reglages'])
    out += '</div>'
    return out


def _entete_html(ent):
    def ligne(titre, valeur, source):
        return '<div class="fa121-champ"><dt>%s</dt><dd>%s %s</dd></div>' % (e(titre), e(valeur), _source(source))
    modes = ''.join('<div class="fa121-champ"><dt>Mode</dt><dd>%s %s</dd></div>' % (e(x['valeur']), _source(x['source'])) for x in ent['mode'])
    taux = ''.join('<div class="fa121-champ"><dt>Taux — %s</dt><dd>%s ⟦HT⟧ %s</dd></div>' % (
        e(t['intervenant']), e(_m(t['taux_cents']) if t.get('taux_cents') is not None else t['taux']), _source(t['source'])) for t in ent['taux'])
    return ('<section class="fa121-entete" aria-labelledby="fa121-entete-t"><h2 id="fa121-entete-t">Convention et conditions</h2><dl class="fa121-dl">%s%s%s%s%s%s%s'
            '</dl></section>') % (
        modes, taux, ligne('Périodicité', ent['periodicite']['valeur'], ent['periodicite']['source']),
        ligne('Prochaine facture', ent['prochaine_facture']['valeur'], ent['prochaine_facture']['source']),
        ligne('Échéance', ent['echeance']['valeur'], ent['echeance']['source']), ligne('TVA' if _u()['fr'] else 'Taxes', ent['tva']['valeur'], ent['tva']['source']),
        ligne('Compte client', ent['client']['valeur'], ent['client']['source']))


def _elements_html(prefix, mid, el, filtre, du, au):
    filtres = ''.join('<option value="%s"%s>%s</option>' % (k, ' selected' if k == filtre else '', e(v)) for k, v in (
        ('non_factures', 'Non facturés'), ('factures', 'Facturés'), ('tous', 'Tous')))
    form_filtre = ('<form class="fa121-filtres" method="get" action="%s"><input type="hidden" name="id" value="%s"><input type="hidden" name="vue" value="facturation">'
                   '<label>Éléments<select name="filtre">%s</select></label><label>Du<input type="date" name="du" value="%s"></label><label>Au<input type="date" name="au" '
                   'value="%s"></label><button class="ax-btn ghost" type="submit">Filtrer</button></form>') % (
        e(prefix + '/dossier', quote=True), e(mid, quote=True), filtres, e(du, quote=True), e(au, quote=True))
    rangs = ''
    for l in el['lignes']:
        ajuster = ''
        if l['etat'] == 'valide' and l['kind'] in ('temps', 'frais', 'jalon'):
            formes = '<option value="montant">Montant (⟦UNITE⟧)</option><option value="pourcentage">Pourcentage</option>' + (
                '<option value="duree">Durée facturée (minutes)</option>' if l['kind'] == 'temps' else '')
            ajuster = ('<details class="fa121-ajuster"><summary>Ajuster</summary>%s</details>' % _form(
                'fa56121/ajuster', _cache(dossier=mid, kind=l['kind'], element=l['id']) +
                '<label>Sens<select name="sens"><option value="reduction">Réduction</option><option value="majoration">Majoration</option></select></label>'
                '<label>Forme<select name="forme">%s</select></label><label>Valeur<input name="valeur" required inputmode="decimal"></label>'
                '<label>Motif (conservé)<input name="motif" required maxlength="300"></label>' % formes, 'Appliquer l’ajustement'))
        if l.get('ajustement'):
            x = l['ajustement']
            ajuster += '<p class="fa121-ajuste">%s : %s → %s (%s)%s</p>' % (
                'Réduction' if x['sens'] == 'reduction' else 'Majoration', e(_m(x['base_cents'])), e(_m(x['montant_cents'])), e(x['motif']),
                _form('fa56121/ajustement/annuler', _cache(dossier=mid, id=x['id']), 'Annuler', cls='fa121-inline ghost') if l['etat'] == 'valide' else '')
        doc = (' <a href="%s">%s</a>' % (e(prefix + '/facturation?' + urlencode({'document': l['document']}), quote=True), e(l['numero'] or 'brouillon'))) if l['document'] else ''
        rangs += ('<tr data-fa121-element="%s" data-fa121-etat="%s"><td>%s</td><td>%s</td><td>%s<br>%s</td><td class="num">%s</td><td class="num">%s</td>'
                  '<td class="num">%s%s</td><td>%s</td><td><span class="fa121-etat fa121-etat-%s">%s</span>%s</td><td>%s</td></tr>') % (
            e(l['id'], quote=True), e(l['etat'], quote=True), e(l['jour'] or '—'), e(l['intervenant']), e(l['diligence'] or '—'), _source(l['source']),
            e(FA.fmt_duree(l['minutes']) if l['minutes'] is not None else '—'), e(FA.fmt_duree(l['minutes_facturees']) if l['minutes_facturees'] is not None else '—'),
            e(_m(l['montant_cents'])), ' <small>(estimation)</small>' if l['etat'] == 'propose' else '', e(FA.CATEGORIES.get(l['categorie'], l['categorie'])),
            e(l['etat'], quote=True), e(FA.ETATS_ELEMENT.get(l['etat'], l['etat'])), doc, ajuster)
    totaux = ''.join('<li><span>%s</span> <strong>%s ⟦HT⟧</strong></li>' % (e(FA.CATEGORIES[k]), e(_m(v))) for k, v in el['totaux'].items() if v)
    return ('<section class="fa121-elements" aria-labelledby="fa121-el-t"><h2 id="fa121-el-t">Éléments à facturer</h2>%s<div class="fa121-defile"><table class="b53-table '
            'fa121-table"><thead><tr><th scope="col">Date</th><th scope="col">Intervenant</th><th scope="col">Diligence</th><th scope="col">Durée passée</th>'
            '<th scope="col">Durée facturée</th><th scope="col">Montant ⟦HT⟧</th><th scope="col">Catégorie</th><th scope="col">État</th><th scope="col">Ajuster</th></tr>'
            '</thead><tbody>%s</tbody></table></div><ul class="fa121-totaux" data-fa121-total="%d">%s<li class="fa121-total"><span>Total</span> <strong>%s ⟦HT⟧</strong>'
            '</li></ul><p class="ax-muted">%s%s</p></section>') % (
        form_filtre, rangs or '<tr><td colspan="9">Aucun élément pour ce filtre.</td></tr>', el['total_cents'], totaux, e(_m(el['total_cents'])), e(el['definition']),
        (' Estimations non comptées : %s ⟦HT⟧.' % _m(el['estimations_cents'])) if el['estimations_cents'] else '')


def _hors_perimetre_html(desk, acteur, mid):
    """FA3 : ce qui dépasse la convention, sur quelle source ; « Proposer un avenant » (projet à relire, jamais envoyé) ou « Dans le périmètre »."""
    try:
        signaux = FA.hors_perimetre(desk, acteur, mid)
    except Stop:
        return ''
    if not signaux:
        return ''
    cartes = ''
    for h in signaux:
        if h['etat'] == 'avenant_prepare':
            geste = _form('fa56121/hp/enregistrer', _cache(id=h['id']) + '<label>Projet d’avenant et courrier (à relire, non envoyé)<textarea name="avenant" rows="14" '
                          'data-fa121-avenant>%s</textarea></label>' % e(h['avenant']), 'Enregistrer le projet')
        else:
            geste = _form('fa56121/hp/avenant', _cache(id=h['id']), 'Proposer un avenant', cls='fa121-inline')
        geste += _form('fa56121/hp/ecarter', _cache(id=h['id']) + '<label class="fa121-motif">Motif (facultatif)<input name="motif" maxlength="300"></label>',
                       'Dans le périmètre', cls='fa121-inline ghost')
        cartes += ('<article class="fa121-carte fa121-hp" data-fa121-hp="%s" data-fa121-hp-etat="%s"><header><h3>Hors du périmètre de la convention</h3><span class="fa121-badge">'
                   '%s</span></header><p><strong>%s</strong></p><p>%s</p>%s<p class="ax-muted">Jamais facturé d’office : il n’entre dans aucune proposition tant que '
                   'vous n’avez pas tranché.</p><div class="fa121-gestes">%s</div></article>') % (
            e(h['id'], quote=True), e(h['etat'], quote=True), e(FA.ETATS_HP.get(h['etat'], h['etat'])), e(h['libelle']), e(h['motif']),
            _source('Source : ' + (h['source_texte'] or h['source_kind'])), geste)
    return '<section class="fa121-propositions fa121-hors-perimetre" aria-label="Hors du périmètre de la convention">%s</section>' % cartes


def _echanges_html(desk, acteur, mid):
    """FA4 : courriels du client classés (modèle local, repli par règles) ; chaque classement est une proposition avec sa phrase source."""
    try:
        props = FA.classements(desk, acteur, mid)
    except Stop:
        return ''
    from . import facturation5653 as F
    factures = [r for r in desk.db.execute("SELECT id, number FROM b53_documents WHERE matter=? AND kind='facture' AND number IS NOT NULL ORDER BY issue_date DESC",
                                           (mid,))]
    opts = ''.join('<option value="%s">%s</option>' % (e(r['id'], quote=True), e(r['number'])) for r in factures)
    cartes = ''
    for c in props:
        cats = ''.join('<option value="%s"%s>%s</option>' % (k, ' selected' if k == c['categorie'] else '', e(v)) for k, v in FA.CATEGORIES_COURRIEL.items())
        corps = (_cache(id=c['id']) + '<label>Catégorie<select name="categorie">%s</select></label><label>Facture concernée (promesse, contestation)<select '
                 'name="facture"><option value="">—</option>%s</select></label><label>Date promise<input type="date" name="date" value="%s"></label>') % (
            cats, opts, e(c['date_promesse'], quote=True))
        cartes += ('<article class="fa121-classement" data-fa121-classement="%s" data-fa121-categorie="%s"><p><strong>%s</strong> <span class="fa121-badge">%s</span></p>'
                   '<blockquote class="fa121-phrase">« %s »</blockquote>%s<div class="fa121-gestes">%s%s</div></article>') % (
            e(c['id'], quote=True), e(c['categorie'], quote=True), e(FA.CATEGORIES_COURRIEL.get(c['categorie'], c['categorie'])),
            e('modèle local' if c['origine'] == 'modele_local' else 'règles du code'), e(c['phrase']), _source('Courriel du %s%s' % (
                c['jour'], (' — ' + c['expediteur']) if c['expediteur'] else '')), _form('fa56121/courriel/confirmer', corps, 'Confirmer', cls='fa121-inline'),
            _form('fa56121/courriel/ecarter', _cache(id=c['id']), 'Écarter', cls='fa121-inline ghost'))
    classer = _form('fa56121/courriel/classer', _cache(dossier=mid) + '<label>Courriel du client (texte)<textarea name="texte" rows="5" maxlength="20000" required>'
                    '</textarea></label><label>Expéditeur (facultatif)<input name="expediteur" maxlength="200"></label><label>Date<input type="date" name="jour"></label>',
                    'Classer le courriel')
    return ('<section class="fa121-echanges" aria-labelledby="fa121-ech-t"><h2 id="fa121-ech-t">Échanges avec le client</h2><p class="ax-muted">Classement par le modèle '
            'local du cabinet (jamais un service externe), ou par les règles du code s’il est indisponible. Chaque classement est une proposition avec sa phrase '
            'source : rien ne change avant votre confirmation. Les correspondances entre confrères ne sont pas classées.</p>%s<details><summary>Classer un courriel'
            '</summary>%s</details></section>') % (cartes or '<p class="ax-muted">Aucun classement à confirmer.</p>', classer)


def _gestes_html(desk, acteur, prefix, mid, el, ent):
    valides = [l for l in el['lignes'] if l['etat'] == 'valide' and l['kind'] in ('temps', 'frais', 'jalon')]
    cases = ''.join('<label class="fa121-case"><input type="checkbox" name="el_%s" checked> %s — %s ⟦HT⟧</label>' % (
        e(l['id'], quote=True), e(l['diligence'] or '—'), e(_m(l['montant_cents']))) for l in valides)
    preparer = _form('fa56121/preparer', _cache(dossier=mid, selection='1') + ('<fieldset class="fa121-cases"><legend>Éléments validés à facturer</legend>%s</fieldset>' % cases
                                                                               if cases else '<p class="ax-muted">Aucun élément validé non facturé.</p>'),
                     'Préparer la facture', cls='fa121-preparer')
    conv = ent.get('convention')
    provision = (_form('fa56121/provision', _cache(dossier=mid) + '<label>Pourcentage de la convention (vide : celui de la convention)<input name="pourcentage" '
                                                                  'inputmode="decimal" maxlength="6"></label>', 'Préparer une demande de provision', cls='fa121-provision')
                 if conv else '<p class="ax-muted">Demande de provision : une convention d’honoraires du dossier est nécessaire.</p>')
    fiche = '<p><a class="ax-btn ghost" href="%s" data-fa121-fiche>Fiche de pré-facturation</a></p>' % e(
        prefix + '/dossier?' + urlencode({'id': mid, 'vue': 'facturation', 'fiche': '1'}), quote=True)
    return ('<section class="fa121-gestes-bloc" aria-labelledby="fa121-g-t"><h2 id="fa121-g-t">Préparer</h2><p class="ax-muted">Un brouillon est préparé dans '
            'Facturation : vous le relisez, l’approuvez et l’émettez vous-même. Rien n’est envoyé.</p><div class="fa121-grille">%s%s</div>%s</section>') % (
        preparer, provision, fiche)


def _diligences_html(desk, acteur, mid):
    b = FA.bareme(desk)
    if not b['lignes']:                                        # 5.6.121 (lot PF, R6) : barème vide (autre droit) : la limite est dite, rien n'est proposé
        from . import fiscal_pack56121 as fpack
        return ('<section class="fa121-diligences" aria-labelledby="fa121-d-t"><h2 id="fa121-d-t">Diligences du barème</h2><p class="ax-muted" data-fp121-catalogue>%s '
                '(Paramètres › Cabinet › Barème des diligences)</p></section>') % e(fpack.CATALOGUE_A_FOURNIR)
    options = ''.join('<option value="%s" data-minutes="%s" data-mode="%s" data-montant="%s">%s — %s%s</option>' % (
        e(l['id'], quote=True), '' if l['minutes'] is None else l['minutes'], e(l['mode'], quote=True), '' if l['montant_cents'] is None else l['montant_cents'],
        e(l['libelle']), e(FA.fmt_duree(l['minutes']) if l['mode'] == 'temps' else _m(l['montant_cents'] or 0)),
        '' if l.get('confirme') else ' (à confirmer)') for l in b['lignes'])
    taux, src = FA.taux_pour(desk, mid, FA._acteur(acteur).compte)   # noqa: SLF001
    corps = (_cache(dossier=mid, cle='fa-dil-' + secrets.token_hex(10)) +
             '<label>Diligence du barème<select name="ligne" required data-fa121-bareme>%s</select></label><label>Durée passée (minutes)<input name="minutes" '
             'inputmode="numeric" data-fa121-minutes></label><label>Montant ⟦HT⟧ (forfait)<input name="montant" inputmode="decimal" data-fa121-montant></label>'
             '<label>Date<input type="date" name="jour"></label><label>Précision (facultatif)<input name="libelle" maxlength="150"></label>') % options
    return ('<section class="fa121-diligences" aria-labelledby="fa121-d-t"><h2 id="fa121-d-t">Diligences du barème</h2><p class="ax-muted">Durée et montant proposés par '
            'le barème du cabinet ; ajustez-les avant d’ajouter. Taux appliqué : %s ⟦HT⟧ (%s).%s</p>%s%s</section>') % (
        e(_m(taux)), e(src), '' if b['confirme'] else ' Barème non encore confirmé par le cabinet (Paramètres › Cabinet).',
        _form('fa56121/diligence', corps, 'Ajouter la diligence'),
        _form('fa56121/diligences/proposer', _cache(dossier=mid), 'Rattacher les livrables et rendez-vous au barème', cls='ghost'))


def _chrono_html(desk, acteur, mid):
    c = FA.chrono_en_cours(desk, acteur)
    if c and c['matter'] == mid:
        corps = _form('fa56121/chrono/arreter', _cache(dossier=mid) + '<label>Travail effectué<input name="libelle" maxlength="150" value="%s"></label>' % e(
            c['libelle'], quote=True), 'Arrêter')
        etat = '<p class="fa121-chrono-en-cours" role="status">Chronomètre en cours depuis %s (UTC).</p>' % e(c['debut'][11:16])
    elif c:
        corps, etat = '', '<p class="ax-muted">Un chronomètre est en cours sur un autre dossier : arrêtez-le d’abord.</p>'
    else:
        corps = _form('fa56121/chrono/demarrer', _cache(dossier=mid) + '<label>Travail (facultatif)<input name="libelle" maxlength="150"></label>', 'Démarrer')
        etat = ''
    return ('<section class="fa121-chrono" aria-labelledby="fa121-c-t"><h2 id="fa121-c-t">Chronomètre de facturation</h2><p class="ax-muted">À l’arrêt, la durée mesurée '
            'devient une diligence proposée dans la préfacturation, à valider.</p>%s%s</section>') % (etat, corps)


def _reglages_html(mid, r):
    def coche(nom, libelle):
        return '<label class="fa121-case"><input type="checkbox" name="%s"%s> %s</label>' % (nom, ' checked' if r.get(nom) else '', e(libelle))
    corps = (_cache(dossier=mid) + coche('mensuel', 'Proposer une facture chaque mois') + coche('a_la_remise', 'Proposer une facture à la remise d’un livrable ou à un jalon')
             + coche('provision_avant_audience', 'Proposer une provision avant une audience (si la convention la prévoit)') +
             '<label>Seuil en heures (0 : aucun)<input name="seuil_heures" inputmode="decimal" value="%s"></label><label>Seuil en ⟦MONNAIE⟧ (vide : aucun)<input '
             'name="seuil_montant" inputmode="decimal" value="%s"></label><label>Honoraire de résultat prévu (description)<input name="resultat" maxlength="300" '
             'value="%s"></label><label>Taux d’intérêt de retard convenu (%%, vide : taux légal ou réglementaire)<input name="taux_interets" inputmode="decimal" '
             'value="%s"></label>') % (
        e(str(round(r['seuil_minutes'] / 60, 2)) if r['seuil_minutes'] else '0', quote=True), e(str(r['seuil_cents'] / 100) if r['seuil_cents'] else '', quote=True),
        e(r.get('resultat') or '', quote=True), e(r.get('taux_interets') or '', quote=True))
    choix = ''.join('<option value="%s"%s>%s</option>' % (k, ' selected' if (r.get('marche_public') or '') == k else '', e(v)) for k, v in (
        ('', 'Inconnu'), ('oui', 'Oui'), ('non', 'Non')))
    delais = '<option value="0">Délai du marché non saisi (30 jours par défaut, à vérifier selon l’acheteur)</option>' + ''.join(
        '<option value="%d"%s>%s</option>' % (k, ' selected' if int(r.get('delai_marche') or 0) == k else '', e(v)) for k, v in FA.DELAIS_MARCHE.items())
    corps += ('<fieldset class="fa121-marche"><legend>Client public</legend><label>Contrat soumis au Code de la commande publique (marché public)<select name="marche_public">'
              '%s</select></label><label>Numéro du marché<input name="numero_marche" maxlength="80" value="%s"></label><label>Bon de commande (facultatif)<input '
              'name="bon_commande" maxlength="80" value="%s"></label><label>Délai de paiement du marché<select name="delai_marche">%s</select></label>%s</fieldset>') % (
        choix, e(r.get('numero_marche') or '', quote=True), e(r.get('bon_commande') or '', quote=True), delais,
        coche('mention_palier1', 'Mentionner aussi la commande publique dès la relance amiable'))
    return ('<details class="fa121-reglages"><summary>Réglages de facturation du dossier</summary><p class="ax-muted">Source actuelle : %s.</p>%s</details>') % (
        e(r['source']), _form('fa56121/reglages', corps, 'Enregistrer'))


def fiche_html(desk, acteur, prefix, mid):
    f = FA.fiche_prefacturation(desk, acteur, mid)
    rangs = ''.join('<tr><td>%s</td><td>%s</td><td>%s</td><td class="num">%s</td><td class="num">%s</td><td>%s</td><td>%s</td><td>%s</td></tr>' % (
        e(l['jour'] or '—'), e(l['intervenant']), e(l['diligence'] or '—'), e(FA.fmt_duree(l['minutes']) if l['minutes'] is not None else '—'),
        e(_m(l['montant_cents'])), e(FA.CATEGORIES.get(l['categorie'], '')), e(FA.ETATS_ELEMENT.get(l['etat'], '')),
        e(('%s : %s' % ('Réduction' if l['ajustement']['sens'] == 'reduction' else 'Majoration', l['ajustement']['motif'])) if l.get('ajustement') else ''))
        for l in f['elements']['lignes'])
    tot = ''.join('<li>%s : <strong>%s ⟦HT⟧</strong></li>' % (e(FA.CATEGORIES[k]), e(_m(v))) for k, v in f['elements']['totaux'].items() if v)
    ent = f['entete']
    return ('<article class="fa121-fiche" data-fa121-fiche-dossier="%s"><p class="fa121-noprint"><a href="%s">← Retour à Facturation</a> '
            '<button type="button" class="ax-btn ghost" data-fa121-imprimer>Imprimer ou enregistrer en PDF</button></p><h2>Fiche de pré-facturation — %s</h2>'
            '<p class="fa121-avertissement" role="note">%s</p><p>Mode : %s. Périodicité : %s. Client : %s.</p><div class="fa121-defile"><table class="b53-table fa121-table">'
            '<thead><tr><th scope="col">Date</th><th scope="col">Intervenant</th><th scope="col">Diligence</th><th scope="col">Durée</th><th scope="col">Montant ⟦HT⟧</th>'
            '<th scope="col">Catégorie</th><th scope="col">État</th><th scope="col">Ajustement et motif</th></tr></thead><tbody>%s</tbody></table></div>'
            '<ul class="fa121-totaux">%s<li>Total : <strong>%s ⟦HT⟧</strong></li></ul><p class="ax-muted">Solde connu du dossier : %s. Établie le %s (UTC).</p></article>') % (
        e(mid, quote=True), e(prefix + '/dossier?' + urlencode({'id': mid, 'vue': 'facturation'}), quote=True), e(f['libelle']), e(f['avertissement']),
        e(' ; '.join(x['valeur'] for x in ent['mode'])), e(ent['periodicite']['valeur']), e(ent['client']['valeur']),
        rangs or '<tr><td colspan="8">Aucun élément non facturé.</td></tr>', tot, e(_m(f['elements']['total_cents'])), e(_m(f['solde_connu_cents'])),
        e(f['genere_le'][:16].replace('T', ' ')))


# ------------------------------------------------------------------------------------------------ Paramètres › Cabinet › Barème des diligences
def section_bareme_html(desk, prefix, owner, role):
    b = FA.bareme(desk)
    peut = role in ('administrateur', 'avocat')                # décision de l'avocat : avocat ou administrateur ; l'assistant n'a aucun droit
    rangs = ''
    for n, l in enumerate(b['lignes']):
        modes = ''.join('<option value="%s"%s>%s</option>' % (k, ' selected' if k == l['mode'] else '', e(v)) for k, v in FA.MODES_BAREME.items())
        rangs += ('<tr data-fa121-ligne="%s"><td><input type="hidden" name="l%d_id" value="%s"><input name="l%d_libelle" value="%s" maxlength="120" aria-label="Diligence" '
                  'required></td><td><input name="l%d_minutes" value="%s" inputmode="numeric" aria-label="Durée par défaut (minutes)" placeholder="temps réel"></td>'
                  '<td><select name="l%d_mode" aria-label="Mode">%s</select></td><td><input name="l%d_montant" value="%s" inputmode="decimal" aria-label="Montant par défaut '
                  '(forfait)"></td><td>%s</td><td><label class="fa121-case"><input type="checkbox" name="l%d_supprimer"> Supprimer</label></td></tr>') % (
            e(l['id'], quote=True), n, e(l['id'], quote=True), n, e(l['libelle'], quote=True), n, '' if l['minutes'] is None else l['minutes'], n, modes, n,
            '' if l['montant_cents'] is None else e(str(l['montant_cents'] / 100), quote=True),
            '<span class="fa121-confirme">confirmée</span>' if l.get('confirme') and b['confirme'] else '<span class="fa121-a-confirmer">à confirmer</span>', n)
    # 5.6.122 : champ visible et modifiable pour chaque intervenant (vide = taux retiré), quel que soit l'identifiant du compte
    intervenants = ''.join('<li>%s : %s ⟦HT⟧ <label class="fa121-case">Taux (⟦UNITE⟧, vide pour retirer)<input name="taux_%s" value="%s" inputmode="decimal"></label></li>' % (
        e(k), e(_m(v)), e(k, quote=True), e(str(v / 100), quote=True)) for k, v in sorted(b['taux_intervenants'].items()))
    corps = ('<div class="fa121-defile"><table class="b53-table fa121-table fa121-bareme"><thead><tr><th scope="col">Diligence</th><th scope="col">Durée par défaut (min)</th>'
             '<th scope="col">Mode</th><th scope="col">Montant par défaut (⟦UNITE⟧, forfait)</th><th scope="col">État</th><th scope="col"></th></tr></thead><tbody>%s</tbody>'
             '</table></div><fieldset class="fa121-nouvelle"><legend>Ajouter une diligence</legend><label>Diligence<input name="nouvelle_libelle" maxlength="120"></label>'
             '<label>Durée (minutes)<input name="nouvelle_minutes" inputmode="numeric"></label><label>Mode<select name="nouvelle_mode"><option value="temps">Au temps</option>'
             '<option value="forfait">Au forfait</option></select></label><label>Montant (forfait)<input name="nouvelle_montant" inputmode="decimal"></label></fieldset>'
             '<fieldset><legend>Taux horaires</legend><label>Taux horaire par défaut (⟦UNITE⟧)%s<input name="taux_defaut" inputmode="decimal" value="%s"></label>'
             '<ul class="fa121-intervenants">%s</ul><label>Taux d’un intervenant — compte<input name="intervenant_compte" maxlength="160"></label><label>Taux (⟦UNITE⟧)'
             '<input name="intervenant_taux" inputmode="decimal"></label></fieldset>') % (
        rangs, '' if b['taux_confirme'] else ' <span class="fa121-a-confirmer">à confirmer</span>', e(str(b['taux_defaut_cents'] / 100), quote=True), intervenants)
    avis = ('<p class="fa121-avertissement" role="note">Valeurs préremplies à titre indicatif : elles restent « à confirmer » tant que le cabinet ne les a pas '
            'enregistrées. Le taux de chaque intervenant remplace le taux par défaut dès qu’il est saisi ; celui des conditions du dossier prime.</p>'
            if not b['confirme'] else '<p class="ax-muted">Barème confirmé par %s le %s (version %d).</p>' % (e(b['maj_par']), e(b['maj_le'][:10]), b['version']))
    if not _u()['fr']:
        avis += ('<p class="ax-muted" data-fa121-devise="%s">Montants en %s, avant taxes%s.</p>') % (
            e(_u()['devise'], quote=True), e(_u()['devise']), (' ; taxes du profil du cabinet : %s, ajoutées à l’émission' % e(_u()['taxes'])) if _u()['taxes'] else '')
    from . import fiscal_pack56121 as fpack
    pack = fpack.est_pack(desk)
    if pack and not b['lignes']:                               # 5.6.121 (lot PF, R6) : aucun barème français proposé pour un autre droit
        avis += '<p class="fa121-avertissement" role="note" data-fp121-catalogue>%s</p>' % e(fpack.CATALOGUE_A_FOURNIR)
    if not peut:
        return ('<section class="ax-card fa121-bareme-section" id="bareme56121"><h2>Barème des diligences</h2>%s<p class="ax-muted">Réglage réservé à l’administrateur ou '
                'à un avocat.</p></section>') % avis
    return ('<section class="ax-card fa121-bareme-section" id="bareme56121"><h2>Barème des diligences</h2><p class="ax-muted">Durée et montant proposés pour chaque diligence '
            '(acte ou démarche nommée). Le barème technique des temps proposés (minutes par courriel, pièce ou rendez-vous) reste inchangé.</p>%s%s</section>') % (
        avis, _form('fa56121/bareme', corps, 'Enregistrer et confirmer le barème',
                    extra='' if pack else '<button class="ax-btn ghost" type="submit" data-extra="remettre_defaut=1" data-confirm="Remettre les valeurs par défaut '
                                          '(à confirmer) ?">Remettre les valeurs par défaut</button>') + ('' if pack else _taux_bce_html(desk)) + _journal_bareme_html(desk))


def _taux_bce_html(desk):
    """Taux BCE datés par semestre (commande publique, R2192-31) : saisis par le cabinet, jamais inventés."""
    rangs = ''.join('<li>%s : %s %%%s</li>' % (e(FA._date_fr(x['semestre'])), e(x['taux'].replace('.', ',')), (' — ' + e(x['source'])) if x.get('source') else '')   # noqa: SLF001
                    for x in FA.taux_bce(desk))
    return ('<details class="fa121-bce"><summary>Taux BCE (marchés publics)</summary><p class="ax-muted">Taux des opérations principales de refinancement de la Banque '
            'centrale européenne en vigueur au premier jour de chaque semestre (article R2192-31 du code de la commande publique), saisi par le cabinet : les intérêts '
            'moratoires ne sont chiffrés que pour un semestre saisi.</p><ul>%s</ul>%s</details>') % (
        rangs or '<li>Aucun taux saisi.</li>', _form('fa56121/taux-bce', '<label>Semestre commençant le<input type="date" name="semestre" required></label><label>Taux (%)'
                                                     '<input name="taux" inputmode="decimal" required></label><label>Source (facultatif)<input name="source" maxlength="200">'
                                                     '</label>', 'Enregistrer le taux'))


def _journal_bareme_html(desk):
    rangs = ''.join('<li>%s — %s (%s) : %s</li>' % (e(j['le'][:16].replace('T', ' ')), e(j['par']), e(j['role']), e(j['action'].replace('_', ' ')))
                    for j in FA.journal_bareme(desk, 10))
    return ('<details class="fa121-journal"><summary>Journal des modifications du barème</summary><ul>%s</ul><p class="ax-muted">Ancienne et nouvelle valeur conservées '
            'pour chaque modification.</p></details>') % (rangs or '<li>Aucune modification.</li>')


# ------------------------------------------------------------------------------------------------ Facturation › Pilotage
def pilotage_html(desk, prefix, owner, role, args):
    from . import banque56121 as B
    acteur = (owner, role)
    try:
        t = FA.tableau_de_bord(desk, acteur, str(args.get('du') or ''), str(args.get('au') or ''))
    except Stop as ex:
        return '<p class="b53-error">%s</p></div>' % e(FA.message(str(ex).split(':')[0]))
    d = t['definitions']

    def tuile(cle, titre, valeur, definition):
        return '<div class="fa121-tuile" data-fa121-indicateur="%s"><p class="fa121-tuile-t">%s</p><p class="fa121-tuile-v">%s</p><p class="fa121-def">%s</p></div>' % (
            e(cle), e(titre), e(valeur), e(definition))
    rec = t['recouvrement']
    tuiles = (tuile('recouvrement', 'Taux de recouvrement', ('%s %%' % rec['taux_pct'].replace('.', ',')) if rec['taux_pct'] else '—', d['recouvrement']) +
              tuile('encours', 'Encours (⟦TTC⟧)', _m(t['encours_cents']), d['encours']) + tuile('echus', 'Dont échus', _m(t['echus_cents']), d['encours']) +
              tuile('delai_reglement', 'Délai facture → règlement', ('%s j' % t['delai_reglement_jours'].replace('.', ',')) if t['delai_reglement_jours'] else '—',
                    d['delai_reglement']) +
              tuile('delai_signature', 'Délai devis → signature', ('%s j' % t['delai_signature_jours'].replace('.', ',')) if t['delai_signature_jours'] else '—',
                    d['delai_signature']) +
              tuile('travail', 'Travail à facturer (⟦HT⟧)', _m(t['travail_a_facturer_cents']), 'Éléments validés non encore facturés.'))
    temps_d = ''.join('<tr><td>%s</td><td class="num">%s</td></tr>' % (e(x['dossier']), e(FA.fmt_duree(x['minutes']))) for x in t['temps_par_dossier'][:20])
    temps_p = ''.join('<tr><td>%s</td><td class="num">%s</td></tr>' % (e(x['personne']), e(FA.fmt_duree(x['minutes']))) for x in t['temps_par_personne'][:20])
    rent = ''.join('<tr><td>%s</td><td class="num">%s</td><td class="num">%s</td><td class="num">%s</td></tr>' % (
        e(x['dossier']), e(_m(x['encaisse_ht_cents'])), e(_m(x['valeur_temps_cents'])), e(x['ratio'].replace('.', ',') if x['ratio'] else '—')) for x in t['rentabilite'][:30])
    periode = ('<form class="fa121-filtres" method="get"><input type="hidden" name="vue" value="pilotage"><label>Du<input type="date" name="du" value="%s"></label>'
               '<label>Au<input type="date" name="au" value="%s"></label><button class="ax-btn ghost" type="submit">Calculer</button></form>') % (
        e(t['periode']['debut'], quote=True), e(t['periode']['fin'], quote=True))
    html = ('<section class="b53-section fa121-pilotage" id="fa121-tableau"><h2>Tableau de bord du cabinet</h2>%s<p class="ax-muted">Calculé par AxiorHub le %s (UTC), '
            'sur les registres du cabinet ; chaque indicateur porte sa définition.</p><div class="fa121-tuiles">%s</div>'
            '<div class="fa121-grille"><div><h3>Temps par dossier</h3><p class="fa121-def">%s</p><div class="fa121-defile"><table class="b53-table fa121-table"><thead><tr>'
            '<th scope="col">Dossier</th><th scope="col">Temps</th></tr></thead><tbody>%s</tbody></table></div></div><div><h3>Temps par personne</h3><div class="fa121-defile">'
            '<table class="b53-table fa121-table"><thead><tr><th scope="col">Personne</th><th scope="col">Temps</th></tr></thead><tbody>%s</tbody></table></div></div></div>'
            '<h3>Rentabilité par dossier</h3><p class="fa121-def">%s</p><div class="fa121-defile"><table class="b53-table fa121-table"><thead><tr><th scope="col">Dossier</th>'
            '<th scope="col">Honoraires encaissés ⟦HT⟧</th><th scope="col">Temps valorisé</th><th scope="col">Ratio</th></tr></thead><tbody>%s</tbody></table></div>%s</section>') % (
        periode, e(t['calcule_le'][:16].replace('T', ' ')), tuiles, e(d['temps']), temps_d or '<tr><td colspan="2">Aucun temps.</td></tr>',
        temps_p or '<tr><td colspan="2">Aucun temps.</td></tr>', e(d['rentabilite']), rent or '<tr><td colspan="4">Aucune donnée.</td></tr>',
        ('<ul class="fa121-anomalies">%s</ul>' % ''.join('<li>%s</li>' % e(a) for a in t['anomalies'])) if t['anomalies'] else '')
    html += _client_html(desk, acteur, prefix, str(args.get('client') or ''))
    html += _banque_html(desk, acteur, prefix)
    return html + '</div>'


def _client_html(desk, acteur, prefix, nom):
    """FA6 : vue financière d'un client (factures, avoirs, règlements, lettrage, échéances dépassées) ; « Relancer » → page des relances."""
    noms = sorted(FA.clients(desk, acteur))
    choix = ''.join('<option value="%s"%s>%s</option>' % (e(n, quote=True), ' selected' if n == nom else '', e(n)) for n in noms)
    form = ('<form class="fa121-filtres" method="get"><input type="hidden" name="vue" value="pilotage"><label>Client<select name="client"><option value="">Choisir un '
            'client…</option>%s</select></label><button class="ax-btn ghost" type="submit">Afficher</button></form>') % choix
    corps = ''
    if nom:
        v = FA.vue_client(desk, acteur, nom)
        rangs = ''
        for f in v['factures']:
            lettrage = ' ; '.join('%s : %s%s' % (r['jour'], _m(r['montant_cents']), (' (%s)' % r['reference']) if r['reference'] else '') for r in f['reglements'])
            rangs += ('<tr data-fa121-client-facture="%s"%s><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td class="num">%s</td><td>%s</td><td class="num">%s</td><td>%s</td></tr>') % (
                e(f['id'], quote=True), ' class="fa121-echue"' if f['echue'] else '', e(f['numero']), e('Avoir' if f['type'] == 'avoir' else 'Facture'), e(f['dossier']),
                e(f.get('echeance') or '—'), e(_m(f['ttc_cents'])), e(lettrage or f['lettrage']), e(_m(f['solde_cents'])),
                ('<strong>Échue</strong> <a href="%s">Relancer</a>' % e(prefix + '/relances', quote=True)) if f['echue'] else e(f['lettrage']))
        corps = ('<p>Solde du client : <strong>%s</strong> · dont échu : <strong>%s</strong></p><div class="fa121-defile"><table class="b53-table fa121-table"><thead><tr>'
                 '<th scope="col">Numéro</th><th scope="col">Type</th><th scope="col">Dossier</th><th scope="col">Échéance</th><th scope="col">⟦TTC⟧</th>'
                 '<th scope="col">Règlements (lettrage)</th><th scope="col">Reste dû</th><th scope="col">Suite</th></tr></thead><tbody>%s</tbody></table></div>') % (
            e(_m(v['solde_cents'])), e(_m(v['echu_cents'])), rangs or '<tr><td colspan="8">Aucune facture émise.</td></tr>')
    if nom:
        corps += _groupes_html(desk, acteur, nom)
    return '<section class="b53-section fa121-client" id="fa121-client"><h2>Vue financière du client</h2>%s%s</section>' % (form, corps)


def _groupes_html(desk, acteur, nom):
    """FA5 : facturer plusieurs dossiers du client (une facture par dossier, un récapitulatif, un règlement réparti par le code)."""
    dossiers = FA.clients(desk, acteur).get(nom, [])
    if len(dossiers) < 2:
        return ''
    cases = ''.join('<label class="fa121-case"><input type="checkbox" name="dos_%s" checked> %s</label>' % (e(m, quote=True), e(m)) for m in dossiers)
    preparer = _form('fa56121/groupe/preparer', _cache(client=nom) + '<fieldset class="fa121-cases"><legend>Dossiers à facturer ensemble</legend>%s</fieldset>' % cases,
                     'Préparer la facturation groupée')
    blocs = ''
    for g in FA.groupes(desk, acteur, nom):
        rangs = ''.join('<tr><td>%s</td><td>%s</td><td>%s</td><td class="num">%s</td><td class="num">%s</td><td class="num">%s</td></tr>' % (
            e(l['dossier']), e(l['numero'] or 'brouillon'), e(l['etat']), e(_m(l['ht_cents'])), e(_m(l['ttc_cents'])), e(_m(l['solde_cents']) if l['emise'] else '—'))
            for l in g['lignes'])
        regler = (_form('fa56121/groupe/regler', _cache(groupe=g['id']) + '<label>Montant reçu<input name="montant" inputmode="decimal" required></label><label>Date'
                        '<input type="date" name="jour"></label><label>Référence<input name="reference" maxlength="80"></label>', 'Répartir le règlement',
                        cls='fa121-inline') if g['toutes_emises'] and g['solde_cents'] > 0 else
                  '<p class="ax-muted">Émettez chaque facture du regroupement pour pouvoir répartir un règlement.</p>' if not g['toutes_emises'] else '')
        blocs += ('<article class="fa121-groupe" data-fa121-groupe="%s"><h3>%s</h3><p class="ax-muted">%s</p><div class="fa121-defile"><table class="b53-table fa121-table">'
                  '<thead><tr><th scope="col">Dossier</th><th scope="col">Facture</th><th scope="col">État</th><th scope="col">⟦HT⟧</th><th scope="col">⟦TTC⟧</th>'
                  '<th scope="col">Reste dû</th></tr></thead><tbody>%s</tbody></table></div><p>Total : <strong>%s ⟦HT⟧</strong>, %s ⟦TTC⟧ · reste dû : <strong>%s</strong></p>%s'
                  '</article>') % (e(g['id'], quote=True), e(g['libelle']), e(g['note']), rangs, e(_m(g['total_ht_cents'])), e(_m(g['total_ttc_cents'])),
                                   e(_m(g['solde_cents'])), regler)
    return ('<section class="fa121-groupes"><h3>Facturer plusieurs dossiers</h3><p class="ax-muted">Une facture par dossier (registre inchangé), réunies dans un '
            'récapitulatif pour un seul envoi ; un règlement global est réparti par AxiorHub entre les factures.</p>%s%s</section>') % (preparer, blocs)


def _banque_html(desk, acteur, prefix):
    from . import banque56121 as B
    try:
        tr = B.tresorerie(desk, acteur)
    except Stop:
        tr = {'lignes': [], 'fonds_tiers_mention': ''}
    rangs_t = ''.join('<tr data-fa121-tresorerie="%s"><td>%s</td><td class="num">%s</td><td class="num">%s</td><td class="num">%s</td><td class="num">%s</td><td>%s</td></tr>' % (
        e(x['dossier'], quote=True), e(x['libelle']), e(_m(x['encaisse_cents'] + x['constate_externe_cents'])), e(_m(x['non_regle_cents'])), e(_m(x['echu_cents'])),
        e(_m(x['fonds_tiers_cents'])), e(x['fonds_tiers_source'] or '—')) for x in tr['lignes'])
    imp = _form('fa56121/banque/importer', '<label>Relevé (CSV ou OFX exporté de votre banque)<input type="file" class="m5-file" data-target="contenu" accept=".csv,.txt,.ofx,.qfx" '
                'data-fa121-fichier></label><input type="hidden" name="contenu"><input type="hidden" name="nom" data-fa121-nom><label>Compte<select name="nature_compte">%s</select>'
                '</label><label>Libellé du compte (facultatif)<input name="compte" maxlength="60"></label>' % ''.join(
                    '<option value="%s">%s</option>' % (k, e(v)) for k, v in B.NATURES_COMPTE.items()), 'Importer le relevé', cls='fa121-import')
    props = B.propositions(desk, acteur)
    rangs_o = ''
    for p in props:
        o = p['operation']
        if p['proposition']:
            c = p['proposition']
            choix = ('<p><strong>Proposé : facture %s</strong> (%s, dossier %s) — %s. Certitude %s.</p>' % (
                e(c['numero']), e(c['source_libelle']), e(c['matter']), e(' ; '.join(c['motifs'])), e(p['certitude'])) +
                _form('fa56121/banque/valider', _cache(operation=o['id'], source=c['source'], facture=c['id']), 'Valider le rapprochement', cls='fa121-inline'))
        elif p['candidats']:
            opts = ''.join('<option value="%s|%s">%s — %s (%s ; %s)</option>' % (e(c['source'], quote=True), e(c['id'], quote=True), e(c['numero']), e(c['source_libelle']),
                                                                               e(c['matter']), e(' ; '.join(c['motifs']))) for c in p['candidats'])
            choix = ('<p>Plusieurs factures possibles : choisissez.</p><form class="m5-form fa121-form fa121-inline" data-api="m5653/fa56121/banque/valider" data-reload '
                     'data-fa121-choix>%s<label>Facture<select name="cible" data-fa121-cible required><option value="">Choisir…</option>%s</select></label>'
                     '<div class="fa121-actions"><button class="ax-btn" type="submit">Valider le '
                     'rapprochement</button></div><p role="status" class="m5-status"></p></form>') % (_cache(operation=o['id']), opts)
        else:
            choix = '<p class="ax-muted">Aucune facture ouverte ne correspond (montant, référence, date).</p>'
        rangs_o += ('<tr data-fa121-operation="%s"><td>%s</td><td class="num">%s</td><td>%s%s</td><td>%s%s</td></tr>') % (
            e(o['id'], quote=True), e(o['jour']), e(_m(o['montant_cents'])), e(o['libelle']), (' — réf. ' + e(o['reference'])) if o['reference'] else '', choix,
            _form('fa56121/banque/ignorer', _cache(operation=o['id']), 'Ignorer', cls='fa121-inline ghost'))
    return ('<section class="b53-section fa121-banque" id="fa121-banque"><h2>Rapprochement bancaire et trésorerie par dossier</h2><p class="ax-muted">Relevés CSV et OFX '
            'importés par vous : aucune banque n’est contactée. Le rapprochement est proposé par AxiorHub (montant, numéro de facture, date) ; seul votre geste '
            'enregistre un règlement.</p>%s<h3>Opérations à rapprocher</h3><div class="fa121-defile"><table class="b53-table fa121-table"><thead><tr><th scope="col">Date</th>'
            '<th scope="col">Montant</th><th scope="col">Libellé</th><th scope="col">Rapprochement</th></tr></thead><tbody>%s</tbody></table></div>'
            '<h3>Trésorerie par dossier</h3><p class="fa121-def">%s</p><div class="fa121-defile"><table class="b53-table fa121-table"><thead><tr><th scope="col">Dossier</th>'
            '<th scope="col">Encaissé</th><th scope="col">Facturé non réglé</th><th scope="col">Dont échu</th><th scope="col">Fonds de tiers (à part)</th>'
            '<th scope="col">Source des fonds de tiers</th></tr></thead><tbody>%s</tbody></table></div><p><a class="ax-btn ghost" href="%s">Relances d’impayés</a></p></section>') % (
        imp, rangs_o or '<tr><td colspan="4">Aucune opération à rapprocher.</td></tr>', e(tr['fonds_tiers_mention']),
        rangs_t or '<tr><td colspan="6">Aucune donnée.</td></tr>', e(prefix + '/relances', quote=True))


# 5.6.121 (lot QC) : écrans publics rendus avec la devise et la mention de taxes du profil du cabinet
for _nom in ('cartes_situation_html', 'onglet_html', 'fiche_html', 'section_bareme_html', 'pilotage_html'):
    globals()[_nom] = _avec_unite(globals()[_nom])
del _nom
