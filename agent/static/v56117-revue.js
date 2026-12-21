/* AxiorHub 5.6.117 (lot B) — revue des documents (sous-vue « Revue » des fichiers) et lecteur des citations.
   1. Un lien de citation (a[data-c117-citation]) ouvre le passage dans le volet d'aperçu du dossier (#d79-preview) : texte de la version citée
      autour du passage, passage surligné (HTML échappé par le serveur), page du PDF à afficher dans le lecteur intégré, « Citation retrouvée »
      (contrôle mécanique) distinct de « Argument validé par l'avocat ». Ctrl/Cmd+clic garde le comportement du navigateur.
   2. Un remplissage en cours (p[data-r117-suivi]) est suivi toutes les 3 s ; la page se recharge quand il est terminé.
   Les formulaires (jeu, questions, remplir, corriger) restent ceux de v5697-dossiers.js (JSON, CSRF, clé d'idempotence). Aucun appel au modèle. */
(function () {
  'use strict';
  if (window.axh56117Revue) return;
  window.axh56117Revue = true;
  var meta = function (n) { var m = document.querySelector('meta[name="' + n + '"]'); return m ? m.getAttribute('content') || '' : ''; };
  var prefix = meta('axiorhub-prefix'), csrf = meta('axiorhub-csrf');

  function el(tag, cls, texte) { var n = document.createElement(tag); if (cls) n.className = cls; if (texte !== undefined) n.textContent = texte; return n; }
  function cle() {
    var a = new Uint8Array(16); window.crypto.getRandomValues(a);
    return 'c117-' + Array.prototype.map.call(a, function (b) { return ('0' + b.toString(16)).slice(-2); }).join('');
  }
  function lire(route) {
    return fetch(prefix + '/api440/' + route, { credentials: 'same-origin' }).then(function (r) {
      return r.json().then(function (v) { if (!r.ok || v.error) throw new Error(v.message || 'Lecture impossible.'); return v; });
    });
  }
  function envoyer(route, corps) {
    return fetch(prefix + '/api440/' + route, { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf },
                                                 body: JSON.stringify(corps) }).then(function (r) {
      return r.json().then(function (v) { if (!r.ok || v.error) throw new Error(v.message || 'Le serveur a refusé la demande : rien n’a été enregistré.'); return v; });
    });
  }

  /* ------------------------------------------------------------------------------------------- 1. lecteur des citations */
  function volet() {
    var pane = document.getElementById('d79-preview');
    if (!pane) return null;
    return { pane: pane, titre: pane.querySelector('[data-d79-title]'), corps: pane.querySelector('[data-d79-body]'), note: pane.querySelector('[data-d79-note]'),
             ouvrir: pane.querySelector('[data-d79-open]'), dl: pane.querySelector('[data-d79-dl]'), layout: document.querySelector('.d79-layout') };
  }
  function montrer(v) {
    v.pane.hidden = false;
    if (v.layout) v.layout.classList.add('d79-with-preview');
    document.documentElement.classList.add('d79-preview-open');
    [v.pane.querySelector('[data-d79-wordcraft]'), v.pane.querySelector('[data-d79-traitement]'), v.pane.querySelector('[data-d79-craft]'), v.ouvrir]
      .forEach(function (a) { if (a) { a.hidden = true; a.removeAttribute('href'); } });
  }
  function formulaireValidation(v, d, res) {
    var form = el('form', 'c117-valider'), lab = el('label', 'c117-champ', 'Argument que ce passage soutient');
    var zone = el('textarea'); zone.name = 'argument'; zone.rows = 2; zone.maxLength = 1000; zone.required = true;
    var bouton = el('button', 'ax-btn', 'Valider l’argument'); bouton.type = 'submit';
    var statut = el('span', 'd97-statut'); statut.setAttribute('role', 'status'); statut.setAttribute('aria-live', 'polite');
    lab.append(zone); form.append(lab, bouton, statut);
    form.addEventListener('submit', function (ev) {
      ev.preventDefault();
      if (!zone.value.trim()) { statut.textContent = 'Indiquez l’argument que ce passage soutient.'; zone.focus(); return; }
      bouton.disabled = true; statut.textContent = 'Envoi en cours…';
      envoyer('m56117/citations/valider', { d: d, citation: res.citation, argument: zone.value, cle: form.getAttribute('data-cle') }).then(function (r) {
        statut.textContent = r.message || 'Argument validé.';
        form.replaceWith(el('p', 'c117-valide', 'Argument validé par l’avocat : ' + zone.value.trim()));
      }).catch(function (err) { statut.textContent = err.message; bouton.disabled = false; });
    });
    form.setAttribute('data-cle', cle());
    return form;
  }
  function afficher(v, d, res) {
    v.corps.replaceChildren();
    v.titre.textContent = res.nom || '';
    v.note.textContent = res.note || ''; v.note.hidden = !res.note;
    if (v.dl) v.dl.href = prefix + '/dossier/fichier?matter=' + encodeURIComponent(d) + '&path=' + encodeURIComponent(res.document) + '&dl=1';
    var tete = el('div', 'c117-tete');
    tete.append(el('p', 'c117-etat c117-e-' + (res.etat === 'retrouvee' ? 'retrouvee' : 'a_verifier') +
      (/^[a-z_]+$/.test(res.palier || '') ? ' c117-p-' + res.palier : ''), res.libelle || ''));   // 5.6.128 (P1) : palier de la citation
    if (res.validation) tete.append(el('p', 'c117-validation c117-v-' + res.validation.etat, res.validation.libelle + (res.validation.argument ? ' : ' + res.validation.argument : '')));
    tete.append(el('p', 'c117-aide ax-muted', res.aide || ''));
    v.corps.append(tete);
    if (res.html) { var art = el('article', 'c117-passage d79-docview'); art.innerHTML = res.html; v.corps.append(art); }   // HTML échappé par le serveur
    if (res.kind === 'pdf' && res.fichier_url) {
      var page = res.page || 1, zone = el('div', 'c117-pdf');
      var b = el('button', 'ax-btn ghost', 'Afficher la page ' + page + ' du PDF'); b.type = 'button';
      b.addEventListener('click', function () {
        b.remove();
        var donnees = { url: res.fichier_url, title: res.nom };
        if (!(window.ax82Pdf && window.ax82Pdf(zone, donnees, page))) {
          var cadre = el('iframe', 'd79-frame'); cadre.src = res.fichier_url + '#page=' + page; cadre.title = 'Aperçu : ' + (res.nom || ''); zone.append(cadre);
        }
      });
      zone.append(b); v.corps.append(zone);
    }
    if (res.peut_valider && res.etat === 'retrouvee' && !(res.validation && res.validation.etat === 'validee')) v.corps.append(formulaireValidation(v, d, res));
    var mark = v.corps.querySelector('#c117-passage');
    if (mark) { mark.scrollIntoView({ block: 'center' }); mark.focus({ preventScroll: true }); }
  }
  document.addEventListener('click', function (ev) {
    var a = ev.target.closest && ev.target.closest('a[data-c117-citation]');
    if (!a || ev.button !== 0 || ev.ctrlKey || ev.metaKey || ev.shiftKey || ev.altKey) return;
    var v = volet();
    if (!v) return;                                       // hors de la page Dossier : le lien ouvre le document
    ev.preventDefault(); ev.stopPropagation();            // avant le gestionnaire de l'aperçu (v5679.js) : c'est le passage qui s'ouvre
    var d = a.getAttribute('data-c117-d') || '';
    montrer(v);
    v.titre.textContent = 'Passage cité';
    v.note.hidden = true;
    v.corps.replaceChildren(el('p', 'ax-muted', 'Chargement du passage…'));
    lire('m56117/citations/passage?d=' + encodeURIComponent(d) + '&c=' + encodeURIComponent(a.getAttribute('data-c117-citation') || '{}'))
      .then(function (res) { afficher(v, d, res); })
      .catch(function (err) { v.corps.replaceChildren(el('p', 'd79-warn', err.message)); });
  }, true);

  /* ------------------------------------------------------------------------------------------- 2. suivi du remplissage */
  function suivre() {
    var s = document.querySelector('[data-r117-suivi]');
    if (!s) return;
    var tours = 0, route = 'm56117/revue/demande?d=' + encodeURIComponent(s.getAttribute('data-r117-d') || '') + '&id=' + encodeURIComponent(s.getAttribute('data-r117-suivi'));
    var minuteur = setInterval(function () {
      tours += 1;
      if (tours > 400) { clearInterval(minuteur); return; }   // vingt minutes : la page reste consultable, l'avancement se relit au rechargement
      lire(route).then(function (v) {
        if (v.etat === 'en_cours') s.textContent = 'Remplissage en cours : ' + v.faits + ' document(s) sur ' + v.documents + '.';
        if (v.etat === 'fait' || v.etat === 'bloque' || v.etat === 'echec') {
          clearInterval(minuteur);
          s.textContent = (v.etat === 'fait' ? 'Remplissage terminé : ' : 'Remplissage arrêté : ') + (v.motif || '') + ' Mise à jour de la revue…';
          setTimeout(function () { window.location.reload(); }, 600);
        }
      }).catch(function () { /* coupure passagère : nouvel essai au prochain tour */ });
    }, 3000);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', suivre); else suivre();

  /* ------------------------------------------------------------------------------------------- 5.6.126 (lot RT) : exports et filtres */
  document.addEventListener('click', function (ev) {
    var b = ev.target.closest && ev.target.closest('[data-r126-export]');
    if (!b) return;
    var sec = b.closest('[data-r117-d]'); if (!sec) return;
    ev.preventDefault(); b.disabled = true;
    lire('m56117/revue/export?d=' + encodeURIComponent(sec.getAttribute('data-r117-d')) + '&format=' + encodeURIComponent(b.getAttribute('data-r126-export')))
      .then(function (v) {
        var d = v.download, octets = atob(d.base64), t = new Uint8Array(octets.length);
        for (var i = 0; i < octets.length; i++) t[i] = octets.charCodeAt(i);
        var url = URL.createObjectURL(new Blob([t], { type: d.mime })), a = el('a');
        a.href = url; a.download = d.filename; document.body.appendChild(a); a.click(); a.remove();
        setTimeout(function () { URL.revokeObjectURL(url); }, 2000);
      }).catch(function (e) { window.alert(e.message); }).then(function () { b.disabled = false; });
  });
  function filtrer(sec) {
    var etat = (sec.querySelector('[data-r126-filtre="etat"]') || {}).value || '';
    var q = (sec.querySelector('[data-r126-filtre="question"]') || {}).value || '';
    var mot = ((sec.querySelector('[data-r126-filtre="mot"]') || {}).value || '').trim().toLowerCase();
    var lignes = sec.querySelectorAll('.r117-table tbody tr'), vues = 0;
    Array.prototype.forEach.call(lignes, function (tr) {
      var cels = Array.prototype.slice.call(tr.querySelectorAll('td')).slice(1);   // la première cellule est l'état de lecture
      var cibles = q === '' ? cels : [cels[parseInt(q, 10)]].filter(Boolean);
      var ok = cibles.some(function (td) {
        var e = td.querySelector('.r117-etat'), cl = e ? e.className : '';
        return (!etat || cl.indexOf('r117-e-' + etat) >= 0) && (!mot || td.textContent.toLowerCase().indexOf(mot) >= 0);
      }) || (!etat && !mot);
      tr.hidden = !ok; if (ok) vues++;
    });
    var c = sec.querySelector('[data-r126-compte]'); if (c) c.textContent = vues + ' pièce(s) sur ' + lignes.length;
  }
  document.addEventListener('input', function (ev) {
    var f = ev.target.closest && ev.target.closest('[data-r126-filtre]');
    if (f) filtrer(f.closest('[data-r117-d]'));
  });
  document.addEventListener('change', function (ev) {
    var f = ev.target.closest && ev.target.closest('[data-r126-filtre]');
    if (f) filtrer(f.closest('[data-r117-d]'));
  });
})();
