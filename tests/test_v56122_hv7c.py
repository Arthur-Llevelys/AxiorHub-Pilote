"""5.6.122 (lot HV, HV7 suite) : « Vérifier avant remise » raccordé à l'espace client et aux prestataires (recommandé, courrier, signature).

Stockage local de test, faux prestataires, aucun réseau, aucun modèle. Données fictives (DURAND, MARTIN, DOS-001, example.test).
- Espace client : une version approuvée portant des commentaires Word n'est pas publiée avant vérification ; une réponse contenant une
  mention interne n'est pas envoyée avant vérification ; après validation, le même geste aboutit.
- Prestataire (un document) : refus avant toute réservation et tout appel distant ; l'opération reste « à valider » ; après validation,
  UN envoi. Un document changé depuis la préparation garde sa règle propre (« à revoir »).
- Demande de signature (plusieurs PDF) : vérifiée avant l'envoi à d'autres signataires ; « Je signe » n'est pas concerné.
- Messages et formulaires : message HV7 partout ; source du panneau portée par les formulaires.
"""
import unittest

import test_v56117_signature as TS
import test_v56120_espace_client as TC
import test_v5652 as TX
from test_v56122_hv7 import docx_avec, pdf_avec
from agent import connexions5652 as cx, controle_envoi56122 as C, espace_client56120 as E, signature56117 as sig
from agent.common import Stop
from agent.erreurs5634 import explain

AVOCAT_EC = TC.AVOCAT
AVOCAT_CX = ('avocat@example.test', 'avocat')


def valider_tout(desk, acteur, params, auth=None):
    v = C.vue_inspection(desk, acteur, params, auth)
    m, matter, ref = C._source(desk, acteur, params, auth)
    C.valider(desk, acteur, m, matter, ref, v['empreinte'], [c['cle'] for c in v['constats'] if c['gravite'] != 'info'])
    return v


class EspaceClient(TC.Base):
    def setUp(self):
        super().setUp()
        self.desk.setting(C.REGLAGE, True)          # coupé par le socle des essais de gestion d'avant HV7
        self.nav, self.inv, self.acces = self.client_actif()

    def test_version_annotee_publiee_apres_verification(self):
        doc, ver, _chemin = self.livrable_fichier('Dossiers/DURAND/Conclusions annotées DURAND.docx', docx_avec(commentaires=True))
        with self.assertRaisesRegex(Stop, 'controle_envoi_a_valider'):
            self.publier(self.acces, (doc, ver))
        self.assertFalse(self.desk.db.execute('SELECT 1 FROM ec_publications56120 WHERE acces_id=?', (self.acces['id'],)).fetchone())
        source = {'publication': {'acces': self.acces['id'], 'version_choisie': '%s|%s' % (doc, ver)}}   # forme du formulaire
        v = valider_tout(self.desk, AVOCAT_EC, source)
        self.assertEqual([c['code'] for c in v['constats'] if c['gravite'] == 'bloquant'], ['word_commentaires'])
        self.assertEqual((v['envoi']['canal'], v['envoi']['a']), ('espace_client', [TC.CLIENT_MAIL.lower()]))
        out, _ = self.publier(self.acces, (doc, ver))
        self.assertTrue(out['id'])

    def test_version_propre_sans_question(self):
        doc, ver, _chemin = self.livrable_fichier('Dossiers/DURAND/Conclusions propres DURAND.docx', docx_avec())
        out, _ = self.publier(self.acces, (doc, ver))
        self.assertTrue(out['id'])

    def test_reponse_avec_mention_interne(self):
        b = E.repondre(self.desk, AVOCAT_EC, self.acces['id'], {'texte': 'Bonjour, notre plafond de négociation reste confidentiel.'}, self.cle())
        with self.assertRaisesRegex(Stop, 'controle_envoi_a_valider'):
            E.envoyer_reponse(self.desk, AVOCAT_EC, b['id'], {'version': 1})
        self.assertEqual(self.desk.db.execute('SELECT brouillon FROM ec_messages56120 WHERE id=?', (b['id'],)).fetchone()[0], 1)
        v = valider_tout(self.desk, AVOCAT_EC, {'reponse_client': b['id']})
        self.assertIn('mention_interne', [c['code'] for c in v['constats']])
        self.assertEqual(E.envoyer_reponse(self.desk, AVOCAT_EC, b['id'], {'version': 1})['message'], 'Réponse envoyée dans l’espace du client.')

    def test_message_et_formulaires(self):
        r = E.erreur(Stop('controle_envoi_a_valider'))
        self.assertEqual(r['status'], '409 Conflict')
        self.assertIn('Vérifiez avant remise', r['body'])
        html = E._form_cabinet('acces/x/publier', {}, 'Publier', hv7={'publication': {'acces': 'x', 'version_choisie': '@version_choisie'}})
        self.assertIn('data-hv7="{&quot;publication&quot;', html)


