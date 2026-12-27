import os, sys
args = [a for a in sys.argv[1:] if not a.startswith("--target=")]
os.execv(sys.executable, [sys.executable, "-m", "ziglang", "c++", *args])
