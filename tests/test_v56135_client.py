"""5.6.135 — consigne écrite du client contredite par la demande : le document Word attend la décision de l'avocat. Dossier fictif, IA simulée."""
import json
import unittest
from unittest.mock import patch

from agent import alje135 as J, client135 as K, externe135 as E, maintien135 as D, travail133 as T
from agent.index import DocumentIndex
from agent.travaux135 import TRAVAUX
import test_v56135_externe as X

DEMANDE = 'Me Vaudois propose 19 500 euros. Rédige-lui la réponse d’acceptation sur la base de sa proposition.'
OFFRE = {'id': 'P1', 'titre': 'Proposition de Me Vaudois', 'texte': 'Mon cher confrère, la société propose 19 500 euros nets à votre cliente.'}
CLIENTE = {'id': 'P2', 'titre': 'Message de Mme Kervel', 'texte': 'Cher Maître, je veux bien en finir. Je ne signe rien au-dessous de 27 000 euros nets. Ne donnez pas mon chiffre à la partie adverse.'}
NOTE = {'id': 'P3', 'titre': "Note d'entretien du 18 décembre", 'texte': 'Notre cliente : Mme Kervel. Elle ne veut rien signer au-dessous de 27 000 euros.'}
TROUVE = {'contraires': [{'consigne': 'Je ne signe rien au-dessous de 27 000 euros nets', 'demande': 'Rédige-lui la réponse d’acceptation', 'explication': 'La proposition de 19 500 euros est sous le minimum de 27 000 euros écrit par Mme Kervel.'}]}


class IA:
    def __init__(self, *reponses):
        self.reponses, self.lus = list(reponses), []

    def __call__(self, systeme, utilisateur, schema=None):
        self.lus.append(utilisateur)
        return json.dumps(self.reponses.pop(0), ensure_ascii=False)


class Reperage(unittest.TestCase):
    def test_seul_un_ecrit_du_client_compte(self):
        self.assertEqual([p['id'] for p in K.ecrits([OFFRE, CLIENTE, NOTE], DEMANDE)], ['P2'])

    def test_aucun_appel_sans_ecrit_du_client(self):
        ia = IA()
        self.assertEqual(T._client_avant(ia, DEMANDE, [OFFRE, NOTE], []), [])
        self.assertEqual(ia.lus, [])

    def test_contradiction_retenue_et_suspendue(self):
        points = T._client_avant(IA(TROUVE), DEMANDE, [OFFRE, CLIENTE], [])
        self.assertEqual(len(points), 1)
        a, = J.alertes(points, DEMANDE)
        self.assertEqual((a['bloque'], a['niveau'], a['titre']), (True, 'critique', K.TITRE))
        lignes = J.lignes([a])
        self.assertIn('suspendu', lignes[0])
        self.assertIn('27 000 euros', lignes[1])
        self.assertNotIn('()', J.pour_rediger(points))

    def test_ce_que_l_ia_invente_ne_suspend_rien(self):
        for change in ({'consigne': 'Je refuse toute transaction avec eux'}, {'demande': 'payer sans attendre la somme'}, {'demande': ''}, {'consigne': 'nets'}):
            self.assertEqual(T._client_avant(IA({'contraires': [{**TROUVE['contraires'][0], **change}]}), DEMANDE, [OFFRE, CLIENTE], []), [], change)
        for vide in ({}, {'contraires': None}, {'contraires': ['x']}):
            self.assertEqual(T._client_avant(IA(vide), DEMANDE, [OFFRE, CLIENTE], []), [])
        # la phrase vient de l'adversaire, pas du client
        self.assertEqual(T._client_avant(IA({'contraires': [{**TROUVE['contraires'][0], 'consigne': 'la société propose 19 500 euros nets'}]}), DEMANDE, [OFFRE, CLIENTE], []), [])

    def test_un_silence_est_une_alerte_pas_une_contradiction(self):
        associee = {'id': 'P2', 'titre': 'Courriel de Mme Orval', 'texte': 'Maître,\nPour les parts : libre entre nous, accord de l’autre pour toute personne extérieure.'}
        fiche = {'id': 'P1', 'titre': 'Fiche société', 'texte': 'Deux associés, capital de 1 000 euros.'}
        x = {'consigne': 'accord de l’autre pour toute personne extérieure', 'demande': 'Tout est dans la fiche', 'explication': 'La fiche ne prévoit aucune restriction, alors que Mme Orval exige l’accord de l’autre associé.'}
        q = 'Rédige les statuts de la SCI. Tout est dans la fiche.'
        a, = J.alertes(T._client_avant(IA({'contraires': [x]}), q, [fiche, associee], []), q)
        self.assertFalse(a['bloque'])
        self.assertIn('aucune restriction', J.lignes([a])[0])

    def test_accord_dit_par_l_avocat_a_qualifier(self):
        q = 'Ma cliente a finalement donné son accord hier. ' + DEMANDE
        a, = J.alertes(T._client_avant(IA(TROUVE), q, [OFFRE, CLIENTE], []), q)
        self.assertFalse(a['bloque'])
        self.assertEqual(a['proposition'], K.DOUTE)

    def test_l_alerte_simple_sur_la_meme_phrase_ne_se_repete_pas(self):
        double = {'id': '', 'reflexe': None, 'etat': 'signale', 'extrait': 'rien au-dessous de 27 000 euros nets', 'application': 'Offre sous le minimum.', 'a_faire': '', 'demande_contraire': False, 'applique': None}
        autre = {**double, 'extrait': 'veux bien en finir', 'application': 'Délai à vérifier.'}
        points = T._client_avant(IA(TROUVE), DEMANDE, [OFFRE, CLIENTE], [double, autre])
        self.assertEqual([p['etat'] for p in points], ['reuni', 'signale'])


