"""5.6.119 (lot V) : parcours P119w du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun service réel).

Volet « Assistant AxiorHub » allégé et mode sombre lisible. Messagerie IMAP SIMULÉE (faux serveur du banc, trois courriels fictifs du jour :
DURAND, MARTIN, KERVILAC) ; la demande « liste les courriels reçus aujourd'hui » est rendue par le connecteur, sans modèle.
1. 1920 × 1080 : Ctrl+Entrée envoie (une seule demande) ; pendant l'envoi le bouton rond porte aria-busy ; tant que la mission attend, la ligne
   des actions secondaires propose « Annuler la mission » ;
2. réponse prête : le texte de la réponse est visible sans clic ; aucun <details> ouvert ; UNE seule ligne d'actions secondaires (Sources,
   Comment la réponse a été préparée, Retrouver dans Missions), sur une ligne ; pas d'« Annuler la mission » ; aucune phrase redondante
   (« Lisez la réponse… », « Résultat attendu : Réponse dans le fil », « réponse disponible ci-dessous ») ; « Sources » ouvre la liste SOUS
   la ligne (aria-expanded) ; la note du fil qui répète la réponse est masquée ;
3. messagerie injoignable : la réponse porte ``reessayer`` (acces5683.liste_answer → travail → carte) : bouton « Réessayer » ; un clic renvoie
   la même instruction, dans le même dossier et la même portée, comme une NOUVELLE demande (nouvelle clé) ;
4. rangée d'envoi : icônes sur UNE ligne à 1920 px et à 390 px, sans défilement horizontal ; aria-label et title sur chaque bouton ;
   en-tête : Historique, Nouvelle discussion (icône et libellé, mise en avant), Ouvrir en grand, de même hauteur ;
5. mode sombre (thème choisi, puis système sombre ; styles Classique et Épuré) : contraste texte/fond de chaque bouton et lien visible
   (fonds transparents remontés et composés, opacité comprise) ≥ 4,5:1 dans le volet (carte prête, volets ouverts) et sur Aujourd'hui,
   Courriels, Dossier, Missions, Paramètres et Agenda.
Captures : P119w-volet-1920-clair.png, P119w-volet-1920-sombre.png, P119w-volet-390.png, P119w-reessayer.png ; relevé des contrastes
``P119w-contrastes.json``. Avec ``AXIORHUB_P119W_RELEVE=1`` : relevé seul (rien n'est exigé sur les contrastes).
Aucune erreur JavaScript ni CSP, aucune requête hors du banc.
"""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sys

import parcours_p109h as H

ROOT = Path(__file__).resolve().parent.parent
QUESTION = 'liste les courriels reçus aujourd’hui'
COURRIELS = (('Durand <durand@example.test>', 'Pièces complémentaires DOS-001 — DURAND'),
             ('Martin <martin@example.test>', 'Proposition de calendrier — MARTIN'),
             ('Kervilac <kervilac@example.test>', 'Facture fictive KERVILAC'))
ECRANS = (('aujourdhui', '/aujourdhui'), ('courriels', '/courriels'), ('dossier', '/dossier?id=DOS-001'), ('missions', '/missions'),
          ('parametres', '/parametres'), ('agenda', '/agenda'))
SEUIL = 4.5
# exploration (AXIORHUB_P119W_LARGE=1) : toutes les rubriques des Paramètres et d'autres écrans
ECRANS_LARGES = tuple(('parametres-' + r, '/parametres?rubrique=' + r) for r in ('apercu', 'demarrage', 'connexions', 'stockage', 'messagerie', 'ia', 'openwebui',
                      'horaires', 'voix', 'recherche', 'routines', 'documents', 'agenda', 'cabinet', 'donnees', 'poste', 'interface', 'apparence')) + (
    ('dossiers', '/dossiers'), ('produire', '/production?docs=tout'), ('a-relire', '/a-relire'), ('livrables', '/livrables'), ('honoraires', '/honoraires'),
    ('fichiers', '/fichiers'), ('historique', '/assistant?vue=historique'), ('taches', '/taches'))

