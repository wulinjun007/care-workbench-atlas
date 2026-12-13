/* 三路径演示：正常执行 / 模型超时 / 人工退回。
   时间是本机实测值（见 trial 页），不是示意数字。 */
(function () {
  const host = document.getElementById("demo-svg");
  if (!host) return;
  const stepsEl = document.getElementById("demo-steps");
  const noteEl = document.getElementById("demo-note");
  const playBtn = document.getElementById("demo-play");
  const tabs = [...document.querySelectorAll("#demo-tabs button")];

  const NODES = [
    { id: "in", x: 30, y: 104, w: 140, label: "输入", sub: "3 个文件" },
    { id: "extract", x: 210, y: 104, w: 150, label: "抽取", sub: "本地 7B" },
    { id: "verify", x: 400, y: 104, w: 150, label: "核验", sub: "代码 + 人工" },
    { id: "out", x: 590, y: 104, w: 140, label: "交付", sub: "4 个产物" },
    { id: "store", x: 320, y: 218, w: 230, label: "检查点 / 产物", sub: "state.json · SQLite" },
  ];
  const EDGES = [["in", "extract"], ["extract", "verify"], ["verify", "out"], ["extract", "store"], ["verify", "store"]];

  const PATHS = {
    normal: {
      label: "正常执行",
      total: "约 102 秒",
      frames: [
        { title: "读入样本", desc: "7 天日志 27 条、3 种药、1 份能力评估。日志先按行号渲染，后面所有引用都指向这些行号。", on: ["in"], tone: "ok" },
        { title: "抽取 7 条风险", desc: "本地 7B 模型一次产出 7 条，含自杀意念、加药未记录、骶尾皮肤发红。耗时 69.8 秒。", on: ["extract"], tone: "ok" },
        { title: "代码核验，不交给模型", desc: "逐条做字符串定位：6 条精确命中，1 条行号有歧义被改正，0 条被误杀。这一步 0 次模型调用。", on: ["verify", "store"], tone: "ok" },
        { title: "人工确认 5 条高危", desc: "护士在待办里看到 5 条高危，点通过并留一句备注。通过动作写进事件流。", on: ["verify"], tone: "human" },
        { title: "生成家属版", desc: "只使用已核验的 7 条，平均句长 14.5 字，高危全部出现。写盘后再次运行不会重跑（0.08 秒返回）。", on: ["out", "store"], tone: "ok" },
      ],
    },
    timeout: {
      label: "模型超时",
      total: "约 64 秒",
      frames: [
        { title: "先试远程", desc: "按配置先请求远程端点。3 秒内没有响应，连接层直接失败。", on: ["extract"], tone: "warn" },
        { title: "判定降级", desc: "失败不是异常退出，而是一个状态：写 degraded=true，把同一提示词转给本地模型。", on: ["extract", "store"], tone: "warn" },
        { title: "本地完成抽取", desc: "本地 7B 用 36.9 秒产出 7 条。产物与正常路径同构，区别只在 manifest。", on: ["extract"], tone: "ok" },
        { title: "核验与人工不受影响", desc: "核验是代码，不依赖模型可用性；人工门照常。", on: ["verify"], tone: "ok" },
        { title: "交付并写明原因", desc: "家属版照常生成，manifest 里留下「远程端点不可达」。下游能区分「模型答得差」和「模型没答」。", on: ["out", "store"], tone: "ok" },
      ],
    },
    reject: {
      label: "人工退回",
      total: "0 秒写盘",
      frames: [
        { title: "抽取与核验都完成", desc: "7 条风险已落库进 state.json，家属版尚未生成。", on: ["extract", "verify", "store"], tone: "ok" },
        { title: "护士发现漏项", desc: "夜间起夜未开灯这条没有被抽出来。这是抽取模型的召回问题，不是核验能补的。", on: ["verify"], tone: "warn" },
        { title: "点退回并写原因", desc: "退回不是删除：rejected.json 记录原因与时间，7 条核验结果原地保留。", on: ["store"], tone: "danger" },
        { title: "不生成家属版", desc: "进程以退出码 4 结束。目录里只有 rejected.json 与 state.json，没有 family_weekly.md。", on: ["verify"], tone: "danger" },
        { title: "改提示词后从核验继续", desc: "补一条「夜间起夜」的抽取规则，重跑时抽取阶段重新执行，核验与人工结论可复用。", on: ["extract", "verify"], tone: "ok" },
      ],
    },
  };

  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  let path = "normal", i = 0, timer = null;
  const q = new URLSearchParams(location.search);
  const capture = q.get("capture") === "1";
  if (capture) document.body.classList.add("capture");
  if (q.get("path") && PATHS[q.get("path")]) path = q.get("path");
  if (q.get("frame")) i = Math.max(0, Math.min(4, parseInt(q.get("frame"), 10) || 0));

  function toneColor(t) {
    return t === "danger" ? "#b3261e" : t === "warn" ? "#8a5a00" : t === "human" ? "#0066cc" : "#1d6f42";
  }

  function draw() {
    const f = PATHS[path].frames[i];
    const on = new Set(f.on);
    const nodeSvg = NODES.map((n) => {
      const active = on.has(n.id);
      const stroke = active ? toneColor(f.tone) : "#c7c7cc";
      const fill = active ? "#ffffff" : "#f7f7f9";
      return `<g>
        <rect x="${n.x}" y="${n.y}" width="${n.w}" height="58" rx="9" fill="${fill}" stroke="${stroke}" stroke-width="${active ? 2 : 1}"/>
        <text x="${n.x + 14}" y="${n.y + 25}" font-size="13.5" font-weight="600" fill="#1d1d1f">${esc(n.label)}</text>
        <text x="${n.x + 14}" y="${n.y + 43}" font-size="11" fill="#6e6e73">${esc(n.sub)}</text>
        ${active ? `<circle cx="${n.x + n.w - 16}" cy="${n.y + 16}" r="4" fill="${toneColor(f.tone)}"/>` : ""}
      </g>`;
    }).join("");
    const edgeSvg = EDGES.map(([a, b]) => {
      const A = NODES.find((n) => n.id === a), B = NODES.find((n) => n.id === b);
      const ax = A.x + A.w / 2, ay = A.y + 58, bx = B.x + B.w / 2, by = B.y;
      if (B.id === "store") return `<path d="M${ax} ${ay} V${by}" stroke="#c7c7cc" stroke-width="1" fill="none" stroke-dasharray="3 3"/>`;
      return `<path d="M${A.x + A.w} ${A.y + 29} H${B.x}" stroke="#c7c7cc" stroke-width="1.2" fill="none" marker-end="url(#a2)"/>`;
    }).join("");

    host.innerHTML = `<svg viewBox="0 0 760 300" role="img" aria-label="${esc(PATHS[path].label)} 流程状态图">
      <defs><marker id="a2" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="6" markerHeight="6" orient="auto"><path d="M0 0 L8 4 L0 8 z" fill="#c7c7cc"/></marker></defs>
      <text x="30" y="46" font-size="11" fill="#86868b" letter-spacing=".08em">${esc(PATHS[path].label)} · ${esc(PATHS[path].total)}</text>
      <text x="30" y="74" font-size="17" font-weight="600" fill="#1d1d1f">${esc(f.title)}</text>
      ${edgeSvg}${nodeSvg}
    </svg>`;
    noteEl.textContent = f.desc;
    stepsEl.innerHTML = PATHS[path].frames.map((x, k) =>
      `<li class="${k === i ? "on" : k < i ? "done" : ""}"><b>${esc(x.title)}</b></li>`).join("");
    [...stepsEl.children].forEach((li, k) => li.addEventListener("click", () => { stop(); i = k; draw(); }));
  }

  function stop() { if (timer) { clearInterval(timer); timer = null; playBtn.textContent = "播放"; } }
  function play() {
    if (timer) return stop();
    if (i >= PATHS[path].frames.length - 1) i = 0;
    draw();
    playBtn.textContent = "暂停";
    timer = setInterval(() => {
      if (i >= PATHS[path].frames.length - 1) { stop(); return; }
      i++; draw();
    }, 1900);
  }

  if (capture) {
    playBtn.style.display = "none";
    tabs.forEach((x) => x.setAttribute("aria-selected", String(x.dataset.path === path)));
  }
  tabs.forEach((b) => b.addEventListener("click", () => {
    stop(); path = b.dataset.path; i = 0;
    tabs.forEach((x) => x.setAttribute("aria-selected", String(x === b || (capture && x.dataset.path === path))));
    draw();
  }));
  playBtn.addEventListener("click", play);
  // 标签页方向键切换
  document.getElementById("demo-tabs").addEventListener("keydown", (e) => {
    if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
    e.preventDefault();
    const k = tabs.findIndex((x) => x.getAttribute("aria-selected") === "true");
    const next = tabs[(k + (e.key === "ArrowRight" ? 1 : tabs.length - 1)) % tabs.length];
    next.focus(); next.click();
  });
  draw();
})();
