/* AxiorHub 5.6.121 (lot PK) — page « Packs de droit » (/packs-de-droit, packs56121.page_html), administrateur.
   Adapter une pièce (version du cabinet), « Rétablir l'origine », « Garder ma version » (mise à jour proposée), importer un pack signé
   (archive .zip + signature .sig, vérifiés par le serveur puis proposés), chercher dans le catalogue signé, accepter ou refuser un import
   (case d'accord obligatoire). Aucun HTML venant du serveur n'est injecté : tout passe par textContent. */
(function () {
  'use strict';
  var page = document.querySelector('[data-pk121-page]');
  if (!page) { return; }
  function meta(n) { var m = document.querySelector('meta[name="' + n + '"]'); return m ? m.getAttribute('content') : ''; }
  var prefix = meta('axiorhub-prefix'), csrf = meta('axiorhub-csrf');

  function api(route, corps) {
    var opts = corps === undefined ? { credentials: 'same-origin', cache: 'no-store', headers: { Accept: 'application/json' } } : {
      method: 'POST', credentials: 'same-origin', cache: 'no-store',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf, Accept: 'application/json' }, body: JSON.stringify(corps)
    };
    return fetch(prefix + '/api440/m56121/packs/' + route, opts).then(function (r) {
      return r.json().catch(function () { return { error: 'reponse_invalide', message: 'Réponse inattendue du serveur.' }; });
    }, function () { return { error: 'reseau', message: 'Serveur injoignable : réessayez.' }; });
  }
  function dire(zone, d) {
    if (!zone) { return; }
    zone.textContent = (d && (d.message || '')) + (d && d.precision ? ' — ' + d.precision : '');
    zone.classList.toggle('pk121-erreur', !!(d && d.error));
  }
  function recharger(d, zone) {
    dire(zone, d);
    if (!d.error) { window.setTimeout(function () { window.location.reload(); }, 600); }
  }

  var piece = page.querySelector('.pk121-piece');
  if (piece) {
    var sortie = piece.querySelector('.pk121-sortie');
    var base = { code: piece.getAttribute('data-pk121-code'), nom: piece.getAttribute('data-pk121-nom'),
                 numero: parseInt(piece.getAttribute('data-pk121-numero') || '0', 10) };
    var form = piece.querySelector('[data-pk121-adapter]');
    if (form) {
      form.addEventListener('submit', function (ev) {
        ev.preventDefault();
        var corps = { code: base.code, nom: base.nom, numero: base.numero, contenu: form.elements.contenu.value, motif: form.elements.motif.value };
        api('adapter', corps).then(function (d) { recharger(d, sortie); });
      });
    }
    piece.querySelectorAll('[data-pk121-action]').forEach(function (b) {
      b.addEventListener('click', function () {
        b.disabled = true;
        api(b.getAttribute('data-pk121-action'), { code: base.code, nom: base.nom, numero: base.numero }).then(function (d) { b.disabled = false; recharger(d, sortie); });
      });
    });
  }

  // 5.6.123 : « Proposer une modification » — fichier à télécharger et demande pré-remplie sur GitHub ; rien n'est envoyé par AxiorHub.
  var propose = page.querySelector('[data-pk123-form]');
  if (propose && piece) {
    var resultat = page.querySelector('[data-pk123-resultat]');
    propose.addEventListener('submit', function (ev) {
      ev.preventDefault();
      var bouton = propose.querySelector('button[type=submit]');
      bouton.disabled = true;
      var sources = propose.elements.sources.value.split(/\r?\n/).map(function (s) { return s.trim(); }).filter(Boolean);
      api('proposer', { code: piece.getAttribute('data-pk121-code'), nom: piece.getAttribute('data-pk121-nom'), motif: propose.elements.motif.value,
                        sources: sources, signature: propose.elements.signature.value }).then(function (d) {
        bouton.disabled = false;
        resultat.textContent = '';
        var texte = document.createElement('span');
        texte.textContent = (d.message || '') + (d.precision ? ' — ' + d.precision : '');
        resultat.appendChild(texte);
        resultat.classList.toggle('pk121-erreur', !!d.error);
        if (d.error || !d.proposition) { return; }
        var lien = document.createElement('a');
        lien.href = URL.createObjectURL(new Blob([d.proposition], { type: 'application/json' }));
        lien.download = d.fichier;
        lien.textContent = 'Télécharger la proposition';
        var demande = document.createElement('a');
        demande.href = /^https:\/\/github\.com\//.test(d.demande) ? d.demande : '#';
        demande.target = '_blank';
        demande.rel = 'noopener noreferrer';
        demande.textContent = 'Ouvrir la demande sur GitHub';
        resultat.appendChild(document.createElement('br'));
        resultat.appendChild(lien);
        resultat.appendChild(document.createTextNode(' · '));
        resultat.appendChild(demande);
      });
    });
  }

  var test = page.querySelector('[data-ax-test]');
  if (test) {
    test.addEventListener('click', function () {
      function val(k) { return page.querySelector('[data-ax-' + k + ']').value; }
      var r = page.querySelector('[data-ax-result]');
      test.disabled = true;
      api('simuler', {code: val('law'), instruction: val('task'), etat: val('state'), canton: val('canton')}).then(function (d) {
        var x = d.choix || {};
        r.textContent = [d.message, (x.skills || []).join(', '), (x.templates || []).join(', '), (x.knowledge || []).join(', ')].filter(Boolean).join(' — ');
      }).finally(function () { test.disabled = false; });
    });
  }
  var imports = page.querySelector('.pk121-imports');
  if (imports) {
    var sortieI = imports.querySelector('.pk121-sortie');
    function lire(fichier) {
      return new Promise(function (ok, ko) {
        if (!fichier) { ko(); return; }
        var r = new FileReader();
        r.onload = function () { var s = String(r.result || ''); ok(s.slice(s.indexOf(',') + 1)); };
        r.onerror = ko;
        r.readAsDataURL(fichier);
      });
    }
    var fi = imports.querySelector('[data-pk121-importer]');
    fi.addEventListener('submit', function (ev) {
      ev.preventDefault();
      Promise.all([lire(fi.elements.archive.files[0]), lire(fi.elements.signature.files[0])]).then(function (x) {
        return api('importer', { archive: x[0], signature: x[1] });
      }, function () { return { error: 'fichier', message: 'Choisissez l’archive du pack et sa signature.' }; }).then(function (d) { recharger(d, sortieI); });
    });
    imports.querySelectorAll('[data-pk121-decider]').forEach(function (b) {
      b.addEventListener('click', function () {
        var li = b.closest('[data-pk121-import]');
        var accord = li.querySelector('[data-pk121-confirme]');
        api('decider', { id: li.getAttribute('data-pk121-import'), decision: b.getAttribute('data-pk121-decider'), confirme: !!(accord && accord.checked) })
          .then(function (d) { recharger(d, sortieI); });
      });
    });
    var offres = imports.querySelector('.pk121-offres');
    imports.querySelector('[data-pk121-catalogue]').addEventListener('click', function () {
      api('catalogue/rechercher', {}).then(function (d) {
        dire(sortieI, d);
        offres.textContent = '';
        (d.offres || []).forEach(function (o) {
          var li = document.createElement('li');
          li.textContent = o.code + ' — version ' + o.version + (o.version_actuelle ? ' (en service : ' + o.version_actuelle + ') ' : ' (nouveau) ');
          var b = document.createElement('button');
          b.type = 'button'; b.className = 'ax-btn ghost'; b.textContent = 'Télécharger et vérifier';
          b.addEventListener('click', function () { api('catalogue/recuperer', { code: o.code }).then(function (r) { recharger(r, sortieI); }); });
          li.appendChild(b);
          offres.appendChild(li);
        });
      });
    });
  }
}());
