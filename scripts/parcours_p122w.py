"""5.6.122 (lot HV, HV12) : parcours P122w du banc ``scripts/parcours-navigateur.py`` — « Prochaines diligences d'exécution ».

Vrai navigateur, actes FICTIFS (ZORVAL c/ MARTIN, DOS-001), aucun service réel, aucun modèle. Le banc reçoit : une échéance confirmée DÉPASSÉE,
une obligation dont le départ dépend d'un événement, et un jugement déposé au dossier sans suite. Déroulé :
- Aujourd'hui : « Prochaines diligences d'exécution » — l'échéance dépassée en tête (« En retard »), puis la condition en attente de son
  événement, puis le jugement à préparer ;
- « Préparer les suites » : la suite est ouverte, les passages du dispositif sont proposés, rien n'est confirmé, aucune tâche n'est créée ;
- « L'événement est survenu » (date et source) : noté, aucune échéance calculée ;
- 390 px : aucun défilement horizontal.
Toute requête vers un autre hôte que le banc fait échouer le parcours. Captures : P122w-diligences.png, P122w-390.png.
"""
from pathlib import Path
import sys
import uuid

ROOT = Path(__file__).resolve().parent.parent


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _facteur():
    from parcours_delai import facteur
    return facteur()


def p122w_suivi(banc, s):
    sys.path.insert(0, str(ROOT / 'scripts'))
    sys.path.insert(0, str(ROOT / 'tests'))
    import parcours_p109h as H
    import test_v56122_hv12 as T
    from agent import suites56109
    from agent.index import DocumentIndex
    f = _facteur()
    dossier = next(x for x in (banc.cloud / 'Dossiers').iterdir() if x.name.startswith('DOS-001'))
    jugement = '/Dossiers/%s/Jugement fictif ZORVAL.pdf' % dossier.name
    with banc.desk() as d:
        suites56109.ensure_schema(d)
        i = DocumentIndex(d.c['state_dir'])
        from datetime import date   # 5.6.123 : Aujourd'hui ne propose que les actes récents (date du fichier lisible)
        i.db.execute('INSERT OR REPLACE INTO docs(matter,path,etag,modified,text,error) VALUES(?,?,?,?,?,?)', ('DOS-001', jugement, 'p122w', date.today().isoformat(), T.JUGEMENT, ''))
        i.db.commit()
        i.db.close()
        n = d.now()
        ids = {}
        for cle, condition, echeance, source in (('retard', '', '2026-01-15', 'protocole fictif, art. 1'), ('condition', 'À compter de la livraison du matériel', '', '')):
            sid, oid = 'su-p122w-' + cle, 'ob-p122w-' + cle
            d.db.execute('INSERT OR REPLACE INTO suites56109(id,matter,source_kind,document,document_version,libelle,cree_par,cree_le,modifie_le) VALUES(?,?,?,?,?,?,?,?,?)',
                         (sid, 'DOS-001', 'accord', '/Dossiers/%s/Protocole fictif %s.docx' % (dossier.name, cle), 'v1', 'Protocole fictif', 'cabinet', n, n))
            d.db.execute('INSERT OR REPLACE INTO suites_obligations56109(id,suite,passage,passage_type,statut,origine,condition_depart,echeance,echeance_source,cree_le,modifie_le) '
                         'VALUES(?,?,?,?,?,?,?,?,?,?,?)', (oid, sid, 'MARTIN restitue le matériel fictif (%s).' % cle, 'clause', 'confirmee', 'avocat', condition,
                                                          echeance, source, n, n))
            ids[cle] = oid
        d.db.commit()
        taches = d.db.execute('SELECT COUNT(*) FROM tasks').fetchone()[0]
    p = s.page
    p.set_viewport_size({'width': 1920, 'height': 1080})
    s.connecter()
    s.aller('/aujourdhui')
    if not p.locator('[data-hv12]').count():
        s.aller('/aujourdhui?vue=cockpit')
    bloc = p.locator('[data-hv12]')
    verifier(bloc.count() == 1, 'P122w : « Prochaines diligences d’exécution » absent d’Aujourd’hui')
    genres = bloc.evaluate("b => [...b.querySelectorAll('.hv10-item')].map(x => [...x.classList].filter(c => c.startsWith('hv12-')).join(' '))")
    verifier(genres and 'hv12-retard' in genres[0], 'P122w : l’échéance dépassée n’est pas en tête : %s' % genres)
    texte = bloc.evaluate('b => b.textContent')
    for attendu in ('En retard', 'En attente de son événement', 'Jugement fictif ZORVAL.pdf'):
        verifier(attendu in texte, 'P122w : « %s » absent' % attendu)
    bloc.screenshot(path=str(Path(banc.sortie) / 'P122w-diligences.png'))
    s.propre('diligences affichées')

    with p.expect_response(lambda r: '/m56122/suivi/preparer' in r.url, timeout=10000 * f):
        bloc.locator('[data-hv12-preparer]').first.click()
    p.wait_for_function("() => (document.querySelector('[data-hv12-statut]') || {}).textContent.includes('Suites préparées')", timeout=10000 * f)
    with banc.desk() as d:
        suite = d.db.execute('SELECT id FROM suites56109 WHERE document=?', (jugement,)).fetchone()
        verifier(suite is not None, 'P122w : suite non ouverte')
        statuts = {r[0] for r in d.db.execute('SELECT statut FROM suites_obligations56109 WHERE suite=?', (suite[0],))}
        verifier(statuts == {'proposee'}, 'P122w : obligations confirmées sans l’avocat : %s' % statuts)
        verifier(d.db.execute('SELECT COUNT(*) FROM tasks').fetchone()[0] == taches, 'P122w : tâche créée sans contrôle')
    s.propre('suites préparées')

    item = bloc.locator('li', has=p.locator('[data-hv12-survenu="%s"]' % ids['condition']))
    item.locator('summary', has_text='L’événement est survenu').click()
    item.locator('input[name="jour"]').fill('2026-12-10')
    item.locator('input[name="source"]').fill('Procès-verbal de livraison fictif')
    with p.expect_response(lambda r: '/m56122/suivi/survenu' in r.url, timeout=10000 * f):
        item.locator('button[type="submit"]').click()
    p.wait_for_function("() => (document.querySelector('[data-hv12-statut]') || {}).textContent.includes('Événement noté')", timeout=10000 * f)
    with banc.desk() as d:
        o = d.db.execute('SELECT fait_generateur, echeance FROM suites_obligations56109 WHERE id=?', (ids['condition'],)).fetchone()
        verifier(o[0].startswith('2026-12-10') and o[1] == '', 'P122w : événement non noté ou échéance calculée : %s' % (tuple(o),))
    s.propre('événement noté')

    p.set_viewport_size({'width': 390, 'height': 844})
    p.wait_for_timeout(400 * f)
    verifier(p.evaluate(H.SANS_DEFILEMENT), 'P122w : défilement horizontal à 390 px')
    p.screenshot(path=str(Path(banc.sortie) / 'P122w-390.png'))
    p.set_viewport_size({'width': 1920, 'height': 1080})
    with banc.desk() as d:   # le banc reste propre pour les parcours suivants
        d.db.execute("UPDATE suites56109 SET etat='close' WHERE id LIKE 'su-p122w-%' OR document=?", (jugement,))
        d.db.commit()
    s.propre('P122w')


PARCOURS = (('P122w', 'Prochaines diligences d’exécution : échéance dépassée en tête, condition en attente de son événement, jugement à préparer ; '
                      'suites préparées sans confirmation ni tâche, événement noté sans date calculée, 390 px', p122w_suivi),)
