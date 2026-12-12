/* 5.6.120 (lot CX) : cartes « Agenda Nextcloud », « Assistant Google », « Assistant Microsoft » de Paramètres › Connexions.
   Une étape par écran : chaque action renvoie la carte recalculée par le serveur (aucun secret dans la page). Nextcloud : page de connexion
   ouverte dans un nouvel onglet, sondage toutes les deux secondes. Boutons « Copier » sans dépendance. */
(function () {
  'use strict';
  var meta = function (n) { var m = document.querySelector('meta[name="' + n + '"]'); return m ? m.getAttribute('content') : ''; };
  var prefix = meta('axiorhub-prefix') || '', csrf = meta('axiorhub-csrf');
  if (window.__cx120) { return; }
  window.__cx120 = true;

  function post(route, body, base) {
    return fetch(prefix + (base || '/api440/m56120/connexions/') + route, { method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }, body: JSON.stringify(body || {}) })
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (j) { if (!r.ok) { var x = new Error(j.message || j.error || ('HTTP ' + r.status)); x.code = j.error; throw x; } return j; }); });
  }
  function zoneDe(el) { return el.closest('[data-cx-zone]'); }
  function dire(zone, texte, ok) {
    var r = zone && zone.querySelector('.cx120-retour');
    if (!r) { return; }
    r.textContent = texte || '';
    r.setAttribute('data-cx-resultat', ok === true ? 'ok' : (ok === false ? 'echec' : ''));
  }
  function remplacer(zone, html) {
    var c = zone.querySelector('.cx120-corps');
    if (c && typeof html === 'string') { c.innerHTML = html; }
  }
  function champs(form) {
    var out = {};
    if (!form) { return out; }
    Array.prototype.forEach.call(form.querySelectorAll('input, select, textarea'), function (el) {
      if (!el.name || el.readOnly && el.tagName === 'TEXTAREA') { return; }
      if (el.type === 'checkbox') {
        if (el.name === 'urls' || el.name === 'capacites') { out[el.name] = out[el.name] || []; if (el.checked) { out[el.name].push(el.value); } }
        else { out[el.name] = el.checked; }
      } else if (el.type === 'radio') { if (el.checked) { out[el.name] = el.value; } }
      else { out[el.name] = el.value; }
    });
    return out;
  }
  function ouvrir(url) { var w = window.open(url, '_blank', 'noopener'); return w; }

  var sondage = null;
  function sonder(zone, flux, n) {
    if (sondage) { clearTimeout(sondage); }
    sondage = setTimeout(function () {
      sondage = null;
      post('nextcloud/sonder', { flux: flux }).then(function (out) {
        if (out.etat === 'termine') { remplacer(zone, out.html); dire(zone, 'Nextcloud connecté : cochez les agendas à utiliser.', true); return; }
        dire(zone, 'En attente de votre accord dans la page de Nextcloud…');
        if (n < 600) { sonder(zone, flux, n + 1); }
      }).catch(function (err) { dire(zone, err.message, false); });
    }, 2000);
  }

  function apres(zone, route, out, bouton) {
    if (out && typeof out.html === 'string') { remplacer(zone, out.html); }
    if (route === 'nextcloud/chercher') {
      var f = bouton.closest('form');
      f.querySelector('input[name=base]').value = out.base;
      var b = f.querySelector('[data-cx="nextcloud/demarrer"]');
      if (b) { b.hidden = false; b.focus(); }
      dire(zone, out.message, true);
      return;
    }
    if (route === 'nextcloud/demarrer') { ouvrir(out.login); dire(zone, 'Page de Nextcloud ouverte : connectez-vous et accordez l’accès.'); sonder(zone, out.flux, 0); return; }
    if (route === 'microsoft/appareil') {
      dire(zone, 'Code à saisir : ' + out.code + ' sur ' + out.adresse + ' — puis cliquez « Vérifier la connexion ».');
      var suivre = function () {
        post('appareil/sonder', { flux: out.flux }, '/api440/m56103/microsoft/').then(function (s) {
          if (s.etat === 'en_attente') { setTimeout(suivre, Math.max(5, s.intervalle || out.intervalle || 5) * 1000); }
          else { dire(zone, s.message || '', s.etat === 'accepte'); }
        }).catch(function (err) { dire(zone, err.message, false); });
      };
      setTimeout(suivre, Math.max(5, out.intervalle || 5) * 1000);
      return;
    }
    if (out && out.url && /connecter$|accepter$/.test(route)) { ouvrir(out.url); dire(zone, 'Page de connexion ouverte dans un nouvel onglet. Revenez ici ensuite.'); return; }
    if (out && out.message) { dire(zone, out.message, out.ok !== false); }
    else if (route.slice(-6) === '/etape') { dire(zone, ''); }
  }

  document.addEventListener('click', function (ev) {
    var copier = ev.target.closest('[data-cx-copier]');
    if (copier) {
      var code = copier.parentElement.querySelector('code');
      if (code && navigator.clipboard) { navigator.clipboard.writeText(code.textContent).then(function () { copier.textContent = 'Copié'; setTimeout(function () { copier.textContent = 'Copier'; }, 1500); }, function () {}); }
      return;
    }
    var b = ev.target.closest('[data-cx]');
    if (!b) { return; }
    var zone = zoneDe(b);
    if (!zone) { return; }
    var route = b.getAttribute('data-cx'), form = b.closest('form') || zone.querySelector('form.cx120-etape'), corps = {};
    var donnees = champs(form);
    if (/\/(etape|voir)$/.test(route)) { corps = { etape: b.getAttribute('data-cx-etape') || '', donnees: donnees }; }
    else if (/^poste\//.test(route)) { corps = { demande: b.getAttribute('data-cx-demande') || '' }; }
    else {
      corps = donnees;
      var compte = b.closest('[data-cx-compte]');
      if (compte) { corps.compte = compte.getAttribute('data-cx-compte'); }
    }
    b.disabled = true;
    dire(zone, 'Un instant…');
    post(route, corps).then(function (out) { apres(zone, route, out, b); })
      .catch(function (err) { dire(zone, err.message, false); })
      .then(function () { b.disabled = false; });
  });

  document.addEventListener('submit', function (ev) {   // formulaires des cartes : jamais envoyés par la touche Entrée (les boutons portent l'action)
    if (ev.target.closest('[data-cx-zone]')) { ev.preventDefault(); }
  });

  document.addEventListener('change', function (ev) {
    var c = ev.target.closest('[data-cx-reglage]');
    if (!c) { return; }
    var zone = zoneDe(c);
    post(c.getAttribute('data-cx-reglage'), { actif: c.checked }).then(function (out) { remplacer(zone, out.html); dire(zone, out.actif ? 'Mode accompagné activé.' : 'Mode accompagné désactivé.', true); })
      .catch(function (err) { c.checked = !c.checked; dire(zone, err.message, false); });
  });
})();
