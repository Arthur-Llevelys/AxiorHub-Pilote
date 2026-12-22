/* AxiorHub 5.6.129 (lot B, étape 4) — messagerie multicomptes.
   - Sélecteur des comptes à gauche de la boîte : tous les comptes, certains, ou un seul ; le choix est gardé sur ce poste.
   - Compte affiché rappelé au-dessus de la liste ; badge du compte sur chaque ligne de la boîte de réception unifiée.
   - Compte de chaque appel de la messagerie, dans l'adresse (``?compte=…``) : liste, dossiers, lecture, actions, rédaction. Un appel
     qui désigne un courriel (numéro, clé) emporte le compte du courriel ouvert ; le serveur refuse proprement les fonctions qui ne savent
     pas encore travailler depuis un compte ajouté, au lieu de lire le message de même numéro dans la boîte du cabinet.
   - Rédaction ouverte en plein écran selon les réglages de la personne (nouveau message ; répondre, répondre à tous, transférer) ;
     « Plein écran / Quitter le plein écran » ne change que ce brouillon, jamais les réglages.
   Aucun HTML venant du serveur n'est injecté : tout est construit ici. */
(function () {
  'use strict';
  if (window.axh56129) return;
  var meta = function (n) { return (document.querySelector('meta[name="' + n + '"]') || {}).content || ''; };
  var prefix = meta('axiorhub-prefix');
  var CLE = 'axh56129.selection';
  var TEINTES = ['#2563eb', '#059669', '#b45309', '#7c3aed', '#be123c', '#0e7490', '#4d7c0f', '#a21caf'];
  var $ = function (s, r) { return (r || document).querySelector(s); };
  function el(tag, attrs, children) {
    var node = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      if (k === 'text') node.textContent = attrs[k];
      else if (k === 'class') node.className = attrs[k];
      else node.setAttribute(k, attrs[k]);
    });
    (children || []).forEach(function (c) { if (c) node.appendChild(c); });
    return node;
  }

  var C = window.axh56129 = { comptes: [], prefs: {}, selection: null, courant: '', charge: false };
  var historique = function () { var h = C.comptes.filter(function (c) { return c.historique; })[0]; return h ? h.id : ''; };
  var visibles = function () { return C.comptes.filter(function (c) { return c.actif || c.historique; }); };
  C.plusieurs = function () { return visibles().length > 1; };
  C.choisis = function () {
    var ids = visibles().map(function (c) { return c.id; });
    var sel = (C.selection || []).filter(function (x) { return ids.indexOf(x) >= 0; });
    return sel.length ? sel : ids;
  };
  C.unifiee = function () { return C.plusieurs() && C.choisis().length > 1; };
  C.unique = function () { var c = C.choisis(); return c.length === 1 ? c[0] : ''; };
  C.defaut = function () { var d = C.comptes.filter(function (c) { return c.defaut; })[0]; return d ? d.id : historique(); };
  C.libelle = function (id) { var c = C.comptes.filter(function (x) { return x.id === id; })[0]; return c ? c.libelle : id; };
  C.valeurListe = function () { return C.choisis().length === visibles().length ? '*' : C.choisis().join(','); };
  C.compteDossiers = function () { return C.unique() || C.defaut(); };
  C.compteAppel = function () { return C.courant || C.unique() || C.defaut(); };
  C.badge = function (id, libelle) {
    var i = Math.max(0, C.comptes.map(function (c) { return c.id; }).indexOf(id));
    var b = el('span', { 'class': 'cp129-badge', title: 'Compte : ' + (libelle || C.libelle(id)), text: libelle || C.libelle(id) });
    b.style.setProperty('--cp129-teinte', TEINTES[i % TEINTES.length]);
    return b;
  };

  // ------------------------------------------------------------------------------------- compte de chaque appel de la messagerie
  var PAR_COMPTE = /^(m5625\/boite\/|m5628\/|m56106\/boite\/)/;
  var DESIGNE = /"(uid|source_uid|key|mail_key)"\s*:/;
  function valeurPour(nom, corps) {
    var route = nom.split('?')[0], requete = nom.indexOf('?') >= 0 ? nom.slice(nom.indexOf('?') + 1) : '';
    var dossier = /(^|&)dossier=[^&]/.test(requete);
    if (route === 'm5625/boite/liste') return dossier ? C.compteDossiers() : (C.unifiee() ? C.valeurListe() : C.compteDossiers());
    if (route === 'm5625/boite/dossiers' || route === 'm56106/boite/dossiers') return C.compteDossiers();
    if (/^m56106\/boite\/(actions|dossier\/tout-lu)$/.test(route) && C.unifiee() && !dossier && !/"dossier"\s*:\s*"[^"]/.test(corps)) return C.valeurListe();
    if (PAR_COMPTE.test(route)) return C.compteAppel();
    if (/(^|&)(uid|key)=/.test(requete) || DESIGNE.test(corps)) {   // fonction d'un courriel : seulement pour un compte ajouté
      var c = C.compteAppel();
      return c && c !== historique() ? c : '';
    }
    return '';
  }
  var fetchOrigine = window.fetch ? window.fetch.bind(window) : null;
  if (fetchOrigine) {
    window.fetch = function (entree, options) {
      try {
        if (typeof entree === 'string' && C.plusieurs() && entree.indexOf('/api440/') >= 0) {
          var nom = entree.split('/api440/')[1] || '';
          if (!/[?&]compte=/.test(nom)) {
            var corps = options && typeof options.body === 'string' ? options.body : '';
            var v = valeurPour(nom, corps);
            if (v) entree += (entree.indexOf('?') >= 0 ? '&' : '?') + 'compte=' + encodeURIComponent(v);
          }
        }
      } catch (e) { /* l'appel part tel quel : compte du cabinet */ }
      return fetchOrigine(entree, options);
    };
  }

  // ------------------------------------------------------------------------------------- sélecteur des comptes et compte affiché
  function lireSelection() {
    try { var v = JSON.parse(window.localStorage.getItem(CLE) || 'null'); return Array.isArray(v) ? v.map(String) : null; } catch (e) { return null; }
  }
  function garderSelection() {
    try {
      if (C.choisis().length === visibles().length) window.localStorage.removeItem(CLE);
      else window.localStorage.setItem(CLE, JSON.stringify(C.choisis()));
    } catch (e) { /* stockage refusé : le choix vaut pour cette page */ }
  }
  function affiche() {
    var zone = $('#cp129-affiche');
    if (!zone) return;
    zone.textContent = '';
    if (!C.plusieurs()) { zone.hidden = true; return; }
    zone.hidden = false;
    var ids = C.choisis();
    if (ids.length === visibles().length) zone.appendChild(el('span', { text: 'Comptes affichés : tous (' + ids.length + ')' }));
    else zone.appendChild(el('span', { text: (ids.length > 1 ? 'Comptes affichés : ' : 'Compte affiché : ') }));
    if (ids.length < visibles().length || ids.length === 1) ids.forEach(function (id) { zone.appendChild(C.badge(id)); });
    var boite = $('#bx5625');
    if (boite) boite.classList.toggle('cp129-unifiee', C.unifiee());
    var dossiers = $('#bx5625-flist'), note = $('#cp129-note');
    if (dossiers) dossiers.hidden = C.unifiee();
    if (note) note.hidden = !C.unifiee();
  }
  function recharger() {
    C.courant = '';
    garderSelection();
    affiche();
    var L = window.axh5625Liste;
    if (!L) return;
    L.etat.folder = ''; L.etat.role = 'inbox'; L.etat.page = 1; L.etat.current = null;
    var t = $('#bx5625-title'); if (t) t.textContent = 'Boîte de réception';
    if (L.ctx) { try { L.ctx().clear(); } catch (e) { /* panneau déjà vide */ } }
    if (L.dossiers && !C.unifiee()) L.dossiers();
    L.recharger();
  }
  function selecteur() {
    var nav = $('.bx5625-folders');
    if (!nav || $('#cp129-comptes') || !C.plusieurs()) return;
    var champ = el('fieldset', { id: 'cp129-comptes', 'class': 'cp129-comptes' }, [el('legend', { text: 'Comptes' })]);
    var tous = el('input', { type: 'checkbox', 'data-cp129-tous': '' });
    champ.appendChild(el('label', { 'class': 'cp129-choix' }, [tous, el('span', { text: 'Tous les comptes' })]));
    var cases = [];
    visibles().forEach(function (c) {
      var i = el('input', { type: 'checkbox', value: c.id });
      cases.push(i);
      champ.appendChild(el('label', { 'class': 'cp129-choix', title: c.adresse || c.libelle }, [i, C.badge(c.id, c.libelle),
        c.actif ? null : el('span', { 'class': 'ax-muted', text: ' (suspendu)' })]));
    });
    var maj = function () {
      var ids = C.choisis();
      cases.forEach(function (i) { i.checked = ids.indexOf(i.value) >= 0; });
      tous.checked = ids.length === visibles().length;
    };
    tous.addEventListener('change', function () { C.selection = null; maj(); recharger(); });
    cases.forEach(function (i) {
      i.addEventListener('change', function () {
        var ids = cases.filter(function (x) { return x.checked; }).map(function (x) { return x.value; });
        if (!ids.length) { i.checked = true; return; }   // au moins un compte affiché
        C.selection = ids; maj(); recharger();
      });
    });
    maj();
    var titre = nav.querySelector('h2');
    nav.insertBefore(champ, titre || nav.firstChild);
    nav.insertBefore(el('p', { id: 'cp129-note', 'class': 'ax-muted cp129-note', hidden: 'hidden',
      text: 'Boîte de réception de plusieurs comptes. Pour les autres dossiers (Envoyés, Brouillons…), choisissez un seul compte.' }), titre ? titre.nextSibling : null);
    var tete = $('.bx5625-head');
    if (tete && !$('#cp129-affiche')) tete.insertBefore(el('p', { id: 'cp129-affiche', 'class': 'cp129-affiche', role: 'status' }), ($('#bx5625-title') || {}).nextSibling || null);
  }
  C.apresListe = function (d, rows) {   // appelé par v5625.js après chaque liste
    affiche();
    (d.pannes || []).forEach(function (p) {
      rows.appendChild(el('p', { 'class': 'ax-alert cp129-panne', role: 'alert', text: 'Compte « ' + p.libelle + ' » indisponible : ' + p.message }));
    });
  };

  // ------------------------------------------------------------------------------------- plein écran selon les réglages ; OpenPGP
  document.addEventListener('axh:redaction-ouverte', function (ev) {
    var form = ev.detail && ev.detail.form;
    if (!form) return;
    if (C.pgp && !form.querySelector('[name="pgp"]')) {   // étape 5 : OpenPGP/MIME (GnuPG présent sur ce poste)
      var choix = el('select', { name: 'pgp', 'aria-label': 'OpenPGP', 'class': 'cp129-pgp' }, [
        el('option', { value: '', text: 'OpenPGP : non' }), el('option', { value: 'signer', text: 'Signer (OpenPGP)' }),
        el('option', { value: 'chiffrer', text: 'Chiffrer (OpenPGP)' }), el('option', { value: 'signer_chiffrer', text: 'Signer et chiffrer (OpenPGP)' })]);
      var actions = form.querySelector('.bx5628-actions');
      if (actions) actions.insertBefore(choix, actions.querySelector('.ax-muted')); else form.appendChild(choix);
    }
    var mode = form.getAttribute('data-compose-mode') || '';
    var cle = mode === 'nouveau' ? 'new_fullscreen' : (/^(repondre|repondre_tous|transferer)$/.test(mode) ? 'reply_fullscreen' : '');
    if (!cle || C.prefs[cle] !== true) return;
    setTimeout(function () {   // le bouton « Plein écran » est posé par v56127-messagerie.js sur le même événement
      var b = form.querySelector('[data-mc127-plein]');
      if (b && !form.classList.contains('mc127-plein')) b.click();
    }, 0);
  });

  // ------------------------------------------------------------------------------------- chargement
  function charger() {
    if (!fetchOrigine || !document.querySelector('meta[name="axiorhub-csrf"]')) return;
    if (!$('#bx5625') && !/\/(courriels|a-relire)(\/|$)/.test(window.location.pathname)) return;   // pages de la messagerie seulement
    fetchOrigine(prefix + '/api440/m56129/comptes/liste', { credentials: 'same-origin' }).then(function (r) { return r.ok ? r.json() : null; }).then(function (d) {
      if (!d || !Array.isArray(d.comptes)) return;
      C.comptes = d.comptes; C.prefs = d.preferences || {}; C.charge = true; C.pgp = d.pgp === true;
      C.selection = lireSelection();
      if (!C.plusieurs()) return;
      var boite = $('#bx5625');
      if (!boite || boite.hidden) return;
      selecteur();
      recharger();
    }).catch(function () { /* comptes indisponibles : messagerie du compte du cabinet, comme en 5.6.128 */ });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', charger); else charger();
}());