# Contraste texte/fond de chaque bouton ou lien visible sous ``racine`` : couleur du texte (ou de l'icône, currentColor) et fond réel,
# obtenu en remontant les ancêtres et en composant les fonds semi-transparents jusqu'au premier fond opaque ; l'opacité des ancêtres
# rapproche le texte du fond. Rend {n, faibles: [{texte, qui, ratio, couleur, fond}]}.
CONTRASTES = r"""([racine, seuil]) => {
  const R = racine ? document.querySelector(racine) : document.body; if (!R) return {n: 0, faibles: []};
  const lire = c => { const m = (c || '').match(/[\d.]+/g); return m && m.length >= 3 ? [+m[0], +m[1], +m[2], m[3] === undefined ? 1 : +m[3]] : null; };
  const lum = c => { const v = c.slice(0, 3).map(x => { x /= 255; return x <= 0.04045 ? x / 12.92 : Math.pow((x + 0.055) / 1.055, 2.4); });
    return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]; };
  const sur = (h, b, a) => [0, 1, 2].map(i => h[i] * a + b[i] * (1 - a)).concat(1);
  const fermeDetails = n => { for (let x = n.parentElement; x; x = x.parentElement) if (x.tagName === 'DETAILS' && !x.open) {
      const s = n.closest('summary'); if (!(s && s.parentElement === x)) return true; } return false; };
  const visible = n => { if (!n.getClientRects().length) return false; const r = n.getBoundingClientRect(); if (r.width < 2 || r.height < 2) return false;
    const cs = getComputedStyle(n); return cs.visibility !== 'hidden' && !fermeDetails(n) && !n.closest('[hidden], [aria-hidden=true], .ax-technique'); };
  const base = lire(getComputedStyle(document.documentElement).backgroundColor) || [255, 255, 255, 1];
  const fondDe = n => { const pile = []; let op = 1;
    for (let x = n; x; x = x.parentElement) { const cs = getComputedStyle(x); op *= parseFloat(cs.opacity || '1');
      const c = lire(cs.backgroundColor); if (c && c[3] > 0) { pile.push(c); if (c[3] >= 1) break; } }
    let f = base[3] >= 1 ? base : [255, 255, 255, 1];
    for (let i = pile.length - 1; i >= 0; i--) f = sur(pile[i], f, pile[i][3]);
    return [f, op]; };
  const SEL = 'button, a[href], summary, input[type=submit], input[type=button], [role=button], label.ws-ai-file';
  const cibles = (R.matches(SEL) ? [R] : []).concat(Array.from(R.querySelectorAll(SEL)))
    .filter(n => !n.disabled && n.getAttribute('aria-disabled') !== 'true' && visible(n));
  const faibles = [], vus = new Set();
  cibles.forEach(n => {
    const cs = getComputedStyle(n), [fond, op] = fondDe(n);
    let t = lire(cs.color) || [0, 0, 0, 1]; t = sur(t, fond, t[3] * op);
    const a = lum(t), b = lum(fond), ratio = (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
    if (ratio >= seuil) return;
    const texte = ((n.innerText || n.value || '').trim() || n.getAttribute('aria-label') || n.title || '').replace(/\s+/g, ' ').slice(0, 50);
    const qui = n.tagName.toLowerCase() + (n.id ? '#' + n.id : '') + (typeof n.className === 'string' && n.className.trim() ? '.' + n.className.trim().split(/\s+/).slice(0, 3).join('.') : '');
    const cle = qui + '|' + texte; if (vus.has(cle)) return; vus.add(cle);
    faibles.push({texte, qui, ratio: Math.round(ratio * 100) / 100, couleur: cs.color, fond: 'rgb(' + fond.slice(0, 3).map(Math.round).join(', ') + ')'});
  });
  return {n: cibles.length, faibles};
}"""
# Enfants visibles d'une rangée : sur une seule ligne (sommets à moins d'un demi-élément), dans la largeur du volet et de la fenêtre
UNE_LIGNE = r"""(sel) => { const r = document.querySelector(sel); if (!r) return {ok: false, raison: 'absente'};
  const kids = Array.from(r.children).filter(n => n.getClientRects().length && getComputedStyle(n).visibility !== 'hidden' && getComputedStyle(n).position !== 'absolute'
    && getComputedStyle(n).position !== 'fixed');
  const rects = kids.map(n => n.getBoundingClientRect()), d = document.querySelector('#ws-ai-dock').getBoundingClientRect();
  const hauts = rects.map(x => x.top), h = Math.min(...rects.map(x => x.height));
  return {ok: kids.length > 0 && Math.max(...hauts) - Math.min(...hauts) < h / 2 && Math.max(...rects.map(x => x.right)) <= Math.min(d.right, innerWidth) + 1,
          n: kids.length, hauts: hauts.map(Math.round), droite: Math.round(Math.max(...rects.map(x => x.right))), volet: Math.round(d.right),
          noms: kids.map(n => n.id || n.className.toString().split(' ')[0])}; }"""
