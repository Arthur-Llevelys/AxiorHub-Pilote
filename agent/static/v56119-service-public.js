/* AxiorHub 5.6.119 (lot C, C3) — « Coordonnées de la juridiction » : composant [data-sp119] (service_public56119.composant_html).
   Lecture de l'index local Service-Public / Annuaire de l'administration (GET /api440/m5632/sources56119/service-public/trouver) ;
   aucune donnée du dossier n'est envoyée ailleurs. Aucun HTML venant du serveur n'est injecté : tout passe par textContent ; seuls les liens
   https vers lannuaire.service-public.gouv.fr et les sites https des services sont rendus cliquables. */
(function (root) {
  'use strict';
  var document = root.document;
  if (!document || root.axiorhubServicePublic56119) { return; }
  function meta(n) { var m = document.querySelector('meta[name="' + n + '"]'); return m ? m.getAttribute('content') : ''; }
  var prefix = meta('axiorhub-prefix');
  function el(tag, cls, texte) { var n = document.createElement(tag); if (cls) { n.className = cls; } if (texte !== undefined) { n.textContent = texte; } return n; }
  function jour(iso) { var m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(iso || '')); return m ? m[3] + '/' + m[2] + '/' + m[1] : ''; }
  function lien(url, texte, hotes) {
    var u = String(url || '');
    if (!/^https:\/\//.test(u)) { return null; }
    if (hotes && !hotes.some(function (h) { return u.indexOf('https://' + h + '/') === 0; })) { return null; }
    var a = el('a', '', texte); a.href = u; a.target = '_blank'; a.rel = 'noopener noreferrer'; return a;
  }
  function rendre(zone, d) {
    zone.textContent = '';
    if (d.error) { zone.appendChild(el('p', 'sp119-erreur', d.message || 'Recherche impossible.')); return; }
    var res = d.resultats || [];
    if (!res.length) { zone.appendChild(el('p', 'sp119-vide', 'Aucun service « ' + (d.type_libelle || '') + ' » trouvé pour cette commune dans l’index local.')); }
    res.forEach(function (s) {
      var carte = el('article', 'sp119-service');
      carte.appendChild(el('h4', '', s.nom));
      if (s.adresse) { carte.appendChild(el('p', 'sp119-adresse', s.adresse)); }
      (s.telephones || []).forEach(function (t) { carte.appendChild(el('p', 'sp119-tel', 'Téléphone : ' + t)); });
      if ((s.horaires || []).length) {
        var ul = el('ul', 'sp119-horaires');
        s.horaires.forEach(function (h) { ul.appendChild(el('li', '', h)); });
        carte.appendChild(el('p', 'sp119-titre-horaires', 'Horaires'));
        carte.appendChild(ul);
      }
      if (s.courriel) { carte.appendChild(el('p', 'sp119-courriel', 'Courriel : ' + s.courriel)); }
      var liens = el('p', 'sp119-liens');
      var a = lien(s.lien, 'Fiche sur l’annuaire officiel', ['lannuaire.service-public.gouv.fr']);
      var b = lien(s.site, 'Site du service');
      if (a) { liens.appendChild(a); }
      if (a && b) { liens.appendChild(document.createTextNode(' · ')); }
      if (b) { liens.appendChild(b); }
      if (a || b) { carte.appendChild(liens); }
      zone.appendChild(carte);
    });
    zone.appendChild(el('p', 'sp119-source', 'Index du ' + (jour(d.index_du) || '—') + '. ' + (d.mention || '')));
  }
  function chercher(form) {
    var racine = form.closest('[data-sp119]'), zone = racine.querySelector('.sp119-resultats');
    var type = form.querySelector('[name=type]').value, commune = form.querySelector('[name=commune]').value.trim();
    zone.textContent = 'Recherche dans l’index local…';
    var url = prefix + '/api440/m5632/sources56119/service-public/trouver?type=' + encodeURIComponent(type) + '&commune=' + encodeURIComponent(commune);
    return fetch(url, { credentials: 'same-origin', cache: 'no-store', headers: { Accept: 'application/json' } }).then(function (r) {
      return r.json().catch(function () { return { error: 'reponse_invalide', message: 'Réponse inattendue du serveur.' }; });
    }, function () { return { error: 'connexion', message: 'Connexion au serveur impossible : réessayez.' }; }).then(function (d) { rendre(zone, d); });
  }
  document.addEventListener('submit', function (ev) {
    var form = ev.target.closest && ev.target.closest('[data-sp119] form.sp119-form');
    if (!form) { return; }
    ev.preventDefault();
    chercher(form);
  });
  root.axiorhubServicePublic56119 = { chercher: chercher };
})(window);
