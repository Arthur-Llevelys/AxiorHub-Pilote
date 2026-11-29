/* AxiorHub 5.6.113 (lot 10) — « Traduction en direct (essai) ». Une phrase à la fois : micro → WAV 16 kHz mono (15 s au plus) → AxiorHub, qui
   seul joint PolyTalk sur le serveur (127.0.0.1) ; affichage bilingue par textContent ; trace rangée dans un dossier choisi. */
(function () {
  'use strict';
  var racine = document.querySelector('[data-t113]');
  if (!racine) return;
  var meta = function (n) { var m = document.querySelector('meta[name="' + n + '"]'); return m ? m.content : ''; };
  var prefix = meta('axiorhub-prefix') || '', csrf = meta('axiorhub-csrf') || '', API = prefix + '/api440/m56113/traduction/';
  var seance = racine.getAttribute('data-t113-seance'), TAUX = 16000, MAX_MS = 15000;
  var etat = racine.querySelector('[data-t113-etat]'), fil = racine.querySelector('[data-t113-fil]'), parler = racine.querySelector('[data-t113-parler]');
  var source = racine.querySelector('[data-t113-source]'), cible = racine.querySelector('[data-t113-cible]');
  function el(tag, texte, cls) { var n = document.createElement(tag); if (texte !== undefined && texte !== null) n.textContent = texte; if (cls) n.className = cls; return n; }
  function cle() { var a = new Uint8Array(12); crypto.getRandomValues(a); return 't113-' + Array.prototype.map.call(a, function (x) { return ('0' + x.toString(16)).slice(-2); }).join(''); }
  function poster(route, corps) {
    corps.seance = seance;
    return fetch(API + route, { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }, body: JSON.stringify(corps) })
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (d) { if (!r.ok) throw new Error(d.message || 'Demande refusée.'); return d; }); });
  }
  function enWav(x) {
    var n = x.length, b = new ArrayBuffer(44 + n * 2), v = new DataView(b);
    function t(p, s) { for (var i = 0; i < s.length; i++) v.setUint8(p + i, s.charCodeAt(i)); }
    t(0, 'RIFF'); v.setUint32(4, 36 + n * 2, true); t(8, 'WAVE'); t(12, 'fmt '); v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true);
    v.setUint32(24, TAUX, true); v.setUint32(28, TAUX * 2, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true); t(36, 'data'); v.setUint32(40, n * 2, true);
    for (var i = 0; i < n; i++) { var s = Math.max(-1, Math.min(1, x[i])); v.setInt16(44 + i * 2, s < 0 ? s * 0x8000 : s * 0x7FFF, true); }
    var o = new Uint8Array(b), c = '', p = 0x8000; for (var j = 0; j < o.length; j += p) c += String.fromCharCode.apply(null, o.subarray(j, j + p)); return btoa(c);
  }
  function versWav(blob) {
    var Hors = window.OfflineAudioContext || window.webkitOfflineAudioContext;
    return blob.arrayBuffer().then(function (tampon) {
      return new Promise(function (ok, ko) { var p = new Hors(1, 1, TAUX).decodeAudioData(tampon, ok, ko); if (p && p.then) p.then(ok, ko); });
    }).then(function (son) {
      var ctx = new Hors(1, Math.max(1, Math.min(Math.ceil(son.duration * TAUX), TAUX * 15)), TAUX), src = ctx.createBufferSource();
      src.buffer = son; src.connect(ctx.destination); src.start(0); return ctx.startRendering();
    }).then(function (r) { return enWav(r.getChannelData(0)); });
  }
  function ligne(x) {
    var d = el('div', null, 't113-ligne'); d.append(el('p', x.texte || '…', 't113-source'), el('p', x.traduction || '…', 't113-cible')); fil.append(d);
  }
  var rec = null, minuteur = 0;
  var informes = racine.querySelector('[data-t113-informes]');   // 5.6.113 (RGPD) : séance seulement après l'information des participants
  if (informes) informes.addEventListener('change', function () { parler.disabled = !informes.checked; });
  parler.addEventListener('click', function () {
    if (rec && rec.state === 'recording') { rec.stop(); return; }
    if (informes && !informes.checked) { etat.textContent = 'Cochez d’abord : les participants ont été informés de l’enregistrement.'; return; }
    if (source.value === cible.value) { etat.textContent = 'Choisissez deux langues différentes.'; return; }
    navigator.mediaDevices.getUserMedia({ audio: true }).then(function (flux) {
      var morceaux = []; rec = new MediaRecorder(flux);
      rec.ondataavailable = function (ev) { if (ev.data && ev.data.size) morceaux.push(ev.data); };
      rec.onstop = function () {
        clearTimeout(minuteur); flux.getTracks().forEach(function (t) { t.stop(); }); parler.textContent = 'Parler'; etat.textContent = 'Traduction…';
        versWav(new Blob(morceaux, { type: rec.mimeType || 'audio/webm' })).then(function (wav) {
          return poster('phrase', { source: source.value, cible: cible.value, donnees: wav, informes: !!(informes && informes.checked) });
        }).then(function (r) { etat.textContent = r.vide ? 'Rien n’a été compris : recommencez.' : ''; if (!r.vide) ligne(r); })
          .catch(function (e) { etat.textContent = e.message; });
      };
      rec.start(); parler.textContent = 'Terminer la phrase'; etat.textContent = 'À vous : parlez, puis « Terminer la phrase » (15 s au plus).';
      minuteur = setTimeout(function () { if (rec.state === 'recording') rec.stop(); }, MAX_MS);
    }).catch(function (e) { etat.textContent = 'Micro indisponible : ' + (e.message || e.name || '') + '.'; });
  });
  var q = racine.querySelector('[data-t113-recherche]'), choix = racine.querySelector('[data-t113-dossier]');
  function charger() {
    fetch(prefix + '/api440/m57/dossiers?' + new URLSearchParams({ q: q.value, limite: 20 }).toString(), { credentials: 'same-origin', headers: { Accept: 'application/json' } })
      .then(function (r) { return r.json(); }).then(function (r) {
        choix.textContent = ''; choix.append(new Option('Choisir un dossier', ''));
        (r.dossiers || []).forEach(function (d) { choix.append(new Option(d.titre + ' — ' + d.reference, d.id)); });
      }).catch(function () { /* recherche facultative */ });
  }
  var t = 0; q.addEventListener('input', function () { clearTimeout(t); t = setTimeout(charger, 250); }); charger();
  racine.querySelector('[data-t113-ranger]').addEventListener('click', function () {
    if (!choix.value) { etat.textContent = 'Choisissez d’abord le dossier.'; return; }
    poster('ranger', { dossier: choix.value, cle: cle() }).then(function (r) { etat.textContent = 'Trace bilingue enregistrée : ' + r.chemin; fil.textContent = ''; })
      .catch(function (e) { etat.textContent = e.message; });
  });
  racine.querySelector('[data-t113-effacer]').addEventListener('click', function () {
    poster('effacer', {}).then(function () { fil.textContent = ''; etat.textContent = 'Séance effacée.'; }).catch(function (e) { etat.textContent = e.message; });
  });
})();
