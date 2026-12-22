"""5.6.129 (lot B, étape 5) : règles, chiffrement et IA par compte — matrice du dossier technique B4 (Sieve existant, conflit, retour
arrière), B5 (clé absente : blocage sans repli en clair) et B6 (IA désactivée pour un compte : aucun appel).

Sieve : faux serveur ManageSieve local (``faux_sieve56127``). OpenPGP : le vrai GnuPG du poste, trousseaux temporaires (sauté sans GnuPG).
Adresses fictives en .test ; aucun réseau extérieur.
"""
from email import policy
from email.message import EmailMessage
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

from agent import comptes56129 as CP, pgp56129 as G, sieve56127 as V
from agent.common import Stop
from faux_sieve56127 import FauxSieve
from test_v490 import SendBase
from test_v56129_envoi import ADRESSE, Prepa

AV, ADMIN = ('maitre', 'avocat'), ('admin', 'administrateur')
EXISTANT = 'require ["fileinto"];\r\nif header :contains "subject" "facture" {\r\n  fileinto "Comptabilité";\r\n}\r\n'
REGLE = {'champ': 'expediteur', 'contient': 'greffe', 'action': 'ranger', 'cible': 'Juridictions'}


class Base(Prepa, SendBase):
    def setUp(self):
        super().setUp()
        self.ident = self.preparer_compte()
        self.vue = CP.vue(self.desk, self.ident)

    def serveur(self, **kw):
        s = FauxSieve(**kw)
        self.addCleanup(s.fermer)
        return s

    def client(self, s):
        c = V.Client('127.0.0.1', s.port, contexte_tls=s.contexte_client()).connecter('cabinet', 'mdp-fictif')
        self.addCleanup(c.fermer)
        return c


class SieveParCompte(Base):
    def test_regles_propres_a_chaque_compte(self):
        s = self.serveur()
        V.appliquer(self.vue, AV, regles=[REGLE], client=self.client(s))
        self.assertEqual(V._regles(self.vue), [REGLE])
        self.assertEqual(V._regles(self.desk), [])                                   # le compte du cabinet garde ses règles
        html = V.section_html(self.desk, '', 'avocat')
        self.assertIn('data-sieve129-compte', html)
        self.assertIn('greffe', html)

    def test_conditions_multiples_taille_et_drapeau(self):
        r = {'conditions': [{'champ': 'objet', 'contient': 'urgent'}, {'champ': 'taille', 'contient': '2048'}], 'mode': 'une',
             'action': 'marquer', 'drapeau': 'important'}
        requis, texte = V.regle_sieve(r)
        self.assertEqual(requis, {'imap4flags'})
        self.assertIn('anyof (header :contains "subject" "urgent", size :over 2048K)', texte)
        self.assertIn('addflag "$Important"', texte)
        self.assertEqual(V.regle_du_formulaire({'champ': 'objet', 'contient': 'a', 'champ2': 'expediteur', 'contient2': 'b', 'mode': 'toutes',
                                                'action': 'ranger', 'cible': 'X'})['conditions'][1], {'champ': 'expediteur', 'contient': 'b'})
        for mauvaise in ({'conditions': [], 'action': 'marquer'}, {'conditions': [{'champ': 'taille', 'contient': 'beaucoup'}], 'action': 'marquer'},
                         {'champ': 'objet', 'contient': 'x', 'action': 'marquer', 'drapeau': 'rouge'}):
            with self.assertRaises(Stop):
                V.regle_sieve(mauvaise)

    def test_B4_extension_non_annoncee_rien_n_est_envoye(self):
        s = self.serveur(extensions='vacation', scripts={'perso': EXISTANT}, actif='perso')
        with self.assertRaisesRegex(Stop, 'sieve_extension_absente:fileinto'):
            V.apercu(self.vue, AV, regles=[REGLE], client=self.client(s))
        self.assertNotIn('CHECKSCRIPT', s.journal)
        self.assertNotIn('PUTSCRIPT', s.journal)

    def test_B4_apercu_sans_ecriture_puis_conflit_detecte(self):
        s = self.serveur(scripts={'perso': EXISTANT}, actif='perso')
        a = V.apercu(self.vue, AV, regles=[REGLE], client=self.client(s))
        self.assertNotIn('PUTSCRIPT', s.journal)
        self.assertTrue(any('greffe' in l for l in a['diff'] if l.startswith('+')))
        self.assertFalse(any(l.startswith('-') and 'Comptabilité' in l for l in a['diff']))   # intégration non destructive
        s.scripts['perso'] = EXISTANT.replace('facture', 'avoir')                     # modifié ailleurs entre l'aperçu et la confirmation
        with self.assertRaisesRegex(Stop, 'sieve_modifie_entre_temps'):
            V.appliquer(self.vue, AV, regles=[REGLE], client=self.client(s), empreinte=a['empreinte'])
        self.assertNotIn('PUTSCRIPT', s.journal)
        a = V.apercu(self.vue, AV, regles=[REGLE], client=self.client(s))
        V.appliquer(self.vue, AV, regles=[REGLE], client=self.client(s), empreinte=a['empreinte'])
        self.assertIn('greffe', s.scripts['perso'])
        self.assertIn('avoir', s.scripts['perso'])                                    # script existant préservé

    def test_B4_verification_apres_ecriture_et_retour_arriere(self):
        s = self.serveur(scripts={'perso': EXISTANT}, actif='perso')
        c = self.client(s)
        lire = c.lire
        with patch.object(c, 'lire', side_effect=lambda nom: lire(nom) if 'greffe' not in s.scripts.get(nom, '') else 'autre chose'):
            with self.assertRaisesRegex(Stop, 'sieve_verification_echouee'):
                V.appliquer(self.vue, AV, regles=[REGLE], client=c)
        self.assertEqual(s.scripts['perso'], EXISTANT)                                # version précédente remise

    def test_regles_ordonnees_et_retirees(self):
        s = self.serveur()
        autre = {'champ': 'objet', 'contient': 'facture', 'action': 'marquer'}
        V.appliquer(self.vue, AV, regles=[REGLE, autre], client=self.client(s))
        V.ordonner(self.vue, AV, [1, 0], client=self.client(s))
        self.assertEqual(V._regles(self.vue), [autre, REGLE])
        script = s.scripts[V.NOM_DEFAUT]
        self.assertLess(script.index('facture'), script.index('greffe'))               # l'ordre du serveur suit celui de l'avocat
        with self.assertRaisesRegex(Stop, 'regle_inconnue'):
            V.ordonner(self.vue, AV, [0, 0], client=self.client(s))
        V.retirer_regle(self.vue, AV, 0, client=self.client(s))
        self.assertEqual(V._regles(self.vue), [REGLE])
        self.assertNotIn('facture', s.scripts[V.NOM_DEFAUT])

    def test_route_par_compte(self):
        CP.garde_route(self.desk, 'm56127/sieve/apercu', {'compte': self.ident})   # route qui sait travailler depuis un compte ajouté


