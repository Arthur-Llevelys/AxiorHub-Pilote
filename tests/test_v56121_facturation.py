"""5.6.121 (lot FA) : facturation proposée (convention, temps, livrables), barème des diligences, relances graduées, relevés bancaires CSV et OFX,
tableau de bord. Données fictives (DURAND, MARTIN, DOS-001, domaine example.test), dates relatives au jour du cabinet, aucun service réel :
toute résolution de nom hors de la machine locale est refusée."""
from datetime import date, timedelta
import json
import socket
import unittest
from unittest.mock import patch

import test_v5697_gestion as g97
from dates_relatives import jour
from agent import banque56121 as B, facturation5653 as fact, facturation56121 as FA, facturation_web56121 as W, gestion56109 as G
from agent import honoraires5697 as hon, relances5636 as rel, time500
from agent.common import Stop

MID, MID2 = g97.MID, g97.MID2
AVOCAT, ASSISTANT, ADMIN = g97.AVOCAT, g97.ASSISTANT, g97.ADMIN
DRAFT = 'agent.webmail5628.save'
_VRAI_GETADDRINFO = socket.getaddrinfo


def _local_seulement(host, *args, **kwargs):
    if str(host) not in ('localhost', '127.0.0.1', '::1'):
        raise OSError('résolution refusée dans les essais : %s' % host)
    return _VRAI_GETADDRINFO(host, *args, **kwargs)


class Base(g97.Base):
    def setUp(self):
        super().setUp()
        p = patch('socket.getaddrinfo', side_effect=_local_seulement)
        p.start()
        self.addCleanup(p.stop)
        fact.save_entity(self.desk, *ADMIN, g97.ENTITE)
        fact.save_client(self.desk, *AVOCAT, MID, g97.CLIENT)

    # ---------------------------------------------------------------- aides
    def temps(self, n, minutes=60, label='Analyse des pièces (fictive)', mid=MID, auteur=None):
        return time500.add_manual(self.desk, mid, jour(n).isoformat(), minutes, label, '200', auteur or AVOCAT[0])['entry_id']

    def jalon(self, montant='1500', libelle='Remise du projet de CGV (fictif)'):
        j = hon.ajouter_jalon(self.desk, AVOCAT, MID, {'cle': self.cle(), 'libelle': libelle, 'montant_ht': montant})
        return hon.jalon_atteint(self.desk, AVOCAT, j['id'], j['revision'])

    def convention(self, mode='forfait', montant='3000', provision_pct=None):
        c = fact.prepare(self.desk, *AVOCAT, 'convention', MID, {'mode': mode, 'mission': 'Mission fictive', 'lignes': [
            {'nature': 'honoraires', 'libelle': 'Honoraires convenus', 'quantite': '1', 'prix_unitaire_ht': montant}]}, '')
        snap = c['snapshot']
        if provision_pct:
            snap['provision_pct'] = provision_pct
        self.desk.db.execute("UPDATE b53_documents SET state='approuve', snapshot_json=? WHERE id=?", (json.dumps(snap, ensure_ascii=False), c['id']))
        self.desk.db.commit()
        return c

    def facture_emise(self, ht='750', mid=MID):
        d = fact.prepare(self.desk, *AVOCAT, 'facture', mid, {'sous_type': 'libre', 'date_prestation': jour(0).isoformat(), 'lignes': [
            {'nature': 'honoraires', 'libelle': 'Consultation (fictive)', 'quantite': '1', 'prix_unitaire_ht': ht}]}, '')
        d = fact.approve(self.desk, *AVOCAT, d['id'], d['version'])
        return fact.issue(self.desk, *AVOCAT, d['id'], 'emission-' + self.cle())

    def echue_depuis(self, d, jours):
        snap = json.loads(self.desk.db.execute('SELECT snapshot_json FROM b53_documents WHERE id=?', (d['id'],)).fetchone()[0])
        snap['dates']['echeance'] = jour(-jours).isoformat()
        self.desk.db.execute('UPDATE b53_documents SET snapshot_json=?, issue_date=? WHERE id=?', (json.dumps(snap, ensure_ascii=False), jour(-jours - 30).isoformat(), d['id']))
        self.desk.db.commit()

    def props(self, mid=MID):
        return FA.propositions(self.desk, AVOCAT, mid, detecter_avant=False)


# ==================================================================================================== FA10 barème des diligences
class Bareme(Base):
    def test_valeurs_par_defaut_a_confirmer(self):
        b = FA.bareme(self.desk)
        lignes = {l['id']: l for l in b['lignes']}
        self.assertEqual((lignes['appel']['minutes'], lignes['conclusions']['minutes'], lignes['audience_plaidoirie']['minutes']), (15, 360, 180))
        self.assertIsNone(lignes['deplacement']['minutes'])                                  # temps réel
        self.assertFalse(b['confirme'])
        self.assertFalse(b['taux_confirme'])
        self.assertEqual(b['taux_defaut_cents'], 20000)
        html = W.section_bareme_html(self.desk, '/p', *ADMIN)
        self.assertIn('à confirmer', html)
        self.assertIn('Mise en demeure', html)

    def test_bareme_modifie_puis_utilise(self):
        data = {'lignes': [dict(l, minutes=300 if l['id'] == 'conclusions' else l['minutes']) for l in FA.bareme(self.desk)['lignes']],
                'nouvelle_libelle': 'Constitution de société (fictive)', 'nouvelle_mode': 'forfait', 'nouvelle_montant': '1200', 'taux_defaut': '250'}
        out = FA.enregistrer_bareme(self.desk, ADMIN, data)
        b = out['bareme']
        self.assertTrue(b['confirme'] and b['taux_confirme'])
        self.assertEqual(b['taux_defaut_cents'], 25000)
        c = FA.chiffrer_diligence(self.desk, MID, 'conclusions')
        self.assertEqual((c['minutes'], c['taux_cents'], c['montant_cents']), (300, 25000, 125000))     # 5 h × 250 € : calcul du code
        forfait = next(l for l in b['lignes'] if l['libelle'].startswith('Constitution'))
        self.assertEqual((forfait['mode'], forfait['montant_cents']), ('forfait', 120000))
        cle = 'fa-essai-' + self.cle()
        r = FA.ajouter_diligence(self.desk, AVOCAT, MID, {'cle': cle, 'ligne': 'conclusions', 'minutes': '270', 'jour': jour(-1).isoformat()})
        self.assertEqual((r['nature'], r['minutes'], r['montant_cents']), ('temps', 270, 112500))         # durée ajustée par l'avocat
        entree = self.desk.db.execute('SELECT * FROM time500_entries WHERE id=?', (r['id'],)).fetchone()
        self.assertEqual((entree['minutes'], entree['rate_cents']), (270, 25000))
        source = self.desk.db.execute("SELECT apres FROM gestion_journal5697 WHERE objet='diligence_bareme' AND objet_id=?", (r['id'],)).fetchone()
        self.assertEqual(json.loads(source['apres'])['ligne'], 'conclusions')                          # la ligne garde sa source
        again = FA.ajouter_diligence(self.desk, AVOCAT, MID, {'cle': cle, 'ligne': 'conclusions', 'minutes': '270', 'jour': jour(-1).isoformat()})
        self.assertEqual(again['id'], r['id'])                                                            # même clé : aucun second temps
        f = FA.ajouter_diligence(self.desk, AVOCAT, MID, {'cle': 'fa-essai-' + self.cle(), 'ligne': forfait['id']})
        self.assertEqual((f['nature'], f['montant_cents']), ('jalon', 120000))
        self.assertEqual(self.desk.db.execute('SELECT etat FROM jalons5697 WHERE id=?', (f['id'],)).fetchone()[0], 'facturable')
        FA.enregistrer_bareme(self.desk, ADMIN, {'remettre_defaut': '1'})
        self.assertFalse(FA.bareme(self.desk)['confirme'])

    def test_bareme_refus_et_droits(self):
        lignes = FA.bareme(self.desk)['lignes']
        with self.assertRaisesRegex(Stop, 'fa56121_bareme_invalide'):
            FA.enregistrer_bareme(self.desk, ADMIN, {'lignes': lignes + [dict(lignes[0], id='')]})          # nom en double
        with self.assertRaisesRegex(Stop, 'fa56121_bareme_invalide'):
            FA.enregistrer_bareme(self.desk, ADMIN, {'lignes': [{'libelle': 'Forfait sans montant', 'mode': 'forfait', 'minutes': ''}]})
        with self.assertRaisesRegex(Stop, 'fa56121_role_insuffisant'):                                # décision de l'avocat : l'assistant n'a aucun droit
            FA.enregistrer_bareme(self.desk, ASSISTANT, {'lignes': lignes})
        modifiees = [dict(l, minutes=45) if l['id'] == 'appel' else l for l in lignes]
        self.assertIn('bareme', FA.enregistrer_bareme(self.desk, AVOCAT, {'lignes': modifiees}))     # un avocat modifie le barème lui-même
        j = FA.journal_bareme(self.desk)[0]
        self.assertEqual((j['par'], j['role'], j['action']), (AVOCAT[0], 'avocat', 'modification'))
        avant = {l['id']: l['minutes'] for l in json.loads(j['avant'])['lignes']}
        apres = {l['id']: l['minutes'] for l in json.loads(j['apres'])['lignes']}
        self.assertEqual((avant['appel'], apres['appel']), (15, 45))                                   # ancienne et nouvelle valeur
        with self.assertRaisesRegex(Stop, 'fa56121_duree_requise'):
            FA.ajouter_diligence(self.desk, AVOCAT, MID, {'cle': 'fa-essai-' + self.cle(), 'ligne': 'deplacement'})   # temps réel : durée exigée
        self.assertTrue(FA.MESSAGES['fa56121_duree_requise'])

    def test_formulaire_du_parametre(self):
        data = {'l0_id': 'appel', 'l0_libelle': 'Appel téléphonique', 'l0_minutes': '10', 'l0_mode': 'temps', 'l1_id': 'courriel', 'l1_libelle': 'Courriel',
                'l1_minutes': '20', 'l1_mode': 'temps', 'l1_supprimer': True, 'intervenant_compte': 'martin@example.test', 'intervenant_taux': '180'}
        b = FA.enregistrer_bareme(self.desk, ADMIN, data)['bareme']
        self.assertEqual([(l['id'], l['minutes']) for l in b['lignes']], [('appel', 10)])
        self.assertEqual(FA.taux_pour(self.desk, MID2, 'martin@example.test'), (18000, 'taux de l’intervenant'))
        time500.set_terms(self.desk, MID, 'horaire', '300')
        self.assertEqual(FA.taux_pour(self.desk, MID, 'martin@example.test'), (30000, 'conditions du dossier'))   # la convention du dossier prime


