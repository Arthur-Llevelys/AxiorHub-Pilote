"""5.6.119 (audit de la 5.6.118, R04 « interface et état fiables ») : parcours P119r du banc ``scripts/parcours-navigateur.py`` (vrai
navigateur, données fictives, aucun service réel).

Données fictives : un contrat préparé du dossier DOS-001 (registre des livrables), une messagerie IMAP SIMULÉE (courriel de DURAND avec une
pièce jointe et une réponse préparée déposée dans « Brouillons », inscrite au registre), une mission « Réponds aux dernières conclusions de
MARTIN » menée jusqu'au « Résultat à valider » (comme P118o : faux modèle local).

Recette visuelle à trois tailles — 1920 × 1080, 125 % (1536 × 864 à deviceScaleFactor 1,25 sous Chromium et Edge) et mobile (390 × 844) —
d'Aujourd'hui, du lecteur de courriels, de Produire, du dossier (Travaux) et du panneau assistant (carte « Résultat à valider ») :
1. chaque carte a AU PLUS une action principale visible (bouton plein : compléter, relire ou reprendre) ; les autres actions sont dans un
   menu ou une zone repliée ; une carte qui attend l'avocat (« À relire », « À compléter », « Échec », questions, résultat à valider) en a
   exactement une ;
2. aucun ``<details>`` n'est ouvert à l'affichage (les détails sont repliés) ;
3. le même livrable porte le même identifiant (``data-livrable`` et « Réf. » visible) sur chaque écran : contrat (Aujourd'hui, Produire,
   dossier, liste des documents), réponse préparée (Aujourd'hui › Courriels et lecteur de courriels), fichiers de la mission (carte
   « Résultat à valider », Produire, dossier) ;
4. aucun défilement horizontal, aucune erreur JavaScript ni requête hors du banc.
Le relevé (nombre d'actions principales par carte et par écran, détails ouverts, identifiants) est écrit dans ``P119r-releve.json`` ; avec
``AXIORHUB_P119R_RELEVE=1``, il est seulement écrit (relevé « avant »), sans rien exiger.
"""
from email import policy
from email.message import EmailMessage
import json
import os
from pathlib import Path
import sys

import parcours_p109h as H
import parcours_p118o as O

ROOT = Path(__file__).resolve().parent.parent
TAILLES = (('1920', 1920, 1080, 1.0), ('125', 1536, 864, 1.25), ('390', 390, 844, 1.0))
# Cartes de chaque écran (sélecteurs du DOM) ; le panneau du lecteur de courriels compte pour une carte
CARTES = {
    'aujourdhui': '#a89-travail li.a89-ligne, #f96-lignes-zone li.f96-ligne, li.f96-ligne',
    'courriels': '#bx5625-panel',
    'produire': '#p100-documents li.p100-carte, .q51-item',
    'dossier': 'article.mi51-card, li.l89-ligne',
    'livrables': 'li.l89-ligne',
    'assistant': '#ws-ai-current .mission567-card',
}
# Mesure d'une carte : actions principales visibles (bouton plein .ax-btn, ni « ghost », ni « danger », ni « warn »), boutons secondaires
# visibles, <details> ouverts, identifiants de livrable (attributs et « Réf. » affichées). Un élément d'un <details> fermé n'est pas visible.
MESURE = r"""(sel) => {
  const cache = (n) => { for (let x = n; x; x = x.parentElement) { if (x.tagName === 'DETAILS' && !x.open && !(n.closest('summary') && n.closest('summary').parentElement === x)) return true; } return false; };
  const vis = (n) => !!n && n.getClientRects().length > 0 && getComputedStyle(n).visibility !== 'hidden' && !cache(n);
  const principal = (b) => !/(^|\s)(ghost|danger|warn)(\s|$)/.test(b.className);
  return Array.from(document.querySelectorAll(sel)).filter(vis).map(c => {
    const boutons = Array.from(c.querySelectorAll('.ax-btn')).filter(vis);
    // bouton plein à l'écran (quelle que soit sa classe) : fond opaque et foncé ou coloré
    const plein = (b) => { const m = getComputedStyle(b).backgroundColor.match(/[\d.]+/g) || []; const [r, g, bl, a] = [+m[0], +m[1], +m[2], m[3] === undefined ? 1 : +m[3]];
      return a > 0.5 && (0.2126 * r + 0.7152 * g + 0.0722 * bl) < 200; };
    const pleins = Array.from(c.querySelectorAll('button, a, summary, input[type=submit]')).filter(b => vis(b) && plein(b)).map(b => (b.textContent || b.value || '').trim().replace(/\s+/g, ' ').slice(0, 40));
    const refs = Array.from(c.querySelectorAll('[data-livrable]')).concat(c.hasAttribute('data-livrable') ? [c] : []).map(n => n.getAttribute('data-livrable')).filter(Boolean);
    const affiches = Array.from(c.querySelectorAll('.i119-ref')).filter(vis).map(n => [n.getAttribute('data-livrable') || '', n.textContent.trim()]);
    const r = c.getBoundingClientRect();
    return {classe: String(c.className).slice(0, 60), titre: (c.innerText || '').trim().split('\n')[0].slice(0, 80),
            principales: boutons.filter(principal).map(b => b.textContent.trim().replace(/\s+/g, ' ').slice(0, 60)),
            secondaires: boutons.filter(b => !principal(b)).map(b => b.textContent.trim().replace(/\s+/g, ' ').slice(0, 40)),
            pleins: pleins, ouverts: c.querySelectorAll('details[open]').length, details: c.querySelectorAll('details').length,
            livrables: Array.from(new Set(refs)), references: affiches, deborde: Math.max(0, Math.round(c.scrollWidth - c.clientWidth)),
            largeur: Math.round(r.width)};
  });
}"""


