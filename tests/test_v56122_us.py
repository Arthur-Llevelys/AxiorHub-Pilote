"""5.6.122 (lot US) : Unsloth Studio, moteur local par défaut sur le poste ; Ollama au choix ; outils coupés.

Aucun script réel n'est téléchargé ni lancé (``OUVRIR`` et ``EXECUTER`` remplacés), aucun Unsloth réel, aucune résolution de nom hors de la
machine. Données fictives.
"""
import hashlib
import json
from pathlib import Path
import socket
import unittest
from unittest.mock import patch

from agent import installation_moteur56118 as I, moteur56118 as M, pilote_moteur56118 as P, unsloth_poste56122 as U
from agent.common import Stop
from test_v5695_aujourdhui import Cabinet

_vrai_getaddrinfo = socket.getaddrinfo
SCRIPT = b'# script fictif d installation\nexit 0\n'


def _local_seulement(hote, *a, **k):
    if hote not in ('127.0.0.1', 'localhost', '::1'):
        raise OSError('résolution de nom interdite pendant les essais : %s' % hote)
    return _vrai_getaddrinfo(hote, *a, **k)


class Base(Cabinet):
    def setUp(self):
        super().setUp()
        p = patch('socket.getaddrinfo', side_effect=_local_seulement)
        p.start()
        self.addCleanup(p.stop)
        self.d.c['moteur56118_version'] = 'poste'
        self.d.c['moteur56118_ram'] = 16          # mémoire vive fixée (jamais celle de la machine d'essai)
        for cible, valeur in ((U, 'OUVRIR'), (U, 'EXECUTER')):
            self.addCleanup(setattr, cible, valeur, getattr(cible, valeur))
        U.OUVRIR = lambda url: SCRIPT
        self.commandes = []

        def executer(argv, env=None, entree=None, delai=0):
            self.commandes.append((list(argv), dict(env or {}), entree))
            if argv[-1].endswith(('install.ps1', 'install.sh')):
                b = Path(env['UNSLOTH_STUDIO_HOME']) / 'bin' / 'unsloth'
                b.parent.mkdir(parents=True, exist_ok=True)
                b.write_text('fictif')
            return 0, 'ok'
        U.EXECUTER = executer
        for cible, kw in ((U, {'sortie_permise': lambda desk: (True, '')}), (I, {'plateforme': lambda c=None: 'linux-x64'}),
                          (M, {'_memoire_machine': lambda desk: ('moyenne', 16.0, {})})):
            for nom, f in kw.items():
                p = patch.object(cible, nom, side_effect=f)
                p.start()
                self.addCleanup(p.stop)


