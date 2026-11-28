# U-Boot 以太网 Link Up 后 ARP 超时

## 面试问题

你在调试以太网时遇到过什么问题？最后怎么定位和解决的？

## 口述回答

我在做 RK3568 的 BSP 首板调试，需要在 U-Boot 阶段调通 RTL8211F 千兆网口，用 TFTP 下载启动文件。当时 MDIO 能读到 PHY ID，插网线也能协商到千兆全双工，但 ping 一直报 ARP 超时。

我先通过拔插网线确认软件里的 GMAC0 对应板上的 ETH0，再结合电脑抓包和 GMAC 硬件计数器看数据走到了哪里。MAC 有发送活动，电脑没抓到板子的 ARP 请求，MAC 接收端还有 CRC 错误。我把重点转到 RK3568 和 RTL8211F 之间的 RGMII 数据接口。

我读回两边的寄存器，发现 MAC 和 PHY 都开了 RX 延时。临时只留一端提供 RX 延时后，接收 CRC 错误降到了零，ping 仍超时。接着我对照原理图和实板寄存器，发现 GMAC0 所在的 VCCIO4 在板上接的是 1.8 V，U-Boot 却选了 3.3 V I/O 模式。我保留单端延时，只把 I/O 模式改成 1.8 V，再 ping 同一台电脑就通了。

最后我把 1.8 V 配置写进板级 DTS，并让 RTL8211F 驱动按当前 RGMII 模式关闭 PHY 侧内部延时，由 MAC 提供延时。重新编译、烧录和重启后，ping 通过，TFTP 下载的 initramfs 和主机文件 CRC32 一致。

## 追问准备

| 问题 | 回答 |
|---|---|
| GMAC、PHY、RGMII 和 MDIO 是什么？ | GMAC 是 RK3568 内部处理以太网帧的控制器。RTL8211F 是负责网线信号的 PHY。RGMII 在两者之间传数据，MDIO 用于读写 PHY 寄存器。 |
| 为什么 Link Up 还会 ARP 超时？ | Link Up 验证的是 PHY 到路由器的物理链路。ARP 需要有效帧经过板内 RGMII 和网络对端走完往返。 |
| 为什么查 I/O 电压？ | 延时调整消除了接收 CRC 错误，但通信仍失败。原理图显示 VCCIO4 接 1.8 V，现场寄存器却选择 3.3 V 模式。单独切换模式后 ping 通过。 |
| 改了电源吗？ | 板上实际电源一直是 1.8 V。改动让 SoC 的引脚工作模式与实际供电匹配。 |
| 用什么验收？ | 刷写后读回比对，重启读回 I/O 模式，用静态 IP 验证 ping，再下载并校验文件。这个案例的验收范围是 U-Boot 网络和文件传输。 |

## 现场证据

- PHY ID 为 `0x001CC916`。拔插 ETH0 时，PHY 状态寄存器从 `0x79AD` 变为 `0x7989`，插回后恢复。
- V3 原理图第 14 页标出了 GMAC0 的引脚组和 VCCIO4 供电，第 20 页标出了 PHY 的 RGMII 接线和供电。
- 修复后通过 TFTP 下载 `initramfs.cpio.gz`，共 1,124,905 字节。主机和板端 CRC32 均为 `2249455d`。
- [板级 DTS](../u-boot/arch/arm/dts/rk3568-company-bringup.dts) · [RTL8211F 驱动](../u-boot/drivers/net/phy/realtek.c) · [串口日志](../board-test/live-uart-20261123-120310.log)
