# Proxmox backend

This page describes the `proxmox_cloud_init` package, which creates Debian and Ubuntu cloud-init VMs on a remote Proxmox host over SSH.
It covers the workflow, the parameters, the session file and the differences to the local KVM/libvirt backend in `debian_cloud_init/`.

## What the package does

The console script `debian-cloud-init-proxmox` (entry point `proxmox_cloud_init.generator:main`) runs on your local machine.
It builds `cloud-init.yml` locally from the `templates/` directory and runs every Proxmox operation through `ssh` and `scp` as the configured SSH user.
The Proxmox host downloads the cloud image itself, so no disk image travels between your machine and the server.

The package has three modules:

| Module | Purpose |
|--------|---------|
| `generator.py` | Entry point. Loads or creates a session, renders `cloud-init.yml`, decides between "show IP", "recreate" and "create". |
| `session.py` | Interactive prompts and the multi-VM session file `.proxmox-session`. |
| `vm.py` | SSH and SCP helpers, base image download, snippet upload, `qm` calls, IP lookup. |

It reuses these helpers from `debian_cloud_init`, namely `cloud_init.LiteralString`, `ensure_file_exists` and `validate_yaml` for the YAML output, `ui` for prompts and messages, `distro.Distro` for image names and download URLs, and `qemu.machine_type` for the machine type (`q35` for amd64, `virt` for arm64).

## Prerequisites

- Key-based SSH access to the Proxmox host, for example via `ssh-copy-id root@<proxmox-host>`. The SSH calls use `BatchMode=yes`, so a password prompt makes them fail. SSH accepts unknown host keys on first contact (`StrictHostKeyChecking=accept-new`).
- `mkpasswd` on the local machine (Debian package `whois`) to hash the user password.
- The `local` storage on Proxmox must allow the content type "Snippets", because the VM references its cloud-init files as `local:snippets/...`.
- `qemu-guest-agent` inside the VM, if the tool should find the VM's IP address. The tool creates the VM with `--agent enabled=1`, but the generator does not add the package on its own. Add it through `templates/package-config.txt` or the template's `packages` list.
- The working directory must contain the `templates/` folder with `cloud-init-template.yml`, `package-config.txt`, `system-config.txt` and `amd64-tools.sh`.

## Usage

```bash
uv run debian-cloud-init-proxmox
# or, after installing the wheel with uv tool install:
debian-cloud-init-proxmox
```

The Proxmox backend has no command line flags. Unlike `debian-cloud-init`, it offers neither `--oneline` nor direct parameter flags. All values come from interactive prompts or from the session file.

## Parameters

On the first run, or when you choose a new VM, the tool asks for these values:

| Prompt | Default | Session key |
|--------|---------|-------------|
| Proxmox host (IP or hostname) | none, must not be empty | `proxmox_host` |
| SSH user | `root` | `proxmox_ssh_user` |
| Proxmox node name | `pve` | `proxmox_node` |
| VM ID | none, must be an integer | `proxmox_vmid` |
| Storage pool | `local-lvm` | `proxmox_storage` |
| Snippets path | `/var/lib/vz/snippets` | `proxmox_snippets_path` |
| Network bridge | `vmbr0` | `proxmox_bridge` |
| Distribution | Debian 13 (choices: Debian 13, Debian 12, Ubuntu 24.04, Ubuntu 22.04) | `distro` |
| Architecture | amd64 (choices: amd64, arm64) | `arch` |
| VM name | distro name plus version without dots, e.g. `debian13` | `vmname` |
| Username | `wlanboy` | `username` |
| Password | none, hashed with `mkpasswd -m sha-512` | `hashed_password` |
| SSH key | the only `*.pub` file in `~/.ssh`, otherwise a selection | `ssh_key` |

If the session file already holds a VM, the Proxmox connection values of the first stored session become the defaults for host, SSH user, node, storage, snippets path and bridge.

## Session file

The tool stores sessions as JSON in `.proxmox-session` in the current directory, one entry per VM name.
When it loads an older file with a single session at the top level, it migrates the file to this format.

When sessions exist, the tool shows a menu:

- a number selects a stored VM (empty input selects `[0]`, invalid input falls back to the first entry),
- `n` creates a new VM,
- `i` imports a VM that already exists on Proxmox,
- `s` checks every stored VM with `qm status <vmid>` on its host and offers to delete the entries whose VM no longer exists.

The import asks for the same connection values, the VM ID, the VM name, the username, distro, architecture and SSH key.
The password hash is optional during import and is only needed if you later want to recreate the VM.

## Workflow

Each run executes these steps:

