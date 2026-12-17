"""5.6.121 (lot QL) : source publique « vie privée au Canada » (movahedi.ca) pour le profil Québec.

Faux serveur local (``faux_vieprivee56121``) ; toute connexion hors de 127.0.0.1 et toute résolution de nom hors de localhost font échouer
l'essai. Données fictives (DURAND, DOS-001, ZORVAL) ; dates relatives.
"""
from datetime import timedelta
import io
import json
import socket
import unittest
import uuid
from unittest.mock import patch

from agent import data_policy5689 as dp, vieprivee_ca56121 as V
from agent.common import Stop, private_json
from agent.desk import Desk
import faux_vieprivee56121 as FV
import test_agent as fx

PREFIX = '/agent-courriel'
ADMIN = ('cabinet', 'administrateur')
AVOCAT = ('durand@example.test', 'avocat')
ASSISTANT = ('martin@example.test', 'assistant')
_vrai_connect = socket.socket.connect
_vrai_create = socket.create_connection
_vrai_getaddrinfo = socket.getaddrinfo
LOCAUX = ('127.0.0.1', 'localhost', '::1')


def _local_seulement(adresse):
    hote = adresse[0] if isinstance(adresse, tuple) else adresse
    if hote not in LOCAUX:
        raise AssertionError('aucun appel réseau réel dans ces essais : ' + str(hote))


def _connect(self, adresse):
    _local_seulement(adresse)
    return _vrai_connect(self, adresse)


def _create(adresse, *a, **k):
    _local_seulement(adresse)
    return _vrai_create(adresse, *a, **k)


def _getaddrinfo(hote, *a, **k):
    if hote not in LOCAUX:
        raise AssertionError('résolution de nom interdite dans ces essais : ' + str(hote))
    return _vrai_getaddrinfo(hote, *a, **k)


class Base(unittest.TestCase):
    def setUp(self):
        self.f = fx.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        # un client fictif de plus : DURAND (dossier DOS-002)
        self.f.matters.append({'id': 'DOS-002', 'client_name': 'Monique DURAND', 'references': ['DOS-002'], 'aliases': ['DURAND'],
                               'correspondents': [{'email': 'durand@example.test', 'role': 'client'}]})
        private_json(self.f.matter_file, self.f.matters)
        for cible, nom, fn in ((socket.socket, 'connect', _connect), (socket, 'create_connection', _create), (socket, 'getaddrinfo', _getaddrinfo)):
            p = patch.object(cible, nom, fn)
            p.start()
            self.addCleanup(p.stop)
        self.faux = FV.FauxViePrivee()
        self.addCleanup(self.faux.arreter)
        p = patch.object(V, 'BASE', self.faux.base)
        p.start()
        self.addCleanup(p.stop)
        self.strict(False)
        V._PRETS.clear()
        self.d = Desk(self.f.c)
        self.addCleanup(self.d.db.close)
        self.auth = {'origin': 'https://cabinet.example.test', 'csrf': 'test-csrf', 'prefix': PREFIX}

    def strict(self, valeur):
        p = patch('agent.selection_sources5697.local_strict', lambda desk: valeur)
        p.start()
        self.addCleanup(p.stop)

    def activer(self, actif=True):
        return V.regler(self.d, *ADMIN, {'actif': actif, 'version': V.reglage(self.d)['revision']})

    def api(self, route, data=None, acteur=ADMIN):
        methode = 'GET' if data is None else 'POST'
        raw = json.dumps(data or {}).encode()
        env = {'REQUEST_METHOD': methode, 'HTTP_ORIGIN': self.auth['origin'], 'HTTP_X_CSRF_TOKEN': 'test-csrf', 'CONTENT_TYPE': 'application/json',
               'CONTENT_LENGTH': str(len(raw)), 'wsgi.input': io.BytesIO(raw), 'HTTP_X_AXIORHUB_ROLE': acteur[1], 'HTTP_X_AXIORHUB_USER': acteur[0]}
        out = V.api(env, self.d, self.auth, PREFIX, V.PREFIXE + route, {}, methode)
        out['json'] = json.loads(out['body'])
        return out

    def prestataire(self):
        db = dp._ouvrir(self.f.c['state_dir'])
        try:
            r = db.execute('SELECT * FROM prestataires5689 WHERE id=?', (V.PRESTATAIRE,)).fetchone()
            return dict(r) if r else None
        finally:
            db.close()

    def quebec(self):
        from agent import juridiction56120 as J
        J.ensure_schema(self.d)
        etat = J._etat(self.d)
        J.enregistrer_droit_cabinet(self.d, *ADMIN, {'droit': 'CA-QC', 'version': etat['version'], 'cle': uuid.uuid4().hex, 'confirme': True})


