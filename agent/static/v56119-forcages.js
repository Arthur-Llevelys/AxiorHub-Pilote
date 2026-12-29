/* AxiorHub 5.6.119 (lot E1) — roue crantée « Forcer l'IA, les compétences ou les connecteurs », à côté de « Envoyer l'instruction ».
   Bouton #ws-ai-forcer (rendu par forcages56119.bouton_html) ; panneau #ws-ai-forcages construit ici, à l'ouverture, depuis la liste des
   choix PERMIS calculée par le serveur (GET /api440/m567/forcages?matter=…) : IA (« Automatique (recommandé) » puis « Connexion | modèle »,
   groupés par connexion, local ou externe), Compétences (recherche, deux au plus), Connecteurs (local ou réseau ; « Choix automatique des
   sources » par défaut) ; pied : portée « Pour cette demande » (défaut) ou « Pour toute la conversation », « Rétablir le choix automatique ».
   Fenêtre flottante au-dessus du bouton, feuille du bas sous 640 px ; Échap ou clic hors du panneau : fermé, focus rendu à la roue.
   Pastille chiffrée sur la roue et ligne de rappel sous l'instruction, chaque élément avec sa croix. Les choix « Pour cette demande »
   s'effacent au reçu du serveur (ax108:recu) ; ceux « Pour toute la conversation » sont gardés avec le fil (sessionStorage, sous try/catch)
   et s'effacent au changement de fil ou de dossier. Rien n'est enregistré comme réglage du cabinet. Le serveur revérifie tout à l'envoi.
   Carte d'une mission : « IA forcée : … », « Compétences imposées : … », « Connecteurs imposés : … » ; modèle forcé muet : « Réessayer »
   et « Revenir au choix automatique ». Aucun HTML venant du serveur : tout passe par textContent.
   5.6.122 : bascule « Réfléchir » (#ws-ai-reflechir, aria-pressed, éteinte par défaut) : « reflexion: true » dans les choix de CETTE
   demande, éteinte au reçu du serveur. */
