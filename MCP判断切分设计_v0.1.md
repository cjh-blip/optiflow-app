# 光枢 MCP 判断切分设计 v0.1

> 2026-10-28 · Windows 侧（Hanako）· 状态：**设计稿，判断逻辑零改动**
> 起因：cjh「有些判断用脚本不太可靠」→ 先盘点判断、再定哪些切成 MCP 工具。
> 本文现状数字均为 2026-10-28 实测，不引旧记录。

## 勘误与时效（2026-10-28 晚 · 洁癖收尾）

初稿当天平台侧与壳侧继续在动，本稿引用的现状数字已有两轮变化。**现役数字已就地改对，历史值只留本节，正文不再保留过期说法。** 设计判断本身（四类根因、三层切法、判定记录形状、红线）一处未改，仍然成立。

| 项 | 初稿（10-28 白天） | 现役（10-28 晚复核） | 处置 |
|---|---|---|---|
| MCP 工具数 | 17（7 手写 + 10 动作） | **32（7 手写 + 25 动作）** | 正文改现役值 |
| 平台动作 `COMMANDS` | 10 | **13**（新增 `plan.route_intent` / `plan.select_luminaire` / `furniture.from_ir`） | 正文改现役值 |
| 缺口 G1 壳侧动作缺席 | 缺席 | **已关闭**：`mcp.py` 已 import `app_commands` / `app_real`（带回退），实测壳侧 4 + 真机 6 全在列 | 缺口表改「已关闭」 |
| 缺口 G2 json 参数无 type | 空 schema | **已关闭**：`type_map` 已含 `"json": ["object", "array", "string"]`，并补发默认值与枚举 | 缺口表改「已关闭」 |
| 缺口 G3 只有 text、无 outputSchema | 未支持 | **仍开**：`PROTOCOL_VERSION` 还是 `2024-11-05` | 保持待办 |
| 本稿提交状态 | 「没有提交」 | **已入库** `9b9f5de`（`feat/webview2-shell` 分支，尚未进 main） | 第九节已更正 |

另：初稿的规模数字当天全部变了（`report.py` 612→680 行、`parser/dxf.py` 30.7 KB→47.6 KB、`core.py` 720→928 行），已一并更新为实测值。**规模数字只作判断密度参考，不作验收依据**，下次接手请重新量。

---

## 一、先把结论说清楚

三件事，按重要性排：

1. **光枢已经有 MCP server 了**，`standalone/optiflow_repo/src/optiflow/mcp.py`（19.4 KB / 431 行），stdio 传输，`initialize / ping / tools/list / tools/call` 全实现，实测 `--self-check` 出 **32 个工具**（7 个人写 + 25 个从动作注册表自动生成）。协议处理（`handle_message`）与传输（`serve_stdio`）分离，是干净的写法。
2. **缺口不在「有没有」，在「露出来的是不是真判断」**。现在 MCP 露出来的是**动作**（跑一遍，给结果），不是**判断**（为什么这么判）。而 cjh 说的不可靠，全部发生在判断层，不在动作层。
3. **壳侧真机动作已经接进来了**。初稿当时还没有（`main()` 只 `build_default_service()`，`dialux.*` 一个都调不到）；当晚已经补上：`mcp.py` 会尝试 import `app_commands` / `app_real`，缺平台时降级不炸，实测壳侧 4 个 + 真机 6 个全在工具表里。这一条从「缺口」变成了「已关闭」，小标题留在下文当时间线读。

所以这份文档的重点不是「怎么加 MCP」，是「**怎么让判断开口说话**」。MCP 只是那层让判断能被单独问、单独测、单独信的接口。

---

## 二、现状实测

### 2.1 MCP 层（实测）

```
$env:PYTHONPATH="standalone\optiflow_repo\src"
python -m optiflow.mcp --self-check     # 32 行输出（2026-10-28 晚复核）
```

32 个工具分四类：

