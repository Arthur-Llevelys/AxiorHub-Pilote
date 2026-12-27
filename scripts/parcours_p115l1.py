"""5.6.115 (lot L1, Missions et assistant) : parcours P115a à P115h du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, version
serveur du banc, données fictives, aucun réseau, aucun modèle réel : le faux fournisseur du banc répond).

- P115a : demande d'un prospect sans dossier (seul un mot du nom d'un dossier) : elle part sans question, la carte propose « Dossier
  possible : … — Rattacher » ; un clic relance la même demande dans ce dossier, sans nouvelle saisie ;
- P115b : demande ambiguë (deux dossiers du même client) : « Sans dossier (tout le cabinet) », « Autre dossier » (dossier absent des
  candidats, trouvé par la recherche), « Créer un dossier » (client et intitulé, la même demande repart dedans) ; un document (Word) garde
  l'exigence d'un dossier (pas de « Sans dossier ») ;
- P115c : « Lancer dans ce dossier » en UN clic, le focus encore dans la liste des dossiers : « Lancement en cours… » aussitôt, une seule
  requête, réponse immédiate du serveur (lancement en arrière-plan) ;
- P115d : page Missions défilée, une mission choisie, un volet ouvert ; 75 s d'attente pendant lesquelles les missions avancent
  (actualisation automatique) : position de la liste, du détail et de la page, volet ouvert et mission choisie inchangés ;
- P115e : Missions tient dans 1366 × 768 et 1920 × 1080 (la page ne défile pas, la liste et le détail défilent chacun, pied d'actions
  visible) ; 390 px : liste puis détail, sans défilement horizontal ;
- P115f : mode simple (aucun libellé technique visible), puis « Afficher les détails techniques » coché (visibles) ;
- P115g : ancre « #mission-<id> » lue une fois puis effacée (rien ne bouge ensuite), filtres À relire / En cours / Non terminées /
  Toutes, flèches du clavier, interrupteur « Actualisation automatique » gardé pour la personne ;
- P115h : fenêtre de l'assistant compacte : demande longue sur trois lignes au plus, « Voir la demande entière » replié, instruction et
  bouton d'envoi visibles.
Aucune erreur JavaScript ni CSP, aucune requête vers une autre adresse que le banc.
"""
import json
from pathlib import Path
import time
import uuid
from parcours_delai import facteur as _facteur_delai   # noqa: E402 — 5.6.119 (lot 0, 0.9) : délais × AXIORHUB_FACTEUR_DELAI

SANS_DEFILEMENT = 'document.documentElement.scrollWidth <= window.innerWidth + 1'
PAGE_FIXE = 'document.documentElement.scrollHeight <= window.innerHeight + 1'
# élément visible dans la fenêtre et non recouvert en son centre ('' si oui, sinon la raison)
VISIBLE = """(sel) => { const n = Array.from(document.querySelectorAll(sel)).find(x => x.getClientRects().length && x.getBoundingClientRect().width > 0);
  if (!n) return 'absent'; const r = n.getBoundingClientRect();
  if (r.top < -1 || r.bottom > innerHeight + 1 || r.left < -1 || r.right > innerWidth + 1)
    return 'hors de la fenêtre (' + Math.round(r.top) + '-' + Math.round(r.bottom) + ' / ' + innerHeight + ')';
  const e = document.elementFromPoint(r.left + r.width / 2, r.top + Math.min(r.height / 2, 12));
  return e && (e === n || n.contains(e) || e.contains(n)) ? '' : 'recouvert par ' + (e ? e.tagName + '.' + e.className : 'rien'); }"""
TECHNIQUES = ('Reçu n°', 'Appels au modèle', 'Méthode transmise', 'Choix de l’IA', 'Manifeste des sources', 'Label IA', 'Données et services')


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _attendre(condition, quoi, delai=10.0, pas=0.2):
    fin = time.monotonic() + delai * _facteur_delai()
    while True:
        valeur = condition()
        if valeur:
            return valeur
        if time.monotonic() > fin:
            raise _nav().Echec('%s : non obtenu en %.0f s' % (quoi, delai))
        time.sleep(pas)


