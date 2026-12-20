/* AxiorHub 5.6.127 (lot QF) — « Maturité des fonctions » : enregistrer le résultat d'un essai réel (administrateur). Aucune action sans clic. */
(function () {
  'use strict';
  function meta(nom) { var m = document.querySelector('meta[name="' + nom + '"]'); return m ? m.getAttribute('content') || '' : ''; }
  var prefix = meta('axiorhub-prefix'), csrf = meta('axiorhub-csrf');
  document.addEventListener('submit', async function (ev) {
    var form = ev.target.closest('[data-qf127]');
    if (!form) return;
    ev.preventDefault();
    var statut = form.querySelector('[data-qf127-statut]');
    var choix = form.querySelector('input[name="etat"]:checked');
    var corps = { fonction: form.getAttribute('data-fonction'), etat: choix ? choix.value : '', essaye: form.querySelector('textarea[name="essaye"]').value };
    if (statut) statut.textContent = 'Enregistrement…';
    try {
      var r = await fetch(prefix + '/api440/m56127/qualification/enregistrer', { method: 'POST', credentials: 'same-origin', cache: 'no-store',
        headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf, 'Accept': 'application/json' }, body: JSON.stringify(corps) });
      var json = await r.json().catch(function () { return {}; });
      if (statut) statut.textContent = json.message || (r.ok ? 'Enregistré.' : 'Non enregistré.');
      if (r.ok) window.setTimeout(function () { window.location.reload(); }, 600);
    } catch (err) {
      if (statut) statut.textContent = 'Non enregistré : connexion interrompue.';
    }
  });
})();
