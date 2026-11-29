/* AxiorHub 5.6.113 (lot 3) — réglages d'Open WebUI dans Paramètres › Open WebUI (administrateur).
   Lit l'état par GET /api440/m56113/openwebui/parametres, puis écrit un formulaire par réglage ; l'envoi passe par le traitement commun des
   formulaires (m5-form : CSRF, message, rechargement). Aucun HTML venant du serveur n'est injecté : tout passe par textContent. */
(function () {
  'use strict';
  var boite = document.querySelector('[data-cv113-parametres]');
  if (!boite) return;
  var etat = boite.querySelector('[data-cv113-etat]');
  var prefix = (document.querySelector('meta[name="axiorhub-prefix"]') || {}).content || '';

  function el(tag, cls, texte) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (texte !== undefined) n.textContent = texte;
    return n;
  }
  function cache(nom, valeur) {
    var i = el('input'); i.type = 'hidden'; i.name = nom; i.value = valeur; return i;
  }
  function cle() {   // clé d'idempotence : un double clic ne refait pas l'écriture
    var a = new Uint8Array(16);
    (window.crypto || window.msCrypto).getRandomValues(a);
    return 'owui113-' + Array.prototype.map.call(a, function (b) { return ('0' + b.toString(16)).slice(-2); }).join('');
  }
  function affiche(v) {
    if (v === null || v === undefined) return '—';
    if (v === true) return 'oui';
    if (v === false) return 'non';
    return String(v);
  }
  function champ(r) {
    var label = el('label', 'cv113-champ');
    var titre = el('span', '', r.libelle);
    var saisie;
    if (r.type === 'bool') {
      saisie = el('input'); saisie.type = 'checkbox'; saisie.checked = r.valeur === true;
      label.appendChild(saisie); label.appendChild(titre);
    } else if (r.type === 'choix' || r.type === 'modele') {
      saisie = el('select');
      var options = (r.choix || []).slice();
      if (r.type === 'modele') options.unshift('');
      if (r.valeur && options.indexOf(r.valeur) < 0) options.push(r.valeur);
      options.forEach(function (o) {
        var opt = el('option', '', o === '' ? '(aucun)' : o); opt.value = o;
        if (o === (r.valeur || '')) opt.selected = true;
        saisie.appendChild(opt);
      });
      label.appendChild(titre); label.appendChild(saisie);
    } else {
      saisie = el('input'); saisie.type = 'text'; saisie.maxLength = r.type === 'duree' ? 30 : 100; saisie.value = r.valeur || '';
      saisie.spellcheck = false; saisie.autocomplete = 'off';
      label.appendChild(titre); label.appendChild(saisie);
    }
    saisie.name = 'valeur';
    return label;
  }
  function formulaire(r, revision) {
    var f = el('form', 'm5-form cv113-reglage');
    f.setAttribute('data-api', 'm56113/openwebui/parametres/appliquer');
    f.setAttribute('data-reload', '');
    f.appendChild(cache('cle', cle()));
    f.appendChild(cache('revision', String(revision)));
    f.appendChild(cache('reglage', r.reglage));
    f.appendChild(cache('attendu', JSON.stringify(r.valeur === undefined ? null : r.valeur)));
    f.appendChild(champ(r));
    if (!r.present) f.appendChild(el('p', 'cv112-aide', 'Réglage absent de cette version d’Open WebUI : il sera ajouté.'));
    if (r.ecart) {
      var p = el('p', 'cv113-ecart');
      p.setAttribute('role', 'note');
      p.appendChild(el('span', '', 'Changé dans Open WebUI depuis la dernière application par AxiorHub.'));
      p.appendChild(document.createTextNode(' '));
      p.appendChild(el('span', '', 'Valeur appliquée par AxiorHub :'));
      p.appendChild(document.createTextNode(' '));
      p.appendChild(el('code', '', affiche(r.appliquee)));
      f.appendChild(p);
    }
    var remplacer = el('label', 'cv113-champ');
    var coche = el('input'); coche.type = 'checkbox'; coche.name = 'forcer';
    remplacer.appendChild(coche); remplacer.appendChild(el('span', '', 'Remplacer la valeur d’Open WebUI'));
    if (r.ecart) f.appendChild(remplacer);
    var b = el('button', 'ax-btn ghost', 'Appliquer'); b.type = 'submit';
    f.appendChild(b);
    return f;
  }

  fetch(prefix + '/api440/m56113/openwebui/parametres', { credentials: 'same-origin', headers: { Accept: 'application/json' } })
    .then(function (r) { return r.json().catch(function () { return { error: 'reponse_invalide', message: 'Réponse inattendue du serveur.' }; }); })
    .then(function (d) {
      if (!d || d.error) { if (etat) etat.textContent = (d && d.message) || 'Lecture impossible.'; return; }
      if (etat) etat.textContent = '';
      (d.reglages || []).forEach(function (r) { boite.appendChild(formulaire(r, d.revision)); });
    })
    .catch(function () { if (etat) etat.textContent = 'Open WebUI ne répond pas : rechargez la page plus tard.'; });
})();
