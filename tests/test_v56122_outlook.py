"""5.6.122 (AD13) : complément Outlook (manifeste, volet, dossier proposé, dates relevées, réponse préparée sans envoi) et adresse HTTPS
du réseau privé pour les compléments Office sur la version poste ; volet Office relié par un lien collé."""
from datetime import date
import json
from pathlib import Path
import re
import tempfile
import unittest
from unittest import mock
import xml.etree.ElementTree as ET

from agent import acces_distance56122 as AD, office5636, outlook_complement56122 as O
from agent.common import Stop
import test_v5634 as t34
from test_v5636 import api, _Model

ROOT = Path(__file__).resolve().parents[1]
NS = {'o': 'http://schemas.microsoft.com/office/appforoffice/1.1'}
NOM = 'poste.tail0000.ts.net'


class Manifeste(unittest.TestCase):
    def test_O01_application_de_messagerie_lecture_seule(self):
        xml = O.manifeste('https://cabinet.example.test/agent-courriel')
        racine = ET.fromstring(xml.encode())
        self.assertEqual(racine.get('{http://www.w3.org/2001/XMLSchema-instance}type'), 'MailApp')
        self.assertEqual(racine.find('o:Permissions', NS).text, 'ReadItem')                     # jamais ReadWriteMailbox
        self.assertEqual(racine.find('o:Hosts/o:Host', NS).get('Name'), 'Mailbox')
        source = racine.find('o:FormSettings/o:Form/o:DesktopSettings/o:SourceLocation', NS).get('DefaultValue')
        self.assertEqual(source, 'https://cabinet.example.test/agent-courriel/complement-word/outlook')
        self.assertIn('MessageReadCommandSurface', xml)
        self.assertNotIn('MessageComposeCommandSurface', xml)
        self.assertEqual(xml, O.manifeste('https://cabinet.example.test/agent-courriel'))     # identifiant stable
        self.assertNotEqual(re.search(r'<Id>(.*?)</Id>', xml).group(1),
                            re.search(r'<Id>(.*?)</Id>', office5636.manifest({}, '', 'https://cabinet.example.test/agent-courriel')).group(1))

    def test_O02_jamais_d_envoi_dans_le_code(self):
        for f in ('agent/outlook_complement56122.py', 'agent/static/outlook56122.js'):
            src = (ROOT / f).read_text(encoding='utf-8')
            for interdit in ('sendAsync', 'sendMail', '.send(', 'Mail.Send', 'saveAsync'):
                self.assertNotIn(interdit, src, (f, interdit))
        self.assertNotIn('ReadWriteMailbox', O.manifeste('https://cabinet.example.test'))
        self.assertIn('displayReplyForm', (ROOT / 'agent/static/outlook56122.js').read_text(encoding='utf-8'))


class Dates(unittest.TestCase):
    def test_O03_dates_ecrites_et_delais_a_verifier(self):
        texte = ('Bonjour Maître, l’audience est fixée au 15/01/2027.\nVous disposez d’un délai de 15 jours pour conclure. '
                 'Nous étions 3 jours en retard.')
        out = O.dates_relevees(texte, recu=date(2026, 12, 1))
        self.assertEqual(out[0]['date'], '2027-01-15')
        self.assertEqual(out[0]['nature'], 'date écrite')
        self.assertIn('audience', out[0]['phrase'])
        delais = [d for d in out if d['nature'].startswith('délai')]
        self.assertEqual([d['date'] for d in delais], ['2026-12-16'])                          # « 3 jours en retard » : pas un délai
        self.assertIn('point de départ à vérifier', delais[0]['nature'])
        self.assertTrue(all(d['a_verifier'] for d in out))
        self.assertEqual(O.dates_relevees(''), [])


