"""5.6.118 (lot H, H1 et H3) : parcours P118w du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun réseau).

Lecteur commun « À relire », sans nouvel écran : un projet de réponse du dossier DOS-001 cite une pièce indexée (passage à la page 2) et une
pièce d'un autre dossier (refusée, jamais montrée). Sous l'action principale, la raison immédiate ; « Pourquoi cette proposition ? » déplie les
éléments déterminants, la décision attendue et le nombre de sources retirées ; « Ouvrir le passage » relit les droits par la route existante.
Entre la ligne d'informations et le corps, la carte « Informations à compléter » : adresse de facturation (lacune de la mémoire du dossier,
rattachée à la clé du registre) « Indispensable pour cette étape », question ouverte en suggestions-boutons et champ libre ; une réponse saisie
retire la question de la carte sans recharger la page. 1920 × 1080 et 390 px : barre de décision visible, aucun défilement horizontal ;
aucune erreur JavaScript ni requête hors du banc.
"""
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import uuid

import parcours_p109h as H

CLAUSE = 'En cas de changement de contrôle de la société KERVILAC, le contrat pourra être résilié par ZORVAL avec un préavis de trois mois.'
TEXTE = ('[Page 1]\nContrat de distribution entre la société KERVILAC et la société ZORVAL.\nArticle 1 — Objet : distribution exclusive des produits.\n'
         '[Page 2]\nArticle 7 — Changement de contrôle.\n' + CLAUSE + '\n')
SECRET = 'Stratégie confidentielle de ZORVAL : renoncer à la clause pénale si la négociation aboutit.'


def verifier(condition, message):
    H._nav().verifier(condition, message)


def _preparer(banc):
    from agent import decision56109, memoire5651, relecture56100 as rl
    from agent.common import load_matters, private_json
    from agent.index import DocumentIndex
    nav = H._nav()
    with banc.desk() as d:
        dossiers = {str(m['id']): m['path'] for m in load_matters(d.c)}
        mid, autre = nav.MATTERS[0][0], nav.MATTERS[2][0]
        contrat = dossiers[mid] + '/Contrat KERVILAC.pdf'
        cache = dossiers[autre] + '/Note ZORVAL.pdf'
        index = DocumentIndex(d.c['state_dir'])
        try:
            for m, chemin, texte in ((mid, contrat, TEXTE), (autre, cache, '[Page 1]\n' + SECRET + '\n')):
                index.remove(m, chemin)
                index.db.execute('INSERT INTO docs VALUES(?,?,?,?,?,?)', (m, chemin, '"v1"', '2026-11-20', texte, ''))
            index.db.commit()
        finally:
            index.db.close()
        k = hashlib.sha256(b'p118w-1').hexdigest()
        cree = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
        data = {'result': {'body': 'Bonjour Maître,\n\nLa clause de changement de contrôle permet à ZORVAL de résilier avec un préavis de trois mois.\n\n'
                                   'Bien à vous.', 'requires_decision': True, 'limits': ['À relire.'], 'thinking': 'raisonnement du modèle (jamais montré)'},
                'verification': None, 'matter': mid, 'matter_path': '', 'key': k, 'source_hash': 'h', 'created_at': cree,
                'recipients': ['durand@example.test'],
                'sources': [{'id': 'incoming', 'title': 'Courriel reçu'},
                            {'kind': 'document', 'path': contrat, 'etag': '"v1"', 'excerpt': CLAUSE, 'page': 2, 'confidence': 0.91},
                            {'kind': 'document', 'path': cache, 'etag': '"v1"', 'excerpt': SECRET}]}
        private_json(Path(d.c['state_dir']) / 'reports' / (k + '.json'),
                     {'subject': 'Clause de changement de contrôle (fictif)', 'sender': 'durand@example.test', 'matter': mid, 'received_at': cree})
        d.db.execute('INSERT OR REPLACE INTO manual_drafts VALUES(?,?,?)', (k, json.dumps(data), cree))
        d.db.commit()
        ident = rl.projeter_cle(d, k)
        memoire5651.open_gap(d, mid, 'Adresse de facturation du client', 'Réponse au courriel', steps=['courriel'])
        decision56109.ensure_schema(d)
        d.db.execute("INSERT OR IGNORE INTO decision_questions56109(id,mission,champ,revision,dossier,owner,question,options,version,etat,cree_le,maj_le) "
                     "VALUES(?,?,?,?,?,?,?,?,1,'ouverte',?,?)", (uuid.uuid4().hex, 'p118w', 'objectif', '1', mid, 'cabinet', decision56109.QUESTIONS['objectif'],
                                                                 json.dumps([{'id': 'autre', 'libelle': 'Autre'}, {'id': 'inconnu', 'libelle': 'Je ne sais pas'}]),
                                                                 cree, cree))
        d.db.commit()
    return ident


def _ouvrir(s, p, ident):
    s.aller('/a-relire?item=' + ident)
    p.wait_for_function("() => { const t = document.querySelector('[data-ax100-texte]'); return t && t.value && t.value.length > 20; }", timeout=15000)
    p.wait_for_function("() => { const b = document.querySelector('[data-ax118-pourquoi]'); return b && !b.hidden; }", timeout=10000)


