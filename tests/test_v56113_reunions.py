"""5.6.113, lot 9 : page « Réunions » — enregistrer ou importer, transcription locale par morceaux (reprise), compte rendu proposé par le
modèle LOCAL puis validé, rangement dans le dossier sans doublon, suppression de l'audio, droits par dossier, export.

Transcription simulée (``audio.dictate`` remplacé), modèle simulé : aucun moteur, aucun modèle, aucun réseau. Données fictives (DURAND,
MARTIN, DOS-001, DOS-002, example.test).
"""
import base64
import io
import json
import math
import shutil
from pathlib import Path
import struct
import subprocess
import unittest
from unittest.mock import patch

from agent import dictee56110, export5688, membres5650, reunions56113 as R
from agent.common import Stop
from test_v56109_historique import ADMIN, Base, DURAND, MARTIN, PREFIX
import test_v510 as t510

ROOT = Path(__file__).resolve().parents[1]
CR = {'resume': 'Point sur le bail ZORVAL : accord de principe sur le calendrier.', 'decisions': ['Envoyer une mise en demeure'],
      'actions': [{'texte': 'Préparer la mise en demeure', 'qui': 'DURAND', 'echeance': '2026-12-15'}],
      'echeances': [{'date': '2026-12-20', 'objet': 'Réponse attendue du bailleur'}]}


def wav(secondes=2.0, frequence=440):
    n = int(secondes * dictee56110.TAUX)
    pcm = b''.join(struct.pack('<h', int(8000 * math.sin(2 * math.pi * frequence * i / dictee56110.TAUX))) for i in range(n))
    return dictee56110.wav(pcm)


class Commun(Base):
    def setUp(self):
        super().setUp()
        self.n = 0
        self.textes = []
        self.addCleanup(membres5650.clear)

    def cle(self):
        self.n += 1
        return 'cle-r113-essai-%04d' % self.n

    def post(self, route, data, qui=DURAND, csrf='test-csrf'):
        raw = json.dumps(data).encode()
        env = {'REQUEST_METHOD': 'POST', 'HTTP_ORIGIN': self.auth['origin'], 'HTTP_X_CSRF_TOKEN': csrf, 'CONTENT_TYPE': 'application/json',
               'CONTENT_LENGTH': str(len(raw)), 'wsgi.input': io.BytesIO(raw), 'HTTP_X_AXIORHUB_ROLE': qui[1], 'HTTP_X_AXIORHUB_USER': qui[0]}
        out = R.api(env, self.d, self.auth, PREFIX, R.PREFIXE + route, {}, 'POST')
        out['json'] = json.loads(out['body'])
        return out

    def get(self, route, args=None, qui=DURAND):
        env = {'REQUEST_METHOD': 'GET', 'HTTP_X_AXIORHUB_ROLE': qui[1], 'HTTP_X_AXIORHUB_USER': qui[0]}
        out = R.api(env, self.d, self.auth, PREFIX, R.PREFIXE + route, args or {}, 'GET')
        out['json'] = json.loads(out['body'])
        return out

    def reunion(self, qui=DURAND, dossier='DOS-001', source='micro'):
        out = self.post('creer', {'titre': 'Rendez-vous DURAND', 'dossier': dossier, 'source': source, 'cle': self.cle(), 'informes': True}, qui=qui)
        self.assertEqual(out['status'], '200 OK', out['json'])
        return out['json']['id']

    def morceau(self, rid, rang, qui=DURAND, secondes=2.0):
        return self.post('morceau', {'id': rid, 'rang': rang, 'debut_ms': rang * 60000, 'donnees': base64.b64encode(wav(secondes)).decode(), 'cle': self.cle()}, qui=qui)

    def rev(self, rid):
        return self.d.db.execute('SELECT revision FROM reunions56113 WHERE id=?', (rid,)).fetchone()[0]

    def terminer(self, rid, n):
        return self.post('terminer', {'id': rid, 'morceaux': n, 'revision': self.rev(rid), 'cle': self.cle()})

    def dicter(self, config, raw, content_type):
        self.assertEqual(content_type, 'audio/wav')
        dictee56110.lire_wav(raw)
        self.textes.append(len(raw))
        return {'text': 'Phrase %d de la réunion.' % len(self.textes), 'submitted': False}

    def transcrire(self, rid, dicter=None):
        with patch('agent.dictee56110.audio_actif', return_value=True):
            return R.transcrire(self.d, {'reunion': rid}, dicter=dicter or self.dicter)

    def resumer(self, rid, reponse=CR):
        appels = []

        def appeler(desk, etape, systeme, charge, matter, **kw):
            appels.append((etape, charge, matter, kw))
            return reponse
        with patch.object(R, '_modele_local', return_value=object()):
            R.resumer(self.d, {'reunion': rid}, appeler=appeler)
        return appels

    def jusqu_au_compte_rendu(self, n=2):
        rid = self.reunion()
        for i in range(n):
            self.morceau(rid, i)
        self.terminer(rid, n)
        self.transcrire(rid)
        self.resumer(rid)
        return rid


