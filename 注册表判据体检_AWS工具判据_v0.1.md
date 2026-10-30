# 光枢注册表 · AWS MCP 工具判据体检 v0.1

> 2026-10-30 · Windows 侧 · **只读审计，没改一行代码**
> 判据来源：卡片《工具注册表这东西，AWS 说参数别超过八个》（AWS ML Blog 2026-07-09 + Anthropic《Writing tools for agents》+ AWS Prescriptive Guidance for MCP Strategies）
> 审计对象：`src/optiflow/commands.py` 的 `COMMANDS`（10 条）＋ `src/optiflow/mcp.py` 的手写 `TOOLS`（7 条）
> 全部数字为 2026-10-30 本机实测，脚本留在 `build/_audit_toolshed*.py`（build/ 已 gitignore），可原样重跑。

> ### ⚠ 勘误与进展（当天晚些，落 P0 时发现本地副本落后远端 28 个提交）
>
> 本 v0.1 正文审的是本地那份**落后版**：注册表 10 条、MCP 17 工具。`git fetch` 后
> `origin/main` 已在 `a81b50b`，注册表 **13 条**、MCP **20 工具**、tools/list **8,355 字符**。
> 三个数字因此作废，其余结构结论不变：
>
> | 正文说法 | 实测真值（origin/main a81b50b） |
> |---|---|
> | 注册表动作最多 6 个参数，八个的门槛空转 | **错**。`plan.select_luminaire` 有 **10 个**参数（10-28/29 新入表），已过线 |
> | 10 个 `json` 参数在 schema 里没有 `type` | **已修**（Mac `b877b44` 映射成 `object`），本轮再收成 `object/array/string` |
> | `default` 声明了却发不出去（0/2） | 确认成立，且现在是 **0/3**（新增 `limit=5` 也没发出去）；**本轮已修** |
> | 报错两个硬伤 | 确认成立；**本轮已修**，见第六节 |
>
> 这本身是一条教训：审计数字必须对着 `origin/main` 取，本地 HEAD 落后不等于代码没变。

---

## 一、结论先说

四条判据，光枢过了两条，另两条卡的正是最疼的地方。

| 判据 | 光枢 | 一句话 |
|---|---|---|
| ①撑爆与认错 | 🟡 撑爆在返回侧，不在定义侧 | 工具表 6,453 字符不算爆；一次 `ir.validate` 就 14,292 字符 |
| ②返回只给决策要的 | ❌ | 四条里唯一实质不合格，也是收益最大的一处 |
| ③参数≤8 / 枚举 / 默认 | 🟡 形式全过，实质漏三项 | 注册表最多 6 个参数；唯一超标的是手写层那一个（13 个） |
| ④报错教下一步 | 🟡 一半比 AWS 举的例子还好，两个硬伤 | 硬伤把一个可自纠的错误变成协议级故障 |

**最反直觉的一条**：「八个参数」这条判据在光枢身上抓到的不是注册表，是**两个边缘**。v0.1 审的旧版里注册表全是 6 个以内、这条判据空转；对到最新 main 才发现新入表的 `plan.select_luminaire` 有 10 个、手写层 `optiflow_plan_lighting` 有 13 个。中间那 11 条依然干净——也就是说注册表这套声明写法的**密度是够低的**，过线的是最近两次「一口气把参数全摊开」的加法。这恰好印证了 10-28 那份设计稿里「自动生成那段是全仓最值得夸的设计」：不是自动生成本身干净，是**声明式写法逼着人把参数一个个想清楚**。

---

## 二、实测底账

### 2.1 工具定义（撑爆的入口侧）

```
MCP 工具总数        17（7 手写 + 10 注册表生成）
tools/list 体积      6,453 字符 / 8,357 字节
平均每工具           377 字符
最大单件             optiflow_plan_lighting  928 字符（13 个参数）
```

6.4 KB ≈ 2,000 token 上下。这个体量**不构成撑爆**。光枢在「工具数 × 定义宽度」这一侧是干净的，不用动。

### 2.2 参数分布

| 层 | 工具 | 参数数 | 必填 |
|---|---|---|---|
| 手写 | `optiflow_plan_lighting` | **13** | 3 |
| 手写 | 其余 6 个 | 0~2 | 0~2 |
| 注册表 | `plan.light_backcalc` / `report.assemble_from_pdf` | 6 | 2 / 1 |
| 注册表 | `report.assemble` | 5 | 1 |
| 注册表 | `plan.summary` | 4 | 2 |
| 注册表 | `report.render_docx` / `service.import_dxf` / `service.import_dxf_b64` | 3 | 2 / 1 / 2 |
| 注册表 | `report.metrics` | 2 | 1 |
| 注册表 | `ir.validate` | 1 | 1 |
| 注册表 | `service.capabilities` | 0 | 0 |

