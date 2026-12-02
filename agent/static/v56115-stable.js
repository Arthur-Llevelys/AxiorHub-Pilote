/* AxiorHub 5.6.115 (C3) : Aujourd'hui ne bouge jamais seule.
   Outil commun des scripts de la page (v530.js, v5689-navigation.js, v5695-aujourdhui.js, v5696-accueil.js) :
   - remplacer(zone, html) : la zone n'est remplacée que si son contenu a changé, jamais pendant une saisie (champ en cours de saisie dans
     la page, focus dans la zone, champ modifié et pas encore enregistré) ; les volets (<details>) gardent leur état ouvert ou fermé, la
     position de la fenêtre (window.scrollY) et celle des blocs à défilement propre sont rétablies ; si la zone est au-dessus de ce que la
     personne regarde, la page est recalée de la différence de hauteur (ce qu'elle lit ne bouge pas).
   - sansBouger(zone, fn) : même conservation autour d'un remplacement fait par un autre script (encadré « Actuellement »).
   - recharger(delai) : rechargement complet quand il est inévitable ; la position et les volets ouverts sont rétablis après le chargement.
   HTML reçu : construit et échappé par le serveur, comme avant. Aucun script en ligne, aucun style injecté (CSP). */
(function (racine) {
  'use strict';
  if (racine.AX115stable) return;
  var doc = racine.document;
  var CLE = 'ax115-position';

  function editable(n) {
    if (!n || n === doc.body || n === doc.documentElement) return false;
    if (n.isContentEditable) return true;
    var t = String(n.tagName || '').toLowerCase();
    if (t === 'textarea' || t === 'select') return true;
    return t === 'input' && !/^(button|submit|reset|checkbox|radio|hidden|image|file|range|color)$/i.test(n.type || '');
  }
  function modifie(zone) {
    return Array.prototype.some.call(zone.querySelectorAll('input, textarea, select'), function (c) {
      if (/^(hidden|button|submit|reset|image|file)$/i.test(c.type || '')) return false;
      if (c.type === 'checkbox' || c.type === 'radio') return c.checked !== c.defaultChecked;
      if (String(c.tagName).toLowerCase() === 'select') return Array.prototype.some.call(c.options, function (o) { return o.selected !== o.defaultSelected; });
      return c.value !== c.defaultValue;
    });
  }
  /* Saisie en cours : un champ de la page a le focus, ou la zone a le focus (clavier), ou un de ses champs a été modifié sans être enregistré. */
  function saisieEnCours(zone) {
    var a = doc.activeElement;
    if (editable(a)) return true;
    if (zone && a && a !== zone && zone.contains(a)) return true;
    return !!(zone && modifie(zone));
  }

  function cleDetails(d, i) {
    if (d.id) return '#' + d.id;
    var attr = d.getAttribute('data-pli') || d.getAttribute('data-bloc') || '';
    if (attr) return 'p:' + attr;
    var s = d.querySelector('summary');
    var texte = s ? s.textContent.replace(/[0-9]+/g, '').replace(/\s+/g, ' ').trim().slice(0, 80) : '';
    return 'c:' + String(d.className || '') + ':' + (texte || i);
  }
  function etatsDetails(racineNoeud) {
    var etats = {};
    Array.prototype.forEach.call(racineNoeud.querySelectorAll('details'), function (d, i) { etats[cleDetails(d, i)] = d.open; });
    return etats;
  }
  function rendreDetails(racineNoeud, etats) {
    Array.prototype.forEach.call(racineNoeud.querySelectorAll('details'), function (d, i) {
      var k = cleDetails(d, i);
      if (Object.prototype.hasOwnProperty.call(etats, k) && d.open !== etats[k]) d.open = etats[k];
    });
  }
  function defilable(n) {
    if (!n || n.nodeType !== 1 || n === doc.body || n === doc.documentElement) return false;
    var s = racine.getComputedStyle(n);
    return /(auto|scroll)/.test(s.overflowY) && n.scrollHeight > n.clientHeight + 1;
  }
  /* Conteneurs qui défilent autour de la zone (blocs à hauteur bornée), du plus proche au plus lointain, puis la fenêtre. */
  function conteneurs(zone) {
    var out = [], n = zone && zone.parentNode;
    while (n && n.nodeType === 1) { if (defilable(n)) out.push(n); n = n.parentNode; }
    return out;
  }
  function photo(zone) {
    var rect = zone.getBoundingClientRect();
    return {
      x: racine.scrollX, y: racine.scrollY, haut: zone.offsetHeight, dessus: rect.bottom <= 0, propre: zone.scrollTop,
      details: etatsDetails(zone),
      cadres: conteneurs(zone).map(function (c) {
        var r = c.getBoundingClientRect();
        return { noeud: c, top: c.scrollTop, dessus: rect.bottom <= r.top };
      })
    };
  }
  function retablir(zone, avant) {
    rendreDetails(zone, avant.details);
    var delta = zone.offsetHeight - avant.haut;
    zone.scrollTop = avant.propre;
    avant.cadres.forEach(function (c) { c.noeud.scrollTop = c.top + (c.dessus ? delta : 0); });
    var y = avant.y + (avant.dessus ? delta : 0);
    if (racine.scrollY !== y || racine.scrollX !== avant.x) racine.scrollTo(avant.x, Math.max(0, y));
  }
  function sansBouger(zone, fn) {
    if (!zone) return fn();
    var avant = photo(zone);
    var r = fn();
    retablir(zone, avant);
    return r;
  }
  function texteDe(contenu) {
    if (typeof contenu === 'string') return contenu;
    var boite = doc.createElement('div');
    boite.appendChild(contenu.cloneNode(true));
    return boite.innerHTML;
  }
  /* Rend true si la zone a été remplacée, false si rien n'a changé ou si une saisie est en cours (la zone sera relue au cycle suivant).
     options.auto : relecture périodique (toute saisie dans la page la diffère) ; sinon, relecture qui suit une action de la personne : seul
     le focus dans la zone elle-même la diffère (le bouton cliqué n'est pas retiré sous le clavier). options.forcer : sans aucune attente. */
  function remplacer(zone, contenu, options) {
    if (!zone || contenu === null || contenu === undefined) return false;
    var o = options || {};
    var texte = texteDe(contenu);
    if (zone.__ax115 === texte || zone.innerHTML === texte) { zone.__ax115 = texte; return false; }
    var a = doc.activeElement;
    if (!o.forcer && (o.auto ? saisieEnCours(zone) : (a && a !== zone && zone.contains(a)))) return false;
    sansBouger(zone, function () {
      if (typeof contenu === 'string') zone.innerHTML = contenu;     /* HTML construit et échappé par le serveur */
      else zone.replaceChildren(contenu);
    });
    zone.__ax115 = texte;
    return true;
  }

  /* ------------------------------------------------------------ rechargement complet : position et volets rétablis après le chargement */
  function cheminPage() { return racine.location.pathname + racine.location.search; }
  function blocsDefilables() {
    var out = {};
    Array.prototype.forEach.call(doc.querySelectorAll('#c530 *'), function (n, i) {
      if (n.scrollTop > 0 && defilable(n)) out[n.id ? '#' + n.id : 'i:' + String(n.className || '') + ':' + i] = n.scrollTop;
    });
    return out;
  }
  function recharger(delai) {
    try {
      racine.sessionStorage.setItem(CLE, JSON.stringify({ chemin: cheminPage(), y: racine.scrollY, x: racine.scrollX, t: Date.now(),
        details: etatsDetails(doc), blocs: blocsDefilables() }));
    } catch (e) { /* stockage refusé : la page se recharge sans rétablir la position */ }
    racine.setTimeout(function () { racine.location.reload(); }, delai || 0);
  }
  function rappeler() {
    var v = null;
    try { v = JSON.parse(racine.sessionStorage.getItem(CLE) || 'null'); racine.sessionStorage.removeItem(CLE); } catch (e) { v = null; }
    if (!v || v.chemin !== cheminPage() || Date.now() - (v.t || 0) > 30000) return;
    var pose = null;
    var poser = function () {
      if (pose !== null && Math.abs(racine.scrollY - pose) > 2) return;   /* la personne a défilé entre-temps : on ne la ramène pas */
      if (pose === null) rendreDetails(doc, v.details || {});
      var tous = doc.querySelectorAll('#c530 *');
      Object.keys(v.blocs || {}).forEach(function (k) {
        var n = null;
        if (k.charAt(0) === '#') n = doc.getElementById(k.slice(1));
        else { var m = /^i:.*:(\d+)$/.exec(k); n = m ? tous[parseInt(m[1], 10)] : null; }
        if (n) n.scrollTop = v.blocs[k];
      });
      racine.scrollTo(v.x || 0, v.y || 0);
      pose = racine.scrollY;
    };
    poser();
    racine.setTimeout(poser, 400);      /* blocs différés (aujourdhui56101) chargés juste après l'affichage */
    racine.setTimeout(poser, 1200);
  }
  if (doc.readyState === 'complete') rappeler(); else racine.addEventListener('load', rappeler);

  /* ------------------------------------------------------------ 5.6.115 (E3) : hauteur de la page Aujourd'hui = la fenêtre moins ce qui la précède */
  function caler() {
    var page = doc.querySelector('#ws-main > #c530.f100');
    if (!page) return;
    var main = doc.getElementById('ws-main'), s = racine.getComputedStyle(main);
    var dessus = page.getBoundingClientRect().top + racine.scrollY + (parseFloat(s.paddingBottom) || 0) + (parseFloat(s.borderBottomWidth) || 0);
    var valeur = Math.max(0, Math.round(dessus)) + 'px';
    if (page.style.getPropertyValue('--a115-dessus') !== valeur) page.style.setProperty('--a115-dessus', valeur);   /* CSSOM : permis par la CSP */
  }
  caler();
  doc.addEventListener('DOMContentLoaded', caler);
  racine.addEventListener('load', caler);
  racine.addEventListener('resize', caler);

  racine.AX115stable = { remplacer: remplacer, sansBouger: sansBouger, saisieEnCours: saisieEnCours, recharger: recharger };
})(typeof window !== 'undefined' ? window : globalThis);
