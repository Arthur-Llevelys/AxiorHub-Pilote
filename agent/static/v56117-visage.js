/* AxiorHub 5.6.117 (lot E) : visage animé des avatars en image (portraits livrés de static/avatars117/).
   Chargé à la demande par v5696-avatar.js, seulement pour le portrait de la conversation vocale et l'aperçu de Paramètres › Voix (jamais
   pour les vignettes), et jamais si le système demande moins d'animations. Aucune bibliothèque externe ; seules requêtes : les repères
   (static/avatars117/reperes.json) et, s'il y en a, les variantes déposées par l'administrateur pour ce portrait (même serveur).

   A. Déformation en direct (aucune nouvelle image) : un maillage triangulaire couvre le bas du visage et les sourcils (repères relevés pour
      chaque portrait). Selon le niveau de la voix, la mâchoire descend, les lèvres s'écartent (l'ouverture prend la forme d'une ellipse
      entre les coins) et l'intérieur de la bouche est peint d'après la couleur des lèvres ; les coins se relèvent pour sourire ; les
      sourcils se lèvent ; le clignement est une paupière peinte avec la couleur de peau prélevée au-dessus de l'œil (130 ms). Déplacements
      de quelques pixels, champ continu (aucune déchirure). Rendu WebGL (un seul appel de dessin) ; sinon canvas 2D (triangles découpés).
      Robots : les arcs des yeux et la bouche de l'écran sont redessinés (clignement, sourire, bouche qui s'ouvre).
   B. Variantes déposées (bouche entrouverte, « a », « o », yeux fermés, attentif, pensif), déjà recalées sur le portrait par le serveur :
      seules les zones de la bouche et des yeux sont superposées, à travers des masques adoucis ; elles remplacent la déformation pour ce
      qu'elles couvrent.
   Expressions selon l'état de la conversation : repos (sourire neutre, clignements), écoute (sourcils un peu levés), réflexion (pensif :
   sourcils dissymétriques), parole (bouche animée, léger sourire). La boucle d'animation s'arrête quand le portrait n'est plus affiché,
   quand l'onglet est caché ou si le système demande moins d'animations ; elle mesure son propre coût (mesure()).
   window.axiorhubVisage117.animer(cadre, img, cle, options) → Promise<{niveau, etat, cligner, vivant, arreter, mesure, rendu}>. */
