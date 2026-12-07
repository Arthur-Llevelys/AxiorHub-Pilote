"""5.6.118 (lot D, lot O) : devis et factures en brouillon — Invoice Ninja (API simulée sur 127.0.0.1), Indy (page locale simulée), fiche
structurée, contrôles, carte de questions, PDF rouvert, projet de courriel avec la pièce jointe, résultat à valider. Aucun vrai compte, aucun
service réel ; données fictives (SAS KERVILAC, ZORVAL, DURAND, example.test). Exécuter avec PYTHONPATH=<racine>:<racine>/tests.
"""
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import re
import sys
import types
import unittest
from unittest.mock import patch
from urllib.request import Request, urlopen

import test_agent as fixtures
from agent import executeur56118 as X
from agent import factures56118 as F
from agent import indy56118 as I
from agent import invoice_ninja56118 as N
from agent.common import Stop
from agent.desk import Desk
from profils_simule.invoice_ninja_api import JETON, ServeurInvoiceNinja
from profils_simule.serveur import ServeurSite

ROOT = Path(__file__).resolve().parents[1]
DEVIS = 'Prépare un devis d’analyse de CGV à 800 € HT pour le prospect de ce mail'
FACTURE = ('Crée une facture d’honoraires forfaitaires à 1 200,50 € HT pour la SAS KERVILAC, SIREN 123 456 782, TVA FR11123456782, '
           'à adresser à compta@kervilac.example.test')
SIREN = '123456782'


class FausseBoite:
    """Messagerie IMAP simulée (dossier Brouillons) : APPEND, SEARCH par Message-ID, FETCH ; ``perdre`` : dépôt fait, réponse perdue."""
    boites = {}
    perdre = False

    class Message:
        def __init__(self, uid, msg):
            self.uid, self.msg, self.uidvalidity = str(uid), msg, '7'
            self.mid, self.subject, self.flags = str(msg['Message-ID']), str(msg['Subject']), {'\\Draft'}
            self.text = msg.get_body(preferencelist=('plain',)).get_content()

    def __init__(self, cfg):
        self.cfg = cfg

    def search(self, folder, *criteres):
        mid = criteres[-1].strip('"')
        return [m.uid for m in FausseBoite.boites.get(folder, []) if m.mid == mid]

    def fetch(self, folder, uid, headers_only=False):
        return next(m for m in FausseBoite.boites.get(folder, []) if m.uid == uid)

    def append_draft(self, msg):
        from email import policy
        from email.parser import BytesParser
        copie = BytesParser(policy=policy.default).parsebytes(msg.as_bytes(policy=policy.SMTP))
        liste = FausseBoite.boites.setdefault(self.cfg['drafts'], [])
        liste.append(FausseBoite.Message(len(liste) + 1, copie))
        if FausseBoite.perdre:
            FausseBoite.perdre = False
            raise Stop('append_imap_incertain')

    def close(self):
        pass


