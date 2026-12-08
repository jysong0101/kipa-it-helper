"""웹 서버. 외부 패키지 없이 표준 라이브러리로 실행한다.

실행: python -m app.server  (저장소 루트에서)
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from .config import ConfigError, load_settings
from .service import ChatService

STATIC = Path(__file__).resolve().parent / "static"
MAX_BODY = 64 * 1024
MAX_QUESTION = 1000


def make_handler(service: ChatService, settings: dict, demo: dict | None = None):
    """demo: 시연 화면을 켰을 때 검색안별 ChatService. None이면 /demo는 404."""
    admin_token = os.environ.get(settings["server"].get("admin_token_env", "KIPA_ADMIN_TOKEN"), "")

    class Handler(BaseHTTPRequestHandler):
        def _send(self, code: int, body: bytes, ctype: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code: int, obj) -> None:
            self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

        def _is_admin(self) -> bool:
            return bool(admin_token) and self.headers.get("X-Admin-Token") == admin_token

        def _body(self) -> dict | None:
            length = int(self.headers.get("Content-Length") or 0)
            if length > MAX_BODY:
                self._json(413, {"error": "요청이 너무 큽니다."})
                return None
            try:
                return json.loads(self.rfile.read(length).decode("utf-8") or "{}")
            except (json.JSONDecodeError, UnicodeDecodeError):
                self._json(400, {"error": "JSON 형식이 아닙니다."})
                return None

        def do_GET(self):
            path = urlparse(self.path).path
            if path in ("/", "/index.html"):
                self._send(200, (STATIC / "index.html").read_bytes(), "text/html; charset=utf-8")
            elif path == "/demo" and demo:
                self._send(200, (STATIC / "demo.html").read_bytes(), "text/html; charset=utf-8")
            elif path == "/api/health":
                self._json(200, {"status": "ok", "cases": len(service.cases), "variant": service.variant,
                                 "embedding": service.embedder.name, "answer_mode": service.mode,
                                 "default_model": service.default_model, "admin_enabled": bool(admin_token)})
            elif path == "/api/models":
                if not self._is_admin():
                    return self._json(403, {"error": "관리자 토큰이 필요합니다."})
                self._json(200, {"default": service.default_model, "enabled": service.enabled_models})
            else:
                self._json(404, {"error": "없는 주소입니다."})

        def do_POST(self):
            path = urlparse(self.path).path
            body = self._body()
            if body is None:
                return
            if path == "/api/ask":
                question = str(body.get("question") or "").strip()
                case_id = body.get("case_id")
                if not question and not case_id:
                    return self._json(400, {"error": "질문을 입력하세요."})
                if len(question) > MAX_QUESTION:
                    return self._json(400, {"error": f"질문은 {MAX_QUESTION}자 이내로 입력하세요."})
                model = body.get("model")
                if model and not self._is_admin():
                    return self._json(403, {"error": "모델 선택은 관리자만 할 수 있습니다."})
                if model and model not in service.enabled_models:
                    return self._json(400, {"error": f"허용되지 않은 모델입니다: {model}"})
                try:
                    resp = service.ask(question, body.get("session_id"), case_id, model)
                except ValueError as e:
                    return self._json(400, {"error": str(e)})
                if not self._is_admin():
                    resp.pop("search", None)  # 점수 등 내부 정보는 관리자에게만
                self._json(200, resp)
            elif path == "/api/demo" and demo:
                question = str(body.get("question") or "").strip()
                if not question or len(question) > MAX_QUESTION:
                    return self._json(400, {"error": "질문을 입력하세요."})
                svc = demo.get(str(body.get("variant") or service.variant), service)
                resp = svc.explain(question)
                resp["variants"] = list(demo)
                self._json(200, resp)
            elif path == "/api/feedback":
                try:
                    service.feedback(str(body.get("query_id") or ""), str(body.get("value") or ""),
                                     str(body.get("comment") or ""))
                except ValueError as e:
                    return self._json(400, {"error": str(e)})
                self._json(200, {"ok": True})
            else:
                self._json(404, {"error": "없는 주소입니다."})

        def log_message(self, fmt, *args):
            sys.stderr.write(f"[{self.log_date_time_string()}] {fmt % args}\n")

    return Handler


def warm_up(service: ChatService) -> None:
    """임베딩 모델을 미리 불러 둔다. Ollama는 첫 호출에 모델을 올리느라 30초 가까이 걸릴 수 있다."""
    start = time.perf_counter()
    try:
        service.embedder.embed(["준비"])
        print(f"임베딩 모델 준비 완료 ({time.perf_counter() - start:.1f}초)")
    except Exception as e:  # 실패해도 서버는 띄운다. 질문 시 같은 오류가 다시 보인다
        print(f"경고: 임베딩 모델 준비 실패 ({e}). Ollama가 켜져 있는지 확인하세요.", file=sys.stderr)


def main() -> int:
    ap = argparse.ArgumentParser(description="전산 조치사항 챗봇 서버")
    ap.add_argument("--config", help="설정 파일 경로(기본: config/settings.toml, 없으면 예시 파일)")
    ap.add_argument("--host")
    ap.add_argument("--port", type=int)
    ap.add_argument("--demo", action="store_true", help="검색 과정 시연 화면(/demo)을 켠다. 점수가 보이므로 시연·관리용")
    args = ap.parse_args()
    try:
        settings = load_settings(args.config)
        service = ChatService(settings)
    except (ConfigError, FileNotFoundError) as e:
        print(f"시작하지 못했습니다: {e}", file=sys.stderr)
        return 1
    host = args.host or settings["server"].get("host", "127.0.0.1")
    port = args.port or settings["server"].get("port", 8000)
    print(f"설정: {settings['_path']}")
    print(f"사례 {len(service.cases)}건 / 검색안 {service.variant} / 임베딩 {service.embedder.name} / "
          f"생성 {service.default_model} / 답변 방식 {service.mode}")
    print(service.index_note)
    warm_up(service)
    demo = None
    if args.demo:
        demo = {service.variant: service}
        for v in settings["search"]["variants"]:
            if v not in demo:
                demo[v] = ChatService(settings, variant=v)
    print(f"http://{'localhost' if host in ('127.0.0.1', '0.0.0.0') else host}:{port} 에서 실행 중 (종료: Ctrl+C)")
    if demo:
        print(f"시연 화면: http://{'localhost' if host in ('127.0.0.1', '0.0.0.0') else host}:{port}/demo (검색안 {', '.join(demo)})")
    server = ThreadingHTTPServer((host, port), make_handler(service, settings, demo))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
