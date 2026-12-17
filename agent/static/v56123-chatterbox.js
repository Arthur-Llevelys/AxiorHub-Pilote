/* AxiorHub 5.6.123 — « Ma voix » : installer le serveur Chatterbox sur ce poste en quelques clics (Préparer, Installer, Démarrer,
   Arrêter). Le serveur répond par un message ; la page se recharge pour montrer le nouvel état. Tout texte par textContent. */
(function () {
  'use strict';
  var bloc = document.querySelector('[data-v123-chatterbox]');
  if (!bloc) return;
  var meta = function (n) { return (document.querySelector('meta[name="' + n + '"]') || {}).content || ''; };
  var csrf = meta('axiorhub-csrf'), api = bloc.getAttribute('data-v123-api') || '';
  var etat = bloc.querySelector('[data-v123-cbx-etat]');
  bloc.addEventListener('click', function (ev) {
    var b = ev.target.closest('[data-v123-cbx]');
    if (!b || b.disabled) return;
    var route = b.getAttribute('data-v123-cbx'), corps = {};
    if (route === 'installer') corps.jeton = b.getAttribute('data-v123-jeton') || '';
    b.disabled = true;
    if (etat) etat.textContent = route === 'preparer' ? 'Préparation…' : route === 'installer' ? 'Mise en file…' : '…';
    fetch(api + route, { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf },
      body: JSON.stringify(corps) }).then(function (r) {
      return r.json().then(function (v) { if (!r.ok) throw new Error(v.message || v.error || 'Action impossible.'); return v; });
    }).then(function (v) {
      if (etat) etat.textContent = v.message || '';
      window.setTimeout(function () { window.location.reload(); }, route === 'preparer' ? 300 : 1500);
    }).catch(function (e) { if (etat) etat.textContent = e.message; b.disabled = false; });
  });
  /* installation ou démarrage en cours : état relu toutes les 15 s, sans recharger tant que rien ne change */
  if (bloc.querySelector('[role="status"]:not([data-v123-cbx-etat])') || /démarrage en cours/.test(bloc.textContent)) {
    window.setTimeout(function () { window.location.reload(); }, 15000);
  }
}());