# ================================================================================================ script officiel
class Script(Base):
    def test_hote_https_unsloth_seulement_et_taille_bornee(self):
        cible = Path(self.t.name) / 's.sh'
        for url in ('http://unsloth.ai/install.sh', 'https://exemple.example.test/install.sh', 'https://unsloth.ai.example.test/install.sh'):
            with self.assertRaisesRegex(Stop, 'unsloth_poste_hote_refuse'):
                U.telecharger_script(url, cible)
        self.assertEqual(U.telecharger_script('https://unsloth.ai/install.sh', cible), (hashlib.sha256(SCRIPT).hexdigest(), len(SCRIPT)))
        U.OUVRIR = lambda url: b'x' * (U.TAILLE_MAX_SCRIPT + 1)
        with self.assertRaisesRegex(Stop, 'unsloth_poste_script_trop_gros'):
            U.telecharger_script('https://unsloth.ai/install.sh', cible)

    def test_preparer_puis_installer_exige_la_meme_empreinte(self):
        with self.assertRaisesRegex(Stop, 'role_insuffisant'):
            U.preparer(self.d, 'avocat@example.test', 'avocat')
        with self.assertRaisesRegex(Stop, 'unsloth_poste_preparer_dabord'):
            U.demander(self.d, 'admin@example.test', 'administrateur', {'empreinte': 'x'})
        out = U.preparer(self.d, 'admin@example.test', 'administrateur')
        emp = hashlib.sha256(SCRIPT).hexdigest()
        self.assertEqual(out['recapitulatif']['empreinte'], emp)
        self.assertTrue(out['recapitulatif']['outils_coupes'])
        self.assertIn(emp, out['message'])
        with self.assertRaisesRegex(Stop, 'unsloth_poste_empreinte_differente'):
            U.demander(self.d, 'admin@example.test', 'administrateur', {'empreinte': '0' * 64})
        with patch.object(I, '_espace_libre', return_value=10 ** 13):
            U._poser(self.d, recapitulatif=dict(U.reglage(self.d)['recapitulatif'], espace_libre=10 ** 13))
            r = U.demander(self.d, 'admin@example.test', 'administrateur', {'empreinte': emp})
        self.assertTrue(r['job'])
        args = json.loads(self.d.db.execute('SELECT args FROM jobs WHERE id=?', (r['job'],)).fetchone()[0])
        self.assertEqual(args['empreinte'], emp)

    def test_installation_en_un_clic(self):
        # 5.6.127 (demande de l'avocat) : un seul bouton ; modèle choisi d'après la machine ; Unsloth devient le moteur par défaut
        with self.assertRaisesRegex(Stop, 'role_insuffisant'):
            U.installer_en_un_clic(self.d, 'avocat@example.test', 'avocat')
        with patch.object(I, '_espace_libre', return_value=10 ** 13), patch.object(I, 'carte_graphique', return_value=('', '', 0.0)):
            r = U.installer_en_un_clic(self.d, 'admin@example.test', 'administrateur')
        self.assertTrue(r['job'])
        self.assertEqual(r['modele'], 'gemma4-e2b')                                                 # poste sans carte graphique
        self.assertIn('Gemma 4 E2B', r['message'])
        self.assertEqual(U.reglage(self.d).get('choix'), 'unsloth')
        args = json.loads(self.d.db.execute('SELECT args FROM jobs WHERE id=?', (r['job'],)).fetchone()[0])
        self.assertEqual(args['empreinte'], hashlib.sha256(SCRIPT).hexdigest())
        with self.assertRaisesRegex(Stop, 'moteur_installation_en_cours'):
            U.installer_en_un_clic(self.d, 'admin@example.test', 'administrateur')
        self.assertTrue(U.allowed('administrateur', 'POST', 'un_clic'))
        self.assertFalse(U.allowed('avocat', 'POST', 'un_clic'))

    def test_poste_sans_carte_32_go_deux_modeles(self):
        # 5.6.127 (décision de l'avocat du 20 décembre 2026) : le petit matériel garde la qualité ; E2B rapide, Gemma 4 26B en tâche de fond
        self.d.c['moteur56118_ram'] = 31.2
        with patch.object(I, '_espace_libre', return_value=10 ** 13), patch.object(I, 'carte_graphique', return_value=('', '', 0.0)):
            self.assertEqual(U.plan_modeles(self.d), ['gemma4-e2b', 'gemma4-26b-a4b'])
            self.assertIn('Gemma 4 E2B UD-Q4_K_XL + Gemma 4 26B A4B', U.section_html(self.d, '/p', 'administrateur'))   # le bouton dit les deux modèles
            r = U.installer_en_un_clic(self.d, 'admin@example.test', 'administrateur')
            html = U.section_html(self.d, '/p', 'administrateur')
        self.assertEqual(r['modele'], 'gemma4-e2b')
        self.assertIn('Gemma 4 26B', r['message'])
        args = json.loads(self.d.db.execute('SELECT args FROM jobs WHERE id=?', (r['job'],)).fetchone()[0])
        self.assertEqual(args['modele_complexe'], 'gemma4-26b-a4b')
        self.assertIn('data-us122-deux-modeles', html)

    def test_petit_poste_redaction_confiee_ailleurs(self):
        with patch.object(I, '_espace_libre', return_value=10 ** 13), patch.object(I, 'carte_graphique', return_value=('', '', 0.0)):
            self.assertEqual(U.plan_modeles(self.d), ['gemma4-e2b'])
            r = U.installer_en_un_clic(self.d, 'admin@example.test', 'administrateur')
            html = U.section_html(self.d, '/p', 'administrateur')
        self.assertIn('autre poste du cabinet', r['message'])
        self.assertIn('data-us122-petit-poste', html)
        args = json.loads(self.d.db.execute('SELECT args FROM jobs WHERE id=?', (r['job'],)).fetchone()[0])
        self.assertEqual(args['modele_complexe'], '')

    def test_carte_graphique_un_seul_modele(self):
        self.d.c['moteur56118_ram'] = 64
        with patch.object(I, 'carte_graphique', return_value=('vulkan', 'Carte fictive', 8.0)):
            self.assertEqual(len(U.plan_modeles(self.d)), 1)
            self.assertFalse(U.petit_poste(self.d))

    def test_serveur_renvoie_a_sa_section(self):
        self.d.c['moteur56118_version'] = 'serveur'
        with self.assertRaisesRegex(Stop, 'unsloth_poste_seulement_poste'):
            U.preparer(self.d, 'admin@example.test', 'administrateur')
        self.assertEqual(U.section_html(self.d, '/p', 'administrateur'), '')


