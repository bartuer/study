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
declare -A DN=([hd]="海淀" [xc]="西城") RN=([ym]="一模" [em]="二模" [qm]="期末") DEN=([hd]=Haidian [xc]=Xicheng) REN=([ym]=yimo [em]=ermo [qm]="qimo (first-semester final)")

get() {  # url dest -- curl with retries (cdn.gaokzx.com resets TLS intermittently)
  for i in 1 2 3 4 5; do curl -sSfL -m 300 -A "$UA" -o "$2" "$1" && [ -s "$2" ] && return 0; sleep $((i * 3)); done
  return 1
}
head_ok() {  # pdf district round year -- first two pages name the paper (text layer, else tesseract on page 1)
  local t; t=$(pdftotext -l 2 "$1" - 2>/dev/null | tr -d ' \n')
  if [ ${#t} -lt 30 ] || [[ "$t" != *"${DN[$2]}"* ]]; then   # a watermark-only text layer is not the header
    pdftoppm -f 1 -l 1 -r 200 -png "$1" "$TMP/h" && t=$(timeout 600 tesseract "$TMP"/h*.png - -l chi_sim 2>/dev/null | tr -d ' \n'); rm -f "$TMP"/h*.png
  fi
  # Haidian titles the spring papers "mid-term practice" (yimo, Apr) / "end-of-term practice" (ermo, May); Xicheng prints
  # "mock test" + "<year>.4" (yimo) / "<year>.5" (ermo); the month separates the rounds there
  # qimo (January final): "<year>.1" / "first semester" / "(upper) final"; the xdf reprints print "<year> ... district ... round"
  local alt mon
  case "$3" in ym) alt="期中练习"; mon="$4.4" ;; em) alt="期末练习"; mon="$4.5" ;; qm) alt="第一学期"; mon="$4.1" ;; esac
  local mon2="${mon/./}"   # OCR often drops the dot: "2024.4" -> "20244"
  [[ "$t" == *"$4"* && "$t" == *"${DN[$2]}"* && ( "$t" == *"${RN[$3]}"* || "$t" == *"$alt"* || "$t" == *"$mon"* || "$t" == *"$mon2"* \
     || ( "$3" = qm && "$t" == *"期末"* ) || ( "$3" = ym && "$t" == *"阶段性测试"* ) ) ]]
}
paper() {  # district round year url kind [note] -- free PDF
  local id="$1-$2-$3" f="$TMP/$1-$2-$3.pdf"
  if [ -z "${REFETCH:-}" ] && [ -s "kb/$S/raw/$id/paper.pdf" ] && head -c 5 "kb/$S/raw/$id/paper.pdf" | grep -q '%PDF' \
     && grep -q "\"id\": *\"$id\".*\"status\": *\"fetched\"" "kb/$S/sources.jsonl"; then
    echo "$id: already fetched (REFETCH=1 to download again)"; return
  fi
  if ! get "$4" "$f"; then
    $F none $S "$id" --title "Beijing ${DEN[$1]} ${REN[$2]} $3 physics (mock)" --rank 4 --kind "$5" --year "$3" \
       --reason "download failed: $4" --status unavailable; return
  fi
  if ! head_ok "$f" "$1" "$2" "$3"; then echo "HEADER MISMATCH $id $4 (not written; check by hand)" >&2; return 0; fi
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

# ---- yimo ----
XDF="xdf reprint: the question paper with a worked solution after every question (the solutions carry the official key)"
gap hd ym 2016 "login:wenku.baidu https://wenku.baidu.com/view/acb7300241323968011ca300a6c30c225901f024.html (science combined + answers)"
gap xc ym 2016 "login:wenku.baidu https://wenku.baidu.com/view/4c06424df90f76c660371a97.html (physics part + answers)"
gap hd ym 2017 "$WWW https://www.gaokzx.com/Fup/document/201704/04-07_142043-10025.pdf (science combined + answers)"
gap xc ym 2017 "$WWW https://www.gaokzx.com/Fup/document/201704/04-12_085100-10025.pdf (science combined + answers)"
gap hd ym 2018 "$WWW https://www.gaokzx.com/Fup/document/201804/04-11_140938-10025.pdf (science combined + answers)"
gap xc ym 2018 "$WWW https://www.gaokzx.com/Fup/document/201804/04-11_090559-10025.pdf (science combined + answers)"
gap hd ym 2019 "$WWW https://www.gaokzx.com/Fup/document/201904/04-02_153020-10025.pdf (physics part + answers); login:wenku.baidu https://wenku.baidu.com/view/3b4196bef41fb7360b4c2e3f5727a5e9856a2783.html"
gap xc ym 2019 "$WWW https://www.gaokzx.com/Fup/document/201904/04-10_094742-10025.pdf (physics part + answers); login:wenku.baidu https://wenku.baidu.com/view/c34c7783f68a6529647d27284b73f242326c316e.html"
paper hd ym 2020 https://bj.xdf.cn/uploads/soft/181112/2020bjhdgsymwlzhutijiexi.pdf pdf-digital "$XDF; Haidian titled it the spring-term stage test"
gap xc ym 2020 "$WWW https://www.gaokzx.com/Fup/document/202005/05-20_152652-10046.pdf; login:wenku.baidu https://wenku.baidu.com/view/d8f7646528160b4e767f5acfa1c7aa00b52a9d80.html"
paper hd ym 2021 https://bj.xdf.cn/uploads/soft/210415/7_1058409481.pdf pdf-digital "$XDF"
paper xc ym 2021 http://bj.xdf.cn/uploads/soft/210415/7_1328524161.pdf pdf-digital "$XDF"
paper hd ym 2022 https://cdn.gaokzx.com/zixunzhan/202403/2b77c41c-b343-47ca-b883-1409bbcc73f0.pdf pdf-digital
paper xc ym 2022 https://cdn.gaokzx.com/zixunzhan/202403/6861d27a-f7c7-4eca-a1f6-fedccbba71b4.pdf pdf-digital
paper hd ym 2023 https://cdn.gaokzx.com/zixunzhan/202403/fe5b6a92-1b01-4bd3-9a96-508c38517512.pdf pdf-digital
gap xc ym 2023 "$WWW https://www.gaokzx.com/Fup/document/202303/03-29_130000-10100.pdf; paid:21cnjy https://www.21cnjy.com/H/6/257297/15340480.shtml; login:wenku.baidu https://wenku.baidu.com/view/dedbee08aa8271fe910ef12d2af90242a995ab63.html"
gap hd ym 2024 "paid:21cnjy https://zy.21cnjy.com/20026446; login:wenku.baidu https://wenku.baidu.com/view/382a3c937fd184254b35eefdc8d376eeaeaa178b.html"
paper xc ym 2024 "https://cdn.gaokzx.com/17126310854252024%E5%8C%97%E4%BA%AC%E8%A5%BF%E5%9F%8E%E9%AB%98%E4%B8%89%E4%B8%80%E6%A8%A1%E7%89%A9%E7%90%86%E8%AF%95%E9%A2%98%E5%8F%8A%E7%AD%94%E6%A1%88.pdf" pdf-scan
paper hd ym 2025 "https://cdn.gaokzx.com/zixunzhan/17445322830822025%E5%8C%97%E4%BA%AC%E6%B5%B7%E6%B7%80%E9%AB%98%E4%B8%89%E4%B8%80%E6%A8%A1%E7%89%A9%E7%90%86%E8%AF%95%E9%A2%98%E5%8F%8A%E7%AD%94%E6%A1%88.pdf" pdf-scan
paper xc ym 2025 "https://cdn.gaokzx.com/zixunzhan/17443530850142025%E5%8C%97%E4%BA%AC%E8%A5%BF%E5%9F%8E%E9%AB%98%E4%B8%89%E4%B8%80%E6%A8%A1%E7%89%A9%E7%90%86%E8%AF%95%E9%A2%98%E5%8F%8A%E7%AD%94%E6%A1%88.pdf" pdf-scan

# ---- qimo (round 0, owner 15:25Z): senior-year first-semester final, labelled by the January calendar year ----
gap hd qm 2016 "login:wenku.baidu https://wenku.baidu.com/view/bc19bdebb72acfc789eb172ded630b1c58ee9b98.html"
gap xc qm 2016 "no free or gated copy found (only an xdf commentary, not the paper)"
gap hd qm 2017 "login:wenku.baidu https://wenku.baidu.com/view/3ecba48f2a4ac850ad02de80d4d8d15abe23006a.html"
gap xc qm 2017 "$WWW https://www.gaokzx.com/Fup/document/201701/01-13_130545-10025.pdf"
gap hd qm 2018 "$WWW https://www.gaokzx.com/Fup/document/201801/01-19_163116-10046.zip (zip archive)"
gap xc qm 2018 "$WWW https://www.gaokzx.com/Fup/document/201801/01-19_180223-10025.rar (rar archive); paid:21cnjy https://zy.21cnjy.com/4212486; login:wenku.baidu https://wenku.baidu.com/view/80d0ee7e1b37f111f18583d049649b6649d709d5.html"
paper hd qm 2019 https://bj.xdf.cn/uploads/soft/181112/hdgswlzt.pdf pdf-digital "$XDF"
gap xc qm 2019 "$WWW https://www.gaokzx.com/Fup/document/201901/01-17_173353-10025.pdf"
paper hd qm 2020 http://file.xdf.cn/uploads/200115/157_2001151808035cwabNYcI2YwmXuK.pdf pdf-digital "xdf reprint of the paper"
gap xc qm 2020 "login:wenku.baidu https://wenku.baidu.com/view/a504241812a6f524ccbff121dd36a32d7375c7be.html"
paper hd qm 2021 https://cdn.gaokzx.com/zixunzhan/202403/cb2de9f9-95bd-4592-b175-678f5a6d92b8.pdf pdf-digital
paper xc qm 2021 https://cdn.gaokzx.com/zixunzhan/202403/c5e6111c-31ae-4b21-b84e-9fc7d2324cd7.pdf pdf-digital
gap hd qm 2022 "login:wenku.baidu https://wenku.baidu.com/view/6ec1f547740bf78a6529647d27284b73f34236f3.html"
gap xc qm 2022 "$WWW https://www.gaokzx.com/Fup/document/202201/01-17_141152-10100.pdf; login:wenku.baidu https://wenku.baidu.com/view/fc6fe435463610661ed9ad51f01dc281e53a5638.html"
gap hd qm 2023 "paid:21cnjy https://zy.21cnjy.com/14450341 (a free 'feedback set' companion exists on cdn.gaokzx.com but it is not the exam paper)"
gap xc qm 2023 "$WWW https://www.gaokzx.com/Fup/document/202301/01-06_110805-10128.pdf; paid:21cnjy https://zy.21cnjy.com/14450337; login:wenku.baidu https://wenku.baidu.com/view/8337ac787075a417866fb84ae45c3b3567ecdd07.html"
gap hd qm 2024 "paid:21cnjy https://zy.21cnjy.com/18805472"
paper xc qm 2024 https://cdn.gaokzx.com/zixunzhan/202403/76dc9ed6-53bf-49f5-a622-2b76f166610b.pdf pdf-digital
gap hd qm 2025 "paid:21cnjy https://zy.21cnjy.com/22217755; paid:zxxk https://www.zxxk.com/soft/50066784.html"
gap xc qm 2025 "paid:21cnjy https://zy.21cnjy.com/22185714"
