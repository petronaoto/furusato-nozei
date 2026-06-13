"""
ふるさと納税シミュレーター v1.4 — 画像認識(OCR)プロキシ
Vercel サーバーレス Python 関数。

設計方針（CLAUDE.md 準拠）:
- 重い視覚モデルは Vercel 内で動かさない（GPU 非対応・250MB 制限）。
- 本関数は薄いプロキシとして、受け取った画像を Google がホストする
  視覚モデル（Generative Language API 経由）へ転送し、抽出結果(JSON)を返す。
- 採用モデル: Naoto の承認のもと gemini-2.5-flash-lite（オープンソースではない。
  原則はオープンソースだが承認により例外採用。詳細は CLAUDE.md を参照）。
- 画像はクエリ文字列に載せず、リクエストボディ(JSON)で受け取る。
- 画像はサーバーに保存しない（メモリ上で処理して破棄）。

必要な環境変数（Vercel に登録）:
- GEMMA_API_KEY : Google AI Studio / Generative Language API のキー
                  （歴史的経緯で名称は GEMMA_ だが、Gemini モデルのキーを格納）
- GEMMA_MODEL   : 使用モデル（省略時 'gemini-2.5-flash-lite'）
"""

from http.server import BaseHTTPRequestHandler
import json
import os
import re
import urllib.request
import urllib.error

GENSEN_PROMPT = (
    "あなたは日本の『給与所得の源泉徴収票』を読み取るアシスタントです。"
    "画像またはPDFから以下の項目を読み取り、必ず JSON だけを出力してください。"
    "値はカンマや円記号を除いた整数。読み取れない項目は null。\n"
    "{\n"
    '  "支払金額": 整数 or null,\n'
    '  "社会保険料計": 整数 or null,\n'
    '  "新生命保険料": 整数 or null,\n'
    '  "介護医療保険料": 整数 or null,\n'
    '  "新個人年金料": 整数 or null,\n'
    '  "源泉徴収税額": 整数 or null\n'
    "}\n"
    "JSON 以外の文章・説明・コードブロック記法は一切出力しないこと。"
)

JUMINZEI_PROMPT = (
    "あなたは日本の『住民税の決定通知書（特別徴収税額の通知書など）』を読み取るアシスタントです。"
    "画像またはPDFから市町村民税と道府県民税の『所得割額』を合計した金額、および『均等割額』の合計を読み取り、"
    "必ず JSON だけを出力してください。値はカンマや円記号を除いた整数。読み取れない項目は null。\n"
    "{\n"
    '  "所得割額": 整数 or null,\n'
    '  "均等割額": 整数 or null\n'
    "}\n"
    "JSON 以外の文章・説明・コードブロック記法は一切出力しないこと。"
)

GENERATIVE_LANGUAGE_URL = (
    "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
)


def call_gemma(image_b64, mime, prompt):
    api_key = os.environ.get("GEMMA_API_KEY")
    model = os.environ.get("GEMMA_MODEL", "gemini-2.5-flash-lite")
    if not api_key:
        raise RuntimeError("NOT_CONFIGURED")

    url = GENERATIVE_LANGUAGE_URL.format(model=model, key=api_key)
    body = {
        "contents": [
            {
                "parts": [
                    {"text": prompt},
                    {"inline_data": {"mime_type": mime, "data": image_b64}},
                ]
            }
        ],
        "generationConfig": {"temperature": 0},
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    text = data["candidates"][0]["content"]["parts"][0]["text"]
    return parse_json_object(text)


def parse_json_object(text):
    """モデル出力から最初の JSON オブジェクトを抽出して dict 化。"""
    text = text.strip()
    # ```json ... ``` フェンスを除去
    text = re.sub(r"^```(?:json)?", "", text).strip()
    text = re.sub(r"```$", "", text).strip()
    try:
        return json.loads(text)
    except Exception:
        m = re.search(r"\{.*\}", text, re.S)
        if m:
            return json.loads(m.group(0))
    return {}


class handler(BaseHTTPRequestHandler):
    def _send(self, code, obj):
        payload = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
        self.end_headers()

    def do_POST(self):
        try:
            length = int(self.headers.get("Content-Length", 0))
            raw = self.rfile.read(length) if length else b"{}"
            payload = json.loads(raw.decode("utf-8"))
            typ = payload.get("type", "gensen")
            image_b64 = payload.get("image_base64", "")
            mime = payload.get("mime", "image/jpeg")

            if not image_b64:
                return self._send(400, {"error": "画像データがありません。"})

            prompt = JUMINZEI_PROMPT if typ == "juminzei" else GENSEN_PROMPT
            fields = call_gemma(image_b64, mime, prompt)
            return self._send(200, {"type": typ, "fields": fields})

        except RuntimeError as e:
            if str(e) == "NOT_CONFIGURED":
                return self._send(
                    503,
                    {"error": "OCR機能は現在未設定です（管理者によるAPIキー登録待ち）。"},
                )
            return self._send(500, {"error": "内部エラー: " + str(e)})
        except urllib.error.HTTPError as e:
            return self._send(502, {"error": "AI解析サーバーでエラーが発生しました（{}）。".format(e.code)})
        except urllib.error.URLError:
            return self._send(502, {"error": "AI解析サーバーに接続できませんでした。"})
        except Exception as e:
            return self._send(500, {"error": "処理に失敗しました: " + str(e)})
