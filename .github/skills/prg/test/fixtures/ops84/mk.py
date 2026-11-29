#!/usr/bin/env python3
"""84 L.9 / V3.5 twin fixtures: per op kind one {op, sql, excel twin, inputs, expected rows}.
expected = an independent Python interpretation of op{} (not sqlite); check.sh asserts sqlite(sql) == expected,
and the OA jest mock (54 I.3/V3.4) asserts its Excel twin evaluated on sales/regions sheets == expected."""
import csv, json, random, os
H = os.path.dirname(os.path.abspath(__file__))
random.seed(849)
S = [['id', 'region', 'product', 'qty', 'amount']]
for i in range(40):
    S.append([i + 1, ['North', 'South', 'East', 'West'][random.randrange(4)], f'P{i % 5}', i % 7 + 1, (i * 37 % 101) * 10 + 5])
R = [['region', 'manager'], ['North', 'M_North'], ['South', 'M_South'], ['East', 'M_East'], ['West', 'M_West']]
for n, t in (('sales', S), ('regions', R)):
    with open(f'{H}/{n}.csv', 'w', newline='') as f: csv.writer(f, lineterminator='\n').writerows(t)
rows = [dict(zip(S[0], r)) for r in S[1:]]
reg = {r[0]: r[1] for r in R[1:]}
# sheet layout for the twin: sheet "sales" A1:E41 (A id, B region, C product, D qty, E amount), "regions" A1:B5
ops = []
# J.1 (84 Protocol v3.1 J1): hand-written vanilla js twin per op: (input) => rows, header first; input = {table: [[header..], [row..]..]}
JS = {
 'filter': 'i=>{const[h,...r]=i.sales;return[h,...r.filter(x=>x[1]=="North"&&x[4]>500)]}',
 'lookup': 'i=>{const m=new Map(i.regions.slice(1));return[["id","region","manager"],...i.sales.slice(1).filter(x=>x[0]<=5&&m.has(x[1])).map(x=>[x[0],x[1],m.get(x[1])])]}',
 'group': 'i=>{const g={};for(const x of i.sales.slice(1)){const a=g[x[1]]??=[0,0];a[0]++;a[1]+=x[4]}return[["region","n","amount"],...Object.keys(g).sort().map(k=>[k,...g[k]])]}',
 'pivot': 'i=>{const r=i.sales.slice(1),c=[...new Set(r.map(x=>x[1]))].sort(),p=[...new Set(r.map(x=>x[2]))].sort();return[["product",...c],...p.map(q=>[q,...c.map(k=>r.reduce((s,x)=>s+(x[2]==q&&x[1]==k?x[3]:0),0))])]}',
 'distinct': 'i=>[["product"],...[...new Set(i.sales.slice(1).map(x=>x[2]))].sort().map(p=>[p])]',
 'sort': 'i=>[["id","amount"],...i.sales.slice(1).sort((a,b)=>b[4]-a[4]||a[0]-b[0]).slice(0,5).map(x=>[x[0],x[4]])]',
 'rows': 'i=>{const[h,...r]=i.sales;return[h,...r.filter(x=>x[0]>=11&&x[0]<=14)]}',
 'agg': 'i=>{const v=i.sales.slice(1).filter(x=>x[1]=="South").map(x=>x[4]);return[["n","sum","max"],[v.length,v.reduce((a,b)=>a+b,0),Math.max(...v)]]}',
}
def add(name, op, sql, excel, exp, cols):
    ops.append({'name': name, 'op': op, 'sql': sql, 'excel': excel, 'js': JS[name], 'cols': cols, 'expected': exp})
w = [r for r in rows if r['region'] == 'North' and r['amount'] > 500]
add('filter', {'kind': 'filter', 'table': 'sales', 'where': "region = 'North' AND amount > 500"},
    "SELECT id, region, product, qty, amount FROM sales WHERE region = 'North' AND amount > 500 ORDER BY id",
    '=FILTER(sales!A2:E41,(sales!B2:B41="North")*(sales!E2:E41>500))',
    [[r[c] for c in S[0]] for r in w], S[0])
add('lookup', {'kind': 'lookup', 'table': 'sales', 'join': {'table': 'regions', 'on': 'region'}, 'where': 'id <= 5'},
    "SELECT s.id, s.region, r.manager FROM sales s JOIN regions r ON r.region = s.region WHERE s.id <= 5 ORDER BY s.id",
    '=HSTACK(sales!A2:B6,XLOOKUP(sales!B2:B6,regions!A2:A5,regions!B2:B5))',
    [[r['id'], r['region'], reg[r['region']]] for r in rows if r['id'] <= 5], ['id', 'region', 'manager'])
