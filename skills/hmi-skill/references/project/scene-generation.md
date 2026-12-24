# 从一句话、照片或清单制作三维场景

先看用户要展示什么、点哪里、哪一部分可以改。单件用当前场景和相机。展厅按参观路线排布，楼层按区域分开，管线按节点拆成分支。用户要现场数据时才接入采集。没有附件时按明确的目标设计可运行的演示，注明假定尺寸和演示数据。不要让运行依赖在线模型。

有清单但部分设备缺坐标时，可给 scene-create 加 `--clearance-m 1`，用清单的 widthM、depthM、yawDeg 或宽度米、厚度米、朝向角度计算旋转后占地，再为未定位的设备留出间隔。保留已有坐标。缺尺寸时只估算并报告 estimatedFootprints，固定坐标间的碰撞仍须核实。省略参数保持原网格。

## 环拍与摄影测量

用户要按照片还原真实外形时，先按清单编号分组。优先采用已提供的准确 CAD 导出件。对同一静止主体有 12 至 120 张不同、有连续重叠视野、同一相机同一焦距、保持横平的环拍时，用下列入口。普通少量照片走下一节，别把局部特写、不同机器或不同时间的活动部件拼成一圈。不需要逐张发送给语言模型。使用现场提供且获准读取的本地目录，不上传照片。

```text
python -B scripts/hmi.py scene-create 新场景 设备.xlsx --layout 布局.png --layout-width 18 --reconstruct --scan 采集/P01 --scan 采集/P02
```

