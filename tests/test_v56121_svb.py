"""5.6.121 (lot SVB, cahier § 11 : SV4 et SV5) : boucle d'apprentissage automatique et transparente, mesure de la qualité des brouillons,
banc de qualité et règle de livraison (``qualite56121``, ``banc_qualite56121``, ``preferences56121``, ``preferences_web56121``, ``style550``).

Données fictives (DURAND, MARTIN, KERVILAC, ZORVAL, DOS-001…, example.test) ; aucun réseau : toute résolution de nom hors de l'hôte local est
refusée et tout appel au modèle fait échouer (classe ``Cabinet``). Dates relatives au jour courant. Le parcours P121q2 vérifie la page dans un
vrai navigateur.
"""
from datetime import datetime, timedelta, timezone
import io
import json
from pathlib import Path
import socket
import unittest
from unittest.mock import patch

from test_v5695_aujourdhui import Cabinet
from agent import banc_qualite56121 as B, preferences56121 as pm, preferences_web56121 as pw, qualite56121 as Q

ROOT = Path(__file__).resolve().parents[1]
AVOCATE = 'avocate@example.test'
COLLABORATEUR = 'collaborateur@example.test'
_vrai_getaddrinfo = socket.getaddrinfo

PROPOSE = ('Bonjour,\n\nNous avons bien reçu votre message au sujet du litige.\nLe contrat prévoit un préavis de trois mois.\n'
           'Je reste à votre disposition pour tout renseignement complémentaire.\n\nCordialement,\nLe cabinet')
FINAL = ('Bonjour,\n\nNous avons bien reçu votre message au sujet du litige.\nLe contrat prévoit un préavis de trois mois (pièce n° 2).\n'
         'Je demeure à votre disposition pour tout renseignement complémentaire.\n\nBien à vous,\nLe cabinet')
REGLE_DEMEURE = 'Écrire « demeure » plutôt que « reste ».'


def _local_seulement(hote, *a, **k):
    if hote not in ('127.0.0.1', 'localhost', '::1'):
        raise OSError('résolution de nom interdite pendant les essais : %s' % hote)
    return _vrai_getaddrinfo(hote, *a, **k)


def il_y_a(**delta):
    return (datetime.now(timezone.utc) - timedelta(**delta)).isoformat(timespec='seconds')


class Base(Cabinet):
    def setUp(self):
        super().setUp()
        p = patch('socket.getaddrinfo', side_effect=_local_seulement)
        p.start()
        self.addCleanup(p.stop)
        from agent import membres5650
        self.addCleanup(membres5650.clear)
        self.n = 0

    def cycle(self, dossier='DOS-001', owner=AVOCATE, propose=PROPOSE, final=FINAL, travail='reponse', source='prise_en_charge56121', **k):
        """Un brouillon prêt puis utilisé (référence unique) ; rend les mesures."""
        self.n += 1
        ref = 'pec-essai-%03d' % self.n
        self.assertTrue(Q.brouillon_pret(self.d, travail, source, ref, owner, propose, dossier, cle='cle-%d' % self.n, quand=k.get('pret_le')))
        return Q.brouillon_utilise(self.d, source, owner, final, k.get('geste', 'messagerie'), ref=ref, quand=k.get('utilise_le'))

    def appel(self, route, body=None, role='administrateur', owner='cabinet', csrf='jeton'):
        raw = json.dumps(body or {}).encode()
        env = {'HTTP_X_AXIORHUB_USER': owner, 'HTTP_X_AXIORHUB_ROLE': role, 'HTTP_ORIGIN': 'https://cabinet.example.test', 'HTTP_X_CSRF_TOKEN': csrf,
               'CONTENT_LENGTH': str(len(raw)), 'CONTENT_TYPE': 'application/json', 'wsgi.input': io.BytesIO(raw), 'REQUEST_METHOD': 'POST'}
        from agent import web5689
        r = web5689.api(env, self.d, {'origin': 'https://cabinet.example.test', 'csrf': 'jeton'}, '/p', 'm5689/' + route, {}, 'POST')
        return r['status'], json.loads(r['body'] or '{}')

    def prefs(self, etat=None):
        Q.ensure_schema(self.d)
        sql = 'SELECT * FROM qualite56121_preferences' + (' WHERE etat=?' if etat else '')
        return [dict(r) for r in self.d.db.execute(sql, (etat,) if etat else ())]

    def pref(self, cle_texte):
        return next(p for p in self.prefs() if p['texte'] == cle_texte)


