"""5.6.121 (lot MC) : les modèles du cabinet comme cadre de l'IA — analyse à l'import (modèle local, repli sans modèle), import par lot
borné, validation un par un, choix par droit, nature et type, priorité au modèle du cabinet sur la trame par défaut.

Faux modèle LOCAL sur l'adresse de bouclage (``faux_flux56121``), stockage local ; toute résolution de nom hors de 127.0.0.1 / localhost
/ ::1 est refusée (banc de ``test_v56121_prise_en_charge``). Données fictives (DURAND, MARTIN, KERVILAC, ZORVAL, DOS-001, example.test).
"""
import json
import uuid

from faux_pec56121 import CLAUSES, docx_paragraphes, reponse_modele
from test_v56121_prise_en_charge import ADMIN, Base, CONTRAT
from test_v56121_quebec_qb import quebecois
from agent import modeles_cadre56121 as MC, prise_en_charge56121 as PC, trames56117 as T, trames_defaut56121 as TD
from agent.common import Stop

AVOCAT = ('cabinet', 'avocat')
ASSISTANT = ('cabinet', 'assistant')

LETTRE = ['Cabinet ZORVAL — Avocats', 'Objet : votre dossier', 'Nos références : {{reference}}', 'Madame, Monsieur,',
          'Nous revenons vers vous au sujet de [À COMPLÉTER : objet].', 'Écrire à contact@example.test pour toute question.',
          'Veuillez agréer, Madame, Monsieur, l’expression de nos salutations distinguées.']
CONVENTION_QC = ['CONVENTION DE SERVICES', 'Entre les soussignés : KERVILAC inc. (NEQ 1234567890) et MARTIN',
                 'Les parties conviennent de ce qui suit.', 'Prix : 1 000 $, plus TPS et TVQ.', 'District judiciaire de Montréal.',
                 'Le cas échéant, une clause de non-sollicitation s’applique.', 'Fait à Montréal, le 2026-01-15.']


def docx_zones(titre, zones):
    corps = [T._p(titre, 'Titre')] + [T._zone(z, 'Zone %s' % z) for z in zones]
    return T.paquet(T._document(corps))


def analyse_fictive(corps):
    """Le faux modèle local répond à l'analyse d'un modèle ; aux autres demandes, comme pour « Prendre en charge »."""
    systeme = str((corps.get('messages') or [{}])[0].get('content') or '')
    if 'MODÈLE de document' in ' '.join(str(m.get('content') or '') for m in corps.get('messages') or []):
        return json.dumps({'nature': 'correspondance', 'type_acte': 'courrier', 'droit': 'FR', 'langue': 'fr', 'variables': ['destinataire'],
                           'clauses_optionnelles': [], 'mentions_manquantes': ['Signature de l’avocat'],
                           'passages_client': [{'extrait': 'Cabinet ZORVAL', 'motif': 'nom du cabinet'}]})
    return reponse_modele(corps) if systeme is not None else ''


class Analyse(Base):
    def setUp(self):
        super().setUp()
        self.faux.reponse = analyse_fictive

    def test_analyse_par_le_modele_local(self):
        res = MC.analyser(self.desk, docx_paragraphes(LETTRE), 'Lettre type.docx')
        self.assertEqual(res['origine'], 'modele_local')
        p = res['proposition']
        self.assertEqual((p['nature'], p['type_acte'], p['droit'], p['langue']), ('correspondance', 'courrier', 'FR', 'fr'))
        self.assertIn('Signature de l’avocat', p['mentions_manquantes'])
        self.assertIn('reference', p['variables'])                                   # variable {{reference}} trouvée par les règles
        self.assertIn('destinataire', p['variables'])                                # ajoutée par le modèle local
        extraits = [x['extrait'] for x in p['passages_client']]
        self.assertIn('contact@example.test', extraits)
        self.assertIn('Cabinet ZORVAL', extraits)
        self.assertFalse(res['remplissable'])
        requete = self.faux.requetes[-1]
        self.assertIn('MODÈLE de document', json.dumps(requete, ensure_ascii=False))     # analyse confiée au modèle LOCAL (faux, bouclage)
        self.rien_envoye()

    def test_repli_sans_modele_regles_simples(self):
        self.faux.code = 503
        res = MC.analyser(self.desk, docx_paragraphes(CONVENTION_QC), 'Convention KERVILAC.docx')
        self.assertEqual(res['origine'], 'regles')
        p = res['proposition']
        self.assertEqual((p['nature'], p['type_acte'], p['droit'], p['langue']), ('acte_juridique', 'contrat', 'CA-QC', 'fr'))
        self.assertTrue(any('règles simples' in x for x in res['remarques']))
        self.assertTrue(any('non-sollicitation' in x for x in p['clauses_optionnelles']))
        self.assertIn('Droit applicable', p['mentions_manquantes'])
        self.assertTrue(any('1234567890' in x['extrait'] for x in p['passages_client']))
        res = MC.analyser(self.desk, docx_zones('CONCLUSIONS', ['faits', 'demandes']), 'Conclusions.docx')
        self.assertTrue(res['remplissable'])
        self.assertEqual(res['proposition']['zones'], ['faits', 'demandes'])
        self.assertEqual(res['proposition']['type_acte'], 'conclusions')

    def test_fichier_non_admissible_refuse(self):
        with self.assertRaises(Stop) as ctx:
            MC.analyser(self.desk, b'pas un docx', 'x.docx')
        self.assertEqual(str(ctx.exception), 'docx_refuse')
        self.assertIn('modèle Word admissible', MC.message('docx_refuse'))


