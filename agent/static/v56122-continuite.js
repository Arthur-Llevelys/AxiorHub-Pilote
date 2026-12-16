/* AxiorHub 5.6.122 (lot HV, HV10) — « Travail à reprendre » : un clic remet en file, une seule fois, le travail interrompu.
   Tout texte est inséré par textContent ; rien n'est relancé sans ce clic. */
(function () {
  'use strict';
  if (window.ax122Continuite) return;
  window.ax122Continuite = true;
  var meta = function (n) { return (document.querySelector('meta[name="' + n + '"]') || {}).content || ''; };
  var prefix = meta('axiorhub-prefix'), csrf = meta('axiorhub-csrf');
  function poster(route, corps) {
    return fetch(prefix + '/api440/' + route, { method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }, body: JSON.stringify(corps) })
      .then(function (r) { return r.json().then(function (x) { if (!r.ok) throw new Error(x.message || x.error || 'Action impossible.'); return x; }); });
  }
  /* 5.6.122 (HV12) : « Préparer les suites » d'une décision ou d'un accord signé ; « L'événement est survenu » (date et source) */
  document.addEventListener('click', function (ev) {
    var b = ev.target.closest && ev.target.closest('[data-hv12-preparer]');
    if (!b) return;
    var statut = (b.closest('[data-hv12]') || document).querySelector('[data-hv12-statut]');
    b.disabled = true;
    poster('m56122/suivi/preparer', { dossier: b.getAttribute('data-hv12-dossier'), document: b.getAttribute('data-hv12-preparer') }).then(function (x) {
      if (statut) statut.textContent = x.message;
      var li = b.closest('li'); if (li) li.hidden = true;
    }).catch(function (e) { if (statut) statut.textContent = e.message; b.disabled = false; });
  });
  document.addEventListener('submit', function (ev) {
    var f = ev.target.closest && ev.target.closest('[data-hv12-survenu]');
    if (!f) return;
    ev.preventDefault();
    var statut = (f.closest('[data-hv12]') || document).querySelector('[data-hv12-statut]'), b = f.querySelector('button');
    b.disabled = true;
    poster('m56122/suivi/survenu', { obligation: f.getAttribute('data-hv12-survenu'), jour: f.jour.value, source: f.source.value }).then(function (x) {
      if (statut) statut.textContent = x.message;
      var li = f.closest('li'); if (li) li.hidden = true;
    }).catch(function (e) { if (statut) statut.textContent = e.message; b.disabled = false; });
  });
  document.addEventListener('click', function (ev) {
    var b = ev.target.closest && ev.target.closest('[data-hv10-reprendre]');
    if (!b) return;
    var bloc = b.closest('[data-hv10]'), statut = bloc && bloc.querySelector('[data-hv10-statut]');
    b.disabled = true; b.setAttribute('aria-busy', 'true');
    fetch(prefix + '/api440/m56122/continuite/reprendre', { method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }, body: JSON.stringify({ job: parseInt(b.getAttribute('data-hv10-reprendre'), 10) }) })
      .then(function (r) { return r.json().then(function (x) { if (!r.ok) throw new Error(x.message || x.error || 'Reprise impossible.'); return x; }); })
      .then(function (x) {
        if (statut) statut.textContent = x.message;
        var li = b.closest('li'); if (li) li.hidden = true;
      })
      .catch(function (e) { if (statut) statut.textContent = e.message; b.disabled = false; })
      .then(function () { b.removeAttribute('aria-busy'); });
  });
})();
