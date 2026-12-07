/* AxiorHub 5.6.113 (lot 8) — « Notes » depuis l'en-tête d'Aujourd'hui : fenêtre flottante NON modale (dialog.show()), déplaçable par sa
   barre (souris, doigt, ou Alt + flèches), redimensionnable, position et taille mémorisées par compte (m56113/notes/fenetre).
   - Texte enregistré tout seul (révision lue, 409 = texte de l'autre personne présenté, rien n'est écrasé) ; brouillon gardé par le navigateur
     tant qu'il n'est pas reçu par le serveur.
   - Rattachement à un dossier par recherche (m57/dossiers : droits et dossiers réservés appliqués par le serveur) ; note partagée avec le
     dossier par défaut, case « Note privée » ; sans dossier, la note reste personnelle.
   - Historique paginé et recherche plein texte (sans tenir compte des accents) ; versions et retour en arrière.
   - « Ranger dans le dossier » (Word), « Enregistrer en Markdown » (fichier lisible avec ses pièces), « Ajouter à la note commune ».
   - Commandes « / » : questions préenregistrées posées à l'IA en tâche de fond ; la réponse est proposée, insérée seulement sur clic.
   - La dictée équipe le champ de la note (v310.js) ; tout texte par textContent ; aucun style en ligne écrit dans le HTML (positions par
     style.setProperty, permis par la politique de sécurité). Accessibilité : focus au champ, Échap ferme, annonces dans une zone d'état. */
