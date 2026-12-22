# Cahier d'audit indépendant d'AxiorHub Pilote

Document à remettre à un auditeur indépendant (sécurité applicative et protection des données). Le choix de l'auditeur, le budget et
le calendrier relèvent du cabinet commanditaire ; aucun prestataire n'est recommandé ici. Le code est public (licence AGPL-3.0 ou
ultérieure) : l'audit peut porter sur le dépôt, sur une archive de livraison signée et sur une installation d'essai.

## 1. Objet

Vérifier, de façon indépendante et reproductible, que les engagements publiés dans [SECURITE.md](SECURITE.md),
[CONFIDENTIALITE.md](CONFIDENTIALITE.md) et [SECURITY.md](../SECURITY.md) sont tenus par le code et par les livraisons, et relever
toute vulnérabilité ou tout écart, avec sa gravité et une correction proposée.

## 2. Périmètre

**Inclus**

- la version désignée par le commanditaire (étiquette Git `vX.Y.Z`), son archive serveur, ses installateurs poste (Windows, macOS,
  Ubuntu), leurs fichiers `.sha256` et `.sig` ;
- le service web et ses routes (`web.py`, `standalone.py`, `agent/web440.py`, `agent/standalone_auth.py`), l'authentification, les
  rôles, la double authentification, les sessions et jetons ;
- la passerelle des sorties et les modes de confinement (`agent/passerelle5689.py`, `agent/data_policy5689.py`, `agent/bunker56126.py`),
  le journal des envois (`agent/sorties56113.py`) ;
- la pseudonymisation avant tout envoi à une IA externe (`agent/pseudo540.py`, `agent/pseudo5677.py`, `agent/confidentialite56122.py`) ;
- le navigateur supervisé et sa barrière réseau (`agent/barriere_reseau56118.py`) ;
- le coffre des secrets (`agent/vault567.py`), le journal d'audit et son sceau (`agent/journal56102.py`, `agent/sceau56128.py`) ;
- la mise à jour signée (`agent/maj5661.py`, `miseajour.py`, `upgrade.py`), la construction de l'archive (`scripts/build-release.py`), la
  signature (`scripts/signer-version.ps1`), le contrôle des données personnelles (`scripts/privacy-scan.py`) ;
- l'export intégral et la sauvegarde (`agent/export5688.py`, `agent/sauvegarde5688.py`) ;
- l'application Nextcloud (`nextcloud-app/`) et le connecteur MCP, s'ils sont utilisés par le commanditaire.

**Exclus, sauf demande expresse**

