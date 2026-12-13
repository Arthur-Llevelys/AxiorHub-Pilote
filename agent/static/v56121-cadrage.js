/* AxiorHub 5.6.121 (lot CJ) — page « Cadrage de l'IA (avancé) » (``cadrage56121``). Chaque formulaire [data-cj121-api] est envoyé en JSON
   (jeton CSRF de la page) ; cases à cocher : vrai ou faux ; la réponse ou le refus lisible est dit dans la zone d'état du formulaire ;
   [data-cj121-sortie] affiche le texte de l'essai à blanc ; [data-cj121-recharger] recharge la page après un succès. Texte inséré par
   textContent seulement : aucun HTML venant du serveur. */
(racine => {
  'use strict';
  const document = racine.document;
  if (!document) return;
  const meta = n => document.querySelector('meta[name="' + n + '"]')?.content || '';
  document.addEventListener('submit', ev => {
    const form = ev.target.closest && ev.target.closest('form[data-cj121-api]');
    if (!form) return;
    ev.preventDefault();
    const corps = {};
    for (const champ of form.elements) {
      if (!champ.name || champ.disabled) continue;
      if (champ.type === 'checkbox') corps[champ.name] = champ.checked;
      else corps[champ.name] = champ.value;
    }
    const zone = form.querySelector('.cj121-message');
    form.setAttribute('aria-busy', 'true');
    racine.fetch(form.dataset.cj121Api, {method: 'POST', credentials: 'same-origin',
      headers: {'Content-Type': 'application/json', 'X-CSRF-Token': meta('axiorhub-csrf')}, body: JSON.stringify(corps)})
      .then(r => r.json().catch(() => ({})).then(d => ({ok: r.ok, d: d || {}})))
      .then(({ok, d}) => {
        if (zone) { zone.textContent = d.message || ''; zone.toggleAttribute('data-erreur', !ok); }
        const sortie = form.querySelector('.cj121-essai');
        if (ok && sortie && form.hasAttribute('data-cj121-sortie')) { sortie.textContent = d.texte || ''; sortie.hidden = false; }
        if (ok && form.hasAttribute('data-cj121-recharger')) racine.setTimeout(() => racine.location.reload(), 600);
      })
      .catch(() => { if (zone) { zone.textContent = '…'; zone.setAttribute('data-erreur', ''); } })
      .finally(() => form.removeAttribute('aria-busy'));
  });
})(typeof window !== 'undefined' ? window : globalThis);
