"""5.6.108 (lot C, B01) : parcours P108c du banc ``scripts/parcours-navigateur.py`` (vrai navigateur, données fictives, aucun réseau, aucun modèle).

P108c — zéro perte de texte dans la rédaction d'un courriel, avec la fausse messagerie du parcours P106r (``parcours_p106r.preparer``) et
un enregistrement du brouillon RALENTI à volonté côté serveur (``webmail5628.save`` retenu par un verrou, dans le processus du banc) :
- frappe pendant un enregistrement lent : l'état passe par « Enregistrement du brouillon… » puis « Modifications à enregistrer… », jamais
  « Enregistré à … » tant que la dernière frappe n'est pas acquittée ; le tour suivant enregistre la saisie complète ;
- fermeture de l'onglet avec une saisie non acquittée : l'avertissement (« beforeunload ») est demandé ; après acquittement, il ne l'est plus ;
- « Annuler » avec une saisie non enregistrée : confirmation demandée (refusée : la rédaction reste, texte compris) ;
- panne de l'enregistrement : le texte reste, l'heure du prochain essai est annoncée ;
- pièce jointe ajoutée pendant le transfert : gardée dans la rédaction et présente dans le brouillon suivant ;
- changement de message (autre courriel ouvert dans la liste) : les dernières frappes sont enregistrées avant le remplacement.
5.6.118 (lot F, F1) : sauvegarde sûre commune (v56118-sauvegarde.js). Les étapes 1 à 7 gardent l'enregistrement automatique hors jeu (délai
de pause allongé par le banc, pour décider soi-même de chaque tour) ; l'étape 8 le rétablit :
- enregistrement tout seul après une courte pause de frappe ; « Enregistré à … » seulement au reçu du serveur ;
- réponse perdue (effet fait, réponse en erreur) : le nouvel essai porte le MÊME numéro de commande, rien n'est déposé deux fois ;
- deux onglets : le brouillon remplacé ailleurs n'est jamais supprimé ; la version de cet onglet est enregistrée à part, comparaison proposée.
Non inscrit dans ``PARCOURS`` : l'intégrateur l'inscrit et le lance. Lancement seul : ``python scripts/parcours_p108c.py``.
"""
import email
from email import policy
import json
from pathlib import Path
import sys
import threading

ROOT = Path(__file__).resolve().parent.parent
NAV = None
MESURES = {}


def _nav():
    if NAV is not None:
        return NAV
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


class Frein:
    """Enregistrement du brouillon retenu côté serveur : ``retenir()`` puis ``liberer()`` ; ``panne`` : refus franc (messagerie injoignable)."""

    def __init__(self):
        self.porte = threading.Event()
        self.porte.set()
        self.arrives = threading.Event()
        self.panne = False
        self.perdre = False                  # 5.6.118 : effet fait, puis réponse en erreur (réponse « perdue »)
        self.origine = None

    def installer(self):
        from agent import webmail5628
        self.origine = webmail5628.save
        frein = self

        def save(*args, **kwargs):
            frein.arrives.set()
            frein.porte.wait(30)
            if frein.panne:
                from agent.common import Stop
                raise Stop('connexion_imap_echouee')
            out = frein.origine(*args, **kwargs)
            if frein.perdre:
                from agent.common import Stop
                raise Stop('connexion_imap_echouee')
            return out
        webmail5628.save = save

    def retirer(self):
        from agent import webmail5628
        if self.origine is not None:
            webmail5628.save = self.origine

    def retenir(self):
        self.arrives.clear()
        self.porte.clear()

    def liberer(self):
        self.porte.set()


def _attendre(p, evenement, secondes=10):
    """Attente qui laisse tourner la boucle de Playwright (les requêtes passent par le filtre du banc, servi par ce fil)."""
    for _ in range(int(secondes * 10)):
        if evenement.is_set():
            return True
        p.wait_for_timeout(100)
    return evenement.is_set()


