"""5.6.122 (lot CJ7, cahier joint § 43 « Campagne à exécuter ») : les lignes de la campagne jouables sans installation réelle.

- Intégration : deux cabinets ; un pack FR plus récent accepté dans un seul ; un pack CA-AB (fictif, construit ici à partir d'une copie du
  pack DE) installé puis mis à jour ; aucune contamination entre cabinets ; choix exprès du droit d'un dossier préservé ; changements
  présentés avant l'accord, rien d'appliqué avant lui.
- Contentieux, Contrats, Exploitation IA : voir chaque classe.
- Intégrité : accès retiré (plus de plan de travail sur le dossier), annexe remplacée après accord (l'envoi n'est plus autorisé),
  téléchargement interrompu (pack et mise à jour du poste : rien de partiel, la version saine reste en service), mise à jour refusée.

Les lignes « Distribution » (installateurs Windows, Ubuntu, macOS) et « Référent local » (visa d'un praticien) se jouent sur de vraies
machines : fiche ``docs/RECETTE-5.6.122.md``. Les témoins B01 à B13 sont dans ``test_v56122_correctifs`` (suite complète en CI).

Clé de signature d'ESSAI fabriquée ici. Aucun réseau : toute résolution de nom hors de 127.0.0.1, localhost et ::1 est refusée.
Données fictives (DURAND, MARTIN, KERVILAC, DOS-001, example.test).
"""
import json
from pathlib import Path
import shutil
import socket
import tempfile
import unittest
from unittest.mock import patch

from agent import acces5697, juridiction56120 as J, membres5650, packs56121 as P
from agent.common import Stop
from agent.desk import Desk
import test_agent as fixtures
from test_v56121_packs import CleEssai, archive, version_metier

ADMIN = ('cabinet', 'administrateur')
AVOCAT = ('durand@example.test', 'avocat')
CONSOEUR = ('martin@example.test', 'avocat')
MARQUE_FR = 'Repère fictif propre au cabinet A (essai CJ7).'
_vrai_getaddrinfo = socket.getaddrinfo


def _local_seulement(hote, *args, **kwargs):
    if str(hote) not in ('127.0.0.1', 'localhost', '::1'):
        raise socket.gaierror('résolution refusée pendant les essais : %s' % hote)
    return _vrai_getaddrinfo(hote, *args, **kwargs)


def setUpModule():
    global _p
    _p = patch('socket.getaddrinfo', _local_seulement)
    _p.start()


def tearDownModule():
    _p.stop()


def en_ab(fichiers):
    """Pack de l’Alberta fictif (droit à télécharger, 5.6.132 : la Suisse est livrée) : copie du pack de l’Ontario sous le code CA-AB."""
    for nom, brut in list(fichiers.items()):
        if nom.endswith('.json'):
            doc = json.loads(brut)
            if doc.get('code') == 'CA-ON':
                doc['code'] = 'CA-AB'
            fichiers[nom] = json.dumps(doc, ensure_ascii=False, indent=1).encode('utf-8')


def marquer_fr(version):
    def modifier(fichiers):
        version_metier(fichiers, version)
        c = json.loads(fichiers['cadrage.json'])
        c['droit'] = MARQUE_FR + ' ' + c['droit']
        fichiers['cadrage.json'] = json.dumps(c, ensure_ascii=False, indent=1).encode('utf-8')
    return modifier


class DeuxCabinets(unittest.TestCase):
    """Deux cabinets réels (deux bases, deux dossiers d'état) ; mêmes packs livrés, lus sur une copie."""

    def cabinet(self):
        f = fixtures.EngineTests(methodName='test_observation_has_no_mail_write')
        f.setUp()
        self.addCleanup(f.doCleanups)
        d = Desk(f.c)
        self.addCleanup(d.db.close)
        return d

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.racine = Path(self.tmp.name) / 'packs'
        shutil.copytree(P.RACINE, self.racine)
        for cible in (patch.object(P, 'RACINE', self.racine),):
            cible.start()
            self.addCleanup(cible.stop)
        for cache in (P._CACHE, P._PRETS, J._PRETS):
            cache.clear()
            self.addCleanup(cache.clear)
        self.a, self.b = self.cabinet(), self.cabinet()
        self.assertNotEqual(self.a.c['state_dir'], self.b.c['state_dir'])
        self.cle = CleEssai()
        self.sign = self.cle.signataires(self.tmp.name)

    def proposer(self, desk, brut):
        return P.proposer_import(desk, ADMIN, brut, self.cle.signer(brut), signataires=self.sign)