注册表 10 条全部 ≤8。判据在注册表侧满分。

### 2.3 真实返回体积

| 调用 | 实测 | 其中 | 决策真需要多少 |
|---|---|---|---|
| `ir.validate`（`mvp3_ir.json`） | **14,292 字符** | violations 段 14,250，113 条 | `count` + `halt` 两条 |
| `service.capabilities` | 5,765 字符 | commands 段 **5,204** | 这 5,204 刚在 tools/list 里发过一遍 |
| `plan.summary`（`sample_room.dxf`） | 2,601 字符 | furniture 801 / checks 416，**19 个顶层键** | 摘要四数 + 七项检查的通过项 |
| `report.assemble` | 整份七块 Markdown | 无切片参数 | 通常只要其中一两块 |

对照一下：**一次 `ir.validate` 的返回（14,292）是整个工具表（6,453）的 2.2 倍。** 模型调三次就吃掉三张工具表的上下文，而这三次里真正参与决策的信息不到 1%。

### 2.4 报错实测

给 `report.assemble` 一个不存在的 json 路径：

```
客户端收到：
{"jsonrpc":"2.0","id":7,"error":{"code":-32603,
 "message":"FileNotFoundError: [Errno 2] No such file or directory: 'C:\\\\nope\\\\x.json'"}}
```

给一个存在但内容不是 JSON 的 `.pdf`：

```
动作 package 参数类型不对（期望 json，拿到 'xxx.pdf'）
```

---

## 三、逐条判据

### 判据 ③ 参数：形式过关，实质漏三处

**漏一：`default` 声明了但发不出去。**
注册表 `Param` 有 `default` 字段，全表只有 2 处填了值（`report.assemble` / `report.assemble_from_pdf` 的 `project_name`）。但 `mcp.py: _json_schema()` 只搬 `type`、`description`、`required` 三样，**default 和 enum 一个字都不带**。机检结果：

```
注册表里声明了默认值的参数: 2
MCP schema 里实际携带 default 的参数: 0
```

AWS 那条「常用值设成默认，让模型只说变的那部分」，光枢在声明层做了，在出口层全丢了。这是最典型的「形式合格、实质失效」。

顺带一提，那 2 个默认值本身也不该存在：`project_name="会议室照明设计"` 是**业务常量**写进了平台层。平台不认识「会议室」这件事，换个项目这个默认值就是错的噪声。平台层的默认值应该只有一类——物理/规格常数（比如 `work_plane=0.75`、`cu=0.6`、`mf=0.8`），业务默认让壳或判据表给。

**漏二：10 个参数在 schema 里是空盒子。**
`Param.type` 支持 `json`，`_json_schema` 的 `type_map` 没有 `json`，结果是 `{"description": "..."}` 连 `type` 都没有：

```
ir.validate                · ir
report.assemble             · package / criteria / price
report.assemble_from_pdf    · criteria / price / images
report.metrics              · package / criteria
service.import_dxf_b64      · config
```

10 个。模型看到的是「这个参数叫什么、干什么用，但不知道往里塞什么形状」。这正是卡片里说的 **confusion**：认得名字，填不对值。设计稿 G2 已经记了这一条，本次实测复现并数清了规模。

**漏三：可枚举的没枚举。**
`DEFAULT_PIPELINES` 是闭集（目前 1 个：`lighting_plan`），`get_pipeline` 找不到时已经会回「没有名为 X 的流水线；可用: [...]」——**判断逻辑都写好了，就是没接到 schema 上**。`optiflow_submit` 的 `pipeline` 至今是自由字符串，描述写「见 optiflow_pipelines」，等于让模型多调一个工具才知道能填什么。

**还有一处比超八个更毒：同义二选一参数。**
`report.assemble_from_pdf` 的 `criteria`（对象或路径）和 `criteria_path`（路径），help 里写「二选一」。参数个数合规（6 个），但两个名字指向同一个东西，模型没有依据判断该用哪个，只能猜或者两个都填。**数量合规掩盖了歧义**——这比参数多更该改，因为它教的错是错的。

**还有一处比参数多更该动的：`plan.summary` 的 `config` 标了必填，实现是可选。**

```python
def summarize_plan(dxf, dxf_lum=None, config=None, ceil_h=None)   # 库层：config 可省
Param("config", "path", help="解析配置 JSON 绝对路径")            # 注册表：必填
```

