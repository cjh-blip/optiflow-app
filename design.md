# design.md · 光枢（OptiFlow）视觉设计规范

> 本文是光枢两个壳（网页壳 `standalone/ui.html`、原生窗口壳 `standalone/app_tk.py`）的唯一视觉真相源。
> 任何界面改动必须从本文取 token，禁止现场编造颜色、字号、间距。
> 原则：先改本文，再改代码；先做基准页，再逐模块扩展。

## 0. 产品上下文

- 目标用户：照明设计师、课程验收老师、cjh 本人（开发自用）。
- 核心任务：填两张 DXF → 解析核对 → 生成 DIALux 输入 → 抽数出报告。
- 使用场景：桌面端为主。交付形态是 Windows 原生窗口（tkinter，双击即开）；网页壳是开发态工具。
- 设备范围：桌面 1024px+ 窗口；网页壳适配窄窗至 640px，不做移动端专门优化。
- 品牌气质：专业、克制、简洁、可信。视觉服务于"核对"这一核心动作，一切装饰不得干扰数据阅读。

## 1. 颜色

**一套数值，两个命名空间。** 2026-10-28 起两个壳统一到蓝灰企业风
（网页壳旧暖纸色 `#fdfaf6/#8a6f45` 已废弃，改版时替换为下表）。

| Token | 值 | CSS 变量（ui.html） | tkinter 常量（app_tk.py） | 用途 |
|---|---|---|---|---|
| primary | `#1d4ed8` | `--accent` | `ACCENT` | 主按钮底、主按钮边、聚焦环 |
| text | `#0f172a` | `--fg` | `FG` | 正文、标题 |
| text-muted | `#666666` | `--fg-dim` | `MUTED` | 说明、标签、次级信息 |
| background | `#f7f8fa` | `--bg` | `BG` | 页面底 |
| surface | `#ffffff` | `--surface` | `SURFACE` | 卡片、输入框底 |
| border | `#d7d7d2` | `--line` | `BORDER` | 描边、分隔 |
| btn-secondary | `#e7ebf0` | `--bg-soft` | `BTN_SECONDARY` | 次级按钮底、代码块底 |
| ok | `#2f7a4f` | `--ok` | `OK` | 成功状态 |
| warn | `#b4552d` | `--warn` | `WARN` | 警告状态 |
| error | `#b4453a` | `--error` | `ERROR` | 错误状态、必填星号 |

规则：

- 只允许出现上表颜色及其透明变体（边框可用 `rgba(15,23,42,.14)` 表达 `#d7d7d2` 的轻量版）。
- 主按钮文字用 `#ffffff`，禁止在 primary 底上放其他色文字。
- 状态色只用在 hint 文字和状态点（dot），不用于大面积底色。

## 2. 字体

- family：`"Microsoft YaHei UI"`，回退 `"Segoe UI", system-ui`。不引入外部字体。
- 层级（网页壳）：
  - 页面标题 16px / weight 650
  - 区块标题 12.5px / weight 600
  - 正文 12px、说明 11.5px、脚注 11px
  - 数字大值 17px / tabular-nums（摘要格专用）
- 层级（tkinter 壳）：
  - `FONT_H` = YaHei UI 11 bold（页标题）
  - `FONT` = YaHei UI 10（正文、按钮、输入）
  - `FONT_S` = YaHei UI 9（标签、提示、脚注）

## 3. 间距

- Base unit：8px。允许步进：4 / 8 / 12 / 16 / 24 / 32。
- 卡片（block）内边距 12–13px；块间距 14px；行内元素间距 8px。
- 表单标签固定宽 66px，右对齐排列，输入框与标签垂直居中对齐。
- tkinter 壳同样按 8px 体系设 `padx/pady`，与网页壳的节奏保持一致。

## 4. 圆角与阴影

