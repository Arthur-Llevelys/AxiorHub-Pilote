/* AxiorHub 5.6.120 (lot P) — carte « Documents de procédure : dates et informations » dans la carte du volet de l'assistant (et de la page Missions).
   Contrat avec v567.js : card(m, c) charge ce script et appelle window.axiorhubProcedure56120.carte(m, c) pour une carte de nature « procedure56120 ».
   Contenu (m.procedure120) : plan dit avant toute action (documents lus, agendas visés et leur état avec le lien de réglage, destinataires), puis
   UNE carte « Résultat à valider » : dates proposées avec leur passage source, à cocher par agenda (« Inscrire les dates cochées »), puis un
   brouillon par destinataire, affiché en entier, avec « Déposer dans Brouillons ». Le serveur (/api440/m5632/dp/…) relit mission, révision,
   agendas permis et destinataires inscrits à chaque geste ; rien n'est inscrit ni déposé sans clic, rien n'est envoyé. Aucun HTML venant du
   serveur : tout passe par textContent ; les liens de réglage sont des chemins de l'application. */
(function (root) {
  'use strict';
  if (root.axiorhubProcedure56120) { return; }
  var document = root.document;
  function meta(n) { var m = document.querySelector('meta[name="' + n + '"]'); return m ? m.getAttribute('content') : ''; }
  function config() { try { return JSON.parse((document.querySelector('#ws-ai-config') || {}).textContent || '{}'); } catch (e) { return {}; } }
  var cfg = config();
  var prefix = cfg.prefix || meta('axiorhub-prefix') || '', csrf = cfg.csrf || meta('axiorhub-csrf') || '';
  var COCHES = {};   // choix en cours (cases), gardés si le volet redessine la carte sans changement côté serveur
  var DERNIER = {};  // dernier message d'un geste, redit quand le volet redessine la carte après ce geste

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
  function api(chemin, corps) {
    var opts = { method: corps === undefined ? 'GET' : 'POST', credentials: 'same-origin', headers: {} };
    if (corps !== undefined) { opts.headers = { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }; opts.body = JSON.stringify(corps); }
    return fetch(prefix + '/api440/m5632/dp/' + chemin, opts).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (d) { return { ok: r.ok, statut: r.status, donnees: d || {} }; });
    }, function () { return { ok: false, statut: 0, donnees: { message: 'Connexion au serveur interrompue : rien n’est confirmé, réessayez.' } }; });
  }
  function lienReglage(chemin, texte) {
    if (!/^\/[A-Za-z0-9/_#?=.-]*$/.test(String(chemin || ''))) { return null; }
    return el('a', { href: prefix + chemin, 'class': 'p120-lien', text: texte });
  }

  function Carte(m, zone) {
    this.m = m; this.zone = zone; this.occupe = false;
    this.statut = el('p', { 'class': 'r118-statut p120-statut', role: 'status', 'aria-live': 'polite' });
    this.corps = el('div', { 'class': 'r118-corps p120-corps' });
    zone.appendChild(this.corps); zone.appendChild(this.statut);
    this.statut.textContent = DERNIER[m.id] || '';
  }
  Carte.prototype.dire = function (t) { this.statut.textContent = t || ''; DERNIER[this.m.id] = t || ''; };
  Carte.prototype.memo = function () {
    var p = this.m.procedure120 || {}, cle = this.m.id + '|' + (p.revision || 0);
    if (!COCHES[cle]) { COCHES = {}; COCHES[cle] = {}; }
    return COCHES[cle];
  };
  Carte.prototype.envoyer = function (action, corps, b) {
    var self = this;
    if (this.occupe) { return; }
    this.occupe = true; if (b) { b.disabled = true; b.setAttribute('aria-busy', 'true'); }
    this.dire(action === 'inscrire' ? 'Inscription en cours…' : 'Dépôt en cours…');
    corps.mission = this.m.id;
    api(action, corps).then(function (r) {
      self.occupe = false; if (b) { b.disabled = false; b.removeAttribute('aria-busy'); }
      if (!r.ok) { self.dire(r.donnees.message || 'Action refusée : rien n’a été inscrit ni déposé.'); return; }
      self.m = r.donnees; self.rendre();
      if (action === 'inscrire') {
        self.dire(r.donnees.echecs ? r.donnees.inscrites + ' inscription(s) vérifiée(s), ' + r.donnees.echecs + ' en échec : cochez de nouveau pour reprendre l’agenda en échec seul.'
                                   : r.donnees.inscrites + ' inscription(s) vérifiée(s) dans vos agendas.');
      } else {
        self.dire(r.donnees.depot === 'imap_verified' ? 'Brouillon déposé dans vos Brouillons et relu. Rien n’est envoyé.'
                                                     : 'Messagerie indisponible : brouillon conservé dans AxiorHub. Rien n’est envoyé.');
      }
      if (root.axh567Suivre) { root.axh567Suivre(); }
    });
  };

  Carte.prototype.rendre = function () {
    var p = this.m.procedure120 || {}, v = p.resultat || {}, c = this.corps;
    c.textContent = '';
    c.appendChild(this.blocPlan(p.plan || {}));
    c.appendChild(el('div', { 'class': 'r118-tete' }, [el('h4', { text: v.titre || 'Résultat à valider' }),
      el('span', { 'class': 'r118-etat', 'data-etat': v.etat || '', text: v.etat_libelle || '' })]));
    if (v.resume) { c.appendChild(el('p', { 'class': 'r118-resume', text: v.resume })); }
    c.appendChild(this.blocDates(v));
    if ((v.brouillons || []).length) { c.appendChild(this.blocBrouillons(v)); }
    if ((v.reste_a_verifier || []).length) {
      var reste = el('section', { 'class': 'r118-reste', 'aria-label': 'Reste à vérifier' }, [el('h5', { text: 'Reste à vérifier (' + v.reste_a_verifier.length + ')' })]);
      var ul = el('ul'); v.reste_a_verifier.forEach(function (t) { ul.appendChild(el('li', { text: t })); }); reste.appendChild(ul); c.appendChild(reste);
    }
    c.appendChild(el('p', { 'class': 'r118-note', text: v.note || '' }));
  };

  Carte.prototype.blocPlan = function (plan) {
    var s = el('section', { 'class': 'p120-plan', 'aria-label': 'Ce qui sera fait' }, [el('h5', { text: 'Ce qui sera fait' })]);
    s.appendChild(el('p', { 'class': 'p120-ligne', text: 'Documents lus en entier : ' + ((plan.documents || []).join(', ') || 'aucun') + '.' }));
    if ((plan.agendas || []).length) {
      var ua = el('ul', { 'class': 'p120-agendas' });
      plan.agendas.forEach(function (a) {
        var li = el('li', { 'data-etat': a.etat }, [el('strong', { text: a.libelle }), ' ', el('span', { 'class': 'r118-pastille', 'data-etat': a.etat === 'pret' ? 'pret' : 'a_verifier', text: a.etat_libelle }),
          ' ', el('span', { text: a.message })]);
        if (a.lien) { var l = lienReglage(a.lien, a.fournisseur === 'google' ? 'Ouvrir l’assistant Google' : 'Régler les agendas'); if (l) { li.appendChild(document.createTextNode(' ')); li.appendChild(l); } }
        ua.appendChild(li);
      });
      s.appendChild(ua);
    } else {
      s.appendChild(el('p', { 'class': 'p120-ligne', text: 'Aucun agenda demandé : les dates sont proposées sans inscription.' }));
    }
    if ((plan.destinataires || []).length) {
      var ud = el('ul', { 'class': 'p120-destinataires' });
      plan.destinataires.forEach(function (d) {
        ud.appendChild(el('li', { 'data-etat': d.etat }, [el('strong', { text: d.role_libelle }), ' ', d.nom ? d.nom + (d.email && d.email !== d.nom ? ' · ' + d.email : '') : '',
          d.message ? el('span', { 'class': 'p120-avis', text: ' — ' + d.message }) : null]));
      });
      s.appendChild(ud);
    }
    return s;
  };

  Carte.prototype.blocDates = function (v) {
    var self = this, memo = this.memo(), cibles = v.cibles || [];
    var s = el('section', { 'class': 'p120-dates', 'aria-label': 'Dates proposées' }, [el('h5', { text: 'Dates proposées (' + (v.dates || []).length + ')' })]);
    if (!(v.dates || []).length) { s.appendChild(el('p', { text: 'Aucune date certaine trouvée dans ces documents.' })); return s; }
    var liste = el('ol', { 'class': 'p120-liste' });
    v.dates.forEach(function (d, i) {
      var etat = memo[d.cle] || (memo[d.cle] = { cibles: (d.cibles || []).slice(), ignorer: d.decision === 'ignore' });
      var li = el('li', { 'class': 'p120-date' + (d.a_preciser ? ' p120-a-preciser' : ''), 'data-cle': d.cle });
      li.appendChild(el('p', { 'class': 'p120-quand' }, [el('strong', { text: d.titre }), ' — ', d.quand]));
      li.appendChild(el('blockquote', { 'class': 'p120-passage', text: '« ' + d.passage + ' » — ' + d.source + (d.citation ? ', ' + d.citation : '') }));
      if (d.a_preciser) { li.appendChild(el('p', { 'class': 'p120-avis', text: 'Date calculée ou incertaine : contrôlez-la sur la pièce avant de l’inscrire.' })); }
      if (cibles.length) {
        var fs = el('fieldset', { 'class': 'p120-cibles' }, [el('legend', { 'class': 'p120-legende', text: 'Inscrire dans' })]);
        cibles.forEach(function (t, k) {
          var id = 'p120-' + self.m.id.slice(5, 13) + '-' + i + '-' + k;
          var cb = el('input', { type: 'checkbox', id: id, value: t.id, 'data-p120-cible': t.id });
          cb.checked = etat.cibles.indexOf(t.id) !== -1 && !etat.ignorer; cb.disabled = etat.ignorer;
          cb.addEventListener('change', function () {
            etat.cibles = etat.cibles.filter(function (x) { return x !== t.id; }); if (cb.checked) { etat.cibles.push(t.id); }
          });
          var effet = (d.effets || {})[t.id];
          var lab = el('label', { 'for': id, 'class': 'p120-cible' }, [cb, ' ', t.label]);
          if (effet) { lab.appendChild(el('span', { 'class': 'p120-effet', 'data-etat': effet.etat, text: effet.etat === 'done' ? ' — inscrit et vérifié' : ' — ' + (effet.etat === 'failed' ? 'échec : ' + effet.erreur : effet.etat) })); }
          fs.appendChild(lab);
        });
        var ign = el('input', { type: 'checkbox', id: 'p120-ign-' + self.m.id.slice(5, 13) + '-' + i, 'data-p120-ignorer': '1' });
        ign.checked = etat.ignorer;
        ign.addEventListener('change', function () {
          etat.ignorer = ign.checked;
          fs.querySelectorAll('input[data-p120-cible]').forEach(function (x) { x.disabled = ign.checked; if (ign.checked) { x.checked = false; } });
          if (ign.checked) { etat.cibles = []; }
        });
        fs.appendChild(el('label', { 'for': ign.id, 'class': 'p120-cible p120-ignorer' }, [ign, ' Ne pas inscrire']));
        li.appendChild(fs);
      }
      if (d.duree) { li.appendChild(el('p', { 'class': 'r118-aide', text: d.duree })); }
      liste.appendChild(li);
    });
    s.appendChild(liste);
    if (cibles.length) {
      s.appendChild(el('div', { 'class': 'r118-actions' }, [bouton('Inscrire les dates cochées', 'ax-btn p120-inscrire', function (ev) {
        var choix = {}, ignorer = [];
        v.dates.forEach(function (d) { var e = memo[d.cle] || {}; if (e.ignorer) { ignorer.push(d.cle); } else if ((e.cibles || []).length) { choix[d.cle] = e.cibles.slice(); } });
        if (!Object.keys(choix).length && !ignorer.length) { self.dire('Cochez au moins un agenda pour une date, ou « Ne pas inscrire ».'); return; }
        self.envoyer('inscrire', { choix: choix, ignorer: ignorer, revision: v.revision }, ev.currentTarget);
      })]));
    } else {
      s.appendChild(el('p', { 'class': 'r118-aide', text: 'Aucun agenda prêt pour ces dates : rien ne sera inscrit (voir « Ce qui sera fait »).' }));
    }
    return s;
  };

  Carte.prototype.blocBrouillons = function (v) {
    var self = this;
    var s = el('section', { 'class': 'p120-brouillons', 'aria-label': 'Brouillons à relire' }, [el('h5', { text: 'Brouillons à relire (' + v.brouillons.length + ')' }),
      el('p', { 'class': 'r118-aide', text: 'Relisez chaque courriel ; « Déposer dans Brouillons » le range dans votre messagerie, sans l’envoyer.' })]);
    v.brouillons.forEach(function (b) {
      var a = el('article', { 'class': 'p120-brouillon', 'data-role': b.role, 'data-etat': b.etat });
      a.appendChild(el('h6', { 'class': 'p120-dest' }, [b.role_libelle + ' : ', el('strong', { text: b.nom }), b.email && b.email !== b.nom ? ' · ' + b.email : '']));
      if (b.signalement) { a.appendChild(el('p', { 'class': 'p120-signal', role: 'note', text: b.signalement + ' : le client n’a pas autorisé l’information du dominus litis (fiche du dossier). Le brouillon ne contient que les dates.' })); }
      if (b.erreur) { a.appendChild(el('p', { 'class': 'p120-avis', text: b.erreur })); }
      if (b.objet) { a.appendChild(el('p', { 'class': 'p120-objet' }, [el('span', { 'class': 'p120-legende', text: 'Objet : ' }), b.objet])); }
      if (b.corps) { a.appendChild(el('pre', { 'class': 'p120-texte', tabindex: '0', 'aria-label': 'Texte du brouillon pour ' + b.nom, text: b.corps })); }
      if (b.deposable) {
        a.appendChild(el('div', { 'class': 'r118-actions' }, [bouton('Déposer dans Brouillons', 'ax-btn p120-deposer', function (ev) {
          self.envoyer('deposer', { role: b.role, email: b.email }, ev.currentTarget);
        })]));
      } else if (!b.erreur) {
        a.appendChild(el('p', { 'class': 'p120-depose', 'data-etat': b.etat, text: '✓ ' + b.etat_libelle }));
      }
      s.appendChild(a);
    });
    return s;
  };

  root.axiorhubProcedure56120 = {
    carte: function (m, c) {
      if (!m || !m.procedure120 || !c) { return; }
      var zone = el('div', { 'class': 'r118-carte p120-carte', 'data-mission-procedure': m.id });
      c.appendChild(zone);
      new Carte(m, zone).rendre();
    }
  };
}(window));
