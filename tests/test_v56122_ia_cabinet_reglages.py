"""5.6.122 : réglages de Paramètres enregistrés mais sans effet ou trompeurs (inventaire ``reglages56122``) — taux d'un intervenant quel que
soit son identifiant, libellés honnêtes (ZDR, crédits achetés), aperçu « ce qui part » calculé avec le dossier choisi, modèle par fonction
réglé à deux endroits sur une seule donnée, éléments d'une prestation du cabinet repris dans la proposition et la convention, dossier
OneDrive ou Drive exigé pour lire des fichiers.

Données fictives seulement (DURAND, MARTIN, Quibonne, DOS-001, domaine example.test) ; aucun service réel : toute connexion de socket et
toute résolution de nom hors de la machine locale sont refusées."""
import json
import socket
import unittest
from unittest.mock import patch

import test_desk
import test_v56109_honoraires as H
import test_v5697_gestion as g97
import test_v56121_facturation as tf
from agent import catalogue56109 as C, choix_modele56109 as CM, connexions5652 as cx, facturation56121 as FA, facturation_web56121 as W
from agent import facturation5653 as fact, honoraires5653 as fees, ia540, pseudo540
from agent.ai_gateway import PURPOSES
from agent.common import Stop
from agent.model import pseudo_sources

_VRAI_GETADDRINFO = socket.getaddrinfo


def _local_seulement(host, *args, **kwargs):
    if str(host) not in ('localhost', '127.0.0.1', '::1'):
        raise OSError('résolution refusée dans les essais : %s' % host)
    return _VRAI_GETADDRINFO(host, *args, **kwargs)


def _reseau_interdit(*a, **k):
    raise OSError('connexion refusée dans les essais')


def setUpModule():
    global _patchs
    _patchs = [patch('socket.getaddrinfo', side_effect=_local_seulement), patch.object(socket.socket, 'connect', _reseau_interdit),
               patch.object(socket, 'create_connection', _reseau_interdit)]
    for p in _patchs:
        p.start()


def tearDownModule():
    for p in _patchs:
        p.stop()


# ==================================================================================================== 1. taux d'un intervenant
class TauxIntervenant(tf.Base):
    def lignes(self):
        return FA.bareme(self.desk)['lignes']

    def test_identifiant_sans_arobase_ajoute_modifie_puis_retire(self):
        b = FA.enregistrer_bareme(self.desk, tf.ADMIN, {'lignes': self.lignes(), 'intervenant_compte': 'jdurand', 'intervenant_taux': '180'})['bareme']
        self.assertEqual(b['taux_intervenants'], {'jdurand': 18000})
        self.assertEqual(FA.taux_pour(self.desk, tf.MID2, 'jdurand'), (18000, 'taux de l’intervenant'))
        html = W.section_bareme_html(self.desk, '/p', *tf.ADMIN)
        self.assertIn('name="taux_jdurand"', html)
        self.assertNotIn('type="hidden" name="taux_jdurand"', html)                       # champ visible et modifiable
        b = FA.enregistrer_bareme(self.desk, tf.ADMIN, {'lignes': self.lignes(), 'taux_jdurand': '190', 'taux_defaut': '210'})['bareme']
        self.assertEqual((b['taux_intervenants'], b['taux_defaut_cents']), ({'jdurand': 19000}, 21000))   # « taux_defaut » n'est pas un intervenant
        b = FA.enregistrer_bareme(self.desk, tf.ADMIN, {'lignes': self.lignes(), 'taux_jdurand': ''})['bareme']
        self.assertEqual(b['taux_intervenants'], {})                                       # vide : taux retiré
        self.assertEqual(FA.taux_pour(self.desk, tf.MID2, 'jdurand')[1][:24], 'taux par défaut du cabin')

    def test_adresse_et_nom_reserve(self):
        b = FA.enregistrer_bareme(self.desk, tf.ADMIN, {'lignes': self.lignes(), 'taux_martin@example.test': '175'})['bareme']
        self.assertEqual(b['taux_intervenants'], {'martin@example.test': 17500})           # forme historique conservée
        b = FA.enregistrer_bareme(self.desk, tf.ADMIN, {'lignes': self.lignes(), 'taux_inconnu': '150'})['bareme']
        self.assertNotIn('inconnu', b['taux_intervenants'])                                # champ étranger : ignoré, jamais un intervenant créé
        with self.assertRaisesRegex(Stop, 'fa56121_intervenant_invalide'):
            FA.enregistrer_bareme(self.desk, tf.ADMIN, {'lignes': self.lignes(), 'intervenant_compte': 'defaut', 'intervenant_taux': '150'})
        self.assertTrue(FA.MESSAGES['fa56121_intervenant_invalide'])


