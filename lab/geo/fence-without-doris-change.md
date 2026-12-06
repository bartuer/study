# 不改 Doris 的电子围栏查询加速（geohash 预过滤 + 精确判定）

适用：Doris 2.x / 3.x / 4.x 原版镜像，不加插件、不改源码。思路是把"点在不在多边形里"拆成两步：

1. **粗过滤**：用一个普通字符串列 `gh`（点的 geohash 前缀）+ 前缀索引 / 分区裁剪，先把候选行从全表缩到围栏附近；
2. **精判**：只对候选行调用 Doris 自带的 `ST_Contains(ST_Polygon(...), ST_Point(lng, lat))`。

围栏是动态的也没关系：每次查询时把围栏多边形算成一组 geohash 前缀（在应用侧或一条 SQL 里算），用 `IN` / `LIKE 'xxx%'` 作为粗过滤条件。

---

## 1. 建表：加一列 geohash（写入时算好）

```sql
-- 示例：轨迹点表。gh 放在排序键最前面，Doris 的前缀索引（short key）会用上它
CREATE TABLE track_point (
    gh        VARCHAR(12)  NOT NULL COMMENT 'geohash, precision 7 (~150 m)',
    car_code  VARCHAR(64)  NOT NULL,
    ts        DATETIME     NOT NULL,
    lng       DOUBLE       NOT NULL,
    lat       DOUBLE       NOT NULL
    -- ... 其他列
)
DUPLICATE KEY(gh, car_code, ts)
DISTRIBUTED BY HASH(car_code) BUCKETS 32;
```

- `gh` 的精度：7 位 ≈ 153 m × 153 m，6 位 ≈ 1.2 km × 0.6 km。先用 7 位，测完再调。
- 已有的表不想动：建一张"影子表"或物化视图（异步 MV）只放 `gh, 主键, lng, lat`，查询时先在影子表上过滤再 join 回原表。

### 写入时计算 gh

Doris 4.x 文档里有 GeoHash 相关函数（见参考链接）；如果你的版本没有，就在写入端（Flink / Spark / Python）算好再写。Python 参考实现：

```python
_B32 = "0123456789bcdefghjkmnpqrstuvwxyz"
def geohash(lat, lng, precision=7):
    lat_r, lng_r = [-90.0, 90.0], [-180.0, 180.0]
    out, bits, ch, even = [], 0, 0, True
    while len(out) < precision:
        r, v = (lng_r, lng) if even else (lat_r, lat)
        mid = (r[0] + r[1]) / 2
        if v >= mid: ch = (ch << 1) | 1; r[0] = mid
        else:        ch = ch << 1;       r[1] = mid
        even = not even; bits += 1
        if bits == 5: out.append(_B32[ch]); bits = ch = 0
    return "".join(out)
```

---

## 2. 查询时：把围栏多边形变成 geohash 覆盖集合

对动态围栏，每次查询前在应用侧算一次"覆盖"（cover）：

1. 取多边形外包矩形，从较粗的精度（比如 5 位）开始，列出和外包矩形相交的所有格子；
2. 对每个格子判断和多边形的关系：
   - **完全在内**（格子 4 个角都在多边形内，且没有多边形的边穿过格子）→ 记为 `inside`，这一格里的点不用精判；
   - **完全在外**（格子和多边形不相交）→ 丢掉；
   - **跨边界** → 若没到最细精度（7 位）就细分成 32 个子格继续判断；到了最细精度记为 `boundary`；
3. 输出两组前缀：`inside_prefixes`、`boundary_prefixes`。

判断"格子和多边形的关系"：
- 点在多边形内：射线法（ray casting）；
- 边穿过格子：对多边形每条边和格子 4 条边做线段相交（叉积符号判定）。

