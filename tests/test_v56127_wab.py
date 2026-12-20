"""5.6.127 (lot WA, voie 2) : discussions WhatsApp Business (deux modes). Données fictives, faux Meta, aucun réseau.

Recette : réception (texte, vocal, client connu seulement par son identifiant Meta), relance de Meta dédoublonnée, statuts des réponses ;
messages envoyés depuis le téléphone seulement en coexistence ; dossier proposé par le téléphone des parties, rattachement confirmé ;
téléchargement des médias (hôte de Meta seulement, empreinte contrôlée) ; réponse : désactivée par défaut, fenêtre de 24 heures, modèle
approuvé hors fenêtre, aperçu à usage unique, refus de Meta sans trace d'envoi ; proposition de l'IA jamais envoyée ; droits et Paramètres.
"""
from datetime import datetime, timedelta, timezone
import hashlib
import json
import unittest
import unittest.mock

from agent import whatsapp_business56127 as W
from agent.common import Stop
from agent.desk import Desk
import test_agent as fx

AV, ASS, ADMIN = ('maitre', 'avocat'), ('aide', 'assistant'), ('admin', 'administrateur')


def ts(decalage_h=0):
    return str(int((datetime.now(timezone.utc) - timedelta(hours=decalage_h)).timestamp()))


def value(messages, contacts=None, statuses=None):
    return {'messaging_product': 'whatsapp', 'metadata': {'phone_number_id': '1234567890'}, 'contacts': contacts or [],
            'messages': messages, **({'statuses': statuses} if statuses else {})}


class FauxMeta:
    def __init__(self, media=b'OggS vocal fictif', sha=None, hote='https://lookaside.fbsbx.com/media/x', code_envoi=200):
        self.media, self.hote, self.code_envoi, self.appels = media, hote, code_envoi, []
        self.sha = sha if sha is not None else hashlib.sha256(media).hexdigest()

    def __call__(self, methode, url, jeton, corps=None, limite=1 << 20):
        self.appels.append((methode, url, corps))
        if methode == 'GET' and '/media-' in url:
            return 200, json.dumps({'url': self.hote, 'mime_type': 'audio/ogg; codecs=opus', 'sha256': self.sha, 'file_size': len(self.media)}).encode()
        if methode == 'GET':
            return 200, self.media
        if self.code_envoi != 200:
            return self.code_envoi, json.dumps({'error': {'message': 'Re-engagement message'}}).encode()
        return 200, json.dumps({'messages': [{'id': 'wamid.envoye%d' % len(self.appels)}]}).encode()


class Base(unittest.TestCase):
    def setUp(self):
        self.f = fx.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.d = Desk(self.f.c)
        self.addCleanup(self.d.db.close)
        self.d.c.setdefault('reception', {})['whatsapp_phone_number_id'] = '1234567890'
        W.regler(self.d, ADMIN, {'actif': 'on', 'mode': 'dedie', 'reponses': 'on'})
        p = unittest.mock.patch.object(W, '_jeton', lambda desk: 'jeton-fictif')
        p.start()
        self.addCleanup(p.stop)

    def recevoir(self, wamid='wamid.recu0001', de='33612345678', texte='Bonjour Maître', h=0):
        m = {'from': de, 'id': wamid, 'timestamp': ts(h), 'type': 'text', 'text': {'body': texte}}
        return W.recevoir(self.d, value([m], [{'wa_id': de, 'profile': {'name': 'Cliente Fictive'}}]))


