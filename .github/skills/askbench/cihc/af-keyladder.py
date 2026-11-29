#!/usr/bin/env python3
"""plan 109 V.1 :test_tool: model-free key ladder for the 10 semantic-join cases h30c/S6/j01..j10.
For each case take the gold key column pair (af-gold.py jNN -> _jn(left, right, alias)) and count the distinct left
keys that find a right key at each rung, CUMULATIVELY (a key matched at rung i stays matched at i+1):
  r0 exact      raw strip equality (== S6.join.tsv exact_n)
  r1 idcanon    bin2md src/idcanon.h b2m_id_canon: ^[A-Za-z]{1,12}[\\s-_]*0*\\d+$ -> PREFIX.upper()+int(digits)
  r2 alnum      casefold + strip non-alnum + strip leading zeros
  r3 tokensort  casefold, alnum tokens (leading zeros stripped), sorted -> 'Last, First' == 'First Last'
  r4 digits     digits only, leading zeros stripped, non-empty (phone / code)
first = the first rung whose cumulative count reaches sem_n (the gold, which may use a hand alias), else ALIAS.
PASS = r0 == exact_n for 10/10 AND every case is at sem_n by r4 or labelled ALIAS.
usage: af-keyladder.py [OUT.tsv] [S6.join.tsv]"""
import importlib.util, os, re, sys
import pandas as pd
D = os.path.dirname(os.path.abspath(__file__))
sp = importlib.util.spec_from_file_location("afg", f"{D}/af-gold.py"); g = importlib.util.module_from_spec(sp); sp.loader.exec_module(g)

CAP = {}
_orig = g._jn


def _cap(cid, left, right, alias=None):
    CAP[cid] = (list(left), list(right), alias or {})
    _orig(cid, left, right, alias)


g._jn = _cap


def idcanon(s):
    m = re.fullmatch(r"([A-Za-z]{1,12})[\s\-_]*0*(\d+)", str(s).strip(" \t\n\r\f\v"))
    return m.group(1).upper() + str(int(m.group(2))) if m else None


def alnum(s):
    return re.sub(r"^0+(?=.)", "", re.sub(r"[^a-z0-9]", "", str(s).strip().lower()))


def tokensort(s):
    return " ".join(sorted(re.sub(r"^0+(?=.)", "", t) for t in re.findall(r"[a-z0-9]+", str(s).lower())))


def digits(s):
    d = re.sub(r"^0+(?=.)", "", re.sub(r"\D", "", str(s)))
    return d or None


RUNGS = [("r0", lambda s: str(s).strip()), ("r1", idcanon), ("r2", alnum), ("r3", tokensort), ("r4", digits)]


def ladder(left, right):
    R = [str(k).strip() for k in right if pd.notna(k)]
    L = [k for k in dict.fromkeys(left) if pd.notna(k)]
    hit, out = set(), []
    for _, f in RUNGS:
        rs = {f(k) for k in R} - {None, ""}
        hit |= {i for i, k in enumerate(L) if f(k) not in (None, "") and f(k) in rs}
        out.append(len(hit))
    return len(L), out


def main():
    jt = sys.argv[2] if len(sys.argv) > 2 else "/workspace/askbench-eval/h30.case/109/S6.join.tsv"
    ref = {r.cid: r for r in pd.read_csv(jt, sep="\t").itertuples()}
    rows, r0ok, ok = [], 0, 0
    for i in range(1, 11):
        cid = f"j{i:02d}"
        getattr(g, cid)(None)
        left, right, al = CAP[cid]; sem = g.JN[cid]["sem_n"]
        n, c = ladder(left, right)
        first = next((RUNGS[k][0] for k, v in enumerate(c) if v >= sem), "ALIAS")
        r0ok += c[0] == ref[cid].exact_n; ok += first != "" and (c[4] >= sem or first == "ALIAS")
        rows.append([cid, n, sem, *c, first, len(al)])
    hdr = ["cid", "left_n", "sem_n", "r0_exact", "r1_idcanon", "r2_alnum", "r3_tokensort", "r4_digits", "first_rung", "gold_alias_n"]
    out = "\n".join("\t".join(map(str, x)) for x in [hdr] + rows) + "\n"
    v = r0ok == 10 and ok == 10
    print(out + f"r0==exact_n {r0ok}/10; at sem_n by r4 or ALIAS {ok}/10; {'PASS' if v else 'FAIL'}")
    if len(sys.argv) > 1:
        open(sys.argv[1], "w").write(out)
    return 0 if v else 1


if __name__ == "__main__":
    sys.exit(main())
