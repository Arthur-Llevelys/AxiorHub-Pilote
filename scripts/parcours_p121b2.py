"""5.6.121 (lots PB et PM) : parcours P121b2 et P121r2 du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun service réel).

P121b2 — « Aujourd'hui », bureau de l'avocat (§ 10.00 et § 10.4) :
- semis : Claire, points à décider, un document à relire (registre commun), deux livrables relus : l'un prouvé (fichier relu, contrôle de
  réouverture, rangé dans son dossier), l'autre sans preuve de réouverture ;
- 1366 × 768 : aucun défilement, 12 éléments cliquables au plus, première impression < 300 ms × facteur ; champ « Confiez un travail » en
  tête (exemples en aide, aucun mot d'outil ni de modèle), « Ma journée » en une ligne au-dessus des trois listes À décider · À relire · Terminé ;
- « Terminé » seulement avec preuve : « Terminé » pour le livrable prouvé, « Terminé, à vérifier » et son motif pour l'autre ;
- ouverture directe : un clic sur une ligne de chaque liste ouvre la décision, le document ou le livrable dans la fenêtre de travail, avec un
  zoom depuis la ligne ; « moins d'animations » : ouverture sans zoom ;
- « Confiez un travail » : « Confier » n'apparaît qu'une fois le travail écrit ; « Relis ce contrat » part par le point d'appel de son
  intention (branché ici par un faux, comme le fera le lot PC) : « C'est prêt », lien vers le résultat ; « Voir le plan de travail » sur
  demande (planificateur simulé : rien n'est exécuté) ; un travail général part par le moteur des missions (mission créée, « en
  préparation » dans À relire) ; IA en pause : le champ le dit, la demande est refusée avec la marche à suivre ;
- 390 px : aucun défilement horizontal ; aucune requête externe, aucune erreur JavaScript ni CSP.
P121r2 — préréglage, périmètre, préférences (§ 10.2, PM1, PM3, PM4) :
- « Préréglages du cabinet » : ce qui change ; « Appliquer » refusé sans la case d'accord, puis appliqué (choix du modèle automatique parmi
  l'IA locale, droit français, règle fixe affichée) ; « Ce que l'assistant peut lire » : toute la messagerie refusée sans confirmation, puis
  un dossier choisi ;
- « Ce que le logiciel a retenu de vous » : règle du cabinet corrigée, retirée puis rétablie ; portée changée (tout le cabinet → ce dossier) ;
  1920 et 390 px sans défilement horizontal.
Captures : P121b2-1366.png, P121b2-ouverture.png, P121b2-confier.png, P121r2-prereglages.png, P121r2-retenu.png.
"""
from datetime import datetime, timedelta, timezone
import hashlib
from pathlib import Path

CLIQUABLES = """() => {
  const racine = document.querySelector('#c530');
  const visible = n => { const r = n.getBoundingClientRect(), cs = getComputedStyle(n);
    return r.width > 0 && r.height > 0 && r.bottom > 0 && r.top < innerHeight && r.right > 0 && r.left < innerWidth && cs.visibility !== 'hidden' && !n.closest('[hidden]') && (!n.checkVisibility || n.checkVisibility()) && !n.closest('[data-jour132], .u121-surveiller'); };
  const fcp = performance.getEntriesByName('first-contentful-paint')[0];
  return {cliquables: [...racine.querySelectorAll('a[href], button, summary, input:not([type=hidden]), select, textarea, [tabindex]:not([tabindex="-1"])')].filter(visible).length,
          hauteur: document.scrollingElement.scrollHeight, fenetre: innerHeight, largeur: document.scrollingElement.scrollWidth, fenetreL: innerWidth,
          fcp: fcp ? Math.round(fcp.startTime) : null};
}"""
SANS_DEFILEMENT_H = "() => document.scrollingElement.scrollWidth <= innerWidth + 1"


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _facteur():
    from parcours_delai import facteur
    return facteur()


def _sortie(banc):
    sortie = Path(getattr(banc, 'sortie', None) or '.')
    sortie.mkdir(parents=True, exist_ok=True)
    return sortie