def _missions(banc):
    with banc.desk() as d:
        try:
            return [dict(r) for r in d.db.execute('SELECT id,instruction,state,matter,job_id,context FROM missions_v567 ORDER BY created, rowid')]
        except Exception:   # noqa: BLE001 — table pas encore créée
            return []


def _ajouter_dossier(banc, ident, client, adverse):
    """Dossier fictif de plus (même forme que ceux du banc) : deux dossiers du même client rendent une demande vraiment ambiguë."""
    from agent.common import private_json
    chemin = '/Dossiers/%s - %s c. %s' % (ident, client, adverse)
    (banc.cloud / chemin.lstrip('/')).mkdir(parents=True, exist_ok=True)
    fichier = Path(banc.config['matters_file'])
    dossiers = json.loads(fichier.read_text(encoding='utf-8'))
    if not any(m['id'] == ident for m in dossiers):
        dossiers.append({'id': ident, 'client_name': client, 'path': chemin, 'references': [ident], 'aliases': [client],
                         'correspondents': [{'email': client.lower() + '@example.test', 'role': 'client'}]})
        private_json(fichier, dossiers)


def _semer(banc, n, matter='DOS-001'):
    """``n`` missions enregistrées (questions fictives) avec leur travail en file, comme après n envois de l'assistant."""
    from agent import missions567
    ids = []
    with banc.desk() as d:
        for i in range(n):
            out = missions567.create(d, {'instruction': 'Question fictive n° %02d sur le dossier DURAND : quels délais restent à surveiller ?' % (i + 1),
                                         'matter': matter, 'intent': 'question', 'request_key': 'p115-' + uuid.uuid4().hex})
            ids.append(out['id'])
    return ids


def _details_techniques(p, actif):
    """Réglage « Afficher les détails techniques » de la personne (Mon compte), par la même route que le formulaire."""
    etat = p.evaluate("""async (actif) => { const m = n => (document.querySelector('meta[name="' + n + '"]') || {}).content || '';
      const r = await fetch(m('axiorhub-prefix') + '/api440/m56106/details', {method: 'POST', credentials: 'same-origin',
        headers: {'Content-Type': 'application/json', 'X-CSRF-Token': m('axiorhub-csrf')},
        body: JSON.stringify({details: actif, cle: 'parcours115' + Date.now()})}); return r.status; }""", actif)
    verifier(etat == 200, 'réglage des détails techniques refusé (HTTP %s)' % etat)


def _preparer(banc, s, largeur=1366, hauteur=900):
    p = s.page
    banc.modele.reponse = lambda corps: json.dumps({'answer': 'Réponse fictive du banc.', 'source_ids': [], 'limits': [], 'proposed_actions': []})
    p.set_viewport_size({'width': largeur, 'height': hauteur})
    s.connecter()
    # passages sans IA affichés après 4 s (5.6.80) : hors du sujet, et sans index plein texte sur le banc : liste vide
    p.route('**/api440/m5680/passages', lambda route: route.fulfill(status=200, content_type='application/json', body='{"passages": []}'))
    return p


def _volet(p):
    p.click('#ws-ai-launcher')
    p.wait_for_selector('#ws-ai-dock:not([hidden])')
    _nav()._attendre97(p, 'document.querySelectorAll("#ws-ai-matter option").length > 3', 'liste des dossiers du panneau')


def _envoyer(p, texte, dossier=''):
    p.select_option('#ws-ai-matter', dossier)
    p.fill('#ws-ai-question', texte)
    p.click('#ws-ai-send')


