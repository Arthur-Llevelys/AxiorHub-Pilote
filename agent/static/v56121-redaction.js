/* AxiorHub 5.6.121 (lot RD) — « Rédiger la réponse » en direct dans le lecteur de Courriels.
   Bouton du courriel ouvert (v5628.js : barre du courriel ; v56116-courriels.js : rangé à côté de « Répondre ») : la rédaction « Répondre »
   s'ouvre avec, en tête, une consigne facultative et les boutons Rédiger, Arrêter, Recommencer, Plus court, Plus formel. Le texte du modèle
   s'écrit mot après mot dans l'éditeur du projet de réponse (au-dessus de la signature et de la citation) ; l'avocat peut le corriger
   pendant et après l'écriture. À la fin du flux, les contrôles du serveur (créneaux vérifiés dans l'agenda, citations, destinataires) sont
   appliqués au texte à l'écran : corrections et points à vérifier en surbrillance, chaque correction annulable.
   Rien n'est enregistré ni envoyé sans geste : l'enregistrement automatique de la rédaction est suspendu jusqu'à « Enregistrer dans
   Brouillons » ; l'envoi reste celui de la rédaction (aperçu, confirmation, envois programmés).
   Le texte du modèle est inséré par textContent / nœuds texte : aucun HTML venant du serveur n'est injecté. */
