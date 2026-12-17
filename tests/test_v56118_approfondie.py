"""5.6.118 (lots O4 et O5) : recherche approfondie à plusieurs agents pour la mission « conclusions en réponse ».

Six sous-missions découpées par le code sur le parcours CONCLUSIONS (``recherche_approfondie56118`` + ``taches5614``) : analyse de
l'adversaire (fiche fermée C22), analyse de notre dossier (lectures C23, C24 et fiche fermée C25), droit et jurisprudence (C09, question
pseudonymisée enrichie des questions de droit des moyens adverses), recherches complémentaires facultatives (C26 : registres publics sous
la politique de sortie, mode local strict), rédaction (tâches existantes), relecture contradictoire par un agent distinct (C27 : tableau
de couverture, contrôles déterministes). O5 : note de synthèse, projet de questions au client (jamais envoyé), comparaison avec la
version précédente, paragraphes reliés à leurs sources, mode local strict dit. Schémas fermés validés, une seule reprise puis résultat
partiel ; même moteur (file, budget, pause, reprise, annulation, correction ciblée).

Données fictives (DOS-001 « DURAND c. MARTIN », KERVILAC, ZORVAL, example.test) ; faux modèle par schéma ; faux registres ; aucun service
réel contacté.
"""
import json
import unittest
from unittest.mock import patch

from agent import parcours5614, recherche_approfondie56118 as RA, resultat56118 as R, taches5614
from agent.common import Stop
import test_v56118_conclusions as C

SIREN = '999999990'
TEXTE_SECTION = ('Conclusions pour DURAND, demandeur, RG n° 24/01234. Faits et procédure : le contrat (pièce n° 1) et la facture (pièce n° 2) sont produits. '
                 'Discussion : sur la contestation de la facture, l’attestation (pièce n° 4) et le constat (pièce n° 7) y répondent, en application de '
                 'l’article 1231-1 du code civil. PAR CES MOTIFS, condamner MARTIN à payer 3 000 € et aux dépens.')


def _sources(corps):
    return [e['source_id'] for e in corps.get('entrees') or [] if isinstance(e, dict) and e.get('source_id')]