def verifier(condition, message):
    H._nav().verifier(condition, message)


def _releve_seul():
    return os.environ.get('AXIORHUB_P119R_RELEVE') == '1'


# ------------------------------------------------------------------------------------------------ tailles
def _chromium(s):
    """Chromium et Edge (même moteur) : la densité de 125 % est émulée par le protocole DevTools ; WebKit : taille seule."""
    navigateur = getattr(s.context, 'browser', None)
    return bool(navigateur) and navigateur.browser_type.name == 'chromium'


def taille(s, nom):
    """Taille d'écran : 1920 × 1080 ; 125 % (1536 × 864 en pixels CSS, densité 1,25 sous Chromium et Edge) ; mobile 390 × 844."""
    p = s.page
    _, largeur, hauteur, densite = next(t for t in TAILLES if t[0] == nom)
    chromium = _chromium(s)
    cdp = getattr(s, '_cdp119r', None)
    if chromium and cdp is None:
        cdp = s._cdp119r = s.context.new_cdp_session(p)
    if chromium and getattr(s, '_densite119r', 1.0) != 1.0:
        cdp.send('Emulation.clearDeviceMetricsOverride')
        s._densite119r = 1.0
    p.set_viewport_size({'width': largeur + 1, 'height': hauteur})   # deux tailles : la taille voulue est toujours réappliquée
    p.set_viewport_size({'width': largeur, 'height': hauteur})
    if chromium and densite != 1.0:
        cdp.send('Emulation.setDeviceMetricsOverride', {'width': largeur, 'height': hauteur, 'deviceScaleFactor': densite, 'mobile': False})
        s._densite119r = densite
    p.wait_for_timeout(400)
    lu = p.evaluate('[window.innerWidth, window.devicePixelRatio]')
    verifier(lu[0] == largeur, 'largeur de la fenêtre %s au lieu de %d (%s)' % (lu[0], largeur, nom))
    if chromium:
        verifier(abs(lu[1] - densite) < 0.01, 'densité %s au lieu de %s (%s)' % (lu[1], densite, nom))


