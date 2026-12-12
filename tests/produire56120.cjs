/* 5.6.120 (lot PR) : fonctions pures de v56120-produire.js, chargé tel quel sous Node (aucun navigateur, aucun réseau).
 * Vérifie : recherche des cartes sans accents ; « Retiens … » lu selon le type de la carte (montant, date, choix, oui/non, texte) ; « oui » ;
 * contexte d'écran sans réponse secrète ni valeur sensible ; ligne « Je vois » ; conditions des questions converties ; demande de mission
 * composée des seules réponses données. Le comportement à l'écran (cartes, volet, voix) est vérifié par le parcours P120r.
 * node tests/produire56120.cjs
 */
const path = require('node:path');
const assert = require('node:assert');
const f = require(path.join(__dirname, '..', 'agent', 'static', 'v56120-produire.js'));
const r = {};

assert.ok(f.correspond('cession fonds commerce compromis', 'cession'));
assert.ok(f.correspond('requete ordonnance juge une requete', 'Requête'));
assert.ok(!f.correspond('bail commercial loyer', 'cession'));
assert.ok(f.correspond('cgv conditions generales vente', ''));
r.recherche = true;

assert.strictEqual(f.normaliserMontant('120 000 euros'), '120000');
assert.strictEqual(f.normaliserMontant('120.000 €'), '120000');
assert.strictEqual(f.normaliserMontant('120000,5'), '120000.50');
assert.strictEqual(f.normaliserMontant('120 000,75 €'), '120000.75');
assert.strictEqual(f.normaliserMontant('120 mille euros'), '120000');
assert.strictEqual(f.normaliserMontant('beaucoup'), '');
assert.strictEqual(f.normaliserDate('12/03/2027'), '2027-03-12');
assert.strictEqual(f.normaliserDate('le 1er mars 2027'), '2027-03-01');
assert.strictEqual(f.normaliserDate('12 août 2027'), '2027-08-12');
assert.strictEqual(f.normaliserDate('31/02/2027'), '');
r.normalisation = true;

const prix = { id: 'prix', libelle: 'Prix de cession', type: 'montant', devise: 'EUR' };
assert.deepStrictEqual(f.analyserRetiens('Retiens 120 000 euros', prix), { valeur: '120000', affichage: '120 000,00 €' });
assert.deepStrictEqual(f.analyserRetiens('retiens 120000,5 €.', prix), { valeur: '120000.50', affichage: '120 000,50 €' });
assert.deepStrictEqual(f.analyserRetiens('Retiens trois sous', prix), { erreur: true });
assert.strictEqual(f.analyserRetiens('Quel est le prix ?', prix), null);                 // une question part à l'assistant
const date = { id: 'date_acte', libelle: 'Date', type: 'date' };
assert.strictEqual(f.analyserRetiens('Mets le 12 mars 2027', date).valeur, '2027-03-12');
const juridiction = { id: 'juridiction', libelle: 'Devant quelle juridiction ?', type: 'choix', options: ['Tribunal judiciaire', 'Tribunal de commerce', 'À déterminer'] };
assert.strictEqual(f.analyserRetiens('retiens tribunal de commerce', juridiction).valeur, 'Tribunal de commerce');
assert.deepStrictEqual(f.analyserRetiens('retiens la cour de cassation', juridiction), { erreur: true });
const oui = { id: 'pi', libelle: 'Clause', type: 'booleen' };
assert.strictEqual(f.analyserRetiens('Retiens oui', oui).valeur, true);
assert.strictEqual(f.analyserRetiens('Retiens non', oui).valeur, false);
const texte = { id: 'ville', libelle: 'Lieu', type: 'texte' };
assert.strictEqual(f.analyserRetiens('Retiens : Rennes', texte).valeur, 'Rennes');
assert.ok(f.estOui('Oui.') && f.estOui('oui merci') && f.estOui('je confirme') && !f.estOui('oui mais non') && !f.estOui('non'));
r.retiens = true;

