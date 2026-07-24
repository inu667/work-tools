"""Main entry point for the Combined Call Widget v3.0"""
import sys

from logger_config import setup_logging
from config import validate_config

# Setup logging first
setup_logging()

# Validate configuration
try:
    validate_config()
except AssertionError as e:
    print(f"Configuration error: {e}", file=sys.stderr)
    sys.exit(1)

from combined_widget import CombinedCallWidget


def main() -> None:
    """Main entry point for the application."""
    try:
        app = CombinedCallWidget()
        app.run()
    except KeyboardInterrupt:
        print("\nShutdown requested...exiting")
        sys.exit(0)
    except Exception as e:
        print(f"Fatal error: {e}", file=sys.stderr)
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
