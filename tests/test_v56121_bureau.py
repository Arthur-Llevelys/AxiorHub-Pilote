"""5.6.121 (lot PB, § 10.00 et § 10.4) : « Aujourd'hui », bureau de l'avocat (``bureau56121``, ``aujourdhui56121``).

- « Confiez un travail » : champ unique en tête d'Essentiel ; intention reconnue par le code ; point d'appel par intention (lot PC) ; voie par
  défaut : moteur des missions ; précision demandée (dossier) ; plan sur demande ; sans IA prête : le champ le dit, la marche à suivre suit.
- Trois listes À décider · À relire · Terminé, « Ma journée » en une ligne ; chaque ligne est une carte qui ouvre directement ; douze éléments
  cliquables au plus dans le bureau, en plus de la barre des quatre routines (5.6.132).
- « Terminé » seulement avec preuve : livrable présent, réouvert, au bon endroit (registre des dossiers) ; sinon « Terminé, à vérifier ».

Données fictives (DURAND, MARTIN…, DOS-001…, example.test) ; aucun réseau ; tout appel au modèle fait échouer (classe ``Cabinet``).
Le rendu réel (1366 × 768 sans défilement, < 300 ms, ouverture directe avec zoom, « moins d'animations ») est vérifié par les parcours P121u et
P121b2 de ``scripts/parcours-navigateur.py``.
"""
from datetime import datetime, timedelta, timezone
import json
import re
import unittest
from unittest.mock import patch

from dates_relatives import jour
from test_v5695_aujourdhui import MESURE
from test_v5696_accueil import AVOCATE, Base
from test_v56121_aujourdhui import essentiel
from agent import bureau56121 as b
from agent.common import Stop

AUTRE = 'collaborateur@example.test'


def carte(html, ident):
    m = re.search(r'<section class="u121-carte" id="u121-%s".*?</section>' % ident, html, re.S)
    return m.group(0) if m else ''


def iso(delta_jours=0):
    return (datetime.now(timezone.utc) - timedelta(days=delta_jours)).isoformat()


class Semis(Base):
    def livrable(self, ident, matter='DOS-001', chemin=None, revue='reviewed', production='verified', controle=True, jours=1, titre=None):
        """Livrable du registre commun ; ``controle`` : preuve de réouverture (contrôle ``storage.file`` réussi pour cette version)."""
        quand = iso(jours)
        chemin = chemin if chemin is not None else '/Dossiers/%s/PROJETS/%s.docx' % (matter, ident)
        self.d.db.execute('INSERT INTO prepared_items5689(id,document_id,version_id,matter_id,kind,title,path,sha256,source_service,source_object_id,source_version,'
                          'production_state,review_state,source_at,created,updated) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                          (ident, 'doc-' + ident, 'sha256:' + ident, matter, 'contrat', titre or 'Contrat fictif ' + ident, chemin, 'a' * 64, 'docrequest520', 'req-' + ident, '1',
                           production, revue, quand, quand, quand))
        if controle:
            from agent import verification5689
            verification5689.schema(self.d)
            self.d.db.execute("INSERT INTO document_checks5689(document_id,version_id,check_id,item_id,domain,state,evidence_ref,depends,checked_at) "
                              "VALUES(?,?,'storage.file',?,'storage','passed','sha256:x','stockage',?)", ('doc-' + ident, 'sha256:' + ident, ident, quand))
        self.d.db.commit()

    def mission(self, ident, kind='document', ref='', matter='DOS-001', statut='done', owner=AVOCATE, instruction='Prépare le contrat fictif'):
        from agent import missions567
        missions567.ensure_schema(self.d)
        cur = self.d.db.execute('INSERT INTO jobs(kind,args,status,created) VALUES(?,?,?,?)', ('document', '{}', statut, iso()))
        self.d.db.execute('INSERT INTO missions_v567(id,owner,request_key,fingerprint,instruction,matter,kind,state,context,plan,exceptions,job_id,ref,created,updated) '
                          'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)', (ident, owner, 'cle-' + ident, 'x', instruction, matter, kind, 'creating', '{}', '{}', '[]',
                                                                   cur.lastrowid, ref, iso(), iso()))
        self.d.db.commit()


