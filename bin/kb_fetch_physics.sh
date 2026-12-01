#!/usr/bin/env bash
# kb_fetch_physics -- plan 07 Phase C: every Physics source as one command (re-runnable, rows upserted by id).
#   bash bin/kb_fetch_physics.sh            # fetch into kb/physics/raw/<id>/ (git-lfs) + kb/physics/sources.jsonl
# Sources measured 2026-12-01 (fix.archive/35):
#   bjgk-2016..2019      Beijing science combined paper (physics = Q13-20, Q21-24); same files as kb/chemtry (LFS dedups)
#   bjgk-2016-key        2016 physics answers + analysis (gkcms oss); 2017/2018 answers are inside the paper pdf
#   bjgk-2019-key        2019 science combined answers (page images, same as kb/chemtry)
#   bjgk-2020..2025      separate Beijing physics paper (first separate paper 2020, 90 min / 100 pts)
#   bjgk-2020-key        24 solution page images (gaokao.com) -> one pdf
#   bjgk-2022            eol.cn .docx -> pdf (LibreOffice); bjgk-2022-key = 4 answer page images (eol.cn) -> one pdf
#   tb-pep-* / tb-jk-*   PEP + Jiaoke physics e-textbooks (smartedu), the two editions textbooks.jsonl maps
#   gkb-physics/gkmm-physics  GAOKAO-Bench / GAOKAO-MM national Physics (Apache-2.0), kind db, rank 5
set -euo pipefail
cd "$(dirname "$0")/.."
F="python3 bin/kb_fetch.py"; S=physics; K=kb/$S; CH=kb/chemtry/raw
LIC="personal study (hskb); public web copy of the official paper"
UA="Mozilla/5.0"
PY=python3; [ -x /tmp/tts-venv/bin/python ] && PY=/tmp/tts-venv/bin/python   # img2pdf lives there (kb_fetch.py)
TMP=$(mktemp -d /tmp/kbphy.XXXX); trap 'rm -rf "$TMP"' EXIT
mkdir -p "$K/raw/inbox"

get() {  # url dest -- curl with retries (cdn.gaokzx.com resets TLS intermittently)
  for i in 1 2 3 4 5; do curl -sSfL -m 300 -A "$UA" -o "$2" "$1" && [ -s "$2" ] && return 0; sleep $((i * 3)); done
  echo "download failed: $1" >&2; return 1
}
imgs_pdf() {  # out.pdf url... -- page images -> one pdf (img2pdf; PIL when an image has alpha)
  local out=$1; shift; local n=0 files=()
  for u in "$@"; do n=$((n + 1)); f=$(printf "%s/p%03d.%s" "$TMP" $n "${u##*.}"); get "$u" "$f"; files+=("$f"); done
  $PY - "$out" "${files[@]}" <<'EOF'
import sys
out, files = sys.argv[1], sys.argv[2:]
try:
    import img2pdf; open(out, "wb").write(img2pdf.convert(files))
except Exception:
    from PIL import Image
    im = [Image.open(f).convert("RGB") for f in files]; im[0].save(out, save_all=True, append_images=im[1:])
EOF
}
paper() {  # id year kind url title [note]
  $F file $S "$1" "$4" --year "$2" --kind "$3" --rank 1 --region beijing --license "$LIC" --title "$5" ${6:+--note "$6"}
}
local_paper() {  # id year kind src url title [note]
  $F file $S "$1" "$4" --name paper.pdf --url "$5" --year "$2" --kind "$3" --rank 1 --region beijing --license "$LIC" \
     --title "$6" ${7:+--note "$7"}
}

# 2016-2019: science combined paper, shared with chemistry (byte-identical copies; one LFS object)
local_paper bjgk-2016 2016 pdf-digital $CH/bjgk-2016/paper.pdf https://gaokao.eol.cn/shiti/zhenti/201606/t20160608_1410551.shtml \
  "Beijing gaokao 2016 science combined paper (physics Q13-20, Q21-24)" "same file as chemtry/bjgk-2016 (eol.cn .doc parts merged)"
paper bjgk-2016-key 2016 pdf-digital https://gkcms.oss-cn-beijing.aliyuncs.com/attachs/ohr/2016/06/08/152331_5757c7f3dcbc4.pdf \
  "Beijing gaokao 2016 physics -- answers + analysis"
