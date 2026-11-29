#!/usr/bin/env bash
# prg-llm.sh — ONE fast completion via the LOCAL L-server proxy.  THE LOOP HEAD.
#
# This is the ONLY prg-* script that calls a model.  Every other prg-* tool is
# model-free by contract; this script is the loop ORCHESTRATOR's mouth — the
# model that picks keywords/spans (R1) and reads the trajectory to decide the
# next dives (R2).  It never boots an agent: it hits the OpenAI-compatible
# proxy at http://host.docker.internal:11434 which answers in ~1.5s with zero
# boot and zero credits, concurrency-safe (this is what makes fan-out possible;
# a full `copilot -p` boot is 34.7s / 22.4 credits and CANNOT be fanned out).
#
# Contract (so callers can depend on it):
#   - Probes /v1/models once.  If the proxy is UNREACHABLE, exit 3 — the caller
#     is expected to fall back to its --no-model tool-only path.  Exit 3 is the
#     documented "no model, degrade gracefully" signal across prg-*.
#   - On success prints ONLY the assistant message text to stdout (no JSON),
#     so it composes in a pipe / $() with no jq on the caller side.
#   - Default model = gpt-6.1-sol (GHE, high-bandwidth bench default, user 2026-10-20 "we have budget":
#     1.5M premium_interactions, ~5.5k calls/hill-climb day, $0.0138/call vs dev-gpt56-sol; plan 75 L1:
#     one default, one place; was dev-gpt56-sol, before that claude-sonnet-4-5).
#
# Usage:
#   prg-llm.sh <prompt>            [--model M] [--system S] [--max-tokens N]
#   echo <prompt> | prg-llm.sh -   [--model M] ...          (prompt on stdin)
#   prg-llm.sh <prompt> --tool-schema FILE [--tool-name N]  # FORCE conforming
#       output: attach one tool whose input_schema IS FILE, force it via
#       tool_choice, and print the tool call's arguments JSON (the enforceable
#       schema path; response_format is NOT honored by this proxy — plan 43).
#   prg-llm.sh ... --effort low|medium|high   # reasoning_effort (117 B.2: clean-spec low = ~1/2 output tokens);
#       a model that rejects the value is re-asked once without it.
#   prg-llm.sh --probe                              # exit 0 reachable / 3 not
#
# Relay mode (OA product, no lserver; fix.archive/prg-llm-relay-via-augloop.md in OfficeAgent):
#   ON when PRG_LLM_URL ends in /v1/openai, or when no lserver URL answers and PRG_LLM_URL is unset
#   (then BASE=http://localhost:${INTERNAL_PORT:-6011}/v1/openai, the orchestrator's product default).
#   The container relay (openai-proxy-handler.ts) forwards over the ws bridge to AugLoop -> Substrate.
#   - probe: the relay has NO GET /v1/models (404), so reachable = the port answers any HTTP code.
#   - POST $BASE/chat/completions, or /conv/$CONVERSATION_ID/v1/openai/chat/completions when set.
#   - header x-oa-sidecar-component: prg  (relay logs [SidecarModelUsage] component=prg).
#   - 503 no_websocket_client (no AL attached, ~10 ms) -> exit 3, no retry.
#   - 429 rate_limit_error (relay pending cap, no retry_after_s) -> fixed PRG_LLM_RELAY_BACKOFF s (default 2).
#   - default model PRG_LLM_RELAY_MODEL (default gpt-5-reasoning: the graphrag sidecar's relay model);
#     lserver aliases (gpt-6.1-sol) are not Substrate deployment names.  PRG_LLM_MODEL/--model still win.
#   PRG_LLM_RELAY=0 disables the auto fallback (explicit /v1/openai URL still means relay).
#
# Env:
#   PRG_LLM_URL    override base URL (default http://host.docker.internal:11434)
#   PRG_LLM_URLS   space-separated base URLs (other boxes' L-servers by IP). Start at a random
#                  reachable one; a 429/rate_limited moves to the next URL, sleeping only after
#                  a full lap -- one box's rpm gate (509 RATE_LIMIT_TERMINATED/h) is no longer the cap (75 D8).
#   PRG_LLM_MODEL  override default model
#   PRG_LLM_CALLS_LOG  append "<epoch> <model> <outcome> <host> <backend>" per HTTP request (incl. 429 retries
#                  and the tool_choice resend) -- the eval's real calls/q (76 Z, was a hardcoded 1)
#   PRG_LLM_USAGE_LOG  append {m,usage} (the response's token usage) per HTTP request (115 C.1 spec cost)
#   PRG_LLM_AUTO_TOOL  file of models that 400 on a forced tool_choice; listed models are sent
#                  tool_choice "auto" up front (no rejected first request). Learned on first 400.
#
# Exit codes: 0 ok · 2 usage/dep · 3 proxy unreachable / relay has no AL client (fall back --no-model)
set -euo pipefail

