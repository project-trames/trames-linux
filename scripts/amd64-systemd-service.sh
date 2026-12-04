#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-or-later
set -eu
n=0
while ! test -S /run/systemd/private; do
    n=$((n + 1))
    test "$n" -lt 120
    sleep .5
done
test "$(cat /proc/1/comm)" = systemd
state=$(systemctl is-system-running --wait)
test "$state" = running
printf 'SYSTEM_STATE:%s\n' "$state"
systemctl --failed --no-pager
test -z "$(systemctl list-units --state=failed --no-legend --plain --no-pager)"
mkdir -p /root/trames-amd64-systemd-validation
rm -f /root/trames-amd64-systemd-validation/started /root/trames-amd64-systemd-validation/stopped
cat > /run/systemd/system/trames-amd64-validation.service <<'UNIT'
[Unit]
Description=Trames amd64 service lifecycle validation
[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/bin/sh -c 'echo started >> /root/trames-amd64-systemd-validation/started'
ExecStop=/bin/sh -c 'echo stopped >> /root/trames-amd64-systemd-validation/stopped'
UNIT
printf 'SYSTEMD_STAGE:daemon-reload\n'
systemctl daemon-reload
printf 'SYSTEMD_STAGE:start\n'
systemctl start trames-amd64-validation.service
test "$(systemctl is-active trames-amd64-validation.service)" = active
test "$(wc -l < /root/trames-amd64-systemd-validation/started)" = 1
printf 'SYSTEMD_STAGE:restart\n'
systemctl restart trames-amd64-validation.service
test "$(systemctl is-active trames-amd64-validation.service)" = active
test "$(wc -l < /root/trames-amd64-systemd-validation/started)" = 2
test "$(wc -l < /root/trames-amd64-systemd-validation/stopped)" = 1
printf 'SYSTEMD_STAGE:stop\n'
systemctl stop trames-amd64-validation.service
state=$(systemctl is-active trames-amd64-validation.service) || test "$state" = inactive
test "$state" = inactive
test "$(wc -l < /root/trames-amd64-systemd-validation/stopped)" = 2
printf 'SYSTEMD_STAGE:start\n'
systemctl start trames-amd64-validation.service
test "$(systemctl is-active trames-amd64-validation.service)" = active
test "$(wc -l < /root/trames-amd64-systemd-validation/started)" = 3
printf 'systemd-service-amd64 ok\n'
