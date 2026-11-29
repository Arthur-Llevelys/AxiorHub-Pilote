/* AxiorHub 5.6.113 (RGPD) — Paramètres › « Données et conservation » (administrateur).
   - « Enregistrer les durées » : durées indicatives et cases « Purger automatiquement à l'échéance » (décochées par défaut) ; cocher une
     case demande une confirmation qui dit ce que la purge effacera chaque jour.
   - « Supprimer » / « Anonymiser » : confirmation qui nomme le nombre exact d'éléments, la catégorie et le caractère irréversible ; le
     serveur exige la même phrase (« SUPPRIMER 12 ») et ne traite que des éléments réellement échus.
   Textes insérés par textContent ; aucun style en ligne ; jeton CSRF et révision à chaque écriture. */
(function () {
  'use strict';
  var racine = document.querySelector('[data-cons113]');
  if (!racine) return;
  var meta = function (n) { var m = document.querySelector('meta[name="' + n + '"]'); return m ? m.content : ''; };
  var csrf = meta('axiorhub-csrf') || '', API = racine.getAttribute('data-api') || '';
  var form = racine.querySelector('[data-cons113-reglage]'), statut = racine.querySelector('[data-cons113-statut]');

  var AVERTIR_AUTO = 'Chaque jour, les éléments dont la durée de conservation est dépassée seront supprimés définitivement, sans autre confirmation. Cette suppression est irréversible. Confirmer ?';
  var AVERTIR_SUPPRIMER = 'Supprimer définitivement ces éléments ? Cette suppression est irréversible : ces données ne pourront pas être récupérées.';
  var AVERTIR_ANONYMISER = 'Anonymiser ces éléments ? Les textes et les noms seront remplacés par « [anonymisé] » ; c’est irréversible.';

  function dire(t) { if (statut) statut.textContent = t || ''; }
  function poster(route, corps) {
    return fetch(API + route, { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }, body: JSON.stringify(corps) })
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (d) { if (!r.ok) { var e = new Error(d.message || 'Demande refusée.'); e.code = d.error; throw e; } return d; }); });
  }
  function libelle(cat) {
    var ligne = form && form.querySelector('select[name="duree_' + cat + '"]');
    var th = ligne ? ligne.closest('tr').querySelector('th') : null;
    return th ? th.firstChild.textContent : cat;
  }

  if (form) {
    var initiales = {};
    Array.prototype.forEach.call(form.querySelectorAll('input[type=checkbox][name^="auto_"]'), function (c) { initiales[c.name] = c.checked; });
    form.addEventListener('submit', function (ev) {
      ev.preventDefault();
      var durees = {}, auto = {}, nouvelles = [];
      Array.prototype.forEach.call(form.querySelectorAll('select[name^="duree_"]'), function (s) { durees[s.name.slice(6)] = s.value; });
      Array.prototype.forEach.call(form.querySelectorAll('input[type=checkbox][name^="auto_"]'), function (c) {
        var cat = c.name.slice(5);
        auto[cat] = c.checked;
        if (c.checked && !initiales[c.name]) nouvelles.push(libelle(cat));
      });
      // une phrase par ligne : chaque ligne est traduite telle quelle (v5634t.js)
      if (nouvelles.length && !window.confirm(['Purge automatique activée pour :'].concat(nouvelles).concat([AVERTIR_AUTO]).join('\n'))) {
        dire('Rien n’a été enregistré.');
        return;
      }
      dire('Enregistrement…');
      poster('reglage', { revision: Number(form.elements.revision.value), durees: durees, auto: auto }).then(function (d) {
        form.elements.revision.value = d.revision;
        Array.prototype.forEach.call(form.querySelectorAll('input[type=checkbox][name^="auto_"]'), function (c) { initiales[c.name] = c.checked; });
        dire(d.message || 'Enregistré.');
      }).catch(function (e) { dire(e.message); });
    });
  }

  Array.prototype.forEach.call(racine.querySelectorAll('[data-cons113-action]'), function (b) {
    b.addEventListener('click', function () {
      var genre = b.getAttribute('data-cons113-action'), cat = b.getAttribute('data-categorie'), n = Number(b.getAttribute('data-nombre') || 0);
      var carte = b.closest('.cons113-carte'), titre = carte ? carte.querySelector('h4').textContent : cat;
      var texte = [titre, genre === 'supprimer' ? AVERTIR_SUPPRIMER : AVERTIR_ANONYMISER].join('\n');
      if (!window.confirm(texte)) { dire('Rien n’a été fait.'); return; }
      b.disabled = true;
      poster('action', { categorie: cat, action: genre, tous: true, confirmation: (genre === 'supprimer' ? 'SUPPRIMER ' : 'ANONYMISER ') + n }).then(function (d) {
        dire(d.message || 'Fait.');
        if (carte) {
          var fait = document.createElement('p');
          fait.className = 'cons113-fait';
          fait.textContent = d.message || 'Fait.';
          carte.appendChild(fait);
        }
      }).catch(function (e) { b.disabled = false; dire(e.message); });
    });
  });
}());