# ====================================================================================== SV5 : mesures élémentaires
class Mesures(Base):
    def test_distance_normalisee(self):
        self.assertEqual(Q.distance('Un texte.', 'Un texte.'), 0.0)
        self.assertEqual(Q.distance('', 'Un texte.'), 1.0)
        self.assertEqual(Q.distance('', ''), 0.0)
        d = Q.distance('Je reste à votre disposition.', 'Je demeure à votre disposition.')
        self.assertAlmostEqual(d, 1 / 6, places=3)                                   # un mot sur six jetons (ponctuation comprise)
        self.assertEqual(Q.distance('a b c', 'x y z'), 1.0)

    def test_pret_puis_utilise_delai_distance_et_idempotence(self):
        ident = Q.brouillon_pret(self.d, 'reponse', 'prise_en_charge56121', 'pec-1', AVOCATE, PROPOSE, 'DOS-001', cle='c1', quand=il_y_a(minutes=30))
        self.assertEqual(Q.brouillon_pret(self.d, 'reponse', 'prise_en_charge56121', 'pec-1', AVOCATE, 'autre texte', 'DOS-001'), ident)   # idempotent
        m = Q.brouillon_utilise(self.d, 'prise_en_charge56121', AVOCATE, FINAL, 'messagerie', ref='pec-1')
        self.assertEqual(m['travail'], 'reponse')
        self.assertTrue(1700 <= m['delai_s'] <= 1900, m)
        self.assertEqual(m['distance'], Q.distance(PROPOSE, FINAL))
        self.assertIsNone(Q.brouillon_utilise(self.d, 'prise_en_charge56121', AVOCATE, FINAL, 'messagerie', ref='pec-1'))   # déjà utilisé
        r = self.d.db.execute('SELECT * FROM qualite56121_brouillons WHERE id=?', (ident,)).fetchone()
        self.assertEqual((r['etat'], r['geste'], r['dossier']), ('utilise', 'messagerie', 'DOS-001'))

    def test_brouillon_retrouve_par_la_personne_et_la_cle(self):
        Q.brouillon_pret(self.d, 'reponse_directe', 'redaction56121', 'session-a', AVOCATE, PROPOSE, cle='courriel-1')
        Q.brouillon_pret(self.d, 'reponse_directe', 'redaction56121', 'session-b', COLLABORATEUR, PROPOSE, cle='courriel-2')
        self.assertIsNone(Q.brouillon_utilise(self.d, 'redaction56121', AVOCATE, FINAL, 'messagerie', cle='courriel-2'))
        m = Q.brouillon_utilise(self.d, 'redaction56121', AVOCATE, FINAL, 'messagerie')
        self.assertEqual(m['travail'], 'reponse_directe')
        self.assertIsNone(Q.brouillon_utilise(self.d, 'redaction56121', 'inconnu@example.test', FINAL, 'messagerie'))

    def test_tolerant_aux_erreurs(self):
        self.assertIsNone(Q.brouillon_pret(self.d, 'inconnu', 'x', 'y'))
        self.assertIsNone(Q.brouillon_utilise(self.d, 'x', AVOCATE, FINAL, 'geste_inconnu'))

        class Casse:
            c = {'state_dir': '/nulle-part'}

            class db:
                in_transaction = False

                @staticmethod
                def executescript(*a):
                    raise RuntimeError('base indisponible')

            @staticmethod
            def audit(*a):
                raise RuntimeError('journal indisponible')
        self.assertIsNone(Q.brouillon_pret(Casse, 'reponse', 'prise_en_charge56121', 'r'))
        self.assertIsNone(Q.brouillon_utilise(Casse, 'prise_en_charge56121', AVOCATE, FINAL, 'messagerie', ref='r'))
        self.assertIsNone(Q.apres_validation(Casse, {'document_id': 'x'}, AVOCATE))
        self.assertIsNone(Q.livrable_pret(Casse, {}))

    def test_mesures_par_travail_taux_et_attente(self):
        self.cycle(pret_le=il_y_a(hours=50), utilise_le=il_y_a(hours=49))
        self.cycle(final=PROPOSE, pret_le=il_y_a(hours=40), utilise_le=il_y_a(hours=38))
        Q.brouillon_pret(self.d, 'reponse', 'prise_en_charge56121', 'jamais-1', AVOCATE, PROPOSE, quand=il_y_a(hours=30))   # prêt, jamais utilisé
        Q.brouillon_pret(self.d, 'reponse', 'prise_en_charge56121', 'recent-1', AVOCATE, PROPOSE)                           # en attente (< 24 h)
        self.cycle(travail='contrat', source='livrables5689', geste='valide')
        m = {x['travail']: x for x in Q.mesures(self.d)}
        self.assertEqual(set(Q.PRINCIPAUX) <= set(m), True)
        self.assertEqual((m['reponse']['prets'], m['reponse']['utilises']), (3, 2))
        self.assertAlmostEqual(m['reponse']['taux'], 2 / 3, places=2)
        self.assertEqual(m['reponse']['delai_median_s'], 5400)
        self.assertAlmostEqual(m['reponse']['distance_mediane'], Q.distance(PROPOSE, FINAL) / 2, places=3)
        self.assertEqual(m['point']['prets'], 0)
        self.assertIsNone(m['point']['taux'])
        self.assertEqual(m['contrat']['utilises'], 1)
        self.assertEqual(Q.mesures(self.d, owner=COLLABORATEUR)[0]['prets'], 0)          # mesures d'une personne : les siennes
        self.assertEqual((Q.delai_lisible(None), Q.delai_lisible(90), Q.delai_lisible(7200), Q.delai_lisible(200000)), ('—', '2 min', '2 h', '2 j'))

    def test_progres_seulement_avec_assez_de_donnees_et_une_baisse(self):
        self.assertIsNone(Q.progres(self.d, AVOCATE))
        moyen = PROPOSE.replace('Nous avons bien reçu votre message au sujet du litige.', 'Votre message est bien arrivé, merci.')
        for i in range(5):                       # début : corrections lourdes
            self.cycle(final=FINAL.replace('Nous avons bien reçu votre message au sujet du litige.', 'Votre message est bien arrivé, merci.'),
                       pret_le=il_y_a(days=20, minutes=i * 10 + 5), utilise_le=il_y_a(days=20, minutes=i * 10))
        self.assertIsNone(Q.progres(self.d, AVOCATE))                                     # pas encore assez de mesures
        for i in range(5):                       # fin : presque rien
            self.cycle(propose=moyen, final=moyen.replace('Cordialement', 'Bien à vous'), pret_le=il_y_a(days=1, minutes=i * 10 + 5),
                       utilise_le=il_y_a(days=1, minutes=i * 10))
        p = Q.progres(self.d, AVOCATE)
        self.assertIsNotNone(p)
        self.assertGreaterEqual(p['baisse_pct'], 50)
        jour = (datetime.now(timezone.utc) - timedelta(days=20, minutes=40)).date()   # première mesure (la plus ancienne) : pas de saut de minuit
        self.assertEqual(p['depuis'], jour.isoformat())
        self.assertEqual(p['texte'], 'Vos corrections ont baissé de %d %% depuis le %s.' % (p['baisse_pct'], jour.strftime('%d/%m/%Y')))
        self.assertIsNone(Q.progres(self.d, COLLABORATEUR))
        html = pw.retenu_html(self.d, '/p', AVOCATE, 'avocat')
        self.assertIn('data-q121-progres', html)
        self.assertIn('<span>Vos corrections ont baissé de</span> <strong>%d %%</strong>' % p['baisse_pct'], html)
        ligne = pw.progres_ligne_html(self.d, '/p', AVOCATE)                             # raccord d'Aujourd'hui : une ligne discrète
        self.assertIn('data-q121-progres', ligne)
        self.assertIn('href="/p/ce-que-je-retiens"', ligne)
        self.assertEqual(pw.progres_ligne_html(self.d, '/p', COLLABORATEUR), '')

    def test_hausse_des_corrections_affichee(self):
        """5.6.122 (HV0.3) : une hausse des corrections n'est plus tue (constat du document « Harvey »)."""
        moyen = PROPOSE.replace('Cordialement', 'Bien à vous')
        for i in range(5):
            self.cycle(propose=moyen, final=moyen.replace('Le cabinet', 'Le cabinet DURAND'), pret_le=il_y_a(days=20, minutes=i + 1), utilise_le=il_y_a(days=20, minutes=i))
        for i in range(5):
            self.cycle(pret_le=il_y_a(days=1, minutes=i + 1), utilise_le=il_y_a(days=1, minutes=i))
        p = Q.progres(self.d, AVOCATE)
        self.assertEqual(p['tendance'], 'hausse')
        self.assertNotIn('baisse_pct', p)
        html = pw.retenu_html(self.d, '/p', AVOCATE, 'avocat')
        self.assertIn('data-q121-progres="hausse"', html)
        self.assertIn('Vos corrections ont augmenté', html)

