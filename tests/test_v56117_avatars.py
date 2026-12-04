"""5.6.117 (lot E) : avatars de la conversation vocale — galerie (deux portraits dessinés d'origine, quatorze images livrées), prénom de
l'avatar (modifiable, donné au modèle de la conversation vocale, interpellation) et « Mon image ».

Données fictives, aucun réseau. Ce que ces essais ne prouvent pas : le rendu des visages et l'animation dans un navigateur (parcours P117e
sous Edge, captures relues à l'œil) ; la qualité esthétique relève d'un regard humain.
"""
import base64
import hashlib
import io
import json
from pathlib import Path
import re
import shutil
import struct
import subprocess
import unittest
import unittest.mock
import zlib

from agent import assistant567, avatar5696, avatars56117, export5688, shell501, voix5694, voix_web5694
from agent.common import Stop
import test_v5694_voix as socle

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / 'agent' / 'static'
COMPTE = 'claire@example.test'
AUTRE = 'camille@example.test'


def png(largeur=64, hauteur=64):
    """PNG fictif valide (aplat gris), fabriqué ici."""
    def morceau(nom, donnees):
        return struct.pack('>I', len(donnees)) + nom + donnees + struct.pack('>I', zlib.crc32(nom + donnees) & 0xFFFFFFFF)
    lignes = b''.join(b'\x00' + b'\x80\x80\x80' * largeur for _ in range(hauteur))
    return (b'\x89PNG\r\n\x1a\n' + morceau(b'IHDR', struct.pack('>IIBBBBB', largeur, hauteur, 8, 2, 0, 0, 0))
            + morceau(b'IDAT', zlib.compress(lignes)) + morceau(b'IEND', b''))


def jpeg(largeur=120, hauteur=90):
    """En-tête JPEG fictif (SOI, APP0, SOF0, EOI) : assez pour la lecture des dimensions."""
    app0 = b'\xff\xe0' + struct.pack('>H', 16) + b'JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00'
    sof = b'\xff\xc0' + struct.pack('>HBHHB', 11, 8, hauteur, largeur, 1) + b'\x01\x11\x00'
    return b'\xff\xd8' + app0 + sof + b'\xff\xd9'


def b64(octets):
    return base64.b64encode(octets).decode('ascii')


class Requetes:
    """Appels directs du domaine ``m5689/voix`` avec un compte donné (le compte vient des en-têtes, jamais du corps)."""
    AUTH = {'origin': 'https://cabinet.example.test', 'csrf': 'jeton-fictif'}

    def appel(self, compte, route, methode='POST', corps=None, role='avocat', csrf='jeton-fictif', longueur=None):
        donnees = json.dumps(corps or {}).encode()
        env = {'HTTP_X_AXIORHUB_USER': compte, 'HTTP_X_AXIORHUB_ROLE': role, 'HTTP_ORIGIN': 'https://cabinet.example.test', 'HTTP_X_CSRF_TOKEN': csrf,
               'CONTENT_TYPE': 'application/json', 'CONTENT_LENGTH': str(len(donnees) if longueur is None else longueur), 'wsgi.input': io.BytesIO(donnees)}
        return voix_web5694.api(env, self.desk, self.AUTH, '/p', 'm5689/' + route, {}, methode)

    def deposer(self, compte, octets, version=0, cle='cle-essai-0001'):
        return self.appel(compte, 'voix/avatar/image', corps={'cle': cle, 'version': version, 'donnees': b64(octets)})


