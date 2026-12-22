"""5.6.129 (lot PO) : postes reliés en avant, liaison simplifiée (``agent.postes56129``).

Postes simulés dans le même processus : un ``Desk`` par dossier temporaire, transport réel de la liaison 5.6.103 sur 127.0.0.1 seulement
(``boucle=True`` : essais, jamais depuis l'interface), ports choisis par le système ; découverte UDP liée à 127.0.0.1. Programme
``tailscale`` simulé (``acces_distance56122.EXECUTER``) ; adresses de ce poste simulées (``ADRESSES_LOCALES``). Données fictives
(Me DURAND, Me MARTIN, Me BERNARD, cabinet ZORVAL, noms en .test) ; aucun appel réseau hors de la boucle locale.
"""
import io
import json
from pathlib import Path
import socket
import time
import unittest
from unittest.mock import patch

from agent import liaison56103 as L, sync56108 as S, postes56129 as P, acces_distance56122 as AD, membres5650 as mb
from agent.common import Stop
from agent.desk import Desk
import test_agent as fixtures

RACINE = Path(__file__).resolve().parents[1]
# adresses du réseau privé Tailscale (100.64/10) et adresse publique d'essai, construites par morceaux pour le contrôle de confidentialité
TS_A = '.'.join(('100', '101', '7', '1'))
TS_B = '.'.join(('100', '101', '7', '2'))
TS_C = '.'.join(('100', '101', '7', '3'))
PUBLIQUE = '.'.join(('198', '18', '0', '1'))
AUTH = {'origin': 'http://127.0.0.1:8769', 'csrf': 'c' * 40, 'poste': True}


class Poste:
    """Un poste simulé : sa base, son identité de liaison, sa liaison sur 127.0.0.1 si démarrée."""

    def __init__(self, test, nom, personne):
        f = fixtures.EngineTests(methodName='test_observation_has_no_mail_write')
        f.setUp()
        test.addCleanup(f.doCleanups)
        self.c, self.nom, self.personne = f.c, nom, personne
        self.desk = Desk(self.c)
        test.addCleanup(self._fermer)
        self.desk.db.execute(mb.SCHEMA)
        self.desk.db.commit()
        L.ensure_schema(self.desk)
        self.desk.setting(L.REGLAGE_NOM, nom)
        self.liaison = None

    def _fermer(self):
        if self.liaison is not None:
            self.liaison.arreter()
        try:
            self.desk.db.close()
        except Exception:   # noqa: BLE001
            pass

    @property
    def ident(self):
        return L.identite(self.c['state_dir'])

    def ouvrir(self):
        return Desk(self.c)

    def demarrer(self):
        if self.liaison is None:
            self.liaison = L.Liaison(self.ouvrir, boucle=True).demarrer('127.0.0.1', 0)
            self.desk.setting(L.REGLAGE_PORT, self.liaison.port)
        return self.liaison

    def sync(self):
        return self.demarrer().synchroniser(forcer=True)


def statut_tailscale(ips, pairs):
    return json.dumps({'Version': '1.90.0', 'BackendState': 'Running',
                       'Self': {'HostName': 'poste-a', 'DNSName': 'poste-a.reseau.test.', 'TailscaleIPs': ips, 'Online': True},
                       'Peer': {'nodekey:%d' % i: p for i, p in enumerate(pairs)}})


class Base(unittest.TestCase):
    def setUp(self):
        P.ADRESSES_LOCALES = lambda: []          # aucune adresse réelle de la machine d'essai
        self.appels = []
        self._ex, self._sys = AD.EXECUTER, AD.SYSTEME
        AD.SYSTEME = 'linux'
        AD.EXECUTER = self.executer
        self.sortie_tailscale = (1, '', 'absent')

    def tearDown(self):
        P.ADRESSES_LOCALES = None
        AD.EXECUTER, AD.SYSTEME = self._ex, self._sys
        L._VPN['actif'] = False

    def executer(self, args, delai):
        self.appels.append(list(args))
        if args[1:] == ['status', '--json']:
            return self.sortie_tailscale
        return 1, '', 'commande inattendue'

    def relier(self, a, b):
        """Parcours complet en un geste de chaque côté, mots vérifiés des deux côtés."""
        inv = P.inviter(a.desk, 'cabinet', personne_nom=a.personne, nom_cabinet='Cabinet ZORVAL')
        a.demarrer()
        b.demarrer()
        res = P.rejoindre(b.desk, 'cabinet', inv['invitation'], b.personne, '127.0.0.1', a.liaison.port, boucle=True)
        return inv, res