class Creation(Commun):
    def test_creation_rattachement_et_liste(self):
        rid = self.reunion(dossier='')
        r = self.get('reunion', {'id': rid})['json']['reunion']
        self.assertEqual((r['etat'], r['matter'], r['dossier']), ('enregistrement', '', 'Sans dossier'))
        out = self.post('rattacher', {'id': rid, 'dossier': 'DOS-001', 'revision': 1, 'cle': self.cle()})
        self.assertEqual((out['status'], out['json']['matter']), ('200 OK', 'DOS-001'))
        self.assertEqual(self.post('rattacher', {'id': rid, 'dossier': 'DOS-002', 'revision': 1, 'cle': self.cle()})['status'], '409 Conflict')
        self.assertEqual([x['id'] for x in self.get('liste')['json']['reunions']], [rid])
        self.assertEqual(self.get('liste', qui=MARTIN)['json']['reunions'], [])
        for donnees in ({'titre': '', 'source': 'micro'}, {'titre': 'Ligne\ncachée', 'source': 'micro'}, {'titre': 'X', 'source': 'radio'}):
            self.assertEqual(self.post('creer', {**donnees, 'cle': self.cle(), 'informes': True})['status'], '422 Unprocessable Entity')
        idem = {'titre': 'Même demande', 'dossier': '', 'source': 'fichier', 'cle': 'cle-r113-fixe-0001', 'informes': True}
        a, b = self.post('creer', idem), self.post('creer', idem)
        self.assertEqual(a['json']['id'], b['json']['id'])
        self.assertTrue(b['json'].get('rejoue'))
        self.assertEqual(self.post('creer', {**idem, 'titre': 'Autre'})['status'], '409 Conflict')
        self.assertEqual(self.post('creer', {**idem, 'cle': 'cle-r113-fixe-0002'}, csrf='mauvais')['status'], '403 Forbidden')

    def test_participants_informes_obligatoire_et_repris_dans_le_compte_rendu(self):
        for valeur in (None, False, 'oui', 1):
            corps = {'titre': 'Rendez-vous MARTIN', 'dossier': 'DOS-001', 'source': 'micro', 'cle': self.cle()}
            if valeur is not None:
                corps['informes'] = valeur
            out = self.post('creer', corps)
            self.assertEqual((out['status'], out['json']['error']), ('422 Unprocessable Entity', 'participants_non_informes'), valeur)
        self.assertEqual(self.d.db.execute('SELECT COUNT(*) FROM reunions56113').fetchone()[0], 0)      # rien n'est créé sans la case
        rid = self.reunion()
        row = dict(self.d.db.execute('SELECT * FROM reunions56113 WHERE id=?', (rid,)).fetchone())
        self.assertEqual(row['informes_par'], DURAND[0])
        self.assertTrue(row['informes_le'])
        row['compte_rendu'] = json.dumps({'resume': 'Point fictif.', 'decisions': [], 'actions': [], 'echeances': []})
        lignes = R.lignes_document(self.d, row)
        self.assertTrue(lignes[0].startswith('Participants informés de l’enregistrement le '), lignes[0])
        self.assertIn(DURAND[0], lignes[0])
        self.assertNotIn('IA', lignes[0])                                                # aucune mention « rédigé avec l'aide d'une IA »
        js = (ROOT / 'agent' / 'static' / 'v56113-reunions.js').read_text(encoding='utf-8')
        self.assertIn("go.disabled = true;", js)
        self.assertIn('article 226-1 du Code pénal', js)
        self.assertIn('informes: true', js)

    def test_droits_dossier_reserve_et_autre_personne_404_neutre(self):
        rid = self.reunion(dossier='DOS-002')
        autre = self.get('reunion', {'id': rid}, qui=MARTIN)
        absente = self.get('reunion', {'id': 'f' * 24}, qui=MARTIN)
        self.assertEqual((autre['status'], autre['json']), (absente['status'], absente['json']))
        self.assertEqual(autre['status'], '404 Not Found')
        self.assertEqual(self.morceau(rid, 0, qui=MARTIN)['status'], '404 Not Found')
        membres5650.set_reserve(self.state, 'DOS-002', [MARTIN[0]])                 # dossier réservé : DURAND n'y a plus accès
        self.assertEqual(self.get('reunion', {'id': rid})['status'], '404 Not Found')
        self.assertNotIn(rid, [x['id'] for x in self.get('liste')['json']['reunions']])
        refus = self.post('creer', {'titre': 'Réservé', 'dossier': 'DOS-002', 'source': 'micro', 'cle': self.cle(), 'informes': True})
        self.assertEqual(refus['status'], '404 Not Found')
        membres5650.set_reserve(self.state, 'DOS-002', [])
        self.assertFalse(R.allowed('lecteur', 'POST', R.PREFIXE + 'creer'))
        self.assertTrue(R.allowed('assistant', 'GET', R.PREFIXE + 'liste'))


