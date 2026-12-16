# Dossier de conformité du cabinet (prêt à l'emploi, à adapter)

> **À adapter par le cabinet.** Ces documents sont des modèles : ils décrivent le fonctionnement d'AxiorHub Pilote ; le cabinet les
> relit, les complète (identité, finalités, durées, sous-traitants réellement utilisés) et en reste responsable. Ils ne sont pas un
> avis juridique.

AxiorHub remplit ces modèles avec les réglages du cabinet et les exporte en Markdown ou en Word (Paramètres › Données et
conservation).

## Droit de l'Union européenne (RGPD)

| Document | Fichier | Pour quoi |
| --- | --- | --- |
| Note RGPD et secret professionnel | [CONFIDENTIALITE.md](CONFIDENTIALITE.md) | ce qui reste au cabinet, ce qui peut sortir (pseudonymisé), journal des envois, secret professionnel |
| Registre des activités de traitement | [RGPD-REGISTRE.md](RGPD-REGISTRE.md) | traitements du cabinet liés au logiciel (art. 30 RGPD) |
| Analyse d'impact (AIPD) | [RGPD-AIPD.md](RGPD-AIPD.md) | modèle d'analyse d'impact pour un traitement par IA (art. 35 RGPD), à mener avant d'activer une IA externe |
| Clause pour la lettre de mission | [RGPD-CLAUSE-LETTRE-MISSION.md](RGPD-CLAUSE-LETTRE-MISSION.md) | information des clients sur l'usage d'outils numériques et d'IA |

Dans le logiciel : « Données d'une personne » (accès, rectification, export), « Demandes des personnes », « Envois vers
l'extérieur » (journal), durées de conservation, mode local strict, page « Nos garanties ».

## Secret professionnel

- Une installation = un cabinet ; aucune donnée n'est transmise à l'auteur du logiciel ; pas de télémétrie.
- IA locale par défaut ; une IA externe ne s'active que par l'administrateur, reçoit des textes **pseudonymisés**, et chaque envoi est
  **journalisé** ; le mode local strict refuse tout envoi.
- Correspondances entre avocats confidentielles (art. 66-5 de la loi du 31 décembre 1971) : lisibles par l'avocat, marquées
  « confidentiel — usage interne », jamais citées comme source d'un document destiné à un tiers (juridiction, adversaire, client).
- À compléter par le cabinet : qui a accès (comptes et rôles), où sont les sauvegardes, procédure en cas de perte d'un poste.

## Québec (Loi 25)

Voir [LOI25-QUEBEC.md](LOI25-QUEBEC.md) : responsable de la protection des renseignements personnels, évaluation des facteurs relatifs
à la vie privée (EFVP), ententes écrites, incidents de confidentialité, demandes d'accès.
