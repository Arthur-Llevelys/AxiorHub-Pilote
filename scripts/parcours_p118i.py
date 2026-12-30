"""5.6.118 (lot I, I1 et I2) : parcours P118i du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun réseau).

Page Missions, mission fictive « Prépare la note fictive DURAND » dans DOS-001 :
- I1 : la carte dit « Je prépare les documents et les brouillons pour le dossier DOS-001 » avec « Prendre en charge » ; « Ce que couvre
  l'accord » (replié) montre opérations, sources, sites exacts, fichiers, destination, budget et expiration ; un clic enregistre l'accord
  (une ligne de ``poste56109_autorisations``) ; Pause puis Reprendre (5.6.118, lot L : une seule paire, dans le pied de la mission, pour
  l'accord et la mission) : l'état affiché est celui relu par le serveur (et en base) ;
- I2 : « Échanges réellement effectués : Modèle local ; 2 registres consultés ; 1 échange incertain ; … » et « Détails des échanges »
  (heure, modèle, service, catégories, état de l'appel), d'après des échanges fictifs inscrits au journal (aucun service contacté).
1920 × 1080 et 390 px : aucun défilement horizontal ; aucune erreur JavaScript ni requête hors du banc.
"""
from datetime import datetime, timezone
import json
from pathlib import Path
import time
import uuid

import parcours_p109h as H
from parcours_delai import facteur as _facteur_delai   # noqa: E402 — 5.6.119 (lot 0, 0.9) : délais × AXIORHUB_FACTEUR_DELAI


def verifier(condition, message):
    H._nav().verifier(condition, message)


def _attendre(condition, quoi, delai=10.0):
    fin = time.monotonic() + delai * _facteur_delai()
    while True:
        valeur = condition()
        if valeur:
            return valeur
        if time.monotonic() > fin:
            raise H._nav().Echec('%s : non obtenu en %.0f s' % (quoi, delai))
        time.sleep(0.2)


def _preparer(banc, dossier):
    from agent import echanges56118 as E, missions567, poste56109
    ident = uuid.uuid4().hex
    with banc.desk() as d:
        missions567.ensure_schema(d)
        poste56109.ensure_schema(d)
        quand = datetime.now(timezone.utc).isoformat()
        d.db.execute('INSERT INTO missions_v567(id,owner,request_key,fingerprint,instruction,matter,kind,state,context,plan,exceptions,created,updated) '
                     'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)', (ident, 'cabinet', 'p118i-' + ident, 'e', 'Prépare la note fictive DURAND',
                                                           dossier, 'document', 'queued', '{}', '{}', '[]', quand, quand))
        d.db.commit()
        e = E.ouvrir(d, 'modele', 'local', modele='modele-local:8b', local=True, categories=('texte_demande', 'contenu_dossier'), mission=ident)
        e.commencer()
        e.confirmer()
        for societe in ('kervilac', 'zorval'):
            e = E.ouvrir(d, 'registre', 'registres', hote_='registre.example.test', categories=('identite_societe',), mission=ident)
            e.commencer()
            e.confirmer()
        e = E.ouvrir(d, 'registre', 'registres', hote_='registre.example.test', categories=('identite_societe',), mission=ident)
        e.commencer()
        e.issue(Exception('delai_http_depasse'))
    return ident


def _accord(banc, mission):
    with banc.desk() as d:
        row = d.db.execute("SELECT etat, nature, phrase FROM poste56109_autorisations WHERE mission=? AND nature='mission56118' ORDER BY cree_le DESC", (mission,)).fetchone()
        return dict(row) if row else None


def _prendre(banc, mission):
    """Accord enregistré par le serveur, comme pour une mission d'une version précédente."""
    from agent import accord56118 as A
    with banc.desk() as d:
        acteur = tuple(d.db.execute('SELECT owner FROM missions_v567 WHERE id=?', (mission,)).fetchone()) + ('administrateur',)
        A.prendre_en_charge(d, acteur, mission, A.empreinte(A.contenu_proposition(d, A._mission(d, acteur, mission))), 'cle-parcours-p118i-0001')      # noqa: SLF001


def _cliquer(p, action):
    with p.expect_response(lambda r: '/m56118/accord/' + action in r.url) as rep:
        p.locator('#mission115-detail [data-accord56118="%s"]' % action).first.click()
    verifier(rep.value.ok, '« %s » refusé (HTTP %d)' % (action, rep.value.status))


def _etat_mission(banc, mission):
    with banc.desk() as d:
        return d.db.execute('SELECT state FROM missions_v567 WHERE id=?', (mission,)).fetchone()[0]


def _basculer(p, action, libelle):
    """5.6.118 (lot L) : la paire unique du pied (« Pause » ou « Reprendre ») ; l'accord est changé par sa route, puis la mission relue."""
    p.wait_for_selector('#mission115-detail [data-paire118][data-accord-id]', timeout=10000)   # carte relue : la paire porte l'accord
    bouton = p.locator('#mission115-detail [data-paire118]').first
    verifier(bouton.inner_text().strip() == libelle, 'bouton de la paire : %r au lieu de « %s »' % (bouton.inner_text().strip(), libelle))
    with p.expect_response(lambda r: '/m56118/accord/' + action in r.url) as rep:
        bouton.click()
    verifier(rep.value.ok, '« %s » refusé (HTTP %d)' % (action, rep.value.status))
    p.wait_for_function("() => { const b = document.querySelector('#mission115-detail [data-paire118]'); return b && !b.disabled; }", timeout=10000)


def _defiler(loc):
    """Fait défiler jusqu'à l'élément ; le volet Missions se redessine toutes les quelques secondes (les volets ouverts le restent),
    l'élément peut donc être remplacé pendant l'action : on le cherche de nouveau."""
    for essai in range(5):
        try:
            loc.scroll_into_view_if_needed(timeout=3000)
            return
        except Exception:
            if essai == 4:
                raise
            time.sleep(0.3)


