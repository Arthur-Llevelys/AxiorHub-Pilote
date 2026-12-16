/* AxiorHub 5.6.116 (E4, lot L2) — « Répondre avec l'IA » guidé : petite fenêtre avec quatre choix d'un clic et une zone libre.
   « Proposer des rendez-vous » fait toujours lire l'agenda par le serveur (C2) : créneaux libres vérifiés, jamais inventés.
   Branché par une ligne dans v5625.js (bouton « ✨ Répondre avec l'IA » du courriel ouvert). Rien n'est envoyé : la réponse arrive dans
   À relire. Aucun HTML venant du serveur n'est injecté : tout passe par textContent. Logique sans page exportée pour les essais. */
(function (root) {
  'use strict';
  var CHOIX = [
    { id: 'rendez_vous', libelle: 'Proposer des rendez-vous', aide: 'Créneaux libres lus dans votre agenda',
      consigne: 'Proposer des rendez-vous au destinataire, avec les créneaux libres de mon agenda.' },
    { id: 'accuse_reception', libelle: 'Accuser réception', aide: 'Sans prendre position sur le fond',
      consigne: 'Accuser réception du courriel, sans prendre position sur le fond.' },
    { id: 'pieces', libelle: 'Demander des pièces', aide: 'Les pièces utiles au traitement du dossier',
      consigne: 'Demander les pièces nécessaires au traitement du dossier.' },
    { id: 'question', libelle: 'Répondre à la question', aide: 'Réponse à partir des pièces du dossier',
      consigne: 'Répondre à la question posée, à partir des sources du dossier.' }
  ];

  /* Instruction transmise à l'agent : consigne du choix, puis les précisions de l'avocat. */
  function instruction(choix, libre) {
    var c = null, i;
    for (i = 0; i < CHOIX.length; i++) { if (CHOIX[i].id === choix) { c = CHOIX[i]; } }
    var texte = String(libre || '').trim();
    if (!c) { return texte; }
    return texte ? c.consigne + ' ' + texte : c.consigne;
  }
  var logique = { CHOIX: CHOIX, instruction: instruction };
  if (typeof module !== 'undefined' && module.exports) { module.exports = logique; return; }

  var document = root.document;
  function el(tag, attrs, enfants) {
    var n = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      if (k === 'text') { n.textContent = attrs[k]; } else { n.setAttribute(k, attrs[k]); }
    });
    (enfants || []).forEach(function (x) { if (x) { n.appendChild(x); } });
    return n;
  }

  var ouverte = null;
  function fermer() {
    if (!ouverte) { return; }
    var o = ouverte;
    ouverte = null;
    document.removeEventListener('keydown', o.clavier, true);
    o.fond.remove();
    if (o.retour && o.retour.focus) { o.retour.focus(); }
  }

  /* options : { bouton, libre (texte déjà saisi), envoyer(function ({intention, instruction, libre})) } */
  function ouvrir(options) {
    options = options || {};
    fermer();
    var libre = el('textarea', { id: 'r116-libre', rows: '3', maxlength: '3000',
      placeholder: 'Facultatif. Exemple : ton cordial ; rappeler que la pièce 4 manque.' });
    libre.value = String(options.libre || '');
    var statut = el('p', { 'class': 'r116-statut', role: 'status' });
    var boutons = [];
    function partir(choix) {
      boutons.forEach(function (b) { b.disabled = true; });
      statut.textContent = 'Préparation demandée…';
      var texte = libre.value;
      fermer();
      if (typeof options.envoyer === 'function') {
        options.envoyer({ intention: choix || '', instruction: instruction(choix, texte), libre: texte });
      }
    }
    var grille = el('div', { 'class': 'r116-choix', role: 'group', 'aria-label': 'Que doit faire la réponse ?' });
    CHOIX.forEach(function (c) {
      var b = el('button', { type: 'button', 'data-r116-choix': c.id }, [el('strong', { text: c.libelle }), el('span', { text: c.aide })]);
      b.addEventListener('click', function () { partir(c.id); });
      boutons.push(b);
      grille.appendChild(b);
    });
    var libreSeul = el('button', { type: 'button', 'class': 'ax-btn', 'data-r116-libre': '1', text: 'Préparer avec mes précisions' });
    libreSeul.addEventListener('click', function () {
      if (!libre.value.trim()) { statut.textContent = 'Choisissez une action ci-dessus, ou écrivez vos précisions.'; libre.focus(); return; }
      partir('');
    });
    var annuler = el('button', { type: 'button', 'class': 'ax-btn ghost', 'data-r116-annuler': '1', text: 'Annuler' });
    annuler.addEventListener('click', fermer);
    boutons.push(libreSeul);
    var fenetre = el('div', { 'class': 'r116-fenetre', role: 'dialog', 'aria-modal': 'true', 'aria-labelledby': 'r116-titre', 'data-r116': '1' }, [
      el('h2', { id: 'r116-titre', text: 'Générer une réponse avec l’IA dans les projets à relire' }),
      el('p', { text: 'Choisissez ce que doit faire la réponse. Rien n’est envoyé : le brouillon arrive dans À relire.' }),
      grille,
      el('label', { 'for': 'r116-libre' }, [el('span', { text: 'Vos précisions (facultatif)' }), libre]),
      statut,
      el('div', { 'class': 'r116-actions' }, [annuler, libreSeul])]);
    var fond = el('div', { 'class': 'r116-fond' }, [fenetre]);
    fond.addEventListener('mousedown', function (ev) { if (ev.target === fond) { fermer(); } });
    function clavier(ev) {
      if (ev.key === 'Escape') { ev.preventDefault(); fermer(); return; }
      if (ev.key !== 'Tab') { return; }
      var f = Array.prototype.filter.call(fenetre.querySelectorAll('button,textarea'), function (x) { return !x.disabled; });
      if (!f.length) { return; }
      if (ev.shiftKey && document.activeElement === f[0]) { ev.preventDefault(); f[f.length - 1].focus(); }
      else if (!ev.shiftKey && document.activeElement === f[f.length - 1]) { ev.preventDefault(); f[0].focus(); }
    }
    ouverte = { fond: fond, clavier: clavier, retour: options.bouton || document.activeElement };
    document.addEventListener('keydown', clavier, true);
    document.body.appendChild(fond);
    boutons[0].focus();
  }

  /* Pour une autre barre d'actions (menu « Répondre ▾ ») : ouvre la fenêtre du courriel affiché, par son bouton « Répondre avec l'IA ». */
  function depuisCourriel() {
    var b = document.querySelector('#bx5625-ask [data-r116-ouvrir]');
    if (b) { b.scrollIntoView({ block: 'nearest' }); b.click(); return true; }
    return false;
  }
  root.axh56116Repondre = { ouvrir: ouvrir, fermer: fermer, depuisCourriel: depuisCourriel, CHOIX: CHOIX, instruction: instruction };
}(typeof window !== 'undefined' ? window : this));
