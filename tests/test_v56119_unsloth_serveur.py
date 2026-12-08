"""5.6.119 (lot F, F1 à F5) : Unsloth Studio en quelques clics sur le serveur installé par paquet.

Machine simulée (``faux_machine56119`` : arborescence ``/sys`` fictive, faux ``vulkaninfo``, ``rocminfo``, ``nvidia-smi`` et ``ss``, faux
Unsloth et faux Ollama sur 127.0.0.1 à un port libre). Le lanceur root ``configure-moteur-serveur.py`` est chargé comme un module et appelé
avec ce système simulé : il n'est jamais exécuté en root, aucune unité systemd n'est lancée, aucun réseau. Données fictives.

Couvert : choix du moteur de calcul (dont AMD sans ROCm → Vulkan), port libre (8888 pris), outils coupés sans bac à sable, mot de passe
initial remplacé et clé rangée au coffre (et repli guidé), calcul du modèle qui tient sur 2 × 16 Go avec réserve pour Ollama, part sur les
cartes lue dans un journal fictif (15,8 Go en mémoire ordinaire, puis « Libérer et recharger »), refus de toute action ou valeur hors liste,
écran (récapitulatif, progression, réglage proposé, avertissement, entretien), droits et mode local strict.
"""
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import test_agent as fixtures
import faux_machine56119 as F
from agent import installation_moteur56118 as I
from agent import moteur56118 as M
from agent import unsloth_serveur56119 as U
from agent.common import Stop, load_config, private_json, read_secret
from agent.desk import Desk

ROOT = Path(__file__).resolve().parents[1]
ADMIN = ('admin@example.test', 'administrateur')
AVOCAT = ('martin@example.test', 'avocat')
ORIGINE = 'https://cabinet.example.test'
GO = 10 ** 9
GIO = 1024 ** 3


def charger_racine():
    spec = importlib.util.spec_from_file_location('configure_moteur_serveur_essai', str(ROOT / 'configure-moteur-serveur.py'))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


R = charger_racine()
OLLAMA_CHARGES = [('gemma3:27b', 17 * GO, 17 * GO)]
OLLAMA_INSTALLES = [('gemma3:27b', 17 * GO), ('qwen3.5:4b', 3_400_000_000), ('qwen3-embedding:0.6b', 640_000_000)]


def placement_selon_ollama(machine):
    """Chargement fictif : si Ollama occupe encore les cartes, 15,8 Go du modèle restent en mémoire ordinaire (cas réel du 2026-12-07)."""
    def placer(_corps):
        if machine.ollama.charges:
            return F.lignes_chargement([3600, 3900], 10986 + 15068, (13, 41))
        return F.lignes_chargement([11300, 11268], 10986, (41, 41))
    return placer