(function (root) {
  'use strict';
  if (root.AX119F) { return; }
  var document = root.document;
  function config() { try { return JSON.parse((document.querySelector('#ws-ai-config') || {}).textContent || '{}'); } catch (e) { return {}; } }
  var cfg = config();
  var prefix = cfg.prefix || '', csrf = cfg.csrf || '';
  var CLE = 'ax119f-conversation:' + prefix;
  var vide = function () { return { modele: null, competences: [], connecteurs: [], portee: 'demande' }; };
  var etat = vide();          // choix en cours dans le composeur
  var libelles = {};          // identifiant → libellé lisible (modèles, compétences, connecteurs)
  var options = null, optionsDossier = null, chargement = null;
  var panneau = null, roue = null, dock = null, ouvert = false, filVu = '', dossierVu = '';

  function el(tag, attrs, enfants) {
    var x = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      var v = attrs[k];
      if (k === 'text') { x.textContent = v; } else if (k === 'className') { x.className = v; } else if (v !== null && v !== undefined && v !== false) { x.setAttribute(k, v === true ? '' : v); }
    });
    (enfants || []).forEach(function (c) { if (c) { x.appendChild(typeof c === 'string' ? document.createTextNode(c) : c); } });
    return x;
  }
  function api(chemin, corps) {
    var opts = { method: corps === undefined ? 'GET' : 'POST', credentials: 'same-origin', headers: {} };
    if (corps !== undefined) { opts.headers = { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }; opts.body = JSON.stringify(corps); }
    return fetch(prefix + '/api440/m567/' + chemin, opts).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (d) { return { ok: r.ok, statut: r.status, donnees: d || {} }; });
    }, function () { return { ok: false, statut: 0, donnees: { message: 'Connexion au serveur interrompue : réessayez.' } }; });
  }
  function dossierCourant() { var m = dock && dock.querySelector('#ws-ai-matter'); return m ? m.value : ''; }
  function filCourant() { return (dock && dock.dataset.h113Fil) || ''; }
  function cleModeleDe(m) { return m ? m.connexion + '|' + m.modele : ''; }
  function nombre() { return (etat.modele ? 1 : 0) + etat.competences.length + etat.connecteurs.length; }

  // ------------------------------------------------------------------ mémoire « Pour toute la conversation » (jamais un réglage du cabinet)
  function memoriser() {
    try {
      if (etat.portee === 'conversation' && nombre()) {
        sessionStorage.setItem(CLE, JSON.stringify({ fil: filCourant(), dossier: dossierCourant(), choix: etat, libelles: libelles }));
      } else { sessionStorage.removeItem(CLE); }
    } catch (e) { /* stockage indisponible : la portée tient le temps de la page */ }
  }
  function relire() {
    try {
      var m = JSON.parse(sessionStorage.getItem(CLE) || 'null');
      if (!m || !m.choix) { return; }
      if ((m.dossier || '') !== dossierCourant() || (m.fil && m.fil !== filCourant())) { sessionStorage.removeItem(CLE); return; }
      etat = { modele: m.choix.modele || null, competences: m.choix.competences || [], connecteurs: m.choix.connecteurs || [], portee: 'conversation' };
      libelles = m.libelles || {};
    } catch (e) { /* illisible : rien n'est repris */ }
  }

  // ------------------------------------------------------------------ pastille et ligne de rappel
  function rappel() {
    var r = dock.querySelector('#ws-ai-forcages-rappel');
    if (!r) {
      r = el('p', { id: 'ws-ai-forcages-rappel', className: 'ax119f-rappel', 'aria-live': 'polite' });
      var q = dock.querySelector('#ws-ai-question');
      if (q && q.parentNode) { q.parentNode.insertBefore(r, q.nextSibling); } else { return; }
    }
    r.replaceChildren();
    var morceaux = [];
    if (etat.modele) { morceaux.push(['IA : ', libelles['m:' + cleModeleDe(etat.modele)] || cleModeleDe(etat.modele).replace('|', ' | '), function () { etat.modele = null; }]); }
    etat.competences.forEach(function (id) {
      morceaux.push(['Compétence : ', libelles['c:' + id] || id, function () { etat.competences = etat.competences.filter(function (x) { return x !== id; }); }]);
    });
    etat.connecteurs.forEach(function (id) {
      morceaux.push(['Connecteur : ', libelles['s:' + id] || id, function () { etat.connecteurs = etat.connecteurs.filter(function (x) { return x !== id; }); }]);
    });
    r.hidden = !morceaux.length;
    morceaux.forEach(function (m, i) {
      if (i) { r.appendChild(el('span', { className: 'ax119f-sep', 'aria-hidden': 'true', text: ' · ' })); }
      var x = el('button', { type: 'button', className: 'ax119f-retirer', 'aria-label': 'Retirer : ' + m[0] + m[1], title: 'Retirer ce choix', text: '×' });
      x.addEventListener('click', function () { m[2](); changer(); roue.focus({ preventScroll: true }); });
      r.appendChild(el('span', { className: 'ax119f-element' }, [el('span', { className: 'ax119f-type', text: m[0] }), el('span', { text: m[1] }), x]));
    });
    if (morceaux.length && etat.portee === 'conversation') { r.appendChild(el('span', { className: 'ax119f-portee', text: ' (pour toute la conversation)' })); }
  }
  function pastille() {
    var p = roue.querySelector('.ax119f-pastille'), n = nombre();
    if (p) { p.textContent = n ? String(n) : ''; p.hidden = !n; }
    roue.classList.toggle('ax119f-actif', !!n);
    roue.setAttribute('aria-label', 'Forcer l’IA, les compétences ou les connecteurs' + (n ? ' (' + n + ' choix forcé' + (n > 1 ? 's' : '') + ')' : ''));
  }
  function changer() {
    pastille(); rappel(); memoriser();
    document.dispatchEvent(new root.Event('ax119f:change'));   // 5.6.134 : IA choisie redite à côté de la roue
    if (panneau && ouvert) { synchroniser(); }
    var q = dock.querySelector('#ws-ai-question');
    if (q) { q.dispatchEvent(new Event('input', { bubbles: true })); }   // une demande modifiée n'est jamais confondue avec une tentative incertaine
  }

  // ------------------------------------------------------------------ panneau
  function rubrique(titre, id, ouverte) {
    var d = el('details', { className: 'ax119f-rubrique', 'data-ax119f-rubrique': id });
    if (ouverte) { d.open = true; }
    d.appendChild(el('summary', { text: titre }));
    return d;
  }
  function construire() {
    panneau = el('div', { id: 'ws-ai-forcages', className: 'ax119f-panneau', role: 'dialog', 'aria-modal': 'false', 'aria-labelledby': 'ax119f-titre', hidden: true });
    panneau.appendChild(el('div', { className: 'ax119f-tete' }, [
      el('h3', { id: 'ax119f-titre', text: 'Forcer l’IA, les compétences ou les connecteurs' }),
      el('p', { className: 'ax119f-aide', text: 'Par défaut, le Pilote choisit seul. Seuls les choix permis pour ce dossier sont proposés.' })]));
    panneau.appendChild(el('div', { className: 'ax119f-corps', 'data-ax119f-corps': '' }, [el('p', { className: 'ax119f-attente', role: 'status', text: 'Chargement des choix permis…' })]));
    var pied = el('div', { className: 'ax119f-pied' });
    var fs = el('fieldset', { className: 'ax119f-portees' }, [el('legend', { text: 'Portée' })]);
    [['demande', 'Pour cette demande'], ['conversation', 'Pour toute la conversation']].forEach(function (p) {
      var i = el('input', { type: 'radio', name: 'ax119f-portee', value: p[0] });
      i.addEventListener('change', function () { if (i.checked) { etat.portee = p[0]; changer(); } });
      fs.appendChild(el('label', { className: 'ax119f-choix' }, [i, ' ' + p[1]]));
    });
    pied.appendChild(fs);
    var retablir = el('button', { type: 'button', className: 'ax119f-retablir', 'data-ax119f-retablir': '', text: 'Rétablir le choix automatique' });
    retablir.addEventListener('click', function () { var p = etat.portee; etat = vide(); etat.portee = p; changer(); });
    var fermer = el('button', { type: 'button', className: 'ax119f-fermer', 'data-ax119f-fermer': '', text: 'Fermer' });
    fermer.addEventListener('click', function () { fermerPanneau(true); });
    pied.appendChild(el('div', { className: 'ax119f-actions' }, [retablir, fermer]));
    pied.appendChild(el('p', { className: 'ax119f-message', role: 'status', 'data-ax119f-message': '' }));
    panneau.appendChild(pied);
    roue.after(panneau);   // dans la ligne d'envoi, juste après la roue : ordre de tabulation naturel, focus gardé dans le volet
  }
  var etroit = root.matchMedia ? root.matchMedia('(max-width: 639.98px)') : { matches: false };
  function placer() {   // fenêtre flottante au-dessus de la roue (position fixe : jamais rognée par le composeur qui défile)
    if (!panneau || !ouvert) { return; }
    if (etroit.matches) { panneau.style.removeProperty('right'); panneau.style.removeProperty('bottom'); panneau.style.removeProperty('max-height'); return; }
    var r = roue.getBoundingClientRect(), vw = document.documentElement.clientWidth, vh = root.innerHeight;
    panneau.style.right = Math.max(8, Math.round(vw - r.right)) + 'px';
    panneau.style.bottom = Math.max(8, Math.round(vh - r.top + 6)) + 'px';
    panneau.style.maxHeight = Math.max(220, Math.round(r.top - 14)) + 'px';
  }
  function messagePanneau(texte) { var m = panneau.querySelector('[data-ax119f-message]'); if (m) { m.textContent = texte || ''; } }
  function remplir() {
    var corps = panneau.querySelector('[data-ax119f-corps]');
    corps.replaceChildren();
    if (!options) { corps.appendChild(el('p', { className: 'ax119f-attente', role: 'status', text: 'Choix permis indisponibles : réessayez.' })); return; }
    if (!options.actif) { corps.appendChild(el('p', { className: 'ax119f-refus', role: 'status', text: options.message || 'Fonction désactivée par l’administrateur.' })); return; }
    // IA
    var ia = rubrique('IA', 'ia', true), liste = el('div', { className: 'ax119f-liste', role: 'radiogroup', 'aria-label': 'Modèle d’IA' });
    var auto = el('input', { type: 'radio', name: 'ax119f-modele', value: '' });
    auto.addEventListener('change', function () { if (auto.checked) { etat.modele = null; changer(); } });
    liste.appendChild(el('label', { className: 'ax119f-choix ax119f-auto' }, [auto, ' Automatique (recommandé)']));
    (options.groupes || []).forEach(function (g) {
      var grp = el('div', { className: 'ax119f-groupe', role: 'group', 'aria-label': g.libelle + ' (' + (g.acces === 'local' ? 'local' : 'externe') + ')' });
      grp.appendChild(el('p', { className: 'ax119f-groupe-titre' }, [g.libelle + ' ', el('span', { className: 'ax119f-acces ax119f-' + g.acces, text: g.acces === 'local' ? 'local' : 'externe' })]));
      g.modeles.forEach(function (m) {
        var cle = g.connexion + '|' + m.modele;
        libelles['m:' + cle] = m.libelle;
        var i = el('input', { type: 'radio', name: 'ax119f-modele', value: cle, 'data-unsloth': g.unsloth ? '1' : '' });
        i.addEventListener('change', function () { if (i.checked) { etat.modele = { connexion: g.connexion, modele: m.modele }; changer(); } });
        var lab = el('label', { className: 'ax119f-choix' }, [i, ' ' + m.libelle]);
        if (m.non_qualifie) { lab.appendChild(el('span', { className: 'ax119f-avert', text: ' — non qualifié pour cette tâche' })); }
        grp.appendChild(lab);
      });
      liste.appendChild(grp);
    });
    ia.appendChild(liste);
    (options.notes || []).forEach(function (n) { ia.appendChild(el('p', { className: 'ax119f-note', text: n })); });
    if (options.local_strict) { ia.appendChild(el('p', { className: 'ax119f-note ax119f-avertissement', text: 'Mode local strict choisi par le cabinet : l’IA locale est la règle. Si vous choisissez une IA externe, les noms, montants, IBAN et numéros sont pseudonymisés avant l’envoi ; au-delà d’une demande générale, une confirmation vous est demandée.' })); }
    else if (options.dossier_confidentiel) { ia.appendChild(el('p', { className: 'ax119f-note', text: 'Dossier confidentiel : aucun modèle externe n’est proposé.' })); }
    corps.appendChild(ia);
    // Compétences
    var comp = rubrique('Compétences', 'competences', etat.competences.length > 0), max = options.max_competences || 2;
    var cherche = el('input', { type: 'search', className: 'ax119f-recherche', 'aria-label': 'Rechercher une compétence', placeholder: 'Rechercher une compétence…', 'data-ax119f-recherche': '' });
    var cases = el('div', { className: 'ax119f-liste', role: 'group', 'aria-label': 'Compétences (deux au plus)' });
    (options.competences || []).forEach(function (c) {
      libelles['c:' + c.id] = c.nom;
      var i = el('input', { type: 'checkbox', value: c.id, name: 'ax119f-competence' });
      i.addEventListener('change', function () {
        if (i.checked && etat.competences.length >= max) { i.checked = false; messagePanneau('Deux compétences au plus pour une demande.'); return; }
        messagePanneau('');
        etat.competences = i.checked ? etat.competences.concat([c.id]) : etat.competences.filter(function (x) { return x !== c.id; });
        changer();
      });
      cases.appendChild(el('label', { className: 'ax119f-choix', 'data-nom': (c.nom + ' ' + (c.description || '')).toLowerCase(), title: c.description || '' }, [i, ' ' + c.nom]));
    });
    if (!(options.competences || []).length) { cases.appendChild(el('p', { className: 'ax119f-note', text: 'Aucune compétence activée et approuvée.' })); }
    cherche.addEventListener('input', function () { filtrer(cherche.value); });
    comp.appendChild(cherche); comp.appendChild(cases);
    corps.appendChild(comp);
    // Connecteurs
    var con = rubrique('Connecteurs', 'connecteurs', etat.connecteurs.length > 0);
    var listeC = el('div', { className: 'ax119f-liste', role: 'group', 'aria-label': 'Connecteurs' });
    var autoC = el('input', { type: 'checkbox', name: 'ax119f-sources-auto', 'data-ax119f-sources-auto': '' });
    autoC.addEventListener('change', function () { if (autoC.checked) { etat.connecteurs = []; changer(); } else if (!etat.connecteurs.length) { autoC.checked = true; } });
    listeC.appendChild(el('label', { className: 'ax119f-choix ax119f-auto' }, [autoC, ' Choix automatique des sources']));
    (options.connecteurs || []).forEach(function (s) {
      libelles['s:' + s.id] = s.nom;
      var i = el('input', { type: 'checkbox', value: s.id, name: 'ax119f-connecteur' });
      i.addEventListener('change', function () {
        etat.connecteurs = i.checked ? etat.connecteurs.concat([s.id]) : etat.connecteurs.filter(function (x) { return x !== s.id; });
        changer();
      });
      listeC.appendChild(el('label', { className: 'ax119f-choix' }, [i, ' ' + s.nom + ' ', el('span', { className: 'ax119f-acces ax119f-' + (s.acces === 'local' ? 'local' : 'reseau'), text: s.acces === 'local' ? 'local' : 'réseau' })]));
    });
    if (!(options.connecteurs || []).length) { listeC.appendChild(el('p', { className: 'ax119f-note', text: 'Aucun connecteur activé n’est utilisable ici.' })); }
    con.appendChild(listeC);
    corps.appendChild(con);
    synchroniser();
  }
  function filtrer(texte) {
    var t = String(texte || '').toLowerCase().trim();
    panneau.querySelectorAll('[data-ax119f-rubrique="competences"] label[data-nom]').forEach(function (l) { l.hidden = !!t && l.dataset.nom.indexOf(t) < 0; });
  }
  function synchroniser() {
    var cle = cleModeleDe(etat.modele);
    panneau.querySelectorAll('input[name="ax119f-modele"]').forEach(function (i) { i.checked = i.value === cle; });
    panneau.querySelectorAll('input[name="ax119f-competence"]').forEach(function (i) { i.checked = etat.competences.indexOf(i.value) >= 0; });
    panneau.querySelectorAll('input[name="ax119f-connecteur"]').forEach(function (i) { i.checked = etat.connecteurs.indexOf(i.value) >= 0; });
    var a = panneau.querySelector('[data-ax119f-sources-auto]'); if (a) { a.checked = !etat.connecteurs.length; }
    panneau.querySelectorAll('input[name="ax119f-portee"]').forEach(function (i) { i.checked = i.value === etat.portee; });
  }
  function charger(force) {
    var d = dossierCourant();
    if (!force && options && optionsDossier === d) { return Promise.resolve(options); }
    if (chargement && optionsDossier === d) { return chargement; }
    optionsDossier = d;
    chargement = api('forcages?matter=' + encodeURIComponent(d)).then(function (r) {
      chargement = null;
      options = r.ok ? r.donnees : { actif: false, message: (r.donnees && r.donnees.message) || 'Choix permis indisponibles : réessayez.' };
      return options;
    });
    return chargement;
  }
  function ouvrirPanneau(rubriqueOuverte, filtre) {
    if (!panneau) { construire(); }
    ouvert = true; panneau.hidden = false; roue.setAttribute('aria-expanded', 'true');
    synchroniser(); messagePanneau(''); placer();
    return charger(false).then(function () {
      remplir(); placer();
      if (rubriqueOuverte) {
        var d = panneau.querySelector('[data-ax119f-rubrique="' + rubriqueOuverte + '"]'); if (d) { d.open = true; }
      }
      if (filtre) { var c = panneau.querySelector('[data-ax119f-recherche]'); if (c) { c.value = filtre; filtrer(filtre); } }
      var premier = panneau.querySelector(rubriqueOuverte === 'competences' ? '[data-ax119f-recherche]' : 'input:checked, input, button');
      if (premier && ouvert) { premier.focus({ preventScroll: true }); }
    });
  }
  function fermerPanneau(rendreFocus) {
    if (!panneau || !ouvert) { return; }
    ouvert = false; panneau.hidden = true; roue.setAttribute('aria-expanded', 'false');
    if (rendreFocus) { roue.focus({ preventScroll: true }); }
  }

  // ------------------------------------------------------------------ égalité entre deux compétences (lot C5) : choisir avec la roue
  var EGALITE = /Deux compétences du cabinet conviennent à cette demande : « ([^»]+) » et « ([^»]+) »/;
  function egalites(zone) {
    (zone || document).querySelectorAll('#ws-ai-dock .mission567-card').forEach(function (c) {
      if (c.querySelector('[data-ax119f-egalite]')) { return; }
      var m = EGALITE.exec(c.textContent || '');
      if (!m) { return; }
      var b = el('button', { type: 'button', className: 'ax119f-egalite', 'data-ax119f-egalite': '', text: 'Choisir la compétence avec la roue' });
      b.addEventListener('click', function () { ouvrirPanneau('competences', ''); });
      c.appendChild(el('p', { className: 'ax119f-egalite-ligne' }, [b]));
    });
  }

  // ------------------------------------------------------------------ carte d'une mission : traçabilité et modèle forcé muet
  var traces = {};
  function tracer(c) {
    var id = c.dataset.missionId, code = c.dataset.etat || '';
    if (!id || !/^[a-f0-9]{32}$/.test(id)) { return; }   // missions de l'assistant seulement (une carte mission5614 n'a pas de choix imposé)
    var vu = traces[id];
    if (vu && vu.code === code && vu.donnees) { poser(c, vu.donnees); return; }
    if (vu && vu.code === code && vu.attente) { return; }
    traces[id] = { code: code, attente: true };
    api('forcages/mission?id=' + encodeURIComponent(id)).then(function (r) {
      traces[id] = { code: code, donnees: r.ok ? r.donnees : { lignes: [] } };
      document.querySelectorAll('.mission567-card[data-mission-id="' + id + '"]').forEach(function (x) { poser(x, traces[id].donnees); });
    });
  }
  function poser(c, d) {
    var bloc = c.querySelector('[data-ax119f-trace]');
    if (!d || (!(d.lignes || []).length && !d.attente)) { if (bloc) { bloc.remove(); } return; }
    var sig = JSON.stringify([d.lignes, d.attente]);
    if (bloc && bloc.dataset.sig === sig) { return; }
    var nouveau = el('div', { className: 'ax119f-trace', 'data-ax119f-trace': '', 'data-sig': sig });
    (d.lignes || []).forEach(function (l) { nouveau.appendChild(el('p', { className: 'ax119f-trace-ligne', text: l })); });
    if (d.attente) {
      var box = el('div', { className: 'ax119f-attente-modele', role: 'alert', 'data-ax119f-attente': '' });
      box.appendChild(el('p', { text: 'En attente : le modèle forcé ne répond pas.' }));
      var r = el('button', { type: 'button', 'data-mission-control': 'resume', text: 'Relancer' });
      var a = el('button', { type: 'button', className: 'ghost', 'data-ax119f-automatique': '', text: 'Revenir au choix automatique' });
      a.addEventListener('click', function () {
        a.disabled = true;
        api('forcages/automatique', { id: c.dataset.missionId }).then(function (rep) {
          a.disabled = false;
          if (!rep.ok) { box.appendChild(el('p', { className: 'warn', text: (rep.donnees && rep.donnees.message) || 'Refusé.' })); return; }
          delete traces[c.dataset.missionId];
          if (root.axh567Relire) { root.axh567Relire(c.dataset.missionId); }
        });
      });
      box.appendChild(el('div', { className: 'ax119f-attente-actions' }, [r, ' ', a]));
      nouveau.appendChild(box);
    }
    // 5.6.134 : « Réessayer » de l'encadré et « Relancer » du pied font la même chose : un seul des deux est montré
    c.querySelectorAll('.mission115-pied > [data-mission-control="resume"]').forEach(function (x) { x.hidden = !!d.attente; });
    if (bloc) { bloc.replaceWith(nouveau); } else {
      // 5.6.134 : modèle muet : les deux gestes juste sous la demande ; simple rappel du choix : dans le pli, jamais devant la réponse
      var tete = c.querySelector(':scope > .mission5697-geste') || c.querySelector(':scope > .mission115-demande-bloc') || c.querySelector('h3, h2, header'), pli = c.querySelector('.v122-corps');
      if (!d.attente && pli && !/^(recue|attente|en_cours)$/.test(c.dataset.etat || '')) { pli.appendChild(nouveau); } else if (tete && tete.parentNode === c) { tete.after(nouveau); } else { c.appendChild(nouveau); }
    }
  }
  function cartes() {
    document.querySelectorAll('.mission567-card[data-mission-id]').forEach(tracer);
    egalites();
  }

  // ------------------------------------------------------------------ 5.6.122 : bascule « Réfléchir » (cette mission seulement)
  function boutonReflexion() { return dock ? dock.querySelector('#ws-ai-reflechir') : null; }
  function reflexion() { var b = boutonReflexion(); return !!b && b.getAttribute('aria-pressed') === 'true'; }
  function installerReflexion() {
    var b = boutonReflexion();
    if (!b) { return; }
    b.addEventListener('click', function () {
      b.setAttribute('aria-pressed', reflexion() ? 'false' : 'true');
      var q = dock.querySelector('#ws-ai-question');
      if (q) { q.dispatchEvent(new Event('input', { bubbles: true })); }   // une demande modifiée n'est jamais confondue avec une tentative incertaine
    });
    dock.addEventListener('ax108:recu', function () { b.setAttribute('aria-pressed', 'false'); });   // éteinte après chaque envoi reçu
  }

  // ------------------------------------------------------------------ mise en place
  function installer() {
    dock = document.querySelector('#ws-ai-dock');
    installerReflexion();
    roue = dock && dock.querySelector('#ws-ai-forcer');
    if (!roue) { return; }
    filVu = filCourant(); dossierVu = dossierCourant();
    relire(); pastille(); rappel();
    var rangee = roue.parentNode, envoi = dock.querySelector('#ws-ai-send');
    function ranger() {   // la roue reste JUSTE avant « Envoyer l'instruction », même quand un autre script ajoute un bouton à la ligne
      if (!envoi || envoi.parentNode !== rangee) { return; }
      // 5.6.121 (lot RR) : « Réponse rapide » est collée à gauche d'« Envoyer » ; la roue se range juste avant ce groupe
      var rapide = rangee.querySelector('#ws-ai-rapide'), cible = rapide && rapide.parentNode === rangee && rapide.nextElementSibling === envoi ? rapide : envoi;
      var dit = rangee.querySelector('#ws-ai-employe');   // 5.6.134 : l'IA et les outils employés se lisent juste après la roue
      if (dit && dit.nextElementSibling === cible) { cible = dit; }
      var avant = panneau && panneau.parentNode === rangee ? panneau : roue;
      if (avant.nextElementSibling !== cible) { rangee.insertBefore(roue, cible); if (panneau && panneau.parentNode === rangee) { rangee.insertBefore(panneau, cible); } }
    }
    ranger();
    new MutationObserver(ranger).observe(rangee, { childList: true });
    roue.addEventListener('click', function () { if (ouvert) { fermerPanneau(true); } else { ouvrirPanneau(); } });
    root.addEventListener('keydown', function (ev) {
      if (ev.key === 'Escape' && ouvert) { ev.preventDefault(); ev.stopPropagation(); fermerPanneau(true); }   // le volet reste ouvert
    }, true);
    document.addEventListener('pointerdown', function (ev) {
      if (ouvert && panneau && !panneau.contains(ev.target) && !roue.contains(ev.target)) { fermerPanneau(false); }
    }, true);
    root.addEventListener('resize', placer);
    dock.addEventListener('scroll', placer, true);
    dock.addEventListener('ax108:recu', function () {   // reçu du serveur : les choix « Pour cette demande » s'effacent avec le texte
      if (etat.portee !== 'conversation') { etat = vide(); }
      changer();
      setTimeout(function () { filVu = filCourant(); memoriser(); }, 0);
    });
    var sel = dock.querySelector('#ws-ai-matter');
    if (sel) {
      sel.addEventListener('change', function () {
        if (sel.value !== dossierVu) {
          dossierVu = sel.value; options = null;
          if (etat.portee === 'conversation') { etat = vide(); changer(); }
          if (ouvert) { ouvrirPanneau(); }
        }
      });
    }
    new MutationObserver(function () {   // changement de fil (nouvelle discussion, autre fil) : la portée « conversation » s'efface
      var f = filCourant();
      if (f === filVu) { return; }
      var ancien = filVu; filVu = f;
      if (ancien && etat.portee === 'conversation') { etat = vide(); changer(); } else { memoriser(); }
    }).observe(dock, { attributes: true, attributeFilter: ['data-h113-fil'] });
    var attente = null;
    new MutationObserver(function () { if (attente) { return; } attente = setTimeout(function () { attente = null; cartes(); }, 60); })
      .observe(document.body, { childList: true, subtree: true });
    cartes();
  }

  root.AX119F = {
    lire: function () {
      var r = reflexion();
      if (!nombre() && !r) { return null; }
      var choix = { modele: etat.modele ? { connexion: etat.modele.connexion, modele: etat.modele.modele } : null,
                    competences: etat.competences.slice(), connecteurs: etat.connecteurs.slice(), portee: etat.portee };
      if (r) { choix.reflexion = true; }   // 5.6.122 : « Réfléchir » (absent quand la bascule est éteinte : envoi inchangé)
      return choix;
    },
    cleModele: function () { return cleModeleDe(etat.modele); },
    // 5.6.134 : choix en cours, en clair, pour la ligne à côté de la roue
    resume: function () {
      var cle = cleModeleDe(etat.modele);
      return { ia: cle ? (libelles['m:' + cle] || etat.modele.modele) : '', competences: etat.competences.map(function (x) { return libelles['c:' + x] || x; }),
               connecteurs: etat.connecteurs.map(function (x) { return libelles['s:' + x] || x; }) };
    },
    ouvrir: function (rubriqueOuverte, filtre) { return roue ? ouvrirPanneau(rubriqueOuverte, filtre) : Promise.resolve(); },
    retablir: function () { etat = vide(); if (roue) { changer(); } }
  };
  if (document.readyState === 'loading') { document.addEventListener('DOMContentLoaded', installer); } else { installer(); }
}(window));
