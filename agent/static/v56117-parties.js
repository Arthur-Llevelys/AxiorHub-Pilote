/* AxiorHub 5.6.117 (lot A, A2) — fenêtre « Vérifier les parties ».
   Ouverte par « Vérifier les parties » (Synthèse, onglet Parties) et « Vérifier » (une ligne : cette partie présélectionnée) : boutons
   [data-v117-parties] (identifiant du dossier) et [data-v117-partie] (identifiant de la partie). Parties, SIREN, rôles, versions et droits
   sont relus par le serveur (/api440/m56117/parties/…) ; le navigateur n'envoie que les identifiants, les sources, les options, l'accord et
   une clé d'idempotence. Aucun HTML venant du serveur n'est injecté : tout passe par textContent ; seuls les liens du BODACC
   (https://www.bodacc.fr/) sont rendus cliquables. Fermer garde l'écran et le défilement ; après une modification, la page est rechargée
   à la même position. Logique de calcul exportée pour les essais (Node). */
(function (root) {
  'use strict';

  /* Crédits Infogreffe estimés : un crédit par SIREN distinct des parties retenues, seulement en production. */
  function creditsEstimes(parties, choisies, sources, mode, parSiren) {
    if (sources.indexOf('infogreffe') < 0 || mode !== 'production') { return 0; }
    var vus = {};
    (parties || []).forEach(function (p) {
      if (choisies.indexOf(p.id) >= 0 && p.siren) { vus[String(p.siren).replace(/\s/g, '')] = true; }
    });
    return Object.keys(vus).length * (parSiren || 1);
  }
  function lienBodacc(url) { return /^https:\/\/www\.bodacc\.fr\//.test(String(url || '')) ? String(url) : ''; }
  var logique = { creditsEstimes: creditsEstimes, lienBodacc: lienBodacc };
  if (typeof module !== 'undefined' && module.exports) { module.exports = logique; return; }
  if (root.ax117Parties) { return; }
  root.ax117Parties = logique;

  var document = root.document;
  function meta(n) { var m = document.querySelector('meta[name="' + n + '"]'); return m ? m.getAttribute('content') : ''; }
  var prefix = meta('axiorhub-prefix'), csrf = meta('axiorhub-csrf');

  function el(tag, attrs, enfants) {
    var n = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      if (k === 'text') { n.textContent = attrs[k]; } else if (attrs[k] !== null && attrs[k] !== undefined && attrs[k] !== false) { n.setAttribute(k, attrs[k] === true ? '' : attrs[k]); }
    });
    (enfants || []).forEach(function (x) { if (x) { n.appendChild(typeof x === 'string' ? document.createTextNode(x) : x); } });
    return n;
  }
  function cle() {
    var a = new Uint8Array(12);
    (root.crypto || root.msCrypto).getRandomValues(a);
    return 'v117-' + Array.prototype.map.call(a, function (b) { return ('0' + b.toString(16)).slice(-2); }).join('');
  }
  function api(route, corps) {
    var opts = corps === undefined ? { credentials: 'same-origin', cache: 'no-store', headers: { Accept: 'application/json' } } : {
      method: 'POST', credentials: 'same-origin', cache: 'no-store',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf, Accept: 'application/json' }, body: JSON.stringify(corps) };
    return fetch(prefix + '/api440/m56117/parties/' + route, opts).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (d) { return { ok: r.ok, statut: r.status, donnees: d || {} }; });
    }, function () { return { ok: false, statut: 0, donnees: { message: 'Connexion au serveur impossible : réessayez.' } }; });
  }
  function jour(iso) {
    if (!iso) { return ''; }
    var d = new Date(iso);
    return isNaN(d.getTime()) ? String(iso).slice(0, 10) : d.toLocaleDateString('fr-FR') + ' ' + d.toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' });
  }

  var etat = null;   // { dialog, dossier, donnees, choisies, modifie, suivi, retour }

  function fermer() {
    if (!etat) { return; }
    var e = etat;
    etat = null;
    if (e.suivi) { root.clearTimeout(e.suivi); }
    if (e.dialog.open) { e.dialog.close(); }
    e.dialog.remove();
    if (e.modifie) {
      try { root.sessionStorage.setItem('v117-defilement', String(root.scrollY || 0)); } catch (ex) { /* stockage indisponible */ }
      root.location.reload();
      return;
    }
    if (e.retour && e.retour.focus) { e.retour.focus(); }
  }

  function statut(texte) { if (etat) { etat.statut.textContent = texte || ''; } }

  function sourcesChoisies() {
    return Array.prototype.slice.call(etat.dialog.querySelectorAll('input[name="v117-source"]:checked')).map(function (x) { return x.value; });
  }
  function partiesChoisies() {
    return Array.prototype.slice.call(etat.dialog.querySelectorAll('input[name="v117-partie"]:checked')).map(function (x) { return x.value; });
  }
  function majCredits() {
    var d = etat.donnees, n = creditsEstimes(d.parties, partiesChoisies(), sourcesChoisies(), (d.sources.infogreffe || {}).mode, d.credits_par_siren);
    var connu = d.credits_connus ? ' Solde connu : ' + d.credits_connus.credits + ' (lu le ' + jour(d.credits_connus.le) + ').' : '';
    etat.credits.textContent = (n ? 'Crédits Infogreffe estimés : ' + n + '.' : 'Aucun crédit consommé : sources gratuites ou mode Test.') + connu;
    etat.accordTexte.textContent = n ? 'J’accepte les lectures affichées, dont ' + n + ' crédit(s) Infogreffe.' : 'J’accepte les lectures affichées pour ce lot.';
  }

  function ligneSiren(p, zone) {
    var champ = el('input', { type: 'text', inputmode: 'numeric', maxlength: '11', 'aria-label': 'SIREN de ' + p.nom, placeholder: '9 chiffres' });
    var liste = el('ul', { 'class': 'v117-homonymes', 'aria-live': 'polite' });
    function enregistrer(valeur) {
      statut('Enregistrement du SIREN…');
      api(encodeURIComponent(etat.dossier) + '/siren', { partie: p.id, version: p.version, siren: valeur, cle: cle() }).then(function (r) {
        if (!r.ok) { statut(r.donnees.message || 'SIREN refusé.'); return; }
        etat.modifie = true;
        statut('SIREN enregistré sur la fiche de la partie.');
        charger(partiesChoisies().concat([p.id]));
      });
    }
    var chercher = el('button', { type: 'button', 'class': 'ax-btn ghost', text: 'Chercher les homonymes' });
    chercher.addEventListener('click', function () {
      liste.textContent = '';
      statut('Recherche dans l’annuaire public…');
      api(encodeURIComponent(etat.dossier) + '/homonymes?q=' + encodeURIComponent(p.nom)).then(function (r) {
        statut('');
        var res = (r.donnees && r.donnees.resultats) || [];
        if (!r.ok || !res.length) { liste.appendChild(el('li', { text: r.donnees.message || 'Aucune entreprise trouvée sous ce nom.' })); return; }
        liste.appendChild(el('li', { 'class': 'v117-note', text: 'Choisissez la bonne société : un homonyme reste possible, vérifiez l’adresse.' }));
        res.forEach(function (x) {
          var b = el('button', { type: 'button', 'class': 'ax-btn ghost', text: x.nom + ' — SIREN ' + x.siren + (x.adresse ? ' — ' + x.adresse : '') + (x.etat ? ' (' + x.etat + ')' : '') });
          b.addEventListener('click', function () { enregistrer(x.siren); });
          liste.appendChild(el('li', {}, [b]));
        });
      });
    });
    var ok = el('button', { type: 'button', 'class': 'ax-btn ghost', text: 'Enregistrer ce SIREN' });
    ok.addEventListener('click', function () { if (champ.value.trim()) { enregistrer(champ.value.trim()); } });
    zone.appendChild(el('div', { 'class': 'v117-siren' }, [champ, ok, chercher]));
    zone.appendChild(liste);
  }

  /* 5.6.119 (C7) : partie à l'étranger — registre étranger ACTIVÉ choisi par la personne (pays), numéro saisi ; fiche affichée à côté,
     à reporter par la personne (rien n'est écrit d'office). */
  function ligneEtranger(p, zone) {
    var registres = etat.donnees.registres_etrangers || [];
    if (!registres.length) { return; }
    var choix = el('select', { 'aria-label': 'Pays du registre pour ' + p.nom });
    registres.forEach(function (r) { choix.appendChild(el('option', { value: r.pays, text: r.libelle })); });
    var aide = el('span', { 'class': 'v117-note' });
    function majAide() { var r = registres.filter(function (x) { return x.pays === choix.value; })[0]; aide.textContent = r ? 'Numéro : ' + r.format : ''; }
    choix.addEventListener('change', majAide);
    majAide();
    var champ = el('input', { type: 'text', inputmode: 'numeric', maxlength: '14', 'aria-label': 'Numéro d’entreprise de ' + p.nom });
    var resultat = el('div', { 'class': 'v119-registre-etranger', 'aria-live': 'polite' });
    var lireBtn = el('button', { type: 'button', 'class': 'ax-btn ghost', text: 'Lire le registre étranger' });
    lireBtn.addEventListener('click', function () {
      resultat.textContent = '';
      if (!champ.value.trim()) { return; }
      statut('Lecture du registre étranger…');
      api(encodeURIComponent(etat.dossier) + '/registre-etranger', { partie: p.id, pays: choix.value, numero: champ.value.trim() }).then(function (r) {
        statut('');
        var d = r.donnees || {};
        if (!r.ok) { resultat.appendChild(el('p', { text: d.message || 'Lecture refusée.' })); return; }
        resultat.appendChild(el('p', { 'class': 'v117-note', text: d.message || '' }));
        var f = d.fiche;
        if (!f) { return; }
        var liste = el('dl', {});
        [['Dénomination', f.denomination], ['Forme', f.forme], ['Adresse du siège', f.adresse], ['État', f.etat], ['Immatriculation', f.date_immatriculation],
         ['Dirigeants', (f.dirigeants || []).map(function (x) { return x.nom + (x.qualite ? ' (' + x.qualite + ')' : ''); }).join(', ') ||
          (f.dirigeants_indisponibles ? 'non donnés par ce registre' : 'aucun')]].forEach(function (c) {
          if (c[1]) { liste.appendChild(el('dt', { text: c[0] })); liste.appendChild(el('dd', { text: c[1] })); }
        });
        resultat.appendChild(liste);
        resultat.appendChild(el('p', { 'class': 'v117-note', text: f.mention || '' }));
      });
    });
    zone.appendChild(el('div', { 'class': 'v117-siren v119-etranger' }, [choix, champ, lireBtn, aide]));
    zone.appendChild(resultat);
  }

  function rendreParties(preselection) {
    var d = etat.donnees, fs = el('fieldset', {}, [el('legend', { text: 'Parties retenues' })]);
    if (!d.parties.length) { fs.appendChild(el('p', { text: 'Aucune partie inscrite dans l’onglet Parties.' })); }
    d.parties.forEach(function (p) {
      var coche = preselection ? preselection.indexOf(p.id) >= 0 : p.applicable;
      var boite = el('input', { type: 'checkbox', name: 'v117-partie', value: p.id, checked: coche });
      boite.addEventListener('change', majCredits);
      var infos = [p.role, p.siren ? 'SIREN ' + p.siren : (p.motif_libelle || 'SIREN manquant'), p.crm ? 'fiche CRM reliée' : '',
        p.dernier_controle ? 'dernier contrôle : ' + jour(p.dernier_controle.le) + ' (' + p.dernier_controle.source + ', ' + p.dernier_controle.etat + ')' : 'jamais contrôlée']
        .filter(Boolean).join(' · ');
      var zone = el('div', { 'class': 'v117-partie' }, [el('label', {}, [boite, el('span', {}, [el('strong', { text: p.nom }), el('span', { 'class': 'v117-meta', text: infos })])])]);
      if (!p.siren && p.motif === 'siren_a_completer') { ligneSiren(p, zone); }
      if (!p.siren && p.motif === 'non_couvert') { ligneEtranger(p, zone); }
      fs.appendChild(zone);
    });
    return fs;
  }

  function rendreSources() {
    var d = etat.donnees, fs = el('fieldset', {}, [el('legend', { text: 'Sources' })]);
    ['entreprises', 'infogreffe', 'inpi', 'bodacc'].forEach(function (s) {
      var info = d.sources[s] || {}, defaut = s === 'entreprises' || s === 'bodacc';
      var boite = el('input', { type: 'checkbox', name: 'v117-source', value: s, checked: defaut && info.disponible, disabled: !info.disponible });
      boite.addEventListener('change', majCredits);
      fs.appendChild(el('label', {}, [boite, el('span', {}, [d.libelles_sources[s], el('span', { 'class': 'v117-note', text: info.note || '' })])]));
    });
    return fs;
  }

  function rendreOptions() {
    var d = etat.donnees, fs = el('fieldset', {}, [el('legend', { text: 'Options (jamais cochées d’office)' })]);
    Object.keys(d.options).forEach(function (o) {
      fs.appendChild(el('label', {}, [el('input', { type: 'checkbox', name: 'v117-option', value: o }), el('span', { text: d.options[o] })]));
    });
    return fs;
  }

  function rendreResultats(c) {
    var zone = etat.resultats;
    zone.textContent = '';
    zone.appendChild(el('p', { 'class': 'v117-statut', role: 'status', text: (c.etat === 'termine' ? 'Contrôle terminé' : c.etat_libelle) + ' : ' + c.avancement + ' / ' + c.total + ' partie(s).' }));
    var parPartie = {};
    c.resultats.forEach(function (r) { (parPartie[r.partie] = parPartie[r.partie] || []).push(r); });
    Object.keys(parPartie).forEach(function (pid) {
      zone.appendChild(el('h3', { text: c.noms[pid] || 'Partie' }));
      parPartie[pid].forEach(function (r) { zone.appendChild(rendreResultat(c, r)); });
    });
  }

  function rendreResultat(c, r) {
    var bloc = el('div', { 'class': 'v117-resultat' }, [el('strong', { text: r.source_libelle }), el('span', { 'class': 'v117-etat v117-etat-' + r.etat, text: r.etat_libelle })]);
    if (r.message) { bloc.appendChild(el('span', { 'class': 'v117-note', text: r.message })); }
    if (r.lu_le) { bloc.appendChild(el('span', { 'class': 'v117-note', text: 'Lu le ' + jour(r.lu_le) + (r.donnees_test ? ' — données de test' : '') })); }
    var d = r.donnees || {}, dl = el('dl'), vu = false;
    [['denomination', 'Dénomination'], ['adresse', 'Siège'], ['forme_juridique', 'Forme'], ['etat', 'État'], ['greffe', 'Greffe'], ['representants', 'Représentant(s)']].forEach(function (x) {
      if (d[x[0]]) { dl.appendChild(el('dt', { text: x[1] })); dl.appendChild(el('dd', { text: String(d[x[0]]) })); vu = true; }
    });
    if (vu) { bloc.appendChild(dl); }
    if (d.annonces && d.annonces.length) {
      var ul = el('ul', { 'class': 'v117-annonces' });
      d.annonces.forEach(function (a) {
        var lien = lienBodacc(a.url), texte = a.date + ' · ' + a.famille + (a.type && a.type !== 'Avis initial' ? ' · ' + a.type : '');
        ul.appendChild(el('li', {}, [lien ? el('a', { href: lien, target: '_blank', rel: 'noopener noreferrer', text: texte }) : el('span', { text: texte })]));
      });
      bloc.appendChild(ul);
    }
    var differents = (r.champs || []).filter(function (x) { return x.different; });
    if (r.applique_le) {
      bloc.appendChild(el('p', { 'class': 'v117-note', text: 'Appliqué le ' + jour(r.applique_le) + ' par ' + r.applique_par + '.' }));
    } else if (differents.length) {
      var champs = el('div', { 'class': 'v117-champs' }, [el('span', { 'class': 'v117-note', text: 'Différences avec la fiche :' })]);
      differents.forEach(function (x) {
        champs.appendChild(el('label', {}, [el('input', { type: 'checkbox', name: 'v117-champ-' + r.id, value: x.champ, disabled: !r.applicable }),
          el('span', { text: x.libelle + ' : « ' + (x.actuel || 'vide') + ' » → « ' + x.propose + ' »' })]));
      });
      bloc.appendChild(champs);
      if (r.applicable) {
        var b = el('button', { type: 'button', 'class': 'ax-btn', text: 'Appliquer les champs cochés' });
        b.addEventListener('click', function () { appliquer(c, r, b); });
        bloc.appendChild(b);
      } else {
        bloc.appendChild(el('span', { 'class': 'v117-note', text: r.donnees_test ? 'Données de test : rien ne peut être appliqué.' : 'À comparer : cette source ne modifie pas la fiche.' }));
      }
    } else if ((r.champs || []).length) {
      bloc.appendChild(el('span', { 'class': 'v117-note', text: 'Aucune différence avec la fiche.' }));
    }
    if (r.correction_proposee) { bloc.appendChild(el('p', { 'class': 'v117-note', text: r.correction_proposee })); }
    return bloc;
  }

  function appliquer(c, r, bouton) {
    var champs = Array.prototype.slice.call(etat.dialog.querySelectorAll('input[name="v117-champ-' + r.id + '"]:checked')).map(function (x) { return x.value; });
    if (!champs.length) { statut('Cochez au moins un champ à appliquer.'); return; }
    bouton.disabled = true;
    api(encodeURIComponent(etat.dossier) + '/controles/' + encodeURIComponent(c.controle) + '/appliquer',
      { resultat: r.id, champs: champs, version: r.version_depart, cle: cle() }).then(function (rep) {
      bouton.disabled = false;
      statut(rep.donnees.message || (rep.ok ? 'Partie mise à jour.' : 'Application refusée.'));
      if (rep.ok) { etat.modifie = true; suivre(c.controle, true); }
    });
  }

  function suivre(cid, unique) {
    if (!etat) { return; }
    api(encodeURIComponent(etat.dossier) + '/controles/' + encodeURIComponent(cid)).then(function (r) {
      if (!etat) { return; }
      if (!r.ok && (r.statut === 503 || r.statut === 0)) { etat.suivi = root.setTimeout(function () { suivre(cid, unique); }, 1500); return; }
      if (!r.ok) { statut(r.donnees.message || 'Contrôle introuvable.'); return; }
      rendreResultats(r.donnees);
      if (!unique && (r.donnees.etat === 'en_attente' || r.donnees.etat === 'en_cours')) { etat.suivi = root.setTimeout(function () { suivre(cid); }, 1500); }
    });
  }

  function lancer(bouton) {
    var parties = partiesChoisies(), sources = sourcesChoisies();
    var options = Array.prototype.slice.call(etat.dialog.querySelectorAll('input[name="v117-option"]:checked')).map(function (x) { return x.value; });
    if (!parties.length) { statut('Cochez au moins une partie.'); return; }
    if (!sources.length) { statut('Cochez au moins une source.'); return; }
    if (!etat.accord.checked) { statut('Cochez l’accord pour lancer les lectures affichées.'); etat.accord.focus(); return; }
    bouton.disabled = true;
    statut('Contrôle demandé : il se poursuit en arrière-plan, même si vous fermez cette fenêtre.');
    api(encodeURIComponent(etat.dossier) + '/controles', { parties: parties, sources: sources, options: options, accord: true, cle: etat.cle }).then(function (r) {
      bouton.disabled = false;
      if (!r.ok) { statut(r.donnees.message || 'Contrôle refusé.'); return; }
      suivre(r.donnees.controle);
    });
  }

  function charger(preselection) {
    api(encodeURIComponent(etat.dossier)).then(function (r) {
      if (!etat) { return; }
      if (!r.ok) { statut(r.donnees.message || 'Parties indisponibles.'); return; }
      etat.donnees = r.donnees;
      etat.formulaire.textContent = '';
      etat.formulaire.appendChild(rendreParties(preselection));
      etat.formulaire.appendChild(rendreSources());
      etat.formulaire.appendChild(rendreOptions());
      majCredits();
    });
  }

  function ouvrir(dossier, partie, bouton) {
    fermer();
    var dialog = el('dialog', { 'class': 'v117-dialogue', 'aria-labelledby': 'v117-titre' });
    var formulaire = el('div', { 'class': 'v117-formulaire' }), resultats = el('div', { 'class': 'v117-resultats', 'aria-live': 'polite' });
    var st = el('p', { 'class': 'v117-statut', role: 'status' }), credits = el('p', { 'class': 'v117-credits' });
    var accord = el('input', { type: 'checkbox', id: 'v117-accord' }), accordTexte = el('span', { text: 'J’accepte les lectures affichées pour ce lot.' });
    var bFermer = el('button', { type: 'button', 'class': 'ax-btn ghost', text: 'Fermer' }), bLancer = el('button', { type: 'button', 'class': 'ax-btn', text: 'Lancer' });
    dialog.appendChild(el('div', { 'class': 'v117-cadre' }, [
      el('div', { 'class': 'v117-entete' }, [el('h2', { id: 'v117-titre', text: 'Vérifier les parties' }),
        el('p', { text: 'Lecture des registres, sans IA. Rien n’est modifié sur la fiche sans votre choix ; un acte signé ou transmis ne l’est jamais.' })]),
      el('div', { 'class': 'v117-corps' }, [formulaire, credits, st, resultats]),
      el('div', { 'class': 'v117-pied' }, [el('label', { 'class': 'v117-accord', 'for': 'v117-accord' }, [accord, accordTexte]), bFermer, bLancer])]));
    document.body.appendChild(dialog);
    etat = { dialog: dialog, dossier: dossier, formulaire: formulaire, resultats: resultats, statut: st, credits: credits, accord: accord,
      accordTexte: accordTexte, modifie: false, suivi: null, retour: bouton, cle: cle(), donnees: null };
    bFermer.addEventListener('click', fermer);
    bLancer.addEventListener('click', function () { lancer(bLancer); });
    dialog.addEventListener('cancel', function (ev) { ev.preventDefault(); fermer(); });
    if (dialog.showModal) { dialog.showModal(); } else { dialog.setAttribute('open', ''); }
    statut('Chargement des parties…');
    charger(partie ? [partie] : null);
    bFermer.focus();
  }

  document.addEventListener('click', function (ev) {
    var b = ev.target && ev.target.closest ? ev.target.closest('[data-v117-parties]') : null;
    if (!b) { return; }
    ev.preventDefault();
    ouvrir(b.getAttribute('data-v117-parties'), b.getAttribute('data-v117-partie') || '', b);
  });
  try {
    var y = root.sessionStorage.getItem('v117-defilement');
    if (y !== null) {
      root.sessionStorage.removeItem('v117-defilement');
      root.addEventListener('load', function () { root.scrollTo(0, parseInt(y, 10) || 0); });
    }
  } catch (ex) { /* stockage indisponible : la page reste en haut */ }
}(this));
