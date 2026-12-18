// FRP：拖拽 = “按下之后、松开之前的所有移动”
// 没有 isDragging 标志位，没有 if (isDragging)
const { fromEvent, map, switchMap, takeUntil } = rxjs;
const box = root.querySelector(".box");
const area = root.querySelector(".area");

const down$ = fromEvent(box, "pointerdown");
const move$ = fromEvent(document, "pointermove");
const up$   = fromEvent(document, "pointerup");

const drag$ = down$.pipe(
  switchMap(start => {
    const ox = start.clientX - box.offsetLeft;
    const oy = start.clientY - box.offsetTop;
    return move$.pipe(
      map(e => ({ x: e.clientX - ox, y: e.clientY - oy })),
      takeUntil(up$)                       // 松开 = 这条子流结束
    );
  })
);

keep(drag$.subscribe(p => {
  box.style.left = Math.max(0, Math.min(p.x, area.clientWidth - 60)) + "px";
  box.style.top  = Math.max(0, Math.min(p.y, area.clientHeight - 60)) + "px";
}));
