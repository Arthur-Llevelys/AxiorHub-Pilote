/* AxiorHub 5.6.121 (lot QL) — recherche générale dans la copie locale de la source « vie privée au Canada » (movahedi.ca).
   POST JSON avec le jeton CSRF ; le serveur refuse toute demande qui contient une donnée de dossier. Résultats écrits par textContent
   (aucun HTML venu du serveur), liens officiels seulement en https. */
(function () {
  'use strict';
  if (window.axh56121Vpca) return;
  window.axh56121Vpca = true;
  var meta = function (n) { return (document.querySelector('meta[name="' + n + '"]') || {}).content || ''; };
  document.addEventListener('submit', function (ev) {
    var form = ev.target.closest && ev.target.closest('form[data-vpca-chercher]');
    if (!form) return;
    ev.preventDefault();
    var statut = form.querySelector('[data-vpca-statut]'), liste = form.querySelector('[data-vpca-resultats]');
    var corps = { nature: form.querySelector('[name="nature"]').value, terme: form.querySelector('[name="terme"]').value };
    statut.textContent = 'Recherche…';
    while (liste.firstChild) liste.removeChild(liste.firstChild);
    fetch(form.getAttribute('data-api'), { method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': meta('axiorhub-csrf') }, body: JSON.stringify(corps) })
      .then(function (r) { return r.json().catch(function () { return { error: 'reponse_invalide', message: 'Réponse inattendue du serveur.' }; }); })
      .then(function (d) {
        if (d.error) { statut.textContent = d.message || 'Demande refusée.'; return; }
        statut.textContent = (d.message || '') + ' ' + (d.mention || '') + ' ' + (d.pistes || '');
        (d.resultats || []).forEach(function (x) {
          var li = document.createElement('li'), b = document.createElement('strong');
          b.textContent = x.titre || '—'; li.appendChild(b);
          if (x.texte) { li.appendChild(document.createTextNode(' — ' + x.texte)); }
          if (x.lien && /^https:\/\//.test(x.lien)) {
            var a = document.createElement('a'); a.href = x.lien; a.rel = 'noopener noreferrer'; a.target = '_blank'; a.textContent = ' lien officiel à vérifier';
            li.appendChild(a);
          }
          liste.appendChild(li);
        });
      }, function () { statut.textContent = 'Connexion interrompue : réessayez.'; });
  });
})();
