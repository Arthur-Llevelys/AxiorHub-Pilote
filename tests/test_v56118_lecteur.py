"""5.6.118, lot H (H1 et H3) : lecteur commun — carte « Informations à compléter » et « Pourquoi cette proposition ? ».

Services réels (``completer56118``, ``pourquoi56118``, ``relecture56100``/``56101``, ``questionnaire56117``, ``decision56109``,
``memoire5651``, ``citations56117``, ``assertions5689``) ; index des pièces réel (``DocumentIndex``) rempli de textes fictifs ; stockage et
conversion simulés (base du questionnaire 5.6.117). Aucun réseau, aucun modèle. Données fictives (DURAND, MARTIN, KERVILAC, ZORVAL, DOS-001,
example.test).
"""
import json
from pathlib import Path
import re
import socket
import unittest
from unittest.mock import patch
import uuid

import test_v56117_questionnaire as tq
from agent import assertions5689 as A, completer56118 as C, decision56109 as DQ, membres5650, memoire5651, pourquoi56118 as P
from agent import questionnaire56117 as Q, relecture56100 as rl
from agent.common import Stop, private_json
from agent.index import DocumentIndex

AVOCAT, ASSISTANT, ADMIN, MID = tq.AVOCAT, tq.ASSISTANT, tq.ADMIN, tq.MID
AUTRE = ('martin@example.test', 'avocat')
RESERVE = 'DOS-RES'
BASE = '/Dossiers/DEMO/'
CONTRAT = BASE + 'Contrat KERVILAC.pdf'
AVENANT = BASE + 'Avenant ZORVAL.docx'
SECRET = '/Dossiers/ZORVAL/Note confidentielle ZORVAL.pdf'
CLAUSE = 'En cas de changement de contrôle de la société KERVILAC, le contrat pourra être résilié par ZORVAL avec un préavis de trois mois.'
TEXTE_CONTRAT = ('[Page 1]\nContrat de distribution entre la société KERVILAC et la société ZORVAL.\nArticle 1 — Objet : distribution exclusive '
                 'des produits dans la région. Le contrat est conclu pour une durée de cinq ans à compter de sa signature.\n'
                 '[Page 2]\nArticle 7 — Changement de contrôle.\n' + CLAUSE + '\nArticle 8 — Prix : le prix annuel est de 120 000 euros hors taxes.\n')
TEXTE_AVENANT = 'Avenant n° 1 au contrat KERVILAC / ZORVAL.\nLes parties modifient l’article 8 conformément à l’annexe 2 ci-jointe.\n'
TEXTE_SECRET = '[Page 1]\nStratégie confidentielle de ZORVAL : renoncer à la clause pénale si la négociation aboutit avant mars.\n'
POURCENT = re.compile(r'\d\s*%')

_connect = socket.socket.connect


def _local_seulement(self, adresse, *a, **k):
    if isinstance(adresse, tuple) and adresse[0] in ('127.0.0.1', 'localhost'):
        return _connect(self, adresse, *a, **k)
    raise AssertionError('aucun appel réseau réel dans ces essais')


def setUpModule():
    global _p
    _p = patch.object(socket.socket, 'connect', _local_seulement)
    _p.start()


def tearDownModule():
    _p.stop()


def citation(extrait, document=CONTRAT, version='"v1"', page=None, **plus):
    return {'kind': 'document', 'path': document, 'etag': version, 'excerpt': extrait, **({'page': page} if page is not None else {}), **plus}


