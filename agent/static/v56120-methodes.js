/* AxiorHub 5.6.120 (lots PV3 et PV6) — Paramètres › Méthodes du cabinet : exporter mes méthodes, importer des méthodes (aperçu), exporter un
   parcours, importer un paquet (quarantaine), appliquer les décisions de l'aperçu, relire et activer un paquet.
   Le serveur (/api440/m56120/methodes/…) relit droits, révision, empreinte et archive à chaque geste ; l'aperçu et les paquets sont dessinés par
   le serveur (texte échappé) et la page est rechargée après chaque geste. Aucun HTML venant d'une réponse n'est inséré : les messages passent par
   textContent. Les fichiers exportés sont téléchargés depuis la réponse (rien n'est gardé sur le serveur) ; rien n'est publié ailleurs. */
(function (root) {
  'use strict';
  if (root.axiorhubMethodes56120) { return; }
  root.axiorhubMethodes56120 = true;
  var document = root.document;
  function meta(n) { var m = document.querySelector('meta[name="' + n + '"]'); return m ? m.getAttribute('content') : ''; }
  function config() { try { return JSON.parse((document.querySelector('#ws-ai-config') || {}).textContent || '{}'); } catch (e) { return {}; } }
  var cfg = config();
  var prefix = cfg.prefix || meta('axiorhub-prefix') || '', csrf = cfg.csrf || meta('axiorhub-csrf') || '';
  var CLE_MESSAGE = 'axiorhub120-methodes:message';

  (function feuille() {
    try {
      if (getComputedStyle(document.documentElement).getPropertyValue('--m120pv-charge').trim()) { return; }
    } catch (e) { /* lecture impossible : la feuille est chargée */ }
    if (document.querySelector('link[data-m120pv]')) { return; }
    var l = document.createElement('link'); l.rel = 'stylesheet'; l.href = prefix + '/static/v56120-methodes.css'; l.setAttribute('data-m120pv', '1');
    document.head.appendChild(l);
  }());

  function zone() { return document.getElementById('methodes120'); }
  function dire(texte, erreur) {
    var z = zone(), m = z && z.querySelector('[data-m120pv-message]');
    if (!m) { return; }
    m.textContent = texte || '';
    m.classList.toggle('m120pv-erreur', !!erreur);
  }
  function recharger(texte) {
    try { root.sessionStorage.setItem(CLE_MESSAGE, texte || ''); } catch (e) { /* stockage indisponible : message perdu au rechargement */ }
    root.setTimeout(function () {
      if (root.location.hash !== '#methodes120') { root.history.replaceState(null, '', root.location.pathname + root.location.search + '#methodes120'); }
      root.location.reload();
    }, 400);
  }
  function erreurReseau() { return { ok: false, statut: 0, donnees: { message: 'Connexion au serveur interrompue : rien n’est confirmé, réessayez.' } }; }
  function lireJson(r) {
    return r.json().catch(function () { return {}; }).then(function (d) { return { ok: r.ok, statut: r.status, donnees: d || {} }; });
  }
  function poster(chemin, corps) {
    return fetch(prefix + '/api440/m56120/methodes/' + chemin, { method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }, body: JSON.stringify(corps || {}) }).then(lireJson, erreurReseau);
  }
  function nomFichier(r, defaut) {
    var cd = r.headers.get('Content-Disposition') || '', m = /filename="([^"]+)"/.exec(cd);
    return m ? m[1] : defaut;
  }
  function telecharger(chemin, corps, defaut, bouton) {
    bouton.disabled = true;
    dire('Préparation du fichier…');
    return fetch(prefix + '/api440/m56120/methodes/' + chemin, { method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }, body: JSON.stringify(corps || {}) }).then(function (r) {
      var type = r.headers.get('Content-Type') || '';
      if (!r.ok || type.indexOf('application/zip') !== 0) { return lireJson(r).then(function (x) { dire(x.donnees.message || 'Export impossible.', true); }); }
      var nom = nomFichier(r, defaut), elements = r.headers.get('X-AxiorHub-Elements'), empreinte = r.headers.get('X-AxiorHub-Empreinte');
      return r.blob().then(function (b) {
        var a = document.createElement('a'), url = root.URL.createObjectURL(b);
        a.href = url; a.download = nom; a.setAttribute('data-m120pv-telechargement', nom);
        document.body.appendChild(a); a.click();
        root.setTimeout(function () { root.URL.revokeObjectURL(url); a.remove(); }, 2000);
        dire(elements !== null ? 'Fichier « ' + nom + ' » téléchargé : ' + elements + ' élément(s). Conservez-le en lieu sûr.'
          : 'Paquet « ' + nom + ' » téléchargé (empreinte du manifeste : ' + String(empreinte || '').slice(0, 16) + '…). Rien n’a été publié.');
      });
    }, function () { dire(erreurReseau().donnees.message, true); }).then(function () { bouton.disabled = false; });
  }
  function importer(genre, bouton) {
    var z = zone(), entree = z.querySelector('[data-m120pv-fichier="' + genre + '"]'), f = entree && entree.files && entree.files[0];
    if (!f) { dire('Choisissez d’abord un fichier .zip.', true); return; }
    bouton.disabled = true;
    dire('Contrôle de l’archive…');
    var route = genre === 'methodes' ? 'importer' : 'parcours/importer';
    f.arrayBuffer().then(function (octets) {
      return fetch(prefix + '/api440/m56120/methodes/' + route + '?nom=' + encodeURIComponent(f.name.slice(0, 200)), { method: 'POST', credentials: 'same-origin',
        headers: { 'Content-Type': 'application/octet-stream', 'X-CSRF-Token': csrf }, body: octets }).then(lireJson, erreurReseau);
    }).then(function (x) {
      bouton.disabled = false;
      if (!x.ok) { dire(x.donnees.message || 'Import refusé.', true); return; }
      dire(x.donnees.message || 'Import enregistré.');
      recharger(x.donnees.message);
    });
  }
  function decisions(section) {
    var out = {};
    Array.prototype.forEach.call(section.querySelectorAll('input[type=radio][data-m120pv-decision]:checked'), function (r) {
      out[r.getAttribute('data-m120pv-decision')] = r.value;
    });
    return out;
  }
  function geste(chemin, corps, bouton) {
    bouton.disabled = true;
    poster(chemin, corps).then(function (x) {
      bouton.disabled = false;
      if (!x.ok) { dire(x.donnees.message || 'Action refusée.', true); return; }
      dire(x.donnees.message || 'Fait.');
      recharger(x.donnees.message);
    });
  }

  function brancher() {
    var z = zone();
    if (!z || z.getAttribute('data-m120pv-pret')) { return; }
    z.setAttribute('data-m120pv-pret', '1');
    if (root.location.hash === '#methodes120') {   // retour après un geste : section repliable des Paramètres rouverte, remise en vue
      var pli = z.closest('details');
      if (pli) { pli.open = true; }
      root.setTimeout(function () { z.scrollIntoView({ block: 'start' }); }, 50);
    }
    try {
      var garde = root.sessionStorage.getItem(CLE_MESSAGE);
      if (garde) { dire(garde); root.sessionStorage.removeItem(CLE_MESSAGE); }
    } catch (e) { /* stockage indisponible */ }
    z.addEventListener('click', function (ev) {
      var b = ev.target.closest('button');
      if (!b || !z.contains(b)) { return; }
      if (b.hasAttribute('data-m120pv-exporter')) {
        if (b.getAttribute('data-m120pv-exporter') === 'methodes') { telecharger('exporter', {}, 'axiorhub-methodes.zip', b); return; }
        var form = z.querySelector('[data-m120pv-form="parcours"]'), corps = {};
        Array.prototype.forEach.call(form.elements, function (x) {
          if (!x.name) { return; }
          corps[x.name] = x.type === 'checkbox' ? x.checked : x.value;
        });
        if (!String(corps.auteur || '').trim()) { dire('Indiquez l’auteur du parcours.', true); form.querySelector('[name=auteur]').focus(); return; }
        telecharger('parcours/exporter', corps, 'parcours.zip', b);
      } else if (b.hasAttribute('data-m120pv-importer')) {
        importer(b.getAttribute('data-m120pv-importer'), b);
      } else if (b.hasAttribute('data-m120pv-appliquer')) {
        var s = b.closest('[data-m120pv-apercu]');
        geste('appliquer', { id: b.getAttribute('data-m120pv-appliquer'), revision: Number(s.getAttribute('data-revision')), decisions: decisions(s) }, b);
      } else if (b.hasAttribute('data-m120pv-abandonner')) {
        geste('abandonner', { id: b.getAttribute('data-m120pv-abandonner') }, b);
      } else if (b.hasAttribute('data-m120pv-relire')) {
        var id = b.getAttribute('data-m120pv-relire'), c = z.querySelector('[data-m120pv-confirme="' + id + '"]'), n = z.querySelector('[data-m120pv-note="' + id + '"]');
        if (!c || !c.checked) { dire('Cochez « J’ai relu ce parcours sur ses sources » avant de l’activer.', true); if (c) { c.focus(); } return; }
        geste('parcours/relire', { id: id, empreinte: b.getAttribute('data-empreinte'), confirme: true, note: n ? n.value : '' }, b);
      } else if (b.hasAttribute('data-m120pv-retirer')) {
        geste('parcours/retirer', { id: b.getAttribute('data-m120pv-retirer') }, b);
      }
    });
  }
  if (document.readyState === 'loading') { document.addEventListener('DOMContentLoaded', brancher); } else { brancher(); }
}(window));