(() => {
  'use strict';
  if (window.axiorhubVisage117) return;
  const SRC = (() => { try { return document.currentScript ? document.currentScript.src : ''; } catch (e) { return ''; } })();
  const reduit = window.matchMedia ? window.matchMedia('(prefers-reduced-motion: reduce)') : null;
  const adresse = nom => { try { const u = new URL(SRC || '', location.href); u.pathname = u.pathname.replace(/[^/]*$/, 'avatars117/' + nom); u.search = ''; return u.href; }
    catch (e) { return (document.querySelector('meta[name="axiorhub-prefix"]')?.content || '') + '/static/avatars117/' + nom; } };
  const prefixe = () => document.querySelector('meta[name="axiorhub-prefix"]')?.content || '';
  let promesseReperes = null;
  const lireReperes = () => promesseReperes || (promesseReperes = fetch(adresse('reperes.json'), {credentials: 'same-origin'})
    .then(r => (r.ok ? r.json() : Promise.reject(new Error('reperes')))).then(d => d.reperes || {}).catch(e => { promesseReperes = null; throw e; }));
  const actifs = new Set();
  const VARIANTES = ['bouche_entrouverte', 'bouche_ouverte', 'bouche_o', 'yeux_fermes', 'attentif', 'pensif'];

  // ------------------------------------------------------------------------------------------------ outils
  const borne = (x, a, b) => Math.min(b, Math.max(a, x));
  const lisse = (a, b, x) => { const t = borne((x - a) / (b - a), 0, 1); return t * t * (3 - 2 * t); };
  const melange = (c1, c2, t) => c1.map((v, i) => Math.round(v + (c2[i] - v) * t));
  function echantillonneur(img) {
    const c = document.createElement('canvas'); c.width = c.height = 128;
    const x = c.getContext('2d', {willReadFrequently: true}); x.drawImage(img, 0, 0, 128, 128);
    const d = x.getImageData(0, 0, 128, 128).data;
    return (u, v, r) => {
      const cx = Math.round(u * 127), cy = Math.round(v * 127), k = r || 1; let s = [0, 0, 0], n = 0;
      for (let j = -k; j <= k; j++) for (let i = -k; i <= k; i++) {
        const px = borne(cx + i, 0, 127), py = borne(cy + j, 0, 127), o = (py * 128 + px) * 4;
        s[0] += d[o]; s[1] += d[o + 1]; s[2] += d[o + 2]; n++;
      }
      return s.map(v2 => Math.round(v2 / n));
    };
  }
  const luminance = c => 0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2];
  /* Point le plus sombre d'une petite fenêtre, à pleine résolution (traits fins du dessin, invisibles à 128 px). */
  function plusSombre(img, u, v, du, dv) {
    const W = img.naturalWidth || 512, c = document.createElement('canvas'), x0 = Math.max(0, Math.round((u - du) * W)), y0 = Math.max(0, Math.round((v - dv) * W));
    const w = Math.max(1, Math.round(2 * du * W)), h = Math.max(1, Math.round(2 * dv * W));
    c.width = w; c.height = h;
    const x = c.getContext('2d', {willReadFrequently: true}); x.drawImage(img, x0, y0, w, h, 0, 0, w, h);
    const d = x.getImageData(0, 0, w, h).data; let best = [255, 255, 255];
    for (let k = 0; k < w * h; k++) { const q = [d[k * 4], d[k * 4 + 1], d[k * 4 + 2]]; if (luminance(q) < luminance(best)) best = q; }
    return best;
  }

  // ------------------------------------------------------------------------------------------------ géométrie des visages
  function geometrie(R) {
    const b = R.bouche, L = b.g, D = b.d;
    const C = {x: (L[0] + D[0]) / 2, y: (L[1] + D[1]) / 2}, Wh = (D[0] - L[0]) / 2;
    const jg = R.machoire.g, jd = R.machoire.d, Jx = Math.max(Wh * 1.45, (jd[0] - jg[0]) / 2);
    const S = R.sourcils;
    const fx0 = Math.max(0.02, Math.min(jg[0], S[0][0]) - 0.06), fx1 = Math.min(0.98, Math.max(jd[0], S[1][2]) + 0.06);
    const fy0 = Math.max(0.02, Math.min(S[0][1], S[1][1]) - 0.06), fy1 = Math.min(0.98, R.menton[1] + 0.09);
    const eps = 0.0015;
    const xs = new Set([0, 1]), ys = new Set([0, 1]);
    for (let x = fx0; x <= fx1 + 1e-9; x += 0.025) xs.add(+x.toFixed(4));
    xs.add(+fx1.toFixed(4));
    for (let x = L[0] - 0.02; x <= D[0] + 0.02 + 1e-9; x += 0.0125) xs.add(+x.toFixed(4));
    for (let y = fy0; y <= fy1 + 1e-9; y += 0.02) if (Math.abs(y - b.ligne) > 0.006) ys.add(+y.toFixed(4));
    ys.add(+fy1.toFixed(4)); ys.add(+(b.ligne - eps).toFixed(4)); ys.add(+(b.ligne + eps).toFixed(4));
    const tri = s => [...s].sort((p, q) => p - q);
    const anime = R.style === 'animation';
    // bouche v2 (retour de l'avocat) : portraits réalistes, lèvres qui s'entrouvrent de quelques pixels (jamais un trou) ; animation : léger
    // mouvement du menton seulement, la bouche est dessinée au trait par-dessus (calque « dessin »)
    return {style: R.style || 'portrait', Wo: Wh * (anime ? 0.5 : 0.8), Dmax: anime ? 0.004 : (R.ouvertureMax || 0.0095), Hf: anime ? 0.1 : 0.15, xs: tri(xs), ys: tri(ys), C, Wh, Jx, L, D, ligne: b.ligne, haut: b.h[1], bas: b.b[1], menton: R.menton[1], S, Y: R.yeux,
      zone: [fx0, fy0, fx1, fy1]};
  }

  /* Déplacement (coordonnées relatives) d'un point du portrait pour les paramètres p : ouv (0-1), sourire, sourcilG, sourcilD. Champ
     continu partout sauf dans la fine bande de la jonction des lèvres (deux rangées du maillage à ±0,0015), où la bouche s'ouvre. */
  function deplacement(g, p, x, y) {
    if (x <= 0.0001 || x >= 0.9999 || y <= 0.0001 || y >= 0.9999) return [0, 0];
    let dx = 0, dy = 0;
    const D = g.Dmax * p.ouv;
    if (D > 0) {
      const ax = Math.abs(x - g.C.x);
      const wx = ax >= g.Jx ? 0 : Math.cos(Math.PI / 2 * ax / g.Jx) ** 2;
      const mm = ax >= g.Wo ? 0 : Math.sqrt(1 - (ax / g.Wo) ** 2);
      if (y >= g.ligne) {
        const t = lisse(g.ligne, g.bas + 0.015, y), f = 1 - lisse(g.menton, g.menton + 0.08, y);
        dy += D * (mm + (wx - mm) * t) * f;
      } else {
        dy -= g.Hf * D * mm * lisse(g.haut - 0.02, g.ligne, y);
      }
    }
    if (p.sourire) {
      [[g.L, -1], [g.D, 1]].forEach(([K, s]) => {
        const k = Math.exp(-((x - K[0]) ** 2 + (y - K[1]) ** 2) / (2 * 0.022 * 0.022));
        dy -= 0.006 * p.sourire * k; dx += s * 0.0025 * p.sourire * k;
      });
    }
    g.S.forEach((B, i) => {
      const niveau = i === 0 ? p.sourcilG : p.sourcilD;
      if (!niveau) return;
      const bx = (B[0] + B[2]) / 2, by = (B[1] + B[3]) / 2, hw = (B[2] - B[0]) / 2;
      dy -= 0.009 * niveau * Math.exp(-(((x - bx) / (hw * 1.15)) ** 2) - (((y - by) / 0.032) ** 2));
    });
    return [dx, dy];
  }

  /* Calques peints par-dessus : intérieur de la bouche (ellipse adoucie) et paupières (bande couleur peau, trait des cils). */
  function calques(g, p, couleurs, sansBouche) {
    const out = [];
    const D = g.Dmax * p.ouv;
    if (!sansBouche && p.ouv > 0.03 && g.style === 'animation') {
      // bouche dessinée : petit trait qui s'ouvre en forme arrondie, intérieur sombre net, contour du ton du trait du dessin
      const o = p.ouv;
      out.push({forme: 'dessin', cx: g.C.x, ligne: g.ligne, angle: Math.atan2(g.D[1] - g.L[1], g.D[0] - g.L[0]), rx: g.Wh * (0.3 + 0.16 * o), h: 0.004 + 0.024 * o, trait: couleurs.trait,
        interieur: couleurs.interieur, langue: couleurs.langue, epaisseur: couleurs.epaisseur, langueVisible: lisse(0.45, 0.8, o)});
    } else if (!sansBouche && p.ouv > 0.03) {
      // espace entre les lèvres : dégradé doux tiré des couleurs réelles de la jonction des lèvres, assombries ; bords flous ; reflet des dents
      out.push({forme: 'fente', cx: g.C.x, ligne: g.ligne, rx: g.Wo * 0.96, haut: g.Hf * D, bas: D, haute: couleurs.fente[0], centre: couleurs.fente[1],
        basse: couleurs.fente[2], plume: 0.0028, alpha: lisse(0.03, 0.25, p.ouv), dents: 0});   // reflet des dents essayé puis retiré : il faisait une tache grise
    }
    g.Y.forEach((Y, i) => {
      const t = i === 0 ? p.paupiereG : p.paupiereD;
      if (!(t > 0.02)) return;
      const [x0, y0, x1, y1] = Y.boite, cx = (x0 + x1) / 2, cy = (y0 + y1) / 2;
      const [, ddy] = deplacement(g, p, cx, cy);
      const anime = g.style === 'animation';
      out.push({forme: 'paupiere', cx, cy: cy + ddy - (anime ? 0.006 : 0), rx: (x1 - x0) / 2 * (anime ? 1.14 : 1.14), ry: (y1 - y0) / 2 * (anime ? 1.6 : 1.2), t,
        peau: couleurs.peau[i], cils: couleurs.cils[i], ombre: anime ? 0.04 : 0.3,
        // portraits réalistes : la paupière reprend la texture de la peau située juste au-dessus de l'œil (sous le sourcil), assombrie vers les cils
        texture: !anime, decalage: (y1 - y0) * 1.2});
    });
    return out;
  }

  // ------------------------------------------------------------------------------------------------ rendu WebGL
  const VS_TEX = 'attribute vec2 p;attribute vec2 u;varying vec2 v;void main(){v=u;gl_Position=vec4(p.x*2.0-1.0,1.0-p.y*2.0,0.0,1.0);}';
  const FS_TEX = 'precision mediump float;varying vec2 v;uniform sampler2D t;void main(){gl_FragColor=texture2D(t,v);}';
  const VS_COL = 'attribute vec2 p;attribute vec4 c;varying vec4 w;void main(){w=c;gl_Position=vec4(p.x*2.0-1.0,1.0-p.y*2.0,0.0,1.0);}';
  const FS_COL = 'precision mediump float;varying vec4 w;void main(){gl_FragColor=vec4(w.rgb*w.a,w.a);}';
  const VS_PAU = 'attribute vec2 p;attribute vec2 u;attribute vec2 a;varying vec2 v;varying vec2 b;void main(){v=u;b=a;gl_Position=vec4(p.x*2.0-1.0,1.0-p.y*2.0,0.0,1.0);}';
  const FS_PAU = 'precision mediump float;varying vec2 v;varying vec2 b;uniform sampler2D t;void main(){vec4 c=texture2D(t,v);gl_FragColor=vec4(c.rgb*b.x*b.y,b.y);}';
  function programme(gl, vs, fs) {
    const pr = gl.createProgram();
    [[gl.VERTEX_SHADER, vs], [gl.FRAGMENT_SHADER, fs]].forEach(([t, s]) => { const sh = gl.createShader(t); gl.shaderSource(sh, s); gl.compileShader(sh); gl.attachShader(pr, sh); });
    gl.linkProgram(pr);
    if (!gl.getProgramParameter(pr, gl.LINK_STATUS)) throw new Error('webgl');
    return pr;
  }
  function moteurWebGL(canvas, img, g) {
    const gl = canvas.getContext('webgl', {premultipliedAlpha: true, preserveDrawingBuffer: true, antialias: true, alpha: true});
    if (!gl) return null;
    const pt = programme(gl, VS_TEX, FS_TEX), pc = programme(gl, VS_COL, FS_COL), pp = programme(gl, VS_PAU, FS_PAU), bPau = gl.createBuffer();
    const tex = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, tex);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, img);
    [[gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]
      .forEach(([k, v]) => gl.texParameteri(gl.TEXTURE_2D, k, v));
    const nx = g.xs.length, ny = g.ys.length, uv = new Float32Array(nx * ny * 2), pos = new Float32Array(nx * ny * 2), idx = [];
    for (let j = 0; j < ny; j++) for (let i = 0; i < nx; i++) { uv[(j * nx + i) * 2] = g.xs[i]; uv[(j * nx + i) * 2 + 1] = g.ys[j]; }
    for (let j = 0; j < ny - 1; j++) for (let i = 0; i < nx - 1; i++) {
      const a = j * nx + i, b = a + 1, c = a + nx, d = c + 1; idx.push(a, b, c, b, d, c);
    }
    const bUv = gl.createBuffer(), bPos = gl.createBuffer(), bIdx = gl.createBuffer(), bCol = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, bUv); gl.bufferData(gl.ARRAY_BUFFER, uv, gl.STATIC_DRAW);
    const grand = nx * ny > 65535;
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, bIdx); gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, grand ? new Uint32Array(idx) : new Uint16Array(idx), gl.STATIC_DRAW);
    if (grand) gl.getExtension('OES_element_index_uint');
    return {
      type: 'webgl',
      dessiner(p, couches) {
        gl.viewport(0, 0, canvas.width, canvas.height);
        gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT);
        for (let k = 0; k < nx * ny; k++) {
          const x = uv[k * 2], y = uv[k * 2 + 1], [dx, dy] = deplacement(g, p, x, y);
          pos[k * 2] = x + dx; pos[k * 2 + 1] = y + dy;
        }
        gl.useProgram(pt);
        gl.bindBuffer(gl.ARRAY_BUFFER, bPos); gl.bufferData(gl.ARRAY_BUFFER, pos, gl.DYNAMIC_DRAW);
        const ap = gl.getAttribLocation(pt, 'p'), au = gl.getAttribLocation(pt, 'u');
        gl.enableVertexAttribArray(ap); gl.vertexAttribPointer(ap, 2, gl.FLOAT, false, 0, 0);
        gl.bindBuffer(gl.ARRAY_BUFFER, bUv); gl.enableVertexAttribArray(au); gl.vertexAttribPointer(au, 2, gl.FLOAT, false, 0, 0);
        gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, bIdx);
        gl.disable(gl.BLEND);
        gl.drawElements(gl.TRIANGLES, idx.length, grand ? gl.UNSIGNED_INT : gl.UNSIGNED_SHORT, 0);
        gl.disableVertexAttribArray(au);
        gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
        const pau = paupieresTexture(couches);
        if (pau.length) {
          gl.useProgram(pp);
          const dp = new Float32Array(pau);
          gl.bindBuffer(gl.ARRAY_BUFFER, bPau); gl.bufferData(gl.ARRAY_BUFFER, dp, gl.DYNAMIC_DRAW);
          const qp = gl.getAttribLocation(pp, 'p'), qu = gl.getAttribLocation(pp, 'u'), qa = gl.getAttribLocation(pp, 'a');
          gl.enableVertexAttribArray(qp); gl.vertexAttribPointer(qp, 2, gl.FLOAT, false, 24, 0);
          gl.enableVertexAttribArray(qu); gl.vertexAttribPointer(qu, 2, gl.FLOAT, false, 24, 8);
          gl.enableVertexAttribArray(qa); gl.vertexAttribPointer(qa, 2, gl.FLOAT, false, 24, 16);
          gl.drawArrays(gl.TRIANGLES, 0, dp.length / 6);
          gl.disableVertexAttribArray(qu); gl.disableVertexAttribArray(qa);
        }
        const tris = triangulerCalques(couches);
        if (!tris.length) return;
        gl.useProgram(pc);
        const donnees = new Float32Array(tris);
        gl.bindBuffer(gl.ARRAY_BUFFER, bCol); gl.bufferData(gl.ARRAY_BUFFER, donnees, gl.DYNAMIC_DRAW);
        const cp = gl.getAttribLocation(pc, 'p'), cc = gl.getAttribLocation(pc, 'c');
        gl.enableVertexAttribArray(cp); gl.vertexAttribPointer(cp, 2, gl.FLOAT, false, 24, 0);
        gl.enableVertexAttribArray(cc); gl.vertexAttribPointer(cc, 4, gl.FLOAT, false, 24, 8);
        gl.drawArrays(gl.TRIANGLES, 0, donnees.length / 6);
        gl.disableVertexAttribArray(cc);
      },
      detruire() { const ext = gl.getExtension('WEBGL_lose_context'); if (ext) ext.loseContext(); }
    };
  }
  const profil = u => Math.cbrt(Math.max(0, 1 - Math.abs(u) ** 3));   // paupière : bord plus plat qu'une ellipse, couvre les coins
  const ouverture = u => Math.sqrt(Math.max(0, 1 - u * u));              // même profil que l'ouverture des lèvres (deplacement)
  /* Paupières en texture (x, y, u, v, ombre, alpha) : la peau de dessus l'œil, décalée vers le bas, assombrie vers les cils. */
  function paupieresTexture(couches) {
    const t = [];
    couches.filter(k => k.forme === 'paupiere' && k.texture).forEach(k => {
      const n = 14, haut = [], bas = [], plume = 0.004;
      for (let s = 0; s <= n; s++) { const u = -1 + 2 * s / n, x = k.cx + u * k.rx, h = profil(u) * k.ry; haut.push([x, k.cy - h]); bas.push([x, k.cy - h + k.t * 2 * h]); }
      const bord = s => lisse(1, 0.7, Math.abs(-1 + 2 * s / n));
      const sommet = (q, ombre, alpha, dy) => { t.push(q[0], q[1] + (dy || 0), q[0], q[1] + (dy || 0) - k.decalage, ombre, alpha); };
      for (let s = 0; s < n; s++) {
        const a = haut[s], b = haut[s + 1], c = bas[s], d = bas[s + 1], fa = bord(s), fb = bord(s + 1), sb = 1 - k.ombre * 0.55;
        sommet(a, 0.98, 0, -plume); sommet(b, 0.98, 0, -plume); sommet(a, 0.98, fa);
        sommet(b, 0.98, 0, -plume); sommet(b, 0.98, fb); sommet(a, 0.98, fa);
        sommet(a, 0.98, fa); sommet(b, 0.98, fb); sommet(c, sb, fa);
        sommet(b, 0.98, fb); sommet(d, sb, fb); sommet(c, sb, fa);
      }
    });
    return t;
  }
  /* Fente des lèvres en rangées (bord haut transparent → haut → centre → bas → bord bas transparent), profil des lèvres en largeur. */
  function rangees(k) {
    const n = 24, ligne = (f, c, a, decal) => { const pts = [];
      for (let s = 0; s <= n; s++) { const u = -1 + 2 * s / n, m = ouverture(u); pts.push({x: k.cx + u * k.rx, y: k.ligne + f(m) + (decal || 0) * m, c, a: a * lisse(1, 0.55, Math.abs(u))}); }
      return pts; };
    const H = k.haut, B = k.bas, a = k.alpha;
    const out = [ligne(m => -H * m, k.haute, 0, -k.plume), ligne(m => -H * m, k.haute, a * 0.9), ligne(m => (B - H) * 0.35 * m, k.centre, a),
      ligne(m => B * m, k.basse, a * 0.85), ligne(m => B * m, k.basse, 0, k.plume)];
    if (k.dents > 0.01) {   // reflet des dents : mince, contre la lèvre supérieure, au centre seulement
      const dents = ligne(m => -H * m + (H + B) * 0.07 * m, [232, 224, 210], k.dents * a);
      dents.forEach(q => { q.a *= lisse(0.75, 0.25, Math.abs((q.x - k.cx) / k.rx)); q.c = melange(k.haute, q.c, q.a / Math.max(0.01, k.dents * a)); q.a = Math.max(q.a, a * 0.9 * lisse(1, 0.55, Math.abs((q.x - k.cx) / k.rx))); });
      out.splice(2, 0, dents);
    }
    return out;
  }
  /* Bouche dessinée (style animation) : haut presque plat, bas arrondi ; langue en bas quand elle est bien ouverte. */
  function formeDessin(k, n) {
    const haut = [], bas = [], langue = [];
    const ca = Math.cos(k.angle || 0), sa = Math.sin(k.angle || 0);
    const tourner = (dx, dy) => [k.cx + dx * ca - dy * sa, k.ligne + dx * sa + dy * ca];   // suit l'inclinaison du trait de la bouche
    for (let s = 0; s <= n; s++) {
      const u = -1 + 2 * s / n, m = ouverture(u), dx = u * k.rx;
      haut.push(tourner(dx, -k.h * 0.15 * m)); bas.push(tourner(dx, k.h * 0.85 * Math.pow(m, 0.8))); langue.push(tourner(dx, k.h * (0.85 * Math.pow(m, 0.8) - 0.38 * m)));
    }
    return {haut, bas, langue};
  }
  /* Calques en triangles colorés (x, y, r, g, b, a) pour WebGL. */
  function triangulerCalques(couches) {
    const t = [];
    const sommet = (x, y, c, a) => { t.push(x, y, c[0] / 255, c[1] / 255, c[2] / 255, a); };
    const bande = (h, b) => { for (let s = 0; s < h.length - 1; s++) {
      const A = h[s], Bb = h[s + 1], Cc = b[s], Dd = b[s + 1];
      sommet(A.x, A.y, A.c, A.a); sommet(Bb.x, Bb.y, Bb.c, Bb.a); sommet(Cc.x, Cc.y, Cc.c, Cc.a);
      sommet(Bb.x, Bb.y, Bb.c, Bb.a); sommet(Dd.x, Dd.y, Dd.c, Dd.a); sommet(Cc.x, Cc.y, Cc.c, Cc.a);
    } };
    couches.forEach(k => {
      if (k.forme === 'ellipse') {
        const n = 28, interne = 1 - k.plume;
        for (let s = 0; s < n; s++) {
          const a0 = s / n * Math.PI * 2, a1 = (s + 1) / n * Math.PI * 2;
          const P = (a, r) => [k.cx + Math.cos(a) * k.rx * r, k.cy + Math.sin(a) * k.ry * r];
          const c0 = [k.cx, k.cy], i0 = P(a0, interne), i1 = P(a1, interne), e0 = P(a0, 1), e1 = P(a1, 1);
          sommet(c0[0], c0[1], k.couleur, k.alpha); sommet(i0[0], i0[1], k.couleur, k.alpha); sommet(i1[0], i1[1], k.couleur, k.alpha);
          sommet(i0[0], i0[1], k.couleur, k.alpha); sommet(e0[0], e0[1], k.couleur, 0); sommet(e1[0], e1[1], k.couleur, 0);
          sommet(i0[0], i0[1], k.couleur, k.alpha); sommet(e1[0], e1[1], k.couleur, 0); sommet(i1[0], i1[1], k.couleur, k.alpha);
        }
      } else if (k.forme === 'fente') {
        rangees(k).forEach((r, i, tout) => { if (i) bande(tout[i - 1], r); });
      } else if (k.forme === 'dessin') {
        const n = 28, P = formeDessin(k, n), haut = P.haut, bas = P.bas;
        for (let s = 0; s < n; s++) {   // intérieur net
          sommet(haut[s][0], haut[s][1], k.interieur, 1); sommet(haut[s + 1][0], haut[s + 1][1], k.interieur, 1); sommet(bas[s][0], bas[s][1], k.interieur, 1);
          sommet(haut[s + 1][0], haut[s + 1][1], k.interieur, 1); sommet(bas[s + 1][0], bas[s + 1][1], k.interieur, 1); sommet(bas[s][0], bas[s][1], k.interieur, 1);
        }
        if (k.langueVisible > 0.01) for (let s = 0; s < n; s++) {
          const a = P.langue[s], b = P.langue[s + 1], c = bas[s], d = bas[s + 1];
          sommet(a[0], a[1], k.langue, k.langueVisible); sommet(b[0], b[1], k.langue, k.langueVisible); sommet(c[0], c[1], k.langue, k.langueVisible);
          sommet(b[0], b[1], k.langue, k.langueVisible); sommet(d[0], d[1], k.langue, k.langueVisible); sommet(c[0], c[1], k.langue, k.langueVisible);
        }
        const contour = haut.concat(bas.slice().reverse()), e = k.epaisseur / 2;
        for (let s = 0; s < contour.length; s++) {   // contour fermé, du ton du trait
          const a = contour[s], b = contour[(s + 1) % contour.length], dx = b[0] - a[0], dy = b[1] - a[1], l = Math.hypot(dx, dy) || 1, nx = -dy / l * e, ny = dx / l * e;
          sommet(a[0] - nx, a[1] - ny, k.trait, 1); sommet(b[0] - nx, b[1] - ny, k.trait, 1); sommet(a[0] + nx, a[1] + ny, k.trait, 1);
          sommet(b[0] - nx, b[1] - ny, k.trait, 1); sommet(b[0] + nx, b[1] + ny, k.trait, 1); sommet(a[0] + nx, a[1] + ny, k.trait, 1);
        }
      } else if (k.forme === 'bouche') {
        const n = 28, h = [], b = [];
        for (let s = 0; s <= n; s++) { const u = -1 + 2 * s / n, x = k.cx + u * k.rx * k.retrait, m = ouverture(u) * k.retrait; h.push([x, k.ligne - k.haut * m]); b.push([x, k.ligne + k.bas * m]); }
        for (let s = 0; s < n; s++) {
          sommet(h[s][0], h[s][1], k.couleur, k.alpha); sommet(h[s + 1][0], h[s + 1][1], k.couleur, k.alpha); sommet(b[s][0], b[s][1], k.couleur, k.alpha);
          sommet(h[s + 1][0], h[s + 1][1], k.couleur, k.alpha); sommet(b[s + 1][0], b[s + 1][1], k.couleur, k.alpha); sommet(b[s][0], b[s][1], k.couleur, k.alpha);
        }
        if (k.dents > 0.01) {   // dents du haut, à peine suggérées (portraits réalistes, bouche bien ouverte)
          const dent = [232, 222, 208];
          for (let s = 0; s < n; s++) {
            const y0a = h[s][1], y0b = h[s + 1][1], y1a = y0a + (b[s][1] - y0a) * 0.28, y1b = y0b + (b[s + 1][1] - y0b) * 0.28;
            sommet(h[s][0], y0a, dent, k.dents); sommet(h[s + 1][0], y0b, dent, k.dents); sommet(h[s][0], y1a, dent, 0);
            sommet(h[s + 1][0], y0b, dent, k.dents); sommet(h[s + 1][0], y1b, dent, 0); sommet(h[s][0], y1a, dent, 0);
          }
        }
      } else if (k.forme === 'paupiere') {
        const n = 14, haut = [], bas = [];
        for (let s = 0; s <= n; s++) {
          const u = -1 + 2 * s / n, x = k.cx + u * k.rx, h = profil(u) * k.ry;
          haut.push([x, k.cy - h]); bas.push([x, k.cy - h + k.t * 2 * h]);
        }
        const haute = melange(k.peau, [70, 48, 40], k.ombre * 0.35), sombre = melange(k.peau, [60, 40, 35], k.ombre), plume = 0.004;
        const bord = s => lisse(1, 0.7, Math.abs(-1 + 2 * s / n));   // côtés adoucis (aucune pastille visible)
        for (let s = 0; s < n && !k.texture; s++) {   // bord haut adouci : bande transparente au-dessus de la paupière
          const a = haut[s], b = haut[s + 1], fa = bord(s), fb = bord(s + 1);
          sommet(a[0], a[1] - plume, haute, 0); sommet(b[0], b[1] - plume, haute, 0); sommet(a[0], a[1], haute, fa);
          sommet(b[0], b[1] - plume, haute, 0); sommet(b[0], b[1], haute, fb); sommet(a[0], a[1], haute, fa);
        }
        for (let s = 0; s < n && !k.texture; s++) {
          const a = haut[s], b = haut[s + 1], c = bas[s], d = bas[s + 1], fa = bord(s), fb = bord(s + 1);
          sommet(a[0], a[1], haute, fa); sommet(b[0], b[1], haute, fb); sommet(c[0], c[1], sombre, fa);
          sommet(b[0], b[1], haute, fb); sommet(d[0], d[1], sombre, fb); sommet(c[0], c[1], sombre, fa);
        }
        if (k.t > 0.55) {
          const e = 0.0024 * (k.t - 0.4) / 0.6;
          for (let s = 0; s < n; s++) {
            const c = bas[s], d = bas[s + 1], fa = 0.9 * bord(s), fb = 0.9 * bord(s + 1);
            sommet(c[0], c[1] - e, k.cils, fa); sommet(d[0], d[1] - e, k.cils, fb); sommet(c[0], c[1] + e, k.cils, fa);
            sommet(d[0], d[1] - e, k.cils, fb); sommet(d[0], d[1] + e, k.cils, fb); sommet(c[0], c[1] + e, k.cils, fa);
          }
        }
      }
    });
    return t;
  }

  // ------------------------------------------------------------------------------------------------ rendu canvas 2D
  function moteur2D(canvas, img, g, variantes) {
    const ctx = canvas.getContext('2d');
    if (!ctx) return null;
    const W = img.naturalWidth || 512, H = img.naturalHeight || 512;
    const [fx0, fy0, fx1, fy1] = g.zone;
    const ix = g.xs.map((x, i) => i).filter(i => g.xs[i] >= fx0 - 1e-6 && g.xs[i] <= fx1 + 1e-6);
    const iy = g.ys.map((y, j) => j).filter(j => g.ys[j] >= fy0 - 1e-6 && g.ys[j] <= fy1 + 1e-6);
    function triangle(N, s0, s1, s2, d0, d1, d2) {
      // affine source (pixels de l'image) → destination (pixels du canevas), triangle de destination légèrement élargi (pas de jointure visible)
      const cx = (d0[0] + d1[0] + d2[0]) / 3, cy = (d0[1] + d1[1] + d2[1]) / 3, grossir = q => [q[0] + (q[0] - cx) * 0.06 + Math.sign(q[0] - cx) * 0.35, q[1] + (q[1] - cy) * 0.06 + Math.sign(q[1] - cy) * 0.35];
      const e0 = grossir(d0), e1 = grossir(d1), e2 = grossir(d2);
      const den = (s0[0] * (s1[1] - s2[1]) + s1[0] * (s2[1] - s0[1]) + s2[0] * (s0[1] - s1[1]));
      if (Math.abs(den) < 1e-9) return;
      const a = (d0[0] * (s1[1] - s2[1]) + d1[0] * (s2[1] - s0[1]) + d2[0] * (s0[1] - s1[1])) / den;
      const c = (d0[0] * (s2[0] - s1[0]) + d1[0] * (s0[0] - s2[0]) + d2[0] * (s1[0] - s0[0])) / den;
      const e = (d0[0] * (s1[0] * s2[1] - s2[0] * s1[1]) + d1[0] * (s2[0] * s0[1] - s0[0] * s2[1]) + d2[0] * (s0[0] * s1[1] - s1[0] * s0[1])) / den;
      const b = (d0[1] * (s1[1] - s2[1]) + d1[1] * (s2[1] - s0[1]) + d2[1] * (s0[1] - s1[1])) / den;
      const d = (d0[1] * (s2[0] - s1[0]) + d1[1] * (s0[0] - s2[0]) + d2[1] * (s1[0] - s0[0])) / den;
      const f = (d0[1] * (s1[0] * s2[1] - s2[0] * s1[1]) + d1[1] * (s2[0] * s0[1] - s0[0] * s2[1]) + d2[1] * (s0[0] * s1[1] - s1[0] * s0[1])) / den;
      ctx.save();
      ctx.beginPath(); ctx.moveTo(e0[0], e0[1]); ctx.lineTo(e1[0], e1[1]); ctx.lineTo(e2[0], e2[1]); ctx.closePath(); ctx.clip();
      ctx.setTransform(a, b, c, d, e, f);
      ctx.drawImage(img, 0, 0, W, H);
      ctx.restore();
    }
    let fond = null;
    return {
      type: '2d',
      dessiner(p, couches, superpositions) {
        const N = canvas.width;
        ctx.setTransform(1, 0, 0, 1, 0, 0);
        const cle = N + ':' + Object.keys(p).filter(k => !/^a[12p]$/.test(k)).sort().map(k => (+p[k] || 0).toFixed(3)).join(',');
        if (fond && fond.cle === cle) { ctx.clearRect(0, 0, N, N); ctx.drawImage(fond, 0, 0); }
        else { base(p, N); fond = fond && fond.width === N ? fond : Object.assign(document.createElement('canvas'), {width: N, height: N});
          const f = fond.getContext('2d'); f.clearRect(0, 0, N, N); f.drawImage(canvas, 0, 0); fond.cle = cle; }
        poser(ctx, superpositions, N);
        couches.forEach(k => peindre2D(ctx, N, k, img));
      },
      detruire() {}
    };
    function base(p, N) {
        ctx.clearRect(0, 0, N, N);
        ctx.drawImage(img, 0, 0, N, N);
        const nx = g.xs.length, cache = new Map();
        const pt = (i, j) => {
          const k = j * nx + i;
          if (!cache.has(k)) { const x = g.xs[i], y = g.ys[j], [dx, dy] = deplacement(g, p, x, y); cache.set(k, [x, y, dx, dy]); }
          return cache.get(k);
        };
        for (let b = 0; b < iy.length - 1; b++) for (let a = 0; a < ix.length - 1; a++) {
          const i = ix[a], j = iy[b];
          const q = [pt(i, j), pt(i + 1, j), pt(i, j + 1), pt(i + 1, j + 1)];
          if (q.every(v => Math.abs(v[2]) < 1e-5 && Math.abs(v[3]) < 1e-5)) continue;
          const S = q.map(v => [v[0] * W, v[1] * H]), Dd = q.map(v => [(v[0] + v[2]) * N, (v[1] + v[3]) * N]);
          triangle(N, S[0], S[1], S[2], Dd[0], Dd[1], Dd[2]);
          triangle(N, S[1], S[3], S[2], Dd[1], Dd[3], Dd[2]);
        }
        ctx.setTransform(1, 0, 0, 1, 0, 0);
    }
  }
  // variantes superposées : seulement le rectangle où leur masque n'est pas vide
  function poser(ctx, superpositions, N) {
    (superpositions || []).forEach(([toile, alpha]) => {
      if (alpha <= 0.01) return;
      const r = toile.utile || [0, 0, N, N];
      ctx.globalAlpha = alpha; ctx.drawImage(toile, r[0], r[1], r[2], r[3], r[0], r[1], r[2], r[3]); ctx.globalAlpha = 1;
    });
  }
  function peindre2D(ctx, N, k, img) {
    const rgba = (c, a) => 'rgba(' + c[0] + ',' + c[1] + ',' + c[2] + ',' + a + ')';
    if (k.forme === 'ellipse') {
      ctx.save();
      ctx.translate(k.cx * N, k.cy * N); ctx.scale(k.rx * N, k.ry * N);
      const gr = ctx.createRadialGradient(0, 0, 0, 0, 0, 1);
      gr.addColorStop(0, rgba(k.couleur, k.alpha)); gr.addColorStop(1 - k.plume, rgba(k.couleur, k.alpha)); gr.addColorStop(1, rgba(k.couleur, 0));
      ctx.fillStyle = gr; ctx.beginPath(); ctx.arc(0, 0, 1, 0, Math.PI * 2); ctx.fill();
      ctx.restore();
    } else if (k.forme === 'fente') {
      // calque à part : forme entière (bord haut → bord bas), dégradé vertical haut / centre / bas, côtés effilés, bords flous (1 px)
      const t = calque2D(N), c = t.getContext('2d'), n = 24, H = k.haut, B = k.bas;
      c.setTransform(1, 0, 0, 1, 0, 0); c.clearRect(0, 0, N, N);
      c.beginPath();
      for (let s2 = 0; s2 <= n; s2++) { const u = -1 + 2 * s2 / n, m = ouverture(u), x = (k.cx + u * k.rx) * N, y = (k.ligne - H * m) * N; if (s2) c.lineTo(x, y); else c.moveTo(x, y); }
      for (let s2 = n; s2 >= 0; s2--) { const u = -1 + 2 * s2 / n, m = ouverture(u); c.lineTo((k.cx + u * k.rx) * N, (k.ligne + B * m) * N); }
      c.closePath();
      const gr = c.createLinearGradient(0, (k.ligne - H) * N, 0, (k.ligne + B) * N);
      gr.addColorStop(0, rgba(k.haute, 0.9)); gr.addColorStop(H / (H + B) + (B - H) * 0.35 / (H + B), rgba(k.centre, 1)); gr.addColorStop(1, rgba(k.basse, 0.85));
      if ('filter' in c) c.filter = 'blur(' + Math.max(0.6, k.plume * N * 0.5).toFixed(2) + 'px)';
      c.fillStyle = gr; c.fill();
      if ('filter' in c) c.filter = 'none';
      c.globalCompositeOperation = 'destination-in';
      const cote = c.createLinearGradient((k.cx - k.rx) * N, 0, (k.cx + k.rx) * N, 0);
      cote.addColorStop(0, 'rgba(0,0,0,0)'); cote.addColorStop(0.22, 'rgba(0,0,0,1)'); cote.addColorStop(0.78, 'rgba(0,0,0,1)'); cote.addColorStop(1, 'rgba(0,0,0,0)');
      c.fillStyle = cote; c.fillRect(0, 0, N, N);
      c.globalCompositeOperation = 'source-over';
      ctx.globalAlpha = k.alpha; ctx.drawImage(t, 0, 0); ctx.globalAlpha = 1;
    } else if (k.forme === 'dessin') {
      const n = 28, P = formeDessin(k, n);
      const chemin = pts => { ctx.beginPath(); pts.forEach((q, i) => (i ? ctx.lineTo(q[0] * N, q[1] * N) : ctx.moveTo(q[0] * N, q[1] * N))); };
      chemin(P.haut.concat(P.bas.slice().reverse())); ctx.closePath(); ctx.fillStyle = rgba(k.interieur, 1); ctx.fill();
      if (k.langueVisible > 0.01) { ctx.save(); ctx.clip(); chemin(P.langue.concat(P.bas.slice().reverse())); ctx.closePath(); ctx.fillStyle = rgba(k.langue, k.langueVisible); ctx.fill(); ctx.restore(); }
      chemin(P.haut.concat(P.bas.slice().reverse())); ctx.closePath();
      ctx.strokeStyle = rgba(k.trait, 1); ctx.lineWidth = Math.max(0.8, k.epaisseur * N); ctx.lineJoin = 'round'; ctx.stroke();
    } else if (k.forme === 'bouche') {
      const n = 28;
      ctx.beginPath();
      for (let s = 0; s <= n; s++) { const u = -1 + 2 * s / n, m = ouverture(u) * k.retrait; const x = (k.cx + u * k.rx * k.retrait) * N, y = (k.ligne - k.haut * m) * N; if (s) ctx.lineTo(x, y); else ctx.moveTo(x, y); }
      for (let s = n; s >= 0; s--) { const u = -1 + 2 * s / n, m = ouverture(u) * k.retrait; ctx.lineTo((k.cx + u * k.rx * k.retrait) * N, (k.ligne + k.bas * m) * N); }
      ctx.closePath(); ctx.fillStyle = rgba(k.couleur, k.alpha); ctx.fill();
      if (k.dents > 0.01) {
        ctx.save(); ctx.clip();
        const gr = ctx.createLinearGradient(0, (k.ligne - k.haut) * N, 0, (k.ligne - k.haut + (k.haut + k.bas) * 0.3) * N);
        gr.addColorStop(0, rgba([232, 222, 208], k.dents)); gr.addColorStop(1, rgba([232, 222, 208], 0));
        ctx.fillStyle = gr; ctx.fillRect(0, 0, N, N); ctx.restore();
      }
    } else if (k.forme === 'paupiere') {
      // même dessin qu'en WebGL : dégradé vertical (peau → ombre de l'orbite), côtés et dessus adoucis (calque composé à part)
      const n = 14, haut = [], bas = [];
      for (let s = 0; s <= n; s++) {
        const u = -1 + 2 * s / n, x = k.cx + u * k.rx, h = profil(u) * k.ry;
        haut.push([x * N, (k.cy - h) * N]); bas.push([x * N, (k.cy - h + k.t * 2 * h) * N]);
      }
      const t = calque2D(N), c = t.getContext('2d');
      c.setTransform(1, 0, 0, 1, 0, 0); c.clearRect(0, 0, N, N);
      c.beginPath(); c.moveTo(haut[0][0], haut[0][1]);
      haut.forEach(q => c.lineTo(q[0], q[1])); bas.slice().reverse().forEach(q => c.lineTo(q[0], q[1])); c.closePath();
      if (k.texture && img) {
        c.save(); c.clip(); c.drawImage(img, 0, k.decalage * N, N, N);
        const om = c.createLinearGradient(0, (k.cy - k.ry) * N, 0, (k.cy - k.ry + k.t * 2 * k.ry) * N);
        om.addColorStop(0, 'rgba(40,25,20,0.02)'); om.addColorStop(1, 'rgba(40,25,20,' + (k.ombre * 0.5).toFixed(2) + ')');
        c.fillStyle = om; c.fillRect(0, 0, N, N); c.restore();
      } else {
        const gr = c.createLinearGradient(0, (k.cy - k.ry) * N, 0, (k.cy - k.ry + k.t * 2 * k.ry) * N);
        gr.addColorStop(0, rgba(melange(k.peau, [70, 48, 40], k.ombre * 0.35), 1)); gr.addColorStop(1, rgba(melange(k.peau, [60, 40, 35], k.ombre), 1));
        c.fillStyle = gr; c.fill();
      }
      if (k.t > 0.55) {
        c.strokeStyle = rgba(k.cils, 0.9); c.lineWidth = Math.max(0.8, 0.0048 * N * (k.t - 0.4) / 0.6); c.lineCap = 'round';
        c.beginPath(); c.moveTo(bas[0][0], bas[0][1]); bas.forEach(q => c.lineTo(q[0], q[1])); c.stroke();
      }
      c.globalCompositeOperation = 'destination-in';
      const cote = c.createLinearGradient((k.cx - k.rx) * N, 0, (k.cx + k.rx) * N, 0);
      cote.addColorStop(0, 'rgba(0,0,0,0)'); cote.addColorStop(0.15, 'rgba(0,0,0,1)'); cote.addColorStop(0.85, 'rgba(0,0,0,1)'); cote.addColorStop(1, 'rgba(0,0,0,0)');
      c.fillStyle = cote; c.fillRect(0, 0, N, N);
      c.globalCompositeOperation = 'source-over';
      ctx.drawImage(t, 0, 0);
    }
  }
  let calque = null;
  const calque2D = N => { if (!calque || calque.width !== N) { calque = document.createElement('canvas'); calque.width = calque.height = N; } return calque; };

  // ------------------------------------------------------------------------------------------------ robots (canvas 2D)
  function moteurRobot(canvas, img, R, prendre) {
    const ctx = canvas.getContext('2d');
    if (!ctx) return null;
    // fond de l'écran sous chaque trait (au centre de l'arc, à l'intérieur) et couleur du trait (point le plus clair du haut de l'arc)
    const fonds = R.yeux.map(Y => prendre((Y[0] + Y[2]) / 2, Y[3] - 0.004, 0));
    const fondBouche = prendre((R.bouche[0] + R.bouche[2]) / 2, R.bouche[1] + 0.003, 0);
    const trait = (() => { const Y = R.yeux[0], cx = (Y[0] + Y[2]) / 2;
      return melange([1, 2, 3, 4].map(k => prendre(cx, Y[1] + R.trait * k / 5, 0)).sort((u, v) => luminance(v) - luminance(u))[0], [252, 246, 228], 0.35); })();
    return {
      type: 'robot',
      dessiner(p, couches, superpositions) {
        const N = canvas.width, tr = R.trait * N, rgb = c => 'rgb(' + c[0] + ',' + c[1] + ',' + c[2] + ')';
        ctx.setTransform(1, 0, 0, 1, 0, 0);
        ctx.clearRect(0, 0, N, N);
        ctx.drawImage(img, 0, 0, N, N);
        const effacer = (B, c) => {
          ctx.save(); ctx.translate((B[0] + B[2]) / 2 * N, (B[1] + B[3]) / 2 * N); ctx.scale((B[2] - B[0]) / 2 * N + tr * 1.6, (B[3] - B[1]) / 2 * N + tr * 1.8);
          const gr = ctx.createRadialGradient(0, 0, 0, 0, 0, 1); gr.addColorStop(0, rgb(c)); gr.addColorStop(0.78, rgb(c)); gr.addColorStop(1, 'rgba(' + c.join(',') + ',0)');
          ctx.fillStyle = gr; ctx.beginPath(); ctx.arc(0, 0, 1, 0, Math.PI * 2); ctx.fill(); ctx.restore();
        };
        R.yeux.forEach((Y, i) => effacer(Y, fonds[i])); effacer([R.bouche[0], R.bouche[1] - 0.004, R.bouche[2], R.bouche[3] + 0.01], fondBouche);
        ctx.strokeStyle = rgb(trait); ctx.fillStyle = rgb(trait); ctx.lineWidth = tr; ctx.lineCap = 'round'; ctx.lineJoin = 'round';
        const leve = 0.006 * (p.sourcilG + p.sourcilD) / 2;
        R.yeux.forEach((Y, i) => {
          const t = i === 0 ? p.paupiereG : p.paupiereD;
          const x0 = Y[0] * N + tr / 2, x1 = Y[2] * N - tr / 2, yb = (Y[3] - leve) * N - tr / 2, yt = (Y[1] - leve) * N + tr / 2;
          const hauteur = (yb - yt) * (1 - 0.92 * borne(t, 0, 1));
          ctx.beginPath(); ctx.moveTo(x0, yb); ctx.quadraticCurveTo((x0 + x1) / 2, yb - 2 * hauteur, x1, yb); ctx.stroke();
        });
        const B = R.bouche, x0 = B[0] * N + tr / 2, x1 = B[2] * N - tr / 2, yh = B[1] * N + tr / 2, yb = B[3] * N - tr / 2;
        const sourire = 0.8 + 0.4 * p.sourire, prof = (yb - yh) * sourire;
        if (p.ouv > 0.06) {
          const ouv = (yb - yh) * (0.5 + 1.6 * p.ouv);
          ctx.beginPath(); ctx.moveTo(x0, yh); ctx.quadraticCurveTo((x0 + x1) / 2, yh + 2 * ouv, x1, yh); ctx.quadraticCurveTo((x0 + x1) / 2, yh + 2 * Math.min(prof, ouv) * 0.25, x0, yh);
          ctx.closePath(); ctx.fill();
        } else {
          ctx.beginPath(); ctx.moveTo(x0, yh); ctx.quadraticCurveTo((x0 + x1) / 2, yh + 2 * prof, x1, yh); ctx.stroke();
        }
        // variantes de l'écran (bouche « o », yeux pensifs) : par-dessus l'écran dessiné, en fondu
        poser(ctx, superpositions, N);
      },
      detruire() {}
    };
  }

  // ------------------------------------------------------------------------------------------------ variantes déposées (zones masquées)
  function masquer(v, zones, N) {
    const c = document.createElement('canvas'); c.width = c.height = N;
    const x = c.getContext('2d');
    if (v.boite) x.drawImage(v.image, v.boite[0] * N, v.boite[1] * N, (v.boite[2] - v.boite[0]) * N, (v.boite[3] - v.boite[1]) * N);   // pièce du produit
    else x.drawImage(v.image, 0, 0, N, N);                                                                                         // image entière déposée
    x.globalCompositeOperation = 'destination-in';
    const m = document.createElement('canvas'); m.width = m.height = N;
    const y = m.getContext('2d');
    zones.forEach(z => {
      y.save(); y.translate(z.cx * N, z.cy * N); y.scale(z.rx * N, z.ry * N);
      const gr = y.createRadialGradient(0, 0, 0, 0, 0, 1); gr.addColorStop(0, 'rgba(0,0,0,1)'); gr.addColorStop(0.6, 'rgba(0,0,0,1)'); gr.addColorStop(1, 'rgba(0,0,0,0)');
      y.fillStyle = gr; y.beginPath(); y.arc(0, 0, 1, 0, Math.PI * 2); y.fill(); y.restore();
    });
    x.drawImage(m, 0, 0);
    const x0 = Math.max(0, Math.floor(Math.min(...zones.map(z => (z.cx - z.rx) * N)))), y0 = Math.max(0, Math.floor(Math.min(...zones.map(z => (z.cy - z.ry) * N))));
    const x1 = Math.min(N, Math.ceil(Math.max(...zones.map(z => (z.cx + z.rx) * N)))), y1 = Math.min(N, Math.ceil(Math.max(...zones.map(z => (z.cy + z.ry) * N))));
    c.utile = x1 > x0 && y1 > y0 ? [x0, y0, x1 - x0, y1 - y0] : [0, 0, N, N];
    return c;
  }
  function zonesVariante(g, nom) {
    const bouche = {cx: g.C.x, cy: (g.haut + g.menton) / 2 - 0.005, rx: g.Wh * 1.45, ry: (g.menton - g.haut) / 2 * 1.08};
    const oeil = Y => ({cx: (Y.boite[0] + Y.boite[2]) / 2, cy: (Y.boite[1] + Y.boite[3]) / 2, rx: (Y.boite[2] - Y.boite[0]) * 0.85, ry: (Y.boite[3] - Y.boite[1]) * 1.25});
    const region = (Y, S) => { const x0 = Math.min(Y.boite[0], S[0]), x1 = Math.max(Y.boite[2], S[2]), y0 = S[1], y1 = Y.boite[3];
      return {cx: (x0 + x1) / 2, cy: (y0 + y1) / 2, rx: (x1 - x0) * 0.72, ry: (y1 - y0) * 0.95}; };
    if (nom.startsWith('bouche')) return [bouche];
    if (nom === 'yeux_fermes') return g.Y.map(oeil);
    if (nom === 'pensif') return g.Y.map((Y, i) => region(Y, g.S[i])).concat([bouche]);   // regard, sourcils et bouche fermée pensive
    return g.Y.map((Y, i) => region(Y, g.S[i]));
  }
  function zonesRobot(R) {
    const [x0, y0, x1, y1] = R.ecran;
    return [{cx: (x0 + x1) / 2, cy: (y0 + y1) / 2 + 0.01, rx: (x1 - x0) / 2 * 0.86, ry: (y1 - y0) / 2 * 0.8}];
  }
  /* Variantes « du produit » (static/avatars117/variantes.json) : pièces recalées hors ligne, actives pour tous. */
  let promesseProduit = null;
  const lireProduit = () => promesseProduit || (promesseProduit = fetch(adresse('variantes.json'), {credentials: 'same-origin'})
    .then(r => (r.ok ? r.json() : {})).then(d => d.variantes || {}).catch(() => ({})));
  const PRODUIT = {entrouverte: 'bouche_entrouverte', ouverte: 'bouche_ouverte', pensif: 'pensif'};
  /* Image de bouche pendant la parole (0 fermée, 1 entrouverte, 2 ouverte) d'après le niveau de la voix : seuils avec hystérésis (aucun
     clignotement entre deux images) et 90 ms au moins sur chaque image. */
  function etapeBouche(etape, niveau, depuisMs) {
    if (depuisMs < 90) return etape;
    if (etape === 0) return niveau > 0.55 ? 2 : niveau > 0.16 ? 1 : 0;
    if (etape === 1) return niveau > 0.5 ? 2 : niveau < 0.08 ? 0 : 1;
    return niveau < 0.08 ? 0 : niveau < 0.34 ? 1 : 2;
  }
  /* Opacités visées des images superposées selon l'état et l'étape de la bouche (variantes disponibles). */
  function ciblesImages(etat, etape, dispo) {
    const ouverte = dispo.bouche_ouverte || dispo.bouche_o, entrouverte = dispo.bouche_entrouverte;
    const parole = etat === 'parole';
    return {a1: parole && entrouverte && (etape === 1 || (etape === 2 && !ouverte)) ? 1 : 0,
            a2: parole && ouverte && (etape === 2 || (etape === 1 && !entrouverte)) ? 1 : 0,
            ap: etat === 'reflexion' && dispo.pensif ? 1 : 0};
  }
  function lireVariantes(cle) {
    return fetch(prefixe() + '/api440/m5689/voix/avatar/variantes?cle=' + encodeURIComponent(cle), {credentials: 'same-origin'})
      .then(r => (r.ok ? r.json() : {variantes: {}})).then(d => d.variantes || {}).catch(() => ({}));
  }
  const chargerImage = src => new Promise((ok, ko) => { const i = new Image(); i.decoding = 'async'; i.onload = () => ok(i); i.onerror = () => ko(new Error('image')); i.src = src; });

  // ------------------------------------------------------------------------------------------------ contrôleur
  const ETATS = {
    repos: {sourire: 0.35, sourcilG: 0, sourcilD: 0},
    ecoute: {sourire: 0.25, sourcilG: 0.6, sourcilD: 0.6},
    reflexion: {sourire: 0.08, sourcilG: 0.95, sourcilD: 0.2},
    parole: {sourire: 0.45, sourcilG: 0.15, sourcilD: 0.15},
  };
  async function animer(cadre, img, cle, options) {
    const opts = options || {};
    if (reduit && reduit.matches) return null;
    const nom = String(cle || '').replace('_', '-');
    const tous = await lireReperes();
    const R = tous[nom];
    if (!R) return null;
    if (!img.complete || !img.naturalWidth) await new Promise((ok, ko) => { img.addEventListener('load', ok, {once: true}); img.addEventListener('error', ko, {once: true}); });
    const prendre = echantillonneur(img);
    const canvas = document.createElement('canvas');
    canvas.className = 'v117-visage';
    canvas.setAttribute('aria-hidden', 'true');
    const taille = () => Math.round(borne((cadre.getBoundingClientRect().width || 104) * (window.devicePixelRatio || 1), 96, 384));
    canvas.width = canvas.height = taille();
    let moteur = null, g = null, variantes = {}, toiles = {};
    if (opts.variantes !== false) {
      // variantes déposées par l'administrateur (images entières), sinon celles du produit (pièces recalées) ; les déposées priment
      const [liste, produit] = await Promise.all([lireVariantes(cle), lireProduit()]);
      await Promise.all(VARIANTES.filter(v => liste[v]).map(v => chargerImage(prefixe() + '/api440/m5689/voix/avatar/variante?cle=' + encodeURIComponent(cle) +
        '&nom=' + v + '&v=' + encodeURIComponent(liste[v])).then(i => { variantes[v] = {image: i}; }).catch(() => {})));
      await Promise.all(Object.entries((produit || {})[nom] || {}).filter(([k]) => PRODUIT[k] && !variantes[PRODUIT[k]]).map(([k, v]) =>
        chargerImage(adresse('variantes/' + v.fichier)).then(i => { if (!variantes[PRODUIT[k]]) variantes[PRODUIT[k]] = {image: i, boite: v.boite}; }).catch(() => {})));
    }
    const avecVariantes = Object.keys(variantes).length > 0;
    if (R.type === 'robot') moteur = moteurRobot(canvas, img, R, prendre);
    else {
      g = geometrie(R);
      if (!avecVariantes && opts.rendu !== '2d') { try { moteur = moteurWebGL(canvas, img, g); } catch (e) { moteur = null; } }
      if (!moteur) moteur = moteur2D(canvas, img, g, variantes);
    }
    Object.entries(variantes).forEach(([v, i]) => { toiles[v] = masquer(i, g ? zonesVariante(g, v) : zonesRobot(R), canvas.width); });
    if (!moteur) return null;
    const couleurs = g ? (() => {
      const levre = prendre(g.C.x, (g.ligne + g.bas) / 2, 1);
      const interieur = g.style === 'animation' ? [104, 38, 40] : melange(levre.map(v => v * 0.3), [26, 10, 12], 0.35);
      // fente (réaliste) : couleurs réelles autour de la jonction des lèvres, assombries (haut, centre, bas) — jamais un rouge uniforme
      const jonction = prendre(g.C.x, g.ligne, 0), dessus = prendre(g.C.x, g.ligne - 0.004, 0), dessous = prendre(g.C.x, g.ligne + 0.005, 0);
      const sombre = (c, f) => c.map(v => Math.round(v * f));
      const fente = [sombre(melange(dessus, jonction, 0.5), 0.62), sombre(jonction, 0.42), sombre(melange(dessous, jonction, 0.4), 0.6)];
      // dessin (animation) : le ton du trait de la bouche (point le plus sombre de la ligne), intérieur sombre net, langue
      const trait = g.style === 'animation' ? melange(plusSombre(img, g.C.x - 0.02, g.ligne, 0.012, 0.007), [40, 22, 20], 0.25) : [40, 22, 20];
      const langue = [196, 104, 100];
      const cy0 = Y => (Y.boite[1] + Y.boite[3]) / 2;
      // peau de la paupière : l'échantillon le plus clair entre le dessus de l'œil (sous le sourcil) et la joue sous l'œil
      const peau = g.Y.map(Y => { const cx = (Y.boite[0] + Y.boite[2]) / 2, h = Y.boite[3] - Y.boite[1];
        if (g.style === 'animation') {   // aplat de l'animation : le point le plus clair autour de l'œil (jamais une hachure ni une ombre)
          const w = Y.boite[2] - Y.boite[0];
          return [prendre(cx, Y.boite[3] + h * 0.5, 0), prendre(Y.boite[2] + w * 0.25, cy0(Y), 0), prendre(Y.boite[0] - w * 0.25, cy0(Y), 0), prendre(cx, Y.boite[3] + h * 1.2, 0)]
            .sort((u, v) => luminance(v) - luminance(u))[0];
        }
        const e = [prendre(cx, Y.boite[1] - h * 0.35, 1), prendre(cx, Y.boite[3] + h * 0.9, 1), prendre(cx, Y.boite[3] + h * 1.6, 1)]
          .sort((u, v) => luminance(v) - luminance(u));
        return melange(e[0], e[1], 0.5); });
      const cils = g.Y.map((Y, i) => { const c = prendre((Y.boite[0] + Y.boite[2]) / 2, Y.boite[1] + (Y.boite[3] - Y.boite[1]) * 0.12, 0);
        return luminance(c) < luminance(peau[i]) * 0.7 ? melange(c, [20, 14, 12], 0.4) : melange(peau[i], [25, 18, 16], 0.75); });
      return {interieur: g.style === 'animation' ? melange(trait, [96, 32, 36], 0.4) : interieur, peau, cils, fente, trait, langue, epaisseur: 0.0036};
    })() : null;
    img.after(canvas);
    cadre.classList.add('v117-anime');
    const cible = Object.assign({ouv: 0, paupiereG: 0, paupiereD: 0, a1: 0, a2: 0, ap: 0}, ETATS.repos), cour = Object.assign({}, cible);
    let etape = 0, depuisEtape = 0;
    let etatCourant = 'repos', niveauVoix = 0, actif = false, boucle = 0, derniere = 0, clignement = null, prochain = 0, voyelle = 'a', bascule = 0;
    let mesureMs = 0, mesureImages = 0, mesureDebut = performance.now(), derniereMesure = {ms_par_s: 0, images_par_s: 0};
    const visible = () => canvas.isConnected && canvas.offsetParent !== null && !document.hidden && !(reduit && reduit.matches);
    function rendre() {
      const t0 = performance.now();
      const p = Object.assign({}, cour);
      const boucheVariante = variantes.bouche_entrouverte || variantes.bouche_ouverte || variantes.bouche_o;
      const sup = [];
      // images superposées, opacités lissées : pensif (fondu ~250 ms), bouche entrouverte puis ouverte par-dessus (fondu ~70 ms)
      if (toiles.pensif && p.ap > 0.01) sup.push([toiles.pensif, p.ap]);
      if (boucheVariante) {
        if (toiles.bouche_entrouverte && p.a1 > 0.01) sup.push([toiles.bouche_entrouverte, p.a1]);
        const ouverte = toiles.bouche_o && voyelle === 'o' ? toiles.bouche_o : (toiles.bouche_ouverte || toiles.bouche_o);
        if (ouverte && p.a2 > 0.01) sup.push([ouverte, p.a2]);
      }
      if (g) {
        const fermes = variantes.yeux_fermes ? Math.max(p.paupiereG, p.paupiereD) : 0;
        if (variantes.attentif && etatCourant === 'ecoute') sup.push([toiles.attentif, 1]);
        if (fermes) sup.push([toiles.yeux_fermes, fermes]);
        const peints = Object.assign({}, p);
        if (variantes.yeux_fermes) { peints.paupiereG = 0; peints.paupiereD = 0; }
        if (boucheVariante) peints.ouv = 0;
        moteur.dessiner(peints, calques(g, peints, couleurs, !!boucheVariante), sup);
      } else moteur.dessiner(boucheVariante ? Object.assign({}, p, {ouv: 0}) : p, null, sup);
      mesureMs += performance.now() - t0; mesureImages += 1;
      const maintenant = performance.now();
      if (maintenant - mesureDebut >= 1000) {
        derniereMesure = {ms_par_s: +(mesureMs * 1000 / (maintenant - mesureDebut)).toFixed(2), images_par_s: +(mesureImages * 1000 / (maintenant - mesureDebut)).toFixed(1)};
        mesureMs = 0; mesureImages = 0; mesureDebut = maintenant;
      }
    }
    function pas(maintenant) {
      boucle = 0;
      if (!actif || !visible()) { if (!actif) { Object.assign(cour, ETATS.repos, {ouv: 0, paupiereG: 0, paupiereD: 0}); rendre(); } return; }
      const dt = Math.min(100, maintenant - (derniere || maintenant));
      if (dt < 30 && derniere) { boucle = requestAnimationFrame(pas); return; }   // 33 images par seconde au plus
      derniere = maintenant;
      // clignement : la paupière descend (55 ms), reste (15 ms), remonte (60 ms)
      if (!clignement && prochain && maintenant >= prochain && etatCourant !== 'reflexion') clignement = maintenant;
      if (!prochain) prochain = maintenant + 1800 + Math.random() * 2500;
      let t = 0;
      if (clignement) {
        const e = maintenant - clignement;
        t = e < 55 ? e / 55 : e < 70 ? 1 : e < 130 ? 1 - (e - 70) / 60 : 0;
        if (e >= 130) { clignement = null; prochain = maintenant + 2600 + Math.random() * 3800; }
      }
      cible.paupiereG = t; cible.paupiereD = t;
      if (etatCourant === 'parole') {
        cible.ouv = 0.8 * (1 - Math.exp(-2.4 * niveauVoix)) + 0.2 * lisse(0.85, 1, niveauVoix);   // rarement maximale
        if (maintenant > bascule) { voyelle = voyelle === 'a' && Math.random() < 0.45 ? 'o' : 'a'; bascule = maintenant + 180 + Math.random() * 260; }
      } else cible.ouv = 0;
      if (etatCourant === 'parole') { const e = etapeBouche(etape, niveauVoix, maintenant - depuisEtape); if (e !== etape) { etape = e; depuisEtape = maintenant; } }
      else etape = 0;
      Object.assign(cible, ciblesImages(etatCourant, etape, variantes));
      let change = false;
      Object.keys(cible).forEach(k => {
        const tau = k === 'ouv' ? (cible.ouv > cour.ouv ? 60 : 120) : k.startsWith('paupiere') ? 1 : (k === 'a1' || k === 'a2') ? 40 : k === 'ap' ? 90 : 260;   // bouche : attaque 60 ms, relâche 120 ms
        const v = cour[k] + (cible[k] - cour[k]) * Math.min(1, dt / tau);
        if (Math.abs(v - cour[k]) > 0.002) change = true;
        cour[k] = Math.abs(cible[k] - v) < 0.002 ? cible[k] : v;
      });
      if (change || clignement) rendre();
      boucle = requestAnimationFrame(pas);
    }
    const relancer = () => { if (actif && !boucle) boucle = requestAnimationFrame(pas); };
    const surVisibilite = () => relancer();
    document.addEventListener('visibilitychange', surVisibilite);
    const surMouvement = () => { if (reduit && reduit.matches) { controleur.arreter(); } };
    reduit?.addEventListener?.('change', surMouvement);
    rendre();
    const controleur = {
      rendu: moteur.type,
      element: canvas,
      niveau(n) { niveauVoix = borne(Number(n) || 0, 0, 1); if (niveauVoix > 0.02 && etatCourant !== 'parole') controleur.etat('parole'); relancer(); },
      etat(nom2) { if (!ETATS[nom2]) return; etatCourant = nom2; Object.assign(cible, ETATS[nom2]); if (nom2 !== 'parole') niveauVoix = 0; relancer(); },
      cligner() { clignement = performance.now(); relancer(); },
      vivant(oui) { actif = !!oui && !(reduit && reduit.matches); if (actif) relancer(); else { cancelAnimationFrame(boucle); boucle = 0; pas(performance.now()); } },
      arreter() { actif = false; cancelAnimationFrame(boucle); boucle = 0; Object.assign(cour, ETATS.repos, {ouv: 0, paupiereG: 0, paupiereD: 0}); rendre(); },
      detruire() { controleur.arreter(); document.removeEventListener('visibilitychange', surVisibilite); reduit?.removeEventListener?.('change', surMouvement);
        moteur.detruire(); canvas.remove(); cadre.classList.remove('v117-anime'); actifs.delete(controleur); },
      mesure() { return Object.assign({}, derniereMesure, {rendu: moteur.type}); },
      enBoucle: () => boucle !== 0,
      // essais et captures : paramètres fixés à la main (aucune animation)
      figer(p) { actif = false; cancelAnimationFrame(boucle); boucle = 0; Object.assign(cour, ETATS.repos, {ouv: 0, paupiereG: 0, paupiereD: 0}, p || {}); rendre(); },
      variantes: () => Object.keys(variantes),
      origineVariantes: () => Object.fromEntries(Object.entries(variantes).map(([k, v]) => [k, v.boite ? 'produit' : 'deposee']))
    };
    actifs.add(controleur);
    return controleur;
  }

  // ------------------------------------------------------------------------------------------------ recalage d'une variante (administrateur)
  /* Contrôle le fichier choisi (signature des octets : PNG, JPEG ou WebP ; SVG refusé ; 4 Mo au plus ; cadrage carré), puis le recale sur le
     portrait par corrélation des niveaux de gris hors bouche et hors yeux (translation et échelle 0,9 à 1,1 : recherche grossière à 64 px,
     puis fine à 128 px), et rend le PNG 512 × 512 recalé (le portrait comble les bords) avec les paramètres trouvés. Le serveur refait le
     contrôle de superposition sur ce PNG ; ici, rien n'est envoyé. */
  const erreur = m => Object.assign(new Error(m), {code: 'variante'});
  function gris(source, T, decoupe) {
    const c = document.createElement('canvas'); c.width = c.height = T;
    const x = c.getContext('2d', {willReadFrequently: true});
    if (decoupe) x.drawImage(source, decoupe[0], decoupe[1], decoupe[2], decoupe[2], 0, 0, T, T); else x.drawImage(source, 0, 0, T, T);
    const d = x.getImageData(0, 0, T, T).data, g = new Float32Array(T * T);
    for (let k = 0; k < T * T; k++) g[k] = 0.299 * d[k * 4] + 0.587 * d[k * 4 + 1] + 0.114 * d[k * 4 + 2];
    return g;
  }
  function masque(R, T) {
    const zones = [];
    if (R.type === 'robot') zones.push(R.ecran);
    else {
      const b = R.bouche;
      zones.push([b.g[0] - 0.06, b.h[1] - 0.05, b.d[0] + 0.06, R.menton[1] + 0.04]);
      R.yeux.forEach((Y, i) => { const S = R.sourcils[i]; zones.push([Math.min(Y.boite[0], S[0]) - 0.04, S[1] - 0.04, Math.max(Y.boite[2], S[2]) + 0.04, Y.boite[3] + 0.04]); });
    }
    const m = [];
    for (let j = 2; j < T - 2; j++) for (let i = 2; i < T - 2; i++) {
      const x = (i + 0.5) / T, y = (j + 0.5) / T;
      if (!zones.some(z => z[0] <= x && x <= z[2] && z[1] <= y && y <= z[3])) m.push(j * T + i);
    }
    return m;
  }
  function ecart(B, V, T, m, s, tx, ty) {
    const c = T / 2; let total = 0, n = 0;
    for (const k of m) {
      const x = k % T, y = (k - x) / T, u = Math.round((x - c) / s + c - tx), v = Math.round((y - c) / s + c - ty);
      if (u < 0 || v < 0 || u >= T || v >= T) { total += 60; n++; continue; }
      total += Math.abs(B[k] - V[v * T + u]); n++;
    }
    return total / Math.max(1, n);
  }
  async function recaler(fichier, cle) {
    if (!fichier) throw erreur('Aucun fichier choisi.');
    if (fichier.size > 4 * 1024 * 1024) throw erreur('L’image dépasse 4 Mo : réduisez-la, puis recommencez.');
    const t = new Uint8Array(await fichier.slice(0, 16).arrayBuffer());
    const txt = (a, b) => String.fromCharCode(...t.slice(a, b));
    const png = t[0] === 0x89 && txt(1, 4) === 'PNG', jpg = t[0] === 0xff && t[1] === 0xd8 && t[2] === 0xff, webp = txt(0, 4) === 'RIFF' && txt(8, 12) === 'WEBP';
    if (!(png || jpg || webp)) throw erreur('Ce fichier n’est pas une image JPEG, PNG ou WebP (les images SVG sont refusées).');
    const image = await createImageBitmap(fichier);
    const r = image.width / image.height;
    if (r > 1.15 || r < 1 / 1.15) throw erreur('Cette image ne se superpose pas au portrait : le cadrage doit être carré, comme le portrait.');
    const cote = Math.min(image.width, image.height), decoupe = [(image.width - cote) / 2, (image.height - cote) / 2, cote];
    const nom = String(cle || '').replace('_', '-'), R = (await lireReperes())[nom];
    if (!R) throw erreur('Les variantes ne concernent que les portraits livrés avec AxiorHub.');
    const base = await chargerImage(adresse(nom + '.webp'));
    // recherche grossière (64 px), puis fine (128 px)
    let B = gris(base, 64), V = gris(image, 64, decoupe), m = masque(R, 64), best = [1e9, 1, 0, 0];
    for (let s = 0.9; s <= 1.1001; s += 0.02) for (let ty = -8; ty <= 8; ty++) for (let tx = -8; tx <= 8; tx++) {
      const e = ecart(B, V, 64, m, s, tx, ty); if (e < best[0]) best = [e, s, tx, ty];
    }
    B = gris(base, 128); V = gris(image, 128, decoupe); m = masque(R, 128);
    let fin = [1e9, best[1], best[2] * 2, best[3] * 2];
    for (let s = best[1] - 0.02; s <= best[1] + 0.0201; s += 0.005) for (let ty = best[3] * 2 - 2; ty <= best[3] * 2 + 2.01; ty += 0.5) for (let tx = best[2] * 2 - 2; tx <= best[2] * 2 + 2.01; tx += 0.5) {
      const e = ecart(B, V, 128, m, s, tx, ty); if (e < fin[0]) fin = [e, s, tx, ty];
    }
    const [residu, s, tx, ty] = fin;
    if (residu > 10) throw erreur('Cette image ne se superpose pas au portrait : régénérez-la avec le même cadrage, le même fond et le même vêtement.');
    const c = document.createElement('canvas'); c.width = c.height = 512;
    const x = c.getContext('2d');
    x.drawImage(base, 0, 0, 512, 512);
    const K = 512 / 128, C = 256;
    x.setTransform(s, 0, 0, s, s * (tx * K - C) + C, s * (ty * K - C) + C);
    x.drawImage(image, decoupe[0], decoupe[1], cote, cote, 0, 0, 512, 512);
    const blob = await new Promise(ok => c.toBlob(ok, 'image/png'));
    const donnees = await new Promise((ok, ko) => { const l = new FileReader(); l.onload = () => ok(String(l.result).split(',')[1] || ''); l.onerror = () => ko(erreur('Lecture impossible.')); l.readAsDataURL(blob); });
    return {donnees, recalage: {dx: +(tx * K).toFixed(2), dy: +(ty * K).toFixed(2), echelle: +s.toFixed(4), residu: +residu.toFixed(2)}};
  }

  window.axiorhubVisage117 = {animer, recaler, actifs: () => [...actifs], VARIANTES, geometrie, deplacement, etapeBouche, ciblesImages};
})();
