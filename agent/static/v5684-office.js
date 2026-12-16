/* 5.6.84 : panneau à côté de l'éditeur. Trois états séparés : observé, proposé, enregistré. Texte échappé par textContent ; rien de ce qui vient d'un modèle n'est interprété comme du HTML. */
(function () {
  'use strict';
  var panel = document.getElementById('ax-office-panel');
  if (!panel) return;
  var boot = JSON.parse(document.getElementById('ax-office-boot').textContent);
  var prefix = (document.querySelector('meta[name="axiorhub-prefix"]') || {}).content || '';
  var documentId = '', csrf = (document.querySelector('meta[name="axiorhub-csrf"]') || {}).content || '';
  var fingerprint = '';

  function api(route, body) {
    var options = {credentials: 'same-origin', headers: {'Content-Type': 'application/json', 'X-CSRF-Token': csrf}};
    if (body) { options.method = 'POST'; options.body = JSON.stringify(body); }
    return fetch(prefix + '/api440/m5684/' + route, options).then(function (r) { return r.json(); });
  }
  function el(tag, cls, text) { var n = document.createElement(tag); if (cls) n.className = cls; if (text !== undefined) n.textContent = text; return n; }
  function button(label, fn) { var b = el('button', 'ax-btn ghost', label); b.type = 'button'; b.addEventListener('click', fn); return b; }
  // 5.6.122 (lot RW1) : « Demander à l'IA » — instruction libre sur le document ouvert ; la zone est hors du panneau redessiné (saisie et
  // curseur conservés) ; les propositions arrivent dans « Propositions », à appliquer ou rejeter une à une, en modifications suivies.
  var demande = null;
  function zoneInstruction() {
    if (demande || !panel.parentNode) return;
    demande = el('form', 'o122-demande');
    demande.setAttribute('aria-label', 'Demander à l’IA');
    var label = el('label', 'o122-label', 'Demander à l’IA');
    var zone = el('textarea'); zone.rows = 3; zone.maxLength = 2000; zone.name = 'instruction';
    zone.placeholder = 'Ex. : ajoute une clause de confidentialité renforcée ; vérifie que le formulaire de rétractation est annexé et ajoute-le si besoin';
    label.appendChild(zone);
    var envoyer = el('button', 'ax-btn', 'Proposer les modifications'); envoyer.type = 'submit';
    var etat = el('p', 'ax-muted o122-etat'); etat.setAttribute('role', 'status'); etat.setAttribute('aria-live', 'polite');
    demande.appendChild(label); demande.appendChild(envoyer); demande.appendChild(etat);
    demande.appendChild(el('p', 'ax-muted', 'Rien n’est écrit sans votre clic « Appliquer » ; chaque modification apparaît en suivi des modifications.'));
    demande.addEventListener('submit', function (ev) {
      ev.preventDefault();
      var texte = zone.value.trim();
      if (texte.length < 3) { etat.textContent = 'Écrivez votre instruction.'; zone.focus(); return; }
      envoyer.disabled = true; etat.textContent = 'Préparation des propositions…';
      api('office/instruction', {document: documentId, instruction: texte}).then(function (r) {
        etat.textContent = r && r.error ? (r.message || r.error) : (r.message || 'Instruction transmise.');
        if (r && !r.error) zone.value = '';
        refresh();
      }).catch(function () { etat.textContent = 'Instruction non transmise : réessayez.'; }).then(function () { envoyer.disabled = false; });
    });
    zone.addEventListener('keydown', function (ev) { if (ev.key === 'Enter' && (ev.ctrlKey || ev.metaKey)) { ev.preventDefault(); envoyer.click(); } });
    panel.parentNode.insertBefore(demande, panel);
  }
  function apercu(t) { t = String(t || ''); return t.length > 90 ? t.slice(0, 87) + '…' : t; }

  function act(route, extra) { api(route, Object.assign({document: documentId}, extra)).then(function (r) { if (r && r.error) alert(r.message || r.error); refresh(); }); }

  function render(s) {
    zoneInstruction();
    panel.hidden = false;
    panel.textContent = '';
    panel.appendChild(el('h2', '', 'État du document'));
    var dl = el('dl', 'o84-state');
    function row(a, b) { dl.appendChild(el('dt', '', a)); dl.appendChild(el('dd', '', b)); }
    var obs = s.observed;
    row('Observé', obs ? (obs.recent ? 'révision ' + obs.revision : 'pas d’observation récente') : 'observation inactive');
    var a = s.analysis;
    row('Analyse', !a ? 'aucune' : ({queued: 'en attente', running: 'en cours', ready: 'prête', stale: 'périmée', partial: 'partielle', cancelled: 'annulée', failed: 'échec'})[a.status] || a.status);
    var save = s.save || {};
    row('Enregistré', save.state === 'verified' ? 'à ' + String(save.at || '').slice(11, 16) + ', vérifié' : (save.label || 'aucun enregistrement'));
    panel.appendChild(dl);
    if (save.state === 'failed') panel.appendChild(el('p', 'c5637-alert', 'Échec de l’enregistrement : ' + (save.error || '') + '. Utilisez « Télécharger comme » si le problème persiste.'));
    if (save.conflict_path) panel.appendChild(el('p', 'c5637-alert', 'Conflit : une copie a été enregistrée à côté du fichier.'));
    if (s.participants > 1) panel.appendChild(el('p', 'ax-muted', s.participants + ' personnes dans le document : aucune écriture automatique.'));
    (s.limites || []).forEach(function (l) { panel.appendChild(el('p', 'c5637-alert', l)); });
    if (!s.flags.observation) { panel.appendChild(el('p', 'ax-muted', 'Observation désactivée dans Paramètres.')); return; }
    var mode = el('label', '', 'Mode ');
    var select = el('select');
    [['observe', 'Observer'], ['propose', 'Proposer'], ['draft_authorized', 'Rédiger en autonomie']].forEach(function (o) { var op = el('option', '', o[1]); op.value = o[0]; op.selected = s.mode === o[0]; select.appendChild(op); });
    select.addEventListener('change', function () { act('office/mode', {mode: select.value}); });
    mode.appendChild(select);
    panel.appendChild(mode);
    var row2 = el('p');
    row2.appendChild(button(s.paused ? 'Reprendre' : 'Pause', function () { act('office/pause', {on: s.paused ? '' : '1'}); }));
    row2.appendChild(button(s.cancelled ? 'Réactiver' : 'Annuler', function () { act(s.cancelled ? 'office/reprendre' : 'office/annuler', {}); }));
    panel.appendChild(row2);
    if (a && a.result && a.result.instruction && (a.status === 'failed' || a.status === 'stale')) panel.appendChild(el('p', 'c5637-alert', a.result.summary || 'Instruction non traitée.'));
    if (a && a.result && a.instruction && (a.status === 'queued' || a.status === 'running')) panel.appendChild(el('p', 'ax-muted', 'Instruction en cours de traitement : « ' + a.instruction + ' »'));
    if (a && a.result && (a.status === 'ready' || a.status === 'partial')) {
      panel.appendChild(el('h2', '', a.result.instruction ? 'Réponse à votre instruction' : 'Ce que cela change'));
      if (a.instruction) panel.appendChild(el('p', 'ax-muted o122-instruction', '« ' + a.instruction + ' »'));
      if (a.result.summary) panel.appendChild(el('p', '', a.result.summary));
      (a.result.limites || []).forEach(function (l) { panel.appendChild(el('p', 'ax-muted', l)); });
      (a.result.impacts || []).forEach(function (i) { panel.appendChild(el('p', '', (i.needs_decision ? 'À décider : ' : '') + i.summary)); });
    }
    panel.appendChild(el('h2', '', 'Propositions'));
    if (!s.proposals.length) panel.appendChild(el('p', 'ax-muted', 'Aucune proposition en attente.'));
    s.proposals.forEach(function (p) {
      var box = el('div', 'o84-diff');
      p.operations.forEach(function (o, i) {
        var line = el('p'), action = (p.actions || [])[i] || 'replace_text';
        if (action === 'insert_after_block') { line.appendChild(el('span', 'ax-muted', 'Insérer après « ' + apercu(o.avant) + ' » : ')); line.appendChild(el('ins', 'o122-insertion', o.apres)); }
        else if (action === 'add_comment') { line.appendChild(el('span', 'ax-muted', 'Commentaire sur « ' + apercu(o.avant) + ' » : ')); line.appendChild(el('span', '', o.apres)); }
        else { line.appendChild(el('del', '', o.avant)); line.appendChild(document.createTextNode(' → ')); line.appendChild(el('ins', '', o.apres)); }
        box.appendChild(line);
      });
      if (p.reason) box.appendChild(el('p', 'ax-muted', p.reason));
      if (p.suivi) box.appendChild(el('p', 'ax-muted', 'Sera écrit en modification suivie.'));
      if (p.state === 'proposed') {
        box.appendChild(button('Appliquer', function () { act('office/decision', {commande: p.command_id, decision: 'appliquer'}); }));
        box.appendChild(button('Rejeter', function () { act('office/decision', {commande: p.command_id, decision: 'rejeter'}); }));
      } else box.appendChild(el('p', 'ax-muted', 'Application en cours…'));
      panel.appendChild(box);
    });
    var done = s.history.filter(function (h) { return h.state === 'applied' && h.origin === 'ia'; });
    if (done.length) {
      panel.appendChild(el('h2', '', 'Appliquées'));
      done.slice(0, 5).forEach(function (h) {
        var box = el('div', 'o84-diff');
        box.appendChild(el('p', '', h.operations.map(function (o) { return o.apres; }).join(' ; ')));
        if ((h.actions || ['replace_text']).indexOf('replace_text') >= 0) box.appendChild(button('Revenir en arrière', function () { act('office/retour', {commande: h.command_id}); }));
        else box.appendChild(el('p', 'ax-muted', 'Pour retirer cette insertion, refusez la modification suivie dans le document.'));
        panel.appendChild(box);
      });
    }
  }

  function refresh() {
    if (!documentId) return;
    api('office/panel?document=' + encodeURIComponent(documentId)).then(function (s) {
      if (!s || s.error) return;
      var mark = JSON.stringify(s);
      if (mark !== fingerprint) { fingerprint = mark; render(s); }
    }).catch(function () {});
  }
  window.addEventListener('ax-office-opened', function (ev) { documentId = ev.detail.document_id; refresh(); setInterval(refresh, 3000); });
  if (window.axOfficeOpened) { documentId = window.axOfficeOpened; refresh(); setInterval(refresh, 3000); }
  void boot;
}());