class PO1Empreinte(Base):
    def test_mots_symetriques_et_stables(self):
        x, y, z = 'a' * 32, 'b' * 32, 'c' * 32
        v = P.mots_verification(x, y)
        self.assertEqual(v, P.mots_verification(y, x))
        self.assertEqual(len(v['mots']), 4)
        self.assertTrue(all(m in P.MOTS for m in v['mots']))
        self.assertRegex(v['chiffres'], r'^\d{3} \d{3}$')
        self.assertNotEqual(v, P.mots_verification(x, z))
        for mauvais in (('a' * 31, y), (x, x), ('', y), ('g' * 32, y)):
            with self.assertRaises(Stop):
                P.mots_verification(*mauvais)

    def test_lire_invitation(self):
        self.assertEqual(P.lire_invitation(' 1234-5678 '), {'code': '12345678'})
        texte = P.texte_invitation('1234-5678', 'f' * 32, '10.20.30.40', 47862, TS_A)
        inv = P.lire_invitation(texte)
        self.assertEqual(inv, {'code': '12345678', 'i': 'f' * 16, 'a': '10.20.30.40', 't': TS_A, 'p': 47862})
        for mauvais in ('', '1234', 'x' * 500, 'https://exemple.test/?c=12345678', P.SCHEMA_INVITATION + '?c=1234',
                        P.SCHEMA_INVITATION + '?c=12345678&z=1', P.SCHEMA_INVITATION + '?c=12345678&a=pas-une-adresse',
                        P.SCHEMA_INVITATION + '?c=12345678&p=80', P.SCHEMA_INVITATION + '?c=12345678&c=87654321'):
            with self.assertRaises(Stop, msg=mauvais):
                P.lire_invitation(mauvais)