class Reception(Base):
    def test_texte_vocal_dedoublonnage(self):
        self.assertEqual(self.recevoir(), 1)
        self.assertEqual(self.recevoir(), 0)                         # relance de Meta
        W.recevoir(self.d, value([{'from': '33612345678', 'id': 'wamid.vocal0001', 'timestamp': ts(), 'type': 'audio',
                                   'audio': {'id': 'media-1', 'mime_type': 'audio/ogg; codecs=opus', 'voice': True}}]))
        c, msgs = W.fil(self.d, AV, '33612345678')
        self.assertEqual(c['nom'], 'Cliente Fictive')
        self.assertEqual([m['type'] for m in msgs], ['text', 'audio'])
        self.assertTrue(W.dans_la_fenetre(c))
        W.recevoir(self.d, value([{'from_user_id': 'US.utilisateur-fictif', 'id': 'wamid.user0001', 'timestamp': ts(), 'type': 'text', 'text': {'body': 'Salut'}}]))
        c2, _ = W.fil(self.d, AV, 'US.utilisateur-fictif')
        self.assertEqual((c2['wa_id'], c2['propose']), ('', ''))      # jamais rattaché par un numéro absent

    def test_coexistence_seulement(self):
        echo = {'message_echoes': [{'from': '1234567890', 'to': '33612345678', 'id': 'wamid.echo0001', 'timestamp': ts(), 'type': 'text',
                                    'text': {'body': 'Réponse depuis le téléphone'}}]}
        self.assertEqual(W.recevoir(self.d, echo, 'smb_message_echoes'), 0)
        W.regler(self.d, ADMIN, {'actif': 'on', 'mode': 'coexistence'})
        self.assertEqual(W.recevoir(self.d, echo, 'smb_message_echoes'), 1)
        self.assertEqual(W.fil(self.d, AV, '33612345678')[1][0]['sens'], 'envoye_app')

    def test_inactif_rien(self):
        W.regler(self.d, ADMIN, {})
        self.assertEqual(self.recevoir(), 0)

    def test_dossier_propose_puis_rattache(self):
        self.assertEqual(W.normaliser('06 12 34 56 78'), '33612345678')
        with unittest.mock.patch.object(W, 'dossiers_du_numero', lambda desk, n: ['DOS-FICTIF']):
            self.recevoir()
        c, _ = W.fil(self.d, AV, '33612345678')
        self.assertEqual((c['propose'], c['matter']), ('DOS-FICTIF', ''))
        with unittest.mock.patch('agent.acces5697.peut_lire_dossier', lambda desk, a, m: True):
            W.rattacher(self.d, AV, '33612345678', 'DOS-FICTIF')
            c, msgs = W.fil(self.d, AV, '33612345678')
        self.assertEqual(c['matter'], 'DOS-FICTIF')
        self.assertTrue(all(m['matter'] == 'DOS-FICTIF' for m in msgs))


class Medias(Base):
    def vocal(self):
        W.recevoir(self.d, value([{'from': '33612345678', 'id': 'wamid.vocal0001', 'timestamp': ts(), 'type': 'audio',
                                   'audio': {'id': 'media-1', 'mime_type': 'audio/ogg; codecs=opus'}}]))

    def test_telechargement_controle(self):
        self.vocal()
        meta = FauxMeta()
        self.assertEqual(W.telecharger_en_attente(self.d, http=meta), 1)
        m = W.fil(self.d, AV, '33612345678')[1][0]
        self.assertTrue(m['fichier'].endswith('.ogg'))
        self.assertEqual((W.dossier_medias(self.d) / m['fichier']).read_bytes(), meta.media)
        self.assertEqual(W.telecharger_en_attente(self.d, http=meta), 0)

    def test_hote_ou_empreinte_refuses(self):
        for meta in (FauxMeta(hote='https://ailleurs.example.test/x'), FauxMeta(sha='0' * 64), FauxMeta(hote='http://lookaside.fbsbx.com/x')):
            W.schema(self.d)
            self.d.db.execute('DELETE FROM wab56127_messages')
            self.vocal()
            W.telecharger_en_attente(self.d, http=meta)
            m = W.fil(self.d, AV, '33612345678')[1][0]
            self.assertEqual((m['fichier'], m['statut']), ('', 'media_echec'))


