# SVG、图片动画与图片状态运行语义

本页只解释控件层，不替代图库资源目录、图片选项与物理资源部署说明。

图片初值、单 SVG 值绑定、多状态反馈和图示数据的入口见[图片和图表数据绑定规范](picture-data-binding.md)。

## SVG 内联数据

svg 的 `svg_cont` 是 SVG XML 文本，不是文件名、Base64 或 JavaScript。非空时图片运行器优先把它作为图像字节，使用 `svgColors` 做替色后走 SVG 渲染。`fillColor` 是整图染色相关控制，不等于修改任意 XML 节点属性；svgColors 的成员按真实替色结构生成，不能凭名称写任意 `{id,color}`。

```json
{"svg_cont":"<svg xmlns=\"http://www.w3.org/2000/svg\" width=\"80\" height=\"40\" viewBox=\"0 0 80 40\"><rect width=\"80\" height=\"40\" fill=\"#2563EB\"/></svg>","fitMode":"contain","svgColors":[]}
```

正确：内联 XML 加有效 viewBox。错误：`svg_cont:"assets/pump.svg"` 不是读取文件的契约。SVG 内部脚本、SMIL 或外链字体不由此获得浏览器执行能力；此例仅静态图形。

## Lua 按钮切换已有图片状态

已有 `picture` 的主值可直接用 `ui:get(id)` 读取、`ui:set(id, stateValueString)` 更新，后者返回 bool。
状态值来自所选完整 preset 的 `imageStates[].value`，不是状态数组下标或图片文件名；不需要寻找
`nextState`、`picture.next` 或遍历全部 Lua/图片目录，也不需要用 JSON 对象接口改写整个 `imageStates`。
参数化模板见 [Lua任务助手](../project/lua-tasks.md) 的 `cycle-picture-state`：查当前值在完整列表中的位置，
写入下一条的真实 value，再读回核对。至少两条现有、可区分的状态才能验证切换；单态图不补造多态。
`ui:set(id, "xxx.svg")` 会走替换图片来源的分支，不能用它冒充状态切换；原短名和全部 typed 选项保持在原 preset。
已有读绑定、动画或其它状态源可能随后覆盖手动显示，先核对实际需求与来源，不为测试通过擅自删除原绑定。
接受赋值/读回正确与实际图片显示是不同证据，仍须真实点击并看运行图。此操作只更新控件，不等于写PLC。

## picture 帧动画

字段名确实是 **`eanble_movie`**，不要拼成 enable_movie。`refresh_time` 是换帧周期毫秒，至少1，默认500；不是每秒帧数。可以动画的条件是公共图库图形或多于1条 imageStates；单条普通静态图片不会因开关变 true 就变成多帧。

`movie_binding` 是控制动画的数据来源，`movie_trigger` 是其触发条件，必须保留对象结构；它们与 readDevice 的显示状态来源不是无条件同一个地址。movie_trigger 的条件使用该控件的 type/value/minimum/maximum 等契约，不要将动作触发和动画条件混写。

```json
{"eanble_movie":false,"refresh_time":500,"movie_binding":{},"movie_trigger":{}}
```

正确：示例初始禁用动画，先给有效资源和完整多态配置再启用。错误：仅设 refresh_time=2 就期望2 FPS；实际是2毫秒周期，会造成不必要高频更新。动态图形、GIF 和序列帧是不同加载路径，不应由扩展名一概互换。

## word_lamp 与 multi_state_switch 的图片分支

图片分支的 `resolvedPictureState` 按当前状态文本匹配 `imageStates[].value`。Common Pic 的每个 `imageSource` 是图库登记的短文件名（含扩展名），不是工程 `assets` 路径；预览路径也不能写入。忽略 `useImage:false` 条目；非公共图库还需要非空有效 imageSource。精确匹配优先，否则回退默认可用状态，再回退第一条可用状态。不要把“显示默认正常图”当作“实际返回正常值”。重复 value 不应出现，内部匹配与动画索引查询的遍历策略不完全相同。

图片分支**未直接解释 wordLamp.mode/offset/stateSettings 显示映射**；这些公式在 [按钮状态](property-buttons-state.md) 所述 CWordLampControl 回退分支。若 PLC 返回10/20而图片值为0/1，仅设置 wordLamp.offset 无法证明图片路径会换算。