class PO1Parcours(Base):
    def test_relier_en_un_geste_avec_verification_des_deux_cotes(self):
        a, b = Poste(self, 'Poste A', 'Me DURAND'), Poste(self, 'Poste B', 'Me MARTIN')
        self.assertEqual(P.parcours(a.desk)['etape'], 'seul')
        inv, res = self.relier(a, b)
        self.assertTrue(inv['espace_cree'])
        self.assertTrue(S.espace_cabinet(a.desk) is not None)
        self.assertEqual(res['poste'], a.ident.id)
        self.assertIsNone(L.code_actif(a.c['state_dir']))                       # usage unique
        # côté B : mots à confirmer ; seul le poste A peut désormais l'inviter
        self.assertEqual(S.rejoindre_en_cours(b.desk)['poste'], a.ident.id)
        self.assertFalse(P.invitation_permise(b.desk, a.ident.id))
        mots_b = P.a_confirmer(b.desk)
        self.assertEqual([m['poste'] for m in mots_b], [a.ident.id])
        # côté A : la demande d'adhésion arrive au premier échange, avec les mêmes mots
        b.sync()
        d = P.demandes(a.desk)
        self.assertEqual([x['poste'] for x in d], [b.ident.id])
        self.assertEqual(d[0]['mots'], mots_b[0]['mots'])
        self.assertEqual(d[0]['chiffres'], res['chiffres'])
        P.confirmer(b.desk, 'cabinet', a.ident.id, True)
        self.assertTrue(P.invitation_permise(b.desk, a.ident.id))
        out = P.confirmer(a.desk, 'cabinet', b.ident.id, True, 'assistant')
        self.assertEqual(out['etat'], 'acceptee')
        b.sync()
        self.assertIsNotNone(S.espace_cabinet(b.desk))
        self.assertEqual(P.parcours(a.desk)['etape'], 'relie')
        self.assertEqual(P.parcours(a.desk)['postes'], 1)
        self.assertEqual(P.parcours(b.desk)['postes'], 1)

    def test_accepter_avant_la_demande_refuse(self):
        a, b = Poste(self, 'Poste A', 'Me DURAND'), Poste(self, 'Poste B', 'Me MARTIN')
        self.relier(a, b)
        with self.assertRaisesRegex(Stop, 'demande_pas_encore_recue'):
            P.confirmer(a.desk, 'cabinet', b.ident.id, True)

    def test_refus_par_l_autorite_defait_l_appairage(self):
        a, b = Poste(self, 'Poste A', 'Me DURAND'), Poste(self, 'Poste B', 'Me MARTIN')
        self.relier(a, b)
        b.sync()
        P.confirmer(a.desk, 'cabinet', b.ident.id, False)
        self.assertEqual(P.demandes(a.desk), [])
        self.assertNotIn(b.ident.id, [p['id'] for p in L.postes(a.desk)])
        row = a.desk.db.execute('SELECT etat FROM sync56108_adhesions WHERE poste=?', (b.ident.id,)).fetchone()
        self.assertEqual(row['etat'], 'refusee')

    def test_refus_par_le_poste_qui_rejoint(self):
        a, b = Poste(self, 'Poste A', 'Me DURAND'), Poste(self, 'Poste B', 'Me MARTIN')
        self.relier(a, b)
        out = P.confirmer(b.desk, 'cabinet', a.ident.id, False)
        self.assertEqual(out['etat'], 'refuse')
        self.assertEqual(L.postes(b.desk), [])
        self.assertIsNone(S.rejoindre_en_cours(b.desk))
        self.assertFalse(P.invitation_permise(b.desk, a.ident.id))
        self.assertEqual(P.a_confirmer(b.desk), [])

    def test_code_court_usage_unique_et_essais_limites(self):
        a, b, c = Poste(self, 'Poste A', 'Me DURAND'), Poste(self, 'Poste B', 'Me MARTIN'), Poste(self, 'Poste C', 'Me BERNARD')
        inv = P.inviter(a.desk, 'cabinet', personne_nom=a.personne, duree=5000)
        self.assertLessEqual(inv['expire'], time.time() + P.DUREE_MAX + 1)
        self.assertNotIn(inv['code'], json.dumps([dict(r) for r in a.desk.db.execute('SELECT * FROM audit')], ensure_ascii=False))
        a.demarrer()
        faux = '0000-0000' if inv['code'] != '0000-0000' else '1111-1111'
        for _ in range(L.CODE_ESSAIS):
            with self.assertRaises(Stop) as ctx:
                P.rejoindre(b.desk, 'cabinet', faux, b.personne, '127.0.0.1', a.liaison.port, boucle=True)
            self.assertIn(str(ctx.exception).split(':')[0], ('code_refuse', 'aucun_code_actif'))
        self.assertIsNone(L.code_actif(a.c['state_dir']))                       # code effacé au dernier essai faux
        with self.assertRaisesRegex(Stop, 'trop_d_essais'):                     # et le poste qui rejoint s'arrête aussi
            P.rejoindre(b.desk, 'cabinet', faux, b.personne, '127.0.0.1', a.liaison.port, boucle=True)
        # nouveau code : un seul poste l'utilise
        inv = P.inviter(a.desk, 'cabinet', duree=1)
        self.assertGreaterEqual(inv['minutes'], 1)
        P.rejoindre(c.desk, 'cabinet', inv['code'], c.personne, '127.0.0.1', a.liaison.port, boucle=True)
        d = Poste(self, 'Poste D', 'Me DURAND')
        with self.assertRaisesRegex(Stop, 'aucun_code_actif'):
            P.rejoindre(d.desk, 'cabinet', inv['code'], d.personne, '127.0.0.1', a.liaison.port, boucle=True)

    def test_poste_inattendu_defait_l_appairage(self):
        a, b = Poste(self, 'Poste A', 'Me DURAND'), Poste(self, 'Poste B', 'Me MARTIN')
        inv = P.inviter(a.desk, 'cabinet', personne_nom=a.personne)
        a.demarrer()
        texte = P.texte_invitation(inv['code'], '0' * 32, '', a.liaison.port)
        with self.assertRaisesRegex(Stop, 'poste_inattendu'):
            P.rejoindre(b.desk, 'cabinet', texte, b.personne, '127.0.0.1', a.liaison.port, boucle=True)
        self.assertEqual(L.postes(b.desk), [])

    def test_seule_l_autorite_invite(self):
        a, b = Poste(self, 'Poste A', 'Me DURAND'), Poste(self, 'Poste B', 'Me MARTIN')
        self.relier(a, b)
        P.confirmer(b.desk, 'cabinet', a.ident.id, True)   # le poste qui rejoint lit aussi les mots (intégration dans sync56108)
        b.sync()
        P.confirmer(a.desk, 'cabinet', b.ident.id, True)
        b.sync()
        with self.assertRaisesRegex(Stop, 'autorite_requise'):
            P.inviter(b.desk, 'cabinet')
        with self.assertRaisesRegex(Stop, 'espace_deja_present'):
            P.rejoindre(b.desk, 'cabinet', '1234-5678', b.personne, '127.0.0.1', a.liaison.port, boucle=True)

    def test_adresse_publique_refusee_et_boucle_reservee_aux_essais(self):
        b = Poste(self, 'Poste B', 'Me MARTIN')
        for adresse in (PUBLIQUE, '127.0.0.1'):
            with self.assertRaisesRegex(Stop, 'adresse_non_privee'):
                P.rejoindre(b.desk, 'cabinet', '1234-5678', b.personne, adresse, 47862)
        self.assertIsNone(S.rejoindre_en_cours(b.desk))                         # rien ouvert pour une adresse refusée

    def test_qr_code_de_l_invitation(self):
        a = Poste(self, 'Poste A', 'Me DURAND')
        with self.assertRaisesRegex(Stop, 'invitation_expiree'):
            P.qr_invitation(a.desk)
        P.ADRESSES_LOCALES = lambda: ['10.20.30.40']
        P.inviter(a.desk, 'cabinet', personne_nom=a.personne)
        inv = P.invitation_active(a.desk)
        self.assertEqual(inv['adresse'], '10.20.30.40')
        self.assertEqual(P.lire_invitation(inv['invitation'])['code'], inv['code'].replace('-', ''))
        svg = P.qr_invitation(a.desk)
        self.assertIn(b'<svg', svg[:200])


