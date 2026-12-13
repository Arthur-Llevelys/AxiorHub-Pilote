"""5.6.121 (lot OS) : « Recherches ouvertes » (OSINT) encadrées, rattachées à un dossier.

Faux services locaux (``faux_osint56121`` : amorce RDAP de l'IANA, registre RDAP, Wayback Machine, crt.sh, Annuaire des entreprises, BODACC,
site visé ; ``faux_moteurs56121`` pour le web) ; toute connexion hors de 127.0.0.1 et toute résolution de nom hors de localhost font échouer
l'essai. Outil de pseudonymes : un FAUX outil écrit à l'exécution (aucun outil réel installé ni lancé). Données fictives (ZORVAL, KERVILAC,
DURAND, DOS-001, example.test) ; dates relatives.
"""
import hashlib
import io
import json
from pathlib import Path
import socket
import sys
import unittest
from unittest.mock import patch

from agent import data_policy5689 as dp, recherches_ouvertes56121 as RO, registres5688
from agent.common import Stop
from agent.desk import Desk
from dates_relatives import jour
import faux_osint56121 as FO
import test_agent as fx

PREFIX = '/agent-courriel'
ADMIN = ('cabinet', 'administrateur')
AVOCAT = ('durand@example.test', 'avocat')
ASSISTANT = ('martin@example.test', 'assistant')
_vrai_connect = socket.socket.connect
_vrai_create = socket.create_connection
_vrai_getaddrinfo = socket.getaddrinfo
_VRAIE_PUBLIQUE = RO._adresse_publique


def _local_seulement(adresse):
    hote = adresse[0] if isinstance(adresse, tuple) else adresse
    if hote not in ('127.0.0.1', 'localhost', '::1'):
        raise AssertionError('aucun appel réseau réel dans ces essais : ' + str(hote))


def _connect(self, adresse):
    _local_seulement(adresse)
    return _vrai_connect(self, adresse)


def _create(adresse, *a, **k):
    _local_seulement(adresse)
    return _vrai_create(adresse, *a, **k)


def _getaddrinfo(hote, *a, **k):
    if hote not in ('127.0.0.1', 'localhost', '::1'):
        raise AssertionError('résolution de nom interdite dans ces essais : ' + str(hote))
    return _vrai_getaddrinfo(hote, *a, **k)


DOMAINE = {'nature': 'domaine', 'domaine': FO.DOMAINE, 'options': ['rdap', 'archives'], 'finalite': 'contrefacon', 'dossier': 'DOS-001'}


class Base(unittest.TestCase):
    def setUp(self):
        self.f = fx.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        stockage = self.f.base / 'stockage'
        (stockage / 'Dossiers' / 'DEMO').mkdir(parents=True)
        self.stockage = stockage
        self.f.c['nextcloud'] = {'local_path': str(stockage), 'roots': ['/Dossiers']}
        for cible, nom, fn in ((socket.socket, 'connect', _connect), (socket, 'create_connection', _create), (socket, 'getaddrinfo', _getaddrinfo)):
            p = patch.object(cible, nom, fn)
            p.start()
            self.addCleanup(p.stop)
        self.faux = FO.FauxOsint()
        self.addCleanup(self.faux.arreter)
        self.fab = FO.fabrique(self.faux)
        self.transport = FO.transport_site(self.faux)
        for p in (patch.object(RO, 'HTTP_FACTORY', self.fab), patch.object(registres5688, 'HTTP_FACTORY', self.fab),
                  patch.object(RO, 'TRANSPORT_SITE', self.transport), patch.object(RO, 'RESOUDRE', FO.resoudre),
                  patch.object(RO, '_adresse_publique', lambda a: a == FO.ADRESSE_PUBLIQUE_FICTIVE)):
            p.start()
            self.addCleanup(p.stop)
        self.d = Desk(self.f.c)
        self.addCleanup(self.d.db.close)
        self.auth = {'origin': 'https://cabinet.example.test', 'csrf': 'test-csrf', 'prefix': PREFIX}

    def strict(self, valeur=True):
        p = patch('agent.selection_sources5697.local_strict', lambda desk: valeur)
        p.start()
        self.addCleanup(p.stop)

    def chercher(self, data, acteur=AVOCAT, confirmer=False):
        ap = RO.apercu(self.d, *acteur, data)
        return RO.rechercher(self.d, *acteur, {**data, 'empreinte': ap['empreinte'], **({'confirmer_donnee_dossier': True} if confirmer else {})})

    def regler(self, **data):
        data.setdefault('version', RO.reglages(self.d)['version'])
        return RO.enregistrer_reglages(self.d, *ADMIN, data)

    def toutes_sources(self):
        return self.regler(action='sources', sources=['entreprise', 'web', 'rdap', 'archives', 'certificats', 'site'])

    def api(self, route, data=None, acteur=ADMIN, methode='POST', args=None):
        raw = json.dumps(data or {}).encode()
        env = {'REQUEST_METHOD': methode, 'HTTP_ORIGIN': self.auth['origin'], 'HTTP_X_CSRF_TOKEN': 'test-csrf', 'CONTENT_TYPE': 'application/json',
               'CONTENT_LENGTH': str(len(raw)), 'wsgi.input': io.BytesIO(raw), 'HTTP_X_AXIORHUB_ROLE': acteur[1], 'HTTP_X_AXIORHUB_USER': acteur[0]}
        out = RO.api(env, self.d, self.auth, PREFIX, RO.PREFIXE + route, args or {}, methode)
        out['json'] = json.loads(out['body'])
        return out

    def faux_outil(self, nom='faux_outil.py'):
        chemin = self.f.base / nom
        chemin.write_text(FO.FAUX_OUTIL, encoding='utf-8')
        return chemin, hashlib.sha256(chemin.read_bytes()).hexdigest()

    def activer_pseudonymes(self, **plus):
        chemin, empreinte = self.faux_outil()
        data = {'action': 'pseudonymes', 'actif': True, 'aipd_reference': 'AIPD-OSINT-01', 'aipd_date': jour(-3).isoformat(), 'aipd_confirme': True,
                'outil': {'executable': str(chemin), 'interpreteur': sys.executable, 'version': '0.0.0-essai', 'sha256': empreinte, 'arguments': ['{pseudo}']}}
        data.update(plus)
        return self.regler(**data), chemin


