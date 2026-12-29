/* AxiorHub 5.6.134 (lot ALRE) : « Laboratoire de recherche » : tant que l'essai tourne, son résultat est relu toutes les trois secondes. Rien n'est lancé ici. */
(function () {
  'use strict';
  var essais = 0;
  function suivre() {
    var zone = document.querySelector('#labo134[data-labo134="attente"]');
    if (!zone || essais++ > 600) return;
    setTimeout(async function () {
      try {
        var r = await fetch(location.pathname + '?vue=alre134&onglet=diagnostics', { credentials: 'same-origin', cache: 'no-store' });
        var neuf = r.ok && new DOMParser().parseFromString(await r.text(), 'text/html').getElementById('labo134');
        if (neuf && neuf.dataset.labo134 !== 'attente') zone.replaceWith(document.importNode(neuf, true));
      } catch (e) { /* coupure : la lecture suivante reprend */ }
      suivre();
    }, 3000);
  }
  suivre();
})();