(function () {
  'use strict';
  var doc = document, racine = window;
  var bouton = doc.querySelector('[data-n113-ouvrir]'), source = doc.querySelector('script[data-n113-config]');
  if (!bouton || !source) return;
  var cfg;
  try { cfg = JSON.parse(source.textContent || '{}'); } catch (e) { return; }
  var M = cfg.messages || {};
  function T(k, v) {
    var s = M['n113.' + k];
    if (s === undefined || s === null) s = k;
    if (typeof s === 'object') s = s.other || '';
    return v ? String(s).replace(/\{(\w+)\}/g, function (x, n) { return v[n] !== undefined && v[n] !== null ? v[n] : x; }) : String(s);
  }
  function meta(n) { var x = doc.querySelector('meta[name="' + n + '"]'); return x ? x.content : ''; }
  var csrf = meta('axiorhub-csrf');
  var PETIT = 600, DELAI_ENREG = 2000, SONDAGE = 2000;

  function el(tag, cls, text) { var n = doc.createElement(tag); if (cls) n.className = cls; if (text !== undefined) n.textContent = text; return n; }
  function btn(text, cls, aide) { var b = el('button', 'ax-btn ' + (cls || 'ghost'), text); b.type = 'button'; if (aide) b.title = aide; return b; }
  function cle() {
    var t = new Uint8Array(16), c = racine.crypto;
    if (c && c.getRandomValues) c.getRandomValues(t); else for (var i = 0; i < 16; i++) t[i] = Math.floor(Math.random() * 256);
    return 'n113-' + Array.prototype.map.call(t, function (o) { return ('0' + o.toString(16)).slice(-2); }).join('');
  }
  function lire(r) {
    return r.json().catch(function () { return {}; }).then(function (d) {
      if (!r.ok || (d && d.error)) { var x = new Error((d && d.message) || ('HTTP ' + r.status)); x.code = d && d.error; x.statut = r.status; x.donnees = d; throw x; }
      return d;
    });
  }
  function get(route, params) {
    var q = params ? '?' + new URLSearchParams(params).toString() : '';
    return racine.fetch(cfg.api + route + q, { credentials: 'same-origin', cache: 'no-store' }).then(lire);
  }
  function post(route, corps) {
    corps = Object.assign({ cle: cle() }, corps || {});
    return racine.fetch(cfg.api + route, { method: 'POST', credentials: 'same-origin', cache: 'no-store',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }, body: JSON.stringify(corps) }).then(lire);
  }
  function plier(s) { return String(s || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase(); }
  function stock(fn) { try { return fn(racine.localStorage); } catch (e) { return null; } }
  function date(s) { return String(s || '').slice(0, 16).replace('T', ' '); }

  /* ------------------------------------------------------------------ état */
  var fenetre = null, refs = {}, note = null, modifie = false, enCours = false, encore = false, vol = Promise.resolve(), minuterie = null, sondage = null;
  var dossierEnAttente = { id: '', libelle: '' }, vues = new Set(), position = null, pageHist = 1;
  var NOUVELLE = { id: 0, revision: 0, titre: '', texte: '', dossier: '', dossier_libelle: '', partage: 'dossier', mienne: true, pieces: [] };
  var api = { T: T, el: el, btn: btn, get: get, post: post, cle: cle, dire: dire, cfg: cfg, note: function () { return note; },
              assurer: function () { return assurer(); }, recharger: function () { return ouvrirNote(note && note.id); } };
  racine.ax113Notes = api;                       /* lots 8.2 à 8.5 : volets ajoutés à la fenêtre (Lire par l'IA, voix, pièces, schéma) */

  function dire(texte, erreur) {
    if (!refs.etat) return;
    refs.etat.textContent = texte || '';
    if (erreur) refs.etat.setAttribute('data-erreur', '1'); else refs.etat.removeAttribute('data-erreur');
  }
  /* 5.6.118 (lot F, F1) : copie locale commune (v56118-sauvegarde.js) : compte ET poste, datée, gardée 7 jours, purgée à l'ouverture et à
     la déconnexion ; une copie de l'ancien format (5.6.113, « n113-brouillon: ») est reprise une fois dans le nouveau, jamais jetée. */
  var S = racine.axSauvegarde118 || null, cles = S ? S.cles('n113') : null, ZONE = 'n113';
  function cleBrouillon(id) { return 'n113-brouillon:' + cfg.prefix + ':' + cfg.compte + ':' + (id || 'nouvelle'); }
  function garderBrouillon() {
    var id = note && note.id;
    if (S) { S.copie.ecrire(ZONE, id || 'nouvelle', { titre: refs.titre.value, texte: refs.texte.value }, note ? note.revision : 0); return; }
    var v = JSON.stringify({ titre: refs.titre.value, texte: refs.texte.value, revision: note ? note.revision : 0, t: Date.now() });
    stock(function (s) { s.setItem(cleBrouillon(id), v.slice(0, 200000)); });
  }
  function oublierBrouillon(id) { if (S) S.copie.oublier(ZONE, id || 'nouvelle'); stock(function (s) { s.removeItem(cleBrouillon(id)); }); }
  function brouillon(id) {
    var v = stock(function (s) { return s.getItem(cleBrouillon(id)); }), ancien = null;
    try { ancien = v ? JSON.parse(v) : null; } catch (e) { ancien = null; }
    if (!S) return ancien;
    if (ancien && (ancien.titre || ancien.texte) && !S.copie.lire(ZONE, id || 'nouvelle')) {
      S.copie.ecrire(ZONE, id || 'nouvelle', { titre: ancien.titre || '', texte: ancien.texte || '' }, ancien.revision || 0);
    }
    if (v) stock(function (s) { s.removeItem(cleBrouillon(id)); });
    var c = S.copie.lire(ZONE, id || 'nouvelle');
    return c ? { titre: c.contenu.titre || '', texte: c.contenu.texte || '', revision: c.base, t: c.t } : null;
  }
  function texteNote(x) { return (x && x.titre ? x.titre + '\n\n' : '') + ((x && x.texte) || ''); }
  function etatSauvegarde(nature, v) { if (S && refs.sauv) S.afficher(refs.sauv, nature, v); }
  /* « Récupérer ma saisie » : saisie non enregistrée proposée, jamais reprise d'office ni jetée sans prévenir (copie identique : retirée). */
  function proposerReprise(n) {
    var vieux = refs.ed.querySelector('[data-sv118-reprise]');
    if (vieux) vieux.fermer();
    if (!S) return;
    brouillon(n.id);                                    /* reprise éventuelle de l'ancien format */
    S.reprise({ zone: ZONE, id: n.id || 'nouvelle', base: n.id ? n.revision : null, actuel: texteNote(n),
      texte: function (c) { return texteNote(c); },
      identique: function (c) { return (c.titre || '') === (n.titre || '') && (c.texte || '') === (n.texte || ''); },
      appliquer: function (c) { refs.titre.value = c.titre || ''; refs.texte.value = c.texte || ''; saisie(); },
      annoncer: function (m) { dire(m); }, conteneur: refs.ed, avant: refs.ed.firstChild });
  }

  /* ------------------------------------------------------------------ fenêtre */
  function construire() {
    var d = el('dialog', 'n113-fenetre');
    d.setAttribute('aria-labelledby', 'n113-titre-fenetre');
    var barre = el('div', 'n113-barre');
    barre.setAttribute('data-n113-poignee', '');
    barre.title = T('fenetre.deplacer');
    var h = el('h2', 'n113-titre-fenetre', T('fenetre.titre')); h.id = 'n113-titre-fenetre';
    var cmd = el('div', 'n113-commandes');
    var nouv = btn(T('nouvelle'), 'ghost n113-nouvelle'), hist = btn(T('historique'), 'ghost n113-hist'), plein = btn('⤢', 'ghost n113-plein', T('fenetre.agrandir'));
    var fermer = btn('✕', 'ghost n113-fermer', T('fenetre.fermer'));
    plein.setAttribute('aria-label', T('fenetre.agrandir')); fermer.setAttribute('aria-label', T('fenetre.fermer'));
    hist.setAttribute('aria-pressed', 'false');
    [nouv, hist, plein, fermer].forEach(function (b) { cmd.appendChild(b); });
    barre.appendChild(h); barre.appendChild(cmd);
    var etat = el('p', 'n113-etat'); etat.setAttribute('role', 'status'); etat.setAttribute('aria-live', 'polite');
    var corps = el('div', 'n113-corps');

    /* --- édition */
    var ed = el('section', 'n113-edition'); ed.setAttribute('aria-label', T('edition'));
    var lt = el('label', 'n113-champ', T('champ.titre')), titre = el('input', 'n113-saisie-titre');
    titre.type = 'text'; titre.autofocus = true; titre.maxLength = (cfg.limites || {}).titre || 200; titre.setAttribute('data-no-dictation', ''); titre.autocomplete = 'off';
    lt.appendChild(titre);
    var bd = el('div', 'n113-dossier');
    var ld = el('label', 'n113-champ', T('champ.dossier')), rech = el('input', 'n113-recherche-dossier');
    rech.type = 'search'; rech.setAttribute('role', 'combobox'); rech.setAttribute('aria-expanded', 'false'); rech.setAttribute('aria-autocomplete', 'list');
    rech.setAttribute('aria-controls', 'n113-dossiers'); rech.setAttribute('data-no-dictation', ''); rech.placeholder = T('dossier.chercher'); rech.autocomplete = 'off';
    ld.appendChild(rech);
    var choisi = el('p', 'n113-dossier-choisi'), libelle = el('span', 'n113-dossier-libelle'), retirer = btn(T('dossier.retirer'), 'ghost n113-dossier-retirer');
    choisi.appendChild(libelle); choisi.appendChild(retirer);
    var res = el('ul', 'n113-dossiers'); res.id = 'n113-dossiers'; res.setAttribute('role', 'listbox'); res.setAttribute('aria-label', T('dossier.resultats')); res.hidden = true;
    bd.appendChild(ld); bd.appendChild(choisi); bd.appendChild(res);
    var lp = el('label', 'n113-prive'), prive = el('input');
    prive.type = 'checkbox'; lp.appendChild(prive); lp.appendChild(doc.createTextNode(' ' + T('prive')));
    var aidePartage = el('p', 'n113-aide');
    var ltx = el('label', 'n113-champ n113-champ-texte', T('champ.texte')), texte = el('textarea', 'n113-saisie-texte');
    texte.rows = 10; texte.maxLength = (cfg.limites || {}).texte || 100000; texte.placeholder = T('texte.aide'); texte.setAttribute('aria-describedby', 'n113-aide-commandes');
    ltx.appendChild(texte);
    var aideCmd = el('p', 'n113-aide', T('commandes.aide')); aideCmd.id = 'n113-aide-commandes';
    var menu = el('ul', 'n113-menu-commandes'); menu.id = 'n113-menu-commandes'; menu.setAttribute('role', 'listbox'); menu.setAttribute('aria-label', T('commandes.titre')); menu.hidden = true;
    var actions = el('div', 'n113-actions');
    var enreg = btn(T('enregistrer'), 'n113-enregistrer'), vers = btn(T('versions'), 'ghost n113-versions-btn'), word = btn(T('ranger.word'), 'ghost n113-word'),
        md = btn(T('ranger.markdown'), 'ghost n113-markdown'), commune = btn(T('commune'), 'ghost n113-commune'), suppr = btn(T('supprimer'), 'ghost n113-supprimer');
    [enreg, vers, word, md, commune, suppr].forEach(function (b) { actions.appendChild(b); });
    var volets = el('div', 'n113-volets');            /* volets des lots 8.2 à 8.5 */
    var reponses = el('div', 'n113-reponses'); reponses.setAttribute('aria-label', T('reponses.titre'));
    var conflit = el('div', 'n113-conflit'); conflit.hidden = true; conflit.setAttribute('role', 'alert');
    var versions = el('section', 'n113-liste-versions'); versions.hidden = true; versions.setAttribute('aria-label', T('versions'));
    /* 5.6.118 (lot F, F1) : ligne d'état sous la zone de rédaction (« Enregistrement… », « Enregistré à … » au reçu, « Hors connexion… ») */
    var sauv = S ? S.ligneEtat(null, 'n113-sauvegarde') : el('p', 'n113-sauvegarde');
    [lt, bd, lp, aidePartage, ltx, sauv, aideCmd, menu, actions, conflit, reponses, volets, versions].forEach(function (n) { ed.appendChild(n); });

    /* --- historique */
    var hi = el('section', 'n113-historique'); hi.hidden = true; hi.setAttribute('aria-label', T('historique'));
    var lr = el('label', 'n113-champ', T('historique.chercher')), q = el('input', 'n113-recherche');
    q.type = 'search'; q.setAttribute('data-no-dictation', ''); q.autocomplete = 'off'; lr.appendChild(q);
    var total = el('p', 'n113-total'); total.setAttribute('aria-live', 'polite');
    var liste = el('ul', 'n113-liste'), nav = el('div', 'n113-pages');
    var prec = btn(T('page.precedente'), 'ghost'), suiv = btn(T('page.suivante'), 'ghost');
    nav.appendChild(prec); nav.appendChild(suiv);
    [lr, total, liste, nav].forEach(function (n) { hi.appendChild(n); });

    corps.appendChild(ed); corps.appendChild(hi);
    d.appendChild(barre); d.appendChild(etat); d.appendChild(corps);
    (doc.getElementById('ws-main') || doc.body).appendChild(d);
    refs = { d: d, barre: barre, etat: etat, titre: titre, texte: texte, rech: rech, res: res, choisi: choisi, libelle: libelle, retirer: retirer,
             prive: prive, aidePartage: aidePartage, menu: menu, enreg: enreg, vers: vers, word: word, md: md, commune: commune, suppr: suppr,
             reponses: reponses, conflit: conflit, versions: versions, volets: volets, ed: ed, hi: hi, q: q, total: total, liste: liste, prec: prec,
             suiv: suiv, hist: hist, nouv: nouv, plein: plein, fermer: fermer, sauv: sauv };
    api.refs = refs;

    fermer.addEventListener('click', fermerFenetre);
    plein.addEventListener('click', function () {   // 5.6.117 : agrandie = toute la page ; la position et la taille mémorisées ne s'appliquent qu'à la fenêtre normale
      var grand = d.classList.toggle('n113-grand');
      plein.setAttribute('aria-pressed', String(grand));
      if (grand) ['left', 'top', 'width', 'height'].forEach(function (k) { d.style.removeProperty(k); }); else placer();
    });
    nouv.addEventListener('click', function () { vider(); afficherEdition(); refs.titre.focus(); });
    hist.addEventListener('click', function () { if (refs.hi.hidden) afficherHistorique(); else afficherEdition(); });
    d.addEventListener('keydown', clavier);
    titre.addEventListener('input', saisie);
    titre.addEventListener('blur', function () { if (modifie) sauver(); });   /* 5.6.118 : sortie du champ = enregistrement */
    texte.addEventListener('input', function () { saisie(); commandes(); });
    texte.addEventListener('keydown', toucheMenu);
    texte.addEventListener('blur', function () { racine.setTimeout(function () { menu.hidden = true; }, 200); if (modifie) sauver(); });
    enreg.addEventListener('click', function () { sauver(true); });
    vers.addEventListener('click', basculerVersions);
    word.addEventListener('click', function () { ranger('word'); });
    md.addEventListener('click', function () { ranger('markdown'); });
    commune.addEventListener('click', versCommune);
    suppr.addEventListener('click', supprimer);
    prive.addEventListener('change', function () { changerPartage(prive.checked ? 'prive' : 'dossier'); });
    retirer.addEventListener('click', function () { choisirDossier('', ''); });
    rech.addEventListener('input', chercherDossiers);
    rech.addEventListener('keydown', toucheDossiers);
    q.addEventListener('input', function () { pageHist = 1; racine.clearTimeout(q._t); q._t = racine.setTimeout(historique, 250); });
    prec.addEventListener('click', function () { if (pageHist > 1) { pageHist--; historique(); } });
    suiv.addEventListener('click', function () { pageHist++; historique(); });
    deplacement(barre);
    if (racine.ResizeObserver) new racine.ResizeObserver(function () { memoriser(); }).observe(d);
    racine.addEventListener('resize', function () { if (d.open) placer(); });
    racine.addEventListener('pagehide', fermeturePage);
    doc.addEventListener('visibilitychange', function () { if (doc.visibilityState === 'hidden') fermeturePage(); });
    doc.dispatchEvent(new CustomEvent('ax113:fenetre', { detail: api }));
    return d;
  }

  function petit() { return (racine.innerWidth || 0) <= PETIT; }
  function appliquer(p) {
    var d = refs.d;
    if (petit() || !p || d.classList.contains('n113-grand')) { ['left', 'top', 'width', 'height'].forEach(function (k) { d.style.removeProperty(k); }); return; }
    var l = Math.min(p.l || 520, racine.innerWidth - 16), h = Math.min(p.h || 560, racine.innerHeight - 16);
    var x = Math.max(0, Math.min(p.x || 0, racine.innerWidth - Math.min(l, 160))), y = Math.max(0, Math.min(p.y || 0, racine.innerHeight - 48));
    d.style.setProperty('left', x + 'px'); d.style.setProperty('top', y + 'px');
    d.style.setProperty('width', l + 'px'); d.style.setProperty('height', h + 'px');
  }
  function placer() { appliquer(position); }
  function memoriser(immediat) {
    if (!refs.d || !refs.d.open || petit() || refs.d.classList.contains('n113-grand')) return;   /* 5.6.117 : la taille agrandie n'est pas mémorisée */
    racine.clearTimeout(memoriser._t);
    function garder() {
      memoriser._t = null;
      if (!refs.d.open || petit() || refs.d.classList.contains('n113-grand')) return;   /* fermée ou agrandie entre-temps : rien à mémoriser */
      var r = refs.d.getBoundingClientRect();
      if (r.width < 50 || r.height < 50) return;
      var p = { x: Math.round(r.left), y: Math.round(r.top), l: Math.round(r.width), h: Math.round(r.height) };
      if (position && p.x === position.x && p.y === position.y && p.l === position.l && p.h === position.h) return;
      position = p;
      post('fenetre', p).catch(function () { /* préférence non gardée : sans conséquence */ });
    }
    if (immediat) garder(); else memoriser._t = racine.setTimeout(garder, 800);
  }
  function deplacement(barre) {
    var depart = null;
    barre.addEventListener('pointerdown', function (ev) {
      if (petit() || ev.button !== 0 || ev.target.closest('button, input, a')) return;
      var r = refs.d.getBoundingClientRect();
      depart = { x: ev.clientX - r.left, y: ev.clientY - r.top, l: r.width, h: r.height };
      barre.setPointerCapture(ev.pointerId);
      refs.d.classList.add('n113-deplace');
    });
    barre.addEventListener('pointermove', function (ev) {
      if (!depart) return;
      appliquer({ x: ev.clientX - depart.x, y: ev.clientY - depart.y, l: depart.l, h: depart.h });
    });
    function fin(ev) {
      if (!depart) return;
      depart = null;
      try { barre.releasePointerCapture(ev.pointerId); } catch (e) { /* déjà relâché */ }
      refs.d.classList.remove('n113-deplace');
      memoriser();
    }
    barre.addEventListener('pointerup', fin);
    barre.addEventListener('pointercancel', fin);
  }
  function clavier(ev) {
    if (ev.key === 'Escape') {
      if (!refs.menu.hidden) { refs.menu.hidden = true; ev.preventDefault(); return; }
      if (!refs.res.hidden) { refs.res.hidden = true; refs.rech.setAttribute('aria-expanded', 'false'); ev.preventDefault(); return; }
      ev.preventDefault();
      fermerFenetre();
      return;
    }
    if (ev.altKey && !petit() && /^Arrow/.test(ev.key)) {      /* déplacement au clavier */
      var r = refs.d.getBoundingClientRect(), pas = 24;
      var dx = ev.key === 'ArrowLeft' ? -pas : ev.key === 'ArrowRight' ? pas : 0, dy = ev.key === 'ArrowUp' ? -pas : ev.key === 'ArrowDown' ? pas : 0;
      appliquer({ x: r.left + dx, y: r.top + dy, l: r.width, h: r.height });
      memoriser();
      ev.preventDefault();
    }
  }
  function ouvrirFenetre() {
    if (!fenetre) fenetre = construire();
    if (fenetre.open) { refs.texte.focus(); return; }
    fenetre.show();                              /* non modale : la page reste utilisable */
    bouton.setAttribute('aria-expanded', 'true');
    var pret = position ? Promise.resolve(position) : get('fenetre').then(function (p) { position = (p && p.l) ? p : null; return position; }, function () { return null; });
    pret.then(placer);
    var derniere = stock(function (s) { return s.getItem('n113-derniere:' + cfg.prefix + ':' + cfg.compte); });
    if (!note) {
      if (derniere && /^\d+$/.test(derniere)) ouvrirNote(+derniere).catch(function () { vider(); });
      else vider();
    }
    afficherEdition();
    racine.setTimeout(function () { (refs.titre.value ? refs.texte : refs.titre).focus(); }, 0);
    dire(T('fenetre.ouverte'));
  }
  function fermerFenetre() {
    if (memoriser._t) memoriser(true);                     /* déplacement juste avant la fermeture : gardé */
    if (modifie) { garderBrouillon(); sauver(); }
    racine.clearInterval(sondage); sondage = null;
    if (fenetre && fenetre.open) fenetre.close();
    bouton.setAttribute('aria-expanded', 'false');
    bouton.focus();
  }
  bouton.addEventListener('click', function () { if (fenetre && fenetre.open) fermerFenetre(); else ouvrirFenetre(); });
  /* 5.6.113 : lien direct vers une note (« Ouvrir la note du dossier » d'une réponse d'Ordalie) : /aujourdhui?note=<id>, droits relus par le serveur */
  racine.setTimeout(function () {
    var lien = new URLSearchParams(racine.location.search).get('note');
    if (!/^\d+$/.test(lien || '')) return;
    ouvrirFenetre();
    ouvrirNote(+lien).catch(function (x) { dire(x.message, true); });
  }, 0);

  /* ------------------------------------------------------------------ note : affichage */
  function montrer(n, garderTexte) {
    note = n;
    if (!garderTexte) { refs.titre.value = n.titre || ''; refs.texte.value = n.texte || ''; }
    refs.libelle.textContent = n.dossier ? T('dossier.rattachee', { dossier: n.dossier_libelle || n.dossier }) : T('dossier.aucun');
    refs.retirer.hidden = !n.dossier || !n.mienne;
    refs.rech.disabled = !n.mienne;
    refs.prive.checked = n.partage === 'prive' && !!n.dossier;
    refs.prive.disabled = !n.dossier || !n.mienne;
    refs.aidePartage.textContent = !n.dossier ? T('partage.personnelle') : (n.partage === 'prive' ? T('partage.privee') : T('partage.dossier', { dossier: n.dossier_libelle || n.dossier }));
    var existe = !!n.id;
    [refs.vers, refs.word, refs.md, refs.suppr].forEach(function (b) { b.disabled = !existe; });
    refs.suppr.hidden = existe && !n.mienne;
    refs.commune.disabled = !existe || !n.dossier;
    refs.conflit.hidden = true;
    if (existe) stock(function (s) { s.setItem('n113-derniere:' + cfg.prefix + ':' + cfg.compte, String(n.id)); });
    doc.dispatchEvent(new CustomEvent('ax113:note', { detail: n }));
  }
  function vider() {
    modifie = false;
    dossierEnAttente = { id: '', libelle: '' };
    montrer(Object.assign({}, NOUVELLE));
    refs.reponses.textContent = '';
    refs.versions.hidden = true;
    if (cles) cles.acquitter();
    etatSauvegarde('vide');
    if (S) proposerReprise(note);                       /* 5.6.118 : « Récupérer ma saisie », jamais de reprise d'office */
    else {
      var b = brouillon(0);
      if (b && (b.titre || b.texte)) { refs.titre.value = b.titre || ''; refs.texte.value = b.texte || ''; modifie = true; dire(T('brouillon.repris')); }
    }
    stock(function (s) { s.removeItem('n113-derniere:' + cfg.prefix + ':' + cfg.compte); });
  }
  function ouvrirNote(id) {
    if (!id) { vider(); return Promise.resolve(); }
    return get('note', { id: id }).then(function (n) {
      modifie = false;
      montrer(n);
      if (cles) cles.acquitter();
      etatSauvegarde('vide');
      if (S) proposerReprise(n);                        /* 5.6.118 : copie gardée même si la note a changé depuis (comparaison proposée) */
      else {
        var b = brouillon(n.id);
        if (b && b.revision === n.revision && (b.titre !== n.titre || b.texte !== n.texte)) {
          refs.titre.value = b.titre; refs.texte.value = b.texte; modifie = true; dire(T('brouillon.repris'));
        } else if (b) oublierBrouillon(n.id);
      }
      suivreLectures();
      return n;
    });
  }

  /* ------------------------------------------------------------------ enregistrement */
  function saisie() {
    modifie = true;
    garderBrouillon();
    racine.clearTimeout(minuterie);
    minuterie = racine.setTimeout(sauver, DELAI_ENREG);
  }
  function assurer() {                          /* une note doit exister côté serveur (pièces, commandes) */
    if (note && note.id && !modifie) return Promise.resolve(note);
    return sauver(true).then(function () { if (!note || !note.id) throw new Error(T('erreur.note_vide')); return note; });
  }
  /* 5.6.118 (lot F, F1) : numéro de commande STABLE tant que la demande (route, note, révision attendue, texte) ne change pas : un nouvel
     essai après une réponse perdue est rejoué par le serveur (reçu), jamais pris pour un conflit. « Enregistré à … » seulement au reçu ;
     sans réponse du serveur : « Hors connexion, copie locale conservée » et nouvel essai au retour de la connexion. */
  var attenteConnexion = false;
  function demande(titre, texte) {
    var corps = note.id ? { id: note.id, revision: note.revision, titre: titre, texte: texte }
                        : { titre: titre, texte: texte, dossier: dossierEnAttente.id, partage: refs.prive.checked ? 'prive' : 'dossier' };
    var route = note.id ? 'enregistrer' : 'creer';
    if (cles) corps.cle = cles.pour(JSON.stringify([route, corps]));
    return { route: route, corps: corps };
  }
  function fermeturePage() {                     /* fermeture ou onglet masqué : copie locale, et envoi « keepalive » d'une note existante */
    if (!modifie || !refs.titre) return;
    garderBrouillon();
    if (S && note && note.id && !enCours && !refs.conflit.querySelector('.sv118-comparaison')) {
      var d = demande(refs.titre.value, refs.texte.value);
      S.keepalive(cfg.api + d.route, d.corps, csrf);
    }
  }
  function sauver(explicite) {
    racine.clearTimeout(minuterie);
    if (enCours) { encore = true; return vol; }
    var titre = refs.titre.value, texte = refs.texte.value;
    if (!note.id && !titre.trim() && !texte.trim() && !explicite) return Promise.resolve();
    if (!modifie && note.id && !explicite) return Promise.resolve();
    if (refs.conflit && !refs.conflit.hidden && !explicite) return Promise.resolve();   /* conflit ouvert : la personne choisit d'abord */
    enCours = true;
    etatSauvegarde('encours');
    var d = demande(titre, texte);
    var p = post(d.route, d.corps);
    var idAvant = note.id;
    vol = p.then(function (n) {
      var change = refs.titre.value !== titre || refs.texte.value !== texte;
      if (cles) cles.acquitter();
      if (!idAvant) oublierBrouillon(0);
      montrer(n, true);
      modifie = change;
      if (!change) oublierBrouillon(n.id); else garderBrouillon();
      dire(n.inchange ? '' : T('enregistree', { heure: date(n.modifie).slice(11) }));
      etatSauvegarde(change ? 'modifie' : 'enregistre');
    }, function (x) {
      if (x.statut === 409 && x.donnees && x.donnees.error === 'revision_perimee') {
        if (x.donnees.texte === texte && (x.donnees.titre || '') === titre) {   /* le texte en place est déjà le mien : rien à comparer */
          note.revision = x.donnees.revision; note.titre = titre; note.texte = texte;
          modifie = refs.titre.value !== titre || refs.texte.value !== texte;
          if (!modifie) oublierBrouillon(note.id);
          etatSauvegarde(modifie ? 'modifie' : 'enregistre');
          return;
        }
        garderBrouillon(); etatSauvegarde('conflit'); afficherConflit(x.donnees); return;
      }
      var gardee = true;
      garderBrouillon();
      if (S && S.horsConnexion(x)) {
        etatSauvegarde('hors');
        if (!attenteConnexion) {
          attenteConnexion = true;
          racine.addEventListener('online', function retour() { racine.removeEventListener('online', retour); attenteConnexion = false; if (modifie) sauver(); });
        }
      } else etatSauvegarde('erreur', { detail: x.message, sansCopie: !gardee });
      dire(T('erreur.enregistrement', { detail: x.message }), true);
    }).then(function () {
      enCours = false;
      if (encore) { encore = false; if (modifie) return sauver(); }
    });
    return vol;
  }
  function afficherConflit(d) {
    var c = refs.conflit;
    c.textContent = '';
    c.hidden = false;
    if (S) {                                    /* 5.6.118 (lot F) : comparaison ligne à ligne ; aucun choix sans les deux textes à l'écran */
      var mien = { titre: refs.titre.value, texte: refs.texte.value };
      c.appendChild(S.comparer({ titre: T('conflit.titre'), explication: T('conflit.detail', { nom: d.modifie_par_nom || '', heure: date(d.modifie) }) + ' ' + S.T('comp.explication'),
        mien: texteNote(mien), autre: texteNote(d),
        choix: [
          { libelle: S.T('comp.prendre_autre'), action: function () {
            refs.titre.value = d.titre || ''; refs.texte.value = d.texte || ''; note.revision = d.revision; note.titre = d.titre; note.texte = d.texte;
            modifie = false; oublierBrouillon(note.id); c.hidden = true; c.textContent = ''; if (cles) cles.acquitter();
            etatSauvegarde('vide'); dire(T('conflit.repris'));
          } },
          { libelle: S.T('comp.garder_mien'), principal: true, action: function () {
            note.revision = d.revision; c.hidden = true; c.textContent = ''; modifie = true; sauver(true);
          } }
        ] }));
      dire(T('conflit.titre'), true);
      return;
    }
    c.appendChild(el('h3', '', T('conflit.titre')));
    c.appendChild(el('p', '', T('conflit.detail', { nom: d.modifie_par_nom || '', heure: date(d.modifie) })));
    var pre = el('pre', 'n113-autre', (d.titre ? d.titre + '\n\n' : '') + (d.texte || ''));
    c.appendChild(pre);
    var reprendre = btn(T('conflit.reprendre'), 'ghost'), garder = btn(T('conflit.garder'));
    c.appendChild(reprendre); c.appendChild(garder);
    reprendre.addEventListener('click', function () {
      refs.titre.value = d.titre || ''; refs.texte.value = d.texte || ''; note.revision = d.revision; note.titre = d.titre; note.texte = d.texte;
      modifie = false; oublierBrouillon(note.id); c.hidden = true; dire(T('conflit.repris'));
    });
    garder.addEventListener('click', function () { note.revision = d.revision; c.hidden = true; modifie = true; sauver(true); });
    dire(T('conflit.titre'), true);
  }

  /* ------------------------------------------------------------------ dossier et partage */
  function chercherDossiers() {
    racine.clearTimeout(refs.rech._t);
    refs.rech._t = racine.setTimeout(function () {
      var q = refs.rech.value.trim();
      if (q.length < 2) { refs.res.hidden = true; refs.rech.setAttribute('aria-expanded', 'false'); return; }
      racine.fetch(cfg.dossiers + '?' + new URLSearchParams({ q: q, limite: 30 }).toString(), { credentials: 'same-origin', cache: 'no-store' }).then(lire).then(function (r) {
        var res = refs.res;
        res.textContent = '';
        (r.dossiers || []).forEach(function (dd, i) {
          var li = el('li', 'n113-option', dd.titre + (dd.reference && dd.reference !== dd.titre ? ' — ' + dd.reference : '') + (dd.client ? ' · ' + dd.client : ''));
          li.id = 'n113-opt-' + i; li.setAttribute('role', 'option'); li.setAttribute('aria-selected', 'false');
          li.addEventListener('mousedown', function (ev) { ev.preventDefault(); choisirDossier(dd.id, dd.titre); });
          li._dossier = dd;
          res.appendChild(li);
        });
        if (!res.children.length) { var vide = el('li', 'n113-option-vide', T('dossier.aucun_resultat')); vide.setAttribute('role', 'option'); vide.setAttribute('aria-disabled', 'true'); res.appendChild(vide); }
        res.hidden = false;
        refs.rech.setAttribute('aria-expanded', 'true');
        dire(T('dossier.trouves', { n: r.dossiers ? r.dossiers.length : 0 }));
      }).catch(function (x) { dire(x.message, true); });
    }, 250);
  }
  function toucheDossiers(ev) {
    var opts = Array.prototype.filter.call(refs.res.children, function (li) { return li._dossier; });
    if (refs.res.hidden || !opts.length) return;
    var i = opts.findIndex(function (li) { return li.getAttribute('aria-selected') === 'true'; });
    if (ev.key === 'ArrowDown' || ev.key === 'ArrowUp') {
      ev.preventDefault();
      if (i >= 0) opts[i].setAttribute('aria-selected', 'false');
      i = ev.key === 'ArrowDown' ? (i + 1) % opts.length : (i <= 0 ? opts.length - 1 : i - 1);
      opts[i].setAttribute('aria-selected', 'true');
      refs.rech.setAttribute('aria-activedescendant', opts[i].id);
    } else if (ev.key === 'Enter' && i >= 0) {
      ev.preventDefault();
      choisirDossier(opts[i]._dossier.id, opts[i]._dossier.titre);
    }
  }
  function choisirDossier(id, libelle) {
    refs.res.hidden = true; refs.rech.value = ''; refs.rech.setAttribute('aria-expanded', 'false'); refs.rech.removeAttribute('aria-activedescendant');
    if (!note.id) {
      dossierEnAttente = { id: id, libelle: libelle };
      montrer(Object.assign({}, note, { dossier: id, dossier_libelle: libelle, partage: refs.prive.checked && id ? 'prive' : 'dossier' }), true);
      dire(id ? T('dossier.choisi', { dossier: libelle }) : T('dossier.retire'));
      if (refs.titre.value.trim() || refs.texte.value.trim()) sauver(true);
      return;
    }
    post('enregistrer', { id: note.id, revision: note.revision, titre: refs.titre.value, texte: refs.texte.value, dossier: id }).then(function (n) {
      modifie = false; oublierBrouillon(n.id); montrer(n, true);
      dire(id ? T('dossier.choisi', { dossier: n.dossier_libelle }) : T('dossier.retire'));
    }, function (x) { if (x.statut === 409 && x.donnees) afficherConflit(x.donnees); else dire(x.message, true); });
  }
  function changerPartage(partage) {
    if (!note.id) { note.partage = partage; montrer(note, true); return; }
    post('enregistrer', { id: note.id, revision: note.revision, titre: refs.titre.value, texte: refs.texte.value, partage: partage }).then(function (n) {
      modifie = false; oublierBrouillon(n.id); montrer(n, true); dire(n.partage === 'prive' ? T('partage.privee') : T('partage.dossier', { dossier: n.dossier_libelle }));
    }, function (x) { refs.prive.checked = !refs.prive.checked; if (x.statut === 409 && x.donnees) afficherConflit(x.donnees); else dire(x.message, true); });
  }

  /* ------------------------------------------------------------------ historique, recherche */
  function afficherHistorique() {
    if (modifie) sauver();
    refs.ed.hidden = true; refs.hi.hidden = false; refs.hist.setAttribute('aria-pressed', 'true');
    historique();
    refs.q.focus();
  }
  function afficherEdition() { refs.hi.hidden = true; refs.ed.hidden = false; refs.hist.setAttribute('aria-pressed', 'false'); }
  function historique() {
    get('liste', { q: refs.q.value, page: pageHist }).then(function (r) {
      refs.liste.textContent = '';
      pageHist = r.page;
      refs.total.textContent = r.total ? T('historique.total', { n: r.total, page: r.page, pages: r.pages }) : T('historique.vide');
      r.notes.forEach(function (n) {
        var li = el('li', 'n113-element'), b = el('button', 'n113-ouvrir-note');
        b.type = 'button';
        b.appendChild(el('span', 'n113-element-titre', n.titre || T('sans_titre')));
        b.appendChild(el('span', 'n113-element-meta', [n.dossier_libelle || T('dossier.aucun'), n.partage === 'prive' ? T('badge.privee') : T('badge.partagee'),
          date(n.modifie), n.auteur_nom].concat(n.pieces ? [T('badge.pieces', { n: n.pieces })] : []).join(' · ')));
        if (n.extrait) b.appendChild(el('span', 'n113-element-extrait', n.extrait));
        b.addEventListener('click', function () { ouvrirNote(n.id).then(function () { afficherEdition(); refs.texte.focus(); }, function (x) { dire(x.message, true); }); });
        li.appendChild(b); refs.liste.appendChild(li);
      });
      refs.prec.disabled = r.page <= 1; refs.suiv.disabled = r.page >= r.pages;
    }).catch(function (x) { dire(x.message, true); });
  }

  /* ------------------------------------------------------------------ versions */
  function basculerVersions() {
    var v = refs.versions;
    if (!v.hidden) { v.hidden = true; return; }
    get('versions', { id: note.id }).then(function (r) {
      v.textContent = '';
      v.appendChild(el('h3', '', T('versions')));
      var ol = el('ol', 'n113-versions');
      r.versions.forEach(function (x) {
        var li = el('li');
        li.appendChild(el('span', '', T('version.ligne', { revision: x.revision, nom: x.auteur_nom, heure: date(x.at) })));
        if (x.extrait) li.appendChild(el('span', 'n113-element-extrait', x.extrait));
        if (x.revision !== r.revision) {
          var b = btn(T('version.revenir'), 'ghost');
          b.addEventListener('click', function () {
            post('restaurer', { id: note.id, version: x.revision, revision: note.revision }).then(function (n) {
              modifie = false; oublierBrouillon(n.id); montrer(n); v.hidden = true; dire(T('version.reprise', { revision: x.revision }));
            }, function (e) { if (e.statut === 409 && e.donnees) afficherConflit(e.donnees); else dire(e.message, true); });
          });
          li.appendChild(b);
        } else li.appendChild(el('span', 'n113-courante', T('version.courante')));
        ol.appendChild(li);
      });
      v.appendChild(ol);
      v.hidden = false;
    }).catch(function (x) { dire(x.message, true); });
  }

  /* ------------------------------------------------------------------ ranger, note commune, supprimer */
  function ranger(format) {
    assurer().then(function () { return post('ranger', { id: note.id, format: format }); }).then(function (r) { dire(r.message); }, function (x) { dire(x.message, true); });
  }
  function versCommune() {
    assurer().then(function () { return post('commune', { id: note.id }); }).then(function (r) { dire(r.message); }, function (x) { dire(x.message, true); });
  }
  function supprimer() {
    if (!note.id || !racine.confirm(T('supprimer.confirmer'))) return;
    post('supprimer', { id: note.id, revision: note.revision }).then(function (r) {
      oublierBrouillon(note.id); vider(); dire(r.message);
    }, function (x) { dire(x.message, true); });
  }

  /* ------------------------------------------------------------------ commandes « / » */
  var COMMANDES = (cfg.commandes || []).map(function (c) { return { code: c, libelle: T('cmd.' + c), aide: T('cmd.' + c + '.aide') }; });
  function jeton() {
    var t = refs.texte, fin = t.selectionStart || 0, debut = t.value.lastIndexOf('\n', fin - 1) + 1, ligne = t.value.slice(debut, fin);
    return /^\/[^\n]{0,30}$/.test(ligne) ? { debut: debut, fin: fin, texte: ligne.slice(1) } : null;
  }
  function commandes() {
    var j = jeton(), menu = refs.menu;
    if (!j) { menu.hidden = true; return; }
    var f = plier(j.texte);
    var trouves = COMMANDES.filter(function (c) { return plier(c.libelle).indexOf(f) >= 0 || plier(c.code).indexOf(f) === 0; });
    menu.textContent = '';
    trouves.forEach(function (c, i) {
      var li = el('li', 'n113-option', c.libelle);
      li.id = 'n113-cmd-' + c.code; li.setAttribute('role', 'option'); li.setAttribute('aria-selected', i === 0 ? 'true' : 'false'); li.title = c.aide;
      li._commande = c;
      li.addEventListener('mousedown', function (ev) { ev.preventDefault(); lancerCommande(c, j); });
      menu.appendChild(li);
    });
    menu.hidden = !trouves.length;
    if (trouves.length) dire(T('commandes.proposees', { n: trouves.length }));
  }
  function toucheMenu(ev) {
    var menu = refs.menu;
    if (menu.hidden) return;
    var opts = Array.prototype.slice.call(menu.children), i = opts.findIndex(function (li) { return li.getAttribute('aria-selected') === 'true'; });
    if (ev.key === 'ArrowDown' || ev.key === 'ArrowUp') {
      ev.preventDefault();
      if (i >= 0) opts[i].setAttribute('aria-selected', 'false');
      i = ev.key === 'ArrowDown' ? (i + 1) % opts.length : (i <= 0 ? opts.length - 1 : i - 1);
      opts[i].setAttribute('aria-selected', 'true');
      refs.texte.setAttribute('aria-activedescendant', opts[i].id);
    } else if ((ev.key === 'Enter' || ev.key === 'Tab') && i >= 0) {
      ev.preventDefault();
      lancerCommande(opts[i]._commande, jeton());
    }
  }
  function lancerCommande(c, j) {
    refs.menu.hidden = true; refs.texte.removeAttribute('aria-activedescendant');
    if (j) { var t = refs.texte; t.value = t.value.slice(0, j.debut) + t.value.slice(j.fin); t.selectionStart = t.selectionEnd = j.debut; modifie = true; }
    assurer().then(function () { return post('commande', { id: note.id, commande: c.code }); }).then(function (r) {
      dire(r.message, r.etat === 'refuse');
      suivreLectures();
    }, function (x) { dire(x.message, true); });
  }
  function suivreLectures() {
    racine.clearInterval(sondage);
    if (!note || !note.id) return;
    var tour = 0;
    function relever() {
      if (!fenetre || !fenetre.open || !note.id) { racine.clearInterval(sondage); return; }
      get('lectures', { id: note.id }).then(function (r) {
        var attente = r.lectures.some(function (l) { return l.etat === 'en_file' || l.etat === 'en_cours'; });
        afficherReponses(r.lectures);
        doc.dispatchEvent(new CustomEvent('ax113:lectures', { detail: r }));
        if (!attente || ++tour > 150) { racine.clearInterval(sondage); sondage = null; }
      }).catch(function () { racine.clearInterval(sondage); sondage = null; });
    }
    relever();
    sondage = racine.setInterval(relever, SONDAGE);
  }
  function afficherReponses(liste) {
    var zone = refs.reponses;
    zone.textContent = '';
    liste.filter(function (l) { return l.genre.indexOf('commande:') === 0 && !vues.has(l.id); }).slice(0, 3).forEach(function (l) {
      var code = l.genre.slice('commande:'.length), carte = el('article', 'n113-reponse');
      carte.appendChild(el('h3', '', T('cmd.' + code)));
      if (l.etat === 'pret') {
        carte.appendChild(el('p', 'n113-reponse-texte', l.reponse));
        var ins = btn(T('reponse.inserer'), 'ghost'), ret = btn(T('reponse.retirer'), 'ghost');
        var apresInsertion = function () {
          var v = refs.texte.value;
          return v.replace(/\s*$/, '') + (v.trim() ? '\n\n' : '') + T('cmd.' + code) + '\n' + l.reponse + '\n';
        };
        var inserer = function () { refs.texte.value = apresInsertion(); vues.add(l.id); carte.remove(); saisie(); dire(T('reponse.inseree')); };
        ins.setAttribute('aria-expanded', 'false');
        ins.addEventListener('click', function () {
          if (!S) { inserer(); return; }
          /* 5.6.118 (lot F, F1) : la réponse de l'IA reste une proposition : texte actuel et texte après insertion comparés avant tout
             changement ; seule « Confirmer l'insertion » modifie la note. */
          var ouverte = carte.querySelector('.sv118-comparaison');
          if (ouverte) { ouverte.fermer(); ins.setAttribute('aria-expanded', 'false'); return; }
          var comp = S.comparer({ titre: S.T('ia.titre'), explication: S.T('ia.explication'), mien: refs.texte.value, autre: apresInsertion(),
            nomMien: S.T('ia.avant'), nomAutre: S.T('ia.apres'), signeAutre: S.T('ia.ajout'),
            choix: [{ libelle: S.T('ia.appliquer'), principal: true, action: inserer },
                    { libelle: S.T('ia.ecarter'), action: function (sec) { sec.fermer(); ins.setAttribute('aria-expanded', 'false'); ins.focus(); } }] });
          var ok = comp.querySelector('.sv118-actions button');
          if (ok) ok.setAttribute('data-sv118-appliquer', '');
          carte.appendChild(comp);
          ins.setAttribute('aria-expanded', 'true');
          if (ok) ok.focus();
        });
        ret.addEventListener('click', function () { vues.add(l.id); carte.remove(); });
        carte.appendChild(ins); carte.appendChild(ret);
        doc.dispatchEvent(new CustomEvent('ax113:reponse', { detail: { carte: carte, texte: l.reponse } }));
      } else if (l.etat === 'en_file' || l.etat === 'en_cours') {
        carte.appendChild(el('p', 'n113-attente', T('ia.en_cours')));
      } else {
        carte.appendChild(el('p', 'n113-refus', l.message || T('ia.echec')));
        var ok = btn(T('reponse.retirer'), 'ghost');
        ok.addEventListener('click', function () { vues.add(l.id); carte.remove(); });
        carte.appendChild(ok);
      }
      zone.appendChild(carte);
    });
  }
  api.suivreLectures = suivreLectures;
})();
/* AxiorHub 5.6.113 (lot 8.2) — « Lire par l'IA » : la note est lue en tâche de fond (politique commune de l'IA) ; les faits et préférences
   proposés s'affichent ici ; « Retenir » est la décision de la personne (mémoire de l'assistant, trace gardée), « Écarter » ne revient pas.
   « Écouter » lit à voix haute la note ou une réponse (lecture commune window.axiorhubVoix, sur ce poste). */
