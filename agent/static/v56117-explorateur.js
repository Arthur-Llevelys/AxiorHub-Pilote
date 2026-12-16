/* AxiorHub 5.6.117 (lot F) — explorateur de fichiers commun : vue « Par répertoire » d'un dossier (racine = répertoire du dossier) et page
   « Explorateur de fichiers » (racine = répertoire des dossiers du cabinet).
   - Navigation : Précédent, Suivant, Dossier parent, Actualiser ; barre d'adresse cliquable par niveau (ou chemin tapé) ; arborescence
     chargée par niveau (page) repliée dans un bouton « Dossiers » sur un petit écran ; favoris et accès rapide ; recherche bornée.
   - Liste : Détails (colonnes triables) ou Grandes icônes ; cases à cocher, « Tout sélectionner », Maj+clic (plage), Ctrl+clic (ajout) ;
     nombre d'éléments sélectionnés annoncé ; volet d'aperçu facultatif.
   - Actions (barre, clic droit, raccourcis de Windows) : Ouvrir, Ouvrir avec, Nouveau, Renommer (F2), Copier (Ctrl+C), Couper (Ctrl+X),
     Coller (Ctrl+V), Déplacer vers…, Supprimer (Suppr : corbeille seulement), Annuler (Ctrl+Z), Compresser en .zip, Extraire, Convertir,
     Partager par lien, Signer électroniquement (lot F4, chargé à la demande), Propriétés. Glisser-déposer vers un dossier.
   - Corbeille : Restaurer ; Supprimer définitivement (si le rôle le permet) avec deux validations (liste, puis le mot SUPPRIMER).
   Le presse-papiers et la pile d'annulation sont gardés pour la séance (sessionStorage). Aucun HTML venant du serveur n'est injecté :
   tout le texte passe par textContent. Chaque écriture est un POST (jeton CSRF) avec une clé d'idempotence neuve ; le serveur refait tous
   les contrôles (droits, chemins, dossiers réservés, versions). Aucun appel à un modèle d'IA. */