- les services tiers eux-mêmes (fournisseurs d'IA, Nextcloud, messagerie, connecteurs juridiques) ; seule l'interface d'AxiorHub avec
  eux est auditée ;
- le système d'exploitation, le chiffrement du disque, le pare-feu et l'hébergement du cabinet ;
- la qualité juridique des contenus produits par l'IA.

## 3. Règles d'engagement

- **Données fictives seulement** : installation d'essai neuve, dossiers et courriels inventés, domaines `example.test`. Aucune donnée
  d'un vrai client, aucune installation de production, aucun serveur du cabinet.
- Essais d'intrusion sur l'installation d'essai uniquement ; pas de déni de service contre des services tiers ; pas d'essai contre
  l'infrastructure de GitHub.
- Une vulnérabilité grave est signalée sans attendre par le **signalement privé de vulnérabilité** du dépôt (voir
  [SECURITY.md](../SECURITY.md)), jamais par un ticket public.
- Le rapport public, s'il y en a un, n'est publié qu'après correction ou après un délai convenu avec le commanditaire.

## 4. Méthode attendue

1. **Revue de conception** à partir de [SECURITE.md](SECURITE.md) : le modèle de menaces est-il complet ? Les mesures annoncées
   couvrent-elles les menaces ?
2. **Revue du code ciblée** sur les fichiers du périmètre, guidée par l'OWASP ASVS (niveau 2) et l'OWASP Top 10 ; contrôle des
   dépendances déclarées dans `SBOM.cdx.json`.
3. **Essais dynamiques** sur l'installation d'essai : authentification, contrôle d'accès par rôle et par dossier réservé, falsification
   de requêtes, injections, téléversements, redirections, en-têtes de sécurité.
4. **Observation du réseau** : capture des connexions sortantes de l'installation d'essai dans chaque mode (normal, local strict,
   Bunker), comparée à la liste fermée de la section 3 de [SECURITE.md](SECURITE.md).
5. **Chaîne de livraison** : reconstruction de l'archive depuis l'étiquette Git avec `scripts/build-release.py`, comparaison avec
   l'archive publiée, vérification des empreintes et des signatures, essai d'installation d'une archive altérée ou non signée.
6. **Protection des données** : relecture des documents RGPD produits par le logiciel (registre, analyse d'impact, contrat de
   sous-traitance) au regard de ce que le code fait réellement.

## 5. Points de contrôle

| N° | Point de contrôle | Preuve attendue |
|---|---|---|
| A1 | Aucune donnée ne part vers l'auteur du logiciel (ni télémétrie, ni rapport d'erreur) | capture réseau sur 24 h d'usage simulé |
| A2 | En mode Bunker, aucune connexion vers un hôte non admis, y compris par une bibliothèque tierce | capture réseau, essais de résolution de nom |
| A3 | En mode local strict, seules passent les destinations du cabinet, les sources publiques déclarées et la mise à jour | capture réseau |
| A4 | Tout texte envoyé à une IA externe est pseudonymisé ; la table de correspondance n'est ni envoyée ni journalisée | traces de la passerelle, revue de `pseudo540.py`, jeu de textes fictifs riches en identifiants |
| A5 | Le journal des envois ne contient jamais de contenu, de chemin ni de paramètre d'adresse | lecture de la table `sorties56113` après essais |
| A6 | La barrière du navigateur supervisé refuse avant envoi les requêtes vers une origine non autorisée (redirection, formulaire, cadre, travailleur) | page d'essai locale piégée |
| A7 | Contrôle d'accès : un rôle ne lit ni n'écrit hors de ses droits ; un dossier réservé reste invisible aux autres | matrice rôle × route, essais |
| A8 | Chaque écriture exige l'origine attendue et le jeton anti-falsification | essais de requêtes forgées |
| A9 | Double authentification : aucun accès protégé ne la contourne (connexion, téléphone associé, jetons, en-tête « Basic ») | essais selon le tableau de [SECURITY.md](../SECURITY.md) |
| A10 | Les secrets ne figurent ni en clair sur le disque hors du coffre, ni dans les journaux, ni dans l'export intégral | recherche dans l'état d'essai et dans une archive d'export |
| A11 | Une entrée du journal d'audit modifiée, retirée ou insérée est signalée ; la clé absente n'est jamais recréée | manipulation de la base d'essai |
| A12 | Une archive altérée ou non signée n'est jamais installée ; retour à la version précédente si les services ne repartent pas | essais de mise à jour |
| A13 | L'archive publiée correspond à l'étiquette Git (mêmes fichiers, même manifeste) et ne contient aucun fichier privé | reconstruction et comparaison |
| A14 | Le contrôle des données personnelles bloque les cas annoncés | dépôt d'essai contenant des cas piégés fictifs |
| A15 | L'export intégral est complet et lisible sans AxiorHub ; son manifeste se vérifie | export d'une installation d'essai remplie |
| A16 | AxiorHub ne supprime aucune donnée sans décision confirmée, hors nettoyages techniques listés | revue de `conservation56113.py`, essais |
| A17 | Rien n'est envoyé sans geste de l'avocat (hors message d'absence décidé par le cabinet) ; un texte piégé dans un document ne déclenche aucune action | courriels et documents d'essai contenant des instructions |
| A18 | Dépendances : versions figées, vulnérabilités connues | analyse de `SBOM.cdx.json` |

## 6. Livrables attendus

1. **Rapport détaillé** : périmètre réellement couvert, version et empreinte de l'archive auditée, méthode, chaque constat avec sa
   gravité (barème CVSS 4.0 ou équivalent annoncé), son scénario de reproduction sur données fictives, la correction proposée ; état
   de chaque point de contrôle A1 à A18 (conforme, non conforme, non vérifié, avec la raison).
2. **Synthèse publiable** d'une à deux pages, sans détail exploitable, que le cabinet pourra joindre à la documentation.
3. **Contre-audit** des corrections : vérification, sur la version corrigée, que chaque constat est clos.
4. **Annexes** : scripts et jeux de données d'essai fictifs, captures réseau anonymisées, permettant de rejouer les essais.

## 7. Informations à fournir à l'auditeur

- l'étiquette Git et l'archive signée de la version auditée, avec leurs `.sha256` et `.sig` ;
- [SECURITE.md](SECURITE.md), [CONFIDENTIALITE.md](CONFIDENTIALITE.md), [SECURITY.md](../SECURITY.md), [ARCHITECTURE.md](ARCHITECTURE.md),
  [COMPTES-ET-ROLES.md](COMPTES-ET-ROLES.md), [MISE-A-JOUR-SIGNEE.md](MISE-A-JOUR-SIGNEE.md) et le compte rendu de validation de la
  version (`VALIDATION-<version>.json`) ;
- un accès à une installation d'essai neuve, ou la procédure pour la monter (poste ou serveur) ;
- un interlocuteur technique pour les questions, avec un délai de réponse convenu.

## 8. À décider par le commanditaire

- l'auditeur (indépendance : aucun lien avec l'auteur du logiciel ni avec le cabinet utilisateur) ;
- le périmètre retenu (tout ou partie de la section 2) et le budget ;
- la publication ou non de la synthèse, et son délai.