class Desactivee(Base):
    def test_QL01_desactivee_par_defaut_aucun_appel(self):
        self.assertTrue(V.reglage(self.d)['actif'])                                # 5.6.123 : activée par défaut…
        self.d.setting(V.REGLAGE, {'actif': False})                                # … désactivée par l'administrateur : aucun appel
        self.assertFalse(V.reglage(self.d)['actif'])
        with self.assertRaises(Stop) as ctx:
            V.actualiser(self.d, *ADMIN)
        self.assertEqual(str(ctx.exception), 'vpca_desactivee')
        with self.assertRaises(Stop) as ctx:
            V.chercher(self.d, *AVOCAT, {'nature': 'temoin', 'terme': '_ga'})
        self.assertEqual(str(ctx.exception), 'vpca_desactivee')
        self.assertEqual(V.maintenance(self.d), {})
        self.assertEqual(self.faux.requetes, [])
        self.assertIsNone(self.prestataire())                       # rien inscrit tant que l'administrateur n'a rien décidé
        carte = V.carte_reglage_html(self.d, PREFIX, 'administrateur')
        self.assertIn('data-vpca-actif="0"', carte)
        self.assertIn('Source : movahedi.ca, contenu éducatif', carte)
        self.assertIn('data-vpca-desactivee', V.bloc_loi25_html(self.d, PREFIX, 'administrateur'))

    def test_QL02_activation_par_l_administrateur_seul_et_registre_des_prestataires(self):
        refus = self.api('reglage', {'actif': True, 'version': 0}, acteur=AVOCAT)
        self.assertEqual(refus['status'][:3], '403')
        self.assertIn('administrateur', refus['json']['message'])
        out = self.api('reglage', {'actif': True, 'version': 0})
        self.assertEqual(out['status'][:3], '200', out['json'])
        self.assertTrue(V.reglage(self.d)['actif'])
        p = self.prestataire()
        self.assertTrue(p['admis'] and p['public'])
        self.assertEqual((p['hote'], p['nature']), ('movahedi.ca', 'source_publique'))
        conflit = self.api('reglage', {'actif': False, 'version': 0})
        self.assertEqual(conflit['status'][:3], '409')
        self.activer(False)
        self.assertFalse(self.prestataire()['admis'])
        self.assertEqual(self.faux.requetes, [])
        self.assertEqual(self.api('etat', acteur=ASSISTANT)['status'][:3], '403')

    def test_QL03_mode_local_strict_aucune_tentative(self):
        self.activer()
        self.strict(True)
        with self.assertRaises(Stop) as ctx:
            V.actualiser(self.d, *ADMIN)
        self.assertEqual(str(ctx.exception), 'vpca_local_strict')
        with self.assertRaises(Stop) as ctx:
            V.chercher(self.d, *AVOCAT, {'nature': 'temoin', 'terme': '_ga'})
        self.assertEqual(str(ctx.exception), 'vpca_local_strict')
        self.assertEqual(V.maintenance(self.d), {})
        self.assertEqual(self.faux.requetes, [])
        self.assertIn('aucune tentative', V.message('vpca_local_strict'))