class IAParCompte(Base):
    def test_B6_ia_desactivee_aucun_appel(self):
        from agent.pause5629 import blocked_for_config
        cfg = CP.config_pour(self.desk, self.ident)
        self.assertEqual(blocked_for_config(cfg), '')
        CP.regler_ia(self.desk, 'admin', self.ident, False)
        self.assertEqual(blocked_for_config(cfg), 'ia_desactivee_pour_ce_compte')    # relu avant chaque appel au modèle
        self.assertEqual(blocked_for_config(self.desk.c), '')                        # le compte du cabinet suit ses propres réglages
        appels = []
        CP.relever_comptes_ajoutes(self.desk, moteur=lambda c: appels.append(c))
        self.assertEqual(appels, [])                                                 # relève sans analyse
        self.assertEqual(CP.etat_releve(self.desk, self.ident)['motif'], 'ia_desactivee')
        with self.assertRaisesRegex(Stop, 'ia_desactivee_pour_ce_compte'):
            CP.ia_autorisee(self.desk, self.ident)
        from agent.boite5625 import _compte_du_travail
        with self.assertRaisesRegex(Stop, 'ia_desactivee_pour_ce_compte'):
            _compte_du_travail(self.vue)
        with self.assertRaises(Stop):
            CP.regler_ia(self.desk, 'admin', self.ident, 'non')                      # booléen strict
        with self.assertRaisesRegex(Stop, 'compte_historique'):
            CP.regler_ia(self.desk, 'admin', CP.compte_historique(self.f.c), False)

    def test_travail_execute_dans_le_compte(self):
        from agent import intelligence
        from agent.boite5625 import _compte_du_travail
        self.assertEqual(_compte_du_travail(self.vue), {'compte56129': self.ident})
        self.assertEqual(_compte_du_travail(self.desk), {})
        vu = []
        with patch.object(intelligence, 'prepare_reply', lambda desk, args: vu.append(CP.compte_de_vue(desk)) or {}):
            intelligence.perform(self.desk, 'prepare_reply', {'key': 'k' * 64, 'compte56129': self.ident})
        self.assertEqual(vu, [self.ident])
        CP.regler_ia(self.desk, 'admin', self.ident, False)
        with self.assertRaisesRegex(Stop, 'ia_desactivee_pour_ce_compte'):
            intelligence.perform(self.desk, 'prepare_reply', {'key': 'k' * 64, 'compte56129': self.ident})

    def test_geste_reserve_a_l_administrateur(self):
        self.assertTrue(CP.allowed('administrateur', 'POST', CP.PREFIXE + 'ia'))
        self.assertFalse(CP.allowed('avocat', 'POST', CP.PREFIXE + 'ia'))
        self.assertIn(CP.PREFIXE + 'ia', CP.section_html(self.desk, '/api/', 'admin', 'administrateur'))


