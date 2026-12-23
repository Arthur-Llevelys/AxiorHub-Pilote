/* AxiorHub 5.6.130 (lot NS) — carte « Haiku et Hector AI » : recharge la page quand une demande change d'état (séance finie). La page n'est
   jamais rechargée pendant une saisie. Les boutons passent par le traitement commun des formulaires (m5-form). */
(function () {
  'use strict';
  var carte = document.querySelector('[data-se130]');
  if (!carte || !carte.querySelector('[data-etat=en_cours]')) return;
  var vue = carte.getAttribute('data-se130'), minuterie = setInterval(function () {
    fetch(carte.getAttribute('data-se130-api'), { credentials: 'same-origin' }).then(function (r) { return r.ok ? r.json() : null; }).then(function (d) {
      var champ = document.activeElement;
      if (!d || d.signature === vue || (champ && /^(TEXTAREA|INPUT|SELECT)$/.test(champ.tagName) && champ.value)) return;
      clearInterval(minuterie);
      location.reload();
    }).catch(function () { /* service arrêté : la page reste lisible */ });
  }, 3000);
})();
