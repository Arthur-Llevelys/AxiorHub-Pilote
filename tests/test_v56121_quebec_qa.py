"""5.6.121 (lot QA, cahier § 13 : QA1, QA2) : préréglage « Cabinet individuel · Québec » sans bascule silencieuse du droit applicable ;
premier lancement « Vous exercez en France / au Québec » avec un dossier fictif québécois.

Données fictives seulement (DURAND, MARTIN, DOS-001, KERVILAC, ZORVAL, example.test ; NEQ 1100000000, 514 555-0100, H0H 0H0). Aucun
service réel : faux Ollama sur l'adresse de bouclage, résolution de nom et connexions refusées hors de l'hôte local.
"""
import socket
import unittest
import uuid
from unittest.mock import patch

import test_v56121_preferences as tp
import test_v56121_premier as tpl
from agent import juridiction56120 as J
from agent import premier56121 as P
from agent import preferences56121 as pm
from agent import preferences_web56121 as pw

LOCAUX = ('127.0.0.1', 'localhost', '::1')
_GETADDRINFO = socket.getaddrinfo
_CONNECT = socket.socket.connect


def _resolution_locale(hote, *a, **k):
    if str(hote) not in LOCAUX:
        raise AssertionError('résolution de nom non simulée : %r' % (hote,))
    return _GETADDRINFO(hote, *a, **k)


def _connexion_locale(self, adresse, *a, **k):
    if isinstance(adresse, tuple) and adresse[0] in LOCAUX:
        return _CONNECT(self, adresse, *a, **k)
    raise AssertionError('aucune connexion réseau réelle dans ces essais')


def setUpModule():
    global _rustines
    _rustines = [patch('socket.getaddrinfo', _resolution_locale), patch.object(socket.socket, 'connect', _connexion_locale),
                 patch.object(P, 'PAUSE_ETAPE', 0)]
    for r in _rustines:
        r.start()


def tearDownModule():
    for r in _rustines:
        r.stop()


def regler_droit(desk, code):
    etat = J._etat(desk)
    J.enregistrer_droit_cabinet(desk, 'cabinet', 'administrateur', {'droit': code, 'version': etat['version'], 'cle': uuid.uuid4().hex, 'confirme': True})


