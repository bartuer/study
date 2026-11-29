# contract: emit one {cmd} per REAL bash invocation in a session-state
#           events.jsonl stream.  Caller greps the cmd for verbs.
#
# WHY THIS EXISTS RATHER THAN `rg` OVER THE RAW FILE.
# Measured on the precedent session 9f68022d (257 G3 3.1's named trap):
#     rg -o 'prg-[a-z]+\.sh [a-z]+' events.jsonl   -> prg-case.sh ls   262
#     this lens, same regex downstream                -> prg-case.sh ls    60
# A 4.4x inflation.  The raw file also contains the ASSISTANT'S PROSE and
# the tool RESULTS, both of which quote commands: a reply that says "you
# could run prg-case.sh ls" scores identically to having run it.  Counting
# the corpus rather than the behaviour is how a distiller manufactures a
# monoculture finding that is not there.
#
# Pairs with prg's jq/session-tool.jq (which answers "which TOOL", by
# reading .data.toolName); this answers "which COMMAND", one layer down
# inside the bash tool's own arguments.
#
# input : {data:{toolName, arguments:{command}}, type, ...} records.
#         NOTE the field is .data.arguments.command -- verified live on the
#         precedent session, whose bash start events carry exactly
#         ["arguments","model","shellToolInfo","toolCallId","toolName","turnId"].
#         `// empty` keeps a schema drift SILENT-SAFE: a renamed field
#         yields zero rows, and zero rows is a visibly wrong answer that
#         gets investigated, rather than a plausible partial count.
# output: {cmd} per bash execution_start.
select(.type == "tool.execution_start")
| select(.data.toolName == "bash")
| { cmd: (.data.arguments.command // .data.toolArguments.command // empty) }
| select(.cmd != null and .cmd != "")
