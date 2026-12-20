/* AxiorHub 5.6.100 (lot B · P1, R02, R03, R09) — liste « À relire » et lecteur commun.
   Une seule liste à gauche (propositions et brouillons), un lecteur à droite, une barre d'actions fixe. Seule la sélection courante peut
   changer le panneau (numéro de sélection + AbortController) ; une saisie non enregistrée n'est jamais perdue (Enregistrer / Rester /
   Abandonner) ; une décision n'est appliquée à l'écran qu'au reçu du serveur ; un 409 garde le texte. Aucun HTML reçu n'est injecté :
   textContent et textarea.value seulement. Le même lecteur se monte dans la fenêtre d'Aujourd'hui :
   window.AX100.lecteur.monter(hote, {id, retour}) → {fermer()}.
   5.6.101 (lot R · R01-R05) : la même liste reçoit les brouillons Gmail, les documents produits et les notes de l'IA ; onglets, libellés et
   commandes viennent du serveur (Valider, Rejeter avec motif, Demander une correction à l'IA, décider d'une proposition, Ouvrir) ; filtres
   par source et par type, mémorisés par personne (POST). Contrat lecteur → mesure : `ax101:ouvert` {type} quand un élément prêt est affiché,
   `ax101:decide` {type, commande} après une décision acceptée par le serveur ; jamais d'identifiant, d'objet ni de texte. */
