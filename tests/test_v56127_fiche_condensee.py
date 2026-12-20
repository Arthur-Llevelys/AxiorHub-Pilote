"""5.6.127 (lot FC) : fiche condensée du dossier.

Recette : dossier fictif avec une procédure, un fait enregistré par l'avocat, un fait seulement proposé, un fait tiré d'une correspondance
confidentielle entre avocats, deux pièces au registre, une échéance à venir et une échue, une analyse d'écritures adverses avec son
« essentiel », une information manquante. La fiche les range, date et source chaque ligne, garde les faits proposés à part, se met à jour
dès qu'une donnée change ; l'avocat corrige ou écarte une ligne (priorité sur la donnée d'origine, inchangée) ; le texte transmis à l'IA
est borné et n'emporte jamais la correspondance confidentielle pour un document destiné à un tiers. Aucun modèle, aucun réseau.
"""
from datetime import date, datetime, timedelta, timezone
import json
import socket
import unittest

from dates_relatives import jour
from unittest.mock import patch

from agent import fiche_condensee56127 as F
from agent.common import Stop
from agent.desk import Desk
import test_agent as fx

MID = 'dossier-fictif-fc'


def _refuse(*_a, **_k):
    raise OSError('réseau interdit dans les tests')


def _now():
    return datetime.now(timezone.utc).isoformat()


