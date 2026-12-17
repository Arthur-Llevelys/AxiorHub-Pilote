/* AxiorHub 5.6.123 — Agenda : glisser-déplacer un événement d'un jour ou d'une heure à l'autre (vues Jour et Semaine).
   Manipulation directe (principes de conception d'Apple, transposés au web) :
   - l'événement suit le pointeur 1:1, à l'endroit exact où il a été saisi (décalage de prise conservé, capture du pointeur) ;
   - seuil de 6 px avant de commencer : un simple clic ouvre toujours l'éditeur comme avant ;
   - la case visée est mise en évidence et l'horaire d'arrivée s'affiche sur l'événement pendant le geste (retour continu) ;
   - au relâchement, l'événement se cale sur la case ; Échap ou un dépôt hors de la grille le ramène à sa place, d'un mouvement amorti ;
   - « moins d'animations » demandé par le système : aucun mouvement de retour, changement immédiat.
   L'enregistrement passe par la route de l'éditeur (/evenements/modifier) : version relue juste avant (un événement modifié entre-temps est
   refusé et revient à sa place), clé d'idempotence, même durée, mêmes titre, lieu, notes et dossier. Les événements en lecture seule, les
   journées entières et les occurrences de série ne se déplacent pas ici (le serveur le dit). Textes insérés par textContent. */
