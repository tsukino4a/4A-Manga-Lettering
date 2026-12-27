# 4A-Manga-Lettering

面向视觉 Agent 的本地中文漫画嵌字与后期合成 Skill：由视觉 Agent 读图规划构图、气泡、拟声词与情绪漫符，再由纯本地无头 Python 脚本（Python 3.10+ / Pillow 10+）精确渲染成图，无需图形编辑器或网络服务。

## 效果演示

| 日常双连体泡 + 贴边云朵心声 | 刷屏厚白边浮字 + 贴边爆炸泡 + 半透明旁白 |
| :---: | :---: |
| ![夏日溪水演示](docs/demos/demo1_summer.jpg) | ![晨光咖啡演示](docs/demos/demo2_coffee.jpg) |

| 双人互动 + 柔光放射框 + 手绘漫符 | 第一人称内心吐槽（连体半透明方框 + 场景标签） |
| :---: | :---: |
| ![双人戳脸演示](docs/demos/demo3_duo.jpg) | ![走廊独白吐槽演示](docs/demos/demo4_monologue.jpg) |

| 表面贴合印花 / 纹身 / 涂鸦 + 漫画气泡混排（`decal`） |
| :---: |
| ![表面贴合印花与涂鸦演示](docs/demos/demo5_decal.jpg) |

## 目录结构

```text
4A-Manga-Lettering/
├── SKILL.md                 # Agent 执行手册与排版审美规范
├── README.md                # 本文件：效果演示、功能概览、参考项目与许可说明
├── docs/demos/              # README 演示样张（轻量 JPG）
├── references/
│   └── layout.md            # layout.json 完整参数手册与配方示例
├── scripts/
│   ├── letter.py            # 无头渲染引擎（气泡、连体、贴边切半、竖排、拟声词、表面贴图接入）
│   ├── symbols.py           # 15 种参数化光滑矢量漫符引擎（G 笔变宽丝带包络 + 局部形态参数）
│   └── decal.py             # 表面贴合引擎（Depth Anything V2 Small ONNX 深度测地弯曲、遮挡、线稿保留、重打光与纯算法回退）
└── assets/
    ├── catalog.json         # 内置开源字体与矢量漫符总索引
    ├── marker/              # 霞鹜漫黑（marker）及 OFL 许可
    ├── impact/              # 得意黑（impact）及 LICENSE
    └── fonts/               # 4 款开源中文手写/拟声词字体（brush / cursive / cute / thin）
```

## 核心能力

- **13 种纯程序化矢量风格对话框**：`speech`、`thought`、`whisper`、`tremble`、`shout`、`caption`（半透明直角细框）、`aside`（白边浮字，支持 `halo` 加厚白边做刷屏大字）、`flash`（纯白柔光+等弧长放射线）、`dark`（黑化锯齿反白字）、`mist`（纯白柔雾无框）、`radio`（圆角+闪电折线尾）、`double`（双层线强调框）、`tag`（圆角标签框）。
- **连体与贴边扩展参数**：
  - `join`：给相邻有交集的多个气泡设置相同组名，自动打通交界内线并保留均匀外描边与统一透明度；
  - `edge`：支持 `"left"` / `"right"` / `"top"` / `"bottom"`，让云朵、爆炸刺等气泡干净切齐画面边缘，实现日漫经典贴边半气泡。