| 类别 | 数量 | 来源 | 内容 |
|---|---|---|---|
| 手写平台工具 | 7 | `TOOLS` 常量 | `optiflow_capabilities` / `_pipelines` / `_plan_lighting` / `_submit` / `_job_status` / `_job_result` / `_job_cancel` |
| 平台动作（自动生成） | 13 | `for _cid, _cmd in sorted(_REGISTRY.items())` | `furniture.from_ir` / `ir.validate` / `plan.light_backcalc` / `plan.route_intent` / `plan.select_luminaire` / `plan.summary` / `report.assemble` / `report.assemble_from_pdf` / `report.metrics` / `report.render_docx` / `service.capabilities` / `service.import_dxf` / `service.import_dxf_b64` |
| 壳侧动作（自动生成） | 10 | `app_commands` 4 + `app_real` 6，由 `mcp.py` import 触发登记 | `dialux.parse` / `dialux.overlay` / `dialux.inputs` / `dialux.one_shot` / `dialux.real.import_stf` / `dialux.real.place_luminaires` / `dialux.real.place_furniture` / `dialux.real.send_luminaire` / `dialux.real.ugr` / `dialux.real.export_report` |
| 灯具动作（自动生成） | 2 | 同注册表 | `lamp.pick` / `lamp.send` |

自动生成这段是全仓最值得夸的设计：动作表（`commands.py` 的 `COMMANDS`）已经是声明，MCP 工具列表从它生成而不是手抄第二份，两份不会漂。**这条路要保留并沿着走**。壳侧那 10 个也是同一份声明的延伸，零手写。

### 2.2 缺口表（10-28 晚复核：两条已关闭）

| # | 缺口 | 状态与证据 | 后果 |
|---|---|---|---|
| G1 | ~~真机动作缺席~~ | ✅ **已关闭**：`mcp.py` 已 import `app_commands` / `app_real`（带 try 降级），实测 `dialux.*` 10 条全在工具表 | 已解除：AI 能调到解析、核对图、真机六步 |
| G2 | ~~`json` 类型无 schema 映射~~ | ✅ **已关闭**：`type_map` 含 `"json": ["object", "array", "string"]`，并补发默认值与枚举 | 已解除：带 json 参数的动作不再是空盒子 |
| G3 | **返回值只有 text** | ⏳ 仍开：`_text_result` 把整个 payload `json.dumps` 成一段字符串，`PROTOCOL_VERSION` 仍是 `2024-11-05` | AI 拿到的是「读一段 JSON 文本」而不是结构化字段；`outputSchema` / `structuredContent`（MCP 2025-06-18 起）没用上 |

G1 / G2 两条属于小改，当晚就做完了。G3 不急，它影响的是消费体验不是正确性。

### 2.3 判断逻辑的分布（这才是重点）

判断不在一个地方，散在**六个平面**：

| 平面 | 位置 | 规模（10-28 晚实测） | 判断密度 |
|---|---|---|---|
| P1 解析 | `parser/dxf.py` | 47.6 KB / 1011 行 | 高：单位、闭合、墙环、面积门槛、长宽比 |
| P2 IR 校验 | `validator/__init__.py` | 326 行 / 8 条规则 | 全判断 |
| P3 摘要口径 | `plan_summary.py` | 361 行 | 高：主房、家具双口径、净高 |
| P4 结果抽取 | `adapters/dialux/report.py` | 680 行 | 极高：正则 + 表格还原 + 面板识别 |
| P5 选型反推 | `light_selection.py` + `lamp_library.py` | 86 + 60 行 | 中 |
| P6 判据合规 | `criteria/*.json` + 壳侧判据表 | 2 份 JSON | 全判断，**且是唯一已经做对的** |
| P7 流程有效性 | `core.py` + `service.py` | 928 行 + 18 KB | 分散但致命（缺陷 4 出在这） |
| P8 交互 | `app_tk.py` | 70.8 KB / 1400 行 | 参数校验、数据来源判断 |

---

## 三、判断清单

每条记：**位置 · 判什么 · 当前怎么判 · 可靠性风险 · 有没有实证翻车**。
风险分三档：🔴 已翻车或无护栏 ｜ 🟡 有护栏但脆 ｜ 🟢 设计已稳。

