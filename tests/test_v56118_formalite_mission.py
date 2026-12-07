"""5.6.118 (lot O, cas 3) : « Prépare le transfert de siège de ZORVAL » → formalité complétée à valider.

Parcours ``formalite`` (``parcours5614.FORMALITE``, exécuteurs ``formalite_mission56118``) : formalité préparée sur l'opération Corporate
existante (``formalites56109``), pièces requises jointes dans leurs octets exacts, données sourcées (valeurs retrouvées dans les pièces,
données manquantes en questions regroupées), étape du navigateur CONFIÉE au poste (``delegation56118`` ; sans poste : « En attente d'un poste
connecté », rien ne s'exécute sur le serveur), récapitulatif contrôlé (``formalites56109.synthese``) après le reçu du poste, carte « Résultat à
valider », validation de l'ensemble. Profils INPI reliés (``formalites56109.profil_site``). Rien n'est signé, soumis ni payé.

Données fictives : dossier DOS-003, société ZORVAL SAS (SIREN fictif), adresses fictives, domaine example.test ; stockage local ; aucun réseau.
"""
import hashlib
import json
import unittest
from unittest.mock import patch

from agent import delegation56118 as D, formalite_mission56118 as FM, formalites56109 as F, pieces56117 as P, taches5614
from agent.common import private_json
from agent.desk import Desk
import test_agent as fixtures

MID = 'DOS-003'
DOSSIER = '/Dossiers/DOS-003 - ZORVAL'
AVOCAT = 'avocat' + chr(64) + 'example.test'
DEMANDE = 'Prépare le transfert de siège de ZORVAL'
ANCIEN, NOUVEAU = '10 rue du Test, 69002 Lyon', '5 place Fictive, 69003 Lyon'


def pdf(*lignes):
    return P.pdf_texte([(False, 11.0, l) for l in lignes])


