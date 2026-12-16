/* AxiorHub 5.6.121 (lot PL) — premier écran : « Confiez un travail », trois cartes, dossier fictif « en vrai », préparer ce poste.
   L'avocat confie un travail (la réponse au courriel fictif de M. DURAND) ; les étapes s'affichent au fur et à mesure, puis le brouillon
   à relire, corriger ou valider (Word ouvert sur le poste ou téléchargé), puis « Et pour votre cabinet ? ». Le texte du serveur est inséré
   par textContent ou value : aucun HTML venant du serveur n'est injecté. */
(function () {
  'use strict';
  var racine = document.querySelector('[data-pl121]');
  if (!racine || racine.getAttribute('data-pl121-pret')) return;
  racine.setAttribute('data-pl121-pret', '1');
  var meta = function (n) { return (document.querySelector('meta[name="' + n + '"]') || {}).content || ''; };
  var prefix = meta('axiorhub-prefix'), csrf = meta('axiorhub-csrf');
  var R = 'm56121/premier/';
  var admin = racine.getAttribute('data-admin') === '1';
  var statut = racine.querySelector('[data-pl121-statut]');
  var courant = null, minuteur = null, suiviInstallation = null;

  function $(sel) { return racine.querySelector(sel); }
  function el(tag, attrs, enfants) {
    var n = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      if (k === 'text') n.textContent = attrs[k];
      else if (k === 'class') n.className = attrs[k];
      else if (attrs[k] !== null && attrs[k] !== undefined) n.setAttribute(k, attrs[k]);
    });
    (enfants || []).forEach(function (c) { if (c) n.appendChild(typeof c === 'string' ? document.createTextNode(c) : c); });
    return n;
  }
  function api(nom, corps, keepalive) {
    var opts = corps === undefined ? { credentials: 'same-origin', cache: 'no-store' } : {
      method: 'POST', credentials: 'same-origin', keepalive: !!keepalive,
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }, body: JSON.stringify(corps)
    };
    return fetch(prefix + '/api440/' + R + nom, opts).then(function (r) {
      return r.json().catch(function () { return { error: 'reponse_invalide', message: 'Réponse inattendue du serveur.' }; }).then(function (d) {
        if (d && d.error) { var x = new Error(d.message || 'Une erreur est survenue.'); x.code = d.error; throw x; }
        return d;
      });
    });
  }
  function dire(texte, erreur) {
    statut.textContent = texte || '';
    statut.classList.toggle('pl121-erreur', !!erreur);
  }
  function cle() { return 'pl121-' + Math.random().toString(36).slice(2, 12) + Date.now().toString(36); }

  /* ------------------------------------------------------------------ préparer ce poste (PL1, PL4) */
  function rendrePoste(d) {
    var zone = $('[data-pl121-poste]');
    zone.textContent = '';
    if (d.ia && d.ia.prete) {
      zone.appendChild(el('p', { class: 'pl121-pret', text: d.ia.phrase || d.ia.libelle }));
      zone.hidden = false;
      return;
    }
    if (!admin) {
      zone.appendChild(el('p', { class: 'pl121-muet', text: 'L’IA de ce poste n’est pas encore prête : le dossier fictif montrera un exemple préparé à l’avance. Votre administrateur peut la préparer.' }));
      zone.hidden = false;
      return;
    }
    var m = d.machine || {};
    var suivi = d.installation_suivi;
    zone.appendChild(el('h2', { text: 'Préparer ce poste' }));
    if (suivi && (suivi.etat === 'en_file' || suivi.etat === 'en_cours' || suivi.etat === 'annulation')) {
      zone.appendChild(el('p', { text: 'Installation de l’IA en cours : ' + (suivi.message || suivi.pourcent + ' %') }));
      zone.appendChild(el('progress', { max: '100', value: String(suivi.pourcent || 0), 'aria-label': 'Progression de l’installation' }));
      zone.appendChild(el('p', { class: 'pl121-muet', text: 'Vous pouvez essayer le dossier fictif pendant ce temps : il utilisera l’exemple préparé à l’avance.' }));
      if (!suiviInstallation) suiviInstallation = setTimeout(function () { suiviInstallation = null; charger(); }, 2000);
    } else if (suivi && suivi.etat === 'termine') {
      zone.appendChild(el('p', { class: 'pl121-pret', text: suivi.essai || 'Installation terminée.' }));
    } else if (m.trop_faible) {
      rendreTropFaible(zone, d);
    } else if (m.installation && !m.installation.deja) {
      var inst = m.installation;
      zone.appendChild(el('p', { text: 'AxiorHub peut installer son IA sur ce poste. Mode recommandé : ' + m.mode_libelle + '.' }));
      var recap = el('ul', { class: 'pl121-recap', 'data-pl121-recap': '' }, [
        el('li', { text: 'À télécharger : ' + inst.taille + ' (' + (inst.durees || []).join(', ') + ')' }),
        el('li', { text: 'Place libre sur le disque : ' + inst.libre }),
        el('li', { text: 'Ensuite, un essai court est fait tout seul et le résultat vous est dit ici.' })]);
      zone.appendChild(recap);
      if (inst.peut) {
        var b = el('button', { type: 'button', class: 'ax-btn', 'data-pl121-installer': '', text: 'Installer' });
        b.addEventListener('click', function () {
          b.disabled = true;
          api('installer', {}).then(function (r) { dire(r.message || 'Installation demandée.'); charger(); })
            .catch(function (x) { b.disabled = false; dire(x.message, true); });
        });
        zone.appendChild(b);
      } else {
        (inst.motifs || []).forEach(function (t) { zone.appendChild(el('p', { class: 'pl121-alerte', text: t })); });
      }
    } else {
      zone.appendChild(el('p', { text: 'L’IA n’est pas encore réglée sur ce poste : « Configurer » vous guide. En attendant, le dossier fictif montre un exemple préparé à l’avance.' }));
    }
    if (m.conseil) zone.appendChild(el('p', { class: 'pl121-conseil', 'data-pl122-conseil': '', text: m.conseil }));   /* 5.6.122 (AD15) */
    if (m.classe) {
      var det = el('details', { class: 'pl121-technique' }, [el('summary', { text: 'Détails techniques' })]);
      var lignes = [];
      if (m.ram) lignes.push('Mémoire vive : ' + m.ram);
      if (m.vram) lignes.push('Mémoire de la carte graphique : ' + m.vram);
      if (m.cartes && m.cartes.length) lignes.push('Carte graphique : ' + m.cartes.join(', '));
      if (m.disque) lignes.push('Place libre : ' + m.disque);
      if (m.installation) lignes.push('Modèle proposé : ' + m.installation.nom);
      if (m.explication) lignes.push(m.explication);
      det.appendChild(el('ul', {}, lignes.map(function (t) { return el('li', { text: t }); })));
      zone.appendChild(det);
    }
    zone.hidden = false;
  }

  function rendreTropFaible(zone, d) {
    zone.appendChild(el('p', { class: 'pl121-alerte', 'data-pl121-faible': '', text: 'Cette machine ne peut pas faire tourner l’IA locale de façon utile.' }));
    var serveur = d.serveur || null;   /* 5.6.121 (lot P12, PL6) : poste seulement — moteur du serveur du cabinet, par la liaison chiffrée */
    zone.appendChild(el('p', { text: serveur ? 'Trois possibilités, à votre choix ; rien ne part hors du cabinet sans ce choix.'
      : 'Deux possibilités, à votre choix ; rien ne part hors du cabinet sans ce choix.' }));
    var choix = el('div', { class: 'pl121-choix' });
    if (serveur) {
      var srv = el('article', { class: 'pl121-option', 'data-pl121-option': 'serveur' }, [
        el('h3', { text: 'Utiliser l’IA du serveur du cabinet' }),
        el('p', { text: 'Le serveur AxiorHub du cabinet rédige pour ce poste, par sa liaison chiffrée : les textes ne quittent pas le cabinet, et les droits de votre compte s’appliquent.' })]);
      srv.appendChild(el('p', { class: serveur.disponible ? 'pl121-muet' : 'pl121-alerte', 'data-pl121-serveur-etat': '', text: serveur.message || '' }));
      if (!serveur.relie) {
        srv.appendChild(el('a', { class: 'ax-btn ghost', href: prefix + '/parametres?rubrique=ia#acces-poste', text: 'Relier ce poste au serveur du cabinet' }));
      } else if (serveur.disponible) {
        var bs = el('button', { type: 'button', class: 'ax-btn', 'data-pl121-choisir-serveur': '', text: 'Utiliser l’IA du serveur' });
        bs.addEventListener('click', function () {
          bs.disabled = true;
          api('choix', { mode: 'serveur' }).then(function (r) { dire(r.message); charger(); })
            .catch(function (x) { bs.disabled = false; dire(x.message, true); });
        });
        srv.appendChild(bs);
      }
      choix.appendChild(srv);
    }
    choix.appendChild(el('article', { class: 'pl121-option', 'data-pl121-option': 'cabinet' }, [
      el('h3', { text: 'Utiliser l’IA du cabinet' }),
      el('p', { text: 'Un ordinateur plus puissant du cabinet fait tourner l’IA : indiquez son adresse, les textes restent dans le cabinet.' }),
      el('a', { class: 'ax-btn ghost', href: prefix + '/parametres?rubrique=ia#ia-locale56108', text: 'Indiquer l’adresse de l’IA du cabinet' })]));
    var four = el('article', { class: 'pl121-option', 'data-pl121-option': 'fournisseur' }, [
      el('h3', { text: 'Confier les textes à un fournisseur nommé' }),
      el('p', { text: 'Les textes partent chez le fournisseur choisi, pseudonymisés (noms et coordonnées remplacés), et chaque travail le dit.' })]);
    var liste = d.fournisseurs || [];
    if (!liste.length) {
      four.appendChild(el('a', { class: 'ax-btn ghost', href: prefix + '/ia-externe', text: 'Régler un fournisseur' }));
    } else {
      var sel = el('select', { 'data-pl121-fournisseur': '', 'aria-label': 'Fournisseur' }, liste.map(function (f) {
        return el('option', { value: f.id, text: f.libelle });
      }));
      if (d.choix && d.choix.fournisseur) sel.value = d.choix.fournisseur;
      var caseC = el('input', { type: 'checkbox', id: 'pl121-consentement', 'data-pl121-consentement': '' });
      if (d.choix && d.choix.mode === 'fournisseur') caseC.checked = true;
      var bouton = el('button', { type: 'button', class: 'ax-btn', text: 'Enregistrer ce choix', 'data-pl121-enregistrer-choix': '' });
      bouton.addEventListener('click', function () {
        api('choix', { mode: 'fournisseur', fournisseur: sel.value, consentement: caseC.checked ? '1' : '' })
          .then(function (r) { dire(r.message); charger(); }).catch(function (x) { dire(x.message, true); });
      });
      four.appendChild(sel);
      four.appendChild(el('label', { class: 'pl121-case', for: 'pl121-consentement' }, [caseC, ' J’autorise l’envoi de textes pseudonymisés à ce fournisseur.']));
      four.appendChild(bouton);
    }
    choix.appendChild(four);
    zone.appendChild(choix);
    zone.appendChild(el('p', { class: 'pl121-muet', text: 'Sans choix, le dossier fictif montre un exemple préparé à l’avance. Aucune bascule n’a lieu sans vous.' }));
  }

  function charger() {
    return api('etat').then(rendrePoste).catch(function () { /* écran utilisable sans l'état */ });
  }

  /* ------------------------------------------------------------------ travail fictif (PL3) */
  function majEtapes(t) {
    (t.etapes || []).forEach(function (x) {
      var li = racine.querySelector('[data-pl121-etape="' + x.cle + '"]');
      if (!li) return;
      li.setAttribute('data-etat', x.etat);
      li.querySelector('.pl121-detail').textContent = x.detail || '';
    });
  }
  function montrerResultat(t) {
    var res = $('[data-pl121-resultat]');
    res.hidden = false;
    $('[data-pl121-origine]').textContent = t.origine || '';
    var note = $('[data-pl121-note]');
    note.textContent = t.note || '';
    note.hidden = !t.note;
    $('[data-pl121-temps]').textContent = 'Prêt en ' + String(t.duree_s).replace('.', ',') + ' s' +
      (t.a_completer ? ' · ' + t.a_completer + ' point(s) à compléter, signalés [À COMPLÉTER]' : '');
    $('[data-pl121-texte]').value = t.texte || '';
    $('[data-pl121-telecharger]').setAttribute('href', prefix + '/api440/' + R + 'document?id=' + encodeURIComponent(t.id));
    var ul = $('[data-pl121-pieces]');
    ul.textContent = '';
    (t.pieces || []).forEach(function (p) { ul.appendChild(el('li', { text: p })); });
    $('[data-pl121-simule]').hidden = t.mode === 'reel';
    racine.setAttribute('data-pl121-mode', t.mode || '');
    $('[data-pl121-fin]').hidden = false;
    var titre = $('[data-pl121-titre-resultat]');
    if (titre) titre.focus();
  }
  function suivre() {
    if (!courant) return;
    api('suivre?id=' + encodeURIComponent(courant)).then(function (d) {
      var t = d.travail;
      majEtapes(t);
      if (t.etat === 'termine') { racine.setAttribute('data-pl121-etat', 'termine'); dire(''); montrerResultat(t); return; }
      if (t.etat === 'echec') { racine.setAttribute('data-pl121-etat', 'echec'); dire(t.erreur, true); return; }
      minuteur = setTimeout(suivre, 400);
    }).catch(function (x) { dire(x.message, true); });
  }
  function confier(consigne) {
    if (minuteur) clearTimeout(minuteur);
    var zone = $('[data-pl121-travail]');
    zone.hidden = false;
    $('[data-pl121-resultat]').hidden = true;
    $('[data-pl121-fin]').hidden = true;
    racine.setAttribute('data-pl121-etat', 'en_cours');
    Array.prototype.forEach.call(racine.querySelectorAll('[data-pl121-etape]'), function (li) {
      li.setAttribute('data-etat', 'a_faire'); li.querySelector('.pl121-detail').textContent = '';
    });
    zone.scrollIntoView({ block: 'start', behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
    dire('Travail confié : AxiorHub s’en occupe.');
    api('travail', { consigne: consigne || '', droit: racine.getAttribute('data-droit') || '' }).then(function (d) {
      courant = d.id;
      racine.setAttribute('data-pl121-travail-id', d.id);
      majEtapes(d.travail);
      suivre();
    }).catch(function (x) { dire(x.message, true); racine.setAttribute('data-pl121-etat', 'echec'); });
  }

  racine.querySelector('[data-pl121-fictif]').addEventListener('click', function () { confier(''); });
  /* 5.6.121 (lot QA, QA2) : « Vous exercez en France / au Québec » — le dossier fictif suit le choix (rechargement) ; le droit du cabinet
     ne change que par Paramètres › Cabinet › Droit applicable (« ce qui change », puis confirmation). */
  var formDroit = racine.querySelector('[data-pl121-droit-form]');
  if (formDroit) {
    var okDroit = formDroit.querySelector('.pl121-droit-ok');
    if (okDroit) okDroit.hidden = true;
    Array.prototype.forEach.call(formDroit.querySelectorAll('input[name="droit"]'), function (r) {
      r.addEventListener('change', function () { formDroit.submit(); });
    });
  }
  racine.querySelector('[data-pl121-confier]').addEventListener('submit', function (ev) {
    ev.preventDefault();
    confier((racine.querySelector('#pl121-consigne') || {}).value || '');
  });
  var boutonDossier = racine.querySelector('[data-pl121-dossier]');
  if (boutonDossier) {
    boutonDossier.addEventListener('click', function () {
      boutonDossier.disabled = true;
      api('dossier_local', {}).then(function (d) { dire(d.message); window.location.href = d.suite; })
        .catch(function (x) { boutonDossier.disabled = false; dire(x.message, true); });
    });
  }
  Array.prototype.forEach.call(racine.querySelectorAll('[data-pl121-configurer], [data-pl121-plus-tard], .pl121-reglage a'), function (a) {
    a.addEventListener('click', function () { api('vu', {}, true).catch(function () {}); });
  });
  racine.querySelector('[data-pl121-corriger]').addEventListener('click', function () {
    api('corriger', { id: courant, texte: $('[data-pl121-texte]').value }).then(function (d) { dire(d.message); })
      .catch(function (x) { dire(x.message, true); });
  });
  racine.querySelector('[data-pl121-valider]').addEventListener('click', function () {
    api('valider', { id: courant }).then(function (d) {
      dire(d.message);
      racine.setAttribute('data-pl121-valide', '1');
      var fin = $('[data-pl121-fin]');
      fin.hidden = false;
      fin.scrollIntoView({ block: 'start' });
      var t = fin.querySelector('h2');
      if (t) t.focus();
    }).catch(function (x) { dire(x.message, true); });
  });
  var ouvrir = racine.querySelector('[data-pl121-ouvrir]');
  if (ouvrir) {
    ouvrir.addEventListener('click', function () {
      api('ouvrir_word', { id: courant }).then(function (d) { dire(d.message); }).catch(function (x) { dire(x.message, true); });
    });
  }
  var demo = racine.querySelector('[data-pl121-demo]');
  if (demo) {
    demo.addEventListener('click', function () {
      demo.disabled = true;
      fetch(prefix + '/api440/m56107/demo/lancer', {
        method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf },
        body: JSON.stringify({ cle: cle() })
      }).then(function (r) { return r.json(); }).then(function (d) { dire(d.message, !!d.error); })
        .catch(function () { dire('La démo n’a pas pu être lancée.', true); }).then(function () { demo.disabled = false; });
    });
  }
  charger();
})();
