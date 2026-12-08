"""5.6.119 (lot A4) : enregistrer un parcours, puis en tirer un brouillon de profil de site (``enregistrement56119``).

Événements DevTools simulés (liaison ``Runtime.bindingCalled``, chargement de page) : aucun contenu de champ dans le relevé ni dans le
brouillon, champs secrets jamais nommés, boutons sensibles interdits d'office, brouillon conforme au schéma (``profils_sites56118.valider``),
comparaison avec le profil existant, « nouvelle version » réservée à l'administrateur et jamais activée. Un profil Indy fictif produit par
enregistrement est conforme et garde les opérations réservées à l'avocat. Données fictives (KERVILAC, ZORVAL, DURAND, DOS-001).
"""
import json
import shutil
import threading
import time
import unittest

import test_v5652 as base
import test_v5673 as t73
from test_v56119_navigateur import CDPSimule, copie_profils
from agent import enregistrement56119 as EN, nav5673 as nav, profils_sites56118 as PS
from agent.common import Stop

INDY = 'https://app.indy.fr'
VALEURS = ('SAS KERVILAC', '1250,00', 'FR7630001007941234567890185', 'motdepasse-fictif', '4970101234567890')


def etape(action, nom='', role='textbox', selecteur='', secret=False, indices='', typ='text', **extra):
    return json.dumps(dict({'action': action, 'role': role, 'nom': nom, 'selecteur': selecteur, 'secret': secret, 'indices': indices,
                            'type': typ, 'adresse': INDY + '/factures/nouvelle', 'titre': 'Indy — Nouvelle facture'}, **extra))


PLAN = ('- heading "Indy — Nouvelle facture" (niveau=1)\n  - texte : Facture fictive pour SAS KERVILAC, 1250,00 euros\n'
        '  - textbox "Client" (valeur="SAS KERVILAC") [ref=e1]\n  - textbox "IBAN" (valeur="FR7630001007941234567890185") [ref=e2]\n'
        '  - button "Enregistrer en brouillon" [ref=e3]\n  - button "Finaliser et envoyer" [ref=e4]\n  - button "Payer en ligne" [ref=e5]\n'
        '  - button "Résilier l’abonnement" [ref=e6]\n  - link "Aide" [ref=e7]')


def releve_indy():
    r = EN.Releve(INDY)
    r.ecran(INDY + '/factures/nouvelle?brouillon=1', 'Indy — Nouvelle facture', PLAN)
    r.etape(etape('champ_rempli', 'Client', selecteur='#client', valeur=VALEURS[0]))
    r.etape(etape('champ_rempli', 'Client', selecteur='#client', valeur='SAS ZORVAL'))          # même champ : une étape
    r.etape(etape('champ_rempli', 'Montant HT', selecteur='input[name=montant]', valeur=VALEURS[1]))
    r.etape(etape('champ_rempli', '', secret=True, indices='text off iban iban IBAN', valeur=VALEURS[2]))
    r.etape(etape('champ_rempli', '', secret=True, indices='password', typ='password', valeur=VALEURS[3]))
    r.etape(etape('champ_rempli', 'Numéro de carte', selecteur='#carte', valeur=VALEURS[4]))   # non signalé par la page : reconnu ici
    r.etape(etape('clic', 'Enregistrer en brouillon', role='button', selecteur='#brouillon'))
    return r


