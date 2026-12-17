import os
import json
import subprocess
import re
import shutil
import sys
import tkinter as tk
from tkinter import messagebox, scrolledtext
from dataclasses import dataclass
from typing import Optional, List


@dataclass
class SSHConfig:
    """Simple SSH configuration."""
    host: str
    username: str
    password: Optional[str] = None


@dataclass
class SSHResult:
    ok: bool
    stdout: str
    stderr: str


def log_message(text_widget: scrolledtext.ScrolledText, message: str) -> None:
    """Append a message to the log text widget."""
    text_widget.configure(state="normal")
    text_widget.insert("end", message + "\n")
    text_widget.see("end")
    text_widget.configure(state="disabled")


def execute_ssh_command(
    ssh_host: str,
    ssh_user: str,
    command: str,
    password: Optional[str] = None,
    timeout: int = 10,
) -> SSHResult:
    """Execute a command on a remote server via SSH. Uses sshpass when password is given."""
    try:
        if password:
            ssh_command = ["sshpass", "-e", "ssh", "-o", "StrictHostKeyChecking=no", f"{ssh_user}@{ssh_host}", command]
            env = {**os.environ, "SSHPASS": password}
            result = subprocess.run(ssh_command, capture_output=True, text=True, timeout=timeout, env=env)
        else:
            ssh_command = ["ssh", f"{ssh_user}@{ssh_host}", command]
            result = subprocess.run(ssh_command, capture_output=True, text=True, timeout=timeout)

        return SSHResult(
            ok=result.returncode == 0,
            stdout=result.stdout.strip(),
            stderr=result.stderr.strip(),
        )
    except FileNotFoundError:
        return SSHResult(ok=False, stdout="", stderr="sshpass not found")
    except subprocess.TimeoutExpired:
        return SSHResult(ok=False, stdout="", stderr="command timed out")
    except Exception as exc:
        return SSHResult(ok=False, stdout="", stderr=str(exc))


def try_load_ssh_config() -> Optional[SSHConfig]:
    """
    Prefer shared credentials, then nearby/email-monitor config.json.
    """
    cur = os.path.dirname(os.path.abspath(__file__))
    while True:
        shared_py = os.path.join(cur, "shared", "shared_credentials.py")
        if os.path.isfile(shared_py):
            if cur not in sys.path:
                sys.path.insert(0, cur)
            shared_dir = os.path.join(cur, "shared")
            if shared_dir not in sys.path:
                sys.path.insert(0, shared_dir)
            break
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent
    try:
        import shared_credentials
        shared = shared_credentials.get_shared_ssh_credentials()
        if shared:
            host, username, password = shared
            return SSHConfig(host=host, username=username, password=password)
    except ImportError:
        pass

    possible_paths = [
        os.path.join(os.path.dirname(__file__), "config.json"),
        "/home/inu/coding stuff/email monitor/config.json",
    ]

    for path in possible_paths:
        try:
            if not os.path.exists(path):
                continue
            with open(path, "r") as f:
                data = json.load(f)
            ssh = data.get("SSH", {})
            host = ssh.get("ssh_host")
            username = ssh.get("ssh_username")
            password = ssh.get("ssh_password") or None
            if host and username:
                return SSHConfig(host=host, username=username, password=password)
        except Exception:
            continue

    return None


# Full address, or whole-line @domain.tld (no local part required)
_FULL_EMAIL = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")
_DOMAIN_ONLY_LINE = re.compile(r"^@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$")


def parse_emails(raw_text: str) -> List[str]:
    """Parse text into full emails and/or whole-line @domain.tld entries."""
    entries: List[str] = []

    for line in raw_text.splitlines():
        line = line.strip()
        if not line:
            continue
        if _DOMAIN_ONLY_LINE.match(line):
            entries.append(line)
            continue
        found = _FULL_EMAIL.findall(line)
        if found:
            entries.extend(found)

    seen = set()
    unique: List[str] = []
    for e in entries:
        if e not in seen:
            seen.add(e)
            unique.append(e)
    return unique


def build_umf_command(
    list_type: str,
    action: str,
    scope: str,
    target: str,
    address: Optional[str] = None,
    test_mode: bool = False,
) -> str:
    """Build umf-edit-whitelist/blacklist command string."""
    base = f"/usr/local/adm/bin/umf-edit-{list_type}"
    flags: List[str] = []
    if test_mode:
        flags.append("-t")
    if scope == "group":
        flags.append("-g")
    elif scope == "domain":
        flags.append("-d")

    action_flags = {"add": "-a", "remove": "-r", "print": "-p", "clear": "-c"}
    flags.append(action_flags[action])

    flag_str = " ".join(flags)
    if action in ("print", "clear"):
        return f"{base} {flag_str} {target}"
    return f"{base} {flag_str} {target} {address}"