```python
def point_in_poly(x, y, poly):            # poly: [(lng, lat), ...] 首尾不重复
    inside, n = False, len(poly)
    for i in range(n):
        x1, y1 = poly[i]; x2, y2 = poly[(i + 1) % n]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside

def seg_cross(a, b, c, d):
    def cr(o, p, q): return (p[0]-o[0])*(q[1]-o[1]) - (p[1]-o[1])*(q[0]-o[0])
    return (cr(a,b,c) * cr(a,b,d) < 0) and (cr(c,d,a) * cr(c,d,b) < 0)

def cell_rel(box, poly):                  # box = (lng0, lat0, lng1, lat1)
    x0, y0, x1, y1 = box
    corners = [(x0,y0),(x1,y0),(x1,y1),(x0,y1)]
    edges = list(zip(corners, corners[1:] + corners[:1]))
    pe = list(zip(poly, poly[1:] + poly[:1]))
    if any(seg_cross(a, b, c, d) for a, b in pe for c, d in edges): return "boundary"
    if any(x0 <= px <= x1 and y0 <= py <= y1 for px, py in poly):  return "boundary"
    return "inside" if point_in_poly(x0, y0, poly) else "outside"
```

（geohash 格子的经纬度范围用标准 decode 得到；细分就是在前缀后追加 32 个字符之一。）

---

## 3. 查询 SQL 模板

```sql
-- 应用侧把 inside_prefixes / boundary_prefixes 填进来（7 位前缀）
SELECT car_code, ts, lng, lat
FROM track_point
WHERE gh IN (/* inside_prefixes */ 'wx4g0b2', 'wx4g0b3', ...)      -- 格子整块在围栏内：不精判
UNION ALL
SELECT car_code, ts, lng, lat
FROM track_point
WHERE gh IN (/* boundary_prefixes */ 'wx4g0b8', 'wx4g0b9', ...)    -- 只对边界格子精判
  AND ST_Contains(
        ST_Polygon('POLYGON((116.30 39.90, 116.35 39.90, 116.35 39.95, 116.30 39.95, 116.30 39.90))'),
        ST_Point(lng, lat));
```

- 若前缀精度不统一（覆盖里有 5、6 位的大格子），改用 `gh LIKE 'wx4g0%'` 或 `LEFT(gh, 5) IN (...)`；`IN` 列表用最细精度最快。
- 前缀太多（上千个）时，把它们写进一张临时表（`INSERT INTO fence_cover VALUES ...`）再 `JOIN`。

---

## 4. 在你的数据集上测试的步骤

1. 选一个真实围栏（越不规则越好）和一张有经纬度的表；
2. 基线：
   ```sql
   SELECT COUNT(*) FROM t WHERE ST_Contains(ST_Polygon('<你的 WKT>'), ST_Point(lng, lat));
   ```
   记录耗时和结果行数 N0；
3. 加 `gh` 列（或建影子表），回填 7 位 geohash；
4. 应用侧算覆盖，跑第 3 节的 SQL，记录耗时和行数 N1；
5. **正确性**：N1 必须等于 N0（若不等，查是不是覆盖算漏了格子；跨经度 ±180°或极地附近要特殊处理）；
6. 看 `EXPLAIN` / profile：确认 `gh` 走了前缀索引（扫描行数应接近候选格子里的点数，而不是全表）；
7. 调参：精度 6 / 7 / 8 各试一次——精度越细，边界格子里需要精判的点越少，但前缀列表越长。

---

## 5. 什么时候这招不够

- 多边形非常细长、或者是很复杂的非凸形状：边界格子占比高，精判量大，加速有限；
- 每个查询要同时对成千上万个围栏判定：需要真正的空间索引（R 树 / S2 索引），那就得改 Doris（我们之前在 github 上的 doris 分支做的就是这个）。

---

参考：
- Doris GEO 类型与空间函数（ST_Point / ST_Polygon / ST_Contains，及 4.x 的 GeoHash 说明）：
  https://doris.apache.org/zh-CN/docs/4.x/sql-manual/basic-element/sql-data-types/semi-structured/GEO/
- 讲解页（geohash / S2 覆盖动画）：https://2td98m2q-8088.jpe1.devtunnels.ms/lab/geo.html
