/* AxiorHub 5.6.73 — page « Navigateur supervisé » : lancement, suivi de la séance, décisions (autoriser, refuser, reprendre),
   prise en main, arrêt. Tout est construit ici en texte ; aucun HTML venant du serveur n'est injecté.
   5.6.113 (refonte validée par le cabinet) : un seul champ « Que doit faire l'agent ? » ; le site (Automatique, Ordalie, un site autorisé)
   et le dossier sur la ligne du dessous ; une phrase qui cite Ordalie choisit Ordalie toute seule (envoi par l'API d'Ordalie, inchangée) ;
   les confirmations (conséquence, nouveau site) au-dessus du champ, toujours au même endroit ; la mission en cours dans une seule carte
   sous le champ (connexion : « Se connecter dans une fenêtre normale » puis « Reprendre ») ; modèle, adresse et pas de l'agent dans
   « Détails techniques ». Les questions d'Ordalie sont rendues par v56113-ordalie-agent.js dans la zone des confirmations. */
/* 5.6.118 (lot K2) — délégation au poste : sur le serveur, « Confier à un poste » et la liste des étapes (état relu du serveur toutes les
   5 secondes) ; partout, les boutons et formulaires [data-dlg56118-api] (appairer, approuver, révoquer, relier, accepter, refuser, annuler).
   Texte construit ici en nœuds de texte ; aucun HTML du serveur injecté ; aucune clé ni signature affichée. */