command -v curl >/dev/null || { echo "prg-llm: curl required" >&2; exit 2; }
command -v jq   >/dev/null || { echo "prg-llm: jq required"   >&2; exit 2; }

BASE="${PRG_LLM_URL:-http://host.docker.internal:11434}"
MODEL="${PRG_LLM_MODEL:-gpt-6.1-sol}"
MODEL_SET=""            # --model given (relay mode keeps it)
RELAY=0; case "$BASE" in */v1/openai|*/v1/openai/) RELAY=1; BASE="${BASE%/}" ;; esac
SYSTEM=""
MAXTOK=512
PROMPT=""
PROBE_ONLY=0
TOOL_SCHEMA=""          # --tool-schema FILE : force a tool whose input_schema IS this JSON Schema
TOOL_NAME="parse_utterance"
EFFORT="${PRG_LLM_EFFORT:-}"   # --effort E : reasoning_effort (unset = the model's default)

# ---- arg parse -------------------------------------------------------------
while [ $# -gt 0 ]; do
  case "$1" in
    --model)      MODEL="$2"; MODEL_SET=1; shift 2 ;;
    --system)     SYSTEM="$2"; shift 2 ;;
    --max-tokens) MAXTOK="$2"; shift 2 ;;
    --tool-schema) TOOL_SCHEMA="$2"; shift 2 ;;
    --tool-name)  TOOL_NAME="$2"; shift 2 ;;
    --effort)     EFFORT="$2"; shift 2 ;;
    --probe)      PROBE_ONLY=1; shift ;;
    -h|--help)    sed -n '2,46p' "$0"; exit 0 ;;
    -)            PROMPT="$(cat)"; shift ;;
    --)           shift; PROMPT="${PROMPT:-$*}"; break ;;
    -*)           echo "prg-llm: unknown flag $1" >&2; exit 2 ;;
    *)            PROMPT="${PROMPT:+$PROMPT }$1"; shift ;;
  esac
done