class Base(tq.Base):
    def setUp(self):
        super().setUp()
        self.addCleanup(membres5650.clear)
        matieres = self.f.matters + [{'id': RESERVE, 'client_name': 'Client ZORVAL', 'path': '/Dossiers/ZORVAL', 'references': [RESERVE],
                                      'aliases': [], 'correspondents': []}]
        private_json(self.f.matter_file, matieres)
        membres5650.set_reserve(self.f.c['state_dir'], RESERVE, ['titulaire@example.test'])
        (Path(self.f.c['state_dir']) / 'reports').mkdir(exist_ok=True)
        self.index = DocumentIndex(self.f.c['state_dir'])
        self.addCleanup(self.index.db.close)
        self.piece(MID, CONTRAT, TEXTE_CONTRAT, '"v1"')
        self.piece(MID, AVENANT, TEXTE_AVENANT, '"a1"')
        self.piece(RESERVE, SECRET, TEXTE_SECRET, '"s1"')
        A.ensure_schema(self.desk)
        DQ.ensure_schema(self.desk)
        self.k = 0

    def piece(self, mid, chemin, texte, etag):
        self.index.remove(mid, chemin)
        self.index.db.execute('INSERT INTO docs VALUES(?,?,?,?,?,?)', (mid, chemin, etag, '2026-11-20', texte, ''))
        self.index.db.commit()

    def proposition(self, sources, matter=MID, result=None):
        self.k += 1
        k = '%064x' % (0xbeef000 + self.k)
        cree = '2026-12-01T08:%02d:00+00:00' % self.k
        data = {'result': {'body': 'Bonjour,\nProjet de réponse.', 'requires_decision': True, 'limits': ['À relire.'], **(result or {})},
                'verification': None, 'matter': matter, 'matter_path': '', 'key': k, 'source_hash': 'h', 'created_at': cree,
                'recipients': ['client@example.test'], 'sources': sources}
        private_json(Path(self.f.c['state_dir']) / 'reports' / (k + '.json'), {'subject': 'Clause de changement de contrôle', 'sender': 'client@example.test',
                                                                                 'matter': matter, 'received_at': cree})
        self.desk.db.execute('INSERT OR REPLACE INTO manual_drafts VALUES(?,?,?)', (k, json.dumps(data), cree))
        self.desk.db.commit()
        rl.projeter_cle(self.desk, k)
        row = self.desk.db.execute('SELECT data FROM manual_drafts WHERE mail_key=?', (k,)).fetchone()
        return rl.id_proposition(k, json.loads(row[0]))

    def detail(self, ident, who=AVOCAT):
        return rl.detail(self.desk, who, ident, '/p')

    def version_txt(self, mid, chemin, texte):
        """Version de la mémoire typée (texte découpé en paragraphes « 1 », « 2 »…)."""
        return A.importer_version(self.desk, mid, chemin, texte.encode('utf-8'), etag='"t1"')

    def ecarter(self, mid, chemin):
        """L'avocat retire la pièce (même effet que ``assertions5689.retirer_source`` sur une version indexée)."""
        self.desk.db.execute("INSERT INTO source_versions5689(version_id,cabinet_id,matter,source_id,path,sha256,etat,importe_le) VALUES(?,?,?,?,?,?,'retiree',?)",
                             (uuid.uuid4().hex, 'cabinet', mid, 'src-' + uuid.uuid4().hex[:8], chemin, uuid.uuid4().hex, '2026-12-01T09:00:00+00:00'))
        self.desk.db.commit()