CARTE = '#ws-ai-current .mission567-card'


def _nav():
    return H._nav()


def verifier(condition, message):
    _nav().verifier(condition, message)


def _releve_seul():
    return os.environ.get('AXIORHUB_P119W_RELEVE') == '1'


# ------------------------------------------------------------------------------------------------ données fictives
def _messagerie(banc):
    """Faux serveur IMAP du banc (``parcours_p106l.preparer_messagerie``) et trois courriels fictifs reçus aujourd'hui (date interne)."""
    sys.path.insert(0, str(ROOT / 'scripts'))
    from parcours_p106l import preparer_messagerie
    serveur = preparer_messagerie(banc, n=4)
    from faux_imap56106 import message   # dossier tests/ ajouté au chemin par preparer_messagerie
    maintenant = datetime.now(timezone.utc)
    serveur.uids119w = [serveur.ajouter('INBOX', message(820 + i, objet=objet, expediteur=de), set(), quand=maintenant - timedelta(minutes=2 + i))
                        for i, (de, objet) in enumerate(COURRIELS)]
    return serveur


def _classer(banc, serveur, uid, matter='DOS-001'):
    """Rattache un courriel du faux serveur au dossier, comme la collecte (clé : compte, boîte, UIDVALIDITY, UID) : la question posée sur le
    dossier relit alors la boîte (5.6.119 : un dossier sans courriel classé répond sans connexion)."""
    from agent.boite5625 import _account
    from agent.common import digest
    cle = digest('|'.join([_account(banc.config['mail']), 'INBOX', serveur.boites['INBOX']['validite'], str(uid)]))
    quand = datetime.now(timezone.utc).isoformat()
    with banc.desk() as d:
        d.db.execute('INSERT OR REPLACE INTO work_items(mail_key,state,matter,subject,sender,received,updated) VALUES(?,?,?,?,?,?,?)',
                     (cle, 'new', matter, 'classé', 'banc', quand, quand))
        d.db.commit()


def _injoignable(*_a, **_k):
    from agent.common import Stop
    raise Stop('imap_serveur_introuvable')


# ------------------------------------------------------------------------------------------------ volet
def _ouvrir(p):
    if p.locator('#ws-ai-dock:not([hidden])').count() == 0:
        p.click('#ws-ai-launcher')
    p.wait_for_selector('#ws-ai-dock:not([hidden]) #ws-ai-send')


def _etat(p, code, delai=20000):
    p.wait_for_function('(e) => { const c = document.querySelector("%s"); return c && c.dataset.etat === e; }' % CARTE, arg=code, timeout=delai)


def _travailler(banc, p):
    n = banc.travailler()
    p.evaluate('document.dispatchEvent(new Event("axiorhub:activity"))')
    return n


