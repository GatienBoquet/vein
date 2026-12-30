"""Seven coding agents on the same everyday actions, against the same scripted model. Every run is
checked, starts from a fresh copy of its folder and home, and the agents take turns in random order."""
import json, os, pty, random, re, select, shutil, signal, statistics as st, struct, fcntl, termios, subprocess, sys, time
B=os.path.dirname(os.path.abspath(__file__)); W=os.path.dirname(B); R=f"{W}/rivals/node_modules"; T=f"{B}/tmp7"; P=f"{T}/tree"; DIR=f"{T}/w"; HOME=f"{T}/home"
U="http://127.0.0.1:8096"; IDS=["script","read","write","edit","search","none","task","long"]
PI=["node",f"{W}/pi-ref/node_modules/@earendil-works/pi-coding-agent/dist/bundle/cli.js"]; VEIN=f"{W}/vein/vein"; PB=f"{W}/rival/pi-blood-bin"; FX=f"{W}/fx/bin/fx"
OC=f"{R}/opencode-ai/bin/opencode.exe"; CX=f"{R}/@openai/codex-linux-x64/vendor/x86_64-unknown-linux-musl/bin/codex"; CC=f"{R}/.bin/claude"; CR=f"{R}/@charmland/crush/bin/crush"
CX_ALL=["--skip-git-repo-check","--dangerously-bypass-approvals-and-sandbox"]
# name: (program, one prompt, one prompt that goes on, full screen)
A={
"piblood":([PB],lambda a:[PB,"-p","--provider","mock","--model","act-"+a,"go"],lambda a:[PB,"-p","-c","--provider","mock","--model","act-"+a,"go"],[PB,"--provider","mock","--model","act-none"]),
"vein":([VEIN],lambda a:[VEIN,"-p","--model","act-"+a,"go"],lambda a:[VEIN,"-p","-c","--model","act-"+a,"go"],[VEIN,"--model","act-none"]),
"fx":([FX],lambda a:[FX,"ask","--full-access","--provider","mock","--model","act-"+a,"go"],lambda a:[FX,"ask","--full-access","--provider","mock","--model","act-"+a,"--resume","last","go"],[FX,"--full-access","--model","act-none"]),
"pi":(PI,lambda a:PI+["-p","--provider","mock","--model","act-"+a,"go"],lambda a:PI+["-p","-c","--provider","mock","--model","act-"+a,"go"],PI+["--provider","mock","--model","act-none"]),
"codex":([CX],lambda a:[CX,"exec",*CX_ALL,"-m","act-"+a,"go"],lambda a:[CX,"exec","resume","--last",*CX_ALL,"-m","act-"+a,"go"],[CX,"--dangerously-bypass-approvals-and-sandbox","-m","act-none"]),
"claude":([CC],lambda a:[CC,"-p","--dangerously-skip-permissions","--model","act-"+a,"go"],lambda a:[CC,"-p","-c","--dangerously-skip-permissions","--model","act-"+a,"go"],[CC,"--model","act-none"]),
"opencode":([OC],lambda a:[OC,"run","--auto","-m","mock/act-"+a,"go"],lambda a:[OC,"run","-c","--auto","-m","mock/act-"+a,"go"],[OC,"-m","mock/act-none"]),
"crush":([CR],lambda a:[CR,"run","--quiet","-m","mock/act-"+a,"go"],lambda a:[CR,"run","-C","--quiet","-m","mock/act-"+a,"go"],[CR]),
}
WHO=(os.environ.get("WHO") or ",".join(A)).split(",")
ENV={"PATH":os.environ["PATH"],"HOME":HOME,"LANG":"C.UTF-8","TERM":"xterm-256color","COLORTERM":"truecolor","OPENAI_API_KEY":"x","OPENAI_BASE_URL":U+"/v1","ANTHROPIC_API_KEY":"sk-ant-x","ANTHROPIC_BASE_URL":U,
"CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC":"1","DISABLE_AUTOUPDATER":"1","IS_SANDBOX":"1","CRUSH_DISABLE_METRICS":"1","CRUSH_DISABLE_PROVIDER_AUTO_UPDATE":"1","OPENCODE_DISABLE_AUTOUPDATE":"1","OPENCODE_DISABLE_MODELS_FETCH":"1","FX_AUTO_UPGRADE":"0","PI_OFFLINE":"1"}
def put(path,data):
    os.makedirs(os.path.dirname(path),exist_ok=True); open(path,"w").write(data if isinstance(data,str) else json.dumps(data))
