"""A stand-in for Modal's command line: it writes the arguments it was given, a
JSON list a line, to the file that ``FAKE_CLI_LOG`` names, and prints what
``FAKE_CLI_PRINTS`` holds. With ``FAKE_CLI_FAILS`` set, it says something that
names a workspace and exits with 3. Not a test module."""

import json
import os
import sys
from pathlib import Path

if __name__ == "__main__":
    with Path(os.environ["FAKE_CLI_LOG"]).open("a", encoding="utf-8") as log:
        log.write(json.dumps(sys.argv[1:]) + "\n")
    if os.environ.get("FAKE_CLI_FAILS"):
        sys.stderr.write("someone--slm-ocr.modal.run is not yours\n")
        sys.exit(3)
    sys.stdout.write(os.environ.get("FAKE_CLI_PRINTS", ""))
