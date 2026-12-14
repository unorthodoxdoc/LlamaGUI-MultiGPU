"""Multi-GPU sidecar for Llama GUI 4ef4892. Python 3.9+."""
from dashboard import Dashboard
import csv, json, os, re, shutil, socket, subprocess, sys, time, webbrowser
from pathlib import Path
from urllib.parse import urlencode

ROOT = Path(os.environ.get("LLAMA_GUI_ROOT", Path.home() / "LLama-GUI")).resolve()
HOME = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "LlamaGPU"
HOST = "127.0.0.1"

def cards():
    if not shutil.which("nvidia-smi"):
        return []
    lines = subprocess.check_output(["nvidia-smi", "--query-gpu=index,uuid,name",
        "--format=csv,noheader"], text=True).splitlines()
    result = list(csv.reader(lines, skipinitialspace=True))
    if not result or any(not i.isdigit() or not re.fullmatch(r"GPU-[0-9a-fA-F-]+", u)
                         for i,u,n in result):
        raise RuntimeError("No usable NVIDIA cards reported by nvidia-smi.")
    return result


import hashlib, tempfile, urllib.request, zipfile

def vulkan_dir():
    base = Path(os.environ.get("LLAMA_VULKAN_DIR", HOME/"Vulkan"))
    if not base.is_absolute():
        raise ValueError("Use an absolute Vulkan backend path.")
    return base

API = "https://api.github.com/repos/ggml-org/llama.cpp/releases"
DOWNLOAD = "https://github.com/ggml-org/llama.cpp/releases/download/"

def resolve_vulkan():
    import urllib.error
    cfg = json.loads((ROOT/"config.json").read_text(encoding="utf-8-sig"))
    todo = ["latest", "?per_page=12"]
    installed = str(cfg.get("tag",""))
    if re.fullmatch(r"b\d+",installed):
        todo.insert(0,"tags/"+installed)
    seen = set()
    while todo:
        key = todo.pop(0)
        if key in seen:
            continue
        seen.add(key)
        try:
            with urllib.request.urlopen(API+("" if key.startswith("?") else "/")+key,timeout=25) as response:
                data = json.load(response)
        except urllib.error.HTTPError as exc:
            if exc.code==404:
                continue
            raise
        for rel in data if isinstance(data,list) else [data]:
            if rel.get("draft"):
                continue
            for asset in rel.get("assets",[]):
                name = asset.get("name","")
                url = asset.get("browser_download_url","")
                if not re.fullmatch(r"llama-[a-zA-Z0-9._-]+-bin-win-vulkan-x64\.zip",name):
                    continue
                if not re.fullmatch(re.escape(DOWNLOAD)+r"[a-zA-Z0-9][a-zA-Z0-9._-]*/"+re.escape(name),url):
                    continue
                if re.fullmatch(r"sha256:[0-9a-f]{64}",asset.get("digest") or ""):
                    print("Downloading",name,flush=True)
                    return name,url,asset["digest"]
            if key=="latest":
                match=re.search(r"Nightly build[^\n]*?/releases/tag/(b\d+)\b",rel.get("body") or "",re.I)
                if match:
                    todo.insert(0,"tags/"+match[1])
    raise RuntimeError("No Windows x64 Vulkan ZIP with a SHA-256 digest found. See README.txt for manual setup.")

def install_vulkan():
    target = vulkan_dir()
    if target.is_dir() and not any(target.iterdir()):
        target.rmdir()
    if target.exists():
        raise RuntimeError(f"Check existing Vulkan files in {target}. Expected llama-server.exe.")
    target.parent.mkdir(parents=True,exist_ok=True)
    name,url,expected = resolve_vulkan()
    with tempfile.TemporaryDirectory(dir=target.parent) as td:
        archive = Path(td)/name
        digest = hashlib.sha256()
        with urllib.request.urlopen(url,timeout=90) as src, archive.open("wb") as out:
            while chunk:=src.read(1048576):
                digest.update(chunk)
                out.write(chunk)
        if "sha256:"+digest.hexdigest()!=expected:
            raise ValueError("Vulkan download checksum failed")
        with zipfile.ZipFile(archive) as z:
            z.extractall(Path(td)/"files")
        exe, = (Path(td)/"files").rglob("llama-server.exe")
        exe.parent.rename(target)

