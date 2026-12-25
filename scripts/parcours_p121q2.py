"""5.6.121 (lot SVB, cahier § 11 : SV4 et SV5) : parcours P121q2 du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données
fictives, aucun service réel ; le nom P121q est déjà pris par le parcours de la Loi 25).

P121q2 — « Ce que le logiciel a retenu de vous » montre une préférence apprise, puis la retire :
- semis par les fonctions réelles (``qualite56121.brouillon_pret`` puis ``brouillon_utilise``) : cinq réponses corrigées il y a vingt jours (la
  même correction « reste » → « demeure » dans trois dossiers DOS-001 à DOS-003, et d'autres), puis cinq réponses presque inchangées hier ;
- la page montre la préférence apprise dans « Préférences retenues » (« Appris de vos corrections », constatée à chaque correction, « Vous
  seulement »), l'indicateur discret « Vos corrections ont baissé de … % depuis le … », la qualité des brouillons (Préparer ma réponse) ;
- « Retirer » : la préférence passe dans « Retirées », sa règle ne s'applique plus aux brouillons, la préférence apprise est notée retirée ;
- réglage de l'apprentissage (administrateur) : seuil porté à 4 ;
- 1920 et 390 px sans défilement horizontal ; aucune requête externe, aucune erreur JavaScript ni CSP, aucun appel au modèle.
Capture : P121q2-retenu.png.
"""
from datetime import datetime, timedelta, timezone
from pathlib import Path

SANS_DEFILEMENT_H = "() => document.scrollingElement.scrollWidth <= innerWidth + 1"
REGLE = 'Écrire « demeure » plutôt que « reste ».'
PROPOSE = ('Bonjour,\n\nNous avons bien reçu votre message au sujet du litige avec la société KERVILAC.\nLe contrat prévoit un préavis de trois mois.\n'
           'Je reste à votre disposition pour tout renseignement complémentaire.\n\nCordialement,\nLe cabinet')
FINAL = PROPOSE.replace('Je reste', 'Je demeure').replace('Nous avons bien reçu votre message au sujet du litige avec la société KERVILAC.',
                                                         'Votre message concernant la société KERVILAC nous est bien parvenu.')
LEGER = PROPOSE.replace('Cordialement,', 'Bien cordialement,')


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _facteur():
    from parcours_delai import facteur
    return facteur()


def _sortie(banc):
    sortie = Path(getattr(banc, 'sortie', None) or '.')
    sortie.mkdir(parents=True, exist_ok=True)
    return sortie


def _il_y_a(**delta):
    return (datetime.now(timezone.utc) - timedelta(**delta)).isoformat(timespec='seconds')


OWNER = 'cabinet'          # l'administrateur de la version serveur garde l'identité du cabinet


def _semer(banc):
    """Dix brouillons utilisés par l'administrateur : cinq lourdement corrigés il y a vingt jours, cinq presque inchangés hier."""
    from agent import qualite56121 as Q
    with banc.desk() as d:
        Q.regler(d, OWNER, 'administrateur', {'application': 'automatique'})     # 5.6.133 : « après votre accord » par défaut ; ce parcours vérifie l'apprentissage direct
        for i in range(5):
            ref = 'p121q2-ancien-%d' % i
            Q.brouillon_pret(d, 'reponse', 'prise_en_charge56121', ref, OWNER, PROPOSE, 'DOS-00%d' % (1 + i % 3), quand=_il_y_a(days=20, minutes=60 - i * 10))
            Q.brouillon_utilise(d, 'prise_en_charge56121', OWNER, FINAL, 'messagerie', ref=ref, quand=_il_y_a(days=20, minutes=55 - i * 10))
        for i in range(5):
            ref = 'p121q2-recent-%d' % i
            Q.brouillon_pret(d, 'reponse', 'prise_en_charge56121', ref, OWNER, LEGER.replace('Je reste', 'Je demeure'), 'DOS-002',
                             quand=_il_y_a(days=1, minutes=60 - i * 10))
            Q.brouillon_utilise(d, 'prise_en_charge56121', OWNER, LEGER.replace('Je reste', 'Je demeure').replace('Bien cordialement', 'Cordialement'),
                                'messagerie', ref=ref, quand=_il_y_a(days=1, minutes=55 - i * 10))
        pref = d.db.execute("SELECT * FROM qualite56121_preferences WHERE texte=? AND etat='active'", (REGLE,)).fetchone()
        verifier(pref is not None and pref['portee'] == 'personne' and pref['regle'].startswith('s:'), 'préférence non apprise après trois corrections concordantes')
        verifier(Q.progres(d, OWNER) is not None, 'indicateur de progrès non calculé')
        return dict(pref)