# ------------------------------------------------------------------------------------------------ données fictives
def _courrier(banc):
    """Messagerie SIMULÉE : quatre courriels, celui de DURAND avec une pièce jointe, et sa réponse préparée déposée dans « Brouillons »
    (inscrite au registre comme le fait la lecture des brouillons). Rend (serveur, uid du courriel, identifiant du livrable de la réponse)."""
    sys.path.insert(0, str(ROOT / 'scripts'))
    from parcours_p106l import preparer_messagerie
    from agent import livrables5689
    from agent.boite5625 import _account
    from agent.common import digest
    serveur = preparer_messagerie(banc, n=4)
    from faux_imap56106 import message   # dossier tests/ ajouté au chemin par preparer_messagerie
    uid = serveur.ajouter('INBOX', message(701, objet='Pièces du dossier DOS-001 — DURAND', expediteur='Durand <durand@example.test>', piece=True), set())
    brouillon = EmailMessage()
    brouillon['From'], brouillon['To'] = 'cabinet@example.test', 'durand@example.test'
    brouillon['Subject'], brouillon['Message-ID'], brouillon['In-Reply-To'] = 'RE: Pièces du dossier DOS-001 — DURAND', '<axiorhub-p119r@example.test>', '<l106-701@example.test>'
    brouillon['Date'] = 'Mon, 07 Dec 2026 09:00:00 +0100'
    brouillon.set_content('Bonjour Madame DURAND, nous avons bien reçu vos pièces (réponse fictive).')
    duid = serveur.ajouter('Drafts', brouillon.as_bytes(policy=policy.SMTP), {'\\Draft'})
    validite = serveur.boites['Drafts']['validite']
    cle = digest('|'.join([_account(banc.config['mail']), 'INBOX', serveur.boites['INBOX']['validite'], str(uid)]))
    with banc.desk() as d:
        livrables5689.ensure_schema(d)
        livrables5689.observe(d, {'service': 'messagerie', 'object': 'mail:%s:%s' % (validite, duid), 'version': '2026-12-07T08:00:00+00:00',
                                  'document_id': 'courriel-' + digest(cle)[:32], 'matter': 'DOS-001', 'kind': 'courriel', 'label': 'Courriel',
                                  'title': 'RE: Pièces du dossier DOS-001 — DURAND', 'state': 'verified', 'when': '2026-12-07T08:00:00+00:00',
                                  'response_id': cle, 'deposit_state': 'depose', 'deposit_ref': '%s:%s' % (validite, duid),
                                  'provenance': {'producteur': 'messagerie'}})
        d.db.commit()
        row = d.db.execute("SELECT document_id FROM prepared_items5689 WHERE response_id=? AND lifecycle='current'", (cle,)).fetchone()
    verifier(row, 'la réponse préparée n’a pas été inscrite au registre')
    return serveur, uid, row[0]


def _mission(banc, s, sortie, releve):
    """Mission « Réponds aux dernières conclusions de MARTIN » depuis le panneau assistant (comme P118o) ; relevé du panneau aux trois tailles
    à l'état « Questions à trancher », puis réponses jusqu'au « Résultat à valider ». Rend l'identifiant de la mission."""
    p = s.page
    O.preparer(banc)
    taille(s, '1920')
    s.aller('/missions')
    p.route('**/api440/m5680/passages', lambda route: route.fulfill(status=200, content_type='application/json', body='{"passages": []}'))
    p.click('#ws-ai-launcher')
    p.wait_for_selector('#ws-ai-dock:not([hidden])')
    p.wait_for_function('() => document.querySelectorAll("#ws-ai-matter option").length > 3', timeout=15000)
    p.select_option('#ws-ai-matter', 'DOS-001')
    p.fill('#ws-ai-question', O.DEMANDE)
    with p.expect_response(lambda r: '/m567/mission/create' in r.url) as rep:
        p.click('#ws-ai-send')
    verifier(rep.value.ok, 'mission refusée (HTTP %d)' % rep.value.status)
    mission = rep.value.json()['resultat118']['mission']
    p.wait_for_selector('#ws-ai-current .mission567-card .r118-carte', timeout=20000)
    O._travailler(banc)
    vu = False
    for _ in range(4):
        p.wait_for_function('() => { const c = document.querySelector("#ws-ai-current .r118-carte .r118-etat"); return c && ["questions", "a_valider"].includes(c.dataset.etat); }',
                            timeout=60000)
        if O._etat(p) == 'a_valider' and not p.locator('#ws-ai-current .r118-carte form.r118-questions').count():
            break
        p.wait_for_selector('#ws-ai-current .r118-carte form.r118-questions fieldset', timeout=20000)
        p.wait_for_timeout(600)
        if not vu:
            mesurer_ecran(s, 'assistant_questions', 'assistant', sortie, releve, scroll='#ws-ai-current .r118-carte')
            taille(s, '1920')
            vu = True
        O._repondre(p, O._carte(p))
        O._travailler(banc)
    O._attendre_etat(p, 'a_valider')
    p.wait_for_selector('#ws-ai-current .r118-carte .r118-elements', timeout=20000)
    p.wait_for_timeout(800)
    s.propre('mission jusqu’au résultat à valider')
    mesurer_ecran(s, 'assistant_resultat', 'assistant', sortie, releve, scroll='#ws-ai-current .r118-carte')
    taille(s, '1920')
    return mission


