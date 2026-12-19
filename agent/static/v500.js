/* AxiorHub 5.0.0 — fonctions métier. Aucun HTML venant du serveur n'est injecté : tout passe par textContent. */
(function () {
  'use strict';
  var meta = function (n) { return (document.querySelector('meta[name="' + n + '"]') || {}).content || ''; };
  var prefix = meta('axiorhub-prefix'), csrf = meta('axiorhub-csrf');
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };
  function toast(message, bad) {
    var box = $('#ax-toast'); if (!box) return;
    var t = document.createElement('div'); t.className = 'ax-toast' + (bad ? ' bad' : ''); t.textContent = message;
    box.appendChild(t); setTimeout(function () { t.remove(); }, bad ? 10000 : 5000);
  }
  function call(name, body) {
    var opts = body === undefined ? { credentials: 'same-origin' } : {
      method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }, body: JSON.stringify(body)
    };
    return fetch(prefix + '/api440/' + name, opts).then(function (r) {
      return r.json().catch(function () { return { error: 'reponse_invalide', message: 'Réponse inattendue du serveur.' }; }).then(function (d) {
        if (r.ok === false && !(d && d.error)) { d = { error: 'http_' + r.status, message: 'Le serveur a refusé la demande : rien n’a été enregistré.' }; }   // 5.6.89 (FM02) : une erreur HTTP n'est jamais un succès
        return d;
      });
    }).then(function (d) {
      if (d && d.error) { var e = new Error(d.message || d.error); e.code = d.error; e.champ = d.field || d.champ || ''; throw e; }
      return d;
    });
  }
  function busy(btn, on) { if (btn) { btn.disabled = on; btn.setAttribute('aria-busy', on ? 'true' : 'false'); } }

  function collect(form) {
    var data = window.ax89Form ? window.ax89Form.collect(form) : {};    // 5.6.89 : FormAdapter commun (case décochée, radio, liste, composants Carbon)
    if (!window.ax89Form) $$('input,select,textarea', form).forEach(function (f) {
      if (!f.name || f.type === 'file' || f.closest('.m5-party-row')) return;
      if (f.type === 'checkbox') { data[f.name] = f.checked; return; }
      if (f.type === 'radio' && !f.checked) return;
      data[f.name] = f.value;
    });
    if (form.getAttribute('data-collect') === 'parties') {
      data.parties = $$('.m5-party-row', form).map(function (row) {
        return { name: $('[name=name]', row).value.trim(), role: $('[name=role]', row).value, email: $('[name=email]', row).value.trim() };
      }).filter(function (p) { return p.name; });
    }
    return data;
  }

  document.addEventListener('submit', function (ev) {
    var form = ev.target.closest && ev.target.closest('form.m5-form[data-api]');   // 5.6.24 (F37) : un formulaire GET natif (sélecteur de dossier) n'est plus détourné
    if (!form || !form.getAttribute('data-api')) return;
    ev.preventDefault();
    var adapte = window.ax89Form;
    if (adapte && form.getAttribute('data-ui89-envoi') === '1') return;   // 5.6.89 (FM02) : double clic ou Entrée répétée : un seul envoi
    var conf = form.getAttribute('data-confirm');
    if (conf && !form.__hv7Revu && !window.confirm(conf)) return;   // 5.6.122 (HV7) : renvoi après « Vérifier avant remise » : déjà confirmé
    form.__hv7Revu = false;
    if (adapte && !adapte.avant(form)) return;
    var data = collect(form), btn = ev.submitter || $('button[type=submit]', form);
    var extra = btn && btn.getAttribute('data-extra');
    if (extra) { var kv = extra.split('='); data[kv[0]] = kv.slice(1).join('='); }
    var api = (btn && btn.getAttribute('data-api')) || form.getAttribute('data-api');   // 5.6.96 : un bouton peut viser sa propre route (« Tester la connexion »)
    busy(btn, true);
    (adapte ? adapte.fichiers(form, data) : Promise.resolve(data)).then(function (payload) { return call(api, payload); }).then(function (res) {
      var target = form.getAttribute('data-result');
      if (target && $(target) && typeof res.text === 'string') {
        $(target).value = res.text;
        (res.warnings || []).forEach(function (w) { toast(w, true); });
        toast(res.noreload && typeof res.message === 'string' ? res.message : 'Projet établi : relisez-le, corrigez-le puis enregistrez-le.');   // 5.6.40 : aperçu
      } else {
        toast(res && typeof res.message === 'string' ? res.message : 'Enregistré.');
        // 5.6.100 (lot E) : reçu du serveur, sans erreur — la fenêtre d'Aujourd'hui ne marque « enregistré » que sur ce reçu
        try { form.dispatchEvent(new CustomEvent('ax:recu', { bubbles: true, detail: res })); } catch (e) { /* navigateur ancien : rien de marqué */ }
      }
      var card = form.closest('.q51-item');
      if (card && window.ax82CardDone && !(res && res.goto) && window.ax82CardDone(card, res)) return;   // 5.6.82 : la carte se met à jour sur place
      if (form.hasAttribute('data-reload') && !(res && res.noreload)) {   // 5.6.40 : aperçu de la bibliothèque, saisies conservées
        var go = res && res.id && form.getAttribute('data-api') === 'm500/conflicts/check' ? '?id=' + encodeURIComponent(res.id) : '';
        if (res && typeof res.goto === 'string' && /^\?[\w=&%.-]*$/.test(res.goto)) { go = res.goto; }   // 5.6.36 : page de l'élément créé (même page)
        setTimeout(function () { if (go) { location.href = location.pathname + go; } else { location.reload(); } }, 500);
      } else if (res && !res.noreload && typeof res.goto === 'string' && /^\?[\w=&%.-]*$/.test(res.goto)) {
        // 5.6.56 (audit 5.6.55, N09) : contrat commun — un objet créé dont le serveur donne la page validée (même page) est ouvert,
        // même sur un formulaire sans data-reload.
        var dest = res.goto;
        setTimeout(function () { location.href = location.pathname + dest; }, 500);
      }
    }).catch(function (e) {
      toast(e.message, true); if (adapte) adapte.erreur(form, e);
      try { form.dispatchEvent(new CustomEvent('ax:refus', { bubbles: true, detail: { code: e.code || '', message: e.message } })); } catch (x) { /* navigateur ancien */ }   // 5.6.122 (HV7)
    }).then(function () { busy(btn, false); if (adapte) adapte.apres(form); });
  });

  /* 5.6.122 (HV7, suite) : un formulaire porteur de « data-hv7 » (source du contrôle, « @champ » = valeur du champ) dont l'envoi est retenu
     ouvre « Vérifier avant remise » sous lui ; après validation, il est renvoyé tel quel. */
  document.addEventListener('ax:refus', function (ev) {
    var form = ev.target, d = ev.detail || {};
    if (!form || !form.getAttribute || !form.getAttribute('data-hv7')) return;
    if (!/^controle_envoi_(a_valider|a_revalider)$/.test(String(d.code || ''))) return;
    var source;
    try { source = JSON.parse(form.getAttribute('data-hv7')); } catch (x) { return; }
    var remplir = function (v) {
      if (typeof v === 'string' && v.charAt(0) === '@') { var c = form.querySelector('[name="' + v.slice(1).replace(/"/g, '') + '"]'); return c ? c.value : ''; }
      if (v && typeof v === 'object') { var o = {}; Object.keys(v).forEach(function (k) { o[k] = remplir(v[k]); }); return o; }
      return v;
    };
    source = remplir(source);
    var hote = form.nextElementSibling && form.nextElementSibling.hasAttribute('data-ce122-hote') ? form.nextElementSibling : null;
    if (!hote) { hote = document.createElement('div'); hote.setAttribute('data-ce122-hote', ''); form.after(hote); }
    var charger = window.ax122Controle ? Promise.resolve(window.ax122Controle) : new Promise(function (ok, ko) {
      var s = document.createElement('script');
      s.src = ((document.querySelector('meta[name="axiorhub-prefix"]') || {}).content || '') + '/static/v56122-controle.js';
      s.onload = function () { ok(window.ax122Controle); }; s.onerror = ko; document.head.appendChild(s);
    });
    charger.then(function (c) { c.ouvrir(hote, source, function () { hote.replaceChildren(); form.__hv7Revu = true; form.requestSubmit(); }); });
  });

  document.addEventListener('click', function (ev) {
    var b = ev.target.closest && ev.target.closest('.m5-export');
    if (!b) return;
    ev.preventDefault(); busy(b, true);
    call(b.getAttribute('data-api')).then(function (res) {
      var d = res.download; if (!d) throw new Error('Rien à exporter.');
      var blob = d.base64 ? new Blob([Uint8Array.from(atob(d.base64), function (c) { return c.charCodeAt(0); })], { type: d.mime })   // 5.6.36 : fichiers Word
        : new Blob([d.text], { type: d.mime + ';charset=utf-8' });
      var url = URL.createObjectURL(blob);
      var a = document.createElement('a'); a.href = url; a.download = d.filename; document.body.appendChild(a); a.click(); a.remove();
      setTimeout(function () { URL.revokeObjectURL(url); }, 2000);
    }).catch(function (e) { toast(e.message, true); }).then(function () { busy(b, false); });
  });

  document.addEventListener('click', function (ev) {   // 5.6.126 (lot WR) : action simple en POST (installer ou retirer le complément Word)
    var b = ev.target.closest && ev.target.closest('.m5-post');
    if (!b) return;
    ev.preventDefault(); busy(b, true);
    var corps = {}; try { corps = JSON.parse(b.getAttribute('data-corps') || '{}'); } catch (x) { corps = {}; }   // 5.6.126 : corps optionnel (réponse en un clic)
    call(b.getAttribute('data-api'), corps).then(function (res) {
      toast(res.message || 'C’est fait.');
      setTimeout(function () { location.reload(); }, 1500);
    }).catch(function (e) { toast(e.message, true); busy(b, false); });
  });

  $$('.m5-file').forEach(function (inp) {
    inp.addEventListener('change', function () {
      var f = inp.files && inp.files[0]; if (!f) return;
      var target = $('[name=' + inp.getAttribute('data-target') + ']', inp.form);
      if (f.size > 2000000) { toast('Fichier trop volumineux (2 Mo maximum).', true); return; }
      var rd = new FileReader();
      rd.onload = function () { if (target) target.value = String(rd.result || ''); };
      rd.readAsText(f, 'utf-8');
    });
  });

  /* Dictée locale (même passerelle que l'éditeur de courriels) */
  $$('.m5-dictate').forEach(function (btn) {
    var recorder = null, stream = null, chunks = [], timer = null, label = btn.textContent;
    function stop() { if (recorder && recorder.state === 'recording') recorder.stop(); }
    btn.addEventListener('click', function () {
      if (recorder && recorder.state === 'recording') { stop(); return; }
      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia || !window.MediaRecorder) { toast('Micro indisponible : saisissez vos notes au clavier.', true); return; }
      (window.axiorhubMic ? window.axiorhubMic.stream('dictee', { audio: true }) : navigator.mediaDevices.getUserMedia({ audio: true })).then(function (s) {
        stream = s; chunks = [];
        var mime = ['audio/webm;codecs=opus', 'audio/ogg;codecs=opus', 'audio/mp4'].filter(function (x) { return MediaRecorder.isTypeSupported(x); })[0];
        if (!mime) throw new Error('Format audio non géré par ce navigateur.');
        recorder = new MediaRecorder(stream, { mimeType: mime, audioBitsPerSecond: 64000 });
        recorder.ondataavailable = function (e) { if (e.data && e.data.size) chunks.push(e.data); };
        recorder.onstop = function () {
          clearTimeout(timer); stream.getTracks().forEach(function (t) { t.stop(); });
          btn.textContent = label; btn.setAttribute('aria-pressed', 'false');
          toast('Transcription locale en cours…');
          fetch(prefix + '/dictation', { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': mime.split(';')[0], 'X-CSRF-Token': csrf }, body: new Blob(chunks, { type: mime }) })
            .then(function (r) { return r.json().then(function (j) { if (!r.ok || typeof j.text !== 'string') throw new Error('x'); return j.text; }); })
            .then(function (text) {
              var t = $(btn.getAttribute('data-target'));
              if (!text.trim()) { toast('Rien n’a été entendu.', true); return; }
              if (t) t.value = (t.value ? t.value.replace(/\s+$/, '') + '\n' : '') + text.trim();
            }).catch(function () { toast('Transcription locale non obtenue ; vos notes sont intactes.', true); });
        };
        recorder.start(1000); btn.textContent = '⏹ Arrêter'; btn.setAttribute('aria-pressed', 'true'); timer = setTimeout(stop, 120000);
      }).catch(function (e) { toast(e.message && e.message !== 'Permission denied' ? e.message : 'Micro non démarré : vérifiez l’autorisation du navigateur.', true); });
    });
  });

  /* Prescription : points de départ selon la règle, calcul sans enregistrer */
  var lf = $('#lim-form');
  if (lf) {
    var rules = {}; try { rules = JSON.parse(lf.getAttribute('data-rules') || '{}'); } catch (x) { rules = {}; }
    var rs = $('#lim-rule'), ev = $('#lim-event'), out = $('#lim-result');
    var url = new URLSearchParams(location.search).get('start_event');
    function fill() {
      while (ev.firstChild) ev.removeChild(ev.firstChild);
      (rules[rs.value] || []).forEach(function (s) {
        var o = document.createElement('option'); o.value = s.key; o.textContent = s.label; ev.appendChild(o);
      });
      if (url) { ev.value = url; url = null; }
    }
    rs.addEventListener('change', fill); fill();
    function add(tag, text, cls) { var n = document.createElement(tag); n.textContent = text; if (cls) n.className = cls; out.appendChild(n); return n; }
    var pv = $('#lim-preview');
    if (pv) pv.addEventListener('click', function () {
      var d = collect(lf);
      var q = new URLSearchParams({ rule: d.rule || '', start: d.start || '', start_event: d.start_event || '' });
      busy(pv, true);
      call('m500/limitation/preview?' + q.toString()).then(function (c) {
        while (out.firstChild) out.removeChild(out.firstChild);
        add('p', 'Dernier jour utile : ' + (c.due_label || c.due || '—')).classList.add('m5-strong');
        var ol = add('ol', '', 'm5-steps'); (c.steps || []).forEach(function (s) { var li = document.createElement('li'); li.textContent = s; ol.appendChild(li); });
        [['warnings', 'Attention', 'm5-warn'], ['to_confirm', 'Reste à confirmer', 'm5-confirm']].forEach(function (k) {
          if (c[k[0]] && c[k[0]].length) { var box = add('div', '', k[2]); var st = document.createElement('strong'); st.textContent = k[1]; box.appendChild(st);
            var ul = document.createElement('ul'); c[k[0]].forEach(function (s) { var li = document.createElement('li'); li.textContent = s; ul.appendChild(li); }); box.appendChild(ul); }
        });
        if (c.prudence) add('p', c.prudence, 'vf-note');
      }).catch(function (e) { while (out.firstChild) out.removeChild(out.firstChild); add('p', e.message, 'm5-warn'); }).then(function () { busy(pv, false); });
    });
  }
})();
