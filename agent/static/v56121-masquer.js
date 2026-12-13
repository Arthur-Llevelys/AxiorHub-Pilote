/* AxiorHub 5.6.121 (lot MP) — page « Masquer une pièce » (Toutes les fonctions).
   - Masquer : pièce déposée (Word, Excel, PDF, PNG, JPEG, texte) ou texte collé → analyse sur le serveur du cabinet → relecture élément par
     élément (accepter, refuser, changer la catégorie, ajouter à la main), aperçu surligné → copie masquée téléchargée ; la table de
     correspondance est rangée au dossier (chiffrée) et exportable.
   - Remettre les noms : Word renvoyé par un outil extérieur + table du dossier → document avec les vrais noms ; marqueurs inconnus ou
     modifiés signalés, jamais devinés.
   Rien n'est gardé dans le navigateur au-delà de la page ; textes insérés par textContent uniquement. */
(function () {
  'use strict';
  var racine = document.querySelector('[data-mp121]');
  if (!racine) return;
  var meta = function (n) { var m = document.querySelector('meta[name="' + n + '"]'); return m ? m.content : ''; };
  var prefix = meta('axiorhub-prefix') || '', csrf = meta('axiorhub-csrf') || '';
  var API = prefix + '/api440/m56121/masquer/';
  var statut = racine.querySelector('[data-mp121-statut]');
  var zoneM = racine.querySelector('[data-mp121-zone="masquer"]'), zoneR = racine.querySelector('[data-mp121-zone="remettre"]');
  var etat = null, piece = null, analyse = null;

  function el(tag, texte, cls) { var n = document.createElement(tag); if (texte !== undefined && texte !== null) n.textContent = texte; if (cls) n.className = cls; return n; }
  function bouton(texte, cls) { var b = el('button', texte, cls || 'ax-btn'); b.type = 'button'; return b; }
  function dire(t) { statut.textContent = t || ''; }
  function erreur(d) { var e = new Error(d.message || 'Demande refusée.'); e.code = d.error; return e; }
  function lire(route) {
    return fetch(API + route, { credentials: 'same-origin', headers: { Accept: 'application/json' } })
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (d) { if (!r.ok) throw erreur(d); return d; }); });
  }
  function poster(route, corps) {
    return fetch(API + route, { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }, body: JSON.stringify(corps) })
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (d) { if (!r.ok) throw erreur(d); return d; }); });
  }
  function base64(tampon) { var o = new Uint8Array(tampon), s = '', pas = 0x8000; for (var i = 0; i < o.length; i += pas) s += String.fromCharCode.apply(null, o.subarray(i, i + pas)); return btoa(s); }
  function lienFichier(nom, type, b64, attribut) {
    var bin = atob(b64), o = new Uint8Array(bin.length);
    for (var i = 0; i < bin.length; i++) o[i] = bin.charCodeAt(i);
    var a = el('a', 'Télécharger « ' + nom + ' »', 'ax-btn');
    a.href = URL.createObjectURL(new Blob([o], { type: type })); a.download = nom; a.setAttribute(attribut, '');
    return a;
  }
  function choixDossier(libelle, attribut) {
    var l = el('label', libelle), s = el('select'); s.setAttribute(attribut, '');
    s.append(new Option('Sans dossier', ''));
    (etat.dossiers || []).forEach(function (d) { s.append(new Option(d.nom, d.id)); });
    l.append(s); return { label: l, select: s };
  }

  /* ------------------------------------------------------------------ onglets */
  racine.querySelectorAll('[data-mp121-onglet]').forEach(function (b) {
    b.addEventListener('click', function () {
      var v = b.getAttribute('data-mp121-onglet');
      racine.querySelectorAll('[data-mp121-onglet]').forEach(function (x) { var actif = x === b; x.setAttribute('aria-selected', actif ? 'true' : 'false'); x.className = actif ? 'ax-btn' : 'ax-btn ghost'; });
      zoneM.hidden = v !== 'masquer'; zoneR.hidden = v !== 'remettre';
      if (v === 'remettre') chargerTables();
      dire('');
    });
  });

  /* ------------------------------------------------------------------ 1. masquer une pièce */
  var champs = {};
  function formulaire() {
    var f = el('form', null, 'mp121-form'); f.noValidate = true; f.setAttribute('data-mp121-form', '');
    var lf = el('label', 'Pièce (Word, Excel, PDF, image PNG ou JPEG, texte)'), fichier = el('input'); fichier.type = 'file';
    fichier.accept = '.docx,.xlsx,.pdf,.png,.jpg,.jpeg,.txt,.md,.csv'; fichier.setAttribute('data-mp121-fichier', ''); lf.append(fichier);
    var lt = el('label', 'Ou collez du texte'), texte = el('textarea'); texte.rows = 5; texte.maxLength = 400000; texte.setAttribute('data-mp121-texte', ''); texte.setAttribute('data-no-dictation', ''); lt.append(texte);
    var lp = el('label', 'Pays ou langue des identifiants'), pays = el('select'); pays.setAttribute('data-mp121-pays', '');
    (etat.pays || []).forEach(function (p) { pays.append(new Option(p.nom + ' — ' + p.identifiants, p.id, false, p.id === 'FR+CA')); });
    lp.append(pays);
    var note = el('p', 'Les identifiants français et québécois sont toujours tous recherchés ; ce choix indique ceux que vous attendez dans la pièce.', 'mp121-note');
    var dossier = choixDossier('Dossier où ranger la table de correspondance', 'data-mp121-dossier');
    var sup = el('fieldset', null, 'mp121-cases'); sup.append(el('legend', 'Catégories supplémentaires'));
    (etat.supplementaires || []).forEach(function (c) { var l = el('label', null, 'mp121-case'), i = el('input'); i.type = 'checkbox'; i.value = c.id; i.setAttribute('data-mp121-categorie', c.id); l.append(i, el('span', ' ' + c.nom)); sup.append(l); });
    var go = bouton('Analyser la pièce'); go.type = 'submit'; go.setAttribute('data-mp121-analyser', '');
    f.append(lf, lt, lp, note, dossier.label, sup, go);
    champs = { fichier: fichier, texte: texte, pays: pays, dossier: dossier.select, sup: sup, go: go };
    f.addEventListener('submit', function (ev) { ev.preventDefault(); analyser(); });
    return f;
  }
  function listesHtml() {
    var d = el('details', null, 'mp121-listes'); d.setAttribute('data-mp121-listes', '');
    d.append(el('summary', 'Listes du cabinet : dictionnaire (toujours masqué) et exceptions (jamais masquées)'));
    var f = el('form', null, 'mp121-form'); f.noValidate = true;
    var ld = el('label', 'Dictionnaire du cabinet — une entrée par ligne, « texte ; catégorie » (catégorie facultative : Personne par défaut)'), dico = el('textarea');
    dico.rows = 4; dico.name = 'dictionnaire'; dico.value = etat.listes.dictionnaire; dico.setAttribute('data-no-dictation', ''); ld.append(dico);
    var le = el('label', 'Exceptions — jamais masquées (nom du cabinet, juridictions…), une par ligne'), exc = el('textarea');
    exc.rows = 4; exc.name = 'exceptions'; exc.value = etat.listes.exceptions; exc.setAttribute('data-no-dictation', ''); le.append(exc);
    f.append(ld, le);
    if (etat.peut_regler_listes) {
      var b = bouton('Enregistrer les listes'); b.type = 'submit'; f.append(b);
      f.addEventListener('submit', function (ev) {
        ev.preventDefault(); b.disabled = true;
        poster('listes', { dictionnaire: dico.value, exceptions: exc.value }).then(function (r) { dire(r.message); })
          .catch(function (e) { dire(e.message); }).then(function () { b.disabled = false; });
      });
    } else { dico.readOnly = true; exc.readOnly = true; }
    d.append(f);
    return d;
  }
  function detecteursHtml() {
    var d = el('details', null, 'mp121-detecteurs'); d.setAttribute('data-mp121-detecteurs', '');
    d.append(el('summary', 'Détecteur local supplémentaire'));
    (etat.detecteurs || []).forEach(function (x) {
      var p = el('p'); p.append(el('strong', x.libelle + ' — ' + (x.installe ? 'installé' : 'non installé') + ', désactivé. '), el('span', x.message)); d.append(p);
    });
    return d;
  }
  function lirePiece() {
    var f = champs.fichier.files && champs.fichier.files[0];
    if (!f) {
      if (!champs.texte.value.trim()) return Promise.reject(new Error('Déposez une pièce ou collez du texte.'));
      return Promise.resolve({ texte: champs.texte.value });
    }
    if (f.size > 14000000) return Promise.reject(new Error('La pièce dépasse 14 Mo : découpez-la ou réduisez-la.'));
    return f.arrayBuffer().then(function (t) { return { nom: f.name, fichier: base64(t) }; });
  }
  function categoriesChoisies() { return Array.prototype.map.call(champs.sup.querySelectorAll('input:checked'), function (i) { return i.value; }); }
  var relecture = null;
  function analyser() {
    champs.go.disabled = true; dire('Analyse sur le serveur du cabinet…');
    if (relecture) { relecture.remove(); relecture = null; }
    lirePiece().then(function (p) {
      piece = p;
      return poster('analyser', Object.assign({ pays: champs.pays.value, categories: categoriesChoisies() }, p));
    }).then(function (r) { analyse = r; afficherRelecture(r); dire(r.elements.length + ' élément(s) proposé(s) : relisez-les, puis produisez la copie.'); })
      .catch(function (e) { dire(e.message); }).then(function () { champs.go.disabled = false; });
  }
  function ligneElement(x, tbody) {
    var tr = el('tr'); tr.setAttribute('data-mp121-element', x.id);
    var c1 = el('td'), ok = el('input'); ok.type = 'checkbox'; ok.checked = true; ok.setAttribute('aria-label', 'Masquer « ' + x.texte + ' »'); ok.setAttribute('data-mp121-accepter', ''); c1.append(ok);
    var c2 = el('td', x.texte, 'mp121-valeur');
    var c3 = el('td'), cat = el('select'); cat.setAttribute('aria-label', 'Catégorie de « ' + x.texte + ' »');
    (etat.categories || []).forEach(function (c) { cat.append(new Option(c.nom, c.id, false, c.id === x.categorie)); }); c3.append(cat);
    var c4 = el('td', String(x.occurrences || 0)), c5 = el('td', ({ detecte: 'Détecté', dictionnaire: 'Dictionnaire du cabinet', categorie: 'Catégorie choisie', manuel: 'Ajouté à la main' })[x.origine] || x.origine);
    tr.append(c1, c2, c3, c4, c5); tbody.append(tr);
    ok.addEventListener('change', function () { tr.classList.toggle('mp121-refuse', !ok.checked); marquerApercu(x.id, ok.checked); });
    return tr;
  }
  function marquerApercu(id, garde) {
    if (!relecture) return;
    relecture.querySelectorAll('[data-mp121-surligne="' + id + '"]').forEach(function (s) { s.classList.toggle('mp121-refuse', !garde); });
  }
  function afficherRelecture(r) {
    relecture = el('section', null, 'mp121-relecture'); relecture.setAttribute('data-mp121-relecture', '');
    relecture.append(el('h2', 'Relecture : ' + r.nom));
    var avert = el('p', r.avertissement, 'mp121-avertissement'); avert.setAttribute('role', 'note'); relecture.append(avert);
    var actions = el('div', null, 'mp121-actions'), tout = bouton('Tout accepter', 'ax-btn ghost'), rien = bouton('Tout refuser', 'ax-btn ghost');
    actions.append(tout, rien); relecture.append(actions);
    var tableau = el('table', null, 'mp121-elements'), tete = el('thead'), hr = el('tr');
    ['Masquer', 'Élément', 'Catégorie', 'Occurrences', 'Origine'].forEach(function (t) { var th = el('th', t); th.scope = 'col'; hr.append(th); });
    tete.append(hr); var tbody = el('tbody'); tableau.append(tete, tbody);
    r.elements.forEach(function (x) { ligneElement(x, tbody); });
    var cadre = el('div', null, 'mp121-tableau'); cadre.append(tableau); relecture.append(cadre);
    tout.addEventListener('click', function () { tbody.querySelectorAll('[data-mp121-accepter]').forEach(function (c) { if (!c.checked) c.click(); }); });
    rien.addEventListener('click', function () { tbody.querySelectorAll('[data-mp121-accepter]').forEach(function (c) { if (c.checked) c.click(); }); });
    // ajout à la main
    var ajout = el('form', null, 'mp121-ajout'); ajout.noValidate = true;
    var la = el('label', 'Ajouter un élément à masquer'), ta = el('input'); ta.maxLength = 200; ta.setAttribute('data-mp121-ajout-texte', ''); la.append(ta);
    var lc = el('label', 'Catégorie'), ca = el('select'); ca.setAttribute('data-mp121-ajout-categorie', '');
    (etat.categories || []).forEach(function (c) { ca.append(new Option(c.nom, c.id)); }); lc.append(ca);
    var ba = bouton('Ajouter', 'ax-btn ghost'); ba.type = 'submit'; ba.setAttribute('data-mp121-ajouter', '');
    ajout.append(la, lc, ba); relecture.append(ajout);
    ajout.addEventListener('submit', function (ev) {
      ev.preventDefault();
      var v = ta.value.trim();
      if (v.length < 2) { dire('Élément invalide : 2 à 200 caractères.'); return; }
      ligneElement({ id: 'm' + Date.now(), texte: v, categorie: ca.value, occurrences: '—', origine: 'manuel' }, tbody);
      ta.value = ''; dire('« ' + v + ' » sera masqué.');
    });
    // aperçu surligné
    relecture.append(el('h3', 'Aperçu du texte lu'));
    var apercu = el('div', null, 'mp121-apercu'); apercu.setAttribute('data-mp121-apercu', ''); apercu.tabIndex = 0;
    (r.segments || []).forEach(function (s) {
      if (s[1]) { var m = el('mark', s[0]); m.setAttribute('data-mp121-surligne', s[1]); apercu.append(m); } else { apercu.append(document.createTextNode(s[0])); }
    });
    relecture.append(apercu);
    var go = bouton('Produire la copie masquée'); go.setAttribute('data-mp121-produire', '');
    var resultat = el('div', null, 'mp121-resultat'); resultat.setAttribute('data-mp121-resultat', ''); resultat.setAttribute('aria-live', 'polite');
    relecture.append(go, resultat);
    go.addEventListener('click', function () { produire(tbody, go, resultat); });
    zoneM.append(relecture);
    relecture.querySelector('h2').scrollIntoView({ block: 'nearest' });
  }
  function produire(tbody, go, resultat) {
    var elements = [];
    tbody.querySelectorAll('tr[data-mp121-element]').forEach(function (tr) {
      if (tr.querySelector('[data-mp121-accepter]').checked) elements.push({ texte: tr.querySelector('.mp121-valeur').textContent, categorie: tr.querySelector('select').value });
    });
    go.disabled = true; resultat.textContent = ''; dire('Préparation de la copie masquée…');
    poster('produire', Object.assign({ elements: elements, dossier: champs.dossier.value }, piece)).then(function (r) {
      resultat.append(el('p', r.message));
      var a = el('p', r.avertissement, 'mp121-avertissement'); a.setAttribute('role', 'note'); resultat.append(a);
      (r.avertissements || []).forEach(function (t) { resultat.append(el('p', t, 'mp121-note')); });
      var liens = el('p', null, 'mp121-actions');
      liens.append(lienFichier(r.nom, r.type, r.fichier, 'data-mp121-telecharger'));
      if (r.table) {
        var t = el('a', 'Exporter la table de correspondance', 'ax-btn ghost'); t.href = API + 'table-export?id=' + encodeURIComponent(r.table); t.setAttribute('data-mp121-table', r.table);
        liens.append(t);
        resultat.append(el('p', 'Table de correspondance rangée ' + (champs.dossier.value ? 'au dossier' : 'sans dossier (visible par vous seul)') + ', chiffrée.', 'mp121-note'));
      }
      resultat.append(liens);
      dire(r.message);
    }).catch(function (e) { dire(e.message); var p = el('p', e.message, 'mp121-alerte'); p.setAttribute('role', 'alert'); resultat.append(p); })
      .then(function () { go.disabled = false; });
  }

  /* ------------------------------------------------------------------ 2. remettre les noms dans un Word */
  var champsR = {};
  function formulaireRemise() {
    var f = el('form', null, 'mp121-form'); f.noValidate = true; f.setAttribute('data-mp121-remise', '');
    zoneR.append(el('p', 'Déposez le document Word renvoyé par l’outil extérieur, puis choisissez la table de correspondance du dossier : chaque marqueur exact est remplacé par sa valeur, la mise en forme est conservée. Un marqueur inconnu ou modifié est signalé et laissé tel quel, jamais deviné.', 'mp121-note'));
    var dossier = choixDossier('Dossier', 'data-mp121-remise-dossier');
    var lt = el('label', 'Table de correspondance'), table = el('select'); table.setAttribute('data-mp121-remise-table', ''); lt.append(table);
    var lf = el('label', 'Document Word (.docx)'), fichier = el('input'); fichier.type = 'file'; fichier.accept = '.docx'; fichier.setAttribute('data-mp121-remise-fichier', ''); lf.append(fichier);
    var go = bouton('Remettre les noms'); go.type = 'submit'; go.setAttribute('data-mp121-remettre', '');
    var res = el('div', null, 'mp121-resultat'); res.setAttribute('data-mp121-remise-resultat', ''); res.setAttribute('aria-live', 'polite');
    f.append(dossier.label, lt, lf, go); zoneR.append(f, res);
    champsR = { dossier: dossier.select, table: table, fichier: fichier, go: go, res: res };
    dossier.select.addEventListener('change', chargerTables);
    f.addEventListener('submit', function (ev) {
      ev.preventDefault(); res.textContent = '';
      var fi = fichier.files && fichier.files[0];
      if (!fi) { dire('Choisissez le document Word à compléter.'); return; }
      if (!table.value) { dire('Choisissez la table de correspondance.'); return; }
      go.disabled = true; dire('Remise des noms sur le serveur du cabinet…');
      fi.arrayBuffer().then(function (t) { return poster('remettre', { nom: fi.name, fichier: base64(t), table: table.value }); }).then(function (r) {
        res.append(el('p', r.message));
        if (r.alerte) {
          var a = el('div', null, 'mp121-alerte'); a.setAttribute('role', 'alert'); a.setAttribute('data-mp121-remise-alerte', '');
          a.append(el('p', r.alerte));
          if (r.inconnus.length) a.append(el('p', 'Inconnus : ' + r.inconnus.join(', ')));
          if (r.modifies.length) a.append(el('p', 'Modifiés : ' + r.modifies.join(', ')));
          res.append(a);
        }
        res.append(lienFichier(r.nom, r.type, r.fichier, 'data-mp121-remise-telecharger'));
        dire(r.message);
      }).catch(function (e) { dire(e.message); }).then(function () { go.disabled = false; });
    });
  }
  function chargerTables() {
    if (!champsR.table) return;
    lire('tables?dossier=' + encodeURIComponent(champsR.dossier.value)).then(function (r) {
      champsR.table.textContent = '';
      if (!r.tables.length) champsR.table.append(new Option('Aucune table pour ce choix', ''));
      r.tables.forEach(function (t) { champsR.table.append(new Option(t.piece + ' — ' + t.cree.slice(0, 16).replace('T', ' ') + ' (' + t.elements + ' élément(s))', t.id)); });
    }).catch(function (e) { dire(e.message); });
  }

  lire('etat').then(function (r) {
    etat = r;
    zoneM.append(formulaire(), listesHtml(), detecteursHtml());
    formulaireRemise();
    racine.setAttribute('data-mp121-pret', '');
  }).catch(function (e) { dire(e.message); });
})();
