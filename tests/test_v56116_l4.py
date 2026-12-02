"""5.6.116, lot L4 (cahier § 2, P1 à P3) : projets Open WebUI tenus d'après les dossiers du cabinet (``agent/projets_owui56116.py``).

Services réels (``dossiers5697.lister``, droits ``membres5650``, ``openwebui_liens56113.balayer`` et ``job``, routes ``web440.api``) ; Open
WebUI est un faux en mémoire (celui de ``test_v56113_liens``, complété des routes de projets relevées dans le code public d'Open WebUI :
``GET /api/v1/folders/{id}`` avec ``data``, ``POST /api/v1/folders/{id}/update`` avec fusion de ``data`` clé par clé). Aucun réseau.
Données fictives (DURAND, MARTIN, ZORVAL, KERVILAC, DOS-001, DOS-002, DOS-003, example.test).
"""
from datetime import date
import json
import re
import socket
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

from agent import conversations56112 as CV, membres5650, openwebui_liens56113 as L, projets_owui56116 as P
from agent.common import private_json
from agent.openwebui_reglage56112 import ErreurOpenWebUI
import dates_relatives as dr
import test_v56113_liens as T

DURAND, MARTIN, OWUI = T.DURAND, T.MARTIN, T.OWUI
CLE_DURAND = 'cle-fictive-durand-0123456789'
DOS3 = {'id': 'DOS-003', 'client_name': 'KERVILAC', 'path': '/Dossiers/KERVILAC', 'references': ['DOS-003'], 'aliases': ['KERVILAC'], 'correspondents': []}


def setUpModule():
    T.setUpModule()


def tearDownModule():
    T.tearDownModule()


class FauxProjets(T.FauxOpenWebUI):
    """Faux Open WebUI des liens, avec les projets : lecture d'un dossier (``data``), mise à jour (nom, ``data`` fusionné), suppression
    jamais attendue (comptée), version sans projets (``sans_data``) et panne (``panne``)."""
    sans_data = False
    panne = False

    def dossier(self, qui, nom, data=None):
        ident = super().dossier(qui, nom)
        if data is not None:
            self.dossiers[ident]['data'] = data
        return ident

    def __call__(self, methode, chemin, corps, cle):
        if self.panne:
            raise ErreurOpenWebUI('openwebui_injoignable')
        qui = T.CLES.get(cle)
        p = urlsplit(chemin)
        m = re.fullmatch(r'/api/v1/folders/([^/]+)(/update)?', p.path)
        if qui and m:
            self.appels.append((methode, chemin, corps, cle))
            d = self.dossiers.get(m.group(1))
            if methode == 'DELETE':
                raise AssertionError('suppression d’un projet')
            if not d or d['user'] != qui:
                return 404, {'detail': 'Not found'}
            if not m.group(2):
                vue = {k: v for k, v in d.items() if k != 'user'}
                if self.sans_data:
                    vue.pop('data', None)
                else:
                    vue.setdefault('data', None)
                return 200, json.loads(json.dumps(vue))
            if self.sans_data:
                return 422, {'detail': 'extra fields not permitted'}
            if 'name' in corps:
                if any(x['user'] == qui and x['name'].lower() == corps['name'].lower() and x['id'] != d['id'] for x in self.dossiers.values()):
                    return 400, {'detail': 'Folder already exists'}
                d['name'] = corps['name']
            if corps.get('data') is not None:
                d['data'] = dict(d.get('data') or {}, **corps['data'])   # fusion clé par clé (Open WebUI)
            return 200, {k: v for k, v in d.items() if k != 'user'}
        out = super().__call__(methode, chemin, corps, cle)
        if p.path == '/api/v1/folders/' and methode == 'GET' and isinstance(out[1], list):   # la liste ne porte pas ``data`` (Open WebUI)
            return out[0], [{k: v for k, v in x.items() if k not in ('data', 'user')} for x in out[1]]
        return out

    def projets(self, qui=DURAND[0]):
        return {d['name']: d for d in self.dossiers.values() if d['user'] == qui}

    def ecritures(self):
        return [a for a in self.appels if a[0] != 'GET']