class ModeleApprofondi(C.Modele):
    """Faux modèle : répond aux schémas fermés des sous-missions (fiche adverse, fiche du dossier, relecture) ; le reste comme ``C.Modele``."""
    def __init__(self, fautes=0):
        super().__init__()
        self.fautes = fautes          # nombre de réponses non conformes à rendre d'abord (une reprise permise par appel)
        self.schemas = []

    def complete(self, messages, temperature=0, max_tokens=0, json_schema=None):
        props = (json_schema or {}).get('properties', {})
        corps = json.loads(messages[-1]['content'])
        if 'moyens' in props or 'chronologie' in props or 'couverture' in props:
            self.appels.append(corps)
            self.schemas.append(sorted(props))
            if self.fautes and 'moyens' in props:   # écarts de format visés sur la fiche de l'adversaire seulement
                self.fautes -= 1
                return '{"pretentions": "pas une liste"}'
            premier = json.loads(messages[1]['content'])
            ids = _sources(premier)
            if 'moyens' in props:
                return json.dumps({
                    'pretentions': [{'texte': 'Débouter DURAND de ses demandes', 'source_ids': ids[:1]}],
                    'dispositif': [{'texte': 'Débouter DURAND ; condamner DURAND à 2 000 € au titre de l’article 700 et aux dépens', 'source_ids': ids[:1]}],
                    'moyens': [{'intitule': 'La facture serait contestée', 'resume': 'Le montant facturé ne correspondrait pas aux prestations.', 'nature': 'fond',
                                'question_juridique': 'Preuve de l’exécution d’une prestation facturée (n° 123456789)', 'pieces_invoquees': ['3'], 'source_ids': ids[:1]},
                               {'intitule': 'Prescription de l’action', 'resume': 'L’action serait prescrite.', 'nature': 'fin_de_non_recevoir',
                                'question_juridique': 'Point de départ de la prescription d’une action en paiement', 'pieces_invoquees': [], 'source_ids': ids[:1] + ['source-inventee']}],
                    'fins_de_non_recevoir': [{'texte': 'Prescription', 'fondement': 'Délai de prescription', 'source_ids': ids[:1]}],
                    'exceptions': [],
                    'demandes_chiffrees': [{'objet': 'Frais irrépétibles', 'montant': '2 000 €', 'categorie': 'article_700', 'fondement': 'Frais', 'source_ids': ids[:1]},
                                           {'objet': 'Dépens', 'montant': '', 'categorie': 'depens', 'fondement': '', 'source_ids': ids[:1]}],
                    'pieces_invoquees': [{'numero': '3', 'intitule': 'Courrier de contestation', 'source_ids': ids[:1]}],
                    'pieces_manquantes': [{'numero': '3', 'intitule': 'Courrier de contestation', 'motif': 'non communiquée'}],
                    'parties_adverses': [{'nom': 'KERVILAC SAS', 'qualite': 'défendeur', 'siren': SIREN, 'source_ids': ids[:1]},
                                         {'nom': 'ZORVAL SARL', 'qualite': 'intervenant', 'siren': '888888880', 'source_ids': []}],
                    'summary': 'Deux moyens adverses'})
            if 'chronologie' in props:
                return json.dumps({
                    'chronologie': [{'date': '15/03/2026', 'evenement': 'Facture émise', 'statut': 'etabli', 'source_ids': ids[1:2] or ids[:1]},
                                    {'date': '2026-01-10', 'evenement': 'Signature du contrat', 'statut': 'etabli', 'source_ids': ids[:1]},
                                    {'date': '2026-05', 'evenement': 'Relance orale', 'statut': 'allegue', 'source_ids': []}],
                    'pieces_utiles': [{'numero': '1', 'intitule': 'Contrat de prestation', 'apport': 'Obligations des parties', 'source_ids': ids[:1]}],
                    'points_faibles': [{'texte': 'Aucun bon de livraison signé', 'gravite': 'moyen', 'source_ids': ids[:1]}],
                    'elements_a_demander': [{'question': 'Avez-vous conservé les bons de livraison ?', 'motif': 'Preuve de l’exécution'},
                                            {'question': 'Avez-vous conservé les bons de livraison ?', 'motif': 'doublon'}],
                    'summary': 'Dossier analysé'})
            return json.dumps({'couverture': [{'numero': 1, 'statut': 'repondu', 'passage': 'Discussion', 'observation': 'Répondu par l’attestation'}],
                               'risques': [{'texte': 'La prescription n’est pas discutée', 'gravite': 'eleve'}], 'observations': ['Relu'], 'summary': 'Relecture faite'})
        if 'paragraphes' in props:
            self.appels.append(corps)
            return json.dumps({'titre': str(corps.get('section', 'Section')), 'paragraphes': [{'style': 'texte', 'texte': TEXTE_SECTION, 'source_ids': []}],
                               'a_completer': [], 'summary': 'ok'})
        return super().complete(messages, temperature, max_tokens, json_schema)


class Base(C.Base):
    def setUp(self):
        super().setUp()
        self.modele = ModeleApprofondi()
        p = patch('agent.taches5614._model', side_effect=lambda d, m, r: (self.modele, {'purpose': parcours5614.ROLES[r][1], 'provider': 'faux', 'model': 'faux-' + r}))
        p.start()
        self.addCleanup(p.stop)

    def taches(self, m):
        return {t['code']: t for t in m['tasks']}

    def contenu(self, m, code):
        return self.taches(m)[code]['result']['content']

    def repondre_tout(self, ident, tours=3):
        """Après une correction : le dossier a reçu les pièces produites (décision « sources modifiées » : continuer), la pièce en doute et le
        destinataire RPVA peuvent être redemandés ; chaque question reçoit la même réponse qu'au premier passage."""
        for _ in range(tours):
            m = self.tourner(ident)
            carte = taches5614.carte_resultat(self.desk, ident, C.AVOCAT)
            if not carte['questions']:
                return m
            reponses = {}
            for q in carte['questions']:
                if q['id'].startswith('piece:'):
                    reponses.setdefault(q['decision'], {})[q['id']] = next(s['valeur'] for s in q['suggestions'] if 'signée' in s['libelle'])
                elif q['id'] == 'rpva:destinataire':
                    reponses.setdefault(q['decision'], {})[q['id']] = 'Maître KERVILAC, avocat de MARTIN'
                elif q['id'] == 'choix' and q['genre'] == 'sources_modifiees':
                    reponses.setdefault(q['decision'], {})['choix'] = 'continuer'
            taches5614.repondre_resultat(self.desk, ident, reponses, C.AVOCAT)
        return self.tourner(ident)


