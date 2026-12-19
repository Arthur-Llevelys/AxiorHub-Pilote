/* AxiorHub 5.6.122 (lot HV, HV7) — « Vérifier avant remise » : ce qui partira exactement (destinataires, objet, fichiers), les écarts
   depuis la dernière vérification et les points à confirmer (mentions internes, commentaires et révisions d'un Word, texte masqué,
   propriétés, fichiers incorporés, montants, partie adverse représentée…). La validation porte sur CE contenu exact : tout changement
   ensuite demande une nouvelle vérification. La décision de remise reste celle de l'avocat. Tout texte par textContent. */
(function () {
  'use strict';
  if (window.ax122Controle) return;
  var meta = function (n) { return (document.querySelector('meta[name="' + n + '"]') || {}).content || ''; };
  var R = '/api440/m56122/controle/';
  var GRAVITE = { bloquant: 'Bloquant', a_confirmer: 'À confirmer', info: 'Information' };

  function el(tag, cls, texte) { var n = document.createElement(tag); if (cls) n.className = cls; if (texte !== undefined && texte !== null) n.textContent = texte; return n; }
  function api(route, donnees) {
    return fetch(meta('axiorhub-prefix') + R + route, { method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': meta('axiorhub-csrf') }, body: JSON.stringify(donnees) })
      .then(function (r) { return r.json().then(function (v) { if (!r.ok) { var e = new Error(v.message || v.error || 'Action impossible.'); e.code = v.error; throw e; } return v; }); });
  }
  function ligne(libelle, valeur) {
    var li = el('li', 'ce122-ligne'); li.append(el('strong', '', libelle), el('span', '', valeur || '—')); return li;
  }

  function rendre(hote, params, v, apres) {
    hote.textContent = '';
    var bloc = el('section', 'ce122', null);
    bloc.setAttribute('data-ce122', '');
    bloc.setAttribute('aria-label', 'Vérifier avant remise');
    bloc.append(el('h3', 'ce122-titre', 'Vérifier avant remise'));
    var e = v.envoi || {};
    var envoi = el('ul', 'ce122-envoi');
    if (e.canal === 'courriel') {
      envoi.append(ligne('À', (e.a || []).join(', ')));
      if ((e.cc || []).length) envoi.append(ligne('Cc', e.cc.join(', ')));
      if ((e.cci || []).length) envoi.append(ligne('Cci', e.cci.join(', ')));
      envoi.append(ligne('Objet', e.objet));
    } else {   // 5.6.122 (HV7 suite) : portail, partage, remise : destinataire et objet quand ils sont connus
      if ((e.a || []).length) envoi.append(ligne('Destinataire', e.a.join(', ')));
      if (e.objet) envoi.append(ligne('Objet', e.objet));
    }
    envoi.append(ligne('Fichiers', (e.fichiers || []).map(function (f) { return f.nom; }).join(', ') || 'aucun'));
    bloc.append(el('p', 'ce122-sous', 'Ce qui partira'), envoi);
    if ((v.ecarts || []).length) {
      var ec = el('ul', 'ce122-ecarts');
      v.ecarts.forEach(function (x) { ec.append(el('li', '', x)); });
      bloc.append(el('p', 'ce122-sous', 'Depuis votre dernière vérification'), ec);
    }
    var cases = [];
    if (!(v.constats || []).length) {
      bloc.append(el('p', 'ce122-ok', 'Aucun point à confirmer dans ce contenu.'));
    } else {
      var ul = el('ul', 'ce122-constats');
      v.constats.forEach(function (c) {
        var li = el('li', 'ce122-constat ce122-' + c.gravite);
        li.setAttribute('data-ce122-code', c.code);
        var tete = el('div', 'ce122-tete');
        tete.append(el('span', 'ce122-gravite', GRAVITE[c.gravite] || c.gravite), el('span', 'ce122-libelle', c.libelle));
        if (c.fichier) tete.append(el('span', 'ax-muted', c.fichier));
        li.append(tete);
        if (c.elements) li.append(el('p', 'ce122-detail', c.elements));   // 5.6.126 (lot CA) : contre-relecture, liste complète
        else if (c.detail) li.append(el('p', 'ce122-detail', c.detail));
        if (c.gravite !== 'info' && v.validable) {
          var lab = el('label', 'ce122-acquit'), cb = document.createElement('input');
          cb.type = 'checkbox'; cb.value = c.cle; cb.setAttribute('data-ce122-cle', c.cle);
          lab.append(cb, document.createTextNode(c.gravite === 'bloquant' ? ' J’ai traité ce point ou je le maintiens en connaissance de cause' : ' Vérifié'));
          li.append(lab); cases.push(cb);
        }
        ul.append(li);
      });
      bloc.append(ul);
    }
    var etat = el('p', 'ce122-etat', '');
    etat.setAttribute('role', 'status'); etat.setAttribute('aria-live', 'polite');
    if (v.validable && v.a_valider) {
      var valider = el('button', 'ax-btn', 'Valider la remise');
      valider.type = 'button'; valider.disabled = true; valider.setAttribute('data-ce122-valider', '');
      var maj = function () { valider.disabled = !cases.every(function (x) { return x.checked; }); };
      cases.forEach(function (x) { x.addEventListener('change', maj); });
      valider.addEventListener('click', function () {
        valider.disabled = true; etat.textContent = 'Enregistrement…';
        api('valider', Object.assign({}, params, { empreinte: v.empreinte, acquittes: cases.map(function (x) { return x.value; }) }))
          .then(function (r) { etat.textContent = r.message; if (apres) apres(r); })
          .catch(function (x) { etat.textContent = x.message; if (x.code === 'controle_envoi_perime') ouvrir(hote, params, apres); else maj(); });
      });
      bloc.append(valider);
    } else if (v.validable && apres) {
      var suite = el('button', 'ax-btn', 'Continuer');
      suite.type = 'button'; suite.addEventListener('click', function () { apres({}); });
      bloc.append(suite);
    }
    bloc.append(etat, el('p', 'ax-muted ce122-limite', 'Contrôle du contenu tel qu’il partira, sans modèle ni appel extérieur. Un point non détecté n’est pas un envoi sûr : la décision vous revient.'));
    hote.append(bloc);
    var premiere = bloc.querySelector('input,button');
    if (premiere) premiere.focus({ preventScroll: false });
  }

  function ouvrir(hote, params, apres) {
    hote.hidden = false;
    hote.textContent = '';
    hote.append(el('p', 'ce122-etat', 'Vérification du contenu…'));
    return api('inspecter', params).then(function (v) { rendre(hote, params, v, apres); return v; })
      .catch(function (x) { hote.textContent = ''; hote.append(el('p', 'ce122-etat', x.message)); });
  }
  function concerne(code) { return /^controle_envoi_(a_valider|a_revalider)$/.test(String(code || '')); }
  window.ax122Controle = { ouvrir: ouvrir, concerne: concerne };
})();