class Base(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.root = self.f.base / 'stockage'
        self.d = self.root / DOSSIER.lstrip('/')
        self.d.mkdir(parents=True)
        private_json(self.f.matter_file, [{'id': MID, 'client_name': 'ZORVAL', 'path': DOSSIER, 'references': [MID], 'aliases': ['ZORVAL'],
                                           'correspondents': [{'email': 'zorval' + chr(64) + 'example.test', 'role': 'client'}]}])
        self.f.c['nextcloud'] = {'roots': ['/Dossiers'], 'local_path': str(self.root), 'url': ''}
        self.f.c['mail']['enabled'] = False
        self.desk = Desk(self.f.c)
        self.addCleanup(self.desk.db.close)
        p = patch('agent.taches5614._model', side_effect=AssertionError('aucun appel au modèle attendu pour une formalité'))
        p.start()
        self.addCleanup(p.stop)
        from agent import corporate5636 as co
        co.schema(self.desk)
        now = self.desk.now()
        self.desk.db.execute('INSERT INTO companies5636(id,denomination,forme,capital,nominal,siege,rcs,siren,objet,matter,created,updated) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                             ('soc-zorval', 'ZORVAL', 'SAS', '5000', '1', ANCIEN, 'Lyon', '900000002', 'Conseil (fictif)', MID, now, now))
        self.op = 'op-siege-zorval'
        self.desk.db.execute('INSERT INTO operations5636(id,company,kind,data,docs,state,owner,created,updated) VALUES(?,?,?,?,?,?,?,?,?)',
                             (self.op, 'soc-zorval', 'siege', json.dumps({'nouveau_siege': NOUVEAU, 'date_effet': '2026-11-02', 'organe': 'assemblee',
                                                                         'date_decision': '2026-10-20', 'ancien_siege': ANCIEN}), '[]', 'actes_prets', AVOCAT, now, now))
        self.desk.db.commit()
        self.ecrire('Corporate/PV AGE transfert de siège ZORVAL.pdf', pdf('PROCÈS-VERBAL fictif — ZORVAL SAS, SIREN 900000002',
                                                                         'Assemblée générale extraordinaire du 20 octobre 2026',
                                                                         'Le siège est transféré du ' + ANCIEN + ' au ' + NOUVEAU + ' à compter du 2 novembre 2026.'))
        self.ecrire('Corporate/Statuts ZORVAL à jour.pdf', pdf('STATUTS fictifs de ZORVAL SAS mis à jour', 'Siège : ' + NOUVEAU))
        self.ecrire('Corporate/Attestation de domiciliation.pdf', pdf('Attestation fictive de domiciliation au ' + NOUVEAU))
        self.ecrire('Corporate/Attestation de parution annonce légale.pdf', pdf('Annonce légale fictive : transfert du siège de ZORVAL SAS'))
        self.ecrire('Corporate/Notes internes.docx', b'PK fictif')

    def ecrire(self, rel, data):
        p = self.d / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        return DOSSIER + '/' + rel

    def mission(self, demande=DEMANDE, cle='formalite-essai-0001'):
        return taches5614.create(self.desk, {'instruction': demande, 'matter': MID, 'parcours': 'formalite', 'request_key': cle.ljust(20, 'x')}, AVOCAT)

    def tourner(self, ident, tours=16):
        for _ in range(tours):
            taches5614.advance(self.desk, ident)
            if not taches5614.run_pending(self.desk, ident):
                break
        return taches5614.get(self.desk, ident, AVOCAT)

    def carte(self, ident):
        return taches5614.carte_resultat(self.desk, ident, AVOCAT)

    def repondre(self, ident, valeurs):
        carte = self.carte(ident)
        reponses = {}
        for q in carte['questions']:
            if q['id'] in valeurs:
                reponses.setdefault(q['decision'], {})[q['id']] = valeurs[q['id']]
        self.assertTrue(reponses, carte['questions'])
        return taches5614.repondre_resultat(self.desk, ident, reponses, AVOCAT)

    def jusqua_la_carte(self):
        m = self.tourner(self.mission()['id'])
        carte = self.carte(m['id'])
        self.assertEqual(carte['etat'], 'questions', carte.get('prochaine_action'))
        self.repondre(m['id'], {'formalite:donnee:representant': 'Mme Lucie ZORVAL, présidente (fictive)',
                                'formalite:donnee:signataire': 'Mme Lucie ZORVAL (fictive)', 'formalite:donnee:mandat': 'Aucun mandataire (déclarante)'})
        self.tourner(m['id'])
        carte = self.carte(m['id'])
        self.assertEqual(carte['etat'], 'a_valider', carte.get('prochaine_action'))
        return m['id'], carte

    def formalite(self, mid):
        return FM._A().contenu_tache(self.desk, {'id': mid}, 'formalite_cadrage')['formalite']


class Profils(unittest.TestCase):
    def test_profils_inpi_relies(self):
        k1 = F.profil_site('inpi_guichet_unique')
        self.assertEqual((k1['id'], k1['marque']), ('guichet-unique-inpi', 'guichet-unique-inpi v1.0.0'))
        self.assertEqual(F.PROFILS['inpi_guichet_unique']['profil_site'], 'guichet-unique-inpi')
        self.assertTrue(any('Signature, soumission et paiement' in x for x in k1['reserve_avocat']))
        self.assertIsNone(F.profil_site('infogreffe_commande'))                      # aucun lien présumé
        with patch.dict(F.PROFILS['inpi_guichet_unique'], {'origines': ('autre.example.test',)}):
            self.assertIsNone(F.profil_site('inpi_guichet_unique'))                  # origines différentes : lien refusé
        self.assertFalse(F.PROFILS['inpi_guichet_unique']['qualifie'])               # le téléversement côté serveur reste bloqué

    def test_consigne_bornee_sans_secret(self):
        cad = {'profil_site': {'marque': 'guichet-unique-inpi v1.0.0'}, 'societe': {'denomination': 'ZORVAL'}}
        donnees = {'nouveau_siege': {'libelle': 'Nouveau siège', 'valeur': NOUVEAU * 60}}
        texte = FM.consigne(cad, donnees, [{'libelle': 'Statuts', 'nom': 'Statuts.pdf'}])
        self.assertLessEqual(len(texte), 2000)
        self.assertIn('Ne jamais signer, soumettre ni payer', texte)
        self.assertNotRegex(texte.lower(), r'mot de passe|code pin|jeton')


class Formalite(Base):
    def test_sans_poste_formalite_prete_en_attente_d_un_poste(self):
        m = self.tourner(self.mission()['id'])
        carte = self.carte(m['id'])
        ids = {q['id']: q for q in carte['questions']}
        self.assertEqual(ids['formalite:donnee:representant']['niveau'], 'indispensable')
        self.assertEqual(ids['formalite:donnee:signataire']['niveau'], 'indispensable')
        self.assertEqual(ids['formalite:donnee:mandat']['niveau'], 'facultatif')
        self.assertNotIn('formalite:donnee:nouveau_siege', ids)                      # valeur de l'opération retrouvée dans le PV
        mid, carte = self.jusqua_la_carte()
        self.assertIn('En attente d’un poste connecté', carte['resume'])
        reste = ' '.join(carte['reste_a_verifier'])
        self.assertIn('En attente d’un poste connecté', reste)
        self.assertIn('restent à faire par vous sur le Guichet unique', reste)
        libelles = [e['role_libelle'] for e in carte['elements']]
        self.assertEqual(libelles.count('Pièce jointe à la formalité'), 4)
        self.assertIn('Données de la formalité', libelles)
        self.assertIn('Étape du navigateur confiée au poste', libelles)
        self.assertNotIn('Récapitulatif de la formalité', libelles)
        for e in carte['elements']:
            if e['chemin']:
                self.assertEqual(hashlib.sha256((self.root / e['chemin'].lstrip('/')).read_bytes()).hexdigest(), e['sha256'])
                self.assertTrue(e['chemin'].endswith('.pdf'))
        fid = self.formalite(mid)
        fiche = F.fiche(self.desk, (AVOCAT, 'avocat'), fid)
        self.assertEqual((fiche['op_id'], fiche['nature'], fiche['siren']), (self.op, 'inpi:modification', '900000002'))
        self.assertEqual(fiche['donnees']['nouveau_siege']['statut'], 'verifiee')
        self.assertIn('PV AGE transfert de siège ZORVAL.pdf', fiche['donnees']['nouveau_siege']['source'])
        self.assertEqual(fiche['donnees']['decision']['statut'], 'verifiee')         # « assemblee du 2026-10-20 » retrouvée (date en toutes lettres)
        self.assertEqual(fiche['donnees']['signataire']['statut'], 'verifiee')
        self.assertIn('Réponse de l’avocat', fiche['donnees']['signataire']['source'])
        self.assertEqual({p['rubrique'] for p in fiche['pieces']}, {'decision', 'statuts', 'justificatif_siege', 'annonce_legale'})
        self.assertEqual(fiche['effets'], [])                                        # aucune signature, aucun paiement, aucune transmission
        [etape] = [dict(r) for r in self.desk.db.execute('SELECT * FROM delegation56118_etapes WHERE mission=?', (mid,))]
        self.assertEqual((etape['etat'], etape['site'], etape['dossier']), ('attente_poste', 'procedures.inpi.fr', MID))
        self.assertIn(NOUVEAU, etape['tache'])
        self.assertIn('Ne jamais signer, soumettre ni payer', etape['tache'])
        self.assertEqual(self.desk.db.execute('SELECT COUNT(*) FROM poste56109_ordres').fetchone()[0], 0)   # rien ne s'exécute sur le serveur
        v = taches5614.valider_resultat(self.desk, mid, carte['empreinte'], '', AVOCAT)
        self.assertEqual(v['etat'], 'validee')
        self.assertFalse(v['envoye'])
        self.assertEqual(F.fiche(self.desk, (AVOCAT, 'avocat'), fid)['effets'], [])

    def test_recu_du_poste_puis_recapitulatif_controle(self):
        mid, carte = self.jusqua_la_carte()
        [etape] = [dict(r) for r in self.desk.db.execute('SELECT * FROM delegation56118_etapes WHERE mission=?', (mid,))]
        fid = self.formalite(mid)
        donnees = F.fiche(self.desk, (AVOCAT, 'avocat'), fid)['donnees']
        lignes = ['Formalité de modification — Récapitulatif', 'Brouillon enregistré : B-2026-0001'] + \
                 ['%s : %s' % (d['libelle'], d['valeur']) for d in donnees.values()] + \
                 ['Pièce jointe : ' + p['chemin'].rsplit('/', 1)[-1] for p in F.pieces(self.desk, fid)]
        chemin = self.ecrire('Pièces récupérées/2026-12-06 10h00 - Formalité de modification — Récapitulatif.txt', '\n'.join(lignes).encode('utf-8'))
        recu = {'etat': 'confirme', 'le': self.desk.now(), 'resume': {'seance_etat': 'termine', 'fichiers': [chemin, '/ailleurs/hors-dossier.txt']}}
        self.desk.db.execute("UPDATE delegation56118_etapes SET etat='confirme', recu=? WHERE id=?", (json.dumps(recu), etape['id']))
        self.desk.db.commit()
        self.assertTrue(FM.apres_recu(self.desk, etape['id']))                       # le reçu relance seulement l'étape du navigateur
        avant = {r['code']: r['artifact'] for r in self.desk.db.execute('SELECT code, artifact FROM tasks5614 WHERE mission=?', (mid,))}
        self.tourner(mid)
        apres = {r['code']: r['artifact'] for r in self.desk.db.execute('SELECT code, artifact FROM tasks5614 WHERE mission=?', (mid,))}
        for code in ('F01', 'F02', 'F03'):
            self.assertEqual(apres[code], avant[code], code)
        nouvelle = self.carte(mid)
        self.assertEqual(nouvelle['etat'], 'a_valider', nouvelle.get('prochaine_action'))
        self.assertNotEqual(nouvelle['empreinte'], carte['empreinte'])
        recap = next(e for e in nouvelle['elements'] if e['role_libelle'] == 'Récapitulatif de la formalité')
        self.assertEqual((recap['chemin'], recap['etat']), (chemin, 'pret'))
        self.assertIn('Guichet unique rempli par le poste', nouvelle['resume'])
        fiche = F.fiche(self.desk, (AVOCAT, 'avocat'), fid)
        self.assertEqual((fiche['etat'], fiche['synthese_ecarts'], fiche['brouillon_ref']), ('synthese_conforme', [], 'B-2026-0001'))
        self.assertEqual(fiche['effets'], [])
        # récapitulatif qui diffère : chaque écart est montré
        self.ecrire('Pièces récupérées/2026-12-06 10h00 - Formalité de modification — Récapitulatif.txt', 'Récapitulatif\nNouveau siège : 7 rue Autre, Lyon'.encode('utf-8'))
        taches5614.corriger_resultat(self.desk, mid, 'formalite_recapitulatif', '', AVOCAT)
        self.tourner(mid)
        reste = ' '.join(self.carte(mid)['reste_a_verifier'])
        self.assertIn('absente ou différente dans la synthèse', reste)
        self.assertIn('PDF joint absent de la synthèse', reste)

    def test_mission_validee_jamais_rouverte_par_un_recu(self):
        mid, carte = self.jusqua_la_carte()
        taches5614.valider_resultat(self.desk, mid, carte['empreinte'], '', AVOCAT)
        [etape] = [dict(r) for r in self.desk.db.execute('SELECT id FROM delegation56118_etapes WHERE mission=?', (mid,))]
        self.assertFalse(FM.apres_recu(self.desk, etape['id']))
        self.assertEqual(self.carte(mid)['etat'], 'validee')

    def test_operation_absente_question_sans_rien_creer(self):
        self.desk.db.execute('DELETE FROM operations5636')
        self.desk.db.commit()
        m = self.tourner(self.mission(cle='formalite-essai-0002')['id'])
        [q] = self.carte(m['id'])['questions']
        self.assertEqual(q['id'], 'formalite:operation')
        self.assertIn('ne crée jamais l’opération', q['aide'])
        self.assertEqual(self.desk.db.execute('SELECT COUNT(*) FROM operations5636').fetchone()[0], 0)
        self.assertEqual(self.desk.db.execute("SELECT COUNT(*) FROM sqlite_master WHERE name='formalites56109'").fetchone()[0] and
                         self.desk.db.execute('SELECT COUNT(*) FROM formalites56109').fetchone()[0], 0)

    def test_reprise_reutilise_la_meme_formalite_et_la_meme_etape(self):
        mid, carte = self.jusqua_la_carte()
        fid = self.formalite(mid)
        taches5614.corriger_resultat(self.desk, mid, 'formalite_navigateur', '', AVOCAT)
        self.tourner(mid)
        self.assertEqual(self.desk.db.execute('SELECT COUNT(*) FROM formalites56109').fetchone()[0], 1)
        self.assertEqual(self.desk.db.execute('SELECT COUNT(*) FROM delegation56118_etapes WHERE mission=?', (mid,)).fetchone()[0], 1)
        self.assertEqual(self.formalite(mid), fid)
        self.assertEqual(len(F.pieces(self.desk, fid)), 4)                            # aucune pièce jointe deux fois

    def test_poste_fichiers_dans_le_recu_chemins_seulement(self):
        class Executeur:
            def fichiers(self, desk, seance):
                return [DOSSIER + '/Pièces récupérées/recap.txt']
        self.assertTrue(hasattr(D.ExecuteurNavigateur, 'fichiers'))
        self.assertEqual(D._dossier_local(self.desk, {'ordre': json.dumps({'consigne': {'dossier': MID}})}), MID)
        self.assertEqual(D._dossier_local(self.desk, {'ordre': json.dumps({'consigne': {'dossier': 'DOS-999'}})}), '')
        self.assertEqual(Executeur().fichiers(self.desk, 's'), [DOSSIER + '/Pièces récupérées/recap.txt'])


if __name__ == '__main__':
    unittest.main()