### P1 解析判断（`parser/dxf.py`）

| ID | 判断点 | 当前判法 | 风险 | 实证 |
|---|---|---|---|---|
| J01 | 图纸单位 | `header_insunits_to_units` 读 DXF header 的 INSUNITS，再 `convert_to_meters` | 🔴 | 缺陷 5 修记录原话「header 单位撒谎」；图纸头写 m、实际画的是 mm 时，全链尺寸静默错 1000 倍 |
| J02 | 房间是否闭合 | 顶点间距 ≤ `CLOSE_TOLERANCE_METERS`（默认值写在常量里） | 🟡 | 容差是全局一个数，弧形墙、多段线断点各需不同容差 |
| J03 | 墙环拓扑 | `WALL_RING_LAYER` 图层 + WALLRING 墙环后处理拼环 | 🔴 | 圆墙修复那次：ARC 拓扑 + 硬阈值两个根因；实测 53→16 顶点、93.63→97.665 m² |
| J04 | 算不算房间 | 面积 ≥ `MIN_AREA_M2` | 🟡 | 单一门槛，没有「这个候选被排除是因为太小」的记录 |
| J05 | 算不算家具空间 | 面积 ≥ `FURNITURE_AREA_M2` | 🟡 | 同上 |
| J06 | 线灯还是点灯 | 长宽比 ≥ `LINEAR_ASPECT_MIN` + `classify_rect_luminaire` | 🟡 | 临界值附近的矩形靠一个比值决定，改一种灯型就要动常量 |
| J07 | 灯具提取范围 | `extract_luminaires` 按图层/块名 | 🟡 | 图块命名一变就漏，且不报漏了多少 |

### P2 IR 校验判断（`validator/__init__.py`，8 条规则）

规则 1 多边形最小点数与闭合 ｜ 2 面积区间 ｜ 3 灯具在房间内 ｜ 4 挂载高度溢出 ｜ 5 灯具目录匹配为假 ｜ 6 灯具参数与 xlsx 一致（实现在 xlsx 模块）｜ 7 挂载高度未回填 ｜ 8 kind 与 dims 自洽。

| ID | 判断点 | 风险 | 实证 / 备注 |
|---|---|---|---|
| J08 | 规则 1-5、8 | 🟢 | 每条独立函数、返回 `Violation` 对象、有 HALT/WARNING 分级，是全仓判断写得最规范的一处 |
| J09 | 规则 7 挂载高度未回填 | 🟢 | 2026-09-05 evo 真机验证暴露的洞，补得干净：z=0 视为未赋值，与规则 4 的分工写明 |
| J10 | 规则 6 xlsx 匹配 | 🟡 | 未匹配 → `catalog_match=False` + WARNING，不 HALT。这个取舍合理，但「为什么没匹配上」没留理由 |

### P3 摘要口径判断（`plan_summary.py`）

| ID | 判断点 | 当前判法 | 风险 | 备注 |
|---|---|---|---|---|
| J11 | 选哪个房间当主房 | `_main_room`：只看第一层，先挑有灯位的 space，没有则取顶点最多 | 🟡 | 口径与壳侧 `core.room_of` 一字不改地保持一致（这一点做得对），但两层楼、多房间并排的图纸会静默挑错 |
| J12 | 家具双口径 | `_furniture_block`：候选 / 采用 / 排除，`EXCLUDED_LINEARC` 柜架单列 | 🟢 | 排除项带 id 与名字清单，可审计。**这是「判断留痕」的正确示范** |
| J13 | 净高 | `_ceiling_h`：灯位 z 优先，z=0 视为未赋值 | 🟢 | 与 J09 同一口径 |
| J14 | 房间形状 | `shape_of` + `_bbox` | 🟡 | 空多边形回 [0,0]，无告警 |

### P4 结果抽取判断（`adapters/dialux/report.py`）

