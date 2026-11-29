"""5.6.113 (lot 8) : parcours P113n du banc ``scripts/parcours-navigateur.py`` dans un vrai navigateur ; données fictives (DOS-001,
DURAND, MARTIN), faux modèle du banc, aucun réseau, aucun service réel.

P113n-notes : icône « Notes » à côté de « Pause » dans l'en-tête d'Aujourd'hui ; fenêtre ouverte sans bloquer la page (dialog non modal) ;
« Lire par l'IA » et « Retenir » ; dictée et note vocale (micro simulé), transcription par la dictée du cabinet (réponse simulée) ; image jointe (SVG refusé) ; schéma Excalidraw dans son cadre ;
déplacement par la barre et position retrouvée après rechargement ; saisie enregistrée toute seule ; rattachement à un dossier par recherche ;
commande « / » traitée en tâche de fond (faux modèle) et réponse insérée ; historique et recherche sans accents ; à 390 px, fenêtre plein
écran sans défilement horizontal ; aucune requête hors du banc, aucune erreur JavaScript ni de politique de sécurité.
Lancement seul : ``python scripts/parcours_p113n.py [--navigateur msedge] [--sortie DOSSIER]``.
"""
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
NAV = None


def _nav():
    if NAV is not None:
        return NAV
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _etape(texte):
    print('    · %s' % texte, flush=True)


def _reponse_banc(corps):
    """Faux modèle : réponse à une commande « / » (champ ``consigne``) ou propositions de mémoire (champ ``note_de_la_personne``)."""
    for message in corps.get('messages') or []:
        try:
            donnees = json.loads(message.get('content') or '')
        except (TypeError, ValueError):
            continue
        if isinstance(donnees, dict) and 'consigne' in donnees:
            return json.dumps({'reponse': 'Résumé fictif : visite d’expertise, fissures à documenter.'})
        if isinstance(donnees, dict) and 'note_de_la_personne' in donnees:
            return json.dumps({'propositions': [{'nature': 'fait', 'portee': 'dossier', 'texte': 'L’expert judiciaire visitera le bâtiment le 3 mars.'}]})
    return _nav().reponse_fictive(corps)


def _notes(banc):
    with banc.desk() as d:
        return [dict(r) for r in d.db.execute('SELECT id, titre, texte, dossier, partage, revision FROM notes56113 ORDER BY id')]


def _pieces(banc):
    with banc.desk() as d:
        return d.db.execute('SELECT COUNT(*) FROM notes56113_pieces').fetchone()[0]


def _attendre(p, expression, quoi, delai=15000):
    try:
        p.wait_for_function(expression, timeout=delai)
    except Exception:   # noqa: BLE001 — délai dépassé : motif métier
        raise _nav().Echec('P113n : %s' % quoi) from None


MICRO_SIMULE = r"""(() => {
  // 5.6.113 : micro simulé (oscillateur) : aucun vrai micro, aucun son capté. Le micro commun (window.axiorhubMic) reçoit le même flux.
  const flux = () => { const ctx = new AudioContext(); const o = ctx.createOscillator(), d = ctx.createMediaStreamDestination();
    o.frequency.value = 440; o.connect(d); o.start(); ctx.resume(); return Promise.resolve(d.stream); };
  if (navigator.mediaDevices) navigator.mediaDevices.getUserMedia = flux;
  let mic;
  Object.defineProperty(window, 'axiorhubMic', {configurable: true, get() { return mic; }, set(v) { mic = Object.assign({}, v, {stream: flux}); }});
})();"""


def ouvrir(s):
    p = s.page
    p.click('[data-n113-ouvrir]')
    p.wait_for_selector('dialog.n113-fenetre[open]', timeout=10000)


