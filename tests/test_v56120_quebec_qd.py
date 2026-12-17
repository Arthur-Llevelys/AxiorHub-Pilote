"""5.6.120 (lot QD) : version Québec — renseignements personnels (Q7, Loi 25), sources du droit (Q5), registres des entreprises (Q6), langue (Q9).

Données fictives seulement : DURAND, MARTIN, DOS-001, KERVILAC, ZORVAL, example.test ; Québec : NEQ ``1100000000``, téléphone ``514 555-0100``,
code postal ``H0H 0H0``. Aucun service réel : toute connexion de socket échoue et toute résolution de nom hors de 127.0.0.1, localhost et ::1
lève une erreur ; CanLII n'est jamais joint (faux transport en mémoire dont on relit ce qu'il a reçu)."""
from datetime import date, timedelta
import io
import json
import socket
import unittest
import uuid
from unittest.mock import patch

import dates_relatives

from agent import data_policy5689 as dp, langue56120 as L, loi25_56120 as Q, registres_qc56120 as R, sources_qc56120 as S
from agent.common import Stop
import test_v56120_juridiction as TJ
import test_v5697_dossiers as T

ORIGINE, JETON = T.ORIGINE, T.JETON
_LOCAUX = ('127.0.0.1', 'localhost', '::1')
_vraie_resolution = socket.getaddrinfo


def _resolution_bornee(host, *a, **k):
    if str(host) not in _LOCAUX:
        raise AssertionError('résolution de nom interdite dans les essais : %s' % host)
    return _vraie_resolution(host, *a, **k)


def setUpModule():
    global _p_dns
    T.setUpModule()
    _p_dns = patch.object(socket, 'getaddrinfo', _resolution_bornee)
    _p_dns.start()


def tearDownModule():
    _p_dns.stop()
    T.tearDownModule()


def cle():
    return uuid.uuid4().hex


class Base(TJ.Base):
    def setUp(self):
        super().setUp()
        Q._PRETS.clear()
        R._PRETS.clear()

    def quebec(self):
        self.droit_cabinet('CA-QC')

    def efvp(self, fournisseur='openai', usages=('ia',), lieu='hors_canada', conclusion='adequate', signer=True, role='administrateur', **extra):
        data = {'cle': cle(), 'version': 0, 'fournisseur': fournisseur, 'fournisseur_nom': fournisseur.upper(), 'finalite': 'Rédaction de projets à partir '
                'd’extraits pseudonymisés.', 'usages': {u: True for u in usages}, 'pays_traitement': 'États-Unis', 'pays_stockage': 'États-Unis',
                'lieu': lieu, 'sous_traitants': 'aucun', 'regime_juridique': 'Régime appréciée : accès des autorités possible, recours limités.',
                'donnees': {'extraits_dossiers': True}, 'sensibilite': 'moyenne', 'conservation_fournisseur': '30 jours', 'entrainement': 'non',
                'mesures': {'pseudonymisation': True, 'apercu': True}, 'conclusion': conclusion, 'signataire': 'Me Claire DURAND, avocate', 'signer': signer}
        data.update(extra)
        return Q.enregistrer_efvp(self.desk, 'claire@example.test', role, data)

    def entente(self, fournisseur='openai', efvp_id='', statut='active', echeance=''):
        return Q.enregistrer_entente(self.desk, 'cabinet', 'administrateur', {'cle': cle(), 'version': 0, 'fournisseur': fournisseur, 'objet': 'communication_hors_quebec',
                                                                           'reference': 'Dossier ZORVAL / entente signée.pdf', 'signee_le': '2026-12-01',
                                                                           'echeance': echeance, 'efvp': efvp_id, 'statut': statut,
                                                                           'clauses': {'confidentialite': True, 'non_conservation': True}})

    def flux(self, fournisseur='openai', usage='ia', decision='autorise'):
        return Q.decider_flux(self.desk, 'cabinet', 'administrateur', {'cle': cle(), 'version': 0, 'fournisseur': fournisseur, 'usage': usage, 'decision': decision})

    def evaluer(self, outil='llm', destination='openai', **k):
        return dp.evaluer(self.desk.c, outil, destination, **k)

    def appel25(self, route, data=None, role='administrateur', owner='cabinet', args=None):
        corps = json.dumps(data or {}).encode()
        methode = 'GET' if data is None else 'POST'
        env = {'HTTP_X_AXIORHUB_USER': owner, 'HTTP_X_AXIORHUB_ROLE': role, 'HTTP_ORIGIN': ORIGINE, 'HTTP_X_CSRF_TOKEN': JETON,
               'CONTENT_TYPE': 'application/json', 'CONTENT_LENGTH': str(len(corps)), 'wsgi.input': io.BytesIO(corps), 'REQUEST_METHOD': methode}
        out = Q.api(env, self.desk, {'origin': ORIGINE, 'csrf': JETON}, '/p', Q.PREFIXE + route, args or {}, methode)
        corps = out['body'] if isinstance(out['body'], (bytes, bytearray)) else out['body'].encode()
        return out['status'][:3], (json.loads(corps) if out['kind'].startswith('application/json') else corps.decode())


