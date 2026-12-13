/* AxiorHub 5.6.121 (lot PM) — pages « Préréglages du cabinet » et « Ce que le logiciel a retenu de vous » (``preferences_web56121``).
   Chaque formulaire [data-pm121-api] est envoyé en JSON (jeton CSRF de la page) ; les cases à cocher valent vrai ou faux ; la réponse (ou le
   refus lisible) est dite dans la zone d'état du formulaire ; [data-pm121-recharger] recharge la page après un succès. Aucun texte écrit ici. */
(racine => {
  'use strict';
  const document = racine.document;
  if (!document) return;
  const meta = n => document.querySelector('meta[name="' + n + '"]')?.content || '';
  document.addEventListener('submit', ev => {
    const form = ev.target.closest && ev.target.closest('form[data-pm121-api]');
    if (!form) return;
    ev.preventDefault();
    const corps = {};
    for (const champ of form.elements) {
      if (!champ.name || champ.disabled) continue;
      if (champ.type === 'checkbox') corps[champ.name] = champ.checked;
      else if (champ.type === 'radio') { if (champ.checked) corps[champ.name] = champ.value; }
      else corps[champ.name] = champ.value;
    }
    if (form.dataset.pm121Cle) corps.cle = form.dataset.pm121Cle;
    const zone = form.querySelector('.pm121-message');
    form.setAttribute('aria-busy', 'true');
    racine.fetch(form.dataset.pm121Api, {method: 'POST', credentials: 'same-origin',
      headers: {'Content-Type': 'application/json', 'X-CSRF-Token': meta('axiorhub-csrf')}, body: JSON.stringify(corps)})
      .then(r => r.json().catch(() => ({})).then(d => ({ok: r.ok, d: d || {}})))
      .then(({ok, d}) => {
        if (zone) {
          zone.textContent = [d.message || ''].concat(ok && Array.isArray(d.faits) ? d.faits : []).filter(Boolean).join(' ');
          zone.toggleAttribute('data-erreur', !ok);
        }
        if (ok && form.hasAttribute('data-pm121-recharger')) racine.setTimeout(() => racine.location.reload(), 600);
      })
      .catch(() => { if (zone) { zone.textContent = '…'; zone.setAttribute('data-erreur', ''); } })
      .finally(() => form.removeAttribute('aria-busy'));
  });
})(typeof window !== 'undefined' ? window : globalThis);