class SousMissions(Base):
    def test_six_sous_missions_puis_carte_complete_et_validation(self):
        m, carte = self.jusquau_resultat()
        self.assertEqual(len(m['tasks']), len(parcours5614.CONCLUSIONS))
        by = self.taches(m)
        for code in ('C22', 'C23', 'C24', 'C25', 'C26', 'C27', 'C28'):
            self.assertEqual(by[code]['run_state'], 'terminee', code)
        # 1. fiche de l'adversaire : moyens renumérotés par le code, demandes chiffrées, fin de non-recevoir, source inventée refusée
        fiche = self.contenu(m, 'C22')
        self.assertEqual([x['numero'] for x in fiche['moyens']], [1, 2])
        self.assertEqual({d['categorie'] for d in fiche['demandes_chiffrees']}, {'article_700', 'depens'})
        self.assertEqual(len(fiche['fins_de_non_recevoir']), 1)
        self.assertIn('source-inventee', fiche['sources_refusees'])
        self.assertTrue(any(i['statut'] == 'demande_chiffree' for i in fiche['items']))
        # 2. notre dossier : chronologie triée par date, événement sans source signalé, questions dédoublonnées
        dossier = self.contenu(m, 'C25')
        self.assertEqual([e['evenement'] for e in dossier['chronologie']][:2], ['Signature du contrat', 'Facture émise'])
        self.assertEqual(dossier['sans_source'], 1)
        self.assertEqual(len(dossier['elements_a_demander']), 1)
        # 3. la recherche reçoit les questions de droit des moyens adverses, sans long numéro
        self.assertEqual(by['C09']['result_outcome'], 'bloque')
        # 4. recherches complémentaires : aucun SIREN retrouvé dans une pièce lue → aucune recherche utile (le SIREN du modèle seul ne suffit pas)
        self.assertEqual(self.contenu(m, 'C26')['statut'], 'non_utile')
        # 6. relecture contradictoire : agent distinct, moyen n° 2 absent du tableau → « sans réponse » posé par le code ; contrôles déterministes
        relu = self.contenu(m, 'C27')
        self.assertTrue(relu['redacteur_distinct'])
        self.assertEqual({c['numero']: c['statut'] for c in relu['couverture']}, {1: 'repondu', 2: 'sans_reponse'})
        controles = {c['code']: c for c in relu['controles']}
        self.assertEqual(set(controles), {'couverture', 'chiffres', 'references', 'pieces', 'calendrier', 'correspondance'})
        self.assertEqual(controles['couverture']['statut'], 'ko')
        self.assertEqual(controles['references']['statut'], 'ko')                       # article 1231-1 du code civil : jamais vérifié ici
        self.assertIn('article 1231-1 du code civil', controles['references']['non_verifiees'][0])
        self.assertEqual(controles['pieces']['statut'], 'ko')                           # n° 4 à choisir, n° 7 sans fichier
        self.assertEqual(controles['calendrier']['statut'], 'a_verifier')
        relecteur = [a for a in self.modele.appels if 'moyens_adverses' in a]
        self.assertTrue(relecteur and relecteur[0]['moyens_adverses'][0]['numero'] == 1)
        # O5 : note de synthèse, questions au client (projet), comparaison, paragraphes et sources
        synth = self.contenu(m, 'C28')
        self.assertTrue(synth['note']['choix'] and synth['note']['risques'] and synth['note']['arbitrages'])
        self.assertTrue(any('Prescription' in r['texte'] for r in synth['note']['risques']))
        self.assertEqual(synth['questions_client_etat'], 'projet')
        self.assertFalse(synth['envoye'])
        questions = [q['question'] for q in synth['questions_client']]
        self.assertIn('Avez-vous conservé les bons de livraison ?', questions)
        self.assertTrue(any('Prescription de l’action' in q for q in questions))       # moyen sans réponse → question au client
        comp = synth['comparaisons'][0]
        self.assertTrue(comp['disponible'])
        self.assertGreater(comp['nb_ajouts'], 0)
        self.assertIn('1', comp['pieces_ajoutees'])
        para = synth['paragraphes'][0]
        genres = {s['genre'] for s in para['sources']}
        self.assertTrue({'piece', 'texte'} <= genres, para['sources'])
        self.assertTrue(any('Pièce n° 1 — ' in s['libelle'] for s in para['sources']))
        self.assertTrue(para['reference_non_verifiee'])
        self.assertTrue(any('Droit et jurisprudence' in x for x in synth['non_verifie']))
        self.assertTrue(any('1231-1' in x for x in synth['non_verifie']))
        # carte « Résultat à valider » : éléments, reste à vérifier, section, empreinte
        roles = [e['role'] for e in carte['elements']]
        for role in ('note_synthese', 'questions_client', 'relecture', 'acte_word', 'projet_rpva'):
            self.assertIn(role, roles)
        self.assertTrue(any('Moyen adverse n° 2' in x for x in carte['reste_a_verifier']))
        self.assertTrue(any('jamais envoyé' in x for x in carte['reste_a_verifier']))
        self.assertTrue(any('Pièce(s) adverse(s) invoquée(s)' in x for x in carte['reste_a_verifier']))
        ap = carte['approfondie']
        self.assertEqual(len(ap['couverture']), 2)
        self.assertTrue(ap['note'] and ap['paragraphes'] and ap['comparaisons'])
        self.assertEqual(carte['empreinte'], R.empreinte(carte['elements'], carte['reste_a_verifier']))
        # avancement : six sous-missions, état et sources
        av = RA.avancement(self.desk, m['id'], C.AVOCAT)
        etats = {x['code']: x['etat'] for x in av['liste']}
        self.assertEqual(list(etats), ['adversaire', 'dossier', 'droit', 'complementaires', 'redaction', 'relecture'])
        self.assertEqual(etats['droit'], 'a_verifier')                                  # aucun connecteur : signalé, jamais caché
        self.assertEqual(etats['adversaire'], 'a_verifier')                             # source inventée refusée
        self.assertEqual(etats['complementaires'], 'fait')
        self.assertEqual(etats['relecture'], 'a_verifier')
        dossier_sm = next(x for x in av['liste'] if x['code'] == 'dossier')
        self.assertTrue(any(s['genre'] == 'piece' and s['libelle'].endswith('.pdf') for s in dossier_sm['sources']), dossier_sm['sources'])
        self.assertTrue(all(x['entree'] and x['sortie'] and x['agent'] for x in av['liste']))
        # validation de l'ensemble inchangée : empreinte affichée exigée, rien n'est envoyé
        fait = taches5614.valider_resultat(self.desk, m['id'], carte['empreinte'], '', C.AVOCAT)
        self.assertEqual(fait['etat'], 'validee')
        self.assertFalse(fait['envoye'])
        self.assertEqual(self.envois, [])

    def test_route_carte_porte_l_avancement(self):
        auth = {'origin': 'http://127.0.0.1:8797', 'csrf': 'jeton-csrf'}
        m = self.tourner(self.mission('route-avancement-01')['id'])
        import io
        env = {'REQUEST_METHOD': 'GET', 'HTTP_X_AXIORHUB_USER': C.AVOCAT, 'HTTP_X_AXIORHUB_ROLE': 'avocat', 'HTTP_ORIGIN': 'http://127.0.0.1:8797',
               'CONTENT_LENGTH': '0', 'wsgi.input': io.BytesIO(b'')}
        out = R.api(env, self.desk, auth, '', 'm56118/resultat/carte', {'mission': m['id']}, 'GET')
        self.assertEqual(out['status'], '200 OK')
        lue = json.loads(out['body'])
        self.assertEqual(len(lue['sous_missions']['liste']), 6)
        self.assertIn('budget', lue['sous_missions'])
        self.assertTrue(lue['sous_missions']['echanges'])
        autre = dict(env, HTTP_X_AXIORHUB_USER='autre@example.test')
        self.assertEqual(R.api(autre, self.desk, auth, '', 'm56118/resultat/carte', {'mission': m['id']}, 'GET')['status'], '404 Not Found')

    def test_correction_du_pdf_ne_relance_aucune_sous_mission(self):
        m, carte = self.jusquau_resultat()
        avant = {t['code']: t['artifact'] for t in m['tasks']}
        appels = len(self.modele.appels)
        taches5614.corriger_resultat(self.desk, m['id'], 'pdf', 'Refaire le PDF', C.AVOCAT)
        m = self.tourner(m['id'])
        apres = {t['code']: t['artifact'] for t in m['tasks']}
        for code in ('C22', 'C23', 'C24', 'C25', 'C26', 'C27', 'C28'):
            self.assertEqual(apres[code], avant[code], code)
        self.assertEqual(len(self.modele.appels), appels)
        nouvelle = taches5614.carte_resultat(self.desk, m['id'], C.AVOCAT)
        self.assertIn('note_synthese', [e['role'] for e in nouvelle['elements']])

    def test_correction_des_conclusions_relance_relecture_et_note(self):
        m, carte = self.jusquau_resultat()
        avant = {t['code']: t['artifact'] for t in m['tasks']}
        taches5614.corriger_resultat(self.desk, m['id'], 'acte', 'Répondre au moyen tiré de la prescription', C.AVOCAT)
        m = self.repondre_tout(m['id'])
        apres = {t['code']: t['artifact'] for t in m['tasks']}
        for code in ('C22', 'C25'):
            self.assertEqual(apres[code], avant[code], code)                            # analyses conservées
        for code in ('C27', 'C28'):
            self.assertNotEqual(apres[code], avant[code], code)                         # relues sur la nouvelle version
        synth = self.contenu(m, 'C28')
        self.assertTrue(any(c['precedente'] == 'Version précédente du projet' for c in synth['comparaisons']))


