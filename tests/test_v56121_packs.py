"""5.6.121 (lot PK, cahier § 17) : packs de droit — chargeur commun, pièces écartées, empreintes, adaptation du cabinet jamais écrasée,
import signé (signature puis accord), catalogue signé (faux catalogue local), fonctions masquées hors FR, jours fériés, page et API, banc.

Clé de signature d'ESSAI fabriquée ici (jamais la vraie clé). Aucun réseau : toute résolution de nom hors de 127.0.0.1, localhost et ::1 est
refusée ; le catalogue est servi par une fonction locale. Données fictives (DURAND, MARTIN, KERVILAC, ZORVAL, DOS-001, example.test).
"""
import base64
import contextlib
import hashlib
import io
import json
from pathlib import Path
import shutil
import socket
import struct
import tempfile
import unittest
from unittest.mock import patch
import uuid
import zipfile

from agent import juridiction56120 as J, packs56121 as P
from agent.common import Stop
from agent.desk import Desk
from agent.erreurs5634 import Qualified
import test_agent as fixtures

ADMIN, AVOCAT = ('cabinet', 'administrateur'), ('avocat.durand', 'avocat')
ORIGINE, JETON = 'https://pilote.example.test', 'jeton-csrf-fictif'
_vrai_getaddrinfo = socket.getaddrinfo


def _local_seulement(hote, *args, **kwargs):
    if str(hote) not in ('127.0.0.1', 'localhost', '::1'):
        raise socket.gaierror('résolution refusée pendant les essais : %s' % hote)
    return _vrai_getaddrinfo(hote, *args, **kwargs)


def setUpModule():
    global _p
    _p = patch('socket.getaddrinfo', _local_seulement)
    _p.start()


def tearDownModule():
    _p.stop()


def _chaine(b):
    return struct.pack('>I', len(b)) + b


class CleEssai:
    """Clé Ed25519 fabriquée pour l'essai ; signatures au format SSHSIG (celui de ``ssh-keygen -Y sign``)."""

    def __init__(self):
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
        self.privee = Ed25519PrivateKey.generate()
        self.blob = _chaine(b'ssh-ed25519') + _chaine(self.privee.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw))

    def signataires(self, dossier):
        p = Path(dossier) / 'signataires-essai'
        p.write_text('axiorhub-pilote namespaces="axiorhub-release" ssh-ed25519 %s essai\n' % base64.b64encode(self.blob).decode(), encoding='utf-8')
        return p

    def signer(self, message, espace=b'axiorhub-release'):
        a_signer = b'SSHSIG' + _chaine(espace) + _chaine(b'') + _chaine(b'sha512') + _chaine(hashlib.sha512(message).digest())
        sig = _chaine(b'ssh-ed25519') + _chaine(self.privee.sign(a_signer))
        blob = b'SSHSIG' + struct.pack('>I', 1) + _chaine(self.blob) + _chaine(espace) + _chaine(b'') + _chaine(b'sha512') + _chaine(sig)
        return ('-----BEGIN SSH SIGNATURE-----\n' + base64.b64encode(blob).decode() + '\n-----END SSH SIGNATURE-----\n').encode()


def reempreinter(dossier):
    """Recalcule les empreintes d'un pack de copie (comme ``scripts/banc-packs.py --empreintes``)."""
    pj = Path(dossier) / 'pack.json'
    data = json.loads(pj.read_text(encoding='utf-8'))
    fichiers, _ = P._lire_dossier(Path(dossier))
    data['empreintes'] = {n: P.empreinte_piece(b) for n, b in fichiers.items() if n not in ('pack.json', P.SIGNATURE)}
    pj.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding='utf-8')
    return data


def archive(dossier, modifier=None):
    """Archive ZIP d'un pack (copie), avec ``modifier(fichiers)`` appliqué avant le calcul des empreintes."""
    fichiers, _ = P._lire_dossier(Path(dossier))
    fichiers = dict(fichiers)
    if modifier:
        modifier(fichiers)
    pack = json.loads(fichiers['pack.json'])
    pack['empreintes'] = {n: P.empreinte_piece(b) for n, b in fichiers.items() if n != 'pack.json'}
    fichiers['pack.json'] = json.dumps(pack, ensure_ascii=False).encode('utf-8')
    tampon = io.BytesIO()
    with zipfile.ZipFile(tampon, 'w') as z:
        for n, b in sorted(fichiers.items()):
            z.writestr(n, b)
    return tampon.getvalue()


def version_metier(fichiers, version, taux=None):
    m = json.loads(fichiers['metier.json'])
    m['version'] = version
    if taux:
        m['taxes']['note'] = 'Note revue (fictive).'
    fichiers['metier.json'] = json.dumps(m, ensure_ascii=False, indent=1).encode('utf-8')
    p = json.loads(fichiers['pack.json'])
    p['version'] = version
    fichiers['pack.json'] = json.dumps(p, ensure_ascii=False).encode('utf-8')