(function () {
  'use strict';
  var racine = document.querySelector('[data-ag97]');
  var grille = racine && racine.querySelector('[data-ag97-grille]');
  if (!grille) return;
  var donnees = {};
  try { donnees = JSON.parse((document.getElementById('ag97-donnees') || {}).textContent || '{}'); } catch (err) { donnees = {}; }
  var csrf = (document.querySelector('meta[name="axiorhub-csrf"]') || {}).content || '';
  var SEUIL = 6, reduit = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  var annonce = document.createElement('p');
  annonce.className = 'ag123-annonce'; annonce.setAttribute('role', 'status'); annonce.setAttribute('aria-live', 'polite');
  racine.appendChild(annonce);
  function dire(texte, mauvais) { annonce.textContent = texte || ''; annonce.classList.toggle('ag123-mauvais', !!mauvais); }

  function appel(route, corps) {
    var opts = corps === undefined ? { credentials: 'same-origin' } : { method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }, body: JSON.stringify(corps) };
    return fetch(donnees.api + route, opts).then(function (r) {
      return r.json().catch(function () { return { error: 'reponse_invalide', message: 'Réponse inattendue du serveur.' }; }).then(function (d) {
        if (!r.ok || (d && d.error)) { var e = new Error((d && (d.message || d.error)) || 'Demande refusée.'); e.status = r.status; throw e; }
        return d;
      });
    });
  }
  function cle() {
    if (window.crypto && window.crypto.randomUUID) return window.crypto.randomUUID().replace(/-/g, '');
    var a = new Uint8Array(16); window.crypto.getRandomValues(a);
    return Array.prototype.map.call(a, function (x) { return ('0' + x.toString(16)).slice(-2); }).join('');
  }
  // Heures locales « AAAA-MM-JJTHH:MM » : arithmétique en UTC, sans dépendre du fuseau du poste (comme v5697-agenda.js)
  function versMinutes(local) {
    var m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/.exec(local || '');
    return m ? Date.UTC(+m[1], +m[2] - 1, +m[3], +m[4], +m[5]) / 60000 : NaN;
  }
  function versLocal(minutes) { return new Date(minutes * 60000).toISOString().slice(0, 16); }
  function hhmm(m) { return ('0' + Math.floor(m / 60)).slice(-2) + ':' + ('0' + (m % 60)).slice(-2); }
  var JOURS = ['dim.', 'lun.', 'mar.', 'mer.', 'jeu.', 'ven.', 'sam.'];
  function libelleJour(jour) { var d = new Date(jour + 'T00:00:00Z'); return JOURS[d.getUTCDay()] + ' ' + d.getUTCDate() + '/' + (d.getUTCMonth() + 1); }
  function caseSous(x, y) {
    var liste = document.elementsFromPoint ? document.elementsFromPoint(x, y) : [document.elementFromPoint(x, y)];
    for (var i = 0; i < liste.length; i++) {
      var n = liste[i];
      if (n && n.classList && n.classList.contains('ag97-case') && !n.classList.contains('ag97-jcase') && n.hasAttribute('data-minute')) return n;
    }
    return null;
  }
  function duree(bloc) {   // « HH:MM – HH:MM » affiché sur le bloc ; à défaut, une case
    var m = /(\d{2}):(\d{2})\s*–\s*(\d{2}):(\d{2})/.exec((bloc.querySelector('.ag97-ev-h') || {}).textContent || '');
    if (!m) return Number(donnees.pas) || 30;
    var d = (+m[3] * 60 + +m[4]) - (+m[1] * 60 + +m[2]);
    return d > 0 ? d : d + 1440;
  }

  var geste = null, justeGlisse = false;
  function deplacable(bloc) {
    return bloc && bloc.getAttribute('data-modifiable') === 'oui' && /\bag97-s\d+\b/.test(bloc.className) && !bloc.closest('.ag97-pop, .ag97-jliste');
  }
  grille.addEventListener('pointerdown', function (ev) {
    var bloc = ev.target.closest && ev.target.closest('[data-ag97-ev]');
    if (!deplacable(bloc) || ev.button !== 0 || ev.isPrimary === false) return;
    var r = bloc.getBoundingClientRect();
    geste = { bloc: bloc, id: bloc.getAttribute('data-ag97-ev'), x0: ev.clientX, y0: ev.clientY, prise: ev.clientY - r.top, gauche: ev.clientX - r.left,
              actif: false, cible: null, pointeur: ev.pointerId, duree: duree(bloc) };
  });
  grille.addEventListener('pointermove', function (ev) {
    if (!geste || ev.pointerId !== geste.pointeur) return;
    var dx = ev.clientX - geste.x0, dy = ev.clientY - geste.y0;
    if (!geste.actif) {
      if (Math.abs(dx) < SEUIL && Math.abs(dy) < SEUIL) return;
      geste.actif = true;
      try { geste.bloc.setPointerCapture(ev.pointerId); } catch (err) { /* capture indisponible : le suivi reste sur la grille */ }
      geste.bloc.classList.add('ag123-glisse');
      geste.heure = geste.bloc.querySelector('.ag97-ev-h');
      geste.heureInitiale = geste.heure ? geste.heure.textContent : '';
      grille.classList.add('ag123-en-cours');
    }
    ev.preventDefault();
    geste.bloc.style.transform = 'translate(' + dx + 'px,' + dy + 'px)';   // 1:1, depuis le point de prise
    var c = caseSous(ev.clientX - geste.gauche + 8, ev.clientY - geste.prise + 4);   // case sous le HAUT de l'événement
    if (c !== geste.cible) {
      if (geste.cible) geste.cible.classList.remove('ag123-cible');
      geste.cible = c;
      if (c) c.classList.add('ag123-cible');
    }
    if (geste.heure) {
      if (c) {
        var m = Number(c.getAttribute('data-minute'));
        geste.heure.textContent = libelleJour(c.getAttribute('data-jour')) + ' ' + hhmm(m % 1440) + ' – ' + hhmm((m + geste.duree) % 1440);
      } else geste.heure.textContent = geste.heureInitiale;
    }
  });
  function retour(g) {
    if (!g) return;
    if (g.cible) g.cible.classList.remove('ag123-cible');
    if (g.heure) g.heure.textContent = g.heureInitiale;
    grille.classList.remove('ag123-en-cours');
    var b = g.bloc;
    if (reduit) { b.style.transform = ''; b.classList.remove('ag123-glisse'); return; }
    b.classList.add('ag123-retour');
    b.style.transform = '';
    window.setTimeout(function () { b.classList.remove('ag123-retour', 'ag123-glisse'); }, 400);
  }
  function fin(ev, annule) {
    if (!geste || (ev && ev.pointerId !== geste.pointeur)) return;
    var g = geste; geste = null;
    if (!g.actif) return;                                   // simple clic : l'éditeur s'ouvre comme avant
    justeGlisse = true; window.setTimeout(function () { justeGlisse = false; }, 0);
    try { g.bloc.releasePointerCapture(g.pointeur); } catch (err) { /* déjà relâché */ }
    if (annule || !g.cible) { retour(g); dire(annule ? 'Déplacement annulé.' : 'Déposez l’événement sur un créneau de la grille.'); return; }
    var jour = g.cible.getAttribute('data-jour'), minute = Number(g.cible.getAttribute('data-minute'));
    // calage visuel sur la case visée, pendant l'enregistrement
    var rb = g.bloc.getBoundingClientRect(), rc = g.cible.getBoundingClientRect();
    var tx = (parseFloat((/translate\(([-\d.]+)px/.exec(g.bloc.style.transform) || [])[1]) || 0) + (rc.left - rb.left);
    var ty = (parseFloat((/,\s*([-\d.]+)px\)/.exec(g.bloc.style.transform) || [])[1]) || 0) + (rc.top - rb.top);
    g.bloc.classList.add('ag123-cale'); g.bloc.style.transform = 'translate(' + tx + 'px,' + ty + 'px)';
    g.cible.classList.remove('ag123-cible'); grille.classList.remove('ag123-en-cours');
    g.bloc.setAttribute('aria-busy', 'true');
    dire('Déplacement en cours d’enregistrement…');
    appel('/evenement?id=' + encodeURIComponent(g.id)).then(function (d) {
      if (!d.modifiable) throw new Error('Cet événement est en lecture seule ici.');
      if (d.all_day) throw new Error('Une journée entière se déplace depuis son éditeur.');
      var a = versMinutes(d.debut_local), b = versMinutes(d.fin_local);
      var debut = versMinutes(jour + 'T00:00') + minute;
      if (isNaN(a) || isNaN(b) || isNaN(debut)) throw new Error('Horaire illisible : ouvrez l’éditeur.');
      if (debut === a) return { inchange: true };
      return appel('/evenements/modifier', { cle: cle(), id: d.id, version: d.version || '', titre: d.title || '', lieu: d.location || '', notes: d.description || '',
                                            dossier: d.matter || '', debut: versLocal(debut), fin: versLocal(debut + (b - a)), zone: donnees.zone });
    }).then(function (r) {
      if (r && r.inchange) { retour(g); dire('Même créneau : rien n’a changé.'); return; }
      dire((r && r.message) || 'Événement déplacé.');
      try { window.sessionStorage.setItem('ag97-focus', g.id); } catch (err) { /* sans stockage */ }
      window.setTimeout(function () { window.location.reload(); }, r && r.__status === 202 ? 1500 : 250);
    }).catch(function (e) {
      g.bloc.removeAttribute('aria-busy'); g.bloc.classList.remove('ag123-cale');
      retour(g); dire(e.message || 'Déplacement refusé.', true);
    });
  }
  grille.addEventListener('pointerup', function (ev) { fin(ev, false); });
  grille.addEventListener('pointercancel', function (ev) { fin(ev, true); });
  document.addEventListener('keydown', function (ev) { if (ev.key === 'Escape' && geste && geste.actif) { ev.preventDefault(); fin({ pointerId: geste.pointeur }, true); } });
  // après un glissement, le clic qui suit n'ouvre pas l'éditeur (capture : avant l'écouteur du bloc)
  grille.addEventListener('click', function (ev) { if (justeGlisse) { ev.stopPropagation(); ev.preventDefault(); } }, true);
  grille.setAttribute('data-ag123-glisser', '1');
})();
