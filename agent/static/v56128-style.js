/* AxiorHub 5.6.128 (P13, D4) — « Mise en forme du cabinet » : envoyer le document de référence (.docx) pour en tirer le style, ou retirer
   le style validé. La validation passe par le formulaire commun (data-api … /valider). Seule la mise en forme du document est lue au serveur. */
(function () {
  'use strict';
  function meta(n) { var x = document.querySelector('meta[name="' + n + '"]'); return x ? x.getAttribute('content') || '' : ''; }
  document.addEventListener('click', function (ev) {
    var b = ev.target.closest && ev.target.closest('[data-st128]');
    if (!b) return;
    var statut = document.querySelector('[data-st128-statut]'), quoi = b.getAttribute('data-st128');
    var opts = { method: 'POST', credentials: 'same-origin', headers: { 'X-CSRF-Token': meta('axiorhub-csrf') } };
    if (quoi === 'extraire') {
      var f = (document.querySelector('[data-st128-fichier]').files || [])[0];
      if (!f) { if (statut) statut.textContent = 'Choisissez un document Word (.docx).'; return; }
      opts.headers['Content-Type'] = 'application/octet-stream';
      opts.headers['X-Nom-Fichier'] = encodeURIComponent(f.name);
      opts.body = f;
    } else {
      opts.headers['Content-Type'] = 'application/json';
      opts.body = '{}';
    }
    b.disabled = true;
    if (statut) statut.textContent = 'Envoi en cours…';
    fetch(meta('axiorhub-prefix') + '/api440/m56128/style/' + quoi, opts)
      .then(function (r) { return r.json(); })
      .then(function (d) { if (statut) statut.textContent = d.message || ''; if (!d.error) setTimeout(function () { window.location.reload(); }, 800); })
      .catch(function () { if (statut) statut.textContent = 'Envoi impossible.'; })
      .then(function () { b.disabled = false; });
  });
})();