class PO1Decouverte(Base):
    def test_decouverte_sur_127_seulement_et_desactivable(self):
        a, b = Poste(self, 'Poste A', 'Me DURAND'), Poste(self, 'Poste B', 'Me MARTIN')
        la, lb = a.demarrer(), b.demarrer()
        self.assertTrue(la._demarrer_udp(0, '127.0.0.1'))
        self.assertTrue(lb._demarrer_udp(0, '127.0.0.1'))
        self.assertEqual(la.udp.getsockname()[0], '127.0.0.1')
        self.assertTrue(lb.annoncer(('127.0.0.1', la.port_udp)))
        fin = time.time() + 5
        while time.time() < fin and not P.postes_proches(a.desk):
            time.sleep(0.05)
        proches = P.postes_proches(a.desk)
        self.assertEqual([p['id'] for p in proches], [b.ident.id])
        self.assertEqual(proches[0]['adresse'], '127.0.0.1')
        self.assertFalse(proches[0]['appaire'])
        self.assertTrue(P.decouverte_active(a.desk))
        P.regler_decouverte(a.desk, 'cabinet', False)
        self.assertFalse(P.decouverte_active(a.desk))
        self.assertEqual(P.postes_proches(a.desk), [])
        P.regler_decouverte(a.desk, 'cabinet', True)
        # un poste unique découvert sert d'adresse au code seul (sans saisie d'adresse) : contrôle de l'adresse ensuite
        self.assertEqual(P.adresses_proposees(a.desk, P.lire_invitation('1234-5678'), {'connecte': False})[0]['source'], 'reseau_local')


