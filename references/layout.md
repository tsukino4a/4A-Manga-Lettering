# 布局 JSON

起点示例，人物在右侧时可参考。所有位置都按实际图片重新判断。

```json
{
  "ink":"#162b32", "paper":"#fffef6", "seed":37, "scale":2,
  "items":[
    {"style":"speech","box":[0.202,0.248,0.316,0.386],"text":"等、等一下！\n你刚才说……\n喜欢我？","tail":[0.478,0.385],"text_angle":3},
    {"style":"sfx","font":"cute","effect":"beat","text":"怦怦","box":[0.786,0.77,0.18,0.09],"angle":16,"ink":"#ff4f87","paper":"#ffffff"}
  ]
}
```

## 通用参数

- `items` 按从底到顶的顺序。`box` 固定为 `[中心x, 中心y, 宽, 高]`（相对底图宽高，0–1，原点左上）。尾巴、尖刺或旋转角可能超出 box。
- `scale`：抗锯齿超采样倍率 1–4（默认 2，大图可用 1）。`seed`：固定手绘随机形状。`ink`/`paper` 支持 `#RRGGBB`，元素可覆盖全局。`angle` 单位为度（逆时针为正），带 `tail` 时改用 `text_angle`。
- `font`：支持内置别名或字体文件路径（相对 JSON 所在目录）：
  - `marker`：霞鹜漫黑（默认对白）
  - `impact`：得意黑（默认呐喊/拟声词）
  - `brush`：马善政毛笔楷书（粗狂毛笔，适合重击/呐喊中文拟声词）
  - `cursive`：志莽行书（飘逸行书，适合喘息/拉长音中文拟声词）
  - `cute`：站酷快乐体（圆润软萌，适合水声/心跳/软糯中文拟声词）
  - `thin`：龙藏体（纤细手写，适合颤抖/低语中文拟声词）
  - 台词中的 `♡`（空心心）与 `♥`（实心心）由引擎自动内联矢量绘制，不依赖字库；若其他生僻字缺字请更换 `font`。

## 统一数学参数化对话框（一套公式通吃所有气泡 + 自由造新形状）

所有对话框底层均由 `scripts/balloons.py` 的**统一 4 层数学模型**生成（不再为每种外形写死代码）：
1. **基底几何（Lamé 超椭圆 / 正 N 边形）**：
   - `sides: 0`（默认）：超椭圆 $|x|^p + |y|^p = 1$，由 `superness`（$p$）控制：`2` = 纯圆/纯椭圆（`oval`）、`4.5–5.5` = 胶囊/圆角框（`tag`/`radio`）、`30+` = 直角方框；
   - `sides: 3..12`：正 N 边形，配 `poly_rot` 旋转角（如六边形 `30` 为竖尖六边形）与 `corner`（`0` 锋利切角 ~ `0.3` 圆角多边形 ~ `1` 趋近圆）。
2. **极坐标边缘调制（`wave_mode`）**：`none`（纯光滑）、`organic`（柔和手绘微歪，`amp` 调幅）、`cloud`（外凸云朵/花瓣弧，`freq`/`amp`/`sharpness`）、`tremble`（抖动颤音，`freq`/`amp`）、`spike`（内凹漫画尖刺，`freq` 刺数、`amp` 刺长、`concave` 0–0.95 内凹弧度、`irregular` 参差度）、`drip`（底部融化垂滴，`freq`/`amp`/`irregular`）。
3. **2D 封套拉扯与自由拽拉（`scripts/warp.py`，气泡与漫符共用）**：
   - `aspect`（宽扁拉伸）、`bulge`（`-1..+1` 捏腰 ↔ 膨胀）、`taper_x` / `taper_y`（`-1..+1` 左右/上下一头拽宽一头捏细）、`bend`（`-1..+1` 大幅弯弧）、`lean`（`-1..+1` 动感斜切）、`asym`（左右不对称）；
   - `pull`：`[[ux, uy, dx, dy], ...]` 或 `[[ux, uy, dx, dy, radius], ...]`（`ux, uy ∈ [-1, 1]`，中心为 `[0, 0]`），像操控变形/拉橡皮泥一样顺滑拉扯任意局部区域。