# ---------------------------------------------------------------------------------------------------- finalité, dossier, refus d'avance
class Refus(Base):
    def test_OS01_finalite_absente_refus_et_rien_ne_part(self):
        for data in ({**DOMAINE, 'finalite': ''}, {k: v for k, v in DOMAINE.items() if k != 'finalite'}):
            for fn in (RO.apercu, RO.rechercher):
                with self.assertRaises(Stop) as ctx:
                    fn(self.d, *AVOCAT, data)
                self.assertEqual(str(ctx.exception), 'osint_finalite_requise')
        out = self.api('rechercher', {**DOMAINE, 'finalite': ''}, acteur=AVOCAT)
        self.assertEqual((out['status'], out['json']['error']), ('422 Unprocessable Entity', 'osint_finalite_requise'))
        self.assertIn('obligatoire', out['json']['message'])
        self.assertEqual(self.faux.requetes, [])
        RO.ensure_schema(self.d)
        self.assertEqual(self.d.db.execute('SELECT COUNT(*) FROM osint56121_journal').fetchone()[0], 0)

    def test_OS02_finalite_hors_liste_refus(self):
        self.assertEqual([f['cle'] for f in RO.finalites(self.d)], ['recouvrement', 'verification_cocontractant', 'conflit_interets', 'contrefacon'])
        for fin in ('prospection', 'curiosite', 'surveillance_salarie'):
            with self.assertRaises(Stop) as ctx:
                RO.apercu(self.d, *AVOCAT, {**DOMAINE, 'finalite': fin})
            self.assertEqual(str(ctx.exception), 'osint_finalite_inconnue')
            with self.assertRaises(Stop) as ctx:
                RO.rechercher(self.d, *AVOCAT, {**DOMAINE, 'finalite': fin, 'empreinte': 'x'})
            self.assertEqual(str(ctx.exception), 'osint_finalite_inconnue')
        self.assertEqual(self.faux.requetes, [])

    def test_OS03_dossier_obligatoire_et_relu(self):
        with self.assertRaises(Stop) as ctx:
            RO.apercu(self.d, *AVOCAT, {**DOMAINE, 'dossier': ''})
        self.assertEqual(str(ctx.exception), 'osint_dossier_requis')
        with self.assertRaises(Stop) as ctx:
            RO.apercu(self.d, *AVOCAT, {**DOMAINE, 'dossier': 'DOS-INCONNU'})
        self.assertEqual(str(ctx.exception), 'introuvable')
        self.assertEqual(self.faux.requetes, [])

    def test_OS04_pseudonymes_desactives_par_defaut_refus_et_outil_jamais_lance(self):
        self.assertFalse(RO.reglages(self.d)['pseudonymes']['actif'])
        data = {'nature': 'pseudonyme', 'pseudo': 'zorval_shop', 'finalite': 'contrefacon', 'dossier': 'DOS-001'}
        ap = RO.apercu(self.d, *AVOCAT, data)
        self.assertIn('désactivée', ap['envois'][0]['refus'])
        with patch.object(RO.subprocess, 'Popen', side_effect=AssertionError('outil lancé')):
            with self.assertRaises(Stop) as ctx:
                RO.rechercher(self.d, *AVOCAT, {**data, 'empreinte': ap['empreinte']})
        self.assertEqual(str(ctx.exception), 'osint_pseudonymes_desactives')
        html = RO.page_html(self.d, PREFIX, {}, *AVOCAT)
        self.assertIn('value="pseudonyme" disabled', html)

    def test_OS05_politique_qui_refuse_aucun_appel(self):
        dp.enregistrer(self.d, {'mode': 'cloud', 'regions_admises': [], 'version': 0}, 'cabinet')    # explicite : prestataires non admis refusés
        out = self.chercher(DOMAINE)
        self.assertEqual(out['etat'], 'erreur')
        self.assertEqual({x['code'] for x in out['erreurs']}, {'prestataire_non_admis'})
        self.assertIn('registre des prestataires', out['erreurs'][0]['message'])
        self.assertEqual(self.faux.requetes, [])
        self.assertEqual(self.fab.client.adresses, [])
        fiche = dp._fiche(self.d.c['state_dir'], 'osint_rdap')                     # inscrite au registre, non admise
        self.assertIsNotNone(fiche)
        self.assertFalse(fiche['admis'])
        # le cabinet admet les deux sources : la recherche part
        for ident in ('osint_rdap', 'osint_wayback'):
            f = dp._fiche(self.d.c['state_dir'], ident)
            dp.enregistrer_prestataire(self.d, {**dp.lisible(f), 'admis': True, 'public': True, 'version': f['revision']}, 'cabinet')
        out = self.chercher(DOMAINE)
        self.assertEqual(out['etat'], 'fait')
        self.assertIn('iana', self.faux.services())

    def test_OS06_mode_local_strict_aucune_tentative(self):
        self.strict(True)
        ap = RO.apercu(self.d, *AVOCAT, DOMAINE)
        self.assertTrue(ap['local_strict'])
        with self.assertRaises(Stop) as ctx:
            RO.rechercher(self.d, *AVOCAT, {**DOMAINE, 'empreinte': ap['empreinte']})
        self.assertEqual(str(ctx.exception), 'mode_local_strict')
        self.assertEqual(self.faux.requetes, [])
        self.assertEqual(self.d.db.execute('SELECT COUNT(*) FROM osint56121_journal').fetchone()[0], 0)
        out = self.api('rechercher', {**DOMAINE, 'empreinte': ap['empreinte']}, acteur=AVOCAT)
        self.assertEqual(out['status'], '409 Conflict')
        self.assertIn('aucune tentative', out['json']['message'])

    def test_OS07_ce_qui_part_montre_et_empreinte_exigee(self):
        ap = RO.apercu(self.d, *AVOCAT, {**DOMAINE, 'options': ['rdap', 'archives', 'certificats', 'site']})
        self.assertEqual(self.faux.requetes, [])                                     # l'aperçu n'envoie rien
        textes = ' | '.join('%s %s %s' % (x['nom'], x['hote'], x['envoi']) for x in ap['envois'])
        for attendu in ('data.iana.org', 'GET domain/' + FO.DOMAINE, 'archive.org', 'timestamp=19960101', 'crt.sh', 'q=%s, output=json' % FO.DOMAINE,
                        'GET https://%s/' % FO.DOMAINE, 'le site voit l’adresse du cabinet'):
            self.assertIn(attendu, textes)
        self.assertNotIn('DOS-001', textes)
        self.assertNotIn('contrefacon', textes)
        refus = {x['source']: x.get('refus') for x in ap['envois']}
        self.assertTrue(refus['certificats'] and refus['site'])                     # désactivées par défaut
        self.assertFalse(refus['rdap'] or refus['archives'])
        with self.assertRaises(Stop) as ctx:
            RO.rechercher(self.d, *AVOCAT, {**DOMAINE, 'empreinte': ap['empreinte']})   # autre choix que celui montré
        self.assertEqual(str(ctx.exception), 'osint_apercu_requis')
        with self.assertRaises(Stop) as ctx:
            RO.rechercher(self.d, *AVOCAT, {**DOMAINE, 'options': ['rdap', 'archives', 'certificats', 'site'], 'empreinte': ap['empreinte']})
        self.assertEqual(str(ctx.exception), 'osint_source_desactivee')
        self.assertEqual(self.faux.requetes, [])

    def test_OS08_termes_valides(self):
        for data, code in (({**DOMAINE, 'domaine': '127.0.0.1'}, 'osint_domaine_invalide'), ({**DOMAINE, 'domaine': 'serveur.local'}, 'osint_domaine_invalide'),
                           ({**DOMAINE, 'domaine': 'localhost'}, 'osint_domaine_invalide'), ({**DOMAINE, 'options': []}, 'osint_options_requises'),
                           ({'nature': 'pseudonyme', 'pseudo': 'a b;rm', 'finalite': 'contrefacon', 'dossier': 'DOS-001'}, 'osint_pseudo_invalide'),
                           ({'nature': 'archive', 'url': 'https://zorval.example.test/', 'date': jour(5).isoformat(), 'finalite': 'contrefacon', 'dossier': 'DOS-001'},
                            'osint_date_invalide'),
                           ({'nature': 'entreprise', 'terme': '', 'finalite': 'recouvrement', 'dossier': 'DOS-001'}, 'osint_terme_requis'),
                           ({'nature': 'inconnue', 'finalite': 'recouvrement', 'dossier': 'DOS-001'}, 'osint_nature_inconnue')):
            with self.assertRaises(Stop) as ctx:
                RO.apercu(self.d, *AVOCAT, data)
            self.assertEqual(str(ctx.exception), code, data)
            self.assertTrue(RO.message(code) and not RO.message(code).startswith(code))


