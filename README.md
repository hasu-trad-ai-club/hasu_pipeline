# 莲之空传统AI部 · 制作工具链

这里维护跨作品共用的提示词、ComfyUI 配置和离线检查工具。

| 想做什么 | 从这里开始 |
| --- | --- |
| 24 fps 对话戏 | [对白、定时原画与导演台衔接](workflows/h3-dialogue.md) · [动作线稿与双采](workflows/h3-sv3-motion.md) · [模型配置](profiles/h3-sv3-motion.json) · [单镜绑定](tools/h3_motion.py) · [整段预检](tools/h3_sequence.py) |
| Dream Believers 原画（默认 Fes v2） | [操作手册](<tools/keyart_v1/README.md>) · [Fes 片段取帧](<tools/fes_part.py>) · [现场版配置](<profiles/gpt_image_fes_v2.json>) · [模板](<prompts/tasks/live_fes_v02.txt>) |
| GPT Image 请求锁 | [原画 CLI](<tools/keyart.py>) · [DSH 会话拦截器](<plugins/dsh-image-lock/README.md>)，旧双人版需显式选 v1 |
| B03 画风试片 | [H3 条件准备](<tools/h3_fes.py>) · [原速合成](<tools/finish_fes.py>) · [工作流约定](<workflows/README.md>)，不触发线上任务 |
| 其他原画 | [参考图顺序与提示词模板](<prompts/key-art.md>)（通用建议，不替换已锁定的五图） |
| 选择工作流 | [原生 H3 与 Director 的分工](<workflows/README.md>) · [H3 实测参数](<profiles/h3-guided.json>) |
| 查看设定 | [美术库](<https://github.com/hasu-trad-ai-club/hasu_art_library>)，作品需锁定具体提交 |
| 接手一镜 | [103 期工程](<https://github.com/hasu-trad-ai-club/event_record_anime_103>)，示例为 E00 连续镜头 T01 |

## 从空目录开始

需要 Git、Git LFS、Python 3.10+ 和三个公开仓的读取权限。以下命令在同一个父目录执行；先只克隆工程，暂不下载大图。

```bash
git lfs install
git clone git@github.com:hasu-trad-ai-club/hasu_pipeline.git
GIT_LFS_SKIP_SMUDGE=1 git clone git@github.com:hasu-trad-ai-club/hasu_art_library.git
GIT_LFS_SKIP_SMUDGE=1 git clone git@github.com:hasu-trad-ai-club/event_record_anime_103.git
git -C hasu_art_library lfs pull --include='styles/winter_v01/**'
python3 hasu_pipeline/tools/check_shot.py event_record_anime_103/episodes/E00/shots/T01
```

[检查工具](<tools/check_shot.py>) 用标准库离线核对镜头卡、API 图、选帧表和配置，不会下载模型、提交任务或写入媒体。通过检查不等于素材齐备或美术验收通过。先按作品的依赖锁选对两个仓库的版本，再开始复核。

## 提交约定

- 先审静帧，再审配音预演，最后做单镜补拍。分镜行、连续镜头、生成条分别编号。帧从 0 起，区间左闭右开，帧率用分数表示。
- 共享规则放本仓，角色与场景放美术库，展开后的提示词、逐镜图和剪辑决定放作品仓。改模板时同时说明适用镜型和验证过的镜头。
- 不提交本机配置、令牌、绝对路径、模型权重、音视频、含媒体的工作流包或运行日志。此仓只收文本，支持的后缀见 [提交白名单](<.gitignore>)。

## H3 对白工具许可

本次新增的 H3 对白脚本、工作流模板、配置和文档中的原创部分采用 [MITNC-1.0（MIT + No Claude）](LICENSE-MITNC.md)。范围包括 `tools/h3_{motion,sequence,keys,dialogue}.py`、`tools/test_h3_dialogue.py`、`profiles/h3-sv3-motion.json` 和 [对白手册](workflows/h3-dialogue.md)所列的本次新增模板。仓库既有代码、外部模型和插件保留原有权利。
## 许可

本仓原创代码、配置与提示词文本按 [MITNC-1.1](<LICENSE>)（MIT + No Capture License，SPDX：`LicenseRef-MITNC-1.1`）许可。这是 source-available 许可，不是 OSI 开源许可；完整条款及排除范围见 [LICENSE](<LICENSE>)。

第三方依赖、上游源码、模型与外部素材仍适用各自许可，不在本仓许可范围内。
