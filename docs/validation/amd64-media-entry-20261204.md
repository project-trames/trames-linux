# amd64 原生媒体调用约定与 KVM 入口

2026-12-04，独立 `research/amd64-kvm`，Runtime
`d1d0d21b5b64a396729a96294c71540ce323da49`。

本轮交付原生媒体桥的 **底层 wire/register 契约及 KVM 陷入识别**。Session 的
amd64 native accelerator 配置仍明确拒绝；尚未宣称 ALSA、音频播放/录音、Vulkan
或视频可以使用。既有应用和 libc 的 syscall 指令不改写，没有 amd64 解释器。

## 契约与实现

平台无关契约位于 Runtime 的 trames-x86_64::native，不包含 KVM 或宿主媒体类型。

- 17 字节 stub：mov r10d,module；mov r11d,function；UD2；两字节 TR 标记；RET。
  待提交调用点在 stub+12，UD2 加标记共 4 字节，返回点 stub+16。
- SysV 参数为 RDI/RSI/RDX；R10/R11 是 caller-saved 选择器。完成后 RAX 为值、
  RDX 为 fallback 标志，其他寄存器与 syscall 身份不变，由真实硬件执行 RET。
- 媒体模块 0x10006/0x10007/0x10008 分别为 Vulkan/video/audio，本批只识别 function=1。
  选择器严格匹配完整寄存器值，不截去未知高位。
- Cpu 保存任务私有启用位，克隆保留，新建任务默认关闭；寄存器恢复不授予启用权限。
  仅在用户 #UD 的冷路径检查已启用模块和精确 UD2/TR 四字节槽。禁用、错误函数号、
  未知模块或改变标记仍形成原始 SIGILL。普通指令和 syscall 路径不增加 ISA 动态分派。
- 识别 NativeCall 仅是 transport 结果，不是完整 stub 或资源授权。后续 Session 必须
  在任何效果之前检查完整可执行 stub、页身份/版本及原资源权限；本轮没有绕过原授权。
- 现有 last trap / orig_rax 在已识别调用时保留，完整 x87/SSE、TLS 和任务状态继续
  由原 KVM 保存恢复。未修改 monitor mailbox 或异常汇编。

## 验证

Runtime 5 项单元测试（含 2 项新契约测试）与严格 clippy 通过；Linux/amd64 KVM
all-targets 与 product 严格 clippy、Apple product 和 Linux/ARM product 构建通过。
首次平台检查发现 x86 依赖只在 Linux/amd64 存在，随后将对应字段/操作按原 target cfg
隔离，没有为了非执行宿主额外引入 x86 monitor 依赖。失败及修正日志均保留。

PVE 上 4 项真实 Cpu 硬件测试通过，包括 2 项新入口用例和原 COW/权限、死循环抢占：

- 三种模块的禁用 SIGILL、启用 NativeCall、原 PC/module/function、SysV 参数。
- x87/SSE、FS/GS、callee-saved 寄存器及原 trap/error/address/orig_rax 保留。
- 同一 worker/VM 上新任务不能继承权限，克隆任务保持未提交调用并可恢复。
- 按约定完成后真实 RET 弹栈，随后 syscall 入口可正常运行；返回值及 fallback 正确。
- 未知函数/模块及损坏标记拒绝。构建脚本先要求两个新测试确实存在，再运行全部 CPU 用例。

最终源码重新构建后通过：4 passed / 0 failed，194ms、CPU 121ms、peak 1.7M、swap 0B。
全程 Mac 编译；PVE CPUQuota=100%、MemoryMax=384M、MemorySwapMax=0、TasksMax=64、
RuntimeMaxSec=90s、Nice=15。没有打开宿主媒体设备，也没有启动命名 guest 环境。
结束后宿主 running，可用内存 1244MiB，memory PSI 的 10/60/300 秒均值为 0。

可复现构建入口：`scripts/build-amd64-kvm-tests.py --media-entry-only`，传入同脚本原有
out/llvm-ar 和交叉编译环境；包内 SHA256SUMS 校验后执行 run-tests.sh。新模式只打包
KVM CPU 测试，不重复已有 Runtime ELF/rootfs/应用矩阵。构建记录包含实际产物摘要。

## 下一步边界

Session 当前 profile::argument 经过 syscall 解码，不能用于原生调用；原 registry
又仅校验 ARM 五条指令的 stub。下一批需要按编译期 ABI 接通原生参数/返回和 stub
授权，选择性提供 audio auxv/caps，随后构建 amd64 ALSA stub 并验证原音频服务。
只有这些步骤及实际后端验证完成后，才解除对应产品开关；GPU/video 同样需要各自验收。

[完整构建、硬件结果、源码摘要和宿主状态](amd64-media-entry-20261204/)。