1. Load or create a session.
2. Render `cloud-init.yml` in the current directory. The generator loads `templates/cloud-init-template.yml`, replaces `users` with one user (password hash, SSH key, group `sudo`, passwordless sudo) and replaces `runcmd` with the lines of `package-config.txt` followed by the contents of `amd64-tools.sh` and `system-config.txt` as literal blocks. It sets `package_update: true` if the template does not define it, then validates the YAML.
3. For a stored session, run `qm status <vmid>`. If the VM is running, the tool offers to show its IP and stops afterwards. Otherwise it asks whether to delete and recreate the VM. Declining ends the run.
4. Upload three snippet files to the snippets path, namely `<vmname>-user-data.yml` (the generated `cloud-init.yml`), `<vmname>-meta-data.yml` (instance ID with timestamp, hostname) and `<vmname>-network-config.yml`.
5. Check for the base image in `/var/lib/vz/template/iso/` on the Proxmox host and download it there with `wget` after confirmation.
6. Ask whether to create the VM and whether to use the default size of 2 cores, 4096 MB RAM and 30 GB disk, or custom values.
7. Run `qm create` with `--cpu host`, the machine type, `--net0 virtio,bridge=<bridge>`, a serial console (`--serial0 socket --vga serial0`) and `--agent enabled=1`.
8. Import the cloud image with `qm importdisk ... --format qcow2`, read the resulting `unused0` disk from `qm config`, attach it as `scsi0` on `virtio-scsi-pci` and resize it to the chosen size.
9. Add a cloud-init drive as `ide2`, point `--cicustom` at the three snippets, set `--boot order=scsi0` and start the VM.

The network config matches interfaces named `en*` and `eth*` and enables DHCPv4 on them, with DHCPv6 disabled.

### Deleting a VM

When you recreate a VM, the tool runs `qm stop <vmid> --timeout 30` and then `qm destroy <vmid> --destroy-unreferenced-disks 1 --purge 1`, and removes the session entry.
The run then continues with the values already loaded and creates the VM again. The tool does not save the session again, so the recreated VM has no entry in `.proxmox-session` until you import it with `i`.

### IP lookup

The generator calls `get_vm_ip` only when you select a stored VM that is running. After creating a VM it does not query the IP, so run the tool again and choose the VM to see its address.
`get_vm_ip` waits up to 120 seconds for the status `running` and then queries `pvesh get /nodes/<node>/qemu/<vmid>/agent/network-get-interfaces` every 5 seconds for up to 2 minutes.
It returns the first IPv4 address that does not belong to `lo` and does not start with `127.`.
The parser accepts the JSON both as a plain list and wrapped in `result` or `data`, because the output format differs between Proxmox versions.
If the guest agent does not answer, the tool prints possible causes and the ARP table of the Proxmox host (`arp -n`) as a hint.

## Differences to the libvirt backend

| Topic | `debian_cloud_init` (libvirt) | `proxmox_cloud_init` (Proxmox) |
|-------|-------------------------------|--------------------------------|
| Where commands run | locally (`virt-install`, `qemu-img`, `virsh`) | on the Proxmox host via SSH (`qm`, `pvesh`, `wget`) |
| Console script | `debian-cloud-init` | `debian-cloud-init-proxmox` |
| Command line flags | `--oneline` and all parameters as flags | none, interactive only |
| Session file | `.session` | `.proxmox-session`, with import and sync |
| Base image location | `$ISOS_PATH`, default `/isos` | `/var/lib/vz/template/iso/` on the host |
| VM disk | qcow2 overlay with the base image as backing file | full copy via `qm importdisk` into the storage pool |
| Cloud-init delivery | `--cloud-init` for Debian, seed ISO built with `genisoimage` for Ubuntu | Proxmox cloud-init drive `ide2` with `--cicustom` snippets for all distros |
| Network config | only for Ubuntu, matches `en*` | always, matches `en*` and `eth*` |
| Network choice | default NAT network or a direct bridge to a host interface | Proxmox bridge, default `vmbr0` |
| VM size | fixed 2 vCPUs, 4096 MB RAM, 30 GB overlay | 2 cores, 4096 MB, 30 GB by default, adjustable at runtime |
| CPU | `host-passthrough` with KVM on amd64, `max` with TCG on arm64 | `--cpu host` |
| IP lookup | `virsh domifaddr --source agent`, then DHCP leases of the default network | `pvesh` guest agent query, ARP table as a hint |

## Tests

`tests/test_proxmox_session.py` covers loading, migrating and deleting sessions, the creation, import and sync prompts, and the error exits.
`tests/test_proxmox_vm.py` covers the IP parser, `delete_vm`, `ensure_base_image`, `upload_snippets` and the sizing in `create_vm`. Both files mock `ssh_run` and `scp_to`, so they need no Proxmox host.

```bash
uv run pytest tests/test_proxmox_session.py tests/test_proxmox_vm.py
```

## Manual Proxmox commands

These commands reproduce what the tool does, for reference or debugging:

```bash
qm create 100 --name debian13 --memory 4096 --cores 2 --net0 virtio,bridge=vmbr0
qm importdisk 100 /var/lib/vz/template/iso/debian-13-generic-amd64.qcow2 local-lvm --format qcow2
qm set 100 --scsihw virtio-scsi-pci --scsi0 local-lvm:vm-100-disk-0
qm set 100 --ide2 local-lvm:cloudinit
qm set 100 --cicustom "user=local:snippets/myvm-user-data.yml,meta=local:snippets/myvm-meta-data.yml"
qm set 100 --boot order=scsi0
qm resize 100 scsi0 30G
qm start 100

# delete a vm
qm stop 100
qm destroy 100 --destroy-unreferenced-disks 1 --purge 1

# get IP via guest agent
pvesh get /nodes/pve/qemu/100/agent/network-get-interfaces --output-format json
```
