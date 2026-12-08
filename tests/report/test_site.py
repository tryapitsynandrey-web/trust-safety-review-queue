import json
import re
import shutil
from pathlib import Path

import polars as pl
import pytest
from typer.testing import CliRunner

from triagedesk.cli import app
from triagedesk.pipeline import Summary, read_summary, run, write_summary
from triagedesk.policy import Policy
from triagedesk.report.build import backlog_bars, build_site, render_console
from triagedesk.report.console_data import console_payload
from triagedesk.report.readme import END, START, update_readme
from triagedesk.simulate import Config


@pytest.fixture(scope="module")
def outputs(
    scored: pl.DataFrame, policy: Policy, tmp_path_factory: pytest.TempPathFactory
) -> tuple[Summary, Path]:
    out = tmp_path_factory.mktemp("run")
    summary = run(scored, policy, Config(n_items=500, seed=1), out, n_train=1_000)
    write_summary(summary, out / "summary.json")
    return summary, out


def test_run_writes_items_qa_and_audit_log(outputs: tuple[Summary, Path]) -> None:
    summary, out = outputs
    assert {p.name for p in out.iterdir()} >= {"items.parquet", "qa.parquet", "audit.jsonl"}
    assert [o.order for o in summary.counterfactual] == ["priority", "fifo"]
    assert read_summary(out / "summary.json") == summary


def test_pages_render_and_make_no_external_requests(
    outputs: tuple[Summary, Path], policy: Policy, tmp_path: Path
) -> None:
    summary, out = outputs
    payload = console_payload(pl.read_parquet(out / "items.parquet"), policy)
    pages = build_site(summary, payload, tmp_path)
    for page in pages:
        html = page.read_text()
        assert not re.search(r'<(script|link|img)[^>]+(src|href)="https?://', html)
    report = (tmp_path / "index.html").read_text()
    assert "Priority order vs arrival order" in report
    assert "synthetic and seeded" in report


def test_console_embeds_untrusted_text_safely(policy: Policy, scored: pl.DataFrame) -> None:
    payload = {
        "policy": {"version": "v1", "signal_threshold": 0.5, "clauses": []},
        "items": [{"text": "</script><script>alert(1)</script>"}],
    }
    html = render_console(payload)
    assert "</script><script>alert(1)" not in html
    data = re.search(r'id="console-data">(.*?)</script>', html, re.S)
    assert data and json.loads(data.group(1))["items"][0]["text"].startswith("</script>")


def test_console_sample_is_priority_ordered_and_blurs_high_severity(
    outputs: tuple[Summary, Path], policy: Policy
) -> None:
    _, out = outputs
    cards = console_payload(pl.read_parquet(out / "items.parquet"), policy)["items"]
    priorities = [c["priority"] for c in cards]
    assert priorities == sorted(priorities, reverse=True)
    assert all(c["high_severity"] == (c["severity"] >= 3) for c in cards)


def test_backlog_bars_stack_inside_the_chart(outputs: tuple[Summary, Path]) -> None:
    summary, _ = outputs
    bars, top = backlog_bars(summary.week.backlog)
    assert top >= 10 and all(b.y >= 0 and b.y + b.h <= 200.01 for b in bars)
    assert backlog_bars([]) == ([], 0)


def test_readme_block_is_rewritten(outputs: tuple[Summary, Path], tmp_path: Path) -> None:
    summary, _ = outputs
    readme = tmp_path / "README.md"
    readme.write_text(f"intro\n{START}\nold\n{END}\noutro\n")
    update_readme(readme, summary)
    text = readme.read_text()
    assert (
        "old" not in text and "| Measure | Priority | FIFO |" in text and text.endswith("outro\n")
    )
    readme.write_text("no markers")
    with pytest.raises(ValueError):
        update_readme(readme, summary)


def test_cli_report_and_readme_need_a_run(tmp_path: Path) -> None:
    runner = CliRunner()
    r = runner.invoke(app, ["report", "--summary", str(tmp_path / "x.json")])
    assert r.exit_code == 2 and "triagedesk run" in r.output
    r = runner.invoke(app, ["run", "--cache-dir", str(tmp_path)])
    assert r.exit_code == 2 and "triagedesk fetch" in r.output


def test_cli_audit_prints_one_items_trail(outputs: tuple[Summary, Path]) -> None:
    _, out = outputs
    item_id = pl.read_parquet(out / "items.parquet")["item_id"][0]
    r = CliRunner().invoke(app, ["audit", str(item_id), "--out-dir", str(out)])
    assert r.exit_code == 0
    kinds = [json.loads(line)["kind"] for line in r.output.splitlines()]
    assert kinds[:2] == ["reported", "routed"]


def test_cli_report_renders_the_saved_console_sample(
    outputs: tuple[Summary, Path], policy: Policy, tmp_path: Path
) -> None:
    _, out = outputs
    renamed = policy.model_copy(
        update={
            "clauses": tuple(
                c.model_copy(update={"title": f"Custom {c.id}"}) for c in policy.clauses
            )
        }
    )
    payload = console_payload(pl.read_parquet(out / "items.parquet"), renamed)
    shutil.copy(out / "summary.json", tmp_path / "summary.json")
    (tmp_path / "console.json").write_text(json.dumps(payload))
    args = ["report", "--summary", str(tmp_path / "summary.json"), "--site", str(tmp_path / "site")]
    r = CliRunner().invoke(app, args)
    assert r.exit_code == 0, r.output
    assert "Custom TH-1" in (tmp_path / "site" / "console.html").read_text()