class FicheCondensee(unittest.TestCase):
    def setUp(self):
        self.f = fx.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        for cible, nom in ((socket.socket, 'connect'), (socket, 'create_connection'), (socket, 'getaddrinfo')):
            p = patch.object(cible, nom, _refuse)
            p.start()
            self.addCleanup(p.stop)
        self.d = Desk(self.f.c)
        self.addCleanup(self.d.db.close)
        from agent import modele5651, memoire5651, echeances450, delta56100, contentieux5689
        modele5651.ensure_schema(self.d)
        memoire5651.ensure_schema(self.d)
        echeances450.ensure_schema(self.d)
        for m in (delta56100, contentieux5689):
            for nom in ('schema', 'ensure_schema'):
                fn = getattr(m, nom, None)
                if callable(fn):
                    fn(self.d)
                    break
        db, n = self.d.db, _now()
        db.execute("INSERT INTO d51_procedures(id,matter,juridiction,chambre,rg,stade,reference,origin,created,updated) VALUES "
                   "('p1',?,'Tribunal judiciaire de Ville-Fictive','2e chambre','26/00001','mise en état',1,'avocat',?,?)", (MID, n, n))
        a = "INSERT INTO d51_assertions(id,matter,kind,text,date_value,date_precision,sources,review,review_at,signature,origin,created,updated) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)"
        db.execute(a, ('a1', MID, 'fait', 'Signature du contrat de prestation.', '2025-03-01', 'jour',
                       json.dumps([{'path': '/Dossiers/F/01 contrat.pdf', 'page': 2}]), 'enregistre', n, 's1', 'document', n, n))
        db.execute(a, ('a2', MID, 'fait', 'Retard de livraison allégué par le client.', '2025-06-10', 'jour',
                       json.dumps([{'path': '/Dossiers/F/02 courriel.pdf'}]), 'propose', '', 's2', 'document', n, n))
        db.execute(a, ('a3', MID, 'fait', 'Proposition transactionnelle du confrère.', '2025-09-01', 'jour',
                       json.dumps([{'path': '/Dossiers/F/Correspondances confrères/lettre confidentielle du confrère.pdf'}]), 'enregistre', n, 's3', 'document', n, n))
        e = "INSERT INTO contentieux_exhibits5689(id,matter,cle,cote,numero,numero_cle,titre,path,created,updated) VALUES (?,?,?,?,?,?,?,?,?,?)"
        db.execute(e, ('x1', MID, 'k1', 'cabinet', '1', '0001', 'Contrat de prestation', '/Dossiers/F/01 contrat.pdf', n, n))
        db.execute(e, ('x2', MID, 'k2', 'adverse', '3', '0003', 'Bon de livraison', '/Dossiers/F/adv 3.pdf', n, n))
        futur, passe = (jour(0) + timedelta(days=20)).isoformat(), (jour(0) - timedelta(days=3)).isoformat()
        dl = "INSERT INTO deadlines450(id,matter,rule_id,start_event,start_date,due,status,origin,source_path,created,updated) VALUES (?,?,?,?,?,?,?,?,?,?,?)"
        db.execute(dl, ('d1', MID, 'regle-fictive', 'notification', '2026-01-01', futur, 'confirmee', 'manuel', '/Dossiers/F/ordonnance.pdf', n, n))
        db.execute(dl, ('d2', MID, 'regle-fictive', 'notification', '2026-01-01', passe, 'confirmee', 'manuel', '/Dossiers/F/ancienne.pdf', n, n))
        note = ('Note sur les conclusions n° 2 de la partie adverse\n\nL’essentiel :\n- La partie adverse demande 12 000 € de dommages et intérêts.\n'
                '- Elle invoque le retard de livraison.\n\nChronologie relevée')
        db.execute("INSERT INTO delta56100_resultats(id,cabinet,event_id,dossier,piece_id,version_id,sha256,baseline_id,partie,titre,etat,note,created,updated) "
                   "VALUES ('r1','cab','ev1',?,'pc2','v1','h','b','Société Fictive','Conclusions adverses n° 2','a_relire',?,?,?)", (MID, note, n, n))
        db.execute("INSERT INTO d51_gaps(id,matter,expected,created,updated) VALUES ('g1',?,'Date de la mise en demeure',?,?)", (MID, n, n))
        db.commit()

    def lignes(self, section, **kw):
        fiche = F.construire(self.d, MID, **kw)
        return [l for k, _t, ls in fiche['sections'] if k == section for l in ls]

    def test_sections_dates_et_sources(self):
        proc = self.lignes('procedure')
        self.assertIn('26/00001', proc[0]['texte'])
        self.assertEqual(proc[0]['origine'], 'saisie de l’avocat')
        faits = self.lignes('faits')
        self.assertEqual([l['texte'][:10] for l in faits], ['2025-03-01', '2025-09-01'])
        self.assertEqual(faits[0]['sources'], ['01 contrat.pdf p. 2'])
        self.assertTrue(faits[0]['date'])
        proposes = self.lignes('proposes')
        self.assertEqual(len(proposes), 1)
        self.assertEqual(proposes[0]['marque'], 'proposé')                       # jamais mêlé aux faits enregistrés
        self.assertEqual([l['texte'][:12] for l in self.lignes('pieces')], ['Notre pièce ', 'Pièce advers'])
        echeances = self.lignes('echeances')
        self.assertEqual(len(echeances), 1)                                     # l'échéance passée n'y est plus
        self.assertEqual(echeances[0]['sources'], ['ordonnance.pdf'])
        adverse = self.lignes('adverse')
        self.assertEqual(len(adverse), 2)
        self.assertIn('12 000', adverse[0]['texte'])
        self.assertEqual(adverse[0]['marque'], 'à vérifier sur la pièce')
        self.assertEqual(self.lignes('manquant')[0]['texte'], 'Date de la mise en demeure')

    def test_correspondance_confidentielle_jamais_pour_un_tiers(self):
        self.assertNotIn('transactionnelle', ' '.join(l['texte'] for l in self.lignes('faits', confidential=False)))
        self.assertNotIn('transactionnelle', F.pour_ia(self.d, MID, confidential=False))

    def test_mise_a_jour_immediate_et_date(self):
        maj = F.construire(self.d, MID)['maj']
        self.assertEqual(F.construire(self.d, MID)['maj'], maj)                 # rien n'a changé : même date
        n = _now()
        self.d.db.execute("INSERT INTO contentieux_exhibits5689(id,matter,cle,cote,numero,numero_cle,titre,path,created,updated) "
                          "VALUES ('x3',?,'k3','cabinet','2','0002','Mise en demeure','/Dossiers/F/03 med.pdf',?,?)", (MID, n, n))
        self.d.db.commit()
        self.assertIn('Notre pièce n° 2 — Mise en demeure', [l['texte'] for l in self.lignes('pieces')])
        self.assertGreaterEqual(F.construire(self.d, MID)['maj'], maj)

    def test_correction_de_l_avocat_prioritaire(self):
        cle = self.lignes('adverse')[0]['cle']
        with self.assertRaises(Stop):
            F.corriger(self.d, ('assistant1', 'assistant'), MID, cle, 'corriger', 'x')
        with self.assertRaises(Stop):
            F.corriger(self.d, ('avocat1', 'avocat'), MID, 'inconnue', 'corriger', 'x')
        F.corriger(self.d, ('avocat1', 'avocat'), MID, cle, 'corriger', 'La partie adverse demande 10 000 € (et non 12 000 €).')
        ligne = self.lignes('adverse')[0]
        self.assertTrue(ligne['corrige'])
        self.assertIn('10 000', ligne['texte'])
        self.assertIn('12 000', ligne['avant'])                                 # la donnée d'origine reste visible
        note = self.d.db.execute("SELECT note FROM delta56100_resultats WHERE id='r1'").fetchone()[0]
        self.assertIn('12 000', note)                                           # et inchangée
        texte = F.pour_ia(self.d, MID)
        self.assertIn('10 000', texte)
        self.assertIn('corrigé par l’avocat', texte)
        cle2 = self.lignes('pieces')[1]['cle']
        F.corriger(self.d, ('avocat1', 'avocat'), MID, cle2, 'ecarter')
        self.assertEqual(len(self.lignes('pieces')), 1)
        F.corriger(self.d, ('avocat1', 'avocat'), MID, cle2, 'retablir')
        self.assertEqual(len(self.lignes('pieces')), 2)

    def test_texte_pour_ia_borne(self):
        texte = F.pour_ia(self.d, MID)
        self.assertTrue(texte.startswith('Fiche condensée du dossier'))
        for attendu in ('Échéances à venir', 'Pièces clés', 'Position de l’adversaire'):
            self.assertIn(attendu, texte)
        self.assertNotIn('Signature du contrat', texte)                         # déjà transmis par contexte5651 : pas de doublon
        self.assertLessEqual(len(F.pour_ia(self.d, MID, budget=150)), 400)
        self.assertEqual(F.pour_ia(self.d, 'dossier-vide'), '')

    def test_contexte_de_redaction(self):
        from agent import contexte5651
        with patch('agent.modele5651.refresh', lambda d, m: {'state': 'ok'}):
            out = contexte5651.for_drafting(self.d, MID)
        self.assertIn('fiche_condensee', out)
        self.assertIn('Échéances à venir', out['fiche_condensee'])

    def test_routes(self):
        self.assertTrue(F.allowed('avocat', 'POST', 'm56127/fiche-condensee/corriger'))
        self.assertFalse(F.allowed('assistant', 'POST', 'm56127/fiche-condensee/corriger'))
        self.assertFalse(F.allowed('avocat', 'GET', 'm56127/fiche-condensee/corriger'))


if __name__ == '__main__':
    unittest.main()
