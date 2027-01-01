/* 5.6.135 : TinyASR (WebAssembly) dans un travailleur de la page. Reçoit {id, base, langue, mots, son: Float32Array 16 kHz mono}, rend {id, texte} ou {id, erreur}.
   Aucun réseau hors des fichiers du moteur, servis par AxiorHub ; ni son ni texte gardés. */
'use strict';
var moteur = null;
function charger(base) {
  function brut(nom) { return fetch(base + nom).then(function (r) { if (!r.ok) throw new Error('fichier'); return r; }); }
  function ouvert(nom) { return brut(nom).then(function (r) { return new Response(r.body.pipeThrough(new DecompressionStream('gzip'))).arrayBuffer(); }); }
  function module(nom) { return brut(nom).then(function (r) { return r.arrayBuffer(); }).then(function (b) { return WebAssembly.compile(b); }); }
  var wasm = module('tinyasr-relaxed.wasm').catch(function (e) { if (e instanceof WebAssembly.CompileError) return module('tinyasr.wasm'); throw e; });   // Safari : variante compatible
  return Promise.all([wasm, ouvert('fr-de.tzf.bin'), ouvert('silero_vad.onnx.bin')]).then(function (x) {
    return WebAssembly.instantiate(x[0], { env: { now: function () { return performance.now() / 1000; } } }).then(function (i) {
      var f = i.exports, err = f.tinyasr_alloc(512);
      var m = {
        f: f, err: err,
        poser: function (octets) { var p = f.tinyasr_alloc(octets.length); new Uint8Array(f.memory.buffer).set(octets, p); return p; },
        texte: function (s) { return m.poser(new TextEncoder().encode(s + '\0')); },
        lire: function (p) { if (!p) return null; var v = new Uint8Array(f.memory.buffer), z = v.indexOf(0, p); return new TextDecoder().decode(v.slice(p, z)); }
      };
      var a = new Uint8Array(x[1]), v = new Uint8Array(x[2]), pa = m.poser(a), pv = m.poser(v);
      m.modele = f.tinyasr_load(pa, a.length, pv, v.length, err, 512);
      f.tinyasr_dealloc(pa, a.length); f.tinyasr_dealloc(pv, v.length);
      if (!m.modele) throw new Error(m.lire(err));
      return m;
    });
  });
}
function transcrire(m, d) {
  var f = m.f, langue = m.texte(d.langue), fichier = f.tinyasr_file_new(m.modele, langue, 4, m.err, 512), sortie = [], r;
  f.tinyasr_dealloc(langue, d.langue.length + 1);
  if (!fichier) throw new Error(m.lire(m.err));
  function vider() { while ((r = f.tinyasr_file_next(fichier))) JSON.parse(m.lire(r)).forEach(function (w) { sortie.push(w.text); }); }
  try {
    if (d.mots) f.tinyasr_file_set_context(fichier, m.texte(d.mots), 0, 0, 3);   // 3 : poids mesuré (la valeur d'origine, 1,5, aide moins ; aucun nom étranger inséré)
    for (var i = 0; i < d.son.length; i += 16000) {
      var bout = d.son.subarray(i, i + 16000), p = f.tinyasr_alloc(bout.length * 4);
      new Float32Array(f.memory.buffer, p, bout.length).set(bout);
      f.tinyasr_file_push(fichier, p, bout.length); f.tinyasr_dealloc(p, bout.length * 4);
      vider();
    }
    f.tinyasr_file_finish(fichier); vider();
  } finally { f.tinyasr_file_free(fichier); }
  return sortie.join(' ');
}
self.onmessage = function (ev) {
  var d = ev.data;
  moteur = moteur || charger(d.base);
  moteur.then(function (m) { return d.son ? transcrire(m, d) : ''; }).then(function (texte) { self.postMessage({ id: d.id, texte: texte }); }, function (e) {
    moteur = null;
    self.postMessage({ id: d.id, erreur: String(e && e.message || e).slice(0, 200) });
  });
};
