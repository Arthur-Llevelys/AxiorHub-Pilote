"""5.6.121 (lot RD) : parcours P121d du banc ``scripts/parcours-navigateur.py`` — « Rédiger la réponse » en direct dans Courriels.

Vrai navigateur, données fictives (DURAND, MARTIN, DOS-001, example.test), aucun service réel : fausse messagerie IMAP du parcours P106r
(``parcours_p106r.preparer``), Agenda personnel d'AxiorHub semé d'une audience fictive, faux modèle LOCAL qui écrit en flux sur l'adresse de
bouclage (``tests/faux_flux56121``). Déroulé :
- « Rédiger la réponse » du courriel ouvert : consigne facultative, « Rédiger » ; le premier mot apparaît en moins de 2 s (mesuré dans la
  page, du clic au premier mot) et le texte s'écrit mot après mot dans l'éditeur de la réponse ;
- correction PENDANT l'écriture (texte tapé en tête du projet : gardé, l'écriture continue) ; « Arrêter » au milieu : plus rien n'arrive et
  le faux modèle voit la connexion coupée ;
- « Recommencer » : nouveau texte complet ; contrôles de fin de flux : le créneau proposé sur l'audience de l'agenda est corrigé en
  surbrillance, le repère « [À COMPLÉTER : créneaux] » reçoit des créneaux libres ; « Plus court » puis « Rétablir le texte précédent » ;
- AUCUN enregistrement ni envoi sans geste : ni dépôt IMAP, ni travail en file, ni appel d'enregistrement ou d'envoi, même après une
  frappe et l'attente de l'enregistrement automatique ; puis « Enregistrer dans Brouillons » : un seul brouillon, sans surbrillance ;
- modèle occupé (503) : message clair et « Préparer une réponse en arrière-plan » (travail de fond existant, inchangé).
Toute requête du navigateur vers un autre hôte que le banc fait échouer le parcours. Captures : P121d-ecriture.png, P121d-controles.png,
P121d-occupe.png.
"""
from datetime import datetime, timedelta
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parent.parent
MOTS_SUITE = ' '.join('Nous restons à votre disposition pour tout complément utile sur ce point.'.split() * 12)


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _facteur():
    from parcours_delai import facteur
    return facteur()


def _demande():
    lignes = ['From: Claire DURAND <durand@example.test>', 'To: cabinet@example.test', 'Subject: Rendez-vous DOS-001 en direct (fictif)',
              'Message-ID: <p121d-1@example.test>', 'Date: Wed, 02 Dec 2026 08:30:00 +0100', 'MIME-Version: 1.0', 'Content-Type: text/plain; charset=utf-8']
    return ('\r\n'.join(lignes) + '\r\n\r\nBonjour Maître,\r\nPourrions-nous convenir d’un rendez-vous pour faire le point sur le dossier DOS-001 ?\r\n'
            'Bien cordialement,\r\nClaire DURAND\r\n').encode('utf-8')


def _jour_occupe(banc):
    """Agenda personnel fictif : audience de 9 h à 11 h trois jours ouvrés plus tard ; rend son libellé « mardi 15 décembre à 10 h »."""
    from agent import agenda5634, creneaux56116 as C
    from zoneinfo import ZoneInfo
    j = datetime.now(ZoneInfo('Europe/Paris')).date() + timedelta(days=3)
    while j.weekday() > 4:
        j += timedelta(days=1)
    with banc.desk() as d:
        agenda5634.create(d, {'title': 'Audience MARTIN (fictive)', 'start': j.isoformat() + 'T09:00', 'duration_minutes': 120})
    return '%s %d %s à 10 h' % (C.JOURS[j.weekday()], j.day, C.MOIS[j.month - 1])


