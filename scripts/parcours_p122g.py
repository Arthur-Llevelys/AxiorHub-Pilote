"""5.6.122 (AD13) : parcours P122g du banc ``scripts/parcours-navigateur.py`` — complément Outlook à côté du complément Word.

Vrai navigateur, données fictives, aucun service réel. Le volet Outlook charge Office.js depuis le CDN de Microsoft : le banc refusant
toute requête externe, il n'est pas ouvert ici (ses en-têtes, sa lecture du message, le dossier proposé, les dates relevées et la réponse
préparée sans envoi sont couverts par ``tests/test_v56122_outlook.py``). Déroulé :
- page « Complément Word » : section « Complément Outlook » (rien n'est envoyé, lecture du message ouvert au clic), bouton du manifeste
  Outlook, installation dans Outlook, lien d'aperçu du volet ;
- le manifeste Outlook se télécharge (application de messagerie, permission de lecture seulement) ;
- 390 px : page sans défilement horizontal.
"""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _facteur():
    from parcours_delai import facteur
    return facteur()


def p122g_complement_outlook(banc, s):
    sys.path.insert(0, str(ROOT / 'scripts'))
    import parcours_p109h as H
    f = _facteur()
    p = s.page
    p.set_viewport_size({'width': 1920, 'height': 1080})
    s.connecter()
    s.aller('/complement-word')
    section = p.locator('#complement-outlook')
    verifier(section.count() == 1, 'section « Complément Outlook » absente')
    texte = section.inner_text()
    for t in ('il n’envoie rien', 'Ajouter un complément personnalisé', 'dates relevées'):
        verifier(t in texte, 'absent de la section Outlook : %s' % t)
    verifier(section.locator('a[href$="/complement-word/outlook"]').count() == 1, 'lien d’aperçu du volet Outlook absent')
    with p.expect_download(timeout=30000 * f) as dl:
        section.locator('button[data-api="m5636/office/outlook-manifeste"]').click()
    chemin = dl.value.path()
    xml = Path(chemin).read_text(encoding='utf-8')
    verifier(dl.value.suggested_filename == 'manifest-outlook.xml', 'nom du manifeste Outlook : %s' % dl.value.suggested_filename)
    verifier('xsi:type="MailApp"' in xml and '<Permissions>ReadItem</Permissions>' in xml, 'manifeste Outlook inattendu')
    s.propre('Complément Outlook')
    p.set_viewport_size({'width': 390, 'height': 844})
    s.aller('/complement-word')
    p.wait_for_timeout(300 * f)
    verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal à 390 px : complément Word et Outlook')
    p.set_viewport_size({'width': 1920, 'height': 1080})
    s.propre('P122g')


PARCOURS = (('P122g', 'Complément Outlook : section, installation, manifeste téléchargé (lecture seule, rien n’envoyé), 390 px',
             p122g_complement_outlook),)