- 每个 --scan 仅处理目录第一层 JPG、JPEG、PNG，目录名精确匹配设备编号，其次匹配型号。每个文件不超过 32 MiB，每组总计不超过 1536 MiB。表格中「宽度米」是设备水平长边实长，缺失则暂按 1 米标记待核。可选列「表面材质」填 paint、steel、brushed 或 mixed，分别为涂装、钢、拉丝、混合的近似 PBR 参数。需要不同尺度、表面时按编号分目录。相同编号的 --asset 优先，其次为显式 --scan，失败时回到原有图库和照片规则。需要可编辑的参数化备选时同时传入少量代表照与 --observations。
- 按环形多高度拍摄，先拍完整轮廓，再补充能看到管路内侧、支架连接和顶部的斜视角。保持曝光、光照稳定，避免移动背景、镜面高光、透明部件和运动。近景应兼有已拍到的相邻特征。无法确认的管口、口径、背部和内部不要推断为实测，缺少关键视角时集中列出补拍位置。需要独立旋转、绑定或改管径的零件请单列建模，扫描件按整体 GLB 实例编辑，不能自动分解成 CAD 零件。
- 在 scene-review.json 查看 objects[].photogrammetry 的 selected、registered、uniquePhotos、reprojectionPx、densePoints、objectPoints、textureCoverage、dimensionsM、groundRemoved、assumedScale 和 fallback。纹理覆盖按有非零 UV 的网格面积计，重投影误差按像素计，都不能表示还原百分比。检查正反面和俯视的实际渲染，特别是地面残留、孔洞、薄管断裂与反光。出现 captureFallback、unusedCapture 或 missingModel 必须说明，不能将备选报告为摄影测量成功。不要原样重复失败的任务。
- 仅生成时需要本地 NumPy 和 [COLMAP 4.2.1 Windows CUDA 版](https://github.com/colmap/colmap/releases/tag/4.2.1)。已验证 ZIP SHA256 为 e9c5cbd84c2ea986d2e970a2473fc2d2e6b34a2cdcf5d3df2765c319a63af881，安装目录为 %LOCALAPPDATA%/Touchnet/TN-HMI/tools/colmap-4.2.1，内部应有 bin/colmap.exe。仅使用用户批准的独立工具，不从工程运行程序或自动下载安装。使用本机临时工作区，每组处理时间上限约 30 分钟。运行端仅需工程和其中自含贴图的 GLB。

## 少照片的机械分件与缺顶处理

先由能看图的助手按下文生成 freeform 观察记录。脚本从这些观察和像素建模。尽量用一张主体清楚的全景、一张反方向斜视、一张端面或管汇特写。只有两张也可。相邻设备、背景工具、纸箱单独排除。单张按单件流程，别把同一照片裁成多张当作独立视角。

```text
python -B scripts/hmi.py scene-create 新场景 设备.xlsx 主视.jpg 侧后.jpg 端面.jpg --observations 观察.json --reconstruct --components
```

- 主视图以设备本身为坐标范围，先按轮廓拆出能独立移动、驱动或换色的部件，细梁、表盘座、阀门、管路分别命名。检查端面、截面厚度和前后位置。侧视图只标同一设备。重点检查顶部遮挡和底脚接触。不要从反光猜出管路。
- 多根水平圆筒在正面重叠时，先让视觉模型只核对端面数。确认后在主图的 `parts` 同级加 `"depthCopies":{"bar":2}`，bar 应为 roller 或 capsule，后、前为整排的总范围。每层一个键，2 至 8 根，整机展开后最多 64 个主件。最靠前的保留原键和连接，后排按 `bar_D2` 等编号，间距估计。未见的连接不复制。无端面依据时不加此字段。
- 对照 scene-check 内 best.png、angle.png（如有）与原图，复核层数、长度、支撑、遮挡及管路端面。让视觉模型只提差异，拒绝把相邻设备特征复制给主体。检查 scene-review.json 的 review、fit.history、fit.componentRoots。修改已有工程按[三维草稿](scene3d-draft.md)读 owner、revision 与 model.parts，移动或旋转 `Part_原键` 可带动所有子件，改色只改其目标子件。每条 PipeN 有独立根，移动管件后复查接口。保存后重新读回并核对其他根与子件。该模式只拆分 freeform 实体，不把扫描网格、CAD、图库或单图轮廓伪称为自动分件。
- 摄影测量缺顶时先检查顶视图。有证据表明该处封闭，再为该设备添加 `--closed-top 设备编号 0.20 0.42`，两数为本地水平长轴从最小到最大坐标的比例，只填确认的区段。整段确认才用 0 1。可按不同设备重复。仅适用于成功的原生 Survey 扫描或用 `--asset` 复用的未修改原生扫描 GLB，需要同一 NumPy 环境。失败或其他模型请移除该选项继续普通生成。不要封闭开口容器、货斗、料斗、露天机架或管孔。找不到两侧上缘时保留原网格。查看 topRepair、俯视及反面，补面是独立 InferredRoof 节点，颜色与曲率仅为推断。保留原扫描，撤回时从原件省略补顶选项生成新副本。

## 一次生成与本地深度重建

仅新建工程。用户给出照片、表格、布局或 CAD 导出件时，默认按此节完成，用户不必提供标注文件。用 scene-sources 读取清单，视觉模型只做一轮整体识别，按编号核对不同角度、可见部件、前后关系和材质，生成下文 freeform 观察文件。对同一零件的各视角 regions 使用同名键，按原图紧贴轮廓。相机用实际方向，斜拍全景标 oblique，特写标 detail，不混用其他型号。没有可靠视角的部分保留估算。不传客户照片到外部服务。

```text
python -B scripts/hmi.py scene-create 新场景 设备.xlsx 正视.jpg 左前.jpg --layout 布局.png --layout-width 18 --observations 观察.json --reconstruct
```

- 若有用户提供的模型，每个文件加一次 --asset 设备编号.glb 或 --asset 型号.stl。按编号优先、型号次之精确匹配，不扫描磁盘。GLB 必须自包含，保留原网格和材质，实例可编辑。STL 限二进制、Z 朝上、毫米制、最多五万三角面，转成单个可编辑 mesh。检查原点、比例与朝向。没有对应文件时优先使用明确指定的 galleryCode 或清单型号与图库编码完全一致的资源，不凭相似名称替换已识别的照片。
- 只有按编号或型号命名的正面照（A.jpg 或 A_front.jpg）和可选 A_side.jpg 时可省略观察文件。需要多部件可编辑模型时用多视图 freeform。无资料时按原规则做演示，列出 missingModel。用图时不混用用户已有工程。
- 多视图自由建模先执行下节的 scene-iteration --check-only 预检，修正明显的分离、管口回折和不合理遮挡。预检不带 --reconstruct 或 --asset。最多两次修正。正式生成仅运行上面的 scene-create 一次，不再自动启动 scene-iteration 循环。--reconstruct 与 --refine-rounds、--prior-review 互斥。
- 工具保留参数化基线。最多各试一次原生配准与深度融合。深度模型对各视图推断相对深度，按同名框、相机和部件尺寸在局部三维体积内融合，提取可编辑网格；只处理有充分图像信息的实体盒体，管口、导轨、开口和回转件优先保留机械构造。单件轮廓模式可使用正侧面剪影约束。背面、尺度和孔洞不具备测绘精度。若图像不适用、未配置后端、边缘偏差没有改善或检查退步，沿用较好的原生版本。勿将分数当相似率。
- 读取 scene-review.json 的 objects[].fit.history、selected、reconstruction、review 和 unusedPhotos；单图记录在对象 reconstruction。查看 scene-check 对应目录下的 best.png、对照图与原图，检查轮廓、轮毂、配管、材质及空间关系。只能报告实际采纳的几何，最终以页面 automation.models 和 GLB 为准。需要继续按用户意见局部修改时保留已选网格和人工编辑。
- 可选生成后端使用当前 Python 的 numpy、onnxruntime 和本机 %LOCALAPPDATA%/Touchnet/TN-HMI/models/depth-anything-v2-small.onnx。仅接受 [固定权重](https://huggingface.co/onnx-community/depth-anything-v2-small/blob/4472b7362082ad9968fee890ca0f1e5aca36b93d/onnx/model.onnx)，SHA256 为 afb6a5c28f3b6bf1618c6e43f02073ef9dfdc70e937502d51603e57b0a1df10c。工具不联网、不安装环境、不从工程加载推理模型；运行端无需模型。未配置时说明降级。

## 多视图自主精修

按设备分别对照原图与两版渲染。先找看得见的差异，再读 regressions。retained 是历轮已接受的版本。edgeDistance 是固定裁切和视角的边缘距离，越小越好，不能当成相似率。综合距离变大、任一有实拍的单视角距离恶化超过 5%、增加分离组或管口与开口告警、离地偏差增加超过 3 毫米时，自动保留旧版。仍允许基于 candidate 继续试改，修改仅作用于 pick 指定的那一版。即使指标改善，缺失关键零件、反光不符、姿态退步也要主动选 retained。每轮实际选择见下一目录的 selection.json，交付以 selected 为准。

按实拍反光和涂装分区，在 parts 同层给 materials 字典，例如 {"tank":"brushed","drive":"paint","seal":"rubber"}。仅用真实部件键，值限 steel、stainless、brushed、aluminum、copper、brass、paint、rubber、chrome。颜色仍写在 parts 第八项，不把高光白斑画进底色。精修按键增改 materials，删除零件时同名材质也设为 null。金属度和粗糙度为近似值，不代表合金鉴定或真实拉丝纹。

正对观察者的带轮辐手轮可用 handwheel，含开孔轮圈、轮辐、轴毂和偏心握把。管路第八项还可用 union 表示带螺母的活接，第九项可填上述材质名表示管身。例如 ["tank","top","pump","right",2,"#A9B2B7",[[25,6,40],[88,6,40],[88,72,40]],"union","stainless"]。活接或指定材质的折线路径在有空间时会留出直管出头。依据多视图辨别前后跨越、接管、支路和阀体，按可见节点分段，不能把投影交叉当三通。只在可见时添加接头或手轮。

先在本轮 scene-iteration 原命令末尾追加 --check-only，沿用同一个未创建的目标目录。首轮和每次精修的回复都先检查。返回 checks 是按标注估算的几何关系，不生成工程、不调渲染器。逐台检查 lowestYmm、groups、separations、portWarnings、openingWarnings。存在有证据的悬空、穿插、管口朝向或遮挡问题时，按原图自行修订本轮新增的观察文件或回复并复查，最多三次。不要改历史轮次。确认后去掉 --check-only，仍须实际渲染、对照照片并比较前后版，特别注意渲染后自动微调可能带来的新偏差。

对照 check.hiddenLandmarks 复核正视实拍中已标记却可能被实体挡住的零件。partial=true 表示中段被横向或纵向遮断，frontOffsetMm 是遮挡物前脸超出该部件前脸的估计毫米数。比较实拍中的连续长边与交叉处的遮挡先后，优先修正整体前后关系，再修饰附件。深度按后小前大填写。即使 groups=1，面板、手轮、主轴也可能被立柱或外壳遮住。结合侧照片判断具体由哪一件往前或向后调整，勿把所有部件移到最前。该提示只检查接近平视正面的实心盒体投影，不作为自动否决条件。

遇到 check.openingWarnings，核对 possibleCover 指向的实体是否挡住了开口中心。端面 end=100 为正向口，0 为反向口。保留实拍确实闭合的盖板。实拍敞口时，口沿可用曲面末端截面或同轴贯通件，不能用实心板遮孔。包围盒只能提示可能遮挡，需要同时查看俯视或斜向渲染。

检查 check.portWarnings 中的管段序号及端口，说明管路可能斜穿端面或回折。对照原图复核出口方向，优先修正面名或增加合理折点。提示只作几何检查，不能代替实拍。最终选版要对比前版，避免重新引入脱离、管路回折或遮住开口。

优先还原可见空腔和负空间。凹腔用 cup（开口向上）、cupX（向右）、cupZ（向前）。贯通件用 duct、ductX、ductZ。它们与 loft 同用 profiles 截面格式，自动形成有厚度的内壁和口沿，cup 有内底，duct 两端贯通。观察截面在不同高度的收口、圆肩、偏心和投影。口部不能用实心圆盘挡住。照片有不同姿态时只建一个自洽状态，优先展现可见的内部，其他状态只作 detail。给主图明确的 camera=[水平角,俯视角]，水平角 -180 至 180 度，俯视角 0 至 90 度。平视为 0，从上方看为正数。仰拍特写用 detail 并省略 camera，不把负角度强行取绝对值。

弯管或有中间支点的管路，在六项 links 行末可追加第七项折点列表，最多 8 个 [右,下,前]，坐标是相对整机的 0 到 100 百分数。沿真实走向依次列出，程序自动倒圆角。端点由两部件面中心计算，不重复列入折点。第一段和最后一段尽量沿接口法线，避免折返、穿入实体和短于管径。第八项可选 "flange"（带螺栓的双端法兰）或 "sleeve"（套接），没有折点时第七项填 []。仅见到法兰时才用 flange。独立机械件可用 flange、coupling、motor、volute 及 turned 系列，按照片保留同轴关系和环形间隙。每轮分别核对开口是否通透、管线走向和接头是否落在正确的面，先消除悬空、封口和穿插，再评估轮廓与颜色。

links 只用于可见管路，支撑接触、罐脚和直接连接的壳体用部件本身表达。两端必须向外，端口距离大于半个管径。遇到端口过近时，根据错误里的设备编号、links 下标与面名回看原图，纠正端点或取消无依据的连接，不要靠缩细管径绕过检查。首轮修正观察文件，后续只更改本轮回复。

用户要求按照片还原时，当前模型完成看图、建模、找差异、修改、复选和交付。具备看图能力且有正式设计器时默认执行本节，普通快速建模仍可用 scene-create。每台独立编号、至少两张图，按下文 freeform 规范生成一次 seed.json。工作目录放在工程外。先读清单、所有照片和布局，核对编号。下例为同一轮次链，每轮都用原始输入和新的输出目录。

```text
python -B scripts/hmi.py scene-iteration r0 设备.xlsx a.jpg b.jpg --observations seed.json
python -B scripts/hmi.py scene-iteration r1 设备.xlsx a.jpg b.jpg --observations seed.json --previous r0 --reply reply0.json
python -B scripts/hmi.py scene-iteration r2 设备.xlsx a.jpg b.jpg --observations seed.json --previous r1 --reply reply1.json
python -B scripts/hmi.py scene-iteration final 设备.xlsx a.jpg b.jpg --observations seed.json --previous r2 --reply reply2.json --finish
python -B scripts/hmi.py scene-review final/project/project.tnp
```

有布局时每步追加同样的 --layout 文件和已知的 --layout-width 米数。每次读取返回的 request.json。逐台 read_image 看 photos 原图与所有 candidate.frames、retained.frames（相对本轮目录，依次对应 primary 和可选 second）。不要根据文件大小、部件数或边缘分数选版。先对比轮廓、空隙与朝向，再查曲面转折、机械连接、落地支撑和被遮挡部分。挑证据充分的一版为起点，退步选 retained。不要凭空补内部零件。

有 inspectionCamera 时第二帧是额外斜向检查图，没有匹配照片，不参与打分。检查前后层次、偏心量、曲面是否穿插、支架是否接触。与原图对比时分清视角差异与实际缺陷，检查图不能充当实拍证据。每轮对照 check 中的离地和分组情况逐处复核，勿凭包围盒相交判断真实接触。

直接写下一步的 JSON。ticket 原样返回，objects 必须覆盖所有编号。每台 pick 填 candidate 或存在的 retained，photos 只列提供依据的该机原图，finding 写出具体差异和选择依据。只给需增改的 parts、profiles、materials 同名项，删除用 null 且不能删已框选键，links 如需调整则给完整新列表。每个修改的 parts 行都要给齐 8 项，即使只调深度也要复制所选版本的第 8 项颜色。提交前逐台检查行长、颜色和曲面同名 profiles，修正格式错误时沿用本轮看图结论。不要重写未变几何。确认发现缺件时实际新增独立可编辑部件，不能只改色、平移或加说明。每轮至少有一台发生真实改变，否则直接复选结束。

```json
{"ticket":"原样复制","objects":{"K1":{"pick":"candidate","photos":["a.jpg"],"finding":"原图与渲染的可见差异和修改理由","parts":{"partName":["box",10,5,30,15,20,80,"#415060"]}}}}
```

看每版 check。lowestYmm 是最低点相对地面的毫米数，groups 是按 3 毫米容差得到的包围盒连通组数。separations 最多列 8 对疑似脱离的零件和间隙，双下划线前是原始部件键。核对前后深度和相接面。能从实拍确认的悬空、穿地或断开的连接应主动纠正，再看重渲染结果。有意分开的物体保持分离。包围盒重叠不能证明接触，估算尺寸不能作为装配公差。

默认两轮有实质改动的精修，仍有可核实的明显问题时继续，最多四轮。每次只处理上轮未解决或新发现的问题。结束时用 --finish 且每台仅给 pick、photos、finding。工具核对成品与选中模型的 GLB 散列。中断后从最近成功目录的 request.json 继续，只重试失败步骤。收到 next=done 后，核对工程、assembly-check.json 和成品渲染，报告估计部分。不以初稿或计划作为完成。下文 scene-create 单次对照供诊断使用，不需要再跑一遍。

## 整理资料和定位

区分平面图、透视照片、结构图和手册。以编号、楼层、区域和共同参照核对同一物体。记录可见轮廓、可拆部件、遮挡和未知尺寸。布局定位用 scene-sources 读取清单和结构化观察结果。可省略表格或图片。手册读数按[采集指南](acquisition.md)单独核对。

## 从附件直接生成可编辑工程

用户交来 Excel、布局和几张现场照时，先由 AI 阅读附件，找出设备编号、同一台的不同视角、局部遮挡、平面参照与尺寸。无需用户制作 JSON 或 GLB。清单支持 XLSX、CSV，可先运行 `scene-sources` 查看少量行。全景里有多台机器时，为可识别的每台分别框选；没有看图能力时不要声称已识别。只在新目录生成，现有工程的局部修改保留手工编辑。

```text
python -B scripts/hmi.py scene-create 展厅工程 设备.xlsx 现场.jpg 侧面.jpg --layout 布局.png --layout-width 18 --observations 观察.json --title 展厅
```

命令的布局、已知图宽（米）、照片、观察文件都可省略。独立技能用 `--designer` 指定可信的本机设计器。指定图库编号优先，显式照片或唯一图像框可用来制作非标件。其余按型号、名称、类型匹配已安装图库的唯一条目，再按设备编号、型号或名称与照片文件主名匹配。照片只能引用命令行明确传入的文件名。可选字段为 图库编号、照片、侧面照、宽度米、厚度米、朝向角度。用户不需要多填字段，AI 从有证据的资料中补充即可。

AI 需要关联无规则文件名、多物体现场照或带编号的布局时，在临时目录写观察文件。下面两张图里的 P01 对应同一行。box 为旋正原图左、上、右、下的 0 至 1 比例，保留一圈背景。布局优先使用实测坐标。像素标定时用 pixel 和 calibration，见下文。低置信度、编号不明的对象不要强行合并。

同机多角度工业实拍优先逐图观察。每个文件单独一个 images 元素，相同设备重复用清单 id，同一台用相同 assembly。每张照片填写 view（front 正面、side 侧面、rear 背面、oblique 斜视、detail 局部）、主体 box 及 regions。仅框可见部件，每个区域用**整张原图**归一化的 [左,上,右,下]，不要将多角度透视图填作正交侧照。布局图仅填 id 和 box。

### 自由拆件，适合任意设备的多视图精细建模

**先核对布局编号**。有编号的布局图必须在 images 中单列一项，如 `{"image":"layout.png","objects":[{"id":"K1","box":[0.2,0.1,0.5,0.4]}]}`。覆盖图中已识别的每台设备，不能假定 Excel 行序对应布局顺序。生成后检查 inferredPositions，有编号却出现 provisionalPlanOrder 时先纠正观察文件。

要求高相似度或没有适合的类别时用 assembly="freeform"。先逐图核对同一设备，选主体最完整、最能体现轮廓的一面作为 front，其余视角只补充证据。每台 2 至 12 张图。在主图的对象上仅写一次 parts 字典，综合所有视角设计最多 64 个部件，使用英文短名（字母开头，仅字母、数字、下划线，最多 39 字符）。其他图同编号，不重复 parts。

parts 的值固定为 [形状,左,上,右,下,后,前,"#RRGGBB"]。六个数字为**整台设备校正透视后**的 0 至 100 百分数，向右、向下、向观察者递增，各边差至少 0.1。贴地的底端为100。主体留空处不要填实。按实拍保留真实配色、相接面、厚度和相对间距，兼顾背面，不能把不同开合状态的部件重叠堆放。尺寸由清单的宽度米、高度米、厚度米确定。无实测尺寸时明确标注估算。

形状仅选 box 方块、frame 空心框、grid 网罩、door 柜门、vent 百叶、console 正面仪表板、disc 单轮盘、wheel 沿深度前后对称的一对轮、pair 前后对称的两个方件、rail 前后两条横杆、roller 横向圆柱、post 竖圆柱、light 正面按钮、tube 空心管朝前、up 左下到右上斜撑、down 左上到右下斜撑。wheel 和 pair 的后前范围须覆盖整对。按实物补轮轴、支柱、把手、踏板、灯具、门缝、支架等，细杆实际宽度受深度约束。

每张照片仍须有 regions 字典，用非空的 parts 键子集。只标确实看清的部件，使用**整张照片 0 至 1** 的边框，允许同一部件在多张图重复。front 和 rear 约束横向、side 约束深度（图右朝设备正面），用紧贴整机的 box。斜视、残缺角度用 oblique 或 detail 提供取色和面板细节，console 特写可提取独立按键。留意镜像、遮挡、错框及材质反光。

```json
{"images":[{"image":"a.jpg","objects":[{"id":"K1","assembly":"freeform","view":"front","box":[0,0,1,1],"parts":{"body":["box",0,0,100,100,0,94,"#414854"],"pad":["console",10,8,45,31,94,100,"#87909F"]},"regions":{"body":[0,0,1,1],"pad":[0.1,0.08,0.45,0.31]}}]},{"image":"b.jpg","objects":[{"id":"K1","assembly":"freeform","view":"detail","box":[0,0,1,1],"regions":{"pad":[0.05,0.04,0.95,0.94]}}]}]}
```

#### 曲面、连接与渲染反馈

曲面沿主轴选截面。轴对称用 turned、turnedX、turnedZ，分别从底向顶、左向右、后向前。非等比例变化或偏心过渡用 loft、loftX、loftZ，同样顺序。每个 loft、cup、duct 在 profiles 同名键给 2 至 16 行 [进度,直径U,直径V]，偏心可追加中心U、中心V。均为该部件包围盒内的百分数，进度从 0 严增至 100，两直径大于 0，默认中心为 50、50，截面不得越界。U/V 方向依次为右/前、上/前、右/上。例 `[[0,42,36],[35,96,84],[80,78,60,58,46],[100,62,44]]`。两段端面之间默认直线过渡。曲面至少给三个截面，依实拍在肩部、收口、转折处取样，逐轮改截面和前后界，替换成普通形状时对应 profile 置 null。

斜视全景尽量选至少四个横向分散、可见边界清晰的同名部件，工具用一致的投影偏移校正画面偏差。正视圆柱与竖直回转体的投影按椭圆截面估计。遮挡、透视和未知焦距会引入偏差，勿把估算深度当作实测。不同状态和特写只用 detail 补充观察。

对多角度实拍要求精修时，默认完成以下闭环，用户无需手工准备观察文件或逐轮确认。先核对轴向。主图即使是设备的侧面，只要用于建立模型的左右轴就标 front。主图用 front 或 oblique，box 紧贴设备，不含底下的木箱、托盘或其他设备。camera=[水平角,俯视角] 单位度，默认 [0,0]。从设备右前方向下看用正水平角和正高度角，左前方为负水平角。view=side 专指与主图近似垂直且从左到右对应模型由后到前的照片。斜视全图用 oblique 和估算 camera，水平角绝对值 25 至 78 且俯视角不超过 30 时，近似投影补充深度证据。只给特写时不能反推全长。无法标定时明确深度是估算值。

parts 支持 vessel 直立圆罐、capsule 横置圆罐、hopper 锥斗、motor 横向电机、flange 朝前法兰、coupling 横向联轴器、volute 朝前泵壳。根据实际照片选用。曲率变化明显的竖直回转件用 turned，在包含 parts 的对象上加 profiles 字典，通过同名键给出 2 至 32 个从底向顶的 [高度百分数,半径百分数]，高度从 0 严格递增到 100。管线在同一对象的 links 数组内给出，每条为 [部件名,面,部件名,面,管径百分数,颜色]，面用 left/right/top/bottom/front/back，管径取整机最短尺寸的 0.1 至 15%，管路随锚点重算。端点不要重合或相向穿过实体。例子为对象内的字段片段。

```json
{"profiles":{"shell":[[0,26],[7,80],[16,100],[90,100],[97,75],[100,18]]},"links":[["shell","bottom","valve","left",3,"#959FA4"]]}
```

1. 在正式 Windows 设计器用 scene-create 生成到新目录 Draft，加 --refine-rounds 2。只对 freeform 运行离屏渲染，每台依次构建，预留足够超时。每轮按主图边缘修正少量几何参数，误差没有下降则保留前一版。限制 1 至 4 轮，普通快速建模省略此参数。
2. 查看 Draft/scene-review.json 中每台的 fit.reference、fit.directory 和 selected，逐台 read_image 对照原照与 Draft/<fit.directory>/best.png。若有 angleReference，同时比较对应照片与 angle.png。后方斜拍水平角绝对值用 102 至 155 度，多个共同部件顺序明显反转时可自动纠正锐角。完整斜拍图有至少三个共用部件、与主图有明显角差且框未贴边时，额外选取一张，主图占 70%，斜拍占 30%。检查外形、曲率、方向、接口接触和遮挡。边缘误差越小越好，仅表示归一化到 64×64 的双向边缘距离，不能作为相似度百分数。
3. 若需要修正，用保存的 views 中选中的 parts/profiles/links 制作改进观察副本。只改这些几何字段，保持原有照片、主图、camera、box、regions、清单和布局相同，不删已标注的键。在原命令改用新输出目录和新观察文件，附加 --prior-review Draft/scene-review.json --refine-rounds 1。工具会逐台重渲染旧版、AI 方案与微调版本，自动保留误差较低者。再次看图，连续没有改善或达到约定轮数就停止。不要覆盖或清理任何已有工程。
4. **独立视觉复核**。若 action=agent 的修改因边缘分数落选，必须再用 read_image 逐台看原照、起点与提案的 frame 和已有的 angleFrame。不要只看 best.png。先不参考分数，比对能在照片中指出的外形、开口、连接走向、支撑接地、材质与遮挡。注意底座、包装和车间背景可能影响评分。没有明确证据就保留自动选择。若两视角支持的关键细节被误删，记录设备号、照片和依据，单独保留评分记录。
5. 若需恢复有证据的细节，用临时脚本复制完整观察文件，按 id 和主照片匹配，普通设备取最新 scene-review.json 中胜出的 views，视觉复核选中的提案取相应输入观察，只移植 parts、links 和 profiles，缺失的可选字段不沿用。布局、编号、相机、区域和尺寸保持原样。用新目录、不加 --prior-review、加 --refine-rounds 1 重新生成一次并看图。不要覆盖原结果、篡改得分或把视觉选择称为分数提升。不反复重启复核。
6. 最后必须实际运行 scene-review 新目录/project.tnp，并核对全部 fit 和 GLB。只写出观察文件不算完成。每个生成工程的 scene-check 是比对记录，交付时可单独留存。运行时不依赖模型或照片。

用 wheel 时整对横跨前后，底边统一为 100，车身缩进以免挡轮。面板、拉手、轮盘比承载面略向前。封闭设备留出背板和侧板。车架、导轨和双叉等留空处用 pair 或 frame。不要把标牌、文字、贴纸画成大块实心色板。

完成后用 scene-review 核对。对照 scene-review.json 中 views 的部件、实际取色、面板细节和原图。仅用于外观近似，检查轮廓、层次、悬空和遮挡后再交付。若有运行截图，按同一方向逐台对比。优先修正坐标轴、部件比例和连接，再微调附件与颜色。保留旧工程，修改观察记录并重新生成到新目录。对于需要快速搭建的三类常见设备，可选用下列简化结构。

- mill 立式加工中心用 body 罩壳、base 底座、tower 主轴塔、opening 加工口、panel 操作台、window 侧窗、cabinet 后柜、auger 排屑机。
- robot 关节机械臂用 base 底座、link 下臂、elbow 肘、arm 前臂、wrist 腕、motor 电机端盖、hose 线缆。尽量同图标腕和前臂。
- press 卧式压铸机用 base 床身、platen 模板、bars 拉杆、ram 活塞杆、tank 蓄能器、bridge 顶架、hose 软管。

区分伸出端腕部、肘关节、末端法兰。照片若只拍到机械臂上半部，不要把肘填作底座。仅将机身侧面透光板标为 window，正面操作屏归 panel。取色时贴近部件表面选框，避开背景和反光。Excel 直接交给 scene-sources，图片才用读图工具。生成后单独运行 `python -B scripts/hmi.py scene-review 工程目录/project.tnp`，再读取工程目录里的 scene-review.json。

多视角最小示例（每台 2 至 12 张不同照片）

```json
{"images":[{"image":"a.jpg","objects":[{"id":"R1","assembly":"robot","view":"side","box":[0,0,1,1],"regions":{"arm":[0.3,0.1,0.8,0.3],"wrist":[0.1,0.1,0.3,0.3]}}]},{"image":"b.jpg","objects":[{"id":"R1","assembly":"robot","view":"rear","box":[0,0,1,1],"regions":{"motor":[0.2,0.1,0.4,0.3]}}]}]}
```

清单可提供宽度米、高度米、厚度米。显式图库编号、指定主照片优先。检查 scene-review.json 中 origin 为 multiview、views 的原图和区域、unusedPhotos 及位置。estimatedAssembly 表示用局部取色、可见比例和类别结构生成可编辑近似件，assumedDimensions 表示估算尺寸。局部图只提供部件与颜色。检查主视角和背面，不承诺扫描精度或隐蔽结构。其他物体仍走下面的普通照片流程。

```json
{"images":[{"image":"现场.jpg","objects":[{"id":"P01","box":[0.08,0.1,0.48,0.92],"features":[{"kind":"dial","box":[0.21,0.35,0.33,0.52]}]}]},{"image":"布局.png","objects":[{"id":"P01","box":[0.1,0.2,0.3,0.4]}]}]}
```

单台居中且四周有留白时用整图框 [0,0,1,1]。对照 Excel 和图中编号记录布局，禁止按文件名排序配对。布局框内只有一个矩形标记时按其中心定位。对正面图用 features 补充清楚可见的部件，每张最多 48 个。kind 限 dial 旋钮、display 屏幕、port 圆形插孔、button 圆按钮、indicator 指示灯、panel 面板。部件框始终按**旋正整图**归一化，即便主体有裁剪也不要换算为局部比例。检查框中心落在主体上。回转体、凹框、双视图不用 features。发现 checkFeatures 表示部分建议未采用，检查原图与预览。多次出现的浅色块、接口和旋钮的几何识别只供外观参考，不代表实际接线或交互。

原生流程生成分区页面、可编辑地坪、场景总览与布局核对视角。工作台可移动每台设备，照片模型和基础图库模型还能分别修改部件。工业 GLB 保留原有节点，不能承诺每个节点都有参数化草图。未提供绑定的场景不产生真实通信。检查返回的 review、placeholders、inferredPositions 和 unusedPhotos。scene-review.json 按设备记载来源、页面、位置、产品关联及待确认项。空缺保留橙色“待补模型”。无标注平面图仅在独立矩形数量吻合且没有任何已知位置时按阅读顺序试排，标记 provisionalPlanOrder。无比例时标记 assumedPlanScale。无法匹配则用 gridPosition 补排。均不得当作现场定位结果。

用 `scene-review` 检查工程，能做离屏验证时检查总览和重点单件的图像、保存重开和打包运行。向用户交付工程及预览图，集中说明需要核对的项。若照片生成只是粗糙轮廓，先尝试单件框选、补用明确的侧视图或改选图库，不能仅以编译通过判定相似。

## 由实物照片生成可编辑单件

有合适的图库模型先复用。缺模型时用授权原图本地识别。安装版自动定位设计器，独立技能用 `--designer` 指定可信的新版程序。只生成新资产目录，无需新建工程。输入为 JPEG、PNG、BMP 或静态 WebP，单图不超过 32 MiB、8000 万像素、单边 16000 像素。优先选主体居中、留出背景的正面照片。彩色直立瓶身有足够的侧壁和收肩证据时生成 rotationalBody，按可见直径估算厚度。请核对直径、软管、顶部附件和遮挡部分。

```text
python -B scripts/hmi.py scene-photo front.jpg models/P1 --width 1.2 --side side.jpg
python -B scripts/hmi.py scene-photo sample.png models/P2 --crop 0.1 0.1 0.85 0.9 --depth 0.35
```

裁剪顺序为左、上、右、下，使用旋正后的图片比例。尺寸单位为米。单张图通常按主体轮廓拉伸，平面嵌件按色块拆分。当四边和内部阴影支持凹腔时，先做透视校正，再生成独立边框、凹底、槽口与可辨认的加强结构。recessedFrame 属于明暗推断，需对照原图核对。侧面照应直立且画面右边朝向正面，双视图按高度合并轮廓。未知宽度暂按 1 米，单张正面照的未知厚度暂按宽度的 30%，凹框暂按 7.5%，识别出的屏框暂按 14%。staticScreen 表示从颜色分区估算的静态外观，没有数据绑定，不能当作实时画面。请核对 recognition.json 的 box、dimensions 和 review。背景复杂、多个主体、裁切或透视时先检查轮廓，必要时裁剪重试。不能据此认定型号、背面结构、现场尺寸或通信参数。

使用映射 `{"P1":{"photo":"models/P1","linked":true}}` 保留原生部件，也可单独使用 model.glb。组装时校验 parts.json 和 GLB 摘要。原图与绝对路径均不写入工程。改动部件后用设计器重新生成资源。

```json
{"images":[{"image":"F1.png","area":"一层","calibration":{"anchors":[{"pixel":[0,0],"xz":[10,20]},{"pixel":[100,0],"xz":[10,30]},{"pixel":[0,100],"xz":[0,20]}],"tolerance":0.1},"objects":[{"id":"007","name":"展台","model":"P1","pixel":[35,40],"box":[10,20,60,70],"confidence":0.91}]}]}
```

平面图前两个不同参照点确定等比缩放、旋转和平移。其余点独立核验，误差单位为米。已知轴向比例也可使用 `{"origin":[0,0],"scale":[0.01,-0.01],"offset":[0,0]}`。透视照片、比例不明或残差超限时暂不采信推算位置。场景采用米和 Y 向上，地面为 XZ。图中置信值只描述观察来源。

```text
python scripts/hmi.py scene-sources list.xlsx observations.json --out inventory.json
python scripts/hmi.py scene-sources --previous inventory.json --detail --offset 0 --limit 10
python scripts/hmi.py scene-sources revised.csv observations.json --previous inventory.json --out next.json
```

可用编号、名称、区域、型号、数量、产品、工序等列，前导零用文本保存。工作文件在工程外。保存完整清单，按 nextOffset 翻页。重导时提交全套来源，沿用 objectId，人工调整的字段优先。检查 review、conflicts 和 evidence，未再出现的对象不直接删除。缺项合并说明，已确定的部分继续。

## 从外观到可编辑部件

优先检索系统三维图库和用户素材。缺模型时在[设计器草稿](scene3d-draft.md)用 hmi_scene3d 的 code 建模，先大轮廓和首个视角，再补细节。以下为内置受限建模接口示例，须确认宿主支持。局部坐标用米、Z 向上、欧拉弧度。silhouette 直接接收左上原点、纵轴向下的图像轮廓点，自动翻转并按宽高拟合。厚度和背面不可从单张照片确定，要注明估算。

```python
import bpy
h = bpy.ops.hmi
h.pedestal(name="Base", width=1.2, depth=.8, height=.8)
h.silhouette(name="Panel", points=[(0,0),(100,0),(90,80),(10,80)], width=1, height=.8, depth=.1, location=(0,0,.8))
h.handle(name="Grip", span=.3, reach=.06, radius=.012, location=(0,-.05,1.2))
```

按需选用 `h.stairs(name="S",steps=8,width=1.2,tread=.28,rise=.17,railing=True)`、`h.railing(name="R",length=3,height=1,posts=4,radius=.025)`、`h.wall(name="W",width=5,height=3,thickness=.2,openings=[("door",-1,0,.9,2.1)],frame=.04)`、`h.pipe(name="L",points=[(0,0,0),(0,0,1),(1,0,1)],radius=.04)`。墙洞参数依次为名称、中心 X、底部 Z、宽、高。每个组合有独立父节点。inspect 获取实际子部件名后再编辑。只改一个 linked 实例按 localParts 规则操作。检查侧后方、轴心、动作和绑定，留一张未参与生成的照片核对。无内部资料时不虚构内部结构。

## 独立新建与验收

复用已保存的参数化对象时，可在映射文件中写 `{"P1":{"page":"sample/pages/show.tui","control":"scene3d1","owner":"display","linked":true}}`。源工程须在映射文件所在目录内。按实际控件和实例 ID 定位。复用当前可见几何与原生部件，不复制动作、脚本、点位或原组关系。linked 默认为 false，开启后同一页使用该模板的副本共享后续部件编辑。只改一件时用 localParts，或在材质对话框勾选“仅修改当前实例”。同一页若存在不同功能的同型号设备，先核对联动范围。

需要对比历史记录和假设情景时，按[版本核对与离线回放](scene-replay.md)处理，缺少现场证据的时段保留未知。

已有工程只按[已保存场景](scene3d-saved.md)修改目标，保留未保存草稿。独立新建先准备自包含 GLB 和映射文件，例如 `{"P1":"models/pedestal.glb"}`，路径相对映射所在目录。按 objectId、型号、类别依次查找。缺模型先补建，避免用无关模型替代。仅导入 GLB 不会生成可参数化编辑的部件历史。

```text
python scripts/hmi.py scene-compose inventory.json models.json new-project --page-size 300 --spacing 4
python scripts/hmi.py scene-compose inventory.json models.json heavy-project --triangle-budget 1500000 --asset-mib 64
python scripts/hmi.py check new-project
python scripts/hmi.py scene-review new-project
python scripts/hmi.py scene-review after --before before --only-object home/scene3d1/OBJECT_ID
```

复杂模型按目标设备实测选择预算。三角面按实例叠加，GLB 字节按页内内容去重，继续遵守每页实例上限。单个模型超预算时先减面或调整预算。peakAssetBytes 是压缩前的 GLB 文件大小合计，不代表显存占用。未启用面数预算时 peakTriangles 为空。

scene-review 每一节按 --offset 和 --limit 分页，按 nextOffset 继续查。对象和锁定对象仅列样本，以 objectCount 和 lockedObjectCount 为准。范围和错误判定覆盖所有页。

只生成新目录，按区分页，每页最多 512 个对象。未定位项用估算网格，检查 inferredPositions、尺寸、碰撞、相机和导航。清单关联不会自行开通采集。需要历史、报警、脚本或交互时按用户目标另外编排。用实际对象 ID 替换 OBJECT_ID。对比检查会报告范围外改动和保护项，先核实后再交付。脚本成功只说明文件检查通过。分别记录草稿预览、保存重开和断开 AI 的运行结果。验证首尾区返回、关键对象可选、交互与绑定独立及整轮撤销。中断后按版本和已保存 ID 续作，禁止重复追加。
