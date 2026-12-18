# Nouveautés de la 5.6.125

Version corrective de la 5.6.124 : elle ne change aucune fonction. Le détail est dans `CHANGELOG.md`.

## Installation Windows avec un nom de compte long

- **L'installation ne s'arrête plus sur « [Errno 2] No such file or directory »** : avec un nom de compte Windows long, le chemin de
  certains modèles fournis (« Formalités (annonce, attestation, déclaration, pouvoir) — modèle (2).docx ») dépassait 260 caractères.
  Windows refuse ces chemins tant que les chemins longs ne sont pas activés, ce qui est le réglage par défaut. L'installateur copie
  désormais les fichiers sans cette limite ; aucun réglage de Windows n'est à changer, aucun droit administrateur n'est demandé.
- **Restes d'une installation interrompue retirés** : le dossier temporaire laissé par l'échec (`.installation-…`, dans
  `AxiorHub Pilote` sous les programmes de votre compte) est supprimé à l'installation suivante.
- **Modèles fournis lisibles** : « Ajouter les modèles fournis » et le dossier des modèles du cabinet lisent aussi les fichiers au-delà
  de 260 caractères ; ils n'étaient plus comptés « illisibles ».

## Qui est concerné

- Les postes Windows dont l'installation de la 5.6.122, de la 5.6.123 ou de la 5.6.124 s'est arrêtée pendant « Copie des fichiers… ».
  Relancez simplement l'installateur 5.6.125.
- Le serveur Linux, l'ExApp Nextcloud et macOS ne sont pas concernés : la mise à jour n'y change que le numéro de version.
