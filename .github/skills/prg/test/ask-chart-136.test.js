const { test } = require('node:test');
const assert = require('node:assert/strict');
const { outTask } = require('../ask-shape.js');

const schema = { tables: [{ file: 'source.xlsx', sheet: 'Data' }] };
const task = (q, s = schema) => outTask(q, s);
const requirements = (t) => t.requires.join(' ');

test('implicit monthly total overlay requires a verified native combo chart', () => {
    const t = task('Show me breakdown per month with a total overlay');
    assert.equal(t?.kind, 'chart');
    assert.match(requirements(t), /charts\.add/);
    assert.match(requirements(t), /stacked columns.*Total.*line/i);
    assert.match(requirements(t), /double.count/i);
    assert.match(requirements(t), /series.*types.*numeric/i);
    assert.match(requirements(t), /final reply.*numeric/i);
});

test('box-and-whisker view requires raw observations and stated insights', () => {
    const t = task('create a box and whisker view of waiting minutes by outcome and give insights for directors');
    assert.equal(t?.kind, 'chart');
    assert.match(requirements(t), /BoxWhisker/);
    assert.match(requirements(t), /raw observations.*full source/i);
    assert.match(requirements(t), /not.*quartiles/i);
    assert.match(requirements(t), /plotVisibleOnly=false/);
    assert.match(requirements(t), /final reply.*numeric/i);
    assert.match(requirements(t), /causation/i);
});

test('hyphenated box plot and show-chart requests also build charts', () => {
    for (const q of ['Plot a box-and-whisker distribution', 'Show me a chart of revenue']) {
        assert.equal(task(q)?.kind, 'chart');
    }
});

test('mixed calculations keep their kind and receive chart requirements', () => {
    const t = task('Calculate margin by month and add a chart');
    assert.equal(t?.kind, 'calculation');
    assert.match(requirements(t), /charts\.add/);
    const pivot = task('Create a pivot table and a chart of sales');
    assert.equal(pivot?.kind, 'pivot');
    assert.match(requirements(pivot), /native Excel PivotTable/);
    assert.match(requirements(pivot), /charts\.add/);
});

test('explanatory questions and non-chart tasks are unchanged', () => {
    for (const q of ['What is a box and whisker plot?', 'What does the chart show?', 'What is the monthly total?']) {
        assert.equal(task(q), null);
    }
    assert.equal(task('Calculate monthly totals')?.kind, 'calculation');
    assert.equal(task('Create a chart', { tables: [{ file: 'source.csv' }] }), null);
    const trend = task('Create a chart and add a trendline');
    assert.match(requirements(trend), /trendlines\.add/);
});
