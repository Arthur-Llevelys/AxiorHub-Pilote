"""5.6.121 (lot PM : PM1, PM3, PM4) : préréglage « Cabinet individuel · France », ce que l'assistant peut lire, ce que le logiciel a retenu
de vous (``preferences56121``, ``preferences_web56121``).

Données fictives (DURAND, MARTIN…, DOS-001…, example.test) ; aucun réseau : la boîte de messagerie est un faux objet local et toute
résolution de nom hors de l'hôte local est refusée ; tout appel au modèle fait échouer (classe ``Cabinet``). Le parcours P121r2 vérifie les
deux pages dans un vrai navigateur.
"""
import io
import json
import socket
import unittest
from unittest.mock import patch

from test_v5695_aujourdhui import Cabinet
from agent import acces5683, preferences56121 as pm, preferences_web56121 as pw, vueia5688

AVOCATE = 'avocate@example.test'
_vrai_getaddrinfo = socket.getaddrinfo


def _local_seulement(hote, *a, **k):
    if hote not in ('127.0.0.1', 'localhost', '::1'):
        raise OSError('résolution de nom interdite pendant les essais : %s' % hote)
    return _vrai_getaddrinfo(hote, *a, **k)


class FausseBoite:
    """Boîte IMAP locale : note les dossiers consultés, ne rend aucun message."""
    validity = '1'

    def __init__(self):
        self.dossiers = []

    def search(self, folder, *criteres):
        self.dossiers.append(folder)
        return []


class Base(Cabinet):
    def setUp(self):
        super().setUp()
        p = patch('socket.getaddrinfo', side_effect=_local_seulement)
        p.start()
        self.addCleanup(p.stop)
        from agent import membres5650
        self.addCleanup(membres5650.clear)

    def appel(self, route, body=None, role='administrateur', owner='cabinet', csrf='jeton', method='POST'):
        raw = json.dumps(body or {}).encode()
        env = {'HTTP_X_AXIORHUB_USER': owner, 'HTTP_X_AXIORHUB_ROLE': role, 'HTTP_ORIGIN': 'https://cabinet.example.test', 'HTTP_X_CSRF_TOKEN': csrf,
               'CONTENT_LENGTH': str(len(raw)), 'CONTENT_TYPE': 'application/json', 'wsgi.input': io.BytesIO(raw), 'REQUEST_METHOD': method}
        from agent import web5689
        r = web5689.api(env, self.d, {'origin': 'https://cabinet.example.test', 'csrf': 'jeton'}, '/p', 'm5689/' + route, {}, method)
        return r['status'], json.loads(r['body'] or '{}')

    def lire(self, question='Liste mes courriels reçus aujourd’hui', matter=''):
        self.d.c['mail'] = {'host': 'imap.example.test', 'username': 'cabinet@example.test', 'inbox': 'INBOX', 'own_addresses': ['cabinet@example.test']}
        boite = FausseBoite()
        sources, etat = acces5683.read_mail(self.d, question, matter=matter, box=boite)
        return boite, etat


