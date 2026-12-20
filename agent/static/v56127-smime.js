/* AxiorHub 5.6.127 (lot MC, S/MIME) — Paramètres › Courriels : installer le certificat (.p12 lu dans le navigateur et envoyé au serveur avec
   la phrase de passe, qui n'est pas gardée), signer par défaut, retirer le certificat, retirer un certificat du carnet. */
(function () {
  'use strict';
  var zone = document.querySelector('[data-smime127]');
  if (!zone) return;
  function meta(n) { var m = document.querySelector('meta[name="' + n + '"]'); return m ? m.getAttribute('content') || '' : ''; }
  var prefix = meta('axiorhub-prefix'), csrf = meta('axiorhub-csrf');
  var statut = zone.querySelector('[data-smime127-statut]');
  function dire(t) { if (statut) statut.textContent = t; }
  function poster(route, corps) {
    return fetch(prefix + '/api440/m56127/smime/' + route, { method: 'POST', credentials: 'same-origin', cache: 'no-store',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf, 'Accept': 'application/json' }, body: JSON.stringify(corps) })
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (j) { if (!r.ok) throw new Error(j.message || 'Action non confirmée.'); return j; }); });
  }
  function fin(j) { dire(j.message || 'Enregistré.'); window.setTimeout(function () { window.location.reload(); }, 900); }
  var form = zone.querySelector('[data-smime127-import]');
  if (form) form.addEventListener('submit', function (ev) {
    ev.preventDefault();
    var fichier = form.querySelector('input[type=file]').files[0];
    if (!fichier) return;
    var lecteur = new FileReader();
    lecteur.onload = function () {
      var octets = new Uint8Array(lecteur.result), binaire = '';
      for (var i = 0; i < octets.length; i++) binaire += String.fromCharCode(octets[i]);
      var phrase = form.querySelector('input[name=phrase]');
      dire('Installation…');
      poster('importer', { fichier: btoa(binaire), phrase: phrase.value }).then(fin).catch(function (e) { dire(e.message); })
        .then(function () { phrase.value = ''; });
    };
    lecteur.readAsArrayBuffer(fichier);
  });
  zone.addEventListener('click', function (ev) {
    var b = ev.target.closest('[data-smime127-retirer],[data-smime127-oublier]');
    if (!b) return;
    if (b.hasAttribute('data-smime127-retirer')) {
      if (!window.confirm('Retirer le certificat de ce compte ? La clé privée sera effacée du coffre d’AxiorHub (gardez votre fichier .p12).')) return;
      poster('retirer', {}).then(fin).catch(function (e) { dire(e.message); });
    } else {
      poster('oublier', { courriel: b.getAttribute('data-smime127-oublier') }).then(fin).catch(function (e) { dire(e.message); });
    }
  });
  var defaut = zone.querySelector('[data-smime127-defaut]');
  if (defaut) defaut.addEventListener('change', function () {
    poster('regler', { signer_par_defaut: defaut.checked ? 'on' : '' }).then(function (j) { dire(j.message); }).catch(function (e) { dire(e.message); });
  });
})();