# ================================================================ catalogue et scripts
class Catalogue(unittest.TestCase):
    def test_images_livrees_et_les_deux_portraits_d_origine_gardes(self):
        self.assertEqual(voix5694.PORTRAITS[:2], ('portrait_a', 'portrait_b'))
        self.assertEqual((len(avatars56117.PORTRAITS_IMAGES), len(avatars56117.ANIMATION), len(avatars56117.ROBOTS)), (9, 3, 2))
        self.assertEqual(len(voix5694.PORTRAITS), 16)
        self.assertEqual(assistant567.AVATARS, ('icone', 'aucun') + voix5694.PORTRAITS + ('mon_image',))
        self.assertFalse(set(avatars56117.RETIRES) & set(assistant567.AVATARS))

    def test_fichiers_webp_sans_metadonnees_empreintes_et_poids(self):
        dossier = STATIC / 'avatars117'
        noms = sorted(p.name for p in dossier.iterdir() if p.suffix == '.webp')
        self.assertEqual(sorted(p.name for p in dossier.iterdir() if p.suffix != '.webp'), ['reperes.json', 'variantes', 'variantes.json'])
        attendus = sorted(f + s for f in avatars56117.IMAGES.values() for s in ('.webp', '-160.webp'))
        self.assertEqual(noms, attendus)
        self.assertEqual(sorted(avatars56117.EMPREINTES), attendus)
        total = 0
        for nom in noms:
            octets = (dossier / nom).read_bytes()
            total += len(octets)
            self.assertEqual(hashlib.sha256(octets).hexdigest(), avatars56117.EMPREINTES[nom], nom)
            self.assertEqual((octets[:4], octets[8:12]), (b'RIFF', b'WEBP'), nom)
            for morceau in (b'EXIF', b'ICCP', b'XMP '):                     # aucune métadonnée dans le conteneur WebP
                self.assertNotIn(morceau, octets[:64] + octets[-4096:], (nom, morceau))
        self.assertLess(total, 1024 * 1024, total)
        self.assertEqual(voix5694.fichiers_presents(), [])
        from agent.web440 import STATIC as declares
        for nom in noms:
            self.assertEqual(declares.get('/static/avatars117/' + nom), 'image/webp')
        self.assertIn('image/webp', voix5694.BINAIRES)
        self.assertNotIn('/static/v56117-avatars.js', declares)                 # dessins SVG du premier passage retirés
        self.assertFalse((STATIC / 'v56117-avatars.js').exists())
        notices = (ROOT / 'THIRD_PARTY_NOTICES.md').read_text(encoding='utf-8')
        self.assertIn('Portraits des avatars : images générées par IA pour l\'auteur du projet, diffusées avec AxiorHub sous la même licence.', notices)
        self.assertIn('*.webp binary', (ROOT / '.gitattributes').read_text(encoding='utf-8'))

    def test_memes_cles_libelles_et_prenoms_dans_le_script(self):
        entree = (STATIC / 'v5696-avatar.js').read_text(encoding='utf-8')
        for cle, libelle, prenom in avatars56117.ORIGINE + avatars56117.PORTRAITS_IMAGES + avatars56117.ANIMATION + avatars56117.ROBOTS:
            self.assertIn("['%s', '%s', '%s']" % (cle, libelle, prenom), entree)
        self.assertIn("prenom: 'Assistant'", entree)
        self.assertEqual(avatars56117.PRENOMS['mon_image'], 'Assistant')
        self.assertEqual(len(set(avatars56117.PRENOMS.values())), len(avatars56117.PRENOMS))   # un prénom distinct par avatar

    def test_aucun_media_externe_ni_nom_d_origine(self):
        for nom in ('v5696-avatar.js', 'v56117-avatars.css'):
            texte = (STATIC / nom).read_text(encoding='utf-8')
            self.assertEqual(re.findall(r'https?://(?!www\.w3\.org/2000/svg)|data:|\.png|\.jpe?g|<img|base64,|fetch\(|XMLHttpRequest|WebSocket|getUserMedia|'
                                        r'MediaRecorder|innerHTML|outerHTML|insertAdjacentHTML|eval\(', texte), [], nom)

    def test_poids_et_declarations(self):
        poids = sum((STATIC / n).stat().st_size for n in ('v5696-avatar.js', 'v56117-avatars.css'))
        self.assertLess(poids, 60 * 1024, poids)
        self.assertIn('v56117-avatars.css', shell501.BUNDLE)
        feuille = (STATIC / 'app520.css').read_text(encoding='utf-8')
        for regle in ('.v117-galerie', '.v117-vignette', '.v117-halo .v117-photo', '@keyframes v117-respire', '.v117-renommer', 'prefers-reduced-motion'):
            self.assertIn(regle, feuille)
        self.assertRegex(feuille, r'prefers-reduced-motion: reduce\)\s*\{\s*\.v117-halo \.v117-photo \{ animation: none; transition: none; \}')

    def test_animation_respecte_moins_d_animations(self):
        entree = (STATIC / 'v5696-avatar.js').read_text(encoding='utf-8')
        self.assertIn("matchMedia('(prefers-reduced-motion: reduce)')", entree)
        self.assertRegex(entree, r"if \(!actif \|\| !yeux\.length \|\| \(reduit && reduit\.matches\)\) return;")
        self.assertIn("figure.classList.add('v117-halo', 'v117-respire')", entree)           # images : halo et respiration, ni bouche ni yeux
        self.assertGreaterEqual(entree.count("'data-ferme': '1'"), 1)                        # portraits dessinés A et B : œil fermé = une ligne
        self.assertIn("if (clos) n.setAttribute('visibility', 'hidden')", entree)


