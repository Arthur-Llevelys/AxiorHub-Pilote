#!/usr/bin/env python3
"""5.6.117 (lot E) : préparation hors ligne des variantes « du produit » des avatars livrés (outil de développement, jamais exécuté par le
serveur ; Pillow et numpy n'y sont utilisés que pour préparer les fichiers).

Pour chaque portrait de ``agent/static/avatars117/`` et chacune de ses variantes fournies (bouche entrouverte, bouche ouverte, pensif) :
1. recalage sur le portrait livré (translation et échelle) par corrélation des niveaux de gris HORS de la bouche, des yeux et des sourcils
   (masque tiré de ``reperes.json`` ; pour un robot : hors de l'écran) — recherche grossière à 128 px puis fine à 256 px ;
2. contrôle de l'écart résiduel hors de ces zones (et sur le pourtour : cheveux, fond, vêtements) : une variante qui ne se superpose pas
   est REFUSÉE et signalée, rien n'est écrit pour elle ;
3. enregistrement d'une seule pièce, découpée dans l'image recalée (512 px) : la zone de la bouche pour la parole, la zone du visage pour
   « pensif », l'écran pour un robot ; WebP sans métadonnées, noms neutres ``<portrait>-entrouverte.webp`` / ``-ouverte`` / ``-pensif``,
   et ``variantes.json`` (boîte de chaque pièce en coordonnées relatives, empreinte, écart, recalage).

Usage : ``python scripts/preparer-variantes-avatars.py SOURCE [--controle]`` ; SOURCE contient un dossier par portrait (correspondance
``CORRESPONDANCE`` ci-dessous) avec ``bouche_entrouverte.png``, ``bouche_ouverte.png`` et ``bouche_fermee_pensif.png``.
``--controle`` recale et rend le rapport sans rien écrire. Code de sortie 1 si une variante est refusée ou si le budget est dépassé.
"""
import argparse
import hashlib
import io
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
AVATARS = ROOT / 'agent' / 'static' / 'avatars117'
SORTIE = AVATARS / 'variantes'
BUDGET = 1_500_000                  # octets, toutes les pièces
SEUIL = 9.0                         # écart moyen admis (0-255) hors zones, à 256 px, après recalage
SEUIL_POURTOUR = 9.0                # écart moyen admis sur le pourtour (cheveux, fond, vêtements)
FICHIERS = {'entrouverte': 'bouche_entrouverte.png', 'ouverte': 'bouche_ouverte.png', 'pensif': 'bouche_fermee_pensif.png'}
# dossier fourni → portrait livré (vérifiée par comparaison d'images)
CORRESPONDANCE = {'01_homme_noir': 'portrait-03', '02_homme_brun': 'portrait-02', '03_femme_asiatique': 'portrait-08', '04_femme_brune': 'portrait-05',
                  '05_homme_anime': 'animation-01', '06_homme_anime_jeune': 'animation-02', '07_femme_anime': 'animation-03', '08_femme_arabe': 'portrait-06',
                  '09_robot_ivoire': 'robot-01', '10_homme_asiatique': 'portrait-04', '11_femme_noire': 'portrait-07', '12_homme_arabe': 'portrait-01',
                  '13_robot_couleurs': 'robot-02', '14_femme_robe_gouache': 'portrait-09'}


def reperes():
    return json.loads((AVATARS / 'reperes.json').read_text(encoding='utf-8'))['reperes']


def zones_exclues(R):
    """Zones (relatives) qui changent d'une expression à l'autre : jamais utilisées pour le recalage."""
    if R['type'] == 'robot':
        return [R['ecran']]
    b = R['bouche']
    z = [[b['g'][0] - 0.07, b['h'][1] - 0.06, b['d'][0] + 0.07, R['menton'][1] + 0.05]]
    for Y, S in zip(R['yeux'], R['sourcils']):
        z.append([min(Y['boite'][0], S[0]) - 0.05, S[1] - 0.05, max(Y['boite'][2], S[2]) + 0.05, Y['boite'][3] + 0.05])
    return z


