/* AxiorHub 5.6.127 (lot MC) — messagerie : plein écran (lecteur et rédaction), aperçu des pièces jointes à droite, chronomètre des
   diligences, signature S/MIME à la rédaction.
   - Plein écran : bouton « ⛶ Plein écran » sur l'en-tête du courriel et sur la fenêtre de rédaction ; Échap, le même bouton ou Ctrl+Alt+F
     pour revenir. Seule la mise en page change (classe CSS) : la rédaction en cours n'est jamais rechargée, aucun brouillon n'est perdu.
   - Aperçu à droite : le volet d'aperçu existant (5.6.109) s'affiche dans une colonne à droite, élargissable, avec « Pièce précédente »
     et « Pièce suivante » ; même cadre isolé et mêmes contrôles qu'avant ; l'aperçu sous l'en-tête reste disponible.
   - Chronomètre : « ⏱ Chronométrer » (démarrage automatique si la personne l'a choisi et que le courriel est rattaché à un dossier) ; pause
     et reprise ; arrêt au changement de courriel, à l'envoi, à la fermeture de la page ; après N minutes sans activité, il se met en pause
     et retire ce temps. Un seul onglet chronomètre à la fois (les autres se mettent en pause). Seuls la durée et la référence du courriel
     partent au serveur, qui inscrit une diligence « mesurée » à valider (ou « à rattacher »).
   - S/MIME : choix « Sécurité » dans la rédaction (réglage du compte, ne pas signer, signer, signer et chiffrer), envoyé avec le brouillon.
   Événements écoutés (émis par v56106-lecteur.js et v5628.js) : « axh:courriel-ouvert » {bloc, tete, ref, info}, « axh:redaction-ouverte »
   {form}, « axh:courriel-envoye ». Aucune action irréversible sans clic. */
