/* AxiorHub 5.6.121 (lot UI) — page Aujourd'hui : présentation « Essentiel » ou « Complet », « Tout voir », « Me résumer ma journée »,
   avatar vivant au repos (``aujourdhui56121``, ``v56121-aujourdhui.css``).
   - Bouton de présentation (« Affichage complet » / « Essentiel ») : le choix est enregistré pour la personne (route accueil/presentation),
     puis la page est rechargée ; si l'enregistrement échoue, le lien montre l'autre présentation pour cet affichage seulement.
   - « Tout voir » déplie, dans la même page, le reste d'Aujourd'hui (rendu par le serveur, masqué) ; une ancre vers un bloc masqué le déplie.
   - « Me résumer ma journée » : lecture vocale du texte écrit par le serveur (phrase d'accueil et cartes) par le mécanisme existant
     (window.axiorhubVoix.speak) ; JAMAIS de micro ; un second clic arrête la lecture. L'avatar réfléchit puis parle pendant la lecture.
   - Avatar au repos (carte ``[data-f121-vivant]``, les deux présentations) : regard qui suit discrètement le pointeur (quelques pixels, à chaque
     mouvement seulement, aucune boucle) ; rien avec « moins d'animations », rien pendant une saisie ou quand l'onglet est caché
     (``:root[data-u121-cache]`` suspend aussi la respiration et le geste d'accueil en CSS).
   5.6.121 (lot PB, bureau de l'avocat) :
   - « Confiez un travail » : le bouton « Confier » n'apparaît qu'une fois le travail écrit (Entrée suffit) ; la demande part vers
     accueil/confier (clé d'idempotence par demande) ; la réponse est dite dans la zone d'état (message, précision demandée avec les dossiers
     proposés, lien vers le résultat, marche à suivre sans IA prête) ; « Voir le plan de travail » (sur demande seulement) ouvre le plan
     proposé dans une boîte de dialogue ; rien n'est exécuté par ce plan.
   - Ouverture directe : un clic sur une ligne des listes ouvre le brouillon, le document ou la décision (fenêtre de travail existante,
     v5696-accueil.js) avec un effet de zoom sobre depuis la ligne ; aucun avec « moins d'animations ».
   Aucune requête hors de l'enregistrement du choix et du travail confié ; aucun texte écrit ici : les textes viennent de la page (traduits à la sortie). */