# ------------------------------------------------------------------------------------------------ relevé
def mesurer_ecran(s, ecran, genre, sortie, releve, aller=None, scroll=None, apres=None):
    """Mesure d'un écran aux trois tailles : cartes, défilement horizontal, capture."""
    p = s.page
    for nom, *_ in TAILLES:
        taille(s, nom)
        if aller:
            aller()
        if apres:
            apres()
        p.wait_for_timeout(500)
        if scroll:
            p.evaluate('(s) => { const n = document.querySelector(s); if (n) n.scrollIntoView({block: "start"}); }', scroll)
            p.wait_for_timeout(200)
        cartes = p.evaluate(MESURE, CARTES[genre])
        releve.setdefault(ecran, {})[nom] = {'cartes': cartes, 'defilement_horizontal': not p.evaluate(H.SANS_DEFILEMENT)}
        if nom == '390':
            p.evaluate("() => document.querySelectorAll('.cx48-user, .ws-user').forEach(n => { n.style.visibility = 'hidden'; })")
            p.screenshot(path=str(sortie / ('P119r-%s-%s.png' % (ecran, nom))), full_page=True)
        else:
            s.capture(sortie / ('P119r-%s-%s.png' % (ecran, nom)))
        s.propre('%s (%s)' % (ecran, nom))


def _ouvrir_courriel(p, uid):
    from parcours_p106l import attendre_liste
    attendre_liste(p)
    p.locator('#bx5625-rows .ax-row[data-uid="%s"]' % uid).first.click()
    p.wait_for_selector('#bx5625-panel .bx5625-replies', timeout=20000)
    p.wait_for_timeout(1200)


def exiger(releve, ids):
    """Règles R04 sur le relevé ; rend la liste des écarts (vide : tout est conforme)."""
    ecarts = []
    attendent = ('À relire', 'À compléter', 'Échec', 'Questions à trancher', 'À valider')
    for ecran, tailles in releve.items():
        for nom, m in tailles.items():
            if m['defilement_horizontal']:
                ecarts.append('%s (%s) : défilement horizontal' % (ecran, nom))
            for c in m['cartes']:
                if len(c['principales']) > 1:
                    ecarts.append('%s (%s) : %d actions principales sur « %s » : %s' % (ecran, nom, len(c['principales']), c['titre'], c['principales']))
                if len(c['pleins']) > 1:
                    ecarts.append('%s (%s) : %d boutons pleins à l’écran sur « %s » : %s' % (ecran, nom, len(c['pleins']), c['titre'], c['pleins']))
                if c['ouverts']:
                    ecarts.append('%s (%s) : %d détail(s) ouvert(s) sur « %s »' % (ecran, nom, c['ouverts'], c['titre']))
                if c['deborde'] > 1:
                    ecarts.append('%s (%s) : « %s » déborde de %d px' % (ecran, nom, c['titre'], c['deborde']))
    # même identifiant d'un écran à l'autre : chaque livrable attendu est retrouvé, avec la même « Réf. », sur les écrans attendus
    for doc, ecrans in ids.items():
        refs = set()
        for ecran in ecrans:
            vus = [c for c in releve.get(ecran, {}).get('1920', {}).get('cartes', []) if doc in c['livrables']]
            if not vus:
                ecarts.append('%s : livrable %s absent ou sans identifiant' % (ecran, doc[:12]))
            for c in vus:
                miens = {texte for ident, texte in c['references'] if ident == doc}
                refs.update(miens)
                if not miens:
                    ecarts.append('%s : livrable %s sans « Réf. » affichée' % (ecran, doc[:12]))
        if len(refs) > 1:
            ecarts.append('livrable %s : références différentes selon l’écran : %s' % (doc[:12], sorted(refs)))
    return ecarts, attendent