local_paper bjgk-2017 2017 pdf-digital $CH/bjgk-2017/paper.pdf https://cdn.gaokzx.com/zixunzhan/202403/a5f9bd30-b293-4908-962f-4effe0a42522.pdf \
  "Beijing gaokao 2017 science combined paper with answers + analysis (physics Q13-20, Q21-24)" "same file as chemtry/bjgk-2017"
local_paper bjgk-2018 2018 pdf-digital $CH/bjgk-2018/paper.pdf https://cdn.gaokzx.com/zixunzhan/202403/1c29cb0f-61ae-4916-af20-c426cb0de980.pdf \
  "Beijing gaokao 2018 science combined paper with answers + analysis (physics Q13-20, Q21-24)" "same file as chemtry/bjgk-2018"
local_paper bjgk-2019 2019 photo $CH/bjgk-2019/paper.pdf https://gaokao.eol.cn/bei_jing/dongtai/201906/t20190610_1663199.shtml \
  "Beijing gaokao 2019 science combined paper (20 page images; physics Q13-20, Q21-24)" "same file as chemtry/bjgk-2019"
local_paper bjgk-2019-key 2019 photo $CH/bjgk-2019-key/paper.pdf https://gaokao.eol.cn/bei_jing/dongtai/201906/t20190615_1664359.shtml \
  "Beijing gaokao 2019 science combined -- answers (44 page images)" "same file as chemtry/bjgk-2019-key"

# 2020-2025: separate physics paper (90 min / 100 pts)
paper bjgk-2020 2020 pdf-digital https://cdn.gaokzx.com/zixunzhan/202403/b5b9f754-fccc-4391-94c3-87d94f57f8ea.pdf \
  "Beijing physics 2020 (first separate physics paper) -- questions only"
G=https://gaokaobang.oss-cn-beijing.aliyuncs.com/attachs/img/2021/02/25
imgs_pdf "$TMP/key20.pdf" $G/185447_603781f775910.png $G/185447_603781f7cbe26.png $G/185448_603781f83765f.png \
  $G/185448_603781f89b891.png $G/185449_603781f90b3c0.png $G/185449_603781f94df80.png $G/185449_603781f9a1b2f.png \
  $G/185450_603781fa1120e.png $G/185450_603781fa5159d.png $G/185450_603781faa72c5.png $G/185451_603781fb180b9.png \
  $G/185451_603781fb5f82b.png $G/185451_603781fbc742d.png $G/185452_603781fc327a8.png $G/185452_603781fc99c65.png \
  $G/185453_603781fd02229.png $G/185657_6037827942d50.png $G/185657_6037827998369.png $G/185657_60378279e9ada.png \
  $G/185658_6037827a455bb.png $G/185658_6037827a9beac.png $G/185658_6037827aedd2b.png $G/185659_6037827b4ef57.png \
  $G/185659_6037827b99e8f.png
local_paper bjgk-2020-key 2020 photo "$TMP/key20.pdf" https://www.gaokao.com/e/20210225/603782c026ade.shtml \
  "Beijing physics 2020 -- answers + worked solutions (24 page images)" "gaokao.com pages _1.._24, one solution image each, assembled into one pdf"
paper bjgk-2021 2021 pdf-digital https://cdn.gaokzx.com/zixunzhan/202403/94fefcb2-de40-4f7b-9f1f-b837ca02be2f.pdf \
  "Beijing physics 2021 with reference answers"
get https://gaokao.eol.cn/shiti/wl/202303/W020230314419033709237.docx "$TMP/paper.docx"
# a CJK font must be installed, else LibreOffice draws every Chinese glyph as an empty box (text layer intact,
# page images unreadable -- MEASURED 2026-12-01, plan 07 D: the vision split of the first conversion invented items)
fc-list :lang=zh | grep -q . || { echo "install fonts-noto-cjk first (soffice needs a CJK font)" >&2; exit 1; }
(cd "$TMP" && soffice --headless --convert-to pdf paper.docx >/dev/null 2>&1)
local_paper bjgk-2022 2022 pdf-digital "$TMP/paper.pdf" https://gaokao.eol.cn/shiti/wl/202303/t20230314_2324047.shtml \
  "Beijing physics 2022 -- questions" "eol.cn .docx W020230314419033709237 converted via LibreOffice"
