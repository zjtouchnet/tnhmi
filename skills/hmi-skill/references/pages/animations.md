# 控件动画配置

## 保存结构

动画位于 `props.animations` 对象，以动画类型名为键。每项是 `enabled/binding/trigger/params`，不使用 CSS 动画字符串或 JS 动画函数。

```json
{
  "animations": {
    "visible": {
      "enabled": true,
      "binding": {"deviceId": "PLC1", "segment": "0x", "address": "0", "type": "BOOL", "length": 1},
      "trigger": {"type": "==", "value": "1"},
      "params": {"visible": true}
    }
  }
}
```

这是地址/结构示例；PLC1、段和地址必须替换为工程中已存在且可读的实际配置。binding 类型键为 `type`，额外参数包括 length/bitStart；表达式通过 `expressionEnabled/expression`，表达式只使用当前输入变量 `value`，不用旧 readExpression 字段。trigger 的标准类型为 changed、==、!=、>、>=、<、<=、range；比较值用 value，范围上下限用 minimum/maximum。

## 支持范围

| 控件族 | 允许动画 | 颜色目标 |
|---|---|---|
| svg | visible/blink/opacity/color/translate/scale/rotate | fill/background |
| picture/bit_lamp/word_lamp | visible/blink/opacity/color/translate/scale/rotate | background；图片内部颜色用状态配置 |
| rect/ellipse/circle/shape/line | visible/blink/opacity/color/translate/scale/rotate | fill/border |
| button/color_button/combo_button/function_key/set_bit/set_word/multi_state_switch | visible/blink/opacity/color/image_switch | background/border；专属页面是否显示还受 buildUi 限制 |
| label | visible/blink/opacity/color/font_size/marquee/translate/scale | text |
| container/pipe/pro_h/pro_v/prograss/thermo 及能力目录中的自绘仪表 | visible/opacity | 无通用颜色动画；旧 pipeh/pipev 必须先迁移为 pipe |
| dock/frame/group/spliter/tab/toolbar | 无通用动画 | 无 |

其他类型没有默认动画能力。不能因为某类型能存 props 就给它加 rotate；设计器保存过滤器会去掉不支持配置。

## params 按功能读取

| 动画 | 专属参数 |
|---|---|
| visible | visible |
| blink | intervalMs |
| color | target/startColor/endColor/color |
| opacity | startOpacity/endOpacity/opacity/durationMs/loop/pingPong/autoRestore |
| font_size | startSize/endSize/size/durationMs/loop/pingPong/autoRestore |
| image_switch | startImageSource/endImageSource/imageSource |
| scale | startScaleX/startScaleY/endScaleX/endScaleY/scaleX/scaleY、centerX/centerY、durationMs/loop/pingPong/autoRestore |
| rotate | startAngle/endAngle/angle、driveMode（timed/continuous）、inputMinimum/inputMaximum、centerX/centerY、durationMs/loop/pingPong/autoRestore |
| marquee | direction/distancePx/gapPx/durationMs/loop/autoRestore |
| translate | movementType、animationCategory（position/cycle）、driveMode（position/timed）、pathPoints/pathMode、startOffsetX/Y/endOffsetX/Y/offsetX/Y、inputMinimum/Maximum、timingMode/speedPxPerSecond/durationMs、loop/pingPong、cycleMode/closed |

`image_switch` 的三个图片字段同样保存 Common Pic 注册短文件名，不是 `assets/...` 或预览路径；先用图库 `show` 命令确认每个名称存在。

位置映射与周期运动有不同驱动方式；路径点数组不是字符串。translate 的路径/速度、rotate 的输入映射、scale 的中心参数应读取对应详细 editor/validator 快照，使用其范围及启用条件。不要给所有动画统一添加 durationMs 后认为行为相同。

序列化会清理空字段，未配置有效 binding/trigger/params 的条目可能不保存。只写 `enabled: true` 不能代替完整动画配置。修改某项时保留其他动画，取消某项只移除对应键。

## 源码依据

- `src/workspace/animation/animation_config_types.h`：binding/item 数据类型。
- `src/workspace/animation/animation_config_serializer.cpp`：`animationConfigToMap`、`animationBindingToMap`、`writeAnimationConfigsToProps`。
- `src/workspace/animation/animation_capability_registry.cpp`：`animationCapabilityForWidgetType`、`filterUnsupportedAnimationConfigs`。
- `src/workspace/animation/animation_config_validator.cpp`：实际参数和保存条件。
- `src/workspace/animation/*_animation_editor.cpp`：各类 `saveParams`/配置参数写入。
- `src/workspace/animation/animation_trigger_editor.cpp`、`animation_binding_editor.cpp`：触发器和读地址格式。
- `src/editor/DesignerAnimationPreview.cpp`：设计预览；实际运行由运行器动画实现验证。
