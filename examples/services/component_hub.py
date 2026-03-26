from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse


def _component_payload(path: str, query: str) -> tuple[int, dict[str, object]]:
    clean_query = query.strip() or "未提供输入"

    if path == "/document-parse":
        return 200, {
            "component_id": "document-parse-http",
            "query": clean_query,
            "document_type": "proposal",
            "title": "OpenClaw Dify Expert Agent 升级方案",
            "summary": f"已解析文档请求：{clean_query}",
            "sections": ["背景", "目标", "实施路径", "风险与建议"],
            "entities": ["OpenClaw", "Dify", "工作流", "知识库"],
        }

    if path == "/table-extract":
        return 200, {
            "component_id": "table-extract-http",
            "query": clean_query,
            "headers": ["项目", "预算", "负责人"],
            "sample_rows": [
                {"项目": "OCR", "预算": 12000, "负责人": "张三"},
                {"项目": "ASR", "预算": 15000, "负责人": "李四"},
            ],
            "summary": "已输出表头、样例行和预算字段。",
        }

    if path == "/asr":
        return 200, {
            "component_id": "asr-http",
            "query": clean_query,
            "language": "zh-CN",
            "transcript": "今天需要继续完善 OCR、ASR 和组件化工作流的接入方案。",
            "timestamps": [
                {"start": "00:00:00", "end": "00:00:04", "text": "今天需要继续完善 OCR"},
                {"start": "00:00:04", "end": "00:00:08", "text": "ASR 和组件化工作流的接入方案"},
            ],
        }

    if path == "/tts":
        return 200, {
            "component_id": "tts-http",
            "query": clean_query,
            "voice": "zh_female_general",
            "audio_url": "http://localhost:18921/static/tts-demo.wav",
            "normalized_text": clean_query,
            "summary": "已生成播报文本与示例音频地址。",
        }

    if path == "/ocr":
        return 200, {
            "component_id": "ocr-http",
            "query": clean_query,
            "text": "OpenClaw Dify Expert Agent\n发布工作流\n2026-03-24 18:23:33",
            "fields": {
                "title": "OpenClaw Dify Expert Agent",
                "button": "发布工作流",
                "time": "2026-03-24 18:23:33",
            },
        }

    return 404, {"error": f"unknown path: {path}"}


class ComponentHubHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path == "/health":
            self._write_json(200, {"status": "ok"})
            return

        query = parse_qs(parsed.query).get("query", [""])[0]
        status_code, payload = _component_payload(parsed.path, query)
        self._write_json(status_code, payload)

    def log_message(self, format: str, *args: object) -> None:  # noqa: A003
        return

    def _write_json(self, status_code: int, payload: dict[str, object]) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main() -> None:
    server = ThreadingHTTPServer(("0.0.0.0", 18921), ComponentHubHandler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
