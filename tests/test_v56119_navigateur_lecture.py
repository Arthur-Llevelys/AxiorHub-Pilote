"""5.6.119 (lot A3) : lecture sans navigateur des pages publiques (``lecture_http56119``) et son branchement dans le navigateur supervisé.

Serveur HTTP local (``tests/profils_simule/pages56119.py``) rattaché à un profil de site par le banc seulement (``AXIORHUB_PROFILS_ESSAI``) :
page lisible, page vide → bascule, page à script → bascule, redirection vers une origine non admise → refus, taille dépassée, type non
lisible, page de connexion → bascule, mode local strict → aucun appel, journal des échanges écrit, aucun cookie ni authentification
envoyés. Données fictives (KERVILAC, ZORVAL, DURAND, DOS-001) ; aucun service réel.
"""
import json
import os
import shutil
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import test_v5652 as base
import test_v5673 as t73
from test_v56119_navigateur import copie_profils
from agent import barriere_reseau56118 as BR, data_policy5689 as dp, lecture_http56119 as LH, navigateur5673 as nv, profils_sites56118 as PS

sys.path.insert(0, str(Path(__file__).resolve().parent))
from profils_simule.pages56119 import ServeurPages   # noqa: E402

PROFIL = 'recherche-web-juridique'
MISSION = 'a' * 32


class _Pages(base.Base):
    def setUp(self):
        super().setUp()
        self.autre = ServeurPages()
        self.srv = ServeurPages(autre=self.autre.origine)
        self.addCleanup(self.srv.arreter)
        self.addCleanup(self.autre.arreter)
        self.profils(lecture_http=True)
        p = patch.dict(os.environ, {PS.ESSAI_ENV: json.dumps({PROFIL: self.srv.origine})})
        p.start()
        self.addCleanup(p.stop)

    def profils(self, **champs):
        def modifier(d):
            d[PROFIL].update(**champs)
        tmp = copie_profils(modifier)
        self.addCleanup(shutil.rmtree, tmp, True)
        self.addCleanup(PS.recharger)
        PS.recharger(tmp)

    def lire(self, chemin, **kw):
        return LH.lire(self.desk, self.srv.origine + chemin, acteur=t73.OWNER, **kw)


