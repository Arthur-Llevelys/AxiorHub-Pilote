/* AxiorHub 5.6.121 (lots OT et AG) — page « Agents et outils de l'IA » (/agents-ia, outils_web56121.page_html).
   Instruction en plusieurs étapes : le plan proposé est affiché (niveau de chaque outil) ; « Exécuter le plan » appelle UNE étape à la fois
   (« Arrêter » est pris entre deux étapes) ; les propositions (préparer, agir) se confirment ou s'écartent d'un clic. Galerie d'agents,
   fiche proposée d'après une phrase, essai sans effet, enregistrement. Tout texte venant du serveur est inséré par textContent. */
(function () {
  'use strict';
  if (window.axh56121outils) return;
  window.axh56121outils = true;
  var meta = function (n) { return (document.querySelector('meta[name="' + n + '"]') || {}).content || ''; };
  var prefix = meta('axiorhub-prefix'), csrf = meta('axiorhub-csrf');
  var NIVEAUX = { lire: 'Lire', preparer: 'Préparer', agir: 'Agir' };

  function el(tag, attrs, children) {
    var node = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      if (k === 'text') node.textContent = attrs[k];
      else if (k === 'class') node.className = attrs[k];
      else if (attrs[k] !== null && attrs[k] !== undefined) node.setAttribute(k, attrs[k]);
    });
    (children || []).forEach(function (c) { if (c) node.appendChild(typeof c === 'string' ? document.createTextNode(c) : c); });
    return node;
  }
  function api(base, name, body) {
    var opts = body === undefined ? { credentials: 'same-origin', cache: 'no-store' } : {
      method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }, body: JSON.stringify(body)
    };
    return fetch(prefix + '/api440/' + base + name, opts).then(function (r) {
      return r.json().catch(function () { return { error: 'reponse_invalide', message: 'Réponse inattendue du serveur.' }; }).then(function (d) {
        if (d && d.error) { var x = new Error(d.message || 'Une erreur est survenue.'); x.code = d.error; throw x; }
        return d;
      });
    });
  }
  function niveau(n) { return el('span', { class: 'ot121-niveau ot121-' + n, text: NIVEAUX[n] || n }); }
  function cle() { return 'ag121-' + Date.now().toString(36) + '-' + Math.random().toString(36).slice(2, 10); }

  function monter(racine) {
    var base = racine.getAttribute('data-prefixe');
    var avocat = racine.getAttribute('data-avocat') === '1';
    var statut = racine.querySelector('[data-ot121-statut]');
    var zonePlan = racine.querySelector('[data-ot121-plan]');
    var listeEtapes = racine.querySelector('[data-ot121-etapes]');
    var st = { plan: null, arret: false, enCours: false, agent: null };

    function dire(node, texte) { if (node) node.textContent = texte || ''; }

    /* ------------------------------------------------------------------ plan */
    function resumeArgs(a) {
      return Object.keys(a || {}).map(function (k) {
        var v = a[k]; v = (typeof v === 'object') ? JSON.stringify(v) : String(v);
        return k + ' : ' + (v.length > 80 ? v.slice(0, 80) + '…' : v);
      }).join(' · ');
    }
    function rendrePlan(p) {
      st.plan = p;
      zonePlan.hidden = false;
      dire(racine.querySelector('[data-ot121-explication]'), p.explication || '');
      dire(racine.querySelector('[data-ot121-plafond]'), 'Appels d’outils : ' + p.appels + ' sur ' + p.plafond + ' au plus. ' + (p.etat_libelle || ''));
      listeEtapes.textContent = '';
      (p.etapes || []).forEach(function (x) {
        var li = el('li', { class: 'ot121-etape', 'data-ot121-etape': String(x.rang), 'data-etat': x.etat, 'data-niveau': x.niveau }, [
          niveau(x.niveau), ' ', el('strong', { text: x.titre }), ' ', el('span', { class: 'ot121-etat', 'data-ot121-etat': '', text: x.etat_libelle })]);
        if (x.pourquoi) li.appendChild(el('p', { class: 'ax-muted', text: x.pourquoi }));
        var args = resumeArgs(x.arguments);
        if (args) li.appendChild(el('p', { class: 'ot121-args', text: args }));
        if (x.message) li.appendChild(el('p', { class: 'ot121-msg', 'data-ot121-msg': '', text: x.message }));
        if (x.ouvrir) li.appendChild(el('a', { href: x.ouvrir, text: 'Ouvrir' }));
        listeEtapes.appendChild(li);
      });
      var fini = p.etat === 'termine' || p.etat === 'arrete';
      racine.querySelector('[data-ot121="executer"]').disabled = fini || st.enCours;
      racine.querySelector('[data-ot121="arreter"]').disabled = fini;
      zonePlan.setAttribute('data-etat', p.etat);
    }
    racine.querySelector('[data-ot121="planifier"]').addEventListener('click', function () {
      var form = racine.querySelector('[data-ot121-form]');
      var instruction = String(form.elements.instruction.value || '').trim();
      dire(statut, 'Le modèle propose un plan…');
      api(base, 'planifier', { instruction: instruction, dossier: form.elements.dossier.value }).then(function (p) {
        st.arret = false;
        rendrePlan(p);
        dire(statut, (p.etapes || []).length ? 'Plan proposé : relisez-le, puis « Exécuter le plan ».' : 'Aucun outil utile : rien à exécuter.');
      }).catch(function (x) { dire(statut, x.message); });
    });
    function suivante() {
      if (!st.plan) return;
      if (st.arret) { st.enCours = false; return; }
      api(base, 'etape', { plan: st.plan.id }).then(function (r) {
        rendrePlan(r.plan);
        if (!r.etape || r.plan.etat === 'termine' || r.plan.etat === 'arrete') {
          st.enCours = false;
          rendrePlan(r.plan);
          dire(statut, 'Plan terminé : les propositions à valider sont ci-dessous.');
          rafraichirPropositions();
          return;
        }
        suivante();
      }).catch(function (x) { st.enCours = false; dire(statut, x.message); rafraichirPropositions(); });
    }
    racine.querySelector('[data-ot121="executer"]').addEventListener('click', function () {
      if (!st.plan || st.enCours) return;
      st.enCours = true; st.arret = false;
      this.disabled = true;
      dire(statut, 'Exécution étape par étape…');
      suivante();
    });
    racine.querySelector('[data-ot121="arreter"]').addEventListener('click', function () {
      if (!st.plan) return;
      st.arret = true;
      api(base, 'arreter', { plan: st.plan.id }).then(function (r) {
        st.enCours = false;
        rendrePlan(r.plan);
        dire(statut, r.message);
      }).catch(function (x) { dire(statut, x.message); });
    });

    /* ------------------------------------------------------------------ propositions */
    var listeProps = racine.querySelector('[data-ot121-props]');
    function rendreProps(props) {
      listeProps.textContent = '';
      if (!props.length) { listeProps.appendChild(el('li', { class: 'ax-muted', 'data-ot121-vide': '', text: 'Aucune proposition en attente.' })); return; }
      props.forEach(function (p) {
        var li = el('li', { class: 'ot121-prop', id: 'ot121-prop-' + p.id, 'data-ot121-prop': p.id, 'data-etat': p.etat }, [
          niveau(p.niveau), ' ', el('strong', { text: p.titre }), ' ', el('span', { class: 'ax-muted', text: p.etat_libelle + (p.dossier ? ' · dossier ' + p.dossier : '') })]);
        if (p.resume) {
          var d = el('details', { class: 'ot121-resume' }, [el('summary', { text: 'Lire' }), el('pre', { text: p.resume })]);
          li.appendChild(d);
        }
        var g = el('div', { class: 'ot121-gestes' });
        if ((p.etat === 'a_confirmer' || p.etat === 'a_valider') && p.confirmable && avocat) g.appendChild(el('button', { class: 'ax-btn ax-btn-primary', type: 'button', 'data-ot121-confirmer': p.id, text: 'Confirmer' }));
        if (p.etat === 'a_relire') g.appendChild(el('button', { class: 'ax-btn', type: 'button', 'data-ot121-relu': p.id, text: 'Marquer comme relu' }));
        g.appendChild(el('button', { class: 'ax-btn ghost', type: 'button', 'data-ot121-ecarter': p.id, text: 'Écarter' }));
        li.appendChild(g);
        listeProps.appendChild(li);
      });
    }
    function rafraichirPropositions() {
      return api(base, 'propositions').then(function (d) { rendreProps(d.propositions || []); }).catch(function () {});
    }
    listeProps.addEventListener('click', function (ev) {
      var b = ev.target.closest('button');
      if (!b) return;
      var id = b.getAttribute('data-ot121-confirmer') || b.getAttribute('data-ot121-ecarter') || b.getAttribute('data-ot121-relu');
      if (!id) return;
      var action = b.hasAttribute('data-ot121-confirmer') ? 'confirmer' : (b.hasAttribute('data-ot121-relu') ? 'relu' : 'ecarter');
      b.disabled = true;
      api(base, action, { proposition: id, clic: true }).then(function (r) {
        var li = b.closest('li');
        var msg = el('p', { class: 'ot121-msg', 'data-ot121-resultat': action, text: r.message || 'Fait.' });
        if (r.lien) msg.appendChild(el('a', { href: r.lien, text: ' Ouvrir' }));
        li.setAttribute('data-etat', r.etat || action);
        li.querySelector('.ot121-gestes').replaceWith(msg);
        dire(statut, r.message || 'Fait.');
      }).catch(function (x) { b.disabled = false; dire(statut, x.message); });
    });

    /* ------------------------------------------------------------------ agents (lot AG) */
    var fiche = racine.querySelector('[data-ag121-fiche]');
    var statutAg = racine.querySelector('[data-ag121-statut]');
    function remplir(f) {
      if (!fiche) return;
      fiche.hidden = false;
      fiche.elements.nom.value = f.nom || '';
      var q = f.quand || {};
      fiche.elements.freq.value = q.freq || 'jours';
      fiche.elements.heure.value = q.time || '08:00';
      Array.prototype.forEach.call(fiche.querySelectorAll('input[name="jour"]'), function (c) { c.checked = String(q.days || '').indexOf(c.value) >= 0; });
      Array.prototype.forEach.call(fiche.elements.dossiers.options, function (o) { o.selected = (f.dossiers || []).indexOf(o.value) >= 0; });
      fiche.elements.sources.value = f.sources || '';
      fiche.elements.resultat.value = f.resultat || '';
      fiche.elements.consigne.value = f.consigne || '';
      Array.prototype.forEach.call(fiche.querySelectorAll('input[name="outil"]'), function (c) { c.checked = (f.outils || []).indexOf(c.value) >= 0; });
      dire(fiche.querySelector('[data-ag121-validation]'), f.validation || '');
      var ec = fiche.querySelector('[data-ag121-ecartes]');
      ec.textContent = '';
      (f.ecartes || []).forEach(function (x) { ec.appendChild(el('li', { text: x.nom + ' : ' + x.motif })); });
      fiche.setAttribute('data-ag121-pret', '1');
      fiche.scrollIntoView({ block: 'start' });
    }
    function lireFiche() {
      var coches = function (n) { return Array.prototype.filter.call(fiche.querySelectorAll('input[name="' + n + '"]'), function (c) { return c.checked; }).map(function (c) { return c.value; }); };
      var quand = { freq: fiche.elements.freq.value, time: fiche.elements.heure.value || '08:00', days: coches('jour').join('') };
      if (quand.freq === 'mensuel') quand.monthday = 1;
      if (quand.freq === 'ponctuel') quand.date = new Date().toISOString().slice(0, 10);
      return {
        nom: String(fiche.elements.nom.value || '').trim(), quand: quand,
        dossiers: Array.prototype.filter.call(fiche.elements.dossiers.options, function (o) { return o.selected; }).map(function (o) { return o.value; }),
        sources: fiche.elements.sources.value, resultat: fiche.elements.resultat.value, consigne: fiche.elements.consigne.value, outils: coches('outil')
      };
    }
    Array.prototype.forEach.call(racine.querySelectorAll('[data-ag121-utiliser]'), function (b) {
      b.addEventListener('click', function () {
        api(base, 'galerie/utiliser', { id: b.getAttribute('data-ag121-utiliser') }).then(function (f) {
          st.agent = null; remplir(f); dire(statutAg, 'Fiche remplie depuis la galerie : réglez-la, essayez-la, puis enregistrez.');
        }).catch(function (x) { dire(statutAg || statut, x.message); });
      });
    });
    var boutonFiche = racine.querySelector('[data-ag121="fiche"]');
    if (boutonFiche) boutonFiche.addEventListener('click', function () {
      var phrase = String(racine.querySelector('[data-ag121-phrase]').value || '').trim();
      dire(statutAg, 'Fiche en préparation…');
      api(base, 'fiche', { phrase: phrase }).then(function (f) {
        st.agent = null; remplir(f); dire(statutAg, 'Fiche proposée : corrigez-la si besoin, essayez-la, puis enregistrez.');
      }).catch(function (x) { if (fiche) fiche.hidden = false; dire(statutAg, x.message); });
    });
    var boutonEssai = racine.querySelector('[data-ag121="essayer"]');
    if (boutonEssai) boutonEssai.addEventListener('click', function () {
      var zone = fiche.querySelector('[data-ag121-essai]'), liste = fiche.querySelector('[data-ag121-essai-etapes]');
      dire(statutAg, 'Essai en cours (sans effet)…');
      boutonEssai.disabled = true;
      api(base, 'essayer', { fiche: lireFiche(), dossier: fiche.elements.essai_dossier.value }).then(function (r) {
        zone.hidden = false; liste.textContent = '';
        (r.etapes || []).forEach(function (x) {
          liste.appendChild(el('li', { 'data-ag121-essai-etape': x.outil, 'data-etat': x.etat }, [niveau(x.niveau), ' ', el('strong', { text: x.titre }), ' — ',
            el('span', { text: x.etat_libelle + (x.message ? ' : ' + x.message : '') })]));
        });
        zone.setAttribute('data-ag121-essai-fait', '1');
        dire(statutAg, 'Essai terminé en ' + r.duree_s + ' s : rien n’a été créé, déposé ni envoyé.');
      }).catch(function (x) { dire(statutAg, x.message); }).then(function () { boutonEssai.disabled = false; });
    });
    function enregistrer(activer) {
      var f = lireFiche();
      var corps = st.agent ? { id: st.agent.id, version: st.agent.version, fiche: f } : { fiche: f, activer: activer, cle: cle() };
      api(base, st.agent ? 'modifier' : 'enregistrer', corps).then(function (r) {
        dire(statutAg, r.message);
        fiche.setAttribute('data-ag121-enregistre', r.id);
        setTimeout(function () { window.location.href = prefix + '/agents-ia#ag121-mes-titre'; window.location.reload(); }, 300);
      }).catch(function (x) { dire(statutAg, x.message); });
    }
    var bE = racine.querySelector('[data-ag121="enregistrer"]'), bP = racine.querySelector('[data-ag121="enregistrer-pause"]');
    if (bE) bE.addEventListener('click', function () { enregistrer(true); });
    if (bP) bP.addEventListener('click', function () { enregistrer(false); });
    var zoneCreer = racine.querySelector('[data-ag121-agent-fiche]');
    if (zoneCreer && zoneCreer.getAttribute('data-ag121-agent-fiche')) {
      try { var f0 = JSON.parse(zoneCreer.getAttribute('data-ag121-agent-fiche')); st.agent = { id: f0.id, version: f0.version }; remplir(f0); } catch (x) { /* fiche illisible : formulaire vide */ }
    }
    racine.setAttribute('data-ot121-monte', '1');
  }

  function demarrer() { Array.prototype.forEach.call(document.querySelectorAll('[data-ot121]'), function (r) { if (r.tagName === 'SECTION') monter(r); }); }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', demarrer); else demarrer();
})();