# ====================================================================================== PB1 et PB2 : trois listes, ouverture directe
class Listes(Semis):
    def test_trois_listes_et_ma_journee_en_une_ligne(self):
        for n in range(4):
            MESURE.echeance(self.d, 'pb-ech-%d' % n, 'DOS-00%d' % (n + 1), jour(n).isoformat(), 'confirmee')
        MESURE.prepare(self.d, 'pb-doc', 'Projet fictif à relire', 'contrat', 'DOS-001')
        self.livrable('pb-fini')
        html = essentiel(self.page(AVOCATE, 'avocat'))
        self.assertEqual(re.findall(r'data-u121-carte="([a-z]+)"', html), ['decider', 'relire', 'termine'])
        journee = re.search(r'<p class="u121-journee" id="u121-journee".*?</p>', html, re.S).group(0)
        self.assertIn('Ma journée', journee)
        self.assertIn('1 échéance confirmée aujourd’hui', journee)
        self.assertLess(html.index('u121-journee'), html.index('u121-cartes'))                  # ligne discrète AU-DESSUS des listes
        decider = carte(html, 'decider')
        self.assertEqual(decider.count('class="u121-ligne"'), b.LIGNES['decider'])
        self.assertIn('et 2 de plus dans « Tout voir »', decider)                                # la suite : texte, pas un lien de plus
        self.assertNotIn('<footer', decider)

    def test_chaque_ligne_ouvre_directement(self):
        MESURE.echeance(self.d, 'pb-e1', 'DOS-002', jour(2).isoformat(), 'confirmee')
        MESURE.prepare(self.d, 'pb-doc', 'Projet fictif à relire', 'contrat', 'DOS-001')
        self.livrable('pb-fini')
        self.d.db.commit()
        html = essentiel(self.page(AVOCATE, 'avocat'))
        for ident, nature in (('decider', 'echeance'), ('relire', 'document'), ('termine', 'document')):
            c = carte(html, ident)
            lien = re.search(r'<a class="u121-element" href="([^"]+)"([^>]*)>', c)
            self.assertTrue(lien, ident)
            self.assertIn('data-u121-ouvrir', lien.group(2), ident)
            self.assertIn('data-f96-action="%s"' % nature, lien.group(2), ident)                 # même fenêtre de travail que le rang
        self.assertIn('data-f96-cle="pb-fini"', carte(html, 'termine'))
        self.assertIn('href="/p/livrables/pb-fini"', carte(html, 'termine'))
        self.assertNotIn('Relire (', html)                                                        # plus seulement « Relire (n) » vers /a-relire

    def test_douze_elements_cliquables_au_plus(self):
        for n in range(6):
            MESURE.echeance(self.d, 'pb-c-%d' % n, 'DOS-00%d' % (n % 6 + 1), jour(n).isoformat(), 'confirmee')
        for n in range(4):
            MESURE.prepare(self.d, 'pb-p-%d' % n, 'Projet %d' % n, 'contrat', 'DOS-001')
            self.livrable('pb-f-%d' % n)
        html = essentiel(self.page(AVOCATE, 'avocat'))
        sans_caches = re.sub(r'<span hidden[^>]*>.*?</span>', '', html)
        # 132 : contrôler la nouvelle barre séparément. Ne pas compter les liens d’un volet fermé.
        barre = re.search(r'<nav [^>]*data-jour132>.*?</nav>', sans_caches, re.S)
        if barre:
            self.assertEqual(len(re.findall(r'<(?:button|a|input) ', barre.group())), 4)
            sans_caches = sans_caches.replace(barre.group(), '')
        sans_caches = re.sub(r'<details class="u121-surveiller"><summary>À surveiller · [0-9]+</summary>.*?</details>', '', sans_caches, flags=re.S)
        liens = re.findall(r'<a [^>]*href=', sans_caches)
        # « Confier » : visible une fois le travail écrit ; 5.6.122 : le micro de la carte vocale était déjà affiché (témoin) et devient seulement
        # cliquable (couper ou reprendre l'écoute, demande de l'avocat du 2026-12-14) : rien de plus à l'écran
        boutons = [x for x in re.findall(r'<button[^>]*>', sans_caches) if 'data-u121-vide' not in x and 'data-f120-micro' not in x]
        champs = re.findall(r'<input (?![^>]*type="hidden")', sans_caches)
        total = len(liens) + len(boutons) + len(champs)
        self.assertLessEqual(total, 12, (len(liens), len(boutons), len(champs)))

    def test_en_preparation_dit_sans_lien(self):
        self.mission('a' * 32, statut='running')
        self.d.db.execute("UPDATE missions_v567 SET state='running'")
        self.d.db.commit()
        html = essentiel(self.page(AVOCATE, 'avocat'))
        self.assertIn('1 travail confié en préparation', carte(html, 'relire'))


