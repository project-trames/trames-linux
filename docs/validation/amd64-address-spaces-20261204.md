# amd64 进程地址空间缓存与时间片准备

2026-12-04，独立 `research/amd64-kvm`。Runtime pin 保持
`6f0896ab57d0ac234ac97413220901cf0998887d`；改动仅在 Linux 产品的 amd64 KVM
后端，ARM/Apple 通过既有 cfg 隔离，没有运行时 ISA 分派或新增解释器。

## 问题与实现

Debian `apt-get update` 已越过文件锁和 DNS，但旧构建 300 秒超时。短采样显示
宿主上下文准备占主导；amd64 原先每次更换 mm 清空用户页表，在短时间片和多个
apt helper 之间重复缺页重建，而且新时间片在 restore/synchronize 前起算。

现在 worker 保留按原始 Memory identity 区分的页表、弱物理页引用、write tokens
和 mapping journal 版本。切回时复用 root；权限/解除映射/COW 等仍按原始 Runtime
journal 重新校验。缓存采用现有 ARM 同款 32 个地址空间、131072 个 leaf 元数据
阈值，在 mm 切换时淘汰最久未使用的非活动空间；单个活动空间仍可超过 leaf 阈值。
缓存不持有 guest RAM 强引用，也不改变原始内存租约和权限模型。

页表只在规范化停止点切换 CR3；PCID/PGE 仍关闭，原 monitor 在每次用户入口
执行 CR3 reload。被淘汰的 root 保留到观察到实际用户退出或 CPL3 中断检查点，
不能仅凭 KVM entry/exit 或 set_sregs 就释放旧页表；vCPU 关闭先于剩余 root 释放。

新时间片从 restore/synchronize 完成后开始，与 ARM 路径一致。跨短 syscall 保留的
预算继续计入宿主工作，显式 deadline 仍是硬上限；外部 kick、租约等待及异常
检查点契约不变。默认仍为 **2 ms**。此前只扩大到 20 ms 的临时对照在 40 秒内
仍未结束 apt，已经恢复；该实验没有保存 guest 部分 stdout，不能据此判断进展。

## 验证

全部产物在 Mac 交叉编译。PVE 仅运行私有低优先级 cgroup，CPUQuota=100%、
CPUWeight=1、Nice=15、MemorySwapMax=0；未安装宿主工具或调整其他服务。

- amd64 KVM 定向 9 项全部通过：相同 VA 的两个 mm 隔离，32 次 warm 切换保持
  root identity 且不增加 shadow fault；非活动 mm 的 mprotect/unmap/remap/fork
  COW 生效；超过 32 个 mm 的淘汰、flush 后释放和不持有已退役 guest RAM。
- 原有短 syscall 预算/更短 deadline、过期 deadline 不执行用户指令、外部中断、
  host byte lease 恢复、硬异常与隐藏断点任务归属回归通过。
- 测试 service 360 ms、CPU 215 ms、peak 2.7M、swap 0B；宿主 running、available
  1243 MiB，memory PSI 平均值 0。
- Linux/amd64 定向严格 clippy（lib/tests）、Apple guest-amd64 和 Linux/ARM 构建
  检查通过；边界检查、改动文件格式及 diff 检查通过。vendor smoltcp 原有警告保留。
- 同参数 25 秒 apt 追踪收集 10003 行，出现更多 helper exec/退出和连续数据读写；
  相比此前停在首个 InRelease 下载之后，已明显继续推进，但追踪自身仍是
  timeout=true/guest=-9，**不能作为 apt 验收通过**。service 25.132s、CPU 24.996s、
  peak 93.8M、swap 0B，宿主 running、available 1230 MiB。

这些是 debug/opt-level=0 构建下的功能和结构验证，短采样、热缓存及网络状态不
构成稳定性能倍率。正式 apt 更新、包安装及 Python/Node 验收另记实际退出结果。
原始记录、产物 SHA256 和源码 SHA256 见
[记录目录](amd64-address-spaces-20261204/)。

## 常规 CLI apt 更新结果

修复构建经正常 `env start → exec apt-get --error-on=any update → env stop →
inspect`，六条命令全部退出 0，最终 running=false。源、DNS 和签名验证保持原配置，
未改 guest 程序指令。输出读取 trixie、updates、security 三组索引并完成
`Reading package lists...`。全生命周期 **64.690 s**、CPU **64.133 s**、peak
**232M**、swap **0B**；宿主 running、available 1225 MiB，memory PSI avg10=0、
avg60=0.01。旧构建相同 300 秒上限超时；这证明该工作负载完成，不能把不同下载
缓存状态下的耗时比例当作通用性能提升。

实际 Python/Node 安装与 workload 仍待后续结果，不由 apt update 成功推断。
