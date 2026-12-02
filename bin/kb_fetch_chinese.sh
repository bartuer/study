#!/usr/bin/env bash
# kb_fetch_chinese -- plan 10 Phase C: every Chinese (yuwen) source as one command (re-runnable, rows upserted by id).
#   bash bin/kb_fetch_chinese.sh            # fetch into kb/chinese/raw/<id>/ (git-lfs) + kb/chinese/sources.jsonl
# Sources measured 2026-12-02 on c12 (fix.archive/40):
#   bjgk-2016/2017       Beijing paper (gkcms / gkb-cms oss); bjgk-2016-key / -2017-key = separate answer pdfs (same oss)
#   bjgk-2018            eol.cn .docx (paper + answers) -> pdf (LibreOffice, CJK font)
#   bjgk-2019            eol.cn 10 page images -> one pdf; key: no public file (eol answer article = 22 ad banners) -> unavailable
#   bjgk-2020            xdf.cn pdf (paper + answers, 20 p)
#   bjgk-2021            gaokaobang oss .docx (questions only) -> pdf; key: no public file found -> unavailable + reason
#   bjgk-2022            eol.cn "original paper" 9 page images; bjgk-2022-key = eol "analysis edition" 25 page images
#   bjgk-2023            static-gkcx pdf (paper + answers + analysis, 14 p); bjgk-2023-key = its answer-only pdf (5 p)
#   bjgk-2024            zizzs cdn pdf (paper + answers, 17 p)
#   bjgk-2025            jhgk.cn pdf (questions only); key: no public file found -> unavailable + reason
#   tb-pep-*             national unified (tongbian, PEP) Chinese e-textbooks (smartedu), kb_fetch.py textbooks
#   gkb-chinese/gkmm-chinese  GAOKAO-Bench / GAOKAO-MM national Chinese (Apache-2.0), kind db, rank 5
set -euo pipefail
cd "$(dirname "$0")/.."
F="python3 bin/kb_fetch.py"; S=chinese; K=kb/$S
LIC="personal study (hskb); public web copy of the official paper"
UA="Mozilla/5.0"
PY=python3; for p in /tmp/tts-venv/bin/python /tmp/kbvenv/bin/python; do [ -x $p ] && { PY=$p; break; }; done   # img2pdf
TMP=$(mktemp -d /tmp/kbyw.XXXX); trap 'rm -rf "$TMP"' EXIT
mkdir -p "$K/raw/inbox"

