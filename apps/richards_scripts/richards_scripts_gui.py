#!/usr/bin/env python3

import subprocess
import argparse
import tkinter as tk
from tkinter import ttk, scrolledtext, messagebox, IntVar, filedialog
import ipaddress
import configparser
import os
import paramiko
import time
import shlex
import threading
import pyperclip
import socket
import credentials

# --- Configuration ---
CONFIG_FILE = 'ct_config.ini'  # Local configuration file
ADM_BIN_PATH = "/usr/local/adm/bin/"  # Path to adm bin directory

# --- Utility Functions ---

def command_exists(cmd):
    """Check if a command exists on the system."""
    try:
        subprocess.run(["which", cmd], check=True, capture_output=True)
        return True
    except subprocess.CalledProcessError:
        return False

def sanitize_input(input_str):
    """Sanitize input string to prevent command injection."""
    # This is a basic example.  Adjust as needed for your specific commands.
    return ''.join(char for char in input_str if char.isalnum() or char in ['.', '_', '-'])

def run_command_local(command_list):
    """Run a command locally and return the output."""
    try:
        result = subprocess.run(command_list, capture_output=True, text=True, check=True)
        return result.stdout
    except subprocess.CalledProcessError as e:
        return f"Error: {e}\n{e.stderr}"  # Include stderr for debugging
    except FileNotFoundError as e:
        return f"Error: Command not found: {e}"
    except Exception as e:
        return f"An unexpected error occurred: {e}"

def run_command_ssh(command_list, ssh_config):
    """Run a command via SSH and return the output."""
    try:
        ssh_client = paramiko.SSHClient()
        ssh_client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        ssh_client.connect(
            ssh_config['host'],
            username=ssh_config['username'],
            password=ssh_config['password'],
            timeout=10  # Add timeout to prevent hanging
        )

        command = ' '.join(command_list)  # Join command list into a string
        stdin, stdout, stderr = ssh_client.exec_command(command)
        output = stdout.read().decode()
        error_output = stderr.read().decode()

        ssh_client.close()

        if error_output:
            return f"Error (SSH): {error_output}"  # Return combined error message

        # Filter out the specific line
        output = output.replace("This is not risu, not opening x-mod...\n", "")
        output = output.replace("This is not risu, not opening x-mod...", "")

        return output

    except paramiko.SSHException as e:
        return f"SSH Error: {e}"
    except socket.timeout:
        return "Error: Connection timed out. Please check your network and try again."
    except Exception as e:
        return f"An unexpected SSH error occurred: {e}"

def load_ssh_config():
    """Load SSH configuration from keyring."""
    stored_creds = credentials.get_ssh_credentials()
    if stored_creds:
        host, username, password = stored_creds
        return {'host': host, 'username': username, 'password': password}
    return None  # Indicate missing config


def save_ssh_config(ssh_config, use_shared=False):
    """Save SSH configuration to secure keyring."""
    credentials.save_ssh_credentials(
        ssh_config['host'],
        ssh_config['username'],
        ssh_config['password'],
        use_shared=use_shared
    )


def clear_ssh_config():
    """Clear SSH credentials from keyring."""
    credentials.clear_ssh_credentials()


# --- Command Functions ---

def check_dns(domain, ssh_config):
    """Check DNS status and account information."""
    domain = sanitize_input(domain)

    output = f"=== DNS and Account Information Lookup for {domain} ===\n\n"

    # domrep
    domrep_output = run_command_ssh([f"{ADM_BIN_PATH}domrep", domain], ssh_config)
    output += f"domrep Output:\n{domrep_output}\n\n"

    if "NS Records for" in domrep_output:
        if any(ext in domrep_output for ext in [".swcp.com", ".nmia.com", ".thuntek.net", ".hubwest.com"]):
            output += "✓ DNS: Yes\n"
        else:
            output += "✗ DNS: No\nSWCP is not the DNS Host for this domain\n"
    else:
        output += "✗ No DNS records found for this domain\n"

    # Get domain history
    dg_command =  f"{ADM_BIN_PATH}dg"
    dg_output = run_command_ssh([dg_command, domain], ssh_config)
    output += f"dg Output:\n{dg_output}\n\n"

    latest_app = ""
    for line in dg_output.splitlines():
        if "application prepared for" in line:
            latest_app = line
            break

    if latest_app:
        try:
            uid = "".join(filter(str.isdigit, latest_app.split("application prepared for ")[1].split("/")[0]))
            username = latest_app.split("/ ")[-1]
            output += f"✓ Found UID: {uid} (Username: {username})\n\n"

            # clook
            clook_command = f"{ADM_BIN_PATH}clook"
            clook_output = run_command_ssh([clook_command, "-c", str(uid)], ssh_config)  # UID needs to be a string
            output += f"clook Output:\n{clook_output}"

        except (IndexError, ValueError) as e:
            output += f"Error extracting UID/Username: {e}\n"

    else:
        output += "✗ No application preparation found for this domain\n"

    return output


