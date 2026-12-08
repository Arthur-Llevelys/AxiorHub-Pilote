"""5.6.119 (lot C, C2) : parcours P119f du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun service réel).

« Comparer avec une autre date » sur la page Recherche juridique (dossier fictif DOS-001) :
1. citation d'un article étranger (index local FICTIF du fonds allemand préparé par le banc, aucun réseau) : bouton « Comparer avec une autre
   date » (clavier), choix « Date du jour », deux colonnes, suppressions barrées et ajouts soulignés, période de vigueur et identifiant
   officiel de chaque version, statut « Version prouvée par l'index officiel local » ;
2. article français saisi (« article 1231-1 du code civil ») sans source « lecture d'un article à une date » configurée dans le banc : les deux
   versions sont des « Piste à vérifier » avec leur raison, aucun texte inventé ;
3. contraste des marques (suppression, ajout) au moins 4,5:1 en thème clair et en thème sombre ; 390 px : une seule colonne, aucun défilement
   horizontal ; captures 1920 × 1080 et 390 px ; aucune erreur JavaScript ni requête hors du banc.

Tant que les raccords de la réunion (route ``m56119/versions/`` dans ``web440.api`` et ``standalone_auth.allowed``, feuille et script dans
``shell501.BUNDLE``, bloc dans la page Recherche juridique) ne sont pas faits, le parcours les pose lui-même dans le processus du banc et
injecte le composant ; une fois faits, il utilise la page telle quelle.
"""
import inspect
from pathlib import Path

import parcours_p109h as H

ROOT = Path(__file__).resolve().parent.parent
LIEN = 'https://www.gesetze-im-internet.de/bgb/'


def verifier(condition, message):
    H._nav().verifier(condition, message)


def _raccorder():
    """Routes du lot C (versions, citations) posées dans le processus du banc si la réunion ne les a pas encore faites ; rend la remise en état."""
    from agent import citations56119, standalone_auth, versions_texte56119, web440
    statiques = {'/static/v56119-versions.js': 'text/javascript', '/static/v56119-versions.css': 'text/css'}
    ajoutes = [k for k in statiques if k not in web440.STATIC]
    web440.STATIC.update({k: statiques[k] for k in ajoutes})   # servis par le banc (la page interdit les styles et scripts en ligne)
    if 'm56119/versions/' in inspect.getsource(web440):
        return lambda: [web440.STATIC.pop(k, None) for k in ajoutes]
    api0, allowed0 = web440.api, standalone_auth.allowed

    def api(env, desk, auth, prefix, name, args, method):
        if str(name).startswith(versions_texte56119.PREFIXE):
            return versions_texte56119.api(env, desk, auth, prefix, name, args, method)
        if str(name).startswith(citations56119.PREFIXE):
            return citations56119.api(env, desk, auth, prefix, name, args, method)
        return api0(env, desk, auth, prefix, name, args, method)

    def allowed(role, method, path, action=''):
        p = str(path or '')
        if '/api440/' + versions_texte56119.PREFIXE in p and role != 'administrateur':
            return versions_texte56119.allowed(role, method, p.split('/api440/', 1)[1])
        return allowed0(role, method, path, action)
    web440.api, standalone_auth.allowed = api, allowed

    def remettre():
        web440.api, standalone_auth.allowed = api0, allowed0
        for k in ajoutes:
            web440.STATIC.pop(k, None)
    return remettre


def preparer(banc):
    """Index local fictif du fonds allemand (deux versions d'un article fictif), dans l'état du banc."""
    from datetime import date, timedelta
    from agent import mcp_internationaux5697 as M
    with banc.desk() as d:
        racine = Path(d.c['state_dir']) / M.RACINE
    M.construire(racine, 'de_bund', [{
        'identifiant': 'bgb', 'abreviation': 'BGB', 'titre': 'Gesetzbuch (fiktiv)', 'langue': 'de', 'zone': 'DE-BUND', 'lien': LIEN,
        'a_jour_au': (date.today() + timedelta(days=30)).isoformat(),   # consolidation postérieure à la date du jour (seconde date comparée)
        'articles': [{'article': '823', 'texte': 'Fiktive Fassung A: Wer einen Schaden verursacht, ersetzt ihn.', 'debut': '2002-01-01', 'lien': LIEN + '__823.html', 'version': 'A'},
                     {'article': '823', 'texte': 'Fiktive Fassung B: Wer einen Schaden schuldhaft verursacht, ersetzt ihn vollständig.', 'debut': '2021-01-01',
                      'lien': LIEN + '__823.html', 'version': 'B'}]}], 'essai_fictif_p119f')