(function () {
  'use strict';
  var doc = document, racine = window;
  function monter(api) {
    var T = api.T, el = api.el, btn = api.btn, refs = api.refs;
    var lireBtn = btn(T('lire'), 'ghost n113-lire', T('lire.aide')), ecouter = btn(T('ecouter'), 'ghost n113-ecouter', T('ecouter.aide'));
    refs.word.parentNode.insertBefore(lireBtn, refs.word);
    refs.word.parentNode.insertBefore(ecouter, refs.word);
    var volet = el('section', 'n113-volet n113-memoire'); volet.hidden = true; volet.setAttribute('aria-label', T('memoire.titre'));
    refs.volets.appendChild(volet);
    function voix() { return racine.axiorhubVoix && typeof racine.axiorhubVoix.speak === 'function' ? racine.axiorhubVoix : null; }
    function lireAVoixHaute(texte, bouton) {
      var v = voix();
      if (!v) { api.dire(T('ecouter.indisponible'), true); return; }
      if (v.speaking && v.speaking()) { v.stop(); if (bouton) bouton.setAttribute('aria-pressed', 'false'); return; }
      if (bouton) bouton.setAttribute('aria-pressed', 'true');
      Promise.resolve(v.speak(texte, { note: function (t) { api.dire(t); } })).catch(function () { api.dire(T('ecouter.indisponible'), true); })
        .then(function () { if (bouton) bouton.setAttribute('aria-pressed', 'false'); });
    }
    ecouter.setAttribute('aria-pressed', 'false');
    ecouter.addEventListener('click', function () {
      var texte = (refs.titre.value ? refs.titre.value + '.\n' : '') + refs.texte.value;
      if (texte.trim()) lireAVoixHaute(texte, ecouter);
    });
    lireBtn.addEventListener('click', function () {
      api.assurer().then(function (n) { return api.post('lire', { id: n.id }); }).then(function (r) {
        api.dire(r.message, r.etat === 'refuse');
        api.suivreLectures();
      }, function (x) { api.dire(x.message, true); });
    });
    doc.addEventListener('ax113:note', function (ev) {
      var n = ev.detail || {};
      lireBtn.disabled = !n.id; ecouter.disabled = false;
      volet.hidden = true; volet.textContent = '';
    });
    doc.addEventListener('ax113:reponse', function (ev) {
      var d = ev.detail || {}, b = btn(T('ecouter'), 'ghost', T('ecouter.aide'));
      b.setAttribute('aria-pressed', 'false');
      b.addEventListener('click', function () { lireAVoixHaute(d.texte || '', b); });
      d.carte.appendChild(b);
    });
    doc.addEventListener('ax113:lectures', function (ev) {
      var l = ((ev.detail || {}).lectures || []).filter(function (x) { return x.genre === 'memoire'; })[0];
      if (!l) return;
      volet.textContent = '';
      volet.hidden = false;
      volet.appendChild(el('h3', '', T('memoire.titre')));
      if (l.etat === 'en_file' || l.etat === 'en_cours') { volet.appendChild(el('p', 'n113-attente', T('memoire.lecture'))); return; }
      if (l.etat !== 'pret') { volet.appendChild(el('p', 'n113-refus', l.message || T('ia.echec'))); return; }
      var props = l.propositions || [];
      if (!props.length) { volet.appendChild(el('p', 'n113-aide', T('memoire.aucune'))); return; }
      volet.appendChild(el('p', 'n113-aide', T('memoire.aide')));
      var ul = el('ul', 'n113-propositions');
      props.forEach(function (p) {
        var li = el('li', 'n113-proposition');
        li.appendChild(el('span', 'n113-element-meta', p.nature_libelle + ' · ' + p.portee_libelle));
        li.appendChild(el('span', 'n113-proposition-texte', p.texte));
        if (p.etat === 'proposee') {
          var oui = btn(T('memoire.retenir')), non = btn(T('memoire.ecarter'), 'ghost');
          [['retenir', oui], ['ecarter', non]].forEach(function (c) {
            c[1].addEventListener('click', function () {
              oui.disabled = non.disabled = true;
              api.post('retenir', { id: api.note().id, proposition: p.id, action: c[0] }).then(function (r) {
                api.dire(r.message); api.suivreLectures();
              }, function (x) { oui.disabled = non.disabled = false; api.dire(x.message, true); });
            });
          });
          li.appendChild(oui); li.appendChild(non);
        } else {
          li.appendChild(el('span', 'n113-proposition-etat', T('memoire.etat.' + p.etat)));
        }
        ul.appendChild(li);
      });
      volet.appendChild(ul);
    });
  }
  if (racine.ax113Notes && racine.ax113Notes.refs) monter(racine.ax113Notes);
  else doc.addEventListener('ax113:fenetre', function (ev) { monter(ev.detail); }, { once: true });
})();
/* AxiorHub 5.6.113 (lot 8.3) — notes vocales et pièces de la note.
   - « Note vocale » : micro commun (window.axiorhubMic, sinon le micro du navigateur), MediaRecorder en WebM/Opus (ou Ogg/Opus), durée et
     taille bornées (bornes reçues du serveur) ; l'audio est gardé avec la note jusqu'à sa suppression.
   - « Transcrire » : chemins existants de la dictée (POST <préfixe>/dictation : dictée du poste ou passerelle locale) ; le texte est gardé
     avec l'enregistrement, cherchable, et lu par « Lire par l'IA » (jamais le son).
   - Liste des pièces : écoute, image, téléchargement ; retrait par son auteur ou l'auteur de la note. */