def _livrable_relu(banc, ident, titre, prouve, heures=3):
    """Livrable relu par l'avocat, rangé dans le dossier DOS-001 (fichier réel du banc) ; ``prouve`` : contrôle de réouverture réussi."""
    from agent import livrables5689, verification5689
    from agent.common import load_matters
    with banc.desk() as d:
        livrables5689.ensure_schema(d)
        verification5689.schema(d)
        racine = next(m['path'] for m in load_matters(d.c) if m['id'] == 'DOS-001')
        chemin = '%s/LIVRABLES/%s.docx' % (racine, titre)
        brut = _nav().docx_fictif(titre, 'Document fictif relu.', 'Fin.')
        fichier = banc.cloud / chemin.lstrip('/')
        fichier.parent.mkdir(parents=True, exist_ok=True)
        fichier.write_bytes(brut)
        sha = hashlib.sha256(brut).hexdigest()
        quand = (datetime.now(timezone.utc) - timedelta(hours=heures)).isoformat()
        d.db.execute('INSERT INTO prepared_items5689(id,document_id,version_id,matter_id,kind,title,path,sha256,size,source_service,source_object_id,source_version,'
                     'production_state,review_state,source_at,created,updated) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                     (ident, 'doc-' + ident, 'sha256:' + sha, 'DOS-001', 'contrat', titre, chemin, sha, len(brut), 'banc-b2', ident, '1', 'verified', 'reviewed',
                      quand, quand, quand))
        if prouve:
            d.db.execute("INSERT INTO document_checks5689(document_id,version_id,check_id,item_id,domain,state,evidence_ref,depends,checked_at) "
                         "VALUES(?,?,'storage.file',?,'storage','passed',?,'stockage',?)", ('doc-' + ident, 'sha256:' + sha, ident, 'sha256:' + sha, quand))
        d.db.commit()


def _ouvrir_ligne(s, liste):
    p, f = s.page, _facteur()
    lien = p.locator('#u121-%s a.u121-element' % liste).first
    objet = lien.get_attribute('data-f96-titre') or ''
    lien.click()
    p.wait_for_selector('dialog.f96-fenetre[open]', timeout=int(10000 * f))
    p.wait_for_timeout(int(400 * f))
    titre = p.locator('dialog.f96-fenetre .f96-fenetre-titre').inner_text()
    return objet, titre


def _fermer(s):
    p = s.page
    p.locator('dialog.f96-fenetre .f96-fenetre-fermer').click()
    p.wait_for_timeout(int(300 * _facteur()))
    if p.locator('dialog.f96-fenetre[open]').count():
        p.keyboard.press('Escape')
        p.wait_for_timeout(200)


