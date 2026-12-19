"""Install the optional local Tika binary in the active project venv with SHA-256 verification."""

import sys
from hashlib import sha256
from pathlib import Path
from urllib.request import urlopen

URL = "https://repo.maven.apache.org/maven2/org/apache/tika/tika-app/3.4.0/tika-app-3.4.0.jar"
DIGEST = "c59db2203a85f3019f863ae2ece714d786d35f1c2e5852f9f0f7bf8382345857"


def main():
    if sys.prefix == sys.base_prefix:
        raise SystemExit("Ejecuta este script dentro del entorno virtual de Chamba.")
    path = Path(sys.prefix) / "tika-3.jar"
    if path.is_file() and sha256(path.read_bytes()).hexdigest() == DIGEST:
        return
    with urlopen(URL, timeout=90) as response:
        data = response.read()
    if sha256(data).hexdigest() != DIGEST:
        raise SystemExit("La descarga de Tika no coincide con la versión verificada.")
    with path.open("xb") as out:
        out.write(data)


if __name__ == "__main__":
    main()
