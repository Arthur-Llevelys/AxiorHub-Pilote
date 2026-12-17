/* AxiorHub 5.6.122 (lot HV, HV11) — « Mémoire des négociations » : positions du dossier (refus, concessions, limites, accords) et examen
   d'un contrat revenu (refus réapparus, modifications de l'autre partie, définitions ou annexes modifiées). Tout texte par textContent. */
(function () {
  'use strict';
  var racine = document.querySelector('[data-ng122]');
  if (!racine) return;
  var meta = function (n) { return (document.querySelector('meta[name="' + n + '"]') || {}).content || ''; };
  var prefix = meta('axiorhub-prefix'), csrf = meta('axiorhub-csrf'), R = '/api440/m56122/negociation/';
  var $ = function (s) { return racine.querySelector(s); };
  var etat = $('[data-ng122-etat]'), resultat = $('[data-ng122-resultat]'), liste = $('[data-ng122-positions]');
  var chemin = racine.dataset.chemin, dossier = racine.dataset.dossier;
  var GRAVITE = { critique: 'Critique', important: 'Important', info: 'Information' };
  var SECTION = { corps: 'Corps du contrat', definitions: 'Définitions', annexe: 'Annexe' };

  function el(tag, cls, texte) { var n = document.createElement(tag); if (cls) n.className = cls; if (texte !== undefined) n.textContent = texte; return n; }
  var revision = 0;
  function invalider() {
    revision += 1;
    resultat.replaceChildren();
    $('[data-ng122-limites]').replaceChildren();
    dire('Relancez la comparaison pour prendre en compte la modification.');
  }
  $('[data-ng122-examiner] select[name="reference"]').addEventListener('change', invalider);
  function dire(t) { etat.textContent = t || ''; }
  function api(route, corps) {
    return fetch(prefix + R + route, { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf },
      body: JSON.stringify(corps) }).then(function (r) {
      return r.json().then(function (v) { if (!r.ok) throw new Error(v.message || v.error || 'Action impossible.'); return v; });
    });
  }

  function charger() {
    return api('positions', { matter: dossier }).then(function (v) {
      liste.replaceChildren();
      if (!v.positions.length) { liste.append(el('li', 'ax-muted', 'Rien n’est encore noté pour ce dossier.')); return; }
      v.positions.forEach(function (p) {
        var li = el('li', 'ng122-position ng122-' + p.nature);
        var tete = el('p', 'ra122-tete'); tete.append(el('span', 'ra122-gravite', v.natures[p.nature] || p.nature), el('strong', 'notranslate', p.sujet));
        li.append(tete);
        if (p.masque) li.append(el('p', 'ax-muted', 'Teneur réservée à l’avocat.'));
        else li.append(el('blockquote', 'ra122-extrait notranslate', p.texte));
        var b = el('button', 'ax-btn ghost', 'Retirer'); b.type = 'button';
        b.addEventListener('click', function () {
          b.disabled = true;
          api('retirer', { matter: dossier, id: p.id }).then(function (r) { invalider(); dire(r.message); return charger(); }).catch(function (e) { dire(e.message); b.disabled = false; });
        });
        li.append(b);
        if (p.nature === 'refus' || p.nature === 'concession') {   // 5.6.122 (HV13) : proposer comme règle du cabinet (décidée dans « À retenir ? »)
          var d = el('details', 'ng122-promouvoir'); d.append(el('summary', '', 'Proposer comme règle du cabinet'));
          var f = el('form', 'ra122-decision'), l = el('label', 'ra122-champ', 'Champ de la règle'), c = el('input'); c.name = 'champ'; c.maxLength = 160;
          c.placeholder = 'Ex. : contrats de prestation'; l.append(c);
          var ok = el('button', 'ax-btn', 'Proposer'); ok.type = 'submit';
          f.append(l, el('p', 'ax-muted', 'Les données du dossier sont retirées de la formulation ; rien n’est appliqué avant votre décision.'), ok);
          f.addEventListener('submit', function (ev) {
            ev.preventDefault(); ok.disabled = true;
            fetch(prefix + '/api440/m56122/apprentissage/promouvoir', { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf },
              body: JSON.stringify({ matter: dossier, id: p.id, champ: c.value }) }).then(function (r) {
              return r.json().then(function (v) { if (!r.ok) throw new Error(v.message || v.error); return v; });
            }).then(function (v) { dire(v.message); d.open = false; }).catch(function (e) { dire(e.message); ok.disabled = false; });
          });
          d.append(f); li.append(d);
        }
        liste.append(li);
      });
    }).catch(function (e) { dire(e.message); });
  }

  function afficher(v) {
    resultat.replaceChildren();
    var tete = el('p', 'ng122-resume');
    tete.append(el('strong', '', v.resume));
    if (v.reference) tete.append(' ', el('span', 'ax-muted', '(comparé à : ' + v.reference + ')'));
    resultat.append(tete);
    var ol = el('ol', 'ra122-liste');
    v.constats.forEach(function (c) {
      var li = el('li', 'ra122-obj ra122-' + (c.gravite === 'info' ? 'suggestion' : c.gravite));
      var t = el('p', 'ra122-tete'); t.append(el('span', 'ra122-gravite', GRAVITE[c.gravite] || c.gravite), el('span', '', SECTION[c.section] || c.section));
      li.append(t, el('p', 'ra122-objection', c.titre));
      if (c.sujet) li.append(el('p', 'notranslate', c.sujet));
      if (c.detail) li.append(el('p', 'ax-muted notranslate', c.detail));
      if (c.bloc) {
        var repere = c.bloc[0] === 'r' ? 'Référence · paragraphe non vide ' + (Number(c.bloc.slice(1)) + 1)
          : 'Retour · bloc ' + (Number(c.bloc.slice(1)) + 1) + (c.bloc_fin ? ' – ' + (Number(c.bloc_fin.slice(1)) + 1) : '');
        li.append(el('small', 'ax-muted notranslate', repere));
      }
      if (c.extrait) li.append(el('blockquote', 'ra122-extrait notranslate', c.extrait));
      if (typeof c.avant === 'string') {
        var zone = el('details', 'ng122-ecart');
        zone.append(el('summary', '', 'Comparer les formulations'));
        zone.append(el('strong', '', c.origine || 'Version de référence'),
          el('blockquote', 'ra122-extrait notranslate', c.avant || 'Passage non retrouvé'),
          el('strong', '', 'Version retournée'),
          el('blockquote', 'ra122-extrait notranslate', c.apres || 'Passage non retrouvé'));
        li.append(zone);
      }
      if (c.refuse) { var r = el('p', ''); r.append(el('strong', '', 'Formulation refusée : '), el('span', 'notranslate', c.refuse)); li.append(r); }
      ol.append(li);
    });
    resultat.append(ol);
    var lim = $('[data-ng122-limites]'); lim.replaceChildren(); (v.limites || []).forEach(function (x) { lim.append(el('li', '', x)); });
  }

  $('[data-ng122-examiner]').addEventListener('submit', function (ev) {
    ev.preventDefault();
    var b = ev.target.querySelector('button'); b.disabled = true; invalider(); var demande = revision; dire('Examen du document…');
    api('examiner', { path: chemin, reference: ev.target.reference.value }).then(function (v) { if (demande === revision) { dire('Examen terminé.'); afficher(v); } })
      .catch(function (e) { if (demande === revision) dire(e.message); }).then(function () { b.disabled = false; });
  });
  $('[data-ng122-noter]').addEventListener('submit', function (ev) {
    ev.preventDefault();
    var f = ev.target, b = f.querySelector('button'); b.disabled = true;
    api('noter', { matter: dossier, nature: f.nature.value, sujet: f.sujet.value, texte: f.texte.value, document: chemin }).then(function (r) {
      invalider(); dire(r.message); f.texte.value = ''; f.sujet.value = ''; return charger();
    }).catch(function (e) { dire(e.message); }).then(function () { b.disabled = false; });
  });
  charger();
})();
