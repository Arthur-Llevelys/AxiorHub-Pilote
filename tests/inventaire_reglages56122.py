"""5.6.122 (lot PT3) : relevé des réglages de Paramètres dans une installation de référence (banc de test web, administrateur).

Utilisé par ``test_v56122_parametres`` (aucun réglage affiché absent de l'inventaire) et par ``scripts/reglages-inventaire.py`` (régénère
``agent/data/reglages56122.json``)."""
import test_v440_web as tw
from agent import parametres5621 as P, reglages56122 as R


class _Banc(tw.WebWorkshopTests):
    def runTest(self):
        pass


def releve_tout(banc=None):
    propre = banc is None
    if propre:
        banc = _Banc()
        banc.setUp()
    # 5.6.122 : installation de référence identique sur tous les postes : la carte du moteur local propose tous les modèles du catalogue
    # (sinon les modèles proposés dépendent de la mémoire du poste, et le relevé diffère entre Windows et Linux)
    from unittest.mock import patch
    from agent import installation_moteur56118 as IM
    tous = patch.object(IM, 'proposes', lambda desk: [(k, i == 0) for i, k in enumerate(IM.GGUF)])
    tous.start()
    try:
        out = []
        for k, libelle, _d in P.RUBRIQUES:
            r = banc.call('/parametres', query='rubrique=' + k)
            html = r['body'].decode('utf-8', 'replace')
            principal = html[html.find('<div class="p5660-main">'):] if '<div class="p5660-main">' in html else html
            for x in R.releve(principal):
                out.append({'rubrique': k, 'nom': x['nom'], 'section': x['section'], 'libelle': x['libelle'], 'aide': x['aide'], 'niveau': x['niveau']})
        return sorted(out, key=lambda x: (x['rubrique'], x['section'], x['nom']))
    finally:
        tous.stop()
        if propre:
            banc.doCleanups()