class Transcription(Commun):
    def test_morceaux_controles_puis_transcription_et_reprise(self):
        rid = self.reunion()
        refus = self.post('morceau', {'id': rid, 'rang': 0, 'debut_ms': 0, 'donnees': base64.b64encode(b'pas un wav').decode(), 'cle': self.cle()})
        self.assertEqual(refus['json']['error'], 'morceau_invalide')
        trop = self.morceau(rid, 0, secondes=62)
        self.assertEqual(trop['json']['error'], 'morceau_invalide')
        for i in range(3):
            self.assertEqual(self.morceau(rid, i)['status'], '200 OK')
        self.assertTrue(self.post('morceau', {'id': rid, 'rang': 1, 'debut_ms': 60000, 'donnees': base64.b64encode(wav()).decode(), 'cle': self.cle()})['json'].get('deja'))
        self.assertEqual(self.terminer(rid, 4)['json']['error'], 'morceaux_manquants')        # le 4e n'est pas arrivé
        out = self.terminer(rid, 3)
        self.assertEqual(out['status'], '200 OK')
        job = self.d.db.execute('SELECT kind, status FROM jobs WHERE id=?', (out['json']['job'],)).fetchone()
        self.assertEqual(tuple(job), (R.JOB_TRANSCRIRE, 'pending'))
        self.assertEqual(self.morceau(rid, 3)['json']['error'], 'etat_incompatible')
        # panne au 2e morceau : le 1er reste transcrit ; la reprise commence au 2e
        appels = []

        def panne(config, raw, kind):
            appels.append(1)
            if len(appels) == 2:
                raise Stop('transcription_locale_en_echec')
            return {'text': 'Morceau %d.' % len(appels)}
        with self.assertRaises(Stop):
            self.transcrire(rid, panne)
        r = self.get('reunion', {'id': rid})['json']['reunion']
        self.assertEqual((r['transcrits'], r['morceaux'], r['avancement']), (1, 3, 33))
        self.assertIn('Reprendre', r['erreur'])
        self.assertEqual(self.post('reprendre', {'id': rid, 'revision': r['revision'], 'cle': self.cle()})['status'], '200 OK')
        self.textes = []
        out = self.transcrire(rid)
        self.assertEqual((out['transcrits'], out['reste']), (2, 0))                            # seulement les deux morceaux restants
        self.assertEqual(len(self.textes), 2)
        r = self.get('reunion', {'id': rid})['json']['reunion']
        self.assertEqual((r['etat'], r['avancement']), ('resume', 100))
        self.assertEqual([x['texte'] for x in r['transcription']], ['Morceau 1.', 'Phrase 1 de la réunion.', 'Phrase 2 de la réunion.'])
        self.assertEqual(self.d.db.execute("SELECT COUNT(*) FROM jobs WHERE kind=? AND status='pending'", (R.JOB_RESUMER,)).fetchone()[0], 1)

    def test_sans_transcription_locale_rien_n_est_envoye_ailleurs(self):
        rid = self.reunion()
        self.morceau(rid, 0)
        self.terminer(rid, 1)
        with patch('agent.dictee56110.audio_actif', return_value=False), self.assertRaisesRegex(Stop, 'transcription_locale_non_configuree'):
            R.transcrire(self.d, {'reunion': rid}, dicter=self.dicter)
        self.assertEqual(self.textes, [])
        self.assertIn('Paramètres › Voix', self.get('reunion', {'id': rid})['json']['reunion']['erreur'])
        source = (ROOT / 'agent' / 'audio.py').read_text(encoding='utf-8')
        self.assertIn('local_only=True', source)                                               # la passerelle Whisper n'accepte qu'une adresse locale


