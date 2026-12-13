"""5.6.121 (lot PI) : marques, dessins et modèles (INPI, EUIPO) et brevets (OEB) depuis AxiorHub.

Faux offices locaux (``faux_pi56121``) ; toute connexion hors de 127.0.0.1 et toute résolution de nom hors de localhost font échouer
l'essai. Données fictives (KERVILAC, ZORVAL, DOS-001) ; identifiants fictifs construits à l'exécution ; dates relatives.
"""
import io
import json
import os
from pathlib import Path
import re
import socket
import unittest
from unittest.mock import patch

from agent import connexions5652 as cx, pi56121 as PI
from agent.common import Stop
from agent.desk import Desk
from dates_relatives import jour
import faux_pi56121 as FP
import test_agent as fx

PREFIX = '/agent-courriel'
ADMIN = ('cabinet', 'administrateur')
AVOCAT = ('durand@example.test', 'avocat')
ASSISTANT = ('martin@example.test', 'assistant')
_vrai_connect = socket.socket.connect
_vrai_create = socket.create_connection
_vrai_getaddrinfo = socket.getaddrinfo


def _local_seulement(adresse):
    hote = adresse[0] if isinstance(adresse, tuple) else adresse
    if hote not in ('127.0.0.1', 'localhost', '::1'):
        raise AssertionError('aucun appel réseau réel dans ces essais : ' + str(hote))


def _connect(self, adresse):
    _local_seulement(adresse)
    return _vrai_connect(self, adresse)


def _create(adresse, *a, **k):
    _local_seulement(adresse)
    return _vrai_create(adresse, *a, **k)


def _getaddrinfo(hote, *a, **k):
    if hote not in ('127.0.0.1', 'localhost', '::1'):
        raise AssertionError('résolution de nom interdite dans ces essais : ' + str(hote))
    return _vrai_getaddrinfo(hote, *a, **k)


class Base(unittest.TestCase):
    def setUp(self):
        self.f = fx.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        stockage = self.f.base / 'stockage'
        (stockage / 'Dossiers' / 'DEMO').mkdir(parents=True)
        self.stockage = stockage
        self.f.c['nextcloud'] = {'local_path': str(stockage), 'roots': ['/Dossiers']}
        for cible, nom, fn in ((socket.socket, 'connect', _connect), (socket, 'create_connection', _create), (socket, 'getaddrinfo', _getaddrinfo)):
            p = patch.object(cible, nom, fn)
            p.start()
            self.addCleanup(p.stop)
        self.faux = FP.FauxPI(fin_protection=jour(400).isoformat())
        self.addCleanup(self.faux.arreter)
        self.fab = FP.fabrique(self.faux)
        p = patch.object(cx, 'HTTP_FACTORY', self.fab)
        p.start()
        self.addCleanup(p.stop)
        self.strict(False)
        PI.oublier_jetons()
        self.addCleanup(PI.oublier_jetons)
        self.d = Desk(self.f.c)
        self.addCleanup(self.d.db.close)
        self.auth = {'origin': 'https://cabinet.example.test', 'csrf': 'test-csrf', 'prefix': PREFIX}

    def strict(self, valeur):
        p = patch('agent.selection_sources5697.local_strict', lambda desk: valeur)
        p.start()
        self.addCleanup(p.stop)

    def connecter(self, provider, champs=None, env=None):
        data = {'provider': provider, 'portee': 'cabinet', **(champs or {})}
        if env:
            data['environment'] = env
        return cx.save(self.d, *ADMIN, data)

    def tout_regler(self):
        self.connecter(PI.P_INPI, {'identifiant': FP.INPI_ID, 'mot_de_passe': FP.INPI_MDP})
        self.connecter(PI.P_EUIPO, {'client_id': FP.EUIPO_ID, 'client_secret': FP.EUIPO_SECRET}, env='production')
        self.connecter(PI.P_OEB, {'cle': FP.OEB_CLE, 'secret': FP.OEB_SECRET})

    def chercher(self, data, acteur=ADMIN, confirmer=False):
        ap = PI.apercu(self.d, *acteur, data)
        return PI.rechercher(self.d, *acteur, {**data, 'empreinte': ap['empreinte'], **({'confirmer_donnee_dossier': True} if confirmer else {})})

    def api(self, route, data=None, acteur=ADMIN, methode='POST'):
        raw = json.dumps(data or {}).encode()
        env = {'REQUEST_METHOD': methode, 'HTTP_ORIGIN': self.auth['origin'], 'HTTP_X_CSRF_TOKEN': 'test-csrf', 'CONTENT_TYPE': 'application/json',
               'CONTENT_LENGTH': str(len(raw)), 'wsgi.input': io.BytesIO(raw), 'HTTP_X_AXIORHUB_ROLE': acteur[1], 'HTTP_X_AXIORHUB_USER': acteur[0]}
        out = PI.api(env, self.d, self.auth, PREFIX, PI.PREFIXE + route, {}, methode)
        out['json'] = json.loads(out['body'])
        return out

    def secrets(self):
        return (FP.INPI_MDP, FP.EUIPO_SECRET, FP.OEB_SECRET, FP.OEB_CLE, FP.INPI_ID)


