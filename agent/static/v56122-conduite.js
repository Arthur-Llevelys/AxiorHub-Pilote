/* AxiorHub 5.6.122 (lot HN) — contrôle approfondi en quatre étapes sur la page « Mémoire des négociations ».
   Lancer, suivre les étapes, arrêter ; résultat : rapprochements sémantiques vérifiés, arguments adverses, recommandations (rédaction
   alternative et message au confrère à copier : rien n'est envoyé). Tout texte par textContent. */
(function () {
  'use strict';
  var racine = document.querySelector('[data-hn122]');
  var page = document.querySelector('[data-ng122]') || document.querySelector('[data-rp122]');   /* négociation ou reprise (nouvelle pièce) */
  if (!racine || !page) return;
  var reprise = racine.hasAttribute('data-hn122-reprise') ? (page.getAttribute('data-id') || '') : '';
  var meta = function (n) { return (document.querySelector('meta[name="' + n + '"]') || {}).content || ''; };
  var prefix = meta('axiorhub-prefix'), csrf = meta('axiorhub-csrf'), R = '/api440/m56122/conduite/';
  var chemin = page.getAttribute('data-chemin') || '';
  var $ = function (s) { return racine.querySelector(s); };
  var etat = $('[data-hn122-etat]'), resultat = $('[data-hn122-resultat]'), etapes = $('[data-hn122-etapes]');
  var lancer = $('[data-hn122-lancer]'), arreter = $('[data-hn122-arreter]');
  var travail = null, minuterie = null;
  var ETATS = { en_file: 'En file d’attente…', en_cours: 'En cours…', pret: 'Terminé : à relire.', a_revoir: 'Terminé, mais le document a changé depuis sa lecture : relancez.',
    echec: 'Échec', arrete: 'Arrêté : aucun résultat n’est publié.' };

  function el(tag, cls, texte) { var n = document.createElement(tag); if (cls) n.className = cls; if (texte !== undefined && texte !== null) n.textContent = texte; return n; }
  function api(route, corps) {
    return fetch(prefix + R + route, { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf },
      body: JSON.stringify(corps) }).then(function (r) {
      return r.json().then(function (v) { if (!r.ok) throw new Error(v.message || v.error || 'Action impossible.'); return v; });
    });
  }
  function copier(texte, bouton) {
    var fin = function () { bouton.textContent = 'Copié'; setTimeout(function () { bouton.textContent = 'Copier'; }, 1500); };
    if (navigator.clipboard) navigator.clipboard.writeText(texte).then(fin, function () {}); else fin();
  }
  function bloc(titre, texte) {
    var d = el('div', 'hn122-bloc'); d.append(el('p', '', titre));
    var pre = el('p', 'hn122-texte notranslate', texte);
    var b = el('button', 'ax-btn ghost', 'Copier'); b.type = 'button'; b.addEventListener('click', function () { copier(texte, b); });
    d.append(pre, b); return d;
  }
  function liste(titre, items) {
    if (!items || !items.length) return null;
    var d = el('div', ''); d.append(el('p', '', titre));
    var ul = el('ul', ''); items.forEach(function (x) { ul.append(el('li', '', x)); }); d.append(ul); return d;
  }
  function afficherEtapes(t) {
    etapes.replaceChildren();
    (t.etapes || []).forEach(function (x) { var li = el('li', '', x.libelle + (x.faite ? ' — faite' : '')); if (x.faite) li.setAttribute('data-faite', ''); etapes.append(li); });
  }
  function reprendre(p, b) {
    b.disabled = true;
    fetch(prefix + '/api440/m56122/reprise/decider', { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf },
      body: JSON.stringify({ id: reprise, passage: p.passage, decision: 'modifier', texte: p.texte }) }).then(function (r) {
      return r.json().then(function (v) { if (!r.ok) throw new Error(v.message || v.error || 'Action impossible.'); return v; });
    }).then(function (v) { etat.textContent = v.message; setTimeout(function () { location.reload(); }, 600); })
      .catch(function (e) { etat.textContent = e.message; b.disabled = false; });
  }
  function afficherReprise(r, t) {
    var props = r.propositions || [];
    resultat.append(el('h3', 'ng122-titre', 'Propositions vérifiées (' + props.length + ')'));
    if (!props.length) resultat.append(el('p', 'ax-muted', 'Aucune proposition retenue après contrôle.'));
    props.forEach(function (p) {
      var d = el('div', 'hn122-point hn122-important');
      var tete = el('p', 'ra122-objection'); tete.append(el('span', 'notranslate', p.document || ''), ' — ', el('span', '', p.appui_libelle)); d.append(tete);
      d.append(el('blockquote', 'ra122-extrait notranslate', p.extrait));
      d.append(bloc('Rédaction proposée', p.texte));
      if (p.motif) d.append(el('p', '', p.motif));
      if (p.citation_piece) { var c = el('p', ''); c.append(el('strong', '', 'Appui dans la pièce : '), el('span', 'notranslate', '« ' + p.citation_piece + ' »')); d.append(c); }
      (p.notes || []).forEach(function (n) { d.append(el('p', 'ax-muted', n)); });
      var b = el('button', 'ax-btn', 'Reprendre ce texte'); b.type = 'button'; b.addEventListener('click', function () { reprendre(p, b); });
      d.append(b);
      resultat.append(d);
    });
    var q = (r.questions || []).map(function (x) { return x.question; });
    var lq = liste('Questions pour vous', q); if (lq) resultat.append(lq);
  }
  function afficherResultat(r, t) {
    resultat.replaceChildren();
    if (!r) return;
    if (reprise) { afficherReprise(r, t); var rs = liste('Réserves', r.reserves); if (rs) resultat.append(rs); var lm = liste('Limites', r.limites); if (lm) resultat.append(lm); mesuresDe(t); return; }
    var sem = r.semantique || [];
    resultat.append(el('h3', 'ng122-titre', 'Rapprochements trouvés par l’IA et vérifiés (' + sem.length + ')'));   /* clé traduite : « (#) » */
    if (!sem.length) resultat.append(el('p', 'ax-muted', 'Aucune reformulation ni contournement retenu.'));
    sem.forEach(function (s) {
      var d = el('div', 'hn122-point' + (s.gravite === 'critique' ? '' : ' hn122-important'));
      d.append(el('p', 'ra122-objection', s.titre), el('p', 'notranslate', s.sujet || ''));
      var c = el('p', ''); c.append(el('strong', '', 'Clause du contrat revenu : '), el('span', 'notranslate', '« ' + s.citation + ' »')); d.append(c);
      var f = el('p', ''); f.append(el('strong', '', 'Position du dossier : '), el('span', 'notranslate', s.refuse)); d.append(f);
      if (s.explication) d.append(el('p', 'ax-muted', s.explication));
      resultat.append(d);
    });
    var points = r.points || [];
    resultat.append(el('h3', 'ng122-titre', 'Points critiques : contradiction et recommandation (' + points.length + ')'));
    points.forEach(function (p) {
      var d = el('div', 'hn122-point');
      d.append(el('p', 'ra122-objection', p.constat), el('blockquote', 'ra122-extrait notranslate', p.clause));
      [liste('Ce que soutiendrait l’autre partie', p.arguments_adverses), liste('Faiblesses de notre position', p.faiblesses)].forEach(function (x) { if (x) d.append(x); });
      if (p.a_relire) d.append(el('p', 'ax-muted', p.a_relire));
      var reco = p.recommandation;
      if (reco) {
        var z = el('div', 'hn122-reco');
        var rt = el('p', 'ra122-objection'); rt.append(el('span', '', 'Recommandation :'), ' ', el('span', '', reco.decision_libelle)); z.append(rt);
        if (reco.motif) z.append(el('p', '', reco.motif));
        if (reco.redaction_alternative) z.append(bloc('Rédaction alternative', reco.redaction_alternative));
        if (reco.message_confrere) z.append(bloc('Projet de message au confrère (rien n’est envoyé)', reco.message_confrere));
        (reco.notes || []).forEach(function (n) { z.append(el('p', 'ax-muted', n)); });
        d.append(z);
      }
      resultat.append(d);
    });
    var res = liste('Réserves', r.reserves); if (res) resultat.append(res);
    var lim = liste('Limites', r.limites); if (lim) resultat.append(lim);
    mesuresDe(t);
  }
  function mesuresDe(t) {
    var m = t.mesures || {};
    var me = el('p', 'hn122-mesures');   /* une phrase par élément : chacune traduite à l'affichage */
    me.append(el('span', '', 'Moteur :'), ' ', el('span', '', t.moteur_libelle || ''), ' · ', el('span', '', 'durée ' + (m.duree_s || 0) + ' s'), ' · ',
      el('span', '', (m.appels || 0) + ' appel(s) au modèle'), ' · ', el('span', '', (m.ecartees || 0) + ' affirmation(s) de l’IA écartée(s) par le contrôle'));
    resultat.append(me);
  }
  function suivre(v) {
    var t = v.travail;
    travail = t;
    if (!t) { etat.textContent = ''; return; }
    afficherEtapes(t);
    var actif = t.etat === 'en_file' || t.etat === 'en_cours';
    arreter.hidden = !actif; lancer.disabled = actif;
    etat.replaceChildren(el('span', '', ETATS[t.etat] || t.etat)); if (t.erreur) etat.append(' ', el('span', '', t.erreur));
    afficherResultat(t.resultat, t);
    clearTimeout(minuterie);
    if (actif) minuterie = setTimeout(rafraichir, 3000);
  }
  function rafraichir() {
    return api('etat', travail ? { id: travail.id } : (reprise ? { reprise: reprise } : { path: chemin })).then(suivre).catch(function (e) { etat.textContent = e.message; });
  }
  lancer.addEventListener('click', function () {
    var ref = page.querySelector('[data-ng122-examiner] [name=reference]');
    lancer.disabled = true; etat.textContent = 'Lancement…';
    api('lancer', reprise ? { reprise: reprise } : { path: chemin, reference: ref ? ref.value : '' }).then(function (v) { etat.textContent = v.message; travail = { id: v.id }; return rafraichir(); })
      .catch(function (e) { etat.textContent = e.message; lancer.disabled = false; });
  });
  arreter.addEventListener('click', function () {
    if (!travail) return;
    arreter.disabled = true;
    api('arreter', { id: travail.id }).then(function (v) { etat.textContent = v.message; return rafraichir(); })
      .catch(function (e) { etat.textContent = e.message; }).then(function () { arreter.disabled = false; });
  });
  rafraichir();
})();