E=https://gaokao.eol.cn/shiti/wl/202303
imgs_pdf "$TMP/key22.pdf" $E/W020230314433890647222.png $E/W020230314433890675946.png $E/W020230314433890693909.png \
  $E/W020230314433890719871.png
local_paper bjgk-2022-key 2022 photo "$TMP/key22.pdf" $E/t20230314_2324034.shtml \
  "Beijing physics 2022 -- reference answers (4 page images)" \
  "eol.cn answer page images assembled into one pdf (the page's .docx is the biology key, not physics)"
paper bjgk-2023 2023 pdf-digital https://static-gkcx.gaokao.cn/upload/zhenti/20230704/1688434218_5456.pdf \
  "Beijing physics 2023 -- questions + answers"
paper bjgk-2024 2024 pdf-digital https://paper-airplane.oss-cn-beijing.aliyuncs.com/2024/09/20/10055395e95a5e-1023-4c43-9e2a-1a04b16fd098.pdf \
  "Beijing physics 2024 -- questions + answers + analysis"
paper bjgk-2025 2025 pdf-digital https://static-gkcx.gaokao.cn/upload/zhenti/20250617/1750158260_9271.pdf \
  "Beijing physics 2025 -- questions + answers"

# textbooks (PEP + Jiaoke = the editions textbooks.jsonl maps; C.2)
$F textbooks $S "人教版" "教科版" --prefix tb-pep,tb-jk

# open databases (C.3), national, rank 5
GKB=https://raw.githubusercontent.com/OpenLMLab/GAOKAO-Bench/main
GKMM=https://raw.githubusercontent.com/OpenMOSS/GAOKAO-MM/main
DBNOTE="0 Beijing items (GAOKAO-Bench covers national papers only); national practice pool, imported by Phase D mapping"
d=$K/raw/gkb-physics; mkdir -p $d
get "$GKB/Data/Subjective_Questions/2010-2022_Physics_Open-ended_Questions.json" $d/2010-2022_Physics_Open-ended_Questions.json
get "$GKB/LICENSE" $d/LICENSE
$F file $S gkb-physics "$GKB/Data/Objective_Questions/2010-2022_Physics_MCQs.json" --name 2010-2022_Physics_MCQs.json \
  --kind db --rank 5 --region national --url https://github.com/OpenLMLab/GAOKAO-Bench --license "Apache-2.0 (OpenLMLab/GAOKAO-Bench)" \
  --title "GAOKAO-Bench national Physics 2010-2022 (MCQ + open-ended; question/answer/analysis)" --note "$DBNOTE"
d=$K/raw/gkmm-physics; mkdir -p $d/img
get "$GKMM/LICENSE" $d/LICENSE
curl -sSf https://api.github.com/repos/OpenMOSS/GAOKAO-MM/git/trees/main?recursive=1 \
  | python3 -c 'import sys,json; [print(e["path"]) for e in json.load(sys.stdin)["tree"] if e["path"].startswith("Data/2010-2023_Physics_MCQs/") and e["type"]=="blob"]' \
  | while read -r p; do [ -s "$d/img/${p##*/}" ] || get "$GKMM/$p" "$d/img/${p##*/}"; done
$F file $S gkmm-physics "$GKMM/Data/2010-2023_Physics_MCQs.json" --name 2010-2023_Physics_MCQs.json \
  --kind db --rank 5 --region national --url https://github.com/OpenMOSS/GAOKAO-MM --license "Apache-2.0 (OpenMOSS/GAOKAO-MM)" \
  --title "GAOKAO-MM national Physics MCQs with figures 2010-2023" --note "$DBNOTE"

# 5-3: owner-supplied only; inbox sniffed
$F none $S wuyan-sannian --kind pdf-scan --rank 4 --region beijing --status awaiting-owner \
  --title "5-3 (Five Years of Gaokao, Three Years of Mock), Beijing Physics volumes" \
  --reason "paid book, no web download (plan 07 Sources 3); owner drops the PDFs into raw/inbox/"
$F inbox $S
python3 bin/kb.py check $S --sources
