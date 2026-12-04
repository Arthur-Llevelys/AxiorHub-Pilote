"""5.6.117 : texte lisible sur la couleur d'accent, dans tous les thèmes.

Défaut signalé par l'avocat (thème sombre « Épuré ») : « Envoyer l'instruction » écrit en blanc sur un fond presque blanc. La couleur
d'accent (``--ws-accent``, ``--ws-ai-blue``, ``--v391-blue``) devient claire en thème sombre ; un texte posé dessus doit donc prendre
``--ui-sur-action`` (blanc en clair, quasi noir en sombre), jamais un blanc fixe.
"""
from pathlib import Path
import re
import unittest

from agent.ui_tokens5689 import FEUILLES_EPUREES

STATIC = Path(__file__).resolve().parents[1] / 'agent' / 'static'
ACCENT = re.compile(r'background(?:-color)?\s*:\s*var\(--(?:ws-ai-blue|ws-accent|v391-blue)\b')
BLANC_FIXE = re.compile(r'(?<![-\w])color\s*:\s*(?:#fff(?:fff)?|white)\b', re.I)


class TexteSurAccent(unittest.TestCase):
    def test_aucun_blanc_fixe_sur_la_couleur_d_accent(self):
        fautes = []
        for feuille in sorted(STATIC.glob('*.css')):
            if feuille.name == 'app520.css' or feuille.name in FEUILLES_EPUREES:   # feuilles « épurées » figées (test_v56113_epure) : leurs
                continue                                                              # enveloppes --ep- et v5682 rendent déjà le texte lisible
            for m in re.finditer(r'([^{}]*)\{([^{}]*)\}', feuille.read_text(encoding='utf-8')):
                if ACCENT.search(m.group(2)) and BLANC_FIXE.search(m.group(2)):
                    fautes.append('%s : %s' % (feuille.name, m.group(1).strip()[-80:]))
        self.assertEqual(fautes, [], 'texte blanc fixe sur la couleur d’accent (utiliser var(--ui-sur-action,#fff))')

    def test_filtres_actifs_et_bouton_d_envoi(self):
        self.assertIn('color: var(--ui-sur-action, #fff) !important', (STATIC / 'v5682.css').read_text(encoding='utf-8'))
        self.assertIn('#ws-ai-send{margin-left:auto!important;background:var(--ws-ai-blue);color:var(--ui-sur-action,#fff)',
                      (STATIC / 'v370.css').read_text(encoding='utf-8'))

    def test_jeton_sombre_quasi_noir(self):
        jetons = (STATIC / 'v5689-carbon-jetons.css').read_text(encoding='utf-8')
        self.assertIn(':root[data-style=epure][data-theme=dark] body[data-carbon]', jetons)
        bloc = jetons.split(':root[data-style=epure][data-theme=dark] body[data-carbon]{', 1)[1].split('}', 1)[0]
        self.assertIn('--ui-sur-action:#161616', bloc)
        self.assertIn('--ws-ai-blue:#f8f8f8', bloc)


if __name__ == '__main__':
    unittest.main()