# ==================================================================================================== FA1 onglet et ajustements
class Onglet(Base):
    def test_entete_avec_sources_et_modes(self):
        self.convention('temps', '0', provision_pct='30')
        FA.enregistrer_reglages_dossier(self.desk, AVOCAT, MID, {'mensuel': True, 'a_la_remise': True, 'resultat': '10 % des sommes obtenues (fictif)',
                                                                 'taux_interets': '12'})
        e = FA.entete(self.desk, AVOCAT, MID)
        modes = ' | '.join(m['valeur'] for m in e['mode'])
        self.assertIn('Temps passé', modes)
        self.assertIn('Provision (30 %)', modes)
        self.assertIn('Honoraire de résultat prévu', modes)
        self.assertTrue(all(m['source'] for m in e['mode']))
        self.assertIn('convention approuvée', e['mode'][0]['source'])
        self.assertIn('chaque mois', e['periodicite']['valeur'])
        self.assertIn('professionnel', e['client']['valeur'])
        self.assertTrue(e['tva']['source'] and e['echeance']['source'] and e['prochaine_facture']['source'])

    def test_elements_etats_filtres_et_totaux(self):
        t1 = self.temps(-10, 60)
        self.temps(-2, 30, 'Courriel au client (fictif)')
        hon.saisir_frais(self.desk, AVOCAT, MID, {'cle': self.cle(), 'nature': 'debours', 'montant_ht': '35', 'libelle': 'Droit de plaidoirie (fictif)',
                                                  'jour': jour(-1).isoformat()})
        self.desk.db.execute("INSERT INTO time500_proposals VALUES('p-essai',?,?,1,45,'x','a_valider','x','','')", (MID, jour(-1).isoformat()))
        self.desk.db.commit()
        el = FA.elements(self.desk, AVOCAT, MID)
        etats = {l['id']: l['etat'] for l in el['lignes']}
        self.assertEqual(etats[t1], 'valide')
        self.assertEqual(etats['p-essai'], 'propose')
        self.assertEqual(el['totaux']['honoraires'], 30000)
        self.assertEqual(el['totaux']['debours'], 3500)
        self.assertEqual(el['estimations_cents'], 15000)                                             # estimation montrée à part, non additionnée
        self.assertEqual(len(FA.elements(self.desk, AVOCAT, MID, 'non_factures', jour(-3).isoformat())['lignes']), 3)
        FA.preparer_facture(self.desk, AVOCAT, MID, {'elements': [t1]})
        el = FA.elements(self.desk, AVOCAT, MID, 'tous')
        self.assertEqual({l['id']: l['etat'] for l in el['lignes']}[t1], 'reserve')
        html = W.onglet_html(self.desk, {'owner': AVOCAT[0]}, '/p', {'id': MID}, {})
        for morceau in ('Convention et conditions', 'Éléments à facturer', 'Préparer la facture', 'Fiche de pré-facturation', 'Diligences du barème',
                        'Chronomètre de facturation', 'temps validé', 'Réservé'):
            self.assertIn(morceau, html)
        fiche = W.onglet_html(self.desk, {'owner': AVOCAT[0]}, '/p', {'id': MID}, {'fiche': '1'})
        self.assertIn('Fiche de pré-facturation', fiche)
        self.assertIn('ce n’est pas une facture', fiche)

    def test_ajustement_motive_et_aucune_double_facturation(self):
        t1 = self.temps(-10, 90)
        with self.assertRaisesRegex(Stop, 'fa56121_motif_requis'):
            FA.ajuster(self.desk, AVOCAT, MID, {'kind': 'temps', 'element': t1, 'sens': 'reduction', 'forme': 'montant', 'valeur': '50'})
        with self.assertRaisesRegex(Stop, 'fa56121_role_insuffisant'):
            FA.ajuster(self.desk, ASSISTANT, MID, {'kind': 'temps', 'element': t1, 'sens': 'reduction', 'forme': 'montant', 'valeur': '50', 'motif': 'x'})
        with self.assertRaisesRegex(Stop, 'fa56121_ajustement_negatif'):
            FA.ajuster(self.desk, AVOCAT, MID, {'kind': 'temps', 'element': t1, 'sens': 'reduction', 'forme': 'montant', 'valeur': '300', 'motif': 'Trop'})
        a = FA.ajuster(self.desk, AVOCAT, MID, {'kind': 'temps', 'element': t1, 'sens': 'reduction', 'forme': 'pourcentage', 'valeur': '10', 'motif': 'Geste (fictif)'})
        self.assertEqual((a['base_cents'], a['montant_cents']), (30000, 27000))
        a = FA.ajuster(self.desk, AVOCAT, MID, {'kind': 'temps', 'element': t1, 'sens': 'majoration', 'forme': 'montant', 'valeur': '20,50', 'motif': 'Urgence (fictive)'})
        self.assertEqual(a['montant_cents'], 32050)
        self.assertEqual(self.desk.db.execute("SELECT COUNT(*) FROM fa56121_ajustements WHERE element_id=? AND etat='actif'", (t1,)).fetchone()[0], 1)
        out = FA.preparer_facture(self.desk, AVOCAT, MID, {})
        d = fact.get(self.desk, out['id'])
        self.assertEqual(d['snapshot']['totaux']['ht_cents'], 32050)
        self.assertEqual(d['snapshot']['lignes'][0]['sources'][0]['id'], t1)                          # la ligne garde sa source
        self.assertNotIn('Urgence', d['snapshot']['lignes'][0]['libelle'])                           # le motif reste interne
        with self.assertRaisesRegex(Stop, 'fa56121_rien_a_facturer'):
            FA.preparer_facture(self.desk, AVOCAT, MID, {})
        with self.assertRaisesRegex(Stop, 'fa56121_element_reserve'):
            FA.ajuster(self.desk, AVOCAT, MID, {'kind': 'temps', 'element': t1, 'sens': 'reduction', 'forme': 'montant', 'valeur': '1', 'motif': 'x'})
        motif = self.desk.db.execute("SELECT motif FROM gestion_journal5697 WHERE objet='ajustement' AND objet_id=? ORDER BY id DESC", (t1,)).fetchone()[0]
        self.assertEqual(motif, 'Urgence (fictive)')

    def test_duree_facturee(self):
        t1 = self.temps(-5, 120)
        a = FA.ajuster(self.desk, AVOCAT, MID, {'kind': 'temps', 'element': t1, 'forme': 'duree', 'valeur': '90', 'motif': 'Temps de recherche réduit'})
        self.assertEqual(a['montant_cents'], 30000)
        d = fact.get(self.desk, FA.preparer_facture(self.desk, AVOCAT, MID, {})['id'])
        self.assertEqual(d['snapshot']['lignes'][0]['montant_ht_cents'], 30000)
        self.assertIn('durée facturée : 1 h 30', d['snapshot']['lignes'][0]['libelle'])

    def test_demande_de_provision(self):
        with self.assertRaisesRegex(Stop, 'fa56121_convention_requise'):
            FA.preparer_provision(self.desk, AVOCAT, MID, {})
        self.convention('forfait', '3000')
        out = FA.preparer_provision(self.desk, AVOCAT, MID, {'pourcentage': '30'})
        d = fact.get(self.desk, out['id'])
        self.assertEqual((d['subtype'], d['state'], d['number']), ('provision', 'brouillon', None))
        self.assertEqual(d['snapshot']['totaux']['ht_cents'], 90000)                                 # 30 % de 3 000 € : calcul du code
        with self.assertRaisesRegex(Stop, 'fa56121_pourcentage_invalide'):
            FA.preparer_provision(self.desk, AVOCAT, MID, {'pourcentage': '130'})

    def test_dossier_reserve_refus_neutre(self):
        with self.assertRaisesRegex(Stop, 'fa56121_dossier_absent'):
            FA.elements(self.desk, g97.AUTRE, MID2)

    def test_chronometre_propose_une_diligence(self):
        from datetime import datetime, timezone
        FA.chrono_demarrer(self.desk, AVOCAT, MID, {'libelle': 'Analyse de la jurisprudence (fictive)'})
        with self.assertRaisesRegex(Stop, 'fa56121_chrono_deja_lance'):
            FA.chrono_demarrer(self.desk, AVOCAT, MID, {})
        debut = datetime.fromisoformat(self.desk.db.execute('SELECT debut FROM fa56121_chronos').fetchone()[0])
        out = FA.chrono_arreter(self.desk, AVOCAT, {}, maintenant=debut + timedelta(minutes=47))
        self.assertEqual(out['minutes'], 47)
        row = self.desk.db.execute('SELECT * FROM prefact_diligences56109 WHERE id=?', (out['diligence'],)).fetchone()
        self.assertEqual((row['minutes'], row['origine_duree'], row['statut']), (47, 'mesuree', 'a_valider'))
        self.assertEqual(self.desk.db.execute('SELECT COUNT(*) FROM time500_entries').fetchone()[0], 0)       # aucun temps sans validation

    def test_rattacher_une_source_au_bareme(self):
        self.assertEqual(FA._ligne_pour('Conclusions récapitulatives n° 2'), 'conclusions_recap')
        self.assertEqual(FA._ligne_pour('Audience de mise en état'), 'audience_procedure')
        self.assertEqual(FA._ligne_pour('Projet de mise en demeure'), 'mise_en_demeure')
        G.ensure_schema(self.desk)
        with patch.object(time500, 'collect', return_value=([{'ref': 'liv|essai-1', 'kind': 'livrable', 'day': jour(-2).isoformat(), 'minutes': 15,
                                                               'label': 'Conclusions en réponse (fictives)'}], 0)):
            out = FA.proposer_diligences(self.desk, AVOCAT, MID)
        self.assertEqual(out['diligences'], 1)
        row = self.desk.db.execute("SELECT * FROM prefact_diligences56109 WHERE source_id='essai-1'").fetchone()
        self.assertEqual((row['minutes'], row['origine_duree'], row['statut']), (360, 'estimee', 'estimation_a_confirmer'))
        self.assertTrue(row['bareme'].startswith('diligences56121:conclusions'))
        self.assertEqual(self.desk.db.execute('SELECT COUNT(*) FROM time500_entries').fetchone()[0], 0)