class Base(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.EngineTests(methodName='test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.desk = Desk(self.f.c)
        self.addCleanup(self.desk.db.close)
        self.ninja = ServeurInvoiceNinja()
        self.addCleanup(self.ninja.arreter)
        secret = Path(self.f.c['state_dir']) / 'invoice-ninja.jeton'
        secret.write_text(JETON, encoding='utf-8')
        os.chmod(secret, 0o600)
        self.desk.c['invoice_ninja'] = {'enabled': True, 'write_enabled': True, 'base_url': self.ninja.url, 'api_token_file': str(secret),
                                        'company_id': 'cabinet', 'timeout_seconds': 5}
        FausseBoite.boites, FausseBoite.perdre = {}, False
        p = patch.object(F, 'BOITE', FausseBoite)
        p.start()
        self.addCleanup(p.stop)
        self.acteur = ('cabinet', 'administrateur')

    def courriel(self, expediteur='prospect@example.test'):
        cle = hashlib.sha256(b'courriel-prospect-fictif-' + expediteur.encode()).hexdigest()
        d = Path(self.f.c['state_dir']) / 'reports'
        d.mkdir(exist_ok=True)
        (d / (cle + '.json')).write_text(json.dumps({'sender': expediteur, 'subject': 'Demande de devis CGV'}), encoding='utf-8')
        return cle

    def creer(self, texte=DEVIS, mail=True, cle='requete-f118-0001-abcdef'):
        data = {'instruction': texte, 'request_key': cle}
        if mail:
            data['context'] = {'mail_key': self.courriel()}
        carte = F.depuis_assistant(self.desk, data, 'cabinet', 'administrateur')
        return carte['facture']['id']

    def vue(self, ident):
        return F.vue(self.desk, self.acteur, ident)

    def completer(self, ident, champs):
        return F.modifier(self.desk, self.acteur, ident, {'version': self.vue(ident)['version'], 'champs': champs})

    def preparer(self, ident, cle='cle-preparer-0001'):
        v = self.vue(ident)
        return F.preparer(self.desk, self.acteur, ident, {'version': v['version'], 'empreinte': v['empreinte'], 'cle': cle})

    def travailler(self):
        """Exécute les travaux « facture56118 » en attente, comme le travailleur."""
        faits = 0
        for row in self.desk.db.execute("SELECT id,args FROM jobs WHERE kind='facture56118' AND status='pending' ORDER BY id").fetchall():
            self.desk.db.execute("UPDATE jobs SET status='done' WHERE id=?", (row['id'],))
            self.desk.db.commit()
            F.executer(self.desk, json.loads(row['args']))
            faits += 1
        return faits

    def devis_pret(self):
        ident = self.creer()
        self.completer(ident, {'client.denomination': 'SAS KERVILAC', 'client.siren': SIREN})
        return ident


# ================================================================================================ 1. lecture de la demande
class Lecture(Base):
    def test_devis_depuis_un_courriel_fiche_et_totaux_du_code(self):
        ident = self.creer()
        v = self.vue(ident)
        f = v['fiche']
        self.assertEqual((f['type'], f['client']['courriel'], f['lignes'][0]['libelle'], f['lignes'][0]['prix_ht_centimes']),
                         ('devis', 'prospect@example.test', 'Analyse de CGV', 80000))
        self.assertEqual((v['totaux']['ht_centimes'], v['totaux']['tva_centimes'], v['totaux']['ttc_centimes']), (80000, 16000, 96000))
        self.assertEqual(v['totaux']['ttc'], '960,00 €')
        self.assertEqual(v['etat'], 'a_completer')
        self.assertEqual(v['sources']['client.courriel'], F.ORIGINES['courriel'])
        self.assertEqual(v['questions']['ouvertes'][0]['champ'], 'client.denomination')            # ce qui manque : une seule carte
        self.assertEqual(self.ninja.requetes, [])                                                 # rien n'est écrit à la lecture

    def test_facture_complete_lue_par_le_code(self):
        ident = self.creer(FACTURE, mail=False)
        f = self.vue(ident)['fiche']
        self.assertEqual(f['client']['denomination'], 'SAS KERVILAC')
        self.assertEqual((f['client']['siren'], f['client']['tva'], f['client']['courriel']), (SIREN, 'FR11123456782', 'compta@kervilac.example.test'))
        self.assertEqual((f['type'], f['lignes'][0]['prix_ht_centimes']), ('facture', 120050))
        qs = self.vue(ident)['questions']
        self.assertEqual({q['champ'] for q in qs['ouvertes'] + qs['repliees'] if q['niveau'] == 'indispensable'},
                         {'client.adresse', 'client.code_postal', 'client.ville'})   # une facture exige l'adresse
        self.assertEqual(self.vue(ident)['fiche']['lignes'][0]['libelle'], 'Honoraires forfaitaires')

    def test_montant_ttc_ou_ambigu_reste_une_question(self):
        ident = self.creer('Prépare un devis d’analyse de CGV à 960 € TTC pour la SAS KERVILAC', mail=False)
        v = self.vue(ident)
        self.assertIsNone(v['fiche']['lignes'][0]['prix_ht_centimes'])
        self.assertIn('lignes.0.prix_ht', [q['champ'] for q in v['questions']['ouvertes']])
        self.assertEqual(v['totaux']['ttc_centimes'], 0)

    def test_demande_ordinaire_ou_temps_valides_hors_lot_d(self):
        self.assertEqual(F.detecter('Quelle est la règle de la responsabilité pour faute ?'), '')
        self.assertEqual(F.detecter('Prépare la facture des temps passés du dossier DOS-001'), '')
        self.assertEqual(F.detecter(DEVIS), 'devis')

    def test_meme_cle_meme_demande_meme_carte(self):
        a = self.creer(cle='requete-f118-cle-0002')
        b = F.depuis_assistant(self.desk, {'instruction': DEVIS, 'request_key': 'requete-f118-cle-0002', 'context': {'mail_key': self.courriel()}},
                               'cabinet', 'administrateur')
        self.assertEqual(b['facture']['id'], a)
        with self.assertRaises(Stop):
            F.depuis_assistant(self.desk, {'instruction': 'Prépare un devis de 900 € HT pour la SAS ZORVAL', 'request_key': 'requete-f118-cle-0002'},
                               'cabinet', 'administrateur')


class Modele(Base):
    def extraction(self, client=None, lignes=None, type_='devis'):
        c = {k: '' for k in F.CHAMPS_CLIENT}
        c.update(client or {})
        return json.dumps({'type': type_, 'client': c, 'lignes': lignes or []})

    def test_schema_ferme_et_valeurs_presentes_dans_la_demande(self):
        texte = 'Prépare un devis pour la société ZORVAL, 12 rue des Lilas, contact Mme DURAND : audit RGPD 1 500 € HT'
        ok = F.valider_extraction(self.extraction({'denomination': 'ZORVAL', 'adresse': '12 rue des Lilas', 'contact': 'Mme DURAND'},
                                                  [{'libelle': 'audit RGPD', 'quantite': 1, 'prix_ht_tel_qu_ecrit': '1 500 € HT'}]), texte)
        self.assertEqual((ok['client']['adresse'], ok['lignes'][0]['prix_ht_centimes']), ('12 rue des Lilas', 150000))
        refus = (self.extraction({'siren': '111111118'}), self.extraction(lignes=[{'libelle': 'audit RGPD', 'quantite': 1, 'prix_ht_tel_qu_ecrit': '2 000 €'}]),
                 '{"type":"devis","type":"facture","client":{},"lignes":[]}', self.extraction()[:-1] + ',"total_ttc":"1800"}', 'pas du JSON')
        for brut in refus:
            with self.assertRaises(F.ErreurExtraction):
                F.valider_extraction(brut, texte)                                                     # inventé, montant absent, doublon, clé hors schéma

    def test_modele_complete_les_champs_vides_jamais_les_totaux(self):
        texte = 'Prépare un devis pour la société ZORVAL, 12 rue des Lilas : audit RGPD 1 500 € HT'

        class Moteur:
            def completer(self, systeme, paquet, schema, checkpoint, sortie_max=0):
                assert schema is F.SCHEMA_EXTRACTION and 'instruction' in paquet
                return json.dumps({'type': 'devis', 'client': {**{k: '' for k in F.CHAMPS_CLIENT}, 'denomination': 'société ZORVAL', 'adresse': '12 rue des Lilas'},
                                   'lignes': [{'libelle': 'audit RGPD', 'quantite': 1, 'prix_ht_tel_qu_ecrit': '1 500 € HT'}]})
        fiche, sources = F.lire_demande(self.desk, texte)
        fiche, sources, motif = F.completer_par_modele(self.desk, texte, fiche, sources, moteur=Moteur())
        self.assertEqual(motif, '')
        self.assertEqual((fiche['client']['denomination'], fiche['client']['adresse']), ('société ZORVAL', '12 rue des Lilas'))
        self.assertEqual(sources['client.adresse'], 'modele_local')
        self.assertEqual(F.totaux(fiche)['ttc_centimes'], 180000)                                   # calcul du code

        class Panne:
            def completer(self, *a, **k):
                raise RuntimeError('moteur occupé')
        f2, _s2, motif = F.completer_par_modele(self.desk, texte, *F.lire_demande(self.desk, texte), moteur=Panne())
        self.assertEqual(motif, 'RuntimeError')


# ================================================================================================ 2. contrôles et questions
class Controles(Base):
    def fiche(self, **client):
        f = F.fiche_vide()
        f['client'].update(client)
        f['lignes'] = [{'libelle': 'Analyse de CGV', 'references': '', 'quantite': 1, 'prix_ht_centimes': 80000, 'tva_pour_mille': 200}]
        f['date'] = '2026-11-20'
        return F.valider_fiche(f)

    def codes(self, f):
        return {x['code']: x for x in F.controles(self.desk, f)}

    def test_siren_tva_cle_calculee_et_coherence(self):
        self.assertEqual(F.tva_fr(SIREN), 'FR11123456782')
        c = self.codes(self.fiche(siren=SIREN))
        self.assertEqual(c['tva_calculee']['suggestion'], {'champ': 'client.tva', 'valeur': 'FR11123456782'})
        self.assertIn('siren_cle', self.codes(self.fiche(siren='123456789')))                      # clé de Luhn fausse : avertissement
        self.assertEqual(self.codes(self.fiche(tva='FR12123456782'))['tva_cle']['niveau'], 'erreur')
        c = self.codes(self.fiche(siren='111111118', tva='FR11123456782'))['siren_tva_incoherents']
        self.assertEqual((c['niveau'], [a['valeur'] for a in c['alternatives']]), ('erreur', [SIREN, F.tva_fr('111111118')]))
        with self.assertRaises(Stop):
            self.fiche(siren='12345')                                                                # format refusé par le schéma

    def test_chronologie_de_la_numerotation(self):
        from agent import facturation5614
        facturation5614.ensure_schema(self.desk)
        self.desk.db.execute("INSERT INTO invoice_ninja_sync5614 VALUES('cabinet','invoice','fac9','F-2026-0099','2','10','10','0','',?,?)",
                             (json.dumps({'date': '2026-12-01'}), '2026-12-01'))
        self.desk.db.commit()
        f = self.fiche(denomination='SAS KERVILAC')
        self.assertNotIn('chronologie', self.codes(f))                                              # un devis n'est pas numéroté comme une facture
        f['type'] = 'facture'
        self.assertEqual(self.codes(f)['chronologie']['niveau'], 'avertissement')
        self.assertIn('2026-12-01', self.codes(f)['chronologie']['message'])

    def test_carte_de_questions_trois_a_cinq_puis_replie(self):
        f = F.fiche_vide()
        f['type'], f['lignes'] = 'facture', [F.ligne_vide('')]
        qs = F.manquants(F.valider_fiche(f), {'outil': 'defaut', 'lignes.0.tva_pour_mille': 'defaut'}, {'expediteur': 'prospect@example.test'})
        carte = F.carte_questions(qs)
        self.assertTrue(3 <= len(carte['ouvertes']) <= 5)
        self.assertTrue(all(q['niveau'] == 'indispensable' for q in carte['ouvertes']))
        self.assertTrue(carte['repliees'])
        mail = next(q for q in qs if q['champ'] == 'client.courriel')
        self.assertEqual((mail['suggestions'][0]['valeur'], mail['etapes']), ('prospect@example.test', [F.ETAPES['courriel']]))
        adresse = next(q for q in qs if q['champ'] == 'client.adresse')
        self.assertEqual(adresse['etapes'], [F.ETAPES['brouillon']])                                # rattachée à l'étape qui en dépend

    def test_reponses_lues_par_le_code_et_schema_ferme(self):
        ident = self.creer()
        v = self.completer(ident, {'client.denomination': 'SAS KERVILAC', 'lignes.0.prix_ht': '1 200,50', 'lignes.1.libelle': 'Rédaction',
                                   'lignes.1.prix_ht': '300'})
        self.assertEqual([l['prix_ht_centimes'] for l in v['fiche']['lignes']], [120050, 30000])
        self.assertEqual(v['totaux']['ttc_centimes'], 180060)
        self.assertEqual(v['etat'], 'prete')
        for champs in ({'client.inconnu': 'x'}, {'total_ttc': '1'}, {'lignes.0.prix_ht': 'huit cents'}, {'client.courriel': 'pas une adresse'}):
            with self.assertRaises(Stop):
                self.completer(ident, champs)
        with self.assertRaises(Stop) as ctx:
            F.modifier(self.desk, self.acteur, ident, {'version': 1, 'champs': {'client.ville': 'Rennes'}})
        self.assertEqual(str(ctx.exception), 'version_perimee')

    def test_identite_proposee_sur_demande_puis_reprise(self):
        ident = self.creer(FACTURE, mail=False)
        retour = {'resultat': {'resultats': [{'siren': SIREN, 'nom': 'KERVILAC', 'adresse_ligne1': '3 place du Marché', 'code_postal': '35000',
                                              'ville': 'RENNES', 'etat': 'A'}]}, 'source': 'API Recherche d’entreprises (data.gouv.fr)', 'date_lecture': '2026-12-06'}
        with patch('agent.connexions5652.call_tool', return_value=retour) as appel:
            out = F.identite(self.desk, self.acteur, ident, {})
        self.assertEqual(appel.call_args[0][3:5], ('entreprise.rechercher', {'siren': SIREN}))
        champs = out['propositions'][0]['champs']
        self.assertEqual((champs['client.ville'], champs['client.tva']), ('RENNES', 'FR11123456782'))
        self.assertEqual(self.vue(ident)['fiche']['client']['ville'], '')                           # rien n'est appliqué sans le clic
        v = F.modifier(self.desk, self.acteur, ident, {'version': self.vue(ident)['version'], 'champs': champs, 'origine': 'recherche_entreprises'})
        self.assertEqual(v['sources']['client.ville'], F.ORIGINES['recherche_entreprises'])
        with patch('agent.connexions5652.call_tool', side_effect=Stop('mode_local_strict')):
            self.assertEqual(F.identite(self.desk, self.acteur, ident, {})['propositions'], [])     # politique : aucun repli


# ================================================================================================ 3. Invoice Ninja simulé
class InvoiceNinja(Base):
    def fiche(self, **client):
        f = F.fiche_vide()
        f['client'].update({'denomination': 'SAS KERVILAC', 'courriel': 'compta@kervilac.example.test', **client})
        f['lignes'] = [{'libelle': 'Analyse de CGV', 'references': '', 'quantite': 1, 'prix_ht_centimes': 80000, 'tva_pour_mille': 200}]
        f['date'] = '2026-12-06'
        return F.valider_fiche(f)

    def test_client_absent_cree_puis_devis_en_brouillon_relu(self):
        b = N.brouillon(self.desk, 'cabinet', 'administrateur', self.fiche(siren=SIREN), 'f1:emp')
        self.assertEqual((b['etat'], b['reference'], b['total_ttc_centimes'], b['comment'], b['client_comment']), ('brouillon', 'D-2026-0001', 96000, 'cree', 'cree'))
        self.assertTrue(b['verifie'])
        self.assertEqual(b['ecarts'], [])
        self.assertEqual(self.ninja.ecritures(), [('POST', '/api/v1/clients'), ('POST', '/api/v1/quotes')])
        client = next(iter(self.ninja.objets['clients'].values()))
        self.assertEqual((client['id_number'], client['country_id'], client['contacts'][0]['email']), (SIREN, '250', 'compta@kervilac.example.test'))
        devis = next(iter(self.ninja.objets['quotes'].values()))
        self.assertEqual((devis['status_id'], devis['line_items'][0]['tax_rate1']), ('1', 20.0))
        self.assertFalse(set(devis) & {'send_email', 'mark_sent', 'paid', 'action'})               # aucun champ d'envoi
        self.assertEqual(self.ninja.interdites, [])
        self.assertTrue(b['lien'].endswith('/quotes/%s/edit' % devis['id']))

    def test_client_existant_retrouve_par_siren_puis_tva_puis_nom(self):
        self.ninja.objets['clients']['cli0042'] = {'id': 'cli0042', 'name': 'KERVILAC SAS (siège)', 'id_number': SIREN, 'contacts': []}
        b = N.brouillon(self.desk, 'cabinet', 'administrateur', self.fiche(siren=SIREN), 'f2:emp')
        self.assertEqual((b['client_id'], b['client_comment']), ('cli0042', 'siren'))
        self.assertNotIn(('POST', '/api/v1/clients'), self.ninja.ecritures())                      # recherche avant création
        from agent.facturation5614 import InvoiceNinjaClient
        self.ninja.objets['clients']['cli0043'] = {'id': 'cli0043', 'name': 'ZORVAL', 'vat_number': F.tva_fr('111111118'), 'contacts': []}
        cid, critere, _ = N.assurer_client(InvoiceNinjaClient(self.desk, write=True),
                                           {'denomination': 'Société ZORVAL', 'tva': F.tva_fr('111111118'), 'siren': ''})
        self.assertEqual((cid, critere), ('cli0043', 'tva'))
        self.ninja.objets['clients']['cli0044'] = {'id': 'cli0044', 'name': 'Cabinet DURAND', 'contacts': []}
        self.assertEqual(N.assurer_client(InvoiceNinjaClient(self.desk, write=True), {'denomination': 'cabinet  durand', 'siren': '', 'tva': ''})[:2],
                         ('cli0044', 'nom'))
        self.ninja.objets['clients']['cli0045'] = {'id': 'cli0045', 'name': 'Cabinet DURAND', 'contacts': []}
        with self.assertRaises(Stop) as ctx:                                                          # deux homonymes sans identifiant : question
            N.assurer_client(InvoiceNinjaClient(self.desk, write=True), {'denomination': 'Cabinet DURAND', 'siren': '', 'tva': ''})
        self.assertEqual(str(ctx.exception), 'client_homonymes_a_choisir')

    def test_coupure_apres_creation_brouillon_retrouve_sans_doublon(self):
        fiche = self.fiche(siren=SIREN)
        self.ninja.coupure.add('quotes')
        with self.assertRaises(Stop) as ctx:
            N.brouillon(self.desk, 'cabinet', 'administrateur', fiche, 'f3:emp')
        self.assertEqual(str(ctx.exception), 'invoice_ninja_ecriture_incertaine_rapprocher')
        self.assertEqual(len(self.ninja.objets['quotes']), 1)                                       # créé, réponse perdue
        b = N.brouillon(self.desk, 'cabinet', 'administrateur', fiche, 'f3:emp')                   # reprise : rapprochement, jamais un second POST
        self.assertEqual((b['comment'], len(self.ninja.objets['quotes'])), ('rapproche', 1))
        self.assertEqual(self.ninja.ecritures().count(('POST', '/api/v1/quotes')), 1)
        self.assertEqual(N.brouillon(self.desk, 'cabinet', 'administrateur', fiche, 'f3:emp')['comment'], 'deja_confirme')

    def test_coupure_a_la_creation_du_client_retrouve_par_siren(self):
        self.ninja.coupure.add('clients')
        with self.assertRaises(Stop):
            N.brouillon(self.desk, 'cabinet', 'administrateur', self.fiche(siren=SIREN), 'f4:emp')
        b = N.brouillon(self.desk, 'cabinet', 'administrateur', self.fiche(siren=SIREN), 'f4:emp')
        self.assertEqual((b['client_comment'], len(self.ninja.objets['clients'])), ('siren', 1))

    def test_refus_d_ecriture_et_accord_de_l_administrateur(self):
        from agent.facturation5614 import NinjaError
        self.ninja.refus_ecriture = True
        with self.assertRaises(NinjaError) as ctx:
            N.brouillon(self.desk, 'cabinet', 'administrateur', self.fiche(), 'f5:emp')
        self.assertEqual(ctx.exception.status, 403)
        self.desk.c['invoice_ninja']['write_enabled'] = False
        self.assertEqual(N.disponibilite(self.desk, 'cabinet', 'administrateur'), {'etat': 'sans_accord', 'motif': 'sans_accord'})
        self.assertEqual(X._etat_invoice_ninja(self.desk, 'cabinet', 'administrateur').etat, 'sans_accord')
        with self.assertRaises(Stop):
            N.brouillon(self.desk, 'cabinet', 'administrateur', self.fiche(), 'f6:emp')
        self.desk.c['invoice_ninja']['write_enabled'] = True
        self.assertEqual(N.disponibilite(self.desk, 'stagiaire', 'assistant')['etat'], 'refus_droit')   # droit « facturation » absent
        self.assertEqual(X._etat_invoice_ninja(self.desk, 'cabinet', 'administrateur').etat, 'disponible')
        del self.desk.c['invoice_ninja']['base_url']
        self.assertEqual(N.disponibilite(self.desk, 'cabinet', 'administrateur')['etat'], 'absente')

    def test_pdf_du_brouillon_rouvert_et_controle(self):
        fiche = self.fiche(siren=SIREN)
        b = N.brouillon(self.desk, 'cabinet', 'administrateur', fiche, 'f7:emp')
        raw = N.telecharger_pdf(self.desk, b['entite'], b['id'])
        ctl = F.controler_pdf(raw, fiche, b['reference'])
        self.assertEqual((ctl['rouvert'], ctl['total_trouve'], ctl['client_trouve'], ctl['reference_trouvee']), (True, True, True, True))
        self.ninja.pdf_altere = True
        with self.assertRaises(Stop) as ctx:
            F.controler_pdf(N.telecharger_pdf(self.desk, b['entite'], b['id']), fiche, b['reference'])
        self.assertEqual(str(ctx.exception), 'pdf_non_concordant')
        for faux in (b'PK\x03\x04 un Word', b'%PDF-1.4 sans fin', b''):
            with self.assertRaises(Stop):
                F.controler_pdf(faux, fiche)


# ================================================================================================ 4. mission complète (résultat à valider)
class Mission(Base):
    def test_devis_complet_brouillon_pdf_courriel_et_validation(self):
        ident = self.devis_pret()
        self.assertEqual(self.vue(ident)['etat'], 'prete')
        v = self.vue(ident)
        demande = {'version': v['version'], 'empreinte': v['empreinte'], 'cle': 'cle-preparer-rejouee'}
        r = F.preparer(self.desk, self.acteur, ident, dict(demande))
        self.assertEqual((r['etat'], r['voie']), ('en_cours', 'invoice_ninja_api'))
        self.assertEqual(F.preparer(self.desk, self.acteur, ident, dict(demande)), r)                # même clé, même demande : même reçu
        with self.assertRaises(Stop):
            F.preparer(self.desk, self.acteur, ident, dict(demande, version=v['version'] + 1))         # même clé, autre usage : refus
        self.assertEqual(self.travailler(), 1)
        v = self.vue(ident)
        self.assertEqual(v['etat'], 'a_valider', v['message'])
        res = v['resultat']
        self.assertEqual((res['brouillon']['reference'], res['brouillon']['total_ttc_centimes'], res['brouillon']['client']), ('D-2026-0001', 96000, 'SAS KERVILAC'))
        self.assertEqual([(e['id'], e['etat']) for e in res['etapes']], [('brouillon', 'fait'), ('pdf', 'fait'), ('courriel', 'fait')])
        m = res['courriel']
        self.assertEqual((m['mode'], m['destinataire'], m['envoye'], m['verifie']), ('imap', 'prospect@example.test', False, True))
        self.assertEqual(m['piece_sha256'], res['pdf']['sha256'])                                 # LA bonne pièce jointe
        brouillon = FausseBoite.boites['Drafts'][0].msg
        pj = [p for p in brouillon.iter_attachments()]
        self.assertEqual(len(pj), 1)
        self.assertEqual(hashlib.sha256(pj[0].get_payload(decode=True)).hexdigest(), res['pdf']['sha256'])
        texte = brouillon.get_body(preferencelist=('plain',)).get_content()
        self.assertIn('800,00 € HT, soit 960,00 € TTC', texte)
        self.assertIn('D-2026-0001', str(brouillon['Subject']))
        self.assertTrue(any('ne l’émet ni ne l’envoie' in x for x in res['reste_a_verifier']))
        nom, raw, type_ = F.fichier(self.desk, self.acteur, ident, 'pdf')
        self.assertEqual((type_, hashlib.sha256(raw).hexdigest()), ('application/pdf', res['pdf']['sha256']))
        self.assertEqual(self.ninja.interdites, [])
        with self.assertRaises(Stop):
            self.completer(ident, {'client.ville': 'Rennes'})                                       # brouillon créé : fiche verrouillée
        v = F.valider(self.desk, self.acteur, ident, {'version': v['version']})
        self.assertEqual((v['etat'], v['resultat']['valide']['envoye'], v['resultat']['valide']['emis']), ('validee', False, False))
        audit = json.dumps([r[0] for r in self.desk.db.execute("SELECT data FROM audit WHERE action LIKE 'factures56118%' OR action LIKE 'invoice_ninja56118%'")])
        self.assertNotIn('KERVILAC', audit)
        self.assertNotIn('CGV', audit)                                                                # aucun contenu au journal

    def test_sans_messagerie_projet_eml_jamais_envoye(self):
        with patch.object(F, 'BOITE', None):
            ident = self.devis_pret()
            self.preparer(ident)
            self.travailler()
        v = self.vue(ident)
        self.assertEqual((v['etat'], v['resultat']['courriel']['mode']), ('a_valider', 'eml'))
        nom, raw, type_ = F.fichier(self.desk, self.acteur, ident, 'eml')
        from email import policy
        from email.parser import BytesParser
        msg = BytesParser(policy=policy.default).parsebytes(raw)
        self.assertEqual((type_, msg['X-Unsent'], msg['To']), ('message/rfc822', '1', 'prospect@example.test'))
        pj = list(msg.iter_attachments())
        self.assertEqual(hashlib.sha256(pj[0].get_payload(decode=True)).hexdigest(), v['resultat']['pdf']['sha256'])

    def test_coupure_puis_rapprocher_un_seul_brouillon(self):
        ident = self.devis_pret()
        self.ninja.coupure.add('quotes')
        self.preparer(ident)
        self.travailler()
        v = self.vue(ident)
        self.assertEqual(v['etat'], 'incertain')
        self.assertEqual(self.travailler(), 0)                                                       # jamais rejoué tout seul
        F.rapprocher(self.desk, self.acteur, ident, {'version': v['version'], 'cle': 'cle-rapprocher-0001'})
        self.travailler()
        v = self.vue(ident)
        self.assertEqual((v['etat'], v['resultat']['brouillon']['comment']), ('a_valider', 'rapproche'))
        self.assertEqual(len(self.ninja.objets['quotes']), 1)

    def test_depot_imap_incertain_retrouve_sans_second_depot(self):
        ident = self.devis_pret()
        FausseBoite.perdre = True
        self.preparer(ident)
        self.travailler()
        self.assertEqual(self.vue(ident)['etat'], 'a_valider')                                       # dépôt fait, réponse perdue : retrouvé
        self.assertEqual(len(FausseBoite.boites['Drafts']), 1)

    def test_refus_d_ecriture_aucune_autre_voie(self):
        ident = self.devis_pret()
        self.ninja.refus_ecriture = True
        self.preparer(ident)
        self.travailler()
        v = self.vue(ident)
        self.assertEqual((v['etat'], v['saisie']), ('refusee', []))
        self.assertNotIn('courriel', v['resultat'])
        self.assertEqual(FausseBoite.boites, {})

    def test_pdf_non_concordant_pas_de_courriel(self):
        ident = self.devis_pret()
        self.ninja.pdf_altere = True
        self.preparer(ident)
        self.travailler()
        v = self.vue(ident)
        self.assertEqual(v['etat'], 'partiel')
        self.assertEqual([(e['id'], e['etat']) for e in v['resultat']['etapes']], [('brouillon', 'fait'), ('pdf', 'echec')])
        self.assertEqual(FausseBoite.boites, {})

    def test_fiche_incomplete_ou_empreinte_differente_refusee(self):
        ident = self.creer()
        with self.assertRaises(Stop) as ctx:
            self.preparer(ident)
        self.assertEqual(str(ctx.exception), 'fiche_incomplete')
        self.completer(ident, {'client.denomination': 'SAS KERVILAC'})
        v = self.vue(ident)
        with self.assertRaises(Stop) as ctx:
            F.preparer(self.desk, self.acteur, ident, {'version': v['version'], 'empreinte': '0' * 32, 'cle': 'cle-preparer-0002'})
        self.assertEqual(str(ctx.exception), 'empreinte_differente')
        self.assertEqual(self.ninja.requetes, [])

    def test_executeur_du_plan_lot_i3(self):
        ident = self.devis_pret()
        plan = F.plan_de_fiche(self.desk, ident, self.acteur)
        etats = X.etats_des_api(self.desk, {'brouillon_facturation'}, 'cabinet', 'administrateur')
        decision = X.decider(plan, etats, X.EtatNavigateur())
        self.assertEqual(decision['statut'], 'pret')
        r = X.executer_plan(plan, decision, F.executeurs_du_plan(self.desk, self.acteur, ident))
        self.assertEqual(r['statut'], 'termine', r['etapes'])
        self.assertEqual(r['resultats']['e6']['pieces_jointes'][0]['empreinte'], r['resultats']['e4']['empreinte'])
        self.assertEqual(r['resultats']['e3']['reference'], 'D-2026-0001')
        self.desk.c['invoice_ninja']['write_enabled'] = False                                       # sans accord : l'étape n'est pas exécutable
        etats = X.etats_des_api(self.desk, {'brouillon_facturation'}, 'cabinet', 'administrateur')
        d2 = X.decider(plan, etats, X.EtatNavigateur())
        self.assertEqual([x['statut'] for x in d2['etapes'] if x['action'] == 'brouillon_facturation'], ['non_disponible'])


# ================================================================================================ 5. saisie guidée et Indy (page locale)
class Saisie(Base):
    def setUp(self):
        super().setUp()
        self.indy = ServeurSite('indy')
        self.addCleanup(self.indy.arreter)

    def recopier_dans_indy(self, fiche, prix=None):
        """La personne recopie la fiche dans la page Indy SIMULÉE, enregistre le brouillon puis télécharge son PDF."""
        l = fiche['lignes'][0]
        corps = json.dumps({'client': fiche['client']['denomination'], 'libelle': l['libelle'], 'quantite': str(l['quantite']),
                            'prix': prix or F.euros(l['prix_ht_centimes']).replace(' €', ''), 'tva': '20'}).encode()
        ident = json.loads(urlopen(Request(self.indy.url + 'brouillon', data=corps, method='POST'), timeout=5).read())['id']
        return ident, urlopen(self.indy.url + 'brouillon/%s.pdf' % ident, timeout=5).read()

    def test_indy_saisie_guidee_par_defaut_puis_pdf_controle_et_courriel(self):
        ident = self.creer('Prépare dans Indy un devis d’analyse de CGV à 800 € HT pour le prospect de ce mail')
        self.completer(ident, {'client.denomination': 'SAS KERVILAC'})
        r = self.preparer(ident)
        self.assertEqual((r['etat'], r['voie'], r['job']), ('saisie_guidee', 'saisie_guidee', None))
        self.assertIn('conditions d’utilisation', r['message'])
        v = self.vue(ident)
        saisie = {(x['groupe'], x['libelle']): x['valeur'] for x in v['saisie']}
        self.assertEqual((saisie[('Ligne 1', 'Prix unitaire HT')], saisie[('Contrôle', 'Total TTC attendu')]), ('800,00 €', '960,00 €'))
        self.assertEqual(self.ninja.requetes, [])                                                     # Indy : rien par l'API d'Invoice Ninja
        mauvais_ref, mauvais_pdf = self.recopier_dans_indy(v['fiche'], prix='900')
        with self.assertRaises(Stop) as ctx:                                                          # mauvais prix recopié : PDF refusé
            F.saisie(self.desk, self.acteur, ident, {'version': v['version'], 'reference': mauvais_ref, 'pdf': base64.b64encode(mauvais_pdf).decode(),
                                                     'cle': 'cle-saisie-0001'})
        self.assertEqual(str(ctx.exception), 'pdf_non_concordant')
        ref, pdf = self.recopier_dans_indy(v['fiche'])
        out = F.saisie(self.desk, self.acteur, ident, {'version': v['version'], 'reference': ref, 'pdf': base64.b64encode(pdf).decode(), 'cle': 'cle-saisie-0002'})
        self.assertTrue(out['pdf']['reference_trouvee'])
        self.travailler()
        v = self.vue(ident)
        self.assertEqual(v['etat'], 'a_valider', v['message'])
        res = v['resultat']
        self.assertEqual((res['brouillon']['reference'], res['brouillon']['comment'], res['brouillon']['lien']), (ref, 'saisi_par_avocat', 'https://app.indy.fr'))
        self.assertEqual(res['courriel']['piece_sha256'], hashlib.sha256(pdf).hexdigest())
        self.assertEqual([m for m, c in self.indy.requetes if c in ('/finaliser', '/encaisser')], [])
        self.assertTrue(any('contrôlé le PDF' in x for x in res['reste_a_verifier']))

    def test_invoice_ninja_sans_accord_devient_saisie_guidee(self):
        self.desk.c['invoice_ninja']['write_enabled'] = False
        ident = self.devis_pret()
        r = self.preparer(ident)
        self.assertEqual((r['voie'], r['etat']), ('saisie_guidee', 'saisie_guidee'))
        self.assertIn('n’a pas autorisé', r['message'])
        self.assertEqual(self.ninja.ecritures(), [])

    def test_automatisation_indy_derriere_un_reglage(self):
        self.assertEqual(I.voie(self.desk, 'cabinet', 'administrateur')[0], 'saisie_guidee')       # désactivée par défaut
        self.desk.c['indy'] = {'automatisation_navigateur': True}
        self.assertEqual(I.voie(self.desk, 'cabinet', 'administrateur')[0], 'saisie_guidee')       # sans poste connecté
        nav = X.EtatNavigateur(poste=True, sites=('app.indy.fr',), profils=('indy',))
        with patch.object(X, 'etat_navigateur', lambda desk, owner='': nav):
            voie, message = I.voie(self.desk, 'cabinet', 'administrateur')
        self.assertEqual(voie, 'indy_navigateur')
        f = F.fiche_vide()
        f['client']['denomination'] = 'SAS KERVILAC'
        f['lignes'] = [{'libelle': 'Analyse de CGV', 'references': '', 'quantite': 1, 'prix_ht_centimes': 80000, 'tva_pour_mille': 200}]
        texte = I.consigne(F.valider_fiche(f))
        self.assertIn('BROUILLON', texte)
        self.assertIn('ne finalise pas', texte)
        self.assertIn('960,00 €', texte)

    def test_page_indy_simulee_boutons_reserves_au_profil(self):
        from agent import profils_sites56118 as PS
        from profils_simule.serveur import PAGES
        p = PS.par_id('indy')
        self.assertIsNotNone(PS.operation_interdite(p, nom='Finaliser et envoyer'))
        self.assertIsNone(PS.operation_interdite(p, nom='Télécharger le PDF du brouillon'))
        self.assertIn('Enregistrer en brouillon', PAGES['indy'])


# ================================================================================================ 6. routes, branchements, export
class Routes(Base):
    def env(self, methode='GET', corps=None, role='administrateur', csrf='jeton-csrf'):
        brut = json.dumps(corps or {}).encode()
        return {'REQUEST_METHOD': methode, 'HTTP_X_AXIORHUB_USER': 'cabinet', 'HTTP_X_AXIORHUB_ROLE': role, 'HTTP_ORIGIN': 'http://127.0.0.1:8797',
                'HTTP_X_CSRF_TOKEN': csrf, 'CONTENT_TYPE': 'application/json', 'CONTENT_LENGTH': str(len(brut)), 'wsgi.input': io.BytesIO(brut)}

    def test_routes_lecture_ecriture_et_refus(self):
        auth = {'origin': 'http://127.0.0.1:8797', 'csrf': 'jeton-csrf'}
        ident = self.creer()
        out = F.api(self.env(), self.desk, auth, '', 'm56118/factures/' + ident, {}, 'GET')
        self.assertEqual(out['status'], '200 OK')
        self.assertIn('private, no-store', dict(out['headers'])['Cache-Control'])
        self.assertEqual(F.api(self.env(), self.desk, auth, '', 'm56118/factures/' + 'a' * 24, {}, 'GET')['status'], '404 Not Found')
        refus = F.api(self.env('POST', {'version': 1, 'champs': {}}, csrf='faux'), self.desk, auth, '', 'm56118/factures/%s/fiche' % ident, {}, 'POST')
        self.assertEqual(refus['status'], '403 Forbidden')
        ok = F.api(self.env('POST', {'version': 1, 'champs': {'client.denomination': 'SAS KERVILAC'}}), self.desk, auth, '', 'm56118/factures/%s/fiche' % ident,
                   {}, 'POST')
        self.assertEqual(json.loads(ok['body'])['etat'], 'prete')
        conflit = F.api(self.env('POST', {'version': 1, 'champs': {}}), self.desk, auth, '', 'm56118/factures/%s/fiche' % ident, {}, 'POST')
        self.assertEqual(conflit['status'], '409 Conflict')
        self.assertTrue(F.allowed('assistant', 'GET', 'm56118/factures/x') and not F.allowed('invite', 'GET', 'm56118/factures/x'))

    def test_assistant_sans_droit_facturation_ne_prepare_rien(self):
        ident = self.devis_pret()
        F._maj(self.desk, ident, auteur='stagiaire')
        v = F.vue(self.desk, ('stagiaire', 'assistant'), ident)
        with self.assertRaises(Stop) as ctx:
            F.preparer(self.desk, ('stagiaire', 'assistant'), ident, {'version': v['version'], 'empreinte': v['empreinte'], 'cle': 'cle-preparer-0009'})
        self.assertEqual(str(ctx.exception), 'role_insuffisant')
        with self.assertRaises(Stop):
            F.vue(self.desk, ('autre', 'avocat'), ident)                                               # fiche d'un autre : introuvable

    def test_mission_et_rechargement_de_la_carte(self):
        from agent import missions567
        carte = missions567.create(self.desk, {'instruction': DEVIS, 'request_key': 'requete-mission-f118-0001', 'context': {'mail_key': self.courriel()}}, 'cabinet')
        self.assertEqual(carte['kind'], 'facture56118')
        self.assertTrue(carte['id'].startswith('f118-'))
        self.assertEqual(F.carte_mission(self.desk, carte['id'], 'cabinet')['facture'], carte['facture'])
        ordinaire = missions567.create(self.desk, {'instruction': 'Prépare une note sur la clause pénale', 'request_key': 'requete-mission-f118-0002'}, 'cabinet')
        self.assertNotEqual(ordinaire.get('kind'), 'facture56118')

    def test_travail_declare_et_table_exportee(self):
        from agent import desk as D, export5688, web, web440
        self.assertIn('facture56118', D.JOBS)
        self.assertIn('facture56118', D.USER_JOBS)
        self.assertIn('facture56118', web.JOB_LABELS)
        self.assertIn('factures56118', [t[2] for t in export5688.tables_exportees()])
        for nom in ('/static/v56118-factures.js', '/static/v56118-factures.css'):
            self.assertIn(nom, web440.STATIC)
        aide = (ROOT / 'agent/ui_helpers.py').read_text(encoding='utf-8')
        self.assertLess(aide.index("/static/v567.js"), aide.index('v56118-factures.js'))
        from agent import shell501
        self.assertLess(shell501.BUNDLE.index('v56118-factures.css'), shell501.BUNDLE.index('v56112.css'))
        self.assertIn("m.kind === 'facture56118'", (ROOT / 'agent/static/v567.js').read_text(encoding='utf-8'))

    def test_scripts_syntaxe_valide(self):
        import shutil
        import subprocess
        node = shutil.which('node')
        if not node:
            self.skipTest('Node.js absent')
        for nom in ('v56118-factures.js', 'v567.js'):
            r = subprocess.run([node, '--check', str(ROOT / 'agent/static' / nom)], capture_output=True, text=True, timeout=60)
            self.assertEqual(r.returncode, 0, r.stderr[-400:])

    def test_phrases_du_script_traduites(self):
        sys.path.insert(0, str(ROOT / 'tests'))
        from test_v56107_langues import litteraux_js, texte_visible_js
        from agent import ecrans5632 as E
        manquants = []
        for lang in ('en', 'de', 'es'):
            table = E.dictionary(lang)
            for no, s in litteraux_js(ROOT / 'agent/static/v56118-factures.js'):
                if texte_visible_js(s) and E.phrase(s, table) is None:
                    manquants.append('%s:%d %s' % (lang, no, s))
            for dico in (F.ETATS, F.VOIES, F.ETAPES, F.NIVEAUX, F.MESSAGES, F.ORIGINES, F.LIBELLES, F.TYPES, F.OUTILS):
                for v in dico.values():
                    if E.phrase(v, table) is None:
                        manquants.append('%s: %s' % (lang, v))
        self.assertEqual(manquants, [])


if __name__ == '__main__':
    unittest.main()
