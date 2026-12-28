"""支持通过 `python -m spec2board ...` 直接运行命令行工具。"""

import sys

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
