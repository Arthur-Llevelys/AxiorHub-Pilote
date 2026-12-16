"""5.6.122 (lot HN) : parcours P122hn du banc ``scripts/parcours-navigateur.py`` — contrôle approfondi en quatre étapes.

Vrai navigateur, contrat FICTIF (ZORVAL / KERVILAC, DOS-001), modèle SIMULÉ du banc (serveur de bouclage), aucun service réel. Déroulé :
- refus noté : « L’Exploitant peut céder la licence à toute entité concurrente. » ; le contrat revenu le reformule (« Les rivaux du
  secteur sont admis comme bénéficiaires du droit d’usage. ») : l'examen par les mots ne le voit pas ;
- « Lancer le contrôle approfondi » : la file exécute les quatre étapes ; la reformulation est retrouvée (citation vérifiée), les
  arguments de l'autre partie et la recommandation s'affichent, avec rédaction alternative et message au confrère à copier ; une
  affirmation inexacte du modèle est écartée et comptée ;
- 390 px : aucun défilement horizontal.
Toute requête vers un autre hôte que le banc fait échouer le parcours. Captures : P122hn-resultat.png, P122hn-390.png.
"""
import json
from pathlib import Path
import sys
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parent.parent
REFUS = 'L’Exploitant peut céder la licence à toute entité concurrente.'
REFORMULE = 'Les rivaux du secteur sont admis comme bénéficiaires du droit d’usage.'


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _facteur():
    from parcours_delai import facteur
    return facteur()


def reponse_quatre_etapes(corps):
    """Réponses du modèle simulé pour chaque étape (selon la consigne système)."""
    from agent import conduite56122 as H
    messages = corps.get('messages') or []
    systeme = ' '.join(str(m.get('content') or '') for m in messages if m.get('role') == 'system')   # la chaîne d'appel ajoute ses consignes
    brut = str(messages[-1].get('content') or '') if messages else ''
    try:
        contexte = json.loads(brut[brut.find('{'):brut.rfind('}') + 1])
    except ValueError:
        contexte = {}
    if H.SYSTEME_SEMANTIQUE[:60] in systeme:
        blocs = {p['texte']: p['bloc'] for p in contexte.get('paragraphes') or []}
        pid = (contexte.get('positions') or [{}])[0].get('id', '')
        if REFORMULE not in blocs:
            return json.dumps({'rapprochements': []})
        return json.dumps({'rapprochements': [
            {'position': pid, 'bloc': blocs[REFORMULE], 'citation': 'rivaux du secteur sont admis comme bénéficiaires', 'relation': 'reprend',
             'explication': 'Des rivaux du secteur sont des entités concurrentes ; le droit d’usage équivaut à la licence refusée.'},
            {'position': pid, 'bloc': blocs[REFORMULE], 'citation': 'phrase absente du contrat', 'relation': 'reprend'}]})
    if H.SYSTEME_CONTRADICTOIRE[:60] in systeme:
        pid = (contexte.get('points') or [{}])[0].get('id', '')
        return json.dumps({'points': [{'id': pid, 'arguments_adverses': ['Un droit d’usage n’est pas une cession de la licence.'],
                                       'faiblesses': ['Le refus noté vise la cession, pas l’usage.']}]})
    if H.SYSTEME_RECOMMANDATION[:60] in systeme:
        pid = (contexte.get('points') or [{}])[0].get('id', '')
        return json.dumps({'recommandations': [{'id': pid, 'decision': 'maintenir_refus', 'motif': 'La clause 14 produit l’effet de la clause refusée.',
                                                'redaction_alternative': 'Aucune entreprise exerçant une activité concurrente ne peut bénéficier du droit d’usage.',
                                                'message_confrere': 'Cher Confrère, la clause 14 reprend sous une autre forme un point que nous avions refusé.'}]})
    return 'Réponse fictive du banc.'


