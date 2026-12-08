"""5.6.119 (lot B, B1) : parcours P119d du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun réseau).

Trois conclusions fictives (DOS-001 deux fois, DOS-002 une fois) : la version 1 vient d'AxiorHub (« Vu les pièces… »), la version 2 a
été corrigée par l'avocat du banc dans l'éditeur (« Au visa des pièces… »). Les deux premières sont validées avant l'ouverture du
navigateur ; la troisième est validée dans le navigateur (« Marquer relu » sur la page du document : son texte est relu dans le fichier
du dossier). Attendu :
1. la carte « À retenir ? » d'Aujourd'hui propose la règle de rédaction « Écrire « Au visa des » plutôt que « Vu les ». » (portée
   « Vous seulement » : une seule personne a fait la correction), avec « Voir les exemples » (avant / après, « Corrigé 3 fois dans 2
   dossiers ») ;
2. « Retenir » : la proposition quitte la carte ; la règle est injectée dans le contexte de rédaction du projet suivant (dossier DOS-003,
   ``contexte5651.for_drafting``, « regles_apprises ») ;
3. captures 1920 × 1080 et 390 px, sans défilement horizontal ; aucune erreur JavaScript ni requête hors du banc.
"""
import hashlib
from pathlib import Path

import parcours_p109h as H

PROPOSE = ('Monsieur DURAND a saisi le tribunal par assignation. Vu les pièces versées aux débats, la demande est fondée. '
           'La société KERVILAC n’a pas répondu.')
VALIDE = ('Monsieur DURAND a saisi le tribunal par assignation. Au visa des pièces versées aux débats, la demande est fondée. '
          'La société KERVILAC n’a pas répondu.')
REGLE = 'Écrire « Au visa des » plutôt que « Vu les ».'
QUI = 'cabinet'      # identité de l'administrateur du banc dans les requêtes (``web.py`` : compte administrateur du serveur)


def verifier(condition, message):
    H._nav().verifier(condition, message)


def _livrable(banc, d, dossier, n, valider):
    """Version 1 produite par AxiorHub (texte gardé), version 2 corrigée par l'avocat (fichier du dossier) ; validée si demandé."""
    nav = H._nav()
    from agent import corrections56119 as C, livrables5689 as L
    L.ensure_schema(d)
    m = next(x for x in nav.MATTERS if x[0] == dossier)
    chemin = '/Dossiers/%s - %s c. %s/PROJETS/Conclusions P119d %d.docx' % (m[0], m[1], m[2], n)
    brut = nav.docx_fictif(*C.phrases(VALIDE))
    fichier = banc.cloud / chemin.lstrip('/')
    fichier.parent.mkdir(parents=True, exist_ok=True)
    fichier.write_bytes(brut)
    sha = hashlib.sha256(brut).hexdigest()
    doc = 'p119d-%s-%d' % (dossier.lower(), n)
    v1 = L._nouvelle_version(d, {'service': 'docrequest520', 'object': 'p119d-req-%d' % n, 'version': '1', 'matter': dossier, 'kind': 'conclusions',
                                 'title': 'Conclusions P119d %d' % n, 'path': chemin, 'sha256': hashlib.sha256(PROPOSE.encode()).hexdigest()}, doc, 'sha256:p119d-v1-%d' % n)
    d.db.commit()
    C.garder_version(d, doc, 'sha256:p119d-v1-%d' % n, PROPOSE)
    v2 = L._nouvelle_version(d, {'service': 'documents5697', 'object': doc, 'version': sha, 'matter': dossier, 'kind': 'conclusions', 'title': 'Conclusions P119d %d' % n,
                                 'path': chemin, 'sha256': sha, 'size': len(brut), 'verified': True, 'provenance': {'auteur': QUI}},
                             doc, 'sha256:' + sha, L._item(d, v1))
    d.db.commit()
    row = L._item(d, v2)
    if valider:
        L.relire(d, doc, row['version_id'], 'relu', QUI, 'administrateur')
    return row