def p113n_notes(banc, s):
    nav = _nav()
    banc.modele.reponse = _reponse_banc
    p = s.page
    p.add_init_script(MICRO_SIMULE)
    p.set_viewport_size({'width': 1366, 'height': 900})
    s.connecter()
    s.aller('/aujourdhui')
    s.propre('Aujourd’hui')
    _etape('icône « Notes » à côté de « Pause »')
    ordre = p.evaluate("""() => { const c = document.querySelector('.a89-commandes'); if (!c) return null;
        const t = [...c.querySelectorAll('#a92-pause, [data-n113-ouvrir]')]; return t.map(n => n.matches('[data-n113-ouvrir]') ? 'notes' : 'pause'); }""")
    verifier(ordre == ['pause', 'notes'], 'P113n : bouton Notes absent ou mal placé : %s' % ordre)
    verifier(p.locator('[data-n113-ouvrir] svg').count() == 1, 'P113n : icône absente')

    _etape('ouverture non modale : la page reste utilisable')
    ouvrir(s)
    modale = p.evaluate("() => document.querySelector('dialog.n113-fenetre').matches(':modal')")
    verifier(modale is False, 'P113n : la fenêtre est modale')
    _attendre(p, "() => document.activeElement && /n113-saisie/.test(document.activeElement.className)", 'le focus n’est pas dans le champ de la note', 3000)
    p.click('#a92-pause', trial=True)                                    # un contrôle de la page reste cliquable fenêtre ouverte

    _etape('déplacement par la barre, position mémorisée')
    avant = p.locator('dialog.n113-fenetre').bounding_box()
    barre = p.locator('.n113-barre').bounding_box()
    p.mouse.move(barre['x'] + 30, barre['y'] + barre['height'] / 2)
    p.mouse.down()
    p.mouse.move(barre['x'] - 250, barre['y'] + 120, steps=8)
    p.mouse.up()
    apres = p.locator('dialog.n113-fenetre').bounding_box()
    verifier(abs((apres['x'] - avant['x']) + 280) < 6 and abs((apres['y'] - avant['y']) - (120 - barre['height'] / 2)) < 8,
             'P113n : la fenêtre n’a pas suivi la souris (%s → %s)' % (avant, apres))
    p.keyboard.press('Escape')
    p.wait_for_timeout(300)
    verifier(p.locator('dialog.n113-fenetre[open]').count() == 0, 'P113n : Échap ne ferme pas la fenêtre')
    verifier(p.evaluate('() => document.activeElement && document.activeElement.hasAttribute("data-n113-ouvrir")'), 'P113n : focus non rendu au bouton')
    p.wait_for_timeout(1200)                                             # mémorisation (800 ms) partie au serveur
    with banc.desk() as d:
        pos = d.db.execute('SELECT x, y FROM notes56113_fenetres').fetchone()
    verifier(pos is not None and abs(pos['x'] - round(apres['x'])) <= 2, 'P113n : position non mémorisée (%s)' % (dict(pos) if pos else None))

    _etape('saisie enregistrée toute seule, rattachement par recherche')
    s.aller('/aujourdhui')
    ouvrir(s)
    p.wait_for_timeout(400)
    boite = p.locator('dialog.n113-fenetre').bounding_box()
    verifier(abs(boite['x'] - pos['x']) <= 2 and abs(boite['y'] - pos['y']) <= 2, 'P113n : position non retrouvée après rechargement (%s)' % boite)
    p.fill('.n113-saisie-titre', 'Réunion d’expertise DURAND')
    p.locator('.n113-saisie-texte').click()
    p.keyboard.type('Visite du bâtiment avec l’expert. Fissures en façade à documenter.')
    _attendre(p, "() => /enregistr/i.test(document.querySelector('.n113-etat').textContent)", 'saisie non enregistrée')
    verifier(len(_notes(banc)) == 1 and 'Fissures' in _notes(banc)[0]['texte'], 'P113n : note absente du serveur')
    p.fill('.n113-recherche-dossier', 'DURAND')
    p.wait_for_selector('#n113-dossiers [role=option]', timeout=10000)
    p.locator('#n113-dossiers [role=option]').first.dispatch_event('mousedown')
    _attendre(p, "() => /DOS-001|DURAND/.test(document.querySelector('.n113-dossier-libelle').textContent)", 'dossier non rattaché')
    n = _notes(banc)[0]
    verifier((n['dossier'], n['partage']) == ('DOS-001', 'dossier'), 'P113n : rattachement ou partage par défaut inattendu : %s' % n)
    verifier(not p.locator('.n113-prive input').is_checked(), 'P113n : « Note privée » cochée par défaut')

    _etape('commande « / » en tâche de fond, réponse insérée sur clic')
    p.locator('.n113-saisie-texte').click()
    p.keyboard.press('End')
    p.keyboard.press('Control+End')
    p.keyboard.press('Enter')
    p.keyboard.type('/res')
    p.wait_for_selector('#n113-menu-commandes:not([hidden]) [role=option]', timeout=5000)
    p.keyboard.press('Enter')
    _attendre(p, "() => document.querySelector('.n113-reponse')", 'commande non transmise')
    verifier(banc.travaux('notes56113_ia'), 'P113n : aucun travail en file pour la commande')
    banc.travailler()
    _attendre(p, "() => /Résumé fictif/.test((document.querySelector('.n113-reponse-texte') || {}).textContent || '')", 'réponse de l’IA non affichée', 20000)
    p.click('.n113-reponse button:has-text("Insérer")')
    _attendre(p, "() => /Résumé fictif/.test(document.querySelector('.n113-saisie-texte').value)", 'réponse non insérée')
    _attendre(p, "() => /enregistr/i.test(document.querySelector('.n113-etat').textContent)", 'note non réenregistrée', 10000)

    _etape('« Lire par l’IA » en tâche de fond, « Retenir » décidé par la personne')
    p.click('.n113-lire')
    _attendre(p, "() => !document.querySelector('.n113-memoire').hidden", 'lecture par l’IA non demandée')
    banc.travailler()
    _attendre(p, "() => document.querySelector('.n113-proposition button')", 'proposition de l’IA non affichée', 20000)
    p.click('.n113-proposition button:has-text("Retenir")')
    _attendre(p, "() => /Retenu/.test(document.querySelector('.n113-memoire').textContent)", 'décision non prise en compte')
    with banc.desk() as d:
        decision = d.db.execute("SELECT etat, decide_par FROM memoire5688 WHERE fil LIKE 'note56113:%'").fetchone()
    verifier(decision is not None and decision['etat'] == 'retenue', 'P113n : la décision « Retenir » n’est pas écrite dans la mémoire')

    _etape('dictée sur le champ de la note, note vocale (micro simulé) et transcription par la dictée du cabinet')
    verifier(p.locator('.n113-champ-texte .dictation-bar, .n113-champ-texte + .dictation-bar, .n113-edition .dictation-bar').count() >= 1,
             'P113n : le champ de la note n’est pas équipé de la dictée')
    p.route('**/dictation', lambda route: route.fulfill(status=200, content_type='application/json',
                                                         body=json.dumps({'text': 'Texte dicté fictif : humidité au sous-sol.'})))
    p.click('.n113-vocal')
    _attendre(p, "() => document.querySelector('.n113-vocal').getAttribute('aria-pressed') === 'true'", 'enregistrement non démarré')
    p.wait_for_timeout(2500)
    p.click('.n113-vocal')
    _attendre(p, "() => document.querySelector('.n113-piece[data-nature=audio] audio')", 'note vocale non gardée', 20000)
    with banc.desk() as d:
        audio = d.db.execute("SELECT id, octets, duree FROM notes56113_pieces WHERE nature='audio'").fetchone()
    verifier(audio is not None and audio['octets'] > 0 and audio['duree'] >= 1, 'P113n : audio absent du serveur : %s' % (dict(audio) if audio else None))
    p.click('.n113-piece[data-nature=audio] button:has-text("Transcrire")')
    _attendre(p, "() => /humidité au sous-sol/.test((document.querySelector('.n113-transcription') || {}).textContent || '')", 'transcription non gardée')
    p.unroute('**/dictation')

    _etape('joindre une image (vignette) ; une image SVG est refusée avant tout envoi')
    import base64
    sortie = Path(getattr(banc, 'sortie', '.') or '.')
    sortie.mkdir(parents=True, exist_ok=True)
    image = sortie / 'P113n-photo.png'
    image.write_bytes(base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=='))
    svg = sortie / 'P113n-dessin.svg'
    svg.write_text('<svg xmlns="http://www.w3.org/2000/svg"/>', encoding='utf-8')
    p.set_input_files('.n113-fichier', str(image))
    _attendre(p, "() => { const i = document.querySelector('.n113-piece[data-nature=image] img.n113-vignette'); return i && i.complete && i.naturalWidth > 0; }",
              'image jointe non affichée', 20000)
    avant_svg = _pieces(banc)
    p.set_input_files('.n113-fichier', str(svg))
    _attendre(p, "() => /refusé|refused/i.test(document.querySelector('.n113-etat').textContent)", 'image SVG non refusée')
    verifier(_pieces(banc) == avant_svg, 'P113n : une image SVG a été envoyée')
    banc.travailler()                                                    # texte de l'image (reconnaissance locale, sans IA)

    _etape('schéma : Excalidraw dans son cadre (politique propre), scène et image gardées avec la note')
    p.click('.n113-schema')
    p.wait_for_selector('dialog.n113-schema-fenetre[open] iframe.n113-schema-cadre', timeout=10000)
    cadre = p.frame_locator('iframe.n113-schema-cadre')
    cadre.locator('.excalidraw canvas').first.wait_for(timeout=45000)
    cadre.locator('#n113-schema-enregistrer:not([disabled])').wait_for(timeout=45000)
    zone = p.locator('iframe.n113-schema-cadre').bounding_box()
    cx, cy = zone['x'] + zone['width'] / 2, zone['y'] + zone['height'] / 2 + 40
    p.mouse.click(cx, cy)
    p.keyboard.press('r')
    p.mouse.move(cx - 120, cy - 60)
    p.mouse.down()
    p.mouse.move(cx + 120, cy + 70, steps=8)
    p.mouse.up()
    cadre.locator('#n113-schema-enregistrer').click()
    _attendre(p, "() => !document.querySelector('dialog.n113-schema-fenetre[open]') && document.querySelector('.n113-piece[data-nature=schema] img.n113-vignette')",
              'schéma non enregistré avec la note', 30000)
    with banc.desk() as d:
        paire = d.db.execute("SELECT s.id, i.mime FROM notes56113_pieces s JOIN notes56113_pieces i ON i.lien=s.id WHERE s.nature='schema'").fetchone()
    verifier(paire is not None and paire['mime'] == 'image/png', 'P113n : scène et image du schéma absentes du serveur')
    s.propre('P113n (schéma)')

    _etape('historique et recherche sans accents')
    p.click('.n113-hist')
    p.fill('.n113-recherche', 'facade reunion')
    _attendre(p, "() => document.querySelectorAll('.n113-liste .n113-element').length === 1", 'recherche sans accents sans résultat')
    p.fill('.n113-recherche', 'inexistant')
    _attendre(p, "() => document.querySelectorAll('.n113-liste .n113-element').length === 0", 'recherche : résultat inattendu')
    p.fill('.n113-recherche', '')
    _attendre(p, "() => document.querySelectorAll('.n113-liste .n113-element').length === 1", 'historique vide')
    p.click('.n113-liste .n113-ouvrir-note')
    _attendre(p, "() => !document.querySelector('.n113-edition').hidden", 'note non rouverte')
    s.capture(Path(getattr(banc, 'sortie', '.')) / 'P113n-fenetre.png')
    s.propre('P113n (grand écran)')

    _etape('390 px : plein écran, sans défilement horizontal')
    p.set_viewport_size({'width': 390, 'height': 844})
    s.aller('/aujourdhui')
    ouvrir(s)
    p.wait_for_timeout(300)
    mesure = p.evaluate("""() => { const d = document.querySelector('dialog.n113-fenetre').getBoundingClientRect();
        return {x: d.left, l: d.width, vw: innerWidth, defile: document.documentElement.scrollWidth - innerWidth}; }""")
    verifier(abs(mesure['x']) < 1 and abs(mesure['l'] - mesure['vw']) < 2, 'P113n : à 390 px la fenêtre n’occupe pas la largeur : %s' % mesure)
    verifier(mesure['defile'] <= 1, 'P113n : défilement horizontal à 390 px : %s' % mesure)
    cibles = p.evaluate("""() => [...document.querySelectorAll('dialog.n113-fenetre button:not([hidden])')].filter(b => b.offsetParent)
        .map(b => b.getBoundingClientRect()).filter(r => r.height < 24 || r.width < 24).length""")
    verifier(cibles == 0, 'P113n : %d bouton(s) sous 24 px à 390 px' % cibles)
    s.capture(Path(getattr(banc, 'sortie', '.')) / 'P113n-390.png')
    p.keyboard.press('Escape')
    s.propre('P113n (390 px)')
    p.set_viewport_size({'width': 1366, 'height': 900})
    if nav is not None:
        verifier(not s.externes, 'P113n : requête hors du banc : %s' % s.externes[:2])


PARCOURS_113N = (('P113n-notes', 'Notes d’Aujourd’hui : icône, fenêtre non modale déplaçable, saisie, rattachement, commande « / », recherche, 390 px',
                  p113n_notes),)


def main(argv=None):
    global NAV
    import argparse
    import importlib.util
    import tempfile
    parser = argparse.ArgumentParser()
    parser.add_argument('--sortie', default=str(Path(tempfile.gettempdir()) / 'axiorhub-parcours-p113n'))
    parser.add_argument('--navigateur', default='msedge' if os.name == 'nt' else 'chromium')
    parser.add_argument('--parcours', default='P113n-notes')
    args = parser.parse_args(argv)
    Path(args.sortie).mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(ROOT))
    sys.path.insert(0, str(ROOT / 'scripts'))
    spec = importlib.util.spec_from_file_location('parcours_navigateur', str(ROOT / 'scripts' / 'parcours-navigateur.py'))
    NAV = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(NAV)
    connus = {ident for ident, _, _ in NAV.PARCOURS}
    NAV.PARCOURS = NAV.PARCOURS + tuple(x for x in PARCOURS_113N if x[0] not in connus)
    return NAV.lancer(args.navigateur, args.sortie, tuple(x for x in args.parcours.split(',') if x), continuer=True)


if __name__ == '__main__':
    sys.exit(main())