g = {}
for r in rows: a = g.setdefault(r['region'], [0, 0]); a[0] += 1; a[1] += r['amount']
add('group', {'kind': 'group', 'table': 'sales', 'keys': ['region'], 'aggs': [{'fn': 'count', 'col': '*'}, {'fn': 'sum', 'col': 'amount'}],
              'order': [{'col': 'region', 'dir': 'asc'}]},
    "SELECT region, COUNT(*) AS n, SUM(amount) AS amount FROM sales GROUP BY region ORDER BY region",
    '=DROP(GROUPBY(sales!B2:B41,HSTACK(sales!E2:E41,sales!E2:E41),HSTACK(COUNT,SUM),0,0),1)',
    [[k, g[k][0], g[k][1]] for k in sorted(g)], ['region', 'n', 'amount'])
prods = sorted({r['product'] for r in rows}); regs = sorted(g)
pv = [[p] + [sum(r['qty'] for r in rows if r['product'] == p and r['region'] == k) for k in regs] for p in prods]
add('pivot', {'kind': 'pivot', 'table': 'sales', 'keys': ['product'], 'cols': ['region'], 'aggs': [{'fn': 'sum', 'col': 'qty'}]},
    "SELECT product, " + ', '.join(f"SUM(CASE WHEN region = '{k}' THEN qty ELSE 0 END) AS \"{k}\"" for k in regs) + " FROM sales GROUP BY product ORDER BY product",
    '=LET(p,DROP(PIVOTBY(sales!C2:C41,sales!B2:B41,sales!D2:D41,SUM,0,0,,0),1),IF(p="",0,p))',
    pv, ['product'] + regs)
add('distinct', {'kind': 'distinct', 'table': 'sales', 'keys': ['product'], 'order': [{'col': 'product', 'dir': 'asc'}]},
    "SELECT DISTINCT product FROM sales ORDER BY product",
    '=SORT(UNIQUE(sales!C2:C41))', [[p] for p in prods], ['product'])
top = sorted(rows, key=lambda r: (-r['amount'], r['id']))[:5]
add('sort', {'kind': 'sort', 'table': 'sales', 'order': [{'col': 'amount', 'dir': 'desc'}, {'col': 'id', 'dir': 'asc'}], 'limit': 5},
    "SELECT id, amount FROM sales ORDER BY amount DESC, id ASC LIMIT 5",
    '=TAKE(SORTBY(HSTACK(sales!A2:A41,sales!E2:E41),sales!E2:E41,-1,sales!A2:A41,1),5)',
    [[r['id'], r['amount']] for r in top], ['id', 'amount'])
add('rows', {'kind': 'rows', 'table': 'sales', 'where': 'id BETWEEN 11 AND 14'},
    "SELECT id, region, product, qty, amount FROM sales WHERE id BETWEEN 11 AND 14 ORDER BY id",
    '=FILTER(sales!A2:E41,(sales!A2:A41>=11)*(sales!A2:A41<=14))',
    [[r[c] for c in S[0]] for r in rows if 11 <= r['id'] <= 14], S[0])
add('agg', {'kind': 'group', 'table': 'sales', 'where': "region = 'South'", 'keys': [],
            'aggs': [{'fn': 'count', 'col': '*'}, {'fn': 'sum', 'col': 'amount'}, {'fn': 'max', 'col': 'amount'}]},
    "SELECT COUNT(*), SUM(amount), MAX(amount) FROM sales WHERE region = 'South'",
    '=HSTACK(COUNTIFS(sales!B2:B41,"South"),SUMIFS(sales!E2:E41,sales!B2:B41,"South"),MAXIFS(sales!E2:E41,sales!B2:B41,"South"))',
    [[sum(1 for r in rows if r['region'] == 'South'), sum(r['amount'] for r in rows if r['region'] == 'South'),
      max(r['amount'] for r in rows if r['region'] == 'South')]], ['n', 'sum', 'max'])
json.dump({'version': 1, 'sheets': {'sales': 'sales.csv -> sheet sales A1:E41', 'regions': 'regions.csv -> sheet regions A1:B5'},
           'ops': ops}, open(f'{H}/ops.json', 'w'), indent=1)
