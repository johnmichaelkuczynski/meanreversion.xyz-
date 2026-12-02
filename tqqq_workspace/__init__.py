"""An instrument-isolated clone of the existing page, not a second model.

The legacy page and its helpers bind their instrument in Python/JavaScript.
Load that same application in a private namespace, exchanging the primary
SOXL ticker with its TQQQ comparison. Authentication, Stripe, credentials,
database connections, and the two original pages remain shared and unchanged.
No third-party or user-provided source is loaded by this module.
"""
import ast
import gzip
import hashlib
import importlib
import importlib.abc
import importlib.util
import json
import linecache
import os
from pathlib import Path
import re
import sys
import threading
import types
import uuid
import zipfile
import shutil
import tempfile

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = "tqqq_workspace.engine"
DATA = ROOT / "data" / "tqqq"
GENERATED = ROOT / "generated-artifacts" / "tqqq-runtime"
_install_lock = threading.RLock()
_installed = False

# These services must never be cloned, reconfigured, or given different keys.
SHARED = frozenset({
    "auth", "billing", "google_oauth", "db", "database_config", "purchase_store",
    "stripe_webhook", "stripe_event_scope", "webhook_purchase",
    "ticker_purchase_routes", "openai_client", "anthropic_client",
    "clean_presentation", "price_labels", "app_analytics", "visitor_counter",
    "schwab_token_store",
})
WIDGETS = frozenset({
    "button", "download_button", "link_button", "text_input", "text_area",
    "number_input", "slider", "select_slider", "selectbox", "multiselect",
    "radio", "checkbox", "toggle", "date_input", "time_input", "file_uploader",
    "data_editor", "chat_input", "form", "form_submit_button", "tabs",
    "container", "popover", "pills", "segmented_control",
    "dataframe", "plotly_chart", "altair_chart", "vega_lite_chart",
})
_SWAP = {
    "SOXL": "TQQQ", "TQQQ": "SOXL", "soxl": "tqqq", "tqqq": "soxl",
    "Soxl": "Tqqq", "Tqqq": "Soxl",
}


def exchange_tickers(source):
    """Exchange both sides in one pass so the comparison cannot become self."""
    return re.sub(r"SOXL|TQQQ|soxl|tqqq|Soxl|Tqqq",
                  lambda match: _SWAP[match.group()], source)


def _source_modules():
    files = {path.stem: path for path in ROOT.glob("*.py")}
    for path in (ROOT / "area_lab").rglob("*.py"):
        name = ".".join(path.relative_to(ROOT).with_suffix("").parts)
        if name.endswith(".__init__"):
            name = name.removesuffix(".__init__")
        files[name] = path
    pending = [
        "app", "market_state_worker", "vol_surface", "call_risk_reward",
        "dislocation", "backtest_ui", "diagnostic", "backtest_sweep",
        "synthetic_user", "quality_control", "market_chat",
        "full_diagnostics", "diagnostics_test_runner",
        "k_validation", "price_scenario_validation",
    ]
    pending.extend(name for name in files if name.startswith("area_lab"))
    found = {}
    while pending:
        name = pending.pop()
        if name in found or name in SHARED or name not in files:
            continue
        found[name] = files[name]
        for node in ast.walk(ast.parse(files[name].read_text())):
            if isinstance(node, ast.ImportFrom) and node.module:
                if node.level == 0:
                    pending.append(node.module)
                    pending.append(node.module.split(".")[0])
            elif isinstance(node, ast.Import):
                pending.extend(alias.name.split(".")[0] for alias in node.names)
    return found


SOURCES = _source_modules()
TARGETS = {exchange_tickers(name): name for name in SOURCES}


def read_bundled_snapshot():
    with gzip.open(DATA / "last_known_market_state.json.gz", "rt") as source:
        return json.load(source)


def private_module(name):
    return f"{PACKAGE}.{name}" if name in TARGETS else name


def report_directory():
    """Restore genuine TQQQ evidence from a compact, versioned application asset."""
    archive = DATA / "research-reports.zip"
    if not archive.exists():
        return GENERATED / "research-unavailable"
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()[:16]
    target = GENERATED / "research" / digest
    if target.is_dir():
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = Path(tempfile.mkdtemp(prefix="extract-", dir=target.parent))
    try:
        with zipfile.ZipFile(archive) as source:
            if sum(item.file_size for item in source.infolist()) > 32 * 1024 * 1024:
                raise ValueError("TQQQ evidence archive is unexpectedly large.")
            for name in source.namelist():
                if Path(name).is_absolute() or ".." in Path(name).parts:
                    raise ValueError("Invalid evidence archive path.")
            source.extractall(temporary)
        try:
            temporary.rename(target)
        except OSError:
            if not target.is_dir():
                raise
    finally:
        if temporary.exists():
            shutil.rmtree(temporary)
    return target