# ==================================================================================================== FA2 propositions au bon moment
class Propositions(Base):
    def test_temps_passe_mois_ecoule_elements_valides_seulement(self):
        debut_mois = jour(0).replace(day=1)
        avant = (debut_mois - timedelta(days=5)).isoformat()
        t_ancien = time500.add_manual(self.desk, MID, avant, 60, 'Analyse (fictive)', '200', AVOCAT[0])['entry_id']
        t_courant = time500.add_manual(self.desk, MID, jour(0).isoformat(), 30, 'Courriel (fictif)', '200', AVOCAT[0])['entry_id']
        hon.saisir_frais(self.desk, AVOCAT, MID, {'cle': self.cle(), 'nature': 'frais', 'montant_ht': '10', 'libelle': 'Copies (fictives)', 'jour': avant})
        self.desk.db.execute("INSERT INTO time500_proposals VALUES('p-essai',?,?,1,45,'x','a_valider','x','','')", (MID, avant))
        self.desk.db.commit()
        self.assertEqual(FA.detecter(self.desk), 1)
        p = self.props()
        self.assertEqual(len(p), 1)
        self.assertEqual(p[0]['declencheur'], 'mensuel')
        ids = {e['id'] for e in p[0]['elements']}
        self.assertIn(t_ancien, ids)
        self.assertNotIn(t_courant, ids)                                                               # mois en cours : pas encore
        self.assertNotIn('p-essai', ids)                                                               # estimation non validée : jamais proposée
        self.assertEqual(p[0]['total_ht_cents'], 20000 + 1000)
        self.assertIn('mois de', p[0]['libelle_propose'])
        self.assertEqual(FA.detecter(self.desk), 0)                                                    # rejouer : aucune nouvelle proposition

    def test_forfait_jalon_puis_mensuel_sans_doublon(self):
        avant = (jour(0).replace(day=1) - timedelta(days=3)).isoformat()
        t = time500.add_manual(self.desk, MID, avant, 60, 'Réunion (fictive)', '200', AVOCAT[0])['entry_id']
        j = self.jalon()
        self.assertEqual(FA.detecter(self.desk), 1)                                                    # le jalon emporte aussi les temps validés
        p = self.props()
        self.assertEqual([x['declencheur'] for x in p], ['jalon'])
        self.assertEqual({e['id'] for e in p[0]['elements']}, {j['id'], t})
        self.assertEqual(self.desk.db.execute("SELECT COUNT(*) FROM fa56121_propositions WHERE declencheur='mensuel'").fetchone()[0], 0)
        out = FA.preparer_proposition(self.desk, AVOCAT, {'id': p[0]['id']})
        self.assertEqual(fact.get(self.desk, out['id'])['snapshot']['totaux']['ht_cents'], 150000 + 20000)
        self.assertEqual(self.props(), [])
        self.assertEqual(FA.detecter(self.desk), 0)                                                    # éléments réservés : rien à reproposer
        self.assertEqual(self.desk.db.execute("SELECT etat FROM fa56121_propositions WHERE id=?", (p[0]['id'],)).fetchone()[0], 'preparee')

    def test_mixte_livrable_remis(self):
        t1 = self.temps(-4, 60)
        self.convention('forfait', '2000')
        now = jour(-1).isoformat() + 'T10:00:00+00:00'
        self.desk.db.execute("INSERT INTO remises5697(id,matter,cle,destinataire,destinataire_type,canal,etat,cree_par,created,updated) VALUES(?,?,?,?,?,?,?,?,?,?)",
                             ('rem-essai', MID, 'cle-remise-essai', g97.CLIENT_MAIL, 'client', 'nextcloud', 'transmise', AVOCAT[0], now, now))
        self.desk.db.commit()
        t2 = self.temps(0, 30)                                                                         # après la remise : pas dans cette proposition
        FA.detecter(self.desk)
        livr = [x for x in self.props() if x['declencheur'] == 'livrable']
        self.assertEqual(len(livr), 1)
        self.assertEqual({e['id'] for e in livr[0]['elements']}, {t1})
        self.assertNotIn(t2, {e['id'] for x in self.props() for e in x['elements']})

    def test_resultat_prevu_jamais_facture_d_office(self):
        FA.enregistrer_reglages_dossier(self.desk, AVOCAT, MID, {'mensuel': True, 'a_la_remise': True, 'resultat': '10 % des sommes obtenues (fictif)'})
        self.temps(-60, 60)
        FA.detecter(self.desk)
        for p in self.props():
            self.assertFalse(any('résultat' in (e['libelle'] or '').lower() for e in p['elements']))
        self.assertIn('Honoraire de résultat prévu', ' '.join(m['valeur'] for m in FA.entete(self.desk, AVOCAT, MID)['mode']))

    def test_ecarter_puis_reproposer_au_declencheur_suivant(self):
        self.temps(-45, 60)
        FA.detecter(self.desk)
        p = self.props()[0]
        FA.ecarter_proposition(self.desk, AVOCAT, {'id': p['id'], 'motif': 'Attendre la fin de la phase'})
        self.assertEqual(self.props(), [])
        self.assertEqual(FA.detecter(self.desk), 0)                                                    # même mois : pas de seconde carte
        self.temps(-1, 60)
        FA.enregistrer_reglages_dossier(self.desk, AVOCAT, MID, {'mensuel': True, 'a_la_remise': True, 'seuil_heures': '1,5'})
        self.assertEqual(FA.detecter(self.desk), 1)                                                    # seuil de 1 h 30 atteint : nouvelle carte
        self.assertEqual(self.props()[0]['declencheur'], 'seuil')

    def test_provision_avant_audience(self):
        self.convention('forfait', '3000', provision_pct='30')
        self.desk.db.execute("CREATE TABLE IF NOT EXISTS deadlines450(id TEXT PRIMARY KEY, matter TEXT NOT NULL, rule_id TEXT NOT NULL, start_event TEXT NOT NULL, "
                             "start_date TEXT NOT NULL, regime_date TEXT NOT NULL DEFAULT '', distance TEXT NOT NULL DEFAULT 'none', alsace INTEGER NOT NULL DEFAULT 0, "
                             "due TEXT NOT NULL DEFAULT '', calc TEXT NOT NULL DEFAULT '{}', error TEXT NOT NULL DEFAULT '', source_path TEXT NOT NULL DEFAULT '', "
                             "source_excerpt TEXT NOT NULL DEFAULT '', status TEXT NOT NULL, origin TEXT NOT NULL, calendar_uid TEXT NOT NULL DEFAULT '', "
                             "calendar_state TEXT NOT NULL DEFAULT '', act_prepared INTEGER NOT NULL DEFAULT 0, note TEXT NOT NULL DEFAULT '', created TEXT NOT NULL, updated TEXT NOT NULL)")
        self.desk.db.execute("INSERT INTO deadlines450(id,matter,rule_id,start_event,start_date,due,status,origin,created,updated) VALUES('dl-essai',?,'audience_fictive',"
                             "'x',?,?,'confirmee','essai','x','x')", (MID, jour(-5).isoformat(), jour(12).isoformat()))
        self.desk.db.commit()
        FA.detecter(self.desk)
        p = [x for x in self.props() if x['declencheur'] == 'provision']
        self.assertEqual(len(p), 1)
        self.assertEqual(p[0]['provision_cents'], 90000)
        out = FA.preparer_proposition(self.desk, AVOCAT, {'id': p[0]['id']})
        self.assertEqual(fact.get(self.desk, out['id'])['subtype'], 'provision')
        self.assertEqual(FA.detecter(self.desk), 0)                                                    # provision récente : pas de nouvelle demande

    def test_situation_du_cabinet(self):
        self.temps(-45, 60)
        cartes = FA.factures_pretes(self.desk, AVOCAT)
        self.assertEqual(len(cartes), 1)
        self.assertEqual(FA.factures_pretes(self.desk, ('sans.droit@example.test', 'invite')), [])
        html = W.cartes_situation_html(self.desk, AVOCAT, '/p')
        self.assertIn('Facture prête à relire', html)
        self.assertIn('rien n’est émis sans votre geste', html)


