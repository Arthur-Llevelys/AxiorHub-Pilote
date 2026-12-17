/* AxiorHub 5.6.123 — Paramètres › Démarrer › « Fonctions désactivées » : bouton « Activer » (POST avec jeton CSRF), puis rechargement.
   Le serveur relit le rôle et la fonction ; ce script n'autorise rien. Textes insérés par textContent. */
(function () {
  'use strict';
  var bloc = document.getElementById('fonctions-desactivees');
  if (!bloc) return;
  var meta = function (n) { var m = document.querySelector('meta[name="' + n + '"]'); return m ? m.content : ''; };
  var prefix = meta('axiorhub-prefix') || '', csrf = meta('axiorhub-csrf') || '';
  var statut = bloc.querySelector('[data-d123-statut]');
  bloc.addEventListener('click', function (ev) {
    var b = ev.target.closest('[data-d123-activer]');
    if (!b) return;
    b.disabled = true;
    fetch(prefix + '/api440/m56123/desactivees/activer', {
      method: 'POST', credentials: 'same-origin', cache: 'no-store',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf, Accept: 'application/json' },
      body: JSON.stringify({ id: b.getAttribute('data-d123-activer') })
    }).then(function (r) { return r.json().then(function (d) { return { ok: r.ok, d: d }; }); })
      .then(function (x) {
        statut.textContent = x.d.message || (x.ok ? 'Activé.' : 'Action impossible.');
        if (x.ok) { setTimeout(function () { location.reload(); }, 500); } else { b.disabled = false; }
      })
      .catch(function () { statut.textContent = 'Serveur injoignable : réessayez.'; b.disabled = false; });
  });
})();
