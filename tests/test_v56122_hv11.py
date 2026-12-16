"""5.6.122 (lot HV, HV11) : « Mémoire des négociations » — un refus qui réapparaît (annexe, définition) est signalé.

Faux Nextcloud, aucun réseau, aucun modèle. Contrat FICTIF (ZORVAL / KERVILAC, DOS-001).
- Mémoire propre au dossier : refus, concessions, limites (avocat seulement), accords ; retrait conservé à l'historique ; journal sans texte.
- Retour du contrat : refus réapparu dans une annexe (critique), modifications suivies de l'autre partie (concession déjà accordée :
  information), clause identique dont la définition ou l'annexe a changé ; le résumé ne dit jamais « réglé ».
"""
import io
import json
import re
import unittest
import zipfile

import test_agent as fixtures
import test_v440_office as t440
from agent import bibliotheque5639 as L, negociation56122 as N
from agent.common import Stop
from agent.desk import Desk

DOSSIER = '/Dossiers/DEMO/'
ENVOYE = DOSSIER + 'Contrat fictif ZORVAL v3.docx'
REVENU = DOSSIER + 'Contrat fictif ZORVAL v3 - retour KERVILAC.docx'
AVOCAT = ('avocate', 'avocat')
V3 = ['CONTRAT DE PRESTATION', 'Article 1 — Définitions',
      '« Prix » désigne la somme forfaitaire de 120 000 € hors taxes.',
      'Article 5 — Paiement', 'Le Prix est payable à trente jours de la réception de la facture.',
      'Article 9 — Responsabilité', 'La responsabilité du Prestataire est limitée aux dommages directs, dans la limite du Prix.',
      'Article 12 — Pénalités', 'Les pénalités de retard sont calculées selon l’Annexe 2.',
      'Annexe 2 — Barème des pénalités', 'Pénalité de 0,1 % du Prix par jour de retard.']
REFUS = 'Le Prestataire renonce à tout plafond de responsabilité, y compris pour les dommages indirects.'


def docx(lignes, insertions=()):
    """Word fictif ; ``insertions`` : textes ajoutés en modification suivie (comme le ferait l'autre partie)."""
    raw = L.build_docx([(t, 'normal') for t in lignes], notice=False)
    if not insertions:
        return raw
    src = zipfile.ZipFile(io.BytesIO(raw))
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w') as z:
        for n in src.namelist():
            data = src.read(n)
            if n == 'word/document.xml':
                xml = data.decode('utf-8')
                paras = ''.join('<w:p><w:ins w:id="%d" w:author="KERVILAC" w:date="2026-12-14T10:00:00Z"><w:r><w:t xml:space="preserve">%s</w:t></w:r></w:ins></w:p>'
                                % (90 + i, t) for i, t in enumerate(insertions))
                xml = xml.replace('</w:body>', paras + '</w:body>') if '<w:sectPr' not in xml else re.sub(r'(<w:sectPr)', paras + r'\1', xml, count=1)
                data = xml.encode('utf-8')
            z.writestr(n, data)
    return out.getvalue()