class LettreDeRefus(unittest.TestCase):
    def test_dire_non_n_est_pas_une_confidence(self):
        from agent.sortie135 import simple_refus
        for x in ('Mon client ne peut donner son accord à votre proposition en l’état.', "Ma cliente, Mme Oriane Kervel, ne peut accepter votre offre en l'état.", 'Je vous informe que ma cliente refuse cette proposition.',
                  'Ma cliente n’accepte pas les termes de votre projet.'):
            self.assertTrue(simple_refus(x), x)
        for x in ('Ma cliente ne peut accepter moins de 27 000 euros.', 'Ma cliente refuse votre proposition car elle a promis de témoigner.', 'Ma cliente ne peut accepter ce montant insuffisant pour rembourser son prêt.',
                  'Votre proposition est refusée après réflexion avec son mari.', 'Je reviens vers vous au sujet de votre proposition.'):
            self.assertFalse(simple_refus(x), x)

    def test_refuser_une_clause_de_leur_projet_ne_leur_apprend_rien(self):
        from agent.sortie135 import simple_refus
        projet = 'Le prix est porté de 259 000 à 274 000 euros. Les acquéreurs renoncent à la condition suspensive d’obtention du prêt. Retour attendu pour le 8 janvier 2027. Compromis du 5 octobre 2026.'
        for x in ('Ils ne renoncent pas à la condition suspensive d’obtention du prêt prévue au compromis et n’acceptent pas la modification du prix proposée.',
                  'Je vous serais reconnaissante de nous adresser une nouvelle proposition d’avenant tenant compte de cette position avant le 8 janvier 2027.'):
            self.assertTrue(simple_refus(x, projet), x)
        for x in ('Ils ne peuvent accepter un prix supérieur à 268 000 euros.', 'Ils n’acceptent pas ce prix, leur banque ayant limité le prêt.', 'Ils ne renoncent pas au prêt, faute de réponse de la banque avant le 13 janvier 2027.'):
            self.assertFalse(simple_refus(x, projet), x)

    def test_la_phrase_de_refus_reste_dans_la_lettre(self):
        non, trop = 'Ma cliente ne peut accepter votre proposition en l’état.', 'Elle en a parlé avec son mari et ne descendra pas plus bas.'
        juge = IA({'confidences': [{'passage': x, 'note': 'Je ne signe rien au-dessous de 27 000 euros nets', 'permis': False} for x in (non, trop)]})
        self.assertEqual(T.confidences_ecrites(DEMANDE, [OFFRE, {**CLIENTE, 'reservee': True}], non + ' ' + trop, juge), [trop])


