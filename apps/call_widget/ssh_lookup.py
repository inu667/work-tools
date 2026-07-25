"""SSH-based customer lookup using clook command on dobutsu.swcp.com - v3.0"""
import re
import paramiko
from typing import Optional, Tuple, Dict, Set
import threading

from logger_config import get_logger
from config import (
    SSH_HOSTNAME, SSH_TIMEOUT, SSH_LOOKUP_TIMEOUT, SSH_BANNER_TIMEOUT
)

logger = get_logger(__name__)


class SSHLookup:
    """SSH-based customer lookup using clook command on dobutsu.swcp.com."""
    
    def __init__(self, hostname: str = SSH_HOSTNAME):
        """Initialize SSH lookup with hostname."""
        self.hostname = hostname
        self.username: Optional[str] = None
        self.password: Optional[str] = None
        self._client: Optional[paramiko.SSHClient] = None
        self._lock = threading.Lock()
        self._cache: Dict[str, Optional[Tuple[str, str, str, Optional[str]]]] = {}  # phone -> (customer_name, uid, logname, circuit_office) or None
        self._last_active_phones: Set[str] = set()
    
    def set_credentials(self, username: str, password: str) -> None:
        """Set SSH username and password, close any existing connection."""
        with self._lock:
            self.username = username
            self.password = password
            self._close_connection()
    
    def _ensure_connection(self) -> bool:
        """Ensure SSH connection is established. Returns True on success."""
        if not self.username or not self.password:
            return False
        
        with self._lock:
            if self._client is not None:
                try:
                    # Test if connection is alive
                    transport = self._client.get_transport()
                    if transport and transport.is_active():
                        return True
                except (AttributeError, paramiko.SSHException) as e:
                    logger.debug(f"Connection test failed: {e}")
                    pass
                self._close_connection()
            
            # Establish new connection with password authentication
            try:
                self._client = paramiko.SSHClient()
                self._client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
                
                # Connect using password authentication
                self._client.connect(
                    self.hostname,
                    username=self.username,
                    password=self.password,
                    timeout=SSH_TIMEOUT,
                    look_for_keys=False,  # Disable key-based auth
                    allow_agent=False,     # Disable SSH agent
                    banner_timeout=SSH_BANNER_TIMEOUT
                )
                logger.debug(f"SSH connection established to {self.hostname}")
                return True
            except paramiko.AuthenticationException as e:
                logger.error(f"SSH authentication failed: {e}")
                self._close_connection()
                return False
            except (paramiko.SSHException, OSError, TimeoutError) as e:
                logger.warning(f"SSH connection failed: {e}")
                self._close_connection()
                return False
    
    def _close_connection(self) -> None:
        """Close SSH connection (must be called with lock held)."""
        if self._client:
            try:
                self._client.close()
            except (paramiko.SSHException, AttributeError) as e:
                logger.debug(f"Error closing SSH connection: {e}")
            finally:
                self._client = None
    
    def execute_command(self, command: str, timeout: Optional[int] = None) -> Tuple[Optional[str], Optional[int]]:
        """
        Execute a command over SSH and return output and exit code.
        
        Args:
            command: Command to execute
            timeout: Command timeout (defaults to SSH_LOOKUP_TIMEOUT)
            
        Returns:
            Tuple of (output_string, exit_code) or (None, None) on error
        """
        if not self._ensure_connection():
            logger.error("Cannot execute command: SSH connection not available")
            return None, None
        
        timeout_value = timeout or SSH_LOOKUP_TIMEOUT
        
        stdin = stdout = stderr = None
        try:
            with self._lock:
                stdin, stdout, stderr = self._client.exec_command(command, timeout=timeout_value)
                stdout.channel.settimeout(float(timeout_value))
                output = stdout.read().decode('utf-8', errors='ignore')
                exit_code = stdout.channel.recv_exit_status()
                return output, exit_code
        except (paramiko.SSHException, TimeoutError, OSError) as e:
            logger.warning(f"Error executing command '{command}': {e}")
            # Don't close connection on timeout - might recover
            return None, None
        finally:
            for stream in (stdin, stdout, stderr):
                if stream is not None:
                    try:
                        stream.close()
                    except Exception:
                        pass
    
    def lookup_customer(self, phone_number: str) -> Tuple[Optional[Tuple[str, str, str, Optional[str]]], bool]:
        """
        Lookup customer by phone number.
        
        Returns:
            Tuple of:
            - customer info (customer_name, uid, logname, circuit_office) or None if not found
            - lookup_available flag; False when outage check is unavailable (SSH/command issue)
            Uses cache if available.
        """
        # Check cache first
        if phone_number in self._cache:
            cached_result = self._cache[phone_number]
            if cached_result:
                logger.debug(f"Cache hit for {phone_number}")
            return cached_result, True
        
        # Try SSH lookup and broadband circuit lookup in a single command
        command = f"clook -sb '{phone_number}'"
        logger.info(f"Looking up {phone_number}")
        
        output, exit_code = self.execute_command(command)
        
        if output is None or exit_code != 0:
            if exit_code is not None:
                logger.warning(f"CLOOK error for {phone_number} (exit {exit_code})")
            # Do not cache unavailable lookups - they can recover next refresh.
            return None, False
        
        # Parse output to extract customer name, UID, logname, and CO when available
        result = self._parse_clook_output(output)
        
        if result:
            # Cache the result
            self._cache[phone_number] = result
            logger.info(
                f"Found: {result[0]} (UID: {result[1]}, logname: {result[2]}, CO: {result[3] or 'none'})"
            )
        else:
            # Cache the "not found" result as None to avoid repeated lookups
            self._cache[phone_number] = None
            logger.debug(f"No customer found for {phone_number}")
        
        return result, True
    
    def _parse_clook_output(self, output: str) -> Optional[Tuple[str, str, str, Optional[str]]]:
        """
        Parse clook output to extract customer name, UID, logname, and circuit office.
        
        Handles both single account and multiple account responses.
        
        Returns:
            Tuple of (customer_name, uid, logname, circuit_office) or None.
        """
        lines = output.strip().split('\n')
        if not lines:
            return None
        
        # Check if this is a multiple account response
        if 'Found' in lines[0] and 'matching accounts' in lines[0]:
            logger.debug("Multiple account response - parsing table")
            # Multiple accounts - parse the table and prefer primary accounts (marked with *)
            primary_accounts = []
            all_accounts = []
            
            in_table = False
            for line_num, line in enumerate(lines):
                # Remove ANSI color/formatting sequences that may wrap the primary marker
                line_clean = re.sub(r'\x1b\[[0-9;]*m', '', line)
                
                # Skip header and separator lines
                if 'UID Logname' in line_clean or '---' in line_clean:
                    in_table = True
                    logger.debug(f"Found table header at line {line_num}")
                    continue
                
                if not in_table:
                    continue
                
                # Stop at blank lines (end of table)
                if not line_clean.strip():
                    logger.debug("End of table (blank line)")
                    break
                
                # Parse account table line: "[*]  UID  Logname  Name  Company"
                # The asterisk marks primary accounts
                line_ptr = line_clean.lstrip()
                if not line_ptr:
                    continue
                
                primary_marker_found = False
                while line_ptr and line_ptr[0] in {'*', 'P', '?'}:
                    if line_ptr[0] == '*':
                        primary_marker_found = True
                    line_ptr = line_ptr[1:].lstrip()
                
                clean_line = line_ptr
                is_primary = primary_marker_found or (clean_line.startswith('*'))
                if clean_line.startswith('*'):
                    clean_line = clean_line[1:].lstrip()
                
                parts = clean_line.split()
                
                # Need at least: UID, Logname, and ideally Name
                if len(parts) >= 2:
                    # First part should be UID (numeric, 4+ digits)
                    if parts[0].isdigit() and len(parts[0]) >= 4:
                        uid = parts[0]
                        logname = parts[1]  # parts[1] is the logname
                        # parts[2:] is the name and company
                        if len(parts) >= 3:
                            customer_name = ' '.join(parts[2:])
                        else:
                            # No name provided, use logname
                            customer_name = logname
                        
                        account_info = (customer_name, uid, logname, None)
                        if is_primary:
                            primary_accounts.append(account_info)
                        all_accounts.append(account_info)
            
            logger.debug(f"Found {len(primary_accounts)} primary, {len(all_accounts)} total accounts")
            
            # Return first primary account, or first account if no primaries
            if primary_accounts:
                return primary_accounts[0]
            elif all_accounts:
                return all_accounts[0]
        
        # Single account response - original parsing logic
        uid = None
        customer_name = None
        logname = None
        circuit_office = None
        
        # Look for logname and UID in ANY line: "jrichter, uid = 65616, bill_uid = 65616"
        # (Not just first line - there may be messages before it)
        for line in lines:
            match = re.match(r'^(\w+),\s+uid\s*=\s*(\d+)', line)
            if match:
                logname = match.group(1)
                uid = match.group(2)
                break
        
        if not logname:
            # Fallback: just look for UID anywhere in output
            uid_match = re.search(r'uid\s*=\s*(\d+)', output, re.IGNORECASE)
            if uid_match:
                uid = uid_match.group(1)
        
        # Look for customer name in Address section
        for i, line in enumerate(lines):
            if 'Address:' in line or 'address:' in line.lower():
                # Name should be on next non-empty line
                if i + 1 < len(lines):
                    next_line = lines[i + 1].strip()
                    if next_line and not next_line.startswith('Southwest') and not next_line.isdigit():
                        customer_name = next_line
                        break
        
        # Look for broadband circuit office when present.
        # Example: "CO:           ABQ Tijeras"
        for line in lines:
            co_match = re.match(r'^\s*CO:\s*(.+?)\s*$', line)
            if co_match:
                circuit_office = co_match.group(1).strip()
                break
        
        # If we found UID, name, and logname, return them
        if uid and customer_name and logname:
            return (customer_name, uid, logname, circuit_office)
        
        return None
    
    def update_active_calls(self, live_phones: Set[str]) -> None:
        """
        Prune lookup cache to phones still in play (active and/or incoming).

        Args:
            live_phones: Phone numbers that should keep a cache entry
        """
        orphans = set(self._cache.keys()) - live_phones
        for phone in orphans:
            self._cache.pop(phone, None)

        # Hard cap as a safety net against long-run growth
        max_entries = 200
        if len(self._cache) > max_entries:
            excess = list(self._cache.keys())[:-max_entries]
            for phone in excess:
                self._cache.pop(phone, None)

        self._last_active_phones = live_phones.copy()
    
    def clear_cache_for_number(self, phone_number: str) -> None:
        """Clear cache entry for a specific phone number."""
        self._cache.pop(phone_number, None)

    def cache_size(self) -> int:
        """Return number of entries in the lookup cache."""
        return len(self._cache)
    
    def close(self) -> None:
        """Close SSH connection and cleanup."""
        with self._lock:
            self._close_connection()
            self._cache.clear()
            self._last_active_phones.clear()
