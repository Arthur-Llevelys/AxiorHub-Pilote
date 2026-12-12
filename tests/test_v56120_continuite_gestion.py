"""5.6.120 (lot PV5) : continuité du travail juridique à la gestion — de bout en bout sur le dossier fictif DOS-001, IA EN PAUSE.

Chaîne : demande (courriel du prospect) → mission Prospect (lettre de mission, PDF joint au brouillon) → accord d'honoraires inscrit au registre
de facturation puis signé (preuve) → mission Conseil (projet sur la trame du cabinet, comparaison) → transmission et version remise conservée
(registre des remises du dossier, preuve) → forfait en jalon prévu, rendu facturable sur décision, facture préparée → émission par l'avocat
(Honoraires et facturation) → règlement → engagements restants. Aucun module nouveau : la carte de la mission lit les registres existants
(``facturation5653``, ``honoraires5697``, ``remises5697``, ``gestion56109``) et un geste par étape passe par leurs services.

Services réels ; stockage simulé, messagerie simulée (faux IMAP, aucun SMTP), conversion PDF simulée. Aucun appel au modèle (patché pour
échouer), aucun travail mis en file, aucune résolution de nom ni connexion hors de 127.0.0.1 / localhost / ::1. Données fictives.
"""
import hashlib
import json
import socket
import unittest
from unittest.mock import patch

import dates_relatives

import test_v56120_modeles_mission as t
from agent import facturation5653 as F, honoraires5697 as HON, modele_docx56109 as M, modeles_mission56120 as MM
from agent.common import Stop

AVOCAT, MID = t.AVOCAT, t.MID
ADMIN = ('cabinet', 'administrateur')
ENTITE = {'nom': 'Cabinet ZORVAL Avocats (fictif)', 'barreau': 'Valbrune', 'adresse_ligne1': '3 place du Palais', 'code_postal': '75001', 'ville': 'Valbrune',
          'pays': 'FR', 'siren': '000010017', 'tva': 'FR00000010017', 'email': 'cabinet@example.test', 'iban': 'FR7600000000000000000000000',
          'regime_cabinet': 'normal', 'categorie_entreprise': 'micro', 'delai_paiement_jours': '30'}
CLIENT = {'nom': 'SAS KERVILAC (fictive)', 'kind': 'professionnel', 'adresse_ligne1': '12 rue des Lilas', 'code_postal': '69001', 'ville': 'Valbrune',
          'country': 'FR', 'siren': '000010025', 'email': 'client@example.test'}
setUpModule, tearDownModule = t.setUpModule, t.tearDownModule


