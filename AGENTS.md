# AGENTS.md · 光枢（OptiFlow Plan Import）

> 下次会话恢复上下文的入口，不是第二份 README。**只写「不看到就会犯错」的东西。**

## 这是什么

把**照明平面图纸**变成**可核对的 DIALux 输入**再变成**报告**的一条链，做成软件。
两个壳、一份核心：Hana App（自用/开发）+ 独立版（交付，不依赖 Hana/Node）。
初衷是模仿 **Mrite**（模板驱动出文档）+ **BetterGI**（识别 → 动作）。

## 怎么跑

```bash
# 独立版 · 图形界面（会自己开浏览器）
python standalone/app.py

# 独立版 · 命令行一条龙（交付主路径）
python standalone/app.py --cli --dxf <布局图.dxf> --dxf-lum <灯具图.dxf> [--pdf <报告.pdf>] --out <目录>

# 小检验（三个，缺样本会显式 SKIP 并非 0 退出）
node tests/parse_test.mjs && node tests/outputs_test.mjs && node tests/report_test.mjs
```

Hana App 侧：`node <hana-vibecoding>/scripts/check_app.mjs optiflow-plan-import`；改完**必须重装**才生效
（`extension_manager install kind=app source={type:"local", path:...}` → 用户在界面确认）。

## 技术栈与依赖

- 核心 **Python 3.11**（本机 `D:\dev\anaconda3\python.exe`）+ `ezdxf`（解析器要）+ `PyMuPDF`/`pypdf`（读报告）
- Hana App 外壳：Node（官方 v2 App 脚手架，`manifestVersion: 2`）
- **解析器仓库**是外部依赖：`D:\dev\dialux-compiler`（可用环境变量 `GUANGSHU_REPO` 覆盖）
- 零第三方 Web 依赖：独立版界面走 Python 自带 `http.server`

## 目录与约定

| 位置 | 放什么 |
|---|---|
| `standalone/` | 独立版：`core.py`（**唯一一份核心逻辑**）、`app.py`（本地服务 + CLI）、`ui.html` |
| `optiflow-plan-import/` | Hana App（`manifest.json` / `index.js` / `ui/` / `tools/`） |
| `tests/` | 三个小检验（放仓库根，**不放 App 目录** —— 打包器不支持排除） |
| `*.md` | `逻辑链合同_v0.1.md`（五段契约）、`交付单_v0.1.md`（逐条验收）、`dev-state.md`（状态） |

**两份 `tools/` 同源**（App 一份、standalone 一份），改一处要同步另一处。

## 硬约束（拿真机崩溃换来的，别重犯）

1. **导入/创建类操作，只认"存盘后的对象计数"**（树里多节点 ≠ 对象真建了）
2. **层级/上下文切换必须读图确认**（单击树节点 ≠ 切换上下文）
3. **3D 视图只点工具栏/面板按钮**，不做对象选择、不拖拽
4. **改造/新建记录必须与能开版本同形**（逐字保留 + 纯追加，绝不重建整条记录）
5. **DIALux 计算是否成功，只认 `.rsl` 数据文件时间戳**（"点过按钮" ≠ "算过"）

**跑 DIALux 的顺序**（不按会静默失败）：房间版 STF 起手 → 家具走同名替换几何 → 灯位走阵列 →
**先点「删除结果」→ 再点「开始计算」▶** → 报表「显示完整报表」→ 打印 → Microsoft Print to PDF。

## 当前状态与下一步

- 逻辑链**闭合**：① 识别 ② 校验 ③ 生成输入 ④ DIALux（人工 SOP）⑤ 抽数出报告 —— ①~③⑤ 都在软件里
- **独立版实测通过**（CLI + HTTP API + 界面）；**Hana App 运行时仍未验**（重装后 RPC 断，需用户在界面重载）
- 下一步：**PyInstaller 打包 exe**（要把解析器一起收进去 → 真独立）；找一台无开发环境的机器验一次
- 未决：价格（等选型表）、UGR 的值（DIALux 算了但报告无标签）、DWG→DXF
