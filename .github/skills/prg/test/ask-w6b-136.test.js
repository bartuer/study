// 136 W6B: plan-kind fix_sites (mb8 mb170 mb173 mb23 sv741) -> every claimed feature present + linked
const { test } = require('node:test');
const assert = require('node:assert/strict');
const { outTask } = require('../ask-shape.js');

const schema = { tables: [{ file: 'source.xlsx', sheet: 'Data' }] };
const req = (t) => t.requires.join(' ');

test('filters asked -> native autoFilter over the full range with readback', () => {
    const t = outTask('Make this data prettier, add borders, filters and basic colors.', schema);
    assert.ok(t);
    assert.match(req(t), /AutoFilter.*full header row/);
    assert.match(req(t), /read back worksheet\.autoFilter/);
});

test('review-before-apply reconcile -> preview kind, workbook unchanged, normalize mixed text', () => {
    const t = outTask('reconcile all the new winter party data into this sheet - let me review the changes before applying them', schema);
    assert.equal(t?.kind, 'preview');
    assert.match(req(t), /workbook unchanged/);
    assert.match(req(t), /flag every mismatch/);
    assert.match(req(t), /splitting it into separate normalized columns \(e\.g\. Type and Duration\)/);
});

test('chart sources use table columns or dynamic names, never fixed row caps', () => {
    const t = outTask('create a box and whisker view of how non talking minutes might be affecting our outcomes', schema);
    assert.equal(t?.kind, 'chart');
    assert.match(req(t), /Table\[Column\].*never fixed row caps/);
});

test('dashboard -> KPIs + charts + a working control wired into them', () => {
    const t = outTask('I want to build a dashboard for this data', schema);
    assert.ok(t);
    assert.match(req(t), /dropdown wired into the KPI/);
    assert.match(req(t), /slicer\/PivotChart/);
    assert.match(req(t), /Change the control once/);
});

test('solver model -> every constraint LHS depends on the decision cell, self-checked', () => {
    const t = outTask('Build out the Solver Model sheet - objective function to maximize draw-down, decision variable for the allocation percentage, and constraints. Flag any violations with conditional formatting.', schema);
    assert.ok(t);
    assert.match(req(t), /constraint LHS.*depends on the decision cell/);
    assert.match(req(t), /change a decision cell.*every constraint LHS changed/);
});

test('plain review/chart asks are not mistaken for preview or dashboard', () => {
    assert.notEqual(outTask('review the sheet for errors', schema)?.kind, 'preview');
    assert.doesNotMatch(req(outTask('create a column chart of sales', schema)), /dropdown/);
});

// 136 W6B r2 (w6b136 smoke 1/5: mb170/sv741/mb173 ran prg-ask nocorpus -> tokens-only, no schema, NEXT a bare --apply)
const none = { tables: [] };
test('r2: nocorpus preview ask still gets the preview kind', () => {
    const t = outTask('reconcile all the new winter party data into this sheet - let me review the changes before applying them', none);
    assert.equal(t?.kind, 'preview');
    assert.match(req(t), /Type and Duration/);
});
test('r2: nocorpus solver/chart asks keep their object rules', () => {
    const s = outTask('Build out the Solver Model sheet - objective function to maximize Medicaid draw-down, decision variable for the allocation percentage, and constraints', none);
    assert.equal(s?.kind, 'objects');
    assert.match(req(s), /EVERY source\/fund\/item.*never its static current amount/);
    const c = outTask('create a box and whisker view of how non talking minutes might be affecting our outcomes', none);
    assert.equal(c?.kind, 'objects');
    assert.match(req(c), /spill range/);
    assert.equal(outTask('what is the total revenue', none), null);
});
test('r2: filters readback empty -> apply then read back', () => {
    assert.match(req(outTask('add borders, filters and basic colors', schema)), /autoFilter\.apply\(range\)/);
});
test('r2b: harness transcript-only corpus counts as no tables; solver no-mapping assumption', () => {
    const c = outTask('create a box and whisker view of how non talking minutes might be affecting our outcomes', { tables: [{ file: 'transcript.jsonl', sheet: 'transcript' }] });
    assert.equal(c?.kind, 'objects');
    const s = outTask('Build out the Solver Model sheet - objective function, decision variable, constraints', none);
    assert.match(req(s), /no explicit item mapping, do not leave the other items fixed/);
});