class Integration(DeuxCabinets):
    def droit_dossier(self, desk, code, cle):
        v = J.etat_dossier(desk, 'DOS-001')['version']
        J.enregistrer_droit_dossier(desk, *AVOCAT, 'DOS-001', {'droit': code, 'cle': cle, 'version': v})
        return J.etat_dossier(desk, 'DOS-001')

    def test_pack_fr_accepte_dans_un_seul_cabinet(self):
        from agent import cadrage56121 as C
        v0 = P.origine(self.a, 'FR')['version']
        self.assertEqual(P.origine(self.b, 'FR')['version'], v0)
        avant_dossier = self.droit_dossier(self.a, 'FR', 'cj7-dossier-fr-0001')
        brut = archive(self.racine / 'FR', marquer_fr(v0 + 1))
        prop = self.proposer(self.a, brut)
        # Changements présentés avant l'accord ; rien d'appliqué tant que l'administrateur n'a pas confirmé.
        self.assertEqual(prop['version'], v0 + 1)
        pieces = {r['piece']: r['changement'] for r in prop['resume']}
        self.assertEqual(pieces.get('cadrage.json'), 'modifiée', prop['resume'])
        self.assertEqual(P.imports(self.a, 'propose')[0]['resume'], prop['resume'])
        self.assertEqual(P.origine(self.a, 'FR')['version'], v0)
        with self.assertRaisesRegex(Stop, 'accord_requis'):
            P.decider_import(self.a, ADMIN, prop['id'], True, confirme=False)
        P.decider_import(self.a, ADMIN, prop['id'], True, confirme=True)
        # Cabinet A : nouvelle version en service.
        self.assertEqual((P.origine(self.a, 'FR')['version'], P.origine(self.a, 'FR')['source']), (v0 + 1, 'importe'))
        self.assertIn(MARQUE_FR, C.couches(self.a, droit='FR')['texte_droit'])
        # Cabinet B : rien n'a changé (aucun import, version livrée, texte livré).
        self.assertEqual(P.imports(self.b), [])
        self.assertEqual((P.origine(self.b, 'FR')['version'], P.origine(self.b, 'FR')['source']), (v0, 'livre'))
        self.assertNotIn(MARQUE_FR, C.couches(self.b, droit='FR')['texte_droit'])
        # Choix exprès du dossier : inchangé par la mise à jour du pack.
        apres = J.etat_dossier(self.a, 'DOS-001')
        self.assertEqual((apres['droit'], apres['version']), (avant_dossier['droit'], avant_dossier['version']))

    def test_pack_alberta_installe_puis_mis_a_jour_dans_un_seul_cabinet(self):
        from agent import cadrage56121 as C
        self.assertFalse(J.disponible(self.a, 'CA-AB'))
        brut = archive(self.racine / 'CA-ON', en_ab)
        prop = self.proposer(self.a, brut)
        self.assertTrue(all(r['changement'] == 'nouvelle' for r in prop['resume']), prop['resume'])
        self.assertFalse(J.disponible(self.a, 'CA-AB'))                                  # proposé seulement
        P.decider_import(self.a, ADMIN, prop['id'], True, confirme=True)
        self.assertTrue(J.disponible(self.a, 'CA-AB'))
        self.assertIn('CA-AB', P.codes_installes(self.a))
        # Le cabinet B ne voit pas CA-AB : ni proposé, ni choisissable pour un dossier, ni cadrage.
        self.assertFalse(J.disponible(self.b, 'CA-AB'))
        self.assertNotIn('CA-AB', P.codes_installes(self.b))
        with self.assertRaises(Stop):
            self.droit_dossier(self.b, 'CA-AB', 'cj7-dossier-ab-b001')
        with self.assertRaises(Stop):
            C.couches(self.b, droit='CA-AB')
        # Dans A, un dossier passe exprès en droit de l’Alberta ; la mise à jour du pack CA-AB ne le change pas.
        choisi = self.droit_dossier(self.a, 'CA-AB', 'cj7-dossier-ab-a001')
        self.assertEqual(choisi['droit'], 'CA-AB')
        v1 = P.origine(self.a, 'CA-AB')['version']
        maj = archive(self.racine / 'CA-ON', lambda f: (en_ab(f), version_metier(f, v1 + 1)))
        prop2 = self.proposer(self.a, maj)
        self.assertEqual({r['piece']: r['changement'] for r in prop2['resume']}.get('metier.json'), 'modifiée', prop2['resume'])
        P.decider_import(self.a, ADMIN, prop2['id'], True, confirme=True)
        self.assertEqual(P.origine(self.a, 'CA-AB')['version'], v1 + 1)
        apres = J.etat_dossier(self.a, 'DOS-001')
        self.assertEqual((apres['droit'], apres['version']), ('CA-AB', choisi['version']))
        self.assertFalse(J.disponible(self.b, 'CA-AB'))
        self.assertEqual(J.etat_dossier(self.b, 'DOS-001')['droit'], '')