# ====================================================================================== QA1 : préréglage Québec, pas de bascule silencieuse
class PrereglageQuebec(tp.Base):
    def test_page_propose_d_abord_le_prereglage_du_droit_actuel(self):
        self.assertEqual(pm.ordre_prereglages(self.d), ['individuel_fr', 'individuel_qc'])
        html = pw.prereglages_html(self.d, '/p', 'cabinet', 'administrateur')
        self.assertIn('id="prereglage" data-pm121-prereglage="individuel_fr"', html)
        regler_droit(self.d, 'CA-QC')
        self.assertEqual(pm.ordre_prereglages(self.d), ['individuel_qc', 'individuel_fr'])
        html = pw.prereglages_html(self.d, '/p', 'cabinet', 'administrateur')
        self.assertIn('id="prereglage" data-pm121-prereglage="individuel_qc"', html)
        self.assertLess(html.index('Cabinet individuel · Québec'), html.index('Cabinet individuel · France'))
        self.assertIn('Droit québécois et canadien (fédéral)', html)
        self.assertIn('Loi 25 (Québec)', html)
        # l'autre préréglage montre le changement de droit et sa case de confirmation
        autre = html[html.index('id="prereglage-individuel_fr"'):]
        self.assertIn('data-pm121-droit="FR"', autre)
        self.assertIn('name="droit_confirme"', autre)
        self.assertIn('Ce qui ne change pas', autre)

    def test_proposition_quebec_sur_un_cabinet_francais(self):
        p = pm.proposition(self.d, 'individuel_qc')
        self.assertEqual(p['titre'], 'Cabinet individuel · Québec')
        self.assertTrue(p['droit']['change'])
        self.assertEqual((p['droit']['actuel'], p['droit']['apres']), ('FR', 'CA-QC'))
        rubriques = [x['rubrique'] for x in p['droit']['apercu']['change']]
        for r in ('Droit applicable du cabinet', 'Devise', 'Taxes', 'Renseignements personnels'):
            self.assertIn(r, rubriques)
        infos = {x['quoi']: x['apres'] for x in p['lignes'] if x.get('info')}
        self.assertEqual(infos['Renseignements personnels'], 'Loi 25 (Québec)')
        self.assertEqual(infos['Contrôles propres au droit français (SIREN, TVA intracommunautaire)'], 'Non appliqués')
        self.assertIsNone(self.d.settings(pm.PREREGLAGE))                                       # rien n'est écrit
        self.assertEqual(J.droit_cabinet(self.d), 'FR')

    def test_appliquer_le_prereglage_france_sur_un_cabinet_quebecois_exige_la_confirmation(self):
        regler_droit(self.d, 'CA-QC')
        version = J._etat(self.d)['version']
        cle = 'pm121-cle-fictive-qa01'
        statut, corps = self.appel('preferences/prereglage', {'prereglage': 'individuel_fr', 'accord': True, 'cle': cle})
        self.assertTrue(statut.startswith('400'), corps)
        self.assertIn('change le droit applicable du cabinet', corps['message'])
        self.assertEqual(J.droit_cabinet(self.d), 'CA-QC')                                       # aucune bascule silencieuse
        self.assertIsNone(self.d.settings(pm.PREREGLAGE))                                       # et rien d'autre n'a été appliqué
        self.assertIsNone(self.d.settings('ai:politique'))
        statut, corps = self.appel('preferences/prereglage', {'prereglage': 'individuel_fr', 'accord': True, 'cle': cle, 'droit_confirme': True,
                                                              'droit_version': str(version + 5)})
        self.assertTrue(statut.startswith('409'), corps)                                         # version affichée périmée
        self.assertEqual(J.droit_cabinet(self.d), 'CA-QC')
        statut, corps = self.appel('preferences/prereglage', {'prereglage': 'individuel_fr', 'accord': True, 'cle': cle, 'droit_confirme': True,
                                                              'droit_version': str(version)})
        self.assertTrue(statut.startswith('200'), corps)
        self.assertEqual(J.droit_cabinet(self.d), 'FR')
        self.assertIn('Droit applicable du cabinet : France.', corps['faits'])
        self.assertEqual(self.d.db.execute("SELECT COUNT(*) FROM audit WHERE action='juridiction56120_droit_cabinet'").fetchone()[0], 2)

    def test_prereglage_quebec_sur_un_cabinet_quebecois_ne_touche_pas_au_droit(self):
        regler_droit(self.d, 'CA-QC')
        statut, corps = self.appel('preferences/prereglage', {'accord': True, 'cle': 'pm121-cle-fictive-qa02'})   # sans préréglage nommé
        self.assertTrue(statut.startswith('200'), corps)
        self.assertEqual(corps['message'], 'Préréglage « Cabinet individuel · Québec » appliqué.')
        self.assertFalse([f for f in corps['faits'] if f.startswith('Droit applicable')])
        self.assertEqual(J.droit_cabinet(self.d), 'CA-QC')
        self.assertEqual(self.d.settings(pm.PREREGLAGE)['id'], 'individuel_qc')

    def test_prereglage_quebec_sur_un_cabinet_francais_apres_confirmation(self):
        version = J._etat(self.d)['version']
        statut, corps = self.appel('preferences/prereglage', {'prereglage': 'individuel_qc', 'accord': True, 'cle': 'pm121-cle-fictive-qa03',
                                                              'droit_confirme': True, 'droit_version': version})
        self.assertTrue(statut.startswith('200'), corps)
        self.assertIn('Droit applicable du cabinet : Québec.', corps['faits'])
        self.assertEqual(J.droit_cabinet(self.d), 'CA-QC')
        self.assertFalse(J.controles_francais(self.d))                                          # pas de contrôles SIREN ni TVA


