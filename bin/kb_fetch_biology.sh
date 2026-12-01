#!/usr/bin/env bash
# kb_fetch_biology -- plan 09 Phase C: every Biology source as one command (re-runnable, rows upserted by id).
#   bash bin/kb_fetch_biology.sh            # fetch into kb/biology/raw/<id>/ (git-lfs) + kb/biology/sources.jsonl
# Sources measured 2026-12-01 (fix.archive/32):
#   bjgk-2016..2019      Beijing science combined paper (biology = Q1-5, Q29-31); same files as kb/chemtry (LFS dedups)
#   bjgk-2016-key        2016 biology answers + analysis (gkcms oss); 2017/2018 answers are inside the paper pdf
#   bjgk-2019-key        2019 science combined answers (page images, same as kb/chemtry)
#   bjgk-2020..2025      separate Beijing biology papers (first separate paper 2020), answers inside or as -key
#   tb-pep-*             PEP biology e-textbooks (smartedu), kb_fetch.py textbooks
#   gkb-biology/gkmm-biology  GAOKAO-Bench / GAOKAO-MM national Biology (Apache-2.0), kind db, rank 5
set -euo pipefail
cd "$(dirname "$0")/.."
F="python3 bin/kb_fetch.py"; S=biology; K=kb/$S; CH=kb/chemtry/raw
LIC="personal study (hskb); public web copy of the official paper"
mkdir -p "$K/raw/inbox"

paper() {  # id year kind url title [note]
  $F file $S "$1" "$4" --year "$2" --kind "$3" --rank 1 --region beijing --license "$LIC" --title "$5" ${6:+--note "$6"}
}
local_paper() {  # id year kind src url title [note]
  $F file $S "$1" "$4" --name paper.pdf --url "$5" --year "$2" --kind "$3" --rank 1 --region beijing --license "$LIC" \
     --title "$6" ${7:+--note "$7"}
}

# 2016-2019: science combined paper, shared with chemistry (byte-identical copies; one LFS object)
local_paper bjgk-2016 2016 pdf-digital $CH/bjgk-2016/paper.pdf https://gaokao.eol.cn/shiti/zhenti/201606/t20160608_1410551.shtml \
  "Beijing gaokao 2016 science combined paper (biology Q1-5, Q29-31)" "same file as chemtry/bjgk-2016 (eol.cn .doc parts merged)"
paper bjgk-2016-key 2016 pdf-digital https://gkcms.oss-cn-beijing.aliyuncs.com/attachs/ohr/2016/06/14/162936_575fc070c25c5.pdf \
  "Beijing gaokao 2016 biology -- answers + analysis"
local_paper bjgk-2017 2017 pdf-digital $CH/bjgk-2017/paper.pdf https://cdn.gaokzx.com/zixunzhan/202403/a5f9bd30-b293-4908-962f-4effe0a42522.pdf \
  "Beijing gaokao 2017 science combined paper with answers + analysis (biology Q1-5, Q29-31)" "same file as chemtry/bjgk-2017"
local_paper bjgk-2018 2018 pdf-digital $CH/bjgk-2018/paper.pdf https://cdn.gaokzx.com/zixunzhan/202403/1c29cb0f-61ae-4916-af20-c426cb0de980.pdf \
  "Beijing gaokao 2018 science combined paper with answers + analysis (biology Q1-5, Q29-31)" "same file as chemtry/bjgk-2018"
local_paper bjgk-2019 2019 photo $CH/bjgk-2019/paper.pdf https://gaokao.eol.cn/bei_jing/dongtai/201906/t20190610_1663199.shtml \
  "Beijing gaokao 2019 science combined paper (20 page images; biology Q1-5, Q29-31)" "same file as chemtry/bjgk-2019"
local_paper bjgk-2019-key 2019 photo $CH/bjgk-2019-key/paper.pdf https://gaokao.eol.cn/bei_jing/dongtai/201906/t20190615_1664359.shtml \
  "Beijing gaokao 2019 science combined -- answers (44 page images)" "same file as chemtry/bjgk-2019-key"

# 2020-2025: separate biology paper (90 min / 100 pts)
paper bjgk-2020 2020 pdf-digital https://cdn.gaokzx.com/zixunzhan/202403/22a84604-e56b-472a-953d-441d97b805c7.pdf \
  "Beijing biology 2020 (first separate biology paper) with reference answers"