# ================================================================================================ travail d'installation
class Travail(Base):
    def lancer(self, empreinte=None):
        U.preparer(self.d, 'admin@example.test', 'administrateur')
        emp = empreinte or hashlib.sha256(SCRIPT).hexdigest()
        with patch.object(I, 'telecharger', return_value=None), patch.object(U, 'port_choisi', return_value=8890), \
                patch.object(P, 'demarrer', return_value={'pid': 1}), patch.object(P, 'attendre_pret', return_value=True), \
                patch.object(U, 'acces', return_value={'mot_de_passe': 'remplace', 'cle': 'creee'}) as acces, \
                patch.object(U, 'charger_modele', return_value=True), \
                patch.object(M, 'essai', return_value={'resultat': {'fonctions': {'conversation': True, 'json': True}}}), \
                patch.object(M, 'appliquer_role') as roles:
            out = U.job(self.d, {'empreinte': emp, 'modele': 'qwen3.5-9b', 'plateforme': 'linux-x64', 'par': 'admin@example.test'})
        return out, acces, roles

    def test_installation_complete_outils_coupes_bouclage(self):
        out, acces, roles = self.lancer()
        self.assertEqual((out['port'], out['cle'], out['modele_charge']), (8890, 'creee', True))
        argv, env, _e = self.commandes[0]
        self.assertEqual(argv[0], 'sh')
        self.assertEqual((env['UNSLOTH_NO_TORCH'], env['UNSLOTH_SKIP_AUTOSTART']), ('1', '1'))
        self.assertTrue(env['UNSLOTH_STUDIO_HOME'].endswith(str(Path('moteur56118') / 'unsloth' / 'studio')))
        inst = P.installation(self.d.c['state_dir'])
        self.assertEqual((inst['famille'], inst['port'], inst['outils_coupes'], inst['modele_actif']), ('unsloth', 8890, True, 'qwen3.5-9b'))
        cmd = P.commande(self.d.c['state_dir'])
        self.assertEqual(cmd['argv'][1:], ['studio', '-H', '127.0.0.1', '-p', '8890', '--disable-tools'])
        self.assertIn('UNSLOTH_STUDIO_HOME', cmd['env'])
        self.assertNotIn('LLAMA_API_KEY', cmd['env'])
        self.assertEqual(P.port_de('principal', self.d.c['state_dir']), 8890)
        faits = {c.args[2]['role']: c.args[2]['moteur'] for c in roles.call_args_list}
        self.assertEqual(faits, {'rapide': M.ID, 'complexe': M.ID, 'controle': 'ollama'})

    def test_deux_modeles_charges_cote_a_cote(self):
        U.preparer(self.d, 'admin@example.test', 'administrateur')
        charges = []
        with patch.object(I, 'telecharger', return_value=None), patch.object(U, 'port_choisi', return_value=8890), \
                patch.object(P, 'demarrer', return_value={'pid': 1}), patch.object(P, 'attendre_pret', return_value=True), \
                patch.object(U, 'acces', return_value={'mot_de_passe': 'remplace', 'cle': 'creee'}), \
                patch.object(U, 'garder_plusieurs_modeles', return_value=True) as garder, \
                patch.object(U, 'charger_modele', side_effect=lambda d, s, port, k: charges.append(k) or True), \
                patch.object(M, 'essai', return_value={'resultat': {'fonctions': {'conversation': True, 'json': True}}}), \
                patch.object(M, 'appliquer_role') as roles:
            out = U.job(self.d, {'empreinte': hashlib.sha256(SCRIPT).hexdigest(), 'modele': 'gemma4-e2b', 'modele_complexe': 'gemma4-26b-a4b',
                                 'plateforme': 'linux-x64', 'par': 'admin@example.test'})
        self.assertTrue(out['modele_charge'])
        garder.assert_called_once()
        self.assertEqual(charges, ['gemma4-26b-a4b', 'gemma4-e2b'])                   # le modèle rapide chargé en dernier (actif)
        faits = {c.args[2]['role']: c.args[2]['modele'] for c in roles.call_args_list if c.args[2]['moteur'] == M.ID}
        self.assertEqual(faits, {'rapide': I.GGUF['gemma4-e2b']['alias'], 'complexe': I.GGUF['gemma4-26b-a4b']['alias']})
        inst = P.installation(self.d.c['state_dir'])
        self.assertEqual(set(inst['modeles']), {'gemma4-e2b', 'gemma4-26b-a4b'})

    def test_script_change_rien_n_est_lance(self):
        U.preparer(self.d, 'admin@example.test', 'administrateur')
        (U.dossier(self.d.c['state_dir']) / 'script' / 'install.sh').write_bytes(b'# autre script\n')
        with self.assertRaisesRegex(Stop, 'unsloth_poste_empreinte_differente'):
            U.job(self.d, {'empreinte': hashlib.sha256(SCRIPT).hexdigest(), 'modele': 'qwen3.5-9b', 'plateforme': 'linux-x64'})
        self.assertEqual(self.commandes, [])

    def test_commande_introuvable_echec_explique(self):
        U.EXECUTER = lambda argv, env=None, entree=None, delai=0: (0, '')
        U.preparer(self.d, 'admin@example.test', 'administrateur')
        with self.assertRaisesRegex(Stop, 'unsloth_poste_installation_echouee'):
            U.job(self.d, {'empreinte': hashlib.sha256(SCRIPT).hexdigest(), 'modele': 'qwen3.5-9b', 'plateforme': 'linux-x64'})
        self.assertEqual(U.reglage(self.d)['travail']['etat'], 'echec')


