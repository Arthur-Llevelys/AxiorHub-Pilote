/* 5.6.124 : liens « aller à » de Paramètres (carte « IA locale : Ollama ou Unsloth Studio ») : les sections repliées qui contiennent la cible
   sont ouvertes, puis la cible est montrée. Sans script, le lien reste une simple ancre. */
(function (racine) {
  'use strict';
  const document = racine.document;
  if (!document) return;
  function montrer(id) {
    const cible = id && document.getElementById(id);
    if (!cible) return false;
    for (let n = cible; n; n = n.parentElement) if (n.tagName === 'DETAILS' && !n.open) n.open = true;
    const reduit = racine.matchMedia && racine.matchMedia('(prefers-reduced-motion: reduce)').matches;
    cible.scrollIntoView({block: 'start', behavior: reduit ? 'auto' : 'smooth'});
    if (!cible.hasAttribute('tabindex')) cible.setAttribute('tabindex', '-1');
    cible.focus({preventScroll: true});
    return true;
  }
  document.addEventListener('click', ev => {
    const a = ev.target.closest && ev.target.closest('a[data-p124-aller]');
    if (!a || ev.button !== 0 || ev.ctrlKey || ev.metaKey || ev.shiftKey || ev.altKey) return;
    if (montrer(a.getAttribute('data-p124-aller'))) {
      ev.preventDefault();
      racine.history.replaceState(null, '', '#' + a.getAttribute('data-p124-aller'));
    }
  });
  if (racine.location.hash) {
    try { montrer(decodeURIComponent(racine.location.hash.slice(1))); } catch (e) { /* ancre illisible : rien */ }
  }
})(window);