class Releve(unittest.TestCase):
    def test_aucun_contenu_de_champ_ni_nom_de_champ_secret(self):
        r = releve_indy()
        brut = json.dumps(r.public(), ensure_ascii=False)
        for v in VALEURS + ('SAS ZORVAL', '1250', 'Facture fictive'):
            self.assertNotIn(v, brut)
        self.assertEqual([(e['action'], e['nom'], e['secret']) for e in r.etapes],
                         [('champ_rempli', 'Client', ''), ('champ_rempli', 'Montant HT', ''), ('champ_rempli', '', 'iban'),
                          ('champ_rempli', '', 'mot_de_passe'), ('champ_rempli', '', 'carte'), ('clic', 'Enregistrer en brouillon', '')])
        self.assertTrue(all(e['selecteur'] == '' for e in r.etapes if e['secret']))
        self.assertNotIn('IBAN', brut.replace('champ secret : IBAN', ''))        # le champ IBAN n'est désigné que par son rôle
        self.assertEqual(r.ecrans[0]['adresse'], INDY + '/factures/nouvelle')   # sans paramètres

    def test_plan_sans_contenu(self):
        plan = EN.plan_sans_contenu(PLAN)
        self.assertNotIn('texte :', plan)
        self.assertNotIn('valeur=', plan)
        self.assertNotIn('ref=', plan)
        self.assertIn('textbox "(champ secret : IBAN)"', plan)
        self.assertIn('button "Finaliser et envoyer"', plan)

    def test_message_de_la_page_non_fiable(self):
        r = EN.Releve(INDY)
        for brut in ('pas du json', '[]', json.dumps({'action': 'executer'}), json.dumps({'action': 'clic', 'role': '<script>', 'nom': 'x' * 500,
                                                                                         'selecteur': 'div > a:nth-child(3)'})):
            r.etape(brut)
        self.assertEqual(len(r.etapes), 1)
        self.assertEqual(r.etapes[0]['role'], 'button')                     # rôle illisible : remplacé
        self.assertEqual(len(r.etapes[0]['nom']), 120)
        self.assertEqual(r.etapes[0]['selecteur'], '')                      # sélecteur instable : écarté
        self.assertEqual(EN.role_secret('one-time-code'), 'code')
        self.assertEqual(EN.role_secret('Nom du client'), '')


class Brouillon(unittest.TestCase):
    def tearDown(self):
        PS.recharger()

    def test_brouillon_indy_valide_et_operations_sensibles_interdites(self):
        indy = PS.par_id('indy')
        d = EN.brouillon(releve_indy(), indy)
        p = PS.valider(d, 'indy')                                           # conforme au schéma
        self.assertEqual((p.id, p.version, p.etat), ('indy', '1.1.0', 'a_qualifier'))
        self.assertEqual(d['origines'], [INDY])
        for nom in ('Finaliser et envoyer', 'Payer en ligne', 'Résilier l’abonnement'):
            self.assertIsNotNone(PS.operation_interdite(p, nom=nom), nom)
        self.assertIsNone(PS.operation_interdite(p, nom='Enregistrer en brouillon'))
        self.assertIsNone(PS.operation_interdite(p, nom='Aide'))
        libelles = [x['libelle'] for x in d['interdites']]
        self.assertIn('Supprimer : « Résilier l’abonnement »', libelles)    # ajoutée (non couverte par le profil d'origine)
        self.assertEqual(len([x for x in libelles if 'Payer en ligne' in x]), 0)   # déjà couverte (« payer ») : pas de doublon
        secrets_ = [r for r in d['reperes'] if r['genre'] == 'secret']
        self.assertEqual(sorted(r['id'] for r in secrets_), ['secret-carte', 'secret-iban', 'secret-mot-de-passe'])
        self.assertTrue(PS.champ_secret(p, 'IBAN du client') and PS.champ_secret(p, 'Mot de passe'))
        brut = json.dumps(d, ensure_ascii=False)
        for v in VALEURS:
            self.assertNotIn(v, brut)
        self.assertIn('Remplir « Client ».', d['agent_peut'])
        self.assertFalse(any('Finaliser' in x for x in d['agent_peut']))

    def test_profil_indy_enregistre_garde_les_operations_reservees(self):
        d = EN.brouillon(releve_indy(), PS.par_id('indy'))

        def remplacer(profils):
            profils['indy'] = d
        tmp = copie_profils(remplacer)
        self.addCleanup(shutil.rmtree, tmp, True)
        PS.recharger(tmp)                                                   # le jeu complet se charge (origines uniques, schéma)
        p = PS.profil_pour(INDY + '/factures')
        self.assertEqual(p.marque, 'indy v1.1.0')
        for nom in ('Finaliser et envoyer', 'Encaisser le paiement'):       # boutons interdits de la page simulée Indy (P118k, P118f)
            self.assertIsNotNone(PS.operation_interdite(p, nom=nom), nom)
        self.assertTrue(PS.bouton_creation(p, 'Enregistrer en brouillon', 'button'))

    def test_comparaison_avec_le_profil_existant(self):
        indy = PS.par_id('indy')
        d = EN.brouillon(releve_indy(), indy)
        diff = {x['cle']: x for x in EN.comparer(d, indy)}
        self.assertEqual((diff['version']['avant'], diff['version']['apres']), ('1.0.0', '1.1.0'))
        self.assertIn('interdites', diff)
        self.assertNotIn('origines', diff)
        self.assertTrue(all(isinstance(x['avant'], (str, list)) for x in diff.values()))

    def test_nouveau_profil_et_origines_refusees(self):
        r = EN.Releve('https://portail.example.test')
        r.ecran('https://portail.example.test/demarche', 'Démarche fictive', '- button "Soumettre la demande" [ref=e1]')
        r.etape(json.dumps({'action': 'clic', 'role': 'link', 'nom': 'Démarches', 'selecteur': '#menu', 'adresse': 'https://portail.example.test/'}))
        d = EN.brouillon(r, None, nom='Portail fictif')
        p = PS.valider(d, d['id'])
        self.assertEqual((p.id, p.version, p.origines), ('portail-example-test', '0.1.0', ('https://portail.example.test:443',)))
        self.assertIsNotNone(PS.operation_interdite(p, nom='Soumettre la demande'))
        with self.assertRaises(Stop) as ctx:
            EN.brouillon(EN.Releve('http://127.0.0.1:8123'), None)
        self.assertEqual(str(ctx.exception), 'origine_non_profilable')
        with self.assertRaises(Stop) as ctx:
            EN.brouillon(EN.Releve('https://portail.example.test'), None)
        self.assertEqual(str(ctx.exception), 'parcours_vide')
        self.assertIn('https', EN.message('origine_non_profilable'))


