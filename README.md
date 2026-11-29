# debian/ubuntu cloud init installer

This repository provides a complete workflow for automated installation of Debian 12/13 and Ubuntu 22.04/24.04 using cloud-init.
It supports both local KVM/libvirt environments and remote Proxmox servers, making it ideal for homelabs, DevOps automation, and reproducible VM provisioning.

It explains which cloud images work reliably, which ones should be avoided, and how to configure users, SSH keys, and password hashes.
The project also demonstrates how to generate custom disk images from templates for fast and consistent VM deployment.

A key component is the Python-based TUI, which guides you step-by-step through:

- Selecting the distribution
- Choosing the correct cloud image
- Adding SSH keys and password hashes
- Generating cloud-init configuration
- Creating QCOW2 disk images
- Deploying to KVM/libvirt or Proxmox

This makes cloud-init-based VM provisioning accessible even for users without prior experience.

## project structure
The project ships two independent packages, one per backend:

```
debian_cloud_init/     # local KVM/libvirt backend + shared helpers (ui, cloud_init, session)
proxmox_cloud_init/    # remote Proxmox backend (vm, session, generator)
templates/              # cloud-init templates shared by both backends
```

Both are installed together and expose their own console script (`debian-cloud-init` and `debian-cloud-init-proxmox`, see below).

## screen recordings of tool
![Create VM](./vm_setup.gif)
![Recreate VM](./vm_setup_rebuild.gif)

## sources for images
- https://cdimage.debian.org/cdimage/cloud/
- https://cloud-images.ubuntu.com/noble/current/

## get images
Do not use genericcloud images, they do not contain sata ahci drivers for cloud init.
```
cd /isos

# Debian
wget https://cdimage.debian.org/cdimage/cloud/bookworm/latest/debian-12-generic-amd64.qcow2
wget https://cdimage.debian.org/cdimage/cloud/trixie/latest/debian-13-generic-amd64.qcow2

# Ubuntu
wget https://cloud-images.ubuntu.com/releases/24.04/release/ubuntu-24.04-server-cloudimg-amd64.img
wget https://cloud-images.ubuntu.com/releases/22.04/release/ubuntu-22.04-server-cloudimg-amd64.img
```

The generator can also download missing base images automatically on first run.

## prepare cloud init file
This python script manages the full VM lifecycle:
- First run: asks for distro, architecture, VM name, username, password, SSH key and network type
- Saves parameters to a `.session` file for subsequent runs
- Subsequent runs: detects existing VM, offers to show IP or recreate it
- Automatically generates `cloud-init.yml`, `meta-data.yml` and copies them to `/isos`
- For Ubuntu: additionally creates a seed ISO (`genisoimage`) and a `network-config.yml`
- Creates the overlay disk image and runs `virt-install`

It needs `mkpasswd` (packaged with `whois`) and `genisoimage` to work.
```bash
sudo apt-get install whois genisoimage
```

### install as wheel (recommended)
```bash
# build
uv build

# install globally
uv tool install dist/debian_cloud_init-0.1.0-py3-none-any.whl

# run from any directory containing a templates/ folder
debian-cloud-init

# uninstall
uv tool uninstall debian-cloud-init

# reinstall after rebuild
uv tool install --force dist/debian_cloud_init-0.1.0-py3-none-any.whl
```

### run without installing
```bash
uv run debian-cloud-init
# or
uv run python -m debian_cloud_init.generator
```

### oneline mode
Fragt alle Parameter interaktiv ab und gibt am Ende den fertigen Einzeiler-Befehl aus, inklusive gehashtem Passwort. Den Befehl kannst du dann direkt kopieren und ausführen.

```bash
uv run python -m debian_cloud_init.generator --oneline
```

Beispiel-Ausgabe:
```
uv run python -m debian_cloud_init.generator --vmname=debian13 --username=wlanboy --distro=debian/13 --arch=amd64 --ssh-key=/home/user/.ssh/id_rsa.pub --hashed-password='$6$...' --net-type=default
```

### alle parameter direkt übergeben
Wenn alle Pflicht-Parameter als Flags übergeben werden, wird die Session übersprungen und die VM direkt erstellt:

```bash
uv run python -m debian_cloud_init.generator \
  --vmname=debian13 \
  --username=wlanboy \
  --distro=debian/13 \
  --arch=amd64 \
  --ssh-key=~/.ssh/id_rsa.pub \
  --hashed-password='$6$...' \
  --net-type=default

# mit Bridge-Netzwerk:
uv run python -m debian_cloud_init.generator \
  --vmname=debian13 \
  --username=wlanboy \
  --distro=debian/13 \
  --arch=amd64 \
  --ssh-key=~/.ssh/id_rsa.pub \
  --hashed-password='$6$...' \
  --net-type=bridge \
  --bridge-interface=eth0
```

