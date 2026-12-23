"""5.6.118 (lot L, L1 à L4) : parcours P118u du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun réseau).

Recettes de bout en bout (U04) faisables sans le lot O, sur les écrans existants :
- pagination annulée : « Afficher la suite » d'« À relire » (35 projets fictifs, pages de 30) puis, avant la réponse (retardée côté serveur
  fictif), un autre filtre : la page demandée est abandonnée (requête interrompue), aucune ligne d'une autre liste n'est ajoutée ;
- dix courriels traités sans quitter le lecteur : dix projets de réponse écartés l'un après l'autre, le suivant s'ouvre seul, la page n'est
  jamais rechargée ; première sélection chronométrée (objectif 200 ms, relevé, pas exigé) ;
- IA en pause (« Mettre l'IA en pause ») : les étapes manuelles restent possibles (Modifier, enregistrement, Écarter) ; fermer et reprendre
  sans perte : texte modifié, page quittée, page rouverte : le texte enregistré est là ;
- réseau coupé après une écriture : l'instruction du volet est reçue par le serveur mais la réponse est perdue (coupure simulée) : « Envoi à
  vérifier », puis « Vérifier / reprendre » : même clé, une seule mission en base ; le « Refuser » de 3 s (décision 4) est montré avant
  l'envoi quand le serveur le demande (réponse simulée), le refus part avec la demande et la reprise le garde ;
- accès révoqué pendant une mission : accord pris en charge puis « Arrêter l'accord » : le prochain effet est refusé (contrôle du serveur) ;
  la carte n'a qu'une paire Pause / Reprendre (pied de la mission) ;
- vue agrandie de l'assistant : le « Refuser » de 3 s s'affiche aussi avant « Continuer cette discussion » et le choix part avec le formulaire.
Tailles (U02) : lecteur ouvert à 390 px (corps visible, barre de décision dans l'écran, un seul défilement), à 1024 × 576 (1280 × 720 à
125 %), volet de l'assistant à 390 px et 1920 × 1080 (saisie, Envoyer et micro dans l'écran, seul le fil défile, texte du fil lisible).
Captures et mesures (``P118u-mesures.json``) dans le dossier de sortie ; aucune erreur JavaScript ni requête hors du banc.
"""
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import time

import parcours_p109h as H
from parcours_delai import facteur as _facteur_delai   # noqa: E402 — 5.6.119 (lot 0, 0.9) : délais × AXIORHUB_FACTEUR_DELAI


def verifier(condition, message):
    H._nav().verifier(condition, message)


def _attendre(condition, quoi, delai=10.0):
    fin = time.monotonic() + delai * _facteur_delai()
    while True:
        valeur = condition()
        if valeur:
            return valeur
        if time.monotonic() > fin:
            raise H._nav().Echec('%s : non obtenu en %.0f s' % (quoi, delai))
        time.sleep(0.2)


def semer_relire(banc, n, prefixe='p118u'):
    """``n`` projets de réponse fictifs à relire dans DOS-001 (comme une réponse préparée : brouillon manuel, rapport, projection).
    Rend les identifiants de relecture, le plus récent d'abord."""
    from agent import relecture56100 as rl
    from agent.common import private_json
    nav = H._nav()
    mid = nav.MATTERS[0][0]
    ids = []
    with banc.desk() as d:
        for i in range(n):
            k = hashlib.sha256(('%s-%d' % (prefixe, i)).encode()).hexdigest()
            cree = (datetime.now(timezone.utc) - timedelta(minutes=10 + i)).isoformat()
            data = {'result': {'body': 'Bonjour Maître,\n\nRéponse fictive n° %d pour le dossier DURAND.\n\nBien à vous.' % (i + 1), 'requires_decision': True,
                               'limits': ['À relire.']}, 'verification': None, 'matter': mid, 'matter_path': '', 'key': k, 'source_hash': 'h',
                    'created_at': cree, 'recipients': ['durand@example.test'], 'sources': [{'id': 'incoming', 'title': 'Courriel reçu'}]}
            private_json(Path(d.c['state_dir']) / 'reports' / (k + '.json'),
                         {'subject': 'Demande fictive MARTIN n° %02d' % (i + 1), 'sender': 'durand@example.test', 'matter': mid, 'received_at': cree})
            d.db.execute('INSERT OR REPLACE INTO manual_drafts VALUES(?,?,?)', (k, json.dumps(data), cree))
            d.db.commit()
            ids.append(rl.projeter_cle(d, k))
    return ids


