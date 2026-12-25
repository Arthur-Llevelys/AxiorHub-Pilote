"""5.6.132, lot PM : six étapes, états constatés et datés, entrée unique des Paramètres. Données fictives, aucun réseau."""
from datetime import datetime, timedelta, timezone
import json
import unittest
from unittest.mock import patch

from test_v5689_dossier import Base
from agent import etapes132 as V, fiches132, parametres5621, parcours132 as P


class Etapes(Base):
    def regler(self, **sante):
        self.desk.setting('health', {'at': datetime.now(timezone.utc).isoformat(), **sante})

    def etat(self, cle):
        return V.etats(self.desk)[0][cle]

    def test_jamais_verifie_n_est_pas_pret(self):
        self.desk.setting('health', {})
        self.desk.c['nextcloud'] = {**self.desk.c['nextcloud'], 'url': 'https://nuage.example.test'}
        etapes, quand, ancien = V.etats(self.desk)
        self.assertEqual((etapes['stockage']['etat'], quand, ancien), (V.REGLER, None, True))

    def test_panne_dite_en_clair(self):
        self.desk.c['nextcloud'] = {**self.desk.c['nextcloud'], 'url': 'https://nuage.example.test'}
        self.regler(nextcloud='connexion_refusee', ollama='ok')
        s = self.etat('stockage')
        self.assertEqual(s['etat'], V.DEFAUT)
        self.assertNotIn('connexion_refusee', s['points'][0]['constat'])
        self.regler(nextcloud='ok')
        self.assertEqual(self.etat('stockage')['points'][0]['etat'], V.OK)

    def test_messagerie_facultative(self):
        self.desk.c['mail'] = {}
        self.assertEqual(self.etat('messagerie')['etat'], V.FACULTATIF)

    def test_ia_locale_en_panne_mais_une_autre_repond(self):
        self.desk.c['ollama'] = {**self.desk.c['ollama'], 'model': 'essai'}
        self.regler(ollama='connexion_refusee')
        self.assertEqual(self.etat('ia')['etat'], V.DEFAUT)
        self.regler(ollama='connexion_refusee', ai_providers={'autre': {'status': 'ok'}})
        self.assertEqual(self.etat('ia')['etat'], V.OK)

    def test_modele_de_recherche_manquant_dit_a_l_avocat(self):
        self.desk.c['ollama'] = {**self.desk.c['ollama'], 'model': 'essai'}
        self.desk.c['rag'] = {'enabled': True, 'embedding_model': 'modele-de-recherche'}
        self.regler(ollama='ok', embeddings='service_refuse_404')
        ia = self.etat('ia')
        self.assertEqual(ia['etat'], V.REGLER)
        self.assertIn('par les mots seuls', ' '.join(p['constat'] for p in ia['points']))
        self.regler(ollama='ok', embeddings='ok')
        self.assertEqual(self.etat('ia')['etat'], V.OK)
        self.regler(ollama='connexion_refusee', embeddings='connexion_refusee')      # une seule panne annoncée
        self.assertNotIn('par les mots seuls', ' '.join(p['constat'] for p in self.etat('ia')['points']))

    def test_dossier_joint_piece_ouverte_et_texte_lu(self):
        """5.6.133 (CFG-02) : trois constats distincts."""
        from agent.index import DocumentIndex
        self.desk.c['nextcloud'] = {**self.desk.c['nextcloud'], 'url': 'https://nuage.example.test'}
        self.regler(nextcloud='ok')
        lire = lambda: [p['constat'] for p in self.etat('stockage')['points']]   # noqa: E731
        with patch('agent.common.load_matters', return_value={'A': {}}):
            self.assertIn('Aucune pièce ouverte', lire()[-1])
            index = DocumentIndex(self.desk.c['state_dir'], rag={'enabled': False})
            index.db.execute("INSERT INTO docs VALUES('A','/a.pdf','1','','','ocr_vide')")
            index.db.commit()
            self.assertEqual(lire()[-2:], ['1 pièce(s) ouverte(s).', 'Texte lu dans 0 pièce(s), 1 à vérifier.'])
            index.db.execute("INSERT INTO docs VALUES('A','/b.pdf','1','','texte','')")
            index.db.commit()
            index.db.close()
            self.assertEqual(lire()[-2:], ['2 pièce(s) ouverte(s).', 'Texte lu dans 1 pièce(s), 1 à vérifier.'])

    def test_adresse_et_signature_d_un_message_neuf(self):
        """5.6.133 (CFG-03) : montrées telles qu'elles partiraient ; rien n'est créé."""
        self.desk.c['mail'] = {'host': 'imap.cabinet.example.test', 'username': 'lecture@cabinet.example.test', 'from_address': 'maitre@cabinet.example.test', 'enabled': True}
        self.regler(imap='ok')
        self.desk.setting('courrier5632:prefs', {'signature_html': ''})
        points = {p['constat']: p for p in self.etat('messagerie')['points']}
        self.assertEqual(points['Vos messages partent de :']['valeur'], 'maitre@cabinet.example.test')
        with patch('agent.courrier5632.signature_for', return_value='<p>Maître Essai</p>'):
            self.assertEqual(V.exemple_brouillon(self.desk), ('maitre@cabinet.example.test', '<p>Maître Essai</p>'))
            self.assertIn('Signature enregistrée.', [p['constat'] for p in self.etat('messagerie')['points']])

    def test_fuseau_pauses_et_prochain_passage(self):
        """5.6.133 (CFG-05) : une routine personnelle n'est jamais nommée ici."""
        from agent import routines5652 as R
        points = {p['constat']: p for p in self.etat('routines')['points']}
        self.assertTrue(points['Fuseau horaire :']['valeur'])
        self.assertIn('Pauses de l’IA :', points)
        self.assertIn('Aucune routine programmée.', points)
        R.ensure_schema(self.desk)
        for i, (titre, portee) in enumerate((('Point du lundi', 'cabinet'), ('Affaire privée', 'personnel'))):
            self.desk.db.execute('INSERT INTO routines5652(id,owner,scope,title,task_type,schedule_json,timezone,active_since,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)', (
                str(i), 'claire', portee, titre, 'briefing', json.dumps(R.normalize_schedule({'freq': 'quotidien', 'time': '07:30'})), 'Europe/Brussels', '', '', ''))
        self.desk.db.commit()
        valeur = {p['constat']: p for p in self.etat('routines')['points']}['Prochain passage :']['valeur']
        self.assertIn('Point du lundi', valeur)
        self.assertIn('07:30', valeur)

    def test_langue_droit_tribunal_et_barreau_separes(self):
        """5.6.133 (CFG-06)."""
        constats = [p['constat'] for p in self.etat('droit')['points']]
        self.assertEqual([c.split(' ')[0] for c in constats], ['Langue', 'Langue', 'Droit', 'Tribunal', 'Barreau'])

    def test_quatre_causes_quatre_messages(self):
        """5.6.133 (CFG-04) : coupée, service arrêté, modèle absent et index incomplet ne se disent pas de la même façon."""
        self.desk.c['ollama'] = {**self.desk.c['ollama'], 'model': 'essai'}
        self.desk.c['rag'] = {'enabled': True, 'embedding_model': 'modele-de-recherche'}
        lire = lambda: ' '.join(p['constat'] for p in self.etat('ia')['points'])   # noqa: E731
        self.regler(ollama='modele_ollama_absent', embeddings='ok')
        self.assertIn('n’est pas installé sur l’IA locale', lire())
        self.assertNotIn('ne répond pas', lire())
        self.regler(ollama='ok', embeddings='connexion_refusee')
        self.assertIn('Le service de recherche ne répond pas', lire())
        with patch.object(V, '_index_incomplet', return_value=(12, 40)):
            self.regler(ollama='ok', embeddings='ok')
            self.assertIn('Index incomplet : 12 passage(s) prêt(s) sur 40', lire())
            self.assertEqual(self.etat('ia')['etat'], V.OK)
        self.desk.c['rag'] = {'enabled': False}
        self.regler(ollama='ok', embeddings='disabled')
        self.assertIn('Recherche par le sens coupée', lire())
        self.assertEqual(self.etat('ia')['etat'], V.OK)

    def test_sans_ia_choisie_la_recherche_est_quand_meme_dite(self):
        self.desk.c['ollama'] = {**self.desk.c['ollama'], 'model': ''}
        self.desk.c['rag'] = {'enabled': True, 'embedding_model': 'modele-de-recherche'}
        self.regler(embeddings='ok')
        points = [p['constat'] for p in self.etat('ia')['points']]
        self.assertEqual(points[:2], ['Aucune IA choisie.', 'Recherche par le sens active :'])
        self.assertEqual(self.etat('ia')['etat'], V.REGLER)

    def test_index_incomplet_compte_les_passages_sans_empreinte(self):
        self.desk.c['rag'] = {'enabled': True, 'embedding_model': 'modele-de-recherche'}
        from agent.index import DocumentIndex
        index = DocumentIndex(self.desk.c['state_dir'], rag=self.desk.c['rag'])
        modele = index.modele_embeddings()
        for n in (0, 1):
            index.db.execute("INSERT INTO knowledge_chunks(matter,source_id,chunk_no,text,path,kind) VALUES('DOS-X','s',?,'texte','p.txt','document')", (n,))
        index.db.execute("INSERT INTO knowledge_embeddings VALUES('DOS-X','s',0,?,'[]')", (modele,))
        index.db.commit()
        total = index.db.execute('SELECT COUNT(*) FROM knowledge_chunks').fetchone()[0]
        index.db.close()
        prets, tous = V._index_incomplet(self.desk)
        self.assertEqual((tous, prets), (total, 1))

    def test_controle_ancien_signale_et_controle_casse_jamais_pret(self):
        self.regler()
        self.assertFalse(V.etats(self.desk)[2])
        self.assertTrue(V.etats(self.desk, datetime.now(timezone.utc) + timedelta(days=2))[2])
        with patch.dict(V.CONTROLES, {'droit': lambda d, s: 1 / 0}):
            self.assertEqual(self.etat('droit')['etat'], V.DEFAUT)

    def test_page_boutons_et_reglage(self):
        env, auth = {}, {'csrf': 'c' * 40, 'origin': 'https://example.test'}
        statut, html = P.page(self.desk, 'cabinet', '', auth['csrf'], {'faire': 'lecture132', 'etat': 'non'}, {}, env, auth)
        self.assertEqual(statut, '200 OK')
        self.assertFalse(fiches132.active(self.desk))
        self.assertIn('Activer la lecture automatique des pièces', html)
        self.assertEqual(html.count('<details id="etape-'), 6)
        P.page(self.desk, 'cabinet', '', auth['csrf'], {'faire': 'verifier132'}, {}, env, auth)
        self.assertEqual(self.desk.db.execute("SELECT COUNT(*) FROM jobs WHERE kind='health'").fetchone()[0], 1)

    def test_entree_unique(self):
        html = V.resume_html(self.desk, '')
        self.assertIn('étapes prêtes sur 6', html)
        self.assertEqual(html.count('<tr>'), 6)
        self.assertIn('vue=cabinet132', html)
        self.assertTrue(callable(parametres5621._apercu))


if __name__ == '__main__':
    unittest.main()