def _capture(banc, p, nom, sel=None):
    if getattr(banc, 'sortie', None):
        (p.locator(sel) if sel else p).screenshot(path=str(Path(banc.sortie) / nom))


# ------------------------------------------------------------------------------------------------ P115a : prospect sans dossier
def p115a_prospect(banc, s):
    nav = _nav()
    p = _preparer(banc, s)
    s.aller('/missions')
    _volet(p)
    texte = 'Un prospect, M. Bernard, demande nos honoraires pour un divorce : que lui répondre ?'
    _envoyer(p, texte)
    carte = nav._etat97(p, 'attente', 'demande de prospect partie sans question')
    m = _missions(banc)[-1]
    verifier(m['matter'] == '' and m['job_id'] and m['state'] != 'decision', 'la demande n’est pas partie sans dossier : %s' % m)
    verifier('Choix requis' not in carte.inner_text(), 'une question bloquante est encore posée pour une demande sans dossier')
    possible = carte.locator('.mission115-possible')
    verifier(possible.count() == 1 and 'Dossier possible : DOS-002 - MARTIN c. BERNARD' in possible.inner_text(),
             'aucun « Dossier possible » proposé : %r' % carte.inner_text()[:300])
    _capture(banc, p, 'P115a-dossier-possible.png', '#ws-ai-dock')
    s.propre('demande de prospect')
    controles = []
    p.on('request', lambda r: controles.append(r.url) if '/m567/mission/control' in r.url and r.method == 'POST' else None)
    possible.locator('[data-mission-control="rattacher"]').click()
    neuve = _attendre(lambda: next((x for x in _missions(banc) if x['id'] != m['id']), None), 'mission relancée dans le dossier')
    verifier((neuve['instruction'], neuve['matter']) == (texte, 'DOS-002'), 'la même demande n’est pas relancée dans DOS-002 : %s' % neuve)
    p.wait_for_selector('#ws-ai-current .mission567-card[data-mission-id="%s"]' % neuve['id'], timeout=10000)
    _attendre(lambda: (_missions(banc)[-1]['job_id']), 'travail de la demande rattachée')
    verifier(len(controles) == 1, 'Rattacher : %d requête(s) au lieu d’une' % len(controles))
    s.aller('/missions#mission-' + m['id'])
    detail = p.inner_text('#mission115-detail')
    verifier('Relancée dans le dossier DOS-002' in detail, 'la mission d’origine ne dit pas où elle a été relancée : %r' % detail[:300])
    s.propre('rattacher')


