"""5.6.134 (lot EQ) : AxiorHub décide de travailler en équipe, ou le propose, d'après le travail demandé. IA simulée, dossier fictif."""
import json
import unittest
from unittest.mock import patch

from agent import equipe134 as Q, equipe_choix134 as C, equipe_web134 as W
from agent.common import Stop
import test_v56134_equipe as base
from test_v56134_equipe import IA, MID

LOURD = 'Rédige des conclusions en réponse aux arguments adverses, avec la jurisprudence applicable'
MOYEN = 'Prépare la requête et une chronologie des faits du dossier'
SIMPLE = 'Rédige la mise en demeure à envoyer au locataire'


class Juger(unittest.TestCase):
    def test_selon_le_travail(self):
        for attendu, demandes in (
                ('equipe', (LOURD, 'Établis une consultation sur la prescription, avec les textes applicables et les points faibles', 'Prépare en équipe la réponse au bailleur', 'Rédige la note avec ton équipe')),
                ('proposer', (MOYEN, 'Rédige l’assignation en référé et le bordereau de pièces')),
                ('seule', (SIMPLE, 'Résume le bail', 'Quel est le montant du loyer ?', LOURD + ', une seule IA suffit', LOURD + ', réponse rapide', 'Rédige une chronologie du dossier',
                           'Rédige une clause sur le travail en équipe de nuit', 'Analyse la situation de plusieurs agents commerciaux', 'Résume le litige avec l’équipe pédagogique', ''))):
            for q in demandes:
                self.assertEqual(attendu, C.juger(q)[0], q)

    def test_le_nombre_de_pieces_compte(self):
        q = 'Rédige la déclaration de créance de notre client'
        self.assertEqual(('seule', 'proposer'), (C.juger(q)[0], C.juger(q, C.BEAUCOUP)[0]))
        self.assertEqual('seule', C.juger(SIMPLE, 500)[0], 'un travail simple reste à une seule IA')


