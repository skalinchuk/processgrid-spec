"""Entry point for ``python -m pgspec``."""

import sys

from pgspec.cli import main

if __name__ == "__main__":
    sys.exit(main())