def arc_device(output):
    hits = re.findall(r"^\s*(Vulkan\d+):[^\r\n]*Intel[^\r\n]*Arc[^\r\n]*\bA750\b",output,re.I|re.M)
    if len(hits)!=1:
        raise RuntimeError("Expected exactly one Intel Arc A750 in --list-devices.\n"+output[-750:])
    return hits[0]

def probe():
    folder = vulkan_dir()
    text = subprocess.check_output([str(folder/"llama-server.exe"),"--list-devices"],
        cwd=folder,stderr=subprocess.STDOUT,text=True,errors="replace",timeout=35)
    return arc_device(text)

def choose(devices):
    import tkinter as tk
    from tkinter import ttk, messagebox
    root=tk.Tk()
    root.title("Llama GUI   /   Select graphics cards")
    frame=ttk.Frame(root,padding=22)
    frame.pack()
    ttk.Label(frame,text="Choose your GPUs",font=("Segoe UI",16,"bold")).grid(row=0,column=0,columnspan=4,sticky="w")
    for col,label in enumerate(["Graphics card","Backend","GUI port","API port"]):
        ttk.Label(frame,text=label).grid(row=1,column=col,sticky="w",pady=10)
    settings=HOME/"selection.json"
    saved=json.loads(settings.read_text()) if settings.exists() else {}
    rows=[]
    result=[]
    for k,(i,uid,name) in enumerate(devices,2):
        pref=saved.get(uid,{})
        use=tk.BooleanVar(value=pref.get("use",uid!="Arc-A750"))
        gui=tk.StringVar(value=pref.get("gui",5340+int(i)))
        api=tk.StringVar(value=pref.get("api",9941+int(i)))
        ttk.Checkbutton(frame,text=name,variable=use).grid(row=k,column=0,sticky="w",pady=6,padx=(0,15))
        ttk.Label(frame,text="Vulkan" if uid=="Arc-A750" else "CUDA").grid(row=k,column=1,sticky="w",padx=(0,16))
        for col,var in enumerate((gui,api),2):
            ttk.Entry(frame,width=8,textvariable=var).grid(row=k,column=col,padx=(0,10))
        rows.append((i,uid,name,use,gui,api))
    status=tk.StringVar(value="Busy ports are skipped. The first Arc launch may require a Vulkan download.")
    ttk.Label(frame,textvariable=status).grid(row=2+len(rows),column=0,columnspan=4,pady=14,sticky="w")
    def start():
        selected=[]
        prefs={}
        try:
            for i,uid,name,use,g,a in rows:
                gui,api=int(g.get()),int(a.get())
                if not all(1024<=p<=65436 for p in (gui,api)):
                    raise ValueError("Choose starting ports from 1024 to 65436.")
                prefs[uid]=dict(use=use.get(),gui=gui,api=api)
                if use.get():
                    selected.append((i,uid,name,gui,api))
            if not selected:
                raise ValueError("Select at least one GPU.")
            if prefs["Arc-A750"]["use"]:
                if not (vulkan_dir()/"llama-server.exe").is_file():
                    if not messagebox.askyesno("Install Vulkan","Download the official llama.cpp Windows Vulkan build from GitHub to "+str(vulkan_dir())+"?"):
                        return
                    status.set("Downloading and checking Vulkan. Please wait...")
                    root.update_idletasks()
                    install_vulkan()
                status.set("Checking the Arc A750 device ID...")
                root.update_idletasks()
                print("Arc A750 detected as",probe())
            settings.write_text(json.dumps(prefs,indent=2))
        except Exception as e:
            print(e,file=sys.stderr)
            status.set("Check the selected cards and ports, then try again.")
            messagebox.showerror("GPU setup",str(e)+"\nSee README.txt for manual Vulkan setup.")
            return
        result.extend(selected)
        root.destroy()
    ttk.Button(frame,text="Launch selected",command=start).grid(row=3+len(rows),column=2,columnspan=2,sticky="e")
    if "--test-picker" in sys.argv:
        root.after(150,root.destroy)
    root.mainloop()
    return result

def reserve(start, held):
    for port in range(start, start+100):
        s = socket.socket()
        try:
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            s.bind((HOST, port))
            held.append(s)
            return port
        except OSError:
            s.close()
    raise RuntimeError("No free ports near " + str(start))

