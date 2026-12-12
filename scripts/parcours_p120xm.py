"""5.6.120 (lot MM, MM3) : parcours P120xm du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun service réel).

Deux des vingt modèles métier (expérimentaux) lancés depuis les deux entrées communes, sans nouvelle page :
- **Produire** (``/production?dossier=DOS-001``, famille « Missions guidées ») : « Travail : rupture et prud’hommes » → carte de la mission
  dans Missions, badge « Expérimental », questions indispensables remplies dans la carte (boutons et champs) → calculs prud’homaux faits par
  le code (ancienneté exacte, préavis, cellules « à renseigner par l’avocat » sans valeur supposée), tableau des demandes, note d’options →
  « Travaux prêts », validation par l’empreinte, rien d’envoyé ;
- **fiche du dossier** (Travail › « Missions guidées » › « Modèles expérimentaux (20) ») : « Immobilier : désordres après travaux » avec un
  document coché → index avec cote et date relevée, preuve rattachée à la pièce (« PV de reception.txt (D1) ») → « Travaux prêts ».
Puis 390 px (carte et fiche du dossier, sans défilement horizontal). Aucune messagerie n'est touchée (aucune action de ces modèles ne dépose de
brouillon) ; toute requête du navigateur vers un hôte autre que la machine locale fait échouer le parcours.
Captures : P120xm-produire-1920.png, P120xm-prudhommes-1920.png, P120xm-dossier-1920.png, P120xm-desordres-1920.png, P120xm-390.png,
P120xm-dossier-390.png.
"""
from pathlib import Path
from urllib.parse import urlparse

import parcours_p109h as H

DOSSIER = '/Dossiers/DOS-001 - DURAND c. MARTIN'
PV = DOSSIER + '/10_Pieces/PV de reception.txt'
LOCAUX = ('127.0.0.1', 'localhost', '::1', '[::1]')
REPONSES = {
    'travail_prudhommes': {'client_qualite': 'Salarié', 'date_entree': '2015-03-01', 'date_sortie': '2025-09-15', 'salaire_reference': '3000',
                           'preavis_effectue': 'Préavis non exécuté ni payé', 'motif_rupture': 'Licenciement pour motif personnel', 'phase': 'Conciliation',
                           'demandes': 'Indemnité de licenciement ; code du travail ; Contrat ; voir calculs ; contestée'},
    'immobilier_desordres': {'client_qualite': 'Maître d’ouvrage', 'voie': 'Amiable d’abord',
                             'desordres': 'Infiltration en toiture ; PV de reception ; Couvreur KERVILAC ; Reprise de la toiture ; Déclaration à faire'},
}


def verifier(condition, message):
    H._nav().verifier(condition, message)


def _facteur():
    from parcours_delai import facteur
    return facteur()


def _texte(p, sel):
    return p.evaluate('(s) => (document.querySelector(s) || {}).innerText || ""', sel)


def _mission(banc, ident):
    from agent import modeles_mission56120 as MM
    with banc.desk() as d:
        row = MM._row(d, ident)
        verifier(row is not None, 'mission %s absente de la base' % ident)
        return MM._charger(row)


def _poster(p, locator, route, delai):
    with p.expect_response(lambda r: route in r.url, timeout=delai) as rep:
        locator.click()
    verifier(rep.value.ok, '%s refusée (HTTP %d)' % (route, rep.value.status))
    p.wait_for_timeout(300)
    return rep.value.json()


def _remplir(p, detail, modele, delai):
    """Répond dans la carte aux questions indispensables (boutons pour les choix, champs pour le reste), tour par tour, jusqu'à « Travaux prêts »."""
    out = None
    for _tour in range(6):
        questions = p.locator(detail + ' .mm120-question[data-indispensable="1"]')
        n = questions.count()
        if not n:
            break
        for i in range(n):
            q = questions.nth(i)
            champ = q.get_attribute('data-champ')
            valeur = REPONSES[modele].get(champ)
            options = q.locator('.mm120-option')
            if options.count():
                cible = options.filter(has_text=valeur) if valeur else options.first
                (cible.first if cible.count() else options.first).click()
            else:
                q.locator('.mm120-entree').first.fill(valeur or 'Élément fictif KERVILAC')
        out = _poster(p, p.locator(detail + ' .mm120-enregistrer').first, '/m56120/mm/repondre', delai * 4)
        p.wait_for_timeout(300)
    return out


def _lancement(p, bouton, delai):
    with p.expect_response(lambda r: '/m56120/mm/lancer' in r.url, timeout=delai * 4) as rep:
        with p.expect_navigation(timeout=delai * 4):
            bouton.click()
    verifier(rep.value.ok, 'lancement refusé (HTTP %d)' % rep.value.status)