4. **正交视觉皮肤（单泡与连体 `join` 完全同源，支持无字纯图形泡 `"text": ""`）**：
   - `invert_fill: true`（黑底反色填充）、`soft_edge`（柔雾羽化半径，如 `0.15`，任意形状可做雾晕无框泡）；
   - `line_style`（`solid` 均匀细线 / `ink` 手绘墨线 / `dashed` 虚线 / `none` 无框）、`line_gaps`（如 `3`，在轮廓上自然留出日漫呼吸感断口）；
   - `double_gap`（如 `0.032`，SDF 等距外扩双层框线，支持椭圆/方框/多边形/连体）；
   - `rays_ring: true`（在任意轮廓周围生成等弧长放射线，`rays`/`ray_width`/`ray_len`）；
   - `outer_halo`（SDF 等距外白边宽度，如 `0.04`）+ `outer_halo_color`（默认 `#ffffff`）+ `outer_ink`（最外层细描边，如 `"#141418"`，一招复刻日漫黑底白边外细线泡）；
   - `glow` / `glow_color` / `glow_alpha`（气泡柔和外发光/暗晕）；
   - `tail_style`（`curve` 弯尖尾 / `sharp` 锐直尾 / `drop` 滴水软尾 / `thought` 云泡尾 / `radio` 闪电尾）；
   - **文字扩展**：任意气泡或浮字均可加 `text_halo` / `halo`（文字描边，如黑底泡里写白边黑字）与 `text_glow` / `text_glow_color`（浮字外暗晕/发光阴影）。

### 全部 22 种内置预设配方（均可在预设上叠加覆盖任意数学参数）
- **常规与几何框**：`oval`（纯几何细线圆/椭圆）、`speech`（手绘椭圆）、`broken`（断线呼吸柔泡）、`polygon`（正六边形，改 `sides`/`corner` 变任意多边形）、`caption`（半透明直角旁白框）、`tag`（圆角标签框）、`double`（双层椭圆强调框）、`narration`（双线内嵌标题/旁白方框）、`radio`（圆角+闪电尾）；
- **情绪与氛围框**：`thought`（云朵心声）、`flower`（少女漫大花瓣泡）、`whisper`（虚线低语）、`tremble`（抖动颤音）、`melt`（融化垂滴泡）、`mist`（柔雾无框）、`flash`（柔光放射框）；
- **冲击与反色框**：`shout`（密刺呐喊）、`burst`（少刺深凹大爆炸泡）、`dark`（黑化锯齿反白框）、`jagged_box`（锯齿方框/电子警告）、`aside`（无框白边浮字，`text_glow` 加柔黑阴影）、`custom`（空白数学画布）。
- **贴边切半（`edge`）与连体（`join`）**：`edge: "left"|"right"|"top"|"bottom"` 切齐画面边缘；同组 `join: "g1"` 无缝打通交界线（支持多边形、纯椭圆、黑底白边外细线等所有常规气泡）。
- **排字与紧致度**：`vertical: true` 右起竖排，手动 `\n` 控制断行；紧凑贴字气泡设 `size: 1.08–1.18` 并收紧 `box` 宽高比。

### 经典数学组合配方示例（可直接改参数创造新样式）

```json
[
  {"style":"oval","vertical":true,"text":"啊♡","box":[0.32,0.66,0.16,0.22],"size":1.08},
  {"style":"polygon","sides":6,"poly_rot":30,"corner":0.03,"join":"hex1","vertical":true,"text":"回来太晚了","box":[0.56,0.24,0.22,0.16]},
  {"style":"polygon","sides":6,"poly_rot":30,"corner":0.03,"join":"hex1","vertical":true,"text":"班会拖太久了！","box":[0.44,0.42,0.26,0.20]},
  {"style":"polygon","sides":5,"corner":0.28,"invert_fill":true,"line_style":"none","outer_halo":0.045,"outer_ink":"#141418","text_halo":0.16,"color":"#141418","text":"呜♡","box":[0.46,0.44,0.24,0.22],"tail":[0.72,0.60],"tail_style":"sharp"},
  {"style":"speech","wave_mode":"organic","amp":0.075,"invert_fill":true,"line_style":"none","outer_halo":0.036,"outer_ink":"#141418","text_halo":0.14,"color":"#141418","vertical":true,"text":"不要啊…♡","box":[0.74,0.50,0.18,0.32],"tail":[0.54,0.50],"tail_style":"sharp"},
  {"style":"aside","vertical":true,"text":"不行…♡\n绝对不行的♡♡","halo":0.12,"text_glow":0.18,"text_glow_color":"#141418","box":[0.50,0.50,0.32,0.44]},
  {"style":"burst","freq":11,"amp":0.34,"concave":0.72,"irregular":0.55,"vertical":true,"text":"不行啦！","font":"brush","box":[0.50,0.50,0.38,0.40]}
]
```