def _composants(banc, p):
    """Composant de la citation étrangère et bloc de la recherche juridique ; script et feuille chargés depuis le banc s'ils ne sont pas
    encore dans la page (avant les raccords de shell501)."""
    from agent import versions_texte56119 as V
    if not p.evaluate('() => !!window.axiorhubVersions56119'):
        p.add_style_tag(url=banc.url + '/static/v56119-versions.css')
        p.add_script_tag(url=banc.url + '/static/v56119-versions.js')
        p.wait_for_function('() => !!window.axiorhubVersions56119', timeout=10000)
    citation = V.composant_html({'fonds': 'de_bund', 'identifiant': 'BGB', 'article': '823'}, 'DOS-001', '2010-05-05')
    p.evaluate('''([citation, ajouterBloc]) => {
        const titre = [...document.querySelectorAll('h1')].find(x => x.textContent.includes('Recherche juridique'));
        const s = document.createElement('section'); s.className = 'ax-card'; s.id = 'p119f-citation';
        const h = document.createElement('h2'); h.textContent = 'Citation : § 823 BGB (fictif)'; s.appendChild(h);
        s.insertAdjacentHTML('beforeend', citation);
        if (titre) { titre.after(s); } else { (document.querySelector('main') || document.body).prepend(s); }
        if (ajouterBloc && !document.getElementById('versions56119')) {
          const b = document.createElement('section'); b.className = 'ax-card'; b.id = 'versions56119';
          const t = document.createElement('h2'); t.textContent = 'Un article à deux dates'; b.appendChild(t);
          const a = document.createElement('div'); a.className = 'v119v'; a.setAttribute('data-v56119-versions', ''); a.setAttribute('data-dossier', 'DOS-001');
          a.setAttribute('data-libelle', 'Comparer un article à deux dates'); b.appendChild(a); s.after(b);
        }
        window.axiorhubVersions56119.tout();
    }''', [citation, True])


CONTRASTE = '''(sel) => {
  const n = document.querySelector(sel); if (!n) return 0;
  const rgb = (c) => (c.match(/[\\d.]+/g) || []).slice(0, 3).map(Number);
  const lum = (c) => { const [r, g, b] = rgb(c).map(v => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
  const s = getComputedStyle(n); const a = lum(s.color), b = lum(s.backgroundColor);
  return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
}'''


