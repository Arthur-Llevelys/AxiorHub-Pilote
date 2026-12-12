/* AxiorHub 5.6.120 (lot AB) — « Situation du cabinet » et « Situation du dossier » : vue détaillée et quatre actions explicites dans une
   fenêtre de dialogue (sans nouvelle page) : « Préparer une synthèse », « Organiser un relais », « Transmettre un dossier à un confrère »,
   « Consulter les interventions réalisées » ; confrères désignés (Paramètres › Droits et accès).
   Contrat : /api440/m56120/situation/<route> (JSON) ; le serveur relit acteur, droits, dossiers, relais et révision à chaque geste. Aucun HTML
   venant du serveur : tout passe par textContent ; les liens sont des chemins de l'application. Rien n'est envoyé ni supprimé. */
(function (root) {
  'use strict';
  if (root.axiorhubSituation120) { return; }
  var document = root.document;
  function meta(n) { var m = document.querySelector('meta[name="' + n + '"]'); return m ? m.getAttribute('content') : ''; }
  function config() { try { return JSON.parse((document.querySelector('#ws-ai-config') || {}).textContent || '{}'); } catch (e) { return {}; } }
  var cfg = config();
  var prefix = cfg.prefix || meta('axiorhub-prefix') || (document.getElementById('c530') || { dataset: {} }).dataset.prefix || '';
  var csrf = cfg.csrf || meta('axiorhub-csrf') || '';
  var ETAT = null, OUVREUR = null, OCCUPE = false;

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
  function lien(chemin, texte, classe) {
    if (!/^\/[A-Za-z0-9/_#?=.&%~+-]*$/.test(String(chemin || ''))) { return el('span', { 'class': classe || '', text: texte }); }
    return el('a', { href: prefix + chemin, 'class': classe || '', text: texte });
  }
  function cle() {
    if (root.crypto && root.crypto.randomUUID) { return root.crypto.randomUUID(); }
    return 'k' + Date.now().toString(36) + Math.random().toString(36).slice(2, 12);
  }
  function api(chemin, corps) {
    var opts = { method: corps === undefined ? 'GET' : 'POST', credentials: 'same-origin', headers: {} };
    if (corps !== undefined) { opts.headers = { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }; opts.body = JSON.stringify(corps); }
    return fetch(prefix + '/api440/m56120/situation/' + chemin, opts).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (d) { return { ok: r.ok, statut: r.status, donnees: d || {} }; });
    }, function () { return { ok: false, statut: 0, donnees: { message: 'Connexion au serveur interrompue : rien n’est confirmé, réessayez.' } }; });
  }
  function q(params) {
    return Object.keys(params).filter(function (k) { return params[k] !== '' && params[k] !== undefined; })
      .map(function (k) { return encodeURIComponent(k) + '=' + encodeURIComponent(params[k]); }).join('&');
  }

  // ------------------------------------------------------------------ fenêtre
  function dialogue() { return document.querySelector('[data-ab120-dialogue]'); }
  function corps() { return dialogue().querySelector('[data-ab120-corps]'); }
  function dire(t, erreur) {
    var s = dialogue().querySelector('[data-ab120-statut]');
    s.textContent = t || '';
    if (erreur) { s.setAttribute('data-erreur', ''); } else { s.removeAttribute('data-erreur'); }
  }
  function ouvrir(titre, ouvreur) {
    var d = dialogue();
    if (!d) { return false; }
    OUVREUR = ouvreur || document.activeElement;
    d.querySelector('#ab120-titre').textContent = titre;
    corps().textContent = '';
    dire('Chargement…');
    if (!d.open) { if (d.showModal) { d.showModal(); } else { d.setAttribute('open', ''); } }
    d.querySelector('#ab120-titre').focus();
    return true;
  }
  function fermer() {
    var d = dialogue();
    if (d && d.open) { if (d.close) { d.close(); } else { d.removeAttribute('open'); } }
  }
  function remplir(noeuds) {
    var c = corps();
    c.textContent = '';
    noeuds.forEach(function (n) { if (n) { c.appendChild(n); } });
  }
  function etat() {
    return api('etat').then(function (r) { if (r.ok) { ETAT = r.donnees; } return r; });
  }
  function refus(r) { dire(r.donnees.message || 'Action impossible pour l’instant.', true); }

  function pastille(statut, texte) { return el('span', { 'class': 'ab120-pastille ab120-' + statut, text: texte }); }
  function source(s) {
    if (!s) { return null; }
    return s.lien ? lien(s.lien, s.libelle, 'ab120-source') : el('span', { 'class': 'ab120-source', text: s.libelle });
  }
  function ligneElement(x, avecDossier) {
    var li = el('li');
    if (x.statut) { li.appendChild(pastille(x.statut, x.statut_libelle)); li.appendChild(document.createTextNode(' ')); }
    li.appendChild(el('span', { 'class': 'ab120-quand', text: x.quand || x.date || 'sans date' }));
    if (avecDossier && x.dossier_libelle) { li.appendChild(el('span', { 'class': 'ab120-dos', text: ' ' + x.dossier_libelle })); }
    li.appendChild(document.createTextNode(' ' + (x.titre || x.texte || '')));
    if (x.source) { li.appendChild(document.createTextNode(' — ')); li.appendChild(source(x.source)); }
    return li;
  }
  function choixDossiers(nom, preselection, multiple) {
    var f = el('fieldset', { 'class': 'ab120-choix' }, [el('legend', { text: multiple ? 'Dossiers' : 'Dossier' })]);
    (ETAT.dossiers || []).forEach(function (d, i) {
      var id = 'ab120-' + nom + '-' + i;
      var input = el('input', { type: multiple ? 'checkbox' : 'radio', name: nom, value: d.id, id: id });
      if (preselection.indexOf(d.id) >= 0) { input.checked = true; }
      f.appendChild(el('label', { 'class': 'ab120-case', 'for': id }, [input, ' ' + d.libelle]));
    });
    if (!(ETAT.dossiers || []).length) { f.appendChild(el('p', { 'class': 'ab120-vide', text: 'Aucun dossier visible.' })); }
    return f;
  }
  function coches(form, nom) {
    return Array.prototype.slice.call(form.querySelectorAll('input[name="' + nom + '"]:checked')).map(function (x) { return x.value; });
  }
  function champDate(nom, libelle, valeur) {
    var id = 'ab120-' + nom;
    return el('p', { 'class': 'ab120-champ' }, [el('label', { 'for': id, text: libelle }), el('input', { type: 'date', id: id, name: nom, value: valeur || '', required: true })]);
  }
  function operations(nom, permises) {
    var f = el('fieldset', { 'class': 'ab120-choix' }, [el('legend', { text: 'Opérations permises au confrère (l’envoi n’est jamais délégué)' })]);
    (ETAT.operations || []).forEach(function (o) {
      var id = 'ab120-' + nom + '-' + o.id;
      var input = el('input', { type: 'checkbox', name: nom, value: o.id, id: id });
      if (o.id === 'consulter') { input.checked = true; input.disabled = true; }
      if (permises && permises.indexOf(o.id) < 0) { input.disabled = true; }
      f.appendChild(el('label', { 'class': 'ab120-case', 'for': id }, [input, ' ' + o.libelle]));
    });
    return f;
  }
  function choixConfrere(nom) {
    var id = 'ab120-' + nom;
    var s = el('select', { id: id, name: nom, required: true }, [el('option', { value: '', text: 'Choisir un confrère désigné…' })]);
    (ETAT.confreres || []).forEach(function (c) { s.appendChild(el('option', { value: c.compte, text: c.nom + ' (' + c.compte + ')' + (c.ordre_professionnel ? ' — ' + c.ordre_professionnel : '') })); });
    var p = el('p', { 'class': 'ab120-champ' }, [el('label', { 'for': id, text: 'Confrère' }), s]);
    if (!(ETAT.confreres || []).length) {
      p.appendChild(el('span', { 'class': 'ab120-de', text: ' Aucun confrère désigné : l’administrateur les désigne dans ' }));
      p.appendChild(lien('/parametres/droits#confreres-designes', 'Paramètres › Droits et accès'));
    }
    return p;
  }
  function plusJours(iso, n) { var d = new Date(iso + 'T12:00:00'); d.setDate(d.getDate() + n); return d.toISOString().slice(0, 10); }

  // ------------------------------------------------------------------ vue détaillée
  function vueDetaillee(dossier, horizon) {
    api('situation?' + q({ dossier: dossier || '', horizon: horizon || 14 })).then(function (r) {
      if (!r.ok) { refus(r); return; }
      var s = r.donnees;
      var choix = el('select', { id: 'ab120-horizon', 'aria-label': 'Horizon' });
      [7, 14, 30, 60].forEach(function (n) { var o = el('option', { value: String(n), text: n + ' jours' }); if (n === s.horizon) { o.selected = true; } choix.appendChild(o); });
      choix.addEventListener('change', function () { vueDetaillee(dossier, choix.value); });
      var noeuds = [el('p', { 'class': 'ab120-champ' }, [el('label', { 'for': 'ab120-horizon', text: 'Du ' + s.du + ' sur ' }), choix]),
        el('p', { 'class': 'ab120-de', text: 'Construite par le logiciel à partir de l’agenda, des échéances, des tâches, des engagements et des documents préparés (sans IA). Une date seulement proposée reste « À vérifier ».' })];
      s.rubriques.forEach(function (rb) {
        var ul = el('ul', { 'class': 'ab120-lignes' });
        rb.elements.forEach(function (x) {
          if (rb.cle === 'intervention') {
            ul.appendChild(el('li', {}, [lien(x.lien, x.libelle), el('span', { 'class': 'ab120-de', text: ' ' + x.motifs.join(', ') })]));
          } else { ul.appendChild(ligneElement(x, !dossier)); }
        });
        if (!rb.elements.length) { ul.appendChild(el('li', { 'class': 'ab120-vide', text: 'Rien à signaler.' })); }
        noeuds.push(el('section', { 'class': 'ab120-rubrique' }, [el('h3', {}, [el('span', { 'class': 'ab120-nombre', text: String(rb.nombre) }), ' ' + rb.titre]), ul]));
      });
      remplir(noeuds);
      dire('');
    });
  }

  // ------------------------------------------------------------------ préparer une synthèse
  function sectionFiche(f) {
    var bloc = el('article', { 'class': 'ab120-fiche' }, [el('h3', { text: f.dossier.libelle }), el('p', { 'class': 'ab120-de', text: f.construite_par })]);
    f.sections.forEach(function (s) {
      var ul = el('ul', { 'class': 'ab120-lignes' });
      s.lignes.forEach(function (l) {
        var li = el('li');
        if (l.statut) { li.appendChild(pastille(l.statut, l.statut_libelle)); li.appendChild(document.createTextNode(' ')); }
        li.appendChild(document.createTextNode(l.texte + ' — source : '));
        li.appendChild(source(l.source));
        ul.appendChild(li);
      });
      if (!s.lignes.length) { ul.appendChild(el('li', { 'class': 'ab120-vide', text: 'Rien d’inscrit.' })); }
      bloc.appendChild(el('section', { 'class': 'ab120-section' }, [el('h4', { text: s.titre }), ul]));
    });
    if (f.resume_ia) {
      bloc.appendChild(el('aside', { 'class': 'ab120-ia', 'aria-label': 'Résumé rédigé par l’IA' }, [
        el('p', { 'class': 'ab120-ia-tete', text: 'Résumé rédigé par l’IA — à vérifier' }), el('p', { text: f.resume_ia.texte }), el('p', { 'class': 'ab120-de', text: f.resume_ia.mention })]));
    }
    return bloc;
  }
  function blocDocuments(dossier, docs) {
    var ol = el('ol', { 'class': 'ab120-docs' });
    docs.forEach(function (d) {
      ol.appendChild(el('li', {}, [el('span', { 'class': 'ab120-cat', text: d.categorie_libelle }), ' ', lien(d.lien, d.titre),
        el('span', { 'class': 'ab120-de', text: ' ' + (d.date || 'sans date') + (d.version_remise ? ' — version remise' : '') + (d.note ? ' — ' + d.note : '') })]));
    });
    if (!docs.length) { ol.appendChild(el('li', { 'class': 'ab120-vide', text: 'Aucun document classé à transmettre.' })); }
    var noeuds = [el('h4', { text: 'Documents à transmettre (ordre de lecture)' }), ol];
    if (ETAT && ETAT.export_permis) {
      noeuds.push(el('p', {}, [el('a', { 'class': 'ax-btn ghost', href: prefix + '/api440/m56120/situation/export?' + q({ dossier: dossier }), download: true, text: 'Dossier de reprise (ZIP, sommaire et empreintes)' })]));
    }
    return el('section', { 'class': 'ab120-section' }, noeuds);
  }
  function afficherSyntheses(ids, absence) {
    dire('Chargement…');
    var noeuds = [];
    var suite = Promise.resolve();
    ids.forEach(function (id) {
      suite = suite.then(function () {
        return Promise.all([api('fiche?' + q({ dossier: id, absence: absence || '' })), api('documents?' + q({ dossier: id }))]).then(function (rs) {
          if (!rs[0].ok) { noeuds.push(el('p', { 'class': 'ab120-erreur', text: rs[0].donnees.message || 'Synthèse indisponible.' })); return; }
          var f = sectionFiche(rs[0].donnees);
          if (rs[1].ok) { f.appendChild(blocDocuments(id, rs[1].donnees.documents)); }
          noeuds.push(f);
        });
      });
    });
    return suite.then(function () { remplir(noeuds); dire(ids.length + ' synthèse(s) prête(s), construites sans IA.'); });
  }
  function synthese(dossier, ouvreur) {
    ouvrir('Préparer une synthèse', ouvreur);
    etat().then(function (r) {
      if (!r.ok) { refus(r); return; }
      if (dossier) { afficherSyntheses([dossier]); return; }
      var form = el('form', { 'class': 'ab120-form', novalidate: true }, [choixDossiers('ab120-syn', [], true), el('button', { type: 'submit', 'class': 'ax-btn', text: 'Afficher les synthèses' })]);
      form.addEventListener('submit', function (ev) {
        ev.preventDefault();
        var ids = coches(form, 'ab120-syn');
        if (!ids.length) { dire('Choisissez au moins un dossier.', true); return; }
        afficherSyntheses(ids.slice(0, 12));
      });
      remplir([el('p', { 'class': 'ab120-de', text: 'Fiche de reprise par dossier : situation, rôle du cabinet, décisions, prochaine action, personnes à contacter, points incertains ; chaque ligne ouvre sa source.' }), form]);
      dire('');
    });
  }

  // ------------------------------------------------------------------ organiser un relais
  function relais(dossier, ouvreur) {
    ouvrir('Organiser un relais', ouvreur);
    etat().then(function (r) {
      if (!r.ok) { refus(r); return; }
      var ouvert = (ETAT.absences || []).filter(function (x) { return x.etat !== 'terminee' && x.nature === 'relais'; })[0];
      if (ouvert) { vueRelais(ouvert, null, dossier); return; }
      formulaireRelais(dossier);
    });
  }
  function formulaireRelais(dossier) {
    var k = cle();
    var j = ETAT.aujourdhui;
    var marge = el('input', { type: 'number', id: 'ab120-marge', name: 'marge', min: '0', max: '30', value: String(ETAT.marge_defaut) });
    var form = el('form', { 'class': 'ab120-form', novalidate: true }, [
      el('p', { 'class': 'ab120-de', text: 'Période d’absence : le logiciel relève les audiences, échéances, engagements, travaux en cours, relances et envois différés de la période et d’une marge après le retour.' }),
      champDate('debut', 'Du', j), champDate('fin', 'Au', plusJours(j, 7)),
      el('p', { 'class': 'ab120-champ' }, [el('label', { 'for': 'ab120-marge', text: 'Marge après le retour (jours)' }), marge]),
      el('button', { type: 'submit', 'class': 'ax-btn', text: 'Relever les affaires de la période' })]);
    form.addEventListener('submit', function (ev) {
      ev.preventDefault();
      if (OCCUPE) { return; }
      OCCUPE = true; dire('Relevé en cours…');
      api('preparer', { nature: 'relais', debut: form.debut.value, fin: form.fin.value, marge: parseInt(marge.value || '0', 10), cle: k }).then(function (r) {
        OCCUPE = false;
        if (!r.ok) { refus(r); return; }
        vueRelais(r.donnees.absence, r.donnees.affaires, dossier);
      });
    });
    remplir([form]);
    dire('');
  }
  function vueRelais(rel, aff, dossierAjoute) {
    var suite = aff ? Promise.resolve({ ok: true, donnees: aff }) : api('affaires?' + q({ absence: rel.id }));
    suite.then(function (r) {
      if (!r.ok) { refus(r); return; }
      var a = r.donnees;
      var noeuds = [el('p', { 'class': 'ab120-resume', text: rel.nature_libelle + ' du ' + rel.debut + ' au ' + rel.fin + ' (marge ' + rel.marge + ' j) — ' + rel.etat_libelle })];
      // 1. affaires
      var ul = el('ul', { 'class': 'ab120-lignes' });
      a.items.forEach(function (x) {
        var li = ligneElement(x, true);
        li.insertBefore(el('span', { 'class': 'ab120-type', text: x.type_libelle + ' · ' }), li.querySelector('.ab120-quand'));
        ul.appendChild(li);
      });
      if (!a.items.length) { ul.appendChild(el('li', { 'class': 'ab120-vide', text: 'Aucune affaire relevée sur la période.' })); }
      Object.keys(a.sources || {}).forEach(function (s) { if (a.sources[s] === 'illisible') { ul.appendChild(el('li', { 'class': 'ab120-erreur', text: 'Source illisible : ' + s + ' (rien n’en est présumé).' })); } });
      noeuds.push(el('section', { 'class': 'ab120-section' }, [el('h3', { text: '1. Affaires nécessitant une intervention' }), ul]));
      // 2. dossiers, client informé, synthèses
      var choisis = rel.dossiers.map(function (d) { return d.id; });
      if (dossierAjoute && choisis.indexOf(dossierAjoute) < 0) { choisis.push(dossierAjoute); }
      var formD = el('form', { 'class': 'ab120-form', novalidate: true }, [choixDossiers('ab120-rel', choisis, true), el('button', { type: 'submit', 'class': 'ax-btn ghost', text: 'Enregistrer la sélection' })]);
      formD.addEventListener('submit', function (ev) {
        ev.preventDefault();
        api('dossiers', { absence: rel.id, revision: rel.revision, dossiers: coches(formD, 'ab120-rel') }).then(function (x) {
          if (!x.ok) { refus(x); return; }
          vueRelais(x.donnees.absence, null); dire('Sélection enregistrée.');
        });
      });
      var liste = el('ul', { 'class': 'ab120-liste' });
      rel.dossiers.forEach(function (d) {
        var id = 'ab120-inf-' + d.id;
        var c = el('input', { type: 'checkbox', id: id });
        c.checked = d.client_informe;
        c.addEventListener('change', function () {
          api('client_informe', { absence: rel.id, dossier: d.id, informe: c.checked }).then(function (x) { if (!x.ok) { refus(x); c.checked = !c.checked; } else { dire(c.checked ? 'Client informé : noté.' : 'Case décochée.'); } });
        });
        var li = el('li', {}, [el('strong', { text: d.libelle }), ' ', el('label', { 'class': 'ab120-case', 'for': id }, [c, ' Client informé']), ' ',
          bouton('Synthèse', 'ax-btn ghost', function () { afficherSyntheses([d.id], rel.id).then(function () { corps().prepend(bouton('← Retour au relais', 'ax-btn ghost', function () { vueRelais(rel, a); })); }); })]);
        if (!ETAT.ia_en_pause) {
          li.appendChild(bouton('Ajouter un résumé (IA)', 'ax-btn ghost', function () {
            dire('Résumé demandé à l’IA…');
            api('resume', { absence: rel.id, dossier: d.id }).then(function (x) { if (!x.ok) { refus(x); return; } remplir([bouton('← Retour au relais', 'ax-btn ghost', function () { vueRelais(rel, a); }), sectionFiche(x.donnees.fiche)]); dire('Résumé ajouté, marqué comme rédigé par l’IA.'); });
          }));
        }
        liste.appendChild(li);
      });
      noeuds.push(el('section', { 'class': 'ab120-section' }, [el('h3', { text: '2. Dossiers concernés et synthèses' }),
        el('p', { 'class': 'ab120-rappel', text: 'L’information du client et le respect du secret professionnel restent vos décisions : la case « client informé » est un rappel, elle ne bloque rien.' }),
        formD, liste, ETAT.ia_en_pause ? el('p', { 'class': 'ab120-de', text: 'IA en pause : les synthèses restent complètes, sans résumé.' }) : null]));
      // 3. délégation
      noeuds.push(sectionDelegation(rel, a));
      noeuds.push(el('p', {}, [bouton('Consulter les interventions réalisées', 'ax-btn ghost', function () { compteRendu(rel.id); })]));
      remplir(noeuds);
      dire('');
    });
  }
  function sectionDelegation(rel, a) {
    var k = cle();
    var choix = choixConfrere('ab120-conf');
    var form = el('form', { 'class': 'ab120-form', novalidate: true }, [choix, choixDossiers('ab120-dlg', rel.dossiers.map(function (d) { return d.id; }), true),
      operations('ab120-ops'), champDate('dlg_debut', 'Du', rel.debut), champDate('dlg_fin', 'Au', rel.fin),
      el('button', { type: 'submit', 'class': 'ax-btn', text: 'Déléguer ces dossiers' })]);
    var sel = choix.querySelector('select');
    sel.addEventListener('change', function () {
      var c = (ETAT.confreres || []).filter(function (x) { return x.compte === sel.value; })[0];
      form.querySelectorAll('input[name="ab120-ops"]').forEach(function (i) { i.disabled = i.value === 'consulter' || (c && c.operations.indexOf(i.value) < 0); if (i.disabled && i.value !== 'consulter') { i.checked = false; } });
    });
    form.addEventListener('submit', function (ev) {
      ev.preventDefault();
      if (OCCUPE) { return; }
      OCCUPE = true; dire('Délégation en cours…');
      api('deleguer', { absence: rel.id, confrere: sel.value, dossiers: coches(form, 'ab120-dlg'), operations: ['consulter'].concat(coches(form, 'ab120-ops')),
        debut: form.dlg_debut.value, fin: form.dlg_fin.value, cle: k }).then(function (r) {
        OCCUPE = false;
        if (!r.ok) { refus(r); return; }
        vueRelais(r.donnees.absence, a); dire('Délégation enregistrée : le confrère voit ces dossiers pendant la période, rien d’autre.');
      });
    });
    var liste = el('ul', { 'class': 'ab120-liste', 'aria-label': 'Délégations' });
    rel.delegations.forEach(function (d) {
      var li = el('li', {}, [el('strong', { text: d.confrere_nom }), ' — ' + d.dossiers.map(function (x) { return x.libelle; }).join(', ') + ' — du ' + d.debut + ' au ' + d.fin + ' — ',
        pastille(d.etat === 'active' ? 'confirmee' : 'prevue', d.etat_libelle), el('span', { 'class': 'ab120-de', text: ' ' + d.operations_libelles.join(', ') })]);
      if (d.revocable) {
        li.appendChild(bouton('Révoquer maintenant', 'ax-btn ghost', function () {
          api('revoquer', { delegation: d.id }).then(function (r) { if (!r.ok) { refus(r); return; } etat().then(function () { var x = ETAT.absences.filter(function (y) { return y.id === rel.id; })[0]; vueRelais(x || rel, a); dire('Délégation révoquée : plus aucun accès du confrère.'); }); });
        }));
      }
      liste.appendChild(li);
    });
    return el('section', { 'class': 'ab120-section' }, [el('h3', { text: '3. Délégation à un confrère désigné' }), liste, form]);
  }

  // ------------------------------------------------------------------ transmettre un dossier
  function transmettre(dossier, ouvreur) {
    ouvrir('Transmettre un dossier à un confrère', ouvreur);
    etat().then(function (r) {
      if (!r.ok) { refus(r); return; }
      var k1 = cle(), k2 = cle();
      var modes = el('fieldset', { 'class': 'ab120-choix' }, [el('legend', { text: 'Nature de la transmission' })]);
      ETAT.modes.forEach(function (m, i) {
        var input = el('input', { type: 'radio', name: 'ab120-mode', value: m.id, id: 'ab120-mode-' + m.id });
        if (i === 0) { input.checked = true; }
        modes.appendChild(el('label', { 'class': 'ab120-case', 'for': 'ab120-mode-' + m.id }, [input, ' ' + m.libelle]));
      });
      var choix = choixConfrere('ab120-tconf');
      var form = el('form', { 'class': 'ab120-form', novalidate: true }, [choixDossiers('ab120-tdos', dossier ? [dossier] : [], false), choix, modes,
        operations('ab120-tops'), champDate('t_debut', 'Du', ETAT.aujourdhui), champDate('t_fin', 'Au', plusJours(ETAT.aujourdhui, 30)),
        el('p', { 'class': 'ab120-rappel', text: 'Une transmission définitive reste une délégation limitée dans le temps (un an au plus) et révocable ; le dossier de reprise (ZIP) l’accompagne. L’information du client reste votre décision.' }),
        el('button', { type: 'submit', 'class': 'ax-btn', text: 'Transmettre le dossier' })]);
      form.addEventListener('submit', function (ev) {
        ev.preventDefault();
        if (OCCUPE) { return; }
        var d = coches(form, 'ab120-tdos')[0];
        var mode = coches(form, 'ab120-mode')[0];
        if (!d) { dire('Choisissez le dossier.', true); return; }
        OCCUPE = true; dire('Transmission en cours…');
        api('preparer', { nature: 'transmission', mode: mode, dossier: d, debut: form.t_debut.value, fin: form.t_fin.value, marge: 0, cle: k1 }).then(function (r) {
          if (!r.ok) { OCCUPE = false; refus(r); return null; }
          var rel = r.donnees.absence;
          return api('deleguer', { absence: rel.id, confrere: choix.querySelector('select').value, dossiers: [d], operations: ['consulter'].concat(coches(form, 'ab120-tops')),
            debut: form.t_debut.value, fin: form.t_fin.value, cle: k2 }).then(function (x) {
            OCCUPE = false;
            if (!x.ok) { refus(x); return; }
            var noeuds = [el('p', { 'class': 'ab120-resume', text: 'Dossier transmis : ' + x.donnees.absence.dossiers.map(function (y) { return y.libelle; }).join(', ') + ' — du ' + rel.debut + ' au ' + rel.fin + ' (' + rel.mode_libelle + ').' })];
            noeuds.push(sectionDelegation(x.donnees.absence, null));
            if (ETAT.export_permis) { noeuds.push(el('p', {}, [el('a', { 'class': 'ax-btn', href: prefix + '/api440/m56120/situation/export?' + q({ dossier: d, absence: rel.id }), download: true, text: 'Dossier de reprise (ZIP)' })])); }
            remplir(noeuds); dire('Transmission enregistrée et consignée.');
          });
        });
      });
      remplir([form]);
      dire('');
    });
  }

  // ------------------------------------------------------------------ interventions réalisées
  function interventions(ouvreur, absence) {
    ouvrir('Consulter les interventions réalisées', ouvreur);
    etat().then(function (r) {
      if (!r.ok) { refus(r); return; }
      if (absence) { compteRendu(absence); return; }
      var ul = el('ul', { 'class': 'ab120-liste' });
      (ETAT.absences || []).forEach(function (x) {
        ul.appendChild(el('li', {}, [bouton(x.nature_libelle + ' du ' + x.debut + ' au ' + x.fin + ' — ' + x.etat_libelle, 'ax-btn ghost', function () { compteRendu(x.id); })]));
      });
      if (!(ETAT.absences || []).length) { ul.appendChild(el('li', { 'class': 'ab120-vide', text: 'Aucun relais ni transmission pour l’instant.' })); }
      remplir([ul]);
      dire('');
    });
  }
  function liste(titre, elements, rendu) {
    var ul = el('ul', { 'class': 'ab120-lignes' });
    elements.forEach(function (x) { ul.appendChild(rendu(x)); });
    if (!elements.length) { ul.appendChild(el('li', { 'class': 'ab120-vide', text: 'Rien.' })); }
    return el('section', { 'class': 'ab120-section' }, [el('h4', { text: titre + ' (' + elements.length + ')' }), ul]);
  }
  function compteRendu(id) {
    dire('Chargement…');
    api('compte_rendu?' + q({ absence: id })).then(function (r) {
      if (!r.ok) { refus(r); return; }
      var c = r.donnees, rel = c.absence;
      var noeuds = [el('p', { 'class': 'ab120-resume', text: rel.nature_libelle + ' du ' + rel.debut + ' au ' + rel.fin + ' — ' + rel.etat_libelle + ' — confrère(s) : ' + (c.confreres.join(', ') || 'aucun') + ' — ' + c.consultations + ' consultation(s) consignée(s)' })];
      noeuds.push(liste('Dossiers suivis', c.dossiers_suivis, function (x) {
        return el('li', {}, [lien('/dossier?id=' + encodeURIComponent(x.id), x.libelle), el('span', { 'class': 'ab120-de', text: ' — ' + x.interventions + ' intervention(s), ' + x.consultations +
          ' consultation(s)' + (x.confreres.length ? ' — ' + x.confreres.join(', ') : '') + (x.client_informe ? ' — client informé le ' + String(x.client_informe_le).slice(0, 10) : ' — client informé : non coché') })]);
      }));
      noeuds.push(liste('Accès accordés', c.acces_accordes, function (d) {
        return el('li', {}, [el('strong', { text: d.confrere_nom }), d.ordre_professionnel ? ' (' + d.ordre_professionnel + ')' : '',
          ' — ' + d.dossiers.map(function (x) { return x.libelle; }).join(', ') + ' — du ' + d.debut + ' au ' + d.fin + ' — ' + d.operations_libelles.join(', ') + ' — ',
          pastille(d.etat === 'active' ? 'confirmee' : 'prevue', d.etat_libelle), d.revoquee_le ? el('span', { 'class': 'ab120-de', text: ' (fin le ' + d.revoquee_le.slice(0, 16).replace('T', ' ') + (d.motif ? ', ' + d.motif : '') + ')' }) : null]);
      }));
      noeuds.push(liste('Documents transmis (dossiers de reprise exportés)', c.documents_transmis, function (x) {
        return el('li', { text: x.at.replace('T', ' ').slice(0, 16) + ' — ' + x.dossier + ' — ' + (x.detail.nom || 'ZIP') + ' — ' + (x.detail.inclus || 0) + ' document(s) — SHA-256 ' + String(x.detail.sha256 || '').slice(0, 16) + '…' });
      }));
      var form = el('form', { 'class': 'ab120-form', novalidate: true });
      var ul = el('ul', { 'class': 'ab120-lignes' });
      c.interventions.forEach(function (x) {
        var idc = 'ab120-v-' + x.id;
        var box = el('input', { type: 'checkbox', name: 'ab120-v', value: String(x.id), id: idc });
        if (x.verifie_le) { box.checked = true; box.disabled = true; }
        ul.appendChild(el('li', {}, [el('label', { 'class': 'ab120-case', 'for': idc }, [box, ' ' + x.at.replace('T', ' ').slice(0, 16) + ' — ' + x.compte + ' — ' + x.methode + ' ' + x.chemin + (x.dossier ? ' (' + x.dossier + ')' : '')]),
          x.verifie_le ? pastille('confirmee', 'Vérifiée') : pastille('a_verifier', 'À vérifier')]));
      });
      if (!c.interventions.length) { ul.appendChild(el('li', { 'class': 'ab120-vide', text: 'Aucune action du confrère.' })); }
      form.appendChild(ul);
      if (c.a_verifier) { form.appendChild(el('button', { type: 'submit', 'class': 'ax-btn ghost', text: 'Marquer comme vérifiées' })); }
      form.addEventListener('submit', function (ev) {
        ev.preventDefault();
        api('verifier', { absence: rel.id, ids: coches(form, 'ab120-v') }).then(function (x) { if (!x.ok) { refus(x); return; } compteRendu(id); });
      });
      noeuds.push(el('section', { 'class': 'ab120-section' }, [el('h4', { text: 'Interventions réalisées (' + c.interventions.length + ')' }), form]));
      noeuds.push(liste('Documents déposés', c.documents_deposes, function (x) { return el('li', {}, [x.le.slice(0, 10) + ' — ' + x.titre + (x.empreinte ? ' — SHA-256 ' + x.empreinte.slice(0, 16) + '…' : '') + ' — ', source(x.source)]); }));
      noeuds.push(liste('Tâches créées', c.taches_creees, function (x) { return el('li', {}, [x.titre + ' — ' + (x.echeance || 'sans date') + ' — ', source(x.source)]); }));
      noeuds.push(liste('Remises préparées', c.remises, function (x) { return el('li', {}, [x.le.slice(0, 10) + ' — ' + x.etat + ' — ', source(x.source)]); }));
      noeuds.push(liste('Nouvelles échéances', c.nouvelles_echeances, function (x) { return el('li', {}, [pastille(x.statut, x.statut_libelle), ' ' + x.date + ' — ' + x.libelle + ' — ', source(x.source)]); }));
      noeuds.push(liste('Nouvelles décisions', c.nouvelles_decisions, function (x) { return el('li', {}, [x.le.slice(0, 10) + ' — ' + x.texte + ' — ', source(x.source)]); }));
      noeuds.push(liste('Actions restantes (30 jours)', c.actions_restantes, function (x) { return ligneElement(x, true); }));
      var j = el('details', { 'class': 'ab120-journal' }, [el('summary', { text: 'Journal complet (' + c.journal.length + ' lignes)' })]);
      var ol = el('ol');
      c.journal.forEach(function (x) { ol.appendChild(el('li', { text: x.at.replace('T', ' ').slice(0, 16) + ' — ' + x.compte + ' — ' + x.action_libelle + (x.chemin ? ' — ' + x.methode + ' ' + x.chemin : '') + (x.dossier ? ' — ' + x.dossier : '') })); });
      j.appendChild(ol);
      noeuds.push(j);
      if (rel.etat !== 'terminee') {
        noeuds.push(el('p', {}, [bouton('Clore et reprendre les droits', 'ax-btn', function () {
          if (!root.confirm('Clore et reprendre les droits ? Les délégations encore actives prennent fin immédiatement ; l’historique est conservé.')) { return; }
          api('clore', { absence: rel.id }).then(function (x) { if (!x.ok) { refus(x); return; } compteRendu(id); dire('Clos : droits repris, rien n’a été supprimé.'); });
        })]));
      }
      remplir(noeuds);
      dire('Compte rendu construit sans IA.');
    });
  }

  // ------------------------------------------------------------------ branchements
  function brancher() {
    document.addEventListener('click', function (ev) {
      var b = ev.target.closest('[data-ab120-action],[data-ab120-fiche],[data-ab120-compte-rendu],[data-ab120-fermer],[data-ab120-retirer]');
      if (!b) { return; }
      if (b.hasAttribute('data-ab120-fermer')) { fermer(); return; }
      if (b.hasAttribute('data-ab120-retirer')) {
        if (!root.confirm('Retirer la désignation de ce confrère ? Ses délégations actives sont révoquées immédiatement.')) { return; }
        api('confrere/retirer', { compte: b.getAttribute('data-ab120-retirer') }).then(function (r) { if (r.ok) { root.location.reload(); } else { root.alert(r.donnees.message || 'Action impossible.'); } });
        return;
      }
      ev.preventDefault();
      var dossier = b.getAttribute('data-dossier') || '';
      if (b.hasAttribute('data-ab120-fiche')) { synthese(b.getAttribute('data-ab120-fiche'), b); return; }
      if (b.hasAttribute('data-ab120-compte-rendu')) { interventions(b, b.getAttribute('data-ab120-compte-rendu')); return; }
      var action = b.getAttribute('data-ab120-action');
      if (action === 'detail') { if (ouvrir(dossier ? 'Situation du dossier' : 'Situation du cabinet', b)) { vueDetaillee(dossier, 14); } }
      else if (action === 'synthese') { synthese(dossier, b); }
      else if (action === 'relais') { relais(dossier, b); }
      else if (action === 'transmettre') { transmettre(dossier, b); }
      else if (action === 'interventions') { interventions(b); }
    });
    document.addEventListener('close', function (ev) {
      if (ev.target && ev.target.matches && ev.target.matches('[data-ab120-dialogue]') && OUVREUR && OUVREUR.focus) { OUVREUR.focus(); }
    }, true);
    var designer = document.querySelector('[data-ab120-designer]');
    if (designer) {
      designer.addEventListener('submit', function (ev) {
        ev.preventDefault();
        var statut = designer.querySelector('[data-ab120-statut]');
        var ops = Array.prototype.slice.call(designer.querySelectorAll('input[name="operations"]:checked')).map(function (x) { return x.value; });
        api('confrere/designer', { compte: designer.compte.value, ordre_professionnel: designer.ordre_professionnel ? designer.ordre_professionnel.value : '', operations: ['consulter'].concat(ops.filter(function (o) { return o !== 'consulter'; })) }).then(function (r) {
          if (r.ok) { statut.textContent = 'Confrère désigné.'; root.location.reload(); } else { statut.textContent = r.donnees.message || 'Action impossible.'; statut.setAttribute('data-erreur', ''); }
        });
      });
    }
  }
  root.axiorhubSituation120 = { vueDetaillee: vueDetaillee, synthese: synthese, relais: relais, transmettre: transmettre, interventions: interventions };
  if (document.readyState === 'loading') { document.addEventListener('DOMContentLoaded', brancher); } else { brancher(); }
})(window);
