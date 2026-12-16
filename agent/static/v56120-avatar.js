/* AxiorHub 5.6.120 (lot AV) — carte de l'avatar sur Aujourd'hui (``avatar_accueil56120``).
   Le clic sur l'avatar démarre la conversation vocale EXISTANTE (v568.js : window.axiorhubVoice) sans ouvrir la fenêtre flottante ; l'avatar
   dit sa phrase d'accueil (« Bonjour » ou « Bonsoir » selon l'heure du compte, puis la question), puis le micro écoute ; un second clic arrête
   la conversation et coupe le micro. 5.6.122 : le micro du témoin est un bouton : il coupe ou reprend l'écoute SEULEMENT (la demande déjà
   envoyée se poursuit et sa réponse est lue) ; sans conversation en cours, il la démarre comme l'avatar. Témoin en haut à droite (micro barré et diode rouge « Micro coupé » / micro et diode verte « À l'écoute »),
   « + » en bas à droite : fenêtre flottante de la conversation. Aucun démarrage automatique du micro ; aucune requête propre à ce script ;
   rien n'est enregistré. L'état vient des évènements « axiorhub:voix-etat » de la conversation (une seule source de vérité). */
(racine => {
  'use strict';
  /* Heure locale du compte (fuseau du bandeau d'Aujourd'hui), mêmes seuils que la salutation : le soir de 18 h à 5 h. */
  function heure(fuseau, quand) {
    const t = quand || new Date();
    try {
      const parts = new Intl.DateTimeFormat('fr-FR', {hour: 'numeric', hourCycle: 'h23', timeZone: fuseau || undefined}).formatToParts(t);
      const h = Number((parts.find(x => x.type === 'hour') || {}).value);
      if (Number.isFinite(h)) return h % 24;
    } catch (e) { /* fuseau inconnu : heure du navigateur */ }
    return t.getHours();
  }
  const soir = h => h >= 18 || h < 5;
  /* Phrase dite au démarrage : « Bonjour » ou « Bonsoir », le prénom de la personne s'il est réglé, puis la question (textes traduits de la page). */
  function phraseAccueil(mots, prenom, h) {
    const p = String(prenom || '').trim();
    return (soir(h) ? mots.bonsoir : mots.bonjour) + (p ? ' ' + p : '') + ', ' + mots.question;
  }
  if (typeof module === 'object' && module && module.exports) module.exports = {heure, soir, phraseAccueil};   // essais sous Node (tests/avatar56120.cjs)
  const document = racine.document;
  const carte = document && document.querySelector('[data-f120-avatar="carte"]');
  if (!carte) return;
  const window = racine;
  const bouton = carte.querySelector('[data-f120-parler]'), plus = carte.querySelector('[data-f120-ouvrir]'), zone = carte.querySelector('[data-f120-portrait]');
  const temoin = carte.querySelector('[data-f120-temoin]'), temoinTexte = carte.querySelector('[data-f120-temoin-texte]'), etatZone = carte.querySelector('[data-f120-etat]');
  const micro = carte.querySelector('[data-f120-micro]');
  const phrase = cle => String(carte.querySelector('[data-f120-phrase="' + cle + '"]')?.textContent || '').trim();
  const reduit = window.matchMedia ? window.matchMedia('(prefers-reduced-motion: reduce)') : null;
  const repos = etatZone.textContent;
  let portrait = null, demarrage = false, active = false, echec = false, vu = false, bouche = 0, etatVoix = 'repos';
  /* 5.6.121 (lot UI, UI2) : avatar vivant au repos (clignements du visage) quand la carte le demande ; lecture du résumé de la journée
     (« reflexion » puis « parole », v56121-aujourdhui.js) : l'avatar parle sans conversation ni micro. */
  const vivantAuRepos = carte.hasAttribute('data-f121-vivant');
  let lecture = '';

  function salutation(quand) {
    const b = document.querySelector('#f96-bandeau');
    return phraseAccueil({bonjour: phrase('bonjour'), bonsoir: phrase('bonsoir'), question: phrase('question')}, b?.dataset.prenom, heure(b?.dataset.fuseau, quand));
  }

  function dire(texte, erreur) {
    etatZone.textContent = texte;
    etatZone.title = texte;
    if (erreur) etatZone.setAttribute('data-erreur', '1'); else etatZone.removeAttribute('data-erreur');
  }
  /* ``ecoute`` : micro ouvert (par défaut, celui de la conversation) ; 5.6.122 : conversation en cours, micro coupé par la personne */
  function temoinActif(actif, ecoute) {
    active = actif;
    const ouvert = ecoute === undefined ? actif : Boolean(actif && ecoute);
    temoin.dataset.etat = ouvert ? 'ecoute' : 'arrete';
    temoinTexte.textContent = phrase(ouvert ? 'temoin_ecoute' : 'temoin_coupe');
    bouton.setAttribute('aria-pressed', String(actif));
    micro?.setAttribute('aria-pressed', String(ouvert));
  }
  let minuterie = 0;
  function etat(nom) {
    etatVoix = nom;
    carte.dataset.etat = active ? nom : (demarrage ? 'demarrage' : (lecture || 'arrete'));
    const anime = (active || Boolean(lecture) || vivantAuRepos) && !document.hidden && !(reduit && reduit.matches);
    try { portrait?.etat?.(nom); portrait?.vivant?.(anime); } catch (e) { /* portrait indisponible : la carte reste utilisable */ }
    clearInterval(minuterie); minuterie = 0;
    const V = window.axiorhubVoix;
    if ((active || lecture) && nom === 'parole' && portrait && !(reduit && reduit.matches)) {
      minuterie = setInterval(() => { bouche = V?.moteur?.() === 'brindille' ? Number(V.niveau()) || 0 : 0; try { portrait.bouche(bouche); } catch (e) { /* idem */ } }, 80);
    } else { try { portrait?.bouche?.(0); } catch (e) { /* idem */ } }
  }

  /* Disponibilité : dictée locale configurée (même drapeau que le bouton du volet) et conversation vocale chargée sur la page. */
  function indisponible() {
    if (document.querySelector('meta[name="axiorhub-audio"]')?.content === 'disabled')
      return 'Voix indisponible : réglez-la dans Paramètres › Connexions › Voix.';
    const V = window.axiorhubVoice;
    if (!V || typeof V.demarrer !== 'function' || (V.disponible && !V.disponible())) return 'Conversation vocale indisponible sur cette page.';
    return '';
  }
  function signalerIndisponible() {
    const motif = indisponible();
    carte.dataset.disponible = motif ? 'non' : 'oui';
    if (motif) { temoinActif(false); dire(motif, true); }
    return motif;
  }

  function monter() {
    const A = window.axiorhubAvatar;
    if (!A || !zone) return;
    const cle = carte.dataset.cle;
    const opts = {prenom: carte.dataset.prenom || undefined, anime: true};
    if (cle === A.MON_IMAGE) opts.version = carte.dataset.version || String(Date.now());
    try {
      const p = A.creer(cle, opts);
      if (!p) return;
      zone.replaceChildren(p.element);
      portrait = p;
      etat(etatVoix);
    } catch (e) { /* l'image fixe rendue par le serveur reste */ }
  }

  bouton.addEventListener('click', () => {
    const V = window.axiorhubVoice;
    if (V && (V.running() || demarrage)) {          // second clic : conversation arrêtée, micro coupé
      demarrage = false; echec = false;
      V.arreter();
      temoinActif(false); etat('repos');
      dire('Conversation arrêtée, micro coupé.');
      return;
    }
    if (signalerIndisponible()) return;
    demarrage = true; echec = false; vu = true;
    temoinActif(false); etat('repos');
    dire('Démarrage de la conversation…');
    if (!V.demarrer({accueil: salutation(), suivre: true})) { demarrage = false; signalerIndisponible(); }
  });
  micro?.addEventListener('click', ev => {
    ev.stopPropagation();
    const V = window.axiorhubVoice;
    if (!V || !(V.running() || demarrage) || typeof V.couperEcoute !== 'function') { bouton.click(); return; }   // rien en cours : même démarrage que l'avatar
    if (V.ecouteCoupee()) V.reprendreEcoute(); else V.couperEcoute();
  });
  plus?.addEventListener('click', () => {
    const V = window.axiorhubVoice;
    if (!V || typeof V.ouvrir !== 'function') { signalerIndisponible(); return; }
    V.ouvrir();
  });
  document.addEventListener('axiorhub:voix-etat', ev => {
    const d = ev.detail || {};
    if (d.running) {
      demarrage = false; echec = false; vu = true;
      temoinActif(true, d.ecoute !== false); etat(d.etat || 'ecoute');
      dire(d.message || '');
      return;
    }
    if (!vu && !demarrage) return;                     // portrait du volet monté au chargement : rien à dire
    if (demarrage) echec = true;                       // arrêt avant toute écoute : micro refusé, dictée absente…
    demarrage = false;
    temoinActif(false); etat('repos');
    if (d.message) dire(d.message, echec);
  });
  document.addEventListener('visibilitychange', () => etat(etatVoix));
  reduit?.addEventListener?.('change', () => etat(etatVoix));

  function initialiser() {
    monter();
    if (!signalerIndisponible() && !active) dire(repos);
  }
  if (document.readyState === 'complete') initialiser(); else window.addEventListener('load', initialiser, {once: true});
  /* 5.6.121 : état pendant la lecture du résumé (« reflexion », « parole », '' = fin) ; sans effet pendant une conversation */
  function lire(nom) {
    lecture = nom === 'reflexion' || nom === 'parole' ? nom : '';
    if (!active && !demarrage) etat(lecture || 'repos');
  }
  window.axiorhubAvatarAccueil120 = {salutation, heure, soir, lecture: lire};   // salutation, heure, soir : exposés pour les essais (aucun effet)
})(typeof window !== 'undefined' ? window : globalThis);
