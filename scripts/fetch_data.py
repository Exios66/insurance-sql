"""Download the raw data listed in data/manifest.csv and verify each file's SHA-256.

A file that is already present is re-hashed, not re-downloaded. Any mismatch stops
the build: the models only ever run on the exact bytes the results were produced from.
"""
import csv
import hashlib
import pathlib
import sys
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]


def sha256(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    with (ROOT / "data" / "manifest.csv").open(newline="") as f:
        rows = list(csv.DictReader(f))
    for row in rows:
        path = ROOT / row["path"]
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            print(f"downloading {row['name']} ...")
            tmp = path.with_suffix(path.suffix + ".part")
            urllib.request.urlretrieve(row["url"], tmp)
            tmp.replace(path)
        digest = sha256(path)
        if digest != row["sha256"]:
            print(f"SHA-256 mismatch for {path}:\n  expected {row['sha256']}\n  got      {digest}", file=sys.stderr)
            return 1
        print(f"ok  {row['name']}  {digest[:12]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