# ================================================================================================ accès : mot de passe et clé
class Acces(Base):
    def test_mot_de_passe_remplace_et_cle_au_coffre(self):
        sd = self.d.c['state_dir']
        boot = U.studio(sd) / 'auth' / '.bootstrap_password'
        boot.parent.mkdir(parents=True)
        boot.write_text('initial-fictif')
        reponses = {'connexion': (200, {'access_token': 'jeton-fictif'}), 'cle': (201, {'key': 'sk-unsloth-' + 'a' * 24})}
        with patch.object(U, '_api', side_effect=lambda port, nom, corps=None, jeton='', delai=30: reponses[nom]), \
                patch('agent.ai_gateway.save_secret_version', return_value='coffre') as coffre, \
                patch.object(M, 'noter_installation') as noter:
            a = U.acces(self.d, sd, 8890, Path('unsloth'), 'admin@example.test')
        self.assertEqual(a, {'mot_de_passe': 'remplace', 'cle': 'creee'})
        self.assertEqual(self.commandes[0][0][1:], ['studio', 'reset-password', '--password-stdin'])
        self.assertNotEqual(coffre.call_args.args[2], 'initial-fictif')                               # le nouveau mot de passe, aléatoire
        self.assertEqual(noter.call_args.args[2:5], ('unsloth', 'http://127.0.0.1:8890', 'sk-unsloth-' + 'a' * 24))

    def test_sans_api_la_cle_est_a_coller(self):
        with patch.object(U, '_api', return_value=(404, None)):
            a = U.acces(self.d, self.d.c['state_dir'], 8890, Path('unsloth'), 'admin@example.test')
        self.assertEqual(a['cle'], 'a_coller')
        self.assertIn('collez-la', U.message('unsloth_poste_cle_a_coller'))