# ==================================================================================================== FA7 relances graduées
class Relances(Base):
    def preparer(self, n_jours):
        return rel.prepare(self.desk, today=jour(n_jours), refresh=False)['created']

    def rows(self):
        rel.schema(self.desk)
        return self.desk.db.execute('SELECT * FROM relances5636 ORDER BY id').fetchall()

    def textes(self, kind):
        d = self.facture_emise()                                                                       # émise pour un client professionnel
        client = dict(g97.CLIENT, kind=kind, version=fact.client(self.desk, MID).get('version') or 0)
        if kind != 'professionnel':
            client.update(nom='DURAND Marie (fictive)', siren='')                                       # un particulier n'a jamais de SIREN
        fact.save_client(self.desk, *AVOCAT, MID, client)                                              # qualité relue au moment de la relance
        doc = self.desk.db.execute('SELECT * FROM b53_documents WHERE id=?', (d['id'],)).fetchone()
        return [FA.texte_relance(self.desk, n, doc, '900,00 €', jour(-20).isoformat(), 'Le cabinet (fictif)', True) for n in (1, 2, 3)]

    def test_professionnel_chaque_palier(self):
        (s1, b1, n1), (s2, b2, n2), (s3, b3, n3) = self.textes('professionnel')
        self.assertTrue(s1.startswith('Relance amiable'))
        self.assertNotIn('40 €', b1)
        self.assertIn('Moyens de paiement', b1)
        for b in (b2, b3):
            self.assertIn('40 €', b)
            self.assertIn('article D441-5 du code de commerce', b)
            self.assertIn('article L441-10 du code de commerce', b)
        self.assertIn('suspendre nos diligences', b2)
        self.assertIn('en temps utile', b2)
        self.assertTrue(any('Suspension des diligences' in n for n in n2))
        self.assertTrue(s3.startswith('Mise en demeure'))
        self.assertIn('mettons en demeure', b3)
        self.assertIn('[Signature de l’avocat]', b3)
        self.assertTrue(any('à relire et à signer' in n for n in n3))
        for b in (b1, b2, b3):
            self.assertNotIn(MID, b)

    def test_consommateur_aucune_mention_professionnelle(self):
        for s, b, notes in self.textes('consommateur'):
            for interdit in ('40 €', 'L441-10', 'D441-5', 'code de commerce', 'indemnité forfaitaire', 'Banque centrale'):
                self.assertNotIn(interdit, b)
        b2 = self.textes('consommateur')[1][1]
        self.assertIn('taux légal', b2)

    def test_qualite_inconnue_et_taux_convenu(self):
        for s, b, notes in self.textes(''):
            self.assertNotIn('40 €', b)
            self.assertNotIn('taux légal', b)
        self.assertTrue(any('Qualité du client non renseignée' in n for n in notes))
        FA.enregistrer_reglages_dossier(self.desk, AVOCAT, MID, {'mensuel': True, 'taux_interets': '9,5'})
        m = FA.mentions_retard(self.desk, MID)
        self.assertEqual(m['mentions'], [])                                                           # qualité inconnue : rien, même avec un taux
        fact.save_client(self.desk, *AVOCAT, MID, dict(g97.CLIENT, kind='professionnel', version=fact.client(self.desk, MID)['version']))
        m = FA.mentions_retard(self.desk, MID)
        self.assertIn('9,5 % convenu', m['mentions'][0])
        self.assertTrue(m['indemnite_40'])

    def test_dossier_quebecois(self):
        from agent import juridiction56120 as J
        with patch.object(J, 'droit', return_value='CA-QC'):
            m = FA.mentions_retard(self.desk, MID)
            self.assertEqual(m['mentions'], [fact.INTERETS_CA])
            self.assertFalse(m['indemnite_40'])
            s, b, n = self.textes('professionnel')[1]
        self.assertNotIn('40 €', b)
        self.assertNotIn('code de commerce', b)

    def test_paliers_prepares_et_mise_en_demeure_signee(self):
        d = self.facture_emise('750')
        self.echue_depuis(d, 0)
        self.assertEqual(self.preparer(16), 1)
        r = self.rows()[-1]
        self.assertTrue(r['subject'].startswith('Relance amiable'))
        self.assertIn('(Relance amiable)', rel.page_html(self.desk, '/p', {}))
        for row in self.rows():
            rel.dismiss(self.desk, row['id'])
        self.desk.db.execute("UPDATE relances5636 SET updated='2000-01-01T00:00:00+00:00'")
        self.desk.db.commit()
        self.assertEqual(self.preparer(31), 1)
        r2 = self.rows()[-1]
        self.assertEqual(r2['level'], 2)
        self.assertIn('40 €', r2['body'])
        page = rel.page_html(self.desk, '/p', {})
        self.assertIn('Pour vous (non envoyé)', page)                                                  # notes à l'avocat, hors du message
        self.assertIn('Suspension des diligences', page)
        self.assertNotIn('Suspension des diligences', r2['body'])
        rel.dismiss(self.desk, r2['id'])
        self.desk.db.execute("UPDATE relances5636 SET updated='2000-01-01T00:00:00+00:00'")
        self.desk.db.commit()
        self.assertEqual(self.preparer(61), 1)
        r3 = self.rows()[-1]
        self.assertEqual(r3['level'], 3)
        self.assertTrue(r3['subject'].startswith('Mise en demeure'))
        self.assertIn('J’ai relu ce projet de mise en demeure', rel.page_html(self.desk, '/p', {}))
        from agent.erreurs5634 import Qualified
        with patch(DRAFT, side_effect=AssertionError('aucun dépôt')):
            with self.assertRaises(Qualified) as ctx:
                rel.deposit(self.desk, r3['id'], {})
        self.assertEqual(str(ctx.exception), 'relance_a_signer')
        with patch(DRAFT, return_value={'uid': '9'}) as save:
            out = rel.deposit(self.desk, r3['id'], {'signe': '1'})
        self.assertIn('rien n’est envoyé', out['message'])
        self.assertEqual(save.call_count, 1)

    def test_modele_doux_conserve(self):
        rel.save_settings(self.desk, {'enabled': True, 'formulaire5688': '1', 'factures_internes': True, 'palier_1': '15', 'palier_2': '30', 'palier_3': '60',
                                      'modele': 'doux'})
        d = self.facture_emise()
        self.echue_depuis(d, 0)
        self.assertEqual(self.preparer(16), 1)
        self.assertTrue(self.rows()[-1]['subject'].startswith('Rappel'))
        self.assertEqual(self.rows()[-1]['notes'], '')

    def test_arrets_litige_echeancier_promesse(self):
        d = self.facture_emise()
        self.echue_depuis(d, 0)
        FA.suspendre_relance(self.desk, AVOCAT, {'invoice': 'b53:' + d['id'], 'nature': 'echeancier', 'motif': 'Trois mensualités (fictif)'})
        self.assertEqual(self.preparer(16), 0)
        s = self.desk.db.execute("SELECT id FROM fa56121_suspensions").fetchone()[0]
        FA.lever_suspension(self.desk, AVOCAT, {'id': s})
        with self.assertRaisesRegex(Stop, 'fa56121_suspension_invalide'):
            FA.suspendre_relance(self.desk, AVOCAT, {'invoice': d['id'], 'nature': 'promesse', 'jusqu_au': jour(-1).isoformat()})
        FA.suspendre_relance(self.desk, AVOCAT, {'invoice': d['id'], 'nature': 'promesse', 'jusqu_au': jour(20).isoformat()})
        self.assertIn('promesse de paiement', FA.motif_arret_relance(self.desk, d['id'], jour(16)))
        self.assertEqual(self.preparer(16), 0)
        self.assertEqual(FA.motif_arret_relance(self.desk, d['id'], jour(25)), '')                   # promesse échue : la relance reprend
        out = rel.api_post(self.desk, 'relances/suspendre', {'invoice': d['id'], 'nature': 'echeancier'}, AVOCAT[0], 'avocat')
        self.assertIn('Échéancier accordé', out['message'])

    def test_pennylane_payee_aucune_relance(self):
        d = self.facture_emise()
        self.echue_depuis(d, 0)
        FA.lier_pennylane(self.desk, AVOCAT, {'document': d['id'], 'reference': 'PL-FICTIVE-1'})
        appels = []

        def faux(desk, owner, role, tool, params, matter=''):
            appels.append((tool, params, matter))
            return {'resultat': {'etat': 'paid', 'reste_du': '0', 'montant': '900'}}
        out = FA.lire_pennylane(self.desk, AVOCAT, d['id'], appeler=faux)
        self.assertEqual(out['reste_du_cents'], 0)
        self.assertEqual(appels, [('facturation.etat', {'remote_ref': 'PL-FICTIVE-1'}, MID)])
        self.assertIn('Pennylane', FA.motif_arret_relance(self.desk, d['id']))
        self.assertEqual(self.preparer(16), 0)