MARQUE = {'nature': 'marque', 'signe': 'KERVILAC', 'classes': '9, 42', 'offices': [PI.P_INPI, PI.P_EUIPO], 'mode': 'exact'}


# ---------------------------------------------------------------------------------------------------- fiches, réglage, désactivation
class Fiches(Base):
    def test_PI01_trois_fiches_a_part_hors_outils_de_l_agent_et_carte_des_parametres(self):
        self.assertEqual(set(cx.PROVIDERS_PI56121), {PI.P_INPI, PI.P_EUIPO, PI.P_OEB})
        self.assertNotIn(PI.P_INPI, cx.PROVIDERS)
        caps_agent = {c for c, _ in cx.TOOLS.values()}
        for spec in cx.PROVIDERS_PI56121.values():
            self.assertFalse(set(spec['caps']) & caps_agent, spec['label'])
            self.assertTrue(all(f['secret'] for f in spec['fields']), spec['label'])   # identifiants au coffre, jamais en paramètre lisible
        self.tout_regler()
        page = cx.settings_html(self.d, '/p', *ADMIN, {'famille': PI.FAMILLE[0]})
        for attendu in ('INPI — Marques, dessins et modèles (API PI)', 'EUIPO — Marques et dessins ou modèles de l’Union', 'OEB — Brevets (Open Patent Services)',
                        'Demander l’accès sur data.inpi.fr', 'Souscrire aux API « Trademark search » et « Design search ».', 'les identifiants restent au coffre'):
            self.assertIn(attendu, page.replace('&#x27;', '’'))
        for s in self.secrets():
            self.assertNotIn(s, page)

    def test_PI02_desactive_tant_que_non_regle_aucun_appel(self):
        etat = PI.etat_offices(self.d)
        self.assertFalse(any(v['regle'] for v in etat['offices'].values()))
        out = self.chercher(MARQUE)
        self.assertEqual(out['etat'], 'erreur')
        self.assertEqual({x['code'] for x in out['erreurs']}, {'inpi_non_regle', 'euipo_non_regle'})
        self.assertIn('Paramètres › Connexions API', out['erreurs'][0]['message'])
        self.assertEqual(self.faux.requetes, [])
        # capacité décochée par l'administrateur : office toujours désactivé
        self.connecter(PI.P_EUIPO, {'client_id': FP.EUIPO_ID, 'client_secret': FP.EUIPO_SECRET, 'cap_marques_rechercher': False}, env='production')
        out = self.chercher({**MARQUE, 'offices': [PI.P_EUIPO]})
        self.assertEqual([x['code'] for x in out['erreurs']], ['euipo_non_regle'])
        self.assertEqual(self.faux.requetes, [])

    def test_PI03_tester_la_connexion_de_chaque_office_et_identifiants_refuses(self):
        for pid, champs in ((PI.P_INPI, {'identifiant': FP.INPI_ID, 'mot_de_passe': FP.INPI_MDP}),
                            (PI.P_EUIPO, {'client_id': FP.EUIPO_ID, 'client_secret': FP.EUIPO_SECRET}),
                            (PI.P_OEB, {'cle': FP.OEB_CLE, 'secret': FP.OEB_SECRET})):
            vue = self.connecter(pid, champs)
            out = cx.test(self.d, *ADMIN, vue['id'])
            self.assertTrue(out['ok'], (pid, out.get('erreur')))
        self.assertEqual(cx._row(self.d, vue['id'])['environment'], 'production')        # OEB : pas de bac à sable
        PI.oublier_jetons()
        vue = self.connecter(PI.P_OEB, {'secret': 'secret-' + 'faux'})
        out = cx.test(self.d, *ADMIN, vue['id'])
        self.assertEqual(out['erreur'], 'oeb_identifiants_refuses')
        vue = self.connecter(PI.P_INPI, {'mot_de_passe': 'faux-' + 'mdp'})
        self.assertEqual(cx.test(self.d, *ADMIN, vue['id'])['erreur'], 'inpi_identifiants_refuses')
        self.assertIn('compte technique', PI.message('inpi_identifiants_refuses'))


