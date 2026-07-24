#!/usr/bin/env python3
"""
GUI tool for querying email delivery logs using mfdeliveries command via SSH.
"""

import tkinter as tk
from tkinter import ttk, scrolledtext, messagebox
import paramiko
import threading
from datetime import datetime
import re
import shlex
import sys
import os

def _bootstrap_shared():
    cur = os.path.dirname(os.path.abspath(__file__))
    while True:
        shared = os.path.join(cur, "shared", "shared_credentials.py")
        if os.path.isfile(shared):
            if cur not in sys.path:
                sys.path.insert(0, cur)
            shared_dir = os.path.join(cur, "shared")
            if shared_dir not in sys.path:
                sys.path.insert(0, shared_dir)
            return True
        parent = os.path.dirname(cur)
        if parent == cur:
            return False
        cur = parent

SHARED_AVAILABLE = False
if _bootstrap_shared():
    try:
        import shared_credentials
        SHARED_AVAILABLE = True
    except ImportError:
        pass


class MFDeliveriesGUI:
    def __init__(self, root):
        self.root = root
        self.root.title("MF Deliveries Email Log Viewer")
        self.root.geometry("1000x800")
        
        # SSH connection
        self.ssh_client = None
        self.ssh_connected = False
        
        self.create_widgets()
        self._prefill_shared_ssh()
        self.root.after(100, self._try_auto_connect)

    def _prefill_shared_ssh(self):
        """Fill host/user/password from shared credentials when available."""
        if not SHARED_AVAILABLE:
            return
        creds = shared_credentials.get_shared_ssh_credentials()
        if not creds:
            return
        host, username, password = creds
        self.host_entry.delete(0, tk.END)
        self.host_entry.insert(0, host)
        self.ssh_user_entry.delete(0, tk.END)
        self.ssh_user_entry.insert(0, username)
        self.password_entry.delete(0, tk.END)
        self.password_entry.insert(0, password)

    def _try_auto_connect(self):
        """Connect on open when credentials look complete; failures stay silent."""
        host = self.host_entry.get().strip()
        username = self.ssh_user_entry.get().strip()
        password = self.password_entry.get()
        keyfile = self.keyfile_entry.get().strip()
        if not host or not username:
            return
        if not password and not keyfile:
            return
        self.connect_ssh(silent=True)

    def create_widgets(self):
        # Main container with padding
        main_frame = ttk.Frame(self.root, padding="10")
        main_frame.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
        
        # Configure grid weights
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(0, weight=1)
        main_frame.columnconfigure(1, weight=1)
        main_frame.rowconfigure(5, weight=1)
        
        # SSH Connection Section
        ssh_frame = ttk.LabelFrame(main_frame, text="SSH Connection", padding="5")
        ssh_frame.grid(row=0, column=0, columnspan=2, sticky=(tk.W, tk.E), pady=5)
        ssh_frame.columnconfigure(1, weight=1)
        
        ttk.Label(ssh_frame, text="Host:").grid(row=0, column=0, sticky=tk.W, padx=5, pady=2)
        self.host_entry = ttk.Entry(ssh_frame, width=30)
        self.host_entry.grid(row=0, column=1, sticky=(tk.W, tk.E), padx=5, pady=2)
        self.host_entry.insert(0, "dobutsu")
        
        ttk.Label(ssh_frame, text="Username:").grid(row=0, column=2, sticky=tk.W, padx=5, pady=2)
        self.ssh_user_entry = ttk.Entry(ssh_frame, width=20)
        self.ssh_user_entry.grid(row=0, column=3, sticky=(tk.W, tk.E), padx=5, pady=2)
        
        ttk.Label(ssh_frame, text="Password:").grid(row=1, column=0, sticky=tk.W, padx=5, pady=2)
        self.password_entry = ttk.Entry(ssh_frame, width=30, show="*")
        self.password_entry.grid(row=1, column=1, sticky=(tk.W, tk.E), padx=5, pady=2)
        
        ttk.Label(ssh_frame, text="Key File:").grid(row=1, column=2, sticky=tk.W, padx=5, pady=2)
        self.keyfile_entry = ttk.Entry(ssh_frame, width=20)
        self.keyfile_entry.grid(row=1, column=3, sticky=(tk.W, tk.E), padx=5, pady=2)
        
        self.connect_btn = ttk.Button(ssh_frame, text="Connect", command=self.toggle_connection)
        self.connect_btn.grid(row=2, column=0, columnspan=4, pady=5)
        
        self.connection_status = ttk.Label(ssh_frame, text="Not Connected", foreground="red")
        self.connection_status.grid(row=3, column=0, columnspan=4, pady=2)
        
        # Search Parameters Section
        search_frame = ttk.LabelFrame(main_frame, text="Search Parameters", padding="5")
        search_frame.grid(row=1, column=0, columnspan=2, sticky=(tk.W, tk.E), pady=5)
        search_frame.columnconfigure(1, weight=1)
        
        # Username (optional)
        ttk.Label(search_frame, text="Username:").grid(row=0, column=0, sticky=tk.W, padx=5, pady=2)
        self.username_entry = ttk.Entry(search_frame, width=30)
        self.username_entry.grid(row=0, column=1, sticky=(tk.W, tk.E), padx=5, pady=2)
        
        # Subject search
        ttk.Label(search_frame, text="Subject:").grid(row=1, column=0, sticky=tk.W, padx=5, pady=2)
        self.subject_entry = ttk.Entry(search_frame, width=30)
        self.subject_entry.grid(row=1, column=1, sticky=(tk.W, tk.E), padx=5, pady=2)
        
        # From search
        ttk.Label(search_frame, text="From:").grid(row=2, column=0, sticky=tk.W, padx=5, pady=2)
        self.from_entry = ttk.Entry(search_frame, width=30)
        self.from_entry.grid(row=2, column=1, sticky=(tk.W, tk.E), padx=5, pady=2)
        
        # To search
        ttk.Label(search_frame, text="To:").grid(row=3, column=0, sticky=tk.W, padx=5, pady=2)
        self.to_entry = ttk.Entry(search_frame, width=30)
        self.to_entry.grid(row=3, column=1, sticky=(tk.W, tk.E), padx=5, pady=2)
        
        # Machine/POP server
        ttk.Label(search_frame, text="Machine:").grid(row=4, column=0, sticky=tk.W, padx=5, pady=2)
        self.machine_entry = ttk.Entry(search_frame, width=30)
        self.machine_entry.grid(row=4, column=1, sticky=(tk.W, tk.E), padx=5, pady=2)
        ttk.Label(search_frame, text="(ebi1, ebi2, etc.)", font=("TkDefaultFont", 8)).grid(row=4, column=2, sticky=tk.W, padx=2)
        
        # Days
        ttk.Label(search_frame, text="Days:").grid(row=5, column=0, sticky=tk.W, padx=5, pady=2)
        self.days_entry = ttk.Entry(search_frame, width=10)
        self.days_entry.grid(row=5, column=1, sticky=tk.W, padx=5, pady=2)
        ttk.Label(search_frame, text="(leave empty for today only)", font=("TkDefaultFont", 8)).grid(row=5, column=2, sticky=tk.W, padx=2)
        
        # Grep filter
        ttk.Label(search_frame, text="Grep Filter:").grid(row=6, column=0, sticky=tk.W, padx=5, pady=2)
        self.grep_entry = ttk.Entry(search_frame, width=30)
        self.grep_entry.grid(row=6, column=1, sticky=(tk.W, tk.E), padx=5, pady=2)
        ttk.Label(search_frame, text="(shows complete email entries containing match)", font=("TkDefaultFont", 8)).grid(row=6, column=2, sticky=tk.W, padx=2)
        
        # Options/Flags
        options_frame = ttk.LabelFrame(main_frame, text="Options", padding="5")
        options_frame.grid(row=2, column=0, columnspan=2, sticky=(tk.W, tk.E), pady=5)
        
        self.look_back_var = tk.BooleanVar()
        ttk.Checkbutton(options_frame, text="Look back as far as possible (-l)", 
                       variable=self.look_back_var).grid(row=0, column=0, sticky=tk.W, padx=5)
        
        self.summary_var = tk.BooleanVar()
        ttk.Checkbutton(options_frame, text="Print summary stats (-w)", 
                       variable=self.summary_var).grid(row=0, column=1, sticky=tk.W, padx=5)
        
        self.verbose_var = tk.BooleanVar()
        ttk.Checkbutton(options_frame, text="Verbose output (-v)", 
                       variable=self.verbose_var).grid(row=0, column=2, sticky=tk.W, padx=5)
        
        # Search button
        self.search_btn = ttk.Button(main_frame, text="Search", command=self.run_search, state=tk.DISABLED)
        self.search_btn.grid(row=3, column=0, columnspan=2, pady=10)
        
        # Results Section
        results_frame = ttk.LabelFrame(main_frame, text="Results", padding="5")
        results_frame.grid(row=4, column=0, columnspan=2, sticky=(tk.W, tk.E, tk.N, tk.S), pady=5)
        results_frame.columnconfigure(0, weight=1)
        results_frame.rowconfigure(0, weight=1)
        
        self.results_text = scrolledtext.ScrolledText(results_frame, width=80, height=25, wrap=tk.WORD)
        self.results_text.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
        
        # Status bar
        self.status_label = ttk.Label(main_frame, text="Ready", relief=tk.SUNKEN, anchor=tk.W)
        self.status_label.grid(row=5, column=0, columnspan=2, sticky=(tk.W, tk.E), pady=5)
        
    def toggle_connection(self):
        if not self.ssh_connected:
            self.connect_ssh(silent=False)
        else:
            self.disconnect_ssh()

    def connect_ssh(self, silent: bool = False):
        host = self.host_entry.get().strip()
        username = self.ssh_user_entry.get().strip()
        password = self.password_entry.get()
        keyfile = self.keyfile_entry.get().strip()

        if not host:
            if not silent:
                messagebox.showerror("Error", "Please enter a hostname")
            return

        if not username:
            if not silent:
                messagebox.showerror("Error", "Please enter SSH username")
            return

        if not password and not keyfile:
            if not silent:
                messagebox.showerror("Error", "Please provide either password or key file")
            return

        self.status_label.config(text="Connecting...")
        self.connect_btn.config(state=tk.DISABLED)

        def work():
            client = None
            try:
                client = paramiko.SSHClient()
                client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
                if keyfile:
                    try:
                        client.connect(
                            hostname=host, username=username, key_filename=keyfile, timeout=10
                        )
                    except Exception:
                        if not password:
                            raise
                        client.connect(
                            hostname=host, username=username, password=password, timeout=10
                        )
                else:
                    client.connect(
                        hostname=host, username=username, password=password, timeout=10
                    )
                self.root.after(0, lambda: self._on_connect_ok(client, host, username, password, silent))
            except Exception as exc:
                if client:
                    try:
                        client.close()
                    except Exception:
                        pass
                self.root.after(0, lambda: self._on_connect_fail(exc, silent))

        threading.Thread(target=work, daemon=True).start()

    def _on_connect_ok(self, client, host, username, password, silent: bool):
        self.ssh_client = client
        self.ssh_connected = True
        self.connection_status.config(text=f"Connected to {host}", foreground="green")
        self.connect_btn.config(text="Disconnect", state=tk.NORMAL)
        self.search_btn.config(state=tk.NORMAL)
        self.status_label.config(text="Connected successfully")
        if SHARED_AVAILABLE and password:
            shared_credentials.save_shared_ssh_credentials(host, username, password)

    def _on_connect_fail(self, exc, silent: bool):
        self.ssh_client = None
        self.ssh_connected = False
        self.connection_status.config(text="Not Connected", foreground="red")
        self.connect_btn.config(text="Connect", state=tk.NORMAL)
        self.search_btn.config(state=tk.DISABLED)
        if silent:
            self.status_label.config(text="Ready")
        else:
            self.connection_status.config(text="Connection Failed", foreground="red")
            self.status_label.config(text="Connection failed")
            messagebox.showerror("Connection Error", f"Failed to connect: {str(exc)}")
    
    def disconnect_ssh(self):
        if self.ssh_client:
            self.ssh_client.close()
            self.ssh_client = None
        self.ssh_connected = False
        self.connection_status.config(text="Not Connected", foreground="red")
        self.connect_btn.config(text="Connect")
        self.search_btn.config(state=tk.DISABLED)
        self.status_label.config(text="Disconnected")
    
    def build_command(self):
        """Build the mfdeliveries command from GUI inputs."""
        cmd_parts = ["mfdeliveries"]
        
        # Optional username
        username = self.username_entry.get().strip()
        if username:
            cmd_parts.extend(["-u", username])
        
        # Optional search parameters
        subject = self.subject_entry.get().strip()
        if subject:
            cmd_parts.extend(["-s", subject])
        
        from_addr = self.from_entry.get().strip()
        if from_addr:
            cmd_parts.extend(["-f", from_addr])
        
        to_addr = self.to_entry.get().strip()
        if to_addr:
            cmd_parts.extend(["-t", to_addr])
        
        machine = self.machine_entry.get().strip()
        if machine:
            cmd_parts.extend(["-m", machine])
        
        days = self.days_entry.get().strip()
        if days:
            try:
                int(days)  # Validate it's a number
                cmd_parts.extend(["-d", days])
            except ValueError:
                raise ValueError("Days must be a number")
        
        # Flags
        if self.look_back_var.get():
            cmd_parts.append("-l")
        
        if self.summary_var.get():
            cmd_parts.append("-w")
        
        if self.verbose_var.get():
            cmd_parts.append("-v")
        
        # Check if at least one search parameter is provided
        has_search = (username or subject or from_addr or to_addr or machine or days or 
                     self.look_back_var.get() or self.summary_var.get() or self.verbose_var.get())
        if not has_search:
            raise ValueError("Please provide at least one search parameter")
        
        cmd = " ".join(cmd_parts)
        
        # Redirect stderr to stdout to capture all output
        cmd = f"{cmd} 2>&1"
        
        # Add grep filter if provided - extract complete email entries
        grep_filter = self.grep_entry.get().strip()
        if grep_filter:
            # Use awk to extract complete email entries that contain the match
            # Email entries start with "Date:" and end with "Rule:" followed by blank line
            # Escape single quotes and backslashes for awk string
            awk_filter = grep_filter.replace("\\", "\\\\").replace("'", "'\\''")
            # Awk script: track email blocks, mark blocks with matches, print marked blocks
            # Use index() for literal string matching (case-insensitive)
            # Also filter out any risu-related lines that might have slipped through
            awk_script = f"""awk -v pattern="{awk_filter}" '
BEGIN {{ block=""; has_match=0 }}
/^Date:/ {{ 
    if (has_match && block != "") {{ print block; print "" }}
    block=$0
    has_match=0
    next
}}
block != "" {{
    block=block "\\n" $0
    if (index(tolower($0), tolower(pattern)) > 0) has_match=1
    if (/^Rule:/) {{
        if (has_match) {{ print block; print "" }}
        block=""
        has_match=0
    }}
}}
END {{ if (has_match && block != "") {{ print block; print "" }} }}
'"""
            cmd = f"{cmd} | {awk_script}"
        
        return cmd
    
    def run_search(self):
        """Execute the search in a separate thread to avoid blocking the UI."""
        if not self.ssh_connected:
            messagebox.showerror("Error", "Please connect to SSH server first")
            return
        
        try:
            cmd = self.build_command()
        except ValueError as e:
            messagebox.showerror("Error", str(e))
            return
        
        # Disable search button during execution
        self.search_btn.config(state=tk.DISABLED)
        self.status_label.config(text=f"Executing: {cmd}")
        self.results_text.delete(1.0, tk.END)
        self.results_text.insert(tk.END, f"Executing command: {cmd}\n")
        self.results_text.insert(tk.END, "=" * 80 + "\n\n")
        
        # Run in separate thread
        thread = threading.Thread(target=self.execute_command, args=(cmd,))
        thread.daemon = True
        thread.start()
    
    def execute_command(self, cmd):
        """Execute the command via SSH and update the UI."""
        try:
            # If command contains pipe, execute through bash shell
            # paramiko exec_command runs in a shell, but we need to ensure pipes work
            if "|" in cmd:
                # Wrap the entire command in bash -c with proper quoting
                full_cmd = f"bash -c {shlex.quote(cmd)}"
                stdin, stdout, stderr = self.ssh_client.exec_command(full_cmd)
            else:
                stdin, stdout, stderr = self.ssh_client.exec_command(cmd)
            
            # Read output
            output = stdout.read().decode('utf-8', errors='replace')
            error = stderr.read().decode('utf-8', errors='replace')
            
            # Update UI in main thread
            self.root.after(0, self.update_results, output, error, cmd)
            
        except Exception as e:
            self.root.after(0, self.update_results, "", "", cmd, str(e))
    
    def configure_result_tags(self):
        """Configure text tags for result styling and rule-based block colors."""
        self.results_text.tag_config("error", foreground="red")
        self.results_text.tag_config("date", foreground="blue", font=("TkDefaultFont", 9, "bold"))
        self.results_text.tag_config("username", foreground="darkgreen", font=("TkDefaultFont", 9, "bold"))
        self.results_text.tag_config("from", foreground="purple")
        self.results_text.tag_config("to", foreground="darkblue")
        self.results_text.tag_config("subject", foreground="darkred", font=("TkDefaultFont", 9, "bold"))
        self.results_text.tag_config("meta", foreground="gray")
        self.results_text.tag_config("rule_default_accept", background="#90EE90")
        self.results_text.tag_config("rule_blacklist", background="#1a1a1a", foreground="#ffffff")
        self.results_text.tag_config("rule_whitelist", background="#ffffff")
        self.results_text.tag_config("rule_spam", background="#ffff99")
        self.results_text.tag_config("rule_syspat", background="#ff6666", foreground="#ffffff")

    def rule_tag_for_line(self, line):
        """Return block background tag based on Rule: line content."""
        if not line.startswith("Rule:"):
            return None
        rule = line.split(":", 1)[1].strip().lower()
        if "default-accept" in rule:
            return "rule_default_accept"
        if "blacklist" in rule:
            return "rule_blacklist"
        if "whitelist" in rule:
            return "rule_whitelist"
        if "spamprobe" in rule or "spamassassin" in rule:
            return "rule_spam"
        if "syspat" in rule:
            return "rule_syspat"
        return None

    def apply_line_tag(self, line, start_pos, end_pos):
        """Apply foreground tag for a single result line."""
        if line.startswith("Date:"):
            self.results_text.tag_add("date", start_pos, end_pos)
        elif line.startswith("Username:"):
            self.results_text.tag_add("username", start_pos, end_pos)
        elif line.startswith("From:"):
            self.results_text.tag_add("from", start_pos, end_pos)
        elif line.startswith("To:"):
            self.results_text.tag_add("to", start_pos, end_pos)
        elif line.startswith("Subject:"):
            self.results_text.tag_add("subject", start_pos, end_pos)
        elif line.startswith("Folder:") or line.startswith("Rule:"):
            self.results_text.tag_add("meta", start_pos, end_pos)

    def insert_colored_results(self, lines):
        """Insert mail log lines with per-line and per-block rule coloring."""
        block_start = None

        for line in lines:
            if line.startswith("Date:"):
                block_start = self.results_text.index(tk.END + "-1c")

            start_pos = self.results_text.index(tk.END + "-1c")
            self.results_text.insert(tk.END, line + "\n")
            end_pos = self.results_text.index(tk.END + "-1c")
            self.apply_line_tag(line, start_pos, end_pos)

            if line.startswith("Rule:"):
                rule_tag = self.rule_tag_for_line(line)
                if rule_tag and block_start:
                    self.results_text.tag_add(rule_tag, block_start, end_pos)
                block_start = None

    def update_results(self, output, error, cmd, exception=None):
        """Update the results text widget (called from main thread)."""
        self.results_text.delete(1.0, tk.END)
        self.configure_result_tags()
        
        # Show command
        self.results_text.insert(tk.END, f"Command: {cmd}\n")
        self.results_text.insert(tk.END, f"Timestamp: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
        self.results_text.insert(tk.END, "=" * 80 + "\n\n")
        
        if exception:
            self.results_text.insert(tk.END, f"Error: {exception}\n\n", "error")
            self.status_label.config(text="Error executing command")
        elif error:
            self.results_text.insert(tk.END, f"Stderr:\n{error}\n\n", "error")
        
        if output:
            filtered_lines = [
                line for line in output.split('\n')
                if 'risu' not in line.lower() and 'not opening x-mod' not in line.lower()
            ]
            self.insert_colored_results(filtered_lines)
            filtered_output = '\n'.join(filtered_lines)
            self.status_label.config(text=f"Found {self.count_messages(filtered_output)} message(s)")
        else:
            self.results_text.insert(tk.END, "No results found.\n")
            self.status_label.config(text="No results")
        
        # Re-enable search button
        self.search_btn.config(state=tk.NORMAL)
    
    
    def count_messages(self, output):
        """Count the number of messages in the output."""
        # Count occurrences of "Date:" which appears at the start of each message
        return output.count("\nDate:")
    
    def on_closing(self):
        """Handle window closing."""
        if self.ssh_connected:
            self.disconnect_ssh()
        self.root.destroy()


def main():
    root = tk.Tk()
    app = MFDeliveriesGUI(root)
    root.protocol("WM_DELETE_WINDOW", app.on_closing)
    root.mainloop()


if __name__ == "__main__":
    main()
