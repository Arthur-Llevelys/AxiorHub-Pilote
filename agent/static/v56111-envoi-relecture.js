/* AxiorHub 5.6.111 (lot U, U01) — « Envoyer… » raccordé dans le lecteur commun d'À relire (page et fenêtre d'Aujourd'hui).
   Aucune capacité nouvelle : l'envoi existant (send490 : aperçu puis confirmation, routes /api440/send/prepare et send/confirm, garde des
   courriels revue à l'aperçu et à l'effet) est rendu visible là où l'avocat relit. Effets distincts : Retenir n'envoie rien, Déposer dans
   Brouillons n'envoie rien, Envoyer… montre destinataires et objet puis attend un second clic. Une proposition se dépose d'abord dans
   Brouillons ; c'est le brouillon relu chez le fournisseur qui part. Textes en français (traduits par v5634t.js).
   5.6.115 (D1) : la confirmation ne fait plus partir le message hors file (/api440/send/confirm) : elle le met dans la file des envois
   programmés (m56106/envoi/confirmer, via window.axh56106Envoi), avec le choix du départ : maintenant (délai d'annulation du compte,
   bandeau « Annuler »), dans 1 h, ce soir 18 h, demain 9 h, lundi 9 h ou à la date choisie ; trace et annulation dans « Envois programmés ».
   Garde-fous inchangés : seul le second clic d'une personne met en file, droits et compte relus au départ, suspension, plafond, journal ;
   un brouillon qui contient encore un choix (« [[…]] », variantes) est refusé dès l'aperçu (sens5643.blocage_envoi). */
