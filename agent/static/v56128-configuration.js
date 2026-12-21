/* AxiorHub 5.6.128 (lot A) — « Configuration intelligente » : dépôt d'un document (papier à en-tête, facture, convention, signature) lu sur
   ce poste ; les valeurs trouvées s'ajoutent au tableau de revue (rien n'est enregistré sans « Retenir »). Glisser-déposer accepté. */
(function () {
  'use strict';
  function meta(n) { var x = document.querySelector('meta[name="' + n + '"]'); return x ? x.getAttribute('content') || '' : ''; }
  function envoyer(fichier, statut) {
    if (!fichier) { statut.textContent = 'Choisissez un document.'; return; }
    if (fichier.size > 10 * 1024 * 1024) { statut.textContent = 'Document trop volumineux (10 Mo au plus).'; return; }
    statut.textContent = 'Lecture du document sur ce poste…';
    var lecteur = new FileReader();
    lecteur.onload = function () {
      fetch(meta('axiorhub-prefix') + '/api440/m56128/configuration/document', { method: 'POST', credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': meta('axiorhub-csrf') },
        body: JSON.stringify({ nom: fichier.name, contenu: String(lecteur.result || '') }) })
        .then(function (r) { return r.json().then(function (d) { if (!r.ok || d.error) throw new Error(d.message || 'Lecture impossible.'); return d; }); })
        .then(function (d) { statut.textContent = d.message; setTimeout(function () { window.location.reload(); }, 1200); })
        .catch(function (e) { statut.textContent = e.message; });
    };
    lecteur.onerror = function () { statut.textContent = 'Lecture du fichier impossible.'; };
    lecteur.readAsDataURL(fichier);
  }
  function monter() {
    var carte = document.querySelector('#configuration56128');
    if (!carte) return;
    var champ = carte.querySelector('[data-cf128-fichier]'), statut = carte.querySelector('[data-cf128-statut]');
    var bouton = carte.querySelector('[data-cf128="document"]');
    if (!champ || !bouton) return;
    bouton.addEventListener('click', function () { envoyer((champ.files || [])[0], statut); });
    carte.addEventListener('dragover', function (ev) { ev.preventDefault(); });
    carte.addEventListener('drop', function (ev) {
      ev.preventDefault();
      var f = ev.dataTransfer && ev.dataTransfer.files && ev.dataTransfer.files[0];
      if (f) envoyer(f, statut);
    });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', monter); else monter();
})();