def p121b2_bureau(banc, s):
    from agent import assistant56121, bureau56121, missions567
    p, f, sortie = s.page, _facteur(), _sortie(banc)
    banc.poser_presentation(None)                          # défaut du produit : « Essentiel »
    nav = _nav()
    nav._accueil96(banc)
    _livrable_relu(banc, 'b2-prouve', 'Convention fictive DURAND', True)
    _livrable_relu(banc, 'b2-douteux', 'Note fictive ZORVAL', False, heures=5)
    p.set_viewport_size({'width': 1366, 'height': 768})
    s.connecter()
    s.aller('/aujourdhui')
    s.aller('/aujourdhui')                                 # cache chaud pour la mesure
    p.wait_for_timeout(int(1800 * f))
    m = p.evaluate(CLIQUABLES)
    print('    1366 × 768 : FCP %s ms, cliquables %d, hauteur %d/%d, largeur %d/%d' % (m['fcp'], m['cliquables'], m['hauteur'], m['fenetre'], m['largeur'], m['fenetreL']))
    verifier(m['hauteur'] <= m['fenetre'] + 1 and m['largeur'] <= m['fenetreL'] + 1, 'défilement à 1366 × 768 : %s' % m)
    verifier(m['cliquables'] <= 12, 'plus de 12 éléments cliquables : %d' % m['cliquables'])
    verifier(m['fcp'] is not None and m['fcp'] < 300 * f, 'première impression trop lente : %s ms' % m['fcp'])
    cartes = p.evaluate("() => [...document.querySelectorAll('.u121-carte')].map(n => n.id)")
    verifier(cartes == ['u121-decider', 'u121-relire', 'u121-termine'], 'listes : %s' % cartes)
    ordre = p.evaluate("() => ['.u121-confier', '#u121-journee', '.u121-cartes'].map(s => document.querySelector(s).getBoundingClientRect().top)")
    verifier(ordre[0] < ordre[1] < ordre[2], 'ordre attendu : Confiez un travail, Ma journée, listes : %s' % ordre)
    entree = p.locator('form[data-u121-confier]').inner_text().lower()
    verifier('confiez un travail' in entree and 'fais le point sur le dossier durand' in entree, 'champ « Confiez un travail » : %r' % entree)
    verifier(not any(mot in entree for mot in ('outil', 'modèle', 'ollama')), 'écran d’entrée : vocabulaire d’outil ou de modèle : %r' % entree)
    verifier(p.evaluate("() => getComputedStyle(document.querySelector('.u121-confier-ok')).visibility") == 'hidden', '« Confier » visible avant toute saisie')
    termine = p.locator('#u121-termine').inner_text()
    verifier('Convention fictive DURAND' in termine and 'Note fictive ZORVAL' in termine, 'liste Terminé : %r' % termine)
    preuves = p.evaluate("() => [...document.querySelectorAll('#u121-termine .u121-element')].map(a => [a.dataset.f96Cle, a.querySelector('[data-u121-preuve]').dataset.u121Preuve, a.innerText])")
    etats = {x[0]: x[1] for x in preuves}
    verifier(etats.get('b2-prouve') == 'ok' and etats.get('b2-douteux') == 'verifier', 'Terminé avec preuve : %s' % preuves)
    verifier(any('Réouverture du fichier non vérifiée' in x[2] for x in preuves if x[0] == 'b2-douteux'), 'motif de « Terminé, à vérifier » absent : %s' % preuves)
    s.capture(sortie / 'P121b2-1366.png')
    s.propre('P121b2 : bureau à 1366 × 768')

    # ------------------------------------------------------------------ ouverture directe, zoom depuis la ligne
    for liste in ('termine', 'relire', 'decider'):
        avant = p.evaluate('() => window.axiorhubAujourdhui121.zooms()')
        objet, titre = _ouvrir_ligne(s, liste)
        verifier(titre.strip() != '', '%s : fenêtre ouverte sans titre' % liste)
        if liste == 'termine':
            verifier('Convention fictive DURAND' in titre or 'Convention fictive DURAND' in objet, 'Terminé : mauvais document ouvert (%r)' % titre)
            s.capture(sortie / 'P121b2-ouverture.png')
        verifier(p.evaluate('() => window.axiorhubAujourdhui121.zooms()') == avant + 1, '%s : ouverture sans effet de zoom' % liste)
        _fermer(s)
    s.propre('P121b2 : ouverture directe')
    p.emulate_media(reduced_motion='reduce')
    s.aller('/aujourdhui')
    _ouvrir_ligne(s, 'termine')
    verifier(p.evaluate('() => window.axiorhubAujourdhui121.zooms()') == 0, '« moins d’animations » : zoom joué malgré tout')
    anim = p.evaluate("() => document.getAnimations().filter(a => a.playState === 'running' && a.effect && a.effect.target && a.effect.target.closest && a.effect.target.closest('dialog.f96-fenetre')).length")
    verifier(anim == 0, '« moins d’animations » : animation sur la fenêtre (%d)' % anim)
    _fermer(s)
    p.emulate_media(reduced_motion='no-preference')
    s.propre('P121b2 : moins d’animations')

    # ------------------------------------------------------------------ « Confiez un travail »
    recus = []

    def relire_contrat(desk, owner, role, demande):          # point d'appel de l'intention « contrat » (lot PC), simulé
        recus.append(demande['texte'])
        return {'etat': 'a_relire', 'mission': 'banc-b2', 'ouvrir': demande['prefix'] + '/a-relire'}
    plan_fictif = {'explication': 'Lire puis préparer.', 'etapes': [{'rang': 1, 'titre': 'Lire le contrat', 'pourquoi': 'repérer les clauses', 'niveau_libelle': 'Lire'},
                                                                     {'rang': 2, 'titre': 'Préparer les modifications suivies', 'pourquoi': '', 'niveau_libelle': 'Préparer'}]}
    vrai_planifier = assistant56121.planifier
    bureau56121.brancher('contrat', relire_contrat)
    assistant56121.planifier = lambda *a, **k: plan_fictif
    try:
        s.aller('/aujourdhui')
        p.fill('#u121-travail', 'Relis ce contrat')
        verifier(p.evaluate("() => getComputedStyle(document.querySelector('.u121-confier-ok')).visibility") == 'visible', '« Confier » absent une fois le travail écrit')
        with p.expect_response(lambda r: '/accueil/confier' in r.url) as rep:
            p.press('#u121-travail', 'Enter')
        verifier(rep.value.ok, 'travail refusé : HTTP %d' % rep.value.status)
        p.wait_for_function("() => document.querySelector('[data-u121-confier-etat]').textContent.indexOf('C’est prêt') >= 0", timeout=int(8000 * f))
        verifier(recus == ['Relis ce contrat'], 'point d’appel « contrat » non appelé : %s' % recus)
        verifier(p.locator('[data-u121-confier-etat] a.u121-lien').get_attribute('href').endswith('/a-relire'), 'lien vers le résultat absent')
        verifier(p.input_value('#u121-travail') == '', 'champ non vidé après le travail confié')
        p.locator('.u121-voir-plan').click()
        p.wait_for_selector('dialog.u121-plan[open] li', timeout=int(8000 * f))
        etapes = p.locator('dialog.u121-plan li').all_inner_texts()
        verifier(etapes[0].startswith('Lire le contrat') and len(etapes) == 2, 'plan de travail : %s' % etapes)
        verifier('rien n’a été exécuté' in p.locator('dialog.u121-plan .u121-plan-etat').inner_text(), 'plan : « rien n’a été exécuté » absent')
        s.capture(sortie / 'P121b2-confier.png')
        p.locator('dialog.u121-plan button').click()
    finally:
        bureau56121.brancher('contrat', None)
        assistant56121.planifier = vrai_planifier
    s.propre('P121b2 : Confiez un travail (point d’appel, plan)')
    # voie par défaut : le moteur des missions (même entrée que « Confier une mission »)
    with banc.desk() as d:
        missions567.ensure_schema(d)
        avant = d.db.execute('SELECT COUNT(*) FROM missions_v567').fetchone()[0]
    p.fill('#u121-travail', 'Prépare une note sur la prescription pour le dossier DOS-001')
    with p.expect_response(lambda r: '/accueil/confier' in r.url) as rep:
        p.click('.u121-confier-ok')
    verifier(rep.value.ok, 'travail général refusé : HTTP %d' % rep.value.status)
    p.wait_for_function("() => document.querySelector('[data-u121-confier-etat]').textContent.trim().length > 0", timeout=int(8000 * f))
    etat = p.locator('[data-u121-confier-etat]').inner_text()
    print('    travail général : %s' % etat)
    with banc.desk() as d:
        apres = d.db.execute('SELECT COUNT(*) FROM missions_v567').fetchone()[0]
    verifier(apres == avant + 1, 'aucune mission créée par le travail confié (%d → %d)' % (avant, apres))
    verifier('« À relire »' in etat or 'précision' in etat, 'réponse du travail confié : %r' % etat)
    s.propre('P121b2 : travail confié au moteur des missions')
    # IA en pause : le champ le dit, la demande est refusée avec la marche à suivre
    with banc.desk() as d:
        d.setting('missions567:pause', True)
    try:
        s.aller('/aujourdhui')
        verifier('L’IA est en pause' in p.locator('form[data-u121-confier]').inner_text(), 'IA en pause : le champ ne le dit pas')
        p.fill('#u121-travail', 'Relis ce contrat')
        with p.expect_response(lambda r: '/accueil/confier' in r.url) as rep:
            p.press('#u121-travail', 'Enter')
        verifier(rep.value.status == 400, 'IA en pause : travail accepté (HTTP %d)' % rep.value.status)
        p.wait_for_function("() => document.querySelector('[data-u121-confier-etat]').textContent.indexOf('Reprendre l’IA') >= 0", timeout=int(8000 * f))
    finally:
        with banc.desk() as d:
            d.setting('missions567:pause', False)
    s.erreurs[:] = [x for x in s.erreurs if '400' not in x]
    s.propre('P121b2 : IA en pause')
    p.set_viewport_size({'width': 390, 'height': 844})
    s.aller('/aujourdhui')
    verifier(p.evaluate(SANS_DEFILEMENT_H), '390 px : défilement horizontal')
    s.propre('P121b2 : 390 px')


