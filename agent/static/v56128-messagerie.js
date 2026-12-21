/* AxiorHub 5.6.128 (P16) — messagerie : « Traduire » un courriel ouvert avec l'IA.
   Sur l'en-tête du courriel ouvert (événement « axh:courriel-ouvert » émis par v56106-lecteur.js) : un choix de langue (français, anglais
   britannique, anglais américain, espagnol, allemand, finnois, chinois) et le bouton « Traduire ». La traduction s'affiche dans un panneau
   sous l'en-tête, à côté de l'original qui n'est jamais remplacé ; rien n'est envoyé ni enregistré. Même route que la rédaction en direct
   (m56121/redaction/traduire) : politique des données, pause de l'IA et routage du cabinet s'appliquent côté serveur.
   window.axh56128Traduire est réutilisé par la rédaction (v56121-redaction.js) pour « Traduire le projet ». */
(function () {
  'use strict';
  if (window.axh56128Traduire) return;
  function meta(n) { var m = document.querySelector('meta[name="' + n + '"]'); return m ? m.getAttribute('content') || '' : ''; }
  var prefix = meta('axiorhub-prefix'), csrf = meta('axiorhub-csrf');
  var LANGUES = [['fr', 'Français'], ['en-GB', 'Anglais britannique'], ['en-US', 'Anglais américain'], ['es', 'Espagnol'], ['de', 'Allemand'],
                 ['fi', 'Finnois'], ['zh', 'Chinois']];
  function el(tag, attrs, enfants) {
    var n = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      if (k === 'text') n.textContent = attrs[k]; else if (k === 'class') n.className = attrs[k]; else n.setAttribute(k, attrs[k]);
    });
    (enfants || []).forEach(function (c) { if (c) n.appendChild(c); });
    return n;
  }
  function traduire(texte, cible, dossier) {
    return fetch(prefix + '/api440/m56121/redaction/traduire', {
      method: 'POST', credentials: 'same-origin', cache: 'no-store',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf },
      body: JSON.stringify({ texte: texte, cible: cible, dossier: dossier || '' })
    }).then(function (r) {
      return r.json().catch(function () { return { error: 'reponse_invalide', message: 'Réponse inattendue du serveur.' }; }).then(function (d) {
        if (!r.ok || (d && d.error)) throw new Error((d && d.message) || 'Traduction impossible.');
        return d;
      });
    });
  }
  function choixLangue(id, defaut) {
    var s = el('select', { 'class': 'tr128-langue', id: id, 'aria-label': 'Langue de la traduction' });
    LANGUES.forEach(function (l) { var o = el('option', { value: l[0], text: l[1] }); if (l[0] === defaut) o.selected = true; s.appendChild(o); });
    return s;
  }
  function panneau() {
    return el('section', { 'class': 'tr128-panneau', hidden: 'hidden', role: 'region', 'aria-label': 'Traduction' });
  }
  function montrer(p, d, actions) {
    p.textContent = '';
    p.appendChild(el('p', { 'class': 'tr128-titre', text: 'Traduction en ' + d.libelle.toLowerCase() + ' (texte d’origine : ' + d.source_libelle.toLowerCase() + '), à relire — l’original n’est pas modifié.' }));
    p.appendChild(el('pre', { 'class': 'tr128-texte', tabindex: '0', text: d.traduction }));
    (d.limites || []).forEach(function (x) { p.appendChild(el('p', { 'class': 'tr128-limite', text: x })); });
    var barre = el('div', { 'class': 'tr128-actions' }, actions || []);
    var fermer = el('button', { type: 'button', 'class': 'ax-btn ghost', text: 'Fermer la traduction' });
    fermer.addEventListener('click', function () { p.hidden = true; p.textContent = ''; });
    barre.appendChild(fermer);
    p.appendChild(barre);
    p.hidden = false;
  }
  var compteur = 0;
  function monterLecture(det) {
    var tete = det.tete, bloc = det.bloc;
    if (!tete || !bloc || tete.querySelector('[data-tr128]')) return;
    compteur += 1;
    var choix = choixLangue('tr128-l' + compteur, 'fr');
    var b = el('button', { type: 'button', 'class': 'ax-btn ghost tr128-btn', 'data-tr128': '', title: 'Traduire ce courriel avec l’IA (l’original reste affiché)', text: '文A Traduire' });
    var etat = el('span', { 'class': 'tr128-etat', role: 'status', 'aria-live': 'polite' });
    var p = panneau();
    tete.appendChild(el('span', { 'class': 'tr128-barre' }, [el('label', { 'for': choix.id, 'class': 'tr128-masque', text: 'Traduire en' }), choix, b, etat]));
    tete.parentNode.insertBefore(p, tete.nextSibling);
    b.addEventListener('click', function () {
      var info = det.info || {};
      var texte = info.text || ((bloc.querySelector('.lx56106-texte') || {}).textContent || '');
      if (!String(texte).trim()) { etat.textContent = 'Rien à traduire.'; return; }
      b.disabled = true; etat.textContent = 'Traduction en cours…';
      traduire(texte, choix.value, info.dossier || '').then(function (d) {
        etat.textContent = ''; montrer(p, d);
      }).catch(function (e) { etat.textContent = e.message; }).then(function () { b.disabled = false; });
    });
  }
  document.addEventListener('axh:courriel-ouvert', function (ev) { monterLecture(ev.detail || {}); });
  window.axh56128Traduire = { traduire: traduire, langues: LANGUES, choixLangue: choixLangue, panneau: panneau, montrer: montrer };

  /* ---------------------------------------------------------------------------------------------- 5.6.128 (P18) : colonnes
     Courriels (#bx5625.bx56106, écran large) : poignées entre dossiers et liste, entre liste et lecture, et au bord gauche de l'aperçu
     à droite (5.6.127). Souris ou clavier (flèches : 16 px, Maj+flèches : 64 px), double clic : largeur par défaut. Largeurs gardées
     dans ce navigateur (localStorage). La lecture garde au moins LECTURE_MIN pixels ; l'aperçu à droite réserve sa place au lieu de
     recouvrir la lecture. Aucun appel au serveur. */
  var CLE = 'axh128:colonnes', LECTURE_MIN = 360, LARGE = 1101;
  var BORNES = { dossiers: [46, 360, 172], liste: [240, 760, 380], apercu: [280, 1400, 0] };
  function lire() { try { return JSON.parse(window.localStorage.getItem(CLE) || '{}') || {}; } catch (e) { return {}; } }
  function garder(l) { try { window.localStorage.setItem(CLE, JSON.stringify(l)); } catch (e) { void e; } }
  var largeurs = lire();
  function borne(nom, v) {
    var b = BORNES[nom];
    return Math.round(Math.max(b[0], Math.min(b[1], v)));
  }
  function appliquer(box) {
    if (!box) return;
    if (largeurs.dossiers && !box.classList.contains('bx56106-replie')) box.style.setProperty('--bx56106-dossiers', largeurs.dossiers + 'px');
    else box.style.removeProperty('--bx56106-dossiers');
    if (largeurs.liste) { box.style.setProperty('--bx128-liste', largeurs.liste + 'px'); box.classList.add('bx128'); }
    else { box.style.removeProperty('--bx128-liste'); box.classList.remove('bx128'); }
    if (largeurs.apercu) document.documentElement.style.setProperty('--mc128-apercu', largeurs.apercu + 'px');
    else document.documentElement.style.removeProperty('--mc128-apercu');   // reserverApercu le borne si la place manque
    reserverApercu(box);
    placer(box);
  }
  function apercuVisible(box) {
    var p = box.querySelector('.mc127-droite .p109-apercu:not([hidden])');
    return p && p.getBoundingClientRect().width > 0 ? p : null;
  }
  function reserverApercu(box) {   // l'aperçu à droite (position fixe) réserve sa place : la lecture se rétrécit au lieu d'être recouverte
    var p = apercuVisible(box);
    if (p) {   // l'aperçu cède de la largeur pour que la liste garde 240 px et la lecture LECTURE_MIN (largeur choisie inchangée)
      var max = window.innerWidth - (box.getBoundingClientRect().left || 0) - largeurActuelle(box, 'dossiers') - 240 - LECTURE_MIN - 48;
      var voulu = largeurs.apercu || Math.round(window.innerWidth * 0.42);
      var w = Math.round(Math.max(BORNES.apercu[0], Math.min(voulu, max))) + 'px';
      if (document.documentElement.style.getPropertyValue('--mc128-apercu') !== w) document.documentElement.style.setProperty('--mc128-apercu', w);
    }
    var m = p ? Math.round(p.getBoundingClientRect().width) + 'px' : '';
    if (box.style.marginRight !== m) box.style.marginRight = m;   // seulement si la place change (pas de boucle d'observation)
    if (box.classList.contains('bx128-apercu') !== !!p) box.classList.toggle('bx128-apercu', !!p);
  }
  // Libellés des poignées dans la langue de l'interface (français par défaut).
  var POIGNEES = {
    fr: { dossiers: 'Largeur du volet des dossiers', liste: 'Largeur de la liste des courriels', apercu: 'Largeur de l’aperçu à droite',
          aide: ' — glisser, ou flèches gauche/droite (Maj : plus vite) ; double clic : largeur par défaut' },
    en: { dossiers: 'Width of the folder pane', liste: 'Width of the message list', apercu: 'Width of the preview on the right',
          aide: ' — drag, or left/right arrows (Shift: faster); double-click: default width' },
    de: { dossiers: 'Breite des Ordnerbereichs', liste: 'Breite der Nachrichtenliste', apercu: 'Breite der Vorschau rechts',
          aide: ' — ziehen oder Pfeiltasten links/rechts (Umschalt: schneller); Doppelklick: Standardbreite' },
    es: { dossiers: 'Ancho del panel de carpetas', liste: 'Ancho de la lista de mensajes', apercu: 'Ancho de la vista previa a la derecha',
          aide: ' — arrastrar, o flechas izquierda/derecha (Mayús: más rápido); doble clic: ancho predeterminado' },
    fi: { dossiers: 'Kansioruudun leveys', liste: 'Viestiluettelon leveys', apercu: 'Oikean esikatselun leveys',
          aide: ' — vedä tai käytä vasenta/oikeaa nuolta (Vaihto: nopeammin); kaksoisnapsautus: oletusleveys' }
  };
  function textesPoignees() {
    var l = String((document.documentElement && document.documentElement.lang) || 'fr').slice(0, 2).toLowerCase();
    return POIGNEES[l] || POIGNEES.fr;
  }
  function poignee(nom) {
    var t = textesPoignees(), libelle = t[nom];
    var h = document.createElement('div');
    h.className = 'bx128-poignee';
    h.setAttribute('role', 'separator'); h.setAttribute('aria-orientation', 'vertical'); h.setAttribute('tabindex', '0');
    h.setAttribute('aria-label', libelle); h.setAttribute('data-bx128', nom);
    h.title = libelle + t.aide;
    return h;
  }
  function largeurActuelle(box, nom) {
    if (nom === 'dossiers') return (box.querySelector('.bx5625-folders') || box).getBoundingClientRect().width;
    if (nom === 'liste') return (box.querySelector('.bx5625-rows') || box).getBoundingClientRect().width;
    var p = apercuVisible(box);
    return p ? p.getBoundingClientRect().width : 0;
  }
  function maxPour(box, nom) {   // la lecture garde au moins LECTURE_MIN pixels
    var reste = window.innerWidth - (box.getBoundingClientRect().left || 0) - LECTURE_MIN - 40;
    if (nom === 'dossiers') return reste - largeurActuelle(box, 'liste') - largeurActuelle(box, 'apercu');
    if (nom === 'liste') return reste - largeurActuelle(box, 'dossiers') - largeurActuelle(box, 'apercu');
    return reste - largeurActuelle(box, 'dossiers') - largeurActuelle(box, 'liste');
  }
  function regler(box, nom, v) {
    largeurs[nom] = borne(nom, Math.min(v, Math.max(BORNES[nom][0], maxPour(box, nom))));
    garder(largeurs); appliquer(box);
  }
  function defaut(box, nom) { delete largeurs[nom]; garder(largeurs); appliquer(box); }
  function placer(box) {
    var r = box.getBoundingClientRect();
    box.querySelectorAll('.bx128-poignee').forEach(function (h) {
      var nom = h.getAttribute('data-bx128'), x = null, cible;
      if (nom === 'dossiers') { cible = box.querySelector('.bx5625-folders'); if (cible) x = cible.getBoundingClientRect().right - r.left + 1; }
      if (nom === 'liste') { cible = box.querySelector('.bx5625-rows'); if (cible) x = cible.getBoundingClientRect().right - r.left + 1; }
      if (nom === 'apercu') { var p = apercuVisible(box); h.hidden = !p; if (p) { h.style.position = 'fixed'; h.style.left = (p.getBoundingClientRect().left - 5) + 'px'; h.style.top = p.getBoundingClientRect().top + 'px'; h.style.height = p.getBoundingClientRect().height + 'px'; } return; }
      h.hidden = x === null; if (x !== null) h.style.left = (x - 3) + 'px';
      h.setAttribute('aria-valuenow', String(Math.round(largeurActuelle(box, nom))));
    });
  }
  function brancher(box, h) {
    var nom = h.getAttribute('data-bx128');
    h.addEventListener('pointerdown', function (ev) {
      ev.preventDefault(); h.setPointerCapture(ev.pointerId); h.classList.add('bx128-actif');
      var x0 = ev.clientX, w0 = largeurActuelle(box, nom), sens = nom === 'apercu' ? -1 : 1;
      function bouger(e) { regler(box, nom, w0 + sens * (e.clientX - x0)); }
      function fin() { h.classList.remove('bx128-actif'); h.removeEventListener('pointermove', bouger); h.removeEventListener('pointerup', fin); h.removeEventListener('pointercancel', fin); }
      h.addEventListener('pointermove', bouger); h.addEventListener('pointerup', fin); h.addEventListener('pointercancel', fin);
    });
    h.addEventListener('keydown', function (ev) {
      if (ev.key !== 'ArrowLeft' && ev.key !== 'ArrowRight') return;
      ev.preventDefault();
      var pas = (ev.shiftKey ? 64 : 16) * (ev.key === 'ArrowRight' ? 1 : -1) * (nom === 'apercu' ? -1 : 1);
      regler(box, nom, largeurActuelle(box, nom) + pas);
    });
    h.addEventListener('dblclick', function () { defaut(box, nom); });
  }
  function monterColonnes() {
    var box = document.querySelector('#bx5625.bx56106');
    if (!box || box.getAttribute('data-bx128') || window.innerWidth < LARGE) return;
    box.setAttribute('data-bx128', '1');
    ['dossiers', 'liste', 'apercu'].forEach(function (nom) { var h = poignee(nom); box.appendChild(h); brancher(box, h); });
    appliquer(box);
    var maj = function () { reserverApercu(box); placer(box); };
    window.addEventListener('resize', maj);
    if (window.ResizeObserver) new ResizeObserver(maj).observe(box);
    if (window.MutationObserver) new MutationObserver(function () { window.requestAnimationFrame(maj); })
      .observe(box, { subtree: true, attributes: true, attributeFilter: ['class', 'hidden'], childList: true });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', monterColonnes); else monterColonnes();
  document.addEventListener('axh:courriel-ouvert', function () { window.setTimeout(monterColonnes, 0); });
})();
