"""5.6.121 (lot PF) : parcours P121pf du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun service réel).

P121pf — facturation et « Toutes les fonctions » d'un cabinet d'un autre droit : pour (droit allemand, interface allemande) puis (droit des
États-Unis, interface anglaise) :
- Facturation › Réglages : taxe des documents lue dans le pack (Umsatzsteuer 19 %, annoncée « non relue ») ou aucune taxe proposée (États-Unis),
  note sur les mentions obligatoires du pays ; ni TPS, TVQ, TVH, province, modèle « Facture (Québec) », SIREN ni plateforme française ;
- éditeur d'une facture en brouillon : régime « sans module fiscal vérifié », confirmation de l'avocat, devise du profil (aucun euro pour les
  États-Unis) ;
- Toutes les fonctions : aucune fonction ni institution française (RPVA, e-Barreau, INPI, Cerfa, BODACC…) ; une recherche « Cerfa » ne
  trouve rien ;
- aucune erreur JavaScript ni requête hors du banc.
Captures : P121pf-<droit>-reglages.png, P121pf-<droit>-facture.png.
"""
from pathlib import Path
import uuid

INTERDITS = ('TPS', 'TVQ', 'TVH', 'Revenu Québec', 'Facture (Québec)', 'SIREN', 'SuperPDP', 'B2Brouter', 'Chorus', 'Factur-X', 'RPVA', 'e-Barreau',
             'CARPA', 'Légifrance', 'Infogreffe', 'BODACC', 'Cerfa', 'Postulation')
FONCTIONS_INTERDITES = ('RPVA', 'e-Barreau', 'INPI', 'Cerfa', 'Infogreffe', 'BODACC', 'Légifrance')
COUPLES = (('DE', 'de'), ('US', 'en'))


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _sortie(banc):
    sortie = Path(getattr(banc, 'sortie', None) or '.')
    sortie.mkdir(parents=True, exist_ok=True)
    return sortie


def _droit(banc, code):
    from agent import juridiction56120 as J
    with banc.desk() as d:
        J.ensure_schema(d)
        if J.droit_cabinet(d) != code:
            etat = J._etat(d)
            J.enregistrer_droit_cabinet(d, 'cabinet', 'administrateur', {'droit': code, 'version': etat['version'], 'cle': uuid.uuid4().hex, 'confirme': True})
        return J.droit_cabinet(d)


def _langue(banc, langue):
    from agent import i18n5631
    i18n5631.save_preference(banc.config, '', langue, cabinet=True)


def _brouillon(banc):
    from agent import facturation5653 as F
    with banc.desk() as d:
        doc = F.prepare(d, 'cabinet', 'administrateur', 'facture', 'DOS-001', {'sous_type': 'libre', 'lignes': [
            {'nature': 'honoraires', 'libelle': 'Consultation (fictive)', 'quantite': '1', 'prix_unitaire_ht': '750'}]}, '')
        return doc['id']


def _texte(p):
    return p.evaluate("() => (document.querySelector('#ws-main') || document.body).innerText")


def _sans_interdits(texte, lieu, code, mots=INTERDITS):
    for mot in mots:
        verifier(mot not in texte, '%s (%s) : « %s » affiché' % (lieu, code, mot))
    if code == 'US':
        verifier('€' not in texte, '%s (%s) : euro affiché' % (lieu, code))


def p121pf_facturation(banc, s):
    p, sortie = s.page, _sortie(banc)
    avant = _droit(banc, 'FR')
    try:
        p.set_viewport_size({'width': 1366, 'height': 900})
        s.connecter()
        for code, langue in COUPLES:
            verifier(_droit(banc, code) == code, 'cabinet non réglé : %s' % code)
            _langue(banc, langue)
            nom = code.lower()
            # ---------------------------------------------------------------- Facturation › Réglages
            s.aller('/facturation?vue=reglages')
            verifier(p.evaluate('() => document.documentElement.lang') == langue, 'langue de la page : %r' % p.evaluate('() => document.documentElement.lang'))
            taxe = p.locator('[data-fp121-taxe]')
            verifier(taxe.count() == 1, 'réglage de la taxe du pack absent (%s)' % code)
            origine = taxe.get_attribute('data-fp121-taxe')
            texte = _texte(p)
            if code == 'DE':
                verifier(origine == 'pack' and 'Umsatzsteuer 19 %' in texte, 'taxe du pack allemand non proposée : %r' % origine)
            else:
                verifier(origine == 'aucune', 'une taxe est proposée pour le droit des États-Unis : %r' % origine)
            verifier(p.locator('[data-fp121-mentions]').count() >= 1, 'note sur les mentions obligatoires absente (%s)' % code)
            verifier(p.locator('a[href*="vue=electronique"]').count() == 0, 'onglet de facturation électronique française proposé (%s)' % code)
            _sans_interdits(texte, 'Facturation › Réglages', code)
            s.capture(sortie / ('P121pf-%s-reglages.png' % nom))
            s.propre('P121pf : Facturation › Réglages (%s)' % code)
            # ---------------------------------------------------------------- éditeur d'une facture
            s.aller('/facturation?document=' + _brouillon(banc))
            verifier(p.locator('[data-fp121-regime="pack"]').count() == 1, 'régime « sans module fiscal vérifié » absent (%s)' % code)
            if code == 'DE':   # 5.6.132 : droit ouvert ; mention « à vérifier » visible, sans case bloquante
                verifier(p.locator('[data-fp121-regime="pack"] [data-fp132-verifier]').is_visible(), 'mention « à vérifier » absente (DE)')
                verifier(p.locator('[data-fp121-regime="pack"] input[name="confirme_doc"]').count() == 0, 'case bloquante restée (DE)')
            else:
                verifier(p.locator('[data-fp121-regime="pack"] input[name="confirme_doc"]').count() == 1, 'confirmation de l’avocat absente (%s)' % code)
            totaux = p.evaluate("() => document.querySelector('.b53-totals').textContent")
            verifier(('$750.00' in totaux) if code == 'US' else ('750,00' in totaux and '€' in totaux), 'devise du profil : %r' % totaux)
            _sans_interdits(_texte(p), 'éditeur de facture', code)
            s.capture(sortie / ('P121pf-%s-facture.png' % nom))
            s.propre('P121pf : éditeur de facture (%s)' % code)
            # ---------------------------------------------------------------- Toutes les fonctions
            s.aller('/aujourdhui')
            panneau = p.evaluate("() => { const x = document.querySelector('.f5631-panel'); return x ? x.textContent : ''; }")
            verifier(bool(panneau), 'panneau « Toutes les fonctions » absent (%s)' % code)
            _sans_interdits(panneau, 'Toutes les fonctions', code, FONCTIONS_INTERDITES)
            recherche = p.evaluate("() => Array.from(document.querySelectorAll('.f5631-panel [data-search]')).map(x => x.getAttribute('data-search')).join(' ')")
            for mot in FONCTIONS_INTERDITES:
                verifier(mot.lower() not in recherche, 'Toutes les fonctions (%s) : « %s » dans la recherche' % (code, mot))
            s.propre('P121pf : Toutes les fonctions (%s)' % code)
    finally:
        _langue(banc, 'fr')
        _droit(banc, avant)


PARCOURS = (('P121pf', 'Facturation et Toutes les fonctions d’un cabinet d’un autre droit : droit allemand en allemand, puis droit des États-Unis en '
             'anglais — taxe du pack annoncée non relue (ou aucune taxe), confirmation de l’avocat, devise du profil, aucune taxe canadienne, aucune '
             'plateforme ni fonction française', p121pf_facturation),)