# ------------------------------------------------------------------------------------------------ P115b : sorties de la carte de choix
def p115b_sorties(banc, s):
    nav = _nav()
    _ajouter_dossier(banc, 'DOS-115', 'ZORVAL', 'LAMBERT')
    p = _preparer(banc, s)
    s.aller('/missions')
    _volet(p)
    texte = 'Fais le point ZORVAL ?'
    # 1. Sans dossier (tout le cabinet)
    _envoyer(p, texte)
    carte = nav._etat97(p, 'choix_requis', 'demande ambiguë entre deux dossiers ZORVAL')
    for libelle in ('Sans dossier (tout le cabinet)', 'Autre dossier', 'Créer un dossier', 'Lancer dans ce dossier'):
        verifier(libelle in carte.inner_text(), '« %s » absent de la carte de choix' % libelle)
    _capture(banc, p, 'P115b-choix.png', '#ws-ai-dock')
    m = _missions(banc)[-1]
    carte.locator('[data-matter="__sans_dossier__"]').click()
    _attendre(lambda: _missions(banc)[-1]['job_id'], 'demande lancée sans dossier')
    verifier(_missions(banc)[-1]['matter'] == '' and _missions(banc)[-1]['id'] == m['id'], 'la demande n’est pas partie sans dossier')
    s.propre('sans dossier')
    # 2. Autre dossier : DOS-002, absent des candidats, trouvé par la recherche
    _envoyer(p, texte)
    carte = nav._etat97(p, 'choix_requis', 'deuxième demande ambiguë')
    m = _missions(banc)[-1]
    candidats = carte.locator('select.mission567-choice option').evaluate_all('o => o.map(x => x.value)')
    verifier('DOS-002' not in candidats, 'DOS-002 figure déjà parmi les candidats : %s' % candidats)
    carte.locator('.mission115-autre > summary').click()
    carte.locator('.mission115-recherche').fill('BERNARD')
    p.wait_for_selector('#ws-ai-current select.mission567-choice option[value="DOS-002"]', state='attached', timeout=8000)
    if carte.locator('select.mission567-choice').input_value() != 'DOS-002':
        carte.locator('select.mission567-choice').select_option('DOS-002')
    carte.locator('[data-mission-control="resolve"]:not([data-matter])').click()
    _attendre(lambda: next((x for x in _missions(banc) if x['id'] == m['id'] and x['job_id']), None), 'demande lancée dans un autre dossier')
    verifier(next(x for x in _missions(banc) if x['id'] == m['id'])['matter'] == 'DOS-002', 'la demande n’est pas partie dans DOS-002')
    s.propre('autre dossier')
    # 3. Créer un dossier : client et intitulé, la même demande repart dans le dossier créé
    _envoyer(p, texte)
    carte = nav._etat97(p, 'choix_requis', 'troisième demande ambiguë')
    m = _missions(banc)[-1]
    carte.locator('.mission115-creer > summary').click()
    carte.locator('.mission115-creer-form input[name="client"]').fill('ZORVAL')
    carte.locator('.mission115-creer-form input[name="titre"]').fill('Affaire fictive 115')
    carte.locator('.mission115-creer-form button[type="submit"]').click()
    relue = _attendre(lambda: next((x for x in _missions(banc) if x['id'] == m['id'] and x['matter']), None), 'demande relancée dans le dossier créé', 15)
    with banc.desk() as d:
        cree = d.db.execute("SELECT id FROM dossiers5697 WHERE titre='Affaire fictive 115'").fetchone()
    verifier(cree and relue['matter'] == cree[0], 'la demande n’est pas repartie dans le dossier créé : %s / %s' % (relue['matter'], cree and cree[0]))
    _attendre(lambda: next((x for x in _missions(banc) if x['id'] == m['id'] and (x['job_id'] or x['state'] == 'error')), None), 'lancement dans le dossier créé', 15)
    s.propre('créer un dossier')
    # 4. un document (Word) garde l'exigence d'un dossier
    _envoyer(p, 'Prépare une note de synthèse sur Bernard.')
    carte = nav._etat97(p, 'choix_requis', 'document sans dossier')
    verifier(carte.locator('[data-matter="__sans_dossier__"]').count() == 0, '« Sans dossier » proposé pour un document Word')
    verifier('Autre dossier' in carte.inner_text() and 'Créer un dossier' in carte.inner_text(), 'sorties absentes pour un document')
    s.propre('document')


