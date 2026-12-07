"""5.6.118 (décision de l'avocat du 2026-12-06) : le moteur local remplace Ollama, sur réglage, pour la vision et l'index de recherche.

A. Vision : case « lecture des images » cochée par défaut ; essai du moteur lancé d'office à la fin de l'installation (un échec est dit,
   l'installation reste réussie).
B. Index de recherche : réglage « Ollama | moteur local » (administrateur, audité, permis après un essai réussi des embeddings), nom de
   modèle distinct (``moteur_local/…``) pour ne jamais mélanger des vecteurs, ``Embedder`` sur ``/v1/embeddings`` (faux serveur de
   bouclage), refus d'une adresse non locale (rien n'est envoyé), vecteurs d'Ollama conservés, seconde instance de llama-server
   (``--embeddings``) démarrée, arrêtée et surveillée avec la première, avancement affiché sans écriture ni réseau.

Aucun service réel : faux serveurs de bouclage (``faux_moteur56118``) et faux binaire (``faux_llama_server56118``) sur les ports 8792 et
8793 (jamais 8797 ni 8888). Données fictives (DURAND, MARTIN, DOS-001, KERVILAC, example.test).
"""
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from faux_moteur56118 import FauxMoteur
import test_v56118_installation_moteur as TI
import test_v56118_moteur as TM
from agent import installation_moteur56118 as I
from agent import moteur56118 as M
from agent import pilote_moteur56118 as P
from agent import rag as R
from agent import vecteurs5680 as V
from agent.common import Stop
from agent.index import DocumentIndex, passages_sans_empreinte

ROOT = Path(__file__).resolve().parents[1]
PORT_PRINCIPAL = 8792
PORT_INDEX = 8793
MODELE_OLLAMA = 'qwen3-embedding:0.6b'
EMB_FICTIF = b'GGUF' + b'embeddings-fictifs-KERVILAC' * 3000
TEXTE = ('Conclusions fictives du dossier DOS-001 : DURAND contre MARTIN, bail commercial, clause résolutoire.\n' * 30)


class _Installation(TI.Base):
    """Banc d'installation du module voisin, sur d'autres ports (les modules d'essais tournent en parallèle)."""

    def setUp(self):
        super().setUp()
        g = dict(I.GGUF_EMBEDDINGS, fichier=('Qwen3-Embedding-0.6B-Q8_0.gguf', len(EMB_FICTIF), TI.sha(EMB_FICTIF)))
        for rustine in (patch.object(P, 'PORT', PORT_PRINCIPAL), patch.object(P, 'PORT_EMBEDDINGS', PORT_INDEX), patch.object(I, 'GGUF_EMBEDDINGS', g)):
            rustine.start()
            self.addCleanup(rustine.stop)
        self.fichiers['Qwen3-Embedding-0.6B-Q8_0.gguf'] = EMB_FICTIF

    def installer(self, vision=False, embeddings=False):
        statut, d = self.appel('installer', {'modele': 'qwen3.5-9b', 'confirme': '1', 'vision': vision, 'embeddings': embeddings})
        self.assertEqual(statut, '200 OK', d)
        self.desk.active_job_id = None
        with patch('urllib.request.urlopen', TI.Serveur(self.fichiers)):
            out = I.job(self.desk, {'modele': 'qwen3.5-9b', 'vision': vision, 'embeddings': embeddings, 'plateforme': self.plateforme, 'par': TI.ADMIN[0]})
        self.desk.db.execute("UPDATE jobs SET status='done' WHERE id=?", (d['job'],))
        self.desk.db.commit()
        return out

    def traces(self):
        return [json.loads(x) for x in self.trace.read_text(encoding='utf-8').splitlines()]


