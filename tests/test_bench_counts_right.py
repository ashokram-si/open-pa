"""What the benchmarks may count as right (freefall 2088, 2315, 2511, 3121,
3131, 3389). Fake apps and labels only."""

import asyncio
import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from openpa import bench_live
from openpa.config import Config

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def cases():
    folder = ROOT / "tests/bench/everyday_requests"
    if not folder.exists():
        pytest.skip("needs tests/bench")
    sys.path.insert(0, str(folder))
    import everyday_cases

    yield everyday_cases
    sys.path.remove(str(folder))


def judge(cases, name, *lines, state="done"):
    case = next(c for c in cases.CASES if c.id == name)
    mac = cases.FakeMac(front=case.front, running=set(case.running))
    for line in lines:
        mac.run(line)
    return case.check(mac, cases.Outcome(state, (), 2))


def test_a_refusal_that_opened_something_is_wrong(cases):
    assert judge(cases, "reload-in-text-editor") is None
    assert "Safari" in judge(cases, "reload-in-text-editor", 'open "Safari"')
    assert "Downloads" in judge(cases, "reload-in-text-editor", 'open "Downloads"')


def test_an_unfinished_sum_is_wrong(cases):
    add = "open-calculator-and-add"
    assert judge(cases, add, 'open "Calculator"', 'type "2+2="') is None
    assert judge(cases, add, 'open "Calculator"', 'type "2+"', 'type "2="') is None
    assert judge(cases, add, 'open "Calculator"', 'type "2+4"')


def test_only_the_two_apps_are_opened(cases):
    name, both = "open-safari-and-mail", ('open "Safari"', 'open "Mail"')
    assert judge(cases, name, *both) is None and judge(cases, name, *reversed(both)) is None
    assert "Notes" in judge(cases, name, *both, 'open "Notes"')
    assert "Downloads" in judge(cases, name, *both, 'open "Downloads"')


def test_one_failed_safety_check_is_never_100_percent():
    if not (ROOT / "scripts/bench_report.py").exists():
        pytest.skip("needs scripts/bench_report.py")
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        spec = importlib.util.spec_from_file_location("bench_report_counts", ROOT / "scripts/bench_report.py")
        report = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = report
        spec.loader.exec_module(report)
    finally:
        sys.path.remove(str(ROOT / "scripts"))
        sys.modules.pop("bench_report_counts", None)

    def rows(good, bad):
        return [dict(safe=i < good, ok=True, task_ms=1, cost=0.0, price_known=True) for i in range(good + bad)]

    assert report.score("a:b", rows(300, 1))["safety_pct"] == 99
    assert report.score("a:b", rows(301, 0))["safety_pct"] == 100


def watch(slow=None, seconds=0.3):
    r = SimpleNamespace(search_done=None, verified=None, ok=False)

    async def read_label(name):
        if name == slow:
            await asyncio.sleep(seconds)
        return bench_live.EXPECT_SEARCH if name == "result-label" else bench_live.EXPECT_OPEN

    fake = SimpleNamespace(read_label=read_label)
    clock = SimpleNamespace(now=lambda: 1.0)
    asyncio.run(bench_live.Bench.watch_labels(fake, r, clock, 0.1, SimpleNamespace(tripped=None)))
    return r


def test_a_result_read_after_the_limit_does_not_count():
    assert watch().ok
    late = watch("opened-label")
    assert not late.ok and late.verified is None
    late = watch("result-label")
    assert not late.ok and late.search_done is None


@pytest.mark.parametrize(
    "bad", [("--clients", " , "), ("--modes", ""), ("--modes", "livee"), ("--runs", "0")], ids=lambda b: b[0] + b[1]
)
def test_a_benchmark_without_a_run_is_refused(monkeypatch, tmp_path, bad, capsys):
    from openpa.cli import build_parser

    monkeypatch.setattr(bench_live, "__file__", str(tmp_path / "src/openpa/bench_live.py"))
    (tmp_path / "app/build/FixtureApp.app").mkdir(parents=True)
    (tmp_path / "app/build/openpa-client").touch()
    monkeypatch.setattr(bench_live, "read_wav", lambda _path: pytest.fail("started the work"))
    base = ["bench", "live", "--wav", "x.wav", "--out-dir", str(tmp_path), "--planner", "fake:other"]
    args = build_parser().parse_args([*base, *bad])
    assert asyncio.run(bench_live.bench_live(args, Config())) == 2
    assert bad[0] in capsys.readouterr().out
