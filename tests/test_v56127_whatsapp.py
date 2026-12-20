"""5.6.127 (lot WA, voie 1) : lecture d'une discussion WhatsApp exportée et pièce PDF. Exports FICTIFS uniquement."""
import base64
import io
import unittest
import zipfile

from agent import whatsapp56127 as W
from agent.common import Stop

# JPEG 1 × 1 pixel (fictif, fabriqué pour l'essai)
JPEG = base64.b64decode(
    '/9j/4AAQSkZJRgABAQEASABIAAD/2wBDAAMCAgICAgMCAgIDAwMDBAYEBAQEBAgGBgUGCQgKCgkICQkKDA8MCgsOCwkJDRENDg8QEBEQCgwSExIQEw8QEBD/'
    'wAALCAABAAEBAREA/8QAFAABAAAAAAAAAAAAAAAAAAAACf/EABQQAQAAAAAAAAAAAAAAAAAAAAD/2gAIAQEAAD8AKp//2Q==')

ANDROID_FR = '''19/12/2026 09:00 - Les messages et les appels sont chiffrés de bout en bout. Personne en dehors de cette discussion ne peut les lire.
19/12/2026 09:01 - Claire Martin: Bonjour Maître, voici la photo du courrier reçu 📩
19/12/2026 09:01 - Claire Martin: IMG-20261219-WA0001.jpg (fichier joint)
19/12/2026 09:03 - Claire Martin: PTT-20261219-WA0002.opus (fichier joint)
19/12/2026 09:05 - Maître Durand: Bien reçu.
Je regarde et je vous rappelle
avant midi.
19/12/2026 09:06 - Claire Martin: Ce message a été supprimé
19/12/2026 09:07 - Claire Martin: Merci <Ce message a été modifié>
19/12/2026 09:08 - Claire Martin: <Média omis>
20/12/2026 18:30 - Maître Durand: DOC-20261220-WA0003.pdf (fichier joint) Contrat signé
'''
IPHONE_EN = ('\u200e[12/19/26, 9:01:05 AM] Claire Martin: Hello\n'
             '[12/19/26, 1:15:00 PM] Bob Stone: \u200e<attached: 00000012-PHOTO-2026-12-19-13-15-00.jpg>\n'
             '[12/19/26, 12:30:00 AM] Bob Stone: midnight test\n'
             '[12/20/26, 2:00:00 PM] Claire Martin: \u200eaudio omitted\n')


def zip_export(texte, medias):
    tampon = io.BytesIO()
    with zipfile.ZipFile(tampon, 'w') as z:
        z.writestr('Discussion WhatsApp avec Claire Martin.txt', texte.encode('utf-8'))
        for nom, raw in medias.items():
            z.writestr(nom, raw)
    return tampon.getvalue()


class Lecture(unittest.TestCase):
    def test_android_francais(self):
        exp = W.lire_export('WhatsApp Chat - Claire Martin.zip', zip_export(ANDROID_FR, {'IMG-20261219-WA0001.jpg': JPEG,
                                                                                           'PTT-20261219-WA0002.opus': b'OggS fictif'}))
        d = W.analyser(exp['texte'], exp['medias'])
        self.assertEqual(d['ordre_dates'], 'jm')
        self.assertEqual(d['participants'], ['Claire Martin', 'Maître Durand'])
        m = d['messages']
        self.assertTrue(m[0]['systeme'])
        self.assertEqual(m[2]['media']['nature'], 'image')
        self.assertTrue(m[2]['media']['present'])
        self.assertEqual(m[3]['media']['nature'], 'vocal')
        self.assertEqual(m[4]['texte'], 'Bien reçu.\nJe regarde et je vous rappelle\navant midi.')     # plusieurs lignes
        self.assertTrue(m[5]['supprime'])
        self.assertTrue(m[6]['modifie'])
        self.assertEqual(m[6]['texte'], 'Merci')
        self.assertEqual(m[7]['media']['nature'], 'omis')
        self.assertEqual(m[8]['media']['nature'], 'document')
        self.assertFalse(m[8]['media']['present'])
        self.assertEqual(m[8]['texte'], 'Contrat signé')
        self.assertEqual(d['fin'].isoformat(), '2026-12-20T18:30:00')

    def test_iphone_anglais_mois_jour_et_am_pm(self):
        d = W.analyser(IPHONE_EN)
        self.assertEqual(d['ordre_dates'], 'mj')
        heures = [m['quand'].isoformat() for m in d['messages']]
        self.assertEqual(heures, ['2026-12-19T09:01:05', '2026-12-19T13:15:00', '2026-12-19T00:30:00', '2026-12-20T14:00:00'])
        self.assertEqual(d['messages'][1]['media']['nom'], '00000012-PHOTO-2026-12-19-13-15-00.jpg')
        self.assertEqual(d['messages'][3]['media']['nature'], 'omis')

    def test_export_sans_discussion_refuse(self):
        tampon = io.BytesIO()
        with zipfile.ZipFile(tampon, 'w') as z:
            z.writestr('photo.jpg', JPEG)
        with self.assertRaises(Stop):
            W.lire_export('x.zip', tampon.getvalue())


