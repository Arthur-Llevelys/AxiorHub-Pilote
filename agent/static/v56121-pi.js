/* AxiorHub 5.6.121 (lot PI) — page « Marques, dessins et modèles, brevets » (/propriete-industrielle, pi56121.page_html).
   « Voir ce qui part » montre, office par office, l'hôte et le texte exact envoyé ; « Lancer la recherche » renvoie l'empreinte de cet aperçu
   (le serveur refuse toute recherche différente de ce qui a été montré). Les résultats sont des pistes à vérifier : lien officiel, date de
   lecture, aucune conclusion. Rattachement au dossier (pièce datée) et inscription d'une fin de protection à l'agenda : sur geste et accord.
   Tout texte venant du serveur est inséré par textContent : aucun HTML n'est injecté. */
(function () {
  'use strict';
  if (window.axh56121pi) return;
  window.axh56121pi = true;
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
    var form = racine.querySelector('[data-pi121-form]');
    var nature = form.querySelector('[data-pi121-nature]');
    var statut = racine.querySelector('[data-pi121-statut]');
    var zoneApercu = racine.querySelector('[data-pi121-apercu]');
    var zoneRes = racine.querySelector('[data-pi121-resultats]');
    var statutRes = racine.querySelector('[data-pi121-statut-res]');
    var st = { apercu: null, charge: null, recherche: null };

    function champ(n) { var c = form.elements[n]; return c ? String(c.value || '').trim() : ''; }
    function coches(n) { return Array.prototype.filter.call(form.querySelectorAll('input[name="' + n + '"]'), function (c) { return c.checked; }).map(function (c) { return c.value; }); }
    function charge() {
      var n = nature.value, out = { nature: n, dossier: champ('dossier') };
      if (n === 'marque') { out.signe = champ('signe'); out.classes = champ('classes'); out.mode = champ('mode'); out.offices = coches('offices'); }
      else if (n === 'dessin') { out.titulaire = champ('titulaire'); out.locarno = champ('locarno'); out.offices = coches('offices_dessin'); }
      else if (n === 'brevet') { out.numero = champ('numero_brevet'); out.mots = champ('mots'); out.deposant = champ('deposant'); }
      else { out.office = champ('office'); out.numero = champ('numero'); }
      return out;
    }
    function afficherNature() {
      Array.prototype.forEach.call(form.querySelectorAll('[data-pi121-pour]'), function (f) { f.hidden = f.getAttribute('data-pi121-pour') !== nature.value; });
      invalider();
    }
    function invalider() { st.apercu = null; st.charge = null; zoneApercu.hidden = true; }

    function montrerApercu(ap) {
      var liste = zoneApercu.querySelector('[data-pi121-envois]');
      liste.textContent = '';
      ap.envois.forEach(function (x) {
        var off = (ap.offices || {})[x.office] || {};
        liste.appendChild(el('li', { 'data-pi121-envoi': x.office }, [
          el('strong', { text: x.nom }), ' (' + x.hote + ') : ', el('code', { text: x.envoi }),
          off.regle === false ? el('span', { class: 'pi121-erreur', text: ' — ' + off.message }) : null]));
      });
      zoneApercu.querySelector('[data-pi121-note]').textContent = ap.local_strict ? 'Mode local strict : aucune recherche n’est envoyée aux offices (INPI, EUIPO, OEB).' : ap.note;
      var sensible = zoneApercu.querySelector('[data-pi121-sensible]');
      sensible.hidden = !ap.donnee_dossier;
      sensible.querySelector('[data-pi121-confirmer]').checked = false;
      zoneApercu.querySelector('[data-pi121="lancer"]').disabled = !!ap.local_strict;
      zoneApercu.hidden = false;
    }

    function ligneDates(p) {
      var parts = [];
      if (p.depot) parts.push('dépôt ' + p.depot);
      if (p.enregistrement) parts.push((p.type === 'brevet' ? 'publication ' : 'enregistrement ') + p.enregistrement);
      if (p.expiration) parts.push('fin de protection ' + p.expiration);
      return parts.length ? 'Dates lues sur le registre : ' + parts.join(' ; ') : '';
    }
    function piste(p, nat) {
      var corps = el('div', { class: 'pi121-piste-corps' }, [
        el('span', { class: 'pi121-piste-titre' }, [el('span', { class: 'pi121-office', text: p.office }),
          ({ marque: 'Marque', dessin: 'Dessin ou modèle', brevet: 'Brevet' })[p.type] + ' n° ' + p.numero + ' — ' + p.intitule]),
        p.classes && p.classes.length ? el('span', { text: 'Classes : ' + p.classes.join(', ') }) : null,
        p.titulaire ? el('span', { text: 'Titulaire ou déposant : ' + p.titulaire }) : null,
        p.statut ? el('span', { text: 'Statut lu sur le registre : ' + p.statut }) : null,
        ligneDates(p) ? el('span', { text: ligneDates(p) }) : null,
        el('a', { href: p.lien, target: '_blank', rel: 'noopener noreferrer', 'data-pi121-lien': '1', text: 'Voir sur le registre officiel' }),
        el('span', { class: 'pi121-lu', 'data-pi121-lu': p.lu_le, text: 'Lu le ' + dateLue(p.lu_le) })]);
      if (p.evenements && p.evenements.length) {
        corps.appendChild(el('span', { text: 'Statut légal (événements les plus récents) :' }));
        corps.appendChild(el('ul', { class: 'pi121-evenements' }, p.evenements.slice(0, 8).map(function (ev) {
          return el('li', { text: (ev.date || '') + ' — ' + ev.libelle + (ev.code ? ' (' + ev.code + ')' : '') });
        })));
      }
      if (p.famille && p.famille.length) corps.appendChild(el('span', { text: 'Famille : ' + p.famille.join(', ') }));
      if (nat === 'titre' && p.type === 'marque' && p.expiration && ranger) {
        corps.appendChild(el('button', { class: 'ax-btn', type: 'button', 'data-pi121': 'echeance', 'data-rang': String(p.rang),
                                         text: 'Inscrire la fin de protection à l’agenda du dossier' }));
      }
      var coche = ranger ? el('input', { type: 'checkbox', 'data-pi121-rang': String(p.rang), 'aria-label': 'Choisir cette piste' }) : el('span');
      return el('li', { class: 'pi121-piste', 'data-pi121-piste': p.numero }, [coche, corps]);
    }
    function montrerResultats(r) {
      st.recherche = r;
      zoneRes.querySelector('[data-pi121-avert]').textContent = r.avertissement + ' ' + r.conclusion;
      var err = zoneRes.querySelector('[data-pi121-erreurs]');
      err.textContent = '';
      (r.erreurs || []).forEach(function (x) {
        err.appendChild(el('p', { class: 'pi121-erreur', role: 'alert', 'data-pi121-erreur': x.office }, [el('strong', { text: x.office }), ' : ', el('span', { text: x.message })]));
      });
      var liste = zoneRes.querySelector('[data-pi121-liste]');
      liste.textContent = '';
      r.pistes.forEach(function (p) { liste.appendChild(piste(p, r.nature)); });
      if (!r.pistes.length) liste.appendChild(el('li', { class: 'ax-muted', text: 'Aucune piste trouvée par les offices interrogés.' }));
      statutRes.textContent = '';
      zoneRes.hidden = false;
      zoneRes.scrollIntoView({ block: 'nearest' });
    }

    nature.addEventListener('change', afficherNature);
    form.addEventListener('input', invalider);
    form.addEventListener('change', function (ev) { if (ev.target !== nature) invalider(); });
    form.addEventListener('submit', function (ev) { ev.preventDefault(); });

    racine.addEventListener('click', function (ev) {
      var b = ev.target.closest('[data-pi121]');
      if (!b || !racine.contains(b)) return;
      var action = b.getAttribute('data-pi121');
      if (action === 'apercu') {
        var c = charge();
        statut.textContent = 'Préparation de l’aperçu…';
        api(base, 'apercu', c).then(function (ap) {
          st.apercu = ap; st.charge = c; statut.textContent = '';
          montrerApercu(ap);
        }).catch(function (x) { statut.textContent = x.message; zoneApercu.hidden = true; });
      } else if (action === 'lancer') {
        if (!st.apercu) { statut.textContent = 'Affichez d’abord « Voir ce qui part » : la recherche n’est lancée que sur ce qui a été montré.'; return; }
        var conf = zoneApercu.querySelector('[data-pi121-confirmer]');
        if (st.apercu.donnee_dossier && !conf.checked) { statut.textContent = 'Ces termes ressemblent à une donnée du cabinet (nom d’un client, référence d’un dossier) : confirmez expressément l’envoi, ou changez les termes.'; return; }
        var corps = Object.assign({}, st.charge, { empreinte: st.apercu.empreinte, confirmer_donnee_dossier: !!(st.apercu.donnee_dossier && conf.checked) });
        b.disabled = true;
        statut.textContent = 'Recherche en cours auprès des offices…';
        api(base, 'rechercher', corps).then(function (r) {
          statut.textContent = r.pistes.length + ' piste(s) à vérifier.';
          montrerResultats(r);
        }).catch(function (x) { statut.textContent = x.message; }).then(function () { b.disabled = false; });
      } else if (action === 'rattacher') {
        if (!st.recherche) return;
        var rangs = Array.prototype.filter.call(zoneRes.querySelectorAll('[data-pi121-rang]'), function (c) { return c.checked; })
          .map(function (c) { return parseInt(c.getAttribute('data-pi121-rang'), 10); });
        statutRes.textContent = 'Rattachement en cours…';
        api(base, 'rattacher', { recherche: st.recherche.id, rangs: rangs, dossier: champ('dossier') || st.recherche.dossier || '' })
          .then(function (r) { statutRes.textContent = r.message; statutRes.setAttribute('data-pi121-chemin', r.chemin || ''); })
          .catch(function (x) { statutRes.textContent = x.message; });
      } else if (action === 'echeance') {
        if (!st.recherche) return;
        var demande = { recherche: st.recherche.id, rang: parseInt(b.getAttribute('data-rang'), 10), dossier: champ('dossier') || st.recherche.dossier || '' };
        api(base, 'echeance', demande).then(function (prop) {
          if (!prop.a_confirmer) { statutRes.textContent = prop.message; return null; }
          var p = prop.proposition;
          var ok = window.confirm('Inscrire à l’agenda du dossier ' + p.dossier + ', le ' + p.date + ' : « ' + p.titre + ' » ?\n\n' + p.description);
          if (!ok) { statutRes.textContent = 'Rien n’a été inscrit.'; return null; }
          return api(base, 'echeance', Object.assign({}, demande, { accord: true })).then(function (r) { statutRes.textContent = r.message; });
        }).catch(function (x) { statutRes.textContent = x.message; });
      }
    });
    afficherNature();
  }

  function init() { Array.prototype.forEach.call(document.querySelectorAll('[data-pi121]:not([data-pi121-monte])'), function (r) {
    if (!r.hasAttribute('data-prefixe')) return;
    r.setAttribute('data-pi121-monte', '1');
    monter(r);
  }); }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
})();
