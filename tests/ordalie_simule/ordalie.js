/* Page Ordalie SIMULÉE (essais AxiorHub 5.6.113, lot 12), conforme au relevé du vrai site : accueil, menu (projets, « Récents »), fenêtre
   « Nouveau projet » (« Nom du projet », « Privé », « Couleur », région « Importer des documents », « Annuler », « Créer le projet », « Fermer »),
   pièces jointes, conversation (titre généré, « Annuler », « Tâche en cours » et « n étapes » pendant window.ORDALIE_DUREE, question
   d'Ordalie pour une note, puis « Message assistant » avec étapes, rappel de la question-choix, réponse et cartes des documents produits :
   « DOC », titre, « Créé », « DOCX · 15,8 ko · projet », « Ouvrir dans l'éditeur », « Télécharger le document » ; régions « Sources » et
   « Documents » ; état gardé dans localStorage, la conversation rouverte reprend où elle en est ; suite dans la même conversation),
   éditeur (« Fichier » › « Télécharger ») et fenêtre « Exporter le document » qui produit un .docx fictif téléchargé localement.
   « Télécharger le document » : fichier direct ou fenêtre d'export selon window.ORDALIE_TELECHARGEMENT (config.js du serveur d'essai).
   Aucune donnée réelle ; aucune requête vers un autre site. */
