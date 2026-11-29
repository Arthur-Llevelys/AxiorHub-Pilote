/* AxiorHub 5.6.113 (lot 8.5) — schéma d'une note : Excalidraw embarqué (agent/static/excalidraw56103.js, chargé à la demande, polices
   locales), dans un cadre servi par sa propre route (/notes56113/schema) avec sa propre politique de sécurité : la page Aujourd'hui garde
   la sienne (img-src 'self'). « Enregistrer dans la note » envoie la scène (JSON Excalidraw) et son image PNG comme pièces de la note
   (m56113/notes/schema, jeton CSRF, clé d'idempotence) ; la fenêtre parente est prévenue par postMessage (même origine seulement).
   Aucun contenu externe intégré (validateEmbeddable : refus), aucune requête hors d'AxiorHub. Tout texte par textContent. */
(function () {
  'use strict';
  var doc = document, racine = window;
  var source = doc.querySelector('script[data-n113-schema]');
  if (!source) return;
  var cfg;
  try { cfg = JSON.parse(source.textContent || '{}'); } catch (e) { return; }
  var M = cfg.messages || {};
  function T(k, v) { var s = M['n113.' + k]; if (s === undefined || s === null) s = k; return v ? String(s).replace(/\{(\w+)\}/g, function (x, n) { return v[n] !== undefined ? v[n] : x; }) : String(s); }
  var csrf = (doc.querySelector('meta[name="axiorhub-csrf"]') || {}).content || '';
  var etat = doc.getElementById('n113-schema-etat'), scene = doc.getElementById('n113-schema-scene');
  var enreg = doc.getElementById('n113-schema-enregistrer'), fermer = doc.getElementById('n113-schema-fermer');
  var mod = null, api = null, envoi = false;
  function dire(t, erreur) { etat.textContent = t || ''; if (erreur) etat.setAttribute('data-erreur', '1'); else etat.removeAttribute('data-erreur'); }
  function cle() {
    var t = new Uint8Array(16); racine.crypto.getRandomValues(t);
    return 'n113-' + Array.prototype.map.call(t, function (o) { return ('0' + o.toString(16)).slice(-2); }).join('');
  }
  function lire(r) { return r.json().catch(function () { return {}; }).then(function (d) { if (!r.ok || d.error) throw new Error(d.message || ('HTTP ' + r.status)); return d; }); }
  function prevenir(type, donnees) { if (racine.parent && racine.parent !== racine) racine.parent.postMessage(Object.assign({ type: type }, donnees || {}), racine.location.origin); }
  function enDataUrl(blob) { return new Promise(function (ok, ko) { var r = new FileReader(); r.onload = function () { ok(r.result); }; r.onerror = function () { ko(r.error); }; r.readAsDataURL(blob); }); }
  function sombre() { return !!(racine.matchMedia && racine.matchMedia('(prefers-color-scheme: dark)').matches); }

  function charger() {
    racine.EXCALIDRAW_ASSET_PATH = new URL(cfg.ressources, racine.location.href).href;     /* polices : dossier local seulement */
    var initiale = cfg.scene_url ? racine.fetch(cfg.scene_url, { credentials: 'same-origin', cache: 'no-store' }).then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); })
                                 : Promise.resolve(null);
    return Promise.all([import(cfg.module), initiale]).then(function (r) {
      mod = r[0];
      var donnees = r[1] || {}, fichiers = donnees.files || {};
      mod.monter(scene, {
        initialData: { elements: mod.restoreElements(donnees.elements || [], null), files: fichiers, scrollToContent: true,
                       appState: { viewBackgroundColor: (donnees.appState || {}).viewBackgroundColor || '#ffffff' } },
        excalidrawAPI: function (a) { api = a; },
        langCode: cfg.langue || 'fr-FR',
        theme: sombre() ? 'dark' : 'light',
        name: T('schema.titre'),
        validateEmbeddable: function () { return false; },
        UIOptions: { canvasActions: { loadScene: false, saveToActiveFile: false, export: false, toggleTheme: null, saveAsImage: false } }
      });
      dire(cfg.scene_url ? '' : T('schema.vide'));
      enreg.disabled = false;
      prevenir('n113-schema:pret');
    }).catch(function (e) { dire(T('schema.indisponible') + ' ' + e.message, true); });
  }

  function enregistrer() {
    if (!api || envoi) return;
    var elements = api.getSceneElements();
    if (!elements.length) { dire(T('schema.vide'), true); return; }
    envoi = true; enreg.disabled = true; dire(T('schema.envoi'));
    var fichiersTous = api.getFiles(), utiles = {};
    elements.forEach(function (e) { if (e.type === 'image' && e.fileId && fichiersTous[e.fileId]) utiles[e.fileId] = fichiersTous[e.fileId]; });
    var etatApp = { viewBackgroundColor: api.getAppState().viewBackgroundColor };
    var json = JSON.stringify({ type: 'excalidraw', version: 2, source: 'axiorhub', elements: elements, appState: etatApp, files: utiles });
    mod.exportToBlob({ elements: elements, appState: Object.assign({ exportBackground: true }, etatApp), files: utiles, mimeType: 'image/png' }).then(enDataUrl).then(function (png) {
      var octets = new TextEncoder().encode(json), bin = '';
      for (var i = 0; i < octets.length; i += 0x8000) bin += String.fromCharCode.apply(null, octets.subarray(i, i + 0x8000));
      var scene64 = 'data:application/vnd.excalidraw+json;base64,' + racine.btoa(bin);
      return racine.fetch(cfg.api + 'schema', { method: 'POST', credentials: 'same-origin', cache: 'no-store',
        headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf },
        body: JSON.stringify({ id: cfg.note, scene: scene64, png: png, remplace: cfg.piece || '', nom: T('schema.nom'), cle: cle() }) }).then(lire);
    }).then(function (r) {
      cfg.piece = r.piece;
      dire(T('schema.enregistre'));
      prevenir('n113-schema:enregistre', { note: cfg.note, piece: r.piece, pieces: r.pieces });
    }, function (e) { dire(e.message, true); }).then(function () { envoi = false; enreg.disabled = false; });
  }
  enreg.addEventListener('click', enregistrer);
  fermer.addEventListener('click', function () { prevenir('n113-schema:fermer'); });
  doc.addEventListener('keydown', function (ev) { if (ev.key === 'Escape' && !scene.contains(doc.activeElement)) prevenir('n113-schema:fermer'); });
  charger();
})();
