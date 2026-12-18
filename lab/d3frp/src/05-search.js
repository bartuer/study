// FRP：搜索联想。防抖、去重、取消过期请求、超时重试——全是算子
const { fromEvent, map, debounceTime, distinctUntilChanged,
        switchMap, timer, of, catchError, retry, timeout } = rxjs;
const input = root.querySelector("input");
const out = root.querySelector(".out");

// 假装是网络请求：随机延迟，偶尔失败
const words = ["d3", "data", "datum", "debounce", "declarative", "drag",
               "filter", "flatMap", "frp", "functional", "fromEvent", "fold"];
const fakeFetch = q => timer(150 + Math.random() * 700).pipe(
  map(() => {
    if (Math.random() < 0.2) throw new Error("网络抖动");   // 模拟失败（这是“外部世界”，不是我们的逻辑）
    return words.filter(w => w.startsWith(q));
  })
);

keep(fromEvent(input, "input").pipe(
  map(e => e.target.value.trim()),
  debounceTime(250),                  // 停手 250ms 才发
  distinctUntilChanged(),             // 和上次一样就不发
  switchMap(q => fakeFetch(q).pipe(   // 新输入到来，自动取消旧请求
    timeout(600),                     // 超时算失败
    retry(2),                         // 失败重试两次
    map(list => `「${q}」→ ${list.join(", ") || "（无）"}`),
    catchError(err => of(`「${q}」→ 失败：${err.message}`))
  ))
).subscribe(text => out.textContent = text));
