/* AxiorHub 5.6.122 (lot HV, HV1) — « Relire comme le confrère adverse » : objections courtes, classées par effet, sous quatre contrôles ;
   pour chacune : voir la preuve, voir le raisonnement adverse, proposer une correction ; puis « Appliquer dans Word » (vue scindée,
   modifications suivies). Tout texte est inséré par textContent. */
(function () {
  'use strict';
  var racine = document.querySelector('[data-ra122]');
  if (!racine) return;
  var meta = function (n) { return (document.querySelector('meta[name="' + n + '"]') || {}).content || ''; };
  var prefix = meta('axiorhub-prefix'), csrf = meta('axiorhub-csrf'), R = '/api440/m56122/adverse/';
  var $ = function (sel) { return racine.querySelector(sel); };
  var etat = $('[data-ra122-etat]'), resume = $('[data-ra122-resume]'), filtres = $('[data-ra122-filtres]'), liste = $('[data-ra122-liste]');
  var pied = $('[data-ra122-pied]'), compte = $('[data-ra122-compte]'), boutonIa = $('[data-ra122-ia]'), formulaire = $('[data-ra122-relire]');
  var rid = '', filtre = '', attente = null, derniere = null, passages = null;
  var zoneDecisions = $('[data-ra122-decisions]');   // 5.6.122 (HV8) : au plus trois décisions, triées par conséquence

  function el(tag, cls, texte) { var n = document.createElement(tag); if (cls) n.className = cls; if (texte !== undefined) n.textContent = texte; return n; }
  function dire(t) { etat.textContent = t || ''; }
  function api(route, corps) {
    var o = corps === undefined ? { credentials: 'same-origin', cache: 'no-store' } : { method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }, body: JSON.stringify(corps) };
    return fetch(prefix + R + route, o).then(function (r) {
      return r.json().then(function (v) { if (!r.ok) throw new Error(v.message || v.error || 'Action impossible.'); return v; });
    });
  }
  function libelle(liste_, cle) { for (var i = 0; i < liste_.length; i++) { if (liste_[i].cle === cle) return liste_[i].libelle; } return cle; }

  function preuves(o) {
    var d = el('details', 'ra122-preuve'); d.append(el('summary', '', 'Voir la preuve'));
    if (o.ancre) {
      var p = el('p', 'ax-muted', 'Passage de l’acte, paragraphe ' + (parseInt(String(o.ancre.bloc).replace('b', ''), 10) + 1)); d.append(p);
    }
    (o.preuves || []).forEach(function (s) {
      var bloc = el('div', 'ra122-source');
      bloc.append(el('strong', '', s.libelle || s.genre || 'Source'));
      if (s.chemin && s.chemin.charAt(0) === '/') {
        var a = el('a', 'ax-btn ghost', 'Ouvrir');
        a.href = prefix + '/documents/edit?' + new URLSearchParams({ path: s.chemin, mode: 'view', matter: racine.dataset.dossier || '' }).toString();
        bloc.append(' ', a);
      }
      if (s.hv_version) bloc.append(el('p', 'ax-muted', 'Version ' + s.hv_version + ' · extrait du registre local. Vérifier la portée et l’original.'));
      if (s.extrait) bloc.append(el('blockquote', 'notranslate', s.extrait));
      d.append(bloc);
    });
    if (!o.ancre && !(o.preuves || []).length) d.append(el('p', 'ax-muted', 'Aucune pièce rattachée : le constat porte sur l’acte entier.'));
    return d;
  }

  function correction(o, v) {
    var d = el('details', 'ra122-correction'); d.append(el('summary', '', 'Proposer une correction'));
    if (o.decision) d.open = true;
    var f = el('form', 'ra122-decision');
    var choix = el('fieldset'); choix.append(el('legend', '', 'Correction'));
    var actuel = (o.decision && o.decision.decision) || (o.ancre ? 'modifier' : 'conserver');
    Object.keys(v.decisions).forEach(function (cle) {
      if (cle === 'modifier' && !o.ancre) return;
      var lab = el('label'); var r = el('input'); r.type = 'radio'; r.name = 'decision'; r.value = cle; r.checked = cle === actuel;
      lab.append(r, ' ', v.decisions[cle]); choix.append(lab);
    });
    var texte = el('label', 'ra122-champ', 'Texte qui remplacera l’extrait');
    var zone = el('textarea'); zone.name = 'texte'; zone.rows = 4; zone.maxLength = 2000;
    zone.value = (o.decision && o.decision.decision === 'modifier' && o.decision.texte) || o.proposition || (o.ancre ? o.ancre.extrait : '');
    texte.append(zone);
    var just = el('label', 'ra122-champ', 'Justificatif à demander au client');
    var entree = el('input'); entree.name = 'justificatif'; entree.maxLength = 2000;
    entree.value = (o.decision && o.decision.decision === 'justificatif' && o.decision.texte) || ''; just.append(entree);
    var motif = el('label', 'ra122-champ', 'Motif interne (jamais écrit dans le document)');
    var zm = el('textarea'); zm.name = 'motif'; zm.rows = 2; zm.maxLength = 2000; zm.value = (o.decision && o.decision.motif_interne) || ''; motif.append(zm);
    function montrer() {
      var c = (f.querySelector('input[name="decision"]:checked') || {}).value;
      texte.hidden = c !== 'modifier'; just.hidden = c !== 'justificatif'; motif.hidden = c !== 'conserver';
    }
    choix.addEventListener('change', montrer);
    var boutons = el('div', 'ra122-boutons');
    var retenir = el('button', 'ax-btn', 'Retenir'); retenir.type = 'submit'; boutons.append(retenir);
    if (o.decision && o.decision.etat === 'retenue') {
      var retirer = el('button', 'ax-btn ghost', 'Retirer la décision'); retirer.type = 'button';
      retirer.addEventListener('click', function () { decider(o, { decision: 'annuler' }); });
      boutons.append(retirer);
    }
    f.append(choix, texte, just, motif, boutons);
    f.addEventListener('submit', function (ev) {
      ev.preventDefault();
      var c = (f.querySelector('input[name="decision"]:checked') || {}).value || '';
      decider(o, { decision: c, texte: c === 'modifier' ? zone.value : entree.value, motif: zm.value });
    });
    montrer();
    d.append(f);
    return d;
  }

  function decider(o, corps) {
    corps.id = rid; corps.objection = o.id;
    api('decider', corps).then(function (r) { dire(r.message); return charger(); }).catch(function (e) { dire(e.message); });
  }

  /* ------------------------------------------------------------------ 5.6.122 (HV9) : vérification du raisonnement */
  function raisonnement(o, v) {
    var h = o.hv9, L = v.hv9_libelles || { presences: {}, portees: {}, contraires: {} };
    var dl = el('dl', 'ra122-hv9');
    function ligne(titre, cls, valeur, detail) {
      var dd = el('dd', cls); dd.append(el('span', 'ra122-hv9-etat', valeur));
      if (detail) dd.append(' ', el('span', 'ax-muted', detail));
      dl.append(el('dt', '', titre), dd);
    }
    var ok = { retrouvee: 'ok', rapprochee: 'attention', motifs: 'ok', examinees: 'ok' };
    ligne('Présence', 'ra122-hv9-' + (ok[h.presence] || 'alerte'), L.presences[h.presence] || h.presence, h.document ? h.document.split('/').pop() : '');
    ligne('Portée', 'ra122-hv9-' + (ok[h.portee] || (h.portee === 'these_ecartee' ? 'alerte' : 'attention')), L.portees[h.portee] || h.portee, h.explication);
    var ex = h.examen;
    ligne('Sources contraires', 'ra122-hv9-' + (ok[h.contraires] || 'attention'), L.contraires[h.contraires] || h.contraires,
      ex ? (ex.acteur + (ex.note ? ' · ' + ex.note : '')) : '');
    var zone = el('div', 'ra122-boutons');
    function envoyer(corps, bouton) {
      bouton.disabled = true;
      fetch(prefix + '/api440/m56122/raisonnement/examiner', { method: 'POST', credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }, body: JSON.stringify(corps) }).then(function (r) {
        return r.json().then(function (x) { if (!r.ok) throw new Error(x.message || x.error); return x; });
      }).then(function (x) { dire(x.message); return charger(); }).catch(function (e) { dire(e.message); bouton.disabled = false; });
    }
    if (ex) {
      var retirer = el('button', 'ax-btn ghost', 'Retirer la déclaration'); retirer.type = 'button';
      retirer.addEventListener('click', function () { envoyer({ id: rid, cle: h.cle, annuler: true }, retirer); });
      zone.append(retirer);
    } else {
      var d = el('details', 'ra122-hv9-examen'); d.append(el('summary', '', 'J’ai examiné les sources contraires'));
      var f = el('form', 'ra122-decision'), l = el('label', 'ra122-champ', 'Note (facultative) : sources consultées, décision contraire écartée…');
      var t = el('textarea'); t.name = 'note'; t.rows = 2; t.maxLength = 500; l.append(t);
      var ok_ = el('button', 'ax-btn', 'Déclarer examinées'); ok_.type = 'submit';
      f.append(l, ok_);
      f.addEventListener('submit', function (ev) { ev.preventDefault(); envoyer({ id: rid, cle: h.cle, note: t.value }, ok_); });
      d.append(f); zone.append(d);
    }
    var bloc = el('div', 'ra122-hv9-bloc'); bloc.append(dl, zone);
    return bloc;
  }

  function objection(o, v) {
    var li = el('li', 'ra122-obj ra122-' + o.gravite); li.dataset.controle = o.controle; li.dataset.gravite = o.gravite; li.dataset.id = o.id;
    var tete = el('p', 'ra122-tete');
    tete.append(el('span', 'ra122-gravite', libelle(v.gravites, o.gravite)), el('span', 'ra122-controle', libelle(v.controles, o.controle)));
    if (o.nature && v.natures[o.nature]) tete.append(el('span', 'ra122-nature', v.natures[o.nature]));
    if (o.source === 'ia') tete.append(el('span', 'ra122-ia', 'Proposée par l’IA'));
    var obj = el('p', 'ra122-objection'); obj.append(el('span', '', o.objection));
    if (o.detail) obj.append(' ', el('span', 'ra122-detail', o.detail));
    li.append(tete, obj);
    if (o.ancre) li.append(el('blockquote', 'ra122-extrait notranslate', o.ancre.extrait));
    if (o.a_relire) li.append(el('p', 'ra122-alerte', o.a_relire));
    var raison = el('details', 'ra122-raison'); raison.append(el('summary', '', 'Voir le raisonnement adverse'), el('p', '', o.raisonnement || '—'));
    if (o.complement) raison.append(el('p', 'ra122-complement', o.complement));
    if (o.plan) {
      raison.append(el('p', 'ax-muted', 'Plan du dossier · ' + (o.plan.tache || 'à préciser') + ' · ' + (o.plan.date_utile || 'date à vérifier')));
      (o.plan.points || []).filter(t => typeof t === 'string').forEach(t => raison.append(el('p','ax-muted',t)));
    }
    if (o.hv9) li.append(raisonnement(o, v));   // 5.6.122 (HV9) : présence, portée, sources contraires — trois contrôles distincts
    li.append(preuves(o), raison);
    if (!o.obsolete) li.append(correction(o, v));
    if (o.decision) {
      var etiquette = { retenue: 'Retenue', transmise: 'Transmise à la vue scindée' }[o.decision.etat] || o.decision.etat;
      var st = el('p', 'ra122-statut'); st.append(el('span', '', 'Décision :'), ' ', el('strong', '', v.decisions[o.decision.decision]), ' · ', el('span', '', etiquette));
      li.append(st);
    }
    li.hidden = (!!filtre && o.controle !== filtre) || (!!passages && passages.indexOf(o.id) < 0);
    return li;
  }

  function afficherFiltres(v) {
    filtres.replaceChildren();
    var tous = el('button', 'ax-btn ghost', 'Tous (' + v.objections.length + ')'); tous.type = 'button'; tous.setAttribute('aria-pressed', String(!filtre));
    tous.addEventListener('click', function () { filtre = ''; passages = null; afficher(derniere); });
    filtres.append(tous);
    if (passages) { tous.setAttribute('aria-pressed', 'false'); var dec = el('button', 'ax-btn ghost', 'Passages de la décision (' + passages.length + ')'); dec.type = 'button'; dec.setAttribute('aria-pressed', 'true'); filtres.append(dec); }
    v.controles.forEach(function (c) {
      var n = v.objections.filter(function (o) { return o.controle === c.cle; }).length;
      var b = el('button', 'ax-btn ghost', c.libelle + ' (' + n + ')'); b.type = 'button'; b.setAttribute('aria-pressed', String(filtre === c.cle));
      b.addEventListener('click', function () { filtre = c.cle; passages = null; afficher(derniere); });
      filtres.append(b);
    });
    filtres.hidden = !v.objections.length;
  }

  /* ------------------------------------------------------------------ 5.6.122 (HV8) : recommandation stratégique */
  var GRAVITE = { critique: 'Critique', important: 'Important', suggestion: 'Suggestion' };
  function apiStrategie(route, corps) {
    return fetch(prefix + '/api440/m56122/strategie/' + route, { method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }, body: JSON.stringify(corps) }).then(function (r) {
      return r.json().then(function (v) { if (!r.ok) throw new Error(v.message || v.error || 'Action impossible.'); return v; });
    });
  }
  function montrerPassages(d) {
    passages = d.objections.slice(); filtre = ''; afficher(derniere);
    var premier = liste.querySelector('li[data-id="' + d.objections[0] + '"]');
    if (premier) { premier.scrollIntoView({ block: 'start' }); premier.setAttribute('tabindex', '-1'); premier.focus(); }
  }
  function editeurDemande(d, zone) {
    zone.replaceChildren(el('p', 'ax-muted', 'Préparation du brouillon…'));
    apiStrategie('demande', { id: rid, question: d.cle }).then(function (p) {
      var f = el('form', 'ra122-demande');
      function champ(libelle, nom, valeur, multi) {
        var l = el('label', 'ra122-champ', libelle), c = el(multi ? 'textarea' : 'input'); c.name = nom; c.value = valeur;
        if (multi) c.rows = 9; l.append(c); f.append(l); return c;
      }
      var a = champ('À', 'a', p.a, false), objet = champ('Objet', 'objet', p.objet, false), corps = champ('Message', 'corps', p.corps, true);
      if (!p.a) f.append(el('p', 'ax-muted', 'Aucun courriel de client dans la fiche du dossier : indiquez le destinataire.'));
      var b = el('button', 'ax-btn', 'Déposer dans mes brouillons'); b.type = 'submit';
      var annuler = el('button', 'ax-btn ghost', 'Annuler'); annuler.type = 'button';
      annuler.addEventListener('click', function () { zone.replaceChildren(); });
      var boutons = el('div', 'ra122-boutons'); boutons.append(b, annuler); f.append(boutons, el('p', 'ax-muted', 'Rien n’est envoyé : le brouillon est déposé dans la messagerie, à relire et envoyer par vous.'));
      f.addEventListener('submit', function (ev) {
        ev.preventDefault(); b.disabled = true;
        apiStrategie('brouillon', { id: rid, question: d.cle, a: a.value, objet: objet.value, corps: corps.value }).then(function (r) {
          dire(r.message); return charger();
        }).catch(function (e) { dire(e.message); b.disabled = false; });
      });
      zone.replaceChildren(f); a.focus();
    }).catch(function (e) { zone.replaceChildren(el('p', 'ra122-alerte', e.message)); });
  }
  function afficherDecisions(v) {
    var s = v.strategie || { decisions: [] };
    zoneDecisions.replaceChildren();
    zoneDecisions.hidden = !s.decisions.length && !s.cadre;
    if (zoneDecisions.hidden) return;
    var titre = el('h2', '', 'Décisions à prendre'); titre.id = 'ra122-decisions-titre'; zoneDecisions.append(titre);
    var c = s.cadre;
    if (c && c.renseigne) {
      var cadre = el('p', 'ra122-cadre');
      if (c.objectif) cadre.append(el('strong', '', 'Objectif du client : '), el('span', 'notranslate', c.objectif));
      if (c.instruction) { if (c.objectif) cadre.append(' · '); cadre.append(el('strong', '', 'Instruction qui fait foi : '), el('span', 'notranslate', c.instruction)); }
      if (c.limite_renseignee) { if (c.objectif || c.instruction) cadre.append(' · '); cadre.append(el('span', '', 'Limite fixée par le client : renseignée dans la fiche')); }
      zoneDecisions.append(cadre);
    } else if (c) {
      zoneDecisions.append(el('p', 'ax-muted', 'Objectif du client et instruction qui fait foi non renseignés : complétez la carte « Objectif et mandat » de la fiche du dossier.'));
    }
    if (!s.decisions.length) { zoneDecisions.append(el('p', 'ax-muted', 'Aucune décision en attente : chaque objection a reçu votre décision.')); return; }
    var ol = el('ol', 'ra122-decisions-liste');
    s.decisions.forEach(function (d) {
      var li = el('li', 'ra122-dec ra122-' + d.consequence);
      var tete = el('p', 'ra122-tete'); tete.append(el('span', 'ra122-gravite', GRAVITE[d.consequence] || d.consequence), el('span', '', d.nombre + ' passage(s)'));
      var rec = el('p', 'ra122-recommandation', d.recommandation);
      var obj = el('p', ''); obj.append(el('strong', '', 'Objection la plus sérieuse : '), el('span', '', d.objection.texte)); if (d.objection.detail) obj.append(' ', el('span', 'ra122-detail', d.objection.detail));
      li.append(tete, rec, obj);
      if (d.objection.extrait) li.append(el('blockquote', 'ra122-extrait notranslate', d.objection.extrait));
      var inf = el('p', ''); inf.append(el('strong', '', 'Ce qui pourrait faire changer cette proposition : '), el('span', '', d.infirmation));
      li.append(inf);
      if (d.pieces && d.pieces.length) {
        var pp = el('p', 'ax-muted'); pp.append(el('span', '', 'Pièces du dossier rapprochées : '));
        d.pieces.forEach(function (x, i) { if (i) pp.append(', '); pp.append(el('span', 'notranslate', x.libelle)); }); li.append(pp);
      }
      li.append(el('p', '', d.proposition));
      var boutons = el('div', 'ra122-boutons'), zone = el('div', 'ra122-demande-zone');
      var voir = el('button', 'ax-btn ghost', 'Voir les passages'); voir.type = 'button';
      voir.addEventListener('click', function () { montrerPassages(d); });
      var agir = el('button', 'ax-btn', d.action.libelle); agir.type = 'button';
      agir.addEventListener('click', function () {
        if (d.action.type === 'justificatif') { editeurDemande(d, zone); return; }
        if (d.action.type === 'verifier') { var lien = racine.querySelector('a[href*="/verification?"]'); if (lien) { window.location.href = lien.href; return; } }
        montrerPassages(d);
      });
      boutons.append(agir, voir); li.append(boutons, zone); ol.append(li);
    });
    zoneDecisions.append(ol);
    if (s.autres) zoneDecisions.append(el('p', 'ax-muted', s.autres + ' autre(s) question(s) moins lourde(s) de conséquence : voir la liste des objections.'));
  }

  function afficher(v) {
    derniere = v; rid = v.id;
    var date = formulaire.querySelector('input[name="date_utile"]'); if (date && !date.value && v.date_utile) date.value = v.date_utile;
    resume.replaceChildren();
    var p = el('p', 'ra122-compte');
    v.gravites.forEach(function (g, i) { if (i) p.append(' · '); p.append(el('strong', 'ra122-n-' + g.cle, String(v.compte[g.cle] || 0)), ' ', el('span', '', g.libelle)); });
    resume.append(p);
    if (v.avertissement) resume.append(el('p','ra122-alerte',v.avertissement));
    if (!v.objections.length) resume.append(el('p', '', 'Aucune objection relevée par les contrôles. La relecture approfondie par l’IA peut en chercher d’autres.'));
    if (v.ia && v.ia.resume) resume.append(el('p', 'ax-muted', v.ia.resume));
    afficherFiltres(v);
    afficherDecisions(v);
    var ouverts = {};   // volets ouverts gardés d'un affichage à l'autre (la décision recharge la liste)
    liste.querySelectorAll('li[data-id] details[open]').forEach(function (d) { ouverts[d.closest('li').dataset.id + ' ' + d.className] = true; });
    liste.replaceChildren();
    v.objections.forEach(function (o) {
      var li = objection(o, v);
      li.querySelectorAll('details').forEach(function (d) { if (ouverts[o.id + ' ' + d.className]) d.open = true; });
      liste.append(li);
    });
    pied.hidden = !v.a_appliquer; compte.textContent = v.a_appliquer ? v.a_appliquer + ' correction(s) retenue(s), écrite(s) en suivi des modifications après votre clic « Appliquer ».' : '';
    // 5.6.133 (DOC-03) : ce qui n'est pas tranché reste visible
    var r133 = v.reste || {}, dits = [];
    if (r133.sans_reponse) dits.push(r133.sans_reponse + (r133.sans_reponse > 1 ? ' objections sans réponse' : ' objection sans réponse'));
    if (r133.reportees) dits.push(r133.reportees + (r133.reportees > 1 ? ' objections reportées' : ' objection reportée'));
    var zoneReste = $('[data-ra133-reste]'); zoneReste.replaceChildren();
    if (!dits.length && v.objections.length) dits.push('Chaque objection a reçu votre décision.');
    dits.forEach(function (t, i) { if (i) zoneReste.append(' · '); zoneReste.append(el('span', '', t)); });
    boutonIa.hidden = false; boutonIa.disabled = v.ia && v.ia.etat === 'en_cours';
    boutonIa.textContent = v.ia && v.ia.etat === 'en_cours' ? 'Relecture par l’IA en cours…' : 'Relecture approfondie par l’IA';
    var lim = $('[data-ra122-limites]'); lim.replaceChildren(); (v.limites || []).forEach(function (t) { lim.append(el('li', '', t)); });
    clearTimeout(attente);
    if (v.ia && v.ia.etat === 'en_cours') attente = setTimeout(charger, 3000);
  }

  function charger() { return api('vue?' + new URLSearchParams({ id: rid }).toString()).then(afficher).catch(function (e) { dire(e.message); }); }

  function relire() {
    var date = formulaire.querySelector('input[name="date_utile"]');
    dire('Relecture du document…');
    return api('relire', { path: racine.dataset.chemin, date_utile: date ? date.value : '' }).then(function (v) {
      afficher(v); dire(v.objections.length ? 'Relecture terminée : décidez pour chaque objection.' : 'Relecture terminée.');
    }).catch(function (e) { dire(e.message); });
  }

  formulaire.addEventListener('submit', function (ev) { ev.preventDefault(); relire(); });
  boutonIa.addEventListener('click', function () {
    boutonIa.disabled = true;
    api('ia', { id: rid }).then(function (r) { dire(r.message); return charger(); }).catch(function (e) { dire(e.message); boutonIa.disabled = false; });
  });
  $('[data-ra122-appliquer]').addEventListener('click', function () {
    var b = this; b.disabled = true;
    api('appliquer', { id: rid }).then(function (r) {
      dire(r.message);
      window.location.href = racine.dataset.scindee + '&' + new URLSearchParams({ session: r.session }).toString();
    }).catch(function (e) { dire(e.message); b.disabled = false; });
  });
  // Révision française. Le document ouvert est la rédaction humaine, toujours prioritaire.
  function versions123() {
    var zone = el('details', 'ra122-texte'), contenu = el('div'), etatComparaison = el('p', 'ax-muted');
    zone.append(el('summary', '', 'Comparer trois versions de conclusions'), contenu, etatComparaison);
    formulaire.after(zone);
    var charge = false;
    zone.addEventListener('toggle', function () {
      if (!zone.open || charge) return;
      charge = true;
      api('versions', {path: racine.dataset.chemin}).then(function (v) {
        if (v.versions.length < 2) { etatComparaison.textContent = 'Il faut deux autres fichiers Word indexés dans ce dossier.'; charge = false; return; }
        contenu.append(el('p', '', 'Le fichier ouvert reste votre version de travail. Les écarts portent sur les paragraphes du corps de l’acte.'));
        var resultats = el('div'), serie = 0;
        function effacer() { serie++; resultats.replaceChildren(); etatComparaison.textContent = ''; }
        function choisir(titre) {
          var champ = el('label', 'ra122-champ', titre), sel = el('select');
          sel.append(new Option('Choisir un fichier', ''));
          v.versions.forEach(function (x) { sel.append(new Option(x, x)); });
          sel.addEventListener('change', effacer); champ.append(sel); contenu.append(champ); return sel;
        }
        var n1 = choisir('Dernières conclusions déposées'), ia = choisir('Projet du logiciel');
        var consigne = el('input'), comparer = el('button', 'ax-btn', 'Comparer');
        consigne.placeholder = 'Consigne de délai, par exemple avant le 17 décembre 2026';
        consigne.setAttribute('aria-label', 'Consigne de délai'); consigne.addEventListener('input', effacer);
        comparer.type = 'button'; contenu.append(consigne, comparer, resultats);
        comparer.addEventListener('click', function () {
          effacer();
          if (!n1.value || !ia.value || n1.value === ia.value) { etatComparaison.textContent = 'Choisissez deux fichiers distincts.'; return; }
          var chemins = [n1.value, racine.dataset.chemin, ia.value], seq = serie;
          etatComparaison.textContent = 'Comparaison en cours…';
          api('comparer', {chemins: chemins, consigne: consigne.value}).then(function (d) {
            if (seq !== serie) return;
            etatComparaison.textContent = d.limite;
            resultats.append(el('h3', '', d.conflits.length + ' écart(s) concurrent(s) à arbitrer'));
            d.alertes.forEach(function (a) { resultats.append(el('p', 'ra122-alerte', a.libelle)); });
            ['avocat','ia'].forEach(function (k, index) {
              var section = el('details'); section.append(el('summary', '', (index ? 'Projet du logiciel' : 'Votre projet') + ' · ' + d[k].length + ' écarts'));
              d[k].forEach(function (x, j) {
                var conflit = d.conflits.some(function (c) { return c[index] === j; });
                section.append(el('h4', '', (conflit ? 'À arbitrer · ' : '') + 'À partir du paragraphe ' + (x.debut + 1)),
                  el('del', '', x.avant.join(' ')), el('p', '', x.apres.join(' ') || 'Retrait'));
              });
              resultats.append(section);
            });
            var copier = el('button','ax-btn ghost','Créer une copie Word suivie de ma version');
            copier.type = 'button';
            resultats.append(el('p','ax-muted','Seul le texte principal de votre version est reporté sur le n° 1. Intégrez d’abord les passages retenus du logiciel et relancez. Vérifiez notes, pièces, mise en forme et dispositif dans Word.'), copier);
            copier.addEventListener('click', function () {
              if (!window.confirm('Confirmer la comparaison de votre rédaction avec le n° 1, sans ajout automatique du projet IA ?')) return;
              copier.disabled = true;
              api('revision', {chemins: chemins, empreintes: d.empreintes, valider:true}).then(function (obj) {
                if (seq !== serie) return;
                var octets = Uint8Array.from(atob(obj.word),function (x) { return x.charCodeAt(0); });
                var blob = new Blob([octets], {type:'application/vnd.openxmlformats-officedocument.wordprocessingml.document'});
                var a = el('a'); a.href = URL.createObjectURL(blob); a.download = 'Conclusions-revision-a-relire.docx';
                document.body.append(a); a.click(); a.remove(); window.setTimeout(function () { URL.revokeObjectURL(a.href); },60000);
              }).catch(function (e) { if (seq === serie) etatComparaison.textContent = e.message; }).finally(function () { copier.disabled=false; });
            });
          }).catch(function (e) { if (seq === serie) etatComparaison.textContent = e.message; });
        });
      }).catch(function (e) { etatComparaison.textContent = e.message; charge = false; });
    });
  }
  versions123();

  relire();
}());
