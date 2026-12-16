/* AxiorHub 5.6.111 (lot U, U01) — « Envoyer… » raccordé dans le lecteur commun d'À relire (page et fenêtre d'Aujourd'hui).
   Aucune capacité nouvelle : l'envoi existant (send490 : aperçu puis confirmation, routes /api440/send/prepare et send/confirm, garde des
   courriels revue à l'aperçu et à l'effet) est rendu visible là où l'avocat relit. Effets distincts : Retenir n'envoie rien, Déposer dans
   Brouillons n'envoie rien, Envoyer… montre destinataires et objet puis attend un second clic. Une proposition se dépose d'abord dans
   Brouillons ; c'est le brouillon relu chez le fournisseur qui part. Textes en français (traduits par v5634t.js).
   5.6.115 (D1) : la confirmation ne fait plus partir le message hors file (/api440/send/confirm) : elle le met dans la file des envois
   programmés (m56106/envoi/confirmer, via window.axh56106Envoi), avec le choix du départ : maintenant (délai d'annulation du compte,
   bandeau « Annuler »), dans 1 h, ce soir 18 h, demain 9 h, lundi 9 h ou à la date choisie ; trace et annulation dans « Envois programmés ».
   Garde-fous inchangés : seul le second clic d'une personne met en file, droits et compte relus au départ, suspension, plafond, journal ;
   un brouillon qui contient encore un choix (« [[…]] », variantes) est refusé dès l'aperçu (sens5643.blocage_envoi).
   5.6.122 : un seul geste. « Envoyer… » est aussi proposé sur une réponse préparée (proposition) : le clic enregistre la saisie en cours,
   dépose le projet dans Brouillons (même commande que « Mettre dans mes brouillons », rien n'est envoyé), demande l'aperçu, puis ouvre la
   SEULE confirmation (destinataires, objet, quand). Rien ne part sans « Confirmer l'envoi » ; droits, réglages et règles par dossier sont
   ceux de l'aperçu (send/prepare). Annuler : le projet reste dans Brouillons, rien n'est parti. */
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
        if (!r.ok) { var ex = new Error(d.message || 'Envoi impossible pour le moment.'); ex.code = d.error || d.reason || ''; throw ex; }
        return d;
      });
    });
  }
  function cle() {   // clé d'idempotence du dépôt (un double clic ne dépose qu'un brouillon)
    var a = new Uint8Array(16);
    (window.crypto || window.msCrypto).getRandomValues(a);
    return Array.prototype.map.call(a, function (x) { return ('0' + x.toString(16)).slice(-2); }).join('');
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

    var depot = null;   // 5.6.122 : réponse préparée déposée dans Brouillons par ce clic (le lecteur passe à la suite après la décision)
    var cible = null, hote122 = el('div', { 'data-ce122-hote': '' });   // 5.6.122 (HV7) : brouillon visé par l'aperçu ; panneau de vérification
    hote122.hidden = true; pied.appendChild(hote122);
    function controle122(cb) {
      if (window.ax122Controle) { cb(window.ax122Controle); return; }
      var sc = document.createElement('script'); sc.src = prefix + '/static/v56122-controle.js';
      sc.onload = function () { cb(window.ax122Controle); }; document.head.appendChild(sc);
    }
    function fermer() { panneau.hidden = true; jeton = ''; bouton.setAttribute('aria-expanded', 'false'); }
    function finDepot(message) {   // le lecteur range la réponse déposée et ouvre la suivante, puis le message de l'envoi est redit
      var d = depot; depot = null;
      if (!d || typeof article.axApresDepot !== 'function') { annonce.textContent = message; return Promise.resolve(); }
      return Promise.resolve(article.axApresDepot(d.id, d.recu)).catch(function () { return null; }).then(function () { annonce.textContent = message; });
    }
    function maj() {
      var type = article.getAttribute('data-type') || '', etat = article.getAttribute('data-etat') || '';
      fermer();
      annonce.textContent = '';
      suivi.hidden = true;
      if (!article.getAttribute('data-id')) { bloc.hidden = true; ranger(); return; }
      // 5.6.122 : une réponse préparée s'envoie aussi d'ici (dépôt dans Brouillons puis la même confirmation), sans repasser par Brouillons
      if ((type !== 'imap' && type !== 'proposition') || etat === 'remplace' || etat === 'ecarte' || etat === 'depose') { bloc.hidden = true; ranger(); return; }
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
      var type = article.getAttribute('data-type') || '';
      bouton.disabled = true;
      annonce.textContent = 'Préparation de l’aperçu d’envoi…';
      // 5.6.122 : la saisie en cours est d'abord enregistrée (plus de « Enregistrez d'abord votre texte » à la main)
      Promise.resolve(typeof article.axSauver === 'function' ? article.axSauver() : false).catch(function () { return false; }).then(function () {
        return appel('/api440/m56100/relecture/' + encodeURIComponent(id));
      }).then(function (d) {
        var zone = article.querySelector('[data-ax100-texte]');
        if (type === 'proposition') {   // dépôt dans Brouillons (rien n'est envoyé), puis aperçu du brouillon déposé
          annonce.textContent = 'Dépôt du projet dans Brouillons (rien n’est envoyé)…';
          return appel('/api440/m56100/relecture/' + encodeURIComponent(id) + '/deposer',
            { revision: d.revision, corps: zone ? zone.value : d.corps, cle: cle() }).then(function (recu) {
            if (!recu || recu.etat !== 'depose' || !recu.uid) throw new Error((recu && recu.message) || 'Dépôt dans Brouillons non confirmé : rien n’est envoyé.');
            depot = { id: id, recu: recu };
            cible = { uid: recu.uid, uidvalidity: '' };
            return appel('/api440/send/prepare', { uid: recu.uid, uidvalidity: '' });
          });
        }
        if (zone && typeof d.corps === 'string' && zone.value !== d.corps) {
          throw new Error('Enregistrez d’abord votre texte : c’est la version enregistrée dans Brouillons qui part.');
        }
        var m = /^v(\d+)u(\d+)$/.exec(String(d.revision || ''));
        if (!m) throw new Error('Brouillon introuvable dans la messagerie : rien n’est envoyé.');
        cible = { uid: m[2], uidvalidity: m[1] };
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
      }).catch(function (ex) {
        if (/^controle_envoi_(a_valider|a_revalider)$/.test(String(ex.code || '')) && cible) {   // 5.6.122 (HV7) : vérifier, puis préparer de nouveau
          annonce.textContent = ex.message;
          var c = cible;
          controle122(function (C) { C.ouvrir(hote122, c, function () { hote122.hidden = true; bouton.click(); }); });
          return;
        }
        if (depot) return finDepot('Le projet est dans Brouillons ; l’envoi n’a pas été préparé : ' + ex.message);
        annonce.textContent = ex.message;
      }).then(function () { bouton.disabled = false; });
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
        var message = r.genre === 'programme' ? (r.message || 'Envoi programmé.') :
          'Envoi dans quelques secondes : « Annuler » reste possible dans le bandeau. Rien ne part sans ce délai.';
        annonce.textContent = message;
        suivi.hidden = false;
        if (depot) return finDepot(message).then(function () { suivi.hidden = false; });
      }).catch(function (ex) { annonce.textContent = ex.message; confirmer.disabled = false; jeton = t; });
    });
    annuler.addEventListener('click', function () {
      fermer();
      if (depot) { finDepot('Envoi annulé : rien n’est parti. Le projet est dans Brouillons.'); return; }
      annonce.textContent = 'Envoi annulé : rien n’est parti.'; bouton.focus({ preventScroll: true });
    });
  }

  function tout() { Array.prototype.forEach.call(document.querySelectorAll('[data-ax100-lecteur]'), equiper); }
  tout();
  var prevu = false;   // une passe par image au plus : la page peut changer souvent (liste, fragments)
  new MutationObserver(function () { if (prevu) return; prevu = true; window.requestAnimationFrame(function () { prevu = false; tout(); }); })
    .observe(document.body, { childList: true, subtree: true });
})();