def _choisir(p, ident, delai):
    """La page Missions garde la mission choisie dans la session : si l'ancre « #mission-… » n'a pas été suivie, la mission est choisie dans la
    liste (même objet, même identifiant)."""
    ligne = '#mission567-list li[data-mission-id="%s"] .mission115-choisir' % ident
    p.wait_for_selector(ligne, state='attached', timeout=delai)
    p.wait_for_timeout(500)
    if not p.locator('#mission115-detail .mission567-card[data-mission-id="%s"]' % ident).count():
        p.locator(ligne).scroll_into_view_if_needed()
        p.locator(ligne).click()


def _derniere(banc, modele):
    with banc.desk() as d:
        r = d.db.execute('SELECT id FROM modeles_mission56120 WHERE modele=? ORDER BY cree_le DESC LIMIT 1', (modele,)).fetchone()
    verifier(r is not None, 'mission « %s » absente de la base' % modele)
    return 'mm120-' + r['id']


def p120xm_modeles_metier(banc, s):
    from agent import cabinet_profile5689 as CP, dossiers5697 as D, modele5651
    p = s.page
    sortie = Path(banc.sortie)
    delai = int(30000 * _facteur())
    exterieurs = []
    p.on('request', lambda r: exterieurs.append(r.url) if urlparse(r.url).scheme in ('http', 'https', 'ws', 'wss')
         and (urlparse(r.url).hostname or '') not in LOCAUX else None)
    f = banc.cloud / PV.lstrip('/')
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes('PROCÈS-VERBAL DE RÉCEPTION\nRéception prononcée le 12/03/2026 avec réserves.\nLevée des réserves prévue le 1er avril 2026.'.encode('utf-8'))
    with banc.desk() as d:
        D.migrer(d, ('cabinet', 'administrateur'), simulation=False)
        profil = CP.lire(d)
        CP.enregistrer(d, 'cabinet', 'administrateur', {'revision': profil['revision'], 'nom_cabinet': 'Cabinet Valbrune', 'barreau': 'Valbrune',
                                                        'adresse': '3 place du Palais, Valbrune'})
        modele5651.ensure_schema(d)
        d.db.execute("INSERT OR IGNORE INTO d51_documents(matter,path,name,nature,updated) VALUES('DOS-001',?,?,'piece','2026-12-03')", (PV, Path(PV).name))
        d.db.commit()

    # ------------------------------------------------------------------ 1. Produire : « Travail : rupture et prud’hommes »
    p.set_viewport_size({'width': 1920, 'height': 1080})
    s.connecter()
    s.aller('/production?dossier=DOS-001')
    carte = p.locator('.mm120-famille li[data-carte="mm-travail_prudhommes"]')
    verifier(carte.count() == 1, 'carte « Travail : rupture et prud’hommes » absente de Produire')
    verifier('Expérimental' in carte.inner_text(), 'badge « Expérimental » absent de la carte de Produire')
    verifier(p.locator('.mm120-famille [data-mm120-lancer]').count() >= 23, 'les vingt modèles métier ne sont pas tous proposés dans Produire')
    verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (Produire, 1920 px)')
    carte.scroll_into_view_if_needed()
    s.capture(sortie / 'P120xm-produire-1920.png')
    s.propre('Produire : famille « Missions guidées », vingt modèles expérimentaux')
    _lancement(p, carte.locator('[data-mm120-lancer]'), delai)
    ident = _derniere(banc, 'travail_prudhommes')
    detail = '#mission115-detail .mission567-card[data-mission-id="%s"] .mm120-carte' % ident
    p.wait_for_selector(detail + ' .mm120-manque', timeout=delai)
    texte = _texte(p, detail)
    for morceau in ('Travail : rupture et prud’hommes', 'Expérimental', 'Objectif', 'Ce qui manque', 'Travaux prêts', 'Prochaine action', 'Indispensable pour'):
        verifier(morceau in texte, '« %s » absent de la carte : %r' % (morceau, texte[:1500]))
    verifier(_mission(banc, ident)['origine'] == 'produire', 'origine « Produire » non enregistrée')
    out = _remplir(p, detail, 'travail_prudhommes', delai)
    v = (out or {}).get('modele120') or {}
    verifier(v.get('etat') == 'a_valider', 'état final (prud’hommes) : %s — %s' % (v.get('etat'), [(x['id'], x['etat'], x['message']) for x in v.get('etapes', [])]))
    m = _mission(banc, ident)
    calculs = (banc.cloud / m['livrables']['calculs']['chemin'].lstrip('/')).read_text(encoding='utf-8')
    verifier('| Ancienneté | 126 mois entiers |' in calculs, 'ancienneté non calculée par le code : %r' % calculs[:600])
    verifier('à renseigner par l’avocat' in calculs, 'une cellule sans barème a reçu une valeur supposée')
    p.wait_for_function('(s) => /Travaux prêts \\(\\d+ sur \\d+\\)/.test((document.querySelector(s) || {}).innerText || "")', arg=detail, timeout=delai)
    verifier('Calculs prud’homaux' in _texte(p, detail), 'calculs absents des travaux prêts')
    verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (carte, 1920 px)')
    p.evaluate('(s) => document.querySelector(s)?.scrollIntoView({block: "start"})', detail + ' .mm120-travaux')
    s.capture(sortie / 'P120xm-prudhommes-1920.png')
    out = _poster(p, p.locator(detail + ' .mm120-valider').first, '/m56120/mm/valider', delai)
    verifier(out['modele120']['etat'] == 'validee' and out['modele120']['envoye'] is False, 'validation : %s' % out['modele120']['etat'])
    s.propre('Prud’hommes : calculs par le code, travaux prêts, validés (1920 × 1080)')

    # ------------------------------------------------------------------ 2. fiche du dossier : « Immobilier : désordres après travaux »
    s.aller('/dossier?id=DOS-001&vue=travail')
    bloc = p.locator('.mm120-dossier')
    verifier(bloc.count() == 1, 'bloc « Missions guidées » absent de la fiche du dossier')
    pli = bloc.locator('li.mm120-experimentaux > details')
    verifier(pli.count() == 1 and 'Modèles expérimentaux (20)' in pli.locator(':scope > summary').inner_text(), 'modèles expérimentaux non regroupés dans la fiche')
    pli.locator(':scope > summary').click()
    ligne = bloc.locator('li.mm120-modele[data-modele="immobilier_desordres"]')
    verifier(ligne.count() == 1, 'modèle « désordres après travaux » absent de la fiche du dossier')
    verifier(bloc.locator('a[href$="#mission-%s"]' % ident).count() == 1, 'la mission prud’homale n’est pas reliée depuis la fiche du dossier')
    ligne.locator('summary').first.click()
    case = ligne.locator('input[data-mm120-document="%s"]' % PV)
    verifier(case.count() == 1, 'document du dossier non proposé : %s' % PV)
    case.check()
    verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (fiche du dossier, 1920 px)')
    s.capture(sortie / 'P120xm-dossier-1920.png')
    _lancement(p, ligne.locator('button[data-mm120-lancer]').first, delai)
    ident2 = _derniere(banc, 'immobilier_desordres')
    detail2 = '#mission115-detail .mission567-card[data-mission-id="%s"] .mm120-carte' % ident2
    _choisir(p, ident2, delai)
    p.wait_for_selector(detail2 + ' .mm120-manque', timeout=delai)
    out = _remplir(p, detail2, 'immobilier_desordres', delai)
    v = (out or {}).get('modele120') or {}
    verifier(v.get('etat') == 'a_valider', 'état final (désordres) : %s — %s' % (v.get('etat'), [(x['id'], x['etat'], x['message']) for x in v.get('etapes', [])]))
    m2 = _mission(banc, ident2)
    verifier(m2['origine'] == 'dossier' and m2['entrees']['documents'] == [PV], 'origine ou document d’entrée non conservés')
    index = (banc.cloud / m2['livrables']['index']['chemin'].lstrip('/')).read_text(encoding='utf-8')
    verifier('| D1 | PV de reception.txt |' in index and '| 12 mars 2026 | D1 | l. 2 |' in index, 'index ou chronologie incomplets : %r' % index[:800])
    tableau = (banc.cloud / m2['livrables']['tableau_desordres']['chemin'].lstrip('/')).read_text(encoding='utf-8')
    verifier('PV de reception.txt (D1)' in tableau, 'preuve non rattachée à la pièce : %r' % tableau[:600])
    p.wait_for_function('(s) => /Reste à vérifier/.test((document.querySelector(s) || {}).innerText || "")', arg=detail2, timeout=delai)
    p.evaluate('(s) => document.querySelector(s)?.scrollIntoView({block: "start"})', detail2 + ' .mm120-travaux')
    s.capture(sortie / 'P120xm-desordres-1920.png')
    s.propre('Désordres : index, chronologie, preuves rattachées (1920 × 1080)')

    # ------------------------------------------------------------------ 3. 390 px
    p.set_viewport_size({'width': 390, 'height': 1600})
    s.aller('/missions#mission-' + ident)
    _choisir(p, ident, delai)
    p.wait_for_selector(detail, timeout=delai)
    verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (carte, 390 px)')
    s.capture(sortie / 'P120xm-390.png')
    s.aller('/dossier?id=DOS-001&vue=travail')
    p.locator('.mm120-dossier li.mm120-experimentaux > details > summary').first.click()
    verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (fiche du dossier, 390 px)')
    s.capture(sortie / 'P120xm-dossier-390.png')
    s.propre('Carte et fiche du dossier à 390 px')
    p.set_viewport_size({'width': 1920, 'height': 1080})
    verifier(not exterieurs, 'requête vers un hôte extérieur : %s' % exterieurs[:3])


PARCOURS = (('P120xm', 'Modèles de mission métier (expérimentaux) : prud’hommes depuis Produire (calculs par le code, cellules à renseigner, travaux prêts, '
             'validés) et désordres après travaux depuis la fiche du dossier (document coché, index, chronologie, preuve rattachée) ; 1920 et 390 px, '
             'aucun hôte extérieur', p120xm_modeles_metier),)
