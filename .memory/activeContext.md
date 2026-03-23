# 视频号场控机器人 状态跟踪

## 当前状态
- 项目主干线：v2.2。刚完成设备自动检测与识别功能。
- 当前进展：后端 `get_device_info()` 已升级（getprop 指纹识别模拟器品牌），`/api/detect` 已整合，前端设备信息卡片已就绪。

## 上次做了什么
1. 在 `adb_controller.py` 中新增 18 条模拟器品牌指纹规则（夜神/蓝叠/逍遥/MuMu/雷电/AVD），新增 `emulator_brand` 字段。
2. 在 `web/app.py` `/api/detect` 中调用 `get_device_info(device)` 返回设备详情。
3. 在 `web/templates/index.html` 中新增设备详情卡片（品牌/型号/安卓版本/分辨率/设备类型），有设备时自动展示，无设备时隐藏，模拟器品牌蓝色高亮、真机绿色高亮。

## 下一步具体操作
- 连上 MuMu 模拟器后跑 `adb shell getprop` 全量 dump，采集 MuMu 真实指纹补充到表里。
- 启动 Web 或接下一步开发需求。

## 关键报错和技术决策
- **决策**: 用 `getprop` 属性指纹表识别模拟器品牌，替代端口猜测（端口不可靠，MuMu 多开会变）。
- **决策**: MuMu/雷电的 `ro.product.brand` 可能伪装成 `google`/`samsung`，采用专属属性 `ro.mumu.version` / `ro.ldplayer.version` 作为兜底识别。
