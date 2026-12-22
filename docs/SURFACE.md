# Surface d'AxiorHub Pilote : le cœur et les modules (5.6.129, lot RC)

## Le cœur

Six fonctions font le travail quotidien du cabinet ; elles sont toujours dans le menu, chacune avec ses parcours navigateur
(`scripts/parcours_*.py`, joués à chaque essai GitHub) et ses mesures de qualité (essais automatiques `tests/`) :

| Fonction | Pages | Contrôle |
|----------|-------|----------|
| Courriels | Courriels, À relire | `tests/test_v56129_surface.py` vérifie qu'au moins un parcours et un essai exercent chaque page |
| Dossiers | Dossiers, Fichiers | idem |
| Pièces | Fichiers, Livrables | idem |
| Échéances | Échéances, Planning | idem (le relevé des délais est aussi joué par le parcours P108g) |
| Rédaction | Documents, Production, Projets | idem ; qualité de rédaction de l'IA locale : [BANC-PUBLIC.md](BANC-PUBLIC.md) |
| Recherche | Recherche, Recherche juridique | idem |

## Les modules

Tout le reste du registre des fonctions, avec sa maturité (stable, à l'essai, expérimental) : [MATURITE.md](MATURITE.md) et
Paramètres › Démarrer › Fonctions du cabinet.

**Décision de l'avocat du 22 décembre 2026** : la décision du 17 décembre (5.6.123) est gardée — les fonctions expérimentales restent
activées par défaut, y compris pour un cabinet neuf. Une installation existante garde exactement son menu.

## Fonctions peu utilisées ou fragiles : une proposition, jamais un retrait

Paramètres › Démarrer affiche « Fonctions peu utilisées ou fragiles : proposition » : les fonctions non ouvertes depuis 60 jours
(compteur d'usage local, s'il est actif ; ni compte ni contenu enregistrés) et celles classées « expérimental », avec une suggestion.
Le cœur n'y figure jamais. **Rien n'est retiré sans le geste de l'administrateur** : décocher une fonction dans « Fonctions du cabinet »
l'enlève du menu, et elle reste accessible par son adresse.