def _etat_carte(p):
    """Lecture de la carte prête d'un seul coup (elle peut être redessinée entre deux lectures)."""
    return p.evaluate(r"""(sel) => { const c = document.querySelector(sel); if (!c) return null;
      const vis = n => !!n && n.getClientRects().length > 0 && getComputedStyle(n).visibility !== 'hidden' && !n.closest('details:not([open]) > :not(summary)');
      const rep = c.querySelector('.v119-reponse pre');
      const lignes = c.querySelectorAll('.v119-actions');
      const items = lignes.length ? Array.from(lignes[0].children).filter(vis) : [];
      const tops = items.map(n => Math.round(n.getBoundingClientRect().top));
      return {id: c.dataset.missionId, etat: c.dataset.etat, texte: c.innerText, reponse: rep && vis(rep) ? rep.innerText : '', reponseDansDetails: !!(rep && rep.closest('details')),
              ouverts: c.querySelectorAll('details[open]').length, lignes: lignes.length, actions: items.map(n => (n.innerText || '').trim()),
              uneLigne: tops.length > 0 && Math.max(...tops) - Math.min(...tops) < 8,
              annuler: Array.from(c.querySelectorAll('button, a')).filter(vis).some(n => /Annuler la mission/.test(n.innerText || '')),
              reessayer: Array.from(c.querySelectorAll('button.v119-reessayer')).filter(vis).map(n => n.innerText.trim())}; }""", CARTE)


def _capture_volet(s, chemin):
    s.page.locator('#ws-ai-dock').screenshot(path=str(chemin))


def _theme(p, theme):
    """Thème choisi par la personne (v320.js, préférence locale) ; rechargement : la page entière le reprend."""
    p.evaluate("(t) => { try { if (t) localStorage.setItem('axiorhub-theme-v320', t); else localStorage.removeItem('axiorhub-theme-v320'); } catch (e) {} }", theme)


def _contrastes(p, racine, lieu, releve):
    r = p.evaluate(CONTRASTES, [racine, SEUIL])
    releve.append({'lieu': lieu, 'controles': r['n'], 'faibles': r['faibles']})
    return r


def _survol(p, racine, lieu, releve):
    """Chaque bouton ou lien visible de ``racine``, survolé à la souris : l'état « survol » doit rester lisible (texte sombre sur un fond
    devenu sombre, par exemple)."""
    n = p.evaluate("""(r) => { const R = document.querySelector(r); if (!R) return 0; let i = 0;
        R.querySelectorAll('button, a[href], summary, label.ws-ai-file').forEach(b => { if (!b.disabled && b.getClientRects().length && !b.closest('[hidden], details:not([open]) > :not(summary)'))
          b.dataset.v119i = String(i++); }); return i; }""", racine)
    faibles, controles = [], 0
    for i in range(n):
        loc = p.locator('[data-v119i="%d"]' % i)
        try:
            loc.hover(timeout=1500)
        except Exception:   # noqa: BLE001 — recouvert ou hors de la vue : non survolable, déjà contrôlé au repos
            continue
        p.wait_for_timeout(60)
        r = p.evaluate(CONTRASTES, ['[data-v119i="%d"]' % i, SEUIL])
        controles += r['n']
        faibles += r['faibles']
    p.mouse.move(2, 2)
    p.evaluate("() => document.querySelectorAll('[data-v119i]').forEach(b => { delete b.dataset.v119i; })")
    releve.append({'lieu': lieu, 'controles': controles, 'faibles': faibles})


# ------------------------------------------------------------------------------------------------ parcours
def p119w(banc, s):
    p = s.page
    sortie = Path(banc.sortie)
    releve = []
    serveur = _messagerie(banc)
    from agent import mailbox as mbx
    try:
        _parcours(banc, s, p, sortie, releve, serveur, mbx)
    finally:
        from parcours_p106l import restaurer_messagerie
        restaurer_messagerie(banc)
        (sortie / 'P119w-contrastes.json').write_text(json.dumps(releve, ensure_ascii=False, indent=1), encoding='utf-8')