# ====================================================================================== PB3 : « Terminé » seulement avec preuve
class Termine(Semis):
    def termines(self, owner=AVOCATE, role='avocat', hidden=frozenset()):
        liste, complet = b.termines(self.d, '/p', owner, role, hidden)
        self.assertTrue(complet)
        return {x['cle'] or x['objet']: x for x in liste}

    def test_livrable_present_reouvert_au_bon_endroit(self):
        self.livrable('ok1')
        x = self.termines()['ok1']
        self.assertTrue(x['termine'])
        self.assertEqual(x['libelle'], 'Terminé')
        self.assertEqual(x['motifs'], [])

    def test_sinon_termine_a_verifier_avec_le_motif(self):
        self.livrable('hors', chemin='/Dossiers/DOS-002/PROJETS/hors.docx')                       # rangé dans un AUTRE dossier
        self.livrable('sansreouv', controle=False)                                              # pas de preuve de réouverture
        self.livrable('echec', production='failed', controle=False)
        self.livrable('sansdossier', matter='')
        self.livrable('remonte', chemin='/Dossiers/DOS-001/../DOS-003/x.docx')                   # chemin refusé : jamais « au bon endroit »
        t = self.termines()
        attendus = {'hors': 'Hors de l’emplacement attendu du dossier', 'sansreouv': 'Réouverture du fichier non vérifiée',
                    'echec': 'Fichier absent ou différent après le dépôt', 'sansdossier': 'Aucun dossier indiqué : emplacement attendu inconnu',
                    'remonte': 'Hors de l’emplacement attendu du dossier'}
        for cle, motif in attendus.items():
            self.assertFalse(t[cle]['termine'], cle)
            self.assertEqual(t[cle]['libelle'], 'Terminé, à vérifier', cle)
            self.assertIn(motif, t[cle]['motifs'], cle)

    def test_emplacement_attendu_vient_du_registre_des_dossiers(self):
        self.matters[0]['paths'] = ['/Archives/DOS-001']
        from agent.common import private_json
        from pathlib import Path
        private_json(Path(self.c['matters_file']), self.matters)
        self.livrable('second', chemin='/Archives/DOS-001/second.docx')
        self.assertTrue(self.termines()['second']['termine'])                                     # second emplacement déclaré du dossier

    def test_a_relire_et_dossier_reserve_hors_de_terminer(self):
        self.livrable('arelire', revue='to_review')
        self.livrable('reserve', matter='DOS-006')
        t = self.termines(hidden=frozenset({'DOS-006'}))
        self.assertNotIn('arelire', t)                                                            # il est dans « À relire »
        self.assertNotIn('reserve', t)

    def test_travaux_generiques_missions(self):
        self.mission('b' * 32, ref='docreq:inconnue')                                            # fini, livrable introuvable
        self.livrable('prouve', revue='to_review')
        self.d.db.execute("UPDATE prepared_items5689 SET source_object_id='rq-prouve' WHERE id='prouve'")
        self.mission('c' * 32, ref='docreq:rq-prouve')                                           # prouvé, encore à relire : pas dans Terminé
        self.livrable('casse', revue='to_review', controle=False)
        self.d.db.execute("UPDATE prepared_items5689 SET source_object_id='rq-casse' WHERE id='casse'")
        self.mission('d' * 32, ref='docreq:rq-casse')                                            # non prouvé : « Terminé, à vérifier »
        self.mission('e' * 32, ref='docreq:x', statut='running')                                 # pas fini : absent
        self.mission('f' * 32, ref='docreq:y', owner=AUTRE)                                      # travail d'une autre personne : absent pour l'avocat
        self.d.db.commit()
        liste, complet = b.termines(self.d, '/p', AVOCATE, 'avocat')
        objets = [(x['cle'], x['libelle']) for x in liste]
        self.assertIn(('', 'Terminé, à vérifier'), objets)
        self.assertIn(('casse', 'Terminé, à vérifier'), objets)
        self.assertNotIn('prouve', [x['cle'] for x in liste])
        self.assertEqual(sum(1 for x in liste if not x['cle']), 1)
        etats = {r['id']: r['state'] for r in self.d.db.execute('SELECT id,state FROM missions_v567')}
        self.assertTrue(all(v in ('creating',) for v in etats.values()))                         # états des missions inchangés
        admin, _ = b.termines(self.d, '/p', 'cabinet', 'administrateur')
        self.assertEqual(sum(1 for x in admin if not x['cle']), 2)                                # l'administrateur voit aussi l'autre

    def test_carte_termine_et_lecture(self):
        self.livrable('ok1', titre='Contrat prouvé')
        self.livrable('ko1', titre='Contrat douteux', controle=False, jours=2)
        html = essentiel(self.page(AVOCATE, 'avocat'))
        c = carte(html, 'termine')
        self.assertIn('data-u121-preuve="ok">Terminé</span>', c)
        self.assertIn('data-u121-preuve="verifier">Terminé, à vérifier</span>', c)
        self.assertIn('Réouverture du fichier non vérifiée', c)
        self.assertIn('2 travaux terminés, dont 1 à vérifier.', c)

    def test_panne_dite(self):
        with patch.object(b, '_missions_finies', side_effect=RuntimeError('panne fictive')):
            liste, complet = b.termines(self.d, '/p', AVOCATE, 'avocat')
        self.assertFalse(complet)


