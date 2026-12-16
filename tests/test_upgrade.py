import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest

import upgrade


class UpgradeTests(unittest.TestCase):
    def test_settings_preserve_account_and_custom_limits(self):
        before = {'mail': {'host': 'imap.example.test', 'max_body_chars': 150000},
                  'ollama': {'model': 'local', 'num_ctx': 65536, 'max_context_chars': 100000},
                  'mode': 'drafts', 'matters_file': '/registry'}
        after = json.loads(upgrade.updated_config(json.dumps(before).encode()))
        self.assertEqual(after['mail']['host'], before['mail']['host'])
        self.assertEqual(after['mail']['max_body_chars'], before['mail']['max_body_chars'])
        self.assertEqual(after['ollama'], before['ollama'])
        self.assertEqual(after['matters_file'], before['matters_file'])
        self.assertEqual(after['mode'], before['mode'])
        self.assertEqual(after['rag']['embedding_model'],'qwen3-embedding:0.6b')
        self.assertTrue(after['automation']['sync_enabled'])
        self.assertFalse(after['automation']['index_all_enabled'])
        self.assertFalse(after['automation']['daily_digest_enabled'])
        self.assertTrue(after['automation']['reconcile_inbox_enabled'])
        self.assertEqual(after['portfolio']['active_days'],180)
        self.assertEqual(after['portfolio']['archive_days'],730)
        self.assertEqual(after['portfolio']['bootstrap_months'],18)
        self.assertTrue(after['document_projects']['enabled'])
        self.assertEqual(after['document_projects']['approval_minutes'],60)
        self.assertEqual(after['document_projects']['destination_subfolder'],
                         '20_Actes_et_conclusions/90_AxiorHub_Brouillons')
        self.assertEqual(after['nextcloud_documents']['max_generated_file_bytes'],20_000_000)
        self.assertTrue(after['autonomy']['enabled'])
        self.assertTrue(after['autonomy']['automatic_document_previews_enabled'])
        self.assertTrue(after['autonomy']['automatic_internal_files_enabled'])
        self.assertTrue(after['autonomy']['document_control_enabled'])
        self.assertTrue(after['autonomy']['diligence_proposals_enabled'])
        self.assertTrue(after['autonomy']['billing_proposals_enabled'])
        self.assertTrue(after['hearing']['enabled'])
        self.assertEqual(after['hearing']['approval_minutes'],60)
        self.assertTrue(after['word_legal']['clean_and_compared'])
        self.assertEqual(after['word_legal']['tracked_author'],'AxiorHub')
        self.assertTrue(after['orchestrator']['enabled'])
        self.assertTrue(after['orchestrator']['single_notification'])
        self.assertTrue(after['orchestrator']['automatic_mail_drafts_enabled'])
        self.assertTrue(after['orchestrator']['automatic_legal_projects_enabled'])
        self.assertTrue(after['production']['enabled'])
        self.assertEqual(after['production']['max_automatic_attempts'],3)
        self.assertTrue(after['opinions']['numeric_probability_forbidden'])
        self.assertTrue(after['cabinet_pilotage']['enabled'])
        self.assertEqual(after['cabinet_pilotage']['daily_capacity_minutes'],420)
        self.assertEqual(after['hybrid_routing']['mode'],'local')
        self.assertTrue(after['hybrid_routing']['anonymize_external'])
        self.assertTrue(after['hybrid_routing']['escalate_after_local_failure'])
        self.assertEqual(after['hybrid_routing']['excluded_matters'],[])

    def test_only_empty_false_discoveries_are_pruned_and_backed_up(self):
        with tempfile.TemporaryDirectory() as td:
            state=Path(td);registry=state/'registry-web.json'
            rows=[
                {'id':'GOOD','path':'/CABINET EXEMPLE/01 - Dossiers/GOOD - 20260001','discovered_at':'x','correspondents':[]},
                {'id':'FALSE','path':'/CABINET EXEMPLE/10 - IA/FAUX - 20260002','discovered_at':'x','correspondents':[]},
                {'id':'KEPT','path':'/CABINET EXEMPLE/10 - IA/LIE - 20260003','discovered_at':'x','correspondents':[{'email':'x@example.test','role':'client'}]},
            ]
            registry.write_text(json.dumps(rows))
            count,backup=upgrade.prune_false_discoveries(state,{'nextcloud':{'matter_roots':['/CABINET EXEMPLE/01 - Dossiers']}})
            self.assertEqual(count,1);self.assertTrue(Path(backup).is_file())
            self.assertEqual({x['id'] for x in json.loads(registry.read_text())},{'GOOD','KEPT'})


