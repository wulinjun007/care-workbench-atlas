/* 机制示意图渲染器：把每个项目的拓扑画成中文流程/结构图。
   来源标注为「机制示意」——依据仓库源码与文档重绘，不是产品截图。 */
(function () {
  const W = 780, PAD = 26, COLW = 246, BOXW = 196, BOXH = 46, ROWH = 76, TOP = 44;
  const FILL = {
    client: ["#f5f5f7", "#c7c7cc"],
    flow: ["#ffffff", "#c7c7cc"],
    agent: ["#eef5ff", "#b7d0ef"],
    local: ["#eef7f2", "#b9d6c6"],
    remote: ["#fdf6ec", "#e2cda6"],
    human: ["#fdf1f0", "#e3bfbb"],
    store: ["#f4f4f6", "#c7c7cc"],
    gate: ["#fffdf2", "#dcc98d"],
  };
  const LABEL = {
    client: "客户端", flow: "流程", agent: "智能体", local: "本地/模型",
    remote: "远程模型", human: "人工", store: "存储", gate: "判定",
  };
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

  function wrap(text, max) {
    const chars = [...text];
    if (chars.length <= max) return [text];
    const lines = [];
    let cur = "";
    for (const ch of chars) {
      cur += ch;
      if (cur.length >= max) { lines.push(cur); cur = ""; }
    }
    if (cur) lines.push(cur);
    return lines.slice(0, 2);
  }

  function render(spec, opts = {}) {
    const rows = Math.max(...spec.nodes.map((n) => n.row)) + 1;
    const H = TOP + rows * ROWH + 16;
    const x = (col) => PAD + col * COLW;
    const y = (row) => TOP + row * ROWH;
    const pos = {};
    spec.nodes.forEach((n) => { pos[n.id] = { x: x(n.col), y: y(n.row), n }; });

    let edgeSvg = "";
    (spec.edges || []).forEach(([a, b, label]) => {
      const A = pos[a], B = pos[b];
      if (!A || !B) return;
      let d, lx, ly;
      if (A.n.col === B.n.col) {
        const ax = A.x + BOXW / 2, ay1 = A.y + BOXH, ay2 = B.y;
        d = `M${ax} ${ay1} V${ay2}`;
        lx = ax + 8; ly = (ay1 + ay2) / 2;
      } else if (A.n.row === B.n.row) {
        const ay = A.y + BOXH / 2, ax1 = A.x + BOXW, ax2 = B.x;
        d = `M${ax1} ${ay} H${ax2}`;
        lx = (ax1 + ax2) / 2; ly = ay - 6;
      } else {
        const ax = A.x + BOXW, ay = A.y + BOXH / 2;
        const bx = B.x, by = B.y + BOXH / 2;
        const mx = ax + 22;
        d = `M${ax} ${ay} H${mx} V${by} H${bx}`;
        lx = mx + 4; ly = (ay + by) / 2;
      }
      edgeSvg += `<path d="${d}" fill="none" stroke="#9a9aa0" stroke-width="1.1" marker-end="url(#arw)"/>`;
      if (label) edgeSvg += `<text x="${lx}" y="${ly}" font-size="10.5" fill="#86868b">${esc(label)}</text>`;
    });

    const boxes = spec.nodes.map((n) => {
      const [fill, stroke] = FILL[n.type] || FILL.flow;
      const lines = wrap(n.label, n.type === "human" ? 12 : 14);
      const cx = x(n.col) + BOXW / 2;
      const ty = y(n.row) + BOXH / 2 - (lines.length - 1) * 7 + 4;
      const tspans = lines.map((l, i) => `<tspan x="${cx}" y="${ty + i * 15}">${esc(l)}</tspan>`).join("");
      const dashed = n.type === "store" ? ' stroke-dasharray="4 3"' : "";
      return `<g>
        <rect x="${x(n.col)}" y="${y(n.row)}" width="${BOXW}" height="${BOXH}" rx="8" fill="${fill}" stroke="${stroke}" stroke-width="1.1"${dashed}/>
        <text text-anchor="middle" font-size="12.5" fill="#1d1d1f" font-weight="500">${tspans}</text>
      </g>`;
    }).join("");

    const cols = (spec.cols || []).map((c, i) =>
      `<text x="${x(i) + 2}" y="22" font-size="10.5" fill="#86868b" letter-spacing=".08em">${esc(c)}</text>`
    ).join("");

    return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(opts.alt || "机制示意图")}" xmlns="http://www.w3.org/2000/svg">
      <defs><marker id="arw" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="6" markerHeight="6" orient="auto">
        <path d="M0 0 L8 4 L0 8 z" fill="#9a9aa0"/></marker></defs>
      ${cols}${edgeSvg}${boxes}
    </svg>`;
  }

  window.CARE_DIAGRAM = { render, LABEL };
})();
