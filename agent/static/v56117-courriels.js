/* AxiorHub 5.6.117 (lot G) — page Courriels : trois boutons toujours visibles dans la barre de la liste.
   G1 : « Résumer », « Répondre par IA » (nouveau nom de « Traiter (IA) », même service) et « Classer automatiquement », grisés tant que
        rien n'est coché (aria-disabled : ils restent atteignables au clavier et disent quoi faire), avec le nombre de courriels cochés.
        Quand la barre manque de place, les libellés raccourcissent, puis les trois commandes passent dans « Plus » (390 px).
   G2 : « Résumer » ouvre le résumé de la 5.6.106 (v56106-lecteur.js, travail lecteur56106_resume) : rien n'est recodé ici.
   G3 : « Répondre par IA » appelle le service de la 5.6.70 (m5670/courriels/traiter) puis un volet de suivi dit, pour chaque courriel,
        si le brouillon est prêt et où le trouver (m56117/courriels/suivi : état seulement, jamais le texte).
   G4 : « Classer automatiquement » : aperçu (courriel → dossier / sous-dossier, raison, confiance ; cas sûrs cochés, incertains « à choisir »),
        puis « Classer (n) » (m56117/courriels/classer/*). Aucune IA : fonctionne IA en pause.
   G5 : bandeau « n courriels classés — Annuler » (gardé pour la séance de l'onglet) ; « Derniers classements » dans « Plus » : lots des
        7 derniers jours, « Annuler » par lot ; ce qui n'a pas été touché est dit à l'écran.
   Aucun HTML venant du serveur n'est injecté : tout est construit avec textContent. */