class A_Vision(_Installation):
    def test_case_vision_cochee_par_defaut_et_recapitulatif(self):
        html = M.section_html(self.desk, '/p', 'administrateur')
        self.assertIn('<input type="checkbox" name="vision" checked>', html)
        self.assertIn('<input type="checkbox" name="embeddings">', html)                         # index : option, non cochée d'office
        self.assertIn('Qwen3-Embedding-0.6B-Q8_0.gguf', html)
        r = I.recapitulatif(self.desk, 'qwen3.5-9b', True, True)
        self.assertEqual([x['nom'] for x in r['elements']][-2:], ['mmproj-F16.gguf', 'Qwen3-Embedding-0.6B-Q8_0.gguf'])

    def test_essai_lance_d_office_apres_l_installation(self):
        out = self.installer(vision=True)
        self.assertEqual(out['essai_erreur'], '')
        self.assertTrue(out['essai']['vision'])
        caps = {n: k for n, k, _t in M.capacites(self.desk.c)}
        self.assertNotIn('a_essayer', caps.values())                                              # l'écran ne reste pas « À vérifier »
        self.assertEqual(caps['Vision (images et pages jointes)'], 'ce_moteur')

    def test_echec_de_l_essai_dit_sans_faire_echouer_l_installation(self):
        with patch.object(M, 'essai', side_effect=Stop('moteur_local_injoignable')):
            out = self.installer()
        self.assertEqual((out['installe'], out['essai'], out['essai_erreur']), ('qwen3.5-9b', None, 'moteur_local_injoignable'))
        suivi = self.desk.settings(I.CLE_TRAVAIL)
        self.assertEqual((suivi['etat'], suivi['essai_erreur']), ('termine', 'moteur_local_injoignable'))
        html = M.section_html(self.desk, '/p', 'administrateur')
        self.assertIn('data-m118-essai="echec"', html)
        self.assertIn('l’essai automatique a échoué', html)
        self.assertIn('Essai automatique en échec', '\n'.join(I.journal_installation(self.desk)))
        self.assertEqual(P.etat(self.state)['etat'], 'en_marche')


