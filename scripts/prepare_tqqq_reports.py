"""Build the existing retrospective reports from TQQQ observations, not SOXL.

Rules and evaluation procedures are reused unchanged. Frozen results are not
retuned. The small compressed output is an application asset; expanded reports
and the temporary source CSV stay outside Git.
"""
import ast
import json
from pathlib import Path
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    import pandas as pd
    from tqqq_workspace import (
        CloneSource, DATA, GENERATED, _rewrite_text, engine_module, prepare_components,
        install, read_bundled_snapshot,
    )
    install()
    archive = DATA / "research-reports.zip"
    if archive.exists():
        print("Existing frozen TQQQ reports retained; no evaluation was repeated.")
        return
    output = GENERATED / "research-build"
    source_csv = GENERATED / "tqqq-study-prices.csv"
    state = read_bundled_snapshot()
    closes = pd.Series(state["history"]["prices"],
                       index=pd.to_datetime(state["history"]["dates"]), name="Close")
    closes = closes.loc[:"2026-10-20"].rename_axis("Date")
    source_csv.parent.mkdir(parents=True, exist_ok=True)
    closes.to_csv(source_csv)
    assets = dict(prepare_components())

    def load_script(name):
        path = ROOT / "scripts" / (name + ".py")
        text = _rewrite_text(path.read_text(), name=name)
        tree = CloneSource("app", assets, report_root=output).visit(ast.parse(text))
        # Replace only the input-file literals; all inputs are the same real
        # TQQQ closes, cropped to the protocol's already-fixed end date.
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and node.value == "docs/tqqq_signal_study_prices.csv":
                node.value = str(source_csv)
        ast.fix_missing_locations(tree)
        namespace = {"__name__": "tqqq_report_build", "__file__": str(path)}
        exec(compile(tree, str(path), "exec"), namespace)
        return tree, namespace

    # The short-term rule was already frozen/evaluated by prepare_tqqq_data.
    # Reuse those exact results and only run the report-rendering statements.
    tree, namespace = load_script("signal_validation_report")
    manifest = json.loads(engine_module("short_term_signal").MANIFEST.read_text())
    namespace.update(c=closes, frozen=manifest, result=manifest)
    function = next(node for node in tree.body if isinstance(node, ast.FunctionDef)
                    and node.name == "main")
    start = next(index for index, node in enumerate(function.body)
                 if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call)
                 and isinstance(node.value.func, ast.Attribute)
                 and node.value.func.attr == "mkdir")
    report = ast.Module(body=function.body[start:], type_ignores=[])
    exec(compile(ast.fix_missing_locations(report), str(ROOT / "scripts/signal_validation_report.py"), "exec"),
         namespace)

    _, namespace = load_script("k_validation_report")
    lock = output / "k_validation" / "protocol.json"
    if not lock.exists():
        namespace["main"]("freeze")
    if not (output / "k_validation" / "conclusion.json").exists():
        namespace["main"]("evaluate")
    for name, directory, marker in (
        ("price_scenario_validation_report", "price_scenario_validation", "summary.json"),
        ("channel_validation_report", "channel_validation", "conclusion.json"),
    ):
        if not (output / directory / marker).exists():
            _, namespace = load_script(name)
            namespace["main"]()
    temporary = archive.with_suffix(".tmp")
    with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as bundle:
        for path in sorted(output.rglob("*")):
            if path.is_file():
                bundle.write(path, str(path.relative_to(output)))
    temporary.replace(archive)
    print(f"TQQQ evidence saved: {archive.stat().st_size:,} compressed bytes.")


if __name__ == "__main__":
    main()
