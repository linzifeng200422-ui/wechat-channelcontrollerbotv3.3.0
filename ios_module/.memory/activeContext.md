# iOS 场控模块 - 当前上下文

## 当前状态
用户确认核心需求为“群控”，废弃 macOS 自带的 iPhone 镜像单机方案。转向研发 `tidevice + WDA` 矩阵群控架构。

## 上次做了什么
- 论证了 macOS 原生 `iPhone Mirroring` 功能的局限性：绑定 iCloud、唯一前台应用、单线抢占 Mac 鼠标焦点，无法实现并发。
- 用户确认需要多台手机群控。

## 下一步
- 引导用户在 Mac 安装 Xcode，准备 Apple 开发者账号（免费账号即可，需每 7 天重签；或企业签长久）。
- 构建基于 HTTPS API 的 `ios_wda_controller.py`，支持针对设备的指定端口分流请求（UDID 端口映射）。

## 关键技术决策（已变更）
- 方案：`tidevice` 驱动 `WebDriverAgent` 长连群控
- 截图：`GET /screenshot` (WDA 极速取流)
- 点击：`POST /session/wda/tap`
- 文字：`POST /session/wda/keys`
- 并发原理：tidevice 根据 UDID 映射不同 Mac 本地端口（如 `8100`, `8101`），完全通过后台 HTTP 通信，互不干扰，不抢 Mac 鼠标焦点。
