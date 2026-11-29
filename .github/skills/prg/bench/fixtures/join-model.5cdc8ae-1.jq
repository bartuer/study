# join-model.jq -- emit the folder's join model as self-describing JSONL.
#
# Item 6.2.  The contract travels in ROW ONE, exactly as the bin2md sidecars
# this derives from do ({"k":"schema","of":..,"version":..,"doc":..}).  There is
# deliberately NO .schema.json: a second artifact can drift from the thing it
# describes, and one reader then handles both bin2md sidecars and this file.
#
# WHY THIS EXISTS AT ALL -- it is a CONTEXT artifact, not a speed cache.
# Item 6.0 took the pipeline 19.3s -> 2.0s, which deleted every latency
# argument for persisting anything.  What 6.0 did NOT change is output SIZE:
#   corpus     1 494 354 B
#   candidates 2 325 476 B  (~581k tok) -- LARGER THAN THE CORPUS, cannot be
#                                          read into a context window at all
# Pruned to contain>=0.9 AND n_shared>=5 this is ~114 kB (~28k tok), so a model
# can jump to the right node without ever reading 6 954 pairs.
#
# Input : the `candidates --all` stream, slurped.
# --slurpfile schema : the `schema` stream (one row per file/sheet).
# --arg minshared / --arg mincontain : the prune thresholds.
#
# Output rows, in this order:
#   {"k":"schema"} x1   the contract
#   {"k":"node"}        one per (file,sheet), carrying hdr_row + axis
#   {"k":"edge"}        one per SURVIVING candidate
#   {"k":"reject"}      one per name-agreement counter-example
#
# THE REJECTS ARE NOT PADDING.  They are the "identical header, zero shared
# values" findings, and 6.0's red control showed they vanish silently if the
# same-name pass is dropped.  A join model that records only what CAN be joined
# cannot warn about what MUST NOT be -- so `Start Date` <-> `Start Date` with
# zero overlap has to survive into the artifact, or a later reader will happily
# propose it.

def nodekey: "\(.file)\u0000\(.sheet // "")";

# Node table, in schema order.  Object-as-set for the id lookup: re-scanning a
# list per edge is quadratic, and this file exists to delete a quadratic.
($schema | map({key: nodekey, value: .})) as $nrows
| ($nrows | map(.key) | to_entries | map({key: .value, value: .key}) | from_entries) as $nid

| (
    {k: "schema", of: "prg-join.sh model", version: "prg-join/1",
     doc: ("row1=schema; k=node per (file,sheet); k=edge per surviving join "
         + "candidate; k=reject per name-agreement counter-example. "
         + "Edges and rejects reference nodes by .l.n/.r.n, which index the "
         + "k=node rows by .id -- read the nodes first. "
         + "PRUNED at contain>=\($mincontain) AND n_shared>=\($minshared): an "
         + "edge is a PROPOSAL backed by measured overlap, never a verified "
         + "join -- run `prg-join.sh dag` to verify and `run` to execute. "
         + "A reject is first-class evidence that two identically-named "
         + "columns must NOT be joined; dropping rejects makes the model "
         + "unable to warn."),
     keys: {
       id: "node ordinal, 0-based; the join key for .l.n/.r.n",
       file: "sidecar basename, without .prg.jsonl",
       sheet: "sheet name; \"\" for single-surface formats (csv/md/txt)",
       hdr_row: "1-based RENDERED header row, or null when the sheet refuses one",
       axis: "row|col|none -- WHERE the header lives. null hdr_row with axis=col is a key-value form, NOT a failure",
       c: "column ordinal within its node",
       hdr: "that column's header text",
       n_l: "distinct values in the left column",
       n_r: "distinct values in the right column",
       n_shared: "values present in BOTH; 0 with same_name=true is the reject case",
       contain: "n_shared / min(n_l,n_r) -- 1.0 means one side is a subset",
       uniq_l: "distinct/total on the left; ~1.0 suggests a key",
       uniq_r: "same, right",
       same_name: "headers match after normalisation. NOT evidence -- see rejects",
       why: "reject CODE, not prose -- see .why_codes below"
     },
     # The prose lives here ONCE.  Measured: all 844 rejects carried the same
     # 78-byte sentence, 66 kB of one repeated string in a 449 kB artifact.
     # A code keeps the row cheap and stays honest if a second reject class
     # ever appears -- whereas simply DELETING the constant field would make a
     # future second class silently indistinguishable from this one.
     why_codes: {
       same_name_zero_overlap:
         ("identical header, ZERO shared values -- name agreement is not "
        + "evidence.  sample_l/sample_r are the counter-example: read them "
        + "before overriding.")
     },
     counts: {
       node: ($nrows | length),
       edge: [.[] | select(.verdict == "candidate"
                           and (.contain >= ($mincontain | tonumber))
                           and (.n_shared >= ($minshared | tonumber)))] | length,
       reject: [.[] | select(.verdict != "candidate")] | length
     },
     eg: "jq -c 'select(.k==\"edge\" and .n_shared>=20)' join.prg.jsonl"}
  ),

  # Nodes, in schema order so .id is stable across runs of the same folder.
  ($nrows | to_entries[]
   | {k: "node", id: .key, file: .value.value.file, sheet: (.value.value.sheet // ""),
      hdr_row: .value.value.hdr_row, axis: .value.value.axis,
      cols: .value.value.cols, rows: .value.value.rows}),

  # Edges -- the pruned survivors.
  (.[]
   | select(.verdict == "candidate"
            and (.contain >= ($mincontain | tonumber))
            and (.n_shared >= ($minshared | tonumber)))
   | . as $e
   | {k: "edge",
      l: {n: $nid[$e.l | nodekey], c: $e.l.col, hdr: $e.l.hdr},
      r: {n: $nid[$e.r | nodekey], c: $e.r.col, hdr: $e.r.hdr},
      n_l: $e.n_l, n_r: $e.n_r, n_shared: $e.n_shared,
      contain: $e.contain, uniq_l: $e.uniq_l, uniq_r: $e.uniq_r,
      same_name: $e.same_name}),

  # Rejects -- counter-evidence, first-class.  Samples are kept: "these two
  # Start Date columns hold 2024 and 2025 dates" is the whole reason a reader
  # believes the reject instead of re-deriving it.
  (.[]
   | select(.verdict != "candidate")
   | . as $e
   | {k: "reject",
      l: {n: $nid[$e.l | nodekey], c: $e.l.col, hdr: $e.l.hdr},
      r: {n: $nid[$e.r | nodekey], c: $e.r.col, hdr: $e.r.hdr},
      n_l: $e.n_l, n_r: $e.n_r, n_shared: $e.n_shared,
      same_name: $e.same_name,
      why: (if ($e.same_name and $e.n_shared == 0)
            then "same_name_zero_overlap"
            # Any NEW reject class must not be silently folded into the code
            # above.  Carry its prose through verbatim and fail loudly in
            # review rather than mislabel it.
            else $e.why end),
      sample_l: $e.sample_l, sample_r: $e.sample_r})
