#!/usr/bin/env python3
"""
Unified Formatter GUI - Combined domain and alias formatter with tabbed interface.
"""
import tkinter as tk
from tkinter import scrolledtext, messagebox, ttk, filedialog
import os
import subprocess
import sys
import threading
from typing import List, Tuple, Dict
import keyring
import getpass
from datetime import datetime

# Shared SSH from work-tools monorepo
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


def _load_ssh_credentials():
    """Prefer shared SSH; fall back to unified_formatter keyring."""
    if SHARED_AVAILABLE:
        shared = shared_credentials.get_shared_ssh_credentials()
        if shared:
            return shared  # host, username, password
    server = keyring.get_password("unified_formatter", "server")
    username = keyring.get_password("unified_formatter", "username")
    password = keyring.get_password("unified_formatter", "password")
    if server and username and password:
        return server, username, password
    return None


def _save_ssh_credentials(server: str, username: str, password: str) -> None:
    """Save to shared store and tool-specific keyring."""
    if SHARED_AVAILABLE:
        shared_credentials.save_shared_ssh_credentials(server, username, password)
    keyring.set_password("unified_formatter", "server", server)
    keyring.set_password("unified_formatter", "username", username)
    keyring.set_password("unified_formatter", "password", password)


def _clear_ssh_credentials() -> None:
    if SHARED_AVAILABLE:
        shared_credentials.clear_shared_ssh_credentials()
    for key in ("server", "username", "password"):
        try:
            keyring.delete_password("unified_formatter", key)
        except keyring.errors.PasswordDeleteError:
            pass


def get_sshpass_path() -> str:
    """Resolve sshpass binary, preferring bundled copy when running as AppImage."""
    candidates = []
    if getattr(sys, "frozen", False):
        candidates.append(os.path.join(os.path.dirname(sys.executable), "sshpass"))
    appdir = os.environ.get("APPDIR")
    if appdir:
        candidates.append(os.path.join(appdir, "usr", "bin", "sshpass"))
    for path in candidates:
        if os.path.isfile(path) and os.access(path, os.X_OK):
            return path
    return "sshpass"


def parse_emails(input_text: str) -> List[Tuple[str, str]]:
    """
    Parse email mappings and filter out invalid entries.
    Only processes lines that contain an @ symbol.
    
    Args:
        input_text: Raw text with email mappings
        
    Returns:
        List of valid email mapping tuples
    """
    lines = input_text.strip().split('\n')
    valid_mappings: List[Tuple[str, str]] = []
    
    # Parse and filter
    for line in lines:
        line = line.strip()
        if not line:
            continue
        
        # Only process lines that contain an @ symbol
        if '@' not in line:
            continue
            
        parts = line.split()
        if len(parts) >= 2:
            source = parts[0]
            destination = parts[1]
            
            # Skip entries with no-such-user
            if 'no-such-user' not in destination:
                valid_mappings.append((source, destination))
    
    return valid_mappings


def parse_domains(input_text: str) -> List[Dict]:
    """Parse domain command output into structured data."""
    lines = input_text.strip().split('\n')
    domains = []
    
    # Check if this is verbose output (has table format)
    if "Domain Report For UID" in input_text or "Domain" in input_text and "Pri" in input_text:
        # Parse verbose table format
        in_table = False
        for line in lines:
            line = line.strip()
            if "---" in line and "Domain Report" in line:
                continue
            if "Domain" in line and "Pri" in line and "Sec" in line:
                in_table = True
                continue
            if "---" in line and in_table:
                continue
            if in_table and line and not line.startswith("---"):
                # Parse table row
                parts = line.split()
                if len(parts) >= 6:
                    domain = parts[0]
                    pri = parts[1] if len(parts) > 1 else "N"
                    sec = parts[2] if len(parts) > 2 else "N"
                    mail = parts[3] if len(parts) > 3 else "N"
                    rsp = parts[4] if len(parts) > 4 else "N"
                    ar = parts[5] if len(parts) > 5 else "N"
                    exp_date = parts[6] if len(parts) > 6 else "Unknown"
                    
                    domains.append({
                        'domain': domain,
                        'primary': pri,
                        'secondary': sec,
                        'mail': mail,
                        'rsp': rsp,
                        'ar': ar,
                        'expiry': exp_date
                    })
    else:
        # Parse simple list format
        for line in lines:
            line = line.strip()
            if line and not line.startswith('<') and not line.startswith('['):
                domains.append({
                    'domain': line,
                    'primary': 'Unknown',
                    'secondary': 'Unknown',
                    'mail': 'Unknown',
                    'rsp': 'Unknown',
                    'ar': 'Unknown',
                    'expiry': 'Unknown'
                })
    
    return domains


# Email formatting functions
def format_html_output(valid_mappings: List[Tuple[str, str]]) -> str:
    """Format mappings as HTML table for email clients."""
    if not valid_mappings:
        return "No valid email mappings found."
    
    max_source_len = max(len(mapping[0]) for mapping in valid_mappings)
    max_dest_len = max(len(mapping[1]) for mapping in valid_mappings)
    
    output = []
    
    # Create a more email-friendly HTML table
    output.append("<!DOCTYPE html>")
    output.append("<html><body>")
    output.append("<table border='1' cellpadding='8' cellspacing='0' style='border-collapse: collapse; font-family: monospace; font-size: 12px; width: 100%;'>")
    
    # Header row
    output.append("<tr style='background-color: #f0f0f0; font-weight: bold;'>")
    output.append(f"<td style='border: 1px solid #333; padding: 8px;'>{'SOURCE EMAIL':<{max_source_len}}</td>")
    output.append("<td style='border: 1px solid #333; padding: 8px; text-align: center; width: 50px;'>→</td>")
    output.append(f"<td style='border: 1px solid #333; padding: 8px;'>{'DESTINATION EMAIL':<{max_dest_len}}</td>")
    output.append("</tr>")
    
    # Email mappings
    for source, destination in valid_mappings:
        output.append("<tr>")
        output.append(f"<td style='border: 1px solid #333; padding: 8px;'>{source:<{max_source_len}}</td>")
        output.append("<td style='border: 1px solid #333; padding: 8px; text-align: center;'>→</td>")
        output.append(f"<td style='border: 1px solid #333; padding: 8px;'>{destination:<{max_dest_len}}</td>")
        output.append("</tr>")
    
    output.append("</table>")
    output.append(f"<p><strong>Total mappings: {len(valid_mappings)}</strong></p>")
    output.append("</body></html>")
    
    return '\n'.join(output)


def format_plain_text_output(valid_mappings: List[Tuple[str, str]]) -> str:
    """Format mappings as plain text for copy-paste."""
    if not valid_mappings:
        return "No valid email mappings found."
    
    max_source_len = max(len(mapping[0]) for mapping in valid_mappings)
    max_dest_len = max(len(mapping[1]) for mapping in valid_mappings)
    
    output = []
    
    # Header
    header = f"{'SOURCE EMAIL':<{max_source_len}}  →  {'DESTINATION EMAIL':<{max_dest_len}}"
    separator = "=" * len(header)
    
    output.append(separator)
    output.append(header)
    output.append(separator)
    
    # Email mappings
    for source, destination in valid_mappings:
        output.append(f"{source:<{max_source_len}}  →  {destination:<{max_dest_len}}")
    
    output.append(separator)
    output.append(f"\nTotal mappings: {len(valid_mappings)}")
    
    return '\n'.join(output)


