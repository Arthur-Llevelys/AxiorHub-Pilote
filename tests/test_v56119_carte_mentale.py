"""5.6.119 (C8.2) : structure d'un dossier en carte mentale Freeplane (``carte_mentale56119``).

Dossier fictif DOS-001 (DURAND) dans un stockage local temporaire ; pièces, échéance, acte, livrable et notes fictifs. XML relu par
``ElementTree`` ; caractères spéciaux échappés ; droits du dossier appliqués. Aucun réseau, aucun modèle.
"""
from datetime import timedelta
from pathlib import Path
import socket
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

from agent import carte_mentale56119 as K, membres5650
from agent.common import Stop, private_json
from agent.desk import Desk
import test_agent as fixtures
from dates_relatives import aujourdhui_cabinet   # jour du cabinet (tests/dates_relatives.py), jamais la date de la machine

MOI = ('durand@example.test', 'avocat')
MATTERS = [{'id': 'DOS-001', 'client_name': 'DURAND & fils <SARL>', 'path': '/Dossiers/DOS-001 - DURAND', 'references': ['DOS-001', 'RG 24/01234'],
            'aliases': ['DURAND'], 'correspondents': [{'email': 'durand@example.test', 'role': 'client'}]},
           {'id': 'DOS-002', 'client_name': 'MARTIN', 'path': '/Dossiers/DOS-002 - MARTIN', 'references': ['DOS-002'], 'aliases': ['MARTIN'],
            'correspondents': [{'email': 'martin@example.test', 'role': 'client'}]}]
PIECE_SPECIALE = 'Contrat « KERVILAC » & avenant <n° 2> "signé"\x07'


def _interdit(*_a, **_k):
    raise AssertionError('aucun appel réseau dans ces essais')


