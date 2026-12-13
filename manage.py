#!/usr/bin/env python
"""Django command-line entry point for Chatvocate."""

import os
import sys


def main():
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "backend.config.settings")
    # `runserver` is this project's local development mode. It must serve the
    # built React assets and PDF, even if the shell inherited DJANGO_DEBUG=0.
    if "runserver" in sys.argv:
        os.environ["DJANGO_DEBUG"] = "1"

    # In restricted Windows terminals, checking the console VT registry value
    # can raise PermissionError. Fall back to plain output instead of aborting.
    try:
        from django.core.management import color

        original_supports_color = color.supports_color

        def supports_color_without_registry_error():
            try:
                return original_supports_color()
            except PermissionError:
                return False

        color.supports_color = supports_color_without_registry_error
    except ImportError:
        pass

    from django.core.management import execute_from_command_line

    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
