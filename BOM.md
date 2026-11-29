# BOM 与接线 · Bill of Materials and Wiring

[中文项目说明](README.zh-CN.md) · [English README](README.md)

数量按一套灯箱和一个雷达节点计算。没有实测的线规、接头和紧固件按下列建议采购，按手头装配调整。 Quantities cover one display and one radar node. Match wire and connector choices to your build.

| 分组 / Section | 物料 / Part | 数量 / Qty | 规格与用途 / Specification |
| --- | --- | ---: | --- |
| 灯箱 / Display | Raspberry Pi Pico 2 W | 1 | 支持 Wi‑Fi 的 Pico 2 W，用于网页、灯箱和脚踏。 Wi-Fi capable display controller. |
| 灯箱 / Display | 红色 LED / Red LED | 1 | 3.3 V GPIO 驱动，占用及断网指示。 Occupancy and offline indication. |
| 灯箱 / Display | 绿色 LED / Green LED | 1 | 3.3 V GPIO 驱动，空闲指示。 Vacancy indication. |
| 灯箱 / Display | LED 串联电阻 / LED series resistor | 2 | 建议每颗 LED 各用一枚 220–330 Ω。 Suggested starting range of 220–330 Ω per LED. |
| 灯箱 / Display | 踩钉式常开开关 / Normally open foot switch | 1 | 现有外壳采用 M12 安装孔。 Existing enclosure uses an M12 mounting hole. |
| 灯箱 / Display | 洞洞板 / Perfboard | 1 | 现有装配约 51.24 × 69.80 × 1.20 mm。 Approximate dimensions of the existing board. |
| 灯箱 / Display | 灯箱外壳 / Display enclosure | 1 套 / set | 3D 打印外壳，按现有踩钉和洞洞板尺寸选用。 Printed enclosure sized for the existing switch and perfboard. |
| 雷达端 / Radar | ESP32‑C3 SuperMini | 1 | USB‑C，3.3 V 逻辑。 USB-C board with 3.3 V logic. |
| 雷达端 / Radar | DFRobot C4001 SEN0610 | 1 | 12 米版，24 GHz，使用 I²C 模式。 12 m variant, 24 GHz, used in I²C mode. |
| 雷达端 / Radar | 雷达连接线 / Radar jumper leads | 4 芯 / conductors | SDA、SCL、3V3、GND。配套四芯线或接头转接按模块接口选。 |
| 雷达端 / Radar | 雷达外壳 / Radar enclosure | 1 套 / set | 现有 FreeCAD 版由底壳和盖组成，两块板之间留走线仓。 Existing two-piece enclosure has a central wiring bay. |
| 雷达端 / Radar | 塑料自攻螺丝 / Plastic self-tapping screws | 4 | 现有外壳用 M2.5 × 8 mm。 For the existing printed enclosure. |
| 雷达端 / Radar | 薄双面胶 / Thin double-sided tape | 适量 / as needed | 固定两块 PCB。 Attaches the two boards to the supports. |
| 共用 / Shared | 5 V USB 电源 / 5 V USB supply | 2 | 每个节点各一套。 One for each node. |
| 共用 / Shared | USB 数据线 / USB data cables | 2 | Pico 用 Micro‑USB，ESP32‑C3 SuperMini 用 USB‑C。 |
| 灯箱 / Display | 内部连接线 / Internal hookup wire | 适量 / as needed | 红绿灯、脚踏和 GND 连接。 For LEDs, switch and ground. |

## Pico 2 W 灯箱接线 · Display wiring

| Pico GPIO | 接线 / Connection |
| --- | --- |
| GP14 | 常开脚踏的一端；另一端接 GND。使用内部上拉，按下读低电平。 / Switch to GND, active low with internal pull-up. |
| GP15 | 串联电阻后接红色 LED 阳极，阴极接 GND。 / Through a series resistor to the red LED anode, with cathode to GND. |
| GP16 | 串联电阻后接绿色 LED 阳极，阴极接 GND。 / Through a series resistor to the green LED anode, with cathode to GND. |

## ESP32‑C3 雷达接线 · Radar wiring

| C4001 SEN0610 | ESP32‑C3 SuperMini | 功能 / Signal |
| --- | --- | --- |
| D/T | GPIO4 | I²C SDA |
| C/R | GPIO5 | I²C SCL |
| + | 3V3 | 3.3 V supply |
| − | GND | Ground |

SEN0610 设为 **IIC / 0x2A**。代码用 100 kHz I²C。GPIO8 的板载 Wi‑Fi 指示灯取决于 SuperMini 板型，当前代码按常见的低电平点亮接法配置。 / Set the SEN0610 to **IIC / 0x2A**. Firmware uses 100 kHz I²C. The GPIO8 Wi-Fi indicator assumes the common active-low onboard LED design.

参考 / References: [DFRobot SEN0610](https://wiki.dfrobot.com/sen0610/) · [Raspberry Pi Pico-series documentation](https://www.raspberrypi.com/documentation/microcontrollers/pico-series.html)

打印文件 / Print files: [Pico V4](enclosures/display_pico/) · [C4001 + ESP32](enclosures/radar_esp32/)
