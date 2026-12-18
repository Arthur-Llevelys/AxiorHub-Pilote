/* AxiorHub 5.6.113 (lot 9) — page « Réunions ».
   - Enregistrer : micro (getUserMedia), et le son de l'onglet en option (getDisplayMedia, si le navigateur le permet), mélangés ; un
     enregistreur par segment de 60 s, chaque segment décodé puis converti en WAV 16 kHz mono (même conversion que la dictée du poste),
     envoyé aussitôt (rang, début). Notes horodatées pendant l'enregistrement. « Terminer » : le serveur vérifie que tous les morceaux sont
     là (sinon la page renvoie ceux qui manquent), puis transcrit en tâche de fond.
   - Importer : fichier audio décodé et rééchantillonné dans le navigateur, découpé en morceaux de 60 s, envoyés l'un après l'autre.
   - Suivi : avancement de la transcription, compte rendu proposé à corriger, Valider, Ranger dans le dossier, Supprimer l'audio, Supprimer.
   Rien n'est gardé dans le navigateur après l'envoi ; textes insérés par textContent uniquement ; chaque écriture porte une clé et la révision. */
(function () {
  'use strict';
  var racine = document.querySelector('[data-r113]');
  if (!racine) return;
  var meta = function (n) { var m = document.querySelector('meta[name="' + n + '"]'); return m ? m.content : ''; };
  var prefix = meta('axiorhub-prefix') || '', csrf = meta('axiorhub-csrf') || '';
  var API = prefix + '/api440/m56113/reunions/';
  var TAUX = 16000, SEGMENT_MS = window.axh113SegmentMs || 60000, MORCEAU = TAUX * 60;
  var statut = racine.querySelector('[data-r113-statut]'), listeEl = racine.querySelector('[data-r113-liste]'), detailEl = racine.querySelector('[data-r113-detail]');
  var courant = null, minuterie = 0, enCours = null;

  function el(tag, texte, cls) { var n = document.createElement(tag); if (texte !== undefined && texte !== null) n.textContent = texte; if (cls) n.className = cls; return n; }
  function bouton(texte, cls) { var b = el('button', texte, cls || 'ax-btn'); b.type = 'button'; return b; }
  function dire(t) { statut.textContent = t || ''; }
  function cle() { var a = new Uint8Array(12); crypto.getRandomValues(a); return 'r113-' + Array.prototype.map.call(a, function (x) { return ('0' + x.toString(16)).slice(-2); }).join(''); }
  function lire(chemin) {
    return fetch(chemin.indexOf('/') === 0 ? chemin : API + chemin, { credentials: 'same-origin', headers: { Accept: 'application/json' } })
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (d) { if (!r.ok) throw erreur(d); return d; }); });
  }
  function erreur(d) { var e = new Error(d.message || 'Demande refusée.'); e.code = d.error; e.manquants = d.manquants || []; return e; }
  function poster(route, corps) {
    corps.cle = corps.cle || cle();
    return fetch(API + route, { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }, body: JSON.stringify(corps) })
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (d) { if (!r.ok) throw erreur(d); return d; }); });
  }
  function heure(ms) { var s = Math.floor(ms / 1000); return (s >= 3600 ? Math.floor(s / 3600) + ':' : '') + ('0' + Math.floor(s / 60) % 60).slice(-2) + ':' + ('0' + s % 60).slice(-2); }

  /* ------------------------------------------------------------------ audio → WAV 16 kHz mono */
  function enWav(echantillons) {
    var n = echantillons.length, tampon = new ArrayBuffer(44 + n * 2), v = new DataView(tampon);
    function texte(pos, s) { for (var i = 0; i < s.length; i++) v.setUint8(pos + i, s.charCodeAt(i)); }
    texte(0, 'RIFF'); v.setUint32(4, 36 + n * 2, true); texte(8, 'WAVE'); texte(12, 'fmt ');
    v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true); v.setUint32(24, TAUX, true);
    v.setUint32(28, TAUX * 2, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true); texte(36, 'data'); v.setUint32(40, n * 2, true);
    for (var i = 0; i < n; i++) { var x = Math.max(-1, Math.min(1, echantillons[i])); v.setInt16(44 + i * 2, x < 0 ? x * 0x8000 : x * 0x7FFF, true); }
    return new Uint8Array(tampon);
  }
  function base64(octets) { var s = '', pas = 0x8000; for (var i = 0; i < octets.length; i += pas) s += String.fromCharCode.apply(null, octets.subarray(i, i + pas)); return btoa(s); }
  function decoder(tampon) {
    var Hors = window.OfflineAudioContext || window.webkitOfflineAudioContext;
    if (!Hors) return Promise.reject(new Error('Ce navigateur ne sait pas convertir l’audio.'));
    return new Promise(function (ok, ko) { var p = new Hors(1, 1, TAUX).decodeAudioData(tampon, ok, ko); if (p && p.then) p.then(ok, ko); }).then(function (son) {
      var ctx = new Hors(1, Math.max(1, Math.ceil(son.duration * TAUX)), TAUX), src = ctx.createBufferSource();
      src.buffer = son; src.connect(ctx.destination); src.start(0);
      return ctx.startRendering();
    }).then(function (rendu) { return rendu.getChannelData(0); });
  }
  function envoyerMorceau(id, rang, debut, echantillons) {
    return poster('morceau', { id: id, rang: rang, debut_ms: Math.round(debut), donnees: base64(enWav(echantillons)) });
  }

  /* ------------------------------------------------------------------ nouvelle réunion */
  function nouvelle() {
    var zone = racine.querySelector('[data-r113-nouvelle]');
    var f = el('form', null, 'r113-form'); f.noValidate = true;
    var lt = el('label', 'Titre de la réunion'), titre = el('input'); titre.required = true; titre.maxLength = 120; titre.name = 'titre'; lt.append(titre);
    var ld = el('label', 'Dossier (facultatif)'), q = el('input'); q.type = 'search'; q.placeholder = 'Rechercher : client, référence…'; q.setAttribute('data-no-dictation', ''); ld.append(q);
    var choix = el('select'); choix.setAttribute('aria-label', 'Dossier de la réunion'); choix.append(new Option('Sans dossier', ''));
    var source = el('fieldset', null, 'r113-sources'); source.append(el('legend', 'Origine du son'));
    [['micro', 'Micro'], ['onglet', 'Micro et son d’un onglet (visioconférence), si le navigateur le permet'], ['fichier', 'Importer un fichier audio']].forEach(function (s, i) {
      var l = el('label', null, 'r113-case'), r = el('input'); r.type = 'radio'; r.name = 'r113-source'; r.value = s[0]; r.checked = i === 0; l.append(r, el('span', ' ' + s[1])); source.append(l);
    });
    var fichier = el('input'); fichier.type = 'file'; fichier.accept = 'audio/*,.mp3,.m4a,.wav,.ogg,.webm,.opus'; fichier.hidden = true; fichier.setAttribute('aria-label', 'Fichier audio de la réunion');
    // 5.6.113 (RGPD) : information des participants, obligatoire avant d'enregistrer ou d'importer (refusée aussi par le serveur sans elle)
    var li = el('label', null, 'r113-case r113-informes'), informes = el('input'); informes.type = 'checkbox'; informes.name = 'informes'; informes.required = true;
    li.append(informes, el('span', ' Les participants ont été informés de l’enregistrement (et de sa transcription)'));
    var rappel = el('p', 'Rappel : enregistrer une conversation privée à l’insu d’une personne peut constituer l’infraction de l’article 226-1 du Code pénal.', 'r113-rappel');
    var go = bouton('Enregistrer'); go.type = 'submit'; go.setAttribute('data-r113-commencer', ''); go.disabled = true;
    informes.addEventListener('change', function () { go.disabled = !informes.checked; });
    f.append(lt, ld, choix, source, fichier, li, rappel, go);
    zone.append(f);
    var preset = racine.getAttribute('data-r113-dossier');
    function charger() {
      lire(prefix + '/api440/m57/dossiers?' + new URLSearchParams({ q: q.value, limite: 20 }).toString()).then(function (r) {
        var garde = choix.value || preset; choix.textContent = ''; choix.append(new Option('Sans dossier', ''));
        (r.dossiers || []).forEach(function (d) { choix.append(new Option(d.titre + ' — ' + d.reference, d.id, false, d.id === garde)); });
        preset = '';
      }).catch(function () { /* recherche facultative */ });
    }
    var t = 0; q.addEventListener('input', function () { clearTimeout(t); t = setTimeout(charger, 250); }); charger();
    source.addEventListener('change', function () { var v = f.querySelector('input[name=r113-source]:checked').value; fichier.hidden = v !== 'fichier'; go.textContent = v === 'fichier' ? 'Importer et transcrire' : 'Enregistrer'; });
    f.addEventListener('submit', function (ev) {
      ev.preventDefault();
      var src = f.querySelector('input[name=r113-source]:checked').value;
      if (!titre.value.trim()) { dire('Donnez un titre à la réunion.'); titre.focus(); return; }
      if (src === 'fichier' && !(fichier.files && fichier.files[0])) { dire('Choisissez un fichier audio.'); fichier.focus(); return; }
      if (!informes.checked) { dire('Cochez d’abord : les participants ont été informés de l’enregistrement.'); informes.focus(); return; }
      go.disabled = true;
      poster('creer', { titre: titre.value.trim(), dossier: choix.value, source: src, informes: true }).then(function (r) {
        titre.value = ''; informes.checked = false;
        return src === 'fichier' ? importer(r.id, fichier.files[0]) : enregistrer(r.id, src === 'onglet');
      }).catch(function (e) { dire(e.message); }).then(function () { go.disabled = !informes.checked; rafraichirListe(); });
    });
  }

  /* ------------------------------------------------------------------ importer un fichier */
  function importer(id, f) {
    dire('Lecture du fichier…');
    return f.arrayBuffer().then(decoder).then(function (pcm) {
      var n = Math.max(1, Math.ceil(pcm.length / MORCEAU)), i = 0;
      function suivant() {
        if (i >= n) return null;
        var rang = i++;
        dire('Envoi du morceau ' + (rang + 1) + ' sur ' + n + '…');
        return envoyerMorceau(id, rang, rang * 60000, pcm.subarray(rang * MORCEAU, Math.min(pcm.length, (rang + 1) * MORCEAU))).then(suivant);
      }
      return suivant().then(function () { return lire('reunion?id=' + id); }).then(function (d) {
        return poster('terminer', { id: id, morceaux: n, revision: d.reunion.revision });
      });
    }).then(function () { dire('Fichier envoyé : la transcription se fait sur le serveur.'); ouvrir(id); });
  }

  /* ------------------------------------------------------------------ enregistrer */
  function enregistrer(id, avecOnglet) {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia || !window.MediaRecorder) { dire('Enregistrement impossible dans ce navigateur : importez un fichier audio.'); return Promise.resolve(); }
    var flux = [], ctx = null;
    return navigator.mediaDevices.getUserMedia({ audio: true }).then(function (micro) {
      flux.push(micro);
      if (!avecOnglet || !navigator.mediaDevices.getDisplayMedia) return micro;
      return navigator.mediaDevices.getDisplayMedia({ audio: true, video: true }).then(function (ecran) {
        flux.push(ecran);
        if (!ecran.getAudioTracks().length) { dire('Le navigateur n’a pas donné le son de l’onglet : seul le micro est enregistré.'); return micro; }
        ctx = new (window.AudioContext || window.webkitAudioContext)();
        var dest = ctx.createMediaStreamDestination();
        ctx.createMediaStreamSource(micro).connect(dest); ctx.createMediaStreamSource(new MediaStream(ecran.getAudioTracks())).connect(dest);
        return dest.stream;
      }, function () { dire('Son de l’onglet refusé : seul le micro est enregistré.'); return micro; });
    }).then(function (son) {
      var debut = performance.now(), rang = 0, arret = false, envois = [], panneau = panneauEnregistrement(id, debut), dernier = null;
      // PCM gardé par rang jusqu'à la fin acceptée : un morceau en échec (ou signalé manquant par le serveur) est renvoyé au nouvel essai ;
      // un segment vide ou illisible (dernier segment très court) n'est pas compté.
      var pcmParRang = {}, echecs = {};
      var fini = new Promise(function (ok) { dernier = ok; });
      enCours = { id: id, debut: debut, stop: null };
      function envoyerRang(r) {
        var m = pcmParRang[r];
        return envoyerMorceau(id, r, m.depart, m.pcm).catch(function () { return envoyerMorceau(id, r, m.depart, m.pcm); })   // même rang : aucun doublon
          .then(function () { delete echecs[r]; panneau.recu(r); }, function (e) { echecs[r] = true; panneau.echec(e); throw e; });
      }
      function segment() {
        var morceaux = [], rec = new MediaRecorder(son), monRang = rang++, depart = performance.now() - debut;
        rec.ondataavailable = function (ev) { if (ev.data && ev.data.size) morceaux.push(ev.data); };
        rec.onstop = function () {
          var blob = new Blob(morceaux, { type: rec.mimeType || 'audio/webm' });
          envois.push((blob.size ? blob.arrayBuffer().then(decoder) : Promise.reject(new Error('vide'))).then(function (pcm) {
            if (!pcm || pcm.length < TAUX / 10) return null;                       // moins de 0,1 s : segment vide, non compté
            pcmParRang[monRang] = { pcm: pcm, depart: depart };
            return envoyerRang(monRang);
          }, function () { return null; }));                                          // segment illisible (souvent le dernier, trop court) : non compté
          if (!arret) segment(); else dernier();
        };
        rec.start();
        setTimeout(function () { if (rec.state !== 'inactive') rec.stop(); }, SEGMENT_MS);
        enCours.rec = rec;
      }
      function rangs() { return Object.keys(pcmParRang).map(Number).sort(function (a, b) { return a - b; }); }
      function finaliser(essai) {
        var renvois = Object.keys(echecs).map(Number).map(function (r) { return envoyerRang(r).catch(function () { return null; }); });
        return Promise.allSettled(renvois).then(function () { return lire('reunion?id=' + id); })
          .then(function (d) { return poster('terminer', { id: id, rangs: rangs(), revision: d.reunion.revision }); })
          .catch(function (e) {
            if (e.code === 'morceaux_manquants' && !essai && e.manquants.length) {     // le serveur nomme les rangs absents : renvoyés, puis un nouvel essai
              e.manquants.forEach(function (r) { if (pcmParRang[r]) echecs[r] = true; });
              return finaliser(true);
            }
            throw e;
          });
      }
      segment();
      return new Promise(function (termine) {
        var fermes = false;
        enCours.stop = function () {
          arret = true; if (enCours.rec && enCours.rec.state !== 'inactive') enCours.rec.stop(); else dernier();
          fini.then(function () { return Promise.allSettled(envois); }).then(function () {
            if (!fermes) { fermes = true; flux.forEach(function (s) { s.getTracks().forEach(function (t) { t.stop(); }); }); if (ctx) ctx.close(); }
            return finaliser(false);
          }).then(function () { dire('Enregistrement terminé : la transcription se fait sur le serveur.'); enCours = null; panneau.fermer(); ouvrir(id); termine(); },
                  function (e) { dire(e.message); panneau.reessayer(); termine(); });   // « Terminer » réessaie : rangs en échec ou manquants renvoyés depuis la mémoire
        };
      });
    }).catch(function (e) { flux.forEach(function (s) { s.getTracks().forEach(function (t) { t.stop(); }); }); dire('Micro indisponible : ' + (e.message || e.name || '') + '.'); });
  }
  function panneauEnregistrement(id, debut) {
    detailEl.textContent = '';
    var p = el('section', null, 'r113-enregistrement'); p.setAttribute('aria-label', 'Enregistrement en cours');
    var temps = el('p', '00:00', 'r113-temps'); temps.setAttribute('role', 'timer');
    var recus = el('p', 'Morceaux envoyés : 0', 'r113-recus'); recus.setAttribute('aria-live', 'polite');
    var nl = el('label', 'Note (horodatée)'), note = el('textarea'); note.rows = 2; note.maxLength = 2000; nl.append(note);
    var noter = bouton('Noter', 'ax-btn ghost'), fin = bouton('Terminer'), notes = el('ul', null, 'r113-notes');
    p.append(el('p', '● Enregistrement en cours', 'r113-rec'), temps, recus, nl, noter, notes, fin);
    detailEl.append(p);
    var n = 0; clearInterval(minuterie); minuterie = setInterval(function () { temps.textContent = heure(performance.now() - debut); }, 500);
    noter.addEventListener('click', function () {
      var t = Math.round(performance.now() - debut), x = note.value.trim(); if (!x) return;
      poster('note', { id: id, t_ms: t, texte: x }).then(function () { notes.append(el('li', '[' + heure(t) + '] ' + x)); note.value = ''; note.focus(); }).catch(function (e) { dire(e.message); });
    });
    fin.addEventListener('click', function () { fin.disabled = true; clearInterval(minuterie); if (enCours && enCours.stop) enCours.stop(); });
    return { recu: function () { n++; recus.textContent = 'Morceaux envoyés : ' + n; }, echec: function (e) { dire(e.message); },
             fermer: function () { clearInterval(minuterie); }, reessayer: function () { fin.disabled = false; } };
  }

  /* ------------------------------------------------------------------ liste et détail */
  function rafraichirListe() {
    return lire('liste').then(function (d) {
      listeEl.textContent = '';
      (d.reunions || []).forEach(function (r) {
        var li = el('li', null, 'r113-ligne'), b = el('button', null, 'r113-lien'); b.type = 'button';
        b.append(el('span', r.titre, 'r113-titre'), el('span', r.dossier + ' · ' + r.etat_libelle + (r.etat === 'transcription' ? ' (' + r.avancement + ' %)' : ''), 'r113-meta'));
        b.addEventListener('click', function () { ouvrir(r.id); });
        li.append(b); listeEl.append(li);
      });
      if (!listeEl.children.length) listeEl.append(el('li', 'Aucune réunion pour le moment.', 'r113-vide'));
      if (d.quota_octets) listeEl.append(el('li', 'Audio gardé : ' + Math.round(d.usage_octets / 1e6) + ' Mo sur ' + Math.round(d.quota_octets / 1e9) + ' Go', 'r113-meta r113-quota-usage'));
    }).catch(function (e) { dire(e.message); });
  }
  function lignes(t) { return t.split('\n').map(function (x) { return x.trim(); }).filter(Boolean); }
  function zoneTexte(libelle, valeur, rows) { var l = el('label', libelle), t = el('textarea'); t.rows = rows || 3; t.value = valeur || ''; l.append(t); return [l, t]; }
  function ouvrir(id) {
    clearTimeout(courant && courant.suivi);
    return lire('reunion?id=' + id).then(function (d) {
      var r = d.reunion; courant = { id: id, r: r };
      detailEl.textContent = '';
      var s = el('section', null, 'r113-fiche'); s.setAttribute('aria-labelledby', 'r113-fiche-t');
      var h = el('h2', r.titre); h.id = 'r113-fiche-t';
      s.append(h, el('p', r.dossier + ' · ' + r.etat_libelle + ' · durée ' + heure(r.duree_ms), 'r113-meta'));
      if (r.etat === 'transcription' || r.etat === 'resume') {
        var pr = el('progress'); pr.max = 100; pr.value = r.etat === 'resume' ? 100 : r.avancement; pr.setAttribute('aria-label', 'Avancement de la transcription');
        s.append(pr, el('p', r.etat === 'resume' ? 'Transcription terminée ; compte rendu en préparation par le modèle local.' : 'Transcription : ' + r.transcrits + ' morceau(x) sur ' + r.morceaux + '.', 'r113-avancement'));
      }
      if (r.etat === 'abandonnee') {
        var ab = el('p', 'Aucun son reçu depuis 7 jours : cette réunion est abandonnée. Son audio est gardé jusqu’à « Supprimer l’audio ».'
          + ' Transcrivez ce qui a été reçu, ou supprimez la réunion.', 'r113-alerte'); ab.setAttribute('role', 'alert'); s.append(ab);
        if (r.audio_present && (r.recus || []).length) {
          var tr = bouton('Transcrire ce qui a été reçu'); tr.addEventListener('click', function () { action('terminer', { revision: r.revision, rangs: r.recus }, 'Transcription demandée.'); });
          s.append(tr);
        }
      }
      if (r.erreur) {
        var a = el('p', r.erreur, 'r113-alerte'); a.setAttribute('role', 'alert'); s.append(a);
        if (r.etat === 'transcription' || r.etat === 'resume' || r.etat === 'a_relire') {
          var rep = bouton('Reprendre', 'ax-btn ghost'); rep.addEventListener('click', function () { action('reprendre', { revision: r.revision }, 'Reprise demandée.'); }); s.append(rep);
        }
      }
      var cr = r.compte_rendu || r.proposition;
      if (cr && (r.etat === 'a_relire' || r.etat === 'valide' || r.etat === 'range')) {
        var bloc = el('section', null, 'r113-cr'); bloc.setAttribute('aria-label', 'Compte rendu');
        bloc.append(el('h3', r.etat === 'a_relire' ? 'Compte rendu proposé — à relire et corriger' : 'Compte rendu'),
          el('p', 'Proposé par le modèle local d’après la transcription et vos notes. Les échéances ne sont pas inscrites à l’agenda.', 'r113-note'));
        var resume = zoneTexte('Résumé', cr.resume, 6), dec = zoneTexte('Décisions (une par ligne)', (cr.decisions || []).join('\n'), 3),
            act = zoneTexte('Actions (une par ligne : action | qui | AAAA-MM-JJ)', (cr.actions || []).map(function (x) { return [x.texte, x.qui, x.echeance].join(' | '); }).join('\n'), 3),
            ech = zoneTexte('Échéances évoquées (une par ligne : AAAA-MM-JJ | objet)', (cr.echeances || []).map(function (x) { return x.date + ' | ' + x.objet; }).join('\n'), 3);
        bloc.append(resume[0], dec[0], act[0], ech[0]);
        if (r.etat !== 'range') {
          var val = bouton('Valider le compte rendu');
          val.addEventListener('click', function () {
            action('valider', { revision: r.revision, compte_rendu: { resume: resume[1].value, decisions: lignes(dec[1].value),
              actions: lignes(act[1].value).map(function (x) { var p = x.split('|'); return { texte: (p[0] || '').trim(), qui: (p[1] || '').trim(), echeance: (p[2] || '').trim() }; }),
              echeances: lignes(ech[1].value).map(function (x) { var p = x.split('|'); return { date: (p[0] || '').trim(), objet: p.slice(1).join('|').trim() }; }) } }, 'Compte rendu validé.');
          });
          var regen = bouton('Proposer un nouveau compte rendu', 'ax-btn ghost');
          regen.addEventListener('click', function () { action('generer', { revision: r.revision }, 'Nouveau compte rendu demandé au modèle local.'); });
          bloc.append(val, regen);
        }
        if (r.etat === 'valide') {
          var ranger = bouton('Ranger dans le dossier'); ranger.setAttribute('data-r113-ranger', '');
          if (!r.matter) { ranger.disabled = true; bloc.append(el('p', 'Rattachez la réunion à un dossier pour la ranger.', 'r113-note')); }
          ranger.addEventListener('click', function () { action('ranger', { revision: r.revision }, 'Compte rendu rangé dans le dossier.'); });
          bloc.append(ranger);
        }
        if (r.chemin && r.etat === 'range') bloc.append(el('p', 'Document : ' + r.chemin, 'r113-chemin'));
        s.append(bloc);
      }
      if ((r.notes || []).length) {
        var ul = el('ul', null, 'r113-notes'); r.notes.forEach(function (n) { ul.append(el('li', '[' + heure(n.t_ms) + '] ' + n.texte)); });
        s.append(el('h3', 'Notes prises pendant la réunion'), ul);
      }
      if ((r.transcription || []).length) {
        var det = el('details', null, 'r113-transcription'); det.append(el('summary', 'Transcription automatique (à vérifier)'));
        r.transcription.forEach(function (x) { det.append(el('p', '[' + heure(x.debut_ms) + '] ' + x.texte)); });
        s.append(det);
      }
      if ((r.intervenants || []).length) {   /* 5.6.124 (lot 6) : intervenants identifiés par Speakr, renommables ; noms gardés avec la réunion */
        var iv = el('section', null, 'r113-intervenants'); iv.setAttribute('aria-labelledby', 'r124-iv-t');
        var ivt = el('h3', 'Intervenants identifiés'); ivt.id = 'r124-iv-t';
        iv.append(ivt, el('p', 'Donnez un nom à chaque intervenant (laissez vide pour garder « Intervenant n »). La transcription et le document rangé reprennent ces noms.', 'r113-note'));
        var champs = {};
        r.intervenants.forEach(function (x) {
          var l = el('label', x.defaut + ' (' + x.prises + ' prise(s) de parole)'), t = el('input'); t.type = 'text'; t.maxLength = 80;
          t.value = x.nom === x.defaut ? '' : x.nom; t.placeholder = x.defaut; l.append(t); champs[x.etiquette] = t; iv.append(l);
        });
        var ren = bouton('Enregistrer les noms', 'ax-btn ghost');
        ren.addEventListener('click', function () {
          var noms = {}; Object.keys(champs).forEach(function (k) { noms[k] = champs[k].value.trim(); });
          action('intervenants', { revision: r.revision, noms: noms }, 'Noms des intervenants enregistrés.');
        });
        iv.append(ren); s.append(iv);
      }
      var fin = el('div', null, 'r113-actions');
      if (r.audio_present && ['enregistrement', 'transcription'].indexOf(r.etat) < 0) {
        var sa = bouton('Supprimer l’audio', 'ax-btn ghost');
        sa.addEventListener('click', function () { if (window.confirm('Supprimer l’audio de cette réunion ? La transcription, les notes et le compte rendu restent.')) action('supprimer-audio', { revision: r.revision }, 'Audio supprimé.'); });
        fin.append(sa);
      } else if (!r.audio_present) { fin.append(el('p', 'Audio supprimé.', 'r113-note')); }
      var sup = bouton('Supprimer la réunion', 'ax-btn ghost');
      sup.addEventListener('click', function () {
        if (!window.confirm('Supprimer cette réunion (audio, transcription, notes) ? Un compte rendu déjà rangé reste dans le dossier.')) return;
        poster('supprimer', { id: id, revision: r.revision, confirmation: 'supprimer_la_reunion' }).then(function () { detailEl.textContent = ''; dire('Réunion supprimée.'); rafraichirListe(); })
          .catch(function (e) { dire(e.message); });
      });
      fin.append(sup); s.append(fin);
      detailEl.append(s);
      if (r.etat === 'transcription' || r.etat === 'resume') courant.suivi = setTimeout(function () { if (courant && courant.id === id) ouvrir(id); }, 3000);
    }).catch(function (e) { dire(e.message); });
  }
  function action(route, corps, message) {
    corps.id = courant.id;
    return poster(route, corps).then(function () { dire(message); return ouvrir(courant.id); }).then(rafraichirListe)
      .catch(function (e) { dire(e.message + (e.code === 'conflit_de_revision' ? ' (Rechargez la réunion.)' : '')); });
  }

  nouvelle();
  rafraichirListe();
  var demande = new URLSearchParams(location.search).get('id');
  if (demande) ouvrir(demande);
})();
