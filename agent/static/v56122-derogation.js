/* AxiorHub 5.6.122 (lot IE) — « Confier quand même, sous ma responsabilité ».
   Partout où s'affiche le refus « niveau de confidentialité » (rien n'a été transmis), un bouton rouge est ajouté : après confirmation de
   l'engagement affiché, le service enregistre une dérogation (compte, fournisseur du dernier refus, durée limitée, journal) ; la personne
   relance alors sa demande. « Autoriser durablement » vaut jusqu'au retrait (avertissement renforcé). Ouvert à tous les utilisateurs du cabinet (décision de l'avocat) ; le service refait le contrôle. Aucun
   contenu n'est relu ici. */
(function () {
  'use strict';
  if (window.axh56122ie) return;
  window.axh56122ie = true;
  var meta = function (n) { return (document.querySelector('meta[name="' + n + '"]') || {}).content || ''; };
  var prefix = meta('axiorhub-prefix'), csrf = meta('axiorhub-csrf');
  var MARQUE = 'ne présente pas les garanties réglées pour ce niveau de confidentialité';
  var ENGAGEMENT = 'J’ai pris connaissance du niveau de confidentialité de ma demande et des garanties du fournisseur choisi. Je décide, ' +
    'à titre exceptionnel et sous ma seule responsabilité professionnelle, de lui confier cette demande pendant 60 minutes.';
  var DURABLE = 'Attention : à partir de maintenant et jusqu’à ce que vous retiriez cette autorisation, toutes vos demandes, y compris ' +
    'stratégiques ou sensibles, pourront être confiées à ce fournisseur, quel que soit leur niveau de confidentialité. Les noms restent ' +
    'pseudonymisés, mais le fournisseur peut traiter et conserver ces demandes, y compris hors de l’Espace économique européen. Je l’autorise ' +
    'durablement, sous ma seule responsabilité professionnelle, et je sais pouvoir retirer cette autorisation à tout moment ' +
    '(Paramètres › Intelligence artificielle › Confidentialité et secret professionnel).';

  function poster(route, corps) {
    return fetch(prefix + '/api440/m56122/confidentialite/' + route, { method: 'POST', credentials: 'same-origin', cache: 'no-store',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf, Accept: 'application/json' }, body: JSON.stringify(corps) }).then(function (r) {
      return r.json().catch(function () { return { error: 'reponse_invalide', message: 'Réponse inattendue du serveur.' }; }).then(function (d) {
        if (d && d.error) throw new Error(d.message || 'Une erreur est survenue.');
        return d;
      });
    });
  }
  function bouton(hote) {
    if (hote.querySelector('[data-v122-deroger]') || (hote.nextElementSibling && hote.nextElementSibling.matches && hote.nextElementSibling.matches('.v122-derogation-bloc'))) return;
    var bloc = document.createElement('div'); bloc.className = 'v122-derogation-bloc';
    var b = document.createElement('button'); b.type = 'button'; b.className = 'ax-btn v122-derogation'; b.setAttribute('data-v122-deroger', '');
    b.textContent = 'Confier quand même, sous ma responsabilité';
    var sortie = document.createElement('p'); sortie.className = 'v122-derogation-sortie'; sortie.setAttribute('role', 'status');
    var dur = document.createElement('button'); dur.type = 'button'; dur.className = 'ax-btn ghost v122-derogation-durable';
    dur.textContent = 'Autoriser durablement ce fournisseur';
    function accorder(durable) {
      if (!window.confirm(durable ? DURABLE : ENGAGEMENT)) return;
      b.disabled = dur.disabled = true;
      poster('deroger', { engagement: true, durable: durable }).then(function (d) { sortie.textContent = d.message; b.remove(); dur.remove(); })
        .catch(function (x) { b.disabled = dur.disabled = false; sortie.textContent = x.message; });
    }
    b.addEventListener('click', function () { accorder(false); });
    dur.addEventListener('click', function () { accorder(true); });
    bloc.appendChild(b); bloc.appendChild(dur); bloc.appendChild(sortie);
    hote.insertAdjacentElement('afterend', bloc);
  }
  function chercher(racine) {
    var marche = document.createTreeWalker(racine || document.body, NodeFilter.SHOW_TEXT, null);
    var n, hotes = [];
    while ((n = marche.nextNode())) { if (n.nodeValue && n.nodeValue.indexOf(MARQUE) >= 0 && n.parentElement) hotes.push(n.parentElement); }
    hotes.forEach(bouton);
  }
  function retirer(ev) {
    var d = ev.target.closest && ev.target.closest('[data-v122-durable]');
    if (d) {   // Paramètres : « Autoriser durablement ce fournisseur, sous ma responsabilité »
      if (!window.confirm(DURABLE)) return;
      d.disabled = true;
      poster('deroger', { engagement: true, durable: true, fournisseur: d.getAttribute('data-v122-durable') }).then(function (r) {
        window.alert(r.message); window.location.reload();
      }).catch(function (x) { d.disabled = false; window.alert(x.message); });
      return;
    }
    var b = ev.target.closest && ev.target.closest('[data-v122-retirer]');
    if (!b) return;
    b.disabled = true;
    poster('retirer', { derogation: Number(b.getAttribute('data-v122-retirer')) }).then(function () {
      var li = b.closest('li'); if (li) li.remove();
    }).catch(function (x) { b.disabled = false; window.alert(x.message); });
  }
  function installer() {
    chercher(document.body);
    new MutationObserver(function (lot) {
      lot.forEach(function (m) { Array.prototype.forEach.call(m.addedNodes, function (x) {
        if (x.nodeType === 1) chercher(x); else if (x.nodeType === 3 && x.parentElement && x.nodeValue.indexOf(MARQUE) >= 0) bouton(x.parentElement);
      }); if (m.type === 'characterData' && m.target.parentElement && String(m.target.nodeValue).indexOf(MARQUE) >= 0) bouton(m.target.parentElement); });
    }).observe(document.body, { childList: true, subtree: true, characterData: true });
    document.addEventListener('click', retirer);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', installer); else installer();
})();