库说可以不给自己会兜底，注册表却逼调用方先造一份配置。这是判据的反面：本该有默认的地方设成了必填，把调用方推去做无谓的准备工作。

### 判据 ② 返回瘦身：唯一实质不合格的一条

三处，按收益排：

**一、`ir.validate` 该默认只说结论。**
现在无条件回全量 113 条 violations。改成默认 `{count, halt, sample: 前 3 条}`，`detail=true` 才给全量。以 AWS/Anthropic 的口径，这一处单独就能把常见调用的返回砍到 5% 以下。而且逻辑上更对：**模型看到 113 条违规，第一反应是逐条读，而不是去看 `halt` 有没内容**。默认给结论，是按决策顺序排的。

**二、`service.capabilities` 在 MCP 场景里是纯重复。**
它回吐的 5,204 字符就是刚在 tools/list 里发过的那张表。MCP 客户端已经把工具表塞进上下文了，再调一次等于同一份东西计两次费。处置：MCP 场景下这个动作只回 `adapters`（能力声明里的 limits 是有信息量的），`commands` 段去掉；或者整个动作在 MCP 侧不暴露。注意 HTTP / CLI 侧它仍有意义（那里没有 tools/list），所以**不是删动作，是分层暴露**。

**三、`report.assemble` 缺切片。**
`{markdown, chars}` 意味着要一块「价格」得吃下七块全文。加一个 `sections` 参数（枚举：选型列表 / 照明效果 / 渲染 / 国标 / 价格 / 节能 / 结论），默认回 `state: {blocks: 7, chars: 2845}` + 一个「全文在 markdown 里，要哪块给 sections」的指引。这是卡片里「按需详情」那一招的直接落点，也顺手解掉了 `report.render_docx` 必须整份 markdown 才能转的问题。

`plan.summary` 的 19 个顶层键暂不建议动：2.6 KB 不算大，而且它是这一组动作里信息密度最高的一个，切碎了反而要多调几次。

### 判据 ① 撑爆与认错

**撑爆**：定义侧不爆（6.4 KB），爆在返回侧（2.2 倍于工具表）和重复（capabilities）。处置全在判据② 里，不重复。

**认错**：同一张工具表里两套命名。

```
点号一组（注册表生成）：plan.summary / plan.light_backcalc / report.assemble / ...
下划线一组（手写）：    optiflow_plan_lighting / optiflow_submit / optiflow_job_result / ...
```

两套命名本身还能靠前缀区分。真会让模型挑错的是**语义重叠**：

| 想干的事 | 可选的工具 | 模型怎么分辨 |
|---|---|---|
| 出布灯方案 | `optiflow_plan_lighting` | 要宽、深、单灯光通量，出 STF |
| 出布灯方案 | `plan.summary` | 要 DXF 路径，出摘要，不出灯 |
| 算要几盏灯、多少流明 | `plan.light_backcalc` | 要面积 + 目标照度 |

三个都跟「房间 + 灯」有关，靠读完整描述才能分清谁是谁。这已经不是命名问题，是**动作切分问题**：`optiflow_plan_lighting` 干的事是「自然语言 → TaskSpec → 跑流水线」，`plan.summary` 干的是「图纸 → 摘要」。前者是入口翻译，后者是分析。它们分属两层却在同一张表、同一个命名空间里，模型当然会认错。

处置建议（不急着做）：给手写层换个能表明层级的名字，或者干脆让 `optiflow_plan_lighting` 通过 `register()` 也进注册表、统一命名，把「翻译」这层留在壳里。**这条路要动到 MCP 的对外名字，属于破坏性变更，得跟 Mac 侧对过再动。**

### 判据 ④ 报错：一半是模范，两个硬伤

**做得好的部分，比 AWS 举的例子还细。** `commands.call()` 三处报错都自带下一步：

```
没有这个动作：report.assembel；可用：ir.validate、plan.light_backcalc、plan.summary、...
动作 report.assemble 不认识参数：pkg；它认：criteria、generated_on、package、price、project_name
动作 report.assemble 缺必填参数：package（结果包：绝对路径或已解析的对象）
```

第三句尤其好：不但说缺谁，还把那个参数的 help 原样贴出来。这一档不用改。

**硬伤一：把参数名当动作名说。**

```python
raise CommandError(f"动作 {param.name} 参数类型不对（期望 {param.type}，拿到 {value!r}）")
#                        ^^^^^^^^^^ 这里是参数名，位置是动作名
```

