/* AxiorHub 5.6.120 (lot PR) — Produire en cartes, questions en cartes, assistant qui voit l'écran (produire56120.py).
   - Page des cartes : recherche locale (mots-clés servis par le serveur), dossier en cours (repris par les liens « Commencer »), Commencer :
     ouverture ou reprise du questionnaire existant (route m56108/questionnaire/creer, « reprendre ») puis questions en cartes.
   - Questions en cartes : une question par carte (choix et oui/non en boutons, parties du dossier en cartes, date et montant simples), « Je ne
     sais pas » et « Plus tard » toujours visibles, progression, Précédent / Suivant, récapitulatif modifiable, puis « Rédiger » (route existante :
     mission en arrière-plan, résultat à valider). Les réponses passent par m56108/questionnaire/repondre (révision attendue, clé d'idempotence).
     Cartes « mission » (assignation, conclusions, contrat) : mêmes cartes, réponses gardées dans ce navigateur, puis m568/mission5614/create.
   - Contexte d'écran : à chaque carte, un évènement « axiorhub:ecran » et la ligne « Je vois : … » du volet, SANS requête ; il ne part au serveur
     qu'avec une demande de la personne (v567.js, v568.js : champ ecran56120), réponses secrètes retirées. Une valeur proposée par l'assistant ou
     dite à la voix (« Retiens 120 000 euros ») s'affiche sur la carte : elle n'est retenue que par un clic sur « Retenir » ou par « oui ».
   Rien n'est retenu, rédigé ni envoyé sans geste ; aucune question suivante n'est ouverte seule. */