def p122hn_conduite(banc, s):
    sys.path.insert(0, str(ROOT / 'scripts'))
    sys.path.insert(0, str(ROOT / 'tests'))
    import parcours_p109h as Hb
    import test_v56122_hv11 as T
    from agent import negociation56122 as N
    from agent.index import DocumentIndex
    f = _facteur()
    dossier = next(x for x in (banc.cloud / 'Dossiers').iterdir() if x.name.startswith('DOS-001'))
    envoye, revenu = 'Licence fictive ZORVAL v2.docx', 'Licence fictive ZORVAL v2 - retour KERVILAC.docx'
    (dossier / envoye).write_bytes(T.docx(T.V3))
    (dossier / revenu).write_bytes(T.docx(T.V3[:8] + ['Article 14 — Bénéficiaires', REFORMULE] + T.V3[8:]))
    chemin = '/Dossiers/%s/%s' % (dossier.name, revenu)
    with banc.desk() as d:
        i = DocumentIndex(d.c['state_dir'])
        for nom in (envoye, revenu):
            i.db.execute('INSERT OR REPLACE INTO docs(matter,path,etag,modified,text,error) VALUES(?,?,?,?,?,?)',
                         ('DOS-001', '/Dossiers/%s/%s' % (dossier.name, nom), 'e-' + nom[-8:], '', 'licence fictive', ''))
        i.db.commit()
        i.db.close()
        N.noter(d, (banc.ident, 'administrateur'), 'DOS-001', 'refus', 'Cession à un concurrent', REFUS)
    ancienne = banc.modele.reponse
    banc.modele.reponse = reponse_quatre_etapes
    try:
        p = s.page
        p.set_viewport_size({'width': 1920, 'height': 1080})
        s.connecter()
        s.aller('/documents/edit?' + urlencode({'vue': 'negociation', 'path': chemin, 'matter': 'DOS-001'}))
        p.wait_for_selector('[data-hn122-lancer]', timeout=15000 * f)
        p.locator('[data-ng122-examiner] select[name="reference"]').select_option(label=envoye)
        p.locator('[data-ng122-examiner] button[type="submit"]').click()
        p.wait_for_selector('[data-ng122-resultat] .ng122-resume', timeout=15000 * f)
        verifier('réapparaît' not in p.inner_text('[data-ng122-resultat]'), 'P122hn : l’examen par les mots ne devrait pas voir la reformulation')
        with p.expect_response(lambda r: r.url.endswith('/m56122/conduite/lancer'), timeout=20000 * f) as rep:
            p.click('[data-hn122-lancer]')
        verifier(rep.value.ok, 'P122hn : lancement refusé (%s)' % rep.value.status)
        verifier(banc.travailler() >= 1, 'P122hn : aucun travail exécuté par la file')
        with banc.desk() as d:
            ligne = d.db.execute('SELECT etat, erreur FROM hn_travaux ORDER BY cree DESC LIMIT 1').fetchone()
        verifier(ligne and ligne['etat'] == 'pret', 'P122hn : travail non abouti : %s' % (dict(ligne) if ligne else 'absent'))
        p.wait_for_selector('[data-hn122-resultat] .hn122-reco', timeout=20000 * f)
        texte = p.inner_text('[data-hn122]')
        for attendu in ('Reprend le refus sous une autre formulation', 'rivaux du secteur sont admis comme bénéficiaires', REFUS,
                        'Ce que soutiendrait l’autre partie', 'Recommandation : Maintenir le refus', 'Rédaction alternative',
                        'Projet de message au confrère', '1 affirmation(s) de l’IA écartée(s)'):
            verifier(attendu in texte, 'P122hn : « %s » absent du résultat : %s' % (attendu, texte[:500]))
        verifier(p.locator('[data-hn122-etapes] li[data-faite]').count() == 4, 'P122hn : les quatre étapes ne sont pas marquées faites')
        verifier(not p.locator('[data-hn122-arreter]').is_visible(), 'P122hn : « Arrêter » visible alors que le travail est terminé')
        p.locator('[data-hn122]').screenshot(path=str(Path(banc.sortie) / 'P122hn-resultat.png'))
        s.propre('contrôle approfondi terminé')
        p.set_viewport_size({'width': 390, 'height': 844})
        p.wait_for_timeout(400 * f)
        verifier(p.evaluate(Hb.SANS_DEFILEMENT), 'P122hn : défilement horizontal à 390 px')
        p.screenshot(path=str(Path(banc.sortie) / 'P122hn-390.png'))
        p.set_viewport_size({'width': 1920, 'height': 1080})
        s.propre('P122hn')
    finally:
        banc.modele.reponse = ancienne


PARCOURS = (('P122hn', 'Contrôle approfondi en quatre étapes : reformulation d’un refus retrouvée par l’IA et vérifiée, arguments adverses, '
                       'recommandation avec rédaction alternative et message au confrère, affirmation inexacte écartée, 390 px', p122hn_conduite),)