实际输出 `动作 package 参数类型不对（期望 json，拿到 'xxx.pdf'）`。这句正是 v0.4 真机首验时踩到的那条（10-27 记录里的缺陷①）。模型拿到的信息是「有个叫 package 的动作」，而正确的信息是「`report.assemble` 的 `package` 参数，你想给 PDF 但它只吃 json / json 路径」。**判据④ 的原话是「报错要教会下一步」，这句连上一步（是哪个动作）都丢掉了。**

**硬伤二（更严重）：出错的路径把工具错误变成了协议错误。**

`json` 类参数给一个不存在的路径 → `_read_json` 抛 `FileNotFoundError` → `_coerce` 只捕 `TypeError/ValueError`，放过 → 一路穿过 `handle_message` 的 `except (KeyError, ValueError, RuntimeError)`，也放过 → 落进 `serve_stdio` 的最外层兜底，变成 **JSON-RPC `-32603 internal error`**。

按 MCP 的约定，工具自己能处理的错误应该走 `result` + `isError: true`，让模型看见内容并自行改正；`-32603` 是协议层故障的信号，很多客户端会把它当「工具崩了」直接放弃重试。**光枢把一个「路径写错了」变成了一次「服务器故障」。** 实测复现见 2.4。

这一条和硬伤一加起来，恰好是卡片里那句话的反面：`-32603` 就是那种「只能瞎猜或者放弃」的报错。

好消息：这两个行为**没有任何测试钉住**（全仓 grep `参数类型不对` / `不认识参数` 零命中，唯一的 FileNotFoundError 断言在 `test_api.py:542`，测的是壳的页面文件）。改起来不欠债。

---

## 四、处置清单（按收益排）

| 优先级 | 改什么 | 在哪 | 动静 | 收益 |
|---|---|---|---|---|
| **P0** | `FileNotFoundError` 收进 `_coerce`，转成带路径的 `CommandError`；顺手改掉「动作 + 参数名」的错话 | `commands.py: _coerce` + `_read_json` | 约 10 行，无测试抵触 | 判据④ 两个硬伤一次清 |
| **P0** | `_json_schema` 搬 `default` 与 `enum`；给 `json` 类型补 `type`（`["object","string"]`） | `mcp.py: _json_schema` | 约 15 行 | 判据③ 三处漏点一次清 |
| **P1** | `ir.validate` 加 `detail` / `limit`，默认只回 count + halt + 3 条样本 | `commands.py` + `returns` 声明 | 约 20 行 + 测试 | 单次调用从 14 KB 降到 ~0.5 KB |
| **P1** | `service.capabilities` 在 MCP 侧去掉 commands 段（HTTP/CLI 保留） | `mcp.py` | 约 5 行 | 去掉一次 5.2 KB 的重复 |
| **P2** | `report.assemble` 加 `sections` 枚举参数 | `commands.py` + `report_assembler` | 中 | 按需详情，顺带解掉 docx 必须整份转 |
| **P2** | `pipeline` 参数补 `enum`（接 `DEFAULT_PIPELINES`） | `commands.py` / `mcp.py` | 小 | 判断逻辑已有，只差接线 |
| **P2** | `plan.summary` 的 `config` 改可选（与实现对齐） | `commands.py` | 1 行 | 少一步无谓准备 |
| **P2** | `project_name` 默认值从平台层移到壳/判据表 | `commands.py` | 小 | 业务常量不进平台 |
| **P3** | 合并 `criteria` / `criteria_path` 成一个参数 | `commands.py` + 契约文档 | 中，**破坏性** | 消掉同义歧义 |
| **P3** | 手写层 `optiflow_*` 与注册表点号命名统一 | `mcp.py` + 壳 | 中，**破坏性** | 消掉认错面 |

P0 两项合计不到 30 行，不碰任何对外名字和返回形状，可以先单独落一个 `fix/toolshed-*` 分支。

---

## 五、这套判据没覆盖到的地方（我保留意见的部分）

1. **「八个」是经验值，不是物理门槛。** 光枢注册表最多 6 个参数，不代表它切得好，只代表砍得动。反过来 `optiflow_plan_lighting` 13 个里有 4 个是反射率（`ceiling/wall/floor_reflectance`），完全可以收成一个 `reflectance: {ceiling, wall, floor}` 对象——参数数从 13 降到 10，语义不变。**判据给的是信号，不是改法。**

2. **光枢真正的上下文成本在返回侧，不在定义侧。** 四条判据里关于参数的占了三条，但光枢身上的比例正好反过来：定义侧 6.4 KB 干净，返回侧单次就能 14 KB。**照判据的字面意思做，会把力气花在已经合格的地方。**

