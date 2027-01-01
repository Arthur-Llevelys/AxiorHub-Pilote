/* 5.6.135 : temps restant estimé d'un travail de l'IA. Le serveur donne le temps passé et le temps restant ; l'écran compte entre deux nouvelles. Les nombres sont à part des mots
   (traduction), et rien n'est lu à voix haute à chaque seconde. */
(function () {
  'use strict';
  if (window.axiorhubDuree135) return;
  var etats = new WeakMap();
  function mot(texte, nombre) { var s = document.createElement(nombre ? 'b' : 'span'); if (nombre) s.setAttribute('translate', 'no'); s.textContent = texte; return s; }
  function horloge(s) { var h = Math.floor(s / 3600), m = Math.floor(s / 60) % 60, x = s % 60; return (h ? h + ':' + (m < 10 ? '0' : '') : '') + m + ':' + (x < 10 ? '0' : '') + x; }
  function minutes(s) { var m = Math.ceil(s / 60); return m < 60 ? m + ' min' : Math.floor(m / 60) + ' h ' + (m % 60 < 10 ? '0' : '') + m % 60; }
  function ecrire(zone) {
    var x = etats.get(zone);
    if (!x) return;
    var d = x.d, ecoule = Math.floor((Date.now() - x.t) / 1000), bouts;
    if (d.etat === 'attente') bouts = [[mot('En file d’attente : le travail n’a pas encore commencé.')]];
    else {
      var reste = d.reste === null ? null : d.reste - ecoule;
      bouts = [reste === null ? [mot('Durée habituelle encore inconnue')]
        : d.depasse || reste <= 0 ? [mot('Plus long que d’habitude : le travail continue')]
          : [mot(d.mesure ? 'Temps restant estimé :' : 'Temps restant, première estimation :'), reste < 60 ? mot('moins d’une minute') : mot('≈ ' + minutes(reste), true)],
      [mot('en cours depuis'), mot(horloge(d.passe + ecoule), true)]];
      if (d.etape) bouts.push([mot('étape'), mot(d.rang + '/' + d.sur, true), mot(d.etape)]);
    }
    var signe = bouts.map(function (b) { return b.map(function (n) { return n.textContent; }).join(' '); }).join(' · ');
    if (x.vu === signe) return;
    x.vu = signe;
    zone.replaceChildren();
    bouts.forEach(function (b, i) { if (i) zone.append(' · '); b.forEach(function (n, j) { if (j) zone.append(' '); zone.append(n); }); });
  }
  function poser(zone, d) {
    if (!d) { etats.delete(zone); zone.hidden = true; zone.replaceChildren(); return zone; }
    zone.setAttribute('data-duree135', ''); zone.setAttribute('role', 'timer'); zone.setAttribute('aria-live', 'off'); zone.classList.add('v135-duree');
    etats.set(zone, { d: d, t: Date.now() }); zone.hidden = false; ecrire(zone);
    return zone;
  }
  window.axiorhubDuree135 = { poser: poser, zone: function (d) { return poser(document.createElement('p'), d); } };
  setInterval(function () { if (!document.hidden) document.querySelectorAll('[data-duree135]').forEach(ecrire); }, 1000);
})();
