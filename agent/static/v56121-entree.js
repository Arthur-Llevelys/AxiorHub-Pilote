/* AxiorHub 5.6.121 (lot UI, UI3) — première ouverture d'Aujourd'hui dans la session : apparition progressive des cartes, phrase qui s'écrit,
   geste d'accueil de l'avatar, une seule fois. Script minuscule, chargé sans « defer » en tête de la présentation « Essentiel » : il pose la
   marque AVANT le premier affichage des cartes (aucun saut). Jamais avec « moins d'animations » ; rien n'est envoyé ni enregistré hors de
   l'onglet (sessionStorage). La marque est retirée par v56121-aujourdhui.js une fois l'apparition terminée. */
(() => {
  'use strict';
  try {
    if (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    if (window.sessionStorage.getItem('axiorhub-u121-vu')) return;
    window.sessionStorage.setItem('axiorhub-u121-vu', '1');
    document.documentElement.setAttribute('data-u121-entree', '');
  } catch (e) { /* stockage refusé : pas d'apparition, la page reste entière */ }
})();