class ImportEtValidation(Base):
    def setUp(self):
        super().setUp()
        self.faux.code = 503       # analyse par règles simples : rapide et déterministe
        MC._PRETS.clear()

    def importer(self, raw, nom, lot, acteur=ADMIN):
        return MC.importer(self.desk, acteur, raw, nom, lot, 'mc-essai-' + uuid.uuid4().hex[:12])

    def test_rien_d_utilisable_sans_validation_puis_un_par_un(self):
        lot = MC.nouveau_lot()
        a = self.importer(docx_paragraphes(LETTRE), 'Lettre type.docx', lot)
        b = self.importer(docx_zones('Projet de contrat', ['titre', 'parties', 'clauses']), 'Contrat cabinet.docx', lot)
        self.assertEqual({a['etat'], b['etat']}, {'a_relire'})
        self.assertEqual(len(MC.a_relire(self.desk, lot)), 2)
        # à relire : aucun modèle utilisable, trame par défaut annoncée
        self.assertIsNone(MC.modele_pour(self.desk, 'DOS-001', 'correspondance', 'courrier'))
        self.assertIsNone(MC.modele_pour(self.desk, 'DOS-001', None, 'contrat'))
        self.assertEqual(TD.trame_pour(self.desk, 'contrat', 'DOS-001')['source'], 'defaut')
        # décisions : l'assistant ne décide pas ; version attendue ; écarter demande un motif
        with self.assertRaises(Stop) as ctx:
            MC.decider(self.desk, ASSISTANT, {'id': a['id'], 'revision': a['revision'], 'decision': 'accepter'})
        self.assertEqual(str(ctx.exception), 'role_insuffisant')
        with self.assertRaises(Stop) as ctx:
            MC.decider(self.desk, AVOCAT, {'id': a['id'], 'revision': a['revision'] + 5, 'decision': 'accepter'})
        self.assertEqual(str(ctx.exception), 'version_perimee')
        with self.assertRaises(Stop) as ctx:
            MC.decider(self.desk, AVOCAT, {'id': a['id'], 'revision': a['revision'], 'decision': 'ecarter'})
        self.assertEqual(str(ctx.exception), 'motif_requis')
        # le modèle de contrat (zones) accepté avec corrections : il entre au registre des modèles Word, validé
        v = MC.decider(self.desk, AVOCAT, {'id': b['id'], 'revision': b['revision'], 'decision': 'accepter', 'nature': 'acte_juridique',
                                            'type_acte': 'contrat', 'droit': 'FR', 'langue': 'fr', 'nom': 'Contrat type KERVILAC'})
        self.assertEqual(v['etat'], 'valide')
        self.assertTrue(v['modele_id'])
        from agent import modele_docx56109 as M
        self.assertEqual(M.modele(self.desk, v['modele_id'])['etat'], 'valide')
        with self.assertRaises(Stop) as ctx:
            MC.decider(self.desk, AVOCAT, {'id': b['id'], 'revision': v['revision'], 'decision': 'ecarter', 'motif': 'doublon'})
        self.assertEqual(str(ctx.exception), 'deja_decide')
        # la lettre (sans zone) : modèle de référence
        r = MC.decider(self.desk, AVOCAT, {'id': a['id'], 'revision': a['revision'], 'decision': 'accepter', 'droit': 'FR'})
        self.assertFalse(r['remplissable'])
        self.assertIn('référence', r['message'])
        self.assertEqual(MC.a_relire(self.desk, lot), [])

    def test_droit_jamais_suppose(self):
        lot = MC.nouveau_lot()
        x = self.importer(docx_paragraphes(['Note', 'Texte sans indice de droit.']), 'Note.docx', lot)
        self.assertEqual(x['droit'], '')
        with self.assertRaises(Stop) as ctx:
            MC.decider(self.desk, AVOCAT, {'id': x['id'], 'revision': x['revision'], 'decision': 'accepter'})
        self.assertEqual(str(ctx.exception), 'droit_inconnu')

    def test_import_par_lot_borne(self):
        lot = MC.nouveau_lot()
        with self.assertRaises(Stop) as ctx:
            self.importer(docx_paragraphes(LETTRE), 'Lettre.xls', lot)    # 5.6.122 (lot MT1) : .doc, .rtf, .odt et .pdf sont admis
        self.assertEqual(str(ctx.exception), 'docx_requis')
        with self.assertRaises(Stop) as ctx:
            self.importer(b'x' * (MC.MAX_DOCX + 1), 'Gros.docx', lot)
        self.assertEqual(str(ctx.exception), 'taille_docx')
        with self.assertRaises(Stop) as ctx:
            self.importer(docx_paragraphes(LETTRE), 'Lettre.docx', 'pas-un-lot')
        self.assertEqual(str(ctx.exception), 'lot_invalide')
        with self.assertRaises(Stop) as ctx:
            self.importer(docx_paragraphes(LETTRE), 'Lettre.docx', lot, ASSISTANT)
        self.assertEqual(str(ctx.exception), 'role_insuffisant')
        raw = docx_paragraphes(LETTRE)
        anciens = MC.MAX_FICHIERS_LOT
        MC.MAX_FICHIERS_LOT = 3
        try:
            for i in range(3):     # 5.6.122 (lot MT1) : un fichier identique n'est pas réimporté ; contenus distincts
                self.importer(docx_paragraphes(LETTRE + ['Variante %d.' % i]), 'Lettre %d.docx' % i, lot)
            with self.assertRaises(Stop) as ctx:
                self.importer(docx_paragraphes(LETTRE + ['Variante 4.']), 'Lettre 4.docx', lot)
            self.assertEqual(str(ctx.exception), 'lot_trop_grand')
        finally:
            MC.MAX_FICHIERS_LOT = anciens
        cle = 'mc-essai-rejoue-0001'
        un = MC.importer(self.desk, ADMIN, raw, 'Rejoue.docx', MC.nouveau_lot(), cle)
        deux = MC.importer(self.desk, ADMIN, raw, 'Rejoue.docx', MC.nouveau_lot(), cle)
        self.assertEqual((un['id'], deux['rejoue']), (deux['id'], True))           # même clé : même modèle, rien de nouveau
        with self.assertRaises(Stop):
            MC.importer(self.desk, ADMIN, docx_paragraphes(CONVENTION_QC), 'Autre.docx', MC.nouveau_lot(), cle)


