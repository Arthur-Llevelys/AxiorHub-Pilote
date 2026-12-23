/* AxiorHub 5.6.128 (P15) — page « Détente » : curseur d'irrévérence (0 à 10), sujet, IA locale ou du cabinet, « Une blague », « Lire à voix
   haute » (voix de l'assistant, window.axiorhubVoix). Rien n'est gardé. */
(function () {
  'use strict';
  function meta(n) { var x = document.querySelector('meta[name="' + n + '"]'); return x ? x.getAttribute('content') || '' : ''; }
  function monter() {
    var page = document.querySelector('.bl128');
    if (!page) return;
    var cran = page.querySelector('[data-bl128-cran]'), libelle = page.querySelector('[data-bl128-libelle]');
    var texte = page.querySelector('[data-bl128-texte]'), statut = page.querySelector('[data-bl128-statut]');
    var lire = page.querySelector('[data-bl128="lire"]'), generer = page.querySelector('[data-bl128="generer"]');
    var crans = {};
    try { crans = JSON.parse(page.querySelector('[data-bl128-crans]').getAttribute('data-bl128-crans') || '{}'); } catch (e) { crans = {}; }
    function libeller() { libelle.textContent = crans[cran.value] || cran.value; }
    cran.addEventListener('input', libeller);
    if (cran.value !== cran.defaultValue) libeller();   // 5.6.130 : curseur déjà déplacé avant le chargement de ce script
    generer.addEventListener('click', function () {
      generer.disabled = true; statut.textContent = 'L’IA cherche une bonne histoire…';
      fetch(meta('axiorhub-prefix') + '/api440/m56128/blagues/generer', { method: 'POST', credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': meta('axiorhub-csrf') },
        body: JSON.stringify({ cran: cran.value, theme: page.querySelector('[data-bl128-theme]').value, ia: page.querySelector('[data-bl128-ia]').value }) })
        .then(function (r) { return r.json().then(function (d) { if (!r.ok || d.error) throw new Error(d.message || 'Pas de blague cette fois.'); return d; }); })
        .then(function (d) { texte.textContent = d.blague; statut.textContent = 'Écrite par : ' + d.ia + ' (cran ' + d.cran + ').'; lire.disabled = false; })
        .catch(function (e) { statut.textContent = e.message; })
        .then(function () { generer.disabled = false; });
    });
    lire.addEventListener('click', function () {
      if (!texte.textContent.trim()) return;
      if (window.axiorhubVoix && window.axiorhubVoix.speak) window.axiorhubVoix.speak(texte.textContent);
      else statut.textContent = 'Voix de l’assistant indisponible sur cette page.';
    });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', monter); else monter();
})();
