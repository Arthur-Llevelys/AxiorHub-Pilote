(() => {
  'use strict';
  const cfg = JSON.parse(document.querySelector('#ws-ai-config')?.textContent || '{}');
  if (!cfg.mission_api) return;
  const prefix = cfg.prefix || '', csrf = cfg.csrf || '';
  const dock = document.querySelector('#ws-ai-dock'), launcher = document.querySelector('#ws-ai-launcher');
  const question = dock.querySelector('#ws-ai-question'), matter = dock.querySelector('#ws-ai-matter');
  const send = dock.querySelector('#ws-ai-send'), status = dock.querySelector('#ws-ai-status');
  const result = dock.querySelector('#ws-ai-result'), file = dock.querySelector('#ws-ai-file');
  const current = dock.querySelector('#ws-ai-current') || result, history = dock.querySelector('#ws-ai-history');
  const intentSelect = dock.querySelector('#ws-ai-intent'), plan = dock.querySelector('#ws-ai-plan'), filesList = dock.querySelector('#ws-ai-files');
  const search = dock.querySelector('#ws-ai-matter-search'), wide = dock.querySelector('#ws-ai-wide');
  const pageStatus = document.querySelector('#mission567-page-status');
  const q = new URLSearchParams(location.search);
  let selected = cfg.selected_matter || q.get('matter') || '';
  if (!selected && ['/matter', '/fiche', '/chronologie', '/dossier'].includes(cfg.path)) selected = q.get('id') || '';   // 5.6.113 : page du dossier comprise
  if ([...matter.options].some(o => o.value === selected)) matter.value = selected;
  let inputChannel = 'text';
  let currentMission = null, attachments = [], uploadBusy = false, sending = false, recorder = null, liveAudio = null;
  let audioURL = '', hiddenExit = false, profile = {}, refreshTimer = null, refreshBusy = false, planTimer = null, shownStates = {};
  // 5.6.97 (B08) : une tentative au reçu incertain est gardée telle quelle (instantané immuable, même clé) ; « revision » écarte toute réponse
  // arrivée après une action plus récente ; « provisoire » : une carte d'envoi, de refus ou de reçu incertain que le suivi ne remplace pas.
  let tentativeIncertaine = null, revision = 0, provisoire = false, nCarte = 0;
  let PM = null;   // 5.6.115 (E3, C3) : page Missions (liste + détail), posée plus bas
  const extrait = (t, n = 80) => { t = String(t || ''); return t.length > n ? t.slice(0, n - 1) + '…' : t; };
  const cleIncertaine = 'axiorhub5697-incertaine:' + prefix;   // la tentative au reçu incertain survit au rechargement de l'onglet
  const memoIncertaine = {get: () => {try {return JSON.parse(sessionStorage.getItem(cleIncertaine) || 'null');} catch {return null;}},
                          set: v => {try {v ? sessionStorage.setItem(cleIncertaine, JSON.stringify(v)) : sessionStorage.removeItem(cleIncertaine);} catch {}}};
  // 5.6.122 (lot assistant) : l'état du volet est lu par le lecteur d'écran ; il ne s'affiche que s'il dit quelque chose à voir (erreur,
  // refus, consigne). Une écriture « courante » (état de la mission déjà montré par la carte, progression « … ») le laisse masqué ; le
  // compteur data-v122-ecrit distingue cette écriture d'une autre (autre script) et d'une traduction (v5696-affichage.js).
  let ecrits122 = 0;
  const note = (text, courant) => { status.textContent = text; status.dataset.v122Courant = courant ? '1' : ''; status.dataset.v122Ecrit = String(++ecrits122);
                                    if (pageStatus) pageStatus.textContent = text; };
  const storageKey = 'axiorhub567-last-mission:' + prefix;
  const storage = {get: () => {try {return sessionStorage.getItem(storageKey);} catch {return null;}},
                   set: value => {try {sessionStorage.setItem(storageKey, value);} catch {}}};
  const token = () => crypto.randomUUID ? crypto.randomUUID() : [...crypto.getRandomValues(new Uint8Array(20))].map(x => x.toString(16).padStart(2, '0')).join('');
  async function api(name, data) {
    // 5.6.97 (B08) : un refus confirmé (4xx) se distingue d'un reçu incertain (réseau coupé, 5xx, réponse illisible)
    const incertain = (message, status) => Object.assign(new Error(message), {incertain: true, status: status || 0});
    let response, value;
    try {
      response = await fetch(prefix + '/api440/m567/' + name, {method: data === undefined ? 'GET' : 'POST', credentials: 'same-origin',
        headers: data === undefined ? {} : {'Content-Type': 'application/json', 'X-CSRF-Token': csrf}, body: data === undefined ? undefined : JSON.stringify(data)});
    } catch { throw incertain('Connexion au serveur interrompue.'); }
    try { value = await response.json(); } catch { value = null; }
    if (!response.ok) {
      if (response.status >= 500 || !value) throw incertain((value && (value.message || value.error)) || 'Le serveur n’a pas confirmé (erreur ' + response.status + ').', response.status);
      throw Object.assign(new Error(value.message || value.error || 'Demande refusée.'), {status: response.status});
    }
    if (!value) throw incertain('Réponse du serveur illisible.', response.status);
    return value;
  }
  // 5.6.13 : un seul composant Pilote. Sur « Aujourd'hui », le panneau est monté dans la page (même état, même fil, mêmes limites) ;
  // ailleurs il reste repliable. Replier arrête toujours le micro et la lecture.
  const slot = document.querySelector('#c530-pilot-slot');
  const embedded = !!slot;
  if (embedded) {
    slot.querySelector('[data-pilot-fallback]')?.remove(); slot.append(dock); dock.hidden = false; dock.classList.add('ws-ai-dock--embedded');
    document.querySelector('[data-legacy-composer]')?.setAttribute('hidden', '');
    // 5.6.17 : le bouton robot reste visible et mène au Pilote monté dans la page (la règle globale button{display} rendait « hidden » inopérant).
    launcher.title = 'Aller au Pilote'; launcher.setAttribute('aria-expanded', 'true');
  }
  function stopVoice() { try { window.axiorhubVoice?.stop(); } catch {} stopAudio(); if (recorder?.state !== 'inactive') recorder?.stop(); }
  function open() {dock.hidden = false; launcher.setAttribute('aria-expanded', 'true'); question.focus({preventScroll: true}); refreshCurrent(); loadMatters();}   // 5.6.96 (U01) : sans saut de page
  function close() {stopVoice(); if (embedded) return; dock.hidden = true; launcher.setAttribute('aria-expanded', 'false'); launcher.focus({preventScroll: true});}
  launcher.addEventListener('click', () => {
    if (embedded) { dock.scrollIntoView({behavior: 'smooth', block: 'start'}); question.focus({preventScroll: true}); refreshCurrent(); return; }
    dock.hidden ? open() : close();
  });
  dock.querySelector('#ws-ai-close').addEventListener('click', close);
  // 5.6.19 : fenêtre flottante large par défaut (mémorisée par navigateur) ; le bouton ⤢ la réduit.
  const wideKey = 'axiorhub567-wide:' + prefix; let wideOn = true;
  try { wideOn = localStorage.getItem(wideKey) !== '0'; } catch {}
  if (wideOn && !embedded) { dock.classList.add('ws-ai-dock--wide'); wide?.setAttribute('aria-pressed', 'true'); }
  wide?.addEventListener('click', () => {const on = dock.classList.toggle('ws-ai-dock--wide'); wide.setAttribute('aria-pressed', String(on)); try { localStorage.setItem(wideKey, on ? '1' : '0'); } catch {}});
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && !dock.hidden && !embedded) close();
    if ((event.ctrlKey || event.metaKey) && event.key === 'Enter' && document.activeElement === question) {event.preventDefault(); if (!event.repeat) send.click();}   // 5.6.97 (B08) : touche maintenue : un seul envoi
  });
  dock.querySelectorAll('[data-ai-example]').forEach(b => b.addEventListener('click', () => {question.value = b.dataset.aiExample; question.focus({preventScroll: true}); schedulePlan();}));
  // 5.6.14 (U04) : commandes de contexte (Préparer audience, Répondre, Comparer, Réviser, Assignation, Devis)
  dock.querySelectorAll('[data-ai-chip]').forEach(b => b.addEventListener('click', () => {
    question.value = b.dataset.aiChip; if (intentSelect && b.dataset.aiIntent) intentSelect.value = b.dataset.aiIntent; else if (intentSelect) intentSelect.value = 'auto';
    question.focus({preventScroll: true}); schedulePlan();
  }));
  document.querySelectorAll('[data-mission-open]').forEach(b => b.addEventListener('click', open));
  // 5.6.13 : sélection du dossier — recherche par client, adversaire, référence, alias ; nom complet ; récents en premier
  let mattersLoaded = false, mattersData = [];
  function rebuildMatters(filter) {
    const keep = matter.value, f = (filter || '').trim().toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '');
    const kept = keep ? [...matter.options].find(o => o.value === keep) : null;   // 5.6.96 (U06) : dossier de la page, gardé même hors de la liste chargée
    const rows = mattersData.filter(m => !f || m.search.includes(f));
    matter.replaceChildren(new Option('Tout le cabinet', ''));
    const recent = rows.filter(m => m.recent), others = rows.filter(m => !m.recent);
    const group = (label, items) => { if (!items.length) return; const g = document.createElement('optgroup'); g.label = label;
      items.forEach(m => g.append(new Option(m.label + (m.adversaries?.length ? ' · c/ ' + m.adversaries.join(', ') : ''), m.id))); matter.append(g); };
    group('Dossiers récents', recent); group('Autres dossiers', others);
    if (kept && ![...matter.options].some(o => o.value === keep)) matter.append(new Option(kept.textContent, keep));
    if ([...matter.options].some(o => o.value === keep)) matter.value = keep; else if (f && rows.length === 1) matter.value = rows[0].id;
    if (matter.value !== keep) suiteHorsDossier();   // dossier changé par la recherche, sans événement « change »
  }
  // 5.6.113 (lot 1, justesse) : « Continuer ici » ne vaut que pour le dossier de la discussion ; un autre dossier retire le bandeau
  // « Suite de la discussion » (sinon il resterait affiché alors que thread_id n'est plus envoyé).
  function suiteHorsDossier() {
    if (dock.dataset.h113Fil && (dock.dataset.h113Dossier || '') !== matter.value) window.axh113ArreterSuite?.('La prochaine instruction ouvrira une nouvelle discussion.');
  }
  async function loadMatters() {
    if (mattersLoaded) return; mattersLoaded = true;
    try { mattersData = (await api('matters')).matters; rebuildMatters(search?.value); } catch { mattersLoaded = false; }
  }
  search?.addEventListener('input', () => { loadMatters().then(() => rebuildMatters(search.value)); });
  search?.addEventListener('focus', loadMatters);
  matter.addEventListener('change', () => {
    suiteHorsDossier();
    if (attachments.length) {attachments = []; file.value = ''; renderFiles(); note('Dossier changé : joignez à nouveau les documents pour ce contexte.');}
    schedulePlan();
  });
  // 5.6.13 : liste commune texte–voix des pièces jointes (nom, extraction, pages lisibles, retrait)
  async function renderFiles() {
    if (!filesList) return;
    if (!attachments.length) { filesList.hidden = true; filesList.replaceChildren(); return; }
    try {
      const data = await api('attachments?ids=' + encodeURIComponent(attachments.join(',')) + '&matter=' + encodeURIComponent(matter.value) + '&key=' + encodeURIComponent(q.get('key') || ''));
      filesList.replaceChildren(...data.attachments.map(a => {
        const li = el('li', undefined, a.readable ? '' : 'ko');
        li.append(el('span', (a.name || a.id) + (a.error ? ' — ' + a.error : ' — ' + a.pages + ' page(s) lisible(s), ' + a.chars + ' caractères extraits' + (a.partial ? ' (partiel)' : ''))));
        const b = el('button', 'Retirer'); b.type = 'button'; b.addEventListener('click', () => { attachments = attachments.filter(x => x !== a.id); renderFiles(); schedulePlan(); }); li.append(b); return li;
      }));
      filesList.hidden = false;
    } catch (e) { note(e.message); }
  }
  file.addEventListener('change', async () => {
    const files = [...file.files], scope = matter.value;
    if (!files.length) return;
    if (attachments.length + files.length > 20 || files.some(x => x.size < 1 || x.size > 30000000)) {note('Vingt documents maximum, 30 Mo chacun.'); return;}
    uploadBusy = true; send.disabled = true; note('Extraction locale des documents…', true);
    try {
      let done = 0;
      for (const f of files) {
        note('Extraction locale… document ' + (++done) + ' sur ' + files.length, true);
        const r = await fetch(prefix + '/assistant/attachment', {method: 'POST', credentials: 'same-origin', body: f,
          headers: {'Content-Type': 'application/octet-stream', 'X-CSRF-Token': csrf,
                    'X-Attachment-Name': encodeURIComponent(f.name), 'X-Attachment-Matter': scope}});
        const data = await r.json(); if (!r.ok || !data.attachment_id) throw new Error(data.error || 'Extraction impossible.');
        if (scope !== matter.value) throw new Error('Dossier changé pendant l’import : recommencez.');
        attachments.push(data.attachment_id);
      }
      note(files.length + ' document(s) prêt(s). Seuls les passages utiles à votre demande iront à l’IA ; demandez une « synthèse complète » pour tout faire lire.');
    } catch (e) {note(e.message);} finally {uploadBusy = false; send.disabled = sending; file.value = ''; renderFiles(); schedulePlan();}
  });
  const el = (tag, text, cls) => {const node = document.createElement(tag); if (text !== undefined) node.textContent = text; if (cls) node.className = cls; return node;};
  // 5.6.13 : résultat attendu annoncé avant de démarrer (Question / Analyse / Word / Brouillon), modifiable
  async function showPlan() {
    if (!plan) return;
    const text = question.value.trim(); if (text.length < 3) { plan.hidden = true; return; }
    try {
      const p = await api('mission/intent', {instruction: text, matter: matter.value, intent: intentSelect?.value || 'auto', attachments,
        context: {mail_key: q.get('key') || '', selected_documents: selectedDocuments()}});
      plan.replaceChildren(el('strong', '→ ' + p.label + (p.parcours ? ' · ' + p.parcours : '') + (p.facturation && p.facturation.missing?.length ? ' · manque : ' + p.facturation.missing.join(', ') : '')), el('span', ' · ' + (p.matter_label || (p.needs_matter || p.ambiguous ? 'dossier à préciser' : 'tout le cabinet'))
        + ' · sources : ' + p.sources.selected_documents + ' document(s) du dossier, ' + p.sources.attachments + ' pièce(s) jointe(s)' + (p.sources.mail ? ', courriel sélectionné' : '')),
        el('small', ' ' + (p.reasons || []).join(' ')));
      plan.hidden = false; plan.dataset.intent = p.intent;
    } catch (e) { plan.textContent = e.message; plan.hidden = false; }
  }
  function schedulePlan() { clearTimeout(planTimer); planTimer = setTimeout(showPlan, 450); }
  question.addEventListener('input', schedulePlan); intentSelect?.addEventListener('change', showPlan);
  function selectedDocuments() {
    return [...document.querySelectorAll('input[data-document-path]:checked, input[name="source_path"], input[name="our_source_path"], input[name="opponent_source_path"]')]
      .map(x => x.dataset.documentPath || x.value).filter(Boolean).slice(0, 20);
  }
  function checksLine(c) {
    const p = el('p', undefined, 'ws-ai-checks');
    [[c.deposit, c.deposit_label], [c.legal_control, c.legal_control_label], [c.lawyer_validation, c.lawyer_validation_label]]
      .forEach(([ok, label]) => p.append(el('span', (ok ? '✓ ' : '○ ') + label, 'ws-ai-check ' + (ok ? 'ok' : 'ko'))));
    return p;
  }
  // 5.6.88 : carte de situation d'une société, même contenu que societe5688.carte_html ; textContent seulement, adresses https seulement
  function societeCard(s) {
    const labels = {alerte: 'Alerte', attention: 'À lire', non_verifie: 'Non vérifié', rien_trouve: 'Rien trouvé dans ces sources', incertaine: 'Identification incertaine', inconnue: 'Inconnue de l’annuaire'};
    const box = el('section', undefined, 'so88-carte so88-v-' + s.verdict); box.setAttribute('aria-label', 'Situation de la société');
    const h = el('h3', s.nom); if (s.siren) h.append(' ', el('small', 'SIREN ' + s.siren)); h.append(' ', el('span', labels[s.verdict] || s.verdict, 'so88-etat')); box.append(h);
    const link = u => {if (!/^https:\/\//.test(u || '')) return null; const a = el('a', 'Voir la source'); a.href = u; a.target = '_blank'; a.rel = 'noopener noreferrer'; return a;};
    if ((s.alertes || []).length) {
      const ul = el('ul', undefined, 'so88-alertes'); ul.setAttribute('role', 'list');
      s.alertes.forEach(a => {const li = el('li', a.texte + ' ', 'so88-' + a.niveau), u = link(a.lien); if (u) li.append(u); ul.append(li);}); box.append(ul);
    }
    if ((s.points || []).length) {
      const dl = el('dl', undefined, 'so88-points');
      s.points.forEach(p => {const row = el('div', undefined, 'so88-' + p.etat), dd = el('dd', p.texte + ' '), u = link(p.lien); dd.append(el('small', p.date || '')); if (u) dd.append(' ', u); row.append(el('dt', p.titre), dd); dl.append(row);});
      box.append(dl);
    }
    return box;
  }

  // 5.6.115 (E1, E3) : un seul gabarit de carte (volet de l'assistant et détail de la page Missions). Le détail technique porte la classe
  // ax-technique (masquée sans « Afficher les détails techniques ») ; l'état est dit en une phrase ; la demande tient sur trois lignes au plus.
  const technique = (node) => { node.classList.add('ax-technique'); return node; };
  // 5.6.124 (lot 8) : « Quelle IA a travaillé ? » — visible sans les détails techniques : modèle de chaque étape, connexion, confidentialité,
  // pseudonymisation, effort, raison du choix (tout vient du serveur, rien n'est déduit ici)
  function quelleIa124(q) {
    const d = el('details', undefined, 'q124 m82-choix'); d.dataset.cle = 'quelle-ia';
    d.append(el('summary', q.titre || 'Quelle IA a travaillé ?'));
    [q.resume, 'Connexion : ' + q.connexion, 'Confidentialité : ' + q.confidentialite, 'Pseudonymisation : ' + q.pseudonymisation, q.effort, q.raison]
      .filter(Boolean).forEach(t => d.append(el('p', t)));
    if ((q.etapes || []).length) { const ul = el('ul', undefined, 'q124-etapes'); q.etapes.forEach(x => ul.append(el('li', x.texte))); d.append(el('p', 'Par étape :', 'muted'), ul); }
    return d;
  }
  // 5.6.124 (lot 8) : « Relancer avec une autre IA » : même consigne, mêmes pièces, NOUVELLE mission ; l'ancien résultat reste à côté
  function relance124(m) {
    const r = m.relance124 || {}, w = el('div', undefined, 'q124-relance-bloc');
    if (r.origine) {
      const o = r.origine, d = el('details', undefined, 'q124-origine m82-choix'); d.dataset.cle = 'origine';
      d.append(el('summary', 'Comparer avec le résultat d’origine'));
      if (o.ia) d.append(el('p', o.ia, 'muted'));
      if (o.texte) d.append(el('pre', o.texte));
      if (o.emplacement) d.append(el('p', 'Emplacement : ' + o.emplacement, 'ws-ai-result-meta'));
      const b = el('button', 'Ouvrir le résultat d’origine', 'ax-btn ghost'); b.type = 'button'; b.dataset.q124Ouvrir = o.id; d.append(b);
      w.append(d);
    }
    if ((r.relances || []).length) {
      const p = el('p', 'Relancée ' + (r.relances.length > 1 ? r.relances.length + ' fois' : 'une fois') + ' avec une autre IA : ', 'ws-ai-result-meta');
      r.relances.forEach((id, i) => { const b = el('button', 'Résultat ' + (i + 1), 'ax-btn ghost'); b.type = 'button'; b.dataset.q124Ouvrir = id; p.append(b, ' '); });
      w.append(p);
    }
    if (r.possible) {
      const d = el('details', undefined, 'q124-relance m82-choix'); d.dataset.cle = 'relance-ia'; d.dataset.q124Mission = m.id;
      d.append(el('summary', 'Relancer avec une autre IA'));
      d.append(el('p', 'Même consigne, mêmes pièces. Le résultat actuel est gardé pour comparer.', 'muted'));
      w.append(d);
    }
    return w.childNodes.length ? w : null;
  }
  async function relanceFormulaire124(d) {
    if (d.dataset.q124Charge) return; d.dataset.q124Charge = '1';
    const attente = el('p', 'Recherche des IA connectées…', 'muted'); d.append(attente);
    let o;
    try { o = await api('relance/options?id=' + encodeURIComponent(d.dataset.q124Mission)); }
    catch (e) { attente.textContent = e.message; delete d.dataset.q124Charge; return; }
    attente.remove();
    (o.notes || []).forEach(t => d.append(el('p', t, 'muted')));
    if (!o.possible) { d.append(el('p', o.motif || 'Aucune autre IA n’est disponible.', 'warn')); return; }
    const f = el('form', undefined, 'q124-form'), lm = el('label', 'IA à utiliser'), sm = el('select'), le = el('label', 'Niveau d’effort'), se = el('select');
    sm.name = 'modele'; se.name = 'effort'; lm.append(sm); le.append(se);
    const efforts = {};
    o.groupes.forEach(g => { const og = el('optgroup'); og.label = g.libelle + (g.acces === 'externe' ? ' · externe (pseudonymisée)' : ' · locale');
      g.modeles.forEach(x => { const op = el('option', x.libelle + (x.non_qualifie ? ' · non qualifié au banc' : '')); op.value = x.valeur; og.append(op); efforts[x.valeur] = g.efforts || []; });
      sm.append(og); });
    const majEfforts = () => { se.replaceChildren(); const liste = efforts[sm.value] || [];
      if (!liste.length) { const op = el('option', 'Non réglable pour cette IA'); op.value = ''; se.append(op); se.disabled = true; return; }
      se.disabled = false; liste.forEach(x => { const op = el('option', x.libelle); op.value = x.code; se.append(op); }); };
    sm.addEventListener('change', majEfforts); majEfforts();
    const b = el('button', 'Relancer', 'ax-btn'); b.type = 'submit'; b.dataset.q124Relancer = d.dataset.q124Mission;
    f.append(lm, le, b); d.append(f);
  }
  // 5.6.122 (lot assistant) : dans le volet, le titre court du serveur (« Réponse à <nom> : <objet> ») ; la demande entière reste repliée
  function demandeBloc(m, court) {
    const t = String(m.title || m.instruction || ''), w = el('div', undefined, 'mission115-demande-bloc');
    const h = el('h3', t, 'mission115-demande-texte'), abrege = !!(court && m.titre_court && m.titre_court !== t);
    if (abrege) { h.textContent = String(m.titre_court); h.classList.add('v122-titre-court'); }
    w.append(h);
    if (abrege || t.length > 160 || (t.match(/\n/g) || []).length > 2) {
      w.classList.add('mission115-longue');
      const d = el('details', undefined, 'mission115-demande-entiere'); d.dataset.cle = 'demande';
      d.append(el('summary', 'Voir la demande entière'), el('p', t)); w.append(d);
    }
    return w;
  }
  // 5.6.134 : réponse mise en forme par le serveur ; ``AX134copier`` (v56109-historique.js) peut n'être prêt qu'à la fin du chargement de la page
  function riche134(r) {
    if (!window.AX134copier && document.readyState === 'complete') return el('pre', r.text);
    const t = el('div', undefined, 'h109-riche');
    const poser = () => { t.replaceChildren(); if (window.AX134copier) window.AX134copier(new DOMParser().parseFromString(r.html, 'text/html').body, t); else t.append(el('pre', r.text)); };
    if (window.AX134copier) poser(); else { t.append(el('pre', r.text)); window.addEventListener('load', poser, {once: true}); }
    return t;
  }
  // 5.6.115 (E1) : sources en liste lisible (« Pièces et textes utilisés ») ; la forme brute reste dans le détail technique
  function sourceLisible(x) {
    if (typeof x === 'string') return x.trim();
    if (!x || typeof x !== 'object') return '';
    let t = x.titre || x.title || x.label || x.nom || x.name || x.fichier || x.filename || x.file || x.document || x.path || x.chemin || x.reference || x.url || '';
    t = String(t || '').trim(); if (!t) return '';
    if (/^\//.test(t)) t = t.split('/').filter(Boolean).pop() || t;
    const page = x.page || x.pages;
    return t + (page ? ' · p. ' + page : '') + (x.date ? ' · ' + String(x.date).slice(0, 10) : '');
  }
  function card(m, options = {}) {
    const c = el('article', undefined, 'mission567-card'); c.dataset.missionId = m.id; c.dataset.etat = m.panneau?.code || '';
    c.append(el('div', m.panneau?.libelle || m.label, 'mission567-state'), demandeBloc(m, !options.page));   // 5.6.97 : état explicite, en mots
    window.AX108accueil?.recu(m, c);   // 5.6.108 (lot A) : reçu (numéro technique) ; « Retrouver dans Missions » reste visible
    // 5.6.119 (lot V) : la réponse est affichée dans la carte : « Lisez la réponse… ci-dessous », « Résultat attendu : Réponse dans le fil » et
    // « Résultat préparé : réponse disponible ci-dessous » ne disent rien de plus ; ils restent pour un livrable (projet, brouillon, Ordalie)
    const reponseIci = !!m.result?.text && m.state === 'answered';
    if (m.panneau?.geste && !(reponseIci && !m.ordalie)) c.append(el('p', m.panneau.geste, 'mission5697-geste'));
    window.AX56118mission?.accord(m, c);   // 5.6.118 (lot I, I1) : accord de mission (phrase, « Prendre en charge », détail replié, état réel)
    const choix97 = new Map(); if (m.state === 'decision') (m.exceptions || []).forEach(x => (x.candidates || []).forEach(y => choix97.set(y.id, y.label)));
    if (m.state === 'decision' && (choix97.size || (m.exceptions || []).some(x => ['dossier_requis', 'dossier_ambigu', 'changement_dossier'].includes(x.code))))
      c.append(choixDossier(m, choix97));   // 5.6.97 : le choix attendu en tête de carte, visible sans défiler
    if (m.subtitle) c.append(el('p', m.subtitle, 'mission567-sub'));   // 5.6.61 : action de l'agent, sous l'objet
    c.append(el('p', m.matter_label || 'Tout le cabinet', 'mission115-dossier-carte'));
    rattachement(m, c);
    if (m.kind === 'pieces56117') window.axiorhubPieces56117?.carte(m, c);
    if (m.resultat118) resultat118(m, c);   // 5.6.118 (lot O) : carte commune « Résultat à valider » d'une mission (questions regroupées, fichiers, validation de l'ensemble)
    if (m.kind === 'modele_mission56120') modeleMission120(m, c);   // 5.6.120 (lot MM) : mission guidée — Objectif, Ce qui manque, Travaux prêts, Prochaine action (même objet partout)
    if (m.kind === 'procedure56120') procedure120(m, c);   // 5.6.120 (lot P) : documents de procédure — plan, dates à cocher par agenda, brouillons à relire (carte unique)
    if (m.kind === 'facture56118') window.axiorhubFactures56118?.carte(m, c);   // 5.6.118 (lot D) : devis ou facture en brouillon (fiche, questions, résultat à valider) dans la carte   // 5.6.117 (lot H) : pièces au soutien d'un acte (tableau, format, résultat) dans la carte
    // 5.6.89 (B11) : la ligne du plan dit ce qui est attendu ; seule une preuve annonce un dépôt
    const lignes = m.lignes || {demande: m.plan?.deliverable ? 'Résultat attendu : ' + m.plan.deliverable : ''};
    if (m.job?.progress) c.append(el('p', m.job.progress, 'muted'));
    if (window.axiorhubDuree135) { const z = window.axiorhubDuree135.zone(m.job?.duree); z.dataset.cle = 'duree'; c.append(z); }   // 5.6.135 : temps restant estimé
    const r = m.result || {};
    if (lignes.demande && !(reponseIci && m.kind === 'question')) c.append(el('p', lignes.demande, 'muted'));
    if (lignes.prepare && !(reponseIci && !r.message && !r.location)) c.append(el('p', lignes.prepare, 'ws-ai-result-meta v122-prepare'));
    if (lignes.depot) c.append(el('p', '✓ ' + lignes.depot, 'ws-ai-result-meta v122-depot'));
    window.AX56118mission?.echanges(m, c);   // 5.6.118 (lot I, I2) : échanges réellement effectués (une ligne, « Détails des échanges »)
    // 5.6.119 (lot V) : le texte de la réponse est lu sans clic (volet et page Missions) ; seuls les sources et le détail restent repliables
    if (r.text) {const d = el('div', undefined, 'mission115-reponse v119-reponse'); d.dataset.cle = 'reponse';
      // 5.6.134 : titres, gras, listes et tableaux écrits par le serveur (rendu133.py), balises connues seulement ; sinon le texte simple
      d.append(r.html ? riche134(r) : el('pre', r.text));
      c.append(d);}
    // 5.6.134 (J134-25) : la réponse s'affiche pendant qu'elle s'écrit (v56134-ecriture.js remplit la zone)
    else if (m.kind === 'question' && m.job?.id && ['queued', 'running'].includes(m.state)) {const d = el('div', undefined, 'mission115-reponse v119-reponse v134-ecriture'); d.hidden = true; d.dataset.cle = 'ecriture'; d.dataset.ecriture134 = 'travail:' + m.job.id; c.append(d);}
    // 5.6.122 (lot assistant) : volet — début du brouillon déposé (texte simple, ~300 caractères, extrait par le serveur)
    else if (r.apercu && !options.page) { const a = el('blockquote', r.apercu, 'v122-apercu'); a.setAttribute('aria-label', 'Aperçu du brouillon'); c.append(a); }
    if (m.ordalie?.documents?.length) window.AX113documents?.(m.ordalie.documents, m.ordalie.id, c);   // 5.6.113 : documents d'Ordalie : Ouvrir, Afficher dans le dossier
    (r.sources || []).filter(x => x && x.kind === 'situation_societe').forEach(x => c.append(societeCard(x)));   // 5.6.88 : contrôle posé par le logiciel
    if (m.quelle_ia124) c.append(quelleIa124(m.quelle_ia124));   // 5.6.124 (lot 8)
    { const r124 = relance124(m); if (r124) c.append(r124); }
    if (m.choix_ia) {   // 5.6.82 : ce qui a été choisi et pourquoi, sans raisonnement interne (5.6.115 : détail technique)
      const x = m.choix_ia, d = technique(el('details', undefined, 'm82-choix'));
      d.append(el('summary', 'Choix de l’IA'), el('p', x.modele + ' · effort ' + x.effort + (x.provisoire ? ' · choix provisoire, non encore mesuré au banc' : '')), el('p', x.raison),
               el('p', (x.canal ? x.canal + ' · ' : '') + 'consommation : ' + x.consommation));
      c.append(d);
    }
    if ((m.appels_ia || []).length) {   // 5.6.109 (lot T) : chaque appel au modèle (5.6.115 : détail technique)
      const d = technique(el('details', undefined, 'm82-choix')); d.append(el('summary', 'Appels au modèle et contexte transmis'));
      m.appels_ia.forEach(x => d.append(el('p', String(x.texte || ''))));
      c.append(d);
    }
    const methode = (m.resultat5689 || {}).methode_transmise || [];
    if (methode.length) {   // 5.6.108 (lot I) : méthode réellement transmise au modèle (5.6.115 : détail technique)
      const d = technique(el('details', undefined, 'm82-choix')); d.append(el('summary', 'Méthode transmise'));
      methode.forEach(x => d.append(el('p', String(x).replace(/^Méthode transmise : /, ''))));
      c.append(d);
    }
    window.axiorhubIa5689?.carte(m, c);   // 5.6.89 : pastille « IA locale » / « IA externe (pseudonymisée) », label IA en détail technique
    // 5.6.13 : résultat produit — fichier ou brouillon, emplacement, contrôles effectués, points à compléter
    if (r.location) c.append(el('p', (m.kind === 'mail' ? '' : 'Emplacement : ') + r.location + (r.template ? ' · modèle : ' + r.template : ''), 'ws-ai-result-meta v122-emplacement'));   // 5.6.115 (E2) : « Rangé dans vos brouillons »
    if (r.checks) { c.append(checksLine(r.checks)); if (r.checks.legal_control_detail) c.append(el('p', 'Contrôle : ' + r.checks.legal_control_detail, 'ws-ai-result-meta v122-controle')); }
    if (r.to_complete?.length) { const d = el('details', undefined, 'v122-completer'); d.dataset.cle = 'completer'; d.append(el('summary', r.to_complete.length + ' point(s) à compléter')); const ul = el('ul'); r.to_complete.forEach(x => ul.append(el('li', x))); d.append(ul); c.append(d); }
    if (r.revision_diff) { const d = el('details', undefined, 'ws-ai-diff'); d.dataset.cle = 'versions'; d.append(el('summary', 'Comparaison des versions : ' + r.revision_diff.summary));
      const ul = el('ul'); r.revision_diff.added.slice(0, 10).forEach(x => ul.append(el('li', '+ ' + x))); r.revision_diff.removed.slice(0, 10).forEach(x => ul.append(el('li', '− ' + x))); d.append(ul); c.append(d); }
    if (r.rule_proposal && r.rule_proposal.state === 'proposed') {
      const p = el('p', 'Règle proposée : ' + r.rule_proposal.instruction + ' ', 'ws-ai-result-meta');
      const a = el('button', 'Adopter'), i = el('button', 'Ignorer'); [a, i].forEach(b => { b.type = 'button'; b.dataset.ruleDecide = r.rule_proposal.id; }); a.dataset.ruleAction = 'adopt'; i.dataset.ruleAction = 'ignore';
      p.append(a, ' ', i); c.append(p);
    }
    if (r.missing?.length) c.append(el('p', 'À renseigner : ' + r.missing.join(', '), 'warn'));
    if (m.state === 'decision') {
      (m.exceptions || []).forEach(x => c.append(el('p', x.message)));   // 5.6.97 : le choix lui-même est en tête de carte (choixDossier)
      // 5.6.96 (R03, lot affichage) : recherche publique proposée : un clic renvoie le texte exact ; rien ne part sans ce clic
      (m.exceptions || []).filter(x => x.code === 'recherche_publique_a_confirmer' && x.requete).forEach(x => {
        const b = el('button', 'Lancer la recherche publique « ' + x.requete + ' »', 'ws-ai-confirmer'); b.type = 'button';
        b.dataset.rechercheConfirmer = x.requete; b.dataset.rechercheInstruction = m.instruction || ''; c.append(b);
      });
    }
    if (m.state === 'error' || m.state === 'interrupted') {   // 5.6.115 (E2) : le motif, une fois (la phrase d'état le contient déjà le plus souvent)
      const motif = lignes.echec || m.job?.error || (m.exceptions || []).map(x => x.message).join(' ');
      if (motif && !(m.panneau?.geste || '').includes(m.job?.error || motif)) c.append(el('p', motif, 'warn'));
    }
    const lisibles = (r.sources || []).filter(x => !(x && x.kind === 'situation_societe')).map(sourceLisible).filter(Boolean);
    if (lisibles.length) {
      const d = el('details', undefined, 'mission115-sources'); d.dataset.cle = 'sources'; const ul = el('ul');
      [...new Set(lisibles)].slice(0, 30).forEach(x => ul.append(el('li', x))); d.append(el('summary', 'Pièces et textes utilisés'), ul);
      const deja = c.querySelector('.mission115-sources'); if (deja) deja.replaceWith(d); else c.append(d);   // une seule liste (label IA compris)
    }
    // 5.6.115 (E2) : « Plan, sources et limites » devient « Comment la réponse a été préparée » (replié)
    const d = el('details', undefined, 'mission115-preparation'), list = el('ol'); d.dataset.cle = 'preparation'; (m.plan?.steps || []).forEach(x => list.append(el('li', x)));
    d.append(el('summary', 'Comment la réponse a été préparée'), list, el('p', (m.plan?.restrictions || []).join(' · ')));
    if (m.plan?.intent_reasons?.length) d.append(el('p', 'Résultat attendu : ' + m.plan.deliverable + ' — ' + m.plan.intent_reasons.join(' ')));
    const man = r.manifest;
    if (man && (man.fichiers_total || man.pieces_selectionnees?.length)) {
      const m2 = technique(el('details')); m2.append(el('summary', 'Manifeste des sources'));
      const ul = el('ul');
      (man.conclusions_retenues || []).forEach(x => ul.append(el('li', 'Conclusions retenues : ' + x.fichier + (x.version ? ' (version du ' + x.version + ')' : ''))));
      (man.pieces_selectionnees || []).forEach(x => ul.append(el('li', 'Pièce sélectionnée : ' + x)));
      (man.extraits_utilises || []).forEach(x => ul.append(el('li', 'Extrait lu : ' + x)));
      ul.append(el('li', (man.courriels || 0) + ' courriel(s), ' + (man.faits || 0) + ' fait(s) validé(s), ' + (man.agenda || 0) + ' événement(s)'));
      if (man.non_lus_total) ul.append(el('li', man.non_lus_total + ' fichier(s) du dossier non lu(s) : ' + (man.non_lus || []).slice(0, 8).join(', ') + (man.non_lus_total > 8 ? '…' : '')));
      m2.append(ul); d.append(m2);
    }
    const brutes = (r.sources || []).filter(x => x && typeof x === 'object' && x.kind !== 'situation_societe').slice(0, 30);
    if (brutes.length) { const b = technique(el('div', undefined, 'mission115-sources-brutes')); brutes.forEach(x => b.append(el('p', JSON.stringify(x)))); d.append(b); }
    (r.notes || []).forEach(x => d.append(el('p', x, 'muted')));
    if (r.proof) d.append(technique(el('p', 'Relecture : ' + r.proof))); c.append(d);
    c.append(pied(m, r, options));
    // 5.6.134 : page Missions aussi pour une question répondue ou en échec : la réponse d'abord, tout le reste dans le pli
    if (!options.page || reponseIci || ['error', 'interrupted'].includes(m.state)) compacter(m, c);   // 5.6.122 (lots AGD5 et assistant) : volet — l'essentiel visible, le reste dans un seul pli « Détails »
    if (m.id) c.append(details(m)); return c;
  }
  // 5.6.122 (lot assistant, signalement du 2026-12-14 : « la fenêtre est surchargée ») : dans le volet, la carte montre l'état, le titre court,
  // la réponse ou l'aperçu du brouillon, les gestes principaux (Relire le brouillon, Prendre en charge, Pause) et UNE ligne « N point(s) à
  // compléter » (informations manquantes de l'IA comprises). Tout le reste est réuni dans UN pli « Détails » (data-cle : état ouvert gardé
  // au rafraîchissement) : résultat attendu, résultat préparé, brouillon enregistré, rangé dans vos brouillons, contrôles, échanges réellement
  // effectués (détails et coût), ce que couvre l'accord, ligne du dossier, sources, « Comment la réponse a été préparée », puis « Retrouver
  // dans Missions » et « Annuler la mission ». Rien n'est retiré, tout est déplacé. Appelée de nouveau quand un script différé a complété la
  // carte (data-v122). La page Missions garde sa présentation complète (compacter n'y est jamais appelée).
  const FINIS122 = ['answered', 'verified', 'prepared', 'abstained', 'cancelled', 'error'];
  function compacter(m, c) {
    c.dataset.v122 = '1';
    const enfant = sel => c.querySelector(':scope > ' + sel), tous = sel => [...c.querySelectorAll(':scope > ' + sel)];
    const dem = enfant('.mission115-demande-bloc'), rep = enfant('.mission115-reponse, .v122-apercu');
    if (rep && dem) dem.after(rep);
    const completer = completer122(c);
    if (completer) (rep || dem || c.firstElementChild).after(completer);
    const fini = FINIS122.includes(m.state), pied115 = enfant('.mission115-pied');
    const accord = enfant('.n56118-accord'), geste = accord && !['error', 'interrupted', 'cancelled'].includes(m.state) && accord.querySelector('.n56118-extension, [data-accord56118="prendre"]');
    const plis = [...tous('p.muted'), ['answered', 'verified', 'prepared'].includes(m.state) ? enfant('.mission5697-geste') : null,   // un échec garde sa phrase visible
                  enfant('.v122-prepare'), enfant('.v122-depot'), enfant('.v122-emplacement'),
                  enfant('.ws-ai-checks'), enfant('.v122-controle'), enfant('.ws-ai-diff'), enfant('.n56118-echanges'),
                  geste ? accord.querySelector(':scope > .n56118-detail') : accord, enfant('.mission115-dossier-carte'), enfant('.mission115-rattachee'),
                  enfant('.ia89-proposees'), ...(fini ? [enfant('.ax108-recu'), enfant('.mission115-possible'), ...tous('.m82-choix'), enfant('.q124-relance-bloc')] : []), enfant('.mission115-sources'), enfant('.mission115-preparation'),
                  fini && pied115 ? pied115.querySelector('[data-paire118][data-mission-control="pause"]') : null].filter(Boolean);
    let d = enfant('.v122-details');
    const neuf = !d;
    // libellé explicite (le mode simple de la 5.6.115 écarte un « Détails » seul, jugé technique)
    if (neuf) { d = el('details', undefined, 'v122-details'); d.dataset.cle = 'details122'; d.append(el('summary', 'Détails de la mission', 'v122-resume'), el('div', undefined, 'v122-corps')); }
    const corps = d.querySelector(':scope > .v122-corps');
    // mission en cours : « Annuler la mission » reste visible sous le pli (geste rapide, 5.6.119) ; terminée : liens au bas du pli
    const dehors = annulable(m);
    let ligne = c.querySelector('.v122-actions');
    if (!ligne) { ligne = actionsSecondaires(m, c); if (ligne && !dehors) corps.append(ligne); }
    plis.forEach(x => (ligne && ligne.parentNode === corps ? ligne.before(x) : corps.append(x)));
    if (corps.childElementCount && neuf) c.append(d);
    // contenu principal posé après coup par un script différé (résultat à valider, procédure, mission guidée) : avant le pied, jamais sous le pli
    if (d.isConnected) {
      let x = d.nextElementSibling;
      while (x) { const suivant = x.nextElementSibling; if (!x.classList.contains('ax-technique')) (pied115 || d).before(x); x = suivant; }
    }
    if (ligne && dehors && ligne.parentNode !== c) (d.isConnected ? d.after(ligne) : c.append(ligne));
  }
  // 5.6.122 : « Informations manquantes » (label IA) fusionnées dans le pli des points à compléter : une seule ligne « N point(s) à compléter »
  function completer122(c) {
    let d = c.querySelector(':scope > .v122-completer');
    const manque = c.querySelector(':scope > .ia89-manquantes');
    if (manque) {
      if (!d) { d = el('details', undefined, 'v122-completer'); d.dataset.cle = 'completer'; d.append(el('summary'), el('ul')); }
      const ul = d.querySelector(':scope > ul') || d.appendChild(el('ul')), deja = new Set([...ul.children].map(x => x.textContent));
      manque.querySelectorAll('li').forEach(x => { if (!deja.has(x.textContent)) { deja.add(x.textContent); ul.append(el('li', x.textContent)); } });
      d.querySelector(':scope > summary').textContent = ul.childElementCount + ' point(s) à compléter';
      manque.remove();
    }
    return d;
  }
  // 5.6.119 (lot V) : « Annuler la mission » seulement tant que la mission n'est pas terminée (ni réponse prête, ni annulée, ni en échec)
  const annulable = m => !!m.id && !m.complex && m.kind !== 'modele_mission56120' && !['cancelled', 'verified', 'prepared', 'abstained', 'answered', 'error'].includes(m.state);   // 5.6.120 (lot MM) : mission guidée gérée par sa carte
  // 5.6.119 (lot V), 5.6.122 : petits liens discrets au bas du pli « Détails » : Retrouver dans Missions, Annuler la mission
  function actionsSecondaires(m, c) {
    const ligne = el('div', undefined, 'v119-actions v122-actions'); ligne.setAttribute('role', 'group'); ligne.setAttribute('aria-label', 'Autres actions de la mission');
    const lien = c.querySelector('a.ax108-recu-lien'); if (lien) { lien.classList.add('v119-lien'); ligne.append(lien); }
    if (annulable(m)) {
      const x = el('button', 'Annuler la mission', 'v119-lien v119-annuler'); x.type = 'button'; x.dataset.mission5636 = 'annuler';
      x.dataset.confirm = 'Annuler définitivement cette mission ? Un projet déjà déposé reste dans le dossier.'; ligne.append(x);
    }
    return ligne.childElementCount ? ligne : null;
  }
  // 5.6.118 (lot O) : script de la carte « Résultat à valider » chargé à la première mission qui en a une (même origine, sans changer l'en-tête des pages)
  function resultat118(m, c) {
    if (window.axiorhubResultat56118) { window.axiorhubResultat56118.carte(m, c); return; }
    let s = document.querySelector('script[data-r118]');
    if (!s) { s = document.createElement('script'); s.src = prefix + '/static/v56118-resultat.js'; s.dataset.r118 = '1'; document.head.append(s); }
    s.addEventListener('load', () => { window.axiorhubResultat56118?.carte(m, c); if (c.dataset.v122) compacter(m, c); }, {once: true});
  }
  // 5.6.120 (lot P) : script de la carte des documents de procédure chargé à la première carte qui en a besoin (même origine, en-têtes inchangés)
  function procedure120(m, c) {
    if (window.axiorhubProcedure56120) { window.axiorhubProcedure56120.carte(m, c); return; }
    let s = document.querySelector('script[data-p120]');
    if (!s) { s = document.createElement('script'); s.src = prefix + '/static/v56120-procedure.js'; s.dataset.p120 = '1'; document.head.append(s); }
    s.addEventListener('load', () => { window.axiorhubProcedure56120?.carte(m, c); if (c.dataset.v122) compacter(m, c); }, {once: true});
  }
  // 5.6.120 (lot MM) : script de la carte des missions guidées chargé à la première carte qui en a besoin (même origine, en-têtes inchangés)
  function modeleMission120(m, c) {
    if (window.axiorhubModeles56120) { window.axiorhubModeles56120.carte(m, c); return; }
    let s = document.querySelector('script[data-mm120]');
    if (!s) { s = document.createElement('script'); s.src = prefix + '/static/v56120-modeles-mission.js'; s.dataset.mm120 = '1'; document.head.append(s); }
    s.addEventListener('load', () => { window.axiorhubModeles56120?.carte(m, c); if (c.dataset.v122) compacter(m, c); }, {once: true});
  }
  // 5.6.115 (E3) : actions de la mission dans un pied (Ouvrir / Relire, Relancer, Annuler), toujours visible dans le détail de la page Missions
  function pied(m, r, options) {
    const p = el('div', undefined, 'mission115-pied');
    if (r.open_url && r.open_url.startsWith(prefix + '/') && !r.open_url.startsWith('//')) {
      const a = el('a', m.kind === 'mail' ? 'Relire le brouillon' : m.complex ? 'Ouvrir la mission complexe' : m.kind === 'facturation' ? 'Ouvrir Honoraires' : 'Ouvrir le projet', 'btn'); a.href = r.open_url; p.append(a);
    }
    if (m.kind === 'document' && r.checks && !r.checks.lawyer_validation && r.path) {
      const b = el('button', 'Valider ce projet (avocat)'); b.type = 'button'; b.dataset.missionControl = 'validate'; p.append(b);
    }
    if (['error', 'suggested'].includes(m.state)) {
      const b = el('button', m.state === 'error' ? 'Relancer' : 'Démarrer la préparation'); b.type = 'button'; b.dataset.missionControl = 'resume'; p.append(b);
    }
    // 5.6.119 (lot V) : lecture des courriels partielle ou impossible (``reessayer`` du résultat) : la même demande repart, comme une
    // nouvelle demande (même instruction, même dossier, même portée)
    if (r.reessayer === true && m.id && m.state === 'answered') {
      const b = el('button', 'Réessayer', 'ax-btn v119-reessayer'); b.type = 'button'; b.dataset.missionReessayer = m.id;
      b.title = 'Envoyer à nouveau la même demande (même dossier, même portée)';
      b.dataset.instruction = m.instruction || m.title || ''; b.dataset.matter = m.matter || '';
      b.dataset.portee = m.plan?.perimetre === 'general' ? 'general' : ''; b.dataset.mailKey = m.context?.mail_key || '';
      p.append(b);
    }
    paire(m, p);   // 5.6.118 (lot L) : UNE paire Pause / Reprendre pour la mission et son accord
    // 5.6.97 : la carte rafraîchie garde « Annuler la mission » (un projet déjà déposé reste dans le dossier) ;
    // 5.6.119 (lot V) : dans le volet, elle passe dans la ligne des actions secondaires (actionsSecondaires)
    if (options.page && annulable(m)) {
      const x = el('button', 'Annuler la mission', 'ghost'); x.type = 'button'; x.dataset.mission5636 = 'annuler';
      x.dataset.confirm = 'Annuler définitivement cette mission ? Un projet déjà déposé reste dans le dossier.'; p.append(x);
    }
    if (options.page && m.id && m.kind !== 'modele_mission56120' && !['creating', 'queued', 'running', 'cancel_requested', 'suspended'].includes(m.state)) {   // 5.6.36 : rien n'est effacé ; 5.6.120 (lot MM) : pas pour une mission guidée
      const x = el('button', 'Retirer de la liste', 'ghost'); x.type = 'button'; x.dataset.mission5636 = 'retirer'; p.append(x);
    }
    return p;
  }
  // 5.6.118 (lot L) : une seule paire Pause / Reprendre sur la carte (auparavant : « Suspendre / Reprendre » de la mission dans le pied et
  // « Pause / Reprendre » de l'accord du lot I dans son bloc). Le bouton agit sur ce qui tourne : l'accord (aucun nouvel effet externe) et la
  // mission (son travail). En pause si l'un des deux l'est ; « Reprendre » relance ce qui est en pause, l'accord d'abord. L'état affiché
  // ensuite est celui que le serveur relit (mission relue après l'action), jamais celui que le bouton suppose.
  function paire(m, p) {
    const acc = m.accord56118?.accord, vivant = !!acc && ['active', 'suspendue'].includes(acc.etat);
    const tourne = ['creating', 'queued', 'running'].includes(m.state), arretee = ['paused', 'interrupted'].includes(m.state);
    const accordPause = vivant && acc.etat === 'suspendue';
    let b = null;
    if (arretee || accordPause) {
      b = el('button', 'Reprendre'); b.dataset.missionControl = 'resume'; b.dataset.missionAussi = arretee ? '1' : '';
      if (accordPause) { b.dataset.accordId = acc.id; b.dataset.accordVersion = acc.revision; }
      b.title = arretee && accordPause ? 'Reprendre la mission et son accord' : (accordPause ? 'Reprendre l’accord de la mission' : 'Reprendre la mission');
    } else if (tourne || (vivant && acc.etat === 'active')) {
      b = el('button', 'Pause', 'ghost'); b.dataset.missionControl = 'pause'; b.dataset.missionAussi = tourne ? '1' : '';
      if (vivant) { b.dataset.accordId = acc.id; b.dataset.accordVersion = acc.revision; }
      b.title = tourne && vivant ? 'Mettre en pause la mission et son accord (aucun nouvel effet externe)' : (vivant ? 'Mettre l’accord en pause (aucun nouvel effet externe)' : 'Mettre la mission en pause');
    }
    if (b) { b.type = 'button'; b.dataset.paire118 = '1'; p.append(b); }
  }
  async function basculer(c, b, action) {
    b.disabled = true; ++revision; let erreur = '';
    note(action === 'pause' ? 'Mise en pause…' : 'Reprise…', true);
    if (b.dataset.accordId && window.AX56118mission?.changer) {
      try { await window.AX56118mission.changer(action === 'pause' ? 'pause' : 'reprendre', b.dataset.accordId, b.dataset.accordVersion); }
      catch (e) { erreur = e.message; }
    }
    // une reprise de l'accord refusée ne relance pas la mission (son prochain effet serait refusé) ; une pause va toujours jusqu'à la mission
    if (b.dataset.missionAussi === '1' && !(erreur && action === 'resume')) {
      try { await api('mission/control', {id: c.dataset.missionId, action, matter: ''}); } catch (e) { erreur = erreur || e.message; }
    }
    const rev = ++revision;
    try {
      const m = await api('mission?id=' + encodeURIComponent(c.dataset.missionId));   // état RELU par le serveur après l'action
      if (rev === revision && (currentMission?.id === m.id || current.contains(c))) show(m);
      if (PM) PM.recevoir(m);
      if (!erreur) note(m.panneau?.libelle || m.label, true);
    } catch (e) { erreur = erreur || e.message; }
    if (erreur) note(erreur);
    b.disabled = false;
    await refreshList();
    document.dispatchEvent(new Event('axiorhub:activity'));
  }
  // 5.6.115 (C1) : demande partie sans dossier (rattachement faible) : « Dossier possible : … — Rattacher » relance la même demande dans ce dossier
  function rattachement(m, c) {
    const ctx = m.context || {};
    if (ctx.rattachee115) { c.append(el('p', 'Relancée dans le dossier ' + ctx.rattachee115.label + '.', 'mission115-rattachee')); return; }
    if (m.matter || !(ctx.possibles || []).length || ['cancelled', 'decision'].includes(m.state)) return;
    ctx.possibles.slice(0, 3).forEach(x => {
      const p = el('p', 'Dossier possible : ' + x.label + ' — ', 'mission115-possible'), b = el('button', 'Rattacher', 'ghost');
      b.type = 'button'; b.dataset.missionControl = 'rattacher'; b.dataset.matter = x.id;
      b.title = 'Relancer la même demande dans le dossier ' + x.label + ' (sans nouvelle saisie)'; p.append(b); c.append(p);
    });
  }
  // 5.6.97 : choix du dossier dans la carte « Choix requis » : aucun dossier présélectionné, bouton actif après le choix.
  // 5.6.115 (C1, C2) : liste ouverte (aucune liste déroulante à refermer : un seul clic lance) ; en plus : « Sans dossier (tout le cabinet) »
  // (absent pour un document), « Autre dossier » (recherche dans tous les dossiers) et « Créer un dossier » (la même demande repart dedans).
  function choixDossier(m, choices) {
    const box = el('div', undefined, 'mission5697-choix'), id = 'm97-choix-' + (++nCarte);
    box.append(el('p', 'Votre demande « ' + extrait(m.instruction) + ' » repartira telle quelle dans le dossier choisi.', 'muted'));
    const label = el('label', 'Dossier de cette demande'); label.htmlFor = id;
    const s = el('select', undefined, 'mission567-choice'); s.id = id; s.required = true;
    // 5.6.120 : le bouton n'est plus désactivé (un clic sur un bouton désactivé ne disait rien, et la ligne grise du curseur de la liste
    // passait pour un dossier choisi) : sans choix, il l'écrit sous la liste et y place le curseur
    const b = el('button', 'Lancer dans ce dossier'); b.type = 'button'; b.dataset.missionControl = 'resolve'; b.setAttribute('aria-disabled', 'true');
    const aide = el('p', '', 'mission120-aide'); aide.setAttribute('role', 'alert'); aide.hidden = true; aide.id = id + '-aide';
    s.setAttribute('aria-describedby', aide.id);
    // seul un geste de la personne choisit (clic, clavier, recherche à un seul résultat) : Chrome sélectionne seul la première ligne d'une
    // liste qui reçoit le curseur, sans événement « change » ; cette sélection-là est annulée et ne lance jamais la demande
    const choisi = () => s.dataset.choix120 === '1' && !!s.value;
    const etatBouton = () => { b.setAttribute('aria-disabled', choisi() ? 'false' : 'true'); if (choisi()) aide.hidden = true; };
    s.addEventListener('focus', () => { if (!choisi()) s.selectedIndex = -1; });
    const candidats = el('optgroup'); candidats.label = 'Dossiers proposés';
    choices.forEach((libelle, v) => candidats.append(new Option(libelle, v)));
    const trouves = el('optgroup'); trouves.label = 'Autres dossiers';
    if (choices.size) s.append(candidats);
    s.size = Math.max(3, Math.min(6, choices.size || 3));
    s.addEventListener('change', () => { s.dataset.choix120 = s.value ? '1' : ''; etatBouton(); });
    s.addEventListener('dblclick', () => { if (s.value) { s.dataset.choix120 = '1'; etatBouton(); b.click(); } });
    box.append(label, s, b, aide);
    const sorties = el('div', undefined, 'mission115-sorties');
    if (['question', 'mail'].includes(m.kind)) {
      const x = el('button', 'Sans dossier (tout le cabinet)', 'ghost'); x.type = 'button'; x.dataset.missionControl = 'resolve'; x.dataset.matter = '__sans_dossier__';
      sorties.append(x);
    }
    // « Autre dossier » : même recherche que le champ « Dossier facultatif » du volet (client, adversaire, référence, alias)
    const autre = el('details', undefined, 'mission115-autre'); autre.dataset.cle = 'autre-dossier';
    const f = el('input', undefined, 'mission115-recherche'); f.type = 'search'; f.placeholder = 'Rechercher : client, adversaire, référence…'; f.setAttribute('aria-label', 'Rechercher un autre dossier');
    f.autocomplete = 'off';
    const remplir = () => {
      const q = f.value.trim().toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, ''), garde = s.value;
      const lignes = mattersData.filter(x => !choices.has(x.id) && (!q || x.search.includes(q))).slice(0, 50);
      trouves.replaceChildren(...lignes.map(x => new Option(x.label + (x.adversaries?.length ? ' · c/ ' + x.adversaries.join(', ') : ''), x.id)));
      if (lignes.length && !trouves.isConnected) s.append(trouves);
      if (!lignes.length && q) trouves.replaceChildren(Object.assign(new Option('Aucun dossier trouvé', ''), {disabled: true}));
      if (!trouves.isConnected && q) s.append(trouves);
      s.size = Math.max(3, Math.min(8, s.options.length));
      if ([...s.options].some(o => o.value === garde)) s.value = garde;
      if (!choisi() && lignes.length === 1) { s.value = lignes[0].id; s.dataset.choix120 = '1'; }   // un seul dossier trouvé par la recherche
      etatBouton();
    };
    f.addEventListener('input', () => { loadMatters().then(remplir); });
    autre.addEventListener('toggle', () => { if (autre.open) { loadMatters().then(remplir); f.focus({preventScroll: true}); } });
    autre.append(el('summary', 'Autre dossier'), f);
    // « Créer un dossier » : client et intitulé ; le dossier est créé (registre des dossiers), puis la même demande repart dedans
    const creer = el('details', undefined, 'mission115-creer'); creer.dataset.cle = 'creer-dossier';
    const form = el('form', undefined, 'mission115-creer-form'); form.dataset.mission115Creer = '1';
    const champ = (nom, texte, requis) => { const l = el('label', texte + ' '), i = el('input'); i.name = nom; i.maxLength = 160; i.required = !!requis; i.autocomplete = 'off'; l.append(i); return l; };
    const ok = el('button', 'Créer le dossier et lancer'); ok.type = 'submit';
    form.append(champ('client', 'Client'), champ('titre', 'Intitulé du dossier', true), ok);
    creer.append(el('summary', 'Créer un dossier'), form);
    sorties.append(autre, creer);
    box.append(sorties);
    return box;
  }
  // 5.6.97 : identifiants de la demande, de la mission et du travail, horodatages et dernier état vérifié (5.6.115 : détail technique)
  function details(m) {
    const d = technique(el('details', undefined, 'mission5697-details')), dl = el('dl');
    const quand = v => { const x = new Date(v); return isNaN(x) ? '' : x.toLocaleString('fr-FR'); };
    [['Demande', m.request_key], ['Mission', m.id], ['Travail', m.job?.id ? 'n° ' + m.job.id + ' · ' + m.job.status : 'aucun pour l’instant'],
     ['Reçue le', quand(m.created)], ['Mise à jour', quand(m.updated)], ['Dernier état vérifié', (m.panneau?.libelle || m.label) + (m.verifie_a ? ' · ' + quand(m.verifie_a) : '')]]
      .forEach(([k, v]) => { if (v) dl.append(el('dt', k), el('dd', String(v))); });
    d.append(el('summary', 'Détails'), dl); return d;
  }
  // 5.6.115 (C3) : remplacement d'une carte sans mouvement : volets ouverts et position de défilement conservés
  const cleDetails = d => d.dataset.cle || (d.querySelector(':scope > summary')?.textContent || '').trim();
  const signature = m => JSON.stringify(m, (k, v) => (k === 'verifie_a' || k === 'duree' ? undefined : v));
  // 5.6.134 (essais 12 à 14) : ces trois cartes se lisent au serveur après avoir été posées. Celle qui est déjà ouverte est gardée, avec sa saisie, et relit ses
  // données ; la neuve lui cède sa place avant d'avoir rien demandé. Avant, la carte était blanche un instant et le fil sautait.
  function garderCartes134(zone, neuve) {
    ['.p117h', '.f118-carte', '.r118-carte'].forEach(nom => {
      const vives = [...zone.querySelectorAll(nom)].filter(x => x.recharger134);
      [...neuve.querySelectorAll(nom)].filter(x => x.recharger134).forEach((n, i) => {
        if (!vives[i]) return;
        n.cedee134 = true; n.replaceWith(vives[i]); vives[i].recharger134(n.mission134);
      });
    });
  }
  // 5.6.134 : une carte relue pendant une saisie garde le champ, le texte et le curseur ; avant, la suite de la frappe partait ailleurs
  const curseur134 = a => { try { return [a.selectionStart, a.selectionEnd]; } catch { return null; } };
  function reprendre134(a, pos) {
    a.focus({preventScroll: true});
    if (pos && pos[0] !== null && pos[0] !== undefined) { try { a.setSelectionRange(pos[0], pos[1]); } catch { /* champ sans curseur */ } }
  }
  window.axh134Saisie = (corps, redessiner) => {
    const champs = () => [...corps.querySelectorAll('input, select, textarea')], avant = champs(), k = avant.indexOf(document.activeElement);
    const a = avant[k], pos = a ? curseur134(a) : null;
    redessiner();
    const apres = champs(), b = apres[k];
    if (!a || !b || apres.length !== avant.length || b.tagName !== a.tagName || b.type !== a.type) return;
    if (!['radio', 'checkbox', 'file'].includes(a.type) && b.value !== a.value) { b.value = a.value; b.dispatchEvent(new Event('input', {bubbles: true})); }
    reprendre134(b, pos);
  };
  function remplacerCarte(zone, neuve) {
    const actif = zone.contains(document.activeElement) ? document.activeElement : null, pos = actif ? curseur134(actif) : null;
    const ouverts = new Set([...zone.querySelectorAll('details[open]')].map(cleDetails));
    const fermes = new Set([...zone.querySelectorAll('details:not([open])')].map(cleDetails));
    const defile = zone.matches('.mission115-detail-corps') ? zone : zone.closest('.ws-ai-body, .mission115-detail-corps');
    const haut = defile ? defile.scrollTop : 0;
    neuve.querySelectorAll('details').forEach(d => { const k = cleDetails(d); if (ouverts.has(k)) d.open = true; else if (fermes.has(k)) d.open = false; });
    // 5.6.134 : la réponse arrive et range le reste dans un pli : ce que la personne avait ouvert reste sous ses yeux
    neuve.querySelectorAll('details.v122-details').forEach(d => { const k = cleDetails(d); if (!ouverts.has(k) && !fermes.has(k) && d.querySelector('details[open]')) d.open = true; });
    garderCartes134(zone, neuve);
    zone.replaceChildren(neuve);
    if (actif && actif.isConnected && document.activeElement !== actif) reprendre134(actif, pos);
    if (defile && defile.scrollTop !== haut) defile.scrollTop = haut;
  }
  // 5.6.97 (B08) : cartes posées par le navigateur avant tout reçu : envoi en cours, refus confirmé, reçu incertain
  function carteProvisoire(code, libelle, instruction, texte, classe) {
    const c = el('article', undefined, 'mission567-card'); c.dataset.etat = code;
    c.append(el('div', libelle, 'mission567-state'), el('h3', extrait(instruction, 300)));
    if (texte) c.append(el('p', texte, classe || 'mission5697-geste'));
    window.AX108accueil?.recuProvisoire(code, c);   // 5.6.108 (lot A) : avant la réponse du serveur, l'absence de reçu est écrite
    return c;
  }
  function afficherProvisoire(c) { provisoire = true; current.replaceChildren(c); }
  // 5.6.13 : fil partagé texte–voix. Le rafraîchissement du résultat courant ne remplace jamais l'historique.
  function addTurn(instruction, text, channel, missionId, resultat) {
    if (!history) return;
    const turn = el('article', undefined, 'ws-ai-turn'); turn.append(el('p', (channel === 'voice' ? '🎙 ' : '✎ ') + instruction, 'ws-ai-turn-me'), resultat?.html && resultat.text ? riche134(resultat) : el('pre', text));   // 5.6.134 : mise en forme, sans signes « ** »
    if (missionId) turn.dataset.missionId = missionId;   // 5.6.119 (lot V) : masqué tant que la carte de cette mission montre déjà la réponse
    history.prepend(turn); while (history.children.length > 30) history.lastChild.remove();
  }
  // 5.6.115 (C3) : la carte n'est redessinée que si son contenu a changé, sans refermer ses volets ni déplacer le fil
  let suiviRapide = null; const relances = {};   // au plus 10 relectures rapides par mission (ensuite : le rythme habituel)
  const encoreRapide = id => (relances[id] = (relances[id] || 0) + 1) <= 10;
  function show(m, focus) {
    provisoire = false;
    const meme = !!m.id && current.firstElementChild?.dataset.missionId === m.id, sig = signature(m);
    currentMission = m; storage.set(m.id);
    if (!meme) { current.dataset.sig = sig; current.replaceChildren(card(m)); }
    else if (current.dataset.sig !== sig) { current.dataset.sig = sig; remplacerCarte(current, card(m)); }
    { const z = current.querySelector('[data-cle="duree"]'); if (z) window.axiorhubDuree135?.poser(z, m.job?.duree); }   // 5.6.135 : la carte n'est pas redessinée pour un temps qui passe
    if (current.contains(current.firstElementChild)) document.dispatchEvent(new CustomEvent('axiorhub:mission-affichee', {detail: {mission: m}}));   // 5.6.134 : document à côté, IA et outils employés (v56134-volet.js)
    note(m.panneau?.libelle || m.label, true);
    const choix = focus && m.state === 'decision' && current.querySelector('.mission567-choice');   // 5.6.97 : le choix attendu reçoit le focus, dans la vue du volet
    if (choix) { choix.closest('.mission5697-choix').scrollIntoView({block: 'nearest'}); choix.focus({preventScroll: true}); }
    const final = ['answered', 'verified', 'prepared', 'abstained', 'error', 'interrupted'].includes(m.state);
    if (final && shownStates[m.id] !== m.state) { shownStates[m.id] = m.state; if (m.context?.channel !== 'voice') addTurn(m.instruction, (m.result?.text || m.result?.message || m.label), 'text', m.id, m.result); }
    // 5.6.119 (lot V) : la note du fil qui répète la réponse affichée juste au-dessus (même mission) est masquée ; elle revient avec la carte suivante
    history?.querySelectorAll(':scope > .ws-ai-turn').forEach(t => { t.hidden = !!(m.result?.text || m.result?.path) && !!t.dataset.missionId && t.dataset.missionId === m.id; });
    // 5.6.19 : libellé stable (5.6.119, lot V : dans aria-label, le bouton est une flèche) ; l'état de la mission est dans la carte et la note
    // 5.6.115 (C2) : lancement passé en arrière-plan : la carte est relue tout de suite après, sans attendre le tour suivant
    if (m.state === 'creating' && !suiviRapide && encoreRapide('v' + m.id)) suiviRapide = setTimeout(() => { suiviRapide = null; refreshCurrent(); PM?.actualiser(true, true); }, 1200);
  }
  document.addEventListener('axiorhub:ecriture-finie', e => { if (String(e.detail?.cle || '') === 'travail:' + (currentMission?.job?.id || '')) refreshCurrent(); });   // 5.6.134 : la réponse contrôlée remplace aussitôt le texte provisoire
  // 5.6.115 (C3) : rien n'est redessiné pendant une saisie dans la carte (choix du dossier, recherche, création, question de l'acte)
  const enSaisie = zone => { const a = document.activeElement; return !!a && zone.contains(a) && a.matches('input, select, textarea, [contenteditable=""], [contenteditable="true"]'); };
  async function refreshCurrent() {
    const id = currentMission?.id || storage.get(); if (!id || document.hidden || sending || provisoire) return;
    const rev = revision;   // 5.6.97 (B08) : une réponse de suivi devenue ancienne ne remplace ni la carte courante ni le brouillon
    try {const m = await api('mission?id=' + encodeURIComponent(id)); if (rev !== revision || sending || provisoire || (currentMission && currentMission.id !== id)) return;
      // 5.6.97 : un choix de dossier en cours n'est pas effacé par le suivi tant que la demande attend ce choix
      if (enSaisie(current) || current.querySelector('[data-lancement115]') || (m.state === 'decision' && currentMission?.state === 'decision' && current.querySelector('.mission567-choice')?.value)) {currentMission = m; return;}
      show(m);}
    catch { /* Un autre compte ne récupère pas cette mission. */ }
  }
  window.axh567Suivre = refreshCurrent;   // 5.6.113 : la réponse d'Ordalie arrivée : la carte de la mission est relue tout de suite
  // 5.6.118 (lot L) : carte entière relue après un geste sur l'accord (Prendre en charge, Arrêter, extension) : le pied (paire Pause /
  // Reprendre) suit l'état relu par le serveur, dans le volet comme dans le détail de la page Missions
  window.axh567Relire = async id => {
    if (!id) return;
    try {
      const m = await api('mission?id=' + encodeURIComponent(id));
      if (current.firstElementChild?.dataset.missionId === m.id) show(m);
      if (PM) PM.recevoir(m);
    } catch { /* mission devenue inaccessible : rien n'est affiché à sa place */ }
  };
  function refreshList(force) { return PM ? PM.actualiser(force !== false) : Promise.resolve(); }   // 5.6.115 (C3) : page Missions, ligne par ligne
  function lireComposeur() {
    return {instruction: question.value.trim(), matter: matter.value, attachments: [...attachments], intent: intentSelect?.value || 'auto',
      autonomy:dock.querySelector('#ws-ai-autonomy').value, due: dock.querySelector('#ws-ai-due').value, context: {page: cfg.path || '/', selected_documents: selectedDocuments(), mission_id: currentMission?.matter === matter.value ? currentMission.id : '',
      mail_key: q.get('key') || '', ui: window.axiorhubIa5689?.contexte(), images56106: window.axh56106vision ? window.axh56106vision.pourEnvoi() : [],
      ecran56120: window.axiorhubEcran56120?.pourEnvoi(),   // 5.6.120 (lot PR, PR3) : carte affichée (question, aide, réponses non secrètes), seulement avec une demande
      thread_id: dock.dataset.h113Fil && (dock.dataset.h113Dossier || '') === matter.value ? dock.dataset.h113Fil : ''}, channel: inputChannel,   // 5.6.106 (lot I) : images ou pages jointes ; 5.6.113 (lot 1) : « Continuer ici »
      portee: dock.querySelector('#ws-ai-general')?.getAttribute('aria-pressed') === 'true' ? 'general' : '',   // 5.6.96 (R01) : mode Général
      forcages: window.AX119F ? window.AX119F.lire() : null};   // 5.6.119 (lot E1) : IA, compétences ou connecteurs forcés (roue crantée)
  }
  const empreinte = p => JSON.stringify([p.instruction, p.matter, p.attachments, p.intent, p.autonomy, p.due, p.channel, p.portee, p.context?.mail_key || '', p.context?.thread_id || '', p.forcages || null]);   // 5.6.113 : suite d'une discussion ou nouvelle = deux envois distincts ; 5.6.119 (lot E1) : choix forcés
  const gele = p => Object.freeze({...p, attachments: Object.freeze([...p.attachments]), context: Object.freeze({...p.context})});
  // 5.6.97 (B08) : « nouvelle » = le composeur, avec une NOUVELLE clé (sauf s'il est identique à la tentative incertaine : même clé, aucun doublon) ;
  // « reprendre » = l'ancienne tentative, inchangée, même clé. Un refus confirmé libère la clé ; un reçu incertain propose les deux gestes.
  async function envoyer(mode) {
    if (sending || uploadBusy) return;
    avertissementDurable('');
    let payload;
    if (mode === 'reprendre') { if (!tentativeIncertaine) return; payload = tentativeIncertaine.payload; }
    else {
      const champs = lireComposeur(); if (!champs.instruction) {note('Décrivez le résultat attendu.'); question.focus({preventScroll: true}); return;}
      // 5.6.120 (lot PR, PR3) : « Retiens 120 000 euros » ou « oui » s'adresse à la carte affichée : la valeur y est PROPOSÉE (ou retenue sur « oui »), rien ne part
      const pourLaCarte = window.axiorhubEcran56120?.intercepter(champs.instruction, 'texte');
      if (pourLaCarte) {question.value = ''; question.dispatchEvent(new Event('input')); note(pourLaCarte); return;}
      if (tentativeIncertaine && empreinte(champs) === tentativeIncertaine.empreinte) payload = tentativeIncertaine.payload;   // même demande : même choix, même clé
      else {
        // 5.6.118 (lot L, décision 4) : « Refuser » de 3 s AVANT l'envoi quand l'assistant passe par Unsloth (une fois par conversation ; le
        // serveur dit s'il faut l'afficher). Pendant ces 3 s rien n'est parti : Envoyer est verrouillé, le texte reste dans le champ.
        sending = true; send.disabled = true; ++revision;   // un suivi lancé avant ce geste ne remplace plus la carte
        afficherProvisoire(carteProvisoire('envoi', 'Envoi en cours', champs.instruction, 'Transmission au serveur… Le texte reste dans le champ tant que le serveur n’a pas confirmé la réception.'));
        let outils = '';
        try { outils = window.AX118 ? await window.AX118.avantEnvoi({dossier: champs.matter, fil: champs.context.thread_id, forcage: window.AX119F ? window.AX119F.cleModele() : ''}) : ''; }   // 5.6.119 (lot E3) : modèle forcé (confirmation Unsloth)
        finally { sending = false; }
        payload = gele({...champs, context: {...champs.context, ...(['accepte', 'refuse'].includes(outils) ? {outils118: outils} : {})}, request_key: token()});
      }
    }
    const ancienne = tentativeIncertaine && tentativeIncertaine.payload !== payload ? tentativeIncertaine : null;
    const rev = ++revision; sending = true; send.disabled = true; enCours(true);
    afficherProvisoire(carteProvisoire('envoi', 'Envoi en cours', payload.instruction, 'Transmission au serveur… Le texte reste dans le champ tant que le serveur n’a pas confirmé la réception.'));
    note('Envoi en cours…', true);
    try {
      // 5.6.80 : si l'IA tarde, les passages trouvés sans modèle s'affichent après 4 s
      const asked = payload.instruction, scope5680 = payload.matter;
      setTimeout(() => {if (currentMission && ['creating','queued','running'].includes(currentMission.state)) window.axiorhubPassages?.(asked, scope5680, current);}, 4000);
      const m = await api('mission/create', payload);
      if (rev !== revision) return;
      tentativeIncertaine = null; memoIncertaine.set(null);
      if (question.value.trim() === payload.instruction) { question.value = ''; inputChannel = 'text'; }   // reçue : le texte passe dans la carte
      dock.dispatchEvent(new CustomEvent('ax108:recu', {detail: {id: m.id || ''}}));   // 5.6.108 (lot A) : le brouillon gardé n'est effacé qu'au reçu
      attachments = []; file.value = ''; renderFiles(); if (plan) plan.hidden = true; show(m, true); refreshList();
      if (ancienne) avertirAncienne(ancienne);
    } catch (e) {
      if (rev !== revision) return;
      if (e.incertain) {
        if (!tentativeIncertaine || tentativeIncertaine.payload !== payload) tentativeIncertaine = {payload, empreinte: empreinte(payload)};
        memoIncertaine.set(payload); afficherIncertain(e);
      } else {
        if (tentativeIncertaine?.payload === payload) { tentativeIncertaine = null; memoIncertaine.set(null); }
        afficherProvisoire(carteProvisoire('refusee', 'Refusée', payload.instruction, e.message + ' Rien n’a été enregistré : corrigez le texte puis envoyez à nouveau (nouvelle demande).', 'warn'));
        note('Refusée : ' + e.message); question.focus({preventScroll: true});
      }
    } finally {sending = false; send.disabled = uploadBusy; enCours(false);}   // 5.6.119 (lot V) : libellé dans aria-label, jamais réécrit
  }
  function afficherIncertain(e) {
    const t = tentativeIncertaine, c = carteProvisoire('incertaine', 'Envoi à vérifier', t.payload.instruction,
      e.message + ' La demande a peut-être été reçue. Vérifiez-la avant d’en envoyer une autre : la vérification ne crée jamais de doublon.', 'warn');
    const reprendre = el('button', 'Vérifier / reprendre l’ancienne demande « ' + extrait(t.payload.instruction, 60) + ' »'); reprendre.type = 'button'; reprendre.dataset.aiReprendre = '1';
    const modifiee = el('button', 'Envoyer la demande modifiée', 'ghost'); modifiee.type = 'button'; modifiee.dataset.aiModifiee = '1';
    const maj = () => { if (!modifiee.isConnected) { question.removeEventListener('input', maj); return; } modifiee.hidden = empreinte(lireComposeur()) === t.empreinte; };
    c.append(reprendre, ' ', modifiee); afficherProvisoire(c);
    maj(); question.addEventListener('input', maj);
    note('Envoi à vérifier : ' + e.message);
  }
  // 5.6.118 : l'avertissement reste affiché au-dessus de la carte jusqu'au prochain envoi (la ligne d'état, souvent masquée, était
  // aussitôt réécrite par le suivi de la mission : l'avertissement pouvait ne jamais être vu)
  function avertissementDurable(texte) {
    let a = dock.querySelector('[data-ai-ancienne-recue]');
    if (!texte) { if (a) a.remove(); return; }
    if (!a) {
      a = el('article', undefined, 'mission567-card'); a.dataset.aiAncienneRecue = '1'; a.dataset.etat = 'avertissement'; a.setAttribute('role', 'alert');
      current.before(a);
    }
    a.replaceChildren(el('p', texte, 'warn'));
  }
  async function avertirAncienne(ancienne) {   // 5.6.97 (B08) : la demande modifiée part avec une nouvelle clé ; l'ancienne, si elle a été reçue, est signalée
    let texte;
    try {
      const data = await api('missions');
      const recue = (data.missions || []).find(x => x.request_key === ancienne.payload.request_key);
      if (recue) texte = 'Attention : l’ancienne demande « ' + extrait(ancienne.payload.instruction, 60) + ' » avait aussi été reçue (' + (recue.panneau?.libelle || recue.label) + '). Annulez-la dans Missions si elle n’est plus utile.';
    } catch { texte = 'L’ancienne demande n’a pas pu être vérifiée : consultez Missions.'; }
    if (texte) { note(texte); avertissementDurable(texte); }
  }
  send.addEventListener('click', () => envoyer('nouvelle'));
  // 5.6.119 (lot V) : envoi en cours visible sur le bouton rond (flèche grisée, roue d'attente) et annoncé (aria-busy)
  function enCours(oui) { send.setAttribute('aria-busy', oui ? 'true' : 'false'); send.classList.toggle('v119-occupe', !!oui); }
  // 5.6.124 (lot 8) : liste des IA chargée à l'ouverture seulement ; relance = nouvelle mission montrée à la place, l'ancienne gardée
  document.addEventListener('toggle', event => { const d = event.target; if (d.matches?.('details.q124-relance') && d.open) relanceFormulaire124(d); }, true);
  document.addEventListener('submit', async event => {
    const f = event.target.closest('.q124-form'); if (!f) return;
    event.preventDefault();
    const b = f.querySelector('[data-q124-relancer]'); if (!b || b.disabled) return; b.disabled = true; note('Relance en cours…', true);
    try {
      const m = await api('mission/control', {id: b.dataset.q124Relancer, action: 'relancer', modele: f.elements.modele.value, effort: f.elements.effort.disabled ? '' : f.elements.effort.value});
      show(m); if (PM) PM.recevoir(m, true); await refreshList();
    } catch (e) { note(e.message); b.disabled = false; }
  });
  document.addEventListener('click', async event => {
    const ouvrir124 = event.target.closest('[data-q124-ouvrir]');
    if (ouvrir124) { try { const m = await api('mission?id=' + encodeURIComponent(ouvrir124.dataset.q124Ouvrir)); show(m); if (PM) PM.recevoir(m, true); } catch (e) { note(e.message); } return; }
    const confirmer = event.target.closest('[data-recherche-confirmer]');   // 5.6.96 (R03) : confirmation explicite, un seul envoi
    if (confirmer) {
      if (confirmer.disabled) return; confirmer.disabled = true;
      try { const m = await api('mission/create', {request_key: token(), instruction: confirmer.dataset.rechercheInstruction, confirmer_recherche: confirmer.dataset.rechercheConfirmer,
        matter: '', attachments: [], intent: 'auto', autonomy: dock.querySelector('#ws-ai-autonomy').value, due: '', context: {page: cfg.path || '/'}, channel: 'text'});
        show(m); refreshList(); }
      catch (e) { confirmer.disabled = false; note(e.message); }
      return;
    }
    const reessai = event.target.closest('[data-mission-reessayer]');   // 5.6.119 (lot V) : même demande, nouvelle clé, un seul envoi par clic
    if (reessai) { await reessayer(reessai); return; }
    if (event.target.closest('[data-ai-reprendre]')) { envoyer('reprendre'); return; }   // 5.6.97 (B08)
    if (event.target.closest('[data-ai-modifiee]')) { envoyer('nouvelle'); return; }
    const rule = event.target.closest('[data-rule-decide]');
    if (rule) { rule.disabled = true; try { const v = await api('rule/decide', {id: rule.dataset.ruleDecide, action: rule.dataset.ruleAction}); note(v.message); rule.closest('p')?.remove(); } catch (e) { note(e.message); rule.disabled = false; } return; }
    const b = event.target.closest('[data-mission-control]'); if (!b || b.disabled) return;
    const c = b.closest('[data-mission-id]'), choix = c.querySelector('.mission567-choice'), action = b.dataset.missionControl;
    const dossier = b.dataset.matter || (action === 'resolve' && choix?.dataset.choix120 === '1' ? choix.value : '') || '';
    if (action === 'resolve' && !dossier) {
      const msg = 'Choisissez d’abord le dossier dans la liste (un clic sur son nom), puis « Lancer dans ce dossier ».';
      const aide = c.querySelector('.mission120-aide'); if (aide) { aide.textContent = msg; aide.hidden = false; }
      note(msg); choix?.focus({preventScroll: true}); return;
    }
    if (b.dataset.paire118) { await basculer(c, b, action); return; }   // 5.6.118 (lot L) : paire unique Pause / Reprendre
    await controler(c, b, action, dossier);
  });
  // 5.6.119 (lot V) : « Réessayer » d'une lecture de courriels partielle ou impossible : la même instruction repart comme une NOUVELLE demande
  // (nouvelle clé), dans le même dossier et la même portée (mode Général compris), sans pièce jointe ni suite de discussion ; la nouvelle
  // carte remplace l'ancienne dans le volet, et la page Missions la reçoit aussitôt
  async function reessayer(b) {
    if (b.disabled || sending) return;
    b.disabled = true; const rev = ++revision; note('Nouvel essai…', true);
    const dansVolet = current.contains(b);
    try {
      const m = await api('mission/create', {request_key: token(), instruction: b.dataset.instruction || '', matter: b.dataset.matter || '', attachments: [],
        intent: 'auto', autonomy: dock.querySelector('#ws-ai-autonomy')?.value || 'prepare', due: '', channel: 'text', portee: b.dataset.portee || '',
        context: {page: cfg.path || '/', selected_documents: [], mail_key: b.dataset.mailKey || ''}});
      if (rev === revision && (dansVolet || !PM)) show(m, true);
      if (PM) PM.recevoir(m, true);
      await refreshList();
    } catch (e) { note(e.message); b.disabled = false; }
  }
  // 5.6.115 (C2) : « Lancement en cours… » affiché au premier clic ; toute la zone du choix est verrouillée jusqu'à la réponse (pas de second clic)
  async function controler(c, b, action, dossier) {
    const zone = ['resolve', 'rattacher'].includes(action) ? (b.closest('.mission5697-choix, .mission115-possible') || b.parentElement) : null;
    const attente = zone ? el('p', action === 'rattacher' ? 'Relance dans le dossier en cours…' : 'Lancement en cours…', 'mission115-lancement') : null;
    if (zone) { attente.setAttribute('role', 'status'); zone.dataset.lancement115 = '1'; zone.querySelectorAll('button, select, input').forEach(x => { x.disabled = true; }); zone.append(attente); note(attente.textContent, true); }
    b.disabled = true; const rev = ++revision;   // 5.6.97 (B08) : un suivi lancé avant ce geste ne remplace pas son résultat
    const dansVolet = current.contains(c);
    try {
      const m = await api('mission/control', {id: c.dataset.missionId, action, matter: dossier});
      if (rev === revision && (currentMission?.id === m.id || (action === 'rattacher' && dansVolet))) show(m);
      if (PM) { PM.recevoir(m, action === 'rattacher'); if (action === 'rattacher') PM.recevoir(await api('mission?id=' + encodeURIComponent(c.dataset.missionId))); }
      await refreshList();
    } catch (e) {
      note(e.message);
      if (zone) { delete zone.dataset.lancement115; attente.remove(); zone.querySelectorAll('button, select, input').forEach(x => { x.disabled = false; }); const s = zone.querySelector('.mission567-choice'), l = zone.querySelector('[data-mission-control="resolve"]:not([data-matter])'); if (l && s) l.disabled = !s.value; }
    } finally { if (!zone) b.disabled = false; }
  }
  // 5.6.115 (C1) : « Créer un dossier » : client et intitulé, création par le registre des dossiers, puis la même demande repart dedans
  document.addEventListener('submit', async event => {
    const form = event.target.closest('[data-mission115-creer]'); if (!form) return;
    event.preventDefault();
    const c = form.closest('[data-mission-id]'), titre = form.elements.titre.value.trim(), client = form.elements.client.value.trim(), bouton = form.querySelector('button[type=submit]');
    if (!titre) { note('Indiquez l’intitulé du dossier.'); form.elements.titre.focus({preventScroll: true}); return; }
    if (bouton.disabled) return; bouton.disabled = true;
    form.dataset.cle = form.dataset.cle || ('mission115-' + token().replace(/[^A-Za-z0-9]/g, '').slice(0, 32));   // même clé si l'avocat reclique : un seul dossier
    note('Création du dossier…', true);
    try {
      const r = await fetch(prefix + '/api440/m57/dossiers', {method: 'POST', credentials: 'same-origin', headers: {'Content-Type': 'application/json', 'X-CSRF-Token': csrf},
        body: JSON.stringify({titre, client, client_etat: client ? 'identifie' : 'a_identifier', cle: form.dataset.cle})});
      let v = null; try { v = await r.json(); } catch {}
      if (!r.ok || !v?.id) throw new Error((v && (Object.values(v.champs || {})[0] || v.message || v.error)) || 'Le dossier n’a pas été créé.');
      mattersLoaded = false;   // le nouveau dossier figure dans la prochaine recherche
      bouton.disabled = false;
      await controler(c, bouton, 'resolve', v.id);
    } catch (e) { note(e.message); bouton.disabled = false; }
  });
  // 5.6.115 (E3, C3) : page Missions — liste compacte à gauche (une ligne par mission), détail à droite (même carte que le volet), filtres
  // en haut, pied d'actions toujours visible. Mise à jour ligne par ligne et seulement si son contenu change ; volets ouverts et positions
  // de défilement gardés ; rien n'est redessiné pendant une saisie ; interrupteur personnel « Actualisation automatique ».
  PM = (() => {
    const page = document.querySelector('[data-mission115-page]'); if (!page) return null;
    const liste = page.querySelector('#mission567-list'), corps = page.querySelector('.mission115-detail-corps');
    const memo = {get: k => {try {return sessionStorage.getItem(k);} catch {return null;}}, set: (k, v) => {try {sessionStorage.setItem(k, v);} catch {}}};
    const cleChoix = 'axiorhub115-mission:' + prefix, cleFiltre = 'axiorhub115-filtre:' + prefix;
    const FILTRE = {a_relire: ['a_relire'], en_cours: ['en_cours'], non_terminees: ['en_cours', 'a_reprendre']};
    let donnees = []; try { donnees = JSON.parse(document.querySelector('#mission115-donnees')?.textContent || '[]'); } catch {}
    const parId = new Map(donnees.map(m => [m.id, m]));
    let choisie = '', filtre = FILTRE[memo.get(cleFiltre)] ? memo.get(cleFiltre) : 'toutes', auto = page.dataset.auto !== '0', occupe = false, clavier = 0;
    // même gabarit que web567.ligne (serveur)
    function ligne(m) {
      const l = m.ligne115 || {}, li = el('li', undefined, 'mission115-ligne'), b = el('button', undefined, 'mission115-choisir'), meta = el('span', undefined, 'mission115-meta'), t = el('time', l.date || '');
      li.dataset.missionId = m.id; li.dataset.etat = l.code || ''; li.dataset.filtre = l.filtre || 'close'; li.dataset.sig = JSON.stringify(l);
      b.type = 'button'; b.setAttribute('aria-pressed', String(m.id === choisie)); t.setAttribute('datetime', l.quand || '');
      meta.append(el('span', l.dossier || '', 'mission115-dossier'), el('span', l.etat || '', 'mission115-etat'), t);
      b.append(el('span', l.demande || '', 'mission115-demande'), meta); li.append(b); return li;
    }
    function majLigne(li, m) {   // sur place : le bouton (et le focus qu'il porte) reste le même
      const n = ligne(m); li.dataset.etat = n.dataset.etat; li.dataset.filtre = n.dataset.filtre; li.dataset.sig = n.dataset.sig;
      li.firstElementChild.replaceChildren(...n.firstElementChild.childNodes);
    }
    const visible = li => !FILTRE[filtre] || FILTRE[filtre].includes(li.dataset.filtre);
    function comptes() {
      page.querySelectorAll('[data-filtre115]').forEach(b => {
        const cats = FILTRE[b.dataset.filtre115], n = String([...parId.values()].filter(m => !cats || cats.includes(m.ligne115?.filtre)).length), x = b.querySelector('.mission115-compte');
        b.setAttribute('aria-pressed', String(b.dataset.filtre115 === filtre)); if (x && x.textContent !== n) x.textContent = n;
      });
    }
    function appliquerFiltre() { liste.querySelectorAll(':scope > li').forEach(li => { const v = visible(li); if (li.hidden === v) li.hidden = !v; }); comptes(); }
    function marquer() { liste.querySelectorAll(':scope > li').forEach(li => { const v = String(li.dataset.missionId === choisie), b = li.firstElementChild; if (b.getAttribute('aria-pressed') !== v) b.setAttribute('aria-pressed', v); }); }
    function afficher(id, garder) {
      const m = parId.get(id); if (!m) return;
      if (choisie !== id) { choisie = id; memo.set(cleChoix, id); marquer(); }
      const sig = signature(m), meme = corps.firstElementChild?.dataset.missionId === id;
      if (meme && corps.dataset.sig === sig) return;
      if (meme && garder && enSaisie(corps)) return;   // saisie en cours dans la carte : rien n'est redessiné
      corps.dataset.sig = sig;
      if (meme) remplacerCarte(corps, card(m, {page: true})); else { corps.replaceChildren(card(m, {page: true})); corps.scrollTop = 0; }
    }
    function premier() { const li = [...liste.querySelectorAll(':scope > li')].find(x => !x.hidden); if (li) afficher(li.dataset.missionId); }
    function ramener(li) { if (!li) return; const h = liste.clientHeight; if (li.offsetTop < liste.scrollTop || li.offsetTop + li.offsetHeight > liste.scrollTop + h) liste.scrollTop = Math.max(0, li.offsetTop - h / 3); }
    function majListe(missions) {
      const vus = new Set(), haut = liste.scrollTop; let avant = null, decalage = 0;
      // 5.6.118 (lot G) : ancre = première ligne visible ; les lignes au-dessus peuvent changer de hauteur (états qui avancent, polices du
      // système) : la ligne ancre est remise exactement où elle était, sans dépendre de l'ancrage de défilement du navigateur
      // la mission choisie, si elle est dans la vue, est l'ancre : c'est la ligne que l'on regarde (sous Linux, les lignes visibles au-dessus
      // d'elle changent aussi de hauteur quand leur état avance : l'ancre « première ligne visible » la laissait monter, GitHub run 47630299664)
      const lis = [...liste.querySelectorAll(':scope > li')].filter(x => !x.hidden);
      const elue = choisie ? lis.find(x => x.dataset.missionId === choisie && x.offsetTop >= haut && x.offsetTop < haut + liste.clientHeight) : null;
      const ancre = elue || lis.find(x => x.offsetTop + x.offsetHeight > haut), ecartAncre = ancre ? ancre.offsetTop - haut : 0;
      missions.forEach(m => {
        vus.add(m.id); parId.set(m.id, m);
        let li = liste.querySelector(':scope > li[data-mission-id="' + CSS.escape(m.id) + '"]');
        if (li) { if (li.dataset.sig !== JSON.stringify(m.ligne115 || {})) majLigne(li, m); }
        else {
          li = ligne(m); li.hidden = !visible(li);
          const ref = avant ? avant.nextElementSibling : liste.firstElementChild; liste.insertBefore(li, ref);
          if (ref && li.offsetTop <= haut) decalage += li.offsetHeight;   // ligne ajoutée au-dessus de la vue : la vue ne bouge pas
        }
        avant = li;
      });
      liste.querySelectorAll(':scope > li').forEach(li => { if (!vus.has(li.dataset.missionId)) { if (li.offsetTop < haut) decalage -= li.offsetHeight; parId.delete(li.dataset.missionId); li.remove(); } });
      appliquerFiltre();
      if (ancre && ancre.isConnected && !ancre.hidden) { const cible = Math.max(0, ancre.offsetTop - ecartAncre); if (Math.abs(liste.scrollTop - cible) > 1) liste.scrollTop = cible; }
      else if (decalage) liste.scrollTop = haut + decalage;
      marquer();
    }
    async function actualiser(force, detailSeul) {
      if (!force && (!auto || document.hidden)) return;
      if (!force && (enSaisie(page) || Date.now() - clavier < 5000)) return;   // saisie, ou déplacement au clavier dans la liste : rien ne bouge
      if (occupe) return; occupe = true;
      try {
        if (detailSeul && choisie) { recevoir(await api('mission?id=' + encodeURIComponent(choisie))); return; }
        const data = await api('missions'); majListe(data.missions || []);
        if (choisie && parId.has(choisie)) afficher(choisie, true); else premier();
      } catch (e) { if (force) note(e.message); } finally { occupe = false; }
    }
    function recevoir(m, choisir) {   // mission rendue par une action (Lancer, Relancer, Rattacher) : sa ligne et son détail, sans attendre
      if (!m?.id || !m.ligne115) return;
      const li = liste.querySelector(':scope > li[data-mission-id="' + CSS.escape(m.id) + '"]');
      parId.set(m.id, m);
      if (li) majLigne(li, m); else { const n = ligne(m); liste.prepend(n); if (liste.scrollTop > 0) liste.scrollTop += n.offsetHeight; }
      appliquerFiltre();
      if (choisir || m.id === choisie) afficher(m.id, true);
      if (m.state === 'creating' && m.id === choisie && encoreRapide('p' + m.id)) setTimeout(() => actualiser(true, true), 1200);
    }
    function choisir(id) {   // ancre « #mission-<id> » (lien « Retrouver dans Missions »), lue une fois par v56108-accueil.js
      if (!parId.has(id)) return false;
      const li = liste.querySelector(':scope > li[data-mission-id="' + CSS.escape(id) + '"]');
      if (li && li.hidden) { filtre = 'toutes'; appliquerFiltre(); }
      afficher(id); ramener(li); li?.classList.add('ax108-cible'); return true;
    }
    liste.querySelectorAll(':scope > li').forEach(li => { const m = parId.get(li.dataset.missionId); if (m) li.dataset.sig = JSON.stringify(m.ligne115 || {}); });
    liste.addEventListener('click', e => { const b = e.target.closest('.mission115-choisir'); if (b) afficher(b.closest('li').dataset.missionId); });
    liste.addEventListener('keydown', e => {   // flèches : ligne précédente ou suivante (le détail suit)
      clavier = Date.now();
      if (!['ArrowDown', 'ArrowUp'].includes(e.key)) return;
      const lignes = [...liste.querySelectorAll(':scope > li:not([hidden])')], i = lignes.findIndex(x => x.contains(document.activeElement));
      const cible = lignes[Math.max(0, Math.min(lignes.length - 1, i + (e.key === 'ArrowDown' ? 1 : -1)))]; if (!cible) return;
      e.preventDefault(); cible.firstElementChild.focus({preventScroll: true}); ramener(cible); afficher(cible.dataset.missionId);
    });
    page.querySelectorAll('[data-filtre115]').forEach(b => b.addEventListener('click', () => {
      filtre = b.dataset.filtre115; memo.set(cleFiltre, filtre); appliquerFiltre();
      const li = liste.querySelector(':scope > li[data-mission-id="' + CSS.escape(choisie) + '"]');
      if (!li || li.hidden) premier();
    }));
    const interrupteur = page.querySelector('[data-mission115-auto]');
    interrupteur?.addEventListener('change', async () => {
      const voulu = interrupteur.checked;
      try { auto = (await api('auto', {auto: voulu})).auto === true; page.dataset.auto = auto ? '1' : '0';
        note(auto ? 'Actualisation automatique activée.' : 'Actualisation automatique arrêtée : « Actualiser » reste disponible.'); }
      catch (e) { interrupteur.checked = !voulu; note(e.message); }
    });
    page.querySelector('[data-mission115-actualiser]')?.addEventListener('click', () => actualiser(true));
    // « Retirer de la liste » (v5636) retire la carte du détail : la liste est relue et la mission suivante affichée
    new MutationObserver(() => { if (!corps.querySelector('.mission567-card')) { corps.dataset.sig = ''; choisie = ''; actualiser(true); } }).observe(corps, {childList: true});
    // la page tient dans l'écran : hauteur restante mesurée (seules la liste et le détail défilent) ; sous 850 px, hauteur naturelle
    const ajuster = () => {
      if (window.matchMedia('(max-width: 849.98px)').matches) { page.style.removeProperty('--m115-hauteur'); return; }
      const h = Math.max(320, Math.floor(window.innerHeight - (page.getBoundingClientRect().top + (window.scrollY || 0)) - 12));
      page.style.setProperty('--m115-hauteur', h + 'px');
      const deborde = document.documentElement.scrollHeight - window.innerHeight;
      if (deborde > 0 && h - deborde >= 320) page.style.setProperty('--m115-hauteur', (h - deborde) + 'px');
    };
    ajuster(); window.addEventListener('resize', ajuster);
    appliquerFiltre();
    const garde = memo.get(cleChoix);
    if (garde && parId.has(garde)) { const li = liste.querySelector(':scope > li[data-mission-id="' + CSS.escape(garde) + '"]'); if (li && li.hidden) { filtre = 'toutes'; appliquerFiltre(); } afficher(garde); ramener(li); }
    else premier();
    window.AX115missions = {choisir, actualiser};
    return {actualiser, recevoir, choisir};
  })();
  function stopAudio() {window.axiorhubVoix?.stop(); if (liveAudio) {liveAudio.pause(); liveAudio.src = ''; liveAudio = null;} if (audioURL) {URL.revokeObjectURL(audioURL); audioURL = '';}}
  async function read(text) {
    stopAudio(); if (!text) {note('Aucun texte à lire.'); return;} note('Préparation de la lecture vocale…', true);
    // 5.6.94 (V03, V05) : lecture commune (Brindille dans le navigateur, sinon voix du serveur), phrase par phrase, coupée par « Arrêter »
    if (window.axiorhubVoix) {try {await window.axiorhubVoix.speak(text, {matter: matter.value, note});} catch (e) {note(e.message);} return;}
    try {
      const response = await fetch(prefix + '/api440/m567/speech', {method: 'POST', credentials: 'same-origin',
        headers: {'Content-Type': 'application/json', 'X-CSRF-Token': csrf}, body: JSON.stringify({text,matter:matter.value})});
      if (!response.ok) {const error = await response.json(); throw new Error(error.message || error.error);}
      audioURL = URL.createObjectURL(await response.blob()); liveAudio = new Audio(audioURL);
      liveAudio.onended = stopAudio; await liveAudio.play(); note('Lecture vocale. Pause, reprise et arrêt sont disponibles.', true);
    } catch (e) {stopAudio(); note(e.message);}
  }
  document.querySelectorAll('[data-briefing567]').forEach(b => b.addEventListener('click', async () => {
    b.disabled = true; try {const brief = await api('briefing'); current.replaceChildren(el('pre', brief.text)); await read(brief.text);} catch (e) {note(e.message);} finally {b.disabled = false;}
  }));
  dock.querySelector('[data-read567]').addEventListener('click', () => read(currentMission?.result?.text || current.textContent));
  dock.querySelector('[data-audio-pause567]').addEventListener('click', () => {if (window.axiorhubVoix?.speaking()) {window.axiorhubVoix.togglePause(); return;} if (liveAudio) liveAudio.paused ? liveAudio.play().catch(e => note(e.message)) : liveAudio.pause();});
  dock.querySelector('[data-audio-stop567]').addEventListener('click', stopAudio);
  dock.querySelector('#ws-ai-clear')?.addEventListener('click', () => {   // 5.6.19 : effacer l'affichage, pas l'historique des missions ; 5.6.113 : « Supprimer » est dans Historique
    stopAudio(); current.replaceChildren(); history.replaceChildren(); currentMission = null; storage.set(''); shownStates = {}; revision++; provisoire = false; tentativeIncertaine = null; memoIncertaine.set(null);
    window.axh113ArreterSuite?.('');
    note('Affichage effacé : rien n’est supprimé. La discussion reste dans Historique, les missions dans Outils › Missions.');
  });
  dock.querySelector('#ws-ai-dictate')?.addEventListener('click', async event => {
    const button = event.currentTarget; stopAudio();
    if (recorder && recorder.state !== 'inactive') {recorder.stop(); return;}
    if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {note('Microphone indisponible dans ce navigateur.'); return;}
    let stream;
    try {
      stream = await (window.axiorhubMic ? window.axiorhubMic.stream('dictee', {audio: true}) : navigator.mediaDevices.getUserMedia({audio: true}));   // 5.6.94 (V07) : voix isolée par Alkove
      const mime = ['audio/webm;codecs=opus', 'audio/ogg;codecs=opus', 'audio/mp4'].find(m => MediaRecorder.isTypeSupported(m));
      const rec = new MediaRecorder(stream, mime ? {mimeType: mime} : {}), chunks = []; let bytes = 0;
      recorder = rec; const timeout = setTimeout(() => {if (rec.state !== 'inactive') rec.stop();}, 60000);
      rec.ondataavailable = e => {chunks.push(e.data); bytes += e.data.size; if (bytes > 8000000 && rec.state !== 'inactive') rec.stop();};
      rec.onstop = async () => {
        clearTimeout(timeout); stream.getTracks().forEach(t => t.stop()); recorder = null; button.textContent = '🎙 Dicter'; window.axiorhubPilot.setMic(false);
        if (hiddenExit || bytes > 8000000) {if (bytes > 8000000) note('Dictée trop volumineuse : recommencez plus brièvement.'); return;}
        try {
          note('Transcription locale…', true); const r = await fetch(prefix + '/dictation', {method: 'POST', credentials: 'same-origin',
            body: new Blob(chunks, {type: rec.mimeType}), headers: {'Content-Type': rec.mimeType.split(';')[0], 'X-CSRF-Token': csrf}});
          const data = await r.json(); if (!r.ok || !data.text) throw new Error(data.error || 'Transcription non obtenue.');
          let text = data.text, corrections = 0;
          for (const term of profile.lexicon || []) {
            const escaped = term.heard.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
            const pattern = new RegExp('(?<![\\p{L}\\p{N}])' + escaped + '(?![\\p{L}\\p{N}])', 'giu');
            text = text.replace(pattern, () => {corrections++; return term.written;});
          }
          question.value += (question.value ? '\n' : '') + text; inputChannel = 'voice'; question.focus({preventScroll: true}); schedulePlan();
          note('Transcription visible, à rectifier si nécessaire. ' + (corrections ? corrections + ' correction(s) du lexique appliquée(s). ' : '') + 'La mission ne démarre qu’à votre demande.');
        } catch (e) {note(e.message);}
      };
      rec.start(1000); button.textContent = '⏹ Arrêter la dictée'; window.axiorhubPilot.setMic(true); note('Microphone actif. La voix utilise les mêmes droits que le texte.' + (stream.axiorhubNote ? ' ' + stream.axiorhubNote : ''));
    } catch (e) {stream?.getTracks().forEach(t => t.stop()); note('Microphone non démarré : ' + e.message);}
  });
  // 5.6.13 : état de conversation partagé entre le texte et la voix (dossier, pièces jointes, courriel, mission courante, fil)
  const mic = dock.querySelector('#ws-ai-mic');
  // 5.6.80 : un clic fait pendant le chargement (v5680.js) a déjà ouvert le panneau : on termine son ouverture
  if (!dock.hidden && !embedded && window.__axPending) {launcher.setAttribute('aria-expanded', 'true'); question.focus({preventScroll: true}); refreshCurrent(); loadMatters();}
  window.axiorhubPilot = {
    matter: () => matter.value, attachments: () => [...attachments], mailKey: () => q.get('key') || '',
    selectedDocuments, current: () => currentMission, addTurn, show, note,
    setMic(active) { if (mic) mic.hidden = !active; }
  };
  mic?.querySelector('#ws-ai-mic-stop')?.addEventListener('click', stopVoice);
  const preferences = document.querySelector('#assistant567-preferences');
  preferences?.addEventListener('submit', async event => {
    event.preventDefault(); const f = new FormData(preferences), output = document.querySelector('#assistant567-preferences-status');
    const lexicon = String(f.get('lexicon') || '').split('\n').filter(x => x.trim()).map(x => {const at = x.indexOf('='); if(at<1) return {heard:'',written:''}; return {heard: x.slice(0, at).trim(), written: x.slice(at + 1).trim()};});
    try {profile = await api('profile', {name: f.get('name'), tone: f.get('tone'), length: f.get('length'), initiative:f.get('initiative'), speech_enabled: f.has('speech_enabled'),
      // 5.6.94 : sur Paramètres › Voix, la vitesse se règle dans la section Voix ; son absence ne la remet pas à 0,7
      discreet: f.has('discreet'), ...(f.has('speech_rate') ? {speech_rate: Number(f.get('speech_rate'))} : {}), lexicon}); output.textContent = 'Préférences enregistrées.';}
    catch (e) {output.textContent = e.message;}
  });
  window.axiorhubProfile567 = api('profile');   // 5.6.9 : une seule lecture du profil par page (v568.js la réutilise)
  window.axiorhubProfile567.then(p => {profile = p; const titre = dock.querySelector('#ws-ai-titre'); if (titre) titre.textContent = 'Assistant AxiorHub' + (p.name && p.name !== 'Pilote' ? ' · ' + p.name : ''); dock.querySelector('#ws-ai-autonomy').value=p.initiative==='proposer' ? 'suggest' : 'prepare';}).catch(() => {});
  const connections = document.querySelector('#connections567-form');
  let catalog = JSON.parse(document.querySelector('#config567-catalog')?.textContent || 'null');
  connections?.addEventListener('submit', async event => {
    event.preventDefault(); const output = document.querySelector('#connections567-status'), values = {};
    for (const field of catalog.fields) {
      const input = [...connections.querySelectorAll('[data-config567]')].find(x => x.dataset.config567 === field.key);
      if (!input) continue;   // 5.6.30 : le catalogue relu après enregistrement contient aussi des réglages absents de cette page
      let value = field.type === 'bool' ? input.checked : input.value;
      if (['port', 'integer'].includes(field.type)) value = Number(value);
      if (['lines', 'paths', 'urls'].includes(field.type)) value = value.split('\n').map(x => x.trim()).filter(Boolean);
      if (field.type === 'secret' ? value.trim() : JSON.stringify(value) !== JSON.stringify(field.value)) values[field.key] = value;
    }
    if (!Object.keys(values).length) {output.textContent = 'Aucun changement à enregistrer.'; return;}
    const button = connections.querySelector('button[type=submit]') || [...connections.querySelectorAll('button')].pop(); button.disabled = true;
    output.textContent = 'Enregistrement…';
    try {
      const answer = await api('config/save', {revision: catalog.revision, values}); output.textContent = answer.message;
      catalog = await api('config/catalog'); connections.querySelectorAll('input[type=password]').forEach(x => {x.value = ''; x.placeholder = 'Secret configuré ; laisser vide pour le conserver';});
    } catch (e) {output.textContent = e.message;} finally {button.disabled = false;}
  });
  // 5.6.24 : choisir le dossier de travail local (navigation dans les dossiers, aucun fichier lu ; l'enregistrement reste explicite)
  document.querySelectorAll('[data-browse567]').forEach(b => b.addEventListener('click', async () => {
    const input = [...document.querySelectorAll('[data-config567]')].find(x => x.dataset.config567 === b.dataset.browse567);
    if (!input) return;
    const box = el('dialog', undefined, 'browse567'), where = el('p', 'Lecture…', 'browse567-path'), list = el('ul', undefined, 'browse567-list');
    const roots = el('div', undefined, 'browse567-roots'), actions = el('div', undefined, 'browse567-actions');
    const choose = el('button', 'Choisir ce dossier'), cancel = el('button', 'Annuler', 'ghost');
    choose.type = 'button'; cancel.type = 'button'; actions.append(choose, cancel);
    box.setAttribute('aria-label', 'Choisir le dossier de travail');
    box.append(el('h3', 'Choisir le dossier de travail'), roots, where, list, actions); document.body.append(box);
    let current = '';
    const close = () => { box.close(); box.remove(); b.focus({preventScroll: true}); };
    const load = async path => {
      try {
        const r = await api('config/browse' + (path ? '?path=' + encodeURIComponent(path) : ''));
        current = r.path; where.textContent = r.path; list.replaceChildren(); roots.replaceChildren();
        r.roots.forEach(x => { const k = el('button', x.label, 'ghost'); k.type = 'button'; k.addEventListener('click', () => load(x.path)); roots.append(k); });
        if (r.parent) { const up = el('button', '⬆ Dossier parent', 'ghost'); up.type = 'button'; up.addEventListener('click', () => load(r.parent)); list.append(el('li')); list.lastChild.append(up); }
        r.dirs.forEach(d => { const k = el('button', '📁 ' + d.name, 'browse567-dir'); k.type = 'button'; k.addEventListener('click', () => load(d.path)); const li = el('li'); li.append(k); list.append(li); });
        if (!r.dirs.length) list.append(el('li', 'Aucun sous-dossier.'));
        if (r.truncated) list.append(el('li', 'Liste limitée à 500 dossiers.'));
      } catch (e) { where.textContent = e.message; }
    };
    choose.addEventListener('click', () => { if (current) { input.value = current; input.dispatchEvent(new Event('input', {bubbles: true})); }
      close(); const out = document.querySelector('#connections567-status'); if (out) out.textContent = 'Dossier choisi : ' + current + '. Cliquez sur « Enregistrer les changements ».'; });
    cancel.addEventListener('click', close); box.addEventListener('cancel', e => { e.preventDefault(); close(); });
    if (box.showModal) box.showModal(); else box.setAttribute('open', '');
    await load(input.value.trim());
  }));
  document.querySelectorAll('[data-connector567]').forEach(b => b.addEventListener('click', async () => {
    b.disabled = true; const output = document.querySelector('#connections567-status'); output.textContent = 'Test en cours…';
    try {const value = await api('config/test', {connector: b.dataset.connector567}); output.textContent = (value.ok ? 'Test validé : ' : 'Test non validé : ') + value.message;
      if (value.calendars) {
        const list = document.createElement('ul'); value.calendars.forEach(x => list.append(el('li', (x.name || x.displayname || 'Agenda') + ' — ' + x.url))); output.append(list);
      }
    } catch (e) {output.textContent = e.message;} finally {b.disabled = false;}
  }));
  document.querySelector('[data-docker-plan567]')?.addEventListener('click', async () => {
    const values = {}; document.querySelectorAll('[data-docker567]').forEach(x => {values[x.dataset.docker567] = x.value;});
    try {const plan = await api('config/docker-plan', {values}); document.querySelector('#docker567-plan').textContent = plan.env_example;}
    catch (e) {document.querySelector('#docker567-plan').textContent = e.message;}
  });
  function schedule() {clearTimeout(refreshTimer); refreshTimer = setTimeout(() => {refreshCurrent(); refreshList(false);}, 350);}
  document.addEventListener('axiorhub:activity', schedule);
  document.addEventListener('visibilitychange', () => {if (!document.hidden) schedule();});
  (function tick() {setTimeout(() => {if (!document.hidden) {refreshCurrent(); refreshList(false);} tick();}, window.axiorhubLive?.connected ? 60000 : 10000);})();
  window.addEventListener('pagehide', () => {hiddenExit = true; stopAudio(); if (recorder?.state !== 'inactive') recorder?.stop();});
  if (embedded) loadMatters();
  // 5.6.97 (B08) : après un rechargement, une demande au reçu incertain est de nouveau proposée à la vérification (même clé), texte remis
  const incertaine = memoIncertaine.get();
  if (incertaine && typeof incertaine.instruction === 'string' && incertaine.request_key && Array.isArray(incertaine.attachments) && incertaine.context) {
    tentativeIncertaine = {payload: gele(incertaine), empreinte: empreinte(incertaine)};
    if (!question.value.trim()) question.value = incertaine.instruction;
    afficherIncertain(new Error('La réception de la dernière demande n’avait pas été confirmée avant le rechargement.'));
  }
  refreshCurrent();
})();
