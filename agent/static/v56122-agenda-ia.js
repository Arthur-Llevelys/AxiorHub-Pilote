/* AxiorHub 5.6.122 (lot AGD) — « inscris dans mon agenda … » : l'assistant inscrit vraiment l'événement, même avec un petit modèle local.
   Avant l'envoi d'une instruction du panneau (Envoyer, Ctrl+Entrée, Réponse rapide, dictée), une demande qui RESSEMBLE à une inscription est
   d'abord soumise au service (m56122/agenda-ia/proposer : règles, aucun modèle). Si c'en est une, une carte compacte « Événement à inscrire »
   (titre, date, heure, durée, agenda, dossier, notes) remplace la mission ; rien n'est enregistré avant le clic « Inscrire dans l'agenda »,
   qui passe par la route existante de l'agenda (m5689/agenda/evenements : CSRF, droits, clé d'idempotence). Un événement local se défait
   (« Annuler l'inscription »). Sinon, ou sur « Ce n'est pas une inscription », la demande part normalement. Textes insérés par nœuds texte. */
(function () {
  'use strict';
  if (window.axh56122ag) return;
  var meta = function (n) { return (document.querySelector('meta[name="' + n + '"]') || {}).content || ''; };
  var prefix = meta('axiorhub-prefix'), csrf = meta('axiorhub-csrf');
  // repérage grossier côté navigateur (le service décide) : un verbe d'inscription et l'agenda, ou « fixe un rendez-vous »
  var INDICE = /(agenda|calendrier|planning|calendar|diary|kalender|calendario)|^\s*(?:merci de |peux-tu |pouvez-vous |veuillez )?(?:fixe|programme|planifie|cale|bloque|ajoute|cr[ée]e|r[ée]serve|pr[ée]vois)r?z?\s+(?:moi\s+)?(?:un|une|le|la|l’|l')?\s*(?:nouveau |nouvel |nouvelle )?(?:rendez|rdv|r[ée]union|[ée]v[ée]nement|audience|rappel|cr[ée]neau|visio|appel)/i;
  var DUREES = [[15, '15 min'], [30, '30 min'], [45, '45 min'], [60, '1 h'], [90, '1 h 30'], [120, '2 h'], [180, '3 h'], [240, '4 h']];

  function el(tag, attrs, children) {
    var node = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      if (k === 'text') node.textContent = attrs[k];
      else if (k === 'class') node.className = attrs[k];
      else if (attrs[k] !== null && attrs[k] !== undefined && attrs[k] !== false) node.setAttribute(k, attrs[k] === true ? '' : attrs[k]);
    });
    (children || []).forEach(function (c) { if (c) node.appendChild(typeof c === 'string' ? document.createTextNode(c) : c); });
    return node;
  }
  function poster(chemin, corps) {
    return fetch(prefix + '/api440/' + chemin, { method: 'POST', credentials: 'same-origin', cache: 'no-store',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }, body: JSON.stringify(corps) }).then(function (r) {
      return r.json().catch(function () { return { error: 'reponse_invalide', message: 'Réponse inattendue du serveur.' }; }).then(function (d) {
        if (r.status === 401) throw new Error('Votre session a expiré : reconnectez-vous.');
        if (d && d.error) { var x = new Error(d.message || 'Une erreur est survenue.'); x.code = d.error; x.statut = r.status; throw x; }
        d.__status = r.status; return d;
      });
    });
  }
  function cle() {
    if (window.crypto && window.crypto.randomUUID) return window.crypto.randomUUID().replace(/-/g, '');
    var a = new Uint8Array(16); window.crypto.getRandomValues(a);
    return Array.prototype.map.call(a, function (x) { return ('0' + x.toString(16)).slice(-2); }).join('');
  }
  function dateLisible(iso, heure, journee) {
    try {
      var p = iso.split('-'), d = new Date(+p[0], +p[1] - 1, +p[2]);
      var t = d.toLocaleDateString('fr-FR', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' });
      return journee ? t + ' (journée entière)' : t + ', ' + heure.replace(':', ' h ');
    } catch (e) { return iso + (journee ? '' : ' ' + heure); }
  }

  function installer() {
    var dock = document.querySelector('#ws-ai-dock');
    if (!dock) return;
    var question = dock.querySelector('#ws-ai-question'), matter = dock.querySelector('#ws-ai-matter');
    var history = dock.querySelector('#ws-ai-history'), status = dock.querySelector('#ws-ai-status'), general = dock.querySelector('#ws-ai-general');
    if (!question || !history) return;
    var passer = false;     // envoi normal demandé (« Ce n'est pas une inscription » ou service indisponible)
    var enCours = false;
    function note(t) { if (status) status.textContent = t; }

    function relancer(bouton) {
      passer = true;
      try { bouton.click(); } finally { passer = false; }
    }

    function carte(texte, v, bouton) {
      var p = v.proposition || {};
      var c = { texte: texte, cle: cle() };
      var titre = el('input', { type: 'text', name: 'titre', maxlength: '200', required: true, value: p.titre || '' });
      var jour = el('input', { type: 'date', name: 'date', required: true, value: p.date || '' });
      var heure = el('input', { type: 'time', name: 'heure', step: '300', value: p.heure || '09:00' });
      var duree = el('select', { name: 'duree' });
      DUREES.forEach(function (d) { duree.appendChild(el('option', { value: String(d[0]), text: d[1] })); });
      duree.appendChild(el('option', { value: 'journee', text: 'Journée entière' }));
      duree.value = p.journee_entiere ? 'journee' : String(p.duree_minutes || 30);
      if (!duree.value) duree.value = '30';
      duree.addEventListener('change', function () { heure.disabled = duree.value === 'journee'; });
      var agenda = el('select', { name: 'calendrier' });
      (v.calendriers || [{ id: 'local', libelle: 'Agenda personnel (local)' }]).forEach(function (x) { agenda.appendChild(el('option', { value: x.id, text: x.libelle })); });
      agenda.value = p.calendrier || 'local';
      var notes = el('textarea', { name: 'notes', rows: '3', maxlength: '2000' }); notes.value = p.notes || '';
      var lieu = el('input', { type: 'text', name: 'lieu', maxlength: '200', value: p.lieu || '' });
      var inscrire = el('button', { type: 'submit', 'class': 'ax-btn primary', 'data-ag122': 'inscrire', text: 'Inscrire dans l’agenda' });
      var pasCa = el('button', { type: 'button', 'class': 'ax-btn ghost', 'data-ag122': 'envoyer', text: 'Ce n’est pas une inscription',
                                 title: 'Envoyer la demande à l’assistant comme d’habitude' });
      var etat = el('p', { 'class': 'ag122-etat', role: 'status', 'aria-live': 'polite' });
      var verifier = (v.a_verifier || []).length ? el('p', { 'class': 'ag122-verifier', text: v.a_verifier.join(' ') }) : null;
      var dossier = p.dossier ? el('p', { 'class': 'ag122-dossier' }, [el('strong', { text: 'Dossier : ' }), p.dossier_libelle || p.dossier]) : null;
      var form = el('form', { 'class': 'ag122-form', novalidate: true }, [
        el('label', { 'class': 'ag122-titre' }, ['Titre', titre]),
        el('div', { 'class': 'ag122-ligne' }, [el('label', {}, ['Date', jour]), el('label', {}, ['Heure', heure]), el('label', {}, ['Durée', duree])]),
        el('label', { 'class': 'ag122-agenda' }, ['Agenda', agenda]),
        dossier, verifier,
        el('details', { 'class': 'ag122-plus' }, [el('summary', { text: 'Lieu et notes' }), el('label', {}, ['Lieu', lieu]), el('label', {}, ['Notes', notes])]),
        el('div', { 'class': 'ag122-actions' }, [inscrire, pasCa]), etat]);
      var court = texte.length > 160 ? texte.slice(0, 157) + '…' : texte;
      var suites = el('div', { 'class': 'ag122-suites', hidden: true });
      c.carte = el('article', { 'class': 'ws-ai-turn ag122-carte', 'data-ag122-etat': 'proposition', 'aria-label': 'Événement à inscrire' }, [
        el('p', { 'class': 'ws-ai-turn-me ag122-question', title: texte }, [el('span', { 'class': 'ag122-badge', text: 'Agenda' }), ' ' + court]),
        form, suites]);
      heure.disabled = duree.value === 'journee';

      (v.suites || []).forEach(function (s) {
        var b = el('button', { type: 'button', 'class': 'ax-btn ghost', 'data-ag122-suite': s.type, text: s.libelle,
                               title: 'Mettre cette demande dans la zone de saisie (rien n’est envoyé)' });
        b.addEventListener('click', function () {
          question.value = s.instruction; question.dispatchEvent(new Event('input', { bubbles: true }));
          question.focus({ preventScroll: true }); note('Demande prête dans la zone de saisie : relisez-la puis envoyez-la.');
        });
        suites.appendChild(b);
      });
      if (suites.childNodes.length) suites.insertBefore(el('span', { 'class': 'ag122-ensuite', text: 'Ensuite :' }), suites.firstChild);

      pasCa.addEventListener('click', function () {
        c.carte.remove();
        question.value = texte; question.dispatchEvent(new Event('input', { bubbles: true }));
        relancer(bouton);
      });
      form.addEventListener('submit', function (ev) {
        ev.preventDefault();
        if (c.envoi) return;
        if (titre.value.trim().length < 2) { etat.textContent = 'Indiquez un titre.'; titre.focus(); return; }
        if (!/^\d{4}-\d{2}-\d{2}$/.test(jour.value)) { etat.textContent = 'Indiquez la date.'; jour.focus(); return; }
        var journee = duree.value === 'journee';
        if (!journee && !/^\d{2}:\d{2}$/.test(heure.value)) { etat.textContent = 'Indiquez l’heure.'; heure.focus(); return; }
        var corps = { cle: c.cle, objet: 'evenement', titre: titre.value.trim(), calendrier: agenda.value, dossier: p.dossier || '',
                      lieu: lieu.value.trim(), notes: notes.value.trim(), nature: p.nature || 'autre', visio: 'sans' };
        if (journee) { corps.journee_entiere = true; corps.debut = jour.value; corps.jours = 1; }
        else { corps.debut = jour.value + 'T' + heure.value; corps.duree_minutes = parseInt(duree.value, 10) || 30; }
        c.envoi = true; inscrire.disabled = true; pasCa.disabled = true; etat.textContent = 'Inscription…';
        poster('m5689/agenda/evenements', corps).then(function (r) {
          c.carte.setAttribute('data-ag122-etat', 'inscrit');
          c.evenement = r.evenement_id || '';
          var resume = el('div', { 'class': 'ag122-fait' }, [
            el('p', { 'class': 'ag122-ok' }, [el('strong', { text: '✓ Inscrit : ' }), corps.titre]),
            el('p', { 'class': 'ag122-quand', text: dateLisible(jour.value, heure.value, journee) + ' · ' + agenda.options[agenda.selectedIndex].text }),
            el('p', { 'class': 'ag122-etat', role: 'status', text: r.message || 'Événement enregistré.' })]);
          var actions = el('div', { 'class': 'ag122-actions' }, [el('a', { 'class': 'ax-btn ghost', href: prefix + '/agenda', text: 'Ouvrir l’agenda' })]);
          if (agenda.value === 'local' && c.evenement && c.evenement.indexOf('distant:') !== 0) {
            var annuler = el('button', { type: 'button', 'class': 'ax-btn ghost', 'data-ag122': 'annuler', text: 'Annuler l’inscription' });
            annuler.addEventListener('click', function () {
              annuler.disabled = true;
              poster('m5634/agenda/annuler', { id: c.evenement, portee: 'occurrence' }).then(function (a) {
                c.carte.setAttribute('data-ag122-etat', 'annule');
                resume.querySelector('.ag122-ok').replaceChildren(el('strong', { text: 'Inscription annulée : ' }), corps.titre);
                resume.querySelector('.ag122-etat').textContent = a.message || 'Événement annulé.';
                annuler.remove();
              }).catch(function (e) { annuler.disabled = false; resume.querySelector('.ag122-etat').textContent = e.message; });
            });
            actions.appendChild(annuler);
          }
          resume.appendChild(actions);
          form.replaceWith(resume);
          if (suites.childNodes.length) suites.hidden = false;
          note('Événement inscrit dans l’agenda.');
        }).catch(function (e) {
          c.envoi = false; inscrire.disabled = false; pasCa.disabled = false;
          etat.textContent = e.message;   // la saisie est conservée ; même clé au prochain essai
          if (e.code === 'cle_idempotence_deja_utilisee') c.cle = cle();
        });
      });
      history.prepend(c.carte);
      while (history.children.length > 30) history.lastChild.remove();
      c.carte.scrollIntoView({ block: 'nearest' });
      titre.focus({ preventScroll: true });
      return c;
    }

    function intercepter(ev) {
      var bouton = ev.target && ev.target.closest && ev.target.closest('#ws-ai-send, #ws-ai-rapide');
      if (!bouton || passer || !dock.contains(bouton)) return;
      var texte = (question.value || '').trim();
      if (texte.length < 6 || !INDICE.test(texte)) return;
      ev.preventDefault(); ev.stopImmediatePropagation(); ev.stopPropagation();
      if (enCours) return;
      enCours = true;
      var estGeneral = !!general && general.getAttribute('aria-pressed') === 'true';
      var dossier = estGeneral || !matter ? '' : (matter.value || '');
      note('Lecture de la demande…');
      poster('m56122/agenda-ia/proposer', { texte: texte, dossier: dossier }).then(function (v) {
        enCours = false;
        if (!v.agenda) { note(''); relancer(bouton); return; }
        if (question.value.trim() === texte) { question.value = ''; question.dispatchEvent(new Event('input', { bubbles: true })); }
        carte(texte, v, bouton);
        note('Événement prêt : vérifiez-le puis cliquez sur « Inscrire dans l’agenda ».');
      }).catch(function () {
        enCours = false; note('');
        relancer(bouton);      // service indisponible : la demande part comme d'habitude, rien n'est perdu
      });
    }
    window.addEventListener('click', intercepter, true);
    window.axh56122ag = { intercepter: intercepter };
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', installer); else installer();
})();