# ====================================================================================== PM3 : ce que l'assistant peut lire
class Perimetre(Base):
    def test_cabinet_existant_garde_son_reglage(self):
        self.assertEqual(pm.perimetre(self.d)['mode'], 'tout')
        self.assertEqual(pm.perimetre(self.d)['origine'], 'existant')
        self.assertFalse(vueia5688.blocked(self.d, 'courriels'))
        boite, etat = self.lire()
        self.assertEqual(boite.dossiers, ['INBOX'])                                              # comme avant : la boîte de réception
        self.assertNotEqual(etat['statut'], 'refuse')
        self.assertIsNone(self.d.settings(pm.PERIMETRE))                                         # rien n'est écrit sans geste

    def test_nouveau_cabinet_jamais_toute_la_messagerie_par_defaut(self):
        pm.marquer_nouveau(self.d)
        self.assertEqual(pm.perimetre(self.d)['mode'], 'a_choisir')
        self.assertTrue(vueia5688.blocked(self.d, 'courriels'))                                  # catégorie fermée pour tous les lecteurs de l'IA
        self.assertFalse(vueia5688.blocked(self.d, 'agenda'))
        boite, etat = self.lire()
        self.assertEqual(boite.dossiers, [])                                                     # aucune connexion
        self.assertEqual(etat['statut'], 'refuse')
        self.assertIn('Choisissez d’abord ce que l’assistant peut lire', etat['erreur'])

    def test_un_dossier(self):
        pm.marquer_nouveau(self.d)
        statut, corps = self.appel('preferences/perimetre', {'mode': 'dossier', 'dossier': 'DOS-002'})
        self.assertTrue(statut.startswith('200'), corps)
        self.assertEqual(corps['message'], 'Périmètre de lecture enregistré.')
        self.assertFalse(vueia5688.blocked(self.d, 'courriels'))
        self.assertEqual(pm.courriels_permis(self.d)['dossier'], 'DOS-002')
        self.assertTrue(pm.courriels_permis(self.d, 'DOS-001')['refus'])
        self.assertTrue(pm.courriels_permis(self.d, '', 'sent')['refus'])
        boite, etat = self.lire(matter='DOS-001')
        self.assertEqual((boite.dossiers, etat['statut']), ([], 'refuse'))
        self.assertIn('pas dans le périmètre', etat['erreur'])
        boite, etat = self.lire()
        self.assertEqual(etat.get('source'), 'classement')                                      # courriels classés dans DOS-002 seulement
        self.assertEqual(boite.dossiers, [])                                                     # aucun classé : aucune connexion

    def test_une_boite_dediee(self):
        statut, corps = self.appel('preferences/perimetre', {'mode': 'boite', 'boite': 'AxiorHub/À traiter'})
        self.assertTrue(statut.startswith('200'), corps)
        boite, etat = self.lire()
        self.assertEqual(boite.dossiers, ['AxiorHub/À traiter'])
        boite, etat = self.lire('Liste mes courriels envoyés hier')
        self.assertEqual((boite.dossiers, etat['statut']), ([], 'refuse'))

    def test_toute_la_messagerie_seulement_sur_confirmation_et_refus_lisibles(self):
        pm.marquer_nouveau(self.d)
        statut, corps = self.appel('preferences/perimetre', {'mode': 'tout'})
        self.assertTrue(statut.startswith('400'))
        self.assertIn('cochez la confirmation', corps['message'])
        self.assertEqual(pm.perimetre(self.d)['mode'], 'a_choisir')
        self.assertTrue(self.appel('preferences/perimetre', {'mode': 'tout', 'confirme': True})[0].startswith('200'))
        self.assertEqual(pm.perimetre(self.d)['mode'], 'tout')
        for corps_, attendu in (({'mode': 'n’importe'}, 'Choisissez un dossier'), ({'mode': 'dossier', 'dossier': 'DOS-999'}, 'dossier existant'),
                                ({'mode': 'boite', 'boite': ''}, 'nom de la boîte')):
            statut, corps = self.appel('preferences/perimetre', corps_)
            self.assertTrue(statut.startswith('400'), corps)
            self.assertIn(attendu, corps['message'])
        statut, corps = self.appel('preferences/perimetre', {'mode': 'tout', 'confirme': True}, role='avocat', owner=AVOCATE)
        self.assertTrue(statut.startswith('403'))
        self.assertIn('Seul l’administrateur', corps['message'])
        self.assertTrue(self.appel('preferences/perimetre', {'mode': 'tout', 'confirme': True}, csrf='faux')[0].startswith('403'))
        self.assertEqual(self.d.db.execute("SELECT COUNT(*) FROM audit WHERE action='preferences56121_perimetre'").fetchone()[0], 1)


