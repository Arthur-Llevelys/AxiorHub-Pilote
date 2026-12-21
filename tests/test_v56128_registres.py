"""5.6.128 (P19) : fiche société et parties remplies depuis les registres (SIREN).

Base temporaire réelle ; registres simulés (annuaire, BODACC, INPI) : aucun réseau. Données fictives (ZORVAL SAS, DURAND, Valbrune, DOS-001).
"""
import unittest
from unittest.mock import patch

from agent import corporate5636 as CO, registres5688 as RG, registres56128 as R8, societe5688 as SO
from agent.common import Stop
from agent.desk import Desk
import test_agent as fx

SIREN = '123456789'
ENT = {'siren': SIREN, 'nom': 'ZORVAL SAS', 'forme_juridique': 'Société par actions simplifiée', 'capital': {'montant': '10000', 'devise': 'EUR'},
       'rcs': 'RCS Valbrune 123 456 789', 'adresse': '1 rue Fictive 69002 Valbrune', 'etat': 'A', 'date_fermeture': '',
       'dirigeants': [{'nom': 'DURAND', 'prenoms': 'Claire Marie', 'qualite': 'Président', 'type': 'personne physique', 'siren': ''}],
       'source': 'API Recherche d’entreprises (recherche-entreprises.api.gouv.fr)', 'date_lecture': '2026-12-20T10:00:00+00:00'}
COLLECTIVE = {'code': 'procedure_ouverte', 'niveau': 'alerte', 'titre': 'Procédure collective', 'texte': 'Procédure collective en cours : redressement judiciaire (fictif).'}


class Base(unittest.TestCase):
    def setUp(self):
        self.f = fx.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.d = Desk(self.f.c)
        self.addCleanup(self.d.db.close)
        self.alertes = []
        for cible, nom, valeur in ((RG, 'entreprise', lambda desk, siren, force=False: dict(ENT)),
                                   (RG, 'annonces', lambda desk, siren, familles=None, limit=100, force=False: {'annonces': []}),
                                   (SO, 'alertes_collective', lambda annonces: list(self.alertes)), (SO, 'alertes_radiation', lambda ent, annonces: [])):
            p = patch.object(cible, nom, valeur)
            p.start()
            self.addCleanup(p.stop)
        p = patch('agent.connexions5652.call_tool', side_effect=Stop('connexion_absente'))   # compte INPI non réglé
        p.start()
        self.addCleanup(p.stop)


class Fiche(Base):
    def test_P19_designation_et_sources(self):
        f = R8.fiche(self.d, '123 456 789 00012')                                       # un SIRET donne son SIREN
        self.assertEqual((f['siren'], f['forme'], f['capital'], f['rcs']), (SIREN, 'SAS', '10000', 'Valbrune'))
        self.assertEqual(f['designation'], 'ZORVAL SAS, société par actions simplifiée au capital de 10 000 €, dont le siège est situé 1 rue Fictive '
                                           '69002 Valbrune, immatriculée au RCS de Valbrune sous le numéro 123 456 789, représentée par Claire DURAND en '
                                           'sa qualité de président')
        self.assertTrue(any('INPI non lue' in x for x in f['limites']))              # compte INPI absent : dit, jamais deviné

    def test_P19_source_en_panne_non_verifie(self):
        def panne(*a, **k):
            raise RG.SourceIndisponible('bodacc')
        with patch.object(RG, 'annonces', panne):
            f = R8.fiche(self.d, SIREN)
        self.assertTrue(any('non vérifiées' in x for x in f['limites']))
        with patch.object(RG, 'entreprise', panne), self.assertRaisesRegex(Stop, 'registres_indisponibles'):
            R8.fiche(self.d, SIREN)
        with patch.object(RG, 'entreprise', lambda desk, siren, force=False: None), self.assertRaisesRegex(Stop, 'entreprise_inconnue'):
            R8.fiche(self.d, SIREN)
        with self.assertRaisesRegex(Stop, 'siren_invalide'):
            R8.fiche(self.d, '12345')