(function () {
  'use strict';
  function meta(nom) { var m = document.querySelector('meta[name="' + nom + '"]'); return m ? m.content : ''; }
  var prefix = meta('axiorhub-prefix');
  var statut = null;
  function etatEnvoi() {
    if (!statut) {
      statut = fetch(prefix + '/api440/send/status', { credentials: 'same-origin', cache: 'no-store', headers: { Accept: 'application/json' } })
        .then(function (r) { return r.ok ? r.json() : {}; }).catch(function () { return {}; });
    }
    return statut;
  }
  function appel(chemin, corps) {
    var init = { credentials: 'same-origin', cache: 'no-store', redirect: 'error', headers: { Accept: 'application/json' } };
    if (corps) {
      init.method = 'POST';
      init.headers['Content-Type'] = 'application/json';
      init.headers['X-CSRF-Token'] = meta('axiorhub-csrf');
      init.body = JSON.stringify(corps);
    }
    return fetch(prefix + chemin, init).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (d) {
        if (!r.ok) { var ex = new Error(d.message || 'Envoi impossible pour le moment.'); throw ex; }
        return d;
      });
    });
  }
  function el(tag, attrs, texte) {
    var n = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) { n.setAttribute(k, attrs[k]); });
    if (texte) n.textContent = texte;
    return n;
  }

  function equiper(article) {
    if (article.hasAttribute('data-u111-envoi-pret')) return;
    var pied = article.querySelector('[data-ax100-actions]');
    if (!pied) return;
    article.setAttribute('data-u111-envoi-pret', '1');
    var bloc = el('span', { 'class': 'u111-envoi', 'data-u111-envoi': '' });
    var bouton = el('button', { type: 'button', 'class': 'ax-btn', 'data-u111-envoyer': '', 'aria-expanded': 'false' }, 'Envoyer…');   // 5.6.115 (E3) : action principale
    var activer = el('a', { 'class': 'ax-btn ghost', 'data-u111-activer': '', href: prefix + '/parametres?rubrique=messagerie#envoi5636' },
      'Envoyer depuis AxiorHub : à activer');
    var note = el('span', { 'class': 'u111-envoi-note', 'data-u111-envoi-note': '' });
    bloc.appendChild(bouton); bloc.appendChild(activer); bloc.appendChild(note);
    bloc.hidden = true; bouton.hidden = true; activer.hidden = true;
    var panneau = el('div', { 'class': 'ax101-panneau u111-confirmer', 'data-u111-confirmer': '', role: 'group', 'aria-label': 'Confirmer l’envoi' });
    panneau.hidden = true;
    var resume = el('p', { 'data-u111-resume': '' });
    // 5.6.115 (D1) : quand partir ? Un seul choix, « Maintenant » par défaut ; la date choisie n'apparaît qu'avec son bouton.
    var serie = 'u115-quand-' + Math.random().toString(36).slice(2, 8);
    var quand = el('fieldset', { 'class': 'u115-quand', 'data-u115-quand': '' });
    quand.appendChild(el('legend', {}, 'Quand l’envoyer ?'));
    var date = el('input', { type: 'datetime-local', step: '60', 'data-u115-date': '', 'aria-label': 'Date et heure d’envoi (heure du cabinet)' });
    date.hidden = true;
    function option(cle, libelle) {
      var id = serie + '-' + cle;
      var radio = el('input', { type: 'radio', name: serie, id: id, value: cle, 'data-u115-choix': cle });
      var lab = el('label', { 'for': id, 'class': 'u115-choix' });
      lab.appendChild(radio); lab.appendChild(document.createTextNode(' ' + libelle));
      quand.appendChild(lab);
      return radio;
    }
    var maintenant = null, choix = {};
    var envoi = function () { return window.axh56106Envoi || null; };
    // horaires recalculés à chaque ouverture (une page restée ouverte longtemps ne propose jamais une heure passée)
    function remplirChoix() {
      Array.prototype.slice.call(quand.querySelectorAll('label')).forEach(function (l) { l.remove(); });
      date.remove();
      var d = envoi() ? envoi().delai() : 10;
      maintenant = option('maintenant', 'Maintenant' + (d ? ' (annulation possible pendant ' + d + ' s)' : ' (sans délai d’annulation : réglage du compte)'));
      choix = { maintenant: '' };
      (envoi() ? envoi().horaires() : []).forEach(function (h) { option(h.cle, h.libelle); choix[h.cle] = h.quand; });
      option('date', 'Date choisie…');
      quand.appendChild(date);
      maintenant.checked = true;
    }
    function choisi() { var r = quand.querySelector('input[type=radio]:checked'); return r ? r.value : 'maintenant'; }
    var confirmer = el('button', { type: 'button', 'class': 'ax-btn', 'data-u111-confirmer-envoi': '' }, 'Confirmer l’envoi');
    quand.addEventListener('change', function () {
      var c = choisi();
      date.hidden = c !== 'date';
      if (c === 'date') {
        var min = new Date(Date.now() + 2 * 60 * 1000), pad = function (n) { return (n < 10 ? '0' : '') + n; };
        date.min = min.getFullYear() + '-' + pad(min.getMonth() + 1) + '-' + pad(min.getDate()) + 'T' + pad(min.getHours()) + ':' + pad(min.getMinutes());
        date.focus({ preventScroll: true });
      }
      confirmer.textContent = c === 'maintenant' ? 'Confirmer l’envoi' : 'Programmer l’envoi';
    });
    var annuler = el('button', { type: 'button', 'class': 'ax-btn ghost', 'data-u111-annuler': '' }, 'Annuler');
    var annonce = el('p', { 'class': 'u111-envoi-statut', role: 'status', 'aria-live': 'polite', 'data-u111-envoi-statut': '' });
    var suivi = el('a', { 'class': 'u115-suivi', 'data-u115-envois': '', href: prefix + '/courriels?vue=boite#envois-programmes' }, 'Voir les envois programmés');
    suivi.hidden = true;
    panneau.appendChild(resume); panneau.appendChild(quand); panneau.appendChild(confirmer); panneau.appendChild(annuler);
    // 5.6.115 (E3) : « Envoyer… » est une action principale du lecteur (emplacement réservé), jamais rangée dans « Plus »
    var place = pied.querySelector('[data-ax115-principales]'), deposer = pied.querySelector('[data-action="deposer"]');
    if (place) place.insertBefore(bloc, place.firstChild); else pied.insertBefore(bloc, deposer ? deposer.nextSibling : null);
    pied.appendChild(panneau);
    pied.appendChild(annonce);
    pied.appendChild(suivi);
    var jeton = '';
    var ranger = function () { if (typeof article.axRanger === 'function') article.axRanger(); };

    function fermer() { panneau.hidden = true; jeton = ''; bouton.setAttribute('aria-expanded', 'false'); }
    function maj() {
      var type = article.getAttribute('data-type') || '', etat = article.getAttribute('data-etat') || '';
      fermer();
      annonce.textContent = '';
      suivi.hidden = true;
      if (!article.getAttribute('data-id')) { bloc.hidden = true; ranger(); return; }
      if (type === 'proposition') {
        bloc.hidden = false; bouton.hidden = true; activer.hidden = true;
        note.textContent = 'Pour envoyer : « Mettre dans mes brouillons » (menu « Plus »), puis « Envoyer… » sur le brouillon.';
        ranger();
        return;
      }
      if (type !== 'imap' || etat === 'remplace' || etat === 'ecarte') { bloc.hidden = true; ranger(); return; }
      bloc.hidden = false; note.textContent = '';
      ranger();
      etatEnvoi().then(function (s) {
        var actif = Boolean(s && s.enabled);
        bouton.hidden = !actif;
        activer.hidden = actif;
        if (!actif) note.textContent = '';
        ranger();
      });
    }
    new MutationObserver(maj).observe(article, { attributes: true, attributeFilter: ['data-id', 'data-type', 'data-etat'] });
    maj();

    bouton.addEventListener('click', function () {
      var id = article.getAttribute('data-id');
      if (!id) return;
      bouton.disabled = true;
      annonce.textContent = 'Préparation de l’aperçu d’envoi…';
      appel('/api440/m56100/relecture/' + encodeURIComponent(id)).then(function (d) {
        var zone = article.querySelector('[data-ax100-texte]');
        if (zone && typeof d.corps === 'string' && zone.value !== d.corps) {
          throw new Error('Enregistrez d’abord votre texte : c’est la version enregistrée dans Brouillons qui part.');
        }
        var m = /^v(\d+)u(\d+)$/.exec(String(d.revision || ''));
        if (!m) throw new Error('Brouillon introuvable dans la messagerie : rien n’est envoyé.');
        return appel('/api440/send/prepare', { uid: m[2], uidvalidity: m[1] });
      }).then(function (p) {
        var s = p.summary || {};
        jeton = p.token || '';
        resume.textContent = 'À : ' + (s.to || '') + (s.cc ? ' · Cc : ' + s.cc : '') + ' · Objet : ' + (s.subject || '(sans objet)') +
          ' · ' + (s.recipient_count || 0) + ' destinataire(s)' + ((s.attachments || []).length ? ' · ' + s.attachments.length + ' pièce(s) jointe(s)' : '');
        remplirChoix();
        date.hidden = true; date.value = ''; confirmer.textContent = 'Confirmer l’envoi';
        panneau.hidden = false;
        bouton.setAttribute('aria-expanded', 'true');
        annonce.textContent = 'Vérifiez les destinataires et l’objet, choisissez quand l’envoyer, puis confirmez. Rien n’est parti.';
        confirmer.disabled = true;
        window.setTimeout(function () { confirmer.disabled = false; maintenant.focus({ preventScroll: true }); }, Math.max(1000, (p.min_delay || 1) * 1000));
      }).catch(function (ex) { annonce.textContent = ex.message; }).then(function () { bouton.disabled = false; });
    });
    confirmer.addEventListener('click', function () {
      if (!jeton) return;
      var c = choisi(), heure = c === 'date' ? date.value : (choix[c] || '');
      if (c === 'date' && !heure) { annonce.textContent = 'Choisissez la date et l’heure d’envoi.'; date.focus({ preventScroll: true }); return; }
      if (!envoi()) { annonce.textContent = 'Envoi impossible pour le moment : rechargez la page.'; return; }
      confirmer.disabled = true;
      var t = jeton; jeton = '';
      envoi().confirmerQuand(t, heure, {}).then(function (r) {
        panneau.hidden = true;
        bouton.setAttribute('aria-expanded', 'false');
        annonce.textContent = r.genre === 'programme' ? (r.message || 'Envoi programmé.') :
          'Envoi dans quelques secondes : « Annuler » reste possible dans le bandeau. Rien ne part sans ce délai.';
        suivi.hidden = false;
      }).catch(function (ex) { annonce.textContent = ex.message; confirmer.disabled = false; jeton = t; });
    });
    annuler.addEventListener('click', function () { fermer(); annonce.textContent = 'Envoi annulé : rien n’est parti.'; bouton.focus({ preventScroll: true }); });
  }

  function tout() { Array.prototype.forEach.call(document.querySelectorAll('[data-ax100-lecteur]'), equiper); }
  tout();
  var prevu = false;   // une passe par image au plus : la page peut changer souvent (liste, fragments)
  new MutationObserver(function () { if (prevu) return; prevu = true; window.requestAnimationFrame(function () { prevu = false; tout(); }); })
    .observe(document.body, { childList: true, subtree: true });
})();
