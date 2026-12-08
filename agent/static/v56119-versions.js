/* AxiorHub 5.6.119 (lot C, C2) — « Comparer avec une autre date » : un article de loi à deux dates, côte à côte.
   Point d'ancrage : tout élément [data-v56119-versions] (lecteur d'une citation d'article, recherche juridique ; rendu par
   versions_texte56119.composant_html). Attributs facultatifs : data-code, data-article (droit français), data-fonds, data-identifiant
   (droit étranger, index local), data-texte (« article 1240 du code civil »), data-dossier, data-date-faits, data-date (date de la citation).
   Choix de la seconde date : date des faits du dossier, date du jour, date libre. Le serveur (/api440/m56119/versions/comparer, POST) récupère
   les deux versions par la voie de la vérification officielle ; une version non prouvée est une « Piste à vérifier ». Aucun HTML venant du
   serveur : tout passe par textContent ; les suppressions et ajouts se lisent aussi sans couleur (barré, souligné, mention). */
(function (root) {
  'use strict';
  if (root.axiorhubVersions56119) { return; }
  var document = root.document;
  function meta(n) { var m = document.querySelector('meta[name="' + n + '"]'); return m ? m.getAttribute('content') : ''; }
  function config() { try { return JSON.parse((document.querySelector('#ws-ai-config') || {}).textContent || '{}'); } catch (e) { return {}; } }
  var cfg = config();
  var prefix = cfg.prefix || meta('axiorhub-prefix') || '', csrf = cfg.csrf || meta('axiorhub-csrf') || '';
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
    return fetch(prefix + '/api440/m56119/versions/' + chemin, opts).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (d) { return { ok: r.ok, statut: r.status, donnees: d || {} }; });
    }, function () { return { ok: false, statut: 0, donnees: { message: 'Connexion au serveur interrompue : réessayez.' } }; });
  }
  function jourFr(iso) {
    var m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(iso || ''));
    return m ? m[3] + '/' + m[2] + '/' + m[1] : '';
  }
  function lienSur(url) { return /^https:\/\/[^\s<>"]+$/.test(String(url || '')) ? url : ''; }

  function colonne(v, segments, rang) {
    var prouvee = v.statut === 'prouvee';
    var tete = el('header', { 'class': 'v119v-tete' }, [
      el('h4', { text: (rang === 0 ? 'Première date : ' : 'Seconde date : ') + jourFr(v.date) }),
      el('p', { 'class': 'v119v-statut ' + (prouvee ? 'v119v-prouvee' : 'v119v-piste'), 'data-statut': v.statut || '', text: v.statut_libelle || '' })
    ]);
    var infos = el('dl', { 'class': 'v119v-infos' });
    function info(t, d) { if (d) { infos.appendChild(el('dt', { text: t })); infos.appendChild(el('dd', { text: d })); } }
    info('Identifiant officiel', v.identifiant_officiel);
    info('En vigueur', v.debut ? ('du ' + jourFr(v.debut) + (v.fin && v.fin.indexOf('2999') !== 0 ? ' au ' + jourFr(v.fin) : ' (sans date de fin connue)')) : '');
    if (!prouvee && v.raison_libelle) { info('Raison', v.raison_libelle); }
    var corps = el('div', { 'class': 'v119v-texte', lang: v.langue || null });
    if (!segments.length) {
      corps.appendChild(el('p', { 'class': 'ax-muted', text: 'Aucun texte rendu pour cette date.' }));
    } else {
      segments.forEach(function (s) {
        if (s.type === 'supprime') {
          corps.appendChild(el('del', { 'class': 'v119v-suppr', title: 'Supprimé à la seconde date' }, [el('span', { 'class': 'v119v-lecteur', text: '[supprimé : ' }), s.texte, el('span', { 'class': 'v119v-lecteur', text: ']' })]));
        } else if (s.type === 'ajoute') {
          corps.appendChild(el('ins', { 'class': 'v119v-ajout', title: 'Ajouté à la seconde date' }, [el('span', { 'class': 'v119v-lecteur', text: '[ajouté : ' }), s.texte, el('span', { 'class': 'v119v-lecteur', text: ']' })]));
        } else {
          corps.appendChild(document.createTextNode(s.texte));
        }
      });
    }
    var bloc = el('section', { 'class': 'v119v-colonne', 'aria-label': 'Version au ' + jourFr(v.date) }, [tete, infos, corps]);
    var url = lienSur(v.lien);
    if (url) { bloc.appendChild(el('p', {}, [el('a', { href: url, target: '_blank', rel: 'noopener noreferrer', text: 'Voir sur la source officielle' })])); }
    return bloc;
  }

  function afficher(zone, d) {
    zone.textContent = '';
    var v = d.versions || [], diff = d.differences || { a: [], b: [] };
    zone.appendChild(el('h3', { 'class': 'v119v-titre', text: (d.reference || {}).libelle || 'Article' }));
    var resume = d.identiques ? 'Rédaction identique aux deux dates.' :
      ((diff.supprimes || 0) + ' mot(s) supprimé(s), ' + (diff.ajoutes || 0) + ' mot(s) ajouté(s).');
    zone.appendChild(el('p', { 'class': 'v119v-resume', role: 'status', text: resume }));
    zone.appendChild(el('p', { 'class': 'v119v-legende ax-muted', text: 'Suppressions barrées dans la première colonne, ajouts soulignés dans la seconde.' }));
    var grille = el('div', { 'class': 'v119v-grille' });
    if (v[0]) { grille.appendChild(colonne(v[0], diff.a || [], 0)); }
    if (v[1]) { grille.appendChild(colonne(v[1], diff.b || [], 1)); }
    zone.appendChild(grille);
    if ((d.pistes || []).length) { zone.appendChild(el('p', { 'class': 'ax-alert v119v-alerte', role: 'note', text: 'Piste à vérifier : une version n’est pas prouvée par l’hôte officiel (' + d.pistes.map(jourFr).join(', ') + ').' })); }
    if (d.avertissement) { zone.appendChild(el('p', { 'class': 'ax-muted', text: d.avertissement })); }
  }

  function monter(ancre) {
    if (!ancre || ancre.getAttribute('data-v119v-monte')) { return; }
    ancre.setAttribute('data-v119v-monte', '1');
    var n = ++compteur, ds = ancre.dataset;
    var connue = !!((ds.code && ds.article) || (ds.fonds && ds.identifiant && ds.article) || ds.texte);
    var ouvrir = el('button', { type: 'button', 'class': 'ax-btn ghost v119v-ouvrir', 'aria-expanded': 'false', 'aria-controls': 'v119v-panneau-' + n,
                                text: ds.libelle || 'Comparer avec une autre date' });
    var panneau = el('form', { 'class': 'v119v-panneau', id: 'v119v-panneau-' + n, hidden: true, novalidate: true });
    var champRef = null;
    if (!connue) {
      champRef = el('input', { id: 'v119v-ref-' + n, name: 'texte', maxlength: '200', autocomplete: 'off', placeholder: 'article 1240 du code civil' });
      panneau.appendChild(el('label', { 'for': 'v119v-ref-' + n, text: 'Article et texte auquel il appartient' }));
      panneau.appendChild(champRef);
    }
    var dateA = el('input', { type: 'date', id: 'v119v-a-' + n, name: 'date_a', value: ds.date || ds.dateFaits || '' });
    panneau.appendChild(el('label', { 'for': 'v119v-a-' + n, text: 'Première date' }));
    panneau.appendChild(dateA);
    var choix = el('fieldset', { 'class': 'v119v-choix' }, [el('legend', { text: 'Comparer avec' })]);
    var libre = el('input', { type: 'date', id: 'v119v-libre-' + n, name: 'date_libre', 'aria-label': 'Date libre' });
    var dates = { faits: ds.dateFaits || '', jour: '' };
    function option(val, texte, coche) {
      var r = el('input', { type: 'radio', name: 'v119v-b-' + n, value: val, id: 'v119v-b-' + val + '-' + n, checked: coche || null });
      var l = el('label', { 'class': 'v119v-option', 'for': 'v119v-b-' + val + '-' + n }, [r, ' ' + texte]);
      choix.appendChild(l);
      return r;
    }
    var rFaits = option('faits', 'Date des faits du dossier', false);
    var rJour = option('jour', 'Date du jour', true);
    var rLibre = option('libre', 'Date libre', false);
    choix.appendChild(libre);
    panneau.appendChild(choix);
    var lancer = el('button', { type: 'submit', 'class': 'ax-btn v119v-lancer', text: 'Comparer' });
    var statut = el('p', { 'class': 'v119v-statut-zone', role: 'status', 'aria-live': 'polite' });
    var resultat = el('div', { 'class': 'v119v-resultat', 'aria-live': 'polite' });
    panneau.appendChild(lancer);
    panneau.appendChild(statut);
    function majFaits() {
      rFaits.disabled = !dates.faits;
      rFaits.parentNode.lastChild.textContent = ' Date des faits du dossier' + (dates.faits ? ' (' + jourFr(dates.faits) + ')' : ' (non renseignée)');
      rJour.parentNode.lastChild.textContent = ' Date du jour' + (dates.jour ? ' (' + jourFr(dates.jour) + ')' : '');
      libre.disabled = !rLibre.checked;
    }
    [rFaits, rJour, rLibre].forEach(function (r) { r.addEventListener('change', majFaits); });
    majFaits();
    ouvrir.addEventListener('click', function () {
      var ouvert = panneau.hidden;
      panneau.hidden = !ouvert;
      ouvrir.setAttribute('aria-expanded', ouvert ? 'true' : 'false');
      if (ouvert) {
        chargerDates();
        (champRef || dateA).focus();
      }
    });
    function chargerDates() {
      return api('dates' + (ds.dossier ? '?dossier=' + encodeURIComponent(ds.dossier) : '')).then(function (r) {
        if (r.ok) { dates.jour = r.donnees.jour || ''; dates.faits = dates.faits || r.donnees.faits || ''; majFaits(); }
      });
    }
    panneau.addEventListener('submit', function (ev) {
      ev.preventDefault();
      if (rJour.checked && !dates.jour) { chargerDates().then(function () { if (dates.jour) { panneau.requestSubmit ? panneau.requestSubmit() : panneau.dispatchEvent(new Event('submit')); } else { statut.textContent = 'Date du jour indisponible : choisissez une date libre.'; } }); return; }
      var b = rFaits.checked ? dates.faits : (rJour.checked ? dates.jour : libre.value);
      if (!dateA.value || !b) { statut.textContent = 'Choisissez deux dates.'; return; }
      var corps = { date_a: dateA.value, date_b: b };
      if (champRef) { corps.texte = champRef.value.trim(); } else {
        ['code', 'article', 'fonds', 'identifiant', 'texte'].forEach(function (k) { if (ds[k]) { corps[k] = ds[k]; } });
      }
      lancer.disabled = true;
      statut.textContent = 'Lecture des deux versions…';
      api('comparer', corps).then(function (r) {
        lancer.disabled = false;
        if (!r.ok) { statut.textContent = r.donnees.message || 'Comparaison impossible pour le moment.'; resultat.textContent = ''; return; }
        statut.textContent = 'Comparaison prête.';
        afficher(resultat, r.donnees);
      });
    });
    ancre.appendChild(ouvrir);
    ancre.appendChild(panneau);
    ancre.appendChild(resultat);
  }

  function tout(racine) { (racine || document).querySelectorAll('[data-v56119-versions]').forEach(monter); }
  root.axiorhubVersions56119 = { monter: monter, tout: tout };
  if (document.readyState === 'loading') { document.addEventListener('DOMContentLoaded', function () { tout(); }); } else { tout(); }
  if (root.MutationObserver) {
    new root.MutationObserver(function (liste) {
      liste.forEach(function (m) { m.addedNodes.forEach(function (x) { if (x.nodeType === 1) { if (x.matches && x.matches('[data-v56119-versions]')) { monter(x); } else if (x.querySelectorAll) { tout(x); } } }); });
    }).observe(document.documentElement, { childList: true, subtree: true });
  }
})(window);
