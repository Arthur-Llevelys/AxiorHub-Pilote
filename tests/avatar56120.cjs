/* 5.6.120 (lot AV) : phrase d'accueil de la carte de l'avatar d'Aujourd'hui, avec le vrai v56120-avatar.js chargé sous Node (aucun navigateur).
 * Vérifie : « Bonjour » de 5 h à 18 h et « Bonsoir » le soir et la nuit, dans le fuseau du compte (jamais celui de la machine) ; prénom de la
 * personne inséré seulement s'il est réglé ; question finale. Le comportement de la carte (clic, témoin, « + ») est vérifié par le parcours P120a.
 * node tests/avatar56120.cjs
 */
const path = require('node:path');
const assert = require('node:assert');
const f = require(path.join(__dirname, '..', 'agent', 'static', 'v56120-avatar.js'));

const MOTS = { bonjour: 'Bonjour', bonsoir: 'Bonsoir', question: 'sur quel dossier ou quelle question voulez-vous travailler ?' };
const r = {};

[[0, true], [4, true], [5, false], [11, false], [12, false], [17, false], [18, true], [23, true]].forEach(([h, s]) => assert.strictEqual(f.soir(h), s, 'seuil ' + h));
r.seuils = true;

assert.strictEqual(f.phraseAccueil(MOTS, 'Claire', 9), 'Bonjour Claire, sur quel dossier ou quelle question voulez-vous travailler ?');
assert.strictEqual(f.phraseAccueil(MOTS, '', 20), 'Bonsoir, sur quel dossier ou quelle question voulez-vous travailler ?');
assert.strictEqual(f.phraseAccueil(MOTS, '   ', 3), 'Bonsoir, sur quel dossier ou quelle question voulez-vous travailler ?');
r.prenom_facultatif = true;

/* Même instant, deux fuseaux : l'heure lue est celle du compte. 12 h UTC = 21 h à Tokyo (Bonsoir) et 7 h à New York en hiver ou 8 h en été (Bonjour). */
const jour = new Date();
const midiUtc = new Date(Date.UTC(jour.getUTCFullYear(), jour.getUTCMonth(), jour.getUTCDate(), 12, 0));
assert.strictEqual(f.heure('Asia/Tokyo', midiUtc), 21);
assert.ok([7, 8].includes(f.heure('America/New_York', midiUtc)));
assert.match(f.phraseAccueil(MOTS, '', f.heure('Asia/Tokyo', midiUtc)), /^Bonsoir, /);
assert.match(f.phraseAccueil(MOTS, '', f.heure('America/New_York', midiUtc)), /^Bonjour, /);
r.fuseau_du_compte = true;

/* Fuseau inconnu : l'heure de la machine, jamais une erreur. */
assert.strictEqual(f.heure('Zone/Inconnue', midiUtc), midiUtc.getHours());
r.fuseau_inconnu_sans_erreur = true;

process.stdout.write(JSON.stringify(r, null, 1) + '\n');