def _ouvrir_lecteur(s, p, ident):
    s.aller('/a-relire?item=' + ident)
    p.wait_for_function("() => { const t = document.querySelector('[data-ax100-texte]'); return t && t.value && t.value.length > 20; }", timeout=15000)


def _sujet(p):
    return p.locator('[data-ax100-sujet]').first.inner_text().strip()


DANS_ECRAN = """(sel) => { const n = document.querySelector(sel); if (!n) return null; const r = n.getBoundingClientRect();
  return {haut: Math.round(r.top), bas: Math.round(r.bottom), h: Math.round(r.height), vh: innerHeight, visible: r.top >= -1 && r.bottom <= innerHeight + 1 && r.height > 0}; }"""
LECTEUR = """() => { const t = document.querySelector('[data-ax100-texte]'), a = document.querySelector('[data-ax100-actions] [data-ax115-principales]');
  const rt = t.getBoundingClientRect(), ra = a.getBoundingClientRect();
  const defilants = [...document.querySelectorAll('[data-ax100-lecteur] *')].filter(x => { const st = getComputedStyle(x);
    return /(auto|scroll)/.test(st.overflowY) && x.scrollHeight > x.clientHeight + 2 && x.tagName !== 'TEXTAREA'; }).map(x => x.className.slice(0, 40));
  return {texte_h: Math.round(rt.height), texte_haut: Math.round(rt.top), actions_haut: Math.round(ra.top), actions_bas: Math.round(ra.bottom), vh: innerHeight,
          largeur: document.documentElement.scrollWidth <= innerWidth + 1, defilants}; }"""
VOLET = """() => { const d = document.querySelector('#ws-ai-dock'), b = d.querySelector('.ws-ai-body'), f = d.querySelector('.ws-ai-composeur');
  const q = d.querySelector('#ws-ai-question'), s = d.querySelector('#ws-ai-send');
  const r = x => x.getBoundingClientRect();
  const defilants = [...d.querySelectorAll('*')].filter(x => { const st = getComputedStyle(x); return /(auto|scroll)/.test(st.overflowY) && x.scrollHeight > x.clientHeight + 2; })
    .map(x => String(x.className).slice(0, 40));
  const tour = d.querySelector('.ws-ai-turn-me'), couleur = tour ? getComputedStyle(tour).color : '';
  return {vh: innerHeight, composeur_h: Math.round(r(f).height), corps_h: Math.round(r(b).height), question_bas: Math.round(r(q).bottom), envoyer_bas: Math.round(r(s).bottom),
          envoyer_haut: Math.round(r(s).top), defilants, couleur_fil: couleur}; }"""
REMPLIR_FIL = """() => { const h = document.querySelector('#ws-ai-history'); for (let i = 0; i < 20; i++) { const a = document.createElement('article'); a.className = 'ws-ai-turn';
  const p = document.createElement('p'); p.className = 'ws-ai-turn-me'; p.textContent = '✎ Demande fictive DURAND ' + i;
  const pre = document.createElement('pre'); pre.textContent = 'Réponse fictive ' + i + '\\nligne 2\\nligne 3'; a.append(p, pre); h.append(a); } }"""


def _luminance(rgb):
    import re
    v = [int(x) / 255 for x in re.findall(r'\d+', rgb)[:3]]
    v = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in v]
    return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]


def _ecran(s, chemin):
    """Capture de la fenêtre seule (ce que voit la personne : une barre collée reste en bas), bloc du compte masqué."""
    s.page.screenshot(path=str(chemin), full_page=False, mask=[s.page.locator(x) for x in ('.cx48-user', '.ws-user', '#cx48-ident', '#cx48-pass')])