def p121q2_appris(banc, s):
    from agent import qualite56121 as Q
    from agent.apprentissage5651 import rules_for
    p, f, sortie = s.page, _facteur(), _sortie(banc)
    pref = _semer(banc)
    p.set_viewport_size({'width': 1366, 'height': 900})
    s.connecter()
    s.aller('/ce-que-je-retiens')
    # ------------------------------------------------------------------ la page montre la préférence apprise
    item = p.locator('.pm121-carte').first.locator('[data-pm121-pref="%s"]' % pref['regle'])
    verifier(item.count() == 1, 'préférence apprise absente de « Préférences retenues »')
    texte = item.inner_text()
    for attendu in (REGLE, 'Appris de vos corrections', 'Vous seulement', 'constaté'):
        verifier(attendu in texte, 'préférence apprise : « %s » absent (%r)' % (attendu, texte[:300]))
    verifier(item.locator('[data-q121-occurrences]').inner_text().strip() == str(pref['occurrences']), 'nombre d’occurrences constatées faux')
    progres = p.locator('[data-q121-progres]')
    verifier(progres.count() == 1 and 'Vos corrections ont baissé de' in progres.inner_text(), 'indicateur de progrès absent')
    ligne = p.locator('#q121-qualite tr[data-q121-travail="reponse"]')
    verifier(ligne.count() == 1 and '10' in ligne.inner_text(), 'qualité des brouillons : ligne « Préparer ma réponse » absente ou fausse')
    s.capture(sortie / 'P121q2-retenu.png')
    s.propre('P121q2 : préférence apprise affichée')
    # ------------------------------------------------------------------ « Retirer »
    with p.expect_navigation(timeout=int(15000 * f)):
        item.locator('form.pm121-retirer button').click()
    _nav().attendre_calme(p)
    verifier(p.locator('.pm121-carte').first.locator('[data-pm121-pref="%s"]' % pref['regle']).count() == 0, 'préférence retirée encore active')
    verifier(p.locator('.pm121-carte').nth(1).locator('[data-pm121-pref="%s"]' % pref['regle']).count() == 1, 'préférence retirée absente de « Retirées »')
    with banc.desk() as d:
        etat = d.db.execute('SELECT etat FROM qualite56121_preferences WHERE id=?', (pref['id'],)).fetchone()[0]
        consignes = [r['consigne'] for r in rules_for(d, 'DOS-004', OWNER)]
    verifier(etat == 'retiree', 'préférence apprise non notée retirée (%s)' % etat)
    verifier(REGLE not in consignes, 'la préférence retirée s’applique encore aux brouillons')
    s.propre('P121q2 : préférence retirée')
    # ------------------------------------------------------------------ réglage de l'apprentissage (administrateur)
    form = p.locator('#q121-reglages form')
    form.locator('input[name=seuil]').fill('4')
    with p.expect_navigation(timeout=int(15000 * f)):          # la page se recharge après un succès (data-pm121-recharger)
        with p.expect_response(lambda r: '/preferences/apprentissage' in r.url) as rep:
            form.locator('button[type=submit]').click()
    verifier(rep.value.ok, 'réglage de l’apprentissage refusé : HTTP %d' % rep.value.status)
    _nav().attendre_calme(p)
    verifier(p.locator('#q121-reglages input[name=seuil]').input_value() == '4', 'seuil non relu après rechargement')
    with banc.desk() as d:
        verifier(Q.reglages(d)['seuil'] == 4, 'seuil de l’apprentissage non enregistré')
    s.propre('P121q2 : réglage')
    for largeur, hauteur in ((1920, 1080), (390, 844)):
        p.set_viewport_size({'width': largeur, 'height': hauteur})
        s.aller('/ce-que-je-retiens')
        verifier(p.evaluate(SANS_DEFILEMENT_H), '/ce-que-je-retiens à %d px : défilement horizontal' % largeur)
    s.propre('P121q2 : 1920 et 390 px')
    verifier(banc.modele.nombre() == 0, 'le modèle a été appelé (%d)' % banc.modele.nombre())


PARCOURS = (('P121q2', 'Ce que le logiciel a retenu de vous : préférence apprise de corrections concordantes (« Appris de vos corrections », '
             'occurrences constatées), indicateur « Vos corrections ont baissé de … % », qualité des brouillons ; « Retirer » (Retirées, ne s’applique '
             'plus) ; seuil réglé ; 1920 et 390 px', p121q2_appris),)
