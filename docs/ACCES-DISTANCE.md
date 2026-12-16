# Accès à distance au poste du cabinet (Tailscale ou Headscale)

AxiorHub 5.6.122 — Paramètres › Cabinet et accès › **Accès à distance** (administrateur, version poste).

## Ce que cela apporte

Ouvrir AxiorHub depuis votre téléphone ou un portable, où que vous soyez, **tant que le poste du cabinet est allumé**, sans serveur
Linux et sans ouvrir de port sur Internet. Le poste et vos appareils forment un réseau privé chiffré de bout en bout (WireGuard).
L'interface d'AxiorHub reste à l'écoute de l'adresse locale du poste ; elle n'est jamais publiée sur Internet.

## Deux voies, au choix

| | Tailscale | Headscale |
|---|---|---|
| À héberger | rien | un serveur de coordination (adresse publique, nom de domaine, HTTPS, mises à jour) |
| Compte | créé par vous chez Tailscale | aucun compte Tailscale : le serveur du cabinet |
| Contenu | chiffré de bout en bout | chiffré de bout en bout |
| Métadonnées de connexion | chez Tailscale Inc., prestataire américain | chez le cabinet ou son prestataire |

En une ligne : Tailscale, rien à héberger mais des métadonnées chez un prestataire américain ; Headscale, aucune métadonnée chez un
tiers mais un serveur à tenir à jour.

> **Sécurité, dite franchement.** Un serveur mal tenu est parfois pire qu'un SaaS. Si vous n'avez pas de prestataire, ou pas les
> compétences pour intervenir sur un serveur Linux ou un VPS (le mettre à jour, le sécuriser quand de nouvelles failles sont
> découvertes : PHP, HTTP/2…), prenez la version poste.

## Les étapes, dans la rubrique

1. **Choisir la voie** : Tailscale, ou Headscale avec l'adresse de votre serveur (`https://nom.de.domaine`).
2. **Installer le client libre sur le poste** (le même programme pour les deux voies).
   - Windows : l'installation est faite par winget, le gestionnaire de paquets de Windows, après votre accord. Winget vérifie
     l'empreinte du programme d'installation ; AxiorHub contrôle ensuite la signature « Tailscale Inc. » du programme installé. Un
     programme sans signature valide n'est jamais utilisé.
   - macOS et Linux : la procédure officielle est indiquée (App Store ou paquet officiel ; dépôt signé de Tailscale).
3. **Relier ce poste au réseau privé** : AxiorHub affiche la page de connexion.
   - Tailscale : vous vous connectez à votre compte.
   - Headscale : la page du serveur du cabinet ; votre prestataire approuve le poste. Une clé d'inscription peut aussi être collée :
     elle est passée au client par un fichier privé, effacé aussitôt, et n'est jamais conservée.
   - Seules ces pages sont proposées : toute autre adresse lue dans la sortie du programme est ignorée.
4. **Ouvrir l'accès aux appareils du réseau privé** : `tailscale serve` relaie `https://<poste>.<réseau>.ts.net` vers l'interface
   locale du poste. AxiorHub vérifie que le relais est bien en place avant d'enregistrer quoi que ce soit, et n'utilise jamais
   `tailscale funnel`, qui publierait sur Internet. Si votre réseau Tailscale n'autorise pas encore les certificats HTTPS, la page
   pour les autoriser est proposée. Avec un serveur Headscale qui ne délivre pas de certificat, l'accès passe en HTTP à l'intérieur du
   réseau privé : il reste chiffré par WireGuard, mais l'installation de l'application mobile et les notifications ne sont alors pas
   disponibles.
5. **Relier un téléphone**.
   - Sur le téléphone : installez l'application Tailscale et connectez-la au même réseau.
   - Sur le poste : cliquez sur « Relier un téléphone », puis scannez le QR code. Il est valable 10 minutes et une seule fois.
   - Sur le téléphone : la page « Relier ce téléphone » demande une confirmation. L'appareil reçoit une session de 90 jours, que vous
     pouvez retirer à tout moment sur le poste.

## Depuis le téléphone

- La page « À valider » permet de relire et de décider. Le téléphone agit avec les droits d'un **avocat**.
- **Restent sur le poste** :
  - les réglages du cabinet ;
  - l'installation ;
  - l'accès à distance lui-même ;
  - les appareils reliés.

  Un téléphone perdu ne peut donc rien reconfigurer : retirez-le sur le poste, et retirez-le aussi de votre réseau privé.
- Une requête arrivée par le réseau privé n'est jamais tenue pour le poste lui-même. La session de la fenêtre locale et l'identifiant
  « Basic » n'y valent pas : seule la session du téléphone relié compte.
- Quand Tailscale indique le compte de l'appareil, il est noté à la liaison : un autre compte du réseau ne peut pas réutiliser la
  session.
- « Couper l'accès à distance » retire le relais : les téléphones reliés ne joignent plus le poste.

## Serveur Headscale : préparer l'installation pour le prestataire

La rubrique produit un script pour Debian 12+ ou Ubuntu 22.04+. AxiorHub ne le lance pas : le prestataire le relit, puis le lance avec
`sudo sh installer-headscale.sh`. Le script :

- télécharge le paquet officiel de la version choisie ;
- vérifie le paquet avec la somme de contrôle publiée avec cette version, et s'arrête si elle ne correspond pas ;
- installe Caddy, qui obtient automatiquement le certificat HTTPS (Let's Encrypt) ;
- active les mises à jour de sécurité automatiques du système ;
- crée l'utilisateur `cabinet`.

Prérequis :
- le nom de domaine pointe vers le serveur ;
- les ports 80 et 443 sont ouverts.

À tenir ensuite :
- les mises à jour de Headscale (relancer le script avec la nouvelle version, après lecture des notes de version) ;
- la surveillance du serveur.

## Plusieurs postes en télétravail

Une fois les postes reliés au même réseau privé, admettez les adresses du VPN dans la synchronisation des postes (5.6.120).

## Ce qui n'est pas vérifié ici

- Les essais automatiques simulent le programme `tailscale` : aucun réseau réel n'est créé.
- L'installation réelle reste à essayer sur le poste du cabinet, avec un compte Tailscale ou un serveur Headscale. À vérifier :
  - le contrôle du compte d'utilisateur de Windows ;
  - l'autorisation des certificats HTTPS ;
  - le relais ;
  - le QR code lu par un vrai téléphone.
- Le relais HTTPS par Headscale dépend de sa version : la prise en charge de `tailscale serve` en HTTPS y a été ajoutée récemment.
  Sinon, c'est le repli HTTP décrit plus haut.