(function () {
  'use strict';
  if (window.axh56121rd) return;
  var meta = function (n) { return (document.querySelector('meta[name="' + n + '"]') || {}).content || ''; };
  var prefix = meta('axiorhub-prefix'), csrf = meta('axiorhub-csrf');
  var R = 'm56121/redaction/';

  function el(tag, attrs, children) {
    var node = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      if (k === 'text') node.textContent = attrs[k];
      else if (k === 'class') node.className = attrs[k];
      else if (attrs[k] !== null && attrs[k] !== undefined) node.setAttribute(k, attrs[k]);
    });
    (children || []).forEach(function (c) { if (c) node.appendChild(c); });
    return node;
  }
  function api(name, body, keepalive) {
    var opts = body === undefined ? { credentials: 'same-origin', cache: 'no-store' } : {
      method: 'POST', credentials: 'same-origin', keepalive: !!keepalive,
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }, body: JSON.stringify(body)
    };
    return fetch(prefix + '/api440/' + name, opts).then(function (r) {
      return r.json().catch(function () { return { error: 'reponse_invalide', message: 'Réponse inattendue du serveur.' }; }).then(function (d) {
        if (d && d.error) { var x = new Error(d.message || 'Une erreur est survenue.'); x.statut = r.status; x.code = d.error; x.occupe = !!d.occupe; throw x; }
        return d;
      });
    });
  }
  function maintenant() { return (window.performance && performance.now) ? performance.now() : Date.now(); }
  // texte d'un élément de l'éditeur : paragraphes séparés par une ligne vide, <br> = retour à la ligne
  function texteDe(node) {
    var out = [];
    Array.prototype.forEach.call(node.childNodes, function (n) {
      if (n.nodeType === 3) { out.push(n.data); return; }
      if (n.nodeType !== 1) return;
      if (n.tagName === 'BR') { out.push('\n'); return; }
      var t = texteDe(n);
      if (/^(P|DIV|LI|BLOCKQUOTE|H[1-6])$/.test(n.tagName)) out.push((out.length ? '\n\n' : '') + t);
      else out.push(t);
    });
    return out.join('').replace(/ /g, ' ').replace(/\n{3,}/g, '\n\n');
  }

  /* o : { form, editor, t (modèle de la rédaction : source_uid, source_folder, source_uidvalidity), auto, saveBtn, sendBtn, toast, to, cc } */
  function monter(o) {
    var form = o.form, editor = o.editor, toast = o.toast || function () {};
    var st = { gen: 0, id: '', depuis: 0, enCours: false, enregistre: false, produit: '', clic: 0, premier: null, precedent: null, dossier: '' };
    if (o.auto) o.auto.arreter(false);   // rien n'est enregistré sans geste : l'enregistrement automatique attend « Enregistrer dans Brouillons »
    if (o.saveBtn) { o.saveBtn.textContent = 'Enregistrer dans Brouillons'; o.saveBtn.title = 'Enregistrer ce projet dans le dossier Brouillons de la messagerie (rien n’est envoyé)'; }

    // -------------------------------------------------------------- zone de la rédaction en direct
    var consigne = el('input', { type: 'text', id: 'rd121-consigne', maxlength: '500', autocomplete: 'off', 'class': 'rd121-consigne',
                                 placeholder: 'Consigne facultative — exemple : accepte le rendez-vous de mardi, ton cordial' });
    var b = {};
    var bouton = function (cle, texte, titre, cls) {
      b[cle] = el('button', { type: 'button', 'class': 'ax-btn ' + (cls || 'ghost'), 'data-rd121': cle, title: titre, text: texte });
      return b[cle];
    };
    var barre = el('div', { 'class': 'rd121-boutons', role: 'group', 'aria-label': 'Rédaction en direct' }, [
      bouton('rediger', 'Rédiger', 'Rédiger la réponse en direct, avec la consigne si elle est donnée', 'rd121-principal'),
      bouton('arreter', 'Arrêter', 'Arrêter l’écriture : le texte déjà écrit reste dans l’éditeur'),
      bouton('recommencer', 'Recommencer', 'Effacer le texte rédigé et recommencer, avec la consigne'),
      bouton('court', 'Plus court', 'Réécrire le projet en plus court'),
      bouton('formel', 'Plus formel', 'Réécrire le projet dans un registre plus formel'),
      bouton('retablir', 'Rétablir', 'Rétablir le texte précédent (avant la dernière réécriture)')]);
    var etat = el('p', { 'class': 'rd121-etat', role: 'status', 'aria-live': 'polite', text: 'Écrivez une consigne si vous le souhaitez, puis « Rédiger ». Rien n’est enregistré ni envoyé sans vous.' });
    var note = el('p', { 'class': 'rd121-note', hidden: 'hidden' });
    var occupe = el('div', { 'class': 'rd121-occupe', hidden: 'hidden', role: 'alert' });
    var controles = el('details', { 'class': 'rd121-controles', hidden: 'hidden' });
    // 5.6.128 (P17) : langue de la réponse (celle du courriel reçu par défaut) ; (P16) traduire le projet, montré à côté
    var T = window.axh56128Traduire;
    var langueRep = el('select', { 'class': 'tr128-langue', id: 'rd128-langue', 'aria-label': 'Langue de la réponse' },
                       [el('option', { value: '', text: 'Langue du courriel reçu' })]);
    (T ? T.langues : []).forEach(function (l) { langueRep.appendChild(el('option', { value: l[0], text: l[1] })); });
    var infoLangue = el('span', { 'class': 'rd128-info', role: 'status', 'aria-live': 'polite' });
    var trChoix = T ? T.choixLangue('rd128-tr', 'en-GB') : null;
    var trBtn = T ? el('button', { type: 'button', 'class': 'ax-btn ghost', 'data-rd128': 'traduire', text: '文A Traduire le projet',
                                  title: 'Traduire le projet avec l’IA : la traduction s’affiche à côté, vous choisissez de l’insérer' }) : null;
    var trPanneau = T ? T.panneau() : null;
    var ligneLangue = el('div', { 'class': 'rd128-langue' }, [
      el('label', { 'for': 'rd128-langue', text: 'Langue de la réponse' }), langueRep, infoLangue,
      T ? el('label', { 'for': 'rd128-tr', 'class': 'rd128-sep', text: 'Traduire le projet en' }) : null, trChoix, trBtn]);
    var zone = el('section', { 'class': 'rd121', 'data-rd121-zone': '', 'aria-label': 'Rédiger la réponse en direct' }, [
      el('div', { 'class': 'rd121-ligne' }, [el('label', { 'for': 'rd121-consigne', 'class': 'rd121-masque', text: 'Consigne (facultative)' }), consigne, barre]),
      ligneLangue, etat, trPanneau, note, occupe, controles]);
    var tete = form.querySelector('.bx5628-compose-head');
    form.insertBefore(zone, tete ? tete.nextSibling : form.firstChild);
    // 5.6.122 : micro à côté de « Rédiger » : la consigne se dicte avec la dictée locale commune (v56108-dictee.js), puis « Rédiger »
    if (window.axiorhubDictee108 && window.axiorhubDictee108.monter) {
      var micro = window.axiorhubDictee108.monter(consigne, { type: 'texte', apres: b.rediger });
      if (micro) { micro.setAttribute('data-rd121', 'micro'); micro.classList.add('rd121-micro'); }
    }
    var ajuster = function () { if (window.axh56106r && window.axh56106r.ajuster) window.axh56106r.ajuster(form); };   // éditeur : place restante
    if (window.ResizeObserver) new ResizeObserver(ajuster).observe(zone);
    ajuster();

    // -------------------------------------------------------------- texte du projet dans l'éditeur (au-dessus de la signature)
    var cont = null, para = null, noeud = null, nl = 0;
    function conteneur() {
      if (cont && editor.contains(cont)) return cont;
      cont = el('div', { 'class': 'rd121-texte', 'data-rd121-texte': '' });
      var premier = editor.firstChild;
      if (premier && premier.nodeType === 1 && premier.tagName === 'P' && !(premier.textContent || '').trim() && !premier.querySelector('img')) {
        editor.replaceChild(cont, premier);   // la ligne vide de tête de la rédaction devient le texte rédigé
      } else editor.insertBefore(cont, editor.firstChild);
      para = noeud = null; nl = 0;
      return cont;
    }
    function vider() { conteneur().textContent = ''; para = noeud = null; nl = 0; st.produit = ''; }
    function nouveauParagraphe() { para = el('p'); noeud = document.createTextNode(''); para.appendChild(noeud); conteneur().appendChild(para); }
    function ecrire(texte) {
      if (st.aVider) { st.aVider = false; vider(); }   // l'ancien texte ne part qu'au premier mot du nouveau (modèle occupé : rien n'est perdu)
      var c = conteneur();
      String(texte).split(/(\n)/).forEach(function (morceau) {
        if (morceau === '') return;
        if (morceau === '\n') { nl += 1; return; }
        morceau = morceau.replace(/\r/g, '');
        if (!morceau) return;
        if (!para || !c.contains(para)) { nouveauParagraphe(); nl = 0; }
        else if (nl >= 2) { nouveauParagraphe(); }
        else if (nl === 1) { para.appendChild(document.createElement('br')); noeud = document.createTextNode(''); para.appendChild(noeud); }
        nl = 0;
        if (!noeud || noeud.parentNode !== para) { noeud = document.createTextNode(''); para.appendChild(noeud); }
        noeud.appendData(morceau);   // la saisie de l'avocat ailleurs dans l'éditeur n'est jamais touchée ; son curseur reste en place
      });
      st.produit += texte;
      if (st.premier === null && /\S/.test(st.produit)) {
        st.premier = Math.round(maintenant() - st.clic);
        zone.setAttribute('data-rd121-premier-mot-ms', String(st.premier));
      }
    }
    function texteActuel() { return cont && editor.contains(cont) ? texteDe(cont).trim() : ''; }
    function modifie() { return st.edite && texteActuel() !== ''; }   // l'avocat a tapé dans le projet depuis le dernier « Rédiger »

    // -------------------------------------------------------------- états de l'écran
    function boutons() {
      var a = texteActuel() !== '';
      b.rediger.hidden = st.enCours || a; b.arreter.hidden = !st.enCours;
      b.recommencer.hidden = st.enCours || !a; b.court.hidden = st.enCours || !a; b.formel.hidden = st.enCours || !a;
      b.retablir.hidden = st.enCours || st.precedent === null;
      zone.setAttribute('data-rd121-etat', st.enCours ? 'ecriture' : (a ? 'pret' : 'vide'));
    }
    function dire(texte) { etat.textContent = texte; etat.title = texte; }
    function proposerFond(message) {
      occupe.textContent = '';
      occupe.hidden = false;
      occupe.appendChild(el('p', { text: message }));
      var fond = el('button', { type: 'button', 'class': 'ax-btn', 'data-rd121': 'fond', text: 'Préparer une réponse en arrière-plan' });
      fond.addEventListener('click', function () {
        fond.disabled = true;
        var dossier = st.dossier || '';
        api('m5625/boite/repondre', { uid: o.t.source_uid, dossier: o.t.source_folder || '', uidvalidity: o.t.source_uidvalidity || '', matter: dossier,
                                      sans_dossier: dossier ? '' : 'oui', instruction: consigne.value.trim(), pieces_jointes: true })
          .then(function (r) { toast(r.message); occupe.hidden = true; dire(r.message); })
          .catch(function (e) { fond.disabled = false; toast(e.message, true); });
      });
      occupe.appendChild(fond);
    }

    // -------------------------------------------------------------- flux
    function demarrer(mode) {
      var projet = '';
      if (mode === 'plus_court' || mode === 'plus_formel') {
        projet = texteActuel();
        if (!projet) { toast('Le projet est vide : rien à réécrire.', true); return; }
      }
      if (mode === 'recommencer' && modifie() && !window.confirm('Recommencer ? Le texte rédigé et vos corrections dans ce texte seront remplacés.')) return;
      st.gen += 1; var gen = st.gen;
      if (st.id && st.enCours) arreterServeur(st.id);
      st.enCours = true; st.depuis = 0; st.premier = null; st.clic = maintenant();
      zone.removeAttribute('data-rd121-premier-mot-ms'); zone.removeAttribute('data-rd121-arret'); zone.removeAttribute('data-rd121-controle');
      occupe.hidden = true; controles.hidden = true; controles.textContent = ''; note.hidden = true;
      if (mode !== 'rediger') st.precedent = cont && editor.contains(cont) ? cont.cloneNode(true) : null;
      st.produit = ''; st.aVider = true; st.edite = false; boutons();
      dire(mode === 'plus_court' ? 'Réécriture en plus court…' : mode === 'plus_formel' ? 'Réécriture plus formelle…' : 'Rédaction en cours…');
      api(R + 'demarrer', { uid: o.t.source_uid, dossier: o.t.source_folder || '', uidvalidity: o.t.source_uidvalidity || '', mode: mode,
                            consigne: consigne.value.trim(), projet: projet, langue: langueRep.value }).then(function (v) {
        if (gen !== st.gen) { arreterServeur(v.id); return; }
        st.id = v.id; st.dossier = v.dossier || '';
        if (v.langue) {   // 5.6.128 (P17) : la langue retenue est dite ; le choix au-dessus permet d'en changer
          infoLangue.textContent = 'Réponse en ' + String(v.langue.libelle || '').toLowerCase() +
            (v.langue.choisie ? ' (choisie)' : v.langue.sure ? ' (langue du courriel reçu)' : ' (langue du courriel incertaine : français)');
        }
        zone.setAttribute('data-rd121-session', v.id);
        if (v.note) { note.textContent = v.note; note.hidden = false; }
        dire('Rédaction en cours — ' + ((v.modele || {}).libelle || 'modèle local') + '. Vous pouvez corriger le texte pendant qu’il s’écrit.');
        suivre(gen, 0);
      }).catch(function (e) {
        if (gen !== st.gen) return;
        st.enCours = false; st.aVider = false; boutons();
        if (e.occupe) { dire('Rédaction en direct impossible pour le moment.'); proposerFond(e.message); } else { dire(e.message); toast(e.message, true); }
      });
    }
    function suivre(gen, essais) {
      if (gen !== st.gen) return;
      if (!document.contains(form)) { arreterServeur(st.id); st.enCours = false; return; }   // rédaction fermée : le flux s'arrête au serveur
      api(R + 'suivre?id=' + encodeURIComponent(st.id) + '&depuis=' + st.depuis).then(function (v) {
        if (gen !== st.gen) return;
        if (v.ajout) { ecrire(v.ajout); st.depuis = v.longueur; }
        if (v.fini && v.longueur <= st.depuis) { fin(v); return; }
        suivre(gen, 0);
      }).catch(function (e) {
        if (gen !== st.gen) return;
        if (e.statut || essais >= 5) { st.enCours = false; boutons(); dire(e.message); return; }
        setTimeout(function () { suivre(gen, essais + 1); }, 800);   // réseau coupé un instant : nouvel essai, rien n'est perdu
      });
    }
    function fin(v) {
      st.enCours = false; st.aVider = false; boutons();
      if (v.etat === 'termine') dire('Projet rédigé' + (st.premier !== null ? ' (premier mot en ' + (st.premier / 1000).toFixed(1).replace('.', ',') + ' s)' : '') + '. Contrôles en cours…');
      else dire(v.message || 'Rédaction arrêtée.');
      if (v.occupe && !/\S/.test(st.produit)) { dire('Rédaction en direct impossible pour le moment.'); st.aVider = false; proposerFond(v.message); return; }
      if (texteActuel() && v.code !== 'remplacee' && v.code !== 'page_fermee') controler();
    }
    function arreterServeur(id) {
      if (!id) return;
      api(R + 'arreter', { id: id }, true).catch(function () { /* déjà terminée */ });
    }
    function arreter() {
      if (!st.enCours) return;
      st.gen += 1;
      var id = st.id;
      st.enCours = false; boutons();
      dire('Arrêt…');
      api(R + 'arreter', { id: id, depuis: st.depuis }).then(function (v) {
        if (v.ajout) ecrire(v.ajout);
        st.aVider = false;   // arrêté avant le premier mot : l'ancien texte reste
        zone.setAttribute('data-rd121-arret', 'fait');
        dire('Rédaction arrêtée : le texte écrit reste dans l’éditeur, à corriger librement.');
        if (texteActuel()) controler();
      }).catch(function (e) { dire(e.message); });
    }

    // -------------------------------------------------------------- contrôles de fin de flux, en surbrillance
    function deballer(m) { var p = m.parentNode; if (!p) return; while (m.firstChild) p.insertBefore(m.firstChild, m); p.removeChild(m); p.normalize(); }
    function trouver(texte) {
      if (!texte || !cont) return null;
      var w = document.createTreeWalker(cont, NodeFilter.SHOW_TEXT, null), n;
      while ((n = w.nextNode())) {
        if (n.parentNode && n.parentNode.closest && n.parentNode.closest('mark.rd121-mark')) continue;
        var i = n.data.indexOf(texte);
        if (i >= 0) { var milieu = n.splitText(i); milieu.splitText(texte.length); return milieu; }
      }
      return null;
    }
    function marquer(texte, remplacement, classe, motif) {
      var n = trouver(texte);
      if (!n) return null;
      var m = el('mark', { 'class': 'rd121-mark ' + classe, title: motif, 'data-rd121-avant': texte });
      m.textContent = remplacement === null ? texte : remplacement;
      n.parentNode.replaceChild(m, n);
      return m;
    }
    function controler() {
      Array.prototype.forEach.call(cont ? cont.querySelectorAll('mark.rd121-mark') : [], deballer);
      controles.hidden = false; controles.textContent = ''; controles.open = false;
      controles.appendChild(el('summary', { text: 'Contrôles en cours (agenda, citations, destinataires)…' }));
      zone.setAttribute('data-rd121-controle', 'en_cours');
      api(R + 'controler', { id: st.id, texte: texteActuel(), a: o.to ? o.to.value : '', cc: o.cc ? o.cc.value : '' }).then(function (r) {
        controles.textContent = '';
        var liste = el('ul', { 'class': 'rd121-liste' });
        (r.corrections || []).forEach(function (c) {
          var m = marquer(c.avant, c.apres, 'rd121-corr', c.motif);
          var li = el('li', { 'class': 'rd121-item rd121-item-corr' }, [el('span', { text: (m ? 'Corrigé : « ' + c.avant + ' » → « ' + c.apres + ' ». ' : 'Non appliqué (texte modifié) : « ' + c.avant + ' ». ') + c.motif })]);
          if (m) {
            var annuler = el('button', { type: 'button', 'class': 'ax-btn ghost rd121-annuler', text: 'Annuler cette correction' });
            annuler.addEventListener('click', function () { if (m.parentNode) { m.textContent = c.avant; deballer(m); } li.remove(); });
            li.appendChild(annuler);
          }
          liste.appendChild(li);
        });
        (r.alertes || []).forEach(function (a) {
          if (a.texte) marquer(a.texte, null, 'rd121-alerte', a.motif);
          liste.appendChild(el('li', { 'class': 'rd121-item rd121-item-alerte', text: 'À vérifier : ' + a.motif }));
        });
        (r.infos || []).forEach(function (t) { liste.appendChild(el('li', { 'class': 'rd121-item rd121-item-info', text: 'Vérifié : ' + t })); });
        var refaire = el('button', { type: 'button', 'class': 'ax-btn ghost', 'data-rd121': 'controler', text: 'Contrôler à nouveau' });
        refaire.addEventListener('click', controler);
        controles.appendChild(el('summary', { 'class': 'rd121-resume', text: r.resume + (liste.children.length ? ' Détails' : '') }));
        if (liste.children.length) controles.appendChild(liste);
        controles.appendChild(refaire);
        zone.setAttribute('data-rd121-controle', 'fait');
        dire('Projet prêt à relire ; rien n’est enregistré ni envoyé avant « Enregistrer dans Brouillons » ou « Envoyer ».');
      }).catch(function (e) {
        controles.textContent = '';
        controles.appendChild(el('summary', { 'class': 'rd121-erreur', text: e.message }));
        zone.setAttribute('data-rd121-controle', 'erreur');
      });
    }

    // -------------------------------------------------------------- gestes
    if (trBtn) trBtn.addEventListener('click', function () {   // 5.6.128 (P16) : traduction du projet, montrée ; insertion au choix de l'avocat
      if (st.enCours) { dire('Attendez la fin de la rédaction avant de traduire.'); return; }
      var t = texteActuel(), gen = st.gen, cible = trChoix.value, dossier = st.dossier;
      function perimee() {
        if (!st.enCours && gen === st.gen && dossier === st.dossier && cible === trChoix.value && texteActuel() === t) return false;
        trPanneau.hidden = true; trPanneau.textContent = '';
        if (!st.enCours) dire('Le projet ou la langue a changé. Relancez la traduction pour conserver vos corrections.');
        return true;
      }
      if (!t) { toast('Le projet est vide : rien à traduire.', true); return; }
      trBtn.disabled = true; dire('Traduction du projet en cours…');
      trPanneau.hidden = true; trPanneau.textContent = '';
      T.traduire(t, cible, dossier).then(function (d) {
        if (perimee()) return;
        var inserer = el('button', { type: 'button', 'class': 'ax-btn', text: 'Insérer à la place du projet' });
        inserer.addEventListener('click', function () {
          if (perimee()) return;
          st.precedent = cont && editor.contains(cont) ? cont.cloneNode(true) : null;   // « Rétablir » rend le projet d'avant
          vider(); ecrire(d.traduction); st.edite = false; boutons();
          trPanneau.hidden = true; trPanneau.textContent = '';
          dire('Traduction insérée (' + d.libelle.toLowerCase() + ') : relisez-la ; « Rétablir » rend le texte précédent.');
        });
        T.montrer(trPanneau, d, [inserer]);
        dire('Traduction prête : elle s’affiche sous la barre, le projet n’a pas changé.');
      }).catch(function (e) { dire(e.message); toast(e.message, true); }).then(function () { trBtn.disabled = false; });
    });
    b.rediger.addEventListener('click', function () { demarrer('rediger'); });
    b.arreter.addEventListener('click', arreter);
    b.recommencer.addEventListener('click', function () { demarrer('recommencer'); });
    b.court.addEventListener('click', function () { demarrer('plus_court'); });
    b.formel.addEventListener('click', function () { demarrer('plus_formel'); });
    b.retablir.addEventListener('click', function () {
      if (st.precedent === null) return;
      if (st.enCours) arreter();
      var c = conteneur();
      c.parentNode.replaceChild(st.precedent, c);
      cont = st.precedent; st.precedent = null; para = noeud = null; nl = 0;
      st.produit = texteActuel();
      boutons(); dire('Texte précédent rétabli.');
    });
    consigne.addEventListener('keydown', function (ev) {
      if (ev.key === 'Enter') { ev.preventDefault(); if (!st.enCours) demarrer(texteActuel() ? 'recommencer' : 'rediger'); }
    });
    editor.addEventListener('input', function () { st.edite = true; if (!st.enCours) boutons(); });
    window.addEventListener('pagehide', function () { if (st.enCours && st.id) arreterServeur(st.id); });   // page quittée : flux arrêté au serveur
    boutons();
    consigne.focus({ preventScroll: true });

    var controleur = {
      enregistre: function () {   // « Enregistrer dans Brouillons » ou « Envoyer » : geste de la personne ; l'enregistrement automatique reprend
        if (st.enregistre) return;
        st.enregistre = true;
        if (o.auto) o.auto.reprendre();
        if (o.saveBtn) o.saveBtn.textContent = 'Enregistrer le brouillon';
      },
      nonEnregistre: function () { return !st.enregistre && texteActuel() !== ''; },
      enCours: function () { return st.enCours; },
      arreter: arreter,
      demarrer: demarrer
    };
    form.axh56121 = controleur;
    return controleur;
  }

  /* Bouton du courriel ouvert (barre de v5628.js). */
  function bouton(mk, m, c, compose) {
    if (!m || c.role === 'drafts') return null;
    var btn = mk('✍ Rédiger en direct la réponse avec l’IA', 'Rédiger en direct la réponse avec l’IA (consigne facultative ; rien n’est enregistré ni envoyé sans vous)', function () {
      compose('repondre', m, c, { redaction: true });
    }, 'rd121-btn');
    btn.setAttribute('data-rd121-ouvrir', '');
    return btn;
  }

  window.axh56121rd = { monter: monter, bouton: bouton, texteDe: texteDe };
})();