(function () {
  'use strict';
  if (window.__axiorhub56118dlg) return;
  window.__axiorhub56118dlg = true;
  var meta = function (n) { return (document.querySelector('meta[name="' + n + '"]') || {}).content || ''; };
  var prefix = meta('axiorhub-prefix'), csrf = meta('axiorhub-csrf');
  function el(tag, cls, text) { var n = document.createElement(tag); if (cls) n.className = cls; if (text !== undefined) n.textContent = text; return n; }
  function lire(r) {
    return r.json().catch(function () { return { error: 'reponse_invalide', message: 'Réponse inattendue du serveur.' }; })
      .then(function (d) { if ((d && d.error) || !r.ok) throw new Error((d && (d.message || d.error)) || ('HTTP ' + r.status)); return d; });
  }
  function poster(api, corps) {
    return fetch(prefix + '/api440/' + api, { method: 'POST', credentials: 'same-origin', cache: 'no-store',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }, body: JSON.stringify(corps) }).then(lire);
  }
  function cle() {
    var t = new Uint8Array(12); window.crypto.getRandomValues(t);
    return 'dlg-' + Array.prototype.map.call(t, function (o) { return ('0' + o.toString(16)).slice(-2); }).join('');
  }
  function statutDe(n) { var b = n.closest('.n56118-delegation, .n56109'); return b ? b.querySelector('.n56118-statut') : null; }
  function afficher(n, d) {
    var s = statutDe(n); if (!s) return;
    s.textContent = '';
    s.appendChild(el('span', '', d.message || 'Enregistré.'));
    if (d.code) { s.appendChild(document.createTextNode(' ')); s.appendChild(el('strong', 'n56118-code', d.code)); }
    if (d.empreinte_serveur) { s.appendChild(document.createTextNode(' ')); s.appendChild(el('span', '', 'Empreinte du serveur :')); s.appendChild(document.createTextNode(' ')); s.appendChild(el('code', '', d.empreinte_serveur)); }
    if (d.empreinte_poste) { s.appendChild(document.createTextNode(' ')); s.appendChild(el('span', '', 'Empreinte de ce poste :')); s.appendChild(document.createTextNode(' ')); s.appendChild(el('code', '', d.empreinte_poste)); }
  }
  function envoyer(n, api, corps) {
    var s = statutDe(n); if (s) s.textContent = 'Enregistrement…';
    poster(api, Object.assign({ cle: cle() }, corps)).then(function (d) {
      afficher(n, d);
      if (!d.code && !d.empreinte_poste) setTimeout(function () { window.location.reload(); }, 1200);
    }).catch(function (x) { if (s) s.textContent = x.message; });
  }
  document.addEventListener('click', function (ev) {
    var b = ev.target.closest('button[data-dlg56118-api]'); if (!b || b.form) return;
    ev.preventDefault();
    var corps = {}; Object.keys(b.dataset).forEach(function (k) { if (k !== 'dlg56118Api') corps[k] = b.dataset[k]; });
    envoyer(b, b.dataset.dlg56118Api, corps);
  });
  document.addEventListener('submit', function (ev) {
    var f = ev.target.closest('form[data-dlg56118-api]'); if (!f) return;
    ev.preventDefault();
    var corps = {}; Array.prototype.forEach.call(f.elements, function (x) { if (x.name) corps[x.name] = x.value; });
    envoyer(f, f.dataset.dlg56118Api, corps);
  });

  var zone = document.getElementById('n5673-delegation');
  if (!zone) return;
  var liste = zone.querySelector('[data-dlg56118-liste]'), statut = zone.querySelector('[data-dlg56118-statut]');
  var form = zone.querySelector('form[data-dlg56118-lancer]');
  function rendre(d) {
    var dl = d.delegation || {};
    if (statut) {
      var prets = (dl.postes || []).filter(function (p) { return p.joignable; });
      statut.textContent = '';
      statut.appendChild(el('strong', '', prets.length ? 'Étapes confiées à : ' + prets.map(function (p) { return p.libelle; }).join(', ')
        : 'En attente d’un poste connecté : aucun poste ne s’est manifesté récemment.'));
    }
    if (!liste) return;
    liste.textContent = '';
    if (!(dl.etapes || []).length) return;
    liste.appendChild(el('h4', '', 'Étapes confiées'));
    var ul = el('ul', 'n56118-liste');
    dl.etapes.forEach(function (x) {
      var li = el('li'); li.dataset.etat = x.etat;
      li.appendChild(el('strong', '', x.libelle));
      if (x.precision) { li.appendChild(document.createTextNode(' · ')); li.appendChild(el('span', '', x.precision)); }
      li.appendChild(document.createTextNode(' · ')); li.appendChild(el('span', '', x.tache));
      if (x.site) { li.appendChild(document.createTextNode(' ')); li.appendChild(el('span', 'ax-muted', '(' + x.site + ')')); }
      if ((x.actions || []).indexOf('choisir') >= 0) {
        (dl.postes || []).filter(function (p) { return p.joignable; }).forEach(function (p) {
          var b = el('button', 'ax-btn', p.libelle); b.type = 'button'; b.setAttribute('data-dlg56118-api', 'm56109/poste/choisir-poste');
          b.dataset.id = x.id; b.dataset.poste = p.court; li.appendChild(document.createTextNode(' ')); li.appendChild(b);
        });
      }
      if ((x.actions || []).indexOf('annuler') >= 0) {
        var a = el('button', 'ax-btn ghost', 'Annuler'); a.type = 'button'; a.setAttribute('data-dlg56118-api', 'm56109/poste/annuler-etape'); a.dataset.id = x.id;
        li.appendChild(document.createTextNode(' ')); li.appendChild(a);
      }
      if (x.message) li.appendChild(el('p', 'ax-muted', x.message));
      ul.appendChild(li);
    });
    liste.appendChild(ul);
  }
  function rafraichir() {
    fetch(prefix + '/api440/m5673/etat', { credentials: 'same-origin', cache: 'no-store' }).then(lire).then(rendre).catch(function () {});
  }
  if (form) form.addEventListener('submit', function (ev) {
    ev.preventDefault();
    var b = form.querySelector('button[type="submit"]'); b.disabled = true;
    poster('m5673/lancer', { tache: form.elements.tache.value, site: form.elements.site.value, dossier: form.elements.dossier.value,
                             mission: form.elements.mission ? form.elements.mission.value : '', cle: cle() })
      .then(function (d) { if (statut) { statut.textContent = ''; statut.appendChild(el('strong', '', d.message || 'Enregistré.')); } form.elements.tache.value = ''; rafraichir(); })
      .catch(function (x) { if (statut) statut.textContent = x.message; })
      .then(function () { b.disabled = false; });
  });
  setInterval(rafraichir, 5000);
})();

