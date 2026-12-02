#!/usr/bin/env bash
# kb_fetch_physics_mock -- plan 07 Phase M.1: Haidian (hd) + Xicheng (xc) mock papers, ermo (em) first, then yimo (ym),
# 2016-2025, physics.  One sources.jsonl row per paper, source id <hd|xc>-<ym|em>-<year>, rank 4 (published mock).
#   bash bin/kb_fetch_physics_mock.sh            # fetch into kb/physics/raw/<id>/ (git-lfs) + kb/physics/sources.jsonl
# Only PDFs downloadable without a login.  Owner 2026-12-02T14:24Z: a paper behind a login / payment is NOT fetched;
# it gets status=unavailable, reason 'login:<site>' / 'paid:<site>' + the page URL, so the owner can buy one site.
# URLs were found by web search (2026-12-02; cdn.gaokzx.com answers 200, www.gaokzx.com/Fup/document/... resets TLS from
# every fleet box tried -- c16, c07, c12, c03 -- and the Wayback Machine has no copy; those rows say so).
# Every fetched PDF's first page is checked for the year + district + round before its row is written.
set -euo pipefail
cd "$(dirname "$0")/.."
F="python3 bin/kb_fetch.py"; S=physics
LIC="personal study (hskb); public web copy of a district mock paper"
UA="Mozilla/5.0"
TMP=$(mktemp -d /tmp/kbphym.XXXX); trap 'rm -rf "$TMP"' EXIT
declare -A DN=([hd]="海淀" [xc]="西城") RN=([ym]="一模" [em]="二模") DEN=([hd]=Haidian [xc]=Xicheng) REN=([ym]=yimo [em]=ermo)