# ==================================================================================================== FA12 relevés bancaires
CSV_RELEVE = ('Relevé de compte fictif\nCompte;FR76 0000 FICTIF\n\nDate;Libellé;Débit;Crédit;Référence\n{j1};VIR SEPA DURAND SAS {num};;900,00;VIR-0001\n'
              '{j2};PRLV FOURNISSEUR FICTIF;45,10;;\n{j3};VIR MARTIN;;123,45;\n')
OFX_RELEVE = ('OFXHEADER:100\nDATA:OFXSGML\nVERSION:102\n\n<OFX><BANKMSGSRSV1><STMTTRNRS><STMTRS><CURDEF>EUR<BANKACCTFROM><BANKID>00000<ACCTID>00000FICTIF'
              '</BANKACCTFROM><BANKTRANLIST><STMTTRN><TRNTYPE>CREDIT<DTPOSTED>{d1}<TRNAMT>300.00<FITID>FIT-0001<NAME>VIREMENT DURAND<MEMO>ACOMPTE {num}'
              '</STMTTRN><STMTTRN><TRNTYPE>DEBIT<DTPOSTED>{d1}<TRNAMT>-12.00<FITID>FIT-0002<NAME>FRAIS BANCAIRES</STMTTRN></BANKTRANLIST></STMTRS></STMTTRNRS>'
              '</BANKMSGSRSV1></OFX>')


class Banque(Base):
    def test_lecture_csv_et_ofx(self):
        ops = B.lire_csv(CSV_RELEVE.format(j1='05/11/2026', j2='06/11/2026', j3='07/11/2026', num='F-1'))
        self.assertEqual([(o['jour'], o['montant_cents']) for o in ops], [('2026-11-05', 90000), ('2026-11-06', -4510), ('2026-11-07', 12345)])
        ops = B.lire_ofx(OFX_RELEVE.format(d1='20261105120000', num='F-1'))
        self.assertEqual([(o['montant_cents'], o['fitid']) for o in ops], [(30000, 'FIT-0001'), (-1200, 'FIT-0002')])
        self.assertEqual(B._montant('1.234,56'), 123456)
        self.assertEqual(B._montant('1,234.56'), 123456)
        with self.assertRaisesRegex(Stop, 'fa56121_releve_format'):
            B.lire('<Document xmlns="urn:iso:std:iso:20022:tech:xsd:camt.053.001.02"></Document>', 'releve.xml')

    def test_import_csv_rapprochement_propose_puis_valide(self):
        d = self.facture_emise('750')                                                                  # 900 € TTC
        texte = CSV_RELEVE.format(j1=jour(0).strftime('%d/%m/%Y'), j2=jour(0).strftime('%d/%m/%Y'), j3=jour(0).strftime('%d/%m/%Y'), num=d['number'])
        out = B.importer(self.desk, AVOCAT, {'contenu': texte, 'nom': 'releve.csv'})
        self.assertEqual((out['format'], out['operations']), ('csv', 3))
        self.assertEqual(B.importer(self.desk, AVOCAT, {'contenu': texte, 'nom': 'releve.csv'})['doublons'], 3)   # jamais deux fois
        self.assertEqual(self.desk.db.execute('SELECT COUNT(*) FROM b53_payments').fetchone()[0], 0)    # rien sans validation
        props = B.propositions(self.desk, AVOCAT)
        p = next(x for x in props if x['operation']['montant_cents'] == 90000)
        self.assertEqual((p['proposition']['id'], p['certitude']), (d['id'], 'forte'))
        self.assertIn('numéro %s lu dans le libellé' % d['number'], p['proposition']['motifs'])
        autre = next(x for x in props if x['operation']['montant_cents'] == 12345)
        self.assertIsNone(autre['proposition'])                                                        # aucun règlement présumé
        self.assertTrue(FA.motif_arret_relance(self.desk, d['id']).startswith('règlement repéré'))     # paiement en cours de rapprochement : relance suspendue
        with self.assertRaisesRegex(Stop, 'fa56121_cible_invalide'):
            B.valider(self.desk, AVOCAT, {'operation': autre['operation']['id'], 'source': 'b53', 'facture': d['id']})
        with self.assertRaisesRegex(Stop, 'fa56121_role_insuffisant'):
            B.valider(self.desk, ASSISTANT, {'operation': p['operation']['id'], 'source': 'b53', 'facture': d['id']})
        r = B.valider(self.desk, AVOCAT, {'operation': p['operation']['id'], 'source': 'b53', 'facture': d['id']})
        self.assertIn('Règlement de 900,00', r['message'].replace(' ', ' ').replace('\xa0', ' '))
        doc = fact.get(self.desk, d['id'])
        self.assertEqual(doc['payment_state'], 'reglee')
        self.assertTrue(doc['payments'][0]['reference'].startswith('BANQUE-'))
        with self.assertRaisesRegex(Stop, 'fa56121_operation_absente'):
            B.valider(self.desk, AVOCAT, {'operation': p['operation']['id'], 'source': 'b53', 'facture': d['id']})
        B.ignorer(self.desk, AVOCAT, {'operation': autre['operation']['id']})
        self.assertEqual(B.propositions(self.desk, AVOCAT), [p2 for p2 in B.propositions(self.desk, AVOCAT) if p2['operation']['montant_cents'] < 0])

    def test_import_ofx_paiement_partiel_et_fonds_de_tiers(self):
        d = self.facture_emise('750')
        texte = OFX_RELEVE.format(d1=jour(0).strftime('%Y%m%d') + '120000', num=d['number'])
        out = B.importer(self.desk, AVOCAT, {'contenu': texte})
        self.assertEqual((out['format'], out['operations']), ('ofx', 2))
        p = next(x for x in B.propositions(self.desk, AVOCAT) if x['operation']['montant_cents'] == 30000)
        self.assertIn('paiement partiel', ' '.join(p['proposition']['motifs']))
        B.valider(self.desk, AVOCAT, {'operation': p['operation']['id'], 'source': 'b53', 'facture': d['id']})
        self.assertEqual(fact.get(self.desk, d['id'])['payment_state'], 'partielle')
        tiers = B.importer(self.desk, AVOCAT, {'contenu': CSV_RELEVE.format(j1=jour(0).strftime('%d/%m/%Y'), j2=jour(0).strftime('%d/%m/%Y'),
                                                                             j3=jour(0).strftime('%d/%m/%Y'), num=d['number']), 'nature_compte': 'fonds_tiers',
                                                'compte': 'CARPA (fictif)'})
        self.assertEqual(tiers['operations'], 3)
        op = self.desk.db.execute("SELECT id FROM fa56121_operations WHERE nature_compte='fonds_tiers' AND montant_cents=90000").fetchone()[0]
        with self.assertRaisesRegex(Stop, 'fa56121_fonds_tiers'):
            B.valider(self.desk, AVOCAT, {'operation': op, 'source': 'b53', 'facture': d['id']})
        t = B.tresorerie(self.desk, AVOCAT)
        ligne = next(x for x in t['lignes'] if x['dossier'] == MID)
        self.assertEqual((ligne['encaisse_cents'], ligne['non_regle_cents']), (30000, 60000))
        self.assertIn('jamais additionnés', t['fonds_tiers_mention'])

    def test_facture_indy_constat_local(self):
        from agent import factures56118 as F18
        F18.ensure_schema(self.desk)
        fiche = F18.fiche_vide()
        fiche.update({'type': 'facture', 'outil': 'indy', 'date': jour(-3).isoformat(), 'lignes': [dict(F18.ligne_vide('Conseil (fictif)'), quantite=1,
                                                                                                            prix_ht_centimes=50000, tva_pour_mille=200)]})
        self.desk.db.execute("INSERT INTO factures56118(id,auteur,cle,instruction,dossier,fiche_json,etat,resultat_json,cree_le,maj_le) VALUES(?,?,?,?,?,?,?,?,?,?)",
                             ('fac-indy-essai', AVOCAT[0], 'cle-indy-essai', 'facture fictive', MID, json.dumps(fiche), 'resultat_a_valider',
                              json.dumps({'brouillon': {'reference': 'INDY-2026-042'}}), 'x', 'x'))
        self.desk.db.commit()
        B.importer(self.desk, AVOCAT, {'contenu': 'Date;Libellé;Montant\n%s;VIR DURAND INDY-2026-042;600,00\n' % jour(0).isoformat(), 'nom': 'r.csv'})
        p = B.propositions(self.desk, AVOCAT)[0]
        self.assertEqual((p['proposition']['source'], p['proposition']['id']), ('indy', 'fac-indy-essai'))
        out = B.valider(self.desk, AVOCAT, {'operation': p['operation']['id'], 'source': 'indy', 'facture': 'fac-indy-essai'})
        self.assertIn('rien n’est écrit chez Indy', out['message'])
        self.assertEqual(B._ouvertes(self.desk, [MID]), [])


