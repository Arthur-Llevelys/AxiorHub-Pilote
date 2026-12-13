"""5.6.121 (lot PE, cahier § 15) : parcours P121pe du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun
service réel).

P121pe — présentable à des avocats étrangers : pour (droit allemand, interface allemande) puis (droit anglais — Angleterre et pays de Galles,
interface anglaise) :
- premier écran : langue de la page, bandeau « assistance générale, aucun module vérifié pour ce droit », « Vous exercez » présélectionné sur
  le droit du cabinet, dossier fictif NEUTRE (aucune juridiction ni institution française, devise du profil) ; travail fictif confié jusqu'au
  bout ;
- Aujourd'hui : bandeau en tête ; Paramètres › Cabinet › Droit applicable : bandeau, profil québécois et français masqués ; onglet
  Juridiction du dossier DOS-001 : bandeau, ni e-Barreau, ni Portalis, ni annuaire des juridictions françaises ;
- aucune des chaînes françaises interdites (RPVA, e-Barreau, CARPA, tribunal judiciaire, SIREN, Légifrance…) dans le texte de ces écrans ;
  pour l'Angleterre, aucun euro sur le premier écran ; aucune erreur JavaScript ni requête hors du banc.
Captures : P121pe-<droit>-premier.png, P121pe-<droit>-aujourdhui.png, P121pe-<droit>-juridiction.png.
"""
from pathlib import Path
import uuid

INTERDITS = ('RPVA', 'e-Barreau', 'Portalis', 'CARPA', 'URSSAF', 'tribunal judiciaire', 'Tribunal judiciaire', 'TJ Valbrune', 'SIREN', 'Légifrance',
             'Infogreffe', 'BODACC', 'bâtonnier', '@avocat.fr', 'Revenu Québec', 'NEQ', 'Charte de la langue française', 'Conseil de prud’hommes')
COUPLES = (('DE', 'de'), ('UK-EAW', 'en'))


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _facteur():
    from parcours_delai import facteur
    return facteur()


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


def _texte(p):
    return p.evaluate("() => (document.querySelector('#ws-main') || document.body).innerText")


def _sans_interdits(texte, lieu, code, euro=False):
    for mot in INTERDITS:
        verifier(mot not in texte, '%s (%s) : « %s » affiché' % (lieu, code, mot))
    if euro:
        verifier('€' not in texte, '%s (%s) : euro affiché' % (lieu, code))


def _bandeau(p, code, lieu):
    sel = '[data-pe121-bandeau="%s"][data-pe121-lieu="%s"]' % (code, lieu)
    verifier(p.locator(sel).count() == 1, 'bandeau « cadrage seulement » absent (%s, %s)' % (code, lieu))
    verifier(p.locator(sel).is_visible(), 'bandeau « cadrage seulement » caché (%s, %s)' % (code, lieu))


def p121pe_etranger(banc, s):
    p, f, sortie = s.page, _facteur(), _sortie(banc)
    avant = _droit(banc, 'FR')
    try:
        p.set_viewport_size({'width': 1366, 'height': 900})
        s.connecter()
        for code, langue in COUPLES:
            verifier(_droit(banc, code) == code, 'cabinet non réglé : %s' % code)
            _langue(banc, langue)
            nom = code.lower()
            # ---------------------------------------------------------------- premier écran
            s.aller('/premiers-pas')
            verifier(p.evaluate('() => document.documentElement.lang') == langue, 'langue de la page : %r' % p.evaluate('() => document.documentElement.lang'))
            _bandeau(p, code, 'premier')
            verifier(p.get_attribute('[data-pl121]', 'data-droit') == code, 'dossier fictif d’un autre droit : %r' % p.get_attribute('[data-pl121]', 'data-droit'))
            verifier(p.locator('[data-pl121-droit-form] input[value="%s"]' % code).is_checked(), '« Vous exercez » : le droit du cabinet n’est pas présélectionné')
            p.evaluate("() => document.querySelectorAll('[data-pl121] details').forEach(d => { d.open = true; })")   # dossier fictif déplié (pas le menu)
            _sans_interdits(_texte(p), 'premier écran', code, euro=(code == 'UK-EAW'))
            p.click('[data-pl121-fictif]')
            p.wait_for_function("() => ['termine', 'echec'].includes(document.querySelector('[data-pl121]').getAttribute('data-pl121-etat'))", timeout=int(60000 * f))
            verifier(p.get_attribute('[data-pl121]', 'data-pl121-etat') == 'termine', 'travail fictif interrompu (%s)' % code)
            pieces = p.evaluate("() => document.querySelector('[data-pl121-pieces]').textContent")
            verifier(('Anlage 1' if code == 'DE' else 'Document 1') in pieces and 'Pièce n°' not in pieces, 'pièces du dossier neutre : %r' % pieces)
            s.capture(sortie / ('P121pe-%s-premier.png' % nom))
            s.propre('P121pe : premier écran (%s)' % code)
            # ---------------------------------------------------------------- Aujourd'hui
            s.aller('/aujourdhui')
            _bandeau(p, code, 'aujourdhui')
            _sans_interdits(_texte(p), 'Aujourd’hui', code)
            s.capture(sortie / ('P121pe-%s-aujourdhui.png' % nom))
            s.propre('P121pe : Aujourd’hui (%s)' % code)
            # ---------------------------------------------------------------- Paramètres › Cabinet › Droit applicable
            s.aller('/parametres?rubrique=cabinet#juridiction56120')
            _bandeau(p, code, 'parametres')
            verifier(p.locator('#profil56120').count() == 0 and p.locator('#langue56120').count() == 0, 'profil québécois ou Charte affichés (%s)' % code)
            verifier(p.locator('[data-pe121-masque="profil"]').count() == 1, 'limite du profil non dite (%s)' % code)
            s.propre('P121pe : Paramètres (%s)' % code)
            # ---------------------------------------------------------------- onglet Juridiction du dossier
            s.aller('/dossier?id=DOS-001&vue=juridiction')
            _bandeau(p, code, 'dossier')
            texte = _texte(p)
            _sans_interdits(texte, 'onglet Juridiction', code)
            s.capture(sortie / ('P121pe-%s-juridiction.png' % nom))
            s.propre('P121pe : Juridiction (%s)' % code)
    finally:
        _langue(banc, 'fr')
        _droit(banc, avant)


PARCOURS = (('P121pe', 'Présentable à des avocats étrangers : droit allemand en allemand, puis droit anglais en anglais — bandeau « assistance '
             'générale, aucun module vérifié pour ce droit », dossier fictif neutre confié jusqu’au bout, Aujourd’hui, Paramètres › Droit applicable, '
             'onglet Juridiction sans institution française', p121pe_etranger),)