# ====================================================================================== PM1 : préréglage « Cabinet individuel · France »
class Prereglage(Base):
    def test_propose_sans_rien_ecrire(self):
        p = pm.proposition(self.d)
        self.assertEqual(p['titre'], 'Cabinet individuel · France')
        quoi = [x['quoi'] for x in p['lignes']]
        self.assertEqual(quoi, ['Droit applicable du cabinet', 'Rôles et droits', 'Choix du modèle', 'Ce que l’assistant peut lire', 'Règle fixe'])
        self.assertEqual(p['lignes'][-1]['apres'], 'Prépare sans envoyer, déposer ni facturer.')
        self.assertIsNone(self.d.settings(pm.PREREGLAGE))
        self.assertIsNone(self.d.settings('ai:politique'))

    def test_applique_sur_accord_seulement(self):
        cle = 'pm121-cle-fictive-0001'
        statut, corps = self.appel('preferences/prereglage', {'prereglage': 'individuel_fr', 'cle': cle})
        self.assertTrue(statut.startswith('400'))
        self.assertIn('rien n’est changé sans votre accord', corps['message'])
        self.assertTrue(self.appel('preferences/prereglage', {'accord': True, 'cle': cle}, role='avocat', owner=AVOCATE)[0].startswith('403'))
        statut, corps = self.appel('preferences/prereglage', {'prereglage': 'individuel_fr', 'accord': True, 'cle': cle})
        self.assertTrue(statut.startswith('200'), corps)
        self.assertIn('Choix du modèle : automatique parmi les modèles autorisés.', corps['faits'])
        politique = self.d.settings('ai:politique')
        self.assertEqual((politique['mode'], politique['fournisseurs'], politique['consentement']), ('auto', ['ollama'], False))   # aucune sortie externe ajoutée
        from agent.juridiction56120 import droit_cabinet
        self.assertEqual(droit_cabinet(self.d), 'FR')
        self.assertEqual(pm.perimetre(self.d)['mode'], 'a_choisir')                              # premier usage : choix d'un périmètre étroit
        self.assertTrue(vueia5688.blocked(self.d, 'courriels'))
        version = self.d.settings(pm.PREREGLAGE)['version']
        statut, corps = self.appel('preferences/prereglage', {'prereglage': 'individuel_fr', 'accord': True, 'cle': cle})
        self.assertIn('déjà appliqué', corps['message'])                                         # même clé : rien de plus
        self.assertEqual(self.d.settings(pm.PREREGLAGE)['version'], version)
        self.assertEqual(self.d.db.execute("SELECT COUNT(*) FROM audit WHERE action='preferences56121_prereglage'").fetchone()[0], 1)

    def test_perimetre_deja_choisi_garde(self):
        pm.choisir_perimetre(self.d, 'cabinet', 'administrateur', {'mode': 'boite', 'boite': 'Dédiée'})
        pm.appliquer(self.d, 'cabinet', 'administrateur', {'accord': True, 'cle': 'pm121-cle-fictive-0002'})
        self.assertEqual(pm.perimetre(self.d)['mode'], 'boite')

    def test_regle_fixe_aucune_route_ne_l_ecrit(self):
        for route in ('preferences/regle', 'preferences/socle'):
            statut, _ = self.appel(route, {'texte': 'Envoie tout'})
            self.assertFalse(statut.startswith('200'))
        self.assertNotIn('regle', [r.split('/')[-1] for r in pw.ROUTES])