class Copie(Base):
    def test_QL04_relecture_au_plus_une_fois_par_jour_etag_et_pagination(self):
        self.activer()
        etats = V.actualiser(self.d, *ADMIN)
        self.assertEqual(etats, {'loi25': 'lu', 'glossaire:1': 'lu', 'glossaire:2': 'lu', 'decisions:1': 'lu', 'incidents': 'lu'})
        self.assertEqual(len(self.faux.requetes), 5)
        self.assertTrue(all(p.startswith('/api/v1/') for p in self.faux.chemins()))
        self.assertIn('/api/v1/glossary?page=2&per_page=50', self.faux.chemins())
        self.assertEqual(len(V.copie(self.d, 'glossaire')['elements']), 61)
        self.assertEqual(V.copie(self.d, 'loi25')['corpus_version'], FV.CORPUS)
        # même jour : rien n'est relu
        etats = V.actualiser(self.d, *ADMIN)
        self.assertTrue(all(v == 'deja_lu_aujourdhui' for v in etats.values()), etats)
        self.assertEqual(len(self.faux.requetes), 5)
        refus = self.api('actualiser', {'cle': 'x' * 8})
        self.assertEqual(refus['json']['error'], 'vpca_deja_lue')
        # lendemain : ETag envoyé, 304, copie gardée
        demain = V._maintenant() + timedelta(days=1)
        etats = V.actualiser(self.d, *ADMIN, maintenant=demain)
        self.assertEqual(set(etats.values()), {'inchange'})
        self.assertTrue(all(h.get('If-None-Match') for _p, h in self.faux.requetes[5:]))
        self.assertEqual(len(V.copie(self.d, 'glossaire')['elements']), 61)
        journal = V.etat(self.d)['journal']
        self.assertTrue(journal and {'at', 'ressource', 'statut', 'code'} == set(journal[0]))

    def test_QL05_copie_locale_lue_hors_ligne(self):
        self.activer()
        V.actualiser(self.d, *ADMIN)
        self.faux.arreter()
        n = len(self.faux.requetes)
        out = V.chercher(self.d, *AVOCAT, {'nature': 'glossaire', 'terme': 'privacy'})
        self.assertEqual(out['total'], 1)
        self.assertEqual(out['mention'], V.MENTION)
        out = V.chercher(self.d, *AVOCAT, {'nature': 'decisions', 'terme': 'ZORVAL'})
        self.assertEqual(out['resultats'][0]['lien'], 'https://example.test/cai/zorval')
        out = V.chercher(self.d, *AVOCAT, {'nature': 'loi25', 'terme': ''})
        self.assertEqual(out['total'], 4)
        self.activer(False)                                          # désactivée : la copie reste lisible, sans appel
        self.assertEqual(V.chercher(self.d, *AVOCAT, {'nature': 'glossaire', 'terme': 'consentement fictif 07'})['total'], 1)
        self.assertEqual(len(self.faux.requetes), n)

    def test_QL06_quota_429_message_et_nouvel_essai_le_lendemain(self):
        self.faux.quota = 2
        self.activer()
        etats = V.actualiser(self.d, *ADMIN)
        self.assertEqual(etats['_arret'], 'quota')
        self.assertEqual(len(self.faux.requetes), 3)
        attente = V.prochain_essai(self.d)
        self.assertTrue(attente > V._iso())
        with self.assertRaises(Stop) as ctx:                          # avant la date : aucun appel
            V.actualiser(self.d, *ADMIN)
        self.assertEqual(str(ctx.exception), 'vpca_quota')
        self.assertEqual(len(self.faux.requetes), 3)
        out = self.api('actualiser', {'cle': 'y' * 8})
        self.assertEqual(out['status'][:3], '429')
        self.assertIn('demain', out['json']['message'])
        self.assertIn('data-vpca-quota', V.carte_reglage_html(self.d, PREFIX, 'administrateur'))
        self.faux.quota = 10_000
        etats = V.actualiser(self.d, *ADMIN, maintenant=V._maintenant() + timedelta(days=2))
        self.assertNotIn('_arret', etats)
        self.assertEqual(V.prochain_essai(self.d), '')