class ChoixEtPriorite(Base):
    def setUp(self):
        super().setUp()
        self.faux.code = 503
        MC._PRETS.clear()

    def accepter(self, raw, fichier, **corrections):
        x = MC.importer(self.desk, ADMIN, raw, fichier, MC.nouveau_lot(), 'mc-essai-' + uuid.uuid4().hex[:12])
        return MC.decider(self.desk, AVOCAT, {'id': x['id'], 'revision': x['revision'], 'decision': 'accepter', **corrections})

    def test_choix_par_droit_nature_type_et_priorite_au_modele_du_cabinet(self):
        fr = self.accepter(docx_zones('Projet de contrat', ['titre', 'parties', 'clauses']), 'Contrat FR.docx', droit='FR', type_acte='contrat',
                           nature='acte_juridique')
        qc = self.accepter(docx_zones('Projet de contrat (Québec)', ['titre', 'parties', 'clauses']), 'Contrat QC.docx', droit='CA-QC',
                           type_acte='contrat', nature='acte_juridique', nom='Contrat de service ZORVAL (Québec)')
        ref = self.accepter(docx_paragraphes(LETTRE), 'Lettre.docx', droit='FR', nature='correspondance', type_acte='courrier', nom='Lettre ZORVAL')
        c = MC.modele_pour(self.desk, 'DOS-001', 'acte_juridique', 'contrat')
        self.assertEqual((c['genre'], c['nom']), ('remplir', 'Contrat FR'))
        self.assertIsNone(MC.modele_pour(self.desk, 'DOS-001', 'consultation', None))
        self.assertEqual(MC.modele_pour(self.desk, 'DOS-001', 'correspondance', 'courrier')['nom'], 'Lettre ZORVAL')
        t = TD.trame_pour(self.desk, 'contrat', 'DOS-001')
        self.assertEqual(t['source'], 'cabinet')
        self.assertIn('rédigé sur votre modèle « Contrat FR »', t['libelle'])
        quebecois(self.desk)
        c = MC.modele_pour(self.desk, 'DOS-001', 'acte_juridique', 'contrat')
        self.assertEqual(c['nom'], 'Contrat de service ZORVAL (Québec)')
        self.assertIsNone(MC.modele_pour(self.desk, 'DOS-001', 'correspondance', 'courrier'))     # la lettre française ne sert pas au Québec
        t = TD.trame_pour(self.desk, 'courrier', 'DOS-001')
        self.assertEqual(t['source'], 'defaut')
        self.assertIn('Trame par défaut', t['libelle'])
        cadre = MC.cadre_modeles(self.desk, 'CA-QC')
        self.assertEqual([x['nom'] for x in cadre['modeles']], ['Contrat de service ZORVAL (Québec)'])
        self.assertEqual(cadre['playbook']['source'], 'defaut')
        self.assertIn('Québec', cadre['playbook']['mention'])
        self.assertEqual({x['nom'] for x in MC.cadre_modeles(self.desk, 'FR')['modeles']}, {'Contrat FR', 'Lettre ZORVAL'})
        self.assertEqual([x['nom'] for x in MC.cadre_modeles(self.desk, 'FR', 'correspondance')['modeles']], ['Lettre ZORVAL'])
        self.assertTrue(fr['modele_id'] and qc['modele_id'] and not ref['modele_id'])

    def test_relire_ce_contrat_dit_le_modele_utilise(self):
        (self.stockage / CONTRAT.lstrip('/')).write_bytes(docx_paragraphes(CLAUSES))
        v = PC.prendre_en_charge(self.desk, ADMIN, 'contrat', {'type': 'document', 'dossier': 'DOS-001', 'chemin': CONTRAT}, lancer=False)
        PC.executer(self.desk, v['id'])
        r = PC.vue(self.desk, ADMIN, v['id'])['resultat']
        self.assertEqual(r['cadre']['source'], 'defaut')
        self.assertIn('playbook par défaut', r['cadre']['libelle'])
        self.accepter(docx_paragraphes(['CONTRAT TYPE DU CABINET', 'Article 1 — Objet', 'Article 2 — Prix']), 'Contrat type.docx', droit='FR',
                      nature='acte_juridique', type_acte='contrat', nom='Contrat type ZORVAL')
        self.faux.code = 0
        self.faux.reponse = reponse_modele
        v = PC.prendre_en_charge(self.desk, ADMIN, 'contrat', {'type': 'document', 'dossier': 'DOS-001', 'chemin': CONTRAT}, lancer=False)
        PC.executer(self.desk, v['id'])
        r = PC.vue(self.desk, ADMIN, v['id'])['resultat']
        self.assertEqual(r['cadre']['source'], 'cabinet')
        self.assertIn('Rédigé sur votre modèle « Contrat type ZORVAL »', r['cadre']['libelle'])
        self.assertIn('Contrat type ZORVAL', [x['libelle'] for x in r['utilisees']])
        self.assertIn('CONTRAT TYPE DU CABINET', json.dumps(self.faux.requetes[-1], ensure_ascii=False))    # la structure est transmise à la relecture
        self.rien_envoye()