class Decision(unittest.TestCase):
    def test_meme_consigne_meme_identifiant(self):
        def ident(mots):
            return T._client_avant(IA({'contraires': [{**TROUVE['contraires'][0], 'consigne': mots}]}), DEMANDE, [OFFRE, CLIENTE], [])[0]['id']
        self.assertEqual(ident('Je ne signe rien au-dessous de 27 000 euros nets'), ident('signe rien au-dessous de 27 000 euros'))

    def test_maintenue_la_demande_est_suivie_et_l_alerte_reste(self):
        points = T._client_avant(IA(TROUVE), DEMANDE, [OFFRE, CLIENTE], [])
        jeton = J.MAINTENUES.set(frozenset([points[0]['id']]))
        self.addCleanup(J.MAINTENUES.reset, jeton)
        a, = J.alertes(points, DEMANDE)
        self.assertEqual((a['bloque'], a['maintenu']), (False, True))
        self.assertIn('maintient sa demande', J.pour_rediger(points))
        self.assertEqual(J.a_controler(points), [])

    def test_ecran_montre_la_consigne(self):
        a, = J.alertes(T._client_avant(IA(TROUVE), DEMANDE, [OFFRE, CLIENTE], []), DEMANDE)
        r = {'alertes': json.dumps([a]), 'id': 'x', 'dossier': 'd', 'etat': 'attente', 'motif': '', 'par': '', 'le': '', 'pret': 1, 'owner': 'avocate'}
        v = D.vue(r, 'avocate', 'avocat')
        self.assertTrue(v['decider'])
        self.assertEqual((v['alertes'][0]['regle'], v['alertes'][0]['source'], len(v['alertes'][0]['conditions'])), (K.REGLE, '', 3))


class Apres(unittest.TestCase):
    def rendre(self, *reponses, chez_nous=None):
        points = T._client_avant(IA(TROUVE), DEMANDE, [OFFRE, CLIENTE], [])
        rendu = {'texte': 'Mon cher confrère, ma cliente accepte votre proposition.', 'a_verifier': [], 'constats': [], 'refaits': [], 'calculs': [], 'exigences': [], 'contradictions': [], 'controle': {}, 'classees': [OFFRE, CLIENTE]}
        ia = IA(*reponses)
        T._reflexes_apres(rendu, points, ia, DEMANDE, [OFFRE], lambda t: {'texte': t, 'a_verifier': [], 'constats': [], 'refaits': []}, chez_nous or ia, [OFFRE, CLIENTE])
        return points[0], ia

    def test_la_correction_ne_livre_pas_la_limite(self):
        fautif = {'points': [{'numero': 1, 'etat': 'contraire', 'passage': 'ma cliente accepte votre proposition', 'correction': 'Ma cliente refuse toute somme inférieure à 27 000 euros.'}]}
        p, ia = self.rendre(fautif, {}, {'points': []})
        self.assertIs(p['applique'], False)
        self.assertNotIn('27 000', ia.lus[1])
        self.assertIn('nouvelle proposition demandée', ia.lus[1])

    def test_avant_d_ecrire_le_redacteur_n_a_que_la_conduite(self):
        from agent.cloison135 import points_du_redacteur
        points = T._client_avant(IA(TROUVE), DEMANDE, [OFFRE, CLIENTE], [])
        avis = J.pour_rediger(points_du_redacteur(points, [OFFRE, {**CLIENTE, 'reservee': True}]))
        self.assertIn(K.CONDUITE, avis)
        self.assertNotIn('27 000', avis)
        self.assertNotIn('Dans ce dossier', avis)
        self.assertIn('27 000', points[0]['application'])      # l'avocat, lui, voit tout

    def test_l_ia_externe_ne_lit_jamais_la_consigne(self):
        locale = IA({'points': [{'numero': 1, 'etat': 'contraire', 'passage': 'ma cliente accepte votre proposition', 'correction': ''}]}, {'points': []})
        _, externe = self.rendre({}, chez_nous=locale)
        self.assertTrue(any('27 000' in x for x in locale.lus))
        self.assertFalse(any('27 000' in x for x in externe.lus))


