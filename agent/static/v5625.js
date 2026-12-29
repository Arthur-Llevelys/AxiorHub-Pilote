/* AxiorHub 5.6.25 — Courriels : boîte de réception, réponse demandée à l'agent, réponses préparées (modifier, supprimer, relancer).
   Agenda : ajout d'un événement dans les agendas configurés. Aucun HTML venant du serveur n'est injecté : tout est construit ici. */
(function () {
  'use strict';
  if (window.__axiorhub5625) return;
  window.__axiorhub5625 = true;
  var meta = function (n) { return (document.querySelector('meta[name="' + n + '"]') || {}).content || ''; };
  var prefix = meta('axiorhub-prefix'), csrf = meta('axiorhub-csrf');
  var $ = function (s, r) { return (r || document).querySelector(s); };

  function el(tag, attrs, children) {
    var node = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      if (k === 'text') node.textContent = attrs[k];
      else if (k === 'class') node.className = attrs[k];
      else node.setAttribute(k, attrs[k]);
    });
    (children || []).forEach(function (c) { if (c) node.appendChild(c); });
    return node;
  }
  function toast(message, bad) {
    var box = $('#ax-toast');
    if (!box) { box = el('div', { id: 'ax-toast', role: 'status', 'aria-live': 'polite' }); document.body.appendChild(box); }
    var t = el('div', { 'class': 'ax-toast' + (bad ? ' bad' : ''), text: message });
    box.appendChild(t); setTimeout(function () { t.remove(); }, bad ? 9000 : 5000);
  }
  function api(name, body) {
    var opts = body === undefined ? { credentials: 'same-origin' } : {
      method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }, body: JSON.stringify(body)
    };
    return fetch(prefix + '/api440/' + name, opts).then(function (r) {
      return r.json().catch(function () { return { error: 'reponse_invalide', message: 'Réponse inattendue du serveur.' }; });
    }).then(function (d) { if (d && d.error) throw new Error(d.message || d.error); return d; });
  }
  function busy(b, on) { if (b) { b.disabled = on; b.setAttribute('aria-busy', on ? 'true' : 'false'); } }
  function when(iso) { return String(iso || '').slice(0, 16).replace('T', ' '); }
  var inflight = {};

  // ------------------------------------------------------------------ relance depuis l'éditeur de brouillon (« À relire »)
  window.axh5625Relaunch = function (key, button) {
    var instruction = window.prompt('Instruction pour la nouvelle réponse (elle sera préparée avec les sources du dossier ; l’ancienne reste dans Brouillons) :', '');
    if (instruction === null) return;
    if (inflight[key]) return;
    inflight[key] = true; busy(button, true);
    api('m5625/boite/repondre', { key: key, instruction: instruction }).then(function (r) { toast(r.message); })
      .catch(function (e) { toast(e.message, true); }).then(function () { delete inflight[key]; busy(button, false); });
  };

  // ------------------------------------------------------------------ boîte de réception
  var box = $('#bx5625');
  if (box && !box.hidden) {
    var rows = $('#bx5625-rows'), panel = $('#bx5625-panel'), pages = $('#bx5625-pages');
    var state = { page: 1, q: '', matters: null, current: null, poll: null, folder: '', role: 'inbox' };
    // 5.6.106 (lot L) : présentation dense (nouvelle interface) ; tri, filtres et recherche étendue (côté serveur IMAP) ; lignes connues
    var dense = box.classList.contains('bx56106');
    state.opts = {}; state.lignes = {}; state.uidvalidity = '';
    var qs = function (o) { if (state.folder) o.dossier = state.folder; return new URLSearchParams(o).toString(); };
    var qsListe = function (o) {
      Object.keys(state.opts).forEach(function (k) { if (state.opts[k]) o[k] = state.opts[k]; });
      return qs(o);
    };
    var outgoing = function () { return ['sent', 'drafts', 'outbox'].indexOf(state.role) >= 0; };
    var expediteur = function (from) {   // « Nom <adresse> » → « Nom » ; sinon l'adresse
      var s = String(from || ''), nom = s.replace(/<[^>]*>/, '').replace(/"/g, '').trim();
      return nom || s.replace(/[<>]/g, '').trim() || '—';
    };
    var C129 = function () { return window.axh56129 || null; };   // 5.6.129 (lot B, étape 4) : comptes de messagerie (v56129-messagerie.js)
    var cleLigne = function (m) { return m.compte !== undefined && m.compte !== null ? m.compte + '|' + m.uid : String(m.uid); };   // boîte unifiée : un même numéro dans deux comptes
    var ligneDense = function (m, cle) {   // 5.6.106 : deux lignes — expéditeur, date, état ; puis objet (gras si non lu)
      var qui = outgoing() ? 'À : ' + expediteur(m.to) : expediteur(m.from);
      var haut = el('span', { 'class': 'bx56106-l1' }, [el('span', { 'class': 'bx56106-de', title: outgoing() ? (m.to || '') : (m.from || ''), text: qui })]);
      if (m.compte_libelle && C129()) haut.appendChild(C129().badge(m.compte, m.compte_libelle));   // 5.6.129 : badge du compte
      if (m.attachments) haut.appendChild(el('span', { 'class': 'bx56106-pj', title: 'Pièces jointes probables', 'aria-label': 'Pièces jointes', text: '📎' }));
      if (m.flagged) haut.appendChild(el('span', { 'class': 'bx56106-suivi', title: 'Suivi', 'aria-label': 'Suivi', text: '⚑' }));
      var w = when(m.date), cette = String(new Date().getFullYear());   // « 04/11 20:00 » ; l'année seulement si elle diffère
      haut.appendChild(el('span', { 'class': 'bx56106-date', title: w, text: w.slice(8, 10) + '/' + w.slice(5, 7) + (w.slice(0, 4) !== cette ? '/' + w.slice(2, 4) : '') + ' ' + w.slice(11, 16) }));
      if (m.status_label) haut.appendChild(el('span', { 'class': 'bx56106-etat bx5625-st-' + m.status, title: m.status_label, text: m.status_label }));
      return el('button', { type: 'button', 'class': 'ax-row bx56106-ligne' + (m.seen ? '' : ' bx5625-unseen') + (m.flagged ? ' bx56106-suivie' : ''),
                            'data-uid': cle || m.uid, draggable: 'true', 'aria-label': (m.seen ? '' : 'Non lu. ') + qui + (m.compte_libelle ? ' — compte ' + m.compte_libelle : '') + ' — ' + m.subject + ' — ' + when(m.date) },
        [haut, el('span', { 'class': 'bx56106-l2' }, [el('span', { 'class': 'bx56106-objet', title: m.subject, text: m.subject })])]);
    };
    var loadMatters = function () {
      if (state.matters) return Promise.resolve(state.matters);
      return api('m567/matters').then(function (d) { state.matters = d.matters || []; return state.matters; }).catch(function () { state.matters = []; return []; });
    };
    // 5.6.134 : pied de liste — courriels par page (25, 50, 100) et tri, retenus pour la personne ; l'état vient de la réponse du serveur
    var choixListe = function (nom, libelle, options) {
      var s = el('select', { 'class': 'bx5625-choix', 'data-choix': nom, 'aria-label': libelle, title: libelle }, options.map(function (o) { return el('option', { value: o[0], text: o[1] }); }));
      s.addEventListener('change', function () {
        var o = {}; o[nom] = s.value;
        state.opts[nom] = s.value; state.page = 1; list();
        api('m56106/boite/preferences', o).catch(function (e) { toast(e.message, true); });
      });
      return s;
    };
    var parPage = choixListe('taille', 'Courriels par page', [['25', '25'], ['50', '50'], ['100', '100']]);
    var parTri = choixListe('tri', 'Trier les courriels', [['date_desc', '↓ Récents'], ['date_asc', '↑ Anciens'], ['expediteur', 'Expéditeur A → Z'], ['expediteur_desc', 'Expéditeur Z → A'],
                                                           ['objet', 'Objet A → Z'], ['objet_desc', 'Objet Z → A']]);
    var piedListe = el('div', { 'class': 'bx5625-pied' }, [el('label', {}, [el('span', { text: 'Par page' }), parPage]), parTri]);
    var list = function () {
      rows.textContent = ''; pages.textContent = ''; rows.appendChild(el('p', { 'class': 'ax-muted ax-pad', text: 'Lecture du dossier…' }));
      var demande = state.demande = (state.demande || 0) + 1;   // 5.6.106 : seule la dernière liste demandée s'affiche
      api('m5625/boite/liste?' + qsListe({ page: state.page, q: state.q })).then(function (d) {
        if (demande !== state.demande) return;
        rows.textContent = '';
        state.uidvalidity = d.uidvalidity || ''; state.lignes = {};
        if (d.couverture && d.couverture.partielle && !state.q && dense) rows.appendChild(el('p', { 'class': 'ax-muted ax-pad', role: 'status', text: 'Tri limité aux ' + d.couverture.examines + ' courriels les plus récents (couverture partielle) : le serveur ne sait pas trier lui-même.' }));
        var partielle = d.couverture && d.couverture.partielle;   // 5.6.100 (lot F) : recherche accentuée bornée aux messages les plus récents
        if (!d.items.length) rows.appendChild(el('p', { 'class': 'ax-muted ax-pad', text: state.q ? (partielle ? 'Aucun courriel ne correspond parmi les ' + d.couverture.examines + ' plus récents.' : 'Aucun courriel ne correspond.') : 'Ce dossier est vide.' }));
        else if (partielle) rows.appendChild(el('p', { 'class': 'ax-muted ax-pad', role: 'status', text: 'Recherche limitée aux ' + d.couverture.examines + ' courriels les plus récents : les plus anciens n’ont pas été examinés. Une recherche sans accent couvre tout le dossier.' }));
        if (C129()) C129().apresListe(d, rows);   // 5.6.129 : titre (compte affiché ou « tous les comptes »), comptes en panne
        d.items.forEach(function (m) {
          var cle = cleLigne(m);
          state.lignes[cle] = m;
          if (dense) {
            var ligne = ligneDense(m, cle);
            ligne.addEventListener('click', function () {
              Array.prototype.forEach.call(rows.querySelectorAll('.ax-row'), function (r) { r.classList.remove('on'); });
              ligne.classList.add('on'); open(cle);
            });
            rows.appendChild(ligne);
            if (window.axh56106fraude) window.axh56106fraude.decorer([m]);   // 5.6.106 (lot F) : pastille « courriel potentiellement frauduleux »
            return;
          }
          var top = el('span', { 'class': 'ax-row-top' }, [el('strong', { text: m.subject })]);
          if (m.attachments) top.appendChild(el('em', { 'class': 'ax-badge', title: 'Pièces jointes probables', text: 'PJ' }));
          if (m.status_label) top.appendChild(el('em', { 'class': 'ax-badge bx5625-st-' + m.status, text: m.status_label }));
          if (m.compte_libelle && C129()) top.appendChild(C129().badge(m.compte, m.compte_libelle));   // 5.6.129 : badge du compte
          var row = el('button', { type: 'button', 'class': 'ax-row' + (m.seen ? '' : ' bx5625-unseen'), 'data-uid': cle },
            [top, el('span', { 'class': 'ax-row-sub', text: outgoing() ? 'À : ' + (m.to || '—') : m.from }), el('span', { 'class': 'ax-row-date', text: when(m.date) })]);
          row.addEventListener('click', function () {
            Array.prototype.forEach.call(rows.querySelectorAll('.ax-row'), function (r) { r.classList.remove('on'); });
            row.classList.add('on'); open(cle);
          });
          rows.appendChild(row);
          if (window.axh56106fraude) window.axh56106fraude.decorer([m]);   // 5.6.106 (lot F) : pastille (présentation historique)
        });
        pages.textContent = '';
        if (d.pages > 1) {
          var prev = el('button', { type: 'button', 'class': 'ax-btn ghost', text: '← Plus récents' }), next = el('button', { type: 'button', 'class': 'ax-btn ghost', text: 'Plus anciens →' });
          prev.disabled = state.page <= 1; next.disabled = state.page >= d.pages;
          prev.addEventListener('click', function () { state.page -= 1; list(); });
          next.addEventListener('click', function () { state.page += 1; list(); });
          pages.appendChild(prev); pages.appendChild(el('span', { 'class': 'ax-muted', text: 'Page ' + d.page + ' / ' + d.pages + ' · ' + d.total + ' courriel(s)' })); pages.appendChild(next);
          if (dense) { prev.textContent = '← Récents'; next.textContent = 'Anciens →'; prev.title = 'Courriels plus récents'; next.title = 'Courriels plus anciens'; }
        } else if (dense) pages.appendChild(el('span', { 'class': 'ax-muted', text: d.total + ' courriel(s)' }));
        if (d.taille) { parPage.value = String(d.taille); parTri.value = d.tri; pages.appendChild(piedListe); }
        box.dispatchEvent(new CustomEvent('axh5625:liste', { detail: d }));   // 5.6.106 (lot L) : liste affichée (sélection, glisser, raccourcis)
      }).catch(function (e) { if (demande !== state.demande) return; rows.textContent = ''; rows.appendChild(el('p', { 'class': 'ax-alert', role: 'alert', text: e.message })); });
    };
    $('.bx5625-search', box).addEventListener('submit', function (ev) {
      ev.preventDefault(); state.q = ev.target.q.value.trim(); state.page = 1; list();
    });

    var replyList = function (m) {
      var wrap = el('div', { 'class': 'bx5625-replies' }, [el('h3', { text: 'Réponses préparées (' + m.replies.length + ')' })]);
      if (!m.replies.length) wrap.appendChild(el('p', { 'class': 'ax-muted', text: 'Aucune réponse dans Brouillons pour ce courriel.' }));
      m.replies.forEach(function (r) {
        var edit = el('a', { 'class': 'ax-btn ghost', href: prefix + '/a-relire?uid=' + encodeURIComponent(r.uid), text: 'Modifier' });
        var drop = el('button', { type: 'button', 'class': 'ax-btn danger', text: 'Supprimer' });
        var again = el('button', { type: 'button', 'class': 'ax-btn ghost', text: 'Relancer avec mon instruction' });
        drop.addEventListener('click', function () {
          if (!window.confirm('Supprimer cette réponse ? Elle sera déplacée dans la corbeille de votre messagerie (récupérable).')) return;
          busy(drop, true);
          api('m5625/boite/supprimer', { uid: r.uid, uidvalidity: r.uidvalidity }).then(function (x) { toast(x.message); open(m.uid); })
            .catch(function (e) { toast(e.message, true); busy(drop, false); });
        });
        again.addEventListener('click', function () {
          var field = $('#bx5625-instruction');
          if (!field.value.trim()) { field.focus(); toast('Écrivez votre commentaire ou votre instruction dans « Instruction à l’agent », puis relancez.', true); return; }
          ask(again);
        });
        // 5.6.119 (R04) : même « Réf. » du livrable que dans Aujourd'hui, Produire et le dossier
        var ref = r.livrable && r.reference ? el('span', { 'class': 'i119-ref', 'data-livrable': r.livrable, title: 'Identifiant du livrable, le même sur chaque écran', text: 'Réf. ' + r.reference }) : null;
        wrap.appendChild(el('div', r.livrable ? { 'class': 'bx5625-reply', 'data-livrable': r.livrable } : { 'class': 'bx5625-reply' }, [
          el('div', {}, [el('strong', { text: r.subject }), el('span', { 'class': 'ax-muted', text: ' · ' + when(r.date) + (r.agent ? ' · préparée par l’agent' : '') }), ref ? document.createTextNode(' ') : null, ref]),
          el('div', { 'class': 'ax-actions' }, [edit, again, drop])]));
      });
      return wrap;
    };

    var ask = function (button, guide) {   // 5.6.116 (E4) : « guide » = choix de la fenêtre « Répondre avec l'IA » (intention, instruction)
      var m = state.current; if (!m) return;
      var matter = $('#bx5625-matter').value, instruction = guide ? guide.instruction : $('#bx5625-instruction').value.trim(), pj = $('#bx5625-pj').checked;
      if (!matter) { $('#bx5625-matter').focus(); toast('Choisissez un dossier, « Sans dossier », ou créez un nouveau dossier.', true); return; }
      if (matter === '__nouveau__') { toast('Remplissez puis validez « Créer le dossier » d’abord.', true); return; }
      var none = matter === '__aucun__';
      if (inflight[m.uid]) return;
      inflight[m.uid] = true; busy(button, true);
      api('m5625/boite/repondre', { uid: m.uid, dossier: m.folder || state.folder, matter: none ? '' : matter, sans_dossier: none ? 'oui' : '',
                                    instruction: instruction, pieces_jointes: pj, intention: guide ? guide.intention : '' }).then(function (r) {
        toast(r.message);
        var count = m.replies.length, tries = 0;
        clearInterval(state.poll);
        state.poll = setInterval(function () {   // la réponse apparaît dans « Réponses préparées » dès qu'elle est déposée
          if (++tries > 40 || !state.current || state.current.uid !== m.uid) { clearInterval(state.poll); return; }
          api('m5625/boite/courriel?' + qs({ uid: m.uid })).then(function (fresh) {
            if (fresh.replies.length > count) { clearInterval(state.poll); toast('Réponse préparée : elle est dans « À relire ».'); render(fresh); }
          }).catch(function () {});
        }, 10000);
      }).catch(function (e) { toast(e.message, true); }).then(function () { delete inflight[m.uid]; busy(button, false); });
    };

    var empty = function () {
      state.current = null; clearInterval(state.poll); panel.textContent = '';
      panel.appendChild(el('div', { 'class': 'ax-empty' }, [el('h2', { text: 'Choisissez un courriel' }),
        el('p', { text: 'Répondre, transférer, classer, ou demander une réponse à l’agent. Rien n’est envoyé sans votre confirmation.' })]));
    };
    var ctx = function () {   // 5.6.28 : contexte pour la messagerie (v5628.js)
      return { panel: panel, folder: state.folder, role: state.role, folders: state.folders || [], reload: function () { list(); loadFolders(); }, open: open, clear: empty };
    };
    window.axh5625Ctx = ctx;
    // 5.6.106 (lot L) : état de la liste pour v56106-liste.js (sélection, actions groupées, tri et filtres, raccourcis, glisser-déposer)
    window.axh5625Liste = { etat: state, dense: dense, courant: function () { return state.current; }, ouvrir: function (uid) { open(uid); },
                            recharger: function () { list(); }, dossiers: function () { return loadFolders(); }, ctx: function () { return ctx(); },
                            filtrer: function (opts) { var t = state.opts.taille; state.opts = opts || {}; if (t) state.opts.taille = t; state.page = 1; list(); } };
    var render = function (m) {
      state.current = m;
      if (window.axh56106lecteur) window.axh56106lecteur.afficher(panel, m);   // 5.6.106 (lot V) : contenu, pièces, en-têtes posés juste après ce rendu (barre, réponses et « Répondre avec l’IA » gardés)
      panel.textContent = '';
      if (window.axh5628) panel.appendChild(window.axh5628.toolbar(m, ctx()));
      if (m.key) panel.appendChild(el('p', {}, [el('a', { 'class': 'ax-btn ghost', href: prefix + '/mes-taches?' + new URLSearchParams({ courriel: m.key, matter: m.matter || '' }).toString(), text: 'Créer une tâche' })]));   // 5.6.88
      var head = el('div', { 'class': 'bx5625-mhead' }, [el('h2', { text: m.subject || '(sans objet)' }),
        el('p', { 'class': 'ax-muted', text: 'De : ' + m.from + ' · ' + when(m.date) }),
        el('p', { 'class': 'ax-muted', text: 'À : ' + m.to + (m.cc ? ' · Cc : ' + m.cc : '') }),
        el('p', {}, [el('em', { 'class': 'ax-badge', text: m.status_label })])]);
      panel.appendChild(head);
      var body = el('pre', { 'class': 'bx5625-text', text: m.text + (m.truncated ? '\n\n[… texte tronqué à l’affichage]' : '') });
      panel.appendChild(body);   // 5.6.100 (R03, § 08) : le texte du message d'abord
      if (window.axh5643 || window.axh5697Classer) {
        // 5.6.100 (§ 08) : « Classer dans un dossier » ouvert à la demande ; les deux formulaires (rattachement au registre et conservation
        // .eml/PJ, choix des parties et automatisme ; classement manuel sans déplacement IMAP) gardent leurs actes et ne chargent leur
        // catalogue qu'au clic.
        var classer = el('button', { type: 'button', 'class': 'ax-btn ghost bx5625-classer-btn', 'aria-expanded': 'false', text: 'Classer dans un dossier' });
        var zoneClasser = el('div', { 'class': 'bx5625-classer', hidden: 'hidden' });
        classer.addEventListener('click', function () {
          var ouvrir = zoneClasser.hidden;
          if (ouvrir && !zoneClasser.childNodes.length && state.current === m) {
            if (window.axh5697Classer) zoneClasser.appendChild(window.axh5697Classer(m, ctx()));   // 5.6.97 (§ 11) : à la main, sans déplacement IMAP
            if (window.axh5643) zoneClasser.appendChild(window.axh5643.block(m, ctx()));          // 5.6.43 (§ 12.1) : conservation et règles
          }
          zoneClasser.hidden = !ouvrir;
          classer.setAttribute('aria-expanded', String(ouvrir));
        });
        panel.appendChild(el('div', { 'class': 'bx5625-classer-zone' }, [classer, zoneClasser]));
      }
      if (m.attachments.length) {
        var pj = el('div', { 'class': 'bx5625-pj' }, [el('h3', { text: 'Pièces jointes (' + m.attachments.length + ')' })]);
        m.attachments.forEach(function (a) {
          var read = el('button', { type: 'button', 'class': 'ax-btn ghost', text: 'Lire le texte' });
          var out = el('pre', { 'class': 'bx5625-text', hidden: 'hidden' });
          read.addEventListener('click', function () {
            if (!out.hidden) { out.hidden = true; return; }
            busy(read, true);
            api('m5625/boite/piece?' + qs({ uid: m.uid, index: a.index })).then(function (d) {
              out.textContent = d.text + (d.truncated ? '\n[…]' : ''); out.hidden = false;
            }).catch(function (e) { toast(e.message, true); }).then(function () { busy(read, false); });
          });
          pj.appendChild(el('div', { 'class': 'bx5625-pjrow' }, [el('span', { text: a.name + ' · ' + Math.max(1, Math.round(a.size / 1024)) + ' Ko' }), read]));
          pj.appendChild(out);
        });
        panel.appendChild(pj);
      }
      if (window.axh5636 && window.axh5636.mailTools) panel.appendChild(window.axh5636.mailTools(m));   // 5.6.36 : ranger les PJ, plan d'actions
      panel.appendChild(replyList(m));
      var ownNote = m.own ? el('p', { 'class': 'ax-muted', text: 'Message envoyé par le cabinet : la réponse sera adressée à ses destinataires.' }) : null;
      var select = el('select', { id: 'bx5625-matter' }, [el('option', { value: '', text: 'Choisir le dossier…' }),
        el('option', { value: '__aucun__', text: 'Sans dossier (réponse à partir du courriel et de ses pièces jointes)' }),
        el('option', { value: '__nouveau__', text: '＋ Créer un nouveau dossier…' })]);
      var creator = el('div', { 'class': 'bx5625-new', hidden: 'hidden' });
      loadMatters().then(function (all) {
        var group = el('optgroup', { label: 'Dossiers du cabinet' });
        all.forEach(function (x) { var o = el('option', { value: x.id, text: x.label }); if (x.id === m.matter) o.selected = true; group.appendChild(o); });
        select.appendChild(group);
      });
      var senderName = String(m.from || '').replace(/<[^>]*>/, '').replace(/"/g, '').trim();
      var showCreator = function () {
        creator.textContent = ''; creator.hidden = false;
        var client = el('input', { maxlength: '120', value: senderName.indexOf('@') < 0 ? senderName : '', placeholder: 'Nom du client' });
        var title = el('input', { maxlength: '120', value: String(m.subject || '').replace(/^(re|tr|fwd?|réf)\s*:\s*/ig, '').slice(0, 80), placeholder: 'Affaire (facultatif)' });
        var ref = el('input', { maxlength: '80', pattern: '[A-Za-z0-9_-]{1,80}' }), parent = el('input', { maxlength: '1000' });
        var link = el('input', { type: 'checkbox' }); link.checked = true;
        var make = el('button', { type: 'button', 'class': 'ax-btn', text: 'Créer le dossier' });
        var cancel = el('button', { type: 'button', 'class': 'ax-btn ghost', text: 'Annuler' });
        api('m5625/boite/nouveau-dossier').then(function (p) { ref.value = p.reference; parent.value = p.parent; }).catch(function () {});
        cancel.addEventListener('click', function () { creator.hidden = true; select.value = ''; });
        make.addEventListener('click', function () {
          if (inflight.creer) return;
          inflight.creer = true; busy(make, true);
          api('m5625/boite/creer-dossier', { client_name: client.value, title: title.value, reference: ref.value, parent: parent.value,
                                              correspondent: link.checked ? String((String(m.from).match(/<([^>]+)>/) || [0, m.from])[1]).trim() : '',
                                              uid: String(m.uid || ''), folder: m.folder || state.folder || '', uidvalidity: String(m.uidvalidity || '') })   /* 5.6.102 (lot P) : pièces jointes en attente du dossier */
            .then(function (r) {
              toast(r.message); state.matters = null;
              var o = el('option', { value: r.id, text: r.label }); select.appendChild(o); select.value = r.id; creator.hidden = true;
            }).catch(function (e) { toast(e.message, true); }).then(function () { delete inflight.creer; busy(make, false); });
        });
        creator.appendChild(el('h4', { text: 'Nouveau dossier' }));
        creator.appendChild(el('label', {}, [el('span', { text: 'Client' }), client]));
        creator.appendChild(el('label', {}, [el('span', { text: 'Affaire' }), title]));
        creator.appendChild(el('div', { 'class': 'bx5625-new-row' }, [el('label', {}, [el('span', { text: 'Référence' }), ref]),
          el('label', {}, [el('span', { text: 'Emplacement (Nextcloud)' }), parent])]));
        creator.appendChild(el('label', { 'class': 'm5-check' }, [link, el('span', { text: ' Rattacher l’expéditeur comme client de ce dossier' })]));
        creator.appendChild(el('p', { 'class': 'ax-muted', text: 'Le répertoire « Client - Affaire - Référence » est créé à cet emplacement puis enregistré ; rien n’est déplacé.' }));
        creator.appendChild(el('div', { 'class': 'ax-actions' }, [make, cancel]));
        client.focus();
      };
      select.addEventListener('change', function () { if (select.value === '__nouveau__') showCreator(); else creator.hidden = true; });
      var instr = el('textarea', { id: 'bx5625-instruction', rows: '3', maxlength: '4000', placeholder: 'Exemple : réponds que nous acceptons le report au 15 et demande la pièce 4 ; ton cordial.' });
      var pjBox = el('input', { type: 'checkbox', id: 'bx5625-pj' }); pjBox.checked = true;
      // 5.6.119 (R04) : bouton secondaire — l'action principale du courriel ouvert est « ↩ Répondre » (barre du courriel, menu « Répondre avec l'IA » compris)
      var go = el('button', { type: 'button', 'class': 'ax-btn ghost', text: '✨ Générer une réponse avec l’IA dans les projets à relire', 'data-r116-ouvrir': '1' });
      go.addEventListener('click', function () {   // 5.6.116 (E4) : fenêtre guidée (choix d'un clic et zone libre), sinon l'ancien chemin
        if (window.axh56116Repondre) { window.axh56116Repondre.ouvrir({ bouton: go, libre: instr.value, envoyer: function (g) { instr.value = g.libre; ask(go, g); } }); } else { ask(go); }
      });
      panel.appendChild(el('div', { 'class': 'bx5625-ask', id: 'bx5625-ask' }, [el('h3', { text: 'Générer une réponse avec l’IA dans les projets à relire' }), ownNote,
        el('label', { 'data-demo-dossier': m.matter || '' }, [el('span', { text: 'Dossier' + (m.matter_reason ? ' (' + m.matter_reason + ')' : '') }), select]), creator,   /* 5.6.107 (lot M) : repère stable (vidéo) */
        el('label', {}, [el('span', { text: 'Instruction à l’agent (facultative)' }), instr]),
        el('label', { 'class': 'm5-check' }, [pjBox, el('span', { text: ' Utiliser le texte des pièces jointes' })]),
        el('div', { 'class': 'ax-actions' }, [go, el('span', { 'class': 'ax-muted', text: 'La réponse est déposée dans Brouillons et contrôlée ; rien n’est envoyé.' })])]));
    };
    var open = function (uid) {
      // 5.6.129 (lot B, étape 4) : ligne de la boîte unifiée (« compte|numéro ») — le courriel est lu dans SON compte
      var ligne = state.lignes[uid];
      if (C129()) C129().courant = ligne && ligne.compte !== undefined && ligne.compte !== null ? ligne.compte : '';
      if (ligne && ligne.compte !== undefined && ligne.compte !== null) uid = ligne.uid;
      // 5.6.100 (R09) : seule la dernière sélection repeint le panneau (clic A puis B, changement de dossier : la réponse tardive est ignorée)
      var ticket = state.ouverture = (state.ouverture || 0) + 1;
      clearInterval(state.poll);
      panel.textContent = ''; panel.appendChild(el('p', { 'class': 'ax-muted ax-pad', text: 'Ouverture du courriel…' }));
      api('m5625/boite/courriel?' + qs({ uid: uid })).then(function (m) { if (ticket === state.ouverture) render(m); })
        .catch(function (e) { if (ticket !== state.ouverture) return; panel.textContent = ''; panel.appendChild(el('p', { 'class': 'ax-alert', role: 'alert', text: e.message })); });
    };
    // dossiers de la messagerie : Boîte de réception, Brouillons, Envoyés, Corbeille, sous-dossiers…
    var flist = $('#bx5625-flist'), title = $('#bx5625-title');
    var ICONS = { inbox: '📥', drafts: '📝', sent: '📤', outbox: '📮', archive: '🗄', junk: '⚠', trash: '🗑' };
    var choose = function (f, button) {
      Array.prototype.forEach.call(flist.querySelectorAll('.bx5625-folder'), function (b) { b.removeAttribute('aria-current'); });
      if (button) button.setAttribute('aria-current', 'true');
      state.folder = f.role === 'inbox' ? '' : f.name; state.role = f.role || ''; state.page = 1; state.q = ''; state.current = null;
      state.ouverture = (state.ouverture || 0) + 1;   // 5.6.100 (R09) : un courriel encore en chargement ne s'affiche plus dans l'autre dossier
      clearInterval(state.poll);
      $('.bx5625-search', box).q.value = '';
      title.textContent = f.label;
      panel.textContent = '';
      panel.appendChild(el('div', { 'class': 'ax-empty' }, [el('h2', { text: 'Choisissez un courriel' }),
        el('p', { text: 'Texte, pièces jointes, réponses déjà préparées ; pour un courriel reçu, vous pouvez demander une réponse à l’agent. Rien n’est envoyé.' })]));
      list();
    };
    // 5.6.106 (lot L) : présentation dense — dossiers complétés (nom court, profondeur, protégés), cibles du glisser-déposer
    var loadFolders = function () { return api(dense ? 'm56106/boite/dossiers' : 'm5625/boite/dossiers').then(function (d) {
      state.folders = d.folders; state.dossiers56106 = d;
      flist.textContent = '';
      d.folders.forEach(function (f) {
        var b = el('button', { type: 'button', 'class': 'bx5625-folder', title: f.name },
          [el('span', { 'aria-hidden': 'true', text: ICONS[f.role] || '📁' }), el('span', { text: dense && f.court ? f.court : f.label })]);
        if (dense) {
          b.setAttribute('data-dossier', f.name); b.setAttribute('data-role', f.role || '');
          if (f.profondeur) b.classList.add('bx56106-niveau-' + Math.min(4, f.profondeur));
          if (f.protege) b.setAttribute('data-protege', '1');
        }
        if ((f.role === 'inbox' && !state.folder) || (state.folder && f.name === state.folder)) b.setAttribute('aria-current', 'true');
        b.addEventListener('click', function () { choose(f, b); });
        flist.appendChild(b);
      });
      box.dispatchEvent(new CustomEvent('axh5625:dossiers', { detail: d }));
    }).catch(function (e) { flist.textContent = ''; flist.appendChild(el('p', { 'class': 'ax-muted', text: 'Dossiers indisponibles : ' + e.message })); }); };
    window.axh5625Liste.choisir = function (nom) {   // 5.6.106 : ouvrir un dossier par son nom IMAP (après création ou renommage)
      var f = (state.folders || []).filter(function (x) { return x.name === nom; })[0];
      var b = f && flist.querySelector('.bx5625-folder[data-dossier="' + String(nom).replace(/["\\]/g, '\\$&') + '"]');
      if (f) choose(f, b);
    };
    loadFolders();
    list();
  }

  // ------------------------------------------------------------------ agenda : agendas cibles du formulaire d'ajout
  var agenda = $('#ag5625');
  if (agenda) {
    var holder = $('[data-ag5625-targets]', agenda), hidden = $('input[name=targets]', agenda), submit = $('button[type=submit]', agenda);
    var sync = function () {
      hidden.value = Array.prototype.map.call(agenda.querySelectorAll('.ag5625-target:checked'), function (c) { return c.value; }).join(',');
      submit.disabled = !hidden.value;
    };
    api('m5625/agenda/cibles').then(function (d) {
      holder.textContent = '';
      if (!d.targets.length) {
        holder.appendChild(el('span', { text: 'Aucun agenda configuré : ajoutez-en un dans Paramètres › Agendas (Nextcloud, CalDAV ou Google).' }));
        submit.disabled = true; return;
      }
      d.targets.forEach(function (t, i) {
        var box = el('input', { type: 'checkbox', 'class': 'ag5625-target', value: t.id });
        box.checked = i === 0;
        box.addEventListener('change', sync);
        holder.appendChild(el('label', { 'class': 'm5-check' }, [box, el('span', { text: ' ' + t.label + (t.provider === 'google' && !t.details ? ' (titre neutre : détails non transmis à Google)' : '') })]));
      });
      sync();
    }).catch(function (e) { holder.textContent = e.message; submit.disabled = true; });
    var form = $('.ag5625-form', agenda);
    form.addEventListener('submit', function (ev) {
      ev.preventDefault();
      if (!form.elements.title.value.trim()) { form.elements.title.focus(); toast('Indiquez l’intitulé de l’événement.', true); return; }
      sync();
      if (!hidden.value) { toast('Cochez au moins un agenda.', true); return; }
      var data = { title: form.elements.title.value, date: form.elements.date.value, start: form.elements.start.value, end: form.elements.end.value,
                   all_day: form.elements.all_day.checked, location: form.elements.location.value, matter: form.elements.matter.value,
                   description: form.elements.description.value, targets: hidden.value, cle: form.elements.cle ? form.elements.cle.value : '' };   // 5.6.97 (B06)
      if (inflight.agenda) return;
      inflight.agenda = true; busy(submit, true);
      api('m5625/agenda/creer', data).then(function (r) { toast(r.message); setTimeout(function () { location.reload(); }, 1200); })
        .catch(function (e) { toast(e.message, true); }).then(function () { delete inflight.agenda; busy(submit, false); });
    });
    var allDay = $('input[name=all_day]', agenda);
    allDay.addEventListener('change', function () {
      ['start', 'end'].forEach(function (n) { $('input[name=' + n + ']', agenda).disabled = allDay.checked; });
    });
  }
})();
