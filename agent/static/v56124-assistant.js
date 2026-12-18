/* AxiorHub 5.6.124 (lots 1 et 2) — cartes « M'appeler » et « Pilotage de l'ordinateur » (Paramètres › Voix).
   Formulaires envoyés en JSON (protection CSRF) ; le numéro et le code ne sont jamais réaffichés. Tout est construit en texte. */
(function () {
  'use strict';
  if (window.__axiorhub124assistant) return;
  window.__axiorhub124assistant = true;
  var meta = function (n) { return (document.querySelector('meta[name="' + n + '"]') || {}).content || ''; };
  var prefix = meta('axiorhub-prefix'), csrf = meta('axiorhub-csrf');
  function poster(route, corps) {
    return fetch(prefix + '/api440/m56124/' + route, { method: 'POST', credentials: 'same-origin', cache: 'no-store',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }, body: JSON.stringify(corps || {}) })
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (d) {
        if (!r.ok) throw new Error(d.message || d.error || 'Demande refusée.'); return d; }); });
  }
  function dire(zone, texte) { var s = zone && zone.querySelector('[data-a124-etat]'); if (s) s.textContent = texte; }
  document.addEventListener('submit', function (ev) {
    var f = ev.target.closest('[data-a124-form]'); if (!f) return;
    ev.preventDefault();
    var corps = {}, jours = [];
    Array.prototype.forEach.call(f.elements, function (x) {
      if (!x.name) return;
      if (x.name === 'jours') { if (x.checked) jours.push(x.value); return; }
      if (x.type === 'checkbox') corps[x.name] = x.checked;
      else if (x.value !== '') corps[x.name] = x.value;
    });
    if (f.querySelector('[name="jours"]')) corps.jours = jours;
    var b = f.querySelector('button[type="submit"]'); if (b) b.disabled = true;
    poster(f.getAttribute('data-a124-form'), corps)
      .then(function (d) { dire(f, d.message || 'Enregistré.'); f.querySelectorAll('input[name="numero"], input[name="code"]').forEach(function (x) { x.value = ''; });
        if (f.getAttribute('data-a124-form') === 'pilotage/regler') location.reload(); })
      .catch(function (x) { dire(f, x.message); })
      .then(function () { if (b) b.disabled = false; });
  });
  document.addEventListener('click', function (ev) {
    var b = ev.target.closest('[data-a124-action]'); if (!b || b.disabled) return;
    var carte = b.closest('section');
    b.disabled = true;
    poster(b.getAttribute('data-a124-action'), {})
      .then(function (d) { dire(carte, d.message || 'Fait.'); if (/arret|lever/.test(b.getAttribute('data-a124-action'))) setTimeout(function () { location.reload(); }, 800); })
      .catch(function (x) { dire(carte, x.message); })
      .then(function () { b.disabled = false; });
  });
})();
