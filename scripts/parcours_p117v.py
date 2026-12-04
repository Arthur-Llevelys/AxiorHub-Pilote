"""5.6.117 : parcours P117va à P117vc du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun réseau).

Défauts signalés par l'avocat sur le volet de l'assistant (version 5.6.116) :
- P117va — thème sombre « Épuré » : « Envoyer l'instruction » écrit en blanc sur un fond presque blanc. Contraste mesuré dans le
  navigateur entre le texte et le fond du bouton : au moins 4,5:1, en sombre et en clair.
- P117vb — « Historique » ouvre un volet À GAUCHE de l'assistant (1536 × 864 et 1920 × 1080) : le volet est visible, entièrement à gauche
  de l'assistant et sans le recouvrir ; la saisie et Envoyer restent visibles ; la discussion choisie s'affiche dans la zone centrale
  de l'assistant, la liste restant visible avec la ligne choisie marquée ; « × » ferme le volet. À 900 px, présentation d'avant.
- P117vc — « Ouvrir en grand » : la discussion (ou la nouvelle discussion) occupe la colonne de droite, à côté de la liste, même avec
  la note « discussions sans auteur » de l'administrateur ; « Réduire » revient à la page de départ et rouvre l'assistant en volet,
  sur la même discussion ; aucun défilement horizontal à 375 px.
"""
from pathlib import Path

import parcours_p109h as H

CONTRASTE = """(sel) => { const n = document.querySelector(sel); if (!n) return null;
  const rgb = c => (c.match(/[\\d.]+/g) || [0, 0, 0]).map(Number);
  const lum = c => { const v = c.slice(0, 3).map(x => { x /= 255; return x <= 0.04045 ? x / 12.92 : Math.pow((x + 0.055) / 1.055, 2.4); }); return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]; };
  let fond = null; for (let x = n; x; x = x.parentElement) { const c = rgb(getComputedStyle(x).backgroundColor); if (c.length < 4 || c[3] > 0.5) { fond = c; break; } }
  const t = lum(rgb(getComputedStyle(n).color)), f = lum(fond || [255, 255, 255]); return (Math.max(t, f) + 0.05) / (Math.min(t, f) + 0.05); }"""
BOITE = "(sel) => { const n = document.querySelector(sel); if (!n) return null; const r = n.getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom]; }"


def _nav():
    return H._nav()


def verifier(condition, message):
    _nav().verifier(condition, message)


def _style(p, style, theme):
    p.evaluate("([s, t]) => { document.documentElement.dataset.style = s; document.documentElement.dataset.theme = t; }", [style, theme])
    p.wait_for_timeout(150)


def p117va(banc, s):
    p = s.page
    p.set_viewport_size({'width': 1536, 'height': 864})
    s.connecter()
    s.aller('/aujourdhui')
    p.click('#ws-ai-launcher')
    p.wait_for_selector('#ws-ai-dock:not([hidden]) #ws-ai-send')
    for style in ('epure', 'classique'):
        for theme in ('dark', 'light'):
            _style(p, style, theme)
            c = p.evaluate(CONTRASTE, '#ws-ai-send')
            verifier(c is not None and c >= 4.5, '« Envoyer l’instruction » illisible en %s %s : contraste %s' % (style, theme, c))
    _style(p, 'epure', 'dark')
    p.locator('#ws-ai-dock .ws-ai-sendrow').screenshot(path=str(Path(banc.sortie) / 'P117va-envoyer-sombre.png'))
    s.propre('bouton Envoyer en thème sombre')


def p117vb(banc, s):
    p = s.page
    sortie = Path(banc.sortie)
    p.set_viewport_size({'width': 1536, 'height': 864})
    s.connecter()
    compte = getattr(banc, 'compte_actif', None) or 'cabinet'
    H.semer_fil(banc, compte)
    for nom, vue in (('1536', {'width': 1536, 'height': 864}), ('1920', {'width': 1920, 'height': 1080})):
        p.set_viewport_size(vue)
        s.aller('/aujourdhui')
        p.evaluate("() => { try { Object.keys(sessionStorage).filter(k => k.indexOf('h109-vue') === 0).forEach(k => sessionStorage.removeItem(k)); } catch (e) {} }")
        p.click('#ws-ai-launcher')
        p.wait_for_selector('#ws-ai-dock:not([hidden]) #h109-historique')
        p.click('#h109-historique')
        p.wait_for_selector('#ws-ai-dock.h117-cote > #h109-panneau:not([hidden]) .h109-ligne')
        volet, dock = p.evaluate(BOITE, '#h109-panneau'), p.evaluate(BOITE, '#ws-ai-dock')
        verifier(volet[2] <= dock[0] + 1, 'le volet Historique n’est pas à gauche de l’assistant (%s / %s) à %s' % (volet, dock, nom))
        verifier(volet[0] >= 0 and volet[2] - volet[0] >= 260, 'volet Historique coupé ou trop étroit (%s) à %s' % (volet, nom))
        for sel in ('#ws-ai-question', '#ws-ai-send', '#h109-panneau .h109-ligne button'):
            H._visible(p, sel, 'historique en volet à gauche (%s)' % nom)
        p.click('#h109-panneau .h109-ligne button')
        p.wait_for_selector('#ws-ai-dock .ws-ai-body > .h109-fil-volet:not([hidden]) .h109-message')
        verifier('Analyse la clause' in p.inner_text('#ws-ai-dock .ws-ai-body > .h109-fil-volet'), 'discussion absente de la zone centrale (%s)' % nom)
        verifier(p.is_visible('#h109-panneau .h109-ligne.h109-choisi'), 'liste masquée ou ligne choisie non marquée (%s)' % nom)
        H._visible(p, '#ws-ai-send', 'discussion ouverte (%s)' % nom)
        c = p.evaluate(CONTRASTE, '#ws-ai-dock .ws-ai-body > .h109-fil-volet .h109-texte')
        verifier(c is not None and c >= 4.5, 'texte de la discussion trop pâle : contraste %s (%s)' % (c, nom))
        p.screenshot(path=str(sortie / ('P117vb-historique-gauche-%s.png' % nom)))
        p.click('#h109-panneau .h117-fermer-volet')
        verifier(not p.is_visible('#h109-panneau'), 'le volet ne se ferme pas (%s)' % nom)
        verifier(p.get_attribute('#h109-historique', 'aria-expanded') == 'false', 'état du bouton Historique non rendu (%s)' % nom)
        p.keyboard.press('Escape')
    # écran étroit : présentation d'avant, dans l'assistant
    p.set_viewport_size({'width': 900, 'height': 900})
    s.aller('/aujourdhui')
    p.click('#ws-ai-launcher')
    p.wait_for_selector('#ws-ai-dock:not([hidden]) #h109-historique')
    p.click('#h109-historique')
    p.wait_for_selector('#ws-ai-dock .ws-ai-body > #h109-panneau:not([hidden]) .h109-ligne')
    verifier(p.locator('#ws-ai-dock.h117-cote').count() == 0, 'volet latéral sur un écran étroit')
    verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal à 900 px')
    s.propre('Historique en volet à gauche')


