/* AxiorHub 5.6.124 (lot 5) — Paramètres › Traduction en direct : « Tester une phrase ». Micro → WAV 16 kHz mono (8 s au plus) → AxiorHub,
   qui seul joint PolyTalk sur le serveur (127.0.0.1) ; transcription et traduction affichées par textContent ; rien n'est gardé. */
(function () {
  'use strict';
  var bloc = document.querySelector('[data-p124-phrase-bloc]');
  if (!bloc) return;
  var meta = function (n) { var m = document.querySelector('meta[name="' + n + '"]'); return m ? m.content : ''; };
  var prefix = meta('axiorhub-prefix') || '', csrf = meta('axiorhub-csrf') || '', TAUX = 16000, MAX_MS = 8000;
  var bouton = bloc.querySelector('[data-p124-phrase]'), sortie = bloc.querySelector('[data-p124-resultat]');
  var source = bloc.querySelector('[data-p124-source]'), cible = bloc.querySelector('[data-p124-cible]');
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
      var ctx = new Hors(1, Math.max(1, Math.min(Math.ceil(son.duration * TAUX), TAUX * 8)), TAUX), src = ctx.createBufferSource();
      src.buffer = son; src.connect(ctx.destination); src.start(0); return ctx.startRendering();
    }).then(function (r) { return enWav(r.getChannelData(0)); });
  }
  function envoyer(wav) {
    return fetch(prefix + '/api440/m56113/traduction/tester', { method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf },
      body: JSON.stringify({ donnees: wav, source: source.value, cible: cible.value }) })
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (d) { if (!r.ok || d.error) throw new Error(d.message || 'Demande refusée.'); return d; }); });
  }
  var rec = null, minuteur = 0;
  bouton.addEventListener('click', function () {
    if (rec && rec.state === 'recording') { rec.stop(); return; }
    if (source.value === cible.value) { sortie.textContent = 'Choisissez deux langues différentes.'; return; }
    navigator.mediaDevices.getUserMedia({ audio: true }).then(function (flux) {
      var morceaux = []; rec = new MediaRecorder(flux);
      rec.ondataavailable = function (ev) { if (ev.data && ev.data.size) morceaux.push(ev.data); };
      rec.onstop = function () {
        clearTimeout(minuteur); flux.getTracks().forEach(function (t) { t.stop(); }); bouton.textContent = 'Tester une phrase'; sortie.textContent = 'Traduction…';
        versWav(new Blob(morceaux, { type: rec.mimeType || 'audio/webm' })).then(envoyer).then(function (r) {
          sortie.textContent = r.message + (r.texte ? ' « ' + r.texte + ' » → « ' + (r.traduction || '…') + ' »' : '');
        }).catch(function (e) { sortie.textContent = e.message; });
      };
      rec.start(); bouton.textContent = 'Terminer la phrase'; sortie.textContent = 'Parlez, puis « Terminer la phrase » (8 secondes au plus).';
      minuteur = setTimeout(function () { if (rec.state === 'recording') rec.stop(); }, MAX_MS);
    }).catch(function (e) { sortie.textContent = 'Micro indisponible : ' + (e.message || e.name || '') + '.'; });
  });
})();