class FormatEtMoteur(Base):
    def test_une_reprise_puis_resultat_conforme(self):
        self.modele.fautes = 1
        m = self.tourner(self.mission('reprise-format-0001')['id'])
        fiche = self.contenu(m, 'C22')
        self.assertEqual(fiche['format']['reprises'], 1)
        self.assertEqual(fiche['format']['en_echec'], 0)
        self.assertEqual([x['numero'] for x in fiche['moyens']], [1, 2])

    def test_deux_ecarts_resultat_partiel_signale_mission_continue(self):
        self.modele.fautes = 2
        m = self.tourner(self.mission('partiel-format-0001')['id'])
        fiche = self.contenu(m, 'C22')
        self.assertTrue(fiche['partiel'])
        self.assertEqual(fiche['etat_sous_mission'], 'a_verifier')
        self.assertEqual(fiche['format']['en_echec'], 1)
        self.assertTrue(fiche['moyens'])                                                # repli sur les moyens déjà extraits (C06)
        self.assertEqual(self.taches(m)['C22']['result_outcome'], 'reserves')
        self.assertEqual(self.taches(m)['C16']['run_state'], 'terminee')                # la mission continue

    def test_schema_ferme_champ_en_trop_refuse(self):
        from agent.qualification56118 import FormatInvalide, valider_schema
        bon = {'couverture': [], 'risques': [], 'observations': [], 'summary': ''}
        valider_schema(bon, RA.RELECTURE)
        with self.assertRaisesRegex(FormatInvalide, 'champ_en_trop'):
            valider_schema(dict(bon, autre=1), RA.RELECTURE)
        with self.assertRaisesRegex(FormatInvalide, 'valeur_hors_liste'):
            valider_schema(dict(bon, couverture=[{'numero': 1, 'statut': 'peut_etre', 'passage': '', 'observation': ''}]), RA.RELECTURE)
        with self.assertRaisesRegex(FormatInvalide, 'champ_absent'):
            valider_schema({'couverture': []}, RA.RELECTURE)

    def test_budget_et_annulation_s_appliquent_aux_sous_missions(self):
        m = taches5614.create(self.desk, {'instruction': C.DEMANDE, 'matter': C.MID, 'parcours': 'conclusions', 'request_key': 'budget-sous-mission-01'.ljust(20, 'x'),
                                          'autonomy': 'suggest', 'approfondie': True}, C.AVOCAT)   # 5.6.123 : recherche approfondie demandée
        row = dict(self.desk.db.execute('SELECT * FROM missions5614 WHERE id=?', (m['id'],)).fetchone())
        row['answers'], row['extra_instructions'] = {}, []
        tache = {'id': '', 'code': 'C22', 'role': 'analyste_faits', 'instruction': 'Fiche fermée des écritures adverses.'}
        self.desk.db.execute("UPDATE missions5614 SET state='active',calls_used=budget_calls WHERE id=?", (m['id'],))
        self.desk.db.commit()
        with self.assertRaises(taches5614.Budget):
            RA.demander(self.desk, row, tache, 'analyse_adverse', {'x': 1}, RA.FICHE_ADVERSE)
        self.desk.db.execute("UPDATE missions5614 SET state='annulee',calls_used=0 WHERE id=?", (m['id'],))
        self.desk.db.commit()
        with self.assertRaisesRegex(Stop, 'mandat_revoque'):
            RA.demander(self.desk, row, tache, 'analyse_adverse', {'x': 1}, RA.FICHE_ADVERSE)
        robuste = RA.EXECUTEURS['analyse_adverse']
        with self.assertRaisesRegex(Stop, 'mandat_revoque'):                             # l'arrêt demandé n'est jamais converti en résultat partiel
            robuste(self.desk, row, {**tache, 'depends_on': []})

    def test_sous_missions_independantes_en_file_ensemble_puis_pause_et_reprise(self):
        m = self.mission('file-parallele-0001')
        ident = m['id']
        for _ in range(2):                                                               # C01 puis C02, un travail à la fois
            job = self.desk.db.execute("SELECT id,args FROM jobs WHERE kind='task5614' AND status='pending' AND json_extract(args,'$.mission')=? ORDER BY id LIMIT 1",
                                       (ident,)).fetchone()
            self.desk.db.execute("UPDATE jobs SET status='done' WHERE id=?", (job['id'],))
            self.desk.db.commit()
            taches5614.perform(self.desk, json.loads(job['args']))
        en_file = {self.desk.db.execute('SELECT code FROM tasks5614 WHERE id=?', (json.loads(r['args'])['task'],)).fetchone()['code']
                   for r in self.desk.db.execute("SELECT args FROM jobs WHERE kind='task5614' AND status='pending' AND json_extract(args,'$.mission')=?", (ident,))}
        self.assertEqual(en_file, {'C03', 'C23', 'C24'})                                 # trois branches indépendantes mises en file ensemble
        taches5614.control(self.desk, {'id': ident, 'action': 'pause', 'reason': 'essai'}, C.AVOCAT)
        self.assertEqual(taches5614.run_pending(self.desk, ident), 0)                     # travaux annulés : rien ne tourne pendant la pause
        taches5614.control(self.desk, {'id': ident, 'action': 'resume'}, C.AVOCAT)
        m = self.tourner(ident)
        self.assertEqual(self.taches(m)['C25']['run_state'], 'terminee')
        self.assertEqual(self.taches(m)['C27']['run_state'], 'terminee')

    def test_journal_des_echanges_pose_sous_la_mission(self):
        from agent import echanges56118
        vu = {}
        f = RA.journalise(lambda d, m, t: vu.setdefault('mission', echanges56118._MISSION.get()) and ({}, 'accepte', [], {}))
        f(self.desk, {'id': 'a' * 32}, {})
        self.assertEqual(vu['mission'], 'a' * 32)
        self.assertEqual(echanges56118._MISSION.get(), '')
        types = {t['type'] for t in parcours5614.CONCLUSIONS} - {'presentation'}   # la présentation peut être enveloppée par un autre parcours
        self.assertTrue(all(getattr(taches5614.EXECUTORS[k], 'journalise56118', False) for k in types))