def p121r2_prereglages(banc, s):
    from agent import learning410
    p, f, sortie = s.page, _facteur(), _sortie(banc)
    with banc.desk() as d:
        regle = learning410.save_rule(d, 'cabinet', '', 'all', 'style', 'Toujours vouvoyer les clients (fictif)', 'corrections56119', 'banc')['id']
    p.set_viewport_size({'width': 1366, 'height': 900})
    s.connecter()
    # ------------------------------------------------------------------ PM1 : préréglage proposé, appliqué sur accord
    s.aller('/prereglages')
    texte = p.locator('[data-pm121]').inner_text()
    for attendu in ('Cabinet individuel · France', 'Droit applicable du cabinet', 'Choix du modèle', 'Ce que l’assistant peut lire', 'Prépare sans envoyer, déposer ni facturer.'):
        verifier(attendu in texte, 'préréglages : « %s » absent' % attendu)
    form = p.locator('#prereglage form')
    with p.expect_response(lambda r: '/preferences/prereglage' in r.url) as rep:
        form.locator('button[type=submit]').click()
    verifier(rep.value.status == 400, 'préréglage appliqué sans accord (HTTP %d)' % rep.value.status)
    p.wait_for_function("() => document.querySelector('#prereglage .pm121-message').textContent.indexOf('rien n’est changé sans votre accord') >= 0", timeout=int(5000 * f))
    form.locator('input[name=accord]').check()
    with p.expect_response(lambda r: '/preferences/prereglage' in r.url) as rep:
        form.locator('button[type=submit]').click()
    verifier(rep.value.ok, 'préréglage refusé : HTTP %d' % rep.value.status)
    p.wait_for_function("() => document.querySelector('#prereglage .pm121-message').textContent.indexOf('appliqué') >= 0", timeout=int(5000 * f))
    with banc.desk() as d:
        politique = d.settings('ai:politique') or {}
    verifier(politique.get('mode') == 'auto' and politique.get('fournisseurs') == ['ollama'] and not politique.get('consentement'),
             'choix du modèle après le préréglage : %s' % {k: politique.get(k) for k in ('mode', 'fournisseurs', 'consentement')})
    s.erreurs[:] = [x for x in s.erreurs if '400' not in x]
    s.propre('P121r2 : préréglage')
    # ------------------------------------------------------------------ PM3 : ce que l'assistant peut lire
    s.aller('/prereglages')
    verifier('à choisir' in p.locator('#perimetre .pm121-etat').inner_text(), 'nouveau cabinet : périmètre non « à choisir »')
    per = p.locator('#perimetre form')
    per.locator('input[value=tout]').check()
    with p.expect_response(lambda r: '/preferences/perimetre' in r.url) as rep:
        per.locator('button[type=submit]').click()
    verifier(rep.value.status == 400, 'toute la messagerie acceptée sans confirmation')
    p.wait_for_function("() => document.querySelector('#perimetre .pm121-message').textContent.indexOf('cochez la confirmation') >= 0", timeout=int(5000 * f))
    per.locator('input[value=dossier]').check()
    per.locator('select[name=dossier]').select_option('DOS-002')
    with p.expect_response(lambda r: '/preferences/perimetre' in r.url) as rep:
        per.locator('button[type=submit]').click()
    verifier(rep.value.ok, 'périmètre refusé : HTTP %d' % rep.value.status)
    s.aller('/prereglages')
    verifier('le dossier DOS-002' in p.locator('#perimetre .pm121-etat').inner_text(), 'périmètre « dossier » non enregistré : %r' % p.locator('#perimetre .pm121-etat').inner_text())
    s.capture(sortie / 'P121r2-prereglages.png')
    s.erreurs[:] = [x for x in s.erreurs if '400' not in x]
    s.propre('P121r2 : périmètre')
    # ------------------------------------------------------------------ PM4 : ce que le logiciel a retenu de vous
    s.aller('/ce-que-je-retiens')
    item = p.locator('[data-pm121-pref="r:%d"]' % regle)
    verifier(item.count() == 1 and 'Tout le cabinet' in item.inner_text() and 'Correction apprise' in item.inner_text(), 'préférence absente ou mal décrite')
    item.locator('details.pm121-corriger summary').click()
    item.locator('textarea[name=texte]').fill('Vouvoyer les clients, sauf demande contraire (fictif)')
    with p.expect_navigation(timeout=int(15000 * f)):
        item.locator('details.pm121-corriger button[type=submit]').click()
    _nav().attendre_calme(p)
    actives = p.locator('.pm121-carte').first.inner_text()
    verifier('Vouvoyer les clients, sauf demande contraire (fictif)' in actives, 'correction non enregistrée')
    nouvelle = p.locator('.pm121-carte').first.locator('[data-pm121-pref]').first
    ident = nouvelle.get_attribute('data-pm121-pref')
    with p.expect_navigation(timeout=int(15000 * f)):
        nouvelle.locator('form.pm121-retirer button').click()
    _nav().attendre_calme(p)
    verifier(p.locator('.pm121-carte').nth(1).locator('[data-pm121-pref="%s"]' % ident).count() == 1, 'préférence retirée absente de « Retirées »')
    with p.expect_navigation(timeout=int(15000 * f)):
        # 5.6.122 (HV13) : la fiche de la règle a ses propres boutons ; on vise « Rétablir »
        p.locator('[data-pm121-pref="%s"] button' % ident, has_text='Rétablir').click()
    _nav().attendre_calme(p)
    rendu = p.locator('.pm121-carte').first.locator('[data-pm121-pref="%s"]' % ident)
    verifier(rendu.count() == 1, 'préférence non rétablie')
    rendu.locator('details.pm121-portee summary').click()
    rendu.locator('details.pm121-portee select[name=portee]').select_option('dossier')
    rendu.locator('details.pm121-portee select[name=dossier]').select_option('DOS-003')
    with p.expect_navigation(timeout=int(15000 * f)):
        rendu.locator('details.pm121-portee button[type=submit]').click()
    _nav().attendre_calme(p)
    verifier('Ce dossier : DOS-003' in p.locator('.pm121-carte').first.inner_text(), 'portée « ce dossier » non appliquée')
    s.capture(sortie / 'P121r2-retenu.png')
    s.propre('P121r2 : ce que le logiciel a retenu de vous')
    for largeur, hauteur in ((1920, 1080), (390, 844)):
        p.set_viewport_size({'width': largeur, 'height': hauteur})
        for page in ('/prereglages', '/ce-que-je-retiens'):
            s.aller(page)
            verifier(p.evaluate(SANS_DEFILEMENT_H), '%s à %d px : défilement horizontal' % (page, largeur))
    s.propre('P121r2 : 1920 et 390 px')
    verifier(banc.modele.nombre() == 0, 'le modèle a été appelé (%d)' % banc.modele.nombre())


PARCOURS = (('P121b2', 'Aujourd’hui, bureau de l’avocat : Confiez un travail (point d’appel, plan sur demande, moteur des missions, IA en pause), '
             'trois listes À décider · À relire · Terminé, ouverture directe avec zoom (moins d’animations : sans), Terminé seulement avec preuve ; '
             '1366 × 768 sans défilement, 12 cliquables au plus, 390 px', p121b2_bureau),
            ('P121r2', 'Préréglage « Cabinet individuel · France » appliqué sur accord, ce que l’assistant peut lire (dossier ; toute la messagerie sur '
             'confirmation), ce que le logiciel a retenu de vous (corriger, retirer, rétablir, portée) ; 1920 et 390 px', p121r2_prereglages))
