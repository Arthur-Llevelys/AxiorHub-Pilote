/* AxiorHub 5.6.122 (lot RW2) — vue scindée « Rédiger à deux » : instructions à gauche, document Word à droite.
   La zone d'instruction n'est jamais redessinée (saisie et curseur conservés) ; seuls la réponse, les propositions et le document le sont.
   Texte inséré souligné, texte supprimé barré, commentaires de l'IA en marge. Tout texte est inséré par textContent. */
(function () {
  'use strict';
  var racine = document.querySelector('[data-vs122]');
  if (!racine) return;
  var meta = function (n) { return (document.querySelector('meta[name="' + n + '"]') || {}).content || ''; };
  var prefix = meta('axiorhub-prefix'), csrf = meta('axiorhub-csrf'), R = '/api440/m56122/scinde/';
  var $ = function (sel) { return racine.querySelector(sel); };
  var etat = $('[data-vs122-etat]'), doc = $('[data-vs122-document]'), reponse = $('[data-vs122-reponse]'), liste = $('[data-vs122-propositions]');
  var formulaire = $('[data-vs122-demande]'), zone = formulaire.querySelector('textarea');
  var sid = '', attente = null, empreinte = '', deja = false, decidee = '', gauche = $('.vs122-gauche');
  var LIBELLES = { proposee: 'À décider', appliquee: 'Appliquée (révision)', rejetee: 'Rejetée', perimee: 'Non appliquée : document modifié', annulee: 'Annulée' };

  function el(tag, cls, texte) { var n = document.createElement(tag); if (cls) n.className = cls; if (texte !== undefined) n.textContent = texte; return n; }
  function dire(t) { etat.textContent = t || ''; }
  function api(route, corps) {
    var o = corps === undefined ? { credentials: 'same-origin', cache: 'no-store' } : { method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }, body: JSON.stringify(corps) };
    return fetch(prefix + R + route, o).then(function (r) {
      return r.json().catch(function () { return { error: 'reponse_invalide', message: 'Réponse inattendue du serveur.' }; }).then(function (d) {
        if (d && d.error) { var x = new Error(d.message || d.error); x.code = d.error; throw x; }
        return d;
      });
    });
  }
  function apercu(t) { t = String(t || ''); return t.length > 90 ? t.slice(0, 87) + '…' : t; }

  /* 5.6.133 (DOC-04) : redessiner ne fait perdre ni le passage lu, ni le curseur ; sur petit écran, un bouton ramène à la proposition. */
  var petit = window.matchMedia('(max-width: 56rem)');
  function reperer() {
    var bas = Array.from(doc.querySelectorAll('[data-bloc]')).find(function (b) { return b.getBoundingClientRect().bottom > 0; });
    var prop = decidee; decidee = '';
    return {bloc: bas ? bas.dataset.bloc : '', haut: bas ? bas.getBoundingClientRect().top : 0, prop: prop, gauche: gauche.scrollTop};
  }
  function replacer(r) {
    gauche.scrollTop = r.gauche;
    if (r.prop) {      // la proposition vient d'être décidée : le curseur passe à la suivante, ou au titre
      var meme = liste.querySelector('[data-proposition="' + r.prop + '"] [data-vs122-decision]'), suite = meme || liste.querySelector('.vs122-proposee [data-vs122-decision]');
      if (suite) suite.focus({preventScroll: true});
    }
    var b = r.bloc && Array.from(doc.querySelectorAll('[data-bloc]')).find(function (x) { return x.dataset.bloc === r.bloc; });
    if (b) window.scrollBy(0, b.getBoundingClientRect().top - r.haut);
  }
  function montrer(bloc, box) {
    var c = Array.from(doc.querySelectorAll('[data-bloc]')).find(function (x) { return x.dataset.bloc === bloc; });
    if (!c) return;
    doc.querySelectorAll('.vs122-vise').forEach(function (x) { x.classList.remove('vs122-vise'); });
    c.classList.add('vs122-vise'); c.tabIndex = -1; c.scrollIntoView({block: 'center'}); c.focus({preventScroll: true});
    var ancien = racine.querySelector('.vs133-revenir'); if (ancien) ancien.remove();
    if (!petit.matches) return;
    var retour = el('button', 'ax-btn vs133-revenir', 'Revenir'); retour.type = 'button';
    retour.addEventListener('click', function () { retour.remove(); box.scrollIntoView({block: 'center'}); var x = box.querySelector('button'); if (x) x.focus({preventScroll: true}); });
    racine.appendChild(retour);
  }
  function dessinerDocument(v) {
    doc.setAttribute('translate', 'no');
    doc.textContent = '';
    v.apercu.forEach(function (p) {
      var bloc = el(p.titre ? 'h3' : 'p', 'vs122-p');
      bloc.dataset.bloc = p.id;
      p.segments.forEach(function (s) {
        bloc.appendChild(s.genre === 'ins' ? el('ins', 'vs122-ins', s.texte) : s.genre === 'del' ? el('del', 'vs122-del', s.texte) : document.createTextNode(s.texte));
      });
      if (!p.segments.length) bloc.appendChild(document.createElement('br'));
      doc.appendChild(bloc);
      p.commentaires.forEach(function (c) { doc.appendChild(el('p', 'vs122-commentaire', 'Commentaire de l’IA : ' + c)); });
    });
  }
  function dessinerPropositions(v) {
    liste.textContent = '';
    var vues = v.propositions.filter(function (p) { return p.etat === 'proposee'; }).concat(v.propositions.filter(function (p) { return p.etat !== 'proposee'; }).slice(-6));
    if (!vues.length) liste.appendChild(el('p', 'ax-muted', 'Aucune proposition pour l’instant.'));
    vues.forEach(function (p) {
      var box = el('div', 'vs122-prop vs122-' + p.etat);
      box.dataset.proposition = p.id;
      p.operations.forEach(function (o) {
        var ligne = el('p');
        if (o.action === 'insert_after_block') { ligne.appendChild(el('span', 'ax-muted', 'Insérer après « ' + apercu(o.avant) + ' » : ')); ligne.appendChild(el('ins', 'vs122-insertion', o.apres)); }
        else if (o.action === 'add_comment') { ligne.appendChild(el('span', 'ax-muted', 'Commentaire sur « ' + apercu(o.avant) + ' » : ')); ligne.appendChild(el('span', '', o.apres)); }
        else { ligne.appendChild(el('del', '', o.avant)); ligne.appendChild(document.createTextNode(' → ')); ligne.appendChild(el('ins', '', o.apres)); }
        ligne.setAttribute('translate', 'no');
        box.appendChild(ligne);
        box.addEventListener('mouseenter', function () { var c = doc.querySelector('[data-bloc="' + o.bloc + '"]'); if (c) { c.classList.add('vs122-vise'); c.scrollIntoView({ block: 'nearest' }); } });
        box.addEventListener('mouseleave', function () { var c = doc.querySelector('[data-bloc="' + o.bloc + '"]'); if (c) c.classList.remove('vs122-vise'); });
      });
      if (p.raison) box.appendChild(el('p', 'ax-muted', p.raison));
      if (p.operations.length) {
        var voir = el('button', 'ax-btn ghost vs133-voir', 'Voir le passage'); voir.type = 'button';
        voir.addEventListener('click', function () { montrer(p.operations[0].bloc, box); });
        box.appendChild(voir);
      }
      if (p.etat === 'proposee') {
        var oui = el('button', 'ax-btn', 'Appliquer'), non = el('button', 'ax-btn ghost', 'Rejeter');
        oui.type = non.type = 'button'; oui.dataset.vs122Decision = 'appliquer'; non.dataset.vs122Decision = 'rejeter';
        [oui, non].forEach(function (b) {
          b.addEventListener('click', function () {
            oui.disabled = non.disabled = true; decidee = p.id;
            api('decider', { id: sid, proposition: p.id, decision: b.dataset.vs122Decision }).then(function (r) { dire(r.message); return rafraichir(); })
              .catch(function (e) { dire(e.message); rafraichir(); });
          });
        });
        box.appendChild(oui); box.appendChild(non);
      } else {
        box.appendChild(el('p', 'ax-muted vs122-statut', (LIBELLES[p.etat] || p.etat) + (p.motif ? ' (' + p.motif + ')' : '')));
      }
      liste.appendChild(box);
    });
  }
  function dessinerReponse(v) {
    reponse.textContent = '';
    var d = v.demandes[0];
    if (!d) return;
    reponse.appendChild(el('p', 'ax-muted vs122-instruction', '« ' + d.instruction + ' »'));
    if (d.etat === 'en_cours') { reponse.appendChild(el('p', 'ax-muted', 'L’IA prépare ses propositions…')); return; }
    var r = d.resultat || {};
    if (r.summary) reponse.appendChild(el('p', d.etat === 'echec' ? 'c5637-alert' : '', r.summary));
    (r.impacts || []).forEach(function (i) { reponse.appendChild(el('p', 'vs122-impact vs122-' + (i.etat || 'info'), i.summary)); });
    (r.limites || []).forEach(function (l) { reponse.appendChild(el('p', 'ax-muted', l)); });
  }
  // Comparaison locale. Ne pas injecter les extraits dans la consigne de l'IA.
  function brancherRevue() {
    var panneau = $('[data-vs122-revue]');
    if (!panneau) return;
    var menu = panneau.querySelector('select'), resultat = panneau.querySelector('[data-revue-resultat]');
    var go = panneau.querySelector('[data-revue-lancer]'), message = panneau.querySelector('[data-revue-etat]');
    var compteur = 0, charge = false, chargement = 0;
    var demandee = /^#confronter=([a-f0-9]{64})$/.exec(location.hash);
    var actualiser = panneau.querySelector('[data-revue-actualiser]');
    function afficher(d, cle) {
      resultat.textContent = '';
      message.textContent = d.alertes.length ? d.alertes.length + (d.alertes.length > 1 ? ' points à vérifier' : ' point à vérifier') + (d.limite ? ' • Affichage limité' : '') :
        'Aucun signal détecté par ces règles. Le projet reste à relire.';
      if (d.piece) {
        var lien = el('a', 'ax-muted', 'Ouvrir la pièce · ' + d.piece.nom + (d.piece.date ? ' · ' + d.piece.date : ''));
        lien.href = d.piece.ouvrir; lien.target = '_blank'; lien.rel = 'noopener noreferrer';
        resultat.appendChild(lien);
      }
      resultat.appendChild(el('p', 'ax-muted', d.avertissement));
      d.alertes.forEach(function (a) {
        var bloc = el('section', 'v122-risque');
        bloc.appendChild(el('h3', '', a.titre));
        bloc.appendChild(el('p', 'v122-question', a.question));
        var voir = el('button', 'ax-btn ghost', 'Voir le paragraphe');
        voir.type = 'button';
        voir.addEventListener('click', function () {
          montrer(a.bloc, bloc);
        });
        bloc.appendChild(voir);
        bloc.appendChild(el('strong', '', 'Projet'));
        bloc.appendChild(el('p', 'v122-extrait notranslate', a.projet));
        if (a.extrait) {
          bloc.appendChild(el('strong', '', 'Pièce' + (a.page ? ' · p. ' + a.page : '')));
          bloc.appendChild(el('p', 'v122-extrait notranslate', a.extrait));
        }
        if (a.modifiable) {
          var edit = el('details'), label = el('label', '', 'Nouvelle rédaction du paragraphe');
          var saisie = el('textarea'), appliquer = el('button', 'ax-btn', 'Appliquer en révision Word');
          edit.appendChild(el('summary', '', 'Corriger ce passage'));
          saisie.value = a.projet; saisie.rows = 4; saisie.maxLength = 1800;
          label.appendChild(saisie); edit.appendChild(label);
          appliquer.type = 'button'; appliquer.disabled = true;
          saisie.addEventListener('input', function () {
            appliquer.disabled = !saisie.value.trim() || saisie.value.trim() === a.projet.trim() || /[\r\n\t]/.test(saisie.value);
          });
          appliquer.addEventListener('click', function () {
            appliquer.disabled = true; go.disabled = menu.disabled = actualiser.disabled = true;
            message.textContent = 'Vérification du paragraphe et de la source…';
            api('corriger', {id: sid, piece: cle, alerte: a.id, texte: saisie.value}).then(function (r) {
              resultat.textContent = '';
              message.textContent = r.message + ' Relancez le contrôle pour poursuivre.';
              return rafraichir();
            }).catch(function (e) {
              message.textContent = e.message;
              if (e.code === 'revue_modifiee' || e.code === 'revue_absente') charge = false;
            }).finally(function () { go.disabled = menu.disabled = actualiser.disabled = false; });
          });
          edit.appendChild(appliquer); bloc.appendChild(edit);
        } else {
          bloc.appendChild(el('p', 'ax-muted', 'Paragraphe long, complexe ou déjà révisé. Vérifiez-le dans Word.'));
        }
        resultat.appendChild(bloc);
      });
    }
    function charger() {
      if (!sid || charge) return;
      charge = true;
      var numero = ++chargement;
      api('pieces?id=' + encodeURIComponent(sid)).then(function (d) {
        if (numero !== chargement) return;
        menu.length = 1;
        d.pieces.forEach(function (item) {
          var o = el('option', '', item.nom + (item.disponible ? '' : ' · lecture indisponible'));
          o.value = item.id; o.disabled = !item.disponible; menu.appendChild(o);
        });
        if (!d.pieces.length) message.textContent = 'Aucune autre pièce indexée. Le projet seul peut être relu.';
        if (d.limite) message.textContent = 'Liste limitée aux premiers résultats indexés.';
        if (demandee) {
          var cible = d.pieces.find(function (p) { return p.id === demandee[1]; });
          demandee = null;
          if (cible && cible.disponible) {
            menu.value = cible.id;
            go.click();
          } else {
            message.textContent = 'Cette version a changé ou sa lecture est indisponible. Vérifiez la liste des pièces.';
          }
        }
      }).catch(function (e) { if (numero === chargement) { message.textContent = e.message; charge = false; } });
    }
    panneau.addEventListener('toggle', function () { if (panneau.open) charger(); });
    function changer() { compteur++; resultat.textContent = ''; message.textContent = ''; }
    menu.addEventListener('change', changer);
    actualiser.addEventListener('click', function () {
      changer(); charge = false; charger();
    });
    go.addEventListener('click', function () {
      var num = ++compteur, cle = menu.value;
      go.disabled = true; resultat.textContent = ''; message.textContent = 'Relecture locale…';
      api('confronter', {id: sid, piece: cle}).then(function (d) {
        if (num === compteur) afficher(d, cle);
      }).catch(function (e) { if (num === compteur) message.textContent = e.message; })
        .finally(function () { go.disabled = false; });
    });
    if (location.hash === '#confronter' || demandee) panneau.open = true;
    if (panneau.open) charger();
  }

  function rafraichir() {
    return api('vue?id=' + encodeURIComponent(sid)).then(function (v) {
      var marque = JSON.stringify([v.version, v.propositions, v.demandes, v.enregistre]);
      if (marque !== empreinte) {
        empreinte = marque;
        var place = reperer();
        dessinerDocument(v); dessinerPropositions(v); dessinerReponse(v);
        if (deja) replacer(place);
        deja = true;
        $('[data-vs122-version]').textContent = v.modifie ? 'Copie de travail modifiée (' + v.version + ' révision(s) appliquée(s))' + (v.enregistre ? ' · dernière version enregistrée' : '') : 'Copie de travail identique à l’original';
        $('[data-vs122="annuler"]').disabled = !v.annulable;
      }
      var enCours = v.demandes.some(function (d) { return d.etat === 'en_cours'; });
      clearTimeout(attente);
      if (enCours) attente = setTimeout(rafraichir, 2000);
      return v;
    });
  }

  formulaire.addEventListener('submit', function (ev) {
    ev.preventDefault();
    var texte = zone.value.trim();
    if (texte.length < 3) { dire('Écrivez votre instruction.'); zone.focus(); return; }
    var b = formulaire.querySelector('[data-vs122-envoyer]'); b.disabled = true; dire('Préparation des propositions…');
    api('demander', { id: sid, instruction: texte }).then(function (r) { dire(r.message); zone.value = ''; return rafraichir(); })
      .catch(function (e) { dire(e.message); }).then(function () { b.disabled = false; });
  });
  zone.addEventListener('keydown', function (ev) { if (ev.key === 'Enter' && (ev.ctrlKey || ev.metaKey)) { ev.preventDefault(); formulaire.requestSubmit(); } });
  $('[data-vs122="annuler"]').addEventListener('click', function () {
    api('annuler', { id: sid }).then(function (r) { dire(r.message); return rafraichir(); }).catch(function (e) { dire(e.message); });
  });
  $('[data-vs122="enregistrer"]').addEventListener('click', function () {
    var b = this; b.disabled = true; dire('Enregistrement d’une nouvelle version…');
    api('enregistrer', { id: sid }).then(function (r) { dire(r.message); return rafraichir(); }).catch(function (e) { dire(e.message); }).then(function () { b.disabled = false; });
  });

  var reprise = racine.dataset.session ? Promise.resolve({ id: racine.dataset.session }) : api('ouvrir', { path: racine.dataset.chemin });   // 5.6.122 (HV1) : session des corrections du confrère adverse
  reprise.then(function (r) {
    sid = r.id;
    brancherRevue();
    if (r.suivi_pieces === false && $('[data-vs122-revue]')) {
      $('[data-vs122-revue]').appendChild(el('p', 'ax-muted', 'Suivi dans Aujourd’hui indisponible pour cette ouverture. Vérifiez le dossier et son index.'));
    }
    racine.querySelectorAll('[data-vs122-export]').forEach(function (a) {
      a.href = prefix + R + 'exporter?' + new URLSearchParams({ id: sid, format: a.dataset.vs122Export }).toString();
    });
    var verifier = racine.querySelector('[data-ce122-ouvrir]'), hote = racine.querySelector('[data-ce122-hote]');   // 5.6.122 (HV7)
    if (verifier && hote) verifier.addEventListener('click', function () {
      if (window.ax122Controle) window.ax122Controle.ouvrir(hote, { session: sid });
    });
    return rafraichir();
  }).then(function () { dire('Document ouvert : donnez une instruction à gauche.'); }).catch(function (e) { dire(e.message); });
}());