# ------------------------------------------------------------------------------------------------ P115c : un seul clic
def p115c_un_clic(banc, s):
    nav = _nav()
    _ajouter_dossier(banc, 'DOS-115', 'ZORVAL', 'LAMBERT')
    p = _preparer(banc, s)
    s.aller('/aujourdhui')
    _volet(p)
    _envoyer(p, 'Fais le point ZORVAL ?')
    carte = nav._etat97(p, 'choix_requis', 'demande ambiguë')
    m = _missions(banc)[-1]
    liste = carte.locator('select.mission567-choice')
    verifier(liste.evaluate('s => s.size') > 1, 'le choix est une liste déroulante (à refermer avant de cliquer)')
    liste.focus()
    p.keyboard.press('ArrowDown')                     # choix au clavier : le focus reste dans la liste des dossiers
    verifier(liste.input_value() != '' and p.evaluate('document.activeElement.classList.contains("mission567-choice")'), 'choix non fait dans la liste')
    controles = []
    p.on('request', lambda r: controles.append(r.url) if '/m567/mission/control' in r.url and r.method == 'POST' else None)
    debut = time.monotonic()
    with p.expect_response(lambda r: '/m567/mission/control' in r.url) as rep:
        carte.locator('[data-mission-control="resolve"]:not([data-matter])').click()
        verifier(p.locator('#ws-ai-current .mission115-lancement').count() == 1 or rep.is_done(), '« Lancement en cours… » non affiché au clic')
    duree = time.monotonic() - debut
    verifier(rep.value.ok, 'lancement refusé (HTTP %d)' % rep.value.status)
    print('    P115c : réponse du serveur en %.2f s' % duree)
    verifier(duree < 3, 'réponse du serveur trop lente (%.1f s)' % duree)
    nav._attendre97(p, 'document.querySelector("#ws-ai-current .mission567-card") && document.querySelector("#ws-ai-current .mission567-card").dataset.etat !== "choix_requis"',
                    'carte après le lancement')
    _attendre(lambda: next((x for x in _missions(banc) if x['id'] == m['id'] and x['job_id']), None), 'travail créé après un seul clic')
    p.wait_for_timeout(1500)
    verifier(len(controles) == 1, '%d requête(s) de lancement au lieu d’une' % len(controles))
    nav._etat97(p, 'attente', 'demande en file après un seul clic')
    s.propre('un seul clic')


# ------------------------------------------------------------------------------------------------ P115d : rien ne bouge seul
POSITIONS = """() => { const l = document.querySelector('#mission567-list'), c = document.querySelector('.mission115-detail-corps');
  const choisie = document.querySelector('#mission567-list .mission115-choisir[aria-pressed="true"]');
  const vue = choisie ? Math.round(choisie.closest('li').getBoundingClientRect().top - l.getBoundingClientRect().top) : null;   // ce que l'on VOIT
  return {liste: l.scrollTop, vue: vue, detail: c.scrollTop, page: window.scrollY, hash: location.hash,
          choisie: choisie ? choisie.closest('li').dataset.missionId : '', carte: (c.querySelector('.mission567-card') || {dataset: {}}).dataset.missionId || '',
          ouverts: Array.from(c.querySelectorAll('details[open] > summary')).map(x => x.textContent.trim()),
          etats: Array.from(document.querySelectorAll('#mission567-list .mission115-etat')).map(x => x.textContent)}; }"""


def p115d_stable(banc, s):
    ids = _semer(banc, 24)
    p = _preparer(banc, s, 1366, 768)
    s.aller('/missions')
    lignes = p.locator('#mission567-list .mission115-ligne')
    verifier(lignes.count() == 24, '%d lignes au lieu de 24' % lignes.count())
    p.evaluate("document.querySelector('#mission567-list').scrollTop = 240")
    choisie = ids[10]
    p.click('#mission567-list li[data-mission-id="%s"] .mission115-choisir' % choisie)
    p.click('.mission115-detail-corps .mission115-preparation > summary')
    p.evaluate("document.querySelector('.mission115-detail-corps').scrollTop = 60")
    p.mouse.move(5, 5)
    avant = p.evaluate(POSITIONS)
    verifier(avant['liste'] > 0 and avant['choisie'] == choisie and 'Comment la réponse a été préparée' in avant['ouverts'], 'préparation incomplète : %s' % avant)
    debut = time.monotonic()
    p.wait_for_timeout(20000)
    verifier(banc.travailler(limite=30) >= 10, 'les missions n’ont pas avancé')   # les états changent : l'actualisation a de quoi faire
    p.evaluate('document.dispatchEvent(new Event("axiorhub:activity"))')
    while time.monotonic() - debut < 75:
        p.wait_for_timeout(1000)
    apres = p.evaluate(POSITIONS)
    print('    P115d : avant %s' % {k: v for k, v in avant.items() if k != 'etats'})
    print('    P115d : après %s' % {k: v for k, v in apres.items() if k != 'etats'})
    verifier(any('Réponse prête' in x for x in apres['etats']), 'la liste n’a pas été actualisée en 75 s : %s' % apres['etats'][:5])
    # 5.6.118 (lot G) : la liste se juge à ce que l'on voit (ligne choisie au même endroit) : sous Linux, des lignes au-dessus de la vue
    # changent de hauteur avec les polices du système, et la valeur brute du défilement change sans que rien ne bouge à l'écran
    for cle in ('vue', 'detail', 'page'):
        verifier(abs(apres[cle] - avant[cle]) <= 2, 'position « %s » changée seule : %s puis %s' % (cle, avant[cle], apres[cle]))
    verifier(apres['choisie'] == choisie and apres['carte'] == choisie, 'mission choisie changée seule : %s' % apres['choisie'])
    verifier('Comment la réponse a été préparée' in apres['ouverts'], 'volet refermé par l’actualisation : %s' % apres['ouverts'])
    _capture(banc, p, 'P115d-missions-apres-75s.png')
    s.propre('Missions stable pendant 75 s')


