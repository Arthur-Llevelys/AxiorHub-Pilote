/* AxiorHub 5.6.133 (RAG-04) : copier un passage réellement lu avec sa référence. Sans presse-papiers, le texte s'affiche sélectionné : Ctrl+C suffit. */
(function () {
  'use strict';
  document.addEventListener('click', function (ev) {
    var b = ev.target.closest('[data-copier133]');
    if (!b) { return; }
    var zone = b.parentNode, texte = zone.querySelector('textarea'), dit = zone.querySelector('[role=status]');
    function fini() { dit.hidden = false; setTimeout(function () { dit.hidden = true; }, 2500); }
    function choisir() { texte.hidden = false; texte.focus(); texte.select(); }
    if (navigator.clipboard && navigator.clipboard.writeText) { navigator.clipboard.writeText(texte.value).then(fini, choisir); } else { choisir(); }
  });
})();
