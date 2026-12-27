/* AxiorHub 5.6.134 — volet de l'assistant : loupes (−10 %, +10 %), document affiché à côté de la discussion (repliable, à droite ou à gauche),
   et, à côté de la roue crantée, l'IA retenue puis les compétences et connecteurs réellement employés.
   Le HTML d'un document vient de /dossier/apercu, où il est produit et échappé par le serveur ; tout le reste passe par textContent. */
(function (root) {
  'use strict';
  var document = root.document, dock = document.querySelector('#ws-ai-dock');
  if (!dock) { return; }
  var cfg = {};
  try { cfg = JSON.parse((document.querySelector('#ws-ai-config') || {}).textContent || '{}'); } catch (e) { /* réglages absents : aucune fonction du volet */ }
  var prefix = cfg.prefix || '';
  var SVG = 'http://www.w3.org/2000/svg';

  function el(tag, attrs, enfants) {
    var x = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) { if (k === 'text') { x.textContent = attrs[k]; } else if (attrs[k] !== null && attrs[k] !== undefined) { x.setAttribute(k, attrs[k]); } });
    (enfants || []).forEach(function (c) { if (c) { x.appendChild(c); } });
    return x;
  }
  function icone(traits) {
    var s = document.createElementNS(SVG, 'svg');
    [['viewBox', '0 0 24 24'], ['width', '20'], ['height', '20'], ['fill', 'none'], ['stroke', 'currentColor'], ['stroke-width', '1.75'], ['stroke-linecap', 'round'],
      ['stroke-linejoin', 'round'], ['aria-hidden', 'true'], ['focusable', 'false']].forEach(function (a) { s.setAttribute(a[0], a[1]); });
    traits.forEach(function (d) { var t = document.createElementNS(SVG, 'path'); t.setAttribute('d', d); s.appendChild(t); });
    return s;
  }
  function boutonIcone(nom, traits, action) {
    var b = el('button', { type: 'button', 'class': 'v134-icone', 'aria-label': nom, title: nom }, [icone(traits)]);
    b.addEventListener('click', action);
    return b;
  }
  function renommer(b, nom) { b.setAttribute('aria-label', nom); b.title = nom; }
  function lire(cle) { try { return root.localStorage.getItem(cle) || ''; } catch (e) { return ''; } }
  function garder(cle, valeur) { try { root.localStorage.setItem(cle, valeur); } catch (e) { /* stockage indisponible : le réglage tient le temps de la page */ } }

  /* ------------------------------------------------------------------ loupes : de 70 % à 200 %, par pas de 10, gardées sur cet appareil */
  var CLE_TAILLE = 'ax134-taille:' + prefix, taille = parseInt(lire(CLE_TAILLE), 10);
  if (!(taille >= 70 && taille <= 200)) { taille = 100; }
  var LOUPE = ['M10.5 4a6.5 6.5 0 1 1 0 13a6.5 6.5 0 0 1 0-13z', 'M15.5 15.5L20.5 20.5', 'M7.75 10.5h5.5'];
  var moins = boutonIcone('Réduire le texte de 10 %', LOUPE, function () { regler(taille - 10); });
  var plus = boutonIcone('Agrandir le texte de 10 %', LOUPE.concat(['M10.5 7.75v5.5']), function () { regler(taille + 10); });
  var valeur = el('button', { type: 'button', 'class': 'v134-taille', title: 'Revenir à 100 %' });
  valeur.addEventListener('click', function () { regler(100); });
  var annonce = el('span', { 'class': 'v134-annonce', role: 'status' });
  function regler(n, silencieux) {
    taille = Math.max(70, Math.min(200, Math.round(n / 10) * 10));
    dock.style.setProperty('--v134-taille', String(taille / 100));
    valeur.textContent = taille + ' %';
    valeur.setAttribute('aria-label', 'Taille du texte : ' + taille + ' %. Revenir à 100 %');
    moins.disabled = taille <= 70; plus.disabled = taille >= 200;
    if (!silencieux) { garder(CLE_TAILLE, String(taille)); annonce.textContent = 'Taille du texte : ' + taille + ' %'; }
  }
  var tete = dock.querySelector('header'), fermer = dock.querySelector('#ws-ai-wide') || dock.querySelector('#ws-ai-close');
  if (tete && fermer) { tete.insertBefore(el('div', { 'class': 'v134-loupes', role: 'group', 'aria-label': 'Taille du texte' }, [moins, valeur, plus, annonce]), fermer); }
  regler(taille, true);

  /* ------------------------------------------------------------------ document à côté de la discussion */
  var CLE_COTE = 'ax134-cote:' + prefix, etroit = root.matchMedia ? root.matchMedia('(max-width: 63.99rem)') : { matches: false };
  var volet = null, titre, corps, note, modifier, telecharger, bPlier, bCote, ouvert = null, demande = 0, plies = {};
  var PLIER = ['M4 5h16v14H4z', 'M14 5v14', 'M7 9.5l3 2.5l-3 2.5'], DEPLIER = ['M4 5h16v14H4z', 'M14 5v14', 'M10 9.5l-3 2.5l3 2.5'];
  function construire() {
    titre = el('strong', { 'class': 'v134-doc-titre' });
    modifier = el('a', { 'class': 'v134-doc-lien', text: 'Modifier', hidden: '' });
    telecharger = el('a', { 'class': 'v134-doc-lien', text: 'Télécharger', hidden: '' });
    bCote = boutonIcone('Afficher à gauche', ['M7 8h13', 'M16.5 4.5L20 8l-3.5 3.5', 'M17 16H4', 'M7.5 12.5L4 16l3.5 3.5'], function () { cote(dock.dataset.v134Cote === 'gauche' ? 'droite' : 'gauche'); });
    bPlier = boutonIcone('Replier le document', PLIER, function () { plier(!dock.classList.contains('v134-doc-plie')); });
    bPlier.setAttribute('aria-controls', 'v134-doc-corps');
    note = el('p', { 'class': 'v134-doc-note', role: 'status', hidden: '' });
    corps = el('div', { id: 'v134-doc-corps', 'class': 'v134-doc-corps', tabindex: '0', role: 'document' });
    volet = el('section', { id: 'v134-doc', 'class': 'v134-doc', 'aria-label': 'Document', hidden: '' },
      [el('div', { 'class': 'v134-doc-tete' }, [bPlier, titre, modifier, telecharger, bCote]), note, corps]);
    dock.insertBefore(volet, dock.querySelector('.ws-ai-composeur'));
    cote(lire(CLE_COTE) === 'gauche' ? 'gauche' : 'droite', true);
  }
  function cote(c, silencieux) {
    dock.dataset.v134Cote = c;
    renommer(bCote, c === 'gauche' ? 'Afficher à droite' : 'Afficher à gauche');
    if (!silencieux) { garder(CLE_COTE, c); }
  }
  function plier(oui) {
    dock.classList.toggle('v134-doc-plie', oui);
    corps.hidden = oui; note.hidden = oui || !note.textContent;
    bPlier.setAttribute('aria-expanded', String(!oui));
    bPlier.replaceChildren(icone(oui ? DEPLIER : PLIER));
    renommer(bPlier, oui ? 'Déplier le document' : 'Replier le document');
    if (ouvert) { plies[ouvert.path] = oui; }
    root.dispatchEvent(new root.Event('resize'));   // l'historique, posé contre le volet, reprend sa place
  }
  function retirer() {
    ++demande; ouvert = null;
    if (!volet || volet.hidden) { return; }
    volet.hidden = true; corps.replaceChildren(); dock.classList.remove('v134-doc-ouvert', 'v134-doc-plie');
    root.dispatchEvent(new root.Event('resize'));
  }
  function lienSur(u) { return typeof u === 'string' && u.charAt(0) === '/' && u.charAt(1) !== '/' && u.indexOf(prefix + '/') === 0; }
  function dire(texte) { note.textContent = texte || ''; note.hidden = !texte || dock.classList.contains('v134-doc-plie'); }
  function afficher(d, geste) {
    if (!d || !d.matter || !d.path) { return; }
    if (!volet) { construire(); }
    var meme = ouvert && ouvert.path === d.path && ouvert.matter === d.matter;
    if (meme && ouvert.cle === (d.cle || '')) { if (geste) { plier(false); bPlier.focus({ preventScroll: true }); } return; }
    if (!geste && ouvert && ouvert.geste && ouvert.mission === mission) { return; }   // le document choisi par la personne reste affiché
    var mien = ++demande, haut = meme ? corps.scrollTop : 0;
    ouvert = { matter: d.matter, path: d.path, cle: d.cle || '', geste: !!geste, mission: mission };
    titre.textContent = d.path.split('/').pop(); titre.title = titre.textContent;
    if (!meme) { modifier.hidden = true; telecharger.hidden = true; corps.replaceChildren(); dire('Chargement du document…'); }
    volet.hidden = false; dock.classList.add('v134-doc-ouvert');
    plier(geste ? false : (d.path in plies ? plies[d.path] : etroit.matches));   // écran étroit : une ligne à déplier, la réponse reste visible
    fetch(prefix + '/dossier/apercu?matter=' + encodeURIComponent(d.matter) + '&path=' + encodeURIComponent(d.path), { credentials: 'same-origin' }).then(function (r) {
      return r.json().then(function (v) { if (!r.ok) { throw new Error(v.message || v.error || 'Aperçu indisponible.'); } return v; });
    }).then(function (v) {
      if (mien !== demande) { return; }
      corps.replaceChildren();
      titre.textContent = v.title || titre.textContent; titre.title = titre.textContent;
      if (lienSur(v.open_url)) { modifier.href = v.open_url; modifier.hidden = false; }
      if (lienSur(v.download_url)) { telecharger.href = v.download_url; telecharger.hidden = false; }
      dire(v.note);
      if (v.kind === 'html') {
        var a = el('article', { 'class': 'd79-docview v134-doc-page' }); a.innerHTML = v.html; corps.appendChild(a);   // HTML échappé par le serveur (apercu5679)
      } else if (v.kind === 'pdf' && lienSur(v.url)) {
        corps.appendChild(el('iframe', { src: v.url, title: 'Document : ' + (v.title || ''), 'class': 'v134-doc-cadre' }));
      } else if (!v.note) { dire('Aperçu indisponible. Téléchargez le fichier pour l’ouvrir.'); }
      corps.scrollTop = haut;
    }).catch(function (e) { if (mien === demande) { corps.replaceChildren(); dire(e instanceof TypeError ? 'Le serveur n’a pas répondu : le document n’a pas pu être affiché.' : e.message); ouvert.cle = null; } });
  }
  root.axh134Document = afficher;

  /* ------------------------------------------------------------------ IA retenue ; compétences et connecteurs employés */
  var ligne = dock.querySelector('#ws-ai-employe'), prevu = null, mission = '', derniere = null, demandee = false;
  // chaque morceau est un texte à part : les libellés se traduisent, les noms (IA, compétences, connecteurs) restent tels quels
  function ecrire(zone, morceaux) {
    var x = ligne.querySelector(zone), texte = morceaux.join('');
    if (x.textContent !== texte) { x.replaceChildren.apply(x, morceaux.map(function (t) { return el('span', { text: t }); })); }
    x.title = texte; x.hidden = !texte;
  }
  function dit(liste, un, plusieurs) { return liste && liste.length ? [liste.length > 1 ? plusieurs : un, ' : ', liste.join(', ')] : []; }
  function redire() {
    if (!ligne) { return; }
    var choix = root.AX119F && root.AX119F.resume ? root.AX119F.resume() : { ia: '', competences: [], connecteurs: [] };
    var e = derniere || {}, employee = (e.ia || []).join(', '), ia = [];
    if (choix.ia) { ia = ['IA', ' : ', choix.ia, ' (', 'votre choix', ')']; }
    else if (prevu && prevu.ia) { ia = ['IA', ' : ', prevu.ia, ' (', prevu.acces, ')']; }
    else if (prevu && prevu.message) { ia = ['Aucune IA disponible']; }
    if (employee && ia.join('') !== 'IA : ' + employee) { ia = ia.concat(ia.length ? [' · '] : [], ['Réponse affichée', ' : ', employee]); }
    ecrire('[data-v134-ia]', ia);
    if (prevu && prevu.message && !choix.ia && !employee) { ligne.querySelector('[data-v134-ia]').title = prevu.message; }
    var outils = choix.competences.length || choix.connecteurs.length ? choix : e;
    var c = dit(outils.competences, 'Compétence', 'Compétences'), k = dit(outils.connecteurs, 'Connecteur', 'Connecteurs');
    ecrire('[data-v134-outils]', c.concat(c.length && k.length ? [' · '] : [], k));
  }
  function demander() {
    if (demandee || dock.hidden || !ligne) { return; }
    demandee = true;
    fetch(prefix + '/api440/m567/ia134', { credentials: 'same-origin' }).then(function (r) { return r.ok ? r.json() : null; })
      .then(function (d) { prevu = d; redire(); }, function () { demandee = false; });
  }

  document.addEventListener('axiorhub:mission-affichee', function (ev) {
    var m = ev.detail && ev.detail.mission; if (!m) { return; }
    if (m.id !== mission) { mission = m.id; retirer(); }
    derniere = m.employes134 || null; redire();
    var r = m.result || {};
    if (m.matter && typeof r.path === 'string' && /\.(docx|odt|pdf)$/i.test(r.path)) { afficher({ matter: m.matter, path: r.path, cle: r.proof || '' }); }
  });
  document.addEventListener('ax119f:change', redire);
  // nouvelle discussion, envoi d'une autre demande : la carte affichée n'est plus celle du document
  var zone = dock.querySelector('#ws-ai-current');
  if (zone && root.MutationObserver) {
    new root.MutationObserver(function () {
      var c = zone.firstElementChild;
      if (mission && (!c || (c.dataset.missionId || '') !== mission)) { mission = ''; derniere = null; retirer(); redire(); }
    }).observe(zone, { childList: true });
    new root.MutationObserver(demander).observe(dock, { attributes: true, attributeFilter: ['hidden'] });
  }
  redire(); demander();
}(window));