# ====================================================================================== SV4 : écarts et préférences
class Apprentissage(Base):
    def setUp(self):
        super().setUp()
        self.d.setting(Q.REGLAGE, {'application': 'automatique'})      # 5.6.133 : après accord par défaut ; mode automatique choisi ici

    def test_ecarts_formule_cloture_pieces(self):
        trouves = Q.ecarts(self.d, 'DOS-001', PROPOSE, FINAL)
        natures = {(n, c) for n, c, *_ in trouves}
        self.assertIn(('pieces', 'numero'), natures)
        self.assertIn(('formule', 'cloture:bien a vous'), natures)
        libelles = [x[2] for x in trouves]
        self.assertIn(REGLE_DEMEURE, libelles)
        self.assertIn('Terminer par « Bien à vous, »', libelles)
        structure = Q.ecarts(self.d, 'DOS-001', 'Points\nPoint 1 : prix.\nPoint 2 : durée.', 'Points\n- Point 1 : prix.\n- Point 2 : durée.\n'
                             'Prochaines étapes : je reviens vers vous.')
        self.assertEqual({(n, c) for n, c, *_ in structure} >= {('structure', 'listes'), ('structure', 'etapes')}, True)

    def test_une_reecriture_n_est_pas_une_formule(self):
        propose = 'Nous avons bien reçu votre message au sujet du litige avec la société KERVILAC.'
        final = 'Votre message concernant la société KERVILAC nous est bien parvenu.'
        self.assertEqual(Q.ecarts(self.d, 'DOS-001', propose, final), [])               # réécriture : rien d'appris mot à mot
        self.assertEqual(Q.ecarts(self.d, 'DOS-001', 'Nous écrirons à la société KERVILAC.', 'Nous écrirons à la société ZORVAL.'), [])   # un nom n'est pas une formule
        trois = Q.ecarts(self.d, 'DOS-001', 'Le contrat a été signé le 3 mars par les deux parties.', 'Le contrat a été conclu le 4 mars par les deux parties.')
        self.assertEqual([x[2] for x in trois], ['Écrire « conclu » plutôt que « signé ».'])   # le nombre change, mais une donnée n'est jamais une formule

    def test_noms_du_dossier_expurges(self):
        propose = 'La société DURAND reste redevable envers nous.'
        final = 'La société DURAND demeure redevable envers nous.'
        trouves = Q.ecarts(self.d, 'DOS-001', propose, final)
        self.assertTrue(trouves)
        self.assertNotIn('DURAND', json.dumps(trouves, ensure_ascii=False))

    def test_trois_occurrences_concordantes_font_une_preference_personnelle_appliquee(self):
        self.cycle('DOS-001')
        self.cycle('DOS-002')
        self.assertEqual(self.prefs(), [])                                                # deux : rien
        m = self.cycle('DOS-003')
        self.assertTrue(m['preferences'])
        p = self.pref(REGLE_DEMEURE)
        self.assertEqual((p['portee'], p['owner'], p['etat'], p['occurrences']), ('personne', AVOCATE, 'active', 3))
        self.assertTrue(p['regle'].startswith('s:'))
        regle = self.d.db.execute('SELECT * FROM d51_learned WHERE id=?', (p['regle'][2:],)).fetchone()
        self.assertEqual((regle['scope'], regle['scope_value'], regle['status'], regle['instruction']), ('style', AVOCATE, 'active', REGLE_DEMEURE))
        from agent.apprentissage5651 import rules_for
        self.assertIn(REGLE_DEMEURE, [r['consigne'] for r in rules_for(self.d, 'DOS-004', AVOCATE)])   # s'applique aux prochains brouillons
        actives = {x['id']: x for x in pm.retenu(self.d, AVOCATE, 'avocat')['actives']}
        self.assertEqual(actives[p['regle']]['origine'], 'Appris de vos corrections')        # … et la page le montre
        self.assertEqual(actives[p['regle']]['appris']['occurrences'], 3)
        self.assertNotIn(p['regle'], {x['id'] for x in pm.retenu(self.d, COLLABORATEUR, 'avocat')['actives']})
        html = pw.retenu_html(self.d, '/p', AVOCATE, 'avocat')
        self.assertIn('Appris de vos corrections', html)
        self.assertIn('<span>constaté</span> <span data-q121-occurrences>3</span> <span>fois</span>', html)
        self.assertEqual(self.d.db.execute("SELECT COUNT(*) FROM audit WHERE action='qualite56121_appliquee'").fetchone()[0], len(self.prefs('active')))
        ligne = Q.ligne_appliquees(self.d, AVOCATE, 'DOS-004', 'reponse')
        self.assertEqual(ligne, '%d préférences apprises de vos corrections appliquées' % len(self.prefs('active')))
        self.assertEqual(Q.ligne_appliquees(self.d, COLLABORATEUR, 'DOS-004', 'reponse'), '')

    def test_seuil_reglable(self):
        Q.regler(self.d, 'cabinet', 'administrateur', {'seuil': 2})
        self.cycle('DOS-001')
        self.cycle('DOS-002')
        self.assertTrue(self.pref(REGLE_DEMEURE))
        Q.regler(self.d, 'cabinet', 'administrateur', {'seuil': 5})
        self.assertEqual(Q.reglages(self.d)['seuil'], 5)

    def test_portee_cabinet_quand_deux_personnes_et_dossier_quand_un_seul_dossier(self):
        self.cycle('DOS-001', owner=AVOCATE)
        self.cycle('DOS-002', owner=COLLABORATEUR)
        self.cycle('DOS-003', owner=AVOCATE)
        p = self.pref(REGLE_DEMEURE)
        self.assertEqual(p['portee'], 'cabinet')
        self.assertTrue(p['regle'].startswith('r:'))
        r = self.d.db.execute('SELECT * FROM business_rules_v410 WHERE id=?', (int(p['regle'][2:]),)).fetchone()
        self.assertEqual((r['scope'], r['origin'], r['purpose'], r['status']), ('cabinet', 'qualite56121', 'mail_drafting', 'active'))
        vue = {x['id']: x for x in pm.retenu(self.d, 'tiers@example.test', 'assistant')['actives']}
        self.assertEqual((vue[p['regle']]['portee_libelle'], vue[p['regle']]['origine']), ('Tout le cabinet', 'Appris de vos corrections'))
        # un seul dossier : règle du dossier
        autre = PROPOSE.replace('Je reste', 'Je me tiens'), FINAL.replace('Je demeure', 'Je me tiens')
        for _ in range(3):
            self.cycle('DOS-005', propose=autre[0], final=autre[1].replace('Bonjour,', 'Madame,'))
        q = next(x for x in self.prefs() if x['portee'] == 'dossier')
        self.assertEqual(q['dossier'], 'DOS-005')
        r = self.d.db.execute('SELECT * FROM business_rules_v410 WHERE id=?', (int(q['regle'][2:]),)).fetchone()
        self.assertEqual((r['scope'], r['scope_value']), ('matter', 'DOS-005'))
        self.assertNotIn(q['regle'], {x['id'] for x in pm.retenu(self.d, AVOCATE, 'administrateur', frozenset({'DOS-005'}))['actives']})

    def test_retiree_sur_la_page_puis_reproposee_seulement_apres_de_nouvelles_occurrences(self):
        for d in ('DOS-001', 'DOS-002', 'DOS-003'):
            self.cycle(d)
        p = self.pref(REGLE_DEMEURE)
        out = pm.modifier(self.d, AVOCATE, 'avocat', {'id': p['regle'], 'action': 'retirer'})
        self.assertIn('Préférence retirée', out['message'])
        self.assertEqual(self.pref(REGLE_DEMEURE)['etat'], 'retiree')
        self.assertNotIn(REGLE_DEMEURE, [r['consigne'] for r in __import__('agent.apprentissage5651', fromlist=['x']).rules_for(self.d, 'DOS-004', AVOCATE)])
        self.cycle('DOS-004')
        self.cycle('DOS-005')
        self.assertEqual(len([x for x in self.prefs() if x['texte'] == REGLE_DEMEURE]), 1)   # deux nouvelles : rien
        self.cycle('DOS-006')
        nouvelles = [x for x in self.prefs() if x['texte'] == REGLE_DEMEURE]
        self.assertEqual([x['etat'] for x in sorted(nouvelles, key=lambda x: x['propose_le'])][-1], 'active')
        self.assertEqual(len(nouvelles), 2)

    def test_corrigee_sur_la_page_la_preference_suit_sa_nouvelle_regle(self):
        for d in ('DOS-001', 'DOS-002', 'DOS-003'):
            self.cycle(d)
        p = self.pref(REGLE_DEMEURE)
        out = pm.modifier(self.d, AVOCATE, 'avocat', {'id': p['regle'], 'action': 'corriger', 'texte': 'Écrire « je demeure » plutôt que « je reste ».'})
        apres = self.d.db.execute('SELECT * FROM qualite56121_preferences WHERE id=?', (p['id'],)).fetchone()
        self.assertEqual((apres['regle'], apres['etat']), (out['id'], 'active'))
        self.cycle('DOS-004')                                                             # pas de doublon : la préférence corrigée vit
        self.assertEqual(len([x for x in self.prefs() if x['cle'] == p['cle']]), 1)
        pm.modifier(self.d, AVOCATE, 'avocat', {'id': out['id'], 'action': 'retirer'})
        pm.modifier(self.d, AVOCATE, 'avocat', {'id': out['id'], 'action': 'retablir'})
        self.assertEqual(self.d.db.execute('SELECT etat FROM qualite56121_preferences WHERE id=?', (p['id'],)).fetchone()[0], 'active')

    def test_retiree_ailleurs_constatee(self):
        Q.regler(self.d, 'cabinet', 'administrateur', {'seuil': 2})
        self.cycle('DOS-001', owner=AVOCATE)
        self.cycle('DOS-002', owner=COLLABORATEUR)
        p = self.pref(REGLE_DEMEURE)
        from agent.learning410 import set_rule_status
        set_rule_status(self.d, int(p['regle'][2:]), 'archived')                      # écran « Règles métier »
        self.assertEqual(Q.derniere_preference(self.d, p['nature'], p['cle'])['etat'], 'retiree')

    def test_mode_sur_accord_rien_n_est_applique_avant_appliquer(self):
        statut, corps = self.appel('preferences/apprentissage', {'application': 'sur_accord'})
        self.assertTrue(statut.startswith('200'), corps)
        for d in ('DOS-001', 'DOS-002', 'DOS-003'):
            self.cycle(d)
        p = self.pref(REGLE_DEMEURE)
        self.assertEqual((p['etat'], p['regle']), ('proposee', ''))
        from agent.apprentissage5651 import rules_for
        self.assertNotIn(REGLE_DEMEURE, [r['consigne'] for r in rules_for(self.d, 'DOS-004', AVOCATE)])
        r = pm.retenu(self.d, AVOCATE, 'avocat')
        q = {x['id']: x for x in r['proposees']}['q:' + p['id']]
        self.assertEqual((q['etat'], q['origine']), ('proposee', 'Appris de vos corrections'))
        self.assertEqual(pm.retenu(self.d, COLLABORATEUR, 'avocat')['proposees'], [])
        html = pw.retenu_html(self.d, '/p', AVOCATE, 'avocat')
        self.assertIn('Proposées à partir de vos corrections', html)
        self.assertIn('data-pm121-pref="q:%s"' % p['id'], html)
        statut, corps = self.appel('preferences/retenu', {'id': 'q:' + p['id'], 'action': 'appliquer'}, role='avocat', owner=COLLABORATEUR)
        self.assertTrue(statut.startswith('404'), corps)
        statut, corps = self.appel('preferences/retenu', {'id': 'q:' + p['id'], 'action': 'appliquer', 'version': p['version']}, role='avocat', owner=AVOCATE)
        self.assertTrue(statut.startswith('200'), corps)
        self.assertIn('Préférence appliquée', corps['message'])
        self.assertIn(REGLE_DEMEURE, [r['consigne'] for r in rules_for(self.d, 'DOS-004', AVOCATE)])
        autre = next(x for x in self.prefs('proposee'))
        statut, corps = self.appel('preferences/retenu', {'id': 'q:' + autre['id'], 'action': 'retirer'}, role='avocat', owner=AVOCATE)
        self.assertTrue(statut.startswith('200'), corps)
        self.assertEqual(self.d.db.execute('SELECT etat FROM qualite56121_preferences WHERE id=?', (autre['id'],)).fetchone()[0], 'ecartee')
        statut, corps = self.appel('preferences/retenu', {'id': 'q:' + autre['id'], 'action': 'appliquer'}, role='avocat', owner=AVOCATE)
        self.assertTrue(statut.startswith('404'))
        self.assertIn('introuvable', corps['message'])

    def test_proposee_corrigee_puis_portee_puis_appliquee(self):
        Q.regler(self.d, 'cabinet', 'administrateur', {'application': 'sur_accord'})
        for d in ('DOS-001', 'DOS-002', 'DOS-003'):
            self.cycle(d)
        p = self.pref(REGLE_DEMEURE)
        out = pm.modifier(self.d, AVOCATE, 'avocat', {'id': 'q:' + p['id'], 'action': 'corriger', 'texte': 'Écrire « je demeure » plutôt que « je reste ».'})
        self.assertEqual(out['message'], 'Préférence corrigée.')
        with self.assertRaises(Exception) as ctx:
            pm.modifier(self.d, AVOCATE, 'assistant', {'id': 'q:' + p['id'], 'action': 'portee', 'portee': 'cabinet'})
        self.assertEqual(str(ctx.exception), 'q121_droit')                               # tout le cabinet : droit de valider
        pm.modifier(self.d, AVOCATE, 'avocat', {'id': 'q:' + p['id'], 'action': 'portee', 'portee': 'dossier', 'dossier': 'DOS-002'})
        pm.modifier(self.d, AVOCATE, 'avocat', {'id': 'q:' + p['id'], 'action': 'appliquer'})
        apres = self.d.db.execute('SELECT * FROM qualite56121_preferences WHERE id=?', (p['id'],)).fetchone()
        r = self.d.db.execute('SELECT * FROM business_rules_v410 WHERE id=?', (int(apres['regle'][2:]),)).fetchone()
        self.assertEqual((r['scope'], r['scope_value'], r['instruction']), ('matter', 'DOS-002', 'Écrire « je demeure » plutôt que « je reste ».'))

    def test_exclusions_dossier_reserve_memoire_coupee_confidentiel(self):
        from agent import membres5650
        membres5650.set_reserve(self.c['state_dir'], 'DOS-001', ['autre@example.test'])
        for _ in range(3):
            m = self.cycle('DOS-001')
            self.assertEqual(m['exclu'], 'dossier réservé')                              # mesuré…
            self.assertIsNotNone(m['distance'])
        self.assertEqual(self.prefs(), [])                                               # … mais rien n'est appris ni gardé
        self.assertEqual(self.d.db.execute("SELECT COUNT(*) FROM qualite56121_textes WHERE texte_final<>''").fetchone()[0], 0)
        self.assertEqual(self.d.db.execute('SELECT COUNT(*) FROM qualite56121_ecarts').fetchone()[0], 0)
        self.d.setting('memoire5688:actif', False)
        for d in ('DOS-002', 'DOS-003', 'DOS-004'):
            self.assertEqual(self.cycle(d)['exclu'], 'mémoire coupée par le réglage du cabinet')
        self.d.setting('memoire5688:actif', True)
        confidentiel = FINAL.replace('Bonjour,', 'Mon cher Confrère,\nCorrespondance officielle et confidentielle entre avocats.')
        m = self.cycle('DOS-002', final=confidentiel)
        self.assertTrue(m['exclu'])
        self.assertEqual(self.prefs(), [])

    def test_correction_deja_traitee_par_les_corrections_repetees(self):
        from agent import corrections56119
        for d in ('DOS-001', 'DOS-002', 'DOS-003'):
            corrections56119.apprendre(self.d, AVOCATE, d, 'courriel', PROPOSE, FINAL)
        self.assertTrue(self.d.db.execute("SELECT COUNT(*) FROM corrections56119_regles WHERE etat='proposee'").fetchone()[0])
        for d in ('DOS-004', 'DOS-005', 'DOS-006'):
            self.cycle(d)
        self.assertNotIn(REGLE_DEMEURE, [p['texte'] for p in self.prefs()])               # déjà proposée par « À retenir ? »
        self.assertIn('Citer les pièces par leur numéro (« pièce n° … »)', [p['texte'] for p in self.prefs()])


