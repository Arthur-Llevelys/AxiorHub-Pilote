/* 5.6.120 (lot S2) : section « Messagerie Microsoft 365 / Outlook.com sans mot de passe » de Paramètres › Connexions.
   Poste : ouvre la page Microsoft (PKCE, retour localhost) ; serveur : code d'appareil suivi au rythme demandé par Microsoft.
   Tests sans effet (lecture : liste des dossiers ; envoi : authentification seule, aucun message). Aucun jeton ne passe par cette page. */
(function () {
  'use strict';
  var meta = function (n) { var m = document.querySelector('meta[name="' + n + '"]'); return m ? m.getAttribute('content') : ''; };
  var prefix = meta('axiorhub-prefix') || '', csrf = meta('axiorhub-csrf');
  var section = document.getElementById('messagerie56120');
  if (!section || section.getAttribute('data-mm120-pret')) { return; }
  section.setAttribute('data-mm120-pret', '1');
  var retour = section.querySelector('.mm120-retour');

  function dire(texte, ok) {
    if (!retour) { return; }
    retour.textContent = texte;
    retour.setAttribute('data-mm120-resultat', ok === true ? 'ok' : (ok === false ? 'echec' : ''));
  }

  function post(route, body) {
    return fetch(prefix + '/api440/m56120/messagerie/' + route, { method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }, body: JSON.stringify(body || {}) })
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (j) { if (!r.ok) { throw new Error(j.message || j.error || ('HTTP ' + r.status)); } return j; }); });
  }

  var minuterie = null, fluxCourant = null;
  function arreter() { if (minuterie) { clearTimeout(minuterie); minuterie = null; } fluxCourant = null; }

  function afficherCode(out) {
    if (!retour) { return; }
    retour.textContent = '';
    var p = document.createElement('p');
    p.className = 'm103-code';
    p.appendChild(document.createTextNode('Code à saisir : '));
    var fort = document.createElement('strong');
    fort.textContent = out.code;
    p.appendChild(fort);
    p.appendChild(document.createTextNode(' sur '));
    var a = document.createElement('a');
    a.href = out.adresse; a.target = '_blank'; a.rel = 'noopener noreferrer'; a.textContent = out.adresse;
    p.appendChild(a);
    retour.appendChild(p);
    var attente = document.createElement('p');
    attente.className = 'ax-muted mm120-attente';
    attente.textContent = 'En attente de votre saisie sur la page Microsoft…';
    retour.appendChild(attente);
  }

  function suivre(flux, intervalle) {
    var delai = Math.max(5, parseInt(intervalle, 10) || 5) * 1000;
    if (minuterie) { clearTimeout(minuterie); }
    fluxCourant = flux;
    minuterie = setTimeout(function () {
      minuterie = null;
      if (flux !== fluxCourant) { return; }
      post('appareil/sonder', { flux: flux }).then(function (out) {
        if (flux !== fluxCourant) { return; }
        if (out.etat === 'en_attente') {
          var a = section.querySelector('.mm120-attente');
          if (a) { a.textContent = out.message || 'En attente…'; }
          suivre(flux, out.intervalle || intervalle);
        } else if (out.etat === 'accepte') {
          dire(out.message || 'Messagerie Microsoft reliée.', true);
          setTimeout(function () { window.location.reload(); }, 1200);
        } else {
          fluxCourant = null;
          dire(out.message || 'Connexion non aboutie.', false);
        }
      }, function (err) { if (flux === fluxCourant) { dire(err.message, false); } });
    }, delai);
  }

  var form = section.querySelector('form[data-mm120="connexion"]');
  if (form) {
    form.addEventListener('submit', function (ev) {
      ev.preventDefault();
      var caps = Array.prototype.map.call(form.querySelectorAll('input[name="capacites"]:checked'), function (i) { return i.value; });
      if (!caps.length) { dire('Cochez la lecture, l’envoi ou les deux.', false); return; }
      arreter();
      dire('Préparation de la connexion…');
      post('connexion', { capacites: caps }).then(function (out) {
        if (out.mode === 'pkce' && out.url) {
          dire('La page Microsoft s’ouvre dans un nouvel onglet. Connectez-vous avec le compte de la boîte, puis revenez ici et rechargez la page.');
          window.open(out.url, '_blank', 'noopener');
        } else if (out.mode === 'appareil') {
          afficherCode(out);
          suivre(out.flux, out.intervalle);
        }
      }, function (err) { dire(err.message, false); });
    });
  }

  Array.prototype.forEach.call(section.querySelectorAll('button[data-mm120]'), function (bouton) {
    var route = bouton.getAttribute('data-mm120');
    bouton.addEventListener('click', function () {
      if (route === 'deconnecter') { arreter(); }
      var corps = route === 'mode' ? { mode: bouton.getAttribute('data-mm120-valeur') } : {};
      bouton.disabled = true;
      dire(route.indexOf('tester/') === 0 ? 'Essai en cours…' : 'Un instant…');
      post(route, corps).then(function (out) {
        bouton.disabled = false;
        dire(out.message || 'Fait.', true);
        if (route === 'deconnecter' || route === 'mode') { setTimeout(function () { window.location.reload(); }, 1500); }
      }, function (err) { bouton.disabled = false; dire(err.message, false); });
    });
  });

  var enCours = section.querySelector('[data-mm120-flux]');
  if (enCours) { suivre(enCours.getAttribute('data-mm120-flux'), enCours.getAttribute('data-mm120-intervalle')); }
}());
