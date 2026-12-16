/* AxiorHub 5.6.120 (lot MM) — missions guidées : carte à quatre éléments (Objectif, Ce qui manque, Travaux prêts, Prochaine action) et boutons
   de lancement (fiche du dossier, Produire).
   Contrat avec v567.js : card(m, c) charge ce script et appelle window.axiorhubModeles56120.carte(m, c) pour une carte de nature
   « modele_mission56120 » (volet de l'assistant et page Missions : même objet, identifiant « mm120-… »). Le serveur (/api440/m56120/mm/…) relit
   mission, révision, droits et dossier à chaque geste ; une valeur proposée n'est retenue que par un clic ; rien n'est envoyé. Aucun HTML venant
   du serveur : tout passe par textContent ; les liens sont des chemins de l'application. */
(function (root) {
  'use strict';
  if (root.axiorhubModeles56120) { return; }
  var document = root.document;
  function meta(n) { var m = document.querySelector('meta[name="' + n + '"]'); return m ? m.getAttribute('content') : ''; }
  function config() { try { return JSON.parse((document.querySelector('#ws-ai-config') || {}).textContent || '{}'); } catch (e) { return {}; } }
  var cfg = config();
  var prefix = cfg.prefix || meta('axiorhub-prefix') || '', csrf = cfg.csrf || meta('axiorhub-csrf') || '';
  var SAISIES = {};   // réponses en cours (par mission et révision), gardées si la carte est redessinée sans changement côté serveur
  var DERNIER = {};   // dernier message d'un geste, redit quand la carte est redessinée

  (function feuille() {   // feuille de la carte : servie avec les autres ; à défaut (page sans la feuille réunie), chargée une fois
    try {
      if (getComputedStyle(document.documentElement).getPropertyValue('--mm120-charge').trim()) { return; }
    } catch (e) { /* lecture impossible : la feuille est chargée */ }
    if (document.querySelector('link[data-mm120]')) { return; }
    var l = document.createElement('link'); l.rel = 'stylesheet'; l.href = prefix + '/static/v56120-modeles-mission.css'; l.setAttribute('data-mm120', '1');
    document.head.appendChild(l);
  }());

  function el(tag, attrs, enfants) {
    var x = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      var v = attrs[k];
      if (k === 'text') { x.textContent = v; } else if (v !== null && v !== undefined && v !== false) { x.setAttribute(k, v === true ? '' : v); }
    });
    (enfants || []).forEach(function (c) { if (c) { x.appendChild(typeof c === 'string' ? document.createTextNode(c) : c); } });
    return x;
  }
  function bouton(texte, classe, action, attrs) {
    var b = el('button', Object.assign({ type: 'button', 'class': classe || 'ax-btn ghost', text: texte }, attrs || {}));
    b.addEventListener('click', action);
    return b;
  }
  function cle() {
    var a = new Uint8Array(16);
    (root.crypto || root.msCrypto).getRandomValues(a);
    return 'mm120-' + Array.prototype.map.call(a, function (x) { return ('0' + x.toString(16)).slice(-2); }).join('');
  }
  function api(chemin, corps) {
    var opts = { method: corps === undefined ? 'GET' : 'POST', credentials: 'same-origin', headers: {} };
    if (corps !== undefined) { opts.headers = { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }; opts.body = JSON.stringify(corps); }
    return fetch(prefix + '/api440/m56120/mm/' + chemin, opts).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (d) { return { ok: r.ok, statut: r.status, donnees: d || {} }; });
    }, function () { return { ok: false, statut: 0, donnees: { message: 'Connexion au serveur interrompue : rien n’est confirmé, réessayez.' } }; });
  }
  function chemin(href) { return /^\/[A-Za-z0-9/_#?=.%&-]*$/.test(String(href || '')) ? prefix + href : ''; }
  function section(classe, titre, ident) {
    var s = el('section', { 'class': 'mm120-bloc ' + classe, 'aria-labelledby': ident });
    s.appendChild(el('h4', { id: ident, text: titre }));
    return s;
  }

  function Carte(m, zone) {
    this.m = m; this.zone = zone; this.occupe = false;
    this.statut = el('p', { 'class': 'mm120-statut', role: 'status', 'aria-live': 'polite' });
    this.corps = el('div', { 'class': 'mm120-corps' });
    zone.appendChild(this.corps); zone.appendChild(this.statut);
    this.statut.textContent = DERNIER[m.id] || '';
  }
  Carte.prototype.v = function () { return this.m.modele120 || {}; };
  Carte.prototype.dire = function (t) { this.statut.textContent = t || ''; DERNIER[this.m.id] = t || ''; };
  Carte.prototype.memo = function () {
    var k = this.m.id + '|' + (this.v().revision || 0);
    if (!SAISIES[k]) { SAISIES = {}; SAISIES[k] = {}; }
    return SAISIES[k];
  };
  Carte.prototype.envoyer = function (route, corps, b, attente) {
    var self = this;
    if (this.occupe) { return; }
    this.occupe = true; if (b) { b.disabled = true; b.setAttribute('aria-busy', 'true'); }
    this.dire(attente || 'Enregistrement…');
    corps.id = this.m.id; corps.revision = this.v().revision;
    api(route, corps).then(function (r) {
      self.occupe = false; if (b) { b.disabled = false; b.removeAttribute('aria-busy'); }
      if (!r.ok) { self.dire(r.donnees.message || 'Action refusée : rien n’a été modifié.'); return; }
      self.m = r.donnees; self.rendre();
      self.dire(self.v().etat_libelle ? 'Enregistré. ' + self.v().etat_libelle + '.' : 'Enregistré.');
      if (root.axh567Suivre) { root.axh567Suivre(); }
    });
  };

  Carte.prototype.rendre = function () {
    var v = this.v(), c = this.corps, id = this.m.id;
    c.textContent = '';
    c.setAttribute('data-etat', v.etat || '');
    c.appendChild(this.blocObjectif(v, id));
    c.appendChild(this.blocManque(v, id));
    c.appendChild(this.blocTravaux(v, id));
    c.appendChild(this.blocProchaine(v, id));
    if (v.continuite && (v.continuite.etapes || []).length) { c.appendChild(this.blocSuite(v, id)); }   // 5.6.120 (PV5)
  };

  // ---------------------------------------------------------------------------------------------- 1. Objectif
  Carte.prototype.blocObjectif = function (v, id) {
    var o = v.objectif || {}, s = section('mm120-objectif', 'Objectif', id + '-objectif');
    var tete = el('p', { 'class': 'mm120-modele' }, [el('strong', { text: (v.modele || {}).libelle || '' })]);
    if ((v.modele || {}).statut === 'experimental') { tete.appendChild(el('span', { 'class': 'mm120-badge', text: v.modele.statut_libelle })); }
    s.appendChild(tete);
    s.appendChild(el('p', { text: o.texte || '' }));
    var dl = el('dl', { 'class': 'mm120-dl' });
    [['Client', o.client || 'à confirmer'], ['Dossier', o.dossier || ''], ['Rôle de l’avocat', o.role_avocat || '']].forEach(function (x) {
      dl.appendChild(el('dt', { text: x[0] })); dl.appendChild(el('dd', { text: x[1] }));
    });
    s.appendChild(dl);
    var d = el('details', { 'class': 'mm120-plis' }, [el('summary', { text: 'Périmètre autorisé' })]);
    var ul = el('ul');
    (o.perimetre || []).forEach(function (t) { ul.appendChild(el('li', { text: t })); });
    (o.interdits || []).forEach(function (t) { ul.appendChild(el('li', { 'class': 'mm120-interdit', text: t })); });
    d.appendChild(ul);
    if (o.resultat) { d.appendChild(el('p', { text: 'Résultat attendu : ' + o.resultat })); }
    s.appendChild(d);
    return s;
  };

  // ---------------------------------------------------------------------------------------------- 2. Ce qui manque
  Carte.prototype.blocManque = function (v, id) {
    var self = this, qs = (v.manque || {}).questions || [], s = section('mm120-manque', 'Ce qui manque' + (qs.length ? ' (' + qs.length + ')' : ''), id + '-manque');
    var memo = this.memo();
    if (!qs.length) {
      s.appendChild(el('p', { 'class': 'mm120-rien', text: 'Rien ne manque : toutes les informations utiles sont connues.' }));
    } else {
      var arb = (v.manque || {}).arbitrages || [];   // 5.6.122 (CJ6, R21) : trois arbitrages prioritaires, source, effet et choix
      if (arb.length) {
        var boite = el('div', { 'class': 'mm122-arbitrages', role: 'group', 'aria-label': 'Arbitrages prioritaires' },
          [el('p', { 'class': 'mm122-arbitrages-titre', text: arb.length === 1 ? 'L’arbitrage prioritaire' : 'Les ' + arb.length + ' arbitrages prioritaires' })]);
        var liste = el('ol', {});
        arb.forEach(function (a) {
          var lien = el('a', { href: '#' + id + '-q-' + a.champ, text: a.libelle });
          liste.appendChild(el('li', { 'data-champ': a.champ, 'data-choix': a.choix.nature }, [lien,
            el('span', { 'class': 'mm122-effet', text: a.effet }),
            el('span', { 'class': 'mm122-source', text: a.source ? 'Source : ' + a.source : 'Aucune source : à décider' }),
            el('span', { 'class': 'mm122-choix', text: a.choix.libelle })]));
        });
        boite.appendChild(liste);
        s.appendChild(boite);
      }
      var form = el('form', { 'class': 'mm120-questions', 'aria-label': 'Informations à compléter', novalidate: true });
      var groupe = '';
      qs.forEach(function (q) {
        if (q.groupe !== groupe) { groupe = q.groupe; form.appendChild(el('p', { 'class': 'mm120-groupe', text: groupe })); }
        form.appendChild(self.question(q, memo, id));
      });
      var proposees = qs.filter(function (q) { return q.proposition !== null && q.proposition !== undefined; });
      var actions = el('p', { 'class': 'mm120-actions' });
      if (proposees.length > 1) {
        actions.appendChild(bouton('Retenir les ' + proposees.length + ' valeurs proposées', 'ax-btn ghost mm120-retenir-tout', function (ev) {
          var rep = {}; proposees.forEach(function (q) { rep[q.champ] = { retenir: true }; });
          self.envoyer('repondre', { reponses: rep }, ev.currentTarget, 'Valeurs proposées retenues…');
        }));
      }
      actions.appendChild(el('button', { type: 'submit', 'class': 'ax-btn mm120-enregistrer', text: 'Enregistrer les réponses' }));
      form.appendChild(actions);
      form.addEventListener('submit', function (ev) {
        ev.preventDefault();
        var rep = {};
        Object.keys(memo).forEach(function (k) { if (memo[k] !== undefined && memo[k] !== '') { rep[k] = memo[k]; } });
        if (!Object.keys(rep).length) { self.dire('Saisissez au moins une réponse, ou retenez une valeur proposée.'); return; }
        self.envoyer('repondre', { reponses: rep }, form.querySelector('.mm120-enregistrer'), 'Enregistrement des réponses…');
      });
      s.appendChild(form);
    }
    var continuent = (v.manque || {}).continuent || [];
    if (continuent.length) { s.appendChild(el('p', { 'class': 'mm120-continuent', text: 'Déjà fait sans attendre : ' + continuent.join(', ') + '.' })); }
    return s;
  };

  Carte.prototype.question = function (q, memo, id) {
    var self = this, ident = id + '-q-' + q.champ;
    var bloc = el('div', { 'class': 'mm120-question', 'data-champ': q.champ, 'data-indispensable': q.indispensable ? '1' : '0' });
    bloc.appendChild(el('label', { 'for': ident, 'class': 'mm120-libelle' }, [el('span', { text: q.libelle }),
      q.indispensable ? el('span', { 'class': 'mm120-niveau', text: 'Indispensable pour : ' + (q.pour || []).join(', ') }) : null]));
    if (q.aide) { bloc.appendChild(el('p', { 'class': 'mm120-aide', text: q.aide })); }
    if (q.motif) { bloc.appendChild(el('p', { 'class': 'mm120-motif', text: q.motif })); }
    if (q.proposition !== null && q.proposition !== undefined) {
      var src = (q.sources || [])[0] || {};
      var p = el('div', { 'class': 'mm120-proposition' }, [el('span', { 'class': 'mm120-valeur', text: 'Proposé : ' + (q.proposition_affichee || String(q.proposition)) }),
        el('span', { 'class': 'mm120-source', text: 'Trouvé dans : ' + [src.titre, src.emplacement].filter(Boolean).join(' — ') })]);
      p.appendChild(bouton('Retenir', 'ax-btn ghost mm120-retenir', function (ev) {
        var rep = {}; rep[q.champ] = { retenir: true };
        self.envoyer('repondre', { reponses: rep }, ev.currentTarget, 'Valeur retenue…');
      }, { 'aria-label': 'Retenir la valeur proposée pour « ' + q.libelle + ' »' }));
      bloc.appendChild(p);
    } else if ((q.sources || []).length > 1) {   // deux valeurs différentes : l'avocat choisit, rien n'est départagé par le code
      var choix = el('div', { 'class': 'mm120-proposition' }, [el('span', { 'class': 'mm120-source', text: 'Valeurs trouvées (à départager) :' })]);
      q.sources.forEach(function (s) {
        choix.appendChild(bouton((s.extrait || s.titre || '').slice(0, 80) || s.titre, 'ax-btn ghost', function () { memo[q.champ] = s.valeur; }));
      });
      bloc.appendChild(choix);
    }
    var entree;
    if (q.type === 'choix' || q.type === 'booleen') {
      var options = q.type === 'booleen' ? ['Oui', 'Non'] : (q.options || []);
      entree = el('div', { 'class': 'mm120-choix', role: 'group', id: ident, 'aria-label': q.libelle });
      options.forEach(function (o) {
        var valeur = q.type === 'booleen' ? (o === 'Oui') : o;
        var b = bouton(o, 'ax-btn ghost mm120-option', function () {
          memo[q.champ] = valeur;
          entree.querySelectorAll('.mm120-option').forEach(function (x) { x.setAttribute('aria-pressed', 'false'); });
          b.setAttribute('aria-pressed', 'true');
        }, { 'aria-pressed': memo[q.champ] === valeur ? 'true' : 'false' });
        entree.appendChild(b);
      });
    } else {
      entree = el(q.multiligne ? 'textarea' : 'input', { id: ident, name: q.champ, 'class': 'mm120-entree', rows: q.multiligne ? '3' : null,
        type: q.multiligne ? null : (q.type === 'date' ? 'date' : 'text'), inputmode: q.type === 'montant' ? 'decimal' : null, autocomplete: 'off' });
      entree.value = memo[q.champ] || '';
      entree.addEventListener('input', function () { memo[q.champ] = entree.value; });
    }
    bloc.appendChild(entree);
    var plus = el('p', { 'class': 'mm120-plus' });
    [['Je ne sais pas', 'inconnu'], ['Plus tard', 'plus_tard']].forEach(function (x) {
      plus.appendChild(bouton(x[0], 'ax-btn ghost mm120-absence', function (ev) {
        var rep = {}; rep[q.champ] = { statut: x[1] };
        self.envoyer('repondre', { reponses: rep }, ev.currentTarget, 'Enregistré.');
      }));
    });
    bloc.appendChild(plus);
    return bloc;
  };

  // ---------------------------------------------------------------------------------------------- 3. Travaux prêts
  Carte.prototype.blocTravaux = function (v, id) {
    var t = v.travaux || [], prets = t.filter(function (x) { return x.etat === 'pret'; }).length;
    var s = section('mm120-travaux', 'Travaux prêts (' + prets + ' sur ' + t.length + ')', id + '-travaux');
    if (!t.length) { s.appendChild(el('p', { 'class': 'mm120-rien', text: 'Aucun travail produit pour l’instant.' })); }
    var ul = el('ul', { 'class': 'mm120-liste' });
    t.forEach(function (x) {
      var li = el('li', { 'class': 'mm120-travail', 'data-livrable': x.id, 'data-etat': x.etat }, [
        el('span', { 'class': 'mm120-nom', text: x.libelle }), el('span', { 'class': 'mm120-pastille', 'data-etat': x.etat, text: x.etat_libelle })]);
      if (x.reference) { li.appendChild(el('span', { 'class': 'i119-ref', text: 'Réf. ' + x.reference })); }
      var href = chemin(x.href);
      if (href) { li.appendChild(el('a', { href: href, 'class': 'ax-btn ghost mm120-ouvrir', text: 'Ouvrir dans le lecteur' })); }
      if (x.apercu) { li.appendChild(el('p', { 'class': 'mm120-apercu', text: x.apercu })); }
      var pr = x.preuve || {};
      if (pr.mode === 'imap') {
        li.appendChild(el('p', { 'class': 'mm120-preuve', text: 'Déposé dans « ' + (pr.dossier || 'Brouillons') + ' » et relu' + (pr.destinataire ? ' — à ' + pr.destinataire : '') +
          (pr.piece ? ' — pièce jointe : ' + pr.piece : '') + '. Rien n’est envoyé.' }));
      }
      if (x.remis) { li.appendChild(el('p', { 'class': 'mm120-preuve', text: 'Remise du ' + (x.remis.jour || '') + (x.remis.preuve ? ' — preuve : ' + x.remis.preuve : '') })); }
      if (x.motif) { li.appendChild(el('p', { 'class': 'mm120-avis', text: x.motif })); }
      if ((x.tableau || []).length) {
        var d = el('details', { 'class': 'mm120-plis' }, [el('summary', { text: 'Détail (' + x.tableau.length + ')' })]);
        var ol = el('ol', { 'class': 'mm120-tableau' });
        x.tableau.forEach(function (r) {
          ol.appendChild(el('li', {}, [el('strong', { text: (r.nature || '') + (r.n ? ' — § ' + r.n : '') + ' : ' }), document.createTextNode(r.texte || ''),
            (r.pieces || []).length ? el('span', { 'class': 'mm120-source', text: ' (pièces n° ' + r.pieces.join(', ') + ')' }) : null,
            r.passage ? el('blockquote', { 'class': 'mm120-passage', text: r.passage }) : null]));
        });
        d.appendChild(ol); li.appendChild(d);
      }
      ul.appendChild(li);
    });
    s.appendChild(ul);
    var reste = v.reste_a_verifier || [];
    if (reste.length) {
      var r = el('div', { 'class': 'mm120-reste', role: 'note' }, [el('h5', { text: 'Reste à vérifier (' + reste.length + ')' })]);
      var ur = el('ul'); reste.forEach(function (x) { ur.appendChild(el('li', { text: x })); }); r.appendChild(ur); s.appendChild(r);
    }
    return s;
  };

  // ---------------------------------------------------------------------------------------------- 4. Prochaine action
  Carte.prototype.blocProchaine = function (v, id) {
    var self = this, p = v.prochaine || {}, s = section('mm120-prochaine', 'Prochaine action', id + '-prochaine');
    s.appendChild(el('p', { 'class': 'mm120-decision', 'data-code': p.code || '', text: p.libelle || '' }));
    var actions = el('p', { 'class': 'mm120-actions' });
    if (p.code === 'preparer') {
      actions.appendChild(bouton(p.bouton || 'Préparer les travaux', 'ax-btn mm120-avancer', function (ev) { self.envoyer('avancer', {}, ev.currentTarget, 'Préparation…'); }));
    } else if (p.code === 'completer') {
      actions.appendChild(bouton('Aller aux questions', 'ax-btn ghost', function () {
        var q = self.corps.querySelector('.mm120-question input, .mm120-question textarea, .mm120-question button'); if (q) { q.focus(); }
      }));
    } else if (p.code === 'reprendre') {
      var geste = {}; geste[p.etape] = {};
      actions.appendChild(bouton(p.bouton || 'Reprendre', 'ax-btn mm120-reprendre', function (ev) { self.envoyer('avancer', { geste: geste }, ev.currentTarget, 'Reprise…'); }));
      if (p.redeposer) {
        actions.appendChild(bouton('Redéposer après vérification', 'ax-btn ghost mm120-redeposer', function (ev) {
          var g = {}; g[p.etape] = { redeposer: true };
          self.envoyer('avancer', { geste: g }, ev.currentTarget, 'Nouveau dépôt après votre vérification…');
        }));
      }
    } else if (p.code === 'geste') {
      var f = el('form', { 'class': 'mm120-remise', 'aria-label': 'Déclarer la version remise' });
      var preuve = el('input', { id: id + '-preuve', type: 'text', maxlength: '500', 'class': 'mm120-entree', autocomplete: 'off',
        placeholder: 'Accusé, référence ou mode de remise (facultatif)' });
      f.appendChild(el('label', { 'for': id + '-preuve', text: 'Preuve de la remise' }));
      f.appendChild(preuve);
      f.appendChild(el('button', { type: 'submit', 'class': 'ax-btn mm120-declarer', text: 'Déclarer la version remise' }));
      f.addEventListener('submit', function (ev) {
        ev.preventDefault();
        self.envoyer('remise', { preuve: preuve.value }, f.querySelector('.mm120-declarer'), 'Conservation de la version remise…');
      });
      s.appendChild(f);
    } else if (p.code === 'valider') {
      actions.appendChild(bouton(p.bouton || 'Valider l’ensemble', 'ax-btn mm120-valider', function (ev) {
        self.envoyer('valider', { empreinte: v.empreinte }, ev.currentTarget, 'Relecture des fichiers puis validation…');
      }));
      actions.appendChild(bouton('Vérifier', 'ax-btn ghost mm120-verifier', function (ev) { self.envoyer('verifier', {}, ev.currentTarget, 'Vérification…'); }));
    } else if (p.code === 'verifier') {
      actions.appendChild(bouton('Vérifier', 'ax-btn mm120-verifier', function (ev) { self.envoyer('verifier', {}, ev.currentTarget, 'Vérification…'); }));
    }
    if (actions.childNodes.length) { s.appendChild(actions); }
    var d = el('details', { 'class': 'mm120-plis mm120-details' }, [el('summary', { text: 'Détails' })]);
    if (p.detail) { d.appendChild(el('p', { text: p.detail })); }
    var ol = el('ol', { 'class': 'mm120-etapes' });
    (v.etapes || []).forEach(function (x) {
      ol.appendChild(el('li', { 'data-etat': x.etat }, [el('span', { 'class': 'mm120-nom', text: x.libelle }), el('span', { 'class': 'mm120-pastille', 'data-etat': x.etat, text: x.etat_libelle }),
        el('span', { 'class': 'mm120-source', text: x.competence + (x.facultative ? ' — facultative' : '') }), x.message ? el('p', { 'class': 'mm120-apercu', text: x.message }) : null]));
    });
    d.appendChild(ol);
    if ((v.controles || []).length) {
      var uc = el('ul', { 'class': 'mm120-controles' }); v.controles.forEach(function (x) { uc.appendChild(el('li', { text: x })); });
      d.appendChild(el('p', { text: 'Contrôles de fin :' })); d.appendChild(uc);
    }
    s.appendChild(d);
    s.appendChild(el('p', { 'class': 'mm120-note', text: v.note || '' }));
    return s;
  };

  // ---------------------------------------------------------------------------------------------- 5. De la demande au règlement (5.6.120, PV5)
  // Chaîne lue par le serveur dans les registres existants ; un seul geste proposé (le suivant) ; émission et encaissement restent dans
  // Honoraires et facturation (lien). Rien n'est envoyé ni émis d'ici.
  var PASTILLE = { fait: 'fait', en_cours: 'en_cours', a_faire: 'a_completer', sans_objet: 'sans_objet' };
  Carte.prototype.blocSuite = function (v, id) {
    var self = this, k = v.continuite || {}, etapes = k.etapes || [];
    var faits = etapes.filter(function (x) { return x.etat === 'fait' || x.etat === 'sans_objet'; }).length;
    var s = section('mm120-suite', 'De la demande au règlement', id + '-suite');
    var d = el('details', { 'class': 'mm120-plis mm120-suite-plis', open: (k.geste || v.etat === 'a_valider' || v.etat === 'validee') ? true : null },
      [el('summary', { text: 'Suite de la mission : ' + faits + ' étape(s) sur ' + etapes.length })]);
    var ol = el('ol', { 'class': 'mm120-chaine' });
    etapes.forEach(function (x) {
      var li = el('li', { 'data-etape': x.code, 'data-etat': x.etat }, [el('span', { 'class': 'mm120-nom', text: x.libelle }),
        el('span', { 'class': 'mm120-pastille', 'data-etat': PASTILLE[x.etat] || 'a_completer', text: x.etat_libelle }),
        el('p', { 'class': 'mm120-apercu', text: x.detail || '' })]);
      var lien = chemin(x.href);
      if (lien) {
        li.appendChild(el('a', { href: lien, 'class': 'mm120-lien', text: x.code === 'remise' ? 'Ouvrir la version remise' : 'Ouvrir dans Honoraires et facturation' }));
      }
      if (x.action) { li.appendChild(self.gesteSuite(x.action, id)); }
      ol.appendChild(li);
    });
    d.appendChild(ol);
    if ((k.engagements || []).length) {
      var e = el('div', { 'class': 'mm120-engagements', role: 'note' }, [el('h5', { text: 'Engagements restants (' + k.engagements.length + ')' })]);
      var ul = el('ul'); k.engagements.forEach(function (x) { ul.appendChild(el('li', { text: x })); }); e.appendChild(ul); d.appendChild(e);
    }
    if (k.note) { d.appendChild(el('p', { 'class': 'mm120-note', text: k.note })); }
    s.appendChild(d);
    return s;
  };
  Carte.prototype.gesteSuite = function (a, id) {
    var self = this;
    if (a.saisie) {
      var f = el('form', { 'class': 'mm120-geste-suite', 'data-geste': a.code });
      var champ = el('input', { id: id + '-suite-' + a.code, type: 'text', maxlength: '300', 'class': 'mm120-entree', autocomplete: 'off' });
      f.appendChild(el('label', { 'for': champ.id, text: a.saisie }));
      f.appendChild(champ);
      f.appendChild(el('button', { type: 'submit', 'class': 'ax-btn mm120-geste', 'data-geste': a.code, text: a.libelle }));
      f.addEventListener('submit', function (ev) {
        ev.preventDefault();
        self.envoyer('gestion', { action: a.code, preuve: champ.value }, f.querySelector('button'), 'Enregistrement…');
      });
      return f;
    }
    return el('p', { 'class': 'mm120-actions' }, [bouton(a.libelle, 'ax-btn mm120-geste', function (ev) {
      self.envoyer('gestion', { action: a.code }, ev.currentTarget, 'Enregistrement…');
    }, { 'data-geste': a.code })]);
  };

  // ---------------------------------------------------------------------------------------------- lancement (fiche du dossier, Produire)
  document.addEventListener('click', function (ev) {
    var b = ev.target && ev.target.closest ? ev.target.closest('[data-mm120-lancer]') : null;
    if (!b) { return; }
    ev.preventDefault();
    var zone = b.closest('.mm120-dossier, .p120') || document;
    var statut = zone.querySelector('.mm120-statut, [data-p120-etat]');
    var choix = document.querySelector('#p120-dossier');
    var dossier = b.getAttribute('data-dossier') || (choix ? choix.value : '');
    function dire(t) { if (statut) { statut.textContent = t; } }
    if (!dossier) {   // 5.6.122 : sur la page Rédiger, le message est sur la carte (elle se rédige dans un dossier)
      var p120 = b.closest('[data-p120]');
      if (p120 && typeof p120.axDossierRequis === 'function') { p120.axDossierRequis(b); return; }
      dire('Choisissez d’abord le dossier en cours : la mission et ses travaux sont ceux d’un dossier.'); if (choix) { choix.focus(); } return;
    }
    if (b.disabled) { return; }
    b.disabled = true; b.setAttribute('aria-busy', 'true');
    dire('Lancement de la mission…');
    var ligne = b.closest('.mm120-modele');
    var documents = ligne ? Array.prototype.map.call(ligne.querySelectorAll('input[data-mm120-document]:checked'), function (x) { return x.getAttribute('data-mm120-document'); }) : [];
    api('lancer', { modele: b.getAttribute('data-mm120-lancer'), dossier: dossier, request_key: cle(), documents: documents,
                    origine: choix && !b.closest('.mm120-dossier') ? 'produire' : 'dossier' })
      .then(function (r) {
        b.disabled = false; b.removeAttribute('aria-busy');
        if (!r.ok) { dire(r.donnees.message || 'Lancement refusé : rien n’a été créé.'); return; }
        dire('Mission lancée : ouverture…');
        root.location.href = prefix + '/missions#mission-' + encodeURIComponent(r.donnees.id);
      });
  });

  root.axiorhubModeles56120 = {
    carte: function (m, c) {
      if (!m || !m.modele120 || !c) { return; }
      var zone = el('div', { 'class': 'mm120-carte', 'data-mission-modele': m.id });
      c.appendChild(zone);
      new Carte(m, zone).rendre();
    }
  };
}(window));