def _corps(serveur, uid):
    brut = serveur.boites['Drafts']['uids'][int(uid)][1]
    msg = email.message_from_bytes(brut, policy=policy.default)
    return msg.get_body(preferencelist=('html', 'plain')).get_content(), [p.get_filename() for p in msg.iter_attachments()]


# 5.6.118 : délai de pause allongé pendant les étapes 1 à 7 (chaque tour est décidé par le parcours) ; sessionStorage « p108c-lent=non » le rétablit.
LENT = r"""(() => {
  let v;
  Object.defineProperty(window, 'axSauvegarde118', { configurable: true, get() { return v; }, set(x) {
    const zone = x.zone;
    x.zone = (o) => zone(sessionStorage.getItem('p108c-lent') === 'non' ? o : Object.assign({}, o, { delai: 600000, intervalleMin: 0 }));
    v = x;
  } });
})();"""


def _nature(form):
    return form.page.evaluate("() => { const n = document.querySelector('form.bx5628-compose .bx56106r-auto'); return n ? n.getAttribute('data-sv118') : null; }")


def _autre_onglet(serveur, uid):
    """Un autre onglet a remplacé le brouillon ``uid`` (même lignée, autre repère de rédaction) : son dépôt, puis l'effacement de ``uid``."""
    from email.message import EmailMessage
    m = EmailMessage(policy=policy.SMTP)
    m['From'], m['To'], m['Subject'] = 'cabinet@example.test', 'durand@example.test', 'Re: Convention DOS-001 - relecture'
    m['X-AxiorHub-Origine'], m['X-AxiorHub-Redaction'], m['X-AxiorHub-Remplace'] = 'webmail5628', 'r-autre-onglet-0001', str(uid)
    m.set_content('Texte écrit dans l’autre onglet pour DOS-001.\n')
    nouveau = serveur.ajouter('Drafts', m.as_bytes(), {'\\Draft'})
    serveur.boites['Drafts']['uids'].pop(int(uid))
    return nouveau


def _etat(form):
    return form.page.evaluate("() => { const n = document.querySelector('form.bx5628-compose .bx56106r-auto') || document.querySelector('.bx56106r-auto');"
                              " return n ? n.textContent : '(état absent)'; }")