def p118w_lecteur(banc, s):
    p = s.page
    sortie = Path(banc.sortie)
    ident = _preparer(banc)
    s.connecter()
    p.set_viewport_size({'width': 1920, 'height': 1080})
    _ouvrir(s, p, ident)
    raison = p.locator('[data-ax118-raison]').inner_text()
    verifier('Des informations indispensables manquent' in raison, 'raison immédiate inattendue : %r' % raison)   # l'adresse manque : raison la plus urgente
    carte = p.locator('[data-ax118-completer]')
    verifier(carte.is_visible(), 'carte « Informations à compléter » absente')
    texte_carte = carte.inner_text()
    verifier('Informations à compléter' in texte_carte and 'Indispensable pour cette étape' in texte_carte and 'Adresse du client' in texte_carte,
             'carte incomplète : %r' % texte_carte[:600])
    verifier(carte.locator('.ax118-suggestion', has_text='Je ne sais pas').count() == 1, 'suggestion en bouton absente')
    verifier(carte.locator('.ax118-libre input, .ax118-libre textarea').count() >= 2, 'champ libre absent')
    haut = p.evaluate("""() => { const c = document.querySelector('[data-ax118-completer]'), m = document.querySelector('[data-ax100-meta]'),
        corps = document.querySelector('[data-ax100-corps]'); return [m.getBoundingClientRect().bottom <= c.getBoundingClientRect().top + 1,
        c.getBoundingClientRect().bottom <= corps.getBoundingClientRect().top + 1]; }""")
    verifier(haut == [True, True], 'la carte n’est pas entre la ligne d’informations et le corps : %r' % haut)
    p.locator('[data-ax118-details] > summary').click()
    detail = p.locator('[data-ax118-detail]').inner_text()
    verifier('Contrat KERVILAC.pdf' in detail and 'p. 2' in detail and '1 source(s) retirée(s)' in detail, 'détail « Pourquoi » inattendu : %r' % detail[:800])
    verifier('Décision attendue' in detail and 'Valider, modifier ou écarter ce projet de réponse.' in detail, 'décision attendue absente : %r' % detail[:800])
    page = p.content()
    verifier('Stratégie confidentielle' not in page and 'Note ZORVAL' not in page and 'raisonnement du modèle' not in page and '91 %' not in page,
             'texte refusé ou raisonnement montré dans la page')
    p.locator('.ax118-ouvrir').first.click()
    p.wait_for_function("() => { const z = document.querySelector('.ax118-lu'); return z && z.textContent && z.textContent !== 'Chargement…'; }", timeout=10000)
    lu = p.locator('.ax118-lu').first.inner_text()
    verifier('changement de contrôle' in lu.lower() or 'version' in lu.lower(), 'passage non relu par la route existante : %r' % lu[:400])
    barre = p.evaluate("""() => { const b = document.querySelector('[data-ax100-actions] [data-ax115-principales]'); const r = b.getBoundingClientRect();
        return {haut: r.top, bas: r.bottom, h: innerHeight}; }""")
    verifier(barre['bas'] <= barre['h'] + 1 and barre['haut'] >= 0, 'actions principales hors de l’écran : %r' % barre)
    verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (1920 × 1080)')
    s.capture(sortie / 'P118w-lecteur-1920.png')
    s.propre('Lecteur : « Pourquoi » et « Informations à compléter » (1920 × 1080)')

    # réponse libre à l'adresse : la question quitte la carte sans rechargement ; elle n'est plus demandée à la réouverture
    navigations = p.evaluate("performance.getEntriesByType('navigation').length")
    champ = carte.locator('.ax118-champ', has_text='Adresse du client')
    champ.locator('.ax118-libre input, .ax118-libre textarea').fill('12 rue des Lilas, 75000 Valbrune')
    champ.locator('.ax118-enregistrer').click()
    p.wait_for_function("() => !Array.from(document.querySelectorAll('[data-ax118-completer] .ax118-champ')).some(x => x.textContent.includes('Adresse du client'))",
                        timeout=10000)
    verifier(p.evaluate("performance.getEntriesByType('navigation').length") == navigations, 'page rechargée pour enregistrer la réponse')
    with banc.desk() as d:
        rang = d.db.execute('SELECT champ, portee, module FROM completer56118_reponses').fetchall()
        lacune = d.db.execute("SELECT state FROM d51_gaps WHERE expected='Adresse de facturation du client'").fetchone()
    verifier([tuple(r)[:2] for r in rang] == [('client_adresse', 'dossier')] and rang[0][2] in ('questionnaire', 'lacune') and lacune[0] == 'resolue',
             'réponse mal enregistrée : %r %r' % ([tuple(r) for r in rang], lacune))
    s.propre('Carte : réponse enregistrée')

    p.set_viewport_size({'width': 390, 'height': 844})
    _ouvrir(s, p, ident)
    verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (390 px)')
    large = p.evaluate("() => { const l = document.querySelector('[data-ax100-lecteur]'); return [l.scrollWidth, l.clientWidth, innerWidth]; }")
    verifier(large[0] <= large[1] + 1 and large[1] <= large[2], 'le lecteur déborde à 390 px : %r' % large)   # la raison sur une ligne n'élargit rien
    texte = p.locator('[data-ax118-completer]').inner_text() if p.locator('[data-ax118-completer]').is_visible() else ''
    verifier('Adresse du client' not in texte, 'adresse redemandée après la réponse : %r' % texte[:400])
    raison = p.locator('[data-ax118-raison]').inner_text()
    verifier('Certaines sources ne sont plus vérifiables' in raison, 'raison après la réponse : %r' % raison)   # plus rien d'indispensable : la source refusée est dite
    p.locator('[data-ax118-details] > summary').click()
    s.capture(sortie / 'P118w-lecteur-390.png')
    s.propre('Lecteur à 390 px')


PARCOURS = (('P118w', 'Lecteur commun : « Pourquoi cette proposition ? » (passages relus, source refusée, aucun %), carte « Informations à compléter » '
                      '(étape, suggestions, champ libre, réponse sans rechargement), 1920 et 390 px', p118w_lecteur),)