class CompteRendu(Commun):
    def test_aucun_appel_au_modele_dans_les_requetes_web(self):
        with patch('agent.model.Model.complete', side_effect=AssertionError('modèle appelé dans une requête')), \
                patch('agent.chaine5689.appeler', side_effect=AssertionError('modèle appelé dans une requête')):
            rid = self.reunion()
            self.morceau(rid, 0)
            self.assertEqual(self.terminer(rid, 1)['status'], '200 OK')
            self.post('note', {'id': rid, 't_ms': 1500, 'texte': 'Accord sur le calendrier', 'cle': self.cle()})
            self.get('reunion', {'id': rid})
            self.get('liste')

    def test_compte_rendu_local_propose_valide_notes_et_parties(self):
        rid = self.reunion()
        self.morceau(rid, 0)
        self.post('note', {'id': rid, 't_ms': 1500, 'texte': 'Accord sur le calendrier', 'cle': self.cle()})
        self.terminer(rid, 1)
        self.transcrire(rid)
        appels = self.resumer(rid)
        self.assertEqual(len(appels), 1)
        etape, charge, matter, kw = appels[0]
        self.assertEqual((etape, matter, kw['purpose']), ('compte_rendu_reunion', 'DOS-001', 'assistant'))
        self.assertIn('[00:01] Note : Accord sur le calendrier', charge['transcription_et_notes'])   # notes horodatées gardées
        r = self.get('reunion', {'id': rid})['json']['reunion']
        self.assertEqual((r['etat'], r['proposition']['actions'][0]['echeance']), ('a_relire', '2026-12-15'))
        self.assertIsNone(r['compte_rendu'])                                                    # proposé, pas encore validé
        corrige = {**CR, 'resume': 'Résumé corrigé par Me DURAND.', 'echeances': [{'date': '15/12/2026', 'objet': 'Date mal écrite'}]}
        self.assertEqual(self.post('valider', {'id': rid, 'revision': r['revision'], 'compte_rendu': corrige, 'cle': self.cle()})['json']['error'], 'compte_rendu_invalide')
        out = self.post('valider', {'id': rid, 'revision': r['revision'], 'compte_rendu': {**CR, 'resume': 'Résumé corrigé par Me DURAND.'}, 'cle': self.cle()})
        self.assertEqual(out['status'], '200 OK')
        self.assertEqual(self.get('reunion', {'id': rid})['json']['reunion']['compte_rendu']['resume'], 'Résumé corrigé par Me DURAND.')
        self.assertEqual(self.post('valider', {'id': rid, 'revision': r['revision'], 'compte_rendu': CR, 'cle': self.cle()})['status'], '409 Conflict')
        # transcription longue : comptes rendus partiels puis fusion
        self.d.db.execute("UPDATE reunions56113_morceaux SET texte=? WHERE reunion=?", ('mot ' * 6000, rid))
        self.d.db.execute("UPDATE reunions56113 SET etat='resume' WHERE id=?", (rid,))
        self.d.db.commit()
        self.assertEqual(len(self.resumer(rid)), 3)                                             # deux parties + la fusion

    def test_modele_externe_refuse_pour_les_reunions(self):
        class Faux:
            def __init__(self, kind):
                self.cfg = {'type': kind, 'provider_id': kind}
        vus = []

        def pour(desk, matter, purpose):
            from agent.model import local_seul_actif
            vus.append(local_seul_actif())                                                     # choisi sous « modèle local seul »
            return Faux(choix[0])
        choix = ['openai']
        with patch('agent.chaine5689.modele_pour', side_effect=pour), self.assertRaisesRegex(Stop, 'modele_local_requis'):
            R._modele_local(self.d, 'DOS-001')                                                 # modèle externe fixé pour la fonction : refusé
        choix = ['ollama']
        with patch('agent.chaine5689.modele_pour', side_effect=pour):
            self.assertEqual(R._modele_local(self.d, 'DOS-001').cfg['type'], 'ollama')
        self.assertEqual(vus, [True, True])
        self.assertIn('modele_local_seul', (ROOT / 'agent' / 'reunions56113.py').read_text(encoding='utf-8'))

    def test_rangement_dans_le_dossier_sans_doublon_et_suppression_de_l_audio(self):
        rid = self.jusqu_au_compte_rendu()
        r = self.get('reunion', {'id': rid})['json']['reunion']
        self.assertEqual(self.post('ranger', {'id': rid, 'revision': r['revision'], 'cle': self.cle()})['json']['error'], 'etat_incompatible')   # pas encore validé
        self.post('valider', {'id': rid, 'revision': r['revision'], 'compte_rendu': CR, 'cle': self.cle()})
        docs = t510.FakeDocs({})
        perdu = {'n': 0}
        vrai_put = docs.put_file

        def put_perdu(path, data, kind='application/octet-stream'):   # écrit, puis la réponse se perd
            vrai_put(path, data, kind)
            perdu['n'] += 1
            raise OSError('réponse perdue')
        docs.put_file = put_perdu
        rev = self.rev(rid)
        with self.assertRaises(OSError):
            R.ranger(self.d, DURAND, rid, rev, self.cle(), client=docs)
        docs.put_file = vrai_put
        out = R.ranger(self.d, DURAND, rid, rev, self.cle(), client=docs)                       # reprise : le fichier écrit est reconnu
        self.assertTrue(out.get('deja_range'))
        self.assertEqual(len(docs.files), 1)
        chemin = next(iter(docs.files))
        self.assertIn('Compte rendu de réunion', chemin)
        self.assertTrue(chemin.startswith('/Dossiers/DEMO/'))
        self.assertEqual(self.get('reunion', {'id': rid})['json']['reunion']['etat'], 'range')
        self.assertTrue(R.ranger(self.d, DURAND, rid, self.rev(rid), 'cle-r113-autre-0001', client=docs)['deja_range'])
        self.assertEqual(len(docs.files), 1)
        lignes = R.lignes_document(self.d, dict(self.d.db.execute('SELECT * FROM reunions56113 WHERE id=?', (rid,)).fetchone()))
        self.assertIn('Échéances évoquées (non inscrites à l’agenda)', lignes)
        self.assertTrue(any('Transcription automatique' in x for x in lignes))
        # audio : gardé jusqu'à « Supprimer l'audio »
        dossier = R.racine(self.d, rid)
        self.assertEqual(len(list(dossier.glob('*.wav'))), 2)
        out = self.post('supprimer-audio', {'id': rid, 'revision': self.rev(rid), 'cle': self.cle()})
        self.assertEqual(out['status'], '200 OK')
        self.assertFalse(dossier.exists())
        r = self.get('reunion', {'id': rid})['json']['reunion']
        self.assertFalse(r['audio_present'])
        self.assertTrue(r['transcription'])                                                     # transcription et compte rendu gardés
        out = self.post('supprimer', {'id': rid, 'revision': r['revision'], 'confirmation': R.CONFIRMATION, 'cle': self.cle()})
        self.assertEqual(out['json']['document_garde'], chemin)                                 # le document du dossier reste
        self.assertEqual(self.get('reunion', {'id': rid})['status'], '404 Not Found')
        self.assertEqual(self.d.db.execute('SELECT COUNT(*) FROM reunions56113_morceaux WHERE reunion=?', (rid,)).fetchone()[0], 0)

    def test_audio_garde_tant_que_la_transcription_n_est_pas_finie(self):
        rid = self.reunion()
        self.morceau(rid, 0)
        self.terminer(rid, 1)
        out = self.post('supprimer-audio', {'id': rid, 'revision': self.rev(rid), 'cle': self.cle()})
        self.assertEqual((out['status'], out['json']['error']), ('409 Conflict', 'transcription_inachevee'))
        self.assertTrue(R.racine(self.d, rid).exists())