# ====================================================================================== SV4 : exemples validés
class Exemples(Base):
    def setUp(self):
        super().setUp()
        self.d.setting(Q.REGLAGE, {'application': 'automatique'})

    def test_exemples_proches_bornes_expurges_et_cloisonnes(self):
        self.cycle('DOS-001', final=FINAL + '\nCopie à Madame DURAND.')
        self.cycle('DOS-002', final=FINAL.replace('litige', 'bail'))
        self.cycle('DOS-003', travail='contrat', source='livrables5689', geste='valide', final='Points à négocier\n- Point 1 : prix.')
        ex = Q.exemples_pour(self.d, AVOCATE, 'DOS-002', 'reponse', 'Réponse au sujet du bail', hidden=frozenset())
        self.assertEqual(len(ex), 3)
        self.assertTrue(ex[0]['meme_dossier'])                                          # même dossier et même travail d'abord
        self.assertIn('bail', ex[0]['texte'])
        autre = next(x for x in ex if 'Copie à' in x['texte'])
        self.assertFalse(autre['meme_dossier'])
        self.assertNotIn('DURAND', autre['texte'])                                        # expurgé hors de son dossier
        self.assertIn('[NOMBRE]', autre['texte'])
        self.assertEqual(ex[-1]['travail'], 'Relire ce contrat')
        self.assertEqual(len(Q.exemples_pour(self.d, AVOCATE, 'DOS-002', 'reponse', limite=50, hidden=frozenset())), 3)
        self.assertLessEqual(len(Q.exemples_pour(self.d, AVOCATE, '', '', limite=1, hidden=frozenset())), 1)
        cache = Q.exemples_pour(self.d, AVOCATE, 'DOS-002', 'reponse', hidden=frozenset({'DOS-001'}))
        self.assertFalse(any('Copie à' in x['texte'] for x in cache))                      # dossier masqué pour la personne
        from agent import membres5650
        membres5650.set_reserve(self.c['state_dir'], 'DOS-001', ['autre@example.test'])
        self.assertFalse(any('Copie à' in x['texte'] for x in Q.exemples_pour(self.d, AVOCATE, 'DOS-002', 'reponse', hidden=frozenset())))
        self.d.setting('memoire5688:actif', False)
        self.assertEqual(Q.exemples_pour(self.d, AVOCATE, 'DOS-002', 'reponse', hidden=frozenset()), [])

    def test_contexte_de_redaction_et_style_du_cabinet(self):
        for d in ('DOS-001', 'DOS-002', 'DOS-003'):
            self.cycle(d)
        ctx = Q.contexte_redaction(self.d, AVOCATE, 'DOS-004', 'reponse', 'litige', hidden=frozenset())
        self.assertIn(REGLE_DEMEURE, ctx['regles'])
        self.assertTrue(ctx['exemples'])
        self.assertIn('jamais pour les faits', ctx['consigne_exemples'])
        from agent import membres5650, style550
        membres5650.set_author(AVOCATE)
        style = style550.drafting_context(self.d, 'courriel')
        self.assertTrue(style['exemples_valides'])
        self.assertLessEqual(len(style['exemples_valides']), 2)
        self.assertFalse(any(x['meme_dossier'] for x in style['exemples_valides']))          # sans dossier désigné : toujours expurgés
        self.assertIn('jamais pour les faits', style['consigne_exemples'])


