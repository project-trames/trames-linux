# amd64 Vulkan Session 桥

2026-12-04，独立 `research/amd64-kvm`。Runtime
`e0acbc4cc33726010c32d9d32676a7bee1b33208` 将 Vulkan 私有入口接到生产 Session；仍为 amd64-on-amd64 KVM，
没有新增解释器或运行期 ISA 分派。

本批验证调用桥和内存边界，没有创建 native Vulkan instance/device，也没有提交
GPU 工作。Linux CLI 的 amd64 Vulkan 开关仍拒绝，待 guest ICD 和真实计算验证
后再开放；不能据此宣称 GPU/桌面完成。

## 实现

- Session 接受显式 Vulkan 选项并发布 `AT_TRAMES_VULKAN=0x10006`。沿用此前
  验证的 SysV 参数、RAX/RDX 返回、完整 17 字节 stub 授权和硬件 RET。
- `trames-vulkan/guest/calls-amd64.S` 提供规范入口；验收 ELF 直接链接该源码。
  原完整 ICD C 实现仍在产品仓库，本批尚未改其构建和发布。
- GPU Pending 在编译期选定的 user-memory view 下读取参数、处理内部指针，
  包含重试和 parked-job 完成路径；无 epoch 的测试路径也使用同一视图。
  ARM 的 view 就是原 provider，不增加运行期架构判断或协调线程。
- amd64 view 转发共享映射能力与原页身份。worker 仍不能改映射，只有原 owner
  在既有 checkpoint 边界导入；否则 capability 被默认实现吃掉，会重复退回
  checkpoint。范围检查拒绝非 canonical/tagged 地址，权限和共享字节归原 provider。
- distro ICD 安装器以编译期 `SelectedAbi::ELF_MACHINE` 校验文件；保留原原子替换、
  相同 inode 和 manifest 更新行为。其他未接入的图形/视频 SDK 仍使用原 ARM 校验。

## 验证

- Mac 上 user ABI 内存测试 6 项通过，其中新增共享映射测试确认 worker 拒绝、
  owner 导入、错误地址无副作用、两个地址空间共享字节及只读权限保留。
- ICD/SDK 安装测试分别用 amd64 和 ARM profile 运行，各 7 项通过；错误架构
  不覆盖已有库和 manifest。两种 Session profile 的 Apple 编译检查通过。
- Linux/ARM 产品编译检查通过。Runtime 两种 profile 的 Session/distro 严格
  clippy、Linux/amd64 Session example 与产品 CLI 严格 clippy 全部通过。

PVE 的真实生产 Session，1、2、4 worker 分别通过：

- 无 display 的 operation 79 查询正确写出三个字，后方哨兵不被改写；支持原
  128 字节记录与 8 字节 compact record。
- 未对齐/跨页合法入口成功；伪造完整入口 SIGILL。非法记录长度返回
  VK_ERROR_UNKNOWN；无 instance 调用返回 VK_ERROR_INITIALIZATION_FAILED。
- 带高位标签的记录、内部输出指针、高地址及只读输出页产生 SIGSEGV；信号
  返回后正常调用继续成功。
- 两个 pthread 并发调用、fork 内调用和 exec 后 auxv/调用均通过。
- 关闭 Vulkan 后 auxv 为零，私有调用产生 SIGILL。

三组启用测试分别 55/56/56 次 syscall，关闭测试 8 次；全部退出 0、guest stderr
为空。整批 587ms，CPU 551ms，内存峰值 5.9M，测试 swap 0B。

全部在 Mac 交叉编译，PVE 仅运行 SHA256 校验后的产物。使用独立 systemd 单元，
CPUQuota=100%、CPUWeight=1、MemoryMax=384M、MemorySwapMax=0、TasksMax=64、
RuntimeMaxSec=90s、Nice=15。未安装宿主包或改变其显示/媒体配置。结束后宿主 running、零 failed 单元，
可用内存 1261MiB，memory PSI 10/60/300 秒均值均为零。

## 复现及后续

```sh
CARGO_TARGET_DIR=../linux-product-build python3 scripts/build-amd64-session-tests.py \
  --vulkan-only --out ../vulkan-session-acceptance \
  --llvm-ar /path/to/llvm-ar \
  --musl-include ../musl-amd64/include --musl-lib ../musl-amd64/lib
```

上传 bundle，在上述受限服务中运行 run-tests.sh。guest ELF 含私有 UD2/TR 指令，
**不能直接在 native host 执行**；本批没有 native Vulkan 对照结果。

PVE 有 i915/renderD128，但检查时没有已安装的 Vulkan ICD manifest。下一批需
构建 amd64 guest ICD，准备私有目录内的宿主驱动依赖，先验证无窗口的真实
instance/device、buffer、compute/同步与释放，再扩大至窗口呈现。异步 GPU job、
真实设备共享映射与长期并发尚未硬件验收；这次只证明相关 Session 接口已接入。

[构建、单元、静态检查、硬件输出与宿主状态](amd64-vulkan-session-20261204/)。