# ------------------------------------------------------------------------------------------------ P115e : un écran
def p115e_un_ecran(banc, s):
    _semer(banc, 30)
    p = _preparer(banc, s, 1366, 768)
    for largeur, hauteur in ((1366, 768), (1920, 1080)):
        p.set_viewport_size({'width': largeur, 'height': hauteur})
        s.aller('/missions')
        p.wait_for_timeout(300)
        mesure = p.evaluate("""() => { const l = document.querySelector('#mission567-list'), c = document.querySelector('.mission115-detail-corps');
          return {page: document.documentElement.scrollHeight - innerHeight, liste: [l.scrollHeight, l.clientHeight, getComputedStyle(l).overflowY],
                  detail: getComputedStyle(c).overflowY}; }""")
        verifier(p.evaluate(PAGE_FIXE), '%d × %d : la page défile en entier (%s px de trop)' % (largeur, hauteur, mesure['page']))
        verifier(mesure['liste'][0] > mesure['liste'][1] and mesure['liste'][2] in ('auto', 'scroll'), 'la liste ne défile pas seule : %s' % mesure)
        verifier(mesure['detail'] in ('auto', 'scroll'), 'le détail ne défile pas seul : %s' % mesure)
        for sel in ('.mission115-filtres', '[data-mission115-auto]', '#mission115-detail .mission115-pied'):
            etat = p.evaluate(VISIBLE, sel)
            verifier(not etat, '%d × %d : %s %s' % (largeur, hauteur, sel, etat))
        p.evaluate("document.querySelector('.mission115-detail-corps').scrollTop = 99999")
        etat = p.evaluate(VISIBLE, '#mission115-detail .mission115-pied')
        verifier(not etat, '%d × %d : pied d’actions caché après défilement du détail : %s' % (largeur, hauteur, etat))
        _capture(banc, p, 'P115e-missions-%dx%d.png' % (largeur, hauteur))
        s.propre('Missions %d × %d' % (largeur, hauteur))
    p.set_viewport_size({'width': 390, 'height': 844})
    s.aller('/missions')
    p.wait_for_timeout(300)
    verifier(p.evaluate(SANS_DEFILEMENT), '390 px : défilement horizontal')
    ordre = p.evaluate("() => [document.querySelector('#mission567-list').getBoundingClientRect().top, document.querySelector('#mission115-detail').getBoundingClientRect().top]")
    verifier(ordre[0] < ordre[1], '390 px : le détail n’est pas sous la liste : %s' % ordre)
    _capture(banc, p, 'P115e-missions-390.png')
    s.propre('Missions 390 px')