class Piece(unittest.TestCase):
    def test_pdf_lisible_avec_photo_vocal_et_empreinte(self):
        from agent._vendor.pypdf import PdfReader
        raw = zip_export(ANDROID_FR, {'IMG-20261219-WA0001.jpg': JPEG, 'PTT-20261219-WA0002.opus': b'OggS fictif'})
        exp = W.lire_export('export.zip', raw)
        exp['nom'] = 'export.zip'
        d = W.analyser(exp['texte'], exp['medias'])
        sortie = W.pdf(d, exp, 'Échanges WhatsApp — Claire Martin', {'PTT-20261219-WA0002.opus': 'Je vous envoie le contrat demain.'},
                       numero_piece='Pièce n° 12')
        self.assertTrue(sortie.startswith(b'%PDF-1.4'))
        lecteur = PdfReader(io.BytesIO(sortie))
        texte = '\n'.join(p.extract_text() for p in lecteur.pages)
        self.assertIn('Pièce n° 12', texte)
        self.assertIn(exp['empreinte'], texte.replace('\n', ''))
        self.assertIn('Claire Martin', texte)
        self.assertIn('transcription automatique, à vérifier', texte)
        self.assertIn('[émoji]', texte)
        self.assertIn('[message supprimé]', texte)
        self.assertIn('page 1 /', texte)
        self.assertTrue(any('/XObject' in str(p.get('/Resources', {})) for p in lecteur.pages))   # la photo est intégrée

    def test_jpeg_lu_dans_ses_marqueurs(self):
        self.assertEqual(W.dimensions_jpeg(JPEG), (1, 1, 1))
        self.assertIsNone(W.dimensions_jpeg(b'\x89PNG\r\n'))

    def test_chronologie_texte(self):
        d = W.analyser(ANDROID_FR)
        c = W.chronologie(d)
        self.assertIn('19/12/2026 09:05 — Maître Durand — Bien reçu.', c)
        self.assertIn('[message supprimé]', c)



class Routes(unittest.TestCase):
    def test_routes_et_roles(self):
        from agent import whatsapp_import56127 as WI
        self.assertTrue(WI.allowed('assistant', 'POST', 'm56127/whatsapp/importer'))
        self.assertTrue(WI.allowed('avocat', 'GET', 'm56127/whatsapp/audio?import=x&nom=y'))
        self.assertFalse(WI.allowed('collaborateur_externe', 'POST', 'm56127/whatsapp/importer'))
        self.assertFalse(WI.allowed('avocat', 'GET', 'm56127/whatsapp/importer'))
        self.assertFalse(WI.allowed('avocat', 'POST', 'm56127/whatsapp/supprimer'))
        self.assertNotIn('assistant', WI.ROLES_PIECE)            # inscription au registre des pièces : avocat et administrateur

    def test_audio_refuse_sans_jeton_ou_mauvais_format(self):
        import io as _io
        from agent import whatsapp_import56127 as WI
        auth = {'origin': 'https://poste.example.test', 'csrf': 'jeton'}
        base = {'HTTP_ORIGIN': 'https://poste.example.test', 'HTTP_X_CSRF_TOKEN': 'jeton', 'CONTENT_TYPE': 'audio/wav', 'CONTENT_LENGTH': '100',
                'wsgi.input': _io.BytesIO(b'R' * 100)}
        self.assertEqual(len(WI._wav(dict(base, **{'wsgi.input': _io.BytesIO(b'R' * 100)}), auth)), 100)
        for changement in ({'HTTP_X_CSRF_TOKEN': 'autre'}, {'HTTP_ORIGIN': 'https://ailleurs.example.test'}, {'CONTENT_TYPE': 'audio/ogg'},
                           {'CONTENT_LENGTH': '10'}):
            with self.assertRaises(Stop):
                WI._wav(dict(base, **changement, **{'wsgi.input': _io.BytesIO(b'R' * 100)}), auth)


if __name__ == '__main__':
    unittest.main()
