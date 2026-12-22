// Exécute le gestionnaire livré avec un éditeur et une traduction différée simulés.
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const src = fs.readFileSync('agent/static/v56121-redaction.js','utf8');
const debut = src.indexOf("if (trBtn) trBtn.addEventListener('click'");
const fin = src.indexOf("b.rediger.addEventListener('click'", debut);
assert.ok(debut >= 0 && fin > debut);
function montage() {
    const bouton = () => ({addEventListener(n, f) {this[n] = f;}});
    let texte = 'Prix 500 €', reponse;
    const c = {trBtn:bouton(), trChoix:{value:'es'}, st:{gen:1, dossier:'DOS-A'}, trPanneau:{hidden:true},
      texteActuel:()=>texte, dire:()=>{}, toast:()=>{}, el:bouton, boutons:()=>{},
      T:{traduire:()=>new Promise(resolve=>{reponse=resolve;}), montrer:(p,d,a)=>{p.hidden=false; c.inserer=a[0];}},
      cont:{cloneNode:()=>texte}, editor:{contains:()=>true}, vider:()=>{texte='';}, ecrire:v=>{texte=v;},
      fournir:async()=>{reponse({traduction:'Precio 500 €',libelle:'Espagnol'});await new Promise(setImmediate);}};
    new Function(...Object.keys(c),src.slice(debut,fin))(...Object.values(c));
    c.trBtn.click();
    return c;
}
test('correction pendant la traduction',async()=>{
    const c=montage();c.ecrire('Prix 900 €');await c.fournir();
    assert.equal(c.trPanneau.hidden,true);
});
test('correction avant insertion',async()=>{
    const c=montage();await c.fournir();c.ecrire('Prix 900 €');c.inserer.click();
    assert.equal(c.texteActuel(),'Prix 900 €');
});
test('nouvelle génération du même texte',async()=>{
    const c=montage();await c.fournir();c.st.gen++;c.inserer.click();
    assert.equal(c.texteActuel(),'Prix 500 €');
});
test('insertion toujours valable et réversible',async()=>{
    const c=montage();await c.fournir();c.inserer.click();
    assert.equal(c.texteActuel(),'Precio 500 €');assert.equal(c.st.precedent,'Prix 500 €');
});
