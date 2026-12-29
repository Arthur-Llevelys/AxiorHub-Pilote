/* AxiorHub 5.6.118 (lot O) — carte commune « Résultat à valider » d'une mission, dans la carte du panneau Missions (et du volet de l'assistant).
   Contrat avec v567.js : card(m, c) appelle window.axiorhubResultat56118.carte(m, c) pour une mission complexe (m.resultat118).
   Contenu relu par /api440/m56118/resultat/carte : questions regroupées (trois à cinq d'abord, le reste replié, « Indispensable pour cette
   étape » / « Facultatif », suggestions en boutons, champ libre), manifeste (rôle, fichier, aperçu, empreinte, état), « Reste à vérifier »
   (toujours affiché), validation de l'ensemble sur l'empreinte affichée, correction ciblée d'une partie. Le serveur relit mission, décisions,
   empreinte et fichiers à chaque geste ; rien n'est envoyé, déposé ni signé. Aucun HTML venant du serveur : tout passe par textContent. */
(function (root) {
  'use strict';
  if (root.axiorhubResultat56118) { return; }
  var document = root.document;
  function meta(n) { var m = document.querySelector('meta[name="' + n + '"]'); return m ? m.getAttribute('content') : ''; }
  function config() { try { return JSON.parse((document.querySelector('#ws-ai-config') || {}).textContent || '{}'); } catch (e) { return {}; } }
  var cfg = config();
  var prefix = cfg.prefix || meta('axiorhub-prefix') || '', csrf = cfg.csrf || meta('axiorhub-csrf') || '';
  var VUS = {};
  var BROUILLONS = {};   // réponses en cours de saisie, gardées si le volet redessine la carte (actualisation de la mission)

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
    return fetch(prefix + '/api440/m56118/resultat/' + chemin, opts).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (d) { return { ok: r.ok, statut: r.status, donnees: d || {} }; });
    }, function () { return { ok: false, statut: 0, donnees: { message: 'Connexion au serveur interrompue : réessayez.' } }; });
  }
  function court(sha) { return String(sha || '').slice(0, 12); }
  function taille(n) { n = parseInt(n, 10) || 0; return n >= 1000000 ? (Math.round(n / 100000) / 10) + ' Mo' : (n >= 1000 ? Math.round(n / 1000) + ' Ko' : n + ' o'); }

  function Carte(m, zone) {
    this.id = (m.resultat118 || {}).mission; this.matter = m.matter || ''; this.zone = zone; this.v = null; this.minuteur = null; this.occupe = false; this.tours = 0;
    this.statut = el('p', { 'class': 'r118-statut', role: 'status', 'aria-live': 'polite' });
    this.corps = el('div', { 'class': 'r118-corps' });
    zone.appendChild(this.corps); zone.appendChild(this.statut);
  }
  Carte.prototype.dire = function (t) { this.statut.textContent = t || ''; };
  Carte.prototype.charger = function () {
    var self = this;
    return api('carte?mission=' + encodeURIComponent(this.id)).then(function (r) {
      if (!r.ok) { self.dire(r.donnees.message || 'Le résultat n’a pas pu être lu.'); return; }
      self.v = r.donnees; (root.axh134Saisie || function (c, f) { f(); })(self.corps, function () { self.rendre(); });
      if (VUS[self.id] !== undefined && VUS[self.id] !== self.v.etat && root.axh567Suivre) { root.axh567Suivre(); }
      VUS[self.id] = self.v.etat;
      clearTimeout(self.minuteur);
      if (self.v.etat === 'en_preparation' && self.tours < 200 && self.zone.isConnected) { self.tours += 1; self.minuteur = setTimeout(function () { self.charger(); }, 3000); }
    });
  };
  Carte.prototype.envoyer = function (action, corps, b) {
    var self = this;
    if (this.occupe) { return Promise.resolve(null); }
    this.occupe = true; if (b) { b.disabled = true; }
    this.dire('Enregistrement…');
    corps.mission = this.id;
    return api(action, corps).then(function (r) {
      self.occupe = false; if (b) { b.disabled = false; }
      if (!r.ok) { self.dire(r.donnees.message || 'Action refusée.'); return null; }
      self.dire('');
      self.v = r.donnees; self.rendre();
      if (root.axh567Suivre) { root.axh567Suivre(); }
      return r.donnees;
    });
  };
  Carte.prototype.rendre = function () {
    var v = this.v, c = this.corps;
    c.textContent = '';
    var tete = el('div', { 'class': 'r118-tete' }, [el('h4', { text: v.titre || 'Résultat à valider' }), el('span', { 'class': 'r118-etat', 'data-etat': v.etat, text: v.etat_libelle || '' })]);
    c.appendChild(tete);
    if (v.resume) { c.appendChild(el('p', { 'class': 'r118-resume', text: v.resume })); }
    if ((v.questions || []).length) { c.appendChild(this.blocQuestions()); }
    if (v.etat === 'en_preparation') { c.appendChild(el('p', { 'class': 'r118-attente', text: 'En préparation : ' + (v.prochaine_action || '') })); }
    if (v.sous_missions && (v.sous_missions.liste || []).length) { c.appendChild(this.blocSousMissions()); }
    if ((v.elements || []).length) {
      c.appendChild(this.blocElements());
      var premier = v.elements.filter(function (e) { return e.chemin && /\.docx$/i.test(e.chemin); })[0];
      if (premier && this.matter && root.axh134Document && this.zone.closest('#ws-ai-dock')) { root.axh134Document({ matter: this.matter, path: premier.chemin, cle: premier.sha256 || '' }); }   // 5.6.134
    }
    if ((v.reste_a_verifier || []).length) {
      var reste = el('section', { 'class': 'r118-reste', 'aria-label': 'Reste à vérifier' }, [el('h5', { text: 'Reste à vérifier (' + v.reste_a_verifier.length + ')' })]);
      var ul = el('ul'); v.reste_a_verifier.forEach(function (t) { ul.appendChild(el('li', { text: t })); }); reste.appendChild(ul); c.appendChild(reste);
    }
    if (v.approfondie) { c.appendChild(this.blocApprofondie()); }
    if (v.rpva) {
      c.appendChild(el('p', { 'class': v.rpva.code ? 'r118-code' : 'r118-avertissement', text: v.rpva.code ? 'Code de confirmation du message RPVA (affiché une fois) : ' + v.rpva.code + '. ' + (v.rpva.message || '') : (v.rpva.message || '') }));
    }
    if (v.validation) {
      c.appendChild(el('p', { 'class': 'r118-valide', text: 'Validé par ' + v.validation.author + ' le ' + String(v.validation.created || '').slice(0, 16).replace('T', ' ') + ' · empreinte ' + court(v.validation.sha256) }));
    }
    if (v.validable) { c.appendChild(this.blocValider()); }
    if ((v.parties || []).length && (v.elements || []).length) { c.appendChild(this.blocCorriger()); }
    c.appendChild(el('p', { 'class': 'r118-note', text: v.note || 'Rien n’a été envoyé, déposé ni signé par AxiorHub.' }));
  };
  Carte.prototype.blocQuestions = function () {
    var self = this, v = this.v;
    var form = el('form', { 'class': 'r118-questions', 'aria-label': 'Questions à trancher' }, [el('h5', { text: 'Questions à trancher (' + v.questions.length + ')' }),
      el('p', { 'class': 'r118-aide', text: 'Toutes les questions de la mission sont réunies ici ; la préparation reprend dès vos réponses enregistrées.' })]);
    var champs = [];
    var ouvertes = el('div', { 'class': 'r118-ouvertes' }), repliees = el('details', { 'class': 'r118-repliees' });
    var nb = 0;
    v.questions.forEach(function (q, i) {
      var id = 'r118-q-' + self.id.slice(0, 8) + '-' + i;
      var bloc = el('fieldset', { 'class': 'r118-question', 'data-niveau': q.niveau }, [el('legend', { text: q.libelle }), el('span', { 'class': 'r118-niveau', text: q.niveau_libelle })]);
      if (q.aide) { bloc.appendChild(el('p', { 'class': 'r118-aide', text: q.aide })); }
      var brouillon = (BROUILLONS[self.id] = BROUILLONS[self.id] || {});
      var cleb = q.decision + '|' + q.id;
      var champ = { q: q, valeur: brouillon[cleb] || q.valeur || '' };
      function noter(v) { champ.valeur = v; brouillon[cleb] = v; }
      if (q.type === 'choix') {
        (q.suggestions || []).forEach(function (s, k) {
          var r = el('input', { type: 'radio', name: id, id: id + '-' + k, value: s.valeur });
          if (champ.valeur === s.valeur) { r.checked = true; }
          r.addEventListener('change', function () { noter(s.valeur); });
          bloc.appendChild(el('label', { 'class': 'r118-choix', 'for': id + '-' + k }, [r, ' ', s.libelle]));
        });
      } else if (q.type !== 'info') {
        var saisie = el('input', { type: 'text', id: id, name: q.id, value: champ.valeur, maxlength: '400', autocomplete: 'off', 'aria-label': q.libelle });
        saisie.addEventListener('input', function () { noter(saisie.value); });
        if ((q.suggestions || []).length) {
          var sugg = el('p', { 'class': 'r118-suggestions' });
          q.suggestions.forEach(function (s) { sugg.appendChild(bouton(s.libelle, 'ax-btn ghost r118-suggestion', function () { saisie.value = s.valeur; noter(s.valeur); })); });
          bloc.appendChild(sugg);
        }
        bloc.appendChild(saisie);
      }
      champs.push(champ);
      if (q.ouverte) { ouvertes.appendChild(bloc); } else { repliees.appendChild(bloc); nb += 1; }
    });
    form.appendChild(ouvertes);
    if (nb) { repliees.insertBefore(el('summary', { text: 'Autres questions (' + nb + ')' }), repliees.firstChild); form.appendChild(repliees); }
    var ok = el('button', { type: 'submit', 'class': 'ax-btn', text: 'Enregistrer mes réponses' });
    form.appendChild(el('p', { 'class': 'r118-actions' }, [ok]));
    form.addEventListener('submit', function (ev) {
      ev.preventDefault();
      var reponses = {}, envoyees = champs.filter(function (x) { return x.valeur; }).map(function (x) { return x.q.decision + '|' + x.q.id; });
      champs.forEach(function (x) { if (x.valeur) { (reponses[x.q.decision] = reponses[x.q.decision] || {})[x.q.id] = x.valeur; } });
      if (!Object.keys(reponses).length) { self.dire('Répondez au moins à une question.'); return; }
      self.envoyer('repondre', { reponses: reponses }, ok).then(function (d) { if (d) {
        // 5.6.130 : seules les réponses envoyées sont oubliées ; celles déjà données aux questions suivantes survivent au rechargement
        envoyees.forEach(function (c) { delete (BROUILLONS[self.id] || {})[c]; });
        self.dire('Réponses enregistrées : la préparation reprend.'); self.charger(); } });
    });
    return form;
  };
  Carte.prototype.blocElements = function () {
    var self = this;
    var box = el('section', { 'class': 'r118-elements', 'aria-label': 'Fichiers produits' }, [el('h5', { text: 'Fichiers produits (' + this.v.elements.length + ')' })]);
    var ul = el('ul', { 'class': 'r118-liste' });
    this.v.elements.forEach(function (e) {
      // 5.6.119 (R04) : titre, état, « Réf. » du livrable (la même que dans Produire, Aujourd'hui et le dossier) et lien d'ouverture visibles ;
      // aperçu, pages, taille et empreinte repliés dans « Détails » (fermé à l'affichage). Le motif d'un élément à vérifier reste visible.
      var titre = el('p', { 'class': 'r118-element-titre' }, [el('strong', { text: e.role_libelle }), ' · ', el('span', { text: e.libelle })]);
      var li = el('li', { 'class': 'r118-element', 'data-role': e.role, 'data-etat': e.etat, 'data-livrable': e.livrable || null }, [titre]);
      var meta = el('p', { 'class': 'r118-element-meta' }, [el('span', { 'class': 'r118-pastille', 'data-etat': e.etat, text: e.etat_libelle })]);
      if (e.livrable && e.reference) {
        meta.appendChild(document.createTextNode(' '));
        meta.appendChild(el('span', { 'class': 'i119-ref', 'data-livrable': e.livrable, title: 'Identifiant du livrable, le même sur chaque écran', text: 'Réf. ' + e.reference }));
      }
      if (e.chemin) {
        meta.appendChild(document.createTextNode(' · '));
        meta.appendChild(el('a', { href: prefix + '/api440/m56118/resultat/fichier?mission=' + encodeURIComponent(self.id) + '&n=' + e.n, text: 'Ouvrir ' + e.nom }));
        if (self.matter && root.axh134Document && self.zone.closest('#ws-ai-dock') && /\.(docx|odt|pdf)$/i.test(e.chemin)) {   // 5.6.134 : à côté de la discussion
          meta.appendChild(document.createTextNode(' · '));
          meta.appendChild(bouton('Afficher à côté', 'r118-lien v134-lien', function () { root.axh134Document({ matter: self.matter, path: e.chemin, cle: e.sha256 || '' }, true); }));
        }
      }
      li.appendChild(meta);
      if (e.motif) { li.appendChild(el('p', { 'class': 'r118-motif', text: e.motif })); }
      var infos = [];
      if (e.pages) { infos.push(e.pages + ' page(s)'); }
      if (e.taille) { infos.push(taille(e.taille)); }
      if (e.apercu || infos.length || e.sha256) {
        var plus = el('details', { 'class': 'r118-element-detail' }, [el('summary', { text: 'Détails' })]);
        if (infos.length || e.sha256) {
          var ligne = el('p', { 'class': 'r118-element-meta' }, [infos.join(' · ')]);
          if (e.sha256) { ligne.appendChild(document.createTextNode((infos.length ? ' · ' : '') + 'empreinte ')); ligne.appendChild(el('code', { text: court(e.sha256) })); }
          plus.appendChild(ligne);
        }
        if (e.apercu) { plus.appendChild(el('p', { 'class': 'r118-apercu', text: e.apercu })); }
        li.appendChild(plus);
      }
      ul.appendChild(li);
    });
    box.appendChild(ul);
    box.appendChild(el('p', { 'class': 'r118-empreinte' }, ['Empreinte de l’ensemble : ', el('code', { text: court(this.v.empreinte) })]));
    return box;
  };
  // 5.6.118 (lot O4) : sous-missions de la recherche approfondie, relues à chaque affichage (état, agent, entrée, sortie fermée, sources)
  var PASTILLES = { prevu: 'prevu', en_cours: 'a_verifier', fait: 'pret', a_verifier: 'indisponible', repondu: 'pret', partiel: 'a_verifier',
    sans_reponse: 'indisponible', ok: 'pret', ko: 'indisponible' };
  var COUVERTURE = { repondu: 'Répondu', partiel: 'Réponse partielle', sans_reponse: 'Sans réponse', a_verifier: 'À vérifier' };
  var CONTROLES = { ok: 'Conforme', a_verifier: 'À vérifier', ko: 'À corriger' };
  function pastille(etat, texte) { return el('span', { 'class': 'r118-pastille', 'data-etat': PASTILLES[etat] || etat, text: texte }); }
  function libelle(nom, valeur) { return el('p', { 'class': 'r118-ligne' }, [el('span', { 'class': 'r118-libelle', text: nom }), ' ', el('span', { text: valeur || '' })]); }
  function sources(liste) {
    if (!(liste || []).length) { return null; }
    var p = el('p', { 'class': 'r118-sources' }, [el('span', { 'class': 'r118-libelle', text: 'Sources' }), ' ']);
    liste.forEach(function (s, i) {
      if (i) { p.appendChild(document.createTextNode(' · ')); }
      p.appendChild(el('span', { 'class': 'r118-source', 'data-genre': s.genre || '', 'data-etat': s.etat || '', text: s.libelle || s.id }));
    });
    return p;
  }
  Carte.prototype.blocSousMissions = function () {
    var sm = this.v.sous_missions, b = sm.budget || {};
    var box = el('section', { 'class': 'r118-sm', 'aria-label': 'Recherche approfondie' }, [
      el('h5', { text: 'Recherche approfondie : ' + sm.fait + ' sur ' + sm.total + ' sous-missions faites' }),
      el('p', { 'class': 'r118-aide', text: sm.file || '' }),
      libelle('Mission', sm.mission_libelle),
      libelle('Appels au modèle', (b.calls_used || 0) + ' / ' + (b.budget_calls || 0))]);
    if (sm.echeance) { box.appendChild(libelle('Échéance', sm.echeance)); }
    if ((sm.echanges || []).length) { box.appendChild(libelle('Échanges réellement effectués', sm.echanges.join(' ; '))); }
    var ol = el('ol', { 'class': 'r118-sm-liste' });
    sm.liste.forEach(function (x) {
      var li = el('li', { 'class': 'r118-sm-item', 'data-code': x.code, 'data-etat': x.etat }, [
        el('p', { 'class': 'r118-element-titre' }, [el('strong', { text: x.libelle }), ' ', pastille(x.etat, x.etat_libelle)]),
        libelle('Agent', x.agent)]);
      if (x.resume) { li.appendChild(el('p', { 'class': 'r118-apercu', text: x.resume })); }
      var d = el('details', { 'class': 'r118-sm-detail' }, [el('summary', { text: 'Entrée, sortie, tâches et sources (' + x.nb_sources + ')' }),
        libelle('Entrée', x.entree), libelle('Sortie (schéma fermé)', x.sortie)]);
      var ul = el('ul', { 'class': 'r118-sm-taches' });
      (x.taches || []).forEach(function (t) { ul.appendChild(el('li', { text: t.code + ' · ' + t.titre + ' — ' + t.etat_libelle + ' (' + t.resultat + ')' })); });
      d.appendChild(ul);
      var s = sources(x.sources); if (s) { d.appendChild(s); }
      li.appendChild(d);
      ol.appendChild(li);
    });
    box.appendChild(ol);
    return box;
  };
  // 5.6.118 (lot O5) : note de synthèse, questions au client (projet), relecture contradictoire, comparaison, paragraphes et sources
  Carte.prototype.blocApprofondie = function () {
    var a = this.v.approfondie, box = el('div', { 'class': 'r118-ap' });
    if (a.local_strict) { box.appendChild(el('p', { 'class': 'r118-avertissement', text: 'Mode local strict : aucune source externe n’a été consultée (droit, registres, internet).' })); }
    if ((a.non_verifie || []).length) {
      var nv = el('section', { 'class': 'r118-ap-bloc r118-ap-nonverifie', 'aria-label': 'Ce qui n’a pas pu être vérifié' }, [el('h5', { text: 'Ce qui n’a pas pu être vérifié (' + a.non_verifie.length + ')' })]);
      var unv = el('ul'); a.non_verifie.forEach(function (t) { unv.appendChild(el('li', { text: t })); }); nv.appendChild(unv); box.appendChild(nv);
    }
    if (a.note) {
      var note = el('section', { 'class': 'r118-ap-bloc r118-ap-note', 'aria-label': 'Note de synthèse pour l’avocat' }, [el('h5', { text: 'Note de synthèse pour l’avocat' })]);
      [['choix', 'Choix faits'], ['risques', 'Risques'], ['arbitrages', 'Points à arbitrer']].forEach(function (g) {
        var liste = a.note[g[0]] || [];
        if (!liste.length) { return; }
        note.appendChild(el('h6', { text: g[1] + ' (' + liste.length + ')' }));
        var ul = el('ul');
        liste.forEach(function (x) { var li = el('li', {}, [el('span', { text: x.texte })]); var s = sources(x.sources); if (s) { li.appendChild(s); } ul.appendChild(li); });
        note.appendChild(ul);
      });
      box.appendChild(note);
    }
    if ((a.questions_client || []).length) {
      var qc = el('section', { 'class': 'r118-ap-bloc r118-ap-questions', 'aria-label': 'Projet de questions au client' }, [el('h5', { text: 'Projet de questions au client (' + a.questions_client.length + ')' }),
        el('p', { 'class': 'r118-aide', text: 'Projet seulement : AxiorHub ne l’envoie jamais ; relisez-le puis adressez-le vous-même.' })]);
      var olq = el('ol');
      a.questions_client.forEach(function (q) { olq.appendChild(el('li', {}, [el('span', { text: q.question }), q.motif ? el('span', { 'class': 'r118-motif', text: ' — ' + q.motif }) : null])); });
      qc.appendChild(olq); box.appendChild(qc);
    }
    if ((a.couverture || []).length || (a.controles || []).length) {
      var rl = el('section', { 'class': 'r118-ap-bloc r118-ap-relecture', 'aria-label': 'Relecture contradictoire' }, [el('h5', { text: 'Relecture contradictoire : moyen adverse → réponse' })]);
      var ulc = el('ul', { 'class': 'r118-liste' });
      (a.couverture || []).forEach(function (c) {
        var li = el('li', { 'class': 'r118-element', 'data-statut': c.statut }, [el('p', { 'class': 'r118-element-titre' }, [
          el('strong', { text: 'Moyen n° ' + c.numero }), ' · ', el('span', { text: c.intitule }), ' ', pastille(c.statut, COUVERTURE[c.statut] || c.statut)])]);
        if (c.passage) { li.appendChild(libelle('Réponse', c.passage)); }
        if (c.observation) { li.appendChild(el('p', { 'class': 'r118-motif', text: c.observation })); }
        ulc.appendChild(li);
      });
      rl.appendChild(ulc);
      if ((a.controles || []).length) {
        rl.appendChild(el('h6', { text: 'Contrôles (' + a.controles.length + ')' }));
        var ulk = el('ul', { 'class': 'r118-liste' });
        a.controles.forEach(function (k) {
          ulk.appendChild(el('li', { 'class': 'r118-element', 'data-controle': k.code, 'data-statut': k.statut }, [
            el('p', { 'class': 'r118-element-titre' }, [el('strong', { text: k.libelle }), ' ', pastille(k.statut, CONTROLES[k.statut] || k.statut)]),
            el('p', { 'class': 'r118-motif', text: k.detail })]));
        });
        rl.appendChild(ulk);
      }
      box.appendChild(rl);
    }
    if ((a.comparaisons || []).length) {
      var cp = el('details', { 'class': 'r118-ap-bloc r118-ap-comparaison' }, [el('summary', { text: 'Comparaison avec la version précédente (' + a.comparaisons.length + ')' })]);
      a.comparaisons.forEach(function (x) {
        cp.appendChild(el('p', { 'class': 'r118-ligne', text: x.resume }));
        [['phrases_ajoutees', 'Ajouté'], ['phrases_retirees', 'Retiré'], ['demandes_ajoutees', 'Demande ajoutée'], ['demandes_retirees', 'Demande retirée']].forEach(function (g) {
          var liste = x[g[0]] || [];
          if (!liste.length) { return; }
          var ul = el('ul', { 'class': 'r118-ap-diff', 'data-sens': g[0] });
          liste.forEach(function (t) { ul.appendChild(el('li', {}, [el('span', { 'class': 'r118-libelle', text: g[1] }), ' ', el('span', { text: t })])); });
          cp.appendChild(ul);
        });
      });
      box.appendChild(cp);
    }
    if ((a.paragraphes || []).length) {
      var pg = el('details', { 'class': 'r118-ap-bloc r118-ap-paragraphes' }, [el('summary', { text: 'Paragraphes et sources (' + a.paragraphes.length + ')' })]);
      if (a.paragraphes_sans_source) { pg.appendChild(el('p', { 'class': 'r118-avertissement', text: 'Paragraphes sans source : ' + a.paragraphes_sans_source })); }
      var olp = el('ol', { 'class': 'r118-liste' });
      a.paragraphes.forEach(function (p) {
        var li = el('li', { 'class': 'r118-element', 'data-sans-source': p.sans_source ? '1' : '0' }, [el('p', { 'class': 'r118-element-titre' }, [el('strong', { text: p.section }), ' · § ' + p.n]),
          el('p', { 'class': 'r118-apercu', text: p.extrait })]);
        var s = sources(p.sources);
        li.appendChild(s || el('p', { 'class': 'r118-motif', text: 'Aucune source reliée : à vérifier.' }));
        olp.appendChild(li);
      });
      pg.appendChild(olp); box.appendChild(pg);
    }
    return box;
  };
  Carte.prototype.blocValider = function () {
    var self = this;
    var motif = el('input', { type: 'text', maxlength: '500', 'class': 'r118-motif-saisie', 'aria-label': 'Motif (facultatif ; exigé si le contrôle a relevé un blocage)',
      placeholder: 'Motif (facultatif ; exigé si le contrôle a relevé un blocage)' });
    var b = el('button', { type: 'button', 'class': 'ax-btn r118-valider', text: 'J’ai tout relu : valider l’ensemble' });
    b.addEventListener('click', function () {
      self.envoyer('valider', { empreinte: self.v.empreinte, motif: motif.value }, b).then(function (d) {
        if (d) { self.dire('Ensemble validé. Rien n’a été envoyé : vous envoyez vous-même.'); }
      });
    });
    return el('div', { 'class': 'r118-validation' }, [motif, el('p', { 'class': 'r118-actions' }, [b])]);
  };
  Carte.prototype.blocCorriger = function () {
    var self = this;
    var id = 'r118-partie-' + this.id.slice(0, 8);
    var choix = el('select', { id: id, 'class': 'r118-partie' }, [el('option', { value: '', text: 'Choisir la partie à corriger' })]);
    this.v.parties.forEach(function (p) { choix.appendChild(el('option', { value: p.code, text: p.libelle })); });
    var consigne = el('input', { type: 'text', maxlength: '4000', 'class': 'r118-consigne', 'aria-label': 'Correction attendue', placeholder: 'Correction attendue' });
    var b = bouton('Corriger seulement cette partie', 'ax-btn ghost r118-corriger', function () {
      if (!choix.value) { self.dire('Choisissez la partie à corriger.'); return; }
      self.envoyer('corriger', { partie: choix.value, instruction: consigne.value }, b).then(function (d) {
        if (d) { self.dire('Correction demandée : seule cette partie est refaite ; le reste est conservé.'); self.tours = 0; self.charger(); }
      });
    });
    var d = el('details', { 'class': 'r118-correction' }, [el('summary', { text: 'Demander une correction ciblée' }),
      el('label', { 'for': id, text: 'Partie' }), choix, consigne, el('p', { 'class': 'r118-actions' }, [b])]);
    return d;
  };

  root.axiorhubResultat56118 = {
    carte: function (m, c) {
      if (!m || !m.resultat118 || !m.resultat118.mission) { return; }
      var zone = el('div', { 'class': 'r118-carte', 'data-mission-resultat': m.resultat118.mission });
      c.appendChild(zone);
      var carte = new Carte(m, zone);
      zone.mission134 = m;      // 5.6.134 : une carte déjà ouverte est gardée par v567.js et relit ses données ; la neuve attend donc un instant avant de lire
      zone.recharger134 = function (x) { carte.id = (x.resultat118 || {}).mission || carte.id; carte.charger(); };
      Promise.resolve().then(function () { if (!zone.cedee134) { carte.charger(); } });
    }
  };
})(window);