paper bjgk-2021 2021 pdf-scan https://cdn.gaokzx.com/zixunzhan/202403/283681d0-7c81-4fed-a547-9c6c26bd9cd9.pdf \
  "Beijing biology 2021 with reference answers (scanned)"
paper bjgk-2022 2022 pdf-scan https://cdn.gaokzx.com/zixunzhan/202403/35e8f9be-cc51-423f-a74f-fc97c61fb983.pdf \
  "Beijing biology 2022 with reference answers (scanned)"
paper bjgk-2023 2023 pdf-digital https://static-gkcx.gaokao.cn/upload/zhenti/20230704/1688435550_9342.pdf \
  "Beijing biology 2023 -- questions + answers"
paper bjgk-2024 2024 pdf-digital https://paper-airplane.oss-cn-beijing.aliyuncs.com/2024/10/11/1310151a67eb74-2763-4ba1-a32c-3826f12e8b46.pdf \
  "Beijing biology 2024 -- questions + answers + analysis"
paper bjgk-2024-key 2024 pdf-digital https://static-gkcx.gaokao.cn/upload/zhenti/20240820/1724121491_8895.pdf \
  "Beijing biology 2024 -- answer key (gaokao.cn)"
paper bjgk-2025 2025 pdf-digital https://static-gkcx.gaokao.cn/upload/zhenti/20250617/1750158545_9765.pdf \
  "Beijing biology 2025 -- questions + answers"

# textbooks (PEP = the edition textbooks.jsonl maps; C.2)
$F textbooks $S "人教版" --prefix tb-pep

# open databases (C.3), national, rank 5
GKB=https://raw.githubusercontent.com/OpenLMLab/GAOKAO-Bench/main
GKMM=https://raw.githubusercontent.com/OpenMOSS/GAOKAO-MM/main
DBNOTE="0 Beijing items (GAOKAO-Bench covers national papers only); national practice pool, imported by Phase D mapping"
d=$K/raw/gkb-biology; mkdir -p $d
curl -sSfL --retry 4 -o $d/2010-2022_Biology_Open-ended_Questions.json "$GKB/Data/Subjective_Questions/2010-2022_Biology_Open-ended_Questions.json"
curl -sSfL --retry 4 -o $d/LICENSE "$GKB/LICENSE"
$F file $S gkb-biology "$GKB/Data/Objective_Questions/2010-2022_Biology_MCQs.json" --name 2010-2022_Biology_MCQs.json \
  --kind db --rank 5 --region national --url https://github.com/OpenLMLab/GAOKAO-Bench --license "Apache-2.0 (OpenLMLab/GAOKAO-Bench)" \
  --title "GAOKAO-Bench national Biology 2010-2022 (MCQ + open-ended; question/answer/analysis)" --note "$DBNOTE"
d=$K/raw/gkmm-biology; mkdir -p $d/img
curl -sSfL --retry 4 -o $d/LICENSE "$GKMM/LICENSE"
curl -sSf https://api.github.com/repos/OpenMOSS/GAOKAO-MM/git/trees/main?recursive=1 \
  | python3 -c 'import sys,json; [print(e["path"]) for e in json.load(sys.stdin)["tree"] if e["path"].startswith("Data/2010-2023_Biology_MCQs/") and e["type"]=="blob"]' \
  | while read -r p; do [ -s "$d/img/${p##*/}" ] || curl -sSfL --retry 4 -o "$d/img/${p##*/}" "$GKMM/$p"; done
$F file $S gkmm-biology "$GKMM/Data/2010-2023_Biology_MCQs.json" --name 2010-2023_Biology_MCQs.json \
  --kind db --rank 5 --region national --url https://github.com/OpenMOSS/GAOKAO-MM --license "Apache-2.0 (OpenMOSS/GAOKAO-MM)" \
  --title "GAOKAO-MM national Biology MCQs with figures 2010-2023" --note "$DBNOTE"

# 5-3: owner-supplied only; inbox sniffed
$F none $S wuyan-sannian --kind pdf-scan --rank 4 --region beijing --status awaiting-owner \
  --title "5-3 (Five Years of Gaokao, Three Years of Mock), Beijing Biology volumes" \
  --reason "paid book, no web download (plan 09 Sources 3); owner drops the PDFs into raw/inbox/"
$F inbox $S
python3 bin/kb.py check $S --sources