## 拟声词、矢量漫符、素材与多格拼页

- **拟声词 `sfx`**：每项一行，`effect` 可选 `hit`、`rush`、`beat`、`fade`、`flat`；支持 `vertical: true` 竖排、行内矢量 `♡`/`♥`、`bend` 弧形弯甩、`taper_x` 首尾透视缩放、`lean` 斜切，以及 SDF 多层外框（`paper` 内白边、`outer_ink` 外细黑边、`shadow` 偏移投影设 `null` 关闭、`text_glow` 柔光暗晕）。中文拟声词宜小巧点缀（单图宽 0.10–0.15，四格页 0.08–0.11），`stretch: true` 拉满 box。
- **纯矢量漫符与装饰**（共 22 种，由 `scripts/symbols.py` 以光滑贝塞尔曲线 + G 笔变宽丝带包络渲染，全部共用 `scripts/warp.py` 的大幅拉扯参数：`aspect`、`bulge` 膨胀/捏腰、`taper_x`/`taper_y` 透视一头拉宽一头捏细、`bend` 大弧弯、`lean` 斜切、`asym` 不对称，以及 `pull: [[ux, uy, dx, dy, radius], ...]` 自由拽拉手柄；支持 `ink` 主色、`outline` 描边色默认取 `paper` 设 `null` 关闭、`angle` 旋转）：
  - 情绪漫符与专属局部形态参数：
    - `heart`（桃心）：`roundness`/`cleft`/`point`/`highlight`、`hollow: true` 空心心、`v_style: true` 日漫手绘厚 V 心；
    - `sweat`（汗滴）：`point`/`belly`/`bend`/`highlight`；`splash`（飞溅水花群，`count`/`spread`）；
    - `anger`（十字青筋：`gap`/`curve`/`taper`）；`blush`（害羞腮红斜线 `///`，`count`/`slant`/`taper`）；
    - `puff`（傲娇哼气/喷气：`count` 2–3、`spread`、`curl` 0–1）；`breath`（默认柔雾，加 `inked: true`/`lobes` 切日漫细黑描边软云团）；
    - `vibe`（震动波纹：`count`/`waves`/`amp`）；`pulse`（心跳/颤抖尖刺脉冲波纹）；
    - `gloom`（额头渐细阴沉线：`count`/`taper`/`bend`）；`dizzy`（晕眩蚊香圈 `@`：`turns`/`taper`）；`scribble`（烦躁毛线乱麻：`loops`）；
    - `exclaim`（弹性感叹号！）、`question`（手绘问号？）、`note`（八分音符♪）、`shock`（闪电折线⚡，`jag`/`width`）；
  - 动感、星芒与指引特效：`spark`（四角星芒，`sharp`/`count`）、`star`（多角星 ★/☆，`points`/`inner_ratio`/`hollow`）、`arrow`（弯曲漫画指示箭头，`arc`/`head`）、`rays`（强调线，`count`/`spread`）、`speed`（速度线，`count`，支持 `bend` 弯弧）、`focus`（集中线，`focus_point`/`inner`/`rays`/`ray_width`）。
- **外部透明素材 `asset`**：用 `"file"` 指向外部透明 PNG（相对 JSON 所在目录），或 `"asset"` 指向 `assets/` 下的自定义素材相对路径。支持 `tint` 统一染色与 `stretch`。
- **多图拼页漫画**：用 Pillow 将 2–4 张同画风图按日漫顺序（右上→左上→右下→左下）裁切排布在浅白画布（如 1680×2360）上，留页边距与分格间距并描 4–5px 黑框，再对整页运行 `letter.py`。

