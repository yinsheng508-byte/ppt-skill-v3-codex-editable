# PPT Skill v3（简易版）

中文 AI PPT 主控 Skill：把资料、文章、教案或旧 PPT 做成**图片版 PPT**，再输出逐字稿（K12 课件同时出教案），最后整理成交付文件夹。另带 `/动画`（给现有 PPT 原位加动画）和 `/canva`（国际版 Canva 辅助编辑）两个快捷入口。

当前版本：1.3.0，更新内容见 [.skill/CHANGELOG.md](.skill/CHANGELOG.md)。

## 流程一览

```text
阶段0 资料整理 → 阶段1 规划确认 ✅ → 阶段2 图片版PPT（封面四选一 ✅、试样 ✅）→ 阶段3 逐字稿/教案 → 阶段4 整理交付
```

只有三处需要你点头：阶段1 规划、封面四选一、试样。图片版 PDF 出来后自己看，满意就直接说“做逐字稿”。

## 安装

1. 下载本仓库（右上角 Code → Download ZIP，或 `git clone`），解压到任意位置，例如桌面。
2. 用 Codex 打开这个文件夹（默认入口是 `AGENTS.md`）。用 WorkBuddy 的同学，在文件夹里运行一次：

   ```bash
   python3 .skill/scripts/pptctl.py install-profile --target workbuddy
   ```

3. 检查安装：

   ```bash
   python3 .skill/scripts/pptctl.py inspect-installation
   ```

需要 Python 3.10+。阶段4 把 PDF 转图片要用 `pdftoppm`（macOS：`brew install poppler`；Windows：安装 Poppler 并加入 PATH）。

## 配置生图 API

默认走 GRSAI 中转站（OpenAI 兼容接口）。把下面这段提示词复制给 AI，**填好两个空**再发送，AI 会帮你配好：

```text
请帮我配置 PPT Skill v3 的生图 API：
- API 地址（base_url）：____________
- API 密钥：____________
要求：
1. 把密钥写入本机密钥文件 ~/.codex/secrets/ppt-skill-v3/image_api_key（只放密钥一行，权限设为仅本人可读）；Windows 放在 %USERPROFILE%\.codex\secrets\ppt-skill-v3\image_api_key。
2. 如果 API 地址不是 https://eb.grsaiapi.com/，把它设为环境变量 PPT_IMAGE_API_BASE_URL；是这个地址就不用设。
3. 不要把密钥写进 Skill 文件夹、项目文件、日志或聊天回复里。
4. 配好后用一句话告诉我是否成功，不要回显密钥。
```

用 GRSAI 的同学：API 地址填 `https://eb.grsaiapi.com/`，密钥在 GRSAI 中转站（`https://k.grsai.com/`）后台获取。也可以直接设置环境变量 `PPT_IMAGE_API_KEY`。

## 怎么用

把资料放进 `输入资料/`，然后直接对 AI 说，例如：

- “把输入资料里的教案做成一套 PPT”
- “这份旧课件内容不变，优化一下视觉”
- “继续上次的 PPT 项目”
- `/动画 第3–8页`（给现有 PPT 加动画）

做好的项目都在 `PPT输出/<项目名>/` 里，阶段4的文件夹就是最终交付物。

## 目录说明

| 位置 | 内容 |
|---|---|
| `输入资料/` | 放你的原始资料 |
| `PPT输出/` | 每个 PPT 项目一个文件夹 |
| `.skill/` | Skill 本体（规范、模板、脚本），一般不用动 |
| `AGENTS.md` / `CODEBUDDY.md` | AI 入口文件，二选一 |

维护和打包说明见 [.skill/docs/维护说明.md](.skill/docs/维护说明.md)。
