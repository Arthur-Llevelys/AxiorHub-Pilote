/* AxiorHub 5.6.134 (J134-14) — « Intelligence juridique et performances » : enregistrement du mode et de l'IA de contrôle. Aucune action sans clic. */
(function () {
  'use strict';
  var form = document.querySelector('form[data-i134]');
  if (!form) return;
  var jeton = document.querySelector('meta[name="axiorhub-csrf"]'), statut = form.querySelector('[data-i134-statut]');
  form.addEventListener('submit', async function (ev) {
    ev.preventDefault();
    var mode = form.querySelector('input[name="mode"]:checked'), second = form.querySelector('input[name="second"]'), travaux = form.querySelector('select[name="travaux"]'), plafond = form.querySelector('input[name="plafond"]');
    if (statut) statut.textContent = 'Enregistrement…';
    try {
      var r = await fetch(form.dataset.api, { method: 'POST', credentials: 'same-origin', cache: 'no-store',
        headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': jeton ? jeton.content : '', 'Accept': 'application/json' },
        body: JSON.stringify({ mode: mode ? mode.value : '', second: second && second.checked ? 'on' : '', travaux: travaux ? travaux.value : 'auto', plafond: plafond ? plafond.value : '' }) });
      var json = await r.json().catch(function () { return {}; });
      if (statut) statut.textContent = json.message || (r.ok ? 'Réglages enregistrés.' : 'Réglages non enregistrés.');
    } catch (err) {
      if (statut) statut.textContent = 'Réglages non enregistrés : connexion interrompue.';
    }
  });
})();
