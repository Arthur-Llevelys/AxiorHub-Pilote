/* AxiorHub 5.6.94 (V08) : Paramètres › Voix : essai d'écoute avec la vitesse choisie, arrêt immédiat. Le reste de la page est rendu par
   le serveur et enregistré par le traitement commun des formulaires (v500.js). Aucun texte n'est lu avant un clic.
   5.6.96 : V02, l'état affiché suit le résultat typé de la lecture (aucun « terminé » après une erreur, « Reprendre au segment n ») ;
   V05, « Écouter ce profil » essaie le profil Brindille choisi sans l'enregistrer, « Définir par défaut » l'enregistre pour le compte ;
   V06, aperçu du portrait choisi (module v5696-avatar.js, déclaré sur cette page).
   5.6.117 (lot E) : galerie de l'avatar (vignettes, choix enregistré aussitôt), « Mon image » (importer, remplacer, retirer). */
(() => {
  'use strict';
  const page = document.querySelector('[data-v94-page]');
  if (!page) return;
  const etat = page.querySelector('[data-v94-etat]'), texte = page.querySelector('#v94-essai-texte');
  const vitesse = page.querySelector('#v94-vitesse'), valeur = page.querySelector('#v94-vitesse-valeur');
  const lang = document.documentElement.lang || 'fr';
  const affiche = () => { if (vitesse && valeur) valeur.textContent = Number(vitesse.value).toLocaleString(lang, {minimumFractionDigits: 1, maximumFractionDigits: 1}); };
  vitesse?.addEventListener('input', affiche);
  affiche();
  let messages = {};
  try { messages = JSON.parse(document.querySelector('#l5631-msg')?.textContent || '{}'); } catch (e) { messages = {}; }
  const msg = (key, fallback, values) => {
    let t = messages['js.5694.' + key] || fallback;
    Object.entries(values || {}).forEach(([k, v]) => { t = t.split('{' + k + '}').join(String(v)); });
    return t;
  };
  const meta = name => document.querySelector('meta[name="' + name + '"]')?.content || '';
  const reprise = document.createElement('button');
  reprise.type = 'button'; reprise.className = 'ax-btn ghost v96-reprise'; reprise.hidden = true;
  etat?.after(reprise);

  /* Lecture d'essai : la zone d'état reçoit la voix utilisée (data-v94-voix) ou l'erreur (data-v94-erreur), lues par le banc navigateur. */
  async function essayer(bouton, zone, opts) {
    const note = t => { if (zone) zone.textContent = t; };
    if (!window.axiorhubVoix) { note(msg('reload', 'Lecture indisponible : rechargez la page.')); return; }
    bouton.disabled = true; bouton.setAttribute('aria-busy', 'true'); reprise.hidden = true;
    if (zone) { delete zone.dataset.v94Voix; delete zone.dataset.v94Erreur; }
    try {
      const r = await window.axiorhubVoix.speak(texte?.value || '', Object.assign({rate: vitesse ? Number(vitesse.value) : undefined, note}, opts));
      const s = window.axiorhubVoixStats || {};
      if (zone && r && r.statut === 'termine') { zone.dataset.v94Voix = r.provider || ''; zone.dataset.v94Echantillons = String(s.samples || 0); zone.dataset.v94Crete = String(s.peak || 0); }
      else if (zone && r && r.statut !== 'vide') note(msg('stopped', 'Lecture arrêtée.'));
    } catch (e) {
      if (zone) zone.dataset.v94Erreur = e.message;
      const n = e.resultat?.segment || 0;
      if (n) {
        reprise.textContent = msg('reprendre', 'Reprendre au segment {n}', {n});
        reprise.hidden = false;
        reprise.onclick = () => essayer(bouton, zone, Object.assign({}, opts, {depuis: n}));
      }
    } finally {
      bouton.disabled = false; bouton.setAttribute('aria-busy', 'false');
    }
  }
  page.querySelector('[data-v94-ecouter]')?.addEventListener('click', event => essayer(event.currentTarget, etat, {}));
  page.querySelector('[data-v94-arreter]')?.addEventListener('click', () => { window.axiorhubVoix?.stop(); if (etat) etat.textContent = msg('stopped', 'Lecture arrêtée.'); });

  // V05 : profil Brindille (liste fermée côté serveur) ; l'essai n'enregistre rien
  const choixProfil = page.querySelector('select[name="voix_brindille"]'), etatProfil = page.querySelector('[data-v94-profil-etat]');
  page.querySelector('[data-v94-ecouter-profil]')?.addEventListener('click', event => essayer(event.currentTarget, etatProfil, {profil: choixProfil?.value || ''}));
  page.querySelector('[data-v94-defaut]')?.addEventListener('click', async event => {
    const bouton = event.currentTarget;
    bouton.disabled = true;
    try {
      const r = await fetch(meta('axiorhub-prefix') + '/api440/m567/profile', {method: 'POST', credentials: 'same-origin',
        headers: {'Content-Type': 'application/json', 'X-CSRF-Token': meta('axiorhub-csrf')}, body: JSON.stringify({voix_brindille: choixProfil?.value || ''})});
      const v = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(v.message || v.error || 'HTTP ' + r.status);
      if (etatProfil) etatProfil.textContent = msg('profil_enregistre', 'Profil de voix enregistré pour votre compte : discussion, lecture et briefing.');
    } catch (e) {
      if (etatProfil) etatProfil.textContent = msg('profil_refuse', 'Profil non enregistré : {raison}', {raison: e.message});
    } finally {
      bouton.disabled = false;
    }
  });

  // V06 : aperçu du portrait choisi, fixe (aucun son sur cette page). 5.6.117 (lot E) : galerie de vignettes rendue par le serveur
  // (boutons radio du formulaire des préférences) ; un choix s'enregistre aussitôt pour le compte ; « Mon image » s'importe, se remplace
  // ou se retire ici, après confirmation pour remplacer ou retirer. L'aperçu cligne des yeux (sauf « moins d'animations »).
  const galerie = page.querySelector('[data-v117-galerie]'), apercu = page.querySelector('[data-v94-apercu-avatar]');
  const statut = galerie?.querySelector('[data-v117-statut]');
  const choix = () => galerie?.querySelector('input[name="avatar"]:checked')?.value || 'aucun';
  const version = () => Number(galerie?.dataset.v117Version || 0);
  let apercuPortrait = null;
  const montrer = () => {
    if (!apercu) return;
    apercuPortrait?.vivant?.(false); apercuPortrait?.visage?.detruire?.();
    apercu.replaceChildren();
    const A = window.axiorhubAvatar;
    const vignette = galerie?.querySelector('.v117-vignette[data-v117-cle="' + choix() + '"]');
    apercuPortrait = A ? A.creer(choix(), Object.assign({prenom: vignette?.dataset.v117Prenom || '', anime: true}, choix() === 'mon_image' ? {version: version() + '-' + Date.now()} : {})) : null;
    if (apercuPortrait) { apercu.append(apercuPortrait.element); apercuPortrait.vivant?.(true); }
  };
  const remplir = () => {
    const A = window.axiorhubAvatar;
    if (A && galerie) A.remplir(galerie, {image: version() ? {version: version()} : null});
  };
  const poster = async (route, donnees) => {
    const r = await fetch(meta('axiorhub-prefix') + '/api440/' + route, {method: 'POST', credentials: 'same-origin',
      headers: {'Content-Type': 'application/json', 'X-CSRF-Token': meta('axiorhub-csrf')}, body: JSON.stringify(donnees)});
    const v = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(v.message || v.error || 'HTTP ' + r.status);
    return v;
  };
  const cle = () => (window.crypto?.randomUUID ? crypto.randomUUID() : String(Date.now()) + Math.random().toString(16).slice(2));
  const note = t => { if (statut) statut.textContent = t; };
  const enregistrerChoix = async valeur => {
    try {
      await poster('m567/profile', {avatar: valeur});
      const v = galerie?.querySelector('.v117-vignette[data-v117-cle="' + valeur + '"]');
      note(msg('avatar_enregistre', 'Avatar enregistré pour votre compte : {nom}.', {nom: valeur === 'aucun' ? 'aucun' : ((v?.dataset.v117Prenom ? v.dataset.v117Prenom + ' — ' : '') + (v?.dataset.v117Libelle || valeur))}));
    } catch (e) { note(msg('avatar_echec', 'Non enregistré : {raison}', {raison: e.message})); }
  };
  const etatImage = (meta117) => {
    if (!galerie) return;
    galerie.dataset.v117Version = String(meta117 ? meta117.version : 0);
    const radio = galerie.querySelector('input[name="avatar"][value="mon_image"]');
    if (radio) radio.disabled = !meta117;
    const retirer = galerie.querySelector('[data-v117-retirer]'), libelle = galerie.querySelector('.v117-fichier');
    if (retirer) retirer.hidden = !meta117;
    if (libelle && libelle.firstChild && libelle.firstChild.nodeType === 3) libelle.firstChild.textContent = meta117 ? (libelle.dataset.v117RemplacerTexte || libelle.firstChild.textContent) : (libelle.dataset.v117ImporterTexte || libelle.firstChild.textContent);
    const place = galerie.querySelector('[data-v117-portrait="mon_image"]');
    if (place) place.dataset.v117Refaire = '1';
    remplir();
  };
  // 5.6.117 (lot E) : prénom de l'avatar choisi (« Renommer », « Rétablir le prénom d'origine »), enregistré pour le compte
  const bloc = galerie?.querySelector('[data-v117-renommer]'), saisie = galerie?.querySelector('[data-v117-saisie-prenom]');
  const libellePrenom = galerie?.querySelector('[data-v117-prenom-libelle]'), retablir = galerie?.querySelector('[data-v117-retablir]');
  const majRenommer = () => {
    if (!bloc) return;
    const v = galerie.querySelector('.v117-vignette[data-v117-cle="' + choix() + '"]');
    bloc.hidden = choix() === 'aucun' || !v;
    if (!v) return;
    if (libellePrenom) libellePrenom.textContent = (libellePrenom.dataset.v117Modele || '{avatar}').split('{avatar}').join(v.dataset.v117Libelle || '');
    if (saisie) saisie.value = v.dataset.v117Prenom || '';
    if (retablir) retablir.disabled = (v.dataset.v117Prenom || '') === (v.dataset.v117PrenomOrigine || '');
  };
  const appliquerPrenoms = table => {
    galerie?.querySelectorAll('.v117-vignette').forEach(v => {
      const cle = v.dataset.v117Cle;
      if (cle === 'aucun' || !table || !table[cle]) return;
      v.dataset.v117Prenom = table[cle];
      const nom = v.querySelector('.v117-nom'), r = v.querySelector('input[name="avatar"]');
      if (nom) nom.textContent = table[cle];
      if (r) r.setAttribute('aria-label', table[cle] + ' (' + (v.dataset.v117Libelle || '') + ')');
    });
    majRenommer();
  };
  const envoyerPrenom = async valeur => {
    const cleAvatar = choix();
    if (cleAvatar === 'aucun') return;
    try {
      const v = await poster('m567/profile', {avatar_prenom: {cle: cleAvatar, prenom: valeur}});
      appliquerPrenoms(v.prenoms_avatar || {});
      montrer();
      note(valeur ? msg('avatar_prenom_enregistre', 'Prénom enregistré : {nom}.', {nom: (v.prenoms_avatar || {})[cleAvatar] || valeur})
        : msg('avatar_prenom_retabli', 'Prénom d’origine rétabli : {nom}.', {nom: (v.prenoms_avatar || {})[cleAvatar] || ''}));
    } catch (e) { note(msg('avatar_echec', 'Non enregistré : {raison}', {raison: e.message})); }
  };
  galerie?.querySelector('[data-v117-renommer-ok]')?.addEventListener('click', () => {
    const propre = window.axiorhubAvatar ? window.axiorhubAvatar.validerPrenom(saisie?.value || '') : String(saisie?.value || '').trim();
    if (!propre) { note(msg('avatar_prenom_invalide', 'Prénom refusé : 1 à 30 caractères, lettres, espace, trait d’union ou apostrophe.')); saisie?.focus(); return; }
    envoyerPrenom(propre);
  });
  saisie?.addEventListener('keydown', event => { if (event.key === 'Enter') { event.preventDefault(); galerie.querySelector('[data-v117-renommer-ok]')?.click(); } });
  retablir?.addEventListener('click', () => envoyerPrenom(null));
  galerie?.addEventListener('change', event => {
    const r = event.target;
    if (r && r.name === 'avatar' && r.checked) { majRenommer(); montrer(); enregistrerChoix(r.value); }
  });
  galerie?.querySelector('[data-v117-importer]')?.addEventListener('change', async event => {
    const champ = event.currentTarget, fichier = champ.files && champ.files[0];
    champ.value = '';
    if (!fichier || !window.axiorhubAvatar) return;
    if (version() && !window.confirm(msg('avatar_confirmer_remplacer', 'Remplacer votre image actuelle ? L’ancienne image ne sera pas conservée.'))) return;
    note(msg('avatar_envoi', 'Envoi de l’image…'));
    try {
      const donnees = await window.axiorhubAvatar.lireImage(fichier);
      const v = await poster('m5689/voix/avatar/image', {cle: cle(), version: version(), donnees});
      etatImage(v.image);
      const radio = galerie.querySelector('input[name="avatar"][value="mon_image"]');
      if (radio) radio.checked = true;
      majRenommer();
      await poster('m567/profile', {avatar: 'mon_image'});
      montrer();
      note(msg('avatar_importee', 'Image enregistrée et choisie comme avatar. Elle n’est montrée qu’à vous.'));
    } catch (e) {
      note(msg('avatar_echec', 'Non enregistré : {raison}', {raison: e.code === 'type' ? msg('avatar_type', e.message) : e.code === 'taille' ? msg('avatar_trop_lourde', e.message) : e.message}));
    }
  });
  galerie?.querySelector('[data-v117-retirer]')?.addEventListener('click', async () => {
    if (!version() || !window.confirm(msg('avatar_confirmer_retirer', 'Retirer votre image ? Elle sera effacée de votre compte ; cette action ne peut pas être annulée.'))) return;
    try {
      await poster('m5689/voix/avatar/image/retirer', {cle: cle(), version: version()});
      etatImage(null);
      const defaut = galerie.querySelector('input[name="avatar"][value="robot_01"]');   // retour au défaut : le robot
      if (choix() === 'mon_image' && defaut) { defaut.checked = true; majRenommer(); }
      montrer();
      note(msg('avatar_retiree', 'Image retirée. L’avatar est revenu au robot par défaut.'));
    } catch (e) { note(msg('avatar_echec', 'Non enregistré : {raison}', {raison: e.message})); }
  });
  // 5.6.117 (lot E) : variantes des portraits (administrateur) — recalage dans la page (v56117-visage.js), contrôle par le serveur
  const sectionVariantes = page.querySelector('[data-v117-variantes]');
  const noteVariantes = t => { const z = sectionVariantes?.querySelector('[data-v117-variantes-statut]'); if (z) z.textContent = t; };
  const majVariante = (li, version, residu) => {
    li.dataset.v117Version = String(version || 0);
    const etatV = li.querySelector('[data-v117-variante-etat]'), retirerV = li.querySelector('[data-v117-variante-retirer]'), libelle = li.querySelector('.v117-fichier');
    if (etatV) etatV.textContent = version ? 'Présente (écart ' + Number(residu || 0).toFixed(1) + ')' : 'Absente';
    if (retirerV) retirerV.hidden = !version;
    if (libelle && libelle.firstChild && libelle.firstChild.nodeType === 3) libelle.firstChild.textContent = version ? 'Remplacer…' : 'Ajouter…';
    const bloc = li.closest('details'), n = bloc?.querySelectorAll('.v117-variante[data-v117-version]:not([data-v117-version="0"])').length;
    const compte = bloc?.querySelector('[data-v117-variantes-nombre]'); if (compte) compte.textContent = String(n || 0);
  };
  sectionVariantes?.addEventListener('change', async event => {
    const champ = event.target;
    if (!champ.matches || !champ.matches('[data-v117-variante-fichier]')) return;
    const li = champ.closest('.v117-variante'), fichier = champ.files && champ.files[0];
    champ.value = '';
    if (!li || !fichier || !window.axiorhubAvatar) return;
    if (Number(li.dataset.v117Version || 0) && !window.confirm('Remplacer cette variante ? L’ancienne image ne sera pas conservée.')) return;
    noteVariantes('Recalage de l’image sur le portrait…');
    try {
      const V = await window.axiorhubAvatar.chargerVisage();
      const r = await V.recaler(fichier, li.dataset.v117Avatar);
      noteVariantes('Vérification par le serveur…');
      const v = await poster('m5689/voix/avatar/variante', {cle: cle(), avatar: li.dataset.v117Avatar, nom: li.dataset.v117Variante,
        version: Number(li.dataset.v117Version || 0), donnees: r.donnees, recalage: r.recalage});
      majVariante(li, v.version, v.residu);
      noteVariantes(v.message || 'Variante enregistrée.');
    } catch (e) { noteVariantes('Variante non enregistrée : ' + e.message); }
  });
  sectionVariantes?.addEventListener('click', async event => {
    const bouton = event.target.closest && event.target.closest('[data-v117-variante-retirer]');
    if (!bouton) return;
    const li = bouton.closest('.v117-variante');
    if (!li || !window.confirm('Retirer cette variante ? Le portrait reviendra à la déformation pour cette zone.')) return;
    try {
      const v = await poster('m5689/voix/avatar/variante/retirer', {cle: cle(), avatar: li.dataset.v117Avatar, nom: li.dataset.v117Variante, version: Number(li.dataset.v117Version || 0)});
      majVariante(li, 0, 0);
      noteVariantes(v.message || 'Variante retirée.');
    } catch (e) { noteVariantes('Variante non retirée : ' + e.message); }
  });
  // 5.6.118 (lot N5) : « Écouter » une voix naturelle installée (phrase d'exemple fixe du serveur, rien d'autre n'est envoyé)
  const etatVoix = page.querySelector('[data-v118-etat]');
  page.querySelectorAll('[data-v118-ecouter]').forEach(b => b.addEventListener('click', async () => {
    // 5.6.124 : le message s'affiche aussi à côté du bouton (la zone d'état commune est sous le tableau, hors de vue)
    const ligne = b.parentElement && b.parentElement.querySelector('[data-v118-etat-ligne]');
    const dire = t => { if (etatVoix) etatVoix.textContent = t; if (ligne) ligne.textContent = t; };
    b.disabled = true; dire(msg('v118_preparation', 'Préparation de l’essai…'));
    try {
      const r = await fetch(meta('axiorhub-prefix') + '/api440/m5689/voix/piper/essai', {method: 'POST', credentials: 'same-origin',
        headers: {'Content-Type': 'application/json', 'X-CSRF-Token': meta('axiorhub-csrf')}, body: JSON.stringify({cle: b.dataset.v118Ecouter})});
      if (!r.ok) { let m = ''; try { m = (await r.json()).message || ''; } catch (e) { m = ''; } throw new Error(m || String(r.status)); }
      const url = URL.createObjectURL(await r.blob()), son = new Audio(url);
      son.onended = () => URL.revokeObjectURL(url);
      await son.play();
      dire(msg('v118_lecture', 'Lecture de l’essai.'));
    } catch (e) { dire(msg('v118_echec', 'Essai impossible : {raison}', {raison: e.message})); }
    finally { b.disabled = false; }
  }));
  const demarrer = () => { remplir(); if (sectionVariantes && window.axiorhubAvatar) window.axiorhubAvatar.remplir(sectionVariantes); montrer(); };
  demarrer();
  document.addEventListener('DOMContentLoaded', demarrer, {once: true});   // le module d'avatar, différé lui aussi, peut s'exécuter après ce script
})();