# ==================================================================================================== FA11 tableau de bord
class TableauDeBord(Base):
    def test_indicateurs_calcules_sur_donnees_fictives(self):
        self.temps(-3, 120, auteur=AVOCAT[0])
        self.temps(-2, 60, auteur='martin@example.test')
        d = self.facture_emise('750')                                                                  # 900 € TTC
        self.desk.db.execute('UPDATE b53_documents SET issue_date=? WHERE id=?', (jour(-10).isoformat(), d['id']))
        self.desk.db.commit()
        fact.record_payment(self.desk, *AVOCAT, d['id'], '450', jour(-4).isoformat(), 'virement', 'VIR-TDB-1')
        fact.record_payment(self.desk, *AVOCAT, d['id'], '450', jour(-1).isoformat(), 'virement', 'VIR-TDB-2')
        t = FA.tableau_de_bord(self.desk, AVOCAT, jour(-30).isoformat(), jour(0).isoformat())
        self.assertEqual(t['temps_par_dossier'], [{'dossier': MID, 'minutes': 180}])
        self.assertEqual({x['personne']: x['minutes'] for x in t['temps_par_personne']}, {AVOCAT[0]: 120, 'martin@example.test': 60})
        self.assertEqual(t['recouvrement'], {'emis_ttc_cents': 90000, 'regle_cents': 90000, 'taux_pct': '100.0'})
        self.assertEqual(t['delai_reglement_jours'], '9.0')                                            # émise à J-10, soldée à J-1
        r = t['rentabilite'][0]
        self.assertEqual((r['encaisse_ht_cents'], r['valeur_temps_cents'], r['ratio']), (75000, 60000, '1.25'))
        self.assertEqual(t['encours_cents'], 0)
        self.assertTrue(all(t['definitions'][k] for k in ('temps', 'rentabilite', 'delai_signature', 'delai_reglement', 'recouvrement', 'encours')))
        html = W.pilotage_html(self.desk, '/p', *AVOCAT, {'du': jour(-30).isoformat()})
        for morceau in ('Taux de recouvrement', '100,0 %', 'Rentabilité par dossier', 'Rapprochement bancaire', 'Trésorerie par dossier'):
            self.assertIn(morceau, html)

    def test_vue_financiere_du_client(self):
        d = self.facture_emise('750')                                                                  # 900 € TTC
        self.echue_depuis(d, 5)
        fact.record_payment(self.desk, *AVOCAT, d['id'], '300', jour(-1).isoformat(), 'virement', 'VIR-CLIENT-1')
        nom = fact.client(self.desk, MID)['nom']
        self.assertIn(nom, FA.clients(self.desk, AVOCAT))
        v = FA.vue_client(self.desk, AVOCAT, nom)
        f = v['factures'][0]
        self.assertEqual((f['solde_cents'], f['lettrage'], f['echue']), (60000, 'partiel', True))
        self.assertEqual(f['reglements'][0]['reference'], 'VIR-CLIENT-1')
        self.assertEqual((v['solde_cents'], v['echu_cents']), (60000, 60000))
        html = W.pilotage_html(self.desk, '/p', *AVOCAT, {'client': nom})
        self.assertIn('Vue financière du client', html)
        self.assertIn('Relancer', html)

    def test_sans_droit_de_voir_les_honoraires(self):
        with self.assertRaises(Stop):
            FA.tableau_de_bord(self.desk, ('invite@example.test', 'invite'))


# ==================================================================================================== routes
class Routes(Base):
    def test_droits_des_routes(self):
        from agent import web5653
        self.assertTrue(web5653.allowed('avocat', 'fa56121/preparer'))
        self.assertTrue(web5653.allowed('assistant', 'fa56121/elements'))
        self.assertFalse(web5653.allowed('invite', 'fa56121/elements'))
        self.assertFalse(web5653.allowed('avocat', 'fa56121/inconnue'))
        self.temps(-45, 60)
        out = W.api(self.desk, AVOCAT[0], 'avocat', 'fa56121/propositions', 'GET', {'dossier': MID}, {})
        self.assertEqual(len(out['propositions']), 1)
        with self.assertRaisesRegex(Stop, 'route_inconnue'):
            W.api(self.desk, AVOCAT[0], 'avocat', 'fa56121/inconnue', 'POST', {}, {})

    def test_messages_lisibles(self):
        from agent.erreurs5634 import explain
        for code in list(FA.MESSAGES) + list(B.MESSAGES):
            self.assertEqual(explain(code), {**FA.MESSAGES, **B.MESSAGES}[code])
        from agent.messages5636 import DEFAULTS
        self.assertIn('Mise en demeure', DEFAULTS['relance_a_signer'])

    def test_textes_cites_dates(self):
        self.assertEqual(FA.TEXTES['ccom_l441_10']['applicable_du'], '2027-01-01')
        self.assertIn('2026-671', FA.TEXTES['ccom_l441_10']['version'])
        self.assertIn('40 €', FA.TEXTES['ccom_d441_5']['note'])


# ==================================================================================================== FA3 hors périmètre
class FauxModeleLocal:
    """Faux modèle LOCAL (aucun réseau) : rend la réponse préparée par le test et garde les demandes reçues."""
    local = True

    def __init__(self, reponse=None, panne=False):
        self.reponse, self.panne, self.appels = reponse, panne, []

    def completer(self, systeme, donnees, schema, checkpoint, sortie_max=0):
        self.appels.append(donnees)
        if self.panne:
            raise OSError('moteur arrêté')
        return json.dumps(self.reponse)


class HorsPerimetre(Base):
    def conv_conseil(self):
        c = fact.prepare(self.desk, *AVOCAT, 'convention', MID, {'mode': 'temps', 'mission': 'Conseil sur la rédaction des CGV (fictif)',
                                                                  'perimetre_inclus': 'Relecture et rédaction des conditions générales de vente',
                                                                  'perimetre_exclu': '— Contentieux et procédures\n— Mise en demeure', 'lignes': [
                                                                      {'nature': 'honoraires', 'libelle': 'Honoraires', 'quantite': '1', 'prix_unitaire_ht': '0'}]}, '')
        self.desk.db.execute("UPDATE b53_documents SET state='approuve' WHERE id=?", (c['id'],))
        self.desk.db.commit()
        return c

    def test_signale_jamais_facture_d_office_puis_avenant(self):
        self.conv_conseil()
        dans = self.temps(-40, 60, 'Relecture des CGV (fictive)')
        hors = self.temps(-40, 120, 'Rédaction des conclusions en défense (fictives)')
        mise = self.temps(-40, 60, 'Projet de mise en demeure au fournisseur (fictif)')
        FA.detecter(self.desk)
        signaux = {h['source_id']: h for h in FA.hors_perimetre(self.desk, AVOCAT, MID)}
        self.assertEqual(set(signaux), {hors, mise})
        self.assertIn('Acte de procédure', signaux[hors]['motif'])
        self.assertIn('Exclu expressément', signaux[mise]['motif'])
        self.assertIn('temps validé', signaux[hors]['source_texte'])
        p = self.props()
        self.assertEqual({e['id'] for x in p for e in x['elements']}, {dans})                    # jamais proposé d'office
        out = FA.proposer_avenant(self.desk, AVOCAT, {'id': signaux[hors]['id']})
        self.assertIn('AVENANT À LA CONVENTION', out['avenant'])
        self.assertIn('[à compléter', out['avenant'])
        self.assertIn('Estimation indicative selon le barème', out['avenant'])                    # conclusions : 6 h au taux du barème, calcul du code
        self.assertIn('non envoyé', out['avenant'])
        FA.enregistrer_avenant(self.desk, AVOCAT, {'id': signaux[hors]['id'], 'avenant': out['avenant'] + '\nHonoraires : forfait de 1 500 € HT (fictif).'})
        self.assertIn('forfait de 1 500', FA.hors_perimetre(self.desk, AVOCAT, MID)[0]['avenant'] + FA.hors_perimetre(self.desk, AVOCAT, MID)[1]['avenant'])
        FA.ecarter_hors_perimetre(self.desk, AVOCAT, {'id': signaux[mise]['id'], 'motif': 'Prévue oralement (fictif)'})
        FA.detecter(self.desk, today=jour(35))
        ids = {e['id'] for x in FA.propositions(self.desk, AVOCAT, MID, detecter_avant=False) for e in x['elements']}
        self.assertIn(mise, ids)                                                                    # écarté par l'avocat : redevient proposable
        self.assertNotIn(hors, ids)
        html = W.onglet_html(self.desk, {'owner': AVOCAT[0]}, '/p', {'id': MID}, {})
        self.assertIn('Hors du périmètre de la convention', html)
        self.assertIn('Projet d’avenant', html)

    def test_sans_convention_aucun_signal(self):
        self.temps(-3, 60, 'Rédaction des conclusions (fictives)')
        self.assertEqual(FA.detecter_hors_perimetre(self.desk, MID), 0)


