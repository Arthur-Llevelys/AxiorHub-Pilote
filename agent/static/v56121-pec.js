/* AxiorHub 5.6.121 (lot PC) — « Prendre en charge » : l'avocat confie un travail, AxiorHub rend un résultat à relire.
   Page commune /prendre-en-charge : travaux proposés pour le courriel, le document ou le dossier ; lancement, suivi, résultat (projet,
   pièces utilisées, ce qui manque, question précise), choix du dossier en un clic, dépôt dans Brouillons sur geste seulement.
   Bouton « Prendre en charge » du courriel ouvert (barre de v5628.js). Tout le texte venu du serveur est posé par textContent : aucun HTML
   reçu n'est injecté. Rien n'est envoyé, déposé ni facturé sans un clic de la personne.
   5.6.121 (lot SVA, cahier § 11) : le travail adapté à la cible est lancé d'office, une fois (SV1) ; les choix faits par AxiorHub sont dits en une
   ligne et corrigeables après coup (dossier, consigne, autre travail) ; les étapes et le détail technique restent repliés (SV2) ; au premier
   dépôt sans messagerie reliée, la carte « Reliez votre messagerie » s'ouvre et le dépôt reprend ensuite (SV3) ; « À vérifier » seulement
   pour ce qui est sans source ou daté, le reste en remarques (SV6). */
