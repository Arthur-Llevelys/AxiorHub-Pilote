"""5.6.118 (décision de l'avocat du 2026-12-06) : le navigateur supervisé peut passer sur le moteur local (llama-server ou Unsloth).

Même verrou que sur Ollama : profil du navigateur transmis tel quel (requête finale contrôlée), réflexion coupée, aucun outil d'Unsloth,
empreinte du fichier GGUF chargé relue à chaque séance. Un modèle de la même famille que qwen3.5:9b reprend la qualification d'Ollama sur
décision de l'administrateur (« qualifié par équivalence »), seulement si une recette Ollama réussie existe, liée au fichier des poids.

Données fictives ; serveurs simulés de bouclage ; aucun vrai modèle.
"""
import io
import json
import unittest
from unittest.mock import patch

from test_v56118_moteur import ADMIN, AVOCAT, ORIGINE, MODELE, Base
from agent import moteur56118 as M
from agent import navigateur56109 as N
from agent.common import Stop

EMPREINTE = 'a' * 64
RECETTE = {'modele': N.MODEL_CIBLE, 'digest': 'sha256:' + 'b' * 64, 'profil': N.PROFIL_QWEN['id'], 'systeme': 'Windows 11 (fictif)',
           'executions': 30, 'reussites': 30, 'le': '2026-12-01T10:00:00+00:00'}


class Seance:
    epoch = 0
    digest = ''


