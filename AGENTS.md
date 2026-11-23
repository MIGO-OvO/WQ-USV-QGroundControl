# QGroundControl USV 开发约定

- USV 功能优先落在 `custom/`。只有定制层无法实现时才改动相关上游文件。
- 载具参数使用 Fact System，固件差异走 `vehicle->firmwarePlugin()`。使用 `activeVehicle`、`vehicle`、FactGroup 或 Fact 前检查对象是否可用。详见[上游开发约定](.github/copilot-instructions.md)。
- 定制 QML 用 `ScreenTools` 与 `QGCPalette`。修改 import 或资源注册时查[定制层架构](custom/README.md#架构说明)。
- 改 MAVLink 字段、命令或 Fact，先查同工作区的 ArduRover 与 ROS 对端，再对照[载荷数据流](custom/README.md#载荷数据流)。
- QGC 负责航线、载荷控制和状态展示，污染物热力图归 ROS/Web。
- 构建查[定制构建指南](custom/README.md#构建方法)和[Android 指南](custom/ANDROID.md)。交付验证覆盖 Windows 与 Android 目标产物，按工作区 `docs/current/70_verification.md` 核对相关 CI。
