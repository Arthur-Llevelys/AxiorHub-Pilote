/* AxiorHub 5.6.122 (lot CJ5, cahier § 39, A1 à A3) — Synthèse du dossier : « Vérifier à la date du contrat », « Contrôler le prix » et
   relevé d'un registre étranger (Suisse, Belgique, États-Unis). Aucun modèle, aucun appel à un registre : le service contrôle et compare ;
   les fragments affichés sont produits (et échappés) par le service. Seuls les champs cochés sont reportés sur la fiche de la partie. */
(function () {
  'use strict';
  if (window.axh56122cj5) return;
  window.axh56122cj5 = true;
  var meta = function (n) { return (document.querySelector('meta[name="' + n + '"]') || {}).content || ''; };
  var prefix = meta('axiorhub-prefix'), csrf = meta('axiorhub-csrf');

  function poster(chemin, corps) {
    return fetch(prefix + '/api440/m56122/controles/' + chemin, { method: 'POST', credentials: 'same-origin', cache: 'no-store',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf, Accept: 'application/json' }, body: JSON.stringify(corps) }).then(function (r) {
      return r.json().catch(function () { return { error: 'reponse_invalide', message: 'Réponse inattendue du serveur.' }; }).then(function (d) {
        if (r.status === 401) throw new Error('Votre session a expiré : reconnectez-vous.');
        if (d && d.error) throw new Error(d.message || 'Une erreur est survenue.');
        return d;
      });
    });
  }
  function cle() {
    var a = new Uint8Array(16); window.crypto.getRandomValues(a);
    return Array.prototype.map.call(a, function (x) { return ('0' + x.toString(16)).slice(-2); }).join('');
  }
  function valeur(form, nom) { var x = form.querySelector('[name="' + nom + '"]'); return x ? (x.type === 'checkbox' ? x.checked : x.value) : ''; }
  function message(sortie, texte, classe) { sortie.textContent = ''; var p = document.createElement('p'); p.className = classe || 'v122-erreur'; p.textContent = texte; sortie.appendChild(p); }

  function corps(form, route) {
    if (route === 'date') return { reference: valeur(form, 'reference'), date_contrat: valeur(form, 'date_contrat'), date_comparaison: valeur(form, 'date_comparaison') };
    if (route === 'prix') {
      var saisies = {};
      Array.prototype.forEach.call(form.querySelectorAll('[data-poste]'), function (fs) {
        var x = {};
        ['montant', 'devise', 'date', 'clause', 'emplacement'].forEach(function (k) { x[k] = valeur(fs, k); });
        saisies[fs.getAttribute('data-poste')] = x;
      });
      return { saisies: saisies, mode: valeur(form, 'mode'), ajout_tresorerie: valeur(form, 'ajout_tresorerie') };
    }
    var champs = {};
    ['nom', 'adresse', 'canton', 'pouvoirs'].forEach(function (k) { champs[k] = valeur(form, k); });
    return { partie: valeur(form, 'partie'), pays: valeur(form, 'pays'), numero: valeur(form, 'numero'), url: valeur(form, 'url'), lu_le: valeur(form, 'lu_le'), champs: champs };
  }

  function brancher(panneau) {
    var dossier = panneau.getAttribute('data-v122-controles');
    Array.prototype.forEach.call(panneau.querySelectorAll('form[data-v122-route]'), function (form) {
      var route = form.getAttribute('data-v122-route'), sortie = form.querySelector('.v122-sortie');
      form.addEventListener('submit', function (ev) {
        ev.preventDefault();
        var envoi = corps(form, route), bouton = form.querySelector('button[type="submit"]');
        bouton.disabled = true;
        message(sortie, 'Contrôle en cours…', 'ax-muted');
        poster(encodeURIComponent(dossier) + '/' + route, envoi).then(function (d) {
          sortie.innerHTML = d.html || '';
          var appliquer = sortie.querySelector('[data-v122-appliquer]');
          if (appliquer) appliquer.addEventListener('click', function () {
            var retenus = Array.prototype.map.call(sortie.querySelectorAll('input[name="retenus"]:checked'), function (x) { return x.value; });
            var suite = Object.assign({}, envoi, { retenus: retenus, version: d.partie && d.partie.version, cle: cle() });
            appliquer.disabled = true;
            poster(encodeURIComponent(dossier) + '/registre/appliquer', suite).then(function (r) {
              message(sortie, r.message, 'v122-ok');
            }).catch(function (x) { appliquer.disabled = false; message(sortie, x.message); });
          });
        }).catch(function (x) { message(sortie, x.message); }).then(function () { bouton.disabled = false; });
      });
    });
  }
  function installer() { Array.prototype.forEach.call(document.querySelectorAll('[data-v122-controles]'), brancher); }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', installer); else installer();
})();
