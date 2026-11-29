# 93 Z.1d (p54-finbench-169, h4.93z4): a model plan WHERE that samples ONE row per key on a big table
#   t.rowid = (SELECT MIN(n.rowid) FROM T n WHERE n.k = t.k ...)
# kept 250 of 1245 "new GL lines" (4/6 gold refs gone, recall 0.778).  Every such per-key MIN/MAX(rowid)
# equality term (correlated: the subquery names outer t.) is replaced by 1=1 (keep every row the rest of the WHERE keeps); other terms untouched.
# Input: one WHERE string.  Output: the rewritten WHERE (identical when no sampling term).
def close_at($s; $i):            # index of the ")" closing the "(" at $i
  def go($j; $d):
    if $j >= ($s|length) then -1
    else ($s[$j:$j+1]) as $c
      | if $c == "(" then go($j+1; $d+1)
        elif $c == ")" then (if $d == 1 then $j else go($j+1; $d-1) end)
        else go($j+1; $d) end end;
  go($i; 0);
def unsample:
  . as $s
  | ([match("t\\.\"?rowid\"?\\s*=\\s*\\(\\s*SELECT\\s+(MIN|MAX)\\s*\\(\\s*[A-Za-z0-9_]+\\.\"?rowid\"?\\s*\\)"; "gi")][0]) as $m
  | if $m == null then $s
    else ($m.offset + ($m.string | index("("))) as $p
      | close_at($s; $p) as $e
      | if $e < 0 or ($s[$p:$e+1] | test("(^|[^A-Za-z0-9_])t\\.") | not) then $s else ($s[0:$m.offset] + "1=1" + $s[$e+1:]) | unsample end
    end;
unsample