def format_email_friendly_output(valid_mappings: List[Tuple[str, str]]) -> str:
    """Format mappings for email clients using simple formatting."""
    if not valid_mappings:
        return "No valid email mappings found."
    
    output = []
    
    # Simple header
    output.append("EMAIL ALIAS MAPPINGS")
    output.append("=" * 50)
    output.append("")
    
    # Email mappings with consistent spacing
    for source, destination in valid_mappings:
        output.append(f"{source:<35} → {destination}")
    
    output.append("")
    output.append("=" * 50)
    output.append(f"Total mappings: {len(valid_mappings)}")
    
    return '\n'.join(output)


# Domain formatting functions
def format_domain_simple(domains: List[Dict]) -> str:
    """Format as simple domain list."""
    if not domains:
        return "No valid domains found."
    
    output = []
    output.append("DOMAIN LIST")
    output.append("=" * 50)
    output.append("")
    
    for domain_info in domains:
        output.append(domain_info['domain'])
    
    output.append("")
    output.append("=" * 50)
    output.append(f"Total domains: {len(domains)}")
    
    return '\n'.join(output)


def format_domain_table(domains: List[Dict]) -> str:
    """Format as detailed table."""
    if not domains:
        return "No valid domains found."
    
    output = []
    output.append("DOMAIN DETAILS")
    output.append("=" * 80)
    output.append("")
    
    # Header
    header = f"{'Domain':<35} {'Pri':<3} {'Sec':<3} {'Mail':<4} {'RSP':<3} {'A/R':<3} {'Expiry':<12}"
    output.append(header)
    output.append("-" * len(header))
    
    # Domain rows
    for domain_info in domains:
        row = f"{domain_info['domain']:<35} {domain_info['primary']:<3} {domain_info['secondary']:<3} {domain_info['mail']:<4} {domain_info['rsp']:<3} {domain_info['ar']:<3} {domain_info['expiry']:<12}"
        output.append(row)
    
    output.append("-" * len(header))
    output.append(f"\nTotal domains: {len(domains)}")
    
    return '\n'.join(output)


def format_domain_email(domains: List[Dict]) -> str:
    """Format for email clients."""
    if not domains:
        return "No valid domains found."
    
    output = []
    output.append("DOMAIN MANAGEMENT REPORT")
    output.append("=" * 60)
    output.append("")
    
    for domain_info in domains:
        output.append(f"Domain: {domain_info['domain']}")
        if domain_info['expiry'] != 'Unknown':
            output.append(f"  Expiry: {domain_info['expiry']}")
        if domain_info['primary'] != 'Unknown':
            output.append(f"  Primary DNS: {domain_info['primary']}")
        if domain_info['mail'] != 'Unknown':
            output.append(f"  Mail: {domain_info['mail']}")
        output.append("")
    
    output.append("=" * 60)
    output.append(f"Total domains: {len(domains)}")
    
    return '\n'.join(output)


def parse_lastpop(input_text: str) -> List[Dict]:
    """Parse lastpop command output into structured data."""
    lines = input_text.strip().split('\n')
    entries = []
    
    # Patterns that indicate lines to skip (error messages, warnings, etc.)
    skip_patterns = [
        'usage:', 'by default', 'not opening', 'not risu', 'this is not',
        'this line should be ignored', 'error', 'warning', 'failed',
        'cannot', 'unable', 'invalid', 'is not risu'
    ]
    
    for line in lines:
        line = line.strip()
        if not line:
            continue
        
        # Skip header lines or help text
        if line.startswith('Usage:') or line.startswith('By default') or line.startswith('-'):
            continue
        
        # Skip lines that match error/warning patterns (case-insensitive)
        line_lower = line.lower()
        if any(pattern in line_lower for pattern in skip_patterns):
            continue
        
        # Skip lines that are all lowercase and don't look like data (likely error messages)
        if line.islower() and len(line.split()) > 3 and not any(char.isdigit() for char in line):
            # Check if it looks like a date (contains numbers) or is a short username
            if not any(char.isdigit() for char in line) and len(line) > 20:
                continue
        
        # Parse tab-delimited format (if -t option was used)
        if '\t' in line:
            parts = line.split('\t')
            if len(parts) >= 2:
                username = parts[0].strip()
                date = parts[1].strip() if len(parts) > 1 else "Unknown"
                # Validate that username looks reasonable (not an error message)
                # Also check if the date part contains error patterns
                if username and not any(pattern in username.lower() for pattern in skip_patterns):
                    if not any(pattern in date.lower() for pattern in skip_patterns):
                        entries.append({
                            'username': username,
                            'date': date,
                            'raw': line
                        })
        else:
            # Parse space-separated format
            parts = line.split()
            if len(parts) >= 2:
                username = parts[0]
                # Date might be in multiple parts (e.g., "Mon Jan 15 10:30:00 2024")
                date = ' '.join(parts[1:]) if len(parts) > 1 else "Unknown"
                # Validate that username looks reasonable
                # Check if the date part contains error patterns (like "is not risu")
                if username and not any(pattern in username.lower() for pattern in skip_patterns):
                    if not any(pattern in date.lower() for pattern in skip_patterns):
                        entries.append({
                            'username': username,
                            'date': date,
                            'raw': line
                        })
            elif len(parts) == 1:
                # Just username, no date - only accept if it looks like a valid username
                username = parts[0]
                # Skip if it looks like an error message (all lowercase, long, no special chars)
                if username and not (username.islower() and len(username) > 20 and '@' not in username):
                    if not any(pattern in username.lower() for pattern in skip_patterns):
                        entries.append({
                            'username': username,
                            'date': "Never",
                            'raw': line
                        })
    
    return entries


def format_lastpop_simple(entries: List[Dict]) -> str:
    """Format as simple list."""
    if not entries:
        return "No lastpop data found."
    
    output = []
    output.append("LAST POP/IMAP CONNECTION REPORT")
    output.append("=" * 60)
    output.append("")
    
    for entry in entries:
        output.append(f"{entry['username']:<30} {entry['date']}")
    
    output.append("")
    output.append("=" * 60)
    output.append(f"Total entries: {len(entries)}")
    
    return '\n'.join(output)


def format_lastpop_table(entries: List[Dict]) -> str:
    """Format as detailed table."""
    if not entries:
        return "No lastpop data found."
    
    output = []
    output.append("LAST POP/IMAP CONNECTION DETAILS")
    output.append("=" * 80)
    output.append("")
    
    # Header
    header = f"{'Username':<35} {'Last Connection Date':<45}"
    output.append(header)
    output.append("-" * len(header))
    
    # Entries
    for entry in entries:
        row = f"{entry['username']:<35} {entry['date']:<45}"
        output.append(row)
    
    output.append("-" * len(header))
    output.append(f"\nTotal entries: {len(entries)}")
    
    return '\n'.join(output)


def format_lastpop_email(entries: List[Dict]) -> str:
    """Format for email clients."""
    if not entries:
        return "No lastpop data found."
    
    output = []
    output.append("LAST POP/IMAP CONNECTION REPORT")
    output.append("=" * 60)
    output.append("")
    
    for entry in entries:
        output.append(f"Username: {entry['username']}")
        output.append(f"  Last Connection: {entry['date']}")
        output.append("")
    
    output.append("=" * 60)
    output.append(f"Total entries: {len(entries)}")
    
    return '\n'.join(output)


