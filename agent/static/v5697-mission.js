/* AxiorHub 5.6.97 (lot documents-mission) — Nouveau document, document versionné, demandes de mission, suivi des dossiers d'Aujourd'hui.
   Aucun HTML venant du serveur n'est injecté : les messages et les différences sont écrits avec textContent. Chaque formulaire garde sa clé
   d'idempotence tant que la page n'est pas rechargée : un double clic ou un nouvel essai après une coupure rejoue la même commande. */
(function () {
  'use strict';
  var meta = function (n) { return (document.querySelector('meta[name="' + n + '"]') || {}).content || ''; };
  var prefix = meta('axiorhub-prefix'), csrf = meta('axiorhub-csrf');
  var API = prefix + '/api440/m5689/';

  function statut(form, texte, erreur) {
    var s = form.querySelector('[data-m97-statut]');
    if (!s) return;
    s.textContent = texte || '';
    s.classList.toggle('m97-erreur', !!erreur);
  }
  function cle(form) {
    if (!form.getAttribute('data-m97-cle')) form.setAttribute('data-m97-cle', 'u' + Date.now().toString(36) + Math.random().toString(36).slice(2, 12));
    return form.getAttribute('data-m97-cle');
  }
  function suite(form, data) {
    var modele = form.getAttribute('data-m97-suite');
    if (!modele) { window.setTimeout(function () { location.reload(); }, 600); return; }
    var url = modele.replace(/\{(\w+)\}/g, function (_, k) { return encodeURIComponent(data[k] == null ? '' : String(data[k])); });
    window.setTimeout(function () { location.assign(prefix + url); }, 400);
  }
  function corps(form, submitter) {
    var out = {}, valeurs = {};
    Array.prototype.forEach.call(form.elements, function (el) {
      if (!el.name || el.disabled || el.type === 'file' || el.type === 'submit' || el.type === 'button') return;
      if ((el.type === 'radio') && !el.checked) return;
      if (el.type === 'checkbox') {
        if (!el.checked) return;
        (out[el.name] = out[el.name] || []).push(el.value);
        return;
      }
      if (el.name.indexOf('valeurs.') === 0) { valeurs[el.name.slice(8)] = el.value; return; }
      out[el.name] = el.value;
    });
    if (Object.keys(valeurs).length) out.valeurs = valeurs;
    if (submitter && submitter.name) out[submitter.name] = submitter.value;
    out.cle = cle(form);
    return out;
  }
  function envoyer(url, options) {
    options.credentials = 'same-origin';
    options.headers = Object.assign({ 'X-CSRF-Token': csrf }, options.headers || {});
    return fetch(url, options).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (d) { return { ok: r.ok, statut: r.status, data: d }; });
    });
  }
  function binaire(form, api, champs) {
    var fichier = form.querySelector('input[type=file]');
    if (!fichier || !fichier.files || !fichier.files[0]) return Promise.resolve({ ok: false, statut: 400, data: { message: 'Choisissez un fichier.' } });
    var f = fichier.files[0];
    champs.nom = champs.nom || f.name;
    if (!champs.mime && f.type) champs.mime = f.type;
    var q = Object.keys(champs).filter(function (k) { return typeof champs[k] === 'string'; }).map(function (k) { return encodeURIComponent(k) + '=' + encodeURIComponent(champs[k]); }).join('&');
    return f.arrayBuffer().then(function (buf) {
      return envoyer(API + api + '?' + q, { method: 'POST', headers: { 'Content-Type': 'application/octet-stream' }, body: buf });
    });
  }

  document.addEventListener('submit', function (ev) {
    var form = ev.target.closest && ev.target.closest('form[data-m97-api]');
    if (!form) return;
    ev.preventDefault();
    if (form.getAttribute('aria-busy') === 'true') return;
    var api = form.getAttribute('data-m97-api');
    var data = corps(form, ev.submitter);
    if (form.axSauv) data.cle = form.axSauv.cle(data);   // 5.6.118 (lot F) : même clé tant que la demande (texte et version attendue) ne change pas
    var requete;
    if (form.hasAttribute('data-m97-binaire')) {
      requete = binaire(form, api, data);
    } else if (api === 'creation/creer' && data.mode === 'import') {      // gros fichiers : octets bruts, mêmes contrôles côté serveur
      requete = binaire(form, 'creation/importer', { dossier: data.dossier || '', type: data.type || 'libre', titre: data.titre || '', cle: data.cle });
    } else {
      requete = envoyer(API + api, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) });
    }
    form.setAttribute('aria-busy', 'true');
    statut(form, 'Enregistrement…');
    if (form.axSauv) form.axSauv.avant();
    requete.then(function (r) {
      form.removeAttribute('aria-busy');
      if (r.ok) {
        if (form.axSauv) form.axSauv.recu(r.data || {});
        statut(form, (r.data && r.data.message) || 'Enregistré.');
        suite(form, r.data || {});
        return;
      }
      var message = (r.data && (r.data.message || r.data.error)) || ('Erreur ' + r.statut + '.');
      statut(form, message, true);
      if (form.axSauv) form.axSauv.refus(r);
      if (r.statut === 409 && form.hasAttribute('data-m97-conflit')) {
        var actions = form.querySelector('[data-m97-conflit-actions]');
        if (actions) actions.hidden = false;
      }
    }).catch(function () {
      form.removeAttribute('aria-busy');
      if (form.axSauv) form.axSauv.panne();
      statut(form, 'Réseau indisponible : rien n’est perdu, réessayez (la même demande sera reprise).', true);
    });
  });

  // Nouveau document : sections du mode choisi, champs du type, rappel du type, IA indisponible pour un type préparé à la main.
  var nouveau = document.getElementById('m97-nouveau');
  function majNouveau() {
    if (!nouveau) return;
    var mode = (nouveau.querySelector('input[name=mode]:checked') || {}).value || 'vierge';
    var type = nouveau.querySelector('[data-m97-types]');
    var option = type && type.options[type.selectedIndex];
    Array.prototype.forEach.call(nouveau.querySelectorAll('[data-m97-mode]'), function (s) { s.hidden = s.getAttribute('data-m97-mode') !== mode; });
    Array.prototype.forEach.call(nouveau.querySelectorAll('[data-m97-type]'), function (s) { s.hidden = !option || s.getAttribute('data-m97-type') !== option.value; });
    var rappel = nouveau.querySelector('[data-m97-rappel-texte]');
    if (rappel) rappel.textContent = option ? option.getAttribute('data-m97-rappel') : '';
    var ia = nouveau.querySelector('input[name=mode][value=ia]');
    if (ia && option) {
      ia.disabled = !option.getAttribute('data-m97-ia');
      if (ia.disabled && ia.checked) { nouveau.querySelector('input[name=mode][value=vierge]').checked = true; majNouveau(); }
    }
  }
  if (nouveau) {
    nouveau.addEventListener('change', function (ev) { if (ev.target.name === 'mode' || ev.target.name === 'type') majNouveau(); });
    majNouveau();
  }

  /* 5.6.118 (lot F, F1) : éditeur simple d'un document. Chaque enregistrement crée une version (registre et stockage) : il reste décidé par
     la personne ; en attendant, chaque frappe est copiée sur ce poste (compte, poste, 7 jours) et la ligne d'état le dit. « Enregistré à … »
     seulement au reçu du serveur ; sans réponse : « Hors connexion, copie locale conservée ». Au retour sur la page : « Récupérer ma saisie ».
     Conflit (409) : le texte de la version en place est relu et comparé ligne à ligne avec le vôtre (et non avec la version ouverte). */
  function brancherEditeur(form, S) {
    var ta = form.querySelector('textarea[name=lignes]'), idChamp = form.querySelector('input[name=id]'), version = form.querySelector('input[name=version]');
    if (!ta || !idChamp || !version) return;
    var id = idChamp.value, cles = S.cles('d'), initial = ta.value;
    var aide = document.createElement('p'); aide.className = 'm97-aide'; aide.textContent = S.T('document.manuel');
    var etat = S.ligneEtat(ta, 'm97-sauvegarde');
    etat.parentNode.insertBefore(aide, etat.nextSibling);
    var z = S.zone({ etat: etat, auto: false, lire: function () { return { lignes: ta.value }; }, champs: [ta],
                     copie: { zone: 'document', id: id, base: function () { return version.value; } } });
    var bouton = form.querySelector('button[type=submit]');
    var majBouton = function () { if (bouton) bouton.textContent = bouton.textContent.replace(/\d+/, String(Number(version.value) + 1)); };
    form.axSauv = {
      cle: function (data) { return cles.pour({ id: id, version: data.version, lignes: data.lignes }); },
      avant: function () { z.etat('encours'); },
      recu: function () { cles.acquitter(); z.acquitter(z.revision()); },
      panne: function () { z.garderCopie(); z.etat('hors'); },
      copieFaite: function () { z.oublierCopie(); z.vider(); },
      refus: function (r) {
        z.garderCopie();
        if (r.statut !== 409) { z.etat('erreur', { detail: (r.data && r.data.message) || '' }); return; }
        z.etat('conflit');
        envoyer(API + 'creation/document?id=' + encodeURIComponent(id), { method: 'GET' }).then(function (lu) {
          if (!lu.ok || !lu.data) return;
          var autre = (lu.data.paragraphes || []).join('\n'), zoneDiff = form.querySelector('[data-m97-diff]') || form;
          var vieux = form.querySelector('.sv118-comparaison');
          if (vieux) vieux.fermer();
          zoneDiff.appendChild(S.comparer({ mien: ta.value, autre: autre, choix: [
            { libelle: S.T('comp.prendre_autre'), action: function (sec) {
              sec.fermer(); ta.value = autre; version.value = lu.data.version; majBouton(); cles.acquitter(); z.oublierCopie(); z.vider();
              var a = form.querySelector('[data-m97-conflit-actions]'); if (a) a.hidden = true;
            } },
            { libelle: S.T('comp.garder_mien'), principal: true, action: function (sec) {
              sec.fermer(); version.value = lu.data.version; majBouton(); z.resoudre();
              if (form.requestSubmit) form.requestSubmit(); else if (bouton) bouton.click();
            } }] }));
        });
      }
    };
    S.reprise({ zone: 'document', id: id, base: version.value, actuel: initial, texte: function (c) { return c.lignes || ''; },
      identique: function (c) { return (c.lignes || '') === initial; },
      appliquer: function (c) { ta.value = c.lignes || ''; z.marquer(); },
      annoncer: function (m) { statut(form, m); }, conteneur: form, avant: ta.previousElementSibling || ta });
  }
  if (window.axSauvegarde118) Array.prototype.forEach.call(document.querySelectorAll('form[data-m97-api="creation/enregistrer"]'), function (f) { brancherEditeur(f, window.axSauvegarde118); });

  // Éditeur : comparer le texte en cours avec la version enregistrée ; après un conflit, enregistrer comme copie.
  function lignes(form) { return (form.querySelector('textarea[name=lignes]') || {}).value || ''; }
  function afficherDiff(form, d) {
    var zone = form.querySelector('[data-m97-diff]');
    if (!zone) return;
    zone.textContent = '';
    var titre = document.createElement('h2');
    titre.textContent = (d.changements || 0) + ' changement(s) par rapport à la version ' + d.de;
    zone.appendChild(titre);
    var ul = document.createElement('ul');
    ul.className = 'm97-diff';
    (d.lignes || []).forEach(function (x) {
      if (x.op === 'egal') return;
      var li = document.createElement('li');
      li.className = 'm97-' + x.op;
      li.textContent = (x.op === 'ajout' ? 'Ajouté : ' : 'Retiré : ') + x.texte;
      ul.appendChild(li);
    });
    zone.appendChild(ul);
  }
  document.addEventListener('click', function (ev) {
    var bouton = ev.target.closest && ev.target.closest('[data-m97-comparer],[data-m97-copie]');
    if (!bouton) return;
    var form = bouton.closest('form');
    var id = form.querySelector('input[name=id]').value, version = form.querySelector('input[name=version]').value;
    if (bouton.hasAttribute('data-m97-comparer')) {
      envoyer(API + 'creation/comparer', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id: id, de: version, lignes: lignes(form) }) })
        .then(function (r) { if (r.ok) afficherDiff(form, r.data); else statut(form, (r.data && r.data.message) || 'Comparaison impossible.', true); });
      return;
    }
    if (!bouton.getAttribute('data-m97-cle')) bouton.setAttribute('data-m97-cle', 'u' + Date.now().toString(36) + Math.random().toString(36).slice(2, 12));
    envoyer(API + 'creation/copie', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id: id, lignes: lignes(form), cle: bouton.getAttribute('data-m97-cle') }) })
      .then(function (r) {
        if (r.ok) {
          if (form.axSauv) form.axSauv.copieFaite();   // 5.6.118 : texte gardé dans la copie : la copie locale de secours n'a plus d'objet
          statut(form, r.data.message || 'Copie enregistrée.'); window.setTimeout(function () { location.assign(prefix + '/document?id=' + encodeURIComponent(r.data.document_id)); }, 400);
        }
        else statut(form, (r.data && r.data.message) || 'Copie impossible.', true);
      });
  });
})();
