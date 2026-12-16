"""5.6.122 (lot RW, cahier 5.6.122 « Rédiger à deux sur le document Word ») : instruction libre dans le document ouvert, CGV consommateurs,
formulaire de rétractation, clauses du cabinet, contrôle daté et sourcé.

Banc du pont de coédition (``test_v5684.BridgeBase`` : faux Nextcloud, document fictif, plugin simulé) ; faux modèle ; aucun réseau. Données
fictives (DURAND, MARTIN, ZORVAL, DOS-001, example.test).
"""
from datetime import date
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
import unittest
import unittest.mock

import test_v5684 as t84
from agent import bibliotheque5639 as L, bibliotheque_droits56108 as BD, clauses56122 as CL, conformite56122 as C, instruction56122 as I
from agent import office5636, office_bridge5684 as bridge
from agent.common import Stop

JOUR = date(2026, 12, 13)


def cgv(**forcer):
    t = next(x for x in BD.FR56111 if x['id'] == 'fr_cgv_consommateurs')
    valeurs = {k: '[%s]' % k for k, _l, _d in t['variables']}
    drapeaux = dict({c[0]: c[2] for c in t['clauses']}, **forcer)
    return L.plain_text(L.render(t, valeurs, drapeaux))


def etats(res):
    return {c['id']: c['etat'] for c in res['controles']}


class Textes(unittest.TestCase):
    def test_copies_datees_verifiees_par_empreinte(self):
        t = C.textes()
        self.assertEqual(len(t), 10)
        for x in t.values():
            self.assertEqual(hashlib.sha256(x['text'].encode('utf-8')).hexdigest(), x['sha256'])
            self.assertTrue(x['url'].startswith('https://www.legifrance.gouv.fr/codes/article_lc/LEGIARTI'))
            self.assertEqual(x['consulte_le'], '2026-12-13')
            self.assertEqual(x['reviewed_by'], '')                     # à relire par le cabinet : jamais présenté comme relu
        self.assertIn('Rayez la mention inutile', t[C.FORMULAIRE]['text'])
        self.assertEqual(t['C. consom., art. L. 221-21']['from'], '2026-06-19')

    def test_copie_alteree_ecartee_et_controle_non_verifie(self):
        dossier = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, dossier, True)
        doc = json.loads(C.SOURCES.read_text(encoding='utf-8'))
        for x in doc['textes']:
            if x['id'] == 'C. consom., art. L. 221-18':
                x['text'] = x['text'].replace('quatorze', 'sept')         # copie modifiée sans recalcul de l'empreinte
        (dossier / 's.json').write_text(json.dumps(doc, ensure_ascii=False), encoding='utf-8')
        src = C.textes(dossier / 's.json')
        self.assertNotIn('C. consom., art. L. 221-18', src)
        res = C.controler_cgv(cgv(), JOUR, en_ligne=True, sources=src)
        self.assertEqual(etats(res)['delai'], 'non_verifie')
        C._CACHE.clear()