class Prestataire(TX.Base):
    def setUp(self):
        super().setUp()
        self.desk.setting(C.REGLAGE, True)          # coupé par le socle (PDF factices)
        self.view = self.connect('youtrust', caps=('signature.send_approved',))
        cx.test(self.desk, *AVOCAT_CX, self.view['id'])
        self.fake.on('POST', '/v3/signature_requests', {'id': 'sr-1', 'status': 'draft'})
        self.fake.on('POST', '/signature_requests/sr-1/documents', {'id': 'doc-1'})
        self.fake.on('POST', '/signature_requests/sr-1/signers', {'id': 'sg-1'})
        self.fake.on('POST', '/signature_requests/sr-1/activate', {'status': 'ongoing'})

    def preparer(self, contenu):
        (self.root / 'Dossiers/DEMO/Convention.pdf').write_bytes(contenu)
        return cx.prepare_from_form(self.desk, *AVOCAT_CX, {
            'outil': 'signature.preparer', 'matter': TX.MID, 'document': '/Dossiers/DEMO/Convention.pdf', 'title': 'Convention d’honoraires fictive',
            'first_name': 'Alice', 'last_name': 'Fictive', 'email': 'alice@example.test'})

    def appels(self):
        return [c for c in self.fake.calls if c[0] == 'POST' and 'signature_requests' in c[1]]

    def test_propre_un_envoi(self):
        op = self.preparer(pdf_avec())
        self.assertEqual(cx.validate(self.desk, *AVOCAT_CX, op['id'], op['version'])['state'], 'envoyee')

    def test_annote_retenu_avant_reservation_puis_un_envoi(self):
        op = self.preparer(pdf_avec(auteur='Note interne MARTIN', annotation=True))
        with self.assertRaisesRegex(Stop, 'controle_envoi_a_valider'):
            cx.validate(self.desk, *AVOCAT_CX, op['id'], op['version'])
        cur = dict(self.desk.db.execute('SELECT * FROM connexion_ops5652 WHERE id=?', (op['id'],)).fetchone())
        self.assertEqual((cur['state'], cur['version']), ('a_valider', op['version']))       # rien de réservé
        self.assertFalse(self.appels())                                                     # rien de transmis
        v = valider_tout(self.desk, AVOCAT_CX, {'operation': op['id']})
        self.assertEqual((v['envoi']['canal'], v['envoi']['a']), ('signature', ['alice@example.test']))
        self.assertEqual(cx.validate(self.desk, *AVOCAT_CX, op['id'], op['version'])['state'], 'envoyee')
        self.assertEqual(len([c for c in self.appels() if c[1].endswith('/v3/signature_requests')]), 1)

    def test_document_change_garde_sa_regle(self):
        op = self.preparer(pdf_avec())
        (self.root / 'Dossiers/DEMO/Convention.pdf').write_bytes(pdf_avec(annotation=True))
        with self.assertRaisesRegex(Stop, 'document_modifie_depuis_validation'):
            cx.validate(self.desk, *AVOCAT_CX, op['id'], op['version'])

    def test_fiche_porte_la_source_et_message(self):
        op = self.preparer(pdf_avec())
        self.assertIn('data-hv7="{&quot;operation&quot;: &quot;%s&quot;}"' % op['id'], cx.sheet_html(self.desk, '/p', *AVOCAT_CX, op['id']))
        self.assertEqual(explain('controle_envoi_a_revalider'), C.MESSAGES['controle_envoi_a_revalider'])


class Signature(TS.Fichiers):
    def setUp(self):
        super().setUp()
        self.desk.setting(C.REGLAGE, True)
        (self.root / 'Dossiers/DEMO/Convention.pdf').write_bytes(pdf_avec(annotation=True))
        (self.root / 'Dossiers/DEMO/Annexe.pdf').write_bytes(pdf_avec())
        self.connecter_documenso()
        self.fake.on('POST', '/api/v2/envelope/create', {'id': 'envelope_abc123'})
        self.fake.on('POST', '/api/v2/envelope/distribute', {'recipients': []})

    def test_demande_verifiee_avant_envoi(self):
        recap = TS.Documenso.preparer(self)
        donnees = {'demande': recap['demande'], 'version': recap['version'], 'empreinte': recap['empreinte'], 'relu': True}
        with self.assertRaisesRegex(Stop, 'controle_envoi_a_valider'):
            sig.valider(self.desk, None, TS.AVOCAT, donnees)
        self.assertFalse(self.posts('/envelope/create'))
        v = valider_tout(self.desk, TS.AVOCAT, {'signature': recap['demande']})
        self.assertEqual(len(v['envoi']['fichiers']), 2)
        self.assertEqual(v['envoi']['a'], ['anne.durand@example.test', 'paul.martin@example.test'])
        self.assertEqual(sig.valider(self.desk, None, TS.AVOCAT, donnees)['etat'], 'envoyee')
        self.assertEqual(len(self.posts('/envelope/create')), 1)

    def test_je_signe_non_concerne(self):
        recap = sig.preparer(self.desk, None, TS.AVOCAT, {
            'cle': 'cle-signature-moi-01', 'dossier': TX.MID, 'fichiers': self.fichiers('Convention.pdf'), 'prestataire': 'documenso', 'parcours': 'moi',
            'moi': {'prenom': 'Claire', 'nom': 'ZORVAL', 'courriel': 'avocat@example.test'}, 'titre': 'Signature'})
        with self.assertRaisesRegex(Stop, 'controle_envoi_source'):
            C._source(self.desk, TS.AVOCAT, {'signature': recap['demande']})
        self.assertEqual(sig.message('controle_envoi_a_valider'), C.MESSAGES['controle_envoi_a_valider'])


if __name__ == '__main__':
    unittest.main()
