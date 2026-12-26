/* AxiorHub 5.6.134 (lot EQ) — « Mon équipe » : le tableau des agents, et « Confier à mon équipe » près de l'envoi d'une discussion.
   Rien n'est enregistré ni confié sans clic. Le texte confié passe par l'envoi habituel de la discussion : mêmes droits, même reçu. */
(function () {
  'use strict';
  var meta = function (n) { return (document.querySelector('meta[name="' + n + '"]') || {}).content || ''; };
  var csrf = meta('axiorhub-csrf'), base = meta('axiorhub-prefix') + '/api440/m56134/equipe/';

  function appeler(route, corps) {
    var options = { credentials: 'same-origin', cache: 'no-store', headers: { Accept: 'application/json' } };
    if (corps) {
      options.method = 'POST';
      options.headers['Content-Type'] = 'application/json';
      options.headers['X-CSRF-Token'] = csrf;
      options.body = JSON.stringify(corps);
    }
    return fetch(base + route, options).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (json) {
        if (!r.ok) throw new Error(json.message || 'Action impossible. Rechargez la page et recommencez.');
        return json;
      });
    }, function () { throw new Error('Connexion interrompue. Réessayez.'); });
  }

  // ------------------------------------------------------------------ dans une discussion
  function lieu(bouton) {
    var form = bouton.closest('[data-c111-form]');
    if (form) {
      return { zone: form, saisie: form.querySelector('#c111-saisie'), envoi: form.querySelector('[data-c111-envoyer]'), rangee: form.querySelector('.c111-outils'),
        dossier: (document.getElementById('c111') || form).getAttribute('data-c111-matter') || '', dire: form.querySelector('[data-c111-recu]') };
    }
    form = bouton.closest('.h109-composeur form');
    if (form) {
      return { zone: form, saisie: form.querySelector('[name="question"]'), envoi: form.querySelector('button[type="submit"], button:not([type])'), rangee: bouton,
        dossier: (form.querySelector('[name="matter"]') || {}).value || '', dire: form.querySelector('[data-eq134-dire]') };
    }
    var dock = document.getElementById('ws-ai-dock');
    return dock && { zone: dock, saisie: dock.querySelector('#ws-ai-question'), envoi: dock.querySelector('#ws-ai-send'), rangee: dock.querySelector('.ws-ai-sendrow'),
      dossier: (dock.querySelector('#ws-ai-matter') || {}).value || '', dire: dock.querySelector('#ws-ai-status') };
  }
  function fermer(l, bouton) {
    var ouvert = l.zone.querySelector('[data-eq134-carte]');
    if (ouvert) ouvert.remove();
    bouton.setAttribute('aria-expanded', 'false');
  }
  function geste(texte, classe, action) {
    var b = document.createElement('button');
    b.type = 'button'; b.className = classe; b.textContent = texte;
    b.addEventListener('click', action);
    return b;
  }
  function carte(l, bouton, x) {
    fermer(l, bouton);
    var boite = document.createElement('div'), texte = document.createElement('p'), rang = document.createElement('div');
    boite.className = 'eq134-carte'; boite.setAttribute('data-eq134-carte', ''); boite.setAttribute('role', 'group'); boite.setAttribute('aria-label', 'Confier à mon équipe');
    texte.textContent = x.texte;
    if (x.equipes.length > 1) {
      var label = document.createElement('label'), choix = document.createElement('select');
      label.textContent = 'Équipe ';
      x.equipes.forEach(function (y) {
        var o = document.createElement('option');
        o.value = y.id; o.textContent = y.nom; if (y.usage) o.title = y.usage; o.selected = y.id === x.id; o.setAttribute('translate', 'no');
        choix.appendChild(o);
      });
      choix.addEventListener('change', function () { ouvrir(l, bouton, choix.value); });
      label.appendChild(choix); boite.appendChild(label);
    }
    rang.className = 'eq134-carte-gestes';
    rang.appendChild(geste('Confier', 'ax-btn', function () {
      var demande = l.saisie.value.trim();
      if (!demande || l.envoi.disabled) { l.saisie.focus(); return; }
      l.saisie.value = 'Confie à mon équipe « ' + x.nom + ' » : ' + demande;      // toujours nommée : c'est l'équipe affichée qui travaille
      l.saisie.dispatchEvent(new Event('input', { bubbles: true }));
      fermer(l, bouton);
      l.envoi.click();
      window.setTimeout(function () { suivre(l); }, 2500);
    }));
    rang.appendChild(geste('Annuler', 'ax-btn ghost', function () { fermer(l, bouton); bouton.focus(); }));
    var lien = document.createElement('a');
    lien.href = meta('axiorhub-prefix') + '/mon-equipe'; lien.textContent = 'Modifier mon équipe';
    rang.appendChild(lien);
    boite.appendChild(texte); boite.appendChild(rang);
    l.rangee.insertAdjacentElement('afterend', boite);
    bouton.setAttribute('aria-expanded', 'true');
    rang.firstChild.focus();
  }
  function ouvrir(l, bouton, equipe) {
    appeler('preparer', { dossier: l.dossier, equipe: equipe || '', travail: equipe ? '' : l.saisie.value.trim() }).then(function (x) {
      if (l.dire) l.dire.textContent = '';
      carte(l, bouton, x);
    }, function (err) { if (l.dire) l.dire.textContent = err.message; });
  }
  // ------------------------------------------------------------------ où en est l'équipe
  var ETATS = { en_cours: 'au travail', attente: 'attend son tour', suspendu: 'suspendu', pause_ia: 'en attente : l’IA est en pause', interrompu: 'interrompu par une erreur', ia_absente: 'en attente : l’IA ne répond pas', nouvelles: 'le dossier a changé depuis son travail' };
  var AGENTS = { fait: 'terminé', en_cours: 'au travail', attente: 'attend son tour', passe: 'n’a pas travaillé', echec: 'n’a pas pu terminer' };
  var minuteur = 0;
  // après un envoi, l'équipe peut avoir été lancée ou proposée sans clic : on regarde pendant deux minutes, même si la page se recharge
  function guet(pose) {
    try { if (pose) sessionStorage.setItem('eq134-guet', String(Date.now() + 120000)); return Number(sessionStorage.getItem('eq134-guet')) || 0; } catch (err) { return 0; }
  }
  function conduire(l, route, x, rate) {
    appeler(route, { id: x.id, dossier: l.dossier }).then(function (r) { montrer(l, r.travaux); }, function (err) { if (l.dire) l.dire.textContent = err.message; if (rate) rate(); });
  }
  // une pièce est arrivée, ou un montant a changé : seules les phrases concernées seront corrigées
  function actualiser(l, x) {
    var boite = document.createElement('div'), titre = document.createElement('p'), nom = document.createElement('span'), etat = document.createElement('span'),
      etiquette = document.createElement('label'), saisie = document.createElement('textarea'), rang = document.createElement('div'), dire = document.createElement('p');
    boite.className = 'eq134-carte eq134-suivi'; boite.dataset.eq134Travail = x.id; boite.setAttribute('role', 'group'); boite.setAttribute('aria-label', 'Mise à jour du travail');
    if (x.nouvelles) {
      nom.textContent = x.equipe; nom.setAttribute('translate', 'no'); etat.textContent = 'Pièces arrivées ou modifiées depuis ce travail : ' + x.nouvelles;
      titre.append('Équipe « ', nom, ' ». ', etat);
    } else titre.textContent = 'Mettre à jour ce travail';
    saisie.rows = 2; saisie.maxLength = 1000; saisie.setAttribute('data-no-dictation', '');
    etiquette.append(x.nouvelles ? 'Autre changement (facultatif)' : 'Ce qui a changé', saisie);
    dire.className = 'ax-muted'; dire.setAttribute('role', 'status');
    dire.textContent = 'Le document déjà rendu ne change pas. Vos modifications dans Word ne sont pas reprises.';
    rang.className = 'eq134-carte-gestes';
    rang.append(geste('Mettre à jour', 'ax-btn', function () {
      var b = this; b.disabled = true;
      appeler('actualiser', { id: x.id, dossier: l.dossier, precision: saisie.value }).then(function (r) { boite.remove(); montrer(l, r.travaux); }, function (err) { b.disabled = false; dire.textContent = err.message; });
    }), geste('Plus tard', 'ax-btn ghost', function () { boite.remove(); }));
    boite.append(titre, etiquette, dire, rang);
    return boite;
  }
  document.addEventListener('click', function (ev) {
    var b = ev.target.closest && ev.target.closest('[data-eq134-maj]'), ici = b && document.querySelector('[data-c111-form] [data-eq134-confier], .h109-composeur form [data-eq134-confier]');
    if (!b || !ici) return;
    var l = lieu(ici), deja = l.zone.querySelector('[data-eq134-travail="' + b.dataset.eq134Maj + '"]');
    if (!deja) { deja = actualiser(l, { id: b.dataset.eq134Maj }); l.rangee.insertAdjacentElement('afterend', deja); }
    var champ = deja.querySelector('textarea'); if (champ) champ.focus();
  });
  // AxiorHub propose une équipe : une seule IA a déjà commencé, rien n'attend la réponse
  function offre(l, x) {
    var boite = document.createElement('div'), titre = document.createElement('p'), detail = document.createElement('p'), suite = document.createElement('p'), rang = document.createElement('div');
    boite.className = 'eq134-carte eq134-suivi'; boite.dataset.eq134Travail = x.id; boite.setAttribute('role', 'group'); boite.setAttribute('aria-label', 'Équipe proposée');
    titre.textContent = x.texte; detail.textContent = x.annonce; suite.className = 'ax-muted';
    suite.textContent = 'Une seule IA traite déjà votre demande. Si vous acceptez, l’équipe prend le relais.';
    rang.className = 'eq134-carte-gestes';
    [['Confier à l’équipe', 'accepter', 'ax-btn'], ['Non merci', 'refuser', 'ax-btn ghost']].forEach(function (g) {
      var b = geste(g[0], g[2], function () { b.disabled = true; conduire(l, g[1], x, function () { b.disabled = false; }); });
      b.dataset.eq134Conduire = g[1]; rang.appendChild(b);
    });
    boite.append(titre, detail, suite, rang);
    return boite;
  }
  function montrer(l, travaux) {
    var ouverts = Array.prototype.map.call(l.zone.querySelectorAll('[data-eq134-travail] details[open]'), function (d) { return d.parentNode.dataset.eq134Travail; });
    var actif = document.activeElement && document.activeElement.closest && document.activeElement.closest('[data-eq134-travail]');
    var geste134 = actif && document.activeElement.dataset.eq134Conduire, sur = actif && actif.dataset.eq134Travail;
    var ecrites = [];                                        // une précision en cours de saisie n'est jamais effacée
    Array.prototype.forEach.call(l.zone.querySelectorAll('[data-eq134-travail]'), function (d) {
      var champ = d.querySelector('textarea');
      if (champ && (champ.value || champ === document.activeElement)) ecrites.push(d.dataset.eq134Travail); else d.remove();
    });
    travaux.forEach(function (x) {
      if (ecrites.indexOf(x.id) >= 0) return;
      if (x.etat === 'propose') { l.rangee.insertAdjacentElement('afterend', offre(l, x)); return; }
      if (x.etat === 'nouvelles') { l.rangee.insertAdjacentElement('afterend', actualiser(l, x)); return; }
      var boite = document.createElement('div'), titre = document.createElement('p'), nom = document.createElement('span'), detail = document.createElement('details'), resume = document.createElement('summary'),
        liste = document.createElement('ul'), rang = document.createElement('div'), barre = document.createElement('progress');
      boite.className = 'eq134-carte eq134-suivi'; boite.dataset.eq134Travail = x.id; boite.setAttribute('role', 'group'); boite.setAttribute('aria-label', 'Travail de l’équipe');
      nom.textContent = x.equipe; nom.setAttribute('translate', 'no');
      titre.append('Équipe « ', nom, ' » : ', ETATS[x.etat] || x.etat);
      barre.max = x.total; barre.value = x.finis; barre.setAttribute('aria-label', 'Agents qui ont terminé');
      resume.textContent = 'Agents : ' + x.finis + ' sur ' + x.total + ' ont terminé';
      x.agents.forEach(function (a) {
        var li = document.createElement('li'), qui = document.createElement('span'), etat = document.createElement('span');
        qui.textContent = a.nom; qui.setAttribute('translate', 'no');
        etat.textContent = AGENTS[a.etat] || a.etat;
        li.className = 'eq134-etat-' + a.etat;
        li.append(qui, ' : ', etat, a.duree ? ' (' + a.duree + ')' : '');
        liste.appendChild(li);
      });
      detail.open = ouverts.indexOf(x.id) >= 0;
      detail.append(resume, liste);
      rang.className = 'eq134-carte-gestes';
      var ajouterGeste = function (texte, route, demande) {
        var b = geste(texte, 'ax-btn ghost', function () { if (!demande || window.confirm(demande)) conduire(l, route, x); });
        b.dataset.eq134Conduire = route; rang.appendChild(b);
      };
      if (x.bloque) {
        var arret = document.createElement('span'), lequel = document.createElement('span');
        lequel.textContent = x.bloque; lequel.setAttribute('translate', 'no');
        arret.append('Agent arrêté : ', lequel); titre.append(document.createElement('br'), arret);
      }
      if (x.choisie && x.finis < x.total) ajouterGeste('Une seule IA suffit', 'seule');
      if (x.remplacable) ajouterGeste('Continuer avec l’IA du cabinet', 'remplacer');
      if (x.etat === 'suspendu' || x.etat === 'interrompu') ajouterGeste('Reprendre', 'reprendre'); else ajouterGeste('Suspendre', 'suspendre');
      ajouterGeste('Annuler le travail', 'annuler', 'Annuler ce travail ? Aucun document ne sera rendu.');
      boite.append(titre, barre, detail, rang);
      l.rangee.insertAdjacentElement('afterend', boite);
      if (sur === x.id && geste134) (boite.querySelector('[data-eq134-conduire="' + geste134 + '"]') || rang.firstChild).focus();
    });
    window.clearTimeout(minuteur);
    if (travaux.some(function (x) { return ['suspendu', 'interrompu', 'nouvelles', 'propose'].indexOf(x.etat) < 0; }) || Date.now() < guet()) minuteur = window.setTimeout(function () { suivre(l); }, 6000);
  }
  function suivre(l) {
    if (!l || !l.dossier || !l.rangee || !document.contains(l.zone)) return;
    if (document.hidden) { minuteur = window.setTimeout(function () { suivre(l); }, 6000); return; }
    appeler('suivi?dossier=' + encodeURIComponent(l.dossier)).then(function (r) { montrer(l, r.travaux); }, function () {});
  }
  var ici = document.querySelector('[data-c111-form] [data-eq134-confier], .h109-composeur form [data-eq134-confier]');
  if (ici) suivre(lieu(ici));
  ['submit', 'click'].forEach(function (quoi) {
    document.addEventListener(quoi, function (ev) {
      var b = document.querySelector('[data-c111-form] [data-eq134-confier], .h109-composeur form [data-eq134-confier]'), l = b && lieu(b);
      if (!l || !l.dossier || !l.saisie || !l.saisie.value.trim() || !(quoi === 'submit' ? l.zone === ev.target : l.envoi && l.envoi.contains(ev.target))) return;
      guet(true); window.clearTimeout(minuteur); minuteur = window.setTimeout(function () { suivre(l); }, 3000);
    }, true);
  });

  document.addEventListener('click', function (ev) {
    var bouton = ev.target.closest && ev.target.closest('[data-eq134-confier]');
    var l = bouton && lieu(bouton);
    if (!l || !l.saisie || !l.envoi) return;
    if (l.zone.querySelector('[data-eq134-carte]')) { fermer(l, bouton); return; }
    if (!l.dossier) { l.dire.textContent = 'Choisissez d’abord un dossier : l’équipe travaille sur ses pièces.'; return; }
    if (!l.saisie.value.trim()) { l.dire.textContent = 'Écrivez d’abord le travail à confier.'; l.saisie.focus(); return; }
    ouvrir(l, bouton, '');
  });

  var autonomie = document.querySelector('[data-eq134-autonomie]');
  if (autonomie) autonomie.addEventListener('change', function (ev) {
    var etat = autonomie.querySelector('[role="status"]');
    etat.textContent = '';
    appeler('autonomie', { valeur: ev.target.value }).then(function (r) { etat.textContent = r.message; }, function (err) { etat.textContent = err.message; });
  });

  // ------------------------------------------------------------------ le tableau
  var page = document.querySelector('[data-eq134]');
  if (!page) return;
  var lignes = page.querySelector('[data-eq134-lignes]'), form = page.querySelector('[data-eq134-form]'), statut = page.querySelector('[data-eq134-statut]');
  var change = false;
  var dire = function (texte) { statut.textContent = texte; };
  var champ = function (tr, nom) { return tr.querySelector('[data-eq134-champ="' + nom + '"]'); };
  var coches = function (tr, quoi) { return Array.prototype.map.call(tr.querySelectorAll('[data-eq134-' + quoi + ']:checked'), function (x) { return x.value; }); };
  function ranger() {
    var toutes = lignes.children;
    Array.prototype.forEach.call(toutes, function (tr, i) {
      tr.querySelector('[data-eq134-rang]').textContent = i + 1;
      tr.querySelector('[data-eq134-geste="monter"]').disabled = i === 0;
      tr.querySelector('[data-eq134-geste="descendre"]').disabled = i === toutes.length - 1;
    });
  }
  function modifie() { change = true; dire('Modifications non enregistrées.'); }
  function agent(tr) {
    var ia = champ(tr, 'ia').value, consigne = champ(tr, 'consigne');
    return { cle: tr.dataset.cle, role: tr.dataset.role, actif: champ(tr, 'actif').checked, nom: champ(tr, 'nom').value, mission: champ(tr, 'mission').value,
      ia: ia ? JSON.parse(ia) : null, effort: champ(tr, 'effort').value, consigne: consigne ? consigne.value : '', consulte: coches(tr, 'consulte'), outils: coches(tr, 'outil') };
  }
  function ajouter(tr, apres) {
    var redacteur = lignes.querySelector('[data-role="redacteur"]');
    // un agent qui prépare le travail du Rédacteur se place avant lui : plus bas, il ne servirait à rien
    lignes.insertBefore(tr, apres ? apres.nextSibling : tr.dataset.avant ? redacteur : null);
    ranger(); modifie();
    champ(tr, 'nom').focus();
  }
  form.addEventListener('input', function (ev) {
    if (ev.target.matches('[data-eq134-role], [data-eq134-phrase]')) return;
    var tr = ev.target.closest('[data-eq134-agent]'), nb = tr && tr.querySelector('[data-eq134-nb-outils]');
    if (nb) nb.textContent = coches(tr, 'outil').length;
    modifie();
  });
  lignes.addEventListener('click', function (ev) {
    var b = ev.target.closest('[data-eq134-geste]'), tr = b && b.closest('[data-eq134-agent]');
    if (!tr) return;
    var quoi = b.dataset.eq134Geste, voisin;
    if (quoi === 'monter' && tr.previousElementSibling) lignes.insertBefore(tr, tr.previousElementSibling);
    if (quoi === 'descendre' && tr.nextElementSibling) lignes.insertBefore(tr.nextElementSibling, tr);
    if (quoi === 'dupliquer') {
      var copie = tr.cloneNode(true);
      copie.dataset.cle = '';
      ['ia', 'effort'].forEach(function (n) { champ(copie, n).value = champ(tr, n).value; });
      if (tr.dataset.role === 'redacteur') champ(copie, 'actif').checked = false;      // un seul Rédacteur actif
      ajouter(copie, tr);
      return;
    }
    if (quoi === 'retirer') {
      if (lignes.children.length < 2) { dire('Gardez au moins un agent.'); return; }
      voisin = tr.nextElementSibling || tr.previousElementSibling;
      tr.remove();
      champ(voisin, 'nom').focus();
    }
    ranger(); modifie();
    if (quoi === 'monter' || quoi === 'descendre') {
      (b.disabled ? tr.querySelector('[data-eq134-geste="' + (quoi === 'monter' ? 'descendre' : 'monter') + '"]') : b).focus();
      dire('Place : ' + tr.querySelector('[data-eq134-rang]').textContent + '. Modifications non enregistrées.');
    }
  });
  page.querySelector('[data-eq134-role]').addEventListener('change', function () {
    var modele = this.value && page.querySelector('[data-eq134-modele="' + this.value + '"]');
    if (modele) ajouter(document.importNode(modele.content, true).querySelector('tr'));
    this.value = '';
  });
  page.querySelector('[data-eq134-creer]').addEventListener('click', function () {
    var bouton = this, phrase = page.querySelector('[data-eq134-phrase]');
    bouton.disabled = true; dire('Préparation de l’agent…');
    appeler('phrase', { phrase: phrase.value }).then(function (x) {
      var hote = document.createElement('template');
      hote.innerHTML = x.html;                         // ligne écrite et échappée par le serveur
      ajouter(hote.content.querySelector('tr'), null);
      phrase.value = ''; dire(x.message);
    }, function (err) { dire(err.message); }).then(function () { bouton.disabled = false; });
  });
  form.addEventListener('submit', function (ev) {
    ev.preventDefault();
    dire('Enregistrement…');
    appeler('enregistrer', { id: page.dataset.equipe, version: Number(page.dataset.version), nom: page.querySelector('[data-eq134-nom]').value,
      agents: Array.prototype.map.call(lignes.children, agent) }).then(function (x) {
      change = false;
      if (!page.dataset.equipe) { location.assign(page.dataset.page + '?equipe=' + encodeURIComponent(x.id)); return; }
      page.dataset.version = x.version;
      page.querySelector('[data-eq134-annonce]').textContent = x.annonce;
      dire(x.message);
    }, function (err) { dire(err.message); });
  });
  page.addEventListener('click', function (ev) {
    var b = ev.target.closest('[data-eq134-serveur]');
    if (!b) return;
    if (b.dataset.demande && !window.confirm(b.dataset.demande)) return;
    if (!b.dataset.demande && change && !window.confirm('Vos modifications ne sont pas enregistrées. Continuer sans les garder ?')) return;
    b.disabled = true;
    appeler(b.dataset.eq134Serveur, { id: b.dataset.equipe || page.dataset.equipe, valeur: b.dataset.valeur || '', nom: page.querySelector('[data-eq134-nouvelle]').value }).then(function (x) {
      change = false; location.assign(x.url);
    }, function (err) { b.disabled = false; dire(err.message); });
  });
  window.addEventListener('beforeunload', function (ev) { if (change) { ev.preventDefault(); ev.returnValue = ''; } });
  ranger();
})();
