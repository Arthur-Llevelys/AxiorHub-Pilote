"""5.6.122 (lot HN, suite) : parcours P122hn2 du banc ``scripts/parcours-navigateur.py`` — préparer les modifications après une nouvelle pièce.

Vrai navigateur, données fictives (KERVILAC, MARTIN, DOS-001, reprises de P122n), modèle SIMULÉ du banc, aucun service réel. Déroulé :
- page « Reprise après une nouvelle pièce » : « Préparer les modifications » ; la file exécute les cinq étapes ;
- la proposition vérifiée s'affiche (« Fait établi par la pièce », appui recopié de la pièce) ; la question du modèle est montrée ;
  une proposition qui invente un montant est écartée par le contrôle ;
- « Reprendre ce texte » : le choix « Modifier » de la reprise est enregistré (aucun document écrit) ;
- 390 px : aucun défilement horizontal.
Toute requête vers un autre hôte que le banc fait échouer le parcours. Captures : P122hn2-resultat.png, P122hn2-390.png.
"""
import json
from pathlib import Path
import sys
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parent.parent


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _facteur():
    from parcours_delai import facteur
    return facteur()


def reponse_reprise(corps):
    from agent import conduite56122 as H
    messages = corps.get('messages') or []
    systeme = ' '.join(str(m.get('content') or '') for m in messages if m.get('role') == 'system')
    brut = str(messages[-1].get('content') or '') if messages else ''
    try:
        contexte = json.loads(brut[brut.find('{'):brut.rfind('}') + 1])
    except ValueError:
        contexte = {}
    if H.SYSTEME_REPRISE[:60] in systeme:
        par_texte = {p['texte']: p['id'] for p in contexte.get('passages') or []}
        ligne, total = par_texte.get('Facture n° 2 : 2 500 €'), par_texte.get('Total : 3 500 €')
        props = []
        if ligne:
            props.append({'passage': ligne, 'texte': 'Facture n° 2 : 2 700 €', 'motif': 'Montant de la nouvelle version de la pièce n° 2.',
                          'appui': 'fait_etabli', 'citation_piece': 'Facture du 12 avril 2023 : 2 700 €'})
        if total:
            props.append({'passage': total, 'texte': 'Total : 9 999 €', 'motif': 'Total recalculé.', 'appui': 'hypothese'})
        return json.dumps({'propositions': props, 'questions': [{'passage': ligne or total or '', 'question': 'La facture rectifiée a-t-elle été adressée au client ?'}]})
    if H.SYSTEME_CORRECTION[:60] in systeme:
        return json.dumps({'propositions': []})          # rien de corrigé : la proposition fautive est retirée
    return 'Réponse fictive du banc.'


def p122hn2_reprise(banc, s):
    sys.path.insert(0, str(ROOT / 'scripts'))
    sys.path.insert(0, str(ROOT / 'tests'))
    import parcours_p109h as Hb
    import parcours_p122n as N
    f = _facteur()
    dossier = next(x for x in (banc.cloud / 'Dossiers').iterdir() if x.name.startswith('DOS-001'))
    rid, _fichier = N._semer(banc, dossier)
    ancienne = banc.modele.reponse
    banc.modele.reponse = reponse_reprise
    try:
        p = s.page
        p.set_viewport_size({'width': 1920, 'height': 1080})
        s.connecter()
        s.aller('/reprise?' + urlencode({'id': rid}))
        p.wait_for_selector('.rp122-passage', timeout=20000 * f)
        p.wait_for_selector('[data-hn122-lancer]', timeout=10000 * f)
        with p.expect_response(lambda r: r.url.endswith('/m56122/conduite/lancer'), timeout=20000 * f) as rep:
            p.click('[data-hn122-lancer]')
        verifier(rep.value.ok, 'P122hn2 : lancement refusé (%s)' % rep.value.status)
        verifier(banc.travailler() >= 1, 'P122hn2 : aucun travail exécuté par la file')
        with banc.desk() as d:
            ligne = d.db.execute('SELECT etat, erreur FROM hn_travaux ORDER BY cree DESC LIMIT 1').fetchone()
        verifier(ligne and ligne['etat'] == 'pret', 'P122hn2 : travail non abouti : %s' % (dict(ligne) if ligne else 'absent'))
        p.wait_for_selector('[data-hn122-resultat] .hn122-point', timeout=20000 * f)
        texte = p.inner_text('[data-hn122]')
        for attendu in ('Propositions vérifiées (1)', 'Fait établi par la pièce', 'Facture n° 2 : 2 700 €', 'Facture du 12 avril 2023 : 2 700 €',
                        'La facture rectifiée a-t-elle été adressée au client ?', 'Proposition retirée après contrôle', 'montant absent de la pièce'):
            verifier(attendu in texte, 'P122hn2 : « %s » absent du résultat : %s' % (attendu, texte[:600]))
        verifier(p.locator('[data-hn122-etapes] li[data-faite]').count() == 5, 'P122hn2 : les cinq étapes ne sont pas marquées faites')
        p.locator('[data-hn122]').screenshot(path=str(Path(banc.sortie) / 'P122hn2-resultat.png'))
        with p.expect_response(lambda r: r.url.endswith('/m56122/reprise/decider'), timeout=20000 * f) as rep:
            p.locator('[data-hn122-resultat] button', has_text='Reprendre ce texte').first.click()
        verifier(rep.value.ok, 'P122hn2 : « Reprendre ce texte » refusé (%s)' % rep.value.status)
        with banc.desk() as d:
            dec = d.db.execute("SELECT decision, texte FROM rp56122_decisions WHERE reprise=?", (rid,)).fetchall()
        verifier([(x['decision'], x['texte']) for x in dec] == [('modifier', 'Facture n° 2 : 2 700 €')], 'P122hn2 : choix non enregistré : %s' % [dict(x) for x in dec])
        p.wait_for_load_state('load')
        p.wait_for_selector('.rp122-passage', timeout=20000 * f)
        s.propre('proposition reprise')
        p.set_viewport_size({'width': 390, 'height': 844})
        p.wait_for_timeout(400 * f)
        verifier(p.evaluate(Hb.SANS_DEFILEMENT), 'P122hn2 : défilement horizontal à 390 px')
        p.screenshot(path=str(Path(banc.sortie) / 'P122hn2-390.png'))
        p.set_viewport_size({'width': 1920, 'height': 1080})
        s.propre('P122hn2')
    finally:
        banc.modele.reponse = ancienne


PARCOURS = (('P122hn2', 'Nouvelle pièce : modifications préparées par l’IA et vérifiées par le code (appui recopié, montant inventé retiré), '
                        'question posée, « Reprendre ce texte » enregistré comme choix « Modifier », 390 px', p122hn2_reprise),)