class Prenom(unittest.TestCase):
    def test_validation_du_prenom(self):
        for bon, propre in (('Claire', 'Claire'), ('  Jean-Marc  ', 'Jean-Marc'), ('Hélène', 'Hélène'), ("N’Golo", "N'Golo"), ('Anne  Sophie', 'Anne Sophie'),
                            ('Ç' * 30, 'Ç' * 30)):
            self.assertEqual(avatars56117.valider_prenom(bon), propre)
        for mauvais in ('', '   ', 'A' * 31, 'R2D2', 'Claire!', '<b>x</b>', "'-", None, 12):
            with self.assertRaises(Stop, msg=repr(mauvais)):
                avatars56117.valider_prenom(mauvais)

    def test_consigne_vocale(self):
        class Faux:
            pass
        with unittest.mock.patch.object(avatars56117, 'prenom_vocal', return_value='Yuna'):
            c = avatars56117.consigne_vocale(Faux(), 'claire@example.test')
        self.assertEqual(c['prenom'], 'Yuna')
        self.assertIn('Tu t’appelles Yuna', c['consigne'])
        self.assertIn('c’est à toi qu’il parle', c['consigne'])

    def test_consigne_branchee_sur_la_conversation_vocale_seulement(self):
        source = (ROOT / 'agent' / 'workspace.py').read_text(encoding='utf-8')
        bloc = re.search(r"    if voice:   # 5\.6\.117 \(lot E\).*?\n    if rapide:", source, re.S)
        self.assertIsNotNone(bloc)
        self.assertIn("payload['identite_conversation_vocale']=consigne_vocale(desk,getattr(desk,'mission_owner567','cabinet'))", bloc.group(0))

    def test_interpellation_par_le_prenom_dans_le_volet(self):
        node = shutil.which('node')
        if not node:
            raise unittest.SkipTest('Node absent')
        source = (STATIC / 'v568.js').read_text(encoding='utf-8')
        bloc = re.search(r'const sansAccents=.*?window\.axiorhubAppel117=retirerAppel;', source, re.S).group(0).replace('window.axiorhubAppel117=retirerAppel;', '')
        cas = [['Hé Léa, quelle est la date ?', 'Léa'], ['lea quelle heure', 'Léa'], ['Dis Jean-Marc, résume', 'Jean-Marc'], ['Ok Jean Marc', 'Jean-Marc'],
               ['Bonjour Léa', 'Léa'], ['Léana arrive', 'Léa'], ['Hey LÉA! le dossier DOS-001', 'Léa'], ['Ok', 'Léa']]
        script = bloc + '\nconsole.log(JSON.stringify(%s.map(([t,p])=>retirerAppel(t,p))));' % json.dumps(cas, ensure_ascii=False)
        out = subprocess.run([node, '-e', script], capture_output=True, text=True, encoding='utf-8', timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        res = json.loads(out.stdout)
        self.assertEqual([(r['adresse'], r['reste']) for r in res],
                         [(True, 'quelle est la date ?'), (True, 'quelle heure'), (True, 'résume'), (True, ''), (False, 'Bonjour Léa'),
                          (False, 'Léana arrive'), (True, 'le dossier DOS-001'), (False, 'Ok')])
        self.assertIn("const appel=retirerAppel(text,prenomVocal);", source)                   # appliqué à chaque tour de parole transcrit
        self.assertIn("name.textContent=prenomVocal+' · assistant IA vocal'", source)
        self.assertIn("voiceNote(prenomVocal+' vous écoute", source)


# ================================================================ préférences et « Mon image »
class Image(socle.Bureau, Requetes):
    def test_choix_des_nouveaux_portraits_et_ancien_choix_conserve(self):
        self.desk.setting('assistant567:profile:' + COMPTE, {'avatar': 'portrait_b'})     # compte d'avant la 5.6.117
        self.assertEqual(voix5694.etat(self.desk, COMPTE)['avatar'], 'portrait_b')
        self.assertTrue(avatar5696.illustre(self.desk.c, COMPTE))
        for cle in voix5694.PORTRAITS:
            assistant567.save_profile(self.desk, {'avatar': cle}, COMPTE)
            self.assertEqual(voix5694.etat(self.desk, COMPTE)['avatar'], cle)
            self.assertTrue(avatar5696.illustre(self.desk.c, COMPTE))
        with self.assertRaises(Stop) as ctx:
            assistant567.save_profile(self.desk, {'avatar': 'mon_image'}, COMPTE)          # aucune image importée
        self.assertEqual(str(ctx.exception), 'avatar_image_absente')
        with self.assertRaises(Stop):
            assistant567.save_profile(self.desk, {'avatar': 'photo'}, COMPTE)

    def test_portrait_svg_retire_revient_au_defaut_sans_erreur(self):
        self.desk.setting('assistant567:profile:' + COMPTE, {'avatar': 'reel_jia', 'speech_rate': 1.2})   # choix du premier passage
        self.assertEqual(assistant567.profile(self.desk, COMPTE)['avatar'], 'robot_01')               # retiré : robot par défaut
        self.assertEqual(voix5694.etat(self.desk, COMPTE)['avatar'], 'robot_01')
        self.assertTrue(avatar5696.illustre(self.desk.c, COMPTE))
        assistant567.save_profile(self.desk, {'speech_rate': 1.1}, COMPTE)                     # autre réglage : aucune erreur
        self.assertNotIn('avatar', self.desk.settings('assistant567:profile:' + COMPTE))       # le défaut n'est pas figé comme un choix
        assistant567.save_profile(self.desk, {'avatar': 'aucun'}, COMPTE)                       # « aucun » choisi : respecté
        self.assertEqual((voix5694.etat(self.desk, COMPTE)['avatar'], avatar5696.illustre(self.desk.c, COMPTE)), ('aucun', False))
        with self.assertRaises(Stop):
            assistant567.save_profile(self.desk, {'avatar': 'aquarelle_lina'}, COMPTE)

    def test_prenom_par_compte_modifiable_et_retablissable(self):
        self.assertEqual(avatars56117.prenom_vocal(self.desk, COMPTE), 'Alix')                   # jamais choisi : le robot par défaut
        assistant567.save_profile(self.desk, {'avatar': 'aucun'}, COMPTE)
        self.assertEqual(avatars56117.prenom_vocal(self.desk, COMPTE), 'Pilote')                 # « aucun » : nom de l'assistant
        assistant567.save_profile(self.desk, {'avatar': 'robot_02'}, COMPTE)
        self.assertEqual(avatars56117.prenom_vocal(self.desk, COMPTE), 'Sacha')                  # prénom d'origine
        assistant567.save_profile(self.desk, {'avatar_prenom': {'cle': 'robot_02', 'prenom': '  Jean-Luc '}}, COMPTE)
        self.assertEqual(avatars56117.prenom_vocal(self.desk, COMPTE), 'Jean-Luc')
        etat = voix5694.etat(self.desk, COMPTE)
        self.assertEqual((etat['prenom_vocal'], etat['prenoms_avatar']['robot_02'], etat['prenoms_avatar']['robot_01']), ('Jean-Luc', 'Jean-Luc', 'Alix'))
        self.assertEqual(avatars56117.prenoms(assistant567.profile(self.desk, AUTRE))['robot_02'], 'Sacha')   # propre au compte
        self.desk.setting('assistant567:profile:cabinet', {'avatar_prenoms': {'robot_02': 'Cabinet'}})
        self.assertEqual(avatars56117.prenoms(assistant567.profile(self.desk, AUTRE))['robot_02'], 'Sacha')   # jamais hérité du cabinet
        for mauvais in ({'cle': 'robot_02', 'prenom': 'R2-D2'}, {'cle': 'inconnu', 'prenom': 'Paul'}, {'cle': 'robot_02', 'prenom': 'x' * 31}, 'Paul'):
            with self.assertRaises(Stop):
                assistant567.save_profile(self.desk, {'avatar_prenom': mauvais}, COMPTE)
        self.assertEqual(avatars56117.prenom_vocal(self.desk, COMPTE), 'Jean-Luc')               # un refus n'a rien écrit
        assistant567.save_profile(self.desk, {'avatar_prenom': {'cle': 'robot_02', 'prenom': None}}, COMPTE)   # rétablir
        self.assertEqual(avatars56117.prenom_vocal(self.desk, COMPTE), 'Sacha')
        self.assertNotIn('robot_02', assistant567.profile(self.desk, COMPTE)['avatar_prenoms'])
        assistant567.save_profile(self.desk, {'avatar_prenom': {'cle': 'mon_image', 'prenom': 'Iris'}}, COMPTE)
        self.assertEqual(avatars56117.prenoms(assistant567.profile(self.desk, COMPTE))['mon_image'], 'Iris')
        self.assertEqual(avatars56117.consigne_vocale(self.desk, COMPTE)['prenom'], 'Sacha')
        audits = [json.loads(x[0]) for x in self.desk.db.execute("SELECT data FROM audit WHERE action='preferences_assistant567'")]
        self.assertNotIn('Jean-Luc', json.dumps(audits))                                           # audit : champs, jamais la valeur

    def test_import_png_et_jpeg_controle_par_les_octets(self):
        r = self.deposer(COMPTE, png())
        self.assertTrue(r['status'].startswith('200'), r['body'])
        out = json.loads(r['body'])
        self.assertEqual((out['image']['type'], out['image']['version'], out['image']['largeur']), ('image/png', 1, 64))
        self.assertIn(('Cache-Control', 'private, no-store'), r['headers'])
        r = self.deposer(COMPTE, jpeg(), version=1, cle='cle-essai-0002')
        self.assertEqual(json.loads(r['body'])['image']['type'], 'image/jpeg')
        refus = {
            b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>': 'avatar_image_type',
            b'GIF89a' + b'\x00' * 40: 'avatar_image_type',
            b'RIFF\x00\x00\x00\x00WEBPVP8 ' + b'\x00' * 40: 'avatar_image_type',
            b'\x89PNG\r\n\x1a\n' + b'\x00' * 10: 'avatar_image_type',                       # signature sans en-tête lisible
            png(20, 20): 'avatar_image_dimensions',
            png(400, 100): 'avatar_image_dimensions',
            b'\x89PNG\r\n\x1a\n' + b'\x00' * (avatars56117.MAX_IMAGE + 1): 'avatar_image_trop_lourde',
        }
        for i, (octets, code) in enumerate(refus.items()):
            r = self.deposer(COMPTE, octets, version=2, cle='cle-refus-%04d' % i)
            self.assertTrue(r['status'].startswith(('400', '413')), (code, r['status']))
            corps = json.loads(r['body'])
            self.assertEqual(corps['error'], code)
            self.assertNotRegex(corps['message'], r'\b[a-z]+_[a-z_]+\b')                 # message français, sans code interne
        self.assertEqual(avatars56117.version(self.desk, COMPTE), 2)                      # aucun refus n'a écrit

    def test_version_attendue_idempotence_et_pause(self):
        self.assertTrue(self.deposer(COMPTE, png())['status'].startswith('200'))
        r = self.deposer(COMPTE, png(80, 80), version=0, cle='cle-essai-0003')           # page périmée
        self.assertTrue(r['status'].startswith('409'), r['status'])
        self.assertEqual(json.loads(r['body'])['error'], 'avatar_image_modifiee')
        r1 = self.deposer(COMPTE, png(80, 80), version=1, cle='cle-essai-0004')
        r2 = self.deposer(COMPTE, png(80, 80), version=1, cle='cle-essai-0004')           # double clic : même réponse, une seule écriture
        self.assertEqual(r1['body'], r2['body'])
        self.assertEqual(avatars56117.version(self.desk, COMPTE), 2)
        r3 = self.deposer(COMPTE, png(96, 96), version=2, cle='cle-essai-0004')           # même clé, autre contenu
        self.assertTrue(r3['status'].startswith('409'))
        r = self.appel(COMPTE, 'voix/avatar/image', corps={'version': 2, 'donnees': b64(png())})
        self.assertEqual(json.loads(r['body'])['error'], 'cle_idempotence_requise')
        r = self.appel(COMPTE, 'voix/avatar/image', corps={'cle': 'cle-essai-0005', 'version': 2, 'donnees': b64(png())}, csrf='faux')
        self.assertTrue(r['status'].startswith('403'))
        r = self.appel(COMPTE, 'voix/avatar/image', corps={'cle': 'cle-essai-0006'}, longueur=avatars56117.MAX_CORPS + 1)
        self.assertTrue(r['status'].startswith('413'))
        self.desk.active_job_id = 999_999                                                 # travail inexistant : la pause refuse l'effet
        r = self.deposer(COMPTE, png(100, 100), version=2, cle='cle-essai-0007')
        self.assertFalse(r['status'].startswith('200'))
        self.desk.active_job_id = None
        self.assertEqual(avatars56117.version(self.desk, COMPTE), 2)

    def test_image_re_servie_au_seul_proprietaire(self):
        octets = png()
        self.deposer(COMPTE, octets)
        r = self.appel(COMPTE, 'voix/avatar/image', 'GET')
        self.assertTrue(r['status'].startswith('200'))
        self.assertEqual((r['kind'], r['body']), ('image/png', octets))
        self.assertEqual(r['csp'], "default-src 'none'; sandbox")
        self.assertIn(('Cache-Control', 'private, no-store'), r['headers'])
        for compte in (AUTRE, 'cabinet'):
            r = self.appel(compte, 'voix/avatar/image', 'GET')                           # autre compte : 404 neutre
            self.assertTrue(r['status'].startswith('404'), compte)
            self.assertNotIn(b'PNG', r['body'] if isinstance(r['body'], bytes) else r['body'].encode())
        self.desk.db.execute("UPDATE avatars56117_images SET donnees=? WHERE compte=?", (b'\x89PNG\r\n\x1a\nabimee', COMPTE))
        self.assertTrue(self.appel(COMPTE, 'voix/avatar/image', 'GET')['status'].startswith('404'))   # contenu altéré : jamais servi
        self.assertFalse(voix_web5694.allowed('lecteur', 'voix/avatar/image'))
        self.assertTrue(voix_web5694.allowed('assistant', 'voix/avatar/image'))

    def test_mon_image_choisie_heritage_et_retrait_sur_demande(self):
        self.deposer(COMPTE, png())
        assistant567.save_profile(self.desk, {'avatar': 'mon_image'}, COMPTE)
        etat = voix5694.etat(self.desk, COMPTE)
        self.assertEqual(etat['avatar'], 'mon_image')
        self.assertEqual(etat['avatar_image']['version'], 1)
        self.assertNotIn('donnees', etat['avatar_image'])
        self.assertTrue(avatar5696.illustre(self.desk.c, COMPTE))
        # profil du cabinet hérité par un compte sans image : aucun portrait (jamais l'image d'un autre compte)
        self.desk.setting('assistant567:profile:cabinet', {'avatar': 'mon_image'})
        self.assertEqual(voix5694.etat(self.desk, AUTRE)['avatar'], 'robot_01')
        self.assertTrue(avatar5696.illustre(self.desk.c, AUTRE))                                  # sans image : robot par défaut
        r = self.appel(COMPTE, 'voix/avatar/image/retirer', corps={'cle': 'cle-retrait-01', 'version': 0})
        self.assertTrue(r['status'].startswith('409'))                                    # version périmée : rien n'est retiré
        r = self.appel(COMPTE, 'voix/avatar/image/retirer', corps={'cle': 'cle-retrait-02', 'version': 1})
        self.assertTrue(r['status'].startswith('200'), r['body'])
        self.assertIsNone(avatars56117.meta(self.desk, COMPTE))
        self.assertEqual(assistant567.profile(self.desk, COMPTE)['avatar'], 'robot_01')
        audits = [json.loads(x[0]) for x in self.desk.db.execute("SELECT data FROM audit WHERE action='avatar56117_image' ORDER BY id")]
        self.assertEqual([a['action'] for a in audits], ['importer', 'retirer'])
        self.assertNotIn(COMPTE, json.dumps(audits))
        self.assertNotIn(b64(png())[:40], json.dumps(audits))

    def test_export_du_cabinet_n_emporte_pas_l_image(self):
        self.deposer(COMPTE, png())
        self.assertIn('avatars56117', export5688.MODULES_DECLARANTS)
        self.assertIn('avatars56117_images', export5688.tables_exclues())
        self.assertNotIn('avatars56117_images', {t[2] for t in export5688.tables_exportees()})
        self.assertTrue(export5688.motif_exclusion('avatars56117_recus'))
        perimetre = export5688.perimetre(self.desk.db, export5688.tables_exportees(), {})
        self.assertFalse({'avatars56117_images', 'avatars56117_recus'} & set(perimetre['non_couvertes']))


# ================================================================ page Paramètres › Voix
class Page(socle.Application):
    def test_galerie_rendue_par_le_serveur(self):
        r = self.requete('/parametres', requete='rubrique=voix')
        self.assertTrue(r['status'].startswith('200'), r['status'])
        page = r['body'].decode('utf-8')
        galerie = re.search(r'<div class="v117-galerie" data-v117-galerie.*?<p class="m5-status" role="status" aria-live="polite" data-v117-statut></p></div>', page, re.S).group(0)
        valeurs = re.findall(r'name="avatar" value="([a-z_0-9]+)"', galerie)
        self.assertEqual(valeurs, ['aucun'] + list(voix5694.PORTRAITS) + ['mon_image'])
        self.assertRegex(galerie, r'value="robot_01" aria-label="Alix \(Robot 1\)" checked')            # robot par défaut
        self.assertRegex(galerie, r'value="mon_image" aria-label="Assistant \(Mon image\)" disabled')   # aucune image importée
        for texte in ('<legend>Portraits</legend>', '<legend>Style animation</legend>', '<legend>Robots</legend>', '<legend>Mon image</legend>',
                      '>Samir</span>', '>Hélène</span>', '>Camille</span>', '>Alix</span>', '>Inès</span>', 'Importer une image…', 'Renommer',
                      'Rétablir le prénom d’origine'):
            self.assertIn(texte, galerie)
        self.assertNotIn('Réaliste', galerie)
        self.assertNotIn('Aquarelle', galerie)
        self.assertRegex(galerie, r'<div class="v117-renommer" data-v117-renommer>')                   # le robot se renomme
        self.assertRegex(galerie, r'data-v117-retirer hidden')
        self.assertEqual(page.count('v5696-avatar.js'), 1)
        visibles = re.sub(r'<[^>]+>', ' ', galerie)
        self.assertNotRegex(visibles, r'\b(?:reel|aquarelle|portrait|animation|robot|mon)_[a-z0-9]+\b')   # aucune clé interne à l'écran
        r = self.requete('/api440/m567/profile', 'POST', {'avatar': 'portrait_08'})
        self.assertTrue(r['status'].startswith('200'), r['body'])
        self.assertEqual(json.loads(r['body'])['prenom_vocal'], 'Yuna')
        r = self.requete('/api440/m567/profile', 'POST', {'avatar_prenom': {'cle': 'portrait_08', 'prenom': 'Mélodie'}})
        out = json.loads(r['body'])
        self.assertEqual((out['prenom_vocal'], out['prenoms_avatar']['portrait_08']), ('Mélodie', 'Mélodie'))
        self.assertEqual(json.loads(self.requete('/api440/m567/profile')['body'])['prenom_vocal'], 'Mélodie')
        r = self.requete('/api440/m567/profile', 'POST', {'avatar_prenom': {'cle': 'portrait_08', 'prenom': '<script>'}})
        self.assertFalse(r['status'].startswith('200'))
        page = self.requete('/parametres', requete='rubrique=voix')['body'].decode('utf-8')
        self.assertRegex(page, r'value="portrait_08" aria-label="Mélodie \(Portrait 8\)" checked')
        self.assertRegex(page, r'value="Mélodie" data-v117-saisie-prenom')
        self.assertNotRegex(page, r'data-v117-retablir disabled')                                     # prénom personnalisé : rétablissable
        r = self.requete('/static/avatars117/portrait-08-160.webp')
        self.assertTrue(r['status'].startswith('200'))
        self.assertEqual(r['headers']['Content-Type'], 'image/webp')
        self.assertEqual(r['body'], (STATIC / 'avatars117' / 'portrait-08-160.webp').read_bytes())
        self.assertIn('v5696-avatar.js', self.requete('/aujourdhui')['body'].decode('utf-8'))   # portrait choisi : module déclaré


if __name__ == '__main__':
    unittest.main()