class Demandes(Base):
    def test_QL07_refus_d_une_demande_contenant_une_donnee_de_dossier(self):
        self.activer()
        for terme in ('DOS-001', 'DURAND', 'Client DEMO'):
            with self.assertRaises(Stop) as ctx:
                V.chercher(self.d, *AVOCAT, {'nature': 'temoin' if terme == 'DOS-001' else 'glossaire', 'terme': terme})
            self.assertEqual(str(ctx.exception), 'vpca_donnee_dossier', terme)
        out = self.api('chercher', {'nature': 'decisions', 'terme': 'DURAND'}, acteur=AVOCAT)
        self.assertEqual(out['status'][:3], '422')
        self.assertIn('donnée d’un dossier', out['json']['message'])
        self.assertEqual(self.faux.requetes, [])
        self.assertNotIn('DURAND', json.dumps(V.etat(self.d)))
        with self.assertRaises(Stop) as ctx:
            V.chercher(self.d, *AVOCAT, {'nature': 'temoin', 'terme': 'a b<c>'})
        self.assertEqual(str(ctx.exception), 'vpca_terme_invalide')

    def test_QL08_nom_de_temoin_demande_generale_politique_et_journal(self):
        self.activer()
        out = V.chercher(self.d, *AVOCAT, {'nature': 'temoin', 'terme': '_ga'})
        self.assertEqual(out['resultats'][0]['titre'], '_ga')
        self.assertIn('Fictional vendor', out['resultats'][0]['texte'])
        self.assertEqual(self.faux.chemins(), ['/api/v1/cookies/classify?name=_ga'])
        db = dp._ouvrir(self.f.c['state_dir'])
        try:
            decisions = [dict(r) for r in db.execute('SELECT * FROM policy_decisions5689 WHERE destination=?', (V.PRESTATAIRE,))]
        finally:
            db.close()
        self.assertTrue(decisions and all(r['finalite'] == V.FINALITE and r['autorise'] for r in decisions))
        self.assertNotIn('_ga', json.dumps(decisions))
        self.assertEqual(self.api('chercher', {'nature': 'temoin', 'terme': '_ga'}, acteur=ASSISTANT)['status'][:3], '403')

    def test_QL09_resolution_de_nom_bloquee_hors_faux_serveur(self):
        self.activer()
        with patch.object(V, 'BASE', 'https://movahedi.ca'):
            with self.assertRaises(AssertionError):
                V.chercher(self.d, *AVOCAT, {'nature': 'temoin', 'terme': '_ga'})
        self.assertEqual(self.faux.requetes, [])


class Ecrans(Base):
    def test_QL10_loi25_liste_a_cote_de_la_gouvernance_sans_jamais_dire_conforme(self):
        from agent import loi25_56120 as Q
        Q._PRETS.clear()
        self.quebec()
        self.activer()
        V.actualiser(self.d, *ADMIN)
        html = Q.section_html(self.d, PREFIX, 'administrateur', {})
        self.assertIn('id="vpca-loi25"', html)
        self.assertLess(html.index('id="l25-gouvernance"'), html.index('id="vpca-loi25"'))
        bloc = V.bloc_loi25_html(self.d, PREFIX, 'administrateur')
        self.assertIn('Source : movahedi.ca, contenu éducatif', bloc)
        self.assertIn(FV.CORPUS, bloc)
        self.assertNotIn('conforme', bloc.lower())
        self.assertIn('#l25-gouvernance', bloc)
        self.assertIn('#l25-evaluations', bloc)
        self.assertIn('#l25-incidents', bloc)
        self.assertIn('Aucun écran d’AxiorHub : à apprécier par le responsable', bloc)     # « Consent » : pas d'écran
        self.assertIn('lien officiel à vérifier', bloc)
        self.assertIn('with diligence (fictional test value)', html)                       # rappel dans le registre des incidents
        self.assertIn('reste à l’avocat', html)
        from agent import sources_qc56120 as S
        self.assertIn('id="vpca-reglage"', S.section_html(self.d, PREFIX, 'administrateur'))
        self.assertIn('movahedi.ca', [s[2][0] for s in __import__('agent.sorties56113', fromlist=['SERVICES']).SERVICES if s[0] == 'vie_privee_ca'][0])

    def test_QL11_tables_declarees_a_l_export(self):
        from agent import export5688 as EX
        V.ensure_schema(self.d)
        self.assertIn('vieprivee_ca56121', EX.MODULES_DECLARANTS)
        bilan = EX.perimetre(self.d.db, EX.tables_exportees(), {})
        self.assertFalse([t for t in bilan['non_couvertes'] if t.startswith('vieprivee_ca56121')])


if __name__ == '__main__':
    unittest.main()
