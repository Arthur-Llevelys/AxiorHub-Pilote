/* AxiorHub 5.6.118 — Aujourd'hui, bandeau « Mes routines | Mes agents IA » : « Consulter » (œil) ouvre « Détail », amène la carte de la
   routine et déplie son dernier compte rendu. Aucune requête, aucun lancement : lancer reste un geste fait sur la carte. */
(function () {
  'use strict';
  if (window.axRoutines118) return;
  window.axRoutines118 = true;
  document.addEventListener('click', function (ev) {
    var b = ev.target.closest && ev.target.closest('[data-r99-voir]');
    if (!b) return;
    ev.preventDefault();
    var section = b.closest('#c5614-routines') || document;
    var detail = section.querySelector('.r99-detail');
    if (detail) detail.open = true;
    var carte = document.getElementById(b.getAttribute('data-r99-voir'));
    if (!carte) return;
    var rapport = carte.querySelector('details.r52-report');
    if (rapport) rapport.open = true;
    if (!carte.hasAttribute('tabindex')) carte.setAttribute('tabindex', '-1');
    carte.scrollIntoView({ block: 'nearest' });
    try { carte.focus({ preventScroll: true }); } catch (e) { carte.focus(); }
  });
}());
