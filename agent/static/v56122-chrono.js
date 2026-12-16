/* Mesure volontaire hors réseau. Les intervalles sont exclusifs, y compris si l'on change d'application. */
(function () {
  'use strict';
  function mesure(horloge) {
    let debut = horloge(), mode = 'pause';
    const ms = {travail:0, relecture:0, attente:0, pause:0};
    function lire() {
      const t = horloge(), delta = Math.max(0, t - debut);
      ms[mode] += delta; debut = t;
      return {mode, actif:ms.travail + ms.relecture, relecture:ms.relecture, attente:ms.attente};
    }
    function passer(x) {
      if (!Object.prototype.hasOwnProperty.call(ms,x)) throw new Error('Mode inconnu');
      lire(); mode = x;
    }
    return {passer,lire};
  }
  if (typeof module !== 'undefined' && module.exports) { module.exports = mesure; return; }
  const cible = document.querySelector('[data-hv-chrono]');
  if (!cible) return;
  const minute = x => Math.round(x / 60) / 1000;
  let m = mesure(() => performance.now()), modifie = false, intervalle;
  function element(tag,t,zone=cible) {
    const n = document.createElement(tag); n.textContent = t; zone.append(n); return n;
  }
  function champ(texte, options, type) {
    const label = element('label', texte+' '); label.className = 'rp122-champ';
    const n = element(options ? 'select':'input','',label);
    if (options) options.forEach(([val,t]) => { element('option', t, n).value = val; });
    else { n.type='number'; n.min='0'; n.max='99999'; n.step=type || '1'; n.required = true; }
    n.addEventListener('change', () => {modifie=true;}); return n;
  }
  function btn(t, f) {
    const b = element('button',t); b.type='button'; b.className='ax-btn ghost'; b.addEventListener('click',f); return b;
  }
  element('p','Facultatif. Le mode choisi continue dans Word et dans les autres onglets. Mettez en pause pendant une interruption. Aucune saisie du dossier n’est suivie.');
  const cas = champ('Dossier fictif',[['A','A · Expertise'],['B','B · Contrat'],['C','C · Cession'],['R','R · Cas réservé']]);
  const etape = champ('Étape',[['1','1 · Production'],['2','2 · Nouvelle pièce']]);
  const outil = champ('Code aveugle',[['X','X'],['Y','Y']]);
  const etat = element('p','');
  const boutons = [['travail','Travail'],['relecture','Relecture et corrections'],['attente','Attente passive'],['pause','Pause']].map(([key,t]) =>
    [key,btn(t,()=>{m.passer(key); modifie=true; afficher();
      clearInterval(intervalle); if(key!=='pause') intervalle=setInterval(afficher,1000);})]);
  function afficher() {
    const s = m.lire();
    boutons.forEach(([key,b]) => {b.disabled = key===s.mode;});
    etat.textContent = 'Actif '+minute(s.actif).toFixed(2)+' min, dont relecture '+minute(s.relecture).toFixed(2)+
        ' min · Attente '+minute(s.attente).toFixed(2)+' min · '+boutons.find(([key])=>key===s.mode)[1].textContent;
  }
  afficher();
  element('p','À la fin, indiquez les erreurs relevées et les reprises après échec. Saisissez zéro uniquement si la valeur est connue.');
  const erreurs = champ('Erreurs de fond'), echecs = champ('Tentatives échouées'), cout = champ('Coût en euros',null,'0.0001');
  const issue = champ('Issue',[['','À préciser'],['valide','Exploitable'],['echec','Échec final']]);
  const msg = element('p',''); msg.setAttribute('role','status');
  btn('Arrêter et exporter',()=>{
    m.passer('pause'); clearInterval(intervalle); afficher();
    const s=m.lire();
    if([erreurs,echecs,cout].some(n=>!n.checkValidity()) || !issue.value || minute(s.actif)<0.01) {
      msg.textContent='Mesurez un temps actif et renseignez tous les résultats.'; return;
    }
    const r={format:'temps-hv-1', dossier:cas.value, etape:+etape.value, outil:outil.value,
      actif:minute(s.actif), relecture:minute(s.relecture), attente:minute(s.attente),
      erreurs:+erreurs.value, echecs:+echecs.value, cout:+cout.value, issue:issue.value};
    const url=URL.createObjectURL(new Blob([JSON.stringify(r,null,2)],{type:'application/json'}));
    const a=element('a',''); a.href=url; a.download=[r.dossier,r.etape,r.outil].join('-')+'.json'; a.click(); a.remove();
    setTimeout(()=>URL.revokeObjectURL(url),2000);
    modifie=false; msg.textContent='Vérifiez le téléchargement avant de recommencer. Importez le JSON dans la grille X/Y.';
  });
  btn('Nouvel essai',()=>{
    if(modifie && !confirm('Effacer la mesure non exportée ?')) return;
    clearInterval(intervalle); m=mesure(()=>performance.now()); [erreurs,echecs,cout,issue].forEach(n=>{n.value='';});
    afficher(); modifie=false; msg.textContent='';
  });
  window.addEventListener('beforeunload',e=>{if(modifie){e.preventDefault(); e.returnValue='';}});
})();