# ==================================================================================================== 3. aperçu avec le dossier choisi
class ReglesDuCabinet(g97.Base):
    def test_regles_remises_a_chaque_redaction(self):
        from agent.learning392 import learning_context
        avant = learning_context(self.desk, g97.MID, 'document_drafting', record=False)
        self.assertNotIn('regles_professionnelles', avant['cabinet_style'])                # rien de réglé : contexte inchangé
        self.desk.setting('profil56120:cabinet', {'regles': 'Citer les pièces par leur numéro au bordereau.'})
        apres = learning_context(self.desk, g97.MID, 'document_drafting', record=False)
        self.assertEqual(apres['cabinet_style']['regles_professionnelles'], 'Citer les pièces par leur numéro au bordereau.')


class ApercuDossier(g97.Base):
    def test_apercu_calcule_avec_le_dossier(self):
        db = self.desk.db
        db.execute('CREATE TABLE IF NOT EXISTS dossier_parties5697(id TEXT PRIMARY KEY, dossier_id TEXT NOT NULL, nom TEXT NOT NULL, nom_norm TEXT NOT NULL, '
                   'role TEXT NOT NULL, courriel TEXT NOT NULL DEFAULT \'\', contact_id TEXT NOT NULL DEFAULT \'\', cree_le TEXT NOT NULL)')
        db.execute("INSERT INTO dossier_parties5697(id,dossier_id,nom,nom_norm,role,cree_le) VALUES('p-essai',?,'Quibonne','quibonne','adversaire','2026-12-01')",
                   (g97.MID,))
        db.commit()
        cfg = pseudo_sources(self.desk.c)
        propres = dict(pseudo540.identites_du_dossier(cfg, g97.MID))
        self.assertIn('DURAND', propres)
        self.assertIn('Quibonne', propres)
        self.assertNotIn('MARTIN', propres)                                                 # rien d'un autre dossier
        texte = 'La société Quibonne a écrit à DURAND.'
        with patch.object(pseudo540, 'LIMITE_REGISTRE', 0):                                 # registre du cabinet tronqué : seul le dossier choisi apporte ses parties
            sans = pseudo540.preview(cfg, texte)
            avec = pseudo540.preview(cfg, texte, g97.MID)
        self.assertIsNone(sans['dossier'])
        self.assertIn('Quibonne', sans['sent'])
        self.assertNotIn('Quibonne', avec['sent'])
        self.assertEqual(avec['dossier']['id'], g97.MID)
        self.assertGreaterEqual(avec['dossier']['masquees'], 1)
        self.assertTrue(avec['restored_ok'])

    def test_route_refuse_un_dossier_inconnu_et_signale_l_exclusion(self):
        with self.assertRaisesRegex(Stop, 'dossier_inconnu'):
            ia540.handle(self.desk, 'm540/preview', {'text': 'Bonjour DURAND', 'matter': 'DOS-999'})
        out = ia540.handle(self.desk, 'm540/preview', {'text': 'Bonjour DURAND', 'matter': g97.MID})
        self.assertIn('Dossier %s' % g97.MID, out['message'])
        self.assertFalse(out['dossier']['exclu'])
        self.desk.c['hybrid_routing'] = {'mode': 'local', 'excluded_matters': [g97.MID]}
        out = ia540.handle(self.desk, 'm540/preview', {'text': 'Bonjour DURAND', 'matter': g97.MID})
        self.assertTrue(out['dossier']['exclu'])
        self.assertIn('exclu de l’IA externe', out['message'])
        out = ia540.handle(self.desk, 'm540/preview', {'text': 'Bonjour DURAND'})
        self.assertIsNone(out['dossier'])                                                   # sans dossier : comportement inchangé