(function () {
  'use strict';
  var doc = document, racine = window;
  function monter(api) {
    var T = api.T, el = api.el, btn = api.btn, refs = api.refs, cfg = api.cfg, L = cfg.limites || {};
    var csrf = (doc.querySelector('meta[name="axiorhub-csrf"]') || {}).content || '';
    var vocal = btn(T('vocal'), 'ghost n113-vocal', T('vocal.aide'));
    vocal.setAttribute('aria-pressed', 'false');
    refs.word.parentNode.insertBefore(vocal, refs.word);
    // 5.6.113 (RGPD) : enregistrement d'une conversation avec d'autres personnes : case proposée (facultative), gardée avec la note vocale
    var informes = el('label', 'n113-informes'), caseInformes = el('input');
    caseInformes.type = 'checkbox'; caseInformes.name = 'n113-informes';
    informes.appendChild(caseInformes); informes.appendChild(el('span', '', ' ' + T('vocal.informes')));
    refs.word.parentNode.insertBefore(informes, refs.word);
    var volet = el('section', 'n113-volet n113-pieces'); volet.setAttribute('aria-label', T('pieces.titre')); volet.hidden = true;
    refs.volets.insertBefore(volet, refs.volets.firstChild);
    api.refs.voletPieces = volet;
    var enreg = null;

    function url(p) { return cfg.api + 'piece?' + new URLSearchParams({ id: api.note().id, piece: p.id }).toString(); }
    function duree(s) { s = Math.round(s || 0); return Math.floor(s / 60) + ':' + ('0' + (s % 60)).slice(-2); }
    function enDataUrl(blob) {
      return new Promise(function (ok, ko) { var r = new FileReader(); r.onload = function () { ok(r.result); }; r.onerror = function () { ko(r.error); }; r.readAsDataURL(blob); });
    }
    api.deposer = function (nom, mime, blob, extra) {
      return api.assurer().then(function (n) {
        return enDataUrl(blob).then(function (donnees) { return api.post('piece', Object.assign({ id: n.id, nom: nom, mime: mime, donnees: donnees }, extra || {})); });
      }).then(function (r) { afficher(r.pieces); return r; });
    };
    function transcrire(p, blob) {
      api.dire(T('vocal.transcription'));
      var corps = blob ? Promise.resolve(blob) : racine.fetch(url(p), { credentials: 'same-origin', cache: 'no-store' }).then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.blob(); });
      return corps.then(function (b) {
        return racine.fetch(cfg.prefix + '/dictation', { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': p.mime, 'X-CSRF-Token': csrf }, body: b });
      }).then(function (r) { return r.json().then(function (d) { if (!r.ok || typeof d.text !== 'string') throw new Error(d.message || T('vocal.sans_transcription')); return d.text; }); })
        .then(function (texte) { return api.post('piece/transcription', { id: api.note().id, piece: p.id, texte: texte }); })
        .then(function (r) { afficher(r.pieces); api.dire(T('vocal.transcrite')); }, function (x) { api.dire(T('vocal.sans_transcription') + ' ' + (x.message || ''), true); });
    }
    function afficher(liste) {
      liste = liste || [];
      volet.textContent = '';
      volet.hidden = !liste.length;
      if (!liste.length) return;
      volet.appendChild(el('h3', '', T('pieces.titre')));
      var ul = el('ul', 'n113-liste-pieces');
      liste.filter(function (p) { return !p.lien; }).forEach(function (p) {
        var li = el('li', 'n113-piece');
        li.setAttribute('data-nature', p.nature);
        var tete = el('p', 'n113-piece-tete');
        tete.appendChild(el('span', 'n113-piece-nom', p.nom));
        tete.appendChild(el('span', 'n113-element-meta', (p.nature === 'audio' ? duree(p.duree) + ' · ' : '') + Math.max(1, Math.round(p.octets / 1024)) + ' Ko'
                                                     + (p.informes_le ? ' · ' + T('vocal.informes_court') : '')));
        li.appendChild(tete);
        doc.dispatchEvent(new CustomEvent('ax113:piece', { detail: { li: li, piece: p, url: url(p), liste: liste } }));
        if (p.nature === 'audio') {
          var a = el('audio', 'n113-audio'); a.controls = true; a.preload = 'none'; a.src = url(p); li.appendChild(a);
          if (p.texte) li.appendChild(el('p', 'n113-transcription', p.texte));
          var tr = btn(p.texte ? T('vocal.retranscrire') : T('vocal.transcrire'), 'ghost');
          tr.addEventListener('click', function () { tr.disabled = true; transcrire(p).then(function () { tr.disabled = false; }); });
          li.appendChild(tr);
        }
        var ret = btn(T('pieces.retirer'), 'ghost');
        ret.addEventListener('click', function () {
          if (!racine.confirm(T('pieces.retirer.confirmer', { nom: p.nom }))) return;
          api.post('piece/supprimer', { id: api.note().id, piece: p.id }).then(function (r) { afficher(r.pieces); api.dire(T('pieces.retiree')); }, function (x) { api.dire(x.message, true); });
        });
        li.appendChild(ret);
        ul.appendChild(li);
      });
      volet.appendChild(ul);
    }
    api.afficherPieces = afficher;

    function micro() {
      var gum = function () { return navigator.mediaDevices.getUserMedia({ audio: true }); };
      if (racine.axiorhubMic && racine.axiorhubMic.stream) return racine.axiorhubMic.stream('dictee', { audio: true }).catch(gum);
      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) return Promise.reject(new Error(T('vocal.indisponible')));
      return gum();
    }
    function arreter() { if (enreg && enreg.recorder.state === 'recording') enreg.recorder.stop(); }
    vocal.addEventListener('click', function () {
      if (enreg) { arreter(); return; }
      if (!racine.MediaRecorder) { api.dire(T('vocal.indisponible'), true); return; }
      var mime = ['audio/webm;codecs=opus', 'audio/ogg;codecs=opus'].filter(function (m) { return racine.MediaRecorder.isTypeSupported(m); })[0];
      if (!mime) { api.dire(T('vocal.indisponible'), true); return; }
      vocal.disabled = true;
      micro().then(function (flux) {
        var rec = new racine.MediaRecorder(flux, { mimeType: mime, audioBitsPerSecond: 32000 }), morceaux = [], octets = 0, debut = Date.now(), trop = false;
        enreg = { recorder: rec, flux: flux };
        rec.ondataavailable = function (ev) { octets += ev.data.size; if (octets > (L.audio_octets || 12000000)) { trop = true; arreter(); } else morceaux.push(ev.data); };
        var minuterie = racine.setInterval(function () {
          var s = (Date.now() - debut) / 1000;
          vocal.textContent = T('vocal.encours', { duree: duree(s) });
          if (s >= (L.audio_secondes || 1800)) arreter();
        }, 500);
        rec.onstop = function () {
          racine.clearInterval(minuterie);
          flux.getTracks().forEach(function (t) { t.stop(); });
          enreg = null;
          vocal.textContent = T('vocal'); vocal.setAttribute('aria-pressed', 'false');
          var s = Math.round((Date.now() - debut) / 1000), base = mime.split(';')[0], blob = new Blob(morceaux, { type: base });
          if (trop) api.dire(T('vocal.limite'), true);
          if (!blob.size) return;
          var nom = T('vocal.nom', { date: new Date().toISOString().slice(0, 16).replace('T', ' ').replace(':', 'h') }) + (base === 'audio/ogg' ? '.ogg' : '.webm');
          api.dire(T('vocal.envoi'));
          api.deposer(nom, base, blob, { duree: s, informes: !!caseInformes.checked }).then(function (r) {
            api.dire(T('vocal.gardee', { duree: duree(s) }));
            var p = (r.pieces || []).filter(function (x) { return x.id === r.piece; })[0];
            if (p && cfg.transcrire_auto) transcrire(p, blob);
          }, function (x) { api.dire(x.message, true); });
        };
        rec.start(1000);
        vocal.disabled = false; vocal.setAttribute('aria-pressed', 'true');
        api.dire(T('vocal.demarre'));
      }, function () { vocal.disabled = false; api.dire(T('vocal.refuse'), true); });
    });
    doc.addEventListener('ax113:note', function (ev) { afficher((ev.detail || {}).pieces); });
    racine.addEventListener('pagehide', arreter);
  }
  if (racine.ax113Notes && racine.ax113Notes.refs) monter(racine.ax113Notes);
  else doc.addEventListener('ax113:fenetre', function (ev) { monter(ev.detail); }, { once: true });
})();
/* AxiorHub 5.6.113 (lot 8.4) — documents et images joints à la note : PNG, JPEG, WebP, PDF, Word (.docx) ; SVG et tout autre type refusés
   avant l'envoi (bornes reçues du serveur, qui revérifie le contenu). Par le bouton « Joindre », un glisser-déposer sur la fenêtre ou une
   image collée dans la note. Le texte est extrait par le serveur du cabinet (outils existants) ; aucune image n'est envoyée à une IA. */