# ------------------------------------------------------------------------------------------------ 1. pagination annulée
def _pagination_annulee(banc, s, p, sortie, mesures):
    from agent import relecture56100
    origine = relecture56100.liste

    def lente(desk, acteur, args, *a, **k):   # serveur fictif lent pour la page suivante seulement (fil du serveur, pas du navigateur)
        if args.get('curseur'):
            time.sleep(2.0)
        return origine(desk, acteur, args, *a, **k)
    relecture56100.liste = lente
    try:
        s.aller('/a-relire')
        p.wait_for_selector('a[data-review-id]', timeout=15000)
        avant = p.locator('a[data-review-id]').count()
        verifier(avant == 30 and p.locator('[data-ax100-suite]').is_visible(), 'première page inattendue : %d ligne(s), suite visible : %s'
                 % (avant, p.locator('[data-ax100-suite]').is_visible()))
        abandons = []
        p.on('requestfailed', lambda r: abandons.append(r.url) if 'curseur=' in r.url else None)
        p.locator('[data-ax100-suite]').click()
        p.wait_for_timeout(300)
        autre = p.locator('a[data-ax100-filtre]').filter(has_text='Documents').first
        autre.click()
        p.wait_for_timeout(2600)                  # la page lente aurait eu le temps d'arriver
        H._nav().attendre_calme(p)
        verifier(abandons, 'la page suivante n’a pas été abandonnée au changement de filtre')
        lignes = p.locator('a[data-review-id]').count()
        verifier(lignes == 0, 'des lignes d’une autre liste ont été ajoutées après l’abandon : %d' % lignes)
        mesures['pagination_annulee'] = {'premiere_page': avant, 'requetes_abandonnees': len(abandons), 'lignes_apres_filtre': lignes}
        p.locator('a[data-ax100-filtre]').filter(has_text='Tout').first.click()     # filtre rendu (il est retenu pour la suite)
        p.wait_for_selector('a[data-review-id]', timeout=15000)
    finally:
        relecture56100.liste = origine
    s.propre('Pagination annulée par un changement de filtre')


# ------------------------------------------------------------------------------------------------ 2. dix courriels sans quitter le lecteur
def _dix_courriels(banc, s, p, sortie, mesures, ids):
    s.aller('/a-relire')
    p.wait_for_selector('a[data-review-id]', timeout=15000)
    zone = p.locator('.ax100-liste')
    zone.evaluate('z => { z.scrollTop = 240; }')
    # première sélection (clic → sujet et texte affichés), mesurée dans la page
    premier = p.locator('a[data-review-id]').nth(6)
    attendu = premier.locator('strong').first.inner_text().strip()
    p.evaluate("""() => { window.__t0 = 0; document.addEventListener('pointerdown', e => { if (e.target.closest('a[data-review-id]')) window.__t0 = performance.now(); }, true); }""")
    premier.click()
    sel = p.wait_for_function("""(t) => { const s = document.querySelector('[data-ax100-sujet]'), x = document.querySelector('[data-ax100-texte]');
        return s && s.textContent.trim() === t && x && x.value.length > 20 ? performance.now() - window.__t0 : 0; }""", arg=attendu, timeout=10000, polling=10).json_value()
    mesures['premiere_selection_ms'] = round(sel, 1)   # « Retour à la liste » se mesure à 390 px (un panneau à la fois) : scripts/mesure_reactivite56118.py
    print('    P118u : première sélection %.0f ms (objectif 200 ms)' % sel)
    # dix projets écartés, l'un après l'autre, dans le même lecteur
    _ouvrir_lecteur(s, p, ids[0])
    p.evaluate('window.__p118u = 1')
    navigations = p.evaluate("performance.getEntriesByType('navigation').length")
    vus = []
    for i in range(10):
        sujet = _sujet(p)
        verifier(sujet not in vus, 'le même projet revient : %r' % sujet)
        vus.append(sujet)
        p.locator('[data-ax100-actions] [data-action="ecarter"]').first.click()
        if i < 9:
            p.wait_for_function("""(t) => { const s = document.querySelector('[data-ax100-sujet]'), x = document.querySelector('[data-ax100-texte]');
                return s && s.textContent.trim() !== t && x && x.value.length > 20; }""", arg=sujet, timeout=10000)
        else:
            p.wait_for_timeout(800)
    verifier(p.evaluate('window.__p118u') == 1 and p.evaluate("performance.getEntriesByType('navigation').length") == navigations, 'la page a été rechargée')
    verifier('/a-relire' in p.url, 'le lecteur a été quitté : %s' % p.url)
    with banc.desk() as d:
        ecartes = d.db.execute("SELECT COUNT(*) FROM file56100_items WHERE etat='ecarte'").fetchone()[0]
    verifier(ecartes >= 10, '%d projet(s) écarté(s) en base (10 attendus)' % ecartes)
    mesures['dix_courriels'] = {'traites': len(vus), 'rechargements': 0}
    s.capture(sortie / 'P118u-dix-courriels-1920.png')
    s.propre('Dix courriels traités sans quitter le lecteur')