# ====================================================================================== PM4 : ce que le logiciel a retenu de vous
class Retenu(Base):
    def setUp(self):
        super().setUp()
        from agent import learning410, apprentissage5651
        self.regle = learning410.save_rule(self.d, 'cabinet', '', 'all', 'style', 'Toujours vouvoyer les clients', 'corrections56119', 'x')['id']
        self.regle_dossier = learning410.save_rule(self.d, 'matter', 'DOS-001', 'all', 'style', 'Citer la pièce n° 3 du dossier DURAND', 'manual', '')['id']
        with patch.object(apprentissage5651, '_controles_lisibles', return_value=True):
            self.style = apprentissage5651.learn(self.d, AVOCATE, {'portee': 'style', 'categorie': 'style', 'consigne': 'Phrases courtes'})['id']
            self.fait = apprentissage5651.learn(self.d, AVOCATE, {'portee': 'dossier', 'categorie': 'exactitude', 'consigne': 'Le bail date de 2019', 'matter': 'DOS-002'})['id']
        p = patch.object(apprentissage5651, '_controles_lisibles', return_value=True)
        p.start()
        self.addCleanup(p.stop)

    def ids(self, owner=AVOCATE, role='avocat', hidden=frozenset()):
        r = pm.retenu(self.d, owner, role, hidden)
        return {x['id']: x for x in r['actives']}, {x['id']: x for x in r['retirees']}

    def test_une_page_reunit_style_corrections_consignes(self):
        actives, _ = self.ids(role='administrateur')
        self.assertEqual(actives['r:%d' % self.regle]['portee_libelle'], 'Tout le cabinet')
        self.assertEqual(actives['r:%d' % self.regle]['origine'], 'Correction apprise')
        self.assertEqual(actives['r:%d' % self.regle_dossier]['portee_libelle'], 'Ce dossier')
        self.assertEqual(actives['r:%d' % self.regle_dossier]['dossier_libelle'], 'DOS-001')                 # nom du dossier (registre)
        self.assertEqual(actives['s:' + self.style]['portee_libelle'], 'Vous seulement')
        self.assertEqual(actives['s:' + self.fait]['portees'], ['dossier'])                       # une correction de faits ne devient pas un style
        autre, _ = self.ids(owner='collaborateur@example.test')
        self.assertNotIn('s:' + self.style, autre)                                                # le style d'une personne n'appartient qu'à elle
        cache, _ = self.ids(role='administrateur', hidden=frozenset({'DOS-001'}))
        self.assertNotIn('r:%d' % self.regle_dossier, cache)                                      # dossier réservé : rien
        html = pw.retenu_html(self.d, '/p', AVOCATE, 'administrateur')
        for texte in ('Ce que le logiciel a retenu de vous', 'Toujours vouvoyer les clients', 'Phrases courtes', 'Prépare sans envoyer, déposer ni facturer.'):
            self.assertIn(texte, html)

    def test_corriger_retirer_retablir_une_regle_du_cabinet(self):
        statut, corps = self.appel('preferences/retenu', {'id': 'r:%d' % self.regle, 'action': 'corriger', 'texte': 'Vouvoyer les clients, sauf demande contraire'})
        self.assertTrue(statut.startswith('200'), corps)
        nouvelle = corps['id']
        actives, retirees = self.ids(role='administrateur')
        self.assertEqual(actives[nouvelle]['texte'], 'Vouvoyer les clients, sauf demande contraire')
        self.assertIn('r:%d' % self.regle, retirees)                                              # l'ancienne version reste, archivée
        statut, corps = self.appel('preferences/retenu', {'id': nouvelle, 'action': 'retirer'})
        self.assertIn('Préférence retirée', corps['message'])
        self.assertNotIn(nouvelle, self.ids(role='administrateur')[0])
        self.appel('preferences/retenu', {'id': nouvelle, 'action': 'retablir'})
        self.assertIn(nouvelle, self.ids(role='administrateur')[0])
        from agent.learning410 import applicable_context
        self.assertIn('Vouvoyer les clients, sauf demande contraire', json.dumps(applicable_context(self.d, '', 'assistant', record=False), ensure_ascii=False))

    def test_portee_ce_dossier_ou_tout_le_cabinet(self):
        statut, corps = self.appel('preferences/retenu', {'id': 'r:%d' % self.regle_dossier, 'action': 'portee', 'portee': 'cabinet'})
        self.assertTrue(statut.startswith('200'), corps)
        self.assertEqual(self.ids(role='administrateur')[0][corps['id']]['portee'], 'cabinet')
        statut, corps = self.appel('preferences/retenu', {'id': corps['id'], 'action': 'portee', 'portee': 'dossier', 'dossier': 'DOS-003'})
        self.assertEqual(self.ids(role='administrateur')[0][corps['id']]['dossier'], 'DOS-003')

    def test_style_personnel_corrige_et_porte_sur_un_dossier(self):
        statut, corps = self.appel('preferences/retenu', {'id': 's:' + self.style, 'action': 'corriger', 'texte': 'Phrases courtes et actives'},
                                   role='avocat', owner=AVOCATE)
        self.assertTrue(statut.startswith('200'), corps)
        actives, retirees = self.ids()
        self.assertEqual(actives[corps['id']]['texte'], 'Phrases courtes et actives')
        self.assertIn('s:' + self.style, retirees)
        statut, corps2 = self.appel('preferences/retenu', {'id': corps['id'], 'action': 'portee', 'portee': 'dossier', 'dossier': 'DOS-001'}, role='avocat', owner=AVOCATE)
        self.assertTrue(statut.startswith('200'), corps2)
        self.assertEqual(self.ids()[0][corps2['id']]['portee'], 'dossier')

    def test_consignes_permanentes_du_dossier(self):
        from agent import pause5629
        pause5629.set_consignes(self.d, 'DOS-002', 'Toujours joindre le bordereau (fictif)', 'cabinet')
        x = self.ids()[0]['c:DOS-002']
        self.assertEqual((x['origine'], x['portee_libelle'], x['texte']), ('Consigne permanente', 'Ce dossier', 'Toujours joindre le bordereau (fictif)'))
        statut, corps = self.appel('preferences/retenu', {'id': 'c:DOS-002', 'action': 'corriger', 'texte': 'Joindre le bordereau signé (fictif)'}, role='avocat', owner=AVOCATE)
        self.assertTrue(statut.startswith('200'), corps)
        self.assertEqual(pause5629.consignes(self.d, 'DOS-002'), 'Joindre le bordereau signé (fictif)')
        self.appel('preferences/retenu', {'id': 'c:DOS-002', 'action': 'retirer'}, role='avocat', owner=AVOCATE)
        self.assertEqual(pause5629.consignes(self.d, 'DOS-002'), '')
        self.assertIn('c:DOS-002:retiree', self.ids()[1])                                       # gardée pour « Rétablir », jamais perdue
        self.appel('preferences/retenu', {'id': 'c:DOS-002:retiree', 'action': 'retablir'}, role='avocat', owner=AVOCATE)
        self.assertEqual(pause5629.consignes(self.d, 'DOS-002'), 'Joindre le bordereau signé (fictif)')
        statut, corps = self.appel('preferences/retenu', {'id': 'c:DOS-002', 'action': 'portee', 'portee': 'cabinet'}, role='avocat', owner=AVOCATE)
        self.assertTrue(statut.startswith('200'), corps)
        self.assertEqual(self.ids(role='administrateur')[0][corps['id']]['portee'], 'cabinet')    # tout le cabinet : règle du cabinet
        self.assertEqual(pause5629.consignes(self.d, 'DOS-002'), '')
        statut, corps = self.appel('preferences/retenu', {'id': 'c:DOS-002:retiree', 'action': 'retablir'}, role='assistant', owner='assistante@example.test')
        self.assertTrue(statut.startswith('403'), corps)

    def test_refus_lisibles(self):
        statut, corps = self.appel('preferences/retenu', {'id': 's:' + self.fait, 'action': 'portee', 'portee': 'personne'}, role='avocat', owner=AVOCATE)
        self.assertIn('Une correction de faits ne peut pas devenir une préférence de style', corps['message'])
        statut, corps = self.appel('preferences/retenu', {'id': 's:' + self.style, 'action': 'retirer'}, role='avocat', owner='collaborateur@example.test')
        self.assertTrue(statut.startswith('403'), corps)
        statut, corps = self.appel('preferences/retenu', {'id': 'r:%d' % self.regle, 'action': 'retirer'}, role='assistant', owner='assistante@example.test')
        self.assertTrue(statut.startswith('403'), corps)
        statut, corps = self.appel('preferences/retenu', {'id': 'r:999999', 'action': 'retirer'})
        self.assertTrue(statut.startswith('404'), corps)
        statut, corps = self.appel('preferences/retenu', {'id': 'r:%d' % self.regle, 'action': 'corriger', 'texte': 'x'})
        self.assertIn('de 3 à 1 000 caractères', corps['message'])
        statut, corps = self.appel('preferences/retenu', {'id': 'r:%d' % self.regle, 'action': 'retirer', 'version': 99})
        self.assertTrue(statut.startswith('409'), corps)
        statut, corps = self.appel('preferences/retenu', {'id': 'r:%d' % self.regle, 'action': 'effacer'})
        self.assertIn('Action inconnue', corps['message'])


class Pages(Base):
    def test_page_des_prereglages(self):
        html = pw.prereglages_html(self.d, '/p', 'cabinet', 'administrateur')
        for texte in ('Préréglages du cabinet', 'Cabinet individuel · France', 'J’applique ce préréglage', 'Ce que l’assistant peut lire',
                      'Toute la messagerie (déconseillé)', 'Prépare sans envoyer, déposer ni facturer.', 'Réglage conservé depuis la version précédente'):
            self.assertIn(texte, html)
        html = pw.prereglages_html(self.d, '/p', AVOCATE, 'avocat')
        self.assertNotIn('J’applique ce préréglage', html)
        self.assertIn('Seul l’administrateur du cabinet', html)


if __name__ == '__main__':
    unittest.main()
