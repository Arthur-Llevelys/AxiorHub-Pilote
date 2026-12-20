/* AxiorHub 5.6.127 (lot FC) — fiche condensée du dossier : corriger, écarter ou rétablir une ligne. La correction passe avant la donnée
   d'origine (qui reste inchangée) dans la fiche et dans ce que l'IA lit. Aucune action sans clic. */
(function () {
  'use strict';
  var racine = document.querySelector('[data-fc127]');
  if (!racine) return;
  function meta(nom) { var m = document.querySelector('meta[name="' + nom + '"]'); return m ? m.getAttribute('content') || '' : ''; }
  var prefix = meta('axiorhub-prefix'), csrf = meta('axiorhub-csrf');
  var API = prefix + '/api440/m56127/fiche-condensee/corriger';
  var statut = racine.querySelector('[data-fc127-statut]');
  var dossier = racine.getAttribute('data-d');

  async function envoyer(form, action) {
    var champ = form.querySelector('textarea[name="texte"]');
    var corps = { d: dossier, cle: form.getAttribute('data-cle'), action: action, texte: champ ? champ.value : '' };
    if (statut) statut.textContent = 'Enregistrement…';
    try {
      var r = await fetch(API, { method: 'POST', credentials: 'same-origin', cache: 'no-store',
        headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf, 'Accept': 'application/json' }, body: JSON.stringify(corps) });
      var json = await r.json().catch(function () { return {}; });
      if (!r.ok) { if (statut) statut.textContent = json.message || 'Correction non enregistrée.'; return; }
      if (statut) statut.textContent = json.message || 'Enregistré.';
      window.location.reload();
    } catch (err) {
      if (statut) statut.textContent = 'Correction non enregistrée : connexion interrompue.';
    }
  }
  racine.addEventListener('submit', function (ev) {
    var form = ev.target.closest('[data-fc127-corriger]');
    if (!form) return;
    ev.preventDefault();
    envoyer(form, 'corriger');
  });
  racine.addEventListener('click', function (ev) {
    var bouton = ev.target.closest('[data-fc127-action]');
    if (!bouton) return;
    var form = bouton.closest('[data-fc127-corriger]');
    if (form) envoyer(form, bouton.getAttribute('data-fc127-action'));
  });
})();
