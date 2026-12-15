"""Web scraping for active calls and extension mapping - v3.0"""
from typing import List, Tuple, Optional, Dict, Any
import requests
from requests.adapters import HTTPAdapter
from requests.exceptions import RequestException, Timeout, ConnectionError as RequestsConnectionError
from urllib3.util.ssl_ import create_urllib3_context
from bs4 import BeautifulSoup
import time
import json
import os

from logger_config import get_logger
from config import (
    DEFAULT_URL, MYPLATE_URL, HTTP_TIMEOUT, EXTENSION_CACHE_TTL_SECONDS
)
from utils import normalize_phone

logger = get_logger(__name__)


class SSLAdapter(HTTPAdapter):
    """Custom SSL adapter that allows legacy SSL settings for MyPlate server."""
    
    def init_poolmanager(self, *args: Any, **kwargs: Any) -> Any:
        """Initialize pool manager with custom SSL context."""
        ctx = create_urllib3_context()
        ctx.load_default_certs()
        ctx.set_ciphers('DEFAULT@SECLEVEL=1')  # Lower security level for legacy servers
        kwargs['ssl_context'] = ctx
        return super().init_poolmanager(*args, **kwargs)


class AsteriskScraper:
    """Scraper for Asterisk status page and extension mapping."""
    
    def __init__(self, base_url: str = DEFAULT_URL, myplate_url: str = MYPLATE_URL):
        """Initialize scraper with URLs."""
        self.base_url = base_url
        self.myplate_url = myplate_url
        self.session = requests.Session()
        # Mount custom SSL adapter for HTTPS connections
        self.session.mount('https://', SSLAdapter())
        self._extension_map: Dict[str, str] = {}  # extension -> staff_name
        self._extension_map_timestamp = 0.0  # last fetch time
        self._extension_map_ttl = EXTENSION_CACHE_TTL_SECONDS
        self._extension_fetch_failed = False  # Track if fetch has failed to reduce spam
        self._cache_file = "extension_map_cache.json"  # Persistent cache file
        self._last_call_count = 0  # Track call count to reduce logging spam
        
        # Load cached extension map on startup
        self._load_cached_extension_map()

    def _load_cached_extension_map(self) -> None:
        """Load extension map from persistent cache file."""
        try:
            if os.path.exists(self._cache_file):
                with open(self._cache_file, 'r') as f:
                    cache_data = json.load(f)
                    
                    # Validate cache data structure
                    if not isinstance(cache_data, dict):
                        raise ValueError("Invalid cache data format")
                    
                    self._extension_map = cache_data.get('extension_map', {})
                    self._extension_map_timestamp = cache_data.get('timestamp', 0.0)
                    
                    # Validate extension map is a dict
                    if not isinstance(self._extension_map, dict):
                        raise ValueError("Invalid extension map format")
                    
                    # Check if cache is still valid
                    current_time = time.time()
                    age_seconds = current_time - self._extension_map_timestamp
                    
                    if age_seconds < self._extension_map_ttl and self._extension_map:
                        age_days = age_seconds / (24 * 60 * 60)
                        logger.info(f"Loaded {len(self._extension_map)} extension mappings from cache (age: {age_days:.1f} days)")
                    else:
                        if self._extension_map:
                            age_days = age_seconds / (24 * 60 * 60)
                            logger.info(f"Extension map cache is stale (age: {age_days:.1f} days), will refresh on next fetch")
                        else:
                            logger.info("Extension map cache is empty, will fetch on next request")
                        self._extension_map = {}  # Clear stale/empty cache
                        self._extension_map_timestamp = 0.0
        except (json.JSONDecodeError, ValueError, IOError, OSError) as e:
            logger.warning(f"Failed to load extension map cache: {e}")
            self._extension_map = {}
            self._extension_map_timestamp = 0.0

    def _save_cached_extension_map(self) -> None:
        """Save extension map to persistent cache file."""
        try:
            cache_data = {
                'extension_map': self._extension_map,
                'timestamp': self._extension_map_timestamp
            }
            with open(self._cache_file, 'w') as f:
                json.dump(cache_data, f, indent=2)
        except (IOError, OSError) as e:
            logger.error(f"Failed to save extension map cache: {e}")

    def clear_extension_cache(self) -> None:
        """Clear the extension map cache and remove cache file."""
        self._extension_map = {}
        self._extension_map_timestamp = 0.0
        self._extension_fetch_failed = False
        try:
            if os.path.exists(self._cache_file):
                os.remove(self._cache_file)
                logger.info("Extension map cache cleared")
        except (IOError, OSError) as e:
            logger.error(f"Failed to remove cache file: {e}")

    def get_extension_map_info(self) -> Dict[str, Any]:
        """Get information about the current extension map cache."""
        current_time = time.time()
        age_seconds = current_time - self._extension_map_timestamp if self._extension_map_timestamp > 0 else 0
        ttl_remaining = max(0, self._extension_map_ttl - age_seconds)
        
        # Convert to more readable formats
        age_days = age_seconds / (24 * 60 * 60)
        ttl_remaining_days = ttl_remaining / (24 * 60 * 60)
        
        return {
            'count': len(self._extension_map),
            'age_seconds': age_seconds,
            'age_days': age_days,
            'ttl_remaining': ttl_remaining,
            'ttl_remaining_days': ttl_remaining_days,
            'is_valid': ttl_remaining > 0,
            'last_fetch_failed': self._extension_fetch_failed
        }

    def _fetch_extension_map(self, username: str, password: str) -> None:
        """Fetch extension-to-name mapping from MyPlate page."""
        current_time = time.time()
        
        # Check if cache is still valid
        if self._extension_map and (current_time - self._extension_map_timestamp) < self._extension_map_ttl:
            return
        
        # If previous fetch failed, don't retry every refresh (wait for TTL)
        if self._extension_fetch_failed and (current_time - self._extension_map_timestamp) < self._extension_map_ttl:
            return
        
        try:
            logger.debug(f"Fetching extension map from: {self.myplate_url}")
            resp = self.session.get(self.myplate_url, auth=(username, password), timeout=HTTP_TIMEOUT, verify=True)
            logger.debug(f"Response status: {resp.status_code}")
            if resp.status_code == 200:
                logger.debug("Parsing extension map...")
                self._parse_extension_map(resp.text)
                self._extension_map_timestamp = current_time
                self._extension_fetch_failed = False
                # Save to persistent cache
                self._save_cached_extension_map()
            else:
                logger.warning(f"HTTP error: {resp.status_code}")
                self._extension_fetch_failed = True
                self._extension_map_timestamp = current_time
        except (RequestException, Timeout, RequestsConnectionError) as e:
            if not self._extension_fetch_failed:
                logger.warning(f"Failed to fetch extension map: {e}")
                logger.debug("(Future errors suppressed - using fallback extension display)")
            self._extension_fetch_failed = True
            self._extension_map_timestamp = current_time
            # Continue with existing map or empty map
    
    def _parse_extension_map(self, html: str) -> None:
        """Parse MyPlate page to extract extension -> staff name mapping."""
        soup = BeautifulSoup(html, "lxml")
        new_map = {}
        try:
            self._parse_extension_map_from_soup(soup, new_map)
        finally:
            soup.decompose()

        if new_map:
            self._extension_map = new_map
            logger.info(f"Loaded {len(new_map)} extension mappings from MyPlate")
            items = list(new_map.items())[:5]
            for ext, name in items:
                logger.debug(f"  {ext} -> {name}")
            if len(new_map) > 5:
                logger.debug(f"  ... and {len(new_map) - 5} more")
        else:
            logger.warning("No extension mappings found in page content")

    def _parse_extension_map_from_soup(self, soup: BeautifulSoup, new_map: dict) -> None:
        # Look for tables with extension and name columns
        for table in soup.find_all("table"):
            for row in table.find_all("tr"):
                cells = [c.get_text(strip=True) for c in row.find_all(["td", "th"])]
                if len(cells) < 2:
                    continue
                
                # Skip header rows
                if any(h in cells[0].lower() for h in ["name", "extension", "ext"]):
                    continue
                
                # Look for patterns: [Name, Extension] pairs
                # Process cells in pairs
                for i in range(0, len(cells) - 1, 2):
                    if i + 1 < len(cells):
                        name = cells[i].strip()
                        extension_raw = cells[i + 1].strip()
                        
                        # Clean extension (remove &nbsp and other HTML entities)
                        extension = ''.join(c for c in extension_raw if c.isdigit())
                        
                        # Check if this looks like a valid extension (3-4 digits)
                        if extension.isdigit() and 3 <= len(extension) <= 4 and name:
                            # Only add if not already present (avoid duplicates)
                            if extension not in new_map:
                                new_map[extension] = name
                            # Also map softphone version (5XXX) for 3-digit extensions
                            if len(extension) == 3:
                                softphone_ext = f"5{extension}"
                                if softphone_ext not in new_map:
                                    new_map[softphone_ext] = name

    def fetch_staff_on_calls(self, username: str, password: str) -> Tuple[List[Tuple[str, str, str]], Optional[str]]:
        """
        Fetch staff on calls from status page.
        
        Returns:
            Tuple of (staff_data, error_message).
            staff_data is list of (name, extension, phone) tuples.
            error_message is None on success.
        """
        try:
            # Fetch extension map from MyPlate (cached)
            self._fetch_extension_map(username, password)
            
            resp = self.session.get(self.base_url, auth=(username, password), timeout=HTTP_TIMEOUT)
            
            if resp.status_code == 401:
                # Try simple form-based login (best-effort)
                login_url = self.base_url
                form_data = {"username": username, "user": username, "login": username, "password": password, "pass": password}
                resp = self.session.post(login_url, data=form_data, timeout=HTTP_TIMEOUT)

            if resp.status_code >= 400:
                return [], f"HTTP {resp.status_code}"

            parsed_calls = self._parse_staff_and_phones(resp.text)
            # Only log when call count changes
            if len(parsed_calls) != self._last_call_count:
                logger.info(f"Active calls: {self._last_call_count} → {len(parsed_calls)}")
                self._last_call_count = len(parsed_calls)
            return parsed_calls, None
        except (RequestException, Timeout, RequestsConnectionError) as e:
            logger.error(f"Request error: {e}")
            return [], str(e)

    def close(self) -> None:
        """Close HTTP session."""
        try:
            self.session.close()
        except Exception:
            pass

    def _parse_staff_and_phones(self, html: str) -> List[Tuple[str, str, str]]:
        """
        Parse the page to extract staff names, extensions, and phone numbers (CID) on active calls.
        
        Returns:
            List of (staff_name, extension, phone_number) tuples.
        """
        soup = BeautifulSoup(html, "lxml")
        try:
            return self._parse_staff_and_phones_from_soup(soup)
        finally:
            soup.decompose()

    def _parse_staff_and_phones_from_soup(self, soup: BeautifulSoup) -> List[Tuple[str, str, str]]:
        """Parse BeautifulSoup tree into staff/call tuples."""
        # Try to find table rows that look like active calls; grab name and CID columns
        results: List[Tuple[str, str, str]] = []
        
        tables = soup.find_all("table")
        
        for table_idx, table in enumerate(tables):
            rows = table.find_all("tr")
            
            for row_idx, row in enumerate(rows):
                cells = [c.get_text(strip=True) for c in row.find_all(["td", "th"])]
                if not cells or len(cells) < 3:
                    continue
                
                # Heuristic: expect columns like [Name, Extension, CID, ...]
                # Skip header rows
                if cells[0].lower() in {"name", "agent", "staff", "user"}:
                    continue
                
                # Skip internal extension-to-extension calls (empty staff, small CID numbers like 806)
                # These are typically extension 370 with 3-digit CIDs
                staff_col = cells[0]
                ext_col = cells[1] if len(cells) > 1 else ""
                cid_col = cells[2] if len(cells) > 2 else ""
                
                if not staff_col and ext_col and len(cid_col) < 10:
                    # Empty staff name with short CID - skip internal calls
                    continue
                
                staff_name = cells[0]
                extension = cells[1] if len(cells) > 1 else ""
                
                # Look up staff name from extension map if name is missing or looks wrong
                # Always try extension lookup for softphone extensions (starting with 5)
                if extension:
                    # First try direct extension lookup
                    if extension in self._extension_map:
                        staff_name = self._extension_map[extension]
                    # For softphone extensions (5XXX), try base extension (XXX)
                    elif extension.startswith('5') and len(extension) == 4:
                        base_ext = extension[1:]  # Remove the '5'
                        if base_ext in self._extension_map:
                            staff_name = self._extension_map[base_ext]
                        else:
                            staff_name = f"Softphone {extension}"
                    # For other extensions, only lookup if name is missing
                    elif not staff_name or staff_name.strip() == "" or staff_name.isdigit():
                        if extension in self._extension_map:
                            staff_name = self._extension_map[extension]
                        else:
                            staff_name = f"Extension {extension}"
                
                # Look for a phone number-like field (10 or 11 digits, no dashes in raw data)
                phone_number = ""
                for cell in cells[1:]:
                    # Check if cell looks like a phone number (10 or 11 digits)
                    digits_only = ''.join(c for c in cell if c.isdigit())
                    if len(digits_only) == 10:
                        phone_number = normalize_phone(digits_only)
                        break
                    elif len(digits_only) == 11 and digits_only.startswith('1'):
                        # Handle 11-digit numbers (1 + area code + number), strip leading 1
                        phone_number = normalize_phone(digits_only[1:])
                        break
                
                # Accept entries with phone number
                if phone_number:
                    if not staff_name or staff_name.strip() == "":
                        staff_name = f"Extension {extension}" if extension else "Unknown"
                    results.append((staff_name, extension, phone_number))
        
        # Deduplicate while preserving order
        seen = set()
        unique = []
        for item in results:
            if item not in seen:
                seen.add(item)
                unique.append(item)
        return unique