class Base(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        for cible, nom in ((socket.socket, 'connect'), (socket, 'create_connection')):
            p = patch.object(cible, nom, _interdit)
            p.start()
            self.addCleanup(p.stop)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.racine = Path(self.tmp.name)
        for m in MATTERS:
            (self.racine / m['path'].lstrip('/')).mkdir(parents=True)
        self.f.c['nextcloud'] = {'roots': ['/Dossiers'], 'local_path': str(self.racine)}
        private_json(Path(self.f.c['matters_file']), MATTERS)
        self.desk = Desk(self.f.c)
        self.addCleanup(self.desk.db.close)
        self.addCleanup(membres5650.clear)
        self.semer()

    def semer(self):
        from agent import contentieux5689, notes56113, operations5683
        from agent.echeances450 import ensure_schema
        d = self.desk
        contentieux5689.schema(d)
        for i, (num, titre) in enumerate((('1', 'Contrat de prestation DURAND'), ('2', PIECE_SPECIALE), ('3', 'Facture n° 12'))):
            d.db.execute("INSERT INTO contentieux_exhibits5689(id,matter,cle,cote,numero,numero_cle,titre,created,updated) VALUES(?,?,?,?,?,?,?,'x','x')",
                         ('p%d' % i, 'DOS-001', 'cle%d' % i, 'DURAND', num, '%04d' % int(num), titre))
        d.db.execute("INSERT INTO contentieux_exhibits5689(id,matter,cle,cote,numero,numero_cle,titre,statut,created,updated) "
                     "VALUES('p9','DOS-001','cle9','DURAND','9','0009','Pièce retirée','retiree','x','x')")
        d.db.execute("INSERT INTO contentieux_exhibits5689(id,matter,cle,cote,numero,numero_cle,titre,created,updated) "
                     "VALUES('q1','DOS-002','cleq1','MARTIN','1','0001','Pièce du dossier MARTIN','x','x')")
        ensure_schema(d)
        echeance = (aujourdhui_cabinet() + timedelta(days=20)).isoformat()
        d.db.execute("INSERT INTO deadlines450(id,matter,rule_id,start_event,start_date,due,status,origin,note,created,updated) "
                     "VALUES('e1','DOS-001','appel','signification','2026-01-01',?,'confirmee','manuel','Délai d’appel',?,?)", (echeance, 'x', 'x'))
        operations5683.schema(d)
        d.db.execute("INSERT INTO filings5683(id,dossier,kind,label,destinataire,statut,updated) VALUES('f1','DOS-001','depot','Dépôt des conclusions','greffe','a_preparer','x')")
        notes56113.ensure_schema(d)
        for auteur, titre, partage in ((MOI[0], 'Stratégie DURAND', 'dossier'), ('martin@example.test', 'Note privée de MARTIN', 'prive'),
                                       (MOI[0], 'Ma note personnelle', 'prive')):
            d.db.execute("INSERT INTO notes56113(auteur,dossier,titre,texte,partage,cree,modifie) VALUES(?, 'DOS-001', ?, 'Texte confidentiel ZORVAL', ?, 'x', 'x')",
                         (auteur, titre, partage))
        d.db.commit()
        self.echeance = echeance


class Carte(Base):
    def carte(self):
        return ET.fromstring(K.contenu(self.desk, MOI, 'DOS-001'))

    def test_xml_valide_et_branches_attendues(self):
        brut = K.contenu(self.desk, MOI, 'DOS-001')
        self.assertTrue(brut.startswith(b'<?xml version="1.0" encoding="UTF-8"?>'))
        carte = ET.fromstring(brut)
        self.assertEqual((carte.tag, carte.get('version')), ('map', 'freeplane 1.9.13'))
        racine = carte.find('node')
        self.assertEqual(racine.get('TEXT'), 'DOS-001')
        branches = {b.get('TEXT'): [x.get('TEXT') for x in b.findall('node')] for b in racine.findall('node')}
        self.assertEqual(list(branches), list(K.BRANCHES))
        self.assertEqual(branches['Pièces'][0], 'Pièce n° 1 — Contrat de prestation DURAND')
        self.assertEqual(len(branches['Pièces']), 3)                              # la pièce retirée et celle de DOS-002 n'y sont pas
        self.assertEqual(branches['Parties'], ['DURAND & fils <SARL> — Client'])
        self.assertIn('Délai d’appel', branches['Échéances'][0])
        self.assertTrue(branches['Échéances'][0].startswith('%s/%s/%s' % (self.echeance[8:10], self.echeance[5:7], self.echeance[:4])))
        self.assertIn('Dépôt des conclusions — a_preparer', branches['Actes et livrables'])
        self.assertEqual(sorted(branches['Notes']), ['Ma note personnelle', 'Stratégie DURAND'])   # jamais la note privée d'un autre
        self.assertEqual(racine.find('attribute').get('VALUE'), 'DURAND & fils <SARL>')

    def test_caracteres_speciaux_echappes(self):
        brut = K.contenu(self.desk, MOI, 'DOS-001')
        self.assertIn(b'&amp;', brut)
        self.assertIn(b'&lt;n', brut)
        self.assertNotIn(b'\x07', brut)
        textes = [n.get('TEXT') for n in ET.fromstring(brut).iter('node')]
        self.assertIn('Pièce n° 2 — Contrat « KERVILAC » & avenant <n° 2> "signé"', textes)

    def test_aucun_contenu_de_piece_ni_de_note(self):
        brut = K.contenu(self.desk, MOI, 'DOS-001').decode('utf-8')
        self.assertNotIn('ZORVAL', brut)
        self.assertNotIn('MARTIN', brut)

    def test_branche_vide_lisible(self):
        r = ET.fromstring(K.contenu(self.desk, MOI, 'DOS-002')).find('node')
        self.assertEqual(r.get('TEXT'), 'DOS-002')
        notes = [b for b in r.findall('node') if b.get('TEXT') == 'Notes'][0]
        self.assertEqual([x.get('TEXT') for x in notes.findall('node')], ['(aucun élément)'])

    def test_droits_du_dossier_respectes(self):
        membres5650.set_reserve(self.desk.c['state_dir'], 'DOS-002', ['martin@example.test'])
        for dossier in ('DOS-002', 'DOS-404', ''):
            with self.assertRaises(Stop) as ctx:
                K.contenu(self.desk, MOI, dossier)
            self.assertEqual(str(ctx.exception), 'introuvable')                   # réservé ou absent : même réponse
            with self.assertRaises(Stop):
                K.exporter(self.desk, MOI, dossier)
        self.assertEqual(ET.fromstring(K.contenu(self.desk, ('martin@example.test', 'avocat'), 'DOS-002')).find('node').get('TEXT'), 'DOS-002')
        self.assertFalse(list((self.racine / 'Dossiers/DOS-002 - MARTIN').iterdir()))

    def test_enregistree_dans_le_dossier_sans_remplacer(self):
        r1 = K.exporter(self.desk, MOI, 'DOS-001')
        self.assertEqual(r1['chemin'], '/Dossiers/DOS-001 - DURAND/DOS-001 - carte mentale.mm')
        fichier = self.racine / r1['chemin'].lstrip('/')
        ET.fromstring(fichier.read_bytes())
        r2 = K.exporter(self.desk, MOI, 'DOS-001')
        self.assertEqual(r2['nom'], 'DOS-001 - carte mentale (2).mm')                # jamais d'écrasement
        nom, data = K.telecharger(self.desk, MOI, 'DOS-001', r1['chemin'])
        self.assertEqual((nom, data), ('DOS-001 - carte mentale.mm', fichier.read_bytes()))
        self.assertIn('carte mentale', r1['message'])

    def test_telechargement_borne_au_dossier(self):
        K.exporter(self.desk, MOI, 'DOS-001')
        (self.racine / 'Dossiers/DOS-002 - MARTIN/x.mm').write_bytes(b'<map/>')
        for chemin in ('/Dossiers/DOS-002 - MARTIN/x.mm', '/Dossiers/DOS-001 - DURAND/../DOS-002 - MARTIN/x.mm', '/Dossiers/DOS-001 - DURAND/Contrat.docx', ''):
            with self.assertRaises(Stop, msg=chemin):
                K.telecharger(self.desk, MOI, 'DOS-001', chemin)

    def test_nom_de_fichier_sans_caractere_dangereux(self):
        self.assertEqual(K.nom_fichier('RG 24/01234'), 'RG 24-01234 - carte mentale.mm')
        self.assertEqual(K.nom_fichier('..'), 'dossier - carte mentale.mm')

    def test_routes_et_menu(self):
        for role in ('administrateur', 'avocat', 'assistant'):
            self.assertTrue(K.allowed(role, 'POST', 'm56119/carte/exporter'))
            self.assertTrue(K.allowed(role, 'GET', 'm56119/carte/telecharger?dossier=DOS-001'))
            self.assertFalse(K.allowed(role, 'GET', 'm56119/carte/exporter'))
        menu = K.entrees_menu('DOS-001"<x>')
        self.assertIn('Carte mentale (Freeplane)', menu)
        self.assertIn('Impôt latent par enveloppe', menu)
        self.assertNotIn('<x>', menu)


if __name__ == '__main__':
    unittest.main()
