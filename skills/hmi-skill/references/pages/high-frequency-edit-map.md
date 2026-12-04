# 高频控件：按字段定位修改

直接编辑原生文件；已知目标只读本次需要的字段。新增实例才取当前真实默认，复制合法实例不重复查默认。下表是进入既有准确专题的短路径，不是另一套控件schema；完整字段、可选参数和类型仍以对应目录/实际源码为准。

| 需求 | 首先读取的保存位置 | 修改时必须保持 | 详细规则 |
|---|---|---|---|
| Grid列、行、选择/编辑 | props.columns/value及实际selectionBehavior等字段 | columns[].field是行键，name仅标题；保留隐藏列、其它行/列；排序行号不是记录身份；配方表不能当静态value数组 | [表格](property-grid.md) |
| 多系列Chart/趋势 | 字面键props["chart.series"]及数据行x/y/y2等；实时绑定单独核对 | 系列名不创建数据字段；修改一个系列不能丢其余系列；分类x保留文本；量纲/单位和时间源明确 | [图表仪表](property-charts-gauges.md) |
| 仪表量程、指针 | 实际scales[]/pointers[]及类型专属值字段 | pointer.scale是0基刻度索引；增删刻度需同步指针；工艺量、显示值、角度分开；小数/单位不丢 | [图表仪表](property-charts-gauges.md) |
| Tree静态节点 | props.nodes[]及递归children[] | 稳定id，不把运行row当id；静态children与Lua五列parentId是不同入口；保留勾选/当前节点语义 | [树与导航](property-navigation-editor.md) |
| Combo/list选项 | 实际items/value、单/多选/可编辑字段及读写绑定 | 显示名、稳定项ID、0基索引分开；保留其它选项及同地址读写；无法操作不能伪造set值成功 | [选择](property-selection-and-color.md) |
| tab/模板列表 | tab.value[]；templateUiCode/titleTemplateUiCode；实际rows[] | tab.id是目标页；输出controlId属子页；列表每行是独立实例；模板引用无环，不写children模拟通用容器 | [页面承载](property-page-containers.md) |
| 组合按钮 | comboButton.actions[]、indicator、imageStates[] | 动作{id,type,params}和显示状态分开；状态value是字符串序号；显式readDevice刷新；不误加普通写绑定 | [按钮](property-buttons-state.md) |
| 字体/格式 | 嵌套textStyle、实际formatConfig/单位字段 | size与unit分开，用户指定px就明确unit；只改请求字体成员；数值精度/百分号与展示单位分开 | [输入](property-input.md)、[数值](property-numeric-indicators.md) |

## 最小修改核对

- 明确字段是顶层、props中的字面键、嵌套对象还是数组元素。不要把`chart.series`、`pipe.type`按点拆成新层级。
- 数组没有通用“按id合并”：使用该类型真实身份，如列field、节点id、图片状态value；没有稳定身份时以本次完整旧数组和唯一上下文编辑。未读取全部旧项就不能重建整个数组。
- 属性默认不存在不表示不可保存；准确schema的optionalPropertyDefs与实现依据优先，不凭空补字段。类型可接受也不证明运行端消费了它。
- readOnly、enabled、visible、权限和编辑器locked分开；不为让验收能操作就关闭用户业务限制。
- 有限枚举和条件项从当前条目取真实值，数值边界只覆盖本次触及的分支。改布局不顺带重建业务数据、动作、设备点或Lua。
- 保存前后比对目标字段、其它数组成员、ID、图片preset、64位值及原脚本。结构检查、实际看图、真实交互分别记录，不把其中一个当全部通过。

操作参数与字段断言按[运行矩阵](../verification/runtime-operation-matrix.md)。专题已说明的行为直接复用；缺少确切契约时精确查该字段，不扩散读取全部类型/API。
