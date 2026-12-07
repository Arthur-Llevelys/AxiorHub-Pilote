/* AxiorHub 5.6.118 (lot P) — outil commun « Convertir » et archives ZIP à analyser.
   - Paramètres › Documents et procédure « Conversions de formats » : Installer Pandoc / Retirer Pandoc (administrateur ; le serveur refait
     le contrôle du rôle, de la politique et du registre des prestataires) ; suivi du téléchargement relu par le serveur.
   - Explorateur de fichiers, « Analyser l'archive » : demande mise en file (travail de fond), puis fenêtre qui suit l'analyse et liste
     chaque fichier sous son origine (« archive › dossier › fichier ») : lu, non lu (motif), doublon, archive ouverte ; textes à vérifier.
   Texte inséré par textContent seulement ; aucune donnée gardée dans le navigateur. */
(function (root) {
  'use strict';
  if (root.AX118P) { return; }

  function meta(nom) { var m = document.querySelector('meta[name="' + nom + '"]'); return m ? m.getAttribute('content') || '' : ''; }
  function el(tag, attrs, texte) {
    var n = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) { if (attrs[k] !== null && attrs[k] !== undefined && attrs[k] !== false) { n.setAttribute(k, attrs[k]); } });
    if (texte !== undefined && texte !== null) { n.textContent = texte; }
    return n;
  }
  function cle() {
    var a = new Uint8Array(12); (root.crypto || root.msCrypto).getRandomValues(a);
    return 'p118-' + Array.prototype.map.call(a, function (x) { return ('0' + x.toString(16)).slice(-2); }).join('');
  }
  function poster(url, donnees) {
    return fetch(url, { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': meta('axiorhub-csrf') },
      body: JSON.stringify(donnees || {}) }).then(function (r) { return r.json().then(function (j) { return { ok: r.ok, j: j }; }, function () { return { ok: false, j: {} }; }); });
  }
  function lire(url) {
    return fetch(url, { credentials: 'same-origin', headers: { 'Accept': 'application/json' } })
      .then(function (r) { return r.json().then(function (j) { return { ok: r.ok, j: j }; }, function () { return { ok: false, j: {} }; }); });
  }
  function taille(o) {
    o = Number(o) || 0;
    if (o < 1024) { return o + ' o'; }
    if (o < 1048576) { return Math.round(o / 1024) + ' Ko'; }
    return (Math.round(o / 104857.6) / 10).toString().replace('.', ',') + ' Mo';
  }

  /* ------------------------------------------------------------------ Paramètres : Pandoc */
  function brancherPandoc(section) {
    if (!section || section.dataset.p118Pret) { return; }
    section.dataset.p118Pret = '1';
    var api = section.getAttribute('data-p118-api'), etat = section.querySelector('.p118-etat');
    function dire(t) { if (etat) { etat.textContent = t; } }
    function suivre(n) {
      lire(api + 'etat').then(function (r) {
        var t = r.ok && r.j.pandoc ? (r.j.pandoc.travail || {}) : {};
        if (t.etat === 'termine') { dire('Pandoc installé. La page va se recharger.'); setTimeout(function () { root.location.reload(); }, 900); return; }
        if (t.etat === 'echec') { dire('Téléchargement non abouti : ' + String(t.erreur || '').replace(/_/g, ' ') + '. Rien n’a été installé.'); return; }
        if (n < 400) { setTimeout(function () { suivre(n + 1); }, 3000); }
      });
    }
    section.addEventListener('click', function (ev) {
      var b = ev.target.closest('[data-p118-pandoc]');
      if (!b) { return; }
      var action = b.getAttribute('data-p118-pandoc');
      if (action === 'retirer' && !root.confirm('Retirer Pandoc de cette machine ? Les conversions entre Word, ODT, Markdown, HTML et RTF ne seront plus proposées.')) { return; }
      b.disabled = true;
      dire(action === 'installer' ? 'Demande envoyée…' : 'Retrait…');
      poster(api + 'pandoc/' + action, {}).then(function (r) {
        dire(r.j.message || (r.ok ? 'Fait.' : 'Demande refusée.'));
        if (!r.ok) { b.disabled = false; return; }
        if (action === 'installer') { suivre(0); } else { setTimeout(function () { root.location.reload(); }, 900); }
      }, function () { b.disabled = false; dire('Connexion interrompue : la demande a peut-être été reçue. Actualisez avant de recommencer.'); });
    });
  }

  /* ------------------------------------------------------------------ Explorateur : analyse d'une archive */
  function fenetre(titre) {
    var d = el('dialog', { 'class': 'p118-fenetre', 'aria-labelledby': 'p118-titre' });
    var corps = el('div', { 'class': 'p118-fenetre-corps' });
    corps.appendChild(el('h2', { id: 'p118-titre' }, titre));
    var statut = el('p', { 'class': 'p118-resume', role: 'status', 'aria-live': 'polite' }, 'Analyse demandée…');
    var notes = el('div', { 'class': 'p118-notes' });
    var aide = el('p', { 'class': 'p118-detail' }, 'Les fichiers sont extraits dans un nouveau dossier à côté de l’archive, puis lus un par un. Aucun programme ni macro n’est lancé.');
    var liste = el('ul', { 'class': 'p118-liste', 'aria-label': 'Fichiers de l’archive' });
    var pied = el('div', { 'class': 'p118-fenetre-pied' });
    var fermer = el('button', { type: 'button', 'class': 'ax-btn' }, 'Fermer');
    pied.appendChild(fermer);
    corps.appendChild(statut); corps.appendChild(notes); corps.appendChild(aide); corps.appendChild(liste); corps.appendChild(pied);
    d.appendChild(corps);
    document.body.appendChild(d);
    return { d: d, statut: statut, notes: notes, liste: liste, aide: aide, fermer: fermer };
  }

  function rendre(f, v) {
    f.statut.textContent = v.message || '';
    while (f.notes.firstChild) { f.notes.removeChild(f.notes.firstChild); }
    (v.notes || []).forEach(function (t) { f.notes.appendChild(el('p', { 'class': 'p118-detail' }, t)); });
    if (v.destination && v.fini) { f.aide.textContent = 'Fichiers extraits dans « ' + String(v.destination).split('/').pop() + ' », à côté de l’archive (rien n’a été remplacé).'; }
    while (f.liste.firstChild) { f.liste.removeChild(f.liste.firstChild); }
    (v.fichiers || []).forEach(function (x) {
      var li = el('li', { 'data-etat': x.etat });
      li.appendChild(el('span', { 'class': 'p118-origine' }, x.origine));
      var detail = x.etat_libelle + ' · ' + taille(x.taille);
      if (x.etat === 'lu') { detail += ' · ' + (x.caracteres || 0) + ' caractères' + (x.lecteur === 'markitdown' ? ' (MarkItDown)' : x.lecteur === 'ocr' ? ' (reconnaissance de caractères)' : ''); }
      else if (x.motif_libelle) { detail += ' · ' + x.motif_libelle; }
      li.appendChild(el('span', { 'class': 'p118-detail' }, detail));
      if (x.alerte) { li.appendChild(el('span', { 'class': 'p118-alerte' }, 'À vérifier : ce texte contient des instructions adressées à une IA (elles ne seront jamais suivies).')); }
      f.liste.appendChild(li);
    });
  }

  function analyserArchive(api, source, chemin, apres) {
    if (!api) { return; }
    var f = fenetre('Analyse de l’archive « ' + String(chemin).split('/').pop() + ' »');
    var fini = false;
    f.fermer.addEventListener('click', function () { f.d.close(); });
    f.d.addEventListener('close', function () { f.d.remove(); if (fini && apres) { apres(); } });
    if (f.d.showModal) { f.d.showModal(); } else { f.d.setAttribute('open', ''); }
    f.fermer.focus();
    function suivre(id, n) {
      lire(api + 'etat?id=' + encodeURIComponent(id)).then(function (r) {
        if (!r.ok) { f.statut.textContent = r.j.message || 'Analyse introuvable.'; return; }
        rendre(f, r.j);
        if (r.j.fini) { fini = true; return; }
        if (n < 600) { setTimeout(function () { suivre(id, n + 1); }, 1500); }
      }, function () { f.statut.textContent = 'Connexion interrompue : rouvrez l’analyse plus tard.'; });
    }
    poster(api + 'analyser', { s: source, p: chemin, cle: cle() }).then(function (r) {
      if (!r.ok) { f.statut.textContent = r.j.message || 'Analyse refusée.'; return; }
      rendre(f, r.j);
      if (r.j.fini) { fini = true; } else { suivre(r.j.id, 0); }
    }, function () { f.statut.textContent = 'Connexion interrompue : la demande a peut-être été reçue.'; });
  }

  root.AX118P = { analyserArchive: analyserArchive };
  function demarrer() { brancherPandoc(document.getElementById('p118-conversions')); }
  if (document.readyState === 'loading') { document.addEventListener('DOMContentLoaded', demarrer); } else { demarrer(); }
}(window));