@unittest.skipUnless(hasattr(os, 'geteuid') and os.geteuid() == 0, 'Installation root simulée dans un dossier temporaire')
class UpgradeFilesystemTests(unittest.TestCase):
    def test_upgrade_from_56108_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.108'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.108',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_56109_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.109'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.109',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)
    def test_upgrade_from_56110_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.110'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.110',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)
    def test_upgrade_from_56111_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.111'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.111',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_56107_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.107'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.107',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_56106_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.106'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.106',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_56105_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.105'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.105',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_56104_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.104'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.104',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_56103_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.103'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.103',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_56102_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.102'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.102',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_56101_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.101'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.101',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_56100_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.100'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.100',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5699_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.99'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.99',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5698_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.98'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.98',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5697_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.97'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.97',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5696_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.96'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.96',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5695_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.95'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.95',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5694_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.94'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.94',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5693_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.93'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.93',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5692_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.92'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.92',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5691_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.91'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.91',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5690_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.90'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.90',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5689_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.89'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.89',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5688_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.88'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.88',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5687_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.87'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.87',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5686_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.86'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.86',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5685_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.85'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.85',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5684_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.84'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.84',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5683_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.83'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.83',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5682_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.82'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.82',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5681_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.81'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.81',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5680_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.80'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.80',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5679_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.79'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.79',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5678_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.78'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.78',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5677_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.77'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.77',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5676_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.76'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.76',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5675_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.75'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.75',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5674_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.74'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.74',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5673_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.73'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.73',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5672_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.72'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.72',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5671_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.71'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.71',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5670_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.70'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.70',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5669_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.69'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.69',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5668_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.68'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.68',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5667_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.67'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.67',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5666_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.66'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.66',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5665_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.65'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.65',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5664_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.64'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.64',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5663_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.63'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.63',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5662_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.62'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.62',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5661_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.61'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.61',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5660_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.60'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.60',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5659_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.59'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.59',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5658_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.58'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.58',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5657_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.57'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.57',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5656_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.56'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.56',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5655_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.55'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.55',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5654_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.54'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.54',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5653_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.53'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.53',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5652_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.52'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.52',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5651_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.51'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.51',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5650_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.50'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.50',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5649_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.49'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.49',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5648_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.48'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.48',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5647_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.47'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.47',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5646_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.46'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.46',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5645_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.45'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.45',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5644_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.44'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.44',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5643_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.43'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.43',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5642_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.42'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.42',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5641_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.41'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.41',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5640_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.40'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.40',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5639_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.39'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.39',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5638_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.38'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.38',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5637_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.37'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.37',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5636_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.36'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.36',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5635_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.35'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.35',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5634_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.34'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.34',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_5633_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.33'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual((receipt['previous_version'],receipt['target_version']),('5.6.33',upgrade.VERSION))
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)
    def test_upgrade_from_5632_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.32'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)
    def test_upgrade_from_5631_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.31'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)
    def test_upgrade_from_5630_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.30'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)
    def test_upgrade_from_5629_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.29'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)
    def test_upgrade_from_5628_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.28'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)
    def test_upgrade_from_5627_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.27'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)
    def test_upgrade_from_5626_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.26'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)
    def test_upgrade_from_5625_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.25'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)
    def test_upgrade_from_5624_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.24'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)
    def test_upgrade_from_5623_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.23'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)
    def test_upgrade_from_5622_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.22'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)
    def test_upgrade_from_5621_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.21'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)
    def test_upgrade_from_5620_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.20'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)
    def test_upgrade_from_5619_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.19'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)
    def test_upgrade_from_5618_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.18'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)
    def test_upgrade_from_5617_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.17'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)
    def test_upgrade_from_5616_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.16'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)
    def test_upgrade_from_5615_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.15'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)
    def test_upgrade_from_5614_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.14'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)
    def test_upgrade_from_5613_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.13'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)
    def test_upgrade_from_5612_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.12'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)
    def test_upgrade_from_5611_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.11'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)
    def test_upgrade_from_5610_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.10'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)
    def test_upgrade_from_569_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.9'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)
    def test_upgrade_from_568_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.8'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)
    def test_upgrade_from_567_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.7'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_430_is_supported_and_reversible(self):
        later=self.base/'releases'/'4.3.0'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)
        self.assertEqual(self.config.read_bytes(),self.before)
    def test_upgrade_from_440_is_supported_and_reversible(self):
        later=self.base/'releases'/'4.4.0'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)
    def test_upgrade_from_450_is_supported_and_reversible(self):
        later=self.base/'releases'/'4.5.0'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)
    def test_upgrade_from_460_is_supported_and_reversible(self):
        later=self.base/'releases'/'4.6.0'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)
    def test_upgrade_from_470_is_supported_and_reversible(self):
        later=self.base/'releases'/'4.7.0'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)
    def test_upgrade_from_490_is_supported_and_reversible(self):
        later=self.base/'releases'/'4.9.0'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)
    def test_upgrade_from_565_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.5'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)
    def test_upgrade_from_564_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.4'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)
    def test_upgrade_from_563_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.3'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)
    def test_upgrade_from_562_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.2'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)
    def test_upgrade_from_561_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.1'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)
    def test_upgrade_from_560_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.6.0'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)
    def test_upgrade_from_550_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.5.0'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)
    def test_upgrade_from_540_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.4.0'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)
    def test_upgrade_from_530_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.3.0'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)
    def test_upgrade_from_521_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.2.1'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)
    def test_upgrade_from_520_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.2.0'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)
    def test_upgrade_from_510_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.1.0'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)
    def test_upgrade_from_501_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.0.1'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)
    def test_upgrade_from_500_is_supported_and_reversible(self):
        later=self.base/'releases'/'5.0.0'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)
    def test_upgrade_from_480_is_supported_and_reversible(self):
        later=self.base/'releases'/'4.8.0'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)
    def test_database_backup_contains_committed_wal_pages_and_is_private(self):
        path=self.state/'desk.sqlite3';db=sqlite3.connect(path)
        db.execute('PRAGMA journal_mode=WAL');db.execute('CREATE TABLE fixture(value TEXT)')
        db.execute('INSERT INTO fixture VALUES(?)',('committed fixture',));db.commit()
        self.addCleanup(db.close);self.apply()
        receipt=json.loads(upgrade.receipt_path(self.base).read_text())
        backup=Path(receipt['database_backups'][0]);copy=sqlite3.connect(backup)
        try:self.assertEqual(copy.execute('SELECT value FROM fixture').fetchone()[0],'committed fixture')
        finally:copy.close()
        self.assertEqual(backup.stat().st_mode & 0o777,0o600)

    def test_upgrade_from_420_is_supported_and_reversible(self):
        later=self.base/'releases'/'4.2.0'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)
        self.assertEqual(self.config.read_bytes(),self.before)

    # ---------------------------------------------------------------- 5.6.34 (B13, T13)
    def test_reinstalling_the_same_version_promises_no_rollback(self):
        release=self.base/'releases'/upgrade.VERSION
        shutil.copytree(self.source,release)
        (self.base/'current').unlink();(self.base/'current').symlink_to(release)
        self.apply()                                           # même version : aucune migration
        self.assertFalse(upgrade.receipt_path(self.base).exists())
        with self.assertRaisesRegex(RuntimeError,'Aucun point de retour arrière disponible'):
            upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),release)   # rien n'a été modifié

    def test_second_install_is_idempotent_and_keeps_first_receipt(self):
        self.apply();first=upgrade.receipt_path(self.base).read_bytes()
        self.apply()
        self.assertEqual(upgrade.receipt_path(self.base).read_bytes(),first)
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),self.old)

    def test_interrupted_before_switch_changes_nothing(self):
        def quiesce():raise RuntimeError('arrêt simulé')
        with self.assertRaisesRegex(RuntimeError,'arrêt simulé'):
            upgrade.upgrade(self.source,self.base,self.config,self.state,quiesce=quiesce)
        self.assertEqual((self.base/'current').resolve(),self.old)
        self.assertFalse(upgrade.receipt_path(self.base).exists())
        self.assertEqual(self.config.read_bytes(),self.before)

    def test_interrupted_after_switch_can_roll_back(self):
        self.apply()                                           # bascule faite, services non redémarrés (simulation)
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),self.old)
        self.assertEqual((self.state/'documents.sqlite3').read_bytes(),b'index intact')

    def test_insufficient_disk_space_is_refused_before_any_change(self):
        from unittest import mock
        usage=shutil.disk_usage(self.base)
        with mock.patch.object(upgrade.shutil,'disk_usage',return_value=usage._replace(free=1)):
            with self.assertRaisesRegex(RuntimeError,'Espace disque insuffisant'):
                self.apply()
        self.assertEqual((self.base/'current').resolve(),self.old)
        self.assertFalse((self.base/'releases'/upgrade.VERSION).exists())

    def test_damaged_receipt_refuses_rollback_without_change(self):
        self.apply();upgrade.receipt_path(self.base).write_text('{incomplet')
        with self.assertRaisesRegex(RuntimeError,'illisible'):
            upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.base = root/'opt'
        self.old = self.base/'releases'/'3.6.1'
        self.old.mkdir(parents=True)
        self.source = root/'package'
        self.source.mkdir()
        for folder, text in [(self.old, 'original'), (self.source, 'correctif')]:
            (folder/'code.py').write_text(text)
            (folder/'MANIFEST.sha256').write_text(hashlib.sha256(text.encode()).hexdigest()+'  code.py\n')
        (self.base/'current').symlink_to(self.old)
        self.config = root/'config.json'
        self.before = json.dumps({'mode': 'observe', 'mail': {'max_body_chars': 100000},
                                  'ollama': {'num_ctx': 49152, 'max_context_chars': 90000}}).encode()
        self.config.write_bytes(self.before)
        self.config.chmod(0o640)
        self.state = root/'state'
        self.state.mkdir()
        (self.state/'documents.sqlite3').write_bytes(b'index intact')
        (root/'matters.json').write_bytes(b'registre intact')

    def apply(self):
        upgrade.upgrade(self.source, self.base, self.config, self.state)

    def test_reçu_mentionne_le_pilotage_d_open_webui_installe(self):   # 5.6.113 (lot 6) : chemin de production (install.sh et paquet Debian)
        from unittest.mock import patch
        systemd = Path(self.tmp.name)/'systemd'
        systemd.mkdir()
        vus = []

        def installer(release, sd, lanceur, demandes, sauvegardes, **k):
            vus.append((Path(release).name, sd))
            return {'lanceur': str(lanceur), 'ecrits': [str(sd/'axiorhub-openwebui-demande.path')], 'sauvegardes': [], 'active': True}
        with patch.object(upgrade, 'BASE', self.base), patch.object(upgrade, 'SYSTEMD', systemd),                 patch.object(upgrade, 'LAUNCHER', Path(self.tmp.name)/'absent'), patch.object(upgrade, 'OPENWEBUI_LAUNCHER', Path(self.tmp.name)/'absent2'),                 patch.object(upgrade, 'install_openwebui_control', installer), patch.object(upgrade.subprocess, 'run', lambda *a, **k: None):
            self.apply()
        receipt = json.loads(upgrade.receipt_path(self.base).read_text())
        self.assertEqual(receipt['openwebui_control']['ecrits'], [str(systemd/'axiorhub-openwebui-demande.path')])
        self.assertEqual(vus, [(upgrade.VERSION, systemd)])

    def test_round_trip_preserves_state_and_permissions(self):
        self.apply()
        self.assertEqual((self.base/'current').resolve().name, upgrade.VERSION)
        self.assertEqual(self.config.read_bytes(), self.before)
        self.assertEqual(json.loads(self.config.read_bytes())['mail']['max_body_chars'], 100000)
        self.assertEqual(self.config.stat().st_mode & 0o777, 0o640)
        self.apply()  # Idempotent; original backup is retained.
        upgrade.rollback(self.base, self.config, self.state)
        self.assertEqual(self.config.read_bytes(), self.before)
        self.assertEqual((self.base/'current').resolve(), self.old)
        self.assertEqual((self.state/'documents.sqlite3').read_bytes(), b'index intact')
        self.assertEqual((self.config.parent/'matters.json').read_bytes(), b'registre intact')

    def test_upgrade_from_351_rolls_back_to_same_release(self):
        later=self.base/'releases'/'3.5.1'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink()
        (self.base/'current').symlink_to(later)
        self.apply()
        self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)
        self.assertEqual(self.config.read_bytes(),self.before)

    def test_upgrade_from_381_is_supported_and_reversible(self):
        later=self.base/'releases'/'3.8.1'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_390_is_supported_and_reversible(self):
        later=self.base/'releases'/'3.9.0'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_391_is_supported_and_reversible(self):
        later=self.base/'releases'/'3.9.1'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_392_is_supported_and_reversible(self):
        later=self.base/'releases'/'3.9.2'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_393_is_supported_and_reversible(self):
        later=self.base/'releases'/'3.9.3'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_400_is_supported_and_reversible(self):
        later=self.base/'releases'/'4.0.0'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_410_is_supported_and_reversible(self):
        later=self.base/'releases'/'4.1.0'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_upgrade_from_411_is_supported_and_reversible(self):
        later=self.base/'releases'/'4.1.1'
        shutil.copytree(self.old,later)
        (self.base/'current').unlink();(self.base/'current').symlink_to(later)
        self.apply();self.assertEqual((self.base/'current').resolve().name,upgrade.VERSION)
        upgrade.rollback(self.base,self.config,self.state)
        self.assertEqual((self.base/'current').resolve(),later)

    def test_modified_old_release_is_refused(self):
        (self.old/'code.py').write_text('changed')
        with self.assertRaises(RuntimeError):
            self.apply()
        self.assertEqual(self.config.read_bytes(), self.before)
        self.assertEqual((self.base/'current').resolve(), self.old)

    def test_busy_worker_blocks_upgrade(self):
        with upgrade.locked(self.state):
            with self.assertRaisesRegex(RuntimeError, 'traitement est en cours'):
                self.apply()
        self.assertEqual(self.config.read_bytes(), self.before)

    def test_changed_config_survives_rollback(self):
        self.apply()
        self.config.write_bytes(self.before+b' ')
        upgrade.rollback(self.base, self.config, self.state)
        self.assertEqual(self.config.read_bytes(),self.before+b' ')

    def test_service_quiescence_holds_processing_lock_and_preserves_auth(self):
        auth=self.config.parent/'ui-auth.json';auth.write_bytes(b'credentials unchanged')
        called=[]
        def quiesce():
            with self.assertRaises(RuntimeError):
                with upgrade.locked(self.state):pass
            called.append(True)
        upgrade.upgrade(self.source,self.base,self.config,self.state,quiesce=quiesce)
        self.assertEqual(called,[True])
        self.assertEqual(auth.read_bytes(),b'credentials unchanged')
        upgraded=json.loads(self.config.read_bytes())
        self.assertEqual(upgraded['mail']['max_body_chars'],json.loads(self.before)['mail']['max_body_chars'])
        self.assertEqual(self.config.read_bytes(),self.before)
        self.assertEqual(upgraded['ollama'],json.loads(self.before)['ollama'])
        self.assertEqual(upgraded['mode'],'observe')


if __name__ == '__main__':
    unittest.main()
