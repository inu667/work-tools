"""Combined Call Widget v3.0 - Main widget implementation"""
import threading
import tkinter as tk
from tkinter import messagebox, Text, WORD
import re
import time
import imaplib
from typing import List, Optional, Set, Tuple, Dict, Any

import configparser
import os
from tkinter import simpledialog

from logger_config import get_logger
from config import (
    REFRESH_SECONDS, DEFAULT_URL, SSH_HOSTNAME,
    IMAP_HOST, IMAP_PORT, IMAP_DOMAIN,
    MAX_AUTH_FAILURES, MAX_CONNECTION_FAILURES, MAX_MONITOR_FAILURES,
    RECONNECT_DELAY, PAUSE_DELAY, INCOMING_CALL_RETENTION,
    XMODUSER_TIMEOUT, SSH_TIMEOUT, HTTP_TIMEOUT,
    WINDOW_WIDTH, WINDOW_HEIGHT
)
from utils import normalize_phone, extract_phone_from_text, validate_phone_number, clean_extension
from credentials import (
    get_stored_credentials, save_credentials, clear_credentials,
    get_ssh_credentials, save_ssh_credentials, clear_ssh_credentials
)
from scraper import AsteriskScraper
from ssh_lookup import SSHLookup

CONFIG_FILE = "config.ini"
logger = get_logger(__name__)

CIRCUIT_OFFICES = [
    "ABQ Academy",
    "ABQ Coralles",
    "ABQ East",
    "ABQ Main",
    "ABQ North",
    "ABQ Northeast",
    "ABQ Rio Rancho",
    "ABQ San Mateo",
    "ABQ Southwest",
    "ABQ Tijeras",
    "ABQ West",
    "Angel Fire Main",
    "Aztec/Bloomfield",
    "Belen Main",
    "Bernalillo Main",
    "Deming",
    "Durango Main",
    "Farmington Main",
    "Gallup Main",
    "Grants Main",
    "Las Cruces Main",
    "Las Vegas",
    "Los Alamos",
    "Los Lunas Main",
    "Los Lunas North",
    "Moriarty",
    "None Selected",
    "Raton Main",
    "Roswell Main",
    "SF Main",
    "SF Southwest",
    "Silver City",
    "Socorro",
    "Taos Main",
    "Tijeras",
    "Tucson East",
    "Unknown",
    "White Rock",
]


def test_imap_login(username: str, password: str) -> bool:
    """Test IMAP login using Python's imaplib"""
    imap = None
    try:
        imap = imaplib.IMAP4_SSL(IMAP_HOST, IMAP_PORT)
        imap.login(f"{username}{IMAP_DOMAIN}", password)
        return True
    except (imaplib.IMAP4.error, OSError, TimeoutError) as e:
        logger.debug(f"IMAP login failed for {username}: {e}")
        return False
    finally:
        if imap is not None:
            try:
                imap.logout()
            except Exception:
                try:
                    imap.shutdown()
                except Exception:
                    pass


class _LinePanel:
    """Reusable labels instead of a Listbox — Tk listbox insert/delete leaks memory."""

    def __init__(self, parent, on_double=None, font=("Arial", 8)):
        self.frame = tk.Frame(parent)
        self._on_double = on_double
        self._font = font
        self._labels: List[tk.Label] = []
        self.phones: List[Optional[str]] = []

    def pack(self, **kwargs) -> None:
        self.frame.pack(**kwargs)

    def set_lines(self, lines: List[str], phones: Optional[List[Optional[str]]] = None) -> None:
        if phones is None:
            phones = [None] * len(lines)
        while len(self._labels) < len(lines):
            lbl = tk.Label(self.frame, font=self._font, anchor="w", justify="left")
            lbl.bind("<Double-Button-1>", self._click)
            self._labels.append(lbl)
        for i, line in enumerate(lines):
            self._labels[i].config(text=line)
            try:
                mapped = self._labels[i].winfo_ismapped()
            except tk.TclError:
                mapped = False
            if not mapped:
                self._labels[i].pack(fill=tk.X)
        for i in range(len(lines), len(self._labels)):
            try:
                if self._labels[i].winfo_ismapped():
                    self._labels[i].pack_forget()
            except tk.TclError:
                pass
        self.phones = list(phones)
        while len(self.phones) < len(lines):
            self.phones.append(None)

    def _click(self, event) -> None:
        if not self._on_double:
            return
        try:
            idx = self._labels.index(event.widget)
        except ValueError:
            return
        phone = self.phones[idx] if idx < len(self.phones) else None
        self._on_double(phone, event.widget.cget("text"))


