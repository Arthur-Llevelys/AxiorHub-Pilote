/* AxiorHub 5.6.128 (P19) — champs de parties des modèles (bail commercial ou professionnel, cession, prestation…) : un SIREN remplit la
   désignation de la partie depuis les registres publics (annuaire, BODACC, INPI). Un champ déjà rempli n'est remplacé qu'après confirmation ;
   les alertes (procédure collective, radiation) s'affichent sous le champ. Rien n'est enregistré : la désignation reste à relire. */
(function () {
  'use strict';
  var NOMS = /^(bailleur|preneur|cedant|cessionnaire|vendeur|acquereur|acheteur|prestataire|client|locataire|sous_locataire)$/;
  function meta(n) { var x = document.querySelector('meta[name="' + n + '"]'); return x ? x.getAttribute('content') || '' : ''; }
  function el(tag, attrs, enfants) {
    var n = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) { if (k === 'text') n.textContent = attrs[k]; else n.setAttribute(k, attrs[k]); });
    (enfants || []).forEach(function (c) { if (c) n.appendChild(c); });
    return n;
  }
  function monter(champ) {
    if (champ.getAttribute('data-rg128')) return;
    champ.setAttribute('data-rg128', '1');
    var siren = el('input', { type: 'text', inputmode: 'numeric', maxlength: '17', placeholder: 'SIREN', 'aria-label': 'SIREN de la partie', 'class': 'rg128-siren' });
    var bouton = el('button', { type: 'button', 'class': 'ax-btn ghost', text: 'Remplir depuis les registres' });
    var etat = el('span', { role: 'status', 'aria-live': 'polite', 'class': 'rg128-etat' });
    var alertes = el('ul', { 'class': 'rg128-alertes', hidden: 'hidden' });
    var barre = el('span', { 'class': 'rg128-barre' }, [siren, bouton, etat]);
    var porteur = champ.closest('label') || champ;
    porteur.parentNode.insertBefore(barre, porteur.nextSibling);
    barre.parentNode.insertBefore(alertes, barre.nextSibling);
    bouton.addEventListener('click', function () {
      if (!siren.value.trim()) { etat.textContent = 'Indiquez le SIREN.'; siren.focus(); return; }
      bouton.disabled = true; etat.textContent = 'Lecture des registres…';
      fetch(meta('axiorhub-prefix') + '/api440/m56128/registres/partie', { method: 'POST', credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': meta('axiorhub-csrf') }, body: JSON.stringify({ siren: siren.value }) })
        .then(function (r) { return r.json().then(function (d) { if (!r.ok || d.error) throw new Error(d.message || 'Registres indisponibles.'); return d; }); })
        .then(function (d) {
          if (!champ.value.trim() || window.confirm('Remplacer le texte actuel du champ par la désignation tirée des registres ?')) {
            champ.value = d.designation;
            champ.dispatchEvent(new Event('input', { bubbles: true }));
          }
          etat.textContent = d.message + (d.limites && d.limites.length ? ' ' + d.limites.join(' ') : '');
          alertes.textContent = '';
          (d.alertes || []).forEach(function (a) { alertes.appendChild(el('li', { 'class': 'rg128-' + (a.niveau || ''), text: (a.titre || 'Alerte') + ' : ' + (a.texte || '') })); });
          alertes.hidden = !alertes.children.length;
        })
        .catch(function (e) { etat.textContent = e.message; })
        .then(function () { bouton.disabled = false; });
    });
  }
  function tous() {
    document.querySelectorAll('input[name], textarea[name]').forEach(function (c) { if (NOMS.test(c.name)) monter(c); });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', tous); else tous();
})();
