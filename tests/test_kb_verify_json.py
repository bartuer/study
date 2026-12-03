"""kb_verify.first_json: the solver reply's JSON is found even when LaTeX braces come first (12-03, math xc-em-2019-li q13)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bin"))
from kb_verify import first_json  # noqa: E402


def test_latex_brace_before_json():
    txt = '数列 $\\{a_n\\}$ 的前 n 项和 $S_n$ ...\n{"answer": "a_n=n-2", "method": "反例"} 另 $\\{b_n\\}$'
    assert first_json(txt) == {"answer": "a_n=n-2", "method": "反例"}


def test_plain_and_nested():
    assert first_json('{"a": {"b": 1}}') == {"a": {"b": 1}}
