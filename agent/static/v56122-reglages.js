/* AxiorHub 5.6.122 (lot PT3) — Paramètres : « Essentiel / Tout » (mémorisé sur ce poste), recherche réglage par réglage dans toutes les
   rubriques (route m56122/reglages/chercher), réglage trouvé mis en évidence à l'arrivée (?champ=…). Textes insérés par textContent. */
(function () {
  'use strict';
  var meta = function (n) { return (document.querySelector('meta[name="' + n + '"]') || {}).content || ''; };
  var prefix = meta('axiorhub-prefix'), CLE = 'axiorhub-p122-niveau';
  function niveau(v) {
    document.body.classList.toggle('p122-essentiel', v === 'essentiel');
    document.querySelectorAll('[data-p122-niveau]').forEach(function (b) { b.setAttribute('aria-pressed', String(b.getAttribute('data-p122-niveau') === v)); });
    try { localStorage.setItem(CLE, v); } catch (e) { /* sans stockage : pour cet affichage seulement */ }
  }
  document.querySelectorAll('[data-p122-niveau]').forEach(function (b) { b.addEventListener('click', function () { niveau(b.getAttribute('data-p122-niveau')); }); });
  var memo = 'tout';
  try { memo = localStorage.getItem(CLE) || 'tout'; } catch (e) { /* défaut : Tout */ }
  var champ = new URLSearchParams(location.search).get('champ');
  niveau(champ ? 'tout' : memo);
  if (champ) {
    var cible = document.querySelector('[name="' + CSS.escape(champ) + '"]');
    if (cible) {
      var pli = cible.closest('details'); if (pli) pli.open = true;
      cible.classList.add('p122-trouve'); cible.scrollIntoView({ block: 'center' });
      try { cible.focus({ preventScroll: true }); } catch (e) { /* champ non focalisable */ }
    }
  }
  var saisie = document.querySelector('[data-p5660-find]');
  if (!saisie) return;
  var boite = document.createElement('div'); boite.className = 'p122-resultats'; boite.setAttribute('role', 'list'); boite.setAttribute('aria-label', 'Réglages trouvés');
  saisie.closest('label').insertAdjacentElement('afterend', boite);
  var minuteur = null, n = 0;
  saisie.addEventListener('input', function () {
    clearTimeout(minuteur);
    var q = saisie.value.trim();
    if (q.length < 2) { boite.textContent = ''; return; }
    minuteur = setTimeout(function () {
      var g = ++n;
      fetch(prefix + '/api440/m56122/reglages/chercher?q=' + encodeURIComponent(q), { credentials: 'same-origin', cache: 'no-store' })
        .then(function (r) { return r.json(); }).then(function (d) {
          if (g !== n) return;
          boite.textContent = '';
          (d.resultats || []).forEach(function (r) {
            var a = document.createElement('a'); a.href = r.lien; a.setAttribute('role', 'listitem');
            a.appendChild(document.createTextNode(r.libelle));
            var s = document.createElement('small'); s.textContent = r.rubrique_libelle + (r.section ? ' › ' + r.section : '') + (r.niveau === 'essentiel' ? ' · essentiel' : '');
            a.appendChild(s); boite.appendChild(a);
          });
          if (!(d.resultats || []).length) { var p = document.createElement('p'); p.className = 'ax-muted'; p.textContent = d.message || 'Aucun réglage trouvé.'; boite.appendChild(p); }
        }).catch(function () { /* recherche indisponible : le filtre des rubriques reste */ });
    }, 300);
  });
}());
