# 照护流水线

养老服务场景下，20 个开源工作台的选型、证据与本机实测。站点是静态页面，无框架、无构建。

线上：<https://wulinjun007.github.io/care-workbench-atlas/>

## 这份东西回答什么

一个具体任务：把一周照护记录变成家属可读的周报、带原文出处的风险清单、下周计划草案。要求每条风险能回到原始记录第几行，人不确认就不往下走，模型超时后产物还在且不重复执行。

围绕这个任务，做三件事：

1. 在 GitHub 上检索 46 个候选，按业务适配 40 / 本地与远程协同 30 / 运行追踪与恢复 20 / 维护与许可 10 排名，取前 20。
2. 每个项目核验「客户端在哪运行、推理在哪发生、智能体怎么交接、原始数据与产物存哪、怎么恢复」，给源码/文档/演示证据。
3. 在本机跑同一份脱敏样本：先单模型基线，再三阶段工作流（抽取→核验→人工门→改写），最后用真实 LangGraph 验证跨进程中断恢复。

## 目录

```
docs/                静态站点（GitHub Pages 发布目录，Pages 源设为 /docs）
  index.html          排名总表
  workbenches.html    20 个项目逐项图解
  demo.html           三路径演示（正常/超时/退回）
  trial.html          本机试跑记录
  dossier.html        需求深化、分层、七问、极限、风险、思维模型
  sources.html        政策原文、仓库 SHA、截图许可
  data_src/           评分数据源（Python，生成 assets/js/data.js）
  assets/             CSS / JS / 截图 / 视频 / 字幕

trial/                可复跑的试跑
  data/               合成样本（日志 27 条、用药 3 种、能力评估）
  scripts/
    run_baseline.py       单模型基线
    run_workflow.py       三阶段工作流（检查点/降级/人工门/幂等）
    lg_interrupt_demo.py  LangGraph 跨进程中断恢复
    check_deliverables.py P1–P7 验收器
  out/                运行产物与 state.json
  logs/               验收原始输出

research/
  primary/            8 份政策与标准原文的纯文本
  evidence/scan.tsv   46 个候选的星数、许可、语言、推送时间
  candidates.txt      候选清单
```

## 本地看

```bash
cd docs
python3 -m http.server 8971
# 打开 http://127.0.0.1:8971/
```

不要用 `file://` 直接打开，`fetch` 与模块加载会被浏览器拦。

## 复跑试跑

```bash
cd trial
# 1) 单模型基线（约 2 分钟）
python3 -I scripts/run_baseline.py
python3 -I scripts/check_deliverables.py out/baseline

# 2) 三阶段工作流（第一次会停在人工门，退出码 3）
python3 -I scripts/run_workflow.py --reset
python3 -I scripts/run_workflow.py --run
python3 -I scripts/run_workflow.py --approve --note "已电话核实"
python3 -I scripts/check_deliverables.py out/workflow

# 退回分支
python3 -I scripts/run_workflow.py --reject --note "漏了夜间起夜"

# 远程超时降级
python3 -I scripts/run_workflow.py --reset
python3 -I scripts/run_workflow.py --run --remote --auto

# 3) LangGraph 原语（需 Python 3.12）
uv venv .venv --python 3.12
uv pip install --python .venv/bin/python langgraph langgraph-checkpoint-sqlite
.venv/bin/python scripts/lg_interrupt_demo.py --start
.venv/bin/python scripts/lg_interrupt_demo.py --status
.venv/bin/python scripts/lg_interrupt_demo.py --resume reject
```

依赖：Ollama 与本机模型 `qwen2.5-coder:7b`、`qwen3:4b`。默认端点 `127.0.0.1:11434`。

## 实测结果（2026-12-13）

| 运行 | 耗时 | 结果 |
|---|---|---|
| 单模型基线 | 123.4 s / 951 tokens | P1、P6、P7 不过 |
| 三阶段工作流 | 69.8 + 15 + 16.6 s | P1–P7 全过 |
| 远程超时降级 | 64.0 s | 全过，`degraded: true` |
| 幂等重跑 | 0.08 s | 0 次模型调用 |
| LangGraph 中断恢复 | 3 个独立进程 | `prepare` 只执行一次 |

## 没有验证的

- Docker 守护进程不可用：Dify、n8n、Langflow、Flowise、Open WebUI、OpenCare、SilverPilot 未启动。
- 无远程 API Key：远程模型只验证了失败与降级路径，未验证输出质量。
- Dosezy 未装 APK；Home Care Agent 未接入 HA 实例。
- 所有临床判断未做医学验证，样本为合成数据。

## 许可

- 本站文字：CC BY 4.0
- 本站代码（`trial/` 与 `docs/assets/js`）：MIT
- 截图版权归各项目作者，来源与许可见 `docs/sources.html`
- 政策原文版权归原发布机构