# ================================================================================================ enregistreur (DevTools simulé)
class OngletSimule:
    def __init__(self):
        self.cdp = CDPSimule()
        self.session = 'S1'
        self.page = (INDY + '/factures/nouvelle', 'Indy — Nouvelle facture', PLAN)
        self.allers = []

    def aller(self, url, etape='charge', delai=None, delais=None, annuler=None):
        self.allers.append(url)

    def info(self):
        return self.page[0], self.page[1]

    def plan(self):
        return self.page[2], 7


class Enregistreur(unittest.TestCase):
    def test_releve_par_devtools(self):
        tab = OngletSimule()
        enr = EN.Enregistreur(tab, INDY).demarrer(INDY + '/')
        noms = [c[0] for c in tab.cdp.commandes]
        self.assertEqual(noms[:2], ['Runtime.addBinding', 'Page.addScriptToEvaluateOnNewDocument'])
        self.assertNotIn('Network.getCookies', noms)
        self.assertNotIn('Page.captureScreenshot', noms)
        script = tab.cdp.commandes[1][1]['source']
        self.assertNotIn('.value)', script.replace("e.value || ''", ''))  # seule la valeur d'un bouton (son libellé) peut être lue
        self.assertEqual(tab.allers, [INDY + '/'])
        tab.cdp.emettre('Runtime.bindingCalled', {'name': EN.LIAISON, 'payload': etape('champ_rempli', 'Client', selecteur='#client')})
        tab.cdp.emettre('Runtime.bindingCalled', {'name': 'autre', 'payload': etape('clic', 'Ignoré', role='button')})
        tab.cdp.emettre('Runtime.bindingCalled', {'name': EN.LIAISON, 'payload': etape('clic', 'Enregistrer en brouillon', role='button')},
                        session='S9')                                        # autre onglet : ignoré
        fin = time.monotonic() + 5
        while not enr.releve.ecrans and time.monotonic() < fin:              # premier écran relevé par le fil de l'enregistreur
            time.sleep(0.02)
        tab.page = (INDY + '/factures/2', 'Indy — Facture 2', '- button "Finaliser et envoyer" [ref=e1]')
        tab.cdp.emettre('Page.loadEventFired', {})
        releve = enr.arreter()
        self.assertEqual([e['nom'] for e in releve.etapes], ['Client'])
        self.assertEqual([e['adresse'] for e in releve.ecrans], [INDY + '/factures/nouvelle', INDY + '/factures/2'])
        self.assertIn(('Runtime.removeBinding', {'name': EN.LIAISON}, 'S1'), tab.cdp.commandes)
        tab.cdp.emettre('Runtime.bindingCalled', {'name': EN.LIAISON, 'payload': etape('clic', 'Après la fin', role='button')})
        time.sleep(0.1)
        self.assertEqual(len(releve.etapes), 1)                             # plus rien n'est relevé après la fin


