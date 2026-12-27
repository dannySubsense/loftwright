import subprocess, os, json, ast, collections, re
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
root = os.environ.get("LOFTWRIGHT_UPSTREAM_DIR", str(REPO_ROOT / "upstream"))
all_data={}
for repo in sorted(os.listdir(root)):
 base=os.path.join(root,repo)
 files=[f for f in subprocess.check_output(["git","-C",base,"ls-files","-z"]).decode().split("\0") if f]
 dirs=collections.defaultdict(lambda:{"files":0,"lines":0,"imports":collections.Counter(),"members":[]})
 tests=[]
 for f in files:
  p=os.path.join(base,f)
  data=open(p,"rb").read()
  parts=f.split("/")
  if repo=="freecad.ship" and len(parts)>3 and parts[:2]==["freecad","ship"]:
   d="/".join(parts[:3])
  elif repo=="freecad.ship" and parts[:2]==["freecad","ship"]:
   d="freecad/ship"
  elif repo=="navaltoolbox-lib" and len(parts)>3 and parts[0] in ("rust","python"):
   d="/".join(parts[:3])
  elif len(parts)>2 and parts[0] in ("src","constant","docs"):
   d="/".join(parts[:2])
  elif len(parts)>1:
   d=parts[0]
  else: d="(root)"
  if repo=="shipshape" and len(parts)>3:
   d="/".join(parts[:3])
  try:
   s=data.decode("utf8")
  except UnicodeDecodeError:
   s=""
  n=len(s.splitlines())
  dirs[d]["files"]+=1
  dirs[d]["lines"]+=n
  dirs[d]["members"].append(f)
  if f.endswith((".py",".pyi",".FCMacro")):
   try: tree=ast.parse(s)
   except SyntaxError as e:
    print("syntax",repo,f,e); continue
   for node in ast.walk(tree):
    if isinstance(node,ast.Import):
     for a in node.names: dirs[d]["imports"][a.name.split(".")[0]]+=1
    elif isinstance(node,ast.ImportFrom):
     if node.level==0 and node.module: dirs[d]["imports"][node.module.split(".")[0]]+=1
    elif isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)) and node.name.startswith("test"):
     tests.append({"file":f,"line":node.lineno,"name":node.name})
  if f.endswith(".rs"):
   lines=s.splitlines()
   for i,l in enumerate(lines):
    if re.search(r"#\[(?:\w+::)?test\b",l):
     for j in range(i+1,min(i+8,len(lines))):
      m=re.search(r"fn\s+(\w+)",lines[j])
      if m:
       tests.append({"file":f,"line":j+1,"name":m.group(1)});break
 all_data[repo]={"directories":{k:{**v,"imports":dict(v["imports"].most_common())} for k,v in sorted(dirs.items())},"tests":tests}
json.dump(all_data,open(HERE / "subsystem-inventory.json","w"),indent=1)