def p119r_interface(banc, s):
    import smtplib
    p = s.page
    sortie = Path(banc.sortie)
    releve = {}
    contrat = banc.semer_livrable()
    avant_modele = banc.modele.reponse
    banc.modele.reponse = O.reponse_mission
    smtp = smtplib.SMTP, smtplib.SMTP_SSL

    def interdit(*_a, **_k):
        raise AssertionError('P119r : envoi SMTP tenté')
    smtplib.SMTP = smtplib.SMTP_SSL = interdit
    from parcours_p106l import restaurer_messagerie
    try:
        serveur, uid, reponse = _courrier(banc)
        s.connecter()
        # ------------------------------------------------------------------ 1. panneau assistant (questions, puis résultat à valider)
        mission = _mission(banc, s, sortie, releve)
        with banc.desk() as d:
            from agent import livrables5689
            livrables5689.synchroniser(d, force=True)
            fichiers = [r[0] for r in d.db.execute("SELECT DISTINCT document_id FROM prepared_items5689 WHERE source_service='missions5614' AND lifecycle='current'")]
        # ------------------------------------------------------------------ 2. écrans des livrables
        mesurer_ecran(s, 'aujourdhui', 'aujourdhui', sortie, releve, aller=lambda: s.aller('/aujourdhui'))
        mesurer_ecran(s, 'aujourdhui_courriels', 'aujourdhui', sortie, releve, aller=lambda: s.aller('/aujourdhui'),
                      apres=lambda: p.locator('#a89-liste-onglet-courriels').click() if p.locator('#a89-liste-onglet-courriels').count() else None)
        mesurer_ecran(s, 'courriels', 'courriels', sortie, releve, aller=lambda: (s.aller('/courriels'), _ouvrir_courriel(p, uid)))
        mesurer_ecran(s, 'produire', 'produire', sortie, releve, aller=lambda: s.aller('/production?docs=tout'))
        # dossier › Travail de l'IA : cartes des missions, puis « Documents préparés et échanges avec l'agent » déplié par l'avocat
        mesurer_ecran(s, 'dossier', 'dossier', sortie, releve, aller=lambda: s.aller('/dossier?id=DOS-001&vue=travaux'),
                      apres=lambda: p.evaluate('() => document.querySelectorAll("details.d79-fold").forEach(d => { d.open = true; })'), scroll='#d51-missions, .d51-missions')
        mesurer_ecran(s, 'livrables', 'livrables', sortie, releve, aller=lambda: s.aller('/livrables'))
        carte = p.evaluate('async (u) => { const r = await fetch(u, {credentials: "same-origin"}); return await r.json(); }',
                           banc.url + '/api440/m56118/resultat/carte?mission=' + mission)
        acte = next((e.get('livrable') or '' for e in carte.get('elements') or [] if e.get('role') == 'acte_word'), '')
        (sortie / 'P119r-releve.json').write_text(json.dumps({'mission': mission, 'contrat': contrat['document_id'], 'reponse': reponse, 'fichiers_mission': fichiers,
                                                              'acte_word': acte, 'ecrans': releve}, ensure_ascii=False, indent=1), encoding='utf-8')
        # contrat (Produire, liste du dossier, liste des documents) ; réponse préparée (Aujourd'hui › Courriels, lecteur) ; conclusions de la
        # mission (carte « Résultat à valider », Aujourd'hui, Produire, carte de la mission et liste du dossier)
        ids = {contrat['document_id']: ('produire', 'dossier', 'livrables'), reponse: ('aujourdhui_courriels', 'courriels')}
        if acte or not _releve_seul():
            ids[acte or 'conclusions-sans-identifiant'] = ('assistant_resultat', 'produire', 'dossier')
        # Aujourd'hui n'affiche que les cinq derniers documents : un fichier de la mission qui y figure (le PDF quand LibreOffice est présent)
        vus = {x for c in releve.get('aujourdhui', {}).get('1920', {}).get('cartes', []) for x in c['livrables']}
        commun = next((e['livrable'] for e in carte.get('elements') or [] if e.get('livrable') in vus), '')
        if commun or not _releve_seul():
            cle = commun or 'mission-absente-d-aujourd-hui'
            ids[cle] = tuple(dict.fromkeys(ids.get(cle, ()) + ('assistant_resultat', 'aujourdhui', 'produire')))
        ecarts, _ = exiger(releve, ids)
        if _releve_seul():
            print('    P119r relevé seul : %d écart(s)' % len(ecarts))
            for x in ecarts:
                print('     -', x)
            return
        verifier(not ecarts, 'R04 : %d écart(s) : %s' % (len(ecarts), ' | '.join(ecarts[:8])))
    finally:
        restaurer_messagerie(banc)
        smtplib.SMTP, smtplib.SMTP_SSL = smtp
        banc.modele.reponse = avant_modele
        taille(s, '1920')


PARCOURS = (('P119r', 'Interface et état fiables (R04) : une action principale par carte, détails repliés, même identifiant de livrable sur Aujourd’hui, '
             'Courriels, Produire, le dossier et le panneau assistant (1920 × 1080, 125 %, 390 px)', p119r_interface),)