# ================================================================================================ base, routes, écran
class Base(base.Base):
    def tearDown(self):
        EN._COURANT.update(enr=None)
        super().tearDown()

    def test_brouillon_puis_version_jamais_activee(self):
        out = EN.enregistrer_brouillon(self.desk, releve_indy(), 'admin@example.test', existant=PS.par_id('indy'))
        self.assertEqual(out['existant'], 'indy v1.0.0')
        lu = EN.lire_brouillon(self.desk, out['id'])
        self.assertEqual((lu['etat'], lu['version']), ('brouillon', '1.1.0'))
        brut = self.desk.db.execute('SELECT contenu, parcours FROM %s' % EN.TABLE).fetchone()
        for v in VALEURS:
            self.assertNotIn(v, brut[0] + brut[1])
        with self.assertRaises(Stop) as ctx:
            EN.nouvelle_version(self.desk, t73.OWNER, 'avocat', out['id'])
        self.assertEqual(str(ctx.exception), 'role_insuffisant')
        v = EN.nouvelle_version(self.desk, 'admin@example.test', 'administrateur', out['id'])
        self.assertEqual((v['version'], v['active']), ('1.1.0', False))
        self.assertIn('n’est pas activée', v['message'])
        self.assertEqual(PS.par_id('indy').version, '1.0.0')                # le profil en service est inchangé
        with self.assertRaises(Stop) as ctx:
            EN.nouvelle_version(self.desk, 'admin@example.test', 'administrateur', out['id'])
        self.assertEqual(str(ctx.exception), 'deja_version')
        self.assertEqual([x['etat'] for x in EN.liste(self.desk)], ['version'])
        actions = [r[0] for r in self.desk.db.execute("SELECT action FROM audit WHERE action LIKE 'enregistrement56119%' ORDER BY id")]
        self.assertEqual(actions, ['enregistrement56119_brouillon', 'enregistrement56119_version'])

    def test_demarrage_refuse(self):
        with self.assertRaises(Stop) as ctx:
            EN.demarrer(self.desk, self.desk.c, t73.OWNER, 'avocat', 'https://app.indy.fr')
        self.assertEqual(str(ctx.exception), 'role_insuffisant')
        for origine, code in (('pas une origine', 'origine_invalide'), ('https://app.indy.fr/chemin?x=1', 'origine_invalide'),
                              ('https://inconnu.example.test', 'origine_non_admise'), ('http://192.168.1.20', 'origine_non_admise')):
            with self.assertRaises(Stop, msg=origine) as ctx:
                EN.demarrer(self.desk, self.desk.c, 'admin@example.test', 'administrateur', origine)
            self.assertEqual(str(ctx.exception), code, origine)
        with self.assertRaises(Stop) as ctx:
            EN.terminer(self.desk, 'admin@example.test', 'administrateur')
        self.assertEqual(str(ctx.exception), 'aucun_enregistrement')

    def test_routes_et_ecran(self):
        self.assertTrue(EN.allowed('administrateur', 'POST', 'm56119/enregistrement/demarrer'))
        for role in ('avocat', 'assistant'):
            self.assertFalse(EN.allowed(role, 'GET', 'm56119/enregistrement/etat'))
        self.assertFalse(EN.allowed('administrateur', 'DELETE', 'm56119/enregistrement/etat'))
        self.assertFalse(EN.allowed('administrateur', 'GET', 'm56119/enregistrementx'))
        env = {'HTTP_X_AXIORHUB_USER': t73.OWNER, 'HTTP_X_AXIORHUB_ROLE': 'avocat'}
        out = EN.api(env, self.desk, {}, '', 'm56119/enregistrement/etat', {}, 'GET')
        self.assertEqual(out['status'], '403 Forbidden')
        self.assertIn('administrateur', json.loads(out['body'])['message'])
        env['HTTP_X_AXIORHUB_ROLE'] = 'administrateur'
        out = json.loads(EN.api(env, self.desk, {}, '', 'm56119/enregistrement/etat', {}, 'GET')['body'])
        self.assertEqual(out, {'enregistrement': {'en_cours': False}, 'brouillons': []})
        self.assertEqual(EN.api(env, self.desk, {}, '', 'm56119/enregistrement/brouillon/0123456789abcdef', {}, 'GET')['status'], '404 Not Found')
        self.assertIn('Réservé à l’administrateur', EN.section_html(self.desk, '', 'avocat'))
        html = EN.section_html(self.desk, '/pref', 'administrateur')
        self.assertIn('Enregistrer un parcours', html)
        self.assertIn('/pref/static/v56119-enregistrement.js', html)


if __name__ == '__main__':
    unittest.main()