(function (racine) {
  /* 5.6.103 : les remarques du lecteur (dossier, destinataires, motifs) ne prennent plus la hauteur du projet : deux lignes, puis « Plus de détails ». */
  function ajusterMeta(meta) {
    if (!meta || !meta.parentNode) return;
    var b = meta.nextElementSibling;
    if (!b || !b.hasAttribute('data-ax100-plus')) {
      b = document.createElement('button');
      b.type = 'button'; b.className = 'ax-btn ghost ax100-plus'; b.setAttribute('data-ax100-plus', '');
      b.addEventListener('click', function () {
        var ouvert = meta.classList.toggle('ax100-meta-ouverte');
        b.setAttribute('aria-expanded', ouvert ? 'true' : 'false');
        b.textContent = ouvert ? 'Moins de détails' : 'Plus de détails';
      });
      meta.parentNode.insertBefore(b, meta.nextSibling);
    }
    meta.classList.remove('ax100-meta-ouverte');
    b.setAttribute('aria-expanded', 'false');
    b.textContent = 'Plus de détails';
    b.hidden = true;
    if (!meta.textContent) return;
    var mesurer = function () {   /* hauteur du texte entier (copie hors écran, sans limite de lignes) comparée à deux lignes */
      var lh = parseFloat(getComputedStyle(meta).lineHeight) || 20, copie = meta.cloneNode(true);
      copie.classList.add('ax100-meta-ouverte');
      copie.style.cssText = 'position:absolute;visibility:hidden;max-block-size:none;inline-size:' + meta.clientWidth + 'px';
      meta.parentNode.appendChild(copie);
      var trop = meta.clientWidth > 0 && copie.scrollHeight > lh * 2.5;
      copie.remove();
      b.hidden = !trop;
    };
    if (window.requestAnimationFrame) requestAnimationFrame(mesurer); else mesurer();
  }

  'use strict';
  var AX100 = racine.AX100 = racine.AX100 || {};
  if (AX100.lecteur) return;

  var TEXTES = {
    introuvable: 'Cet élément n’est plus accessible.',
    chargement_impossible: 'Ouverture impossible pour le moment. Réessayez.',
    version_perimee: 'Ce projet a changé depuis son ouverture. Votre saisie est conservée ; rouvrez le projet pour voir la version actuelle.',
    source_indisponible: 'Source momentanément indisponible. Le projet reste lisible ; réessayez.',
    decision_non_confirmee: 'Décision non confirmée par le serveur. Votre texte est conservé ; vous pouvez réessayer sans risque de doublon.',
    sauvegarde_non_confirmee: 'Enregistrement non confirmé. Votre texte reste à l’écran.',
    enregistre: 'Texte enregistré. La réponse reste à relire.',
    retenu: 'Version relue retenue. Rien n’est envoyé ni déposé.',
    ecarte: 'Écarté. Le courriel reçu et ses pièces restent dans la messagerie.',
    reporte: 'Reporté pour vous seul.',
    depose: 'Mis dans vos brouillons et relu dans la messagerie. Rien n’est envoyé.',
    a_verifier: 'Dépôt incertain : vérifiez la messagerie avant toute nouvelle demande. Le projet reste affiché.',
    en_cours: 'Un dépôt de ce projet est déjà en cours.',
    role_insuffisant: 'Votre compte ne permet pas cette action.',
    fin: 'Tout est relu dans ce filtre.',
    liste_impossible: 'La liste n’a pas pu être chargée. Réessayez.',
    correction_demandee: 'Correction demandée à l’IA : la proposition (avant/après) apparaîtra sous « Propositions de l’IA ». Rien n’est modifié sans votre décision.',
    appliquee: 'Proposition appliquée : la nouvelle version du document est à relire.',
    refusee: 'Proposition refusée. Le document n’a pas changé.',
    editeur: 'Le document est ouvert dans l’éditeur : la proposition attend sa fermeture.',
    conflit_edition_concurrente: 'Le document a changé pendant ce temps : la proposition n’a pas été appliquée et rien n’a été écrasé.',
    motif_requis: 'Indiquez le motif du rejet (3 caractères au moins).',
    instruction_invalide: 'Décrivez la correction souhaitée (3 caractères au moins).'
  };
  /* Contrat lecteur → mesure (feuille 5.6.101) : type de l'élément seulement, jamais d'identifiant, d'objet ni de texte. */
  var TYPE_CONTRAT = { proposition: 'courriel', imap: 'courriel', gmail: 'gmail', document: 'document', note_ia: 'note_ia' };
  var DECISIONS = ['retenir', 'ecarter', 'reporter', 'valider', 'rejeter'];
  function emettreDefaut(nom, detail) {
    try {
      if (typeof document !== 'undefined' && typeof racine.CustomEvent === 'function') document.dispatchEvent(new racine.CustomEvent(nom, { detail: detail }));
    } catch (e) { /* écouteur en erreur : la relecture continue */ }
  }

  /* ---------------------------------------------------------------------------------------------- contrôleur (sans DOM) */
  function creerLecteur(o) {
    var api = o.api, ui = o.ui, confirmerBrouillon = o.confirmerBrouillon, nouvelleCle = o.nouvelleCle;
    var emettre = o.emettre || emettreDefaut;
    var typeDe = function (d) { return TYPE_CONTRAT[d && d.type] || ''; };
    var seq = 0, requete = null, projet = null, texte = '', enCours = false, decision = null;
    var onglet = 'projet', reqOnglet = null, seqOnglet = 0, chargement = false;
    /* 5.6.124 : fins de ligne comparées sans distinction (\r\n de la version enregistrée, \n de la zone de saisie) : un texte non retouché
       n'était plus « modifié » à tort, ce qui faisait demander de confirmer l'abandon d'un brouillon intact (P100r sur une machine lente). */
    var nl = function (v) { return String(v == null ? '' : v).replace(/\r\n?/g, '\n'); };
    var sale = function () { return Boolean(projet && nl(texte) !== nl(projet.corps)); };
    var annonce = function (code, texte) { ui.annoncer(code, texte); };
    var abandonner = function (r) { if (r) { try { r.abort(); } catch (e) { /* déjà terminée */ } } };
    var invalider = function () { ++seq; ++seqOnglet; abandonner(requete); abandonner(reqOnglet); };
    var oublier = function () { projet = null; texte = ''; decision = null; };

    /* 5.6.118 (lot F, F1) : changement de sélection ou fermeture avec une saisie non enregistrée : enregistrement d'abord (o.sauverAvant,
       fourni par la page) ; la question « Enregistrer / Rester / Abandonner » ne vient qu'en cas d'échec. */
    async function sauvee() {
      if (!sale() || !o.sauverAvant) return false;
      try { return Boolean(await o.sauverAvant()); } catch (e) { return false; }
    }
    async function ouvrir(id, options) {
      var forcer = Boolean(options && options.forcer), silencieux = Boolean(options && options.silencieux);
      if (enCours) return false;
      if (sale() && !forcer && !(await sauvee()) && !(await confirmerBrouillon('changer'))) return false;
      if (enCours) return false;
      invalider();
      var ticket = seq;
      requete = new AbortController();
      chargement = true;
      ui.attendre(id);
      try {
        var data = await api.detail(id, requete.signal);
        if (ticket !== seq || !data || data.id !== id) return false;          // réponse d'une sélection abandonnée : ignorée
        projet = data; texte = data.corps || ''; decision = null; onglet = 'projet';
        ui.rendre(data);
        if (!silencieux && typeDe(data)) emettre('ax101:ouvert', { type: typeDe(data) });   // élément prêt, texte affiché
        return true;
      } catch (err) {
        if (ticket !== seq || (err && err.name === 'AbortError')) return false;
        if (err && err.status === 404) {                                       // droits retirés ou objet disparu : rien ne reste affiché
          oublier();
          ui.retirerContenu();
        }
        annonce(err && err.status === 404 ? 'introuvable' : 'chargement_impossible');
        return false;
      } finally {
        if (ticket === seq) { chargement = false; ui.finAttente(); }
      }
    }

    function saisir(valeur) {
      if (!projet || enCours || chargement) return false;
      if (texte !== valeur) decision = null;
      texte = valeur;
      return true;
    }

    async function voirSection(section) {
      if (!projet || chargement || ['projet', 'message', 'pieces', 'sources', 'propositions'].indexOf(section) < 0) return;
      onglet = section;
      abandonner(reqOnglet);
      var n = ++seqOnglet;
      ui.selectionnerOnglet(section);                                          // la zone de saisie reste montée, seulement masquée
      if (section === 'projet') return;
      reqOnglet = new AbortController();
      var id = projet.id, revision = projet.revision;
      try {
        var data = await api.section(id, revision, section, reqOnglet.signal);
        if (n === seqOnglet && projet && projet.id === id && onglet === section) ui.rendreSection(section, data);
      } catch (err) {
        if (n !== seqOnglet || (err && err.name === 'AbortError')) return;
        if (err && err.status === 404) {
          invalider(); oublier(); ui.retirerContenu(); annonce('introuvable');
        } else annonce(err && err.status === 409 ? 'version_perimee' : 'source_indisponible');
      }
    }

    function commandeDe(id, route, req, signatureExtra) {                     // même demande = même clé (nouvel essai sans doublon)
      var signature = JSON.stringify([id, route, req, signatureExtra || '']);
      if (!decision || decision.signature !== signature) decision = { signature: signature, cle: nouvelleCle() };
      var cmd = {}; Object.keys(req).forEach(function (k) { cmd[k] = req[k]; }); cmd.cle = decision.cle;
      return cmd;
    }
    async function executer(id, route, req, signatureExtra, discret) {
      var cmd = commandeDe(id, route, req, signatureExtra);
      enCours = true;
      if (!discret) { invalider(); ui.bloquerCommandes(true); }               // un chargement lancé avant l'action ne repeint plus le panneau
      try {
        return { recu: await api.commande(id, route, cmd) };
      } catch (err) {
        if (discret) return { erreur: err };                                   // enregistrement automatique : la ligne d'état le dit
        if (err && err.status === 404) {
          oublier(); ui.retirerContenu(); annonce('introuvable');
        } else if (err && err.status === 403) {
          annonce('role_insuffisant');
        } else {
          if (err && err.status === 409 && err.code === 'conflit_edition_concurrente') annonce('conflit_edition_concurrente', err.message);
          else if (err && err.status === 422 && err.code && TEXTES[err.code]) annonce(err.code, err.message);
          else annonce(err && err.status === 409 ? 'version_perimee' : 'decision_non_confirmee');   // texte et sélection restent ; même clé au nouvel essai
        }
        return { erreur: err };
      } finally {
        enCours = false;
        if (!discret) ui.bloquerCommandes(false);
      }
    }

    async function apresRecu(id, recu, type, commande) {
      if (!recu || recu.etat === 'en_cours' || recu.etat === 'a_verifier') {
        annonce(recu ? recu.etat : 'decision_non_confirmee', recu && recu.message);   // aucune disparition avant la preuve d'un effet externe
        return false;
      }
      if (type) emettre('ax101:decide', { type: type, commande: commande });   // décision acceptée par le serveur
      oublier();
      ui.retirerContenu();
      var suivant = await ui.appliquerRecu(id, recu);                          // première ligne encore visible dans la même liste filtrée
      annonce(recu.etat, recu.message);
      if (suivant) await ouvrir(suivant, { forcer: true });
      else ui.aucunSuivant();
      return true;
    }

    /* 5.6.118 : un enregistrement automatique (parti à la sortie du champ, juste avant le clic) n'écarte plus la décision : elle attend sa
       fin, puis part sur la version enregistrée (révision relue). Avant, le clic sur « Valider » était ignoré sans un mot. */
    var sauvegardeDiscrete = null;
    async function attendreSauvegarde() {
      for (var n = 0; n < 3 && sauvegardeDiscrete; n += 1) {
        try { await sauvegardeDiscrete; } catch (e) { /* l'état de la sauvegarde est dit par sa ligne d'état */ }
      }
    }

    async function decider(action, jusqu_a, options) {
      await attendreSauvegarde();
      if (enCours || chargement || !projet || DECISIONS.indexOf(action) < 0) return false;
      var motif = String((options && options.motif) || '').trim();
      if (action === 'rejeter' && motif.length < 3) { annonce('motif_requis'); return false; }
      var id = projet.id, type = typeDe(projet);
      if (action !== 'retenir' && sale() && !(options && options.abandonConfirme)) {
        if (!(await confirmerBrouillon(action))) return false;
      }
      if (!projet || projet.id !== id || enCours || chargement) return false;
      var req = { action: action, revision: projet.revision };                 // version relue APRÈS un éventuel enregistrement
      if (action === 'retenir') req.corps = texte;
      if (action === 'reporter') req.jusqu_a = jusqu_a;
      if (action === 'rejeter') req.motif = motif;
      var sortie = await executer(id, 'decision', req);
      if (sortie.erreur) return false;
      return apresRecu(id, sortie.recu, type, action);
    }

    async function corriger(instruction, zone) {
      await attendreSauvegarde();
      if (enCours || chargement || !projet || (projet.actions || []).indexOf('corriger') < 0) return false;
      instruction = String(instruction || '').trim();
      if (instruction.length < 3) { annonce('instruction_invalide'); return false; }
      var id = projet.id;
      var sortie = await executer(id, 'corriger', { revision: projet.revision, instruction: instruction, zone: String(zone || '') });
      if (sortie.erreur || !sortie.recu) return false;
      annonce('correction_demandee', sortie.recu.message);                     // l'élément reste ouvert : rien n'est modifié
      if (projet && projet.id === id) voirSection('propositions');
      return true;
    }

    async function deciderProposition(proposition, choix) {
      await attendreSauvegarde();
      if (enCours || chargement || !projet || ['accepter', 'refuser'].indexOf(choix) < 0) return false;
      var id = projet.id;
      var sortie = await executer(id, 'proposition', { revision: projet.revision, proposition: String(proposition), decision: choix });
      if (sortie.erreur || !sortie.recu) return false;
      var recu = sortie.recu;
      if (recu.etat === 'appliquee') {                                         // nouvelle version : rouverte, toujours à relire
        await ouvrir(id, { forcer: true, silencieux: true });
        annonce('appliquee', recu.message);
      } else {
        annonce(recu.etat, recu.message);
        if (projet && projet.id === id) voirSection('propositions');
      }
      return true;
    }

    async function deposer() {
      await attendreSauvegarde();
      if (enCours || chargement || !projet || (projet.actions || []).indexOf('deposer') < 0) return false;
      var id = projet.id, type = typeDe(projet);
      var req = { revision: projet.revision, corps: texte };                   // texte et destinataires relus, gelés par le serveur
      var sortie = await executer(id, 'deposer', req);
      if (sortie.erreur) return false;
      return apresRecu(id, sortie.recu, type, 'deposer');
    }

    /* options.discret (5.6.118, enregistrement automatique) : ni blocage des commandes, ni nouveau rendu du panneau, ni annonce ; rend
       {ok, recu, erreur, ignore} au lieu d'un booléen (la ligne d'état commune dit « Enregistré à … », « Hors connexion… » ou l'erreur). */
    function enregistrer(options) {
      var p = enregistrerMaintenant(options);
      if (options && options.discret) {
        sauvegardeDiscrete = p;
        var fin = function () { if (sauvegardeDiscrete === p) sauvegardeDiscrete = null; };
        p.then(fin, fin);
      }
      return p;
    }
    async function enregistrerMaintenant(options) {
      var discret = Boolean(options && options.discret);
      var rendu = function (ok, extra) { return discret ? Object.assign({ ok: ok }, extra || {}) : ok; };
      if (!projet || enCours || chargement) return rendu(false, { ignore: true });
      if (!sale()) return rendu(true, { ignore: true });
      var id = projet.id, corps = texte, revision = projet.revision;
      var sortie = await executer(id, 'enregistrer', { revision: revision, corps: corps }, '', discret);
      if (sortie.erreur) return rendu(false, { erreur: sortie.erreur });
      var recu = sortie.recu;
      if (recu && (recu.etat === 'a_verifier' || recu.etat === 'en_cours')) { annonce(recu.etat); return rendu(false, { erreur: Object.assign(new Error(TEXTES[recu.etat] || recu.etat), { status: 202 }) }); }
      if (!recu || recu.id !== id || !recu.revision || typeof recu.corps !== 'string') {
        annonce('sauvegarde_non_confirmee');
        return rendu(false, { erreur: Object.assign(new Error(TEXTES.sauvegarde_non_confirmee), { status: 200 }) });
      }
      if (!projet || projet.id !== id) return rendu(false, { ignore: true });
      var saisieDepuis = texte;                                                // saisie poursuivie pendant l'envoi : conservée
      projet = Object.assign({}, projet, { revision: recu.revision, corps: recu.corps });
      texte = saisieDepuis === corps ? recu.corps : saisieDepuis;
      decision = null;
      if (discret) { if (ui.majModifier) ui.majModifier(sale()); return rendu(true, { recu: recu }); }
      ui.rendre(projet, { texte: texte });
      annonce('enregistre', recu.message);
      return true;
    }
    /* 5.6.118 (lot F) : conflit (409) — version en place relue pour la comparaison, puis choix de la personne. */
    function versionActuelle() { return projet ? api.detail(projet.id) : Promise.reject(new Error('introuvable')); }
    function adopter(d) {                                                      // « Reprendre le texte enregistré ailleurs »
      if (!projet || !d || d.id !== projet.id) return false;
      projet = d; texte = d.corps || ''; decision = null;
      ui.rendre(d);
      return true;
    }
    function rebaser(d) {                                                      // « Garder mon texte » : la version vue devient la base
      if (!projet || !d || d.id !== projet.id) return false;
      projet = Object.assign({}, projet, { revision: d.revision, corps: d.corps });
      decision = null;
      return true;
    }
    function commandeEnregistrement() {                                        // envoi à la fermeture de l'onglet (même clé ensuite)
      // 5.6.118 (lot L) : un enregistrement encore en cours à la fermeture (parti à la sortie du champ) peut être coupé par le départ de la
      // page : la commande est renvoyée en keepalive (même numéro de commande : le serveur ne l'applique qu'une fois)
      if (!projet || chargement || !sale()) return null;
      return { id: projet.id, cmd: commandeDe(projet.id, 'enregistrer', { revision: projet.revision, corps: texte }, '') };
    }

    async function fermer() {
      if (enCours || (sale() && !(await sauvee()) && !(await confirmerBrouillon('fermer'))) || enCours) return false;
      invalider();
      chargement = false;
      oublier();
      ui.fermerEtRestaurer();
      return true;
    }

    /* 5.6.122 : réponse préparée déposée dans Brouillons par « Envoyer… » (v56111-envoi-relecture.js) : même suite qu'après « Mettre dans
       mes brouillons » (reçu du serveur, rangement, élément suivant). */
    async function apresDepot(id, recu) {
      if (!projet || projet.id !== id || !recu || recu.id !== id) return false;
      return apresRecu(id, recu, typeDe(projet), 'deposer');
    }

    return { ouvrir: ouvrir, saisir: saisir, voirSection: voirSection, decider: decider, deposer: deposer, apresDepot: apresDepot, enregistrer: enregistrer,
             corriger: corriger, deciderProposition: deciderProposition, fermer: fermer, sale: sale, projet: function () { return projet; }, occupe: function () { return enCours || chargement; },
             versionActuelle: versionActuelle, adopter: adopter, rebaser: rebaser, commandeEnregistrement: commandeEnregistrement, texte: function () { return texte; } };
  }

  function creerApi(o) {
    var base = (o.prefix || '') + '/api440/m56100/relecture';
    var fetcher = o.fetcher || racine.fetch.bind(racine);
    async function demande(path, options) {
      options = options || {};
      var headers = { 'Accept': 'application/json' };
      Object.keys(options.headers || {}).forEach(function (k) { headers[k] = options.headers[k]; });
      var init = { credentials: 'same-origin', cache: 'no-store', redirect: 'error', headers: headers };
      ['method', 'body', 'signal'].forEach(function (k) { if (options[k] !== undefined) init[k] = options[k]; });
      var r = await fetcher(base + path, init);
      if (!r.ok) {
        var ex = new Error('requete_non_confirmee');
        ex.status = r.status;
        try { var corps = await r.json(); ex.code = corps.error; ex.message = corps.message || ex.message; } catch (e) { /* corps illisible */ }
        throw ex;
      }
      return r.json();
    }
    var idPath = function (id) { return '/' + encodeURIComponent(id); };
    return {
      liste: function (params, signal) { return demande('?' + new URLSearchParams(params).toString(), { signal: signal }); },
      detail: function (id, signal) { return demande(idPath(id), { signal: signal }); },
      section: function (id, rev, section, signal) {
        return demande(idPath(id) + '/' + section + '?' + new URLSearchParams({ revision: rev }).toString(), { signal: signal });
      },
      commande: function (id, route, cmd) {
        return demande(idPath(id) + '/' + route, { method: 'POST', body: JSON.stringify(cmd),
          headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': o.csrf || '' } });
      },
      retirerDates: function (cle, ids) {                                       // 5.6.127 (lot AP) : après confirmation
        return demande('/dates-douteuses', { method: 'POST', body: JSON.stringify({ cle: cle, ids: ids, confirme: true }),
          headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': o.csrf || '' } });
      },
      ecarterNotesAxiorhub: function (cle) {                                    // 5.6.127 (lot NA) : geste exprès, en lot
        return demande('/notes-axiorhub', { method: 'POST', body: JSON.stringify({ cle: cle }),
          headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': o.csrf || '' } });
      },
      filtre: function (source) {                                               // préférence de la personne (POST, jamais au GET)
        return demande('/filtres', { method: 'POST', body: JSON.stringify({ source: source }),
          headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': o.csrf || '' } });
      }
    };
  }

  /* ---------------------------------------------------------------------------------------------- outils DOM */
  function el(tag, attrs, enfants) {
    var n = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      if (k === 'text') n.textContent = attrs[k];
      else if (attrs[k] !== null && attrs[k] !== undefined && attrs[k] !== false) n.setAttribute(k, attrs[k] === true ? '' : attrs[k]);
    });
    (enfants || []).forEach(function (c) { if (c) n.appendChild(c); });
    return n;
  }

  function nouvelleCle() {
    var octets = new Uint8Array(16);
    racine.crypto.getRandomValues(octets);
    return Array.prototype.map.call(octets, function (b) { return ('0' + b.toString(16)).slice(-2); }).join('');
  }

  function echeanceReport(choix, maintenant) {
    var d = new Date(maintenant || Date.now());
    var cible = new Date(d.getTime());
    if (choix === 'apres_midi') {
      cible.setHours(14, 0, 0, 0);
      if (cible <= d) cible = new Date(d.getTime() + 3 * 3600 * 1000);
    } else if (choix === 'lundi') {
      cible.setDate(d.getDate() + (((8 - d.getDay()) % 7) || 7));
      cible.setHours(9, 0, 0, 0);
    } else {
      cible.setDate(d.getDate() + 1);
      cible.setHours(9, 0, 0, 0);
    }
    return Math.floor(cible.getTime() / 1000);
  }

  var GABARIT = [
    '<header class="ax100-entete"><button type="button" class="ax-btn ghost ax100-retour" data-ax100-retour>Retour à la liste</button>',
    '<h2 data-ax100-sujet tabindex="-1">Ouverture…</h2><p class="ax100-meta" data-ax100-meta></p>',
    '<div class="ax100-onglets" role="group" aria-label="Affichage">',
    '<button type="button" class="ax-btn ghost" data-section="projet" aria-pressed="true">Projet de réponse</button>',
    '<button type="button" class="ax-btn ghost" data-section="message" aria-pressed="false">Message reçu</button>',
    '<button type="button" class="ax-btn ghost" data-section="pieces" aria-pressed="false">Pièces</button>',
    '<button type="button" class="ax-btn ghost" data-section="sources" aria-pressed="false">Sources</button>',
    '<button type="button" class="ax-btn ghost" data-section="propositions" aria-pressed="false" hidden>Propositions de l’IA</button>',
    '<a class="ax-btn ghost ax100-plein" data-ax100-plein hidden href="#">Ouvrir en pleine page</a></div>',
    '<section class="ax118-completer" data-ax118-completer hidden></section></header>',   /* 5.6.118 (lot H, H1) */
    '<div class="ax100-corps" data-ax100-corps data-vue-texte="projet"><div class="ax100-projet" data-ax100-projet>',
    '<label data-ax100-label-texte>Texte du projet</label><textarea data-ax100-texte rows="12" spellcheck="true" readonly></textarea></div>',
    '<div class="ax100-secondaire" data-ax100-secondaire tabindex="0" hidden></div></div>',
    '<footer class="ax100-actions" data-ax100-actions><p role="status" aria-live="polite" class="ax100-statut" data-ax100-statut></p>',
    '<div class="ax101-panneau" data-ax101-motif hidden><label data-ax101-label-motif>Motif du rejet (obligatoire)</label>',
    '<textarea data-ax101-motif-texte rows="2" maxlength="500"></textarea>',
    '<button type="button" class="ax-btn" data-ax101-confirmer-rejet>Rejeter la note</button></div>',
    '<div class="ax101-panneau" data-ax101-correction hidden><label data-ax101-label-instruction>Correction souhaitée</label>',
    '<textarea data-ax101-instruction rows="3" maxlength="2000"></textarea>',
    '<label data-ax101-label-zone>Passage visé (facultatif)</label><input data-ax101-zone maxlength="4000">',
    '<p class="ax101-note">Le texte avant/après sera montré pour décision ; rien n’est modifié sans vous.</p>',
    '<button type="button" class="ax-btn" data-ax101-demander-correction>Demander la proposition</button></div>',
    '<button type="button" class="ax-btn" data-action="valider" data-ax101-optionnel disabled hidden>Valider</button>',
    '<button type="button" class="ax-btn ghost" data-action="enregistrer" disabled>Enregistrer</button>',
    '<button type="button" class="ax-btn" data-action="retenir" disabled>Valider</button>',
    '<button type="button" class="ax-btn ghost" data-action="ecarter" disabled>Écarter</button>',
    '<span class="ax100-report"><button type="button" class="ax-btn ghost" data-action="reporter" aria-expanded="false" disabled>Reporter</button>',
    '<span class="ax100-report-choix" data-ax100-report hidden role="group" aria-label="Reporter jusqu’à">',
    '<button type="button" class="ax-btn ghost" data-report="apres_midi">Cet après-midi (14 h)</button>',
    '<button type="button" class="ax-btn ghost" data-report="demain">Demain 9 h</button>',
    '<button type="button" class="ax-btn ghost" data-report="lundi">Lundi 9 h</button></span></span>',
    '<button type="button" class="ax-btn ghost" data-action="rejeter" data-ax101-optionnel aria-expanded="false" disabled hidden>Rejeter avec motif</button>',
    '<button type="button" class="ax-btn ghost" data-action="corriger" data-ax101-optionnel aria-expanded="false" disabled hidden>Demander une correction à l’IA</button>',
    '<a class="ax-btn ghost" data-ax101-ouvrir hidden href="#">Ouvrir</a>',
    '<a class="ax-btn ghost" data-ax111-portail hidden href="#">Préparer l’envoi sur le portail</a>',   /* 5.6.111 (lot P) : brouillon de conclusions */
    '<button type="button" class="ax-btn ghost ax100-deposer" data-action="deposer" disabled hidden>Mettre dans mes brouillons</button>',
    '<div class="ax118-pourquoi" data-ax118-pourquoi hidden><p class="ax118-raison" data-ax118-raison></p>',   /* 5.6.118 (lot H, H3) */
    '<details class="ax118-details" data-ax118-details><summary>Pourquoi cette proposition ?</summary><div data-ax118-detail></div></details></div>',
    '</footer>'
  ].join('');

  /* ---------------------------------------------------------------------------------------------- 5.6.118 (lot H, H1 et H3)
     « Pourquoi cette proposition ? » et carte « Informations à compléter ». Le serveur rend un contrat fermé, recalculé à chaque
     ouverture (droits et passages relus) ; le client le relit encore : au plus cinq éléments, aucun pourcentage dans la raison ni
     les libellés, aucun passage qui annonce une confiance chiffrée, aucune clé de raisonnement ou de score. Tout est écrit avec
     textContent ; un passage s'ouvre par la route existante (m56117/citations/passage), qui relit les droits à l'ouverture. */
  var CLES_INTERDITES = /^(thinking|reasoning|raisonnement|pensee|chain_of_thought|confidence|confiance|score|scores|probabilit[ey]s?|probabilites?|logprobs?|certitude)$/i;
  var POURCENT = /\d\s*(%|pour\s*cent\b)/i;
  var CONFIANCE = /(confian|probab|certitu|fiabilit|score)[^\d]{0,40}\d{1,3}(?:[.,]\d+)?\s*(%|pour\s*cent)|\d{1,3}(?:[.,]\d+)?\s*(%|pour\s*cent)[^\d]{0,30}(confian|probab|certitu|fiabilit)/i;
  var compteur118 = 0;
  function chaine(v, max) { return typeof v === 'string' ? v.slice(0, max || 400) : ''; }
  function sansCles(o) {
    if (!o || typeof o !== 'object') return o;
    if (Array.isArray(o)) return o.map(sansCles);
    var out = {};
    Object.keys(o).forEach(function (k) { if (!CLES_INTERDITES.test(k)) out[k] = sansCles(o[k]); });
    return out;
  }
  function modelePourquoi(brut) {
    if (!brut || typeof brut !== 'object' || Array.isArray(brut)) return null;
    var p = sansCles(brut);
    var raison = chaine(p.raison, 300);
    if (!raison || POURCENT.test(raison)) return null;
    var elements = (Array.isArray(p.elements) ? p.elements : []).filter(function (x) {
      return x && typeof x === 'object' && chaine(x.libelle) && !POURCENT.test(x.libelle) && !(x.passage && CONFIANCE.test(chaine(x.passage.texte)));
    }).slice(0, 5).map(function (x) {
      var ps = x.passage && typeof x.passage === 'object' ? x.passage : null;
      var ouvrir = ps && ps.ouvrir && typeof ps.ouvrir === 'object' && ps.ouvrir.route === 'm56117/citations/passage' ? ps.ouvrir : null;
      return { libelle: chaine(x.libelle, 200), passage: ps ? { texte: chaine(ps.texte, 320), emplacement: chaine(ps.emplacement, 80), ouvrir: ouvrir } : null };
    });
    var regle = chaine(p.regle, 300);
    return { raison: raison, elements: elements, regle: POURCENT.test(regle) ? '' : regle,
             manque: (Array.isArray(p.manque) ? p.manque : []).filter(function (m) { return chaine(m) && !POURCENT.test(m); }).slice(0, 5).map(function (m) { return chaine(m, 200); }),
             decision: chaine(p.decision_attendue, 200), refusees: Math.max(0, parseInt(p.refusees, 10) || 0) };
  }
  function modeleCompleter(brut) {
    if (!brut || typeof brut !== 'object' || !Array.isArray(brut.champs)) return null;
    var champ = function (c) {
      return { cle: chaine(c.cle, 80), libelle: chaine(c.libelle, 300), niveau: c.niveau === 'indispensable' ? 'indispensable' : 'facultatif',
               etapes: (c.etapes || []).map(function (x) { return chaine(x, 120); }).filter(Boolean), etat: chaine(c.etat, 20),
               suggestions: (c.suggestions || []).slice(0, 12).map(function (s) { return { valeur: chaine(s.valeur, 400), libelle: chaine(s.libelle, 300), sources: (s.sources || []).map(function (x) { return chaine(x, 200); }) }; }),
               type: chaine(c.type, 20), maxi: Math.min(4000, parseInt(c.maxi, 10) || 300), aide: chaine(c.aide, 300), version: c.version, peut: c.peut_repondre !== false };
    };
    var champs = brut.champs.filter(function (c) { return c && c.cle; }).map(champ), autres = (brut.autres || []).filter(function (c) { return c && c.cle; }).map(champ);
    if (!champs.length && !autres.length) return null;
    return { dossier: chaine(brut.dossier, 120), etape: chaine(brut.etape, 40), etapeLibelle: chaine(brut.etape_libelle, 120), mission: chaine(brut.mission, 120),
             portees: (brut.portees || []).filter(function (x) { return x && (x.valeur === 'mission' || x.valeur === 'dossier'); }),
             portee: brut.portee === 'mission' ? 'mission' : 'dossier', champs: champs, autres: autres };
  }
  function appel118(chemin, init) {
    init = init || {};
    var headers = { 'Accept': 'application/json' };
    if (init.body) { headers['Content-Type'] = 'application/json'; headers['X-CSRF-Token'] = meta('axiorhub-csrf'); }
    return racine.fetch((meta('axiorhub-prefix') || '') + '/api440/' + chemin, { method: init.method || 'GET', body: init.body, headers: headers,
                        credentials: 'same-origin', cache: 'no-store', redirect: 'error' }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (corps) {
        if (!r.ok) { var ex = new Error(corps.message || 'requete_non_confirmee'); ex.code = corps.error; throw ex; }
        return corps;
      });
    });
  }
  function rendrePourquoi(bloc, brut) {
    var m = modelePourquoi(brut);
    var raison = bloc.querySelector('[data-ax118-raison]'), detail = bloc.querySelector('[data-ax118-detail]'), det = bloc.querySelector('[data-ax118-details]');
    detail.textContent = '';
    if (det) det.open = false;
    bloc.hidden = !m;
    if (!m) { raison.textContent = ''; return; }
    raison.textContent = m.raison;
    if (m.elements.length) {
      detail.appendChild(el('p', { 'class': 'ax118-sous-titre', text: 'Éléments déterminants' }));
      var ol = el('ol', { 'class': 'ax118-elements' });
      m.elements.forEach(function (x) {
        var li = el('li', {}, [el('strong', { text: x.libelle })]);
        if (x.passage) {
          if (x.passage.emplacement) li.appendChild(el('span', { 'class': 'ax118-emplacement', text: x.passage.emplacement }));
          if (x.passage.texte) li.appendChild(el('q', { 'class': 'ax118-passage', text: x.passage.texte }));
          if (x.passage.ouvrir) {
            var zone = el('div', { 'class': 'ax118-lu', role: 'status', 'aria-live': 'polite' });
            var b = el('button', { type: 'button', 'class': 'ax-btn ghost ax118-ouvrir', text: 'Ouvrir le passage' });
            b.addEventListener('click', function () {
              b.disabled = true; zone.textContent = 'Chargement…';
              var o = x.passage.ouvrir;
              appel118('m56117/citations/passage?' + new URLSearchParams({ d: o.d || '', c: JSON.stringify(o.c || {}) }).toString()).then(function (r) {
                zone.textContent = '';
                if (r.note) zone.appendChild(el('p', { 'class': 'ax-muted', text: r.note }));
                if (r.etat === 'retrouvee' && r.citation && r.citation.extrait) zone.appendChild(el('blockquote', { 'class': 'ax118-cite', text: r.citation.extrait }));
                if (r.fichier_url) zone.appendChild(el('a', { href: r.fichier_url, 'class': 'ax118-lien', target: '_blank', rel: 'noopener', text: 'Ouvrir la pièce' }));
              }, function (ex) { zone.textContent = ex.message || 'Passage non disponible.'; }).then(function () { b.disabled = false; });
            });
            li.appendChild(b); li.appendChild(zone);
          }
        }
        ol.appendChild(li);
      });
      detail.appendChild(ol);
    } else {
      detail.appendChild(el('p', { 'class': 'ax-muted', text: 'Aucun passage source vérifiable pour cet élément.' }));
    }
    var dl = el('dl', { 'class': 'ax118-dl' });
    if (m.regle) { dl.appendChild(el('dt', { text: 'Règle retenue' })); dl.appendChild(el('dd', { text: m.regle })); }
    if (m.manque.length) {
      dl.appendChild(el('dt', { text: 'Ce qui manque' }));
      dl.appendChild(el('dd', {}, [el('ul', {}, m.manque.map(function (x) { return el('li', { text: x }); }))]));
    }
    if (m.decision) { dl.appendChild(el('dt', { text: 'Décision attendue' })); dl.appendChild(el('dd', { text: m.decision })); }
    detail.appendChild(dl);
    if (m.refusees) detail.appendChild(el('p', { 'class': 'ax100-limite', text: m.refusees + ' source(s) retirée(s) : droits, version ou passage non vérifiés.' }));
  }
  function rendreCompleter(carte, brut, d) {
    var m = modeleCompleter(brut);
    carte.textContent = '';
    carte.hidden = !m;
    if (!m) return;
    var id = carte.getAttribute('data-ax118-id') || ('ax118-' + (++compteur118));
    carte.setAttribute('data-ax118-id', id);
    var titre = el('h3', { 'class': 'ax118-titre', id: id + '-c118', text: 'Informations à compléter' });
    carte.setAttribute('aria-labelledby', titre.id);
    var boite = el('details', { 'class': 'ax118-boite', open: m.champs.some(function (c) { return c.niveau === 'indispensable'; }) }, [
      el('summary', {}, [titre].concat(m.etapeLibelle ? [el('span', { 'class': 'ax118-etape' }, [el('span', { text: 'Étape' }), el('strong', { text: m.etapeLibelle })])] : []))]);
    carte.appendChild(boite);
    var statut = el('p', { 'class': 'ax118-statut', role: 'status', 'aria-live': 'polite' });
    var portee = null;
    if (m.portees.length > 1) {
      portee = el('select', { id: id + '-c118-portee' });
      m.portees.forEach(function (x) { var o = el('option', { value: x.valeur, text: x.libelle }); if (x.valeur === m.portee) o.selected = true; portee.appendChild(o); });
    }
    var envoyer = function (c, corps, zoneStatut, boutons) {
      boutons.forEach(function (b) { b.disabled = true; });
      zoneStatut.textContent = 'Enregistrement…';
      var demande = { d: m.dossier, champ: c.cle, etape: m.etape, mission: m.mission, portee: portee ? portee.value : m.portee, version: c.version,
                      cle: nouvelleCle() };
      Object.keys(corps).forEach(function (k) { demande[k] = corps[k]; });
      return appel118('m56118/completer/repondre', { method: 'POST', body: JSON.stringify(demande) }).then(function (r) {
        rendreCompleter(carte, r.carte, d);
        var b2 = carte.querySelector('.ax118-boite'); if (b2) b2.open = true;
        var s = carte.querySelector('.ax118-statut'); if (s) s.textContent = r.message || '';
      }, function (ex) {
        zoneStatut.textContent = ex.message || 'Réponse non enregistrée.';
        boutons.forEach(function (b) { b.disabled = false; });
      });
    };
    var ligne = function (c) {
      var li = el('li', { 'class': 'ax118-champ', 'data-cle': c.cle });
      /* une ligne : libellé, niveau pour l'étape, étapes qui dépendent de la donnée (puces) */
      li.appendChild(el('p', { 'class': 'ax118-libelle' }, [el('strong', { text: c.libelle }),
        el('span', { 'class': 'ax118-niveau ax118-' + c.niveau, text: c.niveau === 'indispensable' ? 'Indispensable pour cette étape' : 'Facultatif' })]
        .concat(c.etapes.length ? [el('span', { 'class': 'ax118-etapes', role: 'group', 'aria-label': 'Étapes concernées' },
                                      c.etapes.map(function (x) { return el('span', { 'class': 'ax118-puce', text: x }); }))] : [])));
      if (c.etat === 'contradiction') li.appendChild(el('p', { 'class': 'ax118-alerte', role: 'note', text: 'Valeurs contradictoires dans le dossier : choisissez celle qui s’applique (aucune n’est retenue d’office).' }));
      var zoneStatut = el('p', { 'class': 'ax118-statut-champ', role: 'status', 'aria-live': 'polite' });
      var boutons = [], reponse = el('div', { 'class': 'ax118-reponse' });   /* suggestions en boutons, puis le champ libre, sur une ligne */
      if (c.suggestions.length) {
        var groupe = el('div', { 'class': 'ax118-suggestions', role: 'group', 'aria-label': 'Suggestions' });
        c.suggestions.forEach(function (s) {
          var b = el('button', { type: 'button', 'class': 'ax-btn ghost ax118-suggestion', title: s.sources.join(' · ') || null },
                     [el('span', { text: s.libelle })].concat(s.sources.length ? [el('span', { 'class': 'ax118-src', text: s.sources.join(' · ') })] : []));
          b.addEventListener('click', function () { envoyer(c, { valeur: s.valeur }, zoneStatut, boutons); });
          groupe.appendChild(b); boutons.push(b);
        });
        reponse.appendChild(groupe);
      }
      var ident = id + '-c118-' + c.cle.replace(/[^A-Za-z0-9_-]/g, '-');
      var champ = c.type === 'zone' ? el('textarea', { id: ident, rows: '2', maxlength: String(c.maxi) })
        : el('input', { id: ident, type: c.type === 'date' ? 'date' : (c.type === 'courriel' ? 'email' : 'text'), maxlength: String(c.maxi) });
      var ok = el('button', { type: 'button', 'class': 'ax-btn ax118-enregistrer', text: 'Enregistrer' });
      ok.addEventListener('click', function () {
        if (!String(champ.value || '').trim()) { zoneStatut.textContent = 'Aucune réponse saisie.'; champ.focus({ preventScroll: true }); return; }
        envoyer(c, { texte: champ.value }, zoneStatut, boutons.concat([ok]));
      });
      boutons.push(ok);
      reponse.appendChild(el('div', { 'class': 'ax118-libre' }, [el('label', { 'for': ident, text: c.suggestions.length ? 'Autre valeur' : 'Votre réponse' }), champ, ok]));
      li.appendChild(reponse);
      if (c.aide) li.appendChild(el('p', { 'class': 'ax118-aide', text: c.aide }));
      if (!c.peut) {
        boutons.concat([champ]).forEach(function (b) { b.disabled = true; });
        li.appendChild(el('p', { 'class': 'ax-muted', text: 'Votre rôle ne permet pas de répondre à cette question.' }));
      }
      li.appendChild(zoneStatut);
      return li;
    };
    boite.appendChild(el('ul', { 'class': 'ax118-champs' }, m.champs.map(ligne)));
    if (m.autres.length) {
      boite.appendChild(el('details', { 'class': 'ax118-autres' }, [el('summary', { text: 'Autres informations (' + m.autres.length + ')' }),
        el('ul', { 'class': 'ax118-champs' }, m.autres.map(ligne))]));
    }
    if (portee) boite.appendChild(el('p', { 'class': 'ax118-portee' }, [el('label', { 'for': portee.id, text: 'Portée de la réponse' }), portee]));
    carte.appendChild(statut);
  }

  var compteur = 0;
  function construire(hote) {
    /* Gabarit statique (aucune donnée reçue) ; identifiants propres à cette instance pour les étiquettes. */
    var article = document.createElement('article');
    article.className = 'ax100-lecteur';
    article.setAttribute('data-ax100-lecteur', '');
    article.innerHTML = GABARIT;
    var n = 'ax100-m' + (++compteur);
    var sujet = article.querySelector('[data-ax100-sujet]'); sujet.id = n + '-sujet';
    article.setAttribute('aria-labelledby', sujet.id);
    var zone = article.querySelector('[data-ax100-texte]'); zone.id = n + '-texte';
    article.querySelector('[data-ax100-label-texte]').setAttribute('for', zone.id);
    [['motif-texte', 'label-motif'], ['instruction', 'label-instruction'], ['zone', 'label-zone']].forEach(function (c) {
      var champ = article.querySelector('[data-ax101-' + c[0] + ']'); champ.id = n + '-' + c[0];
      article.querySelector('[data-ax101-' + c[1] + ']').setAttribute('for', champ.id);
    });
    hote.appendChild(article);
    return article;
  }

  function dialogueSaisie(hote, getLecteur) {
    /* Saisie non enregistrée : Enregistrer, Rester ou Abandonner ; jamais de disparition silencieuse. */
    return function (motif) {
      return new Promise(function (resoudre) {
        var Dialog = racine.HTMLDialogElement;
        if (!Dialog) { resoudre(racine.confirm('Votre saisie n’est pas enregistrée. L’abandonner ?')); return; }
        var retour = document.activeElement;
        var dlg = el('dialog', { 'class': 'ax100-dialogue', 'aria-labelledby': 'ax100-dlg-t' }, [
          el('h2', { id: 'ax100-dlg-t', text: 'Saisie non enregistrée' }),
          el('p', { text: motif === 'fermer' ? 'Vous fermez ce projet alors que votre texte n’est pas enregistré.' :
            'Votre texte n’est pas enregistré. Que voulez-vous faire ?' })]);
        var fin = function (valeur) { try { dlg.close(); } catch (e) { /* déjà fermé */ } dlg.remove(); if (retour && retour.focus) retour.focus({ preventScroll: true }); resoudre(valeur); };
        var b1 = el('button', { type: 'button', 'class': 'ax-btn', text: 'Enregistrer' });
        var b2 = el('button', { type: 'button', 'class': 'ax-btn ghost', text: 'Rester' });
        var b3 = el('button', { type: 'button', 'class': 'ax-btn ghost', text: 'Abandonner la saisie' });
        b1.addEventListener('click', function () {
          b1.disabled = true;
          getLecteur().enregistrer().then(function (ok) { fin(Boolean(ok)); }, function () { fin(false); });
        });
        b2.addEventListener('click', function () { fin(false); });
        b3.addEventListener('click', function () { fin(true); });
        dlg.addEventListener('cancel', function (ev) { ev.preventDefault(); fin(false); });
        dlg.appendChild(el('div', { 'class': 'ax100-dialogue-actions' }, [b1, b2, b3]));
        (hote.ownerDocument || document).body.appendChild(dlg);
        dlg.showModal();
        b2.focus({ preventScroll: true });
      });
    };
  }

  function uiDom(article, options) {
    var q = function (s) { return article.querySelector(s); };
    var sujet = q('[data-ax100-sujet]'), meta = q('[data-ax100-meta]'), zone = q('[data-ax100-texte]');
    var corps = q('[data-ax100-corps]'), projetZone = q('[data-ax100-projet]'), secondaire = q('[data-ax100-secondaire]');
    var statut = q('[data-ax100-statut]'), plein = q('[data-ax100-plein]'), report = q('[data-ax100-report]');
    var boutons = Array.prototype.slice.call(article.querySelectorAll('[data-action]'));
    var onglets = Array.prototype.slice.call(article.querySelectorAll('[data-section]'));
    var labelTexte = article.querySelector('label[for="' + zone.id + '"]') || article.querySelector('[data-ax100-label-texte]');
    var portailLien = q('[data-ax111-portail]');   /* 5.6.111 (lot P) : « Préparer l’envoi sur le portail » d’un brouillon de conclusions */
    /* 5.6.118 (lot H) : blocs absents d'un gabarit plus ancien : créés ici, aux mêmes places (fin de l'en-tête, fin du pied) */
    var carte118 = q('[data-ax118-completer]'), pourquoi118 = q('[data-ax118-pourquoi]');
    if (!carte118) { carte118 = el('section', { 'class': 'ax118-completer', 'data-ax118-completer': '', hidden: true }); q('.ax100-entete').appendChild(carte118); }
    if (!pourquoi118) {
      pourquoi118 = el('div', { 'class': 'ax118-pourquoi', 'data-ax118-pourquoi': '', hidden: true }, [el('p', { 'class': 'ax118-raison', 'data-ax118-raison': '' }),
        el('details', { 'class': 'ax118-details', 'data-ax118-details': '' }, [el('summary', { text: 'Pourquoi cette proposition ?' }), el('div', { 'data-ax118-detail': '' })])]);
      q('[data-ax100-actions]').appendChild(pourquoi118);
    }
    var ouvrirLien = q('[data-ax101-ouvrir]'), panneaux = Array.prototype.slice.call(article.querySelectorAll('.ax101-panneau'));
    var labelDefaut = labelTexte ? labelTexte.textContent : '';
    boutons.concat(onglets).forEach(function (b) { b.setAttribute('data-ax101-defaut', b.textContent); });
    var actions = [], restreint = false;
    /* 5.6.115 (E3) : trois actions principales visibles — Valider (ou « Envoyer… » d'un brouillon de la messagerie quand l'envoi est
       activé), Modifier, Écarter — ; les autres dans le menu « Plus », ouvert au clic ou au clavier (flèches, Échap, Tab). Les boutons
       gardent leur identité (data-action) : seul leur emplacement change, aucune commande n'est retirée. */
    var pied = q('[data-ax100-actions]');
    var principales = el('div', { 'class': 'ax115-principales', 'data-ax115-principales': '', role: 'group', 'aria-label': 'Actions principales' });
    var plus = el('div', { 'class': 'ax115-plus', 'data-ax115-plus': '' });
    var menuId = (article.id || sujet.id || 'ax115') + '-plus';
    var plusBouton = el('button', { type: 'button', 'class': 'ax-btn ghost ax115-plus-bouton', 'data-ax115-plus-bouton': '', 'aria-expanded': 'false',
                                    'aria-controls': menuId, text: 'Plus' });
    var menu = el('div', { id: menuId, 'class': 'ax115-plus-menu', 'data-ax115-plus-menu': '', role: 'group', 'aria-label': 'Autres actions', hidden: true });
    plus.appendChild(plusBouton); plus.appendChild(menu);
    var premier = boutons[0] || null;
    pied.insertBefore(principales, premier); pied.insertBefore(plus, premier);
    var bouton = function (a) { return pied.querySelector('[data-action="' + a + '"]'); };
    var ranger = function () {
      var permis = function (a) { return actions.indexOf(a) >= 0; };
      var envoiBloc = pied.querySelector('[data-u111-envoi]');
      var envoyer = envoiBloc && envoiBloc.querySelector('[data-u111-envoyer]');
      var avecEnvoi = Boolean(envoiBloc && !envoiBloc.hidden && envoyer && !envoyer.hidden);
      var primaire = avecEnvoi ? envoiBloc : (permis('valider') ? bouton('valider') : bouton('retenir'));
      var modifier = !permis('enregistrer') && permis('corriger') ? bouton('corriger') : bouton('enregistrer');
      var ecarter = !permis('ecarter') && permis('rejeter') ? bouton('rejeter') : bouton('ecarter');
      var report = q('.ax100-report');
      /* 5.6.122 : rangement idempotent : un élément déjà à sa place n'est pas déplacé (déplacer l'élément qui a le focus le lui retire et
         refermait le menu « Plus » ouvert au clavier quand l'état de l'envoi arrive après coup). */
      var placer = function (parent, liste) {
        liste = liste.filter(Boolean);
        var dedans = Array.prototype.filter.call(parent.children, function (n) { return liste.indexOf(n) >= 0; });
        if (dedans.length === liste.length && dedans.every(function (n, i) { return n === liste[i]; })) return;
        liste.forEach(function (n) { parent.appendChild(n); });
      };
      placer(principales, [primaire, modifier, ecarter]);
      placer(menu, [bouton('valider'), bouton('retenir'), bouton('deposer'), report, bouton('rejeter'), bouton('corriger'), ouvrirLien, portailLien, envoiBloc]
        .filter(function (n) { return n && n !== primaire && n !== modifier && n !== ecarter; }));
      var retenir = bouton('retenir');
      if (retenir && !(d0.libelles || {}).retenir) retenir.textContent = retenir.parentNode === menu ? 'Valider sans envoyer' : 'Valider';
      var reste = Array.prototype.some.call(menu.children, function (n) {
        if (n.hidden) return false;
        if (n === report) return !bouton('reporter').hidden;
        return true;
      });
      plus.hidden = !reste;
      if (!reste) fermerPlus();
    };
    var d0 = {};
    var itemsMenu = function () {
      return Array.prototype.slice.call(menu.querySelectorAll('button, a[href]')).filter(function (n) {
        return !n.disabled && !n.hidden && !n.closest('[hidden]:not([data-ax115-plus-menu])') && n.getClientRects().length;
      });
    };
    var fermerPlus = function (rendre) {
      if (menu.hidden) return;
      menu.hidden = true; plusBouton.setAttribute('aria-expanded', 'false');
      if (report && !report.hidden) { report.hidden = true; var br = bouton('reporter'); if (br) br.setAttribute('aria-expanded', 'false'); }
      if (rendre) plusBouton.focus({ preventScroll: true });
    };
    plusBouton.addEventListener('click', function () {
      if (!menu.hidden) { fermerPlus(); return; }
      menu.hidden = false; plusBouton.setAttribute('aria-expanded', 'true');
      var x = itemsMenu()[0]; if (x) x.focus({ preventScroll: true });
    });
    menu.addEventListener('keydown', function (ev) {
      if (ev.key === 'Escape') { ev.stopPropagation(); ev.preventDefault(); fermerPlus(true); return; }
      if (ev.key !== 'ArrowDown' && ev.key !== 'ArrowUp' && ev.key !== 'Home' && ev.key !== 'End') return;
      var liste = itemsMenu(), i = liste.indexOf(document.activeElement);
      if (!liste.length) return;
      ev.preventDefault();
      var j = ev.key === 'Home' ? 0 : (ev.key === 'End' ? liste.length - 1 : (i + (ev.key === 'ArrowDown' ? 1 : -1) + liste.length) % liste.length);
      liste[j].focus({ preventScroll: true });
    });
    plus.addEventListener('focusout', function (ev) { if (!plus.contains(ev.relatedTarget)) fermerPlus(); });
    article.axRanger = ranger;   /* « Envoyer… » (v56111-envoi-relecture.js) demande un rangement quand il apparaît ou disparaît */
    var appliquer = function (bloque) {
      boutons.forEach(function (b) {
        var permis = actions.indexOf(b.getAttribute('data-action')) >= 0;
        if (b.getAttribute('data-action') === 'deposer' || b.hasAttribute('data-ax101-optionnel') || restreint) b.hidden = !permis;
        b.disabled = bloque || !permis;
      });
      onglets.forEach(function (b) { b.disabled = bloque; });
      ranger();
    };
    /* « Modifier » : tant que le texte n'a pas changé, le bouton place le curseur dans le texte ; dès la première frappe, il enregistre. */
    var majModifier = function (sale) {
      var b = bouton('enregistrer');
      if (!b || (d0.libelles || {}).enregistrer) return;
      b.setAttribute('data-ax115-mode', sale ? 'enregistrer' : 'modifier');
      b.textContent = sale ? 'Enregistrer' : 'Modifier';
    };
    var fermerPanneaux = function () {
      panneaux.forEach(function (x) { x.hidden = true; });
      boutons.forEach(function (b) { if (b.hasAttribute('aria-expanded') && b.getAttribute('data-action') !== 'reporter') b.setAttribute('aria-expanded', 'false'); });
    };
    var ui = {
      annoncer: function (code, texte) { statut.textContent = texte || TEXTES[code] || code || ''; },
      attendre: function () {
        article.setAttribute('aria-busy', 'true');
        statut.textContent = 'Ouverture…';
        appliquer(true);
      },
      finAttente: function () { article.removeAttribute('aria-busy'); },
      rendre: function (d, extra) {
        d0 = d;
        actions = (d.actions || []).slice();
        restreint = d.type === 'document' || d.type === 'note_ia';             // commandes inutiles masquées, pas seulement grisées
        article.setAttribute('data-type', d.type || '');
        boutons.forEach(function (b) { b.textContent = (d.libelles || {})[b.getAttribute('data-action')] || b.getAttribute('data-ax101-defaut'); });
        onglets.forEach(function (b) {
          var s = b.getAttribute('data-section'), trouve = null;
          (d.onglets || []).forEach(function (o) { if (o[0] === s) trouve = o; });
          b.hidden = d.onglets ? !trouve : s === 'propositions';
          b.textContent = trouve ? trouve[1] : b.getAttribute('data-ax101-defaut');
        });
        if (labelTexte) labelTexte.textContent = d.libelle_texte || labelDefaut;
        fermerPanneaux();
        if (ouvrirLien) {
          ouvrirLien.hidden = !(d.ouvrir && d.ouvrir.href);
          if (d.ouvrir && d.ouvrir.href) { ouvrirLien.setAttribute('href', d.ouvrir.href); ouvrirLien.textContent = d.ouvrir.libelle || 'Ouvrir'; }
        }
        if (portailLien) {
          var portail = (d.liens || {}).portail || '';
          portailLien.hidden = !portail;
          if (portail) portailLien.setAttribute('href', portail);
        }
        article.setAttribute('data-etat', d.etat || '');
        article.setAttribute('data-id', d.id || '');
        sujet.textContent = d.sujet || '(sans objet)';
        var a = ((d.destinataires || {}).a || []).join(', '), cc = ((d.destinataires || {}).cc || []).join(', ');
        meta.textContent = [d.type_libelle, (d.dossier || {}).libelle, a ? 'À : ' + a : '', cc ? 'Cc : ' + cc : '', d.etat_libelle]
          .filter(Boolean).join(' · ') + (d.motif ? ' — ' + d.motif : '') +
          (d.pieces_jointes_rangement ? ' · ' + d.pieces_jointes_rangement : '');   /* 5.6.102 (lot P) : rangement des pièces jointes du courriel */
        ajusterMeta(meta);   /* 5.6.103 : remarques sur deux lignes, « Plus de détails » si elles débordent */
        zone.value = extra && typeof extra.texte === 'string' ? extra.texte : (d.corps || '');
        zone.readOnly = actions.indexOf('enregistrer') < 0;
        var lien = (d.liens || {}).pleine_page || (d.liens || {}).messagerie || '';
        plein.hidden = !lien;
        if (lien) plein.setAttribute('href', lien);
        if (lien && !(d.liens || {}).pleine_page) { plein.textContent = 'Ouvrir la messagerie'; plein.setAttribute('target', '_blank'); plein.setAttribute('rel', 'noopener'); }
        else { plein.textContent = 'Ouvrir en pleine page'; plein.removeAttribute('target'); }
        ui.selectionnerOnglet('projet');
        statut.textContent = d.etat && d.etat !== 'a_relire' ? (d.etat_libelle || '') : '';
        rendreCompleter(carte118, d.completer, d);   /* 5.6.118 (lot H, H1) */
        rendrePourquoi(pourquoi118, d.pourquoi);     /* 5.6.118 (lot H, H3) */
        appliquer(false);
        majModifier(Boolean(extra && typeof extra.texte === 'string' && extra.texte !== d.corps));
      },
      retirerContenu: function () {
        actions = []; d0 = {};
        restreint = false;
        fermerPanneaux();
        if (ouvrirLien) ouvrirLien.hidden = true;
        if (portailLien) portailLien.hidden = true;
        if (labelTexte) labelTexte.textContent = labelDefaut;
        sujet.textContent = 'Choisissez un élément';
        meta.textContent = '';
        ajusterMeta(meta);
        zone.value = '';
        zone.readOnly = true;
        secondaire.textContent = '';
        plein.hidden = true;
        rendreCompleter(carte118, null); rendrePourquoi(pourquoi118, null);   /* 5.6.118 (lot H) */
        article.removeAttribute('data-id');
        appliquer(false);
        majModifier(false);
      },
      bloquerCommandes: function (b) { appliquer(b); },
      selectionnerOnglet: function (section) {
        corps.setAttribute('data-vue-texte', section);
        onglets.forEach(function (b) { b.setAttribute('aria-pressed', String(b.getAttribute('data-section') === section)); });
        projetZone.hidden = section !== 'projet';
        secondaire.hidden = section === 'projet';
        if (section !== 'projet') { secondaire.textContent = ''; secondaire.appendChild(el('p', { 'class': 'ax-muted', text: 'Chargement…' })); }
      },
      rendreSection: function (section, d) {
        secondaire.textContent = '';
        if (d.indisponible) {
          var essai = el('button', { type: 'button', 'class': 'ax-btn ghost', text: 'Réessayer' });
          essai.addEventListener('click', function () { if (options.reessayer) options.reessayer(section); });
          secondaire.appendChild(el('p', { 'class': 'ax100-limite', text: d.raison || TEXTES.source_indisponible }));
          secondaire.appendChild(essai);
          return;
        }
        if (section === 'message') {
          secondaire.appendChild(el('h3', { text: d.objet || '(sans objet)' }));
          secondaire.appendChild(el('p', { 'class': 'ax-muted', text: [d.expediteur, (d.recu_le || '').slice(0, 16).replace('T', ' ')].filter(Boolean).join(' · ') }));
          secondaire.appendChild(el('pre', { 'class': 'ax100-texte-recu', text: (d.texte || '') + (d.tronque ? '\n\n[… texte tronqué à l’affichage]' : '') }));
        } else if (section === 'pieces') {
          var pieces = d.pieces || [];
          if (!pieces.length) secondaire.appendChild(el('p', { text: 'Aucune pièce jointe.' }));
          var ul = el('ul', { 'class': 'ax100-pieces' });
          pieces.forEach(function (p) { ul.appendChild(el('li', { text: p.nom + ' · ' + (p.type || 'type inconnu') + ' · ' + Math.max(1, Math.round((p.taille || 0) / 1024)) + ' Ko' })); });
          secondaire.appendChild(ul);
          if (d.rangement) secondaire.appendChild(el('p', { 'class': 'ax-muted', text: d.rangement }));   /* 5.6.102 (lot P) */
        } else if (section === 'sources') {
          var ls = d.sources || [];
          secondaire.appendChild(el('h3', { text: ls.length ? 'Sources utilisées' : 'Aucune source enregistrée' }));
          var ul2 = el('ul', { 'class': 'ax100-sources' });
          ls.forEach(function (s) { ul2.appendChild(el('li', { text: (s.titre || s.id) + (s.type ? ' (' + s.type + ')' : '') })); });
          secondaire.appendChild(ul2);
          if (d.refusees > 0) secondaire.appendChild(el('p', { 'class': 'ax100-limite', text: d.refusees + ' source(s) retirée(s) : droits, version ou passage non vérifiés.' }));   /* 5.6.118 (lot H, H3) */
          if ((d.pieces_lues || []).length || (d.pieces_non_lues || []).length) {   /* 5.6.102 (lot P) : fiche de contrôle des pièces jointes */
            secondaire.appendChild(el('h3', { text: 'Pièces jointes du courriel' }));
            var ulp = el('ul', { 'class': 'ax100-sources' });
            (d.pieces_lues || []).forEach(function (p) { ulp.appendChild(el('li', { text: p.nom + (p.partielle ? ' : lue en partie' : ' : lue') })); });
            (d.pieces_non_lues || []).forEach(function (p) { ulp.appendChild(el('li', { 'class': 'ax100-limite', text: p.nom + ' : non lue' + (p.motif ? ' (' + p.motif + ')' : '') })); });
            secondaire.appendChild(ulp);
          }
          if ((d.limites || []).length) {
            secondaire.appendChild(el('h3', { text: 'Limites signalées' }));
            var ul3 = el('ul', { 'class': 'ax100-limites' });
            d.limites.forEach(function (x) { ul3.appendChild(el('li', { text: x })); });
            secondaire.appendChild(ul3);
          }
        } else if (section === 'propositions') {                               // avant / après, écrits (jamais la couleur seule)
          var props = d.propositions || [];
          if (!props.length) secondaire.appendChild(el('p', { text: 'Aucune proposition pour ce document. « Demander une correction à l’IA » en prépare une, à comparer avant toute décision.' }));
          var ol = el('ol', { 'class': 'ax101-propositions' });
          props.forEach(function (p) {
            var li = el('li', { 'class': 'ax101-proposition' }, [el('h3', { text: p.titre || 'Proposition' })]);
            if (p.instruction) li.appendChild(el('p', { 'class': 'ax-muted', text: 'Consigne : ' + p.instruction }));
            (p.comparaison || []).forEach(function (c) {
              li.appendChild(el('div', { 'class': 'ax101-avant-apres' }, [
                el('p', {}, [el('strong', { text: 'Avant : ' }), el('del', { text: c.avant || '(rien)' })]),
                el('p', {}, [el('strong', { text: 'Après : ' }), el('ins', { text: c.apres || '(passage retiré)' })]),
                c.motif ? el('p', { 'class': 'ax-muted', text: 'Motif : ' + c.motif }) : null]));
            });
            if (p.note) li.appendChild(el('p', { 'class': 'ax100-limite', text: p.note }));
            if ((p.actions || []).length) {
              li.appendChild(el('div', { 'class': 'ax101-proposition-actions', role: 'group', 'aria-label': 'Décision sur cette proposition' },
                p.actions.map(function (a) {
                  return el('button', { type: 'button', 'class': a === 'accepter' ? 'ax-btn' : 'ax-btn ghost', 'data-ax101-proposition': p.id,
                                        'data-ax101-decision': a, text: a === 'accepter' ? 'Appliquer cette proposition' : 'Refuser la proposition' });
                })));
            }
            ol.appendChild(li);
          });
          secondaire.appendChild(ol);
          if (d.note) secondaire.appendChild(el('p', { 'class': 'ax-muted', text: d.note }));
        }
      },
      basculerPanneau: function (nom, bouton) {
        var cible = q('[data-ax101-' + nom + ']'), ouvert = cible && cible.hidden;
        fermerPanneaux();
        if (!cible) return;
        cible.hidden = !ouvert;
        if (bouton) bouton.setAttribute('aria-expanded', String(Boolean(ouvert)));
        if (ouvert) { var champ = cible.querySelector('textarea'); if (champ) champ.focus({ preventScroll: true }); }   /* 5.6.115 (E3) : la page ne bouge pas */
      },
      fermerPanneaux: fermerPanneaux,
      fermerPlus: fermerPlus, majModifier: majModifier,
      appliquerRecu: function (id, recu) { return options.appliquerRecu ? options.appliquerRecu(id, recu) : null; },
      aucunSuivant: function () { statut.textContent = TEXTES.fin; if (options.aucunSuivant) options.aucunSuivant(); },
      fermerEtRestaurer: function () { ui.retirerContenu(); if (options.fermer) options.fermer(); }
    };
    report.hidden = true;
    majModifier(false);
    return ui;
  }

  /* 5.6.118 (lot F, F1) : sauvegarde sûre du projet de réponse (v56118-sauvegarde.js) — enregistrement après une courte pause de frappe, à
     la sortie du champ et avant un changement de sélection ; « Enregistré à … » au reçu seulement ; sans réponse du serveur : « Hors
     connexion, copie locale conservée » ; copie locale (compte, poste, 7 jours) et « Récupérer ma saisie » à la réouverture ; conflit (409) :
     version en place relue et comparée ligne à ligne, choix de la personne. Même numéro de commande pour un nouvel essai (contrôleur). */
  function brancherSauvegarde(article, lecteur, ui101, S) {
    var zone = article.querySelector('[data-ax100-texte]'), projetZone = article.querySelector('[data-ax100-projet]');
    if (!zone || !projetZone || !ui101 || article.axSauver) return;
    var etat = S.ligneEtat(zone, 'ax100-sauvegarde'), courant = null, ZONE = 'relecture';
    var editable = function () { return Boolean(lecteur.projet()) && !zone.readOnly; };
    var z = S.zone({ etat: etat, auto: true, delai: 2000,
      peut: function () { return editable() && !lecteur.occupe(); },
      lire: function () { return lecteur.projet() ? { texte: lecteur.texte() } : null; },
      copie: { zone: ZONE, id: function () { return courant; }, base: function () { var p = lecteur.projet(); return p ? p.revision : null; } },
      envoyer: function () {
        return lecteur.enregistrer({ discret: true }).then(function (r) {
          if (r.ok) return r.ignore ? false : (r.recu || {});
          if (r.ignore) return false;
          var e = r.erreur || new Error('requete_non_confirmee');
          if (e.status === 409) e.statut = 409;
          throw e;
        });
      },
      surConflit: function () { conflit(); },
      fermeture: function () {
        var c = lecteur.commandeEnregistrement();
        if (c) S.keepalive((meta('axiorhub-prefix') || '') + '/api440/m56100/relecture/' + encodeURIComponent(c.id) + '/enregistrer', c.cmd, meta('axiorhub-csrf'));
      } });
    article.axSauver = function () { return z.sale() ? z.maintenant() : Promise.resolve(false); };
    zone.addEventListener('input', function () { if (lecteur.sale()) z.marquer(); });
    zone.addEventListener('blur', function () { if (z.sale()) z.maintenant(); });
    var retirerBandeaux = function () {
      Array.prototype.forEach.call(projetZone.querySelectorAll('[data-sv118-reprise], .sv118-comparaison'), function (n) { if (n.fermer) n.fermer(); else n.remove(); });
    };
    function conflit() {
      lecteur.versionActuelle().then(function (d) {
        retirerBandeaux();
        var comp = S.comparer({ mien: lecteur.texte(), autre: (d && d.corps) || '',
          choix: [
            { libelle: S.T('comp.prendre_autre'), action: function (sec) { sec.fermer(); z.resoudre(); z.oublierCopie(); z.vider(); lecteur.adopter(d); } },
            { libelle: S.T('comp.garder_mien'), principal: true, action: function (sec) { sec.fermer(); lecteur.rebaser(d); z.resoudre(); z.maintenant(true); } }
          ] });
        projetZone.insertBefore(comp, etat.nextSibling);
      }, function () { z.etat('conflit'); });
    }
    var rendre0 = ui101.rendre, retirer0 = ui101.retirerContenu;
    ui101.rendre = function (d, extra) {
      rendre0(d, extra);
      if (extra) return;                                                       // rendu après un enregistrement : rien à proposer
      retirerBandeaux();
      courant = d && d.id ? String(d.id) : null;
      z.vider();
      if (!courant || zone.readOnly) return;
      S.reprise({ zone: ZONE, id: courant, base: d.revision, actuel: d.corps || '', texte: function (c) { return c.texte || ''; },
        identique: function (c) { return (c.texte || '') === (d.corps || ''); },
        appliquer: function (c) { zone.value = c.texte || ''; zone.dispatchEvent(new Event('input', { bubbles: true })); },
        annoncer: function (m) { ui101.annoncer('', m); }, conteneur: projetZone, avant: projetZone.firstChild });
    };
    ui101.retirerContenu = function () {
      retirer0();
      retirerBandeaux();
      if (courant) z.oublierCopie();                                           // décision prise, élément fermé ou retiré
      courant = null;
      z.vider();
    };
  }

  function relier(article, lecteur, ui101) {
    var zone = article.querySelector('[data-ax100-texte]');
    article.axApresDepot = function (id, recu) { return lecteur.apresDepot(id, recu); };   // 5.6.122 : « Envoyer… » d'une réponse préparée
    // 5.6.118 (lot L, recette « fermer et reprendre sans perte ») : sur la page « À relire », ce script s'exécute AVANT v56118-sauvegarde.js
    // (scripts différés, dans l'ordre du document) : la sauvegarde sûre n'était jamais branchée et une saisie quittée était perdue. Elle est
    // branchée dès que le module est là (au plus tard à DOMContentLoaded, qui suit tous les scripts différés).
    var brancher = function () { if (racine.axSauvegarde118 && racine.axSauvegarde118.zone) brancherSauvegarde(article, lecteur, ui101, racine.axSauvegarde118); };
    if (racine.axSauvegarde118 || !racine.document || racine.document.readyState === 'complete') brancher();
    else racine.document.addEventListener('DOMContentLoaded', brancher, { once: true });
    var report = article.querySelector('[data-ax100-report]');
    var boutonReport = article.querySelector('[data-action="reporter"]');
    zone.addEventListener('input', function () {
      if (!lecteur.saisir(zone.value)) { var p = lecteur.projet(); if (p) zone.value = p.corps; }
      if (ui101 && ui101.majModifier) ui101.majModifier(lecteur.sale());   /* 5.6.115 (E3) : « Modifier » devient « Enregistrer » */
    });
    article.addEventListener('click', function (ev) {
      var cible = ev.target.closest ? ev.target.closest('button') : null;
      if (!cible || !article.contains(cible)) return;
      var section = cible.getAttribute('data-section');
      if (section) { lecteur.voirSection(section); return; }
      var proposition = cible.getAttribute('data-ax101-proposition');
      if (proposition) { lecteur.deciderProposition(proposition, cible.getAttribute('data-ax101-decision')); return; }
      if (cible.hasAttribute('data-ax101-confirmer-rejet')) {
        var motif = article.querySelector('[data-ax101-motif-texte]');
        lecteur.decider('rejeter', null, { motif: motif.value }).then(function (ok) { if (ok) motif.value = ''; });
        return;
      }
      if (cible.hasAttribute('data-ax101-demander-correction')) {
        var instr = article.querySelector('[data-ax101-instruction]'), zonePassage = article.querySelector('[data-ax101-zone]');
        lecteur.corriger(instr.value, zonePassage.value).then(function (ok) {
          if (ok) { instr.value = ''; zonePassage.value = ''; if (ui101) ui101.fermerPanneaux(); }
        });
        return;
      }
      var choix = cible.getAttribute('data-report');
      if (choix) {
        report.hidden = true; boutonReport.setAttribute('aria-expanded', 'false');
        if (ui101 && ui101.fermerPlus) ui101.fermerPlus();   /* 5.6.115 (E3) */
        lecteur.decider('reporter', echeanceReport(choix));
        return;
      }
      var action = cible.getAttribute('data-action');
      if (action === 'reporter') {
        report.hidden = !report.hidden;
        boutonReport.setAttribute('aria-expanded', String(!report.hidden));
        if (!report.hidden) { var premier = report.querySelector('button'); if (premier) premier.focus({ preventScroll: true }); }   /* 5.6.115 (E3) */
        return;
      } else if (action === 'enregistrer') {
        if (cible.getAttribute('data-ax115-mode') === 'modifier') { zone.focus({ preventScroll: true }); return; }   /* 5.6.115 (E3) : « Modifier » */
        lecteur.enregistrer().then(function () { if (ui101 && ui101.majModifier) ui101.majModifier(lecteur.sale()); });
      }
      else if (action === 'deposer') lecteur.deposer();
      else if (action === 'retenir' || action === 'ecarter' || action === 'valider') lecteur.decider(action);
      else if ((action === 'rejeter' || action === 'corriger') && ui101) ui101.basculerPanneau(action === 'rejeter' ? 'motif' : 'correction', cible);
      if (action && ui101 && ui101.fermerPlus) ui101.fermerPlus();   /* 5.6.115 (E3) : le menu « Plus » se referme après le choix */
    });
    article.addEventListener('keydown', function (ev) {
      if (ev.key === 'Escape' && !report.hidden) { report.hidden = true; boutonReport.setAttribute('aria-expanded', 'false'); boutonReport.focus({ preventScroll: true }); ev.stopPropagation(); }
      if (ev.key === 'Escape' && ui101 && article.querySelector('.ax101-panneau:not([hidden])')) { ui101.fermerPanneaux(); ev.stopPropagation(); }
      if ((ev.ctrlKey || ev.metaKey) && (ev.key === 's' || ev.key === 'S')) { ev.preventDefault(); lecteur.enregistrer().then(function () { if (ui101 && ui101.majModifier) ui101.majModifier(lecteur.sale()); }); }
    });
  }

  function meta(nom) { var m = document.querySelector('meta[name="' + nom + '"]'); return m ? m.content : ''; }

  /* ---------------------------------------------------------------------------------------------- montage seul (fenêtre d'Aujourd'hui) */
  function monter(hote, options) {
    options = options || {};
    var article = hote.querySelector('[data-ax100-lecteur]') || construire(hote);
    var api = options.api || creerApi({ prefix: meta('axiorhub-prefix'), csrf: meta('axiorhub-csrf') });
    var lecteur = null;
    var ui = uiDom(article, {
      appliquerRecu: function () { return null; },
      aucunSuivant: function () { if (options.apresDecision) options.apresDecision(); },
      fermer: function () { if (options.retour) options.retour(); },
      reessayer: function (s) { lecteur.voirSection(s); }
    });
    lecteur = creerLecteur({ api: api, ui: ui, confirmerBrouillon: options.confirmerBrouillon || dialogueSaisie(hote, function () { return lecteur; }),
                             nouvelleCle: options.nouvelleCle || nouvelleCle, sauverAvant: function () { return article.axSauver ? article.axSauver() : false; } });
    relier(article, lecteur, ui);
    if (options.id) lecteur.ouvrir(String(options.id));
    return { fermer: function () { return lecteur.fermer(); }, ouvrir: function (id) { return lecteur.ouvrir(id); }, sale: lecteur.sale, lecteur: lecteur };
  }

  /* ---------------------------------------------------------------------------------------------- page Courriels « À relire » */
  function monterPage(section) {
    var api = creerApi({ prefix: meta('axiorhub-prefix'), csrf: meta('axiorhub-csrf') });
    var article = section.querySelector('[data-ax100-lecteur]');
    var liste = section.querySelector('[data-ax100-lignes]'), zoneListe = section.querySelector('[data-ax100-zone-liste]');
    var vide = section.querySelector('[data-ax100-vide]'), suite = section.querySelector('[data-ax100-suite]');
    var totalEl = section.querySelector('[data-ax100-total]'), imapEl = section.querySelector('[data-ax100-imap]');
    var gmailEl = section.querySelector('[data-ax101-gmail]'), alerteEl = section.querySelector('[data-ax101-alerte]');
    var boutonDates = section.querySelector('[data-ax127-retirer]');            // 5.6.127 (lot AP)
    if (boutonDates) {
      boutonDates.addEventListener('click', function () {
        var ids = Array.prototype.map.call(section.querySelectorAll('[data-ax127-date]:checked'), function (c) { return c.value; });
        if (!ids.length) return;
        if (!window.confirm('Retirer ' + ids.length + ' date(s) de l’agenda ? Les propositions en attente sont écartées ; les événements créés par AxiorHub vont dans la corbeille de l’agenda Nextcloud.')) return;
        boutonDates.disabled = true;
        api.retirerDates(nouvelleCle(), ids).then(function (r) {
          var zone = section.querySelector('[data-ax127-dates]');
          if (zone) zone.insertAdjacentText('beforeend', ' ' + (r.message || 'Dates retirées.'));
          setTimeout(function () { window.location.reload(); }, 1500);
        }).catch(function (ex) {
          boutonDates.disabled = false;
          var zone = section.querySelector('[data-ax127-dates]');
          if (zone) zone.insertAdjacentText('beforeend', ' ' + (ex && ex.message ? ex.message : 'Action non confirmée.'));
        });
      });
    }
    var boutonNotes = section.querySelector('[data-ax127-ecarter]');            // 5.6.127 (lot NA)
    if (boutonNotes) {
      boutonNotes.addEventListener('click', function () {
        boutonNotes.disabled = true;
        api.ecarterNotesAxiorhub(nouvelleCle()).then(function (r) {
          var zone = section.querySelector('[data-ax127-notes]');
          if (zone) zone.textContent = r.message || 'Notes écartées.';
          setTimeout(function () { window.location.reload(); }, 1200);
        }).catch(function (ex) {
          boutonNotes.disabled = false;
          var zone = section.querySelector('[data-ax127-notes]');
          if (zone) zone.appendChild(document.createTextNode(' ' + (ex && ex.message ? ex.message : 'Action non confirmée.')));
        });
      });
    }
    var LOCALES = { tous: 1, courriel: 1, proposition: 1, document: 1, note_ia: 1 };
    var inclutImap = function (s) { return s === 'tous' || s === 'courriel' || s === 'brouillon'; };
    var inclutGmail = function (s) { return s === 'tous' || s === 'gmail'; };
    var alertes = {};
    var majAlerte = function (cle, texte) {
      if (!alerteEl) return;
      if (texte) alertes[cle] = texte; else delete alertes[cle];
      var t = Object.keys(alertes).map(function (k) { return alertes[k]; }).join(' ');
      alerteEl.textContent = t; alerteEl.hidden = !t;
    };
    var recherche = section.querySelector('[data-ax100-recherche]');
    var etat = { source: section.getAttribute('data-source') || 'tous', q: section.getAttribute('data-q') || '',
                 curseur: section.getAttribute('data-curseur') || '', totalLocal: parseInt(totalEl.textContent, 10), nbImap: 0, imapLu: false,
                 nbGmail: 0, gmailLu: false,
                 seqListe: 0, reqListe: null, courant: '', declencheur: null };
    if (isNaN(etat.totalLocal)) etat.totalLocal = null;
    var lecteur = null;

    var afficherTotal = function () {
      var t = etat.totalLocal === null ? null : etat.totalLocal + (etat.imapLu ? etat.nbImap : 0) + (etat.gmailLu ? etat.nbGmail : 0);
      var attente = (inclutImap(etat.source) && !etat.imapLu) || (inclutGmail(etat.source) && !etat.gmailLu);
      totalEl.textContent = t === null ? '…' : String(t) + (attente ? ' +' : '');
    };
    var lignes = function () { return Array.prototype.slice.call(liste.querySelectorAll('li[data-review-id]')); };
    var marquer = function (id) {
      etat.courant = id;
      lignes().forEach(function (li) {
        var a = li.querySelector('a');
        if (li.getAttribute('data-review-id') === id) a.setAttribute('aria-current', 'true'); else a.removeAttribute('aria-current');
      });
    };
    var adresse = function () {
      var p = new URLSearchParams();
      if (etat.source && etat.source !== 'tous') p.set('source', etat.source);
      if (etat.q) p.set('q', etat.q);
      if (etat.courant) p.set('item', etat.courant);
      var u = location.pathname + (p.toString() ? '?' + p.toString() : '');
      try { history.replaceState(null, '', u); } catch (e) { /* adresse inchangée */ }
    };
    var ligne = function (x) {
      var a = el('a', { href: x.href, 'data-review-id': x.id }, [
        el('span', { 'class': 'ax100-l1' }, [el('strong', { text: x.objet }), el('em', { 'class': 'ax100-badge ax100-' + x.type, text: x.type_libelle })]),
        el('span', { 'class': 'ax100-l2', text: [x.dossier, x.date_affichee, x.statut_libelle].filter(Boolean).join(' · ') + (x.a ? ' · À : ' + x.a : '') })]);
      return el('li', { 'data-review-id': x.id, 'data-maj': String(x.maj || 0), 'data-type': x.type }, [a]);
    };
    var inserer = function (x) {   // tri unique : date décroissante, puis identifiant
      if (liste.querySelector('li[data-review-id="' + (racine.CSS && CSS.escape ? CSS.escape(x.id) : x.id) + '"]')) return;
      var noeud = ligne(x), avant = null;
      lignes().some(function (li) {
        var m = parseInt(li.getAttribute('data-maj'), 10) || 0, id = li.getAttribute('data-review-id');
        if (m < (x.maj || 0) || (m === (x.maj || 0) && id < x.id)) { avant = li; return true; }
        return false;
      });
      liste.insertBefore(noeud, avant);
    };
    var majVide = function () {
      vide.hidden = lignes().length > 0 || (inclutImap(etat.source) && !etat.imapLu) || (inclutGmail(etat.source) && !etat.gmailLu);
    };

    function chargerListe(continuer) {
      if (etat.reqListe) { try { etat.reqListe.abort(); } catch (e) { /* déjà terminée */ } }
      var n = ++etat.seqListe;
      etat.reqListe = new AbortController();
      var params = { source: etat.source };
      if (etat.q) params.q = etat.q;
      if (continuer && etat.curseur) params.curseur = etat.curseur;
      if (!LOCALES[etat.source]) { liste.textContent = ''; etat.totalLocal = 0; etat.curseur = ''; suite.hidden = true; return Promise.resolve(); }
      suite.disabled = true;
      return api.liste(params, etat.reqListe.signal).then(function (d) {
        if (n !== etat.seqListe) return;
        if (!continuer) { liste.textContent = ''; etat.totalLocal = d.total === null || d.total === undefined ? null : d.total; }
        d.lignes.forEach(inserer);
        etat.curseur = d.curseur || '';
        suite.hidden = !etat.curseur;
        afficherTotal(); majVide(); if (etat.courant) marquer(etat.courant);
      }).catch(function (err) {
        if (n !== etat.seqListe || (err && err.name === 'AbortError')) return;
        if (err && err.code === 'curseur_invalide') { etat.curseur = ''; return chargerListe(false); }
        vide.hidden = false; vide.textContent = TEXTES.liste_impossible;
      }).then(function () { suite.disabled = false; });
    }

    function chargerBrouillons() {
      if (!inclutImap(etat.source)) return Promise.resolve();
      var n = etat.seqListe;
      imapEl.textContent = 'Brouillons de la messagerie : lecture en cours…';
      var params = { source: 'brouillon' };
      if (etat.q) params.q = etat.q;
      return api.liste(params).then(function (d) {
        if (n !== etat.seqListe) return;
        var s = (d.sources || {}).imap || {};
        etat.imapLu = true;
        etat.nbImap = d.lignes.length;
        d.lignes.forEach(inserer);
        imapEl.textContent = s.etat === 'indisponible' ? 'Brouillons de la messagerie : ' + (s.raison || 'indisponibles.') :
          'Brouillons de la messagerie lus' + (s.complet === false ? ' (40 plus récents seulement)' : '') + '.';
        if (s.etat === 'indisponible') { totalEl.title = 'Brouillons de la messagerie indisponibles : total partiel.'; }
        majAlerte('imap', s.etat === 'indisponible' ? 'Brouillons de la messagerie indisponibles : ' + (s.raison || 'total partiel.') : '');
        afficherTotal(); majVide(); if (etat.courant) marquer(etat.courant);
      }).catch(function (err) {
        if (n !== etat.seqListe) return;
        etat.imapLu = false;
        imapEl.textContent = 'Brouillons de la messagerie : lecture impossible (' + ((err && err.message) || 'erreur') + '). Les propositions restent disponibles.';
        majAlerte('imap', 'Brouillons de la messagerie : lecture impossible ; le reste de la liste est disponible.');
        majVide();
      });
    }

    function chargerGmail() {                                                  // 5.6.101 (R01) : appel séparé, une panne Gmail ne bloque rien
      if (!inclutGmail(etat.source)) return Promise.resolve();
      var n = etat.seqListe;
      if (gmailEl) gmailEl.textContent = 'Brouillons Gmail : lecture en cours…';
      var params = { source: 'gmail' };
      if (etat.q) params.q = etat.q;
      return api.liste(params).then(function (d) {
        if (n !== etat.seqListe) return;
        var s = (d.sources || {}).gmail || {};
        etat.gmailLu = true;
        etat.nbGmail = d.lignes.length;
        d.lignes.forEach(inserer);
        var texte = s.etat === 'indisponible' ? 'Brouillons Gmail masqués : ' + (s.raison || 'Gmail indisponible.') :
          (s.etat === 'a_jour' ? 'Brouillons Gmail lus.' : 'Gmail non relié pour votre compte : aucun brouillon Gmail.');
        if (gmailEl) gmailEl.textContent = texte;
        majAlerte('gmail', s.etat === 'indisponible' ? texte : '');
        afficherTotal(); majVide(); if (etat.courant) marquer(etat.courant);
      }).catch(function () {
        if (n !== etat.seqListe) return;
        etat.gmailLu = true; etat.nbGmail = 0;
        if (gmailEl) gmailEl.textContent = 'Brouillons Gmail : lecture impossible.';
        majAlerte('gmail', 'Brouillons Gmail masqués : lecture impossible pour le moment ; le reste de la liste est disponible.');
        afficherTotal(); majVide();
      });
    }

    function suivantDe(id) {
      var ls = lignes();
      var i = ls.findIndex(function (li) { return li.getAttribute('data-review-id') === id; });
      var apres = i >= 0 ? ls[i + 1] : null;
      return apres ? apres.getAttribute('data-review-id') : null;
    }

    var ui = uiDom(article, {
      appliquerRecu: function (id, recu) {
        if (['retenu', 'ecarte', 'depose', 'reporte'].indexOf(recu.etat) < 0) return null;
        var suivant = suivantDe(id);
        var li = liste.querySelector('li[data-review-id="' + id + '"]');
        if (li) {
          var type = li.getAttribute('data-type');
          li.remove();
          if (type === 'imap') etat.nbImap = Math.max(0, etat.nbImap - 1);
          else if (type === 'gmail') etat.nbGmail = Math.max(0, etat.nbGmail - 1);
          else if (etat.totalLocal !== null) etat.totalLocal = Math.max(0, etat.totalLocal - 1);
        }
        afficherTotal();
        if (suivant) { marquer(suivant); adresse(); return suivant; }   // 5.6.108 (lot A) : l'adresse suit l'élément ouvert (rechargement, Précédent)
        if (etat.curseur) {
          return chargerListe(true).then(function () {
            var premier = lignes()[0];
            if (premier) { marquer(premier.getAttribute('data-review-id')); adresse(); return premier.getAttribute('data-review-id'); }
            return null;
          });
        }
        var reste = lignes()[0];
        if (reste) { marquer(reste.getAttribute('data-review-id')); adresse(); return reste.getAttribute('data-review-id'); }
        return null;
      },
      aucunSuivant: function () {
        etat.courant = ''; adresse(); majVide();
        section.removeAttribute('data-vue');
        vide.hidden = false; vide.textContent = TEXTES.fin;
        var filtre = section.querySelector('[data-ax100-filtre][aria-current="page"]') || vide;
        filtre.focus({ preventScroll: true });   /* 5.6.115 (E3) : la page ne remonte pas */
      },
      fermer: function () {
        var cachee = !(zoneListe || liste).getClientRects().length;   // petite largeur : la liste était masquée pendant la lecture
        section.removeAttribute('data-vue');
        var li = etat.courant ? liste.querySelector('li[data-review-id="' + etat.courant + '"] a') : null;
        etat.courant = ''; marquer(''); adresse();
        // 5.6.108 (lot A) : liste masquée pendant la lecture : son défilement et celui de la page sont restitués tels qu'avant l'ouverture ;
        // liste restée visible : la personne a pu la faire défiler, la position actuelle est gardée
        var d = cachee ? etat.defilement : null; etat.defilement = null;
        if (d) { if (zoneListe) zoneListe.scrollTop = d.zone; liste.scrollTop = d.liste; racine.scrollTo(d.x, d.y); }
        if (li) li.focus({ preventScroll: !!d });
      },
      reessayer: function (s) { lecteur.voirSection(s); }
    });
    lecteur = creerLecteur({ api: api, ui: ui, confirmerBrouillon: dialogueSaisie(section, function () { return lecteur; }), nouvelleCle: nouvelleCle,
                             sauverAvant: function () { return article.axSauver ? article.axSauver() : false; } });
    relier(article, lecteur, ui);

    function ouvrirLigne(id, declencheur) {
      var precedent = etat.courant;
      if (section.getAttribute('data-vue') !== 'detail' || !etat.defilement)   // 5.6.108 (lot A) : position de lecture de la liste, rendue à la fermeture
        etat.defilement = { zone: zoneListe ? zoneListe.scrollTop : 0, liste: liste.scrollTop, x: racine.scrollX || 0, y: racine.scrollY || 0 };
      marquer(id);
      section.setAttribute('data-vue', 'detail');
      etat.declencheur = declencheur || null;
      return lecteur.ouvrir(id).then(function (ok) {
        if (!ok && lecteur.projet() && lecteur.projet().id === precedent) { marquer(precedent); return false; }   // l'avocat est resté sur sa saisie
        if (ok) { adresse(); var t = article.querySelector('[data-ax100-sujet]'); if (racine.matchMedia && racine.matchMedia('(max-width: 64rem)').matches) t.focus({ preventScroll: true }); }
        return ok;
      });
    }

    liste.addEventListener('click', function (ev) {
      var a = ev.target.closest ? ev.target.closest('a[data-review-id]') : null;
      if (!a || ev.ctrlKey || ev.metaKey || ev.shiftKey || ev.button) return;   // clic ordinaire : lecteur ; clic avec modificateur : page de repli
      ev.preventDefault();
      ouvrirLigne(a.getAttribute('data-review-id'), a);
    });
    liste.addEventListener('keydown', function (ev) {
      if (ev.key !== 'ArrowDown' && ev.key !== 'ArrowUp') return;
      var liens = Array.prototype.slice.call(liste.querySelectorAll('a[data-review-id]'));
      var i = liens.indexOf(document.activeElement);
      if (i < 0) return;
      ev.preventDefault();
      var cible = liens[ev.key === 'ArrowDown' ? Math.min(liens.length - 1, i + 1) : Math.max(0, i - 1)];
      if (cible) cible.focus({ preventScroll: true });   /* 5.6.115 (E3) : la liste défile seule (scrollIntoView « nearest »), jamais la page */
      if (cible && cible.scrollIntoView) cible.scrollIntoView({ block: 'nearest' });
    });
    suite.addEventListener('click', function () { chargerListe(true); });

    async function changerFiltre(source, q) {
      if (lecteur.sale() && !(await dialogueSaisie(section, function () { return lecteur; })('changer'))) return;
      if (lecteur.projet()) await lecteur.fermer();
      if (source !== etat.source) { try { api.filtre(source).catch(function () { /* préférence non mémorisée : le filtre s'applique quand même */ }); } catch (e) { /* idem */ } }
      etat.source = source; etat.q = q; etat.curseur = ''; etat.imapLu = false; etat.nbImap = 0; etat.gmailLu = false; etat.nbGmail = 0; etat.courant = '';
      majAlerte('imap', ''); majAlerte('gmail', '');
      section.setAttribute('data-source', source);
      Array.prototype.forEach.call(section.querySelectorAll('[data-ax100-filtre]'), function (f) {
        if (f.getAttribute('data-ax100-filtre') === source) f.setAttribute('aria-current', 'page'); else f.removeAttribute('aria-current');
      });
      if (recherche && recherche.elements.source) recherche.elements.source.value = source;
      vide.textContent = TEXTES.fin;
      adresse();
      liste.textContent = '';
      await chargerListe(false);
      await chargerBrouillons();
      await chargerGmail();
    }
    section.addEventListener('click', function (ev) {
      var f = ev.target.closest ? ev.target.closest('[data-ax100-filtre]') : null;
      if (f && !ev.ctrlKey && !ev.metaKey) { ev.preventDefault(); changerFiltre(f.getAttribute('data-ax100-filtre'), etat.q); }
      if (ev.target.closest && ev.target.closest('[data-ax100-retour]')) { ev.preventDefault(); lecteur.fermer(); }
    });
    if (recherche) recherche.addEventListener('submit', function (ev) {
      ev.preventDefault();
      changerFiltre(etat.source, String(recherche.elements.q.value || '').slice(0, 120));
    });
    section.addEventListener('keydown', function (ev) {
      if (ev.key === 'Escape' && section.getAttribute('data-vue') === 'detail' && !document.querySelector('dialog[open]')) lecteur.fermer();
    });
    racine.addEventListener('beforeunload', function (ev) { if (lecteur.sale()) { ev.preventDefault(); ev.returnValue = ''; } });

    /* Hauteur : la grille occupe l'espace restant du poste ; seules la liste et le corps du lecteur défilent. */
    var ajuster = function () {
      var haut = Math.max(0, Math.round(section.getBoundingClientRect().top + (racine.scrollY || 0)));
      section.style.setProperty('--ax100-haut', haut + 'px');
      /* 5.6.115 (E3) : marge ou pied de page sous la grille (variable selon le style) : la page ne défile jamais en entier */
      var deborde = document.scrollingElement.scrollHeight - racine.innerHeight;
      var large = !(racine.matchMedia && racine.matchMedia('(max-width: 64rem)').matches);   // petite largeur : un panneau à la fois, inchangé
      if (large && deborde > 0 && section.getBoundingClientRect().height - deborde >= 320) section.style.setProperty('--ax100-haut', (haut + deborde) + 'px');
    };
    ajuster();
    racine.addEventListener('resize', ajuster);
    /* 5.6.115 (E3) : hauteur remesurée en continu — un bandeau qui apparaît au-dessus, un en-tête qui passe sur deux lignes, une police
       chargée tard : la grille reprend la place exacte (une mesure par image au plus). */
    if (typeof racine.ResizeObserver === 'function') {
      var prevuHaut = 0;
      var remesurer = function () { if (prevuHaut) return; prevuHaut = racine.requestAnimationFrame(function () { prevuHaut = 0; ajuster(); }); };
      var obs = new racine.ResizeObserver(remesurer);
      obs.observe(document.body);
      var tete = section.querySelector('.ax100-tete'); if (tete) obs.observe(tete);
    }

    etat.courant = section.getAttribute('data-item') || '';
    afficherTotal();
    var depart = !LOCALES[etat.source] ? chargerListe(false) : Promise.resolve();
    depart.then(chargerBrouillons).then(chargerGmail);
    if (etat.courant) ouvrirLigne(etat.courant, null);
    /* 5.6.111 (lot U, U01) : position de la liste gardée pour l'onglet (par filtre et recherche) et rendue au retour (Précédent, rechargement) ;
       à défaut, la ligne ouverte est amenée dans la liste. Rien n'est envoyé : stockage de session du navigateur seulement. */
    if (zoneListe) {
      var clePos = 'ax111:relecture:' + (etat.source || 'tous') + ':' + (etat.q || '');
      var garde = null;
      try { garde = racine.sessionStorage.getItem(clePos); } catch (e) { /* stockage refusé */ }
      depart.then(function () {
        if (garde !== null && +garde > 0) zoneListe.scrollTop = +garde;
        else if (etat.courant) {
          var vue = zoneListe.querySelector('li[data-review-id="' + String(etat.courant).replace(/["\\]/g, '') + '"]');
          if (vue && vue.scrollIntoView) vue.scrollIntoView({ block: 'nearest' });
        }
      });
      var prevu = 0;
      zoneListe.addEventListener('scroll', function () {
        if (prevu) return;
        prevu = racine.setTimeout(function () { prevu = 0; try { racine.sessionStorage.setItem(clePos, String(Math.round(zoneListe.scrollTop))); } catch (e) { /* stockage refusé */ } }, 200);
      }, { passive: true });
    }
    return { lecteur: lecteur, recharger: function () { return changerFiltre(etat.source, etat.q); } };
  }

  AX100.lecteur = { creerLecteur: creerLecteur, creerApi: creerApi, monter: monter, monterPage: monterPage, echeanceReport: echeanceReport, TEXTES: TEXTES,
                    TYPE_CONTRAT: TYPE_CONTRAT, modelePourquoi: modelePourquoi, modeleCompleter: modeleCompleter };   /* 5.6.118 (lot H) : modèles relus côté client */

  if (typeof document !== 'undefined') {
    var demarrer = function () {
      Array.prototype.forEach.call(document.querySelectorAll('[data-ax100-relecture]'), function (s) {
        if (!s.__ax100) s.__ax100 = monterPage(s);
      });
    };
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', demarrer); else demarrer();
  }
  if (typeof module !== 'undefined' && module.exports) module.exports = AX100.lecteur;
})(typeof window !== 'undefined' ? window : globalThis);
