/* AxiorHub 5.6.113 (lot 12) — carte « Ordalie » de la page « Navigateur supervisé ».
   29/11 : une instruction explicite part directement (réglage « Confirmer avant chaque envoi » désactivé par défaut) ; la trace de ce qui
   est parti (texte exact, pièces, heure, conversation Ordalie) est affichée avec la réponse ; « Se connecter dans une fenêtre normale »
   (Google refuse les connexions dans un navigateur piloté ; la connexion par adresse e-mail dans la fenêtre pilotée marche aussi).
   Préparer une demande (rien ne part), voir la liste EXACTE de ce qui part (texte tel qu'il sera envoyé, pièces), « Autoriser l'envoi » ou
   « Refuser » ; suivre la séance (la fenêtre du navigateur et le panneau de suivi au-dessus : prendre la main, reprendre, arrêter) ; lire la
   réponse, ses sources (liens Légifrance quand l'article est connu), le document rangé et la comparaison. Tout texte par textContent ; un
   lien n'est créé que pour une adresse https ; aucun style en ligne.
   29/11 (essai réel) : état de la mission en cours en haut de la carte (v56113-ordalie-agent.js, partagé avec la fenêtre de l'agent) ;
   chaque demande montre tous ses documents, les étapes d'Ordalie repliées (hors réponse), « Récupérer la dernière réponse d'Ordalie » ;
   « Nouvelle conversation Ordalie » ; une demande faite pendant une autre mission attend son tour (file).
   5.6.113 (refonte de la page) : plus de formulaire propre à Ordalie (le champ unique de la page envoie par la même route) ; les demandes
   « à autoriser » s'affichent au-dessus du champ ([data-o113-a-autoriser]) ; les autres dans « Tout l'historique » ([data-o113-demandes]),
   ouvert sur la demande quand l'adresse la désigne (?ordalie=). */
