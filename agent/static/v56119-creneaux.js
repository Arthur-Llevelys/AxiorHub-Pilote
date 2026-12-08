/* AxiorHub 5.6.119 (C8.1) — Agenda › « Placer mes tâches ».
   Point d'ancrage : [data-v56119-creneaux] (rendu par creneaux56119.page_html). « Proposer des créneaux » lit la proposition
   (GET /api440/m56119/creneaux/proposer : aucune écriture) ; la personne coche ses lignes ; « Réserver ces créneaux » envoie les seules lignes
   cochées (POST /api440/m56119/creneaux/reserver, clé d'écran : un double clic ne réserve rien deux fois). Rien n'est coché d'avance.
   Aucun HTML venant du serveur : tout passe par textContent. */
(function (root) {
  'use strict';
  if (root.axiorhubCreneaux56119) { return; }
  root.axiorhubCreneaux56119 = true;
  var document = root.document;
  function meta(n) { var m = document.querySelector('meta[name="' + n + '"]'); return m ? m.getAttribute('content') : ''; }
  function config() { try { return JSON.parse((document.querySelector('#ws-ai-config') || {}).textContent || '{}'); } catch (e) { return {}; } }
  var cfg = config();
  var prefix = cfg.prefix || meta('axiorhub-prefix') || '', csrf = cfg.csrf || meta('axiorhub-csrf') || '';

  function el(tag, attrs, enfants) {
    var x = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      var v = attrs[k];
      if (k === 'text') { x.textContent = v; } else if (v !== null && v !== undefined && v !== false) { x.setAttribute(k, v === true ? '' : v); }
    });
    (enfants || []).forEach(function (c) { if (c) { x.appendChild(typeof c === 'string' ? document.createTextNode(c) : c); } });
    return x;
  }
  function api(chemin, corps) {
    var opts = { method: corps === undefined ? 'GET' : 'POST', credentials: 'same-origin', headers: {} };
    if (corps !== undefined) { opts.headers = { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }; opts.body = JSON.stringify(corps); }
    return fetch(prefix + '/api440/m56119/creneaux/' + chemin, opts).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (d) { return { ok: r.ok, statut: r.status, donnees: d || {} }; });
    }, function () { return { ok: false, statut: 0, donnees: { message: 'Connexion au serveur interrompue : réessayez.' } }; });
  }
  function cle() {
    var o = new Uint8Array(16);
    (root.crypto || root.msCrypto).getRandomValues(o);
    return 'placer-' + Array.prototype.map.call(o, function (b) { return ('0' + b.toString(16)).slice(-2); }).join('');
  }
  function jourFr(iso) { var m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(iso || '')); return m ? m[3] + '/' + m[2] + '/' + m[1] : ''; }
  function duree(min) { var h = Math.floor(min / 60), m = min % 60; return (h ? h + ' h' : '') + (m ? (h ? ' ' : '') + m + ' min' : ''); }

  function ligneTache(t) {
    var details = [];
    if (t.dossier) { details.push('dossier ' + t.dossier); }
    details.push(t.echeance ? 'échéance le ' + jourFr(t.echeance) : 'sans échéance');
    if (t.priorite === 'haute') { details.push('priorité haute'); } else if (t.priorite === 'basse') { details.push('priorité basse'); }
    details.push(duree(t.duree_minutes) + (t.duree_estimee ? ' (estimation de la tâche)' : ' (durée par défaut)'));
    return details.join(' · ');
  }
  function alertes(liste) {
    if (!liste || !liste.length) { return null; }
    return el('p', { 'class': 'c119-alertes' }, liste.map(function (a) { return el('span', { 'class': 'c119-alerte', 'data-code': a.code, text: '⚠ ' + a.message }); }));
  }

  function afficher(zone, etat, d) {
    zone.textContent = '';
    if (d.avertissements && d.avertissements.length) {
      d.avertissements.forEach(function (a) { zone.appendChild(el('p', { 'class': 'c119-avertissement', text: a })); });
    }
    if (d.agendas_lus && d.agendas_lus.length) {
      zone.appendChild(el('p', { 'class': 'ax-muted', text: 'Agendas lus : ' + d.agendas_lus.join(', ') + '. Marge de ' + (d.marge_minutes || 15) + ' minutes autour des rendez-vous et des audiences.' }));
    }
    var props = d.propositions || [];
    if (!props.length) {
      etat.textContent = d.message || 'Aucun créneau à proposer.';
    } else {
      etat.textContent = d.message || '';
      var cleEcran = cle();
      var form = el('form', { 'class': 'c119-liste', 'data-c119-liste': true });
      var table = el('table', { 'class': 'c119-table' });
      var tete = el('thead', {}, [el('tr', {}, [el('th', { scope: 'col', text: 'Réserver' }), el('th', { scope: 'col', text: 'Tâche' }), el('th', { scope: 'col', text: 'Créneau proposé' })])]);
      var corps = el('tbody');
      props.forEach(function (p, i) {
        var id = 'c119-l' + i;
        var case_ = el('input', { type: 'checkbox', id: id, 'data-tache': p.tache.id, 'data-debut': p.debut, 'data-fin': p.fin });
        var tache = el('td', {}, [el('label', { 'for': id, 'class': 'c119-titre', text: p.tache.titre }), el('span', { 'class': 'ax-muted c119-details', text: ligneTache(p.tache) }), alertes(p.alertes)]);
        corps.appendChild(el('tr', { 'data-c119-ligne': p.tache.id }, [el('td', { 'class': 'c119-case' }, [case_]), tache, el('td', { 'class': 'c119-creneau', text: p.libelle })]));
      });
      table.appendChild(tete);
      table.appendChild(corps);
      form.appendChild(el('div', { 'class': 'c119-defile' }, [table]));
      var tout = el('button', { type: 'button', 'class': 'ax-btn ghost', 'data-c119-tout': true, text: 'Tout cocher' });
      var reserver = el('button', { type: 'submit', 'class': 'ax-btn', 'data-c119-reserver': true, text: 'Réserver ces créneaux' });
      form.appendChild(el('p', { 'class': 'c119-actions' }, [tout, reserver]));
      tout.addEventListener('click', function () {
        form.querySelectorAll('input[type=checkbox]').forEach(function (c) { if (!c.disabled) { c.checked = true; } });
      });
      form.addEventListener('submit', function (ev) {
        ev.preventDefault();
        var choix = [];
        form.querySelectorAll('input[type=checkbox]:checked:not(:disabled)').forEach(function (c) {
          choix.push({ tache: c.getAttribute('data-tache'), debut: c.getAttribute('data-debut'), fin: c.getAttribute('data-fin') });
        });
        if (!choix.length) { etat.textContent = 'Cochez au moins une ligne avant de réserver.'; return; }
        reserver.disabled = true;
        etat.textContent = 'Réservation en cours…';
        api('reserver', { choix: choix, cle: cleEcran }).then(function (r) {
          reserver.disabled = false;
          if (!r.ok) {
            var detail = r.donnees.detail && r.donnees.detail.taches ? ' (' + r.donnees.detail.taches.join(', ') + ')' : '';
            etat.textContent = (r.donnees.message || 'Réservation refusée.') + detail;
            return;
          }
          (r.donnees.reserves || []).forEach(function (x) {
            var tr = form.querySelector('[data-c119-ligne="' + x.tache + '"]');
            if (tr) {
              var c = tr.querySelector('input'); c.checked = true; c.disabled = true;
              tr.classList.add('c119-reservee');
              tr.querySelector('.c119-creneau').appendChild(el('span', { 'class': 'c119-reserve', text: ' — réservé' }));
            }
          });
          etat.textContent = r.donnees.message || 'Créneaux réservés.';
        });
      });
      zone.appendChild(form);
    }
    var sans = d.sans_creneau || [];
    if (sans.length) {
      zone.appendChild(el('h3', { text: 'Sans créneau dans la période' }));
      zone.appendChild(el('ul', { 'class': 'c119-sans' }, sans.map(function (s) {
        return el('li', { 'data-tache': s.tache.id }, [el('strong', { text: s.tache.titre }), ' — ' + s.message, alertes(s.alertes)]);
      })));
    }
  }

  function brancher(bloc) {
    if (bloc.getAttribute('data-c119-pret')) { return; }
    bloc.setAttribute('data-c119-pret', '1');
    var form = bloc.querySelector('[data-c119-form]'), etat = bloc.querySelector('[data-c119-etat]'), zone = bloc.querySelector('[data-c119-resultat]');
    form.addEventListener('submit', function (ev) {
      ev.preventDefault();
      var choix = form.querySelector('input[name=periode]:checked');
      var bouton = form.querySelector('button[type=submit]');
      bouton.disabled = true;
      etat.textContent = 'Lecture de votre agenda…';
      zone.textContent = '';
      api('proposer?periode=' + encodeURIComponent(choix ? choix.value : 'cette_semaine')).then(function (r) {
        bouton.disabled = false;
        if (!r.ok) { etat.textContent = r.donnees.message || 'Proposition impossible pour le moment.'; return; }
        afficher(zone, etat, r.donnees);
      });
    });
  }
  function init() { document.querySelectorAll('[data-v56119-creneaux]').forEach(brancher); }
  if (document.readyState === 'loading') { document.addEventListener('DOMContentLoaded', init); } else { init(); }
})(window);
