# amd64 glibc ICD 与真实 Vulkan 计算

2026-12-04，独立 `research/amd64-kvm`。Runtime 保持上一批已发布的
`e0acbc4cc33726010c32d9d32676a7bee1b33208`，本批没有修改 Runtime 执行逻辑。

**真实 Intel UHD Graphics 600 原生/KVM 计算对照通过**，开放 amd64 前台
`run --vulkan-icd` 与 `--vulkan`。全部使用 amd64-on-amd64 KVM，未使用解释器、
软件 Vulkan 或 guest Linux kernel；没有运行期 ISA 分派。

## 构建与来源

- `scripts/build-amd64-vulkan-tests.py` 在 Mac 上交叉编译完整 glibc ICD、原始
  Vulkan compute 客户端和 GNU 动态链接的 Runtime CLI。复用 product checkout
  的 `accelerator/vulkan` C/`.inc` 前端，链接当前 Runtime 的规范 amd64 stub；
  没有复制或改写 ICD 实现，也没有改动原产品工作树。
- 原前端返回二字段结构，amd64 使用 RAX/RDX，三个 C 参数使用 RDI/RSI/RDX；
  该规范入口已在上一批通过完整字节授权、非法指针、线程/fork/exec 验证。
- SDK 为 ELF64 amd64 ET_DYN，约 209KiB，只依赖 guest libc.so.6。guest 原始
  Vulkan loader 为 Debian `libvulkan1 1.4.309.0-1`；guest libc/sysroot 沿用
  [glibc PCM 验证](amd64-alsa-pcm-20261204.md) 的已验证资源。
- compute 客户端和 shader 源来自 product `eaf09206`，构建记录包含完整提交、
  源文件/规范 stub/产物哈希，相关 product 源码无未提交变更。SPIR-V 复用此前
  生成的 shader，其 SHA256 记录在 build.json；本批未重新编译 shader。原始
  客户端逐个检查默认及 specialization 常量的计算结果，验证该 shader 契约。
- 私有 Intel ICD 来自 Debian `mesa-vulkan-drivers 25.0.7-2+deb13u1`。Mesa 与
  loader 包经官方 HTTPS 下载，SHA256 与已保存 Debian Packages 索引一致。
  仅解包，不执行安装脚本；不在 PVE 安装、升级或替换宿主包。
- PVE 原有 libvulkan 和全部 Intel ICD 动态依赖可用。测试通过显式
  VK_DRIVER_FILES 选择私有目录内的 libvulkan_intel.so，不改系统 ICD 目录。
  原生及 guest 都报告 `Intel(R) UHD Graphics 600 (GLK 2) (type=1)`。

## 实测

原始客户端包含三个普通 compute round 和两个 specialization/semaphore round，
每轮逐个检查 **4096 个 uint32 值**。两种模式分别在 native、KVM 1 worker、
KVM 4 worker 运行，guest stdout 与对应 native 完全一致：

- 显式 flush/invalidate；coherent 映射不调用 flush/invalidate，仍保留独立 CPU
  输入与 GPU 输出范围。映射 unmap/remap 后 CPU 写入保留。
- 两个 pipeline 调用方并发编译，使用默认及乱序 specialization 常量；同时
  有活跃 CPU peer。1 worker 下也完成，结果与 native 一致。
- binary semaphore 链、复用及空提交；command/fence 的正常生命周期。
- 部分映射、偏移 flush/invalidate、remap 数据保留、未对齐 map offset 的指针
  对齐契约，以及 device/instance/resource 正常销毁。

最终脚本在一次性根目录中验证产品安装路径：先删除 fixture 中的 ICD 和
manifest，再由首个 `--vulkan-icd` 启动真实程序并安装。随后 `--vulkan` 使用
已安装库，下一次显式安装保留相同 inode；安装后的文件逐字节与输入 SDK 比较。
测试结束清理该临时根目录。最后关闭 Vulkan 能力，原始 loader/ICD 返回
VK_ERROR_INCOMPATIBLE_DRIVER，客户端按预期成功退出。

首次七组计算/禁用用例通过：2.968s，CPU 2.894s，峰值 24.2M，swap 0B。
补上冷安装/重复安装/已安装库路径后的最终七组全部通过：**2.941s，CPU 2.853s，
峰值 25.4M，swap 0B**。这些是验收批次用量，不是吞吐或与 native 的性能比。

全部在 Mac 编译；PVE 只运行校验 SHA256 的产物，顺序执行测试。
CPUQuota=100%、CPUWeight=1、MemoryMax=512M、MemorySwapMax=0、TasksMax=64、
RuntimeMaxSec=90s、Nice=15、LimitCORE=0。结束时宿主 running、零 failed 服务，
memory PSI 各均值为零；该测试时间段内没有新增匹配 i915/DRM/GPU/OOM 的内核
日志。宿主既有 swap 占用与测试 cgroup 的 0B swap 分开记录。

Apple/ARM 与 Linux/ARM 产品 check、Linux/amd64 CLI 严格 clippy 通过。Runtime
源码和 pin 未改变，复用上一批已通过的内存、Session/安装器和底层 CPU 验证，
没有重复完整 syscall/系统服务矩阵。

## 复现

准备上述 glibc/ALSA sysroot、单独解包的 Vulkan loader/Mesa sysroot、原产品源、
pinned Vulkan headers 与匹配原 compute 源的 SPIR-V：

```sh
CARGO_TARGET_DIR=../alsa-gnu-build python3 scripts/build-amd64-vulkan-tests.py \
  --product /path/to/trames \
  --headers /path/to/Vulkan-Headers/include \
  --shader /path/to/vulkan-compute.spv \
  --sysroot ../alsa-sysroot --vulkan-sysroot ../vulkan-sysroot \
  --out ../vulkan-compute-acceptance --llvm-ar /path/to/llvm-ar
```

上传 bundle，在上述限额服务内执行 `validate-amd64-vulkan.py`。该脚本明确要求
Intel 集成显卡；不能把软件 ICD 的通过当成本记录的硬件对照。

命名环境 Vulkan 仍未开放，musl ICD、窗口呈现和桌面尚待验收。没有宣称 Vulkan
完整一致性认证、长期稳定性或性能目标达成。coherent 结果不代表所有映射都是
零拷贝：KVM 仍拒绝导入任意驱动指针，保留原 sealed-file 导入与 coherent transfer
机制，详见 [内存契约](../architecture/presentation.md#cpu-and-gpu-memory-contracts)。

[包来源、构建摘要、两次硬件记录与宿主状态](amd64-vulkan-compute-20261204/)。