class NavigateurLocal(Base):
    def appel_nav(self, route, corps, who=ADMIN):
        raw = json.dumps(corps).encode()
        env = {'HTTP_X_AXIORHUB_USER': who[0], 'HTTP_X_AXIORHUB_ROLE': who[1], 'HTTP_ORIGIN': ORIGINE, 'HTTP_X_CSRF_TOKEN': 'jeton',
               'CONTENT_LENGTH': str(len(raw)), 'CONTENT_TYPE': 'application/json', 'wsgi.input': io.BytesIO(raw), **self.env}
        out = N.api(env, self.desk, {'origin': ORIGINE, 'csrf': 'jeton'}, '/p', N.PREFIXE + route, {}, 'POST')
        return out['status'], json.loads(out['body'])

    def sur_moteur(self, modele=MODELE):
        self.regler()
        self.essayer()
        statut, d = self.appel('role', {'role': 'navigateur', 'moteur': M.ID, 'modele': modele})
        self.assertEqual(statut, '200 OK', d)
        return d

    def profil(self, fichier=MODELE + '.gguf'):
        M.noter_profil(self.desk, MODELE, fichier, EMPREINTE, source='installation')

    def test_role_navigateur_sur_le_moteur_local(self):
        d = self.sur_moteur()
        self.assertIn('Modèle du navigateur enregistré', d['message'])
        cfg = N.config_navigateur(self.desk.c)
        self.assertEqual((cfg['provider_type'], cfg['browser_pin109']['model']), (M.TYPE, MODELE))
        self.assertEqual(cfg['browser_pin109']['profile'], N.PROFIL_QWEN['id'])          # même famille : profil Qwen
        self.assertEqual(cfg['reflexion'], 'desactivee')
        ligne = [r for r in M.capacites(self.desk.c) if r[0] == 'Navigateur supervisé'][0]
        self.assertEqual(ligne[1], 'ce_moteur')
        self.assertIn('À tester', ligne[2])
        from agent.choix_modele56109 import tableau_html
        html = tableau_html(self.desk, '/p', {'available': True, 'models': [{'name': 'qwen3:8b'}]})
        nav = html.split('id="cm109-browser_navigation"')[1].split('</tr>')[0]
        self.assertIn('value="%s"' % M.ID, nav)
        self.assertIn('Moteur local · %s' % MODELE, M.section_html(self.desk, '/p', 'administrateur'))
        statut, d = self.appel('role', {'role': 'navigateur', 'moteur': 'ollama', 'modele': 'qwen3:8b'})
        self.assertEqual(statut, '200 OK', d)
        self.assertEqual(N.config_navigateur(self.desk.c)['provider_type'], 'ollama')

    def test_requete_finale_porte_le_profil_sans_outils(self):
        self.sur_moteur()
        from agent.model import Model, routed_config
        cfg = routed_config(self.desk.c, 'browser_navigation')
        Model(cfg).complete([{'role': 'user', 'content': 'Page fictive de KERVILAC'}], max_tokens=300, json_schema=N.schema_action())
        req = self.moteur.requetes_chat()[-1]
        for cle in ('top_p', 'top_k', 'min_p', 'presence_penalty', 'repeat_penalty', 'temperature'):
            self.assertEqual(req[cle], N.PROFIL_QWEN[cle], cle)
        self.assertIs(req['chat_template_kwargs']['enable_thinking'], False)
        self.assertIn('response_format', req)
        self.assertNotIn('enabled_tools', req)
        self.assertFalse(req.get('enable_tools'))

    def test_verrou_refuse_une_requete_modifiee(self):
        self.sur_moteur()
        from agent.model import Model, routed_config
        m = Model(routed_config(self.desk.c, 'browser_navigation'))
        req = {'model': MODELE, 'chat_template_kwargs': {'enable_thinking': False}, 'response_format': {}, **N.options_requete_locale(m.cfg)}
        self.assertTrue(N.verifier_local(m, dict(req)))
        for modif in ({'top_k': 40}, {'model': 'autre'}, {'chat_template_kwargs': {'enable_thinking': True}}, {'enable_tools': True}):
            with self.assertRaises(Stop, msg=str(modif)):
                N.verifier_local(m, {**req, **modif})
        sans = dict(req)
        sans.pop('response_format')
        with self.assertRaises(Stop):
            N.verifier_local(m, sans)

    def test_adresse_non_locale_refusee(self):
        self.sur_moteur()
        with patch.object(N, '_moteur_local_ok', return_value=False):
            with self.assertRaises(Stop) as ex:
                N.config_navigateur(self.desk.c)
        self.assertEqual(str(ex.exception), 'navigateur_moteur_local_non_local')

    def test_reprise_exige_une_recette_ollama(self):
        self.sur_moteur()
        self.profil()
        statut, d = self.appel_nav('equivalence', {})
        self.assertEqual(statut, '409 Conflict', d)
        self.assertEqual(d['error'], 'equivalence_sans_recette_ollama')
        self.assertIn('À tester', d['message'])
        self.assertNotIn('Reprendre la qualification', N.section_html(self.desk, '/p', 'administrateur'))

    def test_reprise_liee_au_fichier_des_poids(self):
        self.sur_moteur()
        self.profil()
        self.desk.setting(N.QUALIF_KEY, RECETTE)
        self.assertIn('Reprendre la qualification', N.section_html(self.desk, '/p', 'administrateur'))
        statut, d = self.appel_nav('equivalence', {}, who=AVOCAT)
        self.assertEqual(statut, '403 Forbidden', d)
        statut, d = self.appel_nav('equivalence', {})
        self.assertEqual(statut, '200 OK', d)
        self.assertEqual(d['reglage']['qualification_code'], 'qualifie_par_equivalence')
        eq = self.desk.settings(N.QUALIF_EQUIV_KEY, {})
        self.assertEqual((eq['digest'], eq['source']['reussites']), ('sha256:' + EMPREINTE, 30))
        self.assertTrue(self.rangs("SELECT 1 FROM audit WHERE action='navigateur56118_qualification_equivalence'"))
        from agent.model import routed_config
        cfg = routed_config(self.desk.c, 'browser_navigation')
        s = Seance()
        N.preparer_seance(s, cfg, self.desk)                     # fichier chargé (``/props``) = fichier relevé à l'installation
        self.assertEqual(s.digest, 'sha256:' + EMPREINTE)
        self.assertEqual(s.modele['qualification_code'], 'qualifie_par_equivalence')
        self.assertIn('par équivalence', N.section_html(self.desk, '/p', 'administrateur'))
        # un autre fichier de poids rend la reprise caduque
        self.profil(fichier='Qwen3.5-9B-UD-Q4_K_XL.gguf')
        self.assertTrue(N.observer_digest_local(cfg).startswith('fichier:'))
        self.assertEqual(N.qualification(self.desk.c, cfg['browser_pin109'], N.observer_digest_local(cfg)), 'a_requalifier')

    def test_changement_de_fichier_pendant_la_seance(self):
        self.sur_moteur()
        self.profil()
        from agent.model import routed_config
        cfg = routed_config(self.desk.c, 'browser_navigation')
        s = Seance()
        N.preparer_seance(s, cfg, self.desk)
        s.epoch = 1
        with patch.object(N, 'observer_digest_local', return_value='fichier:autre'):
            with self.assertRaises(Stop) as ex:
                N.preparer_seance(s, routed_config(self.desk.c, 'browser_navigation'), self.desk)
        self.assertEqual(str(ex.exception), 'navigateur_version_modele_a_requalifier')

    def test_autre_famille(self):
        self.assertTrue(N.meme_famille('Qwen3.5-9B-Q4_K_M'))
        self.assertTrue(N.meme_famille('qwen3.5-9b'))
        self.assertFalse(N.meme_famille('Qwen4-35B-A3B-UD-Q4_K_M'))
        self.assertFalse(N.meme_famille('Qwen3.5-27B'))
        pin = {'provider': M.ID, 'provider_type': M.TYPE, 'model': 'Qwen4-35B-A3B', 'profile': N.PROFIL_GENERIQUE['id']}
        self.assertEqual(N.qualification(self.desk.c, pin, 'sha256:' + EMPREINTE), 'autre_modele')
        self.assertEqual(N.profil_pour('Qwen4-35B-A3B', M.TYPE)['id'], N.PROFIL_GENERIQUE['id'])


class NavigateurUnsloth(NavigateurLocal):
    famille = 'unsloth'

    def test_sans_fichier_connu_reste_a_tester(self):
        self.sur_moteur()
        from agent.model import routed_config
        cfg = routed_config(self.desk.c, 'browser_navigation')
        self.assertEqual(N.observer_digest_local(cfg), '')       # Unsloth Studio : aucune empreinte relevée par l'installation
        s = Seance()
        N.preparer_seance(s, cfg, self.desk)
        self.assertEqual(s.modele['qualification_code'], 'a_tester')

    # Unsloth Studio n'expose pas ``/props`` : la reprise liée au fichier ne s'applique qu'à llama-server (tests ci-dessus)
    test_reprise_liee_au_fichier_des_poids = None
    test_changement_de_fichier_pendant_la_seance = None


if __name__ == '__main__':
    unittest.main()
