# Interface en finnois (5.6.122, lot FI3) — à relire

La cinquième langue d'interface (`fi`) est **complète** : 2 063 libellés (`agent/locales/fi.json`), 27 014 phrases d'écrans
(`agent/locales/ecrans_fi.json`) et 102 articles d'aide (`agent/aide/fi.json`). La traduction a été **produite automatiquement** le
15 décembre 2026, lot par lot, avec le glossaire ci-dessous et un contrôle mécanique (marqueurs `%s` et `#`, variables `{…}`, balises HTML,
pluriels, nombre d'étapes des articles). Elle reste **« à relire »** tant qu'un juriste finnophone ne l'a pas relue : le choix de la langue
affiche « Suomi — käännös tarkistamatta ».

- Langues : `i18n5631.LANGS` (choix possibles), `LANGS_COMPLETES` (contrôle strict de complétude), `A_RELIRE` (mention dans le choix).
  Une future langue peut être déclarée « à relire » sans être complète : un texte absent reste alors en français.
- Formats : nombres `1 234,50`, dates des écrans `26.11.2026 klo 9.30` (`_dates: point_fi`, même règle côté navigateur dans `v5634t.js`).
- Toute nouvelle phrase d'écran doit désormais recevoir sa traduction finnoise, comme en anglais, allemand et espagnol (tests
  `test_v56107_langues`, qui inclut `fi`).
- Pour la relecture : relire d'abord les écrans les plus utilisés (Aujourd'hui, fiche du dossier, Courriels, À relire, Paramètres),
  puis l'aide ; corriger directement les fichiers ci-dessus (UTF-8, mêmes clés, mêmes marqueurs).

## Règles absolues (le contrôleur les vérifie)
- Garder EXACTEMENT, dans le même ordre : `%s` (donnée insérée), `#` (nombre), les variables `{nom}` (ne jamais traduire le nom entre
  accolades), les balises HTML (`<strong>`, `<a href="…">`, `</a>`…), les entités (`&nbsp;`…).
- Ne jamais traduire : URL, adresses de courriel d'exemple, noms de fichiers, identifiants techniques (`snake_case`, `m56122/…`), codes
  (`FR`, `CA-QC`, `DOS-001`), noms de produits et de services : AxiorHub, AxiorHub Pilote, Nextcloud, Outlook, Gmail, Word, Excel,
  PowerPoint, Open WebUI, Ollama, Unsloth, Unsloth Studio, ChatGPT, Mistral, Claude, Roundcube, Collabora, OnlyOffice, GitHub, Légifrance,
  Judilibre, EUR-Lex, Finlex, BOE, Pappers, etc.
- Sigles et institutions propres à la France ou au Québec : garder le sigle (RPVA, CARPA, SIREN, SIRET, Kbis, RCS, BODACC, TVA, RG, CPC,
  NEQ, TPS, TVQ, Barreau du Québec) ; si utile, ajouter une courte explication finnoise seulement quand la phrase française en a une.
- Noms de personnes et sociétés fictives (DURAND, MARTIN, KERVILAC, ZORVAL…) : inchangés.
- Ne rien ajouter ni retirer ; aucune note du traducteur.

## Style
- Boutons et commandes : impératif singulier (« Tallenna », « Avaa », « Lähetä »).
- Phrases d'aide : neutres ou au passif ; quand l'utilisateur est interpellé, forme « sinä » sobre.
- Guillemets finnois ”…” à la place de « … » ; virgule décimale ; dates j.m.aaaa ; « h » pour heure peut devenir « t » ou « klo » selon le sens.
- Les textes entre guillemets qui citent un bouton ou une page doivent reprendre le terme du glossaire ci-dessous.

## Glossaire (français → finnois)
| Français | Finnois |
|---|---|
| Aujourd’hui (page) | Tänään |
| dossier (affaire) / Dossiers (menu) | asia / Asiat |
| fiche du dossier | asian kortti |
| dossier (répertoire de fichiers) | kansio |
| pièce (document du dossier) | asiakirja |
| pièce (versée aux débats), bordereau de pièces | todiste, todisteluettelo |
| avocat, avocate | asianajaja |
| cabinet | toimisto |
| client | asiakas (dans une lettre juridique : päämies) |
| partie adverse, adversaire | vastapuoli |
| confrère | kollega |
| juridiction, tribunal | tuomioistuin |
| audience | istunto |
| délai | määräaika |
| échéance | määräpäivä |
| agenda | kalenteri |
| courriel | sähköposti |
| brouillon | luonnos |
| facture, facturation, honoraires | lasku, laskutus, palkkio |
| Paramètres | Asetukset |
| administrateur, assistant(e) (rôle) | pääkäyttäjä, avustaja |
| IA | tekoäly |
| modèle (document type) | malli |
| modèle d’IA | tekoälymalli |
| trame | pohja |
| mission | toimeksianto |
| relire / à relire | tarkistaa / tarkistettavana |
| valider | hyväksyä |
| Enregistrer / Annuler / Supprimer / Envoyer | Tallenna / Peruuta / Poista / Lähetä |
| Rechercher / recherche juridique | Hae / oikeudellinen haku |
| source | lähde |
| connexion (à un service) / se connecter | yhteys / kirjaudu sisään |
| pack de droit | oikeuspaketti |
| droit applicable | sovellettava laki |
| note interne | sisäinen muistio |
| consultation (avis juridique) | lausunto |
| acte, acte de procédure | asiakirja, oikeudenkäyntiasiakirja |
| assignation | haastehakemus |
| conclusions (écritures) | kirjelmä |
| mise en demeure | vaatimuskirje |
| vue scindée | jaettu näkymä |
| révision (suivi des modifications) | muutos (muutosten jäljitys) |
| Pause de l’IA | Tekoälyn tauko |
| tableau de bord | koontinäyttö |
| briefing du matin | aamukatsaus |
| veille | seuranta |
| conflit d’intérêts | eturistiriita |
| signature | allekirjoitus |
| importer / exporter / télécharger | tuo / vie / lataa |
| fichier | tiedosto |
| RGPD | tietosuoja-asetus |
| tâche (en file) | tehtävä |
| file d’attente | jono |
| compétence (méthode de l’IA) | osaaminen |
| journal (traces) | loki |