# ====================================================================================== livrables : contrat, point, mission
class Livrables(Base):
    def item(self, ident, version, service, objet, texte_humain=False, heures=2):
        from agent import livrables5689
        livrables5689.ensure_schema(self.d)
        quand = il_y_a(hours=heures)
        self.d.db.execute('INSERT INTO prepared_items5689(id,document_id,version_id,version_number,matter_id,kind,title,path,sha256,size,source_service,'
                          'source_object_id,source_version,provenance,production_state,review_state,source_at,created,updated) '
                          'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                          (ident, 'doc-1', 'v%d' % version, version, 'DOS-002', 'note', 'Point sur le dossier', '/Dossiers/DOS-002/Point.docx', 'sha%d' % version, 10,
                           service, objet, str(version), json.dumps({'auteur': AVOCATE}), 'verified', 'pending', quand, quand, quand))
        self.d.db.commit()
        return dict(self.d.db.execute('SELECT * FROM prepared_items5689 WHERE id=?', (ident,)).fetchone())

    def test_point_modifie_puis_valide(self):
        textes = {'i1': PROPOSE, 'i2': FINAL}
        v1 = self.item('i1', 1, 'prise_en_charge56121', 'pec-abc:point', heures=3)
        self.assertTrue(Q.livrable_pret(self.d, v1, PROPOSE))
        v2 = self.item('i2', 2, 'documents5697', 'edition', heures=1)
        m = Q.apres_validation(self.d, v2, AVOCATE, 'valide', 'cabinet', lire=lambda d, r: textes[r['id']])
        self.assertEqual(m['travail'], 'point')
        self.assertEqual(m['distance'], Q.distance(PROPOSE, FINAL))
        self.assertTrue(10000 <= m['delai_s'] <= 11500, m)                                # depuis la version produite (3 h)
        self.assertIsNone(Q.apres_validation(self.d, v2, AVOCATE, 'valide', 'personnel', lire=lambda d, r: textes[r['id']]))
        self.assertIsNone(Q.apres_validation(self.d, v2, AVOCATE, 'ecarte', 'cabinet', lire=lambda d, r: textes[r['id']]))

    def test_livrable_de_mission_valide_sans_modification(self):
        v1 = self.item('m1', 1, 'modeles_mission56120', 'mission-1', heures=5)
        m = Q.apres_validation(self.d, v1, AVOCATE, 'relu', 'cabinet', lire=lambda d, r: PROPOSE)
        self.assertEqual((m['travail'], m['distance']), ('mission', 0.0))
        self.assertIsNone(Q.livrable_pret(self.d, dict(v1, source_service='documents5697')))   # version humaine : ignorée


