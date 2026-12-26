/* AxiorHub 5.6.134 — connecteurs personnels. 1) Page « Mes connecteurs » : formulaires data-m134 (cases à cocher, configuration collée, compte).
   2) Cadre « Connecteurs » d'une discussion et de cette page : envoi à confirmer (texte exact), recherche d'un connecteur dans le navigateur, clé.
   GET/POST /api440/m56134/mcp/… (jeton CSRF). Tout texte par textContent ; une clé collée quitte le champ dès l'envoi, elle n'est jamais gardée ici. */
(function () {
  'use strict';
  if (window.__ax134mcp) return;
  window.__ax134mcp = true;
  var meta = function (n) { return (document.querySelector('meta[name="' + n + '"]') || {}).content || ''; };
  var ws = {};
  try { ws = JSON.parse((document.querySelector('#ws-ai-config') || {}).textContent || '{}'); } catch (e) { ws = {}; }
  var prefix = meta('axiorhub-prefix') || ws.prefix || '', csrf = meta('axiorhub-csrf') || ws.csrf || '';
  var API = prefix + '/api440/m56134/mcp/', lieux = [], minuteur = null, vu = '', occupe = false;

  function el(tag, cls, text) { var n = document.createElement(tag); if (cls) n.className = cls; if (text !== undefined) n.textContent = text; return n; }
  function lire(r) { return r.json().catch(function () { return {}; }).then(function (d) { if (!r.ok || d.error) throw new Error(d.message || 'Action impossible.'); return d; }); }
  function post(route, corps) {
    return fetch(API + route, { method: 'POST', credentials: 'same-origin', cache: 'no-store', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }, body: JSON.stringify(corps) }).then(lire);
  }
  function toast(message, bad) {
    var box = document.getElementById('ax-toast');
    if (!box) { box = el('div'); box.id = 'ax-toast'; box.setAttribute('role', 'status'); box.setAttribute('aria-live', 'polite'); document.body.appendChild(box); }
    var t = el('div', 'ax-toast' + (bad ? ' bad' : ''), message); box.appendChild(t); setTimeout(function () { t.remove(); }, bad ? 9000 : 6000);
  }
  function erreur(e) { toast(e.message || 'Action impossible.', true); }

  // ------------------------------------------------------------------ page « Mes connecteurs »
  function selonAcces(form) {
    var choix = form.elements.acces; if (!choix || !choix.tagName) return;
    form.querySelectorAll('[data-m134-cle]').forEach(function (x) { x.hidden = choix.value !== 'cle'; });
  }
  document.querySelectorAll('form[data-m134]').forEach(selonAcces);
  document.addEventListener('change', function (ev) { var f = ev.target.form; if (f && f.dataset.m134 && ev.target.name === 'acces') selonAcces(f); });
  document.addEventListener('submit', function (ev) {
    var form = ev.target.closest && ev.target.closest('form[data-m134]');
    if (!form) return;
    ev.preventDefault();
    if (form.dataset.confirm && !window.confirm(form.dataset.confirm)) return;
    var corps = {}, bouton = form.querySelector('button[type="submit"]');
    Array.prototype.forEach.call(form.elements, function (f) {
      if (!f.name) return;
      if (f.type === 'checkbox') { corps[f.name] = corps[f.name] || {}; if (f.checked) corps[f.name][f.value] = f.dataset.empreinte; } else corps[f.name] = f.value;
    });
    if (bouton) bouton.disabled = true;
    post(form.dataset.m134, corps).then(function (d) {
      toast(d.message || 'Enregistré.', d.echec);
      if (d.id) window.location.hash = 'c-' + d.id;
      setTimeout(function () { window.location.reload(); }, d.echec ? 2500 : 900);
    }, function (e) { erreur(e); if (bouton) bouton.disabled = false; });
  });
  document.addEventListener('click', function (ev) {
    var lireBtn = ev.target.closest && ev.target.closest('[data-m134-lire]'), compte = ev.target.closest && ev.target.closest('[data-m134-compte]');
    if (lireBtn) {
      var form = lireBtn.form;
      post('lire-configuration', { configuration: form.elements.configuration.value }).then(function (d) {
        ['nom', 'url', 'acces', 'entete'].forEach(function (k) { if (d[k] || k === 'entete') form.elements[k].value = d[k] || ''; });
        selonAcces(form); toast(d.message);
      }, erreur);
    } else if (compte) {
      compte.disabled = true;
      post('compte/preparer', { id: compte.dataset.m134Compte }).then(function (d) {
        if (!window.confirm(d.message)) { compte.disabled = false; return null; }
        return post('compte/demarrer', { id: compte.dataset.m134Compte, site: d.site }).then(function (r) { if (/^https:\/\//.test(r.url)) window.location.assign(r.url); });
      }).catch(function (e) { compte.disabled = false; erreur(e); });
    }
  });

  // ------------------------------------------------------------------ cadre « Connecteurs »
  function monter() {      // discussion d'un dossier : au-dessus de la saisie ; dans la liste des messages, qui défile, la carte restait cachée
    [[document.querySelector('[data-m134-suivi]'), null], [document.querySelector('#ws-ai-dock'), document.querySelector('#ws-ai-current') || document.querySelector('#ws-ai-result')],
     [document.querySelector('#c111'), document.querySelector('#c111 [data-c111-form]')], [document.querySelector('.h109-detail'), (document.querySelector('#h109-question') || {}).form]].forEach(function (l) {
      if (!l[0] || l[0].querySelector('.m134-cadre')) return;
      var p = el('section', 'm134-cadre'); p.setAttribute('aria-label', 'Connecteurs'); p.setAttribute('aria-live', 'polite'); p.hidden = true;
      if (l[1] && l[1].parentNode) l[1].parentNode.insertBefore(p, l[1]); else l[0].insertBefore(p, l[0].firstChild);
      lieux.push(p);
    });
  }
  function bouton(texte, ghost, geste) { var b = el('button', 'ax-btn' + (ghost ? ' ghost' : ''), texte); b.type = 'button'; b.addEventListener('click', function () { agir(b, geste); }); return b; }
  function agir(b, geste) {
    if (occupe) return;
    occupe = true; b.disabled = true;
    geste().then(function (d) { if (d && d.message) toast(d.message); vu = ''; if (d && d.job && window.axh567Suivre) try { window.axh567Suivre(); } catch (e) { /* la discussion se met à jour seule */ } }, erreur)
      .then(function () { occupe = false; b.disabled = false; setTimeout(rafraichir, 600); });
  }
  function nom(texte) { var s = el('span', '', texte); s.setAttribute('translate', 'no'); return s; }

  function carteEnvoi(x) {
    var c = el('div', 'm134-suivi'), champs = {};
    c.setAttribute('role', 'group');
    c.appendChild(el('p', '', x.niveau === 'lire' ? 'Première question à ce service : lisez ce qui partira.' : 'Cet outil peut modifier ou envoyer quelque chose : confirmez chaque fois.'));
    var t = el('p'); t.appendChild(nom(x.connecteur + ' (' + x.hote + ') · ' + x.outil)); t.appendChild(el('strong', 'm134-niveau m134-' + x.niveau, x.niveau_libelle)); c.appendChild(t);
    x.textes.forEach(function (f) {
      var l = el('label'), a = el('textarea'); l.appendChild(x.textes.length === 1 ? el('span', '', 'Texte envoyé') : nom(f.champ + (f.requis ? ' *' : ''))); a.rows = 2; a.maxLength = 2000; a.value = f.valeur; a.setAttribute('data-dictation-ready', '1');
      l.appendChild(a); c.appendChild(l); champs[f.champ] = a;
    });
    if (x.reglages.length) { var d = el('details'); d.appendChild(el('summary', '', 'Réglages envoyés aussi')); x.reglages.forEach(function (r) { d.appendChild(nom(r.champ + ' : ' + JSON.stringify(r.valeur))); }); c.appendChild(d); }
    if (x.masques) c.appendChild(el('p', 'ax-muted', x.masques));
    var g = el('div', 'm134-gestes');
    g.appendChild(bouton('Envoyer', false, function () { var textes = {}; Object.keys(champs).forEach(function (k) { textes[k] = champs[k].value; }); return post('decider', { id: x.id, choix: 'envoyer', vue: x.vue, textes: textes }); }));
    g.appendChild(bouton('Ne rien envoyer', true, function () { return post('decider', { id: x.id, choix: 'refuser', vue: x.vue }); }));
    c.appendChild(g);
    return c;
  }
  function champCle(x) {
    var d = el('details'), l = el('label'), i = el('input');
    d.appendChild(el('summary', '', 'Coller la clé ici')); i.type = 'password'; i.autocomplete = 'new-password'; i.maxLength = 4096;
    l.appendChild(el('span', '', 'Clé du service')); l.appendChild(i); d.appendChild(l);
    d.appendChild(bouton('Enregistrer', false, function () { var v = i.value; i.value = ''; return post('demande/cle', { id: x.id, cle: v }); }));
    d.open = x.etat === 'cle_attendue';
    return d;
  }
  function carteDemande(x) {
    var c = el('div', 'm134-suivi'), g = el('div', 'm134-gestes'), t = el('p'), a = x.attente;
    var dire = function (choix) { return function () { return post('demande/repondre', { id: x.id, choix: choix }); }; };
    t.appendChild(el('strong', '', x.etat_libelle)); t.appendChild(document.createTextNode(' · ')); t.appendChild(nom(x.connecteur ? x.connecteur.nom : x.service)); c.appendChild(t);
    if (x.message) c.appendChild(el('p', '', x.message));
    if (a) {
      c.setAttribute('role', 'alert');
      c.appendChild(el('p', '', a.question)); c.appendChild(el('p', 'ax-muted', a.description));
      if (a.kind === 'site') { g.appendChild(bouton('Ouvrir une fois', false, dire('autoriser'))); g.appendChild(bouton('Toujours permettre ce site', true, dire('toujours'))); g.appendChild(bouton('Non', true, dire('refuser'))); }
      else if (a.kind === 'consequence') { g.appendChild(bouton(a.oui || 'Oui', false, dire('autoriser'))); g.appendChild(bouton(a.non || 'Non', true, dire('refuser'))); }
      else g.appendChild(bouton(a.libelle || 'Reprendre', false, dire('reprendre')));
    }
    if (x.etat === 'en_cours' || x.etat === 'a_lancer') {
      var voir = el('a', 'ax-btn ghost', 'Voir le navigateur'); voir.href = prefix + '/navigateur#n124-vue'; g.appendChild(voir);
      g.appendChild(bouton('Arrêter', true, dire('arreter')));
    }
    if (x.etat === 'cle_attendue' || (a && a.kind === 'cle134')) c.appendChild(champCle(x));
    if (x.etat === 'compte_attendu') { var lien = el('a', 'ax-btn', 'Connecter mon compte'); lien.href = prefix + '/mes-connecteurs#c-' + x.connecteur.id; g.appendChild(lien); }
    if (x.etat === 'ajoute' && x.connecteur) {
      if (x.connecteur.outils.length) {
        var o = el('p', '', 'Outils permis : '); o.appendChild(nom(x.connecteur.outils.join(', '))); c.appendChild(o);
        g.appendChild(bouton('L’essayer', false, function () { essai(c, x.connecteur); return Promise.resolve(); }));
      }
      var regler = el('a', 'ax-btn ghost', 'Choisir les outils'); regler.href = prefix + '/mes-connecteurs#c-' + x.connecteur.id; g.appendChild(regler);
    }
    c.appendChild(g);
    return c;
  }
  function essai(carte, c) {      // phrase d'appel écrite dans le champ de la discussion ; la personne la complète et l'envoie elle-même
    var zone = carte.closest('#ws-ai-dock, #c111, .h109-detail'), champ = zone && Array.prototype.filter.call(zone.querySelectorAll('textarea'), function (t) { return !t.closest('.m134-cadre') && t.offsetParent; })[0];
    if (!champ) { toast('Dans une discussion, écrivez : « avec le connecteur ' + c.nom + ', … ».'); return; }
    champ.value = 'Avec le connecteur « ' + c.nom + ' », ' + champ.value; champ.dispatchEvent(new Event('input', { bubbles: true })); champ.focus();
  }
  function recent(x) { return ['ajoute', 'refusee', 'arretee', 'echec'].indexOf(x.etat) < 0 || Date.now() - Date.parse(x.modifie) < 20 * 60 * 1000; }
  function rafraichir() {
    clearTimeout(minuteur);
    if (!lieux.length) return;
    if (document.hidden) { minuteur = setTimeout(rafraichir, 10000); return; }
    fetch(API + 'etat', { credentials: 'same-origin', cache: 'no-store' }).then(lire).then(function (d) {
      var demandes = (d.demandes || []).filter(recent).slice(0, 1), cle = JSON.stringify([d.envois, demandes]);
      var saisie = lieux.some(function (p) { return p.contains(document.activeElement) && /^(TEXTAREA|INPUT)$/.test(document.activeElement.tagName); });
      if (cle !== vu && !(saisie && vu)) {
        vu = cle;
        lieux.forEach(function (p) {
          p.replaceChildren(); d.envois.forEach(function (x) { p.appendChild(carteEnvoi(x)); }); demandes.forEach(function (x) { p.appendChild(carteDemande(x)); });
          p.hidden = !p.childNodes.length; if (p.parentNode.hasAttribute('data-m134-suivi')) p.parentNode.hidden = p.hidden;
        });
      }
      return demandes.some(function (x) { return x.etat === 'en_cours' || x.etat === 'a_lancer'; }) || d.envois.length ? 3000 : 20000;
    }, function () { return 60000; }).then(function (delai) { minuteur = setTimeout(rafraichir, delai); });
  }
  function demarrer() { monter(); rafraichir(); }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', demarrer); else demarrer();
  document.addEventListener('visibilitychange', function () { if (!document.hidden) rafraichir(); });
})();