# ================================================================================================ H3 : « Pourquoi cette proposition ? »
class Pourquoi(Base):
    def test_H3_contrat_ferme_raison_de_la_table_passage_ouvrable(self):
        d = self.detail(self.proposition([{'id': 'incoming', 'title': 'Courriel reçu'}, citation(CLAUSE)]))
        p = d['pourquoi']
        self.assertEqual(tuple(p), P.CONTRAT)
        self.assertIn(p['raison'], P.RAISONS.values())
        self.assertEqual(p['decision_attendue'], P.DECISIONS['proposition'])
        self.assertEqual([x['libelle'] for x in p['elements']], ['Courriel reçu', 'Contrat KERVILAC.pdf'])
        passage = p['elements'][1]['passage']
        self.assertEqual((passage['emplacement'], passage['texte']), ('p. 2', CLAUSE))
        self.assertEqual(passage['ouvrir']['route'], 'm56117/citations/passage')
        self.assertEqual((passage['ouvrir']['d'], passage['ouvrir']['c']['document'], passage['ouvrir']['c']['page']), (MID, CONTRAT, 2))
        self.assertEqual(p['refusees'], 0)

    def test_H3_citation_d_un_autre_dossier_refusee_et_jamais_montree(self):
        secret = 'renoncer à la clause pénale si la négociation aboutit avant mars'
        v = self.version_txt(RESERVE, '/Dossiers/ZORVAL/Notes ZORVAL.txt', 'Notes internes ZORVAL : ' + secret + '.')
        sources = [citation(CLAUSE), citation(secret, document=SECRET, version='"s1"'),
                   {'source_id': v['source_id'], 'version_id': v['version_id'], 'sha256': v['sha256'], 'locator_kind': 'paragraph', 'locator': '1',
                    'extrait': secret}, {'kind': 'document', 'path': SECRET}]
        d = self.detail(self.proposition(sources))
        p = d['pourquoi']
        self.assertEqual([x['libelle'] for x in p['elements']], ['Contrat KERVILAC.pdf'])
        self.assertEqual(p['refusees'], 3)
        self.assertEqual(p['raison'], P.RAISONS['refusees'])
        brut = json.dumps(d, ensure_ascii=False)
        self.assertNotIn('clause pénale', brut)
        self.assertNotIn('Note confidentielle', brut)
        s = rl.section(self.desk, AVOCAT, d['id'], d['revision'], 'sources')     # même contrôle dans l'onglet Sources
        self.assertEqual((len(s['sources']), s['refusees']), (1, 3))
        self.assertNotIn('ZORVAL.pdf', json.dumps(s, ensure_ascii=False))
        # mutation : sans le contrôle du dossier dans l'index, la pièce d'un autre dossier serait citée
        with patch('agent.citations56117.document_indexe', lambda i, m, doc: (TEXTE_SECRET, '"s1"', '') if doc == SECRET else (TEXTE_CONTRAT, '"v1"', '')):
            fuite = self.detail(self.proposition([citation(secret, document=SECRET, version='"s1"')]))['pourquoi']
        self.assertEqual(fuite['refusees'], 0)

    def test_H3_page_sur_un_word_ou_page_inventee_refusee(self):
        v = self.version_txt(MID, BASE + 'Note DURAND.txt', 'Premier paragraphe de la note de DURAND sur la clause.\n\nSecond paragraphe sur le préavis de trois mois.')
        ref = {'source_id': v['source_id'], 'version_id': v['version_id'], 'sha256': v['sha256']}
        sources = [citation('conformément à l’annexe 2 ci-jointe', document=AVENANT, version='"a1"', page=2),   # Word : pas de page
                   citation(CLAUSE, page=7),                                                                      # page inexistante
                   citation(CLAUSE, page=1),                                                                      # mauvaise page
                   {**ref, 'locator_kind': 'pdf_page', 'locator': '1', 'extrait': 'Premier paragraphe'},          # page sur un texte
                   {**ref, 'locator_kind': 'paragraph', 'locator': '9', 'extrait': 'Premier paragraphe'},         # emplacement inventé
                   citation(CLAUSE, page=2),                                                                      # seule la bonne page passe
                   {**ref, 'locator_kind': 'paragraph', 'locator': '2', 'extrait': 'préavis de trois mois'}]
        p = self.detail(self.proposition(sources))['pourquoi']
        self.assertEqual(p['refusees'], 5)
        self.assertEqual([(x['libelle'], x['passage']['emplacement']) for x in p['elements']], [('Contrat KERVILAC.pdf', 'p. 2'), ('Note DURAND.txt', '§ 2')])
        self.assertEqual(p['elements'][1]['passage']['texte'], 'préavis de trois mois')
        self.assertNotIn('annexe 2', json.dumps(p, ensure_ascii=False))

    def test_H3_piece_ecartee_disparait_au_detail_suivant_et_au_rejeu_du_recu(self):
        ident = self.proposition([citation(CLAUSE)])
        d = self.detail(ident)
        self.assertEqual(len(d['pourquoi']['elements']), 1)
        commande = {'revision': d['revision'], 'corps': 'Bonjour,\nProjet relu.', 'cle': 'cle-118h-rejeu-0001'}
        recu = rl.commande(self.desk, AVOCAT, ident, 'enregistrer', dict(commande))
        self.ecarter(MID, CONTRAT)                     # pièce écartée par l'avocat après le rendu
        d2 = self.detail(ident)
        self.assertEqual((d2['pourquoi']['elements'], d2['pourquoi']['refusees']), ([], 1))
        self.assertNotIn('changement de contrôle de la société', json.dumps(d2, ensure_ascii=False))
        s = rl.section(self.desk, AVOCAT, d2['id'], d2['revision'], 'sources')
        self.assertEqual((s['sources'], s['refusees']), ([], 1))
        rejeu = rl.commande(self.desk, AVOCAT, ident, 'enregistrer', dict(commande))   # même clé, même demande : même reçu
        self.assertEqual(rejeu['revision'], recu['revision'])
        for r in (recu, rejeu):
            self.assertNotIn('pourquoi', r)
            self.assertNotIn('changement de contrôle de la société', json.dumps(r, ensure_ascii=False))
        stocke = self.desk.db.execute('SELECT recu FROM file56100_commandes WHERE cle=?', ('cle-118h-rejeu-0001',)).fetchone()[0]
        self.assertNotIn('KERVILAC', stocke)          # aucun passage dans le reçu gardé : rien à restituer d'une source retirée

    def test_H3_au_plus_cinq_elements_aucun_pourcentage_ni_raisonnement(self):
        extraits = ['Contrat de distribution entre la société KERVILAC', 'distribution exclusive des produits dans la région',
                    'conclu pour une durée de cinq ans', CLAUSE, 'le prix annuel est de 120 000 euros hors taxes', 'Article 7 — Changement de contrôle',
                    'à compter de sa signature']
        sources = [{'id': 'incoming', 'title': 'Courriel reçu', 'confidence': 0.87}]
        sources += [citation(x, score=0.93, thinking='RAISONNEMENT-SECRET du modèle') for x in extraits]
        sources.insert(1, {'id': 'incoming', 'title': 'Fiabilité 87 %'})
        d = self.detail(self.proposition(sources, result={'thinking': 'RAISONNEMENT-SECRET', 'confidence': 0.87}))
        p = d['pourquoi']
        self.assertLessEqual(len(p['elements']), 5)
        self.assertEqual(len(p['elements']), 5)
        brut = json.dumps(d, ensure_ascii=False)
        self.assertNotIn('RAISONNEMENT-SECRET', brut)
        self.assertNotIn('0.87', json.dumps(p))
        self.assertNotIn('0.93', json.dumps(p))
        self.assertFalse(POURCENT.search(p['raison']))
        self.assertFalse(any(POURCENT.search(x['libelle']) for x in p['elements']))
        self.assertNotRegex(json.dumps(p, ensure_ascii=False), r'thinking|confidence|score|probabilit')

    def test_H3_garde_du_contrat_ferme(self):
        g = P.garde({'raison': 'Je pense à 92 % que ce projet convient.', 'elements': [{'libelle': 'Pièce %d' % i, 'passage': None} for i in range(9)]
                     + [{'libelle': 'Confiance 80 %', 'passage': None}], 'regle': 'Score 70 %', 'manque': ['Taux 90 %', 'Adresse du client'],
                     'decision_attendue': 'Cliquez vite', 'refusees': 2, 'thinking': 'secret'})
        self.assertEqual(tuple(g), P.CONTRAT)
        self.assertEqual(g['raison'], P.RAISONS['traite'])      # texte libre refusé : phrase de la table
        self.assertEqual(len(g['elements']), 5)
        self.assertEqual((g['regle'], g['manque'], g['decision_attendue']), ('', ['Adresse du client'], P.DECISIONS['aucune']))
        passage = P.garde({'raison': P.RAISONS['proposition'], 'elements': [
            {'libelle': 'Contrat', 'passage': {'texte': 'Probabilité de succès : 75 %', 'emplacement': 'p. 1'}},
            {'libelle': 'Contrat', 'passage': {'texte': 'intérêts au taux de 5 % l’an', 'emplacement': 'p. 2'}}], 'refusees': 0})
        self.assertEqual([x['passage']['emplacement'] for x in passage['elements']], ['p. 2'])   # une confiance chiffrée n'est jamais montrée

    def test_H3_droits_du_dossier_relus_avant_tout_passage(self):
        p = P.construire(self.desk, AUTRE, {'type': 'proposition', 'etat': 'a_relire', 'dossier': RESERVE, 'actions': ['retenir'],
                                            'sources': [{'id': 'incoming', 'title': 'Courriel reçu'}, citation('Stratégie confidentielle de ZORVAL', document=SECRET, version='"s1"')]})
        self.assertEqual(([x['libelle'] for x in p['elements']], p['refusees']), (['Courriel reçu'], 1))
        self.assertNotIn('Stratégie', json.dumps(p, ensure_ascii=False))

    def test_H3_note_de_l_ia_passages_de_la_memoire_typee_relus(self):
        v = self.version_txt(MID, BASE + 'Conclusions MARTIN.txt', 'Les conclusions de MARTIN contestent la résiliation.\n\nElles invoquent un préavis insuffisant.')
        bon = {'source_id': v['source_id'], 'version_id': v['version_id'], 'sha256': v['sha256'], 'locator_kind': 'paragraph', 'locator': '2',
               'extrait': 'Elles invoquent un préavis insuffisant.'}
        faux = {**bon, 'sha256': 'f' * 64}
        p = P.construire(self.desk, AVOCAT, {'type': 'note_ia', 'etat': 'a_relire', 'dossier': MID, 'actions': ['valider'], 'passages': [bon, faux]})
        self.assertEqual(([x['libelle'] for x in p['elements']], p['refusees']), (['Conclusions MARTIN.txt'], 1))
        self.assertEqual(p['decision_attendue'], P.DECISIONS['note_ia'])


