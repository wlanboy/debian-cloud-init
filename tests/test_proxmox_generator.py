import json
import pathlib
import shutil
import subprocess
from unittest.mock import patch

from proxmox_cloud_init import generator
from proxmox_cloud_init import session as proxmox_session

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent


def test_recreate_keeps_session(tmp_path, monkeypatch):
    shutil.copytree(REPO_ROOT / "templates", tmp_path / "templates")
    key = tmp_path / "id_test.pub"
    key.write_text("ssh-ed25519 AAAA test")

    session_data = {
        "proxmox_host": "pve.local",
        "proxmox_ssh_user": "root",
        "proxmox_node": "pve",
        "proxmox_vmid": 100,
        "proxmox_storage": "local-lvm",
        "proxmox_snippets_path": "/var/lib/vz/snippets",
        "proxmox_bridge": "vmbr0",
        "vmname": "testvm",
        "username": "user",
        "distro": "debian/13",
        "arch": "amd64",
        "ssh_key": str(key),
        "hashed_password": "$6$hash",
    }
    session_file = tmp_path / ".proxmox-session"
    session_file.write_text(json.dumps({"testvm": session_data}))
    monkeypatch.chdir(tmp_path)

    stopped = subprocess.CompletedProcess([], 0, stdout="status: stopped", stderr="")
    with (
        patch.object(proxmox_session, "SESSION_FILE", session_file),
        patch("builtins.input", return_value="0"),
        patch.object(generator, "ssh_run", return_value=stopped),
        patch.object(generator, "ask_yes_no", return_value=True),
        patch.object(generator, "delete_vm") as delete_vm,
        patch.object(generator, "create_vm") as create_vm,
    ):
        generator.main()

    delete_vm.assert_called_once()
    create_vm.assert_called_once()
    assert "testvm" in json.loads(session_file.read_text())
