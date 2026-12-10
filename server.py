import http.server, socketserver, subprocess, tempfile, os, zipfile, io

PORT = int(os.environ.get("PORT", 7860))
SECRET_KEY = "BSN-TEX-2026-SNB-9841"
MAX_BYTES = 25 * 1024 * 1024  # 25 Mo max (code .tex + images/ressources)

def detect_engine(tex_code: str) -> str:
    lower = tex_code.lower()
    if "!tex program = xelatex" in lower:
        return "xelatex"
    if "!tex program = lualatex" in lower or "\\usepackage{fontspec}" in lower or "\\usepackage{unicode-math}" in lower:
        return "lualatex"
    return "pdflatex"

class TexHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write("Serveur BousanTeX Cloud (BOUSAN APPS) actif !".encode("utf-8"))

    def do_POST(self):
        if self.headers.get("X-Bousan-Key") != SECRET_KEY:
            self.send_response(403)
            self.end_headers()
            return

        length = int(self.headers.get("Content-Length", 0))
        if length <= 0 or length > MAX_BYTES:
            self.send_response(413)
            self.end_headers()
            return

        raw_body = self.rfile.read(length)
        content_type = self.headers.get("Content-Type", "")

        with tempfile.TemporaryDirectory() as tmpdir:
            tex_path = os.path.join(tmpdir, "document.tex")
            pdf_path = os.path.join(tmpdir, "document.pdf")

            if "application/zip" in content_type or raw_body[:4] == b"PK\x03\x04":
                with zipfile.ZipFile(io.BytesIO(raw_body), "r") as zf:
                    for member in zf.infolist():
                        safe_name = os.path.basename(member.filename)
                        if safe_name and not member.is_dir():
                            with open(os.path.join(tmpdir, safe_name), "wb") as out_f:
                                out_f.write(zf.read(member))
                with open(tex_path, "r", encoding="utf-8", errors="replace") as f:
                    tex_code = f.read()
            else:
                tex_code = raw_body.decode("utf-8", errors="replace")
                with open(tex_path, "w", encoding="utf-8") as f:
                    f.write(tex_code)

            engine = detect_engine(tex_code)
            for _ in range(2):
                proc = subprocess.run(
                    [engine, "-interaction=nonstopmode", "-halt-on-error", "document.tex"],
                    cwd=tmpdir, capture_output=True, text=True, timeout=140
                )
                if proc.returncode != 0:
                    break

            if os.path.exists(pdf_path) and os.path.getsize(pdf_path) > 0:
                with open(pdf_path, "rb") as f:
                    pdf_bytes = f.read()
                self.send_response(200)
                self.send_header("Content-Type", "application/pdf")
                self.send_header("Content-Length", str(len(pdf_bytes)))
                self.end_headers()
                self.wfile.write(pdf_bytes)
            else:
                err_log = f"[{engine}]\n{proc.stdout}\n{proc.stderr}".encode("utf-8", errors="replace")
                self.send_response(400)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.end_headers()
                self.wfile.write(err_log)

with socketserver.TCPServer(("0.0.0.0", PORT), TexHandler) as httpd:
    httpd.serve_forever()