class Base(T.Base):
    def setUp(self):
        super().setUp()
        self.o = FauxProjets()
        p = patch.object(T.R.Client, 'TRANSPORT', self.o)
        p.start()
        self.addCleanup(p.stop)
        private_json(self.f.matter_file, self.f.matters + [T.DOS2, DOS3])
        from agent import gestion5697
        gestion5697.schema(self.d)
        self.d.db.execute("INSERT INTO dossiers_etat5697(matter, etat, version, updated) VALUES('DOS-003', 'archive', 2, 'x')")   # clôturé
        self.d.db.commit()

    def passage(self, qui=DURAND):
        return P.synchroniser(self.d, qui[0])

    def prompt(self, nom, qui=DURAND[0]):
        return ((self.o.projets(qui)[nom].get('data') or {}).get('system_prompt') or '')

    def renommer_client(self, mid, client):
        reg = json.loads(self.f.matter_file.read_text(encoding='utf-8'))
        for m in reg:
            if m['id'] == mid:
                m['client_name'] = client
        private_json(self.f.matter_file, reg)


class Creation(Base):
    def test_tous_les_dossiers_en_cours_crees_avec_la_cle_de_la_personne(self):
        out = self.passage()
        self.assertEqual((out['etat'], out['crees']), ('fait', 2), out)
        self.assertEqual(set(self.o.projets()), {'DOS-001 - Client DEMO', 'DOS-002 - ZORVAL'})
        self.assertTrue(all(a[3] == CLE_DURAND for a in self.o.appels))            # jamais la clé d'administrateur
        self.assertEqual(L.dossier_owui(self.d, None, DURAND[0], OWUI, 'DOS-002', 'x'), self.o.projets()['DOS-002 - ZORVAL']['id'])   # même table

    def test_dossier_cloture_ou_archive_ignore(self):
        self.passage()
        self.assertNotIn('DOS-003 - KERVILAC', self.o.projets())
        self.assertFalse([a for a in self.o.appels if a[2] and 'KERVILAC' in json.dumps(a[2], ensure_ascii=False)])

    def test_idempotence_sans_doublon_ni_ecriture_inutile(self):
        self.passage()
        n = len(self.o.dossiers)
        self.o.appels.clear()
        out = self.passage()
        self.assertEqual((out['crees'], out['instructions'], out['inchanges']), (0, 0, 2))
        self.assertEqual(self.o.ecritures(), [])                                    # rien ne change : aucune écriture
        self.assertEqual(len(self.o.dossiers), n)
        self.d.setting(P.SUIVI + P._h(DURAND[0]), {})                                # suivi perdu : relu, toujours rien à écrire
        self.o.appels.clear()
        self.assertEqual(self.passage()['instructions'], 0)
        self.assertEqual(self.o.ecritures(), [])

    def test_projet_de_meme_nom_cree_a_la_main_repris(self):
        deja = self.o.dossier(DURAND[0], 'DOS-001 - Client DEMO', {'system_prompt': 'Réponds en français.'})
        self.passage()
        self.assertEqual([d['id'] for d in self.o.dossiers.values() if d['name'] == 'DOS-001 - Client DEMO'], [deja])
        self.assertTrue(self.prompt('DOS-001 - Client DEMO').startswith('Réponds en français.\n\n' + P.DEBUT))

    def test_aucune_suppression_meme_projet_supprime_a_la_main_non_recree(self):
        self.passage()
        fid = self.o.projets()['DOS-002 - ZORVAL']['id']
        del self.o.dossiers[fid]                                                     # supprimé par la personne dans Open WebUI
        out = self.passage()
        self.assertEqual(out['ecartes'], 1)
        self.assertNotIn('DOS-002 - ZORVAL', self.o.projets())
        self.assertEqual(self.passage()['crees'], 0)                                 # son choix est respecté
        self.assertFalse([a for a in self.o.appels if a[0] == 'DELETE'])
        self.assertIn('DOS-001 - Client DEMO', self.o.projets())                    # les autres restent