class Choix(base.Socle):
    confier, fil, tache, faire, parts = (getattr(base.Travailler, n) for n in ('confier', 'fil', 'tache', 'faire', 'parts'))

    def travaux(self):
        return [(r['kind'], r['status']) for r in self.d.db.execute("SELECT kind,status FROM jobs WHERE kind IN ('equipe134','travail133') ORDER BY id")]

    def vu(self):
        return W._travaux(self.d, 'cabinet', MID)['travaux']      # noqa: SLF001

    def refuse(self, code, geste, *args):
        with self.assertRaises(Stop) as refus:
            geste(*args)
        self.assertEqual(code, str(refus.exception))

    def test_travail_lourd_l_equipe_part_seule_et_dit_pourquoi(self):
        fil = self.confier(LOURD)
        self.assertEqual([('equipe134', 'pending')], self.travaux(), 'un seul travail lancé')
        dit = self.fil(fil)[0]
        self.assertIn('Ce travail se prête à une équipe : acte ou étude de fond, regard critique demandé, recherche de droit demandée.', dit)
        self.assertIn('« Contentieux »', dit)
        self.assertTrue(self.vu()[0]['choisie'])
        self.faire()
        self.assertIn('Le congé du 3 mars 2026', self.fil(fil)[1])
        self.assertIn(LOURD, next(t for s, _, _, t in IA.appels if s == 'redaction'), 'la demande entière arrive au Rédacteur')

    def test_une_seule_ia_suffit(self):
        fil = self.confier(LOURD)
        C.seule(self.d, 'cabinet', self.vu()[0]['id'])
        self.assertEqual([('equipe134', 'cancelled'), ('travail133', 'pending')], self.travaux())
        self.assertIn('Une seule IA reprend ce travail', self.fil(fil)[-1])
        self.assertEqual([], self.vu())

    def test_equipe_confiee_par_l_avocat_pas_de_bouton_une_seule_ia(self):
        self.confier()
        x = self.vu()[0]
        self.assertFalse(x['choisie'])
        self.refuse('equipe134_travail_absent', C.seule, self.d, 'cabinet', x['id'])

    def test_travail_intermediaire_propose_sans_attendre(self):
        self.confier(MOYEN)
        self.assertEqual([('travail133', 'pending')], self.travaux(), 'une seule IA a commencé')
        x = self.vu()[0]
        self.assertEqual('propose', x['etat'])
        self.assertIn('plusieurs documents demandés', x['texte'])
        self.assertIn('Environ', x['annonce'])
        self.assertEqual([], W._travaux(self.d, 'autre', MID)['travaux'])      # noqa: SLF001
        self.refuse('equipe134_offre', C.accepter, self.d, 'autre', x['id'])
        C.accepter(self.d, 'cabinet', x['id'])
        self.assertEqual([('travail133', 'cancelled'), ('equipe134', 'pending')], self.travaux(), 'un seul résultat arrivera')
        self.refuse('equipe134_offre', C.accepter, self.d, 'cabinet', x['id'])
        self.faire()
        self.assertEqual('fait', self.d.db.execute('SELECT etat FROM equipes134_travaux').fetchone()[0])

    def test_refuser_et_nouvelle_demande(self):
        self.confier(MOYEN)
        C.refuser(self.d, 'cabinet', self.vu()[0]['id'])
        self.assertEqual([], self.vu())
        self.confier(MOYEN)
        self.confier(MOYEN + ' avant vendredi')
        self.assertEqual(1, len(self.vu()), 'la dernière proposition seulement')
        self.assertFalse(any(k == 'equipe134' for k, _ in self.travaux()))

    def test_travail_simple_rien_de_neuf(self):
        self.confier(SIMPLE)
        self.assertEqual(([('travail133', 'pending')], []), (self.travaux(), self.vu()))

    def test_le_choix_de_chacun(self):
        self.assertEqual('decide', C.choix(self.d, 'cabinet'))
        C.choisir(self.d, 'cabinet', 'propose')
        self.confier(LOURD)
        self.assertEqual((['travail133'], ['propose']), ([k for k, _ in self.travaux()], [x['etat'] for x in self.vu()]))
        C.choisir(self.d, 'cabinet', 'demande')
        self.confier(LOURD)
        self.assertEqual([], self.vu())
        self.confier('Prépare en équipe la réponse au bailleur')
        self.assertEqual('equipe134', self.travaux()[-1][0], 'demandée en toutes lettres')
        self.refuse('equipe134_choix', C.choisir, self.d, 'cabinet', 'toujours')
        self.assertEqual('decide', C.choix(self.d, 'autre'))

    def test_ia_externe_jamais_lancee_sans_un_geste(self):
        vraie = Q.annonce
        with patch.object(Q, 'annonce', lambda *a, **k: {**vraie(*a, **k), 'externes': ['Rédacteur']}):
            self.confier(LOURD)
        self.assertEqual((['travail133'], ['propose']), ([k for k, _ in self.travaux()], [x['etat'] for x in self.vu()]))

    def test_redacteur_empeche_ou_panne_du_choix_la_reponse_suit_son_cours(self):
        vraie = Q.annonce
        with patch.object(Q, 'annonce', lambda *a, **k: {**vraie(*a, **k), 'bloque': True}):
            self.confier(LOURD)
        with patch.object(C, 'juger', side_effect=ValueError):
            self.confier(LOURD)
        self.assertEqual((['travail133'] * 2, []), ([k for k, _ in self.travaux()], self.vu()))

    def test_page_mon_equipe(self):
        C.choisir(self.d, 'cabinet', 'propose')
        html = W.page_html(self.d, '', {}, 'cabinet', 'avocat')
        self.assertIn('value="propose" checked', html)
        self.assertEqual(3, html.count('name="eq134-autonomie"'))
        self.assertTrue(all(W.allowed('assistant', 'POST', W.PREFIXE + r) for r in ('accepter', 'refuser', 'seule', 'autonomie')))


del base.Travailler, base.Composer, base.Ecran, base.Phrase      # leurs essais ont leur module


if __name__ == '__main__':
    unittest.main()
