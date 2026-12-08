/* AxiorHub 5.6.119 (lot D1) — Paramètres › Connexions › « Accueil administratif : moteur téléphonique » (administrateur).
   « Vérifier l'état de Fonoster » (joignable ou non, adresse locale seulement) et « Appel d'essai » (appel SIMULÉ depuis un numéro
   fictif du banc : aucun appel réel, aucune tâche créée). Tout est construit en nœuds de texte : aucun HTML venant du serveur. */
(function () {
  'use strict';
  if (window.__axiorhub56119fon) return;
  window.__axiorhub56119fon = true;
  var racine = document.getElementById('fonoster56119');
  if (!racine) return;
  var meta = function (n) { return (document.querySelector('meta[name="' + n + '"]') || {}).content || ''; };
  var prefix = meta('axiorhub-prefix'), csrf = meta('axiorhub-csrf');
  var API = prefix + '/api440/m56119/fonoster/';
  var zone = document.getElementById('f119-resultat'), cellule = document.getElementById('f119-joignable');
  function el(tag, cls, text) { var n = document.createElement(tag); if (cls) n.className = cls; if (text !== undefined) n.textContent = text; return n; }
  function lire(r) {
    return r.json().catch(function () { return { error: 'reponse_invalide', message: 'Réponse inattendue du serveur.' }; })
      .then(function (d) { if ((d && d.error) || !r.ok) throw new Error((d && (d.message || d.error)) || ('HTTP ' + r.status)); return d; });
  }
  function poster(route) {
    return fetch(API + route, { method: 'POST', credentials: 'same-origin', cache: 'no-store',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }, body: '{}' }).then(lire);
  }
  function avis(texte, erreur) {
    zone.textContent = '';
    zone.appendChild(el('p', erreur ? 'ax-alert f119-erreur' : 'notice f119-avis', texte));
  }
  function etat(d) {
    if (cellule) {
      cellule.textContent = d.joignable ? 'joignable' : 'non joignable';
      cellule.setAttribute('data-etat', d.joignable ? 'joignable' : 'injoignable');
    }
    avis(d.message || '', !d.joignable);
    var ul = el('ul', 'f119-details');
    ul.appendChild(el('li', '', 'Écoute de la parole : ' + (d.reconnaissance === 'locale' ? 'locale (dictée du cabinet)'
      : d.reconnaissance === 'fonoster' ? 'service vocal externe (autorisé)' : 'clavier seulement')));
    if (d.reconnaissance_motif) ul.appendChild(el('li', 'ax-muted', d.reconnaissance_motif));
    ul.appendChild(el('li', '', 'Voix de l’accueil : ' + (d.voix === 'locale' ? 'voix installée sur le serveur'
      : d.voix === 'fonoster' ? 'service vocal externe (autorisé)' : 'aucune voix disponible')));
    ul.appendChild(el('li', '', 'Enregistrement des appels : non proposé.'));
    if (d.annonce_twilio) ul.appendChild(el('li', 'ax-alert', 'L’annonce du cabinet cite encore Twilio : modifiez-la dans « Accueil administratif ».'));
    zone.appendChild(ul);
  }
  function essai(d) {
    avis(d.message || '', !d.ok);
    var ol = el('ol', 'f119-etapes');
    (d.etapes || []).forEach(function (x) {
      var li = el('li', x.ok ? 'f119-ok' : 'f119-ko');
      li.setAttribute('data-ok', x.ok ? '1' : '0');
      var marque = el('span', 'f119-marque', x.ok ? '✓ ' : '✗ ');
      marque.setAttribute('aria-label', x.ok ? 'réussi' : 'échec');
      li.appendChild(marque);
      li.appendChild(el('span', '', x.libelle));
      ol.appendChild(li);
    });
    zone.appendChild(ol);
  }
  racine.addEventListener('click', function (ev) {
    var b = ev.target.closest('[data-f119]');
    if (!b || b.disabled) return;
    var action = b.getAttribute('data-f119');
    b.disabled = true;
    avis(action === 'essai' ? 'Appel d’essai simulé en cours…' : 'Vérification en cours…');
    poster(action).then(action === 'essai' ? essai : etat)
      .catch(function (x) { avis(x.message, true); })
      .then(function () { b.disabled = false; });
  });
})();
