# amd64 named-environment Vulkan

2026-12-04，独立 `research/amd64-kvm`。Runtime pin
`05520a706fd13a3a8a043bdff3f104b85db7b5cf`。

命名环境现在可显式开启 `components.vulkan=true`，在启动 guest 前准备匹配
glibc/musl 的 ICD。amd64 的默认 `auto` 保持关闭；ARM 原有默认和 SDK 路径保持。
新增逻辑仅在启动阶段执行，ISA 仍由编译选择，没有增加 syscall/GPU 热路径判断。

## 实现

- Runtime 复用原始 VFS 和 Vulkan 安装器，选择 bundle 内的编译目标 ISA 与
  guest loader 对应 libc。音频准备也复用同一内部 helper。
- Bundle 缺失时读取已安装库，最多 4 MiB，验证后交回原安装器。错误 ISA 不覆盖
  旧库；相同字节保留 inode，缺失的 manifest 可修复；读取失败也关闭 FD。
- CLI 默认使用可执行文件旁的 `guest/amd64/<glibc|musl>/libtrames_vulkan_icd.so`，
  `TRAMES_GUEST_ASSETS` 可覆盖 bundle 根目录。显式 `--vulkan-icd` 优先。
- 关闭组件不再准备库，撤销 runtime 能力但保留 SDK 和用户文件。
- 构建器增加匹配 guest shell 和 read-file 工具，仅用于命名环境验收。

## 验证

Mac 交叉构建，PVE 只运行预编译产物。沿用前两批的 Intel UHD 600 私有 Mesa 驱动、
原始 ICD、compute C 和 shader，没有安装或替换宿主包。每组在独立临时 registry
内运行，CPUQuota=100%、低优先级、MemoryMax=512M、MemorySwapMax=0、TasksMax=64、
RuntimeMaxSec=90s。两种 libc 顺序执行。

glibc 与 musl 各五组均通过：

1. 保留默认配置，启动不安装 ICD 或 manifest。
2. 显式开启但资源缺失或 ISA 错误，启动失败。
3. 自动安装匹配 ICD，逐字节导出核对，真实 coherent GPU 计算与 native 输出一致。
4. 删除 bundle 来源后重启，复用已安装 ICD，再次通过 GPU 计算，用户文件保留。
5. 关闭组件后能力拒绝检查通过，SDK 与用户文件仍保留。

实际测试以空 bundle 覆盖模拟第 4 项的来源缺失，不修改原始 bundle。
计算检查包含三个普通 round、两个 specialization/semaphore round，每轮核对
4096 个 uint32，以及并发 pipeline、remap、offset 和 semaphore 生命周期。
musl guest 与 GNU native 使用同一 C 源码、不同 ELF；host 驱动仍是 GNU，
没有声称 musl-host 驱动验证。

| guest | 批次时长 | CPU 时间 | 内存峰值 | 测试 swap |
| --- | --- | --- | --- | --- |
| glibc | 6.184s | 5.734s | 42M | 0B |
| musl | 4.893s | 4.492s | 58.2M | 0B |

这些是验收批次用量，不是性能基准。结束宿主 running、无 failed 服务、可用内存
1261 MiB，memory PSI 三个均值均为零。自记录的 10:27:10 UTC 开始，没有匹配
i915/DRM/GPU/OOM 的新增内核日志。宿主既有 swap 用量与测试 swap 分开记录。

首轮 glibc 检查发现直接将 Vulkan supported 设为 true 会使默认 Auto 意外开启。
已修正为 amd64 仅显式 true 开启，最终两种 libc 均保留默认值进行验证。
仅清除了本批已确认失败的测试单元状态。

Runtime distro 测试 AMD/ARM 各 57 项通过；最终 audio helper 回归各 3 项通过，
两 profile 严格 clippy 通过。Linux 产品 Apple check、Linux ARM check、Linux AMD
严格 clippy 及 GNU 交叉构建均通过。记录保留最终通过日志，没有因文档变更重跑
无关 CPU、网络或音频硬件矩阵。

## 复现与边界

在 [glibc 构建](amd64-vulkan-compute-20261204.md) 参数上增加
`--shell /path/to/amd64-glibc-sh`，musl 再使用
`--musl-sysroot /path/to/alpine-sysroot --shell /path/to/alpine-busybox`。
两者使用独立 `--out`。上传 bundle 后执行
`validate-amd64-vulkan-environment.py`，先校验 SHA256SUMS。

本批完成 headless 命名环境接入。窗口呈现、桌面集成、长期 GPU 负载、video 和
原生 compute/allocator 加速器仍需后续接入或验收。

[构建来源、校验和、实机结果与本地检查日志](amd64-managed-vulkan-20261204/)。
