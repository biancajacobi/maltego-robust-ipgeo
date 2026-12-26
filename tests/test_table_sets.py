"""Both shipped table sets load, and ROBUSTGEO_TABLES selects between them."""
import json
import math
import os
import subprocess
import sys
from pathlib import Path

import pytest

MAL = Path(__file__).resolve().parent.parent / "maltego"
CODE = (
    "import json, geoloc, registry;"
    "c = geoloc._S_CALIBRATION['branches']['default'];"
    "print(json.dumps({'a': c['a'], 'b': c['b'], 'radius': geoloc._RADIUS_TABLE['ipinfo'],"
    " 'n': registry.registry_rates()['levels']['whois']['n']}))"
)


def load(table_set):
    env = {**os.environ}
    env.pop("ROBUSTGEO_TABLES", None)
    if table_set:
        env["ROBUSTGEO_TABLES"] = table_set
    out = subprocess.run([sys.executable, "-c", CODE], cwd=MAL, env=env, capture_output=True, text=True, check=True)
    return json.loads(out.stdout.strip().splitlines()[-1])


def p_miss(t, s):
    return 1.0 / (1.0 + math.exp(-(t["a"] + t["b"] * s)))


def test_default_is_the_reference_rule_set():
    t = load(None)
    assert t["n"] == 6839 and t["radius"] == 5.1
    assert round(p_miss(t, 3 / 7), 2) == 0.43 and round(p_miss(t, 5 / 7), 2) == 0.20


def test_earlier_set_reproduces_the_published_example():
    t = load("tables_2026-09")
    assert t["n"] == 8896 and t["radius"] == 5.3
    # the worked example of August and October 2026: 44 % and 19 %
    assert round(p_miss(t, 3 / 7), 2) == 0.44 and round(p_miss(t, 5 / 7), 2) == 0.19


def test_unknown_set_fails_loudly():
    with pytest.raises(subprocess.CalledProcessError):
        load("no_such_tables")


def test_both_sets_have_the_same_files():
    names = ("radius_table.json", "s_calibration.json", "registry_rates.json")
    for folder in (MAL, MAL / "tables_2026-09"):
        for n in names:
            assert json.loads((folder / n).read_text(encoding="utf-8"))["_meta"]["table_set"]