# ================================================================================================ Q7 : IA externe et EFVP
class ActivationIA(Base):
    def activer(self, pid='openai'):
        from agent.ai_gateway import save_provider
        return save_provider(self.desk, pid, 'openai', '', 'gpt-fictif-1', api_key='sk-fictif-cle-essai-abc', enabled=True, allow_external=True)

    def test_cabinet_quebecois_ia_externe_refusee_sans_efvp(self):
        self.quebec()
        with self.assertRaises(Stop) as ex:
            self.activer()
        self.assertEqual(str(ex.exception), 'loi25_efvp_requise')
        from agent.erreurs5634 import explain
        self.assertIn('évaluation des facteurs relatifs à la vie privée', explain('loi25_efvp_requise'))
        self.assertNotIn('openai', self.desk.c.get('ai_providers') or {})

    def test_brouillon_ou_conclusion_inadequate_ne_suffit_pas(self):
        self.quebec()
        self.efvp(signer=False)
        with self.assertRaises(Stop):
            self.activer()
        self.efvp(conclusion='inadequate')
        with self.assertRaises(Stop):
            self.activer()

    def test_efvp_signee_et_favorable_permet_l_activation_puis_revocation(self):
        self.quebec()
        ev = self.efvp()
        self.assertEqual(ev['statut'], 'signee')
        self.assertEqual(len(ev['empreinte']), 64)
        self.assertTrue(self.activer()['enabled'])
        Q.revoquer_efvp(self.desk, 'cabinet', 'administrateur', {'cle': cle(), 'id': ev['id'], 'motif': 'Sous-traitant hors Canada ajouté.'})
        with self.assertRaises(Stop):
            self.activer('openai')

    def test_efvp_pour_un_autre_fournisseur_ne_vaut_pas(self):
        self.quebec()
        self.efvp(fournisseur='mistral')
        with self.assertRaises(Stop):
            self.activer('openai')

    def test_cabinet_francais_inchange(self):
        self.assertTrue(self.activer()['enabled'])

    def test_chatgpt_abonnement_aussi_controle(self):
        self.quebec()
        from agent import chatgpt5662
        with patch.object(chatgpt5662, 'account', return_value={'etat': 'connecte', 'plan': 'plus'}):
            with self.assertRaises(Stop) as ex:
                chatgpt5662.save_provider(self.desk, 'cabinet', 'gpt-fictif', True, True)
        self.assertEqual(str(ex.exception), 'loi25_efvp_requise')


