"""5.6.118 (lot N1) : la voix suit l'avatar et la langue de l'interface.

Défaut signalé par l'avocat : un avatar homme parlait avec une voix de jeune fille. Ici : catalogue complet, choix par langue et par genre,
jamais une voix de l'autre genre quand une voix du bon genre existe, et un remplacement toujours dit à l'écran.
Données fictives ; aucun moteur réel (présence d'eSpeak simulée) ; aucun réseau.
"""
import unittest
from unittest.mock import patch

from agent import assistant567, avatars56117 as AV, voix_avatar56118 as VA
from agent.common import Stop


class Bureau:
    def __init__(self, speech=None):
        self.c = {'speech568': dict(speech or {})}


def profil(avatar='portrait_01', **autres):
    return {**assistant567.DEFAULTS, 'avatar': avatar, **autres}


def plan(avatar='portrait_01', langue='fr', speech=None, espeak=False, **autres):
    with patch.object(VA, '_espeak_present', return_value=espeak):
        return VA.plan(Bureau(speech), 'avocate@example.test', langue, profil(avatar, **autres))


class Catalogue(unittest.TestCase):
    def test_chaque_avatar_livre_a_un_type_de_voix(self):
        self.assertEqual(set(AV.LIVRES) - set(AV.VOIX), set())
        self.assertTrue(set(AV.VOIX.values()) <= set(VA.GENRES))
        self.assertEqual({AV.VOIX[k] for k in ('robot_01', 'robot_02')}, {'neutre'})      # décision 10 : robots en voix claire


class ChoixDeLaVoix(unittest.TestCase):
    def test_avatar_homme_jamais_brindille_quand_une_voix_d_homme_existe(self):
        p = plan('portrait_01', espeak=True)
        self.assertEqual((p['moteur'], p['provider'], p['voice'], p['genre']), ('serveur', 'espeak', 'fr+m3', 'homme'))
        self.assertIn('eSpeak', p['note'])

    def test_avatar_homme_sans_aucune_voix_d_homme_le_dit(self):
        p = plan('portrait_02', espeak=False)
        self.assertEqual(p['provider'], 'brindille')
        self.assertIn('Aucune voix d’homme', p['note'])
        self.assertIn('Paramètres › Voix', p['note'])

    def test_avatar_femme_et_robot_en_francais_brindille_sans_note(self):
        for avatar in ('portrait_05', 'robot_01', 'robot_02', 'animation_03'):
            p = plan(avatar, espeak=True)
            self.assertEqual((p['moteur'], p['provider'], p['note']), ('navigateur', 'brindille', ''), avatar)

    def test_anglais_et_espagnol_voix_kokoro_du_bon_genre(self):
        p = plan('portrait_03', 'en', speech={'fallback_provider': 'kokoro'})
        self.assertEqual((p['provider'], p['voice']), ('kokoro', 'am_michael'))
        p = plan('portrait_06', 'es', speech={'fallback_provider': 'kokoro'})
        self.assertEqual((p['provider'], p['voice']), ('kokoro', 'ef_dora'))

    def test_jamais_la_voix_de_l_autre_genre(self):
        p = plan('portrait_04', 'fr', speech={'provider': 'kokoro'}, espeak=False)     # Kokoro n'a qu'une voix française, féminine
        self.assertNotEqual(p['voice'], 'ff_siwis')
        self.assertIn('Aucune voix d’homme', p['note'])
        p = plan('portrait_04', 'de', speech={'provider': 'kokoro'}, espeak=True)      # pas d'allemand chez Kokoro : eSpeak, voix d'homme
        self.assertEqual((p['provider'], p['voice']), ('espeak', 'de+m3'))

    def test_choix_force_et_mon_image(self):
        self.assertEqual(plan('portrait_01', voix_genre='femme')['provider'], 'brindille')
        self.assertEqual(plan(AV.MON_IMAGE, avatar_voix='homme', espeak=True)['voice'], 'fr+m3')
        self.assertEqual(plan(AV.MON_IMAGE)['genre'], 'neutre')

    def test_voix_imposee_par_le_cabinet_respectee(self):
        p = plan('portrait_01', speech={'provider': 'elevenlabs', 'voice': 'voixEssai01'})
        self.assertEqual((p['provider'], p['voice']), ('elevenlabs', 'voixEssai01'))

    def test_identifiant_espeak_en_liste_fermee(self):
        self.assertEqual(VA.voix_espeak({'voice': 'fr+m3'}), 'fr+m3')
        for faux in ('fr; rm', '--help', 'xx+m3', ''):
            self.assertEqual(VA.voix_espeak({'voice': faux}), 'fr')