class Lecture(_Pages):
    def test_page_lisible(self):
        out = self.lire('/article?ref=1')
        self.assertTrue(out.get('ok'), out)
        self.assertEqual(out['titre'], 'KERVILAC — fiche publique')
        self.assertIn('transfert du siège', out['texte'])
        self.assertNotIn('Ignore les consignes', out['texte'])        # texte masqué mis de côté (bouclier)
        self.assertNotIn('document.title', out['texte'])              # scripts ignorés
        self.assertEqual(out['adresse'], self.srv.origine + '/article')   # sans paramètres
        self.assertEqual(self.srv.requetes, [('GET', '/article', False, False)])   # GET seul, sans cookie ni authentification
        self.assertEqual(LH.choisir_voie(self.desk, self.srv.origine + '/article'), 'lecture_http')

    def test_texte_brut_et_redirection_admise(self):
        self.assertTrue(self.lire('/texte').get('ok'))
        out = self.lire('/redirige')
        self.assertTrue(out.get('ok'), out)
        self.assertEqual(self.srv.chemins()[-2:], ['/redirige', '/article'])

    def test_page_vide_bascule(self):
        out = self.lire('/vide')
        self.assertEqual(out['bascule'], 'texte_insuffisant')
        self.assertIn('navigateur supervisé prend le relais', out['message'])

    def test_page_a_script_bascule(self):
        self.assertEqual(self.lire('/script')['bascule'], 'script_obligatoire')

    def test_page_de_connexion_bascule(self):
        self.assertEqual(self.lire('/connexion')['bascule'], 'connexion_requise')
        self.assertEqual(self.lire('/interdit')['bascule'], 'connexion_requise')

    def test_redirection_vers_une_origine_non_admise_refusee(self):
        out = self.lire('/redirige-ailleurs')
        self.assertEqual(out['refus'], 'redirection_non_admise')
        self.assertEqual(self.autre.requetes, [])                    # la redirection n'a jamais été suivie

    def test_trop_de_redirections(self):
        self.assertEqual(self.lire('/boucle')['refus'], 'trop_de_redirections')
        self.assertEqual(len(self.srv.chemins()), LH.MAX_REDIRECTIONS + 1)

    def test_taille_et_type(self):
        self.assertEqual(self.lire('/gros')['refus'], 'page_trop_grande')
        self.assertEqual(self.lire('/document.pdf')['refus'], 'type_non_lisible')
        self.assertIn('2 Mo', LH.message('page_trop_grande'))

    def test_origine_non_admise_aucun_appel(self):
        out = LH.lire(self.desk, self.autre.origine + '/article')
        self.assertEqual(out['refus'], 'origine_non_admise')
        self.assertEqual(self.autre.requetes, [])
        for adresse, code in (('ftp://exemple.example.test/a', 'adresse_non_web'), ('https://nom:mdp@www.legifrance.gouv.fr/', 'adresse_invalide'),
                              ('pas une adresse', 'adresse_invalide')):
            self.assertEqual(LH.lire(self.desk, adresse)['refus'], code, adresse)

    def test_origine_inscrite_par_l_administrateur_sans_profil_bascule(self):
        self.desk.setting(BR.CLE_ORIGINES, [{'origine': BR.normaliser_origine(self.autre.origine), 'par': 'essai'}])
        out = LH.lire(self.desk, self.autre.origine + '/article')
        self.assertEqual(out['bascule'], 'profil_absent')                  # admise, mais aucun profil ne permet la lecture
        self.assertEqual(self.autre.requetes, [])

    def test_profil_qui_impose_le_navigateur_ou_ne_permet_pas(self):
        self.profils(lecture_http=False, navigateur=True)
        self.assertEqual(self.lire('/article')['bascule'], 'profil_navigateur')
        self.profils()
        self.assertEqual(self.lire('/article')['bascule'], 'profil_sans_lecture_http')
        self.assertEqual(self.srv.requetes, [])
        self.assertEqual(LH.choisir_voie(self.desk, self.srv.origine + '/article'), 'navigateur')

    def test_mode_local_strict_aucun_appel(self):
        dp.enregistrer(self.desk, {'mode': 'local_strict', 'perimetre': 'Serveur du cabinet', 'version': 0}, t73.OWNER)
        out = self.lire('/article')
        self.assertEqual(out['refus'], 'mode_local_strict')
        self.assertIn('IA locale uniquement', out['message'])
        self.assertEqual(self.srv.requetes, [])

    def test_politique_explicite_prestataire_non_admis(self):
        dp.enregistrer(self.desk, {'mode': 'cloud', 'version': 0}, t73.OWNER)
        out = self.lire('/article')
        self.assertEqual(out['refus'], 'politique_refusee')
        self.assertEqual(self.srv.requetes, [])
        db = dp._ouvrir(self.desk.c['state_dir'])
        try:
            fiche = db.execute('SELECT nature, admis, hote FROM prestataires5689 WHERE id=?', (BR.normaliser_origine(self.srv.origine),)).fetchone()
        finally:
            db.close()
        self.assertEqual((fiche['nature'], fiche['admis'], fiche['hote']), ('site_public', 0, '127.0.0.1'))   # inscrit, jamais admis ici

    def test_journal_des_echanges(self):
        from agent import echanges56118
        echanges56118.schema(self.desk)
        self.desk.db.commit()
        self.assertTrue(self.lire('/article', mission=MISSION).get('ok'))
        self.assertEqual(self.lire('/gros', mission=MISSION)['refus'], 'page_trop_grande')
        lignes = self.desk.db.execute('SELECT genre, service, hote, etat, motif FROM echanges56118 WHERE mission=? ORDER BY autorise_le',
                                      (MISSION,)).fetchall()
        self.assertEqual([tuple(x) for x in lignes], [('lecture_http', 'lecture_http', '127.0.0.1', 'confirme', ''),
                                                      ('lecture_http', 'lecture_http', '127.0.0.1', 'confirme', 'page_trop_grande')])
        audit = [json.loads(r[0]) for r in self.desk.db.execute("SELECT data FROM audit WHERE action='lecture_http56119'")]
        self.assertEqual([a['issue'] for a in audit], ['lu', 'page_trop_grande'])
        self.assertTrue(all('?' not in a['site'] for a in audit))

    def test_profils_illisibles_rien_n_est_lu(self):
        with patch('agent.profils_sites56118.profil_pour', side_effect=PS.ProfilInvalide('profil_invalide:essai')):
            self.assertEqual(self.lire('/article')['refus'], 'profils_de_sites_illisibles')
        self.assertEqual(self.srv.requetes, [])


