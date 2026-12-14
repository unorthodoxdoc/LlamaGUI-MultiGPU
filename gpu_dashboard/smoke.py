import multi_gpu as m
import urllib.request as http, json, time, subprocess, os, sys
from pathlib import Path
import tempfile
from dashboard import Dashboard
temp=tempfile.TemporaryDirectory()
dash=Dashboard("integration-test")
held=[]
workers=[(str(i),"GPU-"+str(i),"Test GPU",m.reserve(5340,held),m.reserve(9941,held)) for i in range(2)]
workers[1]=("1","Arc-A750","Intel Arc A750",*workers[1][3:])
m.probe=lambda: m.arc_device("  Vulkan0: AMD Radeon Graphics\n  Vulkan2: Intel(R) Arc(TM) A750 Graphics (8192 MiB)")
assert m.probe()=="Vulkan2"
try: m.arc_device("Vulkan0: AMD Radeon Graphics")
except RuntimeError: pass
else: raise AssertionError("wrong GPU")
procs=[]
def request(port,path,data=None):
    url=f"http://127.0.0.1:{port}"
    req=http.Request(url+path,data=data,headers={"Origin":url,"Content-Type":"application/json"})
    return http.urlopen(req,timeout=4).read()
try:
    for gpu in workers:
        folder=Path(temp.name).resolve()/gpu[1]
        m.build(folder,gpu,workers,"test",dash.origin)
        for f in ("app","flag-core"):
            subprocess.run(["node","--check",folder/f"ui/js/{f}.js"],check=True)
        subprocess.run(["node","-e",f"""global.window={{}};require('./ui/js/flag-core.js');
const c=window.LlamaGui.flagCore;c.replaceFlagValues({{port:8000,main_gpu:1}});
c.patchFlagValues({{port:1234}});if(c.getFlagValues().port!=={gpu[4]}||c.getFlagValues().main_gpu!==0||c.getFlagValues().device!=="{'Vulkan2' if gpu[1]=='Arc-A750' else 'CUDA0'}")throw Error('pin failed');"""],cwd=folder,check=True)
    dash.start(workers,[f"http://127.0.0.1:{w[3]}/" for w in workers],m.vulkan_dir())
    assert b"GPU dashboard" in http.urlopen(dash.url).read()
    assert len(json.load(http.urlopen(dash.url+"workers")))==2
    assert b"postMessage" in http.urlopen(dash.url+"dashboard.js").read()
    for s in held:s.close()
    for i,uid,name,port,api in workers:
        p=subprocess.Popen([sys.executable,"server.py"],cwd=Path(temp.name)/uid,env=dict(os.environ,LLAMA_GUI_PORT=str(port),LLAMA_GUI_HOST=m.HOST,CUDA_VISIBLE_DEVICES=uid))
        procs.append((p,port))
    for p,port in procs:
        for _ in range(40):
            if p.poll() is not None: raise Exception("worker exited")
            try: page=request(port,"/"); break
            except OSError: time.sleep(.1)
        assert f"API {next(w[4] for w in workers if w[3]==port)}".encode() in page
        assert not json.loads(request(port,"/api/status"))["running"]
        try:
            request(port,"/api/launch",b'{"tool":"llama-server","args":["--port","1234"]}')
            raise AssertionError("conflicting port not blocked")
        except http.HTTPError as exc:
            assert exc.code==400 and b"This GPU uses" in exc.read()
        print("OK",port)
    for p,port in procs:
        request(port,"/api/shutdown",b"{}")
        assert p.wait(timeout=6)==0
        print("Stopped",port)
finally:
    dash.close()
    for p,port in procs:
        if p.poll() is None:p.terminate()
    temp.cleanup()
