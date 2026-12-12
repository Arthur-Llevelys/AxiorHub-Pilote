# Recette « continuité sans IA et hors ligne » (5.6.120, lot PV1)

Promesse à démontrer : « Votre cabinet continue de fonctionner indépendamment de la disponibilité d’un fournisseur d’IA. »
Le script `scripts/recette-hors-ligne.py` le mesure sur un **cabinet fictif** monté dans un dossier temporaire : il ne lit ni n’écrit
l’installation réelle (aucune base du cabinet, aucun port d’écoute), ne contacte aucun service et n’emploie que des données fictives.

## Ce que fait la recette

1. **Arrête l’IA** (pause générale du cabinet) et vérifie qu’aucun appel au modèle ne passe.
2. **Coupe le réseau** : résolution de noms et connexions sortantes refusées hors de 127.0.0.1, localhost et ::1. Par défaut, la coupure
   est simulée dans le processus ; avec `--reseau-coupe-par-le-systeme`, le script vérifie que le système l’a réellement coupée (aucune
   route par défaut hors de l’interface de bouclage) et refuse de conclure sinon.
3. Exerce les **fonctions locales** par les services du logiciel : dossiers (liste et création, répertoire préparé sur le poste), documents
   locaux (écriture, relecture à l’identique), édition (courrier créé sans IA, nouvelle version), classement (sous-dossier du plan de
   classement du cabinet), agenda local, facturation (émission numérotée et règlement), OCR (Tesseract) et index local (recherche).
4. Vérifie que les **recherches distantes** (Recherche d’entreprises, veille BODACC) sont indisponibles ET dites comme telles à l’écran,
   sans erreur brute.
5. Écrit le **rapport mesuré** : `recette-hors-ligne.md` (lisible par l’avocat : fonction, état, temps, constat) et
   `recette-hors-ligne.json`. Toute tentative de connexion vers l’extérieur est relevée avec la fonction en cours : une fonction locale qui
   en ferait une est comptée en échec. Code de sortie 0 si la recette est réussie, 1 sinon.

États : « Fonctionne », « Indisponible, annoncé comme tel » (recherches distantes), « Outil absent sur ce poste » (OCR sans Tesseract),
« Échec ».

## Sous Windows

```
python scripts\recette-hors-ligne.py --sortie recette-hors-ligne
```

Pour un essai avec Internet réellement coupé : désactiver la carte réseau (ou le Wi-Fi), puis lancer la même commande (la coupure simulée
reste active en plus). La vérification « par le système » n’existe que sous Linux.

## Sous Ubuntu (essai réel, à faire hors de ce lot)

Prérequis : Ubuntu 24.04, le paquet AxiorHub installé ou le dépôt extrait, Python 3.12, `tesseract-ocr` et `tesseract-ocr-fra` pour l’OCR.

1. Se placer dans le dossier d’AxiorHub (paquet : `/opt/axiorhub-pilote` ; dépôt : sa racine).
2. **IA arrêtée** : la recette met elle-même son cabinet fictif en pause. Pour éprouver aussi le poste sans moteur local, arrêter Ollama :
   `sudo systemctl stop ollama` (à relancer après : `sudo systemctl start ollama`).
3. **Internet coupé par le système**, sans toucher au reste du poste : lancer le script dans un espace de noms réseau vide (seule
   l’interface de bouclage existe) :

   ```
   unshare -rn python3 scripts/recette-hors-ligne.py --reseau-coupe-par-le-systeme --sortie /tmp/recette-hors-ligne
   ```

   Variante sur tout le poste (à éviter sur un poste partagé) : `nmcli networking off`, la commande ci-dessus sans `unshare -rn`, puis
   `nmcli networking on`.
4. Lire `/tmp/recette-hors-ligne/recette-hors-ligne.md` ; conserver le `.json` avec le compte rendu de recette (version, système, date).
5. Vérifier dans le rapport : « Coupure du réseau : système », toutes les fonctions locales « Fonctionne » (ou « Outil absent sur ce
   poste » pour l’OCR si Tesseract manque : l’installer et relancer), les deux recherches distantes « Indisponible, annoncé comme tel »,
   aucune tentative de connexion pendant une fonction locale.

## Limites

- Le fonctionnement local reste sécurisé et vérifié ; il ne garantit pas, à lui seul, la confidentialité.
- La messagerie (relève et envoi) dépend du serveur du cabinet : elle n’est pas exercée par cette recette.
- Les temps mesurés sont ceux de CE poste ; la première émission de facture inclut la production des fichiers.