# ------------------------------------------------------------------------------------------------ 3. IA en pause, fermer et reprendre
def _pause_et_reprise(banc, s, p, sortie, mesures, ident, suivant):
    s.aller('/aujourdhui')
    bouton = p.locator('#a92-pause')
    if bouton.get_attribute('data-paused') != '1':
        with p.expect_response(lambda r: 'automatismes/pause' in r.url):
            bouton.click()
    with banc.desk() as d:
        verifier(bool(d.settings('missions567:pause', False)), 'IA non mise en pause')
    try:
        _ouvrir_lecteur(s, p, ident)
        p.locator('[data-ax100-actions] [data-ax115-mode="modifier"]').first.click()
        zone = p.locator('[data-ax100-texte]')
        verifier(not zone.evaluate('z => z.readOnly'), 'texte non modifiable IA en pause')
        zone.press('End')
        zone.type(' Ajout manuel fictif DURAND.')
        p.wait_for_function("() => /Enregistré à/.test(document.querySelector('[data-ax100-lecteur]').textContent)", timeout=15000)
        s.aller('/aujourdhui')                   # fermer
        _ouvrir_lecteur(s, p, ident)             # reprendre
        verifier('Ajout manuel fictif DURAND.' in p.locator('[data-ax100-texte]').input_value(), 'texte perdu après fermeture')
        # fermeture IMMÉDIATE après la frappe (avant l'enregistrement automatique) : l'avertissement du navigateur est accepté ; la
        # sauvegarde sûre envoie le texte à la fermeture (même commande) : rien n'est perdu
        p.locator('[data-ax100-actions] [data-ax115-mode="modifier"]').first.click()
        zone.press('End')
        zone.type(' Second ajout fictif MARTIN.')
        accepter = lambda dialogue: dialogue.accept()   # noqa: E731
        p.on('dialog', accepter)
        try:
            s.aller('/aujourdhui')
        finally:
            p.remove_listener('dialog', accepter)
        # l'envoi de fermeture (keepalive) arrive au serveur pendant le chargement de la page suivante : attendu avant la réouverture
        _attendre(lambda: p.evaluate("""(id) => fetch((document.querySelector('meta[name=axiorhub-prefix]') || {}).content + '/api440/m56100/relecture/' + encodeURIComponent(id),
            {credentials: 'same-origin', headers: {Accept: 'application/json'}}).then(r => r.json()).then(d => (d.corps || '').includes('Second ajout fictif MARTIN.')).catch(() => false)""", ident),
                  'texte de la fermeture reçu par le serveur', 90)   # GitHub : une requête y prend parfois plus de 15 s (essai 82ef560) ; un texte perdu échoue toujours
        _ouvrir_lecteur(s, p, ident)
        texte = p.locator('[data-ax100-texte]').input_value()
        verifier('Ajout manuel fictif DURAND.' in texte and 'Second ajout fictif MARTIN.' in texte, 'texte perdu après une fermeture immédiate : %r' % texte[-120:])
        s.capture(sortie / 'P118u-reprise-sans-perte-1920.png')
        # étape manuelle IA en pause : écarter le projet suivant
        _ouvrir_lecteur(s, p, suivant)
        sujet = _sujet(p)
        p.locator('[data-ax100-actions] [data-action="ecarter"]').first.click()
        p.wait_for_function("(t) => { const s = document.querySelector('[data-ax100-sujet]'); return !s || s.textContent.trim() !== t || /écart/i.test(document.querySelector('[data-ax100-lecteur]').textContent); }",
                            arg=sujet, timeout=10000)
        mesures['ia_en_pause'] = {'modifier_enregistrer': True, 'reprise_sans_perte': True, 'ecarter': True}
        s.propre('IA en pause : étapes manuelles, fermer et reprendre sans perte')
    finally:
        s.aller('/aujourdhui')
        b = p.locator('#a92-pause')
        if b.get_attribute('data-paused') == '1':
            with p.expect_response(lambda r: 'automatismes/pause' in r.url):
                b.click()