class Concurrence(Commun):
    def test_morceau_pendant_la_suppression_ne_laisse_aucun_fichier(self):
        rid = self.reunion()
        ligne = R.charger(self.d, DURAND, rid)                              # lue avant que la suppression ne passe
        self.d.db.execute('DELETE FROM reunions56113 WHERE id=?', (rid,))    # suppression validée entre-temps (autre requête)
        self.d.db.commit()
        with patch.object(R, 'charger', return_value=ligne), self.assertRaisesRegex(Stop, 'introuvable'):
            R.morceau(self.d, DURAND, rid, 0, 0, base64.b64encode(wav()).decode(), self.cle())
        self.assertFalse(R.racine(self.d, rid).exists())

    def test_maintenance_efface_les_dossiers_orphelins(self):
        from agent import activity431
        rid = self.reunion()
        self.morceau(rid, 0)
        orphelin = R.racine(self.d, 'a' * 24)
        orphelin.mkdir(parents=True)
        (orphelin / '00000.wav').write_bytes(wav())
        autre = R.racine(self.d, 'pas-une-reunion')
        autre.mkdir(parents=True)
        activity431.maintenance(self.d)
        self.assertFalse(orphelin.exists())
        self.assertTrue(R.racine(self.d, rid).exists())                      # réunion vivante : audio gardé
        self.assertTrue(autre.exists())                                      # nom inconnu : jamais touché


