# AGENTS.md

## 当前主体

- 当前 profile：`codex`
- 当前版本：`1.3.0`
- 生成时间：`2026-12-02T16:24:47+08:00`

## 必读顺序

1. 当前目录是 PPT Skill 工作区壳层，不是 Skill 根目录，也不是具体 PPT 项目目录。
2. Skill 主体在 `.skill/`，执行任何 Skill 任务前必须先读 `.skill/SKILL.md`。
3. 维护、安装、打包、跨平台检查或主体切换任务，必须再读 `.skill/docs/维护说明.md`。
4. 具体 PPT 项目必须放在 `PPT输出/<中文项目名>/`，输入资料放在 `输入资料/`。

## 动画快捷入口

- 用户输入 `/动画`、`/加动画`（可附PPT路径、页码和要求），直接按 [.skill/SKILL.md](.skill/SKILL.md) 的“入口分流”和 PPT动画轻量规范执行，不启动阶段0–4。
- 未给文件先自动定位，无法唯一确定才问；原位保存，任何文字和元素不变。Codex与WorkBuddy共用自带的 Bash + Python 标准库，不依赖宿主专属插件或 MCP。

## Canva 快捷入口

- 用户输入 `/canva`、`/可画`，按 [.skill/SKILL.md](.skill/SKILL.md) 和 Canva辅助编辑任务规范执行阶段外辅助编辑。Codex、WorkBuddy 统一走国际版 Canva MCP，不回退插件或浏览器控制；实际编辑前检查工具、OAuth及设计编辑权限。

## 根目录约束

根目录只保留当前入口文件、`README.md`、发布用 `.gitignore`、`输入资料/`、`PPT输出/` 和 `.skill/`。Codex 形态使用 `AGENTS.md`；WorkBuddy 形态使用 `CODEBUDDY.md`。两者不得并存。

## 常用命令

```bash
python3 .skill/scripts/pptctl.py inspect-installation
python3 .skill/scripts/pptctl.py install-profile --target codex
python3 .skill/scripts/pptctl.py install-profile --target workbuddy
```
