"""5.6.121 (lot SVA, cahier § 11 : SV1, SV2, SV3, SV6) : parcours P121sv du banc ``scripts/parcours-navigateur.py`` — budgets de gestes.

Vrai navigateur, données fictives (DURAND, KERVILAC, ZORVAL, DOS-001, DOS-004, example.test), aucun service réel : fausse messagerie IMAP du
parcours P106r (``parcours_p106r.preparer``), faux modèle LOCAL du banc (réponses de ``tests/faux_pec56121``), stockage local des dossiers.
Chaque geste de l'avocat (clic, saisie) passe par ``Gestes`` et est compté ; le budget du travail (``prise_en_charge56121.BUDGETS``) est
vérifié :

1. **Préparer ma réponse** (courriel ouvert) : « Prendre en charge » (1) — le travail part d'office, le résultat s'affiche à relire (projet,
   pièces utilisées, choix faits en une ligne, aucune étape à valider) ; « Déposer dans Brouillons » (2) : un brouillon, rien d'envoyé.
   Budget : 2.
2. **Relire ce contrat** (dossier DOS-004, un seul contrat Word) : « Prendre en charge » du contrat (1) — relecture lancée d'office, playbook
   par défaut dit en une ligne ; « ouvrir » le Word des modifications suivies (2). Budget : 2.
3. **Faire le point** (fiche du dossier DOS-004) : « Prendre en charge » (1) — point lancé d'office ; ouvrir le Word (2). Budget : 2.
4. **Messagerie au moment du besoin (SV3)** : un second projet ; la messagerie n'est plus reliée (secret retiré) ; « Déposer » ouvre la carte
   « Reliez votre messagerie : adresse et mot de passe suffisent » — adresse préremplie, mot de passe VIDE (saisi par l'avocat, jamais par
   AxiorHub) ; aucun brouillon. La messagerie reliée (secret rétabli, comme après « Enregistrer » de la carte, qui recharge la page), le dépôt
   reprend de lui-même : un brouillon, rien d'envoyé.
5. **SV6** : aucun bandeau « À vérifier » sur un projet dont toutes les affirmations sont sourcées ; les remarques sont repliées.
Toute requête du navigateur vers un autre hôte que le banc fait échouer le parcours. Captures : P121sv-reponse.png, P121sv-relier.png.
"""
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent.parent
REFUS_ATTENDU = re.compile(r'Failed to load resource.*409')
DOSSIER = ('DOS-004', 'KERVILAC', 'ZORVAL')


def _nav():
    import __main__ as nav
    return nav


def verifier(condition, message):
    _nav().verifier(condition, message)


def _facteur():
    from parcours_delai import facteur
    return facteur()


class Gestes:
    """Gestes de l'avocat, comptés ; ``budget`` vérifie le total d'un travail."""

    def __init__(self):
        self.n, self.detail = 0, []

    def clic(self, locator, quoi, navigation=None):
        self.n += 1
        self.detail.append(quoi)
        if navigation is not None:
            with navigation:
                locator.click()
        else:
            locator.click()

    def aller(self, s, chemin, quoi):
        """Un lien suivi (bouton « Prendre en charge » d'un document) : un geste."""
        self.n += 1
        self.detail.append(quoi)
        s.aller(chemin)

    def budget(self, travail, attendu):
        verifier(self.n <= attendu, '%s : %d gestes pour un budget de %d (%s)' % (travail, self.n, attendu, ' → '.join(self.detail)))
        return self.n


def _etat(p):
    return p.evaluate("() => (document.querySelector('.pec121-travail[data-pec121-etat]') || {getAttribute: () => ''}).getAttribute('data-pec121-etat') || ''")


def _attendre_etat(p, etats, delai):
    p.wait_for_function("(e) => { const z = document.querySelector('.pec121-travail[data-pec121-etat]'); return z && e.indexOf(z.getAttribute('data-pec121-etat')) >= 0; }",
                        arg=list(etats), timeout=delai)


def _dossier_neuf(banc):
    """DOS-004 (fictif) avec un seul contrat Word : le contrat est évident."""
    from faux_pec56121 import CLAUSES, docx_paragraphes
    from agent.desk import save_matter
    ident, client, adverse = DOSSIER
    chemin = '/Dossiers/%s - %s c. %s' % DOSSIER
    dossier = banc.cloud / chemin.lstrip('/')
    dossier.mkdir(parents=True, exist_ok=True)
    (dossier / 'Contrat de maintenance KERVILAC.docx').write_bytes(docx_paragraphes(CLAUSES))
    with banc.desk() as d:
        save_matter(d.c, {'id': ident, 'client_name': client, 'path': chemin, 'references': [ident], 'aliases': [client],
                          'correspondents': [{'email': client.lower() + '@example.test', 'role': 'client'}]})
    return dossier, chemin


