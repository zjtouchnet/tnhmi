# 开关、操作按钮和状态显示

先分用途，再选机构、风格和规格。保留用户指定的原生类型和现有实例。未明确的控制写地址、位序与许可不能从外观推断。

| 需求 | 选型 | 行为 |
|---|---|---|
| 二态切换、滑块、胶囊、Switch | 直接用内置 `switch-gauge`，跳过图库检索 | 读写一个位，切换只配一次 `write.algorithm` 的 toggle。具体属性见[专用控件](property-specialized-controls.md)。只显示时设只读 |
| 实体按钮、摇杆、按钮站、机械拨杆、旋钮、钥匙、拨码 | [按机构筛选多状态 SVG](../../assets/ui-style/switch-choices.json) | 按实际命令区分瞬时、按住、复位、互斥或保持。显示跟随反馈。深护圈圆键用 P5、P6 |
| 状态显示 | [只读索引](../../assets/ui-style/indicator-choices.json) | 指示灯 V4、警示灯、塔灯、限位、门磁、接近、急停反馈分开选。只绑定反馈，默认无点击、写入、导航或控制脚本 |
| 实体蘑菇头 | 护圈 S5/S1、钥匙释放 S6/S2、金属座 S7/S3、方座 S8/S4 | 每对为简绘和立体外观。展示急停反馈，不作为普通停止按钮，不替代现场急停装置 |

在技能根目录按需执行，省略参数可列出类型。

```text
python scripts/control_choices.py "切换开关"
python scripts/control_choices.py "实体四档旋钮"
python scripts/control_choices.py "平面三档开关"
python scripts/control_choices.py "四位拨码开关"
python scripts/control_choices.py "实体钥匙释放蘑菇头"
python scripts/control_choices.py "指示灯"
```

- 返回 widgetType 时直接取原生控件契约。返回 file 时通过实时图库精确查 shortFileName，使用完整 preset.imageStates、value 和默认帧。不得拼接文件名、猜状态顺序或只复制首帧。图片只负责显示时，写入另用原生操作控件。参见[图片检索](picture-search-fast-path.md)。
- positions 表示互斥档位。平面三、四档按 composition 组合两帧单选键。bits 是独立拨码位数，琴键侧拨 X 与滑动顶拨 Z 分开查，四位有 16 种组合。keys 是按钮数量，directions 是方向数。frames 仅表示图组帧数。
- 规格缺失时列出选项，不能自行确定点位或位序。无精确结果时说明缺口，避免切换到其他机构或用档数接近的图代替。
- [11 页可运行工程](../../assets/examples/svg-selector/README.md)演示内置切换和不同档位。验收时逐档操作，对比独立读回与画面，检查松开复位、互斥和只读限制。
