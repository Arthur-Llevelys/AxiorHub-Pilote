/* AxiorHub 5.6.113 (RGPD) — page « Données d'une personne » (administrateur).
   Recherche (POST m56113/personnes/rechercher), export, aperçu puis exécution de l'effacement ou de l'anonymisation : rien n'est
   supprimé ni anonymisé sans l'aperçu, le mot de confirmation et les cases cochées. Tout le texte passe par textContent ; chaque phrase
   est un nœud entier (traduite par v5634t.js avec le dictionnaire des écrans), les données (tables, références) à part. */
(function () {
  'use strict';
  var racine = document.querySelector('[data-p113]');
  if (!racine) return;
  function meta(nom) { return (document.querySelector('meta[name="' + nom + '"]') || {}).content || ''; }
  var prefix = meta('axiorhub-prefix'), csrf = meta('axiorhub-csrf');
  var API = prefix + '/api440/m56113/personnes/';
  var statut = racine.querySelector('[data-p113-statut]');
  var resultats = racine.querySelector('[data-p113-resultats]');
  var actions = racine.querySelector('[data-p113-actions]');
  var planZone = racine.querySelector('[data-p113-plan]');
  var formulaire = racine.querySelector('[data-p113-recherche]');
  var termes = '';
  var MODES = {supprime: ' ligne(s) supprimée(s)', anonymise: ' ligne(s) anonymisée(s)', conserve: ' ligne(s) conservée(s), non modifiée(s)'};

  function el(tag, cls, texte) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (texte !== undefined) n.textContent = texte;
    return n;
  }
  function dire(texte, suite) {
    statut.textContent = '';
    statut.appendChild(el('span', '', texte || ''));
    if (suite) { statut.appendChild(document.createTextNode(' ')); statut.appendChild(el('span', '', suite)); }
  }
  function poster(route, corps) {
    return fetch(API + route, {method: 'POST', credentials: 'same-origin', headers: {'Content-Type': 'application/json', 'X-CSRF-Token': csrf},
                               body: JSON.stringify(corps)})
      .then(function (r) { return r.json().then(function (j) { if (!r.ok) { throw new Error(j.message || 'Erreur'); } return j; }); });
  }
  function modulesCoches() {
    return Array.prototype.map.call(actions.querySelectorAll('input[name="modules"]:checked'), function (i) { return i.value; });
  }
  function elementHtml(x) {
    var li = el('li', 'p113-element');
    if (x.type === 'fichier') {
      li.appendChild(el('span', 'p113-genre', 'Fichier'));
      li.appendChild(el('code', 'p113-lieu', x.chemin));
    } else {
      li.appendChild(el('code', 'p113-lieu', x.table + (x.base !== 'desk' ? ' (' + x.base + ')' : '')));
    }
    if (x.dossier) { li.appendChild(el('span', 'p113-genre', 'Dossier')); li.appendChild(el('code', 'p113-dossier', x.dossier)); }
    if (x.reserve) li.appendChild(el('span', 'p113-reserve', 'Dossier réservé (accès journalisé)'));
    li.appendChild(el('q', 'p113-extrait', x.extrait || ''));
    return li;
  }
  function moduleHtml(id, m) {
    var s = el('section', 'p113-module-res');
    s.setAttribute('data-p113-module', id);
    var h = el('h3', '');
    h.appendChild(el('span', '', m.libelle));
    h.appendChild(document.createTextNode(' · '));
    h.appendChild(el('span', '', m.nombre + ' élément(s)'));
    s.appendChild(h);
    var ul = el('ul', 'p113-liste');
    (m.elements || []).forEach(function (x) { ul.appendChild(elementHtml(x)); });
    s.appendChild(ul);
    if (m.pages > 1) {
      var nav = el('p', 'p113-pages');
      nav.appendChild(el('span', '', 'Page ' + m.page + ' sur ' + m.pages));
      [['Précédente', m.page - 1], ['Suivante', m.page + 1]].forEach(function (b) {
        if (b[1] < 1 || b[1] > m.pages) return;
        var bouton = el('button', 'ax-btn ghost', b[0]);
        bouton.type = 'button';
        bouton.addEventListener('click', function () {
          poster('rechercher', {termes: termes, module: id, page: b[1]}).then(function (j) {
            if (j.modules[id]) s.replaceWith(moduleHtml(id, j.modules[id]));
          }).catch(function (err) { dire(err.message); });
        });
        nav.appendChild(bouton);
      });
      s.appendChild(nav);
    }
    return s;
  }
  formulaire.addEventListener('submit', function (ev) {
    ev.preventDefault();
    termes = formulaire.querySelector('textarea[name="termes"]').value;
    dire('Recherche en cours…');
    planZone.textContent = '';
    poster('rechercher', {termes: termes}).then(function (j) {
      resultats.textContent = '';
      Object.keys(j.modules).forEach(function (id) { resultats.appendChild(moduleHtml(id, j.modules[id])); });
      dire(j.message, j.partiel ? 'Résultat partiel (recherche bornée) : affinez les termes.' : '');
      actions.hidden = !Object.keys(j.modules).length;
      Array.prototype.forEach.call(actions.querySelectorAll('input[name="modules"]'), function (i) {
        i.checked = false;   // jamais de choix implicite : l'administrateur coche lui-même les modules
        var l = i.closest('label');
        l.hidden = !j.modules[i.value];
        l.className = j.modules[i.value] ? 'p113-module m50-check' : 'p113-module';   // [hidden] reste effectif (aucune règle d'affichage)
      });
    }).catch(function (err) { dire(err.message); });
  });
  actions.querySelector('[data-p113-exporter]').addEventListener('click', function () {
    dire('Préparation de l’export…');
    poster('exporter', {termes: termes, modules: modulesCoches()}).then(function (j) {
      dire(j.message);
      var a = el('a', 'ax-btn', 'Télécharger l’archive');
      a.href = prefix + '/api440/' + j.url;
      planZone.textContent = '';
      planZone.appendChild(a);
    }).catch(function (err) { dire(err.message); });
  });
  Array.prototype.forEach.call(actions.querySelectorAll('[data-p113-apercu]'), function (b) {
    b.addEventListener('click', function () {
      var action = b.getAttribute('data-p113-apercu');
      var modules = modulesCoches();
      if (!modules.length) { dire('Choisissez au moins un module.'); return; }
      var inclure = actions.querySelector('input[name="inclure_dossiers"]').checked;
      dire('Préparation de l’aperçu…');
      poster('apercu', {termes: termes, modules: modules, action: action, inclure_dossiers: inclure}).then(function (j) {
        dire('Aperçu prêt : rien n’a encore été modifié.');
        afficherPlan(j);
      }).catch(function (err) { dire(err.message); });
    });
  });
  function afficherPlan(j) {
    planZone.textContent = '';
    planZone.appendChild(el('h3', '', j.action === 'effacer' ? 'Ce qui sera effacé' : 'Ce qui sera anonymisé'));
    var ps = el('p', '');
    ps.appendChild(el('span', '', 'Pseudonyme de remplacement :'));
    ps.appendChild(document.createTextNode(' '));
    ps.appendChild(el('code', '', j.pseudonyme));
    planZone.appendChild(ps);
    j.plan.forEach(function (p) {
      var s = el('section', 'p113-plan-module');
      s.appendChild(el('h4', '', p.libelle));
      var ul = el('ul', '');
      p.operations.forEach(function (o) {
        var li = el('li', 'p113-op p113-' + o.mode);
        li.appendChild(el('code', '', o.table + (o.base !== 'desk' ? ' (' + o.base + ')' : '')));
        li.appendChild(document.createTextNode(' · '));
        li.appendChild(el('span', '', o.lignes + MODES[o.mode]));
        if (o.dossiers) { li.appendChild(document.createTextNode(' · ')); li.appendChild(el('span', '', 'dont ' + o.dossiers + ' d’un dossier')); }
        if (o.motif) { li.appendChild(document.createTextNode(' · ')); li.appendChild(el('span', 'p113-motif', o.motif)); }
        ul.appendChild(li);
      });
      if (p.fichiers) ul.appendChild(el('li', 'p113-op p113-anonymise', p.fichiers + ' fichier(s) : contenu anonymisé, fichier gardé'));
      s.appendChild(ul);
      planZone.appendChild(s);
    });
    planZone.appendChild(el('p', 'ax-alert', j.avertissement));
    var f = el('form', 'p113-confirmer');
    var c1 = el('label', 'm50-check');
    var i1 = el('input'); i1.type = 'checkbox'; i1.name = 'irreversible';
    c1.appendChild(i1); c1.appendChild(el('span', '', 'Je comprends que cette opération est irréversible.'));
    f.appendChild(c1);
    var i2 = null;
    if (j.elements_de_dossier) {
      var c2 = el('label', 'm50-check');
      i2 = el('input'); i2.type = 'checkbox'; i2.name = 'conservation_lue';
      c2.appendChild(i2); c2.appendChild(el('span', '', 'J’ai lu le rappel : l’avocat peut devoir conserver les éléments du dossier.'));
      f.appendChild(c2);
    }
    var lbl = el('label', '');
    lbl.appendChild(el('span', '', j.mot === 'EFFACER' ? 'Tapez EFFACER pour confirmer' : 'Tapez ANONYMISER pour confirmer'));
    var mot = el('input'); mot.type = 'text'; mot.name = 'confirmation'; mot.autocomplete = 'off';
    lbl.appendChild(mot);
    f.appendChild(lbl);
    var bouton = el('button', 'ax-btn warn', j.action === 'effacer' ? 'Confirmer l’effacement' : 'Confirmer l’anonymisation');
    bouton.type = 'submit';
    f.appendChild(bouton);
    f.addEventListener('submit', function (ev) {
      ev.preventDefault();
      bouton.disabled = true;
      poster('executer', {termes: termes, action: j.action, jeton: j.jeton, confirmation: mot.value, irreversible: i1.checked,
                          conservation_lue: i2 ? i2.checked : false}).then(function (r) {
        planZone.textContent = '';
        planZone.appendChild(el('p', 'p113-fait', r.message));
        dire(r.message);
      }).catch(function (err) { bouton.disabled = false; dire(err.message); });
    });
    planZone.appendChild(f);
  }
})();