get() {  # url dest [referer] -- curl with retries (img.eol.cn / cdn hosts drop connections now and then)
  for i in 1 2 3 4 5; do curl -sSfL -m 300 -A "$UA" ${3:+-e "$3"} -o "$2" "$1" 2>/dev/null && [ -s "$2" ] && return 0; sleep $((i * 3)); done
  echo "download failed: $1" >&2; return 1
}
imgs_pdf() {  # out.pdf referer url... -- page images -> one pdf (img2pdf; PIL when an image has alpha)
  local out=$1 ref=$2; shift 2; local n=0 files=()
  for u in "$@"; do n=$((n + 1)); f=$(printf "%s/pg%03d.%s" "$TMP" $n "${u##*.}"); get "$u" "$f" "$ref"; files+=("$f"); done
  $PY - "$out" "${files[@]}" <<'EOF'
import sys
out, files = sys.argv[1], sys.argv[2:]
try:
    import img2pdf; open(out, "wb").write(img2pdf.convert(files))
except Exception:
    from PIL import Image
    im = [Image.open(f).convert("RGB") for f in files]; im[0].save(out, save_all=True, append_images=im[1:])
EOF
  rm -f "$TMP"/pg[0-9]*.*
}
eol_pages() {  # out.pdf base_url page_stem npages -- eol.cn article split into _N pages, one W0*.jpg per page
  local out=$1 B=$2 stem=$3 np=$4 urls=() n p img
  for n in $(seq 1 "$np"); do
    p="$B/$stem$([ "$n" = 1 ] || echo _$((n - 1))).shtml"
    img=$(curl -sL -m 60 -A "$UA" "$p" | grep -oE 'src="\.?/?W0[0-9]+\.(jpg|png|jpeg)"' | head -1 | sed -E 's/src="\.?\/?//; s/"$//')
    [ -n "$img" ] || { echo "eol page $p: no page image" >&2; return 1; }
    urls+=("$B/$img")
  done
  imgs_pdf "$out" "$B/$stem.shtml" "${urls[@]}"
}
docx_pdf() {  # url out.pdf -- .doc/.docx -> pdf via LibreOffice (needs a CJK font, else every glyph is a box)
  fc-list :lang=zh | grep -q . || { echo "install fonts-noto-cjk first (soffice needs a CJK font)" >&2; exit 1; }
  local ext=${1##*.}; get "$1" "$TMP/in.$ext"
  (cd "$TMP" && soffice --headless --convert-to pdf "in.$ext" >/dev/null 2>&1); mv "$TMP/in.pdf" "$2"; rm -f "$TMP/in.$ext"
}
paper() {  # id year kind url title [note]
  $F file $S "$1" "$4" --year "$2" --kind "$3" --rank 1 --region beijing --license "$LIC" --title "$5" ${6:+--note "$6"}
}
local_paper() {  # id year kind src url title [note]
  $F file $S "$1" "$4" --name paper.pdf --url "$5" --year "$2" --kind "$3" --rank 1 --region beijing --license "$LIC" \
     --title "$6" ${7:+--note "$7"}
}
nokey() {  # year reason
  $F none $S "bjgk-$1-key" --year "$1" --kind pdf-digital --rank 1 --region beijing --status unavailable \
     --title "Beijing gaokao $1 Chinese (yuwen) -- official answer key" --reason "$2"
}

paper bjgk-2016 2016 pdf-digital https://gkcms.oss-cn-beijing.aliyuncs.com/attachs/ohr/2016/06/07/154444_57567b6c1e0ac.pdf \
  "Beijing gaokao 2016 Chinese (yuwen) -- questions"
paper bjgk-2016-key 2016 pdf-digital https://gkcms.oss-cn-beijing.aliyuncs.com/attachs/ohr/2016/06/07/155958_57567efe4219d.pdf \
  "Beijing gaokao 2016 Chinese (yuwen) -- reference answers"
paper bjgk-2017 2017 pdf-digital https://gkb-cms.oss-cn-beijing.aliyuncs.com/attachs/ohr/2017/06/07/141447_593799d7637d3.pdf \
  "Beijing gaokao 2017 Chinese (yuwen) -- questions"
paper bjgk-2017-key 2017 pdf-digital https://gkb-cms.oss-cn-beijing.aliyuncs.com/attachs/ohr/2017/06/07/165429_5937bf451fed1.pdf \
  "Beijing gaokao 2017 Chinese (yuwen) -- reference answers"
docx_pdf https://gaokao.eol.cn/bei_jing/dongtai/201806/W020220527578576687930.doc "$TMP/p18.pdf"
local_paper bjgk-2018 2018 pdf-digital "$TMP/p18.pdf" https://gaokao.eol.cn/bei_jing/dongtai/201806/t20180607_1606171.shtml \
  "Beijing gaokao 2018 Chinese (yuwen) -- questions + reference answers" "eol.cn .doc (W020220527578576687930) converted via LibreOffice"
urls=(); for n in $(seq 1 10); do urls+=("https://img.eol.cn/e_images/gk/2019shiti/bj/bjyw$n.jpg"); done
imgs_pdf "$TMP/p19.pdf" https://gaokao.eol.cn/ "${urls[@]}"
local_paper bjgk-2019 2019 photo "$TMP/p19.pdf" https://gaokao.eol.cn/bei_jing/dongtai/201906/t20190615_1664352.shtml \
  "Beijing gaokao 2019 Chinese (yuwen) -- questions (10 page images)" "eol.cn img 2019shiti/bj/bjyw1..10.jpg assembled into one pdf"
# 2019 key: eol's "2019 Beijing Chinese answers" article (t20190615_1664355, 22 pages) is 22 copies of one 535x300
# ad banner (MEASURED 2026-12-02: one md5 for all 22, MinerU found no text) and sina's article holds thumbnails only
nokey 2019 "no public answer file found 2026-12-02: the eol answer article (t20190615_1664355) is 22 copies of an ad banner, sina's article has thumbnails only. Phase E derives answers (cross-verified) or the owner adds a key to raw/inbox/"
paper bjgk-2020 2020 pdf-digital http://file.xdf.cn/uploads/201019/157_20101917515278NyYjveqGWvGZ7Z.pdf \
  "Beijing gaokao 2020 Chinese (yuwen) -- questions + answers (xdf.cn)"
docx_pdf https://gaokaobang.oss-cn-beijing.aliyuncs.com/attachs/ohr/2021/11/01/145700_617f8fbc830cf.docx "$TMP/p21.pdf"
local_paper bjgk-2021 2021 pdf-digital "$TMP/p21.pdf" https://gaokaobang.oss-cn-beijing.aliyuncs.com/attachs/ohr/2021/11/01/145700_617f8fbc830cf.docx \
  "Beijing gaokao 2021 Chinese (yuwen) -- questions" "gaokaobang .docx converted via LibreOffice"
nokey 2021 "no public answer file found 2026-12-02: eol free.eol.cn/gx/gkst/2021bjyw.doc is behind a JS challenge (EDU-SecEdge); wenku/51jiaoxi are login-only. Phase E derives answers (cross-verified) or the owner adds a key to raw/inbox/"
eol_pages "$TMP/p22.pdf" https://gaokao.eol.cn/shiti/yw/202212 t20221202_2259065 9
local_paper bjgk-2022 2022 photo "$TMP/p22.pdf" https://gaokao.eol.cn/shiti/yw/202212/t20221202_2259065.shtml \
  "Beijing gaokao 2022 Chinese (yuwen) -- questions (original paper, 9 page images)" "eol.cn word-version original paper rendered as page images"
eol_pages "$TMP/k22.pdf" https://gaokao.eol.cn/shiti/yw/202212 t20221202_2259064 25
local_paper bjgk-2022-key 2022 photo "$TMP/k22.pdf" https://gaokao.eol.cn/shiti/yw/202212/t20221202_2259064.shtml \
  "Beijing gaokao 2022 Chinese (yuwen) -- questions + answers + analysis (25 page images)" "eol.cn analysis edition (解析版), pages 1-2 repeat the paper's first pages"
paper bjgk-2023 2023 pdf-digital https://static-gkcx.gaokao.cn/upload/zhenti/20230913/1694585669_4250.pdf \
  "Beijing gaokao 2023 Chinese (yuwen) -- questions + answers + analysis"
paper bjgk-2023-key 2023 pdf-digital https://static-gkcx.gaokao.cn/upload/zhenti/20230913/1694585696_1666.pdf \
  "Beijing gaokao 2023 Chinese (yuwen) -- answers"
paper bjgk-2024 2024 pdf-digital "https://cdn.zizzs.com/1724229012120%E5%8C%97%E4%BA%AC2024%E5%B9%B4%E9%AB%98%E8%80%83%E8%AF%AD%E6%96%87%E8%AF%95%E9%A2%98%E5%8F%8A%E7%AD%94%E6%A1%88.pdf" \
  "Beijing gaokao 2024 Chinese (yuwen) -- questions + answers"
paper bjgk-2025 2025 pdf-digital https://www.jhgk.cn/upload/file/20250708/1751941949359096440.pdf \
  "Beijing gaokao 2025 Chinese (yuwen) -- questions"
nokey 2025 "no public answer file found 2026-12-02 (static-gkcx / eol / gaokzx searched; wenku is login-only). Phase E derives answers (cross-verified) or the owner adds a key to raw/inbox/"

# textbooks: the national unified edition (tongbian = PEP for Chinese; one tree for every district)
$F textbooks $S "*" --prefix tb-pep   # 5 books: bixiu upper/lower, xuanze bixiu upper/middle/lower

# open databases (C.3), national, rank 5
GKB=https://raw.githubusercontent.com/OpenLMLab/GAOKAO-Bench/main
GKMM=https://raw.githubusercontent.com/OpenMOSS/GAOKAO-MM/main
DBNOTE="0 Beijing items (GAOKAO-Bench covers national papers only); national practice pool, imported by Phase D mapping"
d=$K/raw/gkb-chinese; mkdir -p $d
for f in Subjective_Questions/2010-2022_Chinese_Language_Ancient_Poetry_Reading.json \
         Subjective_Questions/2010-2022_Chinese_Language_Classical_Chinese_Reading.json \
         Subjective_Questions/2010-2022_Chinese_Language_Famous_Passages_and_Sentences_Dictation.json \
         Subjective_Questions/2010-2022_Chinese_Language_Language_and_Writing_Skills_Open-ended_Questions.json \
         Subjective_Questions/2010-2022_Chinese_Language_Literary_Text_Reading.json \
         Subjective_Questions/2010-2022_Chinese_Language_Practical_Text_Reading.json \
         Objective_Questions/2010-2022_Chinese_Modern_Lit.json; do get "$GKB/Data/$f" "$d/${f##*/}"; done
get "$GKB/LICENSE" $d/LICENSE
$F file $S gkb-chinese "$GKB/Data/Objective_Questions/2010-2022_Chinese_Lang_and_Usage_MCQs.json" --name 2010-2022_Chinese_Lang_and_Usage_MCQs.json \
  --kind db --rank 5 --region national --url https://github.com/OpenLMLab/GAOKAO-Bench --license "Apache-2.0 (OpenLMLab/GAOKAO-Bench)" \
  --title "GAOKAO-Bench national Chinese 2010-2022 (MCQ + 6 subjective sets; question/answer/analysis)" --note "$DBNOTE"
d=$K/raw/gkmm-chinese; mkdir -p $d/img
get "$GKMM/LICENSE" $d/LICENSE
curl -sSf https://api.github.com/repos/OpenMOSS/GAOKAO-MM/git/trees/main?recursive=1 \
  | python3 -c 'import sys,json; [print(e["path"]) for e in json.load(sys.stdin)["tree"] if e["path"].startswith("Data/2010-2023_Chinese_Pratical_Lit/") and e["type"]=="blob"]' \
  | while read -r p; do [ -s "$d/img/${p##*/}" ] || get "$GKMM/$p" "$d/img/${p##*/}"; done
$F file $S gkmm-chinese "$GKMM/Data/2010-2023_Chinese_Pratical_Lit.json" --name 2010-2023_Chinese_Pratical_Lit.json \
  --kind db --rank 5 --region national --url https://github.com/OpenMOSS/GAOKAO-MM --license "Apache-2.0 (OpenMOSS/GAOKAO-MM)" \
  --title "GAOKAO-MM national Chinese practical-text reading with figures 2010-2023" --note "$DBNOTE"

# 5-3: owner-supplied only; inbox sniffed
$F none $S wuyan-sannian --kind pdf-scan --rank 4 --region beijing --status awaiting-owner \
  --title "5-3 (Five Years of Gaokao, Three Years of Mock), Beijing Chinese (yuwen) volumes" \
  --reason "paid book, no web download (plan 10 Sources 3); owner drops the PDFs into raw/inbox/"
$F inbox $S
python3 bin/kb.py check $S --sources
