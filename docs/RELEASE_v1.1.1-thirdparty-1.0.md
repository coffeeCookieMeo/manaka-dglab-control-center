# Manaka × DG-LAB 控制中心 1.1.1-thirdparty-1.0

基于上游 v1.1.1 的第三方构建。主线改动：**把强度上限从 100 提到 200**（界面、协议、
游戏内 HUD 全链路），并新增**事件惩罚页**（Can't Stop / 失败惩罚）。

> 非官方构建。上游发行版与官方 App 的上限仍是 0–100；本构建适合已确认自家 App /
> 硬件可用更高上限的用户自行试用。实体体感未经系统性实测。

## 中文

### 事件页（新增）
- 位于侧栏「负鼠工作台」下方的平级页面「事件」，两个规则可独立开关、可同时启用。
- **Can't Stop 模式**：按每秒 RP 获取量判定，速度低于「速度阈值」（默认 0.1 RP/s，
  因为 RP 增长很慢）并累计超过「累计低速时长」后触发惩罚。两个阈值都可在页面上拖动调整。
- **失败惩罚模式**：失败次数超过阈值（默认 3 次）时触发惩罚。失败来源包含游戏
  失败事件与 **NPC 警觉度（Strangeness）填满**；警觉度需先回落到 0.7 以下才会再次计数。
- 惩罚内容可选：郊狼波形（任意预设 / 自定义波形，可开关）、惩罚强度、
  负鼠档位（低/中/高，可开关）、惩罚时长（倒计时结束即结束惩罚）。
- 触发时 A/B 通道强制使用所选波形与强度（仍受安全硬上限与 App 上限裁剪），
  负鼠在两个通道上使用所选档位强度；倒计时结束后自动恢复常规输出。
- 事件状态可显示在游戏 HUD：Can't Stop 显示累计时间与当前 RP/s；失败模式显示
  当前次数；惩罚期间 HUD 底色变红并显示剩余倒计时。

### 上限与预设
- 新增快速预设 **「极限 · 30–200」**：一次填好触发区间与强度范围，并把安全硬上限设为 200。
- 「输出强度范围」与「安全硬上限」两个滑块的取值范围上限改为 **200**。
- 后端校验、提示文案、HUD 数据包一并按 0–200 处理。
- 默认值保持保守：硬上限仍从 30 起，提高到 30 以上依旧需要二次确认。

### 协议
- V3 / V4 适配器的协议上限常量 `MAX_STRENGTH = 200`；`clamp_strength`、
  `strength_message`、`protocol_strength` 不再在 100 处截断。
- 触发引擎与峰值限幅器的钳制范围同步为 200。

### 游戏内 HUD
- HUD V2 数据包不再把郊狼 A/B 两格裁到 100。
- 游戏插件解析端（V1 / V2 两条路径）四个通道统一按 200 钳制，
  `ManakaDGLabTelemetry.dll` 已重新编译。
- 升级提示：**必须完全退出游戏，重新执行「安装 / 修复运行环境」，再启动游戏**，
  否则游戏里仍是旧插件（显示上限 100）。

### 诊断
- 通道状态行会写出 App 上报上限的构成，例如
  `A: 就绪 · max 150（舒适 150 / 绝对 200）· App 60`。
- 审计日志新增 `socket.v4_caps` 事件，上限每次变化记录一条
  （`intensity_max`、`comfort_max`、`absolute_max`、`overheat`、`overheat_percent`）。

### 仍然会限制输出的三件事
1. 手机 App 的 `intensityMax`（由「舒适上限 / 绝对上限 / 过热降额」算出）；
2. 波形的**体感系数**（官方预设 0.75–0.85，自定义波形 1.0）；
3. 角色安全硬上限与协议范围。

也就是说：200 是软件与协议的**可用上限**，实际下发仍取以上各项的最小值。
例如官方「连击」0.75 × 200 = 150。

## English

Fork of upstream v1.1.1: raise the strength ceiling from 100 to 200 across the
UI, both protocol adapters and the in-game HUD, plus a new event page.

### Event page (new)
- Sibling page "Events" right below the Opossum workbench. Both rules are
  independent toggles and may run together.
- **Can't Stop**: tracks RP gained per second; when the rate stays below the
  adjustable threshold for longer than the adjustable stall time, the
  punishment fires.
- **Failure punishment**: fires once the failure count passes its threshold.
- Punishment content is configurable: coyote waveform (any preset or custom
  curve, switchable), punishment strength, Opossum level (low/medium/high,
  switchable) and punishment length (the countdown ends the punishment).
- While active, A/B are forced to the chosen waveform and strength (still
  clipped by the hard cap and the APP limit) and the Opossum uses the chosen
  level on both channels; normal output resumes when the countdown ends.
- Event state can be shown in the in-game HUD: the stall timer and current
  RP/s, the failure count, and during a punishment a red panel with the
  remaining seconds.

- New quick preset "Extreme · 30–200" (also raises the hard cap to 200); both
  strength sliders now allow 0–200.
- `MAX_STRENGTH = 200` in the V3/V4 bridges, trigger engine and peak limiter.
- HUD V2 packet and the bundled plugin parser (V1 and V2) no longer clamp the
  coyote channels at 100; `ManakaDGLabTelemetry.dll` was rebuilt.
  Upgrading requires quitting the game and re-running "install / repair
  runtime" before starting it again.
- Channel status now shows the `comfortLimit` breakdown behind the APP cap, and
  `socket.v4_caps` audit events record every cap transition.

The effective output is still the minimum of the policy target, the user hard
cap, the APP's own `intensityMax` and the protocol range; the waveform feel
scale (0.75–0.85 for official presets) applies below that.
