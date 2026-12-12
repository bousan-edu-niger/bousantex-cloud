import http.server, socketserver, subprocess, tempfile, os, zipfile, io, threading, uuid, json, shutil

PORT = int(os.environ.get("PORT", 7860))
SECRET_KEY = "BSN-TEX-2026-SNB-9841"
MAX_BYTES = 25 * 1024 * 1024
JOBS = {}
COLAB_STATE = {"url": ""}

def decode_smart(data: bytes) -> str:
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("latin-1")

def detect_engine(tex_code: str) -> str:
    low = tex_code.lower()
    if "!tex program = lualatex" in low or "\\usepackage{fontspec}" in low or "\\usepackage{unicode-math}" in low:
        return "lualatex"
    if "!tex program = xelatex" in low:
        return "xelatex"
    return "pdflatex"

def run_latex_job(job_id: str, raw_body: bytes):
    tmpdir = tempfile.mkdtemp(prefix="bousan_")
    try:
        tex_path = os.path.join(tmpdir, "document.tex")
        pdf_path = os.path.join(tmpdir, "document.pdf")
        if raw_body[:4] == b"PK\x03\x04":
            with zipfile.ZipFile(io.BytesIO(raw_body), "r") as zf:
                for member in zf.infolist():
                    safe_name = os.path.basename(member.filename)
                    if safe_name and not member.is_dir():
                        with open(os.path.join(tmpdir, safe_name), "wb") as out_f:
                            out_f.write(zf.read(member))
            with open(tex_path, "rb") as f:
                tex_code = decode_smart(f.read())
        else:
            tex_code = decode_smart(raw_body)
            with open(tex_path, "w", encoding="utf-8") as f:
                f.write(tex_code)

        engine = detect_engine(tex_code)
        passes = 2 if ("\\tableofcontents" in tex_code or "\\ref{" in tex_code or "\\pageref{" in tex_code) else 1
        proc = None
        for _ in range(passes):
            proc = subprocess.run(
                [engine, "-shell-escape", "-interaction=nonstopmode", "-halt-on-error", "document.tex"],
                cwd=tmpdir, capture_output=True, text=True, errors="replace", timeout=600
            )
            if proc.returncode != 0:
                break

        if os.path.exists(pdf_path) and os.path.getsize(pdf_path) > 0:
            with open(pdf_path, "rb") as f:
                JOBS[job_id] = {"status": "done", "pdf": f.read(), "engine": engine}
        else:
            err_txt = f"[{engine}]\n{proc.stdout if proc else ''}\n{proc.stderr if proc else ''}"
            JOBS[job_id] = {"status": "error", "log": err_txt}
    except Exception as e:
        JOBS[job_id] = {"status": "error", "log": str(e)}
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)

class TexHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/get-colab-url":
            payload = json.dumps({"url": COLAB_STATE["url"]}).encode("utf-8")
            self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(payload)
        elif self.path.startswith("/status/"):
            jid = self.path.split("/status/")[-1]
            job = JOBS.get(jid)
            if not job:
                self.send_response(404); self.end_headers(); return
            payload = json.dumps({"status": job["status"], "log": job.get("log", "")}).encode("utf-8")
            self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(payload)
        elif self.path.startswith("/download/"):
            jid = self.path.split("/download/")[-1]
            job = JOBS.pop(jid, None)
            if not job or job.get("status") != "done":
                self.send_response(404); self.end_headers(); return
            pdf_bytes = job["pdf"]
            self.send_response(200); self.send_header("Content-Type", "application/pdf"); self.send_header("Content-Length", str(len(pdf_bytes))); self.end_headers(); self.wfile.write(pdf_bytes)
        else:
            self.send_response(200); self.send_header("Content-Type", "text/plain; charset=utf-8"); self.end_headers()
            self.wfile.write("Serveur BousanTeX Cloud Asynchrone actif !".encode("utf-8"))

    def do_POST(self):
        if self.headers.get("X-Bousan-Key") != SECRET_KEY:
            self.send_response(403); self.end_headers(); return
        length = int(self.headers.get("Content-Length", 0))
        if self.path == "/set-colab-url":
            data = json.loads(self.rfile.read(length).decode("utf-8"))
            COLAB_STATE["url"] = data.get("url", "").strip().rstrip("/")
            self.send_response(200); self.end_headers(); self.wfile.write(b"OK")
            return
        if length <= 0 or length > MAX_BYTES:
            self.send_response(413); self.end_headers(); return
        raw_body = self.rfile.read(length)
        jid = uuid.uuid4().hex
        JOBS[jid] = {"status": "processing"}
        threading.Thread(target=run_latex_job, args=(jid, raw_body), daemon=True).start()
        if self.path == "/compile":
            resp = json.dumps({"job_id": jid, "status": "processing"}).encode("utf-8")
            self.send_response(202); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(resp)
        else:
            import time
            for _ in range(180):
                if JOBS.get(jid, {}).get("status") != "processing": break
                time.sleep(1)
            job = JOBS.pop(jid, {"status": "error", "log": "Timeout"})
            if job["status"] == "done":
                self.send_response(200); self.send_header("Content-Type", "application/pdf"); self.end_headers(); self.wfile.write(job["pdf"])
            else:
                self.send_response(400); self.end_headers(); self.wfile.write(job.get("log", "Erreur").encode("utf-8"))

socketserver.ThreadingTCPServer.allow_reuse_address = True
with socketserver.ThreadingTCPServer(("0.0.0.0", PORT), TexHandler) as httpd:
    httpd.serve_forever()