class Base(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.desk = Desk(self.f.c)
        self.addCleanup(self.desk.db.close)
        self.nc = t440.FakeNextcloud()
        self.nc.add(ENVOYE, docx(V3))
        from agent import dossiers5697
        self.mid = dossiers5697.resoudre(self.desk, 'DOS-001') or 'DOS-001'

    def examiner(self, lignes, insertions=(), reference=ENVOYE):
        self.nc.add(REVENU, docx(lignes, insertions))
        return N.examiner(self.desk, AVOCAT, REVENU, reference, self.nc)

    def codes(self, v):
        return [(c['code'], c['gravite']) for c in v['constats']]


class Memoire(Base):
    def test_noter_lister_retirer_et_journal(self):
        v = N.examiner(self.desk, AVOCAT, ENVOYE, '', self.nc)
        mid = v['dossier']
        N.noter(self.desk, AVOCAT, mid, 'refus', 'Plafond de responsabilité', REFUS)
        N.noter(self.desk, AVOCAT, mid, 'limite', 'Prix', 'Ne pas descendre sous 110 000 €')
        p = N.positions(self.desk, mid, 'assistant')
        self.assertEqual(sorted(x['nature'] for x in p), ['limite', 'refus'])
        self.assertEqual(next(x for x in p if x['nature'] == 'limite')['texte'], '')          # teneur réservée à l'avocat
        with self.assertRaisesRegex(Stop, 'negociation_limite_reservee'):
            N.noter(self.desk, ('assistante', 'assistant'), mid, 'limite', 'Délai', 'x')
        with self.assertRaisesRegex(Stop, 'negociation_nature_invalide'):
            N.noter(self.desk, AVOCAT, mid, 'promesse', 'x', 'y')
        with self.assertRaisesRegex(Stop, 'negociation_texte_requis'):
            N.noter(self.desk, AVOCAT, mid, 'refus', 'x', '  ')
        refus = next(x for x in p if x['nature'] == 'refus')
        N.retirer(self.desk, AVOCAT, mid, refus['id'])
        self.assertEqual([x['nature'] for x in N.positions(self.desk, mid, 'avocat')], ['limite'])
        self.assertEqual(len(N.positions(self.desk, mid, 'avocat', toutes=True)), 2)          # l'historique reste
        audit = json.dumps([list(x) for x in self.desk.db.execute('SELECT * FROM audit')], ensure_ascii=False)
        self.assertNotIn('110 000', audit)
        self.assertNotIn('plafond', audit.lower())


class Retour(Base):
    def setUp(self):
        super().setUp()
        self.dossier = N.examiner(self.desk, AVOCAT, ENVOYE, '', self.nc)['dossier']

    def test_refus_reapparu_dans_une_annexe(self):
        N.noter(self.desk, AVOCAT, self.dossier, 'refus', 'Plafond de responsabilité', REFUS)
        lignes = V3 + ['Annexe 4 — Stipulations complémentaires', 'Le Prestataire renonce à tout plafond de responsabilité, y compris pour les dommages indirects.']
        v = self.examiner(lignes)
        c = v['constats'][0]
        self.assertEqual((c['code'], c['gravite'], c['section']), ('refus_reapparu', 'critique', 'annexe'))
        self.assertIn('sans marque de modification', c['detail'])
        self.assertIn('ne sont pas réglés', v['resume'])
        self.assertNotIn('réglé.', v['resume'])

    def test_refus_reformule_dans_une_definition_et_insere(self):
        N.noter(self.desk, AVOCAT, self.dossier, 'refus', 'Plafond de responsabilité', REFUS)
        v = self.examiner(V3, insertions=['« Dommages » désigne tous dommages ; le Prestataire renonce à tout plafond de responsabilité, y compris pour les '
                                          'dommages indirects.'])
        c = [x for x in v['constats'] if x['code'] == 'refus_reapparu']
        self.assertEqual(len(c), 1)
        self.assertEqual(c[0]['section'], 'definitions')
        self.assertIn('insérée en modification suivie', c[0]['detail'])

    def test_modifications_adverses_et_concession_deja_accordee(self):
        N.noter(self.desk, AVOCAT, self.dossier, 'concession', 'Délai de paiement', 'Le Prix est payable à quarante-cinq jours de la réception de la facture.')
        v = self.examiner(V3, insertions=['Le Prix est payable à quarante-cinq jours de la réception de la facture.',
                                          'Toute modification du cahier des charges est réputée acceptée sans écrit.'])
        mods = [(c['titre'], c['gravite']) for c in v['constats'] if c['code'] == 'modification_adverse']
        self.assertIn(('Concession déjà accordée', 'info'), mods)
        self.assertIn(('Modification proposée par l’autre partie', 'important'), mods)
        self.assertIn('à examiner', v['resume'])

    def test_definition_et_annexe_modifiees_clause_identique(self):
        lignes = list(V3)
        lignes[2] = '« Prix » désigne la somme forfaitaire de 120 000 € hors taxes, déduction faite des remises consenties.'
        lignes[-1] = 'Pénalité de 0,01 % du Prix par jour de retard, plafonnée à 1 % du Prix.'
        v = self.examiner(lignes)
        codes = {c['code'] for c in v['constats']}
        self.assertIn('definition_modifiee', codes)
        self.assertIn('annexe_modifiee', codes)
        d = [c for c in v['constats'] if c['code'] == 'definition_modifiee']
        self.assertTrue(any('payable à trente jours' in c['extrait'] for c in d))           # clause identique, sens changé
        self.assertTrue(all(c['sujet'] == 'Prix' for c in d))
        a = next(c for c in v['constats'] if c['code'] == 'annexe_modifiee')
        self.assertIn('Annexe 2', a['sujet'])

    def test_sans_reference_le_dit(self):
        v = self.examiner(V3, reference='')
        self.assertIn('Aucune version de référence', v['limites'][0])
        self.assertEqual(v['constats'], [])
        self.assertIn('relisez tout de même', v['resume'])


class Routes(Base):
    def test_routes(self):
        import test_v56106_envoi as T
        dossier = N.examiner(self.desk, AVOCAT, ENVOYE, '', self.nc)['dossier']

        def appel(route, corps, role='avocat', csrf='jeton'):
            brut = json.dumps(corps).encode()
            env = {'HTTP_X_AXIORHUB_USER': 'avocate', 'HTTP_X_AXIORHUB_ROLE': role, 'HTTP_ORIGIN': T.ORIGINE, 'HTTP_X_CSRF_TOKEN': csrf,
                   'CONTENT_TYPE': 'application/json', 'CONTENT_LENGTH': str(len(brut)), 'wsgi.input': io.BytesIO(brut)}
            out = N.api(env, self.desk, {'origin': T.ORIGINE, 'csrf': 'jeton'}, '/p', N.PREFIXE + route, {}, 'POST', self.nc)
            return out['status'][:3], json.loads(out['body'])
        self.assertEqual(appel('noter', {'matter': dossier, 'nature': 'refus', 'sujet': 'x', 'texte': REFUS})[0], '200')
        s, v = appel('positions', {'matter': dossier}, role='assistant')
        self.assertEqual((s, len(v['positions'])), ('200', 1))
        self.assertEqual(appel('noter', {'matter': dossier, 'nature': 'limite', 'texte': 'x'}, role='assistant')[0], '403')
        self.assertEqual(appel('positions', {'matter': dossier}, role='lecteur')[0], '403')
        self.assertEqual(appel('positions', {'matter': dossier}, csrf='faux')[0], '403')
        self.nc.add(REVENU, docx(V3 + ['Annexe 4', REFUS]))
        s, v = appel('examiner', {'path': REVENU, 'reference': ENVOYE})
        self.assertEqual((s, v['compte']['critique']), ('200', 1))
        from agent import standalone_auth
        self.assertTrue(standalone_auth.allowed('assistant', 'POST', '/api440/m56122/negociation/examiner'))
        self.assertFalse(standalone_auth.allowed('lecteur', 'POST', '/api440/m56122/negociation/examiner'))


if __name__ == '__main__':
    unittest.main()