# ------------------------------------------------------------------------------------------------ 4. réseau coupé après une écriture (volet)
def _reseau_coupe(banc, s, p, sortie, mesures):
    instruction = 'Résume le dossier DURAND (fictif, P118u)'
    s.aller('/aujourdhui')
    p.click('#ws-ai-launcher')
    p.wait_for_selector('#ws-ai-dock:not([hidden])')
    corps, rappels = [], {'conversation': 0}

    def notification(route):       # le serveur demande le « Refuser » de 3 s (moteur Unsloth simulé côté navigateur seulement)
        rappels['conversation'] += 1
        route.fulfill(status=200, content_type='application/json',
                      body=json.dumps({'notifier': True, 'choix': '', 'texte': 'Unsloth peut chercher sur le web pour cette demande (essai P118u).', 'motif': ''}))

    def coupure(route):            # la demande arrive au serveur, la réponse est perdue
        corps.append(json.loads(route.request.post_data or '{}'))
        route.fetch()
        route.abort('connectionreset')
    p.route('**/api440/m56118/moteur/conversation*', notification)
    p.route('**/api440/m567/mission/create', coupure)
    try:
        p.fill('#ws-ai-question', instruction)
        p.click('#ws-ai-send')
        p.wait_for_selector('[data-m118-refuser]', timeout=5000)
        verifier(p.evaluate("document.querySelector('#ws-ai-send').disabled"), 'Envoyer actif pendant le « Refuser »')
        verifier(not corps, 'la demande est partie avant la fin du « Refuser »')
        s.capture(sortie / 'P118u-refuser-volet-1920.png')
        p.locator('[data-m118-refuser] button').click()
        p.wait_for_selector('[data-ai-reprendre]', timeout=15000)
        verifier(len(corps) == 1 and corps[0].get('context', {}).get('outils118') == 'refuse', 'choix du « Refuser » absent de la demande : %r' % corps[:1])
        verifier(p.locator('#ws-ai-question').input_value() == instruction, 'texte perdu après la coupure')
        s.capture(sortie / 'P118u-reseau-coupe-1920.png')
    finally:
        p.unroute('**/api440/m567/mission/create')
    with p.expect_response(lambda r: '/m567/mission/create' in r.url) as rep:
        p.click('[data-ai-reprendre]')
    verifier(rep.value.ok, 'reprise refusée (HTTP %d)' % rep.value.status)
    reprise = json.loads(rep.value.request.post_data or '{}')
    verifier(reprise.get('request_key') == corps[0].get('request_key') and reprise.get('context', {}).get('outils118') == 'refuse',
             'la reprise n’a pas gardé la même clé et le même choix')
    p.wait_for_selector('#ws-ai-current .mission567-card[data-mission-id]', timeout=10000)
    with banc.desk() as d:
        n = d.db.execute('SELECT COUNT(*) FROM missions_v567 WHERE instruction=?', (instruction,)).fetchone()[0]
    verifier(n == 1, '%d mission(s) en base pour une seule demande (1 attendue)' % n)
    verifier(rappels['conversation'] == 1, '« Refuser » demandé %d fois (une fois attendue : la reprise garde le choix)' % rappels['conversation'])
    p.unroute('**/api440/m56118/moteur/conversation*')
    mesures['reseau_coupe'] = {'missions_en_base': n, 'meme_cle': True, 'refuser_vu_avant_envoi': True}
    s.erreurs[:] = [x for x in s.erreurs if 'ERR_CONNECTION_RESET' not in x]   # la coupure voulue par le parcours (seule tolérée)
    p.keyboard.press('Escape')
    s.propre('Réseau coupé après une écriture : reprise sans doublon')