(function () {
  'use strict';
  if (window.__axiorhub5673) return;
  window.__axiorhub5673 = true;
  var root = document.getElementById('n5673');
  if (!root) return;
  var meta = function (n) { return (document.querySelector('meta[name="' + n + '"]') || {}).content || ''; };
  var prefix = meta('axiorhub-prefix'), csrf = meta('axiorhub-csrf');
  var cfg = {};
  try { cfg = JSON.parse((document.getElementById('n5673-config') || {}).textContent || '{}'); } catch (e) { cfg = {}; }
  var ordalie = cfg.ordalie || {};
  var live = document.getElementById('n5673-live');
  var confirmations = document.getElementById('n5673-confirmations');
  var technique = root.querySelector('[data-n5673-technique]');
  var timer = null;
  var shown = '';
  var form = root.querySelector('form[data-n5673="lancer"]');
  var site = form ? form.querySelector('select[name=site]') : null;
  var optionsOrdalie = form ? form.querySelector('[data-n5673-ordalie]') : null;
  var STATES = { demarrage: 'Démarrage…', en_cours: 'L’agent travaille', validation: 'Votre accord est demandé', site_a_autoriser: 'Nouveau site à autoriser',
    attente_avocat: 'L’agent vous attend', main_a_l_avocat: 'Vous avez la main', termine: 'Terminé', arrete: 'Arrêté', erreur: 'Interrompu',
    // 5.6.109 (lot O) : transfert non acquitté, pause, blocage, limite et fin sans preuve ne sont jamais présentés comme « terminé »
    transfert_de_controle: 'Transfert de la main en cours : attendez avant toute saisie', en_pause: 'IA en pause : l’agent attend',
    besoin_utilisateur: 'L’agent a besoin de vous', limite_atteinte: 'Limite atteinte : à reprendre', a_verifier: 'À vérifier : preuve attendue absente' };
  var FINALS = ['termine', 'arrete', 'erreur', 'limite_atteinte', 'a_verifier'];
  var CONFIRMATIONS = ['consequence', 'site'];   // au-dessus du champ ; « ordalie_question » : v56113-ordalie-agent.js ; le reste : carte de mission

  function el(tag, cls, text) { var n = document.createElement(tag); if (cls) n.className = cls; if (text !== undefined) n.textContent = text; return n; }
  function toast(message, bad) {
    var box = document.getElementById('ax-toast');
    if (!box) { box = el('div'); box.id = 'ax-toast'; box.setAttribute('role', 'status'); document.body.appendChild(box); }
    var t = el('div', 'ax-toast' + (bad ? ' bad' : ''), message); box.appendChild(t); setTimeout(function () { t.remove(); }, bad ? 9000 : 5000);
  }
  function lire(r) {
    return r.json().catch(function () { return { error: 'reponse_invalide', message: 'Réponse inattendue du serveur.' }; })
      .then(function (d) { if ((d && d.error) || !r.ok) throw new Error((d && (d.message || d.error)) || ('HTTP ' + r.status)); return d; });
  }
  function api(name, body) {
    var opts = body === undefined ? { credentials: 'same-origin' } : { method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }, body: JSON.stringify(body) };
    return fetch(prefix + '/api440/m5673/' + name, opts).then(lire);
  }
  function cle() {
    var t = new Uint8Array(16); window.crypto.getRandomValues(t);
    return 'o113-' + Array.prototype.map.call(t, function (o) { return ('0' + o.toString(16)).slice(-2); }).join('');
  }
  function ordalieApi(route, corps) {
    return fetch(ordalie.api + route, { method: 'POST', credentials: 'same-origin', cache: 'no-store',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }, body: JSON.stringify(Object.assign({ cle: cle() }, corps)) }).then(lire);
  }
  function button(label, cls, onClick) { var b = el('button', 'ax-btn' + (cls ? ' ' + cls : ''), label); b.type = 'button'; b.addEventListener('click', onClick); return b; }
  function act(name, body) { return api(name, body).then(function (d) { if (d.message) toast(d.message); refresh(); }).catch(function (x) { toast(x.message, true); }); }
  function signalerOrdalie() { document.dispatchEvent(new CustomEvent('ax113:rafraichir')); }

  function zoneConfirmation() {
    var z = confirmations && confirmations.querySelector('[data-n5673-confirmation]');
    if (!z && confirmations) { z = el('div'); z.setAttribute('data-n5673-confirmation', ''); confirmations.insertBefore(z, confirmations.firstChild); }
    return z;
  }

  function attenteBloc(s) {
    var box = el('div', 'n5673-ask'); box.setAttribute('role', 'alert');
    box.appendChild(el('p', 'n5673-ask-question', s.attente.question)); if (s.attente.description) box.appendChild(el('p', 'ax-muted', s.attente.description));
    var bar = el('div', 'n5673-actions');
    if (s.attente.kind === 'consequence') {
      bar.appendChild(button(s.attente.oui || 'Autoriser', '', function () { act('decision', { id: s.id, choix: 'autoriser' }); }));   // 5.6.134 : « Oui, c'est ce service »
      bar.appendChild(button(s.attente.non || 'Refuser', 'ghost', function () { act('decision', { id: s.id, choix: 'refuser' }); }));
    } else if (s.attente.libelle) {   // 5.6.134 (lot MCP) : « Enregistrer cette clé » — aucun champ de réponse : une clé n'y a pas sa place
      bar.appendChild(button(s.attente.libelle, '', function () { act('decision', { id: s.id, choix: 'reprendre' }); }));
    } else if (s.attente.kind === 'site') {
      bar.appendChild(button('Autoriser une fois', '', function () { act('decision', { id: s.id, choix: 'autoriser' }); }));
      bar.appendChild(button('Toujours autoriser', 'ghost', function () { act('decision', { id: s.id, choix: 'toujours' }); }));
      bar.appendChild(button('Refuser', 'ghost', function () { act('decision', { id: s.id, choix: 'refuser' }); }));
    } else if (s.attente.kind === 'ordalie_question') {
      // repli si v56113-ordalie-agent.js n'est pas chargé : une option, une réponse libre ou « Passer »
      (s.attente.options || []).forEach(function (o, i) {
        bar.appendChild(button(o.titre + (o.detail ? ' — ' + o.detail : ''), 'ghost', function () { act('decision', { id: s.id, choix: 'option', reponse: String(i) }); }));
      });
      var libre = el('input'); libre.type = 'text'; libre.placeholder = 'Tapez votre réponse…'; libre.setAttribute('aria-label', 'Réponse à Ordalie');
      bar.appendChild(libre);
      bar.appendChild(button('Répondre', '', function () { if (libre.value.trim()) act('decision', { id: s.id, choix: 'texte', reponse: libre.value.trim() }); }));
      bar.appendChild(button('Passer', 'ghost', function () { act('decision', { id: s.id, choix: 'passer' }); }));
    } else {
      // 5.6.113 : connexion refusée dans le navigateur piloté (Google) : fenêtre normale, même profil, sans pilotage ; Reprendre après sa fermeture
      var normale = s.fenetre_normale && s.fenetre_normale.etat === 'ouverte';
      if (s.attente.kind === 'connexion' || s.attente.kind === 'question') {
        bar.appendChild(button('Se connecter dans une fenêtre normale', s.attente.kind === 'connexion' ? 'n5673-normale-btn' : 'ghost n5673-normale-btn',
          function () { act('fenetre_normale', { id: s.id }); }));
      }
      if (normale) box.appendChild(el('p', 'n5673-normale-etat', 'Fenêtre normale ouverte : connectez-vous, puis fermez-la ; « Reprendre » sera possible ensuite.'));
      else if (s.fenetre_normale && s.fenetre_normale.etat === 'fermee') box.appendChild(el('p', 'n5673-normale-etat', 'Fenêtre normale fermée : vous pouvez reprendre.'));
      var input = el('input'); input.type = 'text'; input.placeholder = 'Réponse (facultatif)'; input.setAttribute('aria-label', 'Réponse à l’agent');
      bar.appendChild(input);
      var reprendre = button('Reprendre', '', function () { act('decision', { id: s.id, choix: 'reprendre', reponse: input.value }); });
      reprendre.disabled = normale;
      bar.appendChild(reprendre);
    }
    box.appendChild(bar);
    return box;
  }

  function render(s) {
    live.textContent = '';
    var conf = zoneConfirmation();
    if (conf) conf.textContent = '';
    if (technique) technique.textContent = '';
    if (!s) { live.appendChild(el('p', 'ax-muted n5673-aucune', 'Aucune mission en cours : son état s’affichera ici.')); return; }
    var running = FINALS.indexOf(s.etat) < 0;
    var head = el('p', 'n5673-state'); head.appendChild(el('strong', '', (STATES[s.etat] || s.etat) + ' — ')); head.appendChild(document.createTextNode(s.tache));
    live.appendChild(head);
    if (s.main) live.appendChild(el('p', s.main_acquittee ? 'n56109-main ok' : 'n56109-main', s.main_acquittee ? 'La main est à vous : plus aucune commande de l’agent n’est en cours.' : 'Transfert de la main en cours : attendez la confirmation avant toute saisie.'));
    if (s.attente) {
      var delegue = s.attente.kind === 'ordalie_question' && document.querySelector('[data-o113-question]') && window.__ax113agent;
      if (!delegue) {
        var box = attenteBloc(s);
        if (CONFIRMATIONS.indexOf(s.attente.kind) >= 0 || s.attente.kind === 'ordalie_question') { if (conf) conf.appendChild(box); else live.appendChild(box); }
        else live.appendChild(box);
        var key = s.id + '|' + s.attente.question;
        if (key !== shown) { shown = key; box.scrollIntoView({ block: 'nearest' }); }   // la question ne passe pas inaperçue
      }
    }
    if (running) {
      var tools = el('div', 'n5673-actions');
      tools.appendChild(s.main ? button('Rendre la main', '', function () { act('main', { id: s.id, prendre: '0' }); })
        : button('Prendre la main', 'ghost', function () { act('main', { id: s.id, prendre: '1' }); }));
      tools.appendChild(button('Arrêter', 'ghost', function () { act('arreter', { id: s.id }); }));
      live.appendChild(tools);
    }
    if (s.resume) { live.appendChild(el('p', 'n5673-summary', s.resume)); }
    // 5.6.118 (lot C) : motif en mots (« À reprendre », barrière réseau, écriture incertaine) ; le code reste en second
    if (s.motif_lisible) live.appendChild(el('p', 'notice', s.motif_lisible));
    else if (s.erreur) live.appendChild(el('p', 'notice', 'Motif : ' + s.erreur));
    if (s.fichiers && s.fichiers.length) {
      var ul = el('ul', 'n5673-fichiers'); s.fichiers.forEach(function (f) { ul.appendChild(el('li', '', f.nom + (f.dossier ? ' (dossier ' + f.dossier + ', à relire)' : ' (sur ce poste)')
        + (f.type_divergent ? ' — type constaté (' + f.type_constate + ') différent de l’extension : à vérifier, non ouvert' : ''))); });
      live.appendChild(ul);
    }
    if (!running) live.appendChild(button('Fermer le navigateur', 'ghost n5673-fermer', function () { act('fermer', {}); }));
    if (technique) {   // « Détails techniques » : adresse, modèle et pas de l'agent
      if (s.adresse) technique.appendChild(el('p', 'ax-muted', 'Page : ' + s.adresse));
      if (s.modele && s.modele.modele) technique.appendChild(el('p', 'ax-muted n56109-modele', 'Modèle : ' + s.modele.fournisseur + ' · ' + s.modele.modele + ' · ' + s.modele.qualification));
      // 5.6.119 (lot A) : dernière navigation (adresse demandée, adresse constatée, étape, durée), lecture sans navigateur, mode léger
      var nv119 = s.navigation;
      if (nv119) technique.appendChild(el('p', 'ax-muted n119-navigation', 'Dernière navigation : ' + (nv119.demandee || '—')
        + (nv119.constatee && nv119.constatee !== nv119.demandee ? ' → ' + nv119.constatee : '') + ' · étape : ' + nv119.etape_lisible
        + ' · ' + String(nv119.duree).replace('.', ',') + ' s' + (nv119.erreur ? ' · ' + nv119.erreur : '')));
      if (s.lecture) technique.appendChild(el('p', 'ax-muted n119-lecture', s.lecture.voie === 'lecture_http'
        ? 'Page lue sans navigateur : ' + s.lecture.adresse + ' (' + s.lecture.caracteres + ' caractères)'
        : 'Lecture sans navigateur ' + (s.lecture.voie === 'refus' ? 'refusée' : 'remplacée par le navigateur') + ' : ' + s.lecture.adresse + ' (' + s.lecture.raison + ')'));
      if (s.mode_leger && s.mode_leger.ressources_non_chargees) technique.appendChild(el('p', 'ax-muted n119-leger',
        'Mode léger : ' + s.mode_leger.ressources_non_chargees + ' image(s), police(s) ou vidéo(s) non chargée(s).'));
      if (s.limite_reseau) technique.appendChild(el('p', 'ax-muted n119-limite', (s.confidentielle ? 'Mission confidentielle : ressources non déclarées refusées. ' : '') + s.limite_reseau));
      if (s.pas && s.pas.length) {
        technique.appendChild(el('p', 'n5673-pas-titre', 'Pas de l’agent (' + s.pas.length + ')'));
        var ol = el('ol', 'n5673-steps'); s.pas.forEach(function (p) { ol.appendChild(el('li', '', p.t + ' · ' + p.a + (p.d ? ' — ' + p.d : '') + (p.u ? ' · ' + p.u : ''))); });
        technique.appendChild(ol);
      }
    }
    if (!running && timer) { clearInterval(timer); timer = null; }
  }
  function refresh() {
    api('etat').then(function (d) { render(d.seance); if (d.seance && FINALS.indexOf(d.seance.etat) < 0 && !timer) timer = setInterval(refresh, 1500); })
      .catch(function () {});
  }

  // ------------------------------------------------------------------ champ unique : site, dossier, Ordalie choisi tout seul
  function ordalieChoisi() { return !!(site && site.value === 'ordalie'); }
  function majOrdalie() {
    if (optionsOrdalie) optionsOrdalie.hidden = !ordalieChoisi();
    var dossiers = form && form.elements.dossier;   // Ordalie : jamais pour un dossier réservé (le serveur le refuse aussi)
    if (dossiers) Array.prototype.forEach.call(dossiers.options, function (o) {
      if (!o.hasAttribute('data-reserve')) return;
      o.disabled = ordalieChoisi();
      if (o.disabled && o.selected) dossiers.value = '';
    });
  }
  if (form && site) {
    var auto = true;   // une phrase qui cite Ordalie le choisit, tant que la personne n'a pas choisi le site elle-même
    site.addEventListener('change', function () { auto = false; majOrdalie(); });
    form.elements.tache.addEventListener('input', function () {
      if (!auto || !ordalie.actif) return;
      var cite = /\bordalie\b/i.test(form.elements.tache.value);
      site.value = cite ? 'ordalie' : ''; majOrdalie();
    });
    majOrdalie();
  }
  var formNormale = root.querySelector('form[data-n5673="fenetre_normale"]');
  if (formNormale) formNormale.addEventListener('submit', function (ev) {   // 5.6.113 : connexion par l'avocat dans une fenêtre normale
    ev.preventDefault();
    api('fenetre_normale', { adresse: formNormale.elements.adresse.value }).then(function (d) { toast(d.message || 'Fenêtre ouverte.'); refresh(); })
      .catch(function (x) { toast(x.message, true); });
  });
  if (form) form.addEventListener('submit', function (ev) {
    ev.preventDefault();
    var b = form.querySelector('button[type="submit"]'); b.disabled = true;
    var texte = form.elements.tache.value, dossier = form.elements.dossier.value;
    var envoi;
    if (ordalie.actif && (ordalieChoisi() || (!site.value && /\bordalie\b/i.test(texte)))) {
      var genre = form.querySelector('[name=genre]'), pseudo = form.querySelector('[name=pseudonymiser]'), nouvelle = form.querySelector('[name=nouvelle]');
      envoi = ordalieApi('preparer', { genre: genre ? genre.value : '', dossier: dossier, question: texte, pseudonymiser: !!(pseudo && pseudo.checked),
                                       nouvelle: !!(nouvelle && nouvelle.checked) }).then(function (d) {
        toast(d.etat === 'a_autoriser' ? 'Envoi préparé : vérifiez ce qui part, au-dessus du champ.' : (d.message || 'Envoyé à Ordalie.'));
        form.elements.tache.value = ''; signalerOrdalie(); refresh();
      });
    } else {
      envoi = api('lancer', { tache: texte, dossier: dossier, site: site ? site.value : '', mission: form.elements.mission ? form.elements.mission.value : '' }).then(function (d) {   // 5.6.118 (lot I) : accord de la mission
        toast(d.message || 'Lancé.'); form.elements.tache.value = ''; refresh();
      });
    }
    envoi.catch(function (x) { toast(x.message, true); }).then(function () { b.disabled = false; });
  });
  document.addEventListener('ax113:seance', refresh);   // une réponse ou une reprise depuis la carte d'Ordalie
  refresh();
})();
