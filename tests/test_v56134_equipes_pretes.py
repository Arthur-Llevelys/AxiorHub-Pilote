"""5.6.134 (lot EQ) : les six équipes prêtes et le choix automatique. IA simulée, dossier fictif."""
import json
import unittest

from agent import equipe134 as Q, equipes_pretes134 as E
import test_v5648 as t48
from test_v56134_equipe import MID, Socle


class Choix(unittest.TestCase):
    def test_l_equipe_suit_le_travail_demande(self):
        for cle, demandes in {
            'contentieux': ('Prépare des conclusions en réponse', 'Rédige la mise en demeure au locataire', 'Rédige la lettre à l’employeur qui conteste le licenciement', 'rédige l’assignation en paiement du bail',
                            'Prépare la requête en injonction de payer', 'Rédige la déclaration de créance', 'Analyse le jugement en vue de l’appel de la décision'),
            'contrats': ('Relis ce contrat de prestation dans l’intérêt du client', 'Rédige un bail commercial', 'Propose des clauses de repli', 'Prépare le protocole transactionnel'),
            'cession': ('Prépare une cession de 100 % des actions d’une SAS', 'Relis la garantie d’actif et de passif', 'Rédige la cession du fonds de commerce', 'Audit avant l’acquisition de la société'),
            'numerique': ('Examine ce contrat SaaS de 35 pages', 'Réponds à la CNIL', 'Rédige la clause de sous-traitance RGPD', 'Contrôle les données personnelles collectées'),
            'opinion': ('Vérifie mon raisonnement juridique. Cherche à démontrer que ma conclusion est erronée', 'Donne une seconde opinion sur cet acte', 'Critique cette consultation'),
            'consultation': ('Le bailleur peut-il reprendre les locaux ?', 'Quels sont les risques pour le gérant', 'Fais le point sur ce dossier', ''),
        }.items():
            for q in demandes:
                self.assertEqual(cle, E.choisir(q), q)

    def test_six_equipes_completes(self):
        self.assertEqual(['Contentieux', 'Contrats', 'Cession et acquisition', 'Numérique et RGPD', 'Consultation juridique', 'Seconde opinion'], [x['nom'] for x in E.toutes()])
        self.assertEqual([7, 5, 7, 5, 4, 4], [len(x['agents']) for x in E.toutes()])
        for x in E.toutes():
            actifs = x['agents']
            self.assertEqual(1, sum(a['role'] == 'redacteur' for a in actifs))
            self.assertEqual('citations', actifs[-1]['role'], 'les textes cités sont toujours contrôlés en dernier')
            self.assertEqual([], [a['nom'] for a in actifs if Q.mal_place(actifs, a)])
            self.assertLessEqual(len(actifs), Q.MAX_ACTIFS)
            self.assertEqual(len(actifs), len({a['nom'] for a in actifs}))
        self.assertIsNone(E.prete('prete-inconnue'))

    def test_fais_travailler_ton_equipe(self):
        for q, attendu in (('Fais travailler ton équipe sur ce dossier : prépare des conclusions en réponse', ('', 'prépare des conclusions en réponse')),
                           ('Faites travailler l’équipe « Contrats » : relis les conditions générales', ('Contrats', 'relis les conditions générales'))):
            self.assertEqual(attendu, Q.lire_demande(q))
        self.assertEqual('', Q.lire_demande('Fais travailler ton équipe sur ce dossier')[1], 'le travail reste à préciser')
        self.assertIsNone(Q.lire_demande('Il a fait travailler son équipe le dimanche'))


class Equipes(Socle):
    def test_admises_par_les_memes_regles_que_les_autres(self):
        for x in E.toutes():
            propre = Q.valider(self.d, 'administrateur', x['agents'])
            self.assertEqual([(a['nom'], a['consigne'], a['actif']) for a in x['agents']], [(a['nom'], a['consigne'], a['actif']) for a in propre], x['nom'])

    def test_choix_automatique_puis_le_mien(self):
        eq, auto = Q.retenir(self.d, 'cabinet', 'Relis ce contrat de prestation')
        self.assertEqual(('Contrats', True), (eq['nom'], auto))
        self.assertEqual(('Mon équipe', False), (lambda r: (r[0]['nom'], r[1]))(Q.retenir(self.d, 'cabinet', 'Relis ce contrat', ident=Q.ORIGINELLE)))
        self.assertEqual('Seconde opinion', Q.retenir(self.d, 'cabinet', 'Relis ce contrat', nom='seconde opinion')[0]['nom'])
        self.assertFalse(self.d.db.execute('SELECT 1 FROM equipes134').fetchone(), 'choisir n’écrit rien')
        self.composer('lecteur', 'redacteur')
        eq, auto = Q.retenir(self.d, 'cabinet', 'Relis ce contrat de prestation')
        self.assertEqual(('Mon équipe', False), (eq['nom'], auto), 'une équipe composée par la personne passe avant')

    def test_copier_garde_le_choix_automatique(self):
        ident = Q.copier(self.d, 'cabinet', 'prete-contrats')
        self.assertEqual(['Mon équipe', 'Contrats'], [x['nom'] for x in Q.equipes(self.d, 'cabinet')])
        self.assertTrue(ident.startswith('eq-'))
        self.assertTrue(Q.retenir(self.d, 'cabinet', 'Prépare des conclusions en réponse')[1])
        self.assertEqual(ident, Q.equipe(self.d, 'cabinet', nom='Contrats')['id'], 'la copie personnelle passe avant l’équipe prête du même nom')

    def test_annonce_dit_quelle_equipe_a_ete_choisie(self):
        x = Q.annonce(self.d, 'cabinet', 'administrateur', MID, travail='Rédige la mise en demeure au locataire')
        self.assertEqual(('prete-contentieux', True), (x['id'], x['auto']))
        self.assertIn('Équipe choisie pour ce travail : « Contentieux » (Analyste des pièces, ', Q.phrase_annonce(x))


class Reseau(Socle):
    def geste(self, route, corps, cookie):
        return self.call('/api440/m56134/equipe/' + route, 'POST', corps, auth=False, extra={'HTTP_COOKIE': '%s=%s' % (t48.cx.COOKIE, cookie)})

    def test_le_travail_demande_ne_passe_pas_dans_l_adresse(self):
        cookie = self.admin_cookie()
        x = json.loads(self.geste('preparer', {'dossier': MID, 'equipe': '', 'travail': 'Examine ce contrat SaaS'}, cookie)['body'])
        self.assertEqual(('prete-numerique', 'Numérique et RGPD', True), (x['id'], x['nom'], x['auto']))
        self.assertEqual(7, len(x['equipes']))
        self.assertEqual('origine', x['equipes'][0]['id'])
        y = json.loads(self.geste('preparer', {'dossier': MID, 'equipe': 'origine', 'travail': ''}, cookie)['body'])
        self.assertEqual(('Mon équipe', False), (y['nom'], y['auto']))
        page = self.request('/mon-equipe', cookie=cookie)['body']
        self.assertEqual(6, page.count('data-equipe="prete-'))