# ---------------------------------------------------------------------------------------------------- sources
class Sources(Base):
    def test_OS10_domaine_rdap_archives_certificats_site_et_journal(self):
        self.toutes_sources()
        data = {**DOMAINE, 'options': ['rdap', 'certificats', 'site', 'archives']}
        out = self.chercher(data)
        self.assertEqual(out['etat'], 'fait', out['erreurs'])
        par_type = {}
        for p in out['pistes']:
            par_type.setdefault(p['type'], []).append(p)
            self.assertTrue(p['lu_le'] and p['source'])
        [rdap] = par_type['domaine']
        self.assertTrue(rdap['source'].startswith('RDAP — ' + FO.REGISTRE))
        details = ' | '.join(rdap['details'])
        for attendu in ('Enregistré le : 2019-03-04', 'Expire le : 2031-03-04', 'Bureau d’enregistrement fictif (IANA 9999)', 'ZORVAL SAS (fictive)',
                        'ns1.hebergeur.example.test', 'DNSSEC : non'):
            self.assertIn(attendu, details)
        self.assertEqual(rdap['lien'], 'https://%s/domain/%s' % (FO.REGISTRE, FO.DOMAINE))
        archives = par_type['archive']
        self.assertEqual([a['date'][:10] for a in archives], ['2026-12-01', '2019-04-05'])
        self.assertTrue(all(a['lien'].startswith('https://web.archive.org/web/') for a in archives))
        certs = par_type['certificat']
        self.assertIn('2 certificat(s)', certs[0]['intitule'])
        self.assertIn('boutique.' + FO.DOMAINE, certs[0]['details'][0])
        self.assertEqual(certs[1]['lien'], 'https://crt.sh/?id=1000000002')
        [site] = par_type['site']
        d = ' | '.join(site['details'])
        for attendu in ('Réponse HTTP : 200', 'En-tête server : nginx', 'WordPress 6.0 (fictif)', 'WordPress', 'PHP', '/mentions-legales',
                        'Empreinte SHA-256 de la réponse lue : ' + hashlib.sha256(FO.PAGE_SITE).hexdigest(), 'commissaire de justice'):
            self.assertIn(attendu, d)
        self.assertIn('ZORVAL — boutique fictive', site['intitule'])
        self.assertEqual(len(self.transport.vus), 1)                                # une seule requête vers le site
        officiels = ('https://data.iana.org/', 'https://%s/' % FO.REGISTRE, 'https://archive.org/', 'https://crt.sh/')
        self.assertTrue(all(u.startswith(officiels) for u in self.fab.client.adresses), self.fab.client.adresses)
        self.assertFalse(any(u.startswith('http://') for u in self.fab.client.adresses))   # amorce : https préféré
        # journal : qui, quand, dossier, finalité, sources, termes — jamais les résultats
        row = self.d.db.execute('SELECT * FROM osint56121_journal WHERE id=?', (out['id'],)).fetchone()
        self.assertEqual((row['acteur'], row['dossier'], row['finalite'], row['etat']), (AVOCAT[0], 'DOS-001', 'contrefacon', 'fait'))
        self.assertEqual(json.loads(row['sources']), ['rdap', 'archives', 'certificats', 'site'])
        self.assertEqual(json.loads(row['termes'])['domaine'], FO.DOMAINE)
        brut = json.dumps(dict(row), ensure_ascii=False)
        self.assertNotIn('Bureau d’enregistrement fictif', brut)
        self.assertNotIn('web.archive.org', brut)
        res = self.d.db.execute('SELECT dossier, resultats FROM osint56121_resultats WHERE recherche=?', (out['id'],)).fetchone()
        self.assertEqual(res['dossier'], 'DOS-001')
        self.assertIn('Bureau d’enregistrement fictif', res['resultats'])
        audit = json.dumps([tuple(r) for r in self.d.db.execute("SELECT * FROM audit WHERE action LIKE 'osint56121%'").fetchall()], ensure_ascii=False)
        self.assertNotIn(FO.DOMAINE, audit)                                         # l'audit général : empreinte des termes seulement
        j = RO.journal(self.d, *AVOCAT)
        self.assertEqual(j[0]['finalite'], 'Contrefaçon')
        self.assertEqual(j[0]['termes'], FO.DOMAINE)
        # amorce IANA gardée 24 h : une seconde recherche ne la relit pas
        avant = self.faux.services().count('iana')
        self.chercher({**DOMAINE, 'options': ['rdap']})
        self.assertEqual(self.faux.services().count('iana'), avant)

    def test_OS11_rdap_domaine_inconnu_et_source_en_panne_sans_bloquer_les_autres(self):
        out = self.chercher({**DOMAINE, 'domaine': 'inconnu.example.test'})
        rdap = [p for p in out['pistes'] if p['type'] == 'domaine']
        self.assertIn('inconnu du registre', rdap[0]['intitule'])
        archives = [p for p in out['pistes'] if p['type'] == 'archive']
        self.assertIn('Aucune capture connue', archives[0]['intitule'])
        self.faux.erreur['wayback'] = 429
        out = self.chercher(DOMAINE)
        self.assertEqual(out['etat'], 'partiel')
        self.assertEqual([x['code'] for x in out['erreurs']], ['osint_source_quota'])
        self.assertTrue([p for p in out['pistes'] if p['type'] == 'domaine'])
        self.faux.erreur['wayback'] = 0
        self.faux.erreur['rdap'] = 503
        out = self.chercher({**DOMAINE, 'options': ['rdap']})
        self.assertEqual([x['code'] for x in out['erreurs']], ['osint_source_indisponible'])
        self.assertEqual(out['etat'], 'erreur')
        self.assertEqual(self.d.db.execute('SELECT etat FROM osint56121_journal WHERE id=?', (out['id'],)).fetchone()[0], 'erreur')

    def test_OS12_site_adresse_privee_refusee_avant_toute_connexion(self):
        self.toutes_sources()
        with patch.object(RO, '_adresse_publique', _VRAIE_PUBLIQUE):           # vraie règle : bouclage refusé
            out = self.chercher({**DOMAINE, 'domaine': 'prive.example.test', 'options': ['site']})
        self.assertEqual([x['code'] for x in out['erreurs']], ['osint_site_adresse_privee'])
        self.assertEqual(self.transport.vus, [])
        self.assertIn('adresse privée', out['erreurs'][0]['message'])

    def test_OS13_fiche_entreprise_sourcee_et_homonymes(self):
        out = self.chercher({'nature': 'entreprise', 'terme': 'ZORVAL', 'finalite': 'verification_cocontractant', 'dossier': 'DOS-001'})
        self.assertEqual(out['etat'], 'fait', out['erreurs'])
        types = [p['type'] for p in out['pistes']]
        self.assertEqual(types, ['entreprise', 'annonce', 'lien', 'lien'])
        fiche = out['pistes'][0]
        self.assertIn('SIREN ' + FO.SIREN, fiche['intitule'])
        self.assertTrue(fiche['lien'].startswith('https://annuaire-entreprises.data.gouv.fr/entreprise/'))
        self.assertIn('Dirigeant : Alix DURAND — Président', fiche['details'])
        self.assertIn('Annuaire', fiche['source'])
        self.assertTrue(out['pistes'][1]['lien'].startswith('https://www.bodacc.fr/'))
        self.assertEqual({p['source'] for p in out['pistes'][2:]}, {'Infogreffe (lien, aucun appel ni achat)', 'Pappers (lien, aucun appel)'})
        self.assertEqual(set(self.faux.services()), {'entreprises', 'bodacc'})    # liens Infogreffe et Pappers : aucun appel
        out = self.chercher({'nature': 'entreprise', 'terme': 'KERVILAC', 'finalite': 'recouvrement', 'dossier': 'DOS-001'})
        self.assertEqual([p['type'] for p in out['pistes']], ['candidat', 'candidat'])
        self.assertIn('relancez avec ce SIREN', out['pistes'][0]['details'][0])
        self.faux.erreur['entreprises'] = 503                                        # autre terme : pas de lecture en cache (24 h)
        out = self.chercher({'nature': 'entreprise', 'terme': 'ZORVAL SAS', 'finalite': 'recouvrement', 'dossier': 'DOS-001'})
        self.assertEqual([x['code'] for x in out['erreurs']], ['osint_source_indisponible'])

    def test_OS14_donnee_du_cabinet_confirmation_expresse(self):
        data = {'nature': 'entreprise', 'terme': 'Client DEMO', 'finalite': 'recouvrement', 'dossier': 'DOS-001'}
        ap = RO.apercu(self.d, *AVOCAT, data)
        self.assertTrue(ap['donnee_dossier'])
        with self.assertRaises(Stop) as ctx:
            RO.rechercher(self.d, *AVOCAT, {**data, 'empreinte': ap['empreinte']})
        self.assertEqual(str(ctx.exception), 'osint_donnee_dossier_a_confirmer')
        self.assertEqual(self.faux.requetes, [])
        out = RO.rechercher(self.d, *AVOCAT, {**data, 'empreinte': ap['empreinte'], 'confirmer_donnee_dossier': True})
        self.assertEqual(self.d.db.execute('SELECT confirme FROM osint56121_journal WHERE id=?', (out['id'],)).fetchone()[0], 1)

    def test_OS15_web_par_la_voie_du_cabinet(self):
        sys.path.insert(0, str(Path(__file__).parent))
        import faux_moteurs56121 as FM
        from agent import metarecherche56121 as mr
        faux = FM.FauxMoteurs()
        self.addCleanup(faux.arreter)
        p = patch.dict(mr.POINTS, faux.points())
        p.start()
        self.addCleanup(p.stop)
        data = {'nature': 'web', 'requete': 'ZORVAL boutique', 'finalite': 'contrefacon', 'dossier': 'DOS-001'}
        with self.assertRaises(Stop) as ctx:
            RO.apercu(self.d, *AVOCAT, data)
        self.assertEqual(str(ctx.exception), 'osint_web_indisponible')
        mr.enregistrer(self.d, {'enabled': True, 'moteurs': ['wikipedia', 'tavily'], 'langue': 'fr', 'plafond_horaire': 30, 'version': mr.reglages(self.d)['version']}, ADMIN[0])
        ap = RO.apercu(self.d, *AVOCAT, data)
        self.assertEqual([x['nom'] for x in ap['envois']], ['Wikipédia'])            # ni Tavily ni sources juridiques
        self.assertIn('srsearch=ZORVAL boutique', ap['envois'][0]['envoi'])
        self.assertEqual(faux.requetes, [])
        out = RO.rechercher(self.d, *AVOCAT, {**data, 'empreinte': ap['empreinte']})
        self.assertEqual(out['etat'], 'fait', out['erreurs'])
        self.assertTrue(out['pistes'] and all(p['type'] == 'web' and p['lien'].startswith('https://') for p in out['pistes']))
        self.assertEqual(len(faux.requetes), 1)


