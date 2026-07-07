"""
Real-time generation dashboard (React UI + tiny Python API).

  python3 3_Analysis/progress_server.py    then open  http://localhost:8765

Serves a React page (CDN, no build step) that polls /api/progress every 2s and
renders live progress bars for every author column across both languages.
"""
import json
import os
import subprocess
from http.server import BaseHTTPRequestHandler, HTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILES = {"python": "1_Datasets/python_dataset_NEWAI.jsonl",
         "java":   "1_Datasets/java_dataset_NEWAI.jsonl"}
MODELS = ["local", "gemini", "claude"]  # human is from the dataset (always 100%), not generated
PORT = 8765


def count(path):
    res = {"rows": 0}
    for m in MODELS:
        res[m] = 0
    p = os.path.join(ROOT, path)
    if not os.path.exists(p):
        return res
    for line in open(p, encoding="utf-8", errors="ignore"):
        line = line.strip()
        if not line:
            continue
        try:
            d = json.loads(line)
        except Exception:
            continue
        res["rows"] += 1
        for m in MODELS:
            if (d.get(m + "_code") or "").strip():
                res[m] += 1
    return res


def running_models():
    try:
        out = subprocess.run(["ps", "ax"], capture_output=True, text=True).stdout
    except Exception:
        return []
    active = []
    for m in ["local_code", "gemini_code", "claude_code"]:
        if any("generate_ai_code.py" in ln and m in ln for ln in out.splitlines()):
            active.append(m.replace("_code", ""))
    return active


def snapshot():
    data = {lang: count(p) for lang, p in FILES.items()}
    return {"data": data, "running": running_models(), "models": MODELS}


HTML = r"""<!doctype html><html><head><meta charset="utf-8"><title>Generation Progress</title>
<script src="https://unpkg.com/react@18/umd/react.production.min.js"></script>
<script src="https://unpkg.com/react-dom@18/umd/react-dom.production.min.js"></script>
<script src="https://unpkg.com/@babel/standalone/babel.min.js"></script>
<style>
  body{background:#0d1117;color:#e6edf3;font-family:-apple-system,Segoe UI,Roboto,monospace;margin:0;padding:28px}
  h1{font-size:20px;font-weight:600;margin:0 0 4px}
  .sub{color:#8b949e;font-size:13px;margin-bottom:22px}
  .card{background:#161b22;border:1px solid #30363d;border-radius:10px;padding:18px 20px;margin-bottom:18px}
  .lang{font-size:15px;font-weight:600;margin-bottom:14px;letter-spacing:.5px}
  .row{display:flex;align-items:center;margin:10px 0;font-size:13px}
  .name{width:80px;color:#c9d1d9;text-transform:capitalize}
  .bar{flex:1;height:18px;background:#21262d;border-radius:9px;overflow:hidden;margin:0 12px;position:relative}
  .fill{height:100%;border-radius:9px;transition:width .5s ease}
  .num{width:120px;text-align:right;color:#8b949e;font-variant-numeric:tabular-nums}
  .dot{display:inline-block;width:9px;height:9px;border-radius:50%;margin-left:8px}
  .live{background:#3fb950;box-shadow:0 0 8px #3fb950;animation:p 1.2s infinite}
  @keyframes p{50%{opacity:.4}}
  .badge{font-size:11px;padding:2px 8px;border-radius:10px;margin-left:8px}
  .pill{display:inline-block;background:#21262d;border:1px solid #30363d;border-radius:14px;padding:4px 12px;font-size:12px;margin-right:8px}
  .overall{font-size:13px;color:#8b949e;margin-top:6px}
</style></head><body><div id="root"></div>
<script type="text/babel">
const {useState,useEffect} = React;
const COLORS = {human:"#58a6ff", local:"#a371f7", gemini:"#f0883e", claude:"#3fb950"};
function Bar({name,c,rows,live}){
  const pct = rows? Math.round(c/rows*100):0;
  return (<div className="row">
    <div className="name">{name}{live && <span className="dot live"></span>}</div>
    <div className="bar"><div className="fill" style={{width:pct+"%",background:COLORS[name]||"#888"}}></div></div>
    <div className="num">{c}/{rows} ({pct}%)</div>
  </div>);
}
function App(){
  const [s,setS]=useState(null);
  const [t,setT]=useState("");
  useEffect(()=>{
    const f=()=>fetch("/api/progress").then(r=>r.json()).then(d=>{setS(d);setT(new Date().toLocaleTimeString());});
    f(); const id=setInterval(f,2000); return ()=>clearInterval(id);
  },[]);
  if(!s) return <div>Loading…</div>;
  const running = s.running||[];
  const langs = Object.keys(s.data);
  let done=0, tot=0;
  langs.forEach(l=>{const d=s.data[l]; done+=d.local+ (d.gemini||0)+(d.claude||0); tot+=d.rows*3;});
  return (<div>
    <h1>Generation Progress {running.length?<span className="dot live"></span>:<span style={{color:'#8b949e',fontSize:13}}>stopped</span>}</h1>
    <div className="sub">live · updates every 2s · last {t}
      {running.length?<span> · running: {running.join(", ")}</span>:<span> · idle</span>}</div>
    {langs.map(l=>{const d=s.data[l]; return (
      <div className="card" key={l}>
        <div className="lang">{l.toUpperCase()} <span style={{color:'#8b949e',fontWeight:400}}>· {d.rows} tasks</span></div>
        {s.models.map(m=> <Bar key={m} name={m} c={d[m]} rows={d.rows} live={running.includes(m)} />)}
      </div>);})}
    <div className="overall">AI cells filled: {done}/{tot} ({tot?Math.round(done/tot*100):0}%) across local+gemini+claude</div>
  </div>);
}
ReactDOM.createRoot(document.getElementById("root")).render(<App/>);
</script></body></html>"""


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path.startswith("/api/progress"):
            body = json.dumps(snapshot()).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            body = HTML.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)


if __name__ == "__main__":
    print(f"Dashboard: http://localhost:{PORT}   (Ctrl-C to stop)")
    HTTPServer(("127.0.0.1", PORT), H).serve_forever()