# ------------------------------------------------------------------------------------------------ P115f : mode simple, puis détails techniques
def p115f_mode_simple(banc, s):
    nav = _nav()
    p = _preparer(banc, s, 1366, 900)
    _details_techniques(p, False)   # 5.6.123 : affichés par défaut ; le mode simple s'éprouve après les avoir masqués
    s.aller('/missions')
    _volet(p)
    _envoyer(p, 'Résume la situation fictive du dossier DURAND.', 'DOS-001')
    nav._etat97(p, 'attente', 'question enregistrée')
    verifier(banc.travailler() >= 1, 'le travail n’a pas été exécuté')
    p.evaluate('document.dispatchEvent(new Event("axiorhub:activity"))')
    nav._etat97(p, 'reponse_prete', 'réponse du travail exécuté', 15000)
    s.aller('/missions')
    _volet(p)
    nav._etat97(p, 'reponse_prete', 'réponse relue dans le volet', 15000)
    textes = p.inner_text('#mission115-detail') + '\n' + p.inner_text('#ws-ai-current')
    vus = [x for x in TECHNIQUES if x in textes] + (['Détails'] if '\nDétails\n' in '\n' + textes + '\n' else []) + (['JSON brut'] if '{"' in textes else [])
    verifier(not vus, 'mode simple : libellés techniques visibles : %s' % vus)
    verifier(p.locator('#mission115-detail .ax-technique').count() >= 1, 'aucun détail technique marqué dans la carte')
    _capture(banc, p, 'P115f-mode-simple.png')
    s.propre('mode simple')
    _details_techniques(p, True)
    s.aller('/missions')
    verifier(p.evaluate('document.body.hasAttribute("data-details-techniques")'), 'réglage non posé sur la page')
    p.locator('#mission115-detail details.v122-details > summary').first.click()   # 5.6.134 : la réponse d'abord, le reçu et les gestes dans « Détails de la mission »
    textes = p.inner_text('#mission115-detail')
    verifier('Reçu n°' in textes and 'Détails' in textes, 'détails techniques cochés mais invisibles : %r' % textes[:400])
    _capture(banc, p, 'P115f-details-techniques.png')
    _details_techniques(p, False)
    s.propre('détails techniques')


# ------------------------------------------------------------------------------------------------ P115g : ancre, filtres, interrupteur
def p115g_ancre_filtres(banc, s):
    ids = _semer(banc, 12)
    p = _preparer(banc, s, 1366, 768)
    verifier(banc.travailler(limite=4) >= 1, 'aucune mission n’a abouti')       # quelques réponses prêtes (« À relire »)
    cible = ids[2]
    s.aller('/missions#mission-' + cible)
    etat = p.evaluate(POSITIONS)
    verifier(etat['choisie'] == cible and etat['carte'] == cible, 'l’ancre ne choisit pas la mission : %s' % etat['choisie'])
    verifier(etat['hash'] == '', 'ancre restée dans l’adresse : %s' % etat['hash'])
    p.wait_for_timeout(12000)
    p.evaluate('document.dispatchEvent(new Event("axiorhub:activity"))')
    p.wait_for_timeout(1500)
    apres = p.evaluate(POSITIONS)
    verifier(apres['page'] == etat['page'] and apres['liste'] == etat['liste'] and apres['choisie'] == cible, 'la page a bougé après l’ancre : %s puis %s' % (etat, apres))
    visibles = "() => Array.from(document.querySelectorAll('#mission567-list .mission115-ligne')).filter(x => !x.hidden).map(x => x.dataset.filtre)"
    for filtre, admis in (('a_relire', {'a_relire'}), ('en_cours', {'en_cours'}), ('non_terminees', {'en_cours', 'a_reprendre'})):
        p.click('[data-filtre115="%s"]' % filtre)
        vus = p.evaluate(visibles)
        verifier(vus and set(vus) <= admis, 'filtre %s : lignes %s' % (filtre, vus))
        verifier(p.get_attribute('[data-filtre115="%s"]' % filtre, 'aria-pressed') == 'true', 'filtre %s non marqué' % filtre)
    p.click('[data-filtre115="toutes"]')
    verifier(len(p.evaluate(visibles)) == 12, 'Toutes : %d lignes' % len(p.evaluate(visibles)))
    p.click('#mission567-list li[data-mission-id="%s"] .mission115-choisir' % ids[-1])
    p.keyboard.press('ArrowDown')
    verifier(p.evaluate(POSITIONS)['choisie'] == ids[-2], 'la flèche ne passe pas à la mission suivante')
    p.uncheck('[data-mission115-auto]')
    p.wait_for_timeout(500)
    s.aller('/missions')
    verifier(not p.is_checked('[data-mission115-auto]'), 'interrupteur « Actualisation automatique » non gardé')
    p.check('[data-mission115-auto]')
    p.wait_for_timeout(500)
    s.aller('/missions')
    verifier(p.is_checked('[data-mission115-auto]'), 'interrupteur non rétabli')
    s.propre('ancre, filtres et interrupteur')


