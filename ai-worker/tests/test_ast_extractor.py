"""Tests for surgical AST context extraction with 1-hop helper resolution."""

from pathlib import Path

from app.ast_extractor import extract_context, parse_stack_trace_frames


def test_extracts_imports_enclosing_class_function_and_one_hop_helpers(tmp_path: Path) -> None:
    app_dir = tmp_path / "app"
    app_dir.mkdir()
    (app_dir / "__init__.py").write_text("", encoding="utf-8")

    (app_dir / "helpers.py").write_text(
        "def normalize_currency(raw: str) -> float:\n"
        "    return float(raw.strip())\n",
        encoding="utf-8",
    )

    service_code = (
        "from app.helpers import normalize_currency\n"
        "\n"
        "DEFAULT_TAX_RATE = 0.08\n"
        "\n"
        "def format_total(amount: float) -> str:\n"
        "    return f'{amount:.2f}'\n"
        "\n"
        "class InvoiceCalculator:\n"
        "    def _apply_tax(self, subtotal: float) -> float:\n"
        "        return subtotal * (1 + DEFAULT_TAX_RATE)\n"
        "\n"
        "    def compute_invoice(self, raw_subtotal: str) -> str:\n"
        "        value = normalize_currency(raw_subtotal)\n"
        "        taxed = self._apply_tax(value)\n"
        "        return format_total(taxed)\n"
    )
    (app_dir / "billing.py").write_text(service_code, encoding="utf-8")

    stack_trace = (
        "Traceback (most recent call last):\n"
        '  File "/usr/local/lib/python3.11/site-packages/fastapi/routing.py", line 191, in run_endpoint_function\n'
        '  File "/app/app/billing.py", line 13, in compute_invoice\n'
        "    value = normalize_currency(raw_subtotal)\n"
        "ValueError: could not convert string to float: 'abc'\n"
    )

    ctx = extract_context(stack_trace, tmp_path)
    assert len(ctx.slices) == 1
    sl = ctx.slices[0]
    assert sl.file_path == "app/billing.py"
    assert sl.language == "python"
    assert "DEFAULT_TAX_RATE = 0.08" in sl.imports_and_constants
    assert "from app.helpers import normalize_currency" in sl.imports_and_constants
    assert sl.enclosing_class is not None
    assert "class InvoiceCalculator:" in sl.enclosing_class
    assert "def compute_invoice" in sl.enclosing_function

    helper_names = {h.name for h in sl.helper_definitions}
    assert "normalize_currency" in helper_names
    assert "format_total" in helper_names
    assert "InvoiceCalculator._apply_tax" in helper_names


def test_non_python_fallback_line_window(tmp_path: Path) -> None:
    js_file = tmp_path / "src" / "handler.js"
    js_file.parent.mkdir(parents=True)
    js_file.write_text("\n".join(f"const line{i} = {i};" for i in range(1, 61)), encoding="utf-8")

    trace = "Error: boom\n    at handleRequest (/srv/src/handler.js:30:12)\n"
    ctx = extract_context(trace, tmp_path)
    assert len(ctx.slices) == 1
    assert ctx.slices[0].language == "js"
    assert "30: const line30 = 30;" in ctx.slices[0].enclosing_function


def test_filters_out_external_site_packages_frames(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text("x = 1\n", encoding="utf-8")
    trace = (
        "Traceback (most recent call last):\n"
        '  File "/usr/lib/python3.11/site-packages/uvicorn/main.py", line 10, in run\n'
        '  File "/container/app.py", line 1, in <module>\n'
    )
    frames = parse_stack_trace_frames(trace, tmp_path)
    assert len(frames) == 1
    assert frames[0].repo_relative_path == "app.py"
