# NVMe SSD 공간 할당 안내 (`dev2`)

언어: [English](README.md) | **한국어**

`dev2` 서버에서 기존 SATA SSD보다 빠른 디스크 I/O가 필요한 빌드, 테스트, 대용량 파일 작업을 위해 팀 공용 NVMe SSD 공간을 별도로 구성했습니다 ([RND-2534](http://jira.cubrid.com/browse/RND-2534)).

## 성능 기대치

대표 사양 기준으로 PCIe 4.0 NVMe SSD의 순차 읽기는 최대 **7,450 MB/s**, SATA SSD는 최대 **560 MB/s**이므로 최대 약 **13배** 차이가 날 수 있습니다. 다만 실제 성능은 SSD 모델, 작업 종류, 동시 사용량, 서버 구성에 따라 달라질 수 있습니다.

## 할당 공간

각 공간은 약 **465.52 GiB**이며, 현재 모두 공개 접근 가능(`0777`, 소유자별 권한 조정 가능)하도록 설정했습니다. 물리 디스크 `nvme0n1`(~3.6 TiB) 위에 단일 LVM Volume Group(`nvme`)과 Logical Volume(`data-1`~`data-8`)을 두고 **XFS** 파일시스템으로 포맷해 `/etc/fstab`에 UUID 기반(`defaults,nofail,x-systemd.device-timeout=10s`)으로 마운트했습니다.

| 마운트 경로 | LVM 디바이스 (`VG/LV`) | 담당자 | 컨테이너 사용자 프리픽스 (`containers.yaml`) | 비고 |
|---|---|---|---|---|
| `/mnt/nvme/data-1` | `/dev/mapper/nvme-data--1` (`nvme/data-1`) | `hornetmj` | `hornetmj` (`hornetmj1`–`hornetmj5`) | |
| `/mnt/nvme/data-2` | `/dev/mapper/nvme-data--2` (`nvme/data-2`) | `lht1199` | `lht1199` (`lht1199-1`–`lht1199-2`) | |
| `/mnt/nvme/data-3` | `/dev/mapper/nvme-data--3` (`nvme/data-3`) | `youngjun9072` | `youngjun` (`youngjun1`–`youngjun6`) | |
| `/mnt/nvme/data-4` | `/dev/mapper/nvme-data--4` (`nvme/data-4`) | `hgryoo` | `hgryoo` (`hgryoo1`–`hgryoo2`) | 예비 배정(현재 서버 미사용) |
| `/mnt/nvme/data-5` | `/dev/mapper/nvme-data--5` (`nvme/data-5`) | `vimkim` | `vimkim` (`vimkim1`–`vimkim2`) | |
| `/mnt/nvme/data-6` | `/dev/mapper/nvme-data--6` (`nvme/data-6`) | `yeunjunlee` | `yeunjun` (`yeunjun1`–`yeunjun2`) | |
| `/mnt/nvme/data-7` | `/dev/mapper/nvme-data--7` (`nvme/data-7`) | `H2SU` | `heexoo` (`heexoo1`–`heexoo4`) | |
| `/mnt/nvme/data-8` | `/dev/mapper/nvme-data--8` (`nvme/data-8`) | `InChiJun` | `chijun` (`chijun1`–`chijun4`) | |

> **`hgryoo`님(`/mnt/nvme/data-4`) 참고**: 현재 `hgryoo`님은 서버를 사용하지 않는 것으로 알고 있지만, 필요할 때를 대비해 공간을 배정해 두었습니다. 명시적 동의 없이 임의로 점유하거나 재할당하지 않습니다.

## 사용 방법

할당된 공간은 아래 두 가지 방법 중 편한 방식으로 자유롭게 사용할 수 있습니다.

1. **새 Podman 컨테이너에 볼륨 마운트**: 컨테이너 생성 시 본인 NVMe 경로를 컨테이너 내부 폴더에 바인드 마운트합니다.
   ```bash
   -v /mnt/nvme/data-N:/nvme
   ```
   로스터 컨테이너의 UID/GID는 `11000 + IP 마지막 옥텟` 규칙으로 생성됩니다. 기본 마운트 디렉터리는 `0777`로 열려 있으나, 소유자가 권한을 제한한 경우(예: `data-5`) 호스트 또는 컨테이너 UID(`11000 + last_octet(ip)`)에 맞게 소유권/권한을 맞춥니다.
2. **서버 직접 접속 사용**: `dev2` 호스트에 직접 접속해 `/mnt/nvme/data-N` 경로를 사용합니다.

새 Podman 컨테이너를 만들고 싶지만 설정이 확실하지 않다면, 서버 관리자(`vimkim`)에게 편하게 문의해 주세요.

## 공간이 더 필요한 경우 및 LVM/XFS 재구성 절차

기본 할당량(약 465.52 GiB)보다 더 큰 공간이 필요한 경우는 드물 것으로 보이지만, 필요하다면 아래 절차를 따릅니다.

1. 다른 마운트 담당자의 동의를 먼저 받습니다.
2. 두 공간을 하나로 합치기 전에 **마운트 A와 B의 필요한 데이터를 반드시 먼저 백업**합니다.
3. 기존 볼륨을 축소하지 않고 삭제 후 재생성합니다.
   - A와 B를 언마운트하고 Logical Volume을 삭제합니다.
   - 두 공간을 합산한 크기의 새 마운트 **C**를 생성해 XFS로 포맷하고 `/etc/fstab` UUID를 갱신합니다.
   - 작업이 끝나면 **C의 데이터를 먼저 백업**한 뒤 C를 삭제하고 다시 A와 B로 나누어 복구합니다.

### 참고: LVM 및 XFS 구성 이유

NVMe SSD는 하나의 Volume Group(`nvme`) 안에서 여러 Logical Volume(`data-1`~`data-8`)으로 나누어 구성했고, 각 마운트는 **XFS** 파일시스템입니다.

- 사용 중인 볼륨을 축소하는 작업은 일반적으로 안전하게 처리하기 어렵습니다.
- 특히 여기에서 사용하는 **XFS 파일시스템은 축소(shrink)를 지원하지 않습니다.**

따라서 두 마운트를 합치기 전(A + B → C)과 작업 종료 후 다시 나누기 전(C → A + B)에는 **반드시 필요한 데이터를 백업**해야 합니다.

## 호스트 상태 빠른 확인

```bash
df -h /mnt/nvme/data-*
lsblk -o NAME,SIZE,FSTYPE,MOUNTPOINT /dev/nvme0n1
grep nvme /etc/fstab
```

## 성능·구성 참고 자료

- [RND-2534](http://jira.cubrid.com/browse/RND-2534) — 개발 2팀 서버 현황 R&D 이슈
- Samsung 990 PRO NVMe SSD 사양 — 순차 읽기 최대 7,450 MB/s
- Samsung 870 EVO SATA SSD 사양 — 순차 읽기 최대 560 MB/s
- Red Hat LVM 문서 — LV 및 파일시스템 확장/축소 시 유의사항
