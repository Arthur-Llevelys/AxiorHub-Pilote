/* AxiorHub 5.6.118 (lot F, F1) — sauvegarde sûre commune des zones de rédaction (brouillon de courriel, projet de réponse, document,
   notes). Une seule mécanique, branchée par chaque zone :
   - ligne d'état sous la zone : « Enregistrement… », « Enregistré à 14 h 32 » SEULEMENT au reçu du serveur, « Hors connexion, copie locale
     conservée », erreur explicite ; jamais d'état « enregistré » supposé ;
   - enregistrement après une courte pause de frappe, à la sortie du champ (changement de sélection) et à la fermeture (pagehide,
     visibilitychange : fetch keepalive fourni par la zone quand c'est possible, sinon copie locale) ;
   - numéro de commande STABLE : la même clé est renvoyée tant que le contenu envoyé ne change pas (un nouvel essai après une réponse perdue
     est reconnu par le serveur, jamais rejoué deux fois) ;
   - copie locale de secours limitée au compte et au poste (clé « ax118:<préfixe>:<repère du compte>:<zone>:<identifiant> », repère court
     du compte, jamais son identifiant), datée, gardée 7 jours, purgée à l'ouverture et à la déconnexion ; stockage bloqué = la page marche
     quand même (tout accès est entouré de try/catch) ;
   - « Récupérer ma saisie » au retour : jamais de reprise silencieuse, jamais de copie jetée sans prévenir (seule une copie identique au
     texte enregistré disparaît d'elle-même : rien n'est perdu) ;
   - comparaison ligne à ligne (« Votre texte » / « Texte enregistré ailleurs ») au conflit : aucun choix n'écrase le texte de l'autre sans
     que la personne l'ait vu à l'écran.
   Textes : catalogue commun (clés js.sauv118.*, élément #l5631-msg ou #sauv118-msg) ; tout est écrit par textContent ; aucun style en ligne
   dans le HTML (politique de sécurité). API : window.axSauvegarde118. */