# ------------------------------------------------------------------------------------------------ P115h : volet compact
def p115h_volet_compact(banc, s):
    nav = _nav()
    p = _preparer(banc, s, 1366, 768)
    s.aller('/aujourdhui')
    _volet(p)
    texte = ('Résume la situation fictive du dossier DURAND : ' + ' '.join('point fictif n° %d à reprendre dans la synthèse,' % i for i in range(1, 30))
             + ' puis conclus en une phrase.')
    _envoyer(p, texte, 'DOS-001')
    carte = nav._etat97(p, 'attente', 'demande longue enregistrée')
    mesure = carte.locator('.mission115-demande-texte').evaluate("h => ({haut: h.getBoundingClientRect().height, ligne: parseFloat(getComputedStyle(h).lineHeight) || 24})")
    verifier(mesure['haut'] <= mesure['ligne'] * 3 + 4, 'demande sur plus de trois lignes : %s' % mesure)
    entiere = carte.locator('.mission115-demande-entiere')
    verifier(entiere.count() == 1 and not entiere.evaluate('d => d.open'), '« Voir la demande entière » absent ou déplié')
    for sel in ('#ws-ai-question', '#ws-ai-send'):
        etat = p.evaluate(VISIBLE, sel)
        verifier(not etat, 'volet : %s %s' % (sel, etat))
    _capture(banc, p, 'P115h-volet-compact.png', '#ws-ai-dock')
    entiere.locator('summary').click()
    verifier('conclus en une phrase' in entiere.inner_text(), 'la demande entière ne s’affiche pas')
    s.propre('volet compact')


PARCOURS = (('P115a', 'Missions : demande de prospect sans dossier partie sans question, « Dossier possible — Rattacher »', p115a_prospect),
            ('P115b', 'Choix du dossier : Sans dossier, Autre dossier (hors candidats), Créer un dossier ; document : dossier exigé', p115b_sorties),
            ('P115c', '« Lancer dans ce dossier » en un seul clic, focus dans la liste, réponse immédiate', p115c_un_clic),
            ('P115d', 'Missions défilée, mission choisie, volet ouvert : 75 s d’actualisation sans aucun mouvement', p115d_stable),
            ('P115e', 'Missions tient dans 1366 × 768 et 1920 × 1080, pied d’actions visible ; 390 px sans débordement', p115e_un_ecran),
            ('P115f', 'Mode simple sans libellé technique, puis détails techniques visibles', p115f_mode_simple),
            ('P115g', 'Ancre lue une fois puis effacée, filtres, flèches, interrupteur d’actualisation gardé', p115g_ancre_filtres),
            ('P115h', 'Fenêtre de l’assistant : demande sur trois lignes, instruction et envoi visibles', p115h_volet_compact))
