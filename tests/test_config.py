import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from app.core import config


class ConfigTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        self.env_file = Path(folder) / '.env'
        self.enterContext(patch.object(config, 'ENV_FILE', self.env_file, create=True))
        self.enterContext(patch.dict(os.environ, {}, clear=True))

    def write_env(self, key='file-key', url='https://example.invalid/v1'):
        self.env_file.write_text(
            f'DASHSCOPE_API_KEY="{key}"\nDASHSCOPE_BASE_URL={url}\n',
            encoding='utf-8-sig',
        )

    def test_reads_project_file_with_bom_without_mutating_environment(self):
        self.write_env()
        result = config.load_client_config()
        self.assertEqual(result['api_key'], 'file-key')
        self.assertEqual(result['base_url'], 'https://example.invalid/v1')
        self.assertNotIn('DASHSCOPE_API_KEY', os.environ)

    def test_environment_overrides_file(self):
        self.write_env()
        os.environ['DASHSCOPE_API_KEY'] = 'environment-key'
        self.assertEqual(config.load_client_config()['api_key'], 'environment-key')

    def test_explicit_empty_environment_is_rejected(self):
        self.write_env()
        os.environ['DASHSCOPE_API_KEY'] = '   '
        with self.assertRaisesRegex(ValueError, '缺少 DASHSCOPE_API_KEY'):
            config.load_client_config()

    def test_missing_file_reports_missing_key(self):
        with self.assertRaisesRegex(ValueError, '缺少 DASHSCOPE_API_KEY'):
            config.load_client_config()

    def test_reloads_file_for_each_check(self):
        self.write_env(key='first')
        self.assertEqual(config.load_client_config()['api_key'], 'first')
        self.write_env(key='second')
        self.assertEqual(config.load_client_config()['api_key'], 'second')

    def test_rejects_invalid_base_url_without_echoing_value(self):
        for url in ['ws-private-workspace', 'ftp://example.invalid', 'https://user:secret@example.invalid/v1', 'https://example.invalid:bad/v1']:
            with self.subTest(url=url):
                self.write_env(url=url)
                with self.assertRaises(ValueError) as caught:
                    config.load_client_config()
                self.assertIn('DASHSCOPE_BASE_URL', str(caught.exception))
                self.assertNotIn(url, str(caught.exception))