(function (racine) {
  'use strict';

  /* ------------------------------------------------------------------ fonctions pures (testées sous Node : tests/produire56120.cjs) */
  var SECRETS = /mot\s+de\s+passe|password|identifiant\s+de\s+connexion|code\s+(?:secret|confidentiel|pin|d.acc[eè]s)|\biban\b|carte\s+bancaire|cryptogramme/i;
  var SENSIBLE = /\b[A-Z]{2}\d{2}(?:\s?[A-Z0-9]{4}){3,7}\b|(?:^|[^\d])(?:\d[ -]?){13,19}(?:[^\d]|$)/;
  var MOIS = ['janvier', 'fevrier', 'mars', 'avril', 'mai', 'juin', 'juillet', 'aout', 'septembre', 'octobre', 'novembre', 'decembre'];
  var NOMS_MOIS = ['janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août', 'septembre', 'octobre', 'novembre', 'décembre'];

  function plat(t) {
    return String(t || '').normalize('NFD').replace(/[̀-ͯ]/g, '').replace(/[’']/g, ' ').toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim();
  }
  /* Une carte correspond si chacun des mots cherchés commence un mot de ses mots-clés (servis par le serveur, déjà mis à plat). */
  function correspond(mots, texte) {
    var cherche = plat(texte).split(' ').filter(function (m) { return m.length > 1; });
    if (!cherche.length) return true;
    var botte = ' ' + String(mots || '') + ' ';
    return cherche.every(function (m) { return botte.indexOf(' ' + m) >= 0; });
  }
  function estSecret(champ) { return SECRETS.test(String((champ && champ.libelle) || '') + ' ' + String((champ && champ.id) || '').replace(/_/g, ' ')) || Boolean(champ && champ.secret); }
  function deuxChiffres(n) { return (n < 10 ? '0' : '') + n; }
  function affichage(carte, valeur) {
    if (valeur === null || valeur === undefined || valeur === '') return '';
    if (carte.type === 'booleen') return valeur === true ? 'Oui' : (valeur === false ? 'Non' : String(valeur));
    if (carte.type === 'montant') {
      var p = String(valeur).split('.'), e = p[0].replace(/\B(?=(\d{3})+(?!\d))/g, ' ');
      return e + ',' + ((p[1] || '00') + '00').slice(0, 2) + ' ' + (carte.devise === 'EUR' || !carte.devise ? '€' : carte.devise);
    }
    if (carte.type === 'date') { var d = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(valeur)); return d ? d[3] + '/' + d[2] + '/' + d[1] : String(valeur); }
    return String(valeur);
  }
  /* « 120 000 euros », « 120.000 € », « 120000,5 » → « 120000.50 » ; '' si rien de sûr. */
  function normaliserMontant(texte) {
    var t = String(texte || '').replace(/[  ]/g, ' ');
    var m = /(\d{1,3}(?:[ .]\d{3})+|\d+)(?:,(\d{1,2}))?/.exec(t);
    if (!m) return '';
    var entier = m[1].replace(/[ .]/g, '');
    if (entier.length > 18) return '';
    var mille = /\b(?:k|mille)\b/i.test(t.slice(m.index + m[0].length, m.index + m[0].length + 8)) ? '000' : '';
    return entier.replace(/^0+(?=\d)/, '') + mille + (m[2] ? '.' + (m[2] + '0').slice(0, 2) : '');
  }
  /* « 12/03/2027 », « 12 mars 2027 », « 1er mars 2027 », « 2027-03-12 » → « 2027-03-12 » ; '' si rien de sûr. */
  function normaliserDate(texte) {
    var t = String(texte || ''), m = /(\d{4})-(\d{2})-(\d{2})/.exec(t), j, mo, a;
    if (m) { a = +m[1]; mo = +m[2]; j = +m[3]; }
    else if ((m = /(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})/.exec(t))) { j = +m[1]; mo = +m[2]; a = +m[3]; }
    else if ((m = new RegExp('(1er|\\d{1,2})\\s+(' + MOIS.join('|') + ')\\s+(\\d{4})').exec(plat(t)))) { j = m[1] === '1er' ? 1 : +m[1]; mo = MOIS.indexOf(m[2]) + 1; a = +m[3]; }
    else return '';
    var d = new Date(Date.UTC(a, mo - 1, j));
    if (d.getUTCFullYear() !== a || d.getUTCMonth() !== mo - 1 || d.getUTCDate() !== j) return '';
    return a + '-' + deuxChiffres(mo) + '-' + deuxChiffres(j);
  }
  var RETIENS = /^\s*(?:(?:alors\s+|bon\s+|ok\s+)?(?:retiens|retenez|retenir|mets|mettez|inscris|inscrivez|note|notez)\b)\s*(?:la\s+valeur\s+|comme\s+valeur\s+)?[:,]?\s*([\s\S]*?)\s*[.!]?\s*$/i;
  /* Demande « Retiens … » adressée à la carte affichée : {valeur, affichage} à PROPOSER, {erreur} si la valeur ne convient pas au type, ou null. */
  function analyserRetiens(texte, carte) {
    var m = RETIENS.exec(String(texte || ''));
    if (!m || !carte) return null;
    var reste = m[1].trim(), v = '';
    if (!reste) return { erreur: true };
    if (carte.type === 'montant') v = normaliserMontant(reste);
    else if (carte.type === 'date') v = normaliserDate(reste);
    else if (carte.type === 'booleen') { var o = plat(reste); v = /^(oui|vrai)\b/.test(o) ? true : (/^(non|faux)\b/.test(o) ? false : ''); }
    else if (carte.type === 'choix') {
      var cible = plat(reste);
      var trouve = (carte.options || []).filter(function (x) { return plat(x) === cible; })[0] ||
        (carte.options || []).filter(function (x) { return cible && (plat(x).indexOf(cible) >= 0 || cible.indexOf(plat(x)) >= 0); })[0];
      v = trouve || '';
    } else v = reste.slice(0, 2000);
    if (v === '' || v === null) return { erreur: true };
    return { valeur: v, affichage: affichage(carte, v) };
  }
  function estOui(texte) { return /^\s*(?:oui|ouais|d'accord|d’accord|je confirme|confirme|c'est bon|c’est bon|valide|retiens-la|retiens la)\s*(?:merci)?\s*[.!]?\s*$/i.test(String(texte || '')); }
  /* Contexte d'écran borné : document, étape, question affichée (libellé, aide, type, choix, propositions), réponses déjà données NON
     secrètes, dossier. Jamais une valeur d'un champ secret ni une valeur sensible (IBAN, numéro de carte). */
  function contexteEcran(etat) {
    if (!etat || !etat.cartes) return null;
    var total = etat.cartes.length, i = etat.index, c = etat.cartes[i];
    var ctx = { document: String(etat.document || '').slice(0, 200), dossier: { id: String((etat.dossier || {}).id || ''), libelle: String((etat.dossier || {}).libelle || '').slice(0, 200) } };
    if (c) {
      ctx.numero = i + 1; ctx.total = total; ctx.etape = 'question';
      if (!estSecret(c)) {
        ctx.question = { libelle: String(c.libelle || '').slice(0, 200), aide: String(c.aide || '').slice(0, 500), type: c.type, options: (c.options || []).slice(0, 30),
          propositions: (c.propositions || []).filter(function (p) { return !SENSIBLE.test(String(p.affichage || p.valeur)); }).slice(0, 5)
            .map(function (p) { return { valeur: String(p.affichage || p.valeur).slice(0, 300), source: String(p.titre || '').slice(0, 200) }; }) };
      }
    } else ctx.etape = 'récapitulatif';
    ctx.reponses = etat.cartes.filter(function (x, k) { return k !== i && !estSecret(x) && x.valeur !== null && x.valeur !== undefined && x.valeur !== '' && x.statut !== 'inconnu' && x.statut !== 'plus_tard'; })
      .map(function (x) { return { libelle: String(x.libelle).slice(0, 200), valeur: String(affichage(x, x.valeur)).slice(0, 300) }; })
      .filter(function (r) { return !SENSIBLE.test(r.valeur); }).slice(0, 30);
    return ctx;
  }
  function ligneJeVois(ctx) {
    if (!ctx) return '';
    var m = [ctx.document];
    if (ctx.numero && ctx.question) m.push('question ' + ctx.numero + ' sur ' + ctx.total + ' : ' + ctx.question.libelle.charAt(0).toLowerCase() + ctx.question.libelle.slice(1));
    else if (ctx.numero) m.push('question ' + ctx.numero + ' sur ' + ctx.total);
    else if (ctx.etape) m.push(ctx.etape);
    return 'Je vois : ' + m.filter(Boolean).join(' — ');
  }
  /* Condition d'affichage d'une question convertie (mêmes règles que questionnaires56108._evaluer_condition) : true, false ou null. */
  function evaluer(cond, valeurs, statuts) {
    if (!cond) return true;
    if (cond.tous) { var r = cond.tous.map(function (c) { return evaluer(c, valeurs, statuts); }); return r.indexOf(false) >= 0 ? false : (r.indexOf(null) >= 0 ? null : true); }
    if (!(cond.champ in valeurs)) return cond.present && statuts[cond.champ] === 'inconnu' ? false : null;
    if (cond.present) return true;
    if (cond.dans) return cond.dans.indexOf(valeurs[cond.champ]) >= 0;
    return valeurs[cond.champ] === cond.egal;
  }
  /* Demande transmise à la route existante des missions complexes, composée des réponses (rien d'inventé : une réponse absente est omise). */
  function composerMission(parcours, rep, codes) {
    function v(k) { var x = rep[k]; return x && x.statut === 'confirme' ? x.valeur : ''; }
    var verbe = { assignation: 'Prépare une assignation', conclusions: 'Rédige des conclusions en réponse', acte: 'Rédige un contrat' }[parcours] || 'Prépare';
    var t = verbe;
    if (parcours !== 'acte' && v('voie') && codes.voie[v('voie')]) t += ' (' + v('voie').toLowerCase() + ')';
    if (parcours !== 'acte' && v('juridiction') && codes.juridiction[v('juridiction')]) t += ' devant le ' + v('juridiction').charAt(0).toLowerCase() + v('juridiction').slice(1);
    if (v('demandeur')) t += ' pour ' + v('demandeur');
    if (v('adverse')) t += (parcours === 'acte' ? ' avec ' : ' contre ') + v('adverse');
    if (v('position')) t += ' (notre client est ' + v('position').toLowerCase() + ')';
    if (v('date_adverses')) t += ', en réponse aux conclusions adverses du ' + affichage({ type: 'date' }, v('date_adverses'));
    t += ' : ' + (v('objet') || 'objet à préciser');
    if (v('montant')) t += '. Montant : ' + affichage({ type: 'montant', devise: 'EUR' }, v('montant'));
    if (v('duree')) t += '. Durée : ' + v('duree');
    var corps = { parcours: parcours, instruction: t.slice(0, 12000) + '.', autonomy: 'prepare' };
    ['juridiction', 'voie', 'representation'].forEach(function (k) { if (codes[k] && codes[k][v(k)]) corps[k] = codes[k][v(k)]; });
    if (v('montant')) corps.montant_cents = Math.round(Number(v('montant')) * 100);
    return corps;
  }

  var exportes = { plat: plat, correspond: correspond, estSecret: estSecret, affichage: affichage, normaliserMontant: normaliserMontant, normaliserDate: normaliserDate,
    analyserRetiens: analyserRetiens, estOui: estOui, contexteEcran: contexteEcran, ligneJeVois: ligneJeVois, evaluer: evaluer, composerMission: composerMission };
  if (typeof module === 'object' && module && module.exports) { module.exports = exportes; }
  var doc = racine.document;
  if (!doc || !doc.querySelector) return;

  /* ------------------------------------------------------------------ outils */
  var cfg = {};
  try { cfg = JSON.parse((doc.querySelector('#ws-ai-config') || {}).textContent || '{}'); } catch (e) { cfg = {}; }
  function meta(n) { var x = doc.querySelector('meta[name="' + n + '"]'); return x ? x.content : ''; }
  var prefix = cfg.prefix || meta('axiorhub-prefix') || '', csrf = cfg.csrf || meta('axiorhub-csrf') || '';
  function el(nom, classe, texte) { var x = doc.createElement(nom); if (classe) x.className = classe; if (texte !== undefined) x.textContent = texte; return x; }
  function bouton(texte, classe) { var b = el('button', classe || 'ax-btn ghost', texte); b.type = 'button'; return b; }
  function cle() {
    var t = new Uint8Array(16); (racine.crypto || racine.msCrypto).getRandomValues(t);
    return 'p120-' + Array.prototype.map.call(t, function (o) { return ('0' + o.toString(16)).slice(-2); }).join('');
  }
  function appel(route, corps) {
    var options = { credentials: 'same-origin', headers: {} };
    if (corps !== undefined) { options.method = 'POST'; options.headers = { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }; options.body = JSON.stringify(corps); }
    return racine.fetch(prefix + '/api440/' + route, options).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (d) {
        if (!r.ok || (d && d.error)) { var e = new Error((d && d.message) || ('HTTP ' + r.status)); e.statut = r.status; e.code = d && d.error; throw e; }
        return d;
      });
    });
  }
  function lire(k) { try { return racine.localStorage.getItem(k); } catch (e) { return null; } }
  function ecrire(k, v) { try { if (v === null) racine.localStorage.removeItem(k); else racine.localStorage.setItem(k, v); } catch (e) { /* navigation privée */ } }

  /* ------------------------------------------------------------------ page des cartes */
  var page = doc.querySelector('[data-p120]');
  if (page) {
    var recherche = page.querySelector('#p120-recherche'), choixDossier = page.querySelector('#p120-dossier'), etatPage = page.querySelector('[data-p120-etat]');
    var vide = page.querySelector('[data-p120-vide]');
    var memo = lire('ax120:dossier');
    if (choixDossier && !choixDossier.value && memo && Array.prototype.some.call(choixDossier.options, function (o) { return o.value === memo; })) choixDossier.value = memo;
    else if (choixDossier && choixDossier.value) ecrire('ax120:dossier', choixDossier.value);   // 5.6.122 : dossier créé depuis « Nouveau dossier »
    /* 5.6.122 : « Rédiger sans dossier » : les cartes qui se rédigent dans un dossier le disent sur elles-mêmes ; les autres s'ouvrent sans dossier. */
    var sansDossier = page.querySelector('[data-p122-sans-dossier]');
    function notesRequis(montrer) {
      Array.prototype.forEach.call(page.querySelectorAll('[data-dossier-requis] [data-p120-requis]'), function (n) { n.hidden = !montrer; });
    }
    function modeSansDossier(actif) {
      if (!sansDossier) return;
      sansDossier.setAttribute('aria-pressed', actif ? 'true' : 'false');
      if (actif) { page.setAttribute('data-p122-sans-dossier', '1'); if (choixDossier) { choixDossier.value = ''; ecrire('ax120:dossier', null); } }
      else page.removeAttribute('data-p122-sans-dossier');
      notesRequis(actif);
      if (etatPage) {
        etatPage.removeAttribute('data-erreur');
        etatPage.textContent = actif ? 'Sans dossier : les cartes marquées se rédigent dans un dossier ; les autres s’ouvrent sans dossier.' : '';
      }
    }
    if (sansDossier) sansDossier.addEventListener('click', function () { modeSansDossier(sansDossier.getAttribute('aria-pressed') !== 'true'); if (typeof liens === 'function') liens(); });
    function dossierRequis(b) {   // carte qui exige un dossier, lancée sans dossier : le message est sur la carte, le choix du dossier reçoit le focus
      var carte = b.closest('.p120-carte'), note = carte && carte.querySelector('[data-p120-requis]');
      if (note) { note.hidden = false; } else if (etatPage) { etatPage.textContent = 'Choisissez d’abord le dossier en cours (en haut de la page).'; }
      if (choixDossier) choixDossier.focus();
    }
    page.axDossierRequis = dossierRequis;   // aussi pour « Commencer » des missions guidées (v56120-modeles-mission.js)
    /* 5.6.122 : « + Nouvelle carte » : modèle de mission du cabinet rangé dans sa catégorie (route m56120/methodes/carte), puis la page est relue. */
    page.addEventListener('submit', function (ev) {
      var f = ev.target.closest && ev.target.closest('[data-p122-nouvelle-carte]');
      if (!f) return;
      ev.preventDefault();
      var etatF = f.querySelector('[data-p122-etat]'), bouton = f.querySelector('button[type=submit]');
      var champ = function (n) { var x = f.querySelector('[name="' + n + '"]'); return x ? x.value : ''; };
      if (champ('titre').trim().length < 3) { etatF.textContent = 'Indiquez le titre de la carte (3 à 120 caractères).'; f.querySelector('[name="titre"]').focus(); return; }
      if (champ('instructions').trim().length < 10) { etatF.textContent = 'Indiquez les instructions de rédaction (10 à 4 000 caractères).'; f.querySelector('[name="instructions"]').focus(); return; }
      bouton.disabled = true; etatF.textContent = 'Création de la carte…';
      appel('m56120/methodes/carte', { titre: champ('titre'), description: champ('description'), instructions: champ('instructions'),
                                       questions: champ('questions'), categorie: champ('categorie') }).then(function (r) {
        etatF.textContent = r.message || 'Carte créée.';
        racine.setTimeout(function () { racine.location.reload(); }, 900);
      }).catch(function (e) { bouton.disabled = false; etatF.textContent = e.message; });
    });
    function filtrer() {
      var n = 0;
      Array.prototype.forEach.call(page.querySelectorAll('.p120-carte'), function (c) { var ok = correspond(c.getAttribute('data-mots'), recherche.value); c.hidden = !ok; if (ok) n++; });
      Array.prototype.forEach.call(page.querySelectorAll('.p120-famille'), function (f) { f.hidden = !f.querySelector('.p120-carte:not([hidden])'); });
      if (vide) vide.hidden = n > 0;
      if (etatPage) etatPage.textContent = recherche.value.trim() ? n + (n > 1 ? ' cartes' : ' carte') : '';
    }
    function liens() {
      var d = choixDossier ? choixDossier.value : '';
      Array.prototype.forEach.call(page.querySelectorAll('[data-p120-page]'), function (a) {
        if (!a.hasAttribute('data-p120-defaut')) a.setAttribute('data-p120-defaut', a.getAttribute('href'));   // lien sans dossier servi par le serveur
        a.href = d ? a.getAttribute('data-p120-page').replace('{dossier}', encodeURIComponent(d)) : a.getAttribute('data-p120-defaut');
      });
      Array.prototype.forEach.call(page.querySelectorAll('[data-p120-mission]'), function (a) {
        a.href = prefix + '/production?carte=' + encodeURIComponent(a.getAttribute('data-p120-mission')) + (d ? '&dossier=' + encodeURIComponent(d) : '');
      });
    }
    if (recherche) recherche.addEventListener('input', filtrer);
    if (choixDossier) choixDossier.addEventListener('change', function () {
      ecrire('ax120:dossier', choixDossier.value || null); liens(); if (etatPage) etatPage.textContent = '';
      if (choixDossier.value && sansDossier && sansDossier.getAttribute('aria-pressed') === 'true') modeSansDossier(false);   // 5.6.122
      if (choixDossier.value) notesRequis(false);
    });
    liens();
    page.addEventListener('click', function (ev) {
      var aller = ev.target.closest && ev.target.closest('[data-p120-aller]');
      if (aller) {
        var cible = doc.getElementById('p120-c-' + aller.getAttribute('data-p120-aller'));
        if (cible) { ev.preventDefault(); if (recherche) { recherche.value = ''; filtrer(); } cible.scrollIntoView({ block: 'center' }); var b = cible.parentNode.querySelector('.p120-commencer'); if (b) b.focus({ preventScroll: true }); }
        return;
      }
      var b = ev.target.closest && ev.target.closest('[data-p120-commencer]');
      if (!b) return;
      var d = choixDossier ? choixDossier.value : '';
      if (!d) { dossierRequis(b); return; }   // 5.6.122 : dit sur la carte (ce questionnaire se remplit dans un dossier), plus d'erreur en haut de page
      etatPage.removeAttribute('data-erreur');
      b.disabled = true; etatPage.textContent = 'Ouverture des questions…';
      appel('m56108/questionnaire/creer', { dossier: d, modele: b.getAttribute('data-modele'), reprendre: true, cle: cle().slice(0, 64) }).then(function (r) {
        racine.location.href = prefix + '/production?questionnaire=' + encodeURIComponent(r.id);
      }).catch(function (e) { b.disabled = false; etatPage.textContent = e.message; etatPage.setAttribute('data-erreur', '1'); });
    });
  }

  /* ------------------------------------------------------------------ questions en cartes */
  var zoneQ = doc.querySelector('[data-p120q]');
  var etat = null;   // { mode, id, revision, cartes, index, document, dossier, parties, proposes, brouillons, codes, parcours, stockage }
  function carteCourante() { return etat && etat.cartes[etat.index]; }
  function annoncer(texte, erreur) {
    var s = zoneQ && zoneQ.querySelector('[data-p120q-etat]');
    if (s) { s.textContent = texte || ''; if (erreur) s.setAttribute('data-erreur', '1'); else s.removeAttribute('data-erreur'); }
  }

  /* Cartes d'une mission : schéma converti, conditions évaluées ici, réponses gardées dans ce navigateur jusqu'au lancement. */
  function cartesLocales() {
    var rep = etat.local, valeurs = {}, statuts = {};
    Object.keys(rep).forEach(function (k) { statuts[k] = rep[k].statut; if (rep[k].statut === 'confirme') valeurs[k] = rep[k].valeur; });
    return etat.schema.champs.filter(function (c) { return evaluer(c.actif_si, valeurs, statuts) === true; }).map(function (c) {
      var r = rep[c.id] || {};
      return { id: c.id, libelle: c.libelle, aide: c.aide || '', type: c.type, options: c.options || [], devise: c.devise || '', multiligne: Boolean(c.multiligne),
        groupe: '', etat: '', statut: r.statut || '', valeur: r.statut === 'confirme' ? r.valeur : null, affichage: r.statut === 'confirme' ? affichage(c, r.valeur) : '',
        motif: '', propositions: [], bloquant: false, secret: estSecret(c) };
    });
  }
  function charger(garderChamp) {
    if (etat.mode === 'mission') {
      etat.cartes = cartesLocales();
      positionner(garderChamp);
      dessiner();
      return Promise.resolve();
    }
    return appel('m56120/produire/cartes?id=' + encodeURIComponent(etat.id)).then(function (v) {
      etat.revision = v.revision; etat.cartes = v.cartes; etat.parties = v.parties || []; etat.mission = v.mission;
      if (garderChamp === undefined) etat.index = v.premiere;
      else positionner(garderChamp);
      dessiner();
    }).catch(function (e) { annoncerZone(e.message); });
  }
  function positionner(champ) {
    if (champ === null || champ === undefined) return;
    if (champ === '#fin') { etat.index = etat.cartes.length; return; }
    var i = etat.cartes.map(function (c) { return c.id; }).indexOf(champ);
    etat.index = i >= 0 ? i : Math.min(etat.index, etat.cartes.length);
  }
  function annoncerZone(texte) {
    var z = zoneQ.querySelector('[data-p120q-zone]');
    z.textContent = '';
    var p = el('p', 'p120-alerte', texte); p.setAttribute('role', 'alert'); z.appendChild(p);
  }
  function garderLocal() { if (etat.mode === 'mission') ecrire(etat.stockage, JSON.stringify(etat.local)); }

  /* Enregistre une réponse (statut, valeur, source) ; puis relit les cartes (une condition peut ouvrir ou fermer une question). */
  function enregistrer(champ, reponse, suite) {
    if (etat.mode === 'mission') {
      etat.local[champ] = reponse; garderLocal(); delete etat.proposes[champ];
      etat.cartes = cartesLocales();
      positionner(champ);
      if (suite) etat.index += 1;
      dessiner(); return Promise.resolve(true);
    }
    var corps = { id: etat.id, revision: etat.revision, reponses: {}, cle: cle().slice(0, 64) };
    corps.reponses[champ] = reponse;
    verrouiller(true); annoncer('Enregistrement…');
    return appel('m56108/questionnaire/repondre', corps).then(function (r) {
      etat.revision = r.revision; delete etat.proposes[champ]; delete etat.brouillons[champ];
      return charger(champ).then(function () { if (suite) { etat.index = Math.min(etat.index + 1, etat.cartes.length); dessiner(); } else annoncer('Réponse enregistrée.'); return true; });
    }).catch(function (e) {
      verrouiller(false);
      annoncer(e.statut === 409 ? 'Le questionnaire a changé ailleurs : la carte est rechargée, votre saisie est gardée.' : e.message, true);
      if (e.statut === 409) charger(champ);
      return false;
    });
  }
  function verrouiller(oui) { Array.prototype.forEach.call(zoneQ.querySelectorAll('[data-p120q-zone] button'), function (b) { b.disabled = oui; }); }

  function valeurSaisie(c, carteEl) {
    if (Object.prototype.hasOwnProperty.call(etat.brouillons, c.id)) return etat.brouillons[c.id];
    var champ = carteEl.querySelector('[data-p120-saisie]');
    return champ ? champ.value : '';
  }
  function memeValeur(c, a, b) { return a === b || (c.type === 'montant' && Number(a) === Number(b)); }
  function suivant(c, carteEl) {
    var v = valeurSaisie(c, carteEl);
    if (v === '' || v === null || v === undefined || (typeof v === 'string' && !v.trim())) { etat.index += 1; dessiner(); return; }
    if (c.type === 'montant') { var n = normaliserMontant(v); if (!n) { annoncer('Montant illisible : chiffres seulement, par exemple 120 000 ou 120000,50.', true); return; } v = n; }
    if (c.statut === 'confirme' && memeValeur(c, v, c.valeur)) { etat.index += 1; dessiner(); return; }
    enregistrer(c.id, { statut: 'confirme', valeur: v }, true);
  }

  function saisieHtml(c, carteEl) {
    var bloc = el('div', 'p120-saisie'), courant = Object.prototype.hasOwnProperty.call(etat.brouillons, c.id) ? etat.brouillons[c.id] : c.valeur;
    var lid = 'p120q-libelle';
    function choix(valeur, texte, sous) {
      var b = bouton('', 'p120-choix'); b.setAttribute('aria-pressed', courant === valeur ? 'true' : 'false');
      b.appendChild(el('span', 'p120-choix-nom', texte)); if (sous) b.appendChild(el('span', 'p120-choix-role', sous));
      b.addEventListener('click', function () {
        etat.brouillons[c.id] = valeur;
        Array.prototype.forEach.call(bloc.querySelectorAll('.p120-choix'), function (x) { x.setAttribute('aria-pressed', x === b ? 'true' : 'false'); });
        var autre = bloc.querySelector('[data-p120-saisie]'); if (autre) autre.value = '';
        annoncer('« ' + texte + ' » choisi : Suivant pour l’enregistrer.');
      });
      return b;
    }
    if (c.type === 'choix' || c.type === 'booleen') {
      var g = el('div', 'p120-choix-liste'); g.setAttribute('role', 'group'); g.setAttribute('aria-labelledby', lid);
      (c.type === 'booleen' ? [[true, 'Oui'], [false, 'Non']] : c.options.map(function (o) { return [o, o]; })).forEach(function (x) { g.appendChild(choix(x[0], x[1])); });
      bloc.appendChild(g);
    } else if (c.type === 'partie') {
      var parties = etat.parties || [];
      if (parties.length) {
        var gp = el('div', 'p120-choix-liste p120-parties'); gp.setAttribute('role', 'group'); gp.setAttribute('aria-label', 'Parties du dossier');
        parties.forEach(function (p) { gp.appendChild(choix(p.nom, p.nom, p.role)); });
        bloc.appendChild(gp);
      }
      var lab = el('label', 'p120-autre'); lab.appendChild(el('span', '', parties.length ? 'Ou une autre partie' : 'Nom de la partie'));
      var inp = el('input'); inp.setAttribute('data-p120-saisie', ''); inp.maxLength = 4000; inp.autocomplete = 'off';
      if (courant && !parties.some(function (p) { return p.nom === courant; })) inp.value = courant;
      inp.addEventListener('input', function () { delete etat.brouillons[c.id]; Array.prototype.forEach.call(bloc.querySelectorAll('.p120-choix'), function (x) { x.setAttribute('aria-pressed', 'false'); }); });
      lab.appendChild(inp); bloc.appendChild(lab);
    } else {
      var l = el('label', 'p120-simple'), x;
      l.appendChild(el('span', 'sr-only', c.libelle));
      if (c.type === 'date') { x = el('input'); x.type = 'date'; }
      else if (c.type === 'montant') { x = el('input'); x.inputMode = 'decimal'; x.placeholder = '120 000'; }
      else if (c.multiligne) { x = el('textarea'); x.rows = 4; x.maxLength = 4000; }
      else { x = el('input'); x.maxLength = 4000; }
      x.setAttribute('data-p120-saisie', ''); x.autocomplete = 'off';
      if (c.aide) x.setAttribute('aria-describedby', 'p120q-aide');
      if (courant !== null && courant !== undefined) x.value = c.type === 'montant' ? String(courant).replace('.', ',') : courant;
      x.addEventListener('input', function () { delete etat.brouillons[c.id]; });
      l.appendChild(x);
      if (c.type === 'montant') l.appendChild(el('span', 'p120-devise', c.devise || 'EUR'));
      bloc.appendChild(l);
    }
    return bloc;
  }

  function propositionsHtml(c) {
    var liste = [];
    (c.propositions || []).forEach(function (p) { liste.push({ valeur: p.valeur, affichage: p.affichage, source: p.source, titre: p.titre, emplacement: p.emplacement, lien: p.lien, extrait: p.extrait, origine: p.origine }); });
    var att = etat.proposes[c.id];
    if (!liste.length && !att) return null;
    var bloc = el('div', 'p120-props'); bloc.setAttribute('aria-label', 'Propositions');
    if (att) {
      var a = el('div', 'p120-prop p120-prop-attente');
      a.appendChild(el('p', 'p120-prop-titre', (att.origine === 'voix' ? 'Proposé à la voix' : 'Proposé par l’assistant') + ' : '));
      a.appendChild(el('strong', 'p120-prop-valeur', att.affichage));
      a.appendChild(el('p', 'p120-meta', 'Rien n’est retenu sans vous : cliquez sur Retenir ou dites « oui ».'));
      var ok = bouton('Retenir', 'ax-btn'); ok.setAttribute('data-p120-retenir-attente', '');
      ok.addEventListener('click', function () { retenirAttente(); });
      var non = bouton('Écarter'); non.addEventListener('click', function () { delete etat.proposes[c.id]; dessiner(); });
      var ligne = el('p', 'p120-prop-actions'); ligne.appendChild(ok); ligne.appendChild(doc.createTextNode(' ')); ligne.appendChild(non); a.appendChild(ligne);
      bloc.appendChild(a);
    }
    if (liste.length) {
      bloc.appendChild(el('p', 'p120-prop-titre', liste.length > 1 ? 'Trouvé dans le dossier (plusieurs valeurs : laquelle retenir ?)' : 'Trouvé dans le dossier'));
      var ul = el('ul', 'p120-prop-liste');
      liste.forEach(function (p) {
        var li = el('li', 'p120-prop');
        li.appendChild(el('strong', 'p120-prop-valeur', p.affichage));
        var src = el('p', 'p120-meta', 'Trouvé dans : ' + (p.titre || 'source du dossier') + (p.emplacement ? ' (' + p.emplacement + ')' : ''));
        if (p.lien) { var lien = el('a', '', 'Ouvrir la source'); lien.href = p.lien; lien.target = '_blank'; lien.rel = 'noopener'; src.appendChild(doc.createTextNode(' · ')); src.appendChild(lien); }
        li.appendChild(src);
        if (p.extrait) li.appendChild(el('q', 'p120-extrait', p.extrait));
        var b = bouton('Retenir cette valeur', 'ax-btn ghost');
        b.addEventListener('click', function () { enregistrer(c.id, { statut: 'confirme', valeur: p.valeur, source: p.source }, false); });
        li.appendChild(b); ul.appendChild(li);
      });
      bloc.appendChild(ul);
    }
    return bloc;
  }
  function retenirAttente() {
    var c = carteCourante(), att = c && etat.proposes[c.id];
    if (!att) return false;
    enregistrer(c.id, { statut: 'confirme', valeur: att.valeur }, false);
    return true;
  }

  var ETATS = { trouve: 'Trouvé dans une source', a_confirmer: 'À confirmer', confirme: 'Confirmé', contradictoire: 'Contradictoire', inconnu: 'Inconnu', option: 'Option du modèle' };
  function dessiner() {
    var z = zoneQ.querySelector('[data-p120q-zone]');
    z.textContent = '';
    var total = etat.cartes.length;
    if (etat.index >= total) { dessinerRecap(z); signalerEcran(); return; }
    if (etat.index < 0) etat.index = 0;
    var c = etat.cartes[etat.index];
    var art = el('article', 'p120-q'); art.id = 'p120q-carte'; art.tabIndex = -1; art.setAttribute('aria-labelledby', 'p120q-libelle'); art.setAttribute('data-champ', c.id);
    var prog = el('div', 'p120-progres');
    var pos = el('p', 'p120-position', 'Question ' + (etat.index + 1) + ' sur ' + total); pos.id = 'p120q-pos';
    var barre = el('progress', 'p120-barre'); barre.max = total; barre.value = etat.index + 1; barre.setAttribute('aria-labelledby', 'p120q-pos');
    prog.appendChild(pos); prog.appendChild(barre); art.appendChild(prog);
    if (c.groupe) art.appendChild(el('p', 'p120-groupe', c.groupe));
    var h = el('h3', 'p120-libelle', c.libelle); h.id = 'p120q-libelle'; art.appendChild(h);
    if (c.aide) { var a = el('p', 'p120-aide', c.aide); a.id = 'p120q-aide'; art.appendChild(a); }
    var marques = [];
    if (c.statut === 'confirme' && c.affichage) marques.push(['p120-marque-ok', 'Réponse : ' + c.affichage]);
    else if (c.statut === 'inconnu') marques.push(['', 'Je ne sais pas']);
    else if (c.statut === 'plus_tard') marques.push(['', 'Plus tard']);
    if (c.etat && ETATS[c.etat] && c.etat !== 'confirme') marques.push(['', ETATS[c.etat]]);
    if (c.motif) marques.push(['', c.motif]);
    if (c.bloquant) marques.push(['p120-marque-bloquant', 'Bloquant pour la signature']);
    if (marques.length) { var m = el('p', 'p120-marques'); marques.forEach(function (x) { m.appendChild(el('span', 'p120-marque ' + x[0], x[1])); }); art.appendChild(m); }
    art.appendChild(saisieHtml(c, art));
    var props = propositionsHtml(c); if (props) art.appendChild(props);
    var statuts = el('p', 'p120-statuts');
    [['inconnu', 'Je ne sais pas'], ['plus_tard', 'Plus tard']].forEach(function (s) {
      var b = bouton(s[1]); b.setAttribute('aria-pressed', c.statut === s[0] ? 'true' : 'false'); b.setAttribute('data-p120-statut', s[0]);
      b.addEventListener('click', function () { enregistrer(c.id, { statut: s[0] }, true); });
      statuts.appendChild(b); statuts.appendChild(doc.createTextNode(' '));
    });
    art.appendChild(statuts);
    var nav = el('div', 'p120-nav');
    var prec = bouton('Précédent'); prec.disabled = etat.index === 0; prec.setAttribute('data-p120-precedent', '');
    prec.addEventListener('click', function () { etat.index -= 1; dessiner(); });
    var suiv = bouton(etat.index + 1 === total ? 'Voir le récapitulatif' : 'Suivant', 'ax-btn'); suiv.setAttribute('data-p120-suivant', '');
    suiv.addEventListener('click', function () { suivant(c, art); });
    nav.appendChild(prec); nav.appendChild(suiv); art.appendChild(nav);
    var st = el('p', 'p120-etat'); st.setAttribute('role', 'status'); st.setAttribute('aria-live', 'polite'); st.setAttribute('data-p120q-etat', ''); art.appendChild(st);
    art.addEventListener('keydown', function (ev) {
      if (ev.key === 'Enter' && ev.target.tagName === 'INPUT') { ev.preventDefault(); suivant(c, art); }
    });
    z.appendChild(art);
    // focus : le choix déjà fait, sinon le champ de saisie d'une question à écrire, sinon la carte elle-même (aucun choix n'a l'air retenu)
    var focus = art.querySelector('.p120-choix[aria-pressed="true"]') || (c.type === 'choix' || c.type === 'booleen' || c.type === 'partie' ? null : art.querySelector('[data-p120-saisie]'));
    (focus || art).focus({ preventScroll: true });
    signalerEcran();
  }

  function dessinerRecap(z) {
    var sec = el('section', 'p120-recap'); sec.setAttribute('aria-labelledby', 'p120q-recap');
    var h = el('h3', '', 'Récapitulatif'); h.id = 'p120q-recap'; sec.appendChild(h);
    sec.appendChild(el('p', 'p120-meta', 'Cliquez sur une carte pour la modifier. « Rédiger » lance la rédaction en arrière-plan : le résultat sera à valider.'));
    var ul = el('ul', 'p120-recap-liste');
    etat.cartes.forEach(function (c, i) {
      var li = el('li'), b = bouton('', 'p120-recap-carte');
      b.appendChild(el('span', 'p120-recap-libelle', c.libelle));
      var v = c.statut === 'inconnu' ? 'Je ne sais pas' : c.statut === 'plus_tard' ? 'Plus tard' : (c.affichage || (c.valeur !== null && c.valeur !== undefined ? String(c.valeur) : ''));
      b.appendChild(el('strong', v ? 'p120-recap-valeur' : 'p120-recap-valeur p120-recap-vide', estSecret(c) && v ? '••••' : (v || 'À compléter')));
      b.setAttribute('aria-label', c.libelle + ' : ' + (v || 'à compléter') + ' — modifier');
      b.addEventListener('click', function () { etat.index = i; dessiner(); });
      li.appendChild(b); ul.appendChild(li);
    });
    sec.appendChild(ul);
    var nav = el('div', 'p120-nav');
    var prec = bouton('Précédent'); prec.disabled = !etat.cartes.length; prec.addEventListener('click', function () { etat.index = etat.cartes.length - 1; dessiner(); });
    var red = bouton('Rédiger', 'ax-btn'); red.setAttribute('data-p120-rediger', '');
    red.addEventListener('click', function () { rediger(red); });
    nav.appendChild(prec); nav.appendChild(red); sec.appendChild(nav);
    var st = el('p', 'p120-etat'); st.setAttribute('role', 'status'); st.setAttribute('aria-live', 'polite'); st.setAttribute('data-p120q-etat', ''); sec.appendChild(st);
    z.appendChild(sec);
    sec.tabIndex = -1; sec.focus({ preventScroll: true });
  }

  function montrerMission(id) {
    if (!id) return;
    appel('m567/mission?id=' + encodeURIComponent(id)).then(function (m) {
      var launcher = doc.querySelector('#ws-ai-launcher'), dock = doc.querySelector('#ws-ai-dock');
      if (dock && dock.hidden && launcher) launcher.click();
      if (racine.axiorhubPilot) racine.axiorhubPilot.show(m);
    }).catch(function () { /* la mission reste visible dans Missions */ });
  }
  function rediger(b) {
    b.disabled = true; annoncer('Demande de rédaction…');
    if (etat.mode === 'mission') {
      var corps = composerMission(etat.parcours, etat.local, etat.codes);
      corps.matter = etat.dossier.id; corps.request_key = cle().slice(5, 37);
      return appel('m568/mission5614/create', corps).then(function (m) {
        ecrire(etat.stockage, null);
        annoncer('Mission créée : la rédaction avance en arrière-plan, le résultat sera à valider.');
        var a = el('a', 'ax-btn ghost', 'Suivre la mission'); a.href = prefix + '/missions-complexes?id=' + encodeURIComponent(m.id);
        var s = zoneQ.querySelector('[data-p120q-etat]'); s.appendChild(doc.createTextNode(' ')); s.appendChild(a);
      }).catch(function (e) { b.disabled = false; annoncer(e.message, true); });
    }
    return appel('m56108/questionnaire/rediger', { id: etat.id, revision: etat.revision, cle: cle().slice(0, 64) }).then(function (r) {
      annoncer(r.message || 'Rédaction demandée : suivez-la dans le volet de l’assistant.');
      var a = el('a', 'ax-btn ghost', 'Formulaire complet et aperçu'); a.href = prefix + '/corporate?vue=bibliotheque&questionnaire=' + encodeURIComponent(etat.id);
      var s = zoneQ.querySelector('[data-p120q-etat]'); s.appendChild(doc.createTextNode(' ')); s.appendChild(a);
      montrerMission(r.mission);
    }).catch(function (e) { b.disabled = false; annoncer(e.statut === 409 ? 'Le questionnaire a changé ailleurs : rechargez la page.' : e.message, true); });
  }

  /* ------------------------------------------------------------------ contexte d'écran → volet et voix (aucune requête) */
  var ecranCourant = null;
  function signalerEcran() {
    ecranCourant = contexteEcran(etat);
    try { doc.dispatchEvent(new CustomEvent('axiorhub:ecran', { detail: { ligne: ligneJeVois(ecranCourant), contexte: ecranCourant } })); } catch (e) { /* navigateur ancien */ }
    voletLigne();
  }
  function voletLigne() {
    var dock = doc.querySelector('#ws-ai-dock'), label = dock && dock.querySelector('label[for="ws-ai-question"]');
    if (!dock || !label) return;
    var bloc = dock.querySelector('#p120-vu');
    if (!bloc) {
      bloc = el('div', 'p120-vu'); bloc.id = 'p120-vu';
      var p = el('p', 'p120-vu-ligne'); p.setAttribute('role', 'status'); p.setAttribute('data-p120-vu', ''); bloc.appendChild(p);
      var g = el('div', 'p120-rapides'); g.setAttribute('role', 'group'); g.setAttribute('aria-label', 'Aide sur la carte affichée');
      [['remplir', 'Que dois-je mettre ici ?'], ['chercher', 'Cherche dans le dossier'], ['expliquer', 'Explique cette clause']].forEach(function (x) {
        var b = bouton(x[1], 'p120-rapide'); b.setAttribute('data-p120-rapide', x[0]); g.appendChild(b);
      });
      bloc.appendChild(g);
      label.parentNode.insertBefore(bloc, label);
      g.addEventListener('click', function (ev) { var b = ev.target.closest('[data-p120-rapide]'); if (b) rapide(b.getAttribute('data-p120-rapide')); });
    }
    bloc.querySelector('[data-p120-vu]').textContent = ligneJeVois(ecranCourant);
    var c = carteCourante();
    Array.prototype.forEach.call(bloc.querySelectorAll('[data-p120-rapide]'), function (b) { b.disabled = !c; });
  }
  function demanderAuVolet(texte) {
    var dock = doc.querySelector('#ws-ai-dock'), launcher = doc.querySelector('#ws-ai-launcher');
    if (!dock) return;
    if (dock.hidden && launcher) launcher.click();
    var matter = dock.querySelector('#ws-ai-matter'), q = dock.querySelector('#ws-ai-question'), envoi = dock.querySelector('#ws-ai-send');
    if (matter && etat.dossier.id && matter.value !== etat.dossier.id) {
      if (!Array.prototype.some.call(matter.options, function (o) { return o.value === etat.dossier.id; })) matter.appendChild(new Option(etat.dossier.libelle || etat.dossier.id, etat.dossier.id));
      matter.value = etat.dossier.id; matter.dispatchEvent(new Event('change'));
    }
    q.value = texte; q.dispatchEvent(new Event('input'));
    if (envoi) envoi.click();
  }
  function noteVolet(texte) { if (racine.axiorhubPilot && racine.axiorhubPilot.note) racine.axiorhubPilot.note(texte); }
  function rapide(nom) {
    var c = carteCourante();
    if (!c) return;
    var titre = '« ' + c.libelle + ' »' + (etat.document ? ' (' + etat.document + ', question ' + (etat.index + 1) + ' sur ' + etat.cartes.length + ')' : '');
    if (nom === 'remplir') return demanderAuVolet('Que dois-je mettre ici ? ' + titre);
    if (nom === 'expliquer') return demanderAuVolet('Explique cette clause : ' + titre + (c.aide ? ' — ' + c.aide : ''));
    if (etat.mode !== 'questionnaire') return demanderAuVolet('Cherche dans le dossier la valeur à mettre pour ' + titre + ', avec sa source.');
    noteVolet('Recherche dans les documents du dossier, sans modèle…');
    appel('m56120/produire/chercher', { id: etat.id, champ: c.id, cle: cle().slice(0, 64) }).then(function (r) {
      noteVolet(r.message);
      annoncer(r.message);
      return charger(c.id).then(function () {
        if (r.passages && r.passages.length) {
          var s = zoneQ.querySelector('[data-p120q-etat]'), ul = el('ul', 'p120-passages');
          r.passages.forEach(function (x) { var li = el('li'); li.appendChild(el('strong', '', x.titre + ' : ')); li.appendChild(el('q', '', x.extrait)); ul.appendChild(li); });
          s.appendChild(ul);
        }
        annoncer(r.message);
      });
    }).catch(function (e) { noteVolet(e.message); annoncer(e.message, true); });
  }

  /* Demande adressée à la carte (texte du volet ou voix) : « Retiens … » propose la valeur sur la carte ; « oui » retient la valeur proposée.
     Rend le message à dire, ou '' si la demande ne concerne pas la carte (elle part alors à l'assistant comme d'habitude). */
  function intercepter(texte) {
    var c = carteCourante();
    if (!c) return '';
    if (estOui(texte) && etat.proposes[c.id]) {
      var v = etat.proposes[c.id].affichage;
      retenirAttente();
      return 'C’est retenu : ' + v + ' pour « ' + c.libelle + ' ». Passez à la suite quand vous voulez.';
    }
    var r = analyserRetiens(texte, c);
    if (!r) return '';
    if (r.erreur) return 'Je n’ai pas compris la valeur pour « ' + c.libelle + ' » : rien n’est retenu.';
    etat.proposes[c.id] = { valeur: r.valeur, affichage: r.affichage, origine: arguments[1] === 'texte' ? 'assistant' : 'voix' };
    dessiner();
    return 'Je propose ' + r.affichage + ' pour « ' + c.libelle + ' » : dites « oui » ou cliquez sur Retenir.';
  }
  function proposer(champ, valeur, origine) {
    var c = etat && etat.cartes.filter(function (x) { return x.id === champ; })[0];
    if (!c || valeur === null || valeur === undefined || valeur === '') return false;
    etat.proposes[champ] = { valeur: valeur, affichage: affichage(c, valeur), origine: origine === 'voix' ? 'voix' : 'assistant' };
    if (carteCourante() === c) dessiner();
    return true;
  }
  /* Forme envoyée au serveur avec une demande (revalidée par produire56120.valider_ecran) ; jamais sans demande. */
  function pourEnvoi() {
    if (!ecranCourant) return undefined;
    var c = ecranCourant;
    return { document: c.document, etape: c.etape, numero: c.numero, total: c.total, question: c.question, reponses: c.reponses, dossier: c.dossier };
  }

  if (zoneQ) {
    var donnees = null, d = zoneQ.querySelector('[data-p120q-donnees]');
    if (d) { try { donnees = JSON.parse(d.textContent); } catch (e) { donnees = null; } }
    etat = { mode: zoneQ.getAttribute('data-mode'), id: zoneQ.getAttribute('data-id') || '', revision: 0, cartes: [], index: 0, document: zoneQ.getAttribute('data-document') || '',
      dossier: { id: zoneQ.getAttribute('data-dossier') || '', libelle: zoneQ.getAttribute('data-dossier-libelle') || '' }, parties: [], proposes: {}, brouillons: {} };
    if (etat.mode === 'mission' && donnees) {
      etat.schema = donnees.schema; etat.parcours = donnees.parcours; etat.parties = donnees.parties || []; etat.codes = donnees.codes || {};
      etat.stockage = 'ax120:mission:' + zoneQ.getAttribute('data-carte') + ':' + etat.dossier.id;
      try { etat.local = JSON.parse(lire(etat.stockage) || '{}') || {}; } catch (e) { etat.local = {}; }
      etat.cartes = cartesLocales();
      var premiere = etat.cartes.map(function (c) { return !c.statut; }).indexOf(true);
      etat.index = premiere >= 0 ? premiere : etat.cartes.length;
      dessiner();
    } else if (etat.id) {
      charger();
    }
    // l'assistant monté à côté de la carte travaille sur le dossier du questionnaire (même choix qu'à la main ; la liste se charge après coup)
    var poserDossier = function () {
      var m = doc.querySelector('#ws-ai-matter');
      if (!m || !etat.dossier.id || m.value === etat.dossier.id) return;
      if (!Array.prototype.some.call(m.options, function (o) { return o.value === etat.dossier.id; })) m.appendChild(new Option(etat.dossier.libelle || etat.dossier.id, etat.dossier.id));
      m.value = etat.dossier.id; m.dispatchEvent(new Event('change'));
    };
    poserDossier(); racine.setTimeout(poserDossier, 1500);
    racine.axiorhubEcran56120 = { contexte: function () { return ecranCourant; }, pourEnvoi: pourEnvoi, intercepter: intercepter, proposer: proposer,
      ligne: function () { return ligneJeVois(ecranCourant); } };
    doc.addEventListener('click', function (ev) {   // le volet se monte après ce script : la ligne « Je vois » est posée à son ouverture
      if (ev.target.closest && ev.target.closest('#ws-ai-launcher, #ws-ai-talk, #ws-ai-live')) racine.setTimeout(voletLigne, 0);
    });
  }
})(typeof window !== 'undefined' ? window : globalThis);
