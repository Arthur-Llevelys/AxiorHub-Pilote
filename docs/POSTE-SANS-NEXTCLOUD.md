# Un poste seul, sans Nextcloud : où sont vos fichiers, comment les sauvegarder, ce qui manque

La voie recommandée pour commencer est **un poste seul**, puis **plusieurs postes reliés** (synchronisation sans serveur, version
5.6.120). Un serveur avec Nextcloud reste possible, **avec un prestataire** qui le tient à jour ; ce n'est jamais la voie conseillée à
un avocat seul (voir « Sécurité, dite franchement » dans le README).

## Où sont vos fichiers

| Contenu | Windows | macOS | Ubuntu |
| --- | --- | --- | --- |
| Vos dossiers (pièces, projets, documents produits) | `Documents\AxiorHub - Dossiers` | `~/Documents/AxiorHub - Dossiers` | `~/Documents/AxiorHub - Dossiers` |
| Configuration, mémoire des dossiers, état | `%LOCALAPPDATA%\AxiorHub Pilote\donnees` | `~/Library/Application Support/AxiorHub Pilote/donnees` | `~/.local/share/axiorhub-pilote` |
| Journaux | `%LOCALAPPDATA%\AxiorHub Pilote\journaux` | `~/Library/Logs/AxiorHub Pilote` | `~/.local/share/axiorhub-pilote` |
| Clé du coffre des secrets | fichier privé du compte | trousseau de session | fichier privé du compte |

Le dossier « AxiorHub - Dossiers » est créé au premier lancement si aucun stockage n'est réglé ; vous pouvez en désigner un autre dans
Paramètres › Documents et stockage (par exemple un dossier déjà synchronisé par votre outil habituel).

## Sauvegarder

- **Sauvegarde d'AxiorHub** (Paramètres › Postes et sauvegarde) : archive chiffrée planifiée de la configuration, de la mémoire des
  dossiers et des réglages, vérifiée après écriture ; un poste éteint à l'heure prévue rattrape la sauvegarde au démarrage suivant ;
  alerte après 48 heures sans sauvegarde réussie. La phrase secrète n'est connue que de vous : notez-la hors du poste.
- **Vos dossiers** : copiez `AxiorHub - Dossiers` avec votre outil habituel (disque externe, sauvegarde du système, Time Machine,
  Historique des fichiers). La sauvegarde d'AxiorHub ne remplace pas celle de vos pièces.
- **Restaurer** : Paramètres › Postes et sauvegarde › Restaurer ; une base illisible conduit à un arrêt propre et à une remise en place
  guidée (voir « Nos garanties » dans le logiciel).

## Ce qui manque sans Nextcloud (et comment s'en passer)

| Sans Nextcloud | Ce que vous pouvez faire |
| --- | --- |
| Partage de documents avec un client par lien | Envoyer la pièce par courriel (brouillon préparé) ; espace client du serveur si vous en avez un |
| Édition à plusieurs en même temps | Une personne à la fois ; plusieurs postes reliés se synchronisent sans serveur (5.6.120) |
| Accès depuis l'extérieur | Accès à distance au poste allumé (Paramètres › Accès à distance, à venir) |
| Agenda partagé du serveur | Agenda local, ou agenda de votre messagerie (Google, Microsoft, CalDAV) |

Rien de vos dossiers ne quitte le poste sans votre réglage : l'IA locale travaille sur le poste ; une IA externe, si vous la
choisissez, reçoit des textes pseudonymisés ; chaque envoi est journalisé.