(function () {
  'use strict';
  if (window.axh56121pec) return;
  var meta = function (n) { return (document.querySelector('meta[name="' + n + '"]') || {}).content || ''; };
  var prefix = meta('axiorhub-prefix'), csrf = meta('axiorhub-csrf');
  var R = 'm56121/pec/';
  var ATTENTE = 2000;
  /* SV3 : reprise demandée par l'adresse (« ?reprendre=deposer », posée quand la carte de la messagerie s'ouvre), lue AVANT que l'affichage du
     travail ne remplace l'adresse ; consommée une seule fois. */
  var REPRENDRE = (function () { try { return new URLSearchParams(window.location.search).get('reprendre') || ''; } catch (e) { return ''; } })();

  function el(tag, attrs, children) {
    var node = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      if (k === 'text') node.textContent = attrs[k];
      else if (k === 'class') node.className = attrs[k];
      else if (attrs[k] !== null && attrs[k] !== undefined && attrs[k] !== false) node.setAttribute(k, attrs[k]);
    });
    (children || []).forEach(function (c) { if (c) node.appendChild(typeof c === 'string' ? document.createTextNode(c) : c); });
    return node;
  }
  function api(name, body) {
    var opts = body === undefined ? { credentials: 'same-origin', cache: 'no-store' } : {
      method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }, body: JSON.stringify(body)
    };
    return fetch(prefix + '/api440/' + R + name, opts).then(function (r) {
      return r.json().catch(function () { return { error: 'reponse_invalide', message: 'Réponse inattendue du serveur.' }; }).then(function (d) {
        if (d && d.error) { var x = new Error(d.message || 'Une erreur est survenue.'); x.code = d.error; x.statut = r.status; throw x; }
        return d;
      });
    });
  }
  function liste(titre, items, cls) {
    if (!items || !items.length) return null;
    return el('section', { 'class': 'pec121-bloc ' + (cls || '') }, [el('h3', { text: titre }),
      el('ul', {}, items.map(function (x) { return el('li', { text: typeof x === 'string' ? x : (x.libelle + (x.genre ? ' — ' + x.genre : '') + (x.partielle ? ' (lue en partie)' : '')) }); }))]);
  }
  function lienBtn(texte, href, cls, attrs) {
    var a = el('a', Object.assign({ 'class': 'ax-btn ' + (cls || 'ghost'), href: href, text: texte }, attrs || {}));
    return a;
  }

  // ------------------------------------------------------------------ rendu d'un travail
  function Travail(zone) {
    this.zone = zone; this.vue = null; this.minuteur = null; this.occupe = false;
  }
  Travail.prototype.dire = function (texte, erreur) {
    var s = this.zone.querySelector('.pec121-statut');
    if (s) { s.textContent = texte || ''; s.classList.toggle('pec121-erreur', !!erreur); }
  };
  Travail.prototype.suivre = function () {
    var self = this;
    if (this.minuteur) clearTimeout(this.minuteur);
    if (!this.vue || this.vue.etat !== 'en_cours') return;
    this.minuteur = setTimeout(function () {
      api('travail?id=' + encodeURIComponent(self.vue.id)).then(function (v) { self.afficher(v); }).catch(function (e) { self.dire(e.message, true); self.suivre(); });
    }, ATTENTE);
  };
  Travail.prototype.poster = function (route, corps, bouton) {
    var self = this;
    if (this.occupe) return Promise.resolve();
    this.occupe = true;
    if (bouton) { bouton.disabled = true; bouton.setAttribute('aria-busy', 'true'); }
    return api(route, corps).then(function (v) {
      self.afficher(v);
      if (v.message) self.dire(v.message);
    }).catch(function (e) { self.dire(e.message, true); self.erreur(e, route); }).then(function () {
      self.occupe = false;
      if (bouton && document.body.contains(bouton)) { bouton.disabled = false; bouton.removeAttribute('aria-busy'); }
    });
  };
  Travail.prototype.afficher = function (v) {
    var self = this;
    this.vue = v;
    var z = this.zone;
    z.hidden = false;
    z.setAttribute('data-pec121-travail', v.id);
    z.setAttribute('data-pec121-etat', v.etat);
    z.textContent = '';
    try { if (window.history && window.history.replaceState && v.ouvrir) window.history.replaceState(null, '', v.ouvrir); } catch (e) { /* adresse inchangée */ }
    var res = v.resultat || {};
    var tete = el('header', { 'class': 'pec121-tete' }, [
      el('h2', { text: v.intention_libelle || 'Travail' }),
      el('p', { 'class': 'pec121-etat pec121-etat-' + v.etat, text: v.etat_libelle })]);
    z.appendChild(tete);
    if (res.objet) z.appendChild(el('p', { 'class': 'ax-muted', text: res.objet + (res.expediteur ? ' — ' + res.expediteur : '') }));
    if (v.dossier) z.appendChild(el('p', { 'class': 'pec121-dossier' }, ['Dossier : ', el('a', { href: v.dossier.ouvrir, text: v.dossier.libelle })]));
    z.appendChild(el('p', { 'class': 'pec121-statut', role: 'status', 'aria-live': 'polite', text: v.message || '' }));
    if (v.etat === 'en_cours') z.appendChild(el('p', { 'class': 'pec121-attente', 'aria-hidden': 'true', text: '…' }));
    if (v.etat === 'dossier_a_choisir') this.choixDossier(res.dossier_propose || {});
    if (v.etat === 'a_preciser') this.preciser(v);
    if (v.choix && v.choix.length) this.choix(v);
    if (v.question && v.question.texte) this.question(v.question);
    if (res.projet) {
      z.appendChild(el('section', { 'class': 'pec121-bloc pec121-projet' }, [el('h3', { text: 'Projet de réponse' }),
        el('div', { 'class': 'pec121-texte', 'data-pec121-projet': '', text: res.projet })]));
    }
    (res.fichiers || []).forEach(function (f) {
      if (f.verifie && v.dossier && /\.docx$/i.test(f.chemin || '')) {
        var url = prefix + '/documents/edit?' + new URLSearchParams({vue: 'scindee', path: f.chemin, matter: v.dossier.id}).toString();
        z.appendChild(lienBtn('Confronter à une pièce · ' + f.nom, url + '#confronter', 'ghost'));
      }
      z.appendChild(el('p', { 'class': 'pec121-fichier' }, [f.ouvrir ? el('a', { href: f.ouvrir, 'data-pec121-fichier': f.nom, text: f.nom }) : el('strong', { 'data-pec121-fichier': f.nom, text: f.nom }),
        el('span', { 'class': 'ax-muted', text: f.verifie ? ' — écrit dans le dossier et relu' : ' — écriture à vérifier' })]));
    });
    if (res.cadre && res.cadre.libelle) z.appendChild(el('p', { 'class': 'pec121-cadre', 'data-pec121-cadre': res.cadre.source || '', text: res.cadre.libelle }));   // 5.6.121 (lot MC)
    if (res.playbook) z.appendChild(el('p', { 'class': 'pec121-mention', text: res.playbook.mention }));
    if (res.recapitulatif) {   // 5.6.126 (lot WR) : ce qui a été modifié, ce qui reste à décider
      var mo = liste('Ce qui a été modifié', res.recapitulatif.modifie, 'pec121-modifie'); if (mo) z.appendChild(mo);
      var ad = liste('Ce qui reste à décider', res.recapitulatif.a_decider, 'pec121-a-decider'); if (ad) z.appendChild(ad);
    }
    if (res.points && res.points.length) {
      var t = el('table', { 'class': 'pec121-table' }, [el('thead', {}, [el('tr', {}, ['Clause ou règle', 'Proposition', 'Motif ou constat', 'Risque'].map(function (h) { return el('th', { scope: 'col', text: h }); }))])]);
      var tb = el('tbody');
      res.points.forEach(function (p) { tb.appendChild(el('tr', {}, [p.clause, p.proposition, p.motif, p.risque].map(function (c) { return el('td', { text: c || '—' }); }))); });
      t.appendChild(tb);
      z.appendChild(el('section', { 'class': 'pec121-bloc' }, [el('h3', { text: 'Points à négocier' }), t]));
    }
    if (res.actions && res.actions.length) {
      var la = liste('Prochaines actions', res.actions.map(function (x) { return x.texte + ' (' + x.source + ')'; }));
      res.actions.forEach(function (x, i) {   // 5.6.121 (lot QB) : renvoi vers l'écran des délais du droit du dossier
        if (!x.ouvrir) return;
        var li = la.querySelectorAll('li')[i];
        if (li) { li.appendChild(document.createTextNode(' ')); li.appendChild(el('a', { href: x.ouvrir, 'data-pec121-delais': '', text: 'Ouvrir les délais' })); }
      });
      z.appendChild(la);
    }
    if (res.echeances && res.echeances.length) z.appendChild(liste('Échéances à confirmer', res.echeances.map(function (x) { return x.date_fr + ' — ' + x.libelle + ' : ' + x.etat + (x.source ? ' (' + x.source + ')' : ''); }), 'pec121-verifier pec121-echeances'));
    var u = liste('Pièces utilisées', res.utilisees, 'pec121-utilisees'); if (u) z.appendChild(u);
    var m = liste('Ce qui manque', res.manque, 'pec121-manque'); if (m) z.appendChild(m);
    var av = liste('À vérifier', res.a_verifier, 'pec121-verifier'); if (av) z.appendChild(av);
    if (res.remarques && res.remarques.length) {   // SV6 : sans bandeau, repliées
      var rq = el('details', { 'class': 'pec121-remarques' }, [el('summary', { text: 'Remarques (' + res.remarques.length + ')' })]);
      rq.appendChild(el('ul', {}, res.remarques.map(function (x) { return el('li', { text: x }); })));
      z.appendChild(rq);
    }
    if (res.consultees && res.consultees.length) {
      var d = el('details', { 'class': 'pec121-consultees' }, [el('summary', { text: 'Également consultées (' + res.consultees.length + ')' })]);
      d.appendChild(el('ul', {}, res.consultees.map(function (x) { return el('li', { text: x.libelle + ' — ' + x.genre }); })));
      z.appendChild(d);
    }
    var gestes = el('p', { 'class': 'pec121-gestes' });
    if (v.intention === 'reponse' && (v.etat === 'pret' || v.etat === 'a_completer') && res.depot_possible && !res.depot) {
      var dep = el('button', { type: 'button', 'class': 'ax-btn', 'data-pec121-deposer': '', text: 'Déposer dans Brouillons' });
      dep.title = 'Déposer ce projet dans le dossier Brouillons de la messagerie (rien n’est envoyé)';
      dep.addEventListener('click', function () { self.poster('deposer', { travail: v.id }, dep); });
      gestes.appendChild(dep);
    }
    if (res.depot) gestes.appendChild(el('span', { 'class': 'pec121-depose', text: 'Déposé dans Brouillons — rien n’a été envoyé.' }));
    if (v.termine || v.etat === 'en_cours') gestes.appendChild(lienBtn('Ouvrir « À relire »', v.a_relire, 'ghost'));
    if (v.etat === 'interrompu') {
      var relancer = el('button', { type: 'button', 'class': 'ax-btn ghost', text: 'Relancer' });
      relancer.addEventListener('click', function () { self.poster('lancer', { intention: v.intention, cible: v.cible, remplace: v.id }, relancer); });
      gestes.appendChild(relancer);
    }
    if (v.autre_travail) gestes.appendChild(lienBtn(v.autre_travail.libelle, v.autre_travail.ouvrir, 'ghost', { 'data-pec121-autre': v.autre_travail.intention }));
    if (gestes.childNodes.length) z.appendChild(gestes);
    if (v.termine && v.etat !== 'a_preciser' && v.cible && v.cible.type) this.consigne(v);
    if (res.technique) {
      var det = el('details', { 'class': 'pec121-technique' }, [el('summary', { text: 'Détail technique' })]);
      det.appendChild(el('pre', { text: JSON.stringify(res.technique, null, 2) }));
      z.appendChild(det);
    }
    z.setAttribute('data-pec121-budget', String((v.budget || {}).gestes || ''));
    this.suivre();
    this.reprendre(v);
  };
  /* SV1 : choix faits par AxiorHub, dits en une ligne ; le dossier se corrige après coup (créer ou rattacher, puis la préparation repart). */
  Travail.prototype.choix = function (v) {
    var self = this, z = this.zone;
    var ligne = el('p', { 'class': 'pec121-choix-auto', 'data-pec121-choix': '' }, [el('span', { 'class': 'pec121-choix-titre', text: 'Choix faits pour vous : ' })]);
    v.choix.forEach(function (c, i) {
      if (i) ligne.appendChild(document.createTextNode(' · '));
      ligne.appendChild(el('span', { 'class': 'pec121-choix-item', title: c.raison || '', text: c.quoi + ' : ' + c.valeur }));
    });
    z.appendChild(ligne);
    var corrigerDossier = v.choix.some(function (c) { return c.corriger === 'dossier'; });
    if (corrigerDossier && v.termine && v.intention === 'reponse') {
      var det = el('details', { 'class': 'pec121-corriger', 'data-pec121-corriger': 'dossier' }, [el('summary', { text: 'Corriger le dossier' })]);
      z.appendChild(det);
      var garde = this.zone;
      this.zone = det;
      this.choixDossier((v.resultat || {}).dossier_propose || {}, true);
      this.zone = garde;
    }
  };
  /* SV1 : la consigne n'est plus demandée avant ; elle corrige le résultat après coup (le travail repart, l'ancien est remplacé). */
  Travail.prototype.consigne = function (v) {
    var self = this;
    var det = el('details', { 'class': 'pec121-corriger', 'data-pec121-corriger': 'consigne' }, [el('summary', { text: 'Relancer avec une consigne' })]);
    var champ = el('input', { type: 'text', id: 'pec121-consigne-apres', maxlength: '2000', 'data-pec121-consigne-apres': '',
      placeholder: 'Exemple : accepte le principe, ton cordial' });
    var go = el('button', { type: 'button', 'class': 'ax-btn ghost', 'data-pec121-relancer': '', text: 'Relancer' });
    go.addEventListener('click', function () {
      if (!champ.value.trim()) { champ.focus(); return; }
      var cible = Object.assign({}, v.cible || {}, { consigne: champ.value.trim() });
      if (v.dossier && !cible.dossier) cible.dossier = v.dossier.id;
      if (cible.sans_dossier_auto) { delete cible.sans_dossier; delete cible.sans_dossier_auto; }   // le dossier reste à retrouver ou à proposer
      self.poster('lancer', { intention: v.intention, cible: cible, remplace: v.id }, go);
    });
    det.appendChild(el('p', {}, [el('label', { 'for': 'pec121-consigne-apres', text: 'Consigne' }), champ, go]));
    this.zone.appendChild(det);
  };
  /* SV3 : la messagerie se relie au moment où elle sert ; l'action reprend ensuite, une fois. */
  Travail.prototype.erreur = function (e, route) {
    if (route !== 'deposer' || (e.code !== 'messagerie_a_relier' && e.code !== 'messagerie_mot_de_passe_refuse')) return;
    montrerRelier(this.vue, true);
  };
  Travail.prototype.reprendre = function (v) {
    if (REPRENDRE !== 'deposer') return;
    var res = v.resultat || {};
    if (v.intention !== 'reponse' || (v.etat !== 'pret' && v.etat !== 'a_completer') || !res.depot_possible || res.depot || v.a_configurer) return;
    REPRENDRE = '';
    try { window.history.replaceState(null, '', v.ouvrir); } catch (err) { /* adresse inchangée */ }
    var b = this.zone.querySelector('[data-pec121-deposer]');
    this.poster('deposer', { travail: v.id }, b);
  };
  Travail.prototype.question = function (q) {
    var self = this, z = this.zone;
    var champ = el('textarea', { id: 'pec121-reponse', rows: '2', maxlength: '2000', 'data-pec121-reponse': '' });
    var ok = el('button', { type: 'button', 'class': 'ax-btn', 'data-pec121-repondre': '', text: 'Répondre' });
    ok.addEventListener('click', function () {
      if (!champ.value.trim()) { self.dire('Écrivez la réponse à la question avant de valider.', true); champ.focus(); return; }
      self.poster('question', { travail: self.vue.id, reponse: champ.value }, ok);
    });
    z.appendChild(el('section', { 'class': 'pec121-question', role: 'group', 'aria-labelledby': 'pec121-q' }, [
      el('h3', { id: 'pec121-q', text: 'Une question' }), el('p', { 'data-pec121-question': '', text: q.texte }),
      el('label', { 'for': 'pec121-reponse', text: 'Votre réponse' }), champ, el('p', {}, [ok])]));
  };
  Travail.prototype.choixDossier = function (p, apres) {
    var self = this, z = this.zone;
    var box = el('section', { 'class': 'pec121-bloc pec121-choix' }, [el('h3', { text: apres ? 'Dossier de ce courriel (la préparation repart dans ce dossier)' : 'Dossier de ce courriel' })]);
    var client = el('input', { type: 'text', id: 'pec121-client', maxlength: '120', value: p.client_name || '' });
    var titre = el('input', { type: 'text', id: 'pec121-intitule', maxlength: '120', value: p.title || '' });
    var creer = el('button', { type: 'button', 'class': 'ax-btn', 'data-pec121-creer': '', text: 'Créer le dossier et préparer' });
    creer.addEventListener('click', function () { self.poster('dossier', { travail: self.vue.id, mode: 'creer', client_name: client.value, title: titre.value }, creer); });
    box.appendChild(el('div', { 'class': 'pec121-creer' }, [el('label', { 'for': 'pec121-client', text: 'Client' }), client,
      el('label', { 'for': 'pec121-intitule', text: 'Intitulé' }), titre, creer]));
    if (!p.possible) box.appendChild(el('p', { 'class': 'ax-muted', text: 'Aucun emplacement de dossiers n’est encore réglé : la création peut être refusée ; préparez alors la réponse sans dossier.' }));
    if (p.dossiers && p.dossiers.length) {
      var sel = el('select', { id: 'pec121-existant' }, p.dossiers.map(function (x) { return el('option', { value: x.id, text: x.libelle }); }));
      var rat = el('button', { type: 'button', 'class': 'ax-btn ghost', 'data-pec121-rattacher': '', text: 'Rattacher et préparer' });
      rat.addEventListener('click', function () { self.poster('dossier', { travail: self.vue.id, mode: 'rattacher', dossier: sel.value }, rat); });
      box.appendChild(el('p', {}, [el('label', { 'for': 'pec121-existant', text: 'Ou un dossier existant' }), sel, rat]));
    }
    if (!apres) {
      var sans = el('button', { type: 'button', 'class': 'ax-btn ghost', 'data-pec121-sans': '', text: 'Préparer sans dossier' });
      sans.addEventListener('click', function () { self.poster('dossier', { travail: self.vue.id, mode: 'sans' }, sans); });
      box.appendChild(el('p', {}, [sans]));
    }
    z.appendChild(box);
  };
  Travail.prototype.preciser = function (v) {
    var z = this.zone;
    if (v.intention === 'reponse') {   // le courriel se désigne dans Courriels ; sans messagerie, la carte de la messagerie est déjà ouverte
      if (!v.a_configurer) z.appendChild(el('p', {}, [lienBtn('Ouvrir Courriels', prefix + '/courriels', 'ghost')]));
      return;
    }
    if (!v.dossiers || !v.dossiers.length) return;
    var sel = el('select', { id: 'pec121-preciser' }, v.dossiers.map(function (x) { return el('option', { value: x.id, text: x.libelle }); }));
    var go = el('button', { type: 'button', 'class': 'ax-btn', text: 'Prendre en charge ce dossier' });
    go.addEventListener('click', function () { window.location.href = prefix + '/prendre-en-charge?dossier=' + encodeURIComponent(sel.value); });
    z.appendChild(el('p', {}, [el('label', { 'for': 'pec121-preciser', text: 'Dossier' }), sel, go]));
  };

  // ------------------------------------------------------------------ SV3 : carte « Reliez votre messagerie »
  function montrerRelier(v, reprendre) {
    var carte = document.querySelector('[data-pec121-relier]');
    if (!carte) return;
    carte.hidden = false;
    if (reprendre && v && v.id) {   // après l'enregistrement, la carte recharge la page : le dépôt reprend alors, une fois
      try { window.history.replaceState(null, '', prefix + '/prendre-en-charge?travail=' + encodeURIComponent(v.id) + '&reprendre=deposer'); } catch (err) { /* sans reprise */ }
    }
    var adresse = carte.querySelector('input[name="adresse"]'), mdp = carte.querySelector('input[name="mot_de_passe"]');
    var proposee = carte.getAttribute('data-pec121-adresse') || '';
    if (adresse && !adresse.value && proposee) adresse.value = proposee;
    var focus = adresse && !adresse.value ? adresse : mdp;
    try { carte.scrollIntoView({ block: 'nearest' }); } catch (err) { /* ancien navigateur */ }
    if (focus) focus.focus();
  }

  // ------------------------------------------------------------------ page commune
  function page(racine) {
    var carteRelier = racine.querySelector('[data-pec121-relier]');
    if (carteRelier && !carteRelier.hidden) montrerRelier(null, false);
    var zone = racine.querySelector('.pec121-travail');
    if (!zone) return;
    var t = new Travail(zone);
    var initiale = zone.getAttribute('data-pec121-vue');
    if (initiale) { try { t.afficher(JSON.parse(initiale)); } catch (e) { /* vue illisible : rien */ } }
    var bloc = racine.querySelector('[data-pec121-cible]');
    Array.prototype.forEach.call(racine.querySelectorAll('[data-pec121-lancer]'), function (b) {
      b.addEventListener('click', function () {
        if (b.closest && b.closest('details')) { var d = b.closest('details'); d.open = false; }
        var cible = {};
        try { cible = JSON.parse(bloc.getAttribute('data-pec121-cible') || '{}'); } catch (e) { cible = {}; }
        var intention = b.getAttribute('data-pec121-lancer');
        var consigne = racine.querySelector('[data-pec121-consigne]');
        if (consigne && consigne.value.trim()) cible.consigne = consigne.value.trim();
        var doc = racine.querySelector('[data-pec121-document]');
        if (intention === 'contrat' && cible.type === 'dossier') {
          if (!doc || !doc.value) { t.zone.hidden = false; t.zone.textContent = ''; t.zone.appendChild(el('p', { 'class': 'pec121-statut pec121-erreur', role: 'status', text: 'Quel contrat faut-il relire ? Choisissez un document Word du dossier.' })); return; }
          cible = { type: 'document', dossier: cible.dossier, chemin: doc.value };
        }
        if (intention === 'point' && cible.type === 'document') cible = { type: 'dossier', dossier: cible.dossier };
        Array.prototype.forEach.call(racine.querySelectorAll('[data-pec121-lancer]'), function (x) { x.disabled = true; });
        t.poster('lancer', { intention: intention, cible: cible }, b).then(function () {
          if (t.vue) { var c = racine.querySelector('.pec121-cible'); if (c) c.hidden = true; }
          Array.prototype.forEach.call(racine.querySelectorAll('[data-pec121-lancer]'), function (x) { x.disabled = false; });
          var s = t.zone.querySelector('.pec121-statut'); if (s) { s.setAttribute('tabindex', '-1'); s.focus(); }
        });
      });
    });
    /* SV1 : la cible suffit, le travail adapté part d'office, une seule fois pour cette adresse (un retour arrière ne relance rien). */
    var auto = bloc && bloc.getAttribute('data-pec121-auto');
    if (auto) {
      var garde = 'pec121-auto:' + window.location.pathname + window.location.search;
      var deja = false;
      try { deja = !!window.sessionStorage.getItem(garde); window.sessionStorage.setItem(garde, '1'); } catch (err) { deja = false; }
      var b0 = racine.querySelector('[data-pec121-lancer="' + auto + '"]');
      if (b0 && !deja) b0.click();
    }
    var ouvrir = racine.querySelector('[data-pec121-ouvrir-dossier]');
    if (ouvrir) ouvrir.addEventListener('click', function () {
      var s = racine.querySelector('[data-pec121-choix-dossier]');
      if (s && s.value) window.location.href = prefix + '/prendre-en-charge?dossier=' + encodeURIComponent(s.value);
    });
  }

  /* Bouton « Prendre en charge » du courriel ouvert (barre de v5628.js) : la page commune propose le travail adapté. */
  function bouton(mk, m, c) {
    if (!m || c.role === 'drafts' || c.role === 'sent') return null;
    var b = mk('🤝 Prendre en charge', 'Prendre en charge : AxiorHub prépare votre réponse (pièces utilisées, ce qui manque, une question si besoin) ; rien n’est envoyé sans vous', function () {
      var q = 'uid=' + encodeURIComponent(m.uid) + '&boite=' + encodeURIComponent(m.folder || c.folder || 'INBOX') + (m.uidvalidity ? '&validite=' + encodeURIComponent(m.uidvalidity) : '');
      window.location.href = prefix + '/prendre-en-charge?' + q;
    }, 'pec121-btn');
    b.setAttribute('data-pec121-bouton', '');
    return b;
  }

  window.axh56121pec = { bouton: bouton };
  function demarrer() { var r = document.querySelector('[data-pec121]'); if (r) page(r); }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', demarrer); else demarrer();
})();
