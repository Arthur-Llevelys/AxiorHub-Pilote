"""5.6.119 (lot B, B2) : export des traces au format OpenTelemetry (OTLP/JSON en lignes JSON), échanges compris.

Comportement vérifié : format valide (une ``ExportTraceServiceRequest`` par ligne, identifiants hexadécimaux, horodatages en chaînes),
échanges en spans enfants (de l'appel au modèle, sinon du travail), attributs interdits absents (texte, en-tête, cookie, adresse à jeton,
nom en clair), pseudonymisation stable du dossier (empreinte salée propre à l'installation), période bornée, écran « Exporter les traces »,
collecteur : désactivé par défaut, refusé en mode local strict (aucune tentative), inscrit au registre des prestataires.

Données fictives (DURAND, DOS-001, example.test) ; aucun réseau (toute connexion fait échouer).
"""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import socket
import tempfile
import unittest
from unittest.mock import patch

from agent import echanges56118 as E
from agent import traces5694 as T
from agent import traces_web5694 as W
from agent.common import Stop, load_config, private_json
from agent.desk import Desk

APPEL = 'a' * 32
JOUR = datetime.now(timezone.utc).date()


def ns(dt):
    return int(dt.timestamp() * 1_000_000_000)


class Base(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.base = Path(t.name)
        self.desk = self.nouveau_desk(self.base / 'a')
        r = patch.object(socket.socket, 'connect', side_effect=AssertionError('connexion réseau tentée'))
        r.start()
        self.addCleanup(r.stop)
        T.oublier_cache()
        self.addCleanup(T.oublier_cache)

    def nouveau_desk(self, dossier):
        (dossier / 'state').mkdir(parents=True)
        private_json(dossier / 'matters.json', [{'id': 'DOS-001', 'client_name': 'DURAND', 'path': '/Dossiers/DURAND', 'references': ['DOS-001'],
                                                 'aliases': ['DURAND'], 'correspondents': []}])
        private_json(dossier / 'config.json', {'mode': 'drafts', 'state_dir': str(dossier / 'state'), 'matters_file': str(dossier / 'matters.json'),
                                               'nextcloud': {'roots': ['/Dossiers']}, 'documents': {}, 'ollama': {'model': 'test-local'},
                                               'mail': {'host': 'mail.example.test', 'username': 'cabinet@example.test', 'own_addresses': ['cabinet@example.test'],
                                                        'inbox': 'INBOX', 'sent': 'Sent', 'drafts': 'Drafts', 'from_address': 'cabinet@example.test'}})
        d = Desk(load_config(str(dossier / 'config.json')))
        self.addCleanup(lambda: d.db.close())
        return d

    def semer(self, desk=None, quand=None):
        d = desk or self.desk
        T.schema(d)
        quand = quand or datetime.now(timezone.utc) - timedelta(hours=1)
        racine, modele, trace = '1' * 16, '2' * 16, 'f' * 32
        emp = T.empreinte_dossier(d, 'DOS-001')
        lignes = [
            (racine, trace, '', 'travail prepare_reply', 'travail', ns(quand), ns(quand) + 5_000_000_000, 1, '',
             json.dumps({'axiorhub.travail.type': 'prepare_reply', 'axiorhub.travail.id': 42, 'axiorhub.dossier.empreinte': emp,
                         'axiorhub.question': 'Rédige pour DURAND (DOS-001)', 'http.request.header.authorization': 'Bearer abc',
                         'http.request.header.cookie': 'session=xyz', 'url.full': 'https://api.example.test/v1?token=abc'}), '[]'),
            (modele, trace, racine, 'modele mail_drafting', 'modele', ns(quand) + 1_000_000_000, ns(quand) + 3_000_000_000, 1, '',
             json.dumps({'gen_ai.request.model': 'banc-local', 'axiorhub.appel.id': APPEL, 'gen_ai.usage.input_tokens': 120}), '[]'),
            ('3' * 16, 'e' * 32, '', 'travail ancien', 'travail', ns(quand - timedelta(days=40)), ns(quand - timedelta(days=40)) + 1, 1, '', '{}', '[]'),
        ]
        d.db.executemany('INSERT INTO traces5694_spans(%s) VALUES(?,?,?,?,?,?,?,?,?,?,?)' % T.CHAMPS, lignes)
        E.schema(d)
        iso = lambda dt: dt.isoformat(timespec='seconds')
        d.db.executemany('INSERT INTO echanges56118(id,appel,mission,travail,genre,service,hote,modele,local,categories,etat,autorise_le,commence_le,fin_le) '
                         'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)', [
                             ('e1' + '0' * 30, APPEL, 'm1', '42', 'modele', 'fournisseur_ia', 'api.example.test/v1/chat?token=abc', 'banc-local', 0,
                              json.dumps(['texte_demande', 'contenu_dossier']), 'confirme', iso(quand + timedelta(seconds=1)), iso(quand + timedelta(seconds=1)),
                              iso(quand + timedelta(seconds=3))),
                             ('e2' + '0' * 30, '', 'm1', '42', 'registre', 'registres', 'registre.example.test', '', 0, '[]', 'refuse',
                              iso(quand + timedelta(seconds=4)), '', iso(quand + timedelta(seconds=4))),
                             ('e3' + '0' * 30, '', 'm2', '', 'recherche_web', 'recherche', 'search.example.test', '', 0, '[]', 'confirme',
                              iso(quand + timedelta(seconds=6)), iso(quand + timedelta(seconds=6)), iso(quand + timedelta(seconds=7)))])
        d.db.commit()
        return emp

    def exporter(self, **k):
        with patch.object(E, '_couts', return_value={APPEL: (40000, 'USD', False)}):
            return T.exporter(self.desk, (JOUR - timedelta(days=1)).isoformat(), JOUR.isoformat(), **k)

    @staticmethod
    def spans(contenu):
        out = []
        for ligne in contenu.splitlines():
            req = json.loads(ligne)
            for rs in req['resourceSpans']:
                for ss in rs['scopeSpans']:
                    out += ss['spans']
        return out


class Format(Base):
    def test_lignes_json_otlp_valides(self):
        self.semer()
        nom, contenu, n = self.exporter()
        self.assertTrue(nom.endswith('.otlp.jsonl'))
        self.assertTrue(contenu.endswith('\n'))
        lignes = contenu.splitlines()
        self.assertEqual(len(lignes), 2)                           # deux traces : le travail (échanges compris), l'échange sans travail
        for ligne in lignes:
            req = json.loads(ligne)
            res = req['resourceSpans'][0]['resource']['attributes']
            self.assertIn({'key': 'service.name', 'value': {'stringValue': 'axiorhub'}}, res)
            spans = req['resourceSpans'][0]['scopeSpans'][0]['spans']
            self.assertEqual(len({s['traceId'] for s in spans}), 1)
            for s in spans:
                self.assertRegex(s['traceId'], r'^[0-9a-f]{32}$')
                self.assertRegex(s['spanId'], r'^[0-9a-f]{16}$')
                self.assertRegex(s['startTimeUnixNano'], r'^\d+$')
                self.assertLessEqual(int(s['startTimeUnixNano']), int(s['endTimeUnixNano']))
        self.assertEqual(n, 5)

    def test_echanges_en_spans_enfants(self):
        self.semer()
        spans = {s['name']: s for s in self.spans(self.exporter()[1])}
        modele, travail = spans['modele mail_drafting'], spans['travail prepare_reply']
        fournisseur = spans['echange fournisseur_ia']
        self.assertEqual(fournisseur['parentSpanId'], modele['spanId'])                  # même identifiant d'appel
        self.assertEqual(spans['echange registres']['parentSpanId'], travail['spanId'])  # même travail
        self.assertEqual(spans['echange registres']['status']['code'], 2)
        self.assertNotIn('parentSpanId', spans['echange recherche'])                      # racine de sa propre trace
        attrs = {a['key']: a['value'] for a in fournisseur['attributes']}
        self.assertEqual(attrs['server.address'], {'stringValue': 'api.example.test'})
        self.assertEqual(attrs['axiorhub.echange.etat'], {'stringValue': 'confirme'})
        self.assertEqual(attrs['axiorhub.echange.cout_micro'], {'intValue': '40000'})
        self.assertEqual(attrs['axiorhub.echange.devise'], {'stringValue': 'usd'})
        self.assertEqual(attrs['axiorhub.echange.categories'], {'stringValue': 'contenu_dossier,texte_demande'})

    def test_sans_echanges(self):
        self.semer()
        noms = {s['name'] for s in self.spans(self.exporter(inclure_echanges=False)[1])}
        self.assertEqual(noms, {'travail prepare_reply', 'modele mail_drafting'})

    def test_periode(self):
        self.semer()
        noms = {s['name'] for s in self.spans(self.exporter()[1])}
        self.assertNotIn('travail ancien', noms)                   # hors période
        for debut, fin in (('2026-13-01', '2026-12-01'), (JOUR.isoformat(), (JOUR - timedelta(days=2)).isoformat()),
                           ((JOUR - timedelta(days=40)).isoformat(), JOUR.isoformat()), ('', '')):
            with self.assertRaises(Stop) as ctx:
                T.exporter(self.desk, debut, fin)
            self.assertEqual(str(ctx.exception), 'periode_invalide')
        self.assertIn('31 jours au plus', T.MESSAGES['periode_invalide'])


class Confidentialite(Base):
    def test_attributs_interdits_absents(self):
        self.semer()
        contenu = self.exporter()[1]
        for interdit in ('DOS-001', 'DURAND', 'Rédige', 'Bearer', 'session=', 'token=', 'authorization', 'cookie', 'url.full', 'axiorhub.question',
                         '/v1/chat', 'example.test/'):
            self.assertNotIn(interdit, contenu)
        for s in self.spans(contenu):
            for a in s['attributes']:
                self.assertIn(a['key'], T.ATTRIBUTS)

    def test_hote_avec_jeton_retire(self):
        self.assertEqual(T.filtrer({'server.address': 'api.example.test/v1?token=abc'}), {})
        self.assertEqual(T.filtrer({'server.address': 'token.example.test'}), {})
        self.assertEqual(T.filtrer({'server.address': 'api.example.test'}), {'server.address': 'api.example.test'})

    def test_pseudonymisation_stable_et_propre_a_l_installation(self):
        emp = self.semer()
        self.assertRegex(emp, r'^[0-9a-f]{16}$')
        def empreintes(contenu):
            return {a['value']['stringValue'] for s in self.spans(contenu) for a in s['attributes'] if a['key'] == 'axiorhub.dossier.empreinte'}
        self.assertEqual(empreintes(self.exporter()[1]), {emp})
        T.oublier_cache()
        self.assertEqual(empreintes(self.exporter()[1]), {emp})            # stable d'un export à l'autre
        autre = self.nouveau_desk(self.base / 'b')
        self.assertNotEqual(T.empreinte_dossier(autre, 'DOS-001'), emp)    # sel propre à l'installation


class Collecteur(Base):
    def test_desactive_par_defaut(self):
        self.assertEqual(T.reglage(self.desk)['collecteur'], '')
        with self.assertRaises(Stop) as ctx:
            T.envoyer(self.desk, 'c' * 20, 'admin@example.test')
        self.assertEqual(str(ctx.exception), 'collecteur_non_configure')

    def regler(self):
        T.enregistrer_reglage(self.desk, {'revision': 0, 'actif': True, 'retention_jours': 7, 'plafond': 20000, 'collecteur': 'http://localhost:4318'},
                              'admin@example.test')

    def test_refuse_en_mode_local_strict_sans_tentative(self):
        from agent import data_policy5689 as dp
        self.regler()
        dp.enregistrer(self.desk, {'mode': 'local_strict', 'perimetre': 'Serveur du cabinet'}, 'admin@example.test')
        envois = []
        with self.assertRaises(Stop) as ctx:
            T.envoyer(self.desk, 'c' * 20, 'admin@example.test', poster=lambda url, corps: envois.append(url) or 200,
                      resolveur=lambda *a: [(0, 0, 0, '', ('127.0.0.1', 4318))])
        self.assertEqual(str(ctx.exception), 'mode_local_strict')
        self.assertEqual(envois, [])
        fiche = {r['id']: r for r in dp.synchroniser(self.desk)}.get('collecteur_traces')
        self.assertIsNotNone(fiche)
        self.assertFalse(fiche['admis'])
        self.assertIn('mode local strict', W.MESSAGES['mode_local_strict'])

    def test_envoi_permis_hors_mode_strict(self):
        self.semer()
        self.regler()
        envois = []
        out = T.envoyer(self.desk, 'd' * 20, 'admin@example.test', poster=lambda url, corps: envois.append(url) or 200,
                        resolveur=lambda *a: [(0, 0, 0, '', ('127.0.0.1', 4318))])
        self.assertEqual(envois, ['http://localhost:4318/v1/traces'])
        self.assertEqual(out['requetes'], 1)


class Ecran(Base):
    def test_formulaire_et_telechargement(self):
        self.semer()
        html = W.export_periode_html('/p')
        for morceau in ('Exporter les traces d’une période', 'type="date" name="debut"', 'name="echanges" value="1" checked', 'rien n’est envoyé',
                        'action="/p/api440/m5689/charge/traces"'):
            self.assertIn(morceau, html)
        with patch.object(E, '_couts', return_value={}):
            out = W.telecharger(self.desk, {'debut': (JOUR - timedelta(days=1)).isoformat(), 'fin': JOUR.isoformat(), 'echanges': '1'})
        self.assertTrue(out['kind'].startswith('application/x-ndjson'))
        self.assertIn('attachment; filename="traces-axiorhub-', dict(out['headers'])['Content-Disposition'])
        self.assertIn('echange fournisseur_ia', out['body'])
        with self.assertRaises(Stop):
            W.telecharger(self.desk, {'debut': 'hier', 'fin': JOUR.isoformat()})
        self.assertEqual(W.telecharger(self.desk, {'heures': '24'})['kind'], 'application/json; charset=utf-8')   # export historique inchangé


if __name__ == '__main__':
    unittest.main()
