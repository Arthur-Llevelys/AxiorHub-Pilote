/* AxiorHub 5.6.122 (lot MT5) — « prépare les statuts de… » dans le panneau de l'assistant : carte « Acte à préparer sur votre modèle ».
   Le service reconnaît la demande et le modèle VALIDÉ du cabinet pour ce type d'acte ; le formulaire du modèle s'affiche, prérempli à partir
   de la demande (valeurs retrouvées telles quelles dans la demande) ; « Produire le document » passe par la route existante des modèles Word
   (copie du modèle, zones remplies, document rouvert et contrôlé, déposé dans le dossier). Sans modèle : la demande part comme d'habitude. */
(function () {
  'use strict';
  if (window.axh56122mt) return;
  var meta = function (n) { return (document.querySelector('meta[name="' + n + '"]') || {}).content || ''; };
  var prefix = meta('axiorhub-prefix'), csrf = meta('axiorhub-csrf');
  // repérage grossier (le service décide) : un verbe de rédaction et un acte
  var INDICE = /(r[ée]dig|pr[ée]par|[ée]tabli|g[ée]n[ée]r|projet d|mod[èe]le d|draft|besoin d)[\s\S]*(statuts|pacte|cession|proc[èe]s|assembl[ée]e|d[ée]cisions?|capital|garantie|lettre d.intention|protocole|confidentialit|compte courant|bail|annonce|attestation|d[ée]claration|mise en demeure|ordre de mouvement)/i;

  function el(tag, attrs, children) {
    var node = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      if (k === 'text') node.textContent = attrs[k];
      else if (k === 'class') node.className = attrs[k];
      else if (attrs[k] !== null && attrs[k] !== undefined && attrs[k] !== false) node.setAttribute(k, attrs[k] === true ? '' : attrs[k]);
    });
    (children || []).forEach(function (c) { if (c) node.appendChild(typeof c === 'string' ? document.createTextNode(c) : c); });
    return node;
  }
  function poster(chemin, corps) {
    return fetch(prefix + '/api440/' + chemin, { method: 'POST', credentials: 'same-origin', cache: 'no-store',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }, body: JSON.stringify(corps) }).then(function (r) {
      return r.json().catch(function () { return { error: 'reponse_invalide', message: 'Réponse inattendue du serveur.' }; }).then(function (d) {
        if (r.status === 401) throw new Error('Votre session a expiré : reconnectez-vous.');
        if (d && d.error) { var x = new Error(d.message || 'Une erreur est survenue.'); x.code = d.error; throw x; }
        d.__status = r.status; return d;
      });
    });
  }
  function cle() {
    if (window.crypto && window.crypto.randomUUID) return window.crypto.randomUUID().replace(/-/g, '');
    var a = new Uint8Array(16); window.crypto.getRandomValues(a);
    return Array.prototype.map.call(a, function (x) { return ('0' + x.toString(16)).slice(-2); }).join('');
  }

  function installer() {
    var dock = document.querySelector('#ws-ai-dock');
    if (!dock) return;
    var question = dock.querySelector('#ws-ai-question'), matter = dock.querySelector('#ws-ai-matter');
    var history = dock.querySelector('#ws-ai-history'), status = dock.querySelector('#ws-ai-status'), general = dock.querySelector('#ws-ai-general');
    if (!question || !history) return;
    var passer = false, enCours = false, decline = '';
    function note(t) { if (status) status.textContent = t; }
    function relancer(bouton, texte) {
      // 5.6.122 : la demande part avec SON texte, même si l'avocat a déjà commencé à taper la suivante pendant la recherche du modèle
      // (l'envoi lit le champ au clic) ; la saisie en cours est rendue aussitôt après.
      var saisie = question.value, autre = saisie.trim() !== texte;
      decline = texte; passer = true;
      if (autre) question.value = texte;
      try { bouton.click(); } finally {
        passer = false;
        if (autre) { question.value = saisie; question.dispatchEvent(new Event('input', { bubbles: true })); }
      }
    }

    function champsDe(m) {
      return m.champs.map(function (c) {
        var zone = el('textarea', { name: 'champ:' + c.nom, rows: c.valeur && c.valeur.length > 60 ? '3' : '1', maxlength: '4000', 'data-mt122-champ': c.nom });
        zone.value = c.valeur || '';
        var marque = c.source ? el('span', { 'class': 'mt122-source', text: c.source === 'ia' ? 'rangé par l’IA depuis votre demande' : 'repris de votre demande' }) : null;
        return el('label', { 'class': 'mt122-champ' + (c.valeur ? ' mt122-rempli' : '') }, [el('span', { text: c.libelle }), marque, zone]);
      });
    }

    function carte(texte, v, bouton) {
      var c = { cle: cle(), modele: v.modeles[0] };
      var choixModele = null;
      if (v.modeles.length > 1) {
        choixModele = el('select', { name: 'modele' });
        v.modeles.forEach(function (m, i) { choixModele.appendChild(el('option', { value: String(i), text: m.nom + (m.droit ? ' (' + m.droit + ')' : '') })); });
      }
      var dossier = el('select', { name: 'dossier', required: true });
      dossier.appendChild(el('option', { value: '', text: 'Choisir le dossier…' }));
      if (matter) Array.prototype.forEach.call(matter.options, function (o) { if (o.value) dossier.appendChild(el('option', { value: o.value, text: o.textContent })); });
      if (v.dossier && !Array.prototype.some.call(dossier.options, function (o) { return o.value === v.dossier; })) dossier.appendChild(el('option', { value: v.dossier, text: v.dossier_libelle || v.dossier }));
      dossier.value = v.dossier || '';
      var titre = el('input', { type: 'text', name: 'titre', maxlength: '160', value: v.titre || '' });
      var champs = el('div', { 'class': 'mt122-champs', 'data-no-dictation': '' }, champsDe(c.modele));   // un micro par question encombrerait la carte
      var produire = el('button', { type: 'submit', 'class': 'ax-btn primary', 'data-mt122': 'produire', text: 'Produire le document' });
      var pasCa = el('button', { type: 'button', 'class': 'ax-btn ghost', 'data-mt122': 'envoyer', text: 'Rédiger sans ce modèle',
                                 title: 'Envoyer la demande à l’assistant comme d’habitude' });
      var etat = el('p', { 'class': 'mt122-etat', role: 'status', 'aria-live': 'polite', text: v.message || '' });
      if (choixModele) choixModele.addEventListener('change', function () {
        c.modele = v.modeles[parseInt(choixModele.value, 10) || 0];
        champs.replaceChildren.apply(champs, champsDe(c.modele));
      });
      // faits du dossier : insérés d'un clic dans la question active (jamais placés d'office)
      var actif = null;
      champs.addEventListener('focusin', function (ev) { if (ev.target && ev.target.matches('textarea[data-mt122-champ]')) actif = ev.target; });
      var faits = el('details', { 'class': 'mt122-faits', open: true }, [el('summary', { text: 'Faits du dossier : cliquez pour insérer dans la question choisie' })]);
      var listeFaits = el('div', { 'class': 'mt122-faits-liste' });
      faits.appendChild(listeFaits);
      function montrerFaits(liste) {
        listeFaits.replaceChildren();
        (liste || []).forEach(function (g) {
          var ligne = el('p', { 'class': 'mt122-fait-partie' }, [el('strong', { text: g.partie + ' : ' })]);
          g.elements.forEach(function (x) {
            var b = el('button', { type: 'button', 'class': 'mt122-fait', title: x.libelle, 'data-mt122-fait': x.type, text: x.valeur });
            b.addEventListener('click', function () {
              var cible = actif || Array.prototype.filter.call(champs.querySelectorAll('textarea[data-mt122-champ]'), function (t) { return !t.value.trim(); })[0];
              if (!cible) { etat.textContent = 'Cliquez d’abord dans la question à compléter.'; return; }
              cible.value = x.valeur; cible.focus(); actif = cible;
            });
            ligne.appendChild(b);
          });
          listeFaits.appendChild(ligne);
        });
        faits.hidden = !listeFaits.childNodes.length;
      }
      montrerFaits(v.faits);
      dossier.addEventListener('change', function () {
        poster('m56122/actes/faits', { dossier: dossier.value }).then(function (r) { montrerFaits(r.faits); }, function () { montrerFaits([]); });
      });
      var form = el('form', { 'class': 'mt122-form', novalidate: true }, [
        el('p', { 'class': 'mt122-modele' }, [el('strong', { text: 'Votre modèle : ' }), choixModele || c.modele.nom]),
        el('div', { 'class': 'mt122-ligne' }, [el('label', {}, ['Dossier', dossier]), el('label', {}, ['Titre du document', titre])]),
        faits,
        el('details', { 'class': 'mt122-formulaire', open: true }, [el('summary', { text: 'Formulaire du modèle (' + c.modele.champs.length + ' question(s))' }), champs]),
        el('div', { 'class': 'mt122-actions' }, [produire, pasCa]), etat]);
      var court = texte.length > 160 ? texte.slice(0, 157) + '…' : texte;
      c.carte = el('article', { 'class': 'ws-ai-turn mt122-carte', 'data-mt122-etat': 'proposition', 'aria-label': 'Acte à préparer sur votre modèle' }, [
        el('p', { 'class': 'ws-ai-turn-me mt122-question', title: texte }, [el('span', { 'class': 'mt122-badge', text: v.type_libelle || 'Acte' }), ' ' + court]),
        form]);
      pasCa.addEventListener('click', function () {
        c.carte.remove();
        question.value = texte; question.dispatchEvent(new Event('input', { bubbles: true }));
        relancer(bouton, texte);
      });
      form.addEventListener('submit', function (ev) {
        ev.preventDefault();
        if (c.envoi) return;
        if (!dossier.value) { etat.textContent = 'Choisissez le dossier où déposer le document.'; dossier.focus(); return; }
        var valeurs = {}, vides = 0;
        Array.prototype.forEach.call(champs.querySelectorAll('textarea[data-mt122-champ]'), function (t) {
          valeurs[t.getAttribute('data-mt122-champ')] = t.value; if (!t.value.trim()) vides += 1;
        });
        c.envoi = true; produire.disabled = true; pasCa.disabled = true;
        etat.textContent = 'Production et contrôle du document…';
        poster('m56109/modeles/' + encodeURIComponent(c.modele.id) + '/produire', { dossier: dossier.value, titre: titre.value.trim(), valeurs: valeurs, cle: c.cle }).then(function (r) {
          c.envoi = false; pasCa.disabled = false;
          if (!r.pret) { produire.disabled = false; etat.textContent = (r.etat_label || 'Document non prêt.') + (r.message ? ' ' + r.message : ''); return; }
          c.carte.setAttribute('data-mt122-etat', 'produit');
          etat.replaceChildren(el('strong', { text: '✓ ' + (r.etat_label || 'Document prêt') + '. ' }),
            vides ? vides + ' question(s) laissée(s) vide(s) : à compléter dans le document. ' : '');
          if (r.href) etat.appendChild(el('a', { 'class': 'ax-btn ghost', href: r.href, text: 'Ouvrir le document' }));
          note('Document produit sur votre modèle.');
        }).catch(function (e) {
          c.envoi = false; produire.disabled = false; pasCa.disabled = false;
          etat.textContent = e.message;     // saisie conservée ; même clé au prochain essai (une réponse perdue relit la même production)
        });
      });
      history.prepend(c.carte);
      while (history.children.length > 30) history.lastChild.remove();
      c.carte.scrollIntoView({ block: 'nearest' });
      return c;
    }

    function intercepter(ev) {
      var bouton = ev.target && ev.target.closest && ev.target.closest('#ws-ai-send, #ws-ai-rapide');
      if (!bouton || passer || !dock.contains(bouton)) return;
      var texte = (question.value || '').trim();
      if (texte.length < 8 || texte === decline || !INDICE.test(texte)) return;
      ev.preventDefault(); ev.stopImmediatePropagation(); ev.stopPropagation();
      if (enCours) return;
      enCours = true;
      var estGeneral = !!general && general.getAttribute('aria-pressed') === 'true';
      note('Recherche de votre modèle…');
      poster('m56122/actes/proposer', { texte: texte, dossier: estGeneral || !matter ? '' : (matter.value || '') }).then(function (v) {
        enCours = false;
        if (!v.acte) { note(''); relancer(bouton, texte); return; }
        if (question.value.trim() === texte) { question.value = ''; question.dispatchEvent(new Event('input', { bubbles: true })); }
        carte(texte, v, bouton);
        note('Acte prêt à remplir sur votre modèle : complétez le formulaire puis cliquez sur « Produire le document ».');
      }).catch(function () { enCours = false; note(''); relancer(bouton, texte); });
    }
    window.addEventListener('click', intercepter, true);
    window.axh56122mt = { intercepter: intercepter };
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', installer); else installer();
})();
