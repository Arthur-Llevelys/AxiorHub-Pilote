"""5.6.122 (lot HN) : conduite vérifiée — retour d'un contrat en négociation, contrôle en quatre étapes.

Faux Nextcloud, modèle SIMULÉ (réponses écrites ici), aucun réseau. Contrat FICTIF (ZORVAL / KERVILAC, DOS-001).
- La reformulation d'un refus (« entité concurrente » → « rivaux du secteur ») échappe au contrôle par les mots et est retrouvée à
  l'étape sémantique ; une citation non recopiée à l'identique, une position inventée ou un bloc inexistant sont écartés et comptés.
- Contradictoire : référence absente du contrat marquée « à relire ». Recommandation : rédaction qui reprend le refus retirée ; montant
  d'une limite du mandat retiré du message ; la limite n'est jamais transmise au moteur.
- Arrêt : aucun résultat publié, même tardif. Reprise : les étapes faites ne rappellent pas le moteur. Livraison : document changé →
  « à revoir ». Harness : refusé sans moteur local ; avec un SDK simulé, un appel d'outil interrompt l'étape ; journal de session coupé.
"""
import json
import unittest
from unittest.mock import patch

import test_v56122_hv11 as T
from agent import conduite56122 as H, negociation56122 as N
from agent.common import Stop

AVOCAT = T.AVOCAT
REFUS = 'L’Exploitant peut céder la licence à toute entité concurrente.'
REFORMULE = 'Les rivaux du secteur sont admis comme bénéficiaires du droit d’usage.'
REVENU_LIGNES = T.V3[:8] + ['Article 14 — Bénéficiaires', REFORMULE] + T.V3[8:]


class FauxModele:
    """Rejoue les quatre étapes ; ``reponses`` : système → réponse JSON (texte)."""
    def __init__(self, test, **reponses):
        self.test, self.reponses, self.recus = test, reponses, []

    def complete(self, messages, temperature=None, max_tokens=None, json_schema=None):
        systeme, contexte = messages[0]['content'], json.loads(messages[1]['content'])
        self.recus.append((systeme, contexte))
        if systeme == H.SYSTEME_SEMANTIQUE:
            blocs = {p['texte']: p['bloc'] for p in contexte['paragraphes']}
            pid = contexte['positions'][0]['id']
            out = [{'position': pid, 'bloc': blocs[REFORMULE], 'citation': 'rivaux du secteur sont admis comme bénéficiaires', 'relation': 'reprend',
                    'explication': 'Des rivaux du secteur sont des entités concurrentes ; le droit d’usage équivaut à la licence.'},
                   {'position': pid, 'bloc': blocs[REFORMULE], 'citation': 'texte qui ne figure pas dans le paragraphe', 'relation': 'reprend'},
                   {'position': 'inventee', 'bloc': blocs[REFORMULE], 'citation': 'rivaux du secteur sont admis', 'relation': 'reprend'},
                   {'position': pid, 'bloc': 'b999', 'citation': 'rivaux du secteur sont admis', 'relation': 'reprend'}]
            return json.dumps({'rapprochements': out})
        if systeme == H.SYSTEME_CONTRADICTOIRE:
            pid = contexte['points'][0]['id']
            return json.dumps({'points': [{'id': pid, 'arguments_adverses': ['Le droit d’usage n’est pas une cession (art. 1240 du Code civil).'],
                                           'faiblesses': ['Le refus visait la cession, non la sous-licence.']}]})
        pid = contexte['points'][0]['id']
        return json.dumps({'recommandations': [{'id': pid, 'decision': 'maintenir_refus', 'motif': 'Même effet que la clause refusée.',
                                                'redaction_alternative': self.reponses.get('alternative', 'Aucune entité concurrente ne peut bénéficier du droit d’usage sans accord écrit.'),
                                                'message_confrere': self.reponses.get('message', 'Cher Confrère, la clause 14 reprend un point déjà refusé.')}]})


class Base(T.Base):
    def setUp(self):
        super().setUp()
        v = N.examiner(self.desk, AVOCAT, T.ENVOYE, '', self.nc)
        self.mid = v['dossier']
        N.noter(self.desk, AVOCAT, self.mid, 'refus', 'Cession à un concurrent', REFUS)
        N.noter(self.desk, AVOCAT, self.mid, 'limite', 'Prix', 'Ne pas descendre sous 110 000 €')
        self.nc.add(T.REVENU, T.docx(REVENU_LIGNES))
        self.files = []
        p = patch.object(self.desk, 'enqueue', side_effect=lambda kind, args, **k: self.files.append((kind, args)) or 1)
        p.start()
        self.addCleanup(p.stop)

    def conduire(self, modele=None, reference=T.ENVOYE):
        out = H.lancer(self.desk, AVOCAT, T.REVENU, reference, client=self.nc)
        self.modele = modele or FauxModele(self)
        r = H.executer(self.desk, {'travail': out['id']}, model=self.modele, client=self.nc)
        return out['id'], r, H.vue(self.desk, AVOCAT, out['id'])['travail']


