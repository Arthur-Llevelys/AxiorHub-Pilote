/* AxiorHub 5.6.121 (lot CO) — collaboration interne : champs de la demande selon la nature, sélection d'un passage à commenter.
   Aucun HTML venu du serveur n'est injecté : textContent seulement. Les envois passent par le contrat commun m5-form (v500.js). */
(function () {
  'use strict';
  function $$(s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); }

  /* Demande de validation : « Un document du dossier » ou « Un texte » */
  $$('form[data-co121-demander]').forEach(function (form) {
    function majNature() {
      var choisi = (form.querySelector('input[name="nature"]:checked') || {}).value || 'document';
      $$('[data-co121-pour]', form).forEach(function (bloc) { bloc.hidden = bloc.getAttribute('data-co121-pour') !== choisi; });
    }
    $$('input[name="nature"]', form).forEach(function (r) { r.addEventListener('change', majNature); });
    majNature();
  });

  /* Passage sélectionné dans la version exacte : position (début, fin) relative au texte affiché, citation recopiée dans le formulaire */
  function decalage(pre, conteneur, offset) {
    var r = document.createRange();
    r.selectNodeContents(pre);
    try { r.setEnd(conteneur, offset); } catch (e) { return -1; }
    return r.toString().length;
  }
  function choisir(pre) {
    var sel = window.getSelection();
    if (!sel || sel.rangeCount === 0 || sel.isCollapsed) return;
    var rg = sel.getRangeAt(0);
    if (!pre.contains(rg.startContainer) || !pre.contains(rg.endContainer)) return;
    var debut = decalage(pre, rg.startContainer, rg.startOffset), fin = decalage(pre, rg.endContainer, rg.endOffset);
    var texte = pre.textContent || '';
    if (debut < 0 || fin <= debut) return;
    while (debut < fin && /\s/.test(texte.charAt(debut))) debut += 1;     // espaces de bord retirés : la citation est le passage exact
    while (fin > debut && /\s/.test(texte.charAt(fin - 1))) fin -= 1;
    if (fin <= debut) return;
    var form = document.querySelector('form[data-co121-commenter="' + pre.getAttribute('data-co121-demande') + '"]');
    if (!form) return;
    form.querySelector('input[name="debut"]').value = String(debut);
    form.querySelector('input[name="fin"]').value = String(fin);
    var citation = texte.slice(debut, fin);
    form.querySelector('[data-co121-citation-champ]').value = citation;
    var vue = form.querySelector('[data-co121-citation]');
    if (vue) { vue.textContent = '« ' + citation + ' »'; vue.hidden = false; }
    var plie = form.closest('details');
    if (plie) plie.open = true;
  }
  $$('pre[data-co121-texte]').forEach(function (pre) {
    pre.addEventListener('mouseup', function () { choisir(pre); });
    pre.addEventListener('keyup', function (ev) { if (ev.shiftKey) choisir(pre); });
  });
  /* Citation recopiée à la main : la position n'est plus connue, le serveur la relit comme une citation libre */
  $$('[data-co121-citation-champ]').forEach(function (champ) {
    champ.addEventListener('input', function () {
      var form = champ.form;
      form.querySelector('input[name="debut"]').value = '-1';
      form.querySelector('input[name="fin"]').value = '-1';
    });
  });
})();
