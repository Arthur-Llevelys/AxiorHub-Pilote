"""5.6.122 (lot CJ5, cahier joint § 39, A1 à A3) : parcours P122i du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données
fictives, aucun service réel ni registre interrogé).

Synthèse d'un dossier fictif, panneau « Contrôles du dossier (sans IA) » :
1. « Vérifier à la date du contrat » : article 145 du CPC aux 31 août et 1er septembre 2025 → versions différentes, question transitoire ;
2. « Contrôler le prix » : annexes fictives de la recette → 980 000 €, variante avec ajout de trésorerie → question ;
3. registre étranger en relevé manuel (Suisse, numéro IDE calculé, page du registre officiel) : comparaison côte à côte, seul le champ coché
   est reporté sur la partie, décision journalisée ;
4. 390 px sans défilement horizontal ; thème sombre ; captures.
"""
from pathlib import Path
import uuid

import parcours_delai

ACTEUR = ('cabinet', 'administrateur')
SANS_DEFILEMENT = 'document.documentElement.scrollWidth <= window.innerWidth + 1'
MONTANTS = {'valeur_entreprise': '1200000', 'dette_brute': '260000', 'tresorerie': '60000', 'bfr_constate': '145000', 'bfr_cible': '165000'}


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def ide():
    for i in range(10):
        base = '1012345%d' % i
        reste = 11 - sum(int(c) * p for c, p in zip(base, (5, 4, 3, 2, 7, 6, 5, 4))) % 11
        cle = 0 if reste == 11 else reste
        if cle != 10:
            return 'CHE-%s.%s.%s%d' % (base[:3], base[3:6], base[6:], cle)


def _attendre(p, selecteur, texte):
    p.wait_for_function("([s, t]) => [...document.querySelectorAll(s)].some(x => (x.innerText || '').includes(t))", arg=[selecteur, texte],
                        timeout=int(15000 * parcours_delai.facteur()))