(function (racine) {
  'use strict';
  if (racine.axSauvegarde118) return;
  var doc = racine.document;
  var PREFIXE = 'ax118:', GARDE_MS = 7 * 24 * 3600 * 1000, MAX_COPIE = 1500000, MAX_LIGNES = 1500, ANCIEN_NOTES = 'n113-brouillon:';

  /* Repli français (le catalogue de la page l'emporte toujours ; mêmes textes que agent/locales/fr.json). */
  var FR = {
    encours: 'Enregistrement…', enregistre: 'Enregistré à {heure}', modifie: 'Modifications non enregistrées',
    hors: 'Hors connexion, copie locale conservée', hors_sans_copie: 'Hors connexion : votre texte reste à l’écran (copie locale impossible sur ce poste)',
    erreur: 'Non enregistré ({detail}). Votre texte reste ici ; copie locale conservée.', erreur_sans_copie: 'Non enregistré ({detail}). Votre texte reste ici.',
    conflit: 'Non enregistré : ce texte a été modifié ailleurs. Comparez avant de choisir.',
    copie_seule: 'Copie locale conservée à {heure} (pas encore enregistrée sur le serveur)',
    date_heure: '{date} à {heure}',
    'reprise.texte': 'Une saisie non enregistrée du {quand} est conservée sur ce poste.',
    'reprise.base': 'Le texte enregistré a changé depuis : comparez avant de la récupérer.',
    'reprise.recuperer': 'Récupérer ma saisie', 'reprise.comparer': 'Comparer', 'reprise.ecarter': 'Écarter cette copie',
    'reprise.ecarter_confirmer': 'Écarter définitivement cette copie locale ? Le texte enregistré n’est pas touché.',
    'reprise.ecartee': 'Copie locale écartée.', 'reprise.recuperee': 'Saisie récupérée : elle va être enregistrée.',
    'comp.titre': 'Ce texte a été modifié ailleurs', 'comp.explication': 'Rien n’a été écrasé. Comparez les deux versions ligne à ligne, puis choisissez.',
    'comp.titre_reprise': 'Votre saisie conservée et le texte enregistré', 'comp.mien': 'Votre texte', 'comp.autre': 'Texte enregistré ailleurs',
    'comp.copie': 'Votre saisie conservée', 'comp.enregistre': 'Texte enregistré',
    'comp.seulement_mien': 'Seulement dans votre texte :', 'comp.seulement_autre': 'Seulement dans l’autre texte :', 'comp.commun': 'Commun :',
    'comp.identiques': 'Les deux textes sont identiques.', 'comp.trop_long': 'Textes trop longs pour une comparaison ligne à ligne : les deux textes complets sont affichés.',
    'comp.texte_complet': 'Texte complet : {nom}', 'comp.garder_mien': 'Garder mon texte (remplace l’autre version)',
    'comp.prendre_autre': 'Reprendre le texte enregistré ailleurs', 'comp.fermer': 'Fermer la comparaison', 'comp.resume': '{plus} ligne(s) seulement dans votre texte, {moins} seulement dans l’autre.',
    'ia.titre': 'Proposition de l’IA : à comparer avant de l’insérer', 'ia.avant': 'Texte actuel', 'ia.apres': 'Texte après insertion', 'ia.ajout': 'Ajouté par l’insertion :',
    'ia.appliquer': 'Confirmer l’insertion', 'ia.ecarter': 'Ne pas insérer', 'ia.explication': 'Rien n’est modifié tant que vous n’avez pas choisi « Confirmer l’insertion ».',
    'courriel.ailleurs': 'Ce brouillon a été modifié dans un autre onglet : votre version est enregistrée à part dans Brouillons et l’autre version est conservée.',
    'courriel.garder_deux': 'Garder les deux brouillons',
    'courriel.corbeille_autre': 'Mettre l’autre version à la corbeille',
    'courriel.ouvrir_autre': 'Ouvrir l’autre version',
    'courriel.autre_corbeille': 'L’autre version est dans la corbeille (récupérable dans la messagerie).',
    'courriel.absent': 'Le brouillon précédent n’existe plus (envoyé ou supprimé ailleurs) : votre version est enregistrée comme nouveau brouillon.',
    'courriel.titre_ailleurs': 'Deux versions de ce brouillon',
    'courriel.ma_version': 'Votre version (enregistrée à part)',
    'courriel.autre_version': 'Version de l’autre onglet',
    'document.manuel': 'Chaque enregistrement crée une version du document : enregistrez quand vous êtes prêt ; votre saisie est copiée sur ce poste en attendant.',
    'document.copie': 'Enregistrer mon texte comme copie',
    'document.recharger': 'Recharger la dernière version',
    'wordcraft.hors': 'Hors connexion : la version reste dans l’éditeur ; elle sera renvoyée (même numéro de commande) au retour de la connexion.'
  };
  var messages = null;
  function charger() {
    if (messages) return messages;
    var trouve = {}, vu = false;
    ['l5631-msg', 'sauv118-msg'].forEach(function (id) {
      try {
        var n = doc.getElementById(id);
        if (n) { var d = JSON.parse(n.textContent || '{}'); Object.keys(d).forEach(function (k) { trouve[k] = d[k]; }); vu = true; }
      } catch (e) { /* catalogue illisible : repli français */ }
    });
    if (vu) messages = trouve;
    return trouve;
  }
  function T(k, v) {
    var s = charger()['js.sauv118.' + k];
    if (s === undefined || s === null) s = FR[k] !== undefined ? FR[k] : k;
    if (typeof s === 'object') s = s.other || '';
    return v ? String(s).replace(/\{(\w+)\}/g, function (x, n) { return v[n] !== undefined && v[n] !== null ? v[n] : x; }) : String(s);
  }
  function meta(n) { var x = doc.querySelector('meta[name="' + n + '"]'); return x ? (x.getAttribute('content') || '') : ''; }
  function langue() { return String((doc.documentElement && doc.documentElement.lang) || 'fr').slice(0, 2).toLowerCase(); }
  function heure(d) {
    d = d || new Date();
    if (langue() === 'fr') return d.getHours() + ' h ' + ('0' + d.getMinutes()).slice(-2);
    try { return d.toLocaleTimeString(langue(), { hour: '2-digit', minute: '2-digit' }); } catch (e) { return d.getHours() + ':' + ('0' + d.getMinutes()).slice(-2); }
  }
  function quand(t) {
    var d = new Date(t || Date.now()), date;
    try { date = d.toLocaleDateString(langue() === 'fr' ? 'fr-FR' : langue()); } catch (e) { date = d.toISOString().slice(0, 10); }
    return T('date_heure', { date: date, heure: heure(d) });
  }
  function nouvelleCle(prefixe) {
    var t = new Uint8Array(16), c = racine.crypto;
    if (c && c.getRandomValues) c.getRandomValues(t); else for (var i = 0; i < 16; i++) t[i] = Math.floor(Math.random() * 256);
    return (prefixe || 's118') + '-' + Array.prototype.map.call(t, function (o) { return ('0' + o.toString(16)).slice(-2); }).join('');
  }
  function el(tag, cls, texte) { var n = doc.createElement(tag); if (cls) n.className = cls; if (texte !== undefined && texte !== null) n.textContent = texte; return n; }
  function bouton(texte, cls) { var b = el('button', 'ax-btn ' + (cls || 'ghost'), texte); b.type = 'button'; return b; }

  /* ------------------------------------------------------------------ clés de commande stables */
  /* pour(signature) : même clé tant que la signature (contenu envoyé + version attendue) ne change pas ; acquitter() après un reçu. */
  function cles(prefixe) {
    var dernier = null;
    return {
      pour: function (signature) {
        var s = typeof signature === 'string' ? signature : JSON.stringify(signature);
        if (!dernier || dernier.sig !== s) dernier = { sig: s, cle: nouvelleCle(prefixe) };
        return dernier.cle;
      },
      acquitter: function () { dernier = null; },
      courante: function () { return dernier ? dernier.cle : ''; }
    };
  }

  /* ------------------------------------------------------------------ copie locale (compte + poste, 7 jours) */
  function stock(fn) { try { return fn(racine.localStorage); } catch (e) { return null; } }
  function compte(explicite) { return String(explicite || meta('axiorhub-compte') || '').replace(/[^\w-]/g, '').slice(0, 40); }
  function cleCopie(zone, id, cpt) {
    var c = compte(cpt);
    if (!c || !zone) return '';
    return PREFIXE + meta('axiorhub-prefix') + ':' + c + ':' + String(zone).replace(/:/g, '_') + ':' + String(id === undefined || id === null || id === '' ? 'nouveau' : id);
  }
  var copie = {
    ecrire: function (zone, id, contenu, base, cpt) {
      var k = cleCopie(zone, id, cpt);
      if (!k) return false;
      var t = Date.now(), v;
      try { v = JSON.stringify({ v: 1, t: t, expire: t + GARDE_MS, base: base === undefined ? null : base, contenu: contenu }); } catch (e) { return false; }
      if (v.length > MAX_COPIE) return false;
      return stock(function (s) { s.setItem(k, v); return true; }) === true;
    },
    lire: function (zone, id, cpt) {
      var k = cleCopie(zone, id, cpt);
      if (!k) return null;
      var brut = stock(function (s) { return s.getItem(k); });
      if (!brut) return null;
      var d = null;
      try { d = JSON.parse(brut); } catch (e) { d = null; }
      if (!d || typeof d !== 'object' || !d.expire || d.expire < Date.now()) { stock(function (s) { s.removeItem(k); }); return null; }
      return d;
    },
    oublier: function (zone, id, cpt) { var k = cleCopie(zone, id, cpt); if (k) stock(function (s) { s.removeItem(k); }); },
    /* Copies périmées (tous comptes) retirées ; tout=true : toutes les copies du compte courant (déconnexion). */
    purger: function (tout, cpt) {
      var maintenant = Date.now(), c = compte(cpt), debutDuCompte = PREFIXE + meta('axiorhub-prefix') + ':' + c + ':', retirees = 0;
      stock(function (s) {
        var a = [];
        for (var i = 0; i < s.length; i++) { var k = s.key(i); if (k && (k.indexOf(PREFIXE) === 0 || k.indexOf(ANCIEN_NOTES) === 0)) a.push(k); }
        a.forEach(function (k) {
          var d = null;
          try { d = JSON.parse(s.getItem(k) || 'null'); } catch (e) { d = null; }
          var expire = d && (d.expire || (d.t ? d.t + GARDE_MS : 0));
          var duCompte = c && k.indexOf(debutDuCompte) === 0;   // anciennes copies des notes (5.6.113) : durée de conservation seulement
          if (!expire || expire < maintenant || (tout && duCompte)) { s.removeItem(k); retirees += 1; }
        });
      });
      return retirees;
    },
    cle: cleCopie
  };

  /* ------------------------------------------------------------------ comparaison ligne à ligne (plus longue sous-suite commune) */
  function lignes(t) { return String(t === undefined || t === null ? '' : t).replace(/\r\n?/g, '\n').split('\n'); }
  function diff(mien, autre) {
    var a = lignes(mien), b = lignes(autre);
    if (a.length > MAX_LIGNES || b.length > MAX_LIGNES) return null;
    var debut = 0;
    while (debut < a.length && debut < b.length && a[debut] === b[debut]) debut++;
    var finA = a.length, finB = b.length;
    while (finA > debut && finB > debut && a[finA - 1] === b[finB - 1]) { finA--; finB--; }
    var x = a.slice(debut, finA), y = b.slice(debut, finB), n = x.length, m = y.length, i, j;
    var l = [];
    for (i = 0; i <= n; i++) { l.push(new Int32Array(m + 1)); }
    for (i = n - 1; i >= 0; i--) for (j = m - 1; j >= 0; j--) l[i][j] = x[i] === y[j] ? l[i + 1][j + 1] + 1 : Math.max(l[i + 1][j], l[i][j + 1]);
    var out = [];
    for (i = 0; i < debut; i++) out.push({ op: 'egal', texte: a[i] });
    i = 0; j = 0;
    while (i < n || j < m) {
      if (i < n && j < m && x[i] === y[j]) { out.push({ op: 'egal', texte: x[i] }); i++; j++; }
      else if (j < m && (i >= n || l[i][j + 1] >= l[i + 1][j])) { out.push({ op: 'autre', texte: y[j] }); j++; }
      else { out.push({ op: 'mien', texte: x[i] }); i++; }
    }
    for (i = finA; i < a.length; i++) out.push({ op: 'egal', texte: a[i] });
    return out;
  }

  /* comparer({titre, explication, mien, autre, nomMien, nomAutre, choix:[{libelle, principal, action}]}) → élément <section> ;
     un choix n'est proposé qu'avec les deux textes affichés juste au-dessus. */
  function comparer(o) {
    var s = el('section', 'sv118-comparaison');
    s.setAttribute('role', 'region');
    var t = el('h3', 'sv118-comparaison-titre', o.titre || T('comp.titre'));
    t.id = nouvelleCle('sv118-t');
    s.setAttribute('aria-labelledby', t.id);
    s.appendChild(t);
    if (o.explication !== false) s.appendChild(el('p', 'sv118-aide', o.explication || T('comp.explication')));
    var nomMien = o.nomMien || T('comp.mien'), nomAutre = o.nomAutre || T('comp.autre');
    var d = diff(o.mien, o.autre);
    if (!d) s.appendChild(el('p', 'sv118-aide', T('comp.trop_long')));
    else {
      var plus = 0, moins = 0;
      d.forEach(function (x) { if (x.op === 'mien') plus++; else if (x.op === 'autre') moins++; });
      if (!plus && !moins) s.appendChild(el('p', 'sv118-aide', T('comp.identiques')));
      else {
        s.appendChild(el('p', 'sv118-resume', T('comp.resume', { plus: plus, moins: moins })));
        var ol = el('ol', 'sv118-diff'), autour = 2, garder = d.map(function () { return false; });
        d.forEach(function (x, i) { if (x.op !== 'egal') for (var k = Math.max(0, i - autour); k <= Math.min(d.length - 1, i + autour); k++) garder[k] = true; });
        var saute = false;
        d.forEach(function (x, i) {
          if (!garder[i]) { if (!saute) { ol.appendChild(el('li', 'sv118-saut', '…')); saute = true; } return; }
          saute = false;
          var li = el('li', 'sv118-' + x.op);
          var signe = x.op === 'mien' ? (o.signeMien || T('comp.seulement_mien')) : x.op === 'autre' ? (o.signeAutre || T('comp.seulement_autre')) : T('comp.commun');
          li.appendChild(el('span', 'sv118-signe', signe + ' '));
          li.appendChild(el(x.op === 'mien' ? 'ins' : x.op === 'autre' ? 'del' : 'span', 'sv118-ligne', x.texte || ' '));
          ol.appendChild(li);
        });
        s.appendChild(ol);
      }
    }
    [[nomMien, o.mien], [nomAutre, o.autre]].forEach(function (p) {
      var det = el('details', 'sv118-complet');
      det.appendChild(el('summary', '', T('comp.texte_complet', { nom: p[0] })));
      det.appendChild(el('pre', 'sv118-texte', p[1] || ''));
      if (!d) det.open = true;
      s.appendChild(det);
    });
    var actions = el('div', 'sv118-actions');
    (o.choix || []).forEach(function (c) {
      var b = bouton(c.libelle, c.principal ? '' : 'ghost');
      b.addEventListener('click', function () { c.action(s, b); });
      actions.appendChild(b);
    });
    s.appendChild(actions);
    s.fermer = function () { if (s.parentNode) s.parentNode.removeChild(s); };
    return s;
  }

  /* ------------------------------------------------------------------ ligne d'état */
  function ligneEtat(apres, cls) {
    var p = el('p', 'sv118-etat' + (cls ? ' ' + cls : ''));
    p.setAttribute('role', 'status');
    p.setAttribute('aria-live', 'polite');
    p.setAttribute('data-sv118-etat', '');
    if (apres && apres.parentNode) apres.parentNode.insertBefore(p, apres.nextSibling);
    return p;
  }
  function afficher(p, nature, v) {
    if (!p) return;
    var texte = { encours: T('encours'), enregistre: T('enregistre', { heure: (v && v.heure) || heure() }), modifie: T('modifie'), conflit: T('conflit'),
                  hors: (v && v.sansCopie) ? T('hors_sans_copie') : T('hors'), copie: T('copie_seule', { heure: heure() }),
                  erreur: (v && v.sansCopie) ? T('erreur_sans_copie', { detail: (v && v.detail) || '' }) : T('erreur', { detail: (v && v.detail) || '' }),
                  vide: '' }[nature];
    p.textContent = texte === undefined ? String(nature || '') : texte;
    p.setAttribute('data-sv118', nature || '');
    p.classList.toggle('sv118-mauvais', nature === 'erreur' || nature === 'conflit' || nature === 'hors');
  }

  /* Erreur « sans réponse du serveur » : fetch refusé (TypeError), aucun statut HTTP, ou navigateur hors ligne. */
  function horsConnexion(err) {
    if (racine.navigator && racine.navigator.onLine === false) return true;
    if (!err) return false;
    var st = err.statut !== undefined ? err.statut : err.status;
    return !(typeof st === 'number' && st > 0);
  }

  /* ------------------------------------------------------------------ contrôleur d'une zone
     o : {etat (élément <p> de la ligne d'état), envoyer(contenu, cle) → Promise(reçu), lire() → contenu (avec la version attendue),
          signature(contenu) (facultatif), auto (défaut true), delai (2000 ms), intervalleMin (0), peut() → booléen,
          copie: {zone, id() , base()}, surRecu(reçu, contenu), surConflit(err, contenu), fermeture(contenu, cle) → booléen,
          champs: [éléments écoutés : input, blur]} */
  function zone(o) {
    var rev = 0, acquis = 0, enCours = false, encore = false, minuteur = 0, arrete = false, conflit = false, vol = Promise.resolve(false);
    var dernierFin = 0, attente = 0, k = cles(o.prefixe), copieOk = true, etat = o.etat || null;
    var delai = o.delai === undefined ? 2000 : o.delai;
    var sale = function () { return rev > acquis; };
    function idCopie() { return o.copie ? (typeof o.copie.id === 'function' ? o.copie.id() : o.copie.id) : null; }
    function garderCopie() {
      if (!o.copie || !o.lire) return false;
      var c = o.lire();
      if (!c) return false;
      copieOk = copie.ecrire(o.copie.zone, idCopie(), c, o.copie.base ? o.copie.base() : null, o.copie.compte);
      return copieOk;
    }
    function oublierCopie() { if (o.copie) copie.oublier(o.copie.zone, idCopie(), o.copie.compte); }
    function planifier(ms) {
      racine.clearTimeout(minuteur);
      if (o.auto === false || arrete || conflit) return;
      var reste = Math.max(ms === undefined ? delai : ms, o.intervalleMin ? (dernierFin + o.intervalleMin - Date.now()) : 0);
      minuteur = racine.setTimeout(function () { maintenant(); }, reste);
    }
    function marquer() {
      rev += 1;
      garderCopie();
      if (!enCours && !conflit) afficher(etat, o.auto === false ? (copieOk && o.copie ? 'copie' : 'modifie') : 'modifie');
      planifier();
    }
    function attendreConnexion() {
      if (attente) return;
      var reprendre = function () { racine.removeEventListener('online', reprendre); racine.clearTimeout(attente); attente = 0; if (sale()) maintenant(); };
      racine.addEventListener('online', reprendre);
      attente = racine.setTimeout(reprendre, 30000);
    }
    function maintenant(force) {
      racine.clearTimeout(minuteur);
      if (arrete || conflit || typeof o.envoyer !== 'function') return Promise.resolve(false);   // zone sans envoi automatique : la page décide
      if (enCours) { encore = true; return vol; }
      if (!sale() && !force) return Promise.resolve(true);
      if (o.peut && !o.peut()) { planifier(1000); return Promise.resolve(false); }
      var r = rev, c = o.lire ? o.lire() : null;
      if (o.lire && !c) return Promise.resolve(false);
      var cle = o.lire ? k.pour(o.signature ? o.signature(c) : c) : '';
      enCours = true;
      afficher(etat, 'encours');
      vol = Promise.resolve().then(function () { return o.envoyer(c, cle); }).then(function (recu) {
        if (recu === false) { afficher(etat, sale() ? 'modifie' : 'vide'); return false; }   // la zone a décidé de ne rien envoyer
        acquis = Math.max(acquis, r);
        k.acquitter();
        if (sale()) garderCopie(); else oublierCopie();
        afficher(etat, sale() ? 'modifie' : 'enregistre');
        if (o.surRecu) o.surRecu(recu, c);
        return true;
      }, function (err) {
        var gardee = garderCopie();
        if (horsConnexion(err)) { afficher(etat, 'hors', { sansCopie: !gardee }); attendreConnexion(); }
        else if (err && (err.statut === 409 || err.status === 409) && o.surConflit) { conflit = true; afficher(etat, 'conflit'); o.surConflit(err, c); }
        else afficher(etat, 'erreur', { detail: (err && err.message) || '', sansCopie: !gardee });
        return false;
      }).then(function (ok) {
        enCours = false; dernierFin = Date.now();
        if (encore) { encore = false; if (sale() && !conflit) planifier(); }
        return ok;
      });
      return vol;
    }
    function fermeture() {
      if (arrete || !sale()) return;
      garderCopie();
      if (o.fermeture && o.lire) {
        var c = o.lire();
        if (c) { try { o.fermeture(c, k.pour(o.signature ? o.signature(c) : c)); } catch (e) { /* copie locale gardée */ } }
      }
    }
    var surCache = function () { if (doc.visibilityState === 'hidden') fermeture(); };
    racine.addEventListener('pagehide', fermeture);
    doc.addEventListener('visibilitychange', surCache);
    (o.champs || []).forEach(function (ch) {
      if (!ch) return;
      ch.addEventListener('input', marquer);
      ch.addEventListener('blur', function () { if (sale() && o.auto !== false) maintenant(); });
    });
    return {
      marquer: marquer, maintenant: maintenant, sale: sale, garderCopie: garderCopie, oublierCopie: oublierCopie, fermeture: fermeture,
      revision: function () { return rev; },
      acquitter: function (r, recu) {   // reçu obtenu hors du contrôleur (bouton « Enregistrer ») : n'acquitte que l'instantané envoyé
        if (typeof r !== 'number' || r < 0 || r > rev) return;
        acquis = Math.max(acquis, r); k.acquitter();
        if (sale()) garderCopie(); else oublierCopie();
        afficher(etat, sale() ? 'modifie' : 'enregistre', recu && recu.heure ? { heure: recu.heure } : null);
      },
      enConflit: function () { return conflit; },
      resoudre: function () { conflit = false; k.acquitter(); },   // choix fait après comparaison
      etat: function (nature, v) { afficher(etat, nature, v); },
      element: function () { return etat; },
      cle: function (contenu) { return k.pour(o.signature ? o.signature(contenu) : contenu); },
      arreter: function () { arrete = true; racine.clearTimeout(minuteur); },
      reprendre: function () { arrete = false; if (sale()) planifier(); },
      detacher: function () { arrete = true; racine.clearTimeout(minuteur); racine.removeEventListener('pagehide', fermeture); doc.removeEventListener('visibilitychange', surCache); },
      vider: function () { rev = 0; acquis = 0; conflit = false; k.acquitter(); afficher(etat, 'vide'); }
    };
  }

  /* ------------------------------------------------------------------ « Récupérer ma saisie »
     reprise({zone, id, compte, base, texte(contenu) → texte comparable, identique(contenu) → booléen, actuel → texte enregistré,
              appliquer(contenu), conteneur, avant}) → élément du bandeau, ou null (aucune copie, ou copie identique au texte enregistré). */
  function reprise(o) {
    var c = copie.lire(o.zone, o.id, o.compte);
    if (!c) return null;
    if (o.identique && o.identique(c.contenu)) { copie.oublier(o.zone, o.id, o.compte); return null; }
    var baseChangee = o.base !== undefined && o.base !== null && c.base !== null && c.base !== undefined && String(c.base) !== String(o.base);
    var b = el('div', 'sv118-reprise');
    b.setAttribute('role', 'alert');
    b.setAttribute('data-sv118-reprise', '');
    b.appendChild(el('p', '', T('reprise.texte', { quand: quand(c.t) })));
    if (baseChangee) b.appendChild(el('p', 'sv118-aide', T('reprise.base')));
    var actions = el('div', 'sv118-actions');
    var recuperer = bouton(T('reprise.recuperer'), ''), voir = bouton(T('reprise.comparer')), ecarter = bouton(T('reprise.ecarter'));
    recuperer.setAttribute('data-sv118-recuperer', '');
    var fini = function (msg) { if (b.parentNode) b.parentNode.removeChild(b); if (o.annoncer && msg) o.annoncer(msg); };
    var appliquer = function () { o.appliquer(c.contenu, c); fini(T('reprise.recuperee')); };
    var montrer = function () {
      var vieux = b.querySelector('.sv118-comparaison');
      if (vieux) { vieux.fermer(); return; }
      b.appendChild(comparer({ titre: T('comp.titre_reprise'), explication: false, mien: o.texte(c.contenu), autre: o.actuel || '',
        nomMien: T('comp.copie'), nomAutre: T('comp.enregistre'),
        choix: [{ libelle: T('reprise.recuperer'), principal: true, action: appliquer }, { libelle: T('comp.fermer'), action: function (s) { s.fermer(); } }] }));
    };
    recuperer.addEventListener('click', function () { if (baseChangee && !b.querySelector('.sv118-comparaison')) montrer(); else appliquer(); });
    voir.addEventListener('click', montrer);
    ecarter.addEventListener('click', function () {
      if (racine.confirm && !racine.confirm(T('reprise.ecarter_confirmer'))) return;
      copie.oublier(o.zone, o.id, o.compte); fini(T('reprise.ecartee'));
    });
    [recuperer, voir, ecarter].forEach(function (x) { actions.appendChild(x); });
    b.appendChild(actions);
    if (o.conteneur) o.conteneur.insertBefore(b, o.avant || o.conteneur.firstChild);
    b.copie = c;
    b.fermer = function () { fini(''); };
    return b;
  }

  /* ------------------------------------------------------------------ envoi à la fermeture */
  function keepalive(url, corps, csrf) {
    var texte;
    try { texte = JSON.stringify(corps); } catch (e) { return false; }
    if (texte.length > 60000 || typeof racine.fetch !== 'function') return false;   // borne des requêtes keepalive : la copie locale suffit
    try {
      racine.fetch(url, { method: 'POST', credentials: 'same-origin', keepalive: true, cache: 'no-store',
        headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf || meta('axiorhub-csrf') }, body: texte }).catch(function () { /* copie locale */ });
      return true;
    } catch (e) { return false; }
  }

  /* ------------------------------------------------------------------ ouverture et déconnexion */
  function purgerOuverture() { copie.purger(false); }
  if (doc.readyState === 'loading') doc.addEventListener('DOMContentLoaded', purgerOuverture); else purgerOuverture();
  doc.addEventListener('submit', function (ev) {
    var f = ev.target;
    var action = f && f.getAttribute ? String(f.getAttribute('action') || '') : '';
    if (/\/deconnexion$/.test(action)) copie.purger(true);
  }, true);

  racine.axSauvegarde118 = { T: T, heure: heure, quand: quand, cle: nouvelleCle, cles: cles, copie: copie, diff: diff, comparer: comparer,
                             ligneEtat: ligneEtat, afficher: afficher, zone: zone, reprise: reprise, keepalive: keepalive, horsConnexion: horsConnexion,
                             GARDE_MS: GARDE_MS };
})(window);