(function () {
  'use strict';
  if (window.__axiorhub56117g) return;
  window.__axiorhub56117g = true;
  var meta = function (n) { return (document.querySelector('meta[name="' + n + '"]') || {}).content || ''; };
  var prefix = meta('axiorhub-prefix'), csrf = meta('axiorhub-csrf');
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };
  var R = 'm56117/courriels/';
  var MAX_RESUME = 25, MAX_REPONSE = 25, MAX_CLASSER = 50;

  function el(tag, attrs, children) {
    var node = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      if (k === 'text') node.textContent = attrs[k];
      else if (k === 'class') node.className = attrs[k];
      else if (attrs[k] !== null && attrs[k] !== undefined) node.setAttribute(k, attrs[k]);
    });
    (children || []).forEach(function (c) { if (c) node.appendChild(typeof c === 'string' ? document.createTextNode(c) : c); });
    return node;
  }
  function clair(e) { return window.axh56116Courriels ? window.axh56116Courriels.messageClair(e) : String((e && e.message) || e || ''); }
  function toast(message, bad) {
    var box = $('#ax-toast');
    if (!box) { box = el('div', { id: 'ax-toast', role: 'status', 'aria-live': 'polite' }); document.body.appendChild(box); }
    var t = el('div', { 'class': 'ax-toast' + (bad ? ' bad' : ''), text: message });
    box.appendChild(t); setTimeout(function () { t.remove(); }, bad ? 9000 : 6000);
  }
  function api(name, body) {
    var opts = body === undefined ? { credentials: 'same-origin' } : {
      method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }, body: JSON.stringify(body)
    };
    return fetch(prefix + '/api440/' + name, opts).then(function (r) {
      return r.json().catch(function () { return { error: 'reponse_invalide', message: '' }; });
    }).then(function (d) {
      if (d && d.error) { var e = new Error(d.message || d.error); e.code = d.error; throw e; }
      return d;
    });
  }
  function cle() {   // clé d'idempotence : une par geste
    var a = new Uint8Array(12);
    (window.crypto || window.msCrypto).getRandomValues(a);
    return 'g117-' + Array.prototype.map.call(a, function (x) { return ('0' + x.toString(16)).slice(-2); }).join('');
  }
  function busy(b, on) { if (b) { b.disabled = on; b.setAttribute('aria-busy', on ? 'true' : 'false'); } }
  function lire(k) { try { return window.sessionStorage.getItem(k); } catch (e) { return null; } }
  function ecrire(k, v) { try { if (v === null) window.sessionStorage.removeItem(k); else window.sessionStorage.setItem(k, v); } catch (e) { /* stockage refusé */ } }
  function L() { return window.axh5625Liste || null; }
  function etat() { return (L() && L().etat) || {}; }
  function quand(iso) {
    var d = new Date(iso);
    if (isNaN(d)) return '';
    return ('0' + d.getDate()).slice(-2) + '/' + ('0' + (d.getMonth() + 1)).slice(-2) + ' ' + d.getHours() + ' h ' + ('0' + d.getMinutes()).slice(-2);
  }

  // ================================================================== sélection
  function cases() { return $$('#bx5625-rows .c5670-pick input:checked'); }
  function selection() {
    if (window.axh56106liste && window.axh56106liste.selection) return window.axh56106liste.selection();
    var e = etat();
    return cases().map(function (c) { var u = c.getAttribute('data-uid'), m = (e.lignes || {})[u] || {}; return { uid: u, dossier: e.folder || '', objet: m.subject || '' }; });
  }

  // ================================================================== G1 : barre de la liste
  var ACTIONS = [
    { cle: 'resumer', ico: '✨', lib: 'Résumer', court: 'Résumer', titre: 'Résumer les courriels cochés (25 au plus) : synthèse, points à traiter, échéances ; rien n’est envoyé' },
    { cle: 'repondre', ico: '✍', lib: 'Répondre par IA', court: 'Répondre IA', titre: 'Répondre par IA : un brouillon de réponse pour chaque courriel coché (25 au plus), à relire ; rien n’est envoyé' },
    { cle: 'classer', ico: '🗂', lib: 'Classer automatiquement', court: 'Classer auto', titre: 'Classer automatiquement les courriels cochés dans le dossier et le sous-dossier correspondants (aperçu d’abord, annulable)' }
  ];
  var barre = null, boutons = {}, entrees = {}, derniers = null;
  function bouton(a) {
    var b = el('button', { type: 'button', 'class': 'ax-btn ghost g117-btn', 'data-g117': a.cle, title: a.titre, 'aria-disabled': 'true' }, [
      el('span', { 'class': 'g117-ico', 'aria-hidden': 'true', text: a.ico }), el('span', { 'class': 'g117-lib', text: a.lib }),
      el('span', { 'class': 'g117-court', text: a.court }), el('span', { 'class': 'g117-nb' })]);
    b.addEventListener('click', function () { lancer(a.cle, b); });
    return b;
  }
  function entree(a) {
    var b = el('button', { type: 'button', 'class': 'bx56106-item g117-item', role: 'menuitem', 'data-g117-menu': a.cle, title: a.titre, 'aria-disabled': 'true' },
      [el('span', { 'aria-hidden': 'true', text: a.ico + ' ' }), el('span', { text: a.lib }), el('span', { 'class': 'g117-nb' })]);
    b.addEventListener('click', function () { fermerPlus(); lancer(a.cle, boutons[a.cle]); });
    return b;
  }
  function fermerPlus() { var d = $('#bx5625 details.bx56106-plus'); if (d) d.open = false; }
  function compter() {
    var n = cases().length;
    Object.keys(boutons).forEach(function (k) {
      [boutons[k], entrees[k]].forEach(function (b) {
        if (!b) return;
        b.setAttribute('aria-disabled', n ? 'false' : 'true');
        $('.g117-nb', b).textContent = n ? ' (' + n + ')' : '';
      });
    });
    ajuster();
  }
  function monter() {
    var head = $('#bx5625.bx56106 .bx5625-head');
    if (!head) return false;
    if (!barre) {
      barre = el('div', { 'class': 'g117-barre', role: 'group', 'aria-label': 'Courriels cochés : résumer, répondre, classer' });
      ACTIONS.forEach(function (a) { boutons[a.cle] = bouton(a); barre.appendChild(boutons[a.cle]); });
    }
    if (!head.contains(barre)) head.appendChild(barre);   // 5.6.118 : pendant une sélection, il est dans la barre de sélection (v56106-liste.js)
    head.classList.add('g117-tete');
    $('#bx5625').classList.add('g117');
    var menu = $('details.bx56106-plus .bx56106-menu', head);
    if (menu && !$('.g117-item', menu)) {   // en tête de « Plus » : les trois commandes (affichées quand la barre manque de place), puis « Derniers classements… »
      var tete = menu.firstChild;
      ACTIONS.forEach(function (a) { entrees[a.cle] = entree(a); menu.insertBefore(entrees[a.cle], tete); });
      derniers = el('button', { type: 'button', 'class': 'bx56106-item g117-derniers', role: 'menuitem', 'data-g117-menu': 'derniers',
                                title: 'Classements automatiques des 7 derniers jours, chacun annulable' }, [el('span', { 'aria-hidden': 'true', text: '↶ ' }), el('span', { text: 'Derniers classements…' })]);
      derniers.addEventListener('click', function () { fermerPlus(); voletDerniers(); });
      var sel = $('.bx56106-plus-sel', menu);   // 5.6.118 : après « Courriels cochés » (v56106-liste.js)
      menu.insertBefore(derniers, sel && sel.parentNode === menu ? sel.nextSibling : tete);
    }
    // l'ancien « Traiter (IA) » et l'ancien « Résumer avec l'IA » des actions groupées sont remplacés par ces boutons (même service)
    $$('#bx5625 .lx56106-v > button').forEach(function (b) { if (/✨/.test(b.textContent)) b.classList.add('g117-remplace'); });
    compter();
    return true;
  }
  // place : libellés entiers, puis courts, puis commandes dans « Plus » ; la barre de la liste ne passe jamais sur deux lignes pour elles
  var largeurVue = -1, enAjustement = false;
  function tient(head) {
    var ref = $('.q116-tout', head) || $('.bx5628-new', head) || head.firstElementChild;
    if (!ref || !barre || barre.getClientRects().length === 0) return false;
    var a = barre.getBoundingClientRect(), b = ref.getBoundingClientRect();
    return Math.abs(a.top - b.top) < 10 && a.right <= head.getBoundingClientRect().right + 1;
  }
  function tete() { return barre && barre.closest ? barre.closest('.bx5625-head') : null; }
  function ajuster() {   // mode retenu : celui qui tient sur la ligne de « Nouveau » avec la barre la moins haute (libellés entiers à égalité)
    var head = tete();
    if (!head || enAjustement) return;
    enAjustement = true;
    var choix = 'g117-replie', hauteur = Infinity;
    ['', 'g117-court'].forEach(function (mode) {
      head.classList.remove('g117-court', 'g117-replie');
      if (mode) head.classList.add(mode);
      var h = Math.round(head.getBoundingClientRect().height);
      if (tient(head) && h < hauteur - 1) { choix = mode; hauteur = h; }
    });
    head.classList.remove('g117-court', 'g117-replie');
    if (choix) head.classList.add(choix);
    largeurVue = Math.round(head.getBoundingClientRect().width);
    enAjustement = false;
  }
  function surveiller() {
    var head = tete();
    if (!head || !window.ResizeObserver) { window.addEventListener('resize', ajuster); return; }
    new ResizeObserver(function () {
      var w = Math.round(head.getBoundingClientRect().width);
      if (w !== largeurVue) window.requestAnimationFrame(ajuster);
    }).observe(head);
  }

  function lancer(cle, b) {
    var items = selection();
    if (!items.length) { toast('Cochez au moins un courriel dans la liste.', true); return; }
    if (cle === 'resumer') return resumer(items);
    if (cle === 'repondre') return repondre(items, b);
    if (cle === 'classer') return classer(items, b);
  }

  // ================================================================== volet de droite (comme le résumé de la 5.6.106)
  function versLecteur() { var o = $('#bx56106-o-lecteur'); if (o && o.getClientRects().length) o.click(); }
  function volet(titre, classe) {
    var c = window.axh5625Ctx ? window.axh5625Ctx() : null;
    if (!c || !c.panel) { toast('Volet indisponible : rechargez la page.', true); return null; }
    c.panel.textContent = '';
    var fermer = el('button', { type: 'button', 'class': 'ax-btn ghost', 'data-g117': 'fermer', text: 'Fermer' });
    var outils = el('span', { 'class': 'lx56106-actions' }, [fermer]);
    var h = el('h2', { tabindex: '-1', text: titre });
    var sec = el('section', { 'class': 'lx56106-resume g117-volet ' + (classe || ''), 'aria-label': titre }, [el('div', { 'class': 'lx56106-resume-tete' }, [h, outils])]);
    fermer.addEventListener('click', function () { var n = window.axh5625Ctx && window.axh5625Ctx(); if (n && n.clear) n.clear(); else sec.remove(); });
    sec.addEventListener('keydown', function (ev) { if (ev.key === 'Escape' && !(ev.target.closest && ev.target.closest('select'))) { ev.preventDefault(); fermer.click(); } });
    c.panel.appendChild(sec);
    versLecteur();
    h.focus();
    return { sec: sec, outils: outils };
  }
  function statut(zone, texte, erreur) { zone.textContent = texte; zone.classList.toggle('lx56106-erreur', !!erreur); }

  // ================================================================== G2 : Résumer (résumé de la 5.6.106)
  function resumer(items) {
    if (items.length > MAX_RESUME) { toast('25 courriels au plus par résumé.', true); return; }
    if (!window.axh56106lecteur || !window.axh56106lecteur.resumer) { toast('Résumé indisponible : rechargez la page.', true); return; }
    window.axh56106lecteur.resumer();
    versLecteur();
  }

  // ================================================================== G3 : Répondre par IA (service de la 5.6.70) et suivi
  function repondre(items, b) {
    if (items.length > MAX_REPONSE) { toast('25 courriels au plus par lot.', true); return; }
    var e = etat(), noms = {};
    items.forEach(function (x) { noms[String(x.uid)] = x.objet || ((e.lignes || {})[x.uid] || {}).subject || ''; });
    busy(b, true);
    api('m5670/courriels/traiter', { items: items.map(function (x) { return { uid: String(x.uid), dossier: x.dossier || e.folder || '' }; }) }).then(function (r) {
      toast(r.message);
      cases().forEach(function (c) { if (c.checked) { c.checked = false; c.dispatchEvent(new Event('change', { bubbles: true })); } });
      voletSuivi(r.lances || [], noms, r.message);
    }).catch(function (err) { toast(clair(err), true); }).then(function () { busy(b, false); compter(); });
  }
  function voletSuivi(lances, noms, message) {
    var v = volet('Répondre par IA — ' + lances.length + ' brouillon' + (lances.length > 1 ? 's' : '') + ' demandé' + (lances.length > 1 ? 's' : ''), 'g117-suivi');
    if (!v) return;
    var etatZ = el('p', { 'class': 'lx56106-statut', role: 'status', 'aria-live': 'polite', text: message || '' });
    var liste = el('ul', { 'class': 'lx56106-points g117-suivi-liste' });
    var relire = el('a', { 'class': 'ax-btn', href: prefix + '/a-relire', 'data-g117': 'a-relire', text: 'Ouvrir « À relire »' });
    v.sec.appendChild(etatZ);
    v.sec.appendChild(liste);
    v.sec.appendChild(el('p', { 'class': 'lx56106-note', text: 'Chaque brouillon arrive dans « À relire » et dans le dossier Brouillons de la messagerie. Rien n’est envoyé sans votre validation.' }));
    v.sec.appendChild(el('p', {}, [relire]));
    var lignes = {};
    lances.forEach(function (x) {
      var st = el('p', { 'class': 'g117-etat g117-etat-en_cours', text: 'En préparation…' });
      var li = el('li', { 'class': 'lx56106-point', 'data-job': String(x.job) }, [el('p', {}, [el('strong', { text: noms[String(x.uid)] || '(sans objet)' })]),
        el('p', { 'class': 'lx56106-meta', text: x.dossier ? 'Dans son dossier' : 'Sans dossier (à partir du courriel seul)' }), st]);
      lignes[String(x.job)] = st;
      liste.appendChild(li);
    });
    var essais = 0;
    var tour = function () {
      if (!v.sec.isConnected || !lances.length) return;
      api(R + 'suivi?jobs=' + encodeURIComponent(lances.map(function (x) { return x.job; }).join(','))).then(function (r) {
        var finis = 0;
        (r.travaux || []).forEach(function (t) {
          var st = lignes[String(t.job)];
          if (!st) return;
          st.textContent = t.libelle; st.className = 'g117-etat g117-etat-' + t.etat;
          if (t.etat !== 'en_cours') finis += 1;
        });
        if (finis < lances.length && ++essais < 120) setTimeout(tour, essais < 10 ? 2000 : 5000);
        else if (finis >= lances.length) statut(etatZ, 'Suivi terminé : voyez l’état de chaque courriel ci-dessous.');
      }).catch(function (err) { statut(etatZ, clair(err), true); });
    };
    tour();
  }

  // ================================================================== G4 : Classer automatiquement
  var dossiersCabinet = [];
  function classer(items, b) {
    if (items.length > MAX_CLASSER) { toast('50 courriels au plus par classement automatique.', true); return; }
    var e = etat();
    var v = volet('Classer automatiquement — ' + items.length + ' courriel' + (items.length > 1 ? 's' : ''), 'g117-classer');
    if (!v) return;
    var etatZ = el('p', { 'class': 'lx56106-statut', role: 'status', 'aria-live': 'polite', text: 'Recherche du dossier de chaque courriel…' });
    v.sec.appendChild(etatZ);
    busy(b, true);
    api(R + 'classer/apercu', { dossier: e.folder || '', uidvalidity: e.uidvalidity || '', items: items.map(function (x) { return { uid: String(x.uid) }; }) })
      .then(function (r) { rendreApercu(v, etatZ, r); })
      .catch(function (err) { statut(etatZ, clair(err), true); })
      .then(function () { busy(b, false); compter(); });
  }
  function optionsDossiers(select, ligne) {
    select.textContent = '';
    select.appendChild(el('option', { value: '', text: 'Choisir le dossier…' }));
    var vus = {};
    var ajouter = function (x, groupe) { if (vus[x.id]) return; vus[x.id] = 1; groupe.appendChild(el('option', { value: x.id, text: x.label })); };
    if (ligne.candidats && ligne.candidats.length) {
      var g1 = el('optgroup', { label: 'Dossiers possibles' });
      ligne.candidats.forEach(function (x) { ajouter(x, g1); });
      select.appendChild(g1);
    }
    var g2 = el('optgroup', { label: 'Tous les dossiers' });
    dossiersCabinet.forEach(function (x) { ajouter(x, g2); });
    select.appendChild(g2);
    select.value = ligne.matter || '';
  }
  function rendreApercu(v, etatZ, r) {
    dossiersCabinet = r.dossiers || [];
    var lignes = r.lignes || [];
    var sures = lignes.filter(function (x) { return x.coche; }).length;
    statut(etatZ, sures + ' cas sûr' + (sures > 1 ? 's' : '') + ' coché' + (sures > 1 ? 's' : '') + ' ; ' + (r.a_choisir || 0) + ' à confirmer ou à choisir (jamais classés d’office). Vérifiez, puis « Classer ».');
    var liste = el('ul', { 'class': 'g117-lignes' });
    var appliquer = el('button', { type: 'button', 'class': 'ax-btn', 'data-g117': 'appliquer', text: 'Classer' });
    var annulerB = el('button', { type: 'button', 'class': 'ax-btn ghost', text: 'Annuler' });
    var etats = [];
    var maj = function () {
      var n = etats.filter(function (x) { return x.coche.checked && !x.coche.disabled && x.choix.value; }).length;
      appliquer.textContent = 'Classer (' + n + ')';
      appliquer.disabled = !n;
    };
    lignes.forEach(function (x, i) {
      var id = 'g117-l' + i;
      var coche = el('input', { type: 'checkbox', id: id, 'class': 'g117-coche', 'data-uid': x.uid });
      coche.checked = !!x.coche;
      var choix = el('select', { 'class': 'g117-dossier', 'aria-label': 'Dossier pour « ' + (x.objet || 'ce courriel') + ' »' });
      optionsDossiers(choix, x);
      var badge = el('span', { 'class': 'g117-confiance g117-confiance-' + (x.confiance || 'aucune'), text: x.confiance_libelle || 'À choisir' });
      var cible = el('p', { 'class': 'lx56106-meta g117-cible' });
      var theme = null;
      if (r.themes && r.themes.length) {
        theme = el('select', { 'class': 'g117-theme', 'aria-label': 'Sous-dossier thématique' }, [el('option', { value: '', text: 'Sans sous-dossier thématique' })]);
        r.themes.forEach(function (t) { theme.appendChild(el('option', { value: t, text: t })); });
        theme.value = x.theme || '';
      }
      var ecrireCible = function () {
        if (!choix.value) { cible.textContent = 'Dossier à choisir.'; return; }
        var t = theme && theme.value ? ' › ' + theme.value : '';
        if (choix.value === x.matter && x.sous_dossier) cible.textContent = '→ ' + x.sous_dossier + t + (x.a_creer ? ' (créé au besoin)' : '');
        else cible.textContent = '→ sous-dossier de messagerie du dossier' + t + ' (créé au besoin)';
      };
      ecrireCible();
      var inactif = x.etat !== 'a_classer';
      coche.disabled = inactif || !choix.value;
      choix.disabled = inactif;
      if (theme) theme.disabled = inactif;
      choix.addEventListener('change', function () {
        coche.disabled = inactif || !choix.value;
        coche.checked = !!choix.value;            // le choix de l'avocat est son geste : la ligne est cochée, il peut la décocher
        ecrireCible(); maj();
      });
      if (theme) theme.addEventListener('change', ecrireCible);
      coche.addEventListener('change', maj);
      var tete = el('div', { 'class': 'g117-ligne-tete' }, [coche, el('label', { 'for': id }, [el('strong', { text: x.objet || '(sans objet)' })]), badge]);
      var li = el('li', { 'class': 'g117-ligne' + (inactif ? ' g117-inactive' : ''), 'data-uid': x.uid }, [tete,
        el('p', { 'class': 'lx56106-meta', text: x.expediteur ? 'De : ' + x.expediteur : '' }),
        el('div', { 'class': 'g117-choix' }, [choix, theme]), cible,
        el('p', { 'class': 'lx56106-meta g117-raison', text: 'Raison : ' + (x.raison || '—') })]);
      liste.appendChild(li);
      etats.push({ x: x, coche: coche, choix: choix, theme: theme });
    });
    v.sec.appendChild(liste);
    v.sec.appendChild(el('p', { 'class': 'lx56106-note', text: 'Les courriels sont déplacés dans le sous-dossier de messagerie du dossier et rattachés au dossier. Rien n’est supprimé ni envoyé ; vous pourrez annuler pendant 7 jours (« Plus » › « Derniers classements »).' }));
    v.sec.appendChild(el('div', { 'class': 'lx56106-actions g117-pied' }, [appliquer, annulerB]));
    v.sec.appendChild(blocThemes());
    annulerB.addEventListener('click', function () { var n = window.axh5625Ctx && window.axh5625Ctx(); if (n && n.clear) n.clear(); });
    var cleLot = cle();
    appliquer.addEventListener('click', function () {
      var choisis = etats.filter(function (x) { return x.coche.checked && !x.coche.disabled && x.choix.value; });
      if (!choisis.length) return;
      var corps = { dossier: r.dossier || '', uidvalidity: r.uidvalidity || '', cle: cleLot,
                    lignes: choisis.map(function (x) { return { uid: x.x.uid, matter: x.choix.value, theme: x.theme ? x.theme.value : '' }; }) };
      busy(appliquer, true);
      statut(etatZ, 'Classement en cours…');
      api(R + 'classer/appliquer', corps).then(function (res) {
        toast(res.message, !!(res.echecs && res.echecs.length));
        statut(etatZ, res.message, !res.classes);
        if (res.lot && res.classes) bandeau({ id: res.lot, n: res.classes });
        apresChangement();
        if (res.classes) { var n = window.axh5625Ctx && window.axh5625Ctx(); if (n && n.clear) n.clear(); }
        else busy(appliquer, false);
      }).catch(function (err) {
        statut(etatZ, clair(err), true); busy(appliquer, false);
        if (err.code === 'boite_reindexee' && L()) L().recharger();
      });
    });
    maj();
    var premier = $('.g117-coche:not(:disabled), .g117-dossier:not(:disabled)', liste);
    if (premier) premier.focus({ preventScroll: true });
  }
  function apresChangement() {
    cases().forEach(function (c) { if (c.checked) { c.checked = false; c.dispatchEvent(new Event('change', { bubbles: true })); } });
    if (window.axh56106liste && window.axh56106liste.rafraichir) window.axh56106liste.rafraichir(); else if (L()) L().recharger();
    if (L() && L().dossiers) L().dossiers();
    compter();
  }
  // réglage des sous-dossiers thématiques (lecture pour tous ; modification : administrateur)
  function blocThemes() {
    var d = el('details', { 'class': 'g117-themes' }, [el('summary', { text: 'Sous-dossiers thématiques du cabinet' })]);
    var corps = el('div', { 'class': 'g117-themes-corps' });
    d.appendChild(corps);
    d.addEventListener('toggle', function () {
      if (!d.open || corps.childNodes.length) return;
      corps.appendChild(el('p', { 'class': 'lx56106-note', text: 'Lecture du réglage…' }));
      api(R + 'themes').then(function (t) {
        corps.textContent = '';
        corps.appendChild(el('p', { 'class': 'lx56106-note', text: 'Un sous-dossier thématique (par exemple « Correspondances », « Procédure ») est choisi quand l’un de ses mots figure dans l’objet ou le début du courriel ; le premier qui correspond l’emporte.' }));
        var texte = (t.themes || []).map(function (x) { return x.nom + ' : ' + x.mots.join(', '); }).join('\n');
        if (!t.modifiable) {
          corps.appendChild(el('pre', { 'class': 'g117-themes-liste', text: texte || 'Aucun sous-dossier thématique défini.' }));
          corps.appendChild(el('p', { 'class': 'lx56106-note', text: 'Seul un administrateur peut modifier ce réglage.' }));
          return;
        }
        var zone = el('textarea', { 'class': 'g117-themes-zone', rows: '4', 'aria-label': 'Un sous-dossier par ligne : nom, deux-points, mots séparés par des virgules',
                                     placeholder: 'Procédure : audience, conclusions, calendrier\nCorrespondances : courrier, lettre' });
        zone.value = texte;
        var ok = el('button', { type: 'button', 'class': 'ax-btn ghost', 'data-g117': 'themes-enregistrer', text: 'Enregistrer le réglage' });
        var revision = t.revision;
        ok.addEventListener('click', function () {
          var themes = zone.value.split('\n').map(function (l) { return l.trim(); }).filter(Boolean).map(function (l) {
            var i = l.indexOf(':');
            return { nom: i > 0 ? l.slice(0, i).trim() : l, mots: i > 0 ? l.slice(i + 1).split(',').map(function (m) { return m.trim(); }).filter(Boolean) : [] };
          });
          busy(ok, true);
          api(R + 'themes', { themes: themes, revision: revision, cle: cle() }).then(function (res) { revision = res.revision; toast(res.message); })
            .catch(function (err) { toast(clair(err), true); }).then(function () { busy(ok, false); });
        });
        corps.appendChild(zone); corps.appendChild(el('p', {}, [ok]));
      }).catch(function (err) { corps.textContent = ''; corps.appendChild(el('p', { 'class': 'lx56106-statut lx56106-erreur', text: clair(err) })); });
    });
    return d;
  }

  // ================================================================== G5 : bandeau et « Derniers classements »
  var CLE_BANDEAU = 'axh-g117-bandeau';
  function bandeau(lot) {
    var head = $('#bx5625.bx56106 .bx5625-head');
    var ancien = $('#g117-bandeau');
    if (ancien) ancien.remove();
    if (!head || !lot) { ecrire(CLE_BANDEAU, null); return; }
    ecrire(CLE_BANDEAU, JSON.stringify(lot));
    var annuler = el('button', { type: 'button', 'class': 'ax-btn', 'data-g117': 'annuler-bandeau', text: 'Annuler' });
    var fermer = el('button', { type: 'button', 'class': 'ax-btn ghost g117-fermer', title: 'Masquer ce bandeau (le classement reste annulable dans « Plus » › « Derniers classements »)',
                                'aria-label': 'Masquer ce bandeau', text: '×' });
    var texte = el('span', { 'class': 'g117-bandeau-texte', text: lot.n + ' courriel' + (lot.n > 1 ? 's' : '') + ' classé' + (lot.n > 1 ? 's' : '') });
    var b = el('div', { id: 'g117-bandeau', 'class': 'g117-bandeau', role: 'status' }, [texte, el('span', { 'aria-hidden': 'true', text: ' — ' }), annuler, fermer]);
    annuler.addEventListener('click', function () {
      annulerLot(lot.id, annuler).then(function (res) {
        if (!res) return;
        texte.textContent = res.message;
        annuler.remove();
        ecrire(CLE_BANDEAU, null);
      });
    });
    fermer.addEventListener('click', function () { b.remove(); ecrire(CLE_BANDEAU, null); });
    head.appendChild(b);
    ajuster();
  }
  function annulerLot(id, bouton) {
    busy(bouton, true);
    return api(R + 'classements/annuler', { lot: id, cle: cle() }).then(function (res) {
      toast(res.message, !!(res.non_touches && res.non_touches.length));
      apresChangement();
      return res;
    }).catch(function (err) { toast(clair(err), true); busy(bouton, false); return null; });
  }
  var ETATS = { classe: 'classé', annule: 'remis dans son dossier d’origine', non_touche: 'non touché', annulation_echouee: 'annulation refusée par le serveur' };
  function voletDerniers() {
    var v = volet('Derniers classements', 'g117-derniers-volet');
    if (!v) return;
    var etatZ = el('p', { 'class': 'lx56106-statut', role: 'status', 'aria-live': 'polite', text: 'Lecture du journal…' });
    var liste = el('ul', { 'class': 'g117-lots' });
    v.sec.appendChild(etatZ); v.sec.appendChild(liste);
    api(R + 'classements').then(function (r) {
      var lots = r.lots || [];
      statut(etatZ, lots.length ? 'Classements automatiques des ' + r.jours + ' derniers jours (le plus récent d’abord). Au-delà, le journal est gardé mais l’annulation n’est plus proposée.'
        : 'Aucun classement automatique ces ' + r.jours + ' derniers jours.');
      // 5.6.118 (lot B) : courriels d'un classement interrompu, jamais redéplacés d'office
      if (r.a_verifier && r.a_verifier.length) {
        var av = el('section', { 'class': 'g118-verifier', role: 'status', 'aria-label': 'Courriels à vérifier' }, [
          el('strong', { text: 'À vérifier : classement interrompu' }),
          el('p', { text: 'La place de ces courriels n’a pas pu être constatée. Regardez le dossier d’origine et le sous-dossier, puis « J’ai vérifié ».' })]);
        var ulv = el('ul');
        r.a_verifier.forEach(function (x) {
          var bv = el('button', { type: 'button', 'class': 'ax-btn ghost', text: 'J’ai vérifié' });
          var liv = el('li', {}, [el('span', { text: (x.objet || '(sans objet)') + ' — « ' + x.origine + ' » → « ' + (x.cible || '?') + ' » ' }), bv]);
          bv.addEventListener('click', function () {
            bv.disabled = true;
            api(R + 'classements/verifie', { id: x.id, cle: cle() }).then(function (res) { liv.replaceChildren(el('span', { text: res.message })); })
              .catch(function (err) { bv.disabled = false; liv.appendChild(el('span', { 'class': 'lx56106-note', text: ' ' + clair(err) })); });
          });
          ulv.appendChild(liv);
        });
        av.appendChild(ulv);
        v.sec.insertBefore(av, liste);
      }
      lots.forEach(function (lot) {
        var titre = quand(lot.cree_le) + ' — ' + lot.classes + ' courriel' + (lot.classes > 1 ? 's' : '') + ' classé' + (lot.classes > 1 ? 's' : '') +
          (lot.etat === 'annule' ? ' — annulé' : lot.etat === 'annule_en_partie' ? ' — annulé en partie' : '');
        var det = el('details', { 'class': 'g117-lot' }, [el('summary', { text: titre })]);
        var ul = el('ul', { 'class': 'g117-lot-courriels' });
        lot.elements.forEach(function (x) {
          ul.appendChild(el('li', {}, [el('strong', { text: x.reserve ? 'Courriel d’un dossier réservé' : (x.objet || '(sans objet)') }),
            el('span', { 'class': 'lx56106-meta', text: ' — de « ' + x.origine + ' » vers « ' + x.cible + ' »' + (x.dossier ? ' (' + x.dossier + ')' : '') + ' : ' +
              (ETATS[x.etat] || x.etat) + (x.motif ? ' — ' + x.motif : '') })]));
        });
        det.appendChild(ul);
        if (lot.dossiers && lot.dossiers.length) {
          det.appendChild(el('p', { 'class': 'lx56106-meta', text: 'Sous-dossiers créés : ' + lot.dossiers.map(function (d) {
            return d.nom_imap + (d.etat === 'supprime' ? ' (supprimé, resté vide)' : d.etat === 'garde' ? ' (gardé, non vide)' : '');
          }).join(', ') }));
        }
        var li = el('li', { 'class': 'g117-lot-ligne', 'data-lot': lot.id }, [det]);
        if (lot.annulable) {
          var b = el('button', { type: 'button', 'class': 'ax-btn ghost', 'data-g117': 'annuler-lot', text: 'Annuler' });
          b.addEventListener('click', function () {
            annulerLot(lot.id, b).then(function (res) {
              if (!res) return;
              b.remove();
              li.appendChild(el('p', { 'class': 'lx56106-note', text: res.message }));
              var bd = lire(CLE_BANDEAU);
              if (bd && bd.indexOf(lot.id) >= 0) bandeau(null);
            });
          });
          li.appendChild(b);
        }
        liste.appendChild(li);
      });
    }).catch(function (err) { statut(etatZ, clair(err), true); });
  }

  // ================================================================== démarrage
  var demarre = false;
  function boot() {
    if (demarre) return;
    var box = $('#bx5625.bx56106');
    if (!box) return;
    if (!monter()) return;
    if (!$('details.bx56106-plus .g117-item', box)) {          // « Plus » de la liste pas encore construit : réessai court
      var essais = 0, attendre = function () { monter(); if (!$('details.bx56106-plus .g117-item', box) && ++essais < 40) setTimeout(attendre, 100); };
      attendre();
    }
    demarre = true;
    var rows = $('#bx5625-rows');
    if (rows) {
      rows.addEventListener('change', function () { setTimeout(compter, 0); });
      new MutationObserver(function () { setTimeout(compter, 0); }).observe(rows, { childList: true });
    }
    var head = $('.bx5625-head', box);
    if (head) head.addEventListener('change', function () { setTimeout(compter, 0); });   // case « tout cocher »
    box.addEventListener('axh5625:liste', function () { setTimeout(function () { monter(); compter(); }, 0); });
    surveiller();
    try { var b = JSON.parse(lire(CLE_BANDEAU) || 'null'); if (b && b.id) bandeau(b); } catch (e) { /* bandeau illisible : non repris */ }
    setTimeout(compter, 0);
  }
  window.axh56117Courriels = { compter: compter, ajuster: ajuster, derniers: function () { voletDerniers(); }, selection: selection };
  if (document.readyState === 'complete') boot(); else document.addEventListener('DOMContentLoaded', function () { setTimeout(boot, 0); });
  window.addEventListener('load', function () { boot(); setTimeout(boot, 300); });
})();
