"""5.6.121 (lot PI) : parcours P121o du banc ``scripts/parcours-navigateur.py`` — brevets de l'OEB (Open Patent Services simulé).

Vrai navigateur, données fictives (ZORVAL, DOS-001, example.test), aucun service réel (faux OPS local de ``tests/faux_pi56121``, branché par
``connexions5652.HTTP_FACTORY`` ; le navigateur ne joint que le banc). Déroulé :
- connexion OEB réglée (clé et secret fictifs au coffre) ; recherche « Brevets (OEB) » : mots-clés « panneau solaire » et déposant ZORVAL ;
  « Voir ce qui part » montre l'hôte ops.epo.org et la requête CQL ; ZORVAL est un client du banc : la recherche ne part qu'après la
  confirmation expresse (rien ne part sans elle) ;
- une piste (EP4000001A1) avec lien Espacenet et date de lecture ;
- suivi du titre EP 4000001 : statut légal (événements datés) et famille ; rattachement au dossier comme pièce datée ;
- quota hebdomadaire atteint (403 simulé) : message lisible, aucune piste inventée ; 390 px. Captures : P121o-brevets.png, P121o-titre.png.
"""
from pathlib import Path

from parcours_p121i import Offices, apercu, lancer, ouvrir, rattacher, verifier, verifier_pistes, SANS_DEFILEMENT


def _facteur():
    from parcours_delai import facteur
    return facteur()


def p121o_brevets(banc, s):
    o = Offices(banc, ('pi_oeb',))
    sortie = Path(getattr(banc, 'sortie', '.') or '.')
    try:
        p = s.page
        p.set_viewport_size({'width': 1366, 'height': 900})
        s.connecter()
        ouvrir(s)
        p.select_option('[data-pi121-nature]', 'brevet')
        verifier(p.locator('fieldset[data-pi121-pour="brevet"]').is_visible() and p.locator('fieldset[data-pi121-pour="marque"]').is_hidden(),
                 'champs des brevets non affichés')
        p.fill('input[name="mots"]', 'panneau solaire')
        p.fill('input[name="deposant"]', 'ZORVAL')
        envois = apercu(p)
        verifier('ops.epo.org' in envois and 'ta all "panneau solaire" and pa="ZORVAL"' in envois, 'ce qui part : %r' % envois)
        verifier(p.locator('[data-pi121-sensible]').is_visible(), 'ZORVAL (client du banc) devait demander une confirmation expresse')
        p.locator('[data-pi121="lancer"]').click()                  # sans la case : rien ne part
        p.wait_for_function("() => document.querySelector('[data-pi121-statut]').textContent.indexOf('confirmez expressément') >= 0",
                            timeout=5000 * _facteur())
        verifier(not o.faux.requetes, 'un office a été joint sans confirmation : %r' % o.faux.offices())
        p.locator('[data-pi121-confirmer]').check()
        r = lancer(p)
        verifier(r['etat'] == 'fait' and [x['numero'] for x in r['pistes']] == ['EP4000001A1'], 'recherche : %r' % r.get('erreurs'))
        verifier_pistes(p, 1)
        texte = p.locator('[data-pi121-liste]').inner_text()
        verifier('Support de panneau solaire (fictif)' in texte and 'ZORVAL SA [FR]' in texte, 'piste incomplète : %r' % texte)
        verifier('worldwide.espacenet.com' in p.locator('[data-pi121-lien]').get_attribute('href'), 'lien Espacenet absent')
        s.capture(sortie / 'P121o-brevets.png')
        s.propre('P121o : recherche de brevets')
        # ------------------------------------------------------------ suivi du titre : statut légal et famille, pièce datée
        p.select_option('[data-pi121-nature]', 'titre')
        p.select_option('select[name="office"]', 'pi_oeb')
        p.fill('input[name="numero"]', 'EP 4000001')
        envois = apercu(p)
        verifier('EP4000001' in envois, 'ce qui part (titre) : %r' % envois)
        lancer(p)
        verifier_pistes(p, 1)
        evenements = p.locator('.pi121-evenements li')
        verifier(evenements.count() == 2 and evenements.first.inner_text().startswith('2025-01-20'), 'statut légal : %r' % [evenements.nth(i).inner_text() for i in range(evenements.count())])
        verifier('Famille : EP4000001A1, FR3100001A1' in p.locator('[data-pi121-liste]').inner_text(), 'famille absente')
        verifier(p.locator('[data-pi121="echeance"]').count() == 0, 'aucune échéance ne se calcule pour un brevet (annuités à vérifier)')
        rattacher(banc, p, '/Dossiers/DOS-001 - DURAND c. MARTIN')
        s.capture(sortie / 'P121o-titre.png')
        s.propre('P121o : suivi du brevet')
        # ------------------------------------------------------------ quota atteint : message lisible
        o.faux.erreur = {'oeb': 403}
        p.select_option('[data-pi121-nature]', 'brevet')
        apercu(p)
        p.locator('[data-pi121-confirmer]').check()
        r = lancer(p)
        verifier(r['etat'] == 'erreur' and not r['pistes'], 'quota : %r' % r)
        alerte = p.locator('[data-pi121-erreur]').inner_text()
        verifier(alerte.startswith('OEB : ') and 'quota hebdomadaire' in alerte and '_' not in alerte, 'message du quota : %r' % alerte)
        o.verifier_hotes()
        p.set_viewport_size({'width': 390, 'height': 844})
        p.wait_for_timeout(200)
        verifier(p.evaluate(SANS_DEFILEMENT), 'défilement horizontal à 390 px')
        s.propre('P121o : quota et 390 px')
    finally:
        o.remettre()


PARCOURS = (('P121o', 'Propriété industrielle : brevets de l’OEB (OPS simulé) — ce qui part montré, confirmation expresse d’un nom du cabinet, '
                      'piste Espacenet datée, statut légal et famille, pièce datée au dossier, quota atteint lisible, 390 px', p121o_brevets),)
