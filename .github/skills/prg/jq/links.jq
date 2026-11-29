# 75/D.joinmiss_single: cross-file links for the planner.  Input: join.prg.jsonl (slurped);
# $S = schema.prg.json.  One line per linked table pair (best column pair, top 3 per table,
# same sheet+header pairs dropped as near-copies): A."col" ~ B."col" (n shared).
# Generic: no case names; built only from bin2md --join value overlap.
# r3: a pair of two numeric columns (schema type n: points, counts, hours) is a value coincidence,
# not a key -- dropped; a key stored as text on either side is kept.
($S[0].tables|map(select(.sqlname))|map({key:"\(.file)\u0000\(.sheet//"")", value:.sqlname})|from_entries) as $T
| ($S[0].tables|map(select(.sqlname))|map(.sqlname as $t|.columns[]|select(.type=="n")|{key:"\($t)\u0000\(.name)", value:true})|from_entries) as $N
| [.[]|select(.k==null and .verdict=="candidate" and .n_shared>=3 and .l.file!=.r.file)
   | {a:$T["\(.l.file)\u0000\(.l.sheet//"")"], b:$T["\(.r.file)\u0000\(.r.sheet//"")"], ah:.l.hdr, bh:.r.hdr, n:.n_shared, j:.jaccard, ss:(.l.sheet==.r.sheet and .l.hdr==.r.hdr)}
   | select(.a and .b and (.ss|not) and (($N["\(.a)\u0000\(.ah)"] and $N["\(.b)\u0000\(.bh)"])|not))
   | if .a > .b then {a:.b,b:.a,ah:.bh,bh:.ah,n,j,ss} else . end]
| group_by([.a,.b]) | map(max_by(.n))
| (map(.a,.b)|unique) as $all
| [$all[] as $t | map(select(.a==$t or .b==$t)) | sort_by(-.n) | .[:3][]] | unique_by([.a,.b]) | sort_by(.a, -.n)[]
| "\(.a).\"\(.ah)\" ~ \(.b).\"\(.bh)\" (\(.n) shared)"
