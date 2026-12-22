/* AxiorHub 5.6.128 (P14) — Paramètres › Données : « Importer des données et réglages ».
   Déposer une archive (20 Mo au plus), voir l'aperçu (vérification du manifeste, lignes à ajouter ou à remplacer, réglages, secrets),
   choisir « fusionner » ou « remplacer », confirmer expressément, lire le rapport. La phrase de passe ne part que vers ce serveur et n'est
   gardée nulle part. */
(function () {
  'use strict';
  function meta(n) { var m = document.querySelector('meta[name="' + n + '"]'); return m ? m.getAttribute('content') || '' : ''; }
  var prefix = meta('axiorhub-prefix'), csrf = meta('axiorhub-csrf');
  function el(tag, attrs, enfants) {
    var n = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) { if (k === 'text') n.textContent = attrs[k]; else n.setAttribute(k, attrs[k]); });
    (enfants || []).forEach(function (c) { if (c) n.appendChild(c); });
    return n;
  }
  function appel(route, corps, brut) {
    var opts = { method: 'POST', credentials: 'same-origin', headers: { 'X-CSRF-Token': csrf } };
    if (brut) { opts.headers['Content-Type'] = 'application/zip'; opts.body = brut; }
    else { opts.headers['Content-Type'] = 'application/json'; opts.body = JSON.stringify(corps); }
    return fetch(prefix + '/api440/m56128/donnees/' + route, opts).then(function (r) {
      return r.json().catch(function () { return { error: 'reponse', message: 'Réponse inattendue du serveur.' }; }).then(function (d) {
        if (!r.ok || d.error) throw new Error(d.message || 'Action impossible.');
        return d;
      });
    });
  }
  function apercuHtml(carte, a, phrase) {
    var zone = carte.querySelector('[data-dn128-apercu]');
    zone.textContent = '';
    zone.appendChild(el('p', { text: 'Archive vérifiée (manifeste conforme) : export du ' + (a.cree || '?').slice(0, 10) + ', version ' + (a.version || '?') + '.' }));
    var corps = el('tbody');
    a.tables.filter(function (t) { return t.ajouter || t.remplacer; }).forEach(function (t) {
      corps.appendChild(el('tr', {}, [el('th', { scope: 'row', text: t.table }), el('td', { text: String(t.ajouter) }), el('td', { text: String(t.remplacer) }),
                                      el('td', { text: String(t.identiques) })]));
    });
    if (!corps.children.length) corps.appendChild(el('tr', {}, [el('td', { colspan: '4', text: 'Aucune ligne nouvelle ni différente dans les tables.' })]));
    zone.appendChild(el('table', { 'class': 'vf-table' }, [el('thead', {}, [el('tr', {}, [el('th', { text: 'Table' }), el('th', { text: 'À ajouter' }),
      el('th', { text: 'Différentes (même clé)' }), el('th', { text: 'Identiques' })])]), corps]));
    var absentes = a.tables.filter(function (t) { return t.absente && t.lignes; });
    if (absentes.length) zone.appendChild(el('p', { role: 'alert', text: 'Import partiel. Tables absentes de la cible, non importées : ' +
      absentes.map(function (t) { return t.table + ' (' + t.lignes + ')'; }).join(', ') + '.' }));
    var r = a.reglages;
    zone.appendChild(el('p', { text: 'Réglages : ' + r.ajouter + ' à ajouter, ' + r.remplacer + ' différents, ' + r.identiques + ' identiques' +
      (r.a_ressaisir ? ', ' + r.a_ressaisir + ' avec un secret à ressaisir (phrase non donnée)' : '') + '.' }));
    var s = a.secrets;
    zone.appendChild(el('p', { text: s.etat === 'dechiffres' ? 'Secrets : ' + s.nombre + ' déchiffré(s) avec la phrase.' :
      s.etat === 'phrase_absente' ? 'Secrets : présents mais chiffrés ; sans la phrase, ils restent à ressaisir.' : 'Secrets : aucun dans cette archive.' }));
    zone.appendChild(el('p', { 'class': 'ax-muted', text: 'Jamais importé : ' + a.jamais.join(' ; ') + '. Rien n’est supprimé ; une copie de sécurité de la base est faite avant.' }));
    var choix = el('fieldset', {}, [el('legend', { text: 'Lignes et réglages déjà présents mais différents' }),
      el('label', {}, [el('input', { type: 'radio', name: 'dn128-mode', value: 'fusionner', checked: 'checked' }), document.createTextNode(' Fusionner : garder ce qui est ici')]),
      el('label', {}, [el('input', { type: 'radio', name: 'dn128-mode', value: 'remplacer' }), document.createTextNode(' Remplacer par la version de l’archive')])]);
    var coche = el('input', { type: 'checkbox' });
    var bouton = el('button', { type: 'button', 'class': 'ax-btn', text: 'Importer' });
    zone.appendChild(choix);
    zone.appendChild(el('label', {}, [coche, document.createTextNode(' J’ai relu cet aperçu et je confirme l’import')]));
    zone.appendChild(el('p', {}, [bouton]));
    zone.hidden = false;
    bouton.addEventListener('click', function () {
      var statut = carte.querySelector('.dn128-statut');
      var mode = (zone.querySelector('input[name="dn128-mode"]:checked') || {}).value;
      bouton.disabled = true; statut.textContent = 'Import en cours (copie de sécurité d’abord)…';
      appel('importer', { nom: a.archive, phrase: phrase, mode: mode, confirmation: coche.checked, empreinte: a.empreinte })
        .then(function (d) { statut.textContent = d.message; zone.hidden = true; })
        .catch(function (e) { statut.textContent = e.message; bouton.disabled = false; });
    });
  }
  document.addEventListener('click', function (ev) {
    var b = ev.target.closest && ev.target.closest('button[data-dn128]');
    if (!b) return;
    var carte = b.closest('section[data-dn128]');
    if (!carte) return;
    var statut = carte.querySelector('.dn128-statut'), quoi = b.getAttribute('data-dn128');
    if (quoi === 'deposer') {
      var f = (carte.querySelector('[data-dn128-fichier]').files || [])[0];
      if (!f) { statut.textContent = 'Choisissez d’abord une archive ZIP.'; return; }
      b.disabled = true; statut.textContent = 'Dépôt en cours…';
      appel('deposer', null, f).then(function (d) {
        var sel = carte.querySelector('[data-dn128-archive]');
        var o = el('option', { value: d.nom, text: d.nom }); sel.insertBefore(o, sel.firstChild); sel.value = d.nom;
        statut.textContent = d.message;
      }).catch(function (e) { statut.textContent = e.message; }).then(function () { b.disabled = false; });
    } else if (quoi === 'apercu') {
      var nom = carte.querySelector('[data-dn128-archive]').value, phrase = carte.querySelector('[data-dn128-phrase]').value;
      if (!nom) { statut.textContent = 'Déposez ou choisissez une archive.'; return; }
      b.disabled = true; statut.textContent = 'Vérification du manifeste et calcul de l’aperçu…';
      appel('apercu', { nom: nom, phrase: phrase }).then(function (a) { statut.textContent = ''; apercuHtml(carte, a, phrase); })
        .catch(function (e) { statut.textContent = e.message; }).then(function () { b.disabled = false; });
    }
  });
})();
