# 4A-Manga-Lettering

面向视觉 Agent 的本地中文漫画嵌字与后期合成 Skill：由视觉 Agent 读图规划构图、气泡、拟声词与情绪漫符，再由纯本地无头 Python 脚本（Python 3.10+ / Pillow 10+）精确渲染成图，无需图形编辑器或网络服务。

## 效果演示

以下样张采用标准 B5 日漫空白分格页直接渲染，无任何角色底图：

| 日常 / 恋爱节奏（纯白空白分格页） | 高能爆发 / 情绪反差（黑白极简空白分格页） |
| :---: | :---: |
| ![日常空白分格演示](docs/demos/demo_manga_daily.jpg) | ![高能空白分格演示](docs/demos/demo_manga_drama.jpg) |

<details>
<summary>展开查看全组件参数速查图鉴（21 种统一气泡配方 · 22 种矢量漫符 · 2D 拉扯 · 拟声词）</summary>

![统一数学参数化气泡图鉴](docs/demos/showcase_balloons.jpg)

![参数化矢量漫符与拉扯拟声词图鉴](docs/demos/showcase_symbols_warp.jpg)

</details>

## 目录结构

```text
4A-Manga-Lettering/
├── SKILL.md                 # Agent 执行手册与排版审美规范
├── README.md                # 本文件：效果演示、功能概览、参考项目与许可说明
├── docs/demos/              # README 无底图空白分格演示页与全组件速查图鉴
├── references/
│   └── layout.md            # layout.json 完整参数手册与配方示例
├── scripts/
│   ├── letter.py            # 无头渲染主调度（排版、行内矢量爱心、统一拟声词、连体合成与导出管线）
│   ├── balloons.py          # 统一 4 层数学参数化气泡引擎（零特例：超椭圆/正N边形、边缘调制、SDF 皮肤与放射线）
│   ├── symbols.py           # 22 种参数化光滑矢量漫符引擎（G 笔变宽丝带包络 + 局部形态参数）
│   ├── warp.py              # 共享 2D 矢量拉扯引擎（封套 bulge/taper/bend/lean + 自由拽拉手柄 pull）
│   └── decal.py             # 表面贴合引擎（Depth Anything V2 Small ONNX 深度测地弯曲、遮挡、线稿保留、重打光与纯算法回退）
└── assets/
    ├── catalog.json         # 内置开源字体与矢量漫符总索引
    ├── marker/              # 霞鹜漫黑（marker）及 OFL 许可
    ├── impact/              # 得意黑（impact）及 LICENSE
    └── fonts/               # 4 款开源中文手写/拟声词字体（brush / cursive / cute / thin）
```

## 核心能力

- **统一 4 层数学参数化对话框引擎（22 种内置配方 + 无限跨层混搭）**：零硬编码特例，所有对话框（含单泡与连体 `join`）统一由「Lamé 超椭圆 / 正 $N$ 边形（`sides`/`corner`）+ 极坐标边缘调制（`organic`/`cloud`/`tremble`/`spike`/`drip` 融化垂滴）+ 2D 封套与手柄拉扯（`bulge`/`taper`/`bend`/`pull`）+ 正交视觉皮肤（柔雾 `soft_edge`、放射线 `rays_ring`、SDF 双层框 `double_gap`、呼吸断线 `line_gaps`、黑底反色 `invert_fill`、SDF 外白边 `outer_halo` + 外细线 `outer_ink`、`glow`/`text_glow`）」组合而成；覆盖 `oval`、`speech`、`broken`、`polygon`、`caption`、`tag`、`double`、`narration`、`radio`、`thought`、`flower`、`whisper`、`tremble`、`melt`、`mist`、`flash`、`shout`、`burst`、`dark`、`jagged_box`、`aside`、`custom`，台词内写 `♡`/`♥` 自动内联矢量爱心。
- **连体与贴边扩展参数**：
  - `join`：给相邻有交集的多个气泡设置相同组名，自动打通交界内线并保留均匀外描边与统一透明度；
  - `edge`：支持 `"left"` / `"right"` / `"top"` / `"bottom"`，让云朵、爆炸刺等气泡干净切齐画面边缘，实现日漫经典贴边半气泡。
- **极简输出 + 可复用参数**：默认直接输出 1 张成品图（支持 PNG/JPG/WebP）+ 1 份随附的 `.layout.json` 参数文件，随时改字、移位或按需加 `--overlay` / `--split` 导出透明叠层与单元素分层。
- **横/竖排中文排字 & 参数化拟声词**：支持竖排标点转向、行内自动矢量爱心与缺字检测，内置 6 款开源中文字体别名；`sfx` 拟声词统一支持竖排 `vertical`、行内 `♡`/`♥`、`bend` 弧形弯甩、`taper_x` 透视缩放与 SDF 双层描边/暗晕。
- **22 种参数化光滑矢量漫符与集中线特效**：`heart`（含空心与手绘厚 V 心）、`sweat`、`splash`（飞溅水花群）、`anger`、`blush`（腮红斜线）、`puff`、`breath`（含细黑描边软云）、`vibe`、`pulse`（心跳脉冲波纹）、`note`、`exclaim`、`question`、`gloom`、`dizzy`（晕眩蚊香圈）、`scribble`（烦躁毛线乱麻）、`shock`、`spark`、`star`（参数化多角星 ★/☆）、`arrow`（弯曲漫画箭头）、`rays`、`speed`（支持弧弯）、`focus`，与气泡共享 `bulge`/`taper_x`/`taper_y`/`bend`/`lean`/`pull` 大幅拉扯系统及专属局部形态参数。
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