class Instructions(Base):
    def test_contenu_utile_sans_secret(self):
        from agent import dossiers5697, echeances450
        dossiers5697.ensure_schema(self.d)
        for i, (nom, role) in enumerate((('KERVILAC SARL', 'adverse'), ('Tribunal judiciaire de Rennes', 'juridiction'))):
            self.d.db.execute('INSERT INTO dossier_parties5697(id,dossier_id,nom,nom_norm,role,cree_le) VALUES(?,?,?,?,?,?)',
                              ('partie-%d' % i, 'DOS-001', nom, nom.lower(), role, 'x'))
        echeances450.ensure_schema(self.d)
        jour = dr.jour(20).isoformat()
        for ident, statut, due in (('ech-1', 'confirmee', jour), ('ech-2', 'a_confirmer', jour), ('ech-3', 'confirmee', '2000-01-01')):
            self.d.db.execute('INSERT INTO deadlines450(id,matter,rule_id,start_event,start_date,due,status,origin,created,updated) '
                              'VALUES(?,?,?,?,?,?,?,?,?,?)', (ident, 'DOS-001', 'regle-fictive', 'signification', '2026-01-01', due, statut, 'auto', 'x', 'x'))
        self.d.db.commit()
        self.passage()
        texte = self.prompt('DOS-001 - Client DEMO')
        self.assertTrue(texte.startswith(P.DEBUT) and texte.endswith(P.FIN), texte)
        for attendu in ('Référence : DOS-001', 'Client : Client DEMO', 'Partie adverse : KERVILAC SARL', 'Juridiction : Tribunal judiciaire de Rennes',
                        date.fromisoformat(jour).strftime('%d/%m/%Y'),
                        'Pour les pièces, l’agenda et les courriels de ce dossier, utilisez l’outil AxiorHub avec ce dossier (référence DOS-001).'):
            self.assertIn(attendu, texte)
        self.assertEqual(texte.count(date.fromisoformat(jour).strftime('%d/%m/%Y')), 1)   # l'échéance à confirmer n'est pas donnée
        self.assertNotIn('01/01/2000', texte)
        for interdit in ('cle-fictive', 'client@example.test', '/Dossiers/', 'mot de passe'):
            self.assertNotIn(interdit, texte)
        self.assertFalse([a for a in self.o.appels if a[2] and 'files' in json.dumps(a[2])])   # aucune connaissance (P4 exclu)

    def test_partie_delimitee_texte_manuel_conserve(self):
        self.passage()
        fid = self.o.projets()['DOS-001 - Client DEMO']['id']
        avant = 'Ton : sobre.\n'
        apres = '\nCitez la jurisprudence avec sa date.'
        actuel = self.o.dossiers[fid]['data']['system_prompt']
        self.o.dossiers[fid]['data'] = {'system_prompt': avant + actuel.replace('Client DEMO', 'ANCIEN') + apres, 'files': [{'id': 'f-fictif'}]}
        self.d.setting(P.SUIVI + P._h(DURAND[0]), {})
        self.passage()
        texte = self.o.dossiers[fid]['data']['system_prompt']
        self.assertEqual(texte, avant + actuel + apres)                              # seule la partie d'AxiorHub est récrite
        self.assertEqual(self.o.dossiers[fid]['data']['files'], [{'id': 'f-fictif'}])   # connaissances de la personne intactes

    def test_repere_incomplet_rien_n_est_ecrit(self):
        fid = self.o.dossier(DURAND[0], 'DOS-001 - Client DEMO', {'system_prompt': 'Note.\n' + P.DEBUT + '\nancien texte'})
        out = self.passage()
        self.assertEqual(out['alteres'], 1)
        self.assertEqual(self.o.dossiers[fid]['data']['system_prompt'], 'Note.\n' + P.DEBUT + '\nancien texte')
        self.assertEqual(P.etat(self.d, DURAND[0])['erreur'], 'bloc_altere')
        self.assertIsNone(P.remplacer_bloc('x ' + P.FIN, P.DEBUT + P.FIN))

    def test_mise_a_jour_quand_le_dossier_change_et_renommage_prudent(self):
        self.passage()
        fid1 = self.o.projets()['DOS-001 - Client DEMO']['id']
        fid2 = self.o.projets()['DOS-002 - ZORVAL']['id']
        self.o.dossiers[fid2]['name'] = 'ZORVAL (mon nom)'                           # renommé par la personne : gardé
        self.renommer_client('DOS-001', 'MARTIN')
        self.renommer_client('DOS-002', 'ZORVAL SAS')
        self.o.appels.clear()
        out = self.passage()
        self.assertEqual((out['renommes'], out['instructions']), (1, 2), out)
        self.assertEqual(self.o.dossiers[fid1]['name'], 'DOS-001 - MARTIN')
        self.assertIn('Client : MARTIN', self.o.dossiers[fid1]['data']['system_prompt'])
        self.assertEqual(self.o.dossiers[fid2]['name'], 'ZORVAL (mon nom)')
        self.assertIn('Client : ZORVAL SAS', self.o.dossiers[fid2]['data']['system_prompt'])
        self.assertEqual(len(self.o.dossiers), 2)

    def test_version_sans_projets_notee_sans_blocage(self):
        self.o.sans_data = True
        out = self.passage()
        self.assertEqual((out['etat'], out['erreur'], out['crees']), ('fait', 'sans_projets', 2))
        self.assertIn('ne gère pas les instructions', P.carte_html(self.d, DURAND[0]))