def check_ban(username, ssh_config):
    """Check for usernames failing auth."""
    username = sanitize_input(username)

    output = f"=== IP Analysis for user: {username} ===\n\n"

    try:
        # Get IPs - exclude WEBMAIL entries
        mfgrep_command = f"{ADM_BIN_PATH}mfgrep -pl '{username}' | grep -v -e '^-' -e '^$' -e 'WEBMAIL' | awk '{{print $2}}' | sort | uniq"
        ip_output = run_command_ssh(mfgrep_command.split(), ssh_config)

        if "Error" in ip_output:  # Check for SSH errors returned as string
            return ip_output


        ips = ip_output.strip().splitlines()
        ip_count = len(ips)

        if ip_count == 0:
            output += "No IP addresses found for this username.\n"
            return output

        output += f"Found {ip_count} unique IP address(es)\n\n"

        # Get common IPs (Top 5) - exclude WEBMAIL entries
        common_ips_command = f"{ADM_BIN_PATH}mfgrep -pl '{username}' | grep -v -e '^-' -e '^$' -e 'WEBMAIL' | awk '{{print $2}}' | sort | uniq -c | sort -nr | awk '{{print $2}}' | head -n 5"
        common_ips_output = run_command_ssh(common_ips_command.split(), ssh_config)

        if "Error" in common_ips_output:  # Check for SSH errors returned as string
            return common_ips_output

        common_ips = common_ips_output.strip().splitlines()

        counter = 1
        for ip in common_ips:
            output += f"\n[IP #{counter}] {ip}\n"
            output += "----------------------------------------\n"
            mfgrep_details_command = f"{ADM_BIN_PATH}mfgrep -piel '{ip}' | grep -v -e '^-' -e '^$' -e 'WEBMAIL' | awk '!/^User/ {{ print }}' | tac | awk '{{ user[$1]++; if (user[$1] <= 3) print }}' | tac"
            details_output = run_command_ssh(mfgrep_details_command.split(), ssh_config)

            if "Error" in details_output:  # Check for SSH errors returned as string
                output += f"Error getting details for IP {ip}: {details_output}\n"
            else:
                output += details_output + "\n"

            output += "----------------------------------------\n"
            counter += 1

    except Exception as e:
        output += f"An error occurred: {e}\n"

    return output

def check_email(username, substring, ssh_config):
    """Check email delivery logs."""
    username = sanitize_input(username)
    substring = sanitize_input(substring)

    output = f"=== Email Check for {username} ===\n\n"
    output += "Checking email delivery logs...\n"
    output += "-" * 40 + "\n"

    # mfdeliveries
    mfdeliveries_command = f"{ADM_BIN_PATH}mfdeliveries"
    output += "\nChecking deliveries...\n"
    mfdeliveries_output = run_command_ssh([mfdeliveries_command, "-l", "-u",  f"'{username}'", "2>/dev/null",  "|", "egrep", "-i", "-B2", "-A4", f"'^From:\\s*{substring}'"], ssh_config)  # Execute via SSH

    if "Error" in mfdeliveries_output:  # Check for SSH errors returned as string
        return mfdeliveries_output

    if mfdeliveries_output:
        output += mfdeliveries_output + "\n"
    else:
        output += "No results found\n"

    # mfgrep
    output += "\nChecking email search...\n"
    output += "-" * 40 + "\n"
    mfgrep_command = f"{ADM_BIN_PATH}mfgrep"
    mfgrep_output = run_command_ssh([mfgrep_command, "-S", "|", "grep", "-i", f"'{substring}'"], ssh_config)  # Execute via SSH

    if "Error" in mfgrep_output:  # Check for SSH errors returned as string
        return mfgrep_output

    if mfgrep_output:
      output += mfgrep_output + "\n"
    else:
      output += "No results found\n"


    return output
    