(function () {
  'use strict';
  if (window.axh56127mc) return;
  window.axh56127mc = true;
  function meta(n) { var m = document.querySelector('meta[name="' + n + '"]'); return m ? m.getAttribute('content') || '' : ''; }
  var prefix = meta('axiorhub-prefix'), csrf = meta('axiorhub-csrf');
  var API = prefix + '/api440/m56127/';
  function el(tag, attrs, enfants) {
    var n = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      if (k === 'text') n.textContent = attrs[k]; else if (k === 'class') n.className = attrs[k]; else n.setAttribute(k, attrs[k]);
    });
    (enfants || []).forEach(function (c) { if (c) n.appendChild(c); });
    return n;
  }
  function poster(route, corps, garder) {
    return fetch(API + route, { method: 'POST', credentials: 'same-origin', cache: 'no-store', keepalive: !!garder,
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf, 'Accept': 'application/json' }, body: JSON.stringify(corps) })
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (j) { if (!r.ok) throw new Error(j.message || 'Action non confirmée.'); return j; }); });
  }
  function dire(message, mauvais) {
    var box = document.getElementById('ax-toast');
    if (!box) { box = el('div', { id: 'ax-toast', role: 'status', 'aria-live': 'polite' }); document.body.appendChild(box); }
    var t = el('div', { 'class': 'ax-toast' + (mauvais ? ' bad' : ''), text: message });
    box.appendChild(t); setTimeout(function () { t.remove(); }, mauvais ? 9000 : 5000);
  }

  // ------------------------------------------------------------------------------------------------ plein écran
  var plein = null;
  function basculer(zone, bouton) {
    if (plein && plein !== zone) quitterPlein();
    var actif = zone.classList.toggle('mc127-plein');
    document.documentElement.classList.toggle('mc127-plein-actif', actif);
    bouton.setAttribute('aria-pressed', actif ? 'true' : 'false');
    bouton.textContent = actif ? '⤡ Quitter le plein écran' : '⛶ Plein écran';
    plein = actif ? zone : null;
    bouton.focus();
  }
  function quitterPlein() {
    if (!plein) return;
    var b = plein.querySelector('[data-mc127-plein]');
    if (b) basculer(plein, b); else { plein.classList.remove('mc127-plein'); document.documentElement.classList.remove('mc127-plein-actif'); plein = null; }
  }
  function boutonPlein(zone, hote, auBout) {
    if (!zone || !hote || hote.querySelector('[data-mc127-plein]')) return;
    var b = el('button', { type: 'button', 'class': 'ax-btn ghost mc127-btn', 'data-mc127-plein': '', 'aria-pressed': 'false',
                           title: 'Afficher en plein écran (Ctrl+Alt+F ; Échap pour revenir)', text: '⛶ Plein écran' });
    b.addEventListener('click', function () { basculer(zone, b); });
    if (auBout) hote.appendChild(b); else hote.insertBefore(b, hote.firstChild);
  }
  document.addEventListener('keydown', function (ev) {
    if (ev.key === 'Escape' && plein && !ev.defaultPrevented && !(ev.target.closest && ev.target.closest('dialog,[role="dialog"],.p109-apercu'))) { quitterPlein(); return; }
    if (ev.ctrlKey && ev.altKey && (ev.key === 'f' || ev.key === 'F')) {
      var zone = ev.target.closest && ev.target.closest('.lx56106, form.bx5628-compose');
      zone = zone || plein || document.querySelector('form.bx5628-compose') || document.querySelector('.lx56106');
      var b = zone && zone.querySelector('[data-mc127-plein]');
      if (b) { ev.preventDefault(); basculer(zone, b); }
    }
  });

  // ------------------------------------------------------------------------------------------------ aperçu à droite
  function boutonsApercu(bloc) {
    return Array.prototype.slice.call(bloc.querySelectorAll('button[aria-expanded]')).filter(function (x) { return /Aperçu/i.test(x.textContent); });
  }
  function apercuADroite(bloc) {
    // La liste des pièces est redessinée par le lecteur (classement, rechargement) : la barre est réinsérée à chaque fois, le volet
    // d'aperçu est cherché au moment du clic.
    var pieces = bloc.querySelector('.lx56106-pieces');
    if (!pieces || pieces.getAttribute('data-mc127-suivi')) return;
    pieces.setAttribute('data-mc127-suivi', '1');
    var b = el('button', { type: 'button', 'class': 'ax-btn ghost mc127-btn', 'data-mc127-droite': '', 'aria-pressed': 'false', text: '▥ Aperçu à droite',
                           title: 'Afficher l’aperçu des pièces jointes dans une colonne à droite' });
    var nav = el('span', { 'class': 'mc127-nav', hidden: 'hidden' }, [
      el('button', { type: 'button', 'class': 'ax-btn ghost', 'data-mc127-piece': '-1', text: '◀ Pièce précédente' }),
      el('button', { type: 'button', 'class': 'ax-btn ghost', 'data-mc127-piece': '1', text: 'Pièce suivante ▶' })]);
    var barre = el('div', { 'class': 'mc127-barre' }, [b, nav]);
    b.addEventListener('click', function () {
      var actif = bloc.classList.toggle('mc127-droite');
      b.setAttribute('aria-pressed', actif ? 'true' : 'false');
      nav.hidden = !actif;
      var volet = bloc.querySelector('.p109-apercu');
      if (actif && volet && volet.hidden) { var premier = boutonsApercu(bloc)[0]; if (premier) premier.click(); }
    });
    nav.addEventListener('click', function (ev) {
      var cible = ev.target.closest('[data-mc127-piece]');
      var liste = boutonsApercu(bloc);
      if (!cible || !liste.length) return;
      var i = liste.findIndex(function (x) { return x.getAttribute('aria-expanded') === 'true'; });
      var suivant = liste[(Math.max(i, 0) + Number(cible.getAttribute('data-mc127-piece')) + liste.length) % liste.length];
      if (suivant && suivant.getAttribute('aria-expanded') !== 'true') suivant.click();
    });
    function placer() {
      if (!pieces.querySelector('.p109-apercu') || barre.parentNode === pieces) return;
      pieces.insertBefore(barre, pieces.firstChild);
    }
    placer();
    new MutationObserver(placer).observe(pieces, { childList: true });
  }

  // ------------------------------------------------------------------------------------------------ chronomètre
  var canal = ('BroadcastChannel' in window) ? new BroadcastChannel('axh56127-chrono') : null;
  var reglage = null;
  var chrono = null;   // {ref, zone, cumul (ms), depuis (ms|null), derniere (ms), cle, inactivite (ms), minuterie}
  function lireReglage() {
    if (reglage) return Promise.resolve(reglage);
    return fetch(API + 'chrono/reglages', { credentials: 'same-origin', cache: 'no-store', headers: { 'Accept': 'application/json' } })
      .then(function (r) { return r.ok ? r.json() : { auto: false, inactivite_min: 5 }; }).catch(function () { return { auto: false, inactivite_min: 5 }; })
      .then(function (r) { reglage = r; return r; });
  }
  function cle() { var o = new Uint8Array(12); crypto.getRandomValues(o); return 'ch127-' + Array.prototype.map.call(o, function (b) { return ('0' + b.toString(16)).slice(-2); }).join(''); }
  function ecoule() { return chrono ? chrono.cumul + (chrono.depuis ? Date.now() - chrono.depuis : 0) : 0; }
  function format(ms) { var s = Math.floor(ms / 1000); return Math.floor(s / 60) + ' min ' + ('0' + (s % 60)).slice(-2) + ' s'; }
  function afficher() {
    if (!chrono) return;
    var t = chrono.zone.querySelector('[data-mc127-temps]'), p = chrono.zone.querySelector('[data-mc127-pause]');
    if (t) t.textContent = format(ecoule());
    if (p) p.textContent = chrono.depuis ? '⏸ Pause' : '▶ Reprendre';
  }
  function demarrer() {
    if (!chrono || chrono.depuis) return;
    chrono.depuis = Date.now(); chrono.derniere = Date.now();
    if (canal) canal.postMessage({ demarre: chrono.cle });
    afficher();
  }
  function pause(retirer) {
    if (!chrono || !chrono.depuis) return;
    var fin = retirer ? Math.max(chrono.depuis, chrono.derniere) : Date.now();   // inactivité : le temps depuis la dernière activité est retiré
    chrono.cumul += Math.max(0, fin - chrono.depuis);
    chrono.depuis = null;
    afficher();
  }
  function arreter(motif) {
    if (!chrono) return;
    pause(false);
    var c = chrono; chrono = null;
    clearInterval(c.minuterie);
    var secondes = Math.round(c.cumul / 1000);
    c.zone.querySelectorAll('button').forEach(function (b) { b.disabled = true; });
    if (secondes < 5) { c.zone.remove(); return; }
    poster('chrono/mesure', Object.assign({}, c.ref, { secondes: secondes, cle: c.cle }), true)
      .then(function (r) { if (motif !== 'fermeture') dire(r.message || 'Temps enregistré.'); })
      .catch(function (e) { if (motif !== 'fermeture') dire(e.message, true); })
      .then(function () { c.zone.remove(); });
  }
  function activite() { if (chrono && chrono.depuis) chrono.derniere = Date.now(); }
  ['keydown', 'pointerdown', 'pointermove', 'wheel', 'scroll'].forEach(function (t) { document.addEventListener(t, activite, { passive: true, capture: true }); });
  if (canal) canal.onmessage = function (ev) { if (chrono && ev.data && ev.data.demarre && ev.data.demarre !== chrono.cle) pause(false); };
  window.addEventListener('pagehide', function () { arreter('fermeture'); });
  document.addEventListener('axh:courriel-envoye', function () { arreter('envoi'); });

  function chronometre(tete, ref, info) {
    arreter('changement');
    var rattache = !!(info && info.dossier_reconnu && info.dossier_reconnu.rattache);
    var zone = el('p', { 'class': 'lx56106-meta mc127-chrono', role: 'group', 'aria-label': 'Chronomètre des diligences' });
    var lancer = el('button', { type: 'button', 'class': 'ax-btn ghost mc127-btn', text: '⏱ Chronométrer',
                                title: rattache ? 'Mesurer le temps passé sur ce courriel : il rejoindra les diligences du dossier, à valider' :
                                  'Mesurer le temps passé : la durée attendra que ce courriel soit rattaché à un dossier' });
    zone.appendChild(lancer);
    tete.appendChild(zone);
    function installer() {
      if (!lancer.isConnected) return;
      lancer.remove();
      var temps = el('span', { 'data-mc127-temps': '', text: '0 min 00 s' });
      var bPause = el('button', { type: 'button', 'class': 'ax-btn ghost', 'data-mc127-pause': '', text: '⏸ Pause' });
      var bFin = el('button', { type: 'button', 'class': 'ax-btn ghost', text: '■ Arrêter et enregistrer' });
      [document.createTextNode('⏱ '), temps, document.createTextNode(' '), bPause, document.createTextNode(' '), bFin].forEach(function (n) { zone.appendChild(n); });
      chrono = { ref: ref, zone: zone, cumul: 0, depuis: null, derniere: Date.now(), cle: cle(), inactivite: (reglage.inactivite_min || 5) * 60000 };
      chrono.minuterie = setInterval(function () {
        if (chrono && chrono.depuis && Date.now() - chrono.derniere > chrono.inactivite) {
          pause(true);
          dire('Chronomètre en pause : aucune activité depuis ' + reglage.inactivite_min + ' min (ce temps n’est pas compté).');
        }
        afficher();
      }, 1000);
      bPause.addEventListener('click', function () { if (chrono && chrono.depuis) pause(false); else demarrer(); });
      bFin.addEventListener('click', function () { arreter('bouton'); });
      demarrer();
    }
    lancer.addEventListener('click', function () { lireReglage().then(installer); });
    lireReglage().then(function (r) { if (r.auto && rattache) installer(); });
  }

  // ------------------------------------------------------------------------------------------------ S/MIME (rédaction)
  function choixSignature(form) {
    if (!form || form.querySelector('[name="smime"]')) return;
    var choix = el('select', { name: 'smime', 'aria-label': 'Signature du courriel', 'class': 'mc127-smime' }, [
      el('option', { value: '', text: 'Réglage du compte' }), el('option', { value: 'aucun', text: 'Ne pas signer' }),
      el('option', { value: 'signer', text: 'Signer (S/MIME)' }), el('option', { value: 'signer_chiffrer', text: 'Signer et chiffrer (S/MIME)' })]);
    // dans la rangée des boutons d'envoi : n'ajoute aucune hauteur au-dessus du texte (l'éditeur reste haut, parcours P106r)
    var actions = form.querySelector('.bx5628-actions');
    var champ = el('label', { 'class': 'mc127-smime-champ' }, [el('span', { text: 'Sécurité ' }), choix]);
    if (actions) actions.insertBefore(champ, actions.querySelector('.ax-muted')); else form.appendChild(champ);
  }

  // ------------------------------------------------------------------------------------------------ branchements
  document.addEventListener('axh:courriel-ouvert', function (ev) {
    var d = ev.detail || {};
    if (!d.bloc || !d.tete) return;
    boutonPlein(d.bloc, d.tete);
    apercuADroite(d.bloc);
    if (d.info && d.info.smime && d.info.smime.etat && d.info.smime.etat !== 'non_signe') {
      d.tete.appendChild(el('p', { 'class': 'lx56106-meta mc127-smime-etat mc127-' + d.info.smime.etat, text: '🔏 ' + d.info.smime.libelle +
        (d.info.smime.avis ? ' (' + d.info.smime.avis + ')' : '') }));
    }
    if (d.ref) chronometre(d.tete, { uid: String(d.ref.uid), dossier: d.ref.dossier || '', uidvalidity: String(d.ref.uidvalidity || '') }, d.info);
  });
  document.addEventListener('axh:redaction-ouverte', function (ev) {
    var form = (ev.detail || {}).form;
    if (!form) return;
    var rangee = form.querySelector('.bx5628-actions');
    boutonPlein(form, rangee || form, !!rangee);          // dans la rangée d'envoi : rien au-dessus du texte (parcours P106r)
    choixSignature(form);
  });
})();

/* Paramètres › Courriels : réglage personnel du chronomètre (5.6.127, lot MC). */
(function () {
  'use strict';
  var form = document.querySelector('[data-chrono127-regler]');
  if (!form) return;
  function meta(n) { var m = document.querySelector('meta[name="' + n + '"]'); return m ? m.getAttribute('content') || '' : ''; }
  var statut = form.querySelector('[data-chrono127-statut]');
  form.addEventListener('submit', function (ev) {
    ev.preventDefault();
    var corps = { auto: form.querySelector('[name=auto]').checked ? 'on' : '', inactivite_min: form.querySelector('[name=inactivite_min]').value };
    fetch(meta('axiorhub-prefix') + '/api440/m56127/chrono/regler', { method: 'POST', credentials: 'same-origin', cache: 'no-store',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': meta('axiorhub-csrf'), 'Accept': 'application/json' }, body: JSON.stringify(corps) })
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (j) { statut.textContent = j.message || (r.ok ? 'Enregistré.' : 'Non enregistré.'); }); })
      .catch(function () { statut.textContent = 'Non enregistré : connexion interrompue.'; });
  });
})();