- 网页壳：按钮/输入框 8px，卡片 12px，序号章 5px，logo 10px。
- 阴影：**不用**。层次靠边框和底色差表达（现有实现即如此，保持）。
- tkinter 壳：**无圆角、无阴影**（平台硬限制）。层次用 `relief="flat"` + 底色差（`SURFACE` 卡片 vs `BG` 页面底）+ 1px `BORDER` 描边（`highlightthickness=1`）替代。

## 5. 组件规则

- 主按钮（primary）：`#1d4ed8` 底、白字，每个区块最多一个，引导核心动作。
- 次级按钮：`#e7ebf0` 底、`#0f172a` 字，flat，与主按钮同高同字号。
- 输入框：白底、`#d7d7d2` 边框、focus 时边框转 primary。
- 状态文案统一走 `hint`（右对齐小字）：ok 绿 / warn 棕 / error 红。
- 摘要格：标签 11px muted + 值 17px 加粗，单位 10.5px muted 紧随。
- 数字一律 `tabular-nums`（网页壳）或等宽表现，避免跳动。

## 6. 状态矩阵（八个状态在两壳中的呈现）

| 状态 | 网页壳 | tkinter 壳 |
|---|---|---|
| default | 次级按钮 `#e7ebf0` 底 | 同左 |
| hover | 背景加深一档（`#dde3ea` 量级，仅网页壳） | 无 hover，保持不动 |
| focus | 输入框边框转 primary，按钮加 2px primary 描边 | 输入框 focus 高亮色设 primary |
| disabled | `opacity:.5` + 禁点击 | `state="disabled"`（系统灰） |
| loading | 主按钮 disabled + hint 显示「处理中…」 | 同左 |
| empty | 区域隐藏 + hint 提示下一步操作 | 同左 |
| error | hint 红字 + 卡片边框不变 | hint 红字（`ERROR`） |
| success | hint 绿字 + 摘要格数字 | hint 绿字（`OK`） |

## 7. 屏幕适配（DPI 与响应式）

- 网页壳：内容列 `max-width:940px` 居中；窄于 640px 时 `.grid` 三列退两列。
- tkinter 壳为固定尺寸桌面窗口，不做响应式。
- **tkinter 壳 DPI（2026-10-28 补）**：入口在创建任何 `tk.Tk()` **之前**调
  `ctypes.windll.shcore.SetProcessDpiAwareness(1)`（Win 8.1+ 的 Per-Monitor DPI 感知）；
  调用失败（旧系统缺 shcore 等）回退 `ctypes.windll.user32.SetProcessDPIAware()`，
  再失败静默降级（仍能开窗，只是高分屏上发虚）。不设感知＝Windows 对窗口做位图拉伸，
  高分屏文字发虚，这是测评「显示模糊」的根因。

## 8. 动效

- duration 150ms，easing `ease-out`，只用于 hover/disabled 的过渡反馈。
- 现有实现无动效，属允许状态；**不为动效新增依赖或重写布局**。
- 禁用：彩虹渐变、玻璃拟态、阴影堆叠、骨架屏动画、进场动画。

## 9. 禁止事项

- 禁止新增表外颜色、字号、圆角值。
- 禁止两壳互抄实现却用不同值（改色必须同改 CSS 变量与 tkinter 常量）。
- 禁止为"高级感"引入图标库、插画、渐变。
- 禁止一次生成全部页面：先改基准页（首页三步卡片区），再逐模块推进。
- 禁止在 tkinter 里强行模拟圆角/阴影（会引入平台样式不一致）。

## 10. 验收打分维度（每次界面改动后自评 1–10）

1. 场景匹配：界面是否服务于「填图 → 解析 → 核对 → 产出」主路径。
2. 信息层级：摘要数字 > 区块标题 > 操作按钮 > 说明文字，一眼可读。
3. 视觉统一：两壳颜色、字号、间距与本文一致，无游离值。
4. 交互反馈：每次点击/等待都有 hint 或按钮状态变化。
5. 可访问性：正文 12px+、状态不只靠颜色表达（hint 文字与颜色同现）、键盘可完成全流程。
