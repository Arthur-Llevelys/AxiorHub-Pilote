/* AxiorHub 5.6.96 (V06) : avatar 2D facultatif de l'assistant vocal. Deux portraits vectoriels originaux, dessinés ici en SVG : aucun
   média, aucune photographie, aucune personne réelle, aucune requête. window.axiorhubAvatar.creer(cle) rend {element, cle, bouche(niveau)} :
   bouche(0 à 1) ouvre la bouche selon le niveau sonore local que l'appelant lit sur la lecture Brindille (window.axiorhubVoix.niveau()) ;
   bouche(0) remet le portrait au repos. Ce module ne touche ni au micro, ni au réseau, ni à la saisie. Il n'est déclaré dans une page que si
   le compte a choisi un portrait (agent/avatar5696.py), sur la page Paramètres › Voix (aperçu), ou chargé par v568.js au moment du choix.

   5.6.117 (lot E) : galerie de l'avatar et prénom.
   - Catalogue : « Aucun avatar », les deux portraits dessinés d'origine (inchangés : un compte qui les avait choisis les garde), quatorze
     images livrées (static/avatars117/ : neuf portraits, trois « style animation », deux robots ; WebP 512 px, vignettes 160 px) et « Mon
     image ». Chaque avatar a un prénom par défaut (mêmes clés et prénoms que agent/avatars56117.py), que la personne peut changer.
   - Interface conservée : creer(cle) → {element, cle, bouche(niveau)}, plus cligner(), paupieres(fermees), vivant(actif) et pret. Les
     portraits dessinés A et B ouvrent la bouche et clignent des yeux ; une image (livrée ou importée) reçoit un halo dont bouche(niveau)
     règle l'intensité, et une légère respiration (feuille de style), jamais si le système demande moins d'animations.
   - galerie(options) construit la galerie de vignettes (boutons radio natifs : flèches du clavier, lecteur d'écran), avec le prénom sous
     chaque vignette et « Renommer » pour l'avatar choisi ; remplir(racine) pose les vignettes d'une galerie rendue par le serveur
     (Paramètres › Voix) ; validerPrenom(texte) contrôle un prénom ; lireImage(fichier) contrôle et lit un fichier choisi (JPEG ou PNG, 2 Mo
     au plus) sans rien envoyer : l'appelant fait les envois lui-même. */