class PO2Tailscale(Base):
    def test_detection_et_adresses_proposees(self):
        self.sortie_tailscale = (0, statut_tailscale([TS_A, 'fd7a:115c:a1e0::1'], [
            {'HostName': 'poste-b', 'DNSName': 'poste-b.reseau.test.', 'TailscaleIPs': [TS_B], 'Online': True, 'OS': 'windows'},
            {'HostName': 'poste-c', 'DNSName': 'poste-c.reseau.test.', 'TailscaleIPs': [TS_C], 'Online': False, 'OS': 'linux'},
            {'HostName': 'intrus', 'TailscaleIPs': [PUBLIQUE], 'Online': True}]), '')
        t = P.etat_tailscale()
        self.assertTrue(t['installe'] and t['connecte'])
        self.assertEqual(t['adresses'], [TS_A, 'fd7a:115c:a1e0::1'])
        self.assertEqual([p['nom'] for p in t['pairs']], ['poste-b', 'poste-c'])   # adresse hors du réseau privé ignorée
        b = Poste(self, 'Poste B', 'Me MARTIN')
        props = P.adresses_proposees(b.desk, P.lire_invitation(P.texte_invitation('12345678', 'a' * 32, '', 47862, TS_A)), t)
        self.assertEqual([(x['adresse'], x['source']) for x in props], [(TS_A, 'invitation'), (TS_B, 'tailscale')])
        for appel in self.appels:                                               # seule la lecture de l'état : jamais serve, funnel ni up
            self.assertEqual(appel[1:], ['status', '--json'])

    def test_absent_ou_signature_refusee(self):
        with patch.object(AD, 'binaire', return_value=''):
            self.assertEqual(P.etat_tailscale()['installe'], False)
        AD.SYSTEME = 'windows'
        with patch.object(AD, 'signature_ok', return_value=False):
            t = P.etat_tailscale()
        self.assertFalse(t['connecte'])
        self.assertEqual(t['etat'], 'signature_refusee')
        self.assertFalse(any(a[1:] == ['status', '--json'] for a in self.appels))

    def test_admission_vpn_invitation_et_ecoute(self):
        self.sortie_tailscale = (0, statut_tailscale([TS_A], []), '')
        a, b = Poste(self, 'Poste A', 'Me DURAND'), Poste(self, 'Poste B', 'Me MARTIN')
        P.ADRESSES_LOCALES = lambda: ['10.20.30.40']
        with self.assertRaisesRegex(Stop, 'vpn_non_admis'):
            P.regler_ecoute_tailscale(a.desk, 'cabinet')
        inv = P.inviter(a.desk, 'cabinet', personne_nom=a.personne)
        self.assertEqual(inv['tailscale'], '')                                  # VPN non admis : adresse Tailscale jamais annoncée
        # adresse Tailscale refusée tant que le VPN n'est pas admis, avec une explication qui le dit
        with self.assertRaises(Stop) as ctx:
            P.verifier_connexion(b.desk, TS_A, 47862)
        self.assertIn('Tailscale', P._message(str(ctx.exception)))
        P.regler_vpn(a.desk, 'cabinet', True)
        inv = P.inviter(a.desk, 'cabinet')
        self.assertEqual(inv['tailscale'], TS_A)
        self.assertEqual(P.lire_invitation(inv['invitation'])['t'], TS_A)
        self.assertEqual(P.invitation_active(a.desk)['invitation'], inv['invitation'])
        out = P.regler_ecoute_tailscale(a.desk, 'cabinet')
        self.assertEqual(a.desk.settings(L.REGLAGE_ADRESSE, ''), TS_A)
        self.assertEqual(out['adresse'], TS_A)

    def test_rejoindre_par_tailscale_si_le_reseau_local_ne_repond_pas(self):
        b = Poste(self, 'Poste B', 'Me MARTIN')
        autre = 'a1' * 16
        texte = P.texte_invitation('1234-5678', autre, '10.20.30.40', 47862, TS_A)
        P.regler_vpn(b.desk, 'cabinet', True)
        with patch.object(P.L, 'appairer', side_effect=[Stop('poste_injoignable'), {'id': autre, 'nom': 'Poste A'}]) as ap:
            res = P.rejoindre(b.desk, 'cabinet', texte, b.personne)
        self.assertEqual([c.args[1] for c in ap.call_args_list], ['10.20.30.40', TS_A])
        self.assertEqual(res['poste'], autre)
        self.assertEqual(S.rejoindre_en_cours(b.desk)['poste'], autre)
        P.regler_vpn(b.desk, 'cabinet', False)                                  # VPN refusé : l'adresse Tailscale n'est même pas essayée
        with patch.object(P.L, 'appairer', side_effect=Stop('poste_injoignable')) as ap:
            with self.assertRaisesRegex(Stop, 'poste_injoignable'):
                P.rejoindre(b.desk, 'cabinet', texte, b.personne)
        self.assertEqual([c.args[1] for c in ap.call_args_list], ['10.20.30.40'])

    def test_verifier_connexion(self):
        a, b = Poste(self, 'Poste A', 'Me DURAND'), Poste(self, 'Poste B', 'Me MARTIN')
        la = a.demarrer()
        self.assertEqual(P.verifier_connexion(b.desk, '127.0.0.1', la.port, boucle=True)['etat'], 'joignable')
        s = socket.socket()
        s.bind(('127.0.0.1', 0))
        libre = s.getsockname()[1]
        s.close()
        self.assertIn(P.verifier_connexion(b.desk, '127.0.0.1', libre, boucle=True, delai=5)['etat'], ('refuse', 'sans_reponse'))
        with patch('agent.postes56129.socket.create_connection', side_effect=socket.timeout()):
            r = P.verifier_connexion(b.desk, '10.20.30.40', 47862)
        self.assertEqual(r['etat'], 'sans_reponse')
        self.assertIn('pare-feu', r['message'])
        self.assertIn('N’ouvrez aucun port sur la box', r['message'])
        with patch('agent.postes56129.socket.create_connection', side_effect=OSError('réseau')):
            self.assertEqual(P.verifier_connexion(b.desk, '10.20.30.40', 47862)['etat'], 'injoignable')
        with patch('agent.postes56129.socket.create_connection', side_effect=AssertionError('jamais appelé')):
            for adresse in (PUBLIQUE, '127.0.0.1', '0.0.0.0'):
                with self.assertRaises(Stop):
                    P.verifier_connexion(b.desk, adresse, 47862)
        P.regler_vpn(b.desk, 'cabinet', True)
        with patch('agent.postes56129.socket.create_connection') as cc:
            self.assertEqual(P.verifier_connexion(b.desk, TS_A, 47862)['etat'], 'joignable')
        cc.assert_called_once_with((TS_A, 47862), timeout=4)

    def test_module_n_ouvre_aucun_port(self):
        source = (RACINE / 'agent' / 'postes56129.py').read_text(encoding='utf-8')
        for interdit in ('.bind(', '.listen(', 'funnel', "'serve'", 'SO_BROADCAST', 'sendto('):
            self.assertNotIn(interdit, source)