class Base(unittest.TestCase):
    machine_kw = {}

    def setUp(self):
        self.f = fixtures.EngineTests(methodName='test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.machine = F.FausseMachine(self.f.base / 'machine', ollama_charges=OLLAMA_CHARGES, ollama_installes=OLLAMA_INSTALLES, **self.machine_kw)
        self.addCleanup(self.machine.arreter)
        c = dict(self.f.c)
        c.update(moteur56118_version='serveur', moteur56118_installation='paquet', moteur56119_racine=str(self.machine.base))
        self.config = self.f.base / 'config.json'
        private_json(self.config, c)
        self.desk = Desk(load_config(str(self.config)))
        self.addCleanup(lambda: self.desk.db.close())
        U.dossier(self.desk).mkdir(parents=True, exist_ok=True)
        self.systeme = self.machine.systeme(R)
        for r in (patch('agent.selection_sources5697.local_strict', return_value=False),):
            r.start()
            self.addCleanup(r.stop)

    def appel(self, route, corps=None, who=ADMIN):
        raw = json.dumps(dict(corps or {}, cle=os.urandom(6).hex()) if corps is not None else {}).encode()
        env = {'HTTP_X_AXIORHUB_USER': who[0], 'HTTP_X_AXIORHUB_ROLE': who[1], 'HTTP_ORIGIN': ORIGINE, 'HTTP_X_CSRF_TOKEN': 'jeton',
               'CONTENT_LENGTH': str(len(raw)), 'CONTENT_TYPE': 'application/json', 'wsgi.input': io.BytesIO(raw), 'axiorhub.config_path': str(self.config)}
        out = M.api(env, self.desk, {'origin': ORIGINE, 'csrf': 'jeton'}, '/p', M.PREFIXE + route, {}, 'POST' if corps is not None else 'GET')
        return out['status'], json.loads(out['body'])

    def cle_coffre(self):
        f = M.fournisseur(self.desk.c) or {}
        return read_secret(f['secret_file']) if f.get('secret_file') else ''

    def traiter(self):
        """Ce que fait ``axiorhub-moteur-demande.service`` : le lanceur root traite la demande déposée (système simulé)."""
        return R.appliquer_demande(U.dossier(self.desk), self.systeme, cle_lue=self.cle_coffre(), verrou_chemin=str(self.f.base / 'sans-verrou' / 'v'))

    def etat(self):
        return U.lire_etat(self.desk)

    def installer(self):
        statut, d = self.appel('serveur/demander', {'action': 'preparer'})
        self.assertEqual(statut, '200 OK', d)
        self.assertEqual(self.traiter()['etat'], 'reussie')
        empreinte = self.etat()['recapitulatif']['empreinte']
        statut, d = self.appel('serveur/demander', {'action': 'installer', 'empreinte': empreinte})
        self.assertEqual(statut, '200 OK', d)
        r = self.traiter()
        self.assertEqual(r['etat'], 'reussie', r)
        return r

    def section(self):
        return M.section_html(self.desk, '/p', 'administrateur')


class MoteurDeCalcul(unittest.TestCase):
    def test_choix_du_moteur(self):
        amd = [{'fabricant': 'amd', 'gfx': 'gfx1102'}]
        self.assertEqual(R.moteur_calcul(amd, {'gfx': ['gfx1102'], 'complet': False}, True, False)[0], 'vulkan')     # RX 7600 XT sans ROCm complet
        self.assertEqual(R.moteur_calcul(amd, {'gfx': ['gfx1102'], 'complet': True}, True, False)[0], 'vulkan')      # hors liste officielle
        self.assertEqual(R.moteur_calcul([{'fabricant': 'amd', 'gfx': 'gfx1100'}], {'gfx': ['gfx1100'], 'complet': True}, True, False)[0], 'rocm')
        self.assertEqual(R.moteur_calcul([{'fabricant': 'amd', 'gfx': 'gfx1100'}], {'gfx': ['gfx1100'], 'complet': False}, True, False)[0], 'vulkan')
        self.assertEqual(R.moteur_calcul([{'fabricant': 'nvidia', 'gfx': ''}], {}, False, True)[0], 'cuda')
        self.assertEqual(R.moteur_calcul([{'fabricant': 'intel', 'gfx': ''}], {}, True, False)[0], 'vulkan')
        self.assertEqual(R.moteur_calcul([], {}, False, False)[0], 'cpu')

    def test_mesure_machine_simulee(self):
        import tempfile
        base = Path(tempfile.mkdtemp())
        m = F.FausseMachine(base / 'a')
        try:
            mes = R.mesurer(m.systeme(R))
            self.assertEqual([c['gfx'] for c in mes['cartes']], ['gfx1102', 'gfx1102'])
            self.assertEqual(mes['moteur'], 'vulkan')
            self.assertIn('gfx1102', mes['raison'])
            self.assertEqual(mes['port'], 8890)                 # 8888 pris (Jitsi), premier libre à partir de 8890
            self.assertFalse(mes['bac_a_sable'])                 # AppArmor bloque bubblewrap
            self.assertEqual(mes['memoire_totale'] // 10 ** 9, 94)
        finally:
            m.arreter()
        m = F.FausseMachine(base / 'b', cartes=(('0x1002', '0x744c', 24 * GIO, 0),), rocminfo='  Name:   gfx1100\n', rocm_complet=True)
        try:
            self.assertEqual(R.mesurer(m.systeme(R))['moteur'], 'rocm')
        finally:
            m.arreter()
        m = F.FausseMachine(base / 'c', cartes=(('0x10de', '0x2684', 0, 0),), nvidia=('NVIDIA RTX fictive', 24564, 300), vulkan=False)
        try:
            mes = R.mesurer(m.systeme(R))
            self.assertEqual(mes['moteur'], 'cuda')
            self.assertEqual(mes['cartes'][0]['vram_total'], 24564 * 1024 * 1024)
        finally:
            m.arreter()
        m = F.FausseMachine(base / 'd', cartes=(), vulkan=False)
        try:
            self.assertEqual(R.mesurer(m.systeme(R))['moteur'], 'cpu')
        finally:
            m.arreter()


class Ports(unittest.TestCase):
    def test_port_libre(self):
        self.assertEqual(R.port_libre({22, 8888, 11434}), 8890)
        self.assertEqual(R.port_libre({8890, 8891}), 8892)
        with self.assertRaises(R.Refus) as ex:
            R.port_libre(None)
        self.assertEqual(str(ex.exception), 'ports_illisibles')
        self.assertNotIn(8888, [R.port_libre(set(range(8800, 8890)))])
        lu = R.ports_occupes(R.Systeme(executer=lambda a, entree=None, env=None: (0, 'LISTEN 0 4096 0.0.0.0:8888 0.0.0.0:*\nLISTEN 0 4096 [::]:8890 [::]:*\n')))
        self.assertEqual(lu, {8888, 8890})


class Calcul(unittest.TestCase):
    def machine(self, n, gio=16, utilisee=0):
        return {'cartes': [{'carte': 'card%d' % i, 'fabricant': 'amd', 'gfx': 'gfx1102', 'vram_total': gio * GIO, 'vram_utilisee': utilisee}
                           for i in range(n)]}

    def test_formule_ecrite(self):
        b = R.besoin('qwen4-35b-a3b', 32768, 'q8_0', 1, False)
        self.assertEqual(b['poids'], 23664328800)                                     # table engram gardée en mémoire ordinaire
        self.assertEqual(b['cache'], int(2 * 10 * 2 * 256 * (34 / 32) * 32768))      # 2 × couches d'attention × têtes kv × dim × octets × contexte
        self.assertEqual(b['etat'], 30 * 32 * 128 * 128 * 4)
        self.assertEqual(b['total'], b['poids'] + b['cache'] + b['etat'] + R.MARGE_CALCUL)
        self.assertEqual(R.besoin('qwen3.5-9b', 65536, 'f16', 2, True)['cache'], 2 * 8 * 4 * 256 * 2 * 65536 * 2)
        self.assertEqual(R.besoin('qwen3.5-9b', vision=True)['vision'], 918166080)

    def test_deux_cartes_de_16_go_avec_reserve_pour_ollama(self):
        installes = [{'nom': n, 'taille': t} for n, t in OLLAMA_INSTALLES]
        charges = [{'nom': n, 'taille': t, 'vram': v} for n, t, v in OLLAMA_CHARGES]
        p = R.proposer(self.machine(2, utilisee=GIO // 2 + 17 * GO // 2), installes, charges)
        self.assertEqual(p['modele'], 'qwen4-35b-a3b')                               # le plus grand qui tient ENTIÈREMENT sur les cartes
        self.assertEqual(p['reserve_ollama'], 3_400_000_000 + R.RESERVE_OLLAMA_DEFAUT)  # plus petit modèle de relecture (hors index) + 1 Go
        self.assertTrue(p['tient'])
        self.assertEqual(p['part_prevue'], 1.0)
        self.assertEqual((p['cache'], p['vision'], p['reflexion'], p['repartition']), ('q8_0', False, False, 'toutes'))
        self.assertEqual(p['contexte'], 65536)
        self.assertEqual(p['creneaux'], 2)
        # réserve imposée par le modèle du rôle Contrôle quand il est connu
        p2 = R.proposer(self.machine(2), installes, charges, controle='gemma3:27b')
        self.assertEqual(p2['reserve_ollama'], 17 * GO + R.RESERVE_OLLAMA_DEFAUT)
        self.assertEqual(p2['modele'], 'qwen3.5-9b')                                 # avec 18 Go réservés, Qwen4 ne tient plus

    def test_une_carte_de_16_go_et_aucune_carte(self):
        p = R.proposer(self.machine(1), [{'nom': 'qwen3.5:4b', 'taille': 3_400_000_000}], [])
        self.assertEqual(p['modele'], 'qwen3.5-9b')
        self.assertFalse(next(l for l in p['catalogue'] if l['modele'] == 'qwen4-35b-a3b')['tient'])
        vide = R.proposer({'cartes': []}, [], [])
        self.assertEqual((vide['modele'], vide['motif']), ('', 'aucune_carte'))
        impose = R.proposer(self.machine(1), [], [], choix='qwen4-35b-a3b')
        self.assertFalse(impose['tient'])
        self.assertLess(impose['part_prevue'], 1.0)

    def test_moe_prefere_quand_la_memoire_est_limitee(self):
        with patch.dict(R.CATALOGUE, {'dense-fictif': dict(R.CATALOGUE['qwen3.5-9b'], nom='Dense fictif', milliards=12, experts=False,
                                                            fichiers=(('dense.gguf', 7_000_000_000, '0' * 64),)),
                                      'moe-fictif': dict(R.CATALOGUE['qwen3.5-9b'], nom='Experts fictif', milliards=11, experts=True,
                                                         fichiers=(('moe.gguf', 6_900_000_000, '1' * 64),))}):
            with patch.dict(R.CATALOGUE, {}, clear=False):
                p = R.proposer(self.machine(1, gio=12), [], [])
                self.assertEqual(p['modele'], 'moe-fictif')
                p = R.proposer(self.machine(2, gio=16), [], [])
                self.assertIn(p['modele'], ('qwen4-35b-a3b',))


class Journal(unittest.TestCase):
    def test_part_sur_les_cartes(self):
        mauvais = F.lignes_chargement([3600, 3900], 10986 + 15068, (13, 41))
        a = R.analyser_journal(mauvais, R.CATALOGUE['qwen4-35b-a3b']['cpu_prevu'])
        self.assertTrue(a['avertir'])
        self.assertAlmostEqual(a['hors_cartes_octets'] / 1e9, 15.8, delta=0.1)
        self.assertEqual(a['couches'], '13/41')
        self.assertLess(a['part'], 0.4)
        bon = F.lignes_chargement([11300, 11268], 10986, (41, 41))
        b = R.analyser_journal(mauvais + ['autre ligne'] + bon, R.CATALOGUE['qwen4-35b-a3b']['cpu_prevu'])   # dernier chargement seulement
        self.assertEqual((b['part'], b['avertir'], b['couches']), (1.0, False, '41/41'))
        self.assertIsNone(R.analyser_journal(['rien à lire'], 0))
        filtre = R.lignes_chargement('requête : bail DURAND\nload_tensors: offloaded 41/41 layers to GPU\nmessage du cabinet\n')
        self.assertEqual(filtre, ['load_tensors: offloaded 41/41 layers to GPU'])        # aucun texte de conversation ne sort du journal


class Validation(unittest.TestCase):
    def test_liste_fermee(self):
        for brut, code in ((['x'], 'demande_refusee'), ({'action': 'executer'}, 'action_inconnue'), ({'action': 'installer'}, 'parametre_manquant'),
                           ({'action': 'installer', 'empreinte': 'abc'}, 'valeur_invalide'),
                           ({'action': 'regler', 'modele': '../../etc/passwd'}, 'valeur_invalide'),
                           ({'action': 'regler', 'modele': 'qwen3.5-9b', 'contexte': 12345}, 'valeur_invalide'),
                           ({'action': 'regler', 'modele': 'qwen3.5-9b', 'creneaux': 3}, 'valeur_invalide'),
                           ({'action': 'regler', 'modele': 'qwen3.5-9b', 'vision': 'oui'}, 'valeur_invalide'),
                           ({'action': 'regler', 'modele': 'qwen3.5-9b', 'cache': 'q2_k'}, 'valeur_invalide'),
                           ({'action': 'entrainer', 'base': 'qwen3.5-9b', 'jeu': '0' * 32, 'taux': 0.1}, 'valeur_invalide'),
                           ({'action': 'entrainer', 'base': 'qwen3.5-9b', 'jeu': '0' * 32, 'debut': '25:00'}, 'valeur_invalide')):
            with self.assertRaises(R.Refus, msg=brut) as ex:
                R.valider_demande(brut)
            self.assertEqual(str(ex.exception), code, brut)
        propre = R.valider_demande({'action': 'regler', 'modele': 'qwen3.5-9b', 'contexte': 32768, 'commande': 'rm -rf /', 'port': '8890; id',
                                    'chemin': '/etc/shadow', 'env': {'LD_PRELOAD': 'x'}, 'url': 'https://exemple.example.test/x.sh'})
        self.assertEqual(set(propre), {'action', 'id', 'par', 'modele', 'contexte'})
        self.assertEqual(R.valider_demande({'action': 'demarrer', 'empreinte': '0' * 64})['action'], 'demarrer')   # paramètre d'une autre action ignoré
        self.assertNotIn('empreinte', R.valider_demande({'action': 'demarrer', 'empreinte': '0' * 64}))

    def test_lecture_de_la_demande_par_le_lanceur(self):
        import tempfile
        d = Path(tempfile.mkdtemp())
        (d / 'demande.json').write_text(json.dumps({'action': 'executer', 'commande': 'id'}), encoding='utf-8')
        with self.assertRaises(R.Refus):
            R.lire_demande(d)
        self.assertFalse((d / 'demande.json').exists())                                # retirée aussitôt lue
        (d / 'demande.json').write_text('x' * (R.MAX_DEMANDE + 10), encoding='utf-8')
        with self.assertRaises(R.Refus):
            R.lire_demande(d)
        (d / 'demande.json').mkdir()
        with self.assertRaises(R.Refus):
            R.lire_demande(d)
        self.assertIsNone(R.lire_demande(d))
        self.assertIsNone(R.lire_demande(d / 'absent'))

    def test_unites_et_unite_du_service(self):
        chemin = (ROOT / 'deploy' / 'axiorhub-moteur-demande.path').read_text(encoding='utf-8')
        service = (ROOT / 'deploy' / 'axiorhub-moteur-demande.service').read_text(encoding='utf-8')
        self.assertIn('PathExists=/var/lib/axiorhub-mail-agent/moteur-serveur/demande.json', chemin)
        self.assertIn('ExecStart=/usr/bin/python3 -I -B /usr/local/lib/axiorhub-mail-agent/configure-moteur-serveur.py --appliquer-demande', service)
        for nom in ('axiorhub-moteur-demande.path', 'axiorhub-moteur-demande.service', '../configure-moteur-serveur.py'):
            self.assertNotIn(b'\r', (ROOT / 'deploy' / nom).read_bytes(), nom)
        u = R.contenu_unite(8890, True, 'vulkan')
        self.assertIn('ExecStart=/opt/unsloth/studio/bin/unsloth studio -H 127.0.0.1 -p 8890 --disable-tools', u)
        self.assertIn('User=unsloth', u)
        self.assertIn('SupplementaryGroups=render video', u)
        self.assertNotIn('--disable-tools', R.contenu_unite(8891, False, 'cpu'))
        for port in (8888, 8795, 80, 70000, '8890'):
            with self.assertRaises(R.Refus):
                R.contenu_unite(port, False, 'cpu')


class Installation(Base):
    def test_parcours_complet_preparer_installer_regler_liberer(self):
        statut, d = self.appel('serveur/demander', {'action': 'preparer'})
        self.assertEqual(statut, '200 OK', d)
        html = self.section()
        self.assertIn('data-m118-progression', html)                               # même composant que l'installation du poste
        self.assertEqual(I.etat_api(self.desk)['travail']['etat'], 'en_file')
        self.assertEqual(self.traiter()['etat'], 'reussie')
        recap = self.etat()['recapitulatif']
        self.assertRegex(recap['empreinte'], r'^[0-9a-f]{64}$')
        self.assertEqual(recap['machine']['moteur'], 'vulkan')
        self.assertTrue(recap['outils_coupes'])
        html = self.section()
        for morceau in ('Récapitulatif', 'Vulkan', 'gfx1102', '127.0.0.1:8890', 'coupés d’office', recap['empreinte'], 'Installer', 'Durée estimée',
                        'mesa-vulkan-drivers' if recap['paquets_vulkan'] else 'Espace disque'):
            self.assertIn(morceau, html)
        self.assertEqual(self.machine.commandes.count(['useradd']), 0)
        self.assertFalse(any(c[0] == 'useradd' for c in self.machine.commandes))  # rien d'installé avant « Installer »
        # empreinte d'un autre script : refus avant dépôt, puis refus du lanceur si l'état a changé entre-temps
        statut, d = self.appel('serveur/demander', {'action': 'installer', 'empreinte': 'f' * 64})
        self.assertEqual((statut, d['error']), ('409 Conflict', 'recapitulatif_perime'))
        statut, d = self.appel('serveur/demander', {'action': 'installer', 'empreinte': recap['empreinte']})
        self.assertEqual(statut, '200 OK', d)
        statut, d = self.appel('serveur/demander', {'action': 'demarrer'})
        self.assertEqual((statut, d['error']), ('409 Conflict', 'demande_en_cours'))
        r = self.traiter()
        self.assertEqual(r['etat'], 'reussie', r)
        cmds = self.machine.commandes
        self.assertIn(['useradd', '--system', '--create-home', '--home-dir', '/opt/unsloth', '--shell', '/usr/sbin/nologin', 'unsloth'], cmds)
        self.assertIn(['usermod', '-aG', 'render,video', 'unsloth'], cmds)
        env = next(e for e in self.machine.envs if 'UNSLOTH_LLAMA_CPP_BACKEND' in e)
        self.assertEqual((env['UNSLOTH_LLAMA_CPP_BACKEND'], env['UNSLOTH_NO_TORCH'], env['UNSLOTH_SKIP_AUTOSTART'], env['UNSLOTH_STUDIO_HOME']),
                         ('vulkan', '1', '1', '/opt/unsloth/studio'))
        self.assertEqual(self.machine.entrees[0], F.SCRIPT_FICTIF.decode())       # le script gardé, celui de l'empreinte montrée
        unite = (self.machine.base / 'etc' / 'systemd' / 'system' / 'unsloth-studio.service').read_text(encoding='utf-8')
        self.assertIn('-H 127.0.0.1 -p 8890 --disable-tools', unite)                 # port libre, outils coupés sans bac à sable
        self.assertIn(['systemctl', 'restart', 'unsloth-studio.service'], cmds)
        # mot de passe initial remplacé, clé créée, remis à l'interface (jamais dans etat.json)
        texte_etat = (U.dossier(self.desk) / 'etat.json').read_text(encoding='utf-8')
        self.assertNotIn(self.machine.mot_de_passe_initial, texte_etat)
        self.assertNotIn(self.machine.unsloth.mot_de_passe, texte_etat)
        self.assertNotEqual(self.machine.unsloth.mot_de_passe, self.machine.mot_de_passe_initial)
        self.assertEqual(self.etat()['mot_de_passe'], 'remplace')
        self.assertTrue((U.dossier(self.desk) / 'remise-cle.json').is_file())
        self.assertIn('data-m119u-cle="remise"', self.section())
        # premier geste de l'administrateur : remises rangées au coffre et effacées
        statut, d = self.appel('serveur/appliquer', {})
        self.assertEqual(statut, '200 OK', d)
        self.assertFalse((U.dossier(self.desk) / 'remise-cle.json').exists())
        self.assertFalse((U.dossier(self.desk) / 'remise-mot_de_passe.json').exists())
        f = M.fournisseur(self.desk.c)
        self.assertEqual((f['famille'], f['url'], f['enabled']), ('unsloth', 'http://127.0.0.1:8890', True))
        self.assertIn(self.cle_coffre(), self.machine.unsloth.cles)
        self.assertEqual(read_secret(U.reglage(self.desk)['mot_de_passe']), self.machine.unsloth.mot_de_passe)
        ref = json.loads((U.dossier(self.desk) / 'cle-coffre.json').read_text(encoding='utf-8'))
        self.assertEqual(set(ref), {'chemin'})
        self.assertIn('data-m118-progression', self.section())                     # réglage en file
        # réglage appliqué : téléchargement du modèle, chargement, 15,8 Go restés en mémoire ordinaire (Ollama occupait les cartes)
        self.machine.unsloth.placement = placement_selon_ollama(self.machine)
        r = self.traiter()
        self.assertEqual(r['etat'], 'reussie', r)
        html = self.section()
        self.assertNotIn(self.cle_coffre(), html)
        self.assertIn('data-m119u-cle="coffre"', html)
        charge = self.machine.unsloth.charges[-1]
        self.assertEqual((charge['n_ctx'], charge['cache_type_k'], charge['n_parallel'], charge['n_gpu_layers']), (65536, 'q8_0', 2, -1))
        self.assertIn('per_layer_token_embd=CPU', charge['extra_args'])
        e = self.etat()
        self.assertEqual(e['modeles_presents'], ['qwen4-35b-a3b'])
        self.assertTrue(e['chargement']['avertir'])
        html = self.section()
        self.assertIn('Une partie du modèle n’a pas trouvé de place sur les cartes (Ollama les occupait)', html)
        self.assertIn('Libérer les cartes et recharger', html)
        self.assertIn('data-m119u-part="33"', html)
        # « Libérer les cartes et recharger » : Ollama décharge (keep_alive 0, aucun arrêt du conteneur), rechargement, nouvelle mesure
        statut, d = self.appel('serveur/demander', {'action': 'recharger', 'liberer': '1'})
        self.assertEqual(statut, '200 OK', d)
        r = self.traiter()
        self.assertEqual(r['etat'], 'reussie', r)
        self.assertEqual(self.machine.ollama.dechargements, ['gemma3:27b'])
        self.assertFalse(any('docker' in c for cmd in self.machine.commandes for c in cmd))
        html = self.section()
        self.assertIn('100 % sur les cartes', html)
        self.assertNotIn('data-m119u-avertissement', html)

    def test_annulation_entre_deux_etapes(self):
        self.appel('serveur/demander', {'action': 'preparer'})
        self.traiter()
        empreinte = self.etat()['recapitulatif']['empreinte']
        self.appel('serveur/demander', {'action': 'installer', 'empreinte': empreinte})
        statut, d = self.appel('serveur/annuler', {})
        self.assertEqual(statut, '200 OK', d)
        self.assertEqual(I.etat_api(self.desk)['travail']['etat'], 'en_file')
        r = self.traiter()
        self.assertEqual((r['etat'], r['motif']), ('annulee', 'operation_annulee'))
        self.assertFalse((U.dossier(self.desk) / 'annulation').exists())
        self.assertIn('Opération annulée', self.section())
        statut, d = self.appel('serveur/annuler', {})
        self.assertEqual(d['error'], 'aucune_operation')

    def test_echec_de_l_installation_officielle(self):
        self.machine.installation_ok = False
        self.appel('serveur/demander', {'action': 'preparer'})
        self.traiter()
        self.appel('serveur/demander', {'action': 'installer', 'empreinte': self.etat()['recapitulatif']['empreinte']})
        r = self.traiter()
        self.assertEqual((r['etat'], r['motif']), ('echec', 'installation_unsloth_echouee'))
        self.assertIn('L’installation officielle d’Unsloth a échoué', self.section())

    def test_entretien_demarrer_arreter_desinstaller(self):
        self.installer()
        self.appel('serveur/demander', {'action': 'arreter'})
        self.traiter()
        self.assertEqual(self.etat()['service'], 'arrete')
        self.appel('serveur/demander', {'action': 'demarrer'})
        self.assertEqual(self.traiter()['etat'], 'reussie')
        self.assertEqual(self.etat()['service'], 'actif')
        html = self.section()
        for bouton in ('Démarrer', 'Arrêter', 'Recharger sur les cartes', 'Préparer la mise à jour', 'Changer de modèle', 'Désinstaller',
                       'Mémoire des cartes', 'En marche', '127.0.0.1:8890'):
            self.assertIn(bouton, html)
        modeles = self.machine.base / 'opt' / 'unsloth' / 'modeles' / 'qwen3.5-9b'
        modeles.mkdir(parents=True)
        (modeles / 'Qwen3.5-9B-Q4_K_M.gguf').write_bytes(b'GGUF fictif')
        self.appel('serveur/demander', {'action': 'desinstaller'})
        self.assertEqual(self.traiter()['etat'], 'reussie')
        self.assertFalse((self.machine.base / 'opt' / 'unsloth' / 'studio').exists())
        self.assertTrue((modeles / 'Qwen3.5-9B-Q4_K_M.gguf').is_file())             # modèles gardés sauf case cochée
        self.assertFalse((self.machine.base / 'etc' / 'systemd' / 'system' / 'unsloth-studio.service').exists())

    def test_mise_a_jour_garde_le_moteur_de_calcul(self):
        self.installer()
        self.appel('serveur/demander', {'action': 'preparer'})
        self.traiter()
        empreinte = self.etat()['recapitulatif']['empreinte']
        statut, d = self.appel('serveur/demander', {'action': 'mettre_a_jour', 'empreinte': empreinte})
        self.assertEqual(statut, '200 OK', d)
        n = len([e for e in self.machine.envs if 'UNSLOTH_LLAMA_CPP_BACKEND' in e])
        self.assertEqual(self.traiter()['etat'], 'reussie')
        envs = [e for e in self.machine.envs if 'UNSLOTH_LLAMA_CPP_BACKEND' in e]
        self.assertEqual(len(envs), n + 1)
        self.assertEqual(envs[-1]['UNSLOTH_LLAMA_CPP_BACKEND'], 'vulkan')


class ReplisGuides(Base):
    machine_kw = {'api_cle': False, 'api_mot_de_passe': False}

    def test_cle_a_creer_ouvrir_unsloth_et_coller(self):
        self.installer()
        e = self.etat()
        self.assertEqual((e['mot_de_passe'], e['cle']), ('a_changer', 'a_creer'))
        self.assertFalse((U.dossier(self.desk) / 'remise-cle.json').exists())
        html = self.section()
        self.assertIn('data-m119u-cle="a_creer"', html)
        self.assertIn('Ouvrir Unsloth', html)
        self.assertIn('/p/api440/m56118/moteur/serveur/relais/', html)
        self.assertIn('changez-le dans Unsloth dans l’heure', html)
        statut, d = self.appel('serveur/cle', {'cle_unsloth': 'pas-une-cle'})
        self.assertEqual(d['error'], 'cle_invalide')
        cle = 'sk' + '-unsloth-' + 'a1' * 12
        statut, d = self.appel('serveur/cle', {'cle_unsloth': cle})
        self.assertEqual(statut, '200 OK', d)
        self.assertEqual(self.cle_coffre(), cle)
        self.assertNotIn(cle, self.section())
        # relais « Ouvrir Unsloth » (administrateur, bouclage) : adresses absolues réécrites sous le relais
        self.machine.unsloth.serveur.server_address
        port_reel = int(self.machine.unsloth.url.rsplit(':', 1)[1])
        with patch.object(U, '_etat_sur', return_value={'port': port_reel}):
            env = {'HTTP_X_AXIORHUB_USER': ADMIN[0], 'HTTP_X_AXIORHUB_ROLE': ADMIN[1], 'axiorhub.config_path': str(self.config)}
            out = M.api(env, self.desk, {'origin': ORIGINE, 'csrf': 'jeton'}, '/p', M.PREFIXE + 'serveur/relais/', {}, 'GET')
            self.assertTrue(out['status'].startswith('200'))
            self.assertIn(b'/p/api440/m56118/moteur/serveur/relais/assets/app.js', out['body'])
            env['HTTP_X_AXIORHUB_ROLE'] = 'avocat'
            out = M.api(env, self.desk, {'origin': ORIGINE, 'csrf': 'jeton'}, '/p', M.PREFIXE + 'serveur/relais/', {}, 'GET')
            self.assertEqual(out['status'], '403 Forbidden')


class Droits(Base):
    def test_administrateur_seulement_et_local_strict(self):
        statut, d = self.appel('serveur/demander', {'action': 'preparer'}, who=AVOCAT)
        self.assertEqual(statut, '403 Forbidden')
        statut, d = self.appel('serveur/etat', who=AVOCAT)
        self.assertEqual(statut, '403 Forbidden')
        statut, d = self.appel('serveur/etat')
        self.assertEqual(statut, '200 OK')
        self.assertEqual(d['type'], 'paquet')
        with patch('agent.selection_sources5697.local_strict', return_value=True):
            statut, d = self.appel('serveur/demander', {'action': 'preparer'})
            self.assertEqual(d['error'], 'telechargement_local_strict')
            self.assertFalse((U.dossier(self.desk) / 'demande.json').exists())
            statut, d = self.appel('serveur/demander', {'action': 'demarrer'})       # aucune sortie : permis
            self.assertEqual(statut, '200 OK', d)
        statut, d = self.appel('serveur/demander', {'action': 'executer'})
        self.assertEqual(d['error'], 'action_inconnue')

    def test_pilotage_non_installe(self):
        U.dossier(self.desk).rmdir()
        statut, d = self.appel('serveur/demander', {'action': 'demarrer'})
        self.assertEqual((statut, d['error']), ('409 Conflict', 'pilotage_non_installe'))
        html = self.section()
        self.assertIn('n’est pas encore installé sur ce serveur', html)
        self.assertIn('Installation à la main (secours)', html)

    def test_prestataires_inscrits_non_admis(self):
        self.appel('serveur/demander', {'action': 'preparer'})
        from agent.data_policy5689 import _ouvrir
        db = _ouvrir(self.desk.c['state_dir'])
        try:
            lignes = {r['hote']: r['admis'] for r in db.execute('SELECT hote, admis FROM prestataires5689').fetchall()}
        finally:
            db.close()
        for h in ('unsloth.ai', 'huggingface.co', 'github.com', 'pypi.org'):
            self.assertEqual(lignes.get(h), 0, h)

    def test_avertissement_open_webui_gros_modele(self):
        self.installer()
        from agent.openwebui_reglage56114 import CLE
        self.desk.setting(CLE, {'base': 'gemma3:27b'})
        self.assertIn('Open WebUI est réglé sur un gros modèle d’Ollama', self.section())
        self.desk.setting(CLE, {'base': 'qwen3.5:4b'})
        self.assertNotIn('Open WebUI est réglé sur un gros modèle', self.section())


class EssaiEtRoles(Base):
    def preparer_essai(self):
        self.installer()
        self.appel('serveur/appliquer', {})
        self.machine.unsloth.placement = placement_selon_ollama(self.machine)
        self.traiter()
        f = dict(M.fournisseur(self.desk.c))
        port_reel = int(self.machine.unsloth.url.rsplit(':', 1)[1])
        f['url'] = 'http://127.0.0.1:%d' % port_reel                               # le faux Unsloth écoute sur un port libre
        self.desk.setting(M.CLE_FOURNISSEUR, f)
        self.desk.c['ai_providers'][M.ID] = f

    def test_essai_vitesse_et_roles_proposes(self):
        self.preparer_essai()
        statut, d = self.appel('serveur/essai', {})
        self.assertEqual(statut, '200 OK', d)
        self.assertIn('mots/s', d['message'])
        self.assertIn('Rôles Rapide et Complexe sur Unsloth', d['message'])
        roles = M.roles_actuels(self.desk.c)
        self.assertTrue(roles['rapide']['sur_moteur'] and roles['complexe']['sur_moteur'])
        self.assertFalse(roles['controle']['sur_moteur'])
        self.assertFalse(U.reglage(self.desk)['roles_a_appliquer'])
        vision = [c for c in self.machine.unsloth.requetes_chat() if any(isinstance(m.get('content'), list) for m in c.get('messages') or [])]
        self.assertTrue(vision)

    def test_vision_attend_120_secondes(self):
        """Premier chargement du module d'images : la requête avec image part sur un client qui attend 120 s (conversation et JSON : délai ordinaire)."""
        self.preparer_essai()
        envois = []
        client_reel = M.client

        def client_note(cfg, timeout=None):
            http = client_reel(cfg, timeout)
            json_reel = http.json

            def json_note(methode, chemin, corps=None, *a, **k):
                image = any(isinstance(m.get('content'), list) for m in (corps or {}).get('messages') or [])
                envois.append((chemin, image, timeout))
                return json_reel(methode, chemin, corps, *a, **k)
            http.json = json_note
            return http
        with patch.object(M, 'client', client_note):
            statut, d = self.appel('serveur/essai', {})
        self.assertEqual(statut, '200 OK', d)
        vision = [t for chemin, image, t in envois if image]
        self.assertEqual(vision, [120], envois)
        rang = next(i for i, e in enumerate(envois) if e[1])
        texte_avant = [t for chemin, image, t in envois[:rang] if chemin == '/v1/chat/completions']
        self.assertEqual(texte_avant, [60, 60], envois)                       # conversation et JSON : délai ordinaire de l'essai


if __name__ == '__main__':
    unittest.main()