class GuideEFVP(Base):
    def test_signature_exige_les_reponses_du_guide(self):
        self.quebec()
        with self.assertRaises(Q.Invalide) as ex:
            self.efvp(finalite='', sous_traitants='', regime_juridique='', mesures={})
        self.assertTrue({'finalite', 'sous_traitants', 'regime_juridique', 'mesures'} <= set(ex.exception.champs))

    def test_lieu_inconnu_ne_conclut_pas_a_une_protection_adequate(self):
        self.quebec()
        with self.assertRaises(Q.Invalide) as ex:
            self.efvp(lieu='inconnu')
        self.assertIn('conclusion', ex.exception.champs)

    def test_renseignements_sensibles_jamais_faible(self):
        self.quebec()
        with self.assertRaises(Q.Invalide) as ex:
            self.efvp(donnees={'sante': True}, sensibilite='faible')
        self.assertIn('sensibilite', ex.exception.champs)

    def test_signee_figee_et_revision(self):
        self.quebec()
        ev = self.efvp()
        with self.assertRaises(Stop) as ex:
            self.efvp(id=ev['id'], version=ev['version'], finalite='Autre finalité')
        self.assertEqual(str(ex.exception), 'loi25_efvp_signee_figee')
        rev = self.efvp(remplace=ev['id'], finalite='Révision : OCR ajouté.', usages=('ia', 'ocr'))
        self.assertEqual(Q.efvp(self.desk, ev['id'])['statut'], 'remplacee')
        self.assertEqual(Q.efvp_favorable(self.desk, 'openai', 'ocr')['id'], rev['id'])
        md = Q.efvp_markdown(self.desk, rev['id'])
        self.assertIn('Étape 5', md)
        self.assertIn(rev['empreinte'], md)

    def test_profil_francais_refuse_les_registres(self):
        with self.assertRaises(Stop) as ex:
            self.efvp()
        self.assertEqual(str(ex.exception), 'loi25_profil_non_quebecois')

    def test_guide_par_l_api_et_droits(self):
        self.quebec()
        statut, corps = self.appel25('guide', role='avocat', owner=TJ.AVOCATE[0])
        self.assertEqual(statut, '200')
        self.assertEqual([x['etape'] for x in corps['etapes']], [1, 2, 3, 4, 5])
        self.assertEqual(self.appel25('etat', role='assistant')[0], '403')
        self.assertEqual(self.appel25('flux', {'cle': cle()}, role='avocat', owner=TJ.AVOCATE[0])[0], '403')
        statut, corps = self.appel25('efvp', {'cle': cle(), 'version': 0, 'fournisseur': 'openai'}, role='avocat', owner=TJ.AVOCATE[0])
        self.assertEqual((statut, corps['statut']), ('200', 'brouillon'))
        statut, corps = self.appel25('efvp', {'cle': cle(), 'version': 0, 'fournisseur': 'openai', 'signer': True}, role='avocat', owner=TJ.AVOCATE[0])
        self.assertEqual(statut, '422')
        self.assertIn('champs', corps)
        statut, texte = self.appel25('efvp-export', role='avocat', owner=TJ.AVOCATE[0], args={'id': Q.evaluations(self.desk)[0]['id']})
        self.assertEqual(statut, '200')
        self.assertIn('Évaluation des facteurs relatifs à la vie privée', texte)


# ================================================================================================ Q7 : flux (data_policy5689) et art. 17
class Flux(Base):
    def test_flux_externe_ferme_sans_examen_pour_cabinet_quebecois(self):
        self.assertTrue(self.evaluer()['allowed'])                      # cabinet français : rien ne change
        self.quebec()
        d = self.evaluer()
        self.assertFalse(d['allowed'])
        self.assertIn('loi25_flux_non_examine', d['denial_reasons'])
        with self.assertRaises(Stop) as ex:
            dp.exiger(self.desk.c, 'ocr', 'service_ocr_fictif')
        self.assertEqual(str(ex.exception), 'loi25_flux_non_examine')
        self.assertTrue(self.evaluer(destination='ollama')['allowed'])  # le modèle local n'est jamais concerné

    def test_ailleurs_au_canada_exige_aussi_l_entente_art_17(self):
        self.quebec()
        ev = self.efvp(lieu='canada')
        with self.assertRaises(Q.Invalide) as ex:
            self.flux()
        self.assertIn('entente', ex.exception.champs)
        self.assertFalse(self.evaluer()['allowed'])
        ent = self.entente(efvp_id=ev['id'])
        self.assertTrue(self.flux()['ouvert'])
        self.assertTrue(self.evaluer()['allowed'])
        Q.enregistrer_entente(self.desk, 'cabinet', 'administrateur', {'cle': cle(), 'version': ent['version'], 'id': ent['id'], 'fournisseur': 'openai',
                                                                      'objet': 'communication_hors_quebec', 'reference': 'x', 'signee_le': '2026-12-01',
                                                                      'statut': 'terminee'})
        self.assertIn('loi25_entente_requise', self.evaluer()['denial_reasons'])

    def test_entente_echue_ferme_le_flux(self):
        self.quebec()
        ev = self.efvp()
        self.entente(efvp_id=ev['id'], echeance=(dates_relatives.aujourdhui_cabinet() + timedelta(days=1)).isoformat())
        self.flux()
        self.assertTrue(self.evaluer()['allowed'])
        with patch.object(Q, '_aujourdhui', return_value=(dates_relatives.aujourdhui_cabinet() + timedelta(days=5)).isoformat()):
            self.assertEqual(Q.etat_flux(self.desk, 'openai', 'ia'), (False, 'loi25_entente_requise'))
            self.assertEqual(Q.motif_sortie(self.desk.c['state_dir'], 'llm', 'openai'), 'loi25_entente_requise')

    def test_au_quebec_sans_entente_et_usage_non_couvert(self):
        self.quebec()
        self.efvp(fournisseur='hebergeur_qc', lieu='quebec', usages=('ia',), regime_juridique='')
        self.assertTrue(self.flux('hebergeur_qc')['ouvert'])
        self.assertTrue(self.evaluer(destination='hebergeur_qc')['allowed'])
        with self.assertRaises(Q.Invalide) as ex:
            self.flux('hebergeur_qc', 'ocr')
        self.assertIn('efvp', ex.exception.champs)
        self.assertIn('loi25_flux_non_examine', self.evaluer('ocr', 'hebergeur_qc')['denial_reasons'])

    def test_revocation_ferme_le_flux_et_fermer_est_toujours_possible(self):
        self.quebec()
        ev = self.efvp(lieu='quebec', regime_juridique='')
        self.flux()
        self.assertTrue(self.evaluer()['allowed'])
        Q.revoquer_efvp(self.desk, 'cabinet', 'administrateur', {'cle': cle(), 'id': ev['id'], 'motif': 'Contrat résilié.'})
        self.assertIn('loi25_efvp_non_signee', self.evaluer()['denial_reasons'])
        self.assertFalse(self.flux(decision='ferme')['ouvert'])

    def test_flux_sans_renseignement_et_recherche_publique_generique(self):
        self.quebec()
        self.assertTrue(self.evaluer('mise_a_jour', 'depot_mises_a_jour')['allowed'])
        dp.enregistrer_prestataire(self.desk, {'id': 'source_publique_fictive', 'admis': True, 'public': True, 'hote': 'source.example.test'}, 'cabinet')
        self.assertTrue(self.evaluer('recherche_web', 'source_publique_fictive', requete='prescription extinctive trois ans')['allowed'])
        refus = self.evaluer('recherche_web', 'source_publique_fictive', labels=('dossier',))
        self.assertIn('loi25_flux_non_examine', refus['denial_reasons'])

    def test_registre_illisible_ferme_pour_le_quebec(self):
        self.quebec()
        self.assertEqual(Q.motif_sortie(self.desk.c['state_dir'], 'llm', 'openai'), 'loi25_flux_non_examine')


