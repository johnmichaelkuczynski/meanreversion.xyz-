"""Static framework imports do not depend on the interactive upstream."""
from pathlib import Path
import tempfile
from unittest.mock import patch

from tornado.testing import AsyncHTTPTestCase
from tornado.web import Application

import fast_gateway


class FrameworkAssetTests(AsyncHTTPTestCase):
    def get_app(self):
        self.directory = tempfile.TemporaryDirectory()
        root = Path(self.directory.name)
        (root / "js").mkdir()
        (root / "js" / "index.test.js").write_text("export const loaded = true;")
        return Application([
            (r"/static/(.*)", fast_gateway.FrameworkAsset, {"path": str(root)}),
        ])

    def tearDown(self):
        super().tearDown()
        self.directory.cleanup()

    def test_native_import_works_while_streamlit_is_restarting(self):
        with patch.object(fast_gateway, "ready", False), \
                patch.object(fast_gateway, "BACKEND", "http://127.0.0.1:1"):
            result = self.fetch("/static/js/index.test.js")
        assert result.code == 200
        assert result.headers["Content-Type"] == "application/javascript"
        assert result.body == b"export const loaded = true;"
        assert "immutable" in result.headers["Cache-Control"]

    def test_missing_module_is_not_cached_or_replaced_with_html_success(self):
        result = self.fetch("/static/js/missing.js")
        assert result.code == 404
        assert result.headers["Cache-Control"] == "no-store"

    def test_etag_revalidation_does_not_turn_into_a_module_load_error(self):
        first = self.fetch("/static/js/index.test.js")
        result = self.fetch("/static/js/index.test.js",
                            headers={"If-None-Match": first.headers["ETag"]})
        assert result.code == 304
        assert result.body == b""


def test_framework_directory_contains_real_runtime_javascript():
    path = Path(fast_gateway.framework_asset_root())
    assert (path / "js").is_dir()
    assert any((path / "js").glob("index.*.js"))
