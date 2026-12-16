/* AxiorHub 5.6.116 (lot L3) — page Courriels allégée (nouvelle interface : #bx5625.bx56106). L'avocat trouvait la page encombrée.
   E1 : barre du courriel ouvert sur une seule ligne — « Répondre ▾ » (répondre à tous, répondre plus tard, répondre avec l'IA),
        « Transférer », « Classer… » (un seul bouton : petit panneau de recherche de dossier, dossiers clients et dossiers de la messagerie,
        à la place du champ de recherche, de « Rechercher », de « Déplacer… » et de « Sous-dossier client »), « Archiver », « Supprimer »,
        « Plus ▾ » (marquer, routine, imprimer, enregistrer sous, conversation, créer une tâche, ajouter à l'agenda, affichage). La seconde
        barre (outils du lecteur) disparaît : ses commandes sont dans « Plus ». Les boutons d'origine sont DÉPLACÉS tels quels (mêmes gestes,
        mêmes confirmations, mêmes contrôles du serveur) : rien n'est recodé et aucune fonction ne disparaît.
   E2 : liste — en mode simple, seuls « À examiner », « Brouillon prêt », « Envoi programmé » et « Attention » restent sur les lignes (les
        autres états portent .ax-technique) ; lecteur — « Ignoré par l'agent » et « Dossier : à choisir » deviennent « Classer dans un dossier ».
   E3 : barre de la liste — « Nouveau », recherche (Entrée), « Filtrer ▾ » (Dans, trier, filtrer), case « tout cocher » en tête de liste,
        « Traiter (IA) » seulement avec une sélection, « Envois programmés » dans la colonne des dossiers, sous « Envoyés ».
   E5 : colonne des dossiers redimensionnable (souris, clavier ; largeur mémorisée dans ce navigateur), infobulle avec le nom entier.
   E6 : une erreur du serveur s'affiche par son message en clair, jamais par son code interne (repli : « Une erreur est survenue… ») ; le
        code reste lisible avec « Afficher les détails techniques » (.ax-technique).
   Point d'accroche du lot L2 : le bouton d'origine « Répondre avec l'IA » (v5628.js, classe .ai) reste le même élément, repéré par
   data-q116="repondre-ia" dans le menu « Répondre ▾ » ; window.axh56116Courriels.repondreIA() le déclenche.
   Aucun HTML venant du serveur n'est injecté : tout est construit avec textContent. */