# ==================================================================================================== FA4 courriels du client
class Courriels(Base):
    TEXTE = ('Bonjour Maître,\nMerci pour votre facture. Je vous réglerai le solde le %s par virement.\nBien cordialement,\nM. DURAND')

    def test_modele_local_promesse_confirmee_reporte_la_relance(self):
        d = self.facture_emise()
        self.echue_depuis(d, 0)
        date_promesse = jour(20)
        texte = self.TEXTE % date_promesse.strftime('%d/%m/%Y')
        phrase = 'Je vous réglerai le solde le %s par virement.' % date_promesse.strftime('%d/%m/%Y')
        modele = FauxModeleLocal({'categorie': 'promesse_paiement', 'phrase': phrase, 'date': date_promesse.isoformat()})
        c = FA.classer_courriel(self.desk, AVOCAT, MID, {'source': 'mail|essai-1', 'texte': texte, 'expediteur': g97.CLIENT_MAIL}, moteur=modele)
        self.assertEqual((c['categorie'], c['origine'], c['etat'], c['phrase'], c['date_promesse']),
                         ('promesse_paiement', 'modele_local', 'propose', phrase, date_promesse.isoformat()))
        self.assertEqual(modele.appels[0]['courriel'][:20], texte[:20])
        self.assertEqual(FA.motif_arret_relance(self.desk, d['id'], jour(16)), '')             # aucun effet avant confirmation
        with self.assertRaisesRegex(Stop, 'fa56121_facture_absente'):
            FA.confirmer_classement(self.desk, AVOCAT, {'id': c['id']})
        FA.confirmer_classement(self.desk, AVOCAT, {'id': c['id'], 'facture': d['id']})
        self.assertIn('promesse de paiement', FA.motif_arret_relance(self.desk, d['id'], jour(16)))
        self.assertEqual(rel.prepare(self.desk, today=jour(16), refresh=False)['created'], 0)

    def test_sortie_inventee_repli_par_regles(self):
        texte = self.TEXTE % jour(20).strftime('%d/%m/%Y')
        modele = FauxModeleLocal({'categorie': 'contestation', 'phrase': 'Je conteste cette facture.', 'date': ''})   # phrase absente du courriel
        c = FA.classer_courriel(self.desk, AVOCAT, MID, {'source': 'mail|essai-2', 'texte': texte}, moteur=modele)
        self.assertEqual((c['categorie'], c['origine']), ('promesse_paiement', 'regles'))
        self.assertTrue(c['motif_origine'].startswith('sortie_invalide'))
        c = FA.classer_courriel(self.desk, AVOCAT, MID, {'source': 'mail|essai-3', 'texte': 'Je conteste le montant de vos honoraires, trop élevé.'},
                                moteur=FauxModeleLocal(panne=True))
        self.assertEqual((c['categorie'], c['origine'], c['motif_origine']), ('contestation', 'regles', 'OSError'))

    def test_jamais_un_modele_externe(self):
        class Externe(FauxModeleLocal):
            local = False
        externe = Externe({'categorie': 'accord_honoraires', 'phrase': 'x', 'date': ''})
        c = FA.classer_courriel(self.desk, AVOCAT, MID, {'source': 'mail|essai-4', 'texte': 'Bon pour accord sur le devis.'}, moteur=externe)
        self.assertEqual(externe.appels, [])
        self.assertEqual((c['categorie'], c['origine'], c['motif_origine']), ('accord_honoraires', 'regles', 'moteur_externe_interdit'))
        with patch.object(FA, 'moteur_local', return_value=None):
            c = FA.classer_courriel(self.desk, AVOCAT, MID, {'source': 'mail|essai-5', 'texte': 'Pourriez-vous aussi rédiger le bail du local (fictif) ?'})
        self.assertEqual((c['categorie'], c['origine']), ('nouvelle_prestation', 'regles'))

    def test_effets_apres_confirmation_seulement(self):
        self.convention('forfait', '2000')
        d = self.facture_emise()
        n = FA.classer_courriel(self.desk, AVOCAT, MID, {'source': 'mail|e6', 'texte': 'Pourriez-vous aussi rédiger le bail commercial (fictif) ?'},
                                moteur=FauxModeleLocal(panne=True))
        self.assertEqual(FA.hors_perimetre(self.desk, AVOCAT, MID), [])
        FA.confirmer_classement(self.desk, AVOCAT, {'id': n['id']})
        self.assertEqual([h['source_kind'] for h in FA.hors_perimetre(self.desk, AVOCAT, MID)], ['courriel'])
        k = FA.classer_courriel(self.desk, AVOCAT, MID, {'source': 'mail|e7', 'texte': 'Je conteste cette facture.'}, moteur=FauxModeleLocal(panne=True))
        FA.confirmer_classement(self.desk, AVOCAT, {'id': k['id'], 'facture': d['id']})
        self.assertEqual(self.desk.db.execute('SELECT reason FROM relances_exclues5636 WHERE invoice=?', ('b53:' + d['id'],)).fetchone()[0], 'contestation')
        e_ = FA.classer_courriel(self.desk, AVOCAT, MID, {'source': 'mail|e8', 'texte': 'Bon pour accord sur le devis.'}, moteur=FauxModeleLocal(panne=True))
        FA.ecarter_classement(self.desk, AVOCAT, {'id': e_['id']})
        self.assertEqual(FA.classements(self.desk, AVOCAT, MID), [])
        html = W.onglet_html(self.desk, {'owner': AVOCAT[0]}, '/p', {'id': MID}, {})
        self.assertIn('Échanges avec le client', html)

    def test_confrere_et_dossier_reserve(self):
        with self.assertRaisesRegex(Stop, 'fa56121_dossier_absent'):
            FA.classer_courriel(self.desk, g97.AUTRE, MID2, {'texte': 'Bon pour accord.'}, moteur=FauxModeleLocal(panne=True))
        fiche = {'id': MID, 'correspondents': [{'email': g97.CLIENT_MAIL, 'role': 'client'}, {'email': 'confrere@example.test', 'role': 'avocat'}]}
        with patch.object(FA, '_dossier', return_value=fiche):
            with self.assertRaisesRegex(Stop, 'fa56121_courriel_confrere'):
                FA.classer_courriel(self.desk, AVOCAT, MID, {'texte': 'Bon pour accord.', 'expediteur': 'confrere@example.test'}, moteur=FauxModeleLocal(panne=True))
            c = FA.classer_courriel(self.desk, AVOCAT, MID, {'texte': 'Bon pour accord sur le devis.', 'expediteur': g97.CLIENT_MAIL}, moteur=FauxModeleLocal(panne=True))
        self.assertEqual(c['categorie'], 'accord_honoraires')


# ==================================================================================================== FA5 plusieurs dossiers d'un client
class Groupe(Base):
    def setUp(self):
        super().setUp()
        fact.save_client(self.desk, *AVOCAT, MID2, g97.CLIENT)                                       # même client pour DOS-001 et DOS-002

    def test_une_facture_par_dossier_recapitulatif_et_reglement_reparti(self):
        t1 = self.temps(-3, 60)
        t2 = self.temps(-2, 120, mid=MID2)
        nom = g97.CLIENT['nom']
        self.assertEqual(set(FA.clients(self.desk, AVOCAT)[nom]), {MID, MID2})
        with self.assertRaisesRegex(Stop, 'fa56121_groupe_deux_dossiers'):
            FA.preparer_groupe(self.desk, AVOCAT, {'client': nom, 'dossiers': [MID]})
        out = FA.preparer_groupe(self.desk, AVOCAT, {'client': nom, 'dossiers': [MID, MID2]})
        g = FA.groupe(self.desk, AVOCAT, out['id'])
        self.assertEqual([(l['dossier'], l['ht_cents']) for l in g['lignes']], [(MID, 20000), (MID2, 40000)])
        self.assertEqual(g['total_ht_cents'], 60000)
        for l in g['lignes']:                                                                       # chaque facture reste celle de son dossier
            self.assertEqual(fact.get(self.desk, l['document'])['matter'], l['dossier'])
        alloc = {r[1]: r[2] for r in self.desk.db.execute('SELECT source_kind, source_id, document FROM b53_allocations')}
        self.assertEqual({alloc[t1], alloc[t2]}, {l['document'] for l in g['lignes']})
        with self.assertRaisesRegex(Stop, 'fa56121_rien_a_facturer'):                                # aucune double facturation
            FA.preparer_groupe(self.desk, AVOCAT, {'client': nom, 'dossiers': [MID, MID2]})
        for l in g['lignes']:
            d = fact.get(self.desk, l['document'])
            d = fact.approve(self.desk, *AVOCAT, d['id'], d['version'])
            fact.issue(self.desk, *AVOCAT, d['id'], 'emission-' + self.cle())
        g = FA.groupe(self.desk, AVOCAT, out['id'])
        self.assertTrue(g['toutes_emises'])
        self.assertEqual(g['solde_cents'], 72000)
        with self.assertRaisesRegex(Stop, 'fa56121_reglement_superieur'):
            FA.repartir_reglement(self.desk, AVOCAT, {'groupe': g['id'], 'montant': '800', 'reference': 'VIR-GRP-0'})
        r = FA.repartir_reglement(self.desk, AVOCAT, {'groupe': g['id'], 'montant': '500', 'reference': 'VIR-GRP-1', 'jour': jour(0).isoformat()})
        self.assertEqual(sum(x['montant_cents'] for x in r['repartition']), 50000)
        soldes = {l['dossier']: l['solde_cents'] for l in FA.groupe(self.desk, AVOCAT, g['id'])['lignes']}
        self.assertEqual(sum(soldes.values()), 22000)
        again = FA.repartir_reglement(self.desk, AVOCAT, {'groupe': g['id'], 'montant': '500', 'reference': 'VIR-GRP-1'})
        self.assertEqual(again['message'], 'Règlement déjà réparti.')
        self.assertEqual(self.desk.db.execute('SELECT COUNT(*) FROM b53_payments').fetchone()[0], len(r['repartition']))
        html = W.pilotage_html(self.desk, '/p', *AVOCAT, {'client': nom})
        self.assertIn('Facturer plusieurs dossiers', html)

    def test_virement_global_rapproche_au_regroupement(self):
        self.temps(-3, 60)
        self.temps(-2, 60, mid=MID2)
        nom = g97.CLIENT['nom']
        out = FA.preparer_groupe(self.desk, AVOCAT, {'client': nom, 'dossiers': [MID, MID2]})
        for l in FA.groupe(self.desk, AVOCAT, out['id'])['lignes']:
            d = fact.get(self.desk, l['document'])
            d = fact.approve(self.desk, *AVOCAT, d['id'], d['version'])
            fact.issue(self.desk, *AVOCAT, d['id'], 'emission-' + self.cle())
        B.importer(self.desk, AVOCAT, {'contenu': 'Date;Libellé;Montant\n%s;VIR DURAND GLOBAL;480,00\n' % jour(0).isoformat(), 'nom': 'r.csv'})
        p = B.propositions(self.desk, AVOCAT)[0]
        self.assertEqual((p['proposition']['source'], p['proposition']['id']), ('groupe', out['id']))
        B.valider(self.desk, AVOCAT, {'operation': p['operation']['id'], 'source': 'groupe', 'facture': out['id']})
        self.assertEqual(FA.groupe(self.desk, AVOCAT, out['id'])['solde_cents'], 0)