# ================================================================================================ Q7 : incidents, demandes, gouvernance, conservation
class Registres25(Base):
    def test_incident_serieux_ne_se_clot_pas_sans_avis(self):
        self.quebec()
        base = {'cle': cle(), 'version': 0, 'connu_le': '2026-12-02', 'description': 'Courriel envoyé au mauvais destinataire (dossier DOS-001).',
                'risque': 'serieux', 'statut': 'clos'}
        with self.assertRaises(Q.Invalide) as ex:
            Q.enregistrer_incident(self.desk, 'cabinet', 'administrateur', base)
        self.assertIn('avis_cai_le', ex.exception.champs)
        r = Q.enregistrer_incident(self.desk, 'cabinet', 'administrateur', dict(base, statut='ouvert'))
        self.assertTrue(r['alerte_avis'])
        self.assertEqual(r['numero'], 'INC-%d-001' % dates_relatives.aujourdhui_cabinet().year)
        self.assertTrue(any('Incident' in x for x in Q.a_faire(self.desk)))
        r = Q.enregistrer_incident(self.desk, 'cabinet', 'administrateur', dict(base, cle=cle(), id=r['id'], version=r['version'], avis_cai_le='2026-12-03',
                                                                              avis_personnes_le='2026-12-03'))
        self.assertEqual((r['statut'], r['numero']), ('clos', 'INC-%d-001' % dates_relatives.aujourdhui_cabinet().year))
        journal = json.dumps([dict(x) for x in self.desk.db.execute("SELECT data FROM audit WHERE action='loi25_56120_incident'")])
        self.assertNotIn('mauvais destinataire', journal)

    def test_clore_exige_l_evaluation_du_risque(self):
        self.quebec()
        with self.assertRaises(Q.Invalide) as ex:
            Q.enregistrer_incident(self.desk, 'cabinet', 'administrateur', {'cle': cle(), 'connu_le': '2026-12-02', 'description': 'x', 'statut': 'clos'})
        self.assertIn('risque', ex.exception.champs)

    def test_demande_d_acces_echeance_30_jours_et_retard(self):
        self.quebec()
        r = Q.enregistrer_demande(self.desk, 'cabinet', 'administrateur', {'cle': cle(), 'type': 'acces', 'recue_le': '2026-10-01', 'reference': 'DOS-001 / D1'})
        self.assertEqual(r['echeance'], '2026-10-31')
        self.assertTrue(r['en_retard'])
        self.assertTrue(any('DEM-' in x for x in Q.a_faire(self.desk)))
        with self.assertRaises(Q.Invalide):
            Q.enregistrer_demande(self.desk, 'cabinet', 'administrateur', {'cle': cle(), 'type': 'acces', 'recue_le': '2026-10-01', 'reference': 'x', 'statut': 'repondue'})

    def test_gouvernance_responsable_obligatoire_et_conflit(self):
        with self.assertRaises(Q.Invalide):
            Q.enregistrer_gouvernance(self.desk, 'cabinet', 'administrateur', {'cle': cle(), 'version': 0})
        g = Q.enregistrer_gouvernance(self.desk, 'cabinet', 'administrateur', {'cle': cle(), 'version': 0, 'responsable_nom': 'Me Claire DURAND',
                                                                             'responsable_courriel': 'vie.privee@example.test', 'hebergement_lieu': 'quebec'})
        self.assertEqual(g['version'], 1)
        with self.assertRaises(Stop) as ex:
            Q.enregistrer_gouvernance(self.desk, 'cabinet', 'administrateur', {'cle': cle(), 'version': 0, 'responsable_nom': 'Me MARTIN'})
        self.assertEqual(str(ex.exception), 'loi25_version_perimee')
        with self.assertRaises(Stop):
            Q.enregistrer_gouvernance(self.desk, 'claire@example.test', 'avocat', {'cle': cle(), 'version': 1, 'responsable_nom': 'Me MARTIN'})

    def test_conservation_quebec_sept_ans_france_inchangee(self):
        from agent import conservation56113 as C
        self.assertEqual(C.reglage(self.desk)['durees']['dossiers'], 5 * C.ANNEE)
        self.quebec()
        self.assertEqual(C.reglage(self.desk)['durees']['dossiers'], 7 * C.ANNEE)

    def test_tables_declarees_a_l_export_sans_secret(self):
        from agent import export5688
        self.quebec()
        Q.ensure_schema(self.desk)
        R.ensure_schema(self.desk)
        exportees = {t[2] for t in export5688.tables_exportees()}
        for table in Q.TABLES + ('registres_qc56120_constats',):
            self.assertIn(table, exportees)
            colonnes = [r[1] for r in self.desk.db.execute('PRAGMA table_info(%s)' % table)]
            self.assertFalse([c for c in colonnes if export5688.CLE_SECRETE.search(c)], table)

    def test_vue_confidentialite_quebec_et_france(self):
        html = Q.section_html(self.desk, '/p', 'administrateur')
        self.assertIn('data-l25-profil="FR"', html)
        self.assertNotIn('l25-guide', html)
        self.quebec()
        html = Q.section_html(self.desk, '/p', 'administrateur')
        for morceau in ('Où sont les données', 'Restrictions appliquées', 'Flux examinés et autorisés', 'data-l25-restriction="ia"',
                        'data-l25-restriction="ocr"', 'data-l25-restriction="transcription"', 'data-l25-restriction="sauvegarde"',
                        'Étape 1 sur 5', 'Registre des incidents', 'Demandes d’accès', 'obligations européennes restent applicables'):
            self.assertIn(morceau, html)
        self.assertIn('Local seulement', html)
        self.assertNotRegex(Q.section_html(self.desk, '/p', 'assistant'), r'<form(?![^>]*data-vpca-chercher)')   # 5.6.123 : vie privée Canada activée ; seule sa recherche (consultation) est proposée