(function () {
  'use strict';
  if (window.__axiorhub56116c) return;
  window.__axiorhub56116c = true;
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };

  function el(tag, attrs, children) {
    var node = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      if (k === 'text') node.textContent = attrs[k];
      else if (k === 'class') node.className = attrs[k];
      else if (attrs[k] !== null && attrs[k] !== undefined) node.setAttribute(k, attrs[k]);
    });
    (children || []).forEach(function (c) { if (c) node.appendChild(c); });
    return node;
  }
  function tr(t) { return window.ax5634Translate ? window.ax5634Translate(t) : t; }   // libellé traduit (v5634t.js) ; français : inchangé
  function egal(texte, fr) { texte = String(texte || '').trim(); return texte === fr || texte === tr(fr); }
  function plier(s) { return String(s || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase(); }
  function toast(message, bad) {
    var box = $('#ax-toast');
    if (!box) { box = el('div', { id: 'ax-toast', role: 'status', 'aria-live': 'polite' }); document.body.appendChild(box); }
    var t = el('div', { 'class': 'ax-toast' + (bad ? ' bad' : ''), text: message });
    box.appendChild(t); setTimeout(function () { t.remove(); }, bad ? 9000 : 6000);
  }
  function L() { return window.axh5625Liste || null; }
  function courant() { var l = L(); return l && l.courant ? l.courant() : null; }
  function lire(cle) { try { return window.localStorage.getItem(cle); } catch (e) { return null; } }
  function ecrire(cle, valeur) {
    try { if (valeur === null) window.localStorage.removeItem(cle); else window.localStorage.setItem(cle, valeur); } catch (e) { /* stockage refusé : non retenu */ }
  }

  // ================================================================== E6 : erreurs en clair
  var REPLI = 'Une erreur est survenue. Réessayez ; si elle persiste, voyez Paramètres › Diagnostic.';
  var CODE = /^[a-z][a-z0-9]*(?:_[a-z0-9]+)*$/;                       // code interne : minuscules sans accent ni espace
  var CODE_COMPOSE = /^[a-z][a-z0-9]*(?:_[a-z0-9]+)+$/;               // code à tiret bas : jamais une phrase
  var TECHNIQUE = /^(?:Failed to fetch|NetworkError\b.*|Load failed|Network request failed|The (?:user aborted a request|operation was aborted)|(?:TypeError|SyntaxError|Error): .*|Unexpected (?:token|end of JSON)\b.*|JSON\.parse\b.*|.* is not valid JSON|HTTP \d{3}\b.*|Internal Server Error|Bad Gateway|Service Unavailable|Gateway Timeout|Not Found|Forbidden)$/;
  function brut(t, erreur) {
    t = String(t || '').trim().replace(/[\s.]+$/, '');
    return !!t && ((erreur ? CODE : CODE_COMPOSE).test(t) || TECHNIQUE.test(t));
  }
  // texte affiché → {texte, code} si un code ou un message technique doit être remplacé ; null sinon (message déjà clair)
  function clair(texte, erreur) {
    var s = String(texte || '').trim();
    if (!s) return null;
    if (brut(s, erreur)) return { texte: REPLI, code: s };
    // hors d'un bloc d'erreur, seul un libellé d'échec annonce un code (« Objet : rapport_final » reste tel quel)
    var ECHEC = /indisponible|impossible|non enregistr|échec|erreur|refus/i;
    var m = s.match(/^([\s\S]*?\S)\s*:\s*([^:]+?)\s*$/);                // « Libellé : code » (« Dossiers indisponibles : reponse_invalide »)
    var echec = erreur || (m && ECHEC.test(m[1]));
    if (m && echec && brut(m[2], true) && !brut(m[1], true) && m[1].indexOf(REPLI) < 0) return { texte: m[1].replace(/[\s.]+$/, '') + '. ' + REPLI, code: m[2].replace(/[\s.]+$/, '') };
    var p = s.match(/^([\s\S]*?\S)\s*\(([a-z][a-z0-9]*(?:_[a-z0-9]+)+)\)\s*\.?$/);   // « Libellé (code_interne) »
    if (p && (erreur || ECHEC.test(p[1]))) return { texte: p[1].replace(/[\s.:]+$/, '') + '. ' + REPLI, code: p[2] };
    return null;
  }
  // message d'une erreur attrapée (pour les autres scripts) : le message du serveur s'il est clair, sinon le repli
  function messageClair(e) {
    var t = typeof e === 'string' ? e : String((e && (e.message || e.error)) || '');
    if (!t.trim()) return REPLI;
    var c = clair(t, true);
    return c ? c.texte : t;
  }
  var SCRUTES = '.ax-toast, .ax-alert, [role=alert], [role=status], .lx56106-erreur, .lx56106-statut, .lx56106-alerte, .lx56106-note, .ax-muted, .o106-statut, .fr106-indisponible, .q116-classer-etat';
  var ERREURS = '.ax-toast.bad, .ax-alert, [role=alert], .lx56106-erreur, .lx56106-alerte';
  function corriger(n) {
    if (!n || n.nodeType !== 1 || n.childElementCount || !n.matches || !n.matches(SCRUTES)) return;   // texte seul (jamais un bloc avec boutons)
    var c = clair(n.textContent, n.matches(ERREURS));
    if (!c) return;
    n.textContent = c.texte;
    n.appendChild(el('span', { 'class': 'ax-technique q116-code', text: ' (' + c.code + ')' }));   // détail technique, visible sur réglage
  }
  function balayer(n) {
    if (!n || n.nodeType !== 1) return;
    corriger(n);
    $$(SCRUTES, n).forEach(corriger);
  }
  function surveillerErreurs(boite) {
    var obs = new MutationObserver(function (lots) {
      lots.forEach(function (r) {
        if (r.type === 'characterData') { corriger(r.target.parentElement); return; }
        Array.prototype.forEach.call(r.addedNodes, function (n) { if (n.nodeType === 1) balayer(n); else if (n.nodeType === 3) corriger(n.parentElement); });
      });
    });
    var options = { childList: true, subtree: true, characterData: true };
    obs.observe(boite, options);
    balayer(boite);
    var toasts = function () {
      var t = $('#ax-toast');
      if (t && !t.hasAttribute('data-q116')) { t.setAttribute('data-q116', '1'); obs.observe(t, options); balayer(t); }
    };
    toasts();
    new MutationObserver(toasts).observe(document.body, { childList: true });
  }

  // ================================================================== menus déroulants (clavier : flèches, Début, Fin, Échap, Tab)
  var menus = [];
  function fermerMenus(sauf) { menus.forEach(function (m) { if (m !== sauf) m.fermer(false); }); }
  function visibles(panneau) {
    return $$('button, summary, a[href]', panneau).filter(function (b) {
      return !b.disabled && b.offsetParent !== null && b.getAttribute('aria-disabled') !== 'true';
    });
  }
  function menuDeroulant(o) {
    var racine = el('span', { 'class': 'q116-menu-racine' });
    var bouton = el('button', { type: 'button', 'class': 'bx5628-btn q116-menu-btn ' + (o.classeBouton || ''), 'aria-haspopup': 'menu', 'aria-expanded': 'false',
                                title: o.titre, 'aria-label': o.aria || o.titre, 'data-q116': o.cle },
      [el('span', { 'class': 'q116-lib', text: o.libelle })]);
    var panneau = el('div', { 'class': 'q116-menu ' + (o.classe || ''), role: 'menu', 'aria-label': o.aria || o.titre, hidden: 'hidden' });
    var m = {
      racine: racine, bouton: bouton, panneau: panneau,
      ouvert: function () { return !panneau.hidden; },
      ouvrir: function (premier) {
        fermerMenus(m); fermerClasser(false);
        panneau.hidden = false; bouton.setAttribute('aria-expanded', 'true');
        if (o.avant) o.avant();
        if (premier) { var v = visibles(panneau); if (v.length) v[0].focus(); }
      },
      fermer: function (focus) {
        if (panneau.hidden) return;
        panneau.hidden = true; bouton.setAttribute('aria-expanded', 'false');
        $$('details[open]', panneau).forEach(function (d) { d.open = false; });
        $$('.bx56106-marquer-menu:not([hidden])', panneau).forEach(function (x) {   // sous-menu « Marquer » refermé avec le menu
          x.hidden = true;
          var b = x.parentNode && $('.bx56106-marquer-btn', x.parentNode); if (b) b.setAttribute('aria-expanded', 'false');
        });
        if (focus) bouton.focus();
      }
    };
    bouton.addEventListener('click', function () { if (m.ouvert()) m.fermer(true); else m.ouvrir(true); });
    bouton.addEventListener('keydown', function (ev) {
      if (ev.key === 'ArrowDown' || ev.key === 'ArrowUp') { ev.preventDefault(); m.ouvrir(true); }
      else if (ev.key === 'Escape' && m.ouvert()) { ev.preventDefault(); m.fermer(true); }
    });
    // Échap : d'abord le sous-menu ouvert (« Enregistrer sous », « Marquer »), puis le menu
    panneau.addEventListener('keydown', function (ev) {
      if (ev.key !== 'Escape') return;
      if (ev.target.closest && ev.target.closest('.bx56106-marquer-menu:not([hidden])')) return;   // le menu « Marquer » se ferme lui-même
      var d = ev.target.closest && ev.target.closest('details[open]');
      if (d && panneau.contains(d)) { ev.preventDefault(); ev.stopPropagation(); d.open = false; var s = $('summary', d); if (s) s.focus(); }
    }, true);
    panneau.addEventListener('keydown', function (ev) {
      if (ev.defaultPrevented) return;                     // sous-menu « Marquer » : ses propres flèches
      var v = visibles(panneau), i = v.indexOf(document.activeElement);
      if (ev.key === 'ArrowDown') { ev.preventDefault(); if (v.length) v[(i + 1) % v.length].focus(); }
      else if (ev.key === 'ArrowUp') { ev.preventDefault(); if (v.length) v[(i - 1 + v.length) % v.length].focus(); }
      else if (ev.key === 'Home') { ev.preventDefault(); if (v.length) v[0].focus(); }
      else if (ev.key === 'End') { ev.preventDefault(); if (v.length) v[v.length - 1].focus(); }
      else if (ev.key === 'Escape') { ev.preventDefault(); ev.stopPropagation(); m.fermer(true); }
      else if (ev.key === 'Tab') m.fermer(false);
    });
    // une commande choisie referme le menu (pas l'ouverture d'un sous-menu)
    panneau.addEventListener('click', function (ev) {
      var b = ev.target.closest && ev.target.closest('button, a[href]');
      if (!b || !panneau.contains(b) || b.hasAttribute('aria-haspopup') || b.closest('.lx56106-bascule')) return;
      setTimeout(function () { m.fermer(false); }, 0);
    });
    racine.appendChild(bouton); racine.appendChild(panneau);
    menus.push(m);
    return m;
  }
  document.addEventListener('click', function (ev) {
    menus = menus.filter(function (m) { return m.racine.isConnected; });
    menus.forEach(function (m) { if (!m.racine.contains(ev.target)) m.fermer(false); });
    var c = classerOuvert();
    if (c && !c.panneau.contains(ev.target) && !(ev.target.closest && ev.target.closest('[data-q116="classer"], .q116-classer-tete'))) fermerClasser(false);
  });

  // ================================================================== E1 : barre du courriel ouvert
  // Repères des boutons d'origine (v5628.js, lot L, lot O) : infobulle française OU traduite (v5634t.js), jamais un sélecteur de texte.
  var T = {
    modifier: 'Modifier ce brouillon (le prochain enregistrement le remplace)', repondre: 'Répondre', tous: 'Répondre à tous',
    plusTard: 'Répondre plus tard (envoi programmé après votre validation)', transferer: 'Transférer',
    relancer: 'Relancer si pas de réponse le… (brouillon de relance à relire, jamais envoyé seul)',
    ia: 'Générer une réponse avec l’IA dans les projets à relire (brouillon préparé par l’agent, même pour un courriel ignoré)', archiver: 'Archiver', supprimer: 'Supprimer (corbeille)',
    sousDossier: 'Classer dans un sous-dossier du dossier client (créé au besoin sous « Dossiers clients »)'
  };
  // rang dans les menus : l'ordre du cahier des charges
  var RANGS = { 'repondre-tous': 1, 'plus-tard': 2, 'repondre-ia': 3, rediger: 4, marquer: 1, routine: 2, imprimer: 3, enregistrer: 4, conversation: 5, tache: 6,
                agenda: 7, relancer: 8, affichage: 90 };
  function zone(classe) { return el('span', { 'class': 'q116-zone ' + classe }); }
  function etiqueter(b) {   // « 🗄 Archiver » → icône + libellé (le libellé se replie quand la barre est étroite ; nom accessible gardé)
    if (!b || b.hasAttribute('data-q116-lib') || b.childElementCount) return;
    b.setAttribute('data-q116-lib', '1');
    var t = b.textContent, i = t.indexOf(' ');
    if (i <= 0 || i > 3) return;
    b.textContent = '';
    b.appendChild(el('span', { 'class': 'q116-ico', 'aria-hidden': 'true', text: t.slice(0, i) }));
    b.appendChild(el('span', { 'class': 'q116-lib', text: t.slice(i + 1) }));
    if (!b.getAttribute('aria-label')) b.setAttribute('aria-label', t.slice(i + 1));
  }
  function dansMenu(menu, n, cle) {
    n.setAttribute('data-q116', cle);
    n.setAttribute('data-q116-rang', String(RANGS[cle] || 50));
    if (n.tagName === 'BUTTON' && !n.hasAttribute('aria-haspopup')) n.setAttribute('role', 'menuitem');
    menu.appendChild(n);
  }
  function trier(menu) {
    var enfants = Array.prototype.slice.call(menu.children);
    var tries = enfants.slice().sort(function (a, b) { return Number(a.getAttribute('data-q116-rang') || 50) - Number(b.getAttribute('data-q116-rang') || 50); });
    if (tries.some(function (n, i) { return n !== enfants[i]; })) tries.forEach(function (n) { menu.appendChild(n); });
  }
  function structure(bar) {
    bar.classList.add('q116-barre');
    var s = { bar: bar };
    s.slotModifier = zone('q116-slot');
    s.split = zone('q116-split');
    s.slotRep = el('span', { 'class': 'q116-slot-rep' });
    s.rep = menuDeroulant({ cle: 'repondre-menu', libelle: '▾', classeBouton: 'q116-fleche', classe: 'q116-menu-repondre',
                            titre: 'Autres réponses : répondre à tous, répondre plus tard, répondre avec l’IA', aria: 'Autres réponses' });
    s.split.appendChild(s.slotRep); s.split.appendChild(s.rep.racine);
    s.slotTransf = zone('q116-slot');
    s.slotClasser = zone('q116-slot q116-slot-classer');
    s.classer = el('button', { type: 'button', 'class': 'bx5628-btn q116-classer-btn', 'data-q116': 'classer', 'aria-haspopup': 'dialog', 'aria-expanded': 'false',
                               title: 'Classer ce courriel : dossier client ou dossier de la messagerie', 'aria-label': 'Classer ce courriel dans un dossier' },
      [el('span', { 'class': 'q116-ico', 'aria-hidden': 'true', text: '📁' }), el('span', { 'class': 'q116-lib', text: 'Classer…' })]);
    s.classer.addEventListener('click', function () { if (classerOuvert()) fermerClasser(true); else ouvrirClasser(s.classer); });
    s.slotClasser.appendChild(s.classer);
    s.slotArch = zone('q116-slot');
    s.slotSuppr = zone('q116-slot');
    s.plus = menuDeroulant({ cle: 'plus', libelle: 'Plus ▾', classeBouton: 'q116-plus-btn', classe: 'q116-menu-plus',
                             titre: 'Plus d’actions : marquer, routine, imprimer, enregistrer sous, conversation, tâche, agenda', aria: 'Plus d’actions' });
    s.slotPlus = zone('q116-slot q116-slot-plus');
    s.slotPlus.appendChild(s.plus.racine);
    s.reserve = el('span', { 'class': 'q116-zone q116-reserve', hidden: 'hidden' });   // « Déplacer… », sa recherche, « Sous-dossier client » : remplacés par « Classer… »
    [s.slotModifier, s.split, s.slotTransf, s.slotClasser, s.slotArch, s.slotSuppr, s.slotPlus, s.reserve].forEach(function (n) { bar.appendChild(n); });
    return s;
  }
  function ranger(s, n) {
    var t = n.getAttribute('title') || '', est = function (fr) { return t === fr || t === tr(fr); };
    if (n.classList.contains('bx5628-sep') || n.classList.contains('bx5628-move') || n.classList.contains('c5670-searchbar') || est(T.sousDossier)) {
      s.reserve.appendChild(n); return;
    }
    if (est(T.modifier)) { s.slotModifier.appendChild(n); n.setAttribute('data-q116', 'modifier'); return; }
    if (est(T.repondre)) { s.slotRep.appendChild(n); n.setAttribute('data-q116', 'repondre'); return; }
    if (n.hasAttribute('data-pec121-bouton')) { etiqueter(n); s.slotModifier.appendChild(n); n.setAttribute('data-q116', 'prendre'); return; }   // 5.6.121 (lot PC) : « Prendre en charge », en tête de la barre (le libellé se replie quand elle est étroite)
    if (n.hasAttribute('data-rd121-ouvrir')) { dansMenu(s.rep.panneau, n, 'rediger'); return; }   // 5.6.121 (lot RD) : dans « Répondre ▾ », après « Répondre avec l'IA » (la barre tient sur une ligne à 1366 px)
    if (est(T.tous)) { dansMenu(s.rep.panneau, n, 'repondre-tous'); return; }
    if (est(T.plusTard)) { dansMenu(s.rep.panneau, n, 'plus-tard'); return; }
    if (n.classList.contains('ai') || est(T.ia)) { dansMenu(s.rep.panneau, n, 'repondre-ia'); n.id = 'q116-repondre-ia'; return; }
    if (est(T.transferer)) { etiqueter(n); s.slotTransf.appendChild(n); n.setAttribute('data-q116', 'transferer'); return; }
    if (est(T.archiver)) { etiqueter(n); s.slotArch.appendChild(n); n.setAttribute('data-q116', 'archiver'); return; }
    if (est(T.supprimer)) { etiqueter(n); s.slotSuppr.appendChild(n); n.setAttribute('data-q116', 'supprimer'); return; }
    if (n.classList.contains('bx56106-marquer')) { dansMenu(s.plus.panneau, n, 'marquer'); return; }
    if (n.classList.contains('o106-btn')) { dansMenu(s.plus.panneau, n, 'routine'); return; }
    if (est(T.relancer)) { dansMenu(s.plus.panneau, n, 'relancer'); return; }
    dansMenu(s.plus.panneau, n, n.getAttribute('data-q116') || 'autre');   // toute autre commande reste accessible dans « Plus »
  }
  function rangerLecteur(s, lx) {   // seconde barre (v56106-lecteur.js) : Affichage, Imprimer, Enregistrer sous, Conversation, Tâche, Agenda
    var simples = 0;
    Array.prototype.slice.call(lx.children).forEach(function (n) {
      if (n.classList.contains('lx56106-bascule')) {
        var g = el('div', { 'class': 'q116-affichage', role: 'group', 'aria-label': 'Affichage du courriel' }, [el('span', { 'class': 'q116-affichage-lib', text: 'Affichage' })]);
        g.appendChild(n);
        dansMenu(s.plus.panneau, g, 'affichage');
      } else if (n.classList.contains('lx56106-imprimer')) dansMenu(s.plus.panneau, n, 'imprimer');
      else if (n.tagName === 'DETAILS') dansMenu(s.plus.panneau, n, 'enregistrer');
      else if (n.hasAttribute('aria-expanded')) dansMenu(s.plus.panneau, n, 'conversation');
      else if (n.tagName === 'BUTTON') { dansMenu(s.plus.panneau, n, simples === 0 ? 'tache' : (simples === 1 ? 'agenda' : 'autre')); simples += 1; }
      else dansMenu(s.plus.panneau, n, 'autre');
    });
    lx.classList.add('q116-vide');
  }
  function barreCourriel(panel) {
    var bar = $('.bx5628-bar', panel);
    if (!bar) return;
    var s = bar.q116 || (bar.q116 = structure(bar));
    Array.prototype.slice.call(bar.children).forEach(function (n) { if (!n.classList.contains('q116-zone') && !n.classList.contains('q116-classer')) ranger(s, n); });
    var lx = $('.lx56106-barre', panel);
    if (lx && lx.children.length) rangerLecteur(s, lx);
    trier(s.rep.panneau); trier(s.plus.panneau);
    s.split.classList.toggle('q116-seul', !s.rep.panneau.children.length);
    bar.classList.toggle('q116-brouillon', !!s.slotModifier.children.length);   // brouillon : « Modifier » en plus, libellés plus tôt en icônes
  }

  // ================================================================== E1 : « Classer… » (un panneau, une recherche, tous les dossiers)
  var affaires = null, classerEtat = null;
  function chargerAffaires() {
    if (affaires) return Promise.resolve(affaires);
    var meta = function (n) { return (document.querySelector('meta[name="' + n + '"]') || {}).content || ''; };
    return fetch(meta('axiorhub-prefix') + '/api440/m567/matters', { credentials: 'same-origin' }).then(function (r) { return r.json(); })
      .then(function (d) { affaires = (d && d.matters) || []; return affaires; }).catch(function () { return []; });
  }
  function classerOuvert() { return classerEtat && classerEtat.panneau.isConnected && !classerEtat.panneau.hidden ? classerEtat : null; }
  function cheminLisible(nom) {
    var d = (L() && L().etat && L().etat.dossiers56106) || {}, sep = d.separateur || '', pref = d.prefixe || '';
    var court = pref && nom.indexOf(pref) === 0 ? nom.slice(pref.length) : nom;
    return sep ? court.split(sep).join(' › ') : court;
  }
  function construireClasser(bar) {
    var champ = el('input', { type: 'search', 'class': 'q116-classer-champ', placeholder: 'Rechercher un dossier…', autocomplete: 'off',
                              'aria-label': 'Rechercher un dossier client ou un dossier de la messagerie' });
    var liste = el('div', { 'class': 'q116-classer-liste' });
    var choix = el('div', { 'class': 'q116-choix', hidden: 'hidden' });
    var etat = el('p', { 'class': 'q116-classer-etat', role: 'status', 'aria-live': 'polite' });
    var autres = el('button', { type: 'button', 'class': 'ax-btn ghost q116-autres', text: 'Autres options : rattacher, conserver les pièces, règle automatique…' });
    var panneau = el('div', { 'class': 'q116-zone q116-classer', role: 'dialog', 'aria-label': 'Classer ce courriel', hidden: 'hidden' }, [
      el('p', { 'class': 'q116-classer-titre', text: 'Classer ce courriel' }), champ, liste, choix, autres, etat]);
    var c = { panneau: panneau, champ: champ, liste: liste, choix: choix, etat: etat, bar: bar, declencheur: null };
    champ.addEventListener('input', function () { remplir(c); });
    champ.addEventListener('keydown', function (ev) {
      var cibles = $$('.q116-cible', liste);
      if (ev.key === 'ArrowDown') { ev.preventDefault(); if (cibles.length) cibles[0].focus(); }
      else if (ev.key === 'Enter') { ev.preventDefault(); if (cibles.length) cibles[0].click(); }
    });
    panneau.addEventListener('keydown', function (ev) {
      if (ev.key === 'Escape') { ev.preventDefault(); ev.stopPropagation(); fermerClasser(true); return; }
      if (!ev.target.classList || !ev.target.classList.contains('q116-cible')) return;
      var cibles = $$('.q116-cible', liste), i = cibles.indexOf(ev.target);
      if (ev.key === 'ArrowDown') { ev.preventDefault(); if (i < cibles.length - 1) cibles[i + 1].focus(); }
      else if (ev.key === 'ArrowUp') { ev.preventDefault(); if (i > 0) cibles[i - 1].focus(); else champ.focus(); }
      else if (ev.key === 'Home') { ev.preventDefault(); cibles[0].focus(); }
      else if (ev.key === 'End') { ev.preventDefault(); cibles[cibles.length - 1].focus(); }
    });
    autres.addEventListener('click', function () {
      var b = $('#bx5625-panel .bx5625-classer-btn');
      fermerClasser(false);
      if (!b) { toast('Classement dans le dossier client indisponible ici.', true); return; }
      if (b.getAttribute('aria-expanded') !== 'true') b.click();
      var z = $('#bx5625-panel .bx5625-classer');
      if (z) { z.scrollIntoView({ block: 'nearest' }); var f = $('select, input, button', z); if (f) f.focus({ preventScroll: true }); }
    });
    bar.appendChild(panneau);
    return c;
  }
  function ligneCible(texte, titre, data, surClic) {
    var b = el('button', { type: 'button', 'class': 'q116-cible', title: titre || texte }, [el('span', { text: texte })]);
    Object.keys(data).forEach(function (k) { b.setAttribute(k, data[k]); });
    b.addEventListener('click', function () { surClic(b); });
    return el('li', {}, [b]);
  }
  function remplir(c) {
    var q = plier(c.champ.value.trim()), m = courant();
    var etat = (L() && L().etat) || {}, ici = etat.folder || ((etat.dossiers56106 || {}).inbox) || '';
    c.liste.textContent = '';
    var clients = (affaires || []).filter(function (x) { return !q || plier(x.label + ' ' + x.id).indexOf(q) >= 0; });
    if (m && m.matter) clients.sort(function (a, b) { return (b.id === m.matter) - (a.id === m.matter); });   // dossier reconnu en tête
    var dossiers = (etat.folders || []).filter(function (f) {
      return f.name !== ici && !(f.role === 'inbox' && !etat.folder) && (!q || plier(cheminLisible(f.name) + ' ' + (f.label || '')).indexOf(q) >= 0);
    });
    if (clients.length) {
      c.liste.appendChild(el('p', { 'class': 'q116-classer-groupe', text: 'Dossiers clients' }));
      var ul = el('ul', { 'class': 'q116-classer-ul' });
      clients.slice(0, 40).forEach(function (x) {
        ul.appendChild(ligneCible(x.label, x.label, { 'data-matter': x.id, 'aria-pressed': 'false' }, function (b) { choisirAffaire(c, x, b); }));
      });
      c.liste.appendChild(ul);
    } else if (!affaires) {
      c.liste.appendChild(el('p', { 'class': 'ax-muted q116-vide-liste', text: 'Lecture des dossiers clients…' }));
    }
    if (dossiers.length) {
      c.liste.appendChild(el('p', { 'class': 'q116-classer-groupe', text: 'Dossiers de la messagerie' }));
      var ul2 = el('ul', { 'class': 'q116-classer-ul' });
      dossiers.forEach(function (f) {
        var nom = f.role ? (f.label || f.name) : cheminLisible(f.name);
        ul2.appendChild(ligneCible(nom, 'Déplacer dans « ' + nom + ' »', { 'data-dossier': f.name }, function (b) { agirSur('move', { cible: f.name }, b); }));
      });
      c.liste.appendChild(ul2);
    }
    if (!clients.length && !dossiers.length) c.liste.appendChild(el('p', { 'class': 'ax-muted q116-vide-liste', text: affaires ? 'Aucun dossier ne correspond.' : 'Lecture des dossiers…' }));
    if (!c.choix.hidden && !$('.q116-cible[aria-pressed="true"]', c.liste)) c.choix.hidden = true;
  }
  function choisirAffaire(c, x, b) {
    $$('.q116-cible[aria-pressed]', c.liste).forEach(function (y) { y.setAttribute('aria-pressed', String(y === b)); });
    c.choix.textContent = '';
    var classer = el('button', { type: 'button', 'class': 'ax-btn', 'data-q116': 'classer-dossier', text: 'Classer dans le dossier',
                                 title: 'Copie du courriel et de ses pièces dans le dossier du cabinet ; le courriel reste dans la messagerie' });
    var deplacer = el('button', { type: 'button', 'class': 'ax-btn ghost', 'data-q116': 'sous-dossier', text: 'Déplacer dans son sous-dossier de messagerie',
                                  title: 'Sous « Dossiers clients » dans la messagerie (créé au besoin)' });
    classer.addEventListener('click', function () { agirSur('classer', { matter: x.id }, classer); });
    deplacer.addEventListener('click', function () { agirSur('sous_dossier', { matter: x.id }, deplacer); });
    c.choix.appendChild(el('p', { 'class': 'q116-choix-titre' }, [el('span', { text: 'Dossier choisi : ' }), el('strong', { text: x.label })]));
    c.choix.appendChild(classer); c.choix.appendChild(deplacer);
    c.choix.hidden = false;
    classer.focus();
  }
  function agirSur(action, extra, bouton) {
    var m = courant(), liste = window.axh56106liste;
    if (!m) { toast('Ouvrez d’abord un courriel.', true); return; }
    var c = classerEtat;
    if (liste && liste.agir) {   // action groupée du lot L sur le seul courriel ouvert : bilan exact, liste rechargée
      fermerClasser(false);
      liste.agir(action, [{ uid: String(m.uid) }], extra, bouton);
      return;
    }
    if (action === 'move' && c) {   // repli : le « Déplacer… » d'origine (v5628.js)
      var sel = $('.bx5628-move', c.bar);
      if (sel) { fermerClasser(false); sel.value = extra.cible; sel.dispatchEvent(new Event('change', { bubbles: true })); return; }
    }
    toast('Classement indisponible ici : rechargez la page.', true);
  }
  function ouvrirClasser(declencheur) {
    var panel = $('#bx5625-panel'), bar = panel && $('.bx5628-bar.q116-barre', panel);
    if (!bar) { toast('Ouvrez d’abord un courriel.', true); return; }
    fermerMenus(null);
    if (!classerEtat || classerEtat.bar !== bar || !classerEtat.panneau.isConnected) classerEtat = construireClasser(bar);
    var c = classerEtat;
    c.declencheur = declencheur || (bar.q116 && bar.q116.classer);
    c.panneau.hidden = false; c.champ.value = ''; c.choix.hidden = true; c.etat.textContent = '';
    if (bar.q116) bar.q116.classer.setAttribute('aria-expanded', 'true');
    remplir(c);
    chargerAffaires().then(function () { if (classerOuvert() === c) remplir(c); });
    c.champ.focus();
  }
  function fermerClasser(focus) {
    var c = classerOuvert();
    if (!c) return;
    c.panneau.hidden = true;
    if (c.bar.q116) c.bar.q116.classer.setAttribute('aria-expanded', 'false');
    if (focus && c.declencheur && c.declencheur.isConnected) c.declencheur.focus();
  }

  // ================================================================== E2 : lecteur — « Classer dans un dossier » à la place de deux mentions
  var UTILES = { review: ['À examiner', 'examiner'], drafted: ['Brouillon prêt', 'pret'], error: ['Attention', 'attention'], retry: ['Attention', 'attention'],
                 append_uncertain: ['Attention', 'attention'], programme: ['Envoi programmé', 'programme'], scheduled: ['Envoi programmé', 'programme'] };
  function teteLecteur(panel) {
    var tete = $('.lx56106-tete', panel);
    if (!tete) return;
    var m = courant(), statut = m ? String(m.status || '') : '';
    $$('p.lx56106-meta', tete).forEach(function (p) {
      if (p.hasAttribute('data-q116')) return;
      if (p.childElementCount === 1 && p.firstElementChild.matches('em.ax-badge')) {   // état de l'agent (« Ignoré par l'agent »…)
        p.setAttribute('data-q116', 'etat');
        if (!UTILES[statut]) p.classList.add('ax-technique');
        return;
      }
      if (egal(p.textContent, 'Dossier : à choisir')) {
        p.setAttribute('data-q116', 'dossier'); p.hidden = true;
        if (!$('.q116-classer-tete', tete)) {
          var b = el('button', { type: 'button', 'class': 'ax-btn ghost q116-classer-tete', 'aria-haspopup': 'dialog', text: '📁 Classer dans un dossier',
                                 title: 'Aucun dossier reconnu pour ce courriel : choisissez-le' });
          b.addEventListener('click', function () { ouvrirClasser(b); });
          tete.appendChild(el('p', { 'class': 'lx56106-meta q116-tete-classer' }, [b]));
        }
      }
    });
  }

  // ================================================================== E2 : liste — états utiles seulement
  function etats() {
    $$('#bx5625-rows .bx56106-etat').forEach(function (s) {
      if (s.hasAttribute('data-q116')) return;
      var st = (s.className.match(/bx5625-st-(\w+)/) || [])[1] || '', u = UTILES[st];
      s.setAttribute('data-q116', u ? u[1] : 'technique');
      if (u) { s.textContent = u[0]; s.classList.add('q116-etat', 'q116-etat-' + u[1]); }
      else s.classList.add('ax-technique');                    // « Ignoré », « Analysé »… : visibles seulement avec les détails techniques
      var l2 = s.closest('.ax-row') && s.closest('.ax-row').querySelector('.bx56106-l2');   // au bout de l'objet : l'expéditeur garde sa place
      if (l2) { l2.classList.add('q116-l2'); l2.appendChild(s); }
    });
  }

  // ================================================================== E3 : barre de la liste
  function amenagerTete(box) {
    var head = $('.bx5625-head', box);
    if (!head) return;
    head.classList.add('q116-tete');
    var champ = $('.bx5625-search input[name=q]', head);
    if (champ && !champ.hasAttribute('data-q116')) {
      champ.setAttribute('data-q116', 'recherche'); champ.setAttribute('enterkeyhint', 'search');
      if (!champ.title) champ.title = 'Entrée pour chercher';
      var go = $('.bx5625-search button[type=submit]', head);
      if (go) { go.tabIndex = -1; go.setAttribute('aria-hidden', 'true'); }   // la touche Entrée suffit (bouton gardé pour l'envoi implicite)
    }
    var outils = $('.bx56106-outils', head), dans = $('details.bx56106-dans', head), filtres = $('details.bx56106-filtres', head);
    if (outils && dans && filtres && !$('.q116-filtrer', head)) {
      var corpsDans = $('.bx56106-dans-corps', dans), formF = $('.bx56106-filtres-corps', filtres), ancien = $('summary', filtres), ancienDans = $('summary', dans);
      var nb = ancien && $('.bx56106-nb', ancien);
      var resume = el('summary', { 'class': 'ax-btn ghost', title: 'Rechercher dans, trier, filtrer', 'aria-label': 'Filtrer : rechercher dans, trier, filtrer', 'data-q116': 'filtrer' },
        [el('span', { 'class': 'q116-lib', text: 'Filtrer' }), nb || null, el('span', { 'aria-hidden': 'true', text: ' ▾' })]);
      var d = el('details', { 'class': 'q116-filtrer' }, [resume, el('div', { 'class': 'bx56106-menu q116-filtrer-corps', role: 'group', 'aria-label': 'Filtrer' }, [corpsDans, formF])]);
      outils.insertBefore(d, outils.firstChild);
      dans.hidden = true; filtres.hidden = true;
      var miroir = function () {   // filtres actifs ou recherche élargie : le bouton le montre
        resume.classList.toggle('bx56106-actif', !!(ancien && ancien.classList.contains('bx56106-actif')) || !!(ancienDans && ancienDans.classList.contains('bx56106-actif')));
      };
      [ancien, ancienDans].forEach(function (x) { if (x) new MutationObserver(miroir).observe(x, { attributes: true, attributeFilter: ['class'] }); });
      miroir();
      if (formF) formF.addEventListener('submit', function () { d.open = false; });
      d.addEventListener('keydown', function (ev) { if (ev.key === 'Escape' && d.open) { ev.preventDefault(); d.open = false; resume.focus(); } });
      document.addEventListener('click', function (ev) { if (d.open && !d.contains(ev.target)) d.open = false; });
    }
  }
  // case « tout cocher » en tête de liste (sur la colonne des cases de v5670.js)
  function casesListe() { return $$('#bx5625-rows .c5670-pick input'); }
  function etatTout() {
    var c = $('#q116-tout'); if (!c) return;
    var b = casesListe(), n = b.filter(function (x) { return x.checked; }).length;
    c.checked = b.length > 0 && n === b.length;
    c.indeterminate = n > 0 && n < b.length;
  }
  // En tête de la barre de la liste, au-dessus de la colonne des cases : aucune ligne de liste perdue en hauteur.
  function caseTout() {
    var head = $('#bx5625 .bx5625-head'); if (!head) return;
    var tete = $('.q116-tout', head);
    if (!tete) {
      var c = el('input', { type: 'checkbox', id: 'q116-tout', 'data-q116': 'tout', 'aria-label': 'Tout cocher', title: 'Tout cocher' });
      tete = el('span', { 'class': 'q116-tout' }, [c]);
      c.addEventListener('change', function () {
        var on = c.checked;
        casesListe().forEach(function (b) { if (b.checked !== on) { b.checked = on; b.dispatchEvent(new Event('change', { bubbles: true })); } });
        etatTout();
      });
      head.insertBefore(tete, head.firstChild);
    }
    $('#q116-tout').disabled = !casesListe().length;
    etatTout();
  }
  // « Envois programmés » : dans la colonne des dossiers, juste sous « Envoyés »
  var envois = null;
  function placerEnvois() {
    var flist = $('#bx5625-flist'); if (!flist) return;
    envois = envois || $('#bx5625 .e106-ouvrir');
    if (!envois) return;
    if (!envois.hasAttribute('data-q116')) {
      envois.setAttribute('data-q116', 'envois');
      var compte = $('.e106-compte', envois);
      Array.prototype.slice.call(envois.childNodes).forEach(function (n) { if (n !== compte) envois.removeChild(n); });
      envois.insertBefore(el('span', { 'aria-hidden': 'true', text: '🕑' }), compte);
      envois.insertBefore(el('span', { 'class': 'q116-lib', text: 'Envois programmés' }), compte);
      envois.classList.remove('ax-btn', 'ghost');
      envois.classList.add('bx5625-folder', 'q116-envois');
      envois.title = 'Envois programmés et en attente';
    }
    var envoyes = $('.bx5625-folder[data-role="sent"]', flist);
    if (envoyes) { if (envoyes.nextSibling !== envois) flist.insertBefore(envois, envoyes.nextSibling); }
    else if (envois.parentNode !== flist) flist.appendChild(envois);
  }

  // ================================================================== E5 : colonne des dossiers lisible
  var CLE_LARGEUR = 'axh-q116-dossiers', MIN = 120, MAX = 420;
  function infobulles() {
    $$('#bx5625-flist .bx5625-folder[data-dossier]').forEach(function (b) {
      if (b.getAttribute('data-role')) return;                       // dossiers spéciaux : nom d'origine (repère des autres scripts)
      var lisible = cheminLisible(b.getAttribute('data-dossier'));
      if (lisible && b.title !== lisible) b.title = lisible;
    });
  }
  function colonne(box) {
    var nav = $('.bx5625-folders', box);
    if (!nav || $('.q116-poignee', box)) return;
    var p = el('div', { 'class': 'q116-poignee', role: 'separator', tabindex: '0', 'aria-orientation': 'vertical', 'aria-controls': 'bx5625-flist',
                        'aria-label': 'Largeur de la colonne des dossiers', 'aria-valuemin': String(MIN), 'aria-valuemax': String(MAX),
                        title: 'Glisser pour élargir la colonne des dossiers (flèches au clavier ; double-clic : largeur d’origine)', 'data-q116': 'poignee' });
    box.appendChild(p);
    var poser = function (n, garder) {
      n = Math.max(MIN, Math.min(MAX, Math.round(n)));
      box.style.setProperty('--q116-dossiers', n + 'px');
      box.classList.add('q116-largeur');
      p.setAttribute('aria-valuenow', String(n));
      if (garder) ecrire(CLE_LARGEUR, String(n));
    };
    var largeur = function () {   // largeur de la piste de la grille (celle que règle --bx56106-dossiers), à défaut celle de la colonne
      var piste = parseFloat(String(getComputedStyle(box).gridTemplateColumns || '').split(' ')[0]);
      return Math.round(piste > 0 ? piste : nav.getBoundingClientRect().width);
    };
    var memo = parseInt(lire(CLE_LARGEUR) || '', 10);
    if (memo >= MIN && memo <= MAX) poser(memo, false); else p.setAttribute('aria-valuenow', String(largeur()));
    var depart = null;
    p.addEventListener('pointerdown', function (ev) {
      if (box.classList.contains('bx56106-replie') || ev.button !== 0) return;
      ev.preventDefault();
      depart = { x: ev.clientX, w: largeur() };
      try { p.setPointerCapture(ev.pointerId); } catch (e) { /* capture refusée : le glisser reste possible */ }
      box.classList.add('q116-redim');
    });
    p.addEventListener('pointermove', function (ev) { if (depart) poser(depart.w + ev.clientX - depart.x, false); });
    var finir = function () {
      if (!depart) return;
      depart = null; box.classList.remove('q116-redim');
      if (box.classList.contains('q116-largeur')) ecrire(CLE_LARGEUR, p.getAttribute('aria-valuenow'));
    };
    p.addEventListener('pointerup', finir);
    p.addEventListener('pointercancel', finir);
    p.addEventListener('keydown', function (ev) {
      var pas = ev.shiftKey ? 48 : 16;
      if (ev.key === 'ArrowRight') { ev.preventDefault(); poser(largeur() + pas, true); }
      else if (ev.key === 'ArrowLeft') { ev.preventDefault(); poser(largeur() - pas, true); }
      else if (ev.key === 'Home') { ev.preventDefault(); poser(MIN, true); }
      else if (ev.key === 'End') { ev.preventDefault(); poser(MAX, true); }
    });
    p.addEventListener('dblclick', function () {
      box.style.removeProperty('--q116-dossiers'); box.classList.remove('q116-largeur'); ecrire(CLE_LARGEUR, null);
      p.setAttribute('aria-valuenow', String(largeur()));
    });
  }

  // ================================================================== démarrage
  var demarre = false;
  function boot() {
    var box = $('#bx5625.bx56106');
    if (demarre || !box) return;
    demarre = true;
    box.classList.add('q116');
    surveillerErreurs(box);
    var head = $('.bx5625-head', box), rows = $('#bx5625-rows'), panel = $('#bx5625-panel'), flist = $('#bx5625-flist');
    var tete = function () { amenagerTete(box); placerEnvois(); };
    tete();
    if (head) new MutationObserver(tete).observe(head, { childList: true });
    if (panel) {
      var lecteur = function () { barreCourriel(panel); teteLecteur(panel); };
      new MutationObserver(lecteur).observe(panel, { childList: true, subtree: true });
      lecteur();
    }
    if (rows) {
      new MutationObserver(caseTout).observe(rows, { childList: true });
      rows.addEventListener('change', function (ev) { if (ev.target.id !== 'q116-tout') etatTout(); });
    }
    box.addEventListener('axh5625:liste', function () { setTimeout(function () { etats(); caseTout(); }, 0); });
    box.addEventListener('axh5625:dossiers', function () { placerEnvois(); infobulles(); });
    if (flist) new MutationObserver(placerEnvois).observe(flist, { childList: true });
    setTimeout(function () { etats(); caseTout(); infobulles(); placerEnvois(); }, 0);
    colonne(box);
  }

  window.axh56116Courriels = {
    messageClair: messageClair, texteClair: clair, REPLI: REPLI,
    // 5.6.116 (lot L2) : « Répondre avec l'IA » appelé depuis le menu « Répondre ▾ » — le bouton d'origine, avec ses écouteurs
    repondreIA: function () { var b = $('#bx5625-panel [data-q116="repondre-ia"]'); if (b) b.click(); return !!b; },
    ouvrirClasser: function () { ouvrirClasser(null); }
  };
  // après TOUS les scripts différés (traduction v5634t.js comprise : ce qui est créé avant elle ne serait pas traduit) ; repli : « load »
  if (document.readyState === 'complete') boot(); else document.addEventListener('DOMContentLoaded', boot);
  window.addEventListener('load', boot);
})();