def p119d_corrections(banc, s):
    p = s.page
    sortie = Path(banc.sortie)
    with banc.desk() as d:
        _livrable(banc, d, 'DOS-001', 1, True)
        _livrable(banc, d, 'DOS-002', 2, True)
        troisieme = _livrable(banc, d, 'DOS-001', 3, False)
        verifier(not d.db.execute("SELECT 1 FROM memoire5688 WHERE nature='regle_redaction'").fetchone(), 'règle proposée avant la troisième occurrence')
    p.set_viewport_size({'width': 1920, 'height': 1080})
    s.connecter()

    # ------------------------------------------------------------------ 1. troisième validation dans le navigateur
    s.aller('/livrables/' + troisieme['document_id'])
    bouton = p.locator('form[data-api$="/relecture"] button', has_text='Marquer relu')
    verifier(bouton.count() == 1, 'bouton « Marquer relu » absent de la page du document')
    H._nav().envoyer(p, '/relecture', lambda: bouton.click(), 'Marquer relu')
    with banc.desk() as d:
        n = d.db.execute('SELECT COUNT(*) FROM corrections56119').fetchone()[0]
        verifier(n == 3, 'corrections inscrites : %d au lieu de 3' % n)
        brut = ' '.join(str(tuple(r)) for r in d.db.execute('SELECT * FROM corrections56119'))
        verifier('DOS-001' not in brut and 'DURAND' not in brut, 'dossier ou partie en clair dans les corrections')

    # ------------------------------------------------------------------ 2. proposition dans la carte « À retenir ? »
    s.aller('/aujourdhui')
    carte = p.locator('#m88-memoire')
    p.wait_for_selector('#m88-memoire li.c119-regle', timeout=15000 * H._nav()._facteur_delai())
    texte = carte.inner_text()
    for morceau in ('À retenir ?', 'Règle de rédaction', 'Vous seulement', REGLE, 'Voir les exemples',
                    'Les règles de rédaction viennent des corrections faites plusieurs fois sur des documents validés.'):
        verifier(morceau in texte, '« %s » absent de la carte : %r' % (morceau, texte[:1200]))
    carte.locator('details.c119-exemples > summary').click()
    texte = carte.inner_text()
    for morceau in ('Corrigé 3 fois dans 2 dossiers, par 1 personne(s).', 'Avant : Vu les', 'Après : Au visa des'):
        verifier(morceau in texte, '« %s » absent des exemples : %r' % (morceau, texte[:1200]))
    verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (1920 × 1080)')
    carte.scroll_into_view_if_needed()
    carte.screenshot(path=str(sortie / 'P119d-proposition-1920.png'))
    s.propre('Règle de rédaction proposée, exemples ouverts (1920 × 1080)')

    p.set_viewport_size({'width': 390, 'height': 844})
    p.wait_for_timeout(300)
    verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal (390 px)')
    deborde = p.evaluate('() => { const c = document.querySelector("#m88-memoire"); return c ? c.scrollWidth - c.clientWidth : -1; }')
    verifier(0 <= deborde <= 1, 'la carte déborde à 390 px (%s px)' % deborde)
    carte.scroll_into_view_if_needed()
    carte.screenshot(path=str(sortie / 'P119d-proposition-390.png'))
    s.propre('Carte « À retenir ? » à 390 px')
    p.set_viewport_size({'width': 1920, 'height': 1080})

    # ------------------------------------------------------------------ 3. « Retenir » puis règle appliquée au projet suivant
    retenir = carte.locator('li.c119-regle form[data-api="m5688/memoire/decider"] button', has_text='Retenir')
    verifier(retenir.count() == 1, 'bouton « Retenir » absent')
    H._nav().envoyer(p, '/memoire/decider', lambda: retenir.click(), 'Retenir la règle')
    verifier(p.locator('#m88-memoire li.c119-regle').count() == 0, 'la règle retenue reste proposée dans la carte')
    with banc.desk() as d:
        from agent.contexte5651 import for_drafting
        ctx = for_drafting(d, 'DOS-003', 'Préparer des conclusions', owner=QUI)
        regles = [r.get('consigne') for r in ctx.get('regles_apprises') or []]
        verifier(REGLE in regles, 'règle absente du contexte de rédaction du projet suivant : %r' % regles)
        etat = d.db.execute("SELECT etat FROM memoire5688 WHERE nature='regle_redaction'").fetchone()[0]
        verifier(etat == 'retenue', 'proposition non retenue (%s)' % etat)
    verifier(p.evaluate(H.SANS_DEFILEMENT), 'défilement horizontal après la décision')
    s.propre('Règle retenue et appliquée au projet suivant')


PARCOURS = (('P119d', 'Corrections répétées : trois corrections identiques dans deux dossiers fictifs → règle proposée dans « À retenir ? » '
                      '(Voir les exemples) → Retenir → règle appliquée au projet suivant (1920, 390 px)', p119d_corrections),)