正确做法：在已验证的读取转换层输出0/1，或让 imageStates 明确匹配真实10/20（资源仍需真实存在）。结构片段：

```json
{"value":"10","imageStates":[{"value":"10","useImage":true,"imageSource":"002_lamp_standard_0.svg","isDefault":true},{"value":"20","useImage":true,"imageSource":"002_lamp_standard_1.svg","isDefault":false}]}
```

这两张文件名来自当前默认图库，但仍需按图库解析/打包规则交付，不保证在任意目录直接可读。错误：图片 values=0/1，实时 value=20，仍将默认回退解释成准确的状态识别。

multi_state_switch 使用图片控制器和写算法，不是 `value=1` 就自动循环所有 imageStates。`write.algorithm`、有效写目的地、事件、target.ref 中任一可使图片具有交互路径；显示状态和操作目的需分别核对。wordLamp.controlMode=switch 的写算法可按 operationMode/cycleMode 解析增减/循环，并以 stateCount-1 为范围上界，但这不补齐上述图片显示映射差异。

新增图库三档开关时先批量查三张图及实际 `multi_state_switch` 可写属性。将 `imageStates` 依次设为字符串 `"0"`、`"1"`、`"2"`，并设置真实字地址。原生能力公布 `write.algorithm` 时，给控件属性提交整个对象 `{"write.algorithm":{"type":"cycleState","config":{}}}`。读回 `imageStates`、`writeDevice` 和算法对象后再构建。独立反馈灯读取同一字地址，仿真依次核对 `0 → 1 → 2 → 0`。单独配置三张状态图只完成了显示定义。

显式 `write.algorithm.type:"cycleState"` 的当前分支按现有 `imageStates[].value` 顺序向前循环；不读取 config 中自造的 direction/delta/minValue/maxValue 等方向或步长字段。`config.presetMode:"toggle01"` 是改走0/1 toggle的特判，不是循环方向。两态0/1改成0/2时应保留原图和typed选项、只改真实状态值，并单独核对写出与显示；不能反转两态数组就声称得到新的方向行为。顶层 releaseOnUp 也不等于松开复位，不能塞入 config 伪造语义。

## bit_lamp 的专属显示规则

在设计器内用 `hmi_capability_query(widgetType="bit_lamp",fieldPaths=["outputReverse","indicatorMode","fallbackImageEnabled"])` 获取原生设置。需要反相时写 `outputReverse:true`，按图库原前后顺序保留 `imageStates` 的 `"0"` 灭灯帧和 `"1"` 亮灯帧，并使用已确认的读绑定。控件先将读值转为布尔，再取反选图。分别回读设置、图片和点位，验证原始值 0 显示亮灯、1 显示灭灯，回执里的点值仍为原值。

默认 `indicatorMode:"none"` 按当前状态固定显示。`showWhen0`、`showWhen1` 在对应有效状态下交替两张图片，`blinkWhen0`、`blinkWhen1` 在对应状态的关闭相位隐藏图片。条件使用反相后的状态。`fallbackImageEnabled:false` 可使缺少精确状态图时不显示。`useState0LabelForBoth:true` 使两个状态共用 0 态文字。

`switch/toggle_switch` 是另一套开关控件，以 onText/offText 和 onColor/offColor 表达二态；不能复制 bit_lamp 的 indicatorMode 就期待同一实现。它们的本地开关显示不等于写设备成功。

## 溯源与未覆盖

- runtime `src/widget_factory/controls/picture_control.cpp`：`pictureMovieEnabled/canPlayPictureMovie/pictureMovieIntervalMs/resolvedPictureState/pictureStateIndexForValue`、SVG 分支及 bit_lamp 分支。
- runtime `src/widget_factory/controls/write_algorithm_controller.cpp`：wordLamp 开关算法解析。
- runtime `src/runtime/runtime_common_picture_utils.h::resolvedMomentaryPressValue`。

svgColors 逐节点映射结构、图库各类动画参数仍由图库专题负责；本页不声称覆盖这些资源内部参数，也没有为未支持的 wordLamp 图片映射改源码。
