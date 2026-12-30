# 对话戏的动态线稿与双采

[模型配置](../profiles/h3-sv3-motion.json) · [ComfyUI API 模板](h3-sv3-motion.api.json) · [绑定与回检](../tools/h3_motion.py) · [整段预检](../tools/h3_sequence.py)

适用于已有 24 fps 动作预演和连续母带的镜头。每个真实切点单独生成一条。成片只截取入选原条的连续帧，在母带的同一位置铺回声音。可按场次复用通过审片的光色参考。

## 输入分工

| 输入 | 拍摄约定 | 常见问题 |
| --- | --- | --- |
| Picture 1 | 单人镜放同场彩色造型，双人镜放左侧角色设定 | 过于完整的静态构图可能压过新机位 |
| Picture 2 | 单人镜放独立表情或衣着参考，双人镜放右侧角色及光色参考 | 两张同构图的连续原画容易让动作停在原地 |
| Video 1 | 仅一条同长的无字动态线稿，保留视线、重心、透视和运镜 | 画外人物若要入镜，预演里也要为其留出空间 |
| 音轨 | 48 kHz 双声道 16 位 PCM，接入音频引导 | 音轨覆盖前后余量，剪辑时以母带绝对位置取声 |

此模板使用 ComfyUI 原生 H3 与本机 KJNodes 节点。它的 AddGuide 仅接原声。首遍 1024×576，4 步，随后用原生 3D 潜空间放大到 1536×864，二采两步，三点噪声序列为 0.28、0.13、0。现成的四步加速 LoRA 以 1.0 加载，无训练步骤。模型文件名和已核验的两项散列列在配置中。部署前需自行准备相同节点和权重。

## 离线绑定与校验

本页的模板只适合两张全局参考图、一个视频、一条原声引导，定时原画和导演台续接分别参见[多镜工具和实测步骤](h3-dialogue.md)。在工具仓根目录运行，使用 Python 3.11 或更高版本。模板中的文件名仅为示例。第一行把模板中的可变项导成一份新规格，替换其中的文件名、提示词、种子、帧数和输出前缀后可再次构建。带 `--assets` 时还需能调用 ffprobe。工具只写新文件，不连接服务。

```powershell
python tools/h3_motion.py verify workflows/h3-sv3-motion.api.json --output T001.json
python tools/h3_motion.py build T001.json --assets ../shot/input --output T001.api.json
python tools/h3_motion.py verify T001.api.json --assets ../shot/input
python tools/h3_sequence.py ../shot
```

最后一行针对完整工程。它读取 `production/sequence.json`、逐镜计划图、输入散列、原声母带、已完成台账和原条。单镜规格不能代替整段清单。API 模板是提交给 ComfyUI 的节点字典。界面图另行保管。

## 对话戏的机位

先画空间平面图，标出站坐、视线、人物轴和观众需要看见的东西。确定这次切镜是为了看物件、听者的反应，还是两个人的关系。模板默认 FIX，动态线稿里的机身坐标、瞄准点和水平视角也要保持恒定。起身或前探时预先留出表演空间。

只有当运动能交代新信息时才单独设计运镜，写下开始动作、落幅和停住后的表演。验收时在成片里跟踪同一根车内扶手或窗框，再看演员有没有真的动起来。窗外景物视差和人脸大小都不能单独用来证明摄影机在动。

参见 [JAniCA 分镜讲座](https://janica.jp/course/storyboard/storyboard090628.html)、[SIGGRAPH Asia 预演课程第 15 页](https://history.siggraph.org/wp-content/uploads/2025/08/2012-SA_Courses_Wong_Previsualization-Assisting-Filmmakers.pdf#page=15) 和 [H3 提示词指南](https://github.com/Comfy-Org/docs/blob/main/tutorials/video/minimax/minimax-h3-prompt-guide.mdx)。

## 时间与复核

- 成片时长为 d 帧，取最短的 n = 5 + 17k 覆盖 d。前余量取 ⌊(n−d)/2⌋，后余量补齐。单镜的模型总长最多 362 帧，实际可用长度受资源限制。若预演已登记余量，以工程里的取帧表为准。
- 成片入点是绝对帧 a 时，音频引导从 (a−前余量) × 2000 个立体声采样帧处开始，长 n × 2000。剪辑只保留从前余量开始的 d 帧。试验中字幕与原声都使用同一条时间轴。
- 比较两种引导时固定模型、余量、音轨、种子和二采参数。用镜头前后各约 18% 中检测到的人脸框高度中位数判断景别变化，连同画面一起看。身体前倾也能改变框高。
- 逐镜回看眼色、发饰、侧脸、手和说话者。跨镜对照视线与动作起止。多人动作、遮挡和低头可能令检测器误报。记录候选和淘汰原因，切换整条素材时重新校验输入、执行图与原条。
- 导演已确认的片段优先从独立关键帧处无损拼接，校验视频包及完整解码。如果没有独立切点，保留原文件另作剪辑决策。

资料可查 [V3 模型卡](https://huggingface.co/DataifyResearch/Minimax-h3_Singularity_V3)、[ComfyUI 原生 H3](https://github.com/Comfy-Org/docs/blob/main/tutorials/video/minimax/minimax-h3-native.mdx) 和 [3D 放大权重](https://huggingface.co/Comfy-Org/MiniMax-H3/blob/main/latent_upscale_models/minimax_h3_latent_upscaler_3d_v1_bf16.safetensors)。