class Registres(Base):
    """Recherches complémentaires : SIREN lu dans une pièce, registres publics simulés, politique de sortie, mode local strict."""
    def setUp(self):
        super().setUp()
        self.ecrire('Pièces/03 - Extrait KERVILAC.pdf', C.pdf('EXTRAIT fictif KERVILAC SAS', 'SIREN 999 999 990'))
        self.urls = []
        test = self

        class Client:
            def request(self, methode, url, data=None, headers=None, limite=0):
                test.urls.append(url)
                if 'recherche-entreprises' in url:
                    return json.dumps({'results': [{'siren': SIREN, 'nom_complet': 'KERVILAC SAS', 'nom_raison_sociale': 'KERVILAC SAS', 'etat_administratif': 'A',
                                                    'nature_juridique': '5710', 'siege': {'libelle_commune': 'VALBRUNE'}, 'dirigeants': []}], 'total_results': 1}).encode()
                if 'collective' in url:
                    return json.dumps({'total_count': 1, 'results': [{'id': 'A1', 'dateparution': '2026-09-01', 'familleavis': 'collective', 'familleavis_lib': 'Procédures collectives',
                                                                      'typeavis_lib': 'Jugement d’ouverture', 'registre': [SIREN], 'tribunal': 'TC fictif'}]}).encode()
                return json.dumps({'total_count': 0, 'results': []}).encode()
        from agent import registres5688
        p = patch.object(registres5688, 'HTTP_FACTORY', lambda origine: Client())
        p.start()
        self.addCleanup(p.stop)

    def test_siren_lu_dans_une_piece_registres_consultes_sous_la_politique(self):
        politique = []
        with patch('agent.selection_sources5697.local_strict', return_value=False), \
                patch('agent.data_policy5689.exiger', side_effect=lambda *a, **k: politique.append((a[1], a[2])) or {'allowed': True}):
            m = self.tourner(self.mission('registres-essai-0001')['id'])
        comp = self.contenu(m, 'C26')
        self.assertEqual(comp['statut'], 'fait')
        self.assertEqual([r['siren'] for r in comp['registres']], [SIREN])               # le SIREN absent des pièces (888888880) n'est jamais recherché
        self.assertEqual(comp['registres'][0]['procedures_collectives'][0]['type'], 'Jugement d’ouverture')
        self.assertIn('registre-' + SIREN, self.taches(m)['C26']['result']['sources'])
        self.assertTrue(all(('recherche_web', 'registres_publics') == x for x in politique) and politique)
        self.assertTrue(all('888888880' not in u for u in self.urls))
        self.assertIn('non lancée', comp['internet'])

    def test_mode_local_strict_rien_ne_part_et_le_paquet_le_dit(self):
        with patch('agent.selection_sources5697.local_strict', return_value=True), \
                patch('agent.legal_research.research_enabled_mcp', side_effect=Stop('mode_local_strict')):
            m, carte = self.jusquau_resultat()
        self.assertEqual(self.urls, [])
        comp = self.contenu(m, 'C26')
        self.assertEqual(comp['statut'], 'mode_local_strict')
        synth = self.contenu(m, 'C28')
        self.assertTrue(synth['local_strict'])
        self.assertTrue(any('mode local strict' in x for x in synth['non_verifie']))
        self.assertTrue(any(x.startswith('Registres publics') for x in synth['non_verifie']))
        self.assertTrue(any('Mode local strict' in x for x in carte['reste_a_verifier']))
        self.assertTrue(carte['approfondie']['local_strict'])