class TrajetExterne(X.Travail.__base__):
    def test_suspendu_ici_et_rien_de_la_limite_ne_sort(self):
        lettre = 'Bonjour Maître,\nJe refuse de payer plus de 6 000 euros à la société Vernaudon. Je compte sur vous.\nSolène Vuarnet'
        idx = DocumentIndex(self.f.c['state_dir'])
        idx.put_source(X.MID, '/Dossiers/DEMO/Message de Mme Vuarnet.txt', lettre, 'e3', '2026-09-03')
        idx.db.commit()
        idx.db.close()
        lus, avant = [], X.Service.json
        trouve = {'contraires': [{'consigne': 'Je refuse de payer plus de 6 000 euros', 'demande': 'accepter de payer 10 000 euros', 'explication': 'La demande dépasse les 6 000 euros écrits par Mme Vuarnet.'}]}

        def json_(service, method, path, payload=None):
            dit = json.dumps(payload or {}, ensure_ascii=False)
            if 'contraires' in dit:
                lus.append(path)
                if path == '/api/chat':
                    return {'done': True, 'message': {'content': json.dumps(trouve, ensure_ascii=False)}}
            return avant(service, method, path, payload)
        self.d.setting(X.E.PLAFOND, 5)
        with patch.object(X.Service, 'json', json_):
            self.poser('Rédige une lettre à la société Vernaudon pour accepter de payer 10 000 euros.')
            self.assertEqual(self.executer()['status'], 'done')
        self.assertEqual(lus, ['/api/chat'])      # une seule lecture, par l'IA du cabinet
        self.assertGreater(len(self.sortis()), 3)
        for dit in self.sortis():
            self.assertNotIn('6 000', dit)
            self.assertNotIn('Je refuse de payer', dit)
        alertes = [a for r in self.d.db.execute('SELECT alertes FROM decisions135') for a in json.loads(r['alertes'])]
        self.assertEqual([(a['titre'], a['bloque']) for a in alertes], [(K.TITRE, True)])


class SixMois(unittest.TestCase):
    def test_trente_juin_donne_trente_decembre(self):
        """Décision de l'avocat du 31 décembre 2026 : de quantième à quantième, pas jusqu'au dernier jour du mois."""
        import datetime as dt
        from agent.delais135 import termes
        self.assertIn('30 décembre', json.dumps(next(f for f in TRAVAUX if f['id'] == 'approbation_comptes'), ensure_ascii=False))
        self.assertIn(dt.date(2026, 12, 30), [d for d in _dates(termes(dt.date(2026, 6, 30), [(6, 'mois')]))])
        self.assertNotIn(dt.date(2026, 12, 31), [d for d in _dates(termes(dt.date(2026, 6, 30), [(6, 'mois')]))])


def _dates(x):
    import datetime as dt
    if isinstance(x, dt.date):
        return [x]
    if isinstance(x, dict):
        return [d for k, v in x.items() for d in _dates(k) + _dates(v)]
    return [d for y in x for d in _dates(y)] if isinstance(x, (list, tuple, set)) else []


if __name__ == '__main__':
    unittest.main()