def p108c_sans_perte(banc, s):
    from parcours_p106r import ouvrir_repondre_tous, preparer, restaurer
    serveur = preparer(banc)
    frein = Frein()
    frein.installer()
    try:
        s.page.add_init_script(LENT)
        s.connecter()
        p = s.page
        p.set_viewport_size({'width': 1920, 'height': 950})
        ouvrir_repondre_tous(s)
        form = p.locator('form.bx5628-compose')
        editor = form.locator('.bx5628-editor')
        sale = "() => document.querySelector('form.bx5628-compose').axhAuto.sale()"
        editor.click()
        p.keyboard.type('Version un du projet DOS-001.')
        # 1. enregistrement lent + frappe pendant la requête
        frein.retenir()
        with p.expect_response(lambda r: '/m5628/brouillon' in r.url and r.request.method == 'POST', timeout=40000) as rep:
            form.locator('.bx5628-actions button', has_text='Enregistrer le brouillon').click()
            verifier(_attendre(p, frein.arrives), 'enregistrement non parti')
            editor.click()                                   # le focus reste sur le bouton : retour dans le texte (sinon raccourcis clavier)
            p.keyboard.press('Control+End')
            p.keyboard.type(' Ajout pendant l’enregistrement.')
            pendant = _etat(form)
            frein.liberer()
        uid1 = rep.value.json()['uid']
        p.wait_for_timeout(300)
        apres = _etat(form)
        MESURES['etats'] = {'pendant': pendant, 'apres': apres}
        verifier(p.evaluate(sale), 'la frappe faite pendant l’enregistrement est déclarée enregistrée')
        verifier(_nature(form) == 'modifie', 'état après une réponse ancienne : « %s »' % apres)   # 5.6.118 : « Modifications non enregistrées »
        verifier('Ajout pendant' not in _corps(serveur, uid1)[0], 'le premier dépôt devait être l’instantané d’avant la frappe')
        # 2. fermeture de l'onglet : avertissement tant que la saisie n'est pas acquittée
        bloque = p.evaluate("() => { const e = new Event('beforeunload', {cancelable: true}); window.dispatchEvent(e); return e.defaultPrevented; }")
        verifier(bloque, 'fermeture sans avertissement alors qu’une frappe n’est pas enregistrée')
        # 3. « Annuler » : confirmation refusée, la rédaction reste
        p.once('dialog', lambda d: d.dismiss())
        form.locator('.bx5628-actions button', has_text='Annuler').click()
        verifier(p.locator('form.bx5628-compose').count() == 1 and 'Ajout pendant' in editor.inner_text(), 'texte perdu après « Annuler » refusé')
        # 4. tour suivant : la saisie complète est enregistrée, plus d'avertissement
        with p.expect_response(lambda r: '/m5628/brouillon' in r.url and r.request.method == 'POST', timeout=40000) as rep:
            p.evaluate("() => document.querySelector('form.bx5628-compose').axhAuto.tour()")
        uid2 = rep.value.json()['uid']
        p.wait_for_timeout(300)
        verifier('Ajout pendant' in _corps(serveur, uid2)[0], 'la frappe faite pendant l’enregistrement n’a pas été enregistrée')
        verifier(_etat(form).startswith('Enregistré à') and not p.evaluate(sale), 'état final : « %s »' % _etat(form))
        verifier(not p.evaluate("() => { const e = new Event('beforeunload', {cancelable: true}); window.dispatchEvent(e); return e.defaultPrevented; }"),
                 'avertissement de fermeture alors que tout est enregistré')
        verifier(int(uid1) not in serveur.boites['Drafts']['uids'], 'l’ancien brouillon n’a pas été remplacé')
        s.propre('enregistrement lent et frappe pendant la requête')
        # 5. panne : texte gardé, prochain essai annoncé
        editor.click()
        p.keyboard.press('Control+End')
        p.keyboard.type(' Texte écrit pendant la panne.')
        frein.panne = True
        with p.expect_response(lambda r: '/m5628/brouillon' in r.url and r.request.method == 'POST', timeout=40000):
            p.evaluate("() => document.querySelector('form.bx5628-compose').axhAuto.tour()")
        p.wait_for_timeout(300)
        verifier(_nature(form) == 'erreur' and 'Non enregistré' in _etat(form) and 'pendant la panne' in editor.inner_text(), 'panne : « %s »' % _etat(form))
        frein.panne = False
        s.erreurs.clear()   # la réponse d'erreur du serveur est attendue ici
        # 6. pièce ajoutée pendant le transfert
        MESURES['avant_piece'] = p.evaluate("() => { const f = document.querySelector('form.bx5628-compose'); return f ? {sale: f.axhAuto.sale(), "
                                            "etat: (f.querySelector('.bx56106r-auto') || {}).textContent, dedans: document.contains(f)} : null; }")
        frein.retenir()
        with p.expect_response(lambda r: '/m5628/brouillon' in r.url and r.request.method == 'POST', timeout=40000) as rep:
            p.evaluate("() => document.querySelector('form.bx5628-compose').axhAuto.tour()")
            verifier(_attendre(p, frein.arrives), 'enregistrement non parti (pièce)')
            form.locator('input[type=file]').first.set_input_files(files=[{'name': 'piece-DOS-001.txt', 'mimeType': 'text/plain',
                                                                          'buffer': 'Pièce fictive du dossier DOS-001'.encode('utf-8')}])
            frein.liberer()
        p.wait_for_timeout(400)
        verifier('piece-DOS-001.txt' in form.inner_text(), 'pièce ajoutée pendant le transfert retirée de la rédaction')
        with p.expect_response(lambda r: '/m5628/brouillon' in r.url and r.request.method == 'POST', timeout=40000) as rep:
            p.evaluate("() => document.querySelector('form.bx5628-compose').axhAuto.tour()")
        texte, pieces = _corps(serveur, rep.value.json()['uid'])
        verifier('piece-DOS-001.txt' in pieces and 'pendant la panne' in texte, 'brouillon suivant : pièces %s' % pieces)
        s.propre('panne et pièce ajoutée pendant le transfert')
        # 7. changement de message : dernières frappes enregistrées avant le remplacement
        editor.click()
        p.keyboard.press('Control+End')
        p.keyboard.type(' Dernière phrase avant de changer de message.')
        with p.expect_response(lambda r: '/m5628/brouillon' in r.url and r.request.method == 'POST', timeout=40000) as rep:
            p.locator('#bx5625-rows .ax-row[data-uid]').nth(1).click()
        texte, _ = _corps(serveur, rep.value.json()['uid'])
        verifier('Dernière phrase avant de changer de message' in texte, 'frappes perdues au changement de message')
        verifier(len(serveur.boites['Drafts']['uids']) == 1, 'brouillons en double : %d' % len(serveur.boites['Drafts']['uids']))
        MESURES['brouillons'] = len(serveur.boites['Drafts']['uids'])
        p.screenshot(path=str(Path(getattr(banc, 'sortie', '.') or '.') / 'P108c-sans-perte.png'))
        s.propre('changement de message')
        # 8. 5.6.118 (lot F, F1) : pause de frappe, numéro de commande stable, deux onglets
        p.evaluate("() => sessionStorage.setItem('p108c-lent', 'non')")
        ouvrir_repondre_tous(s)
        form = p.locator('form.bx5628-compose')
        editor = form.locator('.bx5628-editor')
        editor.click()
        p.keyboard.press('Control+End')
        with p.expect_response(lambda r: '/m5628/brouillon' in r.url and r.request.method == 'POST', timeout=20000) as rep:
            p.keyboard.type(' Texte F1 enregistré tout seul.')
        verifier(rep.value.ok, 'enregistrement après la pause de frappe en échec')
        p.wait_for_timeout(300)
        verifier(_nature(form) == 'enregistre' and _etat(form).startswith('Enregistré à'), 'pause de frappe : « %s »' % _etat(form))
        uid_f1 = str(rep.value.json()['uid'])
        cles = []
        p.on('request', lambda r: cles.append(json.loads(r.post_data or '{}').get('cle')) if '/m5628/brouillon' in r.url and r.method == 'POST' else None)
        frein.perdre = True
        avant_perte = len(serveur.boites['Drafts']['uids'])
        with p.expect_response(lambda r: '/m5628/brouillon' in r.url and r.request.method == 'POST', timeout=20000) as rep:
            p.keyboard.type(' Phrase dont la réponse se perd.')
        verifier(not rep.value.ok, 'réponse perdue : le serveur devait répondre en erreur')
        p.wait_for_timeout(300)
        verifier(_nature(form) == 'erreur' and p.evaluate(sale), 'réponse perdue : « %s »' % _etat(form))
        frein.perdre = False
        with p.expect_response(lambda r: '/m5628/brouillon' in r.url and r.request.method == 'POST', timeout=20000) as rep:
            p.evaluate("() => document.querySelector('form.bx5628-compose').axhAuto.tour()")
        recu = rep.value.json()
        verifier(rep.value.ok and recu.get('rejoue'), 'nouvel essai non reconnu par le serveur : %s' % {k: recu.get(k) for k in ('uid', 'rejoue', 'error')})
        verifier(len(cles) == 2 and cles[0] and cles[0] == cles[1], 'numéro de commande changé au nouvel essai : %s' % cles)
        verifier(len(serveur.boites['Drafts']['uids']) == avant_perte and uid_f1 not in [str(u) for u in serveur.boites['Drafts']['uids']],
                 'dépôt en double après la réponse perdue (%d brouillons)' % len(serveur.boites['Drafts']['uids']))
        p.wait_for_timeout(300)
        verifier(_nature(form) == 'enregistre' and not p.evaluate(sale), 'après le nouvel essai : « %s »' % _etat(form))
        s.erreurs[:] = [x for x in s.erreurs if 'status of 400' not in x]   # réponse « perdue » voulue (le navigateur la note en console)
        autre = _autre_onglet(serveur, recu['uid'])
        with p.expect_response(lambda r: '/m5628/brouillon' in r.url and r.request.method == 'POST', timeout=20000) as rep:
            p.keyboard.type(' Suite écrite dans cet onglet.')
        recu = rep.value.json()
        verifier(recu.get('conflit') == 'brouillon_modifie_ailleurs' and str((recu.get('autre') or {}).get('uid')) == str(autre),
                 'deux onglets : conflit non signalé : %s' % {k: recu.get(k) for k in ('uid', 'conflit', 'precedent_absent')})
        verifier(int(autre) in serveur.boites['Drafts']['uids'] and int(recu['uid']) in serveur.boites['Drafts']['uids'],
                 'deux onglets : une des deux versions a disparu')
        p.wait_for_selector('form.bx5628-compose [data-sv118-courriel] .sv118-diff', timeout=5000)
        compare = form.locator('[data-sv118-courriel]').inner_text()
        verifier('autre onglet' in compare and 'Suite écrite dans cet onglet' in compare, 'comparaison des deux versions incomplète')
        form.locator('[data-sv118-courriel] .sv118-actions button').first.click()           # « Garder les deux brouillons »
        verifier(form.locator('[data-sv118-courriel]').count() == 0 and int(autre) in serveur.boites['Drafts']['uids'], 'choix « garder les deux » sans effet')
        p.screenshot(path=str(Path(getattr(banc, 'sortie', '.') or '.') / 'P108c-deux-onglets.png'))
        MESURES['f1'] = {'cles_identiques': cles[0] == cles[1], 'brouillons': len(serveur.boites['Drafts']['uids'])}
        s.propre('sauvegarde sûre (pause, réponse perdue, deux onglets)')
        p.evaluate("() => sessionStorage.removeItem('p108c-lent')")
    finally:
        frein.liberer()
        frein.retirer()
        restaurer(banc)


