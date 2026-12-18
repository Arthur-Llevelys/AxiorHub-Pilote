/* AxiorHub 5.6.124 (lot 3) — « Voir en direct » : image de l'onglet que pilote l'agent, dans la page du navigateur supervisé.
   L'image n'est demandée que si le panneau est ouvert et la page visible (jeton court, lié à la séance et à la personne).
   « Prendre la main » (bouton existant) : clics, molette, touches et texte passent dans l'image, seulement quand la main est acquittée.
   Copier / Coller : presse-papiers de ce poste ; jamais dans un champ de mot de passe (refus du serveur). Tout est construit en texte. */
(function () {
  'use strict';
  var bloc = document.getElementById('n124-vue');
  if (!bloc || window.__axiorhub124vue) return;
  window.__axiorhub124vue = true;
  var meta = function (n) { return (document.querySelector('meta[name="' + n + '"]') || {}).content || ''; };
  var prefix = meta('axiorhub-prefix'), csrf = meta('axiorhub-csrf');
  var img = bloc.querySelector('[data-n124-image]'), etat = bloc.querySelector('[data-n124-etat]'), outils = bloc.querySelector('[data-n124-outils]');
  var seance = null, jeton = '', minuterie = 0, enVol = false, dernier = '';

  function dire(t) { if (etat && etat.textContent !== t) etat.textContent = t; }
  function poster(route, corps) {
    return fetch(prefix + '/api440/m5673/' + route, { method: 'POST', credentials: 'same-origin', cache: 'no-store',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }, body: JSON.stringify(corps) })
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (d) {
        if (!r.ok) throw new Error(d.message || d.error || 'Demande refusée.'); return d; }); });
  }
  function main() { return !!(seance && seance.main && seance.main_acquittee); }
  function majOutils() {
    if (outils) outils.hidden = !main();
    img.classList.toggle('n124-main', main());
    img.setAttribute('aria-label', main() ? 'Page pilotée : vos clics et votre saisie y sont transmis' : 'Page pilotée par l’agent (lecture seule)');
  }
  function suivre() {
    return fetch(prefix + '/api440/m5673/etat', { credentials: 'same-origin', cache: 'no-store' })
      .then(function (r) { return r.json(); })
      .then(function (d) {
        var s = d && d.seance;
        seance = s && ['termine', 'arrete', 'erreur', 'limite_atteinte', 'a_verifier'].indexOf(s.etat) < 0 ? s : null;
        if (!seance) { jeton = ''; img.hidden = true; dire('Aucune mission en cours : la vue s’affichera ici pendant que l’agent travaille.'); }
        majOutils();
      }).catch(function () {});
  }
  function ouvrir() {
    if (!seance) return Promise.resolve();
    return poster('vue', { id: seance.id }).then(function (d) { jeton = d.jeton; }).catch(function (x) { dire(x.message); });
  }
  function image() {
    if (!bloc.open || document.hidden || !seance || enVol) return;
    if (!jeton) { ouvrir(); return; }
    enVol = true;
    var url = prefix + '/api440/m5673/vue/image?id=' + encodeURIComponent(seance.id) + '&jeton=' + encodeURIComponent(jeton) + '&t=' + Date.now();
    fetch(url, { credentials: 'same-origin', cache: 'no-store' }).then(function (r) {
      if (r.status === 200) return r.blob().then(function (b) {
        var ancien = img.src; img.src = URL.createObjectURL(b); img.hidden = false; if (ancien && ancien.indexOf('blob:') === 0) URL.revokeObjectURL(ancien);
        dire(main() ? 'Vous avez la main : cliquez dans l’image, faites défiler, tapez.' : 'L’agent travaille : vue en direct.');
      });
      return r.json().catch(function () { return {}; }).then(function (d) {
        if (d.error === 'vue124_jeton_invalide') jeton = '';
        if (d.message && d.message !== dernier) { dernier = d.message; dire(d.message); }
      });
    }).catch(function () {}).then(function () { enVol = false; });
  }
  function geste(g) {
    if (!main()) { dire('Prenez d’abord la main (bouton « Prendre la main ») : l’agent ne doit pas travailler pendant vos gestes.'); return Promise.resolve({}); }
    return poster('vue/geste', { id: seance.id, jeton: jeton, geste: g }).catch(function (x) { dire(x.message); return {}; });
  }
  function position(ev) {
    var r = img.getBoundingClientRect();
    return { x: Math.min(1, Math.max(0, (ev.clientX - r.left) / r.width)), y: Math.min(1, Math.max(0, (ev.clientY - r.top) / r.height)) };
  }
  img.addEventListener('click', function (ev) { var p = position(ev); geste({ type: 'clic', x: p.x, y: p.y, bouton: 'left' }); img.focus({ preventScroll: true }); });
  img.addEventListener('wheel', function (ev) { if (!main()) return; ev.preventDefault(); var p = position(ev); geste({ type: 'molette', x: p.x, y: p.y, dy: ev.deltaY }); }, { passive: false });
  img.addEventListener('keydown', function (ev) {
    if (!main() || ev.ctrlKey || ev.metaKey || ev.altKey) return;
    var speciales = ['Enter', 'Tab', 'Backspace', 'Escape', 'ArrowLeft', 'ArrowUp', 'ArrowRight', 'ArrowDown', 'Delete', 'Home', 'End', 'PageUp', 'PageDown'];
    if (speciales.indexOf(ev.key) >= 0) { ev.preventDefault(); geste({ type: 'touche', touche: ev.key }); }
    else if (ev.key.length === 1) { ev.preventDefault(); geste({ type: 'texte', texte: ev.key }); }
  });
  bloc.addEventListener('click', function (ev) {
    var b = ev.target.closest('[data-n124-action]'); if (!b) return;
    if (b.dataset.n124Action === 'copier') geste({ type: 'copier' }).then(function (d) {
      if (d.texte && navigator.clipboard) navigator.clipboard.writeText(d.texte).then(function () { dire('Texte sélectionné copié.'); });
      else if (d.ok) dire('Aucun texte sélectionné dans la page.');
    });
    if (b.dataset.n124Action === 'coller') {
      if (!navigator.clipboard || !navigator.clipboard.readText) { dire('Le presse-papiers n’est pas lisible ici : tapez le texte dans l’image.'); return; }
      navigator.clipboard.readText().then(function (t) { if (t) geste({ type: 'coller', texte: t.slice(0, 2000) }).then(function (d) { if (d.ok) dire('Texte collé.'); }); });
    }
  });
  bloc.addEventListener('toggle', function () {
    clearInterval(minuterie);
    if (bloc.open) { suivre().then(image); minuterie = setInterval(image, 400); }
  });
  setInterval(suivre, 3000);
  suivre();
})();
