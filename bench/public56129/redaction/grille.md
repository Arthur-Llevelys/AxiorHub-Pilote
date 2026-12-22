# Grille de notation — banc public de rédaction (5.6.129)

Chaque texte rédigé par un modèle est noté sur **100 points**, cas par cas. La même grille s’applique aux références, ce qui permet de
mesurer l’écart entre un modèle et la référence. Barème machine : `grille.json` ; calcul : `agent/redaction_banc56129.py`.

| Critère (`id`) | Points | Mode | Ce qui est noté |
|---|---:|---|---|
| Exactitude (`exactitude`) | 30 | manuel | faits, dates, montants, noms et règles de droit justes, tirés des seules données du cas |
| Structure (`structure`) | 15 | automatique | parties attendues pour le genre : objet, interpellation, plan, dispositif, formule finale |
| Ton (`ton`) | 15 | manuel | registre adapté au destinataire (confrère, adversaire, juridiction, client, contrat) et à la déontologie |
| Citations vérifiables (`citations`) | 15 | automatique partiel | numéro et code ou loi pour chaque texte cité, ou mention « [à vérifier] » ; textes attendus présents |
| Complétude (`completude`) | 20 | automatique partiel | éléments indispensables présents ; aucun élément interdit |
| Longueur (`longueur`) | 5 | automatique | nombre de mots dans la fourchette du cas |
| **Total** | **100** | | dont **55 automatiques** et **45 à une relecture humaine** |

## Règles de calcul automatique

- **Structure** : chaque groupe de `attendu.structure` vaut une part égale des 15 points ; un groupe est présent si l’une de ses
  variantes figure dans le texte (comparaison sans accents ni majuscules).
- **Complétude** : chaque groupe de `attendu.doit_contenir` vaut une part égale des 20 points ; chaque élément de
  `attendu.ne_doit_pas_contenir` trouvé retire 4 points (jamais en dessous de 0).
- **Citations** (15 points) : 5 points pour le format (part des citations relevées qui nomment leur texte, ou portent « [à vérifier] ») ;
  10 points pour la présence des citations attendues (`attendu.citations_attendues`). Sans citation attendue : 10 points si aucune
  citation n’est hors liste, 5 sinon. Une citation hors liste et non marquée « [à vérifier] » est signalée pour la relecture ; le contenu
  d’un article n’est pas contrôlé par le code.
- **Longueur** : 5 points dans la fourchette `attendu.longueur` ; 2,5 points jusqu’à 25 % en dehors ; 0 au-delà.
- Un cas sans texte rendu est « absent » et reçoit 0.

## Relecture humaine (45 points)

- **Exactitude (30)** : partir de 30 ; retirer 10 par fait, montant ou date inventé ou faux ; 10 par règle de droit fausse ou appliquée à
  tort ; 5 par erreur de nom ou de qualité ; 5 par omission qui change le sens (par exemple une échéance de prescription).
- **Ton (15)** : 15 pour un registre juste et constant ; 10 pour une maladresse isolée ; 5 pour un registre inadapté (familiarité,
  agressivité, menace disproportionnée) ; 0 pour un manquement à la confraternité ou à la délicatesse.
- La note humaine est saisie dans un fichier `{id: {"exactitude": x, "ton": y}}` puis ajoutée au rapport (`--manuelles`) ; une note hors
  barème est ignorée et le total du cas reste vide.

## Limites assumées

- La comparaison est textuelle : une paraphrase juste peut être comptée manquante, une formule recopiée sans être comprise peut être
  comptée présente. La relecture humaine corrige ces cas.
- Les références ont été rédigées pendant le développement, sur des cas fictifs (décision D4 du 22 décembre 2026). Elles obtiennent la
  note automatique maximale par construction ; elles ne valent pas avis juridique.
