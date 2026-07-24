#!/usr/bin/env python3
"""Combined launcher for work tools with shared SSH and GitHub updates."""
from __future__ import annotations

import os
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import Entry, Label, Button, messagebox, Toplevel

# Bootstrap monorepo paths
_HERE = Path(__file__).resolve().parent
_ROOT = _HERE.parent
for p in (_ROOT, _ROOT / "shared", _HERE):
    s = str(p)
    if s not in sys.path:
        sys.path.insert(0, s)

try:
    import shared_credentials
except ImportError:
    shared_credentials = None  # type: ignore

import updater


class CombinedLauncher:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("Work Tools Launcher")
        self.root.geometry("440x620")
        self.root.resizable(False, False)
        self._updates: list = []
        self._build_ui()
        self.refresh_ssh_status()
        self._center()
        self.root.after(500, self._maybe_auto_check)

    def _center(self) -> None:
        self.root.update_idletasks()
        w, h = self.root.winfo_width(), self.root.winfo_height()
        x = (self.root.winfo_screenwidth() // 2) - (w // 2)
        y = (self.root.winfo_screenheight() // 2) - (h // 2)
        self.root.geometry(f"{w}x{h}+{x}+{y}")

    def _build_ui(self) -> None:
        header = tk.Frame(self.root, bg="#1e3a4c", height=56)
        header.pack(fill="x")
        header.pack_propagate(False)
        Label(
            header,
            text="Work Tools Launcher",
            font=("Segoe UI", 16, "bold"),
            bg="#1e3a4c",
            fg="white",
        ).pack(pady=14)

        body = tk.Frame(self.root, padx=20, pady=12)
        body.pack(fill="both", expand=True)

        Label(body, text="Tools", font=("Segoe UI", 11, "bold")).pack(anchor="w")
        man = updater.load_local_manifest()
        for app_id, meta in (man.get("apps") or {}).items():
            Button(
                body,
                text=meta.get("name", app_id),
                command=lambda i=app_id, e=meta.get("entry", ""): self.launch(i, e),
                width=34,
                font=("Segoe UI", 10),
                bg="#2d6a8a",
                fg="white",
                activebackground="#3a86a8",
                activeforeground="white",
                relief="flat",
                cursor="hand2",
            ).pack(pady=3)

        ssh = tk.LabelFrame(body, text="Shared SSH", padx=12, pady=8, font=("Segoe UI", 10, "bold"))
        ssh.pack(fill="x", pady=(14, 0))
        self.ssh_status = Label(ssh, text="", font=("Segoe UI", 9), wraplength=360, justify="left")
        self.ssh_status.pack(anchor="w", pady=(0, 6))
        row = tk.Frame(ssh)
        row.pack(fill="x")
        Button(row, text="Set SSH", command=self.set_ssh, width=12, bg="#2ecc71", fg="white").pack(
            side="left", padx=(0, 6)
        )
        Button(row, text="Clear SSH", command=self.clear_ssh, width=12, bg="#c0392b", fg="white").pack(
            side="left"
        )

        upd = tk.LabelFrame(body, text="Updates", padx=12, pady=8, font=("Segoe UI", 10, "bold"))
        upd.pack(fill="x", pady=(14, 0))
        self.update_status = Label(
            upd,
            text="Updates: not checked yet",
            font=("Segoe UI", 9),
            wraplength=360,
            justify="left",
        )
        self.update_status.pack(anchor="w", pady=(0, 6))
        urow = tk.Frame(upd)
        urow.pack(fill="x")
        Button(urow, text="Check for updates", command=self.check_updates, width=16).pack(
            side="left", padx=(0, 6)
        )
        Button(urow, text="Install updates", command=self.install_updates, width=14).pack(side="left")

    def refresh_ssh_status(self) -> None:
        if shared_credentials is None:
            self.ssh_status.config(text="shared_credentials not found", fg="#c0392b")
            return
        creds = shared_credentials.get_shared_ssh_credentials()
        if creds:
            host, user, _ = creds
            self.ssh_status.config(text=f"Saved: {user}@{host}", fg="#1a7a3a")
        else:
            self.ssh_status.config(text="No shared SSH credentials stored", fg="#c0392b")

    def set_ssh(self) -> None:
        if shared_credentials is None:
            messagebox.showerror("Error", "shared_credentials module not available.")
            return

        dialog = Toplevel(self.root)
        dialog.title("Set Shared SSH")
        dialog.geometry("380x230")
        dialog.transient(self.root)
        dialog.grab_set()
        dialog.resizable(False, False)

        frame = tk.Frame(dialog, padx=16, pady=16)
        frame.pack(fill="both", expand=True)

        existing = shared_credentials.get_shared_ssh_credentials()
        host0 = existing[0] if existing else "dobutsu"
        user0 = existing[1] if existing else ""

        Label(frame, text="Host:").pack(anchor="w")
        host_e = Entry(frame, width=36)
        host_e.pack(pady=(0, 8))
        host_e.insert(0, host0)

        Label(frame, text="Username:").pack(anchor="w")
        user_e = Entry(frame, width=36)
        user_e.pack(pady=(0, 8))
        user_e.insert(0, user0)

        Label(frame, text="Password:").pack(anchor="w")
        pass_e = Entry(frame, width=36, show="*")
        pass_e.pack(pady=(0, 12))

        def save() -> None:
            host = host_e.get().strip()
            user = user_e.get().strip()
            password = pass_e.get()
            if not all([host, user, password]):
                messagebox.showerror("Error", "All fields are required.", parent=dialog)
                return
            shared_credentials.save_shared_ssh_credentials(host, user, password)
            messagebox.showinfo("Saved", "Shared SSH credentials saved.", parent=dialog)
            dialog.destroy()
            self.refresh_ssh_status()

        brow = tk.Frame(frame)
        brow.pack()
        Button(brow, text="Save", command=save, width=10).pack(side="left", padx=4)
        Button(brow, text="Cancel", command=dialog.destroy, width=10).pack(side="left", padx=4)

    def clear_ssh(self) -> None:
        if shared_credentials is None:
            return
        if not shared_credentials.has_shared_credentials():
            messagebox.showinfo("Info", "No shared SSH credentials stored.")
            return
        if messagebox.askyesno("Confirm", "Clear shared SSH for all wired tools?"):
            shared_credentials.clear_shared_ssh_credentials()
            self.refresh_ssh_status()

    def launch(self, app_id: str, entry: str) -> None:
        try:
            cwd, argv = updater.resolve_launch_path(app_id, entry)
        except FileNotFoundError as exc:
            messagebox.showerror("Missing", str(exc))
            return
        try:
            env = os.environ.copy()
            env["PYTHONPATH"] = os.pathsep.join(
                [str(_ROOT), str(_ROOT / "shared"), env.get("PYTHONPATH", "")]
            )
            subprocess.Popen(argv, cwd=cwd, start_new_session=True, env=env)
        except OSError as exc:
            messagebox.showerror("Launch failed", str(exc))

    def _maybe_auto_check(self) -> None:
        if updater.should_auto_check():
            self.check_updates(quiet=True)

    def check_updates(self, quiet: bool = False) -> None:
        self.update_status.config(text="Checking GitHub for updates…", fg="#333")

        def work() -> None:
            updates, err = updater.find_updates()
            self.root.after(0, lambda: self._on_check_done(updates, err, quiet))

        threading.Thread(target=work, daemon=True).start()

    def _on_check_done(self, updates, err, quiet: bool) -> None:
        if err:
            self.update_status.config(text=f"Update check failed: {err}", fg="#c0392b")
            if not quiet:
                messagebox.showerror("Updates", err)
            return
        self._updates = updates
        if not updates:
            self.update_status.config(text="All tools are up to date.", fg="#1a7a3a")
            if not quiet:
                messagebox.showinfo("Updates", "All tools are up to date.")
            return
        lines = [f"{u.name}: {u.local_version} → {u.remote_version}" for u in updates]
        self.update_status.config(text="Available:\n" + "\n".join(lines), fg="#b36b00")
        if not quiet:
            messagebox.showinfo("Updates", "Updates available:\n\n" + "\n".join(lines))

    def install_updates(self) -> None:
        if not self._updates:
            messagebox.showinfo(
                "Updates",
                "No pending updates in memory.\nClick “Check for updates” first.",
            )
            return

        to_install = list(self._updates)

        def work() -> None:
            errors = []
            for info in to_install:
                try:
                    self.root.after(
                        0,
                        lambda i=info: self.update_status.config(
                            text=f"Installing {i.name} {i.remote_version}…", fg="#333"
                        ),
                    )
                    updater.apply_update(info)
                except Exception as exc:  # noqa: BLE001
                    errors.append(f"{info.name}: {exc}")
            self.root.after(0, lambda: self._on_install_done(errors))

        threading.Thread(target=work, daemon=True).start()

    def _on_install_done(self, errors) -> None:
        if errors:
            self.update_status.config(text="Some updates failed.", fg="#c0392b")
            messagebox.showerror("Updates", "\n".join(errors))
        else:
            self._updates = []
            self.update_status.config(text="Updates installed.", fg="#1a7a3a")
            messagebox.showinfo(
                "Updates",
                "Updates installed.\nRestart the launcher if the launcher itself was updated.",
            )


def main() -> None:
    root = tk.Tk()
    CombinedLauncher(root)
    root.mainloop()


if __name__ == "__main__":
    main()
