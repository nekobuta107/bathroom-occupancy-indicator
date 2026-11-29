# 卫生间占用提示系统

**中文** / [English](README.md)

合租卫生间的局域网占用提示项目。ESP32‑C3 读取 C4001 毫米波雷达，Raspberry Pi Pico 2 W 用网页和门口红绿灯显示有无人。网页按钮和脚踏都能请求重新读取雷达。

[中英 BOM 和接线](BOM.md)

## 系统怎么工作

| 组件 | 职责 |
| --- | --- |
| ESP32‑C3 SuperMini + C4001 SEN0610 | 通过 I²C 读取有无人，在 `8080` 端口提供 `GET /api/presence`。 |
| Raspberry Pi Pico 2 W | 每次查询完成后等待约 2 秒再读雷达，在 `80` 端口提供状态网页。 |
| 脚踏开关和网页「刷新状态」 | 立即向雷达端请求一次读数。 |
| 门口红绿灯 | 有人亮红灯，无人亮绿灯。Pico 未连上 Wi‑Fi 时闪红灯。 |

雷达查询失败时，网页和灯箱保留上一次有效状态，网页会提示当前显示的是旧读数。Pico 连上 Wi‑Fi 但还没拿到第一笔读数时，红绿灯都熄灭。两端通过局域网 IPv4 地址和 HTTP 通信。

## 配置和刷写

1. 参照 [BOM 和接线](BOM.md) 接线。给 SEN0610 断电后，将拨码设为 **IIC**，地址设为 **0x2A**，然后[配置 C4001 雷达](#配置-c4001-雷达)。
2. 在两份 `main.py` 的本地副本填好 `WIFI_SSID` 和 `WIFI_PASSWORD`。两块板所在的网络需要能互访。可以在路由器上给 ESP32 做 DHCP 地址保留。
3. 先刷雷达端。在同一局域网打开 `http://ESP32_IP:8080/api/presence` 验证，然后把该 IPv4 地址填入 Pico 的 `RADAR_HOST`，只填 IP。项目使用的雷达端环境是 ESP32-C3 Generic MicroPython 1.29.0。
4. 用 `mpremote connect list` 查看两块板的串口。从项目根目录运行下面的命令，并替换对应的 COM 端口：

   ```powershell
   mpremote connect COM_RADAR fs cp .\firmware\radar_esp32\main.py :main.py
   mpremote connect COM_RADAR reset
   mpremote connect COM_PICO fs cp .\firmware\display_pico\main.py :main.py
   mpremote connect COM_PICO reset
   ```

   如果 Wi‑Fi 配置填在仓库外的副本中，把 `fs cp` 后的电脑文件路径换成对应副本。

5. 打开 Pico 串口打印的网页地址。依次试有人、无人、脚踏和网页按钮。拔掉雷达端电源，确认网页提示正在显示旧读数，再接回电源验证恢复。

## 配置 C4001 雷达

按 [BOM.md](BOM.md) 接好 SEN0610 并拨到 **IIC / 0x2A**。保持 ESP32‑C3 的 USB 串口连接，在项目根目录运行一次：

```powershell
mpremote connect COM_RADAR run .\tools\configure_c4001.py
```

脚本会在需要时切到存在检测模式，再写入 **最大距离 240 cm、触发距离 240 cm、无人保持 15 秒**。它保留雷达原来的最小距离、触发延时和灵敏度，并读回核对。新参数保存在雷达上。如果模式和三项参数已匹配，就跳过 Flash 写入。看到 `C4001 profile verified.` 后重启 ESP32‑C3，即可继续运行板载程序。这三项值来自本项目此前通过 I²C 读回的 SEN0610 配置。寄存器定义见 [DFRobot C4001 驱动](https://github.com/DFRobot/DFRobot_C4001)。

## 打印外壳

| 外壳 | 底盒 | 盖子 |
| --- | --- | --- |
| Pico 2 W 灯箱 V4 | [Base_V4.stl](enclosures/display_pico/Base_V4.stl) | [Lid_V4.stl](enclosures/display_pico/Lid_V4.stl) |
| C4001 + ESP32 雷达端 | [C4001_ESP32_Base.stl](enclosures/radar_esp32/C4001_ESP32_Base.stl) | [C4001_ESP32_Lid.stl](enclosures/radar_esp32/C4001_ESP32_Lid.stl) |

STL 单位为毫米。雷达盖子外表面朝下打印。正式装配前，先试插 USB 线并检查线材走位。

## API

| 设备 | 请求 | 返回 |
| --- | --- | --- |
| 雷达端 | `GET /api/presence` | `{"present":true}` 或 `{"present":false}`。没有有效读数时返回 HTTP 503。 |
| 显示端 | `GET /api/status` | 例如 `{"state":"occupied","radar_ok":true}`。状态还可为 `vacant` 或 `unknown`。查询失败后 `radar_ok` 为 false，并保留上次有效状态。 |
| 显示端 | `POST /api/refresh` | 请求体留空。主动读取后返回状态和雷达可用性。 |

## 注意事项

- 系统在局域网内运行。两端所在的网络需要能互访，`RADAR_HOST` 填雷达端保留的 IPv4 地址。
- 15 秒无人保持从雷达最后一次检测开始计算。按刷新可以立即读状态，但仍受这个延时影响。安装后用实际摆位合盖复测。
- 网页提示雷达暂不可用时，显示的是上一次有效状态。提示持续出现时，检查雷达端。

## 外壳源文件与许可证

- [Pico 2 W 灯箱](enclosures/display_pico/Pico_Pedal_Case_V4.FCStd)
- [C4001 与 ESP32 外壳](enclosures/radar_esp32/C4001_ESP32_Radar_Enclosure.FCStd)

代码、外壳、文档及网页插图的授权范围见[许可说明](LICENSING.md)。