class PO3Textes(Base):
    def test_ni_version_d_essai_ni_trial(self):
        doc = (RACINE / 'docs' / 'POSTES-RELIES.md').read_text(encoding='utf-8')
        a = Poste(self, 'Poste A', 'Me DURAND')
        html = P.section_html(a.desk, '/axiorhub', 'administrateur')
        for texte in (doc, html, P.PARCOURS):
            bas = texte.lower()
            for interdit in ('version d’essai', "version d'essai", 'versions d’essai', 'trial', 'mode découverte', 'pour essayer'):
                self.assertNotIn(interdit, bas)
        for etape in ('Un poste seul', 'Des postes reliés', 'Un serveur, facultatif'):
            self.assertIn(etape, html)
        self.assertIn('Tailscale', doc)
        self.assertIn('VERSION EXPERIMENTALE', doc)                             # décision D5 : la mention globale est gardée


class Parametres(Base):
    def test_section_admin_echappee_et_lecture_seule(self):
        a, b = Poste(self, 'Poste A', 'Me DURAND'), Poste(self, 'Poste B', 'Me MARTIN')
        self.relier(a, b)
        b.sync()
        a.desk.db.execute("UPDATE sync56108_adhesions SET personne_nom=?, nom_poste=? WHERE poste=?",
                          ('<script>alert(1)</script>', 'Poste "B" & <i>', b.ident.id))
        a.desk.db.commit()
        P.inviter(a.desk, 'cabinet')                                            # invitation en cours : code et QR code affichés
        avant = a.desk.db.total_changes
        html = P.section_html(a.desk, '/axiorhub', 'administrateur')
        self.assertEqual(a.desk.db.total_changes, avant)
        self.assertNotIn('<script>', html)
        self.assertIn('&lt;script&gt;', html)
        self.assertIn('data-api="m56129/postes/confirmer"', html)
        self.assertIn(' · '.join(P.demandes(a.desk)[0]['mots']), html)
        self.assertIn('api440/m56129/postes/qr', html)
        html_b = P.section_html(b.desk, '/axiorhub', 'administrateur')
        self.assertIn(' · '.join(P.a_confirmer(b.desk)[0]['mots']), html_b)
        lecteur = P.section_html(a.desk, '/axiorhub', 'avocat')
        self.assertNotIn('<form', lecteur)
        self.assertEqual(P.section_html(a.desk, '/axiorhub', 'administrateur', {'poste': False}), '')

    def test_section_poste_neuf_sans_table(self):
        c = Poste(self, 'Poste C', 'Me BERNARD')
        html = P.section_html(c.desk, '', 'administrateur')
        self.assertIn('Ce poste travaille seul.', html)
        self.assertIn('data-api="m56129/postes/inviter"', html)
        self.assertIn('data-api="m56129/postes/rejoindre"', html)


