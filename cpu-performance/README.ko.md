# CPU Performance Governor (`dev2` Rocky Linux 9.6)

언어: [English](README.md) | **한국어**

이 문서는 `dev2` 호스트(`Rocky Linux 9.6`, `intel_cpufreq` 및 passive `intel_pstate`)에서 재부팅 후에도 CPU frequency governor가 `performance`로 고정되도록 만든 최종 원리, 유지보수자용 SSOT·변경 가이드, 그리고 조사 과정의 보조 스크립트를 정리한 문서입니다 ([RND-2534](http://jira.cubrid.com/browse/RND-2534)).

## 권장 도구: `cpuperf-tui`

`TuneD`, `tuned-ppd`, `cpupower.service`, `force-cpu-performance.service`, 커널 `sysfs` 5개 레이어 전체를 점검·검증·전환할 때는 [vimkim/cpuperf-tui](https://github.com/vimkim/cpuperf-tui) 사용을 권장합니다.

```bash
uv tool install git+https://github.com/vimkim/cpuperf-tui
cpuperf status
cpuperf verify --expect server-performance
cpuperf plan --mode server-performance   # 또는 tuned:balanced, cpupower:schedutil, desktop-ppd
cpuperf apply --mode server-performance
cpuperf tui
```

`tuned-ppd.service` 차단 여부를 함께 점검하고, 비-`performance` 모드로 전환할 때 `force-cpu-performance.service`를 자동으로 비활성화해 재부팅 후 설정이 되돌아가는 실수를 방지합니다.

## 최종 결론: `performance`가 재부팅 후에도 고정된 원리

### 진짜 근본 원인 (`tuned-ppd` D-Bus 활성화)

Rocky Linux 9에는 서로 다른 **두 개의 영구 전원 정책 레이어**가 공존했습니다.

1. **TuneD**: `/etc/tuned/active_profile`
2. **TuneD Power Profiles Daemon 호환 브리지 (`tuned-ppd`)**: `/etc/tuned/ppd_base_profile`, `/etc/tuned/ppd.conf`

`tuned-adm profile throughput-performance`를 적용하고 `multi-user.target`을 사용하며 `cpupower.service`를 비활성화했더라도, D-Bus 시스템 서비스 파일은 여전히 Power Profiles API를 `tuned-ppd.service`로 연결하고 있었습니다.

- `/usr/share/dbus-1/system-services/org.freedesktop.UPower.PowerProfiles.service` (`SystemdService=tuned-ppd.service`)
- `/usr/share/dbus-1/system-services/net.hadess.PowerProfiles.service` (`SystemdService=tuned-ppd.service`)

데스크톱이나 포털 프로세스가 Power Profiles D-Bus API를 조회할 때마다 D-Bus가 `tuned-ppd.service`를 on-demand 기동했습니다. 이때 `tuned-ppd`의 `initialize()` 경로가 과거에 저장돼 있던 `/etc/tuned/ppd_base_profile`(`balanced`)을 읽어 TuneD 프로파일을 `balanced`로 덮어썼고, 모든 CPU가 `schedutil`로 복귀한 뒤 그 상태가 `/etc/tuned/active_profile`에 저장되어 이후 재부팅에도 유지되었습니다.

### `dev2` 최종 적용 구성 (2026-07-15 적용)

최종 해결책은 `tuned.service`를 단일 부팅 정책 소유자로 두고, `tuned-ppd`를 중립화·차단한 뒤, 부팅 후단 강제 가드를 추가하는 것입니다 (`2026-12-07` 재부팅 후에도 `performance` 유지 확인):

1. **단일 주 정책 소유자 (`tuned.service`)**:
   - `tuned.service`를 `enabled`/`active`로 유지하고 `tuned-adm profile throughput-performance`를 적용합니다 (`governor=performance`, `energy_perf_bias=performance`, `min_perf_pct=100`, `energy_performance_preference=performance`).
   - `cpupower.service`는 `disabled`로 유지하며(`tuned.service`가 `cpupower.service`와 conflict 선언), `/etc/sysconfig/cpupower`는 아래와 같이 설정합니다.
     ```ini
     CPUPOWER_START_OPTS="frequency-set -g performance"
     CPUPOWER_STOP_OPTS=""
     ```
2. **`tuned-ppd` 무력화 및 차단 (결정적 조치)**:
   - `/etc/tuned/ppd_base_profile`을 `performance`로 변경합니다.
   - `/etc/tuned/ppd.conf`(`[main]`)의 `default`를 `performance`로 변경합니다.
   - `tuned-ppd.service`를 비활성화하고 mask하여 D-Bus 활성화로 TuneD가 `balanced`로 되돌려지지 않게 막습니다.
     ```bash
     sudo systemctl disable --now tuned-ppd.service
     sudo systemctl mask tuned-ppd.service
     ```
3. **부팅 후단 가드 (`force-cpu-performance.service`)**:
   - `/usr/local/sbin/force-cpu-performance`가 `/sys/devices/system/cpu/cpu[0-9]*/cpufreq/scaling_governor`, `energy_performance_preference`에 `performance`를, `/sys/devices/system/cpu/intel_pstate/min_perf_pct`에 `100`을 기록합니다.
   - `/etc/systemd/system/force-cpu-performance.service`(`Type=oneshot`, `After=tuned.service cpupower.service power-profiles-daemon.service tuned-ppd.service`, `WantedBy=multi-user.target`)가 부팅 순서 말단에 이를 재적용합니다.

## 유지보수자 가이드: SSOT 및 정책 변경 방법

### `dev2`에서 SSOT는 무엇인가?

- **주 정책 SSOT**: `tuned.service`입니다. `sudo tuned-adm profile <프로파일>`로 변경하며, 상태는 `/etc/tuned/active_profile`에 저장됩니다 (`/etc/tuned/profile_mode`는 `manual`).
- **가장 중요한 주의사항 (부팅 강제 가드)**: `/etc/systemd/system/force-cpu-performance.service`가 매 부팅마다 `tuned.service` 이후에 실행되어 `/usr/local/sbin/force-cpu-performance`로 `scaling_governor=performance`, `energy_performance_preference=performance`, `min_perf_pct=100`을 강제합니다. **따라서 `performance`가 아닌 프로파일/governor로 바꿀 때 `force-cpu-performance.service`를 끄거나 제거하지 않으면, 다음 재부팅 후 다시 `performance`로 덮어써집니다.**

### 레이어별 역할 및 수정 영향표

| 구성 요소 / 경로 | `dev2`에서의 역할 | 수정 시 동작 방식 |
|---|---|---|
| `tuned.service` (`/etc/tuned/active_profile`) | **활성 SSOT** (`enabled` / `active`, `throughput-performance`) | `sudo tuned-adm profile <프로파일>`로 TuneD 프로파일을 변경합니다. |
| `force-cpu-performance.service` (`/usr/local/sbin/force-cpu-performance`) | **부팅 강제 덮어쓰기 가드** (`enabled` / `active (exited)`) | `performance` 이외의 governor로 바꾸려면 먼저 `systemctl disable --now force-cpu-performance.service`(또는 삭제)해야 합니다. |
| `tuned-ppd.service` (`/etc/tuned/ppd_base_profile`, `/etc/tuned/ppd.conf`) | **차단됨 (`masked`)** | D-Bus Power Profiles 요청이 TuneD를 리셋하지 못하게 막습니다. 데스크톱 GNOME/PPD 전원 전환을 다시 쓸 때만 unmask 합니다. |
| `cpupower.service` (`/etc/sysconfig/cpupower`) | **비활성 (`disabled`)** | 서비스가 꺼져 있으므로 `/etc/sysconfig/cpupower`만 고쳐도 반영되지 않습니다 (`tuned.service`와 conflict 관계). |
| `/etc/default/cpupower` | **무시되는 레거시 파일** | `2025-09-11` Debian 스타일 시도 때 남은 파일로, Rocky Linux 9에서는 읽지 않습니다. |

### 시나리오별 정책 변경 절차

- **시나리오 A — 다른 `performance` 기반 TuneD 프로파일로 변경** (예: `latency-performance`, `hpc-compute`):
  ```bash
  sudo tuned-adm profile latency-performance
  ```
  다른 구성은 건드릴 필요가 없습니다 (`force-cpu-performance.service`와 충돌하지 않으며 `tuned-ppd.service`도 계속 `masked` 유지).

- **시나리오 B — 서버 모드에서 비-`performance` TuneD 프로파일로 변경** (예: `balanced` / `schedutil`, `powersave`):
  1. 재부팅 시 `performance`로 되돌아가지 않도록 부팅 강제 가드를 비활성화(필요 시 삭제)합니다.
     ```bash
     sudo systemctl disable --now force-cpu-performance.service
     # 완전 삭제가 필요한 경우:
     # sudo rm -f /etc/systemd/system/force-cpu-performance.service /usr/local/sbin/force-cpu-performance
     # sudo systemctl daemon-reload
     ```
  2. 원하는 TuneD 프로파일로 전환합니다.
     ```bash
     sudo tuned-adm profile balanced
     ```
  3. `tuned.service`만 단일 SSOT로 남도록 `tuned-ppd.service`는 `masked`, `cpupower.service`는 `disabled`로 유지합니다.

- **시나리오 C — TuneD 대신 `cpupower.service`로 governor를 직접 관리하도록 전환**:
  1. 시나리오 B 1단계처럼 `force-cpu-performance.service`를 비활성화/삭제합니다.
  2. `tuned.service`를 끕니다.
     ```bash
     sudo systemctl disable --now tuned.service
     ```
  3. `/etc/sysconfig/cpupower`에 원하는 governor를 지정합니다.
     ```ini
     CPUPOWER_START_OPTS="frequency-set -g <governor>"
     CPUPOWER_STOP_OPTS=""
     ```
  4. `cpupower.service`를 활성화하고 시작합니다.
     ```bash
     sudo systemctl enable --now cpupower.service
     ```

- **시나리오 D — GNOME / 데스크톱 Power Profiles (PPD) 전환 기능 복원**:
  아래 [롤백](#롤백) 절차를 따릅니다.

## 이전 시도 이력 (`RND-2534`)

| 날짜 | 시도 내용 | 실패 원인 |
|---|---|---|
| `2025-09-11` | `/etc/default/cpupower`(`governor='performance'`) 작성 및 `systemctl enable cpupower` | Rocky Linux 9의 `cpupower.service`는 Debian/Ubuntu의 `/etc/default/cpupower`가 아닌 `/etc/sysconfig/cpupower`(`CPUPOWER_START_OPTS`)를 사용하며, `tuned.service`와 conflict 관계입니다. |
| `2025-11-19`, `2026-05-12` | `sudo tuned-adm profile throughput-performance` 단독 실행 | `/etc/tuned/active_profile`만 바뀌고 `/etc/tuned/ppd_base_profile=balanced`는 남아 있어, 이후 `tuned-ppd` D-Bus 활성화 시 `balanced`/`schedutil`로 덮어써졌습니다. |
| `2026-07-06` | `apply-performance-governor-no-reboot.sh` 실행 (커밋 `fd300d4`) | `cpupower.service` 비활성화 및 `tuned.service` 전환으로 서비스 충돌은 해소했으나, `tuned-ppd`를 갱신·mask하지 않아 당일 `14:09` 적용 후 `16:47`에 `tuned-ppd`에 의해 `balanced`로 복귀했습니다. |
| `2026-07-15` | `tuned-ppd` RCA + mask + 부팅 가드 적용 | `ppd_base_profile` / `ppd.conf` 갱신, `tuned-ppd.service` mask, `force-cpu-performance.service` 활성화 후 재부팅 간 유지 확인 (`2026-12-07` 재부팅 후에도 `performance` 유지). |

## 이 디렉터리의 스크립트 안내 (레거시 참고용)

> **참고**: 아래 두 셸 스크립트는 2026년 7월 조사 당시의 **레거시 참고용 스크립트**이며, 평상시 호스트 점검·검증·전환은 [cpuperf-tui](https://github.com/vimkim/cpuperf-tui) 사용을 권장합니다.

- `collect-cpupower-info.sh`: CPUfreq, TuneD, `cpupower`, 커널, 서비스 상태, 부팅 순서, 저널 로그를 수집합니다. 변경 전/후 및 재부팅 후 실행해 실효 governor와 서비스 소유권을 비교할 때 사용합니다.
- `apply-performance-governor-no-reboot.sh`: `2026-07-06` 시점의 무재부팅 TuneD 전환 스크립트입니다. `/root/cpupower-fix-backup/<timestamp>/`에 기존 상태를 백업하고 `CPUPOWER_STOP_OPTS`를 비운 뒤 `cpupower.service`를 비활성화하고 `tuned.service`를 `throughput-performance`(필요 시 로컬 `server-performance` 폴백)로 전환합니다.
  - **한계**: 이 스크립트 단독으로는 `/etc/tuned/ppd_base_profile`·`/etc/tuned/ppd.conf` 수정, `tuned-ppd.service` mask, `force-cpu-performance.service` 설치를 수행하지 않습니다. `tuned-ppd`가 설치된 Rocky 9 호스트에서는 아래 `tuned-ppd` 차단 명령도 함께 적용해야 합니다.

### 사용 방법

현재 상태 수집:

```bash
./collect-cpupower-info.sh | tee collected-before.txt
```

무재부팅 TuneD 전환 스크립트 실행:

```bash
sudo ./apply-performance-governor-no-reboot.sh
```

`tuned-ppd.service` 중립화 및 차단 (`tuned-ppd`가 있는 호스트 필수):

```bash
printf 'performance\n' | sudo tee /etc/tuned/ppd_base_profile
sudo sed -i 's/^default=.*/default=performance/' /etc/tuned/ppd.conf
sudo systemctl disable --now tuned-ppd.service
sudo systemctl mask tuned-ppd.service
```

재부팅 후 상태 재수집:

```bash
./collect-cpupower-info.sh | tee collected-after-reboot.txt
```

### 주의사항

- `apply-performance-governor-no-reboot.sh`는 root 권한으로 실행해야 하며 `/root/cpupower-fix-backup/<timestamp>/` 아래에 백업을 저장합니다.
- 두 스크립트 모두 systemd 기반 호스트에 TuneD와 `cpupower` 도구가 설치되어 있다고 가정합니다.
- 생성되는 `collected-*.txt` 파일은 증거 출력물이므로 Git에 커밋하지 않습니다.

## 검증 및 롤백

### 검증

```bash
tuned-adm active
tuned-adm verify
cat /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor | sort -u
systemctl is-enabled tuned.service cpupower.service tuned-ppd.service force-cpu-performance.service
```

`dev2`에서의 기대 출력:

```text
Current active profile: throughput-performance
Verification succeeded, current system settings match the preset profile.
performance
enabled
disabled
masked
enabled
```

### 롤백

데스크톱(GNOME) Power Profiles 전환 동작을 다시 활성화해야 할 경우:

```bash
sudo systemctl unmask tuned-ppd.service
sudo systemctl disable --now force-cpu-performance.service
sudo rm -f /etc/systemd/system/force-cpu-performance.service /usr/local/sbin/force-cpu-performance
sudo systemctl daemon-reload
sudo tuned-adm profile balanced
printf 'balanced\n' | sudo tee /etc/tuned/ppd_base_profile
# 선택 사항: /etc/tuned/ppd.conf.bak.<timestamp> 백업으로 /etc/tuned/ppd.conf 복원
```
