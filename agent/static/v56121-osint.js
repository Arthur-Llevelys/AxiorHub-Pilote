/* AxiorHub 5.6.121 (lot OS) — page « Recherches ouvertes » (/recherches-ouvertes, recherches_ouvertes56121.page_html).
   Dossier et finalité obligatoires. « Voir ce qui part » montre, source par source, l'hôte et le texte exact envoyé ; « Lancer la recherche »
   renvoie l'empreinte de cet aperçu (le serveur refuse toute recherche différente de ce qui a été montré). Résultats : pistes à vérifier,
   chacune avec sa source et sa date de lecture ; rattachement au dossier comme pièce datée sur geste. Réglages : administrateur seulement.
   Tout texte venant du serveur est inséré par textContent : aucun HTML n'est injecté. */
(function () {
  'use strict';
  if (window.axh56121os) return;
  window.axh56121os = true;
  var meta = function (n) { return (document.querySelector('meta[name="' + n + '"]') || {}).content || ''; };
  var prefix = meta('axiorhub-prefix'), csrf = meta('axiorhub-csrf');

  function el(tag, attrs, children) {
    var node = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      if (k === 'text') node.textContent = attrs[k];
      else if (k === 'class') node.className = attrs[k];
      else if (attrs[k] !== null && attrs[k] !== undefined) node.setAttribute(k, attrs[k]);
    });
    (children || []).forEach(function (c) { if (c) node.appendChild(typeof c === 'string' ? document.createTextNode(c) : c); });
    return node;
  }
  function api(base, name, body) {
    var opts = body === undefined ? { credentials: 'same-origin', cache: 'no-store' } : {
      method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }, body: JSON.stringify(body)
    };
    return fetch(prefix + '/api440/' + base + name, opts).then(function (r) {
      return r.json().catch(function () { return { error: 'reponse_invalide', message: 'Réponse inattendue du serveur.' }; }).then(function (d) {
        if (d && d.error) { var x = new Error(d.message || 'Une erreur est survenue.'); x.code = d.error; throw x; }
        return d;
      });
    });
  }
  function dateLue(iso) {
    var d = new Date(iso);
    if (isNaN(d.getTime())) return String(iso || '');
    return d.toLocaleString('fr-FR', { day: 'numeric', month: 'long', year: 'numeric', hour: '2-digit', minute: '2-digit' });
  }

  function monter(racine) {
    var base = racine.getAttribute('data-prefixe');
    var ranger = racine.getAttribute('data-ranger') === '1';
    var form = racine.querySelector('[data-os121-form]');
    var nature = form.querySelector('[data-os121-nature]');
    var statut = racine.querySelector('[data-os121-statut]');
    var zoneApercu = racine.querySelector('[data-os121-apercu]');
    var zoneRes = racine.querySelector('[data-os121-resultats]');
    var statutRes = racine.querySelector('[data-os121-statut-res]');
    var st = { apercu: null, charge: null, recherche: null };

    function champ(f, n) { var c = f.elements[n]; return c ? String(c.value || '').trim() : ''; }
    function coches(f, n) { return Array.prototype.filter.call(f.querySelectorAll('input[name="' + n + '"]'), function (c) { return c.checked && !c.disabled; }).map(function (c) { return c.value; }); }
    function charge() {
      var n = nature.value, out = { nature: n, dossier: champ(form, 'dossier'), finalite: champ(form, 'finalite') };
      if (n === 'entreprise') out.terme = champ(form, 'terme');
      else if (n === 'domaine') { out.domaine = champ(form, 'domaine'); out.options = coches(form, 'options'); }
      else if (n === 'web') out.requete = champ(form, 'requete');
      else if (n === 'archive') { out.url = champ(form, 'url'); out.date = champ(form, 'date'); }
      else out.pseudo = champ(form, 'pseudo');
      return out;
    }
    function invalider() { st.apercu = null; st.charge = null; zoneApercu.hidden = true; }
    function afficherNature() {
      Array.prototype.forEach.call(form.querySelectorAll('[data-os121-pour]'), function (f) { f.hidden = f.getAttribute('data-os121-pour') !== nature.value; });
      invalider();
    }
    function montrerApercu(ap) {
      var liste = zoneApercu.querySelector('[data-os121-envois]');
      liste.textContent = '';
      ap.envois.forEach(function (x) {
        liste.appendChild(el('li', { 'data-os121-envoi': x.source }, [
          el('strong', { text: x.nom }), ' (' + x.hote + ') : ', el('code', { text: x.envoi }),
          x.refus ? el('span', { class: 'os121-erreur', text: ' — ' + x.refus }) : null]));
      });
      zoneApercu.querySelector('[data-os121-note]').textContent = ap.local_strict ? 'Mode local strict : aucune recherche ouverte n’est envoyée, et aucune tentative n’est faite.' : ap.note;
      var sensible = zoneApercu.querySelector('[data-os121-sensible]');
      sensible.hidden = !ap.donnee_dossier;
      sensible.querySelector('[data-os121-confirmer]').checked = false;
      zoneApercu.querySelector('[data-os121="lancer"]').disabled = !!ap.local_strict;
      zoneApercu.hidden = false;
    }
    function piste(p) {
      var corps = el('div', { class: 'os121-piste-corps' }, [
        el('span', { class: 'os121-piste-titre' }, [el('span', { class: 'os121-source', text: p.source }), p.intitule])]);
      (p.details || []).forEach(function (d) { corps.appendChild(el('span', { class: 'os121-detail', text: d })); });
      if (p.date) corps.appendChild(el('span', { text: 'Date selon la source : ' + String(p.date).slice(0, 10) }));
      if (p.lien) corps.appendChild(el('a', { href: p.lien, target: '_blank', rel: 'noopener noreferrer', 'data-os121-lien': '1', text: 'Voir à la source' }));
      corps.appendChild(el('span', { class: 'os121-lu', 'data-os121-lu': p.lu_le, text: 'Lu le ' + dateLue(p.lu_le) }));
      var coche = ranger ? el('input', { type: 'checkbox', 'data-os121-rang': String(p.rang), 'aria-label': 'Choisir ce résultat' }) : el('span');
      return el('li', { class: 'os121-piste', 'data-os121-type': p.type }, [coche, corps]);
    }
    function montrerResultats(r) {
      st.recherche = r;
      zoneRes.querySelector('[data-os121-avert]').textContent = r.avertissement;
      var err = zoneRes.querySelector('[data-os121-erreurs]');
      err.textContent = '';
      (r.erreurs || []).forEach(function (x) {
        err.appendChild(el('p', { class: 'os121-erreur', role: 'alert', 'data-os121-erreur': x.code }, [el('strong', { text: x.source }), ' : ', el('span', { text: x.message })]));
      });
      var liste = zoneRes.querySelector('[data-os121-liste]');
      liste.textContent = '';
      r.pistes.forEach(function (p) { liste.appendChild(piste(p)); });
      if (!r.pistes.length) liste.appendChild(el('li', { class: 'ax-muted', text: 'Aucun résultat rendu par les sources interrogées.' }));
      statutRes.textContent = '';
      zoneRes.hidden = false;
      zoneRes.scrollIntoView({ block: 'nearest' });
    }

    nature.addEventListener('change', afficherNature);
    form.addEventListener('input', invalider);
    form.addEventListener('change', function (ev) { if (ev.target !== nature) invalider(); });
    form.addEventListener('submit', function (ev) { ev.preventDefault(); });

    function reglages(corps) {
      var zone = racine.querySelector('[data-os121-reglages]');
      var s = racine.querySelector('[data-os121-statut-reglages]');
      corps.version = zone.getAttribute('data-version');
      s.textContent = 'Enregistrement…';
      api(base, 'reglages', corps).then(function (r) {
        s.textContent = r.message;
        zone.setAttribute('data-version', String(r.reglages.version));
        window.setTimeout(function () { window.location.reload(); }, 400);
      }).catch(function (x) { s.textContent = x.message; });
    }

    racine.addEventListener('click', function (ev) {
      var b = ev.target.closest('[data-os121]');
      if (!b || !racine.contains(b)) return;
      var action = b.getAttribute('data-os121');
      if (action === 'apercu') {
        var c = charge();
        if (!c.dossier) { statut.textContent = 'Choisissez le dossier auquel la recherche est rattachée : il est obligatoire.'; return; }
        if (!c.finalite) { statut.textContent = 'Choisissez la finalité de la recherche : elle est obligatoire.'; return; }
        statut.textContent = 'Préparation de l’aperçu…';
        api(base, 'apercu', c).then(function (ap) {
          st.apercu = ap; st.charge = c; statut.textContent = '';
          montrerApercu(ap);
        }).catch(function (x) { statut.textContent = x.message; zoneApercu.hidden = true; });
      } else if (action === 'lancer') {
        if (!st.apercu) { statut.textContent = 'Affichez d’abord « Voir ce qui part » : la recherche n’est lancée que sur ce qui a été montré.'; return; }
        var conf = zoneApercu.querySelector('[data-os121-confirmer]');
        if (st.apercu.donnee_dossier && !conf.checked) { statut.textContent = 'Ces termes contiennent une donnée du cabinet (nom d’un client ou d’une partie, référence) : confirmez expressément leur envoi pour cette finalité.'; return; }
        var corps = Object.assign({}, st.charge, { empreinte: st.apercu.empreinte, confirmer_donnee_dossier: !!(st.apercu.donnee_dossier && conf.checked) });
        b.disabled = true;
        statut.textContent = 'Recherche en cours…';
        api(base, 'rechercher', corps).then(function (r) {
          statut.textContent = r.pistes.length + ' résultat(s) à vérifier.';
          montrerResultats(r);
        }).catch(function (x) { statut.textContent = x.message; }).then(function () { b.disabled = false; });
      } else if (action === 'rattacher') {
        if (!st.recherche) return;
        var rangs = Array.prototype.filter.call(zoneRes.querySelectorAll('[data-os121-rang]'), function (k) { return k.checked; })
          .map(function (k) { return parseInt(k.getAttribute('data-os121-rang'), 10); });
        statutRes.textContent = 'Rattachement en cours…';
        api(base, 'rattacher', { recherche: st.recherche.id, rangs: rangs })
          .then(function (r) { statutRes.textContent = r.message; statutRes.setAttribute('data-os121-chemin', r.chemin || ''); })
          .catch(function (x) { statutRes.textContent = x.message; });
      } else if (action === 'sources') {
        reglages({ action: 'sources', sources: coches(racine.querySelector('[data-os121-form-sources]'), 'sources') });
      } else if (action === 'ajouter') {
        reglages({ action: 'ajouter_finalite', libelle: champ(racine.querySelector('[data-os121-form-finalite]'), 'libelle') });
      } else if (action === 'retirer') {
        if (window.confirm('Retirer cette finalité de la liste ? Les recherches déjà faites gardent leur finalité dans le journal.')) {
          reglages({ action: 'retirer_finalite', cle: b.getAttribute('data-cle') });
        }
      } else if (action === 'pseudo-activer' || action === 'pseudo-desactiver') {
        var f = racine.querySelector('[data-os121-form-pseudo]');
        if (action === 'pseudo-desactiver') { reglages({ action: 'pseudonymes', actif: false }); return; }
        reglages({ action: 'pseudonymes', actif: true, aipd_reference: champ(f, 'aipd_reference'), aipd_date: champ(f, 'aipd_date'),
                   aipd_confirme: !!f.elements.aipd_confirme.checked,
                   outil: { executable: champ(f, 'executable'), interpreteur: champ(f, 'interpreteur'), version: champ(f, 'version'), sha256: champ(f, 'sha256') } });
      }
    });
    afficherNature();
  }

  function init() { Array.prototype.forEach.call(document.querySelectorAll('[data-os121]:not([data-os121-monte])'), function (r) {
    if (!r.hasAttribute('data-prefixe')) return;
    r.setAttribute('data-os121-monte', '1');
    monter(r);
  }); }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
})();