def check_hack(username, ssh_config):
    """Check IP locations."""
    username = sanitize_input(username)

    output = f"=== IP Location Lookup for {username} ===\n\n"

    # Get IPs
    try:
        # Exclude WEBMAIL entries
        mfgrep_command = f"{ADM_BIN_PATH}mfgrep -pl '{username}' | grep -v -e '^-' -e '^$' -e 'WEBMAIL' | awk '$NF == \"OK\" {{print $2}}' | sort | uniq"
        ips_output = run_command_ssh(mfgrep_command.split(), ssh_config)

        if "Error" in ips_output:  # Check for SSH errors returned as string
            return ips_output

        ips = ips_output.strip().splitlines()

        if not ips:
            output += "No valid logins found for this username\n"
            return output

        ip_count = len(ips)
        output += f"Found {ip_count} unique IP address(es)\n\n"

        # Check each IP with geoip-check
        output += "=== Location Information ===\n"
        for ip in ips:
            try:
                ipaddress.ip_address(ip) # Validate IP address format
                output += "----------------------------------------\n"
                geoip_output = run_command_ssh(["geoiplookup", ip], ssh_config) # Run on remote server now!
                
                # Remove "GeoIP Country Edition:" from the output
                geoip_output = geoip_output.replace("GeoIP Country Edition:", "").strip()
                
                output += ip + "\n" + geoip_output + "\n"
                output += "----------------------------------------\n"
            except ValueError:
                output += f"Invalid IP address: {ip}\n"
            except Exception as e:
                output += f"Failed to get location information for {ip}: {e}\n"

    except Exception as e:
        output += f"An error occurred during IP lookup: {e}\n"

    return output

# --- GUI ---

