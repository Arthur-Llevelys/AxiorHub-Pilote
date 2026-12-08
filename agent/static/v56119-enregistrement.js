/* AxiorHub 5.6.119 (lot A4) — Paramètres › Profils de sites › « Enregistrer un parcours » (administrateur).
   Démarrer (le navigateur supervisé s'ouvre sur le site), suivre le relevé (écrans, étapes), « Terminer l'enregistrement », comparer le
   brouillon au profil existant, « Enregistrer comme nouvelle version » (jamais activée). Tout est construit en nœuds de texte : aucun HTML
   venant du serveur n'est injecté. */
(function () {
  'use strict';
  if (window.__axiorhub56119enr) return;
  window.__axiorhub56119enr = true;
  var racine = document.getElementById('enregistrement-parcours');
  if (!racine) return;
  var meta = function (n) { return (document.querySelector('meta[name="' + n + '"]') || {}).content || ''; };
  var prefix = meta('axiorhub-prefix'), csrf = meta('axiorhub-csrf');
  var API = prefix + '/api440/m56119/enregistrement/';
  var etatZone = document.getElementById('n119e-etat'), zone = document.getElementById('n119e-brouillon');
  var form = racine.querySelector('form[data-n119e="demarrer"]');
  var minuteur = null;
  function el(tag, cls, text) { var n = document.createElement(tag); if (cls) n.className = cls; if (text !== undefined) n.textContent = text; return n; }
  function lire(r) {
    return r.json().catch(function () { return { error: 'reponse_invalide', message: 'Réponse inattendue du serveur.' }; })
      .then(function (d) { if ((d && d.error) || !r.ok) throw new Error((d && (d.message || d.error)) || ('HTTP ' + r.status)); return d; });
  }
  function poster(route, corps) {
    return fetch(API + route, { method: 'POST', credentials: 'same-origin', cache: 'no-store',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }, body: JSON.stringify(corps || {}) }).then(lire);
  }
  function obtenir(route) { return fetch(API + route, { credentials: 'same-origin', cache: 'no-store' }).then(lire); }
  function avis(texte, erreur) {
    etatZone.textContent = '';
    etatZone.appendChild(el('p', erreur ? 'ax-alert n119e-erreur' : 'notice n119e-avis', texte));
  }
  function bouton(texte, cls, action) { var b = el('button', 'ax-btn ' + (cls || ''), texte); b.type = 'button'; b.addEventListener('click', action); return b; }

  function suivre(d) {
    var e = d.enregistrement || {};
    if (!e.en_cours) { if (minuteur) { clearInterval(minuteur); minuteur = null; } return; }
    etatZone.textContent = '';
    etatZone.appendChild(el('p', 'n119e-encours', 'Enregistrement en cours sur ' + e.origine + ' : ' + e.ecrans + ' écran(s), ' + e.etapes
      + ' étape(s) relevée(s). Agissez dans la fenêtre du navigateur ; rien de ce que vous tapez n’est lu.'));
    var fin = bouton('Terminer l’enregistrement', '', function () {
      fin.disabled = true;
      poster('terminer', {}).then(function (b) { if (minuteur) { clearInterval(minuteur); minuteur = null; } avis(b.message); afficher(b); })
        .catch(function (x) { fin.disabled = false; avis(x.message, true); });
    });
    etatZone.appendChild(fin);
    if (!minuteur) minuteur = setInterval(function () { obtenir('etat').then(suivre).catch(function () {}); }, 2000);
  }

  function liste(v) {
    if (Array.isArray(v)) { var ul = el('ul'); v.forEach(function (x) { ul.appendChild(el('li', '', String(x))); }); return ul; }
    return el('span', '', String(v));
  }
  var SECRETS = { mot_de_passe: 'mot de passe', code: 'code', carte: 'carte bancaire', iban: 'IBAN' };
  var LIBELLES = { version: 'Version', nom: 'Nom', etat: 'État', origines: 'Sites', agent_peut: 'L’agent peut', reserve_avocat: 'Réservé à l’avocat',
    reperes: 'Repères', interdites: 'Opérations interdites', connexion: 'Connexion', preuves: 'Preuves', avertissements: 'À retenir',
    controle: 'Contrôle déterminant', parcours: 'Parcours' };
  function afficher(b) {
    zone.textContent = '';
    var tete = el('h3', '', 'Brouillon « ' + b.brouillon.nom + ' », version ' + b.brouillon.version + (b.existant ? ' (profil existant : ' + b.existant + ')' : ' (nouveau profil)'));
    zone.appendChild(tete);
    var etapes = (b.releve && b.releve.etapes) || [];
    if (etapes.length) {
      zone.appendChild(el('p', 'n119e-sous-titre', 'Étapes relevées (' + etapes.length + ')'));
      var ol = el('ol', 'n119e-etapes');
      etapes.forEach(function (x) {
        var quoi = x.secret ? 'Champ secret (' + (SECRETS[x.secret] || 'secret') + ') : rempli par vous, jamais nommé ni lu'
          : (x.action === 'clic' ? 'Clic : « ' + x.nom + ' »' : x.action === 'choix' ? 'Choix dans « ' + x.nom + ' »' : 'Champ rempli : « ' + x.nom + ' »');
        ol.appendChild(el('li', '', quoi));
      });
      zone.appendChild(ol);
    }
    var table = el('table', 'n119e-table n119e-comparaison');
    var tr = el('tr'); ['Rubrique', 'Profil existant', 'Brouillon'].forEach(function (t) { tr.appendChild(el('th', '', t)); });
    var thead = el('thead'); thead.appendChild(tr); table.appendChild(thead);
    var tbody = el('tbody');
    (b.comparaison || []).forEach(function (c) {
      var ligne = el('tr'); ligne.setAttribute('data-cle', c.cle);
      ligne.appendChild(el('th', '', LIBELLES[c.cle] || c.cle));
      var a = el('td'); a.appendChild(liste(c.avant)); ligne.appendChild(a);
      var n = el('td'); n.appendChild(liste(c.apres)); ligne.appendChild(n);
      tbody.appendChild(ligne);
    });
    table.appendChild(tbody);
    var enveloppe = el('div', 'table'); enveloppe.appendChild(table); zone.appendChild(enveloppe);
    if (b.etat !== 'version') {
      var v = bouton('Enregistrer comme nouvelle version', '', function () {
        v.disabled = true;
        poster('version', { id: b.id }).then(function (r) { avis(r.message); v.remove(); })
          .catch(function (x) { v.disabled = false; avis(x.message, true); });
      });
      zone.appendChild(v);
    } else {
      zone.appendChild(el('p', 'ax-muted', 'Version enregistrée, non activée.'));
    }
  }

  if (form) form.addEventListener('submit', function (ev) {
    ev.preventDefault();
    var b = form.querySelector('button[type="submit"]'); b.disabled = true;
    poster('demarrer', { origine: form.elements.origine.value }).then(function (d) { avis(d.message); return obtenir('etat'); }).then(suivre)
      .catch(function (x) { avis(x.message, true); }).then(function () { b.disabled = false; });
  });
  racine.addEventListener('click', function (ev) {
    var b = ev.target.closest && ev.target.closest('[data-n119e-ouvrir]');
    if (!b) return;
    obtenir('brouillon/' + b.getAttribute('data-n119e-ouvrir')).then(afficher).catch(function (x) { avis(x.message, true); });
  });
  obtenir('etat').then(suivre).catch(function () {});
})();
