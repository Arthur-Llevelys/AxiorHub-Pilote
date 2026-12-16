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
    var dossier = form.querySelector('[data-mc121-dossier]');
    var max = parseInt(champ.getAttribute('data-max'), 10) || 20, maxOctets = parseInt(champ.getAttribute('data-max-octets'), 10) || 10000000;
    // 5.6.122 (lot MT4) : un dossier entier (sous-dossiers compris) ; envoi par lots de « max » fichiers ; fichiers déjà importés écartés
    var tous = Array.prototype.slice.call(champ.files || []).concat(Array.prototype.slice.call((dossier && dossier.files) || []));
    var ignores = tous.filter(function (f) { return !/\.(docx|doc|rtf|odt|pdf)$/i.test(f.name) || /^~\$/.test(f.name); });
    var fichiers = tous.filter(function (f) { return ignores.indexOf(f) < 0; });
    if (!fichiers.length) { statut(zone, 'Choisissez un ou plusieurs modèles, ou un dossier (Word, RTF, OpenDocument ou PDF).'); return; }
    var trop = fichiers.filter(function (f) { return f.size > maxOctets; });
    var vides = fichiers.filter(function (f) { return f.size === 0; });     // fichier non synchronisé (disponible en ligne seulement)
    fichiers = fichiers.filter(function (f) { return f.size <= maxOctets && f.size > 0; });
    var bouton = form.querySelector('button[type=submit]');
    bouton.disabled = true;
    var faits = 0, refus = trop.map(function (f) { return f.name + ' : plus de ' + Math.round(maxOctets / 1000000) + ' Mo'; }).concat(
      vides.map(function (f) { return f.name + ' : fichier vide (non synchronisé ?)'; })), doublons = [];
    var lots = [];
    for (var k = 0; k < fichiers.length; k += max) lots.push(fichiers.slice(k, k + max));
    var suite = Promise.resolve(), rang = 0;
    lots.forEach(function (paquet) {
      suite = suite.then(function () {
        return fetch(base + 'lot', { credentials: 'same-origin', cache: 'no-store' }).then(lire).then(function (d) {
          var s = Promise.resolve();
          paquet.forEach(function (f) {
            s = s.then(function () {
              rang += 1;
              statut(zone, 'Analyse du modèle ' + rang + ' sur ' + fichiers.length + ' : ' + f.name + '…');
              var rel = (f.webkitRelativePath || '').split('/');       // dossier d'origine (série d'actes) : aide à reconnaître le type
              var q = { lot: d.lot, nom: f.name, cle: cle() };
              if (rel.length > 1) q.dossier = rel[rel.length - 2];
              return fetch(base + 'importer?' + new URLSearchParams(q).toString(), {
                method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/octet-stream', 'X-CSRF-Token': csrf }, body: f
              }).then(lire).then(function (r) { if (r && r.doublon) doublons.push(f.name); else faits += 1; }, function (err) { refus.push(f.name + ' : ' + err.message); });
            });
          });
          return s;
        });
      });
    });
    suite.then(function () {
      statut(zone, faits + ' modèle(s) analysé(s), à relire un par un.' + (doublons.length ? ' Déjà importé(s) : ' + doublons.length + '.' : '') +
        (ignores.length ? ' Fichiers d’un autre format ignorés : ' + ignores.length + '.' : '') + (refus.length ? ' Refusé(s) : ' + refus.join(' ; ') : ''));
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

  // 5.6.122 (lot MT3) : blancs du modèle → zones à remplir (tableau par famille ; un même nom = une seule réponse)
  function el(tag, attrs, texte) {
    var n = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) { n.setAttribute(k, attrs[k]); });
    if (texte != null) n.textContent = texte;
    return n;
  }

  function tableauBlancs(det, d) {
    var corps = det.querySelector('[data-mc121-blancs-corps]');
    corps.textContent = '';
    var parId = {};
    d.blancs.forEach(function (b) { parId[b.id] = b; });
    var form = el('form', { 'class': 'mc121-blancs-form', 'data-mc121-blancs-form': '' });
    d.familles.forEach(function (f, i) {
      var fs = el('fieldset', { 'class': 'mc121-famille', 'data-famille': f.base });
      fs.appendChild(el('legend', null, f.libelle + ' — ' + f.ids.length + ' blanc(s)'));
      // 5.6.122 (lot MT) : marqueur d'anonymisation posé sur un mot courant → texte fixe saisi par l'avocat (jamais deviné)
      if (f.suspects) fs.appendChild(el('p', { 'class': 'mc121-suspect' }, 'Précédé d’un article : peut-être un mot courant masqué à tort. Saisissez-le ci-dessous comme texte fixe.'));
      var fixe = el('input', { 'data-fixe': '', maxlength: '200', 'aria-label': 'Texte fixe pour ' + f.libelle, placeholder: 'Texte fixe (au lieu d’une question)' });
      var lf = el('label', { 'class': 'mc121-fixe' }, 'Texte fixe : ');
      lf.appendChild(fixe);
      if (f.genre === 'marqueur' || f.genre === 'mot' || f.suspects) fs.appendChild(lf);   // marqueur ou mot entre crochets seulement
      if (f.ids.length > 1) {
        var meme = el('button', { type: 'button', 'class': 'ax-btn ghost' }, 'Même valeur partout');
        meme.addEventListener('click', function () {
          Array.prototype.forEach.call(fs.querySelectorAll('input[data-nom]'), function (c) { c.value = f.base; });
          Array.prototype.forEach.call(fs.querySelectorAll('input[data-libelle]'), function (c) { c.value = f.libelle; });
        });
        fs.appendChild(meme);
      }
      var ign = el('button', { type: 'button', 'class': 'ax-btn ghost' }, 'Ignorer cette famille');
      ign.addEventListener('click', function () { Array.prototype.forEach.call(fs.querySelectorAll('input[data-garder]'), function (c) { c.checked = false; }); });
      fs.appendChild(ign);
      var table = el('table', { 'class': 'mc121-blancs-table' });
      var tete = el('tr');
      ['Garder', 'Texte autour du blanc', 'Nom de la question', 'Libellé dans le formulaire'].forEach(function (t) { tete.appendChild(el('th', { scope: 'col' }, t)); });
      table.appendChild(tete);
      f.ids.forEach(function (ident, j) {
        var b = parId[ident], tr = el('tr', { 'data-blanc': ident });
        var td1 = el('td'), cb = el('input', { type: 'checkbox', 'data-garder': '', 'aria-label': 'Garder ce blanc' });
        cb.checked = true; td1.appendChild(cb); tr.appendChild(td1);
        tr.appendChild(el('td', { 'class': 'mc121-contexte' }, b.contexte));
        var td3 = el('td'), nom = el('input', { 'data-nom': '', value: b.nom, maxlength: '56', pattern: '[a-z][a-z0-9_]*', 'aria-label': 'Nom de la question', required: '' });
        td3.appendChild(nom); tr.appendChild(td3);
        var td4 = el('td'), lib = el('input', { 'data-libelle': '', value: b.libelle, maxlength: '120', 'aria-label': 'Libellé dans le formulaire' });
        td4.appendChild(lib); tr.appendChild(td4);
        table.appendChild(tr);
      });
      fs.appendChild(table);
      form.appendChild(fs);
    });
    var zone = el('p', { 'class': 'mc121-statut', role: 'status', 'aria-live': 'polite' });
    var envoyer = el('button', { type: 'submit', 'class': 'ax-btn' }, 'Créer les zones à remplir');
    form.appendChild(el('p')).appendChild(envoyer);
    form.appendChild(zone);
    form.addEventListener('submit', function (ev) {
      ev.preventDefault();
      var choix = Array.prototype.map.call(form.querySelectorAll('tr[data-blanc]'), function (tr) {
        var champFixe = tr.closest('fieldset').querySelector('[data-fixe]'), fx = champFixe ? champFixe.value.trim() : '';
        return { id: tr.getAttribute('data-blanc'), garder: tr.querySelector('[data-garder]').checked, fixe: fx,
                 nom: tr.querySelector('[data-nom]').value.trim(), libelle: tr.querySelector('[data-libelle]').value.trim() };
      });
      var noms = {};
      choix.forEach(function (c) { if (c.garder && !c.fixe) noms[c.nom] = 1; });
      if (Object.keys(noms).length > d.max_champs) { statut(zone, 'Trop de questions (' + Object.keys(noms).length + ') : regroupez les blancs qui reçoivent la même valeur.'); return; }
      envoyer.disabled = true;
      statut(zone, 'Pose des zones…');
      fetch(base + 'blancs', {
        method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf },
        body: JSON.stringify({ id: d.id, revision: d.revision, choix: choix })
      }).then(lire).then(function (r) {
        statut(zone, r.message || 'Zones posées.');
        window.setTimeout(function () { window.location.reload(); }, 900);
      }, function (err) { statut(zone, err.message); envoyer.disabled = false; });
    });
    corps.appendChild(form);
  }

  function monterBlancs(det) {
    var charge = false;
    det.addEventListener('toggle', function () {
      if (!det.open || charge) return;
      charge = true;
      fetch(base + 'blancs?' + new URLSearchParams({ id: det.getAttribute('data-mc121-blancs') }).toString(), { credentials: 'same-origin', cache: 'no-store' })
        .then(lire).then(function (d) { tableauBlancs(det, d); }, function (err) {
          charge = false;
          det.querySelector('[data-mc121-blancs-corps]').textContent = err.message;
        });
    });
  }

  // 5.6.122 (lot MT6) : dossier des modèles du cabinet
  function monterDossier(form) {
    var zone = form.querySelector('[data-mc122-statut]'), importer = form.querySelector('[data-mc122-importer]');
    function poster(action, corps) {
      return fetch(base + action, { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf },
                                    body: JSON.stringify(corps || {}) }).then(lire);
    }
    form.addEventListener('submit', function (ev) {
      ev.preventDefault();
      statut(zone, 'Enregistrement…');
      poster('dossier', { chemin: form.elements.chemin.value.trim(), auto: form.elements.auto.checked }).then(function (d) {
        statut(zone, d.message || 'Enregistré.'); if (importer) importer.disabled = !d.chemin;
      }, function (err) { statut(zone, err.message); });
    });
    if (importer) importer.addEventListener('click', function () {
      importer.disabled = true; statut(zone, 'Lancement…');
      poster('dossier-importer').then(function (d) { statut(zone, d.message || 'Import lancé.'); }, function (err) { statut(zone, err.message); importer.disabled = false; });
    });
  }

  function monter() {
    var dossierForm = document.querySelector('form[data-mc122-dossier]');
    if (dossierForm) monterDossier(dossierForm);
    var fournis = document.querySelector('[data-mc122-fournis]');
    if (fournis) fournis.addEventListener('click', function () {
      fournis.disabled = true;
      fetch(base + 'fournis', { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }, body: '{}' })
        .then(lire).then(function (d) { fournis.textContent = d.message || 'Ajout lancé.'; }, function (err) { fournis.disabled = false; fournis.textContent = err.message; });
    });
    Array.prototype.forEach.call(document.querySelectorAll('details[data-mc121-blancs]'), monterBlancs);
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