def p122i_controles(banc, s):
    p = s.page
    sortie = Path(getattr(banc, 'sortie', '.') or '.')
    p.set_viewport_size({'width': 1440, 'height': 950})
    s.connecter()
    with banc.desk() as d:
        from agent import dossiers5697 as D, fiche5698 as F
        ident = D.creer(d, ACTEUR, {'titre': 'DURAND c/ ZORVAL', 'client': 'DURAND'}, uuid.uuid4().hex)['id']
        partie = F.ajouter_partie(d, ACTEUR, ident, {'nom': 'ZORVAL', 'role': 'adverse', 'type_personne': 'morale',
                                                     'adresse': 'Ancienne adresse, Lausanne, Suisse'}, uuid.uuid4().hex)
    s.aller('/dossier?id=%s' % ident)
    panneau = p.locator('details.v122-controles')
    verifier(panneau.count() == 1, 'panneau « Contrôles du dossier » absent de la Synthèse')
    panneau.locator('summary').click()

    # ------------------------------------------------------------------ 1. textes à la date du contrat
    f = panneau.locator('form[data-v122-route="date"]')
    f.locator('[name="reference"]').fill('article 145 du code de procédure civile')
    f.locator('[name="date_contrat"]').fill('2025-08-31')
    f.locator('[name="date_comparaison"]').fill('2025-09-01')
    f.locator('button[type="submit"]').click()
    _attendre(p, 'form[data-v122-route="date"] .v122-resultat', 'Versions différentes')
    texte = f.inner_text()
    for attendu in ('LEGIARTI000006410268', 'LEGIARTI000051869339', 'Question transitoire', 'compétence territoriale'):
        verifier(attendu in texte, 'date du contrat : « %s » absent' % attendu)
    s.capture(sortie / 'P122i-date-1440.png')
    s.propre('Vérifier à la date du contrat')

    # ------------------------------------------------------------------ 2. prix
    f = panneau.locator('form[data-v122-route="prix"]')
    for poste, montant in MONTANTS.items():
        bloc = f.locator('[data-poste="%s"]' % poste)
        bloc.locator('[name="montant"]').fill(montant)
        bloc.locator('[name="date"]').fill('2026-06-30')
        bloc.locator('[name="clause"]').fill('Convention v3 § 4')
        bloc.locator('[name="emplacement"]').fill('Annexe 2')
    f.locator('button[type="submit"]').click()
    _attendre(p, 'form[data-v122-route="prix"] .v122-resultat', '980 000 €')
    verifier('Calcul indicatif' in f.inner_text(), 'prix : statut « Calcul indicatif » absent')
    f.locator('[name="ajout_tresorerie"]').check()
    f.locator('button[type="submit"]').click()
    _attendre(p, 'form[data-v122-route="prix"] .v122-resultat', '1 040 000 €')
    verifier('autre somme' in f.inner_text(), 'prix : question sur l’ajout de trésorerie absente')
    s.capture(sortie / 'P122i-prix-1440.png')
    s.propre('Contrôler le prix')

    # ------------------------------------------------------------------ 3. registre étranger (relevé manuel)
    f = panneau.locator('form[data-v122-route="registre/releve"]')
    f.locator('[name="partie"]').select_option(partie['id'])
    f.locator('[name="pays"]').select_option('CH')
    f.locator('[name="numero"]').fill(ide())
    f.locator('[name="url"]').fill('https://www.zefix.ch/fr/search/entity/list')
    f.locator('[name="lu_le"]').fill('2026-12-14')
    f.locator('[name="nom"]').fill('ZORVAL SA')
    f.locator('[name="adresse"]').fill('Rue fictive 1, 1003 Lausanne')
    f.locator('[name="canton"]').fill('VD')
    f.locator('button[type="submit"]').click()
    _attendre(p, 'form[data-v122-route="registre/releve"] .v122-resultat', 'relevé manuel sur www.zefix.ch')
    verifier('pas un défaut de pouvoir' in f.inner_text(), 'pouvoirs non relevés : avertissement absent')
    f.locator('input[name="retenus"][value="nom"]').uncheck()
    f.locator('input[name="retenus"][value="adresse"]').check()
    with p.expect_response(lambda r: '/registre/appliquer' in r.url, timeout=int(15000 * parcours_delai.facteur())) as rep:
        f.locator('[data-v122-appliquer]').click()
    verifier(rep.value.ok, 'report refusé : %s' % rep.value.text()[:200])
    _attendre(p, 'form[data-v122-route="registre/releve"] .v122-sortie', 'Partie mise à jour')
    with banc.desk() as d:
        from agent import controles56122 as C, fiche5698 as F
        apres = next(x for x in F.parties(d, ACTEUR, ident)['parties'] if x['id'] == partie['id'])
        verifier((apres['nom'], apres['adresse']) == ('ZORVAL', 'Rue fictive 1, 1003 Lausanne'), 'seule l’adresse cochée devait être reportée')
        verifier(len(C.decisions(d, ident)) == 1, 'décision non journalisée')
    s.capture(sortie / 'P122i-registre-1440.png')
    s.propre('Registre étranger : relevé manuel')

    # ------------------------------------------------------------------ 4. 390 px et thème sombre
    p.set_viewport_size({'width': 390, 'height': 844})
    p.wait_for_timeout(300)
    verifier(p.evaluate(SANS_DEFILEMENT), 'défilement horizontal à 390 px (contrôles du dossier)')
    s.capture(sortie / 'P122i-390.png')
    p.emulate_media(color_scheme='dark')
    p.set_viewport_size({'width': 1440, 'height': 950})
    p.wait_for_timeout(200)
    s.capture(sortie / 'P122i-sombre.png')
    p.emulate_media(color_scheme='light')
    s.propre('Contrôles du dossier : 390 px et sombre')


PARCOURS = (('P122i', 'Contrôles du dossier sans IA : textes à la date du contrat (CPC 145), prix de cession (980 000 €), registre étranger en '
             'relevé manuel (Suisse) avec report du seul champ coché, 390 px, sombre', p122i_controles),)