class Base(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.EngineTests(methodName='test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.desk = Desk(self.f.c)
        self.addCleanup(self.desk.db.close)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.racine = Path(self.tmp.name) / 'packs'
        shutil.copytree(P.RACINE, self.racine)
        p = patch.object(P, 'RACINE', self.racine)
        p.start()
        self.addCleanup(p.stop)
        P._CACHE.clear()
        self.addCleanup(P._CACHE.clear)
        P._PRETS.clear()

    def ecrire(self, code, nom, valeur):
        chemin = self.racine / code / nom
        chemin.write_text(valeur if isinstance(valeur, str) else json.dumps(valeur, ensure_ascii=False, indent=1), encoding='utf-8')

    def lire(self, code, nom):
        return json.loads((self.racine / code / nom).read_text(encoding='utf-8'))


# ================================================================================================ chargement et validation
class Chargement(Base):
    def test_six_packs_livres_valides_et_empreintes(self):
        P._CACHE.clear()
        with patch.object(P, 'RACINE', Path(fixtures.__file__).resolve().parent.parent / 'agent' / 'data' / 'packs'):
            for code in P.CODES:
                r = P.charger(code)
                self.assertTrue(r['valide'], (code, r['erreurs']))
                self.assertEqual(r['pack']['relecture'], {'statut': 'non relu'})
                for nom, p in r['pieces'].items():
                    self.assertIn(p['etat'], ('valide', 'absente'), (code, nom, p.get('message')))
                    if p['etat'] == 'absente':
                        self.assertIn(nom, P.CJ)        # seules les pièces du lot CJ peuvent manquer dans cette copie
                for nom, meta in (r['pack'].get('trames') or {}).items():
                    self.assertEqual(meta['statut_relecture'], 'non relu')
                    self.assertEqual(r['pieces'][nom]['etat'], 'valide')

    def test_correspondance_des_codes(self):
        self.assertEqual(P.dossier_du_code('UK-EAW'), 'GB-EAW')
        self.assertEqual(P.dossier_du_code('GB-EAW'), 'GB-EAW')
        self.assertEqual(P.dossier_du_code('qc'), 'CA-QC')
        self.assertEqual(P.dossier_du_code('../FR'), '')
        self.assertTrue(P.charger('UK-EAW')['valide'])
        self.assertEqual(P.trames(None, 'UK-EAW')[0]['droit'], 'UK-EAW')

    def test_piece_invalide_ecartee_avec_message_les_autres_servent(self):
        m = self.lire('DE', 'metier.json')
        m['taxes']['source'] = ''                       # un taux sans source officielle : rien d'inventé
        m['inconnue'] = 1
        self.ecrire('DE', 'metier.json', m)
        reempreinter(self.racine / 'DE')
        r = P.charger('DE')
        self.assertTrue(r['valide'])
        self.assertEqual(r['pieces']['metier.json']['etat'], 'ecartee')
        self.assertIn('clé inconnue « inconnue »', r['pieces']['metier.json']['message'])
        self.assertEqual(r['pieces']['playbook.json']['etat'], 'valide')
        self.assertIsNone(P.piece(self.desk, 'DE', 'metier.json'))
        self.assertFalse(P.fonction_disponible(self.desk, 'rpva_ebarreau', code='DE'))      # repli prudent : fonctions françaises masquées
        self.assertFalse(P.fonction_disponible(self.desk, 'formulaires', code='DE'))

    def test_taux_sans_source_refuse(self):
        m = self.lire('ES', 'metier.json')
        m['taxes']['source'] = ''
        self.assertIn('taxes : source officielle (https) obligatoire pour un taux', P.valider_metier(m, 'ES'))
        m = self.lire('ES', 'metier.json')
        m['feries']['source'] = 'http://exemple.example.test/'
        self.assertTrue(any('feries : source officielle' in x for x in P.valider_metier(m, 'ES')))
        m = self.lire('ES', 'metier.json')
        m['delais_procedure']['regles'] = [{'nom': 'Délai inventé', 'jours': 20}]
        self.assertTrue(any('un délai exige sa source officielle' in x for x in P.valider_metier(m, 'ES')))   # jamais de délai sans source
        m['delais_procedure']['regles'] = [{'nom': 'Délai inventé', 'jours': 20, 'source': 'http://exemple.example.test/', 'relecteur': 'Avocat fictif'}]
        self.assertTrue(any('un délai exige sa source officielle' in x for x in P.valider_metier(m, 'ES')))   # un relecteur ne remplace pas la source
        # 5.6.132 (décision du propriétaire) : la relecture par un avocat du pays n'est plus une condition ; la règle est affichée « à vérifier »
        regle = {'nom': 'Recurso de apelación', 'jours': 20, 'source': 'https://www.boe.es/buscar/act.php?id=BOE-A-2000-323'}
        m['delais_procedure']['regles'] = [regle]
        self.assertEqual(P.valider_metier(m, 'ES'), [])
        self.ecrire('ES', 'metier.json', m)
        reempreinter(self.racine / 'ES')
        html = P._detail_html(self.desk, '', 'ES')   # noqa: SLF001
        self.assertIn('Recurso de apelación', html)
        self.assertIn('href="%s"' % regle['source'], html)
        self.assertIn('non relu par un avocat du pays : à vérifier', html)

    def test_fonction_francaise_jamais_montree_hors_fr(self):
        m = self.lire('US', 'metier.json')
        m['fonctions']['masquees'].remove('carpa')
        m['fonctions']['montrees'] = ['carpa']
        self.assertIn('fonctions : une fonction propre au droit français ne peut être montrée hors du droit français', P.valider_metier(m, 'US'))
        m['fonctions']['montrees'] = ['fonction_inventee']
        self.assertTrue(any('fonction inconnue' in x for x in P.valider_metier(m, 'US')))

    def test_empreinte_fausse_ecarte_la_piece(self):
        chemin = self.racine / 'DE' / 'trames' / 'mandantenschreiben.txt'
        chemin.write_text(chemin.read_text(encoding='utf-8') + 'Zusatz.\n', encoding='utf-8')
        r = P.charger('DE')
        self.assertEqual(r['pieces']['trames/mandantenschreiben.txt']['etat'], 'ecartee')
        self.assertIn('empreinte différente', r['pieces']['trames/mandantenschreiben.txt']['message'])
        self.assertNotIn('pack:DE:mandantenschreiben', [t['id'] for t in P.trames(None, 'DE')])   # 5.6.122 : les autres trames (v2) restent servies

    def test_piece_sans_empreinte_ecartee_sauf_cj_livree(self):
        self.ecrire('ES', 'trames/nueva.txt', '# Nota\n{{texto}}\n')
        p = self.lire('ES', 'pack.json')
        p['trames']['trames/nueva.txt'] = {'titre': 'Nota', 'langue': 'es', 'nature': 'note_interne', 'statut_relecture': 'non relu'}
        self.ecrire('ES', 'pack.json', p)
        r = P.charger('ES')
        self.assertEqual(r['pieces']['trames/nueva.txt']['message'], P.ECARTS['empreinte_absente'])
        profil = self.lire('ES', 'profil.json')                                               # profil complet du lot CJ (schéma de cadrage56121)
        p = self.lire('ES', 'pack.json')
        p['empreintes'].pop('profil.json', None)                                              # pièce livrée dont l'empreinte n'est pas inscrite
        self.ecrire('ES', 'pack.json', p)
        self.ecrire('ES', 'profil.json', profil)
        r = P.charger('ES')
        self.assertEqual(r['pieces']['profil.json']['etat'], 'valide')                        # pièce du lot CJ livrée : servie, signalée
        self.assertTrue(r['pieces']['profil.json']['avertissements'])

    def test_trame_non_declaree_et_code_refuse(self):
        self.ecrire('US', 'trames/extra.txt', '# Extra\n{{x}}\n')
        reempreinter(self.racine / 'US')
        self.assertEqual(P.charger('US')['pieces']['trames/extra.txt']['message'], P.ECARTS['non_declaree'])
        for mauvais in ('# T\n{% for x in y %}\n', '# T\n<script>alert(1)</script>\n', '# T\n{{ __import__("os") }}\n', '# T\n[[si a]]\nsans fin\n', 'Sans titre\n'):
            self.assertTrue(P.valider_trame(mauvais), mauvais)
        self.assertEqual(P.valider_trame('# Titre\n[[si a]]\n{{b}}\n[[sinon]]\nautre\n[[fin]]\n'), [])

    def test_pack_json_invalide_ecarte_tout_et_relu_exige_relecteur(self):
        p = self.lire('DE', 'pack.json')
        p['relecture'] = {'statut': 'relu'}
        self.ecrire('DE', 'pack.json', p)
        r = P.charger('DE')
        self.assertFalse(r['valide'])
        self.assertIn('relecteur, date (AAAA-MM-JJ) et pièces relues obligatoires', r['erreurs'][0])
        self.assertTrue(all(x['etat'] == 'ecartee' for x in r['pieces'].values()))
        self.assertFalse(P.fonction_disponible(self.desk, 'delais_fr', code='DE'))
        p['relecture'] = {'statut': 'non relu', 'par': 'Me DURAND'}
        self.assertIn('relecture « non relu » : aucun relecteur ni date', P.valider_pack(p, 'DE'))
        p['relecture'] = {'statut': 'relu', 'par': 'Me MARTIN (relecteur fictif)', 'le': '2026-12-01', 'pieces': ['metier.json']}
        self.assertEqual(P.valider_pack(p, 'DE'), [])

    def test_json_borne_et_nombres_decimaux_refuses(self):
        val, err = P.valider_piece('metier.json', b'{"a": ' * 30 + b'1' + b'}' * 30, 'DE')
        self.assertIsNone(val)
        self.assertTrue(err)
        val, err = P.valider_piece('metier.json', b'\xff\xfe', 'DE')
        self.assertEqual(err, [P.ECARTS['illisible']])
        val, err = P.valider_piece('metier.json', b'x' * (P.MAX_FICHIER + 1), 'DE')
        self.assertEqual(err, [P.ECARTS['trop_long']])
        m = self.lire('DE', 'metier.json')
        m['taxes']['taux_standard'] = 19.0
        self.assertTrue(any('nombre décimal non admis' in x for x in P.valider_metier(m, 'DE')))

    def test_fichier_etranger_ignore_et_lien_refuse(self):
        self.ecrire('FR', 'outil.py', 'print(1)\n')
        r = P.charger('FR')
        self.assertIn(('outil.py', 'fichier inattendu ignoré'), r['ignores'])
        self.assertNotIn('outil.py', r['pieces'])
        cible = Path(self.tmp.name) / 'dehors.json'
        cible.write_text('{}', encoding='utf-8')
        try:
            (self.racine / 'FR' / 'metier-lien.json').symlink_to(cible)
            (self.racine / 'FR' / 'playbook.json').unlink()
            (self.racine / 'FR' / 'playbook.json').symlink_to(cible)
        except (OSError, NotImplementedError):
            self.skipTest('liens symboliques non disponibles sur ce poste')
        P._CACHE.clear()
        r = P.charger('FR')
        self.assertIn(('playbook.json', P.ECARTS['lien']), r['ignores'])
        self.assertEqual(r['pieces']['playbook.json']['etat'], 'absente')


# ================================================================================================ adaptation du cabinet
class Adaptation(Base):
    def test_adapter_retablir_versions_et_comparer(self):
        m = self.lire('DE', 'metier.json')
        m['a_fournir'] = m['a_fournir'] + ['Fristen des Landgerichts (Hinweis des Kabinetts, fiktiv)']
        texte = json.dumps(m, ensure_ascii=False)
        with self.assertRaisesRegex(Stop, 'role_insuffisant'):
            P.adapter(self.desk, AVOCAT, 'DE', 'metier.json', texte, 0)
        with self.assertRaisesRegex(Stop, 'piece_non_adaptable'):
            P.adapter(self.desk, ADMIN, 'DE', 'cadrage.json', '{}', 0)
        with self.assertRaises(Qualified) as ctx:
            P.adapter(self.desk, ADMIN, 'DE', 'metier.json', json.dumps(dict(m, fonctions={'masquees': [], 'montrees': ['carpa']})), 0)
        self.assertEqual(str(ctx.exception), 'piece_invalide')
        self.assertIn('droit français', ctx.exception.detail['precision'])
        out = P.adapter(self.desk, ADMIN, 'DE', 'metier.json', texte, 0, 'Note du cabinet')
        self.assertEqual(out['numero'], 1)
        self.assertIn('Fristen des Landgerichts (Hinweis des Kabinetts, fiktiv)', P.piece(self.desk, 'DE', 'metier.json')['a_fournir'])
        self.assertNotIn('Fristen des Landgerichts (Hinweis des Kabinetts, fiktiv)', P.piece(None, 'DE', 'metier.json')['a_fournir'])
        with self.assertRaisesRegex(Stop, 'version_perimee'):
            P.adapter(self.desk, ADMIN, 'DE', 'metier.json', texte, 0)
        st = P.etat(self.desk, 'DE')
        self.assertEqual(next(p for p in st['pieces'] if p['nom'] == 'metier.json')['etat'], 'adaptee')
        self.assertEqual(st['adaptees'], 1)
        cmp_ = P.comparer(self.desk, 'DE', 'metier.json')
        self.assertFalse(cmp_['identiques'])
        self.assertTrue(any('Landgerichts' in x for x in cmp_['lignes']))
        P.retablir(self.desk, ADMIN, 'DE', 'metier.json', 1)
        self.assertEqual(P.piece(self.desk, 'DE', 'metier.json'), P.piece(None, 'DE', 'metier.json'))
        vs = P.versions(self.desk, 'DE', 'metier.json')
        self.assertEqual([(v['numero'], v['nature']) for v in vs], [(1, 'adaptation'), (2, 'retablissement')])
        self.assertTrue(P.comparer(self.desk, 'DE', 'metier.json', 'origine', '1')['lignes'])
        with self.assertRaisesRegex(Stop, 'rien_a_retablir'):
            P.retablir(self.desk, ADMIN, 'DE', 'metier.json', 2)

    def test_trame_adaptee_servie(self):
        nom = 'trames/client-letter.txt'
        texte = (self.racine / 'US' / nom).read_text(encoding='utf-8').replace('Sincerely,', 'Very truly yours,')
        P.adapter(self.desk, ADMIN, 'US', nom, texte, 0)
        t = next(x for x in P.trames(self.desk, 'US') if x['id'] == 'pack:US:client-letter')
        self.assertIn('Very truly yours,', t['texte'])
        from agent import bibliotheque5639 as B
        paras = B.render(t, B.values_for(t, {'subject': 'ZORVAL v. MARTIN (fictitious)'}), B.flags_for(t, {}))
        self.assertIn('Re: ZORVAL v. MARTIN (fictitious)', B.plain_text(paras))
        self.assertIn('[TO BE COMPLETED: status]', B.plain_text(paras))

    def test_mise_a_jour_du_logiciel_n_ecrase_jamais_la_version_du_cabinet(self):
        m = self.lire('GB-EAW', 'metier.json')
        m['a_fournir'].append('Practice directions to check (firm note, fictitious)')
        P.adapter(self.desk, ADMIN, 'GB-EAW', 'metier.json', json.dumps(m, ensure_ascii=False), 0)
        neuf = self.lire('GB-EAW', 'metier.json')                       # « mise à jour du logiciel » : nouvelle origine livrée
        v = self.lire('GB-EAW', 'pack.json')['version'] + 1             # 5.6.122 : indépendant de la version livrée (v2 depuis CJ2)
        neuf['version'] = v
        neuf['taxes']['note'] = 'Taux normal (note revue, fictive).'
        self.ecrire('GB-EAW', 'metier.json', neuf)
        p = self.lire('GB-EAW', 'pack.json')
        p['version'] = v
        self.ecrire('GB-EAW', 'pack.json', p)
        reempreinter(self.racine / 'GB-EAW')
        P._CACHE.clear()
        st = next(x for x in P.etat(self.desk, 'GB-EAW')['pieces'] if x['nom'] == 'metier.json')
        self.assertEqual(st['etat'], 'mise_a_jour_proposee')
        servi = P.piece(self.desk, 'GB-EAW', 'metier.json')
        self.assertIn('Practice directions to check (firm note, fictitious)', servi['a_fournir'])   # jamais écrasée
        self.assertNotEqual(servi['taxes']['note'], 'Taux normal (note revue, fictive).')
        self.assertTrue(any('note revue' in x for x in P.comparer(self.desk, 'GB-EAW', 'metier.json')['lignes']))
        html = P.page_html(self.desk, '/p', {'code': 'GB-EAW', 'piece': 'metier.json'}, *ADMIN)
        self.assertIn('Mise à jour proposée', html)
        self.assertIn('Garder ma version', html)
        P.garder(self.desk, ADMIN, 'GB-EAW', 'metier.json', 1)
        self.assertEqual(next(x for x in P.etat(self.desk, 'GB-EAW')['pieces'] if x['nom'] == 'metier.json')['etat'], 'adaptee')
        with self.assertRaisesRegex(Stop, 'aucune_mise_a_jour'):
            P.garder(self.desk, ADMIN, 'GB-EAW', 'metier.json', 2)
        P.retablir(self.desk, ADMIN, 'GB-EAW', 'metier.json', 2)
        self.assertEqual(P.piece(self.desk, 'GB-EAW', 'metier.json')['taxes']['note'], 'Taux normal (note revue, fictive).')


# ================================================================================================ import signé
class ImportSigne(Base):
    def setUp(self):
        super().setUp()
        self.cle = CleEssai()
        self.sign = self.cle.signataires(self.tmp.name)

    def test_import_refuse_sans_signature_ou_avec_une_autre_cle(self):
        a = archive(self.racine / 'DE', lambda f: version_metier(f, 2))
        with self.assertRaisesRegex(Stop, 'signature_absente'):
            P.proposer_import(self.desk, ADMIN, a, b'', signataires=self.sign)
        with self.assertRaisesRegex(Stop, 'signature_invalide'):
            P.proposer_import(self.desk, ADMIN, a, CleEssai().signer(a), signataires=self.sign)
        with self.assertRaisesRegex(Stop, 'signature_invalide'):
            P.proposer_import(self.desk, ADMIN, a + b'x', self.cle.signer(a), signataires=self.sign)     # archive altérée après signature
        with self.assertRaisesRegex(Stop, 'role_insuffisant'):
            P.proposer_import(self.desk, AVOCAT, a, self.cle.signer(a), signataires=self.sign)
        self.assertEqual(P.imports(self.desk), [])

    def test_import_signe_propose_puis_accord_explicite_sans_ecraser_le_cabinet(self):
        m = self.lire('DE', 'metier.json')
        m['a_fournir'].append('Hinweis des Kabinetts (fiktiv)')
        P.adapter(self.desk, ADMIN, 'DE', 'metier.json', json.dumps(m, ensure_ascii=False), 0)
        v0 = P.origine(self.desk, 'DE')['version']                     # 5.6.122 : version livrée (v2 depuis CJ2)
        a = archive(self.racine / 'DE', lambda f: version_metier(f, v0 + 1, taux=True))
        out = P.proposer_import(self.desk, ADMIN, a, self.cle.signer(a), signataires=self.sign)
        self.assertEqual(out['version'], v0 + 1)
        self.assertTrue(any(r['piece'] == 'metier.json' and 'votre version reste en service' in r['message'] for r in out['resume']))
        self.assertEqual(P.origine(self.desk, 'DE')['version'], v0)                      # rien d'appliqué avant l'accord
        with self.assertRaisesRegex(Stop, 'accord_requis'):
            P.decider_import(self.desk, ADMIN, out['id'], True, confirme=False)
        with self.assertRaisesRegex(Stop, 'role_insuffisant'):
            P.decider_import(self.desk, AVOCAT, out['id'], True, confirme=True)
        P.decider_import(self.desk, ADMIN, out['id'], True, confirme=True)
        org = P.origine(self.desk, 'DE')
        self.assertEqual((org['version'], org['source']), (v0 + 1, 'importe'))
        self.assertIn('Hinweis des Kabinetts (fiktiv)', P.piece(self.desk, 'DE', 'metier.json')['a_fournir'])
        self.assertEqual(next(x for x in P.etat(self.desk, 'DE')['pieces'] if x['nom'] == 'metier.json')['etat'], 'mise_a_jour_proposee')
        with self.assertRaisesRegex(Stop, 'import_introuvable'):
            P.decider_import(self.desk, ADMIN, out['id'], True, confirme=True)
        with self.assertRaisesRegex(Stop, 'pack_pas_plus_recent'):
            P.proposer_import(self.desk, ADMIN, a, self.cle.signer(a), signataires=self.sign)

    def test_refus_d_import_et_archives_piegees(self):
        v0 = P.origine(self.desk, 'ES')['version']
        a = archive(self.racine / 'ES', lambda f: version_metier(f, v0 + 2))
        out = P.proposer_import(self.desk, ADMIN, a, self.cle.signer(a), signataires=self.sign)
        P.decider_import(self.desk, ADMIN, out['id'], False)
        self.assertEqual(P.origine(self.desk, 'ES')['version'], v0)
        for nom in ('../pack.json', 'trames/../../x.txt', '/abs.json', 'outil.py'):
            t = io.BytesIO()
            with zipfile.ZipFile(t, 'w') as z:
                z.writestr('pack.json', '{}')
                z.writestr(nom, 'x')
            with self.assertRaisesRegex(Stop, 'archive_invalide'):
                P.lire_archive(t.getvalue())
        with self.assertRaisesRegex(Stop, 'import_introuvable'):
            P.decider_import(self.desk, ADMIN, 'pki-inconnu', True, confirme=True)
        invalide = archive(self.racine / 'ES', lambda f: f.update({'pack.json': json.dumps(dict(json.loads(f['pack.json']), niveau='autre')).encode()}))
        with self.assertRaises(Qualified) as ctx:
            P.proposer_import(self.desk, ADMIN, invalide, self.cle.signer(invalide), signataires=self.sign)
        self.assertEqual(str(ctx.exception), 'pack_invalide')


    def test_catalogue_signe_faux_catalogue_local(self):
        v0 = P.origine(self.desk, 'US')['version']
        a = archive(self.racine / 'US', lambda f: version_metier(f, v0 + 1))
        cat = json.dumps({'format': 'axiorhub-packs-1', 'revision': 3, 'packs': [{'code': 'US', 'version': v0 + 1, 'fichier': 'US-2.zip', 'empreinte': P._sha(a)}]}).encode()
        servis = {P.CATALOGUE_URL: cat, P.CATALOGUE_URL + '.sig': self.cle.signer(cat), P.CATALOGUE_BASE + 'US-2.zip': a,
                  P.CATALOGUE_BASE + 'US-2.zip.sig': self.cle.signer(a)}
        demandes = []

        def telecharger(url):
            demandes.append(url)
            return servis.get(url)
        with patch.object(P, '_local_strict', return_value=False), patch('agent.data_policy5689.exiger', return_value={'allowed': True}), \
                patch('agent.openwebui_qualif56121._inscrire_prestataire'):
            out = P.rechercher_catalogue(self.desk, ADMIN, telecharger, self.sign)
            self.assertEqual([(o['code'], o['version']) for o in out['offres']], [('US', v0 + 1)])
            prop = P.recuperer_du_catalogue(self.desk, ADMIN, 'US', telecharger, self.sign)
            self.assertEqual(P.imports(self.desk, 'propose')[0]['source'], 'catalogue')
            self.assertEqual(P.origine(self.desk, 'US')['version'], v0)                  # proposé seulement
            P.decider_import(self.desk, ADMIN, prop['id'], True, confirme=True)
            self.assertEqual(P.origine(self.desk, 'US')['version'], v0 + 1)
            servis[P.CATALOGUE_BASE + 'US-2.zip'] = a + b'altere'
            with self.assertRaisesRegex(Stop, 'empreinte_archive_fausse'):
                P.recuperer_du_catalogue(self.desk, ADMIN, 'US', telecharger, self.sign)
            servis[P.CATALOGUE_URL + '.sig'] = b''
            with self.assertRaisesRegex(Stop, 'catalogue_non_signe'):
                P.rechercher_catalogue(self.desk, ADMIN, telecharger, self.sign)
            servis[P.CATALOGUE_URL + '.sig'] = CleEssai().signer(cat)
            with self.assertRaisesRegex(Stop, 'catalogue_signature_invalide'):
                P.rechercher_catalogue(self.desk, ADMIN, telecharger, self.sign)
        self.assertTrue(all(u.startswith('https://github.com/') for u in demandes))
        with patch.object(P, '_local_strict', return_value=True):
            n = len(demandes)
            with self.assertRaisesRegex(Stop, 'mode_local_strict'):
                P.rechercher_catalogue(self.desk, ADMIN, telecharger, self.sign)
            self.assertEqual(len(demandes), n)                                           # mode local strict : aucune tentative


# ================================================================================================ fonctions masquées, fériés
class Fonctions(Base):
    def test_fonctions_selon_le_droit_retenu(self):
        for fid in ('rpva_ebarreau', 'acte_avocat_electronique', 'controles_siren_tva', 'modeles_metier_fr', 'delais_fr', 'carpa', 'formulaires'):
            self.assertTrue(P.fonction_disponible(self.desk, fid))                       # cabinet de droit français (défaut)
            for code in ('DE', 'ES', 'GB-EAW', 'UK-EAW', 'US', 'CA-QC'):
                self.assertFalse(P.fonction_disponible(self.desk, fid, code=code), (fid, code))
        self.assertTrue(P.fonction_disponible(self.desk, 'fideicommis', code='CA-QC'))
        self.assertFalse(P.fonction_disponible(self.desk, 'fideicommis'))
        with patch.object(J, 'droit', return_value='UK-EAW'):
            self.assertFalse(P.fonction_disponible(self.desk, 'rpva_ebarreau', 'DOS-001'))
            self.assertEqual(P.droit_retenu(self.desk, 'DOS-001'), 'GB-EAW')
        self.assertTrue(P.fonction_disponible(self.desk, 'masquer_piece', code='DE'))

    def test_adaptation_du_cabinet_peut_montrer_une_fonction_neutre(self):
        m = self.lire('DE', 'metier.json')
        m['fonctions']['masquees'].remove('missions_complexes')
        P.adapter(self.desk, ADMIN, 'DE', 'metier.json', json.dumps(m, ensure_ascii=False), 0)
        self.assertTrue(P.fonction_disponible(self.desk, 'missions_complexes', code='DE'))
        self.assertFalse(P.fonction_disponible(self.desk, 'formulaires', code='DE'))

    def test_toutes_les_fonctions_suit_le_pack_du_cabinet(self):
        from agent import fonctions5631 as F, shell501
        shell501.set_context(self.f.c)
        self.addCleanup(shell501.set_context, None)
        ids = {r['id'] for r in F.entries(self.f.c, 'administrateur', 'fr')}
        self.assertTrue({'formulaires', 'cessions', 'corporate', 'missions_complexes', 'prescriptions'} <= ids)
        with patch.object(J, 'droit', return_value='DE'):
            ids = {r['id'] for r in F.entries(self.f.c, 'administrateur', 'fr')}
            self.assertFalse({'formulaires', 'cessions', 'corporate', 'missions_complexes', 'prescriptions'} & ids)
            self.assertIn('dossiers', ids)
            self.assertFalse(F.visible('avocat', '/formulaires', 'formulaires'))
        with patch.object(J, 'droit', return_value='CA-QC'):
            ids = {r['id'] for r in F.entries(self.f.c, 'administrateur', 'fr')}
            self.assertFalse({'formulaires', 'cessions', 'corporate'} & ids)
            self.assertIn('missions_complexes', ids)
        shell501.set_context(None)
        self.assertTrue(F.visible('administrateur', '/formulaires', 'formulaires'))     # hors requête : rien n'est masqué

    def test_jours_feries_selon_les_sources(self):
        gb = [j['observe'] for j in P.feries('GB-EAW', 2027)]
        self.assertEqual(gb[-2:], ['2027-12-27', '2027-12-28'])                          # GOV.UK : jours de remplacement
        us = {j['nom']: j['observe'] for j in P.feries('US', 2026)}
        self.assertEqual(us['Independence Day'], '2026-07-03')                           # OPM : samedi → vendredi
        es = {j['nom']: j for j in P.feries('ES', 2027)}
        self.assertTrue(es['Asunción de la Virgen']['a_verifier'])                       # dimanche : selon la communauté autonome
        self.assertEqual(es['Viernes Santo']['date'], '2027-03-26')
        de = [j['date'] for j in P.feries('DE', 2027)]
        self.assertIn('2027-05-06', de)                                                  # Christi Himmelfahrt
        from agent.deadlines450 import holidays
        self.assertEqual([j['date'] for j in P.feries('FR', 2027)], sorted(d.isoformat() for d in holidays(2027)))
        from agent.delais_qc56120 import feries as feries_qc
        self.assertEqual(len(P.feries('CA-QC', 2027)), len(feries_qc(2027)))
        self.assertEqual(P.feries('XX', 2027), [])

    def test_banc_d_essai(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location('banc_packs', Path(fixtures.__file__).resolve().parent.parent / 'scripts' / 'banc-packs.py')
        banc = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(banc)
        sortie = io.StringIO()
        with contextlib.redirect_stdout(sortie):
            self.assertEqual(banc.main(['--racine', str(self.racine)]), 0, sortie.getvalue())
        self.assertIn('Banc des packs de droit réussi', sortie.getvalue())
        m = self.lire('US', 'metier.json')
        m['fonctions']['masquees'].remove('carpa')
        m['registres'][0]['source'] = 'https://annuaire.example.test/'
        self.ecrire('US', 'metier.json', m)
        reempreinter(self.racine / 'US')
        P._CACHE.clear()
        sortie = io.StringIO()
        with contextlib.redirect_stdout(sortie):
            self.assertEqual(banc.main(['--racine', str(self.racine)]), 1)
        texte = sortie.getvalue()
        self.assertIn('fonctions françaises masquées hors FR (manquent : carpa)', texte)
        self.assertIn('source non reconnue comme officielle : https://annuaire.example.test/', texte)


# ================================================================================================ page et API
class PageEtApi(Base):
    def appel(self, route, data=None, role='administrateur', args=None):
        from agent import web440
        corps = json.dumps(data or {}).encode()
        methode = 'GET' if data is None else 'POST'
        env = {'HTTP_X_AXIORHUB_USER': 'cabinet' if role == 'administrateur' else 'avocat.durand', 'HTTP_X_AXIORHUB_ROLE': role, 'HTTP_ORIGIN': ORIGINE,
               'HTTP_X_CSRF_TOKEN': JETON, 'CONTENT_TYPE': 'application/json', 'CONTENT_LENGTH': str(len(corps)), 'wsgi.input': io.BytesIO(corps),
               'REQUEST_METHOD': methode}
        out = P.api(env, self.desk, {'origin': ORIGINE, 'csrf': JETON}, '/p', P.PREFIXE + route, args or {}, methode)
        return out['status'][:3], json.loads(out['body']), out

    def test_page_liste_detail_piece(self):
        html = P.page_html(self.desk, '/p', {}, *ADMIN)
        for code in P.CODES:
            self.assertIn('data-pk121-code="%s"' % code, html)
        for present in ('Packs de droit', 'Non relu', 'Cadrage seulement : assistance générale, aucun module vérifié pour ce droit', 'Importer un pack signé',
                        'Chercher dans le catalogue signé', 'Aucun import en attente.'):
            self.assertIn(present, html)
        html = P.page_html(self.desk, '/p', {'code': 'US'}, *ADMIN)
        self.assertIn('à fournir par un relecteur du pays', html)
        self.assertIn('trames/internal-memo.txt', html)
        html = P.page_html(self.desk, '/p', {'code': 'DE', 'piece': 'metier.json'}, *ADMIN)
        self.assertIn('Enregistrer la version du cabinet', html)
        self.assertIn('Umsatzsteuer', html)
        with self.assertRaisesRegex(Stop, 'role_insuffisant'):
            P.page_html(self.desk, '/p', {}, *AVOCAT)
        self.assertIn('/packs-de-droit', P.lien_html('/p'))

    def test_api_administrateur_seulement_et_csrf(self):
        st, d, out = self.appel('liste')
        self.assertEqual(st, '200')
        self.assertEqual({p['code'] for p in d['packs']}, set(P.CODES))
        self.assertIn(('Cache-Control', 'private, no-store'), out['headers'])
        st, d, _ = self.appel('liste', role='avocat')
        self.assertEqual((st, d['error']), ('403', 'role_insuffisant'))
        self.assertFalse(P.allowed('avocat', 'POST', P.PREFIXE + 'adapter'))
        m = self.lire('ES', 'metier.json')
        st, d, _ = self.appel('adapter', {'code': 'ES', 'nom': 'metier.json', 'numero': 0, 'contenu': json.dumps(m, ensure_ascii=False)})
        self.assertEqual(st, '200', d)
        st, d, _ = self.appel('adapter', {'code': 'ES', 'nom': 'metier.json', 'numero': 0, 'contenu': '{"schema": 1}'})
        self.assertEqual((st, d['error']), ('409', 'version_perimee'))
        st, d, _ = self.appel('adapter', {'code': 'ES', 'nom': 'metier.json', 'numero': 1, 'contenu': '{"schema": 1}'})
        self.assertEqual((st, d['error']), ('422', 'piece_invalide'))
        self.assertIn('precision', d)
        st, d, _ = self.appel('importer', {'archive': 'pas du base64 !', 'signature': ''})
        self.assertEqual((st, d['error']), ('422', 'archive_invalide'))
        st, d, _ = self.appel('feries', args={'code': 'GB-EAW', 'annee': '2026'})
        self.assertIn('2026-12-28', [j['observe'] for j in d['feries']])
        from agent import web440
        env = {'HTTP_X_AXIORHUB_USER': 'cabinet', 'HTTP_X_AXIORHUB_ROLE': 'administrateur', 'HTTP_ORIGIN': 'https://autre.example.test',
               'HTTP_X_CSRF_TOKEN': 'faux', 'CONTENT_TYPE': 'application/json', 'CONTENT_LENGTH': '2', 'wsgi.input': io.BytesIO(b'{}')}
        out = P.api(env, self.desk, {'origin': ORIGINE, 'csrf': JETON}, '/p', P.PREFIXE + 'retablir', {}, 'POST')
        self.assertEqual(out['status'][:3], '403')
        self.assertTrue(web440)

    def test_export_declare_les_tables(self):
        from agent import export5688
        P.ensure_schema(self.desk)
        tables = {t[2] for t in export5688.tables_exportees()}
        self.assertTrue({'packs56121_adaptations', 'packs56121_imports'} <= tables)


# ================================================================================================ correction signalée par le lot QC
class RelancesAutreDroit(unittest.TestCase):
    """``facturation56121`` : un dossier d'un droit sans module vérifié ne reçoit ni la procédure québécoise ni la française."""

    def setUp(self):
        import test_v56121_facturation as TFA
        self.TFA = TFA
        self.base = TFA.Base(methodName='temps')
        self.base.setUp()
        self.addCleanup(self.base.doCleanups)

    def test_relance_neutre_pour_un_droit_sans_module(self):
        FA, desk = self.TFA.FA, self.base.desk
        d = self.base.facture_emise()
        doc = desk.db.execute('SELECT * FROM b53_documents WHERE id=?', (d['id'],)).fetchone()
        for code in ('DE', 'ES', 'UK-EAW', 'US'):
            with patch.object(J, 'droit', return_value=code):
                m = FA.mentions_retard(desk, self.TFA.MID)
                self.assertEqual(m['droit'], code)
                self.assertFalse(m['indemnite_40'])
                self.assertTrue(all('déontologie' not in x and 'Québec' not in x for x in m['mentions'] + m['notes']))
                self.assertIn('sans module vérifié', m['notes'][0])
                for n in (1, 2, 3):
                    s, b, notes = FA.texte_relance(desk, n, doc, '900,00', self.TFA.jour(-20).isoformat(), 'Le cabinet (fictif)', True)
                    for absent in ('syndic', 'Barreau du Québec', '45 jours', 'bâtonnier', 'décret n° 91-1197', 'code de commerce', '40 €'):
                        self.assertNotIn(absent, b, (code, n))
                self.assertIn('Dernière relance', s)
                self.assertTrue(any('sans module vérifié' in x for x in notes))
                out = FA.proposer_action_recouvrement(desk, self.TFA.AVOCAT, {'document': d['id']})
                self.assertIn('aucune procédure n’est proposée', out['message'])
        with patch.object(J, 'droit', return_value='CA-QC'):
            self.assertIn('syndic du Barreau du Québec', FA.texte_relance(desk, 3, doc, '900,00 $', self.TFA.jour(-5).isoformat(), 'Le cabinet', True)[1])


if __name__ == '__main__':
    unittest.main()