def p117vc(banc, s):
    p = s.page
    p.set_viewport_size({'width': 1536, 'height': 864})
    s.connecter()
    compte = getattr(banc, 'compte_actif', None) or 'cabinet'
    tid = H.semer_fil(banc, compte)
    with banc.desk() as d:   # une discussion ancienne sans auteur : l'administrateur voit la note « à attribuer »
        quand = d.now()
        d.db.execute('INSERT INTO assistant_threads(id,scope,matter,mail_key,title,created,updated) VALUES(?,?,?,?,?,?,?)',
                     ('f' * 32, 'cabinet', '', '', 'Discussion ancienne sans auteur', quand, quand))
        d.db.commit()
    # Ouvrir en grand depuis le volet, sur la discussion choisie
    s.aller('/dossiers')
    p.click('#ws-ai-launcher')
    p.wait_for_selector('#ws-ai-dock:not([hidden]) #h109-historique')
    p.click('#h109-historique')
    p.wait_for_selector('#h109-panneau .h109-ligne button')
    p.click('#h109-panneau .h109-ligne button')
    p.wait_for_selector('#ws-ai-dock .h109-fil-volet:not([hidden]) .h109-message')
    p.click('#h109-grand')
    p.wait_for_selector('[data-h109-detail]')
    verifier('thread=' + tid in p.url, 'la vue agrandie n’ouvre pas la discussion choisie')
    liste, detail = p.evaluate(BOITE, '.h109-liste'), p.evaluate(BOITE, '.h109-detail')
    largeur = p.evaluate('document.documentElement.clientWidth')
    verifier(detail[0] >= liste[2] - 1 and abs(detail[1] - liste[1]) < 40, 'la discussion n’est pas à droite de la liste (%s / %s)' % (liste, detail))
    verifier(detail[2] - detail[0] >= largeur * 0.4, 'la discussion n’occupe pas la largeur de la page (%s px sur %s)' % (detail[2] - detail[0], largeur))
    verifier(p.locator('.h109-liste .h109-attribuer').count() == 1, 'note « à attribuer » sortie de la colonne de la liste')
    H._visible(p, '[data-h109-reduire]', 'vue agrandie')
    p.screenshot(path=str(Path(banc.sortie) / 'P117vc-vue-agrandie.png'))
    # nouvelle discussion : même disposition
    s.aller('/assistant?vue=historique')
    liste, detail = p.evaluate(BOITE, '.h109-liste'), p.evaluate(BOITE, '.h109-detail')
    verifier(detail[0] >= liste[2] - 1 and abs(detail[1] - liste[1]) < 40, 'nouvelle discussion sous la liste (%s / %s)' % (liste, detail))
    # Réduire : retour à la page de départ, assistant rouvert en volet sur la même discussion
    s.aller('/assistant?vue=historique&thread=' + tid)
    p.click('[data-h109-reduire]')
    p.wait_for_url('**/dossiers**')
    p.wait_for_selector('#ws-ai-dock:not([hidden]) .h109-fil-volet:not([hidden]) .h109-message', timeout=8000)
    verifier('Analyse la clause' in p.inner_text('#ws-ai-dock .h109-fil-volet'), 'Réduire ne rouvre pas la discussion dans le volet')
    p.keyboard.press('Escape')
    p.set_viewport_size({'width': 375, 'height': 812})
    s.aller('/assistant?vue=historique&thread=' + tid)
    verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal de la vue agrandie à 375 px')
    s.propre('Ouvrir en grand et Réduire')


PARCOURS = (('P117va', 'Assistant : « Envoyer l’instruction » lisible en thème sombre et clair (Épuré, Classique)', p117va),
            ('P117vb', 'Assistant : Historique en volet à gauche, discussion au centre, fermeture ; présentation d’avant sur écran étroit', p117vb),
            ('P117vc', 'Assistant : Ouvrir en grand sur toute la largeur (discussion à droite de la liste), Réduire rouvre le volet', p117vc))