class Unitaires(unittest.TestCase):
    def test_questions_juridiques_sans_long_numero_et_bornees(self):
        q = RA.questions_juridiques('Répondre.', {'moyens': [{'question_juridique': 'Prescription (dossier 123456789)'}, {'question_juridique': ''}]})
        self.assertIn('Prescription', q)
        self.assertNotIn('123456789', q)
        self.assertEqual(RA.questions_juridiques('Répondre.', {}), 'Répondre.')
        self.assertLessEqual(len(RA.questions_juridiques('x' * 2700, {'moyens': [{'question_juridique': 'q' * 240}] * 3})), 2800)

    def test_references_citees_et_verification(self):
        t = ('Selon l’article 1231-1 du code civil, l’article 700 du code de procédure civile et l’article L. 442-1 du code de commerce '
             '(pourvoi n° 21-12.345).')
        refs = RA.references_citees(t)
        self.assertEqual([r['cle'] for r in refs], ['12311|civil', '700|procedure', 'l4421|commerce', '2112345'])
        verifiees = [{'reference': 'Code civil, article 1231-1'}, {'reference': 'Cass. civ. 1re, n° 21-12.345'}]
        self.assertEqual([bool(RA.reference_verifiee(r, verifiees)) for r in refs], [True, False, False, True])

    def test_comparer_deux_versions(self):
        ancien = 'Le contrat (pièce n° 1) est produit. PAR CES MOTIFS, condamner MARTIN à payer 1 000 €.'
        nouveau = 'Le contrat (pièce n° 1) est produit. La facture (pièce n° 2) aussi. PAR CES MOTIFS, condamner MARTIN à payer 3 000 €.'
        c = RA.comparer(ancien, nouveau, 'Essai')
        self.assertTrue(c['disponible'])
        self.assertEqual(c['pieces_ajoutees'], ['2'])
        self.assertEqual(len(c['demandes_ajoutees']), 1)
        self.assertEqual(len(c['demandes_retirees']), 1)
        self.assertFalse(RA.comparer('', nouveau, 'Essai')['disponible'])

    def test_controles_deterministes(self):
        class FauxDesk:
            class db:
                @staticmethod
                def execute(*a):
                    raise AssertionError('aucune lecture attendue')
        sections = [{'titre': 'Rédiger la discussion', 'contenu': {'text': 'Le prix de 1 000 € est dû (pièce n° 1, pièce n° 9).'}},
                    {'titre': 'Rédiger le dispositif', 'contenu': {'text': 'PAR CES MOTIFS, condamner à payer 1 000 € et 5 000 €.'}}]
        texte = ' '.join(s['contenu']['text'] for s in sections) + ' Selon la lettre officieuse du confrère.'
        bordereau = {'items': [{'numero': 1, 'statut': 'presente'}, {'numero': 3, 'statut': 'presente'}], 'exclues': [{'numero': 5, 'motif': 'correspondance entre avocats'}]}
        with patch.object(RA, '_evenements', return_value=[{'title': 'Clôture de l’instruction', 'starts': '2020-01-15T09:00:00'}]):
            out = {c['code']: c for c in RA.controles_deterministes(FauxDesk, {}, texte, {}, bordereau, {}, {}, sections)}
        self.assertEqual(out['chiffres']['statut'], 'a_verifier')
        self.assertIn('5 000,00 €', out['chiffres']['detail'])
        self.assertEqual(out['pieces']['statut'], 'ko')
        self.assertIn('n° 9', out['pieces']['detail'])
        self.assertIn('n° 2', out['pieces']['detail'])                                   # numérotation non continue
        self.assertEqual(out['calendrier']['statut'], 'ko')
        self.assertEqual(out['correspondance']['statut'], 'ko')
        self.assertEqual(out['references']['statut'], 'ok')

    def test_aucun_envoi_ni_transport_direct_dans_le_module(self):
        from pathlib import Path
        source = (Path(__file__).resolve().parents[1] / 'agent' / 'recherche_approfondie56118.py').read_text(encoding='utf-8')
        for interdit in ('smtplib', 'sendmail', 'urlopen(', 'HTTPConnection(', 'socket.', 'activer_projet', 'portail.confirmer', 'requests.'):
            self.assertNotIn(interdit, source)
        self.assertIn('taches5614', source)
        self.assertNotIn("Model(", source)                                                 # point d'insertion unique : ``taches5614._model``


if __name__ == '__main__':
    unittest.main()