class Pannes(Base):
    def test_open_webui_injoignable_note_jamais_bloquant(self):
        self.o.panne = True
        out = self.passage()
        self.assertEqual((out['etat'], out['erreur']), ('erreur', 'openwebui_injoignable'))
        self.assertIn('Open WebUI ne répond pas', P.alerte_html(self.d, DURAND[0]))
        self.assertIn('Open WebUI ne répond pas', P.carte_html(self.d, DURAND[0]))
        r = L.job(self.d, {'compte': DURAND[0]})                                     # le balayage n'est jamais empêché
        self.assertEqual(r['projets']['erreur'], 'openwebui_injoignable')
        self.o.panne = False
        self.assertEqual(self.passage()['crees'], 2)
        self.assertEqual(P.alerte_html(self.d, DURAND[0]), '')

    def test_cle_refusee_et_droits(self):
        CV._chemin_cle(self.d, DURAND[0]).write_bytes(b'')                          # clé illisible : rien n'est tenté
        self.assertEqual(self.passage()['etat'], 'sans_cle')
        self.assertEqual(self.o.appels, [])
        with patch.object(FauxProjets, '__call__', lambda s, *a: (403, {'detail': 'Forbidden'})):
            T.write(CV._chemin_cle(self.d, DURAND[0]), CLE_DURAND, limit=512)
            self.assertEqual(self.passage()['erreur'], 'droits_openwebui')

    def test_reglage_administrateur_coupe_tout(self):
        P._TICK['t'] = 0.0
        self.d.setting(P.REGLAGE, {'actif': False})
        self.assertEqual(self.passage()['etat'], 'inactif')
        self.assertEqual(self.o.appels, [])
        self.assertEqual(P.tick(self.d, 10_000_000.0), [])


class Droits(Base):
    def test_chaque_personne_ne_voit_que_ses_dossiers(self):
        membres5650.set_reserve(self.state, 'DOS-002', [MARTIN[0]])
        self.addCleanup(membres5650.set_reserve, self.state, 'DOS-002', [])
        self.passage(DURAND)
        self.passage(MARTIN)
        self.assertEqual(set(self.o.projets(DURAND[0])), {'DOS-001 - Client DEMO'})
        self.assertEqual(set(self.o.projets(MARTIN[0])), {'DOS-001 - Client DEMO', 'DOS-002 - ZORVAL'})
        self.assertFalse([a for a in self.o.appels if a[3] == CLE_DURAND and a[2] and 'ZORVAL' in json.dumps(a[2])])

    def test_acces_retire_mention_neutre_projet_garde(self):
        self.passage()
        fid = self.o.projets()['DOS-002 - ZORVAL']['id']
        self.o.dossiers[fid]['data']['system_prompt'] = 'Mes notes.\n\n' + self.o.dossiers[fid]['data']['system_prompt']
        membres5650.set_reserve(self.state, 'DOS-002', [MARTIN[0]])
        self.addCleanup(membres5650.set_reserve, self.state, 'DOS-002', [])
        out = self.passage()
        self.assertEqual(out['retires'], 1)
        self.assertEqual(self.o.dossiers[fid]['data']['system_prompt'], 'Mes notes.\n\n' + P.BLOC_RETIRE)
        self.assertIn(fid, self.o.dossiers)                                          # jamais supprimé
        self.o.appels.clear()
        self.assertEqual(self.passage()['retires'], 0)
        self.assertEqual(self.o.ecritures(), [])