const etat = {
  document: 'Compromis de cession de fonds', dossier: { id: 'DOS-001', libelle: 'DURAND c/ MARTIN' }, index: 3,
  cartes: [
    { id: 'cedant', libelle: 'Cédant', type: 'partie', valeur: 'KERVILAC SAS', statut: 'confirme' },
    { id: 'code_acces', libelle: 'Code d’accès du portail', type: 'texte', valeur: 'zorval-1234', statut: 'confirme' },
    { id: 'rib', libelle: 'Coordonnées bancaires', type: 'texte', valeur: 'FR76 3000 6000 0112 3456 7890 189', statut: 'confirme' },
    { id: 'prix', libelle: 'Prix de cession', aide: 'Prix total, hors stock.', type: 'montant', devise: 'EUR', valeur: null, statut: '',
      propositions: [{ valeur: '120000.00', affichage: '120 000,00 €', titre: 'compromis.pdf' }] },
    { id: 'ville', libelle: 'Lieu', type: 'texte', valeur: null, statut: 'inconnu' },
  ],
};
const ctx = f.contexteEcran(etat);
assert.strictEqual(ctx.numero, 4);
assert.strictEqual(ctx.total, 5);
assert.strictEqual(ctx.question.libelle, 'Prix de cession');
assert.strictEqual(ctx.question.propositions[0].source, 'compromis.pdf');
const vu = JSON.stringify(ctx);
assert.ok(vu.includes('KERVILAC SAS'));
assert.ok(!vu.includes('zorval-1234'), 'réponse d’un champ secret transmise');
assert.ok(!vu.includes('FR76'), 'IBAN transmis');
assert.strictEqual(ctx.reponses.length, 1);
assert.strictEqual(f.ligneJeVois(ctx), 'Je vois : Compromis de cession de fonds — question 4 sur 5 : prix de cession');
etat.index = 1;
assert.strictEqual(f.contexteEcran(etat).question, undefined);                        // la carte d'un champ secret n'est pas décrite
etat.index = 5;
assert.strictEqual(f.ligneJeVois(f.contexteEcran(etat)), 'Je vois : Compromis de cession de fonds — récapitulatif');
r.contexte_ecran = true;

const cond = { champ: 'position', egal: 'En défense' };
assert.strictEqual(f.evaluer(cond, {}, {}), null);
assert.strictEqual(f.evaluer(cond, { position: 'En défense' }, {}), true);
assert.strictEqual(f.evaluer(cond, { position: 'En demande' }, {}), false);
assert.strictEqual(f.evaluer({ champ: 'x', present: true }, {}, { x: 'inconnu' }), false);
r.conditions = true;

const codes = { juridiction: { 'Tribunal judiciaire': 'tj' }, voie: { 'Au fond': 'fond' }, representation: { 'Par avocat': 'avocat' } };
const m = f.composerMission('assignation', {
  demandeur: { statut: 'confirme', valeur: 'DURAND' }, adverse: { statut: 'confirme', valeur: 'MARTIN' }, juridiction: { statut: 'confirme', valeur: 'Tribunal judiciaire' },
  voie: { statut: 'confirme', valeur: 'Au fond' }, representation: { statut: 'inconnu' }, objet: { statut: 'confirme', valeur: 'Loyers impayés du bail fictif' },
  montant: { statut: 'confirme', valeur: '12000.50' } }, codes);
assert.strictEqual(m.parcours, 'assignation');
assert.strictEqual(m.juridiction, 'tj');
assert.strictEqual(m.voie, 'fond');
assert.strictEqual(m.representation, undefined);                                       // « Je ne sais pas » : rien d'inventé
assert.strictEqual(m.montant_cents, 1200050);
assert.ok(m.instruction.startsWith('Prépare une assignation (au fond) devant le tribunal judiciaire pour DURAND contre MARTIN : Loyers impayés du bail fictif.'));
r.mission = true;

process.stdout.write(JSON.stringify(r) + '\n');
