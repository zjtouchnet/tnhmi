# 已保存的原生三维场景

本页用于已经保存的场景控件和运行端。仍在编辑设备、动作或标签的草稿时，按[三维草稿](scene3d-draft.md)操作。

## 配置与保存

原生三维场景先查 `hmi_capability_query(widgetType="scene3d")`。相机调整只提交必要叶路径，例如 `scene3d.camera.yaw`，并保存后读回。模型使用项目中已登记的 `assets/3d/<sha256>.glb`。仿真时用 `hmi_runtime_view` 核对 `scene3d.frameReady`、`loadedInstanceCount` 和实际画面。

导入三维模型和预览图时，先查 `hmi_capability_query(operation="scene3d.asset.import")`。用 `hmi_change_apply` 的 `changes` 提交一种或多种资源，每项的 `sourceFile` 是工程里已有的普通相对文件路径。GLB 必须自包含，预览图用 PNG。保存后从 `scene3dAssets[].assetReference` 取实际引用，分别用于 `scene3d.instances[].model`、`scene3d.building` 或 `scene3d.poster`，并保存读回。重复导入同内容时可用 `details.existingScene3DAssets` 返回的引用。图片库导入仍用于普通图片控件素材。

给已有三维设备绑定状态时，可用 `hmi_ui_context`，传 `fieldPaths:{"scene3d":["scene3d.instances"]}` 获取所需字段，并读回真实实例 ID。在 `scene3d.instances` 中只传要改的实例 `id` 和 `statusSource`、`states` 中需要修改的字段。设备状态源用 `sourceType:"deviceVariable"` 和 `deviceVariable` 中已核对的设备 ID、段、地址、类型、长度。每个状态用唯一字符串 `value`、文字 `text` 和颜色 `color`。分开验证保存的绑定与仿真中的 `scene3d.instanceStatuses`，仿真回执包含实例 ID、当前值、状态文字和颜色。

## 交互验收

三维相机交互先用 `interactive=true` 启动仿真，待 `scene3d.frameReady` 后对场景控件 ID 使用 `scene3d-zoom-in`、`scene3d-zoom-out`、`scene3d-reset-view` 或 `scene3d-orbit`。旋转传控件内归一化的 `fromX/fromY/toX/toY`。在 `expect.widgets[].scene3dCamera` 中断言所需的 `yaw`、`pitch`、`zoom`，工具等到当前相机和实际渲染帧均匹配。复位读回工程保存的默认视角。

配置三维实例点击动作时，读取 `scene3d.instances` 的真实实例 ID 和已保存的事件 ID。查询 `hmi_capability_query(widgetType="scene3d",domain="interactionV2")` 获取 `interactionV2.propertySchema`，用 `actionIds` 查所需动作参数。使用 `widget.setProperties`，目标为场景控件，`properties["scene3d.instances"]` 只递交 `{id,interactions:{schemaVersion:2,events:[...]}}` 项。新事件包含唯一 `id`、`enabled:true`、`trigger:{type:"click",parameters:{}}` 和 `steps`。新步骤包含唯一 `id`、`actionType`、`parameters` 和 `execution`，遇错停止且无需重试时用 `execution:{onError:"stopEvent",retryCount:0,retryDelayMs:0}`。更新已有事件或步骤沿用其 ID。状态绑定和点击动作可在同一批次的不同变更项中提交。实例事件由点击触发，`event.invoke` 指向页面控件的可调用事件。保存后通过 `hmi_ui_context` 读回该实例的 `interactions`。

提交时每个变更项外层传 `{kind:"widget.setProperties",pageId,widgetId,properties:{"scene3d.instances":[...]}}`，其中 `widgetId` 是场景控件 ID，数组中的 `id` 是设备实例 ID。用 `widgetType:"scene3d"` 查询能力契约。

测试已有的原生三维实例点击动作时，等交互仿真渲染完成，确保目标标签可见，指定场景控件 ID、`operation:"scene3d-click-instance"` 和 `instanceId`。在 `expect.widgets` 中断言动作的实际业务反馈。实例标签不可用时，先查看真实画面，再调整视角。

验证三维模型本体拾取时，用 `hmi_runtime_view` 查看真实画面和场景控件边界，等 `scene3d.meshPickReady`。对场景控件使用 `scene3d-pick-model`，`pickX/pickY` 是从控件左上角起算的 0 到 1 坐标。选取模型表面上无遮挡的像素，避开标签和工具栏。用 `expectedMeshInstanceId` 断言实际拾取的实例 ID，测试背景位置时传 `null`。回执的 `meshPick` 来自渲染端，另在 `expect.widgets` 断言页面或点位反馈。