# ====================================================================================== QA2 : premier lancement France / Québec
class PremierQuebec(tpl.Base):
    def test_premier_ecran_quebecois_preselectionne_selon_le_droit_du_cabinet(self):
        html = P.page_html(self.desk, '/p', *tpl.ADMIN)
        self.assertIn('value="FR" checked', html)
        self.assertIn('data-droit="FR"', html)
        regler_droit(self.desk, 'CA-QC')
        html = P.page_html(self.desk, '/p', *tpl.ADMIN)
        self.assertIn('value="CA-QC" checked', html)
        self.assertIn('data-pl121-fictif-droit="CA-QC"', html)
        for attendu in ('Cour du Québec', 'DURAND Construction inc.', '38 000 $', 'NEQ 1100000000'):
            self.assertIn(attendu, html)
        for absent in ('RG ', 'TJ Valbrune', '€', 'RPVA', 'data-pl121-droit-note'):
            self.assertNotIn(absent, html)
        reglages = [c for c, *_x in P.REGLAGES]
        self.assertEqual(reglages[0], 'droit')                                                     # « Et pour votre cabinet ? » : Droit applicable

    def test_choisir_le_quebec_ne_change_que_le_dossier_fictif(self):
        html = P.page_html(self.desk, '/p', *tpl.ADMIN, droit='CA-QC')
        self.assertIn('Seul le dossier fictif suit ce choix', html)
        self.assertIn('droit56120=CA-QC#juridiction56120', html)                                  # écran « ce qui change » de Paramètres
        avocat = P.page_html(self.desk, '/p', *tpl.AVOCAT, droit='CA-QC')
        self.assertNotIn('droit56120=CA-QC', avocat)
        self.assertIn('Seul l’administrateur peut changer le droit applicable du cabinet', avocat)
        self.assertEqual(J.droit_cabinet(self.desk), 'FR')

    def _travail(self, corps):
        statut, d = self.appel('travail', corps)
        self.assertEqual(statut, '200 OK', d)
        return self.attendre(d['id'])

    def test_travail_quebecois_avec_l_ia_consigne_et_cadrage_du_quebec(self):
        t = self._travail({'droit': 'CA-QC'})
        self.assertEqual((t['etat'], t['mode'], t['droit']), ('termine', 'reel', 'CA-QC'))
        self.assertEqual(J.droit_cabinet(self.desk), 'FR')                                          # le cabinet reste en droit français
        req = self.ollama.requetes_chat()[-1]
        systeme = '\n'.join(m['content'] for m in req['messages'] if m['role'] == 'system')
        demande = req['messages'][-1]['content']
        self.assertIn('Raisonne en droit québécois et canadien (fédéral)', systeme)
        self.assertIn('Aucune transposition du droit français', systeme)
        self.assertEqual(systeme.count('CADRAGE JURIDIQUE —'), 1)
        self.assertNotIn('avocat français', systeme)
        self.assertNotIn('Raisonne en droit français', systeme)
        for attendu in ('Cour du Québec', '45 990,00 $', 'TPS', 'TVQ', 'mandat', 'Demande introductive d’instance', 'Pièce P-2'):
            self.assertIn(attendu, demande)
        for absent in ('RG ', '€', 'TTC', 'RPVA', 'TJ '):
            self.assertNotIn(absent, demande)
        self.assertIn('Pièce P-1 — Contrat d’entreprise', t['pieces'])

    def test_travail_francais_garde_le_cadrage_francais(self):
        t = self._travail({})
        self.assertEqual((t['etat'], t['droit']), ('termine', 'FR'))
        systeme = '\n'.join(m['content'] for m in self.ollama.requetes_chat()[-1]['messages'] if m['role'] == 'system')
        self.assertIn('Raisonne en droit français', systeme)
        self.assertNotIn('québécois', systeme)

    def test_droit_hors_liste_refuse(self):
        # 5.6.121 (lot PE) : DE, ES, UK-EAW et US (« cadrage seulement ») ont désormais leur dossier fictif neutre ; un droit hors liste reste refusé
        statut, d = self.appel('travail', {'droit': 'IT'})
        self.assertNotEqual(statut, '200 OK')
        self.assertEqual(d['message'], 'Choisissez la France ou le Québec.')


class PremierQuebecSansIA(tpl.Base):
    ollama_actif = False

    def test_exemple_quebecois_prepare_a_l_avance(self):
        statut, d = self.appel('travail', {'droit': 'CA-QC'})
        self.assertEqual(statut, '200 OK', d)
        t = self.attendre(d['id'])
        self.assertEqual((t['etat'], t['mode']), ('termine', 'simule'))
        for attendu in ('45 990,00 $', 'TPS', 'TVQ', 'pièce P-2', 'Cour du Québec', '[À COMPLÉTER'):
            self.assertIn(attendu, t['texte'])
        for absent in ('€', 'RG ', 'TTC'):
            self.assertNotIn(absent, t['texte'])
        controle = next(x for x in t['etapes'] if x['cle'] == 'controle')
        self.assertIn('P-1, P-2', controle['detail'])


if __name__ == '__main__':
    unittest.main()
