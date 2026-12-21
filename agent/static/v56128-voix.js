/* AxiorHub 5.6.128 (P12) — « Installer la voix » (confirmation de la taille annoncée) et essai guidé : micro, dictée, lecture.
   Le micro passe par window.axiorhubMic quand il existe (même autorisation que la dictée) ; l'enregistrement part seulement vers ce serveur
   (/dictation, converti en WAV par v56110-dictee.js si la dictée du poste est active). Rien n'est gardé. */
(function () {
  'use strict';
  function meta(n) { var m = document.querySelector('meta[name="' + n + '"]'); return m ? m.getAttribute('content') || '' : ''; }
  var prefix = meta('axiorhub-prefix'), csrf = meta('axiorhub-csrf');
  var rapport = {};
  function dire(carte, cle, ok, texte) {
    var n = carte.querySelector('[data-vx128-res="' + cle + '"]');
    if (n) n.textContent = (ok === true ? '✓ ' : ok === false ? '✗ ' : '') + texte;
    rapport[cle] = { ok: ok, texte: texte };
    var manque = Object.keys(rapport).filter(function (k) { return rapport[k].ok === false; }).map(function (k) { return rapport[k].texte; });
    var r = carte.querySelector('.vx128-rapport');
    if (r) r.textContent = manque.length ? 'À régler : ' + manque.join(' ; ') : (Object.keys(rapport).length === 3 ? 'Tout fonctionne : la voix est prête.' : '');
  }
  function erreurMicro(e) {
    var n = e && e.name;
    if (n === 'NotAllowedError' || n === 'SecurityError') return 'autorisation du micro refusée (réglages du navigateur ou du système)';
    if (n === 'NotFoundError' || n === 'OverconstrainedError') return 'aucun micro branché ou reconnu';
    if (n === 'NotReadableError') return 'micro occupé par une autre application';
    return 'micro indisponible';
  }
  function flux() {
    if (!window.isSecureContext || !navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      return Promise.reject({ name: 'SecurityError' });
    }
    return window.axiorhubMic ? window.axiorhubMic.stream('essai56128', { audio: true }) : navigator.mediaDevices.getUserMedia({ audio: true });
  }
  function testerMicro(carte, b) {
    b.disabled = true; dire(carte, 'micro', null, 'Parlez quelques secondes…');
    flux().then(function (s) {
      var Ctx = window.AudioContext || window.webkitAudioContext, ctx = new Ctx(), src = ctx.createMediaStreamSource(s), an = ctx.createAnalyser();
      an.fftSize = 1024; src.connect(an);
      var buf = new Uint8Array(an.fftSize), pic = 0, fin = Date.now() + 2500;
      (function mesurer() {
        an.getByteTimeDomainData(buf);
        for (var i = 0; i < buf.length; i++) pic = Math.max(pic, Math.abs(buf[i] - 128));
        if (Date.now() < fin) { requestAnimationFrame(mesurer); return; }
        s.getTracks().forEach(function (t) { t.stop(); }); ctx.close();
        if (pic > 6) dire(carte, 'micro', true, 'micro fonctionnel (son capté)');
        else dire(carte, 'micro', false, 'aucun son capté : vérifiez le micro choisi par le système et son volume');
        b.disabled = false;
      })();
    }).catch(function (e) { dire(carte, 'micro', false, erreurMicro(e)); b.disabled = false; });
  }
  function dicter(carte, b) {
    if (!window.MediaRecorder) { dire(carte, 'dicter', false, 'enregistrement non pris en charge par ce navigateur'); return; }
    b.disabled = true; dire(carte, 'dicter', null, 'Dites : « Bonjour, ceci est un essai de dictée. » (4 secondes)');
    flux().then(function (s) {
      var mime = ['audio/webm;codecs=opus', 'audio/ogg;codecs=opus', 'audio/mp4'].filter(function (x) { return MediaRecorder.isTypeSupported(x); })[0];
      var rec = new MediaRecorder(s, mime ? { mimeType: mime } : undefined), morceaux = [];
      rec.ondataavailable = function (ev) { if (ev.data && ev.data.size) morceaux.push(ev.data); };
      rec.onstop = function () {
        s.getTracks().forEach(function (t) { t.stop(); });
        dire(carte, 'dicter', null, 'Transcription en cours…');
        var type = (mime || 'audio/webm').split(';')[0];
        fetch(prefix + '/dictation', { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': type, 'X-CSRF-Token': csrf },
                                        body: new Blob(morceaux, { type: type }) })
          .then(function (r) { return r.json().then(function (d) { if (!r.ok || typeof d.text !== 'string') throw new Error(d.message || 'transcription'); return d; }); })
          .then(function (d) {
            if (d.text.trim()) dire(carte, 'dicter', true, 'texte reconnu : « ' + d.text.trim().slice(0, 120) + ' »');
            else dire(carte, 'dicter', false, 'rien n’a été reconnu : parlez plus près du micro');
          })
          .catch(function (e) { dire(carte, 'dicter', false, 'dictée indisponible (' + e.message + ')'); })
          .then(function () { b.disabled = false; });
      };
      rec.start(); setTimeout(function () { if (rec.state === 'recording') rec.stop(); }, 4000);
    }).catch(function (e) { dire(carte, 'dicter', false, erreurMicro(e)); b.disabled = false; });
  }
  function ecouter(carte, b) {
    var cle = carte.getAttribute('data-vx128-voix');
    if (!cle) { dire(carte, 'ecouter', false, 'aucune voix naturelle pour cette langue'); return; }
    b.disabled = true; dire(carte, 'ecouter', null, 'Préparation de la phrase…');
    fetch(prefix + '/api440/m5689/voix/piper/essai', { method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }, body: JSON.stringify({ cle: cle }) })
      .then(function (r) {
        if (!r.ok) return r.json().catch(function () { return {}; }).then(function (d) { throw new Error(d.message || String(r.status)); });
        return r.blob();
      })
      .then(function (blob) {
        var url = URL.createObjectURL(blob), son = new Audio(url);
        son.onended = function () { URL.revokeObjectURL(url); };
        return son.play().then(function () { dire(carte, 'ecouter', true, 'lecture en cours : l’entendez-vous ? Sinon, vérifiez la sortie audio'); });
      })
      .catch(function (e) { dire(carte, 'ecouter', false, 'lecture impossible (' + e.message + ')'); })
      .then(function () { b.disabled = false; });
  }
  document.addEventListener('submit', function (ev) {
    var form = ev.target.closest && ev.target.closest('form.vx128-form[data-vx128-api]');
    if (!form) return;
    ev.preventDefault();
    if (!window.confirm(form.getAttribute('data-vx128-confirmer') || 'Confirmer ?')) return;
    var statut = form.querySelector('.vx128-statut'), b = form.querySelector('button[type=submit]');
    b.disabled = true; if (statut) statut.textContent = 'Envoi en cours…';
    fetch(prefix + '/api440/' + form.getAttribute('data-vx128-api'), { method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf },
      body: JSON.stringify({ empreinte: form.elements.empreinte.value, cle: 'vx128-' + Date.now().toString(36) + Math.random().toString(36).slice(2, 10) }) })
      .then(function (r) { return r.json().then(function (d) { if (!r.ok || d.error) throw new Error(d.message || 'Installation impossible.'); return d; }); })
      .then(function (d) { if (statut) statut.textContent = d.message; setTimeout(function () { window.location.reload(); }, 2500); })
      .catch(function (e) { if (statut) statut.textContent = e.message; b.disabled = false; });
  });
  document.addEventListener('click', function (ev) {
    var b = ev.target.closest && ev.target.closest('[data-vx128]');
    if (!b) return;
    var carte = b.closest('[data-vx128-essai]');
    if (!carte) return;
    var quoi = b.getAttribute('data-vx128');
    if (quoi === 'micro') testerMicro(carte, b);
    else if (quoi === 'dicter') dicter(carte, b);
    else if (quoi === 'ecouter') ecouter(carte, b);
  });
})();