def p119f_versions(banc, s):
    p = s.page
    sortie = Path(banc.sortie)
    preparer(banc)
    remettre = _raccorder()
    try:
        p.set_viewport_size({'width': 1920, 'height': 1080})
        s.connecter()
        s.aller('/recherche-juridique?matter=DOS-001')
        _composants(banc, p)

        # ------------------------------------------------------------------ 1. article étranger : deux colonnes, versions prouvées par l'index
        zone = p.locator('#p119f-citation')
        bouton = zone.locator('button.v119v-ouvrir')
        verifier(bouton.inner_text().strip() == 'Comparer avec une autre date', 'libellé du bouton : %r' % bouton.inner_text())
        bouton.focus()
        p.keyboard.press('Enter')
        verifier(bouton.get_attribute('aria-expanded') == 'true', 'le panneau ne s’ouvre pas au clavier')
        p.wait_for_function('() => /Date du jour \\(\\d{2}\\/\\d{2}\\/\\d{4}\\)/.test((document.querySelector("#p119f-citation .v119v-choix") || {}).innerText || "")', timeout=10000)
        texte_choix = zone.locator('.v119v-choix').inner_text()
        for morceau in ('Date des faits du dossier', 'Date du jour', 'Date libre'):
            verifier(morceau in texte_choix, '« %s » absent des choix : %r' % (morceau, texte_choix))
        verifier(zone.locator('input[name="date_a"]').input_value() == '2010-05-05', 'première date non reprise de la citation')
        with p.expect_response(lambda r: '/m56119/versions/comparer' in r.url) as rep:
            zone.locator('button.v119v-lancer').click()
        verifier(rep.value.ok, 'comparaison refusée (HTTP %d) : %s' % (rep.value.status, rep.value.text()[:300]))
        d = rep.value.json()
        verifier([v['statut'] for v in d['versions']] == ['prouvee', 'prouvee'], 'statuts : %s' % [v.get('raison') for v in d['versions']])
        p.wait_for_selector('#p119f-citation .v119v-grille .v119v-colonne:nth-child(2)', timeout=10000)
        texte = zone.inner_text()
        for morceau in ('Première date : 05/05/2010', 'Seconde date : ', 'BGB § 823', 'du 01/01/2002', 'au 31/12/2020',
                        'Version prouvée par l’index officiel local', 'Suppressions barrées', 'mot(s) ajouté(s)'):
            verifier(morceau in texte, '« %s » absent : %r' % (morceau, texte[:1500]))
        verifier(zone.locator('.v119v-colonne').nth(1).locator('ins.v119v-ajout', has_text='schuldhaft').count() == 1, 'ajout « schuldhaft » non marqué')
        verifier(zone.locator('.v119v-colonne a[href^="https://www.gesetze-im-internet.de/"]').count() == 2, 'liens officiels absents')
        clair = [p.evaluate(CONTRASTE, '#p119f-citation ' + sel) for sel in ('.v119v-ajout', '.v119v-suppr, .v119v-ajout')]
        verifier(min(clair) >= 4.5, 'contraste insuffisant en thème clair : %s' % clair)
        verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (1920 × 1080)')
        zone.scroll_into_view_if_needed()
        s.capture(sortie / 'P119f-colonnes-1920.png')
        s.propre('Article étranger à deux dates (1920 × 1080)')

        # ------------------------------------------------------------------ 2. article français sans source de lecture à une date : pistes
        bloc = p.locator('#versions56119')
        bloc.locator('button.v119v-ouvrir').click()
        bloc.locator('input[name="texte"]').fill('article 1231-1 du code civil')
        bloc.locator('input[name="date_a"]').fill('2015-06-01')
        bloc.locator('label.v119v-option', has_text='Date libre').click()
        bloc.locator('input[name="date_libre"]').fill('2020-06-01')
        with p.expect_response(lambda r: '/m56119/versions/comparer' in r.url) as rep:
            bloc.locator('button.v119v-lancer').click()
        verifier(rep.value.ok, 'comparaison française refusée (HTTP %d) : %s' % (rep.value.status, rep.value.text()[:300]))
        fr = rep.value.json()
        verifier([v['statut'] for v in fr['versions']] == ['piste_a_verifier'] * 2 and not any(v['texte'] for v in fr['versions']),
                 'versions françaises sans source : %s' % str(fr['versions'])[:400])
        p.wait_for_selector('#versions56119 .v119v-alerte', timeout=10000)
        texte = bloc.inner_text()
        for morceau in ('Article 1231-1 du code civil', 'Piste à vérifier', 'Raison', 'Aucun texte rendu pour cette date.'):
            verifier(morceau in texte, '« %s » absent : %r' % (morceau, texte[:1200]))
        s.propre('Article français sans source : pistes à vérifier')

        # ------------------------------------------------------------------ 3. thème sombre et 390 px
        p.evaluate('() => document.documentElement.setAttribute("data-theme", "dark")')
        sombre = [p.evaluate(CONTRASTE, '#p119f-citation ' + sel) for sel in ('.v119v-ajout', '.v119v-suppr, .v119v-ajout')]
        verifier(min(sombre) >= 4.5, 'contraste insuffisant en thème sombre : %s' % sombre)
        p.set_viewport_size({'width': 390, 'height': 1600})
        p.wait_for_timeout(400)
        verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (390 px)')
        empile = p.evaluate('() => { const c = document.querySelectorAll("#p119f-citation .v119v-colonne"); return c.length === 2 && '
                            'c[1].getBoundingClientRect().top >= c[0].getBoundingClientRect().bottom - 1; }')
        verifier(empile, 'les deux colonnes ne sont pas empilées à 390 px')
        zone.scroll_into_view_if_needed()
        p.evaluate("() => document.querySelectorAll('.cx48-user, .ws-user, #cx48-ident, #cx48-pass').forEach(n => { n.style.visibility = 'hidden'; })")
        p.screenshot(path=str(sortie / 'P119f-colonnes-390-sombre.png'), full_page=True)
        p.evaluate('() => document.documentElement.removeAttribute("data-theme")')
        s.propre('Deux dates à 390 px, thème sombre')
        p.set_viewport_size({'width': 1920, 'height': 1080})
    finally:
        remettre()


PARCOURS = (('P119f', 'Recherche juridique : « Comparer avec une autre date » — article étranger prouvé par l’index local (deux colonnes, '
             'suppressions et ajouts), article français sans source en « Piste à vérifier », thème sombre, 390 px', p119f_versions),)
