"""5.6.122 (lot HN, suite) : conduite vérifiée — « nouvelle pièce → incidence → modifications proposées → à relire ».

Faux Nextcloud, modèle SIMULÉ, aucun réseau. Données fictives (KERVILAC, MARTIN, DOS-001) reprises des essais HV2.
- Propositions relues par le code : un « fait établi » dont l'appui n'est pas recopié de la pièce devient une hypothèse ; un montant
  inventé impose une correction ciblée (puis le retrait s'il persiste) ; un passage déjà tranché par l'avocat n'est jamais repris.
- La limite du mandat (HV8) n'est jamais transmise ; un montant de cette limite est retiré.
- « Reprendre ce texte » passe par le choix « Modifier » de la reprise. Pièce illisible : échec, rien n'est proposé.
"""
import json
import unittest
from unittest.mock import patch

import test_v56122_hv2 as T
from agent import conduite56122 as H, reprise56122 as R, strategie56122 as ST


class FauxModele:
    def __init__(self, propositions=None, corrige=True):
        self.recus, self.propositions, self.corrige = [], propositions, corrige

    def complete(self, messages, temperature=None, max_tokens=None, json_schema=None):
        systeme, contexte = messages[0]['content'], json.loads(messages[1]['content'])
        self.recus.append((systeme, contexte))
        if systeme == H.SYSTEME_REPRISE:
            par_texte = {p['texte']: p['id'] for p in contexte['passages']}
            ids = list(par_texte.values())
            props = self.propositions(par_texte) if self.propositions else [
                {'passage': par_texte.get('Facture n° 2 : 2 500 €', ids[0]), 'texte': 'Facture n° 2 : 2 700 €', 'motif': 'Montant corrigé par la pièce.',
                 'appui': 'fait_etabli', 'citation_piece': 'Facture du 12 avril 2023 : 2 700 €'}]
            return json.dumps({'propositions': props, 'questions': [{'passage': ids[-1], 'question': 'La mise en demeure a-t-elle été reçue ?'}]})
        if systeme == H.SYSTEME_CORRECTION:
            props = []
            for p in contexte['propositions']:
                texte = p['texte'].replace('9 999 €', '2 700 €') if self.corrige else p['texte']
                props.append(dict(p, texte=texte))
            return json.dumps({'propositions': props})
        return '{}'


class Base(T.Base):
    def setUp(self):
        super().setUp()
        self.rid, self.v = self.nouvelle_version()
        self.files = []
        p = patch.object(self.desk, 'enqueue', side_effect=lambda kind, args, **k: self.files.append((kind, args)) or 1)
        p.start()
        self.addCleanup(p.stop)

    def conduire(self, modele):
        out = H.lancer_reprise(self.desk, self.acteur, self.rid)
        r = H.executer(self.desk, {'travail': out['id']}, model=modele, client=self.nc)
        return r, H.vue(self.desk, self.acteur, out['id'])['travail']

    def passage(self, texte):
        return next(p['id'] for p in self.v['effet']['passages'] if p['extrait'] == texte)


class Reprise(Base):
    def test_cinq_etapes_et_proposition_verifiee(self):
        r, t = self.conduire(FauxModele())
        self.assertEqual(r['etat'], 'pret', t['erreur'])
        self.assertEqual([x['faite'] for x in t['etapes']], [True] * 5)
        p = t['resultat']['propositions'][0]
        self.assertEqual((p['appui'], p['citation_piece']), ('fait_etabli', 'Facture du 12 avril 2023 : 2 700 €'))
        self.assertEqual(t['resultat']['questions'][0]['question'], 'La mise en demeure a-t-elle été reçue ?')

    def test_appui_non_retrouve_devient_hypothese(self):
        def props(par_texte):
            return [{'passage': par_texte['Facture n° 2 : 2 500 €'], 'texte': 'Facture n° 2 : 2 700 €', 'appui': 'fait_etabli',
                     'citation_piece': 'phrase qui n’est pas dans la pièce'}]
        r, t = self.conduire(FauxModele(props))
        p = t['resultat']['propositions'][0]
        self.assertEqual((p['appui'], p['citation_piece']), ('hypothese', ''))
        self.assertIn('hypothèse', p['notes'][0])

    def test_montant_invente_corrige_puis_retire(self):
        def props(par_texte):
            return [{'passage': par_texte['Facture n° 2 : 2 500 €'], 'texte': 'Facture n° 2 : 9 999 €', 'appui': 'allegation', 'citation_piece': ''}]
        r, t = self.conduire(FauxModele(props))
        self.assertEqual(t['resultat']['propositions'][0]['texte'], 'Facture n° 2 : 2 700 €')       # corrigée au second tour
        self.assertIn('Corrigée après contrôle.', t['resultat']['propositions'][0]['notes'])
        self.rid, self.v = self.rid, self.v
        self.desk.db.execute('DELETE FROM hn_travaux')
        self.desk.db.commit()
        r, t = self.conduire(FauxModele(props, corrige=False))
        self.assertEqual(t['resultat']['propositions'], [])
        self.assertIn('montant absent de la pièce et du passage', t['resultat']['reserves'][0])

    def test_passage_deja_tranche_jamais_repris(self):
        pid = self.passage('Facture n° 2 : 2 500 €')
        R.decider(self.desk, self.acteur, self.rid, pid, 'garder')
        modele = FauxModele(lambda par_texte: [{'passage': pid, 'texte': 'Facture n° 2 : 2 700 €', 'appui': 'allegation'}])
        r, t = self.conduire(modele)
        self.assertNotIn(pid, [p['id'] for p in modele.recus[0][1]['passages']])
        self.assertEqual(t['resultat']['propositions'], [])
        self.assertEqual(t['mesures']['ecartees'], 1)

    def test_limite_hv8_jamais_transmise_ni_proposee(self):
        ST.schema(self.desk)   # limite fixée par le client (HV8), écrite comme la carte « Objectif et mandat »
        self.desk.db.execute("INSERT OR REPLACE INTO hv8_cadres(matter,limite,version,auteur,maj) VALUES('DOS-001','Transiger au plus à 3 100 €.',1,'avocate','2026-12-16')")
        self.desk.db.commit()
        modele = FauxModele(lambda par_texte: [{'passage': par_texte['Total : 3 500 €'], 'texte': 'Total : 3 100 €', 'appui': 'allegation'}],
                            corrige=False)
        r, t = self.conduire(modele)
        self.assertNotIn('Transiger', json.dumps([c for _s, c in modele.recus], ensure_ascii=False))
        self.assertEqual(t['resultat']['propositions'], [])
        self.assertIn('limite du mandat', t['resultat']['reserves'][0])

    def test_reprendre_ce_texte_par_le_choix_modifier(self):
        r, t = self.conduire(FauxModele())
        p = t['resultat']['propositions'][0]
        R.decider(self.desk, self.acteur, self.rid, p['passage'], 'modifier', p['texte'])
        d = R.vue(self.desk, self.acteur, self.rid)
        choisi = next(x for x in d['effet']['passages'] if x['id'] == p['passage'])['decision']
        self.assertEqual((choisi['decision'], choisi['texte']), ('modifier', 'Facture n° 2 : 2 700 €'))

    def test_piece_illisible(self):
        with patch.object(R, '_segments', lambda desk, vid: []):
            r, t = self.conduire(FauxModele())
        self.assertEqual(r['etat'], 'echec')
        self.assertIn('pas de texte lisible', t['erreur'])


if __name__ == '__main__':
    unittest.main()
