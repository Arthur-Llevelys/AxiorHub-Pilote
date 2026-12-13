/* AxiorHub 5.6.121 (lot MC) — page « Importer vos modèles » (/modeles-cadre, modeles_cadre56121.page_html).
   Import par lot : un identifiant de lot, puis chaque .docx envoyé tel quel, l'un après l'autre (nombre et taille bornés ici ET relus par le
   serveur) ; chaque fichier est analysé et inscrit « à relire ». La décision se prend modèle par modèle (accepter, corriger, écarter) :
   aucune validation en masse. Tout texte venant du serveur est inséré par textContent. */
(function () {
  'use strict';
  if (window.axh56121mc) return;
  window.axh56121mc = true;
  var meta = function (n) { return (document.querySelector('meta[name="' + n + '"]') || {}).content || ''; };
  var prefix = meta('axiorhub-prefix'), csrf = meta('axiorhub-csrf');
  var base = prefix + '/api440/m56121/mc/';

  function lire(r) {
    return r.json().catch(function () { return { error: 'reponse_invalide', message: 'Réponse inattendue du serveur.' }; }).then(function (d) {
      if (d && d.error) { var x = new Error(d.message || 'Une erreur est survenue.'); x.code = d.error; throw x; }
      return d;
    });
  }
  function cle() {
    var a = new Uint8Array(12);
    (window.crypto || window.msCrypto).getRandomValues(a);
    return 'mc121-' + Array.prototype.map.call(a, function (b) { return ('0' + b.toString(16)).slice(-2); }).join('');
  }
  function statut(zone, texte) { if (zone) zone.textContent = texte; }

  function importer(form) {
    var champ = form.querySelector('[data-mc121-fichiers]'), zone = form.querySelector('[data-mc121-statut-import]');
    var fichiers = Array.prototype.slice.call(champ.files || []);
    var max = parseInt(champ.getAttribute('data-max'), 10) || 20, maxOctets = parseInt(champ.getAttribute('data-max-octets'), 10) || 10000000;
    if (!fichiers.length) { statut(zone, 'Choisissez un ou plusieurs modèles Word (.docx).'); return; }
    if (fichiers.length > max) { statut(zone, 'Lot trop grand : ' + max + ' fichiers au plus par import.'); return; }
    var trop = fichiers.filter(function (f) { return f.size > maxOctets || !/\.docx$/i.test(f.name); });
    if (trop.length) { statut(zone, 'Fichier refusé (Word .docx, ' + Math.round(maxOctets / 1000000) + ' Mo au plus) : ' + trop.map(function (f) { return f.name; }).join(', ')); return; }
    var bouton = form.querySelector('button[type=submit]');
    bouton.disabled = true;
    var faits = 0, refus = [];
    fetch(base + 'lot', { credentials: 'same-origin', cache: 'no-store' }).then(lire).then(function (d) {
      var suite = Promise.resolve();
      fichiers.forEach(function (f, i) {
        suite = suite.then(function () {
          statut(zone, 'Analyse du modèle ' + (i + 1) + ' sur ' + fichiers.length + ' : ' + f.name + '…');
          return fetch(base + 'importer?' + new URLSearchParams({ lot: d.lot, nom: f.name, cle: cle() }).toString(), {
            method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/octet-stream', 'X-CSRF-Token': csrf }, body: f
          }).then(lire).then(function () { faits += 1; }, function (err) { refus.push(f.name + ' : ' + err.message); });
        });
      });
      return suite;
    }).then(function () {
      statut(zone, faits + ' modèle(s) analysé(s), à relire un par un.' + (refus.length ? ' Refusé(s) : ' + refus.join(' ; ') : ''));
      if (faits) window.setTimeout(function () { window.location.reload(); }, refus.length ? 2500 : 600);
      else bouton.disabled = false;
    }, function (err) { statut(zone, err.message); bouton.disabled = false; });
  }

  function decider(form, decision) {
    var zone = form.querySelector('.mc121-statut');
    var donnees = { id: form.getAttribute('data-mc121-decision'), revision: parseInt(form.getAttribute('data-revision'), 10), decision: decision };
    ['nom', 'nature', 'type_acte', 'droit', 'langue', 'motif'].forEach(function (n) { var c = form.elements[n]; if (c) donnees[n] = c.value; });
    Array.prototype.forEach.call(form.querySelectorAll('button'), function (b) { b.disabled = true; });
    fetch(base + 'decider', {
      method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }, body: JSON.stringify(donnees)
    }).then(lire).then(function (d) {
      statut(zone, d.message || 'Décision enregistrée.');
      window.setTimeout(function () { window.location.reload(); }, 800);
    }, function (err) {
      statut(zone, err.message);
      Array.prototype.forEach.call(form.querySelectorAll('button'), function (b) { b.disabled = false; });
    });
  }

  function monter() {
    var imp = document.querySelector('[data-mc121-import]');
    if (imp) imp.addEventListener('submit', function (ev) { ev.preventDefault(); importer(imp); });
    Array.prototype.forEach.call(document.querySelectorAll('form[data-mc121-decision]'), function (form) {
      var choisi = 'accepter';
      Array.prototype.forEach.call(form.querySelectorAll('button[name=decision]'), function (b) {
        b.addEventListener('click', function () { choisi = b.value; });
      });
      form.addEventListener('submit', function (ev) { ev.preventDefault(); decider(form, (ev.submitter && ev.submitter.value) || choisi); });
    });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', monter); else monter();
})();
