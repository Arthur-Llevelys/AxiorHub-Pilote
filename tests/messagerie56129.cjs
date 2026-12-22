// 5.6.129 (lot B, étape 4) : compte joint à chaque appel de la messagerie par v56129-messagerie.js (page simulée, aucun réseau).
// Lancé par tests/test_v56129_interface.py : node tests/messagerie56129.cjs <racine du dépôt>
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const racine = process.argv[2] || '.';
const src = fs.readFileSync(path.join(racine, 'agent', 'static', 'v56129-messagerie.js'), 'utf8');
const appels = [];
const ecouteurs = {};
const document = {
  readyState: 'complete', querySelector: () => null, getElementById: () => null,
  addEventListener: (n, f) => { ecouteurs[n] = f; }, createElement: () => ({ style: { setProperty() {} }, setAttribute() {}, appendChild() {} }),
};
const window = { fetch: (url) => { appels.push(url); return Promise.resolve({ ok: false }); }, localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
                 location: { pathname: '/courriels' } };
vm.runInNewContext(src, { window, document, setTimeout, CustomEvent: function () {} });
const C = window.axh56129;
const H = 'u@imap.test', A = 'admin@exemple-cabinet.test@imap.exemple-cabinet.test', B = 'second@exemple-cabinet.test@imap.exemple-cabinet.test';
const dernier = (url, corps) => { window.fetch('/p/api440/' + url, corps === undefined ? undefined : { method: 'POST', body: JSON.stringify(corps) }); return appels[appels.length - 1]; };
const compte = (url) => (url.match(/[?&]compte=([^&]*)/) || [, null])[1];

// Un seul compte : rien n'est ajouté (comportement de la 5.6.128).
C.comptes = [{ id: H, libelle: 'Cabinet', historique: true, actif: true, defaut: true }];
assert.equal(compte(dernier('m5625/boite/liste?page=1')), null);

// Trois comptes, tous affichés : boîte unifiée.
C.comptes.push({ id: A, libelle: 'Administration', historique: false, actif: true, defaut: false },
               { id: B, libelle: 'Second', historique: false, actif: true, defaut: false });
assert.equal(compte(dernier('m5625/boite/liste?page=1')), '*');
assert.equal(decodeURIComponent(compte(dernier('m5625/boite/liste?page=1&dossier=Sent'))), H);        // autre dossier : compte par défaut
assert.equal(decodeURIComponent(compte(dernier('m56106/boite/dossiers'))), H);
assert.equal(compte(dernier('m56106/boite/actions', { action: 'lu', items: [{ uid: '1' }] })), '*');  // refusé par le serveur (compte par compte)

// Courriel ouvert depuis un compte ajouté : ses appels emportent CE compte, y compris hors de la messagerie s'ils désignent le courriel.
C.courant = A;
assert.equal(decodeURIComponent(compte(dernier('m5625/boite/courriel?uid=1'))), A);
assert.equal(decodeURIComponent(compte(dernier('m5628/action', { action: 'trash', uid: '1' }))), A);
assert.equal(decodeURIComponent(compte(dernier('m56106/lecteur/resume', { uid: '1' }))), A);   // le serveur refuse lisiblement
assert.equal(compte(dernier('m567/matters')), null);                                              // appel sans courriel : inchangé
// Courriel du compte du cabinet : les fonctions hors messagerie ne reçoivent rien.
C.courant = H;
assert.equal(compte(dernier('m56106/lecteur/resume', { uid: '1' })), null);

// Certains comptes : la liste les désigne ; un seul : la liste habituelle de ce compte.
C.courant = ''; C.selection = [H, B];
assert.equal(decodeURIComponent(compte(dernier('m5625/boite/liste?page=1'))), H + ',' + B);
C.selection = [B];
assert.equal(decodeURIComponent(compte(dernier('m5625/boite/liste?page=1'))), B);
assert.equal(decodeURIComponent(compte(dernier('m5628/modele?mode=nouveau'))), B);

// Un compte déjà désigné (rédaction attachée à son compte) n'est jamais remplacé.
assert.equal(compte(dernier('m5628/brouillon?compte=', { mode: 'nouveau' })), '');
assert.equal(appels[appels.length - 1].match(/compte=/g).length, 1);

// Plein écran selon les réglages : nouveau message et réponses séparément.
let clics = 0;
const formulaire = (mode) => ({ getAttribute: () => mode, classList: { contains: () => false }, querySelector: () => ({ click: () => { clics += 1; } }) });
C.prefs = { new_fullscreen: true, reply_fullscreen: false };
ecouteurs['axh:redaction-ouverte']({ detail: { form: formulaire('nouveau') } });
ecouteurs['axh:redaction-ouverte']({ detail: { form: formulaire('repondre') } });
setTimeout(() => {
  assert.equal(clics, 1);
  C.prefs = { new_fullscreen: false, reply_fullscreen: true };
  ecouteurs['axh:redaction-ouverte']({ detail: { form: formulaire('transferer') } });
  ecouteurs['axh:redaction-ouverte']({ detail: { form: formulaire('reprise') } });   // brouillon rouvert : sa présentation ne change pas
  setTimeout(() => { assert.equal(clics, 2); console.log('ok'); }, 5);
}, 5);