class Corporate(Base):
    def setUp(self):
        super().setUp()
        CO.schema(self.d)
        self.cid = CO.company_save(self.d, {'denomination': 'ZORVAL', 'forme': 'SAS', 'capital': '10000', 'siege': '', 'siren': SIREN})['id']

    def test_P19_proposition_sans_ecriture_puis_validation_partielle(self):
        avant = dict(CO.company(self.d, self.cid))
        r = R8.proposer_societe(self.d, self.cid, '')
        self.assertIn('rien n’est écrit avant', r['message'])
        self.assertEqual(CO.company(self.d, self.cid)['denomination'], avant['denomination'])
        self.assertEqual(self.d.db.execute('SELECT COUNT(*) FROM officers5636').fetchone()[0], 0)
        html = R8.carte_societe_html(self.d, '/p', CO.company(self.d, self.cid))
        self.assertIn('name="champ_siege" checked', html)                              # vide dans la fiche : coché d'office
        self.assertIn('name="champ_denomination">', html)                              # déjà saisie : jamais cochée d'office
        R8.appliquer_societe(self.d, self.cid, {'champ_siege': 'on', 'dirigeant_0': 'on'})
        c = CO.company(self.d, self.cid)
        self.assertEqual((c['siege'], c['denomination']), ('1 rue Fictive 69002 Valbrune', 'ZORVAL'))   # valeur saisie protégée
        self.assertEqual([o['name'] for o in CO.officers(self.d, self.cid)], ['Claire DURAND'])
        with self.assertRaisesRegex(Stop, 'proposition_absente'):
            R8.appliquer_societe(self.d, self.cid, {})

    def test_P19_documents_inpi_dans_le_dossier(self):
        c = CO.company(self.d, self.cid)
        CO.company_save(self.d, dict(c, matter='DOS-001'))
        vus = []
        with patch('agent.inpi5688.demander', lambda desk, siren, matter, repos=True: vus.append((siren, matter)) or True):
            r = R8.documents_societe(self.d, self.cid)
        self.assertEqual(vus, [(SIREN, 'DOS-001')])
        self.assertIn('« Registre »', r['message'])


class Cession(Base):
    def test_P19_partie_proposee_jamais_confirmee_et_alerte(self):
        from agent import cessions5684 as CE
        did = CE.create(self.d, {'type': 'fonds_commerce', 'matter': 'DOS-001'})['id']
        self.alertes = [COLLECTIVE]
        with patch('agent.inpi5688.demander', lambda desk, siren, matter, repos=True: True):
            r = R8.proposer_partie_cession(self.d, did, 'cedant', SIREN)
        self.assertIn('à confirmer', r['message'])
        vue = CE.field_view(self.d, CE.load(self.d, did), 'cedant')
        self.assertEqual(vue['statut'], 'propose')                                       # jamais confirmé d'office
        self.assertTrue(vue['valeur'].startswith('ZORVAL SAS, société par actions simplifiée'))
        titres = [x['title'] for x in CE.decisions(self.d, did)]
        self.assertTrue(any(t.startswith('Procédure collective : Cédant') for t in titres), titres)
        with self.assertRaisesRegex(Stop, 'champ_partie_inconnu'):
            R8.proposer_partie_cession(self.d, did, 'bailleur', SIREN)                  # pas de bailleur dans une cession de fonds
        html = R8.formulaire_cession_html(CE.load(self.d, did))
        self.assertIn('Proposer la désignation', html)


class Routes(Base):
    def test_P19_droits_et_branchements(self):
        from pathlib import Path
        from agent import web440
        from agent.standalone_auth import allowed
        for role in ('avocat', 'assistant', 'administrateur'):
            self.assertTrue(allowed(role, 'POST', '/api440/' + R8.PREFIXE + 'partie'), role)
        self.assertFalse(allowed('client', 'POST', '/api440/' + R8.PREFIXE + 'partie'))
        self.assertEqual(web440.STATIC['/static/v56128-registres.js'], 'text/javascript')
        racine = Path(__file__).resolve().parents[1] / 'agent'
        for fichier, attendu in (('corporate5636.py', 'carte_societe_html'), ('cessions5684.py', 'formulaire_cession_html'),
                                 ('bibliotheque5639.py', 'v56128-registres.js')):
            self.assertIn(attendu, (racine / fichier).read_text(encoding='utf-8'), fichier)
        js = (racine / 'static' / 'v56128-registres.js').read_text(encoding='utf-8')
        self.assertIn('bailleur|preneur', js)
        self.assertIn('window.confirm', js)                                              # un champ rempli n'est remplacé qu'après confirmation


if __name__ == '__main__':
    unittest.main()
