# Mesure de la réactivité — AxiorHub Pilote 5.6.119 (lot A, A2 : mode léger du navigateur supervisé)

Même principe que la 5.6.118 : les chiffres valent pour la machine, la page fictive et les réglages décrits ici ; ce ne sont pas des
promesses pour un site réel.

## Ce qui est chronométré

Le temps d'ouverture d'une page par le navigateur supervisé jusqu'à l'étape **« réseau au calme »** (``Tab.aller(url, 'calme')`` : page
chargée, puis aucune requête en cours pendant 500 ms), avec et sans **mode léger** (images, polices et vidéos refusées avant envoi par la
barrière réseau).

## Protocole

- Page locale fictive ``/illustree`` de ``tests/profils_simule/pages56119.py`` : un texte fictif (KERVILAC) et 20 illustrations, chacune
  servie avec 150 ms de délai (``ServeurPages.delai_media = 0.15``), sur 127.0.0.1 ; aucun service réel.
- Navigateur du poste sans fenêtre (``cdp5673.Browser(headless=True)``), barrière posée (``barriere_reseau56118.Barriere``), politique de
  mission avec l'origine locale inscrite ; « avec » : origine de la page dans ``Politique.leger`` ; « sans » : aucune.
- Six ouvertures par cas (adresse rendue unique à chaque fois, page vierge entre deux), la première écartée (démarrage) ; médiane des cinq
  suivantes. Le serveur relève les médias demandés.

## Résultats (poste de développement Windows 11, Edge, 2026-12-07)

| Cas | Durées (s) | Médiane | Médias demandés au site |
|---|---|---|---|
| Sans mode léger | 1,19 · 1,17 · 1,19 · 1,17 · 1,17 | **1,17 s** | 20 par ouverture |
| Mode léger | 0,56 · 0,56 · 0,59 · 0,56 · 0,58 | **0,56 s** | 0 |

Les 500 ms de calme exigés sont compris dans les deux cas : le chargement lui-même passe d'environ 0,67 s à environ 0,06 s sur cette page.
En mode léger, aucune image n'a atteint le serveur (refus AVANT envoi, comptés dans la synthèse de la mission, jamais une alerte).

## Limites

- Une page réelle dépend du réseau et du site : le gain varie avec le nombre et le poids des médias.
- Le mode léger n'est jamais actif pendant une connexion, une demande d'accord ou la main de la personne (la page s'affiche alors
  complètement).
- À refaire sur le poste du cabinet, sur un site réel profilé « léger », avant de qualifier un profil.