# ------------------------------------------------------------------------------------------------ 5. accès révoqué pendant une mission
def _acces_revoque(banc, s, p, sortie, mesures):
    import parcours_p118i as I
    from agent import accord56118
    dossier = H._nav().MATTERS[0][0]
    mission = I._preparer(banc, dossier)
    s.aller('/missions#mission-' + mission)
    p.wait_for_selector('#mission115-detail .n56118-accord', timeout=15000)
    with p.expect_response(lambda r: '/m56118/accord/prendre' in r.url):
        p.locator('#mission115-detail [data-accord56118="prendre"]').click()
    p.wait_for_selector('#mission115-detail [data-paire118][data-accord-id]', timeout=10000)
    carte = p.locator('#mission115-detail')
    verifier(carte.locator('[data-paire118]').count() == 1, 'paire Pause / Reprendre non unique sur la carte')
    a = I._accord(banc, mission)
    with banc.desk() as d:
        ident = d.db.execute("SELECT id FROM poste56109_autorisations WHERE mission=? AND nature='mission56118' ORDER BY cree_le DESC", (mission,)).fetchone()[0]
    with p.expect_response(lambda r: '/m56118/accord/arreter' in r.url):
        p.locator('#mission115-detail [data-accord56118="arreter"]').click()
    p.wait_for_function("() => /Accord arrêté/.test(document.querySelector('#mission115-detail').textContent)", timeout=10000)
    with banc.desk() as d:
        try:
            accord56118.controler(d.db, ident, 'modele_externe')
            refuse = ''
        except Exception as ex:   # noqa: BLE001 — le refus attendu
            refuse = str(ex)
    verifier('accord_revoque' in refuse, 'effet suivant non refusé après la révocation : %r' % refuse)
    verifier(I._accord(banc, mission)['etat'] == 'revoquee' and a['etat'] == 'active', 'accord non révoqué en base')
    p.wait_for_function("() => !document.querySelector('#mission115-detail [data-paire118][data-accord-id]')", timeout=10000)
    I._defiler(carte.locator('.mission115-pied'))
    s.capture(sortie / 'P118u-acces-revoque-1920.png')
    mesures['acces_revoque'] = {'refus': refuse.split(':')[0]}
    s.propre('Accès révoqué pendant une mission : prochain effet refusé')


# ------------------------------------------------------------------------------------------------ 6. vue agrandie : « Refuser » avant « Continuer »
def _vue_agrandie(banc, s, p, sortie, mesures):
    fil = H.semer_fil(banc, getattr(banc, 'compte_actif', None) or 'cabinet')
    p.route('**/api440/m56118/moteur/conversation*', lambda route: route.fulfill(status=200, content_type='application/json',
            body=json.dumps({'notifier': True, 'choix': '', 'texte': 'Unsloth peut chercher sur le web pour cette demande (essai P118u).', 'motif': ''})))
    envoye = []
    p.route('**/action', lambda route: (envoye.append(route.request.post_data or ''), route.fulfill(status=200, content_type='text/html', body='<p>ok</p>')))
    try:
        s.aller('/assistant?vue=historique&thread=' + fil)
        zone = p.locator('#h109-question')
        if not zone.count():
            mesures['vue_agrandie'] = {'non_verifie': 'discussion fictive non continuable sur ce banc'}
            return
        zone.fill('Précise la clause fictive DURAND.')
        zone.evaluate('z => z.form.querySelector("button:not([type=button])").click()')   # « Continuer cette discussion »
        p.wait_for_selector('[data-m118-refuser]', timeout=5000)
        verifier(not envoye, 'formulaire envoyé avant la fin du « Refuser »')
        p.locator('[data-m118-refuser] button').click()
        _attendre(lambda: envoye, 'formulaire envoyé après le « Refuser »', 8)
        verifier('outils118=refuse' in envoye[0], 'choix absent du formulaire : %r' % envoye[0][:200])
        mesures['vue_agrandie'] = {'refuser_avant_envoi': True}
    finally:
        p.unroute('**/action')
        p.unroute('**/api440/m56118/moteur/conversation*')
    s.propre('Vue agrandie : « Refuser » avant « Continuer cette discussion »')


