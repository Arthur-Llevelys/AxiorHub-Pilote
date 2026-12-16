/* AxiorHub 5.6.122 (lot « Ma voix ») : Paramètres › Voix › « Ma voix (voix clonée) ».
   Enregistrement de l'extrait au micro (MediaRecorder), contrôle de la durée (10 à 30 s) et du niveau, conversion en WAV PCM 16 bits mono
   24 000 Hz (seul format accepté par le serveur), réécoute, dépôt avec l'accord coché ; essai, activation, envoi et suppression.
   Aucun fichier ne peut être choisi : seule la voix enregistrée ici est acceptée. Textes posés par textContent ; aucune ressource externe. */
(() => {
  'use strict';
  const zone = document.querySelector('[data-v122-ma-voix]');
  if (!zone) return;
  const meta = name => document.querySelector('meta[name="' + name + '"]')?.content || '';
  const base = meta('axiorhub-prefix') + '/api440/m5689/voix/ma-voix/';
  const $ = sel => zone.querySelector(sel);
  const statut = $('[data-v122-statut]'), etat = $('[data-v122-etat]');
  const dire = (el, texte) => { if (el) el.textContent = texte; };
  const DUREE_MIN = Number(zone.dataset.v122DureeMin || 10), DUREE_MAX = Number(zone.dataset.v122DureeMax || 30);
  const TAUX = Number(zone.dataset.v122Taux || 24000);
  let lecteur = null;

  async function appel(route, corps, attendu) {
    const init = corps === undefined ? {credentials: 'same-origin'} : {method: 'POST', credentials: 'same-origin',
      headers: {'Content-Type': 'application/json', 'X-CSRF-Token': meta('axiorhub-csrf')}, body: JSON.stringify(corps)};
    const r = await fetch(base + route, init);
    if (!r.ok) {
      const v = await r.json().catch(() => ({}));
      throw new Error(v.message || v.error || 'HTTP ' + r.status);
    }
    return attendu === 'son' ? r.blob() : r.json();
  }
  function ecouter(blob) {
    if (lecteur) { lecteur.pause(); URL.revokeObjectURL(lecteur.src); }
    lecteur = new Audio(URL.createObjectURL(blob));
    return lecteur.play();
  }
  function occupe(bouton, oui) { if (bouton) { bouton.disabled = oui; bouton.setAttribute('aria-busy', oui ? 'true' : 'false'); } }

  /* ---------------------------------------------------------------- voix déjà enregistrée */
  $('[data-v122-tester]')?.addEventListener('click', async ev => {
    const b = ev.currentTarget; occupe(b, true);
    dire(statut, 'Synthèse avec votre voix en cours (plusieurs secondes sans carte graphique)…');
    try { await ecouter(await appel('tester', {}, 'son')); dire(statut, 'Voici votre voix.'); }
    catch (e) { dire(statut, 'Essai impossible : ' + e.message); }
    finally { occupe(b, false); }
  });
  $('[data-v122-reecouter-extrait]')?.addEventListener('click', async ev => {
    const b = ev.currentTarget; occupe(b, true);
    try { await ecouter(await appel('extrait', undefined, 'son')); dire(statut, 'Lecture de votre extrait.'); }
    catch (e) { dire(statut, 'Lecture impossible : ' + e.message); }
    finally { occupe(b, false); }
  });
  $('[data-v122-envoyer]')?.addEventListener('click', async ev => {
    const b = ev.currentTarget; occupe(b, true);
    try { const v = await appel('envoyer', {}); dire(statut, v.message || ''); location.reload(); }
    catch (e) { dire(statut, 'Envoi impossible : ' + e.message); occupe(b, false); }
  });
  $('[data-v122-activer]')?.addEventListener('change', async ev => {
    const c = ev.currentTarget, voulu = c.checked; c.disabled = true;
    try { const v = await appel('activer', {actif: voulu}); dire(statut, v.message || ''); }
    catch (e) { c.checked = !voulu; dire(statut, 'Réglage non enregistré : ' + e.message); }
    finally { c.disabled = false; }
  });
  zone.querySelectorAll('[data-v122-supprimer]').forEach(b => b.addEventListener('click', async () => {
    if (!window.confirm(b.dataset.confirm || 'Supprimer votre voix ?')) return;
    occupe(b, true);
    try { const v = await appel('supprimer', {}); dire(statut, v.message || ''); setTimeout(() => location.reload(), 2500); }
    catch (e) { dire(statut, 'Suppression impossible : ' + e.message); occupe(b, false); }
  }));
  $('[data-v122-verifier]')?.addEventListener('click', async ev => {
    const b = ev.currentTarget; occupe(b, true);
    try { const v = await appel('serveur'); dire(statut, v.message || ''); }
    catch (e) { dire(statut, 'Vérification impossible : ' + e.message); }
    finally { occupe(b, false); }
  });
  const bloc = $('[data-v122-enregistrement]');
  $('[data-v122-remplacer]')?.addEventListener('click', () => { if (bloc) { bloc.hidden = false; bloc.querySelector('[data-v122-accord]')?.focus(); } });
  if (!bloc) return;

  /* ---------------------------------------------------------------- enregistrement au micro */
  const accord = bloc.querySelector('[data-v122-accord]'), commencer = bloc.querySelector('[data-v122-commencer]');
  const arreter = bloc.querySelector('[data-v122-arreter]'), reecouter = bloc.querySelector('[data-v122-reecouter]');
  const garder = bloc.querySelector('[data-v122-garder]'), niveau = bloc.querySelector('[data-v122-niveau]');
  const duree = bloc.querySelector('[data-v122-duree]');
  let flux = null, contexte = null, enregistreur = null, morceaux = [], debut = 0, minuteur = 0, image = 0, wav = null;

  accord?.addEventListener('change', () => { if (commencer) commencer.disabled = !accord.checked || !!enregistreur; if (garder) garder.disabled = !accord.checked; });
  const secondes = s => s.toLocaleString(document.documentElement.lang || 'fr', {maximumFractionDigits: 1}) + ' s';

  function liberer() {
    clearInterval(minuteur); cancelAnimationFrame(image);
    flux?.getTracks().forEach(t => t.stop()); flux = null;
    if (contexte) { contexte.close().catch(() => {}); contexte = null; }
    if (niveau) niveau.value = 0;
  }
  async function demarrer() {
    if (!accord?.checked) { dire(etat, 'Cochez d’abord la case d’accord.'); return; }
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') { dire(etat, 'Ce navigateur ne permet pas d’enregistrer le micro.'); return; }
    wav = null; if (garder) garder.hidden = true; if (reecouter) reecouter.hidden = true;
    try {
      flux = await navigator.mediaDevices.getUserMedia({audio: {channelCount: 1, echoCancellation: false, noiseSuppression: true, autoGainControl: false}});
    } catch (e) { dire(etat, 'Micro refusé ou absent : autorisez le micro pour cette page, puis recommencez.'); return; }
    contexte = new AudioContext();
    const analyseur = contexte.createAnalyser(); analyseur.fftSize = 2048;
    contexte.createMediaStreamSource(flux).connect(analyseur);
    const tampon = new Float32Array(analyseur.fftSize);
    const mesurer = () => {
      analyseur.getFloatTimeDomainData(tampon);
      let s = 0; for (let i = 0; i < tampon.length; i++) s += tampon[i] * tampon[i];
      const db = 10 * Math.log10(s / tampon.length + 1e-12);
      if (niveau) niveau.value = Math.max(0, Math.min(1, (db + 60) / 60));
      image = requestAnimationFrame(mesurer);
    };
    mesurer();
    morceaux = [];
    enregistreur = new MediaRecorder(flux);
    enregistreur.addEventListener('dataavailable', ev => { if (ev.data && ev.data.size) morceaux.push(ev.data); });
    enregistreur.addEventListener('stop', terminer);
    enregistreur.start(250);
    debut = performance.now();
    commencer.disabled = true; arreter.disabled = false;
    dire(etat, 'Enregistrement en cours : lisez le texte. Arrêt automatique à ' + DUREE_MAX + ' secondes.');
    minuteur = setInterval(() => {
      const s = (performance.now() - debut) / 1000;
      dire(duree, secondes(Math.min(s, DUREE_MAX)));
      if (s >= DUREE_MAX) stopper();
    }, 200);
  }
  function stopper() { if (enregistreur && enregistreur.state !== 'inactive') enregistreur.stop(); clearInterval(minuteur); arreter.disabled = true; }

  /* WAV PCM 16 bits mono au taux attendu (rééchantillonnage par OfflineAudioContext, mélange des canaux) */
  async function convertir(blob) {
    const ctx = new AudioContext();
    try {
      const source = await ctx.decodeAudioData(await blob.arrayBuffer());
      const longueur = Math.max(1, Math.round(Math.min(source.duration, DUREE_MAX + 0.5) * TAUX));
      const horsLigne = new OfflineAudioContext(1, longueur, TAUX);
      const lecture = horsLigne.createBufferSource(); lecture.buffer = source; lecture.connect(horsLigne.destination); lecture.start();
      return (await horsLigne.startRendering()).getChannelData(0);
    } finally { ctx.close().catch(() => {}); }
  }
  function mesures(pcm) {
    const fen = Math.floor(TAUX / 50); let actives = 0, total = 0, energie = 0, satures = 0;
    for (let i = 0; i + fen / 2 <= pcm.length; i += fen) {
      let s = 0; const fin = Math.min(pcm.length, i + fen);
      for (let j = i; j < fin; j++) { const x = pcm[j]; s += x * x; if (x >= 0.9978 || x <= -0.9978) satures++; }
      s /= (fin - i); total++;
      if (s > 0 && 10 * Math.log10(s) > -45) { actives++; energie += s; }
    }
    return {duree: pcm.length / TAUX, activite: total ? actives / total : 0, niveau: actives ? 10 * Math.log10(energie / actives) : -120,
      saturation: satures / Math.max(1, pcm.length)};
  }
  function encoder(pcm) {
    const vue = new DataView(new ArrayBuffer(44 + pcm.length * 2));
    const ecrire = (o, t) => { for (let i = 0; i < t.length; i++) vue.setUint8(o + i, t.charCodeAt(i)); };
    ecrire(0, 'RIFF'); vue.setUint32(4, 36 + pcm.length * 2, true); ecrire(8, 'WAVE'); ecrire(12, 'fmt ');
    vue.setUint32(16, 16, true); vue.setUint16(20, 1, true); vue.setUint16(22, 1, true); vue.setUint32(24, TAUX, true);
    vue.setUint32(28, TAUX * 2, true); vue.setUint16(32, 2, true); vue.setUint16(34, 16, true); ecrire(36, 'data');
    vue.setUint32(40, pcm.length * 2, true);
    for (let i = 0; i < pcm.length; i++) { const x = Math.max(-1, Math.min(1, pcm[i])); vue.setInt16(44 + i * 2, x < 0 ? x * 32768 : x * 32767, true); }
    return new Blob([vue.buffer], {type: 'audio/wav'});
  }
  async function terminer() {
    const type = enregistreur?.mimeType || '';
    enregistreur = null; liberer();
    if (commencer) commencer.disabled = !accord?.checked;
    try {
      const pcm = await convertir(new Blob(morceaux, type ? {type} : undefined));
      const m = mesures(pcm);
      dire(duree, secondes(m.duree));
      const refus = m.duree < DUREE_MIN ? 'Enregistrement trop court : 10 secondes au moins. Lisez le texte en entier.'
        : m.saturation > 0.005 ? 'Son saturé : éloignez-vous un peu du micro ou baissez son volume, puis recommencez.'
        : m.niveau < -38 ? 'Niveau trop faible : rapprochez-vous du micro ou parlez un peu plus fort, puis recommencez.'
        : m.activite < 0.35 ? 'On vous entend trop peu : lisez le texte d’un bout à l’autre, sans longue pause, puis recommencez.' : '';
      wav = refus ? null : encoder(pcm);
      if (reecouter) reecouter.hidden = false;
      reecouter.onclick = () => ecouter(encoder(pcm)).catch(() => {});
      if (garder) { garder.hidden = !wav; garder.disabled = !accord?.checked; }
      dire(etat, refus || 'Enregistrement réussi. Réécoutez-le, puis « Enregistrer ma voix » (ou recommencez).');
    } catch (e) {
      wav = null; dire(etat, 'Enregistrement illisible : recommencez depuis cette page (le micro de l’application seulement).');
    }
  }
  async function base64(blob) {
    const octets = new Uint8Array(await blob.arrayBuffer()); let texte = '';
    for (let i = 0; i < octets.length; i += 0x8000) texte += String.fromCharCode.apply(null, octets.subarray(i, i + 0x8000));
    return btoa(texte);
  }
  commencer?.addEventListener('click', demarrer);
  arreter?.addEventListener('click', stopper);
  garder?.addEventListener('click', async () => {
    if (!wav || !accord?.checked) { dire(etat, 'Cochez la case d’accord : seule votre propre voix peut être enregistrée.'); return; }
    occupe(garder, true); dire(etat, 'Enregistrement de votre voix…');
    try {
      const v = await appel('enregistrer', {accord: true, donnees: await base64(wav), version: Number(zone.dataset.v122Version || 0)});
      dire(etat, v.message || ''); setTimeout(() => location.reload(), 2500);
    } catch (e) { dire(etat, 'Voix non enregistrée : ' + e.message); occupe(garder, false); }
  });
  window.addEventListener('pagehide', () => { if (enregistreur && enregistreur.state !== 'inactive') enregistreur.stop(); liberer(); });
})();