class CombinedCallWidget:
    def __init__(self):
        self.root = tk.Tk()
        # Borderless, always-on-top small window
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)

        # Expanded window to accommodate incoming calls
        self.root.geometry(f"{WINDOW_WIDTH}x{WINDOW_HEIGHT}")

        self.url = DEFAULT_URL
        self.scraper = AsteriskScraper(self.url)
        self.ssh_lookup = SSHLookup()

        # Main frame
        main_frame = tk.Frame(self.root)
        main_frame.pack(fill=tk.BOTH, expand=True, padx=3, pady=3)

        # Active calls section
        active_label = tk.Label(main_frame, text="Active Calls:", font=("Arial", 9, "bold"))
        active_label.pack(anchor="w")

        self.active_panel = _LinePanel(main_frame, on_double=self._on_active_line_double_click)
        self.active_panel.pack(fill=tk.BOTH, expand=True, pady=(0, 5))

        # Incoming calls section
        incoming_label = tk.Label(main_frame, text="Incoming Calls:", font=("Arial", 9, "bold"))
        incoming_label.pack(anchor="w")

        self.incoming_panel = _LinePanel(main_frame, on_double=self._on_incoming_line_double_click)
        self.incoming_panel.pack(fill=tk.BOTH, expand=True)

        # Right-click menu
        self.menu = tk.Menu(self.root, tearoff=0)
        self.menu.add_command(label="Settings", command=self.open_settings)
        self.menu.add_command(label="Outage Offices", command=self.open_outage_offices)
        self.menu.add_command(label="Change SSH Credentials", command=self.change_ssh_credentials)
        self.menu.add_command(label="Credential Status", command=self.show_credential_status)
        self.menu.add_command(label="Extension Cache Info", command=self.show_cache_info)
        self.menu.add_command(label="Clear Extension Cache", command=self.clear_extension_cache)
        self.menu.add_command(label="Sign out", command=self.sign_out)
        self.menu.add_separator()
        self.menu.add_command(label="Quit", command=self.root.quit)

        self.root.bind("<Button-3>", self._show_menu)

        # Drag-to-move bindings
        self._drag_start: Optional[tuple[int, int]] = None
        self.root.bind("<Button-1>", self._start_move)
        self.root.bind("<B1-Motion>", self._on_move)

        self.username: Optional[str] = None
        self.password: Optional[str] = None
        self.ssh_username: Optional[str] = None
        self.ssh_password: Optional[str] = None
        self._stop = False
        self._previous_calls: Set[Tuple[str, str, str]] = set()
        self._refresh_running = False
        self._active_call_start_times: Dict[Tuple[str, str, str], float] = {}
        self._active_rows_snapshot: List[Tuple[Tuple[str, str, str], str]] = []
        self._active_timer_after_id: Optional[Any] = None
        
        # Incoming call tracking
        self._incoming_calls: Dict[str, Dict] = {}  # phone_number -> {time, name, customer_info}
        self._incoming_call_monitor_running = False
        self._incoming_prune_after_id: Optional[Any] = None
        self._clook_windows: Dict[str, tk.Toplevel] = {}  # Track CLOOK detail windows

        # Password validation cache
        self._password_status_cache: Dict[str, str] = {}  # phone -> ✓/✗/? status
        self._password_check_in_progress: Set[str] = set()  # phone numbers being checked
        self._active_calls_map: Dict[int, str] = {}  # row index -> phone number
        self._customer_lognames: Dict[str, str] = {}  # phone -> logname
        self._outage_offices: Dict[str, bool] = {office: False for office in CIRCUIT_OFFICES}  # office -> outage enabled
        
        # My extension number (for detecting when I answer)
        self.my_extension: Optional[str] = self._load_or_prompt_extension()

        # Kick off auth load and first refresh
        self._ensure_credentials_then_start()

    def _start_move(self, event):
        self._drag_start = (event.x_root, event.y_root)
        self._win_start = tuple(int(v) for v in self.root.geometry().split("+")[1:3])

    def _on_move(self, event):
        if not self._drag_start:
            return
        dx = event.x_root - self._drag_start[0]
        dy = event.y_root - self._drag_start[1]
        x = self._win_start[0] + dx
        y = self._win_start[1] + dy
        self.root.geometry(f"+{x}+{y}")

    def _show_menu(self, event):
        self.menu.tk_popup(event.x_root, event.y_root)

    @staticmethod
    def _format_call_duration(seconds: float) -> str:
        secs = max(0, int(seconds))
        hours, remainder = divmod(secs, 3600)
        minutes, s = divmod(remainder, 60)
        if hours > 0:
            return f"{hours}:{minutes:02d}:{s:02d}"
        return f"{minutes}:{s:02d}"

    def _cancel_active_call_timer(self) -> None:
        """Stop per-second redraw of active call durations."""
        if self._active_timer_after_id is not None:
            try:
                self.root.after_cancel(self._active_timer_after_id)
            except (ValueError, tk.TclError):
                pass
            self._active_timer_after_id = None

    def _schedule_active_call_timer_tick(self) -> None:
        if self._stop or not self._active_rows_snapshot:
            self._cancel_active_call_timer()
            return
        self._cancel_active_call_timer()
        self._active_timer_after_id = self.root.after(1000, self._tick_active_call_timers)

    def _tick_active_call_timers(self) -> None:
        self._active_timer_after_id = None
        if self._stop or not self._active_rows_snapshot:
            return
        now_ts = time.time()
        phone_map_updates: Dict[int, str] = {}
        lines: List[str] = []
        phones: List[Optional[str]] = []
        try:
            for idx, ((staff_name, extension, phone_number), base_line) in enumerate(self._active_rows_snapshot):
                call_key = (staff_name, extension, phone_number)
                started = self._active_call_start_times.get(call_key)
                elapsed = max(0.0, now_ts - started) if started is not None else 0.0
                dur = self._format_call_duration(elapsed)
                lines.append(f"{base_line} [{dur}]")
                phones.append(phone_number)
                phone_map_updates[idx] = phone_number
            self.active_panel.set_lines(lines, phones)
            self._active_calls_map = phone_map_updates
        except tk.TclError:
            pass
        finally:
            if not self._stop and self._active_rows_snapshot:
                self._active_timer_after_id = self.root.after(1000, self._tick_active_call_timers)
    
    def _load_or_prompt_extension(self) -> Optional[str]:
        """Load extension from config or prompt user for it."""
        config = configparser.ConfigParser()
        if os.path.exists(CONFIG_FILE):
            config.read(CONFIG_FILE)
            extension = config.get('UserSettings', 'extension', fallback=None)
            if extension:
                logger.info(f"Using extension number: {extension}")
                logger.debug(f"  Will match: {extension}, 2{extension}, or 5{extension}")
                return extension
        
        # Show info message first
        messagebox.showinfo("Extension Setup",
                          "Enter your BASE extension number (3 digits)\n\n"
                          "Example: If your extension is 2128 or 5128,\n"
                          "enter just: 128\n\n"
                          "The widget will automatically match:\n"
                          "  • 128 (base)\n"
                          "  • 2128 (internal)\n"
                          "  • 5128 (softphone)")
        
        # Prompt user for extension
        extension = simpledialog.askstring("Extension Number", 
                                         "Enter your 3-digit extension (e.g., 128):",
                                         parent=self.root)
        if extension:
            # Clean extension (remove any prefix) using utils
            clean_ext = clean_extension(extension)
            
            # Save to config
            if not config.has_section('UserSettings'):
                config.add_section('UserSettings')
            config['UserSettings']['extension'] = clean_ext
            with open(CONFIG_FILE, 'w') as configfile:
                config.write(configfile)
            logger.info(f"Extension number {clean_ext} saved to config")
            logger.debug(f"  Will match: {clean_ext}, 2{clean_ext}, or 5{clean_ext}")
            return clean_ext
        else:
            logger.warning("No extension number provided")
        
        return extension

    def open_settings(self):
        win = tk.Toplevel(self.root)
        win.overrideredirect(False)
        win.title("Settings")
        win.resizable(False, False)
        win.geometry("360x140")

        url_label = tk.Label(win, text="Status URL:")
        url_label.pack(anchor="w", padx=10, pady=(10, 2))

        url_var = tk.StringVar(value=self.url)
        url_entry = tk.Entry(win, textvariable=url_var, width=44)
        url_entry.pack(padx=10)

        def save():
            self.url = url_var.get().strip() or self.url
            self.scraper = AsteriskScraper(self.url)
            win.destroy()
            self._schedule_refresh(0)

        btn = tk.Button(win, text="Save", command=save)
        btn.pack(pady=10)

    def open_outage_offices(self):
        """Open editor for outage office list (not persisted across restarts)."""
        win = tk.Toplevel(self.root)
        win.overrideredirect(False)
        win.title("Outage Offices")
        win.resizable(False, False)
        win.geometry("460x620")

        header = tk.Label(
            win,
            text="Add offices and check those with current outages.\nExact CO match is required.",
            justify=tk.LEFT
        )
        header.pack(anchor="w", padx=10, pady=(10, 6))

        input_frame = tk.Frame(win)
        input_frame.pack(fill=tk.X, padx=10)

        office_var = tk.StringVar()
        office_entry = tk.Entry(input_frame, textvariable=office_var)
        office_entry.pack(side=tk.LEFT, fill=tk.X, expand=True)

        list_container = tk.Frame(win)
        list_container.pack(fill=tk.BOTH, expand=True, padx=10, pady=(8, 6))

        rows_canvas = tk.Canvas(list_container, highlightthickness=0)
        rows_scrollbar = tk.Scrollbar(list_container, orient="vertical", command=rows_canvas.yview)
        rows_frame = tk.Frame(rows_canvas)

        rows_frame.bind(
            "<Configure>",
            lambda _e: rows_canvas.configure(scrollregion=rows_canvas.bbox("all"))
        )

        rows_window = rows_canvas.create_window((0, 0), window=rows_frame, anchor="nw")

        def _sync_canvas_width(event):
            rows_canvas.itemconfigure(rows_window, width=event.width)

        rows_canvas.bind("<Configure>", _sync_canvas_width)
        rows_canvas.configure(yscrollcommand=rows_scrollbar.set)

        rows_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        rows_scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        def _render_rows():
            for child in rows_frame.winfo_children():
                child.destroy()

            if not self._outage_offices:
                tk.Label(rows_frame, text="No offices yet. Add one above.").pack(anchor="w")
                return

            for office_name in self._outage_offices.keys():
                row = tk.Frame(rows_frame)
                row.pack(fill=tk.X, pady=2)

                enabled_var = tk.BooleanVar(value=self._outage_offices[office_name])

                def _toggle(name=office_name, var=enabled_var):
                    self._outage_offices[name] = var.get()

                cb = tk.Checkbutton(row, text=office_name, variable=enabled_var, command=_toggle)
                cb.pack(side=tk.LEFT, fill=tk.X, expand=True, anchor="w")

                def _remove(name=office_name):
                    self._outage_offices.pop(name, None)
                    _render_rows()

                tk.Button(row, text="Remove", width=8, command=_remove).pack(side=tk.RIGHT, padx=(6, 0))

        def _add_office():
            office_name = office_var.get().strip()
            if not office_name:
                messagebox.showerror("Missing office", "Enter an office name first.")
                return
            if office_name in self._outage_offices:
                messagebox.showinfo("Already exists", f"'{office_name}' is already in the list.")
                return

            self._outage_offices[office_name] = False
            office_var.set("")
            _render_rows()

        tk.Button(input_frame, text="Add", width=8, command=_add_office).pack(side=tk.RIGHT, padx=(6, 0))
        tk.Button(win, text="Close", command=win.destroy).pack(pady=(4, 10))

        _render_rows()
        office_entry.focus_set()

    def change_ssh_credentials(self):
        """Prompt for SSH username and password, save to keyring."""
        win = tk.Toplevel(self.root)
        win.overrideredirect(False)
        win.title("SSH Credentials")
        win.resizable(False, False)
        win.geometry("320x180")

        lbl1 = tk.Label(win, text=f"SSH Username (for {SSH_HOSTNAME}):")
        lbl1.pack(anchor="w", padx=10, pady=(10, 2))
        
        user_var = tk.StringVar(value=self.ssh_username or "")
        ent1 = tk.Entry(win, textvariable=user_var, width=36)
        ent1.pack(padx=10)

        lbl2 = tk.Label(win, text="SSH Password:")
        lbl2.pack(anchor="w", padx=10, pady=(8, 2))
        
        pass_var = tk.StringVar()
        ent2 = tk.Entry(win, textvariable=pass_var, width=36, show="*")
        ent2.pack(padx=10)

        def submit():
            u = user_var.get().strip()
            p = pass_var.get()
            if not u or not p:
                messagebox.showerror("Missing info", "Please enter both username and password")
                return
            save_ssh_credentials(u, p)
            self.ssh_username = u
            self.ssh_password = p
            self.ssh_lookup.set_credentials(u, p)
            win.destroy()
            messagebox.showinfo("Success", "SSH credentials saved")
            # Start incoming call monitor if not already running
            if not self._incoming_call_monitor_running:
                self._start_incoming_call_monitor()

        btn = tk.Button(win, text="Save", command=submit)
        btn.pack(pady=10)

    def show_credential_status(self):
        """Show credential status from keyring."""
        win = tk.Toplevel(self.root)
        win.overrideredirect(False)
        win.title("Credential Status")
        win.resizable(False, False)
        win.geometry("450x300")
        
        status_text = "Credential Status\n" + "=" * 50 + "\n\n"
        
        # Check web credentials
        if self.username and self.password:
            status_text += "✓ Web Credentials (Active)\n"
            status_text += f"  Username: {self.username}\n"
            status_text += f"  Password: {'*' * len(self.password)}\n"
        else:
            web_stored = get_stored_credentials()
            if web_stored:
                status_text += "⚠ Web Credentials (Stored but not loaded)\n"
                status_text += f"  Username: {web_stored[0]}\n"
            else:
                status_text += "✗ No Web Credentials\n"
                status_text += "  Widget will prompt on startup\n"
        
        status_text += "\n"
        
        # Check SSH credentials
        if self.ssh_username and self.ssh_password:
            status_text += "✓ SSH Credentials (Active)\n"
            status_text += f"  Username: {self.ssh_username}\n"
            status_text += f"  Password: {'*' * len(self.ssh_password)}\n"
            status_text += f"  Host: {SSH_HOSTNAME}\n"
        else:
            ssh_stored = get_ssh_credentials()
            if ssh_stored:
                status_text += "⚠ SSH Credentials (Stored but not loaded)\n"
                status_text += f"  Username: {ssh_stored[0]}\n"
            else:
                status_text += "✗ No SSH Credentials\n"
                status_text += "  Needed for: customer lookup, incoming calls\n"
        
        status_text += "\n"
        
        # Check extension
        if self.my_extension:
            status_text += f"✓ Extension Number: {self.my_extension}\n"
            status_text += f"  Stored in: config.ini\n"
        else:
            status_text += "✗ No Extension Number\n"
        
        status_text += "\n" + "=" * 50 + "\n"
        status_text += "Storage Locations:\n"
        status_text += "  • Passwords: System Keyring (encrypted)\n"
        status_text += "  • Extension: config.ini (plain text)\n"
        
        label = tk.Label(win, text=status_text, justify=tk.LEFT, font=("Courier", 9))
        label.pack(padx=10, pady=10)
        
        btn = tk.Button(win, text="Close", command=win.destroy)
        btn.pack(pady=10)
    
    def show_cache_info(self):
        """Show extension map cache information."""
        cache_info = self.scraper.get_extension_map_info()
        
        win = tk.Toplevel(self.root)
        win.overrideredirect(False)
        win.title("Extension Cache Info")
        win.resizable(False, False)
        win.geometry("400x200")
        
        info_text = f"""Extension Map Cache Information:

Entries: {cache_info['count']}
Age: {cache_info['age_days']:.1f} days ({cache_info['age_seconds']:.0f} seconds)
TTL Remaining: {cache_info['ttl_remaining_days']:.1f} days ({cache_info['ttl_remaining']:.0f} seconds)
Valid: {'Yes' if cache_info['is_valid'] else 'No'}
Last Fetch Failed: {'Yes' if cache_info['last_fetch_failed'] else 'No'}

Cache refreshes every 2 weeks (14 days)
Cache file: extension_map_cache.json"""
        
        label = tk.Label(win, text=info_text, justify=tk.LEFT, font=("Courier", 9))
        label.pack(padx=10, pady=10)
        
        btn = tk.Button(win, text="Close", command=win.destroy)
        btn.pack(pady=10)

    def clear_extension_cache(self):
        """Clear the extension map cache."""
        if messagebox.askyesno("Clear Cache", "Clear extension map cache?\n\nThis will force a fresh fetch on the next refresh."):
            self.scraper.clear_extension_cache()
            messagebox.showinfo("Cache Cleared", "Extension map cache has been cleared.")

    def sign_out(self):
        if messagebox.askyesno("Sign out", "Clear stored credentials?"):
            clear_credentials()
            clear_ssh_credentials()
            self.username = None
            self.password = None
            self.ssh_username = None
            self.ssh_password = None
            self.ssh_lookup.set_credentials("", "")
            self._cancel_active_call_timer()
            self._cancel_incoming_prune()
            self._active_rows_snapshot.clear()
            self._active_call_start_times.clear()
            self.active_panel.set_lines(["Signed out — right-click > Settings to sign in"])
            self.incoming_panel.set_lines([])
            self._ensure_credentials_then_start()

    def _ensure_credentials_then_start(self):
        def _load():
            # Load web credentials
            stored = get_stored_credentials()
            if stored:
                self.username, self.password = stored
            else:
                self.root.after(0, self._prompt_credentials)
                return
            
            # Load SSH credentials
            ssh_creds = get_ssh_credentials()
            if ssh_creds:
                self.ssh_username, self.ssh_password = ssh_creds
                self.ssh_lookup.set_credentials(self.ssh_username, self.ssh_password)
                # Start incoming call monitoring only if we have SSH credentials
                if not self._incoming_call_monitor_running:
                    self.root.after(0, self._start_incoming_call_monitor)
            else:
                # Prompt for SSH credentials on first run
                self.root.after(0, self._prompt_ssh_credentials_first_time)
            
            self._schedule_refresh(0)
        
        threading.Thread(target=_load, daemon=True).start()
    
    def _prompt_ssh_credentials_first_time(self):
        """Prompt for SSH credentials on first run."""
        if messagebox.askyesno("SSH Setup", "Would you like to set up SSH credentials for customer lookup and incoming call monitoring?\n\n(You can do this later via right-click menu)"):
            self.change_ssh_credentials()
            # After credentials are set, start the incoming call monitor
            if self.ssh_username and self.ssh_password and not self._incoming_call_monitor_running:
                self._start_incoming_call_monitor()

    def _prompt_credentials(self):
        win = tk.Toplevel(self.root)
        win.overrideredirect(False)
        win.title("Sign in")
        win.resizable(False, False)
        win.geometry("320x160")

        lbl1 = tk.Label(win, text="Username:")
        lbl1.pack(anchor="w", padx=10, pady=(10, 2))
        user_var = tk.StringVar()
        ent1 = tk.Entry(win, textvariable=user_var, width=36)
        ent1.pack(padx=10)

        lbl2 = tk.Label(win, text="Password:")
        lbl2.pack(anchor="w", padx=10, pady=(8, 2))
        pass_var = tk.StringVar()
        ent2 = tk.Entry(win, textvariable=pass_var, width=36, show="*")
        ent2.pack(padx=10)

        def submit():
            u = user_var.get().strip()
            p = pass_var.get()
            if not u or not p:
                messagebox.showerror("Missing info", "Please enter username and password")
                return
            save_credentials(u, p)
            self.username, self.password = u, p
            win.destroy()
            self._schedule_refresh(0)
            # Only start incoming call monitor if SSH credentials are available
            if not self._incoming_call_monitor_running and self.ssh_username and self.ssh_password:
                self._start_incoming_call_monitor()

        btn = tk.Button(win, text="Sign in", command=submit)
        btn.pack(pady=10)

    def _schedule_refresh(self, delay_ms: int):
        if self._stop:
            return
        self.root.after(delay_ms, self._refresh_async)

    def _refresh_async(self):
        """Refresh active calls from web scraper."""
        if not (self.username and self.password):
            self._schedule_refresh(REFRESH_SECONDS * 1000)
            return
        
        # Prevent concurrent refresh operations
        if self._refresh_running:
            self._schedule_refresh(REFRESH_SECONDS * 1000)
            return
        
        self._refresh_running = True

        def _work():
            if self._stop:
                self._refresh_running = False
                return
            
            try:
                staff_data, err = self.scraper.fetch_staff_on_calls(self.username, self.password)
                
                if self._stop:
                    self._refresh_running = False
                    return
                
                if err:
                    def _update():
                        if not self._stop:
                            self._cancel_active_call_timer()
                            self._active_rows_snapshot.clear()
                            self.active_panel.set_lines([f"Error: {err}"])
                            self._refresh_running = False
                            self._schedule_refresh(REFRESH_SECONDS * 1000)
                    self.root.after(0, _update)
                    return
                
                # Track current calls for cache management
                current_calls = set(staff_data)
                current_phones = {phone for _, _, phone in staff_data}

                # Per-call durations: stamp when row first appears, drop when ended
                now_wall = time.time()
                for call_tuple in current_calls:
                    if call_tuple not in self._active_call_start_times:
                        self._active_call_start_times[call_tuple] = now_wall
                ended_keys = [k for k in self._active_call_start_times if k not in current_calls]
                for k in ended_keys:
                    del self._active_call_start_times[k]
                
                # Update SSH lookup cache (clear entries for ended calls)
                if not self._stop:
                    live_phones = current_phones | set(self._incoming_calls.keys())
                    self.ssh_lookup.update_active_calls(live_phones)
                    # Clear password + logname caches for phones no longer live
                    ended_phones = (
                        (set(self._password_status_cache.keys()) | set(self._customer_lognames.keys()))
                        - live_phones
                    )
                    for phone in ended_phones:
                        self._password_status_cache.pop(phone, None)
                        self._customer_lognames.pop(phone, None)
                        self._password_check_in_progress.discard(phone)
                
                # Build display lines with customer lookup and password validation
                display_lines = []
                active_row_snapshots: List[Tuple[Tuple[str, str, str], str]] = []
                phone_map = {}  # Build new map for this refresh
                for idx, (staff_name, extension, phone_number) in enumerate(staff_data):
                    if self._stop:
                        return
                    
                    # Track phone number by index
                    phone_map[idx] = phone_number
                    
                    # Remove from incoming calls if it's now active
                    if phone_number in self._incoming_calls:
                        del self._incoming_calls[phone_number]
                        self.root.after(0, self._update_incoming_calls_display)
                    
                    # Try to lookup customer info via SSH
                    customer_info = None
                    lookup_available = True
                    logname = None
                    if self.ssh_username and self.ssh_password:
                        try:
                            customer_info, lookup_available = self.ssh_lookup.lookup_customer(phone_number)
                            if customer_info:
                                # customer_info is now (customer_name, uid, logname, circuit_office)
                                customer_name, uid, logname, circuit_office = customer_info
                                # Store logname for this phone
                                self._customer_lognames[phone_number] = logname
                        except Exception as e:
                            logger.warning(f"SSH lookup error: {e}")
                            lookup_available = False
                    
                    # Get cached password status (don't check synchronously - it blocks!)
                    pw_status = self._password_status_cache.get(phone_number, '')
                    
                    # Start async password check for new calls (if not already cached or in progress)
                    if not pw_status and customer_info and self.ssh_username and self.ssh_password:
                        if phone_number not in self._password_check_in_progress:
                            # Mark as in progress to prevent duplicate checks
                            self._password_check_in_progress.add(phone_number)
                            
                            # Kick off async password check in background
                            def _check_pw_async(pn=phone_number):
                                try:
                                    status = self._check_email_password(pn)
                                    if status:
                                        self._password_status_cache[pn] = status
                                    # Don't schedule immediate refresh - let normal cycle handle it
                                finally:
                                    # Remove from in-progress set
                                    self._password_check_in_progress.discard(pn)
                            threading.Thread(target=_check_pw_async, daemon=True).start()
                    
                    call_key = (staff_name, extension, phone_number)
                    if customer_info:
                        customer_name, uid, logname, circuit_office = customer_info
                        outage_note = ""
                        if circuit_office and self._outage_offices.get(circuit_office, False):
                            outage_note = f" Known outage in {circuit_office}"

                        if pw_status:
                            base_line = f"{staff_name} → {customer_name} (UID: {uid}) {pw_status}{outage_note}"
                        else:
                            base_line = f"{staff_name} → {customer_name} (UID: {uid}){outage_note}"
                    else:
                        # Fallback: show staff name and phone number
                        base_line = f"{staff_name} → {phone_number}"
                        if not lookup_available:
                            base_line = f"{base_line} [outage check unavailable]"
                    elapsed = max(0.0, time.time() - self._active_call_start_times[call_key])
                    suffix = self._format_call_duration(elapsed)
                    line = f"{base_line} [{suffix}]"
                    display_lines.append(line)
                    active_row_snapshots.append((call_key, base_line))
                
                # Check if any new calls are on my extension and run x-mod-user
                if self.my_extension:
                    for staff_name, extension, phone_number in staff_data:
                        # Check if this is my extension (handles 2XXX, 5XXX prefixes)
                        # If user's extension is "128", match "128", "2128", or "5128"
                        is_my_ext = (
                            extension == self.my_extension or
                            extension == f"2{self.my_extension}" or
                            extension == f"5{self.my_extension}"
                        )
                        
                        if is_my_ext:
                            # Check if this is a new call (wasn't in previous calls)
                            if (staff_name, extension, phone_number) not in self._previous_calls:
                                # Get the logname for this phone number
                                logname = self._customer_lognames.get(phone_number)
                                if logname:
                                    logger.info(f"My extension {self.my_extension} (matched {extension}) answered call from {phone_number}")
                                    self._run_xmod_user(logname, phone_number)
                
                # Update previous calls tracking
                self._previous_calls = current_calls
                
                def _update():
                    if not self._stop:
                        if display_lines:
                            phones = [phone_map.get(i) for i in range(len(display_lines))]
                            self.active_panel.set_lines(display_lines, phones)
                            self._active_calls_map = phone_map
                            self._active_rows_snapshot = active_row_snapshots
                            self._schedule_active_call_timer_tick()
                        else:
                            self._cancel_active_call_timer()
                            self._active_rows_snapshot.clear()
                            self.active_panel.set_lines(["— none —"])
                            self._active_calls_map = {}
                    self._refresh_running = False
                    if not self._stop:
                        self._schedule_refresh(REFRESH_SECONDS * 1000)
                
                if not self._stop:
                    self.root.after(0, _update)
                else:
                    self._refresh_running = False
            except Exception as e:
                logger.error(f"Refresh error: {e}")
                self._refresh_running = False
                if not self._stop:
                    self._schedule_refresh(REFRESH_SECONDS * 1000)
        
        threading.Thread(target=_work, daemon=True).start()

    def _start_incoming_call_monitor(self):
        """Start monitoring for incoming calls via SSH xmastercallwait."""
        if self._incoming_call_monitor_running:
            return
        
        logger.info("Starting incoming call monitor...")
        self._incoming_call_monitor_running = True
        
        def _monitor():
            import paramiko
            consecutive_failures = 0
            
            while not self._stop:
                if not (self.ssh_username and self.ssh_password):
                    time.sleep(1)
                    continue
                
                ssh_client = None
                try:
                    logger.debug(f"Connecting to {SSH_HOSTNAME} as {self.ssh_username}...")
                    
                    # Connect to SSH (needs persistent connection for xmastercallwait)
                    ssh_client = paramiko.SSHClient()
                    ssh_client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
                    ssh_client.connect(
                        SSH_HOSTNAME,
                        username=self.ssh_username,
                        password=self.ssh_password,
                        timeout=SSH_TIMEOUT,
                        look_for_keys=False,
                        allow_agent=False
                    )
                    
                    logger.info("Connected successfully, monitoring incoming calls...")
                    consecutive_failures = 0  # Reset on successful connection

                    stdin = stdout = stderr = None
                    stdin, stdout, stderr = ssh_client.exec_command("xmastercallwait")
                    try:
                        for line in stdout:
                            if self._stop:
                                break
                            line = line.strip()
                            if line:
                                self._process_incoming_call(line)
                    finally:
                        for stream in (stdin, stdout, stderr):
                            if stream is not None:
                                try:
                                    stream.close()
                                except Exception:
                                    pass

                except paramiko.AuthenticationException as e:
                    consecutive_failures += 1
                    logger.warning(f"SSH authentication failed - check SSH credentials (attempt {consecutive_failures})")
                    if consecutive_failures >= MAX_AUTH_FAILURES:
                        logger.error("Multiple authentication failures. Stopping incoming call monitor.")
                        logger.info("Please update SSH credentials via right-click menu.")
                        break
                    time.sleep(RECONNECT_DELAY)  # Wait longer for auth errors
                except OSError as e:
                    # Network/connection errors (unable to connect, etc.)
                    consecutive_failures += 1
                    if consecutive_failures == 1:
                        logger.info(f"Cannot connect to {SSH_HOSTNAME}: {e}")
                        logger.debug("This is normal if you're not connected to VPN/network.")
                    if consecutive_failures >= MAX_CONNECTION_FAILURES:
                        logger.warning(f"Cannot reach SSH server. Pausing monitor for {PAUSE_DELAY} seconds...")
                        time.sleep(PAUSE_DELAY)
                        consecutive_failures = 0
                    else:
                        time.sleep(RECONNECT_DELAY)  # Wait before reconnecting
                except Exception as e:
                    consecutive_failures += 1
                    logger.warning(f"Monitor error: {e}")
                    if consecutive_failures >= MAX_MONITOR_FAILURES:
                        logger.warning(f"Too many failures. Pausing monitor for {PAUSE_DELAY} seconds...")
                        time.sleep(PAUSE_DELAY)
                        consecutive_failures = 0
                    else:
                        time.sleep(5)  # Short delay for other errors
                finally:
                    if ssh_client is not None:
                        try:
                            ssh_client.close()
                        except Exception:
                            pass
            
            self._incoming_call_monitor_running = False
            logger.info("Incoming call monitor stopped")
        
        threading.Thread(target=_monitor, daemon=True).start()

    def _process_incoming_call(self, line: str):
        """Process incoming call line from xmastercallwait."""
        # Format: "2024-01-01 12:34:56  Num=5052642248  Name=John Doe"
        match = re.search(r'(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})\s+Num=(\d*)\s+Name=(.*)', line)
        if not match:
            return
        
        call_time, phone_number, caller_name = match.groups()
        
        # Format phone number using utils
        formatted_number = normalize_phone(phone_number)
        
        if not formatted_number:
            return
        
        # Lookup customer info via SSH
        customer_info = None
        if self.ssh_username and self.ssh_password:
            try:
                customer_info, _ = self.ssh_lookup.lookup_customer(formatted_number)
            except Exception as e:
                logger.warning(f"SSH lookup error: {e}")
        
        # Store incoming call info
        received_at = time.time()
        call_data = {
            'time': call_time,
            'name': caller_name,
            'phone': formatted_number,
            'customer_info': customer_info,
            'received_at': received_at,
        }
        
        self._incoming_calls[formatted_number] = call_data
        if len(self._incoming_calls) > 20:
            oldest = sorted(
                self._incoming_calls.items(),
                key=lambda item: item[1].get("received_at", 0),
            )[:-20]
            for phone, _ in oldest:
                self._incoming_calls.pop(phone, None)

        self.root.after(0, self._update_incoming_calls_display)
        self._ensure_incoming_prune()

    def _cancel_incoming_prune(self) -> None:
        if self._incoming_prune_after_id is not None:
            try:
                self.root.after_cancel(self._incoming_prune_after_id)
            except (ValueError, tk.TclError):
                pass
            self._incoming_prune_after_id = None

    def _ensure_incoming_prune(self) -> None:
        if self._incoming_prune_after_id is not None or self._stop:
            return
        delay_ms = max(1000, INCOMING_CALL_RETENTION * 500)
        self._incoming_prune_after_id = self.root.after(delay_ms, self._prune_incoming_calls)

    def _prune_incoming_calls(self) -> None:
        """Drop incoming calls past the retention window."""
        self._incoming_prune_after_id = None
        if self._stop:
            return
        now = time.time()
        expired = [
            phone for phone, data in self._incoming_calls.items()
            if now - data.get('received_at', 0) >= INCOMING_CALL_RETENTION
        ]
        if expired:
            for phone in expired:
                self._incoming_calls.pop(phone, None)
            self._update_incoming_calls_display()
        if self._incoming_calls:
            self._ensure_incoming_prune()

    def _update_incoming_calls_display(self):
        """Update the incoming calls list."""
        if not self._incoming_calls:
            self.incoming_panel.set_lines(["— none —"])
            return

        lines: List[str] = []
        phones: List[Optional[str]] = []
        for phone, call_data in self._incoming_calls.items():
            customer_info = call_data.get('customer_info')
            if customer_info:
                customer_name, uid, logname, circuit_office = customer_info
                line = f"{phone} → {customer_name} (UID: {uid})"
            else:
                caller_name = call_data.get('name', '')
                line = f"{phone} → {caller_name}" if caller_name else phone
            lines.append(line)
            phones.append(phone)
        self.incoming_panel.set_lines(lines, phones)

    def _on_incoming_line_double_click(self, phone_number: Optional[str], line_text: str):
        """Handle double-click on incoming call to show CLOOK details."""
        if line_text == "— none —":
            return
        if not phone_number:
            phone_number = extract_phone_from_text(line_text)
        if not phone_number:
            return
        if phone_number in self._clook_windows:
            window = self._clook_windows[phone_number]
            if window.winfo_exists():
                window.lift()
                return
        self._show_clook_details(phone_number)
    
    def _run_xmod_user(self, logname: str, phone_number: str) -> None:
        """Run x-mod-user command when user answers a call."""
        import paramiko
        
        def _run_in_background():
            ssh_client = None
            try:
                logger.info(f"Running x-mod-user -u {logname} for {phone_number}")
                
                # Connect to SSH (needs get_pty for interactive, so can't use execute_command)
                ssh_client = paramiko.SSHClient()
                ssh_client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
                ssh_client.connect(
                    SSH_HOSTNAME,
                    username=self.ssh_username,
                    password=self.ssh_password,
                    timeout=SSH_TIMEOUT,
                    look_for_keys=False,
                    allow_agent=False
                )
                
                # Run x-mod-user command
                command = f"x-mod-user -u {logname}"
                ssh_client.exec_command(command, get_pty=True, timeout=XMODUSER_TIMEOUT)
                
                # x-mod-user is interactive, but we just launch it
                # We don't wait for it to complete since it opens an interactive session
                logger.info(f"Successfully launched x-mod-user for {logname}")
                
            except (paramiko.AuthenticationException, paramiko.SSHException, TimeoutError, OSError) as e:
                logger.error(f"Error running x-mod-user for {logname}: {e}")
            finally:
                if ssh_client is not None:
                    try:
                        ssh_client.close()
                    except Exception:
                        pass
        
        # Run in background thread
        threading.Thread(target=_run_in_background, daemon=True).start()
    
    def _check_email_password(self, phone_number: str) -> str:
        """Check email password for a phone number and return status symbol.
        Returns: '✓' for valid, '✗' for invalid, '' for unknown/error
        """
        if not validate_phone_number(phone_number):
            logger.warning(f"Invalid phone number format: {phone_number}")
            return ''
        
        try:
            # Use SSH lookup's execute_command for connection reuse
            command = f"clook -s -p {phone_number}"
            output, exit_code = self.ssh_lookup.execute_command(command, timeout=5)
            
            if output is None or exit_code != 0:
                logger.debug(f"CLOOK failed for password check: {phone_number}")
                return ''
            
            # Parse output to get username and password
            lines = output.splitlines()
            username = None
            password = None
            
            # Find username from first line
            for line in lines:
                if 'uid =' in line:
                    username = line.split(',')[0].strip()
                    break
            
            # Find password from PW: line
            for line in lines:
                if line.startswith('PW:'):
                    password = line[3:].strip()
                    break
            
            # Skip if password is unknown or empty
            if not password or password.lower() == 'unknown' or not username:
                return ''
            
            # Test the password via IMAP
            is_valid = test_imap_login(username, password)
            return '✓' if is_valid else '✗'
            
        except Exception as e:
            logger.warning(f"Password check error for {phone_number}: {e}")
            return ''
    
    def _on_active_line_double_click(self, phone_number: Optional[str], line_text: str):
        """Handle double-click on active call to show CLOOK details."""
        if line_text == "— none —" or "Error:" in line_text:
            return
        if not phone_number:
            phone_number = extract_phone_from_text(line_text)
        if not phone_number:
            return
        if phone_number in self._clook_windows:
            window = self._clook_windows[phone_number]
            if window.winfo_exists():
                window.lift()
                return
        self._show_clook_details(phone_number)

    def _show_clook_details(self, phone_number: str):
        """Show CLOOK details window for a phone number."""
        if not (self.ssh_username and self.ssh_password):
            messagebox.showerror("Error", "SSH credentials not configured")
            return
        
        # Create details window
        window = tk.Toplevel(self.root)
        window.title(f"Customer Details - {phone_number}")
        window.geometry("700x500")
        
        self._clook_windows[phone_number] = window
        
        # Text widget for CLOOK output
        text_widget = Text(window, wrap=WORD, width=80, height=25)
        text_widget.pack(expand=True, fill='both', padx=10, pady=10)
        text_widget.insert('1.0', "Loading customer information...\n")
        
        # Close button
        close_button = tk.Button(window, text="Close", 
                                command=lambda: self._close_clook_window(phone_number))
        close_button.pack(pady=10)
        
        # Handle window close
        def on_closing():
            self._close_clook_window(phone_number)
        
        window.protocol("WM_DELETE_WINDOW", on_closing)
        
        # Run CLOOK in background thread
        def _fetch_clook():
            try:
                # Use SSH lookup's execute_command for connection reuse
                command = f"clook -s -a {phone_number}"
                output, exit_code = self.ssh_lookup.execute_command(command, timeout=HTTP_TIMEOUT)
                
                if output is None or exit_code != 0:
                    raise Exception(f"CLOOK command failed with exit code {exit_code}")
                
                # Parse output and add password validation
                lines = output.splitlines()
                username = None
                
                # First pass - find username
                for line in lines:
                    if 'uid =' in line:
                        try:
                            username = line.split(',')[0].strip()
                            break
                        except:
                            pass
                
                # Update window with output
                def _update():
                    if not window.winfo_exists():
                        return
                    
                    text_widget.config(state='normal')
                    text_widget.delete('1.0', tk.END)
                    
                    # Second pass - process all lines and handle password verification
                    for line in lines:
                        if line.startswith('PW:'):
                            # Extract password
                            password = line[3:].strip()
                            
                            # Skip password verification if password is "unknown"
                            if password.lower() == "unknown":
                                line = f"{line} [Unknown Password]"
                            elif username and password:
                                # Test the password
                                is_valid = test_imap_login(username, password)
                                status = "✓ Valid" if is_valid else "✗ Invalid"
                                line = f"{line} [{status}]"
                        
                        text_widget.insert('end', line + '\n')
                    
                    text_widget.config(state='disabled')
                
                self.root.after(0, _update)
                
            except Exception as e:
                logger.error(f"CLOOK fetch error: {e}")
                
                def _error():
                    if window.winfo_exists():
                        text_widget.config(state='normal')
                        text_widget.delete('1.0', tk.END)
                        text_widget.insert('1.0', f"Error fetching customer information:\n{e}")
                        text_widget.config(state='disabled')
                
                self.root.after(0, _error)
        
        threading.Thread(target=_fetch_clook, daemon=True).start()

    def _close_clook_window(self, phone_number: str):
        """Close CLOOK details window."""
        if phone_number in self._clook_windows:
            window = self._clook_windows[phone_number]
            del self._clook_windows[phone_number]
            if window.winfo_exists():
                window.destroy()

    def run(self):
        try:
            self.root.mainloop()
        finally:
            self._stop = True
            self._cancel_active_call_timer()
            self._cancel_incoming_prune()
            self.ssh_lookup.close()
            self.scraper.close()
            self._password_status_cache.clear()
            self._customer_lognames.clear()
            self._password_check_in_progress.clear()
            self._incoming_calls.clear()
            self._active_call_start_times.clear()
            self._active_rows_snapshot.clear()
            # Close all CLOOK windows
            for window in list(self._clook_windows.values()):
                try:
                    if window.winfo_exists():
                        window.destroy()
                except Exception:
                    pass
            self._clook_windows.clear()