# ---------------------------------------------------------------------------------------------------- ce qui part, politique, local strict
class CeQuiPart(Base):
    def test_PI04_apercu_montre_exactement_ce_qui_part_sans_secret_ni_dossier(self):
        self.tout_regler()
        ap = PI.apercu(self.d, *AVOCAT, {**MARQUE, 'dossier': 'DOS-001', 'mode': 'contient'})
        envois = {x['office']: x for x in ap['envois']}
        self.assertEqual(envois[PI.P_INPI]['envoi'], '[NGram_Mark=KERVILAC] ET [ClassNumber=(9 OU 42)]')
        self.assertEqual(envois[PI.P_EUIPO]['envoi'], 'wordMarkSpecification.verbalElement=="*KERVILAC*" and niceClasses=in=(9,42)')
        self.assertEqual(envois[PI.P_EUIPO]['hote'], 'api.euipo.europa.eu')
        self.assertFalse(ap['donnee_dossier'])
        texte = json.dumps(ap, ensure_ascii=False)
        for s in self.secrets():
            self.assertNotIn(s, texte)
        self.assertNotIn('DOS-001', json.dumps(ap['envois']))
        self.assertEqual(self.faux.requetes, [])                                      # l'aperçu n'envoie rien
        # jokers et syntaxe des offices retirés des termes (aucune injection dans la requête)
        ap = PI.apercu(self.d, *AVOCAT, {**MARQUE, 'signe': 'KER*VI] OU [Mark=(x)', 'offices': [PI.P_INPI]})
        self.assertEqual(ap['envois'][0]['envoi'], '[Mark_Exp=KER VI ou Mark x] ET [ClassNumber=(9 OU 42)]')
        for mauvais, code in (({'classes': '9, 99'}, 'pi_classes_invalides'), ({'signe': 'K'}, 'pi_signe_requis'), ({'offices': []}, 'pi_office_requis')):
            with self.assertRaises(Stop) as ctx:
                PI.apercu(self.d, *AVOCAT, {**MARQUE, **mauvais})
            self.assertEqual(str(ctx.exception), code)

    def test_PI05_empreinte_exigee_sinon_rien_ne_part(self):
        self.tout_regler()
        for empreinte in ('', 'autre'):
            with self.assertRaises(Stop) as ctx:
                PI.rechercher(self.d, *ADMIN, {**MARQUE, 'empreinte': empreinte})
            self.assertEqual(str(ctx.exception), 'pi_apercu_requis')
        ap = PI.apercu(self.d, *ADMIN, MARQUE)
        with self.assertRaises(Stop):                                                  # termes changés après l'aperçu
            PI.rechercher(self.d, *ADMIN, {**MARQUE, 'signe': 'ZORVAL', 'empreinte': ap['empreinte']})
        self.assertEqual(self.faux.requetes, [])

    def test_PI06_mode_local_strict_aucune_tentative(self):
        self.tout_regler()
        self.strict(True)
        ap = PI.apercu(self.d, *ADMIN, MARQUE)
        self.assertTrue(ap['local_strict'])
        with self.assertRaises(Stop) as ctx:
            PI.rechercher(self.d, *ADMIN, {**MARQUE, 'empreinte': ap['empreinte']})
        self.assertEqual(str(ctx.exception), 'mode_local_strict')
        row = PI.connexion(self.d, PI.P_OEB, PI.CAP_BREVETS)
        self.assertEqual(cx.test(self.d, *ADMIN, row['id'])['erreur'], 'mode_local_strict')   # même « Tester » ne tente rien
        self.assertEqual(self.faux.requetes, [])
        self.assertEqual(self.fab.client.adresses, [])
        self.assertIn('local strict', PI.page_html(self.d, PREFIX, {}, *ADMIN))

    def test_PI07_politique_qui_refuse_aucun_appel_puis_prestataire_admis(self):
        from agent import data_policy5689 as dp
        self.tout_regler()
        dp.enregistrer(self.d, {'mode': 'cloud', 'version': 0}, 'cabinet')
        out = self.chercher(MARQUE)
        self.assertEqual({x['code'] for x in out['erreurs']}, {'prestataire_non_admis'})
        self.assertIn('registre des prestataires', out['erreurs'][0]['message'])
        self.assertEqual(self.faux.requetes, [])
        lignes = {r['id']: r for r in dp.synchroniser(self.d)}
        self.assertFalse(lignes[PI.P_EUIPO]['admis'])                                 # inscrit au registre, jamais admis d'office
        self.assertEqual(lignes[PI.P_OEB]['hote'], 'ops.epo.org')
        dp.enregistrer_prestataire(self.d, {**lignes[PI.P_EUIPO], 'admis': True, 'public': True, 'version': lignes[PI.P_EUIPO]['revision']}, 'cabinet')
        out = self.chercher({**MARQUE, 'offices': [PI.P_EUIPO]})
        self.assertEqual(out['etat'], 'fait')
        self.assertEqual(set(self.faux.offices()), {'euipo'})
        db = dp._ouvrir(self.f.c['state_dir'])
        try:
            decisions = [dict(r) for r in db.execute("SELECT * FROM policy_decisions5689 WHERE destination LIKE 'pi_%'")]
        finally:
            db.close()
        self.assertTrue(decisions and all(r['finalite'] == PI.FINALITE for r in decisions))
        self.assertNotIn('KERVILAC', json.dumps(decisions))                          # le journal des décisions ne garde pas les termes

    def test_PI08_donnee_du_cabinet_demande_une_confirmation_expresse(self):
        self.tout_regler()
        data = {'nature': 'dessin', 'titulaire': 'Client DEMO', 'locarno': '', 'offices': [PI.P_EUIPO]}
        ap = PI.apercu(self.d, *AVOCAT, data)
        self.assertTrue(ap['donnee_dossier'])
        with self.assertRaises(Stop) as ctx:
            PI.rechercher(self.d, *AVOCAT, {**data, 'empreinte': ap['empreinte']})
        self.assertEqual(str(ctx.exception), 'pi_donnee_dossier_a_confirmer')
        self.assertEqual(self.faux.requetes, [])
        out = PI.rechercher(self.d, *AVOCAT, {**data, 'empreinte': ap['empreinte'], 'confirmer_donnee_dossier': True})
        self.assertEqual(out['etat'], 'fait')
        self.assertEqual(self.d.db.execute('SELECT confirme FROM pi56121_recherches WHERE id=?', (out['id'],)).fetchone()[0], 1)
        self.assertFalse(PI.donnee_du_cabinet(self.f.c, 'KERVILAC'))                  # un signe en capitales n'est pas un nom de client


