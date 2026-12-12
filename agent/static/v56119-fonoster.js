/* AxiorHub 5.6.120 (lot FO) — carte « Accueil téléphonique » (Paramètres › Connexions, guide d'installation, /accueil-administratif).
   1. moteur (Twilio / Fonoster, enregistré aussitôt) ; 2. ligne SIP ou Twilio ; 3. « Générer le jeton de liaison » (jamais affiché) ;
   4. voix et reconnaissance ; 5. « Vérifier l'état de Fonoster » et « Appel d'essai » (simulé, 5.6.119) ; 6. pont et Fonoster sur le
   serveur (récapitulatif, installer, démarrer, arrêter, mettre à jour, désinstaller — seulement si l'installation est proposée).
   Les champs d'un moteur ne sont montrés que si ce moteur est choisi (attribut hidden). Tout est construit en nœuds de texte. */
(function () {
  'use strict';
  if (window.__axiorhub56120tel) return;
  window.__axiorhub56120tel = true;
  var racine = document.getElementById('telephonie56120');
  if (!racine) return;
  var meta = function (n) { return (document.querySelector('meta[name="' + n + '"]') || {}).content || ''; };
  var prefix = meta('axiorhub-prefix'), csrf = meta('axiorhub-csrf');
  var API = prefix + '/api440/m56119/fonoster/';
  var zone = document.getElementById('f119-resultat'), cellule = document.getElementById('f119-joignable');
  var statut = document.getElementById('t120-statut');
  var guide = racine.getAttribute('data-contexte') === 'guide';
  function el(tag, cls, text) { var n = document.createElement(tag); if (cls) n.className = cls; if (text !== undefined) n.textContent = text; return n; }
  function tous(sel, base) { return Array.prototype.slice.call((base || racine).querySelectorAll(sel)); }
  function lire(r) {
    return r.json().catch(function () { return { error: 'reponse_invalide', message: 'Réponse inattendue du serveur.' }; })
      .then(function (d) { if ((d && d.error) || !r.ok) throw new Error((d && (d.message || d.error)) || ('HTTP ' + r.status)); return d; });
  }
  function poster(route, corps) {
    return fetch(API + route, { method: 'POST', credentials: 'same-origin', cache: 'no-store',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }, body: JSON.stringify(corps || {}) }).then(lire);
  }
  function revision() { return Number(racine.getAttribute('data-revision') || '0'); }
  function nouvelleRevision(d) { if (d && typeof d.revision === 'number') racine.setAttribute('data-revision', String(d.revision)); return d; }
  function dire(texte, erreur) {
    if (!statut) return;
    statut.textContent = texte || '';
    statut.className = 't120-statut' + (erreur ? ' ax-alert' : '');
  }

  /* ------------------------------------------------------------------ 1. moteur : visibilité des champs */
  function montrer(moteur) {
    racine.setAttribute('data-moteur', moteur);
    tous('[data-t120-pour]').forEach(function (n) { n.hidden = n.getAttribute('data-t120-pour') !== moteur; });
    tous('[data-t120-moteur]').forEach(function (b) { b.setAttribute('aria-pressed', b.getAttribute('data-t120-moteur') === moteur ? 'true' : 'false'); });
    var titre = racine.querySelector('[data-t120-titre-voix]');
    if (titre) titre.textContent = moteur === 'fonoster' ? '4. Voix et reconnaissance' : '3. Voix et annonce';
    var cel = racine.querySelector('.t120-etat tbody tr td');
    if (cel) cel.textContent = moteur === 'fonoster' ? 'Fonoster, sur le serveur du cabinet' : 'Twilio Voice (par défaut)';
    if (guide) {   // guide d'installation : les champs et la vérification de Twilio sont ceux du formulaire du guide
      ['g5631-telephonie-callback', 'g5631-telephonie-token'].forEach(function (id) {
        var c = document.getElementById(id), bloc = c && c.closest('.g5631-field');
        if (bloc) { bloc.hidden = moteur !== 'twilio'; bloc.style.display = moteur === 'twilio' ? '' : 'none'; }
      });
      var test = document.querySelector('.g5631-test');
      if (test) { test.hidden = moteur !== 'twilio'; test.style.display = moteur === 'twilio' ? '' : 'none'; }
    }
  }
  montrer(racine.getAttribute('data-moteur') || 'twilio');

  function choisir(b) {
    var moteur = b.getAttribute('data-t120-moteur');
    if (moteur === racine.getAttribute('data-moteur')) return;
    b.disabled = true;
    dire('Enregistrement…');
    poster('moteur', { revision: revision(), moteur: moteur }).then(nouvelleRevision)
      .then(function (d) { montrer(d.moteur); dire(d.message); })
      .catch(function (x) { dire(x.message, true); })
      .then(function () { b.disabled = false; });
  }

  /* ------------------------------------------------------------------ enregistrer les champs visibles */
  function visible(n) { var p = n.closest('[data-t120-pour]'); return !p || !p.hidden; }
  function enregistrer(b) {
    var valeurs = {};
    tous('[data-t120]').filter(visible).forEach(function (n) {
      var cle = n.getAttribute('data-t120');
      if (n.type === 'checkbox') valeurs[cle] = n.checked;
      else if (n.getAttribute('data-t120-secret')) { if (n.value.trim()) valeurs[cle] = n.value; }
      else valeurs[cle] = n.value;
    });
    b.disabled = true;
    dire('Enregistrement…');
    poster('enregistrer', { revision: revision(), valeurs: valeurs }).then(nouvelleRevision)
      .then(function (d) {
        (d.secrets || []).forEach(function (cle) {
          var etat = racine.querySelector('[data-t120-etat-secret="' + cle + '"]');
          if (etat) etat.textContent = 'Enregistré (jamais réaffiché).';
        });
        tous('[data-t120-secret]').forEach(function (n) { if (n.value) { n.value = ''; n.placeholder = 'Enregistré ; laisser vide pour le conserver'; } });
        dire(d.message);
      })
      .catch(function (x) { dire(x.message, true); })
      .then(function () { b.disabled = false; });
  }

  /* ------------------------------------------------------------------ 3. jeton de liaison (jamais reçu par le navigateur) */
  function jeton(b) {
    var etat = document.getElementById('t120-jeton-etat');
    var present = etat && etat.getAttribute('data-present') === 'oui';
    if (present && !window.confirm('Remplacer le jeton de liaison ? Le pont devra recevoir le nouveau jeton (l’installation sur le serveur le lui remet).')) return;
    b.disabled = true;
    dire('Génération du jeton…');
    poster('jeton', { revision: revision(), remplacer: present }).then(nouvelleRevision)
      .then(function (d) {
        if (etat) { etat.textContent = 'Jeton enregistré au coffre.'; etat.setAttribute('data-present', 'oui'); }
        var cel = document.querySelector('#t120-etat-jeton td');
        if (cel) cel.textContent = 'enregistré';
        b.textContent = 'Générer un nouveau jeton de liaison';
        dire(d.message);
      })
      .catch(function (x) { dire(x.message, true); })
      .then(function () { b.disabled = false; });
  }

  /* ------------------------------------------------------------------ 5. état de Fonoster et appel d'essai (5.6.119) */
  function avis(texte, erreur) {
    zone.textContent = '';
    zone.appendChild(el('p', erreur ? 'ax-alert f119-erreur' : 'notice f119-avis', texte));
  }
  function etat(d) {
    if (cellule) {
      cellule.textContent = d.joignable ? 'joignable' : 'non joignable';
      cellule.setAttribute('data-etat', d.joignable ? 'joignable' : 'injoignable');
    }
    avis(d.message || '', !d.joignable);
    var ul = el('ul', 'f119-details');
    ul.appendChild(el('li', '', 'Écoute de la parole : ' + (d.reconnaissance === 'locale' ? 'locale (dictée du cabinet)'
      : d.reconnaissance === 'fonoster' ? 'service vocal externe (autorisé)' : 'clavier seulement')));
    if (d.reconnaissance_motif) ul.appendChild(el('li', 'ax-muted', d.reconnaissance_motif));
    ul.appendChild(el('li', '', 'Voix de l’accueil : ' + (d.voix === 'locale' ? 'voix installée sur le serveur'
      : d.voix === 'fonoster' ? 'service vocal externe (autorisé)' : 'aucune voix disponible')));
    ul.appendChild(el('li', '', 'Enregistrement des appels : non proposé.'));
    if (d.annonce_twilio) ul.appendChild(el('li', 'ax-alert', 'L’annonce du cabinet cite encore Twilio : modifiez-la à l’étape « Voix et reconnaissance ».'));
    zone.appendChild(ul);
  }
  function essai(d) {
    avis(d.message || '', !d.ok);
    var ol = el('ol', 'f119-etapes');
    (d.etapes || []).forEach(function (x) {
      var li = el('li', x.ok ? 'f119-ok' : 'f119-ko');
      li.setAttribute('data-ok', x.ok ? '1' : '0');
      var marque = el('span', 'f119-marque', x.ok ? '✓ ' : '✗ ');
      marque.setAttribute('aria-label', x.ok ? 'réussi' : 'échec');
      li.appendChild(marque);
      li.appendChild(el('span', '', x.libelle));
      ol.appendChild(li);
    });
    zone.appendChild(ol);
  }

  /* ------------------------------------------------------------------ 6. pont et Fonoster sur le serveur (si proposé) */
  var recap = null, minuterie = null;
  function octets(n) { return typeof n === 'number' ? (n / 1073741824).toFixed(1).replace('.', ',') + ' Go' : 'inconnu'; }
  function installation(d) {
    var boite = document.getElementById('t120-recapitulatif'), journal = document.getElementById('t120-journal');
    if (!boite) return;
    recap = d.recapitulatif && d.recapitulatif.empreinte ? d.recapitulatif : null;
    boite.textContent = '';
    if (recap) {
      boite.appendChild(el('h4', '', 'Récapitulatif (rien n’est encore installé)'));
      var ul = el('ul', 't120-recap');
      [['Version de Fonoster', recap.version], ['Archive officielle', recap.source], ['Empreinte SHA-256', recap.empreinte],
       ['Images Docker', (recap.images || []).join(', ')], ['Ports à ouvrir aux adresses de l’opérateur', (recap.ports_sip || []).concat(recap.plages_rtp || []).join(', ')],
       ['Interface de Fonoster', '127.0.0.1:' + recap.port_https + ' (jamais publique)'], ['Espace disque libre', octets(recap.disque_libre)],
       ['Mémoire', octets(recap.memoire)], ['Durée estimée', (recap.duree_estimee_min || '?') + ' min']]
        .forEach(function (x) { ul.appendChild(el('li', '', x[0] + ' : ' + (x[1] === undefined || x[1] === null ? '' : x[1]))); });
      if ((recap.sip_pris || []).length || (recap.rtp_pris || []).length) ul.appendChild(el('li', 'ax-alert', 'Ports déjà occupés : ' + (recap.sip_pris || []).concat(recap.rtp_pris || []).join(', ')));
      boite.appendChild(ul);
    }
    var der = d.derniere_action || {};
    if (journal) journal.textContent = (der.etapes || []).join('\n') + (der.message ? '\n' + der.message : '');
    if (d.en_cours && !minuterie) minuterie = window.setTimeout(function () { minuterie = null; rafraichir(); }, 3000);
  }
  function rafraichir() { return poster('installation/etat', {}).then(installation).catch(function (x) { dire(x.message, true); }); }
  function installer(b) {
    var action = b.getAttribute('data-t120-installer');
    if (action === 'annuler') { poster('installation/annuler', {}).then(function (d) { dire(d.message); }).catch(function (x) { dire(x.message, true); }); return; }
    var corps = { action: action };
    if (action === 'installer' || action === 'mettre_a_jour') {
      if (!recap) { dire('Lisez d’abord le récapitulatif (« Préparer l’installation »), puis cliquez sur « Installer ».', true); return; }
      corps.empreinte = recap.empreinte;
    }
    if (action === 'desinstaller') {
      var caseSup = document.getElementById('t120-supprimer');
      if (caseSup && caseSup.hidden) { caseSup.hidden = false; dire('Cochez la case seulement pour supprimer aussi les données, puis cliquez de nouveau sur « Désinstaller ».'); return; }
      corps.supprimer_donnees = !!racine.querySelector('[data-t120-supprimer]:checked');
      if (!window.confirm(corps.supprimer_donnees ? 'Désinstaller Fonoster et supprimer définitivement ses données ?' : 'Désinstaller le pont et arrêter Fonoster (données gardées) ?')) return;
    }
    b.disabled = true;
    poster('installation/demander', corps).then(function (d) { dire(d.message); return rafraichir(); })
      .catch(function (x) { dire(x.message, true); })
      .then(function () { b.disabled = false; });
  }
  if (document.getElementById('t120-recapitulatif')) rafraichir();

  racine.addEventListener('click', function (ev) {
    var b = ev.target.closest('button');
    if (!b || b.disabled || !racine.contains(b)) return;
    if (b.hasAttribute('data-t120-moteur')) return choisir(b);
    if (b.hasAttribute('data-t120-enregistrer')) return enregistrer(b);
    if (b.hasAttribute('data-t120-jeton')) return jeton(b);
    if (b.hasAttribute('data-t120-installer')) return installer(b);
    var action = b.getAttribute('data-f119');
    if (!action) return;
    b.disabled = true;
    avis(action === 'essai' ? 'Appel d’essai simulé en cours…' : 'Vérification en cours…');
    poster(action, {}).then(action === 'essai' ? essai : etat)
      .catch(function (x) { avis(x.message, true); })
      .then(function () { b.disabled = false; });
  });
})();
