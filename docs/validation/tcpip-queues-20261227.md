# Wire TCP queues on Linux Hosted KVM — 2026-12-27

Two independent `trames run` processes transferred and checked 33,565,696
bytes **in each direction** per trial over eight TCP connections to one
listening port. Three passes of ten trials completed with identical
[results](tcpip-queues-20261227/result.json), covering 240 connections
and 2,013,941,760 application bytes. Each pass used a new pair of processes
and a new private network for each row and address family.

The tested Linux revision was [c927165](https://github.com/project-trames/trames-linux/commit/c9271653705ddd145346986bdf6c9c43db26f7e9).
It pins [Runtime 84fd4613](https://github.com/project-trames/trames-runtime/commit/84fd4613c3521b4c68f88b9a682e593cdafc1a14)
with [trames-tcpip 0.6.0](https://github.com/project-trames/trames-tcpip/commit/1158577a550fa870b5d5b09c31d35c4541a7527c).
The host was an AArch64 Ubuntu 24.04 VM with six logical CPUs, Linux
7.0.0-44-generic and working nested KVM. The JSON includes the SHA-256
digests of the release runner and static test executable.

## Results

CPU affinity controls the width advertised by each process. The `--cpus`
option controls the number of virtual CPUs per instance. The queue count
depends on the smaller advertisement and the actual flows.

| Client CPUs | Server CPUs | vCPUs each | Negotiated width | IPv4 data streams | IPv6 data streams |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 6 | 6 | 2 | 6 | 4 | 5 |
| 1 | 5 | 1 | 1 | 1 | 1 |
| 4 | 2 | 2 | 2 | 2 | 2 |
| 4 | 6 | 4 | 4 | 3 | 4 |
| 6 | 6 | 1 | 6 | 4 | 5 |

The [test program](tcpip-queues-20261227/exchange.c) uses TCP source ports
35000–35007 on node 2 and destination port 34000 on node 3. Each thread
sends or receives 128 records of 32,779 bytes. The pattern varies with
the connection, record and byte offset. The reply transforms every byte.
Both sides check the payload, read `TCP_INFO` halfway through the transfer,
then resume and check orderly shutdown and EOF.

The [driver](tcpip-queues-20261227/verify.py) waits for both applications at
the halfway barrier. It reads both live `mq-ID` records and counts connected
Unix streams at the two private listener paths in `/proc/net/unix`.
Each direction has the ordinary stream for ARP or NDP plus one stream
per distinct index returned by this revision's `QueueMap` with seed zero.
For example, at width six the IPv4 indices are 1, 1, 4, 4, 2, 5, 4, 4.
The IPv6 indices are 1, 2, 4, 2, 0, 1, 2, 5. The driver compares both
directions with the expected count. It disables NAT and publishes no
host ports.

These checks cover real application I/O, queue negotiation, collisions
and control operations. The stream counts do not measure CPU concurrency.
See the [Runtime measurements](https://github.com/project-trames/trames-runtime/blob/84fd4613c3521b4c68f88b9a682e593cdafc1a14/docs/validation/trames-tcpip-queues-20261227.md)
for library throughput and latency. These trials make no performance claim
for physical NICs, Guest virtio or the OCI backend.

## Reproduction

Use the Linux checkout with its pinned Runtime and an AArch64 KVM host
with six allowed logical CPUs, a static C toolchain, `taskset` and Python 3.
The test limits affinity only for its own child processes. Temporary files
and network sockets are private to the run.

```sh
python3 runtime/scripts/build-guest-cli.py
cargo build --release --locked -p trames-linux-app --bin trames
python3 -IB docs/validation/tcpip-queues-20261227/verify.py target/release/trames
```
