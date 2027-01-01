/* AxiorHub 5.6.135 — décision de l'avocat sur une règle grave, sous la réponse dont le document Word est suspendu.
   Le serveur garde la règle, les faits et les conditions ; l'écran les montre, demande le motif et ne décide de rien. Texte posé par textContent. */
(function () {
  'use strict';
  if (window.axiorhubMaintien135) return;
  var meta = function (n) { return (document.querySelector('meta[name="' + n + '"]') || {}).content || ''; };
  var suivant = 0;
  function el(tag, attributs, enfants) {
    var n = document.createElement(tag);
    Object.keys(attributs || {}).forEach(function (k) { if (k === 'text') n.textContent = attributs[k]; else n.setAttribute(k, attributs[k]); });
    (enfants || []).forEach(function (x) { if (x) n.append(x); });
    return n;
  }
  function dit(texte) { return el('span', { translate: 'no', text: texte }); }
  function liste(titre, textes) {
    return textes.length ? el('div', {}, [el('p', { 'class': 'mt135-titre', text: titre })].concat(textes.length === 1 ? [el('p', { translate: 'no', text: textes[0] })]
      : [el('ul', { translate: 'no' }, textes.map(function (x) { return el('li', { text: x }); }))])) : null;
  }
  function alerte(a, ouverte) {
    var pli = el('details', {}, [el('summary', { text: 'Règle, faits et conditions' }), liste('Règle', [a.regle].concat(a.source ? [a.source] : [])), liste('Faits retenus', [a.probleme, a.passage && '« ' + a.passage + ' »'].filter(Boolean)),
      liste('Conditions de la règle', a.conditions), liste('Encore à confirmer', a.a_confirmer ? [a.a_confirmer] : [])]);
    if (ouverte) pli.open = true;
    return el('div', { 'class': 'mt135-alerte' }, [el('p', {}, [el('strong', { text: a.niveau === 'critique' ? 'Alerte critique :' : 'Alerte :' }), ' ', dit(a.titre)]), pli]);
  }
  function envoyer(corps) {
    return fetch(meta('axiorhub-prefix') + '/api440/m56135/maintien/decider', { method: 'POST', credentials: 'same-origin', cache: 'no-store',
      headers: { Accept: 'application/json', 'Content-Type': 'application/json', 'X-CSRF-Token': meta('axiorhub-csrf') }, body: JSON.stringify(corps) }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (d) { if (!r.ok) throw new Error(d.message || 'Action impossible. Rechargez la page et recommencez.'); return d; });
    }, function () { throw new Error('Connexion interrompue. Réessayez.'); });
  }
  function bouton(texte, classe, action) { var b = el('button', { type: 'button', 'class': classe, text: texte }); b.addEventListener('click', action); return b; }
  function bloc(m) {
    var titre = { attente: 'Document Word suspendu : votre décision', maintenue: 'Maintien malgré alerte', suivie: 'Règle suivie' }[m.etat];
    var boite = el('section', { 'class': 'mt135 mt135-' + m.etat, 'data-maintien135': m.id, 'aria-label': titre }, [el('p', { 'class': 'mt135-tete', text: titre })]);
    m.alertes.forEach(function (a) { boite.append(alerte(a, m.etat === 'attente' && m.alertes.length === 1)); });
    if (m.etat === 'maintenue') {
      var date = new Date(m.le);
      boite.append(el('p', {}, [el('span', { text: 'Décidé par' }), ' ', dit(m.par || '—'), ' ', el('span', { text: 'le' }), ' ', dit(isNaN(date) ? '' : date.toLocaleString('fr-FR', { dateStyle: 'short', timeStyle: 'short' }))]),
        liste('Motif', [m.motif]), el('p', { 'class': 'mt135-note', text: 'Ce maintien ne vaut pas validation juridique. L’alerte n’est pas écrite dans l’acte.' }));
    }
    if (m.etat !== 'attente') return boite;
    boite.append(el('p', { text: 'Vous pouvez continuer à modifier le projet. Le document Word attend votre choix.' }));
    if (!m.decider) { boite.append(el('p', { 'class': 'mt135-note', text: 'L’avocat qui a demandé ce travail prend la décision.' })); return boite; }
    var etat = el('p', { role: 'status', 'class': 'mt135-dire' }), gestes = el('div', { 'class': 'mt135-gestes' }), numero = 'mt135-' + (suivant += 1);
    var motif = el('textarea', { id: numero, rows: '3', maxlength: '2000', required: '' }), lu = el('input', { type: 'checkbox' });
    var confirmer = el('div', { 'class': 'mt135-confirmer', hidden: '', role: 'group', 'aria-label': 'Confirmer le maintien' }, [
      el('p', {}, [el('strong', { text: 'Vous maintenez votre instruction malgré cette alerte :' })]),
      el('ul', { translate: 'no' }, m.alertes.map(function (a) { return el('li', { text: a.titre + (a.source ? ' (' + a.source + ')' : '') }); })),
      el('p', { text: 'L’alerte restera affichée ici et votre décision sera gardée au dossier. Une nullité prévue par la loi reste possible.' }),
      el('label', { 'for': numero, text: 'Votre motif' }), motif, el('label', { 'class': 'mt135-lu' }, [lu, el('span', { text: 'J’ai lu l’alerte et je décide de maintenir.' })])]);
    function decider(choix) {
      var actifs = Array.prototype.filter.call(boite.querySelectorAll('button, textarea, input'), function (n) { return !n.disabled; });
      actifs.forEach(function (n) { n.disabled = true; });
      etat.textContent = 'Enregistrement…';
      envoyer({ id: m.id, dossier: m.dossier, choix: choix, motif: motif.value, lu: lu.checked }).then(function (d) {
        var neuf = bloc(d.maintien);
        neuf.append(el('p', { role: 'status', 'class': 'mt135-dire', text: d.message }));
        neuf.tabIndex = -1; boite.replaceWith(neuf); neuf.focus();
      }).catch(function (e) { actifs.forEach(function (n) { n.disabled = false; }); etat.textContent = e.message; });
    }
    var maintenir = bouton('Maintenir malgré l’alerte', 'ax-btn ghost', function () { confirmer.hidden = false; gestes.hidden = true; motif.focus(); });
    gestes.append(bouton(m.suivi ? (m.pret ? 'Suivre la règle et créer le Word' : 'Suivre la règle') : 'Refaire en suivant la règle', 'ax-btn', function () { decider('suivre'); }), maintenir);
    confirmer.append(el('div', { 'class': 'mt135-gestes' }, [bouton('Confirmer le maintien', 'ax-btn mt135-danger', function () { decider('maintenir'); }),
      bouton('Annuler', 'ax-btn ghost', function () { confirmer.hidden = true; gestes.hidden = false; etat.textContent = ''; maintenir.focus(); })]));
    boite.append(gestes, confirmer, etat);
    return boite;
  }
  function poser() {      // page agrandie : le serveur pose les données, l'écran le cadre
    document.querySelectorAll('[data-maintien135-vue]').forEach(function (n) { try { n.replaceWith(bloc(JSON.parse(n.getAttribute('data-maintien135-vue')))); } catch (e) { n.remove(); } });
  }
  window.axiorhubMaintien135 = { bloc: bloc };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', poser); else poser();
})();
