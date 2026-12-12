/* 5.6.120 (lot M) : « Messagerie : adresse et mot de passe » (Paramètres › Connexions et guide de mise en service).
   « Trouver et tester » : découverte et test par le serveur ; résultat affiché (serveurs, provenance, étapes) ; « Enregistrer » refait le test
   puis enregistre ; « Régler à la main » préremplit le formulaire de Paramètres (sans mot de passe hors de cette page) ; boîte Microsoft :
   « Se connecter avec Microsoft » (aucun mot de passe). Tout texte venu du serveur est inséré comme texte, jamais comme HTML. */
(function () {
  'use strict';
  var meta = function (n) { var m = document.querySelector('meta[name="' + n + '"]'); return m ? m.getAttribute('content') : ''; };
  var prefix = meta('axiorhub-prefix') || '', csrf = meta('axiorhub-csrf');
  var CLE_MANUEL = 'ac120-manuel';

  function post(route, body) {
    return fetch(prefix + '/api440/m56120/autoconfig/' + route, { method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }, body: JSON.stringify(body || {}) })
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (j) { if (!r.ok) { var x = new Error(j.message || j.error || ('HTTP ' + r.status)); x.code = j.error || ''; throw x; } return j; }); });
  }

  function el(tag, classe, texte) {
    var n = document.createElement(tag);
    if (classe) { n.className = classe; }
    if (texte !== undefined && texte !== null) { n.textContent = String(texte); }
    return n;
  }

  function bouton(texte, classe, action) {
    var b = el('button', 'ax-btn' + (classe ? ' ' + classe : ''), texte);
    b.type = 'button';
    b.setAttribute('data-ac120', action);
    return b;
  }

  function ouvrirParents(n) {
    while (n) { if (n.tagName === 'DETAILS') { n.open = true; } n = n.parentElement; }
  }

  // ---------------------------------------------------------------- « Régler à la main » : formulaire de Paramètres prérempli
  function remplirFormulaire(valeurs, motDePasse) {
    var form = document.getElementById('connections567-form');
    if (!form) { return false; }
    Object.keys(valeurs || {}).forEach(function (cle) {
      var champ = form.querySelector('[data-config567="' + cle + '"]');
      if (!champ) { return; }
      if (champ.type === 'checkbox') { champ.checked = !!valeurs[cle]; } else { champ.value = String(valeurs[cle]); }
      champ.dispatchEvent(new Event('input', { bubbles: true }));
      champ.dispatchEvent(new Event('change', { bubbles: true }));
    });
    if (motDePasse) {
      ['mail.password_file', 'smtp.password_file'].forEach(function (cle) {
        var champ = form.querySelector('[data-config567="' + cle + '"]');
        if (champ) { champ.value = motDePasse; champ.dispatchEvent(new Event('input', { bubbles: true })); }
      });
    }
    var hote = form.querySelector('[data-config567="mail.host"]') || form;
    ouvrirParents(hote);
    var statut = document.getElementById('connections567-status');
    if (statut) { statut.textContent = 'Formulaire prérempli par « Messagerie : adresse et mot de passe » : vérifiez les valeurs, puis « Enregistrer les changements ».'; }
    hote.scrollIntoView({ block: 'center' });
    if (hote.focus) { hote.focus(); }
    return true;
  }

  function reglerALaMain(valeurs, motDePasse) {
    if (remplirFormulaire(valeurs, motDePasse)) { return; }
    try { sessionStorage.setItem(CLE_MANUEL, JSON.stringify(valeurs || {})); } catch (ex) { /* stockage indisponible : formulaire vide */ }
    window.location.href = prefix + '/parametres?rubrique=connexions#connections567-form';
  }

  // Arrivée depuis le guide : valeurs (sans mot de passe) laissées pour le formulaire de Paramètres
  function reprendreManuel() {
    var brut = null;
    try { brut = sessionStorage.getItem(CLE_MANUEL); } catch (ex) { brut = null; }
    if (!brut || !document.getElementById('connections567-form')) { return; }
    try { sessionStorage.removeItem(CLE_MANUEL); } catch (ex) { /* rien */ }
    try { remplirFormulaire(JSON.parse(brut), ''); } catch (ex) { /* valeurs illisibles : rien */ }
  }

  // ---------------------------------------------------------------- affichage du résultat
  function tableau(out) {
    var t = el('table', 'ax-table ac120-serveurs');
    var cap = el('caption', '', 'Serveurs trouvés');
    t.appendChild(cap);
    var tete = el('thead'), ligne = el('tr');
    ['Service', 'Serveur', 'Port', 'Sécurité', 'Provenance'].forEach(function (x) { var th = el('th', '', x); th.scope = 'col'; ligne.appendChild(th); });
    tete.appendChild(ligne); t.appendChild(tete);
    var corps = el('tbody');
    [['Réception (IMAP)', out.imap], ['Envoi (SMTP)', out.smtp]].forEach(function (r) {
      if (!r[1]) { return; }
      var tr = el('tr');
      var th = el('th', '', r[0]); th.scope = 'row'; tr.appendChild(th);
      tr.appendChild(el('td', '', r[1].host));
      tr.appendChild(el('td', '', r[1].port));
      tr.appendChild(el('td', '', r[1].securite));
      var td = el('td', 'ac120-provenance', r[1].origine);
      td.setAttribute('data-ac120-provenance', r[1].provenance || '');
      tr.appendChild(td);
      corps.appendChild(tr);
    });
    t.appendChild(corps);
    return t;
  }

  function etapes(out) {
    if (!out.etapes || !out.etapes.length) { return null; }
    var d = el('details', 'ac120-etapes');
    d.appendChild(el('summary', '', 'Étapes de la recherche'));
    var ul = el('ul');
    out.etapes.forEach(function (x) { ul.appendChild(el('li', '', x.etape + ' : ' + x.resultat)); });
    d.appendChild(ul);
    return d;
  }

  function afficher(section, out, contexte) {
    var zone = section.querySelector('.ac120-resultat');
    zone.textContent = '';
    zone.setAttribute('data-ac120-resultat', out.resultat || (out.ok ? 'ok' : 'echec'));
    var p = el('p', out.ok ? 'ax-ok' : 'ax-alert', out.message || '');
    if (out.fournisseur) { zone.appendChild(el('p', 'ax-muted', 'Fournisseur reconnu : ' + out.fournisseur)); }
    zone.appendChild(p);
    if (out.imap || out.smtp) { zone.appendChild(tableau(out)); }
    var e = etapes(out);
    if (e) { zone.appendChild(e); }
    (out.liens || []).forEach(function (l) {
      var a = el('a', 'ax-btn ghost', l.libelle);
      a.href = l.href;
      if (l.externe) { a.target = '_blank'; a.rel = 'noopener noreferrer'; }
      zone.appendChild(a);
    });
    var actions = el('div', 'cx96-boutons ac120-actions');
    if (out.resultat === 'ok') {
      actions.appendChild(bouton('Enregistrer', '', 'enregistrer'));
    } else if (out.resultat === 'microsoft') {
      actions.appendChild(bouton('Se connecter avec Microsoft (sans mot de passe)', '', 'preparer-microsoft'));
    } else if (out.resultat === 'a_confirmer') {
      zone.appendChild(el('p', '', 'Serveur(s) désigné(s) par le DNS : ' + (out.hotes || []).join(', ')));
      actions.appendChild(bouton('Tester avec ce serveur', '', 'confirmer'));
    }
    if (out.manuel) { actions.appendChild(bouton('Régler à la main', 'ghost', 'manuel')); }
    zone.appendChild(actions);
    zone.appendChild(el('p', 'ac120-retour', ''));
    contexte.dernier = out;
  }

  function preparer(section) {
    if (section.getAttribute('data-ac120-pret')) { return; }
    section.setAttribute('data-ac120-pret', '1');
    var form = section.querySelector('form[data-ac120="trouver"]');
    if (!form) { return; }
    var contexte = { dernier: null, confirmes: [] };
    var champ = function (n) { return form.querySelector('[name="' + n + '"]'); };
    var zone = section.querySelector('.ac120-resultat');
    var occupe = false;

    function lancer() {
      if (occupe) { return; }
      var adresse = (champ('adresse').value || '').trim();
      if (!adresse || adresse.indexOf('@') < 1) { zone.textContent = 'Indiquez l’adresse complète de la boîte.'; zone.setAttribute('data-ac120-resultat', 'echec'); return; }
      occupe = true;
      var envoi = form.querySelector('button[type=submit]');
      envoi.disabled = true;
      zone.textContent = 'Recherche des serveurs et test de la connexion… (jusqu’à une minute)';
      zone.setAttribute('data-ac120-resultat', 'attente');
      post('trouver', { adresse: adresse, mot_de_passe: champ('mot_de_passe').value || '', confirmer: contexte.confirmes })
        .then(function (out) { afficher(section, out, contexte); },
              function (err) { zone.textContent = err.message; zone.setAttribute('data-ac120-resultat', 'echec'); })
        .then(function () { occupe = false; envoi.disabled = false; });
    }

    form.addEventListener('submit', function (ev) { ev.preventDefault(); contexte.confirmes = []; lancer(); });

    section.addEventListener('click', function (ev) {
      var b = ev.target.closest ? ev.target.closest('button[data-ac120]') : null;
      if (!b || !section.contains(b)) { return; }
      var action = b.getAttribute('data-ac120'), out = contexte.dernier || {};
      var retour = section.querySelector('.ac120-retour');
      var dire = function (t, ok) { if (retour) { retour.textContent = t; retour.className = 'ac120-retour ' + (ok ? 'ax-ok' : 'ax-alert'); } };
      var remplacer = champ('remplacer');
      var commun = { essai: out.essai, cle: champ('cle').value, revision: champ('revision').value, remplacer: !!(remplacer && remplacer.checked) };
      if (action === 'manuel') { reglerALaMain(out.manuel, champ('mot_de_passe').value || ''); return; }
      if (action === 'confirmer') { contexte.confirmes = out.hotes || []; lancer(); return; }
      if (action === 'enregistrer' || action === 'preparer-microsoft') {
        if (action === 'enregistrer') { commun.mot_de_passe = champ('mot_de_passe').value || ''; }
        b.disabled = true;
        dire('Enregistrement…', true);
        post(action, commun).then(function (r) {
          dire(r.message || 'Enregistré.', true);
          champ('mot_de_passe').value = '';
          setTimeout(function () {
            if (!r.aller) { window.location.reload(); return; }
            var cible = prefix + r.aller, sans = cible.split('#')[0];
            if (window.location.pathname + window.location.search === sans) { window.location.hash = cible.split('#')[1] || ''; window.location.reload(); }
            else { window.location.href = cible; }
          }, 1500);
        }, function (err) {
          b.disabled = false;
          dire(err.message, false);
          if (err.code === 'messagerie_existante_remplacer' && remplacer) { ouvrirParents(remplacer); remplacer.focus(); }
        });
      }
    });
  }

  function demarrer() {
    var section = document.getElementById('autoconfig56120');
    if (section) { preparer(section); }
    reprendreManuel();
  }
  if (document.readyState === 'loading') { document.addEventListener('DOMContentLoaded', demarrer); } else { demarrer(); }
}());
