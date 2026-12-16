"""5.6.122 (lot HV, HV2) : parcours P122n du banc ``scripts/parcours-navigateur.py`` — « Reprise après une nouvelle pièce ».

Vrai navigateur, données fictives (KERVILAC, MARTIN, DURAND, DOS-001), aucun service réel. Mise en place dans la base du banc : des
conclusions fictives importées comme projet (projet de départ connu), puis réécrites en partie par l'avocat dans le fichier ; une pièce
(relevé de factures) puis sa nouvelle version où un montant change. Déroulé :
- « Aujourd'hui » (affichage complet) montre la carte « Reprise après une nouvelle pièce » ;
- ``/reprise?id=…`` : quatre étapes (rattacher, sélectionner, mesurer l'effet, valider), trois textes par passage, la phrase réécrite par
  l'avocat en conflit (« Phrase validée : choix requis ») ;
- « Préparer dans la vue scindée » avant le choix : refus lisible (409 attendu) ; « Garder ma phrase », puis préparation : la vue scindée
  propose la ligne et le total corrigés, jamais la phrase validée ; l'original reste intact (octets identiques) ;
- « Déposer la note interne » : document Word déposé dans le dossier ;
- 390 px : aucun défilement horizontal ; thème sombre lisible.
Toute requête vers un autre hôte que le banc fait échouer le parcours. Captures : P122n-reprise.png, P122n-390.png.
"""
import hashlib
from pathlib import Path
import sys
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parent.parent


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _facteur():
    from parcours_delai import facteur
    return facteur()


def _semer(banc, dossier):
    """Projet de départ importé, version de l'avocat dans le fichier, pièce puis nouvelle version ; reprise signalée et mesurée."""
    import test_v56122_hv2 as T
    from agent import assertions5689 as A, reprise56122 as R
    base = '/Dossiers/%s' % dossier.name
    acte, piece = base + '/Conclusions fictives MARTIN.docx', base + '/Factures KERVILAC.docx'
    (dossier / 'Conclusions fictives MARTIN.docx').write_bytes(T.docx(T.ACTE_AVOCAT))
    v2 = T.docx(T.PIECE_V2)
    (dossier / 'Factures KERVILAC.docx').write_bytes(v2)
    with banc.desk() as d:
        A.importer_version(d, 'DOS-001', acte, T.docx(T.ACTE_DEPART), source_id='p122n-acte', categorie='projet')
        A.importer_version(d, 'DOS-001', piece, T.docx(T.PIECE_V1), source_id='p122n-piece', emetteur='MARTIN',
                           piece={'numero': '2', 'titre': 'Factures KERVILAC'})
        v = A.importer_version(d, 'DOS-001', piece, v2, source_id='p122n-piece')
        rid = R.signaler(d, 'DOS-001', v, ('avocate', 'avocat'))
        R.mesurer(d, rid)
    return rid, dossier / 'Conclusions fictives MARTIN.docx'