class Deplacement(Base):
    def test_conversation_deplacee_d_un_projet_a_l_autre_suit(self):
        self.passage()
        p1, p2 = self.o.projets()['DOS-001 - Client DEMO']['id'], self.o.projets()['DOS-002 - ZORVAL']['id']
        chat = self.o.conversation(DURAND[0], 'Sans référence', dossier=p1)
        L.job(self.d, {'compte': DURAND[0]})
        self.assertEqual(self.ligne(chat)['matter'], 'DOS-001')
        self.assertEqual(self.o(*('POST', '/api/v1/chats/%s/folder' % chat, {'folder_id': p2}, CLE_DURAND))[0], 200)   # déplacée dans Open WebUI
        r = L.job(self.d, {'compte': DURAND[0]})
        self.assertEqual((self.ligne(chat)['matter'], self.ligne(chat)['etat']), ('DOS-002', 'confirme'), r)
        general = L.dossier_owui(self.d, T.R.Client(OWUI, CLE_DURAND), DURAND[0], OWUI, '', L.GENERAL)
        self.o(*('POST', '/api/v1/chats/%s/folder' % chat, {'folder_id': general}, CLE_DURAND))
        self.assertEqual(L.job(self.d, {'compte': DURAND[0]})['deplacees'], 1)
        self.assertEqual((self.ligne(chat)['matter'], self.ligne(chat)['etat']), ('', 'non_classe'))

    def test_conversation_principale_et_rattachement_manuel_suivent(self):
        self.passage()
        out = CV.ouvrir(self.d, DURAND[0], self.f.matters[0])
        chat = out['url'].rsplit('/', 1)[1]
        p2 = self.o.projets()['DOS-002 - ZORVAL']['id']
        self.o('POST', '/api/v1/chats/%s/folder' % chat, {'folder_id': p2}, CLE_DURAND)
        L.job(self.d, {'compte': DURAND[0]})
        L.job(self.d, {'compte': DURAND[0]})                                         # le balayage suivant ne la ramène pas
        self.assertEqual(self.ligne(chat)['matter'], 'DOS-002')
        self.assertEqual([r['chat_id'] for r in L.conversations_du_dossier(self.d, DURAND[0], OWUI, 'DOS-001')], [])
        manuel = self.o.conversation(DURAND[0], 'Note fictive')
        L.balayer(self.d, DURAND[0])
        self.assertEqual(self.api('rattacher', {'chat_id': manuel, 'dossier': 'DOS-001'})['code'], '200')
        self.o('POST', '/api/v1/chats/%s/folder' % manuel, {'folder_id': p2}, CLE_DURAND)
        L.balayer(self.d, DURAND[0])
        self.assertEqual(self.ligne(manuel)['matter'], 'DOS-002')


class Interface(Base):
    def test_reglage_administrateur_route_et_carte(self):
        html = P.carte_html(self.d, DURAND[0], admin=True)
        self.assertIn('Créer un projet Open WebUI pour chaque dossier en cours', html)
        self.assertIn('data-api="m56112/conversations/projets"', html)
        self.assertIn(' checked', html)                                              # activé par défaut
        self.assertNotIn('data-api', P.carte_html(self.d, DURAND[0], admin=False))
        self.assertNotIn(' style=', html)
        self.assertIn('projets', CV.ADMIN)
        self.assertEqual(P.enregistrer(self.d, ('admin@example.test', 'administrateur'), {'actif': ''})['noreload'], True)
        self.assertFalse(P.reglage(self.d)['actif'])
        self.assertIn('coupés par l’administrateur', P.carte_html(self.d, DURAND[0]))
        P.enregistrer(self.d, ('admin@example.test', 'administrateur'), {'actif': 'on'})
        self.assertTrue(P.reglage(self.d)['actif'])
        from agent import standalone_auth
        self.assertTrue(standalone_auth.allowed('administrateur', 'POST', '/api440/m56112/conversations/projets'))
        self.assertFalse(standalone_auth.allowed('avocat', 'POST', '/api440/m56112/conversations/projets'))

    def test_tick_met_le_balayage_en_file_pour_les_personnes_avec_cle(self):
        P._TICK['t'] = 0.0
        lances = P.tick(self.d, 20_000_000.0)
        self.assertEqual(sorted(lances), sorted([DURAND[0], MARTIN[0]]))
        self.assertEqual(P.tick(self.d, 20_000_010.0), [])                          # sonde au plus toutes les minutes
        self.assertEqual(P.tick(self.d, 20_000_100.0), [])                          # déjà planifié (période)

    def test_traductions_presentes(self):
        from agent import ecrans5632 as E
        html = P.carte_html(self.d, DURAND[0], admin=True)
        self.passage()                                                               # état après un passage (date, nombres)
        html += P.carte_html(self.d, DURAND[0], admin=True)
        self.o.panne = True
        self.passage()
        html += P.alerte_html(self.d, DURAND[0])
        textes = [t for t in re.findall(r'>([^<>]*[A-Za-zÀ-ÿ][^<>]*)<', html) if t.strip()]
        for langue in ('en', 'de', 'es'):
            table = E.dictionary(langue)
            manquants = [t for t in textes + list(P.MESSAGES.values()) if E.phrase(t, table) is None]
            self.assertEqual(manquants, [], langue)


if __name__ == '__main__':
    unittest.main()