class Reponses(Base):
    def test_desactive_par_defaut_et_fenetre(self):
        self.recevoir()
        W.regler(self.d, ADMIN, {'actif': 'on'})
        with self.assertRaises(Stop) as ex:
            W.apercu(self.d, AV, {'contact': '33612345678', 'texte': 'Bonjour'})
        self.assertEqual(str(ex.exception), 'wab_reponses_desactivees')
        W.regler(self.d, ADMIN, {'actif': 'on', 'reponses': 'on'})
        self.recevoir('wamid.vieux0001', de='33700000001', h=30)
        with self.assertRaises(Stop) as ex:
            W.apercu(self.d, AV, {'contact': '33700000001', 'texte': 'Bonjour'})
        self.assertEqual(str(ex.exception), 'wab_hors_fenetre')
        a = W.apercu(self.d, AV, {'contact': '33700000001', 'genre': 'modele', 'modele': 'rappel_rdv', 'langue': 'fr', 'parametres': ['lundi 10 h']})
        meta = FauxMeta()
        W.confirmer(self.d, AV, a['jeton'], http=meta)
        corps = meta.appels[-1][2]
        self.assertEqual((corps['type'], corps['template']['name'], corps['to']), ('template', 'rappel_rdv', '+33700000001'))

    def test_apercu_puis_confirmation_unique(self):
        self.recevoir()
        with self.assertRaises(Stop):
            W.apercu(self.d, ASS, {'contact': '33612345678', 'texte': 'Bonjour'})
        a = W.apercu(self.d, AV, {'contact': '33612345678', 'texte': 'Bien reçu, je vous rappelle demain.'})
        self.assertIn('Meta', a['avertissement'])
        meta = FauxMeta()
        W.confirmer(self.d, AV, a['jeton'], http=meta)
        self.assertEqual(meta.appels[-1][2]['text']['body'], 'Bien reçu, je vous rappelle demain.')
        with self.assertRaises(Stop):
            W.confirmer(self.d, AV, a['jeton'], http=meta)           # jeton à usage unique
        msgs = W.fil(self.d, AV, '33612345678')[1]
        self.assertEqual((msgs[-1]['sens'], msgs[-1]['statut']), ('envoye', 'accepte'))
        W.recevoir(self.d, value([], statuses=[{'id': msgs[-1]['id'], 'status': 'delivered'}]))
        self.assertEqual(W.fil(self.d, AV, '33612345678')[1][-1]['statut'], 'delivered')

    def test_refus_de_meta(self):
        self.recevoir()
        a = W.apercu(self.d, AV, {'contact': '33612345678', 'texte': 'Bonjour'})
        with self.assertRaises(Stop) as ex:
            W.confirmer(self.d, AV, a['jeton'], http=FauxMeta(code_envoi=400))
        self.assertTrue(str(ex.exception).startswith('wab_meta_refus'))
        self.assertEqual([m['sens'] for m in W.fil(self.d, AV, '33612345678')[1]], ['recu'])

    def test_proposition_jamais_envoyee(self):
        self.recevoir()

        class Modele:
            def complete(self, messages, temperature=None, max_tokens=None):
                self.vu = messages
                return 'Bonjour, bien reçu. Pouvons-nous en parler par téléphone ?'
        modele = Modele()
        self.assertIn('téléphone', W.proposer(self.d, AV, '33612345678', modele=modele)['texte'])
        self.assertIn('DONNÉES', modele.vu[0]['content'])
        self.assertEqual(self.d.db.execute('SELECT COUNT(*) FROM wab56127_envois').fetchone()[0], 0)


class Droits(Base):
    def test_routes_et_section(self):
        self.assertTrue(W.allowed('assistant', 'POST', 'm56127/wab/rattacher'))
        self.assertFalse(W.allowed('assistant', 'POST', 'm56127/wab/confirmer'))
        self.assertFalse(W.allowed('avocat', 'POST', 'm56127/wab/regler'))
        self.assertFalse(W.allowed('collaborateur_externe', 'GET', 'm56127/wab/media'))
        html = W.section_html(self.d, '', 'administrateur')
        for attendu in ('coexistence', 'prestataire agréé', 'déchiffre', '24 heures', '/reception567/whatsapp'):
            self.assertIn(attendu, html)
        self.assertEqual(W.section_html(self.d, '', 'assistant'), '')


if __name__ == '__main__':
    unittest.main()