(function () {
  'use strict';
  var doc = document, racine = window;
  var DOCX = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document';
  var PAR_EXTENSION = { png: 'image/png', jpg: 'image/jpeg', jpeg: 'image/jpeg', webp: 'image/webp', pdf: 'application/pdf', docx: DOCX };
  function monter(api) {
    var T = api.T, el = api.el, btn = api.btn, refs = api.refs, types = ((api.cfg.limites || {}).types) || {};
    var joindre = btn(T('joindre'), 'ghost n113-joindre', T('joindre.aide'));
    refs.word.parentNode.insertBefore(joindre, refs.word);
    var champ = el('input', 'n113-fichier');
    champ.type = 'file'; champ.multiple = true; champ.hidden = true; champ.setAttribute('aria-hidden', 'true'); champ.tabIndex = -1;
    champ.accept = Object.keys(PAR_EXTENSION).map(function (x) { return '.' + x; }).join(',');
    refs.ed.appendChild(champ);
    function typeDe(f) {
      var ext = String(f.name || '').split('.').pop().toLowerCase();
      if (f.type && types[f.type] && f.type.indexOf('audio/') !== 0) return f.type;     /* le serveur revérifie le contenu */
      return f.type && f.type !== 'application/octet-stream' && f.type !== DOCX && !PAR_EXTENSION[ext] ? '' : (PAR_EXTENSION[ext] || '');
    }
    function envoyer(fichiers) {
      var liste = Array.prototype.slice.call(fichiers || []);
      return liste.reduce(function (suite, f) {
        return suite.then(function () {
          var mime = typeDe(f);
          if (!mime || !types[mime]) { api.dire(T('joindre.type', { nom: f.name }), true); return; }
          if (f.size > types[mime]) { api.dire(T('joindre.taille', { nom: f.name, mo: Math.round(types[mime] / 1e6) }), true); return; }
          api.dire(T('joindre.envoi', { nom: f.name }));
          return api.deposer(f.name, mime, f).then(function () { api.dire(T('joindre.fait', { nom: f.name })); }, function (x) { api.dire(x.message, true); });
        });
      }, Promise.resolve());
    }
    joindre.addEventListener('click', function () { champ.value = ''; champ.click(); });
    champ.addEventListener('change', function () { envoyer(champ.files); });
    refs.d.addEventListener('dragover', function (ev) { if (ev.dataTransfer && Array.prototype.indexOf.call(ev.dataTransfer.types || [], 'Files') >= 0) { ev.preventDefault(); refs.d.classList.add('n113-depot'); } });
    refs.d.addEventListener('dragleave', function () { refs.d.classList.remove('n113-depot'); });
    refs.d.addEventListener('drop', function (ev) {
      if (!ev.dataTransfer || !ev.dataTransfer.files || !ev.dataTransfer.files.length) return;
      ev.preventDefault(); refs.d.classList.remove('n113-depot'); envoyer(ev.dataTransfer.files);
    });
    refs.texte.addEventListener('paste', function (ev) {
      var items = (ev.clipboardData && ev.clipboardData.files) || [];
      var images = Array.prototype.filter.call(items, function (f) { return /^image\/(png|jpeg|webp)$/.test(f.type); });
      if (!images.length) return;
      ev.preventDefault();
      envoyer(images.map(function (f, i) { return new File([f], T('joindre.collee', { n: i + 1 }) + '.' + f.type.split('/')[1].replace('jpeg', 'jpg'), { type: f.type }); }));
    });
    doc.addEventListener('ax113:piece', function (ev) {
      var d = ev.detail || {}, p = d.piece || {};
      if (p.nature === 'image') {
        var img = el('img', 'n113-vignette'); img.alt = p.nom; img.loading = 'lazy'; img.decoding = 'async'; img.src = d.url;
        d.li.appendChild(img);
      }
      if (p.nature === 'document' || p.nature === 'image') {
        var a = el('a', 'n113-telecharger', T('joindre.ouvrir')); a.href = d.url; a.setAttribute('download', p.nom);
        d.li.appendChild(a);
        var etat = p.extraction === 'fait' ? T('extraction.faite') : p.extraction === 'en_file' ? T('extraction.en_cours') : String(p.extraction || '').indexOf('echec') === 0 ? T('extraction.echec') : '';
        if (etat) d.li.appendChild(el('p', 'n113-element-meta', etat));
      }
    });
  }
  if (racine.ax113Notes && racine.ax113Notes.refs) monter(racine.ax113Notes);
  else doc.addEventListener('ax113:fenetre', function (ev) { monter(ev.detail); }, { once: true });
})();
/* AxiorHub 5.6.113 (lot 8.5) — schéma d'une note : « Schéma » ouvre Excalidraw dans un cadre servi par sa propre route (/notes56113/schema,
   politique de sécurité propre) ; la page Aujourd'hui garde la sienne. La scène et son image PNG reviennent comme pièces de la note
   (message du cadre, même origine seulement) ; « Modifier le schéma » rouvre la scène enregistrée. */