def edit(path, before, after, count=1):
    data = path.read_text(encoding="utf-8")
    if data.count(before) != count:
        raise RuntimeError(f"Incompatible Llama GUI version in {path.name}. Expected {before!r}")
    path.write_text(data.replace(before, after), encoding="utf-8")

def build(folder, gpu, workers, token, origin=None):
    i, uid, name, gui, api = gpu
    folder.mkdir(parents=True, exist_ok=True)
    for sub in ("backend","ui","assets"):
        shutil.copytree(ROOT/sub, folder/sub, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    for f in ("server.py","Llama-GUI Logo.png","LICENSE"):
        shutil.copy2(ROOT/f, folder/f)
    if not (folder/"config.json").exists():
        shutil.copy2(ROOT/"config.json", folder/"config.json")
    if not (folder/"presets").exists():
        shutil.copytree(ROOT/"presets", folder/"presets")
    cfg = json.loads((folder/"config.json").read_text(encoding="utf-8-sig"))
    device = "CUDA0"
    if uid=="Arc-A750":
        device=probe()
        cfg.update(backend="custom",custom_backend_dirs={"custom":str(vulkan_dir())})
        cfg.pop("official_install",None)
        cfg.pop("tag",None)
        (folder/"config.json").write_text(json.dumps(cfg,indent=2),encoding="utf-8")
    elif not cfg.get("backend","").lower().startswith("cuda"):
        raise RuntimeError("Select an NVIDIA CUDA build in the original GUI first.")
    config = folder/"backend/config.py"
    for key, sub in [("LLAMA_DIR","llama"),("MODELS_DIR","models")]:
        edit(config, f'{key} = ROOT_DIR / "{sub}"', f'{key} = Path({str(ROOT/sub)!r})')
    edit(config, "LLAMA_PORT = 9931", f"LLAMA_PORT = {api}")
    app = folder/"backend/app.py"
    # Never install over shared CUDA binaries while another worker is using them.
    edit(app, '    .add("POST", "/api/install", install_routes.start_install)',
         '    .add("POST", "/api/install", lambda req,res,ctx: res.error("Install in the original GUI",403))')
    edit(app, '    .add("POST", "/api/update", install_routes.start_update)',
         '    .add("POST", "/api/update", lambda req,res,ctx: res.error("Update in the original GUI",403))')
    js = folder/"ui/js"
    core = js/"flag-core.js"
    pins = json.dumps(dict(port=api, main_gpu=0, split_mode="none", device=device, metrics=True, host=HOST))
    edit(core, "let flagValues = {};", "const gpuPins = "+pins+";\n    let flagValues = {...gpuPins};")
    for fn in ("replaceFlagValues(values)", "patchFlagValues(patch)"):
        raw = core.read_text(encoding="utf-8")
        start = raw.index("function "+fn)
        pos = raw.index("return flagValues;", start)
        core.write_text(raw[:pos]+"Object.assign(flagValues, gpuPins);\n        "+raw[pos:],encoding="utf-8")
    edit(core, "...normalizeSpeculativeFlagValues(values),", "...normalizeSpeculativeFlagValues(values),\n            ...gpuPins,")
    edit(core, "? launchState.flags\n            : {};", "? {...launchState.flags, ...gpuPins}\n            : {...gpuPins};")
    # Guard against stale presets and direct launch requests.
    routes = folder/"backend/routes/process.py"
    edit(routes,"    result = process_manager.launch_process(",f'''    flat = process_manager.flatten_launch_args(args)
    if tool in ("llama-server","llama-cli"):
        if any(a.startswith(("--device=", "-dev=")) or (a in ("-dev","--device") and flat[k+1:k+2]!=["{device}"]) for k,a in enumerate(flat)):
            response.error("Select {device} for this GPU",400)
            return
        if not any(a in ("-dev","--device") for a in flat):
            args = [*args, ["-dev", "{device}"]]
    if tool == "llama-server":
        if any(a.startswith(("--port=", "--host=")) for a in flat):
            response.error("Use separate host and port arguments", 400)
            return
        for flag, target in (("--port", "{api}"), ("--host", "127.0.0.1")):
            if any(flat[k+1:k+2] != [target] for k,a in enumerate(flat) if a == flag):
                response.error("This GPU uses 127.0.0.1:{api}", 400)
                return
            if flag not in flat:
                args = [*args, [flag, target]]
    result = process_manager.launch_process(''')
    nav = '<nav class="sidebar-nav" aria-label="Workspace">'
    links = [f'<div class="nav-section-label">GPU {i} &middot; API {api}</div>']
    edit(folder/"ui/index.html",nav,nav+"\n"+"\n".join(links))
    edit(js/"app.js","    await loadStartupPresetFromUrl();",f'''    window.name = "llamagpu{i}";
    document.title = "GPU {i} | " + document.title;
    if (!initStatus?.running && getStartupPresetName() && new URLSearchParams(location.search).get("gpuStart") === "{token}") {{
        const gpuPreset = getStartupPresetName();
        history.replaceState(null, "", location.pathname);
        const result = await loadPreset(gpuPreset);
        if (result?.ok && result.data.tool === "llama-server" && !result.warnings.length) await launchLlama();
        else showToast("Check startup preset before launching.", "warning");
    }} else await loadStartupPresetFromUrl();''')

    if origin:
        bridge = Path(__file__).with_name("bridge.js").read_text(encoding="utf-8")
        with (js/"app.js").open("a",encoding="utf-8") as out:
            out.write("\n;" + bridge.replace("__DASHBOARD__",origin))

def run():
    import secrets
    devices = cards()
    devices.append((str(max((int(x[0]) for x in devices),default=-1)+1),"Arc-A750","Intel Arc A750"))
    HOME.mkdir(parents=True,exist_ok=True)
    import msvcrt
    lock = open(HOME/"launcher.lock","a+b")
    try:
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        raise SystemExit("Close the old launcher using Shutdown in each worker before starting the dashboard.")
    token = secrets.token_urlsafe()
    if "--check" in sys.argv:
        devices=[(*d,5340+int(d[0]),9941+int(d[0])) for d in devices if d[1]!="Arc-A750" or (vulkan_dir()/"llama-server.exe").exists()]
    else:
        devices=choose(devices)
        if not devices: return
    dashboard = Dashboard(secrets.token_urlsafe())
    held, workers, children = [], [], []
    try:
        for i,uid,name,g,a in devices:
            workers.append((i,uid,name,reserve(g,held),reserve(a,held)))
        for gpu in workers:
            build(HOME/gpu[1],gpu,workers,token,dashboard.origin)
        if "--check" in sys.argv:
            print("Build passed",len(devices),"GPU(s)")
            return
        for s in held: s.close()
        for i,uid,name,gui,api in workers:
            env = dict(os.environ, CUDA_VISIBLE_DEVICES="" if uid=="Arc-A750" else uid, LLAMA_GUI_HOST=HOST,
                       LLAMA_GUI_PORT=str(gui), PYTHONUNBUFFERED="1")
            folder = HOME/uid
            url = f"http://{HOST}:{gui}/"
            preset = os.environ.get("GPU"+i+"_PRESET","").strip()
            if preset:
                url += "?"+urlencode(dict(preset=preset,gpuStart=token))
            print(f"GPU {i} {name}    http://{HOST}:{gui}/    API {api}",flush=True)
            child = subprocess.Popen([sys.executable,"server.py"],cwd=folder,env=env)
            children.append((child,url,gui))
        for child,url,gui in children:
            for _ in range(150):
                if child.poll() is not None: raise RuntimeError("GUI exited before startup")
                try:
                    with socket.create_connection((HOST,gui),timeout=.25): pass
                    break
                except OSError: time.sleep(.1)
            else: raise RuntimeError("Startup timed out")
        dashboard.start(workers,[url for _,url,_ in children],vulkan_dir())
        print("Dashboard", dashboard.url, flush=True)
        if "--no-browser" not in sys.argv:
            webbrowser.open_new_tab(dashboard.url)
        while any(p.poll() is None for p,_,_ in children): time.sleep(.5)
    except KeyboardInterrupt:
        print("Closing GPU windows")
    finally:
        dashboard.close()
        for s in held: s.close()
        # On Ctrl+C Windows also signals the attached GUI consoles.
        for p,_,_ in children:
            if p.poll() is None:
                try: p.wait(timeout=6)
                except subprocess.TimeoutExpired:
                    print("GUI still running. Use its shutdown control to close safely.", file=sys.stderr)
                    p.wait()

if __name__ == "__main__":
    run()
