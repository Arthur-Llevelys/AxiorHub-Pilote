/* AxiorHub 5.6.118 (lot E4) — « Refuser » de 3 secondes AVANT l'envoi d'une demande, quand l'assistant passe par Unsloth.
   Décision 4 de l'avocat : une fois par conversation, le choix vaut pour toute la conversation (le serveur garde le premier choix).
   Le serveur dit s'il faut l'afficher (m56118/moteur/conversation : moteur, mode local strict, dossier confidentiel, réglage
   « Toujours refuser », choix déjà fait). Sans réponse du serveur : rien n'est affiché et le serveur coupe les outils (aucun choix vu).
   Aucun HTML venant du serveur n'est injecté : tout passe par textContent. */
(function () {
  'use strict';
  if (window.AX118) return;   // 5.6.118 (lot L) : chargé aussi avec le volet de l'assistant ; une page qui l'inclut deux fois ne le lance qu'une fois
  var meta = function (n) { return (document.querySelector('meta[name="' + n + '"]') || {}).content || ''; };
  var prefix = meta('axiorhub-prefix');
  var DUREE = 3000;

  function afficher(texte) {
    return new Promise(function (resolve) {
      var boite = document.createElement('div');
      boite.className = 'm118-refuser';
      boite.setAttribute('role', 'status');
      boite.setAttribute('aria-live', 'assertive');
      boite.setAttribute('data-m118-refuser', '');
      var p = document.createElement('p');
      p.className = 'm118-refuser-texte';
      p.textContent = texte;
      var b = document.createElement('button');
      b.type = 'button';
      b.className = 'ax-btn m118-refuser-bouton';
      b.textContent = 'Refuser';
      var barre = document.createElement('span');
      barre.className = 'm118-refuser-barre';
      barre.setAttribute('aria-hidden', 'true');
      boite.appendChild(p);
      boite.appendChild(b);
      boite.appendChild(barre);
      document.body.appendChild(boite);
      var fini = false;
      function finir(choix) {
        if (fini) return;
        fini = true;
        clearTimeout(minuteur);
        boite.setAttribute('data-m118-choix', choix);
        setTimeout(function () { boite.remove(); }, choix === 'refuse' ? 1200 : 0);
        if (choix === 'refuse') p.textContent = 'Outils d’Unsloth refusés pour cette conversation.';
        resolve(choix);
      }
      b.addEventListener('click', function () { finir('refuse'); });
      var minuteur = setTimeout(function () { finir('accepte'); }, DUREE);
      requestAnimationFrame(function () { barre.classList.add('m118-en-cours'); });
      b.focus({ preventScroll: true });
    });
  }

  function avantEnvoi(options) {
    options = options || {};
    var q = '?dossier=' + encodeURIComponent(options.dossier || '') + '&fil=' + encodeURIComponent(options.fil || '') +
      (options.forcage ? '&forcage=' + encodeURIComponent(options.forcage) : '');   // 5.6.119 (lot E3) : modèle forcé (roue crantée)
    return fetch(prefix + '/api440/m56118/moteur/conversation' + q, { credentials: 'same-origin' }).then(function (r) {
      return r.ok ? r.json() : {};
    }).then(function (d) {
      if (!d || !d.notifier) return (d && d.choix) || '';
      return afficher(d.texte || 'Unsloth peut chercher sur le web et exécuter du code pour cette demande.');
    }).catch(function () { return ''; });
  }

  window.AX118 = { avantEnvoi: avantEnvoi };

  /* 5.6.118 (lot E2, volet 2) — Paramètres › IA : progression de l'installation du moteur local (relue toutes les 2 s tant que le
     travail tourne, page rechargée à la fin) et récapitulatif du modèle choisi. Textes venus du serveur : textContent seulement. */
  function suivre() {
    var bloc = document.querySelector('[data-m118-progression]');
    if (!bloc) return;
    var barre = bloc.querySelector('progress'), msg = bloc.querySelector('[data-m118-message]');
    function tour() {
      fetch(prefix + '/api440/m56118/moteur/installation', { credentials: 'same-origin' }).then(function (r) {
        return r.ok ? r.json() : null;
      }).then(function (d) {
        if (!d || !d.travail) { setTimeout(tour, 5000); return; }
        if (barre && typeof d.pourcent === 'number') barre.value = d.pourcent;
        if (msg && typeof d.message === 'string') msg.textContent = d.message;
        var etat = d.travail.etat;
        if (etat === 'en_file' || etat === 'en_cours' || etat === 'annulation') { setTimeout(tour, 2000); return; }
        location.reload();
      }).catch(function () { setTimeout(tour, 5000); });
    }
    setTimeout(tour, 1500);
  }

  function recapitulatif() {
    var form = document.querySelector('form[data-api="m56118/moteur/installer"]');
    if (!form) return;
    function montrer() {
      var choisi = form.querySelector('input[name="modele"]:checked');
      document.querySelectorAll('[data-m118-recap]').forEach(function (r) {
        r.hidden = !!choisi && r.getAttribute('data-m118-recap') !== choisi.value;
      });
    }
    form.addEventListener('change', montrer);
    montrer();
  }

  function demarrer() { suivre(); recapitulatif(); }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', demarrer); else demarrer();
})();
