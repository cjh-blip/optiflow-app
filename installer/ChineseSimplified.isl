; 光枢 · 图纸导入 —— Inno Setup 简体中文消息覆盖
;
; 用法：在 guangshu.iss 的 [Languages] 里串在 Default.isl 后面：
;   MessagesFile: "compiler:Default.isl,ChineseSimplified.isl"
; 基础消息全部来自 Default.isl，本文件只覆盖这里列出的条目；
; 没列到的自动回退英文，不会导致编译失败。
;
; 注意：消息 ID 必须是当前 Inno 版本认识的（不认识只会 warning 并被忽略）。
; 已核：InstallingDesc 不存在，正确名是 InstallingLabel；CopyrightFont* /
; TitleFont* 在 Inno 6 已废弃，写了会被忽略。

[LangOptions]
LanguageName=简体中文
LanguageID=$0804
LanguageCodePage=0
DialogFontName=Microsoft YaHei UI
DialogFontSize=9
WelcomeFontName=Microsoft YaHei UI
WelcomeFontSize=23

[Messages]
; ── 按钮（cjh 指定必须中文）
ButtonBack=< 上一步(&B)
ButtonNext=下一步(&N) >
ButtonInstall=安装(&I)
ButtonFinish=完成(&F)
ButtonCancel=取消
ButtonYes=是(&Y)
ButtonNo=否(&N)
ButtonOK=确定
ButtonBrowse=浏览(&B)...
ButtonNewFolder=新建文件夹(&M)

; ── 窗口标题
SetupAppTitle=安装程序
SetupWindowTitle=安装 - [name]
UninstallAppTitle=卸载
UninstallAppFullTitle=卸载 %1

; ── 欢迎页
WelcomeLabel1=欢迎使用 [name] 安装向导
WelcomeLabel2=这将把 [name/ver] 安装到你的电脑。%n%n建议在继续之前关闭其他正在运行的程序。

; ── 选择目录页
SelectDirLabel3=安装程序将把 [name] 安装到以下文件夹。
SelectDirBrowseLabel=点击「下一步」继续。如果要选择其他文件夹，请点击「浏览」。

; ── 就绪页
ReadyLabel1=安装程序已准备好在你的电脑上安装 [name]。
ReadyLabel2a=点击「安装」开始安装，或点击「上一步」检查、修改设置。
ReadyLabel2b=点击「安装」开始安装。

; ── 安装过程
PreparingDesc=安装程序正在准备安装 [name]，请稍候。
InstallingLabel=安装程序正在安装 [name]，请稍候。
StatusExtractFiles=正在解压文件...
StatusCreateIcons=正在创建快捷方式...
StatusCreateRegistryEntries=正在写入注册表项...
StatusSavingUninstall=正在保存卸载信息...
StatusRunProgram=正在收尾...
StatusRollback=正在回滚更改...

; ── 完成页
FinishedHeadingLabel=[name] 安装完成
FinishedLabel=安装程序已完成 [name] 的安装。%n%n现在可以点击「完成」退出安装程序。
ClickFinish=点击「完成」退出安装程序。

; ── 退出确认与卸载
ExitSetupTitle=退出安装
ExitSetupMessage=安装尚未完成。现在退出，[name] 不会被安装。%n%n确定要退出吗？
ConfirmUninstall=确定要完全移除 [name] 及其所有组件吗？
UninstalledAll=[name] 已成功从你的电脑中移除。
