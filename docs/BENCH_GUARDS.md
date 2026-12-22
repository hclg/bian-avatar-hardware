# V1.5 保护输入与台架验收

当前正式板只允许请求关闭四路 PWM，未启用驱动方向、主动制动脉冲、自动行走或自平衡。旧车按原手控运行。新固件追加的输入仅用于诊断和阻断。寄存器确认关闭不代表车轮静止，不能用作人员保护。

## 硬件边界

- [板配置](../rover/main/boards/bread-compact-wifi-lcd/config.h) 已占用 GPIO 0 按键、1/2 I²C、4/5/6 麦克风、7 触摸、10–14 屏、15–17 扬声器、18 灯。保留启动、USB、UART、调试和潜在 Flash/PSRAM 脚。8、9、21、38、47、48 仅是静态检查候选，必须查对应模块原理图及实测复用后才能选用，不能当成接线表。参考 [Espressif S3 引脚限制](https://docs.espressif.com/projects/esp-hardware-design-guidelines/en/latest/esp32s3/schematic-checklist.html)。
- GPIO 1/2 共用 400 kHz 总线，0x40 PCA9685、1 kHz、0–3 通道固定。0x29、0x38、0x68 的 ACK 只表明总线应答。两个同地址测距模块需要确认隔离、独立使能或复用方案。暂不把未知 ToF 模块当测距输入。
- [正式板 Kconfig](../rover/main/Kconfig.projbuild) 默认关闭 MPU-6050，其他输入 -1。仅在实物型号及轴向确认后选 BIAN_IMU，配置 BIAN_UP_Z 为 1 或 -1，按台架确定 BIAN_TILT。遵循 [TDK 寄存器表](https://invensense.tdk.com/wp-content/uploads/2015/02/MPU-6000-Register-Map.pdf) 核对 0x75，选择 ±2g、±250°/s 并采样。静态倾角仅在合加速度可用时有效，不推算移动中的姿态。
- BIAN_CLIFF 与 BIAN_FRONT 是独立常闭无源触点输入，开路或断线触发。先确认电平、外部偏置、电源失效状态及安装视场。短接地故障和传感器内部失效仍须独立保护。编码器 BIAN_LA/LB/RA/RB 使用 [PCNT](https://docs.espressif.com/projects/esp-idf/en/stable/esp32s3/api-reference/peripherals/pcnt.html) 对 A 双边沿计数，B 判方向。无读数不能推断轮速为零。有原始计数也不能证明未打滑或传感器在线。
- [输入诊断](../rover/main/boards/bread-compact-wifi-lcd/guard.h) 每 20 ms 目标周期采样。guard_faults 位值 1 缺输入，2 倾倒，4 防坠，8 障碍，16 异常加速度，32 时间失效，64 编码器无数据，128 输出设备未知，256 未完成台架认证。各位可并存，256 不可在线解除。100 ms 过期和加速度筛选阈值仅供仿真，不作为现场指标。失败保持禁止运动。
- [主机测试](../tests/rover_guards.cc) 中无量纲倒立摆按线性小角度方程对比开环、带反馈和失测。没有使用真车质量、质心、轮径、减速比、摩擦、供电、电流限制、采样抖动或电机响应。仿真代码不编进固件。实车是否为可倒立的双轮机构尚未确定，禁止照搬仿真参数。

## 可选测距通路与模拟

候选 VL53L0X 采用 [STSW-IMG005](https://www.st.com/en/embedded-software/stsw-img005.html) 与 [ST UM2039 §5.3](https://www.st.com/resource/en/user_manual/dm00279088-world-smallest-timeofflight-ranging-and-gesture-detection-sensor-application-programming-interface-stmicroelectronics.pdf) 的 API 语义。未附厂商库。[适配器](../rover/main/boards/bread-compact-wifi-lcd/range.h) 由现场适配层传入已完成身份、地址、初始化、标定及连续测量的独立设备。用返回 int 的薄包装分别调用 VL53L0X_GetMeasurementDataReady、VL53L0X_GetRangingMeasurementData、VL53L0X_ClearInterruptMask，Reading 使用 VL53L0X_RangingMeasurementData_t。绑定前向和地面两个对象到 RoverChassis::AttachRanges，必须早于 Initialize，且对象生命周期覆盖全部采样。未就绪、读取失败、状态非零、零距离和清中断失败均不可用。清中断失败需重新初始化，不沿用旧距离。当前没有默认绑定或默认测距门限。状态中的 last_front_mm 和 last_floor_mm 只是最后一帧可用时的诊断值。

测试命令为 `python -m unittest discover -s tests -p test_bian_board.py`。模拟总线、距离有效性、地面窗口、触点、姿态、角速度、双轮计数差、时间、输出故障均接入内存执行器互锁。测试数值是合成样本。物理故障位 256 始终存在，任何模拟状态都无法解除。可通过 `python scripts/build_rover.py --simulation --output dist/rover-sim` 单独交叉构建，仿真采样由程序内部合成，不依赖任何传感器接线，也不能用于评定实物传感器。默认构建不启用此配置。

## 放行前的现场门槛

1. 首先电机断电，确认急停可独立切断动力。核对板号、端口电压、上拉、总线负载、引脚及通道占用。不兼容或任一资料缺失则暂停。
2. 固定机身且轮子悬空，零动力测六面静态标定、左右轮手动转动方向、触点断线与短接、传感器掉电、总线阻塞、挂起和重启，核对位掩码与时间戳。要求全部预期故障触发且无意外电机输出。用示波器独立检查驱动输入。
3. 后续仅在有围挡、机械限位、独立硬断电、限流、保护绳且专人监护的台架做动力实验。先实测最坏制动距离、采样到停机时延、不同光照和地面的漏测，再决定安全距离和限速。任何一次意外启动、失联不停车或故障漏报都要阻止放行。不能靠云端、语音或单个触点作为唯一停机保护。
4. 动态平衡另立项目门槛，确认机械可行性、电机死区和扭矩、编码器分辨率、实时控制周期、电流保护、姿态融合及跌倒切断后再评审。必须先以采集记录做离线重放和硬件在环验证，不能从本分支开启。未取得以上证据，状态一直为现场待验。

## 脱敏预检

只需在获准的现场本地补录尚未确认的项。以下命令不读取串口、设备、网络或生产配置。导出 JSON 到仓外，默认所有未知项为 null，原样复核应退出 1。

```sh
python scripts/check_rover_fixture.py > "$PRIVATE/fixture.json"
python scripts/check_rover_fixture.py "$PRIVATE/fixture.json"
```

- 已知板型、目标、屏幕、总线、PCA9685 和通道从本仓候选配置预填。需对照实物，不能凭预填值判定一致。motion、balance、simulation 均须为 false。
- 仅记录实际常闭触点与编码器六个 GPIO，IMU 型号、七位地址、安装朝向和已实测的静态倾角上限，以及两路测距地址。JSON 中地址用十进制。确认原理图、电平、驱动真值表、硬断电、动力隔离、常闭故障状态与编码器映射后才可逐项填 true。不同器件、复用器、同址或板型不符会阻断当前检查，另做适配。不要填写姓名、序列号、服务地址、凭据、日志、照片或家庭数据。
- 只回传检查失败的字段名及必要的型号、版本和测量单位。获准评估运动时再补轮径、轮距、减速比、编码器分辨率、重心、质量和最坏采样及制动实测。硬件型号、电路和机械量无法从软件模拟推断。
- static_match 仅代表静态形式和已知约束一致。脚本不生成 Kconfig、不校准、不设置电机参数，也不能解除现场故障位。实际候选固件仍保持全部可选输入未配置和实物禁动。