# ------------------------------------------------------------------------------------------------ 7. tailles (U02)
def _tailles(banc, s, p, sortie, mesures, ident):
    for (w, h, nom) in ((390, 844, '390'), (1024, 576, '1280x720-125')):
        p.set_viewport_size({'width': w, 'height': h})
        _ouvrir_lecteur(s, p, ident)
        m = p.evaluate(LECTEUR)
        mesures['lecteur_' + nom] = m
        print('    P118u lecteur %s :' % nom, m)
        verifier(m['largeur'], 'défilement horizontal du lecteur (%s)' % nom)
        verifier(m['texte_h'] >= 150, 'texte du projet écrasé (%s) : %r' % (nom, m))
        verifier(0 <= m['actions_haut'] and m['actions_bas'] <= m['vh'] + 1, 'barre de décision hors de l’écran (%s) : %r' % (nom, m))
        verifier(not m['defilants'], 'défilement imbriqué dans le lecteur (%s) : %r' % (nom, m['defilants']))
        s.capture(sortie / ('P118u-lecteur-%s.png' % nom))
        _ecran(s, sortie / ('P118u-lecteur-%s-ecran.png' % nom))
    s.propre('Lecteur à 390 px et à 1024 × 576')
    for (w, h, nom) in ((1920, 1080, '1920'), (390, 844, '390'), (1024, 576, '1280x720-125')):
        p.set_viewport_size({'width': w, 'height': h})
        s.aller('/aujourdhui')
        p.click('#ws-ai-launcher')
        p.wait_for_selector('#ws-ai-dock:not([hidden])')
        p.evaluate(REMPLIR_FIL)
        p.wait_for_timeout(200)
        m = p.evaluate(VOLET)
        mesures['volet_' + nom] = m
        print('    P118u volet %s :' % nom, m)
        verifier(m['defilants'] and all('ws-ai-body' in x for x in m['defilants']), 'autre zone que le fil qui défile (%s) : %r' % (nom, m['defilants']))
        verifier(m['envoyer_bas'] <= m['vh'] + 1 and m['question_bas'] <= m['vh'] + 1, 'saisie ou Envoyer hors de l’écran (%s) : %r' % (nom, m))
        verifier(m['corps_h'] >= min(240, 0.3 * m['vh']), 'fil trop petit (%s) : %r' % (nom, m))
        verifier(_luminance(m['couleur_fil']) < 0.3, 'texte du fil illisible (%s) : %s' % (nom, m['couleur_fil']))
        _ecran(s, sortie / ('P118u-volet-%s.png' % nom))
        p.keyboard.press('Escape')
    s.propre('Volet de l’assistant : saisie fixe, seul le fil défile')
    p.set_viewport_size({'width': 1024, 'height': 576})
    s.aller('/aujourdhui')
    p.wait_for_timeout(800)
    commandes = {sel: p.evaluate(H.VISIBLE, sel) for sel in ('#a92-pause', '.a89-mission')}
    mesures['aujourdhui_1280x720-125'] = {'commandes': commandes, 'defilement_page': p.evaluate('document.scrollingElement.scrollHeight - innerHeight')}
    s.capture(sortie / 'P118u-aujourdhui-1280x720-125.png')
    s.propre('Aujourd’hui à 1024 × 576')
    p.set_viewport_size({'width': 1920, 'height': 1080})


def p118u_bout_en_bout(banc, s):
    p = s.page
    sortie = Path(banc.sortie)
    mesures = {}
    ids = semer_relire(banc, 35)
    s.connecter()
    p.route('**/api440/m5680/passages', lambda route: route.fulfill(status=200, content_type='application/json', body='{"passages": []}'))
    p.set_viewport_size({'width': 1920, 'height': 1080})
    _pagination_annulee(banc, s, p, sortie, mesures)
    _dix_courriels(banc, s, p, sortie, mesures, ids)
    _pause_et_reprise(banc, s, p, sortie, mesures, ids[20], ids[21])
    _reseau_coupe(banc, s, p, sortie, mesures)
    _acces_revoque(banc, s, p, sortie, mesures)
    _vue_agrandie(banc, s, p, sortie, mesures)
    _tailles(banc, s, p, sortie, mesures, ids[22])
    (sortie / 'P118u-mesures.json').write_text(json.dumps(mesures, ensure_ascii=False, indent=1), encoding='utf-8')


PARCOURS = (('P118u', 'Bout en bout : pagination annulée, dix courriels sans quitter le lecteur, IA en pause et reprise sans perte, réseau coupé après '
                      'une écriture (« Refuser » de 3 s), accès révoqué pendant une mission, tailles 1920 / 1024 × 576 / 390 px', p118u_bout_en_bout),)
