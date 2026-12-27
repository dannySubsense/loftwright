import subprocess, os, re, json, hashlib, collections
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
root = os.environ.get("LOFTWRIGHT_UPSTREAM_DIR", str(REPO_ROOT / "upstream"))
pat = re.compile(r"licen[cs]|copyright|SPDX|\b(?:L?GPL|AGPL|MIT|Apache|BSD|CC[- ]BY|CC0)\b|all rights reserved|creative commons|third[- ]party|permission", re.I)
result = {}
for repo in sorted(os.listdir(root)):
    base = os.path.join(root, repo)
    files = subprocess.check_output(["git", "-C", base, "ls-files", "-z"]).decode().split("\0")
    entries = []
    for f in filter(None, files):
        p = os.path.join(base, f)
        data = open(p, "rb").read()
        e = {"path": f, "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}
        try:
            text = data.decode("utf-8")
            if b"\0" in data:
                raise UnicodeDecodeError("utf8", data, 0, 1, "binary")
            e["binary"] = False
        except UnicodeDecodeError:
            text = None
            e["binary"] = True
        if text is not None and f != "LICENSE":
            hits = []
            for i, line in enumerate(text.splitlines(), 1):
                if pat.search(line):
                    hits.append({"line": i, "text": line.strip()[:300]})
            e["license_mentions"] = hits
        entries.append(e)
    result[repo] = entries
with open(HERE / "file-license-scan.json", "w") as fh:
    json.dump(result, fh, indent=1, ensure_ascii=False)