# ================================================================================================ Q5 : sources du droit
class FauxHTTP:
    appels = []

    def __init__(self, url):
        self.url = url

    def request(self, method, target, data, headers, limit):
        FauxHTTP.appels.append((method, target))
        return json.dumps({'caseDatabases': [{'databaseId': 'qcca'}]}).encode()


class Sources(Base):
    def setUp(self):
        super().setUp()
        FauxHTTP.appels = []

    def test_legisquebec_liens_seulement_fonds_ferme(self):
        from agent import fonds_caqc5697
        self.assertFalse(fonds_caqc5697.SYNC_QUALIFIEE)
        self.assertTrue(S.fonds_quebec_ferme())
        with self.assertRaises(Stop):
            fonds_caqc5697.urls_document('CCQ-1991')
        self.assertEqual(S.mode_effectif(self.desk, 'legisquebec'), 'liens')
        self.assertEqual(S.lien_legisquebec('CCQ-1991', '1457'), 'https://www.legisquebec.gouv.qc.ca/fr/document/lc/CCQ-1991#se:1457')
        self.assertEqual(S.lien_legisquebec('C-25.01', '83', 'en'), 'https://www.legisquebec.gouv.qc.ca/en/document/cs/C-25.01#se:83')
        with self.assertRaises(Stop):
            S.lien_legisquebec('DURAND c. MARTIN')

    def test_canlii_liens_seulement_aucun_texte_libre_dans_l_adresse(self):
        self.assertEqual(S.mode_effectif(self.desk, 'canlii'), 'liens')
        self.assertEqual(S.lien_canlii('2024 QCCA 123'), 'https://www.canlii.org/fr/#search/text=2024%20QCCA%20123')
        for texte in ('DURAND contre MARTIN', '2024 QCCA 123 DURAND', '514 555-0100'):
            with self.assertRaises(Stop):
                S.lien_canlii(texte)

    def test_cle_canlii_absente_donc_aucun_appel(self):
        from agent.adaptateurs5652 import CanLII, Context
        self.assertFalse(S.cle_canlii(self.desk))
        with self.assertRaises(Stop) as ex:
            S.exiger_cle_canlii(self.desk)
        self.assertEqual(str(ex.exception), 'cle_canlii_absente')
        adaptateur = CanLII(Context('ca_canlii', 'production', {}, lambda n: '', None, None, FauxHTTP))
        for appel in (adaptateur.identity, lambda: adaptateur.cap_decisions_metadonnees({'sonde': True}), lambda: adaptateur.cap_textes_metadonnees({})):
            with self.assertRaises(Stop) as ex:
                appel()
            self.assertEqual(str(ex.exception), 'cle_canlii_absente')
        self.assertEqual(FauxHTTP.appels, [])
        self.assertIn('data-sqc-canlii="0"', S.section_html(self.desk, '/p', 'administrateur'))

    def test_cle_canlii_rangee_au_coffre_jamais_affichee(self):
        secret = 'CLEFICTIVE' + uuid.uuid4().hex[:12]
        with self.assertRaises(Stop):
            S.enregistrer_cle_canlii(self.desk, 'claire@example.test', 'avocat', {'cle_canlii': secret})
        with self.assertRaises(Stop):
            S.enregistrer_cle_canlii(self.desk, 'cabinet', 'administrateur', {'cle_canlii': 'x y'})
        S.enregistrer_cle_canlii(self.desk, 'cabinet', 'administrateur', {'cle_canlii': secret})
        self.assertTrue(S.cle_canlii(self.desk))
        self.assertEqual(S.mode_effectif(self.desk, 'canlii'), 'api_metadonnees')
        html = S.section_html(self.desk, '/p', 'administrateur')
        self.assertNotIn(secret, html)
        self.assertNotIn(secret, json.dumps([tuple(r) for r in self.desk.db.execute('SELECT * FROM audit')], default=str))
        self.assertNotIn(secret, json.dumps([tuple(r) for r in self.desk.db.execute('SELECT * FROM settings')], default=str))
        from agent.adaptateurs5652 import CanLII, Context
        adaptateur = CanLII(Context('ca_canlii', 'production', {}, lambda n: secret, None, None, FauxHTTP))
        adaptateur.identity()
        self.assertEqual(len(FauxHTTP.appels), 1)                       # faux transport en mémoire : rien n'a quitté le poste
        self.assertTrue(FauxHTTP.appels[0][1].startswith('https://api.canlii.org/v1/caseBrowse/fr/'))

    def test_references_quebecoises_a_verifier_avec_lien_officiel(self):
        refs = S.references('Voir 2024 QCCA 123, RLRQ, c. C-25.01, art. 83, l’art. 1457 C.c.Q. et L.R.C. 1985, c. C-46, art. 2.')
        types = {r['type']: r for r in refs}
        self.assertEqual(set(types), {'citation_neutre', 'loi_quebec', 'code_quebec', 'loi_federale'})
        self.assertTrue(all(r['statut'] == 'a_verifier' for r in refs))
        self.assertEqual(types['code_quebec']['lien'], 'https://www.legisquebec.gouv.qc.ca/fr/document/lc/CCQ-1991#se:1457')
        self.assertEqual(types['loi_quebec']['lien'], 'https://www.legisquebec.gouv.qc.ca/fr/document/lc/C-25.01#se:83')
        self.assertTrue(types['loi_federale']['lien'].startswith('https://laws-lois.justice.gc.ca/fra/lois/C-46/'))

    def test_chaque_extrait_porte_source_date_et_avertissement(self):
        m = S.mention('legisquebec', '2026-10-15', '2026-12-09')
        self.assertIn('LégisQuébec', m)
        self.assertIn('à jour au 2026-10-15', m)
        self.assertIn('consulté le 2026-12-09', m)
        self.assertIn('Éditeur officiel du Québec fait foi', m)
        x = S.presenter_extrait('ca_federal', 'texte ' * 400, a_jour_au='2026-11-01')
        self.assertIn('non officielle', x['mention'])
        self.assertFalse(x['officiel'])
        self.assertLessEqual(len(S.presenter_extrait('legisquebec', 'a' * 5000)['extrait']), 600)
        self.assertIn('Justice', S.mention_fonds('ca_federal'))
        self.assertEqual(S.mention_fonds('de_bund'), '')
        self.assertTrue(S.fonds_federal_permis())

    def test_sources_applicables_separees_des_comparatives(self):
        from agent import profil56120 as P
        mid = self.dossier()
        sources = [{'id': 'a', 'zone': 'CA-QC'}, {'id': 'b', 'zone': 'CA-FED'}, {'id': 'c', 'zone': 'FR'}]
        s = S.separer(self.desk, mid, sources)
        self.assertFalse(s['confirme'])
        self.assertTrue(s['question'])
        self.assertEqual([x['id'] for x in s['applicables']], ['c'])         # dossier d'un cabinet français : droit principal, à confirmer
        P.ensure_schema(self.desk)
        P.enregistrer_profil_dossier(self.desk, 'cabinet', 'administrateur', mid, {'version': 0, 'cle': cle(), 'droits': {'CA-QC': True, 'CA-FED': True}})
        s = S.separer(self.desk, mid, sources)
        self.assertTrue(s['confirme'])
        self.assertEqual([x['id'] for x in s['applicables']], ['a', 'b'])
        self.assertEqual([x['id'] for x in s['comparatives']], ['c'])


