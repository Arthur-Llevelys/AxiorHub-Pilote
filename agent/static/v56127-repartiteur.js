/* AxiorHub 5.6.127 (lot RP) — « Ce que fait l'IA » (Paramètres › IA) : état actualisé toutes les 15 secondes tant que la page est visible,
   réglages du répartiteur (administrateur). Aucune action sans clic. */
(function () {
  'use strict';
  var racine = document.querySelector('[data-rp127]');
  if (!racine) return;
  function meta(nom) { var m = document.querySelector('meta[name="' + nom + '"]'); return m ? m.getAttribute('content') || '' : ''; }
  var prefix = meta('axiorhub-prefix'), csrf = meta('axiorhub-csrf');
  var API = prefix + '/api440/m56127/repartiteur/';

  async function actualiser() {
    if (document.hidden) return;
    var zone = racine.querySelector('[data-rp127-etat]');
    if (!zone) return;
    try {
      var r = await fetch(API + 'etat', { credentials: 'same-origin', cache: 'no-store', headers: { 'Accept': 'application/json' } });
      if (!r.ok) return;
      var json = await r.json();
      if (json && typeof json.html === 'string') {
        var tmp = document.createElement('div');
        tmp.innerHTML = json.html;          // rendu par le serveur, valeurs échappées
        var neuf = tmp.querySelector('[data-rp127-etat]');
        if (neuf) zone.replaceWith(neuf);
      }
    } catch (err) { /* l'état reste celui affiché */ }
  }
  window.setInterval(actualiser, 15000);

  var form = racine.querySelector('[data-rp127-regler]');
  if (!form) return;
  var statut = form.querySelector('[data-rp127-statut]');
  form.addEventListener('submit', async function (ev) {
    ev.preventDefault();
    var corps = {};
    Array.prototype.forEach.call(form.elements, function (el) {
      if (!el.name) return;
      if (el.type === 'checkbox') { if (el.checked) corps[el.name] = 'on'; }
      else corps[el.name] = el.value;
    });
    if (statut) statut.textContent = 'Enregistrement…';
    try {
      var r = await fetch(API + 'regler', { method: 'POST', credentials: 'same-origin', cache: 'no-store',
        headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf, 'Accept': 'application/json' }, body: JSON.stringify(corps) });
      var json = await r.json().catch(function () { return {}; });
      if (statut) statut.textContent = r.ok ? (json.message || 'Réglages enregistrés.') : (json.message || 'Réglages non enregistrés.');
      if (r.ok) actualiser();
    } catch (err) {
      if (statut) statut.textContent = 'Réglages non enregistrés : connexion interrompue.';
    }
  });
})();
