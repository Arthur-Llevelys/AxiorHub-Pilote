"""5.6.122 (correctif « Relecture d'un Word face à une pièce ») : parcours P122o du banc ``scripts/parcours-navigateur.py``.

Vrai navigateur, données fictives (DOS-001, montants inventés), aucun service réel, aucun modèle. Mise en place dans la base du banc :
un projet Word fictif dans le dossier et une pièce fictive dans l'index du cabinet (dette brute corrigée, repère de page explicite).
Déroulé :
- vue scindée ouverte avec ``#confronter`` : le panneau « Confronter le projet à une pièce » est ouvert et liste la pièce ;
- « Relire » : une alerte « Dette brute à rapprocher » avec l'extrait de la pièce et sa page ; « Voir le paragraphe » cible le bloc ;
- « Corriger ce passage » puis « Appliquer en révision Word » : la copie de travail passe à une révision, le fichier du dossier reste intact ;
- une nouvelle pièce indexée apparaît dans « Aujourd'hui » (affichage Essentiel) sous « Pièces à rapprocher de vos projets Word » ;
  « Marquer comme lu » la retire, et elle ne revient pas au rechargement ;
- 390 px : aucun défilement horizontal dans la vue scindée.
Toute requête vers un autre hôte que le banc fait échouer le parcours. Captures : P122o-confronter.png, P122o-aujourdhui.png, P122o-390.png.
"""
import hashlib
from pathlib import Path
import sys
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parent.parent

PHRASE = 'La dette financière brute est de 260 000 €.'
APRES = 'La dette financière brute provisoire est de 290 000 €.'
GARDE = 'Le prix reste soumis à la validation contradictoire des comptes de réalisation.'
EXTRAIT = 'La dette financière brute corrigée atteint 290 000 €.'
TEXTE = '[Page 1]\nUn document fictif préparé pour ce seul parcours.\n[Page 2]\n' + EXTRAIT


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _facteur():
    from parcours_delai import facteur
    return facteur()


def _indexer(banc, path, texte, etag):
    from agent.index import DocumentIndex
    with banc.desk() as d:
        idx = DocumentIndex(d.c['state_dir'])
        try:
            idx.db.execute('INSERT OR REPLACE INTO docs VALUES(?,?,?,?,?,?)', ('DOS-001', path, etag, '2026-12-15', texte, ''))
            idx.db.commit()
        finally:
            idx.db.close()


def p122o_confronter(banc, s):
    sys.path.insert(0, str(ROOT / 'scripts'))
    sys.path.insert(0, str(ROOT / 'tests'))
    import parcours_p109h as H
    import test_v56122_scinde as scinde
    f = _facteur()
    dossier = next(x for x in (banc.cloud / 'Dossiers').iterdir() if x.name.startswith('DOS-001'))
    base = '/Dossiers/%s' % dossier.name
    fichier = dossier / 'Projet de cession fictif.docx'
    fichier.write_bytes(scinde.docx(PHRASE, GARDE))
    original = hashlib.sha256(fichier.read_bytes()).hexdigest()
    _indexer(banc, base + '/Correction de dette fictive.pdf', TEXTE, 'p122o-1')
    p = s.page
    p.set_viewport_size({'width': 1920, 'height': 1080})
    s.connecter()

    # ---------------------------------------------------------------- 1. panneau ouvert, pièce listée, relecture
    s.aller('/documents/edit?' + urlencode({'vue': 'scindee', 'path': base + '/Projet de cession fictif.docx', 'matter': 'DOS-001'}) + '#confronter')
    p.wait_for_selector('details[data-vs122-revue][open]', timeout=20000 * f)
    p.wait_for_function("() => document.querySelector('[data-vs122-revue] select').options.length > 1", timeout=20000 * f)
    options = p.eval_on_selector_all('[data-vs122-revue] select option', 'ns => ns.map(n => n.textContent)')
    verifier(any('Correction de dette fictive.pdf' in o for o in options), 'P122o : pièce absente de la liste : %s' % options)
    p.select_option('[data-vs122-revue] select', index=1)
    p.locator('[data-revue-lancer]').click()
    p.wait_for_selector('.v122-risque', timeout=15000 * f)
    risque = p.inner_text('.v122-risque')
    for attendu in ('Dette brute à rapprocher', EXTRAIT, 'p. 2', PHRASE):
        verifier(attendu in risque, 'P122o : « %s » absent de l’alerte : %s' % (attendu, risque[:300]))
    p.locator('.v122-risque button', has_text='Voir le paragraphe').click()
    verifier(p.locator('.vs122-vise').count() == 1, 'P122o : paragraphe non ciblé')
    p.locator('[data-vs122-revue]').screenshot(path=str(Path(banc.sortie) / 'P122o-confronter.png'))
    s.propre('relecture')

    # ---------------------------------------------------------------- 2. correction saisie, appliquée en révision
    p.locator('.v122-risque summary', has_text='Corriger ce passage').click()
    p.fill('.v122-risque textarea', APRES)
    p.locator('.v122-risque button', has_text='Appliquer en révision Word').click()
    p.wait_for_function("() => document.querySelector('[data-revue-etat]').textContent.includes('Relancez le contrôle')", timeout=15000 * f)
    p.wait_for_function("() => document.querySelector('[data-vs122-version]').textContent.includes('1 révision')", timeout=15000 * f)
    verifier(hashlib.sha256(fichier.read_bytes()).hexdigest() == original, 'P122o : le fichier du dossier a été modifié')
    s.propre('correction appliquée')

    # ---------------------------------------------------------------- 3. 390 px
    p.set_viewport_size({'width': 390, 'height': 844})
    p.wait_for_timeout(400 * f)
    verifier(p.evaluate(H.SANS_DEFILEMENT), 'P122o : défilement horizontal à 390 px')
    p.screenshot(path=str(Path(banc.sortie) / 'P122o-390.png'))
    p.set_viewport_size({'width': 1920, 'height': 1080})

    # ---------------------------------------------------------------- 4. nouvelle pièce signalée dans Aujourd'hui, puis classée
    _indexer(banc, base + '/Annexe fictive.txt', 'Disponibilité de 99,9 %.', 'p122o-2')
    s.aller('/aujourdhui?affichage=essentiel')
    p.wait_for_selector('[data-revue122-accueil] .v122-alerte', timeout=20000 * f)
    ligne = p.inner_text('[data-revue122-accueil] .v122-alerte')
    verifier('Nouvelle pièce' in ligne and 'Annexe fictive.txt' in ligne and 'Projet de cession fictif.docx' in ligne, 'P122o : alerte : %s' % ligne)
    p.locator('[data-revue122-accueil]').screenshot(path=str(Path(banc.sortie) / 'P122o-aujourdhui.png'))
    p.locator('[data-revue122-accueil] button', has_text='Marquer comme lu').click()
    p.wait_for_function("() => !document.querySelector('[data-revue122-accueil] .v122-alerte')", timeout=10000 * f)
    s.aller('/aujourdhui?affichage=essentiel')
    p.wait_for_timeout(1500 * f)
    verifier(p.locator('[data-revue122-accueil] .v122-alerte').count() == 0, 'P122o : alerte revenue après « Marquer comme lu »')
    s.propre('P122o')


PARCOURS = (('P122o', 'Relecture d’un Word face à une pièce : panneau de la vue scindée, alerte avec extrait et page, paragraphe ciblé, '
                      'correction saisie appliquée en révision, fichier du dossier intact, pièce nouvelle dans Aujourd’hui puis classée, 390 px',
             p122o_confronter),)
