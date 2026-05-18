"""
PyInstaller entry point for the Transcriber backend.
Runs as a top-level script (not inside the 'api' package),
so we bootstrap sys.path and then call api.server.main().
"""
import sys
import os

# When frozen, _MEIPASS is the unpacked bundle directory.
# Add it to sys.path so 'api' and 'src' packages are importable.
bundle_dir = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
if bundle_dir not in sys.path:
    sys.path.insert(0, bundle_dir)

from api.server import main

if __name__ == "__main__":
    main()
