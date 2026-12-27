---
name: 4A-Manga-Lettering
description: 给已有图片、插画、漫画分镜添加漫画对白框、气泡、心声、旁白、拟声词、手绘效果字、情绪符号与表面贴合涂鸦/印花/纹身（decal）。用于漫画嵌字、横竖排中文排版、comic lettering、manga SFX、衣服印花与皮肤涂鸦纹身贴合，保留原图并生成透明叠层。适用于自动后期合成，不负责漫画全篇生成或翻译去字。
---

# 漫画嵌字

直接产出嵌字成图。由视觉 Agent 读图设计，附带的本地脚本按布局精确渲染。无需编辑器或网络服务。

## 设计

- 打开用户底图，辨认说话者、脸、手势、动作方向、分格、已有文字和留白。缺底图时请用户提供。复核指定台词、顺序、标点和语言。未获创作授权时不要擅自增改台词。
- 气泡放在同格的低细节区域。尾尖沿说话者嘴部方向收住，留一段空气，避开眼睛、关键道具和其他气泡。中文横排通常从左到右，日漫竖排从右到左，服从原画。长句按呼吸断行，让外侧行较短。空间不足先分泡或移位。**气泡 `box` 应紧贴文字实际宽高比，避免内部大范围留白**（竖排多用细长椭圆并配 `size` 约 1.1–1.18）。
- 从画面取墨色和纸色。所有对话框均由**统一 4 层数学参数化引擎**生成（基底支持 Lamé 超椭圆与任意 `sides` 正 N 边形 + `corner` 圆角，边缘支持 `organic`/`cloud`/`tremble`/`spike`/`drip` 调制，外层正交支持 `soft_edge` 柔雾、`rays_ring` 放射线、`double_gap` 双层框、`line_gaps` 呼吸断线、`invert_fill` 黑底、`outer_halo`/`outer_ink` 白边外细线、`glow`/`text_glow` 与封套拉扯/`pull` 自由拽拉，单泡与连体 `join` 完全同源）。22 种内置配方覆盖 `oval`/`speech`/`broken`/`polygon`/`caption`/`tag`/`double`/`narration`/`radio`/`thought`/`flower`/`whisper`/`tremble`/`melt`/`mist`/`flash`/`shout`/`burst`/`dark`/`jagged_box`/`aside`/`custom`，台词中写 `♡`/`♥` 自动内联矢量桃心渲染。读 [布局与配方](references/layout.md) 查看参数与数学组合配方。
- 拟声词优先用可控的 `sfx`（现已统一支持竖排 `vertical`、行内 `♡`/`♥`、弧弯 `bend`、透视 `taper_x` 与双层 SDF 描边）或匹配的内置素材，**中文作品优先纯中文拟声词，尺寸宜小巧点缀、贴近声源，避免喧宾夺主**。`font` 直接支持 `marker`/`impact`/`brush`/`cursive`/`cute`/`thin` 别名；常见情绪符号与特效直接使用 22 种内置参数化光滑矢量漫符（含 `heart` 空心/V 心、`sweat`/`splash`、`anger`/`blush`、`puff`/`breath`、`vibe`/`pulse`、`gloom`/`dizzy`/`scribble`、`star`/`spark`/`arrow` 等，全部支持双色、`bulge`/`taper`/`bend`/`pull` 大幅拉扯与局部形态参数）。若任务需要特殊手绘字，且可使用图像生成工具，可只生成独立透明 PNG 素材。描述精确字样、笔触、颜色、倾斜、留边和透明底。放大逐字检查，错字、底色或水印不能直接用，换成程序排字。保留底图，不把原图传到外部服务来生成装饰。
- 若提供多张同角色/连续剧情图制作漫画感，可先用 Pillow 拼成带浅白页边距、标准分格间距与细黑框线（3–5px）的多格漫画页（日漫默认从右到左、从上到下），再对整页统一运行 `letter.py`，各格气泡与拟声词均落在所属分格留白内。
- **表面贴合涂鸦 / 纹身 / 衣服印花（`style: "decal"`）**：需要将文字、内置矢量漫符（`symbol`）或透明 PNG（`file`/`asset`）真实印在角色皮肤或衣服曲面时，优先使用 `style: "decal"`（默认 `mode: "depth"`，基于轻量 Depth Anything V2 Small ONNX 做 3D 测地弧长弯曲、前后景深度遮挡、抽绳/衣带异材质避让、二次元线稿保留与冷暖重打光）。按材质直接选 `"surface": "cloth" | "skin" | "tattoo" | "wet"` 即可，并让 `box` 和 `angle` 顺着躯干或肢体轴向放置。`decal` 会输出完整透明贴合层，天然兼容 `--overlay` / `--split` 与同图漫画气泡混排。

## 执行与验收

1. 在任务工作区写 UTF-8 的 layout.json。下面的 <skill> 是当前 SKILL.md 的父目录。常规嵌字仅需 Python 3.10+ 和 Pillow 10+；使用 `style: "decal"` 时额外需要 `opencv-python-headless`、`numpy` 与 `onnxruntime`（首次使用 `depth` 模式会自动下载约 94 MB 的轻量 ONNX 模型缓存到 `~/.cache/4a-manga-lettering/`，离线环境可传 `--decal-mode algo` 回退纯 CV 算法）。无需全局安装字体。
2. 运行：
   ```powershell
   uv run --with "Pillow>=10" python "<skill>/scripts/letter.py" "input.png" "layout.json" "output.png"
   ```
   含 `decal` 元素时（若当前 Python 未预装依赖）：
   ```powershell
   uv run --with "Pillow>=10" --with opencv-python-headless --with numpy --with onnxruntime python "<skill>/scripts/letter.py" "input.png" "layout.json" "output.png"
   ```
   默认直接输出成品图 `output.png` 与同目录随附的可复用参数文件 `output.layout.json`（不覆盖原图，也不产生杂乱的零散分层文件）。如需透明叠层或单独拆出各元素做 PS/CSP 后期，再按需附加 `--overlay` 或 `--split`（输出目标也可填目录路径，将在目录内生成 `result.png` 与 `layout.json`）。
3. 检查 clipped 警告，并实际打开成图。核对缩略图的视线顺序，原尺寸的缺字、标点、笔画黏连、气泡留白、尾巴和漫符边缘。脚本不会识别人脸或检测遮挡。必要时直接改 `.layout.json` 重跑。无法读图时说明未做视觉复核。
4. 交付成图与可复用的 `.layout.json`；如用户需要透明层再附 `--overlay` / `--split` 产物。如果布局引用外部字库或素材，随可移植版本提供有权分发的文件并保留相对路径。
