# plan 128 B.1 turn digest: what ONE earlier session did, from its events.jsonl, in <= 1 KB.
# input : the full events.jsonl, slurped (jq -s); same join on toolCallId as leg-chain.jq.
# args  : none.
# output: {sid, q, chain, errors:[{tool, args, result}], answer}
#   q      = the user text after </document_context> (or the whole text), with the ctxcore preamble
#            ("Use ctxcore ... ", "Using ... fill ... unchanged.") dropped, clip 300
#   chain  = one line of tool names in order; a bash call is named by what it ran:
#            ask (prg-ask) / llm (prg-llm) / apply (ctxcore-officejs) / commit (git commit) / bash;
#            excel_* MCP calls keep the excel_* name; repeats collapse to "name xN"
#   errors = success==false completions: tool, args clip 120, result (error.message | result) clip 200
#   answer = last non-empty assistant.message, clip 300
# speed: every text is cut to <= 1200 chars BEFORE gsub (gsub on a 6 KB prompt was 40 ms)
def clip(n): if (.|length) > n then (.[0:n] + "…") else . end;
def oneline: gsub("\\s+"; " ") | sub("^ "; "") | sub(" $"; "");
def name:
  (.data.toolName // "?") as $t
  | if $t == "bash" then (.data.arguments.command // "") as $c
      | if   ($c|test("prg-ask")) then "ask"
        elif ($c|test("prg-llm")) then "llm"
        elif ($c|test("ctxcore-officejs")) then "apply"
        elif ($c|test("git[^|;&]* commit")) then "commit"
        else "bash" end
    elif $t == "skill" then "skill " + (.data.arguments.skill // "")
    else ($t | sub("^mcp__[^_]+__"; "")) end;
def collapse: reduce .[] as $x ([]; if (length > 0 and .[-1][0] == $x) then .[-1][1] += 1 else . + [[$x, 1]] end)
  | map(if .[1] > 1 then "\(.[0]) x\(.[1])" else .[0] end);
(map(select(.type == "tool.execution_complete") | {key: .data.toolCallId, value: .data}) | from_entries) as $done
| [ .[] | select(.type == "tool.execution_start") ] as $starts
| {
    sid: ((map(select(.type == "session.start"))[0].data.sessionId) // (map(.data.sessionId? // empty)[0]) // null),
    q: (([ .[] | select(.type == "user.message") | .data.content // "" ] | (map(select(test("</document_context>")))[-1] // .[0] // ""))
        | (if test("</document_context>") then split("</document_context>")[-1] else . end)
        | split("</user-query>")[0] | .[0:1200] | oneline
        | sub("^Use ctxcore[^.]*\\. *"; "") | sub("^Using .{0,240}?unchanged\\. *"; "")
        | clip(300)),
    chain: ([$starts[] | name] | collapse | join(" > ") | clip(300)),
    errors: [ $starts[] | . as $s | $done[$s.data.toolCallId] as $d | select($d != null and $d.success == false)
              | {tool: ($s | name),
                 args: ($s.data.arguments | tostring | .[0:400] | oneline | clip(120)),
                 result: (($d.error.message // ($d.result | tostring)) | .[0:600] | oneline | clip(200))} ][:2],
    answer: ([ .[] | select(.type == "assistant.message") | .data.content // "" | .[-1200:] | oneline | select(length > 0) ][-1] // ""
             | sub("^.*<\\|im_sep\\|>"; "") | clip(300))
  }
| if (tojson | length) > 1024 then .errors |= map(.args |= clip(60) | .result |= clip(100)) else . end
| if (tojson | length) > 1024 then .errors = .errors[:1] | .chain |= clip(120) else . end