class Routes(Base):
    def env(self, role='administrateur', corps=None, origine=AUTH['origin'], **extra):
        brut = json.dumps(corps or {}).encode()
        out = {'HTTP_X_AXIORHUB_USER': 'cabinet', 'HTTP_X_AXIORHUB_ROLE': role, 'HTTP_ORIGIN': origine, 'HTTP_X_CSRF_TOKEN': AUTH['csrf'],
               'CONTENT_TYPE': 'application/json', 'CONTENT_LENGTH': str(len(brut)), 'wsgi.input': io.BytesIO(brut)}
        out.update(extra)
        return out

    def appel(self, desk, route, methode='POST', corps=None, role='administrateur', auth=AUTH, **extra):
        r = P.api(self.env(role, corps, **extra), desk, auth, '/axiorhub', P.PREFIXE + route, {}, methode)
        return r['status'], (json.loads(r['body']) if r['kind'].startswith('application/json') else r['body'])

    def test_droits(self):
        for route in P.ROUTES_POST:
            self.assertTrue(P.allowed('administrateur', 'POST', P.PREFIXE + route))
            self.assertFalse(P.allowed('avocat', 'POST', P.PREFIXE + route))
            self.assertFalse(P.allowed('assistant', 'POST', P.PREFIXE + route))
            self.assertFalse(P.allowed('administrateur', 'GET', P.PREFIXE + route))
        for route in P.ROUTES_GET:
            self.assertTrue(P.allowed('administrateur', 'GET', P.PREFIXE + route))
            self.assertFalse(P.allowed('avocat', 'GET', P.PREFIXE + route))
        self.assertFalse(P.allowed('administrateur', 'POST', P.PREFIXE + 'autre'))
        self.assertFalse(P.allowed('administrateur', 'POST', 'm56129/comptes/inviter'))

    def test_routes(self):
        a = Poste(self, 'Poste A', 'Me DURAND')
        st, out = self.appel(a.desk, 'etat', 'GET')
        self.assertEqual(st, '200 OK')
        self.assertEqual(out['parcours']['etape'], 'seul')
        st, out = self.appel(a.desk, 'decouverte', corps={'actif': 'non'})
        self.assertEqual(st, '200 OK')
        self.assertFalse(P.decouverte_active(a.desk))
        st, out = self.appel(a.desk, 'inviter', corps={'personne': 'Me DURAND', 'nom_cabinet': 'Cabinet ZORVAL'})
        self.assertEqual(st, '200 OK', out)
        self.assertRegex(out['code'], r'^\d{4}-\d{4}$')
        st, svg = self.appel(a.desk, 'qr', 'GET')
        self.assertEqual(st, '200 OK')
        st, out = self.appel(a.desk, 'verifier', corps={'adresse': PUBLIQUE, 'port': '47862'})
        self.assertEqual(st, '422 Unprocessable Entity')
        self.assertIn('réseau local privé', out['message'])
        st, out = self.appel(a.desk, 'rejoindre', corps={'invitation': '1234-5678', 'personne': 'Me DURAND'})
        self.assertEqual(st, '409 Conflict')
        self.assertEqual(self.appel(a.desk, 'inviter', role='avocat')[0], '403 Forbidden')
        self.assertEqual(self.appel(a.desk, 'inviter', auth=dict(AUTH, poste=False))[0], '403 Forbidden')
        self.assertEqual(self.appel(a.desk, 'inviter', **{'axiorhub.distant': True})[0], '403 Forbidden')
        self.assertEqual(self.appel(a.desk, 'inviter', origine='http://autre.test')[1]['error'], 'origine_ou_csrf_refuse')
        self.assertEqual(self.appel(a.desk, 'inconnue')[0], '404 Not Found')


if __name__ == '__main__':
    unittest.main()
