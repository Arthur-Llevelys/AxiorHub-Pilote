"""5.6.122 (lot HV, HV10) : parcours P122u du banc ``scripts/parcours-navigateur.py`` — « Travail à reprendre ».

Vrai navigateur, données fictives (DOS-001, ZORVAL), aucun service réel, aucun modèle. Le banc reçoit trois interruptions : une relecture
approfondie demandée par l'avocat et coupée par un redémarrage, un envoi au résultat incertain, un travail bloqué faute de moteur d'IA.
Déroulé :
- Aujourd'hui › « Reprendre là où j'en étais » : « Travail à reprendre », l'envoi incertain en tête (jamais relancé : aucun bouton de
  relance), puis les travaux interrompus avec leur explication ;
- « Reprendre » sur le travail interrompu : relancé une fois, l'élément disparaît ; un second appel ne crée aucun doublon ;
- 390 px : aucun défilement horizontal ; thème sombre lisible.
Toute requête vers un autre hôte que le banc fait échouer le parcours. Captures : P122u-reprendre.png, P122u-390.png.
"""
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parent.parent


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _facteur():
    from parcours_delai import facteur
    return facteur()


def p122u_continuite(banc, s):
    sys.path.insert(0, str(ROOT / 'scripts'))
    sys.path.insert(0, str(ROOT / 'tests'))
    import parcours_p109h as H
    from agent import continuite56122 as C, envoi56106 as E
    f = _facteur()
    p = s.page
    p.set_viewport_size({'width': 1920, 'height': 1080})
    s.connecter()
    s.aller('/dossier?id=DOS-001')   # le point de reprise enregistre le compte de la requête : l'envoi d'essai est à son nom
    with banc.desk() as d:
        from agent import reprise5657
        reprise5657.ensure_schema(d)
        compte = d.db.execute("SELECT owner FROM p57_trail WHERE kind='dossier' ORDER BY at DESC LIMIT 1").fetchone()
        verifier(compte is not None, 'P122u : compte de la session introuvable')
        compte = compte[0]
        E.ensure_schema(d)
        jobs = {}
        for cle, erreur in (('interrompu', C.INTERROMPU), ('sans_ia', 'moteur_ollama_injoignable')):
            jid = d.enqueue('relecture_adverse56122', {'relecture': 'p122u-' + cle, 'matter': 'DOS-001'}, origin='user')
            d.db.execute("UPDATE jobs SET status='error', finished=?, result=? WHERE id=?", (d.now(), json.dumps({'erreur': erreur}), jid))
            jobs[cle] = jid
        t = time.time()
        d.db.execute('INSERT OR REPLACE INTO envoi_file56106(id,owner,uid,validity,fingerprint,matter,genre,prevu,depart,apercu,etat,motif,cree,maj) '
                     'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)', ('p122u', compte, '1', '7', 'f', 'DOS-001', 'differe', t, t,
                                                              json.dumps({'objet': 'Conclusions fictives ZORVAL'}), 'a_verifier', 'smtp_envoi_incertain', t, t))
        d.db.commit()
    s.aller('/aujourdhui')
    if not p.locator('[data-hv10]').count():
        s.aller('/aujourdhui?vue=cockpit')
    bloc = p.locator('[data-hv10]')
    verifier(bloc.count() == 1, 'P122u : « Travail à reprendre » absent d’Aujourd’hui')
    items = bloc.locator('.hv10-item')
    verifier(items.count() >= 3, 'P122u : %d élément(s) seulement : %s' % (items.count(), bloc.evaluate("b => [...b.querySelectorAll('.hv10-item')].map(x => x.dataset.hv10Ref).join(', ') + ' | ' + (b.closest('details') ? 'replie' : 'ouvert')")))
    premier = items.first
    verifier('hv10-envoi' in premier.get_attribute('class'), 'P122u : l’envoi incertain n’est pas en tête')
    verifier('jamais renvoyé automatiquement' in premier.inner_text(), 'P122u : l’envoi incertain ne dit pas qu’il ne sera pas relancé')
    verifier(premier.locator('[data-hv10-reprendre]').count() == 0, 'P122u : un bouton de relance est proposé pour un envoi incertain')
    texte = bloc.inner_text()
    for attendu in ('Interrompu par un redémarrage', 'Aucun moteur d’IA joignable', 'Réglages de l’IA'):
        verifier(attendu in texte, 'P122u : « %s » absent' % attendu)
    bloc.screenshot(path=str(Path(banc.sortie) / 'P122u-reprendre.png'))
    s.capture(Path(banc.sortie) / 'P122u-aujourdhui.png')
    s.propre('travail à reprendre affiché')

    bouton = bloc.locator('[data-hv10-reprendre="%d"]' % jobs['interrompu'])
    with p.expect_response(lambda r: '/m56122/continuite/reprendre' in r.url, timeout=10000 * f):
        bouton.click()
    p.wait_for_function("() => (document.querySelector('[data-hv10-statut]') || {}).textContent.includes('Relancé')", timeout=10000 * f)
    verifier(bloc.locator('[data-hv10-ref="job:%d"]' % jobs['interrompu']).is_hidden(), 'P122u : le travail repris reste affiché')
    with banc.desk() as d:
        lien = d.db.execute('SELECT nouveau FROM hv10_reprises WHERE job=?', (jobs['interrompu'],)).fetchone()
        verifier(lien is not None, 'P122u : reprise non enregistrée')
        avant = d.db.execute("SELECT COUNT(*) FROM jobs WHERE kind='relecture_adverse56122'").fetchone()[0]
        verifier(C.reprendre(d, (compte, 'administrateur'), jobs['interrompu'])['job'] == lien[0], 'P122u : second appel → autre travail')
        verifier(d.db.execute("SELECT COUNT(*) FROM jobs WHERE kind='relecture_adverse56122'").fetchone()[0] == avant, 'P122u : doublon créé')
    s.propre('travail repris une fois')

    s.aller('/aujourdhui')
    if not p.locator('[data-hv10]').count():
        s.aller('/aujourdhui?vue=cockpit')
    verifier(p.locator('[data-hv10-ref="job:%d"]' % jobs['interrompu']).count() == 0, 'P122u : le travail repris réapparaît après rechargement')
    p.set_viewport_size({'width': 390, 'height': 844})
    p.wait_for_timeout(400 * f)
    verifier(p.evaluate(H.SANS_DEFILEMENT), 'P122u : défilement horizontal à 390 px')
    p.screenshot(path=str(Path(banc.sortie) / 'P122u-390.png'))
    p.set_viewport_size({'width': 1920, 'height': 1080})
    p.emulate_media(color_scheme='dark')
    p.wait_for_timeout(300 * f)
    couleur = p.evaluate("() => getComputedStyle(document.querySelector('.hv10-explication')).color")
    fond = p.evaluate("() => getComputedStyle(document.querySelector('.hv10-item')).backgroundColor")
    verifier(couleur != fond, 'P122u : explication illisible en thème sombre (%s sur %s)' % (couleur, fond))
    p.emulate_media(color_scheme='light')
    with banc.desk() as d:   # le banc reste propre pour les parcours suivants
        d.db.execute("UPDATE envoi_file56106 SET masque=1 WHERE id='p122u'")
        d.db.commit()
    s.propre('P122u')


PARCOURS = (('P122u', 'Travail à reprendre : interruptions réunies dans Aujourd’hui (envoi incertain en tête, jamais relancé ; travail interrompu ; IA '
                      'indisponible), reprise d’un clic sans doublon, 390 px, sombre', p122u_continuite),)
