#!/usr/bin/env python3
"""
Main entry point for ros2top
"""

import sys
import argparse
from . import __version__
from .node_monitor import NodeMonitor
from .tui.app import run_app


def show_error_message(message: str) -> None:
    """Print an error message to stderr."""
    print(f"ros2top: {message}", file=sys.stderr)


def create_argument_parser():
    """Create command line argument parser"""
    parser = argparse.ArgumentParser(
    description='Real-time monitor for ROS2 nodes showing CPU, RAM, and GPU usage',
    formatter_class=argparse.RawDescriptionHelpFormatter,
    epilog="""
Examples:
    ros2top                    # Run with default settings
    ros2top --refresh 2        # Refresh every 2 seconds
    sudo ros2top               # Also inspect/kill root-owned container nodes

    Controls:
    q       - Quit
    r       - Force refresh node list
    p       - Pause / resume
    k       - Kill selected process
    c/m/g   - Sort by CPU / RAM / GPU
    n/P     - Sort by name / PID
    v       - Group nodes by container (Enter on a group collapses it)
    +/-     - Faster / slower refresh
    """
    )

    parser.add_argument(
        '--refresh', '-r',
        type=float,
        default=1.0,
        help='Refresh interval in seconds (default: 1.0)'
    )

    parser.add_argument(
        '--version', '-v',
        action='version',
        version=f'%(prog)s {__version__}'
    )

    return parser


def check_requirements():
    """Check if required dependencies are available"""
    try:
        import psutil  # noqa: F401
    except ImportError:
        show_error_message("psutil is required but not installed. Run: pip install psutil")
        return False

    try:
        import textual  # noqa: F401
    except ImportError:
        show_error_message("textual is required but not installed. Run: pip install textual")
        return False

    return True


def main():
    """Main entry point"""
    parser = create_argument_parser()
    args = parser.parse_args()

    # Check requirements
    if not check_requirements():
        sys.exit(1)

    # Validate arguments
    if args.refresh <= 0:
        show_error_message("Refresh interval must be positive")
        sys.exit(1)

    # Create node monitor
    try:
        monitor = NodeMonitor(refresh_interval=args.refresh)
    except Exception as e:
        show_error_message(f"Failed to initialize node monitor: {e}")
        sys.exit(1)

    # Run UI
    try:
        success = run_app(monitor, interval=args.refresh)
        if not success:
            sys.exit(1)
    except KeyboardInterrupt:
        print("\nGoodbye!")
    except Exception as e:
        show_error_message(f"Unexpected error: {e}")
        sys.exit(1)
    finally:
        if hasattr(monitor, 'cleanup'):
            monitor.cleanup()


if __name__ == '__main__':
    main()