class Chaine(t.Base):
    def setUp(self):
        super().setUp()
        self.desk.setting('missions567:pause', True)                 # IA en pause AVANT le premier geste
        for cible in ('agent.model.Model.ask', 'agent.model.Model.complete', 'agent.ai_gateway.common_completion'):
            p = patch(cible, side_effect=AssertionError('appel au modèle interdit : IA en pause'))
            p.start()
            self.addCleanup(p.stop)
        p = patch('agent.document_projects._dav', return_value=self.nc)   # dépôt des fichiers émis : même stockage simulé
        p.start()
        self.addCleanup(p.stop)
        self.travaux = self.desk.db.execute('SELECT COUNT(*) FROM jobs').fetchone()[0]
        F.save_entity(self.desk, *ADMIN, ENTITE)
        F.save_client(self.desk, *AVOCAT, MID, CLIENT)

    def tearDown(self):
        self.assertEqual(self.desk.db.execute('SELECT COUNT(*) FROM jobs').fetchone()[0], self.travaux, 'un travail IA a été mis en file')
        super().tearDown()

    def suite(self, carte):
        return {e['code']: e for e in carte['modele120']['continuite']['etapes']}

    def geste(self, carte, action, **data):
        return MM.gestion(self.desk, AVOCAT[0], AVOCAT[1], carte['id'], action, data)

    def prospect(self):
        self.cabinet()
        self.modeles_valides()
        c = self.lancer('prospect', context={'mail_key': self.courriel()}, origine='courriel')
        c = self.repondre(c, {'prestation': 'Conditions générales de vente', 'niveau': 'Standard'})
        c = self.retenir_tout(c)
        c = self.completer(c)
        self.assertEqual(c['modele120']['etat'], 'a_valider', [(x['id'], x['etat'], x['message']) for x in c['modele120']['etapes']])
        return MM.valider(self.desk, AVOCAT[0], AVOCAT[1], c['id'], c['modele120']['empreinte'])

    def conseil(self):
        self.nc.add(t.CONTRAT, t.docx_de(t.CLAUSES))
        m = MM.importer_trame_contrat(self.desk, AVOCAT[0], AVOCAT[1], self.cle())
        M.valider(self.desk, AVOCAT[0], AVOCAT[1], {'valider_modele': True}, m['id'], M.modele(self.desk, m['id'])['sha256'], self.cle())
        c = self.lancer('conseil', documents=[t.CONTRAT], instruction='Refonte des CGV de KERVILAC : clause de prix à revoir')
        c = self.retenir_tout(c)
        c = self.repondre(c, {'client_nom': 'SAS KERVILAC', 'position_client': 'Vendeur ou prestataire', 'niveau': 'Standard',
                              'points_prioritaires': 'Pénalités de retard'})
        return self.retenir_tout(c)

    def test_bout_en_bout_de_la_demande_au_reglement_ia_en_pause(self):
        # ------------------------------------------------------------------ 1. demande → mission Prospect → lettre de mission, PDF joint au brouillon
        p = self.prospect()
        s = self.suite(p)
        self.assertEqual([e['code'] for e in p['modele120']['continuite']['etapes']], [c for c, _l in MM.ETAPES_CONTINUITE])
        self.assertEqual((s['demande']['etat'], s['mission']['etat'], s['documents']['etat'], s['transmission']['etat']), ('fait', 'fait', 'fait', 'fait'))
        self.assertIn('courriel reçu', s['demande']['detail'])
        self.assertIn('rien n’est envoyé', s['transmission']['detail'])
        self.assertEqual(s['remise']['etat'], 'sans_objet')
        self.assertEqual(s['accord']['action']['code'], 'accord')            # rupture R1 : l'accord n'existait qu'en fichier
        self.assertEqual(p['modele120']['continuite']['geste']['code'], 'accord')
        honoraires = MM._montant_mission(MM.modele('prospect'), self.mission(p))
        self.assertTrue(honoraires)
        # ------------------------------------------------------------------ 2. accord d'honoraires au registre de facturation, puis signé
        p = self.geste(p, 'accord')
        accord = MM._accord(self.desk, MID)
        self.assertEqual(accord['document']['kind'], 'lettre_mission')
        self.assertEqual(accord['montant_ht_cents'], honoraires)
        textes = accord['document']['snapshot']['textes']
        self.assertIn('Lettre de mission préparée par la mission guidée', textes['livrables'])
        self.assertIn('Forfait de', textes['mode_et_montant_honoraires'])          # ce que la mission sait est repris, jamais ressaisi
        self.assertEqual(self.geste(p, 'accord')['id'], p['id'])
        self.assertEqual(self.desk.db.execute("SELECT COUNT(*) FROM b53_documents WHERE kind='lettre_mission'").fetchone()[0], 1)   # rejoué : aucun doublon
        # rupture R1b (constatée, laissée à l'avocat) : la lettre du registre demande des mentions que la mission ne connaît pas
        s = self.suite(p)
        self.assertEqual(s['accord']['etat'], 'en_cours')
        self.assertIn('À compléter dans Honoraires et facturation', s['accord']['detail'])
        self.assertNotIn('action', s['accord'])
        # l'avocat complète la lettre du registre dans Honoraires et facturation (services existants), puis l'approuve depuis la carte
        doc = F.get(self.desk, accord['id'])
        manquants = {x for x in F._report(self.desk, doc)['variables_manquantes']} - {'signature_avocat', 'signature_client', 'date_acceptation'}
        F.update(self.desk, *AVOCAT, doc['id'], {'textes': {k: 'Mention fictive convenue avec le client (%s)' % k for k in manquants}}, doc['version'])
        s = self.suite(MM.carte_mission(self.desk, p['id'], AVOCAT[0], AVOCAT[1]))
        self.assertEqual(s['accord']['action']['libelle'], 'Approuver l’accord d’honoraires')
        p = self.geste(p, 'accord')
        accord = MM._accord(self.desk, MID)
        self.assertEqual(accord['document']['state'], 'approuve')
        self.assertTrue(accord['numero'])
        s = self.suite(p)
        self.assertEqual((s['accord']['etat'], s['accord']['action']['code']), ('en_cours', 'signature'))
        self.assertTrue(s['accord']['href'].startswith('/facturation?document='))
        with self.assertRaisesRegex(Stop, 'preuve_signature_requise'):
            self.geste(p, 'signature', preuve='')
        p = self.geste(p, 'signature', preuve='Lettre de mission signée reçue par courriel le 9 décembre 2026 (fictif)')
        self.assertEqual(F.convention_qualifiee(self.desk, accord['id'])['etat'], 'signee')
        self.assertEqual(self.suite(p)['accord']['etat'], 'fait')
        # ------------------------------------------------------------------ 3. mission Conseil → documents → version remise conservée (registre des remises)
        c = self.conseil()
        self.assertEqual(self.etape(c, 'remise')['etat'], 'geste')
        s = self.suite(c)
        self.assertEqual(s['accord']['etat'], 'fait')                         # même dossier : l'accord signé suit la mission suivante
        self.assertEqual(s['remise']['etat'], 'a_faire')
        c = MM.avancer(self.desk, AVOCAT[0], AVOCAT[1], c['id'], geste={'remise': {'remise': True, 'preuve': 'Remis au client par courriel le 10 décembre 2026'}})
        m = self.mission(c)
        remise = m['livrables']['version_remise']
        registre = remise['remis']['registre']
        row = self.desk.db.execute('SELECT * FROM remises5697 WHERE id=?', (registre['id'],)).fetchone()
        self.assertEqual((row['matter'], row['etat'], row['canal'], row['destinataire']), (MID, 'transmise', 'courriel', 'client@example.test'))
        self.assertEqual(json.loads(row['fichiers'])[0]['sha256'], remise['sha256'])   # rupture R2 : la même version, au registre des remises
        self.assertIn('Remis au client par courriel', json.loads(row['preuve'])['transmission']['preuve'])
        self.assertEqual(hashlib.sha256(self.nc.files[json.loads(row['fichiers'])[0]['copie']]).hexdigest(), remise['sha256'])
        # ------------------------------------------------------------------ 4. facturation selon l'accord et les diligences
        jalon = self.desk.db.execute('SELECT * FROM jalons5697 WHERE matter=?', (MID,)).fetchone()
        self.assertIsNotNone(jalon, 'rupture R3 : le forfait retenu n’est devenu aucun élément facturable')
        self.assertEqual((jalon['etat'], jalon['montant_ht_cents']), ('prevu', MM._montant_mission(MM.modele('conseil'), m)))
        dil = self.desk.db.execute("SELECT * FROM prefact_diligences56109 WHERE matter=?", (MID,)).fetchone()
        self.assertIsNone(dil['minutes'])                                   # durée inconnue : jamais zéro, jamais facturée d'office
        self.assertEqual(c['modele120']['etat'], 'a_valider', [(x['id'], x['etat'], x['message']) for x in c['modele120']['etapes']])
        s = self.suite(c)
        self.assertEqual((s['remise']['etat'], s['facturation']['etat'], s['facturation']['action']['code']), ('fait', 'a_faire', 'jalon_atteint'))
        self.assertIn('durée à compléter', s['facturation']['detail'])
        c = self.geste(c, 'jalon_atteint')
        self.assertEqual(self.suite(c)['facturation']['action']['code'], 'facture')
        c = self.geste(c, 'facture')
        s = self.suite(c)
        self.assertEqual(s['facturation']['etat'], 'en_cours')
        brouillon_id = s['facturation']['href'].split('document=')[1]
        self.assertEqual(self.geste(c, 'facture')['id'], c['id'])
        self.assertEqual(self.desk.db.execute("SELECT COUNT(*) FROM b53_documents WHERE kind='facture'").fetchone()[0], 1)   # rejoué : une facture
        brouillon = F.get(self.desk, brouillon_id)
        self.assertEqual(brouillon['snapshot']['totaux']['ht_cents'], jalon['montant_ht_cents'])
        self.assertEqual(s['reglement']['etat'], 'a_faire')
        # ------------------------------------------------------------------ 5. émission par l'avocat (Honoraires et facturation), règlement
        appr = F.approve(self.desk, *AVOCAT, brouillon['id'], brouillon['version'])
        facture = F.issue(self.desk, *AVOCAT, appr['id'], self.cle())
        c = MM.carte_mission(self.desk, c['id'], AVOCAT[0], AVOCAT[1])
        s = self.suite(c)
        self.assertEqual(s['facturation']['etat'], 'fait')
        self.assertIn(facture['number'], s['facturation']['detail'])
        self.assertEqual(s['reglement']['etat'], 'a_faire')
        self.assertIn('reste dû', s['reglement']['detail'])
        self.assertIn('Facture %s non réglée.' % facture['number'], c['modele120']['continuite']['engagements'])
        ttc = facture['snapshot']['totaux']['ttc_cents']
        F.record_payment(self.desk, *AVOCAT, facture['id'], '%d.%02d' % divmod(ttc, 100), dates_relatives.aujourdhui_cabinet().isoformat(), 'virement', 'VIR-KERVILAC-1')
        c = MM.carte_mission(self.desk, c['id'], AVOCAT[0], AVOCAT[1])
        s = self.suite(c)
        self.assertEqual(s['reglement']['etat'], 'fait')
        # ------------------------------------------------------------------ 6. engagements restants
        engagements = c['modele120']['continuite']['engagements']
        self.assertFalse([x for x in engagements if 'non réglée' in x])
        self.assertTrue(any('diligence(s) de préfacturation' in x for x in engagements), engagements)
        self.assertTrue(any('Faire le point avec le client' in x for x in engagements), engagements)
        reste = honoraires - jalon['montant_ht_cents']
        self.assertEqual(any('Reste à facturer sur l’accord' in x for x in engagements), reste > 0, engagements)
        # ------------------------------------------------------------------ 7. rien d'envoyé, une seule identité de dossier
        self.assertFalse([x for x in t.FakeIMAP.log if x[0] == 'APPEND' and x[1] != 'Drafts'])
        self.assertFalse(t.FakeIMAP.folders.get('Sent'))
        self.assertEqual({MID}, {r[0] for r in self.desk.db.execute('SELECT DISTINCT matter FROM b53_documents')} |
                         {r[0] for r in self.desk.db.execute('SELECT DISTINCT matter FROM remises5697')} | {r[0] for r in self.desk.db.execute('SELECT DISTINCT matter FROM jalons5697')})

    def test_route_gestion_messages_lisibles_et_gestes_refuses_hors_ordre(self):
        p = self.prospect()
        out = self.appel_gestion(p, 'inconnu')
        self.assertEqual((out['status'][:3], out['json']['error']), ('422', 'geste_gestion_inconnu'))
        self.assertEqual(out['json']['message'], MM.MESSAGES['geste_gestion_inconnu'])
        out = self.appel_gestion(p, 'signature', preuve='Signée')
        self.assertEqual(out['json']['error'], 'accord_absent')
        out = self.appel_gestion(p, 'jalon_atteint')
        self.assertEqual(out['json']['error'], 'jalon_absent')
        out = self.appel_gestion(p, 'accord')
        self.assertTrue(out['status'].startswith('200'), out['json'])
        suite = {e['code']: e for e in out['json']['modele120']['continuite']['etapes']}
        self.assertEqual(suite['accord']['etat'], 'en_cours')
        self.assertTrue(suite['accord']['href'].startswith('/facturation?document='))

    def test_assistant_sans_droit_de_facturation_voit_la_suite_sans_montant(self):
        p = self.prospect()
        self.geste(p, 'accord')
        with patch.object(MM, '_voit_finances', return_value=False):
            c = MM.carte_mission(self.desk, p['id'], AVOCAT[0], AVOCAT[1])
        texte = json.dumps(c['modele120']['continuite'], ensure_ascii=False)
        self.assertNotIn('€', texte)
        self.assertEqual(self.suite(c)['accord']['etat'], 'en_cours')

    def appel_gestion(self, carte, action, **data):
        import io
        corps = json.dumps({'id': carte['id'], 'action': action, **data}).encode()
        env = {'HTTP_ORIGIN': 'https://cabinet.example.test', 'HTTP_X_CSRF_TOKEN': 'jeton', 'CONTENT_LENGTH': str(len(corps)), 'CONTENT_TYPE': 'application/json',
               'wsgi.input': io.BytesIO(corps), 'REQUEST_METHOD': 'POST'}
        with patch('agent.web567.actor', return_value=AVOCAT):
            out = MM.api(env, self.desk, {'origin': 'https://cabinet.example.test', 'csrf': 'jeton'}, '/p', MM.PREFIXE + 'gestion', {}, 'POST')
        out['json'] = json.loads(out['body'])
        return out


if __name__ == '__main__':
    unittest.main()