# ================================================================================================ H1 : « Informations à compléter »
class Completer(Base):
    def question(self, champ, who=AVOCAT, mission='mission-dos-001'):
        qid = uuid.uuid4().hex
        self.desk.db.execute("INSERT INTO decision_questions56109(id,mission,champ,revision,dossier,owner,question,options,version,etat,cree_le,maj_le) "
                             "VALUES(?,?,?,?,?,?,?,?,1,'ouverte',?,?)", (qid, mission, champ, '1', MID, who[0], DQ.QUESTIONS[champ],
                                                                         json.dumps([{'id': 'autre', 'libelle': 'Autre'}, {'id': 'inconnu', 'libelle': 'Je ne sais pas'}]),
                                                                         '2026-12-01', '2026-12-01'))
        self.desk.db.commit()
        return qid

    def carte(self, etape='devis', who=AVOCAT):
        return C.carte(self.desk, who, MID, etape)

    def cles(self, carte):
        return [c['cle'] for c in (carte or {}).get('champs', []) + (carte or {}).get('autres', [])]

    def poster(self, corps, who=AVOCAT):
        return self.appel('repondre', {'d': MID, 'cle': self.cle(), **corps}, who=who, module=C)

    def test_H1_champs_rattaches_aux_etapes(self):
        devis, recherche = self.carte('devis'), self.carte('recherche')
        self.assertIn('client_adresse', self.cles(devis))                  # adresse manquante : bloque le devis…
        adresse = next(c for c in devis['champs'] + devis['autres'] if c['cle'] == 'client_adresse')
        self.assertEqual((adresse['niveau'], adresse['niveau_libelle']), ('indispensable', 'Indispensable pour cette étape'))
        self.assertIn('Devis', adresse['etapes'])
        self.assertNotIn('Recherche', adresse['etapes'])
        self.assertNotIn('client_adresse', self.cles(recherche))           # … pas la recherche
        self.assertNotIn('client_adresse', self.cles(self.carte('courriel')))
        self.assertTrue(all(c['libre'] for c in devis['champs'] + devis['autres']))   # champ libre toujours présent

    def test_H1_trois_a_cinq_indispensables_d_abord_puis_le_reste_replie(self):
        carte = self.carte('convention')
        self.assertTrue(C.OUVERTS_MIN <= len(carte['champs']) <= C.OUVERTS_MAX)
        self.assertTrue(all(c['niveau'] == 'indispensable' for c in carte['champs']))
        self.assertGreater(carte['indispensables'], C.OUVERTS_MAX)
        niveaux = [c['niveau'] for c in carte['autres']]
        self.assertEqual(niveaux, sorted(niveaux, key=lambda n: n != 'indispensable'))   # indispensables restants, puis facultatifs
        self.assertIn('facultatif', niveaux)
        self.assertIsNone(self.carte('recherche'))             # seulement des champs facultatifs du questionnaire : pas de carte
        self.question('objectif')                               # une question ouverte, indispensable pour la recherche…
        petite = self.carte('recherche')                        # … puis des facultatifs, jusqu'à trois champs d'abord
        self.assertEqual([c['niveau'] for c in petite['champs']], ['indispensable', 'facultatif', 'facultatif'])
        self.assertEqual(petite['champs'][0]['cle'], 'objectif')

    def test_H1_contradiction_montree_avec_ses_alternatives_jamais_choisie(self):
        self.partie(nom='KERVILAC', role='client', type_personne='morale', siren='732829320', adresse='1 rue de la Paix, Valbrune')
        carte = self.carte('devis')
        nom = next(c for c in carte['champs'] + carte['autres'] if c['cle'] == 'client_nom')
        self.assertEqual(nom['etat'], 'contradiction')
        self.assertEqual({s['valeur'] for s in nom['suggestions']}, {'Client DEMO', 'KERVILAC'})
        self.assertTrue(all(s['sources'] for s in nom['suggestions']))     # chaque alternative avec sa source
        self.assertTrue(any('Parties du dossier' in ' '.join(s['sources']) for s in nom['suggestions']))
        self.assertEqual(Q.etat(self.desk, AVOCAT, MID)['champs'][0]['origine'], 'contradiction')   # rien n'est retenu d'office
        out = self.poster({'champ': 'client_nom', 'valeur': 'KERVILAC', 'version': nom['version'], 'etape': 'devis'})
        self.assertEqual(out['status'], '200 OK', out['body'])
        self.assertNotIn('client_nom', self.cles(out['json']['carte']))
        rep = Q._lire(self.desk, MID)['reponses']['client_nom']
        self.assertEqual((rep['valeur'], rep['portee'], rep['source']), ('KERVILAC', 'dossier', C.SOURCE))
        self.assertIn('Parties du dossier', rep['source_retenue'])

    def test_H1_donnee_confirmee_dans_un_module_non_redemandee_par_un_autre(self):
        q_client = self.question('identite_client')         # le nom du client est connu (fiche du dossier) : la question ciblée n'est pas posée
        q_juri = self.question('juridiction')
        memoire5651.open_gap(self.desk, MID, 'Adresse de facturation du client', 'Mission', steps=['devis'])
        memoire5651.open_gap(self.desk, MID, 'Juridiction compétente', 'Mission')
        carte = self.carte('devis')
        cles = self.cles(carte)
        self.assertNotIn('client_nom', cles)
        self.assertNotIn('identite_client', cles)
        self.assertEqual(cles.count('client_adresse'), 1)                   # lacune et question du questionnaire : une seule question
        self.assertIn('juridiction', cles)
        self.assertFalse(any(k.startswith('lacune:') for k in cles))
        # réponse à la question ciblée (module decision56109) : plus redemandée, ni par la lacune de la mémoire du dossier
        juri = next(c for c in carte['champs'] + carte['autres'] if c['cle'] == 'juridiction')
        self.assertEqual(juri['module'], 'decision')
        out = self.poster({'champ': 'juridiction', 'texte': 'Tribunal de commerce de Valbrune', 'version': juri['version'], 'etape': 'devis'})
        self.assertEqual(out['status'], '200 OK', out['body'])
        q = self.desk.db.execute('SELECT etat, reponse FROM decision_questions56109 WHERE id=?', (q_juri,)).fetchone()
        self.assertEqual((q['etat'], json.loads(q['reponse'])['portee']), ('repondue', 'dossier'))
        self.assertEqual([g['state'] for g in memoire5651.gaps(self.desk, MID, None) if 'Juridiction' in g['expected']], ['resolue'])
        self.assertNotIn('juridiction', self.cles(self.carte('recherche')))
        # réponse du questionnaire : la lacune rattachée est close, la donnée n'est plus demandée nulle part
        adresse = next(c for c in out['json']['carte']['champs'] + out['json']['carte']['autres'] if c['cle'] == 'client_adresse')
        out = self.poster({'champ': 'client_adresse', 'texte': '12 rue des Lilas, Valbrune', 'version': adresse['version'], 'etape': 'devis'})
        self.assertEqual(out['status'], '200 OK', out['body'])
        self.assertEqual(Q._lire(self.desk, MID)['reponses']['client_adresse']['valeur'], '12 rue des Lilas, Valbrune')
        self.assertEqual([g['state'] for g in memoire5651.gaps(self.desk, MID, None) if 'Adresse' in g['expected']], ['resolue'])
        for etape in C.ETAPES:
            self.assertNotIn('client_adresse', self.cles(self.carte(etape)))
        self.assertEqual(self.desk.db.execute('SELECT etat FROM decision_questions56109 WHERE id=?', (q_client,)).fetchone()['etat'], 'ouverte')
        journal = self.desk.db.execute('SELECT champ, module, portee, auteur, source, le FROM completer56118_reponses ORDER BY le').fetchall()
        self.assertEqual([(r['champ'], r['module'], r['portee'], r['auteur']) for r in journal],
                         [('juridiction', 'decision', 'dossier', AVOCAT[0]), ('client_adresse', 'questionnaire', 'dossier', AVOCAT[0])])
        self.assertTrue(all(r['le'] and r['source'] == C.SOURCE for r in journal))

    def test_H1_portee_cabinet_refusee_reponse_de_mission_jamais_regle_du_cabinet(self):
        from agent import cabinet_profile5689 as CP
        avant = json.dumps(CP.lire(self.desk), sort_keys=True)
        carte = self.carte('convention')
        cab = next(c for c in carte['champs'] + carte['autres'] if c['cle'] == 'cabinet_nom')
        refus = self.poster({'champ': 'cabinet_nom', 'texte': 'Cabinet ZORVAL Avocats', 'portee': 'cabinet', 'version': cab['version'], 'etape': 'convention'})
        self.assertEqual((refus['status'], refus['json']['error']), ('422 Unprocessable Entity', 'portee_refusee'))
        refus = self.poster({'champ': 'cabinet_nom', 'texte': 'Cabinet ZORVAL Avocats', 'portee': 'mission', 'version': cab['version'], 'etape': 'convention'})
        self.assertEqual(refus['json']['error'], 'mission_requise')
        self.assertNotIn('cabinet_nom', Q._lire(self.desk, MID)['reponses'])
        with self.assertRaises(Stop):   # le module propriétaire refuse aussi une portée « cabinet »
            Q.repondre(self.desk, AVOCAT, MID, {}, {'cabinet_nom': 'X'}, Q.etat(self.desk, AVOCAT, MID)['revision'], self.cle(), meta={'portee': 'cabinet'})
        ok = self.poster({'champ': 'cabinet_nom', 'texte': 'Cabinet ZORVAL Avocats', 'portee': 'mission', 'mission': 'conseil', 'version': cab['version'],
                          'etape': 'convention'})
        self.assertEqual(ok['status'], '200 OK', ok['body'])
        rep = Q._lire(self.desk, MID)['reponses']['cabinet_nom']
        self.assertEqual((rep['portee'], rep['mission'], rep['par']), ('mission', 'conseil', AVOCAT[0]))
        self.assertEqual(json.dumps(CP.lire(self.desk), sort_keys=True), avant)   # le profil du cabinet n'a pas bougé

    def test_H1_idempotence_revision_et_cles_hors_registre(self):
        carte = self.carte('devis')
        adresse = next(c for c in carte['champs'] + carte['autres'] if c['cle'] == 'client_adresse')
        corps = {'d': MID, 'cle': 'cle-118h-carte-0001', 'champ': 'client_adresse', 'texte': '3 rue Neuve, Valbrune', 'version': adresse['version'], 'etape': 'devis'}
        un = self.appel('repondre', dict(corps), module=C)
        deux = self.appel('repondre', dict(corps), module=C)
        self.assertEqual((un['status'], deux['status']), ('200 OK', '200 OK'))
        self.assertTrue(deux['json']['rejoue'])
        self.assertEqual(self.desk.db.execute('SELECT COUNT(*) FROM completer56118_reponses').fetchone()[0], 1)
        autre = self.appel('repondre', {**corps, 'texte': '4 rue Neuve, Valbrune'}, module=C)
        self.assertEqual((autre['status'], autre['json']['error']), ('409 Conflict', 'cle_reutilisee'))
        perime = self.poster({'champ': 'client_siren', 'texte': '732829320', 'version': 99, 'etape': 'convention'})
        self.assertEqual(perime['status'], '409 Conflict')
        inconnu = self.poster({'champ': 'champ_invente_par_le_modele', 'texte': 'x'})
        self.assertEqual(inconnu['json']['error'], 'champ_inconnu')
        demandables = self.cles(self.carte('devis'))
        self.assertEqual(C.valider_cles('["identite_client"]', demandables + ['client_nom']), ['client_nom'])   # alias : la clé du questionnaire
        for sortie in ('["formulaire_libre"]', '["client_adresse"]', '["prestation", "prestation"]', '{"cles": ["a","b","c","d","e","f"]}'):
            with self.assertRaises(Stop):
                C.valider_cles(sortie, demandables)
        carte = self.carte('devis')
        derniere = [c['cle'] for c in carte['champs'] + carte['autres'] if c['niveau'] == 'indispensable'][-1]
        ordre = C.carte(self.desk, AVOCAT, MID, 'devis', cles_proposees=[derniere])   # la clé choisie passe devant, rien d'autre ne change
        self.assertEqual(self.cles(ordre)[0], derniere)
        self.assertEqual(sorted(self.cles(ordre)), sorted(self.cles(carte)))

    def test_H1_lacune_sans_cle_du_registre_gardee_telle_quelle_et_close_par_la_carte(self):
        gid = memoire5651.open_gap(self.desk, MID, 'Numéro de sinistre chez l’assureur ZORVAL', 'Mission', blocking='engagement')
        # « bloque l'engagement » : indispensable pour le devis, jamais pour répondre à un courriel (cahier H1)
        devis = next(c for c in self.carte('devis')['champs'] if c['cle'] == 'lacune:' + gid)
        self.assertEqual(devis['niveau'], 'indispensable')
        carte = self.carte('courriel')
        lacune = next(c for c in carte['champs'] if c['cle'] == 'lacune:' + gid)
        self.assertEqual((lacune['niveau'], lacune['module'], lacune['suggestions'], lacune['libre']), ('facultatif', 'lacune', [], True))
        out = self.poster({'champ': lacune['cle'], 'texte': 'SIN-2026-0042', 'version': lacune['version'], 'etape': 'courriel'}, who=ASSISTANT)
        self.assertEqual(out['status'], '200 OK', out['body'])
        g = next(g for g in memoire5651.gaps(self.desk, MID, None) if g['id'] == gid)
        self.assertEqual((g['state'], g['answer']), ('resolue', 'SIN-2026-0042'))
        self.assertIsNone(out['json']['carte'])

    def test_H1_carte_dans_le_lecteur_et_dossier_reserve_neutre(self):
        ident = self.proposition([{'id': 'incoming', 'title': 'Courriel reçu'}])
        self.assertIsNone(self.detail(ident)['completer'])     # rien d'indispensable pour répondre au courriel : pas de carte
        self.question('objectif')                               # question ouverte par le classement : posée une fois, dans le lecteur
        d = self.detail(ident)
        self.assertEqual(d['completer']['etape'], 'courriel')
        self.assertEqual([c['cle'] for c in d['completer']['champs']][0], 'objectif')
        self.assertEqual(d['completer']['titre'], 'Informations à compléter')
        with self.assertRaises(Stop):
            C.carte(self.desk, AUTRE, RESERVE, 'devis')
        refus = self.appel('carte', args={'d': RESERVE, 'etape': 'devis'}, who=AUTRE, module=C)
        self.assertEqual(refus['status'], '404 Not Found')
        assistant = self.poster({'champ': 'client_adresse', 'texte': '3 rue Neuve', 'version': 0, 'etape': 'devis'}, who=ASSISTANT)
        self.assertEqual(assistant['status'], '403 Forbidden')   # questionnaire : avocat ou administrateur (rôle du module propriétaire)


if __name__ == '__main__':
    unittest.main()