def p122n_reprise(banc, s):
    sys.path.insert(0, str(ROOT / 'scripts'))
    sys.path.insert(0, str(ROOT / 'tests'))
    import parcours_p109h as H
    f = _facteur()
    dossier = next(x for x in (banc.cloud / 'Dossiers').iterdir() if x.name.startswith('DOS-001'))
    rid, fichier_acte = _semer(banc, dossier)
    original = hashlib.sha256(fichier_acte.read_bytes()).hexdigest()
    p = s.page
    p.set_viewport_size({'width': 1920, 'height': 1080})
    s.connecter()

    # ---------------------------------------------------------------- 0. carte dans « Aujourd'hui »
    s.aller('/aujourdhui?affichage=complet')
    verifier('Reprise après une nouvelle pièce' in p.content(), 'P122n : carte de reprise absente d’Aujourd’hui')
    s.propre('Aujourd’hui')

    # ---------------------------------------------------------------- 1. quatre étapes, trois textes, conflit signalé
    s.aller('/reprise?' + urlencode({'id': rid}))
    p.wait_for_selector('.rp122-passage', timeout=20000 * f)
    titres = p.eval_on_selector_all('.rp122-etape h2', 'ns => ns.map(n => n.textContent)')
    verifier(len(titres) == 4 and 'Valider' in titres[3], 'P122n : étapes : %s' % titres)
    corps = p.inner_text('[data-rp122-corps]')
    for attendu in ('Nouvelle version de', 'Factures KERVILAC.docx', 'Projet de départ', 'Votre version', 'Proposition', 'Phrase validée : choix requis',
                    'Repérage des passages touchés', 'Contrôle des montants et du décompte'):
        verifier(attendu in corps, 'P122n : « %s » absent de la page' % attendu)
    conflit = p.locator('.rp122-conflit', has_text='demeure impayée').first
    verifier(conflit.locator('details.rp122-choix').evaluate('d => d.open'), 'P122n : choix du conflit non ouvert')
    s.propre('reprise affichée')

    # ---------------------------------------------------------------- 2. conflit à trancher avant d'appliquer
    p.locator('button', has_text='Préparer dans la vue scindée').click()
    p.wait_for_function("() => document.querySelector('[data-rp122-etat]').textContent.includes('choisissez avant')", timeout=10000 * f)
    attendues = [x for x in s.erreurs if '409' in x]
    verifier(len(attendues) == 1, 'P122n : refus du conflit non tranché : %s' % s.erreurs[:3])
    s.erreurs[:] = [x for x in s.erreurs if '409' not in x]
    conflit.locator('input[name="decision"][value="garder"]').check()
    conflit.locator('button', has_text='Retenir').click()
    p.wait_for_function("() => document.querySelector('[data-rp122-etat]').textContent.includes('à l’identique')", timeout=10000 * f)
    p.locator('.rp122').screenshot(path=str(Path(banc.sortie) / 'P122n-reprise.png'))
    p.locator('button', has_text='Préparer dans la vue scindée').click()
    p.wait_for_selector('.rp122-sortie a[href*="vue=scindee"]', timeout=10000 * f)
    verifier('Préparé dans la vue scindée' in p.inner_text('[data-rp122-corps]'), 'P122n : état de la sortie « Acte »')
    s.propre('acte préparé')
    with p.expect_navigation(timeout=20000 * f):
        p.locator('.rp122-sortie a[href*="vue=scindee"]').first.click()
    p.wait_for_selector('[data-vs122-propositions] .vs122-proposee', timeout=15000 * f)
    propositions = p.eval_on_selector_all('[data-vs122-propositions] .vs122-proposee', 'ns => ns.map(n => n.innerText)')
    verifier(len(propositions) == 2, 'P122n : propositions : %s' % [x[:80] for x in propositions])
    verifier(not any('demeure impayée' in x for x in propositions), 'P122n : la phrase validée est proposée au remplacement')
    verifier(hashlib.sha256(fichier_acte.read_bytes()).hexdigest() == original, 'P122n : l’original a été modifié')
    s.propre('vue scindée')

    # ---------------------------------------------------------------- 3. note interne
    s.aller('/reprise?' + urlencode({'id': rid}))
    p.wait_for_selector('.rp122-passage', timeout=20000 * f)
    p.locator('button', has_text='Déposer la note interne').click()
    p.wait_for_function("() => document.querySelector('[data-rp122-etat]').textContent.includes('jamais communiquée')", timeout=15000 * f)
    p.wait_for_function("() => document.querySelector('[data-rp122-corps]').textContent.includes('Note déposée dans le dossier')", timeout=10000 * f)
    verifier(any(x.name.startswith('Reprise après une nouvelle pièce') or 'Reprise' in x.name for x in dossier.rglob('*.docx')),
             'P122n : note interne absente du dossier : %s' % [x.name for x in dossier.rglob('*.docx')])
    s.propre('note interne')

    # ---------------------------------------------------------------- 4. 390 px et thème sombre
    p.set_viewport_size({'width': 390, 'height': 844})
    p.wait_for_timeout(400 * f)
    verifier(p.evaluate(H.SANS_DEFILEMENT), 'P122n : défilement horizontal à 390 px')
    p.screenshot(path=str(Path(banc.sortie) / 'P122n-390.png'))
    p.set_viewport_size({'width': 1920, 'height': 1080})
    p.emulate_media(color_scheme='dark')
    p.wait_for_timeout(300 * f)
    couleur = p.evaluate("() => getComputedStyle(document.querySelector('.rp122-raison')).color")
    fond = p.evaluate("() => getComputedStyle(document.querySelector('.rp122-etape')).backgroundColor")
    verifier(couleur != fond, 'P122n : raison illisible en thème sombre (%s sur %s)' % (couleur, fond))
    p.emulate_media(color_scheme='light')
    s.propre('P122n')


PARCOURS = (('P122n', 'Reprise après une nouvelle pièce : carte dans Aujourd’hui, rattachement et contexte, passages touchés avec trois textes, '
                      'phrase validée en conflit à trancher, modifications préparées dans la vue scindée, original intact, note interne, 390 px, sombre',
             p122n_reprise),)