class QuotaEtAbandon(Commun):
    def test_quota_par_compte_reglable_par_l_administrateur(self):
        rid = self.reunion()
        self.assertEqual(R.quota(self.d)['go'], 5)                                         # défaut : 5 Go par compte
        self.assertEqual(self.post('quota', {'go': 1, 'revision': 0})['status'], '403 Forbidden')
        self.assertEqual(self.post('quota', {'go': 1, 'revision': '0'}, qui=ADMIN)['status'], '200 OK')
        self.assertEqual(self.post('quota', {'go': 500, 'revision': '1'}, qui=ADMIN)['json']['error'], 'quota_invalide')
        autre = self.reunion()
        self.d.db.execute("INSERT INTO reunions56113_morceaux(reunion,rang,debut_ms,duree_ms,octets,sha256,etat) VALUES(?,?,?,?,?,?,?)",
                          (autre, 0, 0, 60000, 999_990_000, 'x' * 64, 'recu'))              # presque 1 Go déjà gardé par DURAND
        self.d.db.commit()
        refus = self.morceau(rid, 0)
        self.assertEqual((refus['status'], refus['json']['error']), ('507 Insufficient Storage', 'quota_audio_atteint'))
        self.assertFalse((R.racine(self.d, rid) / '00000.wav').exists())
        self.assertEqual(self.morceau(self.reunion(qui=MARTIN), 0, qui=MARTIN)['status'], '200 OK')   # l'autre compte n'est pas touché
        self.d.db.execute('UPDATE reunions56113 SET audio_supprime=1 WHERE id=?', (autre,))   # audio supprimé : quota libéré
        self.d.db.commit()
        self.assertEqual(self.morceau(rid, 0)['status'], '200 OK')
        self.assertEqual(self.get('liste')['json']['quota_octets'], 1_000_000_000)

    def test_disque_presque_plein_refus_clair(self):
        rid = self.reunion()
        with patch.object(R, '_espace_libre', return_value=R.MARGE_DISQUE + 1000):
            refus = self.morceau(rid, 0)
        self.assertEqual((refus['status'], refus['json']['error']), ('507 Insufficient Storage', 'espace_disque_insuffisant'))
        self.assertIn('Prévenez l’administrateur', refus['json']['message'])

    def test_reunion_abandonnee_audio_jamais_efface_automatiquement(self):
        """5.6.113 (conservation, décision du cabinet) : l'audio d'une réunion abandonnée n'est plus effacé par la maintenance ; il est
        signalé « à examiner » (rubrique Données et conservation) et seule une suppression confirmée l'efface."""
        from datetime import datetime, timedelta, timezone
        from agent import activity431
        rid = self.reunion()
        self.morceau(rid, 0)
        vieux = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat(timespec='seconds')
        self.d.db.execute('UPDATE reunions56113 SET updated=? WHERE id=?', (vieux, rid))
        self.d.db.commit()
        activity431.maintenance(self.d)
        r = self.get('reunion', {'id': rid})['json']['reunion']
        self.assertEqual(r['etat'], 'abandonnee')
        self.assertEqual(self.morceau(rid, 1)['json']['error'], 'etat_incompatible')         # plus de nouveau son
        self.d.db.execute('UPDATE reunions56113 SET abandonnee_le=? WHERE id=?', (vieux, rid))
        self.d.db.commit()
        R.maintenance(self.d)
        r = self.get('reunion', {'id': rid})['json']['reunion']
        self.assertTrue(r['audio_present'])                                                  # jamais effacé seul
        self.assertTrue(R.racine(self.d, rid).exists())
        from agent import conservation56113 as C
        dus = C.elements(self.d, 'reunions_abandonnees')
        self.assertEqual([x['id'] for x in dus], [rid])                                      # signalé à examiner

    def test_morceau_perdu_renvoye_et_liste_explicite_des_rangs(self):
        rid = self.reunion()
        self.morceau(rid, 0)
        self.morceau(rid, 2)                                      # le rang 1 a échoué deux fois ; le dernier segment (3) était vide
        out = self.post('terminer', {'id': rid, 'rangs': [0, 1, 2], 'revision': self.rev(rid), 'cle': self.cle()})
        self.assertEqual(out['status'], '409 Conflict')
        self.assertEqual((out['json']['error'], out['json']['manquants']), ('morceaux_manquants', [1]))   # la page sait quoi renvoyer
        self.assertEqual(self.morceau(rid, 1)['status'], '200 OK')
        out = self.post('terminer', {'id': rid, 'rangs': [0, 1, 2], 'revision': self.rev(rid), 'cle': self.cle()})
        self.assertEqual(out['status'], '200 OK', out['json'])
        self.assertEqual(self.get('reunion', {'id': rid})['json']['reunion']['morceaux'], 3)
        # un rang jamais reçu mais non demandé (segment vide non compté) ne bloque pas
        rid = self.reunion()
        self.morceau(rid, 0)
        self.morceau(rid, 2)
        out = self.post('terminer', {'id': rid, 'rangs': [0, 2], 'revision': self.rev(rid), 'cle': self.cle()})
        self.assertEqual(out['status'], '200 OK', out['json'])
        self.assertEqual(self.get('reunion', {'id': rid})['json']['reunion']['morceaux'], 2)
        for mauvais in ('0,1', [-1], [0.5], list(range(R.MAX_MORCEAUX + 1))):
            out = self.post('terminer', {'id': self.reunion(), 'rangs': mauvais, 'revision': 1, 'cle': self.cle()})
            self.assertEqual(out['json']['error'], 'parametre_invalide', mauvais)
        js = (ROOT / 'agent' / 'static' / 'v56113-reunions.js').read_text(encoding='utf-8')
        self.assertIn('pcmParRang', js)                           # le PCM reste en mémoire jusqu'à la fin acceptée
        self.assertIn("poster('terminer', { id: id, rangs: rangs()", js)
        self.assertIn('e.manquants', js)
        self.assertNotIn("morceaux: rang", js)                    # le nombre de segments n'est plus envoyé tel quel
        if shutil.which('node'):                                  # le script se charge (une erreur de syntaxe vide la page)
            r = subprocess.run(['node', '--check', str(ROOT / 'agent' / 'static' / 'v56113-reunions.js')], capture_output=True, text=True, encoding='utf-8')
            self.assertEqual(r.returncode, 0, r.stderr)

    def test_reunion_abandonnee_transcrite_avec_ce_qui_a_ete_recu(self):
        rid = self.reunion()
        self.morceau(rid, 0)
        self.d.db.execute("UPDATE reunions56113 SET etat='abandonnee', abandonnee_le=? WHERE id=?", (self.d.now(), rid))
        self.d.db.commit()
        self.assertEqual(self.terminer(rid, 1)['status'], '200 OK')