def p118i_accord_echanges(banc, s):
    p = s.page
    sortie = Path(banc.sortie)
    dossier = H._nav().MATTERS[0][0]
    mission = _preparer(banc, dossier)
    s.connecter()
    p.route('**/api440/m5680/passages', lambda route: route.fulfill(status=200, content_type='application/json', body='{"passages": []}'))
    p.set_viewport_size({'width': 1920, 'height': 1080})
    s.aller('/missions#mission-' + mission)
    p.wait_for_selector('#mission115-detail .n56118-ligne', timeout=15000)
    carte = p.locator('#mission115-detail')
    verifier('Prendre en charge' not in carte.inner_text(), '« Prendre en charge » est revenu dans la carte')      # 5.6.135 : le travail se fait sans ce clic
    ligne = carte.locator('.n56118-ligne').inner_text()
    for morceau in ('Échanges réellement effectués', 'Modèle local', '2 registres consultés', '1 échange incertain'):
        verifier(morceau in ligne, '« %s » absent de la ligne des échanges : %r' % (morceau, ligne))
    verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (1920 × 1080)')
    s.capture(sortie / 'P118i-proposition-1920.png')
    s.propre('Proposition d’accord et ligne des échanges (1920 × 1080)')

    _prendre(banc, mission)
    s.aller('/missions#mission-' + mission)
    p.reload()
    p.wait_for_selector('#mission115-detail .n56118-accord[data-etat="active"]', timeout=10000)
    a = _attendre(lambda: _accord(banc, mission), 'accord enregistré')
    verifier(a['etat'] == 'active' and a['phrase'].startswith('Je prépare'), 'accord enregistré inattendu : %s' % a)
    verifier('Accord actif' in carte.inner_text(), 'état « Accord actif » non affiché')
    detail = carte.locator('.n56118-detail').first
    verifier(not detail.evaluate('d => d.open'), 'détail de l’accord déplié par défaut')
    detail.locator('summary').click()
    vu = detail.inner_text()
    for titre in ('Opérations', 'Sources', 'Sites exacts', 'Fichiers', 'Destination des productions', 'Budget', 'Expiration'):
        verifier(titre in vu, '« %s » absent du détail de l’accord : %r' % (titre, vu[:500]))
    # 5.6.118 (lot L) : UNE paire Pause / Reprendre sur la carte (pied de la mission), qui agit sur l'accord et sur la mission ; le bloc de
    # l'accord ne garde que « Arrêter l'accord ». L'état affiché ensuite est celui relu par le serveur (et en base).
    verifier(carte.locator('.n56118-accord [data-accord56118="pause"], .n56118-accord [data-accord56118="reprendre"]').count() == 0,
             'seconde paire Pause / Reprendre dans le bloc de l’accord')
    verifier(carte.locator('[data-paire118]').count() == 1 and 'Suspendre' not in carte.inner_text(), 'paire Pause / Reprendre non unique')
    _basculer(p, 'pause', 'Pause')
    p.wait_for_selector('#mission115-detail .n56118-accord[data-etat="suspendue"]', timeout=10000)
    verifier(_accord(banc, mission)['etat'] == 'suspendue' and 'Accord en pause' in carte.inner_text(), 'pause non relue')
    verifier(_etat_mission(banc, mission) == 'paused', 'mission non mise en pause avec son accord : %s' % _etat_mission(banc, mission))
    verifier(carte.locator('[data-paire118]').count() == 1, 'paire non unique après la pause')
    _basculer(p, 'reprendre', 'Reprendre')
    p.wait_for_selector('#mission115-detail .n56118-accord[data-etat="active"]', timeout=10000)
    verifier(_accord(banc, mission)['etat'] == 'active', 'reprise non enregistrée')
    verifier(_etat_mission(banc, mission) != 'paused', 'mission restée en pause après « Reprendre »')
    s.propre('Prise en charge, pause et reprise (paire unique)')

    echanges = carte.locator('.n56118-details').first
    echanges.locator('summary').click()
    lignes = echanges.locator('li')
    verifier(lignes.count() == 4, '%d ligne(s) dans « Détails des échanges » (4 attendues)' % lignes.count())
    t = echanges.inner_text()
    for morceau in ('modele-local:8b', 'Modèle local du cabinet', 'Texte de la demande', 'Identité d’une société', 'Confirmé', 'Incertain'):
        verifier(morceau in t, '« %s » absent des détails : %r' % (morceau, t[:600]))
    for secret in ('Authorization', 'token', 'Bearer', '/v1/'):
        verifier(secret not in t, 'détail sensible affiché : %s' % secret)
    _defiler(echanges)
    s.capture(sortie / 'P118i-accord-echanges-1920.png')

    p.set_viewport_size({'width': 390, 'height': 844})
    s.aller('/missions#mission-' + mission)
    p.wait_for_selector('#mission115-detail .n56118-accord', timeout=15000)
    verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (390 px)')
    _defiler(p.locator('#mission115-detail .n56118-accord'))
    s.capture(sortie / 'P118i-accord-390.png')
    d = p.locator('#mission115-detail .n56118-details').first
    d.locator('summary').click()
    _defiler(d)
    verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal, détails ouverts (390 px)')
    s.capture(sortie / 'P118i-echanges-390.png')
    s.propre('Accord et échanges à 390 px')


PARCOURS = (('P118i', 'Missions : accord de mission (phrase, Prendre en charge, détail, pause, reprise) et échanges réellement effectués (1920, 390 px)',
             p118i_accord_echanges),)