| ID | 判断点 | 当前判法 | 风险 | 实证 |
|---|---|---|---|---|
| J15 | UGR 取值 | `_ugr_points` 只认报表里的眩光面板，无面板返回 None | 🔴 | 缺陷 3：摘要版两页无 UGR 面板、完整版也无（要先放观察点），摘要表里那行「眩光评估 12.1」按设计不认 |
| J16 | 色温 CCT | `_metrics_extra`：`_first(r"色温\s*\n\s*(\d{4})\s*K", ds)`，**只取第一个匹配** | 🔴 | 缺陷 2：2700K×16 + 4000K×12 只报 2700K，混色温被静默吞掉 |
| J17 | 灯具列表 | `_panel_rows` + `_luminaires_from_panel`，折行续行按列拼回 | 🟡 | 表格还原靠 x 坐标聚类，换一版报表版式就失配 |
| J18 | 逐灯坐标 | `_fixture_positions`（29 页版特有） | 🟡 | 有版本依赖，2 页版直接没有 |
| J19 | 工作面高度 | `_workplane` | 🟡 | 无该页时记 missing，尚可 |
| J20 | 缺项记账 | `missing` 列表 | 🟢 | **这是好设计**：抽不到的项进 missing 而非编数。问题是它只记「缺了什么」，不记「为什么缺」 |

### P5 选型反推（`light_selection.py` / `lamp_library.py`）

| ID | 判断点 | 风险 | 备注 |
|---|---|---|---|
| J21 | 反推选灯区间 | 🟢 | `backcalc` 返回里已经带 `state` + `evidence`，参数非法抛带人话的 ValueError。**已经符合本设计的形状** |
| J22 | SKU 查库 | 🟢 | 未命中返回 None，不猜 |

### P6 判据合规（`criteria/*.json`）

| ID | 判断点 | 风险 | 备注 |
|---|---|---|---|
| J23 | 数值是否达标 | 🟢 | 数值与判据分离，不选标准时全列「—（标准未规定）」。10-27 真机已验证成立 |
| J24 | 取值纪律 | 🟢 | `usage_rules` 四条：只取 `status=verified` 的行；每个数值可追到 标准号 + 表号 + 页码；项目采用值与国标最低值分开表述；未取证项不得进入合规结论 |
| J25 | 项目加严 | 🟢 | `project_overrides` 明确标 `origin: 项目自定义` 与 `status: custom`，与国标值分开 |

**P6 是全仓判断质量的标杆**：它有「未取证项不得进入结论」这一条。翻译成人话就是「不确定就说不确定，别硬给」。MCP 化不用改它，用它当范本去改别人。

### P7 流程与有效性判断（`core.py` / `service.py`）

| ID | 判断点 | 当前判法 | 风险 | 实证 |
|---|---|---|---|---|
| J26 | 这次解析成没成 | 原判据 `if not out_json.exists()`，只问文件在不在 | 🔴→🟢 | 缺陷 4，静默假成功。10-28 已修：清旧件 + 判退出码 |
| J27 | 输入路径合不合法 | 现加了三道：后缀必须 `.json`、dxf 不能空、路径转 Path | 🟢 | 缺陷 6/7 一角，已修 |
| J28 | 解释器能不能用 | `_probe_python` + `_probe_reason`，返回「可用/不可用原因」 | 🟢 | 失败写 `_PY_ERROR` 不抛栈。**这是「原因分级」的正确样本** |
| J29 | 解析器仓库在哪 | `_resolve_repo` 三级回退：环境变量 → 包内 parser/ → 可执行文件同级 | 🟢 | 回退路径明确，缺件报人话 |
| J30 | 工作目录能不能写 | `_writable_base` 探测 | 🟢 | 沙箱写域限制下长出来的，够稳 |
| J31 | 真机取消清场 | `cancel_active`：先杀进程树，再清 DIALux 遗留文件对话框 | 🟡 | 取消后 DIALux 内是半成品，已如实提示，但「清到哪一步算干净」无判据 |

### P8 交互判断（`app_tk.py`）

