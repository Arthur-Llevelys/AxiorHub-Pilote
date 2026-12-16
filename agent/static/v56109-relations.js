/* AxiorHub 5.6.109 (lot G2) — relations du dossier. Les formulaires passent par le traitement commun (m5-form) ; ce script ne fait
   qu'une chose : quand le reçu du serveur contient un fichier rendu une seule fois (paquet de partage avec le client, pièce vérifiée
   d'un kit d'audience), il le propose au téléchargement sur ce poste. Aucun HTML venant du serveur n'est injecté ; aucune requête. */
(function () {
  'use strict';
  function telecharger(d) {
    if (!d || typeof d.base64 !== 'string' || typeof d.filename !== 'string') return;
    var octets = Uint8Array.from(atob(d.base64), function (c) { return c.charCodeAt(0); });
    var url = URL.createObjectURL(new Blob([octets], { type: d.mime || 'application/octet-stream' }));
    var a = document.createElement('a');
    a.href = url;
    a.download = d.filename.replace(/[\\/:*?"<>|]/g, '_');
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(function () { URL.revokeObjectURL(url); }, 2000);
  }
  /* 5.6.122 (HV7) : « Confirmer le partage » refusé tant que le contenu n'est pas vérifié : panneau « Vérifier avant remise », puis renvoi. */
  function controle122() {
    if (window.ax122Controle) return Promise.resolve(window.ax122Controle);
    return new Promise(function (ok, ko) {
      var s = document.createElement('script');
      s.src = ((document.querySelector('meta[name="axiorhub-prefix"]') || {}).content || '') + '/static/v56122-controle.js';
      s.onload = function () { ok(window.ax122Controle); }; s.onerror = ko; document.head.appendChild(s);
    });
  }
  document.addEventListener('ax:refus', function (ev) {
    var form = ev.target, d = ev.detail || {};
    if (!form || !form.classList || !form.classList.contains('rl109-form')) return;
    if (!/^controle_envoi_(a_valider|a_revalider)$/.test(String(d.code || ''))) return;
    var m = /partage\/([^/]+)\/confirmer$/.exec(form.getAttribute('data-api') || '');
    if (!m) return;
    var hote = form.nextElementSibling && form.nextElementSibling.hasAttribute('data-ce122-hote') ? form.nextElementSibling : null;
    if (!hote) { hote = document.createElement('div'); hote.setAttribute('data-ce122-hote', ''); form.after(hote); }
    controle122().then(function (c) { c.ouvrir(hote, { partage: m[1] }, function () { hote.replaceChildren(); form.requestSubmit(); }); });
  });
  document.addEventListener('ax:recu', function (ev) {
    var form = ev.target;
    if (!form || !form.classList || !form.classList.contains('rl109-form')) return;
    var res = ev.detail || {};
    if (res.download) telecharger(res.download);
    var phrase = form.querySelector('input[name="phrase"]');
    if (phrase) phrase.value = '';               /* la phrase secrète ne reste pas dans la page */
  });
})();