class ExportEtPage(Commun):
    def test_export_couvre_les_reunions(self):
        tables = {t[2]: t for t in export5688.tables_exportees()}
        for nom in ('reunions56113', 'reunions56113_morceaux', 'reunions56113_notes'):
            self.assertIn(nom, tables)
        self.assertEqual(tables['reunions56113'][4], 'matter')
        self.assertEqual(tables['reunions56113_morceaux'][4], ('reunion', 'reunions56113', 'id', 'matter'))
        self.assertIn('reunions56113', export5688.MODULES_DECLARANTS)

    def test_page_registre_et_traductions(self):
        from agent import fonctions5631, pages5636, standalone_auth
        self.assertIn('/reunions', pages5636.PAGES)
        self.assertEqual(fonctions5631.INDEX['reunions'][2], '/reunions')
        self.assertEqual(fonctions5631.FAMILLE['reunions'], 'agenda_taches')
        self.assertTrue(standalone_auth.allowed('assistant', 'POST', '/api440/m56113/reunions/creer'))
        html = R.page_html(self.d, self.auth, PREFIX, {}, {'dossier': 'DOS-001'})
        self.assertIn('même si la politique du cabinet autorise un modèle externe', html)
        self.assertNotIn('style=', html)
        for lang in ('fr', 'en', 'de', 'es'):
            cat = json.loads((ROOT / 'agent' / 'locales' / ('%s.json' % lang)).read_text(encoding='utf-8'))
            self.assertTrue(cat.get('fn.reunions.label') and cat.get('fn.reunions.desc'), lang)
            self.assertIn('reunions', json.loads((ROOT / 'agent' / 'aide' / ('%s.json' % lang)).read_text(encoding='utf-8')))
        js = (ROOT / 'agent' / 'static' / 'v56113-reunions.js').read_text(encoding='utf-8')
        self.assertNotIn('innerHTML', js)
        self.assertIn('getDisplayMedia', js)
        self.assertNotIn('http://', js)
        self.assertNotIn('https://', js)


if __name__ == '__main__':
    unittest.main()
