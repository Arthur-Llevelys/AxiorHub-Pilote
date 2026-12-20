/* AxiorHub 5.6.127 (lot WA, voie 2) — discussions WhatsApp Business : rattacher au dossier, ranger un média, transcrire un vocal sur ce
   poste (conversion WAV 16 kHz dans le navigateur, dictée locale), proposer une réponse (IA), aperçu puis confirmation avant tout envoi,
   réglages (administrateur). Aucun envoi sans les deux clics. */
(function () {
  'use strict';
  function meta(n) { var m = document.querySelector('meta[name="' + n + '"]'); return m ? m.getAttribute('content') || '' : ''; }
  var prefix = meta('axiorhub-prefix'), csrf = meta('axiorhub-csrf');
  var API = prefix + '/api440/m56127/wab/';
  var TAUX = 16000;
  var statut = document.querySelector('[data-wab127-statut]');
  function dire(t) { if (statut) statut.textContent = t; }
  function poster(route, corps) {
    return fetch(API + route, { method: 'POST', credentials: 'same-origin', cache: 'no-store',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf, 'Accept': 'application/json' }, body: JSON.stringify(corps) })
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (j) { if (!r.ok) throw new Error(j.message || 'Action non confirmée.'); return j; }); });
  }
  function champs(f) { var o = {}; Array.prototype.forEach.call(f.elements, function (x) { if (!x.name) return; if (x.type === 'checkbox' || x.type === 'radio') { if (x.checked) o[x.name] = x.value; } else o[x.name] = x.value; }); return o; }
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

  document.addEventListener('submit', function (ev) {
    var f = ev.target;
    if (f.hasAttribute('data-wab127-regler')) {
      ev.preventDefault();
      poster('regler', champs(f)).then(function (j) { dire(j.message); }).catch(function (e) { dire(e.message); });
    } else if (f.hasAttribute('data-wab127-rattacher')) {
      ev.preventDefault();
      poster('rattacher', { contact: f.getAttribute('data-contact'), matter: f.querySelector('[name=matter]').value })
        .then(function (j) { dire(j.message); window.location.reload(); }).catch(function (e) { dire(e.message); });
    } else if (f.hasAttribute('data-wab127-repondre')) {
      ev.preventDefault();
      var o = champs(f), zone = f.querySelector('[data-wab127-apercu]');
      var corps = { contact: f.getAttribute('data-contact'), genre: o.modele ? 'modele' : 'texte', texte: o.texte || '', modele: o.modele || '',
                    langue: o.langue || 'fr', parametres: o.parametres || '' };
      poster('apercu', corps).then(function (a) {
        zone.hidden = false; zone.textContent = '';
        var p = document.createElement('p');
        p.textContent = 'À ' + a.destinataire + ' : « ' + a.resume + ' ». ' + a.avertissement;
        var b = document.createElement('button'); b.type = 'button'; b.className = 'ax-btn'; b.textContent = 'Confirmer l’envoi';
        b.addEventListener('click', function () {
          b.disabled = true;
          poster('confirmer', { jeton: a.jeton }).then(function (j) { dire(j.message); window.location.reload(); })
            .catch(function (e) { dire(e.message); b.disabled = false; });
        });
        zone.appendChild(p); zone.appendChild(b);
      }).catch(function (e) { dire(e.message); });
    }
  });
  document.addEventListener('click', function (ev) {
    var b = ev.target.closest('[data-wab127-ranger],[data-wab127-proposer],[data-wab127-transcrire]');
    if (!b) return;
    if (b.hasAttribute('data-wab127-ranger')) {
      b.disabled = true;
      poster('ranger', { id: b.getAttribute('data-id') }).then(function (j) { dire(j.message); }).catch(function (e) { dire(e.message); b.disabled = false; });
    } else if (b.hasAttribute('data-wab127-proposer')) {
      var f = b.closest('form'); b.disabled = true; dire('Proposition en cours…');
      poster('proposer', { contact: f.getAttribute('data-contact') }).then(function (j) { f.querySelector('textarea[name=texte]').value = j.texte; dire(j.message); })
        .catch(function (e) { dire(e.message); }).then(function () { b.disabled = false; });
    } else {
      var id = b.getAttribute('data-id'); b.disabled = true; b.textContent = 'Transcription…';
      fetch(API + 'media?' + new URLSearchParams({ id: id }), { credentials: 'same-origin', cache: 'no-store' })
        .then(function (r) { if (!r.ok) throw new Error('Vocal illisible.'); return r.arrayBuffer(); })
        .then(versWav)
        .then(function (wav) {
          return fetch(API + 'transcrire?' + new URLSearchParams({ id: id }), { method: 'POST', credentials: 'same-origin', cache: 'no-store',
            headers: { 'Content-Type': 'audio/wav', 'X-CSRF-Token': csrf }, body: wav });
        })
        .then(function (r) { return r.json().then(function (j) { if (!r.ok) throw new Error(j.message || 'Transcription impossible.'); return j; }); })
        .then(function () { window.location.reload(); })
        .catch(function (e) { dire(e.message); b.disabled = false; b.textContent = 'Transcrire sur ce poste'; });
    }
  });
})();
