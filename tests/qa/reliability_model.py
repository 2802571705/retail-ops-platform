"""QA 容器内可控模型：正常工具调用、外部故障和精确暂停。"""
import json
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Event, Lock

release = Event()
mutex = Lock()
waiting = 0


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        # 不记录请求正文及认证信息。
        pass

    def reply(self, status, body):
        raw = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        try:
            self.send_response(status)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_GET(self):
        with mutex:
            self.reply(200, {'waiting': waiting})

    def do_POST(self):
        global waiting
        if self.path == '/reset':
            release.clear()
            self.reply(200, {})
            return
        if self.path == '/release':
            release.set()
            self.reply(200, {})
            return
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        messages = body['messages']
        question = next(m['content'] for m in messages if m['role'] == 'user')
        if 'QA-R05-500' in question:
            self.reply(500, {'error': 'QA故障'})
            return
        if 'QA-R05-badjson' in question:
            self.reply(200, b'{broken')
            return
        if 'QA-R05-timeout' in question:
            time.sleep(32)
            self.reply(200, {})
            return
        if 'QA-R05-429' in question or ('QA-R08-error' in question and any(m['role']=='tool' for m in messages)):
            self.reply(429, {'error': 'QA故障'})
            return
        if not any(m['role']=='tool' for m in messages):
            if 'QA-R06-hold' in question or 'QA-R08-' in question:
                with mutex:
                    waiting += 1
                try:
                    if not release.wait(25):
                        self.reply(500, {'error': 'QA暂停超时'})
                        return
                finally:
                    with mutex:
                        waiting -= 1
            message = {'role':'assistant','content':None,'tool_calls':[{'id':'qa-tool-1','type':'function','function':{'name':'get_sales_summary','arguments':'{}'}}]}
        else:
            message = {'role':'assistant','content':'已完成经营查询。'}
        self.reply(200, {'choices':[{'message':message}]})


if __name__ == '__main__':
    ThreadingHTTPServer(('0.0.0.0', 8080), Handler).serve_forever()