(racine => {
  'use strict';
  const document = racine.document;
  if (!document) return;
  const meta = n => document.querySelector('meta[name="' + n + '"]')?.content || '';
  const texte = k => String(document.querySelector('[data-u121-texte="' + k + '"]')?.textContent || '').trim();
  const reduit = racine.matchMedia ? racine.matchMedia('(prefers-reduced-motion: reduce)') : null;
  const moinsDAnimations = () => Boolean(reduit && reduit.matches);
  const racineDoc = document.documentElement;

  /* ------------------------------------------------------------------ présentation choisie par la personne */
  document.addEventListener('click', ev => {
    const a = ev.target.closest && ev.target.closest('a[data-u121-bascule]');
    if (!a || ev.button !== 0 || ev.ctrlKey || ev.metaKey || ev.shiftKey || ev.altKey) return;
    ev.preventDefault();
    const suite = a.getAttribute('href'), cible = a.getAttribute('data-u121-bascule');
    const enregistrer = () => racine.fetch(a.getAttribute('data-url'), {method: 'POST', credentials: 'same-origin', keepalive: true,
      headers: {'Content-Type': 'application/json', 'X-CSRF-Token': meta('axiorhub-csrf')}, body: JSON.stringify({presentation: cible})});
    // 5.6.124 (lenteur) : page rendue en « Essentiel » : les deux présentations sont déjà dans la page ; la bascule est immédiate et le choix
    // est enregistré en arrière-plan (avant : enregistrement, puis rechargement et nouveau calcul de toute la page, 3 à 4 s chez l'avocat).
    if (basculerSurPlace(a, cible === 'complet')) {
      enregistrer().catch(() => { /* choix non mémorisé : la présentation affichée reste juste pour cette page */ });
      return;
    }
    a.setAttribute('aria-busy', 'true');
    enregistrer()
      .then(r => (r.ok ? r.json() : Promise.reject(new Error('HTTP ' + r.status))))
      .then(() => { racine.location.href = suite.split('?')[0]; })
      .catch(() => { racine.location.href = suite; });
  });
  function basculerSurPlace(a, complet) {
    const sec = document.querySelector('[data-u121]'), autre = document.getElementById('u121-reste');
    if (!sec || !autre || !sec.contains(a)) return false;
    for (const n of sec.children) {
      if (n.matches('.u121-tete, script')) continue;
      if (complet && !n.hidden) { n.hidden = true; n.setAttribute('data-u121-replie', ''); }
      else if (!complet && n.hasAttribute('data-u121-replie')) { n.hidden = false; n.removeAttribute('data-u121-replie'); }
    }
    autre.hidden = !complet;
    const vers = complet ? 'essentiel' : 'complet';
    a.setAttribute('data-u121-bascule', vers);
    a.setAttribute('href', a.getAttribute('href').replace(/affichage=[a-z]+/, 'affichage=' + vers));
    a.textContent = complet ? 'Essentiel' : 'Affichage complet';
    a.title = complet ? 'Revenir à la présentation simple d’Aujourd’hui (choix mémorisé pour vous)'
                      : 'Afficher tous les blocs d’Aujourd’hui (choix mémorisé pour vous)';
    document.getElementById('c530')?.setAttribute('data-u121-presentation', complet ? 'complet' : 'essentiel');
    return true;
  }

  /* ------------------------------------------------------------------ onglet caché, saisie en cours : aucune animation */
  function enSaisie() {
    const n = document.activeElement;
    return Boolean(n && (n.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(n.tagName)));
  }
  function marquer() {
    racineDoc.toggleAttribute('data-u121-cache', Boolean(document.hidden));
    racineDoc.toggleAttribute('data-u121-saisie', enSaisie());
  }
  document.addEventListener('visibilitychange', marquer);
  document.addEventListener('focusin', marquer);
  document.addEventListener('focusout', () => setTimeout(marquer, 0));
  marquer();

  /* ------------------------------------------------------------------ regard qui suit le pointeur (avatar au repos, les deux présentations) */
  const carte = document.querySelector('[data-f120-avatar="carte"][data-f121-vivant]');
  const portrait = carte && carte.querySelector('.f120-av-portrait');
  if (portrait) {
    let x = 0, y = 0, prevu = 0;
    const appliquer = () => {
      prevu = 0;
      if (moinsDAnimations() || document.hidden || enSaisie()) { portrait.style.removeProperty('--u121-rx'); portrait.style.removeProperty('--u121-ry'); return; }
      const b = portrait.getBoundingClientRect();
      if (!b.width) return;
      const dx = x - (b.left + b.width / 2), dy = y - (b.top + b.height / 2), d = Math.hypot(dx, dy) || 1;
      const force = Math.min(1, d / 600);                       // discret : quelques pixels au plus, jamais un suivi brusque
      const max = b.width > 80 ? 4 : 2;
      portrait.style.setProperty('--u121-rx', (dx / d * force * max).toFixed(2) + 'px');
      portrait.style.setProperty('--u121-ry', (dy / d * force * max * 0.7).toFixed(2) + 'px');
    };
    document.addEventListener('pointermove', ev => {
      x = ev.clientX; y = ev.clientY;
      if (!prevu) prevu = racine.requestAnimationFrame(appliquer);
    }, {passive: true});
  }

  /* ------------------------------------------------------------------ présentation « Essentiel » */
  const u = document.querySelector('[data-u121]');
  const barre132 = document.querySelector('[data-jour132]');
  barre132?.addEventListener('click', ev => {
    const lien = ev.target.closest('[data-routines132]');
    const bloc = document.getElementById('c5614-routines');
    if (!bloc || ev.ctrlKey || ev.metaKey || ev.shiftKey || ev.altKey) return;
    if (u && document.getElementById('u121-reste')?.hidden) {
      // Dévoiler le parent avant l’ouverture de la boîte native. Aucun POST.
      const suite = document.getElementById('u121-reste');
      suite.hidden = false;
      const plus = u.querySelector('[data-u121-tout]');
      plus?.setAttribute('aria-expanded', 'true');
      if (plus) plus.textContent = texte('masquer') || plus.textContent;
    }
    for (let p = bloc.parentElement; p; p = p.parentElement) if (p.tagName === 'DETAILS') p.open = true;
    if (lien) {
      ev.preventDefault();
      const detail = bloc.querySelector('details.r99-detail');
      if (detail) detail.open = true;
      bloc.tabIndex = -1;
      bloc.focus({preventScroll:true});
      bloc.scrollIntoView({block:'start'});
    }
  });
  if (!u) return;
  if (racineDoc.hasAttribute('data-u121-entree')) setTimeout(() => racineDoc.removeAttribute('data-u121-entree'), 1600);   // une seule fois
  const reste = document.getElementById('u121-reste'), tout = u.querySelector('[data-u121-tout]');
  function ouvrir(oui, cible) {
    if (!reste || !tout) return;
    reste.hidden = !oui;
    tout.setAttribute('aria-expanded', String(oui));
    tout.textContent = texte(oui ? 'masquer' : 'tout_voir') || tout.textContent;
    if (oui) {
      const vers = cible || reste;
      vers.scrollIntoView({block: 'start', behavior: moinsDAnimations() ? 'auto' : 'smooth'});
    }
  }
  tout?.addEventListener('click', ev => {
    if (ev.button !== 0 || ev.ctrlKey || ev.metaKey || ev.shiftKey || ev.altKey) return;
    ev.preventDefault();
    ouvrir(Boolean(reste && reste.hidden));
  });
  function suivreAncre() {
    let id = '';
    try { id = decodeURIComponent(racine.location.hash.slice(1)); } catch (e) { id = ''; }
    const cible = id && document.getElementById(id);
    if (cible && reste && reste.contains(cible)) ouvrir(true, cible);
  }
  racine.addEventListener('hashchange', suivreAncre);
  suivreAncre();

  /* ------------------------------------------------------------------ « Me résumer ma journée » (lecture seule, jamais de micro) */
  const bouton = u.querySelector('[data-u121-resumer]'), statut = u.querySelector('[data-u121-lecture]');
  const avatar = nom => { try { racine.axiorhubAvatarAccueil120?.lecture?.(nom); } catch (e) { /* carte absente : la lecture continue */ } };
  const propre = t => String(t || '').replace(/\s+/g, ' ').trim();
  /* Texte lu : les éléments marqués par le serveur (phrase d'accueil, titre et lignes « À décider », prochain rendez-vous, nombre de documents
     prêts), environ 20 secondes ; une ligne à deux parties (dossier, raison) est lue « dossier, raison ». */
  function phrasesDe(n) {
    const parties = n.hasAttribute('data-u121-phrase') ? [] : [...n.querySelectorAll(':scope > p, :scope > span')].map(x => propre(x.textContent)).filter(Boolean);
    const t = parties.length > 1 ? parties.join(', ') : propre(n.textContent);
    return t && !/[.!?…:]$/.test(t) ? t + '.' : t;
  }
  function texteResume() {
    const morceaux = [];
    u.querySelectorAll('[data-u121-dire]').forEach(n => { const t = phrasesDe(n); if (t) morceaux.push(t); });
    return morceaux.join(' ').slice(0, 1200);
  }
  let enLecture = false;
  function fin(message) {
    enLecture = false;
    avatar('');
    racine.axiorhubVoix?.monitoriser?.(false);
    bouton.setAttribute('aria-pressed', 'false');
    bouton.textContent = texte('resumer') || bouton.textContent;
    statut.textContent = message || '';
  }
  bouton?.addEventListener('click', async () => {
    const V = racine.axiorhubVoix;
    if (enLecture) { try { V?.stop?.(); } catch (e) { /* déjà arrêtée */ } fin(''); return; }
    if (!V || typeof V.speak !== 'function') { statut.textContent = texte('indisponible'); return; }
    enLecture = true;
    bouton.setAttribute('aria-pressed', 'true');
    bouton.textContent = texte('arreter') || bouton.textContent;
    statut.textContent = texte('lecture');
    avatar('reflexion');
    try { V.monitoriser?.(true); } catch (e) { /* niveau sonore facultatif */ }
    const debut = Date.now();
    const parle = setInterval(() => {
      if (!enLecture) { clearInterval(parle); return; }
      if (V.speaking?.() && (Date.now() - debut > 700 || Number(V.niveau?.()) > 0.01)) { avatar('parole'); clearInterval(parle); }
    }, 120);
    let r = null;
    try { r = await V.speak(texteResume(), {note: m => { statut.textContent = propre(m); }}); } catch (e) { r = {statut: 'erreur', erreur: e && e.message}; }
    clearInterval(parle);
    if (!enLecture) return;                                  // arrêtée par la personne : déjà remise au repos
    fin(r && r.statut === 'termine' ? texte('fin') : (r && r.erreur ? propre(r.erreur) : ''));
  });

  /* ------------------------------------------------------------------ ouverture directe d'une ligne, avec un zoom sobre (lot PB, PB2) */
  let zooms = 0;
  document.addEventListener('click', ev => {
    const a = ev.target.closest && ev.target.closest('a[data-u121-ouvrir]');
    if (!a || ev.button !== 0 || ev.ctrlKey || ev.metaKey || ev.shiftKey || ev.altKey || moinsDAnimations()) return;
    const b = a.getBoundingClientRect();
    a.classList.add('u121-zoom');
    setTimeout(() => a.classList.remove('u121-zoom'), 260);
    if (!a.hasAttribute('data-f96-action')) return;
    racine.requestAnimationFrame(() => racine.requestAnimationFrame(() => {
      const d = document.querySelector('dialog.f96-fenetre[open]');
      if (!d || typeof d.animate !== 'function') return;
      const r = d.getBoundingClientRect();
      const origine = Math.round(b.left + b.width / 2 - r.left) + 'px ' + Math.round(b.top + b.height / 2 - r.top) + 'px';
      d.animate([{transform: 'scale(.92)', opacity: 0.55, transformOrigin: origine}, {transform: 'none', opacity: 1, transformOrigin: origine}],
        {duration: 220, easing: 'cubic-bezier(.2, .7, .2, 1)'});
      zooms += 1;
    }));
  });

  /* ------------------------------------------------------------------ « Confiez un travail » (lot PB, § 10.00) */
  const form = u.querySelector('form[data-u121-confier]');
  const champ = form && form.querySelector('input[name=travail]');
  const ok = form && form.querySelector('.u121-confier-ok');
  const zone = form && form.querySelector('[data-u121-confier-etat]');
  let cle = '', envoye = '', enCours = false;
  const nouvelleCle = () => {
    const brut = racine.crypto && racine.crypto.randomUUID ? racine.crypto.randomUUID() : Date.now().toString(16) + Math.random().toString(16).slice(2);
    return ('b121-' + brut).replace(/[^A-Za-z0-9-]/g, '').slice(0, 64);
  };
  const majBouton = () => { if (!ok) return; const vide = !champ.value.trim(); ok.toggleAttribute('data-u121-vide', vide); ok.tabIndex = vide ? -1 : 0; };
  const poster = (url, corps) => racine.fetch(url, {method: 'POST', credentials: 'same-origin',
    headers: {'Content-Type': 'application/json', 'X-CSRF-Token': meta('axiorhub-csrf')}, body: JSON.stringify(corps)})
    .then(r => r.json().catch(() => ({})).then(d => ({ok: r.ok, d: d || {}})));
  const el = (nom, classe, txt) => { const n = document.createElement(nom); if (classe) n.className = classe; if (txt) n.textContent = txt; return n; };
  function vider() { while (zone.firstChild) zone.removeChild(zone.firstChild); }
  function lien(href, txt) { const a = el('a', 'u121-lien', txt); a.href = href; return a; }
  function montrerPlan(texteTravail, dossier) {
    let boite = document.getElementById('u121-plan');
    if (!boite) {
      boite = el('dialog', 'u121-plan'); boite.id = 'u121-plan'; boite.setAttribute('aria-labelledby', 'u121-plan-titre');
      const h = el('h2', '', texte('plan')); h.id = 'u121-plan-titre';
      const fermer = el('button', 'ax-btn ghost', texte('fermer') || '×'); fermer.type = 'button'; fermer.addEventListener('click', () => boite.close());
      boite.append(h, el('p', 'u121-plan-etat'), el('ol', 'u121-plan-etapes'), fermer);
      document.body.appendChild(boite);
    }
    const etat = boite.querySelector('.u121-plan-etat'), liste = boite.querySelector('.u121-plan-etapes');
    while (liste.firstChild) liste.removeChild(liste.firstChild);
    etat.textContent = texte('plan_attente');
    if (!boite.open) boite.showModal();
    poster(form.getAttribute('data-plan'), {texte: texteTravail, dossier: dossier || ''}).then(({ok: bon, d}) => {
      etat.textContent = d.message || (bon ? '' : texte('erreur'));
      (d.etapes || []).forEach(x => { const li = el('li', '', x.quoi + (x.pourquoi ? ' — ' + x.pourquoi : '')); liste.appendChild(li); });
    }).catch(() => { etat.textContent = texte('erreur'); });
  }
  function afficher(d, bon, texteTravail) {
    vider();
    zone.appendChild(el('span', 'u121-confier-message', d.message || (bon ? '' : texte('erreur'))));
    if (d.suite) zone.appendChild(el((d.premisses || []).length ? 'p' : 'span', 'u121-confier-suite', (d.premisses || []).length ? d.suite : ' ' + d.suite));
    if (d.lien) { zone.appendChild(document.createTextNode(' ')); zone.appendChild(lien(d.lien, texte('configurer') || d.lien)); }
    if (bon && d.etat === 'question' && (d.choix || []).length) {
      const choix = el('span', 'u121-choix'), sel = el('select', 'u121-choix-dossier'), b = el('button', 'ax-btn', texte('choisir'));
      sel.setAttribute('aria-label', texte('dossier'));
      d.choix.forEach(c => { const o = el('option', '', c.label || c.id); o.value = c.id; sel.appendChild(o); });
      b.type = 'button';
      b.addEventListener('click', () => {
        b.disabled = true;
        poster(form.getAttribute('data-preciser'), {mission: d.mission, dossier: sel.value})
          .then(({ok: ok2, d: d2}) => afficher(d2, ok2, texteTravail)).catch(() => afficher({}, false, texteTravail));
      });
      choix.append(' ', sel, ' ', b);
      zone.appendChild(choix);
    }
    if (bon && d.ouvrir) { zone.appendChild(document.createTextNode(' ')); zone.appendChild(lien(d.ouvrir, texte('ouvrir'))); }
    if (bon && d.etat !== 'question' && texteTravail) {
      const p = el('button', 'u121-lien u121-voir-plan', texte('plan')); p.type = 'button';
      p.addEventListener('click', () => montrerPlan(texteTravail, form.getAttribute('data-dossier') || ''));
      zone.append(' ', p);
    }
    if (bon && (d.explication || []).length) {   // 5.6.126 (lot IU) : ce que j'ai fait et pourquoi (replié)
      const det = el('details', 'u126-explication'), sum = el('summary', '', texte('explication') || 'Ce que j’ai fait et pourquoi'), ul = el('ul');
      d.explication.forEach(x => ul.appendChild(el('li', '', x)));
      det.append(sum, ul); zone.appendChild(det);
    }
    zone.toggleAttribute('data-erreur', !bon);
  }
  if (form && champ && zone) {
    champ.addEventListener('input', majBouton);
    majBouton();
    form.addEventListener('submit', ev => {
      ev.preventDefault();
      const t = champ.value.replace(/\s+/g, ' ').trim();
      if (!t || enCours) return;
      if (t !== envoye || !cle) { cle = nouvelleCle(); envoye = t; }      // même texte renvoyé après une coupure : même clé (aucun doublon)
      enCours = true;
      form.setAttribute('aria-busy', 'true');
      vider(); zone.appendChild(el('span', 'u121-confier-message', texte('envoi')));
      poster(form.getAttribute('data-url'), {texte: t, cle: cle, dossier: form.getAttribute('data-dossier') || ''}).then(({ok: bon, d}) => {
        afficher(d, bon, t);
        if (bon) { champ.value = ''; cle = ''; envoye = ''; majBouton(); }
      }).catch(() => afficher({}, false, t)).finally(() => { enCours = false; form.removeAttribute('aria-busy'); });
    });
  }
  // Activité récente, chargée après le rendu. Ne jamais bloquer les autres cartes.
  const suivi = u.querySelector('[data-revue122-accueil]');
  if (suivi && racine.fetch) {
    const route = suivi.dataset.revue122Accueil;
    // 5.6.123 : en cas d'échec, le panneau reste caché (aucun message ni décalage sur l'accueil ; le détail reste dans Tout voir).
    const erreur = () => { suivi.hidden = true; };
    racine.fetch(route + 'alertes', {credentials: 'same-origin', cache: 'no-store'})
      .then(r => r.ok ? r.json() : Promise.reject(new Error()))
      .then(d => {
        if (!d.lignes.length && !d.partiel) return;
        suivi.hidden = false;
        suivi.appendChild(el('h2', '', 'Pièces à rapprocher de vos projets Word'));
        const etat = el('p', 'ax-muted', d.partiel ? 'Liste partielle des travaux récents.' : 'D’après l’index du cabinet. Les documents restent inchangés.');
        etat.setAttribute('role','status');
        suivi.appendChild(etat);
        d.lignes.forEach(item => {
          const ligne = el('div', 'v122-alerte');
          const nom = el('span', '', item.type + ' · ' + item.nom + ' → ' + item.projet);
          const voir = lien(item.ouvrir, item.disponible ? 'Comparer' : 'Vérifier la lecture');
          const vu = el('button', 'ax-btn ghost', 'Marquer comme lu');
          vu.type = 'button';
          vu.title = 'Retirer cette alerte. Aucun document ne sera validé.';
          vu.addEventListener('click', () => {
            vu.disabled = true;
            poster(route + 'vu', {id:item.session, repere:item.repere}).then(({ok,d: reponse}) => {
              if (!ok || !reponse.ok) throw new Error();
              ligne.remove();
              etat.textContent = 'Alerte retirée. Le projet reste à valider.' + (d.partiel ? ' Rechargez la page pour voir la suite.' : '');
            }).catch(() => { vu.disabled = false; (ligne.querySelector('[role=status]') || etat).textContent = 'Alerte non classée. Actualisez la page.'; });
          });
          ligne.append(nom, voir, vu);
          const cartes = item.reprise ? u.querySelectorAll('[data-u121-carte="decider"] a[href]') : [];
          const carte = Array.from(cartes).find(a => a.getAttribute('href') === item.reprise);
          if (carte && carte.closest('li')) {
            nom.textContent = item.projet;
            const retour = el('span', 'ax-muted', '');
            retour.setAttribute('role','status');
            ligne.append(retour);
            carte.closest('li').append(ligne);
          } else suivi.appendChild(ligne);
        });
        if (!d.partiel && !suivi.querySelector('.v122-alerte')) suivi.hidden = true;
      }).catch(erreur);
  }

  racine.axiorhubAujourdhui121 = {texteResume, ouvrir: oui => ouvrir(Boolean(oui)), zooms: () => zooms};   // essais (aucun effet de plus)
})(typeof window !== 'undefined' ? window : globalThis);