# ================================================================================================ Q6 : registres des entreprises
class Registres(Base):
    def test_regime_jamais_deduit_de_l_adresse(self):
        fiche = {'nom': 'ZORVAL inc.', 'adresse': '1234, rue Sainte-Catherine Ouest, Montréal (Québec) H0H 0H0', 'province': 'QC', 'telephone': '514 555-0100',
                 'langue': 'fr'}
        self.assertEqual(R.regime(fiche), '')
        r = R.registres_pour(fiche)
        self.assertEqual(r['registres'], [])
        self.assertIn('Régime à préciser', r['note'])
        self.assertEqual(R.documents_corporatifs(fiche), '')

    def test_regime_explicite_choisit_registres_et_loi(self):
        self.assertEqual([x['id'] for x in R.registres_pour({'regime': 'quebec'})['registres']], ['req', 'rdprm', 'registre_foncier'])   # 5.6.124 : RDPRM et registre foncier
        self.assertEqual([x['id'] for x in R.registres_pour({'regime': 'federal'})['registres']], ['corporations_canada', 'req', 'rdprm', 'registre_foncier'])
        self.assertEqual((R.documents_corporatifs({'regime': 'quebec'}), R.documents_corporatifs({'regime': 'federal'})), ('LSAQ', 'LCSA'))
        self.assertTrue(all(x['mode'] == 'lien_guide' for x in R.REGISTRES.values()))

    def test_constat_saisi_avec_identifiant_rattache_a_son_organisme(self):
        mid = self.dossier()
        base = {'cle': cle(), 'partie': 'ZORVAL inc.', 'registre': 'req', 'identifiant': '1100 000 000', 'constate_le': '2026-12-09',
                'denomination': 'ZORVAL INC.', 'statut': 'Immatriculée'}
        with self.assertRaises(R.Invalide) as ex:
            R.enregistrer_constat(self.desk, 'cabinet', 'administrateur', mid, base)
        self.assertIn('regime', ex.exception.champs)
        with self.assertRaises(R.Invalide) as ex:                        # société provinciale consultée chez Corporations Canada : refus
            R.enregistrer_constat(self.desk, 'cabinet', 'administrateur', mid, dict(base, regime='quebec', registre='corporations_canada'))
        self.assertIn('registre', ex.exception.champs)
        with self.assertRaises(R.Invalide) as ex:
            R.enregistrer_constat(self.desk, 'cabinet', 'administrateur', mid, dict(base, regime='quebec', source='https://annuaire.example.test/zorval'))
        self.assertIn('source', ex.exception.champs)
        r = R.enregistrer_constat(self.desk, 'cabinet', 'administrateur', mid, dict(base, regime='quebec'))
        self.assertEqual((r['identifiant'], r['organisme'], r['loi_constitutive']), ('1100000000', 'Registraire des entreprises du Québec', 'LSAQ'))
        self.assertEqual(len(R.constats(self.desk, mid)), 1)
        R.enregistrer_constat(self.desk, 'cabinet', 'administrateur', mid, dict(base, regime='quebec'))   # même clé : rien de plus
        self.assertEqual(len(R.constats(self.desk, mid)), 1)
        with self.assertRaises(Stop):
            R.enregistrer_constat(self.desk, 'assistant' + '@' + 'example.test', 'assistant', mid, dict(base, cle=cle(), regime='quebec'))
        html = R.carte_dossier(self.desk, ('cabinet', 'administrateur'), '/p', {'id': mid})
        self.assertIn('Registres du Québec et du Canada', html)
        self.assertIn('ZORVAL INC.', html)
        self.assertIn('target="_blank" rel="noopener noreferrer"', html)

    def test_societe_federale_restee_federale(self):
        mid = self.dossier()
        r = R.enregistrer_constat(self.desk, 'cabinet', 'administrateur', mid, {'cle': cle(), 'partie': 'KERVILAC ltée', 'regime': 'federal',
                                                                              'registre': 'corporations_canada', 'identifiant_type': 'corporations_canada',
                                                                              'identifiant': '1234567', 'constate_le': '2026-12-09'})
        self.assertEqual((r['regime'], r['loi_constitutive'], r['organisme'][:20]), ('federal', 'LCSA', 'Corporations Canada '))