def _rewrite_text(source, *, name):
    # Keep all existing hosts and contact addresses; only instrument path/query
    # parameters and application labels may change.
    protected = []

    def protect(match):
        protected.append(match.group())
        return f"__INSTRUMENT_HOST_{len(protected)-1}__"

    source = source.replace("tqqq_workspace", "__INSTRUMENT_RUNTIME_PACKAGE__")
    source = re.sub(r"https?://[A-Za-z0-9._:-]+|[\w.+-]+@[\w.-]+", protect, source)
    source = exchange_tickers(source)
    source = source.replace("__INSTRUMENT_RUNTIME_PACKAGE__", "tqqq_workspace")
    for index, text in enumerate(protected):
        source = source.replace(f"__INSTRUMENT_HOST_{index}__", text)
    source = re.sub(r"ProShares UltraPro QQQ", "__INSTRUMENT_COMPARISON_FUND__",
                    source, flags=re.IGNORECASE)
    source = re.sub(r"Direxion Daily Semiconductor Bull 3x(?: Shares)?",
                    "__INSTRUMENT_PRIMARY_FUND__", source, flags=re.IGNORECASE)
    source = re.sub("semiconductor ETF", "Nasdaq-100 ETF", source, flags=re.IGNORECASE)
    source = re.sub("semiconductor sector", "Nasdaq-100", source, flags=re.IGNORECASE)
    source = source.replace("__INSTRUMENT_PRIMARY_FUND__", "ProShares UltraPro QQQ")
    source = source.replace("__INSTRUMENT_COMPARISON_FUND__",
                            "Direxion Daily Semiconductor Bull 3X Shares")
    return source


def prepare_components():
    """Keep every frontend and its shared-script siblings in one versioned build."""
    directories = sorted(path for path in (ROOT / "components").iterdir() if path.is_dir())
    files = [(source, path) for source in directories
             for path in sorted(source.rglob("*")) if path.is_file()]
    fingerprint = hashlib.sha256(Path(__file__).read_bytes())
    for source, path in files:
        fingerprint.update(str(path.relative_to(ROOT / "components")).encode())
        fingerprint.update(path.read_bytes())
    base = GENERATED / fingerprint.hexdigest()[:16]
    for source in directories:
        directory = source.name
        target = base / directory
        target.mkdir(parents=True, exist_ok=True)
        for owner, path in files:
            if owner != source:
                continue
            output = target / path.relative_to(source)
            if not output.exists():
                output.parent.mkdir(parents=True, exist_ok=True)
                content = path.read_bytes()
                if path.suffix in {".html", ".js", ".css", ".svg", ".json"}:
                    text = _rewrite_text(content.decode(), name=directory)
                    if directory == "app_diagnostics":
                        text = text.replace("body:'{}'", "body:JSON.stringify({instrument:'TQQQ'})")
                    content = text.encode()
                temporary = output.parent / (path.name + "." + uuid.uuid4().hex + ".tmp")
                temporary.write_bytes(content)
                os.replace(temporary, output)
        yield directory, target


