/* AxiorHub 5.6.127 (lot MC, Sieve et absence) — Paramètres › Courriels : programmer ou retirer le message d'absence, ajouter une règle de tri,
   mode texte (administrateur : lire le script actif, vérifier et enregistrer). Tout est vérifié par le serveur avant d'être écrit. */
(function () {
  'use strict';
  var zone = document.querySelector('[data-sieve127-zone]');
  if (!zone) return;
  function meta(n) { var m = document.querySelector('meta[name="' + n + '"]'); return m ? m.getAttribute('content') || '' : ''; }
  var prefix = meta('axiorhub-prefix'), csrf = meta('axiorhub-csrf');
  var statut = zone.querySelector('[data-sieve127-statut]');
  function dire(t) { if (statut) statut.textContent = t; }
  function appel(route, corps) {
    var opts = corps === undefined ? { credentials: 'same-origin', cache: 'no-store', headers: { 'Accept': 'application/json' } } :
      { method: 'POST', credentials: 'same-origin', cache: 'no-store', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf, 'Accept': 'application/json' },
        body: JSON.stringify(corps) };
    return fetch(prefix + '/api440/m56127/sieve/' + route, opts)
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (j) { if (!r.ok) throw new Error(j.message || 'Action non confirmée.'); return j; }); });
  }
  function champs(form) {
    var out = {};
    Array.prototype.forEach.call(form.elements, function (x) {
      if (!x.name) return;
      if (x.type === 'checkbox') { if (x.checked) out[x.name] = 'on'; } else out[x.name] = x.value;
    });
    return out;
  }
  function fin(j) { dire(j.message || 'Enregistré.'); window.setTimeout(function () { window.location.reload(); }, 1200); }
  zone.addEventListener('submit', function (ev) {
    var f = ev.target;
    var route = f.hasAttribute('data-sieve127-absence') ? 'absence' : f.hasAttribute('data-sieve127-regle') ? 'regle' : f.hasAttribute('data-sieve127-texte') ? 'texte' : '';
    if (!route) return;
    ev.preventDefault();
    dire('Vérification par le serveur…');
    appel(route, champs(f)).then(fin).catch(function (e) { dire(e.message); });
  });
  zone.addEventListener('click', function (ev) {
    var b = ev.target.closest('[data-sieve127]');
    if (!b) return;
    var action = b.getAttribute('data-sieve127');
    if (action === 'retirer_absence') {
      dire('Retrait…');
      appel('retirer_absence', {}).then(fin).catch(function (e) { dire(e.message); });
    } else if (action === 'charger') {
      appel('script').then(function (j) {
        var f = zone.querySelector('[data-sieve127-texte]');
        f.querySelector('[name=nom]').value = j.nom || 'axiorhub';
        f.querySelector('[name=script]').value = j.script || '';
        dire(j.nom ? 'Script actif « ' + j.nom + ' » chargé.' : 'Aucun script actif sur le serveur.');
      }).catch(function (e) { dire(e.message); });
    }
  });
})();