class UnifiedFormatterApp:
    """Unified GUI application for formatting domains and aliases."""
    
    def __init__(self, root):
        self.root = root
        self.root.title("Unified Formatter - Domains & Aliases")
        self.root.geometry("1200x900")
        
        # Store data
        self.domain_data = []
        self.alias_data = []
        self.lastpop_data = []
        self.raw_output = ""
        
        # Check for stored credentials (shared first)
        loaded = _load_ssh_credentials()
        if loaded:
            self.stored_server, self.stored_username, self.stored_password = loaded
        else:
            self.stored_server = self.stored_username = self.stored_password = None
        
        # Show credential dialog if not stored
        if not all([self.stored_server, self.stored_username, self.stored_password]):
            self.show_credential_dialog()
        
        # Create notebook for tabs
        self.notebook = ttk.Notebook(root)
        self.notebook.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        
        # Create tabs
        self.create_domain_tab()
        self.create_alias_tab()
        self.create_lastpop_tab()
        
        # Status bar
        self.status_label = tk.Label(
            root,
            text="Ready - Use tabs to switch between Domain, Alias, and LastPOP formatting",
            font=("Arial", 9),
            bg="#e0e0e0",
            anchor="w",
            padx=10,
            pady=5
        )
        self.status_label.pack(side=tk.BOTTOM, fill=tk.X)
    
    def create_domain_tab(self):
        """Create the domain formatting tab."""
        domain_frame = ttk.Frame(self.notebook)
        self.notebook.add(domain_frame, text="🌐 Domain Formatter")
        
        # Configure grid weights
        domain_frame.grid_rowconfigure(2, weight=1)
        domain_frame.grid_rowconfigure(4, weight=1)
        domain_frame.grid_columnconfigure(0, weight=1)
        
        # SSH Configuration section
        config_frame = tk.LabelFrame(domain_frame, text="SSH Configuration", font=("Arial", 12, "bold"))
        config_frame.grid(row=0, column=0, padx=10, pady=5, sticky="ew")
        config_frame.grid_columnconfigure(1, weight=1)
        
        # User/Domain input
        tk.Label(config_frame, text="User/Domain:").grid(row=0, column=0, padx=5, pady=2, sticky="w")
        self.domain_user_var = tk.StringVar(value="")
        user_entry = tk.Entry(config_frame, textvariable=self.domain_user_var, width=20)
        user_entry.grid(row=0, column=1, padx=5, pady=2, sticky="w")
        
        # Options
        options_frame = tk.Frame(config_frame)
        options_frame.grid(row=0, column=2, columnspan=2, padx=5, pady=2, sticky="w")
        
        self.domain_verbose_var = tk.BooleanVar(value=True)
        verbose_check = tk.Checkbutton(options_frame, text="Verbose (-v)", variable=self.domain_verbose_var)
        verbose_check.pack(side=tk.LEFT, padx=5)
        
        self.domain_sort_var = tk.BooleanVar(value=False)
        sort_check = tk.Checkbutton(options_frame, text="Sort by Expiry (-s)", variable=self.domain_sort_var)
        sort_check.pack(side=tk.LEFT, padx=5)
        
        self.domain_search_var = tk.BooleanVar(value=False)
        domain_check = tk.Checkbutton(options_frame, text="Domain Search (-d)", variable=self.domain_search_var)
        domain_check.pack(side=tk.LEFT, padx=5)
        
        # Button frame
        button_frame = tk.Frame(config_frame)
        button_frame.grid(row=2, column=0, columnspan=4, pady=10)
        
        # Fetch button
        fetch_btn = tk.Button(
            button_frame,
            text="Fetch Domain Data",
            command=self.fetch_domains,
            font=("Arial", 11, "bold"),
            bg="#4CAF50",
            fg="white",
            padx=20,
            pady=5,
            cursor="hand2"
        )
        fetch_btn.pack(side=tk.LEFT, padx=(0, 10))
        
        # Credentials button
        cred_btn = tk.Button(
            button_frame,
            text="Manage Credentials",
            command=self.show_credential_dialog,
            font=("Arial", 11),
            bg="#FF9800",
            fg="white",
            padx=20,
            pady=5,
            cursor="hand2"
        )
        cred_btn.pack(side=tk.LEFT)
        
        # Input section
        input_label = tk.Label(
            domain_frame, 
            text="Raw Domain Data (or paste manually):", 
            font=("Arial", 12, "bold"),
            pady=5
        )
        input_label.grid(row=1, column=0, sticky="w", padx=10)
        
        self.domain_input_text = scrolledtext.ScrolledText(
            domain_frame, 
            width=120, 
            height=12,
            font=("Courier", 10),
            wrap=tk.WORD
        )
        self.domain_input_text.grid(row=2, column=0, padx=10, pady=5, sticky="nsew")
        
        # Action buttons
        action_frame = tk.Frame(domain_frame)
        action_frame.grid(row=3, column=0, pady=10)
        
        # Format buttons
        simple_btn = tk.Button(
            action_frame,
            text="Simple List",
            command=self.format_domain_simple,
            font=("Arial", 11),
            bg="#FF9800",
            fg="white",
            padx=20,
            pady=10,
            cursor="hand2"
        )
        simple_btn.pack(side=tk.LEFT, padx=5)
        
        table_btn = tk.Button(
            action_frame,
            text="Formatted Table",
            command=self.format_domain_table,
            font=("Arial", 11),
            bg="#9C27B0",
            fg="white",
            padx=20,
            pady=10,
            cursor="hand2"
        )
        table_btn.pack(side=tk.LEFT, padx=5)
        
        email_btn = tk.Button(
            action_frame,
            text="Email Format",
            command=self.format_domain_email,
            font=("Arial", 11),
            bg="#607D8B",
            fg="white",
            padx=20,
            pady=10,
            cursor="hand2"
        )
        email_btn.pack(side=tk.LEFT, padx=5)
        
        # Save to file button
        save_btn = tk.Button(
            action_frame,
            text="Save to .txt File",
            command=self.save_domain_to_file,
            font=("Arial", 11),
            bg="#00BCD4",
            fg="white",
            padx=20,
            pady=10,
            cursor="hand2"
        )
        save_btn.pack(side=tk.LEFT, padx=5)
        
        # Clear button
        clear_btn = tk.Button(
            action_frame,
            text="Clear All",
            command=self.clear_domain_all,
            font=("Arial", 11),
            bg="#f44336",
            fg="white",
            padx=20,
            pady=10,
            cursor="hand2"
        )
        clear_btn.pack(side=tk.LEFT, padx=5)
        
        # Copy button
        copy_btn = tk.Button(
            action_frame,
            text="Copy Output",
            command=self.copy_domain_output,
            font=("Arial", 11),
            bg="#2196F3",
            fg="white",
            padx=20,
            pady=10,
            cursor="hand2"
        )
        copy_btn.pack(side=tk.LEFT, padx=5)
        
        # Output section
        output_label = tk.Label(
            domain_frame, 
            text="Formatted Output:", 
            font=("Arial", 12, "bold"),
            pady=5
        )
        output_label.grid(row=4, column=0, sticky="w", padx=10)
        
        self.domain_output_text = scrolledtext.ScrolledText(
            domain_frame, 
            width=120, 
            height=15,
            font=("Courier", 10),
            wrap=tk.NONE,
            bg="#f5f5f5"
        )
        self.domain_output_text.grid(row=5, column=0, padx=10, pady=5, sticky="nsew")
    
    def create_alias_tab(self):
        """Create the alias formatting tab."""
        alias_frame = ttk.Frame(self.notebook)
        self.notebook.add(alias_frame, text="📧 Alias Formatter")
        
        # Configure grid weights
        alias_frame.grid_rowconfigure(2, weight=1)
        alias_frame.grid_rowconfigure(4, weight=1)
        alias_frame.grid_columnconfigure(0, weight=1)
        
        # SSH Configuration section
        config_frame = tk.LabelFrame(alias_frame, text="SSH Configuration", font=("Arial", 12, "bold"))
        config_frame.grid(row=0, column=0, padx=10, pady=5, sticky="ew")
        config_frame.grid_columnconfigure(1, weight=1)
        
        # Domain input
        tk.Label(config_frame, text="Domain:").grid(row=0, column=0, padx=5, pady=2, sticky="w")
        self.alias_domain_var = tk.StringVar(value="")
        domain_entry = tk.Entry(config_frame, textvariable=self.alias_domain_var, width=20)
        domain_entry.grid(row=0, column=1, padx=5, pady=2, sticky="w")
        
        # Options
        options_frame = tk.Frame(config_frame)
        options_frame.grid(row=0, column=2, columnspan=2, padx=5, pady=2, sticky="w")
        
        self.alias_verbose_var = tk.BooleanVar(value=False)
        verbose_check = tk.Checkbutton(options_frame, text="Verbose (-v)", variable=self.alias_verbose_var)
        verbose_check.pack(side=tk.LEFT, padx=5)
        
        self.alias_comments_var = tk.BooleanVar(value=False)
        comments_check = tk.Checkbutton(options_frame, text="Include Comments (-v)", variable=self.alias_comments_var)
        comments_check.pack(side=tk.LEFT, padx=5)
        
        # Button frame
        button_frame = tk.Frame(config_frame)
        button_frame.grid(row=2, column=0, columnspan=4, pady=10)
        
        # Fetch button
        fetch_btn = tk.Button(
            button_frame,
            text="Fetch Aliases",
            command=self.fetch_aliases,
            font=("Arial", 11, "bold"),
            bg="#4CAF50",
            fg="white",
            padx=20,
            pady=5,
            cursor="hand2"
        )
        fetch_btn.pack(side=tk.LEFT, padx=(0, 10))
        
        # Credentials button
        cred_btn = tk.Button(
            button_frame,
            text="Manage Credentials",
            command=self.show_credential_dialog,
            font=("Arial", 11),
            bg="#FF9800",
            fg="white",
            padx=20,
            pady=5,
            cursor="hand2"
        )
        cred_btn.pack(side=tk.LEFT)
        
        # Input section
        input_label = tk.Label(
            alias_frame, 
            text="Raw Alias Data (or paste manually):", 
            font=("Arial", 12, "bold"),
            pady=5
        )
        input_label.grid(row=1, column=0, sticky="w", padx=10)
        
        self.alias_input_text = scrolledtext.ScrolledText(
            alias_frame, 
            width=120, 
            height=12,
            font=("Courier", 10),
            wrap=tk.WORD
        )
        self.alias_input_text.grid(row=2, column=0, padx=10, pady=5, sticky="nsew")
        
        # Action buttons
        action_frame = tk.Frame(alias_frame)
        action_frame.grid(row=3, column=0, pady=10)
        
        # Format buttons
        text_btn = tk.Button(
            action_frame,
            text="Format as Plain Text",
            command=self.format_alias_plain_text,
            font=("Arial", 11),
            bg="#9C27B0",
            fg="white",
            padx=20,
            pady=10,
            cursor="hand2"
        )
        text_btn.pack(side=tk.LEFT, padx=5)
        
        email_btn = tk.Button(
            action_frame,
            text="Format for Email",
            command=self.format_alias_email,
            font=("Arial", 11),
            bg="#607D8B",
            fg="white",
            padx=20,
            pady=10,
            cursor="hand2"
        )
        email_btn.pack(side=tk.LEFT, padx=5)
        
        # Save to file button
        save_btn = tk.Button(
            action_frame,
            text="Save to .txt File",
            command=self.save_alias_to_file,
            font=("Arial", 11),
            bg="#00BCD4",
            fg="white",
            padx=20,
            pady=10,
            cursor="hand2"
        )
        save_btn.pack(side=tk.LEFT, padx=5)
        
        # Clear button
        clear_btn = tk.Button(
            action_frame,
            text="Clear All",
            command=self.clear_alias_all,
            font=("Arial", 11),
            bg="#f44336",
            fg="white",
            padx=20,
            pady=10,
            cursor="hand2"
        )
        clear_btn.pack(side=tk.LEFT, padx=5)
        
        # Copy button
        copy_btn = tk.Button(
            action_frame,
            text="Copy Output",
            command=self.copy_alias_output,
            font=("Arial", 11),
            bg="#2196F3",
            fg="white",
            padx=20,
            pady=10,
            cursor="hand2"
        )
        copy_btn.pack(side=tk.LEFT, padx=5)
        
        # Output section
        output_label = tk.Label(
            alias_frame, 
            text="Formatted Output:", 
            font=("Arial", 12, "bold"),
            pady=5
        )
        output_label.grid(row=4, column=0, sticky="w", padx=10)
        
        self.alias_output_text = scrolledtext.ScrolledText(
            alias_frame, 
            width=120, 
            height=15,
            font=("Courier", 10),
            wrap=tk.NONE,
            bg="#f5f5f5"
        )
        self.alias_output_text.grid(row=5, column=0, padx=10, pady=5, sticky="nsew")
    
    def create_lastpop_tab(self):
        """Create the lastpop formatting tab."""
        lastpop_frame = ttk.Frame(self.notebook)
        self.notebook.add(lastpop_frame, text="📬 LastPOP Formatter")
        
        # Configure grid weights
        lastpop_frame.grid_rowconfigure(2, weight=1)
        lastpop_frame.grid_rowconfigure(4, weight=1)
        lastpop_frame.grid_columnconfigure(0, weight=1)
        
        # SSH Configuration section
        config_frame = tk.LabelFrame(lastpop_frame, text="SSH Configuration", font=("Arial", 12, "bold"))
        config_frame.grid(row=0, column=0, padx=10, pady=5, sticky="ew")
        config_frame.grid_columnconfigure(1, weight=1)
        
        # Username(s) input (can be multiple)
        tk.Label(config_frame, text="Username(s):").grid(row=0, column=0, padx=5, pady=2, sticky="w")
        self.lastpop_user_var = tk.StringVar(value="")
        user_entry = tk.Entry(config_frame, textvariable=self.lastpop_user_var, width=30)
        user_entry.grid(row=0, column=1, padx=5, pady=2, sticky="w")
        tk.Label(config_frame, text="(space-separated for multiple)", font=("Arial", 8)).grid(row=0, column=2, padx=5, pady=2, sticky="w")
        
        # Options
        options_frame = tk.Frame(config_frame)
        options_frame.grid(row=1, column=0, columnspan=4, padx=5, pady=2, sticky="w")
        
        self.lastpop_all_var = tk.BooleanVar(value=False)
        all_check = tk.Checkbutton(options_frame, text="All Accounts (-a)", variable=self.lastpop_all_var)
        all_check.pack(side=tk.LEFT, padx=5)
        
        self.lastpop_date_sort_var = tk.BooleanVar(value=False)
        date_check = tk.Checkbutton(options_frame, text="Sort by Date (-d)", variable=self.lastpop_date_sort_var)
        date_check.pack(side=tk.LEFT, padx=5)
        
        self.lastpop_tab_delimited_var = tk.BooleanVar(value=False)
        tab_check = tk.Checkbutton(options_frame, text="Tab-delimited (-t)", variable=self.lastpop_tab_delimited_var)
        tab_check.pack(side=tk.LEFT, padx=5)
        
        # Preference domain input
        pref_frame = tk.Frame(config_frame)
        pref_frame.grid(row=2, column=0, columnspan=4, padx=5, pady=2, sticky="w")
        tk.Label(pref_frame, text="Prefer Domain (-p):").pack(side=tk.LEFT, padx=(0, 5))
        self.lastpop_pref_var = tk.StringVar(value="")
        pref_entry = tk.Entry(pref_frame, textvariable=self.lastpop_pref_var, width=20)
        pref_entry.pack(side=tk.LEFT, padx=5)
        
        # Button frame
        button_frame = tk.Frame(config_frame)
        button_frame.grid(row=3, column=0, columnspan=4, pady=10)
        
        # Fetch button
        fetch_btn = tk.Button(
            button_frame,
            text="Fetch LastPOP Data",
            command=self.fetch_lastpop,
            font=("Arial", 11, "bold"),
            bg="#4CAF50",
            fg="white",
            padx=20,
            pady=5,
            cursor="hand2"
        )
        fetch_btn.pack(side=tk.LEFT, padx=(0, 10))
        
        # Credentials button
        cred_btn = tk.Button(
            button_frame,
            text="Manage Credentials",
            command=self.show_credential_dialog,
            font=("Arial", 11),
            bg="#FF9800",
            fg="white",
            padx=20,
            pady=5,
            cursor="hand2"
        )
        cred_btn.pack(side=tk.LEFT)
        
        # Input section
        input_label = tk.Label(
            lastpop_frame, 
            text="Raw LastPOP Data (or paste manually):", 
            font=("Arial", 12, "bold"),
            pady=5
        )
        input_label.grid(row=1, column=0, sticky="w", padx=10)
        
        self.lastpop_input_text = scrolledtext.ScrolledText(
            lastpop_frame, 
            width=120, 
            height=12,
            font=("Courier", 10),
            wrap=tk.WORD
        )
        self.lastpop_input_text.grid(row=2, column=0, padx=10, pady=5, sticky="nsew")
        
        # Action buttons
        action_frame = tk.Frame(lastpop_frame)
        action_frame.grid(row=3, column=0, pady=10)
        
        # Format buttons
        simple_btn = tk.Button(
            action_frame,
            text="Simple List",
            command=self.format_lastpop_simple,
            font=("Arial", 11),
            bg="#FF9800",
            fg="white",
            padx=20,
            pady=10,
            cursor="hand2"
        )
        simple_btn.pack(side=tk.LEFT, padx=5)
        
        table_btn = tk.Button(
            action_frame,
            text="Formatted Table",
            command=self.format_lastpop_table,
            font=("Arial", 11),
            bg="#9C27B0",
            fg="white",
            padx=20,
            pady=10,
            cursor="hand2"
        )
        table_btn.pack(side=tk.LEFT, padx=5)
        
        email_btn = tk.Button(
            action_frame,
            text="Email Format",
            command=self.format_lastpop_email,
            font=("Arial", 11),
            bg="#607D8B",
            fg="white",
            padx=20,
            pady=10,
            cursor="hand2"
        )
        email_btn.pack(side=tk.LEFT, padx=5)
        
        # Save to file button
        save_btn = tk.Button(
            action_frame,
            text="Save to .txt File",
            command=self.save_lastpop_to_file,
            font=("Arial", 11),
            bg="#00BCD4",
            fg="white",
            padx=20,
            pady=10,
            cursor="hand2"
        )
        save_btn.pack(side=tk.LEFT, padx=5)
        
        # Clear button
        clear_btn = tk.Button(
            action_frame,
            text="Clear All",
            command=self.clear_lastpop_all,
            font=("Arial", 11),
            bg="#f44336",
            fg="white",
            padx=20,
            pady=10,
            cursor="hand2"
        )
        clear_btn.pack(side=tk.LEFT, padx=5)
        
        # Copy button
        copy_btn = tk.Button(
            action_frame,
            text="Copy Output",
            command=self.copy_lastpop_output,
            font=("Arial", 11),
            bg="#2196F3",
            fg="white",
            padx=20,
            pady=10,
            cursor="hand2"
        )
        copy_btn.pack(side=tk.LEFT, padx=5)
        
        # Output section
        output_label = tk.Label(
            lastpop_frame, 
            text="Formatted Output:", 
            font=("Arial", 12, "bold"),
            pady=5
        )
        output_label.grid(row=4, column=0, sticky="w", padx=10)
        
        self.lastpop_output_text = scrolledtext.ScrolledText(
            lastpop_frame, 
            width=120, 
            height=15,
            font=("Courier", 10),
            wrap=tk.NONE,
            bg="#f5f5f5"
        )
        self.lastpop_output_text.grid(row=5, column=0, padx=10, pady=5, sticky="nsew")
    
    def show_credential_dialog(self):
        """Show dialog to collect and store SSH credentials."""
        dialog = tk.Toplevel(self.root)
        dialog.title("SSH Credentials Setup")
        dialog.geometry("400x300")
        dialog.resizable(False, False)
        dialog.transient(self.root)
        dialog.grab_set()
        
        # Center the dialog
        dialog.geometry("+%d+%d" % (self.root.winfo_rootx() + 50, self.root.winfo_rooty() + 50))
        
        # Main frame
        main_frame = tk.Frame(dialog, padx=20, pady=20)
        main_frame.pack(fill=tk.BOTH, expand=True)
        
        # Title
        title_label = tk.Label(main_frame, text="SSH Server Credentials", font=("Arial", 14, "bold"))
        title_label.pack(pady=(0, 20))
        
        # Server
        tk.Label(main_frame, text="Server:").pack(anchor="w")
        server_entry = tk.Entry(main_frame, width=30)
        server_entry.pack(pady=(0, 10), fill=tk.X)
        server_entry.insert(0, self.stored_server or "dobutsu")
        
        # Username
        tk.Label(main_frame, text="Username:").pack(anchor="w")
        username_entry = tk.Entry(main_frame, width=30)
        username_entry.pack(pady=(0, 10), fill=tk.X)
        if self.stored_username:
            username_entry.insert(0, self.stored_username)
        
        # Password
        tk.Label(main_frame, text="Password:").pack(anchor="w")
        password_entry = tk.Entry(main_frame, width=30, show="*")
        password_entry.pack(pady=(0, 20), fill=tk.X)
        
        # Buttons
        button_frame = tk.Frame(main_frame)
        button_frame.pack(fill=tk.X, pady=(10, 0))
        
        def save_credentials():
            server = server_entry.get().strip()
            username = username_entry.get().strip()
            password = password_entry.get().strip()
            
            if not all([server, username, password]):
                messagebox.showerror("Error", "Please fill in all fields!")
                return
            
            _save_ssh_credentials(server, username, password)
            self.stored_server = server
            self.stored_username = username
            self.stored_password = password
            
            dialog.destroy()
            messagebox.showinfo("Success", "Credentials saved securely (shared)!")
        
        def clear_credentials():
            _clear_ssh_credentials()
            self.stored_server = self.stored_username = self.stored_password = None
            dialog.destroy()
            messagebox.showinfo("Cleared", "Stored credentials cleared!")
        
        save_btn = tk.Button(button_frame, text="Save", command=save_credentials, 
                            bg="#4CAF50", fg="white", padx=20)
        save_btn.pack(side=tk.LEFT, padx=(0, 10))
        
        clear_btn = tk.Button(button_frame, text="Clear Stored", command=clear_credentials,
                            bg="#f44336", fg="white", padx=20)
        clear_btn.pack(side=tk.LEFT)
        
        # Don't auto-focus to avoid highlighting issues
        # server_entry.focus()
    
    # Domain methods
    def fetch_domains(self):
        """Fetch domain data from SSH server."""
        server = self.stored_server
        username = self.stored_username
        user = self.domain_user_var.get().strip()
        
        if not server or not self.stored_password:
            messagebox.showwarning("Missing Credentials", "Please set up SSH credentials first using 'Manage Credentials'!")
            return
        
        if not user:
            messagebox.showwarning("Missing Info", "Please enter user/domain!")
            return
        
        # Build command
        cmd_parts = ["list-user-domains"]
        if self.domain_verbose_var.get():
            cmd_parts.append("-v")
        if self.domain_sort_var.get():
            cmd_parts.append("-s")
        if self.domain_search_var.get():
            cmd_parts.append("-d")
        cmd_parts.append(user)
        
        # Build SSH command with sshpass for password authentication
        ssh_cmd = [get_sshpass_path(), "-p", self.stored_password, "ssh", "-o", "StrictHostKeyChecking=no"]
        if username:
            ssh_cmd.extend(["-l", username])
        ssh_cmd.append(server)
        ssh_cmd.extend(cmd_parts)
        
        self.status_label.config(text="Connecting to server...", fg="blue")
        
        # Run SSH command in thread
        def run_ssh():
            try:
                result = subprocess.run(ssh_cmd, capture_output=True, text=True, timeout=30)
                if result.returncode == 0:
                    self.raw_output = result.stdout
                    self.root.after(0, self.domain_ssh_success)
                else:
                    error_msg = result.stderr or "SSH command failed"
                    self.root.after(0, lambda: self.domain_ssh_error(error_msg))
            except subprocess.TimeoutExpired:
                self.root.after(0, lambda: self.domain_ssh_error("SSH connection timed out"))
            except Exception as e:
                self.root.after(0, lambda: self.domain_ssh_error(f"SSH error: {str(e)}"))
        
        threading.Thread(target=run_ssh, daemon=True).start()
    
    def domain_ssh_success(self):
        """Handle successful SSH fetch for domains."""
        self.domain_input_text.delete("1.0", tk.END)
        self.domain_input_text.insert("1.0", self.raw_output)
        self.status_label.config(text="✓ Domain data fetched successfully! Auto-parsing...", fg="green")
        # Auto-parse the data
        self.parse_domain_data()
    
    def domain_ssh_error(self, error_msg):
        """Handle SSH error for domains."""
        self.status_label.config(text=f"✗ SSH Error: {error_msg}", fg="red")
        messagebox.showerror("SSH Error", f"Failed to fetch domain data:\n{error_msg}")
    
    def parse_domain_data(self):
        """Parse the domain input data."""
        input_data = self.domain_input_text.get("1.0", tk.END)
        
        if not input_data.strip():
            messagebox.showwarning("No Input", "Please fetch data or paste some domain information first!")
            return
        
        try:
            self.domain_data = parse_domains(input_data)
            if self.domain_data:
                self.status_label.config(
                    text=f"✓ Parsed {len(self.domain_data)} domains. Choose format below.", 
                    fg="green"
                )
                self.domain_output_text.delete("1.0", tk.END)
                self.domain_output_text.insert("1.0", f"Ready to format {len(self.domain_data)} domains.\n\nClick a format button to see the output.")
            else:
                self.status_label.config(text="No valid domain data found.", fg="red")
                self.domain_output_text.delete("1.0", tk.END)
                self.domain_output_text.insert("1.0", "No valid domain data found in the input.")
        except Exception as e:
            messagebox.showerror("Error", f"An error occurred:\n{str(e)}")
            self.status_label.config(text="✗ Error processing domain input", fg="red")
    
    def format_domain_simple(self):
        """Format domains as simple list."""
        if not self.domain_data:
            messagebox.showwarning("No Data", "Please parse some data first!")
            return
        
        try:
            formatted_output = format_domain_simple(self.domain_data)
            self.domain_output_text.delete("1.0", tk.END)
            self.domain_output_text.insert("1.0", formatted_output)
            self.status_label.config(text="✓ Formatted as simple domain list!", fg="green")
        except Exception as e:
            messagebox.showerror("Error", f"An error occurred:\n{str(e)}")
            self.status_label.config(text="✗ Error formatting domain simple list", fg="red")
    
    def format_domain_table(self):
        """Format domains as detailed table."""
        if not self.domain_data:
            messagebox.showwarning("No Data", "Please parse some data first!")
            return
        
        try:
            formatted_output = format_domain_table(self.domain_data)
            self.domain_output_text.delete("1.0", tk.END)
            self.domain_output_text.insert("1.0", formatted_output)
            self.status_label.config(text="✓ Formatted as detailed domain table!", fg="green")
        except Exception as e:
            messagebox.showerror("Error", f"An error occurred:\n{str(e)}")
            self.status_label.config(text="✗ Error formatting domain table", fg="red")
    
    def format_domain_email(self):
        """Format domains for email."""
        if not self.domain_data:
            messagebox.showwarning("No Data", "Please parse some data first!")
            return
        
        try:
            formatted_output = format_domain_email(self.domain_data)
            self.domain_output_text.delete("1.0", tk.END)
            self.domain_output_text.insert("1.0", formatted_output)
            self.status_label.config(text="✓ Formatted domains for email!", fg="green")
        except Exception as e:
            messagebox.showerror("Error", f"An error occurred:\n{str(e)}")
            self.status_label.config(text="✗ Error formatting domains for email", fg="red")
    
    def clear_domain_all(self):
        """Clear all domain data."""
        self.domain_input_text.delete("1.0", tk.END)
        self.domain_output_text.delete("1.0", tk.END)
        self.domain_data = []
        self.status_label.config(text="Domain data cleared.", fg="black")
    
    def copy_domain_output(self):
        """Copy domain output to clipboard."""
        output_data = self.domain_output_text.get("1.0", tk.END).strip()
        
        if not output_data:
            messagebox.showwarning("No Output", "Nothing to copy! Format some data first.")
            return
        
        self.root.clipboard_clear()
        self.root.clipboard_append(output_data)
        self.status_label.config(text="✓ Domain output copied to clipboard!", fg="blue")
        messagebox.showinfo("Copied", "Domain output has been copied to clipboard!")
    
    def save_domain_to_file(self):
        """Save formatted domain output to a .txt file."""
        output_data = self.domain_output_text.get("1.0", tk.END).strip()
        
        if not output_data:
            messagebox.showwarning("No Output", "Nothing to save! Format some data first.")
            return
        
        # Generate default filename with timestamp
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        default_filename = f"domain_report_{timestamp}.txt"
        
        # Ask user for file location
        filename = filedialog.asksaveasfilename(
            defaultextension=".txt",
            filetypes=[("Text files", "*.txt"), ("All files", "*.*")],
            initialfile=default_filename,
            title="Save Domain Report"
        )
        
        if filename:
            try:
                with open(filename, 'w', encoding='utf-8') as f:
                    f.write(output_data)
                self.status_label.config(text=f"✓ Domain report saved to {filename}!", fg="green")
                messagebox.showinfo("Saved", f"Domain report has been saved to:\n{filename}")
            except Exception as e:
                messagebox.showerror("Error", f"Failed to save file:\n{str(e)}")
                self.status_label.config(text="✗ Error saving file", fg="red")
    
    # Alias methods
    def fetch_aliases(self):
        """Fetch alias data from SSH server."""
        server = self.stored_server
        username = self.stored_username
        domain = self.alias_domain_var.get().strip()
        
        if not server or not self.stored_password:
            messagebox.showwarning("Missing Credentials", "Please set up SSH credentials first using 'Manage Credentials'!")
            return
        
        if not domain:
            messagebox.showwarning("Missing Info", "Please enter domain!")
            return
        
        # Build command
        cmd_parts = ["/usr/local/adm/bin/manage-aliases", "-l", domain]
        if self.alias_verbose_var.get() or self.alias_comments_var.get():
            cmd_parts.append("-v")
        
        # Build SSH command with sshpass for password authentication
        ssh_cmd = [get_sshpass_path(), "-p", self.stored_password, "ssh", "-o", "StrictHostKeyChecking=no"]
        if username:
            ssh_cmd.extend(["-l", username])
        ssh_cmd.append(server)
        ssh_cmd.extend(cmd_parts)
        
        self.status_label.config(text="Connecting to server...", fg="blue")
        
        # Run SSH command in thread
        def run_ssh():
            try:
                result = subprocess.run(ssh_cmd, capture_output=True, text=True, timeout=30)
                if result.returncode == 0:
                    self.raw_output = result.stdout
                    self.root.after(0, self.alias_ssh_success)
                else:
                    error_msg = result.stderr or "SSH command failed"
                    self.root.after(0, lambda: self.alias_ssh_error(error_msg))
            except subprocess.TimeoutExpired:
                self.root.after(0, lambda: self.alias_ssh_error("SSH connection timed out"))
            except Exception as e:
                self.root.after(0, lambda: self.alias_ssh_error(f"SSH error: {str(e)}"))
        
        threading.Thread(target=run_ssh, daemon=True).start()
    
    def alias_ssh_success(self):
        """Handle successful SSH fetch for aliases."""
        self.alias_input_text.delete("1.0", tk.END)
        self.alias_input_text.insert("1.0", self.raw_output)
        self.status_label.config(text="✓ Alias data fetched successfully! Auto-parsing...", fg="green")
        # Auto-parse the data
        self.parse_alias_data()
    
    def alias_ssh_error(self, error_msg):
        """Handle SSH error for aliases."""
        self.status_label.config(text=f"✗ SSH Error: {error_msg}", fg="red")
        messagebox.showerror("SSH Error", f"Failed to fetch alias data:\n{error_msg}")
    
    def parse_alias_data(self):
        """Parse the alias input data."""
        input_data = self.alias_input_text.get("1.0", tk.END)
        
        if not input_data.strip():
            messagebox.showwarning("No Input", "Please fetch data or paste some alias information first!")
            return
        
        try:
            self.alias_data = parse_emails(input_data)
            if self.alias_data:
                self.status_label.config(
                    text=f"✓ Parsed {len(self.alias_data)} valid aliases. Choose format below.", 
                    fg="green"
                )
                self.alias_output_text.delete("1.0", tk.END)
                self.alias_output_text.insert("1.0", f"Ready to format {len(self.alias_data)} email aliases.\n\nClick a format button to see the output.")
            else:
                self.status_label.config(text="No valid aliases found.", fg="red")
                self.alias_output_text.delete("1.0", tk.END)
                self.alias_output_text.insert("1.0", "No valid aliases found in the input.")
        except Exception as e:
            messagebox.showerror("Error", f"An error occurred:\n{str(e)}")
            self.status_label.config(text="✗ Error processing alias input", fg="red")
    
    def format_alias_plain_text(self):
        """Format aliases as plain text."""
        if not self.alias_data:
            messagebox.showwarning("No Data", "Please parse some data first!")
            return
        
        try:
            formatted_output = format_plain_text_output(self.alias_data)
            self.alias_output_text.delete("1.0", tk.END)
            self.alias_output_text.insert("1.0", formatted_output)
            self.status_label.config(text="✓ Formatted as plain text!", fg="green")
        except Exception as e:
            messagebox.showerror("Error", f"An error occurred:\n{str(e)}")
            self.status_label.config(text="✗ Error formatting alias plain text", fg="red")
    
    def format_alias_email(self):
        """Format aliases for email."""
        if not self.alias_data:
            messagebox.showwarning("No Data", "Please parse some data first!")
            return
        
        try:
            formatted_output = format_email_friendly_output(self.alias_data)
            self.alias_output_text.delete("1.0", tk.END)
            self.alias_output_text.insert("1.0", formatted_output)
            self.status_label.config(text="✓ Formatted aliases for email!", fg="green")
        except Exception as e:
            messagebox.showerror("Error", f"An error occurred:\n{str(e)}")
            self.status_label.config(text="✗ Error formatting aliases for email", fg="red")
    
    def clear_alias_all(self):
        """Clear all alias data."""
        self.alias_input_text.delete("1.0", tk.END)
        self.alias_output_text.delete("1.0", tk.END)
        self.alias_data = []
        self.status_label.config(text="Alias data cleared.", fg="black")
    
    def copy_alias_output(self):
        """Copy alias output to clipboard."""
        output_data = self.alias_output_text.get("1.0", tk.END).strip()
        
        if not output_data:
            messagebox.showwarning("No Output", "Nothing to copy! Format some data first.")
            return
        
        self.root.clipboard_clear()
        self.root.clipboard_append(output_data)
        self.status_label.config(text="✓ Alias output copied to clipboard!", fg="blue")
        messagebox.showinfo("Copied", "Alias output has been copied to clipboard!")
    
    def save_alias_to_file(self):
        """Save formatted alias output to a .txt file."""
        output_data = self.alias_output_text.get("1.0", tk.END).strip()
        
        if not output_data:
            messagebox.showwarning("No Output", "Nothing to save! Format some data first.")
            return
        
        # Generate default filename with timestamp
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        default_filename = f"alias_report_{timestamp}.txt"
        
        # Ask user for file location
        filename = filedialog.asksaveasfilename(
            defaultextension=".txt",
            filetypes=[("Text files", "*.txt"), ("All files", "*.*")],
            initialfile=default_filename,
            title="Save Alias Report"
        )
        
        if filename:
            try:
                with open(filename, 'w', encoding='utf-8') as f:
                    f.write(output_data)
                self.status_label.config(text=f"✓ Alias report saved to {filename}!", fg="green")
                messagebox.showinfo("Saved", f"Alias report has been saved to:\n{filename}")
            except Exception as e:
                messagebox.showerror("Error", f"Failed to save file:\n{str(e)}")
                self.status_label.config(text="✗ Error saving file", fg="red")
    
    # LastPOP methods
    def fetch_lastpop(self):
        """Fetch lastpop data from SSH server."""
        server = self.stored_server
        username = self.stored_username
        users = self.lastpop_user_var.get().strip()
        
        if not server or not self.stored_password:
            messagebox.showwarning("Missing Credentials", "Please set up SSH credentials first using 'Manage Credentials'!")
            return
        
        if not users:
            messagebox.showwarning("Missing Info", "Please enter username(s)!")
            return
        
        # Build command
        cmd_parts = ["lastpop"]
        if self.lastpop_all_var.get():
            cmd_parts.append("-a")
        if self.lastpop_date_sort_var.get():
            cmd_parts.append("-d")
        if self.lastpop_tab_delimited_var.get():
            cmd_parts.append("-t")
        pref_domain = self.lastpop_pref_var.get().strip()
        if pref_domain:
            cmd_parts.extend(["-p", pref_domain])
        
        # Add username(s) - can be multiple space-separated
        user_list = users.split()
        cmd_parts.extend(user_list)
        
        # Build SSH command with sshpass for password authentication
        ssh_cmd = [get_sshpass_path(), "-p", self.stored_password, "ssh", "-o", "StrictHostKeyChecking=no"]
        if username:
            ssh_cmd.extend(["-l", username])
        ssh_cmd.append(server)
        ssh_cmd.extend(cmd_parts)
        
        self.status_label.config(text="Connecting to server...", fg="blue")
        
        # Run SSH command in thread
        def run_ssh():
            try:
                result = subprocess.run(ssh_cmd, capture_output=True, text=True, timeout=30)
                if result.returncode == 0:
                    self.raw_output = result.stdout
                    self.root.after(0, self.lastpop_ssh_success)
                else:
                    error_msg = result.stderr or "SSH command failed"
                    self.root.after(0, lambda: self.lastpop_ssh_error(error_msg))
            except subprocess.TimeoutExpired:
                self.root.after(0, lambda: self.lastpop_ssh_error("SSH connection timed out"))
            except Exception as e:
                self.root.after(0, lambda: self.lastpop_ssh_error(f"SSH error: {str(e)}"))
        
        threading.Thread(target=run_ssh, daemon=True).start()
    
    def lastpop_ssh_success(self):
        """Handle successful SSH fetch for lastpop."""
        self.lastpop_input_text.delete("1.0", tk.END)
        self.lastpop_input_text.insert("1.0", self.raw_output)
        self.status_label.config(text="✓ LastPOP data fetched successfully! Auto-parsing...", fg="green")
        # Auto-parse the data
        self.parse_lastpop_data()
    
    def lastpop_ssh_error(self, error_msg):
        """Handle SSH error for lastpop."""
        self.status_label.config(text=f"✗ SSH Error: {error_msg}", fg="red")
        messagebox.showerror("SSH Error", f"Failed to fetch lastpop data:\n{error_msg}")
    
    def parse_lastpop_data(self):
        """Parse the lastpop input data."""
        input_data = self.lastpop_input_text.get("1.0", tk.END)
        
        if not input_data.strip():
            messagebox.showwarning("No Input", "Please fetch data or paste some lastpop information first!")
            return
        
        try:
            self.lastpop_data = parse_lastpop(input_data)
            if self.lastpop_data:
                self.status_label.config(
                    text=f"✓ Parsed {len(self.lastpop_data)} lastpop entries. Choose format below.", 
                    fg="green"
                )
                self.lastpop_output_text.delete("1.0", tk.END)
                self.lastpop_output_text.insert("1.0", f"Ready to format {len(self.lastpop_data)} lastpop entries.\n\nClick a format button to see the output.")
            else:
                self.status_label.config(text="No valid lastpop data found.", fg="red")
                self.lastpop_output_text.delete("1.0", tk.END)
                self.lastpop_output_text.insert("1.0", "No valid lastpop data found in the input.")
        except Exception as e:
            messagebox.showerror("Error", f"An error occurred:\n{str(e)}")
            self.status_label.config(text="✗ Error processing lastpop input", fg="red")
    
    def format_lastpop_simple(self):
        """Format lastpop as simple list."""
        if not self.lastpop_data:
            messagebox.showwarning("No Data", "Please parse some data first!")
            return
        
        try:
            formatted_output = format_lastpop_simple(self.lastpop_data)
            self.lastpop_output_text.delete("1.0", tk.END)
            self.lastpop_output_text.insert("1.0", formatted_output)
            self.status_label.config(text="✓ Formatted as simple lastpop list!", fg="green")
        except Exception as e:
            messagebox.showerror("Error", f"An error occurred:\n{str(e)}")
            self.status_label.config(text="✗ Error formatting lastpop simple list", fg="red")
    
    def format_lastpop_table(self):
        """Format lastpop as detailed table."""
        if not self.lastpop_data:
            messagebox.showwarning("No Data", "Please parse some data first!")
            return
        
        try:
            formatted_output = format_lastpop_table(self.lastpop_data)
            self.lastpop_output_text.delete("1.0", tk.END)
            self.lastpop_output_text.insert("1.0", formatted_output)
            self.status_label.config(text="✓ Formatted as detailed lastpop table!", fg="green")
        except Exception as e:
            messagebox.showerror("Error", f"An error occurred:\n{str(e)}")
            self.status_label.config(text="✗ Error formatting lastpop table", fg="red")
    
    def format_lastpop_email(self):
        """Format lastpop for email."""
        if not self.lastpop_data:
            messagebox.showwarning("No Data", "Please parse some data first!")
            return
        
        try:
            formatted_output = format_lastpop_email(self.lastpop_data)
            self.lastpop_output_text.delete("1.0", tk.END)
            self.lastpop_output_text.insert("1.0", formatted_output)
            self.status_label.config(text="✓ Formatted lastpop for email!", fg="green")
        except Exception as e:
            messagebox.showerror("Error", f"An error occurred:\n{str(e)}")
            self.status_label.config(text="✗ Error formatting lastpop for email", fg="red")
    
    def clear_lastpop_all(self):
        """Clear all lastpop data."""
        self.lastpop_input_text.delete("1.0", tk.END)
        self.lastpop_output_text.delete("1.0", tk.END)
        self.lastpop_data = []
        self.status_label.config(text="LastPOP data cleared.", fg="black")
    
    def copy_lastpop_output(self):
        """Copy lastpop output to clipboard."""
        output_data = self.lastpop_output_text.get("1.0", tk.END).strip()
        
        if not output_data:
            messagebox.showwarning("No Output", "Nothing to copy! Format some data first.")
            return
        
        self.root.clipboard_clear()
        self.root.clipboard_append(output_data)
        self.status_label.config(text="✓ LastPOP output copied to clipboard!", fg="blue")
        messagebox.showinfo("Copied", "LastPOP output has been copied to clipboard!")
    
    def save_lastpop_to_file(self):
        """Save formatted lastpop output to a .txt file."""
        output_data = self.lastpop_output_text.get("1.0", tk.END).strip()
        
        if not output_data:
            messagebox.showwarning("No Output", "Nothing to save! Format some data first.")
            return
        
        # Generate default filename with timestamp
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        default_filename = f"lastpop_report_{timestamp}.txt"
        
        # Ask user for file location
        filename = filedialog.asksaveasfilename(
            defaultextension=".txt",
            filetypes=[("Text files", "*.txt"), ("All files", "*.*")],
            initialfile=default_filename,
            title="Save LastPOP Report"
        )
        
        if filename:
            try:
                with open(filename, 'w', encoding='utf-8') as f:
                    f.write(output_data)
                self.status_label.config(text=f"✓ LastPOP report saved to {filename}!", fg="green")
                messagebox.showinfo("Saved", f"LastPOP report has been saved to:\n{filename}")
            except Exception as e:
                messagebox.showerror("Error", f"Failed to save file:\n{str(e)}")
                self.status_label.config(text="✗ Error saving file", fg="red")


def main():
    """Main entry point for the unified GUI application."""
    root = tk.Tk()
    app = UnifiedFormatterApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