class CloneSource(ast.NodeTransformer):
    def __init__(self, name, assets, report_root=None):
        self.name = name
        self.assets = assets
        self.report_root = report_root if report_root is not None else report_directory()
        self.namespace_state = name not in {"account_header", "seo", "ticker_access"}

    def visit_ImportFrom(self, node):
        if node.level:
            package = (self.name if SOURCES[self.name].name == "__init__.py"
                       else self.name.rpartition(".")[0])
            node.module = importlib.util.resolve_name(
                "." * node.level + (node.module or ""), exchange_tickers(package),
            )
            node.level = 0
        if node.module in TARGETS:
            node.module = private_module(node.module)
        return node

    def visit_Import(self, node):
        for alias in node.names:
            if alias.name in TARGETS:
                original = alias.name
                alias.name = private_module(original)
                alias.asname = alias.asname or original
        return node

    def visit_Attribute(self, node):
        if (self.namespace_state and isinstance(node.value, ast.Name)
                and node.value.id == "st" and node.attr == "session_state"):
            return ast.copy_location(ast.Name(id="__instrument_state", ctx=node.ctx), node)
        return self.generic_visit(node)

    def visit_Name(self, node):
        # Filesystem lookups keep their original base directories, while frame
        # inspection must see a unique private module filename (see the loader).
        if node.id == "__file__":
            return ast.copy_location(
                ast.Name(id="__instrument_source_file", ctx=node.ctx), node,
            )
        return node

    def visit_BinOp(self, node):
        node = self.generic_visit(node)
        if (isinstance(node.op, ast.Div) and isinstance(node.right, ast.Constant)
                and node.right.value in self.assets
                and isinstance(node.left, ast.BinOp)
                and isinstance(node.left.op, ast.Div)
                and isinstance(node.left.right, ast.Constant)
                and node.left.right.value == "components"):
            node.right = ast.copy_location(
                ast.Constant(value=str(self.assets[node.right.value])), node.right,
            )
        return node

    def visit_Call(self, node):
        node = self.generic_visit(node)
        if (isinstance(node.func, ast.Name) and node.func.id == "import_module"
                and node.args):
            node.args[0] = ast.Call(
                func=ast.Name(id="__instrument_module", ctx=ast.Load()),
                args=[node.args[0]], keywords=[],
            )
        widget = (
            isinstance(node.func, ast.Attribute) and node.func.attr in WIDGETS
            or isinstance(node.func, ast.Name) and node.func.id in {
                "chart_component", "_component", "_controls", "_slider",
            }
        )
        if widget and self.namespace_state:
            for keyword in node.keywords:
                if keyword.arg == "key":
                    keyword.value = ast.Call(
                        func=ast.Name(id="__instrument_key", ctx=ast.Load()),
                        args=[keyword.value], keywords=[],
                    )
        return node

    def visit_Constant(self, node):
        if not isinstance(node.value, str):
            return node
        value = node.value
        for directory, target in self.assets.items():
            prefix = "components/" + directory
            if value == prefix or value.startswith(prefix + "/"):
                value = str(target) + value.removeprefix(prefix)
                break
        if self.name in {"market_state_store", "full_diagnostics"}:
            value = re.sub(r"\bmarket_state\b", "tqqq_market_state", value)
            value = re.sub(r"\bmarket_worker_health\b", "tqqq_market_worker_health", value)
            if value == "last_known_market_state.json":
                value = "tqqq/last_known_market_state.json"
        if self.name == "full_diagnostics" and value == "diagnostics_test_runner.py":
            value = "tqqq_diagnostics_test_runner.py"
        if self.name == "short_term_signal" and value == "short_term_rule.json":
            value = "tqqq/short_term_rule.json"
        # Historical results for SOXL are not evidence about TQQQ.
        if self.name == "k_validation_ui" and value.startswith("Observed failure:"):
            value = (
                "The TQQQ-specific tables below show the actual sample sizes, rank ties, "
                "and unavailable comparisons. Sparse or empty groups are not evidence of an edge."
            )
        if value.startswith("reports/"):
            value = str(self.report_root / value.removeprefix("reports/"))
        elif value == "reports":
            value = str(self.report_root)
        return ast.copy_location(ast.Constant(value=value), node)


def compile_clone(name, assets=None):
    original = TARGETS.get(name, name)
    path = SOURCES[original]
    source = _rewrite_text(path.read_text(), name=original)
    tree = CloneSource(original, assets or dict(prepare_components())).visit(ast.parse(source))
    support = ast.parse(
        "from tqqq_workspace.state import session_state as __instrument_state, widget_key as __instrument_key\n"
        "from tqqq_workspace import private_module as __instrument_module\n"
        f"__instrument_source_file = {str(path)!r}\n"
    ).body
    offset = 0
    while offset < len(tree.body) and (
        isinstance(tree.body[offset], ast.Expr) and isinstance(tree.body[offset].value, ast.Constant)
        or isinstance(tree.body[offset], ast.ImportFrom) and tree.body[offset].module == "__future__"
    ):
        offset += 1
    tree.body[offset:offset] = support
    ast.fix_missing_locations(tree)
    filename = str(GENERATED / "python" / path.relative_to(ROOT))
    # inspect.getmodule(frame) keys its module cache by filename. Sharing the
    # SOXL filename let either page overwrite the other's component registration.
    # A linecache entry also preserves inspect.getsource/cache hashing support.
    linecache.cache[filename] = (len(source), None, source.splitlines(keepends=True), filename)
    return compile(tree, filename, "exec")