# ==================================================================================================== 4. modèle par fonction : une seule donnée
class ModeleParFonction(g97.Base):
    def setUp(self):
        super().setUp()
        p = patch.object(CM, '_installes', return_value=['modele-local:latest', 'autre-local:latest'])
        p.start()
        self.addCleanup(p.stop)
        self.fonction = next(k for k in PURPOSES if k != 'browser_navigation')
        self.role = PURPOSES[self.fonction][1]

    def test_les_deux_ecrans_lisent_et_ecrivent_le_meme_choix(self):
        self.desk.setting('ai:route:' + self.fonction, {'provider': 'ollama', 'model': 'ancien-local'})   # route héritée, déjà enregistrée
        routing = {self.fonction: {'provider': 'ollama', 'model': 'ancien-local'}}
        self.assertEqual(CM.valeur_affichee(self.desk, self.fonction, routing, self.role), ('ollama', 'ancien-local', False))
        CM.enregistrer(self.desk, 'admin@example.test', self.fonction, 'ollama', 'autre-local', 'reduit')   # tableau « Modèles locaux et routage »
        self.assertEqual(CM.valeur_affichee(self.desk, self.fonction, routing, self.role), ('ollama', 'autre-local', True))
        CM.enregistrer_depuis_fournisseurs(self.desk, 'admin@example.test', self.fonction, 'ollama', 'modele-local')   # « Modèle utilisé par fonction »
        choix = CM.choix_de(self.desk.c, self.fonction)
        self.assertEqual((choix['connexion'], choix['modele'], choix['contexte']), ('ollama', 'modele-local', 'reduit'))   # contexte conservé
        self.assertEqual(self.desk.settings('ai:route:' + self.fonction, {}), {'provider': 'ollama', 'model': 'ancien-local'})   # aucune perte
        CM.remettre(self.desk, 'admin@example.test')
        self.assertEqual(CM.valeur_affichee(self.desk, self.fonction, routing, self.role), ('ollama', 'ancien-local', False))   # la route reprend
        with self.assertRaisesRegex(Stop, 'choix_modele_non_installe'):
            CM.enregistrer_depuis_fournisseurs(self.desk, 'admin@example.test', self.fonction, 'ollama', 'absent-local')


# ==================================================================================================== 5. prestations du cabinet
class Prestation(H.CatalogueBase):
    def test_pieces_modeles_et_conditions_repris(self):
        ident = self.publiee(pieces='Pièce d’identité\nJustificatif de domicile', documents_modeles='Convention de divorce (modèle)')
        recu = C.proposer(self.desk, H.AVOCATE, ident, {'donnee_enfants': 'oui'}, self.did, au=H.JOUR)
        self.assertEqual(recu['pieces_a_demander'], ['Pièce d’identité', 'Justificatif de domicile'])
        self.assertEqual(recu['documents_modeles'], ['Convention de divorce (modèle)'])
        self.assertIn('Pièces à demander au client : Pièce d’identité ; Justificatif de domicile.', recu['message'])
        self.assertIn('Modèles de documents associés : Convention de divorce (modèle).', recu['message'])
        textes = C.textes_pour_document(self.desk, ident, 1)
        self.assertEqual(textes['elements_attendus'], 'Pièce d’identité ; Justificatif de domicile')
        self.assertIn('Projet de convention', textes['perimetre_inclus'])
        self.assertIn('Liquidation du régime matrimonial', textes['perimetre_exclu'])
        self.assertEqual(C.textes_pour_document(self.desk, 'inconnue', 1), {})

    def test_abonnement_report_et_resiliation(self):
        el = C.elements_de_la_prestation({'prestations_incluses': 'Deux consultations par mois', 'report': 'Aucun report d’un mois sur l’autre',
                                          'resiliation': 'Résiliable chaque mois avec un préavis de 30 jours', 'pieces': ['Kbis']})
        self.assertEqual((el['report'], el['pieces']), ('Aucun report d’un mois sur l’autre', ['Kbis']))
        contenu = {'libelle': 'Abonnement fictif', 'mode': 'abonnement', 'prestations_incluses': 'Deux consultations par mois',
                   'report': 'Aucun report d’un mois sur l’autre', 'resiliation': 'Résiliable chaque mois avec un préavis de 30 jours'}
        self.desk.db.execute("INSERT INTO catalogue_versions56109(offre_id,version,debut,fin,contenu_json,empreinte,valide_par,valide_le,profil_avocat) "
                             "VALUES('abo-fictif',1,'2026-01-01','',?,'empreinte-fictive','cabinet','2026-01-01','')", (json.dumps(contenu, ensure_ascii=False),))
        self.desk.db.commit()
        textes = C.textes_pour_document(self.desk, 'abo-fictif', 1)
        self.assertEqual(textes['modalites_fin_mission'], 'engagement et résiliation : Résiliable chaque mois avec un préavis de 30 jours')
        self.assertEqual(textes['budget_et_plafond'], 'report éventuel des prestations non consommées : Aucun report d’un mois sur l’autre')
        self.assertIn('Deux consultations par mois', textes['perimetre_inclus'])

    def test_convention_preparee_depuis_la_prestation(self):
        ident = self.publiee(pieces='Pièce d’identité')
        recu = C.proposer(self.desk, H.AVOCATE, ident, {'donnee_enfants': 'oui'}, self.did, au=H.JOUR)
        est = fees.get_estimate(self.desk, recu['estimation'])
        fees.retain(self.desk, H.CLAIRE, est['id'], '1100', est['version'])
        fact.save_entity(self.desk, *g97.ADMIN, g97.ENTITE)
        fact.save_client(self.desk, H.CLAIRE, 'avocat', self.did, g97.CLIENT)
        doc = fact.prepare(self.desk, H.CLAIRE, 'avocat', 'convention', self.did, {'estimation': est['id'], 'mode': 'forfait', 'mission': 'Mission fictive',
                                                                                    'perimetre_exclu': 'Saisi par l’avocate'})
        textes = doc['snapshot']['textes']
        self.assertEqual(textes['elements_attendus'], 'Pièce d’identité')
        self.assertIn('Projet de convention', textes['perimetre_inclus'])
        self.assertEqual(textes['perimetre_exclu'], 'Saisi par l’avocate')                # la saisie de l'avocat prime