# ---------------------------------------------------------------------------------------------------- recherches sur les faux offices
class Recherches(Base):
    def test_PI09_marque_inpi_et_euipo_pistes_sourcees_datees_sans_conclusion(self):
        self.tout_regler()
        out = self.chercher(MARQUE)
        self.assertEqual(out['etat'], 'fait')
        self.assertEqual(out['totaux'], {'INPI': 2, 'EUIPO': 1})
        par = {(p['office'], p['numero']): p for p in out['pistes']}
        inpi = par[('INPI', 'FR4900001')]
        self.assertEqual((inpi['intitule'], inpi['classes'], inpi['titulaire'], inpi['depot']), ('KERVILAC', ['9', '42'], 'ZORVAL SAS', '2021-05-04'))
        self.assertEqual(inpi['lien'], 'https://data.inpi.fr/marques/FR4900001')
        eu = par[('EUIPO', '018900001')]
        self.assertEqual((eu['statut'], eu['expiration']), ('Enregistrée', '2032-02-10'))
        self.assertEqual(eu['lien'], 'https://euipo.europa.eu/eSearch/#details/trademarks/018900001')
        self.assertTrue(all(p['lu_le'] == out['lu_le'] and p['lien'].startswith('https://') for p in out['pistes']))
        self.assertIn('Pistes à vérifier', out['avertissement'])
        self.assertNotRegex(json.dumps(out['pistes'], ensure_ascii=False), r'(?i)\bdisponible\b|contrefa')
        # ce qui est parti : les termes seulement ; les identifiants seulement vers la connexion de l'office
        recherche_inpi = [r for r in self.faux.requetes if r[2].endswith('/marques/search')][0]
        self.assertEqual(json.loads(recherche_inpi[4])['query'], '[Mark_Exp=KERVILAC] ET [ClassNumber=(9 OU 42)]')
        for office, methode, chemin, entetes, corps in self.faux.requetes:
            if chemin.endswith(('/auth/login', '/oidc/accessToken')):
                continue
            brut = chemin + json.dumps(entetes) + corps.decode('utf-8', 'replace')
            for s in self.secrets():
                self.assertNotIn(s, brut, chemin)
            self.assertNotIn('DOS-001', brut)
        # journal : la recherche, ses termes et ses pistes ; jamais un secret
        row = dict(self.d.db.execute('SELECT * FROM pi56121_recherches WHERE id=?', (out['id'],)).fetchone())
        self.assertEqual(row['etat'], 'fait')
        for s in self.secrets():
            self.assertNotIn(s, json.dumps(row, ensure_ascii=False))
        # deuxième recherche : session et jeton gardés en mémoire (aucune nouvelle connexion)
        jetons = self.faux.jetons_emis
        self.chercher({**MARQUE, 'signe': 'KERVILAK'})
        self.assertEqual(self.faux.jetons_emis, jetons)

    def test_PI10_quota_ou_erreur_d_un_office_message_lisible_les_autres_continuent(self):
        self.tout_regler()
        self.faux.erreur = {'euipo': 429}
        out = self.chercher(MARQUE)
        self.assertEqual(out['etat'], 'partiel')
        self.assertEqual(out['erreurs'], [{'office': 'EUIPO', 'code': 'pi_quota_atteint', 'message': PI.MESSAGES['pi_quota_atteint']}])
        self.assertEqual(len(out['pistes']), 2)
        self.faux.erreur = {'inpi': 500, 'euipo': 400}
        PI.oublier_jetons()
        out = self.chercher(MARQUE)
        self.assertEqual(out['etat'], 'erreur')
        self.assertEqual({x['code'] for x in out['erreurs']}, {'pi_office_indisponible', 'pi_requete_refusee'})
        self.faux.erreur = {'oeb': 403}
        out = self.chercher({'nature': 'brevet', 'mots': 'panneau solaire'})
        self.assertEqual(out['erreurs'][0]['code'], 'oeb_refus_ou_quota')
        self.assertIn('quota hebdomadaire', out['erreurs'][0]['message'])
        for x in out['erreurs']:
            self.assertNotRegex(x['message'], r'\b[a-z]+_[a-z_]+\b')               # aucun code brut à l'écran

    def test_PI11_cle_absente_message_clair_sans_appel(self):
        self.connecter(PI.P_OEB, {})
        self.connecter(PI.P_INPI, {'identifiant': FP.INPI_ID})
        out = self.chercher({'nature': 'brevet', 'deposant': 'ZORVAL'})
        self.assertEqual(out['erreurs'][0]['code'], 'oeb_cle_absente')
        self.assertIn('Aucune clé OEB', out['erreurs'][0]['message'])
        out = self.chercher({**MARQUE, 'offices': [PI.P_INPI]})
        self.assertEqual(out['erreurs'][0]['code'], 'inpi_identifiants_absents')
        self.assertEqual(self.faux.requetes, [])

    def test_PI12_dessins_et_modeles_titulaire_et_classe_de_locarno(self):
        self.tout_regler()
        out = self.chercher({'nature': 'dessin', 'titulaire': 'ZORVAL', 'locarno': '26.05', 'offices': [PI.P_INPI, PI.P_EUIPO]})
        self.assertEqual(out['etat'], 'fait')
        types = {(p['office'], p['type'], p['numero']) for p in out['pistes']}
        self.assertEqual(types, {('INPI', 'dessin', '20249999-001'), ('EUIPO', 'dessin', '000999999-0001')})
        eu = [p for p in out['pistes'] if p['office'] == 'EUIPO'][0]
        self.assertEqual(eu['lien'], 'https://euipo.europa.eu/eSearch/#details/designs/000999999-0001')
        q = [r for r in self.faux.requetes if '/design-search/designs' in r[2]][0][2]
        self.assertIn('locarnoClasses%3Din%3D%2826.05%29', q)
        with self.assertRaises(Stop):
            PI.apercu(self.d, *ADMIN, {'nature': 'dessin', 'locarno': '99', 'offices': [PI.P_INPI]})

    def test_PI13_brevets_oeb_mots_cles_deposant_numero_statut_legal_et_famille(self):
        self.tout_regler()
        out = self.chercher({'nature': 'brevet', 'mots': 'panneau solaire', 'deposant': 'ZORVAL'})
        [p] = out['pistes']
        self.assertEqual((p['numero'], p['intitule'], p['titulaire'], p['enregistrement']),
                         ('EP4000001A1', 'Support de panneau solaire (fictif)', 'ZORVAL SA [FR]', '2023-03-15'))
        self.assertEqual(p['lien'], 'https://worldwide.espacenet.com/patent/search?q=pn%3DEP4000001A1')
        recherche = [r for r in self.faux.requetes if '/search/biblio' in r[2]][0]
        self.assertEqual({k.lower(): v for k, v in recherche[3].items()}.get('x-ops-range'), '1-20')
        self.assertIn('q=ta+all+%22panneau+solaire%22+and+pa%3D%22ZORVAL%22', recherche[2])
        out = self.chercher({'nature': 'brevet', 'mots': 'INTROUVABLE'})            # OPS : 404 = aucun résultat
        self.assertEqual((out['etat'], out['pistes']), ('fait', []))
        out = self.chercher({'nature': 'titre', 'office': PI.P_OEB, 'numero': 'EP 4 000 001 A1'})
        [t] = out['pistes']
        self.assertEqual([e['date'] for e in t['evenements']], ['2025-01-20', '2023-03-15'])
        self.assertEqual(t['famille'], ['EP4000001A1', 'FR3100001A1'])
        self.assertIn('LAPSED', t['statut'])
        out = self.chercher({'nature': 'titre', 'office': PI.P_OEB, 'numero': 'EP4000999'})
        self.assertEqual(out['erreurs'][0]['code'], 'pi_titre_introuvable')