3. **判据没提「同义参数」和「必填标错」这两类。** 我这轮抓到的两处（`criteria`/`criteria_path` 二选一、`config` 该可选却必填）参数个数都合规，但危害比多一个参数大——一个教模型猜，一个推模型做无用功。

4. **`service.capabilities` 这种「回吐工具表」的动作在 HTTP/CLI 里是对的，在 MCP 里是重复。** 同一张动作表，不同前端该有不同视图。判据只谈单个工具，不谈「同一份信息在一条会话里出现几次」，这是它的盲区，而光枢正好踩在盲区里。

---

## 附：复跑方式

```powershell
cd D:\dev\OptiFlow
$env:PYTHONPATH="src"
D:\dev\anaconda3\python.exe build\_audit_toolshed.py    # 参数分布 / tools-list 体积 / default 与 type 机检
D:\dev\anaconda3\python.exe build\_audit_toolshed2.py   # capabilities 回吐体积
D:\dev\anaconda3\python.exe build\_audit_toolshed3.py   # plan.summary 与 ir.validate 真实返回体积
D:\dev\anaconda3\python.exe build\_audit_toolshed4.py   # 报错形态（会在第 4 段挂，那是 FileNotFoundError 穿透，正是结论本身）
```

审计时仓库状态：分支 `fix/report-package-json`，`git status` 干净，未新增未跟踪文件（脚本落在 gitignore 的 `build/`）。

---

## 六、落改记录（2026-10-30 晚，P0 两项）

分支 `fix/toolshed-param-and-schema`，基点 `origin/main` `a81b50b`。对外名字与返回形状零改动。

| 改什么 | 位置 | 改动 |
|---|---|---|
| 读文件失败不再是裸 `OSError` | `commands.py: _read_json` | `FileNotFoundError` → `找不到文件 X`；其余 `OSError` → `读不了 X（系统原话）`；均转 `CommandError`（`ValueError` 系，HTTP 层照旧映射 400） |
| 报错带全「动作 + 参数 + 该填什么」 | `commands.py: _coerce` | 签名加 `command_id`；`动作 {param.name} 参数类型不对` → `动作 report.assemble 的 package 参数：期望 json，拿到 'x.pdf'；它可以给已解析的对象，也可以给一份 JSON 文件的绝对路径` |
| `default` / `enum` 真发得出去 | `commands.py: Param` ＋ `mcp.py: _json_schema` | `Param` 新增 `enum` 字段（只进 MCP schema，**不进 `spec()`**，保住 HTTP/CLI 对外形状）；schema 带上 `default` 与 `enum` |
| `json` 类型不再被写窄 | `mcp.py: _json_schema` | `"json": "object"` → `["object", "array", "string"]`（`images` 真能吃列表，所有 `json` 参数真能吃路径字符串） |
| 任一 handler 抛 `OSError` 不升级成协议故障 | `mcp.py: handle_message` | `except (ValueError, RuntimeError)` → 加 `OSError`（`path` 类参数指向不存在的文件时，异常从 handler 里抛，不在这里接住就是 `-32603`） |

### 验证

- 新增 7 条断言，把两个行为钉住：缺文件必须是 `CommandError` 且含动作/参数/路径/填法；`path` 参数缺文件走 MCP 必须是 `isError:true` 的工具结果、**不是** `-32603`；`default` 必须落到 schema（`limit=5`、`project_name`）；`enum` 进 schema；`spec()` 键集不变；`json` 类型含 `string` 与 `array`。
- 全量：**488 passed / 7 skipped**（1:09）；`ruff check` 三文件全绿。
- 机检：MCP schema 携带 `default` 的参数 **0 → 3**；`json` 参数无 type **0 个**（上轮已由 `b877b44` 补齐，本轮只是把形状写对）。

### 没做的（cjh 明确先放）

- `report.assemble_from_pdf` 的 `criteria` / `criteria_path` 同义二选一 → **P1**，已记 dev-state，本轮不碰。
- 判据② 的三处返回瘦身、`pipeline` 的 enum 接线、`plan.summary` 的 `config` 必填、`project_name` 业务默认值、手写层命名统一 → 原列 P1/P2/P3，未动。

---

## 变更记录

- 2026-10-30：首版。四条判据逐条过完；P0 两项已定，未改代码。
- 2026-10-30 晚：勘误（正文数字为 10 动作的落后版，对到 `origin/main` 后注册表 13 条、MCP 20 工具、`plan.select_luminaire` 10 参数过线）；P0 两项落地并补测试，全量 488 passed / 7 skipped。