- **极简输出 + 可复用参数**：默认直接输出 1 张成品图（支持 PNG/JPG/WebP）+ 1 份随附的 `.layout.json` 参数文件，随时改字、移位或按需加 `--overlay` / `--split` 导出透明叠层与单元素分层。
- **横/竖排中文排字 & 动态拟声词**：支持竖排标点转向与自动缺字检测，内置 6 款开源中文字体别名与 4 种拟声词动效（`hit` / `beat` / `rush` / `fade`）。
- **15 种参数化光滑矢量漫符与集中线特效**：`heart`、`sweat`、`anger`、`breath`、`vibe`、`note`、`exclaim`、`question`、`gloom`、`shock`、`puff`、`focus`（可定制焦点的全图/局部集中线）、`spark`、`rays`、`speed`，采用 G 笔丝带包络与平滑贝塞尔曲线绘制（零生硬抖动毛刺），支持双色定制（`ink` / `outline` 可关白边）、通用低频形变（`aspect`/`lean`/`bend`/`asym`/`taper`）以及爱心圆润/凹槽/底尖、汗滴肚宽/弯弧、喷气卷尾、星芒尖锐度等专属局部形态参数。
- **表面贴合涂鸦 / 纹身 / 衣服印花（`style: "decal"`，实验分支新增）**：支持文字、15 种内置矢量符号或透明 PNG 贴图，提供 `cloth` / `skin` / `tattoo` / `wet` 四档材质预设；默认基于轻量 **Depth Anything V2 Small ONNX**（首次自动下载 ~94 MB 至 `~/.cache/4a-manga-lettering/`，纯 CPU 约 0.7s/张，无模型时可用 `--decal-mode algo` 回退纯 CV 算法）实现 3D 测地弧长弯曲、前景手臂/头发遮挡、白抽绳/衣带异材质避让、二次元原图线稿浮回顶层与冷暖分通道重打光，且完整兼容 `--overlay` / `--split` 透明分层导出。

---

## 参考项目

本 Skill 在架构与具体实现上参考了以下开源项目：

- **[oliver0518/novel-to-comic](https://github.com/oliver0518/novel-to-comic)**：参考其中文漫画气泡程序化绘制与手绘轮廓实现思路。
- **[ukr8b3g-cmyk/Speech-Bubble-Layer](https://github.com/ukr8b3g-cmyk/Speech-Bubble-Layer)**：参考其 JSON 布局描述、透明分层渲染（`--split`）与拟声词/漫符组织方式。
- **[nonkuri/manga-maker](https://github.com/nonkuri/manga-maker)**：参考其面向 Agent 的自动排版决策流程与日漫竖排文字规范。

---

## 内置字体与自定义字体

随 Skill 打包的 6 款中文字体均采用 SIL OFL 1.1 开放字体许可证，无第三方再分发版权风险：

| 别名 | 字体名称 | 适用场景 | 来源仓库 |
| :--- | :--- | :--- | :--- |
| `marker` | 霞鹜漫黑 (`LXGWMarkerGothic-Regular.ttf`) | 常规漫画对白、旁白 | [lxgw/LxgwMarkerGothic](https://github.com/lxgw/LxgwMarkerGothic) |
| `impact` | 得意黑 (`SmileySans-Oblique.ttf`) | 喊声、倾斜重音拟声词 | [atelier-anchor/smiley-sans](https://github.com/atelier-anchor/smiley-sans) |
| `brush` | 马善政毛笔楷书 (`MaShanZheng-Regular.ttf`) | 粗狂毛笔、重击/呐喊拟声词 | [google/fonts (ofl/mashanzheng)](https://github.com/google/fonts/tree/main/ofl/mashanzheng) |
| `cursive` | 志莽行书 (`ZhiMangXing-Regular.ttf`) | 飘逸连笔、喘息/拉长音拟声词 | [google/fonts (ofl/zhimangxing)](https://github.com/google/fonts/tree/main/ofl/zhimangxing) |
| `cute` | 站酷快乐体 (`ZCOOLKuaiLe-Regular.ttf`) | 圆润软萌、水声/心跳拟声词 | [google/fonts (ofl/zcoolkuaile)](https://github.com/google/fonts/tree/main/ofl/zcoolkuaile) |
| `thin` | 龙藏体 (`LongCang-Regular.ttf`) | 纤细手写、颤抖/低语拟声词 | [google/fonts (ofl/longcang)](https://github.com/google/fonts/tree/main/ofl/longcang) |

> **使用其他字体**：如果你想换成别的字体，只需把 `.ttf` / `.otf` 字体文件放进 `assets/fonts/` 文件夹，或者在对话中直接告诉 Agent 指定想要的本机/系统字体即可（`layout.json` 的 `font` 字段支持任意本地字体文件路径）。

---

## 开源协议

本项目代码与文档采用 [MIT License](LICENSE) 开源；随仓库分发的内置中文字体保留其原始 SIL OFL 1.1 许可证。