def boite_piece(R, nom):
    """Boîte (relative) de la pièce enregistrée pour une variante."""
    if R['type'] == 'robot':
        x0, y0, x1, y1 = R['ecran']
        return [x0 - 0.01, y0 - 0.01, x1 + 0.01, y1 + 0.01]
    b = R['bouche']
    if nom in ('entrouverte', 'ouverte'):
        cx, wh = (b['g'][0] + b['d'][0]) / 2, (b['d'][0] - b['g'][0]) / 2
        return [cx - wh * 1.75, b['h'][1] - 0.045, cx + wh * 1.75, R['menton'][1] + 0.02]
    x0 = min(R['machoire']['g'][0], R['sourcils'][0][0]) - 0.03
    x1 = max(R['machoire']['d'][0], R['sourcils'][1][2]) + 0.03
    return [x0, min(R['sourcils'][0][1], R['sourcils'][1][1]) - 0.05, x1, R['menton'][1] + 0.02]


def masque(R, T, np):
    m = np.ones((T, T), dtype=bool)
    k = max(2, T // 64)
    m[:k, :] = m[-k:, :] = m[:, :k] = m[:, -k:] = False
    for x0, y0, x1, y1 in zones_exclues(R):
        m[max(0, int(y0 * T)):int(y1 * T) + 1, max(0, int(x0 * T)):int(x1 * T) + 1] = False
    return m


def pourtour(T, np):
    """Pourtour : bande extérieure (fond, cheveux, épaules), là où un « saut » se verrait le plus."""
    m = np.zeros((T, T), dtype=bool)
    b = T // 6
    m[:b, :] = m[-b:, :] = m[:, :b] = m[:, -b:] = True
    return m


def gris(image, np):
    return np.asarray(image.convert('L'), dtype=np.float32)


def transformer(image, T, s, tx, ty):
    """Image T × T recalée : aligned(x) = V((x - c) / s + c - t) (t en pixels de T)."""
    from PIL import Image
    c = T / 2
    v = image.resize((T, T), Image.LANCZOS) if image.size != (T, T) else image
    return v.transform((T, T), Image.AFFINE, (1 / s, 0, c - c / s - tx, 0, 1 / s, c - c / s - ty), resample=Image.BICUBIC)


def recaler(base, variante, R):
    """(s, tx, ty en pixels de 512, écart hors zones, écart du pourtour) ; recherche à 128 px puis à 256 px."""
    import numpy as np
    from PIL import Image
    meilleur = None
    reduites = {T: variante.resize((T, T), Image.LANCZOS) for T in (128, 256)}   # une seule réduction par taille
    for T, echelles, pas in ((128, [0.94 + 0.005 * i for i in range(25)], None), (256, None, None)):
        B, M = gris(base.resize((T, T), Image.LANCZOS), np), masque(R, T, np)
        if T == 128:
            for s in echelles:
                V = gris(transformer(reduites[T], T, s, 0, 0), np)
                for ty in range(-8, 9):
                    for tx in range(-8, 9):
                        D = np.roll(np.roll(V, ty, axis=0), tx, axis=1)
                        e = float(np.abs(B - D)[M].mean())
                        if meilleur is None or e < meilleur[0]:
                            meilleur = (e, s, tx * 4, ty * 4)
        else:
            _, s0, tx0, ty0 = meilleur
            fin = None
            for s in [s0 + 0.001 * i for i in range(-5, 6)]:
                for ty in [ty0 / 2 + 0.5 * j for j in range(-4, 5)]:
                    for tx in [tx0 / 2 + 0.5 * i for i in range(-4, 5)]:
                        V = gris(transformer(reduites[T], T, s, tx, ty), np)
                        e = float(np.abs(B - V)[M].mean())
                        if fin is None or e < fin[0]:
                            fin = (e, s, tx * 2, ty * 2)
            meilleur = fin
            P = pourtour(T, np) & M
            V = gris(transformer(reduites[T], T, fin[1], fin[2] / 2, fin[3] / 2), np)
            ecart_pourtour = float(np.abs(B - V)[P].mean())
    e, s, tx, ty = meilleur
    return s, tx, ty, round(e, 2), round(ecart_pourtour, 2)


def preparer(source, ecrire=True, sortie=None):
    """Rend le rapport {portrait: {variante: {...}}} ; écrit les pièces et ``variantes.json`` si ``ecrire``."""
    from PIL import Image
    sortie = Path(sortie or SORTIE)
    R = reperes()
    rapport, refus, total, index = {}, [], 0, {}
    for dossier, nom in sorted(CORRESPONDANCE.items(), key=lambda x: x[1]):
        base = Image.open(AVATARS / (nom + '.webp')).convert('RGB')
        for variante, fichier in FICHIERS.items():
            chemin = Path(source) / dossier / fichier
            if not chemin.is_file():
                refus.append('%s : %s absente' % (nom, variante))
                continue
            image = Image.open(chemin).convert('RGB')
            s, tx, ty, ecart, ecart_pourtour = recaler(base, image, R[nom])
            ok = ecart <= SEUIL and ecart_pourtour <= SEUIL_POURTOUR and 0.93 <= s <= 1.07
            rapport.setdefault(nom, {})[variante] = {'echelle': round(s, 4), 'dx': round(tx, 1), 'dy': round(ty, 1), 'ecart': ecart,
                                                     'ecart_pourtour': ecart_pourtour, 'accepte': ok}
            if not ok:
                refus.append('%s : %s ne se superpose pas (écart %.1f, pourtour %.1f, échelle %.3f)' % (nom, variante, ecart, ecart_pourtour, s))
                continue
            recalee = transformer(image.resize((512, 512), Image.LANCZOS), 512, s, tx, ty)
            boite = boite_piece(R[nom], variante)
            px = [max(0, round(boite[0] * 512)), max(0, round(boite[1] * 512)), min(512, round(boite[2] * 512)), min(512, round(boite[3] * 512))]
            piece = recalee.crop(px)
            propre = Image.new('RGB', piece.size)
            propre.paste(piece)                                    # aucune métadonnée reprise
            tampon = io.BytesIO()
            propre.save(tampon, 'WEBP', quality=88, method=6)
            octets = tampon.getvalue()
            total += len(octets)
            nom_fichier = '%s-%s.webp' % (nom, variante)
            index.setdefault(nom, {})[variante] = {'fichier': nom_fichier, 'boite': [round(v / 512, 5) for v in px], 'sha256': hashlib.sha256(octets).hexdigest(),
                                                   'octets': len(octets), 'ecart': ecart, 'recalage': {'echelle': round(s, 4), 'dx': round(tx, 1), 'dy': round(ty, 1)}}
            if ecrire:
                sortie.mkdir(parents=True, exist_ok=True)
                (sortie / nom_fichier).write_bytes(octets)
    if total > BUDGET:
        refus.append('budget dépassé : %d octets (> %d)' % (total, BUDGET))
    if ecrire and not refus:
        doc = {'_': "5.6.117 (lot E) : variantes « du produit » des avatars livrés, préparées par scripts/preparer-variantes-avatars.py (recalage hors "
                    "bouche et hors yeux, écart contrôlé). Chaque pièce se superpose au portrait dans sa boîte (coordonnées relatives), à travers un "
                    "masque adouci. Images générées par IA pour l'auteur du projet, diffusées avec AxiorHub sous la même licence.",
               'variantes': index}
        (AVATARS / 'variantes.json').write_text(json.dumps(doc, ensure_ascii=False, indent=1) + '\n', encoding='utf-8', newline='\n')
    return {'rapport': rapport, 'refus': refus, 'total': total, 'index': index}


def main():
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    a.add_argument('source')
    a.add_argument('--controle', action='store_true')
    o = a.parse_args()
    r = preparer(o.source, ecrire=not o.controle)
    for nom, v in r['rapport'].items():
        print(nom, ' '.join('%s:%s(%.1f/%.1f s=%.3f d=%s,%s)' % (k, 'ok' if x['accepte'] else 'REFUS', x['ecart'], x['ecart_pourtour'], x['echelle'], x['dx'], x['dy'])
                            for k, x in v.items()))
    print('total : %d octets' % r['total'])
    for x in r['refus']:
        print('REFUS :', x)
    return 1 if r['refus'] else 0


if __name__ == '__main__':
    sys.exit(main())