(function () {
  'use strict';
  var DOCX = 'UEsDBBQAAAAAAAAAIVyRzx8FKQEAACkBAAATAAAAW0NvbnRlbnRfVHlwZXNdLnhtbDw/eG1sIHZlcnNpb249IjEuMCI/PjxUeXBlcyB4bWxucz0iaHR0cDovL3NjaGVtYXMub3BlbnhtbGZvcm1hdHMub3JnL3BhY2thZ2UvMjAwNi9jb250ZW50LXR5cGVzIj48RGVmYXVsdCBFeHRlbnNpb249InhtbCIgQ29udGVudFR5cGU9ImFwcGxpY2F0aW9uL3htbCIvPjxPdmVycmlkZSBQYXJ0TmFtZT0iL3dvcmQvZG9jdW1lbnQueG1sIiBDb250ZW50VHlwZT0iYXBwbGljYXRpb24vdm5kLm9wZW54bWxmb3JtYXRzLW9mZmljZWRvY3VtZW50LndvcmRwcm9jZXNzaW5nbWwuZG9jdW1lbnQubWFpbit4bWwiLz48L1R5cGVzPlBLAwQUAAAAAAAAACFcs53p7M0AAADNAAAAEQAAAHdvcmQvZG9jdW1lbnQueG1sPHc6ZG9jdW1lbnQgeG1sbnM6dz0iaHR0cDovL3NjaGVtYXMub3BlbnhtbGZvcm1hdHMub3JnL3dvcmRwcm9jZXNzaW5nbWwvMjAwNi9tYWluIj48dzpib2R5Pjx3OnA+PHc6cj48dzp0PkNvdXJyaWVyIGRlIG1pc2UgZW4gZGVtZXVyZSBmaWN0aWYgKHBhZ2UgT3JkYWxpZSBzaW11bMOpZSkuPC93OnQ+PC93OnI+PC93OnA+PC93OmJvZHk+PC93OmRvY3VtZW50PlBLAQIUABQAAAAAAAAAIVyRzx8FKQEAACkBAAATAAAAAAAAAAAAAACAAQAAAABbQ29udGVudF9UeXBlc10ueG1sUEsBAhQAFAAAAAAAAAAhXLOd6ezNAAAAzQAAABEAAAAAAAAAAAAAAIABWgEAAHdvcmQvZG9jdW1lbnQueG1sUEsFBgAAAAACAAIAgAAAAFYCAAAAAA==';
  var q = new URLSearchParams(location.search), vue = document.getElementById('vue');
  function el(tag, attrs, text) { var n = document.createElement(tag); Object.keys(attrs || {}).forEach(function (k) { n.setAttribute(k, attrs[k]); }); if (text !== undefined) n.textContent = text; return n; }
  function uuid() { return 'xxxxxxxx-xxxx-4xxx-8xxx-xxxxxxxxxxxx'.replace(/x/g, function () { return Math.floor(Math.random() * 16).toString(16); }); }
  function projets() { try { return JSON.parse(localStorage.getItem('projets') || '[]'); } catch (e) { return []; } }
  var menuBtn = document.getElementById('menu-btn'), menu = document.getElementById('menu');
  menuBtn.addEventListener('click', function () { menu.hidden = !menu.hidden; menuBtn.setAttribute('aria-expanded', String(!menu.hidden)); });
  projets().forEach(function (p) { var li = el('li'); li.appendChild(el('a', { href: '?view=project&id=' + p.id }, p.nom)); document.getElementById('projets').appendChild(li); });
  function recents() { try { return JSON.parse(localStorage.getItem('recents') || '[]'); } catch (e) { return []; } }
  recents().forEach(function (c) { var li = el('li'); li.appendChild(el('a', { href: '?view=agent&id=' + c.id }, c.titre)); document.getElementById('recents').appendChild(li); });
  document.getElementById('nouveau-projet').addEventListener('click', function () { document.getElementById('dlg-projet').showModal(); });
  ['annuler-projet', 'fermer-projet'].forEach(function (i) { document.getElementById(i).addEventListener('click', function () { document.getElementById('dlg-projet').close(); }); });
  document.getElementById('prive').addEventListener('click', function () { /* confidentialité : laissée telle quelle par AxiorHub */ });
  document.getElementById('creer-projet').addEventListener('click', function () {
    var nom = document.getElementById('nom-projet').value.trim() || 'Projet', id = uuid(), l = projets();
    l.push({ id: id, nom: nom }); localStorage.setItem('projets', JSON.stringify(l));
    location.href = '?view=project&id=' + id;
  });
  var importes = [];
  document.getElementById('importer').addEventListener('click', function () { document.getElementById('fichiers').click(); });
  document.getElementById('fichiers').addEventListener('change', function (ev) {
    Array.prototype.forEach.call(ev.target.files, function (f) { importes.push(f.name); document.getElementById('importes').appendChild(el('li', {}, f.name)); });
    sessionStorage.setItem('importes', JSON.stringify(importes));
  });
  document.getElementById('fermer-pj').addEventListener('click', function () { document.getElementById('dlg-pj').close(); });

  function composeur(titre) {
    if (titre) vue.appendChild(el('h1', {}, titre));
    var zone = el('textarea', { 'aria-label': 'Posez votre question', rows: '4', maxlength: '40000' });
    var compteur = el('span', { 'aria-live': 'polite' }, '0/40000');
    zone.addEventListener('input', function () { compteur.textContent = zone.value.length + '/40000'; });
    var envoyer = el('button', { type: 'button' }, 'Envoyer'), pj = el('button', { type: 'button' }, 'Pièces jointes');
    var travailler = el('button', { type: 'button' }, 'Travailler dans…'), studio = el('button', { type: 'button' }, 'Prompt Studio');
    var biblio = el('button', { type: 'button' }, 'Bibliothèque de workflows'), dictee = el('button', { type: 'button' }, 'Démarrer l’enregistrement');
    pj.addEventListener('click', function () { document.getElementById('dlg-pj').showModal(); });
    envoyer.addEventListener('click', function () {
      var id = uuid();
      sessionStorage.setItem('conv:' + id, JSON.stringify({ q: zone.value, pieces: importes.slice(), projet: q.get('id') || '' }));
      location.href = '?view=agent&id=' + id;
    });
    [zone, compteur, envoyer, pj, travailler, studio, biblio, dictee].forEach(function (n) { vue.appendChild(n); });
    var cartes = el('section', { 'aria-label': 'Bibliothèque de workflows' });
    ['Analyse multi-documents', 'Comparaison de contrats', 'Courrier de mise en demeure', 'Chronologie de dossier'].forEach(function (t) { cartes.appendChild(el('button', { type: 'button' }, t)); });
    vue.appendChild(cartes);
  }

  function telecharger(nom) {
    // chaque document a son propre contenu (comme sur le vrai site) : le titre est écrit dans le commentaire de l'archive (.docx valide)
    var base = Uint8Array.from(atob(DOCX), function (c) { return c.charCodeAt(0); }), titre = new TextEncoder().encode(nom || '');
    var octets = new Uint8Array(base.length + titre.length); octets.set(base); octets.set(titre, base.length);
    octets[base.length - 2] = titre.length & 255; octets[base.length - 1] = titre.length >> 8;
    var a = el('a', { download: nom || 'Courrier de mise en demeure.docx' });
    a.href = URL.createObjectURL(new Blob([octets], { type: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document' }));
    document.body.appendChild(a); a.click(); a.remove();
  }
  var aTelecharger = 'Courrier de mise en demeure.docx';   // document choisi par la carte (fenêtre « Exporter le document »)
  document.getElementById('telecharger-docx').addEventListener('click', function () {
    telecharger(aTelecharger);
    document.getElementById('export-etat').textContent = 'Document téléchargé';
    document.body.setAttribute('data-export', JSON.stringify({ propre: document.getElementById('propre').checked, anonymiser: document.getElementById('anonymiser').checked }));
    setTimeout(function () { document.getElementById('dlg-export').close(); }, 300);   // la fenêtre se ferme après le téléchargement
  });

  function titreAuto(question) {   // titre généré par Ordalie (ex. « Prescription quinquennale civile »)
    if (/prescription/i.test(question)) return 'Prescription quinquennale civile';
    if (/mise en demeure/i.test(question)) return 'Courrier de mise en demeure';
    return 'Nouvelle conversation';
  }

  // Conversation (relevé du 29/11) : travail par étapes (« Annuler », « Tâche en cours », « n étapes » qui augmente) pendant
  // window.ORDALIE_DUREE ms ; pour une note, question d'Ordalie (bloc « En attente de votre réponse » avec « Répondre › » et « Aucune
  // réponse », puis panneau : titre, options à cocher avec titre et sous-titre, « Tapez votre réponse… », « Passer ») ; réponse finale :
  // étapes repliables (« Réflexion », « Répondue », « n étapes », titres et détails), rappel de la question-choix, paragraphes de la
  // réponse, cartes des documents (« DOC », titre, « Créé », « DOCX · 15,8 ko · projet », boutons à icône « Ouvrir dans l’éditeur » et
  // « Télécharger le document ») : DEUX documents pour une note. État gardé dans localStorage : une conversation rouverte (récupération)
  // reprend où elle en est.
  var DUREE = window.ORDALIE_DUREE || 1500;
  var QUESTION = { titre: 'Que souhaitez-vous obtenir ?', options: [
    { titre: 'Rédiger une note Word', detail: 'Précisez dans votre réponse le destinataire et le ton de la note.' },
    { titre: 'Reformuler la phrase', detail: 'Une version plus claire du paragraphe, sans document.' }] };
  function lireConv(id) { try { return JSON.parse(localStorage.getItem('conv:' + id) || 'null'); } catch (e) { return null; } }
  function garderConv(id, c) { localStorage.setItem('conv:' + id, JSON.stringify(c)); }

  function etapesDe(c) { return Math.max(1, Math.floor((Date.now() - c.debut) / 400)); }

  function rendreEchange(region, x, dernier) {
    region.appendChild(el('div', { role: 'group', 'aria-label': 'Message utilisateur: ' + x.q.slice(0, 80) }, x.q));
    var m = el('div', { role: 'group', 'aria-label': 'Message assistant' });
    var etapes = el('div', { 'aria-label': 'Étapes de recherche' });
    etapes.appendChild(el('button', { type: 'button', 'aria-expanded': 'false' }, 'Réflexion'));
    etapes.appendChild(el('span', {}, 'Répondue'));
    etapes.appendChild(el('button', { type: 'button', 'aria-expanded': 'true' }, (x.etapes || 2) + ' étapes'));
    var ol = el('ol');
    [['Vérification du délai légal', 'prescription cinq ans actions personnelles mobilières connaissance faits · 3 documents'],
     ['Lecture de l’article applicable', 'Article 2224 · 2008 06 19']].forEach(function (e) { var li = el('li'); li.appendChild(el('div', {}, e[0])); li.appendChild(el('div', {}, e[1])); ol.appendChild(li); });
    if (x.doc) { var li2 = el('li'); li2.appendChild(el('div', {}, 'Préparer la note Word')); ol.appendChild(li2); }
    etapes.appendChild(ol); m.appendChild(etapes);
    if (x.choix) {   // rappel de la question-choix (relevé)
      var rappel = el('div', { 'aria-label': 'Question posée' });
      rappel.appendChild(el('p', {}, QUESTION.titre)); rappel.appendChild(el('p', {}, x.choix)); m.appendChild(rappel);
    }
    var p = el('p', {}, 'Selon l’article 2224 du Code civil, les actions personnelles ou mobilières se prescrivent par cinq ans à compter du jour où le titulaire d’un droit a connu ou aurait dû connaître les faits lui permettant de l’exercer. ');
    p.appendChild(el('a', { href: 'https://ordalie.com/r/src:fr/normative/article/LEGIARTI000019017112/fra' }, 'Code civil, art. 2224'));
    if (window.ORDALIE_ECRAN) {   // 5.6.133 : rédaction à l'écran (titres, gras, listes, tableau), sans carte de document
      var c133 = el('div');
      c133.innerHTML = '<p>Voici le projet de contrat demandé.</p><h2>Contrat fictif d’entretien</h2><h3>Article 1. Objet</h3>' +
        '<p>Le prestataire <strong>s’engage</strong> à entretenir les locaux situés [adresse à compléter], deux fois par mois, selon le tableau ci-dessous, avec son propre matériel et sous sa seule responsabilité.</p>' +
        '<h3>Article 2. Obligations</h3><ol><li>Le prestataire est assuré.</li><li>Le client donne accès aux locaux :<ul><li>les lundis ;</li><li>les jeudis.</li></ul></li></ol>' +
        '<h3>Article 3. Prix</h3><table><tr><th>Prestation</th><th>Prix hors taxes</th></tr><tr><td>Entretien mensuel</td><td>1 240 €</td></tr></table><button type="button">Copier</button>' +
        '<p>Souhaitez-vous que j’ajoute une clause de révision du prix ?</p>';
      m.appendChild(c133); region.appendChild(m); return;
    }
    var objet = /Rédige une réponse au courriel suivant[\s\S]*?objet : ([^\n]+)/.exec(x.q || '');   // réponse à un courriel : propre à ce courriel
    if (!objet) {   // 5.6.135 : une réponse à un client qui énonce une règle sans texte lu est refusée (test_v56135_redacteurs) ; celle-ci reste factuelle
      m.appendChild(p);
      m.appendChild(el('p', {}, 'Le point de départ est apprécié concrètement : la connaissance effective des faits par le créancier, et non la seule date de l’acte.'));
    }
    if (objet) m.appendChild(el('p', {}, 'Proposition de réponse au sujet de « ' + objet[1].trim() + ' » : nous revenons vers vous dans les meilleurs délais avec les éléments demandés.'));
    if ((x.pieces || []).length) m.appendChild(el('p', {}, 'Pièces lues : ' + x.pieces.join(', ') + '.'));
    (x.documents || []).forEach(function (titre, i) {
      if (i === 0) { p.appendChild(document.createTextNode(' Document : ')); p.appendChild(el('a', { href: 'https://ordalie.com/r/ws:ordalie:' + x.doc }, titre)); }
      var carte = el('div', { role: 'group', 'aria-label': 'Document produit' });
      carte.appendChild(el('span', {}, 'DOC'));
      carte.appendChild(el('strong', {}, titre));
      carte.appendChild(el('span', {}, 'Créé'));
      carte.appendChild(el('span', {}, 'DOCX · 15,8 ko · ' + (x.projetNom || 'Projet Ordalie')));
      var editer = el('button', { type: 'button', 'aria-label': 'Ouvrir dans l’éditeur' }, '✎');
      var charger = el('button', { type: 'button', 'aria-label': 'Télécharger le document' }, '↓');
      editer.addEventListener('click', function () { location.href = '?view=doc&id=' + x.doc + '-' + i + '&assistant=' + q.get('id') + '&titre=' + encodeURIComponent(titre); });
      charger.addEventListener('click', function () { aTelecharger = titre + '.docx'; if (window.ORDALIE_TELECHARGEMENT === 'direct') telecharger(aTelecharger); else document.getElementById('dlg-export').showModal(); });
      carte.appendChild(editer); carte.appendChild(charger);
      m.appendChild(carte);
    });
    region.appendChild(m);
  }

  function conversation(id) {
    var c = lireConv(id);
    if (!c) {   // première ouverture après « Envoyer »
      var envoi = JSON.parse(sessionStorage.getItem('conv:' + id) || '{"q":""}');
      c = { historique: [], q: envoi.q, pieces: envoi.pieces || [], projet: envoi.projet || '', phase: 'travail', debut: Date.now(), choix: '' };
      garderConv(id, c);
    }
    var note = /\bnote\b/i.test(c.q) && !/mise en demeure/i.test(c.q);
    // progression dans le temps (aussi après une réouverture)
    if (c.phase === 'travail' && Date.now() - c.debut >= DUREE) {
      if (note && !c.choix && !(c.historique || []).length) {   // conversation qui continue : contexte connu, pas de question (2nd essai réel)
        c.phase = 'question'; c.etapesAvant = etapesDe(c); }
      else c.phase = 'fini';
      garderConv(id, c);
    }
    var titre = titreAuto(c.q), r = recents();
    if (!r.some(function (x) { return x.id === id; })) { r.unshift({ id: id, titre: titre }); localStorage.setItem('recents', JSON.stringify(r.slice(0, 20))); }
    var entete = el('header');
    entete.appendChild(el('h1', {}, titre));
    entete.appendChild(el('button', { type: 'button' }, 'Conversations récentes'));
    entete.appendChild(el('button', { type: 'button' }, 'Fermer l’agent'));
    vue.appendChild(entete);
    var region = el('section', { role: 'region', 'aria-label': 'Conversation' });
    vue.appendChild(region);
    (c.historique || []).forEach(function (x) { rendreEchange(region, x, false); });
    var projetNom = (projets().filter(function (x) { return x.id === c.projet; })[0] || {}).nom;
    if (c.phase === 'fini') {
      var docs = window.ORDALIE_ECRAN ? [] : /mise en demeure|word|r[ée]dig/i.test(c.q) || /note/i.test(c.choix) ? (note ? ['Note sur la prescription', 'Annexe – chronologie des faits'] : ['Courrier de mise en demeure']) : [];
      var x = { q: c.q, pieces: c.pieces, choix: c.choix, etapes: c.etapesFin || etapesDe(c), documents: docs, doc: docs.length ? (c.doc || (c.doc = uuid())) : '', projetNom: projetNom };
      if (!c.etapesFin) { c.etapesFin = x.etapes; garderConv(id, c); }
      rendreEchange(region, x, true);
      vue.appendChild(el('p', { role: 'status' }, 'Tâche prête'));
      vue.appendChild(el('button', { type: 'button' }, '1 Source'));
      var sources = el('section', { role: 'region', 'aria-label': 'Sources' }), ul = el('ul'), li = el('li');
      li.appendChild(el('a', { href: 'https://ordalie.com/r/src:fr/normative/article/LEGIARTI000019017112/fra' }, 'Code civil, art. 2224'));
      li.appendChild(el('span', {}, '\nEn vigueur'));
      ul.appendChild(li); sources.appendChild(ul); vue.appendChild(sources);
      if (docs.length) {
        var dz = el('section', { role: 'region', 'aria-label': 'Documents' });
        docs.forEach(function (t) { dz.appendChild(el('button', { type: 'button' }, t)); });
        vue.appendChild(dz);
      }
      ['Exporter', 'Tout exporter', 'Partager'].forEach(function (t) { vue.appendChild(el('button', { type: 'button' }, t)); });
      composeurSuite(id, c, x);
      return;
    }
    region.appendChild(el('div', { role: 'group', 'aria-label': 'Message utilisateur: ' + c.q.slice(0, 80) }, c.q));
    if (c.phase === 'question') {
      var m = el('div', { role: 'group', 'aria-label': 'Message assistant' });
      var bloc = el('div', { 'aria-label': 'En attente de votre réponse' });
      bloc.appendChild(el('p', {}, 'En attente de votre réponse'));
      var repondre = el('button', { type: 'button' }, 'Répondre ›');
      bloc.appendChild(repondre); bloc.appendChild(el('span', {}, 'Aucune réponse'));
      m.appendChild(bloc); region.appendChild(m);
      var panneau = el('section', { 'aria-label': 'Question d’Ordalie' }); panneau.hidden = true;
      panneau.appendChild(el('h3', {}, QUESTION.titre));
      function choisir(valeur) { c.choix = valeur; c.phase = 'travail'; c.debut = Date.now() - 0; garderConv(id, c); location.reload(); }
      QUESTION.options.forEach(function (o, i) {
        var lab = el('label'), rd = el('input', { type: 'radio', name: 'choix-ordalie', value: String(i) });
        lab.appendChild(rd); lab.appendChild(el('span', {}, o.titre)); lab.appendChild(document.createElement('br')); lab.appendChild(el('span', {}, o.detail));
        rd.addEventListener('change', function () { choisir(o.titre); });
        panneau.appendChild(lab);
      });
      var champ = el('textarea', { placeholder: 'Tapez votre réponse…', rows: '2' });
      champ.addEventListener('keydown', function (ev) { if (ev.key === 'Enter' && !ev.shiftKey && champ.value.trim()) { ev.preventDefault(); choisir(champ.value.trim()); } });
      var passer = el('button', { type: 'button' }, 'Passer'); passer.appendChild(el('kbd', {}, ' Échap'));
      passer.addEventListener('click', function () { choisir('Aucune réponse'); });
      panneau.appendChild(champ); panneau.appendChild(passer);
      vue.appendChild(panneau);
      repondre.addEventListener('click', function () { panneau.hidden = false; });
      return;
    }
    // travail en cours : « Annuler », « Tâche en cours », étapes qui augmentent
    var enCours = el('div', { role: 'group', 'aria-label': 'Travail en cours' });
    var compteur = el('button', { type: 'button' }, etapesDe(c) + ' étapes');
    enCours.appendChild(compteur); region.appendChild(enCours);
    var annuler = el('button', { type: 'button' }, 'Annuler'), etat = el('p', { role: 'status' }, 'Tâche en cours');
    vue.appendChild(annuler); vue.appendChild(etat);
    var minuteur = setInterval(function () {
      compteur.textContent = etapesDe(c) + ' étapes';
      if (Date.now() - c.debut >= DUREE) { clearInterval(minuteur); location.reload(); }
    }, 300);
  }

  function composeurSuite(id, c, x) {   // la conversation continue : nouvelle demande dans la même conversation
    var zone = el('textarea', { 'aria-label': 'Posez votre question', rows: '3', maxlength: '40000' });
    var envoyer = el('button', { type: 'button' }, 'Envoyer');
    envoyer.addEventListener('click', function () {
      c.historique = (c.historique || []).concat([x]);
      c.q = zone.value; c.phase = 'travail'; c.debut = Date.now(); c.choix = ''; c.etapesFin = 0; c.doc = ''; c.pieces = importes.slice();
      garderConv(id, c); location.reload();
    });
    vue.appendChild(zone); vue.appendChild(envoyer);
  }

  function documentVue() {
    vue.appendChild(el('h1', {}, q.get('titre') || 'Courrier de mise en demeure'));
    aTelecharger = (q.get('titre') || 'Courrier de mise en demeure') + '.docx';
    vue.appendChild(el('div', { role: 'textbox', 'aria-label': 'Éditeur du document', 'aria-multiline': 'true', contenteditable: 'true' }, 'Madame, Monsieur, …'));
    var fichier = el('button', { type: 'button', 'aria-haspopup': 'menu' }, 'Fichier'), menuDoc = el('div', { role: 'menu', 'aria-label': 'Fichier' });
    menuDoc.hidden = true;
    ['Copier vers…', 'Télécharger', 'Partager', 'Suivi', 'Créer le modèle', 'Appliquer un modèle…'].forEach(function (t) {
      var b = el('button', { type: 'button', role: 'menuitem' }, t); menuDoc.appendChild(b);
      if (t === 'Télécharger') b.addEventListener('click', function () { menuDoc.hidden = true; document.getElementById('dlg-export').showModal(); });
    });
    fichier.addEventListener('click', function () { menuDoc.hidden = !menuDoc.hidden; });
    vue.appendChild(fichier); vue.appendChild(menuDoc);
  }

  var v = q.get('view');
  if (v === 'agent') conversation(q.get('id'));
  else if (v === 'doc') documentVue();
  else if (v === 'project') { var p = projets().filter(function (x) { return x.id === q.get('id'); })[0]; composeur(p ? p.nom : 'Projet'); }
  else composeur('');
})();
