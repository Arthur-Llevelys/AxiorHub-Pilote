/* AxiorHub 5.6.121 (lot SG) — page « Signature électronique » (/signature-electronique, signature_page56121.page_html).
   Voie et niveau → « Voir ce qui part » (POST m56121/signature/apercu, sans réseau) → « Continuer » : fenêtre commune de signature
   (window.axiorhubSignature, v56117-signature.js) avec le prestataire et le niveau choisis, ou préparation de l'acte d'avocat électronique.
   Changer de document, de voie, de prestataire ou de niveau annule l'aperçu : il faut le revoir avant de continuer. Suivi, preuve
   (constituer, horodater, vérifier, accusé) et étapes de l'e-acte (pas à pas, dérouler, arrêter, reprendre, « J'ai envoyé l'acte moi-même »).
   Aucun HTML venant du serveur n'est injecté : tout passe par textContent. */
(function () {
  'use strict';
  var page = document.querySelector('[data-sg121-page]');
  if (!page) { return; }
  function meta(n) { var m = document.querySelector('meta[name="' + n + '"]'); return m ? m.getAttribute('content') : ''; }
  var prefix = meta('axiorhub-prefix'), csrf = meta('axiorhub-csrf');
  var NIVEAUX = { simple: 'Signature électronique simple', avancee: 'Signature électronique avancée', qualifiee: 'Signature électronique qualifiée (eIDAS)' };
  var voies = [];
  try { voies = JSON.parse(page.getAttribute('data-voies') || '[]'); } catch (e) { voies = []; }
  var form = page.querySelector('[data-sg121-nouvelle]');
  var sortie = form.querySelector('.sg121-sortie');
  var zone = form.querySelector('[data-sg121-apercu-zone]');
  var continuer = form.querySelector('[data-sg121-continuer]');
  var selPrest = form.querySelector('select[name=prestataire]');
  var selNiveau = form.querySelector('select[name=niveau]');
  var noteNiveau = form.querySelector('[data-sg121-niveau-note]');
  var saisieEacte = form.querySelector('.sg121-eacte-saisie');
  var apercuOk = null;

  function el(tag, attrs, enfants) {
    var n = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      if (k === 'text') { n.textContent = attrs[k]; } else if (attrs[k] !== null && attrs[k] !== undefined && attrs[k] !== false) { n.setAttribute(k, attrs[k] === true ? '' : attrs[k]); }
    });
    (enfants || []).forEach(function (x) { if (x) { n.appendChild(typeof x === 'string' ? document.createTextNode(x) : x); } });
    return n;
  }
  function api(route, corps) {
    var opts = corps === undefined ? { credentials: 'same-origin', cache: 'no-store', headers: { Accept: 'application/json' } } : {
      method: 'POST', credentials: 'same-origin', cache: 'no-store',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf, Accept: 'application/json' }, body: JSON.stringify(corps)
    };
    return fetch(prefix + '/api440/m56121/signature/' + route, opts).then(function (r) {
      return r.json().catch(function () { return { error: 'reponse_invalide', message: 'Réponse inattendue du serveur.' }; }).then(function (d) {
        return { ok: r.ok && !(d && d.error), donnees: d || {} };
      });
    }, function () { return { ok: false, donnees: { message: 'Serveur injoignable : réessayez.' } }; });
  }
  function dire(n, texte) { if (n) { n.textContent = texte || ''; } }
  function voie() { var r = form.querySelector('input[name=voie]:checked'); return r ? r.value : ''; }
  function voieCourante() { var v = voie(); return voies.filter(function (x) { return x.id === v; })[0] || null; }
  function fichiers() {
    return Array.prototype.map.call(form.querySelectorAll('[data-sg121-fichier]:checked'), function (c) {
      return { source: c.getAttribute('data-source') || 'nextcloud', chemin: c.getAttribute('data-chemin'), nom: c.getAttribute('data-nom') || '' };
    });
  }
  function invalider() { apercuOk = null; continuer.disabled = true; zone.hidden = true; zone.textContent = ''; }

  function majVoie() {
    var v = voieCourante();
    selPrest.textContent = '';
    (v && v.prestataires ? v.prestataires : []).forEach(function (p) { selPrest.appendChild(el('option', { value: p.id, text: p.libelle })); });
    selPrest.closest('label').hidden = !(v && v.prestataires && v.prestataires.length > 1);
    if (saisieEacte) {   // absent hors du droit français (aucun acte d'avocat électronique proposé)
      saisieEacte.hidden = !(v && v.id === 'eacte');
      if (v && v.id === 'eacte' && !saisieEacte.querySelector('.sg121-signataire')) { ajouterSignataire(); }
    }
    majNiveau();
    invalider();
  }
  function majNiveau() {
    var v = voieCourante();
    var p = v && v.prestataires ? v.prestataires.filter(function (x) { return x.id === selPrest.value; })[0] : null;
    selNiveau.textContent = '';
    var niveaux = p ? p.niveaux : (v && v.id === 'eacte' ? [] : ['simple']);
    niveaux.forEach(function (n) { selNiveau.appendChild(el('option', { value: n, text: NIVEAUX[n] || n })); });
    selNiveau.closest('label').hidden = !niveaux.length;
    dire(noteNiveau, v ? v.raison : '');
    invalider();
  }
  function ajouterSignataire() {
    var ol = saisieEacte.querySelector('.sg121-signataires');
    var li = el('li', { 'class': 'sg121-signataire' });
    [['prenom', 'Prénom', 'text'], ['nom', 'Nom', 'text'], ['courriel', 'Adresse électronique', 'email'], ['telephone', 'Téléphone portable (facultatif)', 'tel']].forEach(function (c) {
      li.appendChild(el('label', {}, [c[1], el('input', { type: c[2], 'data-champ': c[0], maxlength: '160' })]));
    });
    ol.appendChild(li);
  }

  form.addEventListener('change', function (ev) {
    if (ev.target.name === 'voie') { majVoie(); return; }
    if (ev.target === selPrest) { majNiveau(); return; }
    invalider();
  });
  form.addEventListener('input', function (ev) { if (ev.target.closest('.sg121-eacte-saisie')) { invalider(); } });
  var boutonSignataire = form.querySelector('[data-sg121-ajouter-signataire]');
  if (boutonSignataire) { boutonSignataire.addEventListener('click', function () { ajouterSignataire(); invalider(); }); }

  function afficherApercu(d) {
    zone.textContent = '';
    zone.appendChild(el('h3', { text: 'Ce qui part' }));
    var dl = el('dl', { 'class': 'sg121-dl' });
    [['Voie', d.voie_libelle], ['Destination', d.destination], ['Niveau', d.niveau]].forEach(function (x) { dl.appendChild(el('dt', { text: x[0] })); dl.appendChild(el('dd', { text: x[1] || '—' })); });
    zone.appendChild(dl);
    var ul = el('ul', { 'class': 'sg121-docs' });
    (d.documents || []).forEach(function (x) { ul.appendChild(el('li', {}, [el('strong', { text: x.nom }), ' — ' + Math.ceil(x.taille / 1024) + ' Ko — SHA-256 ', el('code', { text: x.sha256 })])); });
    zone.appendChild(ul);
    zone.appendChild(el('p', { text: 'Part : ' + (d.part || []).join(' ; ') + '.' }));
    zone.appendChild(el('p', { text: 'Ne part pas : ' + (d.ne_part_pas || []).join(' ; ') + '.' }));
    if (!d.autorise) { zone.appendChild(el('p', { 'class': 'ax-alert', role: 'status', text: 'Envoi refusé : ' + (d.motifs || []).join(' ') })); }
    zone.hidden = false;
  }

  form.querySelector('[data-sg121-apercu]').addEventListener('click', function () {
    var fs = fichiers();
    if (!voie()) { dire(sortie, 'Choisissez une voie de signature.'); return; }
    if (!fs.length) { dire(sortie, 'Choisissez au moins un PDF.'); return; }
    dire(sortie, 'Lecture des documents…');
    api('apercu', { voie: voie(), prestataire: selPrest.value || '', niveau: selNiveau.value || '', dossier: page.getAttribute('data-dossier') || '', fichiers: fs }).then(function (r) {
      if (!r.ok) { invalider(); dire(sortie, r.donnees.message || 'Aperçu impossible.'); return; }
      afficherApercu(r.donnees);
      apercuOk = r.donnees.autorise ? { voie: voie(), prestataire: selPrest.value || '', niveau: selNiveau.value || '', fichiers: fs } : null;
      continuer.disabled = !apercuOk;
      dire(sortie, r.donnees.autorise ? 'Relisez ce qui part, puis « Continuer ».' : 'Rien ne peut partir : voir le motif.');
    });
  });

  continuer.addEventListener('click', function () {
    if (!apercuOk) { dire(sortie, 'Voyez d’abord ce qui part.'); return; }
    var dossier = page.getAttribute('data-dossier') || '';
    if (apercuOk.voie === 'eacte' && saisieEacte) {
      var signataires = Array.prototype.map.call(saisieEacte.querySelectorAll('.sg121-signataire'), function (li) {
        var s = {};
        Array.prototype.forEach.call(li.querySelectorAll('[data-champ]'), function (i) { s[i.getAttribute('data-champ')] = i.value.trim(); });
        return s;
      }).filter(function (s) { return s.nom || s.courriel; });
      dire(sortie, 'Préparation de l’acte…');
      api('eacte/preparer', { dossier: dossier, fichiers: apercuOk.fichiers, objet: (saisieEacte.querySelector('input[name=objet]') || {}).value || '', signataires: signataires }).then(function (r) {
        dire(sortie, r.donnees.message || '');
        if (r.ok) { setTimeout(function () { location.reload(); }, 400); }
      });
      return;
    }
    if (!window.axiorhubSignature) { dire(sortie, 'Fenêtre de signature indisponible : rechargez la page.'); return; }
    window.axiorhubSignature.ouvrir({ dossier: dossier, fichiers: apercuOk.fichiers, prestataire: apercuOk.prestataire, niveau: apercuOk.niveau,
      apres: function () { location.reload(); } });
  });

  /* ------------------------------------------------------------------ suivi et preuve */
  function statutDe(b) { var c = b.closest('article, section'); return c ? c.querySelector('.sg121-sortie') || sortie : sortie; }
  page.addEventListener('click', function (ev) {
    var b = ev.target.closest ? ev.target.closest('[data-sg121-action]') : null;
    if (!b) { return; }
    var action = b.getAttribute('data-sg121-action'), st = statutDe(b);
    var corps = { demande: b.getAttribute('data-demande') || undefined, coffre: b.getAttribute('data-coffre') || undefined };
    b.disabled = true;
    dire(st, 'En cours…');
    api(action, corps).then(function (r) {
      b.disabled = false;
      if (action === 'preuve/verifier' && r.ok) {
        st.textContent = '';
        st.appendChild(el('span', { text: r.donnees.message }));
        var ul = el('ul');
        (r.donnees.lignes || []).forEach(function (x) { ul.appendChild(el('li', { text: (x.ok ? '✔ ' : '✘ ') + x.fichier + (x.detail ? ' — ' + x.detail : '') })); });
        st.appendChild(ul);
        return;
      }
      dire(st, r.donnees.message || (r.ok ? 'Fait.' : 'Action impossible.'));
      if (r.ok) { setTimeout(function () { location.reload(); }, 600); }
    });
  });
  page.addEventListener('change', function (ev) {
    var i = ev.target;
    if (!i.hasAttribute || !i.hasAttribute('data-sg121-accuse') || !i.files || !i.files[0]) { return; }
    var f = i.files[0], st = statutDe(i), lecteur = new FileReader();
    lecteur.onload = function () {
      var b64 = String(lecteur.result || '').split(',')[1] || '';
      api('preuve/accuse', { coffre: i.getAttribute('data-coffre'), nom: f.name, contenu: b64 }).then(function (r) {
        dire(st, r.donnees.message || '');
        if (r.ok) { setTimeout(function () { location.reload(); }, 600); }
      });
    };
    lecteur.readAsDataURL(f);
  });

  /* ------------------------------------------------------------------ acte d'avocat électronique */
  var deroulement = {};
  function majActe(article, v) {
    article.setAttribute('data-etat', v.etat);
    dire(article.querySelector('.sg121-etat'), v.etat_libelle);
    var ol = article.querySelector('.sg121-etapes');
    ol.textContent = '';
    (v.etapes || []).forEach(function (x) {
      ol.appendChild(el('li', { 'data-etat': x.etat }, [el('span', { 'class': 'sg121-etape-etat', text: x.etat_libelle }), ' ' + x.libelle,
        x.detail ? el('span', { 'class': 'sg121-detail', text: ' — ' + x.detail }) : null]));
    });
  }
  function etapeSuivante(article, id) {
    return api('eacte/etape', { acte: id }).then(function (r) {
      if (r.donnees && r.donnees.etapes) { majActe(article, r.donnees); if (r.donnees.message) { dire(article.querySelector('.sg121-etat'), r.donnees.message); } }
      else if (!r.ok) { return api('eacte?id=' + encodeURIComponent(id)).then(function (v) { if (v.ok) { majActe(article, v.donnees); } dire(article.querySelector('.sg121-etat'), r.donnees.message || ''); return r; }); }
      return r;
    });
  }
  page.addEventListener('click', function (ev) {
    var b = ev.target.closest ? ev.target.closest('[data-sg121-eacte]') : null;
    if (!b) { return; }
    var quoi = b.getAttribute('data-sg121-eacte'), id = b.getAttribute('data-acte'), article = b.closest('article');
    if (quoi === 'etape') { etapeSuivante(article, id); return; }
    if (quoi === 'tout') {
      deroulement[id] = true;
      (function boucle() {
        if (!deroulement[id]) { return; }
        etapeSuivante(article, id).then(function (r) {
          var etat = r.donnees && r.donnees.etat;
          if (r.ok && etat === 'en_cours' && deroulement[id]) { setTimeout(boucle, 300); } else { deroulement[id] = false; if (r.ok) { setTimeout(function () { location.reload(); }, 800); } }
        });
      }());
      return;
    }
    if (quoi === 'arreter') { deroulement[id] = false; }
    api('eacte/' + quoi, { acte: id }).then(function (r) {
      if (r.donnees && r.donnees.etapes) { majActe(article, r.donnees); }
      dire(article.querySelector('.sg121-etat'), r.donnees.message || r.donnees.etat_libelle || '');
      if (r.ok) { setTimeout(function () { location.reload(); }, 600); }
    });
  });

  var choixDossier = page.querySelector('[data-sg121-dossier]');
  if (choixDossier) { choixDossier.addEventListener('change', function () { choixDossier.form.submit(); }); }   /* aucun gestionnaire en ligne (CSP) */
  majVoie();
}());