class Integrite(DeuxCabinets):
    def test_acces_retire_plus_de_travail_sur_le_dossier(self):
        from agent import branchement56122 as B
        d = self.a
        self.assertTrue(acces5697.peut_lire_dossier(d, AVOCAT, 'DOS-001'))
        membres5650.set_reserve(d.c['state_dir'], 'DOS-001', [CONSOEUR[0]])
        self.assertFalse(acces5697.peut_lire_dossier(d, AVOCAT, 'DOS-001'))
        self.assertNotIn('DOS-001', acces5697.dossiers_autorises(d, AVOCAT))
        with patch('agent.branchement56122.appeler', side_effect=AssertionError('aucun appel au modèle')):
            r = B.plan_travail(d, AVOCAT, 'redaction', 'DOS-001', 'Prépare une mise en demeure')
        self.assertEqual(r['raison'], 'Accès au dossier requis')
        self.assertTrue(acces5697.peut_lire_dossier(d, CONSOEUR, 'DOS-001'))
        # L'autre cabinet n'est pas touché par la réserve.
        self.assertTrue(acces5697.peut_lire_dossier(self.b, AVOCAT, 'DOS-001'))

    def test_telechargement_de_pack_interrompu_rien_n_est_retenu(self):
        d = self.a
        v0 = P.origine(d, 'US')['version']
        brut = archive(self.racine / 'US', lambda f: version_metier(f, v0 + 1))
        cat = json.dumps({'format': 'axiorhub-packs-1', 'revision': 7,
                          'packs': [{'code': 'US', 'version': v0 + 1, 'fichier': 'US-cj7.zip', 'empreinte': P._sha(brut)}]}).encode()
        servis = {P.CATALOGUE_URL: cat, P.CATALOGUE_URL + '.sig': self.cle.signer(cat)}

        def coupe(url):
            if url.endswith('.zip'):
                raise ConnectionResetError('connexion interrompue (essai)')
            return servis.get(url)
        with patch.object(P, '_local_strict', return_value=False), patch('agent.data_policy5689.exiger', return_value={'allowed': True}), \
                patch('agent.openwebui_qualif56121._inscrire_prestataire'):
            P.rechercher_catalogue(d, ADMIN, coupe, self.sign)
            with self.assertRaisesRegex(Stop, 'catalogue_injoignable'):
                P.recuperer_du_catalogue(d, ADMIN, 'US', coupe, self.sign)
            tronque = dict(servis, **{P.CATALOGUE_BASE + 'US-cj7.zip': brut[:len(brut) // 2],
                                      P.CATALOGUE_BASE + 'US-cj7.zip.sig': self.cle.signer(brut)})
            with self.assertRaisesRegex(Stop, 'empreinte_archive_fausse'):
                P.recuperer_du_catalogue(d, ADMIN, 'US', tronque.get, self.sign)
        self.assertEqual(P.imports(d), [])
        self.assertEqual((P.origine(d, 'US')['version'], P.origine(d, 'US')['source']), (v0, 'livre'))

    def test_mise_a_jour_de_pack_refusee_version_saine_conservee(self):
        d = self.a
        v0 = P.origine(d, 'ES')['version']
        brut = archive(self.racine / 'ES', lambda f: version_metier(f, v0 + 1))
        prop = self.proposer(d, brut)
        P.decider_import(d, ADMIN, prop['id'], False)
        self.assertEqual((P.origine(d, 'ES')['version'], P.origine(d, 'ES')['source']), (v0, 'livre'))
        self.assertEqual(P.imports(d, 'propose'), [])
        with self.assertRaisesRegex(Stop, 'signature_invalide'):                       # archive retouchée après signature
            P.proposer_import(d, ADMIN, brut + b'x', self.cle.signer(brut), signataires=self.sign)
        self.assertEqual(P.origine(d, 'ES')['version'], v0)

    def test_telechargement_du_poste_interrompu_aucun_fichier_partiel(self):
        from agent import maj5661

        class Reponse:
            def __init__(self):
                self.n = 0

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def geturl(self):
                return 'https://github.com/axiorhub/essai'

            def read(self, taille):
                self.n += 1
                if self.n > 2:
                    raise ConnectionResetError('connexion interrompue (essai)')
                return b'x' * 1024
        dest = Path(self.tmp.name) / 'AxiorHub-Setup-essai.exe'
        dest.write_bytes(b'installateur precedent sain')
        with patch('agent.passerelle5689.presenter'), patch('urllib.request.urlopen', return_value=Reponse()):
            with self.assertRaises(ConnectionResetError):
                maj5661._download('https://github.com/axiorhub/essai.exe', dest)
        self.assertEqual(dest.read_bytes(), b'installateur precedent sain')
        self.assertFalse(Path(str(dest) + '.part').exists())
        self.assertEqual(sorted(p.name for p in dest.parent.iterdir() if p.name.startswith('AxiorHub-Setup')), [dest.name])



class AnnexeRemplacee(unittest.TestCase):
    """Intégrité : une annexe remplacée après l'accord d'envoi rend l'accord caduc ; rien ne part sans nouvel accord."""

    def test_annexe_remplacee_apres_accord(self):
        import test_v5689_contentieux as TC
        from agent import contentieux_paquets5689 as paquets
        t = TC.Paquets('test_manifeste_complet_ouvrable_et_autorisation_sur_l_empreinte')
        t.setUp()
        self.addCleanup(t.doCleanups)
        annexe = t.fichier('/Dossiers/DEMO/annexe fictive KERVILAC.pdf', b'annexe fictive, version lue')
        p = t.paquet(annexes=[annexe])
        self.assertIn('annexe', {f['role'] for f in p['fichiers']})
        t.autoriser(p)
        self.assertTrue(paquets.exiger_autorisation(t.desk, p['id'], t.nc))
        t.nc.add(annexe, b'annexe fictive remplacee apres accord')
        with self.assertRaises(Stop) as refus:
            paquets.exiger_autorisation(t.desk, p['id'], t.nc)
        self.assertEqual(str(refus.exception), 'autorisation_absente_ou_perimee')
        vue = paquets.vue(t.desk, p['id'])
        self.assertEqual((vue['etat'], vue['autorisation']['etat']), ('invalide', 'invalidee'))
        with self.assertRaises(Stop):
            paquets.archive(t.desk, p['id'], TC.AVOCAT[0], t.nc)


DEMANDE = 'Rédige une assignation en référé-expertise (article 145) devant le président du tribunal judiciaire pour DURAND contre MARTIN'
DEFENSE = 'Analyse l’assignation reçue en référé expertise devant le tribunal judiciaire, en défense pour MARTIN'
SANS_ES = ' en anglais. Ne pas utiliser la fiscalité espagnole ni les CGV.'


def outil(code, *caps):
    return dict(qualified=True, enabled=True, read_only=True, zones=[code], caps=list(caps))


class Contentieux(DeuxCabinets):
    """Référé-expertise en demande, puis la même assignation analysée en défense, puis sortie en anglais : droit FR stable, deux livrables
    distincts, aucune source espagnole retenue (ni fiscale, ni autre), y compris quand la consigne écarte expressément l'Espagne."""

    def test_demande_puis_defense_puis_anglais(self):
        from agent import branchement56122 as B, cadrage56121 as C, selection_sources5697 as S
        from test_v56122_routage_branche import journal
        d = self.a
        demande = B.plan_travail(d, AVOCAT, 'redaction', 'DOS-001', DEMANDE)
        defense = B.plan_travail(d, AVOCAT, 'redaction', 'DOS-001', DEFENSE)
        self.assertEqual((demande['code'], defense['code']), ('FR', 'FR'))
        self.assertEqual((demande['tache'], defense['tache']), ('expertise', 'received'))
        self.assertNotEqual(demande['trame_id'], defense['trame_id'])
        lignes = journal(d)[-2:]
        self.assertEqual([x['tache'] for x in lignes], ['expertise', 'received'])
        self.assertEqual(len({x['trame'] for x in lignes}), 2)
        # Sortie en anglais : le droit applicable reste français.
        v = C.fonctionnement(d)['version']
        C.regler_fonctionnement(d, *ADMIN, {'langue': 'en', 'version': v})
        cadre = C.couches(d, tache='assignation')
        self.assertEqual(cadre['droit'], 'FR')
        anglais = B.plan_travail(d, AVOCAT, 'redaction', 'DOS-001', DEMANDE + SANS_ES)
        self.assertEqual((anglais['code'], anglais['tache']), ('FR', 'expertise'))
        self.assertEqual(S.choisir_famille(DEMANDE + SANS_ES, droit='FR')[:2], ('france', 'FR'))
        self.assertEqual(S.choisir_famille(DEFENSE + '. Ne pas utiliser la fiscalité espagnole.', droit='FR')[:2], ('france', 'FR'))
        # Avec des connecteurs espagnols branchés et qualifiés : jamais retenus pour ce dossier français.
        from agent.routage56122 import plan
        outils = {'openlegi': outil('FR', 'law'), 'jurisprudencia': outil('ES', 'case'), 'es_boe': outil('ES', 'law')}
        for consigne in (DEMANDE, DEMANDE + SANS_ES, DEFENSE):
            x = plan(consigne, cabinet='FR', strict=False, connected=True, tools=outils)
            self.assertEqual(x['code'], 'FR', consigne)
            self.assertFalse({'jurisprudencia', 'es_boe'} & set(x['providers']), (consigne, x['providers']))
            self.assertFalse([s for s in x['sources'] if 'BOE' in str(s.get('nom', '')) or 'Espa' in str(s.get('nom', ''))], x['sources'])


class Contrats(unittest.TestCase):
    """Côté acquéreur puis vendeur ; réserve confidentielle absente du courrier ; écart de prix expliqué. La correction de l'avocat
    préservée après une pièce corrigée est couverte par ``test_v56122_hv2`` (phrase validée en conflit, jamais remplacée d'office)."""

    def test_cote_acquereur_puis_vendeur_reserve_jamais_dans_le_courrier(self):
        import test_v56122_cj5 as T5
        from agent import playbook5689 as pb
        t = T5.RevueA4('test_message_acceptable_passe_et_repli_de_30_jours_bloque')
        t.setUp()
        self.addCleanup(t.doCleanups)
        m = t.mission()
        vue = T5.conseil.vue(t.desk, m['mission_id'], *T5.t89.AVOCAT)
        p = vue['revue']['propositions'][0]
        pb.decider_proposition(t.desk, p['id'], {'decision': 'accepter', 'revision': p['revision']}, *T5.t89.AVOCAT)
        revue = pb._revue(t.desk, m['mission_id'])
        out = pb.reporter_decisions(t.desk, m['mission_id'], {'revision': revue['revision']}, *T5.t89.AVOCAT, client=t.nc)
        message = ' '.join(T5.t89.verification5689.paragraphes(t.nc.files[T5.t89.liv.charger(t.desk, out['documents'][2])['path']]))
        for interdit in ('30 jours', 'Repli', 'dernier recours', 'confidentiel'):
            self.assertNotIn(interdit, message)
        # Côté vendeur : l'acceptation donnée côté acquéreur ne vaut plus ; rien n'est reporté.
        vendeur = pb.creer(t.desk, {'domaine': 'prestation', 'juridiction': 'France', 'cote': 'Vendeur ATLAS', 'regles': T5.REGLE_EXPORT}, *T5.t89.AVOCAT)
        pb.publier(t.desk, vendeur['id'], *T5.t89.AVOCAT)
        t.desk.db.execute("UPDATE missions_conseil5689 SET advised_side='Vendeur ATLAS' WHERE mission_id=?", (m['mission_id'],))
        t.desk.db.commit()
        revue = pb._revue(t.desk, m['mission_id'])
        out = pb.reporter_decisions(t.desk, m['mission_id'], {'revision': revue['revision']}, *T5.t89.AVOCAT, client=t.nc)
        self.assertEqual(out['documents'], [])
        self.assertEqual(pb.propositions(t.desk, revue['id'])[0]['state'], 'perimee')
        with self.assertRaisesRegex(Stop, 'donnee_interne_dans_le_message'):
            pb.controle_sortie(t.desk, {'playbook_id': t.playbook['id']}, [{'regle_cle': 'export', 'note_interne': '', 'ancre': T5.ATLAS[3]}],
                               'Nous pourrions accepter 30 jours en dernier recours.')

    def test_reserve_confidentielle_reperee_dans_un_projet_de_courrier(self):
        from agent import confronter56122 as R
        for phrase in ('Réserve confidentielle : ne pas descendre sous 950 000 €.', 'Plafond de négociation interne : 1 000 000 €.',
                       'Notre position de repli reste un paiement en deux fois.'):
            alertes, _ = R.analyser([dict(block_id='b0', text=phrase, simple=True)], '')
            self.assertEqual([a['titre'] for a in alertes], ['Mention interne possible'], phrase)
        alertes, _ = R.analyser([dict(block_id='b0', text='Le prix des titres est fixé à 980 000 €.', simple=True)], '')
        self.assertEqual(alertes, [])

    def test_ecart_de_prix_explique(self):
        from agent import controles56122 as K
        from test_v56122_cj5 import saisies
        r = K.controler_prix(saisies(), ajout_tresorerie=True)
        self.assertEqual((r['resultats']['expected'], r['resultats']['other'], r['resultats']['gap']), ('980000', '1040000', '60000'))
        self.assertTrue(r['questions'])
        self.assertTrue(any('cart' in str(x[0]) for x in r['lignes']), r['lignes'])
        corrige = K.controler_prix(saisies(dette_brute={'montant': '290000'}))
        self.assertEqual(corrige['resultats']['expected'], '950000')                  # dette corrigée de 30 000 € : prix 950 000 €


class ExploitationIA(DeuxCabinets):
    """Mode local, ChatGPT seul, pause et annulation pendant une file : aucun appel interdit, travaux libérés, reprise sans double production."""

    def regle(self, mode):
        from agent import politique5682 as POL
        self.a.setting(POL.KEY, dict(POL.defaults(), mode=mode, consentement=True))

    def test_mode_local_puis_chatgpt_seul(self):
        from agent import politique5682 as POL
        sd = self.a.c['state_dir']
        self.regle('local')
        POL.gate({'state_dir': sd, 'type': 'ollama'})
        for interdit in ({'type': 'openai', 'provider_id': 'openai'}, {'type': 'chatgpt', 'provider_id': 'chatgpt'}, {'type': 'mistral'}):
            with self.assertRaisesRegex(Stop, 'fournisseur_interdit_par_politique'):
                POL.gate(dict(interdit, state_dir=sd))
        self.regle('chatgpt')
        POL.gate({'state_dir': sd, 'type': 'chatgpt', 'provider_id': 'chatgpt'})
        for interdit in ({'type': 'ollama'}, {'type': 'openai', 'provider_id': 'openai'}, {'type': 'anthropic'}):
            with self.assertRaisesRegex(Stop, 'fournisseur_interdit_par_politique'):
                POL.gate(dict(interdit, state_dir=sd))
        # L'autre cabinet garde sa politique (aucune restriction posée chez lui).
        POL.gate({'state_dir': self.b.c['state_dir'], 'type': 'ollama'})

    def test_pause_annulation_puis_reprise_sans_double_production(self):
        from agent import arret5643
        d = self.a

        def statut(jid):
            return d.db.execute('SELECT status FROM jobs WHERE id=?', (jid,)).fetchone()[0]
        demandes = [{'matter': 'DOS-001', 'document_type': 'note', 'instruction': 'note fictive %d' % i} for i in range(3)]
        jobs = [d.enqueue('prepare_document_project', a, priority=0) for a in demandes]
        self.assertTrue(arret5643.pause_all(d, True)['paused'])
        with patch.object(d, 'perform', return_value={'message': 'simulation'}) as producteur:
            for _ in range(5):
                d.work_once()
        self.assertFalse(producteur.called)                                              # en pause : aucun appel, la demande attend
        self.assertEqual({statut(j) for j in jobs}, {'suspended'})
        self.assertEqual(d.cancel_job(jobs[1])['status'], 'cancelled')
        self.assertEqual(d.enqueue('prepare_document_project', demandes[0], priority=0), jobs[0])   # même demande : même travail
        arret5643.pause_all(d, False)
        self.assertEqual([statut(j) for j in jobs], ['pending', 'cancelled', 'pending'])
        with patch.object(d, 'perform', return_value={'message': 'simulation'}) as producteur:
            for _ in range(5):
                d.work_once()
        self.assertEqual(producteur.call_count, 2)                                       # chaque demande produite une seule fois
        self.assertEqual([statut(j) for j in jobs], ['done', 'cancelled', 'done'])
        arret5643.pause_all(d, True)
        arret5643.pause_all(d, False)
        self.assertEqual(statut(jobs[1]), 'cancelled')


if __name__ == '__main__':
    unittest.main()
