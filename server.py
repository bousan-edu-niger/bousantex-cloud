import http.server, socketserver, subprocess, tempfile, os

PORT = int(os.environ.get("PORT", 7860))

class TexHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write("Serveur BousanTeX Cloud actif !".encode("utf-8"))

    def do_POST(self):
        length = int(self.headers.get('Content-Length', 0))
        tex_code = self.rfile.read(length).decode('utf-8', errors='replace')

        with tempfile.TemporaryDirectory() as tmpdir:
            tex_path = os.path.join(tmpdir, "document.tex")
            pdf_path = os.path.join(tmpdir, "document.pdf")
            with open(tex_path, "w", encoding="utf-8") as f:
                f.write(tex_code)

            for _ in range(2):
                proc = subprocess.run(
                    ["pdflatex", "-interaction=nonstopmode", "-halt-on-error", "document.tex"],
                    cwd=tmpdir, capture_output=True, text=True, timeout=90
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
                err_log = (proc.stdout + "\n" + proc.stderr).encode("utf-8", errors="replace")
                self.send_response(400)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.end_headers()
                self.wfile.write(err_log)

with socketserver.TCPServer(("0.0.0.0", PORT), TexHandler) as httpd:
    httpd.serve_forever()