# ====================================================================================== § 10.00 : « Confiez un travail »
class Confier(Semis):
    def setUp(self):
        super().setUp()
        self.addCleanup(lambda: [b.brancher(k, None) for k in b.INTENTIONS])

    def test_intention_reconnue_par_le_code(self):
        self.assertEqual(b.detecter('Prépare ma réponse à ce courriel'), 'reponse')
        self.assertEqual(b.detecter('Réponds à Maître MARTIN'), 'reponse')
        self.assertEqual(b.detecter('Relis ce contrat'), 'contrat')
        self.assertEqual(b.detecter('Peux-tu analyser le bail commercial KERVILAC ?'), 'contrat')
        self.assertEqual(b.detecter('Fais le point sur le dossier DURAND'), 'point')
        self.assertEqual(b.detecter('Où en est le dossier ZORVAL ?'), 'point')
        self.assertEqual(b.detecter('Prépare une note sur la prescription'), 'travail')

    def test_champ_en_tete_mots_de_travail(self):
        html = essentiel(self.page(AVOCATE, 'avocat'))
        form = re.search(r'<form class="u121-confier".*?</form>', html, re.S).group(0)
        self.assertLess(html.index('u121-confier'), html.index('u121-cartes'))
        self.assertIn('<label for="u121-travail">Confiez un travail</label>', form)
        for ex in b.EXEMPLES:
            self.assertIn('« %s »' % ex, form)
        self.assertIn('data-u121-vide>Confier</button>', form)
        self.assertIn('data-url="/p/api440/m5689/accueil/confier"', form)
        visible = re.sub(r'<[^>]+>', ' ', form).lower()
        for mot in ('outil', 'modèle', 'ollama', 'mcp'):
            self.assertNotIn(mot, visible)                                                       # écran d'entrée : travaux et résultats

    def test_sans_ia_prete_le_champ_le_dit(self):
        self.d.c['ollama'] = {'model': ''}
        etat = b.ia_prete(self.d)
        self.assertFalse(etat['prete'])
        html = essentiel(self.page(AVOCATE, 'avocat'))
        self.assertIn('Aucune IA n’est encore prête sur ce poste', html)
        self.assertIn('Marche à suivre', html)
        self.assertIn('href="/p/parametres?rubrique=ia#ia-locale56108"', html)
        r = self.appel('accueil/confier', 'POST', {'texte': 'Relis ce contrat', 'cle': 'b121-cle-fictive-00000001'})
        self.assertTrue(r['status'].startswith('400'), r)
        corps = json.loads(r['body'])
        self.assertEqual(corps['error'], 'bureau_ia_absente')
        self.assertIn('Marche à suivre', corps['suite'])
        self.assertEqual(corps['lien'], '/p/parametres?rubrique=ia#ia-locale56108')
        self.d.c['ollama'] = {'model': 'interdit'}
        self.d.setting('missions567:pause', True)
        self.assertEqual(b.ia_prete(self.d)['code'], 'bureau_ia_en_pause')

    def test_point_d_appel_par_intention(self):
        vus = []

        def faux(desk, owner, role, demande):
            vus.append((owner, role, demande['intention'], demande['texte'], demande['dossier'], demande['cle']))
            return {'etat': 'a_relire', 'mission': 'm-fictive', 'ouvrir': '/p/a-relire'}
        for intention, texte in (('reponse', 'Prépare ma réponse à ce courriel'), ('contrat', 'Relis ce contrat'), ('point', 'Fais le point sur le dossier DURAND')):
            b.brancher(intention, faux)
            r = self.appel('accueil/confier', 'POST', {'texte': texte, 'cle': 'b121-cle-fictive-%s-0001' % intention, 'dossier': 'DOS-001', 'owner': 'pirate', 'role': 'administrateur'})
            self.assertTrue(r['status'].startswith('200'), r)
            corps = json.loads(r['body'])
            self.assertEqual((corps['intention'], corps['etat'], corps['ouvrir']), (intention, 'a_relire', '/p/a-relire'))
            self.assertIn('« À relire »', corps['message'])
            self.assertEqual(corps['restrictions'], b.RESTRICTIONS)
        self.assertEqual([v[:3] for v in vus], [(AVOCATE, 'avocat', 'reponse'), (AVOCATE, 'avocat', 'contrat'), (AVOCATE, 'avocat', 'point')])
        with self.assertRaises(ValueError):
            b.brancher('inconnue', faux)

    def test_voie_par_defaut_moteur_des_missions(self):
        recus = []

        def creer(desk, data, owner, role):
            recus.append((data, owner, role))
            return {'id': 'a' * 32, 'state': 'creating', 'exceptions': [], 'result': {}}
        from agent import missions567
        with patch.object(missions567, 'create', side_effect=creer):
            r = self.appel('accueil/confier', 'POST', {'texte': '  Prépare   une note sur la prescription ', 'cle': 'b121-cle-fictive-00000002'})
        corps = json.loads(r['body'])
        self.assertEqual((corps['intention'], corps['etat'], corps['mission']), ('travail', 'en_cours', 'a' * 32))
        self.assertIn('Le résultat apparaîtra dans « À relire »', corps['message'])
        self.assertEqual(recus[0][0], {'instruction': 'Prépare une note sur la prescription', 'request_key': 'b121-cle-fictive-00000002', 'intent': 'auto'})
        self.assertEqual(recus[0][1:], (AVOCATE, 'avocat'))

    def test_precision_demandee_puis_relance_dans_le_dossier(self):
        from agent import missions567
        question = {'id': 'b' * 32, 'state': 'decision', 'exceptions': [{'code': 'dossier_requis', 'message': 'Choisissez le dossier où préparer ce document.',
                                                                       'candidates': [{'id': 'DOS-001', 'label': 'DURAND 1'}, {'id': 'DOS-002', 'label': 'MARTIN 2'}]}]}
        with patch.object(missions567, 'create', return_value=question):
            corps = json.loads(self.appel('accueil/confier', 'POST', {'texte': 'Prépare une lettre de mise en demeure', 'cle': 'b121-cle-fictive-00000003'})['body'])
        self.assertEqual(corps['etat'], 'question')
        self.assertEqual(corps['choix'], [{'id': 'DOS-001', 'label': 'DURAND 1'}, {'id': 'DOS-002', 'label': 'MARTIN 2'}])
        appels = []

        def control(desk, data, owner, admin, fond=False):
            appels.append((data, owner, admin, fond))
            return {'id': data['id'], 'state': 'creating', 'exceptions': []}
        with patch.object(missions567, 'control', side_effect=control):
            corps = json.loads(self.appel('accueil/preciser', 'POST', {'mission': 'b' * 32, 'dossier': 'DOS-002'})['body'])
        self.assertEqual(corps['etat'], 'en_cours')
        self.assertEqual(appels, [({'id': 'b' * 32, 'action': 'resolve', 'matter': 'DOS-002'}, AVOCATE, False, True)])
        with patch.object(missions567, 'control', side_effect=Stop('dossier_absent')):
            r = self.appel('accueil/preciser', 'POST', {'mission': 'b' * 32, 'dossier': 'DOS-999'})
        self.assertTrue(r['status'].startswith('404'), r)
        self.assertIn('Ce dossier n’existe pas', json.loads(r['body'])['message'])

    def test_plan_sur_demande_rien_n_est_execute(self):
        from agent import assistant56121
        plan = {'explication': 'Lire puis préparer.', 'etapes': [{'rang': 1, 'titre': 'Lire le dossier', 'pourquoi': 'connaître les faits', 'niveau_libelle': 'Lire'},
                                                                  {'rang': 2, 'titre': 'Préparer une note', 'pourquoi': '', 'niveau_libelle': 'Préparer'}]}
        with patch.object(assistant56121, 'planifier', return_value=plan) as p, patch.object(assistant56121, 'etape', side_effect=AssertionError('exécution interdite')):
            corps = json.loads(self.appel('accueil/plan', 'POST', {'texte': 'Fais le point sur le dossier DURAND'})['body'])
        self.assertEqual(p.call_args[0][:4], (self.d, AVOCATE, 'avocat', 'Fais le point sur le dossier DURAND'))
        self.assertEqual([x['quoi'] for x in corps['etapes']], ['Lire le dossier', 'Préparer une note'])
        self.assertEqual(corps['message'], 'Plan proposé : rien n’a été exécuté.')
        with patch.object(assistant56121, 'planifier', side_effect=Stop('ot56121_plan_invalide')):
            r = self.appel('accueil/plan', 'POST', {'texte': 'Fais le point'})
        self.assertIn('Le plan de travail n’a pas pu être établi', json.loads(r['body'])['message'])

    def test_refus_lisibles_et_garde(self):
        r = self.appel('accueil/confier', 'POST', {'texte': 'x', 'cle': 'b121-cle-fictive-00000004'})
        self.assertIn('Décrivez le travail en quelques mots', json.loads(r['body'])['message'])
        r = self.appel('accueil/confier', 'POST', {'texte': 'Relis ce contrat', 'cle': 'court'})
        self.assertIn('Demande non reconnue', json.loads(r['body'])['message'])
        r = self.appel('accueil/confier', 'POST', {'texte': 'Relis ce contrat', 'cle': 'b121-cle-fictive-00000005'}, csrf='faux')
        self.assertTrue(r['status'].startswith('403'), r)
        r = self.appel('accueil/confier', 'GET')
        self.assertFalse(r['status'].startswith('200'), r)

    def test_affichage_sans_ecriture(self):
        self.livrable('ok1')
        self.page(AVOCATE, 'avocat')                                                             # premier affichage : réglages internes d'autres blocs
        avant = [tuple(r) for r in self.d.db.execute('SELECT key, value FROM settings ORDER BY key')]
        audits = self.d.db.execute('SELECT COUNT(*) FROM audit').fetchone()[0]
        self.page(AVOCATE, 'avocat')
        self.assertEqual([tuple(r) for r in self.d.db.execute('SELECT key, value FROM settings ORDER BY key')], avant)
        self.assertFalse([k for k, _ in avant if k.startswith(('bureau56121', 'preferences56121'))])
        self.assertEqual(self.d.db.execute("SELECT COUNT(*) FROM audit WHERE action LIKE 'bureau56121%'").fetchone()[0], 0)
        self.assertGreaterEqual(self.d.db.execute('SELECT COUNT(*) FROM audit').fetchone()[0], audits)


if __name__ == '__main__':
    unittest.main()