## 表面贴合涂鸦 / 纹身 / 衣服印花（`decal`）

将文字、矢量符号或透明 PNG 按真实 3D 曲面、光影、高光、前景遮挡与二次元线稿层级直接“印”在皮肤或衣服表面（不重绘原图，且透明结果完整进入 `--overlay` / `--split`）：

- **贴图源（三选一）**：
  - 文字：`"text"`（仅按显式 `\n` 换行，支持 `font` 别名/路径、`vertical: true`、`color`/`ink`、`bold`、`halo`、`stroke`、`stretch: true`）；
  - 内置矢量符号：`"symbol": "heart" | "sweat" | "shock" | ...`（复用全部 15 种纯矢量漫符，默认无白边 `outline: null`，支持 `color`、`sketch`）；
  - 透明 PNG：`"file"` 或 `"asset"`（支持 `tint` 与 `stretch`）。
- **材质预设 `surface`**（开箱即用，单项参数均可覆盖）：
  - `cloth`（默认）：衣服/布料印花（保留暗部冷暖阴影、布料褶皱微形变、微丝网颗粒、自动避让白抽绳/衣带与黑线稿）；
  - `skin`：皮肤手写/马克笔涂鸦（正片叠底吃进肤色 + 高光透出 + 细线稿保留）；
  - `tattoo`：皮肤纹身/印记（略柔和边缘羽化 `feather: 0.85` + 更强皮下暖色融入）；
  - `wet`：湿身/油亮皮肤涂鸦（强化镜面湿润反光透出 `highlight: 0.95`）。
- **投影模式 `mode`**（也可用命令行 `--decal-mode` 全局覆盖）：
  - `depth`（默认）：轻量 Depth Anything V2 Small ONNX（约 94 MB，首次自动缓存至 `~/.cache/4a-manga-lettering/`，环境变量 `MANGA_LETTERING_DEPTH_MODEL` 可指定路径），纯 CPU 约 0.7s/张，支持局部切平面 + 测地弧长展开 + 前景手臂/头发遮挡 + 异材质抽绳避让 + 黑线稿浮回顶层；
  - `algo`：零模型纯 OpenCV 亮度梯度形变 + 光影高光融合；
  - `flat`：直接硬贴对照。
- **可选精调参数**：`angle`（顺着身体/肢体倾角，度）、`warp`（曲率/褶皱强度，默认 10–11）、`bend`（3D 隆起视差弯折，默认 0.44–0.48）、`shade`（阴影融合度）、`highlight`（高光透出度）、`opacity`（总体不透明度）、`lineart`（原图黑线稿保留度 0–1）、`material_guard`（同深度异材质细物如白抽绳避让度 0–1）、`fg_clip`/`bg_clip`（前景/背景深度遮挡阈值）、`grain`（布料/皮肤微颗粒）、`feather`（边缘柔和羽化 px）。

## 独立元素示例

```json
[
  {"style":"decal","surface":"cloth","text":"NO WORK","font":"impact","color":"#e8ecf4","box":[0.47,0.49,0.25,0.088],"angle":8,"stretch":true},
  {"style":"decal","surface":"skin","text":"摸鱼专用","font":"brush","color":"#301824","box":[0.27,0.625,0.15,0.055],"angle":-68},
  {"style":"decal","surface":"tattoo","symbol":"heart","color":"#c02968","box":[0.215,0.555,0.048,0.036],"angle":-18},
  {"style":"speech","join":"g1","vertical":true,"text":"这样啊…","box":[0.79,0.30,0.13,0.22],"tail":[0.68,0.18],"size":1.12},
  {"style":"speech","join":"g1","vertical":true,"text":"太好了","box":[0.71,0.19,0.12,0.19],"size":1.12},
  {"style":"flash","vertical":true,"text":"不行…\n要被发现了！","box":[0.76,0.50,0.16,0.24]},
  {"style":"caption","vertical":true,"text":"怎么也没想到\n会撞见这一幕…","box":[0.78,0.78,0.18,0.24],"paper_alpha":0.86},
  {"style":"sfx","font":"cute","effect":"beat","text":"咕啾…","box":[0.20,0.71,0.14,0.08],"ink":"#ff4f87","paper":"#ffffff"}
]
```
