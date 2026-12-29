#!/usr/bin/env python3
"""Django's command-line utility for administrative tasks."""
import os
import sys


def main():
    # Never run the test suite with the local/production settings by accident.
    if len(sys.argv) > 1 and sys.argv[1] == "test":
        has_settings_arg = any(
            arg == "--settings" or arg.startswith("--settings=")
            for arg in sys.argv[2:]
        )
        if not has_settings_arg:
            os.environ["DJANGO_SETTINGS_MODULE"] = "mbsimenv.settings_test"
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'mbsimenv.settings_local')
    try:
        from django.core.management import execute_from_command_line
    except ImportError as exc:
        raise ImportError(
            "Couldn't import Django. Are you sure it's installed and "
            "available on your PYTHONPATH environment variable? Did you "
            "forget to activate a virtual environment?"
        ) from exc
    execute_from_command_line(sys.argv)


if __name__ == '__main__':
    main()