def _configure_module(module, original):
    if original == "market_state_store":
        valid = module._valid_state
        module._valid_state = lambda payload: (
            valid(payload) and payload.get("instrument") == "TQQQ"
        )
        module._BUNDLED_SNAPSHOT = DATA / "last_known_market_state.json.gz"

        def read_snapshot():
            for path in (module._DISK_SNAPSHOT, module._BUNDLED_SNAPSHOT):
                try:
                    if path.suffix == ".gz":
                        with gzip.open(path, "rt") as source:
                            payload = json.load(source)
                    else:
                        payload = json.loads(path.read_text())
                    if module._valid_state(payload):
                        return payload
                except (OSError, ValueError, TypeError):
                    continue
            return None

        module._read_disk_snapshot = read_snapshot
    elif original == "full_diagnostics":
        module.TEST_GROUPS["TQQQ workspace isolation"] = ["test_tqqq_workspace.py"]
    elif original == "benchmark_quotes":
        read_quotes = module._read_quotes

        def read_with_soxl(custom=None):
            quotes = read_quotes(custom)
            if quotes is None:
                return None
            # The existing SOXL worker already maintains this real quote.
            # Reuse it only as an explicitly named comparison, never primary.
            state = importlib.import_module("market_state_store").load_state() or {}
            quote = state.get("quote") or {}
            if (isinstance(quote.get("price"), (int, float)) and quote["price"] > 0
                    and quote.get("observed_at")):
                quotes["SOXL"] = {**quote, "error": quote.get("feed_warning") or None}
            return quotes

        module._read_quotes = read_with_soxl
    elif original == "market_state_worker":
        module.LOCK_ID = 736_853_002
        recompute = module.recompute

        def for_tqqq(previous=None, **kwargs):
            if previous is not None and previous.get("instrument") != "TQQQ":
                raise ValueError("TQQQ worker cannot use another instrument's state.")
            # The unchanged engine validates once at the end; stamp its initial
            # empty state before it fills in real prices, signals, and overlays.
            if previous is None:
                previous = {
                    "instrument": "TQQQ", "version": 1, "history": {}, "quote": None,
                    "market_feed": {"points": [], "error": "Market feed unavailable"},
                    "snapshot": None, "signal": {}, "overlays": {},
                }
            return recompute(previous, **kwargs)

        original_history = module.download_history

        def history(symbol):
            if symbol in {"TQQQ", "SOXL", "QQQ", "TLT", "XLU", "GUSH"}:
                import pandas as pd
                from stock_chart_api import load_stock_history
                data = load_stock_history(symbol, start_date="1900-01-01", tiingo_only=True)
                return pd.DataFrame({"Close": data["prices"]}, index=pd.to_datetime(data["dates"]))
            return original_history(symbol)

        module.recompute = for_tqqq
        module.download_history = history


class InstrumentLoader(importlib.abc.Loader):
    def __init__(self, original):
        self.original = original

    def create_module(self, spec):
        return None

    def exec_module(self, module):
        module.__file__ = str(GENERATED / "python" / SOURCES[self.original].relative_to(ROOT))
        exec(compile_clone(exchange_tickers(self.original)), module.__dict__)
        _configure_module(module, self.original)


class InstrumentFinder(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.startswith(PACKAGE + "."):
            original = TARGETS.get(fullname[len(PACKAGE) + 1:])
            if original:
                return importlib.util.spec_from_loader(
                    fullname, InstrumentLoader(original),
                    is_package=SOURCES[original].name == "__init__.py",
                )
        return None


def install():
    global _installed
    with _install_lock:
        if _installed:
            return
        engine = types.ModuleType(PACKAGE)
        engine.__path__ = []
        engine.__package__ = PACKAGE
        sys.modules[PACKAGE] = engine
        sys.meta_path.insert(0, InstrumentFinder())
        _installed = True


def engine_module(original):
    install()
    return importlib.import_module(private_module(exchange_tickers(original)))


def render_page():
    install()
    # Each Streamlit execution needs fresh page globals. Helpers and fragments
    # are importable, while a user's chart data never becomes a module singleton.
    namespace = {
        "__name__": "tqqq_workspace.page",
        "__file__": str(ROOT / "app.py"),
        "__package__": "tqqq_workspace",
    }
    exec(compile_clone("app"), namespace)