def _ouvrir_courriel(s, p, objet, f):
    s.aller('/courriels')
    p.wait_for_selector('#bx5625-rows .ax-row[data-uid]', timeout=15000 * f)
    p.locator('#bx5625-rows .ax-row[data-uid]', has_text=objet).first.click()       # désigner le courriel : pas une validation
    bouton = p.locator('#bx5625-panel [data-pec121-bouton]')
    bouton.wait_for(state='visible', timeout=15000 * f)
    return bouton


def p121sv_budgets(banc, s):
    sys.path.insert(0, str(ROOT / 'scripts'))
    sys.path.insert(0, str(ROOT / 'tests'))
    from parcours_p106r import preparer, restaurer
    from parcours_p121pc import _faux_modele, _travailler
    from faux_pec56121 import courriel
    from agent import prise_en_charge56121 as PC
    serveur = preparer(banc)
    serveur.ajouter('INBOX', courriel(objet='Devis MARTIN — budget (fictif)', expediteur='Claire DURAND <durand@example.test>', mid='<p121sv-1@example.test>'), set())
    serveur.ajouter('INBOX', courriel(objet='Relance KERVILAC — budget (fictif)', expediteur='Claire DURAND <durand@example.test>', mid='<p121sv-2@example.test>'), set())
    dossier, chemin = _dossier_neuf(banc)
    f = _facteur()
    envois = []
    secret = Path(str(banc.config['mail']['password_file']))
    retire = secret.with_name(secret.name + '.retire')
    mesures = {}
    try:
        with _faux_modele(banc):
            p = s.page
            p.on('request', lambda r: envois.append(r.url) if '/m5628/envoyer' in r.url else None)
            p.set_viewport_size({'width': 1366, 'height': 768})
            s.connecter()
            # ---------------------------------------------------------------- 1. Préparer ma réponse : 2 gestes
            g = Gestes()
            bouton = _ouvrir_courriel(s, p, 'Devis MARTIN — budget', f)
            brouillons = len(serveur.boites['Drafts']['uids'])
            g.clic(bouton, 'Prendre en charge', p.expect_navigation(timeout=15000 * f))
            _attendre_etat(p, ['en_cours', 'pret', 'a_completer'], 15000 * f)
            verifier(_travailler(banc) >= 1, 'la file n’a rien exécuté')
            _attendre_etat(p, ['pret', 'a_completer'], 20000 * f)
            z = p.locator('.pec121-travail')
            verifier('devis de la société MARTIN' in p.locator('[data-pec121-projet]').inner_text(), 'projet de réponse absent')
            verifier(p.locator('[data-pec121-choix]').count() == 1, 'choix faits pour vous non dits en une ligne')
            verifier(z.get_attribute('data-pec121-budget') == str(PC.BUDGETS['reponse']), 'budget du travail non annoncé')
            # SV2 : rien à valider entre le travail confié et le résultat ; le détail reste replié
            verifier(p.locator('.pec121-travail button:visible', has_text='Valider').count() == 0, 'une étape à valider apparaît')
            verifier(p.evaluate("() => Array.from(document.querySelectorAll('.pec121-technique')).every(d => !d.open)"), 'détail technique déplié')
            # SV6 : le projet est sourcé : aucun bandeau « À vérifier » (les remarques éventuelles sont repliées, sans bandeau)
            verifier(p.locator('.pec121-travail .pec121-verifier').count() == 0, 'bandeau « À vérifier » sur un projet sourcé')
            verifier(p.evaluate("() => Array.from(document.querySelectorAll('.pec121-remarques')).every(d => !d.open)"), 'remarques dépliées')
            s.capture(Path(banc.sortie) / 'P121sv-reponse.png')
            with p.expect_response(lambda r: '/m56121/pec/deposer' in r.url, timeout=20000 * f) as rep:
                g.clic(p.locator('[data-pec121-deposer]'), 'Déposer dans Brouillons')
            verifier(rep.value.ok, 'dépôt refusé : %s' % rep.value.text()[:300])
            p.wait_for_selector('.pec121-depose', timeout=10000 * f)
            verifier(len(serveur.boites['Drafts']['uids']) == brouillons + 1, 'un seul brouillon attendu')
            mesures['reponse'] = g.budget('Préparer ma réponse', PC.BUDGETS['reponse'])
            s.propre('P121sv (réponse)')
            # ---------------------------------------------------------------- 2. Relire ce contrat : 2 gestes
            g = Gestes()
            contrat = chemin + '/Contrat de maintenance KERVILAC.docx'
            g.aller(s, PC.lien('', dossier=DOSSIER[0], chemin=contrat), 'Prendre en charge (contrat)')
            _attendre_etat(p, ['pret', 'a_completer'], 30000 * f)
            ligne = p.locator('[data-pec121-choix]').inner_text()
            verifier('Contrat de maintenance KERVILAC.docx' in ligne and 'Playbook' in ligne, 'choix du contrat et du playbook non dits : %r' % ligne)
            word = p.locator('[data-pec121-fichier*="modifications proposées"]')
            verifier(word.count() == 1, 'Word des modifications suivies absent du résultat')
            g.clic(word, 'Ouvrir le Word', p.expect_navigation(timeout=15000 * f))
            verifier('/livrables/' in p.url, 'le Word ne s’ouvre pas : %s' % p.url)
            verifier(next(dossier.rglob('*modifications proposées*.docx'), None) is not None, 'Word absent du dossier')
            mesures['contrat'] = g.budget('Relire ce contrat', PC.BUDGETS['contrat'])
            s.propre('P121sv (contrat)')
            # ---------------------------------------------------------------- 3. Faire le point : 2 gestes
            g = Gestes()
            s.aller('/dossier?id=' + DOSSIER[0])
            bouton = p.locator('[data-pec121-bouton]').first
            bouton.wait_for(state='visible', timeout=15000 * f)
            g.clic(bouton, 'Prendre en charge (dossier)', p.expect_navigation(timeout=15000 * f))
            _attendre_etat(p, ['pret', 'a_completer'], 30000 * f)
            word = p.locator('[data-pec121-fichier^="Point sur le dossier"]')
            verifier(word.count() == 1, 'Word du point absent du résultat')
            g.clic(word, 'Ouvrir le Word', p.expect_navigation(timeout=15000 * f))
            verifier('/livrables/' in p.url, 'le Word du point ne s’ouvre pas : %s' % p.url)
            mesures['point'] = g.budget('Faire le point', PC.BUDGETS['point'])
            s.propre('P121sv (point)')
            # ---------------------------------------------------------------- 4. SV3 : la messagerie au moment du besoin, puis reprise
            bouton = _ouvrir_courriel(s, p, 'Relance KERVILAC — budget', f)
            with p.expect_navigation(timeout=15000 * f):
                bouton.click()
            _attendre_etat(p, ['en_cours', 'pret', 'a_completer'], 15000 * f)
            _travailler(banc)
            _attendre_etat(p, ['pret', 'a_completer'], 20000 * f)
            brouillons = len(serveur.boites['Drafts']['uids'])
            carte = p.locator('[data-pec121-relier]')
            verifier(carte.count() == 1 and not carte.is_visible(), 'carte de la messagerie montrée avant le besoin')
            secret.rename(retire)                                    # la messagerie n'est plus reliée (mot de passe retiré du coffre)
            with p.expect_response(lambda r: '/m56121/pec/deposer' in r.url, timeout=20000 * f) as rep:
                p.locator('[data-pec121-deposer]').click()
            verifier(rep.value.status == 409, 'dépôt sans messagerie : 409 attendu, reçu %d' % rep.value.status)
            carte.wait_for(state='visible', timeout=10000 * f)
            verifier('adresse et mot de passe suffisent' in carte.inner_text(), 'titre de la carte absent')
            verifier(carte.locator('input[name="adresse"]').input_value() == 'cabinet@example.test', 'adresse non préremplie')
            verifier(carte.locator('input[name="mot_de_passe"]').input_value() == '', 'mot de passe prérempli')
            verifier('reprendre=deposer' in p.url, 'reprise du dépôt non préparée : %s' % p.url)
            verifier(len(serveur.boites['Drafts']['uids']) == brouillons, 'brouillon déposé sans messagerie reliée')
            s.capture(Path(banc.sortie) / 'P121sv-relier.png')
            s.erreurs[:] = [x for x in s.erreurs if not REFUS_ATTENDU.search(x)]      # refus attendu (409), dit à l'écran
            retire.rename(secret)                                    # messagerie reliée (comme après « Enregistrer » de la carte)
            with p.expect_response(lambda r: '/m56121/pec/deposer' in r.url, timeout=20000 * f) as rep:
                p.reload(wait_until='load')                         # la carte recharge la page après l'enregistrement
            verifier(rep.value.ok, 'reprise du dépôt refusée : %s' % rep.value.text()[:300])
            p.wait_for_selector('.pec121-depose', timeout=10000 * f)
            verifier(len(serveur.boites['Drafts']['uids']) == brouillons + 1, 'dépôt non repris')
            verifier('reprendre=' not in p.url, 'reprise rejouable : %s' % p.url)
            verifier(not envois, 'envoi sans geste : %r' % envois)
            s.propre('P121sv (messagerie)')
            # ---------------------------------------------------------------- 390 px : la carte et le résultat sans défilement horizontal
            p.set_viewport_size({'width': 390, 'height': 844})
            verifier(p.evaluate('document.documentElement.scrollWidth <= window.innerWidth + 1'), 'défilement horizontal à 390 px')
            p.set_viewport_size({'width': 1366, 'height': 768})
            print('P121sv : gestes mesurés %r (budgets %r)' % (mesures, PC.BUDGETS))
    finally:
        if retire.exists() and not secret.exists():
            retire.rename(secret)
        restaurer(banc)


PARCOURS = (('P121sv', 'Utile sans dizaines de validations : « Préparer ma réponse » en deux gestes (relire, déposer), « Relire ce contrat » et « Faire le point » '
                       'en deux gestes, choix dits en une ligne, aucune étape à valider ; messagerie reliée au moment du dépôt puis reprise ; « À vérifier » '
                       'réservé (1366, 390 px)', p121sv_budgets),)
