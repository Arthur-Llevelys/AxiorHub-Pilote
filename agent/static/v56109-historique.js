/* AxiorHub 5.6.109 (lot H, F09 et F10) : « Historique » dans l'assistant existant et dans sa vue agrandie (/assistant).
   - Volet : bouton Historique (horloge + libellé), Nouvelle discussion et Ouvrir en grand dans l'en-tête ; la liste et le fil choisi
     s'affichent dans la zone centrale qui défile ; la saisie, Envoyer et le micro restent en place (aucun déplacement du composeur).
   - Lecture seule : les GET ne lancent rien (le serveur ne met rien en file, ne synchronise ni ne purge) ; « Reprendre cette instruction »
     recopie le texte dans la zone de saisie, sans l'envoyer.
   - Retour : filtres (adresse), discussion choisie, position et état du volet restaurés pour l'onglet (sessionStorage : aucun contenu de
     discussion, sauf le texte qu'on vient d'envoyer, jusqu'à la page suivante) ; brouillon de la vue agrandie gardé côté serveur, privé au
     compte (aucun localStorage).
   5.6.113 (lot 1) : dans le volet, « Supprimer » (corbeille, confirmation, révision lue ; la mémoire du modèle de la discussion est
   effacée), « Corbeille » (restaurer avant l'expiration ; ensuite, purge définitive par le serveur) et « Continuer ici » (le prochain
   envoi poursuit la discussion, dans le même dossier : v567.js lit dock.dataset.h113Fil ; le serveur revérifie propriétaire ou
   participant, dossier et contexte). « Effacer l'affichage » (v567.js) ne supprime rien.
   5.6.117 : sur un écran large, « Historique » ouvre un VOLET À GAUCHE de l'assistant (liste, recherche, corbeille) ; la discussion
   choisie s'affiche dans la zone centrale de l'assistant. Écran étroit, assistant intégré à une page ou pas assez de place à gauche :
   présentation d'avant (dans la zone centrale). « Ouvrir en grand » retient la page de départ ; dans la vue agrandie, « Réduire »
   y revient et rouvre l'assistant en volet, sur la même discussion (sessionStorage de l'onglet : aucun contenu de discussion).
   Texte inséré par textContent uniquement ; aucun HTML reçu n'est injecté. */
