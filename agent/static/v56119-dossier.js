/* AxiorHub 5.6.119 (C8.2 et C8.3) — fiche du dossier, menu « … » :
   - Exporter › « Carte mentale (Freeplane) » [data-v56119-carte] : POST /api440/m56119/carte/exporter (fichier écrit dans le dossier), puis lien
     « Télécharger une copie » ;
   - Outils › « Impôt latent par enveloppe » [data-v56119-impot] : fenêtre de saisie des enveloppes, calcul par le serveur (POST
     /api440/m56119/impot/calculer, aucune écriture), détail ligne par ligne avec l'article appliqué, export Word ou tableur enregistré dans le
     dossier (POST /api440/m56119/impot/exporter). Estimation indicative : l'avertissement est toujours affiché.
   Aucun HTML venant du serveur : tout passe par textContent. */
(function (root) {
  'use strict';
  if (root.axiorhubDossier56119) { return; }
  root.axiorhubDossier56119 = true;
  var document = root.document;
  function meta(n) { var m = document.querySelector('meta[name="' + n + '"]'); return m ? m.getAttribute('content') : ''; }
  function config() { try { return JSON.parse((document.querySelector('#ws-ai-config') || {}).textContent || '{}'); } catch (e) { return {}; } }
  var cfg = config();
  var prefix = cfg.prefix || meta('axiorhub-prefix') || '', csrf = cfg.csrf || meta('axiorhub-csrf') || '';
  var TYPES = { cto: 'Compte-titres ordinaire', pea: 'Plan d’épargne en actions (PEA)', assurance_vie: 'Assurance-vie', per: 'Plan d’épargne retraite (PER)' };
  var OPTIONS = { forfaitaire: 'Prélèvement forfaitaire', bareme: 'Barème de l’impôt sur le revenu' };
  var SITUATIONS = { '': '—', seul: 'Personne seule', couple: 'Couple soumis à imposition commune' };
  var compteur = 0;

  function el(tag, attrs, enfants) {
    var x = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      var v = attrs[k];
      if (k === 'text') { x.textContent = v; } else if (v !== null && v !== undefined && v !== false) { x.setAttribute(k, v === true ? '' : v); }
    });
    (enfants || []).forEach(function (c) { if (c) { x.appendChild(typeof c === 'string' ? document.createTextNode(c) : c); } });
    return x;
  }
  function api(chemin, corps) {
    var opts = { method: corps === undefined ? 'GET' : 'POST', credentials: 'same-origin', headers: {} };
    if (corps !== undefined) { opts.headers = { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }; opts.body = JSON.stringify(corps); }
    return fetch(prefix + '/api440/m56119/' + chemin, opts).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (d) { return { ok: r.ok, statut: r.status, donnees: d || {} }; });
    }, function () { return { ok: false, statut: 0, donnees: { message: 'Connexion au serveur interrompue : réessayez.' } }; });
  }
  function lienSur(url) { return /^\/[^\s"<>]*$/.test(String(url || '')) ? url : ''; }
  function jourFr(iso) { var m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(iso || '')); return m ? m[3] + '/' + m[2] + '/' + m[1] : ''; }
  function euros(v) {
    var n = Number(v || 0);
    return n.toLocaleString('fr-FR', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + ' €';
  }
  function taux(v) { return v === '' ? '' : String(v).replace('.', ',') + ' %'; }
  function aujourdhui() { var d = new Date(); return d.getFullYear() + '-' + ('0' + (d.getMonth() + 1)).slice(-2) + '-' + ('0' + d.getDate()).slice(-2); }

  function fenetre(titre, classe) {
    var dlg = el('dialog', { 'class': 'd119-fenetre ' + (classe || ''), 'aria-labelledby': 'd119-t' + (++compteur) });
    var fermer = el('button', { type: 'button', 'class': 'ax-btn ghost d119-fermer', 'aria-label': 'Fermer', text: '×' });
    fermer.addEventListener('click', function () { dlg.close(); });
    dlg.addEventListener('close', function () { dlg.remove(); });
    dlg.appendChild(el('header', { 'class': 'd119-tete' }, [el('h2', { id: 'd119-t' + compteur, text: titre }), fermer]));
    var corps = el('div', { 'class': 'd119-corps' });
    dlg.appendChild(corps);
    document.body.appendChild(dlg);
    if (dlg.showModal) { dlg.showModal(); } else { dlg.setAttribute('open', ''); }
    return { dlg: dlg, corps: corps };
  }
  function fermerMenu(bouton) { var d = bouton.closest('details'); if (d) { d.removeAttribute('open'); } }

  // ------------------------------------------------------------------ carte mentale
  function carte(bouton) {
    fermerMenu(bouton);
    var dossier = bouton.getAttribute('data-v56119-carte');
    var f = fenetre('Carte mentale (Freeplane)', 'd119-carte');
    var etat = el('p', { role: 'status', 'aria-live': 'polite', text: 'Préparation de la carte mentale…' });
    f.corps.appendChild(el('p', { 'class': 'ax-muted', text: 'Structure du dossier : parties, pièces (numéro et intitulé), échéances, actes et livrables, notes. Aucun contenu de pièce n’y figure.' }));
    f.corps.appendChild(etat);
    api('carte/exporter', { dossier: dossier }).then(function (r) {
      if (!r.ok) { etat.textContent = r.donnees.message || 'Carte mentale non enregistrée.'; return; }
      etat.textContent = r.donnees.message || 'Carte mentale enregistrée dans le dossier.';
      var b = r.donnees.branches || {};
      f.corps.appendChild(el('ul', { 'class': 'd119-branches' }, Object.keys(b).map(function (k) { return el('li', { text: k + ' : ' + b[k] }); })));
      var lien = lienSur(r.donnees.telechargement);
      if (lien && r.donnees.peut_telecharger) {
        f.corps.appendChild(el('p', {}, [el('a', { 'class': 'ax-btn', href: lien, download: r.donnees.nom || 'carte-mentale.mm', 'data-d119-copie': true, text: 'Télécharger une copie' })]));
      }
    });
  }

  // ------------------------------------------------------------------ impôt latent
  function champ(libelle, controle, aide) {
    var id = 'd119-c' + (++compteur);
    controle.id = id;
    return el('div', { 'class': 'd119-champ' }, [el('label', { 'for': id, text: libelle }), controle, aide ? el('small', { 'class': 'ax-muted', text: aide }) : null]);
  }
  function choix(nom, valeurs, defaut) {
    var s = el('select', { name: nom });
    Object.keys(valeurs).forEach(function (k) { s.appendChild(el('option', { value: k, selected: k === defaut ? true : null, text: valeurs[k] })); });
    return s;
  }
  function enveloppe(liste) {
    var n = liste.children.length + 1;
    var bloc = el('fieldset', { 'class': 'd119-enveloppe', 'data-d119-enveloppe': true });
    bloc.appendChild(el('legend', { text: 'Enveloppe ' + n }));
    var type = choix('type', TYPES, 'cto');
    var tmi = el('select', { name: 'tmi' });
    ['', '0', '11', '30', '41', '45'].forEach(function (t) { tmi.appendChild(el('option', { value: t, text: t === '' ? '—' : t + ' %' })); });
    var grille = el('div', { 'class': 'd119-grille' }, [
      champ('Type', type),
      champ('Libellé', el('input', { name: 'libelle', type: 'text', maxlength: '120', placeholder: 'Ex. : contrat KERVILAC' })),
      champ('Date d’ouverture', el('input', { name: 'ouverture', type: 'date', required: true })),
      champ('Total des versements (€)', el('input', { name: 'versements', type: 'text', inputmode: 'decimal', required: true, placeholder: '10 000,00' })),
      champ('Valeur à la date utile (€)', el('input', { name: 'valeur', type: 'text', inputmode: 'decimal', required: true, placeholder: '12 500,00' })),
      champ('Option fiscale', choix('option', OPTIONS, 'forfaitaire')),
      champ('Taux marginal d’imposition', tmi, 'Requis pour le barème et pour un PER.'),
      champ('Situation du foyer', choix('situation', SITUATIONS, ''), 'Requise pour une assurance-vie de huit ans ou plus.')
    ]);
    bloc.appendChild(grille);
    var av = el('div', { 'class': 'd119-grille d119-av', 'data-d119-pour': 'assurance_vie', hidden: true }, [
      champ('Primes versées jusqu’au 26/09/2017 (€)', el('input', { name: 'versements_avant_2017', type: 'text', inputmode: 'decimal' })),
      champ('Produits attachés à ces primes (€)', el('input', { name: 'produits_avant_2017', type: 'text', inputmode: 'decimal' }), 'Relevé de l’assureur ; requis si les deux périodes de primes existent.'),
      champ('Primes depuis le 27/09/2017, tous contrats (€)', el('input', { name: 'primes_apres_2017_tous_contrats', type: 'text', inputmode: 'decimal' }), 'Pour le seuil de 150 000 € ; vide : ce contrat seul.'),
      champ('Primes jusqu’au 26/09/2017, tous contrats (€)', el('input', { name: 'primes_avant_2017_tous_contrats', type: 'text', inputmode: 'decimal' })),
      champ('Produits déjà soumis aux prélèvements sociaux (€)', el('input', { name: 'produits_deja_soumis_ps', type: 'text', inputmode: 'decimal' }), 'Fonds en euros, prélevés chaque année.')
    ]);
    var per = el('div', { 'class': 'd119-per', 'data-d119-pour': 'per', hidden: true }, [
      el('label', {}, [el('input', { type: 'checkbox', name: 'versements_deduits' }), ' Versements volontaires déduits du revenu imposable (sortie en capital à l’échéance)'])
    ]);
    bloc.appendChild(av);
    bloc.appendChild(per);
    var retirer = el('button', { type: 'button', 'class': 'ax-btn ghost d119-retirer', text: 'Retirer cette enveloppe' });
    retirer.addEventListener('click', function () { if (liste.children.length > 1) { bloc.remove(); } });
    bloc.appendChild(retirer);
    type.addEventListener('change', function () {
      av.hidden = type.value !== 'assurance_vie';
      per.hidden = type.value !== 'per';
    });
    liste.appendChild(bloc);
  }
  function lireEnveloppes(liste) {
    var out = [];
    liste.querySelectorAll('[data-d119-enveloppe]').forEach(function (b) {
      var e = {};
      b.querySelectorAll('input, select').forEach(function (c) {
        if (!c.name) { return; }
        if (c.type === 'checkbox') { e[c.name] = c.checked ? 'oui' : 'non'; return; }
        if (c.closest('[hidden]') && c.value === '') { return; }
        e[c.name] = c.value;
      });
      out.push(e);
    });
    return out;
  }
  function resultat(zone, d) {
    zone.textContent = '';
    zone.appendChild(el('p', { 'class': 'd119-avertissement', role: 'note', text: d.avertissement }));
    (d.enveloppes || []).forEach(function (r) {
      var art = el('section', { 'class': 'd119-env', 'data-d119-resultat': r.type });
      art.appendChild(el('h3', { text: r.libelle + ' — ' + r.type_libelle }));
      art.appendChild(el('p', { 'class': 'ax-muted', text: 'Ouverture le ' + jourFr(r.ouverture) + ' (' + r.anciennete_annees + ' an' + (r.anciennete_annees > 1 ? 's' : '') + ') · ' +
        r.option_libelle + ' · versements ' + euros(r.versements) + ' · valeur ' + euros(r.valeur) + ' · plus-value ou produits ' + euros(r.plus_value) }));
      var table = el('table', { 'class': 'd119-table' });
      table.appendChild(el('thead', {}, [el('tr', {}, ['Élément', 'Base', 'Taux', 'Montant', 'Article appliqué'].map(function (t) { return el('th', { scope: 'col', text: t }); }))]));
      var corps = el('tbody');
      (r.lignes || []).forEach(function (x) {
        corps.appendChild(el('tr', { 'class': 'd119-' + x.nature }, [el('td', { text: x.libelle }), el('td', { text: x.base === '' ? '' : euros(x.base) }),
          el('td', { text: taux(x.taux) }), el('td', { text: x.nature === 'info' ? '—' : euros(x.montant) }), el('td', { 'class': 'd119-articles', text: x.articles.join(' ; ') })]));
      });
      corps.appendChild(el('tr', { 'class': 'd119-total' }, [el('th', { scope: 'row', text: 'Total de l’enveloppe' }), el('td'), el('td'), el('td', { text: euros(r.total) }), el('td')]));
      table.appendChild(corps);
      art.appendChild(el('div', { 'class': 'd119-defile' }, [table]));
      art.appendChild(el('ul', { 'class': 'd119-hypotheses' }, (r.hypotheses || []).map(function (h) { return el('li', { text: 'Hypothèse : ' + h }); })));
      zone.appendChild(art);
    });
    var t = d.total || {};
    zone.appendChild(el('p', { 'class': 'd119-grand-total', 'data-d119-total': t.total, text: 'Impôt latent estimé : ' + euros(t.total) + ' (impôt sur le revenu ' +
      euros(t.impot_revenu) + ' ; prélèvements sociaux ' + euros(t.prelevements_sociaux) + ') — date utile ' + jourFr(d.date_utile) + ', textes relus le ' + jourFr(d.verifie_le) + '.' }));
  }
  function impot(bouton) {
    fermerMenu(bouton);
    var dossier = bouton.getAttribute('data-v56119-impot');
    var f = fenetre('Impôt latent par enveloppe', 'd119-impot');
    var bareme = el('p', { 'class': 'ax-muted', 'data-d119-bareme': true, text: 'Lecture du barème…' });
    f.corps.appendChild(el('p', { 'class': 'd119-avertissement', text: 'Estimation indicative calculée par le code à partir des textes en vigueur ; à vérifier par l’avocat. Ce n’est pas un conseil fiscal.' }));
    f.corps.appendChild(bareme);
    var form = el('form', { 'class': 'd119-form', novalidate: true });
    var du = el('input', { name: 'date_utile', type: 'date', value: aujourdhui() });
    form.appendChild(champ('Date utile (liquidation supposée)', du));
    var liste = el('div', { 'class': 'd119-enveloppes' });
    form.appendChild(liste);
    enveloppe(liste);
    var ajouter = el('button', { type: 'button', 'class': 'ax-btn ghost', text: 'Ajouter une enveloppe' });
    ajouter.addEventListener('click', function () { if (liste.children.length < 20) { enveloppe(liste); } });
    form.appendChild(el('p', { 'class': 'd119-actions' }, [ajouter, el('button', { type: 'submit', 'class': 'ax-btn', text: 'Calculer' })]));
    var etat = el('p', { role: 'status', 'aria-live': 'polite', 'class': 'd119-etat' });
    var zone = el('div', { 'class': 'd119-resultats' });
    var exports = el('p', { 'class': 'd119-actions', hidden: true });
    f.corps.appendChild(form);
    f.corps.appendChild(etat);
    f.corps.appendChild(zone);
    f.corps.appendChild(exports);
    api('impot/bareme').then(function (r) {
      if (!r.ok) { bareme.textContent = r.donnees.message || ''; return; }
      bareme.textContent = 'Textes relus le ' + jourFr(r.donnees.verifie_le) + ' ; taux valables pour une date utile du ' + jourFr(r.donnees.valable_du) + ' au ' + jourFr(r.donnees.valable_au) + '.';
      if (r.donnees.perime) { bareme.textContent += ' ' + r.donnees.message; bareme.classList.add('d119-perime'); }
    });
    var dernier = null;
    function corps(extra) {
      var c = { dossier: dossier, date_utile: du.value, enveloppes: lireEnveloppes(liste) };
      Object.keys(extra || {}).forEach(function (k) { c[k] = extra[k]; });
      return c;
    }
    form.addEventListener('submit', function (ev) {
      ev.preventDefault();
      etat.textContent = 'Calcul en cours…';
      exports.hidden = true;
      api('impot/calculer', corps()).then(function (r) {
        if (!r.ok || r.donnees.refus) { etat.textContent = r.donnees.message || 'Calcul refusé.'; zone.textContent = ''; dernier = null; return; }
        etat.textContent = 'Calcul terminé : détail ligne par ligne ci-dessous.';
        dernier = r.donnees;
        resultat(zone, r.donnees);
        exports.hidden = false;
      });
    });
    function exporter(format, libelle) {
      var b = el('button', { type: 'button', 'class': 'ax-btn ghost', 'data-d119-export': format, text: libelle });
      b.addEventListener('click', function () {
        if (!dernier) { return; }
        b.disabled = true;
        etat.textContent = 'Enregistrement dans le dossier…';
        api('impot/exporter', corps({ format: format })).then(function (r) {
          b.disabled = false;
          if (!r.ok) { etat.textContent = r.donnees.message || 'Export refusé.'; return; }
          etat.textContent = r.donnees.message || 'Estimation enregistrée dans le dossier.';
          var lien = lienSur(r.donnees.telechargement);
          if (lien && r.donnees.peut_telecharger) {
            exports.appendChild(el('a', { 'class': 'ax-btn', href: lien, download: r.donnees.nom || '', 'data-d119-copie': format, text: 'Télécharger une copie (' + libelle.replace('Exporter en ', '') + ')' }));
          }
        });
      });
      return b;
    }
    exports.appendChild(exporter('word', 'Exporter en Word'));
    exports.appendChild(exporter('tableur', 'Exporter en tableur'));
  }

  document.addEventListener('click', function (ev) {
    var b = ev.target && ev.target.closest ? ev.target.closest('[data-v56119-carte], [data-v56119-impot]') : null;
    if (!b) { return; }
    ev.preventDefault();
    if (b.hasAttribute('data-v56119-carte')) { carte(b); } else { impot(b); }
  });
})(window);