shutil.rmtree(T,ignore_errors=True); os.makedirs(f"{P}/src/m")
put(f"{P}/script.py","print('total', sum(range(1000)))\n")
put(f"{P}/src/big.py","".join(f"def f{i}(x):\n    return {777 if i==100 else i} * x\n\n" for i in range(1,131)))
for i in range(300): put(f"{P}/src/m/file{i}.py","".join(f"# line {n}\n" for n in range(1,101))+("needle_here = 1\n" if i==250 else ""))
def home(w): return f"{T}/homes/{w}"
for w in A: os.makedirs(home(w))
put(home("pi")+"/.pi/agent/models.json",{"providers":{"mock":{"baseUrl":U+"/v1","api":"openai-completions","apiKey":"x","models":[{"id":"act-"+i} for i in IDS]}}})
put(home("piblood")+"/.pi-blood/models.json",{"providers":{"mock":{"baseUrl":U+"/v1","api":"openai-completions","apiKey":"x","models":[{"id":"act-"+i} for i in IDS]}}})
put(home("fx")+"/.fx/settings.json",{"providers":{"mock":{"protocol":"openai-chat-completions","base_url":U+"/v1","auth":{"type":"none"}}},"provider":"mock","models":{"mock":"act-none"}})
put(home("opencode")+"/.config/opencode/opencode.json",{"autoupdate":False,"share":"disabled","model":"mock/act-none","provider":{"mock":{"npm":"@ai-sdk/openai-compatible","options":{"baseURL":U+"/v1","apiKey":"x"},"models":{"act-"+i:{"name":i,"limit":{"context":200000,"output":8000}} for i in IDS}}}})
put(home("crush")+"/.config/crush/crush.json",{"options":{"disable_metrics":True,"disable_provider_auto_update":True},"models":{k:{"model":"act-none","provider":"mock"} for k in("large","small")},"providers":{"mock":{"type":"openai-compat","base_url":U+"/v1","api_key":"x","models":[{"id":"act-"+i,"name":i,"context_window":200000,"default_max_tokens":8000} for i in IDS]}}})
put(home("codex")+"/.codex/config.toml",f'model_provider="mock"\ncheck_for_update_on_startup=false\n[model_providers.mock]\nname="mock"\nbase_url="{U}/v1"\nwire_api="responses"\nenv_key="OPENAI_API_KEY"\n[analytics]\nenabled=false\n[projects."{DIR}"]\ntrust_level="trusted"\n')
put(home("claude")+"/.claude.json",{"hasCompletedOnboarding":True,"theme":"dark","customApiKeyResponses":{"approved":["sk-ant-x"],"rejected":[]},"projects":{DIR:{"hasTrustDialogAccepted":True,"hasCompletedProjectOnboarding":True}}})
def fresh(w,long=False):
    for d in (HOME,DIR): shutil.rmtree(d,ignore_errors=True)
    shutil.copytree(f"{T}/long/{w}/home" if long else home(w),HOME,symlinks=True); shutil.copytree(f"{T}/long/{w}/w" if long else P,DIR,symlinks=True)
    if w=="crush": put(f"{DIR}/.crush/init","")  # no question about setting up the project
def once(c,check):
    subprocess.run([f"{B}/run-static",f"{T}/m"]+c,cwd=DIR,env=ENV,stdin=subprocess.DEVNULL,stdout=open(f"{T}/out","wb"),stderr=subprocess.STDOUT,timeout=120,check=True)
    w,cpu,rss,s=map(float,open(f"{T}/m").read().split()); out=open(f"{T}/out",errors="replace").read(); assert s==0 and check(out),(c,s,out[-900:]); return w,cpu,rss
def replies(d,row=1,col=1):
    out=b""
    for m in re.finditer(rb"\x1b\[(\d*)G|\x1b\[6n|\x1b\]1([01]);\?|\x1b\[0?c|\x1b\[>0?c|\x1b\[\?u|\x1b\[\?996n|\x1b\[\?(\d+)\$p|\x1b\[>0?q",d):
        q=m.group(0)
        if m.group(1) is not None: col=int(m.group(1) or 1)
        elif q.endswith(b"6n"): out+=b"\x1b[1;%dR"%col
        elif m.group(2): out+=b"\x1b]1"+m.group(2)+b";rgb:1e1e/1e1e/1e1e\x1b\\"
        elif m.group(3): out+=b"\x1b[?"+m.group(3)+b";2$y"
        elif q.startswith(b"\x1b[>") and q.endswith(b"c"): out+=b"\x1b[>0;10;1c"
        elif q.endswith(b"c"): out+=b"\x1b[?62;22c"
        elif q.endswith(b"996n"): out+=b"\x1b[?997;1n"
    return out
MARK="ж".encode()
def tree(pid):
    kids={}
    for p in os.listdir("/proc"):
        if p.isdigit():
            try: kids.setdefault(int(open(f"/proc/{p}/stat").read().rsplit(")",1)[1].split()[1]),[]).append(int(p))
            except OSError: pass
    out=[pid]
    for p in out: out+=kids.get(p,[])
    return out