(function () {
  'use strict';
  var source = document.querySelector('script[data-o113-config]');
  if (!source) return;
  var cfg;
  try { cfg = JSON.parse(source.textContent || '{}'); } catch (e) { return; }
  var M = cfg.messages || {};
  function T(k, v) {
    var s = M['ord.' + k];
    if (s === undefined || s === null) s = k;
    return v ? String(s).replace(/\{(\w+)\}/g, function (x, n) { return v[n] !== undefined && v[n] !== null ? v[n] : x; }) : String(s);
  }
  var csrf = (document.querySelector('meta[name="axiorhub-csrf"]') || {}).content || '';
  var zone = document.querySelector('[data-o113-demandes]'), zoneAutoriser = document.querySelector('[data-o113-a-autoriser]') || zone;
  if (!zone) return;
  function el(tag, cls, text) { var n = document.createElement(tag); if (cls) n.className = cls; if (text !== undefined) n.textContent = text; return n; }
  function cle() {
    var t = new Uint8Array(16); window.crypto.getRandomValues(t);
    return 'o113-' + Array.prototype.map.call(t, function (o) { return ('0' + o.toString(16)).slice(-2); }).join('');
  }
  function lire(r) { return r.json().catch(function () { return {}; }).then(function (d) { if (!r.ok || d.error) throw new Error(d.message || ('HTTP ' + r.status)); return d; }); }
  function get(route) { return fetch(cfg.api + route, { credentials: 'same-origin', cache: 'no-store' }).then(lire); }
  function post(route, corps) {
    return fetch(cfg.api + route, { method: 'POST', credentials: 'same-origin', cache: 'no-store', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf },
      body: JSON.stringify(Object.assign({ cle: cle() }, corps)) }).then(lire);
  }
  var statut = el('p', 'o113-statut'); statut.setAttribute('role', 'status'); statut.setAttribute('aria-live', 'polite');
  zoneAutoriser.parentNode.insertBefore(statut, zoneAutoriser);
  function dire(t, erreur) { statut.textContent = t || ''; if (erreur) statut.setAttribute('data-erreur', '1'); else statut.removeAttribute('data-erreur'); }
  function lien(texte, url) {
    if (!/^https:\/\//.test(url || '')) return el('span', '', texte);
    var a = el('a', '', texte || url); a.href = url; a.target = '_blank'; a.rel = 'noopener noreferrer'; return a;
  }
  function octets(n) { return n > 1e6 ? (n / 1e6).toFixed(1) + ' Mo' : Math.max(1, Math.round(n / 1024)) + ' Ko'; }

  function carte(d) {
    var c = el('article', 'o113-demande'); c.id = 'o113-d' + d.id; c.setAttribute('data-etat', d.etat);
    var h = el('h3', '', T('genre.' + d.genre) + ' · ' + (d.message || d.etat)); c.appendChild(h);
    c.appendChild(el('p', 'o113-question', d.question));
    if (d.etat === 'a_autoriser') {
      var envoi = el('section', 'o113-envoi'); envoi.setAttribute('aria-label', T('envoi.titre'));
      envoi.appendChild(el('h4', '', T('envoi.titre')));
      envoi.appendChild(el('p', 'ax-muted', T('envoi.destination', { destination: d.envoi.destination }) + (d.envoi.projet ? ' · ' + T('envoi.projet', { projet: d.envoi.projet }) : '')));
      envoi.appendChild(el('p', 'o113-libelle', T('envoi.texte')));
      envoi.appendChild(el('pre', 'o113-texte', d.envoi.texte));
      envoi.appendChild(el('p', 'ax-muted', d.envoi.pseudonymise ? T('envoi.pseudonymise', { n: d.envoi.remplacements }) : T('envoi.non_pseudonymise')));
      if (d.envoi.pieces.length) {
        envoi.appendChild(el('p', 'o113-libelle', T('envoi.pieces', { n: d.envoi.pieces.length })));
        var ul = el('ul', 'o113-pieces');
        d.envoi.pieces.forEach(function (p) { ul.appendChild(el('li', '', p.nom + ' (' + octets(p.taille) + ')')); });
        envoi.appendChild(ul);
      } else envoi.appendChild(el('p', 'ax-muted', T('envoi.sans_pieces')));
      var oui = el('button', 'ax-btn', T('autoriser')), non = el('button', 'ax-btn ghost', T('refuser'));
      oui.type = non.type = 'button';
      [['autoriser', oui], ['refuser', non]].forEach(function (x) {
        x[1].addEventListener('click', function () {
          oui.disabled = non.disabled = true;
          post('autoriser', { id: d.id, choix: x[0] }).then(function (r) { dire(r.message); dernier = ''; rafraichir(); document.dispatchEvent(new CustomEvent('ax113:seance')); }, function (e) { oui.disabled = non.disabled = false; dire(e.message, true); });
        });
      });
      envoi.appendChild(oui); envoi.appendChild(non);
      c.appendChild(envoi);
    }
    if (d.trace && d.trace.heure) {
      var tr = el('section', 'o113-trace'); tr.setAttribute('aria-label', T('trace.titre'));
      tr.appendChild(el('h4', '', T('trace.titre')));
      tr.appendChild(el('p', 'ax-muted', T('trace.ligne', { heure: String(d.trace.heure).slice(0, 16).replace('T', ' '), pieces: (d.trace.pieces || []).length,
        conversation: d.trace.conversation || '—' }) + (d.trace.pseudonymise ? ' · ' + T('agent.pseudo').trim() : '')));
      tr.appendChild(el('pre', 'o113-texte', d.trace.texte || ''));
      if ((d.trace.pieces || []).length) { var up = el('ul', 'o113-pieces'); d.trace.pieces.forEach(function (n) { up.appendChild(el('li', '', n)); }); tr.appendChild(up); }
      c.appendChild(tr);
    }
    if (d.reponse) {
      c.appendChild(el('h4', '', T('reponse.titre')));
      c.appendChild(el('div', 'o113-reponse', d.reponse));
    }
    if (d.sources && d.sources.length) {
      c.appendChild(el('h4', '', T('sources.titre')));
      var ol = el('ol', 'o113-sources');
      d.sources.forEach(function (s) { var li = el('li'); li.appendChild(lien(s.texte, s.url)); if (s.etat) li.appendChild(el('span', 'o113-vigueur', ' · ' + s.etat)); ol.appendChild(li); });
      c.appendChild(ol);
    }
    var docs = (d.documents && d.documents.length) ? d.documents : ((d.document && d.document.chemin) ? [d.document] : []);
    if (docs.length && window.AX113documents) window.AX113documents(docs, d.id, c);   // nom, emplacement, « Ouvrir », « Afficher dans le dossier »
    else docs.forEach(function (x) { c.appendChild(el('p', 'o113-document', T('document.range', { chemin: x.chemin }) + (x.ordalie ? ' · ' + T('document.ordalie', { meta: x.ordalie }) : ''))); });
    if (d.etapes && d.etapes.length) {
      var det = el('details', 'o113-etapes'); det.appendChild(el('summary', '', T('etapes.titre')));
      var ue = el('ul'); d.etapes.forEach(function (t) { ue.appendChild(el('li', '', t)); }); det.appendChild(ue); c.appendChild(det);
    }
    if (d.motif_message && ['echec', 'arretee', 'a_reprendre', 'partielle'].indexOf(d.etat) >= 0) c.appendChild(el('p', 'ax-muted', d.motif_message));
    if (d.recuperable) {
      var rec = el('button', 'ax-btn ghost', T('recuperer')); rec.type = 'button';
      rec.addEventListener('click', function () {
        rec.disabled = true;
        post('recuperer', { id: d.id }).then(function (r) { dire(r.etat === 'a_lancer' ? r.message : T('recuperation.lancee')); dernier = ''; rafraichir(); },
          function (e) { rec.disabled = false; dire(e.message, true); });
      });
      c.appendChild(rec);
    }
    if (d.comparaison) {
      var x; try { x = JSON.parse(d.comparaison); } catch (e) { x = null; }
      if (x) {
        var cmp = el('section', 'o113-comparaison'); cmp.setAttribute('aria-label', T('comparaison.titre'));
        cmp.appendChild(el('h4', '', T('comparaison.titre')));
        var grille = el('div', 'o113-cote');
        [['axiorhub', x.axiorhub], ['ordalie', x.ordalie]].forEach(function (p) { var b = el('div', 'o113-colonne'); b.appendChild(el('h5', '', T('comparaison.' + p[0]))); b.appendChild(el('div', 'o113-reponse', p[1] || '')); grille.appendChild(b); });
        cmp.appendChild(grille);
        [['accords', x.accords], ['divergences', x.divergences]].forEach(function (p) {
          cmp.appendChild(el('h5', '', T('comparaison.' + p[0])));
          var u = el('ul'); (p[1] || []).forEach(function (t) { u.appendChild(el('li', '', t)); }); cmp.appendChild(u);
        });
        if (x.synthese) cmp.appendChild(el('p', '', x.synthese));
        c.appendChild(cmp);
      }
    }
    return c;
  }
  var dernier = '';
  function rafraichir() {
    return get('etat').then(function (r) {
      var cle2 = JSON.stringify(r.demandes);
      if (cle2 !== dernier) {
        dernier = cle2;
        zone.textContent = '';
        if (zoneAutoriser !== zone) zoneAutoriser.textContent = '';
        r.demandes.forEach(function (d) { (d.etat === 'a_autoriser' ? zoneAutoriser : zone).appendChild(carte(d)); });
        if (cfg.demande) {
          var cible = document.getElementById('o113-d' + cfg.demande);
          if (cible) {
            var pli = cible.closest('details'); if (pli) pli.open = true;   // « Tout l'historique » ouvert sur la demande désignée
            cible.scrollIntoView({ block: 'center' }); cfg.demande = '';
          }
        }
      }
    }).catch(function (e) { dire(e.message, true); });
  }
  document.addEventListener('ax113:rafraichir', function () { dernier = ''; rafraichir(); });   // envoi depuis le champ unique de la page
  rafraichir();
  setInterval(function () { if (!document.hidden) rafraichir(); }, 3000);
})();
