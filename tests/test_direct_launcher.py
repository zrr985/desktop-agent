"""Direct startup must apply to the model host only, before creating the SDK client."""

import os
import unittest
from unittest.mock import patch


class DirectLauncherTests(unittest.TestCase):
    def test_direct_keeps_proxy_for_other_hosts_and_existing_exclusions(self):
        from app.launcher import prefer_direct_model

        with patch.dict(
            os.environ,
            {"NO_PROXY": "localhost,.internal", "HTTPS_PROXY": "http://127.0.0.1:7897"},
            clear=True,
        ):
            prefer_direct_model("https://example.maas.aliyuncs.com/compatible-mode/v1")
            self.assertEqual(
                os.environ["NO_PROXY"], "localhost,.internal,example.maas.aliyuncs.com"
            )
            self.assertEqual(os.environ["HTTPS_PROXY"], "http://127.0.0.1:7897")

    def test_direct_keeps_windows_registry_proxy_for_other_hosts(self):
        from app.launcher import prefer_direct_model

        proxies = {"http": "http://proxy.test:80", "https": "http://proxy.test:80"}
        with (
            patch.dict(os.environ, {}, clear=True),
            patch("urllib.request.getproxies", return_value=proxies),
        ):
            prefer_direct_model("https://dashscope.aliyuncs.com/compatible-mode/v1")
            self.assertEqual(os.environ["NO_PROXY"], "dashscope.aliyuncs.com")
            self.assertEqual(os.environ["HTTPS_PROXY"], proxies["https"])
            self.assertEqual(os.environ["HTTP_PROXY"], proxies["http"])
