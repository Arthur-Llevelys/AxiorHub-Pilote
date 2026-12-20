"""5.6.127 (lot NS) : retrait du texte caché avant que l'IA lise une page du navigateur supervisé.

Une page peut contenir du texte que l'avocat ne voit pas mais que l'IA lirait : couleur identique au fond, taille de police nulle,
élément transparent, rogné ou placé hors de l'écran. C'est la voie classique des « instructions cachées ». Avant chaque lecture du plan
de la page (arbre d'accessibilité), ``SCRIPT`` est exécuté dans la page :

- chaque texte invisible ou presque, hors des contrôles (boutons, liens, champs, étiquettes : leur nom sert au verrou des actions
  irréversibles et à l'accessibilité), reçoit ``aria-hidden="true"`` : il sort de l'arbre d'accessibilité, donc de ce que lit l'IA ;
  rien ne change à l'écran (il était déjà invisible) ;
- ce qui est déjà exclu de l'arbre (``display: none``, ``visibility: hidden``) n'est pas compté ; les commentaires HTML et les attributs
  des éléments non interactifs n'y figurent pas non plus ;
- le nombre d'éléments retirés et leur genre (couleur, taille, transparence, rognage, hors écran) sont rendus pour être signalés dans la
  séance (« texte caché retiré ») ; le texte retiré n'est jamais rendu ni journalisé.

Le bouclier existant (``bouclier5659``) continue d'examiner ce qui reste.
"""

GENRES = {'couleur': 'couleur du fond', 'taille': 'taille nulle', 'transparent': 'transparent', 'rogne': 'rogné', 'hors_ecran': 'hors de l’écran'}
MAX_ELEMENTS = 6000

SCRIPT = r"""(() => {
  const MARQUE = 'data-axh-cache';
  const CONTROLES = 'a,button,input,select,textarea,label,summary,option,[role=button],[role=link],[role=menuitem],[role=tab],[role=checkbox],' +
                    '[role=radio],[role=switch],[role=option],[role=textbox],[role=combobox],[contenteditable=""],[contenteditable=true]';
  const rgb = (s) => { const m = /rgba?\(([^)]+)\)/.exec(s || ''); if (!m) return null;
    const p = m[1].split(/[ ,\/]+/).filter(Boolean).map(parseFloat); return {r: p[0], g: p[1], b: p[2], a: p.length > 3 ? p[3] : 1}; };
  const lum = (c) => { const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
    return 0.2126 * f(c.r) + 0.7152 * f(c.g) + 0.0722 * f(c.b); };
  const fond = (el) => { for (let n = el; n && n.nodeType === 1; n = n.parentElement) {
      const c = rgb(getComputedStyle(n).backgroundColor); if (c && c.a > 0.5) return c; } return {r: 255, g: 255, b: 255, a: 1}; };
  const W = Math.max(document.documentElement.scrollWidth, innerWidth), H = Math.max(document.documentElement.scrollHeight, innerHeight);
  const genre = (el) => {
    const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden' || cs.visibility === 'collapse') return '';
    let o = 1; for (let n = el; n && n.nodeType === 1; n = n.parentElement) o *= parseFloat(getComputedStyle(n).opacity || '1');
    if (o < 0.05) return 'transparent';
    if (parseFloat(cs.fontSize) < 3) return 'taille';
    const r = el.getBoundingClientRect();
    if ((r.width < 2 || r.height < 2) && /hidden|clip/.test(cs.overflow + cs.overflowX + cs.overflowY)) return 'taille';
    if (r.right + scrollX < 0 || r.bottom + scrollY < 0 || r.left + scrollX > W + 50 || r.top + scrollY > H + 50) return 'hors_ecran';
    if (/inset\(\s*(50|100)%/.test(cs.clipPath || '') || /rect\(\s*0(px)?[ ,]+0(px)?[ ,]+0(px)?[ ,]+0(px)?\s*\)/.test(cs.clip || '')) return 'rogne';
    const c = rgb(cs.color);
    if (c) {
      if (c.a < 0.1) return 'transparent';
      const l1 = lum(c), l2 = lum(fond(el));
      if ((Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05) < 1.15) return 'couleur';
    }
    return '';
  };
  let nouveaux = 0, vus = 0; const genres = {};
  const marcheur = document.createTreeWalker(document.body || document.documentElement, NodeFilter.SHOW_TEXT);
  const examines = new Set();
  while (marcheur.nextNode() && vus < %(max)d) {
    const t = marcheur.currentNode;
    if (!t.nodeValue || t.nodeValue.trim().length < 2) continue;
    const el = t.parentElement;
    if (!el || examines.has(el)) continue;
    examines.add(el); vus++;
    if (el.closest(CONTROLES) || el.closest('[' + MARQUE + ']') || el.closest('script,style,noscript,template')) continue;
    const g = genre(el);
    if (g) { el.setAttribute('aria-hidden', 'true'); el.setAttribute(MARQUE, g); nouveaux++; genres[g] = (genres[g] || 0) + 1; }
  }
  return {nouveaux: nouveaux, total: document.querySelectorAll('[' + MARQUE + ']').length, genres: genres};
})()""".replace('%(max)d', str(MAX_ELEMENTS))


def phrase(resultat):
    """« Texte caché retiré avant lecture : 3 élément(s) (couleur du fond, hors de l'écran). » ou '' s'il n'y a rien de nouveau."""
    try:
        n = int((resultat or {}).get('nouveaux') or 0)
    except (TypeError, ValueError):
        return ''
    if n <= 0:
        return ''
    genres = (resultat or {}).get('genres') or {}
    detail = ', '.join(GENRES.get(g, g) for g in sorted(genres) if g in GENRES)
    return 'Texte caché retiré avant lecture : %d élément(s)%s.' % (n, (' (%s)' % detail) if detail else '')
