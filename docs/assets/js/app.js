/* 页面行为：排名表排序/筛选、项目卡片渲染、复制、入场动效。 */
(function () {
  document.documentElement.classList.add("js");
  const DATA = window.CARE_DATA;
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const ELDER = new Set(["companion", "silverpilot", "home-care-agent", "dosezy", "opencare"]);
  const hasUI = (w) => /浏览器|桌面|PWA|Web|界面|画布|CLI/.test(w.caps.client);
  function badge(v) {
    const m = { "实测通过": "ok", "实测受限": "warn", "官方演示可见": "warn", "源码或文档可见": "mute", "待核验": "danger" };
    return `<span class="badge ${m[v] || "mute"}"><i class="pip"></i>${esc(v)}</span>`;
  }

  /* ---------------- 入场 ---------------- */
  const io = new IntersectionObserver((es) => {
    es.forEach((e) => { if (e.isIntersecting) { e.target.classList.add("in"); io.unobserve(e.target); } });
  }, { rootMargin: "0px 0px -8% 0px", threshold: 0.05 });
  $$(".reveal").forEach((el) => io.observe(el));
  // 安全阀：即使观察器没触发（打印、无头浏览器、脚本部分失败），2.2 秒后也把内容放出来
  setTimeout(() => $$(".reveal").forEach((el) => el.classList.add("in")), 2200);

  /* ---------------- 数字滚动 ---------------- */
  $$("[data-count]").forEach((el) => {
    const target = Number(el.dataset.count);
    const dec = Number(el.dataset.dec || 0);
    const prefix = el.dataset.prefix || "", suffix = el.dataset.suffix || "";
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (reduce) return;
    let started = false;
    const run = () => {
      if (started) return; started = true;
      const t0 = performance.now(), dur = 900;
      const tick = (t) => {
        const p = Math.min(1, (t - t0) / dur);
        const eased = 1 - Math.pow(1 - p, 3);
        el.textContent = prefix + (target * eased).toFixed(dec).replace(/\B(?=(\d{3})+(?!\d))/g, ",") + suffix;
        if (p < 1) requestAnimationFrame(tick);
      };
      requestAnimationFrame(tick);
    };
    new IntersectionObserver((es) => es.forEach((e) => e.isIntersecting && run()), { threshold: .4 }).observe(el);
  });

  /* ---------------- 排名表 ---------------- */
  const tableBody = $("#rank-body");
  if (tableBody) {
    let sortKey = "total", dir = -1, filter = "all";
    const rows = DATA.items;
    const sel = (w) => {
      if (filter === "ui") return hasUI(w);
      if (filter === "local") return w.sub.local >= 8;
      if (filter === "checkpoint") return w.sub.checkpoint >= 3;
      if (filter === "elder") return ELDER.has(w.id);
      return true;
    };
    const val = (w, k) => k === "total" ? w.scores.total : k === "stars" ? w.stars : w.scores[k];
    function draw() {
      const list = rows.filter(sel).slice().sort((a, b) => {
        const d = val(a, sortKey) - val(b, sortKey);
        return d === 0 ? a.rank - b.rank : d * dir;
      });
      tableBody.innerHTML = list.map((w) => {
        const s = w.scores;
        return `<tr data-id="${w.id}" tabindex="0" role="link" aria-label="跳到 ${esc(w.name)} 的图解">
          <td class="rank-no">${w.rank}</td>
          <td class="pname">${esc(w.name)}<small>${esc(w.cn)}</small></td>
          <td class="score-cell">${s.total}<span style="color:var(--muted-2);font-weight:400">/100</span></td>
          <td>
            <div class="bar" title="业务 ${s.biz}/40 · 协同 ${s.collab}/30 · 追踪 ${s.trace}/20 · 维护 ${s.maint}/10">
              <i class="b1" style="width:${s.biz / 100 * 100}%"></i><i class="b2" style="width:${s.collab / 100 * 100}%"></i><i class="b3" style="width:${s.trace / 100 * 100}%"></i><i class="b4" style="width:${s.maint / 100 * 100}%"></i>
            </div>
            <div style="font-size:11px;color:var(--muted);margin-top:4px;font-variant-numeric:tabular-nums">${s.biz} · ${s.collab} · ${s.trace} · ${s.maint}</div>
          </td>
          <td style="min-width:190px">${esc(w.caps.client)}</td>
          <td><div class="tags">${w.caps.selection.map((x) => `<span class="badge mute">${x === "manual" ? "手动切换" : x === "auto" ? "自动路由" : "多智能体"}</span>`).join("") || '<span class="badge mute">不涉及</span>'}</div></td>
          <td style="min-width:150px"><div class="tags">${w.caps.recovery.slice(0, 3).map((x) => `<span class="badge mute">${esc(x)}</span>`).join("")}</div></td>
          <td>${badge(w.verify)}</td>
        </tr>`;
      }).join("");
      $$("#rank thead th").forEach((th) => {
        const k = th.dataset.key;
        th.setAttribute("aria-sort", k === sortKey ? (dir === -1 ? "descending" : "ascending") : "none");
      });
      const jump = (tr) => {
        const el = document.getElementById("p-" + tr.dataset.id);
        if (el) el.scrollIntoView({ behavior: "smooth", block: "start" });
      };
      $$("#rank tbody tr").forEach((tr) => {
        tr.addEventListener("click", () => jump(tr));
        tr.addEventListener("keydown", (e) => {
          if (e.key === "Enter" || e.key === " ") { e.preventDefault(); jump(tr); }
        });
      });
    }
    $$("#rank thead th").forEach((th) => th.addEventListener("click", () => {
      const k = th.dataset.key;
      if (!k) return;
      if (k === sortKey) dir *= -1; else { sortKey = k; dir = -1; }
      draw();
    }));
    $$(".table-tools .chip").forEach((b) => b.addEventListener("click", () => {
      filter = b.dataset.filter;
      $$(".table-tools .chip").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
      draw();
    }));
    draw();
  }

  /* ---------------- 项目区 ---------------- */
  const projects = $("#projects");
  if (projects) {
    projects.innerHTML = DATA.items.map((w) => {
      const s = w.scores;
      const steps = ["输入解析", "风险抽取", "家属版生成", "人工复核", "存档追溯"];
      return `<section class="project" id="p-${w.id}">
        <div class="p-head">
          <span class="p-rank">No.${String(w.rank).padStart(2, "0")}</span>
          <h3>${esc(w.name)}</h3>
          <span class="badge mute">${esc(w.repo)}</span>
          <span class="badge mute">★ ${w.stars.toLocaleString("en-US")}</span>
          <span class="badge mute">${esc(w.release)}</span>
          ${badge(w.verify)}
        </div>
        <p class="p-sub">${esc(w.license)} · 最近推送 ${esc(w.pushed)} · 总分 <b>${s.total}</b>（业务 ${s.biz}/40 · 协同 ${s.collab}/30 · 追踪 ${s.trace}/20 · 维护 ${s.maint}/10）</p>

        <div class="p-grid">
          <div class="p-main">
            <dl class="facts">
              <dt>客户端在哪</dt><dd>${esc(w.caps.client)}</dd>
              <dt>推理在哪</dt><dd>${esc(w.caps.inference)}</dd>
              <dt>怎么选模型</dt><dd><div class="tags">${w.caps.selection.map((x) => `<span class="badge mute">${x === "manual" ? "手动切换" : x === "auto" ? "按任务自动选" : "多智能体协作"}</span>`).join("") || "不涉及"}</div></dd>
              <dt>怎么交接</dt><dd>${esc(w.caps.handoff)}</dd>
              <dt>存哪</dt><dd>${esc(w.caps.storage)}</dd>
              <dt>怎么恢复</dt><dd><div class="tags">${w.caps.recovery.map((x) => `<span class="badge mute">${esc(x)}</span>`).join("")}</div></dd>
            </dl>
            <div class="borrow"><h4>可以借走的一招</h4><p>${esc(w.borrow)}</p></div>
            <ul class="evidence">${w.evidence.map((e) => `<li>
              <span class="lv">${esc(e.level)}</span>${esc(e.claim)}
              <div><a href="${e.url}" target="_blank" rel="noopener">${e.url.replace("https://github.com/", "github.com/")}</a></div>
              ${e.quote ? `<blockquote>${esc(e.quote)}</blockquote>` : ""}
            </li>`).join("")}</ul>
            <p class="quote-src" style="margin-top:12px">核验说明：${esc(w.verify_note)}</p>
          </div>
          <div class="p-side">
            <div class="diagram">
              ${CARE_DIAGRAM.render(w.diagram, { alt: w.name + " 的机制示意" })}
              <div class="cap"><b>机制示意<span class="swipe-hint">（可左右滑动）</span></b><span>依据 ${esc(w.repo)}@${esc(w.head)} 的源码与文档重绘</span></div>
            </div>
            <div class="p-pair">
              <div>
                ${w.shots.length ? w.shots.map((sh) => `<figure class="shot"><img src="${sh.src}" alt="${esc(sh.caption)}" loading="lazy"><figcaption><b>${esc(sh.shows)}</b> · ${esc(sh.caption)}<br><span class="quote-src">${esc(sh.credit)}</span></figcaption></figure>`).join("") : `<div class="callout" style="font-size:13.5px"><h4>没有真实界面图</h4><p style="margin:0">该项目未提供可用的界面截图；上图是依据源码重绘的机制示意。</p></div>`}
              </div>
              <div>
                <div class="cmd">
                  <pre><code>${esc(w.trial.cmd)}</code></pre>
                  <button class="copy" data-copy="${esc(w.trial.cmd)}">复制</button>
                </div>
                <dl class="trial-grid">
                  <dt>输入</dt><dd>${esc(w.trial.input)}</dd>
                  <dt>动作</dt><dd>${esc(w.trial.action)}</dd>
                  <dt>通过条件</dt><dd>${esc(w.trial.ok)}</dd>
                </dl>
              </div>
            </div>
          </div>
        </div>
      </section>`;
    }).join("");

    $("#p-index").innerHTML = DATA.items.map((w) =>
      `<a href="#p-${w.id}">${String(w.rank).padStart(2, "0")} ${esc(w.name)}</a>`).join("");
  }

  /* ---------------- 复制 ---------------- */
  document.addEventListener("click", (e) => {
    const b = e.target.closest("[data-copy]");
    if (!b) return;
    const done = () => {
      const old = b.textContent; b.textContent = "已复制";
      setTimeout(() => { b.textContent = old; }, 1400);
    };
    const fallback = () => {
      const ta = document.createElement("textarea");
      ta.value = b.dataset.copy; ta.setAttribute("readonly", "");
      ta.style.position = "fixed"; ta.style.left = "-9999px";
      document.body.appendChild(ta); ta.select();
      try { document.execCommand("copy"); done(); } catch (e) { b.textContent = "请手动复制"; }
      document.body.removeChild(ta);
    };
    if (navigator.clipboard && window.isSecureContext) {
      navigator.clipboard.writeText(b.dataset.copy).then(done).catch(fallback);
    } else fallback();
  });

  /* ---------------- 进度条式高亮当前锚点 ---------------- */
  const idxLinks = $$("#p-index a");
  if (idxLinks.length) {
    const map = new Map(idxLinks.map((a) => [a.getAttribute("href").slice(1), a]));
    const obs = new IntersectionObserver((es) => {
      es.forEach((e) => {
        if (!e.isIntersecting) return;
        idxLinks.forEach((a) => a.removeAttribute("aria-current"));
        const a = map.get(e.target.id);
        if (a) a.setAttribute("aria-current", "true");
      });
    }, { rootMargin: "-20% 0px -70% 0px" });
    $$(".project").forEach((p) => obs.observe(p));
  }
})();
