/* AxiorHub 5.6.128 (P13) — Corporate : parcours guidé (une question à la fois) et « Aperçu des actes » avant production.
   Le formulaire de l'opération reste le même (mêmes champs, même enregistrement) : le parcours n'en change que la présentation ; « Tout
   afficher » revient au formulaire complet (choix gardé dans ce navigateur). L'aperçu n'écrit rien. */
(function () {
  'use strict';
  var CLE = 'axh128:corporate-tout';
  function meta(n) { var x = document.querySelector('meta[name="' + n + '"]'); return x ? x.getAttribute('content') || '' : ''; }
  function el(tag, attrs, enfants) {
    var n = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) { if (k === 'text') n.textContent = attrs[k]; else n.setAttribute(k, attrs[k]); });
    (enfants || []).forEach(function (c) { if (c) n.appendChild(c); });
    return n;
  }
  function tout() { try { return window.localStorage.getItem(CLE) === '1'; } catch (e) { return false; } }
  function garder(v) { try { window.localStorage.setItem(CLE, v ? '1' : '0'); } catch (e) { void e; } }
  function lire(form) {
    var d = {};
    Array.prototype.forEach.call(form.elements, function (c) {
      if (!c.name) return;
      d[c.name] = c.type === 'checkbox' ? c.checked : c.value;
    });
    return d;
  }
  function monter(form) {
    if (form.getAttribute('data-co128')) return;
    form.setAttribute('data-co128', '1');
    var zone = form.querySelector('.c5636-fields');
    if (!zone) return;
    var questions = Array.prototype.filter.call(zone.children, function (n) { return n.tagName === 'LABEL'; });
    if (questions.length < 3) return;
    var fin = Array.prototype.filter.call(form.children, function (n) { return n !== zone && n.tagName !== 'INPUT'; });
    var i = 0;
    var etat = el('p', { 'class': 'co128-etat', role: 'status', 'aria-live': 'polite' });
    var prec = el('button', { type: 'button', 'class': 'ax-btn ghost', text: '← Précédent' });
    var suiv = el('button', { type: 'button', 'class': 'ax-btn', text: 'Suivant →' });
    var bascule = el('button', { type: 'button', 'class': 'ax-btn ghost co128-bascule' });
    var nav = el('div', { 'class': 'co128-nav' }, [prec, suiv, bascule]);
    zone.parentNode.insertBefore(etat, zone);
    zone.parentNode.insertBefore(nav, zone.nextSibling);
    function connu(q) {
      var c = q.querySelector('input:not([type=checkbox]), select, textarea');
      return c && String(c.value || '').trim() !== '';
    }
    questions.forEach(function (q) { if (connu(q)) q.setAttribute('data-co128-connu', '1'); });   // prérempli au chargement : venu de la fiche
    function afficher() {
      var complet = tout();
      bascule.textContent = complet ? 'Une question à la fois' : 'Tout afficher';
      prec.hidden = suiv.hidden = complet;
      var dernier = i >= questions.length;
      questions.forEach(function (q, k) { q.hidden = !complet && k !== i; });
      fin.forEach(function (n) { if (n !== nav && n !== etat) n.hidden = !complet && !dernier; });
      if (complet) { etat.textContent = ''; return; }
      prec.disabled = i === 0;
      suiv.hidden = dernier;
      etat.textContent = dernier ? 'Dernière étape : actes à préparer, pièces et formalités, aperçu, puis enregistrement.'
        : 'Question ' + (i + 1) + ' sur ' + questions.length + (questions[i].hasAttribute('data-co128-connu') ? ' — déjà connue (fiche de la société) : vérifiez-la' : '');
      var champ = dernier ? null : questions[i].querySelector('input, select, textarea');
      if (champ && document.activeElement && form.contains(document.activeElement)) champ.focus();
    }
    prec.addEventListener('click', function () { if (i > 0) { i -= 1; afficher(); } });
    suiv.addEventListener('click', function () { if (i < questions.length) { i += 1; afficher(); } });
    bascule.addEventListener('click', function () { garder(!tout()); afficher(); });
    form.addEventListener('keydown', function (ev) {   // Entrée passe à la question suivante (jamais d'envoi au milieu du parcours)
      if (ev.key !== 'Enter' || tout() || i >= questions.length || (ev.target && ev.target.tagName === 'TEXTAREA')) return;
      ev.preventDefault(); i += 1; afficher();
    });
    afficher();
  }
  document.addEventListener('click', function (ev) {
    var b = ev.target.closest && ev.target.closest('[data-co128-apercu]');
    if (!b) return;
    var form = b.closest('form'), boite = form.querySelector('[data-co128-texte]'), statut = form.querySelector('[data-co128-statut]');
    b.disabled = true; statut.textContent = 'Préparation de l’aperçu…';
    fetch(meta('axiorhub-prefix') + '/api440/m5636/corporate/apercu', { method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': meta('axiorhub-csrf') }, body: JSON.stringify(lire(form)) })
      .then(function (r) { return r.json().then(function (d) { if (!r.ok || d.error) throw new Error(d.message || 'Aperçu impossible.'); return d; }); })
      .then(function (d) {
        boite.textContent = '';
        d.actes.forEach(function (a) {
          var bloc = el('details', { 'class': 'co128-acte' }, [el('summary', { text: a.titre + (a.cabinet ? ' — modèle du cabinet : aperçu dans Word après la préparation'
            : (a.a_completer ? ' — ' + a.a_completer + ' mention(s) à compléter' : '')) })]);
          if (a.lignes.length) bloc.appendChild(el('pre', { 'class': 'co128-texte', text: a.lignes.join('\n') }));
          boite.appendChild(bloc);
        });
        boite.hidden = false; statut.textContent = d.message;
      })
      .catch(function (e) { statut.textContent = e.message; })
      .then(function () { b.disabled = false; });
  });
  function tous() { document.querySelectorAll('.c5636-op form').forEach(monter); }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', tous); else tous();
})();
