"""5.6.117 : parcours P117n du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun réseau).

Défaut signalé par l'avocat : la fenêtre des Notes agrandie (⤢) prend toute la page, mais le titre, le dossier et la zone de la note
restaient étroits (environ 520 px) à gauche. Vérifié à 1536 × 864 et 1920 × 1080, styles « Épuré » et « Classique » : fenêtre agrandie,
la zone de la note et le titre occupent au moins 85 % de la largeur utile de la fenêtre et la note gagne en hauteur ; fenêtre normale
inchangée ; aucun défilement horizontal.
"""
from pathlib import Path

import parcours_p109h as H

MESURE = """() => { const d = document.querySelector('dialog.n113-fenetre'), t = d.querySelector('textarea'), i = d.querySelector('input');
  const cs = getComputedStyle(d), utile = d.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight);
  return {fenetre: d.getBoundingClientRect().width, utile: utile, note: t.getBoundingClientRect().width, hauteur: t.getBoundingClientRect().height,
          titre: i.getBoundingClientRect().width, max: getComputedStyle(t).maxWidth, minh: getComputedStyle(t).minHeight, maxh: getComputedStyle(t).maxHeight, h: t.style.height}; }"""


def verifier(condition, message):
    H._nav().verifier(condition, message)


def p117n(banc, s):
    p = s.page
    s.connecter()
    for vue in ({'width': 1536, 'height': 864}, {'width': 1920, 'height': 1080}):
        for style in ('epure', 'classique'):
            p.set_viewport_size(vue)
            s.aller('/aujourdhui')
            p.evaluate("s => { document.documentElement.dataset.style = s; }", style)
            p.click('[data-n113-ouvrir]')
            p.wait_for_selector('dialog.n113-fenetre[open]', timeout=10000)
            normale = p.evaluate(MESURE)
            p.click('dialog.n113-fenetre .n113-plein')
            p.wait_for_selector('dialog.n113-fenetre.n113-grand')
            p.wait_for_timeout(200)
            m = p.evaluate(MESURE)
            lieu = '%s × %s, %s' % (vue['width'], vue['height'], style)
            verifier(m['fenetre'] >= vue['width'] - 40, 'fenêtre agrandie trop étroite (%s) : %s' % (lieu, m))
            verifier(m['note'] >= m['utile'] * 0.85, 'zone de la note étroite dans la fenêtre agrandie (%s) : %s' % (lieu, m))
            verifier(m['titre'] >= m['utile'] * 0.85, 'titre étroit dans la fenêtre agrandie (%s) : %s' % (lieu, m))
            verifier(m['hauteur'] > normale['hauteur'] + 40, 'la note ne gagne pas en hauteur (%s) : %s / %s' % (lieu, normale, m))
            verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (%s)' % lieu)
            H._visible(p, 'dialog.n113-fenetre .n113-barre button', 'barre d’actions de la note agrandie (%s)' % lieu)
            if vue['width'] == 1920 and style == 'epure':
                p.screenshot(path=str(Path(banc.sortie) / 'P117n-notes-agrandies.png'))
            p.click('dialog.n113-fenetre .n113-plein')
            p.wait_for_timeout(150)
            r = p.evaluate(MESURE)
            verifier(abs(r['note'] - normale['note']) < 2, 'fenêtre normale modifiée (%s) : %s / %s' % (lieu, normale, r))
            p.keyboard.press('Escape')
    s.propre('Notes agrandies sur toute la largeur')


PARCOURS = (('P117n', 'Notes : la fenêtre agrandie donne toute sa largeur au titre, au dossier et à la note', p117n),)
