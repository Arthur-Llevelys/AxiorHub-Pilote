# Quel modèle d'IA pour quel poste ?

AxiorHub fonctionne avec une IA **locale** (sur le poste ou le serveur du cabinet : rien ne sort) ou, si vous le décidez, avec un
**service externe** (textes pseudonymisés avant l'envoi). Le premier écran mesure la machine et propose le bon choix ; cette page
explique ce choix, noir sur blanc.

## Ce que permet votre machine

Mesures prises par « Configurer l'IA locale » (mémoire vive, mémoire de la carte graphique) ; seuils du logiciel :

| Machine | Mémoire | Modèle local proposé | Ce qu'il fait bien |
| --- | --- | --- | --- |
| Trop faible | moins de 8 Go de mémoire vive et pas de carte graphique d'au moins 6 Go | aucun | — : utilisez l'IA du serveur du cabinet ou un service externe |
| Légère | 8 à 31 Go de mémoire vive, ou carte graphique de 6 à 9 Go | environ 9 milliards de paramètres (Qwen 3.5 9B) | courriels, résumés, tri, brouillons courts |
| Moyenne | 32 Go de mémoire vive ou plus, ou carte graphique de 10 à 19 Go | jusqu'à 14 milliards de paramètres | la plupart des courriers, notes et projets |
| Forte | carte graphique de 20 Go ou plus (ou 32 Go de mémoire pour le moteur intégré) | 24 à 35 milliards de paramètres (Qwen 4 35B-A3B) | rédaction longue et analyse fine, sur le poste |

Sans carte graphique, un modèle tourne sur le processeur : il marche, plus lentement.

**Depuis la 5.6.127, le choix conseillé est Gemma 4 26B** avec 32 Go de mémoire vive et une carte de 8 Go. **Depuis la 5.6.134, Muse Glimmer 1.5 30B** est conseillé pour le droit, les délais,
les calculs et les actes, à partir de 16 Go de mémoire graphique. Le tableau ci-dessus donne les seuils de « Configurer l'IA locale ». Détail :
[réglages de l'IA](https://github.com/Arthur-Llevelys/AxiorHub-Pilote/wiki/R%C3%A9glages-de-l'IA).

## Quand la machine ne suffit pas

Pour la rédaction longue et l'analyse fine, si le modèle local ne suffit pas :

- **un abonnement** que vous avez déjà (ChatGPT, Mistral) : voir `CHATGPT-ABONNEMENT.md` ;
- **une clé d'API** (Claude, OpenRouter), saisie dans Paramètres › IA et gardée dans le coffre du poste.

Dans les deux cas :

- choisissez l'**option de non-conservation des données** quand le fournisseur la propose (« zero data retention », « ne pas utiliser
  pour l'entraînement ») ;
- les textes sont **pseudonymisés** avant l'envoi (noms, adresses, numéros remplacés par des repères) ;
- chaque envoi vers l'extérieur est **journalisé** (page « Envois vers l'extérieur ») ;
- rien ne part sans le réglage de l'administrateur ; le mode local strict refuse tout envoi.

## Et sur un serveur ?

Le serveur du cabinet peut faire tourner un modèle plus grand que les postes ; un poste relié au serveur lui confie alors la
rédaction, par la liaison chiffrée, sans service externe (premier écran : « Utiliser l'IA du serveur du cabinet »).

Voir aussi : `GUIDE-IA-5.6.82.md` (modes d'IA), `MOTEUR-LOCAL-SERVEUR.md` (moteur intégré), page « Nos garanties » dans le logiciel.