class B_SecondeInstance(_Installation):
    def test_catalogue_epingle_et_notices(self):
        brut = (ROOT / 'agent' / 'installation_moteur56118.py').read_text(encoding='utf-8')
        for morceau in ("'depot': 'Qwen/Qwen3-Embedding-0.6B-GGUF'", "'revision': '370f27d7550e0def9b39c1f16d3fbaa13aa67728'",
                        "('Qwen3-Embedding-0.6B-Q8_0.gguf', 639150592, '06507c7b42688469c4e7298b0a1e16deff06caf291cf0a5b278c308249c3e439')"):
            self.assertIn(morceau, brut)
        self.assertNotIn(P.PORT_EMBEDDINGS, (8888, 8797, 8799, 8795))
        self.assertNotIn(8889, (8888, 8797, 8799, 8795))
        avis = (ROOT / 'THIRD_PARTY_NOTICES.md').read_text(encoding='utf-8')
        self.assertIn('Qwen/Qwen3-Embedding-0.6B-GGUF révision 370f27d', avis)
        sbom = json.loads((ROOT / 'SBOM.cdx.json').read_text(encoding='utf-8'))
        comp = [c for c in sbom['components'] if c.get('name', '').startswith('Qwen/Qwen3-Embedding-0.6B-GGUF')]
        self.assertEqual(comp[0]['hashes'][0]['content'], '06507c7b42688469c4e7298b0a1e16deff06caf291cf0a5b278c308249c3e439')
        el = I.elements('qwen3.5-9b', False, 'linux-x64', True)[-1]
        self.assertTrue(I._hote_permis(el['url'], el['hotes']))
        self.assertIn('/Qwen/Qwen3-Embedding-0.6B-GGUF/resolve/370f27d7550e0def9b39c1f16d3fbaa13aa67728/', el['url'])

    def test_empreinte_fausse_index_jamais_garde(self):
        self.fichiers['Qwen3-Embedding-0.6B-Q8_0.gguf'] = EMB_FICTIF[:-1] + b'X'
        with self.assertRaises(Stop) as ex:
            self.installer(embeddings=True)
        self.assertEqual(str(ex.exception), 'empreinte_moteur_differente')
        self.assertFalse((self.rac() / 'modeles' / 'embeddings' / 'Qwen3-Embedding-0.6B-Q8_0.gguf').exists())

    def test_seconde_instance_demarree_essayee_reglee_puis_desinstallee(self):
        out = self.installer(embeddings=True)
        self.assertEqual(out['essai_erreur'], '')
        self.assertTrue(out['essai']['embeddings'])                                               # essai sur la seconde instance
        cle = self.secret()
        traces = self.traces()
        index = [t for t in traces if '--embeddings' in t['argv']]
        principal = [t for t in traces if '--embeddings' not in t['argv']]
        self.assertTrue(index and principal)
        argv = index[-1]['argv']
        for option in ('--port', str(PORT_INDEX), '--pooling', 'last', '--host', '127.0.0.1', '--offline', '--no-webui', '--alias', 'Qwen3-Embedding-0.6B-Q8_0'):
            self.assertIn(option, argv)
        self.assertNotIn('--api-key', argv)
        self.assertNotIn(cle, ' '.join(argv))
        self.assertTrue(index[-1]['cle_presente'])
        self.assertIn(str(PORT_PRINCIPAL), principal[-1]['argv'])
        f = M.fournisseur(self.desk.c)
        self.assertEqual(f['embeddings'], {'url': 'http://127.0.0.1:%d' % PORT_INDEX, 'modele': 'Qwen3-Embedding-0.6B-Q8_0'})
        self.assertEqual(f['essai']['embeddings_modele'], 'Qwen3-Embedding-0.6B-Q8_0')
        e = P.etat(self.state)
        self.assertEqual((e['etat'], e['embeddings']['etat'], e['embeddings']['port']), ('en_marche', 'en_marche', PORT_INDEX))
        html = M.section_html(self.desk, '/p', 'administrateur')
        self.assertIn('data-m118-processus-index="en_marche"', html)
        # arrêt et démarrage : les deux instances ensemble
        P.arreter(self.state)
        self.assertEqual((P.processus(self.state)[0], P.processus(self.state, 'embeddings')[0]), (0, 0))
        out = P.demarrer(self.state)
        self.assertTrue(out['pid'] and out['embeddings']['pid'])
        P.attendre_pret(self.state, delai=30)
        P.attendre_pret(self.state, delai=30, instance='embeddings')
        # superviseur : l'index arrêté seul est relancé, le moteur principal n'est pas touché
        pid = P.processus(self.state)[0]
        P._terminer(self.state, P.processus(self.state, 'embeddings')[0], 'embeddings')
        self.assertEqual(P.surveiller(str(self.config)), pid)
        self.assertTrue(P.processus(self.state, 'embeddings')[0])
        # réglage de l'index, puis Embedder sur la seconde instance
        statut, d = self.appel('index', {'moteur': M.ID})
        self.assertEqual(statut, '200 OK', d)
        self.assertEqual(R.modele_effectif({'embedding_model': MODELE_OLLAMA}, self.state), 'moteur_local/Qwen3-Embedding-0.6B-Q8_0')
        P.attendre_pret(self.state, delai=30, instance='embeddings')
        emb = R.Embedder({'url': 'http://127.0.0.1:9'}, {'enabled': True, 'embedding_model': MODELE_OLLAMA}, self.state)
        self.assertEqual(len(emb.embed(['Texte fictif DOS-001', 'Texte fictif KERVILAC'])), 2)
        # désinstallation : index rendu à Ollama, aucun vecteur supprimé
        statut, d = self.appel('desinstaller', {'confirme': '1'})
        self.assertEqual(statut, '200 OK', d)
        self.assertEqual(M.index_reglage(self.state)['moteur'], 'ollama')
        self.assertEqual((P.processus(self.state)[0], P.processus(self.state, 'embeddings')[0]), (0, 0))
        self.assertTrue((self.rac() / 'modeles' / 'embeddings' / 'Qwen3-Embedding-0.6B-Q8_0.gguf').is_file())   # modèles gardés (case non cochée)

    def test_installation_sans_index_rend_l_index_a_ollama(self):
        self.installer(embeddings=True)
        statut, d = self.appel('index', {'moteur': M.ID})
        self.assertEqual(statut, '200 OK', d)
        self.installer(embeddings=False)
        self.assertEqual(M.index_reglage(self.state)['moteur'], 'ollama')
        self.assertEqual(M.fournisseur(self.desk.c)['embeddings']['url'], '')
        self.assertNotIn('embeddings', P.etat(self.state))
        self.assertEqual(M.index_possible(self.desk.c), (False, 'moteur_index_poste_sans_instance'))