class Volet(t34.Base):
    def test_O04_volet_dans_outlook_seulement(self):
        r = self.request('/complement-word/outlook')
        self.assertTrue(r['status'].startswith('200'), r['status'])
        csp = (r.get('headers') or {}).get('Content-Security-Policy', '')
        self.assertIn('https://appsforoffice.microsoft.com', csp)
        self.assertIn('frame-ancestors', csp)
        self.assertIn('outlook56122.js', r['body'])
        js = self.request('/static/outlook56122.js')
        self.assertTrue(js['status'].startswith('200'), js['status'])
        self.assertIn('displayReplyForm', js['body'])
        self.assertIn('rien n’est envoyé', r['body'])
        page = self.request('/complement-word')['body']
        self.assertIn('Complément Outlook', page)
        self.assertIn('m5636/office/outlook-manifeste', page)

    def test_O05_manifeste_telecharge(self):
        r = api(self, 'm5636/office/outlook-manifeste')
        self.assertEqual(r['json']['download']['filename'], 'manifest-outlook.xml')
        self.assertIn('xsi:type="MailApp"', r['json']['download']['text'])
        self.assertIn('https://cabinet.example.test/agent-courriel/complement-word/outlook', r['json']['download']['text'])

    def test_O06_dossier_propose_par_la_reference_dans_l_objet(self):
        r = api(self, 'm5636/office/outlook-analyser', {'objet': 'Dossier %s : audience' % t34.MID, 'de': 'greffe@example.test',
                                                        'texte': 'Audience fixée au 15/01/2027.', 'recu': '2026-12-01'})
        self.assertEqual(r['json']['dossier'], t34.MID, r['json'])
        self.assertEqual(r['json']['confiance'], 'sûr')
        self.assertEqual(r['json']['dates'][0]['date'], '2027-01-15')
        sans = api(self, 'm5636/office/outlook-analyser', {'objet': 'Bonjour', 'de': 'inconnu@example.test', 'texte': 'Merci.'})
        self.assertEqual(sans['json']['dossier'], '')
        self.assertEqual(sans['json']['confiance'], 'à choisir')
        vide = api(self, 'm5636/office/outlook-analyser', {'objet': '', 'texte': ''})
        self.assertEqual(vide['json']['error'], 'message_outlook_vide')
        audit = json.dumps([list(r) for r in self.desk.db.execute("SELECT * FROM audit WHERE action LIKE 'outlook56122%'")], ensure_ascii=False) \
            if self._table('audit') else ''
        self.assertNotIn('15/01/2027', audit)                                                    # jamais le contenu dans l'audit

    def _table(self, nom):
        return self.desk.db.execute("SELECT 1 FROM sqlite_master WHERE name=?", (nom,)).fetchone() is not None

    def test_O07_reponse_preparee_jamais_envoyee(self):
        modele = _Model([{'texte': 'Maître, nous accusons réception de votre message. [à compléter]', 'points_a_verifier': ['Date de l’audience']}])
        out = O.repondre(self.desk, {'objet': 'Audience', 'texte': 'Merci de confirmer votre présence.', 'consigne': 'accuser réception'},
                         ('cabinet', 'administrateur'), model=modele)
        self.assertFalse(out['envoye'])
        self.assertIn('[à compléter]', out['texte'])
        self.assertEqual(out['points'], ['Date de l’audience'])
        with self.assertRaises(Stop):
            O.repondre(self.desk, {'texte': 'x', 'matter': 'DOS-INCONNU'}, ('cabinet', 'administrateur'), model=_Model([]))
        with self.assertRaises(Stop):
            O.repondre(self.desk, {'texte': 'x'}, ('cabinet', 'administrateur'), model=_Model([{'texte': '', 'points_a_verifier': []}]))


class AdressePrivee(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        AD._CACHE.clear()

    def desk(self):
        d = mock.Mock()
        d.c = {'state_dir': self.t.name}
        return d

    def test_O08_office_prend_l_adresse_https_du_reseau_prive(self):
        env = {'HTTP_HOST': '127.0.0.1:8797', 'wsgi.url_scheme': 'http'}
        self.assertEqual(office5636.base_office(self.desk(), env, '/agent-courriel'), 'http://127.0.0.1:8797/agent-courriel')
        AD._ecrire(self.t.name, voie='tailscale', actif=True, hote=NOM, schema='https')
        self.assertEqual(office5636.base_office(self.desk(), env, '/agent-courriel'), 'https://%s/agent-courriel' % NOM)
        xml = office5636.manifest(env, '/agent-courriel', office5636.base_office(self.desk(), env, '/agent-courriel'))
        self.assertIn('https://%s/agent-courriel/complement-word/volet' % NOM, xml)
        AD._ecrire(self.t.name, schema='http')                                                  # Headscale sans certificat : Office refuserait
        self.assertEqual(AD.adresse_https(self.t.name), '')

    def test_O09_lien_colle_dans_un_volet(self):
        origine = 'https://' + NOM
        bon = '%s/agent-courriel/appareil-distant?jeton=abcdefghijklmnopqrstuvwxyz' % origine
        self.assertEqual(AD._jeton_du_lien(bon, origine, '/agent-courriel'), 'abcdefghijklmnopqrstuvwxyz')
        for mauvais in ('https://autre.example.test/agent-courriel/appareil-distant?jeton=abc', '%s/agent-courriel/autre?jeton=abc' % origine,
                        'javascript:alert(1)', ''):
            self.assertEqual(AD._jeton_du_lien(mauvais, origine, '/agent-courriel'), '', mauvais)
        page = AD.page_non_relie('/agent-courriel', '/complement-word/outlook')
        self.assertIn('name="lien"', page)
        self.assertIn('value="/complement-word/outlook"', page)
        self.assertNotIn('name="retour"', AD.page_non_relie('/agent-courriel', '/parametres'))   # retour limité aux volets Office


if __name__ == '__main__':
    unittest.main()