class Controle(unittest.TestCase):
    def test_trame_cgv_consommateurs_conforme(self):
        res = C.controler_cgv(cgv(), JOUR, en_ligne=True)
        self.assertEqual(set(etats(res).values()), {'conforme'}, etats(res))
        self.assertEqual(res['textes_consultes_le'], ['2026-12-13'])
        self.assertEqual(res['reverifier'], '')
        self.assertIn('8 conforme', C.resume(res))
        texte = cgv()
        self.assertIn('MODÈLE DE FORMULAIRE DE RÉTRACTATION', texte)
        self.assertIn('fonctionnalité', texte)
        self.assertIn('garantie légale des vices cachés', texte)

    def test_formulaire_absent_propose_mot_pour_mot(self):
        sans = cgv().split('ANNEXE')[0]
        res = C.controler_cgv(sans, JOUR, en_ligne=True)
        f = next(c for c in res['controles'] if c['id'] == 'formulaire')
        self.assertEqual(f['etat'], 'manquant')
        self.assertIn('renvoient à un formulaire', f['detail'])
        self.assertEqual(f['proposition']['texte'], C.textes()[C.FORMULAIRE]['text'])
        self.assertEqual([s['id'] for s in f['sources']], ['C. consom., art. L. 221-5', 'C. consom., art. R. 221-1', C.FORMULAIRE])

    def test_delai_errone_fonctionnalite_absente_encadre_et_mediateur(self):
        mauvais = ('CONDITIONS GÉNÉRALES DE VENTE. Livraison des produits sous huit jours. Droit de rétractation : l’acheteur dispose de sept jours '
                   'à compter de la réception du bien pour se rétracter ; le remboursement intervient sous trente jours.')
        res = C.controler_cgv(mauvais, JOUR, en_ligne=True)
        e = etats(res)
        self.assertEqual((e['delai'], e['fonctionnalite'], e['encadre'], e['mediateur'], e['formulaire']),
                         ('non_conforme', 'manquant', 'manquant', 'manquant', 'manquant'))
        self.assertEqual(e['remboursement'], 'a_verifier')
        self.assertIn('7', next(c for c in res['controles'] if c['id'] == 'delai')['detail'])
        self.assertTrue(next(c for c in res['controles'] if c['id'] == 'encadre')['proposition']['texte'].startswith('Le consommateur dispose d'))

    def test_a_ce_jour_texte_pas_encore_en_vigueur_et_revérification(self):
        avant = C.controler_cgv(cgv(), date(2026, 3, 1), en_ligne=True)          # la fonctionnalité de rétractation date du 19 juin 2026
        self.assertEqual(etats(avant)['fonctionnalite'], 'non_verifie')
        tard = C.controler_cgv(cgv(), date(2027, 3, 1), en_ligne=True)
        self.assertIn('revérifiez', tard['reverifier'])
        self.assertEqual(etats(C.controler_cgv(cgv(), JOUR, en_ligne=False))['fonctionnalite'], 'sans_objet')

    def test_reconnaissance_des_demandes(self):
        self.assertTrue(C.demande_de_controle('vérifie que la clause sur le délai de rétractation est conforme à ce jour au Code de la consommation'))
        self.assertTrue(C.demande_ajout_formulaire('vérifie que le formulaire de rétractation est bien en annexe et le cas échéant ajoute-le'))
        self.assertFalse(C.demande_de_controle('ajoute une clause de confidentialité renforcée'))


class Clauses(unittest.TestCase):
    def test_choix_par_regles(self):
        self.assertEqual(CL.chercher('ajoute une clause américaine concernant la cession des titres dans le pacte d’associés')['id'], 'clause_americaine')
        self.assertEqual(CL.chercher('Ajoute une clause de confidentialité renforcée')['id'], 'confidentialite_renforcee')
        self.assertIsNone(CL.chercher('qu’est-ce qu’une clause américaine ?'))
        self.assertIsNone(CL.chercher('ajoute une clause de non-concurrence'))
        for c in CL.CLAUSES:
            self.assertTrue(c['points'])
            self.assertIn('[À COMPLÉTER', ' '.join(c['texte']))

    def test_placement_fin_de_section_sinon_avant_la_duree(self):
        blocs = [{'block_id': 'B%d' % i, 'text': t, 'patchable': True} for i, t in enumerate(
            ['PACTE D’ASSOCIÉS', 'Préemption', 'Texte de la préemption.', 'Suite de la préemption.', 'Sortie conjointe', 'Texte de sortie.', 'Durée',
             'Dix ans.', 'Droit applicable — Litiges', 'Droit français.'])]
        self.assertEqual(CL.placement(CL.CLAUSES[1], blocs)['block_id'], 'B5')        # fin de « Sortie conjointe »
        self.assertEqual(CL.placement(CL.CLAUSES[0], blocs)['block_id'], 'B5')        # aucune ancre : juste avant « Durée »
        self.assertEqual(CL.placement(CL.CLAUSES[0], blocs[:3])['block_id'], 'B2')


