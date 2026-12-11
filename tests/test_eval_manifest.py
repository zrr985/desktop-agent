import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from evals.manifest import build_manifest


class EvalManifestTests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        for folder in ('app', 'evals', 'data/rag_samples', 'reports'):
            (self.root / folder).mkdir(parents=True, exist_ok=True)
        (self.root / 'app/tool.py').write_text('VALUE = 1\n', encoding='utf-8')
        (self.root / 'evals/cases.json').write_text('[]', encoding='utf-8')
        (self.root / 'data/rag_samples/sample.md').write_text('目标88%', encoding='utf-8')
        (self.root / '.env').write_text('API_KEY=private-file-key', encoding='utf-8')
        (self.root / 'reports/raw.json').write_text('private-response', encoding='utf-8')
        self.enterContext(patch('evals.manifest.git_state', return_value={'commit': 'abc', 'working_tree_dirty': True}))
        self.enterContext(patch('evals.manifest.load_client_config', return_value={
            'api_key': 'private-runtime-key', 'base_url': 'https://private-host.invalid',
            'timeout': 20.0, 'max_retries': 0,
        }))

    def build(self):
        return build_manifest(self.root, self.root / 'evals/cases.json')

    def test_no_config_values_or_runtime_data_are_saved(self):
        manifest = self.build()
        text = json.dumps(manifest)
        self.assertNotIn('private-file-key', text)
        self.assertNotIn('private-runtime-key', text)
        self.assertNotIn('private-host', text)
        self.assertNotIn('private-response', text)
        self.assertNotIn('.env', manifest['files'])
        self.assertNotIn('reports/raw.json', manifest['files'])
        self.assertEqual(manifest['model_config']['timeout'], 20.0)

    def test_source_and_corpus_changes_have_different_hashes(self):
        before = self.build()
        (self.root / 'app/tool.py').write_text('VALUE = 2\n', encoding='utf-8')
        (self.root / 'data/rag_samples/sample.md').write_text('目标90%', encoding='utf-8')
        after = self.build()
        for name in ('app/tool.py', 'data/rag_samples/sample.md'):
            self.assertNotEqual(before['files'][name], after['files'][name])

    def test_dataset_hash_and_dirty_state_are_explicit(self):
        result = self.build()
        self.assertEqual(result['case_file_sha256'], hashlib.sha256(b'[]').hexdigest())
        self.assertTrue(result['git']['working_tree_dirty'])
        self.assertFalse(result['server_state_verified'])

    def test_missing_model_config_does_not_block_local_manifest(self):
        with patch('evals.manifest.load_client_config', side_effect=ValueError('private-detail')):
            result = self.build()
        self.assertFalse(result['model_config']['locally_validated'])
        self.assertNotIn('private-detail', json.dumps(result))

    def test_missing_dataset_is_rejected_before_generating_manifest(self):
        with self.assertRaisesRegex(ValueError, '题集文件不存在'):
            build_manifest(self.root, self.root / 'evals/missing.json')