def _arreter_agent(d):
    gpg = G.binaire()
    if not gpg:
        return
    gpgconf = shutil.which('gpgconf') or str(Path(gpg).with_name('gpgconf.exe' if os.name == 'nt' else 'gpgconf'))
    try:
        subprocess.run([gpgconf, '--homedir', G._chemin(gpg, d), '--kill', 'gpg-agent'], capture_output=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        pass


def _gpg_utilisable():
    if not G.disponible():
        return False
    d = tempfile.mkdtemp(prefix='pgp129-')
    try:
        gpg = G.binaire()
        r = subprocess.run([gpg, '--homedir', G._chemin(gpg, d), '--batch', '--pinentry-mode', 'loopback', '--passphrase', '',
                            '--quick-gen-key', 'Sonde <sonde@exemple.test>', 'ed25519', 'sign', '1d'], capture_output=True, timeout=60)
        return r.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False
    finally:
        _arreter_agent(d)
        shutil.rmtree(d, ignore_errors=True)


GPG = _gpg_utilisable()


class Correspondant:
    """Trousseau séparé d'un correspondant fictif : génère sa clé (signature + chiffrement) et l'exporte."""

    def __init__(self, test, adresse, expire='1d', phrase=''):
        self.d = tempfile.mkdtemp(prefix='pgp129c-')
        test.addCleanup(shutil.rmtree, self.d, True)
        test.addCleanup(_arreter_agent, self.d)
        self.adresse, self.phrase = adresse, phrase
        self.run('--quick-gen-key', 'Correspondant <%s>' % adresse, 'ed25519', 'sign', expire)
        self.fpr = [l.split(':')[9] for l in self.run('--with-colons', '--list-keys').decode().splitlines() if l.startswith('fpr')][0]
        self.run('--quick-add-key', self.fpr, 'cv25519', 'encr', expire)

    def run(self, *args, entree=b'', verifier=True):
        gpg = G.binaire()
        r = subprocess.run([gpg, '--homedir', G._chemin(gpg, self.d), '--batch', '--pinentry-mode', 'loopback', '--passphrase', self.phrase] + list(args),
                           input=entree, capture_output=True, timeout=60)
        assert r.returncode == 0 or not verifier, r.stderr[-400:]
        return r.stdout

    def publique(self):
        return self.run('--armor', '--export', self.fpr).decode()

    def privee(self):
        return self.run('--armor', '--export-secret-keys', self.fpr).decode()


def brouillon(option, de=ADRESSE, to='client@exemple-client.test', bcc=''):
    m = EmailMessage(policy=policy.SMTP)
    m['From'], m['To'], m['Subject'] = de, to, 'Projet de protocole'
    if bcc:
        m['Bcc'] = bcc
    if option:
        m[G.EN_TETE] = option
    m.set_content('Cher Confrère, ci-joint le projet.')
    return m


def sortant(b):
    m = EmailMessage(policy=policy.SMTP)
    for k in ('From', 'To', 'Subject'):
        m[k] = b[k]
    m['Message-ID'] = '<essai-129@exemple-cabinet.test>'
    m.set_content('Cher Confrère, ci-joint le projet.')
    return m


@unittest.skipUnless(GPG, 'GnuPG absent ou inutilisable sur ce poste')
class OpenPGP(Base):
    def setUp(self):
        super().setUp()
        self.addCleanup(_arreter_agent, str(G.dossier(self.desk)))
        self.client = Correspondant(self, 'client@exemple-client.test')

    def importer_valider(self, c):
        r = G.importer(self.desk, AV, c.publique())
        self.assertEqual(r['empreintes'], [c.fpr])
        return G.valider(self.desk, AV, c.fpr)

    def test_B5_cle_non_validee_ou_absente_rien_ne_part(self):
        b = brouillon('chiffrer')
        with self.assertRaisesRegex(Stop, 'pgp_cle_destinataire_absente:client@exemple-client.test'):
            G.controler(self.desk, b, ['client@exemple-client.test'])
        G.importer(self.desk, AV, self.client.publique())                            # importée mais pas validée
        with self.assertRaisesRegex(Stop, 'pgp_cle_destinataire_absente'):
            G.appliquer(self.desk, sortant(b), b, ['client@exemple-client.test'])
        with self.assertRaisesRegex(Stop, 'pgp_cle_illisible'):
            G.importer(self.desk, AV, 'pas une clé')
        with self.assertRaisesRegex(Stop, 'role_insuffisant'):
            G.importer_privee(self.desk, AV, self.client.privee(), '')

    def test_B5_chiffre_pour_tous_sans_reveler_la_copie_cachee(self):
        cache = Correspondant(self, 'discret@exemple-client.test')
        self.importer_valider(self.client)
        self.importer_valider(cache)
        b = brouillon('chiffrer', bcc='discret@exemple-client.test')
        out = G.appliquer(self.desk, sortant(b), b, ['client@exemple-client.test', 'discret@exemple-client.test'])
        brut = out.as_bytes(policy=policy.SMTP)
        self.assertEqual(out.get_content_type(), 'multipart/encrypted')
        self.assertNotIn(b'ci-joint le projet', brut)                                 # jamais en clair
        self.assertNotIn(b'discret@', brut)
        self.assertEqual(str(out['Subject']), 'Projet de protocole')
        chiffre = list(out.iter_parts())[1].get_payload(decode=True)
        gpg = G.binaire()
        r = subprocess.run([gpg, '--homedir', G._chemin(gpg, self.client.d), '--batch', '--list-packets'], input=chiffre, capture_output=True, timeout=60)
        paquets = (r.stdout + r.stderr).decode('utf-8', 'replace')
        self.assertIn('keyid 0000000000000000', paquets)                               # destinataire caché : aucun identifiant de clé
        # chacun lit le message ; GnuPG du destinataire visible signale seulement l'essai de sa clé sur le paquet anonyme (code 2)
        for c in (self.client, cache):
            self.assertIn(b'ci-joint le projet', c.run('--decrypt', entree=chiffre, verifier=False))

    def test_B5_signature_verifiee_et_identite_requise(self):
        cabinet = Correspondant(self, ADRESSE, phrase='phrase-fictive-129')
        b = brouillon('signer')
        with self.assertRaisesRegex(Stop, 'pgp_identite_absente'):
            G.controler(self.desk, b, ['client@exemple-client.test'])
        G.importer_privee(self.desk, ADMIN, cabinet.privee(), 'phrase-fictive-129', self.ident)
        out = G.appliquer(self.desk, sortant(b), b, ['client@exemple-client.test'])
        self.assertEqual(out.get_content_type(), 'multipart/signed')
        v = G.verifier(self.desk, out.as_bytes(policy=policy.SMTP))
        self.assertTrue(v['valide'])
        self.assertEqual(v['empreinte'], cabinet.fpr)
        rows = self.desk.db.execute("SELECT secret FROM pgp56129_cles WHERE nature='privee'").fetchall()
        self.assertTrue(rows and all('vault' in r[0] for r in rows))                  # phrase au coffre, jamais en base
        self.assertFalse(self.desk.db.execute("SELECT 1 FROM pgp56129_cles WHERE secret LIKE '%phrase-fictive%'").fetchone())

    def test_B5_cle_expiree_refusee(self):
        vieux = Correspondant(self, 'ancien@exemple-client.test', expire='seconds=2')
        self.importer_valider(vieux)
        time.sleep(3.5)
        b = brouillon('chiffrer', to='ancien@exemple-client.test')
        with self.assertRaisesRegex(Stop, 'pgp_cle_inutilisable|pgp_cle_destinataire_absente'):
            G.controler(self.desk, b, ['ancien@exemple-client.test'])

    def test_openpgp_et_smime_exclusifs(self):
        b = brouillon('chiffrer')
        b['X-AxiorHub-SMIME'] = 'signer'
        with self.assertRaisesRegex(Stop, 'pgp_et_smime'):
            G.controler(self.desk, b, ['client@exemple-client.test'])


class OpenPGPSansGnuPG(Base):
    def test_B5_gnupg_absent_rien_ne_part(self):
        with patch.object(G, 'binaire', return_value=''):
            b = brouillon('chiffrer')
            with self.assertRaisesRegex(Stop, 'pgp_indisponible'):
                G.appliquer(self.desk, sortant(b), b, ['client@exemple-client.test'])
            simple = brouillon('')
            self.assertEqual(str(G.appliquer(self.desk, sortant(simple), simple, ['x@exemple.test'])['Subject']), 'Projet de protocole')
            self.assertIn('GnuPG n’est pas installé', G.section_html(self.desk, '', 'avocat'))

    def test_droits(self):
        from agent.standalone_auth import allowed
        self.assertTrue(G.allowed('avocat', 'POST', G.PREFIXE + 'importer'))
        self.assertFalse(G.allowed('avocat', 'POST', G.PREFIXE + 'privee'))
        self.assertFalse(G.allowed('assistant', 'POST', G.PREFIXE + 'valider'))
        self.assertFalse(allowed('avocat', 'POST', '/api440/' + G.PREFIXE + 'privee'))
        self.assertTrue(allowed('avocat', 'POST', '/api440/' + G.PREFIXE + 'valider'))


if __name__ == '__main__':
    unittest.main()