# ==================================================================================================== décisions de l'avocat (2026-12-12)
class Decisions(Base):
    def facture_publique(self, marche='oui', echue=40):
        d = self.facture_emise('750')                                                                  # 900 € TTC
        self.echue_depuis(d, echue)
        fact.save_client(self.desk, *AVOCAT, MID, dict(g97.CLIENT, nom='Commune de Valbrune (fictive)', kind='public', version=fact.client(self.desk, MID)['version']))
        FA.enregistrer_reglages_dossier(self.desk, AVOCAT, MID, {'mensuel': True, 'marche_public': marche, 'numero_marche': '2026-MP-0042', 'bon_commande': 'BC-17'})
        return self.desk.db.execute('SELECT * FROM b53_documents WHERE id=?', (d['id'],)).fetchone()

    def test_marche_public_avec_taux_interets_chiffres_et_40_euros(self):
        doc = self.facture_publique()
        depart = date.fromisoformat(json.loads(doc['snapshot_json'])['dates']['echeance']) + timedelta(days=1)
        FA.enregistrer_taux_bce(self.desk, AVOCAT, {'semestre': FA._semestre(depart).isoformat(), 'taux': '2,15', 'source': 'BCE (valeur fictive des essais)'})
        s2, b2, n2 = FA.texte_relance(self.desk, 2, doc, '900,00 €', doc['issue_date'], 'Le cabinet', False, today=jour(0))
        from decimal import Decimal, ROUND_HALF_UP
        jours = (jour(0) - depart).days + 1
        attendu = int((Decimal(90000) * Decimal('10.15') / 100 * jours / Decimal(365)).quantize(Decimal('1'), rounding=ROUND_HALF_UP))
        self.assertIn(FA.fmt(attendu), b2)
        self.assertIn('10,15 %', b2)
        for morceau in ('2026-MP-0042', 'BC-17', '40 euros', 'L2192-13', 'D2192-35', 'L2192-14', 'réputée non écrite', 'ordonnateur', 'comptable public',
                        'de plein droit et sans autre formalité'):
            self.assertIn(morceau, b2)
        self.assertNotIn('L441-10', b2)
        self.assertNotIn('code de commerce', b2)
        self.assertTrue(any('pas légalement obligatoire' in n or 'légalement obligatoire' in n for n in n2))
        self.assertTrue(any('juge administratif' in n for n in n2))
        s3, b3, _ = FA.texte_relance(self.desk, 3, doc, '900,00 €', doc['issue_date'], 'Le cabinet', True, today=jour(0))
        self.assertIn('mettons en demeure', b3)
        self.assertIn('40 euros', b3)
        s1, b1, _ = FA.texte_relance(self.desk, 1, doc, '900,00 €', doc['issue_date'], 'Le cabinet', False, today=jour(0))
        self.assertNotIn('L2192-13', b1)                                                             # option du palier 1 non cochée

    def test_marche_public_sans_taux_aucun_chiffre_invente(self):
        doc = self.facture_publique()
        s2, b2, n2 = FA.texte_relance(self.desk, 2, doc, '900,00 €', doc['issue_date'], 'Le cabinet', False, today=jour(0))
        self.assertIn('majoré de huit points', b2)
        self.assertNotRegex(b2, r'\d+,\d+ %')
        self.assertTrue(any('aucun taux n’est inventé' in n for n in n2))
        self.assertTrue(any('R2192-11' in n and 'à vérifier selon l’acheteur' in n for n in n2))

    def test_client_public_hors_marche_regles_ordinaires(self):
        for marche in ('non', ''):
            doc = self.facture_publique(marche)
            for niveau in (2, 3):
                s, b, n = FA.texte_relance(self.desk, niveau, doc, '900,00 €', doc['issue_date'], 'Le cabinet', True, today=jour(0))
                for interdit in ('commande publique', 'L2192', '40 €', '40 euros', 'L441-10', 'code de commerce'):
                    self.assertNotIn(interdit, b.replace('900,00', ''))
                self.assertIn('taux légal', b)

    def test_taux_bce_date_par_semestre(self):
        with self.assertRaisesRegex(Stop, 'fa56121_taux_bce_invalide'):
            FA.enregistrer_taux_bce(self.desk, AVOCAT, {'semestre': jour(0).replace(day=15).isoformat(), 'taux': '2'})
        with self.assertRaisesRegex(Stop, 'fa56121_role_insuffisant'):
            FA.enregistrer_taux_bce(self.desk, ASSISTANT, {'semestre': '2026-07-01', 'taux': '2'})

    def test_mise_en_demeure_france_huit_jours_et_batonnier(self):
        d = self.facture_emise()
        doc = self.desk.db.execute('SELECT * FROM b53_documents WHERE id=?', (d['id'],)).fetchone()
        s, b, n = FA.texte_relance(self.desk, 3, doc, '900,00 €', jour(-70).isoformat(), 'Le cabinet', True)
        self.assertIn('délai de huit jours', b)
        self.assertIn('bâtonnier', b)
        self.assertIn('demande de taxation de nos honoraires', b)
        self.assertIn('articles 174 et suivants du décret n° 91-1197 du 27 novembre 1991', b)
        self.assertIn('frais supplémentaires', b)
        self.assertTrue(FA.proposer_action_recouvrement(self.desk, AVOCAT, {'document': d['id']})['permis'])

    def test_quebec_45_jours_conciliation_et_blocage(self):
        from agent import juridiction56120 as J
        from agent.erreurs5634 import Qualified
        d = self.facture_emise()
        doc = self.desk.db.execute('SELECT * FROM b53_documents WHERE id=?', (d['id'],)).fetchone()
        with patch.object(J, 'droit', return_value='CA-QC'):
            FA.enregistrer_infos_facture(self.desk, AVOCAT, {'document': d['id'], 'recu_compte_le': jour(-10).isoformat()})
            s, b, n = FA.texte_relance(self.desk, 3, doc, '900,00 $', jour(-5).isoformat(), 'Le cabinet', True)
            self.assertIn('dans les 45 jours', b)
            self.assertIn('syndic du Barreau du Québec', b)
            self.assertNotIn('action en recouvrement', b)                                             # J+10 : aucune action proposée
            self.assertNotIn('bâtonnier', b)
            self.assertTrue(any('Aucune action en recouvrement' in x for x in n))
            self.assertTrue(any('à faire vérifier par un professionnel du Québec' in x for x in n))
            with self.assertRaises(Qualified) as ctx:
                FA.proposer_action_recouvrement(self.desk, AVOCAT, {'document': d['id']})
            self.assertEqual(str(ctx.exception), 'fa56121_recouvrement_bloque')
            FA.enregistrer_infos_facture(self.desk, AVOCAT, {'document': d['id'], 'recu_compte_le': jour(-50).isoformat()})
            self.assertTrue(FA.recouvrement_quebec(self.desk, d['id'])['permis'])                     # J+50, aucune conciliation
            s, b, n = FA.texte_relance(self.desk, 3, doc, '900,00 $', jour(-5).isoformat(), 'Le cabinet', True)
            self.assertIn('action en recouvrement', b)
            FA.enregistrer_infos_facture(self.desk, AVOCAT, {'document': d['id'], 'conciliation': 'demandee'})
            with self.assertRaises(Qualified):
                FA.proposer_action_recouvrement(self.desk, AVOCAT, {'document': d['id']})          # conciliation en cours : bloqué
            FA.enregistrer_infos_facture(self.desk, AVOCAT, {'document': d['id'], 'conciliation': 'terminee'})
            out = FA.proposer_action_recouvrement(self.desk, AVOCAT, {'document': d['id']})
            self.assertIn('Cour du Québec ou la Cour supérieure', out['message'])
            FA.enregistrer_infos_facture(self.desk, AVOCAT, {'document': d['id'], 'recu_compte_le': jour(-3).isoformat(), 'conciliation': 'aucune',
                                                             'autorisation_syndic': '1'})
            self.assertTrue(FA.recouvrement_quebec(self.desk, d['id'])['permis'])                     # autorisation du syndic


if __name__ == '__main__':
    unittest.main()
