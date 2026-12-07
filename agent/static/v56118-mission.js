/* AxiorHub 5.6.118 (lot I) — carte de mission : accord de mission (I1) et échanges réellement effectués (I2).
   - Accord : une phrase (« Je prépare les documents et les brouillons pour le dossier DOS-001 ») et « Prendre en charge » ; le détail replié
     (opérations, sources, sites exacts, fichiers, destination, budget, expiration). Le navigateur ne renvoie que l'EMPREINTE de ce qu'il a
     montré : le serveur recalcule l'accord. Pause, Arrêter, Reprendre : l'état affiché est celui que le serveur relit après l'action.
     Extension demandée (opération hors périmètre) : « Accorder cette extension » / « Refuser », pour CETTE extension seulement.
   - Échanges : une ligne (« Modèle local ; 2 registres consultés ; coût connu 0,04 USD ; autres coûts non disponibles ») et « Détails des
     échanges » (heure, modèle, service contacté, catégories de données, état de l'appel). Chaque morceau est un nœud de texte à part
     (traduit seul par v5634t.js). Rien n'est calculé ici : tout vient du serveur. */
(() => {
  'use strict';
  const meta = n => (document.querySelector('meta[name="' + n + '"]') || {}).content || '';
  const cfg = (() => { try { return JSON.parse(document.querySelector('#ws-ai-config')?.textContent || '{}'); } catch { return {}; } })();
  const prefix = cfg.prefix || meta('axiorhub-prefix'), csrf = cfg.csrf || meta('axiorhub-csrf');
  const el = (tag, text, cls) => { const n = document.createElement(tag); if (text !== undefined && text !== null) n.textContent = text; if (cls) n.className = cls; return n; };
  const bouton = (texte, action, cls) => { const b = el('button', texte, cls); b.type = 'button'; b.dataset.accord56118 = action; return b; };
  const cle = () => 'a56118-' + [...crypto.getRandomValues(new Uint8Array(12))].map(x => x.toString(16).padStart(2, '0')).join('');
  const LIBELLES = {pause: 'Pause', reprendre: 'Reprendre', arreter: 'Arrêter l’accord'};
  const PAIRE = ['pause', 'reprendre'];   // 5.6.118 (lot L) : portées par le pied de la mission (v567.js), pas par le bloc de l'accord

  function detail(lignes, ouvert) {
    const d = el('details', undefined, 'n56118-detail'); d.dataset.cle = 'accord-detail'; d.open = !!ouvert;
    const dl = el('dl');
    (lignes || []).forEach(x => { dl.append(el('dt', x.titre)); const dd = el('dd'); (x.valeurs || []).forEach((v, i) => { if (i) dd.append(el('br')); dd.append(el('span', v)); }); dl.append(dd); });
    d.append(el('summary', 'Ce que couvre l’accord'), dl); return d;
  }
  function blocAccord(m, a) {
    const box = el('section', undefined, 'n56118-accord'); box.dataset.accord56118Mission = m.id; box.setAttribute('aria-label', 'Accord de mission');
    const acc = a.accord, prop = a.proposition, vivant = acc && (acc.etat === 'active' || acc.etat === 'suspendue');
    if (vivant) {
      box.dataset.etat = acc.etat;
      const ligne = el('p', undefined, 'n56118-tete'); ligne.append(el('strong', acc.libelle, 'n56118-etat'), el('span', acc.phrase, 'n56118-phrase')); box.append(ligne);
      // 5.6.118 (lot L) : une seule paire Pause / Reprendre sur la carte, dans le pied de la mission (v567.js) : elle agit sur l'accord ET sur
      // la mission, et l'état affiché est celui que le serveur relit. Ici ne reste que « Arrêter » (révocation de l'accord).
      const actions = el('div', undefined, 'n56118-actions');
      (acc.actions || []).filter(x => !PAIRE.includes(x)).forEach(x => { const b = bouton(LIBELLES[x] || x, x, 'ghost'); b.dataset.id = acc.id; b.dataset.version = acc.revision; actions.append(b); });
      (acc.extensions || []).filter(x => x.etat === 'demandee').forEach(x => {
        const p = el('p', undefined, 'n56118-extension'); p.append(el('span', 'Extension demandée : ' + x.texte));
        const oui = bouton('Accorder cette extension', 'extension'), non = bouton('Refuser', 'extension', 'ghost');
        [oui, non].forEach(b => { b.dataset.id = acc.id; b.dataset.extension = x.id; }); oui.dataset.accorder = '1';
        p.append(' ', oui, ' ', non); box.append(p);
      });
      box.append(actions, detail(acc.detail));
    } else if (prop) {
      const ligne = el('p', undefined, 'n56118-tete'); ligne.append(el('span', prop.phrase, 'n56118-phrase'));
      const b = bouton('Prendre en charge', 'prendre'); b.dataset.empreinte = prop.empreinte; b.dataset.mission = prop.mission;
      ligne.append(' ', b); box.append(ligne);
      if (acc) box.append(el('p', acc.libelle, 'n56118-etat-precedent'));
      box.append(detail(prop.detail));
    } else if (acc) {
      box.dataset.etat = acc.etat; box.append(el('p', acc.libelle + ' · ' + acc.phrase, 'n56118-etat-precedent'));
    }
    box.append(el('p', '', 'n56118-statut')); box.lastChild.setAttribute('role', 'status');
    return box;
  }
  function quand(iso) {
    const d = new Date(iso); if (isNaN(d)) return '';
    const lang = document.documentElement.lang || 'fr', jour = new Date().toDateString() === d.toDateString();
    try { return jour ? d.toLocaleTimeString(lang, {hour: '2-digit', minute: '2-digit'}) : d.toLocaleString(lang, {day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit'}); }
    catch { return d.toISOString().slice(11, 16); }
  }
  function blocEchanges(e) {
    const box = el('section', undefined, 'n56118-echanges'); box.setAttribute('aria-label', 'Échanges réellement effectués');
    const p = el('p', undefined, 'n56118-ligne'); p.append(el('strong', 'Échanges réellement effectués'), ' : ');
    (e.segments || []).forEach((s, i) => { if (i) p.append(' ; '); p.append(el('span', s)); });
    box.append(p);
    if ((e.details || []).length) {
      const d = el('details', undefined, 'n56118-details'); d.dataset.cle = 'echanges'; const ul = el('ul');
      e.details.forEach(x => {
        const li = el('li'); li.dataset.etat = x.etat;
        const morceaux = [quand(x.heure), x.genre, x.service, x.modele].filter(Boolean);
        morceaux.forEach((t, i) => { if (i) li.append(' · '); li.append(el('span', t)); });
        if ((x.categories || []).length) { li.append(' · '); x.categories.forEach((c, i) => { if (i) li.append(', '); li.append(el('span', c)); }); }
        li.append(' · '); li.append(el('strong', x.etat_libelle, 'n56118-etat-appel'));
        if (x.cout) { li.append(' · '); li.append(el('span', x.cout)); }
        ul.append(li);
      });
      d.append(el('summary', 'Détails des échanges'), ul); box.append(d);
    }
    return box;
  }
  // 5.6.118 (lot K2) : étapes du navigateur confiées à un poste appairé — état réel relu du serveur (« En attente d'un poste connecté »,
  // « Confiée à <poste> », « Reçu : confirmé / refusé / à rapprocher »), sans ordre, sans signature, sans clé.
  function blocDelegation(d) {
    const box = el('section', undefined, 'n56118-delegation-carte'); box.setAttribute('aria-label', 'Étapes confiées à un poste');
    box.append(el('p', 'Étapes du navigateur confiées à un poste', 'n56118-titre'));
    const ul = el('ul', undefined, 'n56118-liste');
    (d.etapes || []).forEach(x => {
      const li = el('li'); li.dataset.etat = x.etat;
      li.append(el('strong', x.libelle));
      if (x.precision) { li.append(' · '); li.append(el('span', x.precision)); }
      if (x.tache) { li.append(' · '); li.append(el('span', x.tache)); }
      if (x.message) li.append(el('p', x.message, 'ax-muted'));
      ul.append(li);
    });
    box.append(ul); return box;
  }
  window.AX56118mission = {
    accord(m, c) {
      if (m && m.id && m.accord56118) c.append(blocAccord(m, m.accord56118));
      if (m && m.id && m.delegation56118 && (m.delegation56118.etapes || []).length) c.append(blocDelegation(m.delegation56118));
    },
    echanges(m, c) { if (m && m.id && m.echanges56118 && (m.echanges56118.nombre || m.accord56118)) c.append(blocEchanges(m.echanges56118)); },
    // 5.6.118 (lot L) : Pause / Reprendre de l'accord, appelés par la paire unique du pied (v567.js) ; rend l'accord RELU par le serveur
    changer(action, id, version) { return envoyer(action, {id, version}); }
  };

  async function envoyer(action, corps) {
    let r, v = null;
    try {
      r = await fetch(prefix + '/api440/m56118/accord/' + action, {method: 'POST', credentials: 'same-origin',
        headers: {'Content-Type': 'application/json', 'X-CSRF-Token': csrf}, body: JSON.stringify({...corps, cle: cle()})});
    } catch { throw new Error('Connexion au serveur interrompue : l’état n’a pas été confirmé. Rechargez la page.'); }
    try { v = await r.json(); } catch { v = null; }
    if (!r.ok || !v) throw new Error((v && v.message) || 'Le serveur n’a pas confirmé (erreur ' + r.status + ').');
    return v;
  }
  document.addEventListener('click', async ev => {
    const b = ev.target.closest('[data-accord56118]'); if (!b || b.disabled) return;
    const box = b.closest('.n56118-accord'), statut = box?.querySelector('.n56118-statut'), action = b.dataset.accord56118;
    const corps = action === 'prendre' ? {mission: b.dataset.mission, empreinte: b.dataset.empreinte}
      : action === 'extension' ? {id: b.dataset.id, extension: b.dataset.extension, accorder: b.dataset.accorder === '1'}
      : {id: b.dataset.id, version: b.dataset.version};
    box?.querySelectorAll('[data-accord56118]').forEach(x => { x.disabled = true; });
    if (statut) statut.textContent = 'Enregistrement…';
    try {
      const v = await envoyer(action, corps);
      if (box && v.accord) {   // état RELU par le serveur après l'action, affiché tel quel
        const m = {id: box.dataset.accord56118Mission, accord56118: {accord: v.accord}};
        const neuf = blocAccord(m, m.accord56118); neuf.querySelector('.n56118-statut').textContent = v.message || ''; box.replaceWith(neuf);
      }
      window.axh567Suivre?.(); window.axh567Relire?.(box?.dataset.accord56118Mission); document.dispatchEvent(new Event('axiorhub:activity'));
    } catch (x) {
      if (statut) statut.textContent = x.message;
      box?.querySelectorAll('[data-accord56118]').forEach(y => { y.disabled = false; });
    }
  });
})();