| ID | 判断点 | 风险 | 实证 |
|---|---|---|---|
| J32 | 参数校验与呈现 | 🟡 | 缺陷 7：队伍里两种写法并存（人话 vs 裸 traceback） |
| J33 | 指标页该吃 PDF 还是 json | 🔴→🟢 | 缺陷 1，已修（抽数落盘 package.json） |

**清单合计 33 条判断点**。按当前状态：🔴 无护栏 4 条（J01 J03 J15 J16）、🟡 有护栏但脆 13 条、🟢 已稳 16 条。另有 2 条翻过车、10-28 已修（J26 静默假成功、J33 指标页吃错格式），状态已计入 🟢。

---

## 四、判断为什么会不可靠：四类根因

把 6 条翻车摆一起看，根因只有四种，跟「用不用脚本」无关。

### 根因一 · 输入隐式

判断靠「现场有什么」而不是「我被明确告知了什么」。

- J26 翻车现场：函数不检查「这次跑成没成」，只检查 `out.json` 在不在。目录里躺着一份上一轮的旧件，就被当成本次成果。**判断的输入是整个文件系统现状，而不是一次调用的返回值。**
- J01 同族：单位靠 header 自述，header 撒谎就全链错，没有任何一处交叉验算（比如用房间尺度常识反查）。

**判据**：一个判断的所有输入都应当能在调用签名里看见。看不见的输入就是不可靠的入口。

### 根因二 · 输出压平

判断过程被丢弃，只留结论。

- J15 翻车现场：UGR 返回 `null`。这个 `null` 同时对应三种现实：报表没有眩光面板、有面板但格式没认出来、摘要版本来就没有。调用方只能猜。
- J20 已经做对一半：抽不到的项进 `missing` 列表而不是编数字。但它只记「缺了什么」，不记「为什么缺」。

**判据**：一个判断的输出要么带得走理由，要么这个判断不可审计。

### 根因三 · 知识硬编码

阈值、列名、面板名散在 `if` 和正则里，换个报表版本、换种灯型就静默失配。

- J16 翻车现场：`_first(r"色温\s*\n\s*(\d{4})\s*K", ...)` 只抓第一个匹配。一行代码，把「混色温」这个真实场景判成了「单色温」。
- J17 同族：表格还原靠 x 坐标聚类，报表版式一换就散。

**判据**：知识应当是可配的声明，代码只负责执行声明。判据表（P6）就是这么做的，所以它没翻过车。

### 根因四 · 适用条件未声明

什么情况下这个判断成立，代码里一个字没写。

- J15 再举一次：在摘要版 PDF 上跑抽取，UGR 必错。但这个事实只存在于工程师脑子里，接口没有一处告诉调用方「你给的是摘要版，这四项拿不到」。
- J18：`_fixture_positions` 是 29 页版特有的。2 页版调用它，得不到任何提示。

**判据**：判断的适用范围是判断的一部分，不是注释。

---

## 五、MCP 切分设计

### 5.1 一句话思路

把判断从「流程里的一步」改成「可以被单独问的一件事」。
MCP 在这里的作用是把 schema 从建议变成强制：**tool 必须有输入 schema，必须有输出 schema，必须有 description**。四类根因恰好被这三样东西逐个顶住：输入显式（schema）、输出带理由（outputSchema）、适用条件显式（description）。

### 5.2 三层切法

#### 第一层 · 诊断类（新增，核心）

不产出结果，只回答「怎么判的」。三个工具：

| 工具 | 覆盖判断 | 回答什么问题 |
|---|---|---|
| `optiflow.diagnose.parse` | J01-J07（7 条解析判断） | 房间为什么没识别出来？单位是凭什么定的？墙环拼了几个环、漏了什么？哪些候选被面积门槛排除、排除了多少？ |
| `optiflow.diagnose.ir` | J08-J10（8 条校验） | 这条违规判的是 HALT 还是 WARNING，依据是什么？规则 6 为什么没匹配上？ |
| `optiflow.diagnose.report` | J15-J20（6 条抽取） | 这六项指标各自抽到哪一页哪一行？没抽到的原因是「报表没有」还是「格式不认」？ |

