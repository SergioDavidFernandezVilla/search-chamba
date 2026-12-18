"""Windows stdio entry point for clients launched outside the repository."""
from pathlib import Path
import sys


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from backend.mcp_server import main

    sys.argv = [sys.argv[0], "--evaluations"]
    main()
