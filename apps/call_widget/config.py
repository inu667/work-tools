"""Configuration constants for the Combined Call Widget v3.0"""

# Service and URLs
SERVICE_NAME = "combined_call_widget"
DEFAULT_URL = "http://asterisk.swcp.com/cgi-bin/status-d.cgi"
MYPLATE_URL = "https://staff.swcp.com/staff_pages_07/sched_07/mini-phone-ext.php"
SSH_HOSTNAME = "dobutsu.swcp.com"

# Timing Configuration
REFRESH_SECONDS = 3  # Active calls refresh interval
SSH_TIMEOUT = 15  # Default SSH connection timeout
SSH_LOOKUP_TIMEOUT = 3  # SSH lookup command timeout
SSH_BANNER_TIMEOUT = 30  # SSH banner timeout
HTTP_TIMEOUT = 15  # HTTP request timeout
IMAP_TIMEOUT = 10  # IMAP connection timeout
XMODUSER_TIMEOUT = 300  # x-mod-user command timeout

# Retry and Connection Management
MAX_AUTH_FAILURES = 3  # Maximum SSH authentication failures before stopping
MAX_CONNECTION_FAILURES = 10  # Maximum connection failures before pausing
MAX_MONITOR_FAILURES = 5  # Maximum monitor failures before pausing
RECONNECT_DELAY = 10  # Delay before reconnecting (seconds)
PAUSE_DELAY = 60  # Pause delay after multiple failures (seconds)
INCOMING_CALL_RETENTION = 60  # Incoming call retention time (seconds)

# Extension Map Cache
EXTENSION_CACHE_TTL_DAYS = 14  # Extension map cache TTL (days)
EXTENSION_CACHE_TTL_SECONDS = EXTENSION_CACHE_TTL_DAYS * 24 * 60 * 60

# IMAP Configuration
IMAP_HOST = "mail.swcp.com"
IMAP_PORT = 993
IMAP_DOMAIN = "@swcp.com"

# Phone Number Configuration
PHONE_REGEX = r'(\d{3}-\d{3}-\d{4})'  # Standard phone format regex
PHONE_DIGITS_ONLY = r'^\d{10}$'  # 10-digit phone number
EXTENSION_MIN_LENGTH = 3
EXTENSION_MAX_LENGTH = 4

# UI Configuration
WINDOW_WIDTH = 400
WINDOW_HEIGHT = 150
SETTINGS_WINDOW_WIDTH = 360
SETTINGS_WINDOW_HEIGHT = 140
SSH_CREDENTIALS_WINDOW_WIDTH = 320
SSH_CREDENTIALS_WINDOW_HEIGHT = 180
CREDENTIAL_STATUS_WINDOW_WIDTH = 450
CREDENTIAL_STATUS_WINDOW_HEIGHT = 300
CACHE_INFO_WINDOW_WIDTH = 400
CACHE_INFO_WINDOW_HEIGHT = 200
CLOOK_WINDOW_WIDTH = 700
CLOOK_WINDOW_HEIGHT = 500

# Logging Configuration
LOG_FORMAT = '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
LOG_DATE_FORMAT = '%Y-%m-%d %H:%M:%S'
LOG_LEVEL = "INFO"  # Can be: DEBUG, INFO, WARNING, ERROR, CRITICAL

# Validation
def validate_config() -> None:
    """Validate all configuration values at startup."""
    assert SSH_HOSTNAME, "SSH_HOSTNAME must be set"
    assert DEFAULT_URL.startswith(('http://', 'https://')), f"Invalid DEFAULT_URL: {DEFAULT_URL}"
    assert MYPLATE_URL.startswith(('http://', 'https://')), f"Invalid MYPLATE_URL: {MYPLATE_URL}"
    assert REFRESH_SECONDS > 0, "REFRESH_SECONDS must be positive"
    assert SSH_TIMEOUT > 0, "SSH_TIMEOUT must be positive"
    assert EXTENSION_CACHE_TTL_DAYS > 0, "EXTENSION_CACHE_TTL_DAYS must be positive"
    assert IMAP_PORT > 0, "IMAP_PORT must be positive"
