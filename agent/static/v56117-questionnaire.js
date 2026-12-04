/* AxiorHub 5.6.117 (lot C) — questionnaire de mission (convention d'honoraires et lettre de mission) et panneau Docassemble facultatif.
   Les formulaires restent ceux de v5697-dossiers.js (JSON, jeton CSRF, clé d'idempotence rendue par le serveur, rechargement après succès).
   Ce script ajoute seulement :
   1. la confirmation des gestes marqués data-q117-confirmer (suppression d'une session sur l'instance Docassemble) : sans accord, rien n'est envoyé ;
   2. dans une question à valeurs contradictoires, saisir « Autre valeur » décoche les valeurs proposées (et l'inverse), pour qu'un seul choix parte.
   Aucun appel au modèle, aucun HTML injecté. */
(function () {
  'use strict';
  if (window.axh56117Questionnaire) return;
  window.axh56117Questionnaire = true;

  document.addEventListener('submit', function (ev) {
    var form = ev.target.closest && ev.target.closest('form[data-q117-confirmer]');
    if (!form) return;
    if (!window.confirm(form.getAttribute('data-q117-confirmer'))) {
      ev.preventDefault();
      ev.stopImmediatePropagation();
    }
  }, true);

  document.addEventListener('input', function (ev) {
    var champ = ev.target;
    var bloc = champ.closest && champ.closest('.q117-contradiction');
    if (!bloc) return;
    if (champ.name && champ.name.indexOf('autre.') === 0 && champ.value.trim()) {
      Array.prototype.forEach.call(bloc.querySelectorAll('input[type=radio]'), function (r) { r.checked = false; });
    }
  });
  document.addEventListener('change', function (ev) {
    var champ = ev.target;
    var bloc = champ.closest && champ.closest('.q117-contradiction');
    if (!bloc || champ.type !== 'radio' || !champ.checked) return;
    Array.prototype.forEach.call(bloc.querySelectorAll('[name^="autre."]'), function (a) { a.value = ''; });
  });
}());