# ====================================================================================== réglages, entraînement, page, export
class ReglagesEtPage(Base):
    def test_reglages_administrateur_et_refus_lisibles(self):
        statut, corps = self.appel('preferences/apprentissage', {'seuil': 4}, role='avocat', owner=AVOCATE)
        self.assertTrue(statut.startswith('403'))
        self.assertEqual(corps['message'], 'Seul l’administrateur du cabinet règle l’apprentissage.')
        for corps_, attendu in (({'seuil': 1}, 'entre 2 et 20'), ({'seuil': 'x'}, 'entre 2 et 20'), ({'application': 'jamais'}, 'après votre accord'),
                                ({'seuil_entrainement': 5}, 'entre 20 et 10 000')):
            statut, corps = self.appel('preferences/apprentissage', corps_)
            self.assertTrue(statut.startswith('400'), corps)
            self.assertIn(attendu, corps['message'])
        statut, corps = self.appel('preferences/apprentissage', {'seuil': '4', 'application': 'automatique', 'seuil_entrainement': '50'})
        self.assertTrue(statut.startswith('200'), corps)
        self.assertEqual(Q.reglages(self.d), {'seuil': 4, 'application': 'automatique', 'seuil_entrainement': 50, 'progres_min': 5})
        self.assertEqual(self.d.db.execute("SELECT COUNT(*) FROM audit WHERE action='qualite56121_reglages'").fetchone()[0], 1)
        self.d.setting(Q.REGLAGE, 'illisible')
        self.assertEqual(Q.reglages(self.d), Q.REGLAGES_DEFAUT)

    def test_entrainement_seulement_propose_a_partir_du_seuil(self):
        p = Q.proposition_entrainement(self.d)
        self.assertEqual((p['proposer'], p['seuil']), (False, 200))
        Q.regler(self.d, 'cabinet', 'administrateur', {'seuil_entrainement': 20})
        for i in range(20):
            self.cycle('DOS-00%d' % (1 + i % 6))
        p = Q.proposition_entrainement(self.d)
        self.assertTrue(p['proposer'])
        self.assertGreaterEqual(p['exemples'], 20)
        html = pw.retenu_html(self.d, '/p', 'cabinet', 'administrateur')
        self.assertIn('data-q121-entrainement', html)
        self.assertIn('Voir l’entraînement', html)
        self.assertIn('/p/parametres?rubrique=ia#m118-installation', html)
        self.assertNotIn('data-q121-entrainement', pw.retenu_html(self.d, '/p', AVOCATE, 'avocat'))
        from agent import entrainement56119
        self.assertEqual(entrainement56119.etat(self.d)['jeux'], {})                      # rien n'est lancé ni préparé

    def test_page_qualite_et_reglages(self):
        self.cycle('DOS-001', pret_le=il_y_a(hours=3), utilise_le=il_y_a(hours=2))
        html = pw.retenu_html(self.d, '/p', 'cabinet', 'administrateur')
        for texte in ('Qualité des brouillons', 'Préparer ma réponse', 'Relire ce contrat', 'Faire le point', 'Apprentissage',
                      'Occurrences concordantes avant d’apprendre', 'data-pm121-api="/p/api440/m5689/preferences/apprentissage"', '<td>1 h</td>'):
            self.assertIn(texte, html)
        self.assertLess(html.index('pm121-ac-titre'), html.index('q121-qu-titre'))      # préférences d'abord
        self.assertLess(html.index('q121-re-titre'), html.index('pm121-fi-titre'))
        avocat = pw.retenu_html(self.d, '/p', AVOCATE, 'avocat')
        self.assertNotIn('preferences/apprentissage', avocat)
        self.assertIn('Vos brouillons, 90 derniers jours.', avocat)
        self.assertIn('<span>Une préférence est apprise après</span> <strong>3</strong>', avocat)

    def test_export_declare(self):
        from agent import export5688 as X
        self.assertIn('qualite56121', X.MODULES_DECLARANTS)
        tables = {t[2]: t for t in X.tables_exportees()}
        for t in ('qualite56121_brouillons', 'qualite56121_ecarts', 'qualite56121_preferences'):
            self.assertEqual(tables[t][4], 'dossier')
        self.assertTrue(X.motif_exclusion('qualite56121_textes', X.tables_exclues()))

    def test_schema_prepare_une_fois_par_base(self):
        Q.ensure_schema(self.d)
        from agent.desk import _schema_key
        self.assertIn(_schema_key(self.d.c), Q._PRET)
        self.assertLessEqual(len(Q._PRET), 256)


