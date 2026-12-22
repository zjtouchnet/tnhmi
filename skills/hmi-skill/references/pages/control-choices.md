# 开关、操作按钮和状态显示

先分用途，再选机构、风格和规格。保留用户指定的原生类型和现有实例。未明确的控制写地址、位序与许可不能从外观推断。

| 需求 | 选型 | 行为 |
|---|---|---|
| 二态切换、滑块、胶囊、Switch | 直接用内置 `switch-gauge`，跳过图库检索 | 读写一个位，切换只配一次 `write.algorithm` 的 toggle。具体属性见[专用控件](property-specialized-controls.md)。只显示时设只读 |
| 实体按钮、摇杆、按钮站、机械拨杆、旋钮、钥匙、拨码 | 按机构筛选多状态 SVG | 按实际命令区分瞬时、按住、复位、互斥或保持。显示跟随反馈。深护圈圆键用 P5、P6 |
| 状态显示 | 只读反馈图组 | 指示灯 V4、警示灯、塔灯、限位、门磁、接近、急停反馈分开选。只绑定反馈，默认无点击、写入、导航或控制脚本 |
| 实体蘑菇头 | 护圈 S5/S1、钥匙释放 S6/S2、金属座 S7/S3、方座 S8/S4 | 每对为简绘和立体外观。展示急停反馈，不作为普通停止按钮，不替代现场急停装置 |

## 内置 DSH 选型

示例根目录为 `assets/examples/svg-selector/pages/`。平面用 `flat_2.tui`、`flat_3.tui`、`flat_4.tui`、`flat_10.tui`。实体用 `physical_2.tui`、`physical_3.tui`、`physical_4.tui`、`physical_6.tui`、`physical_10.tui`、`physical_12.tui`、`physical_16.tui`。配套 Lua 同名。平面三、四档分别用 3、4 枚 R1 共读同一值。独立拨码只查图库，没有对应的互斥档位示例。

用 `hmi_picture_query` 按下表精确查短名，例 `{"library":"system","shortFileNames":["004_lamp_ribbon_0.svg"]}`。表外机构按具体名称和结构查当前图库。V、S 系列只作反馈。

| 编号 | 类型与规格 | 图组检索短名 |
|---|---|---|
| R1 | 平面 · 单选按钮 圆形单选 | `000_radio_button_ribbon_0.svg` |
| M2 | 实体 · 拨动开关 2档 铭牌拨杆 | `legacy_original_007_toggle_switch_2_position_metal_silver_2_0.svg` |
| T3 | 实体 · 旋钮 3档 长柄旋钮 | `material_rotary_long_refined_3_state_0.svg` |
| Q1 | 实体 · 旋钮 4档 齿纹旋钮 | `material_rotary_fluted_4_state_0.svg` |
| Q2 | 实体 · 旋钮 4档 翼形旋钮 | `material_rotary_wing_4_state_0.svg` |
| X1 | 实体 · 琴键拨码 1 位侧拨 | `dip_piano_1ch_state_0.svg` |
| X2 | 实体 · 琴键拨码 2 位侧拨 | `dip_piano_2ch_state_0.svg` |
| X3 | 实体 · 琴键拨码 4 位侧拨 | `dip_piano_4ch_state_0.svg` |
| Z1 | 实体 · 滑动拨码 1 位顶拨 | `dip_slide_1ch_state_0.svg` |
| Z2 | 实体 · 滑动拨码 2 位顶拨 | `dip_slide_2ch_state_0.svg` |
| Z3 | 实体 · 滑动拨码 4 位顶拨 | `dip_slide_4ch_state_0.svg` |
| P5 | 实体 · 深护圈按钮 深护圈圆键简绘 | `deep_shroud_recessed_round_pushbutton_simplified_hmi_state_0.svg` |
| P6 | 实体 · 深护圈按钮 深护圈圆键立体 | `deep_shroud_recessed_round_pushbutton_three_dimensional_state_0.svg` |
| V4 | 平面 · 指示灯 V4 灯罩 | `004_lamp_ribbon_0.svg` |
| S1 | 实体 · 急停反馈 护圈蘑菇头立体 | `guard_ring_mushroom_emergency_stop_three_dimensional_state_0.svg` |
| S2 | 实体 · 急停反馈 钥匙释放蘑菇头立体 | `key_release_mushroom_emergency_stop_three_dimensional_state_0.svg` |
| S3 | 实体 · 急停反馈 金属座蘑菇头立体 | `metal_base_mushroom_emergency_stop_three_dimensional_state_0.svg` |
| S4 | 实体 · 急停反馈 方座蘑菇头立体 | `plastic_base_mushroom_emergency_stop_three_dimensional_state_0.svg` |

## 外部文件模式

在技能根目录按需执行，省略参数可列出类型。

```text
python scripts/control_choices.py "切换开关"
python scripts/control_choices.py "实体四档旋钮"
python scripts/control_choices.py "平面三档开关"
python scripts/control_choices.py "四位拨码开关"
python scripts/control_choices.py "实体钥匙释放蘑菇头"
python scripts/control_choices.py "指示灯"
```

## 两种模式共用规则

- 返回 widgetType 时直接取原生控件契约。返回 file 时通过实时图库精确查 shortFileName，使用完整 preset.imageStates、value 和默认帧。不得拼接文件名、猜状态顺序或只复制首帧。图片只负责显示时，写入另用原生操作控件。参见[图片检索](picture-search-fast-path.md)。
- positions 表示互斥档位。平面三、四档按 composition 组合两帧单选键。bits 是独立拨码位数，琴键侧拨 X 与滑动顶拨 Z 分开查，四位有 16 种组合。keys 是按钮数量，directions 是方向数。frames 仅表示图组帧数。
- 规格缺失时列出选项，不能自行确定点位或位序。无精确结果时说明缺口，避免切换到其他机构或用档数接近的图代替。
- [11 页可运行工程](../../assets/examples/svg-selector/README.md)演示内置切换和不同档位。验收时逐档操作，对比独立读回与画面，检查松开复位、互斥和只读限制。