class Negociation(Base):
    def test_mots_seuls_manquent_la_reformulation(self):
        v = N.examiner(self.desk, AVOCAT, T.REVENU, T.ENVOYE, self.nc)
        self.assertNotIn('refus_reapparu', [c['code'] for c in v['constats']])

    def test_quatre_etapes_et_reformulation_retrouvee(self):
        tid, r, t = self.conduire()
        self.assertEqual(r['etat'], 'pret')
        self.assertEqual([x['faite'] for x in t['etapes']], [True] * 4)
        sem = t['resultat']['semantique']
        self.assertEqual(len(sem), 1)
        self.assertEqual((sem[0]['relation'], sem[0]['gravite'], sem[0]['citation']), ('reprend', 'critique', 'rivaux du secteur sont admis comme bénéficiaires'))
        self.assertEqual(t['mesures']['ecartees'], 3)             # citation inexacte, position inventée, bloc inexistant
        point = t['resultat']['points'][0]
        self.assertTrue(point['arguments_adverses'] and point['faiblesses'])
        self.assertIn('non vérifiée : art. 1240', point['a_relire'])      # article cité absent du contrat
        self.assertEqual(point['recommandation']['decision'], 'maintenir_refus')
        self.assertTrue(point['recommandation']['redaction_alternative'])

    def test_limite_jamais_transmise_et_jamais_exposee(self):
        modele = FauxModele(self, message='Cher Confrère, nous pourrions accepter 110 000 € HT.')
        tid, r, t = self.conduire(modele)
        envoye = json.dumps([c for _s, c in modele.recus], ensure_ascii=False)
        self.assertNotIn('110 000', envoye)
        self.assertNotIn('limite', [p.get('nature') for _s, c in modele.recus for p in c.get('positions', [])])
        reco = t['resultat']['points'][0]['recommandation']
        self.assertEqual(reco['message_confrere'], '')
        self.assertTrue(t['resultat']['reserves'])

    def test_rédaction_qui_reprend_le_refus_retiree(self):
        tid, r, t = self.conduire(FauxModele(self, alternative=REFUS))
        reco = t['resultat']['points'][0]['recommandation']
        self.assertEqual(reco['redaction_alternative'], '')
        self.assertIn('formulation refusée', reco['notes'][0])

    def test_document_change_a_revoir(self):
        modele = FauxModele(self)
        complete = modele.complete

        def changer(*a, **k):
            out = complete(*a, **k)
            if a[0][0]['content'] == H.SYSTEME_RECOMMANDATION:
                self.nc.add(T.REVENU, T.docx(REVENU_LIGNES + ['Ajout tardif.']))
            return out
        modele.complete = changer
        tid, r, t = self.conduire(modele)
        self.assertEqual(r['etat'], 'a_revoir')


class ArretReprise(Base):
    def test_arret_rien_publie_meme_tardif(self):
        modele = FauxModele(self)
        complete = modele.complete

        def arreter_pendant(*a, **k):
            H.arreter(self.desk, AVOCAT, self.tid)
            return complete(*a, **k)
        modele.complete = arreter_pendant
        out = H.lancer(self.desk, AVOCAT, T.REVENU, T.ENVOYE, client=self.nc)
        self.tid = out['id']
        r = H.executer(self.desk, {'travail': self.tid}, model=modele, client=self.nc)
        t = H.vue(self.desk, AVOCAT, self.tid)['travail']
        self.assertEqual((r['etat'], t['etat'], t['resultat']), ('arrete', 'arrete', None))

    def test_reprise_sans_rappeler_les_etapes_faites(self):
        out = H.lancer(self.desk, AVOCAT, T.REVENU, T.ENVOYE, client=self.nc)
        modele = FauxModele(self)
        complete = modele.complete

        def panne(*a, **k):
            if a[0][0]['content'] == H.SYSTEME_CONTRADICTOIRE:
                raise RuntimeError('panne simulée')
            return complete(*a, **k)
        modele.complete = panne
        self.assertEqual(H.executer(self.desk, {'travail': out['id']}, model=modele, client=self.nc)['etat'], 'echec')
        self.desk.db.execute("UPDATE hn_travaux SET etat='en_cours' WHERE id=?", (out['id'],))   # la file rejoue le travail interrompu
        self.desk.db.commit()
        modele2 = FauxModele(self)
        self.assertEqual(H.executer(self.desk, {'travail': out['id']}, model=modele2, client=self.nc)['etat'], 'pret')
        self.assertNotIn(H.SYSTEME_SEMANTIQUE, [s for s, _c in modele2.recus])     # étape sémantique déjà faite : pas rappelée

    def test_un_seul_travail_en_cours_par_document(self):
        H.lancer(self.desk, AVOCAT, T.REVENU, T.ENVOYE, client=self.nc)
        with self.assertRaisesRegex(Stop, 'conduite_en_cours'):
            H.lancer(self.desk, AVOCAT, T.REVENU, T.ENVOYE, client=self.nc)
        self.assertEqual(self.files[0][0], 'conduite56122')

    def test_autre_compte_ne_voit_ni_n_arrete(self):
        out = H.lancer(self.desk, AVOCAT, T.REVENU, T.ENVOYE, client=self.nc)
        with self.assertRaisesRegex(Stop, 'conduite_introuvable'):
            H.arreter(self.desk, ('autre', 'assistant'), out['id'])


