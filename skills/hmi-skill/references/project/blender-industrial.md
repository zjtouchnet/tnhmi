# 工业设备精建 · Blender

当图库或 tn_industrial 整机模板不匹配，需要做专用设备、复杂曲面、机械连接或局部精修时按需读本页。沿用 scene3d-draft 的审核、owner、revision、点位、管路和保存规则。先明确现场主视角、占地、物料流向、运动轴、进出管口与可见功能。照片是观测，未知尺寸和背面结构只能标为估计。参考图按同方向比较，别拿不同机位的像素差指导几何修改。

## 怎么设计

1. 按真实功能拆分，先轮廓、支承、过渡曲面和可动件，再加法兰、围护、风道、油路等，最后才是紧固件。不用整块盒子代替机械。底部 z=0，米制，+Z 向上，正面朝 -Y，主视角来自 (+X,-Y,+Z)。检查前后深度。机座和负载要接触，轴、孔、法兰同心。不要把互相运动的部件焊成一个网格。
2. 同一台设备统一漆面和金属层次。大面倒角形成边缘反光，孔口应有内壁，曲面用连续截面。语义化命名，动作部件原点要在转轴上。密集小件避免过多重复网格。工艺管网用 HMI pipeRoute 连到具名端口，模型管仅表示设备内部机械结构。
3. 直接写小段 Python 调用 kit。不得复制函数库、读写文件、导出、启动进程、联网或清空场景。不要写 bpy.ops 视口操作。保留自由 bpy 建模，以下函数均返回 Blender 对象，除非另有说明。坐标和尺寸用三元组，轴用 'X','Y','Z' 或方向向量。所有名称全局唯一、短、稳定。材质名 steel（拉丝钢）、chrome、dark、rubber、aluminum、copper、blue、navy、ivory、orange、yellow、red、teal 或 #RRGGBB。不要画文字、灯光、背景地板或相机。

## kit 接口（位置参数依次传入，不要臆造参数）

- kit.box(name, center, size, mat='blue', bevel=0.012) 倒角实心板。kit.beam(name, a, b, width, depth, mat='steel') 矩形梁沿端点。
- kit.rod(name, a, b, radius, mat='steel', sides=32) 两端点间圆柱。kit.ring(name, center, outer, inner, length, axis='Z', mat='steel') 真通孔圆环，outer、inner 是半径。
- kit.lathe(name, center, profile, axis='Z', mat='steel', sides=48) 回转体，profile 是按截面轮廓排列的 [(轴向相对位置,半径),...]，首尾自动相连。实心两端半径置0，空心须沿内壁返回。不重复首点。kit.loft(name, center, sections, mat='blue') 变截面壳体，sections 为由低至高 [(相对z,全宽,全深,圆角半径),...]。
- kit.tube(name, points, radius, mat='steel', bend=0.08) 有圆滑弯头的实心线管，至少两个点。kit.flange(name, center, radius, axis='Z', mat='steel', bolts=8) 通孔法兰及紧固件。kit.bolts(name, center, radius, count, axis='Z', size=0.016, mat='chrome') 螺栓圈。kit.bearing(name, center, radius, axis='X') 轴承组合。
- kit.frame(name, center, size, width=0.06, mat='navy') 十二根边梁。kit.vent(name, center, width, height, rows=8, mat='dark') 正面百叶格栅。组合件返回所在父对象。kit.port(name, face, direction, dn) 真实外接端口中心、向外方向向量、整数公称口径，设备内部不标。kit.group(name, pivot, objects) 保持世界位置建立独立运动组。创建部件后再组合，不移动其他对象。
- 例：kit.tube("Feed", [(0,0,1),(0.6,0,1),(0.6,0,0.4)], 0.034, "copper")。只参考语法。没有 kit 注入时不可裸发调用。

## 交付与闭环

使用 python -B scripts/hmi.py scene-kit draft.py --out request.json 生成完整 code，检查摘要后走 hmi_scene3d 的 edit 与设计器脚本审核。该命令只组装，不执行。一次一台。支持可信本地批处理的宿主也可把同一 code 交给原生 Blender 导出驱动。审核失败停下，禁止越过审核直接执行模型代码。精修既有模型只操作所选部件，避免重新执行整套新建脚本。

用 inspect 的 preview=review 检查四视图。看灰模轮廓、悬空、遮挡、过曝、异轴和材质细节。查输出 GLB 里的实际材质、尺寸、端口、活动件和预算。视觉模型对照源图与上版，纯文本模型只使用可核实的检测报告，不能声称看过照片。针对最大问题改一轮，复测同一组机位。限定轮数，无改善保留原版。交付最终以 tn_app 运行画面为准。

## 可信离线导出与择优

宿主保留原生导出目录时，在副本上检查 output.glb、output.blend 和 result.json。仅从 GLB 重建四视图，不执行模型脚本。普通设计器会话没有导出目录时使用上面的 inspect，不猜测临时路径。

```text
python -B scripts/hmi.py scene-kit-review jobA --out qaA --blender "<Blender可执行文件>" --expect Rotor
python -B scripts/hmi.py scene-kit-review jobB --out qaB --blender "<Blender可执行文件>" --before qaA/review.json
```

- --expect 可重复，填实际运动组或关键网格名。可设 --triangles 约束实例化后的三角面预算。有同角度、纯底、完整正视图时，两轮均传 --front 文件 --designer 设计器程序。silhouette 只比较轮廓和宽高比，不能衡量材质及内部结构。
- 先看返回的 gaps。gapMm 是松散组到附近支承的包围盒间隙，Blender XYZ 毫米。核对连接意图、轴线和实际表面后再改，不能把运动间隙一律焊死。unseen 是四个方向抽样未命中的部件，内部件和细线可能正常。按名称一次读相关段落，合并修改后交给导出复查，不连续重读同一脚本。
- 同一设备同一基准比较。保留端口、轴心、关键部件和预算。retain 就保留原件，candidate 表示有可量化改善，仍须看四视图。review 表示需要排查，inspect 表示仍需目检。通常最多两轮，重复问题停下来报告缺失条件。不要拿被淘汰版本继续比较。
- 新工程用 scene-compose 的映射值 `{"blender":"jobB","review":"qaB/review.json"}`，相对映射文件定位。若保留 A 则将 blender 改为 jobA，仍用本次 qaB 的决定。自动核对胜出 GLB 摘要、可编辑源文件和管口。只移交几何与端口，点位、动作另行绑定。已发布工程仍走原 owner 的定点修改流程。