(function () {
  'use strict';
  if (window.axh117Explorateur) { return; }
  window.axh117Explorateur = true;

  var CLE_PP = 'x117-presse-papiers', CLE_ANNULER = 'x117-annuler', CLE_RECENTS = 'x117-recents', CLE_VUE = 'x117-vue';
  var VERS_PDF = ['.docx', '.doc', '.odt', '.rtf', '.xlsx', '.xls', '.ods', '.pptx', '.ppt', '.odp', '.txt'];
  /* 5.6.118 (lot P1) : formats de l'outil commun « Convertir » (Pandoc) ; possibles selon config.conversion118.cibles (lu par le serveur) */
  var FORMAT118 = { '.docx': 'docx', '.odt': 'odt', '.md': 'md', '.markdown': 'md', '.html': 'html', '.htm': 'html', '.rtf': 'rtf', '.pdf': 'pdf' };
  var LIBELLE118 = { pdf: 'Convertir en PDF', docx: 'Convertir en Word (.docx)', odt: 'Convertir en OpenDocument (.odt)', md: 'Convertir en Markdown (.md)',
    html: 'Convertir en page web (.html)', rtf: 'Convertir en texte enrichi (.rtf)' };

  /* ------------------------------------------------------------------------------------------------ outils */
  function meta(nom) { var m = document.querySelector('meta[name="' + nom + '"]'); return m ? m.getAttribute('content') || '' : ''; }
  function cle() {
    var a = new Uint8Array(12); (window.crypto || window.msCrypto).getRandomValues(a);
    return 'x117-' + Array.prototype.map.call(a, function (x) { return ('0' + x.toString(16)).slice(-2); }).join('');
  }
  function el(tag, attrs, texte) {
    var n = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      if (attrs[k] === false || attrs[k] === null || attrs[k] === undefined) { return; }
      n.setAttribute(k, attrs[k] === true ? '' : attrs[k]);
    });
    if (texte !== undefined && texte !== null) { n.textContent = texte; }
    return n;
  }
  function vider(n) { while (n.firstChild) { n.removeChild(n.firstChild); } }
  function memoire(stockage, nom, valeur) {
    try {
      var s = window[stockage];
      if (valeur === undefined) { return JSON.parse(s.getItem(nom) || 'null'); }
      if (valeur === null) { s.removeItem(nom); } else { s.setItem(nom, JSON.stringify(valeur)); }
    } catch (err) { /* stockage refusé : la page reste utilisable, sans mémoire */ }
    return null;
  }
  function taille(o) {
    if (o === null || o === undefined || o === '') { return '—'; }
    var u = ['o', 'Ko', 'Mo', 'Go'], i = 0, v = Number(o) || 0;
    while (v >= 1000 && i < u.length - 1) { v /= 1000; i += 1; }
    return (i ? v.toFixed(1).replace('.', ',') : String(v)) + ' ' + u[i];
  }
  function quand(iso, court) {
    if (!iso) { return '—'; }
    var d = new Date(iso);
    if (isNaN(d.getTime())) { return iso; }
    return court ? d.toLocaleDateString('fr-FR') : d.toLocaleString('fr-FR', { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' });
  }
  function nomDe(chemin) { var p = String(chemin || '').split('/'); return p[p.length - 1] || chemin; }
  function parentDe(chemin) { var p = String(chemin || '').replace(/\/+$/, ''); var i = p.lastIndexOf('/'); return i > 0 ? p.slice(0, i) : '/'; }
  function sous(chemin, racine) { return chemin === racine || String(chemin).indexOf(String(racine).replace(/\/+$/, '') + '/') === 0; }
  function ext(nom) { var m = /(\.[^.\/]+)$/.exec(String(nom || '').toLowerCase()); return m ? m[1] : ''; }
  function genreFichier(x) {
    if (x.dossier) { return 'Dossier'; }
    var e = ext(x.nom);
    var noms = { '.pdf': 'PDF', '.docx': 'Document Word', '.doc': 'Document Word', '.odt': 'Texte OpenDocument', '.rtf': 'Texte enrichi', '.txt': 'Texte',
      '.xlsx': 'Classeur', '.xls': 'Classeur', '.ods': 'Classeur', '.csv': 'Tableau CSV', '.pptx': 'Présentation', '.zip': 'Archive ZIP',
      '.jpg': 'Image', '.jpeg': 'Image', '.png': 'Image', '.tif': 'Image', '.tiff': 'Image', '.heic': 'Image', '.eml': 'Courriel', '.msg': 'Courriel' };
    return noms[e] || (e ? e.slice(1).toUpperCase() : 'Sans extension');
  }
  function icone(x) {
    if (x.dossier) { return '📁'; }
    var e = ext(x.nom);
    if (e === '.pdf') { return '📕'; }
    if (/^\.(docx?|odt|rtf|txt)$/.test(e)) { return '📄'; }
    if (/^\.(xlsx?|ods|csv)$/.test(e)) { return '📊'; }
    if (/^\.(jpe?g|png|tiff?|heic)$/.test(e)) { return '🖼'; }
    if (e === '.zip') { return '🗜'; }
    return '📃';
  }
  function reponse(r) { return r.json().catch(function () { return {}; }).then(function (j) { return { ok: r.ok, statut: r.status, j: j }; }); }
  function erreur(r) {
    if (r && r.j && r.j.message) { return r.j.message; }
    return r && r.statut ? 'Refusé (' + r.statut + ').' : 'Serveur injoignable : rien n’a été fait.';
  }
  function pluriel(n, mot) { return n + ' ' + mot + (n > 1 ? 's' : ''); }

  /* ------------------------------------------------------------------------------------------------ boîtes de dialogue */
  var dlgCompte = 0;
  function dialogue(opts) {
    /* opts : titre, corps (nœuds), boutons [{libelle, valeur, primaire, danger, desactive}], init(d, fermer), large */
    return new Promise(function (resolu) {
      dlgCompte += 1;
      var id = 'x117-dlg-' + dlgCompte;
      var d = el('dialog', { 'class': 'x117-dlg' + (opts.large ? ' x117-large' : ''), 'aria-labelledby': id + '-t' });
      var f = el('form', { method: 'dialog' });
      f.appendChild(el('h2', { id: id + '-t' }, opts.titre));
      (opts.corps || []).forEach(function (n) { if (n) { f.appendChild(n); } });
      var statut = el('p', { 'class': 'x117-dlg-statut', role: 'status', 'aria-live': 'polite' });
      f.appendChild(statut);
      var pied = el('div', { 'class': 'x117-dlg-pied' });
      (opts.boutons || [{ libelle: 'Fermer', valeur: null }]).forEach(function (b) {
        var bt = el('button', { type: b.valeur === null ? 'button' : 'submit', 'class': 'ax-btn' + (b.primaire ? '' : ' ghost') + (b.danger ? ' danger' : ''),
          value: b.valeur === null ? '' : b.valeur, 'data-x117-valeur': b.valeur === null ? '' : b.valeur, disabled: !!b.desactive }, b.libelle);
        if (b.valeur === null) { bt.addEventListener('click', function () { fini(null); }); }
        pied.appendChild(bt);
      });
      f.appendChild(pied);
      d.appendChild(f);
      document.body.appendChild(d);
      var retour = document.activeElement, termine = false;
      function fini(valeur) {
        if (termine) { return; }
        termine = true;
        var donnees = {};
        Array.prototype.forEach.call(f.querySelectorAll('input,select,textarea'), function (c) {
          if (!c.name) { return; }
          if (c.type === 'checkbox') { donnees[c.name] = c.checked; } else if (c.type === 'radio') { if (c.checked) { donnees[c.name] = c.value; } } else { donnees[c.name] = c.value; }
        });
        if (d.x117Minuteur) { clearInterval(d.x117Minuteur); }
        if (typeof d.close === 'function' && d.open) { d.close(); }
        if (d.parentNode) { d.parentNode.removeChild(d); }
        if (retour && retour.focus && document.body.contains(retour)) { retour.focus(); }
        resolu(valeur === null ? null : { valeur: valeur, donnees: donnees });
      }
      f.addEventListener('submit', function (ev) {
        ev.preventDefault();
        var b = ev.submitter || f.querySelector('button[type=submit]');
        fini(b ? b.getAttribute('data-x117-valeur') : '');
      });
      d.addEventListener('cancel', function (ev) { ev.preventDefault(); fini(null); });
      d.x117Statut = statut;
      d.x117Fermer = function () { fini(null); };
      if (typeof d.showModal === 'function') { d.showModal(); } else { d.setAttribute('open', ''); }
      if (opts.init) { opts.init(d, fini); }
      var premier = f.querySelector('input:not([type=hidden]):not([readonly]), select, textarea') || f.querySelector('button:not([disabled])');
      if (premier) { premier.focus(); if (opts.selection && premier.setSelectionRange) { premier.setSelectionRange(opts.selection[0], opts.selection[1]); } }
    });
  }
  function champ(libelle, attrs) {
    var l = el('label', { 'class': 'x117-champ' }, libelle);
    var i = el(attrs.tag || 'input', attrs);
    l.appendChild(i);
    return l;
  }
  function liste(noms, maxi) {
    var ul = el('ul', { 'class': 'x117-dlg-liste' });
    noms.slice(0, maxi || 15).forEach(function (n) { ul.appendChild(el('li', null, n)); });
    if (noms.length > (maxi || 15)) { ul.appendChild(el('li', null, 'et ' + (noms.length - (maxi || 15)) + ' autre(s)')); }
    return ul;
  }

  /* ------------------------------------------------------------------------------------------------ composant */
  function Explorateur(racine) {
    var cfg;
    try { cfg = JSON.parse(racine.getAttribute('data-x117-config')); } catch (err) { return; }
    this.cfg = cfg;
    this.racine = racine;
    this.source = cfg.source;
    this.chemin = cfg.chemin || cfg.racine || '';
    this.histo = []; this.pos = -1;
    this.entrees = []; this.reponse = null;
    this.selection = {}; this.ancre = -1; this.courant = 0;
    this.tri = { champ: 'nom', sens: 1 };
    this.vue = memoire('localStorage', CLE_VUE) === 'icones' ? 'icones' : 'details';
    this.apercuOuvert = false;
    this.mode = 'fichiers';          // 'fichiers' | 'recherche' | 'corbeille'
    this.recherche = null; this.corbeille = null;
    if (!cfg.sources || !cfg.sources.length) { return; }
    var q = new URLSearchParams(location.search);
    if (cfg.mode === 'cabinet') {
      if (q.get('s') && cfg.sources.some(function (s) { return s.id === q.get('s'); })) { this.source = q.get('s'); }
      if (q.get('p')) { this.chemin = q.get('p'); }
    }
    this.construire();
    this.aVerifier();
    if (cfg.mode === 'cabinet' && q.get('corbeille') === '1') { this.ouvrirCorbeille(q.get('p') || ''); } else { this.aller(this.chemin, true); }
  }
  var P = Explorateur.prototype;

  P.lire = function (route, params) {
    var q = Object.keys(params || {}).map(function (k) { return encodeURIComponent(k) + '=' + encodeURIComponent(params[k]); }).join('&');
    return fetch(this.cfg.api + route + (q ? '?' + q : ''), { credentials: 'same-origin', cache: 'no-store' }).then(reponse);
  };
  P.poster = function (route, donnees) {
    return fetch(this.cfg.api + route, { method: 'POST', credentials: 'same-origin', cache: 'no-store',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': meta('axiorhub-csrf') }, body: JSON.stringify(donnees) }).then(reponse);
  };
  P.dire = function (texte) { this.etat.textContent = texte || ''; };
  /* 5.6.118 (lot B) : éléments d'opérations interrompues, jamais recopiés d'office ; la personne regarde les deux emplacements puis
     « J'ai vérifié ». Textes posés par textContent (aucun HTML venant du serveur). */
  P.aVerifier = function () {
    var self = this;
    return this.lire('x117/a-verifier', {}).then(function (r) {
      var ancien = self.racine.querySelector('.x118-verifier');
      if (ancien) { ancien.parentNode.removeChild(ancien); }
      if (!r.ok || !r.j.elements || !r.j.elements.length) { return; }
      var bloc = el('section', { 'class': 'x118-verifier', role: 'status', 'aria-label': 'Éléments à vérifier' });
      bloc.appendChild(el('strong', null, 'À vérifier : opération interrompue'));
      bloc.appendChild(el('p', null, 'Ces éléments n’ont pas pu être confirmés. Ils ne sont pas recopiés d’office : regardez les deux emplacements, '
        + 'puis « J’ai vérifié ».'));
      var ul = el('ul');
      r.j.elements.forEach(function (x) {
        var li = el('li', null, (x.mode === 'copier' ? 'Copie' : 'Déplacement') + ' : ' + x.avant + ' → ' + (x.apres || 'destination non créée') + ' ');
        var b = el('button', { type: 'button', 'class': 'ax-btn ghost x117-b' }, 'J’ai vérifié');
        b.addEventListener('click', function () {
          b.disabled = true;
          self.poster('x117/verifie', { id: x.id, cle: cle() }).then(function (r2) { self.dire(r2.ok ? r2.j.message : erreur(r2)); self.aVerifier(); });
        });
        li.appendChild(b);
        ul.appendChild(li);
      });
      bloc.appendChild(ul);
      self.racine.insertBefore(bloc, self.racine.firstChild);
    }, function () { return null; });
  };
  P.genre = function () { var s = this, x = this.cfg.sources.filter(function (y) { return y.id === s.source; })[0]; return x ? x.genre : ''; };
  P.dansRacine = function (chemin) { return !this.cfg.racine || sous(chemin, this.cfg.racine); };

  /* ---------------------------------------------------------------------------- construction */
  P.bouton = function (action, libelle, attrs) {
    var b = el('button', Object.assign({ type: 'button', 'class': 'ax-btn ghost x117-b', 'data-x117': action }, attrs || {}), libelle);
    return b;
  };
  P.construire = function () {
    var self = this, cfg = this.cfg;
    var repli = this.racine.querySelector('[data-x117-repli]');
    if (repli) { repli.hidden = true; }
    this.racine.classList.add('x117-pret');
    var nav = el('div', { 'class': 'x117-nav' });
    var boutonsNav = el('div', { 'class': 'x117-nav-boutons', role: 'group', 'aria-label': 'Navigation' });
    this.bPrec = this.bouton('precedent', '◀', { 'aria-label': 'Précédent', title: 'Précédent (Alt+Flèche gauche)' });
    this.bSuiv = this.bouton('suivant', '▶', { 'aria-label': 'Suivant', title: 'Suivant (Alt+Flèche droite)' });
    this.bParent = this.bouton('parent', '↑', { 'aria-label': 'Dossier parent', title: 'Dossier parent (Retour arrière)' });
    this.bActu = this.bouton('actualiser', '⟳', { 'aria-label': 'Actualiser', title: 'Actualiser (F5 recharge la page)' });
    [this.bPrec, this.bSuiv, this.bParent, this.bActu].forEach(function (b) { boutonsNav.appendChild(b); });
    if (cfg.mode === 'cabinet') {
      this.bDossiers = this.bouton('dossiers', 'Dossiers', { 'aria-expanded': 'false', 'aria-controls': 'x117-arbre', 'class': 'ax-btn ghost x117-b x117-bdossiers' });
      boutonsNav.appendChild(this.bDossiers);
    }
    nav.appendChild(boutonsNav);
    this.adresse = el('nav', { 'class': 'x117-adresse', 'aria-label': 'Adresse du dossier affiché' });
    this.miettes = el('ol', { 'class': 'x117-miettes' });
    this.adresse.appendChild(this.miettes);
    this.bTaper = this.bouton('taper', '✎', { 'aria-label': 'Taper un chemin', title: 'Taper un chemin' });
    this.adresse.appendChild(this.bTaper);
    this.formAdresse = el('form', { 'class': 'x117-taper', hidden: true });
    this.champAdresse = el('input', { type: 'text', name: 'chemin', 'aria-label': 'Chemin du dossier', autocomplete: 'off', spellcheck: 'false' });
    this.formAdresse.appendChild(this.champAdresse);
    this.formAdresse.appendChild(el('button', { type: 'submit', 'class': 'ax-btn ghost x117-b' }, 'Aller'));
    this.adresse.appendChild(this.formAdresse);
    nav.appendChild(this.adresse);
    this.formCherche = el('form', { 'class': 'x117-cherche', role: 'search' });
    this.champCherche = el('input', { type: 'search', name: 'q', minlength: '2', maxlength: '120', autocomplete: 'off', 'aria-label': 'Chercher dans ce dossier et ses sous-dossiers', placeholder: 'Chercher dans ce dossier…' });
    this.formCherche.appendChild(this.champCherche);
    this.formCherche.appendChild(el('button', { type: 'submit', 'class': 'ax-btn ghost x117-b' }, 'Chercher'));
    nav.appendChild(this.formCherche);
    this.racine.appendChild(nav);

    this.liens = el('div', { 'class': 'x117-liens' });
    this.racine.appendChild(this.liens);

    var corps = el('div', { 'class': 'x117-corps' });
    if (cfg.mode === 'cabinet') {
      this.arbre = el('nav', { 'class': 'x117-arbre', id: 'x117-arbre', 'aria-label': 'Dossiers' });
      corps.appendChild(this.arbre);
      this.construireArbre();
    }
    var principal = el('div', { 'class': 'x117-principal' });
    this.barre = el('div', { 'class': 'x117-barre', role: 'toolbar', 'aria-label': 'Actions sur la sélection' });
    principal.appendChild(this.barre);
    this.etat = el('p', { 'class': 'x117-etat', role: 'status', 'aria-live': 'polite' });
    principal.appendChild(this.etat);
    this.compte = el('p', { 'class': 'x117-compte', 'aria-live': 'polite' });
    principal.appendChild(this.compte);
    this.zone = el('div', { 'class': 'x117-liste', tabindex: '-1' });
    principal.appendChild(this.zone);
    corps.appendChild(principal);
    this.apercu = el('aside', { 'class': 'x117-apercu', 'aria-label': 'Aperçu et propriétés', hidden: true });
    corps.appendChild(this.apercu);
    this.racine.appendChild(corps);
    this.aide = el('p', { 'class': 'x117-aide' }, 'Clavier : flèches pour se déplacer, Espace coche, Entrée ouvre, Retour arrière remonte, F2 renomme, Suppr met à la corbeille, '
      + 'Ctrl+A sélectionne tout, Ctrl+C / Ctrl+X / Ctrl+V copient, coupent et collent, Ctrl+Z annule, Maj+F10 ouvre le menu. Glisser un élément sur un dossier le déplace (Ctrl : le copie).');
    this.racine.appendChild(this.aide);
    this.menu = el('div', { 'class': 'x117-menu', role: 'menu', hidden: true, 'aria-label': 'Actions' });
    document.body.appendChild(this.menu);

    this.racine.addEventListener('click', function (ev) { self.surClic(ev); });
    this.racine.addEventListener('dblclick', function (ev) { self.surDouble(ev); });
    this.racine.addEventListener('keydown', function (ev) { self.surTouche(ev); });
    this.racine.addEventListener('contextmenu', function (ev) { self.surMenu(ev); });
    this.racine.addEventListener('change', function (ev) { self.surChange(ev); });
    this.racine.addEventListener('dragstart', function (ev) { self.surGlisser(ev); });
    this.racine.addEventListener('dragover', function (ev) { self.surSurvol(ev); });
    this.racine.addEventListener('dragleave', function (ev) { var c = ev.target.closest && ev.target.closest('.x117-cible'); if (c) { c.classList.remove('x117-cible'); } });
    this.racine.addEventListener('drop', function (ev) { self.surDepot(ev); });
    this.formAdresse.addEventListener('submit', function (ev) { ev.preventDefault(); self.formAdresse.hidden = true; self.miettes.hidden = false; self.aller(self.champAdresse.value.trim() || self.chemin); });
    this.formCherche.addEventListener('submit', function (ev) { ev.preventDefault(); self.chercher(false); });
    this.menu.addEventListener('keydown', function (ev) { self.toucheMenu(ev); });
    this.menu.addEventListener('click', function (ev) {
      var b = ev.target.closest('[data-x117]');
      if (!b || b.disabled) { return; }
      self.fermerMenu(true);
      self.agir(b.getAttribute('data-x117'), b);
    });
    document.addEventListener('mousedown', function (ev) { if (!self.menu.hidden && !self.menu.contains(ev.target)) { self.fermerMenu(false); } });
    window.addEventListener('resize', function () { self.fermerMenu(false); });
  };

  /* ---------------------------------------------------------------------------- barre d'actions */
  P.selectionnes = function () {
    var self = this;
    return this.entreesAffichees().filter(function (x) { return self.selection[x.chemin]; });
  };
  P.pressePapiers = function () { var pp = memoire('sessionStorage', CLE_PP); return pp && pp.elements && pp.elements.length ? pp : null; };
  P.pileAnnuler = function () { return memoire('sessionStorage', CLE_ANNULER) || []; };
  P.actions = function () {
    /* [action, libellé, actif, raccourci, menu] — mêmes entrées dans la barre et au clic droit */
    var sel = this.selectionnes(), n = sel.length, un = n === 1 ? sel[0] : null, ici = !!this.chemin && this.mode === 'fichiers';
    var fichiers = sel.filter(function (x) { return !x.dossier; });
    var e1 = un ? ext(un.nom) : '';
    var pp = this.pressePapiers(), pile = this.pileAnnuler();
    var corbeille = (this.reponse && (this.reponse.capacites || []).indexOf('corbeille') >= 0);
    var pdfs = n > 0 && fichiers.length === n && sel.every(function (x) { return ext(x.nom) === '.pdf'; });
    return [
      ['ouvrir', 'Ouvrir', n === 1, 'Entrée'],
      ['ouvrir-avec', 'Ouvrir avec ▾', !!un && !un.dossier, '', true],
      ['nouveau', 'Nouveau ▾', ici, '', true],
      ['renommer', 'Renommer', n >= 1 && this.mode !== 'corbeille', 'F2'],
      ['copier', 'Copier', n >= 1, 'Ctrl+C'],
      ['couper', 'Couper', n >= 1, 'Ctrl+X'],
      ['coller', 'Coller', !!pp && ici, 'Ctrl+V'],
      ['deplacer', 'Déplacer vers…', n >= 1, ''],
      ['supprimer', 'Supprimer', n >= 1 && corbeille, 'Suppr'],
      ['annuler', 'Annuler', pile.length > 0, 'Ctrl+Z'],
      ['zip', 'Compresser en .zip', n >= 1 && this.mode === 'fichiers', ''],
      ['extraire', 'Extraire', !!un && e1 === '.zip', ''],
      ['analyser-archive', 'Analyser l’archive', !!un && !un.dossier && e1 === '.zip' && !!this.cfg.archives118, ''],   /* 5.6.118 (lot P2) */
      ['convertir', 'Convertir ▾', !!un && !un.dossier && (VERS_PDF.indexOf(e1) >= 0 || !!FORMAT118[e1]), '', true],
      ['partager', 'Partager par lien', !!un && !un.dossier && this.genre() === 'nextcloud', ''],
      ['signer', 'Signer électroniquement ▾', pdfs, ''],
      ['proprietes', 'Propriétés', n === 1, '']
    ];
  };
  P.rendreBarre = function () {
    var self = this;
    vider(this.barre);
    if (this.mode === 'corbeille') { this.rendreBarreCorbeille(); return; }
    this.actions().forEach(function (a) {
      var b = self.bouton(a[0], a[1], { disabled: !a[2], 'aria-keyshortcuts': a[3] ? a[3].replace('Entrée', 'Enter').replace('Suppr', 'Delete').replace('Ctrl', 'Control') : null,
        title: a[3] ? a[1].replace(' ▾', '') + ' (' + a[3] + ')' : null, 'aria-haspopup': a[4] ? 'menu' : (a[0] === 'signer' ? 'dialog' : null) });
      if (a[0] === 'supprimer') { b.classList.add('x117-danger'); }
      self.barre.appendChild(b);
    });
    var sep = el('span', { 'class': 'x117-sep', 'aria-hidden': 'true' });
    this.barre.appendChild(sep);
    this.barre.appendChild(this.bouton('vue', this.vue === 'details' ? 'Grandes icônes' : 'Détails', { title: 'Changer d’affichage' }));
    this.barre.appendChild(this.bouton('volet', 'Volet d’aperçu', { 'aria-pressed': this.apercuOuvert ? 'true' : 'false' }));
    if (this.cfg.mode === 'cabinet') {
      var deux = el('a', { 'class': 'ax-btn ghost x117-b', href: this.cfg.deux_volets }, 'Afficher deux volets');
      this.barre.appendChild(deux);
    }
  };
  P.majBarre = function () {
    var self = this;
    if (this.mode === 'corbeille') { this.majBarreCorbeille(); return; }
    this.actions().forEach(function (a) {
      var b = self.barre.querySelector('[data-x117="' + a[0] + '"]');
      if (b) { b.disabled = !a[2]; }
    });
    var n = this.selectionnes().length;
    this.compte.textContent = n ? pluriel(n, 'élément') + ' sélectionné' + (n > 1 ? 's' : '') : '';
    var tout = this.zone.querySelector('[data-x117-tout]');
    if (tout) {
      var total = this.entreesAffichees().length;
      tout.checked = total > 0 && n === total;
      tout.indeterminate = n > 0 && n < total;
    }
  };

  /* ---------------------------------------------------------------------------- navigation */
  P.aller = function (chemin, initial, sansHisto) {
    var self = this;
    this.fermerMenu(false);
    if (chemin && !this.dansRacine(chemin)) { this.dire('Ce dossier est hors du répertoire affiché ici.'); return Promise.resolve(); }
    this.mode = 'fichiers';
    this.dire('Chargement…');
    var focus = document.activeElement, garder = !initial && (!focus || focus === document.body || (this.zone.contains(focus)));
    return this.lire('x117/lister', { s: this.source, p: chemin || '' }).then(function (r) {
      if (!r.ok) {
        self.dire(erreur(r));
        if (initial && self.cfg.racine && chemin !== self.cfg.racine) { return self.aller(self.cfg.racine, false); }
        if (initial && !self.cfg.racine && chemin) { return self.aller('', false); }
        return null;
      }
      self.reponse = r.j;
      self.chemin = r.j.chemin;
      self.entrees = r.j.entrees || [];
      self.selection = {}; self.ancre = -1; self.courant = 0;
      if (!sansHisto) {
        self.histo = self.histo.slice(0, self.pos + 1);
        if (self.histo[self.histo.length - 1] !== self.chemin) { self.histo.push(self.chemin); }
        self.pos = self.histo.length - 1;
      }
      self.retenirRecent();
      self.majAdresse();
      self.rendreBarre();
      self.rendreListe();
      self.rendreLiens();
      self.majNav();
      self.dire(r.j.tronque ? 'Liste tronquée : seuls les 2 000 premiers éléments sont affichés.' : (self.entrees.length ? pluriel(self.entrees.length, 'élément') : 'Ce dossier est vide.'));
      self.majUrl();
      if (self.arbre) { self.deplierVers(self.chemin); }
      if (garder || (document.activeElement === document.body && !initial)) { var l0 = self.lignes()[0]; if (l0) { l0.focus(); } else { self.zone.focus(); } }
      return null;
    }, function () { self.dire('Serveur injoignable : la liste n’a pas pu être lue (ce n’est pas un dossier vide).'); });
  };
  P.majUrl = function () {
    try {
      var u = new URL(location.href);
      if (this.cfg.mode === 'cabinet') {
        u.searchParams.set('s', this.source); u.searchParams.set('p', this.chemin);
        if (this.mode === 'corbeille') { u.searchParams.set('corbeille', '1'); } else { u.searchParams.delete('corbeille'); }
      } else if (this.cfg.racine) {
        var rel = this.chemin.slice(this.cfg.racine.length).replace(/^\/+/, '');
        if (rel) { u.searchParams.set('rep', rel); } else { u.searchParams.delete('rep'); }
        u.searchParams.set('sous', 'repertoire'); u.searchParams.delete('page');
      }
      history.replaceState(history.state, '', u.toString());
    } catch (err) { /* adresse non modifiable : sans effet */ }
  };
  P.majNav = function () {
    this.bPrec.disabled = this.pos <= 0;
    this.bSuiv.disabled = this.pos >= this.histo.length - 1;
    this.bParent.disabled = !this.parentPermis();
  };
  P.parentPermis = function () {
    if (this.mode === 'corbeille') { return true; }
    if (!this.chemin) { return false; }
    if (this.cfg.racine) { return this.chemin !== this.cfg.racine && this.dansRacine(parentDe(this.chemin)); }
    return true;
  };
  P.parent = function () {
    if (this.mode === 'corbeille' || this.mode === 'recherche') { return this.aller(this.chemin, false, true); }
    if (!this.parentPermis()) { return null; }
    var parent = this.reponse && this.reponse.parent;
    return this.aller(parent || '', false);
  };
  P.majAdresse = function () {
    var self = this;
    vider(this.miettes);
    var fil = (this.reponse && this.reponse.fil) || [];
    if (this.cfg.mode === 'cabinet') {
      var li0 = el('li');
      li0.appendChild(el('button', { type: 'button', 'class': 'x117-miette', 'data-x117-aller': '', 'data-x117-depot': '' }, this.libelleSource()));
      this.miettes.appendChild(li0);
    }
    fil.forEach(function (x, i) {
      if (self.cfg.racine && !sous(x.chemin, self.cfg.racine)) { return; }
      var li = el('li');
      var nom = self.cfg.racine && x.chemin === self.cfg.racine ? 'Répertoire du dossier' : x.nom;
      if (i === fil.length - 1 && self.mode === 'fichiers') { li.appendChild(el('span', { 'aria-current': 'location', 'class': 'x117-miette-courante' }, nom)); } else {
        li.appendChild(el('button', { type: 'button', 'class': 'x117-miette', 'data-x117-aller': x.chemin, 'data-x117-depot': x.chemin }, nom));
      }
      self.miettes.appendChild(li);
    });
    if (this.mode === 'corbeille') { this.miettes.appendChild(el('li', null, 'Corbeille')); }
    if (this.mode === 'recherche') { this.miettes.appendChild(el('li', null, 'Recherche « ' + (this.recherche ? this.recherche.q : '') + ' »')); }
    this.champAdresse.value = this.chemin;
  };
  P.libelleSource = function () { var s = this, x = this.cfg.sources.filter(function (y) { return y.id === s.source; })[0]; return x ? x.libelle : this.source; };
  P.rendreLiens = function () {
    var self = this, cfg = this.cfg;
    vider(this.liens);
    if (cfg.mode === 'dossier') {
      var a = el('a', { href: cfg.explorateur + '?s=' + encodeURIComponent(this.source) + '&p=' + encodeURIComponent(this.chemin) }, 'Ouvrir dans l’explorateur');
      this.liens.appendChild(a);
      var b = this.bouton('corbeille', 'Corbeille de ce dossier', {});
      this.liens.appendChild(b);
      return;
    }
    var d = this.reponse && this.reponse.dossier;
    if (d && this.mode === 'fichiers') {
      var p = el('p', { 'class': 'x117-repere' });
      p.appendChild(el('span', { 'class': 'x117-badge' }, 'Dossier AxiorHub'));
      p.appendChild(document.createTextNode(' ' + d.libelle + ' · '));
      p.appendChild(el('a', { href: cfg.fiche + encodeURIComponent(d.id) }, 'Ouvrir la fiche du dossier'));
      this.liens.appendChild(p);
    }
    if (this.mode === 'fichiers' && this.chemin) {
      var fav = (this.favoris || []).some(function (f) { return f.source === self.source && f.chemin === self.chemin; });
      this.liens.appendChild(this.bouton('favori', fav ? '★ Retirer des favoris' : '☆ Ajouter aux favoris', { 'aria-pressed': fav ? 'true' : 'false' }));
    }
    if (cfg.sources.length > 1) {
      var l = el('label', { 'class': 'x117-champ x117-source' }, 'Source ');
      var s = el('select', { 'data-x117-source': '' });
      cfg.sources.forEach(function (x) { var o = el('option', { value: x.id }, x.libelle); if (x.id === self.source) { o.selected = true; } s.appendChild(o); });
      l.appendChild(s);
      this.liens.appendChild(l);
    }
  };
  P.retenirRecent = function () {
    if (this.cfg.mode !== 'cabinet' || !this.chemin) { return; }
    var r = memoire('localStorage', CLE_RECENTS) || [], s = this.source, c = this.chemin;
    r = [{ s: s, p: c }].concat(r.filter(function (x) { return !(x.s === s && x.p === c); })).slice(0, 8);
    memoire('localStorage', CLE_RECENTS, r);
    this.rendreRecents();
  };

  /* ---------------------------------------------------------------------------- liste */
  P.entreesAffichees = function () {
    if (this.mode === 'recherche') { return (this.recherche && this.recherche.resultats) || []; }
    if (this.mode === 'corbeille') { return this.corbeilleAffichee(); }
    var t = this.tri, liste = this.entrees.slice();
    liste.sort(function (a, b) {
      if (a.dossier !== b.dossier) { return a.dossier ? -1 : 1; }
      var va, vb;
      if (t.champ === 'taille') { va = a.taille || 0; vb = b.taille || 0; } else if (t.champ === 'type') { va = genreFichier(a); vb = genreFichier(b); }
      else if (t.champ === 'modifie' || t.champ === 'cree') { va = a[t.champ] || ''; vb = b[t.champ] || ''; } else { va = a.nom.toLocaleLowerCase('fr'); vb = b.nom.toLocaleLowerCase('fr'); }
      return (va < vb ? -1 : va > vb ? 1 : 0) * t.sens;
    });
    return liste;
  };
  P.rendreListe = function () {
    var self = this, liste = this.entreesAffichees();
    vider(this.zone);
    this.zone.classList.toggle('x117-icones', this.vue === 'icones' && this.mode !== 'corbeille');
    if (this.mode === 'corbeille') { this.rendreCorbeille(); return; }
    var pp = this.pressePapiers(), coupes = {};
    if (pp && pp.mode === 'couper') { pp.elements.forEach(function (x) { coupes[x.s + '|' + x.p] = true; }); }
    if (this.vue === 'icones') {
      var tout = el('label', { 'class': 'x117-tout-icones' });
      tout.appendChild(el('input', { type: 'checkbox', 'data-x117-tout': '' }));
      tout.appendChild(document.createTextNode(' Tout sélectionner'));
      this.zone.appendChild(tout);
      var grille = el('ul', { 'class': 'x117-grille', role: 'listbox', 'aria-multiselectable': 'true', 'aria-label': 'Contenu du dossier' });
      liste.forEach(function (x, i) {
        var li = el('li', { role: 'option', 'class': 'x117-ligne x117-tuile', 'data-i': String(i), 'data-chemin': x.chemin, tabindex: i === self.courant ? '0' : '-1',
          'aria-selected': self.selection[x.chemin] ? 'true' : 'false', draggable: 'true', 'data-x117-depot': x.dossier ? x.chemin : null });
        if (coupes[self.source + '|' + x.chemin]) { li.classList.add('x117-coupe'); }
        var c = el('input', { type: 'checkbox', 'data-x117-case': '', tabindex: '-1', 'aria-label': 'Sélectionner ' + x.nom });
        c.checked = !!self.selection[x.chemin];
        li.appendChild(c);
        li.appendChild(el('span', { 'class': 'x117-grande-icone', 'aria-hidden': 'true' }, icone(x)));
        li.appendChild(self.nomNoeud(x));
        li.appendChild(el('span', { 'class': 'x117-meta' }, x.dossier ? 'Dossier' : taille(x.taille)));
        grille.appendChild(li);
      });
      this.zone.appendChild(grille);
    } else {
      var table = el('table', { 'class': 'x117-table' });
      table.appendChild(el('caption', { 'class': 'x117-masque' }, this.mode === 'recherche' ? 'Résultats de la recherche' : 'Contenu du dossier ' + nomDe(this.chemin)));
      var thead = el('thead'), tr = el('tr');
      var th0 = el('th', { scope: 'col', 'class': 'x117-col-case' });
      th0.appendChild(el('input', { type: 'checkbox', 'data-x117-tout': '', 'aria-label': 'Tout sélectionner' }));
      tr.appendChild(th0);
      var cols = [['nom', 'Nom'], ['type', 'Type'], ['modifie', 'Modifié le'], ['cree', 'Créé le'], ['taille', 'Taille']];
      if (this.mode === 'recherche') { cols.splice(1, 0, ['dans', 'Dans']); }
      cols.forEach(function (c) {
        var actif = self.tri.champ === c[0];
        var th = el('th', { scope: 'col', 'class': 'x117-col-' + c[0], 'aria-sort': actif ? (self.tri.sens > 0 ? 'ascending' : 'descending') : null });
        if (c[0] === 'dans') { th.textContent = c[1]; } else {
          th.appendChild(el('button', { type: 'button', 'class': 'x117-tri', 'data-x117-tri': c[0] }, c[1] + (actif ? (self.tri.sens > 0 ? ' ▲' : ' ▼') : '')));
        }
        tr.appendChild(th);
      });
      thead.appendChild(tr);
      table.appendChild(thead);
      var tbody = el('tbody');
      liste.forEach(function (x, i) {
        var ligne = el('tr', { 'class': 'x117-ligne', 'data-i': String(i), 'data-chemin': x.chemin, tabindex: i === self.courant ? '0' : '-1',
          'aria-selected': self.selection[x.chemin] ? 'true' : 'false', draggable: 'true', 'data-x117-depot': x.dossier ? x.chemin : null });
        if (coupes[self.source + '|' + x.chemin]) { ligne.classList.add('x117-coupe'); }
        if (self.selection[x.chemin]) { ligne.classList.add('x117-choisi'); }
        var td0 = el('td', { 'class': 'x117-col-case' });
        var c = el('input', { type: 'checkbox', 'data-x117-case': '', tabindex: '-1', 'aria-label': 'Sélectionner ' + x.nom });
        c.checked = !!self.selection[x.chemin];
        td0.appendChild(c);
        ligne.appendChild(td0);
        var tdn = el('td', { 'class': 'x117-col-nom' });
        tdn.appendChild(el('span', { 'class': 'x117-icone', 'aria-hidden': 'true' }, icone(x)));
        tdn.appendChild(self.nomNoeud(x));
        ligne.appendChild(tdn);
        if (self.mode === 'recherche') { ligne.appendChild(el('td', { 'class': 'x117-col-dans' }, parentDe(x.chemin))); }
        ligne.appendChild(el('td', { 'class': 'x117-col-type' }, genreFichier(x)));
        ligne.appendChild(el('td', { 'class': 'x117-col-modifie', title: quand(x.modifie) }, quand(x.modifie, true)));
        ligne.appendChild(el('td', { 'class': 'x117-col-cree', title: x.cree ? quand(x.cree) : 'Le stockage ne fournit pas la date de création.' }, x.cree ? quand(x.cree, true) : 'Non disponible'));
        ligne.appendChild(el('td', { 'class': 'x117-col-taille' }, x.dossier ? '—' : taille(x.taille)));
        tbody.appendChild(ligne);
      });
      table.appendChild(tbody);
      this.zone.appendChild(table);
    }
    if (!liste.length) { this.zone.appendChild(el('p', { 'class': 'x117-vide' }, this.mode === 'recherche' ? 'Aucun résultat.' : 'Ce dossier est vide.')); }
    if (this.mode === 'recherche' && this.recherche && this.recherche.curseur) {
      this.zone.appendChild(this.bouton('chercher-suite', 'Continuer la recherche'));
    }
    this.majBarre();
  };
  P.nomNoeud = function (x) {
    var cfg = this.cfg, span = el('span', { 'class': 'x117-nom' });
    var lien;
    if (x.dossier) {
      lien = el('a', { href: '#', 'class': 'x117-lien', 'data-x117-ouvrir': x.chemin }, x.nom);
    } else if (cfg.mode === 'dossier' && cfg.dossier) {
      /* aperçu commun de la fiche (v5679.js : liens data-d79-doc) */
      lien = el('a', { href: cfg.document + '?path=' + encodeURIComponent(x.chemin) + '&matter=' + encodeURIComponent(cfg.dossier.id), 'class': 'd79-doc x117-lien',
        'data-d79-doc': x.chemin }, x.nom);
    } else {
      lien = el('a', { href: '#', 'class': 'x117-lien', 'data-x117-ouvrir': x.chemin }, x.nom);
    }
    span.appendChild(lien);
    if (x.dossier_axiorhub) {
      span.appendChild(el('span', { 'class': 'x117-badge', title: x.dossier_axiorhub.libelle }, 'Dossier AxiorHub'));
      span.appendChild(el('a', { 'class': 'x117-fiche', href: cfg.fiche + encodeURIComponent(x.dossier_axiorhub.id) }, 'Ouvrir la fiche du dossier'));
    }
    var sig = el('span', { 'class': 'x117-signature', 'data-x117-signature': '' });   /* état de signature (lot F4, champ « signature » facultatif) */
    if (x.signature) {
      sig.textContent = typeof x.signature === 'string' ? x.signature : (x.signature.libelle || x.signature.etat || '');
      if (x.signature.etat) { sig.setAttribute('data-etat', x.signature.etat); }
    }
    span.appendChild(sig);
    return span;
  };

  /* ---------------------------------------------------------------------------- sélection */
  P.lignes = function () { return Array.prototype.slice.call(this.zone.querySelectorAll('.x117-ligne')); };
  P.majSelection = function () {
    var self = this;
    this.lignes().forEach(function (l) {
      var on = !!self.selection[l.getAttribute('data-chemin')];
      l.setAttribute('aria-selected', on ? 'true' : 'false');
      l.classList.toggle('x117-choisi', on);
      var c = l.querySelector('[data-x117-case]'); if (c) { c.checked = on; }
    });
    this.majBarre();
    if (this.apercuOuvert) { this.rendreApercu(); }
  };
  P.choisir = function (i, ev) {
    var liste = this.entreesAffichees(), x = liste[i];
    if (!x) { return; }
    var ctrl = ev && (ev.ctrlKey || ev.metaKey), maj = ev && ev.shiftKey;
    if (maj && this.ancre >= 0) {
      if (!ctrl) { this.selection = {}; }
      var a = Math.min(this.ancre, i), b = Math.max(this.ancre, i);
      for (var k = a; k <= b; k += 1) { this.selection[liste[k].chemin] = true; }
    } else if (ctrl || (ev && ev.basculer)) {
      if (this.selection[x.chemin]) { delete this.selection[x.chemin]; } else { this.selection[x.chemin] = true; }
      this.ancre = i;
    } else {
      this.selection = {}; this.selection[x.chemin] = true; this.ancre = i;
    }
    this.focaliser(i);
    this.majSelection();
  };
  P.focaliser = function (i) {
    var l = this.lignes();
    if (!l.length) { return; }
    i = Math.max(0, Math.min(l.length - 1, i));
    l.forEach(function (n, k) { n.tabIndex = k === i ? 0 : -1; });
    this.courant = i;
    l[i].focus();
  };
  P.toutSelectionner = function (oui) {
    var self = this;
    this.selection = {};
    if (oui) { this.entreesAffichees().forEach(function (x) { self.selection[x.chemin] = true; }); }
    this.majSelection();
  };

  /* ---------------------------------------------------------------------------- événements */
  P.surChange = function (ev) {
    var t = ev.target;
    if (t.hasAttribute('data-x117-tout')) { this.toutSelectionner(t.checked); return; }
    if (t.hasAttribute('data-x117-source')) { this.source = t.value; this.histo = []; this.pos = -1; this.aller('', false); if (this.arbre) { this.construireArbre(); } return; }
    if (t.hasAttribute('data-x117-filtre-dossier')) { this.filtreCorbeille = t.value; this.selection = {}; this.rendreListe(); }
  };
  P.surClic = function (ev) {
    var t = ev.target, self = this;
    var b = t.closest('[data-x117]');
    if (b && this.racine.contains(b) && !b.closest('.x117-ligne')) { ev.preventDefault(); if (!b.disabled) { this.agir(b.getAttribute('data-x117'), b); } return; }
    var aller = t.closest('[data-x117-aller]');
    if (aller) { ev.preventDefault(); this.aller(aller.getAttribute('data-x117-aller')); return; }
    var tri = t.closest('[data-x117-tri]');
    if (tri) {
      var c = tri.getAttribute('data-x117-tri');
      this.tri = { champ: c, sens: this.tri.champ === c ? -this.tri.sens : 1 };
      this.rendreListe();
      var nb = this.zone.querySelector('[data-x117-tri="' + c + '"]'); if (nb) { nb.focus(); }
      return;
    }
    var noeud = t.closest('[data-x117-noeud]');
    if (noeud) { this.clicArbre(ev, noeud); return; }
    var ligne = t.closest('.x117-ligne');
    if (!ligne) { return; }
    var i = Number(ligne.getAttribute('data-i'));
    if (t.hasAttribute('data-x117-case')) { this.choisir(i, { basculer: true, shiftKey: ev.shiftKey }); return; }
    var ouvrir = t.closest('[data-x117-ouvrir]');
    if (ouvrir) { ev.preventDefault(); this.choisir(i, null); this.ouvrir(); return; }
    if (t.closest('a.d79-doc')) { this.choisir(i, null); return; }   /* aperçu de la fiche : laissé à v5679.js */
    if (t.closest('a')) { return; }
    this.choisir(i, ev);
    void self;
  };
  P.surDouble = function (ev) {
    var ligne = ev.target.closest('.x117-ligne');
    if (!ligne || ev.target.closest('input, a')) { return; }
    this.choisir(Number(ligne.getAttribute('data-i')), null);
    if (this.mode === 'corbeille') { return; }
    this.ouvrir();
  };
  P.surTouche = function (ev) {
    var t = ev.target, k = ev.key, ctrl = ev.ctrlKey || ev.metaKey;
    if (t.closest('.x117-arbre') && t.closest('[data-x117-noeud]')) { this.toucheArbre(ev); return; }
    var saisie = /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName) && t.type !== 'checkbox';
    if (saisie) { if (k === 'Escape' && t === this.champAdresse) { this.formAdresse.hidden = true; this.miettes.hidden = false; this.bTaper.focus(); } return; }
    if (ev.altKey && k === 'ArrowLeft') { ev.preventDefault(); this.agir('precedent'); return; }
    if (ev.altKey && k === 'ArrowRight') { ev.preventDefault(); this.agir('suivant'); return; }
    var dansListe = !!t.closest('.x117-liste');
    var ligne = t.closest('.x117-ligne');
    if (ctrl && !ev.altKey) {
      var raccourcis = { c: 'copier', x: 'couper', v: 'coller', z: 'annuler' };
      var lettre = k.toLowerCase();
      if (raccourcis[lettre]) { ev.preventDefault(); this.lancer(raccourcis[lettre]); return; }
      if (lettre === 'a' && dansListe) { ev.preventDefault(); this.toutSelectionner(true); return; }
    }
    if (k === 'Delete') { ev.preventDefault(); this.lancer(this.mode === 'corbeille' ? 'corbeille-supprimer' : 'supprimer'); return; }
    if (k === 'F2') { ev.preventDefault(); this.lancer('renommer'); return; }
    if ((k === 'F10' && ev.shiftKey) || k === 'ContextMenu') {
      ev.preventDefault();
      var l = ligne || this.lignes()[this.courant];
      if (l) { if (!this.selection[l.getAttribute('data-chemin')]) { this.choisir(Number(l.getAttribute('data-i')), null); } var r = l.getBoundingClientRect(); this.ouvrirMenu(r.left + 24, r.bottom); }
      return;
    }
    if (k === 'Backspace') { ev.preventDefault(); this.parent(); return; }
    if (!ligne) { return; }
    var i = Number(ligne.getAttribute('data-i')), pas = this.vue === 'icones' && this.mode === 'fichiers' ? this.colonnes() : 1;
    var cible = null;
    if (k === 'ArrowDown') { cible = i + pas; } else if (k === 'ArrowUp') { cible = i - pas; }
    else if (k === 'ArrowRight' && pas > 1) { cible = i + 1; } else if (k === 'ArrowLeft' && pas > 1) { cible = i - 1; }
    else if (k === 'Home') { cible = 0; } else if (k === 'End') { cible = this.lignes().length - 1; }
    if (cible !== null) {
      ev.preventDefault();
      cible = Math.max(0, Math.min(this.lignes().length - 1, cible));
      if (ev.shiftKey) { if (this.ancre < 0) { this.ancre = i; } this.choisir(cible, { shiftKey: true, ctrlKey: ctrl }); } else if (ctrl) { this.focaliser(cible); } else { this.choisir(cible, null); }
      return;
    }
    if (k === ' ') { ev.preventDefault(); this.choisir(i, { basculer: true }); return; }
    if (k === 'Enter') { ev.preventDefault(); if (!this.selection[ligne.getAttribute('data-chemin')]) { this.choisir(i, null); } if (this.mode !== 'corbeille') { this.ouvrir(); } return; }
    if (k === 'Escape') { this.toutSelectionner(false); }
  };
  P.colonnes = function () {
    var l = this.lignes();
    if (l.length < 2) { return 1; }
    var y = l[0].offsetTop, n = 0;
    while (n < l.length && l[n].offsetTop === y) { n += 1; }
    return Math.max(1, n);
  };
  P.lancer = function (action) {
    var a = this.actions().filter(function (x) { return x[0] === action; })[0];
    if (action === 'corbeille-supprimer' || action === 'corbeille-restaurer') { this.agir(action); return; }
    if (a && !a[2]) { this.dire(a[1].replace(' ▾', '') + ' : action impossible pour la sélection actuelle.'); return; }
    this.agir(action);
  };

  /* ---------------------------------------------------------------------------- menu clic droit et menus déroulants */
  P.surMenu = function (ev) {
    var ligne = ev.target.closest('.x117-ligne');
    if (!ligne && !ev.target.closest('.x117-liste')) { return; }
    ev.preventDefault();
    if (ligne && !this.selection[ligne.getAttribute('data-chemin')]) { this.choisir(Number(ligne.getAttribute('data-i')), null); }
    if (!ligne) { this.toutSelectionner(false); }
    this.ouvrirMenu(ev.clientX, ev.clientY);
  };
  P.elementsMenu = function () {
    var self = this, items = [];
    if (this.mode === 'corbeille') {
      var n = this.selectionnes().length;
      items.push(['corbeille-restaurer', 'Restaurer', n > 0]);
      if (this.cfg.suppression_definitive) { items.push(['corbeille-supprimer', 'Supprimer définitivement…', n > 0]); }
      return items;
    }
    this.actions().forEach(function (a) {
      if (a[0] === 'nouveau') { self.sousMenu('nouveau').forEach(function (s) { items.push([s[0], s[1], a[2] && s[2]]); }); return; }
      if (a[0] === 'convertir') { self.sousMenu('convertir').forEach(function (s) { items.push([s[0], s[1], a[2] && s[2]]); }); return; }
      if (a[0] === 'ouvrir-avec') { self.sousMenu('ouvrir-avec').forEach(function (s) { items.push([s[0], s[1], a[2] && s[2]]); }); return; }
      items.push([a[0], a[1].replace(' ▾', '…'), a[2], a[3]]);
    });
    return items;
  };
  P.sousMenu = function (nom) {
    var cfg = this.cfg, un = this.selectionnes()[0], e1 = un ? ext(un.nom) : '';
    if (nom === 'nouveau') { return [['nouveau-dossier', 'Nouveau dossier', true], ['nouveau-docx', 'Nouveau document Word', true], ['nouveau-txt', 'Nouveau fichier texte', true]]; }
    if (nom === 'convertir') {
      var c118 = cfg.conversion118, f118 = FORMAT118[e1];
      if (!c118 || !f118) { return [['convertir-pdf', 'Convertir en PDF', VERS_PDF.indexOf(e1) >= 0], ['convertir-docx', 'Convertir en Word (.docx)', e1 === '.pdf']]; }
      var possibles = (c118.cibles || {})[f118] || [];
      return ['pdf', 'docx', 'odt', 'md', 'html', 'rtf'].filter(function (f) { return f !== f118; }).map(function (f) {
        return ['convertir-' + f, LIBELLE118[f], possibles.indexOf(f) >= 0 || (f === 'pdf' && VERS_PDF.indexOf(e1) >= 0)];
      });
    }
    var out = [], ed = cfg.editeur || {}, craft = cfg.craft || {};
    if (ed.traitement && (e1 === '.docx' || e1 === '.pdf')) { out.push(['avec-traitement', e1 === '.pdf' ? 'Application du poste (copie de travail)' : 'Word ou LibreOffice (copie de travail)', true]); }
    if (ed.wordcraft && e1 === '.docx') { out.push(['avec-wordcraft', 'Éditeur intégré (WordCraft)', true]); }
    if (craft.url && craft.apps && craft.apps[e1.slice(1)]) { out.push(['avec-craft', 'Éditeur ' + craft.apps[e1.slice(1)], true]); }
    if (this.genre() === 'nextcloud' && !cfg.poste) { out.push(['avec-nextcloud', 'Ouvrir dans Nextcloud', true]); }
    if (!out.length) { out.push(['avec-aucun', 'Aucune application proposée pour ce fichier', false]); }
    return out;
  };
  P.ouvrirMenu = function (x, y, items, declencheur) {
    var self = this;
    vider(this.menu);
    (items || this.elementsMenu()).forEach(function (it) {
      var b = el('button', { type: 'button', role: 'menuitem', 'class': 'x117-menu-item', 'data-x117': it[0], disabled: !it[2], 'aria-disabled': it[2] ? null : 'true', tabindex: '-1' }, it[1]);
      if (it[3]) { b.appendChild(el('span', { 'class': 'x117-raccourci' }, it[3])); }
      self.menu.appendChild(b);
    });
    this.menu.hidden = false;
    this.menu.x117Declencheur = declencheur || document.activeElement;
    var r = this.menu.getBoundingClientRect();
    var gauche = Math.max(4, Math.min(x, window.innerWidth - r.width - 4)), haut = Math.max(4, Math.min(y, window.innerHeight - r.height - 4));
    this.menu.style.left = gauche + 'px'; this.menu.style.top = haut + 'px';
    var premier = this.menu.querySelector('[role=menuitem]:not([disabled])');
    if (premier) { premier.focus(); }
  };
  P.fermerMenu = function (rendreFocus) {
    if (this.menu.hidden) { return; }
    this.menu.hidden = true;
    if (rendreFocus === false) { return; }
    var d = this.menu.x117Declencheur;
    if (rendreFocus && d && d.focus && document.body.contains(d)) { d.focus(); }
  };
  P.toucheMenu = function (ev) {
    var items = Array.prototype.slice.call(this.menu.querySelectorAll('[role=menuitem]:not([disabled])'));
    var i = items.indexOf(document.activeElement);
    if (ev.key === 'ArrowDown') { ev.preventDefault(); items[(i + 1) % items.length].focus(); }
    else if (ev.key === 'ArrowUp') { ev.preventDefault(); items[(i - 1 + items.length) % items.length].focus(); }
    else if (ev.key === 'Home') { ev.preventDefault(); items[0].focus(); }
    else if (ev.key === 'End') { ev.preventDefault(); items[items.length - 1].focus(); }
    else if (ev.key === 'Escape') { ev.preventDefault(); this.fermerMenu(true); }
    else if (ev.key === 'Tab') { this.fermerMenu(true); }
  };
  P.menuDe = function (b, nom) {
    var r = b.getBoundingClientRect();
    this.ouvrirMenu(r.left, r.bottom + 2, this.sousMenu(nom), b);
  };

  /* ---------------------------------------------------------------------------- actions */
  P.agir = function (action, b) {
    var self = this, sel = this.selectionnes();
    switch (action) {
      case 'precedent': if (this.pos > 0) { this.pos -= 1; this.aller(this.histo[this.pos], false, true); } return;
      case 'suivant': if (this.pos < this.histo.length - 1) { this.pos += 1; this.aller(this.histo[this.pos], false, true); } return;
      case 'parent': this.parent(); return;
      case 'actualiser': if (this.mode === 'corbeille') { this.ouvrirCorbeille(this.corbeille ? this.corbeille.sous : ''); } else { this.aller(this.chemin, false, true); } return;
      case 'dossiers': var ouvert = !this.racine.classList.contains('x117-arbre-ouvert'); this.racine.classList.toggle('x117-arbre-ouvert', ouvert); this.bDossiers.setAttribute('aria-expanded', ouvert ? 'true' : 'false'); if (ouvert) { var n0 = this.arbre.querySelector('[data-x117-noeud][tabindex="0"]'); if (n0) { n0.focus(); } } return;
      case 'taper': this.miettes.hidden = true; this.formAdresse.hidden = false; this.champAdresse.value = this.chemin; this.champAdresse.focus(); this.champAdresse.select(); return;
      case 'vue': this.vue = this.vue === 'details' ? 'icones' : 'details'; memoire('localStorage', CLE_VUE, this.vue); this.rendreBarre(); this.rendreListe(); return;
      case 'volet': this.apercuOuvert = !this.apercuOuvert; this.apercu.hidden = !this.apercuOuvert; this.racine.classList.toggle('x117-avec-apercu', this.apercuOuvert); this.rendreBarre(); this.majBarre(); if (this.apercuOuvert) { this.rendreApercu(); } return;
      case 'ouvrir': this.ouvrir(); return;
      case 'ouvrir-avec': this.menuDe(b, 'ouvrir-avec'); return;
      case 'nouveau': this.menuDe(b, 'nouveau'); return;
      case 'convertir': this.menuDe(b, 'convertir'); return;
      case 'nouveau-dossier': case 'nouveau-docx': case 'nouveau-txt': this.nouveau(action.slice(8)); return;
      case 'convertir-pdf': case 'convertir-docx': case 'convertir-odt': case 'convertir-md': case 'convertir-html': case 'convertir-rtf': this.convertir(action.slice(10)); return;
      case 'analyser-archive': if (window.AX118P && sel[0]) { window.AX118P.analyserArchive(this.cfg.archives118, this.source, sel[0].chemin, function () { self.recharger(true); }); } return;
      case 'avec-traitement': case 'avec-wordcraft': case 'avec-craft': case 'avec-nextcloud': this.ouvrirAvec(action.slice(5)); return;
      case 'renommer': if (sel.length === 1) { this.renommer(sel[0]); } else { this.renommerLot(sel); } return;
      case 'copier': case 'couper': this.retenir(action, sel); return;
      case 'coller': this.coller(); return;
      case 'deplacer': this.deplacerVers(sel); return;
      case 'supprimer': this.supprimer(sel); return;
      case 'annuler': this.annuler(); return;
      case 'zip': this.compresser(sel); return;
      case 'extraire': this.extraire(sel[0]); return;
      case 'partager': this.partager(sel[0]); return;
      case 'signer': this.signer(sel); return;
      case 'proprietes': this.proprietes(sel[0]); return;
      case 'chercher-suite': this.chercher(true); return;
      case 'favori': this.basculerFavori(b); return;
      case 'corbeille': this.ouvrirCorbeille(this.cfg.mode === 'dossier' ? this.cfg.racine : ''); return;
      case 'corbeille-retour': this.aller(this.chemin, false, true); return;
      case 'corbeille-restaurer': this.restaurer(); return;
      case 'corbeille-supprimer': this.supprimerDefinitivement(); return;
      default: void self;
    }
  };
  P.ecrire = function (route, donnees, apres) {
    var self = this;
    donnees.cle = donnees.cle || cle();
    this.dire('En cours…');
    return this.poster(route, donnees).then(function (r) {
      if (!r.ok) { self.dire(erreur(r)); if (r.j && r.j.error === 'element_a_verifier') { self.aVerifier(); } return null; }
      self.dire(r.j.message || 'Fait.');
      if (r.j.partiel) { self.aVerifier(); }
      if (r.j.annulation && r.j.annulation.id) {
        var pile = self.pileAnnuler();
        pile.push(r.j.annulation);
        memoire('sessionStorage', CLE_ANNULER, pile.slice(-20));
      }
      if (apres) { apres(r.j); }
      return r.j;
    }, function () { self.dire('Connexion interrompue : la demande a peut-être été reçue. Actualisez avant de recommencer.'); return null; });
  };
  P.recharger = function (garderMessage) {
    var msg = this.etat.textContent, self = this;
    return this.aller(this.chemin, false, true).then(function () { if (garderMessage) { self.dire(msg); } });
  };
  P.ouvrir = function () {
    var sel = this.selectionnes();
    if (sel.length !== 1) { return; }
    var x = sel[0];
    if (this.mode === 'recherche' && !x.dossier) { this.aller(parentDe(x.chemin)); return; }
    if (x.dossier) { this.aller(x.chemin); return; }
    var lien = this.zone.querySelector('.x117-ligne[data-chemin="' + CSS.escape(x.chemin) + '"] a.d79-doc');
    if (lien) { lien.click(); return; }
    if (!this.apercuOuvert) { this.agir('volet'); } else { this.rendreApercu(); }
  };
  P.ouvrirAvec = function (quoi) {
    var self = this, x = this.selectionnes()[0], cfg = this.cfg;
    if (!x) { return; }
    var q = '?s=' + encodeURIComponent(this.source) + '&p=' + encodeURIComponent(x.chemin);
    if (quoi === 'traitement') { location.href = cfg.editeur.traitement + q; return; }
    if (quoi === 'wordcraft') { location.href = cfg.editeur.wordcraft + q; return; }
    if (quoi === 'craft') { location.href = cfg.craft.url + '?app=' + encodeURIComponent(cfg.craft.apps[ext(x.nom).slice(1)]) + '&s=' + encodeURIComponent(this.source) + '&p=' + encodeURIComponent(x.chemin); return; }
    this.lire('x117/nextcloud', { s: this.source, p: x.chemin }).then(function (r) {
      if (!r.ok || !r.j.url) { self.dire(erreur(r)); return; }
      window.open(r.j.url, '_blank', 'noopener');
    });
  };
  P.retenir = function (mode, sel) {
    var self = this;
    memoire('sessionStorage', CLE_PP, { mode: mode, elements: sel.map(function (x) { return { s: self.source, p: x.chemin, etag: x.etag || '', nom: x.nom }; }) });
    this.dire(pluriel(sel.length, 'élément') + ' ' + (mode === 'copier' ? 'copié' : 'coupé') + (sel.length > 1 ? 's' : '') + ' : ouvrez le dossier de destination puis « Coller » (Ctrl+V).');
    this.rendreListe();
  };
  P.coller = function () {
    var self = this, pp = this.pressePapiers();
    if (!pp) { this.dire('Rien à coller : copiez ou coupez d’abord des éléments.'); return; }
    this.ecrire('x117/coller', { mode: pp.mode === 'couper' ? 'deplacer' : 'copier', elements: pp.elements, s: this.source, p: this.chemin }, function () {
      if (pp.mode === 'couper') { memoire('sessionStorage', CLE_PP, null); }
      self.recharger(true);
    });
  };
  P.deposer = function (elements, dossier, copie) {
    var self = this;
    var memeSource = elements.every(function (x) { return x.s === self.source; });
    this.ecrire('x117/coller', { mode: copie || !memeSource ? 'copier' : 'deplacer', elements: elements, s: this.source, p: dossier }, function () { self.recharger(true); });
  };
  P.nouveau = function (sorte) {
    var self = this, defauts = { dossier: 'Nouveau dossier', docx: 'Nouveau document.docx', txt: 'Nouveau texte.txt' };
    var titres = { dossier: 'Nouveau dossier', docx: 'Nouveau document Word', txt: 'Nouveau fichier texte' };
    var nom = defauts[sorte], fin = nom.lastIndexOf('.');
    dialogue({ titre: titres[sorte], corps: [champ('Nom', { name: 'nom', value: nom, maxlength: '200', required: true }),
      sorte === 'docx' ? el('p', { 'class': 'x117-aide' }, 'Le document reprend le modèle Word approuvé du cabinet s’il y en a un ; sinon il est vierge.') : null],
      boutons: [{ libelle: 'Créer', valeur: 'ok', primaire: true }, { libelle: 'Annuler', valeur: null }], selection: [0, fin > 0 ? fin : nom.length] }).then(function (r) {
      if (!r) { return; }
      self.ecrire('x117/nouveau', { s: self.source, p: self.chemin, sorte: sorte, nom: r.donnees.nom }, function (j) { self.recharger(true).then(function () { self.selectionnerChemin(j.chemin); }); });
    });
  };
  P.selectionnerChemin = function (chemin) {
    var liste = this.entreesAffichees();
    for (var i = 0; i < liste.length; i += 1) { if (liste[i].chemin === chemin) { this.choisir(i, null); return; } }
  };
  P.renommer = function (x) {
    var self = this, fin = x.dossier ? x.nom.length : (x.nom.lastIndexOf('.') > 0 ? x.nom.lastIndexOf('.') : x.nom.length);
    dialogue({ titre: 'Renommer', corps: [champ('Nouveau nom', { name: 'nom', value: x.nom, maxlength: '200', required: true }),
      el('p', { 'class': 'x117-aide' }, 'Un nom déjà pris n’est jamais écrasé.')],
      boutons: [{ libelle: 'Renommer', valeur: 'ok', primaire: true }, { libelle: 'Annuler', valeur: null }], selection: [0, fin] }).then(function (r) {
      if (!r || r.donnees.nom === x.nom) { return; }
      self.ecrire('x117/renommer', { s: self.source, p: x.chemin, etag: x.etag || '', nom: r.donnees.nom }, function (j) { self.recharger(true).then(function () { self.selectionnerChemin(j.chemin); }); });
    });
  };
  P.renommerLot = function (sel) {
    var self = this;
    var dossier = parentDe(sel[0].chemin);
    if (!sel.every(function (x) { return parentDe(x.chemin) === dossier; })) { this.dire('Le renommage par lot porte sur des éléments d’un même dossier.'); return; }
    var modes = el('fieldset', { 'class': 'x117-modes' });
    modes.appendChild(el('legend', null, 'Façon de renommer'));
    [['pieces', 'Numéroter les pièces (« Pièce n° 1 – … »)'], ['remplacer', 'Remplacer un texte'], ['ajouter', 'Ajouter au début ou à la fin']].forEach(function (m, i) {
      var l = el('label'); var r = el('input', { type: 'radio', name: 'mode', value: m[0] }); if (!i) { r.checked = true; } l.appendChild(r); l.appendChild(document.createTextNode(' ' + m[1])); modes.appendChild(l);
    });
    var champs = el('div', { 'class': 'x117-champs' });
    [champ('Premier numéro', { name: 'debut', type: 'number', value: '1', min: '0', max: '99999' }), champ('Texte à remplacer', { name: 'cherche', maxlength: '200' }),
      champ('Remplacer par', { name: 'remplace', maxlength: '200' }), champ('Au début', { name: 'prefixe', maxlength: '200' }), champ('À la fin (avant l’extension)', { name: 'suffixe', maxlength: '200' })].forEach(function (c) { champs.appendChild(c); });
    var apercu = el('ul', { 'class': 'x117-dlg-liste' });
    var elements = sel.map(function (x) { return { chemin: x.chemin, etag: x.etag || '' }; });
    function regle(d) { return { mode: d.mode, debut: d.debut, zeros: 0, garder_nom: true, cherche: d.cherche, remplace: d.remplace, prefixe: d.prefixe, suffixe: d.suffixe }; }
    dialogue({ titre: 'Renommer ' + sel.length + ' éléments', large: true, corps: [modes, champs, el('h3', null, 'Aperçu'), apercu],
      boutons: [{ libelle: 'Voir l’aperçu', valeur: 'apercu' }, { libelle: 'Renommer', valeur: 'ok', primaire: true }, { libelle: 'Annuler', valeur: null }],
      init: function (d) {
        var f = d.querySelector('form');
        f.addEventListener('submit', function (ev) {
          var b = ev.submitter; if (!b || b.getAttribute('data-x117-valeur') !== 'apercu') { return; }
          ev.stopImmediatePropagation(); ev.preventDefault();
          var donnees = {}; Array.prototype.forEach.call(f.querySelectorAll('input'), function (c) { if (c.type === 'radio') { if (c.checked) { donnees[c.name] = c.value; } } else { donnees[c.name] = c.value; } });
          self.poster('apercu', { s: self.source, p: dossier, elements: elements, regle: regle(donnees) }).then(function (r) {
            vider(apercu);
            if (!r.ok) { d.x117Statut.textContent = erreur(r); return; }
            r.j.lignes.forEach(function (l) { apercu.appendChild(el('li', null, l.avant + ' → ' + l.apres + (l.message ? ' (' + l.message + ')' : ''))); });
            d.x117Statut.textContent = r.j.conflits ? r.j.conflits + ' conflit(s) : corrigez avant de renommer.' : 'Aperçu prêt.';
          });
        }, true);
      } }).then(function (r) {
      if (!r || r.valeur !== 'ok') { return; }
      self.ecrire('renommer', { s: self.source, p: dossier, elements: elements, regle: regle(r.donnees) }, function () { self.recharger(true); });
    });
  };
  P.supprimer = function (sel) {
    var self = this;
    dialogue({ titre: 'Mettre à la corbeille', corps: [el('p', null, sel.length > 1 ? 'Ces ' + sel.length + ' éléments iront dans la corbeille :' : 'Cet élément ira dans la corbeille :'),
      liste(sel.map(function (x) { return x.nom + (x.dossier ? ' (dossier)' : ''); })), el('p', { 'class': 'x117-aide' }, 'Rien n’est supprimé définitivement : « Annuler » (Ctrl+Z) ou la corbeille permettent de les restaurer.')],
      boutons: [{ libelle: 'Mettre à la corbeille', valeur: 'ok', primaire: true }, { libelle: 'Annuler', valeur: null }] }).then(function (r) {
      if (!r) { return; }
      self.ecrire('x117/supprimer', { elements: sel.map(function (x) { return { s: self.source, p: x.chemin, etag: x.etag || '' }; }) }, function () { self.recharger(true); });
    });
  };
  P.annuler = function () {
    var self = this, pile = this.pileAnnuler();
    if (!pile.length) { this.dire('Rien à annuler.'); return; }
    var dernier = pile.pop();
    this.poster('x117/annuler', { id: dernier.id, cle: cle() }).then(function (r) {
      if (r.ok || (r.j && r.j.error === 'annulation_introuvable')) { memoire('sessionStorage', CLE_ANNULER, pile); }
      self.dire(r.ok ? r.j.message : erreur(r));
      if (r.ok) { if (self.mode === 'corbeille') { self.ouvrirCorbeille(self.corbeille ? self.corbeille.sous : ''); } else { self.recharger(true); } } else { self.majBarre(); }
    }, function () { self.dire('Connexion interrompue : rien n’est confirmé.'); });
  };
  P.compresser = function (sel) {
    var self = this;
    dialogue({ titre: 'Compresser en .zip', corps: [champ('Nom de l’archive', { name: 'nom', maxlength: '200', placeholder: 'Archive (date et heure)', value: sel.length === 1 ? sel[0].nom.replace(/\.[^.]+$/, '') + '.zip' : '' })],
      boutons: [{ libelle: 'Créer l’archive', valeur: 'ok', primaire: true }, { libelle: 'Annuler', valeur: null }] }).then(function (r) {
      if (!r) { return; }
      self.ecrire('zip', { s: self.source, p: self.chemin, chemins: sel.map(function (x) { return x.chemin; }), nom: r.donnees.nom }, function () { self.recharger(true); });
    });
  };
  P.extraire = function (x) { var self = this; this.ecrire('extraire', { s: this.source, p: x.chemin }, function () { self.recharger(true); }); };
  P.convertir = function (vers) {
    var self = this, x = this.selectionnes()[0];
    if (!x) { return; }
    var corps = [el('p', null, '« ' + x.nom + ' » sera converti ' + ({ pdf: 'en PDF', docx: 'en document Word (.docx)', odt: 'en OpenDocument (.odt)', md: 'en Markdown (.md)', html: 'en page web (.html)', rtf: 'en texte enrichi (.rtf)' }[vers] || '') + '. Le résultat est enregistré à côté ; l’original n’est jamais remplacé.')];
    if (ext(x.nom) === '.pdf') { corps.push(el('p', { 'class': 'x117-aide' }, 'La mise en page est approchée : le document obtenu porte la mention « à relire ». Un PDF scanné passe d’abord par la reconnaissance de caractères.')); }
    else if (this.cfg.conversion118) { corps.push(el('p', { 'class': 'x117-aide' }, 'Le fichier produit est rouvert et son texte comparé à l’original : pièce à valider.')); }
    dialogue({ titre: 'Convertir', corps: corps, boutons: [{ libelle: 'Convertir', valeur: 'ok', primaire: true }, { libelle: 'Annuler', valeur: null }] }).then(function (r) {
      if (!r) { return; }
      self.dire('Conversion en cours (cela peut prendre une minute)…');
      self.ecrire('x117/convertir', { s: self.source, p: x.chemin, vers: vers }, function (j) { self.recharger(true).then(function () { self.selectionnerChemin(j.chemin); }); });
    });
  };
  P.proprietes = function (x) {
    var self = this;
    this.lire('proprietes', { s: this.source, p: x.chemin }).then(function (r) {
      if (!r.ok) { self.dire(erreur(r)); return; }
      var dl = el('dl', { 'class': 'x117-props' }), p = r.j;
      [['Nom', p.nom], ['Emplacement', parentDe(p.chemin)], ['Type', p.dossier ? 'Dossier' : genreFichier(p)], ['Taille', p.dossier ? '—' : taille(p.taille)],
        ['Modifié le', quand(p.modifie)], ['Créé le', p.cree ? quand(p.cree) : 'Non disponible'], ['Auteur', p.auteur || 'Inconnu'],
        ['Note', p.note && p.note.note ? p.note.note : '—']].forEach(function (l) { dl.appendChild(el('dt', null, l[0])); dl.appendChild(el('dd', null, l[1])); });
      dialogue({ titre: 'Propriétés', corps: [dl], boutons: [{ libelle: 'Fermer', valeur: null }] });
    });
  };
  P.deplacerVers = function (sel) {
    var self = this;
    var choix = { chemin: '' };
    var arbre = el('ul', { 'class': 'x117-choix', role: 'tree', 'aria-label': 'Dossier de destination' });
    var depart = this.cfg.racine || '';
    var info = el('p', { 'class': 'x117-aide' }, 'Choisissez le dossier de destination.');
    function noeud(chemin, nom, parentUl) {
      var li = el('li', { role: 'treeitem', 'aria-expanded': 'false' });
      var b = el('button', { type: 'button', 'class': 'x117-choix-b', 'data-chemin': chemin }, '▸ ' + nom);
      var ul = el('ul', { role: 'group', hidden: true });
      li.appendChild(b); li.appendChild(ul); parentUl.appendChild(li);
      b.addEventListener('click', function () {
        Array.prototype.forEach.call(arbre.querySelectorAll('.x117-choix-b'), function (n) { n.removeAttribute('aria-current'); });
        b.setAttribute('aria-current', 'true'); choix.chemin = chemin; info.textContent = 'Destination : ' + chemin;
        if (li.getAttribute('aria-expanded') === 'true') { return; }
        li.setAttribute('aria-expanded', 'true'); ul.hidden = false; b.textContent = '▾ ' + nom;
        self.lire('x117/arbre', { s: self.source, p: chemin }).then(function (r) { if (r.ok) { r.j.dossiers.forEach(function (x) { noeud(x.chemin, x.nom, ul); }); } });
      });
    }
    if (depart) { noeud(depart, this.cfg.mode === 'dossier' ? 'Répertoire du dossier' : nomDe(depart), arbre); } else {
      this.lire('x117/lister', { s: this.source, p: '' }).then(function (r) { if (r.ok) { r.j.entrees.forEach(function (x) { noeud(x.chemin, x.nom, arbre); }); } });
    }
    dialogue({ titre: 'Déplacer ' + pluriel(sel.length, 'élément') + ' vers…', large: true, corps: [arbre, info],
      boutons: [{ libelle: 'Déplacer ici', valeur: 'deplacer', primaire: true }, { libelle: 'Copier ici', valeur: 'copier' }, { libelle: 'Annuler', valeur: null }] }).then(function (r) {
      if (!r || !choix.chemin) { if (r) { self.dire('Aucun dossier de destination choisi : rien n’a été déplacé.'); } return; }
      self.ecrire('x117/coller', { mode: r.valeur === 'copier' ? 'copier' : 'deplacer', elements: sel.map(function (x) { return { s: self.source, p: x.chemin, etag: x.etag || '' }; }), s: self.source, p: choix.chemin },
        function () { self.recharger(true); });
    });
  };
  P.partager = function (x) {
    var self = this, cfg = this.cfg;
    var liens = el('ul', { 'class': 'x117-liens-actifs' });
    var jours = champ('Durée du lien (jours, ' + cfg.lien_max + ' au plus)', { name: 'jours', type: 'number', min: '1', max: String(cfg.lien_max), value: String(cfg.lien_jours), required: true });
    var expire = el('p', { 'class': 'x117-aide' });
    var mdp = champ('Mot de passe (facultatif, 10 caractères au moins)', { name: 'mot_de_passe', type: 'password', autocomplete: 'new-password', maxlength: '200' });
    var resultat = el('div', { 'class': 'x117-lien-cree', hidden: true });
    function majExpire() {
      var n = Number(jours.querySelector('input').value) || 0, d = new Date(); d.setDate(d.getDate() + n);
      expire.textContent = n >= 1 && n <= cfg.lien_max ? 'Le lien expirera le ' + d.toLocaleDateString('fr-FR') + '.' : 'Durée : de 1 à ' + cfg.lien_max + ' jours.';
    }
    function lireLiens(d) {
      self.lire('x117/liens', { s: self.source, p: x.chemin }).then(function (r) {
        vider(liens);
        if (!r.ok) { liens.appendChild(el('li', null, erreur(r))); return; }
        if (!r.j.liens.length) { liens.appendChild(el('li', null, 'Aucun lien actif pour ce fichier.')); }
        r.j.liens.forEach(function (l) {
          var li = el('li', null, 'Lien ' + (l.expiration ? 'valable jusqu’au ' + new Date(l.expiration).toLocaleDateString('fr-FR') : 'sans date') + (l.mot_de_passe ? ', protégé' : '') + ' ');
          var b = el('button', { type: 'button', 'class': 'ax-btn ghost x117-b' }, 'Retirer le lien');
          b.addEventListener('click', function () {
            self.poster('x117/retirer-lien', { s: self.source, p: x.chemin, partage: l.id, cle: cle() }).then(function (r2) { d.x117Statut.textContent = r2.ok ? r2.j.message : erreur(r2); lireLiens(d); });
          });
          li.appendChild(b); liens.appendChild(li);
        });
      });
    }
    dialogue({ titre: 'Partager « ' + x.nom + ' » par lien', large: true,
      corps: [el('p', { 'class': 'x117-aide' }, 'Lien Nextcloud en lecture et téléchargement, avec une date d’expiration obligatoire. Une correspondance confidentielle entre avocats est refusée.'),
        el('h3', null, 'Liens actifs'), liens, el('h3', null, 'Nouveau lien'), jours, expire, mdp, resultat],
      boutons: [{ libelle: 'Créer le lien', valeur: 'creer', primaire: true }, { libelle: 'Fermer', valeur: null }],
      init: function (d) {
        majExpire(); lireLiens(d);
        jours.querySelector('input').addEventListener('input', majExpire);
        var f = d.querySelector('form');
        f.addEventListener('submit', function (ev) {
          ev.stopImmediatePropagation(); ev.preventDefault();
          d.x117Statut.textContent = 'Création du lien…';
          self.poster('x117/partager', { s: self.source, p: x.chemin, jours: jours.querySelector('input').value, mot_de_passe: mdp.querySelector('input').value, cle: cle() }).then(function (r) {
            d.x117Statut.textContent = r.ok ? r.j.message : erreur(r);
            if (!r.ok) { return; }
            vider(resultat); resultat.hidden = false;
            var champLien = el('input', { type: 'text', readonly: true, value: r.j.lien.url, 'aria-label': 'Adresse du lien' });
            var copier = el('button', { type: 'button', 'class': 'ax-btn x117-b' }, 'Copier le lien');
            copier.addEventListener('click', function () {
              champLien.select();
              (navigator.clipboard ? navigator.clipboard.writeText(champLien.value) : Promise.reject()).then(function () { d.x117Statut.textContent = 'Lien copié.'; }, function () { d.x117Statut.textContent = 'Sélectionnez le lien puis Ctrl+C.'; });
            });
            resultat.appendChild(champLien); resultat.appendChild(copier);
            mdp.querySelector('input').value = '';
            lireLiens(d);
          });
        }, true);
      } });
  };
  P.signer = function (sel) {
    var self = this, cfg = this.cfg;
    var dossier = (cfg.dossier && cfg.dossier.id) || (this.reponse && this.reponse.dossier && this.reponse.dossier.id) || '';
    var demande = { dossier: dossier, fichiers: sel.map(function (x) { return { source: self.source, chemin: x.chemin, etag: x.etag || '', nom: x.nom }; }) };
    function lancer() {
      if (window.axiorhubSignature && typeof window.axiorhubSignature.ouvrir === 'function') { window.axiorhubSignature.ouvrir(demande); return true; }
      return false;
    }
    if (lancer()) { return; }
    var indispo = 'La signature électronique n’est pas disponible sur cette installation.';
    if (this.signatureEchec) { this.dire(indispo); return; }
    this.dire('Chargement de la signature électronique…');
    var s = document.createElement('script');   /* chargé à la demande ; absent (404) : message clair, aucun autre effet */
    s.src = cfg.signature;
    s.onload = function () { self.dire(''); if (!lancer()) { self.signatureEchec = true; self.dire(indispo); } };
    s.onerror = function () { self.signatureEchec = true; self.dire(indispo); if (s.parentNode) { s.parentNode.removeChild(s); } };
    document.head.appendChild(s);
  };

  P.basculerFavori = function (b) {
    var self = this, retirer = b && b.getAttribute('aria-pressed') === 'true';
    this.ecrire('favori', { action: retirer ? 'retirer' : 'ajouter', s: this.source, p: this.chemin }, function () { self.rendreFavoris(); });
  };

  /* ---------------------------------------------------------------------------- recherche */
  P.chercher = function (suite) {
    var self = this, q = this.champCherche.value.trim();
    if (!suite) {
      if (q.length < 2) { this.dire('Tapez au moins deux caractères.'); return; }
      this.recherche = { q: q, depart: this.chemin, resultats: [], curseur: null };
    }
    if (!this.chemin) { this.dire('Ouvrez d’abord un dossier.'); return; }
    this.dire('Recherche en cours…');
    this.poster('chercher', { s: this.source, p: this.recherche.depart, q: this.recherche.q, curseur: suite ? this.recherche.curseur : null }).then(function (r) {
      if (!r.ok) { self.dire(erreur(r)); return; }
      self.mode = 'recherche';
      var vus = {};
      self.recherche.resultats.forEach(function (x) { vus[x.chemin] = true; });
      (r.j.resultats || []).forEach(function (x) { if (!vus[x.chemin]) { self.recherche.resultats.push(x); } });
      self.recherche.curseur = r.j.curseur;
      self.selection = {};
      self.majAdresse(); self.rendreBarre(); self.rendreListe(); self.majNav();
      self.dire(pluriel(self.recherche.resultats.length, 'résultat') + (r.j.partiel ? ' (recherche partielle : « Continuer la recherche » pour la suite)' : '') + '. Retour arrière revient au dossier.');
    });
  };

  /* ---------------------------------------------------------------------------- glisser-déposer */
  P.surGlisser = function (ev) {
    var ligne = ev.target.closest && ev.target.closest('.x117-ligne');
    if (!ligne || this.mode !== 'fichiers' && this.mode !== 'recherche') { return; }
    var self = this, chemin = ligne.getAttribute('data-chemin');
    if (!this.selection[chemin]) { this.choisir(Number(ligne.getAttribute('data-i')), null); }
    var els = this.selectionnes().map(function (x) { return { s: self.source, p: x.chemin, etag: x.etag || '' }; });
    ev.dataTransfer.setData('application/x-x117', JSON.stringify(els));
    ev.dataTransfer.effectAllowed = 'copyMove';
  };
  P.surSurvol = function (ev) {
    var cible = ev.target.closest && ev.target.closest('[data-x117-depot]');
    if (!cible || !ev.dataTransfer || Array.prototype.indexOf.call(ev.dataTransfer.types || [], 'application/x-x117') < 0) { return; }
    if (cible.getAttribute('data-x117-depot') === '' && !this.cfg.racine) { return; }
    ev.preventDefault();
    ev.dataTransfer.dropEffect = ev.ctrlKey ? 'copy' : 'move';
    cible.classList.add('x117-cible');
  };
  P.surDepot = function (ev) {
    var cible = ev.target.closest && ev.target.closest('[data-x117-depot]');
    if (!cible) { return; }
    cible.classList.remove('x117-cible');
    var brut = ev.dataTransfer && ev.dataTransfer.getData('application/x-x117');
    if (!brut) { return; }
    ev.preventDefault();
    var els; try { els = JSON.parse(brut); } catch (err) { return; }
    var dossier = cible.getAttribute('data-x117-depot');
    if (!dossier || els.some(function (x) { return x.p === dossier || sous(dossier, x.p); })) { this.dire('Un dossier ne peut pas être déplacé dans lui-même.'); return; }
    this.deposer(els, dossier, ev.ctrlKey);
  };

  /* ---------------------------------------------------------------------------- arborescence (page) */
  P.construireArbre = function () {
    var self = this;
    vider(this.arbre);
    this.arbre.appendChild(el('h2', { 'class': 'x117-arbre-titre' }, 'Dossiers'));
    this.blocFavoris = el('div', { 'class': 'x117-raccourcis' });
    this.arbre.appendChild(this.blocFavoris);
    this.rendreFavoris();
    this.blocRecents = el('div', { 'class': 'x117-raccourcis' });
    this.arbre.appendChild(this.blocRecents);
    this.rendreRecents();
    this.racineArbre = el('ul', { role: 'tree', 'aria-label': 'Répertoire des dossiers du cabinet', 'class': 'x117-tree' });
    this.arbre.appendChild(this.racineArbre);
    this.lire('x117/lister', { s: this.source, p: '' }).then(function (r) {
      if (!r.ok) { self.racineArbre.appendChild(el('li', null, erreur(r))); return; }
      r.j.entrees.forEach(function (x, i) { self.noeud(x, self.racineArbre, 1, i === 0); });
      self.deplierVers(self.chemin);
    });
    var c = el('button', { type: 'button', 'class': 'x117-corbeille-lien', 'data-x117': 'corbeille' }, '🗑 Corbeille');
    this.arbre.appendChild(c);
  };
  P.rendreFavoris = function () {
    var self = this;
    if (!this.blocFavoris) { return; }
    this.lire('favoris', {}).then(function (r) {
      vider(self.blocFavoris);
      self.favoris = (r.ok && r.j.favoris) || [];
      var fav = self.favoris.filter(function (f) { return f.source === self.source; });
      if (self.mode === 'fichiers' && self.reponse) { self.rendreLiens(); }
      if (!fav.length) { return; }
      self.blocFavoris.appendChild(el('h3', null, 'Favoris'));
      var ul = el('ul');
      fav.forEach(function (f) { var li = el('li'); li.appendChild(el('button', { type: 'button', 'class': 'x117-raccourci-b', 'data-x117-aller': f.chemin, 'data-x117-depot': f.chemin }, f.nom || nomDe(f.chemin))); ul.appendChild(li); });
      self.blocFavoris.appendChild(ul);
    });
  };
  P.rendreRecents = function () {
    var self = this;
    if (!this.blocRecents) { return; }
    vider(this.blocRecents);
    var r = (memoire('localStorage', CLE_RECENTS) || []).filter(function (x) { return x.s === self.source && x.p; }).slice(0, 5);
    if (!r.length) { return; }
    this.blocRecents.appendChild(el('h3', null, 'Accès rapide'));
    var ul = el('ul');
    r.forEach(function (x) { var li = el('li'); li.appendChild(el('button', { type: 'button', 'class': 'x117-raccourci-b', 'data-x117-aller': x.p, title: x.p }, nomDe(x.p))); ul.appendChild(li); });
    this.blocRecents.appendChild(ul);
  };
  P.noeud = function (x, ul, niveau, premier) {
    var li = el('li', { role: 'treeitem', 'aria-expanded': 'false', 'aria-level': String(niveau), 'data-x117-noeud': x.chemin, tabindex: premier ? '0' : '-1', 'data-x117-depot': x.chemin });
    var ligne = el('span', { 'class': 'x117-noeud-ligne' });
    ligne.appendChild(el('span', { 'class': 'x117-deplier', 'data-x117-deplier': '', 'aria-hidden': 'true' }, '▸'));
    ligne.appendChild(el('span', { 'class': 'x117-noeud-nom', title: x.dossier_axiorhub ? 'Dossier AxiorHub : ' + x.dossier_axiorhub.libelle : null }, '📁 ' + x.nom));
    li.appendChild(ligne);
    var g = el('ul', { role: 'group', hidden: true });
    li.appendChild(g);
    ul.appendChild(li);
    return li;
  };
  P.deplier = function (li, ouvrir) {
    var self = this, g = li.querySelector(':scope > ul');
    if (!ouvrir) { li.setAttribute('aria-expanded', 'false'); g.hidden = true; li.querySelector('[data-x117-deplier]').textContent = '▸'; return Promise.resolve(); }
    li.setAttribute('aria-expanded', 'true'); g.hidden = false; li.querySelector('[data-x117-deplier]').textContent = '▾';
    if (li.x117Charge) { return li.x117Charge; }
    li.x117Charge = this.lire('x117/arbre', { s: this.source, p: li.getAttribute('data-x117-noeud') }).then(function (r) {
      vider(g);
      if (!r.ok) { li.x117Charge = null; g.appendChild(el('li', { role: 'none', 'class': 'x117-aide' }, erreur(r))); return; }
      if (!r.j.dossiers.length) { li.querySelector('[data-x117-deplier]').textContent = '·'; }
      r.j.dossiers.forEach(function (x) { self.noeud(x, g, Number(li.getAttribute('aria-level')) + 1, false); });
    });
    return li.x117Charge;
  };
  P.deplierVers = function (chemin) {
    var self = this;
    if (!this.racineArbre || !chemin) { return; }
    var noeuds = Array.prototype.slice.call(this.racineArbre.querySelectorAll('[data-x117-noeud]'));
    noeuds.forEach(function (n) { n.removeAttribute('aria-current'); });
    var depart = noeuds.filter(function (n) { return sous(chemin, n.getAttribute('data-x117-noeud')); })
      .sort(function (a, b) { return b.getAttribute('data-x117-noeud').length - a.getAttribute('data-x117-noeud').length; })[0];
    if (!depart) { return; }
    if (depart.getAttribute('data-x117-noeud') === chemin) { depart.setAttribute('aria-current', 'location'); return; }
    this.deplier(depart, true).then(function () { if (depart.querySelector(':scope > ul > [data-x117-noeud]')) { self.deplierVers(chemin); } });
  };
  P.clicArbre = function (ev, li) {
    ev.stopPropagation();
    this.arbre.querySelectorAll('[data-x117-noeud]').forEach(function (n) { n.tabIndex = -1; });
    li.tabIndex = 0;
    if (ev.target.closest('[data-x117-deplier]')) { this.deplier(li, li.getAttribute('aria-expanded') !== 'true'); return; }
    this.aller(li.getAttribute('data-x117-noeud'));
    if (window.matchMedia && window.matchMedia('(max-width: 760px)').matches && this.bDossiers) { this.agir('dossiers'); }
  };
  P.toucheArbre = function (ev) {
    var li = ev.target.closest('[data-x117-noeud]'), k = ev.key;
    var visibles = Array.prototype.slice.call(this.racineArbre.querySelectorAll('[data-x117-noeud]')).filter(function (n) { return n.offsetParent !== null; });
    var i = visibles.indexOf(li), cible = null;
    if (k === 'ArrowDown') { cible = visibles[i + 1]; } else if (k === 'ArrowUp') { cible = visibles[i - 1]; }
    else if (k === 'Home') { cible = visibles[0]; } else if (k === 'End') { cible = visibles[visibles.length - 1]; }
    else if (k === 'ArrowRight') {
      ev.preventDefault();
      if (li.getAttribute('aria-expanded') !== 'true') { this.deplier(li, true); } else { cible = li.querySelector(':scope > ul > [data-x117-noeud]'); }
    } else if (k === 'ArrowLeft') {
      ev.preventDefault();
      if (li.getAttribute('aria-expanded') === 'true') { this.deplier(li, false); } else { cible = li.parentNode.closest('[data-x117-noeud]'); }
    } else if (k === 'Enter' || k === ' ') { ev.preventDefault(); this.aller(li.getAttribute('data-x117-noeud')); return; }
    if (cible) { ev.preventDefault(); visibles.forEach(function (n) { n.tabIndex = -1; }); cible.tabIndex = 0; cible.focus(); }
  };

  /* ---------------------------------------------------------------------------- volet d'aperçu */
  P.rendreApercu = function () {
    var self = this, sel = this.selectionnes(), cfg = this.cfg;
    vider(this.apercu);
    var fermer = this.bouton('volet', 'Fermer le volet', { 'class': 'ax-btn ghost x117-b x117-fermer-volet' });
    this.apercu.appendChild(fermer);
    if (sel.length !== 1) { this.apercu.appendChild(el('p', { 'class': 'x117-aide' }, sel.length ? pluriel(sel.length, 'élément') + ' sélectionnés.' : 'Sélectionnez un fichier pour voir son aperçu et ses propriétés.')); return; }
    var x = sel[0], mine = (this.seqApercu = (this.seqApercu || 0) + 1);
    this.apercu.appendChild(el('h2', { 'class': 'x117-apercu-titre' }, x.nom));
    var nav122 = this.navigationPieces(x);   /* 5.6.122 (CJ6, R29) : rang dans la liste triée, pièce précédente et suivante */
    if (nav122) { this.apercu.appendChild(nav122); }
    var zone = el('div', { 'class': 'x117-apercu-zone' }, 'Chargement…');
    this.apercu.appendChild(zone);
    var dl = el('dl', { 'class': 'x117-props' });
    this.apercu.appendChild(dl);
    var dossier = (cfg.dossier && cfg.dossier.id) || (x.dossier_axiorhub && x.dossier_axiorhub.id) || (this.reponse && this.reponse.dossier && this.reponse.dossier.id) || '';
    this.lire('proprietes', { s: this.source, p: x.chemin }).then(function (r) {
      if (mine !== self.seqApercu || !r.ok) { return; }
      var p = r.j;
      [['Type', p.dossier ? 'Dossier' : genreFichier(p)], ['Taille', p.dossier ? '—' : taille(p.taille)], ['Modifié le', quand(p.modifie)], ['Créé le', p.cree ? quand(p.cree) : 'Non disponible'],
        ['Auteur', p.auteur || 'Inconnu'], ['Note', p.note && p.note.note ? p.note.note : '—']].forEach(function (l) { dl.appendChild(el('dt', null, l[0])); dl.appendChild(el('dd', null, l[1])); });
    });
    if (x.dossier) { vider(zone); zone.appendChild(el('p', { 'class': 'x117-aide' }, 'Dossier : Entrée ou double-clic pour l’ouvrir.')); return; }
    if (!dossier || this.source !== 'nextcloud') { vider(zone); zone.appendChild(el('p', { 'class': 'x117-aide' }, 'Aperçu proposé pour les fichiers des dossiers du cabinet.')); return; }
    fetch(cfg.apercu + '?matter=' + encodeURIComponent(dossier) + '&path=' + encodeURIComponent(x.chemin), { credentials: 'same-origin' }).then(reponse).then(function (r) {
      if (mine !== self.seqApercu) { return; }
      vider(zone);
      var v = r.j || {};
      if (!r.ok) { zone.appendChild(el('p', { 'class': 'x117-aide' }, v.message || 'Aperçu indisponible.')); return; }
      if (v.kind === 'pdf' && v.url) { self.cadrePdf(zone, v.url, x); }
      else if (v.kind === 'image' && v.url) { zone.appendChild(el('img', { src: v.url, alt: x.nom, 'class': 'x117-image' })); }
      else { zone.appendChild(el('p', { 'class': 'x117-aide' }, v.note || 'Aperçu complet dans la fiche du dossier.')); }
      zone.appendChild(el('a', { href: cfg.document + '?path=' + encodeURIComponent(x.chemin) + '&matter=' + encodeURIComponent(dossier) }, 'Ouvrir dans une nouvelle page'));
    }, function () { vider(zone); zone.appendChild(el('p', { 'class': 'x117-aide' }, 'Aperçu indisponible : passez à la pièce suivante.')); });
    if (cfg.m5689) { this.apercu.appendChild(this.boutonBordereau(x, dossier)); }
  };

  /* ---------------------------------------------------------------------------- 5.6.122 (CJ6, R29) : naviguer dans les pièces
     Le volet garde la liste et son tri ; « Pièce précédente / suivante » suit l'ordre affiché (dossiers sautés) ; une pièce illisible ne
     bloque pas la suivante ; la page d'un PDF est retenue pour la séance (sessionStorage) et rendue au retour sur la pièce. */
  var CLE_PAGES = 'x122-pages';
  P.fichiersAffiches = function () { return this.entreesAffichees().filter(function (y) { return !y.dossier; }); };
  P.navigationPieces = function (x) {
    var self = this, fichiers = this.fichiersAffiches(), rang = -1;
    fichiers.forEach(function (y, i) { if (y.chemin === x.chemin) { rang = i; } });
    if (rang < 0 || fichiers.length < 2) { return null; }
    var nav = el('p', { 'class': 'x122-nav-pieces', 'data-x122-rang': String(rang + 1) });
    function aller(j) {
      var cible = fichiers[j], tous = self.entreesAffichees(), k = -1;
      tous.forEach(function (y, i) { if (y.chemin === cible.chemin) { k = i; } });
      if (k >= 0) { self.choisir(k); }
    }
    var prec = el('button', { type: 'button', 'class': 'ax-btn ghost x117-b', 'data-x122-precedente': '', disabled: rang === 0 ? true : null }, '‹ Pièce précédente');
    var suiv = el('button', { type: 'button', 'class': 'ax-btn ghost x117-b', 'data-x122-suivante': '', disabled: rang === fichiers.length - 1 ? true : null }, 'Pièce suivante ›');
    prec.addEventListener('click', function () { aller(rang - 1); });
    suiv.addEventListener('click', function () { aller(rang + 1); });
    nav.appendChild(prec);
    nav.appendChild(el('span', { 'class': 'x122-rang', 'aria-live': 'polite' }, 'Pièce ' + (rang + 1) + ' sur ' + fichiers.length));
    nav.appendChild(suiv);
    return nav;
  };
  P.cadrePdf = function (zone, url, x) {
    var pages = memoire('sessionStorage', CLE_PAGES) || {}, cle122 = this.source + '|' + x.chemin, page = parseInt(pages[cle122], 10) || 1;
    var ligne = el('p', { 'class': 'x122-page' }), champ = el('input', { type: 'number', min: '1', value: String(page), 'data-x122-page': '', 'aria-label': 'Page affichée' });
    var cadre = el('iframe', { src: url + '#page=' + page, title: 'Aperçu : ' + x.nom, 'class': 'x117-cadre' });
    champ.addEventListener('change', function () {
      var n = Math.max(1, parseInt(champ.value, 10) || 1), p = memoire('sessionStorage', CLE_PAGES) || {};
      p[cle122] = n; memoire('sessionStorage', CLE_PAGES, p);
      cadre.src = url + '#page=' + n;
    });
    var lab = el('label', null, 'Page ');
    lab.appendChild(champ);
    ligne.appendChild(lab);
    zone.appendChild(ligne);
    zone.appendChild(cadre);
  };
  P.boutonBordereau = function (x, dossier) {
    var self = this, b = el('button', { type: 'button', 'class': 'ax-btn ghost x117-b', 'data-x122-bordereau': '' }, 'Ajouter au bordereau');
    if (x.dossier || !dossier || this.source !== 'nextcloud') { b.hidden = true; return b; }
    b.addEventListener('click', function () {
      fetch(self.cfg.m5689 + 'contentieux/pieces?dossier=' + encodeURIComponent(dossier), { credentials: 'same-origin', cache: 'no-store' }).then(reponse).then(function (r) {
        var max = 0;
        ((r.ok && r.j.pieces) || []).forEach(function (p) { var n = parseInt(String(p.numero || ''), 10); if (p.cote === 'cabinet' && n > max) { max = n; } });
        var numero = el('input', { type: 'text', name: 'numero', value: String(max + 1), required: true, 'aria-label': 'Numéro de pièce' });
        var titre = el('input', { type: 'text', name: 'titre', value: x.nom.replace(/\.[^.]+$/, ''), 'aria-label': 'Intitulé' });
        dialogue({ titre: 'Ajouter « ' + x.nom + ' » au bordereau', corps: [el('label', null, 'Numéro '), numero, el('label', null, 'Intitulé '), titre,
          el('p', { 'class': 'x117-aide' }, 'La pièce entre au registre des pièces du dossier (cote du cabinet), avec l’empreinte du fichier relue sur le serveur. Rien n’est communiqué.')],
          boutons: [{ libelle: 'Ajouter', valeur: 'ok', primaire: true }, { libelle: 'Annuler', valeur: null }] }).then(function (v) {
          if (!v || v.valeur !== 'ok') { return; }
          var num122 = String(v.donnees.numero || '').trim(), tit122 = String(v.donnees.titre || '').trim();
          fetch(self.cfg.m5689 + 'contentieux/pieces/ajouter', { method: 'POST', credentials: 'same-origin', cache: 'no-store',
            headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': meta('axiorhub-csrf') },
            body: JSON.stringify({ dossier: dossier, cle: cle(), cote: 'cabinet', numero: num122, titre: tit122, path: x.chemin }) }).then(reponse).then(function (a) {
            self.dire(a.ok ? 'Pièce n° ' + num122 + ' ajoutée au bordereau.' : erreur(a));
          });
        });
      });
    });
    return b;
  };

  /* ---------------------------------------------------------------------------- corbeille */
  P.ouvrirCorbeille = function (sousChemin) {
    var self = this;
    this.dire('Lecture de la corbeille…');
    this.lire('x117/corbeille', { s: this.source, p: sousChemin || '' }).then(function (r) {
      if (!r.ok) { self.dire(erreur(r)); return; }
      self.mode = 'corbeille';
      self.corbeille = r.j;
      self.filtreCorbeille = self.filtreCorbeille || '';
      self.selection = {}; self.ancre = -1; self.courant = 0;
      self.triCorbeille = self.triCorbeille || { champ: 'supprime_le', sens: -1 };
      self.majAdresse(); self.rendreBarre(); self.rendreListe(); self.majNav(); self.majUrl();
      vider(self.liens);
      self.liens.appendChild(el('p', { 'class': 'x117-aide' }, r.j.note + (r.j.partiel ? ' Liste partielle : trop de dossiers à parcourir, ouvrez la corbeille d’un dossier précis.' : '')));
      self.dire(r.j.entrees.length ? pluriel(r.j.entrees.length, 'élément') + ' dans la corbeille.' : 'La corbeille est vide.');
    }, function () { self.dire('Serveur injoignable : la corbeille n’a pas pu être lue.'); });
  };
  P.corbeilleAffichee = function () {
    if (!this.corbeille) { return []; }
    var f = this.filtreCorbeille, t = this.triCorbeille || { champ: 'supprime_le', sens: -1 };
    var l = this.corbeille.entrees.filter(function (x) { return !f || (f === '-' ? !x.dossier_axiorhub : (x.dossier_axiorhub && x.dossier_axiorhub.id === f)); })
      .map(function (x) { return Object.assign({}, x, { chemin: x.id }); });
    l.sort(function (a, b) {
      var va = t.champ === 'taille' ? (a.taille || 0) : String(a[t.champ] || '').toLocaleLowerCase('fr'), vb = t.champ === 'taille' ? (b.taille || 0) : String(b[t.champ] || '').toLocaleLowerCase('fr');
      return (va < vb ? -1 : va > vb ? 1 : 0) * t.sens;
    });
    return l;
  };
  P.rendreBarreCorbeille = function () {
    var self = this;
    this.barre.appendChild(this.bouton('corbeille-retour', '← Retour aux fichiers'));
    this.barre.appendChild(this.bouton('corbeille-restaurer', 'Restaurer', { disabled: true }));
    if (this.cfg.suppression_definitive) { var b = this.bouton('corbeille-supprimer', 'Supprimer définitivement…', { disabled: true }); b.classList.add('x117-danger'); this.barre.appendChild(b); }
    this.barre.appendChild(this.bouton('annuler', 'Annuler', { disabled: !this.pileAnnuler().length, title: 'Annuler (Ctrl+Z)' }));
    var dossiers = {};
    (this.corbeille ? this.corbeille.entrees : []).forEach(function (x) { if (x.dossier_axiorhub) { dossiers[x.dossier_axiorhub.id] = x.dossier_axiorhub.libelle; } });
    var ids = Object.keys(dossiers);
    if (ids.length && this.cfg.mode === 'cabinet') {
      var l = el('label', { 'class': 'x117-champ x117-filtre' }, 'Dossier client ');
      var s = el('select', { 'data-x117-filtre-dossier': '' });
      s.appendChild(el('option', { value: '' }, 'Tous'));
      ids.sort().forEach(function (k) { var o = el('option', { value: k }, dossiers[k]); if (k === self.filtreCorbeille) { o.selected = true; } s.appendChild(o); });
      s.appendChild(el('option', { value: '-' }, 'Hors dossier client'));
      l.appendChild(s);
      this.barre.appendChild(l);
    }
  };
  P.majBarreCorbeille = function () {
    var n = this.selectionnes().length;
    var r = this.barre.querySelector('[data-x117="corbeille-restaurer"]'), s = this.barre.querySelector('[data-x117="corbeille-supprimer"]'), a = this.barre.querySelector('[data-x117="annuler"]');
    if (r) { r.disabled = !n; } if (s) { s.disabled = !n; } if (a) { a.disabled = !this.pileAnnuler().length; }
    this.compte.textContent = n ? pluriel(n, 'élément') + ' sélectionné' + (n > 1 ? 's' : '') : '';
    var tout = this.zone.querySelector('[data-x117-tout]');
    if (tout) { var total = this.entreesAffichees().length; tout.checked = total > 0 && n === total; tout.indeterminate = n > 0 && n < total; }
  };
  P.rendreCorbeille = function () {
    var self = this, liste = this.corbeilleAffichee(), t = this.triCorbeille;
    var table = el('table', { 'class': 'x117-table x117-table-corbeille' });
    table.appendChild(el('caption', { 'class': 'x117-masque' }, 'Contenu de la corbeille'));
    var thead = el('thead'), tr = el('tr');
    var th0 = el('th', { scope: 'col', 'class': 'x117-col-case' });
    th0.appendChild(el('input', { type: 'checkbox', 'data-x117-tout': '', 'aria-label': 'Tout sélectionner' }));
    tr.appendChild(th0);
    [['nom', 'Nom'], ['origine', 'Emplacement d’origine'], ['supprime_le', 'Supprimé le'], ['auteur', 'Par'], ['taille', 'Taille']].forEach(function (c) {
      var actif = t.champ === c[0];
      var th = el('th', { scope: 'col', 'class': 'x117-col-' + c[0], 'aria-sort': actif ? (t.sens > 0 ? 'ascending' : 'descending') : null });
      var b = el('button', { type: 'button', 'class': 'x117-tri', 'data-x117-tri-corbeille': c[0] }, c[1] + (actif ? (t.sens > 0 ? ' ▲' : ' ▼') : ''));
      b.addEventListener('click', function () { self.triCorbeille = { champ: c[0], sens: t.champ === c[0] ? -t.sens : 1 }; self.rendreListe(); });
      th.appendChild(b); tr.appendChild(th);
    });
    thead.appendChild(tr); table.appendChild(thead);
    var tbody = el('tbody');
    liste.forEach(function (x, i) {
      var ligne = el('tr', { 'class': 'x117-ligne', 'data-i': String(i), 'data-chemin': x.id, tabindex: i === self.courant ? '0' : '-1', 'aria-selected': self.selection[x.id] ? 'true' : 'false' });
      var td0 = el('td', { 'class': 'x117-col-case' });
      var c = el('input', { type: 'checkbox', 'data-x117-case': '', tabindex: '-1', 'aria-label': 'Sélectionner ' + x.nom });
      c.checked = !!self.selection[x.id];
      td0.appendChild(c); ligne.appendChild(td0);
      var tdn = el('td', { 'class': 'x117-col-nom' });
      tdn.appendChild(el('span', { 'class': 'x117-icone', 'aria-hidden': 'true' }, icone(x)));
      tdn.appendChild(el('span', { 'class': 'x117-nom' }, x.nom));
      ligne.appendChild(tdn);
      var tdo = el('td', { 'class': 'x117-col-origine' }, parentDe(x.origine));
      if (x.dossier_axiorhub) { tdo.appendChild(el('span', { 'class': 'x117-badge', title: x.dossier_axiorhub.libelle }, x.dossier_axiorhub.id)); }
      ligne.appendChild(tdo);
      ligne.appendChild(el('td', { 'class': 'x117-col-supprime_le' }, quand(x.supprime_le)));
      ligne.appendChild(el('td', { 'class': 'x117-col-auteur' }, x.auteur || 'Inconnu'));
      ligne.appendChild(el('td', { 'class': 'x117-col-taille' }, x.dossier && !x.taille ? '—' : taille(x.taille)));
      tbody.appendChild(ligne);
    });
    table.appendChild(tbody);
    this.zone.appendChild(table);
    if (!liste.length) { this.zone.appendChild(el('p', { 'class': 'x117-vide' }, 'La corbeille est vide.')); }
    this.majBarreCorbeille();
  };
  P.restaurer = function () {
    var self = this, sel = this.selectionnes();
    if (!sel.length) { return; }
    this.ecrire('x117/restaurer', { s: this.source, ids: sel.map(function (x) { return x.id; }) }, function () {
      var m = self.etat.textContent;
      self.ouvrirCorbeille(self.corbeille ? self.corbeille.sous : '');
      setTimeout(function () { self.dire(m); }, 400);
    });
  };
  P.supprimerDefinitivement = function () {
    var self = this, sel = this.selectionnes();
    if (!sel.length || !this.cfg.suppression_definitive) { return; }
    this.poster('x117/preparer-suppression', { s: this.source, ids: sel.map(function (x) { return x.id; }) }).then(function (r) {
      if (!r.ok) { self.dire(erreur(r)); return; }
      var prep = r.j, fin = Date.now() + prep.secondes * 1000;
      var lignes = prep.elements.map(function (x) { return x.nom + ' — ' + (x.dossier ? 'dossier' : taille(x.taille)) + ' — ' + parentDe(x.origine); });
      /* Première validation : liste des éléments et de leur taille */
      dialogue({ titre: 'Supprimer définitivement ?', large: true, corps: [el('p', { 'class': 'x117-alerte' }, prep.avertissement), liste(lignes, 30),
        el('p', null, 'Total : ' + taille(prep.total) + '.')],
        boutons: [{ libelle: 'Continuer', valeur: 'ok', danger: true }, { libelle: 'Annuler', valeur: null }],
        init: function (d, fini) { d.x117Minuteur = setInterval(function () { if (Date.now() > fin) { fini(null); self.dire('Confirmation expirée : rien n’a été supprimé.'); } }, 1000); } }).then(function (r1) {
        if (!r1) { return; }
        /* Seconde validation : le mot SUPPRIMER tapé, puis « Supprimer définitivement » */
        var compte = el('p', { 'class': 'x117-aide', 'aria-live': 'off' });
        dialogue({ titre: 'Confirmer la suppression définitive', corps: [el('p', null, 'Pour confirmer, tapez le mot ' + prep.mot + ' en majuscules.'),
          champ('Mot de confirmation', { name: 'mot', autocomplete: 'off', spellcheck: 'false', 'aria-describedby': '' }), compte],
          boutons: [{ libelle: 'Supprimer définitivement', valeur: 'ok', danger: true, desactive: true }, { libelle: 'Annuler', valeur: null }],
          init: function (d, fini) {
            var champMot = d.querySelector('input[name=mot]'), bt = d.querySelector('[data-x117-valeur="ok"]');
            champMot.addEventListener('input', function () { bt.disabled = champMot.value.trim() !== prep.mot; });
            var tic = function () {
              var reste = Math.round((fin - Date.now()) / 1000);
              if (reste <= 0) { fini(null); self.dire('Confirmation expirée : rien n’a été supprimé.'); return; }
              compte.textContent = 'Cette boîte se ferme d’elle-même dans ' + reste + ' s.';
            };
            tic(); d.x117Minuteur = setInterval(tic, 1000);
          } }).then(function (r2) {
          if (!r2) { return; }
          self.poster('x117/supprimer-definitivement', { s: self.source, jeton: prep.jeton, mot: r2.donnees.mot, cle: cle() }).then(function (r3) {
            self.dire(r3.ok ? r3.j.message : erreur(r3));
            if (r3.ok) { var m = r3.j.message; self.ouvrirCorbeille(self.corbeille ? self.corbeille.sous : ''); setTimeout(function () { self.dire(m); }, 400); }
          });
        });
      });
    });
  };

  /* ------------------------------------------------------------------------------------------------ démarrage */
  function demarrer() {
    Array.prototype.forEach.call(document.querySelectorAll('.x117[data-x117-config]'), function (n) {
      if (n.x117) { return; }
      n.x117 = new Explorateur(n);
    });
  }
  if (document.readyState === 'loading') { document.addEventListener('DOMContentLoaded', demarrer); } else { demarrer(); }
}());