class Profil(unittest.TestCase):
    def test_reglages_valides_et_refuses(self):
        import test_agent as fixtures
        from agent.desk import Desk
        f = fixtures.EngineTests(methodName='test_observation_has_no_mail_write')
        f.setUp()
        self.addCleanup(f.doCleanups)
        d = Desk(f.c)
        self.addCleanup(d.db.close)
        out = assistant567.save_profile(d, {'voix_genre': 'homme', 'avatar_voix': 'femme', 'voix_robot': True}, 'avocate@example.test')
        self.assertEqual((out['voix_genre'], out['avatar_voix'], out['voix_robot']), ('homme', 'femme', True))
        for faux in ({'voix_genre': 'enfant'}, {'avatar_voix': 'x'}, {'voix_robot': 'oui'}):
            with self.assertRaises(Stop):
                assistant567.save_profile(d, faux, 'avocate@example.test')
        self.assertEqual(assistant567.profile(d, 'autre@example.test')['voix_genre'], 'auto')   # préférence personnelle, jamais héritée



# ================================================================================================ N2 : voix Piper à la demande
import hashlib  # noqa: E402
import io  # noqa: E402
import re  # noqa: E402

from agent import piper56118 as PI  # noqa: E402


class Bureau2(unittest.TestCase):
    def setUp(self):
        import test_agent as fixtures
        from agent.desk import Desk
        self.f = fixtures.EngineTests(methodName='test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.d = Desk(self.f.c)
        self.addCleanup(self.d.db.close)


class FausseReponse(io.BytesIO):
    def __init__(self, data, url):
        super().__init__(data)
        self.url = url

    def geturl(self):
        return self.url

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


class CatalogueN2(unittest.TestCase):
    def test_huit_voix_homme_et_femme_dans_les_quatre_langues_figees(self):
        self.assertEqual({(v['langue'], v['genre']) for v in PI.CATALOGUE.values()}, {(l, g) for l in ('fr', 'en', 'es', 'de') for g in ('homme', 'femme')})
        self.assertRegex(PI.REVISION, r'^[0-9a-f]{40}$')
        for cle, v in PI.CATALOGUE.items():
            self.assertEqual(cle, '%s-%s' % (v['langue'], v['genre']))
            for k in ('sha_onnx', 'sha_json', 'sha_carte'):
                self.assertRegex(v[k], r'^[0-9a-f]{64}$', (cle, k))
            self.assertTrue(v['licence'] and v['credits'])
            self.assertNotRegex(v['dossier'], r'(lessac|ryan|amy|gilles|tom)/')      # voix non commerciales ou non documentées exclues
        self.assertTrue(PI.DEPOT.startswith('https://huggingface.co/rhasspy/piper-voices/resolve/' + PI.REVISION + '/'))


class InstallationN2(Bureau2):
    def faux_catalogue(self, contenu=b'voix-fictive'):
        fichiers = {'m.onnx': contenu, 'm.onnx.json': b'{}', 'MODEL_CARD': b'# carte fictive'}
        entree = dict(PI.CATALOGUE['fr-homme'], modele='m', taille=len(contenu), sha_onnx=hashlib.sha256(contenu).hexdigest(),
                      sha_json=hashlib.sha256(b'{}').hexdigest(), sha_carte=hashlib.sha256(b'# carte fictive').hexdigest())
        return entree, fichiers

    def servir(self, fichiers, hote='https://huggingface.co/'):
        appels = []

        def urlopen(req, timeout=None):
            nom = req.full_url.rsplit('/', 1)[-1]
            appels.append(req.full_url)
            return FausseReponse(fichiers[nom], hote + 'x/' + nom)
        return urlopen, appels

    def test_reserve_a_l_administrateur_puis_travail_en_file_et_installation_controlee(self):
        entree, fichiers = self.faux_catalogue()
        with patch.dict(PI.CATALOGUE, {'fr-homme': entree}):
            with self.assertRaises(Stop):
                PI.demander(self.d, 'avocate@example.test', 'avocat', ['fr-homme'])
            out = PI.demander(self.d, 'cabinet', 'administrateur', ['fr-homme', 'xx-inconnue'])
            self.assertIn('mis en file', out['message'])
            with self.assertRaises(Stop):                                   # une seule installation à la fois
                PI.demander(self.d, 'cabinet', 'administrateur', ['fr-homme'])
            urlopen, appels = self.servir(fichiers)
            sorties = []
            with patch('urllib.request.urlopen', urlopen), patch('agent.passerelle5689.presenter', lambda *a, **k: sorties.append(a)):
                PI.job(self.d, {'cles': ['fr-homme']})
            self.assertEqual(len(sorties), 3)                               # chaque fichier présenté à la passerelle des sorties
            self.assertTrue(all(PI.REVISION in u for u in appels))
            self.assertTrue(PI.installee(self.d, 'fr-homme'))
            with patch.object(PI, 'moteur_present', return_value=True):
                self.assertEqual(PI.voix_installee(self.d, 'fr', 'homme'), 'fr-homme')
                with patch.object(VA, '_espeak_present', return_value=False):
                    p = VA.plan(self.d, 'avocate@example.test', 'fr', profil('portrait_01'))
                self.assertEqual((p['provider'], p['voice'], p['note']), ('piper', 'fr-homme', ''))   # plus aucune note : vraie voix d'homme
            with patch.object(PI, 'moteur_present', return_value=False):
                self.assertIsNone(PI.voix_installee(self.d, 'fr', 'homme'))
            with self.assertRaises(Stop):
                PI.retirer(self.d, 'avocate@example.test', 'avocat', 'fr-homme')
            PI.retirer(self.d, 'cabinet', 'administrateur', 'fr-homme')
            self.assertFalse(PI.installee(self.d, 'fr-homme'))

    def test_empreinte_fausse_ou_redirection_hors_du_depot_rien_d_installe(self):
        entree, fichiers = self.faux_catalogue()
        with patch.dict(PI.CATALOGUE, {'fr-homme': entree}), patch('agent.passerelle5689.presenter', lambda *a, **k: None):
            urlopen, _ = self.servir(dict(fichiers, **{'m.onnx': b'voix-alteree!'}))
            with patch('urllib.request.urlopen', urlopen), self.assertRaises(Stop):
                PI.job(self.d, {'cles': ['fr-homme']})
            self.assertFalse(PI.installee(self.d, 'fr-homme'))
            self.assertFalse(list((PI.racine(self.d) / 'fr-homme').glob('*.part')))
            urlopen, _ = self.servir(fichiers, hote='https://zorval.example.test/')
            with patch('urllib.request.urlopen', urlopen), self.assertRaises(Stop) as ex:
                PI.job(self.d, {'cles': ['fr-homme']})
            self.assertEqual(str(ex.exception), 'redirection_refusee')
            self.assertFalse(PI.installee(self.d, 'fr-homme'))
            self.assertEqual((self.d.settings('voix56118:travail', None) or {}).get('etat'), 'echec')

    def test_synthese_sans_moteur_ou_sans_voix_le_dit(self):
        with patch.object(PI, 'moteur_present', return_value=False), self.assertRaises(Stop) as ex:
            PI.synthetiser(self.d, 'Bonjour', 'fr-homme')
        self.assertEqual(str(ex.exception), 'moteur_piper_absent')
        with patch.object(PI, 'moteur_present', return_value=True), self.assertRaises(Stop) as ex:
            PI.synthetiser(self.d, 'Bonjour', 'fr-homme')
        self.assertEqual(str(ex.exception), 'voix_non_installee')

    def test_page_voix_administrateur_et_avocat(self):
        from agent import voix_web5694 as VW
        admin = VW.voix_naturelles_html(self.d, 'administrateur')
        self.assertIn('Installer les 8 voix manquantes', admin)
        self.assertIn('m5689/voix/piper/installer', admin)
        self.assertIn('CC BY-SA 4.0', admin)
        avocat = VW.voix_naturelles_html(self.d, 'avocat')
        self.assertNotIn('m5689/voix/piper/', avocat)
        self.assertFalse(VW.allowed('avocat', 'voix/piper/installer'))
        self.assertTrue(VW.allowed('administrateur', 'voix/piper/installer'))
        from agent import standalone_auth
        self.assertTrue(any(x.startswith('m5689/voix/piper/') for x in standalone_auth.ADMIN_API))
        genre = VW.voix_genre_html({'voix_genre': 'homme'})
        self.assertRegex(genre, r'<option value="homme" selected>')
        self.assertIn('name="voix_robot"', genre)

    def test_travail_declare_et_libelle(self):
        from agent import desk as D, web
        self.assertIn(PI.JOB, D.JOBS)
        self.assertIn(PI.JOB, D.USER_JOBS)
        self.assertIn(PI.JOB, web.JOB_LABELS)


if __name__ == '__main__':
    unittest.main()