def screen(c,keep=False):
    """From the start until the interface shows a typed letter; one is typed every 10 ms from the first output on."""
    pid,fd=pty.fork()
    if pid==0:
        a=termios.tcgetattr(0); a[3]&=~termios.ECHO; termios.tcsetattr(0,termios.TCSANOW,a); fcntl.ioctl(0,termios.TIOCSWINSZ,struct.pack("HHHH",34,100,0,0)); os.chdir(DIR); os.execve(c[0] if "/" in c[0] else shutil.which(c[0]),c,ENV)
    t=time.perf_counter(); buf=b""; nxt=0
    try:
        while True:
            now=time.perf_counter()-t; assert now<25,re.sub(rb"\x1b\[[0-9;?<>=]*[A-Za-z]",b" ",buf)[-1500:]
            if select.select([fd],[],[],0.001)[0]:
                try: d=os.read(fd,65536)
                except OSError: raise AssertionError(buf[-800:])
                buf+=d; a=replies(d); a and os.write(fd,a)
                if MARK in buf: use=time.perf_counter()-t; break
            if len(buf)>150 and now>nxt: os.write(fd,MARK); nxt=now+0.01
        time.sleep(0.6); ps=tree(pid)
        rss=sum(int(re.search(r"VmRSS:\s+(\d+)",open(f"/proc/{p}/status").read())[1]) for p in ps)/1024
        if keep: 
            while select.select([fd],[],[],0.01)[0]: buf+=os.read(fd,65536)
        return (use*1e3,0,rss) if not keep else buf
    finally:
        for p in tree(pid)[::-1]:
            try: os.kill(p,signal.SIGKILL)
            except OSError: pass
        os.waitpid(pid,0); os.close(fd)
def edited(a):
    def f(o):
        ok="PASS" in o
        if a in("edit","task"): ok&=open(f"{DIR}/src/big.py").read()==open(f"{P}/src/big.py").read().replace("777 * x","778 * x")
        if a in("write","task"): ok&=open(f"{DIR}/new.py").read()=="def hi():\n    return 'hi'\n"*200
        return ok
    return f
srv=subprocess.Popen(["node",f"{B}/mock5.mjs"],stdout=subprocess.PIPE,env=dict(os.environ,CWD5=DIR)); srv.stdout.readline()
try:
    for w in WHO:
        fresh(w); once(A[w][1]("none"),lambda o:"PASS" in o); shutil.rmtree(home(w)); shutil.copytree(HOME,home(w),symlinks=True)  # what a first start sets up is there
        fresh(w); r=once(A[w][1]("long"),lambda o:"PASS" in o); os.makedirs(f"{T}/long/{w}"); shutil.copytree(HOME,f"{T}/long/{w}/home",symlinks=True); shutil.copytree(DIR,f"{T}/long/{w}/w",symlinks=True); print("long session",w,f"{r[0]:.0f} ms",flush=True)
    S={"start":lambda w:once(A[w][0]+["--help"],lambda o:len(o)>200),"screen":lambda w:screen(A[w][3]),"none":lambda w:once(A[w][1]("none"),lambda o:"PASS" in o),
       **{a:(lambda a:lambda w:once(A[w][1](a),edited(a)))(a) for a in("read","edit","write","search","script","task","long")},"resume":lambda w:once(A[w][2]("none"),lambda o:re.search(r"PASS 2\d\d",o))}
    if len(sys.argv)>2: S={k:S[k] for k in sys.argv[2].split(",")}
    N=int(sys.argv[1]); res={}
    for name,f in S.items():
        got={w:[] for w in WHO}
        for i in range(N+1):
            for w in random.sample(WHO,len(WHO)):
                fresh(w,name=="resume")
                try: r=f(w)
                except AssertionError as e: print("FAILED",name,w,str(e)[-700:],flush=True); continue
                if i: got[w].append(r)
        res[name]={}
        for w in WHO:
            if len(got[w])<max(2,N*0.8): continue
            a,c,m=zip(*got[w]); q=st.quantiles(a,n=20); res[name][w]=dict(n=len(a),wall=st.median(a),p5=q[0],p95=q[-1],cpu=st.median(c),rss=st.median(m))
            print(f"{name:8}{w:9} {st.median(a):8.1f} ms [{q[0]:.1f}..{q[-1]:.1f}]  cpu {st.median(c):7.1f}  rss {st.median(m):6.1f}  n {len(a)}",flush=True)
        json.dump(res,open(f"{B}/results-duel.json","w"),indent=1)
finally: srv.kill()
