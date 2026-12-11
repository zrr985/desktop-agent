import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from evals.manifest import build_manifest
from evals.conditions import verify_conditions


class EvalConditionsTests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        (self.root / 'app').mkdir()
        (self.root / 'evals').mkdir()
        (self.root / 'reports').mkdir()
        self.code = self.root / 'app/tool.py'
        self.code.write_text('VALUE=1', encoding='utf-8')
        self.cases = self.root / 'evals/cases.json'
        self.cases.write_text('[]', encoding='utf-8')
        (self.root / 'evals/other.json').write_text('[]', encoding='utf-8')
        self.enterContext(patch('evals.manifest.git_state', return_value={'commit':'abc', 'working_tree_dirty':False}))
        self.enterContext(patch('evals.manifest.load_client_config', return_value={'api_key':'secret-key', 'base_url':'https://private.invalid', 'timeout':20, 'max_retries':0}))
        self.path = self.root / 'reports/manifest.json'
        self.path.write_text(json.dumps(build_manifest(self.root, self.cases)), encoding='utf-8')

    def test_matching_manifest_returns_reference_and_no_server_claim(self):
        result = verify_conditions(self.path, self.root, self.cases)
        self.assertTrue(result['local_conditions_match'])
        self.assertFalse(result['server_state_verified'])
        self.assertEqual(result['git_commit'], 'abc')
        self.assertEqual(len(result['sha256']), 64)
        self.assertNotIn('secret-key', json.dumps(result))

    def test_modified_or_added_code_is_rejected(self):
        self.code.write_text('VALUE=2', encoding='utf-8')
        with self.assertRaises(ValueError):
            verify_conditions(self.path, self.root, self.cases)
        self.code.write_text('VALUE=1', encoding='utf-8')
        (self.root / 'app/new.py').write_text('NEW=True', encoding='utf-8')
        with self.assertRaises(ValueError):
            verify_conditions(self.path, self.root, self.cases)

    def test_wrong_dataset_is_rejected_even_if_bytes_match(self):
        with self.assertRaises(ValueError):
            verify_conditions(self.path, self.root, self.root / 'evals/other.json')

    def test_changed_git_or_dependency_condition_is_rejected(self):
        with patch('evals.manifest.git_state', return_value={'commit':'changed','working_tree_dirty':False}):
            with self.assertRaises(ValueError):
                verify_conditions(self.path, self.root, self.cases)
        saved = json.loads(self.path.read_text(encoding='utf-8'))
        saved['packages']['openai'] = 'incorrect-version'
        self.path.write_text(json.dumps(saved), encoding='utf-8')
        with self.assertRaises(ValueError):
            verify_conditions(self.path, self.root, self.cases)

    def test_changed_dataset_bytes_are_rejected(self):
        self.cases.write_text('[ ]', encoding='utf-8')
        with self.assertRaises(ValueError):
            verify_conditions(self.path, self.root, self.cases)