**红线（最重要的一条）**：diagnose 只能**记录**既有判断，不许**重新判**一遍。判断的真相源仍然在 `parser.dxf` / `validator` / `report.py` 里。诊断层是探针，不是第二套逻辑。一旦它偷偷自己判，两份逻辑必然漂，这个设计就废了。

实现上就是把既有判断函数里的中间量采出来：解析器本来就知道自己丢了几个候选、用了哪个容差，只是没人问过它。

#### 第二层 · 判据类（加固，几乎零成本）

| 工具 | 覆盖 | 说明 |
|---|---|---|
| `optiflow.criteria.check` | J23-J25 | 给一批数值 + 场景名 → 逐项返回 达标 / 未达标 / 未取证，每项带标准号、表号、页码、是国标值还是项目加严值 |

这块已经是全仓最好的判断，MCP 化只是给它一个签名。它的 `usage_rules` 四条应当被抄到所有其他判断的 description 里，尤其是「未取证项不得进入合规结论」。

#### 第三层 · 固化动作（已有，两条缺口已关闭，一条仍开）

现有 32 个工具全部保留。初稿列的三处补救，当晚状态：

1. ✅ **壳侧动作已接进 MCP**（G1）：`mcp.py` 已加一次 `import app_commands / app_real`（带 try，缺平台时不炸），实测壳侧 4 个 + 真机 6 个全在列，零手写。实际落地比初稿预计的 9 个多一个（新增 `dialux.real.send_luminaire`）。
2. ✅ **json 类型映射已补**（G2）：`type_map` 加 `"json": ["object", "array", "string"]`，顺带补发了默认值与枚举。
3. ⏳ **输出结构化（G3）仍开**：MCP 2025-06-18 起有 `outputSchema` + `structuredContent`，当前仍是 text。可以先只把 diagnose 三件做结构化，其余保持 text。

### 5.3 明确不做 MCP 的

| 不做 | 理由 |
|---|---|
| 真机 UIA 驱动动作（`dialux.real.*` 里的执行部分） | UIA 是有状态、单线程、独占前台的。MCP 客户端可能并发调用，两个调用同时抓 DIALux 就会互相点错。驱动链的入口必须唯一，继续走壳 |
| 大文件二进制（DXF 正文 base64） | `service.import_dxf_b64` 已经在，但大图纸走 MCP 会把消息撑爆。诊断类一律收路径，不收正文 |
| exe 打包链 | MCP 是开发侧与 Agent 侧设施，不进交付件。判据：`dist/` 内容一行不改 |
| 判据的数值本身 | 判据在 `criteria/*.json` 里，是数据不是工具。MCP 暴露的是「查」与「判」，不是「改」 |

### 5.4 依赖与并行

diagnose 三件互不依赖，可以并行施工。但三个共用同一份**判定记录**形状（见 6.1），那个必须先定死，否则三件各写各的，拼不回一张图。

---

## 六、契约设计

### 6.1 判定记录（三个 diagnose 共用的原子形状）

这是整份文档最关键的一段。所有判断点都记成同一形状：

```json
{
  "id": "units",
  "question": "图纸单位是按什么定的",
  "input": {"header_insunits": 4, "measured_extent_m": 11.9},
  "verdict": "m",
  "basis": "header INSUNITS=4（毫米），但房间长边 11900 单位，按 mm 换算后 11.9 m 落在会议室常见尺度内，与 header 一致",
  "confidence": "likely",
  "cross_check": "房间短边换算后 8.78 m，长宽比 1.36，合理",
  "rejected": [
    {"value": "m", "reason": "若按 m 解释，房间长边 11900 单位 = 11.9 km，会议室不可能这个尺度"},
    {"value": "inch", "reason": "header 写的是 4（毫米），没有任何证据指向英寸"}
  ],
  "source": "parser/dxf.py:convert_to_meters"
}
```

四个字段承担四类根因：