# ---------------------------------------------------------------------------------------------------- pseudonymes (outil local)
class Pseudonymes(Base):
    def test_OS20_activation_administrateur_apres_analyse_d_impact(self):
        chemin, empreinte = self.faux_outil()
        base = {'action': 'pseudonymes', 'actif': True, 'aipd_reference': 'AIPD-OSINT-01', 'aipd_date': jour(-3).isoformat(), 'aipd_confirme': True,
                'outil': {'executable': str(chemin), 'interpreteur': sys.executable, 'version': '0.0.0-essai', 'sha256': empreinte, 'arguments': ['{pseudo}']}}
        with self.assertRaises(Stop) as ctx:
            RO.enregistrer_reglages(self.d, *AVOCAT, {**base, 'version': 0})
        self.assertEqual(str(ctx.exception), 'osint_role_insuffisant')
        for manque in ({'aipd_confirme': False}, {'aipd_reference': ''}, {'aipd_date': jour(3).isoformat()}):
            with self.assertRaises(Stop) as ctx:
                self.regler(**{**base, **manque})
            self.assertEqual(str(ctx.exception), 'osint_aipd_requise')
        for outil in ({'sha256': 'abc'}, {'executable': 'relatif/outil.py'}, {'arguments': ['--json']}, {'version': ''}):
            with self.assertRaises(Stop) as ctx:
                self.regler(**{**base, 'outil': {**base['outil'], **outil}})
            self.assertEqual(str(ctx.exception), 'osint_outil_invalide')
        self.strict(True)
        with self.assertRaises(Stop) as ctx:
            self.regler(**base)
        self.assertEqual(str(ctx.exception), 'mode_local_strict')

    def test_OS21_pistes_a_verifier_bac_a_sable_et_empreinte(self):
        out, chemin = self.activer_pseudonymes()
        self.assertTrue(out['reglages']['pseudonymes']['actif'])
        data = {'nature': 'pseudonyme', 'pseudo': 'zorval_shop', 'finalite': 'contrefacon', 'dossier': 'DOS-001'}
        with self.assertRaises(Stop) as ctx:
            self.chercher(data, acteur=ASSISTANT)
        self.assertEqual(str(ctx.exception), 'osint_pseudonymes_role')
        vus = []
        vrai = RO.subprocess.Popen

        def espion(commande, **options):
            vus.append((commande, options))
            return vrai(commande, **options)
        with patch.object(RO.subprocess, 'Popen', espion):
            r = self.chercher(data)
        self.assertEqual(r['etat'], 'fait', r['erreurs'])
        self.assertEqual([p['lien'] for p in r['pistes']], ['https://social.example.test/zorval_shop'])     # « Available » écarté
        self.assertIn('Pistes à vérifier', r['avertissement'])
        self.assertIn('personnes différentes', r['pistes'][0]['details'][0])
        [(commande, options)] = vus
        self.assertEqual(commande, [sys.executable, str(chemin), 'zorval_shop'])
        self.assertFalse(options['shell'])
        self.assertNotIn('PATH_INFO', options['env'])
        self.assertTrue(set(options['env']) <= {'HOME', 'TMPDIR', 'TEMP', 'TMP', 'LANG', 'PYTHONIOENCODING', 'PYTHONDONTWRITEBYTECODE', 'NO_COLOR', 'PATH', 'SYSTEMROOT'})
        self.assertTrue(Path(options['cwd']).name.startswith('axh-osint-'))
        self.assertFalse(Path(options['cwd']).exists())                               # dossier temporaire du bac à sable retiré
        # outil modifié après l'épinglage : refus, rien n'est lancé
        chemin.write_text(FO.FAUX_OUTIL + '\n# modifié\n', encoding='utf-8')
        with patch.object(RO.subprocess, 'Popen', side_effect=AssertionError('outil lancé')):
            r = self.chercher(data)
        self.assertEqual([x['code'] for x in r['erreurs']], ['osint_outil_empreinte'])
        # désactivation
        self.regler(action='pseudonymes', actif=False)
        with self.assertRaises(Stop) as ctx:
            self.chercher(data)
        self.assertEqual(str(ctx.exception), 'osint_pseudonymes_desactives')

    def test_OS22_sortie_de_l_outil_tolerante(self):
        self.assertEqual(RO.lire_sortie_outil(json.dumps([{'site': 'A', 'url': 'https://a.example.test/x'}, {'name': 'B', 'url': 'javascript:alert(1)'}])),
                         [{'site': 'A', 'url': 'https://a.example.test/x'}])
        with self.assertRaises(Stop) as ctx:
            RO.lire_sortie_outil(b'pas du json')
        self.assertEqual(str(ctx.exception), 'osint_outil_sortie_illisible')


