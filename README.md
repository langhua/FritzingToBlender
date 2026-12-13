# FritzingToBlender
这是一个Blender插件，修改自[GerberToBlender](https://github.com/francis-chris5/GerberToBlender)。本项目目的是把Fritzing导出的Gerber目录，转成3D PCB板模型，以便精确设计安装螺孔位置和外壳等。

FritzingToBlender是简单电子产品制造工具链的一环：

```mermaid
flowchart LR
    A[Fritzing<br/>电路设计] -->|Gerber RS-274X| B[PCB 厂家<br/>生产电路板]
    A -->|PNP 文件| C[pnp2cpl<br/>格式转换] -->|CSV 装配文件| B
    A -->|Gerber RS-274X| D[★ FritzingToBlender ★<br/>导入 Blender] --> E[Blender<br/>外壳设计 / 3D 打印试装<br/>外观图 / 分解图]
    E --> F[blender2step<br/>导出 STEP] -->|STEP| G[模具厂家<br/>批量生产外壳]

    H[Inkscape<br/>绘制元器件] -.->|SVG| A
    I[fritzing-parts-langhua<br/>开源元器件库] -.->|SVG| A

    style D fill:#f57c00,stroke:#333,stroke-width:2px,color:#fff,font-size:16px
```

## 安装

按 Blender **扩展**安装（4.2 起支持；本机实测 4.2.1 / 4.4.3 / 5.0.1 / 5.1.2 / 5.2.0 五个版本都装好并启用 ✓）：

1. 打包（`blender_manifest.toml` 的 `[build]` 已排除 docs/images/test/sound 等，包体约 **0.7 MB**）：
   ```
   blender --command extension build --source-dir F:\git\FritzingToBlender --output-dir <输出目录>
   ```
2. 安装并启用：
   ```
   blender --command extension install-file -r user_default --enable FritzingToBlender-0.4.0.zip
   ```
   也可以在 Blender 里「编辑 > 偏好设置 > 获取扩展 > 从磁盘安装」，装完勾选启用。
3. 批量装到多个版本（PowerShell）：
   ```powershell
   foreach ($v in "4.2","4.4","5.0","5.1","5.2") {
     & "F:\Program Files\Blender Foundation\Blender $v\blender.exe" `
       --command extension install-file -r user_default --enable F:\git\FritzingToBlender-0.4.0.zip
   }
   ```
4. 装好后：3D 视图按 `N` → 侧栏「万能板工具」；导入类功能在 `File > Import`。

> SVG 渲染那条路（`pcb_tools.render`）需要 `cairocffi` / `pycairo`：
> `<Blender>/<版本>/python/bin/python.exe -m pip install -r requirements.txt`
> （Gerber/PNP 导入与万能板生成器本身不需要）。旧方式（4.2 之前）：把本仓目录放进
> `<Blender>/<版本>/scripts/addons/`。

## 适用
Blender 4.2.1 + Bool Tool 1.1.2插件

## 功能
1. 导入Gerber文件
2. 导入PNP文件
3. 导入钻孔文件
4. 导入SVG文件
5. 生成电阻等3D模型
6. 生成万能板（洞洞板）3D模型 —— 6 个规格，与 [fritzing-parts-langhua](https://github.com/langhua/fritzing-parts-langhua) 的 Perfboard 元件同源（同样的孔阵 / 铜环 / 短边焊盘 / 安装孔 / 丝印位置）

## 为Blender安装python模块

1. 在Windows中，以系统管理员身份打开终端，进入Blender自己的python目录，比如：cd '..\..\Program Files\Blender Foundation\Blender 4.2\4.2\python\bin\'

2. 安装所需python包：
```
.\python.exe -m pip install -r requirements.txt
```

## 使用

### 导入Gerber文件

#### Fritzing

1. 在Fritzing中，选择【PCB】界面，选择【导出为PCB】->【Extended Gerber(RS-274X)...】，导出

### Blender

1. 把本项目下载为一个zip文件，在Blender中，选择菜单【编辑】->【偏好设置】->【获取扩展】->从右上角的下拉菜单栏选择【从磁盘安装】->选择之前下载的zip文件进行安装

2. 安装本模块后，在Blender中，选择菜单【文件】->【导入】->【导入Gerber文件夹】，即可导入在Fritzing中导出的Gerber文件，导入过程如下图所示：

![导入Gerber文件夹菜单](docs/images/zh/gerber_menu_import.png)

![Gerber线路板设置](docs/images/zh/gerber_board_settings.png)

![导入Gerber文件](docs/images/zh/gerber_importing_files.png)

![Gerber文件导入成功](docs/images/zh/gerber_import_completed.png)

![Gerber文件导入录屏](docs/images/zh/blender4.2.1-import-gerber.gif)

<br><br>

### 导入PNP文件

1. 在Blenderd的3D视图中，选择右侧菜单->【PNP工具】，即可导入在Fritzing导出的Gerber文件中的_pnp.xy文件，如下图所示：

![PNP工具菜单](docs/images/zh/gerber_pnp_tool.png)

![PNP文件导入成功(顶部视角)](docs/images/zh/pnp_import_top.png)


![PNP文件导入成功(底部视角)](docs/images/zh/pnp_import_bottom.png)


<br>

![PNP文件导入录屏](docs/images/zh/blender4.2.1-import-pnp.gif)

<br><br>

2. 导入PNP时，3D模型是通过Python脚本生成的。本项目中的3D模型脚本，均是在DeepSeek AI的帮助下编写的，每个模型的脚本的开发时间，平均在2天左右。


### 生成万能板（洞洞板）

3D 视图里按 `N` → 侧栏「万能板工具」→ 选规格 → `生成万能板`（也可 `File > Import > 万能板 (Perfboard)`）。

![万能板 80x60](docs/images/zh/perfboard_80x60_iso.png)

| 规格 | 孔阵 | 短边焊盘 | 孔位合计 |
|---|---|---|---|
| 80×20 | 27 × 6 | 各 4 | 170 |
| 70×30 | 23 × 10 | 各 8 | 246 |
| 60×40 | 19 × 14 | 各 12 | 290 |
| 70×50 | 23 × 18 | 各 16 | 446 |
| 80×60 | 27 × 22 | 各 20 | 634 |
| 90×70 | 30 × 25 | 各 24 | 798 |

每块板生成一个集合 `Perfboard_<规格>`，里面 3 个对象（都挂在板身下，跟着板身走）：

| 对象 | 内容 |
|---|---|
| `Perfboard_<规格>` | 板身：蓝色 FR4，**真通孔**（孔阵 + 4 个 ⌀1.8 mm 安装孔） |
| `..._Copper` | 铜箔：每个孔的**正反面**孔环 + 左右短边圆角矩形焊盘 |
| `..._Silk` | 丝印：底边数字 `1..N` + 左侧字母 `A..`（都逆时针 90°，字心对齐列/行轴线）+ 顶边尺寸文字（水平，如 `40*60mm`，高在前） |

几何与 [fritzing-parts-langhua](https://github.com/langhua/fritzing-parts-langhua) 的 Perfboard 元件同源，数字只在 `io_fritzing/assets/perfboard/perfboard.py` 里定义一次：

- 孔距 2.54 mm，孔阵整体居中；孔 ⌀1.016 mm，孔环外径 1.98 mm
- 短边焊盘：朝板内 3.00 mm × 沿边 1.98 mm（沿边方向必须 < 2.54 mm，否则相邻焊盘连成一条）
- 安装孔：4 个角，⌀1.78 mm，**孔壁距板边 1.2 mm**
- 板厚 **总厚 1.6 mm**（面板可改）= 蓝色板身 **1.4** + 正反面铜箔各 **0.10** ⇒ 焊盘/孔环/丝印都**高出板面**，斜看不会和板面共面发糊（"铜箔/文字凸起"可单独调，板身会自动减薄，总厚不变）
- 丝印：**底边**是数字、**左边**是字母（都逆时针 90°，和实物一致）、**顶边**只放尺寸 `40*60mm`（水平），文字是 0.08 mm 厚的实体
- 铜箔正反面**不通**（实物万用表量过）⇒ 正反面各画一份孔环，别当镀通孔用

![万能板 60x40 俯视](docs/images/zh/perfboard_60x40_top.png)

> 打孔用**一次布尔**：全部孔柱先合成一个 cutter 再减，600 孔约 2~5 s（Blender 4.2 = `FAST`，5.0 = `FLOAT`，失败自动退 `EXACT`）。

## 开发调试

1. 下载和安装VS Code
2. 在VS Code中，搜索并安装Blender Development插件
3. 在VS Code中，下载本项目源码
4. 在VS Code中，在"Command Pallete"中，运行"Blender: Build and Start"，下一步选择安装好的blender.exe，会启动这个Blender
5. 在VS Code中修改本项目源码，在Blender中查看修改后的执行结果
6. Gerber解析基于pcb_tools，只有一处windows下读文件权限问题的修改，将rU改为r。

## 后续开发计划

1. 完善PNP中用的元器件模型，欢迎提issue，丰富模型数量。

2. 完善基于布尔运算的钻孔算法，提升质量和运算速度。
   - **当前限制**: 钻孔成功率较低，仅对 ≥1.5mm 的大孔执行钻孔操作（可通过"圆柱体过滤"调整阈值）。小孔/过孔默认跳过。


## 参考资料
1. [How to add a progress indicator to the Info header in Blender](https://blog.michelanders.nl/2017/04/how-to-add-progress-indicator-to-the-info-header-in-blender.html)