| 字段 | 顶住哪类根因 |
|---|---|
| `input` | 输入隐式（根因一）：输入全在这，不用去翻现场 |
| `basis` + `confidence` | 输出压平（根因二）：不确定就说不确定，三档 `certain` / `likely` / `guess` |
| `rejected` | 输出压平 + 知识硬编码（根因二、三）：排除了什么、为什么排除，全留 |
| `source` | 适用条件未声明（根因四）：这条判断的出处精确到函数，读代码的人找得到 |

`confidence` 三档要慎用 `guess`：真不确定就标 `guess`，别为了好看全标 `certain`。判据表那条「未取证项不得进入合规结论」，同一套精神。

### 6.2 样例：`optiflow.diagnose.parse`

```json
{
  "name": "optiflow.diagnose.parse",
  "description": "跑一遍图纸解析，但返回的不是结果而是【怎么判的】：每个判断点的输入、判定、依据、置信、以及被排除的候选与原因。用于回答『为什么这个房间没识别出来』。不产 IR、不写文件、不改任何状态。",
  "inputSchema": {
    "type": "object",
    "properties": {
      "dxf": {"type": "string", "description": "房间布局图路径（.dxf）"},
      "dxf_lum": {"type": "string", "description": "灯具图路径（可选）"},
      "units": {"type": "string", "enum": ["auto", "m", "mm"],
                "description": "auto=按 header 判并记录依据；显式给值则跳过 header 信任，依据里写明是调用方指定的"},
      "tolerance_mm": {"type": "number",
                       "description": "闭合容差（毫米），默认取解析器常量。改动会影响房间闭合判定，输出里会记实际用了多少"},
      "min_area_m2": {"type": "number", "description": "房间面积门槛，默认取解析器常量"}
    },
    "required": ["dxf"]
  },
  "outputSchema": {
    "type": "object",
    "properties": {
      "decisions": {
        "type": "array",
        "description": "逐判断点的判定记录，见 6.1 形状",
        "items": {"type": "object"}
      },
      "candidates": {
        "type": "object",
        "description": "被排除的候选与原因（房间、家具空间、灯具各一桶）",
        "properties": {
          "rooms_rejected": {"type": "array", "items": {"type": "object"}},
          "furniture_rejected": {"type": "array", "items": {"type": "object"}},
          "luminaires_unclassified": {"type": "array", "items": {"type": "object"}}
        }
      },
      "warnings": {"type": "array", "items": {"type": "string"},
                   "description": "适用条件类的提醒，例如『这份图纸有 3 条弧线段未参与墙环拼接』"}
    },
    "required": ["decisions"]
  }
}
```

注意 `warnings` 那一桶：**根因四（适用条件未声明）就是靠这个顶的**。UGR 那个坑的等价物在这里是「这份报表是摘要版，UGR/Ra/CCT/工作台四项拿不到」，应当由 `diagnose.report` 在 warnings 里直说。

### 6.3 与既有架构的关系

不用新造东西，三处已有底子可以直接用：

1. **动作注册表生成 MCP 工具**这条路已经跑通，diagnose 三件按同样办法登记进 `COMMANDS`，MCP 侧零手写。
2. **`evidence` 字段已有实践**：`plan.light_backcalc` 的返回是 `{total_flux_lm, power_budget_w, per_lamp{...}, params_used, state, evidence}`；`plan.route_intent`（`command_router.py`）也已经在返回 `{command, params, confidence}`。这不是从零发明，是把这个形状推广到全部判断点。
3. **判据表的四条 `usage_rules`** 是判断质量的现成范本，diagnose 的 description 直接引它。

---

## 七、施工分期

