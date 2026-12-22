/* AxiorHub 5.6.28 — messagerie de « Courriels › Boîte de réception » : répondre, répondre à tous, transférer, nouveau message
   (À, Cc, Cci, mise en forme, pièces jointes), archiver, déplacer, indésirable, supprimer (corbeille), lu / non lu, suivi.
   L'envoi passe par l'aperçu puis la confirmation du circuit d'envoi existant. Le seul HTML inséré dans l'éditeur est celui
   renvoyé par le serveur pour la citation, déjà nettoyé et échappé. */
(function () {
  'use strict';
  if (window.axh5628) return;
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
      return r.json().catch(function () { return { error: 'reponse_invalide', message: 'Réponse inattendue du serveur.' }; }).then(function (d) {
        // 5.6.118 (lot F) : statut HTTP et code joints à l'erreur ; une erreur SANS statut est une absence de réponse (hors connexion)
        if (d && d.error) { var x = new Error(d.message || d.error); x.statut = r.status; x.code = d.error; throw x; }
        return d;
      });
    });
  }
  function busy(b, on) { if (b) { b.disabled = on; b.setAttribute('aria-busy', on ? 'true' : 'false'); } }
  var inflight = {};

  // ------------------------------------------------------------------ actions sur un courriel
  function act(c, m, action, cible, button) {
    var key = action + ':' + m.uid;
    if (inflight[key]) return;
    if (action === 'trash' && !window.confirm('Déplacer ce courriel dans la corbeille ? Il reste récupérable dans la messagerie.')) return;
    inflight[key] = true; busy(button, true);
    api('m5628/action', { action: action, uid: m.uid, dossier: m.folder || c.folder, cible: cible || '' }).then(function (r) {
      toast(r.message);
      if (['lu', 'non_lu', 'suivi', 'non_suivi'].indexOf(action) < 0) { c.clear(); c.reload(); }
    }).catch(function (e) { toast(e.message, true); }).then(function () { delete inflight[key]; busy(button, false); });
  }

  function toolbar(m, c) {
    var bar = el('div', { 'class': 'bx5628-bar', role: 'toolbar', 'aria-label': 'Actions sur le courriel' });
    var mk = function (label, title, fn, cls) {
      var b = el('button', { type: 'button', 'class': 'bx5628-btn' + (cls ? ' ' + cls : ''), title: title, 'aria-label': title, text: label });
      b.addEventListener('click', function () { fn(b); });
      bar.appendChild(b); return b;
    };
    if (c.role === 'drafts') mk('✎ Modifier', 'Modifier ce brouillon (le prochain enregistrement le remplace)', function () { compose('brouillon', m, c); }, 'primary');   // 5.6.106 (lot R)
    mk('↩ Répondre', 'Répondre', function () { compose('repondre', m, c); }, c.role === 'drafts' ? '' : 'primary');
    // 5.6.115 (D2) : « Répondre plus tard » en un clic : la réponse s'ouvre avec « Programmer l'envoi » coché et les horaires proposés
    // (dans 1 h, ce soir 18 h, demain 9 h, lundi 9 h, date choisie) ; rien ne part avant « Envoyer » puis la confirmation de la personne.
    if (c.role !== 'drafts' && c.role !== 'sent') mk('🕑 Répondre plus tard', 'Répondre plus tard (envoi programmé après votre validation)', function () { compose('repondre', m, c, { plusTard: true }); });
    if (window.axh56121rd) window.axh56121rd.bouton(mk, m, c, compose);   // 5.6.121 (lot RD) : « Rédiger la réponse » en direct (consigne facultative)
    if (window.axh56121pec) window.axh56121pec.bouton(mk, m, c);   // 5.6.121 (lot PC) : « Prendre en charge » (page commune : réponse préparée, pièces, manque, question)
    mk('↩↩ Répondre à tous', 'Répondre à tous', function () { compose('repondre_tous', m, c); });
    mk('↪ Transférer', 'Transférer', function () { compose('transferer', m, c); });
    if (c.role === 'sent') mk('⏰ Relancer si pas de réponse…', 'Relancer si pas de réponse le… (brouillon de relance à relire, jamais envoyé seul)', function (b) { relance(m, c, bar, b); });   // 5.6.115 (D3)
    mk('✨ Générer une réponse avec l’IA dans les projets à relire', 'Générer une réponse avec l’IA dans les projets à relire (brouillon préparé par l’agent, même pour un courriel ignoré)', function () {
      // 5.6.116 (E4) : ouvre directement la fenêtre guidée (Proposer des rendez-vous, Accuser réception…) ; sinon l'ancien défilement
      if (window.axh56116Repondre && window.axh56116Repondre.depuisCourriel()) return;
      var ask = document.getElementById('bx5625-ask');
      if (ask) { ask.scrollIntoView({ behavior: 'smooth', block: 'start' }); var s = ask.querySelector('select'); if (s) s.focus(); }
    }, 'ai');
    bar.appendChild(el('span', { 'class': 'bx5628-sep', 'aria-hidden': 'true' }));
    if (c.role !== 'archive') mk('🗄 Archiver', 'Archiver', function (b) { act(c, m, 'archive', '', b); });
    var move = el('select', { 'class': 'bx5628-move', 'aria-label': 'Déplacer vers un dossier' }, [el('option', { value: '', text: '📁 Déplacer…' })]);
    (c.folders || []).forEach(function (f) { if (f.name !== (m.folder || c.folder)) move.appendChild(el('option', { value: f.name, text: f.label })); });
    move.addEventListener('change', function () { if (move.value) act(c, m, 'move', move.value, move); move.value = ''; });
    bar.appendChild(move);
    if (c.role !== 'junk') mk('⚠ Indésirable', 'Message indésirable', function (b) { act(c, m, 'junk', '', b); });
    if (c.role !== 'trash') mk('🗑 Supprimer', 'Supprimer (corbeille)', function (b) { act(c, m, 'trash', '', b); }, 'danger');
    bar.appendChild(el('span', { 'class': 'bx5628-sep', 'aria-hidden': 'true' }));
    mk('✉ Non lu', 'Marquer comme non lu', function (b) { act(c, m, 'non_lu', '', b); });
    mk('⚑ Suivi', 'Marquer pour suivi', function (b) { act(c, m, 'suivi', '', b); });
    if (window.axh56106routine) window.axh56106routine.bouton(bar, m, c);   // 5.6.106 (lot O) : « Créer une routine à partir du message »
    return bar;
  }

  // ------------------------------------------------------------------ 5.6.115 (D3) : relance « si pas de réponse »
  // Sur un message envoyé : date de relance (lendemain à un an ; contrôle à 9 h, heure du cabinet). À la date, s'il n'y a pas de réponse dans le
  // fil, un brouillon de relance est préparé dans À relire ; il ne part jamais seul. Un réglage manquant est dit en clair, avec son lien.
  function jour(n) { var d = new Date(Date.now() + n * 86400000), p = function (x) { return (x < 10 ? '0' : '') + x; }; return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate()); }
  function relance(m, c, bar, bouton) {
    var ancien = bar.parentNode && bar.parentNode.querySelector('.r115-relance');
    if (ancien) { ancien.remove(); bouton.setAttribute('aria-expanded', 'false'); return; }
    var zone = el('section', { 'class': 'r115-relance', 'aria-label': 'Relancer si pas de réponse' }, [el('p', { 'class': 'ax-muted', text: 'Chargement…' })]);
    bar.parentNode.insertBefore(zone, bar.nextSibling);
    bouton.setAttribute('aria-expanded', 'true');
    var q = new URLSearchParams({ dossier: m.folder || c.folder || '', uid: String(m.uid) });
    api('m56106/envoi/relance_etat?' + q.toString()).then(function (r) {
      zone.textContent = '';
      zone.appendChild(el('h3', { text: 'Relancer si pas de réponse' }));
      (r.relances || []).forEach(function (x) {
        var ligne = el('p', { 'class': 'r115-ligne', text: x.etat_libelle + (x.etat === 'programmee' ? ' le ' + x.echeance : '') + (x.motif ? ' — ' + x.motif : '') });
        if (x.annulable) {
          var an = el('button', { type: 'button', 'class': 'ax-btn ghost', text: 'Annuler la relance' });
          an.addEventListener('click', function () {
            busy(an, true);
            api('m56106/envoi/relance_annuler', { id: x.id, cle: 'r115-' + Date.now() }).then(function (y) { toast(y.message); zone.remove(); relance(m, c, bar, bouton); })
              .catch(function (e) { toast(e.message, true); busy(an, false); });
          });
          ligne.appendChild(document.createTextNode(' ')); ligne.appendChild(an);
        }
        zone.appendChild(ligne);
      });
      if (!r.possible) {   // réglage manquant : dit en clair, avec le lien vers le réglage
        (r.motifs || []).forEach(function (x) {
          var p = el('p', { 'class': 'ax-alert r115-impossible', role: 'status', text: x.texte });
          if (x.lien) { p.appendChild(document.createTextNode(' ')); p.appendChild(el('a', { href: prefix + x.lien, text: 'Ouvrir le réglage' })); }
          zone.appendChild(p);
        });
        return;
      }
      var id = 'r115-date-' + String(m.uid);
      var date = el('input', { type: 'date', id: id, min: jour(1), value: jour(7), required: 'required' });
      var choix = el('div', { 'class': 'r115-choix', role: 'group', 'aria-label': 'Dates proposées' });
      [[3, 'Dans 3 jours'], [7, 'Dans 1 semaine'], [14, 'Dans 2 semaines']].forEach(function (x) {
        var b = el('button', { type: 'button', 'class': 'ax-btn ghost', text: x[1] });
        b.addEventListener('click', function () { date.value = jour(x[0]); });
        choix.appendChild(b);
      });
      var go = el('button', { type: 'button', 'class': 'ax-btn', text: 'Programmer la relance' });
      go.addEventListener('click', function () {
        if (!date.value) { date.focus({ preventScroll: true }); return; }
        busy(go, true);
        api('m56106/envoi/relance', { dossier: m.folder || c.folder || '', uid: String(m.uid), uidvalidity: String(m.uidvalidity || ''), date: date.value, cle: 'r115-' + Date.now() })
          .then(function (y) { toast(y.message); zone.remove(); relance(m, c, bar, bouton); })
          .catch(function (e) { toast(e.message, true); busy(go, false); });
      });
      zone.appendChild(el('div', { 'class': 'r115-form' }, [el('label', { 'for': id, text: 'Relancer le ' }), date, choix, go]));
      zone.appendChild(el('p', { 'class': 'ax-muted', text: 'À ' + (r.heure || '9 h') + ' ce jour-là, s’il n’y a pas de réponse dans le fil, un brouillon de relance sera prêt dans À relire. Rien ne part sans vous.' }));
      date.focus({ preventScroll: true });
    }).catch(function (e) { zone.textContent = ''; zone.appendChild(el('p', { 'class': 'ax-alert', role: 'alert', text: e.message })); });
  }

  // ------------------------------------------------------------------ rédaction
  var TITLES = { nouveau: 'Nouveau message', repondre: 'Répondre', repondre_tous: 'Répondre à tous', transferer: 'Transférer', reprise: 'Brouillon' };
  function readFile(file) {
    return new Promise(function (resolve, reject) {
      var r = new FileReader();
      r.onload = function () { resolve({ name: file.name, type: file.type || 'application/octet-stream', data: String(r.result).split(',')[1] || '' }); };
      r.onerror = function () { reject(new Error('Pièce jointe illisible : ' + file.name)); };
      r.readAsDataURL(file);
    });
  }

  function compose(mode, m, c, opts) {
    var q = new URLSearchParams({ mode: mode });
    if (m) { q.set('uid', m.uid); if (m.folder || c.folder) q.set('dossier', m.folder || c.folder); }
    if (m && m.uidvalidity) q.set('uidvalidity', String(m.uidvalidity));   // 5.6.108 (lot C, B02) : génération du message affiché, jamais complétée par le serveur
    var avant = c.panel.querySelector('form.bx5628-compose');   // 5.6.108 (lot C, B01) : rédaction remplacée : dernières frappes enregistrées d'abord
    if (avant && avant.axhAuto) avant.axhAuto.quitter();
    c.panel.textContent = '';
    c.panel.appendChild(el('p', { 'class': 'ax-muted ax-pad', text: 'Préparation…' }));
    api('m5628/modele?' + q.toString()).then(function (t) { render(t, c, opts || {}); }).catch(function (e) {
      c.panel.textContent = ''; c.panel.appendChild(el('p', { 'class': 'ax-alert', role: 'alert', text: e.message }));
    });
  }

  function render(t, c, opts) {
    var state = { draftUid: t.draft_uid || '', draftValidity: t.draft_uidvalidity || '' };
    // 5.6.129 (lot B, étape 4) : la rédaction reste attachée au compte d'où elle a été ouverte (``t.compte`` ; vide : compte du cabinet),
    // même si un autre courriel est ouvert entre-temps : ses enregistrements et son envoi désignent toujours CE compte.
    var duCompte = function (nom) { return t.compte === undefined ? nom : nom + (nom.indexOf('?') >= 0 ? '&' : '?') + 'compte=' + encodeURIComponent(t.compte || ''); };
    // 5.6.118 (lot F, F1) : sauvegarde sûre (v56118-sauvegarde.js) — repère de CETTE rédaction (deux onglets ne s'écrasent jamais),
    // numéro de commande stable tant que le contenu envoyé ne change pas, copie locale de secours et « Récupérer ma saisie ».
    var S = window.axSauvegarde118 || null;
    state.redaction = S ? S.cle('r') : '';
    var cles = S ? S.cles('b') : null;
    var idInitial = t.reprise_uid ? 'brouillon:' + t.reprise_uid : (t.mode || 'nouveau') + ':' + (t.source_uid || '');
    var copieId = function () { return state.draftUid ? 'brouillon:' + state.draftUid : idInitial; };
    var panel = c.panel;
    var R = window.axh56106r || null;              // 5.6.106 (lot R) : dictée, mise en forme étendue, adresses, pièces, modèles (v56106-redaction.js)
    panel.textContent = '';
    var form = el('form', { 'class': 'bx5628-compose' + (R ? ' bx56106r-r' : ''), novalidate: 'novalidate' });
    var field = function (label, name, value, hidden) {
      var input = el('input', { name: name, type: 'text', autocomplete: 'off', value: value || '', 'aria-label': label });
      var row = el('label', { 'class': 'bx5628-field' + (hidden ? ' is-hidden' : '') }, [el('span', { text: label }), input]);
      if (hidden) row.hidden = true;
      return row;
    };
    // 5.6.32 : la copie cachée automatique (Paramètres › Messagerie) est visible et modifiable
    var to = field('À', 'to', t.to), cc = field('Cc', 'cc', t.cc, !t.cc), bcc = field('Cci', 'bcc', t.bcc, !t.bcc), subject = field('Objet', 'subject', t.subject);
    // 5.6.106 (lot R) : Cc et Cci repliés derrière un seul « Cc / Cci » quand ils sont vides (ouverts d'office quand une règle les préremplit)
    var toggles = el('div', { 'class': 'bx5628-toggles' });
    if (cc.hidden || bcc.hidden) {
      var ccb = el('button', { type: 'button', 'class': 'bx5628-link', text: cc.hidden && bcc.hidden ? 'Cc / Cci' : (cc.hidden ? '+ Cc' : '+ Cci'),
                               title: 'Afficher les champs Copie et Copie cachée', 'aria-expanded': 'false' });
      ccb.addEventListener('click', function () {
        var first = cc.hidden ? cc : bcc;
        cc.hidden = false; bcc.hidden = false; ccb.remove(); $('input', first).focus();
        if (R) R.ajuster(form);
      });
      if (R) to.appendChild(ccb); else toggles.appendChild(ccb);
    }
    var tete = el('div', { 'class': 'bx5628-compose-head' }, [el('h2', { text: TITLES[t.mode] || 'Message' }), el('span', { 'class': 'ax-muted', text: 'De : ' + t.from })]);
    if (t.compte_libelle && window.axh56129 && window.axh56129.plusieurs()) tete.appendChild(window.axh56129.badge(t.compte || '', t.compte_libelle));
    form.appendChild(tete);
    // 5.6.129 (lot B, étape 4) : identité de l'envoi — proposée par le serveur (réponse : l'adresse qui a reçu le message) ; plusieurs
    // adresses possibles pour une réponse : choix demandé avant l'envoi
    var identite = el('input', { type: 'hidden', name: 'identite', value: t.identite || '' });
    if ((t.identites || []).length > 1 || t.identite_a_choisir) {
      identite = el('select', { name: 'identite', 'aria-label': 'Adresse d’envoi' });
      if (t.identite_a_choisir || !t.identite) identite.appendChild(el('option', { value: '', text: 'Choisissez l’adresse qui répond…' }));
      (t.identites || []).forEach(function (i) {
        var o = el('option', { value: i.adresse, text: (i.nom ? i.nom + ' <' + i.adresse + '>' : i.adresse) });
        if (i.adresse === t.identite) o.selected = true;
        identite.appendChild(o);
      });
      var aide = t.identite_a_choisir ? el('span', { 'class': 'ax-muted', role: 'note', text: 'Plusieurs adresses de ce compte ont reçu ce message : choisissez celle qui répond.' }) : null;
      form.appendChild(el('label', { 'class': 'bx5628-field' }, [el('span', { text: 'De' }), identite, aide]));
    } else {
      form.appendChild(identite);
    }
    form.appendChild(to); form.appendChild(toggles); form.appendChild(cc); form.appendChild(bcc); form.appendChild(subject);
    var editor = el('div', { 'class': 'bx5628-editor', contenteditable: 'true', role: 'textbox', 'aria-multiline': 'true', 'aria-label': 'Texte du message' });
    if (R) R.remplir(editor, t.html || '<p><br></p>');   // 5.6.106 (lot R) : styles gardés posés par CSSOM (politique de sécurité)
    else editor.innerHTML = t.html || '<p><br></p>';
    if (t.font) editor.style.cssText = t.font;   // 5.6.32 : police choisie (posée aussi par le serveur sur le message envoyé)
    // pièces jointes : celles du message transféré, celles d'un brouillon rouvert et celles ajoutées (5.6.106 : liste unique, « ✕ » sur chacune)
    var pj = R ? R.pieces(t, toast) : null;
    var keep = [], files = null, cloud = [];
    var ajouterNextcloud = function () {
      if (!window.axh5670) return;
      window.axh5670.pickNextcloud(function (f) {
        if (pj) { pj.ajouterNextcloud(f); return; }
        if (cloud.some(function (x) { return x.chemin === f.chemin; })) return;
        if (cloud.length >= 10) { toast('10 fichiers au plus.', true); return; }
        cloud.push(f); drawChips();
      });
    };
    var lienVisio = function () {
      if (!window.axh5670) return;
      window.axh5670.visioLink().then(function (u) {
        if (R) R.inserer(editor, '\nVisioconférence : ' + u + '\n');
        else { editor.focus(); document.execCommand('insertText', false, '\nVisioconférence : ' + u + '\n'); }
      }).catch(function (e) { toast(e.message, true); });
    };
    var cloudList = el('ul', { 'class': 'c5670-chips' });
    var drawChips = function () {
      cloudList.textContent = '';
      cloud.forEach(function (f, i) {
        var x = el('button', { type: 'button', 'class': 'ax-btn ghost', text: '✕', 'aria-label': 'Retirer ' + f.nom });
        x.addEventListener('click', function () { cloud.splice(i, 1); drawChips(); });
        cloudList.appendChild(el('li', {}, [el('span', { text: '📄 ' + f.nom }), x]));
      });
    };
    if (R) {
      // 5.6.106 (lot R) : barre compacte (icônes, infobulles, menu « Plus »), dictée au curseur, adresses proposées, pièces jointes
      var barre = R.barre(editor, { jour: t.jour || '', joindre: function () { pj.choisir(); }, nextcloud: ajouterNextcloud, visio: lienVisio });
      [to, cc, bcc].forEach(function (row) { R.adresses($('input', row)); });
      R.micro($('input', subject), subject);
      form.appendChild(barre); form.appendChild(editor); form.appendChild(pj.element);
      R.cases(editor);
      R.images(editor, pj, form);   // 5.6.106 (lot R) : images collées ou déposées dans le corps (intégrées à l'envoi)
      R.deposer(form, pj);
    } else {
      // repli (script 5.6.106 absent) : barre et pièces jointes de la 5.6.28
      var fmt = el('div', { 'class': 'bx5628-fmt', role: 'toolbar', 'aria-label': 'Mise en forme' });
      [['B', 'bold', 'Gras'], ['I', 'italic', 'Italique'], ['U', 'underline', 'Souligné'], ['S', 'strikeThrough', 'Barré'], ['• Liste', 'insertUnorderedList', 'Liste à puces'],
       ['1. Liste', 'insertOrderedList', 'Liste numérotée'], ['❝ Citation', 'formatBlock:blockquote', 'Citation'], ['🔗 Lien', 'link', 'Insérer un lien'],
       ['⌫ Format', 'removeFormat', 'Effacer la mise en forme']].forEach(function (b) {
        var btn = el('button', { type: 'button', title: b[2], 'aria-label': b[2], text: b[0], 'class': 'bx5628-fbtn' });
        btn.addEventListener('mousedown', function (ev) { ev.preventDefault(); });
        btn.addEventListener('click', function () {
          editor.focus();
          if (b[1] === 'link') {
            var href = window.prompt('Adresse du lien (https://… ou mailto:…)', 'https://');
            if (href && /^(https?:|mailto:)/i.test(href.trim())) document.execCommand('createLink', false, href.trim());
          } else if (b[1].indexOf('formatBlock:') === 0) document.execCommand('formatBlock', false, b[1].split(':')[1]);
          else document.execCommand(b[1], false, null);
        });
        fmt.appendChild(btn);
      });
      form.appendChild(fmt); form.appendChild(editor);
      if (t.attachments && t.attachments.length) {
        var box = el('div', { 'class': 'bx5628-files' }, [el('strong', { text: 'Pièces jointes du message transféré' })]);
        t.attachments.forEach(function (a) {
          var cb = el('input', { type: 'checkbox', value: String(a.index) }); cb.checked = true; keep.push(cb);
          box.appendChild(el('label', { 'class': 'm5-check' }, [cb, el('span', { text: ' ' + a.name + ' · ' + Math.max(1, Math.round(a.size / 1024)) + ' Ko' })]));
        });
        form.appendChild(box);
      }
      files = el('input', { type: 'file', multiple: 'multiple', 'aria-label': 'Joindre des fichiers' });
      form.appendChild(el('label', { 'class': 'bx5628-attach' }, [el('span', { text: '📎 Joindre des fichiers (15 Mo au total)' }), files]));
      // 5.6.70 : documents de l'espace Nextcloud et lien de visioconférence
      var ncBtn = el('button', { type: 'button', 'class': 'ax-btn ghost', text: '📁 Joindre depuis Nextcloud' });
      ncBtn.addEventListener('click', ajouterNextcloud);
      var visioBtn = el('button', { type: 'button', 'class': 'ax-btn ghost', text: '🎥 Lien de visioconférence' });
      visioBtn.addEventListener('click', lienVisio);
      form.appendChild(el('div', { 'class': 'c5670-compose' }, [ncBtn, visioBtn, cloudList]));
    }
    // 5.6.106 (lot R) : zone « Options d'envoi », remplie par le lot E ; repliée sur une ligne dans la rédaction compacte (état résumé)
    form.appendChild(R ? R.optionsEnvoi() : el('div', { 'class': 'bx5628-options-envoi', 'data-lot': 'E' }));
    var sendBtn = el('button', { type: 'submit', 'class': 'ax-btn', text: 'Envoyer' });
    var saveBtn = el('button', { type: 'button', 'class': 'ax-btn ghost', text: 'Enregistrer le brouillon' });
    var cancel = el('button', { type: 'button', 'class': 'ax-btn ghost', text: 'Fermer' });
    form.appendChild(el('div', { 'class': 'bx5628-actions' }, [sendBtn, saveBtn, cancel,
      el('span', { 'class': 'ax-muted', text: 'Enregistré d’abord dans Brouillons ; l’envoi suit votre réglage (Paramètres › Messagerie).' })]));
    var confirmBox = el('div', { 'class': 'bx5628-confirm', hidden: 'hidden', role: 'alertdialog', 'aria-label': 'Confirmer l’envoi' });
    form.appendChild(confirmBox);
    panel.appendChild(form);
    form.setAttribute('data-compose-mode', t.mode || 'nouveau');   // 5.6.129 (lot B, étape 4) : plein écran selon les réglages de la personne
    document.dispatchEvent(new CustomEvent('axh:redaction-ouverte', { detail: { form: form } }));   // 5.6.127 (lot MC) : plein écran, S/MIME
    // 5.6.106 (lot R) : « Annuler » plutôt que « Fermer », état de l'enregistrement automatique, curseur en tête du message
    var auto = null;
    if (R) {
      cancel.textContent = 'Annuler';
      cancel.title = 'Fermer la rédaction (le dernier brouillon enregistré reste dans Brouillons)';
      auto = R.auto(form, function () { return enregistrer(true); },
                    function () { return !inflight.save && !inflight.send && !inflight.confirm && confirmBox.hidden; },
                    S ? { copie: { zone: 'courriel', id: copieId }, lire: contenuCopie } : null);
      form.axhAuto = auto;   // 5.6.108 (lot C, B01) : la rédaction qui la remplace fait d'abord enregistrer les dernières frappes
      R.ajuster(form);
    }
    (t.to ? editor : $('input', to)).focus();
    if (R && t.to) R.curseur(editor);
    // 5.6.121 (lot RD) : rédaction en direct dans cet éditeur ; enregistrement automatique suspendu jusqu'au premier geste de la personne
    var rd = opts && opts.redaction && window.axh56121rd ? window.axh56121rd.monter({ form: form, editor: editor, t: t, auto: auto, saveBtn: saveBtn,
      sendBtn: sendBtn, toast: toast, to: $('input', to), cc: $('input', cc) }) : null;
    if (S && R && auto) {   // 5.6.118 (lot F) : saisie non enregistrée gardée sur ce poste : proposée, jamais reprise d'office
      S.reprise({ zone: 'courriel', id: copieId(), texte: function (x) { return texteCopie(x); }, actuel: texteCopie(contenuCopie()),
        identique: function (x) { return texteCopie(x) === texteCopie(contenuCopie()); },
        appliquer: function (x) {
          $('input', to).value = x.to || ''; $('input', cc).value = x.cc || ''; $('input', bcc).value = x.bcc || ''; $('input', subject).value = x.subject || '';
          if (x.cc) cc.hidden = false;
          if (x.bcc) bcc.hidden = false;
          R.remplir(editor, x.html || '<p><br></p>');
          auto.marquer();
        },
        annoncer: function (m) { toast(m); }, conteneur: form, avant: form.firstChild ? form.firstChild.nextSibling : null });
    }
    function contenuCopie() {   // ce qui est gardé sur ce poste (sans les pièces jointes, jamais copiées localement)
      return { to: $('input', to).value, cc: $('input', cc).value, bcc: $('input', bcc).value, subject: $('input', subject).value, html: editor.innerHTML };
    }
    function texteCopie(x) {
      var corps = '';
      // attributs style retirés AVANT l'analyse : le document analysé hérite de la politique de sécurité de la page (style-src 'self')
      var html = String((x && x.html) || '').replace(/\sstyle\s*=\s*("[^"]*"|'[^']*')/gi, '').replace(/<br\s*\/?>/gi, '\n').replace(/<\/(p|div|li|h[1-6]|blockquote|pre|tr)>/gi, '$&\n');
      try { corps = new DOMParser().parseFromString('<!doctype html><body>' + html, 'text/html').body.textContent || ''; } catch (e) { corps = ''; }
      return [(x && x.to) || '', (x && x.cc) || '', (x && x.bcc) || '', (x && x.subject) || ''].join('\n') + '\n\n' + corps.replace(/\u00a0/g, ' ').trim();
    }
    function signature(p) {   // signature de la demande (pièces : nom, type, taille et clé locale ; jamais leur contenu entier)
      var q = {};
      Object.keys(p).forEach(function (k) { q[k] = p[k]; });
      q.files = (p.files || []).map(function (f) { return [f.name, f.type, f.cle, String(f.data || '').length]; });
      return JSON.stringify(q);
    }
    function signalerAilleurs(r) {   // 5.6.118 (lot F) : brouillon modifié dans un autre onglet — deux versions gardées, comparaison proposée
      var vieux = form.querySelector('[data-sv118-courriel]');
      if (vieux) vieux.remove();
      if (r.precedent_absent && S) { toast(S.T('courriel.absent')); return; }
      if (!r.autre || !S) return;
      var a = r.autre;
      var panneau = S.comparer({ titre: S.T('courriel.titre_ailleurs'), explication: S.T('courriel.ailleurs'), mien: texteCopie(contenuCopie()).split('\n\n').slice(1).join('\n\n'),
        autre: a.texte || '', nomMien: S.T('courriel.ma_version'), nomAutre: S.T('courriel.autre_version'),
        choix: [
          { libelle: S.T('courriel.garder_deux'), principal: true, action: function (sec) { sec.fermer(); } },
          { libelle: S.T('courriel.corbeille_autre'), action: function (sec, b) {
            busy(b, true);
            api(duCompte('m5628/action'), { action: 'trash', uid: a.uid, dossier: a.dossier, uidvalidity: a.uidvalidity, cible: '' })
              .then(function () { toast(S.T('courriel.autre_corbeille')); sec.fermer(); }, function (e) { busy(b, false); toast(e.message, true); });
          } },
          { libelle: S.T('courriel.ouvrir_autre'), action: function () { compose('brouillon', { uid: a.uid, folder: a.dossier, uidvalidity: a.uidvalidity }, c); } }
        ] });
      panneau.setAttribute('data-sv118-courriel', '');
      var actionsBox = form.querySelector('.bx5628-actions');
      form.insertBefore(panneau, actionsBox || null);
    }

    function payload() {
      var base = function (extra) {
        return Object.assign({ mode: t.mode, source_uid: t.source_uid || '', source_uidvalidity: t.source_uidvalidity || '',
                 source_folder: t.source_folder || '', to: $('input', to).value, cc: $('input', cc).value,
                 bcc: $('input', bcc).value, subject: $('input', subject).value, html: editor.innerHTML, draft_uid: state.draftUid, draft_uidvalidity: state.draftValidity,
                 reprise_uid: t.reprise_uid || '', smime: ((form.querySelector('[name="smime"]') || {}).value || ''),
                 identite: identite.value || '', pgp: ((form.querySelector('[name="pgp"]') || {}).value || '') }, extra);   // 5.6.129 (lot B) : identité choisie ; OpenPGP   // 5.6.127 (lot MC) : S/MIME
      };
      if (pj) return pj.payload().then(function (x) {   // 5.6.106 (lot R) : keep, files, nextcloud et draft_keep (empreintes du brouillon)
        var p = base(x.champs);
        Object.defineProperty(p, 'instantane', { value: x.instantane, enumerable: false });
        return p;
      });
      return Promise.all(Array.prototype.map.call(files.files || [], readFile)).then(function (list) {
        return base({ keep: keep.filter(function (k) { return k.checked; }).map(function (k) { return k.value; }), files: list,
                      nextcloud: cloud.map(function (f) { return f.chemin; }) });
      });
    }
    function enregistrer(silencieux) {   // bouton « Enregistrer le brouillon » et enregistrement automatique (5.6.106)
      if (inflight.save) return Promise.reject(new Error('Enregistrement déjà en cours.'));
      var revisionAuto = auto ? auto.revision() : 0;
      inflight.save = true; busy(saveBtn, true);
      return payload().then(function (p) {
        if (state.redaction) p.redaction = state.redaction;   // 5.6.118 (lot F) : repère de la rédaction et numéro de commande stable
        if (cles) p.cle = cles.pour(signature(p));
        return api(duCompte('m5628/brouillon'), p).then(function (r) {
          var ancienneCopie = copieId();
          if (cles) cles.acquitter();
          state.draftUid = r.uid;
          state.draftValidity = r.uidvalidity;
          if (S && ancienneCopie !== copieId()) S.copie.oublier('courriel', ancienneCopie);
          if (pj) pj.apres(r.pieces || [], p.instantane);
          if (auto) auto.enregistre(revisionAuto);
          if (!silencieux && !r.conflit) toast(r.message);
          if (r.conflit || r.precedent_absent) signalerAilleurs(r);
          return r;
        });
      }).then(function (r) { delete inflight.save; busy(saveBtn, false); return r; },
              function (e) { delete inflight.save; busy(saveBtn, false); throw e; });
    }
    cancel.addEventListener('click', function () {
      if (rd && rd.nonEnregistre() && !window.confirm('Fermer sans enregistrer le projet rédigé ? Il n’est ni enregistré ni envoyé.')) return;   // 5.6.121 (lot RD)
      if (auto && auto.sale() && !window.confirm('Fermer sans enregistrer les dernières modifications ? Le dernier brouillon enregistré reste dans Brouillons.')) return;
      if (rd && rd.enCours()) rd.arreter();
      if (auto) auto.arreter(true);   // fermeture voulue (confirmée) : rien n'est enregistré après coup, copie locale retirée
      c.clear();
    });
    saveBtn.addEventListener('click', function () {
      if (inflight.save) return;
      enregistrer(false).then(function () { if (rd) rd.enregistre(); }).catch(function (e) { toast(e.message, true); });   // 5.6.121 (lot RD) : geste de la personne
    });
    form.addEventListener('submit', function (ev) {
      ev.preventDefault();
      if (!($('input', to).value + $('input', cc).value + $('input', bcc).value).trim()) { $('input', to).focus(); toast('Indiquez au moins un destinataire.', true); return; }
      if (identite.tagName === 'SELECT' && !identite.value) { identite.focus(); toast('Choisissez l’adresse qui répond.', true); return; }   // 5.6.129 (lot B)
      if (inflight.send) return; inflight.send = true; busy(sendBtn, true);
      if (rd) { if (rd.enCours()) rd.arreter(); rd.enregistre(); }   // 5.6.121 (lot RD) : « Envoyer » est le geste ; aperçu et confirmation inchangés
      payload().then(function (p) { return api(duCompte('m5628/envoyer'), p); }).then(function (r) {
        state.draftUid = (r.draft || {}).uid || state.draftUid;
        state.draftValidity = (r.draft || {}).uidvalidity || state.draftValidity;
        if (!r.token) { showRefusal(r); return; }
        if (r.confirm_each === false) { sendDirect(r); return; }   // 5.6.36 : réglage « sans seconde confirmation »
        showConfirm(r);
      }).catch(function (e) { toast(e.message, true); }).then(function () { delete inflight.send; busy(sendBtn, false); });
    });

    // 5.6.106 (lot E) : la confirmation met le message dans la file d'envoi du serveur (options de la zone « Options d'envoi ») ; le
    // travailleur l'envoie après le délai d'annulation ou à l'heure programmée. « Annuler » (bandeau) remet ce même formulaire dans la
    // rédaction : le message n'a jamais quitté Brouillons. Sans v56106-envoi.js : route précédente (file d'envoi, sans option).
    var envoi = function () { return window.axh56106Envoi || null; };
    if (envoi()) envoi().equiper(form.querySelector('.bx5628-options-envoi'));
    if (opts && opts.plusTard && envoi() && envoi().programmer) {   // 5.6.115 (D2) : réponse différée, horaire au choix de la personne
      envoi().programmer(form.querySelector('.bx5628-options-envoi'));
      toast('Réponse différée : choisissez l’horaire d’envoi, écrivez votre réponse, puis « Envoyer ». Rien ne part sans votre confirmation.');
    }
    function confirmer(r) {
      if (envoi()) return envoi().confirmer(r, form, { reprendre: reprendre });
      return api(duCompte('m5628/envoyer/confirmer'), { token: r.token });
    }
    function reprendre() { confirmBox.hidden = true; c.panel.textContent = ''; c.panel.appendChild(form); if (auto) auto.reprendre(); editor.focus(); }
    function fini(x) { if (auto) auto.arreter(true); document.dispatchEvent(new CustomEvent('axh:courriel-envoye')); if (!x.bandeau) toast(x.message); c.clear(); c.reload(); }   // 5.6.127 (lot MC) : arrêt du chronomètre   // 5.6.108 : le brouillon en file n'est plus remplacé
    function sendDirect(r) {
      inflight.confirm = true; busy(sendBtn, true);
      toast('Envoi en cours…');
      setTimeout(function () {
        confirmer(r).then(fini)
          .catch(function (e) { toast(e.message, true); }).then(function () { delete inflight.confirm; busy(sendBtn, false); });
      }, Math.round(((r.min_delay || 1) * 1000) + 250));
    }
    function controle122(cb) {   // 5.6.122 (HV7) : script de vérification chargé à la demande
      if (window.ax122Controle) { cb(window.ax122Controle); return; }
      var sc = document.createElement('script');
      sc.src = prefix + '/static/v56122-controle.js';
      sc.onload = function () { cb(window.ax122Controle); };
      document.head.appendChild(sc);
    }
    function showRefusal(r) {
      confirmBox.textContent = ''; confirmBox.hidden = false; confirmBox.className = 'bx5628-confirm bad';
      confirmBox.appendChild(el('p', { text: r.message }));
      if (/^controle_envoi_(a_valider|a_revalider)$/.test(String(r.reason || ''))) {   // 5.6.122 (HV7) : vérification puis nouvel essai
        var hote = el('div', { 'data-ce122-hote': '' });
        var verif = el('button', { type: 'button', 'class': 'ax-btn', 'data-ce122-ouvrir': '', text: 'Vérifier avant remise' });
        verif.addEventListener('click', function () {
          controle122(function (C) {
            C.ouvrir(hote, { uid: state.draftUid, uidvalidity: state.draftValidity }, function () {
              confirmBox.hidden = true;
              if (form.requestSubmit) form.requestSubmit(); else sendBtn.click();
            });
          });
        });
        confirmBox.appendChild(verif); confirmBox.appendChild(hote);
      }
      if (r.reason === 'envoi_desactive' || r.reason === 'smtp_non_configure') {
        confirmBox.appendChild(el('p', {}, [el('a', { href: prefix + '/parametres?rubrique=messagerie#envoi5636', text: 'Activer l’envoi depuis AxiorHub (Paramètres › Messagerie › Envoi depuis AxiorHub)' })]));
      }
    }
    // 5.6.122 : « Quand l'envoyer ? » dans la confirmation elle-même (une seule étape : destinataires, objet, quand) ; mêmes horaires que
    // À relire. Le choix est reporté dans la zone « Options d'envoi » avant la confirmation : même file, mêmes garde-fous.
    function blocQuand() {
      var serie = 'u115-quand-' + Math.random().toString(36).slice(2, 8), choix = { maintenant: '' };
      var quand = el('fieldset', { 'class': 'u115-quand', 'data-u115-quand': '' }, [el('legend', { text: 'Quand l’envoyer ?' })]);
      var date = el('input', { type: 'datetime-local', step: '60', 'data-u115-date': '', 'aria-label': 'Date et heure d’envoi (heure du cabinet)', hidden: 'hidden' });
      var option = function (cle, libelle) {
        var id = serie + '-' + cle, radio = el('input', { type: 'radio', name: serie, id: id, value: cle, 'data-u115-choix': cle });
        quand.appendChild(el('label', { 'for': id, 'class': 'u115-choix' }, [radio, document.createTextNode(' ' + libelle)]));
        return radio;
      };
      var d = envoi().delai ? envoi().delai() : 10;
      var maintenant = option('maintenant', 'Maintenant' + (d ? ' (annulation possible pendant ' + d + ' s)' : ' (sans délai d’annulation : réglage du compte)'));
      envoi().horaires().forEach(function (h) { option(h.cle, h.libelle); choix[h.cle] = h.quand; });
      option('date', 'Date choisie…');
      quand.appendChild(date);
      maintenant.checked = true;
      var choisi = function () { var x = quand.querySelector('input[type=radio]:checked'); return x ? x.value : 'maintenant'; };
      quand.addEventListener('change', function () {
        date.hidden = choisi() !== 'date';
        if (!date.hidden) {
          var min = new Date(Date.now() + 2 * 60 * 1000), pad = function (n) { return (n < 10 ? '0' : '') + n; };
          date.min = min.getFullYear() + '-' + pad(min.getMonth() + 1) + '-' + pad(min.getDate()) + 'T' + pad(min.getHours()) + ':' + pad(min.getMinutes());
          date.focus({ preventScroll: true });
        }
      });
      // heure choisie : '' = maintenant, null = date manquante
      return { node: quand, choisi: choisi, heure: function () { var c = choisi(); return c === 'date' ? (date.value || null) : (choix[c] || ''); },
               focusDate: function () { date.focus({ preventScroll: true }); } };
    }
    function reporterQuand(heure) {   // l'horaire choisi dans la confirmation devient celui de « Programmer l'envoi » (zone « Options d'envoi »)
      var zone = form.querySelector('.bx5628-options-envoi'), prog = zone && zone.querySelector('.e106-programmer'), champ = zone && zone.querySelector('.e106-quand');
      if (!prog || !champ) return false;
      if (heure) { champ.value = heure; if (!prog.checked) { prog.checked = true; prog.dispatchEvent(new Event('change', { bubbles: true })); } champ.value = heure; }
      return true;
    }
    function showConfirm(r) {
      var s = r.summary || {};
      confirmBox.textContent = ''; confirmBox.hidden = false; confirmBox.className = 'bx5628-confirm';
      confirmBox.appendChild(el('h3', { text: 'Confirmer l’envoi' }));
      var dl = el('dl');
      var opts = envoi() ? envoi().resume(form) : { lignes: [], programme: false };   // 5.6.106 (lot E) : options choisies, rappelées ici
      var bq = !opts.programme && envoi() && envoi().horaires && form.querySelector('.e106-programmer') ? blocQuand() : null;   // 5.6.122
      [['À', s.to], ['Cc', s.cc], ['Cci', s.bcc], ['Objet', s.subject], ['Pièces jointes', (s.attachments || []).map(function (a) { return a.filename; }).join(', ')]].concat(opts.lignes).forEach(function (row) {
        if (bq && row[0] === 'Départ') return;   // le départ se choisit juste en dessous
        if (row[1]) { dl.appendChild(el('dt', { text: row[0] })); dl.appendChild(el('dd', { text: row[1] })); }
      });
      confirmBox.appendChild(dl);
      if (bq) confirmBox.appendChild(bq.node);
      var go = el('button', { type: 'button', 'class': 'ax-btn', text: opts.programme ? 'Confirmer l’envoi programmé' : 'Confirmer l’envoi', disabled: 'disabled' });
      if (bq) bq.node.addEventListener('change', function () { go.textContent = bq.choisi() === 'maintenant' ? 'Confirmer l’envoi' : 'Programmer l’envoi'; });
      var back = el('button', { type: 'button', 'class': 'ax-btn ghost', text: 'Revenir au message' });
      confirmBox.appendChild(el('div', { 'class': 'bx5628-actions' }, [go, back]));
      setTimeout(function () { go.disabled = false; go.focus(); }, Math.round(((r.min_delay || 1) * 1000) + 250));
      back.addEventListener('click', function () { confirmBox.hidden = true; });
      go.addEventListener('click', function () {
        if (inflight.confirm) return;
        if (bq) {
          var heure = bq.heure();
          if (heure === null) { toast('Choisissez la date et l’heure d’envoi.', true); bq.focusDate(); return; }
          reporterQuand(heure);
        }
        inflight.confirm = true; busy(go, true);
        confirmer(r).then(fini).catch(function (e) { toast(e.message, true); }).then(function () { delete inflight.confirm; busy(go, false); });
      });
    }
  }

  // 5.6.106 (lot R) : compose('brouillon', {uid}, c) rouvre un brouillon du dossier Brouillons (signature de compose inchangée)
  window.axh5628 = { toolbar: toolbar, compose: compose };

  // bouton « Nouveau message » dans la boîte de réception
  document.addEventListener('DOMContentLoaded', function () {
    var head = $('#bx5625 .bx5625-head');
    if (!head || head.querySelector('.bx5628-new')) return;
    var b = el('button', { type: 'button', 'class': 'ax-btn bx5628-new', text: '✉ Nouveau message' });
    b.addEventListener('click', function () { if (window.axh5625Ctx) compose('nouveau', null, window.axh5625Ctx()); });
    head.insertBefore(b, head.firstChild.nextSibling);
    // 5.6.32 : signature, police et règles de la messagerie
    var s = el('a', { 'class': 'ax-btn ghost bx5632-settings', href: prefix + '/parametres?rubrique=messagerie', text: '⚙ Signature et règles' });
    head.insertBefore(s, b.nextSibling);
  });
})();
