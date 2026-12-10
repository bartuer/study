#!/usr/bin/env bash
# Aliyun TTS pay-as-you-go key: install / test / usage.  See .github/REPL/fix.archive/54.aliyun.tts.payg.md.
#   aliyun_tts_payg.sh install   # paste the sk-... key (not echoed) -> $STUDY/.api_key/ali_payg.md, 0600
#   aliyun_tts_payg.sh test      # one synthesis via dashscope.aliyuncs.com (pay-as-you-go host)
#   aliyun_tts_payg.sh usage [YYYY-MM]  # month x service table from the usage ledger lab/usage/aliyun.jsonl (plan 16 P.3:
#                                       # tts / illus / kb_split log every call) + the speech clips in lab/tts/index.json
set -euo pipefail
STUDY=${STUDY:-$(cd "$(dirname "$0")/.." && pwd)}
KEYF=$STUDY/.api_key/ali_payg.md
URL=https://dashscope.aliyuncs.com/api/v1/services/audio/tts/SpeechSynthesizer
MODEL=${MODEL:-qwen-audio-3.0-tts-plus}
VOICE=${VOICE:-longanhuan_v3.6}
PRICE=${PRICE:-1.4}          # CNY per 10k chars, qwen-audio-3.0-tts-plus (read 2026-12-05; recheck the console)

key() { awk 'f{print; exit} /^key:$/{f=1}' "$KEYF"; }

case "${1:-}" in
install)
  mkdir -p "$STUDY/.api_key"; chmod 700 "$STUDY/.api_key"
  git -C "$STUDY" check-ignore -q .api_key/ali_payg.md || { echo "refuse: $STUDY/.api_key is not gitignored"; exit 1; }
  read -rsp "Bailian pay-as-you-go API key (sk-...): " K; echo
  [[ $K == sk-* ]] || { echo "not an sk- key"; exit 1; }
  umask 077; printf 'Aliyun Bailian pay-as-you-go key (owner, %s); used by bin/tts.py --engine ali before the token-plan key\nkey:\n%s\n' "$(date -u +%FT%TZ)" "$K" > "$KEYF"
  chmod 600 "$KEYF"; echo "saved $KEYF (${K:0:6}...)";;
test)
  [ -s "$KEYF" ] || { echo "no key: run install first"; exit 1; }
  out=$(mktemp); code=$(curl -s -m 60 -o "$out" -w '%{http_code}' "$URL" -H "Authorization: Bearer $(key)" -H 'Content-Type: application/json' \
    -d "{\"model\":\"$MODEL\",\"input\":{\"text\":\"你好，这是按量付费语音合成的测试。\",\"voice\":\"$VOICE\",\"format\":\"mp3\",\"sample_rate\":24000}}")
  if [ "$code" = 200 ] && u=$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["output"]["audio"]["url"])' "$out" 2>/dev/null); then
    curl -s -m 60 -o /tmp/aliyun_payg_test.mp3 "$u"; echo "OK $MODEL/$VOICE -> /tmp/aliyun_payg_test.mp3 ($(stat -c%s /tmp/aliyun_payg_test.mp3) bytes)"
  else
    echo "FAIL http $code: $(python3 -c 'import json,sys;d=json.load(open(sys.argv[1]));print(d.get("code"),d.get("message"))' "$out" 2>/dev/null || head -c 300 "$out")"
    echo "  InvalidApiKey = wrong/expired key; Arrearage = balance empty (top up); AccessDenied / Model not exist = enable the model in Bailian"
    exit 1
  fi; rm -f "$out";;
usage)
  python3 "$STUDY/bin/aliyun.py" usage ${2:+--month "$2"}
  echo
  python3 - "$STUDY/lab/tts/index.json" "$PRICE" <<'E'
import json, sys, os
if not os.path.exists(sys.argv[1]): sys.exit()
idx, price = json.load(open(sys.argv[1])), float(sys.argv[2])
a = [v for v in idx.values() if str(v.get("engine", "")).startswith("aliyun")]
c = sum(len(v["text"]) for v in a)
print(f"speech clips in lab/tts (all time, before the ledger): aliyun {len(a)} clips, {c:,} chars, "
      f"{sum(v.get('seconds', 0) for v in a) / 3600:.1f} h audio, ~{c / 1e4 * price:.0f} CNY at {price} CNY/10k chars")
E
  ;;
*) sed -n 2,5p "$0"; exit 2;;
esac