class Instruction(t84.BridgeBase):
    def setUp(self):
        super().setUp()
        self.doc = self.session['document_id']

    def lignes(self, textes):
        blocs = {'P-%d' % i: t for i, t in enumerate(textes, 1)}
        self.push(self.session, blocs)
        return blocs

    def commandes(self):
        return [dict(r) for r in self.desk.db.execute('SELECT * FROM office_commands5684 WHERE document_id=? ORDER BY created', (self.doc,))]

    def test_controle_cgv_et_ajout_du_formulaire_sans_modele(self):
        corps = cgv().split('ANNEXE')[0].split('\n')
        self.lignes([x for x in corps if x.strip()][:60])
        with unittest.mock.patch('agent.docrequest520._model', side_effect=AssertionError('aucun modèle')):
            out = I.demander(self.desk, self.doc, 'avocate', 'Vérifie que le formulaire de rétractation est bien en annexe des CGV et le cas échéant '
                                                             'ajoute-le en vérifiant qu’il est conforme à la dernière version du Code de la consommation')
        self.assertEqual((out['state'], out['voie']), ('pret', 'controle'))
        cmds = self.commandes()
        self.assertEqual(len(cmds), 1)
        patch = json.loads(cmds[0]['patch_json'])
        self.assertTrue(patch['suivi'])
        self.assertEqual(patch['operations'][0]['action'], 'insert_after_block')
        self.assertIn('Rayez la mention inutile', patch['operations'][0]['replacement'])
        self.assertEqual(cmds[0]['needs_decision'], 1)
        panneau = bridge.panel(self.desk, self.doc, 'avocate')
        self.assertTrue(panneau['analysis']['instruction'].startswith('Vérifie que le formulaire'))
        self.assertTrue(panneau['analysis']['result']['instruction'])
        self.assertTrue(any('Formulaire type' in i['summary'] and 'consulté le 2026-12-13' in i['summary'] for i in panneau['analysis']['result']['impacts']))
        self.assertEqual(panneau['proposals'][0]['actions'], ['insert_after_block'])
        self.assertTrue(panneau['proposals'][0]['suivi'])
        bridge.decide(self.desk, self.doc, cmds[0]['command_id'], 'appliquer', 'avocate', 'avocat')
        self.assertEqual(self.applied(cmds[0]['command_id'])['state'], 'applied')

    def test_clause_de_la_bibliotheque_placee_et_commentee(self):
        self.lignes(['PACTE D’ASSOCIÉS', 'Préemption', 'Texte fictif de préemption.', 'Sortie conjointe', 'Texte fictif de sortie.', 'Durée', 'Dix ans.'])
        out = I.demander(self.desk, self.doc, 'avocate', 'ajoute une clause américaine concernant la cession des titres dans le pacte')
        self.assertEqual(out['voie'], 'bibliotheque')
        ops = json.loads(self.commandes()[0]['patch_json'])['operations']
        self.assertEqual([o['action'] for o in ops], ['insert_after_block', 'add_comment'])
        self.assertEqual(ops[0]['anchor']['block_id'], 'P-5')
        self.assertEqual(ops[0]['anchor']['expected_text'], 'Texte fictif de sortie.')
        self.assertIn('clause dite « américaine »', ops[0]['replacement'])
        self.assertIn('Points à vérifier', ops[1]['replacement'])

    def test_voie_modele_verifiee_par_le_logiciel(self):
        self.lignes(['Article 1 — Objet', 'Le présent contrat a pour objet une prestation fictive pour MARTIN.', 'Article 2 — Prix', 'Prix : 1 000 euros.'])
        out = I.demander(self.desk, self.doc, 'avocate', 'Rends l’objet plus précis et ajoute une phrase sur la sous-traitance')
        self.assertEqual((out['state'], out['voie']), ('lancee', 'modele'))
        reponse = {'summary': 'Deux propositions.', 'proposals': [
            {'action': 'replace_text', 'block_id': 'P-2', 'expected_text': 'une prestation fictive', 'text': 'une prestation fictive de conseil', 'reason': 'précision'},
            {'action': 'insert_after_block', 'block_id': 'P-2', 'text': 'Le prestataire ne peut sous-traiter sans accord écrit.', 'reason': 'sous-traitance'},
            {'action': 'replace_text', 'block_id': 'P-2', 'expected_text': 'texte absent', 'text': 'x'},
            {'action': 'replace_text', 'block_id': 'P-9', 'expected_text': 'x', 'text': 'y'},
            {'action': 'supprimer_tout', 'block_id': 'P-1', 'text': 'z'}]}
        modele = t84.Model(reponse)
        r = bridge.run_analysis(self.desk, {'analysis': out['analysis_id']}, modele)
        self.assertEqual((r['etat'], r['propositions']), ('ready', 2))
        cmds = self.commandes()
        self.assertTrue(all(json.loads(c['patch_json'])['suivi'] and c['needs_decision'] for c in cmds))
        insert = json.loads(cmds[1]['patch_json'])['operations'][0]
        self.assertEqual(insert['anchor']['expected_text'], 'Le présent contrat a pour objet une prestation fictive pour MARTIN.')   # ancre lue dans le miroir
        a = bridge.panel(self.desk, self.doc, 'avocate')['analysis']
        self.assertEqual(a['status'], 'partial')
        self.assertIn('3 proposition(s) écartée(s)', a['result']['summary'])
        self.assertIn('Rends l’objet plus précis', json.dumps(modele.calls[0], ensure_ascii=False))
        self.assertIn('[À VÉRIFIER', modele.calls[0][0]['content'])

    def test_document_modifie_pendant_la_preparation_rien_n_est_propose(self):
        self.lignes(['Clause fictive.'])
        out = I.demander(self.desk, self.doc, 'avocate', 'reformule la clause en style plus formel')
        self.lignes(['Clause fictive modifiée par l’avocat.'])
        r = bridge.run_analysis(self.desk, {'analysis': out['analysis_id']}, t84.Model({'summary': 'x', 'proposals': [
            {'action': 'replace_text', 'block_id': 'P-1', 'expected_text': 'Clause', 'text': 'Stipulation'}]}))
        self.assertEqual(r['etat'], 'stale')
        self.assertEqual(self.commandes(), [])

    def test_refus_lisibles(self):
        with self.assertRaises(Stop):
            I.demander(self.desk, self.doc, 'avocate', ' ')
        with self.assertRaises(Stop):
            I.demander(self.desk, self.doc, 'avocate', 'x' * 2001)
        bridge.pause(self.desk, self.gen, True)
        with self.assertRaises(Stop):
            I.demander(self.desk, self.doc, 'avocate', 'ajoute une clause de confidentialité renforcée')
        vus = []
        bridge.pause(self.desk, self.gen, False)
        with unittest.mock.patch.object(self.desk, 'audit', side_effect=lambda n, d=None: vus.append((n, d))):
            I.demander(self.desk, self.doc, 'avocate', 'ajoute une clause de confidentialité renforcée pour DURAND')
        self.assertNotIn('DURAND', json.dumps(vus, ensure_ascii=False))

    def test_route_et_plugin(self):
        js = (Path(t84.__file__).resolve().parent.parent / 'agent' / 'office5684' / 'plugin.js').read_text(encoding='utf-8')
        self.assertIn('SetTrackRevisions(true)', js)
        self.assertIn("split('\\n')", js)
        panneau = (Path(t84.__file__).resolve().parent.parent / 'agent' / 'static' / 'v5684-office.js').read_text(encoding='utf-8')
        self.assertIn("'office/instruction'", panneau)
        self.assertNotIn('innerHTML', panneau)


class ComplementWord(unittest.TestCase):
    def test_controle_et_clauses_dans_word(self):
        r = office5636.controle_cgv({'paragraphs': cgv().split('\n'), 'en_ligne': True})
        self.assertIn('8 conforme', r['resume'])
        with self.assertRaises(Stop):
            office5636.controle_cgv({'paragraphs': []})
        self.assertEqual([c['id'] for c in office5636.clauses()['clauses']], ['confidentialite_renforcee', 'clause_americaine'])
        js = (Path(t84.__file__).resolve().parent.parent / 'agent' / 'static' / 'office5636.js').read_text(encoding='utf-8')
        self.assertIn("'office/controle-cgv'", js)
        self.assertIn("insertParagraph(l, 'After')", js)


if __name__ == '__main__':
    unittest.main()