# ---------------------------------------------------------------------------------------------------- pièce datée, échéance après accord
class Dossier(Base):
    def test_PI14_rattacher_au_dossier_comme_piece_datee_une_seule_fois(self):
        self.tout_regler()
        out = self.chercher({**MARQUE, 'dossier': 'DOS-001'}, acteur=AVOCAT)
        r = PI.rattacher(self.d, *AVOCAT, {'recherche': out['id'], 'rangs': [0, 2]})
        self.assertTrue(r['chemin'].startswith('/Dossiers/DEMO/Propriété industrielle/Recherche d’antériorités — KERVILAC — lue le '))
        fichier = self.stockage / r['chemin'].lstrip('/')
        brut = fichier.read_bytes()
        self.assertTrue(brut.startswith(b'%PDF'))
        from agent._vendor import pypdf
        texte = ''.join(pg.extract_text() for pg in pypdf.PdfReader(io.BytesIO(brut)).pages)
        for attendu in ('KERVILAC', 'data.inpi.fr/marques/FR4900001', 'Lu le', 'Pistes', 'appartient', 'api-gateway.inpi.fr'):
            self.assertIn(attendu, texte)
        self.assertNotIn('KERVILAK', texte)                                          # seulement les résultats choisis
        again = PI.rattacher(self.d, *AVOCAT, {'recherche': out['id'], 'rangs': [2, 0]})
        self.assertTrue(again['deja'])
        self.assertEqual(len(list(fichier.parent.iterdir())), 1)
        with self.assertRaises(Stop) as ctx:
            PI.rattacher(self.d, *ASSISTANT, {'recherche': out['id'], 'rangs': [0]})
        self.assertEqual(str(ctx.exception), 'pi_role_insuffisant')
        with self.assertRaises(Stop) as ctx:                                         # recherche d'un autre compte : introuvable
            PI.rattacher(self.d, 'autre@example.test', 'avocat', {'recherche': out['id'], 'rangs': [0]})
        self.assertEqual(str(ctx.exception), 'pi_recherche_introuvable')
        with self.assertRaises(Stop) as ctx:
            PI.rattacher(self.d, *AVOCAT, {'recherche': out['id'], 'rangs': [], 'dossier': 'DOS-001'})
        self.assertEqual(str(ctx.exception), 'pi_rien_a_rattacher')

    def test_PI15_suivi_d_un_titre_echeance_inscrite_a_l_agenda_apres_accord(self):
        self.tout_regler()
        fin = jour(400).isoformat()
        out = self.chercher({'nature': 'titre', 'office': PI.P_EUIPO, 'numero': '18900001', 'dossier': 'DOS-001'}, acteur=AVOCAT)
        [t] = out['pistes']
        self.assertEqual((t['numero'], t['expiration']), ('018900001', fin))
        prop = PI.inscrire_echeance(self.d, *AVOCAT, {'recherche': out['id'], 'rang': 0})
        self.assertTrue(prop['a_confirmer'])
        self.assertEqual(prop['proposition']['date'], fin)
        self.assertEqual(self.d.db.execute("SELECT COUNT(*) FROM sqlite_master WHERE name='agenda5634'").fetchone()[0] and
                         self.d.db.execute("SELECT COUNT(*) FROM agenda5634").fetchone()[0] or 0, 0)   # rien sans accord
        ok = PI.inscrire_echeance(self.d, *AVOCAT, {'recherche': out['id'], 'rang': 0, 'accord': True})
        self.assertTrue(ok['ok'])
        ev = dict(self.d.db.execute('SELECT * FROM agenda5634 WHERE id=?', (ok['evenement'],)).fetchone())
        self.assertEqual((ev['kind'], ev['matter'], ev['all_day']), ('echeance', 'DOS-001', 1))
        self.assertIn('KERVILAC', ev['title'])
        self.assertIn('lue sur le registre', ev['description'])
        self.assertTrue(PI.inscrire_echeance(self.d, *AVOCAT, {'recherche': out['id'], 'rang': 0, 'accord': True})['deja'])
        self.assertEqual(self.d.db.execute('SELECT COUNT(*) FROM agenda5634').fetchone()[0], 1)
        with self.assertRaises(Stop):
            PI.inscrire_echeance(self.d, *ASSISTANT, {'recherche': out['id'], 'rang': 0, 'accord': True})
        # titre INPI : même suivi, date lue sur le registre
        out = self.chercher({'nature': 'titre', 'office': PI.P_INPI, 'numero': 'FR 4900001'})
        self.assertEqual(out['pistes'][0]['expiration'], fin)
        recherche = [r for r in self.faux.requetes if r[2].endswith('/marques/search')][-1]
        self.assertEqual(json.loads(recherche[4])['query'], '[ApplicationNumber=4900001]')