(() => {
  'use strict';
  if (window.axiorhubAvatar) return;
  const NS = 'http://www.w3.org/2000/svg';
  const SRC = (() => { try { return document.currentScript ? document.currentScript.src : ''; } catch (e) { return ''; } })();
  // Teintes fixes (un visage garde ses couleurs quel que soit le thème) ; le fond du médaillon suit le thème par sa classe (v5694-voix.css).
  const PORTRAITS = {
    portrait_a: {nom: 'Portrait A', peau: '#e2b493', cheveux: '#4b3428', haut: '#2f4d6c', bouche: '#7b3c45', coiffure: 'carre'},
    portrait_b: {nom: 'Portrait B', peau: '#b07658', cheveux: '#211c1a', haut: '#3a5a51', bouche: '#5e2f36', coiffure: 'court'},
  };
  // 5.6.117 (lot E) : catalogue de la galerie (mêmes clés, libellés et prénoms que agent/avatars56117.py) ; image : static/avatars117/
  const FAMILLES = [
    {cle: 'origine', titre: 'Aucun ou portraits d’origine', membres: [['aucun', 'Aucun avatar', ''], ['portrait_a', 'Portrait A', 'Inès'], ['portrait_b', 'Portrait B', 'Malik']]},
    {cle: 'portraits', titre: 'Portraits', membres: [['portrait_01', 'Portrait 1', 'Samir'], ['portrait_02', 'Portrait 2', 'Julien'], ['portrait_03', 'Portrait 3', 'Moussa'],
      ['portrait_04', 'Portrait 4', 'Kenji'], ['portrait_05', 'Portrait 5', 'Claire'], ['portrait_06', 'Portrait 6', 'Leïla'], ['portrait_07', 'Portrait 7', 'Aminata'],
      ['portrait_08', 'Portrait 8', 'Yuna'], ['portrait_09', 'Portrait 9', 'Hélène']]},
    {cle: 'animation', titre: 'Style animation', membres: [['animation_01', 'Style animation 1', 'Hugo'], ['animation_02', 'Style animation 2', 'Théo'],
      ['animation_03', 'Style animation 3', 'Camille']]},
    {cle: 'robots', titre: 'Robots', membres: [['robot_01', 'Robot 1', 'Alix'], ['robot_02', 'Robot 2', 'Sacha']]},
  ];
  const MON_IMAGE = 'mon_image', MAX_IMAGE = 2 * 1024 * 1024;
  const CATALOGUE = {};
  FAMILLES.forEach(f => f.membres.forEach(([cle, libelle, prenom]) => { CATALOGUE[cle] = {libelle, prenom, famille: f.cle, image: /^(portrait|animation|robot)_\d\d$/.test(cle)}; }));
  CATALOGUE[MON_IMAGE] = {libelle: 'Mon image', prenom: 'Assistant', famille: 'image', image: false};
  const DESSINES = Object.keys(CATALOGUE).filter(k => k !== 'aucun' && k !== MON_IMAGE);
  const PRENOM_MAX = 30;
  // adresse des images livrées : dossier avatars117 à côté de ce script (même version de cache)
  const imageLivree = (cle, petite) => {
    const nom = cle.replace('_', '-') + (petite ? '-160' : '') + '.webp';
    try { const u = new URL(SRC || '', location.href); u.pathname = u.pathname.replace(/[^/]*$/, 'avatars117/' + nom); return u.href; }
    catch (e) { return (document.querySelector('meta[name="axiorhub-prefix"]')?.content || '') + '/static/avatars117/' + nom; }
  };
  const reduit = window.matchMedia ? window.matchMedia('(prefers-reduced-motion: reduce)') : null;
  let compteur = 0;

  const svg = (tag, attrs) => {
    const n = document.createElementNS(NS, tag);
    Object.entries(attrs).forEach(([k, v]) => n.setAttribute(k, String(v)));
    return n;
  };
  function cheveuxArriere(c) {
    if (c.coiffure === 'carre') return svg('path', {d: 'M30 52 Q27 20 60 17 Q93 20 90 52 L88 84 L32 84 Z', fill: c.cheveux});   // carré mi-long
    return svg('path', {d: 'M33 50 Q32 24 60 20 Q88 24 87 50 L86 60 L34 60 Z', fill: c.cheveux});                              // coupe courte
  }
  function cheveuxAvant(c) {
    if (c.coiffure === 'carre') return svg('path', {d: 'M34 50 Q36 22 60 21 Q84 22 86 50 Q78 38 66 36 Q56 44 34 50 Z', fill: c.cheveux});   // frange de côté
    const groupe = svg('g', {fill: c.cheveux});
    [[40, 34, 9], [52, 28, 10], [66, 27, 10], [78, 33, 9], [85, 44, 7], [35, 44, 7]].forEach(([cx, cy, r]) => groupe.append(svg('circle', {cx, cy, r})));
    return groupe;
  }
  function dessiner(c) {
    const image = svg('svg', {viewBox: '0 0 120 120', class: 'v96-portrait', role: 'img', 'aria-label': c.nom + ' · avatar illustré', focusable: 'false'});
    const oeil = cx => { const g = svg('g', {}), ouvert = svg('g', {'data-cligne': cx + ' 56'});
      ouvert.append(svg('ellipse', {cx, cy: 56, rx: 3, ry: 2.6, fill: '#2b2a2a'}));
      g.append(ouvert, svg('path', {d: 'M' + (cx - 3.2) + ' 56 Q' + cx + ' 58.2 ' + (cx + 3.2) + ' 56', fill: 'none', stroke: '#2b2a2a', 'stroke-width': 1.3,
        'stroke-linecap': 'round', visibility: 'hidden', 'data-ferme': '1'}));   // œil fermé : une seule ligne
      return g; };
    image.append(
      svg('circle', {cx: 60, cy: 60, r: 60, class: 'v96-fond'}),
      svg('path', {d: 'M14 120 Q18 95 46 92 L74 92 Q102 95 106 120 Z', fill: c.haut}),                                   // épaules
      svg('path', {d: 'M50 78 L70 78 L73 96 Q60 106 47 96 Z', fill: c.peau}),                                            // cou
      cheveuxArriere(c),
      svg('ellipse', {cx: 35, cy: 60, rx: 5.5, ry: 8, fill: c.peau}),                                                     // oreilles
      svg('ellipse', {cx: 85, cy: 60, rx: 5.5, ry: 8, fill: c.peau}),
      svg('path', {d: 'M36 48 Q37 24 60 23 Q83 24 84 48 L83 64 Q79 86 60 90 Q41 86 37 64 Z', fill: c.peau}),               // visage
      cheveuxAvant(c),
      svg('path', {d: 'M44 50 Q49 47 55 49 M65 49 Q71 47 76 50', fill: 'none', stroke: c.cheveux, 'stroke-width': 2, 'stroke-linecap': 'round'}),   // sourcils
      oeil(50), oeil(70),                                                                                                 // yeux (5.6.117 : clignement)
      svg('path', {d: 'M60 57 L57.5 67 Q60 69 63 67', fill: 'none', stroke: c.bouche, 'stroke-width': 1.3, 'stroke-linecap': 'round', opacity: .8})   // nez
    );
    const bouche = svg('ellipse', {cx: 60, cy: 76, rx: 7, ry: 1.4, fill: c.bouche, class: 'v96-bouche', 'data-anim': 'ry 1.4 5,rx 7 -1.5'});
    image.append(bouche);
    return image;
  }

  function icone(genre) {
    const image = svg('svg', {viewBox: '0 0 120 120', class: 'v96-portrait v117-icone', role: 'img', focusable: 'false', 'aria-hidden': 'true'});
    image.append(svg('circle', {cx: 60, cy: 60, r: 58, class: 'v96-fond'}),
      svg('circle', {cx: 60, cy: 47, r: 16, fill: 'none', stroke: 'currentColor', 'stroke-width': 4, opacity: .45}),
      svg('path', {d: 'M28 100 Q32 72 60 72 Q88 72 92 100', fill: 'none', stroke: 'currentColor', 'stroke-width': 4, 'stroke-linecap': 'round', opacity: .45}));
    if (genre === 'aucun') image.append(svg('path', {d: 'M30 92 L90 28', stroke: 'currentColor', 'stroke-width': 5, 'stroke-linecap': 'round', opacity: .6}));
    if (genre === 'ajout') image.append(svg('circle', {cx: 88, cy: 88, r: 15, class: 'v117-ajout'}), svg('path', {d: 'M88 80 L88 96 M80 88 L96 88', stroke: '#ffffff', 'stroke-width': 4, 'stroke-linecap': 'round'}));
    return image;
  }

  // ------------------------------------------------------------------------------------------------ animation commune
  function lierAnimation(image) {
    const pieces = [...image.querySelectorAll('[data-anim]')].map(n => ({n, regles: n.getAttribute('data-anim').split(',').map(r => {
      const [attr, base, ecart] = r.trim().split(/\s+/); return {attr, base: Number(base), ecart: Number(ecart)};
    })}));
    const glisses = [...image.querySelectorAll('[data-glisse]')].map(n => ({n, ecart: Number(n.getAttribute('data-glisse')) || 0}));
    const yeux = [...image.querySelectorAll('[data-cligne]')].map(n => { const [cx, cy] = n.getAttribute('data-cligne').split(' ').map(Number); return {n, cx, cy}; });
    const fermes = [...image.querySelectorAll('[data-ferme]')], ouverts = [...image.querySelectorAll('[data-ouvert]')];
    let minuterie = 0, enCours = 0;
    /* s : ouverture de 0 à 1. Œil fermé (s < 0,2) : blanc, iris, pupille, reflets, paupière inférieure et pli entièrement masqués ; seule la
       ligne de paupière fermée (et les cils des aquarelles) reste. Entre les deux, l'œil s'écrase verticalement. */
    const fermer = s => {
      const clos = s < 0.2;
      yeux.forEach(({n, cy}) => {
        if (clos || s >= 0.999) n.removeAttribute('transform'); else n.setAttribute('transform', 'translate(0 ' + cy + ') scale(1 ' + s + ') translate(0 ' + (-cy) + ')');
        if (clos) n.setAttribute('visibility', 'hidden'); else n.removeAttribute('visibility');
      });
      ouverts.forEach(n => { if (clos) n.setAttribute('visibility', 'hidden'); else n.removeAttribute('visibility'); });
      fermes.forEach(n => n.setAttribute('visibility', clos ? 'visible' : 'hidden'));
    };
    function cligner() {
      if (!yeux.length || enCours) return;
      const pas = [0.45, 0.08, 0.4, 1];
      let i = 0;
      const suivant = () => { fermer(pas[i]); i += 1; enCours = i < pas.length ? setTimeout(suivant, 45) : 0; };
      suivant();
    }
    function vivant(actif) {
      clearTimeout(minuterie); minuterie = 0;
      if (!actif || !yeux.length || (reduit && reduit.matches)) return;
      const prevoir = () => { minuterie = setTimeout(() => { if (image.isConnected && !document.hidden) cligner(); prevoir(); }, 2600 + Math.random() * 3800); };
      prevoir();
    }
    function bouche(niveau) {
      const x = Math.min(1, Math.max(0, Number(niveau) || 0));
      pieces.forEach(({n, regles}) => regles.forEach(({attr, base, ecart}) => n.setAttribute(attr, (base + x * ecart).toFixed(2))));
      glisses.forEach(({n, ecart}) => { if (x > 0.001) n.setAttribute('transform', 'translate(0 ' + (x * ecart).toFixed(2) + ')'); else n.removeAttribute('transform'); });
    }
    return {bouche, cligner, vivant, paupieres: fermees => { if (!enCours) fermer(fermees ? 0 : 1); }, yeux: yeux.length};
  }

  /* Portrait prêt à insérer : <figure> avec l'image et sa légende (libellé et prénom). options : {prenom, src, version} */
  function creer(cle, options) {
    const opts = options || {};
    const info = CATALOGUE[cle];
    if (!info || cle === 'aucun') return null;
    const figure = document.createElement('figure'), legende = document.createElement('figcaption');
    figure.className = 'v96-figure v117-figure';
    figure.dataset.v117Cle = cle;
    const prenom = opts.prenom || info.prenom;
    legende.textContent = PORTRAITS[cle] ? info.libelle + ' · avatar illustré' : (prenom || info.libelle);
    let anim = {bouche() {}, cligner() {}, vivant() {}, paupieres() {}}, vie = false, niveau = 0, etatVoix = 'repos';
    const objet = {element: figure, cle,
      bouche(n) { niveau = n; anim.bouche(n); },
      cligner() { anim.cligner(); },
      paupieres(fermees) { anim.paupieres?.(fermees); },   // yeux fermés (true) ou ouverts (false), sans animation
      vivant(actif) { vie = !!actif; anim.vivant(vie); },
      etat(nom) { etatVoix = String(nom || 'repos'); anim.etat?.(etatVoix); },   // 5.6.117 : repos, ecoute, reflexion, parole (images livrées)
      visage: null,
      pret: Promise.resolve(true)};
    if (PORTRAITS[cle]) {
      const image = dessiner(PORTRAITS[cle]);
      figure.append(image, legende);
      anim = lierAnimation(image);
      return objet;
    }
    // image livrée ou « Mon image » : halo qui suit la voix et légère respiration (aucune bouche, aucun clignement possibles sur une image)
    const cadre = document.createElement('span'), img = document.createElement('img');
    cadre.className = 'v117-photo';
    if (cle === MON_IMAGE) {
      const prefixe = document.querySelector('meta[name="axiorhub-prefix"]')?.content || '';
      img.src = opts.src || (prefixe + '/api440/m5689/voix/avatar/image?v=' + encodeURIComponent(String(opts.version || Date.now())));
    } else img.src = imageLivree(cle, false);
    img.alt = (prenom ? prenom + ' · ' : '') + info.libelle + ' · avatar';
    img.decoding = 'async';
    img.width = 512; img.height = 512;
    img.addEventListener('error', () => { figure.classList.add('v117-photo-absente'); });
    cadre.append(img);
    figure.classList.add('v117-halo', 'v117-respire');
    figure.append(cadre, legende);
    const halo = n => figure.style.setProperty('--v117-niveau', Math.min(1, Math.max(0, Number(n) || 0)).toFixed(2));
    anim = {bouche: halo, cligner() {}, vivant() {}, paupieres() {}};
    anim.bouche(0);
    // 5.6.117 : visage animé (bouche, yeux, sourcils) sur les images livrées, pour le portrait de la conversation et l'aperçu seulement
    if (opts.anime && CATALOGUE[cle].image && !(reduit && reduit.matches)) {
      objet.pret = chargerVisage().then(V => V.animer(cadre, img, cle, {variantes: opts.variantes, rendu: opts.rendu})).then(c => {
        if (!c) return false;
        objet.visage = c;
        anim = {bouche(n) { halo(n); c.niveau(n); }, cligner: () => c.cligner(), vivant: a => c.vivant(a), paupieres() {}, etat: e => c.etat(e)};
        c.etat(etatVoix); c.niveau(niveau); c.vivant(vie);
        return true;
      }).catch(() => false);
    }
    return objet;
  }
  let chargementVisage = null;
  function chargerVisage() {
    if (window.axiorhubVisage117) return Promise.resolve(window.axiorhubVisage117);
    return chargementVisage || (chargementVisage = new Promise((ok, ko) => {
      let src = '';
      try { const u = new URL(SRC || '', location.href); u.pathname = u.pathname.replace(/[^/]*$/, 'v56117-visage.js'); src = u.href; }
      catch (e) { src = (document.querySelector('meta[name="axiorhub-prefix"]')?.content || '') + '/static/v56117-visage.js'; }
      const s = document.createElement('script'); s.defer = true; s.src = src;
      s.onload = () => (window.axiorhubVisage117 ? ok(window.axiorhubVisage117) : ko(new Error('visage')));
      s.onerror = () => { chargementVisage = null; ko(new Error('visage')); };
      document.head.append(s);
    }));
  }

  // ------------------------------------------------------------------------------------------------ prénom
  /* Prénom saisi : espaces réduits, 1 à 30 caractères, lettres (accents compris), espace, trait d'union, apostrophe. Rend le prénom propre
     ou une chaîne vide (refus) ; le serveur refait le même contrôle. */
  function validerPrenom(texte) {
    const propre = String(texte || '').normalize('NFC').split(/\s+/).filter(Boolean).join(' ').replace(/’/g, "'");
    return propre.length >= 1 && propre.length <= PRENOM_MAX && /^[\p{L} '\-]+$/u.test(propre) && /\p{L}/u.test(propre) ? propre : '';
  }

  // ------------------------------------------------------------------------------------------------ vignettes et galerie
  /* Pose les vignettes encore vides d'une racine ([data-v117-portrait]) : images 160 px, portraits A et B dessinés, icônes pour « Aucun »
     et « Mon image » sans image. */
  function remplir(racine, options) {
    const opts = options || {};
    const vides = [...(racine || document).querySelectorAll('[data-v117-portrait]')].filter(n => !n.firstElementChild || n.dataset.v117Refaire === '1');
    vides.forEach(n => {
      const cle = n.getAttribute('data-v117-portrait');
      delete n.dataset.v117Refaire;
      n.replaceChildren();
      if (cle === 'aucun') { n.append(icone('aucun')); return; }
      if (cle === MON_IMAGE && !(opts.image && opts.image.version)) { n.append(icone('ajout')); return; }
      if (PORTRAITS[cle]) { n.append(dessiner(PORTRAITS[cle])); return; }
      if (!CATALOGUE[cle]) return;
      const cadre = document.createElement('span'), img = document.createElement('img');
      cadre.className = 'v117-photo';
      img.src = cle === MON_IMAGE ? (opts.src || ((document.querySelector('meta[name="axiorhub-prefix"]')?.content || '') + '/api440/m5689/voix/avatar/image?v=' +
        encodeURIComponent(String(opts.image.version)))) : imageLivree(cle, true);
      img.alt = ''; img.decoding = 'async'; img.width = 160; img.height = 160;
      cadre.append(img);
      n.append(cadre);
    });
    return Promise.resolve();
  }

  /* Galerie construite dans la page (options de la conversation vocale). options : {valeur, image: {version}|null, prenoms: {cle: prénom},
     nom, surChoix(cle), surImport(fichier), surRetrait(), surRenommer(cle, prenom|null)} ; rend {element, choisir(cle), image(meta),
     prenoms(table), statut(texte)}. */
  function galerie(options) {
    const opts = options || {};
    const nom = opts.nom || ('v117-avatar-' + (++compteur));
    let prenoms = Object.assign({}, opts.prenoms || {});
    const prenomDe = cle => prenoms[cle] || (CATALOGUE[cle] ? CATALOGUE[cle].prenom : '');
    const racine = document.createElement('div');
    racine.className = 'v117-galerie';
    racine.setAttribute('role', 'group');
    racine.setAttribute('aria-label', 'Avatar de la conversation vocale');
    const radios = {}, noms = {};
    const vignette = (cle) => {
      const l = document.createElement('label'), r = document.createElement('input'), im = document.createElement('span'), t = document.createElement('span');
      l.className = 'v117-vignette'; l.dataset.v117Cle = cle;
      r.type = 'radio'; r.name = nom; r.value = cle; r.className = 'v117-radio';
      im.className = 'v117-image'; im.setAttribute('data-v117-portrait', cle); im.setAttribute('aria-hidden', 'true');
      t.className = 'v117-nom';
      l.append(r, im, t);
      radios[cle] = r; noms[cle] = t;
      r.addEventListener('change', () => { if (r.checked) { majRenommer(); if (typeof opts.surChoix === 'function') opts.surChoix(cle); } });
      return l;
    };
    const famille = (titre, enfants, classe) => {
      const fs = document.createElement('fieldset'), lg = document.createElement('legend'), grille = document.createElement('div');
      fs.className = 'v117-famille' + (classe ? ' ' + classe : ''); lg.textContent = titre; grille.className = 'v117-grille';
      enfants.forEach(x => grille.append(x));
      fs.append(lg, grille);
      return fs;
    };
    FAMILLES.forEach(f => racine.append(famille(f.titre, f.membres.map(([cle]) => vignette(cle)))));
    const fsImage = famille('Mon image', [vignette(MON_IMAGE)], 'v117-famille-image');
    const aide = document.createElement('p'), actions = document.createElement('p'), statut = document.createElement('p');
    aide.className = 'ui89-aide v117-aide'; aide.id = nom + '-aide';
    aide.textContent = 'Photo ou image JPEG ou PNG, 2 Mo au plus. Elle reste sur votre compte, n’est montrée qu’à vous et n’est envoyée nulle part. Un halo lumineux suit la voix.';
    radios[MON_IMAGE].setAttribute('aria-describedby', aide.id);
    actions.className = 'v117-actions';
    const etiquette = document.createElement('label'), champ = document.createElement('input'), texteBouton = document.createElement('span');
    etiquette.className = 'ax-btn ghost v117-fichier';
    champ.type = 'file'; champ.accept = 'image/jpeg,image/png'; champ.className = 'v117-champ-fichier';
    etiquette.append(texteBouton, champ);
    const retirer = document.createElement('button');
    retirer.type = 'button'; retirer.className = 'ax-btn ghost'; retirer.textContent = 'Retirer mon image';
    actions.append(etiquette, document.createTextNode(' '), retirer);
    fsImage.append(aide, actions);
    racine.append(fsImage);
    // « Renommer » : prénom de l'avatar choisi (1 à 30 caractères), rétablissable
    const bloc = document.createElement('div'), lib = document.createElement('label'), libTexte = document.createElement('span'), saisie = document.createElement('input');
    const renommer = document.createElement('button'), retablir = document.createElement('button'), aidePrenom = document.createElement('p');
    bloc.className = 'v117-renommer';
    lib.className = 'v117-prenom-champ';
    saisie.type = 'text'; saisie.maxLength = PRENOM_MAX; saisie.autocomplete = 'off'; saisie.spellcheck = false; saisie.className = 'v117-prenom'; saisie.id = nom + '-prenom';
    aidePrenom.className = 'ui89-aide v117-aide'; aidePrenom.id = nom + '-prenom-aide';
    aidePrenom.textContent = '1 à 30 caractères : lettres, espace, trait d’union, apostrophe. Pendant la conversation vocale, appelez l’assistant par ce prénom.';
    saisie.setAttribute('aria-describedby', aidePrenom.id);
    lib.append(libTexte, saisie);
    renommer.type = 'button'; renommer.className = 'ax-btn ghost'; renommer.textContent = 'Renommer';
    retablir.type = 'button'; retablir.className = 'ax-btn ghost'; retablir.textContent = 'Rétablir le prénom d’origine';
    const boutons = document.createElement('p'); boutons.className = 'v117-actions'; boutons.append(renommer, document.createTextNode(' '), retablir);
    bloc.append(lib, boutons, aidePrenom);
    statut.className = 'm5-status'; statut.setAttribute('role', 'status'); statut.setAttribute('aria-live', 'polite');
    racine.append(bloc, statut);
    const choisie = () => (Object.entries(radios).find(([, r]) => r.checked) || ['aucun'])[0];
    function majNoms() {
      Object.entries(noms).forEach(([cle, t]) => {
        const info = CATALOGUE[cle];
        t.textContent = cle === 'aucun' ? info.libelle : prenomDe(cle);
        radios[cle].setAttribute('aria-label', cle === 'aucun' ? info.libelle : prenomDe(cle) + ' (' + info.libelle + ')');
      });
    }
    function majRenommer() {
      const cle = choisie();
      bloc.hidden = cle === 'aucun';
      libTexte.textContent = 'Prénom de l’avatar choisi (' + (CATALOGUE[cle] ? CATALOGUE[cle].libelle : '') + ') ';
      saisie.value = prenomDe(cle);
      retablir.disabled = !prenoms[cle] || prenoms[cle] === (CATALOGUE[cle] || {}).prenom;
    }
    champ.addEventListener('change', () => { const f = champ.files && champ.files[0]; champ.value = ''; if (f && typeof opts.surImport === 'function') opts.surImport(f); });
    retirer.addEventListener('click', () => { if (typeof opts.surRetrait === 'function') opts.surRetrait(); });
    const envoyerPrenom = valeur => { if (typeof opts.surRenommer === 'function') opts.surRenommer(choisie(), valeur); };
    renommer.addEventListener('click', () => {
      const propre = validerPrenom(saisie.value);
      if (!propre) { statut.textContent = 'Prénom refusé : 1 à 30 caractères, lettres, espace, trait d’union ou apostrophe.'; saisie.focus(); return; }
      envoyerPrenom(propre);
    });
    saisie.addEventListener('keydown', ev => { if (ev.key === 'Enter') { ev.preventDefault(); renommer.click(); } });
    retablir.addEventListener('click', () => envoyerPrenom(null));
    let imageActuelle = null;
    const objet = {
      element: racine,
      choisir(cle) { Object.entries(radios).forEach(([k, r]) => { r.checked = k === cle; }); majRenommer(); },
      prenoms(table) { prenoms = Object.assign({}, table || {}); majNoms(); majRenommer(); },
      image(meta) {
        imageActuelle = meta && meta.version ? meta : null;
        radios[MON_IMAGE].disabled = !imageActuelle;
        texteBouton.textContent = imageActuelle ? 'Remplacer mon image…' : 'Importer une image…';
        retirer.hidden = !imageActuelle;
        const place = racine.querySelector('[data-v117-portrait="' + MON_IMAGE + '"]');
        if (place) place.dataset.v117Refaire = '1';
        return remplir(racine, {image: imageActuelle});
      },
      statut(texte) { statut.textContent = texte || ''; }
    };
    majNoms();
    objet.image(opts.image || null);
    objet.choisir(opts.valeur || 'aucun');
    return objet;
  }

  /* Contrôle et lecture locale d'un fichier choisi (aucun envoi) : rend le contenu codé en base64 (ou une erreur au message français). Le serveur
     refait tous les contrôles (signature des octets, dimensions) : ceux-ci évitent seulement un envoi inutile. */
  function lireImage(fichier) {
    return new Promise((ok, ko) => {
      if (!fichier) { ko(new Error('Aucun fichier choisi.')); return; }
      if (!/^image\/(jpeg|png)$/.test(fichier.type || '')) { ko(Object.assign(new Error('Choisissez une image JPEG ou PNG (les images SVG sont refusées).'), {code: 'type'})); return; }
      if (fichier.size > MAX_IMAGE) { ko(Object.assign(new Error('L’image dépasse 2 Mo : réduisez-la, puis recommencez.'), {code: 'taille'})); return; }
      const lecteur = new FileReader();
      lecteur.onload = () => { const texte = String(lecteur.result || ''); ok(texte.slice(texte.indexOf(',') + 1)); };
      lecteur.onerror = () => ko(new Error('Lecture du fichier impossible.'));
      lecteur.readAsDataURL(fichier);
    });
  }

  window.axiorhubAvatar = {creer, portraits: DESSINES, libelle: cle => (CATALOGUE[cle] ? CATALOGUE[cle].libelle : ''), connu: cle => Boolean(CATALOGUE[cle]) && cle !== 'aucun',
    prenom: cle => (CATALOGUE[cle] ? CATALOGUE[cle].prenom : ''), familles: FAMILLES, galerie, remplir, lireImage, validerPrenom, chargerVisage, MON_IMAGE};
})();
