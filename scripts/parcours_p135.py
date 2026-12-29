"""5.6.135 : parcours de navigateur « Codes officiels » (Paramètres › Recherche juridique) : absents, installés, installation lancée."""
from pathlib import Path
from unittest.mock import patch

from parcours_p130 import SANS_DEFILEMENT, _sombre, verifier


def p135c_codes(banc, s):
    """Sans la copie : la conséquence et la taille du téléchargement sont dites. Avec elle : date des données et gestes. Un clic lance l'installation, une seule fois."""
    from parcours_delai import facteur
    p, sortie = s.page, Path(banc.sortie)
    p.set_viewport_size({'width': 1280, 'height': 900})
    s.connecter()

    def ouvrir():
        s.aller('/parametres?rubrique=recherche')
        p.evaluate("() => { let x = document.querySelector('#codes135'); while (x) { if (x.tagName === 'DETAILS') x.open = true; x = x.parentElement; } }")
        p.locator('#codes135').scroll_into_view_if_needed()
    ouvrir()
    dit = p.locator('#codes135').inner_text()
    verifier('ni règle ni date limite' in dit and '1,3 Go' in dit and '12 Go' in dit, 'P135c : conséquence ou taille absente : %s' % dit[:200])
    verifier(p.locator('#codes135 button').count() == 1, 'P135c : un seul geste attendu avant l’installation')
    s.capture(sortie / 'P135c-absents.png')
    p.set_viewport_size({'width': 380, 'height': 820})
    p.wait_for_timeout(300)
    verifier(p.evaluate(SANS_DEFILEMENT), 'P135c : défilement horizontal (380 px)')
    p.locator('#codes135').scroll_into_view_if_needed()
    s.capture(sortie / 'P135c-380.png')
    p.set_viewport_size({'width': 1280, 'height': 900})
    with p.expect_response(lambda r: r.url.endswith('m5636/codes'), timeout=20000 * facteur()) as recu:
        p.locator('#codes135 button').click()
    verifier(recu.value.status == 200, 'P135c : lancement refusé (%s) %s' % (recu.value.status, recu.value.text()[:200]))
    p.wait_for_timeout(2000 * facteur())      # la page se recharge d'elle-même
    ouvrir()
    verifier('Installation en cours' in p.locator('#codes135').inner_text() and not p.locator('#codes135 button').count(), 'P135c : installation non signalée, ou relançable')
    with banc.desk() as d:
        verifier(d.db.execute("SELECT COUNT(*) FROM jobs WHERE kind='legi56126_telecharger'").fetchone()[0] == 1, 'P135c : une seule installation attendue')
        d.db.execute("DELETE FROM jobs WHERE kind='legi56126_telecharger'")
        d.db.commit()
    pret = {'articles': 1186435, 'codes': ['LEGITEXT000006070721'], 'textes': 60904, 'importe_le': '2026-12-29', 'au': '2020-01-06', 'cherchable': True}
    with patch('agent.legi56126.etat', return_value=pret):
        ouvrir()
        dit = p.locator('#codes135').inner_text()
        verifier('06/01/2020' in dit and 'plus d’une semaine' in dit and '1 186 435' in dit.replace('\u202f', ' ').replace('\xa0', ' '), 'P135c : date ou ancienneté absente : %s' % dit[:300])
        verifier(p.locator('#codes135 button').count() == 2, 'P135c : « Mettre à jour » et la mise à jour hebdomadaire attendus')
        s.capture(sortie / 'P135c-installes.png')
        _sombre(banc, s, 'P135c-sombre.png')
    s.propre('Codes officiels')


def p135t_travaux(banc, s):
    """Rédiger › Modèles : dix travaux et deux méthodes communes ; la consigne du cabinet s'enregistre et revient après rechargement."""
    from parcours_delai import facteur
    p, sortie = s.page, Path(banc.sortie)
    p.set_viewport_size({'width': 1280, 'height': 900})
    s.connecter()
    s.aller('/production?vue=modeles')
    verifier(p.locator('#travaux135 .travaux135-fiche').count() == 12, 'P135t : douze fiches attendues')
    f = p.locator('#travail-mise_en_demeure')
    f.locator('> summary').click()
    dit = f.inner_text()
    verifier('D441-5' in dit and 'Points contrôlés' in dit and 'Plan suivi' in dit, 'P135t : fiche incomplète : %s' % dit[:300])
    s.capture(sortie / 'P135t-fiche.png')
    verifier('Trame suivie' in dit and 'Proposition à valider' in dit, 'P135t : trame ou proposition absente : %s' % dit[:300])
    f.locator('.travaux135-trame > summary').last.click()
    verifier('Je vous mets en demeure' in f.locator('.travaux135-trame > pre').last.inner_text(), 'P135t : trame illisible')
    s.capture(sortie / 'P135t-trame.png')
    f.locator('textarea[name="consignes"]').fill('Toujours proposer un échéancier.')
    with p.expect_response(lambda r: r.url.endswith('m5636/travaux'), timeout=20000 * facteur()) as recu:
        f.locator('form:has(textarea[name="consignes"]) button[type="submit"]').click()
    verifier(recu.value.status == 200, 'P135t : enregistrement refusé (%s) %s' % (recu.value.status, recu.value.text()[:200]))
    p.wait_for_timeout(2000 * facteur())
    s.aller('/production?vue=modeles')
    verifier(p.locator('#travail-mise_en_demeure textarea[name="consignes"]').input_value() == 'Toujours proposer un échéancier.', 'P135t : consigne perdue')
    verifier('Consignes du cabinet' in p.locator('#travail-mise_en_demeure > summary').inner_text(), 'P135t : consigne non signalée sur la fiche fermée')
    p.set_viewport_size({'width': 380, 'height': 820})
    p.wait_for_timeout(300)
    p.locator('#travail-mise_en_demeure > summary').click()
    p.locator('#travail-mise_en_demeure .travaux135-trame > summary').last.click()
    verifier(p.evaluate(SANS_DEFILEMENT), 'P135t : défilement horizontal (380 px)')
    s.capture(sortie / 'P135t-380.png')
    p.set_viewport_size({'width': 1280, 'height': 900})
    _sombre(banc, s, 'P135t-sombre.png')
    s.propre('Travaux fréquents')


PARCOURS = (('P135t', 'Travaux fréquents : dix fiches, consigne du cabinet enregistrée', p135t_travaux), ('P135c', 'Codes officiels : absents, installés, installation lancée une seule fois', p135c_codes),)
