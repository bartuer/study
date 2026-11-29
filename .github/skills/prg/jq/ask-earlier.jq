def c(n): if length > n then .[:n] + "…" else . end;
def bytecap(n):
  if utf8bytelength <= n then . else
    . as $s | {lo:0, hi:length}
    | until(.lo >= .hi;
        ((.lo + .hi + 1) / 2 | floor) as $m
        | if ($s[:$m] | utf8bytelength) > n then .hi = $m - 1 else .lo = $m end)
    | $s[:.lo]
  end;
. as $logs
| (try ($memo | fromjson) catch {}) as $cache
| [range($count) as $i | ($i|tostring) as $k
 | (try ($ARGS.named["d"+$k] | split("\n") | map(select(length > 0) | fromjson)) catch null) as $data
 | {sid:$ARGS.named["sid"+$k],
    value:(if $data == null then null else ($data|digest) end),
    save:($data != null and ($data|any(.type == "session.shutdown")))}] as $digests
| ($cache + ($digests | map({key:.sid, value:.value}) | from_entries)) as $by_sid
| map(select(.built == $b and (.sid // "") != $me and ($scope == "" or .scope == $scope)))[-5:] as $lines
| $lines
| map(. + {digest:$by_sid[.sid // ""]}
    | ["- [\(.ts // "?") sid \((.sid // "?")[:8])] Q: \(.q // "" | c(200))",
       (.sql[:2][]? | "  SQL: \(c(400))"),
       (if (.cells|length) > 0 then "  CELLS: \(.cells[:3] | join(" | ") | c(300))" else empty end),
       (if .twins != null and (.twins|length) > 0 then "  TWINS: \(.twins|join(", "))" else empty end),
       (if .retry then "  FIX: \(.retry | c(200))" else empty end),
       (if .err then "  ERROR: \(.err | c(200))" else empty end),
       (if .digest then
          (if (.digest.chain // "") != "" then "  DID: \(.digest.chain | c(160))" else empty end),
          (.digest.errors[]? | "  FAILED: \(.tool) -> \(.result | c(160))"),
          (if (.digest.answer // "") != "" then "  ANSWERED: \(.digest.answer | c(240))" else empty end)
        else empty end)] | join("\n"))
| until((map(utf8bytelength + 1) | add // 0) <= 2900 or length <= 1; .[1:])
| (if length == 0 then "" else
    "EARLIER ON THIS FOLDER (reuse tables/twins/filters that worked; do not repeat these errors):\n" + join("\n")
   end | bytecap(3000)) as $block
| (if any($digests[]; .save) then
     ($logs | map(select(.sid|type=="string") | {key:.sid,value:true}) | from_entries) as $ids
     | ($cache + ($digests | map(select(.save) | {key:.sid,value:.value}) | from_entries)
        | with_entries(select($ids[.key]))) | "D\t\(tojson)"
   else empty end),
  ($lines[] | select(.sid != null and $cache[.sid] == null) | "M\t\(.sid)"),
  "H\t\([$block|split("\n")[]|select(startswith("- ["))]|length)\t\($block|utf8bytelength)",
  ($block | split("\n")[] | "P\t" + .)