# ====================================================================================== SV5 : banc et règle de livraison
class Banc(unittest.TestCase):
    def setUp(self):
        p = patch('socket.getaddrinfo', side_effect=_local_seulement)
        p.start()
        self.addCleanup(p.stop)
        for cible in ('agent.model.Model.ask', 'agent.model.Model.complete'):
            q = patch(cible, side_effect=AssertionError('appel au modèle interdit'))
            q.start()
            self.addCleanup(q.stop)
        from agent import membres5650
        self.addCleanup(membres5650.clear)

    def test_banc_ne_recule_pas_par_rapport_a_la_reference(self):
        """Règle de livraison : une version qui fait reculer une mesure du banc n'est pas livrable."""
        resultat = B.lancer()
        self.assertEqual(resultat['appels_modele'], len(B.CAS))
        reference = B.lire_reference(ROOT / 'scripts' / 'banc-qualite-reference.json')
        verdict = B.comparer(resultat['mesures'], reference)
        self.assertTrue(verdict['livrable'], verdict['reculs'])
        fin = [c for c in resultat['cas'] if c['cas'] in ('R4', 'C4', 'P4')]
        self.assertTrue(all(c['distance'] == 0.0 for c in fin), fin)                      # la boucle apprend : plus rien à corriger à la fin
        self.assertTrue(all(c['regles_recues'] for c in fin))
        self.assertGreaterEqual(resultat['mesures']['total']['preferences_apprises'], 5)

    def test_comparer_signale_un_recul(self):
        reference = {'total': {'distance_moyenne': 0.10, 'utilisables': 0.5, 'preferences_apprises': 6}}
        pire = {'total': {'distance_moyenne': 0.20, 'utilisables': 0.5, 'preferences_apprises': 6}}
        verdict = B.comparer(pire, reference)
        self.assertFalse(verdict['livrable'])
        self.assertEqual(verdict['reculs'][0]['mesure'], 'distance_moyenne')
        self.assertTrue(B.comparer({'total': {'distance_moyenne': 0.05, 'utilisables': 0.6, 'preferences_apprises': 7}}, reference)['livrable'])
        self.assertFalse(B.comparer({'total': {'distance_moyenne': 0.10, 'utilisables': 0.5}}, reference)['livrable'])   # mesure absente
        self.assertFalse(B.comparer({'total': {'distance_moyenne': 0.10, 'utilisables': 0.45, 'preferences_apprises': 6}}, reference)['livrable'])

    def test_sans_apprentissage_le_banc_n_est_pas_livrable(self):
        """Garde-fou : si la boucle d'apprentissage ne transmet plus rien aux brouillons, la règle de livraison le voit."""
        reference = B.lire_reference(ROOT / 'scripts' / 'banc-qualite-reference.json')
        with patch('agent.qualite56121.contexte_redaction', return_value={'regles': [], 'exemples': []}):
            resultat = B.lancer()
        verdict = B.comparer(resultat['mesures'], reference)
        self.assertFalse(verdict['livrable'])
        self.assertIn('distance_fin', {x['mesure'] for x in verdict['reculs']})

    def test_script_rejouable_hors_reseau(self):
        import importlib.util
        import contextlib
        spec = importlib.util.spec_from_file_location('banc_qualite_script', ROOT / 'scripts' / 'banc-qualite.py')
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        vrais = socket.getaddrinfo, socket.create_connection
        self.addCleanup(lambda: (setattr(socket, 'getaddrinfo', vrais[0]), setattr(socket, 'create_connection', vrais[1])))
        sortie = io.StringIO()
        with contextlib.redirect_stdout(sortie):
            code = mod.main([])
        self.assertEqual(code, 0, sortie.getvalue())
        self.assertIn('Livrable', sortie.getvalue())
        with self.assertRaises(OSError):
            socket.getaddrinfo('service.example.test', 443)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(mod.main(['--reference', str(ROOT / 'scripts' / 'absente.json')]), 2)


if __name__ == '__main__':
    unittest.main()