class FauxHarness:
    def __init__(self, **kw):
        self.kw, self.ferme = kw, False
        FauxHarness.dernier = self
        self.outil = False

    def run(self, consigne, session_id='', on_notification=None):
        if self.outil:
            on_notification({'method': 'command/run', 'params': {'tool': 'pwsh'}})
        return type('R', (), {'final_response': json.dumps({'rapprochements': []}), 'finish_reason': 'completed'})()

    def close(self):
        self.ferme = True


class Harness(Base):
    def test_refuse_sans_moteur_local(self):
        with self.assertRaisesRegex(Stop, 'harness_moteur_local_requis'):
            H.MoteurHarness(self.desk, self.mid, 'x', fabrique=FauxHarness)

    def test_garde_fous_et_outil_interdit(self):
        cfg = {'type': 'openai_local', 'url': 'http://127.0.0.1:8888', 'model': 'modele-fictif'}
        with patch('agent.moteur56118.fournisseur', lambda c: cfg), patch('agent.moteur56118.est_local', lambda c: True):
            m = H.MoteurHarness(self.desk, self.mid, 'essai', fabrique=FauxHarness)
        kw = FauxHarness.dernier.kw
        self.assertEqual((kw['base_url'], kw['profile']), ('http://127.0.0.1:8888/v1', 'sdk-minimal'))
        patch_ = open(kw['patches'][0], encoding='utf-8').read()
        self.assertIn('session-log-deepseek', patch_)
        self.assertIn('enabled: false', patch_)
        self.assertEqual(list(__import__('pathlib').Path(kw['cwd']).iterdir()), [])     # espace de travail vide
        self.assertEqual(m.json('S', {'x': 1}), {'rapprochements': []})
        FauxHarness.dernier.outil = True
        with self.assertRaisesRegex(Stop, 'harness_outil_interdit'):
            m.json('S', {'x': 1})
        m.fermer()
        self.assertTrue(FauxHarness.dernier.ferme)

    def test_reglage_moteur_reserve_et_carte(self):
        with self.assertRaisesRegex(Stop, 'conduite_moteur_reserve'):
            H.regler_moteur(self.desk, AVOCAT, 'harness')
        H.regler_moteur(self.desk, ('admin', 'administrateur'), 'harness')
        self.assertEqual(H.moteur_choisi(self.desk), 'harness')
        html = H.reglage_html(self.desk, '/p', 'administrateur')
        self.assertIn('Harness indisponible', html)
        self.assertIn('value="harness" checked', html)


class Verifications(unittest.TestCase):
    def test_citation_et_montants(self):
        self.assertTrue(H.cite('Les rivaux du  secteur sont admis.', 'rivaux du secteur sont'))
        self.assertFalse(H.cite('Les rivaux du secteur sont admis.', 'rivaux'))
        self.assertEqual(H.montants('110 000 € puis 1.500,50 euros et 30 EUR'), {11000000, 150050, 3000})


class Traductions(unittest.TestCase):
    def test_phrases_traduites(self):
        from agent import ecrans5632 as EC
        phrases = list(H.MESSAGES.values()) + list(H.RELATIONS.values()) + list(H.DECISIONS.values()) + [l for _k, l in H.ETAPES]
        phrases += list(H.MOTEURS.values()) + ['Rapprochements trouvés par l’IA et vérifiés (3)', '2 appel(s) au modèle', 'durée 4.5 s',
                                               'Contrôle approfondi en quatre étapes', 'Lancer le contrôle approfondi']
        for langue in ('en', 'de', 'es', 'fi'):
            table = EC.dictionary(langue)
            self.assertEqual([x for x in phrases if EC.phrase(x, table) is None], [], langue)


if __name__ == '__main__':
    unittest.main()
