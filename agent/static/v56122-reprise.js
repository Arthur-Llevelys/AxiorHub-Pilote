/* AxiorHub 5.6.122 (lot HV, HV2) — « Reprise après une nouvelle pièce » : rattacher, sélectionner, mesurer l'effet, conserver, valider.
   Rien n'est modifié ni envoyé sans le geste de l'avocat ; une phrase validée n'est jamais remplacée sans choix. Tout texte par textContent. */
(function () {
  'use strict';
  var racine = document.querySelector('[data-rp122]');
  if (!racine) return;
  var meta = function (n) { return (document.querySelector('meta[name="' + n + '"]') || {}).content || ''; };
  var prefix = meta('axiorhub-prefix') || racine.dataset.prefixe || '', csrf = meta('axiorhub-csrf'), R = '/api440/m56122/reprise/';
  var rid = racine.dataset.id || '';
  var etat = racine.querySelector('[data-rp122-etat]'), corps = racine.querySelector('[data-rp122-corps]'), limites = racine.querySelector('[data-rp122-limites]');
  var attente = null, ouverts = {};

  function el(tag, cls, texte) { var n = document.createElement(tag); if (cls) n.className = cls; if (texte !== undefined && texte !== null) n.textContent = texte; return n; }
  function dire(t) { etat.textContent = t || ''; }
  function api(route, donnees) {
    var o = donnees === undefined ? { credentials: 'same-origin', cache: 'no-store' } : { method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }, body: JSON.stringify(Object.assign({ id: rid }, donnees)) };
    return fetch(prefix + R + route + (donnees === undefined ? '?id=' + encodeURIComponent(rid) : ''), o).then(function (r) {
      return r.json().then(function (v) { if (!r.ok) throw new Error(v.message || v.error || 'Action impossible.'); return v; });
    });
  }
  function bouton(texte, cls) { var b = el('button', cls || 'ax-btn', texte); b.type = 'button'; return b; }
  function ligne(libelle, valeur, source) {
    var li = el('li', 'rp122-ligne'); li.append(el('strong', '', libelle), el('span', '', valeur || '—'));
    if (source) li.append(el('span', 'ax-muted rp122-source', source));
    return li;
  }
  function section(numero, titre) {
    var s = el('section', 'rp122-etape'); var h = el('h2'); h.append(el('span', 'rp122-num', numero), el('span', '', titre)); s.append(h); return s;
  }
  function agir(promesse, apres) {
    dire('Enregistrement…');
    return promesse.then(function (v) { dire(v.message || ''); if (apres) apres(v); return charger(true); })
      .catch(function (x) { dire(x.message); });
  }

  function rattacher(v) {
    var s = section('1', 'Rattacher'), ul = el('ul', 'rp122-liste');
    ul.append(ligne('Dossier', v.dossier_nom), ligne('Pièce', v.titre, v.nom));
    var r = v.rattachement || {};
    if (r.version_de) ul.append(ligne('Version', 'Nouvelle version de', r.version_de.nom));
    (r.doublons || []).forEach(function (d) { ul.append(ligne('Doublon', 'Même contenu que', d.nom)); });
    if (r.registre) ul.append(ligne('Registre des pièces', 'Déjà au registre sous le n°', r.registre.numero));
    s.append(ul);
    var f = el('form', 'rp122-form'), lab = el('label', 'rp122-champ', 'Partie'), champ = el('input');
    champ.name = 'partie'; champ.value = v.partie || ''; champ.maxLength = 200; champ.setAttribute('list', 'rp122-parties');
    var dl = el('datalist'); dl.id = 'rp122-parties';
    (r.parties || []).forEach(function (p) { var o = el('option'); o.value = p; dl.append(o); });
    lab.append(champ, dl); f.append(lab);
    if (!v.partie_relevee) f.append(el('p', 'rp122-alerte', 'Partie à préciser : elle n’a pas été relevée dans la pièce.'));
    var ok = bouton(v.rattachement_etat === 'confirme' ? 'Rattachement confirmé' : 'Confirmer le rattachement');
    ok.addEventListener('click', function () { agir(api('rattacher', { partie: champ.value })); });
    f.append(ok);
    if ((r.doublons || []).length || r.registre) {
      var meme = bouton('C’est la même pièce', 'ax-btn ghost');
      meme.addEventListener('click', function () { agir(api('rattacher', { doublon: 'meme' })); });
      f.append(meme);
    }
    s.append(f);
    return s;
  }

  function selectionner(v) {
    var s = section('2', 'Sélectionner'), sel = v.selection || {}, ul = el('ul', 'rp122-liste');
    (sel.contexte || []).forEach(function (c) { ul.append(ligne(c.libelle, c.valeur || 'à préciser', c.valeur ? c.source : '')); });
    if (sel.avertissement) s.append(el('p','rp122-alerte',sel.avertissement));
    s.append(ul, el('h3', '', 'Outils'));
    var ol = el('ul', 'rp122-outils');
    (sel.outils || []).forEach(function (o) {
      var li = el('li', o.retenu ? 'rp122-retenu' : 'rp122-ecarte');
      li.append(el('span', 'rp122-pastille', o.retenu ? 'Retenu' : 'Écarté'), el('strong', '', o.libelle), el('span', 'ax-muted', o.raison));
      ol.append(li);
    });
    s.append(ol);
    return s;
  }

  function texte(titre, contenu, cls) {
    var d = el('div', 'rp122-texte ' + (cls || '')); d.append(el('span', 'rp122-texte-titre', titre)); d.append(el('blockquote', 'notranslate', contenu)); return d;
  }

  function passage(p, v) {
    var li = el('li', 'rp122-passage' + (p.conflit ? ' rp122-conflit' : ''));
    li.dataset.passage = p.id;
    var tete = el('div', 'rp122-tete');
    tete.append(el('span', 'rp122-lien', (v.liens.filter(function (l) { return l.cle === p.lien; })[0] || {}).libelle || p.lien), el('span', '', p.nom));
    if (p.conflit) tete.append(el('span', 'rp122-pastille-conflit', p.calcul ? 'Prix recalculé · choix requis' : 'Phrase validée : choix requis'));
    li.append(tete);
    var raison = el('p', 'rp122-raison'); raison.append(el('span', '', p.raison), el('span', 'rp122-detail', p.detail)); li.append(raison);
    var textes = el('div', 'rp122-textes');
    textes.append(texte('Projet de départ', p.depart || (p.depart_connu ? 'Passage absent du projet de départ.' : 'Projet de départ inconnu.'), 'rp122-depart'));
    textes.append(texte('Votre version', p.extrait, 'rp122-avocat'));
    if (p.proposition) textes.append(texte('Proposition', p.proposition, 'rp122-proposition'));
    li.append(textes);
    var d = el('details', 'rp122-choix'); d.append(el('summary', '', 'Choisir'));
    if (ouverts[p.id] || p.conflit) d.open = true;
    d.addEventListener('toggle', function () { ouverts[p.id] = d.open; });
    var f = el('form', 'rp122-decision'), champs = el('fieldset'); champs.append(el('legend', '', 'Ce passage'));
    var actuel = (p.decision && p.decision.decision) || p.par_defaut || 'garder';
    Object.keys(v.decisions).forEach(function (cle) {
      if (cle === 'proposition' && !p.proposition) return;
      if (cle === 'modifier' && v.effet.cession) return;
      var lab = el('label'), r = el('input'); r.type = 'radio'; r.name = 'decision'; r.value = cle; r.checked = cle === actuel;
      lab.append(r, el('span', '', v.decisions[cle])); champs.append(lab);
    });
    var zoneLab = el('label', 'rp122-champ', 'Texte qui remplacera le passage'), zone = el('textarea');
    zone.name = 'texte'; zone.rows = 3; zone.maxLength = 4000; zone.value = (p.decision && p.decision.texte) || p.proposition || p.extrait;
    zoneLab.append(zone);
    var montrer = function () { zoneLab.hidden = (f.querySelector('input[name="decision"]:checked') || {}).value !== 'modifier'; };
    champs.addEventListener('change', montrer);
    var retenir = bouton('Retenir');
    retenir.addEventListener('click', function () {
      var choix = (f.querySelector('input[name="decision"]:checked') || {}).value;
      agir(api('decider', { passage: p.id, decision: choix, texte: zone.value }));
    });
    var statut = el('p', 'rp122-statut');
    if (p.decision) statut.append(el('span', '', 'Choix retenu :'), el('span', '', v.decisions[p.decision.decision]));
    else if (p.par_defaut) statut.append(el('span', '', 'Proposition appliquée par défaut : la phrase n’a pas été modifiée par vous.'));
    f.append(champs, zoneLab, retenir, statut);
    montrer();
    d.append(f);
    li.append(d);
    return li;
  }

  function mesurer(v) {
    var s = section('3', 'Mesurer l’effet'), effet = v.effet || {};
    if (v.etat === 'a_mesurer') { s.append(el('p', 'ax-muted', 'Mesure de l’effet sur vos documents en cours…')); return s; }
    var docs = el('ul', 'rp122-liste');
    (effet.documents || []).forEach(function (d) {
      var li = el('li', 'rp122-ligne'); li.append(el('strong', '', d.nom), el('span', 'rp122-compte', String(d.passages)), el('span', 'ax-muted', 'passage(s) à revoir'));
      var traces = (d.transmis || []).concat(d.indices_sortie || []);
      if (traces.length && d.passages) {
        var a = el('div', 'rp122-alerte');
        a.append(el('strong', '', 'Historique à contrôler'));
        traces.forEach(function (t) {
          a.append(el('span', '', t.libelle), el('span', '', t.quand || ''));
        });
        li.append(a);
      }
      if (d.suivi && d.suivi.libelle) li.append(el('span', 'ax-muted', d.suivi.libelle));
      if (d.chemin) {
        var ouvrir = el('a', 'ax-btn ghost', 'Relire dans Word');
        ouvrir.href = prefix + '/documents/edit?vue=scindee&matter=' + encodeURIComponent(v.dossier) + '&path=' + encodeURIComponent(d.chemin);
        li.append(ouvrir);
      }
      docs.append(li);
    });
    (effet.precautions || []).forEach(function (t) { docs.append(el('li', 'rp122-alerte', t)); });
    (effet.erreurs || []).forEach(function (x) { var li = el('li', 'rp122-alerte'); li.append(el('span', '', 'Document illisible :'), el('span', '', x.nom)); docs.append(li); });
    if (!(effet.documents || []).length) docs.append(el('li', 'ax-muted', 'Aucun document Word du cabinet dans ce dossier.'));
    s.append(docs);
    if (v.conflits) { var c = el('p', 'rp122-alerte'); c.append(el('span', '', 'Conflits à trancher :'), el('span', 'rp122-compte', String(v.conflits))); s.append(c); }
    var ol = el('ol', 'rp122-passages');
    (effet.passages || []).forEach(function (p) { ol.append(passage(p, v)); });
    if (!(effet.passages || []).length) s.append(el('p', 'ax-muted', 'Aucun rapprochement automatique dans les documents lisibles.'));
    s.append(ol);
    var again = bouton('Mesurer à nouveau', 'ax-btn ghost');
    again.addEventListener('click', function () { agir(api('mesurer', {})); });
    s.append(again);
    return s;
  }

  function sortie(v, cle) { return v.sorties.filter(function (x) { return x.cle === cle; })[0] || {}; }
  function carteSortie(v, cle, titre) {
    var d = el('div', 'rp122-sortie'), h = el('h3'); h.append(el('span', '', titre));
    var st = sortie(v, cle); if (st.etat_libelle) h.append(el('span', 'rp122-pastille', st.etat_libelle));
    d.append(h); return d;
  }

  function valider(v) {
    var s = section('4', 'Valider'), grille = el('div', 'rp122-sorties');
    s.append(el('p', 'ax-muted', 'Chaque sortie se valide à part. L’accord est l’envoi : rien ne part ni ne s’applique sans votre geste.'));
    // Acte
    var acte = carteSortie(v, 'acte', 'Acte');
    acte.append(el('p', 'ax-muted', 'Les modifications retenues sont écrites en suivi des modifications dans la vue scindée ; l’original n’est jamais remplacé.'));
    var ba = bouton('Préparer dans la vue scindée');
    ba.addEventListener('click', function () { agir(api('appliquer', {})); });
    if (v.effet.source_indisponible || v.effet.recalcul_requis || (v.effet.cession && !v.effet.cession.autorise)) ba.disabled = true;
    acte.append(ba);
    var refs = []; try { refs = JSON.parse(sortie(v, 'acte').reference || '[]'); } catch (x) { refs = []; }
    refs.forEach(function (r) {
      var a = el('a', 'ax-btn ghost', r.nom);
      a.href = prefix + '/documents/edit?' + new URLSearchParams({ vue: 'scindee', path: r.chemin, matter: v.dossier, session: r.session }).toString();
      acte.append(a);
    });
    grille.append(acte);
    // Courriel
    var cour = carteSortie(v, 'courriel', 'Courriel');
    var fc = el('form', 'rp122-form-col');
    var l1 = el('label', 'rp122-champ', 'Destinataires'), dest = el('input'); dest.name = 'destinataires'; dest.type = 'text'; l1.append(dest);
    var l2 = el('label', 'rp122-champ', 'Objet'), objet = el('input'); objet.name = 'objet'; objet.value = v.courriel.objet; l2.append(objet);
    var l3 = el('label', 'rp122-champ', 'Message'), txt = el('textarea'); txt.name = 'corps'; txt.rows = 8; txt.value = v.courriel.corps; l3.append(txt);
    var bc = bouton('Déposer dans les brouillons');
    if (v.effet.source_indisponible) bc.disabled = true;
    if (v.effet.cession || v.effet.recalcul_requis) {
      txt.readOnly = objet.readOnly = true;
      bc.disabled = !v.courriel.corps;
      fc.append(el('p', 'ax-muted', 'Cession — seul le prix contrôlé figure dans ce projet. Relire le brouillon dans la messagerie.'));
    }
    bc.addEventListener('click', function () { agir(api('courriel', { destinataires: dest.value, objet: objet.value, corps: txt.value })); });
    fc.append(l1, l2, l3, bc, el('p', 'ax-muted', 'Le courriel n’est jamais envoyé par le logiciel : vous l’envoyez depuis la messagerie.'));
    cour.append(fc);
    grille.append(cour);
    // Bordereau
    var bord = carteSortie(v, 'bordereau', 'Bordereau'), reg = (v.rattachement || {}).registre;
    if (reg) { var p = el('p', ''); p.append(el('span', '', 'Déjà au registre sous le n°'), el('strong', '', reg.numero)); bord.append(p); }
    var fb = el('form', 'rp122-form');
    var lc = el('label', 'rp122-champ', 'Côté'), cote = el('select'); cote.name = 'cote';
    [['cabinet', 'Cabinet'], ['adverse', 'Partie adverse'], ['commun', 'Commune']].forEach(function (c) { var o = el('option', '', c[1]); o.value = c[0]; cote.append(o); });
    lc.append(cote);
    var ln = el('label', 'rp122-champ', 'Numéro'), num = el('input'); num.name = 'numero'; num.maxLength = 30; num.value = v.numero || ''; ln.append(num);
    var bb = bouton('Ajouter au registre des pièces');
    bb.addEventListener('click', function () { agir(api('bordereau', { cote: cote.value, numero: num.value })); });
    fb.append(lc, ln, bb); bord.append(fb);
    grille.append(bord);
    // Note interne
    var note = carteSortie(v, 'note', 'Note interne');
    note.append(el('p', 'ax-muted', 'Rattachement, contexte, outils, passages et choix : document Word du dossier, jamais communiqué.'));
    var bn = bouton('Déposer la note interne');
    bn.addEventListener('click', function () { agir(api('note', {})); });
    note.append(bn);
    grille.append(note);
    s.append(grille);
    var pied = el('div', 'rp122-pied'), fin = bouton('Terminer la reprise'), ecarter = bouton('Écarter', 'ax-btn ghost');
    fin.addEventListener('click', function () { agir(api('terminer', {})); });
    ecarter.addEventListener('click', function () { agir(api('ecarter', {})); });
    pied.append(fin, ecarter);
    s.append(pied);
    return s;
  }

  function prix(v) {
    var c = v.effet.cession, d = el('details', 'rp122-choix'), f = el('form', 'rp122-form-col');
    f.autocomplete = 'off';
    d.append(el('summary', '', 'Cession de titres · contrôler le prix'));
    d.open = !!(c || v.effet.recalcul_requis);
    if (c) {
      d.append(el('p', 'notranslate', c.note), el('p', c.autorise ? 'ax-muted' : 'rp122-alerte',
        c.avertissement || 'Prix inférieur au plafond du mandat.'));
      if (c.variante_hors_mandat) d.append(el('p', 'rp122-alerte', 'La variante qui ajoute deux fois la trésorerie atteint ou dépasse le plafond.'));
      if (c.clause) d.append(el('blockquote', 'notranslate', c.clause));
      if (c.a_relire || !v.effet.passages.some(p => p.calcul)) d.append(el('p', 'rp122-alerte', 'Vérifier manuellement les clauses sans correspondance certaine.'));
    }
    if (v.effet.recalcul_requis) d.append(el('p','rp122-alerte','Nouvelle mesure. Refaire le calcul avant de préparer la clause ou le courriel.'));
    var champs = el('details', 'rp122-choix');
    champs.open = !c;
    champs.append(el('summary', '', 'Justificatifs et calcul en euros'));
    f.append(el('p', 'ax-muted', 'Valeur d’entreprise − dette brute + trésorerie + BFR constaté − BFR cible. Même date de référence pour tous les postes.'));
    function champ(n, lib, type, valeur) {
      var label = el('label', 'rp122-champ', lib), x = el('input');
      x.type = type; x.name = n; x.value = valeur || ''; x.required = true; x.maxLength = 140;
      label.append(x); f.append(label); return x;
    }
    var avant = c ? c.base : {}, base = avant.dette_brute || {};
    var jour = champ('date','Date de référence','date',base.date);
    var clause = champ('clause','Version de la clause','text',base.clause);
    var lignes = [['valeur_entreprise','Valeur d’entreprise'],['dette_brute','Dette brute initiale'],['tresorerie','Trésorerie'],
      ['bfr_constate','BFR constaté'],['bfr_cible','BFR cible'],['nouvelle_dette','Dette brute corrigée']].map(([k,label]) => {
        var a = avant[k] || {};
        var m = champ(k,label + ' (€)','text',a.montant); m.inputMode = 'decimal';
        var p = champ(k+'-source','Pièce, page ou cellule · '+label.toLowerCase(),'text',a.emplacement);
        return [k,m,p];
      });
    var cap = champ('interne','Plafond interne (€) · transmis uniquement au serveur du cabinet pour ce contrôle','password');
    cap.autocomplete = 'new-password'; cap.inputMode = 'decimal';
    var ok = champ('confirme','Je confirme la formule, les chiffres et les justificatifs','checkbox');
    var b = bouton('Vérifier et préparer les révisions');
    b.type = 'submit'; f.append(b);
    f.addEventListener('submit', ev => {
      ev.preventDefault();
      if (b.disabled) return;
      var data = {revision:v.effet.revision, date:jour.value, clause:clause.value, devise:'EUR', confirme:ok.checked, plafond:cap.value};
      lignes.forEach(([k,m,p]) => { data[k] = {montant:m.value, emplacement:p.value}; });
      b.disabled = true; cap.value = '';
      agir(api('prix',data)).finally(() => { b.disabled = false; });
    });
    champs.append(f); d.append(champs); return d;
  }

  function rendre(v) {
    corps.textContent = '';
    var tete = el('div', 'rp122-entete');
    tete.append(el('span', 'rp122-pastille', v.etat_libelle), el('strong', '', v.titre), el('span', 'ax-muted', v.dossier_nom));
    corps.append(tete);
    corps.append(rattacher(v), selectionner(v));
    if (!v.effet.source_indisponible && v.etat !== 'a_mesurer' && v.etat !== 'traitee' && v.etat !== 'ecartee') corps.append(prix(v));
    corps.append(mesurer(v));
    if (v.etat === 'traitee' || v.etat === 'ecartee') corps.append(el('p', 'ax-muted', 'Cette reprise est close.'));
    else corps.append(valider(v));
    limites.textContent = '';
    (v.limites || []).forEach(function (t) { limites.append(el('li', '', t)); });
  }

  function charger(garderMessage) {
    return api('vue').then(function (v) {
      rendre(v);
      if (!garderMessage) dire('');
      if (attente) { clearTimeout(attente); attente = null; }
      if (v.etat === 'a_mesurer') attente = setTimeout(function () { charger(true); }, 3000);
    }).catch(function (x) { dire(x.message); });
  }
  charger(false);
})();