# ---------------------------------------------------------------------------------------------------- routes, page, export
class Routes(Base):
    def test_PI16_routes_droits_csrf_et_refus_lisibles(self):
        self.assertTrue(PI.allowed('assistant', 'POST', PI.PREFIXE + 'rechercher'))
        self.assertFalse(PI.allowed('assistant', 'POST', PI.PREFIXE + 'rattacher'))
        self.assertFalse(PI.allowed('assistant', 'POST', PI.PREFIXE + 'echeance'))
        self.assertTrue(PI.allowed('avocat', 'POST', PI.PREFIXE + 'echeance'))
        self.assertFalse(PI.allowed('avocat', 'GET', PI.PREFIXE + 'rechercher'))
        self.assertFalse(PI.allowed('client', 'GET', PI.PREFIXE + 'etat'))
        self.tout_regler()
        etat = self.api('etat', methode='GET')
        self.assertEqual(etat['status'], '200 OK')
        self.assertTrue(etat['json']['offices'][PI.P_OEB]['regle'])
        self.assertIn(('Cache-Control', 'private, no-store'), etat['headers'])
        ap = self.api('apercu', MARQUE, acteur=ASSISTANT)
        res = self.api('rechercher', {**MARQUE, 'empreinte': ap['json']['empreinte']}, acteur=ASSISTANT)
        self.assertEqual(res['json']['etat'], 'fait')
        refus = self.api('rattacher', {'recherche': res['json']['id'], 'rangs': [0], 'dossier': 'DOS-001'}, acteur=ASSISTANT)
        self.assertEqual(refus['status'], '403 Forbidden')
        self.assertEqual(refus['json']['message'], PI.MESSAGES['pi_role_insuffisant'])
        self.assertEqual(self.api('inconnu')['status'], '404 Not Found')
        self.assertEqual(self.api('rechercher', MARQUE)['status'], '409 Conflict')
        self.auth = {**self.auth, 'csrf': 'autre'}
        self.assertEqual(self.api('apercu', MARQUE)['status'], '403 Forbidden')
        for code, texte in PI.MESSAGES.items():
            self.assertNotRegex(texte, r'\b[a-z]+_[a-z_0-9]+\b', code)

    def test_PI17_page_et_historique(self):
        self.tout_regler()
        self.chercher(MARQUE, acteur=AVOCAT)
        html = PI.page_html(self.d, PREFIX, {'dossier': 'DOS-001'}, *AVOCAT)
        for attendu in ('Marques, dessins et modèles, brevets', 'Voir ce qui part', 'Lancer la recherche', 'Pistes à vérifier', 'Classes de Nice',
                        'Classe de Locarno', 'Rattacher au dossier comme pièce datée', 'Recherche d’antériorités — KERVILAC', 'value="DOS-001" selected'):
            self.assertIn(attendu, html)
        self.assertNotIn(' style="', html)
        self.assertNotIn('Rattacher au dossier comme pièce datée', PI.page_html(self.d, PREFIX, {}, *ASSISTANT))
        self.assertNotIn('KERVILAC', PI.page_html(self.d, PREFIX, {}, 'autre@example.test', 'avocat'))   # historique propre à chacun

    def test_PI18_tables_declarees_a_l_export(self):
        from agent import export5688
        self.assertIn('pi56121', export5688.MODULES_DECLARANTS)
        tables = {t[2] for t in export5688.tables_exportees()}
        self.assertTrue({'pi56121_recherches', 'pi56121_pieces', 'pi56121_echeances'} <= tables)


if __name__ == '__main__':
    unittest.main()
