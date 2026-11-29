/* AxiorHub 5.6.113 (lot 12, essai réel du 29/11) — état de la mission Ordalie en cours, en haut de la carte « Ordalie » et dans la fenêtre
   de l'agent (volet du Pilote, onglet « Conversation IA » du dossier) : progression (étapes, documents), question d'Ordalie en attente
   (un bouton par option, réponse libre, « Passer »), résultat, « Récupérer la dernière réponse d'Ordalie ». Lit GET
   /api440/m56113/ordalie/etat (no-store) ; répond par POST …/repondre et …/recuperer (jeton CSRF, clé d'idempotence). Tout texte par
   textContent ; aucun HTML venu du serveur ; aucun style en ligne. Rien ne s'affiche si Ordalie est désactivé ou sans demande récente. */
(function () {
  'use strict';
  if (window.__ax113agent) return;
  window.__ax113agent = true;
  var meta = function (n) { return (document.querySelector('meta[name="' + n + '"]') || {}).content || ''; };
  var wsCfg = {};
  try { wsCfg = JSON.parse((document.querySelector('#ws-ai-config') || {}).textContent || '{}'); } catch (e) { wsCfg = {}; }
  var prefix = meta('axiorhub-prefix') || wsCfg.prefix || '', csrf = meta('axiorhub-csrf') || wsCfg.csrf || '';
  var API = prefix + '/api440/m56113/ordalie/';
  var M = {}, panneaux = [], minuteur = null, dernier = '', envoi = false;
  var ACTIFS = ['a_lancer', 'en_cours'];

  function T(k, v) {
    var s = M['ord.' + k];
    if (s === undefined || s === null) s = k;
    return v ? String(s).replace(/\{(\w+)\}/g, function (x, n) { return v[n] !== undefined && v[n] !== null ? v[n] : x; }) : String(s);
  }
  function el(tag, cls, text) { var n = document.createElement(tag); if (cls) n.className = cls; if (text !== undefined) n.textContent = text; return n; }
  function cle() {
    var t = new Uint8Array(16); window.crypto.getRandomValues(t);
    return 'o113-' + Array.prototype.map.call(t, function (o) { return ('0' + o.toString(16)).slice(-2); }).join('');
  }
  function lire(r) { return r.json().catch(function () { return {}; }).then(function (d) { if (!r.ok || d.error) throw new Error(d.message || ('HTTP ' + r.status)); return d; }); }
  // 5.6.113 (2nd essai réel) : chaque document rangé : son nom, l'endroit où il est rangé, « Ouvrir » et « Afficher dans le dossier »
  // (poste : application par défaut, Explorateur ou gestionnaire de fichiers, par la route « ouvrir » ; dossier du cabinet : lien de
  // téléchargement et emplacement dans Nextcloud). Partagé avec la carte Ordalie et la carte de mission de la fenêtre de l'agent.
  function documents(liste, demande, conteneur) {
    var ul = el('ul', 'o113-docs');
    (liste || []).forEach(function (x, i) {
      if (!x || !x.chemin) return;
      var li = el('li', 'o113-doc'), statut = el('span', 'o113-doc-statut');
      statut.setAttribute('role', 'status');
      li.appendChild(el('span', 'o113-doc-nom', x.nom || x.chemin));
      li.appendChild(el('span', 'o113-doc-lieu', T('document.lieu', { dossier: x.dossier_affiche || '' })));
      var bar = el('span', 'o113-doc-actions');
      function lienOuBouton(texte, url) {
        if (!url || !(/^https:\/\//.test(url) || /^\/(?!\/)/.test(url))) return null;
        var a = el('a', 'ax-btn ghost', texte); a.href = /^\//.test(url) ? prefix + url : url;
        if (/^https:\/\//.test(url)) { a.target = '_blank'; a.rel = 'noopener noreferrer'; }
        return a;
      }
      if (x.emplacement === 'dossier') {
        [[T('document.ouvrir'), x.lien_ouvrir], [T('document.afficher'), x.lien_dossier]].forEach(function (b) { var a = lienOuBouton(b[0], b[1]); if (a) bar.appendChild(a); });
      } else {
        [['ouvrir', T('document.ouvrir')], ['dossier', T('document.afficher')]].forEach(function (b) {
          if (b[0] === 'ouvrir' && x.ouvrable === false) return;
          var bt = el('button', 'ax-btn ghost', b[1]); bt.type = 'button';
          bt.addEventListener('click', function () {
            bt.disabled = true;
            post('ouvrir', { id: demande, n: x.n !== undefined ? x.n : i, mode: b[0] }).then(function (r) { statut.textContent = r.message || ''; },
              function (e) { statut.textContent = e.message; }).then(function () { bt.disabled = false; });
          });
          bar.appendChild(bt);
        });
      }
      li.appendChild(bar); li.appendChild(statut); ul.appendChild(li);
    });
    if (conteneur && ul.childNodes.length) conteneur.appendChild(ul);
    return ul;
  }
  window.AX113documents = function (liste, demande, conteneur) {   // carte de mission (v567.js) et carte Ordalie : mêmes boutons
    var charger = M['ord.titre'] ? Promise.resolve() : fetch(API + 'etat?libelles=1', { credentials: 'same-origin', cache: 'no-store' }).then(lire)
      .then(function (r) { if (r.messages) M = r.messages; }, function () {});
    var place = el('div', 'o113-docs-place'); if (conteneur) conteneur.appendChild(place);
    charger.then(function () { documents(liste, demande, place); });
    return place;
  };
  function post(route, corps) {
    return fetch(API + route, { method: 'POST', credentials: 'same-origin', cache: 'no-store', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf },
      body: JSON.stringify(Object.assign({ cle: cle() }, corps)) }).then(lire);
  }

  // ------------------------------------------------------------------ emplacements : carte Ordalie, volet du Pilote, onglet du dossier
  function monter() {
    var lieux = [['carte', document.querySelector('[data-o113-mission]'), null],
                 ['pilote', document.querySelector('#ws-ai-dock'), document.querySelector('#ws-ai-current') || document.querySelector('#ws-ai-result')],
                 ['dossier', document.querySelector('#c111'), document.querySelector('#c111 [data-c111-messages]')]];
    lieux.forEach(function (l) {
      if (!l[1] || l[1].querySelector(':scope > .o113-mission, :scope .o113-mission[data-lieu="' + l[0] + '"]')) return;
      var p = el('section', 'o113-mission'); p.setAttribute('data-lieu', l[0]); p.setAttribute('aria-live', 'polite'); p.hidden = true;
      if (l[0] === 'carte') l[1].appendChild(p);
      else if (l[2] && l[2].parentNode) l[2].parentNode.insertBefore(p, l[2]);
      else l[1].insertBefore(p, l[1].firstChild);
      panneaux.push(p);
    });
  }

  function choisir(demandes) {   // la mission en cours (question en attente d'abord), sinon la dernière, si elle date de moins d'une heure
    var actives = demandes.filter(function (d) { return ACTIFS.indexOf(d.etat) >= 0; });
    var q = actives.filter(function (d) { return d.suivi && d.suivi.phase === 'question' && d.suivi.question; })[0];
    if (q) return q;
    if (actives.length) return actives[actives.length - 1];
    var d = demandes[0];
    if (!d || ['a_autoriser', 'refusee'].indexOf(d.etat) >= 0) return null;
    var quand = Date.parse(d.modifie || '');
    return isNaN(quand) || Date.now() - quand < 3600 * 1000 ? d : null;
  }

  function progression(d) {
    var s = d.suivi || {}, morceaux = [T('genre.' + d.genre), d.message || d.etat];
    if (s.phase && ACTIFS.indexOf(d.etat) >= 0) morceaux.push(T('phase.' + s.phase));
    if (s.etapes) morceaux.push(T('suivi.etapes', { n: s.etapes }));
    if (s.documents_attendus) morceaux.push(T('suivi.documents', { n: s.documents || 0, total: s.documents_attendus }));
    return morceaux.join(' · ');
  }

  function blocQuestion(d, seance) {
    var q = d.suivi.question, b = el('div', 'o113-q');
    b.setAttribute('role', 'group'); b.setAttribute('aria-label', T('question.titre'));
    b.appendChild(el('p', 'o113-q-titre', T('question.entete', { titre: q.titre })));
    var attendue = seance && seance.attente && seance.attente.kind === 'ordalie_question' && seance.attente.demande === d.id;
    if (!attendue) { b.appendChild(el('p', 'ax-muted', T('question.ailleurs'))); return b; }
    var statut = el('p', 'o113-q-statut'); statut.setAttribute('role', 'status');
    function repondre(choix, valeur) {
      if (envoi) return;
      envoi = true; statut.textContent = T('question.envoi');
      post('repondre', { id: d.id, choix: choix, valeur: valeur }).then(function (r) { statut.textContent = r.message || ''; dernier = ''; setTimeout(rafraichir, 800); },
        function (e) { statut.textContent = e.message; }).then(function () { envoi = false; });
    }
    var liste = el('div', 'o113-q-options');
    (q.options || []).forEach(function (o, i) {
      var bt = el('button', 'ax-btn ghost o113-q-option'); bt.type = 'button';
      bt.appendChild(el('span', 'o113-q-option-titre', o.titre));
      if (o.detail) bt.appendChild(el('span', 'o113-q-option-detail', o.detail));
      bt.addEventListener('click', function () { repondre('option', String(i)); });
      liste.appendChild(bt);
    });
    b.appendChild(liste);
    if (q.libre !== false) {
      var f = el('form', 'o113-q-libre'), champ = el('textarea'), ok = el('button', 'ax-btn', T('question.repondre'));
      champ.rows = 2; champ.maxLength = 4000; champ.placeholder = T('question.libre'); champ.setAttribute('aria-label', T('question.libre'));
      ok.type = 'submit'; f.appendChild(champ); f.appendChild(ok);
      f.addEventListener('submit', function (ev) { ev.preventDefault(); if (champ.value.trim()) repondre('texte', champ.value.trim()); });
      b.appendChild(f);
    }
    if (q.passer !== false) {
      var passer = el('button', 'ax-btn ghost', T('question.passer')); passer.type = 'button';
      passer.addEventListener('click', function () { repondre('passer', ''); });
      b.appendChild(passer);
    }
    b.appendChild(statut);
    return b;
  }

  // 5.6.113 (refonte validée par le cabinet) : la carte suffit pour suivre une demande jusqu'au bout, sans aller sur la page du navigateur :
  // état en direct, boutons de la séance (Reprendre, Prendre la main, Arrêter, Se connecter dans une fenêtre normale), question d'Ordalie,
  // file d'attente, réponse (premières lignes, « Lire tout »), sources en liens, documents rangés (à relire), note du dossier ; pastille
  // sur l'icône de la fenêtre de l'agent quand une question attend et que la fenêtre est fermée.
  var FINALS_SEANCE = ['termine', 'arrete', 'erreur', 'limite_atteinte', 'a_verifier'];
  function lienHttps(texte, url) {
    if (!/^https:\/\//.test(url || '')) return el('span', '', texte);
    var a = el('a', '', texte || url); a.href = url; a.target = '_blank'; a.rel = 'noopener noreferrer'; return a;
  }
  function seanceApi(route, corps) {
    return fetch(prefix + '/api440/m5673/' + route, { method: 'POST', credentials: 'same-origin', cache: 'no-store',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }, body: JSON.stringify(corps) }).then(lire);
  }
  function commandes(seance, zoneMessage) {   // fenêtre de l'agent et onglet du dossier : la séance se pilote ici aussi
    var bar = el('p', 'o113-mission-actions o113-seance');
    function faire(promesse) {
      promesse.then(function (x) { zoneMessage.textContent = (x && x.message) || ''; dernier = ''; setTimeout(rafraichir, 600); },
        function (e) { zoneMessage.textContent = e.message; });
    }
    function bouton(texte, cls, action) { var b = el('button', 'ax-btn ' + cls, texte); b.type = 'button'; b.addEventListener('click', action); bar.appendChild(b); return b; }
    var attente = seance.attente || {};
    if (attente.kind && attente.kind !== 'ordalie_question') {
      if (attente.kind === 'connexion' || attente.kind === 'question') {
        zoneMessage.parentNode.insertBefore(el('p', 'o113-seance-connexion', T('seance.connexion')), zoneMessage);
        bouton(T('fenetre.bouton'), 'ghost', function () { faire(post('fenetre_normale', {})); });
      }
      var normale = seance.fenetre_normale && seance.fenetre_normale.etat === 'ouverte';
      var rep = bouton(T('seance.reprendre'), '', function () { faire(seanceApi('decision', { id: seance.id, choix: 'reprendre', reponse: '' })); });
      rep.disabled = !!normale;
    }
    bouton(seance.main ? T('seance.rendre') : T('seance.prendre'), 'ghost', function () { faire(seanceApi('main', { id: seance.id, prendre: seance.main ? '0' : '1' })); });
    bouton(T('seance.arreter'), 'ghost', function () { faire(seanceApi('arreter', { id: seance.id })); });
    return bar;
  }
  function pastille(seance) {
    var lanceur = document.getElementById('ws-ai-launcher'), dock = document.getElementById('ws-ai-dock');
    if (!lanceur) return;
    var attend = !!(seance && seance.attente && FINALS_SEANCE.indexOf(seance.etat) < 0) && !!(dock && dock.hidden);
    var p = lanceur.querySelector('.o113-pastille');
    if (attend && !p) { p = el('span', 'o113-pastille'); p.setAttribute('aria-hidden', 'true'); lanceur.appendChild(p); }
    if (!attend && p) p.remove();
    if (attend) lanceur.setAttribute('data-o113-attente', '1'); else lanceur.removeAttribute('data-o113-attente');
    lanceur.title = attend ? T('pastille') : (lanceur.getAttribute('data-titre-origine') || lanceur.title);
    if (!lanceur.getAttribute('data-titre-origine') && !attend) lanceur.setAttribute('data-titre-origine', lanceur.title);
  }

  var etatPrecedent = {};
  // 5.6.113 : mission « réponses aux courriels par Ordalie » : liste (décocher), « Lancer », avancement « 3/7 », par courriel : brouillon
  // prêt (lien) ou motif, question d'Ordalie en attente ; « Arrêter » arrête après le courriel en cours. Rien n'est jamais envoyé.
  var courrielsEnCours = null;
  function blocCourriels(c) {
    var b = el('section', 'o113-courriels'); b.setAttribute('aria-label', T('courriels.titre'));
    b.appendChild(el('h3', 'o113-mission-titre', T('courriels.titre') + ' · ' + (c.periode_libelle || '')));
    b.appendChild(el('p', 'o113-mission-progression', (c.message || c.etat) + ' · ' + (c.avancement || '')));
    var statut = el('p', 'o113-q-statut'); statut.setAttribute('role', 'status');
    function agir(route, corps) {
      post(route, Object.assign({ mission: c.id }, corps || {})).then(function () { dernier = ''; rafraichir(); }, function (e) { statut.textContent = e.message; });
    }
    var ul = el('ul', 'o113-courriels-liste'), exclus = [];
    (c.items || []).forEach(function (i) {
      if (i.etat === 'exclu') { exclus.push(i); return; }
      var li = el('li', 'o113-courriel'); li.setAttribute('data-etat', i.etat);
      if (c.etat === 'selection' && (i.etat === 'a_traiter' || i.etat === 'decoche')) {
        var lab = el('label', 'm5-check'), cb = el('input'); cb.type = 'checkbox'; cb.checked = !!i.coche;
        cb.addEventListener('change', function () { agir('courriels_cocher', { item: i.id, coche: cb.checked }); });
        lab.appendChild(cb); lab.appendChild(el('span', '', i.expediteur + ' — ' + i.objet)); li.appendChild(lab);
      } else li.appendChild(el('span', 'o113-courriel-objet', i.expediteur + ' — ' + i.objet));
      li.appendChild(el('span', 'o113-courriel-etat', ' · ' + (i.question ? T('courriels.question') : (i.etat_libelle || i.etat)) + (i.motif_message ? ' : ' + i.motif_message : '')));
      if (i.etat === 'brouillon' && i.brouillon) {
        if (/^https:\/\//.test(i.brouillon.lien || '')) { var a = el('a', 'o113-mission-lien', T('courriels.ouvrir_brouillon')); a.href = i.brouillon.lien; a.target = '_blank'; a.rel = 'noopener noreferrer'; li.appendChild(a); }
        if (/^\/(?!\/)/.test(i.brouillon.a_relire || '')) { var r = el('a', 'o113-mission-lien', T('courriels.a_relire')); r.href = prefix + i.brouillon.a_relire; li.appendChild(r); }
      }
      ul.appendChild(li);
    });
    b.appendChild(ul);
    if (exclus.length) {
      var d = el('details', 'o113-courriels-exclus'); d.appendChild(el('summary', '', T('courriels.exclus') + ' (' + exclus.length + ')'));
      var ue = el('ul'); exclus.forEach(function (i) { ue.appendChild(el('li', '', i.expediteur + ' — ' + i.objet + ' : ' + (i.motif_message || i.motif))); });
      d.appendChild(ue); b.appendChild(d);
    }
    var bar = el('p', 'o113-mission-actions');
    if (c.etat === 'selection') {
      var h = new Date(c.depart || '');
      b.appendChild(el('p', 'ax-muted', T('courriels.depart', { heure: isNaN(h) ? '' : h.toLocaleTimeString() })));
      var l = el('button', 'ax-btn', T('courriels.lancer')); l.type = 'button'; l.addEventListener('click', function () { l.disabled = true; agir('courriels_lancer'); }); bar.appendChild(l);
    }
    if (c.etat === 'selection' || c.etat === 'en_cours') {
      var s2 = el('button', 'ax-btn ghost', T('courriels.arreter')); s2.type = 'button'; s2.addEventListener('click', function () { s2.disabled = true; agir('courriels_arreter'); }); bar.appendChild(s2);
    }
    if (bar.childNodes.length) b.appendChild(bar);
    b.appendChild(el('p', 'ax-muted', T('courriels.jamais_envoye')));
    b.appendChild(statut);
    return b;
  }

  function rendre(d, seance, page, demandes) {
    var c = courrielsEnCours;
    var file = (demandes || []).filter(function (x) { return x.etat === 'a_lancer' && (!d || x.id !== d.id); }).length;
    var active = !!(seance && FINALS_SEANCE.indexOf(seance.etat) < 0);
    var cleRendu = JSON.stringify([c, d && d.id, d && d.etat, d && d.suivi, d && d.documents && d.documents.length, file,
                                   seance && seance.etat, seance && seance.main, seance && seance.attente && [seance.attente.kind, seance.attente.demande, seance.attente.question],
                                   seance && seance.fenetre_normale && seance.fenetre_normale.etat]);
    pastille(seance);
    var lignes = document.querySelector('[data-o113-file]');
    if (lignes) { lignes.hidden = !file; lignes.textContent = file ? T('mission.file', { n: file }) : ''; }
    if (d && etatPrecedent[d.id] && ACTIFS.indexOf(etatPrecedent[d.id]) >= 0 && ACTIFS.indexOf(d.etat) < 0 && window.axh567Suivre) window.axh567Suivre();
    if (d) etatPrecedent[d.id] = d.etat;
    if (cleRendu === dernier) return;
    dernier = cleRendu;
    var zoneQuestion = document.querySelector('[data-o113-question]');
    if (zoneQuestion) zoneQuestion.textContent = '';
    panneaux.forEach(function (p) {
      p.textContent = '';
      p.hidden = !d && !c;
      if (c) p.appendChild(blocCourriels(c));
      if (!d) return;
      var lieu = p.getAttribute('data-lieu'), enCours = ACTIFS.indexOf(d.etat) >= 0;
      p.setAttribute('data-etat', d.etat);
      p.appendChild(el('h3', 'o113-mission-titre', enCours ? T('mission.en_cours') : T('mission.derniere')));
      p.appendChild(el('p', 'o113-mission-progression', progression(d)));
      if (enCours && lieu !== 'carte') p.appendChild(el('p', 'ax-muted', T('mission.envoyee')));
      if (d.suivi && d.suivi.phase === 'question' && d.suivi.question && enCours) {
        var q = blocQuestion(d, seance);
        if (lieu === 'carte' && zoneQuestion) zoneQuestion.appendChild(q); else p.appendChild(q);   // page : au-dessus du champ, comme toute confirmation
      }
      if (d.etat === 'a_reprendre' || (d.motif_message && ['echec', 'arretee'].indexOf(d.etat) >= 0)) p.appendChild(el('p', 'ax-muted', d.motif_message || ''));
      if (d.reponse && !enCours) {
        p.appendChild(el('h4', 'o113-mission-sous-titre', T('mission.reponse')));
        p.appendChild(el('p', 'o113-mission-extrait', d.reponse.length > 280 ? d.reponse.slice(0, 279) + '…' : d.reponse));
        if (d.reponse.length > 280) {
          var tout = el('details', 'o113-mission-tout'); tout.appendChild(el('summary', '', T('mission.lire_tout')));
          tout.appendChild(el('div', 'o113-reponse', d.reponse)); p.appendChild(tout);
        }
        if ((d.sources || []).length) {
          var ol = el('ol', 'o113-sources');
          d.sources.forEach(function (s) { var li = el('li'); li.appendChild(lienHttps(s.texte, s.url)); ol.appendChild(li); });
          p.appendChild(ol);
        }
      }
      var docs = (d.documents && d.documents.length) ? d.documents : ((d.document && d.document.chemin) ? [d.document] : []);
      if (docs.length) documents(docs, d.id, p);
      var actions = el('p', 'o113-mission-actions');
      if (d.note && !enCours) {
        var n = el('a', 'o113-mission-note', T('mission.note')); n.href = prefix + '/aujourdhui?note=' + encodeURIComponent(d.note); actions.appendChild(n);
      }
      if (d.recuperable) {
        var r = el('button', 'ax-btn ghost', T('recuperer')); r.type = 'button';
        r.addEventListener('click', function () {
          r.disabled = true;
          post('recuperer', { id: d.id }).then(function (x) { dernier = ''; actions.appendChild(el('span', 'ax-muted', ' ' + (x.message || T('recuperation.lancee')))); rafraichir(); },
            function (e) { r.disabled = false; actions.appendChild(el('span', 'ax-muted', ' ' + e.message)); });
        });
        actions.appendChild(r);
      }
      if (lieu !== 'carte' && page) {
        var a = el('a', 'o113-mission-lien', T('mission.voir_page')); a.href = page + '?ordalie=' + encodeURIComponent(d.id) + '#o113-d' + encodeURIComponent(d.id); actions.appendChild(a);
      }
      if (file && lieu !== 'carte') p.appendChild(el('p', 'ax-muted', T('mission.file', { n: file })));
      if (lieu !== 'carte' && enCours && active) {
        var msg = el('p', 'o113-q-statut'); msg.setAttribute('role', 'status');
        p.appendChild(msg);
        p.insertBefore(commandes(seance, msg), msg);
      }
      if (actions.childNodes.length) p.appendChild(actions);
    });
  }

  function rafraichir() {
    clearTimeout(minuteur);
    if (!panneaux.length) monter();
    if (!panneaux.length) return;
    if (document.hidden) { minuteur = setTimeout(rafraichir, 15000); return; }
    var avecLibelles = !M['ord.titre'];
    fetch(API + 'etat' + (avecLibelles ? '?libelles=1' : ''), { credentials: 'same-origin', cache: 'no-store' }).then(lire).then(function (r) {
      if (r.messages) M = r.messages;
      var actif = r.reglages && r.reglages.actif;
      var d = actif ? choisir(r.demandes || []) : null;
      courrielsEnCours = actif ? (r.courriels || null) : null;
      rendre(d, r.seance, r.page || (prefix + '/navigateur'), r.demandes || []);
      var vif = (d && ACTIFS.indexOf(d.etat) >= 0) || (courrielsEnCours && ['selection', 'en_cours'].indexOf(courrielsEnCours.etat) >= 0);
      minuteur = setTimeout(rafraichir, !actif ? 300000 : (vif ? 3000 : 30000));
    }).catch(function () { panneaux.forEach(function (p) { p.hidden = true; }); minuteur = setTimeout(rafraichir, 60000); });
  }
  function demarrer() {
    monter(); if (panneaux.length) rafraichir();
    var lanceur = document.getElementById('ws-ai-launcher');   // fenêtre ouverte : la pastille disparaît
    if (lanceur) lanceur.addEventListener('click', function () { dernier = ''; setTimeout(rafraichir, 300); });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', demarrer); else demarrer();
  document.addEventListener('visibilitychange', function () { if (!document.hidden) rafraichir(); });
  document.addEventListener('ax113:rafraichir', function () { dernier = ''; rafraichir(); });
  document.addEventListener('ax113:seance', function () { dernier = ''; rafraichir(); });
})();
