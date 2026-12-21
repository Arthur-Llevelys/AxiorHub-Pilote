/* AxiorHub 5.6.128 (P3) — grille de preuve de la Synthèse du dossier (preuve56128.section_html).
   Formulaires form.pr128-form[data-pr128-api] : envoi JSON (jeton CSRF, clé d'idempotence par envoi), message dans .pr128-statut, erreurs
   de champ, rechargement après succès. Choix du fondement : les conditions proposées remplacent le texte tant qu'il n'a pas été modifié ;
   l'intitulé n'apparaît que pour « Autre fondement ». Vérification en cours : l'état est relu toutes les 5 s, la page se recharge à la fin. */
(function () {
  'use strict';
  function meta(n) { var m = document.querySelector('meta[name="' + n + '"]'); return m ? m.getAttribute('content') || '' : ''; }
  var prefix = meta('axiorhub-prefix'), csrf = meta('axiorhub-csrf');
  function cle() { return 'pr128-' + Date.now().toString(36) + '-' + Math.random().toString(36).slice(2, 12); }
  function appel(route, corps, methode) {
    var url = prefix + '/api440/' + route;
    var opts = { method: methode || 'POST', credentials: 'same-origin', cache: 'no-store', headers: { 'X-CSRF-Token': csrf } };
    if (opts.method === 'POST') { opts.headers['Content-Type'] = 'application/json'; opts.body = JSON.stringify(corps); }
    return fetch(url, opts).then(function (r) {
      return r.json().catch(function () { return { error: 'reponse_invalide', message: 'Réponse inattendue du serveur.' }; }).then(function (d) {
        if (!r.ok || (d && d.error)) { var err = new Error((d && d.message) || 'Action impossible.'); err.champs = d && d.champs; throw err; }
        return d;
      });
    });
  }
  function lire(form) {
    var data = {};
    Array.prototype.forEach.call(form.elements, function (c) {
      if (!c.name || c.disabled) return;
      if (c.type === 'checkbox') data[c.name] = c.checked; else data[c.name] = c.value;
    });
    return data;
  }
  document.addEventListener('submit', function (ev) {
    var form = ev.target.closest && ev.target.closest('form.pr128-form[data-pr128-api]');
    if (!form) return;
    ev.preventDefault();
    if (form.getAttribute('data-pr128-envoi') === '1') return;
    var statut = form.querySelector('.pr128-statut'), bouton = form.querySelector('button[type=submit]');
    form.querySelectorAll('[aria-invalid]').forEach(function (n) { n.removeAttribute('aria-invalid'); });
    var data = lire(form);
    data.d = form.getAttribute('data-pr128-d');
    data.cle = cle();
    form.setAttribute('data-pr128-envoi', '1');
    if (bouton) { bouton.disabled = true; bouton.setAttribute('aria-busy', 'true'); }
    if (statut) statut.textContent = 'Envoi en cours…';
    appel(form.getAttribute('data-pr128-api'), data).then(function (r) {
      if (statut) statut.textContent = r.message || 'Enregistré.';
      if (form.getAttribute('data-pr128-apres') === 'recharger') setTimeout(function () { window.location.reload(); }, 700);
    }).catch(function (e) {
      if (statut) statut.textContent = e.message;
      Object.keys(e.champs || {}).forEach(function (k) { var c = form.elements[k]; if (c && c.setAttribute) { c.setAttribute('aria-invalid', 'true'); c.focus(); } });
    }).then(function () {
      form.removeAttribute('data-pr128-envoi');
      if (bouton) { bouton.disabled = false; bouton.removeAttribute('aria-busy'); }
    });
  });
  function monterFondement(sel) {
    if (sel.getAttribute('data-pr128-monte')) return;
    sel.setAttribute('data-pr128-monte', '1');
    var form = sel.form, zone = form.elements.conditions, intitule = form.querySelector('[data-pr128-intitule]'), propositions = {};
    try { propositions = JSON.parse(sel.getAttribute('data-pr128-fondements') || '{}'); } catch (e) { propositions = {}; }
    var proposeAvant = zone ? zone.value : '';
    function majIntitule() { if (intitule) intitule.hidden = sel.value !== 'autre'; }
    majIntitule();
    sel.addEventListener('change', function () {
      majIntitule();
      if (!zone) return;
      if (zone.value.trim() === '' || zone.value === proposeAvant) { zone.value = propositions[sel.value] || ''; proposeAvant = zone.value; }
    });
  }
  function monter() {
    document.querySelectorAll('select[data-pr128-fondements]').forEach(monterFondement);
    var encours = document.querySelector('[data-pr128-encours]');
    if (encours && !encours.getAttribute('data-pr128-suivi')) {
      encours.setAttribute('data-pr128-suivi', '1');
      var section = encours.closest('.pr128'), d = section ? section.getAttribute('data-pr128-d') || '' : '';
      var id = encours.getAttribute('data-pr128-encours'), tours = 0;
      var minuteur = setInterval(function () {
        tours += 1;
        if (tours > 720) { clearInterval(minuteur); return; }   // une heure au plus
        appel('m56128/preuve/demande?d=' + encodeURIComponent(d) + '&id=' + encodeURIComponent(id), null, 'GET').then(function (r) {
          if (r.etat !== 'en_file' && r.etat !== 'en_cours') { clearInterval(minuteur); window.location.reload(); }
        }).catch(function () { clearInterval(minuteur); });
      }, 5000);
    }
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', monter); else monter();
})();