| 阶段 | 内容 | 改动面 | 验收判据 | 状态 |
|---|---|---|---|---|
| **P0** | 补 G1（壳侧动作进 MCP）+ G2（json 类型映射） | `mcp.py` 一处；`commands.py` 零改 | `--self-check` 行数涨、`dialux.parse` 在列、json 参数有 type | ✅ **已完成**（10-28 晚复核：17 → **32 行**，超额完成） |
| **P1** | 定死 6.1 判定记录形状，写进 `逻辑链合同_v0.1.md` 或新增一节 | 文档 | 三件 diagnose 的 schema 都引用同一形状 | ⏳ 未做（10-28 晚复核：全仓无 `判定记录` / `diagnose` 痕迹） |
| **P2** | `diagnose.parse`（覆盖 J01-J07，最先做） | 新增 `src/optiflow/diagnose/parse.py` + 登记 | 拿示例图纸跑，能答出「3 个候选为什么被面积门槛排除」；对圆墙图纸能答出「弧线段拼了 4 段、丢了 0 段」 | ⏳ 未开工 |
| **P3** | `diagnose.report`（覆盖 J15-J20，治 UGR/CCT 两处翻车） | 新增 `diagnose/report.py` | 对同一份 PDF：摘要版返回 warnings 明说四项不可得；完整版返回 CCT 是单值还是混色温，混色温列出全部取值 | ⏳ 未开工 |
| **P4** | `diagnose.ir`（覆盖 J08-J10，最轻） | 新增 `diagnose/ir.py` | 逐条违规带 `basis` 与 `source` | ⏳ 未开工 |
| **P5** | `optiflow.criteria.check` | 复用 `criteria/*.json` | 未取证项返回 `unverified` 而不是「未达标」 | ⏳ 未开工 |
| **P6** | （可选，观察用）structuredContent + 协议版本升到 `2025-06-18` | `mcp.py` | 老客户端仍能用 text 结果 | ⏳ 待定（G3 同条） |

P0 已由平台侧做掉，剩下的地基是 **P1（定死判定记录形状）**：它半小时、零代码，且三个 diagnose 都要引它，不做这步后面三件各写各的就拼不回去。

---

## 八、红线

1. **diagnose 不许成为第二套判断逻辑。** 它只能采集既有判断的中间量。任何一次「顺手在这里也判一下」都是往坑里走。
2. **判定记录里 `basis` 是给人读的，不是机器契约。** 机器契约是 `id` / `verdict` / `confidence` 三个枚举化字段。不要让下游去 `re` 解析 `basis` 的中文。
3. **`confidence` 不许普涨。** 全标 `certain` 等于没有这个字段。判据表「未取证项不得进入结论」同源。
4. **MCP 工具数要控。** 26 个以后每加一个都在吃客户端上下文。再加之前先问「这个能不能并进已有工具的 parameters 枚举」。
5. **不碰 `dist/`。** diagnose 全部是开发侧，交付件一行不改。
6. **真机驱动的入口唯一。** UIA 那条链继续只走壳，MCP 只允许读它的结果。

---

## 九、这份文档没做的事

- **判断逻辑零改动**（初稿至今成立）。P0 那两件 MCP 侧改动由平台侧做掉，不是本稿动的手。
- **本稿已入库**：提交 `9b9f5de`「docs(mcp): MCP判断切分设计 v0.1 入库」（370 行，`feat/webview2-shell` 分支，尚未进 main）。初稿写的「没有提交」作废。
- **P0-3 / 诊断三件未开工**：`diagnose.*` 在任何代码与文档里都不存在，判定记录形状也还没落到 `逻辑链合同_v0.1.md`。
- 没有实测真机链（DIALux 里 cjh 那个项目还没另存，驱动会撞保存弹窗）。
- J 表里有 8 条判断（J08 的 7 条规则细则、J21 的 CU/MF 取值）只看了签名与注释，没逐行核逻辑。真要动手改那几条之前应当单独读一遍。
- **v0.2 待纳入**：新增的 `plan.route_intent` / `plan.select_luminaire` / `furniture.from_ir` / `lamp.pick` / `lamp.send` 五条动作自带判断点，本稿 33 条清单尚未覆盖，待下次盘点补。
- 没评估「判断整体换 AI」这条路。理由：现在 16 条 🟢 证明规则判断做得对，问题集中在留痕与适用条件，换引擎治不了这个。