def _parcours(banc, s, p, sortie, releve, serveur, mbx):
    p.set_viewport_size({'width': 1920, 'height': 1080})
    p.emulate_media(color_scheme='light')
    s.connecter()
    _theme(p, 'light')
    s.aller('/dossiers')
    _ouvrir(p)
    p.wait_for_function('() => document.querySelectorAll("#ws-ai-matter option").length > 1', timeout=15000)
    p.select_option('#ws-ai-matter', '')

    # 4. rangée d'envoi et en-tête (1920 px)
    for sel in ('#ws-ai-send', '#ws-ai-file', '#ws-ai-dock .v106i-joindre', '#ws-ai-talk', '#ws-ai-general', '#ws-ai-forcer'):
        loc = p.locator(sel)
        verifier(loc.count() == 1, '%s absent de la rangée d’envoi' % sel)
        verifier(len((loc.get_attribute('aria-label') or '').strip()) > 6, '%s sans aria-label explicite' % sel)
    for sel in ('#ws-ai-send', '#ws-ai-dock .ws-ai-file', '#ws-ai-dock .v106i-joindre', '#ws-ai-talk', '#ws-ai-general', '#ws-ai-forcer'):
        verifier(len((p.get_attribute(sel, 'title') or '').strip()) > 6, '%s sans title explicite' % sel)
    verifier(p.get_attribute('#ws-ai-send', 'aria-label') == 'Envoyer l’instruction', 'aria-label d’Envoyer inattendu')
    verifier(p.locator('#ws-ai-send svg').count() == 1 and not p.inner_text('#ws-ai-send').strip(), 'Envoyer n’est pas une flèche seule')
    verifier(p.locator('#ws-ai-dock .ws-ai-sendrow svg:not(.v119-ico):not(.w79)').count() <= 1, 'icône inattendue dans la rangée')   # roue crantée
    ligne = p.evaluate(UNE_LIGNE, '#ws-ai-dock .ws-ai-sendrow')
    verifier(ligne['ok'], 'rangée d’envoi sur plusieurs lignes à 1920 px : %s' % ligne)
    tete = p.evaluate("""() => ['#h109-historique', '#h109-nouvelle', '#h109-grand'].map(s => { const n = document.querySelector(s); if (!n) return null;
        const r = n.getBoundingClientRect(); return {h: Math.round(r.height), svg: !!n.querySelector('svg'), texte: n.innerText.trim()}; })""")
    verifier(all(tete) and all(x['svg'] for x in tete) and len({x['h'] for x in tete}) == 1, 'en-tête non homogène : %s' % tete)
    verifier(tete[1]['texte'] == 'Nouvelle discussion', '« Nouvelle discussion » sans libellé : %s' % tete)
    H._visible(p, '#h109-nouvelle', 'en-tête du volet (1920)')
    s.propre('volet ouvert, rangée d’envoi')

    # 1. Ctrl+Entrée envoie une seule demande ; aria-busy pendant l'envoi ; « Annuler la mission » tant que la mission attend
    p.evaluate("""() => { window.__v119busy = []; const b = document.getElementById('ws-ai-send');
        new MutationObserver(() => window.__v119busy.push(b.getAttribute('aria-busy'))).observe(b, {attributes: true, attributeFilter: ['aria-busy']}); }""")
    creations = []
    p.on('request', lambda r: creations.append(r) if r.url.endswith('/api440/m567/mission/create') and r.method == 'POST' else None)
    p.fill('#ws-ai-question', QUESTION)
    p.focus('#ws-ai-question')
    with p.expect_response(lambda r: r.url.endswith('/api440/m567/mission/create')) as rep:
        p.keyboard.press('Control+Enter')
    verifier(rep.value.ok, 'demande refusée : %s' % rep.value.status)
    p.wait_for_timeout(500)
    verifier(len(creations) == 1, 'Ctrl+Entrée a envoyé %d demande(s)' % len(creations))
    busy = p.evaluate('window.__v119busy')
    verifier('true' in busy and busy[-1] == 'false', 'état « en cours » du bouton d’envoi non annoncé : %s' % busy)
    verifier(p.get_attribute('#ws-ai-send', 'aria-label') == 'Envoyer l’instruction' and not p.inner_text('#ws-ai-send').strip(), 'libellé d’Envoyer réécrit après l’envoi')
    p.wait_for_selector(CARTE + '[data-mission-id]')
    attente = _etat_carte(p)
    verifier(attente['etat'] in ('attente', 'en_cours') and attente['annuler'], '« Annuler la mission » absent d’une mission en attente : %s' % attente)

    # 2. réponse prête
    verifier(_travailler(banc, p) >= 1, 'le travail n’a pas été exécuté')
    _etat(p, 'reponse_prete')
    p.wait_for_timeout(400)
    c = _etat_carte(p)
    print('    P119w réponse prête : actions %s' % c['actions'])
    verifier(c['reponse'] and 'DURAND' in c['reponse'] and not c['reponseDansDetails'], 'réponse non visible sans clic : %r' % c['reponse'][:200])
    verifier(c['ouverts'] == 0, '%d <details> ouvert(s) à l’affichage' % c['ouverts'])
    verifier(c['lignes'] == 1 and c['uneLigne'], 'pas une seule ligne d’actions secondaires : %s' % c)
    verifier(c['actions'] == ['Sources', 'Comment la réponse a été préparée', 'Retrouver dans Missions'], 'actions secondaires inattendues : %s' % c['actions'])
    verifier(not c['annuler'], '« Annuler la mission » sur une réponse prête')
    verifier(not c['reessayer'], '« Réessayer » sur une lecture complète')
    for phrase in ('Lisez la réponse', 'Résultat attendu : Réponse dans le fil', 'réponse disponible ci-dessous', 'Lire la réponse et ses sources'):
        verifier(phrase not in c['texte'], 'phrase redondante dans la carte : « %s »' % phrase)
    verifier(p.evaluate("""(id) => Array.from(document.querySelectorAll('#ws-ai-history > .ws-ai-turn')).filter(t => t.dataset.missionId === id)
        .every(t => !t.getClientRects().length)""", c['id']), 'la note du fil répète la réponse sous la carte')
    sources = p.locator(CARTE + ' .v119-actions button', has_text='Sources')
    sources.click()
    ouvert = p.evaluate("""(sel) => { const c = document.querySelector(sel), b = Array.from(c.querySelectorAll('.v119-actions button')).find(x => x.innerText.trim() === 'Sources');
        const d = document.getElementById(b.getAttribute('aria-controls')), l = c.querySelector('.v119-actions');
        return {expanded: b.getAttribute('aria-expanded'), open: d.open, dessous: d.getBoundingClientRect().top >= l.getBoundingClientRect().bottom - 1,
                texte: d.innerText}; }""", CARTE)
    verifier(ouvert['expanded'] == 'true' and ouvert['open'] and ouvert['dessous'] and 'Liste des courriels' in ouvert['texte'],
             '« Sources » ne s’ouvre pas sous la ligne : %s' % ouvert)
    sources.click()
    verifier(p.get_attribute(CARTE + ' .v119-actions button[aria-controls]', 'aria-expanded') == 'false', '« Sources » ne se referme pas')
    _capture_volet(s, sortie / 'P119w-volet-1920-clair.png')
    _contrastes(p, '#ws-ai-dock', 'volet · clair', releve)   # le thème clair aussi : aucun bouton du volet illisible
    s.propre('réponse prête (1920, clair)')

    # 4 bis. 390 px : rangée d'envoi sur une ligne, aucun défilement horizontal
    p.set_viewport_size({'width': 390, 'height': 844})
    p.wait_for_timeout(500)
    ligne = p.evaluate(UNE_LIGNE, '#ws-ai-dock .ws-ai-sendrow')
    verifier(ligne['ok'], 'rangée d’envoi sur plusieurs lignes à 390 px : %s' % ligne)
    verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal à 390 px')
    H._visible(p, '#ws-ai-send', 'volet à 390 px')
    p.evaluate("() => { const c = document.querySelector('%s'); if (c) c.scrollIntoView({block: 'start'}); }" % CARTE)
    _capture_volet(s, sortie / 'P119w-volet-390.png')
    p.set_viewport_size({'width': 1920, 'height': 1080})
    p.wait_for_timeout(300)

    # 3. messagerie injoignable : « Réessayer » renvoie la même demande (même dossier, même portée), nouvelle clé
    _classer(banc, serveur, serveur.uids119w[0])
    mbx.connect = _injoignable
    p.select_option('#ws-ai-matter', 'DOS-001')
    p.fill('#ws-ai-question', QUESTION)
    with p.expect_response(lambda r: r.url.endswith('/api440/m567/mission/create')):
        p.click('#ws-ai-send')
    p.wait_for_timeout(300)
    premier = json.loads(creations[-1].post_data or '{}')
    verifier(premier.get('matter') == 'DOS-001', 'dossier de la demande non transmis : %s' % premier.get('matter'))
    _travailler(banc, p)
    _etat(p, 'reponse_prete')
    p.wait_for_selector(CARTE + ' button.v119-reessayer', timeout=10000)
    c2 = _etat_carte(p)
    verifier(c2['reessayer'] == ['Réessayer'] and 'Réessayer' in c2['reponse'], 'bouton « Réessayer » absent : %s' % c2)
    verifier(not c2['annuler'], '« Annuler la mission » sur une réponse prête (lecture impossible)')
    _capture_volet(s, sortie / 'P119w-reessayer.png')
    serveur_connect = serveur.connexion
    mbx.connect = serveur_connect
    with p.expect_request(lambda r: r.url.endswith('/api440/m567/mission/create') and r.method == 'POST') as req:
        p.click(CARTE + ' button.v119-reessayer')
    corps = json.loads(req.value.post_data or '{}')
    verifier(corps.get('instruction') == QUESTION and corps.get('matter') == 'DOS-001' and corps.get('portee', '') == premier.get('portee', ''),
             '« Réessayer » ne renvoie pas la même demande : %s' % {k: corps.get(k) for k in ('instruction', 'matter', 'portee')})
    verifier(corps.get('request_key') and corps.get('request_key') != premier.get('request_key'), '« Réessayer » réutilise la clé de la demande')
    p.wait_for_function('(id) => { const c = document.querySelector("%s"); return c && c.dataset.missionId && c.dataset.missionId !== id; }' % CARTE, arg=c2['id'])
    _travailler(banc, p)
    _etat(p, 'reponse_prete')
    p.wait_for_timeout(400)
    c3 = _etat_carte(p)
    # dossier DOS-001 : son courriel classé est retrouvé dans la boîte ; la lecture a abouti, plus de « Réessayer »
    verifier(COURRIELS[0][1] in c3['reponse'] and not c3['reessayer'], 'le nouvel essai n’a pas abouti : %s' % c3)
    s.propre('Réessayer')

    # 5. mode sombre : volet (carte prête, volets ouverts) puis écrans principaux ; styles Classique et Épuré ; thème choisi puis système
    for style in ('classique', 'epure'):
        banc.poser_style(style)
        for mode in ('choisi', 'systeme'):
            p.emulate_media(color_scheme='dark' if mode == 'systeme' else 'light')
            _theme(p, 'dark' if mode == 'choisi' else None)
            for nom, chemin in ECRANS + (ECRANS_LARGES if os.environ.get('AXIORHUB_P119W_LARGE') == '1' else ()):
                s.aller(chemin)
                if nom == 'courriels':   # lecteur ouvert : ses boutons (répondre, classer, pièces) sont contrôlés aussi
                    p.wait_for_selector('#bx5625-rows .ax-row[data-uid]', timeout=15000)
                    p.locator('#bx5625-rows .ax-row[data-uid]').first.click()
                    p.wait_for_timeout(800)
                # sections repliées ouvertes (comme les ouvre l'avocat) : leurs boutons sont contrôlés aussi
                p.evaluate("() => document.querySelectorAll('main details, #ws-main details').forEach(d => { d.open = true; })")
                p.wait_for_timeout(600)
                verifier(p.evaluate('document.documentElement.dataset.theme') == 'dark', 'thème sombre non appliqué (%s, %s)' % (style, mode))
                _contrastes(p, '', '%s · %s · %s' % (nom, style, mode), releve)
                if os.environ.get('AXIORHUB_P119W_SURVOL') == '1':   # exploration : chaque bouton de l'écran survolé (long)
                    _survol(p, 'body', '%s survolé · %s · %s' % (nom, style, mode), releve)
            s.aller('/dossiers')
            _ouvrir(p)
            p.wait_for_selector(CARTE + '[data-etat="reponse_prete"]', timeout=15000)
            p.evaluate("""(sel) => document.querySelectorAll(sel + ' .v119-actions button[aria-expanded=false]').forEach(b => b.click())""", CARTE)
            p.wait_for_timeout(200)
            _contrastes(p, '#ws-ai-dock', 'volet · %s · %s' % (style, mode), releve)
            _survol(p, '#ws-ai-dock', 'volet survolé · %s · %s' % (style, mode), releve)
            p.evaluate("() => document.querySelectorAll('#ws-ai-dock details:not(.v119-pli)').forEach(d => { d.open = true; })")
            p.wait_for_timeout(300)
            _contrastes(p, '#ws-ai-dock', 'volet (replis ouverts) · %s · %s' % (style, mode), releve)
            p.evaluate("() => document.querySelectorAll('#ws-ai-dock details:not(.v119-pli)').forEach(d => { d.open = false; })")
            if p.locator('#ws-ai-forcer').count():
                p.click('#ws-ai-forcer')
                p.wait_for_timeout(500)
                _contrastes(p, '#ws-ai-forcages', 'roue crantée (panneau) · %s · %s' % (style, mode), releve)
                p.click('#ws-ai-forcer')
            p.wait_for_function('() => document.querySelectorAll("#ws-ai-matter option").length > 1', timeout=15000)
            p.select_option('#ws-ai-matter', 'DOS-001')   # les images viennent des fichiers d'un dossier
            p.click('#ws-ai-dock .v106i-joindre')
            p.wait_for_selector('dialog.v106i-dialog[open]')
            p.wait_for_timeout(300)
            _contrastes(p, 'dialog.v106i-dialog', 'joindre une image (fenêtre) · %s · %s' % (style, mode), releve)
            p.locator('dialog.v106i-dialog .v106i-actions button').last.click()
            p.click('#ws-ai-general')
            _contrastes(p, '#ws-ai-dock .ws-ai-sendrow', 'rangée (Général actif) · %s · %s' % (style, mode), releve)
            p.click('#ws-ai-general')
            if style == 'epure' and mode == 'choisi':
                p.evaluate("(sel) => document.querySelectorAll(sel + ' .v119-actions button[aria-expanded=true]').forEach(b => b.click())", CARTE)
                p.evaluate("() => { const b = document.querySelector('#ws-ai-dock .ws-ai-body'); if (b) b.scrollTop = 0; }")
                _capture_volet(s, sortie / 'P119w-volet-1920-sombre.png')
            p.keyboard.press('Escape')
    s.propre('mode sombre')
    faibles = ['%s : %s « %s » %s sur %s (%.2f:1)' % (x['lieu'], f['qui'], f['texte'], f['couleur'], f['fond'], f['ratio']) for x in releve for f in x['faibles']]
    print('    P119w contrastes : %d contrôle(s), %d sous %.1f:1' % (sum(x['controles'] for x in releve), len(faibles), SEUIL))
    for f in faibles[:80]:
        print('      ' + f)
    if not _releve_seul():
        verifier(not faibles, '%d bouton(s) ou lien(s) sous %.1f:1 en mode sombre : %s' % (len(faibles), SEUIL, ' | '.join(faibles[:8])))
    p.emulate_media(color_scheme='light')
    _theme(p, None)


PARCOURS = (('P119w', 'Volet de l’assistant allégé (réponse visible, une ligne d’actions, Réessayer, rangée d’envoi en icônes à 390 et 1920 px, '
             'Ctrl+Entrée) et contrastes du mode sombre ≥ 4,5:1 (volet et écrans principaux, Classique et Épuré)', p119w),)