# ================================================================================================ Q9 : langue
class Langue(unittest.TestCase):
    def test_variantes_quebecoises_et_aucun_terme_de_procedure(self):
        self.assertEqual(L.variante('Week-end', 'fr-CA'), 'Fin de semaine')
        self.assertEqual(L.variante('fax', 'fr-CA'), 'télécopieur')
        self.assertEqual(L.variante('Week-end', 'fr-FR'), 'Week-end')
        self.assertEqual(L.variante('conclusions', 'fr-CA'), 'conclusions')
        self.assertEqual(L.adapter_libelle('Spam, e-mail et conclusions : week-end', 'fr-CA'), 'Pourriel, courriel et conclusions : fin de semaine')
        texte = 'Conclusions, assignation, requête, mise en demeure, signification'
        self.assertEqual(L.adapter_libelle(texte, 'fr-CA'), texte)
        with self.assertRaises(ValueError):
            L.controler_catalogue({'conclusions': 'actes de procédure'})

    def test_formats_fr_ca_en_ca(self):
        self.assertEqual(L.montant(123456, 'CAD', 'en-CA'), '$1,234.56')
        self.assertIn('234,56', L.montant(123456, 'CAD', 'fr-CA'))
        self.assertTrue(L.montant(123456, 'CAD', 'fr-CA').endswith('$'))
        self.assertEqual(L.date_courte('2026-12-09', 'fr-CA'), '2026-12-09')
        self.assertEqual((L.heure(14, 30, 'fr-CA'), L.heure(14, 0, 'fr-CA'), L.heure(14, 30, 'en-CA'), L.heure(0, 5, 'en-CA')),
                         ('14 h 30', '14 h', '2:30 p.m.', '12:05 a.m.'))
        self.assertEqual(L.nombre(1234567.5, 2, 'en-CA'), '1,234,567.50')


class Charte(Base):
    def test_facture_et_contrat_d_adhesion_en_francais(self):
        self.assertIsNone(L.controle_document(self.desk, 'facture', 'en'))         # cabinet français
        self.quebec()
        avis = L.controle_document(self.desk, 'facture', 'en')
        self.assertEqual(avis['article'], '57')
        self.assertIsNone(L.controle_document(self.desk, 'facture', 'fr'))
        self.assertIsNone(L.controle_document(self.desk, 'facture', 'en', version_francaise=True))
        self.assertTrue(L.controle_document(self.desk, 'contrat_adhesion', 'en')['a_reverifier'])
        html = L.section_html(self.desk)
        self.assertIn('À revérifier', html)
        self.assertIn('data-l9-article="52.1"', html)


if __name__ == '__main__':
    unittest.main()
