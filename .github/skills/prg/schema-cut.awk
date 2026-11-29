# 107 D.2: cut schema.prg.sql to CAP bytes, never mid-table.  awk -v cap=N -v stats=FILE -f schema-cut.awk schema.prg.sql
# Rungs, first that fits wins: 0 whole file | 1 drop comment lines that are not a table's own banner (header block,
# FORM / SKIPPED notes) | 2 drop every comment (banners too) | 3 rung 2 and keep whole CREATE TABLE blocks in order
# while they fit.  stats FILE gets one line: kept total bytes rung (bytes = the output size).
function emit(s) { out = out s "\n" }
{ L[++n] = $0; sz += length($0) + 1 }
END {
  # tag each line: T = inside a CREATE TABLE block (start..closing ");"), B = banner comment directly above a CREATE,
  # C = other comment, E = blank, O = anything else (kept like a table line)
  intab = 0; total = 0
  for (i = 1; i <= n; i++) {
    if (intab) { tag[i] = "T"; blk[i] = nb; if (L[i] ~ /^\);[ \t]*$/) intab = 0; continue }
    if (L[i] ~ /^CREATE TABLE/) { nb = ++total; tag[i] = "T"; blk[i] = nb; intab = (L[i] !~ /\);[ \t]*$/); continue }
    if (L[i] ~ /^[ \t]*$/) { tag[i] = "E"; continue }
    if (L[i] ~ /^--/) { tag[i] = "C"; continue }
    tag[i] = "O"
  }
  for (i = 1; i < n; i++) if (tag[i] == "C" && tag[i+1] == "T" && L[i+1] ~ /^CREATE TABLE/) tag[i] = "B"
  rung = 0; kept = total
  if (sz > cap) {
    rung = 1; out = ""; prevE = 1
    for (i = 1; i <= n; i++) { if (tag[i] == "C") continue; if (tag[i] == "E") { if (prevE) continue; prevE = 1 } else prevE = 0; emit(L[i]) }
    if (length(out) > cap) {
      rung = 2; out = ""
      for (i = 1; i <= n; i++) if (tag[i] == "T" || tag[i] == "O") emit(L[i])
      if (length(out) > cap) {
        rung = 3; out = ""; kept = 0; stop = 0
        for (i = 1; i <= n && !stop; ) {
          if (tag[i] != "T") { i++; continue }
          b = blk[i]; s = ""
          while (i <= n && tag[i] == "T" && blk[i] == b) { s = s L[i] "\n"; i++ }
          if (length(out) + length(s) > cap) stop = 1; else { out = out s; kept++ }
        }
      }
    }
    printf "%s", out
  } else for (i = 1; i <= n; i++) print L[i]
  if (stats != "") printf "%d %d %d %d\n", kept, total, (rung ? length(out) : sz), rung > stats
}
