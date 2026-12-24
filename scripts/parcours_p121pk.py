"""5.6.121 (lot PK) : parcours P121pk du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun service réel).

- **P121pk** : page « Packs de droit » (administrateur) : onze droits listés avec version, relecture « Non relu », pièces valides ; détail du
  pack allemand (règles tirées des textes officiels, « à vérifier ») ; pièce metier.json : version du cabinet enregistrée
  depuis la page (ajout fictif à « à fournir »), état « Adaptée par le cabinet », comparaison avec l'origine, puis « Rétablir l'origine » ;
  section « Importer un pack signé » sans import en attente ; 1920 et 390 px sans défilement horizontal. Aucun appel au catalogue signé.
"""
from pathlib import Path
import time

import parcours_p109h as H


def verifier(condition, message):
    H._nav().verifier(condition, message)


def _facteur():
    try:
        import parcours_delai
        return parcours_delai.facteur()
    except Exception:   # noqa: BLE001
        return 1.0


def _attendre(condition, quoi, delai=30.0):
    fin = time.monotonic() + delai * _facteur()
    while True:
        try:
            valeur = condition()
        except Exception:   # noqa: BLE001 — page en cours de rechargement
            valeur = None
        if valeur:
            return valeur
        if time.monotonic() > fin:
            raise H._nav().Echec('%s : non obtenu en %.0f s' % (quoi, delai))
        time.sleep(0.25)


def _sans_defilement(p, lieu):
    verifier(p.evaluate(H.SANS_DEFILEMENT), '%s : défilement horizontal' % lieu)


NOTE = 'Fristen des Landgerichts (Hinweis des Kabinetts, fiktiv)'


def p121pk_packs_de_droit(banc, s):
    sortie = Path(banc.sortie)
    s.connecter()
    p = s.page
    p.set_viewport_size({'width': 1920, 'height': 1080})
    s.aller('/packs-de-droit')
    page = p.locator('[data-pk121-page]')
    texte = page.inner_text()
    for morceau in ('Packs de droit', 'Droit allemand', 'Droit espagnol', 'Droit anglais (Angleterre et pays de Galles)', 'Droit des États-Unis',
                    'Droit québécois et canadien (fédéral)', 'Droit français', 'Droit belge', 'Droit suisse', 'Non relu', 'Importer un pack signé', 'Aucun import en attente.'):
        verifier(morceau.lower() in texte.lower(), '« %s » absent de la page : %r' % (morceau, texte[:800]))   # en-têtes de tableau en capitales (feuille commune)
    verifier(p.locator('tr[data-pk121-code]').count() == 11, 'onze packs attendus (5.6.132 : BE, CH, CA-ON, CA-FED)')
    _sans_defilement(p, 'liste (1920 × 1080)')
    s.capture(sortie / 'P121pk-liste-1920.png')
    p.click('tr[data-pk121-code="DE"] a')
    _attendre(lambda: p.locator('[data-pk121-detail="DE"]').count(), 'détail du pack allemand')
    texte = p.locator('[data-pk121-detail="DE"]').inner_text()
    for morceau in ('Règles tirées des textes officiels, non relues par un avocat du pays : à vérifier', 'Délais de procédure', 'metier.json', 'trames/mandantenschreiben.txt', 'Origine'):
        verifier(morceau.lower() in texte.lower(), '« %s » absent du détail : %r' % (morceau, texte[:800]))
    p.click('tr[data-pk121-piece="metier.json"] a:has-text("Voir")')
    piece = p.locator('.pk121-piece')
    _attendre(lambda: piece.count() and 'Umsatzsteuer' in piece.inner_text(), 'pièce metier.json')
    p.evaluate('''(note) => { const t = document.querySelector('[data-pk121-adapter] textarea');
                              const d = JSON.parse(t.value); d.a_fournir.push(note); t.value = JSON.stringify(d, null, 1); }''', NOTE)
    H._nav().envoyer(p, '/m56121/packs/adapter', lambda: p.click('[data-pk121-adapter] button[type=submit]'), 'Enregistrer la version du cabinet')
    _attendre(lambda: 'Adaptée par le cabinet' in p.locator('.pk121-piece').inner_text(), 'pièce adaptée après rechargement')
    texte = p.locator('.pk121-piece').inner_text()
    verifier(NOTE in texte, 'version du cabinet non servie')
    verifier('Rétablir l’origine' in texte and 'n° 1' in texte, 'bouton de retour ou version absents')
    p.click('.pk121-versions a:has-text("Comparer à l’origine")')
    _attendre(lambda: p.locator('.pk121-diff').count() and NOTE in p.locator('.pk121-diff').inner_text(), 'comparaison avec l’origine')
    _sans_defilement(p, 'pièce adaptée (1920 × 1080)')
    s.capture(sortie / 'P121pk-comparer-1920.png')
    H._nav().envoyer(p, '/m56121/packs/retablir', lambda: p.click('[data-pk121-action="retablir"]'), 'Rétablir l’origine')
    _attendre(lambda: 'État : Origine' in p.locator('.pk121-piece').inner_text(), 'origine rétablie')
    verifier(NOTE not in p.locator('.pk121-piece pre.pk121-contenu').first.inner_text(), 'la version du cabinet sert encore')
    p.set_viewport_size({'width': 390, 'height': 844})
    s.aller('/packs-de-droit')
    p.wait_for_timeout(300)
    _sans_defilement(p, 'liste (390 px)')
    s.capture(sortie / 'P121pk-liste-390.png')
    s.propre('Packs de droit : liste, détail, adaptation, comparaison, retour à l’origine (1920, 390 px)')


PARCOURS = (('P121pk', 'Packs de droit : onze droits (version, relecture, pièces), pack allemand ouvert et marqué « à vérifier », version du cabinet de metier.json '
                       'enregistrée, comparée puis origine rétablie ; import signé sans attente (1920, 390 px)', p121pk_packs_de_droit),)