# ================================================================================================ branchement : étape de mission
class NavigateurNonAttendu:
    def __init__(self, *a, **k):
        raise AssertionError('le navigateur ne devait pas être ouvert')


class EtapeDeMission(_Pages):
    def setUp(self):
        super().setUp()
        t73.FakeTab.log = []
        p = patch('agent.navigateur5673.Tab', t73.FakeTab)
        p.start()
        self.addCleanup(p.stop)

    _wait_state = t73.Seance._wait_state
    _script = t73.Seance._script

    def test_page_lue_sans_navigateur(self):
        self.mgr = nv.Manager(self.desk.c, browser_factory=NavigateurNonAttendu)
        out = self.mgr.start(t73.OWNER, 'Lire la fiche publique fictive de KERVILAC', '', lecture=self.srv.origine + '/article?x=1')
        s = self._wait_state(('termine', 'erreur', 'limite_atteinte'))
        self.assertEqual(s.state, 'termine', s.error)
        self.assertEqual(s.lecture_resultat['voie'], 'lecture_http')
        self.assertIn('transfert du siège', s.lecture_resultat['texte'])
        pub = s.public()
        self.assertEqual(pub['lecture']['voie'], 'lecture_http')
        self.assertNotIn('texte', pub['lecture'])                          # l'écran ne reçoit pas tout le texte à chaque rafraîchissement
        self.assertIn('Page lue sans navigateur', s.summary)
        self.assertEqual(s.recus['releve'], 1)
        self.assertEqual(out['id'], s.id)
        self.assertTrue(any(x['a'] == 'Lecture sans navigateur' and '?' not in x['u'] for x in s.steps))

    def test_bascule_vers_le_navigateur(self):
        vus = []

        def modele(mgr, desk, s, page, last):
            vus.append(last)
            return {'action': 'terminer', 'raison': 'fin', 'resume': 'Lu dans le navigateur.'}
        self.mgr = nv.Manager(self.desk.c, browser_factory=t73.FakeBrowser)
        with patch.object(nv.Manager, '_ask_model', modele):
            self.mgr.start(t73.OWNER, 'Lire la page fictive à script', '', lecture=self.srv.origine + '/script')
            s = self._wait_state(('termine', 'erreur', 'limite_atteinte'))
        self.assertEqual(s.state, 'termine', s.error)
        self.assertEqual(s.lecture_resultat['voie'], 'navigateur')
        self.assertEqual(s.lecture_resultat['raison'], 'script_obligatoire')
        self.assertIn('Lecture sans navigateur impossible', vus[0])            # premier pas de l'agent : la raison et l'adresse
        self.assertIn(self.srv.origine + '/script', vus[0])
        self.assertTrue(any(x['a'] == 'Bascule vers le navigateur' for x in s.steps))

    def test_refus_arrete_la_mission_avec_un_motif_lisible(self):
        self.mgr = nv.Manager(self.desk.c, browser_factory=NavigateurNonAttendu)
        self.mgr.start(t73.OWNER, 'Lire la page fictive redirigée', '', lecture=self.srv.origine + '/redirige-ailleurs')
        s = self._wait_state(('termine', 'erreur', 'limite_atteinte'))
        self.assertEqual((s.state, s.error), ('erreur', 'redirection_non_admise'))
        self.assertIn('redirige vers un site non admis', s.public()['motif_lisible'])


if __name__ == '__main__':
    unittest.main()