class C_Reglage(TM.Base):
    """Réglage de l'index et ``Embedder`` sur un faux moteur compatible OpenAI (bouclage)."""

    def setUp(self):
        super().setUp()
        self.state = self.desk.c['state_dir']
        self.rag = {'enabled': True, 'embedding_model': MODELE_OLLAMA, 'embedding_chunks_per_run': 50}

    def indexer(self):
        idx = DocumentIndex(self.state, self.rag, self.desk.c['ollama'])
        self.addCleanup(idx.db.close)
        idx.put_source('DOS-001', 'Conclusions/DURAND.txt', TEXTE, 'etag-1')
        rangs = idx.db.execute('SELECT matter,source_id,chunk_no FROM knowledge_chunks').fetchall()
        for m, s, c in rangs:                                                                       # vecteurs déjà calculés par Ollama
            idx.db.execute('INSERT INTO knowledge_embeddings VALUES(?,?,?,?,?)', (m, s, c, MODELE_OLLAMA, json.dumps([0.5] * 16)))
        idx.db.commit()
        return idx, len(rangs)

    def compter(self, idx, modele):
        return idx.db.execute('SELECT COUNT(*) FROM knowledge_embeddings WHERE model=?', (modele,)).fetchone()[0]

    def test_reglage_reserve_audite_et_exige_un_essai(self):
        statut, d = self.appel('index', {'moteur': M.ID})
        self.assertEqual(d['error'], 'moteur_non_regle')
        self.regler()
        statut, d = self.appel('index', {'moteur': M.ID})
        self.assertEqual((statut, d['error']), ('422 Unprocessable Entity', 'moteur_index_essai_requis'))
        self.assertIn('Essayer le moteur', d['message'])
        self.assertIn('data-m118-index-motif="moteur_index_essai_requis"', M.section_html(self.desk, '/p', 'administrateur'))
        self.essayer()
        statut, d = self.appel('index', {'moteur': M.ID}, who=TM.AVOCAT)
        self.assertEqual(statut, '403 Forbidden')
        statut, d = self.appel('index', {'moteur': 'zorval'})
        self.assertEqual(d['error'], 'moteur_index_invalide')
        statut, d = self.appel('index', {'moteur': M.ID, 'version': 7})
        self.assertEqual(statut, '409 Conflict')
        statut, d = self.appel('index', {'moteur': M.ID, 'version': 0})
        self.assertEqual(statut, '200 OK', d)
        for morceau in ('tâche de fond', 'plein texte', 'conservés'):
            self.assertIn(morceau, d['message'])
        audit = [json.loads(r[0]) for r in self.rangs("SELECT data FROM audit WHERE action='moteur56118_index'")]
        self.assertEqual((audit[-1]['avant'], audit[-1]['apres'], audit[-1]['modele'], audit[-1]['vecteurs_supprimes']), ('ollama', M.ID, TM.MODELE, 0))
        self.assertNotIn(TM.CLE, json.dumps([tuple(r) for r in self.rangs('SELECT * FROM audit')], default=str))

    def test_essai_sans_embeddings_refuse_le_reglage(self):
        self.moteur.embeddings = False
        self.regler()
        self.essayer()
        statut, d = self.appel('index', {'moteur': M.ID})
        self.assertEqual(d['error'], 'moteur_index_essai_requis')
        self.assertEqual(M.index_reglage(self.state)['moteur'], 'ollama')

    def test_nom_de_modele_distinct_partout(self):
        self.regler()
        self.essayer()
        self.assertEqual(R.modele_effectif(self.rag, self.state), MODELE_OLLAMA)
        self.appel('index', {'moteur': M.ID})
        nom = R.modele_effectif(self.rag, self.state)
        self.assertEqual(nom, M.PREFIXE_INDEX + TM.MODELE)
        self.assertNotEqual(nom, MODELE_OLLAMA)
        idx, _n = self.indexer()
        self.assertEqual(idx.modele_embeddings(), nom)
        qdrant = dict(self.rag, qdrant_url='http://127.0.0.1:9')
        self.assertEqual(V.Store(qdrant, self.state).model, nom)
        self.assertNotEqual(V.collection_name(nom), V.collection_name(MODELE_OLLAMA))
        self.assertEqual(V.Store(qdrant).model, MODELE_OLLAMA)                                    # sans dossier d'état : réglage inconnu → Ollama
        # une seule fonction donne le nom : aucun module de l'index ne relit ``embedding_model`` lui-même
        for fichier in ('index.py', 'vecteurs5680.py'):
            self.assertNotIn(".get('embedding_model','qwen3-embedding:0.6b')", (ROOT / 'agent' / fichier).read_text(encoding='utf-8').replace(' ', ''), fichier)

    def test_embedder_openai_vecteurs_ollama_conserves_puis_retour_gratuit(self):
        self.regler()
        self.essayer()
        idx, n = self.indexer()
        self.assertEqual(passages_sans_empreinte(self.state, MODELE_OLLAMA), 0)
        self.appel('index', {'moteur': M.ID})
        nom = M.PREFIXE_INDEX + TM.MODELE
        self.assertEqual(passages_sans_empreinte(self.state, nom), n)
        caps = {c[0]: c for c in M.capacites(self.desk.c)}
        ligne = caps['Embeddings de la recherche dans les documents']
        self.assertEqual(ligne[1], 'ce_moteur')
        self.assertIn('%d passage(s) restant(s)' % n, ligne[2])
        self.moteur.journal.clear()
        out = idx.ensure_embeddings('DOS-001')
        self.assertEqual((out['created'], out['pending'], out['error']), (n, 0, ''))
        self.assertEqual(self.compter(idx, nom), n)
        self.assertEqual(self.compter(idx, MODELE_OLLAMA), n)                                       # rien de supprimé
        requetes = [(p, c, a) for _m, p, c, a in self.moteur.journal]
        self.assertTrue(requetes and all(p == '/v1/embeddings' and a for p, _c, a in requetes))   # clé « Bearer » du coffre
        corps = requetes[0][1]
        self.assertEqual(corps['model'], TM.MODELE)
        self.assertIsInstance(corps['input'], list)
        vecteurs = [json.loads(r[0]) for r in idx.db.execute('SELECT vector FROM knowledge_embeddings WHERE model=? ORDER BY chunk_no', (nom,))]
        self.assertTrue(all(len(v) == 64 for v in vecteurs))
        self.assertNotEqual(vecteurs[0], [0.5] * 16)
        self.assertEqual(passages_sans_empreinte(self.state, nom), 0)
        self.assertIn('à jour', {c[0]: c for c in M.capacites(self.desk.c)}['Embeddings de la recherche dans les documents'][2])
        q, erreur = idx.query_vector(['bail commercial'])
        self.assertEqual((len(q), erreur), (64, ''))
        rangs, _err = idx.ranked_chunks('DOS-001', ['clause résolutoire'])
        self.assertTrue(rangs)
        # retour à Ollama : ses vecteurs servent tels quels, rien à recalculer ; ceux du moteur restent
        statut, d = self.appel('index', {'moteur': 'ollama'})
        self.assertEqual(statut, '200 OK', d)
        self.assertEqual(idx.modele_embeddings(), MODELE_OLLAMA)
        self.assertEqual(passages_sans_empreinte(self.state, MODELE_OLLAMA), 0)
        self.assertEqual((self.compter(idx, MODELE_OLLAMA), self.compter(idx, nom)), (n, n))
        self.assertEqual({c[0]: c for c in M.capacites(self.desk.c)}['Embeddings de la recherche dans les documents'][1], 'ollama')

    def test_affichage_sans_ecriture_ni_reseau(self):
        self.regler()
        self.essayer()
        self.indexer()
        self.appel('index', {'moteur': M.ID})
        self.moteur.journal.clear()
        avant = (Path(self.state) / 'documents.sqlite3').stat().st_mtime_ns
        html = M.section_html(self.desk, '/p', 'administrateur')
        self.assertIn('data-m118-index="moteur_local"', html)
        self.assertIn('passage(s) restant(s)', html)
        self.assertEqual(self.moteur.journal, [])
        self.assertEqual((Path(self.state) / 'documents.sqlite3').stat().st_mtime_ns, avant)
        src = (ROOT / 'agent' / 'index.py').read_text(encoding='utf-8')
        fonction = src[src.index('def passages_sans_empreinte'):]
        self.assertIn("mode=ro", fonction)
        self.assertIn('sqlite3.connect(', fonction)

    def test_adresse_non_locale_refusee_rien_n_est_envoye(self):
        self.regler()
        self.essayer()
        self.appel('index', {'moteur': M.ID})
        f = dict(M.fournisseur(self.desk.c))
        f['url'] = 'https://moteur.example.test'
        self.desk.setting(M.CLE_FOURNISSEUR, f)
        self.moteur.journal.clear()
        with self.assertRaises(Stop) as ex:
            R.Embedder(self.desk.c['ollama'], self.rag, self.state)
        self.assertEqual(str(ex.exception), 'moteur_local_adresse_non_locale')
        idx, _n = self.indexer()
        out = idx.ensure_embeddings('DOS-001')
        self.assertEqual((out['created'], out['error']), (0, 'moteur_local_adresse_non_locale'))
        self.assertEqual(idx.query_vector(['bail'])[1], 'moteur_local_adresse_non_locale')
        self.assertEqual(self.moteur.journal, [])
        # adresse redevenue locale, mais connexion devenue publique entre la construction et l'envoi : refus au moment de l'envoi
        f['url'] = self.moteur.url
        self.desk.setting(M.CLE_FOURNISSEUR, f)
        emb = R.Embedder(self.desk.c['ollama'], self.rag, self.state)
        emb.moteur = dict(emb.moteur, url='http://8.8.8.8:8888')
        with self.assertRaises(Stop) as ex:
            emb.embed(['Texte fictif DURAND'])
        self.assertEqual(str(ex.exception), 'moteur_local_adresse_non_locale')
        self.assertEqual(self.moteur.journal, [])

    def test_mode_local_strict_et_politique_inchanges(self):
        self.regler()
        self.essayer()
        self.appel('index', {'moteur': M.ID})
        appels = []
        from agent import data_policy5689
        vrai = data_policy5689.exiger

        def espion(config, outil, destination, **options):
            appels.append((outil, destination, options.get('local'), options.get('finalite')))
            return vrai(config, outil, destination, **options)
        with patch.object(data_policy5689, 'exiger', espion):
            R.Embedder(self.desk.c['ollama'], self.rag, self.state).embed(['Texte fictif MARTIN'])
        self.assertEqual(appels, [('embeddings', M.ID, True, 'index')])
        with patch.object(data_policy5689, 'exiger', side_effect=Stop('politique_illisible')):
            with self.assertRaises(Stop):
                R.Embedder(self.desk.c['ollama'], self.rag, self.state).embed(['Texte fictif MARTIN'])
        with patch('agent.arret5643.reason_to_stop', return_value='pause_generale'):
            with self.assertRaises(Stop):
                R.Embedder(self.desk.c['ollama'], self.rag, self.state).embed(['Texte fictif MARTIN'])

    def test_vecteurs_invalides_refuses(self):
        self.regler()
        self.essayer()
        self.appel('index', {'moteur': M.ID})
        emb = R.Embedder(self.desk.c['ollama'], self.rag, self.state)
        for reponse in ({'data': []}, {'data': [{'index': 0, 'embedding': [1.0] * 4}]}, {'data': [{'index': 0, 'embedding': ['x'] * 32}]}, {'rien': 1}):
            with patch.object(emb.http, 'json', return_value=reponse):
                with self.assertRaises(Stop) as ex:
                    emb.embed(['Texte fictif DURAND'])
            self.assertEqual(str(ex.exception), 'embeddings_invalides')

    def test_serveur_permis_apres_essai_sans_installation(self):
        self.desk.c['moteur56118_version'] = 'serveur'
        self.regler(famille='unsloth', modele_embeddings='Qwen3-Embedding-0.6B')
        self.moteur.modeles.append('Qwen3-Embedding-0.6B')
        self.essayer()
        self.assertEqual(M.fournisseur(self.desk.c)['essai']['embeddings_modele'], 'Qwen3-Embedding-0.6B')
        statut, d = self.appel('index', {'moteur': M.ID})
        self.assertEqual(statut, '200 OK', d)
        self.assertEqual(R.modele_effectif(self.rag, self.state), 'moteur_local/Qwen3-Embedding-0.6B')
        # changer de modèle d'embeddings impose un nouvel essai
        self.regler(famille='unsloth', modele_embeddings='autre-modele')
        self.assertEqual(M.index_possible(self.desk.c), (False, 'moteur_index_essai_requis'))

    def test_textes_traduits(self):
        from agent import ecrans5632 as E
        from test_v56107_langues import reste_francais, visibles
        pages = [M.section_html(self.desk, '/p', 'administrateur')]
        self.regler()
        self.essayer()
        idx, _n = self.indexer()
        pages.append(M.section_html(self.desk, '/p', 'administrateur'))
        self.appel('index', {'moteur': M.ID})
        pages.append(M.section_html(self.desk, '/p', 'administrateur'))
        idx.ensure_embeddings('DOS-001')
        pages.append(M.section_html(self.desk, '/p', 'administrateur'))
        textes = [M.MESSAGES[k] for k in ('moteur_index_invalide', 'moteur_index_essai_requis', 'moteur_index_poste_sans_instance')] + [
            I.MESSAGES['moteur_index_non_installe'], I.MESSAGES['moteur_port_occupe_index'], self.appel('index', {'moteur': 'ollama'})[1]['message'],
            self.appel('index', {'moteur': M.ID})[1]['message']]
        for lang in ('en', 'de', 'es'):
            table = E.dictionary(lang)
            for page in pages:
                self.assertEqual(reste_francais(visibles(E.translate_html(page, lang))), [], lang)
            for texte in textes:
                self.assertIsNotNone(E.phrase(texte, table), (lang, texte))
        self.assertEqual(E.translate_html(pages[0], 'fr'), pages[0])


class D_Installation_traduite(_Installation):
    def test_installation_traduite(self):
        from agent import ecrans5632 as E
        from test_v56107_langues import reste_francais, visibles
        with patch.object(M, 'essai', side_effect=Stop('moteur_local_injoignable')):
            self.installer(embeddings=True)
        pages = [M.section_html(self.desk, '/p', 'administrateur')]
        for lang in ('en', 'de', 'es'):
            for page in pages:
                self.assertEqual(reste_francais(visibles(E.translate_html(page, lang))), [], lang)


if __name__ == '__main__':
    unittest.main()