# ---- probe the proxy ONCE (this is the exit-3 gate) ------------------------
probe() {
  local code
  if [ "$RELAY" = 1 ]; then   # relay: no /v1/models route; any HTTP answer (404) = port is up
    code="$(timeout 6 curl -s -o /dev/null -w '%{http_code}' "$BASE" 2>/dev/null || echo 000)"
    [ "$code" != "000" ]; return
  fi
  code="$(timeout 6 curl -s -o /dev/null -w '%{http_code}' "$BASE/v1/models" 2>/dev/null || echo 000)"
  [ "$code" = "200" ]
}
read -ra URLS <<<"${PRG_LLM_URLS:-$BASE}"
UI=$(( RANDOM % ${#URLS[@]} ))
pick() {  # first reachable URL from index UI onward; sets BASE/UI
  local n
  for n in $(seq 1 ${#URLS[@]}); do
    BASE="${URLS[UI]}"; probe && return 0
    UI=$(( (UI + 1) % ${#URLS[@]} ))
  done
  # no lserver answered: in the OA product the LLM path is the container relay (auto, once)
  if [ "$RELAY" = 0 ] && [ -z "${PRG_LLM_URL:-}${PRG_LLM_URLS:-}" ] && [ "${PRG_LLM_RELAY:-1}" != 0 ]; then
    RELAY=1; URLS=("http://localhost:${INTERNAL_PORT:-${INTERNAL_HTTP_PORT:-6011}}/v1/openai"); UI=0
    BASE="${URLS[0]}"; probe && { echo "prg-llm: no lserver, relay mode $BASE" >&2; return 0; }
  fi
  return 1
}

if [ "$PROBE_ONLY" = 1 ]; then
  if pick; then echo "reachable $BASE"; exit 0
  else echo "prg-llm: proxy unreachable at $BASE" >&2; exit 3; fi
fi

[ -n "$PROMPT" ] || { echo "prg-llm: empty prompt (usage: prg-llm.sh <prompt>)" >&2; exit 2; }

if ! pick; then
  echo "prg-llm: proxy unreachable at ${URLS[*]} — caller should fall back to --no-model" >&2
  exit 3
fi
[ "$RELAY" = 1 ] && [ -z "$MODEL_SET" ] && [ -z "${PRG_LLM_MODEL:-}" ] && MODEL="${PRG_LLM_RELAY_MODEL:-gpt-5-reasoning}"

# ---- build request + one completion ---------------------------------------
# Default path: {model, max_tokens, messages}.  Forced-tool-schema path
# (--tool-schema): ALSO attach a single tool whose input_schema IS the given
# JSON Schema and force it via tool_choice, so the model must emit conforming
# arguments.  This is the enforceable path the L-server corpus supports
# (tools/tool_choice present; response_format never is — see plan 43 CKP-6).
if [ -n "$TOOL_SCHEMA" ]; then
  [ -f "$TOOL_SCHEMA" ] || { echo "prg-llm: --tool-schema file not found: $TOOL_SCHEMA" >&2; exit 2; }
  jq -e . "$TOOL_SCHEMA" >/dev/null 2>&1 || { echo "prg-llm: --tool-schema not valid JSON: $TOOL_SCHEMA" >&2; exit 2; }
  # OpenAI /v1/chat/completions tools shape (this proxy is OpenAI-compat on
  # this endpoint — it rejects the Anthropic {type:"tool",name} tool_choice
  # with 400 and requires {type:"function",function:{name}}).
  REQ="$(jq -n --arg m "$MODEL" --arg p "$PROMPT" --arg s "$SYSTEM" \
             --argjson mt "$MAXTOK" --arg tn "$TOOL_NAME" \
             --slurpfile sc "$TOOL_SCHEMA" '
    ( (if ($s | length) > 0 then [{role:"system", content:$s}] else [] end)
      + [{role:"user", content:$p}] ) as $msgs
    | {model:$m, max_tokens:$mt, messages:$msgs,
       tools:[{type:"function",
               function:{name:$tn,
                         description:"Return the parsed structure for the utterance.",
                         parameters:$sc[0]}}],
       tool_choice:{type:"function", function:{name:$tn}}}')"
else
  REQ="$(jq -n --arg m "$MODEL" --arg p "$PROMPT" --arg s "$SYSTEM" --argjson mt "$MAXTOK" '
    ( (if ($s | length) > 0 then [{role:"system", content:$s}] else [] end)
      + [{role:"user", content:$p}] ) as $msgs
    | {model:$m, max_tokens:$mt, messages:$msgs}')"
fi

# lserver 429 = {"error":{"type":"rate_limited","retry_after_s":N,"scope":"workspace"}}.
# Honor retry_after_s (cap 60s, +jitter) up to PRG_LLM_429_TRIES (default 3+#URLS) before exit 3,
# else a busy bench turns every 429 into a dropped case (plan 74 B3: 186/187 model_rc3).
post() {  # one HTTP request; logged when PRG_LLM_CALLS_LOG is set
  local r headers backend url="$BASE/v1/chat/completions" extra=()
  if [ "$RELAY" = 1 ]; then
    url="$BASE/chat/completions"
    [ -n "${CONVERSATION_ID:-}" ] && url="${BASE%/v1/openai}/conv/$CONVERSATION_ID/v1/openai/chat/completions"
    extra=(-H 'x-oa-sidecar-component: prg')
  fi
  headers=$(mktemp) || return
  r="$(timeout 60 curl -s -D "$headers" -H 'content-type: application/json' "${extra[@]}" \
    -d "$1" "$url" 2>/dev/null || echo '')"
  if [ -n "${PRG_LLM_CALLS_LOG:-}" ]; then
    local o=ok; [ -n "$r" ] || o=empty
    case $r in *rate_limited*|*rate_limit_error*) o=429;; *no_websocket_client*) o=503;; *'tool_choice'*'not supported'*) o=tool_choice400;; *'"error"'*) o=error;; esac
    backend=$(awk -v d="$([ "$RELAY" = 1 ] && echo augloop || echo substrate)" 'tolower($1)=="x-lserver-backend:" {gsub("\r", "", $2); b=$2} END {print b ? b : d}' "$headers")
    echo "$(date +%s) $MODEL $o ${BASE#*//} $backend" >> "$PRG_LLM_CALLS_LOG" 2>/dev/null || true
  fi
  rm -f "$headers"
  # 115 C.1: PRG_LLM_USAGE_LOG=file appends the response's token usage (one JSON line per request) so a caller
  # can price its call (AIU rate card: fix.archive/copilot-cost.md); absent usage -> nothing written.
  [ -n "${PRG_LLM_USAGE_LOG:-}" ] && { printf '%s' "$r" | jq -c --arg m "$MODEL" 'select(.usage) | {m:$m, usage}' >> "$PRG_LLM_USAGE_LOG" 2>/dev/null || true; }
  printf '%s' "$r"
}
[ -n "$EFFORT" ] && REQ="$(jq -c --arg e "$EFFORT" '.reasoning_effort=$e' <<<"$REQ")"
AUTO_TOOL="${PRG_LLM_AUTO_TOOL:-${XDG_CACHE_HOME:-$HOME/.cache}/prg-llm/auto-tool.models}"
if [ -n "$TOOL_SCHEMA" ] && grep -qxF "$MODEL" "$AUTO_TOOL" 2>/dev/null; then
  REQ="$(jq -c '.tool_choice="auto"' <<<"$REQ")"
fi
TRIES="${PRG_LLM_429_TRIES:-$(( 3 + ${#URLS[@]} ))}"
for _try in $(seq 1 "$TRIES"); do
  RESP="$(post "$REQ")"
  RA="$(printf '%s' "$RESP" | jq -r --arg rb "${PRG_LLM_RELAY_BACKOFF:-2}" '(select(.error.type?=="rate_limited") | .error.retry_after_s // 30),
        (select(.error.type?=="rate_limit_error") | $rb)' 2>/dev/null || true)"
  [ -n "$RA" ] || break
  [ "$_try" -lt "$TRIES" ] || break
  if [ "${#URLS[@]}" -gt 1 ] && [ $(( _try % ${#URLS[@]} )) -ne 0 ]; then
    UI=$(( (UI + 1) % ${#URLS[@]} )); pick || break
    echo "prg-llm: 429 rate_limited, next L-server $BASE" >&2; continue
  fi
  RA=${RA%.*}; [ "$RA" -le 60 ] 2>/dev/null || RA=60
  echo "prg-llm: 429 rate_limited, retry $_try in ${RA}s" >&2
  if [ "$RELAY" = 1 ]; then sleep "$RA"; else sleep $(( RA + RANDOM % 7 )); fi
done

[ -n "$RESP" ] || { echo "prg-llm: empty response from proxy" >&2; exit 3; }
if [ -n "$EFFORT" ] && printf '%s' "$RESP" | grep -q 'reasoning_effort'; then
  REQ="$(jq -c 'del(.reasoning_effort)' <<<"$REQ")"; RESP="$(post "$REQ")"
fi
# Some models (claude-opus-5-5) 400 on any forced tool_choice; with ONE tool attached,
# tool_choice "auto" still returns the tool call -- resend once that way, and remember
# the model in $AUTO_TOOL so its next call skips the rejected request.
if [ -n "$TOOL_SCHEMA" ] && printf '%s' "$RESP" | grep -q 'tool_choice.*not supported'; then
  { mkdir -p "$(dirname "$AUTO_TOOL")" && grep -qxF "$MODEL" "$AUTO_TOOL" 2>/dev/null || echo "$MODEL" >> "$AUTO_TOOL"; } 2>/dev/null || true
  RESP="$(post "$(jq -c '.tool_choice="auto"' <<<"$REQ")")"
fi

# ---- extract the completion -----------------------------------------------
# In forced-tool mode prefer the TOOL CALL's arguments (constrained output),
# tolerating both response shapes the proxy may emit:
#   OpenAI:    .choices[0].message.tool_calls[0].function.arguments  (JSON string)
#   Anthropic: .content[] | select(.type=="tool_use") | .input       (JSON object)
# Fall back to plain message content only if NO tool call came back (reported
# on stderr so a format-miss can't masquerade as a slot miss).
if [ -n "$TOOL_SCHEMA" ]; then
  CONTENT="$(printf '%s' "$RESP" | jq -rc '
      ( .choices[0].message.tool_calls[0].function.arguments? )
      // ( [.content[]? | select(.type=="tool_use") | .input] | (.[0] // empty) )
      // empty' 2>/dev/null || true)"
  if [ -n "$CONTENT" ]; then printf '%s\n' "$CONTENT"; exit 0; fi
  echo "prg-llm: forced tool ($TOOL_NAME) returned NO tool call — falling back to message content" >&2
fi

CONTENT="$(printf '%s' "$RESP" | jq -r '.choices[0].message.content // (.content[]? | select(.type=="text") | .text) // empty' 2>/dev/null || true)"
if [ -z "$CONTENT" ]; then
  # surface the proxy error but still signal a model-unavailable outcome
  ERR="$(printf '%s' "$RESP" | jq -r '.error.message // .error // "(no content)"' 2>/dev/null || echo '(unparseable)')"
  echo "prg-llm: no completion content: $ERR" >&2
  exit 3
fi

printf '%s\n' "$CONTENT"