# ================================================================================================ défaut et choix
class Defaut(Base):
    def test_unsloth_par_defaut_ollama_garde_si_deja_regle(self):
        self.assertEqual(U.moteur_par_defaut(self.d), 'ollama')                                      # base d'essai : modèle d'Ollama réglé
        self.d.c['ollama'] = {}
        self.d.c.pop('model_routing', None)
        self.d.c['ai_providers'] = {}
        self.assertEqual(U.moteur_par_defaut(self.d), 'unsloth')
        U.choisir(self.d, 'admin@example.test', 'administrateur', {'choix': 'ollama'})
        self.assertEqual(U.moteur_par_defaut(self.d), 'ollama')
        with self.assertRaisesRegex(Stop, 'role_insuffisant'):
            U.choisir(self.d, 'avocat@example.test', 'avocat', {'choix': 'unsloth'})

    def test_section(self):
        html = U.section_html(self.d, '/p', 'administrateur')
        self.assertIn('Préparer l’installation', html)
        self.assertIn('data-us122-un-clic', html)                                                    # 5.6.127 : un seul bouton en tête
        self.assertIn('data-us122-proposition', html)                                                # cabinet sur Ollama : proposition, rien ne change
        U.preparer(self.d, 'admin@example.test', 'administrateur')
        html = U.section_html(self.d, '/p', 'administrateur')
        self.assertIn(hashlib.sha256(SCRIPT).hexdigest(), html)
        self.assertIn('Installer Unsloth Studio', html)
        self.assertIn('ne peut pas vérifier un à un', html)
        self.assertNotIn('<form', U.section_html(self.d, '/p', 'avocat'))
        self.assertTrue(U.allowed('administrateur', 'POST', 'installer'))
        self.assertFalse(U.allowed('avocat', 'POST', 'installer'))


# ================================================================================================ sonde d'Unsloth
class Sonde(Base):
    def test_401_vaut_pret(self):
        sd = self.d.c['state_dir']
        rac = P.racine(sd)
        (rac / 'unsloth' / 'studio' / 'bin').mkdir(parents=True)
        (rac / 'unsloth' / 'studio' / 'bin' / 'unsloth').write_text('fictif')
        I._ecrire_installation(rac, {'famille': 'unsloth', 'binaire': 'unsloth/studio/bin/unsloth', 'modele_actif': 'qwen3.5-9b', 'port': 8891})
        self.assertEqual(P.famille(sd), 'unsloth')
        with patch.object(P, '_connexion', return_value=0), patch('agent.common.HTTP.request', side_effect=Stop('http_401')):
            self.assertEqual(P.sonde_de(sd), 'pret')
        with patch.object(P, '_connexion', return_value=0), patch('agent.common.HTTP.request', side_effect=Stop('http_500')):
            self.assertEqual(P.sonde_de(sd), 'autre')

    def test_port_choisi_evite_les_ports_reserves(self):
        self.assertEqual(U.port_choisi(lambda p: p < 8893), 8893)
        with self.assertRaisesRegex(Stop, 'unsloth_poste_aucun_port'):
            U.port_choisi(lambda p: True)
        self.assertNotIn(8888, range(U.PORT_DEBUT, U.PORT_FIN + 1))


if __name__ == '__main__':
    unittest.main()
