/* AxiorHub 5.6.122 (AD13) — volet du complément Outlook. Le message n'est lu qu'au clic ; rien n'est envoyé : la réponse préparée s'ouvre
   dans le formulaire de réponse d'Outlook, que l'avocat relit et envoie lui-même. */
(function () {
  'use strict';
  var meta = function (n) { var m = document.querySelector('meta[name="' + n + '"]'); return m ? m.getAttribute('content') : ''; };
  var prefix = meta('axiorhub-prefix'), csrf = meta('axiorhub-csrf');
  var $ = function (id) { return document.getElementById(id); };
  var inOutlook = false, lu = null;

  function status(text, bad) { var s = $('o-status'); s.textContent = text || ''; s.className = bad ? 'bad' : ''; }
  function api(route, body) {
    var opts = body === undefined ? { credentials: 'same-origin', headers: { Accept: 'application/json' } } : {
      method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf, Accept: 'application/json' },
      body: JSON.stringify(body) };
    return fetch(prefix + '/api440/m5636/' + route, opts).then(function (r) {
      return r.json().catch(function () { return { error: 'reponse_invalide', message: 'Réponse inattendue du serveur (reliez ce volet au poste ou reconnectez-vous).' }; });
    }).then(function (d) { if (d && d.error) { throw new Error(d.message || d.error); } return d; });
  }
  function el(tag, attrs, kids) {
    var n = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) { if (k === 'text') { n.textContent = attrs[k]; } else { n.setAttribute(k, attrs[k]); } });
    (kids || []).forEach(function (c) { if (c) { n.appendChild(c); } });
    return n;
  }
  function adresses(liste) { return (liste || []).map(function (a) { return a && a.emailAddress; }).filter(Boolean); }

  function lireMessage() {
    if (!inOutlook) { return Promise.reject(new Error('Disponible seulement dans Outlook.')); }
    var item = window.Office.context.mailbox.item;
    if (!item) { return Promise.reject(new Error('Ouvrez un message dans Outlook.')); }
    return new Promise(function (resolve, reject) {
      item.body.getAsync(window.Office.CoercionType.Text, function (res) {
        if (res.status !== window.Office.AsyncResultStatus.Succeeded) { reject(new Error('Outlook n’a pas donné le texte du message.')); return; }
        var recu = item.dateTimeCreated ? new Date(item.dateTimeCreated) : null;
        resolve({ objet: item.subject || '', de: item.from ? item.from.emailAddress : '', a: adresses(item.to), cc: adresses(item.cc),
                  message_id: item.internetMessageId || '', recu: recu ? recu.toISOString().slice(0, 10) : '', texte: res.value || '' });
      });
    });
  }

  function afficherDossier(r) {
    var box = $('o-dossier'); box.textContent = '';
    if (r.dossier) {
      box.appendChild(el('p', {}, [el('strong', { text: r.libelle }), document.createTextNode(' — ' + r.confiance + ' : ' + r.raison)]));
      $('o-matter').value = r.dossier;
    } else {
      box.appendChild(el('p', { 'class': 'w-note', text: 'Aucun dossier désigné (' + r.raison + ') : choisissez-le dans la liste.' }));
    }
    (r.candidats || []).forEach(function (c) {
      var b = el('button', { type: 'button', 'class': 'w-btn ghost', text: c.libelle });
      b.addEventListener('click', function () { $('o-matter').value = c.id; status('Dossier choisi.'); });
      box.appendChild(b);
    });
  }
  function afficherDates(dates) {
    var box = $('o-dates'); box.textContent = '';
    if (!dates.length) { box.appendChild(el('p', { 'class': 'w-note', text: 'Aucune date ni aucun délai écrit dans ce message.' })); return; }
    dates.forEach(function (d) {
      box.appendChild(el('div', { 'class': 'w-edit' }, [el('strong', { text: d.date + ' — ' + d.nature }), el('p', { 'class': 'w-note', text: d.phrase })]));
    });
    box.appendChild(el('p', { 'class': 'w-note', text: 'À vérifier avant toute inscription : rien n’est inscrit dans l’agenda par ce volet.' }));
  }

  function analyser() {
    status('Lecture du message…');
    lireMessage().then(function (m) { lu = m; return api('office/outlook-analyser', m); }).then(function (r) {
      afficherDossier(r); afficherDates(r.dates || []); status('Message lu.');
    }).catch(function (e) { status(e.message, true); });
  }
  function repondre() {
    var box = $('o-reponse'); box.textContent = '';
    status('Préparation de la réponse…');
    (lu ? Promise.resolve(lu) : lireMessage()).then(function (m) {
      lu = m;
      return api('office/outlook-repondre', { objet: m.objet, texte: m.texte, consigne: $('o-consigne').value, matter: $('o-matter').value });
    }).then(function (r) {
      var ouvrir = el('button', { type: 'button', 'class': 'w-btn', text: 'Ouvrir dans la réponse Outlook' });
      box.appendChild(el('pre', { 'class': 'w-proposal', text: r.texte }));
      if (r.points && r.points.length) {
        box.appendChild(el('ul', {}, r.points.map(function (p) { return el('li', { text: p }); })));
      }
      box.appendChild(ouvrir);
      ouvrir.addEventListener('click', function () {
        if (!inOutlook) { status('Disponible seulement dans Outlook.', true); return; }
        window.Office.context.mailbox.item.displayReplyForm(r.texte);   // formulaire de réponse : l'avocat relit et envoie lui-même
        status('Réponse ouverte dans Outlook : relisez-la avant de l’envoyer.');
      });
      status('Réponse préparée (rien n’est envoyé).');
    }).catch(function (e) { status(e.message, true); });
  }

  function boot() {
    api('office/contexte').then(function (c) {
      c.matters.forEach(function (m) { $('o-matter').appendChild(el('option', { value: m.id, text: m.label })); });
    }).catch(function (e) { status(e.message, true); });
    $('o-analyser').addEventListener('click', analyser);
    $('o-repondre').addEventListener('click', repondre);
  }
  if (window.Office && window.Office.onReady) {
    window.Office.onReady(function (info) { inOutlook = !!(info && info.host === window.Office.HostType.Outlook); $('o-outside').hidden = inOutlook; boot(); });
  } else {
    document.addEventListener('DOMContentLoaded', function () { $('o-outside').hidden = false; boot(); });
  }
}());