get() {  # url dest -- curl with retries (cdn.gaokzx.com resets TLS intermittently)
  for i in 1 2 3 4 5; do curl -sSfL -m 300 -A "$UA" -o "$2" "$1" && [ -s "$2" ] && return 0; sleep $((i * 3)); done
  return 1
}
head_ok() {  # pdf district round year -- first two pages name the paper (text layer, else tesseract on page 1)
  local t; t=$(pdftotext -l 2 "$1" - 2>/dev/null | tr -d ' \n')
  if [ ${#t} -lt 30 ]; then
    pdftoppm -f 1 -l 1 -r 200 -png "$1" "$TMP/h" && t=$(tesseract "$TMP"/h*.png - -l chi_sim 2>/dev/null | tr -d ' \n'); rm -f "$TMP"/h*.png
  fi
  # Haidian titles the spring papers "mid-term practice" (yimo, Apr) / "end-of-term practice" (ermo, May); Xicheng prints
  # "mock test" + "<year>.4" (yimo) / "<year>.5" (ermo); the month separates the rounds there
  local alt mon; [ "$3" = ym ] && { alt="期中练习"; mon="$4.4"; } || { alt="期末练习"; mon="$4.5"; }
  [[ "$t" == *"$4"* && "$t" == *"${DN[$2]}"* && ( "$t" == *"${RN[$3]}"* || "$t" == *"$alt"* || "$t" == *"$mon"* ) ]]
}
paper() {  # district round year url kind [note] -- free PDF
  local id="$1-$2-$3" f="$TMP/$1-$2-$3.pdf"
  if ! get "$4" "$f"; then
    $F none $S "$id" --title "Beijing ${DEN[$1]} ${REN[$2]} $3 physics (mock)" --rank 4 --kind "$5" --year "$3" \
       --reason "download failed: $4" --status unavailable; return
  fi
  if ! head_ok "$f" "$1" "$2" "$3"; then echo "HEADER MISMATCH $id $4" >&2; return 1; fi
  $F file $S "$id" "$f" --name paper.pdf --url "$4" --year "$3" --kind "$5" --rank 4 --region beijing --license "$LIC" \
     --title "Beijing ${DEN[$1]} ${REN[$2]} $3 physics (mock) with answers" ${6:+--note "$6"}
}
gap() {  # district round year reason
  $F none $S "$1-$2-$3" --title "Beijing ${DEN[$1]} ${REN[$2]} $3 physics (mock)" --rank 4 --kind pdf-digital \
     --year "$3" --reason "$4" --status unavailable
}
WWW="no-host: www.gaokzx.com (TLS reset from c16/c07/c12/c03, no Wayback copy)"

# ---- ermo (owner 14:14Z: ermo first) ----
gap hd em 2016 "paid:zxxk https://www.zxxk.com/soft/5405117.html; login:21cnjy https://www.21cnjy.com/article/15774 (science combined paper)"
gap xc em 2016 "login:wenku.baidu https://wenku.baidu.com/view/4a8d760049649b6648d747dc.html (science combined, physics part + answers)"
gap hd em 2017 "$WWW https://www.gaokzx.com/Fup/document/201705/05-12_115304-10025.pdf (science combined + answers)"
gap xc em 2017 "$WWW https://www.gaokzx.com/Fup/document/201705/05-09_162543-10025.pdf (science combined + answers)"
gap hd em 2018 "$WWW https://www.gaokzx.com/Fup/document/201805/05-04_125336-10025.pdf (science combined + answers)"
gap xc em 2018 "$WWW https://www.gaokzx.com/Fup/document/201805/05-14_095446-10025.pdf (science combined + answers)"
gap hd em 2019 "$WWW https://www.gaokzx.com/Fup/document/201905/05-09_100041-10072.pdf (physics part + answers)"
gap xc em 2019 "$WWW https://www.gaokzx.com/Fup/document/201905/05-11_190105-10072.pdf (physics part + answers)"
gap hd em 2020 "login:wenku.baidu https://wenku.baidu.com/view/a266783e27c52cc58bd63186bceb19e8b8f6ec22.html"
gap xc em 2020 "$WWW https://www.gaokzx.com/Fup/document/202104/04-22_113920-10100.pdf; login:wenku.baidu https://wenku.baidu.com/view/445f6acdd8ef5ef7ba0d4a7302768e9950e76e5b.html"
paper hd em 2021 https://cdn.gaokzx.com/zixunzhan/202403/94d91ad0-c71d-4f74-a08a-7f6776a21eae.pdf pdf-digital
paper xc em 2021 https://cdn.gaokzx.com/zixunzhan/202403/ee996f20-a43b-4855-b2d6-d315431b7121.pdf pdf-digital
gap hd em 2022 "$WWW https://www.gaokzx.com/Fup/document/202205/05-15_124023-10072.pdf; paid:21cnjy https://zy.21cnjy.com/12215489"
gap xc em 2022 "paid:21cnjy https://zy.21cnjy.com/12054499; paid:zxxk https://www.zxxk.com/soft/33454299.html; login:wenku.baidu https://wenku.baidu.com/view/e95dcd70cf7931b765ce0508763231126edb77d7.html"
paper hd em 2023 https://cdn.gaokzx.com/zixunzhan/202403/7a543c72-8d3d-4d8f-804b-7782a3807266.pdf pdf-digital
paper xc em 2023 https://cdn.gaokzx.com/zixunzhan/202403/0ee6065c-6a7b-47b5-9ebb-e2624e2dc9dd.pdf pdf-scan
paper hd em 2024 "https://cdn.gaokzx.com/17153205185572024%E5%8C%97%E4%BA%AC%E6%B5%B7%E6%B7%80%E4%BA%8C%E6%A8%A1%E7%89%A9%E7%90%86%E8%AF%95%E9%A2%98%E5%8F%8A%E7%AD%94%E6%A1%88.pdf" pdf-scan
paper xc em 2024 "https://cdn.gaokzx.com/17151482927692024%E5%8C%97%E4%BA%AC%E8%A5%BF%E5%9F%8E%E9%AB%98%E4%B8%89%E4%BA%8C%E6%A8%A1%E7%89%A9%E7%90%86%E8%AF%95%E9%A2%98%E5%8F%8A%E7%AD%94%E6%A1%88.pdf" pdf-scan
paper hd em 2025 "https://cdn.gaokzx.com/zixunzhan/17467703542492025%E5%8C%97%E4%BA%AC%E6%B5%B7%E6%B7%80%E9%AB%98%E4%B8%89%E4%BA%8C%E6%A8%A1%E7%89%A9%E7%90%86%E8%AF%95%E9%A2%98%E5%8F%8A%E7%AD%94%E6%A1%88.pdf" pdf-digital
paper xc em 2025 "https://cdn.gaokzx.com/zixunzhan/17467744725082025%E5%8C%97%E4%BA%AC%E8%A5%BF%E5%9F%8E%E9%AB%98%E4%B8%89%E4%BA%8C%E6%A8%A1%E7%89%A9%E7%90%86%E8%AF%95%E9%A2%98%E5%8F%8A%E7%AD%94%E6%A1%88.pdf" pdf-scan
