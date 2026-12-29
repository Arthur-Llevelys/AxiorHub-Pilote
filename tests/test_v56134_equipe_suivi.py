"""5.6.134 (lot EQ) : suivre le travail de l'équipe, le suspendre, le reprendre, l'annuler. IA simulée, dossier fictif."""
import json
import unittest

from agent import equipe134 as Q
from agent.common import Stop
import test_v5648 as t48
import test_v56134_equipe as base
from test_v56134_equipe import IA, MID


class Suivi(base.Socle):
    confier, fil, tache, faire, parts = (getattr(base.Travailler, n) for n in ('confier', 'fil', 'tache', 'faire', 'parts'))

    def lancer(self):
        self.composer('lecteur', 'delais', 'redacteur')
        fil = self.confier()
        return fil, Q.suivi(self.d, 'cabinet', MID)[0]

    def etat(self):
        return self.d.db.execute('SELECT etat FROM equipes134_travaux').fetchone()[0]

    def test_ce_que_l_avocat_voit(self):
        _, x = self.lancer()
        self.assertEqual(('Mon équipe', 'attente', 0, 3), (x['equipe'], x['etat'], x['finis'], x['total']))
        self.d.db.execute("UPDATE jobs SET status='running' WHERE kind='equipe134'")
        x = Q.suivi(self.d, 'cabinet', MID)[0]
        self.assertEqual(['en_cours', 'attente', 'attente'], [a['etat'] for a in x['agents']])
        self.assertEqual({'nom', 'etat', 'duree'}, set(x['agents'][0]), 'ni note, ni projet, ni nom d’une pièce')
        self.assertEqual([], Q.suivi(self.d, 'autre', MID))
        self.assertEqual([], Q.suivi(self.d, 'cabinet', 'DOS-999'))

    def test_suspendre_garde_ce_qui_est_fait_puis_reprend(self):
        fil, x = self.lancer()

        def suspendre_pendant(_):
            Q.suspendre(self.d, 'cabinet', x['id'])
            return json.dumps({'calculs': []})
        IA.gestes['delais'] = suspendre_pendant
        with self.assertRaises(Stop):
            self.faire()
        y = Q.suivi(self.d, 'cabinet', MID)[0]
        self.assertEqual(('suspendu', 2), (y['etat'], y['finis']))
        self.assertEqual(1, len(self.fil(fil)), 'aucun document n’est posé')
        ancienne = self.tache()
        self.assertEqual('abstention', self.faire(ancienne)['status'], 'l’ancienne tâche ne travaille plus')
        IA.appels, IA.gestes = [], {}
        Q.reprendre(self.d, 'cabinet', x['id'])
        self.assertNotEqual(ancienne, self.tache())
        self.assertEqual('done', self.faire()['status'])
        self.assertFalse(any(s in ('lecteur', 'delais') for s, *_ in IA.appels), 'rien n’est refait')
        self.assertEqual([], Q.suivi(self.d, 'cabinet', MID))
        self.assertNotIn('tache', json.loads(self.d.db.execute('SELECT equipe FROM equipes134_travaux').fetchone()[0]))

    def test_annuler_pendant_le_travail(self):
        fil, x = self.lancer()

        def annuler_pendant(_):
            Q.annuler(self.d, 'cabinet', x['id'])
            return 'Note rendue trop tard.'
        IA.gestes['lecteur'] = annuler_pendant
        with self.assertRaises(Stop):
            self.faire()
        self.assertEqual('annule', self.etat())
        self.assertEqual('Travail annulé. Aucun document n’est rendu.', self.fil(fil)[1])
        self.assertEqual(0, self.d.db.execute("SELECT count(*) FROM jobs WHERE kind='equipe134' AND status IN ('pending','running','suspended')").fetchone()[0])
        for geste in (Q.suspendre, Q.reprendre, Q.annuler):
            with self.assertRaises(Stop):
                geste(self.d, 'cabinet', x['id'])
        self.assertEqual(2, len(self.fil(fil)))

    def test_reprendre_apres_une_erreur_et_pas_pendant_l_arret(self):
        _, x = self.lancer()
        with self.assertRaises(Stop) as refus:
            Q.reprendre(self.d, 'cabinet', x['id'])
        self.assertEqual('equipe134_arret_en_cours', str(refus.exception))
        self.d.db.execute("UPDATE jobs SET status='error' WHERE kind='equipe134'")
        self.d.db.commit()
        self.assertEqual('interrompu', Q.suivi(self.d, 'cabinet', MID)[0]['etat'])
        Q.reprendre(self.d, 'cabinet', x['id'])
        self.assertEqual('attente', Q.suivi(self.d, 'cabinet', MID)[0]['etat'])

    def test_seul_celui_qui_a_confie_conduit(self):
        _, x = self.lancer()
        for geste in (Q.suspendre, Q.reprendre, Q.annuler):
            with self.assertRaises(Stop):
                geste(self.d, 'autre', x['id'])
        self.assertEqual('prevu', self.etat())

    def test_par_le_reseau(self):
        cookie = self.admin_cookie()
        x = json.loads(self.request('/api440/m56134/equipe/suivi', cookie=cookie, query='dossier=' + MID)['body'])
        self.assertEqual({'travaux': []}, x)
        r = self.call('/api440/m56134/equipe/annuler', 'POST', {'id': 'et-x', 'dossier': MID}, auth=False, extra={'HTTP_COOKIE': '%s=%s' % (t48.cx.COOKIE, cookie)})
        self.assertEqual(('404', 'equipe134_travail_absent'), (r['status'][:3], json.loads(r['body'])['error']))
        self.assertNotEqual('200', self.request('/api440/m56134/equipe/annuler', 'POST', {'id': 'et-x', 'dossier': MID}, cookie=cookie)['status'][:3])


del base.Travailler, base.Composer, base.Ecran, base.Phrase      # leurs essais ont leur module


if __name__ == '__main__':
    unittest.main()
