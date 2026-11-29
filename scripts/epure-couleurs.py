#!/usr/bin/env python3
"""5.6.113 (lot 7) : couleurs bleutées écrites en dur dans les feuilles des écrans les plus vus → ``var(--ep-RRGGBB, #RRGGBB)``.

Outil de développement (jamais exécuté par l'application). Pour chaque feuille de ``ui_tokens5689.FEUILLES_EPUREES``, dans les seules
déclarations de couleur (color, background, border*, outline*, fill, stroke, box-shadow, text-decoration*, caret-color, propriétés
personnalisées ``--*``), chaque couleur hexadécimale opaque « de marque » (``ui_tokens5689.bleutee`` : bleus, bleus-gris, ardoises) est
enveloppée : ``#2d5fa8`` devient ``var(--ep-2d5fa8, #2d5fa8)``. La valeur d'origine reste écrite telle quelle en repli :

- style Classique : ``--ep-*`` n'existe pas, le navigateur applique la valeur d'origine (rendu de la 5.6.112, au pixel près) ;
- style Épuré : ``--ep-*`` vaut le gris de même luminance (``ui_tokens5689.gris_equivalent``, posé par la feuille des jetons).

Les rouges, jaunes, verts et violets (erreur, attention, succès, IA), les couleurs avec transparence et celles des ``url(...)`` ne sont
jamais touchés. Relancer l'outil ne change rien (idempotent). Usage : ``python scripts/epure-couleurs.py`` puis ``python scripts/build-css.py``.
"""
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from agent.ui_tokens5689 import FEUILLES_EPUREES, STATIC, bleutee  # noqa: E402

PROPRIETES = re.compile(r'^(--[\w-]+|color|background(-color|-image)?|border(-(top|right|bottom|left|block|inline)(-(start|end))?)?(-color)?|'
                        r'outline(-color)?|fill|stroke|box-shadow|text-decoration(-color)?|caret-color|accent-color|column-rule(-color)?|text-shadow)$', re.I)
DECLARATION = re.compile(r'([{;]\s*)(-{0,2}[A-Za-z][\w-]*)(\s*:\s*)([^;{}]*)')
HEX = re.compile(r'(?<![\w#-])#([0-9a-fA-F]{6}|[0-9a-fA-F]{3})(?![0-9a-fA-F\w])')
DEJA = re.compile(r'var\(--[\w-]+,\s*$')   # déjà valeur de repli d'une variable (dont --ep-*) : inutile en Épuré, jamais enveloppée
ENVELOPPE = re.compile(r'var\(--ep-[0-9a-f]{6}, (#[0-9a-fA-F]{3}(?:[0-9a-fA-F]{3})?)\)')


def six(h):
    h = h.lower()
    return ''.join(c * 2 for c in h) if len(h) == 3 else h


def valeur(texte):
    if 'url(' in texte.lower():
        return texte
    out, fin = [], 0
    for m in HEX.finditer(texte):
        if DEJA.search(texte[:m.start()]) or not bleutee('#' + m.group(1)):
            continue
        out.append(texte[fin:m.start()])
        out.append('var(--ep-%s, %s)' % (six(m.group(1)), m.group(0)))
        fin = m.end()
    out.append(texte[fin:])
    return ''.join(out)


def epurer(css):
    def remplacer(m):
        if not PROPRIETES.match(m.group(2)):
            return m.group(0)
        return m.group(1) + m.group(2) + m.group(3) + valeur(m.group(4))
    return DECLARATION.sub(remplacer, css)


def retirer(css):
    """Inverse exacte : la feuille sans les enveloppes (contrôle « Classique inchangé » des essais)."""
    return ENVELOPPE.sub(lambda m: m.group(1), css)


def main():
    total = 0
    for nom in FEUILLES_EPUREES:
        chemin = STATIC / nom
        avant = chemin.read_text(encoding='utf-8')
        apres = epurer(retirer(avant))   # toujours reconstruit depuis la feuille d'origine : relancer l'outil ne change rien
        assert retirer(apres) == retirer(avant), nom
        n = len(ENVELOPPE.findall(apres)) - len(ENVELOPPE.findall(avant))
        if apres != avant:
            chemin.write_text(apres, encoding='utf-8', newline='\n')
        total += n
        print('%-26s %4d couleur(s) enveloppée(s)' % (nom, len(ENVELOPPE.findall(apres))))
    print('%d nouvelle(s) enveloppe(s)' % total)


if __name__ == '__main__':
    main()