| Parameter | Werte | Beschreibung |
|-----------|-------|-------------|
| `--vmname` | beliebig | Name der VM |
| `--username` | beliebig | Benutzername in der VM |
| `--distro` | `debian/13`, `debian/12`, `ubuntu/24.04`, `ubuntu/22.04` | Distro und Version |
| `--arch` | `amd64`, `arm64` | Ziel-Architektur |
| `--ssh-key` | Pfad | Pfad zum öffentlichen SSH-Key (`.pub`) |
| `--hashed-password` | SHA-512-Hash | Hash via `mkpasswd -m sha-512` |
| `--net-type` | `default`, `bridge` | Netzwerktyp (NAT oder Bridge) |
| `--bridge-interface` | z.B. `eth0` | Bridge-Interface (nur bei `--net-type=bridge`) |

### supported distributions and architectures
| Distro | Version | amd64 | arm64 |
|--------|---------|-------|-------|
| Debian | 12 | ✔ | ✔ |
| Debian | 13 | ✔ | ✔ |
| Ubuntu | 22.04 | ✔ | ✔ |
| Ubuntu | 24.04 | ✔ | ✔ |

### templates
The `templates/` directory contains files that are merged into the generated `cloud-init.yml`:
- `cloud-init-template.yml`: base template (users and runcmd are overwritten by the generator)
- `package-config.txt`: list of runcmd lines to execute (one per line)
- `system-config.txt`: shell script injected as a runcmd block
- `amd64-tools.sh`: additional tooling script

---

## Proxmox (remote server)

The Proxmox backend runs all operations remotely via SSH. The cloud image is downloaded directly on the Proxmox host, and the cloud-init snippets are uploaded via SCP.

```bash
uv run debian-cloud-init-proxmox
# or after installing as wheel:
debian-cloud-init-proxmox
```

Prerequisites, parameters, the session file, the individual `qm` steps and the differences to the libvirt backend are described in [proxmox_cloud_init/proxmox_cloud_init.md](proxmox_cloud_init/proxmox_cloud_init.md).

---

## create cloud init without tool
```bash
mkpasswd -m sha-512 # to generate hash for your user password
cp cloud-init.yml /isos/cloud-init.yml
```

### check supported os variant list
```bash
virt-install --os-variant list

virsh net-start default # check if default network is running
```

### Create base hard disk image and install debian13 with cloud init
```bash
# create overlay disk image
qemu-img create -f qcow2 -F qcow2 -o backing_file=/isos/debian-13-generic-amd64.qcow2 /isos/debian13.qcow2 30G

virt-install \
  --name debian13 \
  --arch x86_64 \
  --machine q35 \
  --cpu host-passthrough \
  --memory 4096 \
  --vcpus 2 \
  --disk /isos/debian13.qcow2,device=disk,bus=virtio \
  --os-variant debian13 \
  --virt-type kvm \
  --graphics none \
  --console pty,target_type=serial \
  --network network=default,model=virtio \
  --cloud-init user-data=/isos/cloud-init.yml,meta-data=/isos/meta-data.yml \
  --boot uefi \
  --noautoconsole \
  --import
```

### Create base hard disk image and install Ubuntu 24.04 with cloud init
Ubuntu requires a seed ISO instead of `--cloud-init` due to EFI + IDE CDROM incompatibility.
```bash
# create overlay disk image
qemu-img create -f qcow2 -F qcow2 -o backing_file=/isos/ubuntu-24.04-server-cloudimg-amd64.img /isos/ubuntu2404.qcow2 30G

# create seed ISO (user-data = cloud-init.yml, meta-data = meta-data.yml, network-config = network-config.yml)
genisoimage -output /isos/ubuntu2404-seed.iso -volid cidata -joliet -rock \
  /isos/cloud-init.yml /isos/meta-data.yml /isos/network-config.yml

virt-install \
  --name ubuntu2404 \
  --arch x86_64 \
  --machine q35 \
  --cpu host-passthrough \
  --memory 4096 \
  --vcpus 2 \
  --disk /isos/ubuntu2404.qcow2,device=disk,bus=virtio \
  --disk /isos/ubuntu2404-seed.iso,device=cdrom,bus=scsi \
  --os-variant ubuntu24.04 \
  --virt-type kvm \
  --graphics none \
  --console pty,target_type=serial \
  --network network=default,model=virtio \
  --boot uefi \
  --noautoconsole \
  --import
```

### delete vms
```bash
virsh destroy debian13
virsh undefine debian13 --remove-all-storage --nvram

virsh destroy ubuntu2404
virsh undefine ubuntu2404 --remove-all-storage --nvram
```

### cloud init tools
#### check cloud-init status
```bash
sudo journalctl -u cloud-init
sudo cat /var/log/cloud-init.log
```

#### trigger cloud init
```bash
sudo cloud-init clean
sudo cloud-init init
sudo cloud-init modules --mode=config
sudo cloud-init modules --mode=final
```
