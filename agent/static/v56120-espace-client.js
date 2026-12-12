/* AxiorHub 5.6.120 (lot EC) — espace client. Aucun HTML venant du serveur n'est injecté (textContent / value seulement), aucune
   requête vers une autre adresse.
   Pages du client : confirmation avant un accord ; enregistrement d'un message vocal dans le navigateur, converti en WAV 16 kHz mono
   (le serveur du cabinet le transcrit, aucun service extérieur) puis placé dans le champ fichier du formulaire ; sans micro, le choix
   d'un fichier WAV reste possible.
   Fiche du dossier (cabinet) : lien d'activation rendu UNE fois par le serveur (« afficher le lien à transmettre ») montré dans un champ
   en lecture seule, avec « Copier ». */
(function () {
  'use strict';

  /* ---------------------------------------------------------------- confirmation (accord : ce n'est pas une signature) */
  document.addEventListener('submit', function (ev) {
    var form = ev.target;
    if (!form || !form.getAttribute) return;
    var message = form.getAttribute('data-ec120-confirmer');
    if (message && !window.confirm(message)) ev.preventDefault();
  });

  /* ---------------------------------------------------------------- message vocal → WAV 16 kHz mono */
  function wav(echantillons, frequence) {
    var tampon = new ArrayBuffer(44 + echantillons.length * 2), v = new DataView(tampon), i;
    function ecrire(pos, texte) { for (var k = 0; k < texte.length; k++) v.setUint8(pos + k, texte.charCodeAt(k)); }
    ecrire(0, 'RIFF'); v.setUint32(4, 36 + echantillons.length * 2, true); ecrire(8, 'WAVE'); ecrire(12, 'fmt ');
    v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true); v.setUint32(24, frequence, true);
    v.setUint32(28, frequence * 2, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true); ecrire(36, 'data');
    v.setUint32(40, echantillons.length * 2, true);
    for (i = 0; i < echantillons.length; i++) {
      var s = Math.max(-1, Math.min(1, echantillons[i]));
      v.setInt16(44 + i * 2, s < 0 ? s * 0x8000 : s * 0x7fff, true);
    }
    return new Blob([tampon], { type: 'audio/wav' });
  }

  function convertir(blob) {
    var Ctx = window.AudioContext || window.webkitAudioContext, Off = window.OfflineAudioContext || window.webkitOfflineAudioContext;
    if (!Ctx || !Off) return Promise.reject(new Error('conversion'));
    return blob.arrayBuffer().then(function (octets) {
      var ctx = new Ctx();
      return new Promise(function (ok, ko) { ctx.decodeAudioData(octets, ok, ko); }).then(function (audio) {
        try { ctx.close(); } catch (e) { /* rien */ }
        var duree = Math.min(audio.duration, 180), hors = new Off(1, Math.max(1, Math.ceil(duree * 16000)), 16000);
        var source = hors.createBufferSource();
        source.buffer = audio; source.connect(hors.destination); source.start(0);
        return hors.startRendering();
      });
    }).then(function (rendu) { return wav(rendu.getChannelData(0), 16000); });
  }

  Array.prototype.forEach.call(document.querySelectorAll('[data-ec120-vocal]'), function (zone) {
    var bouton = zone.querySelector('[data-ec120-enregistrer]'), etat = zone.querySelector('[data-ec120-etat]');
    var form = zone.closest('form'), champ = form && form.querySelector('input[type=file][name=audio]');
    var enregistreur = null, flux = null, morceaux = [], minuterie = null, libelle = bouton ? bouton.textContent : '';
    function dire(t) { if (etat) etat.textContent = t; }
    if (!bouton || !champ) return;
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia || !window.MediaRecorder || typeof DataTransfer === 'undefined') {
      bouton.hidden = true;
      return;
    }
    function arreter() { if (enregistreur && enregistreur.state === 'recording') enregistreur.stop(); }
    bouton.addEventListener('click', function () {
      if (enregistreur && enregistreur.state === 'recording') { arreter(); return; }
      navigator.mediaDevices.getUserMedia({ audio: true }).then(function (s) {
        flux = s; morceaux = [];
        enregistreur = new MediaRecorder(s);
        enregistreur.ondataavailable = function (e) { if (e.data && e.data.size) morceaux.push(e.data); };
        enregistreur.onstop = function () {
          clearTimeout(minuterie);
          flux.getTracks().forEach(function (t) { t.stop(); });
          bouton.textContent = libelle; bouton.setAttribute('aria-pressed', 'false');
          dire('Préparation de l’enregistrement…');
          convertir(new Blob(morceaux, { type: enregistreur.mimeType || 'audio/webm' })).then(function (fichier) {
            var dt = new DataTransfer();
            dt.items.add(new File([fichier], 'message.wav', { type: 'audio/wav' }));
            champ.files = dt.files;
            dire('Enregistrement prêt : vérifiez puis envoyez.');
          }).catch(function () { dire('Enregistrement impossible sur ce navigateur : choisissez un fichier WAV.'); });
        };
        enregistreur.start();
        bouton.textContent = 'Arrêter l’enregistrement'; bouton.setAttribute('aria-pressed', 'true');
        dire('Enregistrement en cours (3 minutes au plus)…');
        minuterie = setTimeout(arreter, 180000);
      }).catch(function () { dire('Micro refusé ou indisponible : choisissez un fichier WAV.'); });
    });
  });

  /* ---------------------------------------------------------------- fiche du dossier : lien d'activation rendu une fois */
  document.addEventListener('ax:recu', function (ev) {
    var form = ev.target, res = ev.detail || {};
    if (!form || !form.classList || !form.classList.contains('ec120-cform') || typeof res.lien_unique !== 'string') return;
    var bloc = document.createElement('div'), champ = document.createElement('input'), copier = document.createElement('button'), note = document.createElement('p');
    bloc.className = 'ec120-relire';
    note.textContent = 'Lien d’activation (affiché une seule fois) : transmettez-le par un canal sûr.';
    champ.type = 'text'; champ.readOnly = true; champ.value = res.lien_unique; champ.setAttribute('aria-label', 'Lien d’activation');
    copier.type = 'button'; copier.className = 'ax-btn ghost'; copier.textContent = 'Copier';
    copier.addEventListener('click', function () {
      champ.select();
      if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(champ.value).catch(function () { /* sélection faite */ });
    });
    bloc.appendChild(note); bloc.appendChild(champ); bloc.appendChild(copier);
    form.parentNode.insertBefore(bloc, form.nextSibling);
    var bouton = form.querySelector('button[type=submit]');
    if (bouton) bouton.disabled = true;
  });
})();
