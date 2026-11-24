from pathlib import Path

from factory_poc.services.usage import parse_usage

FIX = Path(__file__).parent.parent / "fixtures" / "run"


def test_parse_usage_from_real_usage_file() -> None:
    u = parse_usage(FIX, usd_per_credit=0.01)
    assert u is not None
    assert u.ai_credits == 0.1045
    assert u.usd_estimate == 0.001
    assert (u.cache_read, u.cache_write, u.output) == (17665, 6699, 61)
    assert (u.input_total, u.reasoning) == (24368, 57)
    assert (u.model_calls, u.tool_calls) == (1, 2)


def test_missing_usage_file_gives_none(tmp_path: Path) -> None:
    assert parse_usage(tmp_path, 0.01) is None
