/* 5.6.135 : routine « Nouveaux documents du cabinet » : choisir le dossier à analyser, parmi les dossiers du cabinet. Rien n'est déplacé : seul le choix est enregistré. */
(function () {
  'use strict';
  if (window.ax135Dossier) return;
  window.ax135Dossier = true;
  function meta(n) { return (document.querySelector('meta[name="' + n + '"]') || {}).content || ''; }
  var prefix = meta('axiorhub-prefix'), csrf = meta('axiorhub-csrf');
  function el(tag, attrs, enfants) {
    var n = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) { if (k === 'text') n.textContent = attrs[k]; else n.setAttribute(k, attrs[k]); });
    (enfants || []).forEach(function (x) { n.appendChild(x); });
    return n;
  }
  function api(nom, corps) {
    return fetch(prefix + '/api440/' + nom, corps === undefined ? { credentials: 'same-origin' } : {
      method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }, body: JSON.stringify(corps)
    }).then(function (r) { return r.json(); }).then(function (d) { if (d && d.error) throw new Error(d.message || d.error); return d; });
  }
  function ouvrir(bouton) {
    var chemin = '', liste = el('ul', { 'class': 'c5670-files' }), ou = el('p', { 'class': 'c5670-where ax-muted' }), etat = el('p', { role: 'status' });
    var coche = el('input', { type: 'checkbox', checked: 'checked' });
    var maintenant = el('button', { type: 'button', 'class': 'ax-btn', text: 'Analyser maintenant', disabled: 'disabled' });
    var suivre = el('button', { type: 'button', 'class': 'ax-btn ghost', text: 'Aux prochains passages', disabled: 'disabled' });
    var auto = el('button', { type: 'button', 'class': 'ax-btn ghost', text: 'Revenir au scanner' });
    var annuler = el('button', { type: 'button', 'class': 'ax-btn ghost', text: 'Annuler' });
    var dlg = el('div', { 'class': 'c5670-picker r135-dossier', role: 'dialog', 'aria-modal': 'true', 'aria-label': 'Choisir le dossier à analyser' }, [el('div', { 'class': 'c5670-picker-box' }, [
      el('h3', { text: 'Choisir le dossier à analyser' }), ou, liste,
      el('label', {}, [coche, el('span', { text: ' Analyser aussi les pièces déjà présentes' })]),
      el('p', { 'class': 'ax-muted', text: 'Les sous-dossiers sont compris. Douze pièces au plus par passage, les plus urgentes d’abord.' }), etat,
      el('div', { 'class': 'lx56106-actions' }, [maintenant, suivre].concat(bouton.getAttribute('data-choisi') ? [auto] : []).concat([annuler]))])]);
    function fermer() { dlg.remove(); bouton.focus(); }
    function montrer(p) {
      liste.textContent = ''; liste.appendChild(el('li', { 'class': 'ax-muted', text: 'Lecture…' }));
      api('m5670/fichiers/parcourir?chemin=' + encodeURIComponent(p || '')).then(function (d) {
        chemin = d.chemin || '';
        maintenant.disabled = suivre.disabled = !d.parent;                       // l'espace entier du cabinet n'est pas un dossier à analyser
        ou.textContent = chemin ? 'Dossier : ' + chemin : 'Ouvrez un espace du cabinet';
        liste.textContent = '';
        function ligne(texte, cible) {
          var b = el('button', { type: 'button', 'class': 'c5670-entry', text: texte });
          b.addEventListener('click', function () { montrer(cible); });
          liste.appendChild(el('li', {}, [b]));
        }
        if (d.parent) ligne('⬑ Dossier parent', d.parent);
        (d.entrees || []).filter(function (x) { return x.dossier; }).forEach(function (x) { ligne('📁 ' + x.nom, x.chemin); });
      }).catch(function (e) { liste.textContent = ''; liste.appendChild(el('li', { 'class': 'ax-alert', text: e.message })); });
    }
    function garder(p, lancer) {
      maintenant.disabled = suivre.disabled = auto.disabled = true;
      api('m5652/routine/dossier135', { chemin: p, anciennes: coche.checked }).then(function (r) {
        return lancer ? api('m5652/routine/lancer', { id: bouton.getAttribute('data-id'), click_key: 'r135-' + Date.now() + '-' + Math.random().toString(36).slice(2, 10) }) : r;
      }).then(function (r) { etat.textContent = r.message; setTimeout(function () { location.reload(); }, 700); })
        .catch(function (e) { etat.textContent = e.message; maintenant.disabled = suivre.disabled = auto.disabled = false; });
    }
    maintenant.addEventListener('click', function () { garder(chemin, true); });
    suivre.addEventListener('click', function () { garder(chemin, false); });
    auto.addEventListener('click', function () { garder('', false); });
    annuler.addEventListener('click', fermer);
    dlg.addEventListener('keydown', function (ev) { if (ev.key === 'Escape') fermer(); });
    document.body.appendChild(dlg);
    montrer('');
    annuler.focus();
  }
  document.addEventListener('click', function (ev) {
    var b = ev.target.closest && ev.target.closest('[data-r135-dossier]');
    if (b) { ev.preventDefault(); ouvrir(b); }
  });
}());