(function () {
  'use strict';
  var doc = document, racine = window;
  function monter(api) {
    var T = api.T, el = api.el, btn = api.btn, refs = api.refs, cfg = api.cfg;
    var schema = btn(T('schema'), 'ghost n113-schema', T('schema.aide'));
    refs.word.parentNode.insertBefore(schema, refs.word);
    var fen = null, cadre = null, retour = null;
    function fermer() { if (fen && fen.open) fen.close(); if (cadre) cadre.src = 'about:blank'; if (retour) retour.focus(); }
    function ouvrir(piece) {
      api.assurer().then(function (n) {
        if (!fen) {
          fen = el('dialog', 'n113-schema-fenetre'); fen.setAttribute('aria-label', T('schema.titre'));
          cadre = el('iframe', 'n113-schema-cadre'); cadre.title = T('schema.titre');
          fen.appendChild(cadre);
          (doc.getElementById('ws-main') || doc.body).appendChild(fen);
          fen.addEventListener('close', function () { if (cadre) cadre.src = 'about:blank'; });
        }
        retour = doc.activeElement;
        cadre.src = cfg.schema + '?' + new URLSearchParams(Object.assign({ note: n.id }, piece ? { piece: piece } : {})).toString();
        fen.showModal();
        cadre.focus();
        api.dire(T('schema.chargement'));
      }, function (x) { api.dire(x.message, true); });
    }
    schema.addEventListener('click', function () { ouvrir(''); });
    racine.addEventListener('message', function (ev) {
      if (ev.origin !== racine.location.origin || !cadre || ev.source !== cadre.contentWindow) return;   /* le cadre d'AxiorHub seulement */
      var d = ev.data || {};
      if (d.type === 'n113-schema:pret') api.dire('');
      else if (d.type === 'n113-schema:enregistre') { if (api.afficherPieces) api.afficherPieces(d.pieces || []); api.dire(T('schema.enregistre')); fermer(); }
      else if (d.type === 'n113-schema:fermer') fermer();
    });
    doc.addEventListener('ax113:piece', function (ev) {
      var d = ev.detail || {}, p = d.piece || {};
      if (p.nature !== 'schema') return;
      var image = (d.liste || []).filter(function (x) { return x.lien === p.id; })[0];
      if (image) {
        var img = el('img', 'n113-vignette'); img.alt = T('schema.image', { nom: p.nom }); img.loading = 'lazy';
        img.src = cfg.api + 'piece?' + new URLSearchParams({ id: api.note().id, piece: image.id }).toString();
        d.li.appendChild(img);
      }
      var mod = btn(T('schema.modifier'), 'ghost');
      mod.addEventListener('click', function () { ouvrir(p.id); });
      d.li.appendChild(mod);
    });
  }
  if (racine.ax113Notes && racine.ax113Notes.refs) monter(racine.ax113Notes);
  else doc.addEventListener('ax113:fenetre', function (ev) { monter(ev.detail); }, { once: true });
})();
