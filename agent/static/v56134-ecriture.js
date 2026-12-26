/* 5.6.134 (J134-25) : la réponse s'affiche pendant que l'IA l'écrit. Tout élément « data-ecriture134 » (travail:<n> ou fil:<id>) est tenu à jour ; le texte montré n'est pas encore
   contrôlé, l'écran le dit, et la réponse contrôlée le remplace. Rien n'est gardé dans le navigateur. */
(function () {
  'use strict';
  if (window.axiorhubEcriture134) return;
  var prefix = (document.querySelector('meta[name="axiorhub-prefix"]') || {}).content || (document.currentScript ? document.currentScript.getAttribute('src').split('/static/')[0] : '');
  var textes = {}, finis = {}, occupe = false;
  function poser(zone, texte) {
    var pre = zone.querySelector('pre');
    if (!pre) {
      zone.replaceChildren();
      var note = document.createElement('p'); note.className = 'v134-ecriture-note'; note.setAttribute('role', 'status');
      note.textContent = 'L’IA écrit sa réponse. Le texte sera contrôlé quand elle aura fini.';
      pre = document.createElement('pre'); pre.setAttribute('translate', 'no');
      zone.append(note, pre);
    }
    if (pre.textContent === texte) return;
    var defile = zone.closest('[data-c111-centre], .c111-centre, .ws-ai-body') || document.scrollingElement;
    var enBas = defile && defile.scrollHeight - defile.scrollTop - defile.clientHeight < 80;      // qui relit plus haut n'est pas ramené en bas
    pre.textContent = texte;
    zone.hidden = false;
    if (enBas) defile.scrollTop = defile.scrollHeight;
  }
  function zones() { return Array.prototype.slice.call(document.querySelectorAll('[data-ecriture134]')); }
  function tour() {
    if (occupe || document.hidden) return;
    var vues = zones(), cles = {};
    vues.forEach(function (z) { var k = z.dataset.ecriture134; if (textes[k]) poser(z, textes[k]); if (!finis[k]) cles[k] = 1; });
    var liste = Object.keys(cles).slice(0, 3);
    if (!liste.length) return;
    occupe = true;
    Promise.all(liste.map(function (k) {
      var i = k.indexOf(':');
      return fetch(prefix + '/api440/m56109/historique/ecriture?' + k.slice(0, i) + '=' + encodeURIComponent(k.slice(i + 1)), { credentials: 'same-origin', headers: { Accept: 'application/json' } })
        .then(function (r) { if (!r.ok) throw new Error('refus'); return r.json(); })
        .then(function (d) {
          if (d.texte) { textes[k] = d.texte; zones().forEach(function (z) { if (z.dataset.ecriture134 === k) poser(z, d.texte); }); }
          if (d.etat === 'done' || d.etat === 'error') {
            finis[k] = 1; delete textes[k];
            document.dispatchEvent(new CustomEvent('axiorhub:ecriture-finie', { detail: { cle: k } }));
          }
        }).catch(function () { finis[k] = 1; });      // sans accès ou hors ligne : le suivi ordinaire de la page prend le relais
    })).then(function () { occupe = false; });
  }
  window.axiorhubEcriture134 = { reprendre: function (k) { delete finis[k]; delete textes[k]; } };
  setInterval(tour, 700);
})();