(function () {
  'use strict';
  var meta = function (n) { var m = document.querySelector('meta[name="' + n + '"]'); return m ? m.content : ''; };
  var prefix = meta('axiorhub-prefix') || '';
  var csrf = meta('axiorhub-csrf') || '';
  var compte = meta('axiorhub-compte') || 'c';
  var API = prefix + '/api440/m56109/historique/';
  var CLE_VUE = 'h109-vue:' + compte;
  var CLE_RETOUR = 'h117-retour:' + compte, CLE_ROUVRIR = 'h117-rouvrir:' + compte;
  // 5.6.117 : adresse de retour acceptée seulement si c'est un chemin de CE site (préfixe compris), jamais une autre origine
  function retourSur(u) {
    return typeof u === 'string' && u.charAt(0) === '/' && u.charAt(1) !== '/' && u.indexOf('\\') < 0 && !/[\u0000-\u001f]/.test(u)
      && u.indexOf(prefix + '/') === 0 && u.split('?')[0] !== prefix + '/assistant';
  }

  function el(tag, texte, cls) { var n = document.createElement(tag); if (texte !== undefined && texte !== null) n.textContent = texte; if (cls) n.className = cls; return n; }
  // 5.6.133 : `html` est écrit et échappé par le serveur (rendu133.py) ; il est relu dans un document inerte, balises et attributs connus seulement
  var PERMIS = /^(P|UL|OL|LI|STRONG|H4|H5|H6|TABLE|THEAD|TBODY|TR|TH|TD|DIV|A)$/, ATTRIBUTS = /^(class|scope|start|tabindex|href)$/;
  function copier(source, cible) {
    Array.prototype.forEach.call(source.childNodes, function (n) {
      if (n.nodeType === 3) { cible.append(n.nodeValue); return; }
      if (n.nodeType !== 1 || !PERMIS.test(n.tagName)) return;
      var c = document.createElement(n.tagName);
      Array.prototype.forEach.call(n.attributes, function (a) { if (ATTRIBUTS.test(a.name) && (a.name !== 'href' || /^\/(?!\/)/.test(a.value))) c.setAttribute(a.name, a.value); });
      copier(n, c); cible.append(c);
    });
  }
  window.AX134copier = copier;   // 5.6.134 : la même mise en forme dans la carte d'une mission (v567.js)
  function texteDe(m) {
    var n = el('div', m.html ? null : m.contenu, 'h109-texte' + (m.html ? ' h109-riche' : ''));
    if (m.html) copier(new DOMParser().parseFromString(m.html, 'text/html').body, n);
    return n;
  }
  function lire(k) { try { return JSON.parse(sessionStorage.getItem(k) || 'null'); } catch (e) { return null; } }
  function ecrire(k, v) { try { sessionStorage.setItem(k, JSON.stringify(v)); } catch (e) { /* navigation privée */ } }
  function obtenir(chemin) {
    return fetch(API + chemin, { credentials: 'same-origin', headers: { Accept: 'application/json' } }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (d) { if (!r.ok) { throw new Error(d.message || 'Demande refusée.'); } return d; });
    });
  }
  var D = prefix + '/api440/m56109/discussions/';
  function cle113() { var a = new Uint8Array(12); if (window.crypto && crypto.getRandomValues) crypto.getRandomValues(a); else for (var i = 0; i < a.length; i++) a[i] = Math.floor(Math.random() * 256);
    return 'h113-' + Array.prototype.map.call(a, function (x) { return ('0' + x.toString(16)).slice(-2); }).join(''); }
  function poster(action, corps) {   // 5.6.113 (lot 1) : actions sur une discussion (clé d'idempotence, CSRF) ; refus lisible, code conservé
    corps.cle = cle113();
    return fetch(D + action, { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }, body: JSON.stringify(corps) })
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (d) { if (!r.ok) { var e = new Error(d.message || 'Demande refusée.'); e.code = d.error; throw e; } return d; }); });
  }
  function envoyer(chemin, corps, garder) {
    return fetch(API + chemin, { method: 'POST', credentials: 'same-origin', keepalive: !!garder,
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }, body: JSON.stringify(corps) });
  }
  function q(o) { return Object.keys(o).filter(function (k) { return o[k] !== '' && o[k] !== undefined && o[k] !== null; })
    .map(function (k) { return encodeURIComponent(k) + '=' + encodeURIComponent(o[k]); }).join('&'); }
  function dateLocale(iso) { var d = new Date(iso); return isNaN(d) ? '' : d.toLocaleString('fr-FR', { dateStyle: 'short', timeStyle: 'short' }); }

  /* ------------------------------------------------------------------ volet de l'assistant (toutes les pages) */
  function volet() {
    var dock = document.getElementById('ws-ai-dock');
    if (!dock || dock.querySelector('#h109-historique')) return;
    var tete = dock.querySelector('.ws-ai-tete'), corps = dock.querySelector('.ws-ai-body');
    if (!tete || !corps) return;
    var etat = lire(CLE_VUE + ':volet') || { ouvert: false, fil: '', q: '' };
    var bouton = el('button', null, 'h109-tete-bouton'); bouton.type = 'button'; bouton.id = 'h109-historique';
    bouton.setAttribute('aria-expanded', 'false'); bouton.setAttribute('aria-controls', 'h109-panneau');
    // 5.6.119 (lot V) : trois boutons homogènes (icône SVG en currentColor + libellé) ; « Nouvelle discussion » mis en avant (v56119-volet.css)
    function icone(traces) {
      var NS = 'http://www.w3.org/2000/svg', svg = document.createElementNS(NS, 'svg');
      [['class', 'h109-icone v119-ico'], ['viewBox', '0 0 24 24'], ['aria-hidden', 'true'], ['focusable', 'false'], ['fill', 'none'], ['stroke', 'currentColor'],
       ['stroke-width', '1.8'], ['stroke-linecap', 'round'], ['stroke-linejoin', 'round']].forEach(function (x) { svg.setAttribute(x[0], x[1]); });
      traces.forEach(function (d) { var p = document.createElementNS(NS, 'path'); p.setAttribute('d', d); svg.appendChild(p); });
      return svg;
    }
    bouton.title = 'Historique';
    bouton.append(icone(['M12 3.5a8.5 8.5 0 1 1 0 17a8.5 8.5 0 0 1 0-17z', 'M12 7.5V12l3 2']), el('span', 'Historique'));
    var nouvelle = el('button', null, 'h109-tete-bouton v119-nouvelle'); nouvelle.type = 'button'; nouvelle.id = 'h109-nouvelle';
    nouvelle.append(icone(['M4 5.5h16v10.5H10l-4.5 3.5V16H4z', 'M12 8v5', 'M9.5 10.5h5']), el('span', 'Nouvelle discussion'));
    var grand = el('a', null, 'h109-tete-bouton'); grand.id = 'h109-grand'; grand.href = prefix + '/assistant?vue=historique';
    grand.title = 'Ouvrir en grand';
    grand.append(icone(['M14 4h6v6', 'M20 4l-6.5 6.5', 'M10 20H4v-6', 'M4 20l6.5-6.5']), el('span', 'Ouvrir en grand'));
    grand.addEventListener('click', function () { var ici = location.pathname + location.search; if (retourSur(ici)) ecrire(CLE_RETOUR, ici); });
    var barre = el('div', null, 'h109-tete-barre'); barre.setAttribute('role', 'group'); barre.setAttribute('aria-label', 'Discussions');
    barre.append(bouton, nouvelle, grand);
    var avant = tete.querySelector('#ws-ai-wide') || tete.querySelector('#ws-ai-close');
    tete.insertBefore(barre, avant);

    var panneau = el('section', null, 'h109-panneau'); panneau.id = 'h109-panneau'; panneau.hidden = true; panneau.setAttribute('aria-label', 'Historique des discussions');
    var recherche = el('input'); recherche.type = 'search'; recherche.maxLength = 200; recherche.placeholder = 'Rechercher une discussion'; recherche.setAttribute('aria-label', 'Rechercher une discussion');
    var liste = el('ul', null, 'h109-fils'); liste.setAttribute('aria-label', 'Discussions');
    var suite = el('button', 'Discussions suivantes', 'h109-suite'); suite.type = 'button'; suite.hidden = true;
    var fil = el('div', null, 'h109-fil-volet'); fil.hidden = true;
    var statut = el('p', '', 'h109-statut'); statut.setAttribute('role', 'status');
    var bCorbeille = el('button', 'Corbeille', 'h109-bouton-lien h113-corbeille'); bCorbeille.type = 'button'; bCorbeille.id = 'h113-corbeille';
    bCorbeille.setAttribute('aria-controls', 'h113-corbeille-liste'); bCorbeille.setAttribute('aria-expanded', 'false');
    var corbeille = el('section', null, 'h113-corbeille-liste'); corbeille.id = 'h113-corbeille-liste'; corbeille.hidden = true;
    corbeille.setAttribute('aria-label', 'Corbeille des discussions');
    var teteVolet = el('div', null, 'h117-tete-volet'), fermerVolet = el('button', '×', 'h117-fermer-volet'); fermerVolet.type = 'button';
    fermerVolet.setAttribute('aria-label', 'Fermer l’historique'); fermerVolet.title = 'Fermer l’historique';
    teteVolet.append(el('h3', 'Historique', 'h117-titre-volet'), fermerVolet);
    panneau.append(teteVolet, recherche, bCorbeille, statut, liste, suite, corbeille, fil);
    corps.insertBefore(panneau, corps.firstChild);
    // 5.6.117 : volet à gauche quand la place le permet (écran large, assistant flottant, au moins 300 px libres à sa gauche)
    var largeur = window.matchMedia ? window.matchMedia('(min-width: 961px)') : null;
    function cote() {
      if (dock.hidden || dock.classList.contains('ws-ai-dock--embedded') || !largeur || !largeur.matches) return false;
      return dock.getBoundingClientRect().left >= 300;
    }
    function placer() {
      var c = !panneau.hidden && cote();
      dock.classList.toggle('h117-cote', c);
      if (c) {
        if (panneau.parentNode !== dock) dock.appendChild(panneau);
        if (fil.parentNode !== corps) corps.insertBefore(fil, corps.firstChild);
        panneau.style.width = Math.round(Math.min(384, dock.getBoundingClientRect().left - 16)) + 'px';
      } else {
        if (panneau.parentNode !== corps) corps.insertBefore(panneau, corps.firstChild);
        if (fil.parentNode !== panneau) panneau.append(fil);
        panneau.style.width = '';
      }
    }
    window.addEventListener('resize', function () { clearTimeout(placer._t); placer._t = setTimeout(placer, 150); });
    if (window.ResizeObserver) new ResizeObserver(function () { clearTimeout(placer._t); placer._t = setTimeout(placer, 150); }).observe(dock);
    fermerVolet.addEventListener('click', function () { basculer(false); bouton.focus(); });
    var curseur = null;
    var suiteFil = el('p', null, 'h113-suite'); suiteFil.hidden = true; suiteFil.setAttribute('role', 'status'); suiteFil.id = 'h113-suite';
    corps.insertBefore(suiteFil, panneau.nextSibling);
    function arreterSuite(message) {
      delete dock.dataset.h113Fil; delete dock.dataset.h113Dossier; suiteFil.hidden = true; suiteFil.textContent = '';
      if (message) statut.textContent = message;
    }
    window.axh113ArreterSuite = arreterSuite;
    function continuerIci(thread) {
      var dossier = dock.querySelector('#ws-ai-matter');
      delete dock.dataset.h113Fil; delete dock.dataset.h113Dossier;   // la suite précédente cède la place sans message « nouvelle discussion »
      if (dossier) {
        if (thread.matter && !Array.prototype.some.call(dossier.options, function (o) { return o.value === thread.matter; })) dossier.append(new Option(thread.matter, thread.matter));
        dossier.value = thread.matter || ''; dossier.dispatchEvent(new Event('change', { bubbles: true }));
      }
      dock.dataset.h113Fil = thread.id; dock.dataset.h113Dossier = thread.matter || '';
      suiteFil.textContent = '';
      var arret = el('button', 'Arrêter', 'h109-bouton-lien'); arret.type = 'button';
      arret.addEventListener('click', function () { arreterSuite('La prochaine instruction ouvrira une nouvelle discussion.'); });
      suiteFil.append(el('span', 'Suite de la discussion : ' + (thread.title || 'Discussion') + (thread.matter ? ' (dossier ' + thread.matter + ')' : '') + ' · '), arret);
      suiteFil.hidden = false;
      basculer(false);
      var t = document.getElementById('ws-ai-question'); if (t) t.focus();
    }
    function chargerCorbeille() {
      corbeille.textContent = ''; corbeille.append(el('p', 'Chargement…', 'h109-note'));
      return obtenir('corbeille').then(function (d) {
        corbeille.textContent = '';
        corbeille.append(el('h3', 'Corbeille', 'h109-fil-titre'),
          el('p', 'Discussions supprimées : restaurables pendant ' + d.jours + ' jours, puis effacées définitivement.', 'h109-note'));
        var ul = el('ul', null, 'h109-fils');
        (d.items || []).forEach(function (x) {
          var li = el('li', null, 'h109-ligne');
          li.append(el('span', x.title, 'h109-titre'), el('span', 'Supprimée le ' + dateLocale(x.deleted_at) + (x.matter ? ' · ' + x.matter : ''), 'h109-meta'));
          if (x.restaurable) {
            var r = el('button', 'Restaurer', 'h109-bouton-lien'); r.type = 'button';
            r.addEventListener('click', function () {
              r.disabled = true;
              poster('restaurer', { id: x.id, revision: x.revision }).then(function () {
                statut.textContent = 'Discussion restaurée.'; curseur = null; charger(false); chargerCorbeille();
              }).catch(function (e) { r.disabled = false; statut.textContent = e.message + (e.code === 'conflit_de_revision' ? ' (Actualisez.)' : ''); });
            });
            li.append(r);
          } else {
            li.append(el('span', 'Délai de restauration dépassé', 'h109-meta'));
          }
          ul.append(li);
        });
        if (!(d.items || []).length) ul.append(el('li', 'La corbeille est vide.', 'h109-note'));
        corbeille.append(ul);
      }).catch(function (e) { corbeille.textContent = ''; corbeille.append(el('p', e.message || 'Corbeille indisponible.', 'h109-note')); });
    }
    bCorbeille.addEventListener('click', function () {
      var ouvrir = corbeille.hidden;
      corbeille.hidden = !ouvrir; liste.hidden = ouvrir; suite.hidden = ouvrir || !curseur; fil.hidden = true;
      bCorbeille.setAttribute('aria-expanded', String(ouvrir)); bCorbeille.textContent = ouvrir ? '← Toutes les discussions' : 'Corbeille';
      if (ouvrir) chargerCorbeille();
    });

    function memoriser() { ecrire(CLE_VUE + ':volet', { ouvert: !panneau.hidden, fil: fil.hidden ? '' : (fil.dataset.fil || ''), q: recherche.value, y: corps.scrollTop }); }
    function ligne(x) {
      var li = el('li', null, 'h109-ligne'), b = el('button', null, 'h109-lien'); b.type = 'button';
      b.append(el('span', x.title, 'h109-titre'), el('span', dateLocale(x.updated) + ' · ' + x.dossier + ' · ' + x.etat_libelle, 'h109-meta'));
      if (x.extrait) b.append(el('span', x.extrait, 'h109-extrait'));
      b.addEventListener('click', function () { ouvrirFil(x.id); });
      li.dataset.fil = x.id; if (fil.dataset.fil === x.id && !fil.hidden) li.classList.add('h109-choisi');
      li.append(b); return li;
    }
    function charger(ajouter) {
      statut.textContent = 'Chargement…';
      var params = { limite: 20, q: recherche.value.trim() };
      if (ajouter && curseur) params.apres = curseur;
      return obtenir('fils?' + q(params)).then(function (d) {
        if (!ajouter) liste.textContent = '';
        (ajouter ? [] : d.epinglees || []).concat(d.items || []).forEach(function (x) { liste.append(ligne(x)); });
        curseur = d.next || null; suite.hidden = !curseur;
        statut.textContent = liste.children.length ? '' : 'Aucune discussion pour le moment.';
      }).catch(function (e) { statut.textContent = e.message || 'Historique indisponible pour le moment.'; });
    }
    function choisir(id) { Array.prototype.forEach.call(liste.children, function (li) { li.classList.toggle('h109-choisi', li.dataset.fil === id); }); }
    function ouvrirFil(id) {
      var lateral = dock.classList.contains('h117-cote');
      fil.hidden = false; fil.dataset.fil = id; fil.textContent = ''; corbeille.hidden = true;
      if (lateral) { choisir(id); corps.scrollTop = 0; }
      else { liste.hidden = true; suite.hidden = true; recherche.hidden = true; bCorbeille.hidden = true; }
      statut.textContent = 'Chargement…';
      grand.href = prefix + '/assistant?' + q({ vue: 'historique', thread: id });
      obtenir('messages?' + q({ id: id, limite: 50 })).then(function (d) {
        statut.textContent = '';
        var retour = el('button', lateral ? '× Fermer cette discussion' : '← Toutes les discussions', 'h109-retour'); retour.type = 'button';
        function versListe() { fil.hidden = true; liste.hidden = false; recherche.hidden = false; bCorbeille.hidden = false; suite.hidden = !curseur; grand.href = prefix + '/assistant?vue=historique'; choisir(''); memoriser(); }
        retour.addEventListener('click', versListe);
        fil.append(retour, el('h3', d.thread.title || 'Discussion', 'h109-fil-titre'),
          el('p', 'Rouvrir une discussion ne relance aucune instruction.', 'h109-note'));
        (d.items || []).forEach(function (m) {
          var a = el('article', null, 'h109-message h109-' + m.role);
          a.append(el('p', (m.role === 'user' ? 'Vous' : 'Assistant — à relire') + ' · ' + dateLocale(m.created) + ' · ' + m.etat_libelle, 'h109-meta'), texteDe(m));
          if (m.maintien && window.axiorhubMaintien135) a.append(window.axiorhubMaintien135.bloc(m.maintien));   // 5.6.135
          if (m.role === 'user' && !m.masque && d.thread.peut_continuer) {
            var r = el('button', 'Reprendre cette instruction', 'h109-reprendre'); r.type = 'button';
            r.addEventListener('click', function () { var t = document.getElementById('ws-ai-question'); if (t) { t.value = m.contenu; t.dispatchEvent(new Event('input', { bubbles: true })); t.focus(); } });
            a.append(r);
          }
          fil.append(a);
        });
        var actions = el('div', null, 'h113-actions'); actions.setAttribute('role', 'group'); actions.setAttribute('aria-label', 'Actions sur la discussion');
        if (d.thread.peut_continuer) {
          var ici = el('button', 'Continuer ici', 'ax-btn h113-continuer-ici'); ici.type = 'button';
          ici.title = 'Votre prochaine instruction poursuit cette discussion, dans le même dossier.';
          ici.addEventListener('click', function () { continuerIci(d.thread); });
          actions.append(ici);
        }
        var continuer = el('a', d.thread.peut_continuer ? 'Continuer cette discussion (vue agrandie)' : 'Ouvrir en grand', 'h109-continuer');
        continuer.href = grand.href; actions.append(continuer);
        if (d.thread.proprietaire) {
          var sup = el('button', 'Supprimer', 'ax-btn ghost h113-supprimer'); sup.type = 'button';
          sup.title = 'Placer la discussion dans la corbeille et effacer sa mémoire dans le modèle';
          sup.addEventListener('click', function () {
            if (!window.confirm('Supprimer cette discussion pour tous les participants ? Elle va dans la corbeille (restaurable pendant le délai du cabinet, puis effacée définitivement). '
              + 'Sa mémoire dans le modèle est effacée tout de suite. Aucune pièce, aucun courriel ni aucun document n’est supprimé.')) return;
            sup.disabled = true;
            poster('supprimer', { id: id, revision: d.thread.revision, confirmation: 'supprimer_pour_tous' }).then(function () {
              if (dock.dataset.h113Fil === id) arreterSuite('');
              versListe(); curseur = null; charger(false).then(function () { statut.textContent = 'Discussion placée dans la corbeille. Sa mémoire dans le modèle est effacée.'; });
            }).catch(function (e) { sup.disabled = false; statut.textContent = e.message + (e.code === 'conflit_de_revision' ? ' (Actualisez la discussion.)' : ''); });
          });
          actions.append(sup);
        }
        fil.append(actions);
        memoriser();
      }).catch(function (e) { statut.textContent = e.message || 'Discussion introuvable.'; });
    }
    function basculer(ouvrir) {
      panneau.hidden = !ouvrir; bouton.setAttribute('aria-expanded', String(ouvrir));
      if (!ouvrir) fil.hidden = true;
      placer();
      if (ouvrir && !liste.children.length) charger(false);
      if (ouvrir) { corps.scrollTop = 0; recherche.focus({ preventScroll: true }); }
      memoriser();
    }
    bouton.addEventListener('click', function () { basculer(panneau.hidden); });
    nouvelle.addEventListener('click', function () {
      // un fil vide : rien n'est supprimé ni relancé, le brouillon reste ; l'affichage du fil précédent est simplement replié
      basculer(false); arreterSuite('');
      var effacer = dock.querySelector('#ws-ai-clear'); if (effacer) effacer.click();
      var t = document.getElementById('ws-ai-question'); if (t) t.focus();
    });
    var minuterie = 0;
    recherche.addEventListener('input', function () { clearTimeout(minuterie); minuterie = setTimeout(function () { curseur = null; charger(false); memoriser(); }, 300); });
    suite.addEventListener('click', function () { charger(true); });
    corps.addEventListener('scroll', function () { if (!panneau.hidden) { clearTimeout(corps._h109); corps._h109 = setTimeout(memoriser, 200); } }, { passive: true });
    // retour : l'état du volet est repris à la réouverture (même onglet, même compte), jamais le contenu
    if (etat && etat.ouvert) {
      recherche.value = etat.q || '';
      var rendre = function () {
        if (dock.hidden) return;
        basculer(true);
        var suiteFil = etat.fil ? ouvrirFil(etat.fil) : null;
        if (etat.y) setTimeout(function () { corps.scrollTop = etat.y; }, 400);
        etat = null; return suiteFil;
      };
      new MutationObserver(function (_, obs) { if (!dock.hidden && etat) { rendre(); obs.disconnect(); } }).observe(dock, { attributes: true, attributeFilter: ['hidden'] });
      if (!dock.hidden) rendre();
    }
    if (lire(CLE_ROUVRIR)) {   // 5.6.117 : « Réduire » depuis la vue agrandie : l'assistant se rouvre en volet sur cette page
      try { sessionStorage.removeItem(CLE_ROUVRIR); } catch (e) { /* */ }
      var rouvrir = function () { var l = document.getElementById('ws-ai-launcher'); if (l && dock.hidden) l.click(); };
      if (document.readyState === 'complete') setTimeout(rouvrir, 0); else window.addEventListener('load', function () { setTimeout(rouvrir, 0); });
    }
  }

  /* ------------------------------------------------------------------ vue agrandie (/assistant?vue=historique) */
  // 5.6.134 : une discussion s'ouvre sur la dernière question, sa réponse juste dessous (et non sur la fin d'une longue réponse)
  function derniere(m) {
    var q = m && m.querySelectorAll(':scope > .h109-user'); if (!q || !q.length) { if (m) m.scrollTop = m.scrollHeight; return; }
    m.scrollTop += q[q.length - 1].getBoundingClientRect().top - m.getBoundingClientRect().top;
  }
  function vueAgrandie() {
    var racine = document.querySelector('[data-h109]');
    if (!racine || racine.dataset.h109Pret) return;
    racine.dataset.h109Pret = '1';
    var cleVue = CLE_VUE + ':page:' + location.pathname;
    // position : gardée au départ de la page, rendue au retour (filtres et discussion choisie sont dans l'adresse)
    window.addEventListener('pagehide', function () {
      var l = racine.querySelector('[data-h109-liste]'), m = racine.querySelector('[data-h109-messages]');
      ecrire(cleVue, { url: location.search, y: window.scrollY, liste: l ? l.scrollTop : 0, messages: m ? m.scrollTop : 0, n: m ? m.children.length : 0 });
    });
    var sauve = lire(cleVue);
    if (sauve && sauve.url === location.search) {
      window.scrollTo(0, sauve.y || 0);
      var l = racine.querySelector('[data-h109-liste]'), m = racine.querySelector('[data-h109-messages]');
      if (l) l.scrollTop = sauve.liste || 0;
      if (m && sauve.n === m.children.length) m.scrollTop = sauve.messages || 0; else derniere(m);
    } else {
      var m2 = racine.querySelector('[data-h109-messages]'); derniere(m2);
    }
    var choisi = racine.querySelector('.h109-choisi a'); if (choisi && choisi.scrollIntoView) choisi.scrollIntoView({ block: 'nearest' });

    // 5.6.117 : « Réduire » : retour à la page de départ, assistant rouvert en volet sur la discussion affichée
    var reduire = racine.querySelector('[data-h109-reduire]');
    if (reduire) {
      var depart = lire(CLE_RETOUR);
      if (retourSur(depart)) reduire.href = depart;
      reduire.addEventListener('click', function () {
        var fil = new URLSearchParams(location.search).get('thread') || '';
        ecrire(CLE_VUE + ':volet', { ouvert: !!fil, fil: fil, q: '' });
        ecrire(CLE_ROUVRIR, 1);
      });
    }

    // brouillon privé, côté serveur (un par fil, et un pour « Nouvelle discussion »)
    var zone = racine.querySelector('[data-h109-brouillon]');
    if (zone) {
      var contexte = 'fil:' + zone.dataset.h109Brouillon, envoye = 'h109-envoye:' + compte + ':' + contexte;
      // 5.6.134 : le texte envoyé est gardé dans l'onglet jusqu'à la page suivante ; si l'envoi a échoué (PostgreSQL muet, réseau), il revient ici
      var envoi = lire(envoye), texteEnvoye = envoi && typeof envoi.texte === 'string' ? envoi.texte.trim() : '';
      var parti = /[?&]job=/.test(location.search) || Array.prototype.some.call(racine.querySelectorAll('.h109-user [data-h109-texte]'), function (n) { return n.textContent.trim() === texteEnvoye; });
      try {
        if (parti) Object.keys(sessionStorage).forEach(function (k) { if (k.indexOf('h109-envoye:' + compte + ':') === 0) sessionStorage.removeItem(k); });
        else sessionStorage.removeItem(envoye);
      } catch (e) { /* navigation privée */ }
      if (envoi) {
        if (!parti && texteEnvoye && !zone.value) {
          zone.value = envoi.texte;
          var garde = el('p', 'Ce texte n’a pas été envoyé. Il est gardé ici.', 'h109-note'); garde.setAttribute('role', 'status');
          zone.insertAdjacentElement('afterend', garde);
          envoyer('brouillon', { contexte: contexte, texte: zone.value }).catch(function () { /* brouillon facultatif */ });
        }
      }
      else if (!zone.value) {
        obtenir('brouillon?' + q({ contexte: contexte })).then(function (d) { if (d.texte && !zone.value) zone.value = d.texte; }).catch(function () { /* brouillon facultatif */ });
      }
      var minute = 0;
      zone.addEventListener('input', function () { clearTimeout(minute); minute = setTimeout(function () { envoyer('brouillon', { contexte: contexte, texte: zone.value }); }, 1200); });
      // 5.6.118 (lot L, décision 4) : « Refuser » de 3 s AVANT l'envoi quand l'assistant passe par Unsloth (une fois par conversation ; le
      // serveur dit s'il faut l'afficher et garde le premier choix du fil). L'envoi part ensuite, avec le choix vu ; rien ne part avant.
      // Écouteur en phase de capture : il passe avant celui de htmx (formulaire hx-post), qui n'envoie qu'au second passage.
      if (zone.form) zone.form.addEventListener('submit', function (ev) {
        var f = zone.form;
        if (f.dataset.m118Pret || !window.AX118) return;
        ev.preventDefault();
        ev.stopImmediatePropagation();
        if (f.dataset.m118Attente) return;
        f.dataset.m118Attente = '1';
        var bouton = ev.submitter || f.querySelector('button:not([type=button])'); if (bouton) bouton.disabled = true;
        var valeur = function (n) { var c = f.elements[n]; return (c && c.value) || ''; };
        window.AX118.avantEnvoi({ dossier: valeur('matter'), fil: valeur('thread') }).then(function (choix) {
          var ancien = f.querySelector('input[name="outils118"]'); if (ancien) ancien.remove();
          if (choix === 'accepte' || choix === 'refuse') { var i = document.createElement('input'); i.type = 'hidden'; i.name = 'outils118'; i.value = choix; f.append(i); }
          if (bouton) bouton.disabled = false;
          f.dataset.m118Pret = '1';
          try { if (f.requestSubmit) f.requestSubmit(); else HTMLFormElement.prototype.submit.call(f); }
          finally { delete f.dataset.m118Pret; delete f.dataset.m118Attente; }
        });
      }, true);
      if (zone.form) zone.form.addEventListener('submit', function () { clearTimeout(minute); ecrire(envoye, { texte: zone.value }); envoyer('brouillon', { contexte: contexte, texte: '' }, true); });
      racine.querySelectorAll('[data-h109-reprendre]').forEach(function (b) {
        b.addEventListener('click', function () {
          var art = b.closest('[data-h109-message]'), t = art && art.querySelector('[data-h109-texte]');
          if (t) { zone.value = t.textContent; zone.focus(); zone.dispatchEvent(new Event('input', { bubbles: true })); }
        });
      });
    }

    // messages suivants (archive complète, au-delà de 100 messages)
    var detail = racine.querySelector('[data-h109-detail]');
    racine.addEventListener('click', function (ev) {
      var b = ev.target.closest('[data-h109-messages-suivants]');
      if (!b || !detail) return;
      b.disabled = true;
      obtenir('messages?' + q({ id: detail.dataset.h109Detail, apres: b.dataset.h109MessagesSuivants, limite: 50 })).then(function (d) {
        var boite = racine.querySelector('[data-h109-messages]');
        (d.items || []).forEach(function (m) {
          var a = el('article', null, 'h109-message h109-' + m.role);
          a.append(el('p', (m.role === 'user' ? 'Vous' : 'Assistant — à relire') + ' · ' + dateLocale(m.created) + ' · ' + m.etat_libelle, 'h109-meta'), texteDe(m));
          if (m.maintien && window.axiorhubMaintien135) a.append(window.axiorhubMaintien135.bloc(m.maintien));
          boite.append(a);
        });
        if (d.next) { b.dataset.h109MessagesSuivants = d.next; b.disabled = false; } else { b.remove(); }
      }).catch(function (e) { b.disabled = false; b.textContent = e.message || 'Réessayer'; });
    });

    // recherche dans les messages (titres et texte des seules discussions autorisées)
    var bRecherche = racine.querySelector('[data-h109-recherche-messages]'), resultats = racine.querySelector('[data-h109-resultats]');
    if (bRecherche && resultats) {
      bRecherche.addEventListener('click', function () {
        var champ = racine.querySelector('[data-h109-filtres] input[name=q]'), terme = champ ? champ.value.trim() : '';
        resultats.textContent = '';
        if (!terme) { resultats.append(el('p', 'Saisissez d’abord un terme à rechercher.', 'h109-note')); if (champ) champ.focus(); return; }
        resultats.append(el('p', 'Recherche…', 'h109-note'));
        obtenir('recherche?' + q({ q: terme })).then(function (d) {
          resultats.textContent = '';
          resultats.append(el('p', d.total + ' discussion(s) trouvée(s) dans vos titres et messages.', 'h109-note'));
          var ul = el('ul', null, 'h109-fils');
          (d.items || []).forEach(function (x) {
            var li = el('li', null, 'h109-ligne'), a = el('a', null, 'h109-lien'); a.href = prefix + '/assistant?' + q({ vue: 'historique', thread: x.id });
            a.append(el('span', x.title, 'h109-titre'), el('span', x.dossier + ' · ' + x.etat_libelle, 'h109-meta'));
            if (x.extrait) a.append(el('span', x.extrait, 'h109-extrait'));
            li.append(a); ul.append(li);
          });
          resultats.append(ul);
        }).catch(function (e) { resultats.textContent = e.message || 'Recherche indisponible.'; });
      });
    }
  }

  function demarrer() { volet(); vueAgrandie(); }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', demarrer); else demarrer();
})();