def main(argv=None):
    """Lancement seul (sans inscription dans ``PARCOURS``) : banc chargé comme module, parcours ajouté, mesures écrites dans la sortie."""
    global NAV
    import argparse
    import importlib.util
    import tempfile
    parser = argparse.ArgumentParser()
    parser.add_argument('--sortie', default=str(Path(tempfile.gettempdir()) / 'axiorhub-parcours-p108c'))
    parser.add_argument('--navigateur', default='chromium')
    args = parser.parse_args(argv)
    sys.path.insert(0, str(ROOT))
    sys.path.insert(0, str(ROOT / 'scripts'))
    spec = importlib.util.spec_from_file_location('parcours_navigateur', str(ROOT / 'scripts' / 'parcours-navigateur.py'))
    NAV = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(NAV)
    import parcours_p106r
    parcours_p106r.NAV = NAV
    NAV.PARCOURS = NAV.PARCOURS + (('P108c', 'Courriels : zéro perte de texte (enregistrement lent, fermeture, panne, pièce, changement de message)',
                                    p108c_sans_perte),)
    code = NAV.lancer(args.navigateur, args.sortie, ('P108c',))
    Path(args.sortie).mkdir(parents=True, exist_ok=True)
    (Path(args.sortie) / 'P108c-mesures.json').write_text(json.dumps(MESURES, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps(MESURES, ensure_ascii=False, indent=1))
    return code


if __name__ == '__main__':
    sys.exit(main())
