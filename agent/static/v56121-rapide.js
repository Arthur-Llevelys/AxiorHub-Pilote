/* AxiorHub 5.6.121 (lot RR) — « Réponse rapide » dans le panneau de l'assistant.
   Bouton à doubles flèches (#ws-ai-rapide, juste à gauche d'« Envoyer l'instruction » ; Ctrl+Maj+Entrée dans l'instruction) : la question
   part SANS mission vers le modèle de la réponse rapide (Paramètres › Modèles d'IA) ; la réponse s'écrit en direct dans le fil du panneau
   (même mécanisme de flux que « Rédiger la réponse » : demandes courtes « suivre », « Arrêter » qui coupe le modèle). Sous la réponse :
   « Réponse rapide, à vérifier » et le modèle utilisé ; « Approfondir » relance la même demande par l'envoi normal (mission complète,
   sources et contrôles). Aucune pièce jointe, aucun outil, aucun historique : la question et la fiche résumée du dossier choisi.
   Le texte du modèle est inséré par nœuds texte : aucun HTML venant du serveur n'est injecté. */
(function () {
  'use strict';
  if (window.axh56121rr) return;
  var meta = function (n) { return (document.querySelector('meta[name="' + n + '"]') || {}).content || ''; };
  var prefix = meta('axiorhub-prefix'), csrf = meta('axiorhub-csrf');
  var R = 'm56121/rapide/';
  var MENTION = 'Réponse rapide, à vérifier';

  function el(tag, attrs, children) {
    var node = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      if (k === 'text') node.textContent = attrs[k];
      else if (k === 'class') node.className = attrs[k];
      else if (attrs[k] !== null && attrs[k] !== undefined) node.setAttribute(k, attrs[k]);
    });
    (children || []).forEach(function (c) { if (c) node.appendChild(c); });
    return node;
  }
  function api(name, body, keepalive) {
    var opts = body === undefined ? { credentials: 'same-origin', cache: 'no-store' } : {
      method: 'POST', credentials: 'same-origin', keepalive: !!keepalive,
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }, body: JSON.stringify(body)
    };
    return fetch(prefix + '/api440/' + name, opts).then(function (r) {
      return r.json().catch(function () { return { error: 'reponse_invalide', message: 'Réponse inattendue du serveur.' }; }).then(function (d) {
        if (d && d.error) { var x = new Error(d.message || 'Une erreur est survenue.'); x.statut = r.status; x.code = d.error; x.indisponible = !!d.indisponible; throw x; }
        return d;
      });
    });
  }
  function maintenant() { return (window.performance && performance.now) ? performance.now() : Date.now(); }

  function installer() {
    var dock = document.querySelector('#ws-ai-dock');
    var bouton = dock && dock.querySelector('#ws-ai-rapide');
    if (!bouton) return;
    var question = dock.querySelector('#ws-ai-question'), matter = dock.querySelector('#ws-ai-matter'), send = dock.querySelector('#ws-ai-send');
    var history = dock.querySelector('#ws-ai-history'), status = dock.querySelector('#ws-ai-status'), general = dock.querySelector('#ws-ai-general');
    var gen = 0, courant = null;
    function note(texte) { if (status) status.textContent = texte; }

    // ------------------------------------------------------------ carte de la réponse dans le fil du panneau
    function carte(texteQuestion, dossier, estGeneral) {
      var c = { question: texteQuestion, dossier: dossier, general: estGeneral, id: '', depuis: 0, enCours: true, premier: null, clic: maintenant(), produit: '' };
      c.texte = el('div', { 'class': 'rr121-texte', 'data-rr121-texte': '' });
      c.noeud = document.createTextNode('');
      c.texte.appendChild(c.noeud);
      c.etat = el('p', { 'class': 'rr121-etat', role: 'status', 'aria-live': 'polite', text: 'Réponse rapide en préparation…' });
      c.note = el('p', { 'class': 'rr121-note', hidden: 'hidden' });
      c.mention = el('p', { 'class': 'rr121-mention', text: MENTION });
      c.arreter = el('button', { type: 'button', 'class': 'ax-btn ghost', 'data-rr121': 'arreter', text: 'Arrêter',
                                 title: 'Arrêter la réponse : le texte déjà écrit reste affiché' });
      c.approfondir = el('button', { type: 'button', 'class': 'ax-btn ghost', 'data-rr121': 'approfondir', text: 'Approfondir',
                                     title: 'Relancer la même demande en mission complète (sources et contrôles)' });
      c.carte = el('article', { 'class': 'ws-ai-turn rr121-carte', 'data-rr121-etat': 'preparation', 'aria-label': 'Réponse rapide' }, [
        el('p', { 'class': 'ws-ai-turn-me rr121-question' }, [el('span', { 'class': 'rr121-badge', text: 'Réponse rapide' }), document.createTextNode(' ' + texteQuestion)]),
        c.texte, c.mention, c.note, c.etat, el('div', { 'class': 'rr121-actions' }, [c.arreter, c.approfondir])]);
      c.arreter.addEventListener('click', function () { arreter(c); });
      c.approfondir.addEventListener('click', function () { approfondir(c); });
      if (history) { history.prepend(c.carte); while (history.children.length > 30) history.lastChild.remove(); }
      c.carte.scrollIntoView({ block: 'nearest' });
      return c;
    }
    function etat(c, code, texte) {
      c.carte.setAttribute('data-rr121-etat', code);
      if (texte !== undefined) c.etat.textContent = texte;
      c.arreter.hidden = !c.enCours;
    }
    function ecrire(c, texte) {
      if (!texte) return;
      c.noeud.appendData(texte);
      c.produit += texte;
      if (c.premier === null && /\S/.test(c.produit)) {
        c.premier = Math.round(maintenant() - c.clic);
        c.carte.setAttribute('data-rr121-premier-mot-ms', String(c.premier));
      }
    }

    // ------------------------------------------------------------ demander, suivre, arrêter
    function demander() {
      var texte = (question && question.value || '').trim();
      if (!texte) { note('Écrivez d’abord votre question.'); if (question) question.focus({ preventScroll: true }); return; }
      var estGeneral = !!general && general.getAttribute('aria-pressed') === 'true';
      var dossier = estGeneral || !matter ? '' : matter.value;
      if (courant && courant.enCours) { courant.enCours = false; etat(courant, 'arrete', 'Réponse remplacée par une nouvelle question.'); }
      gen += 1; var g = gen;
      var c = carte(texte, dossier, estGeneral);
      courant = c;
      etat(c, 'preparation');
      note('Réponse rapide en cours…');
      api(R + 'demarrer', { question: texte, dossier: dossier, portee: estGeneral ? 'general' : '' }).then(function (v) {
        if (g !== gen) { api(R + 'arreter', { id: v.id }, true).catch(function () {}); return; }
        c.id = v.id;
        c.carte.setAttribute('data-rr121-session', v.id);
        c.mention.textContent = MENTION + ' · ' + ((v.modele || {}).libelle || 'modèle local');
        if (v.note) { c.note.textContent = v.note; c.note.hidden = false; }
        if (question && question.value.trim() === texte) { question.value = ''; question.dispatchEvent(new Event('input', { bubbles: true })); }
        etat(c, 'ecriture', 'Réponse en cours…');
        suivre(c, g, 0);
      }).catch(function (e) {
        if (g !== gen) return;
        c.enCours = false;
        etat(c, e.indisponible ? 'indisponible' : 'erreur', e.message);
        note(e.message);
      });
    }
    function suivre(c, g, essais) {
      if (g !== gen || !c.enCours) return;
      api(R + 'suivre?id=' + encodeURIComponent(c.id) + '&depuis=' + c.depuis).then(function (v) {
        if (g !== gen || !c.enCours) return;
        if (v.ajout) { ecrire(c, v.ajout); c.depuis = v.longueur; }
        if (v.fini && v.longueur <= c.depuis) { fin(c, v); return; }
        suivre(c, g, 0);
      }).catch(function (e) {
        if (g !== gen || !c.enCours) return;
        if (e.statut || essais >= 5) { c.enCours = false; etat(c, 'erreur', e.message); return; }
        setTimeout(function () { suivre(c, g, essais + 1); }, 800);   // réseau coupé un instant : nouvel essai, rien n'est perdu
      });
    }
    function fin(c, v) {
      c.enCours = false;
      if (v.etat === 'termine') {
        etat(c, 'termine', 'Réponse terminée' + (c.premier !== null ? ' (premier mot en ' + (c.premier / 1000).toFixed(1).replace('.', ',') + ' s)' : '') +
                           '. « Approfondir » pour une réponse sourcée et contrôlée.');
        note('Réponse rapide terminée : à vérifier.');
      } else {
        etat(c, v.indisponible ? 'indisponible' : (v.etat || 'erreur'), v.message || 'Réponse arrêtée.');
        note(v.message || 'Réponse arrêtée.');
      }
    }
    function arreter(c) {
      if (!c.enCours) return;
      c.enCours = false;
      etat(c, 'arret', 'Arrêt…');
      if (!c.id) { etat(c, 'arrete', 'Réponse arrêtée.'); gen += 1; return; }
      api(R + 'arreter', { id: c.id, depuis: c.depuis }).then(function (v) {
        if (v.ajout) ecrire(c, v.ajout);
        etat(c, 'arrete', 'Réponse arrêtée : le texte déjà écrit reste affiché.');
        c.carte.setAttribute('data-rr121-arret', 'fait');
      }).catch(function (e) { etat(c, 'erreur', e.message); });
    }
    // « Approfondir » : la même demande (même dossier, même portée) par l'envoi normal, en mission complète
    function approfondir(c) {
      if (!send || !question) return;
      if (send.disabled) { note('Un envoi est déjà en cours : réessayez dans un instant.'); return; }
      if (c.enCours) arreter(c);
      var estGeneral = !!general && general.getAttribute('aria-pressed') === 'true';
      if (general && estGeneral !== c.general) general.click();
      if (!c.general && matter && matter.value !== c.dossier) {
        if (![].some.call(matter.options, function (o) { return o.value === c.dossier; })) matter.appendChild(new Option(c.dossier, c.dossier));
        matter.value = c.dossier;
        matter.dispatchEvent(new Event('change', { bubbles: true }));
      }
      question.value = c.question;
      question.dispatchEvent(new Event('input', { bubbles: true }));
      c.carte.setAttribute('data-rr121-approfondi', '1');
      c.approfondir.disabled = true;
      c.approfondir.textContent = 'Envoyée en mission';
      send.click();
    }

    bouton.addEventListener('click', demander);
    // Ctrl+Maj+Entrée dans l'instruction : réponse rapide (avant les écouteurs de Ctrl+Entrée, qui enverraient une mission)
    window.addEventListener('keydown', function (ev) {
      if (ev.key !== 'Enter' || !(ev.ctrlKey || ev.metaKey) || !ev.shiftKey || ev.target !== question) return;
      ev.preventDefault(); ev.stopImmediatePropagation(); ev.stopPropagation();
      if (!ev.repeat) bouton.click();
    }, true);
    window.addEventListener('pagehide', function () { if (courant && courant.enCours && courant.id) api(R + 'arreter', { id: courant.id }, true).catch(function () {}); });
    window.axh56121rr = { demander: demander, courant: function () { return courant; } };
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', installer); else installer();
})();
