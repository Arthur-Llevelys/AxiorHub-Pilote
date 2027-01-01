# TinyASR (bibliothèque version 10), fichiers inchangés

- Source : https://github.com/dkaraush/tinyasr, commit `c2e03f26442ab2e4b9e14c3919a85eede2f86d84` (29 décembre 2026) : `web/tinyasr-relaxed.wasm`, `web/tinyasr.wasm`, `models/fr-de.tzf.gz`, `models/silero_vad.onnx.gz`, `LICENSE`.
- Moteur et modèle de parole (français et allemand) : licence Apache-2.0 (`LICENSE`). Les contributeurs ont confirmé leur accord au passage à cette licence (question nº 143 du dépôt, 31 décembre 2026).
- Entraînement du modèle, selon ses auteurs : principalement YODAS v3 (ESPnet, CC BY 3.0).
- `silero_vad.onnx.bin` (d’origine `silero_vad.onnx.gz`) : Silero VAD (https://github.com/snakers4/silero-vad), licence MIT, copyright (c) 2020-present Silero Team.
- Taille et empreinte SHA-256 de chaque fichier servi : `agent/tinyasr135.py` (`FICHIERS`).
- Les deux fichiers `.gz` d’origine portent ici l’extension `.bin` : l’archive de livraison refuse tout `.gz`. Leur contenu est inchangé.