class Page(Base):
    def test_page_et_routes(self):
        html = MC.page_html(self.desk, '/p', {}, 'cabinet', 'avocat')
        self.assertIn('Importer vos modèles', html)
        self.assertIn('data-mc121-fichiers', html)
        self.assertIn('Aucun modèle à relire', html)
        self.assertNotIn('data-mc121-fichiers', MC.page_html(self.desk, '/p', {}, 'cabinet', 'assistant'))
        self.assertTrue(MC.allowed('assistant', 'GET', 'm56121/mc/a-relire'))
        self.assertFalse(MC.allowed('assistant', 'POST', 'm56121/mc/importer'))
        self.assertTrue(MC.allowed('avocat', 'POST', 'm56121/mc/decider'))
        self.assertFalse(MC.allowed('avocat', 'POST', 'm56121/mc/autre'))
        self.faux.code = 503
        x = MC.importer(self.desk, ADMIN, docx_paragraphes(LETTRE), 'Lettre type.docx', MC.nouveau_lot(), 'mc-essai-page-0001')
        html = MC.page_html(self.desk, '/p', {}, 'cabinet', 'avocat')
        self.assertIn('data-mc121-decision="%s"' % x['id'], html)
        self.assertIn('Modèle 1 sur 1 à relire', html)
        self.assertIn('Passages propres à un client', html)
        self.assertNotIn('Tout accepter', html)

    def test_export_declare(self):
        from agent import export5688
        self.assertIn('modeles_cadre56121', export5688.MODULES_DECLARANTS)
        self.assertIn('modeles_cadre56121', {t[2] for t in export5688.tables_exportees()})


if __name__ == '__main__':
    import unittest
    unittest.main()
