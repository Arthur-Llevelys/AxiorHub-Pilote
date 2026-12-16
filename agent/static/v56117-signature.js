/* AxiorHub 5.6.117 (lot F, F4) — fenêtre « Signer électroniquement » (un ou plusieurs PDF).
   Contrat avec l'explorateur de fichiers : window.axiorhubSignature.ouvrir({dossier: <id ou ''>, fichiers: [{source, chemin, etag, nom}]}) ;
   window.axiorhubSignature.etats(source, chemins) rend une promesse {chemin: {etat, libelle, prestataire}} (badges).
   Le serveur (/api440/m56117/signature/…) relit les droits sur chaque fichier, fige les PDF par leur empreinte, prépare les opérations et
   n'envoie rien avant « Valider et envoyer » (relecture cochée, même récapitulatif). Aucun HTML venant du serveur n'est injecté : tout passe
   par textContent. L'aperçu de page utilise la même copie de PDF.js que la visionneuse (chargée à la demande) ; sans elle, une page vierge
   aux bonnes proportions sert de repère. Les emplacements se déplacent à la souris, au doigt ou au clavier (flèches ; Maj : pas de 5 %).
   Logique de calcul exportée pour les essais (Node). */
(function (root) {
  'use strict';

  var DEFAUT = { x: 0.58, y: 0.84, l: 0.32, h: 0.08 };
  var NIVEAUX = { simple: 'signature électronique simple', avancee: 'signature électronique avancée', qualifiee: 'signature électronique qualifiée (eIDAS)' };
  var COURRIEL = /^[^@\s<>"(),;:]{1,64}@[A-Za-z0-9](?:[A-Za-z0-9-]{0,62}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,62}[A-Za-z0-9])?)+$/;
  function borner(v, a, b) { return Math.min(Math.max(v, a), b); }
  function champDefaut(i, pages) {
    return { signataire: i, page: Math.max(1, pages || 1), x: borner(DEFAUT.x - 0.34 * (i % 2), 0, 1 - DEFAUT.l), y: borner(DEFAUT.y - 0.1 * Math.floor(i / 2), 0, 1 - DEFAUT.h), l: DEFAUT.l, h: DEFAUT.h };
  }
  function deplacer(c, dx, dy) {
    return { signataire: c.signataire, page: c.page, l: c.l, h: c.h, x: Math.round(borner(c.x + dx, 0, 1 - c.l) * 10000) / 10000, y: Math.round(borner(c.y + dy, 0, 1 - c.h) * 10000) / 10000 };
  }
  function courrielValide(v) { return COURRIEL.test(String(v || '').trim()); }
  function permuter(liste, i, delta) {
    var j = i + delta, out = liste.slice();
    if (i < 0 || j < 0 || i >= out.length || j >= out.length) { return out; }
    var t = out[i]; out[i] = out[j]; out[j] = t;
    return out;
  }
  function enDouble(liste) {
    var vus = {};
    return liste.some(function (s) { var k = String(s.courriel || '').trim().toLowerCase(); if (vus[k]) { return true; } vus[k] = true; return false; });
  }
  var logique = { champDefaut: champDefaut, deplacer: deplacer, courrielValide: courrielValide, permuter: permuter, enDouble: enDouble };
  if (typeof module !== 'undefined' && module.exports) { module.exports = logique; return; }
  if (root.axiorhubSignature) { return; }

  var document = root.document;
  function meta(n) { var m = document.querySelector('meta[name="' + n + '"]'); return m ? m.getAttribute('content') : ''; }
  var prefix = meta('axiorhub-prefix'), csrf = meta('axiorhub-csrf');

  function el(tag, attrs, enfants) {
    var n = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      if (k === 'text') { n.textContent = attrs[k]; } else if (attrs[k] !== null && attrs[k] !== undefined && attrs[k] !== false) { n.setAttribute(k, attrs[k] === true ? '' : attrs[k]); }
    });
    (enfants || []).forEach(function (x) { if (x) { n.appendChild(typeof x === 'string' ? document.createTextNode(x) : x); } });
    return n;
  }
  function bouton(texte, classe, action, attrs) {
    var b = el('button', Object.assign({ type: 'button', 'class': classe || 'ax-btn ghost', text: texte }, attrs || {}));
    b.addEventListener('click', action);
    return b;
  }
  function cle() {
    var a = new Uint8Array(12);
    (root.crypto || root.msCrypto).getRandomValues(a);
    return 'v117s-' + Array.prototype.map.call(a, function (b) { return ('0' + b.toString(16)).slice(-2); }).join('');
  }
  function api(route, corps) {
    var opts = corps === undefined ? { credentials: 'same-origin', cache: 'no-store', headers: { Accept: 'application/json' } } : {
      method: 'POST', credentials: 'same-origin', cache: 'no-store',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf, Accept: 'application/json' }, body: JSON.stringify(corps) };
    return fetch(prefix + '/api440/m56117/signature/' + route, opts).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (d) { return { ok: r.ok, statut: r.status, donnees: d || {} }; });
    }, function () { return { ok: false, statut: 0, donnees: { message: 'Connexion au serveur impossible : réessayez.' } }; });
  }

  function controle122() {   /* 5.6.122 (HV7) : panneau « Vérifier avant remise », chargé à la demande */
    if (root.ax122Controle) { return Promise.resolve(root.ax122Controle); }
    return new Promise(function (ok, ko) {
      var s = document.createElement('script'); s.src = versionne('v56122-controle.js');
      s.onload = function () { ok(root.ax122Controle); }; s.onerror = ko; document.head.appendChild(s);
    });
  }

  /* ---------------------------------------------------------------------------------------------- PDF.js (même copie que la visionneuse) */
  var pdfLib = null;
  function versionne(nom) {
    var lien = document.querySelector('link[href*="/static/"]'), v = lien ? /[?&]v=([^&]+)/.exec(lien.href) : null;
    return prefix + '/static/' + nom + (v ? '?v=' + v[1] : '');
  }
  function chargerPdf() {
    if (pdfLib) { return pdfLib; }
    pdfLib = new Promise(function (ok, ko) {
      if (root.pdfjsLib) { ok(root.pdfjsLib); return; }
      var s = document.createElement('script'); s.src = versionne('pdfjs5682.js');
      s.onload = function () { root.pdfjsLib.GlobalWorkerOptions.workerSrc = versionne('pdf.worker5682.js'); ok(root.pdfjsLib); };
      s.onerror = ko; document.head.appendChild(s);
    });
    return pdfLib;
  }

  var etat = null;

  function statut(texte) { if (etat) { etat.statut.textContent = texte || ''; } }
  function fermer() {
    if (!etat) { return; }
    var e = etat; etat = null;
    if (e.dialog.open) { e.dialog.close(); }
    e.dialog.remove();
    if (e.retour && e.retour.focus) { e.retour.focus(); }
    if (e.modifie && typeof e.apres === 'function') { try { e.apres(); } catch (ex) { /* rappel de l'appelant */ } }
  }
  function prestataire() { return (etat.ctx.prestataires || []).filter(function (p) { return p.id === etat.prestataire; })[0] || null; }

  function cadre(titre) {
    var dialog = el('dialog', { 'class': 'v117s-dialogue', 'aria-labelledby': 'v117s-titre' });
    var corps = el('div', { 'class': 'v117s-corps' });
    var st = el('p', { 'class': 'v117s-statut', role: 'status', 'aria-live': 'polite' });
    var pied = el('div', { 'class': 'v117s-pied' });
    dialog.appendChild(el('div', { 'class': 'v117s-cadre' }, [
      el('div', { 'class': 'v117s-entete' }, [el('h2', { id: 'v117s-titre', text: titre }),
        el('p', { text: 'Rien n’est envoyé avant votre validation du récapitulatif. L’original n’est jamais remplacé : le PDF signé est rangé à côté.' })]),
      corps, st, pied]));
    dialog.addEventListener('cancel', function (ev) { ev.preventDefault(); fermer(); });
    document.body.appendChild(dialog);
    return { dialog: dialog, corps: corps, statut: st, pied: pied };
  }

  /* ---------------------------------------------------------------------------------------------- formulaire */
  function rendreFichiers() {
    var fs = el('fieldset', {}, [el('legend', { text: etat.ctx.fichiers.length > 1 ? etat.ctx.fichiers.length + ' PDF sélectionnés' : 'PDF sélectionné' })]);
    var ul = el('ul', { 'class': 'v117s-fichiers' });
    etat.ctx.fichiers.forEach(function (f) {
      var infos = [f.pages ? f.pages + ' page' + (f.pages > 1 ? 's' : '') : 'nombre de pages inconnu', f.etat ? f.etat.libelle + ' (' + f.etat.prestataire + ')' : ''].filter(Boolean).join(' · ');
      ul.appendChild(el('li', {}, [el('strong', { text: f.nom }), el('span', { 'class': 'v117s-meta', text: infos }),
        f.confidentiel ? el('span', { 'class': 'v117s-alerte', text: 'Correspondance confidentielle entre avocats : elle ne sera pas envoyée en signature.' }) : null]));
    });
    fs.appendChild(ul);
    if (etat.ctx.dossier) { fs.appendChild(el('p', { 'class': 'v117s-meta', text: 'Dossier : ' + etat.ctx.dossier.nom })); }
    return fs;
  }

  function rendreParcours() {
    var fs = el('fieldset', { 'class': 'v117s-parcours' }, [el('legend', { text: 'Qui signe ?' })]);
    [['moi', 'Je signe', 'Vous êtes le seul signataire.'], ['autres', 'Faire signer', 'Un ou plusieurs signataires, dans l’ordre choisi ; vous pouvez vous ajouter.']].forEach(function (x) {
      var r = el('input', { type: 'radio', name: 'v117s-parcours', value: x[0], checked: etat.parcours === x[0] });
      r.addEventListener('change', function () { etat.parcours = x[0]; majSections(); });
      fs.appendChild(el('label', {}, [r, el('span', {}, [el('strong', { text: x[1] }), el('span', { 'class': 'v117s-meta', text: x[2] })])]));
    });
    return fs;
  }

  function rendrePrestataire() {
    var fs = el('fieldset', {}, [el('legend', { text: 'Prestataire' })]);
    var liste = etat.ctx.prestataires || [];
    if (!liste.length) {
      fs.appendChild(el('p', { text: 'Aucun prestataire de signature n’est connecté et testé.' }));
      fs.appendChild(el('a', { href: prefix + '/' + etat.ctx.parametres, text: 'Régler Yousign, DocuSign, Documenso, Certificat24 ou SignaturePDF dans Paramètres › Connexions' }));
      return fs;
    }
    var sel = el('select', { id: 'v117s-prestataire', 'aria-describedby': 'v117s-prestataire-note' });
    liste.forEach(function (p) { sel.appendChild(el('option', { value: p.id, selected: p.id === etat.prestataire, text: p.libelle + (p.environnement === 'test' ? ' (essai)' : '') })); });
    var note = el('p', { id: 'v117s-prestataire-note', 'class': 'v117s-meta' });
    function maj() {
      var p = prestataire();
      note.textContent = p ? ['Niveau : ' + (etat.niveau && NIVEAUX[etat.niveau] ? NIVEAUX[etat.niveau] : p.niveau) + '.', p.remarque, p.une_par_pdf && etat.ctx.fichiers.length > 1 && !p.lien ? 'Une demande sera envoyée pour chaque PDF (' + etat.ctx.fichiers.length + ').' : '',
        p.plusieurs && etat.ctx.fichiers.length > 1 ? 'Une seule demande pour les ' + etat.ctx.fichiers.length + ' PDF.' : ''].filter(Boolean).join(' ') : '';
    }
    sel.addEventListener('change', function () { etat.prestataire = sel.value; maj(); majSections(); });
    maj();
    fs.appendChild(el('label', { 'for': 'v117s-prestataire', 'class': 'v117s-bloc' }, ['Prestataire de signature']));
    fs.appendChild(sel);
    fs.appendChild(note);
    return fs;
  }

  function champTexte(etiquette, valeur, attrs, maj) {
    var i = el('input', Object.assign({ type: 'text', value: valeur || '' }, attrs || {}));
    i.addEventListener('input', function () { maj(i.value); });
    return el('label', { 'class': 'v117s-bloc' }, [etiquette, i]);
  }

  function rendreSignataires() {
    var zone = el('fieldset', { 'class': 'v117s-signataires' });
    if (etat.parcours === 'moi') {
      zone.appendChild(el('legend', { text: 'Votre identité de signataire' }));
      var moi = etat.moi;
      zone.appendChild(el('div', { 'class': 'v117s-grille' }, [
        champTexte('Prénom', moi.prenom, { maxlength: '80', autocomplete: 'given-name' }, function (v) { moi.prenom = v; }),
        champTexte('Nom', moi.nom, { maxlength: '80', autocomplete: 'family-name' }, function (v) { moi.nom = v; }),
        champTexte('Adresse électronique', moi.courriel, { type: 'email', maxlength: '160', autocomplete: 'email' }, function (v) { moi.courriel = v; }),
        etat.niveau === 'avancee' ? champTexte('Téléphone portable (+33…)', moi.telephone, { type: 'tel', maxlength: '20' }, function (v) { moi.telephone = v; }) : null]));
      return zone;
    }
    zone.appendChild(el('legend', { text: 'Signataires, dans l’ordre' }));
    var ol = el('ol', { 'class': 'v117s-liste' });
    etat.signataires.forEach(function (s, i) {
      var ok = courrielValide(s.courriel);
      ol.appendChild(el('li', {}, [
        el('span', { 'class': 'v117s-qui' }, [el('strong', { text: ((s.prenom || '') + ' ' + (s.nom || '')).trim() || '(nom manquant)' }),
          el('span', { 'class': ok ? 'v117s-meta' : 'v117s-alerte', text: s.courriel + (s.telephone ? ' · ' + s.telephone : '') + (ok ? '' : ' — adresse invalide') })]),
        el('span', { 'class': 'v117s-actions' }, [
          bouton('Monter', 'ax-btn ghost', function () { etat.signataires = permuter(etat.signataires, i, -1); majSections(); }, { 'aria-label': 'Monter ' + s.nom, disabled: i === 0 }),
          bouton('Descendre', 'ax-btn ghost', function () { etat.signataires = permuter(etat.signataires, i, 1); majSections(); }, { 'aria-label': 'Descendre ' + s.nom, disabled: i === etat.signataires.length - 1 }),
          bouton('Retirer', 'ax-btn ghost', function () { etat.signataires.splice(i, 1); majSections(); }, { 'aria-label': 'Retirer ' + s.nom })])]));
    });
    if (!etat.signataires.length) { ol.appendChild(el('li', { 'class': 'v117s-meta', text: 'Aucun signataire pour l’instant.' })); }
    zone.appendChild(ol);
    function ajouter(s) {
      if (etat.signataires.length >= (etat.ctx.max_signataires || 10)) { statut('Dix signataires au plus.'); return false; }
      if (!courrielValide(s.courriel)) { statut('Adresse électronique invalide.'); return false; }
      if (enDouble(etat.signataires.concat([s]))) { statut('Cette adresse figure déjà parmi les signataires.'); return false; }
      var nouveau = { prenom: (s.prenom || '').trim(), nom: (s.nom || '').trim(), courriel: s.courriel.trim() };
      if (s.telephone) { nouveau.telephone = String(s.telephone).trim(); }   /* 5.6.121 (lot SG) : signature avancée (code par SMS) */
      etat.signataires.push(nouveau);
      statut(''); majSections(); return true;
    }
    var outils = el('div', { 'class': 'v117s-ajout' });
    if ((etat.ctx.proposes || []).length) {
      var sel = el('select', { 'aria-label': 'Parties et contacts du dossier' }, [el('option', { value: '', text: 'Parties et contacts du dossier…' })]);
      etat.ctx.proposes.forEach(function (p, k) { sel.appendChild(el('option', { value: String(k), text: p.nom_complet + ' — ' + p.courriel + (p.role ? ' (' + p.role + ')' : '') })); });
      outils.appendChild(el('div', { 'class': 'v117s-ligne' }, [sel, bouton('Ajouter', 'ax-btn ghost', function () { if (sel.value !== '') { ajouter(etat.ctx.proposes[+sel.value]); } })]));
    }
    var saisie = { prenom: '', nom: '', courriel: '', telephone: '' };
    outils.appendChild(el('div', { 'class': 'v117s-grille' }, [
      champTexte('Prénom', '', { maxlength: '80' }, function (v) { saisie.prenom = v; }),
      champTexte('Nom', '', { maxlength: '80' }, function (v) { saisie.nom = v; }),
      champTexte('Adresse électronique', '', { type: 'email', maxlength: '160' }, function (v) { saisie.courriel = v; }),
      etat.niveau === 'avancee' ? champTexte('Téléphone portable (+33…)', '', { type: 'tel', maxlength: '20', autocomplete: 'off' }, function (v) { saisie.telephone = v; }) : null]));
    outils.appendChild(el('div', { 'class': 'v117s-ligne' }, [
      bouton('Ajouter ce signataire', 'ax-btn ghost', function () { if (!saisie.nom.trim()) { statut('Indiquez le nom du signataire.'); return; } ajouter(saisie); }),
      bouton('M’ajouter', 'ax-btn ghost', function () { ajouter(etat.moi); })]));
    var ordre = el('input', { type: 'checkbox', checked: etat.ordre });
    ordre.addEventListener('change', function () { etat.ordre = ordre.checked; });
    outils.appendChild(el('label', {}, [ordre, 'Imposer l’ordre de signature (chacun signe après le précédent)']));
    zone.appendChild(outils);
    return zone;
  }

  function signatairesCourants() { return etat.parcours === 'moi' ? [etat.moi] : etat.signataires; }

  function champsDe(k) {
    var f = etat.ctx.fichiers[k], n = signatairesCourants().length;
    var liste = (etat.champs[k] || []).filter(function (c) { return c.signataire < n; });
    for (var i = 0; i < n; i += 1) { if (!liste.some(function (c) { return c.signataire === i; })) { liste.push(champDefaut(i, f.pages || 1)); } }
    etat.champs[k] = liste;
    return liste;
  }

  function rendreEmplacements() {
    var p = prestataire();
    var fs = el('fieldset', { 'class': 'v117s-emplacements' }, [el('legend', { text: 'Emplacement de la signature' })]);
    if (!p || !p.emplacement) {
      fs.appendChild(el('p', { 'class': 'v117s-meta', text: 'Les signataires placent eux-mêmes leur signature sur la page.' }));
      return fs;
    }
    fs.appendChild(el('p', { 'class': 'v117s-meta', text: 'Par défaut en bas de la dernière page. Déplacez chaque cadre sur l’aperçu, à la souris ou au clavier (flèches, Maj pour aller plus vite).' }));
    etat.ctx.fichiers.forEach(function (f, k) {
      var champs = champsDe(k), sig = signatairesCourants();
      var bloc = el('div', { 'class': 'v117s-apercu-bloc' }, [el('h3', { text: f.nom })]);
      var page = champs.length ? champs[0].page : (f.pages || 1);
      var sel = el('select', { 'aria-label': 'Page de la signature pour ' + f.nom });
      for (var n = 1; n <= Math.max(1, f.pages || 1); n += 1) { sel.appendChild(el('option', { value: String(n), selected: n === page, text: 'Page ' + n + (n === (f.pages || 1) ? ' (dernière)' : '') })); }
      var feuille = el('div', { 'class': 'v117s-feuille' }), canvas = el('canvas', { 'aria-hidden': 'true' }), calque = el('div', { 'class': 'v117s-calque' });
      feuille.appendChild(canvas); feuille.appendChild(calque);
      function proportions(num) {
        var fmt = (f.formats || [])[num - 1] || [595, 842];
        feuille.style.aspectRatio = fmt[0] + ' / ' + fmt[1];
      }
      function dessiner() {
        calque.textContent = '';
        champs.forEach(function (c, idx) {
          if (c.page !== +sel.value) { return; }
          var s = sig[c.signataire] || {};
          var nom = ((s.prenom || '') + ' ' + (s.nom || '')).trim() || 'Signataire ' + (c.signataire + 1);
          var b = el('button', { type: 'button', 'class': 'v117s-cadre-sig', 'data-idx': String(idx), 'aria-label': 'Signature de ' + nom + ' : déplacer avec les flèches', text: (c.signataire + 1) + '. ' + nom });
          b.style.left = (c.x * 100) + '%'; b.style.top = (c.y * 100) + '%'; b.style.width = (c.l * 100) + '%'; b.style.height = (c.h * 100) + '%';
          b.addEventListener('keydown', function (ev) {
            var pas = ev.shiftKey ? 0.05 : 0.01, d = { ArrowLeft: [-pas, 0], ArrowRight: [pas, 0], ArrowUp: [0, -pas], ArrowDown: [0, pas] }[ev.key];
            if (!d) { return; }
            ev.preventDefault(); champs[idx] = deplacer(champs[idx], d[0], d[1]); dessiner();
            var nb = calque.querySelector('[data-idx="' + idx + '"]');
            if (nb) { nb.focus(); }
          });
          b.addEventListener('pointerdown', function (ev) {
            ev.preventDefault();
            var r = feuille.getBoundingClientRect(), depart = { x: ev.clientX, y: ev.clientY, c: champs[idx] };
            b.setPointerCapture(ev.pointerId);
            function bouger(m) { champs[idx] = deplacer(depart.c, (m.clientX - depart.x) / r.width, (m.clientY - depart.y) / r.height); b.style.left = (champs[idx].x * 100) + '%'; b.style.top = (champs[idx].y * 100) + '%'; }
            function lacher() { b.removeEventListener('pointermove', bouger); b.removeEventListener('pointerup', lacher); b.removeEventListener('pointercancel', lacher); }
            b.addEventListener('pointermove', bouger); b.addEventListener('pointerup', lacher); b.addEventListener('pointercancel', lacher);
          });
          calque.appendChild(b);
        });
      }
      function rendrePage() {
        var num = +sel.value;
        proportions(num);
        dessiner();
        chargerPdf().then(function (lib) {
          if (!f._doc) { f._doc = lib.getDocument({ url: prefix + '/api440/m56117/signature/pdf?source=' + encodeURIComponent(f.source) + '&chemin=' + encodeURIComponent(f.chemin), isEvalSupported: false, withCredentials: true }).promise; }
          return f._doc;
        }).then(function (doc) { return doc.getPage(Math.min(num, doc.numPages)); }).then(function (pg) {
          var largeur = Math.max(240, Math.min(520, feuille.clientWidth || 320));
          var vp0 = pg.getViewport({ scale: 1 }), vp = pg.getViewport({ scale: largeur / vp0.width }), dpr = root.devicePixelRatio || 1;
          canvas.width = Math.floor(vp.width * dpr); canvas.height = Math.floor(vp.height * dpr);
          var ctx = canvas.getContext('2d'); ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
          return pg.render({ canvasContext: ctx, viewport: vp }).promise;
        }).catch(function () { feuille.classList.add('v117s-sans-apercu'); });
      }
      sel.addEventListener('change', function () { champs.forEach(function (c, i) { champs[i] = Object.assign({}, c, { page: +sel.value }); }); rendrePage(); });
      bloc.appendChild(el('label', { 'class': 'v117s-bloc' }, ['Page', sel]));
      bloc.appendChild(feuille);
      bloc.appendChild(bouton('Remettre en bas de la dernière page', 'ax-btn ghost', function () {
        champs.forEach(function (c, i) { champs[i] = champDefaut(c.signataire, f.pages || 1); }); sel.value = String(f.pages || 1); rendrePage();
      }));
      fs.appendChild(bloc);
      root.setTimeout(rendrePage, 0);
    });
    return fs;
  }

  function rendreOptions() {
    var p = prestataire(), fs = el('fieldset', {}, [el('legend', { text: 'Objet et options' })]);
    if (!p || !p.lien) {
      fs.appendChild(champTexte('Objet de la demande', etat.titre, { maxlength: '120', required: true }, function (v) { etat.titre = v; }));
      var msg = el('textarea', { rows: '3', maxlength: '1000' }); msg.value = etat.message || '';
      msg.addEventListener('input', function () { etat.message = msg.value; });
      fs.appendChild(el('label', { 'class': 'v117s-bloc' }, ['Message aux signataires (facultatif)', msg]));
    }
    if (p && p.expiration) {
      var d = el('input', { type: 'date', value: etat.expiration || '' });
      d.addEventListener('change', function () { etat.expiration = d.value; });
      fs.appendChild(el('label', { 'class': 'v117s-bloc' }, ['Date d’expiration de la demande (facultative)', d]));
    } else if (p) {
      fs.appendChild(el('p', { 'class': 'v117s-meta', text: p.id === 'documenso' ? 'Expiration : réglée dans Documenso.' : (p.lien ? 'Durée du lien : réglée dans Paramètres › Connexions (SignaturePDF).' : 'Ce prestataire ne prend pas de date d’expiration.') }));
    }
    return fs;
  }

  function majSections() {
    if (!etat || etat.recap) { return; }
    var p = prestataire();
    etat.corps.textContent = '';
    etat.corps.appendChild(rendreFichiers());
    if (p && p.lien) {
      etat.corps.appendChild(rendrePrestataire());
      etat.corps.appendChild(el('p', { 'class': 'v117s-meta', text: 'SignaturePDF crée un lien de signature par PDF : vous l’adressez vous-même aux signataires.' }));
    } else {
      etat.corps.appendChild(rendreParcours());
      etat.corps.appendChild(rendrePrestataire());
      if (p) { etat.corps.appendChild(rendreSignataires()); }
    }
    if (p) { etat.corps.appendChild(rendreEmplacements()); etat.corps.appendChild(rendreOptions()); }
    etat.pied.textContent = '';
    etat.pied.appendChild(bouton('Fermer', 'ax-btn ghost', fermer));
    if (p) { etat.pied.appendChild(bouton('Préparer le récapitulatif', 'ax-btn', preparer)); }
  }

  function corpsPreparation() {
    var p = prestataire(), sig = signatairesCourants();
    var champs = {};
    etat.ctx.fichiers.forEach(function (f, k) { champs[String(k)] = champsDe(k).map(function (c) { return { signataire: c.signataire, page: c.page, x: c.x, y: c.y, l: c.l, h: c.h }; }); });
    return { cle: etat.cle, dossier: etat.ctx.dossier ? etat.ctx.dossier.id : (etat.opts.dossier || ''), prestataire: p.id, parcours: etat.parcours,
      fichiers: etat.ctx.fichiers.map(function (f) { return { source: f.source, chemin: f.chemin }; }), moi: etat.moi,
      signataires: etat.parcours === 'moi' ? [] : sig, ordre_impose: !!etat.ordre, champs: champs, titre: etat.titre, message: etat.message, expiration: etat.expiration || '',
      niveau_demande: etat.niveau || undefined };   /* 5.6.121 (lot SG, SG3) : niveau choisi sur la page « Signature électronique » */
  }

  function preparer() {
    var p = prestataire(), sig = signatairesCourants();
    if (!p.lien) {
      if (!sig.length) { statut('Ajoutez au moins un signataire.'); return; }
      if (sig.some(function (s) { return !courrielValide(s.courriel); })) { statut('Une adresse électronique est invalide.'); return; }
      if (enDouble(sig)) { statut('La même adresse figure deux fois.'); return; }
      if (!String(etat.titre || '').trim()) { statut('Indiquez l’objet de la demande.'); return; }
    }
    statut('Préparation : lecture et empreinte de chaque PDF…');
    api('preparer', corpsPreparation()).then(function (r) {
      if (!r.ok) { statut(r.donnees.message || 'Préparation impossible.'); if (r.donnees.error === 'cle_reutilisee') { etat.cle = cle(); } return; }
      etat.recap = r.donnees; etat.modifie = true; statut(''); rendreRecap();
    });
  }

  /* ---------------------------------------------------------------------------------------------- récapitulatif et suivi */
  function rendreRecap() {
    var r = etat.recap;
    etat.corps.textContent = '';
    var envoye = r.etat === 'envoyee' || r.etat === 'partielle';
    etat.corps.appendChild(el('h3', { text: envoye ? 'Suivi de la demande' : 'Récapitulatif à relire' }));
    var dl = el('dl', { 'class': 'v117s-recap' });
    function ligne(t, v) { if (v) { dl.appendChild(el('dt', { text: t })); dl.appendChild(el('dd', { text: v })); } }
    ligne('État', r.etat_libelle);
    ligne('Prestataire', r.prestataire_libelle);
    ligne('Niveau de signature', r.niveau);
    r.operations.forEach(function (o, i) {
      ligne(r.operations.length > 1 ? 'Compte (demande ' + (i + 1) + ')' : 'Compte émetteur', [o.compte.fournisseur, o.compte.connexion, o.compte.environnement === 'test' ? 'environnement d’essai' : 'production'].filter(Boolean).join(' — '));
    });
    ligne('Objet', r.titre);
    ligne('Message', r.message);
    ligne('Expiration', r.expiration);
    if (r.signataires.length) { ligne('Signataires' + (r.ordre_impose ? ' (ordre imposé)' : ''), r.signataires.map(function (s, i) { return (i + 1) + '. ' + (s.prenom + ' ' + s.nom).trim() + ' <' + s.courriel + '>'; }).join(' ; ')); }
    etat.corps.appendChild(dl);
    var ul = el('ul', { 'class': 'v117s-fichiers' });
    r.fichiers.forEach(function (f) {
      var champs = (f.champs || []).map(function (c) { return 'signataire ' + (c.signataire + 1) + ' : page ' + c.page; }).join(', ');
      ul.appendChild(el('li', {}, [el('strong', { text: f.nom }), el('span', { 'class': 'v117s-etat v117s-etat-' + f.etat, text: f.etat_libelle }),
        el('span', { 'class': 'v117s-meta', text: 'Empreinte ' + String(f.empreinte).slice(0, 16) + '…' + (champs ? ' · ' + champs : '') }),
        f.signe ? el('span', { 'class': 'v117s-meta', text: 'PDF signé rangé : ' + f.signe + (f.preuve ? ' · preuve : ' + f.preuve : '') }) : null]));
    });
    etat.corps.appendChild(ul);
    (r.avertissements || []).forEach(function (a) { etat.corps.appendChild(el('p', { 'class': 'v117s-alerte', text: a })); });
    (r.liens || []).forEach(function (l) {
      if (!l.lien) { return; }
      var champ = el('input', { type: 'text', readonly: true, value: l.lien, 'aria-label': 'Lien de signature de ' + l.nom });
      etat.corps.appendChild(el('div', { 'class': 'v117s-ligne' }, [champ, bouton('Copier le lien', 'ax-btn ghost', function () {
        champ.select(); (root.navigator.clipboard ? root.navigator.clipboard.writeText(l.lien) : Promise.reject()).then(function () { statut('Lien copié.'); }, function () { statut('Copiez le lien sélectionné (Ctrl+C).'); });
      })]));
    });
    if (r.erreur) { etat.corps.appendChild(el('p', { 'class': 'v117s-alerte', text: 'Dernière erreur : ' + r.erreur })); }
    etat.pied.textContent = '';
    if (r.etat === 'preparee') {
      var relu = el('input', { type: 'checkbox' });
      etat.corps.appendChild(el('label', { 'class': 'v117s-accord' }, [relu, 'J’ai relu le compte, les PDF, les signataires et l’emplacement des signatures.']));
      var tiers = null;
      if (r.tiers) { tiers = el('input', { type: 'checkbox' }); etat.corps.appendChild(el('label', { 'class': 'v117s-accord' }, [tiers, 'Je confirme le dépôt tel quel chez un tiers (le PDF ne peut pas être pseudonymisé).'])); }
      etat.pied.appendChild(bouton('Modifier', 'ax-btn ghost', function () {
        statut('Annulation de la préparation…');
        api('annuler', { demande: r.demande }).then(function (x) {
          if (!x.ok) { statut(x.donnees.message || 'Annulation impossible.'); return; }
          etat.recap = null; etat.cle = cle(); statut(''); majSections();
        });
      }));
      etat.pied.appendChild(bouton('Valider et envoyer', 'ax-btn', function () {
        if (!relu.checked) { statut('Cochez la case : vous avez relu le récapitulatif.'); relu.focus(); return; }
        if (tiers && !tiers.checked) { statut('Cochez la seconde case.'); tiers.focus(); return; }
        statut('Envoi au prestataire…');
        api('valider', { demande: r.demande, version: r.version, empreinte: r.empreinte, relu: true, confirmer_tiers: !!(tiers && tiers.checked) }).then(function (x) {
          if (!etat) { return; }   /* 5.6.121 (lot SG) : fenêtre fermée pendant l'envoi : la réponse ne s'affiche plus (le suivi la montre) */
          if (!x.ok) {
            statut(x.donnees.message || 'Envoi impossible.');
            if (/^controle_envoi_(a_valider|a_revalider)$/.test(String(x.donnees.error || ''))) {   /* 5.6.122 (HV7) : vérifier, puis renvoyer */
              var hote = etat.corps.querySelector('[data-ce122-hote]') || etat.corps.appendChild(el('div', { 'data-ce122-hote': '' }));
              var renvoyer = Array.prototype.filter.call(etat.pied.querySelectorAll('button'), function (b) { return b.textContent === 'Valider et envoyer'; })[0];
              controle122().then(function (c) { c.ouvrir(hote, { signature: r.demande }, function () { hote.replaceChildren(); statut(''); if (renvoyer && etat) { renvoyer.click(); } }); });
              return;
            }
            if (x.statut === 409) { api('demande?id=' + encodeURIComponent(r.demande)).then(function (y) { if (y.ok) { etat.recap = y.donnees; rendreRecap(); statut(x.donnees.message || ''); } }); }
            return;
          }
          etat.recap = x.donnees; rendreRecap(); statut('Demande transmise. Le PDF signé sera rangé à côté de l’original dès la fin de la signature.');
        });
      }));
    } else if (envoye) {
      etat.pied.appendChild(bouton('Actualiser l’état', 'ax-btn ghost', function () {
        statut('Lecture de l’état auprès du prestataire…');
        api('actualiser', { demande: r.demande }).then(function (x) { if (x.ok) { etat.recap = x.donnees; rendreRecap(); statut('État relu.'); } else { statut(x.donnees.message || 'Lecture impossible.'); } });
      }));
    }
    etat.pied.appendChild(bouton('Fermer', etat.pied.childNodes.length ? 'ax-btn ghost' : 'ax-btn', fermer));
    var premier = etat.pied.querySelector('button:last-child');
    if (premier) { premier.focus(); }
  }

  /* ---------------------------------------------------------------------------------------------- ouverture */
  function ouvrir(opts) {
    opts = opts || {};
    var fichiers = (opts.fichiers || []).filter(function (f) { return f && f.chemin; });
    if (etat) { fermer(); }
    var c = cadre('Signer électroniquement');
    etat = Object.assign(c, { opts: opts, retour: document.activeElement, apres: opts.apres, ctx: null, parcours: 'autres', prestataire: '', signataires: [], moi: {},
      champs: {}, ordre: true, titre: '', message: '', expiration: '', cle: cle(), recap: null, modifie: false, niveau: opts.niveau || '' });
    c.dialog.showModal();
    if (!fichiers.length) {
      c.corps.appendChild(el('p', { text: 'Sélectionnez au moins un PDF.' }));
      c.pied.appendChild(bouton('Fermer', 'ax-btn', fermer));
      c.pied.firstChild.focus();
      return;
    }
    statut('Lecture des PDF et des connexions…');
    api('contexte', { dossier: opts.dossier || '', fichiers: fichiers.map(function (f) { return { source: f.source || 'nextcloud', chemin: f.chemin }; }) }).then(function (r) {
      if (!etat) { return; }
      if (!r.ok) {
        statut(r.donnees.message || 'Fenêtre indisponible.');
        c.pied.textContent = ''; c.pied.appendChild(bouton('Fermer', 'ax-btn', fermer)); c.pied.firstChild.focus();
        return;
      }
      etat.ctx = r.donnees;
      etat.prestataire = r.donnees.defaut || '';
      if (opts.prestataire && (r.donnees.prestataires || []).some(function (x) { return x.id === opts.prestataire; })) { etat.prestataire = opts.prestataire; }   /* 5.6.121 (lot SG) */
      etat.moi = Object.assign({ prenom: '', nom: '', courriel: '' }, r.donnees.moi || {});
      etat.titre = r.donnees.fichiers.length === 1 ? 'Signature : ' + r.donnees.fichiers[0].nom.replace(/\.pdf$/i, '') : 'Signature de ' + r.donnees.fichiers.length + ' documents';
      statut('');
      majSections();
      var premier = c.corps.querySelector('input, select, button');
      if (premier) { premier.focus(); }
    });
  }

  function etats(source, chemins) {
    return api('etats', { source: source, chemins: chemins || [] }).then(function (r) { return r.ok ? (r.donnees.etats || {}) : {}; });
  }

  root.axiorhubSignature = { ouvrir: ouvrir, etats: etats, logique: logique };

  /* Dossier › Travaux : PDF cochés puis « Signer… ». */
  document.addEventListener('click', function (ev) {
    var b = ev.target && ev.target.closest ? ev.target.closest('[data-v117s-ouvrir]') : null;
    if (!b) { return; }
    var zone = b.closest('details, section, form') || document;
    var fichiers = Array.prototype.slice.call(zone.querySelectorAll('[data-v117s-fichier]:checked')).map(function (x) {
      return { source: x.getAttribute('data-source') || 'nextcloud', chemin: x.getAttribute('data-chemin'), nom: x.getAttribute('data-nom') || '' };
    });
    ouvrir({ dossier: b.getAttribute('data-dossier') || '', fichiers: fichiers, apres: function () { root.location.reload(); } });
  });
})(typeof window !== 'undefined' ? window : this);
