/* AxiorHub 5.6.127 (lot WA) — page « Discussion WhatsApp » du dossier : importer un export, transcrire les vocaux sur ce poste, refaire la
   pièce avec les transcriptions, inscrire la pièce au registre. Le navigateur lit l'audio Opus du vocal, le convertit en WAV 16 kHz mono
   (OfflineAudioContext, comme la dictée) et l'envoie à la dictée du poste : rien ne sort du cabinet. Aucune action sans clic. */
(function () {
  'use strict';
  var racine = document.querySelector('[data-wa127]');
  if (!racine) return;
  function meta(nom) { var m = document.querySelector('meta[name="' + nom + '"]'); return m ? m.getAttribute('content') || '' : ''; }
  var prefix = meta('axiorhub-prefix'), csrf = meta('axiorhub-csrf');
  var API = prefix + '/api440/m56127/whatsapp/';
  var statut = racine.querySelector('[data-wa127-statut]');
  var TAUX = 16000;

  function dire(texte) { if (statut) statut.textContent = texte; }
  function cle() {
    var o = new Uint8Array(16); window.crypto.getRandomValues(o);
    return Array.prototype.map.call(o, function (b) { return ('0' + b.toString(16)).slice(-2); }).join('');
  }
  async function poster(route, corps) {
    var r = await fetch(API + route, { method: 'POST', credentials: 'same-origin', cache: 'no-store',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf, 'Accept': 'application/json' }, body: JSON.stringify(corps) });
    var json = await r.json().catch(function () { return {}; });
    if (!r.ok) throw new Error(json.message || 'Action non confirmée.');
    return json;
  }

  // ---- WAV 16 kHz mono (même méthode que la dictée du poste)
  function enWav(ech) {
    var tampon = new ArrayBuffer(44 + ech.length * 2), v = new DataView(tampon);
    function texte(pos, s) { for (var i = 0; i < s.length; i++) v.setUint8(pos + i, s.charCodeAt(i)); }
    texte(0, 'RIFF'); v.setUint32(4, 36 + ech.length * 2, true); texte(8, 'WAVE'); texte(12, 'fmt ');
    v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true); v.setUint32(24, TAUX, true);
    v.setUint32(28, TAUX * 2, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true); texte(36, 'data'); v.setUint32(40, ech.length * 2, true);
    for (var i = 0; i < ech.length; i++) { var x = Math.max(-1, Math.min(1, ech[i])); v.setInt16(44 + i * 2, x < 0 ? x * 0x8000 : x * 0x7FFF, true); }
    return tampon;
  }
  async function versWav(octets) {
    var Hors = window.OfflineAudioContext || window.webkitOfflineAudioContext;
    if (!Hors) throw new Error('Ce navigateur ne sait pas convertir l’audio : utilisez Edge, Chrome ou Firefox.');
    var son = await new Promise(function (ok, ko) {
      var p = new Hors(1, 1, TAUX).decodeAudioData(octets, ok, ko);
      if (p && typeof p.then === 'function') p.then(ok, ko);
    }).catch(function () { throw new Error('Format audio non lu par ce navigateur (Opus) : utilisez Edge, Chrome ou Firefox.'); });
    var longueur = Math.ceil(son.duration * TAUX);
    var ctx = new Hors(1, longueur, TAUX), source = ctx.createBufferSource();
    source.buffer = son; source.connect(ctx.destination); source.start(0);
    var rendu = await ctx.startRendering();
    return enWav(rendu.getChannelData(0));
  }

  async function transcrire(li, bouton) {
    var imp = li.getAttribute('data-import'), nom = li.getAttribute('data-nom');
    bouton.disabled = true; bouton.textContent = 'Transcription…';
    try {
      var q = '?' + new URLSearchParams({ import: imp, nom: nom }).toString();
      var r = await fetch(API + 'audio' + q, { credentials: 'same-origin', cache: 'no-store' });
      if (!r.ok) { var j = await r.json().catch(function () { return {}; }); throw new Error(j.message || 'Vocal illisible.'); }
      var wav = await versWav(await r.arrayBuffer());
      var t = await fetch(API + 'transcrire' + q, { method: 'POST', credentials: 'same-origin', cache: 'no-store',
        headers: { 'Content-Type': 'audio/wav', 'X-CSRF-Token': csrf, 'Accept': 'application/json' }, body: wav });
      var res = await t.json().catch(function () { return {}; });
      if (!t.ok) throw new Error(res.message || 'Transcription non faite.');
      var q2 = document.createElement('q'); q2.textContent = res.texte || '(aucune parole reconnue)';
      var note = document.createElement('small'); note.textContent = ' (automatique, à vérifier)';
      bouton.replaceWith(q2); q2.after(note);
      dire(res.message || 'Vocal transcrit.');
    } catch (ex) {
      bouton.disabled = false; bouton.textContent = 'Transcrire sur ce poste';
      dire(ex.message || 'Transcription non faite.');
    }
  }

  racine.addEventListener('click', function (ev) {
    var b = ev.target.closest('[data-wa127-transcrire]');
    if (b) { transcrire(b.closest('[data-wa127-vocal]'), b); return; }
    var refaire = ev.target.closest('[data-wa127-refaire]');
    if (refaire) {
      refaire.disabled = true;
      poster('refaire', { import: refaire.getAttribute('data-import'), cle: cle() })
        .then(function (r) { dire(r.message); setTimeout(function () { window.location.reload(); }, 1200); })
        .catch(function (ex) { refaire.disabled = false; dire(ex.message); });
    }
  });
  racine.addEventListener('submit', function (ev) {
    var f = ev.target;
    if (f.matches('[data-wa127-importer]')) {
      ev.preventDefault();
      var bouton = f.querySelector('button'); bouton.disabled = true; dire('Import en cours… (un export avec beaucoup de médias peut prendre une minute)');
      poster('importer', { d: f.getAttribute('data-d'), p: f.getAttribute('data-p'), titre: (f.elements.titre || {}).value || '', cle: cle() })
        .then(function (r) { dire(r.message); setTimeout(function () { window.location.reload(); }, 1500); })
        .catch(function (ex) { bouton.disabled = false; dire(ex.message); });
    } else if (f.matches('[data-wa127-inscrire]')) {
      ev.preventDefault();
      poster('inscrire', { import: f.getAttribute('data-import'), numero: f.elements.numero.value, cle: cle() })
        .then(function (r) { dire(r.message); setTimeout(function () { window.location.reload(); }, 1200); })
        .catch(function (ex) { dire(ex.message); });
    }
  });
})();
