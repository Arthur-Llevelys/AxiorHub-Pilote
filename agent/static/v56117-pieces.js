/* AxiorHub 5.6.117 (lot H) — « Pièces au soutien d'un acte » dans la carte de l'assistant (et de la page Missions).
   Contrat avec v567.js : card(m, c) appelle window.axiorhubPieces56117.carte(m, c) pour une carte de nature « pieces56117 ».
   Étapes : dossier (si la demande n'en nomme pas) → acte (pièce jointe, ou derniers actes du dossier) → tableau à valider (trouvée, doute,
   manquante, exclue ; autre fichier, annexes, exclusion) → question du format (trois choix et options, préférence du cabinet) → préparation
   en arrière-plan (progression) → compte rendu, « Préparer la communication » et « Signer… ». Le serveur (/api440/m56117/pieces/…) relit
   droits, fichiers et version à chaque geste ; rien n'est produit avant la validation, rien n'est envoyé. Aucun HTML venant du serveur n'est
   injecté : tout passe par textContent. */
(function (root) {
  'use strict';
  if (root.axiorhubPieces56117) { return; }
  var document = root.document;
  function meta(n) { var m = document.querySelector('meta[name="' + n + '"]'); return m ? m.getAttribute('content') : ''; }
  function config() {
    try { return JSON.parse((document.querySelector('#ws-ai-config') || {}).textContent || '{}'); } catch (e) { return {}; }
  }
  var cfg = config();
  var prefix = cfg.prefix || meta('axiorhub-prefix') || '', csrf = cfg.csrf || meta('axiorhub-csrf') || '';
  var n = 0;

  function el(tag, attrs, enfants) {
    var x = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      var v = attrs[k];
      if (k === 'text') { x.textContent = v; } else if (v !== null && v !== undefined && v !== false) { x.setAttribute(k, v === true ? '' : v); }
    });
    (enfants || []).forEach(function (c) { if (c) { x.appendChild(typeof c === 'string' ? document.createTextNode(c) : c); } });
    return x;
  }
  function bouton(texte, classe, action) {
    var b = el('button', { type: 'button', 'class': classe || 'ax-btn ghost', text: texte });
    b.addEventListener('click', action);
    return b;
  }
  function cle() {
    if (root.crypto && root.crypto.randomUUID) { return root.crypto.randomUUID(); }
    var a = new Uint8Array(16); root.crypto.getRandomValues(a);
    return Array.prototype.map.call(a, function (x) { return ('0' + x.toString(16)).slice(-2); }).join('');
  }
  function api(chemin, corps) {
    var opts = { method: corps === undefined ? 'GET' : 'POST', credentials: 'same-origin', headers: {} };
    if (corps !== undefined) { opts.headers = { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }; opts.body = JSON.stringify(corps); }
    return fetch(prefix + '/api440/m56117/pieces/' + chemin, opts).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (d) { return { ok: r.ok, statut: r.status, donnees: d || {} }; });
    }, function () { return { ok: false, statut: 0, donnees: { message: 'Connexion au serveur interrompue : réessayez.' } }; });
  }
  function nomDe(chemin) { return String(chemin || '').split('/').pop(); }
  function dateFr(iso) {
    var m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(iso || ''));
    if (!m) { return ''; }
    var mois = ['janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août', 'septembre', 'octobre', 'novembre', 'décembre'];
    var j = parseInt(m[3], 10);
    return (j === 1 ? '1er' : String(j)) + ' ' + mois[parseInt(m[2], 10) - 1] + ' ' + m[1];
  }
  var LIBELLES = { trouvee: 'Trouvée', doute: 'Doute : à choisir', manquante: 'Manquante', exclue: 'Exclue' };

  /* ------------------------------------------------------------------------------------------------ une carte */
  function Carte(m, zone) {
    this.m = m; this.zone = zone; this.p = m.pieces || {}; this.etat = null; this.minuteur = null; this.occupe = false;
    this.statut = el('p', { 'class': 'p117h-statut', role: 'status', 'aria-live': 'polite' });
    this.corps = el('div', { 'class': 'p117h-corps' });
    zone.appendChild(this.corps); zone.appendChild(this.statut);
  }
  var C = Carte.prototype;
  C.dire = function (t) { this.statut.textContent = t || ''; };
  C.vider = function () { while (this.corps.firstChild) { this.corps.removeChild(this.corps.firstChild); } };
  C.demarrer = function () { if (this.p.preparation) { this.chargerPreparation(); } else { this.chargerDemande(); } };
  C.envoyer = function (chemin, corps, ensuite) {
    var self = this;
    if (this.occupe) { return; }
    this.occupe = true; this.zone.setAttribute('aria-busy', 'true');
    api(chemin, corps).then(function (r) {
      self.occupe = false; self.zone.removeAttribute('aria-busy');
      if (!r.ok) {
        self.dire(r.donnees.message || 'Action impossible.');
        if (r.statut === 409 && self.p.preparation) { self.chargerPreparation(r.donnees.message); }
        return;
      }
      ensuite(r.donnees);
    });
  };

  /* --- demande : dossier, puis acte */
  C.chargerDemande = function () {
    var self = this;
    this.dire('Chargement…');
    api('demandes/' + encodeURIComponent(this.p.demande)).then(function (r) {
      if (!r.ok) { self.dire(r.donnees.message || 'Demande introuvable.'); return; }
      self.dire('');
      (root.axh134Saisie || function (c, f) { f(); })(self.corps, function () { self.rendreDemande(r.donnees); });
    });
  };
  C.rendreDemande = function (d) {
    var self = this;
    if (d.preparation) { this.p.preparation = d.preparation; this.p.dossier = d.dossier; this.chargerPreparation(); return; }
    this.vider();
    if (d.message) { this.corps.appendChild(el('p', { 'class': 'p117h-alerte', text: d.message })); }
    if (d.piece_jointe) { this.corps.appendChild(el('p', { 'class': 'p117h-note', text: 'Acte joint : ' + d.piece_jointe })); }
    if (!d.dossier) {
      var id = 'p117h-dossier-' + (++n);
      var s = el('select', { id: id, 'class': 'p117h-select' }, [el('option', { value: '', text: 'Choisir…' })]);
      (d.dossiers || []).forEach(function (x) { s.appendChild(el('option', { value: x.id, text: x.libelle })); });
      var ok = bouton('Continuer', 'ax-btn', function () {
        if (!s.value) { self.dire('Choisissez le dossier.'); s.focus(); return; }
        self.envoyer('demandes/' + encodeURIComponent(d.demande) + '/dossier', { dossier: s.value }, function (x) { self.rendreDemande(x); });
      });
      this.corps.appendChild(el('div', { 'class': 'p117h-champ' }, [el('label', { 'for': id, text: 'Dans quel dossier se trouvent les pièces ?' }), s, ok]));
      return;
    }
    var actes = d.actes || [];
    if (!actes.length) {
      this.corps.appendChild(el('p', { 'class': 'p117h-alerte', text: 'Aucun acte trouvé dans le dossier « ' + (d.dossier_libelle || d.dossier) + ' » : joignez les conclusions, l’assignation ou la requête à votre demande.' }));
      return;
    }
    var fs = el('fieldset', { 'class': 'p117h-actes' }, [el('legend', { text: 'De quel acte faut-il préparer les pièces ? Derniers actes du dossier :' })]);
    actes.forEach(function (a, i) {
      var rid = 'p117h-acte-' + (++n);
      var r = el('input', { type: 'radio', name: 'p117h-acte-' + d.demande, id: rid, value: a.chemin });
      if (i === 0) { r.checked = true; }
      fs.appendChild(el('div', { 'class': 'p117h-choix' }, [r, el('label', { 'for': rid, text: a.rel + (a.modifie ? ' · ' + dateFr(a.modifie) : '') })]));
    });
    this.corps.appendChild(fs);
    this.corps.appendChild(bouton('Lire le bordereau de cet acte', 'ax-btn', function () {
      var c = fs.querySelector('input:checked');
      if (!c) { self.dire('Choisissez l’acte.'); return; }
      self.dire('Lecture du bordereau…');
      self.envoyer('demandes/' + encodeURIComponent(d.demande) + '/acte', { chemin: c.value }, function (x) { self.dire(''); self.rendreDemande(x); });
    }));
  };

  /* --- préparation */
  C.url = function (suite) { return encodeURIComponent(this.p.dossier) + '/' + encodeURIComponent(this.p.preparation) + (suite ? '/' + suite : ''); };
  C.chargerPreparation = function (avis) {
    var self = this;
    api(this.url()).then(function (r) {
      if (!r.ok) { self.dire(r.donnees.message || 'Préparation introuvable.'); return; }
      (root.axh134Saisie || function (c, f) { f(); })(self.corps, function () { self.rendre(r.donnees); });
      if (avis) { self.dire(avis); }
    });
  };
  C.rendre = function (v) {
    this.etat = v; this.vider();
    if (this.minuteur) { clearTimeout(this.minuteur); this.minuteur = null; }
    if (v.etat === 'a_valider') { this.rendreTableau(v); } else if (v.etat === 'validee') { this.rendreFormat(v); }
    else if (v.etat === 'en_attente' || v.etat === 'en_cours') { this.rendreProgression(v); } else if (v.etat === 'terminee') { this.rendreResultat(v); }
    else { this.rendreInterruption(v); }
  };
  C.modifier = function (ligne, action, chemin) {
    var self = this;
    this.envoyer(this.url('modifier'), { version: this.etat.version, ligne: ligne.rang, action: action, chemin: chemin || '' }, function (v) {
      self.rendre(v);
      var cible = self.corps.querySelector('[data-rang="' + ligne.rang + '"] h4');
      if (cible) { cible.setAttribute('tabindex', '-1'); cible.focus({ preventScroll: false }); }
      self.dire('Pièce n° ' + ligne.numero + ' : ' + LIBELLES[(v.lignes.filter(function (x) { return x.rang === ligne.rang; })[0] || {}).etat || ''] + '.');
    });
  };
  C.rendreTableau = function (v) {
    var self = this, c = v.comptes || {};
    var acte = v.acte || {};
    this.corps.appendChild(el('p', { 'class': 'p117h-entete', text: 'Bordereau lu dans « ' + (acte.nom || 'l’acte') + ' » : ' + v.total_lignes + ' pièce' + (v.total_lignes > 1 ? 's' : '') +
      (acte.juridiction ? ' · ' + acte.juridiction : '') + '.' }));
    if (acte.ocr) { this.corps.appendChild(el('p', { 'class': 'p117h-note', text: 'Acte numérisé : bordereau lu par reconnaissance de caractères, vérifiez les intitulés.' })); }
    if (!acte.section) { this.corps.appendChild(el('p', { 'class': 'p117h-note', text: 'Aucune section « Bordereau » ou « Pièces communiquées » reconnue : seules les lignes « Pièce n° … » ont été lues.' })); }
    if ((acte.doublons || []).length) { this.corps.appendChild(el('p', { 'class': 'p117h-alerte', text: 'Numéro écrit deux fois dans le bordereau : ' + acte.doublons.join(', ') + ' (seule la première ligne est reprise).' })); }
    this.corps.appendChild(el('p', { 'class': 'p117h-comptes', text: [c.trouvee + ' trouvée(s)', c.doute + ' en doute', c.manquante + ' manquante(s)', c.exclue + ' exclue(s)'].join(' · ') }));
    var liste = el('ol', { 'class': 'p117h-lignes', 'aria-label': 'Tableau des pièces à valider' });
    v.lignes.forEach(function (l) { liste.appendChild(self.ligne(l, v)); });
    this.corps.appendChild(liste);
    if ((v.non_comprises || []).length) {
      var d = el('details', { 'class': 'p117h-non-comprises' }, [el('summary', { text: v.non_comprises.length + ' ligne(s) du bordereau non comprise(s)' })]);
      var ul = el('ul');
      v.non_comprises.forEach(function (t) { ul.appendChild(el('li', { text: t })); });
      d.appendChild(ul);
      if (v.ia_permise) {
        d.appendChild(bouton('Proposer une lecture de ces lignes (IA, à vérifier)', 'ax-btn ghost', function () {
          self.dire('Lecture demandée au modèle…');
          self.envoyer(self.url('ia'), { version: v.version }, function (x) { self.rendre(x); self.dire('Propositions ajoutées : chacune est marquée « à vérifier ».'); });
        }));
      } else {
        d.appendChild(el('p', { 'class': 'p117h-note', text: 'L’IA est en pause : ces lignes restent à reprendre à la main (choisissez le fichier dans la pièce voisine ou complétez l’acte).' }));
      }
      this.corps.appendChild(d);
    }
    var valider = bouton('Valider le tableau', 'ax-btn p117h-principal', function () {
      if (v.comptes.doute) { self.dire('Choisissez un fichier ou excluez chaque pièce en doute avant de valider.'); return; }
      self.dire('Relecture des fichiers retenus…');
      self.envoyer(self.url('valider'), { version: v.version }, function (x) { self.rendre(x); self.dire('Tableau validé. Choisissez le format.'); var f = self.corps.querySelector('legend'); if (f) { f.setAttribute('tabindex', '-1'); f.focus(); } });
    });
    this.corps.appendChild(el('div', { 'class': 'p117h-pied' }, [valider, el('span', { 'class': 'p117h-note', text: 'Rien n’est produit avant votre validation.' })]));
  };
  C.ligne = function (l, v) {
    var self = this;
    var li = el('li', { 'class': 'p117h-ligne', 'data-etat': l.etat, 'data-rang': String(l.rang) });
    var titre = 'Pièce n° ' + l.numero + ' – ' + l.intitule;
    li.appendChild(el('h4', { 'class': 'p117h-titre', text: titre }));
    var meta = el('p', { 'class': 'p117h-meta' }, [el('span', { 'class': 'p117h-etat p117h-etat-' + l.etat, text: LIBELLES[l.etat] || l.etat })]);
    if (l.a_verifier) { meta.appendChild(el('span', { 'class': 'p117h-etat p117h-etat-ia', text: 'À vérifier (lecture de l’IA)' })); }
    if (l.groupee) { meta.appendChild(el('span', { 'class': 'p117h-etiquette', text: 'Pièce regroupée' })); }
    li.appendChild(meta);
    if (l.raison) { li.appendChild(el('p', { 'class': 'p117h-raison', text: l.raison })); }
    if (l.fichiers.length) {
      var ul = el('ul', { 'class': 'p117h-fichiers', 'aria-label': 'Fichiers retenus pour la pièce n° ' + l.numero });
      l.fichiers.forEach(function (ch) {
        var item = el('li', {}, [el('span', { 'class': 'p117h-nom', text: nomDe(ch) })]);
        if (l.etat !== 'exclue') { item.appendChild(bouton('Retirer', 'ax-btn ghost p117h-petit', function () { self.modifier(l, 'retirer', ch); })); }
        ul.appendChild(item);
      });
      li.appendChild(ul);
    }
    if (l.etat === 'doute' && l.candidats.length) {
      var choix = el('div', { 'class': 'p117h-candidats', role: 'group', 'aria-label': 'Fichiers possibles pour la pièce n° ' + l.numero });
      l.candidats.slice(0, 4).forEach(function (cd) {
        var b = bouton('Choisir « ' + cd.nom + ' »', 'ax-btn ghost p117h-candidat', function () { self.modifier(l, 'choisir', cd.chemin); });
        choix.appendChild(el('div', {}, [b, el('span', { 'class': 'p117h-note', text: cd.raisons.join(', ') })]));
      });
      li.appendChild(choix);
    }
    var actions = el('div', { 'class': 'p117h-actions' });
    if (l.etat !== 'exclue') {
      actions.appendChild(this.selecteur(l, v));
      actions.appendChild(bouton('Exclure', 'ax-btn ghost p117h-petit', function () { self.modifier(l, 'exclure'); }));
    } else if (l.reintegrable !== false) {
      actions.appendChild(bouton('Réintégrer', 'ax-btn ghost p117h-petit', function () { self.modifier(l, 'reintegrer'); }));
    } else {
      actions.appendChild(el('span', { 'class': 'p117h-note', text: 'Document interne : non communicable, choisissez un autre fichier après l’avoir réintégré au dossier.' }));
    }
    li.appendChild(actions);
    return li;
  };
  C.selecteur = function (l, v) {
    var self = this, id = 'p117h-cherche-' + (++n), sid = 'p117h-liste-' + n;
    var d = el('details', { 'class': 'p117h-selecteur' }, [el('summary', { text: 'Autre fichier ou annexe…' })]);
    var q = el('input', { type: 'search', id: id, 'class': 'p117h-recherche', autocomplete: 'off', placeholder: 'Nom du fichier…' });
    var s = el('select', { id: sid, size: '5', 'class': 'p117h-select' });
    function remplir() {
      var t = q.value.toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '');
      while (s.firstChild) { s.removeChild(s.firstChild); }
      (v.fichiers_dossier || []).filter(function (f) { return !t || f.rel.toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '').indexOf(t) >= 0; })
        .slice(0, 60).forEach(function (f) { s.appendChild(el('option', { value: f.chemin, text: f.rel })); });
    }
    q.addEventListener('input', remplir);
    d.addEventListener('toggle', function () { if (d.open) { remplir(); q.focus(); } });
    var prendre = function (action) { return function () { if (!s.value) { self.dire('Choisissez un fichier dans la liste.'); s.focus(); return; } self.modifier(l, action, s.value); }; };
    d.appendChild(el('label', { 'for': id, text: 'Rechercher dans le dossier' }));
    d.appendChild(q);
    d.appendChild(el('label', { 'for': sid, 'class': 'p117h-cache', text: 'Fichiers du dossier' }));
    d.appendChild(s);
    d.appendChild(el('div', { 'class': 'p117h-boutons' }, [bouton('Retenir ce fichier', 'ax-btn p117h-petit', prendre('choisir')),
      bouton('Ajouter comme annexe', 'ax-btn ghost p117h-petit', prendre('ajouter'))]));
    return d;
  };

  /* --- question du format */
  C.rendreFormat = function (v) {
    var self = this, pref = v.preference || {};
    var fs = el('fieldset', { 'class': 'p117h-format' }, [el('legend', { text: v.question_format })]);
    v.formats.forEach(function (f) {
      var rid = 'p117h-format-' + (++n);
      var r = el('input', { type: 'radio', name: 'p117h-format-' + v.preparation, id: rid, value: f.code });
      if (f.code === (pref.format || 'separes_et_fusionne')) { r.checked = true; }
      var lab = el('label', { 'for': rid }, [el('strong', { text: f.libelle + (f.recommande ? ' (recommandé)' : '') }), el('span', { 'class': 'p117h-note', text: f.detail })]);
      fs.appendChild(el('div', { 'class': 'p117h-choix' }, [r, lab]));
    });
    var opts = el('fieldset', { 'class': 'p117h-options' }, [el('legend', { text: 'Options' })]);
    function caseOption(cle, texte, coche) {
      var cid = 'p117h-opt-' + (++n);
      var x = el('input', { type: 'checkbox', id: cid, 'data-option': cle });
      x.checked = !!coche;
      opts.appendChild(el('div', { 'class': 'p117h-choix' }, [x, el('label', { 'for': cid, text: texte })]));
      return x;
    }
    caseOption('tampon', 'Tampon « Pièce n° X » sur la première page de chaque pièce', pref.tampon);
    if (v.image_tampon_disponible) { caseOption('image_tampon', 'Utiliser l’image du tampon importé (Paramètres › Pièces)', pref.image_tampon); }
    caseOption('noms', 'Noms de fichiers « Pièce 01 - intitulé.pdf »', pref.noms);
    var dec = caseOption('decoupage', 'Préparer aussi des envois pour e-Barreau', pref.decoupage);
    var lid = 'p117h-limite-' + (++n);
    var limite = el('input', { type: 'number', id: lid, min: '1', max: '1000', step: '1', value: String(pref.limite_mo || 10), 'class': 'p117h-nombre' });
    opts.appendChild(el('div', { 'class': 'p117h-champ p117h-limite' }, [el('label', { 'for': lid, text: 'Taille maximale par envoi (Mo)' }), limite]));
    function suivre() { limite.disabled = !dec.checked; }
    dec.addEventListener('change', suivre); suivre();
    this.corps.appendChild(fs);
    this.corps.appendChild(opts);
    this.corps.appendChild(el('p', { 'class': 'p117h-note', text: 'Votre choix sera proposé par défaut la prochaine fois. Les fichiers sont rangés dans un nouveau sous-dossier du dossier ; les originaux ne sont pas modifiés et rien n’est envoyé.' }));
    var go = bouton('Préparer les pièces', 'ax-btn p117h-principal', function () {
      var f = fs.querySelector('input:checked');
      if (!f) { self.dire('Choisissez un format.'); return; }
      var corps = { version: v.version, cle: cle(), format: f.value, limite_mo: parseInt(limite.value, 10) || 10 };
      Array.prototype.forEach.call(opts.querySelectorAll('[data-option]'), function (x) { corps[x.getAttribute('data-option')] = x.checked; });
      if (!('image_tampon' in corps)) { corps.image_tampon = false; }
      self.envoyer(self.url('produire'), corps, function () { self.dire('Préparation lancée.'); self.chargerPreparation(); });
    });
    var retour = bouton('Revenir au tableau', 'ax-btn ghost', function () { self.envoyer(self.url('rouvrir'), { version: v.version }, function (x) { self.rendre(x); }); });
    this.corps.appendChild(el('div', { 'class': 'p117h-pied' }, [go, retour]));
  };

  /* --- progression, résultat */
  C.rendreProgression = function (v) {
    var self = this;
    var total = Math.max(1, v.total || 1), fait = Math.min(v.avancement || 0, total);
    var pid = 'p117h-prog-' + (++n);
    this.corps.appendChild(el('label', { 'for': pid, text: 'Préparation des pièces en cours : ' + fait + ' / ' + total }));
    this.corps.appendChild(el('progress', { id: pid, max: String(total), value: String(fait), 'class': 'p117h-progression' }));
    this.corps.appendChild(el('p', { 'class': 'p117h-note', text: 'Le travail continue en arrière-plan : vous pouvez fermer cette fenêtre.' }));
    this.minuteur = setTimeout(function () { if (self.zone.isConnected) { self.chargerPreparation(); } }, 1500);
  };
  C.liste = function (titre, elements, texte) {
    if (!elements || !elements.length) { return null; }
    var d = el('div', { 'class': 'p117h-bloc' }, [el('h4', { text: titre + ' (' + elements.length + ')' })]);
    var ul = el('ul');
    elements.forEach(function (x) { ul.appendChild(el('li', { text: texte(x) })); });
    d.appendChild(ul);
    return d;
  };
  C.rendreResultat = function (v) {
    var self = this, r = v.resultat || {};
    this.corps.appendChild(el('p', { 'class': 'p117h-entete', text: 'Pièces préparées dans « ' + nomDe(r.dossier) + ' » (' + (r.format_libelle || '') + ').' }));
    [this.liste('Pièces produites', r.produites, function (x) { return 'Pièce n° ' + x.numero + ' – ' + x.intitule + ' : ' + x.pages + ' page(s)' + (x.fichier ? ' · ' + nomDe(x.fichier) : ''); }),
     this.liste('Pièces manquantes, à fournir', r.manquantes, function (x) { return 'Pièce n° ' + x.numero + ' – ' + x.intitule; }),
     this.liste('Pièces exclues', r.exclues, function (x) { return 'Pièce n° ' + x.numero + ' – ' + x.intitule + ' : ' + x.motif; }),
     this.liste('Échecs (fichiers non remplacés)', r.echecs, function (x) { return (x.numero ? 'Pièce n° ' + x.numero + ' – ' : '') + x.intitule + ' : ' + x.motif; }),
     this.liste('Lues par l’IA, à vérifier', r.a_verifier, function (x) { return 'Pièce n° ' + x.numero + ' – ' + x.intitule; })]
      .forEach(function (b) { if (b) { self.corps.appendChild(b); } });
    var fichiers = [];
    if (r.fusion) { fichiers.push('Dossier fusionné : ' + nomDe(r.fusion)); }
    fichiers.push('Bordereau : ' + nomDe(r.bordereau_docx) + ' et ' + nomDe(r.bordereau_pdf));
    if (r.envois) { fichiers.push('Envois e-Barreau : ' + r.envois.envois + ' (voir LISEZMOI.txt)'); }
    fichiers.push('Compte rendu : ' + nomDe(r.compte_rendu));
    var ul = el('ul', { 'class': 'p117h-crees' });
    fichiers.forEach(function (t) { ul.appendChild(el('li', { text: t })); });
    this.corps.appendChild(ul);
    this.corps.appendChild(el('p', { 'class': 'p117h-note', text: 'Rien n’a été envoyé ni déposé. Les empreintes des fichiers sont dans le compte rendu.' }));
    var pied = el('div', { 'class': 'p117h-pied' });
    pied.appendChild(el('a', { 'class': 'ax-btn ghost', href: prefix + v.liens.fichiers, text: 'Ouvrir les fichiers du dossier' }));
    pied.appendChild(el('a', { 'class': 'ax-btn ghost', href: prefix + v.liens.communication, text: 'Préparer la communication' }));
    var pdfs = (r.pdf_produits || []).filter(Boolean);
    if (pdfs.length) {
      pied.appendChild(bouton('Signer…', 'ax-btn ghost', function () { self.signer(v, pdfs); }));
    }
    this.corps.appendChild(pied);
  };
  C.signer = function (v, pdfs) {
    var self = this;
    var demande = { dossier: v.dossier, fichiers: pdfs.map(function (c) { return { source: 'nextcloud', chemin: c, nom: nomDe(c) }; }) };
    function lancer() { if (root.axiorhubSignature && typeof root.axiorhubSignature.ouvrir === 'function') { root.axiorhubSignature.ouvrir(demande); return true; } return false; }
    if (lancer()) { return; }
    this.dire('Chargement de la signature électronique…');
    if (!document.querySelector('link[href*="v56117-signature.css"]')) { document.head.appendChild(el('link', { rel: 'stylesheet', href: prefix + '/static/v56117-signature.css' })); }
    var s = document.createElement('script');
    s.src = prefix + '/static/v56117-signature.js';
    s.onload = function () { self.dire(''); if (!lancer()) { self.dire('La signature électronique n’est pas disponible sur cette installation.'); } };
    s.onerror = function () { self.dire('La signature électronique n’est pas disponible sur cette installation.'); };
    document.head.appendChild(s);
  };
  C.rendreInterruption = function (v) {
    var self = this;
    this.corps.appendChild(el('p', { 'class': 'p117h-alerte', text: 'Préparation interrompue' + (v.erreur ? ' (' + (v.erreur_libelle || 'arrêt du travail') + ')' : '') +
      '. Reprendre ne refait pas les fichiers déjà écrits.' }));
    this.corps.appendChild(bouton('Reprendre la préparation', 'ax-btn', function () {
      self.envoyer(self.url('produire'), { version: v.version, cle: cle() }, function () { self.chargerPreparation(); });
    }));
  };

  root.axiorhubPieces56117 = {
    carte: function (m, c) {
      var zone = el('section', { 'class': 'p117h', 'aria-label': 'Pièces au soutien de l’acte' });
      c.appendChild(zone);
      var carte = new Carte(m, zone);
      zone.mission134 = m;      // 5.6.134 : une carte déjà ouverte est gardée par v567.js et relit ses données ; la neuve attend donc un instant avant de lire
      zone.recharger134 = function (x) { carte.m = x; carte.p = x.pieces || carte.p; carte.demarrer(); };
      Promise.resolve().then(function () { if (!zone.cedee134) { carte.demarrer(); } });
    }
  };
})(window);