class MainApp:
    def __init__(self, master):
        self.master = master
        master.title("Common Tools (ct) v0.5")
        
        # Set window size and position
        window_width = 800
        window_height = 600
        screen_width = master.winfo_screenwidth()
        screen_height = master.winfo_screenheight()
        x = (screen_width - window_width) // 2
        y = (screen_height - window_height) // 2
        master.geometry(f"{window_width}x{window_height}+{x}+{y}")

        self.ssh_config = load_ssh_config()

        if not self.ssh_config:
            self.ssh_config = self.get_ssh_info_from_user() # Prompt immediately

        # --- Declare variables to control whether to keep or clear entries ---
        self.dns_keep_entry = IntVar()
        self.ban_keep_entry = IntVar()
        self.email_keep_username = IntVar()
        self.email_keep_substring = IntVar()
        self.hack_keep_entry = IntVar()
        
        # --- Create menu bar ---
        self.create_menu()

        # --- Notebook for Command Tabs ---
        self.notebook = ttk.Notebook(master)
        self.notebook.pack(expand=True, fill="both", padx=10, pady=10)

        # --- DNS Tab ---
        self.dns_tab = ttk.Frame(self.notebook)
        self.notebook.add(self.dns_tab, text="DNS Check")
        self.create_dns_tab(self.dns_tab)

        # --- Ban Tab ---
        self.ban_tab = ttk.Frame(self.notebook)
        self.notebook.add(self.ban_tab, text="Ban Check")
        self.create_ban_tab(self.ban_tab)

        # --- Email Tab ---
        self.email_tab = ttk.Frame(self.notebook)
        self.notebook.add(self.email_tab, text="Email Check")
        self.create_email_tab(self.email_tab)

        # --- Hack Tab ---
        self.hack_tab = ttk.Frame(self.notebook)
        self.notebook.add(self.hack_tab, text="Hack Check")
        self.create_hack_tab(self.hack_tab)
        
        # --- Status Bar ---
        self.status_var = tk.StringVar()
        self.status_var.set("Ready")
        self.status_bar = ttk.Label(master, textvariable=self.status_var, relief=tk.SUNKEN, anchor=tk.W)
        self.status_bar.pack(side=tk.BOTTOM, fill=tk.X)
        
        # --- Progress Bar ---
        self.progress_var = tk.DoubleVar()
        self.progress_bar = ttk.Progressbar(master, variable=self.progress_var, maximum=100)
        self.progress_bar.pack(side=tk.BOTTOM, fill=tk.X, padx=10, pady=5)
        self.progress_bar.pack_forget()  # Hide initially
        
        # --- Bind keyboard shortcuts ---
        self.master.bind('<Control-s>', lambda e: self.configure_ssh())
        self.master.bind('<Control-q>', lambda e: self.master.quit())
        
        # --- Operation flags ---
        self.operation_in_progress = False


    def create_menu(self):
        """Create the application menu bar."""
        menubar = tk.Menu(self.master)
        self.master.config(menu=menubar)
        
        # File menu
        file_menu = tk.Menu(menubar, tearoff=0)
        menubar.add_cascade(label="File", menu=file_menu)
        file_menu.add_command(label="Configure SSH", command=self.configure_ssh, accelerator="Ctrl+S")
        file_menu.add_command(label="Clear Credentials", command=self.clear_credentials)
        file_menu.add_separator()
        file_menu.add_command(label="Exit", command=self.master.quit, accelerator="Ctrl+Q")
        
        # Help menu
        help_menu = tk.Menu(menubar, tearoff=0)
        menubar.add_cascade(label="Help", menu=help_menu)
        help_menu.add_command(label="About", command=self.show_about)


    def create_dns_tab(self, tab):
        """Create the DNS Check tab."""
        # Input frame
        input_frame = ttk.Frame(tab)
        input_frame.grid(row=0, column=0, columnspan=3, padx=5, pady=5, sticky="ew")
        
        ttk.Label(input_frame, text="Domain:").grid(row=0, column=0, padx=5, pady=5, sticky="e")
        self.dns_domain_entry = ttk.Entry(input_frame, width=30)
        self.dns_domain_entry.grid(row=0, column=1, padx=5, pady=5, sticky="w")
        self.dns_domain_entry.bind('<Return>', lambda e: self.run_dns_check())

        self.dns_keep_checkbox = ttk.Checkbutton(input_frame, text="Keep Domain", variable=self.dns_keep_entry)
        self.dns_keep_checkbox.grid(row=0, column=2, padx=5, pady=5, sticky="w")

        # Button frame
        button_frame = ttk.Frame(tab)
        button_frame.grid(row=1, column=0, columnspan=3, padx=5, pady=5, sticky="ew")
        
        ttk.Button(button_frame, text="Check DNS", command=self.run_dns_check).grid(row=0, column=0, padx=5, pady=5)
        ttk.Button(button_frame, text="Clear Output", command=lambda: self.clear_output(self.dns_output_text)).grid(row=0, column=1, padx=5, pady=5)
        ttk.Button(button_frame, text="Copy to Clipboard", command=lambda: self.copy_to_clipboard(self.dns_output_text)).grid(row=0, column=2, padx=5, pady=5)
        ttk.Button(button_frame, text="Save to File", command=lambda: self.save_to_file(self.dns_output_text)).grid(row=0, column=3, padx=5, pady=5)

        # Output frame
        output_frame = ttk.Frame(tab)
        output_frame.grid(row=2, column=0, columnspan=3, padx=5, pady=5, sticky="nsew")
        tab.columnconfigure(0, weight=1)
        tab.rowconfigure(2, weight=1)
        
        self.dns_output_text = scrolledtext.ScrolledText(output_frame, wrap=tk.WORD, height=15, width=60)
        self.dns_output_text.pack(expand=True, fill="both")
        self.dns_output_text.config(state=tk.DISABLED)  # Make it read-only


    def create_ban_tab(self, tab):
        """Create the Ban Check tab."""
        # Input frame
        input_frame = ttk.Frame(tab)
        input_frame.grid(row=0, column=0, columnspan=3, padx=5, pady=5, sticky="ew")
        
        ttk.Label(input_frame, text="Username:").grid(row=0, column=0, padx=5, pady=5, sticky="e")
        self.ban_username_entry = ttk.Entry(input_frame, width=30)
        self.ban_username_entry.grid(row=0, column=1, padx=5, pady=5, sticky="w")
        self.ban_username_entry.bind('<Return>', lambda e: self.run_ban_check())

        self.ban_keep_checkbox = ttk.Checkbutton(input_frame, text="Keep Username", variable=self.ban_keep_entry)
        self.ban_keep_checkbox.grid(row=0, column=2, padx=5, pady=5, sticky="w")

        # Button frame
        button_frame = ttk.Frame(tab)
        button_frame.grid(row=1, column=0, columnspan=3, padx=5, pady=5, sticky="ew")
        
        ttk.Button(button_frame, text="Check Ban", command=self.run_ban_check).grid(row=0, column=0, padx=5, pady=5)
        ttk.Button(button_frame, text="Clear Output", command=lambda: self.clear_output(self.ban_output_text)).grid(row=0, column=1, padx=5, pady=5)
        ttk.Button(button_frame, text="Copy to Clipboard", command=lambda: self.copy_to_clipboard(self.ban_output_text)).grid(row=0, column=2, padx=5, pady=5)
        ttk.Button(button_frame, text="Save to File", command=lambda: self.save_to_file(self.ban_output_text)).grid(row=0, column=3, padx=5, pady=5)

        # Output frame
        output_frame = ttk.Frame(tab)
        output_frame.grid(row=2, column=0, columnspan=3, padx=5, pady=5, sticky="nsew")
        tab.columnconfigure(0, weight=1)
        tab.rowconfigure(2, weight=1)
        
        self.ban_output_text = scrolledtext.ScrolledText(output_frame, wrap=tk.WORD, height=15, width=60)
        self.ban_output_text.pack(expand=True, fill="both")
        self.ban_output_text.config(state=tk.DISABLED)


    def create_email_tab(self, tab):
        """Create the Email Check tab."""
        # Input frame
        input_frame = ttk.Frame(tab)
        input_frame.grid(row=0, column=0, columnspan=3, padx=5, pady=5, sticky="ew")
        
        ttk.Label(input_frame, text="Username:").grid(row=0, column=0, padx=5, pady=5, sticky="e")
        self.email_username_entry = ttk.Entry(input_frame, width=30)
        self.email_username_entry.grid(row=0, column=1, padx=5, pady=5, sticky="w")
        self.email_username_entry.bind('<Return>', lambda e: self.run_email_check())

        self.email_keep_username_checkbox = ttk.Checkbutton(input_frame, text="Keep Username", variable=self.email_keep_username)
        self.email_keep_username_checkbox.grid(row=0, column=2, padx=5, pady=5, sticky="w")

        ttk.Label(input_frame, text="Substring:").grid(row=1, column=0, padx=5, pady=5, sticky="e")
        self.email_substring_entry = ttk.Entry(input_frame, width=30)
        self.email_substring_entry.grid(row=1, column=1, padx=5, pady=5, sticky="w")
        self.email_substring_entry.bind('<Return>', lambda e: self.run_email_check())

        self.email_keep_substring_checkbox = ttk.Checkbutton(input_frame, text="Keep Substring", variable=self.email_keep_substring)
        self.email_keep_substring_checkbox.grid(row=1, column=2, padx=5, pady=5, sticky="w")

        # Button frame
        button_frame = ttk.Frame(tab)
        button_frame.grid(row=1, column=0, columnspan=3, padx=5, pady=5, sticky="ew")
        
        ttk.Button(button_frame, text="Check Email", command=self.run_email_check).grid(row=0, column=0, padx=5, pady=5)
        ttk.Button(button_frame, text="Clear Output", command=lambda: self.clear_output(self.email_output_text)).grid(row=0, column=1, padx=5, pady=5)
        ttk.Button(button_frame, text="Copy to Clipboard", command=lambda: self.copy_to_clipboard(self.email_output_text)).grid(row=0, column=2, padx=5, pady=5)
        ttk.Button(button_frame, text="Save to File", command=lambda: self.save_to_file(self.email_output_text)).grid(row=0, column=3, padx=5, pady=5)

        # Output frame
        output_frame = ttk.Frame(tab)
        output_frame.grid(row=2, column=0, columnspan=3, padx=5, pady=5, sticky="nsew")
        tab.columnconfigure(0, weight=1)
        tab.rowconfigure(2, weight=1)
        
        self.email_output_text = scrolledtext.ScrolledText(output_frame, wrap=tk.WORD, height=15, width=60)
        self.email_output_text.pack(expand=True, fill="both")
        self.email_output_text.config(state=tk.DISABLED)

    def create_hack_tab(self, tab):
        """Create the Hack Check tab."""
        # Input frame
        input_frame = ttk.Frame(tab)
        input_frame.grid(row=0, column=0, columnspan=3, padx=5, pady=5, sticky="ew")
        
        ttk.Label(input_frame, text="Username:").grid(row=0, column=0, padx=5, pady=5, sticky="e")
        self.hack_username_entry = ttk.Entry(input_frame, width=30)
        self.hack_username_entry.grid(row=0, column=1, padx=5, pady=5, sticky="w")
        self.hack_username_entry.bind('<Return>', lambda e: self.run_hack_check())

        self.hack_keep_checkbox = ttk.Checkbutton(input_frame, text="Keep Username", variable=self.hack_keep_entry)
        self.hack_keep_checkbox.grid(row=0, column=2, padx=5, pady=5, sticky="w")

        # Button frame
        button_frame = ttk.Frame(tab)
        button_frame.grid(row=1, column=0, columnspan=3, padx=5, pady=5, sticky="ew")
        
        ttk.Button(button_frame, text="Check IP Location", command=self.run_hack_check).grid(row=0, column=0, padx=5, pady=5)
        ttk.Button(button_frame, text="Clear Output", command=lambda: self.clear_output(self.hack_output_text)).grid(row=0, column=1, padx=5, pady=5)
        ttk.Button(button_frame, text="Copy to Clipboard", command=lambda: self.copy_to_clipboard(self.hack_output_text)).grid(row=0, column=2, padx=5, pady=5)
        ttk.Button(button_frame, text="Save to File", command=lambda: self.save_to_file(self.hack_output_text)).grid(row=0, column=3, padx=5, pady=5)

        # Output frame
        output_frame = ttk.Frame(tab)
        output_frame.grid(row=2, column=0, columnspan=3, padx=5, pady=5, sticky="nsew")
        tab.columnconfigure(0, weight=1)
        tab.rowconfigure(2, weight=1)
        
        self.hack_output_text = scrolledtext.ScrolledText(output_frame, wrap=tk.WORD, height=15, width=60)
        self.hack_output_text.pack(expand=True, fill="both")
        self.hack_output_text.config(state=tk.DISABLED)

    # --- Run Commands ---

    def run_dns_check(self):
        if self.operation_in_progress:
            messagebox.showinfo("Operation in Progress", "Please wait for the current operation to complete.")
            return
            
        domain = self.dns_domain_entry.get()
        if not domain:
            messagebox.showerror("Error", "Please enter a domain.")
            return

        if not self.ssh_config:
            messagebox.showerror("Error", "SSH Configuration not found. Please configure SSH.")
            return
            
        self.operation_in_progress = True
        self.status_var.set("Checking DNS...")
        self.progress_bar.pack(side=tk.BOTTOM, fill=tk.X, padx=10, pady=5)
        self.progress_var.set(0)
        
        # Run in a separate thread to prevent UI freezing
        threading.Thread(target=self._run_dns_check_thread, args=(domain,)).start()

    def _run_dns_check_thread(self, domain):
        try:
            # Simulate progress
            for i in range(10, 101, 10):
                self.progress_var.set(i)
                time.sleep(0.1)
                
            result = check_dns(domain, self.ssh_config)
            
            # Update UI in the main thread
            self.master.after(0, lambda: self._update_dns_output(result, domain))
        except Exception as e:
            self.master.after(0, lambda: self._show_error(str(e)))
        finally:
            self.master.after(0, self._reset_operation_state)

    def _update_dns_output(self, result, domain):
        self.update_output(self.dns_output_text, result)
        if not self.dns_keep_entry.get():
            self.dns_domain_entry.delete(0, tk.END)
        self.status_var.set("DNS check completed")

    def run_ban_check(self):
        if self.operation_in_progress:
            messagebox.showinfo("Operation in Progress", "Please wait for the current operation to complete.")
            return
            
        username = self.ban_username_entry.get()
        if not username:
            messagebox.showerror("Error", "Please enter a username.")
            return

        if not self.ssh_config:
            messagebox.showerror("Error", "SSH Configuration not found. Please configure SSH.")
            return
            
        self.operation_in_progress = True
        self.status_var.set("Checking ban status...")
        self.progress_bar.pack(side=tk.BOTTOM, fill=tk.X, padx=10, pady=5)
        self.progress_var.set(0)
        
        # Run in a separate thread to prevent UI freezing
        threading.Thread(target=self._run_ban_check_thread, args=(username,)).start()

    def _run_ban_check_thread(self, username):
        try:
            # Simulate progress
            for i in range(10, 101, 10):
                self.progress_var.set(i)
                time.sleep(0.1)
                
            result = check_ban(username, self.ssh_config)
            
            # Update UI in the main thread
            self.master.after(0, lambda: self._update_ban_output(result, username))
        except Exception as e:
            self.master.after(0, lambda: self._show_error(str(e)))
        finally:
            self.master.after(0, self._reset_operation_state)

    def _update_ban_output(self, result, username):
        self.update_output(self.ban_output_text, result)
        if not self.ban_keep_entry.get():
            self.ban_username_entry.delete(0, tk.END)
        self.status_var.set("Ban check completed")


    def run_email_check(self):
        if self.operation_in_progress:
            messagebox.showinfo("Operation in Progress", "Please wait for the current operation to complete.")
            return
            
        username = self.email_username_entry.get()
        substring = self.email_substring_entry.get()
        if not username or not substring:
            messagebox.showerror("Error", "Please enter a username and substring.")
            return

        if not self.ssh_config:
            messagebox.showerror("Error", "SSH Configuration not found. Please configure SSH.")
            return
            
        self.operation_in_progress = True
        self.status_var.set("Checking email...")
        self.progress_bar.pack(side=tk.BOTTOM, fill=tk.X, padx=10, pady=5)
        self.progress_var.set(0)
        
        # Run in a separate thread to prevent UI freezing
        threading.Thread(target=self._run_email_check_thread, args=(username, substring)).start()

    def _run_email_check_thread(self, username, substring):
        try:
            # Simulate progress
            for i in range(10, 101, 10):
                self.progress_var.set(i)
                time.sleep(0.1)
                
            result = check_email(username, substring, self.ssh_config)
            
            # Update UI in the main thread
            self.master.after(0, lambda: self._update_email_output(result, username, substring))
        except Exception as e:
            self.master.after(0, lambda: self._show_error(str(e)))
        finally:
            self.master.after(0, self._reset_operation_state)

    def _update_email_output(self, result, username, substring):
        self.update_output(self.email_output_text, result)
        if not self.email_keep_username.get():
            self.email_username_entry.delete(0, tk.END)
        if not self.email_keep_substring.get():
            self.email_substring_entry.delete(0, tk.END)
        self.status_var.set("Email check completed")

    def run_hack_check(self):
        if self.operation_in_progress:
            messagebox.showinfo("Operation in Progress", "Please wait for the current operation to complete.")
            return
            
        username = self.hack_username_entry.get()
        if not username:
            messagebox.showerror("Error", "Please enter a username.")
            return

        if not self.ssh_config:
            messagebox.showerror("Error", "SSH Configuration not found. Please configure SSH.")
            return
            
        self.operation_in_progress = True
        self.status_var.set("Checking IP location...")
        self.progress_bar.pack(side=tk.BOTTOM, fill=tk.X, padx=10, pady=5)
        self.progress_var.set(0)
        
        # Run in a separate thread to prevent UI freezing
        threading.Thread(target=self._run_hack_check_thread, args=(username,)).start()

    def _run_hack_check_thread(self, username):
        try:
            # Simulate progress
            for i in range(10, 101, 10):
                self.progress_var.set(i)
                time.sleep(0.1)
                
            result = check_hack(username, self.ssh_config)
            
            # Update UI in the main thread
            self.master.after(0, lambda: self._update_hack_output(result, username))
        except Exception as e:
            self.master.after(0, lambda: self._show_error(str(e)))
        finally:
            self.master.after(0, self._reset_operation_state)

    def _update_hack_output(self, result, username):
        self.update_output(self.hack_output_text, result)
        if not self.hack_keep_entry.get():
            self.hack_username_entry.delete(0, tk.END)
        self.status_var.set("IP location check completed")
        
    def _reset_operation_state(self):
        self.operation_in_progress = False
        self.progress_bar.pack_forget()
        self.status_var.set("Ready")
        
    def _show_error(self, error_message):
        messagebox.showerror("Error", error_message)
        self.status_var.set("Error occurred")

    # --- SSH Configuration Handling ---

    def configure_ssh(self):
        """Configure SSH settings."""
        self.get_ssh_info_from_user()
    
    def clear_credentials(self):
        """Clear stored SSH credentials."""
        if messagebox.askyesno("Clear Credentials", "Are you sure you want to clear stored SSH credentials?"):
            clear_ssh_config()
            self.ssh_config = None
            self.status_var.set("SSH credentials cleared")
            messagebox.showinfo("Success", "SSH credentials have been cleared from secure storage.")

    def get_ssh_info_from_user(self):
        """Prompt the user for SSH configuration and save it."""
        ssh_config = {}
        use_shared = tk.IntVar(value=1)  # Default to shared credentials
        
        def save_and_close():
            ssh_config['host'] = host_entry.get().strip()
            ssh_config['username'] = username_entry.get().strip()
            ssh_config['password'] = password_entry.get()
            
            if not all(ssh_config.values()):
                 messagebox.showerror("Error", "Please fill in all SSH configuration fields.")
                 return
            
            # Save with shared option
            save_ssh_config(ssh_config, use_shared=bool(use_shared.get()))
            ssh_config_window.destroy()
            self.ssh_config = ssh_config # Update the main app's config
            
            if use_shared.get():
                self.status_var.set("SSH configuration saved (shared with all tools)")
            else:
                self.status_var.set("SSH configuration saved (tool-specific)")

        ssh_config_window = tk.Toplevel(self.master)
        ssh_config_window.title("SSH Configuration")
        ssh_config_window.geometry("450x280")
        ssh_config_window.resizable(False, False)
        
        # Center the window
        ssh_config_window.update_idletasks()
        width = ssh_config_window.winfo_width()
        height = ssh_config_window.winfo_height()
        x = (ssh_config_window.winfo_screenwidth() // 2) - (width // 2)
        y = (ssh_config_window.winfo_screenheight() // 2) - (height // 2)
        ssh_config_window.geometry(f"{width}x{height}+{x}+{y}")

        # Create a frame with padding
        frame = ttk.Frame(ssh_config_window, padding="20 20 20 20")
        frame.pack(fill=tk.BOTH, expand=True)

        ttk.Label(frame, text="Host:").grid(row=0, column=0, padx=5, pady=5, sticky="e")
        host_entry = ttk.Entry(frame, width=30)
        host_entry.grid(row=0, column=1, padx=5, pady=5, sticky="w")
        
        # Pre-fill with existing values if available
        if self.ssh_config and 'host' in self.ssh_config:
            host_entry.insert(0, self.ssh_config['host'])

        ttk.Label(frame, text="Username:").grid(row=1, column=0, padx=5, pady=5, sticky="e")
        username_entry = ttk.Entry(frame, width=30)
        username_entry.grid(row=1, column=1, padx=5, pady=5, sticky="w")
        
        # Pre-fill with existing values if available
        if self.ssh_config and 'username' in self.ssh_config:
            username_entry.insert(0, self.ssh_config['username'])

        ttk.Label(frame, text="Password:").grid(row=2, column=0, padx=5, pady=5, sticky="e")
        password_entry = ttk.Entry(frame, width=30, show="*")
        password_entry.grid(row=2, column=1, padx=5, pady=5, sticky="w")
        
        # Pre-fill with existing values if available
        if self.ssh_config and 'password' in self.ssh_config:
            password_entry.insert(0, self.ssh_config['password'])
        
        # Shared credentials checkbox
        shared_checkbox = ttk.Checkbutton(
            frame, 
            text="💾 Save as shared credentials (for all tools)",
            variable=use_shared
        )
        shared_checkbox.grid(row=3, column=0, columnspan=2, padx=5, pady=10, sticky="w")

        button_frame = ttk.Frame(frame)
        button_frame.grid(row=4, column=0, columnspan=2, pady=10)
        
        ttk.Button(button_frame, text="Save", command=save_and_close).pack(side=tk.LEFT, padx=5)
        ttk.Button(button_frame, text="Cancel", command=ssh_config_window.destroy).pack(side=tk.LEFT, padx=5)

        ssh_config_window.grab_set() # Make it modal
        self.master.wait_window(ssh_config_window) # Wait for the window to close

        return ssh_config # Return config even if user closes without saving
        
    def show_about(self):
        """Show about dialog."""
        about_window = tk.Toplevel(self.master)
        about_window.title("About")
        about_window.geometry("400x200")
        about_window.resizable(False, False)
        
        # Center the window
        about_window.update_idletasks()
        width = about_window.winfo_width()
        height = about_window.winfo_height()
        x = (about_window.winfo_screenwidth() // 2) - (width // 2)
        y = (about_window.winfo_screenheight() // 2) - (height // 2)
        about_window.geometry(f"{width}x{height}+{x}+{y}")
        
        frame = ttk.Frame(about_window, padding="20 20 20 20")
        frame.pack(fill=tk.BOTH, expand=True)
        
        ttk.Label(frame, text="Common Tools (ct) v0.5", font=("Helvetica", 14, "bold")).pack(pady=10)
        ttk.Label(frame, text="A utility for checking DNS, ban status, email, and IP location.").pack(pady=5)
        ttk.Label(frame, text="© 2023").pack(pady=5)
        
        ttk.Button(frame, text="OK", command=about_window.destroy).pack(pady=10)
        
        about_window.grab_set()
        self.master.wait_window(about_window)

    # --- Output Helper ---

    def update_output(self, text_widget, output):
        text_widget.config(state=tk.NORMAL)
        text_widget.delete("1.0", tk.END)
        text_widget.insert(tk.END, output)
        text_widget.config(state=tk.DISABLED)
        
    def clear_output(self, text_widget):
        """Clear the output text widget."""
        text_widget.config(state=tk.NORMAL)
        text_widget.delete("1.0", tk.END)
        text_widget.config(state=tk.DISABLED)
        self.status_var.set("Output cleared")
        
    def copy_to_clipboard(self, text_widget):
        """Copy the output text to clipboard."""
        text_widget.config(state=tk.NORMAL)
        content = text_widget.get("1.0", tk.END)
        text_widget.config(state=tk.DISABLED)
        pyperclip.copy(content)
        self.status_var.set("Copied to clipboard")
        
    def save_to_file(self, text_widget):
        """Save the output text to a file."""
        text_widget.config(state=tk.NORMAL)
        content = text_widget.get("1.0", tk.END)
        text_widget.config(state=tk.DISABLED)
        
        file_path = filedialog.asksaveasfilename(
            defaultextension=".txt",
            filetypes=[("Text files", "*.txt"), ("All files", "*.*")]
        )
        
        if file_path:
            try:
                with open(file_path, 'w') as f:
                    f.write(content)
                self.status_var.set(f"Saved to {file_path}")
            except Exception as e:
                messagebox.showerror("Error", f"Failed to save file: {e}")


if __name__ == "__main__":
    root = tk.Tk()
    app = MainApp(root)
    root.mainloop() 