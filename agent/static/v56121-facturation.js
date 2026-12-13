/* 5.6.121 (lot FA) : onglet « Facturation » du dossier et Facturation › Pilotage. Aucun HTML venant du serveur n'est injecté. */
(function () {
  'use strict';
  function prerempli(sel) {
    var form = sel.form, opt = sel.options[sel.selectedIndex];
    if (!form || !opt) return;
    var min = form.querySelector('[data-fa121-minutes]'), mont = form.querySelector('[data-fa121-montant]');
    var mode = opt.getAttribute('data-mode') || 'temps';
    if (min) { min.value = opt.getAttribute('data-minutes') || ''; min.placeholder = opt.getAttribute('data-minutes') ? '' : 'durée réelle'; }
    if (mont) {
      var c = opt.getAttribute('data-montant');
      mont.value = (mode === 'forfait' && c) ? (Number(c) / 100).toFixed(2).replace('.', ',') : '';
      mont.disabled = mode !== 'forfait';
    }
  }
  document.addEventListener('change', function (ev) {
    var t = ev.target;
    if (t && t.matches && t.matches('[data-fa121-bareme]')) prerempli(t);
    if (t && t.matches && t.matches('[data-fa121-fichier]')) {
      var nom = t.form && t.form.querySelector('[data-fa121-nom]');
      if (nom && t.files && t.files[0]) nom.value = t.files[0].name;
    }
  });
  document.addEventListener('click', function (ev) {
    var b = ev.target && ev.target.closest && ev.target.closest('[data-fa121-imprimer]');
    if (b) { ev.preventDefault(); window.print(); }
  });
  document.addEventListener('DOMContentLoaded', function () {
    Array.prototype.forEach.call(document.querySelectorAll('[data-fa121-bareme]'), prerempli);
  });
})();