# ---------------------------------------------------------------------------------------------------- dossier, réglages, page, routes
class Dossier(Base):
    def test_OS30_rattacher_au_dossier_comme_piece_datee_une_seule_fois(self):
        out = self.chercher(DOMAINE)
        r = RO.rattacher(self.d, *AVOCAT, {'recherche': out['id'], 'rangs': [0, 1]})
        self.assertTrue(r['chemin'].startswith('/Dossiers/DEMO/Recherches ouvertes/Recherches ouvertes — Domaine et site — ' + FO.DOMAINE))
        fichier = self.stockage / r['chemin'].lstrip('/')
        brut = fichier.read_bytes()
        self.assertTrue(brut.startswith(b'%PDF'))
        from agent._vendor import pypdf
        texte = ''.join(pg.extract_text() for pg in pypdf.PdfReader(io.BytesIO(brut)).pages)
        for attendu in (FO.DOMAINE, 'Contrefaçon', 'DOS-001', 'Lu le', 'Source', FO.REGISTRE, 'web.archive.org', 'avocat'):
            self.assertIn(attendu, texte)
        again = RO.rattacher(self.d, *AVOCAT, {'recherche': out['id'], 'rangs': [1, 0]})
        self.assertTrue(again['deja'])
        self.assertEqual(len(list(fichier.parent.iterdir())), 1)
        for acteur, data, code in ((ASSISTANT, {'recherche': out['id'], 'rangs': [0]}, 'osint_role_insuffisant'),
                                   (('autre@example.test', 'avocat'), {'recherche': out['id'], 'rangs': [0]}, 'osint_recherche_introuvable'),
                                   (AVOCAT, {'recherche': out['id'], 'rangs': []}, 'osint_rien_a_rattacher')):
            with self.assertRaises(Stop) as ctx:
                RO.rattacher(self.d, *acteur, data)
            self.assertEqual(str(ctx.exception), code)

    def test_OS31_finalites_extensibles_par_l_administrateur(self):
        out = self.regler(action='ajouter_finalite', libelle='Recherche d’un débiteur')
        self.assertIn('recherche_d_un_debiteur', [f['cle'] for f in out['finalites']])
        with self.assertRaises(Stop) as ctx:
            RO.enregistrer_reglages(self.d, *ADMIN, {'action': 'ajouter_finalite', 'libelle': 'Autre', 'version': 0})
        self.assertEqual(str(ctx.exception), 'version_en_conflit')
        with self.assertRaises(Stop) as ctx:
            self.regler(action='ajouter_finalite', libelle='Recherche d’un débiteur')
        self.assertEqual(str(ctx.exception), 'osint_finalite_existante')
        with self.assertRaises(Stop) as ctx:
            self.regler(action='retirer_finalite', cle='recouvrement')
        self.assertEqual(str(ctx.exception), 'osint_finalite_protegee')
        ap = RO.apercu(self.d, *AVOCAT, {**DOMAINE, 'finalite': 'recherche_d_un_debiteur'})
        self.assertEqual(ap['finalite'], 'recherche_d_un_debiteur')
        self.regler(action='retirer_finalite', cle='recherche_d_un_debiteur')
        with self.assertRaises(Stop) as ctx:
            RO.apercu(self.d, *AVOCAT, {**DOMAINE, 'finalite': 'recherche_d_un_debiteur'})
        self.assertEqual(str(ctx.exception), 'osint_finalite_inconnue')
        actions = [json.loads(r[0]).get('action') for r in self.d.db.execute("SELECT data FROM audit WHERE action='osint56121_reglages'")]
        self.assertEqual(actions, ['ajouter_finalite', 'retirer_finalite'])

    def test_OS32_routes_droits_csrf_et_refus_lisibles(self):
        self.assertTrue(RO.allowed('assistant', 'POST', RO.PREFIXE + 'rechercher'))
        self.assertFalse(RO.allowed('assistant', 'POST', RO.PREFIXE + 'rattacher'))
        self.assertFalse(RO.allowed('avocat', 'POST', RO.PREFIXE + 'reglages'))
        self.assertTrue(RO.allowed('administrateur', 'POST', RO.PREFIXE + 'reglages'))
        self.assertFalse(RO.allowed('client', 'GET', RO.PREFIXE + 'etat'))
        self.assertFalse(RO.allowed('avocat', 'GET', RO.PREFIXE + 'rechercher'))
        out = self.api('reglages', {'action': 'sources', 'sources': ['rdap'], 'version': 0}, acteur=AVOCAT)
        self.assertEqual(out['status'], '403 Forbidden')
        ap = self.api('apercu', DOMAINE, acteur=ASSISTANT)
        self.assertEqual(ap['status'], '200 OK')
        r = self.api('rechercher', {**DOMAINE, 'empreinte': ap['json']['empreinte']}, acteur=ASSISTANT)
        self.assertEqual(r['json']['etat'], 'fait')
        self.assertEqual(r['headers'], [('Cache-Control', 'private, no-store')])
        j = self.api('journal', acteur=ASSISTANT, methode='GET', args={'dossier': 'DOS-001'})
        self.assertEqual(j['json']['recherches'][0]['qui'], ASSISTANT[0])
        self.auth['csrf'] = 'autre'
        refus = self.api('apercu', DOMAINE, acteur=ASSISTANT)
        self.assertEqual(refus['status'], '403 Forbidden')

    def test_OS33_page_sans_reseau_finalite_obligatoire_reglages_admin(self):
        self.chercher(DOMAINE)
        n = len(self.faux.requetes)
        html = RO.page_html(self.d, PREFIX, {'dossier': 'DOS-001'}, *AVOCAT)
        self.assertEqual(len(self.faux.requetes), n)                                  # aucune recherche à l'ouverture
        for attendu in ('Recherches ouvertes', 'Choisir la finalité', 'Recouvrement d’une créance', 'Vérification d’un cocontractant', 'Conflit d’intérêts',
                        'Contrefaçon', 'value="DOS-001" selected', 'Voir ce qui part', 'Journal des recherches', FO.DOMAINE, 'Aucune base de fuites'):
            self.assertIn(attendu, html)
        self.assertNotIn('data-os121-reglages', html)
        admin = RO.page_html(self.d, PREFIX, {}, *ADMIN)
        self.assertIn('data-os121-reglages', admin)
        self.assertIn('analyse d’impact', admin)
        self.assertNotIn('better', html.lower())
        self.assertNotIn('better-searcher', admin.lower())

    def test_OS34_conservation_signalee_sans_suppression_automatique(self):
        from agent import conservation56113 as C
        out = self.chercher(DOMAINE)
        self.d.db.execute("UPDATE osint56121_journal SET cree_le='2020-01-01T00:00:00+00:00' WHERE id=?", (out['id'],))
        self.d.db.commit()
        ligne = next(x for x in C.etat(self.d)['categories'] if x['cle'] == 'recherches_ouvertes')
        self.assertEqual(ligne['a_examiner'], 1)
        self.assertFalse(ligne['supprimer'])
        self.assertFalse(ligne['auto_possible'])
        self.assertEqual(ligne['apercu'][0]['dossier'], 'DOS-001')
        self.assertEqual(C.maintenance(self.d), {})
        self.assertEqual(self.d.db.execute('SELECT COUNT(*) FROM osint56121_journal').fetchone()[0], 1)

    def test_OS35_export_avec_le_dossier(self):
        from agent import export5688
        self.assertIn('recherches_ouvertes56121', export5688.MODULES_DECLARANTS)
        self.assertEqual({t[2] for t in RO.EXPORT}, {'osint56121_journal', 'osint56121_resultats', 'osint56121_pieces'})
        self.assertTrue(all(t[4] == 'dossier' for t in RO.EXPORT))


if __name__ == '__main__':
    unittest.main()