# ==================================================================================================== 7. dossier OneDrive ou Drive
class DossierDrive(g97.Base):
    def base(self, **plus):
        return {'provider': 'microsoft_graph', 'environment': 'test', 'client_id': 'application-fictive-essai', 'tenant': 'common', 'portee': 'cabinet', **plus}

    def test_lecture_des_fichiers_exige_un_dossier(self):
        libelles = {f['name']: f['label'] for f in cx._spec('microsoft_graph')['fields']}
        self.assertNotIn('facultatif', libelles['drive_folder'])
        with self.assertRaisesRegex(Stop, 'dossier_onedrive_requis'):
            cx.save(self.desk, 'cabinet', 'administrateur', self.base(cap_documents_read_selected=True))
        vue = cx.save(self.desk, 'cabinet', 'administrateur', self.base())                   # case non touchée : admis, comme avant
        vue = cx.save(self.desk, 'cabinet', 'administrateur', self.base(id=vue['id'], cap_documents_read_selected=False))
        vue = cx.save(self.desk, 'cabinet', 'administrateur', self.base(id=vue['id'], drive_folder='Cabinet/Partage', cap_documents_read_selected=True))
        self.assertTrue(vue)
        from agent.erreurs5634 import explain
        self.assertIn('dossier OneDrive autorisé', explain('dossier_onedrive_requis'))
        with self.assertRaisesRegex(Stop, 'dossier_drive_requis'):
            cx.save(self.desk, 'cabinet', 'administrateur', {'provider': 'google_workspace', 'environment': 'test', 'client_id': 'client-fictif-essai',
                                                             'client_secret': 'valeur-fictive-essai', 'cap_documents_read_selected': True})


# ==================================================================================================== 2, 3, 4 : écrans de Paramètres
class EcransIA(unittest.TestCase):
    setUp = test_desk.WebTests.setUp
    request = test_desk.WebTests.request

    def test_libelles_honnetes_et_renvoi_entre_les_deux_ecrans(self):
        body = self.request('/parametres', query='tab=ia')['body']
        self.assertIn('seuls les hébergeurs OpenRouter qui ne conservent pas les données sont utilisés', body)
        self.assertIn('sans effet pour ce fournisseur : son API ne permet pas de le demander', body)   # Anthropic, Mistral, OpenAI
        self.assertNotIn('lorsqu’il est pris en charge', body)
        self.assertIn('J’accepte que des crédits achetés soient consommés', body)
        self.assertIn('Même réglage que le tableau', body)
        self.assertIn('save_ai_route', body)


if __name__ == '__main__':
    unittest.main()
