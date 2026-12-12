/* AxiorHub 5.6.120 (lot ST) — page /accueil-administratif : le standard du cabinet (Appels, Messages, Appeler, Réglages).
   Actions par fetch (CSRF, no-store) ; après une écriture, la page est rechargée et le message du serveur réaffiché. Simulateur : pont
   factice local (aucun appel téléphonique). Tout est construit en nœuds de texte. */
(function () {
  'use strict';
  if (window.__axiorhub56120st) return;
  window.__axiorhub56120st = true;
  var racine = document.getElementById('standard56120');
  if (!racine) return;
  var meta = function (n) { return (document.querySelector('meta[name="' + n + '"]') || {}).content || ''; };
  var prefix = meta('axiorhub-prefix'), csrf = meta('axiorhub-csrf');
  var API = prefix + '/api440/m56120/standard/';
  var statut = document.getElementById('st120-statut');
  var CLE = 'axiorhub-st120-message';

  function el(tag, cls, text) { var n = document.createElement(tag); if (cls) n.className = cls; if (text !== undefined) n.textContent = text; return n; }
  function dire(zone, texte, erreur) {
    if (!zone) return;
    zone.textContent = texte || '';
    zone.className = 'st120-statut' + (erreur ? ' ax-alert' : '');
  }
  function lire(r) {
    return r.json().catch(function () { return { error: 'reponse_invalide', message: 'Réponse inattendue du serveur.' }; })
      .then(function (d) { if ((d && d.error) || !r.ok) throw new Error((d && (d.message || d.error)) || ('HTTP ' + r.status)); return d; });
  }
  function poster(route, corps) {
    return fetch(API + route, { method: 'POST', credentials: 'same-origin', cache: 'no-store',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }, body: JSON.stringify(corps || {}) }).then(lire);
  }
  function apres(d) {
    try { sessionStorage.setItem(CLE, (d && d.message) || 'Enregistré.'); } catch (x) { /* stockage indisponible : rien à reporter */ }
    window.location.reload();
  }
  try {
    var garde = sessionStorage.getItem(CLE);
    if (garde) { sessionStorage.removeItem(CLE); dire(statut, garde); }
  } catch (x) { /* rien */ }

  /* ------------------------------------------------------------------ actions des fiches */
  racine.addEventListener('click', function (ev) {
    var b = ev.target.closest('[data-st120-action]');
    if (!b || b.disabled) return;
    var route = b.getAttribute('data-st120-action'), corps = {};
    try { corps = JSON.parse(b.getAttribute('data-st120-corps') || '{}'); } catch (x) { corps = {}; }
    if (route === 'appel/rattacher') {
      var choix = b.closest('.st120-rattacher').querySelector('[data-st120-dossier]');
      if (!choix || !choix.value) { dire(statut, 'Choisissez d’abord un dossier.', true); return; }
      corps.dossier = choix.value;
    }
    if (route === 'programme/lancer') {
      var rep = b.closest('.st120-ligne') && b.closest('.st120-ligne').querySelector('[data-st120-reponse]');
      corps.reponses = rep && rep.value ? [rep.value, 'non'] : ['Bien reçu, merci.', 'non'];
    }
    var question = b.getAttribute('data-st120-confirmer');
    if (question && !window.confirm(question)) return;
    b.disabled = true;
    dire(statut, 'Enregistrement…');
    poster(route, corps).then(apres).catch(function (x) { b.disabled = false; dire(statut, x.message, true); });
  });

  /* ------------------------------------------------------------------ simulateur (pont factice local) */
  var fil = document.getElementById('st120-sim-fil'), saisie = document.getElementById('st120-sim-saisie');
  var simStatut = document.getElementById('st120-sim-statut');
  var fiche = '';
  function ligne(qui, texte) {
    var li = el('li', qui === 'ia' ? 'st120-ia' : 'st120-appelant');
    li.appendChild(el('strong', '', qui === 'ia' ? 'Assistante :' : 'Appelant :'));
    li.appendChild(document.createTextNode(' ' + texte));
    fil.appendChild(li);
  }
  function consignes(d) {
    (d.actions || []).forEach(function (a) {
      if (a.action === 'dire') ligne('ia', a.texte);
      else if (a.action === 'enregistrer') fil.appendChild(el('li', 'st120-signal', '[Signal : enregistrement du message]'));
      else if (a.action === 'raccrocher') fil.appendChild(el('li', 'st120-signal', '[Fin de l’appel]'));
    });
    fiche = d.fiche || fiche;
    if (d.termine) {
      saisie.hidden = true;
      dire(simStatut, 'Appel simulé terminé : sa fiche est dans la liste des appels (rechargez la page).');
      var lien = el('a', 'ax-btn', 'Voir la fiche de l’appel');
      lien.href = '?vue=appels#appel-' + fiche;
      lien.addEventListener('click', function () { window.location.hash = 'appel-' + fiche; window.location.reload(); });
      simStatut.appendChild(document.createTextNode(' '));
      simStatut.appendChild(lien);
    }
  }
  function tour(corps) {
    corps.fiche = fiche;
    dire(simStatut, 'L’assistante répond…');
    return poster('simulation/tour', corps).then(function (d) { dire(simStatut, ''); consignes(d); })
      .catch(function (x) { dire(simStatut, x.message, true); });
  }
  var demarrer = document.getElementById('st120-sim-demarrer');
  if (demarrer && fil) {
    demarrer.addEventListener('click', function () {
      fil.textContent = '';
      demarrer.disabled = true;
      var horaires = document.getElementById('st120-sim-horaires');
      poster('simulation/demarrer', { ignorer_horaires: !horaires || horaires.checked }).then(function (d) {
        demarrer.disabled = false; saisie.hidden = false; dire(simStatut, ''); consignes(d);
        var t = document.getElementById('st120-sim-texte'); if (t && !d.termine) t.focus();
      }).catch(function (x) { demarrer.disabled = false; dire(simStatut, x.message, true); });
    });
    var texte = document.getElementById('st120-sim-texte');
    var envoyer = function () {
      var v = (texte.value || '').trim();
      ligne('appelant', v || '(silence)');
      texte.value = '';
      tour({ texte: v });
    };
    document.getElementById('st120-sim-envoyer').addEventListener('click', envoyer);
    texte.addEventListener('keydown', function (ev) { if (ev.key === 'Enter') { ev.preventDefault(); envoyer(); } });
    Array.prototype.forEach.call(racine.querySelectorAll('[data-st120-touche]'), function (b) {
      b.addEventListener('click', function () { var c = b.getAttribute('data-st120-touche'); ligne('appelant', 'Touche ' + c); tour({ chiffres: c }); });
    });
    document.getElementById('st120-sim-raccrocher').addEventListener('click', function () { tour({ raccrocher: true }); });
    document.getElementById('st120-sim-laisser').addEventListener('click', function () {
      var m = document.getElementById('st120-sim-message');
      ligne('appelant', '[Message] ' + (m.value || ''));
      tour({ message: m.value || '' });
      m.value = '';
    });
  }

  /* ------------------------------------------------------------------ conservation : suppression proposée, jamais automatique */
  var supprimer = document.getElementById('st120-supprimer-audios');
  if (supprimer) {
    supprimer.addEventListener('click', function () {
      var ids = Array.prototype.slice.call(racine.querySelectorAll('[data-st120-echu]:checked')).map(function (c) { return c.getAttribute('data-st120-echu'); });
      if (!ids.length) { dire(statut, 'Cochez au moins un message.', true); return; }
      if (!window.confirm('Supprimer définitivement l’audio de ' + ids.length + ' message(s) ? Les transcriptions et les fiches sont gardées.')) return;
      supprimer.disabled = true;
      poster('conservation/supprimer', { messages: ids, confirme: true }).then(apres)
        .catch(function (x) { supprimer.disabled = false; dire(statut, x.message, true); });
    });
  }

  /* ------------------------------------------------------------------ appeler */
  var numero = document.getElementById('st120-appeler-numero'), tel = document.getElementById('st120-appeler-tel');
  if (numero && tel) {
    numero.addEventListener('input', function () { tel.setAttribute('href', 'tel:' + (numero.value || '').replace(/[^0-9+]/g, '')); });
  }
  var creer = document.getElementById('st120-pg-creer');
  if (creer) {
    creer.addEventListener('click', function () {
      var v = function (id) { var n = document.getElementById(id); return n ? n.value : ''; };
      var corps = { contact: v('st120-pg-contact'), numero: v('st120-pg-numero'), nom: v('st120-pg-nom'), dossier: v('st120-pg-dossier'),
        objet: v('st120-pg-objet'), precision: v('st120-pg-precision'), texte: v('st120-pg-texte'), date: v('st120-pg-date'),
        debut: v('st120-pg-debut'), fin: v('st120-pg-fin'), essais: v('st120-pg-essais') };
      var z = document.getElementById('st120-pg-statut');
      creer.disabled = true;
      dire(z, 'Enregistrement…');
      poster('programme/creer', corps).then(apres).catch(function (x) { creer.disabled = false; dire(z, x.message, true); });
    });
  }

  /* ------------------------------------------------------------------ réglages du standard */
  var reglages = document.getElementById('st120-reglages');
  var enregistrer = document.getElementById('st120-reglages-enregistrer');
  if (reglages && enregistrer) {
    enregistrer.addEventListener('click', function () {
      var val = function (cle) { var n = reglages.querySelector('[data-st120-r="' + cle + '"]'); return n ? (n.type === 'checkbox' ? n.checked : n.value) : ''; };
      var jours = function (nom) {
        return Array.prototype.slice.call(reglages.querySelectorAll('[data-st120-jour="' + nom + '"]:checked')).map(function (c) { return Number(c.value); });
      };
      var corps = {
        version: Number(reglages.getAttribute('data-version') || '0'), nom_cabinet: val('nom_cabinet'),
        informations: { adresse: val('informations.adresse'), horaires: val('informations.horaires'), acces: val('informations.acces'), pieces: val('informations.pieces') },
        ouverture: { jours: jours('ouverture'), plages: [[val('plage0.debut'), val('plage0.fin')], [val('plage1.debut'), val('plage1.fin')]] },
        appels_sortants: { jours: jours('sortants'), debut: val('sortants.debut'), fin: val('sortants.fin') },
        message_accueil: val('message_accueil'),
        regles_urgence: Array.prototype.slice.call(reglages.querySelectorAll('[data-st120-regle]:checked')).map(function (c) { return c.getAttribute('data-st120-regle'); }),
        mots_urgence: val('mots_urgence'),
        notification: { talk: val('notification.talk'), courriel: val('notification.courriel'), sms: val('notification.sms'), sms_numero: val('notification.sms_numero') },
        conservation_jours: Number(val('conservation_jours')), audio_export: val('audio_export')
      };
      var z = document.getElementById('st120-reglages-statut');
      enregistrer.disabled = true;
      dire(z, 'Enregistrement…');
      poster('reglages', corps).then(apres).catch(function (x) { enregistrer.disabled = false; dire(z, x.message, true); });
    });
  }
})();
