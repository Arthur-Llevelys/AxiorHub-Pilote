/* 5.6.135 : choix du moteur de dictée, commun à tous les micros : TinyASR (par défaut, dans cette page), Whisper (serveur ou poste du cabinet), ou le service du navigateur.
   Avec TinyASR, POST <préfixe>/dictation ne part pas : la réponse est fabriquée ici, sous la même forme {text, submitted}. Les scripts de dictée n'ont rien à savoir de plus. */
(function () {
  'use strict';
  if (window.ax135Dictee) return;
  var CLE = 'axiorhub-dictee-135';
  function balise(n) { return document.querySelector('meta[name="' + n + '"]'); }
  var prefix = (balise('axiorhub-prefix') || {}).content || '', info = balise('axiorhub-dictee');
  var langue = info ? info.content : '', whisper = !!(info && info.getAttribute('data-whisper'));
  var tiny = !!langue && typeof Worker === 'function' && typeof WebAssembly === 'object' && typeof DecompressionStream === 'function';
  var ua = navigator.userAgent;
  var enLigne = /Edg\//.test(ua) ? 'Microsoft' : /Firefox\//.test(ua) ? 'Navigateur' : /Chrome\//.test(ua) ? 'Google' : /Safari\//.test(ua) ? 'Apple' : 'Navigateur';
  var MOTEURS = [
    { id: 'tiny', nom: 'TinyASR', aide: tiny ? 'La voix est transcrite dans cette page : elle n’est envoyée nulle part.' : 'TinyASR n’est pas disponible pour cette langue ou ce navigateur.' },
    { id: 'local', nom: 'Whisper', aide: whisper ? 'La voix est transcrite par le cabinet, sans service extérieur.' : 'Whisper n’est pas installé : voir Paramètres, puis Voix.' },
    { id: 'browser', nom: enLigne, aide: 'La voix est envoyée au service en ligne du navigateur : jamais pour une donnée client ou confidentielle.' }
  ];
  function mode() {
    var v = null;
    try { v = localStorage.getItem(CLE); } catch (e) { /* stockage indisponible : moteur par défaut */ }
    return v === 'browser' || v === 'local' ? v : tiny ? 'tiny' : 'local';
  }
  function choisir(v) { try { localStorage.setItem(CLE, v); } catch (e) { /* choix non retenu */ } }

  var travailleur = null, attente = {}, rang = 0, repos = 0;
  function fermer(erreur) {
    if (travailleur) travailleur.terminate();
    travailleur = null;
    var a = attente; attente = {};
    Object.keys(a).forEach(function (k) { a[k][1](new Error(erreur)); });
  }
  function demander(d, transferts) {
    clearTimeout(repos);
    if (!travailleur) {
      travailleur = new Worker(prefix + '/static/v56135-tinyasr-travailleur.js?v=1');
      travailleur.onerror = function () { fermer('travailleur'); };
      travailleur.onmessage = function (ev) {
        var p = attente[ev.data.id]; delete attente[ev.data.id];
        if (!Object.keys(attente).length) repos = setTimeout(function () { fermer('repos'); }, 300000);   // mémoire rendue après cinq minutes sans dictée
        if (p) { if (ev.data.erreur) p[1](new Error(ev.data.erreur)); else p[0](ev.data.texte); }
      };
    }
    return new Promise(function (ok, ko) {
      d.id = ++rang; d.base = prefix + '/dictee/tinyasr/'; d.langue = langue; attente[d.id] = [ok, ko];
      travailleur.postMessage(d, transferts || []);
    });
  }
  function son(blob) {
    var Hors = window.OfflineAudioContext || window.webkitOfflineAudioContext;
    return blob.arrayBuffer().then(function (b) { return new Hors(1, 1, 16000).decodeAudioData(b); }).then(function (x) {
      var n = Math.max(1, Math.ceil(x.duration * 16000)), ctx = new Hors(1, n, 16000), s = ctx.createBufferSource();
      s.buffer = x; s.connect(ctx.destination); s.start(0);
      return ctx.startRendering();
    }).then(function (r) { return r.getChannelData(0).slice(); });
  }
  function mots() {
    var dossier = '';
    try { dossier = window.axiorhubPilot && window.axiorhubPilot.matter() || ''; } catch (e) { /* volet absent */ }
    dossier = dossier || (balise('axiorhub-dictee-dossier') || {}).content || '';
    if (!dossier) return Promise.resolve('');
    return origine.call(window, prefix + '/api440/m56135/dictee/mots?dossier=' + encodeURIComponent(dossier), { credentials: 'same-origin' })
      .then(function (r) { return r.ok ? r.json() : {}; }).then(function (d) { return d.mots || ''; }).catch(function () { return ''; });
  }
  function reponse(d, statut) { return new Response(JSON.stringify(d), { status: statut, headers: { 'Content-Type': 'application/json; charset=utf-8' } }); }
  function transcrire(blob) {
    return Promise.all([son(blob), mots()]).then(function (x) { return demander({ son: x[0], mots: x[1] }, [x[0].buffer]); }).then(function (t) {
      return reponse({ text: t, submitted: false }, 200);
    }, function () {
      return reponse({ error: 'tinyasr_en_echec', message: 'TinyASR n’a pas pu transcrire cet enregistrement. Réessayez, ou choisissez Whisper.' }, 503);
    });
  }

  var origine = window.fetch, cible = new URL(prefix + '/dictation', location.href).href;
  window.fetch = function (entree, init) {
    if (!tiny || mode() === 'local' || !init || !(init.body instanceof Blob) || String(init.method).toUpperCase() !== 'POST' ||
        new URL(String(entree && entree.url || entree), location.href).href !== cible) return origine.apply(this, arguments);
    var signal = init.signal;
    return new Promise(function (ok, ko) {
      function arret() { ko(new DOMException('Arrêt', 'AbortError')); }
      if (signal) { if (signal.aborted) { arret(); return; } signal.addEventListener('abort', arret, { once: true }); }
      transcrire(init.body).then(ok, ko);
    });
  };

  window.ax135Dictee = {
    moteurs: MOTEURS, mode: mode, choisir: choisir,
    motif: function () { var m = mode(); return m === 'local' && !whisper ? MOTEURS[1].aide : ''; },
    preparer: function () { if (tiny && mode() === 'tiny') demander({}).catch(function () { /* redit à la transcription */ }); },
    dureeMax: function () { return tiny && mode() !== 'local' ? 590000 : 0; }
  };

  document.querySelectorAll('[data-ax135-moteurs]').forEach(function (zone) {   // Paramètres › Voix
    MOTEURS.forEach(function (m) {
      var l = document.createElement('label'), r = document.createElement('input'), n = document.createElement('strong'), s = document.createElement('span');
      r.type = 'radio'; r.name = 'ax135-moteur'; r.value = m.id; r.checked = m.id === mode(); r.disabled = m.id === 'tiny' && !tiny || m.id === 'local' && !whisper;
      n.textContent = m.nom; n.setAttribute('translate', 'no'); s.textContent = m.aide; s.className = 'ax-muted';
      l.style.display = 'block'; l.append(r, ' ', n, ' ', s);
      r.addEventListener('change', function () { choisir(m.id); document.querySelectorAll('select.dictation-mode').forEach(function (x) { x.value = m.id; x.dispatchEvent(new Event('change')); }); });
      zone.append(l);
    });
  });
})();
