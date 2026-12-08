/* AxiorHub 5.6.119 (lot C, C4) — zones d'un formulaire PDF sans champs remplissables.
   Aperçu par PDF.js embarqué (même copie que la visionneuse : aucun CDN) ; zones superposées, déplaçables à la souris ou au doigt ;
   le tableau reste la référence (lisible et modifiable sans script). Styles posés par CSSOM (la politique de sécurité refuse les
   attributs style dans le HTML) ; tout texte passe par textContent. « Valider ces zones » envoie le tableau en JSON (jeton CSRF). */
(function () {
  'use strict';
  var racine = document.getElementById('f119-zones');
  if (!racine) { return; }
  function meta(n) { var m = document.querySelector('meta[name="' + n + '"]'); return m ? m.getAttribute('content') : ''; }
  var prefix = meta('axiorhub-prefix'), csrf = meta('axiorhub-csrf');
  var pages = [];
  try { pages = JSON.parse(racine.getAttribute('data-pages') || '[]'); } catch (e) { pages = []; }
  var fid = racine.getAttribute('data-formulaire') || '';
  var apercu = document.getElementById('f119-apercu');
  var form = document.getElementById('f119-form');
  var etat = document.getElementById('f119-etat');
  var calques = {};   // page → {boite, echelle, hauteur}

  var tableau = form && form.querySelector('.f119-tableau');
  if (tableau) { tableau.style.maxWidth = '100%'; }
  /* mise en page des lignes de zones (CSSOM : la feuille v56119-formulaires.css reprend ces règles une fois réunie) */
  Array.prototype.slice.call(document.querySelectorAll('.f119-ligne')).forEach(function (l) {
    l.style.display = 'flex'; l.style.flexWrap = 'wrap'; l.style.gap = '8px 12px'; l.style.alignItems = 'flex-end';
    l.style.padding = '8px 0'; l.style.borderBottom = '1px solid #e2e8f0';
    Array.prototype.slice.call(l.querySelectorAll('.f119-champ')).forEach(function (c) {
      c.style.display = 'flex'; c.style.flexDirection = 'column'; c.style.gap = '2px'; c.style.margin = '0'; c.style.minWidth = '0';
    });
    Array.prototype.slice.call(l.querySelectorAll('input[type=number]')).forEach(function (i) { i.style.width = '6em'; });
    var lib = l.querySelector('input[name="label"]'); if (lib) { lib.style.width = '14em'; lib.style.maxWidth = '100%'; }
    var g = l.querySelector('.f119-garder'); if (g) { g.style.flexDirection = 'row'; g.style.alignItems = 'center'; g.style.flexBasis = '100%'; }
  });
  if (apercu) { apercu.style.maxWidth = '100%'; }

  function lignes() { return Array.prototype.slice.call(form.querySelectorAll('[data-f119-zone]')); }
  function val(tr, n) { var f = tr.querySelector('[name="' + n + '"]'); return f ? f.value : ''; }
  function nombre(tr, n) { return parseFloat(val(tr, n)) || 0; }

  /* ------------------------------------------------------------------ zones superposées */
  function poser(tr) {
    var id = tr.getAttribute('data-f119-zone'), c = calques[parseInt(val(tr, 'page'), 10)];
    var z = document.querySelector('[data-f119-calque="' + id + '"]');
    var garder = tr.querySelector('[name="garder"]');
    if (!c) { if (z) { z.remove(); } return; }
    if (!z) {
      z = document.createElement('div');
      z.setAttribute('data-f119-calque', id);
      z.setAttribute('role', 'button');
      z.setAttribute('tabindex', '0');
      z.setAttribute('aria-label', 'Zone ' + id + ' : déplacer avec la souris ou les flèches');
      z.className = 'f119-calque';
      z.style.position = 'absolute'; z.style.boxSizing = 'border-box'; z.style.cursor = 'move'; z.style.touchAction = 'none';
      var etiquette = document.createElement('span');
      etiquette.className = 'f119-etiquette';
      etiquette.style.position = 'absolute'; etiquette.style.left = '0'; etiquette.style.top = '-1.1em'; etiquette.style.fontSize = '11px';
      etiquette.style.whiteSpace = 'nowrap'; etiquette.style.pointerEvents = 'none';
      z.appendChild(etiquette);
      brancher(z, tr);
    }
    if (z.parentNode !== c.boite) { c.boite.appendChild(z); }
    var x0 = nombre(tr, 'x0'), y0 = nombre(tr, 'y0'), x1 = nombre(tr, 'x1'), y1 = nombre(tr, 'y1');
    z.style.left = (x0 * c.echelle) + 'px';
    z.style.top = ((c.hauteur - y1) * c.echelle) + 'px';
    z.style.width = Math.max(4, (x1 - x0) * c.echelle) + 'px';
    z.style.height = Math.max(4, (y1 - y0) * c.echelle) + 'px';
    var garde = !garder || garder.checked;
    z.style.border = '2px ' + (garde ? 'solid' : 'dashed') + ' ' + (val(tr, 'type') === 'case' ? '#b45309' : '#1d4ed8');
    z.style.background = garde ? 'rgba(29, 78, 216, 0.10)' : 'transparent';
    z.style.opacity = garde ? '1' : '0.5';
    z.firstChild.textContent = id + (val(tr, 'label') ? ' · ' + val(tr, 'label').slice(0, 40) : '');
    z.firstChild.style.fontSize = Math.max(8, Math.round(11 * Math.min(1, c.echelle))) + 'px';
  }

  function deplacer(tr, dx, dy) {
    ['x0', 'x1'].forEach(function (n) { var f = tr.querySelector('[name="' + n + '"]'); f.value = (nombre(tr, n) + dx).toFixed(1); });
    ['y0', 'y1'].forEach(function (n) { var f = tr.querySelector('[name="' + n + '"]'); f.value = (nombre(tr, n) + dy).toFixed(1); });
    poser(tr);
  }

  function brancher(z, tr) {
    var depart = null;
    z.addEventListener('pointerdown', function (ev) {
      var c = calques[parseInt(val(tr, 'page'), 10)];
      if (!c) { return; }
      depart = { x: ev.clientX, y: ev.clientY, echelle: c.echelle };
      z.setPointerCapture(ev.pointerId);
      ev.preventDefault();
    });
    z.addEventListener('pointermove', function (ev) {
      if (!depart) { return; }
      var dx = (ev.clientX - depart.x) / depart.echelle, dy = -(ev.clientY - depart.y) / depart.echelle;
      if (Math.abs(dx) < 0.5 && Math.abs(dy) < 0.5) { return; }
      depart.x = ev.clientX; depart.y = ev.clientY;
      deplacer(tr, dx, dy);
    });
    function fin() { depart = null; }
    z.addEventListener('pointerup', fin);
    z.addEventListener('pointercancel', fin);
    z.addEventListener('keydown', function (ev) {
      var pas = ev.shiftKey ? 5 : 1, d = { ArrowLeft: [-pas, 0], ArrowRight: [pas, 0], ArrowUp: [0, pas], ArrowDown: [0, -pas] }[ev.key];
      if (d) { deplacer(tr, d[0], d[1]); ev.preventDefault(); }
    });
  }

  if (form) {
    form.addEventListener('input', function (ev) { var tr = ev.target.closest('[data-f119-zone]'); if (tr) { poser(tr); } });
    form.addEventListener('change', function (ev) { var tr = ev.target.closest('[data-f119-zone]'); if (tr) { poser(tr); } });
  }

  /* ------------------------------------------------------------------ aperçu PDF.js */
  function versionne(nom) {
    var lien = document.querySelector('link[href*="/static/"]'), v = lien ? /[?&]v=([^&]+)/.exec(lien.href) : null;
    return prefix + '/static/' + nom + (v ? '?v=' + v[1] : '');
  }
  function chargerPdf() {
    return new Promise(function (ok, ko) {
      if (window.pdfjsLib) { ok(window.pdfjsLib); return; }
      var s = document.createElement('script'); s.src = versionne('pdfjs5682.js');
      s.onload = function () { window.pdfjsLib.GlobalWorkerOptions.workerSrc = versionne('pdf.worker5682.js'); ok(window.pdfjsLib); };
      s.onerror = ko; document.head.appendChild(s);
    });
  }
  function rendre() {
    if (!apercu || !pages.length) { return; }
    chargerPdf().then(function (lib) {
      return lib.getDocument({ url: prefix + '/api440/m5683/formulaire/vierge?formulaire=' + encodeURIComponent(fid), withCredentials: true }).promise;
    }).then(function (doc) {
      var largeur = Math.max(260, Math.min(apercu.clientWidth || 800, 900));
      var suite = Promise.resolve();
      pages.forEach(function (p) {
        suite = suite.then(function () { return doc.getPage(p.numero); }).then(function (page) {
          var echelle = largeur / p.largeur, vue = page.getViewport({ scale: echelle });
          var boite = document.createElement('div');
          boite.className = 'f119-page';
          boite.setAttribute('data-f119-page', String(p.numero));
          boite.style.position = 'relative'; boite.style.width = vue.width + 'px'; boite.style.height = vue.height + 'px';
          boite.style.maxWidth = '100%'; boite.style.margin = '0 0 16px'; boite.style.border = '1px solid #cbd5e1'; boite.style.background = '#fff';
          var toile = document.createElement('canvas');
          toile.width = Math.round(vue.width); toile.height = Math.round(vue.height);
          toile.style.display = 'block'; toile.style.width = vue.width + 'px'; toile.style.height = vue.height + 'px';
          boite.appendChild(toile);
          apercu.appendChild(boite);
          calques[p.numero] = { boite: boite, echelle: echelle, hauteur: p.hauteur };
          return page.render({ canvasContext: toile.getContext('2d'), viewport: vue }).promise;
        });
      });
      return suite;
    }).then(function () {
      lignes().forEach(poser);
      apercu.setAttribute('data-f119-pret', '1');
    }).catch(function () {
      if (etat) { etat.textContent = 'Aperçu indisponible : ajustez les zones dans le tableau.'; }
      apercu.setAttribute('data-f119-pret', '0');
    });
  }

  /* ------------------------------------------------------------------ validation */
  if (form) {
    form.addEventListener('submit', function (ev) {
      ev.preventDefault();
      var zones = lignes().filter(function (tr) { var g = tr.querySelector('[name="garder"]'); return !g || g.checked; }).map(function (tr) {
        return { page: parseInt(val(tr, 'page'), 10), type: val(tr, 'type'), label: val(tr, 'label'), cle: val(tr, 'cle'),
                 rect: [nombre(tr, 'x0'), nombre(tr, 'y0'), nombre(tr, 'x1'), nombre(tr, 'y1')] };
      });
      var statut = form.querySelector('.m5-status'), bouton = form.querySelector('button[type=submit]');
      if (bouton) { bouton.disabled = true; }
      statut.textContent = 'Enregistrement…';
      fetch(prefix + '/api440/m5683/formulaire/zones', { method: 'POST', credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf, Accept: 'application/json' },
        body: JSON.stringify({ formulaire: fid, zones: zones }) }).then(function (r) {
        return r.json().catch(function () { return {}; }).then(function (d) { return { ok: r.ok, d: d || {} }; });
      }).then(function (res) {
        statut.textContent = res.d.message || (res.ok ? 'Zones validées.' : 'Refusé.');
        statut.classList.toggle('bad', !res.ok);
        if (res.ok) { racine.setAttribute('data-f119-valide', '1'); }
      }, function () { statut.textContent = 'Connexion au serveur impossible : réessayez.'; statut.classList.add('bad'); })
        .then(function () { if (bouton) { bouton.disabled = false; } });
    });
  }
  rendre();
}());