def _reponse(occupe):
    def reponse(corps):
        dernier = str((corps.get('messages') or [{}])[-1].get('content') or '')
        if '"projet_actuel"' in dernier and 'Réécris le projet' in dernier and 'plus court' in dernier:
            return 'Bonjour Madame,\n\nVersion courte : je vous propose [À COMPLÉTER : créneaux].\n\nBien à vous,'
        return ('Bonjour Madame,\n\nJe vous remercie de votre message. Je vous propose un rendez-vous le %s au cabinet.\n\n'
                'À défaut : [À COMPLÉTER : créneaux]\n\n%s\n\nBien à vous,' % (occupe, MOTS_SUITE))
    return reponse


def _texte(p):
    return p.evaluate("() => { const c = document.querySelector('[data-rd121-texte]'); return c ? c.innerText : ''; }")


def _etat(p):
    return p.evaluate("() => (document.querySelector('[data-rd121-zone]') || {getAttribute: () => ''}).getAttribute('data-rd121-etat') || ''")


def p121d_rediger(banc, s):
    sys.path.insert(0, str(ROOT / 'scripts'))
    sys.path.insert(0, str(ROOT / 'tests'))
    from parcours_p106r import preparer, restaurer
    from faux_flux56121 import FauxFlux
    serveur = preparer(banc)
    serveur.ajouter('INBOX', _demande(), set())
    occupe = _jour_occupe(banc)
    faux = FauxFlux(delai_premier=0.05, delai=0.03)
    faux.reponse = _reponse(occupe)
    from agent.common import private_json
    ancien = dict(banc.config['ollama'])
    banc.config['ollama'] = dict(ancien, url=faux.url)
    private_json(banc.config_path, banc.config)
    f = _facteur()
    gestes = []
    try:
        p = s.page
        p.on('request', lambda r: gestes.append(r.url) if any(x in r.url for x in ('/m5628/brouillon', '/m5628/envoyer', '/m5625/boite/repondre')) else None)
        p.set_viewport_size({'width': 1366, 'height': 768})
        s.connecter()
        s.aller('/courriels')
        p.wait_for_selector('#bx5625-rows .ax-row[data-uid]', timeout=15000 * f)
        p.locator('#bx5625-rows .ax-row[data-uid]', has_text='Rendez-vous DOS-001 en direct').first.click()
        ouvrir = p.locator('#bx5625-panel [data-rd121-ouvrir]')
        ouvrir.wait_for(state='attached', timeout=15000 * f)
        if ouvrir.get_attribute('data-q116') == 'rediger':   # nouvelle présentation : menu « Répondre ▾ », après « Répondre avec l'IA »
            p.locator('#bx5625-panel [data-q116="repondre-menu"]').click()
            ordre = p.evaluate("() => Array.from(document.querySelectorAll('#bx5625-panel .q116-menu-repondre > [data-q116]')).map(n => n.getAttribute('data-q116'))")
            verifier(ordre[:4] == ['repondre-tous', 'plus-tard', 'repondre-ia', 'rediger'], 'ordre du menu « Répondre ▾ » : %r' % ordre)
        ouvrir.wait_for(state='visible', timeout=5000 * f)
        ouvrir.click()
        zone = p.locator('[data-rd121-zone]')
        zone.wait_for(state='visible', timeout=15000 * f)
        verifier(p.evaluate("() => document.activeElement && document.activeElement.id") == 'rd121-consigne', 'la consigne n’a pas le focus')
        brouillons_avant = len(serveur.boites['Drafts']['uids'])
        # ---------------------------------------------------------------- rédiger : premier mot, écriture mot après mot
        p.fill('#rd121-consigne', 'propose un rendez-vous, ton cordial')
        zone.locator('[data-rd121="rediger"]').click()
        p.wait_for_function("() => document.querySelector('[data-rd121-zone]').hasAttribute('data-rd121-premier-mot-ms')", timeout=10000 * f)
        premier = int(zone.get_attribute('data-rd121-premier-mot-ms'))
        print('P121d : premier mot affiché en %d ms (faux modèle local du banc)' % premier, flush=True)
        verifier(premier < 2000 * f, 'premier mot en %d ms (2 s au plus)' % premier)
        p.wait_for_function("() => { const c = document.querySelector('[data-rd121-texte]'); return c && c.innerText.length > 60; }", timeout=10000 * f)
        verifier(_etat(p) == 'ecriture', 'le flux devait être en cours : %r' % _etat(p))
        s.capture(Path(banc.sortie) / 'P121d-ecriture.png')
        # ---------------------------------------------------------------- correction pendant l'écriture
        p.evaluate("""() => { const c = document.querySelector('[data-rd121-texte]'); const w = document.createTreeWalker(c, NodeFilter.SHOW_TEXT);
          const n = w.nextNode(); const r = document.createRange(); r.setStart(n, 0); r.collapse(true); const s = getSelection(); s.removeAllRanges(); s.addRange(r);
          c.closest('.bx5628-editor').focus(); }""")
        p.keyboard.type('Corrigé : ')
        avant = len(_texte(p))
        p.wait_for_function("(n) => document.querySelector('[data-rd121-texte]').innerText.length > n + 20", arg=avant, timeout=10000 * f)
        verifier(_texte(p).startswith('Corrigé : Bonjour Madame'), 'la correction tapée pendant l’écriture est perdue : %r' % _texte(p)[:80])
        # ---------------------------------------------------------------- Arrêter au milieu
        zone.locator('[data-rd121="arreter"]').click()
        p.wait_for_function("() => document.querySelector('[data-rd121-zone]').getAttribute('data-rd121-arret') === 'fait'", timeout=5000 * f)
        p.wait_for_function("() => ['fait', 'erreur'].indexOf(document.querySelector('[data-rd121-zone]').getAttribute('data-rd121-controle')) >= 0",
                            timeout=20000 * f)   # contrôles appliqués au texte arrêté (surbrillance), puis plus rien n'arrive
        apres_arret = len(_texte(p))
        p.wait_for_timeout(800)
        verifier(len(_texte(p)) == apres_arret, 'le texte grandit encore après « Arrêter »')
        verifier('Bien à vous' not in _texte(p), 'le texte est allé jusqu’au bout malgré « Arrêter »')
        fin = time.monotonic() + 5 * f
        while not faux.coupures and time.monotonic() < fin:
            p.wait_for_timeout(100)
        verifier(faux.coupures and not faux.fins, 'le faux modèle n’a pas vu la connexion coupée (coupures %r, fins %r)' % (faux.coupures, faux.fins))
        # ---------------------------------------------------------------- Recommencer, contrôles de fin de flux
        p.once('dialog', lambda d: d.accept())   # « Recommencer ? Vos corrections seront remplacées »
        zone.locator('[data-rd121="recommencer"]').click()
        p.wait_for_function("() => document.querySelector('[data-rd121-zone]').getAttribute('data-rd121-controle') === 'fait'", timeout=30000 * f)
        texte = _texte(p)
        verifier('Corrigé :' not in texte and texte.rstrip().endswith('Bien à vous,'), 'texte recommencé incomplet : %r' % texte[-120:])
        marques = p.evaluate("() => Array.from(document.querySelectorAll('[data-rd121-texte] mark.rd121-mark')).map(m => ({c: m.className, a: m.getAttribute('data-rd121-avant'), t: m.textContent, m: m.title}))")
        corr = [m for m in marques if 'rd121-corr' in m['c'] and m['a'] == occupe]
        verifier(corr and occupe not in corr[0]['t'] and 'occupé' in corr[0]['m'], 'créneau occupé non corrigé : %r' % marques)
        verifier(occupe not in _texte(p), 'le créneau occupé reste dans le texte')
        rep = [m for m in marques if 'rd121-corr' in m['c'] and m['a'] == '[À COMPLÉTER : créneaux]']
        verifier(rep and '[À COMPLÉTER' not in rep[0]['t'] and ' à ' in rep[0]['t'], 'repère de créneaux non remplacé : %r' % marques)
        verifier(p.locator('.rd121-controles li.rd121-item-corr').count() >= 2, 'liste des corrections absente')
        s.capture(Path(banc.sortie) / 'P121d-controles.png')
        # annuler une correction, puis la reprendre par « Contrôler à nouveau »
        p.locator('.rd121-controles > summary').click()   # détails repliés sous le résumé
        p.locator('.rd121-controles li.rd121-item-corr button', has_text='Annuler cette correction').first.click()
        verifier(p.locator('[data-rd121-texte] mark.rd121-corr').count() == len([m for m in marques if 'rd121-corr' in m['c']]) - 1, 'correction non annulée')
        # ---------------------------------------------------------------- Plus court, puis Rétablir
        zone.locator('[data-rd121="court"]').click()
        p.wait_for_function("() => document.querySelector('[data-rd121-zone]').getAttribute('data-rd121-controle') === 'fait' && "
                            "document.querySelector('[data-rd121-texte]').innerText.indexOf('Version courte') >= 0", timeout=30000 * f)
        verifier(faux.requetes and '"projet_actuel"' in str(faux.requetes[-1]['messages'][-1]['content']), 'projet actuel non transmis pour « Plus court »')
        zone.locator('[data-rd121="retablir"]').click()
        verifier('Version courte' not in _texte(p) and 'Bien à vous,' in _texte(p), 'texte précédent non rétabli')
        # ---------------------------------------------------------------- rien d'enregistré ni d'envoyé sans geste
        p.keyboard.type(' ')                     # une frappe dans l'éditeur, puis l'attente de l'enregistrement automatique (2,5 s)
        p.wait_for_timeout(4000)
        verifier(not gestes, 'enregistrement ou envoi sans geste : %r' % gestes)
        verifier(len(serveur.boites['Drafts']['uids']) == brouillons_avant, 'brouillon déposé sans geste')
        verifier(not banc.travaux('prepare_reply'), 'travail de fond mis en file sans geste')
        # ---------------------------------------------------------------- « Enregistrer dans Brouillons » : le geste
        bouton = p.locator('form.bx5628-compose .bx5628-actions button', has_text='Enregistrer dans Brouillons')
        verifier(bouton.count() == 1, 'bouton « Enregistrer dans Brouillons » absent')
        with p.expect_response(lambda r: '/m5628/brouillon' in r.url, timeout=15000 * f) as reponse:
            bouton.click()
        verifier(reponse.value.ok, 'enregistrement refusé : %s' % reponse.value.text()[:300])
        brouillons = serveur.boites['Drafts']['uids']
        verifier(len(brouillons) == brouillons_avant + 1, 'un seul brouillon attendu : %d' % len(brouillons))
        brut = list(brouillons.values())[-1][1].decode('utf-8', 'replace')
        verifier('<mark' not in brut and 'rd121' not in brut, 'surbrillance enregistrée dans le brouillon')
        verifier(not [g for g in gestes if '/m5628/envoyer' in g], 'envoi sans geste')
        # ---------------------------------------------------------------- modèle occupé : proposition du travail de fond
        faux.code = 503
        p.once('dialog', lambda d: d.accept())
        zone.locator('[data-rd121="recommencer"]').click()
        fond = p.locator('.rd121-occupe [data-rd121="fond"]')
        fond.wait_for(state='visible', timeout=15000 * f)
        verifier('arrière-plan' in p.locator('.rd121-occupe').inner_text(), 'message « occupé » peu clair')
        s.capture(Path(banc.sortie) / 'P121d-occupe.png')
        with p.expect_response(lambda r: '/m5625/boite/repondre' in r.url, timeout=15000 * f) as reponse:
            fond.click()
        verifier(reponse.value.ok, 'travail de fond refusé : %s' % reponse.value.text()[:300])
        verifier(len(banc.travaux('prepare_reply')) == 1, 'travail de fond non mis en file')
        faux.code = 0
        s.propre('P121d')
    finally:
        banc.config['ollama'] = ancien
        private_json(banc.config_path, banc.config)
        faux.arreter()
        restaurer(banc)


PARCOURS = (('P121d', 'Courriels : « Rédiger la réponse » en direct — premier mot < 2 s, correction pendant l’écriture, Arrêter, Recommencer, '
                      'créneau corrigé en fin de flux, Plus court, rien d’enregistré sans geste, modèle occupé → arrière-plan', p121d_rediger),)
