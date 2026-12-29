/* AxiorHub 5.6.118 (lot D, lot O) — « Devis ou facture en brouillon » dans la carte de l'assistant (et de la page Missions).
   Contrat avec v567.js : card(m, c) appelle window.axiorhubFactures56118.carte(m, c) pour une carte de nature « facture56118 ».
   Étapes : fiche structurée (montrée avant toute écriture) → une carte « Informations à compléter » (trois à cinq champs, le reste replié,
   suggestions en boutons, champ libre) → contrôles (SIREN, TVA, chronologie) → « Valider la fiche et préparer » → brouillon dans Invoice Ninja
   (ou saisie guidée : fiche à recopier, référence et PDF exporté) → « Résultat à valider » (brouillon retrouvé, PDF rouvert, projet de courriel
   avec la pièce jointe). Les montants affichés viennent du serveur (calculés par AxiorHub) ; rien n'est calculé ici. Le serveur
   (/api440/m56118/factures/…) relit fiche, version, empreinte et droits à chaque geste ; rien n'est émis ni envoyé. Aucun HTML venant du
   serveur n'est injecté : tout passe par textContent. */
(function (root) {
  'use strict';
  if (root.axiorhubFactures56118) { return; }
  var document = root.document;
  function meta(n) { var m = document.querySelector('meta[name="' + n + '"]'); return m ? m.getAttribute('content') : ''; }
  function config() { try { return JSON.parse((document.querySelector('#ws-ai-config') || {}).textContent || '{}'); } catch (e) { return {}; } }
  var cfg = config();
  var prefix = cfg.prefix || meta('axiorhub-prefix') || '', csrf = cfg.csrf || meta('axiorhub-csrf') || '';
  var CHAMPS_CLIENT = ['denomination', 'adresse', 'code_postal', 'ville', 'siren', 'tva', 'contact', 'courriel'];
  var VUS = {};
  var ETATS_ETAPE = { fait: 'Fait', echec: 'Échec', incertain: 'Incertain', refuse: 'Refusé', a_verifier: 'À vérifier' };
  var LIB_CLIENT = { denomination: 'Dénomination', adresse: 'Adresse', code_postal: 'Code postal', ville: 'Ville', siren: 'SIREN',
    tva: 'Numéro de TVA intracommunautaire', contact: 'Contact', courriel: 'Courriel destinataire' };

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
    var a = new Uint8Array(12); root.crypto.getRandomValues(a);
    return 'f118-' + Array.prototype.map.call(a, function (x) { return ('0' + x.toString(16)).slice(-2); }).join('');
  }
  function api(chemin, corps) {
    var opts = { method: corps === undefined ? 'GET' : 'POST', credentials: 'same-origin', headers: {} };
    if (corps !== undefined) { opts.headers = { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }; opts.body = JSON.stringify(corps); }
    return fetch(prefix + '/api440/m56118/factures/' + chemin, opts).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (d) { return { ok: r.ok, statut: r.status, donnees: d || {} }; });
    }, function () { return { ok: false, statut: 0, donnees: { message: 'Connexion au serveur interrompue : réessayez.' } }; });
  }
  function euros(c) {
    if (c === null || c === undefined || c === '') { return ''; }
    var n = Math.abs(parseInt(c, 10)), e = Math.floor(n / 100), r = n % 100;
    return (c < 0 ? '-' : '') + String(e).replace(/\B(?=(\d{3})+(?!\d))/g, ' ') + ',' + (r < 10 ? '0' : '') + r;
  }
  function court(sha) { return String(sha || '').slice(0, 12); }

  /* ------------------------------------------------------------------------------------------------ une carte */
  function Carte(m, zone) {
    this.id = (m.facture || {}).id; this.zone = zone; this.v = null; this.minuteur = null; this.occupe = false; this.propositions = null;
    this.statut = el('p', { 'class': 'f118-statut', role: 'status', 'aria-live': 'polite' });
    this.corps = el('div', { 'class': 'f118-corps' });
    zone.appendChild(this.corps); zone.appendChild(this.statut);
  }
  Carte.prototype.dire = function (t) { this.statut.textContent = t || ''; };
  Carte.prototype.charger = function () {
    var self = this;
    return api(this.id).then(function (r) {
      if (!r.ok) { self.dire(r.donnees.message || 'La fiche n’a pas pu être lue.'); return; }
      self.v = r.donnees; (root.axh134Saisie || function (c, f) { f(); })(self.corps, function () { self.rendre(); });
      // l'état a changé depuis le dernier affichage : la carte de la mission (état, ligne d'état du volet) est relue une fois
      if (VUS[self.id] !== undefined && VUS[self.id] !== self.v.etat && root.axh567Suivre) { root.axh567Suivre(); }
      VUS[self.id] = self.v.etat;
      clearTimeout(self.minuteur);
      var vd = self.v.verification_distante;   // 5.6.119 (R02) : relecture chez le prestataire en cours : la carte est relue aussi
      if (self.v.etat === 'en_cours' || (vd && vd.etat === 'en_cours')) { self.minuteur = setTimeout(function () { self.charger(); }, 2000); }
    });
  };
  Carte.prototype.envoyer = function (action, corps, b) {
    var self = this;
    if (this.occupe) { return Promise.resolve(); }
    this.occupe = true; if (b) { b.disabled = true; }
    this.dire('Enregistrement…');
    return api(this.id + '/' + action, corps).then(function (r) {
      self.occupe = false; if (b) { b.disabled = false; }
      if (!r.ok) { self.dire(r.donnees.message || ('Le serveur n’a pas confirmé (erreur ' + r.statut + ').')); return null; }
      self.dire(r.donnees.message || '');
      return r.donnees;
    });
  };

  Carte.prototype.rendre = function () {
    var v = this.v, c = this.corps;
    c.textContent = '';
    c.dataset.etat = v.etat;
    var tete = el('p', { 'class': 'f118-tete' }, [el('strong', { text: v.etat_libelle }), v.voie_libelle ? ' · ' : '', v.voie_libelle ? el('span', { text: v.voie_libelle }) : null]);
    c.appendChild(tete);
    if (v.message) { c.appendChild(el('p', { 'class': 'f118-message', text: v.message })); }
    if (v.resultat && (v.resultat.brouillon || v.resultat.etapes)) { c.appendChild(this.blocResultat()); }
    if (v.etat === 'saisie_guidee' || (v.etat === 'partiel' && (v.saisie || []).length)) { c.appendChild(this.blocSaisie()); }
    if (v.etat === 'incertain' || ((v.etat === 'partiel' || v.etat === 'annulee') &&
        (v.voie === 'invoice_ninja_api' || (v.resultat && v.resultat.pdf && v.resultat.pdf.sha256)))) {
      var self = this;
      c.appendChild(el('p', { 'class': 'f118-actions' }, [bouton('Rapprocher', 'ax-btn', function (ev) {
        self.envoyer('rapprocher', { version: v.version, cle: cle() }, ev.currentTarget).then(function (d) { if (d) { self.charger(); } });
      })]));
    }
    if (v.etat === 'en_cours') { c.appendChild(el('p', { 'class': 'f118-attente', text: 'Préparation en cours : brouillon, PDF rouvert, projet de courriel…' })); }
    if (!v.verrouillee || v.etat === 'a_completer' || v.etat === 'prete') {
      if ((v.questions.ouvertes || []).length) { c.appendChild(this.blocQuestions()); }
      if ((v.controles || []).length) { c.appendChild(this.blocControles()); }
    }
    c.appendChild(this.blocFiche());
    if (v.etat === 'prete' || (v.etat === 'refusee' && !v.verrouillee)) { c.appendChild(this.blocPreparer()); }
  };

  /* ---- questions : une seule carte */
  Carte.prototype.champ = function (q) {
    var id = 'f118-' + this.id + '-' + q.champ.replace(/\./g, '-');
    var entree;
    if (q.saisie === 'choix') {
      entree = el('select', { id: id, name: q.champ });
      entree.appendChild(el('option', { value: '', text: '—' }));
      (q.suggestions || []).forEach(function (s) { entree.appendChild(el('option', { value: s.valeur, text: s.libelle })); });
    } else {
      entree = el('input', { id: id, name: q.champ, type: q.saisie === 'courriel' ? 'email' : 'text', inputmode: q.saisie === 'montant' ? 'decimal' : null,
        autocomplete: 'off', placeholder: q.saisie === 'montant' ? '800,00' : '' });
    }
    var ligne = el('div', { 'class': 'f118-question', 'data-niveau': q.niveau }, [
      el('label', { 'for': id }, [el('span', { 'class': 'f118-q-libelle', text: q.libelle }), ' ', el('span', { 'class': 'f118-niveau', text: q.niveau_libelle })]),
      entree]);
    if ((q.etapes || []).length) { ligne.appendChild(el('p', { 'class': 'f118-etapes', text: 'Pour : ' + q.etapes.join(', ') })); }
    if (q.saisie !== 'choix' && (q.suggestions || []).length) {
      var s = el('p', { 'class': 'f118-suggestions' });
      q.suggestions.forEach(function (x) {
        s.appendChild(bouton(x.libelle, 'ax-btn ghost f118-suggestion', function () { entree.value = x.valeur; entree.focus(); }));
        if (x.source) { s.appendChild(el('span', { 'class': 'f118-source', text: x.source })); }
      });
      ligne.appendChild(s);
    }
    return ligne;
  };
  Carte.prototype.blocQuestions = function () {
    var self = this, v = this.v, q = v.questions;
    var form = el('form', { 'class': 'f118-questions', 'aria-label': 'Informations à compléter' });
    form.appendChild(el('h4', { text: 'Informations à compléter' }));
    q.ouvertes.forEach(function (x) { form.appendChild(self.champ(x)); });
    if ((q.repliees || []).length) {
      var d = el('details', { 'class': 'f118-repliees' }, [el('summary', { text: 'Autres informations (' + q.repliees.length + ')' })]);
      q.repliees.forEach(function (x) { d.appendChild(self.champ(x)); });
      form.appendChild(d);
    }
    var ok = el('button', { type: 'submit', 'class': 'ax-btn', text: 'Enregistrer les réponses' });
    form.appendChild(el('p', { 'class': 'f118-actions' }, [ok]));
    form.addEventListener('submit', function (ev) {
      ev.preventDefault();
      var champs = {};
      Array.prototype.forEach.call(form.querySelectorAll('[name]'), function (n) { if (String(n.value || '').trim()) { champs[n.name] = n.value.trim(); } });
      if (!Object.keys(champs).length) { self.dire('Aucune réponse saisie.'); return; }
      self.envoyer('fiche', { version: v.version, champs: champs }, ok).then(function (d) { if (d) { self.v = d; self.rendre(); self.dire('Réponses enregistrées.'); } });
    });
    return form;
  };

  /* ---- contrôles */
  Carte.prototype.blocControles = function () {
    var self = this, v = this.v;
    var ul = el('ul', { 'class': 'f118-controles', 'aria-label': 'Contrôles' });
    v.controles.forEach(function (x) {
      var li = el('li', { 'data-niveau': x.niveau }, [el('span', { text: x.message })]);
      var appliquer = function (champ, valeur, texte) {
        li.appendChild(bouton(texte, 'ax-btn ghost', function (ev) {
          var champs = {}; champs[champ] = valeur;
          self.envoyer('fiche', { version: v.version, champs: champs }, ev.currentTarget).then(function (d) { if (d) { self.v = d; self.rendre(); } });
        }));
      };
      if (x.suggestion) { appliquer(x.suggestion.champ, x.suggestion.valeur, 'Reprendre ' + x.suggestion.valeur); }
      (x.alternatives || []).forEach(function (a) { appliquer(a.champ, a.valeur, 'Corriger : ' + a.valeur); });
      ul.appendChild(li);
    });
    return ul;
  };

  /* ---- fiche structurée */
  Carte.prototype.blocFiche = function () {
    var self = this, v = this.v, f = v.fiche, lib = v.libelles, ferme = v.verrouillee;
    var d = el('details', { 'class': 'f118-fiche' }, [el('summary', { text: 'Fiche du ' + (f.type === 'devis' ? 'devis' : 'de la facture') + ' (montrée avant toute écriture)' })]);
    d.open = v.etat === 'a_completer' || v.etat === 'prete';
    var form = el('form', { 'class': 'f118-fiche-form' });
    var doc = el('fieldset', { 'class': 'f118-groupe' }, [el('legend', { text: 'Document' })]);
    function choix(nom, valeurs, courant, titre) {
      var s = el('select', { name: nom, 'aria-label': titre, disabled: ferme });
      Object.keys(valeurs).forEach(function (k) { var o = el('option', { value: k, text: valeurs[k] }); if (String(k) === String(courant)) { o.selected = true; } s.appendChild(o); });
      return el('label', {}, [el('span', { text: titre }), s]);
    }
    function texte(nom, valeur, titre, type) {
      return el('label', {}, [el('span', { text: titre }), el('input', { name: nom, value: valeur === null || valeur === undefined ? '' : String(valeur), type: type || 'text',
        disabled: ferme, autocomplete: 'off' })]);
    }
    doc.appendChild(choix('type', lib.types, f.type, 'Type de document'));
    doc.appendChild(choix('outil', lib.outils, f.outil, 'Outil de facturation'));
    doc.appendChild(texte('date', f.date, 'Date', 'date'));
    doc.appendChild(texte('echeance_jours', f.echeance_jours, f.type === 'devis' ? 'Validité (jours)' : 'Échéance (jours)'));
    form.appendChild(doc);
    var cli = el('fieldset', { 'class': 'f118-groupe' }, [el('legend', { text: 'Client' })]);
    CHAMPS_CLIENT.forEach(function (k) {
      var l = texte('client.' + k, f.client[k], LIB_CLIENT[k], k === 'courriel' ? 'email' : 'text');
      var src = v.sources['client.' + k];
      if (src && f.client[k]) { l.appendChild(el('small', { 'class': 'f118-source', text: 'Source : ' + src })); }
      cli.appendChild(l);
    });
    form.appendChild(cli);
    var tab = el('table', { 'class': 'f118-lignes' });
    tab.appendChild(el('thead', {}, [el('tr', {}, ['Libellé', 'Références', 'Quantité', 'Prix unitaire HT', 'TVA', ''].map(function (t) { return el('th', { scope: 'col', text: t }); }))]));
    var tb = el('tbody');
    (f.lignes.length ? f.lignes : [{ libelle: '', references: '', quantite: 1, prix_ht_centimes: null, tva_pour_mille: 200 }]).forEach(function (l, n) {
      var tr = el('tr');
      [['libelle', l.libelle, 'Libellé'], ['references', l.references, 'Références'], ['quantite', l.quantite, 'Quantité'], ['prix_ht', euros(l.prix_ht_centimes), 'Prix unitaire HT']].forEach(function (x) {
        tr.appendChild(el('td', { 'data-titre': x[2] }, [el('input', { name: 'lignes.' + n + '.' + x[0], value: x[1] === null || x[1] === undefined ? '' : String(x[1]),
          'aria-label': x[2], disabled: ferme, inputmode: x[0] === 'quantite' || x[0] === 'prix_ht' ? 'decimal' : null, autocomplete: 'off' })]));
      });
      var s = el('select', { name: 'lignes.' + n + '.tva_pour_mille', 'aria-label': 'Taux de TVA', disabled: ferme });
      Object.keys(lib.taux).forEach(function (k) { var o = el('option', { value: k, text: lib.taux[k] }); if (String(k) === String(l.tva_pour_mille)) { o.selected = true; } s.appendChild(o); });
      tr.appendChild(el('td', { 'data-titre': 'TVA' }, [s]));
      var td = el('td');
      if (!ferme && f.lignes.length > 1) {
        td.appendChild(bouton('Retirer', 'ax-btn ghost', function (ev) {
          var champs = {}; champs['lignes.' + n + '.retirer'] = 'oui';
          self.envoyer('fiche', { version: v.version, champs: champs }, ev.currentTarget).then(function (r) { if (r) { self.v = r; self.rendre(); } });
        }));
      }
      tr.appendChild(td); tb.appendChild(tr);
    });
    tab.appendChild(tb);
    form.appendChild(el('div', { 'class': 'f118-tableau' }, [tab]));
    form.appendChild(el('label', { 'class': 'f118-mentions' }, [el('span', { text: 'Mentions' }), el('textarea', { name: 'mentions', rows: '2', disabled: ferme, text: f.mentions })]));
    var t = v.totaux;
    form.appendChild(el('p', { 'class': 'f118-totaux' }, [el('span', { text: 'Total HT ' + t.ht }), ' · ', el('span', { text: 'TVA ' + t.tva }), ' · ',
      el('strong', { text: 'Total TTC ' + t.ttc }), ' ', el('small', { text: '(calculés par AxiorHub)' })]));
    if (!ferme) {
      var ok = el('button', { type: 'submit', 'class': 'ax-btn ghost', text: 'Enregistrer la fiche' });
      var actions = el('p', { 'class': 'f118-actions' }, [ok]);
      actions.appendChild(bouton('Ajouter une ligne', 'ax-btn ghost', function (ev) {
        var champs = {}; champs['lignes.' + f.lignes.length + '.libelle'] = 'Prestation';
        self.envoyer('fiche', { version: v.version, champs: champs }, ev.currentTarget).then(function (r) { if (r) { self.v = r; self.rendre(); } });
      }));
      if (f.client.siren || f.client.denomination) {
        actions.appendChild(bouton('Proposer l’identité (Recherche d’entreprises)', 'ax-btn ghost', function (ev) {
          self.envoyer('identite', { version: v.version }, ev.currentTarget).then(function (r) { if (r) { self.propositions = r; self.rendre(); } });
        }));
      }
      form.appendChild(actions);
      form.addEventListener('submit', function (ev) {
        ev.preventDefault();
        var champs = {};
        Array.prototype.forEach.call(form.querySelectorAll('[name]'), function (n) { champs[n.name] = n.value; });
        self.envoyer('fiche', { version: v.version, champs: champs }, ok).then(function (r) { if (r) { self.v = r; self.rendre(); self.dire('Fiche enregistrée.'); } });
      });
    }
    d.appendChild(form);
    if (this.propositions) { d.appendChild(this.blocPropositions()); }
    return d;
  };
  Carte.prototype.blocPropositions = function () {
    var self = this, p = this.propositions;
    var box = el('div', { 'class': 'f118-propositions' }, [el('p', { text: p.message || p.note || '' })]);
    (p.propositions || []).forEach(function (x) {
      var dl = el('dl');
      Object.keys(x.champs).forEach(function (k) { dl.appendChild(el('dt', { text: LIB_CLIENT[k.split('.')[1]] || k })); dl.appendChild(el('dd', { text: x.champs[k] })); });
      box.appendChild(dl);
      box.appendChild(bouton('Reprendre ces informations', 'ax-btn ghost', function (ev) {
        self.envoyer('fiche', { version: self.v.version, champs: x.champs, origine: 'recherche_entreprises' }, ev.currentTarget).then(function (r) {
          if (r) { self.propositions = null; self.v = r; self.rendre(); }
        });
      }));
    });
    if (p.source) { box.appendChild(el('p', { 'class': 'f118-source', text: p.source + (p.date ? ' · ' + String(p.date).slice(0, 10) : '') })); }
    return box;
  };

  /* ---- validation de la fiche */
  Carte.prototype.blocPreparer = function () {
    var self = this, v = this.v;
    var b = bouton('Valider la fiche et préparer', 'ax-btn', function (ev) {
      self.envoyer('preparer', { version: v.version, empreinte: v.empreinte, cle: cle() }, ev.currentTarget).then(function (d) { if (d) { self.dire(d.message || ''); self.charger(); } });
    });
    return el('div', { 'class': 'f118-preparer' }, [b, el('p', { 'class': 'f118-note', text: 'Brouillon seulement : rien n’est émis ni envoyé. Vous relirez le résultat complet avant tout envoi.' })]);
  };

  /* ---- saisie guidée */
  Carte.prototype.blocSaisie = function () {
    var self = this, v = this.v;
    var outil = v.libelles.outils[v.fiche.outil];
    var box = el('section', { 'class': 'f118-saisie', 'aria-label': 'Saisie guidée' }, [el('h4', { text: 'Fiche à recopier (' + outil + ')' })]);
    var tab = el('table', { 'class': 'f118-recopie' });
    var tb = el('tbody'), groupe = '';
    (v.saisie || []).forEach(function (x) {
      if (x.groupe !== groupe) { groupe = x.groupe; tb.appendChild(el('tr', { 'class': 'f118-groupe-titre' }, [el('th', { colspan: '3', scope: 'colgroup', text: x.groupe })])); }
      var copier = bouton('Copier', 'ax-btn ghost f118-copier', function () {
        if (root.navigator.clipboard) { root.navigator.clipboard.writeText(x.valeur).then(function () { self.dire('Copié : ' + x.libelle); }, function () { self.dire('Copie refusée par le navigateur : sélectionnez la valeur.'); }); }
      });
      tb.appendChild(el('tr', {}, [el('th', { scope: 'row', text: x.libelle }), el('td', { text: x.valeur }), el('td', {}, [copier])]));
    });
    tab.appendChild(tb);
    box.appendChild(el('div', { 'class': 'f118-tableau' }, [tab]));
    var ref = el('input', { name: 'reference', autocomplete: 'off', maxlength: '80' });
    var fichier = el('input', { name: 'pdf', type: 'file', accept: 'application/pdf,.pdf' });
    var ok = el('button', { type: 'submit', 'class': 'ax-btn', text: 'Contrôler le PDF et préparer le courriel' });
    var form = el('form', { 'class': 'f118-saisie-form' }, [
      el('label', {}, [el('span', { text: 'Référence du brouillon (' + outil + ')' }), ref]),
      el('label', {}, [el('span', { text: 'PDF exporté (' + outil + ')' }), fichier]), el('p', { 'class': 'f118-actions' }, [ok])]);
    form.addEventListener('submit', function (ev) {
      ev.preventDefault();
      var f = fichier.files && fichier.files[0];
      if (!ref.value.trim()) { self.dire('Indiquez la référence du brouillon.'); return; }
      if (!f) { self.dire('Joignez le PDF exporté.'); return; }
      if (f.size > 190000) { self.dire('PDF trop volumineux pour être joint ici (190 Ko au plus).'); return; }
      var lecteur = new FileReader();
      lecteur.onload = function () {
        var b64 = String(lecteur.result || '').split(',').pop();
        self.envoyer('saisie', { version: v.version, reference: ref.value.trim(), pdf: b64, cle: cle() }, ok).then(function (d) { if (d) { self.charger(); } });
      };
      lecteur.readAsDataURL(f);
    });
    box.appendChild(form);
    return box;
  };

  /* ---- résultat à valider
     5.6.119 (R02) : deux portées distinctes — « Fichiers locaux vérifiés » (PDF contrôlé, projet .eml : présents et de même empreinte) et
     « État chez le prestataire » (brouillon dans l'outil, projet de courriel dans « Brouillons ») avec « Vérifier chez le prestataire » :
     relecture seule, jamais de réémission ; un point non relu donne « Vérification distante incomplète ». */
  function quand(iso) {
    var d = new Date(iso || '');
    if (isNaN(d.getTime())) { return ''; }
    function z(n) { return (n < 10 ? '0' : '') + n; }
    return z(d.getDate()) + '/' + z(d.getMonth() + 1) + '/' + d.getFullYear() + ' ' + z(d.getHours()) + ':' + z(d.getMinutes());
  }
  Carte.prototype.blocResultat = function () {
    var self = this, v = this.v, r = v.resultat, b = r.brouillon || {}, p = r.pdf || {}, m = r.courriel || {};
    var box = el('section', { 'class': 'f118-resultat', 'aria-label': 'Résultat à valider' }, [el('h4', { text: 'Résultat à valider' })]);
    var locale = el('div', { 'class': 'f118-portee f118-locale', role: 'group', 'aria-label': 'Fichiers locaux vérifiés' }, [el('h5', { text: 'Fichiers locaux vérifiés' })]);
    var distante = el('div', { 'class': 'f118-portee f118-distante', role: 'group', 'aria-label': 'État chez le prestataire' }, [el('h5', { text: 'État chez le prestataire' })]);
    if (b.reference) {
      var li = [el('strong', { text: (v.fiche.type === 'devis' ? 'Devis ' : 'Facture ') + b.reference }), ' · ', el('span', { text: b.client }),
        ' · ', el('span', { text: 'Total TTC ' + euros(b.total_ttc_centimes) + ' €' })];
      var ligne = el('p', { 'class': 'f118-brouillon' }, li);
      if (b.lien) { ligne.appendChild(document.createTextNode(' ')); ligne.appendChild(el('a', { href: b.lien, target: '_blank', rel: 'noopener noreferrer', text: 'Ouvrir (' + v.libelles.outils[v.fiche.outil] + ')' })); }
      distante.appendChild(ligne);
      distante.appendChild(el('p', { 'class': 'f118-preuve', text: b.comment === 'saisi_par_avocat' ? 'Brouillon saisi par vous ; référence déclarée.' :
        (b.comment === 'rapproche' ? 'Brouillon retrouvé après coupure (aucun doublon).' : 'Brouillon retrouvé et relu dans l’outil.') }));
    }
    if (p.sha256) {
      locale.appendChild(el('p', { 'class': 'f118-pdf' }, [el('a', { href: prefix + '/api440/m56118/factures/' + this.id + '/pdf', text: p.nom }), ' · ',
        el('span', { text: 'PDF rouvert : total TTC et client retrouvés' }), ' · ', el('code', { text: court(p.sha256) })]));
    }
    if (m.destinataire) {
      var mail = el('p', { 'class': 'f118-courriel' }, [el('strong', { text: 'Projet de courriel' }), ' · ', el('span', { text: m.destinataire }), ' · ',
        el('span', { text: m.objet }), ' · ', el('span', { text: 'Pièce jointe : ' + m.piece }), ' ', el('code', { text: court(m.piece_sha256) })]);
      var cible = m.mode === 'eml' ? locale : distante;
      cible.appendChild(mail);
      cible.appendChild(el('p', { 'class': 'f118-preuve', text: m.mode === 'eml' ? 'Messagerie non configurée : projet enregistré en fichier, jamais envoyé.' :
        'Projet déposé dans « Brouillons » et relu ; pièce jointe identique au PDF contrôlé ; rien n’est envoyé.' }));
      if (m.mode === 'eml') { locale.appendChild(el('p', {}, [el('a', { href: prefix + '/api440/m56118/factures/' + this.id + '/eml', text: 'Ouvrir le projet de courriel (.eml)' })])); }
    }
    var vl = v.verification_locale;
    if (vl) { locale.appendChild(el('p', { 'class': 'f118-verif', 'data-etat': vl.etat, text: vl.message })); }
    if (locale.childNodes.length > 1) { box.appendChild(locale); }
    if (distante.childNodes.length > 1) { this.blocDistant(distante); box.appendChild(distante); }
    if ((r.etapes || []).length) {
      var ul = el('ul', { 'class': 'f118-etapes-liste' });
      r.etapes.forEach(function (x) { ul.appendChild(el('li', { 'data-etat': x.etat }, [el('span', { text: x.libelle }), ' · ', el('strong', { text: ETATS_ETAPE[x.etat] || x.etat })])); });
      box.appendChild(ul);
    }
    if ((r.reste_a_verifier || []).length) {
      var d = el('details', { 'class': 'f118-reste', open: true }, [el('summary', { text: 'Reste à vérifier (' + r.reste_a_verifier.length + ')' })]);
      var u = el('ul'); r.reste_a_verifier.forEach(function (t) { u.appendChild(el('li', { text: t })); }); d.appendChild(u); box.appendChild(d);
    }
    if (v.etat === 'a_valider') {
      box.appendChild(el('p', { 'class': 'f118-actions' }, [bouton('J’ai tout relu : valider l’ensemble', 'ax-btn', function (ev) {
        self.envoyer('valider', { version: v.version }, ev.currentTarget).then(function (d) { if (d) { self.v = d; self.rendre(); self.dire('Validé. Émettez et envoyez vous-même.'); } });
      })]));
    }
    box.appendChild(el('p', { 'class': 'f118-note', text: 'Rien n’a été émis ni envoyé par AxiorHub.' }));
    return box;
  };
  Carte.prototype.blocDistant = function (zone) {
    var self = this, v = this.v, vd = v.verification_distante;
    var etat = el('div', { 'class': 'f118-verif-distante', role: 'status', 'aria-live': 'polite', 'data-etat': vd ? vd.etat : 'jamais' });
    if (!vd) {
      etat.appendChild(el('p', { text: 'Relu à la préparation ; pas encore revérifié chez le prestataire depuis.' }));
    } else {
      etat.appendChild(el('p', { 'class': 'f118-verif' }, [el('strong', { text: vd.libelle }), vd.motif_libelle ? ' ' : '', vd.motif_libelle ? el('span', { text: vd.motif_libelle }) : null]));
      if (vd.faite_le) { etat.appendChild(el('p', { 'class': 'f118-note', text: 'Relu le ' + quand(vd.faite_le) + '.' })); }
      if ((vd.points || []).length) {
        var ul = el('ul', { 'class': 'f118-points' });
        vd.points.forEach(function (x) {
          ul.appendChild(el('li', { 'data-etat': x.etat }, [el('span', { text: x.libelle }), ' · ', el('strong', { text: x.etat_libelle }),
            x.motif_libelle ? el('span', { 'class': 'f118-motif', text: ' — ' + x.motif_libelle }) : null]));
        });
        etat.appendChild(ul);
      }
      etat.appendChild(el('p', { 'class': 'f118-note', text: vd.note }));
    }
    zone.appendChild(etat);
    if (v.verification_distante_possible && !(vd && vd.etat === 'en_cours')) {
      zone.appendChild(el('p', { 'class': 'f118-actions' }, [bouton('Vérifier chez le prestataire', 'ax-btn ghost f118-verifier', function (ev) {
        self.envoyer('verifier', { cle: cle() }, ev.currentTarget).then(function (d) { if (d) { self.dire(d.message || ''); self.charger(); } });
      })]));
    }
  };

  root.axiorhubFactures56118 = {
    carte: function (m, c) {
      if (!m || !m.facture || !m.facture.id) { return; }
      var zone = el('div', { 'class': 'f118-carte', 'data-facture': m.facture.id });
      c.appendChild(zone);
      var carte = new Carte(m, zone);
      zone.mission134 = m;      // 5.6.134 : une carte déjà ouverte est gardée par v567.js et relit ses données ; la neuve attend donc un instant avant de lire
      zone.recharger134 = function (x) { carte.id = (x.facture || {}).id || carte.id; carte.charger(); };
      Promise.resolve().then(function () { if (!zone.cedee134) { carte.charger(); } });
    }
  };
})(window);