def build_gui():
    root = tk.Tk()
    root.title("Quick White/Blacklist Editor")

    ssh_config = try_load_ssh_config()

    ssh_frame = tk.LabelFrame(root, text="SSH Settings")
    ssh_frame.pack(fill="x", padx=10, pady=5)

    tk.Label(ssh_frame, text="SSH Host:").grid(row=0, column=0, sticky="e", padx=5, pady=2)
    ssh_host_var = tk.StringVar(value=ssh_config.host if ssh_config else "")
    ssh_host_entry = tk.Entry(ssh_frame, textvariable=ssh_host_var, width=25)
    ssh_host_entry.grid(row=0, column=1, sticky="w", padx=5, pady=2)

    tk.Label(ssh_frame, text="SSH User:").grid(row=1, column=0, sticky="e", padx=5, pady=2)
    ssh_user_var = tk.StringVar(value=ssh_config.username if ssh_config else "")
    ssh_user_entry = tk.Entry(ssh_frame, textvariable=ssh_user_var, width=25)
    ssh_user_entry.grid(row=1, column=1, sticky="w", padx=5, pady=2)

    tk.Label(ssh_frame, text="SSH Password:").grid(row=2, column=0, sticky="e", padx=5, pady=2)
    ssh_pass_var = tk.StringVar(value=(ssh_config.password or "") if ssh_config else "")
    ssh_pass_entry = tk.Entry(ssh_frame, textvariable=ssh_pass_var, width=25, show="*")
    ssh_pass_entry.grid(row=2, column=1, sticky="w", padx=5, pady=2)

    user_frame = tk.Frame(root)
    user_frame.pack(fill="x", padx=10, pady=5)

    target_label = tk.Label(user_frame, text="Target user (logname or UID):")
    target_label.grid(row=0, column=0, sticky="w", padx=5, pady=2)
    account_user_var = tk.StringVar()
    account_user_entry = tk.Entry(user_frame, textvariable=account_user_var, width=30)
    account_user_entry.grid(row=1, column=0, sticky="w", padx=5, pady=2)

    list_type_frame = tk.Frame(root)
    list_type_frame.pack(fill="x", padx=10, pady=5)

    list_type_var = tk.StringVar(value="whitelist")
    tk.Label(list_type_frame, text="List type:").pack(side="left", padx=5)
    tk.Radiobutton(list_type_frame, text="Whitelist", variable=list_type_var, value="whitelist").pack(
        side="left", padx=5
    )
    tk.Radiobutton(list_type_frame, text="Blacklist", variable=list_type_var, value="blacklist").pack(
        side="left", padx=5
    )

    options_frame = tk.LabelFrame(root, text="Options")
    options_frame.pack(fill="x", padx=10, pady=5)

    action_var = tk.StringVar(value="add")
    action_row = tk.Frame(options_frame)
    action_row.pack(fill="x", padx=5, pady=2)
    tk.Label(action_row, text="Action:").pack(side="left", padx=(0, 8))
    for label, value in [("Add", "add"), ("Remove", "remove"), ("Print list", "print"), ("Clear list", "clear")]:
        tk.Radiobutton(action_row, text=label, variable=action_var, value=value).pack(side="left", padx=5)

    scope_var = tk.StringVar(value="user")
    scope_row = tk.Frame(options_frame)
    scope_row.pack(fill="x", padx=5, pady=2)
    tk.Label(scope_row, text="Apply to:").pack(side="left", padx=(0, 8))
    for label, value in [
        ("This user", "user"),
        ("Account group (-g)", "group"),
        ("Domain aliases (-d)", "domain"),
    ]:
        tk.Radiobutton(scope_row, text=label, variable=scope_var, value=value).pack(side="left", padx=5)

    test_mode_var = tk.BooleanVar(value=False)
    tk.Checkbutton(options_frame, text="Test mode (-t): show what would happen, don't apply", variable=test_mode_var).pack(
        anchor="w", padx=5, pady=2
    )

    emails_frame = tk.LabelFrame(root, text="Email addresses (one per line, or mixed text)")
    emails_frame.pack(fill="both", expand=True, padx=10, pady=5)

    emails_text = scrolledtext.ScrolledText(emails_frame, height=10, width=60)
    emails_text.pack(fill="both", expand=True, padx=5, pady=5)

    log_frame = tk.LabelFrame(root, text="Log")
    log_frame.pack(fill="both", expand=True, padx=10, pady=5)

    log_text = scrolledtext.ScrolledText(log_frame, height=8, width=60, state="disabled")
    log_text.pack(fill="both", expand=True, padx=5, pady=5)

    def update_target_label(*_args):
        if scope_var.get() == "domain":
            target_label.config(text="Target domain (for -d) or user:")
        else:
            target_label.config(text="Target user (logname or UID):")

    def update_emails_state(*_args):
        needs_addresses = action_var.get() in ("add", "remove")
        emails_text.configure(state="normal" if needs_addresses else "disabled")

    scope_var.trace_add("write", update_target_label)
    action_var.trace_add("write", update_emails_state)
    update_emails_state()

    def on_run():
        ssh_host = ssh_host_var.get().strip()
        ssh_user = ssh_user_var.get().strip()
        target = account_user_var.get().strip()
        raw_emails = emails_text.get("1.0", "end").strip()
        list_type = list_type_var.get()
        action = action_var.get()
        scope = scope_var.get()
        test_mode = test_mode_var.get()

        if not ssh_host or not ssh_user:
            messagebox.showerror("Missing SSH info", "Please fill in SSH host and SSH user.")
            return

        ssh_password = ssh_pass_var.get().strip() or None
        if not ssh_password:
            messagebox.showerror("Missing password", "Please enter your SSH password.")
            return
        if not shutil.which("sshpass"):
            messagebox.showerror(
                "sshpass required",
                "SSH password is used via 'sshpass' so the terminal does not prompt.\n\n"
                "Install it with: sudo apt install sshpass",
            )
            return

        if not target:
            messagebox.showerror("Missing target", "Please enter the target user or domain.")
            return

        if action == "clear" and not test_mode:
            scope_note = ""
            if scope == "group":
                scope_note = " for all users in the account group"
            elif scope == "domain":
                scope_note = " for all users with aliases in that domain"
            if not messagebox.askyesno(
                "Confirm clear",
                f"Clear the entire {list_type}{scope_note} for '{target}'?\n\nThis cannot be undone.",
            ):
                return

        addresses: List[str] = []
        if action in ("add", "remove"):
            addresses = parse_emails(raw_emails)
            if not addresses:
                messagebox.showerror(
                    "No valid entries",
                    "No valid entries were found. Use full addresses (user@example.com) "
                    "or a whole line @example.com.",
                )
                return
        else:
            addresses = [""]

        action_verbs = {
            "add": "adding to",
            "remove": "removing from",
            "print": "printing",
            "clear": "clearing",
        }
        mode_note = " (test mode)" if test_mode else ""
        log_message(log_text, f"Starting {action_verbs[action]} {list_type} for '{target}'{mode_note}...")

        success_count = 0
        fail_count = 0

        for addr in addresses:
            command = build_umf_command(
                list_type, action, scope, target,
                address=addr or None,
                test_mode=test_mode,
            )
            log_message(log_text, f"Running: {command}")
            result = execute_ssh_command(ssh_host, ssh_user, command, password=ssh_password)

            if result.ok:
                success_count += 1
                if action == "print" and result.stdout:
                    log_message(log_text, result.stdout)
                elif action == "print":
                    log_message(log_text, f"(empty {list_type})")
                elif test_mode and result.stdout:
                    log_message(log_text, result.stdout)
                elif action == "add":
                    log_message(log_text, f"SUCCESS: {addr} added to {list_type}.")
                elif action == "remove":
                    log_message(log_text, f"SUCCESS: {addr} removed from {list_type}.")
                elif action == "clear":
                    log_message(log_text, f"SUCCESS: {list_type} cleared.")
            else:
                fail_count += 1
                detail = result.stderr or result.stdout or "unknown error"
                if addr:
                    log_message(log_text, f"FAILED: {addr} — {detail}")
                else:
                    log_message(log_text, f"FAILED: {detail}")

        summary_action = {
            "add": "added",
            "remove": "removed",
            "print": "printed",
            "clear": "cleared",
        }[action]
        messagebox.showinfo(
            "Done",
            f"Finished {summary_action} {list_type}.\n"
            f"Successful: {success_count}\n"
            f"Failed: {fail_count}",
        )

        account_user_var.set("")
        list_type_var.set("whitelist")
        action_var.set("add")
        scope_var.set("user")
        test_mode_var.set(False)
        emails_text.configure(state="normal")
        emails_text.delete("1.0", "end")

    button_frame = tk.Frame(root)
    button_frame.pack(fill="x", padx=10, pady=10)

    run_button = tk.Button(button_frame, text="Run", command=on_run)
    run_button.pack(side="right")

    root.mainloop()


if __name__ == "__main__":
    build_gui()
