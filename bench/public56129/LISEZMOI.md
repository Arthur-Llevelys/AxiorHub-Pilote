# Banc public 5.6.129

Cas fictifs, références, grille de notation et outil de rédaction locale pour mesurer les modèles d'IA locaux d'AxiorHub Pilote.

- `redaction/` : 18 cas de rédaction (jeu de réglage et jeu de vérification), références, grille, textes cités relus, manifeste.
- `rediger_local.py` : fait rédiger les cas par un modèle local (Ollama ou moteur compatible OpenAI, adresse locale seulement).

Méthode, commandes et tableau des résultats : [docs/BANC-PUBLIC.md](../../docs/BANC-PUBLIC.md). Notation :
`python -m agent.redaction_banc56129 --help`.
