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

セキュリティ方針:
- API キーは URL クエリではなく x-goog-api-key ヘッダで送る
  （URL はログ・例外トレースに残るため、キーを載せない）。
- 本エンドポイントは「無料の公開 Gemini プロキシ」になってはならない。
  自サイト以外のオリジンからの呼び出しは拒否する（CORS を * にしない）。
- 本文サイズ・MIME・呼び出し頻度をサーバー側でも検証する
  （クライアント側のガードは迂回可能なため）。
- 例外の詳細（str(e)）はクライアントに返さず、サーバーログにのみ出す。

必要な環境変数（Vercel に登録）:
- GEMMA_API_KEY   : Google AI Studio / Generative Language API のキー
                    （歴史的経緯で名称は GEMMA_ だが、Gemini モデルのキーを格納）
- GEMMA_MODEL     : 使用モデル（省略時 'gemini-2.5-flash-lite'）
- ALLOWED_ORIGINS : 追加で許可するオリジンをカンマ区切りで指定（任意）。
                    同一オリジン（Origin のホストが Host と一致）と localhost は
                    既定で許可されるため、通常は未設定でよい。
- OCR_RATE_LIMIT  : 1 分あたりの同一 IP からの許容リクエスト数（省略時 10）。
"""

from http.server import BaseHTTPRequestHandler
import json
import os
import re
import sys
import time
import urllib.request
import urllib.error

# 本文サイズの上限（Vercel の約 4.5MB 制限より少し手前で自前に弾く）
MAX_BODY_BYTES = 6_000_000
MAX_BASE64_CHARS = 4_000_000

ALLOWED_MIME = {
    "image/jpeg",
    "image/png",
    "image/webp",
    "image/heic",
    "image/heif",
    "application/pdf",
}

LOCALHOST_ORIGIN_RE = re.compile(r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$")

# 簡易レート制限（同一インスタンス内のメモリのみ。サーバーレスでは完全ではないが、
# 素朴な連打・スクリプトによる濫用の敷居を上げる。恒久対策は Vercel Firewall 側で行う）
_RATE_BUCKET = {}

GENSEN_PROMPT = (
    "あなたは日本の『給与所得の源泉徴収票』を読み取るアシスタントです。"
    "画像またはPDFから以下の項目を読み取り、必ず JSON だけを出力してください。"
    "値はカンマや円記号を除いた整数。読み取れない項目は null。"
    "氏名・住所・宛名番号・個人番号などの個人情報は読み取らず、出力に一切含めないこと。\n"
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

# キー名はフロント（index.html の JUMINZEI_MAP）と厳密一致が必要。片側だけの変更禁止。
JUMINZEI_PROMPT = (
    "あなたは日本の『住民税の決定通知書（給与所得等に係る特別徴収税額の決定・変更通知書など）』を読み取るアシスタントです。"
    "画像またはPDFから以下の項目を読み取り、必ず JSON だけを出力してください。"
    "値はカンマや円記号を除いた整数。見つからない・判読できない項目は null。"
    "氏名・住所・宛名番号・個人番号などの個人情報は読み取らず、出力に一切含めないこと。\n"
    "読み取りのルール:\n"
    "・『市区町村民税』は特別区民税・市民税・町村民税の列、『都道府県民税』は都民税・道府県民税の列を指す。\n"
    "・『税額控除前所得割額』は税額控除を差し引く前の所得割額（様式上は④欄などと表記される）。税額控除後の所得割額⑥と混同しないこと。\n"
    "・『調整控除額』『寄附金税額控除』『ふるさと特例控除額』は摘要欄等の記載から読み取る。調整控除額は市区町村民税分と都道府県民税分の合計。\n"
    "・『均等割額』は市区町村民税と都道府県民税の均等割の合計。森林環境税は含めず別項目とする。\n"
    "{\n"
    '  "市区町村民税税額控除前所得割額": 整数 or null,\n'
    '  "都道府県民税税額控除前所得割額": 整数 or null,\n'
    '  "調整控除額": 整数 or null,\n'
    '  "ふるさと特例控除額": 整数 or null,\n'
    '  "寄附金税額控除市区町村": 整数 or null,\n'
    '  "寄附金税額控除都道府県": 整数 or null,\n'
    '  "均等割額": 整数 or null,\n'
    '  "森林環境税額": 整数 or null\n'
    "}\n"
    "JSON 以外の文章・説明・コードブロック記法は一切出力しないこと。"
)

# キー名はフロント（index.html の SHINKOKU_MAP）と厳密一致が必要。片側だけの変更禁止。
SHINKOKU_PROMPT = (
    "あなたは日本の『所得税及び復興特別所得税の確定申告書（第一表）』または申告内容確認票を読み取るアシスタントです。"
    "画像またはPDFから以下の項目を読み取り、必ず JSON だけを出力してください。"
    "値はカンマや円記号を除いた整数。見つからない・判読できない項目は null。"
    "氏名・住所・電話番号・個人番号（マイナンバー）などの個人情報は読み取らず、出力に一切含めないこと。\n"
    "読み取りのルール:\n"
    "・『課税される所得金額』は第一表(30)欄（課税される所得金額又は第三表）。\n"
    "・『所得税及び復興特別所得税の額』は第一表(49)欄。\n"
    "・『源泉徴収税額』は第一表(48)欄。\n"
    "・『還付される税金』は申告書右下の還付金額欄。『納める税金』は(51)欄。どちらか一方のみ記載されている。\n"
    "・『寄附金控除』は第一表(28)欄（所得から差し引かれる金額の寄附金控除）。\n"
    "{\n"
    '  "課税される所得金額": 整数 or null,\n'
    '  "所得税及び復興特別所得税の額": 整数 or null,\n'
    '  "源泉徴収税額": 整数 or null,\n'
    '  "還付される税金": 整数 or null,\n'
    '  "納める税金": 整数 or null,\n'
    '  "寄附金控除": 整数 or null\n'
    "}\n"
    "JSON 以外の文章・説明・コードブロック記法は一切出力しないこと。"
)

# キーは URL に載せない（?key=... は履歴・ログ・例外メッセージに残るため）。
GENERATIVE_LANGUAGE_URL = (
    "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
)


def call_gemma(image_b64, mime, prompt):
    api_key = os.environ.get("GEMMA_API_KEY")
    model = os.environ.get("GEMMA_MODEL", "gemini-2.5-flash-lite")
    if not api_key:
        raise RuntimeError("NOT_CONFIGURED")

    url = GENERATIVE_LANGUAGE_URL.format(model=model)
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
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": api_key,
        },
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


def rate_limited(client_ip):
    """同一 IP からの過剰な呼び出しを best-effort で抑制する。"""
    try:
        limit = int(os.environ.get("OCR_RATE_LIMIT", "10"))
    except ValueError:
        limit = 10
    if limit <= 0:
        return False

    now = time.time()
    hits = [t for t in _RATE_BUCKET.get(client_ip, []) if now - t < 60]
    if len(hits) >= limit:
        _RATE_BUCKET[client_ip] = hits
        return True
    hits.append(now)
    _RATE_BUCKET[client_ip] = hits

    # メモリ肥大の防止（古いエントリを掃除）
    if len(_RATE_BUCKET) > 500:
        for ip in [k for k, v in _RATE_BUCKET.items() if not v or now - v[-1] > 60]:
            _RATE_BUCKET.pop(ip, None)
    return False


class handler(BaseHTTPRequestHandler):
    def _allowed_origin(self):
        """許可されたオリジンならその値を、許可されないなら None を返す。"""
        origin = (self.headers.get("Origin") or "").strip()
        if not origin:
            # ブラウザは POST 時に必ず Origin を送る。無い＝自サイト以外からの
            # 直接呼び出し（curl 等）とみなして拒否する。
            return None
        allowed = [
            o.strip()
            for o in os.environ.get("ALLOWED_ORIGINS", "").split(",")
            if o.strip()
        ]
        if origin in allowed:
            return origin
        # 同一オリジン（本番ドメイン・Vercel のプレビュー URL 双方に自動対応）
        host = (self.headers.get("Host") or "").strip()
        if host and origin.split("://", 1)[-1] == host:
            return origin
        # ローカル開発（vercel dev）
        if LOCALHOST_ORIGIN_RE.match(origin):
            return origin
        return None

    def _client_ip(self):
        fwd = self.headers.get("x-forwarded-for") or ""
        return fwd.split(",")[0].strip() or (self.client_address[0] if self.client_address else "unknown")

    def _send(self, code, obj, origin=None):
        payload = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Vary", "Origin")
        if origin:
            self.send_header("Access-Control-Allow-Origin", origin)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_OPTIONS(self):
        origin = self._allowed_origin()
        if not origin:
            return self._send(403, {"error": "許可されていないオリジンです。"})
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", origin)
        self.send_header("Vary", "Origin")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
        self.send_header("Access-Control-Max-Age", "600")
        self.end_headers()

    def do_POST(self):
        origin = self._allowed_origin()
        if not origin:
            # 他サイトからの無断利用・スクリプトによる直接呼び出しを遮断
            return self._send(403, {"error": "許可されていないオリジンからのリクエストです。"})

        if rate_limited(self._client_ip()):
            return self._send(
                429, {"error": "リクエストが多すぎます。しばらく待ってからお試しください。"}, origin
            )

        try:
            length = int(self.headers.get("Content-Length", 0) or 0)
        except ValueError:
            return self._send(400, {"error": "リクエストが不正です。"}, origin)
        if length > MAX_BODY_BYTES:
            return self._send(
                413, {"error": "ファイルが大きすぎます。解像度を下げてお試しください。"}, origin
            )

        try:
            raw = self.rfile.read(length) if length else b"{}"
            payload = json.loads(raw.decode("utf-8"))
            if not isinstance(payload, dict):
                return self._send(400, {"error": "リクエストが不正です。"}, origin)

            typ = payload.get("type", "gensen")
            image_b64 = payload.get("image_base64", "")
            mime = payload.get("mime", "image/jpeg")

            if not isinstance(image_b64, str) or not image_b64:
                return self._send(400, {"error": "画像データがありません。"}, origin)
            if len(image_b64) > MAX_BASE64_CHARS:
                return self._send(
                    413, {"error": "ファイルが大きすぎます。解像度を下げてお試しください。"}, origin
                )
            if mime not in ALLOWED_MIME:
                return self._send(
                    400, {"error": "対応していないファイル形式です。"}, origin
                )

            if typ == "juminzei":
                prompt = JUMINZEI_PROMPT
            elif typ == "shinkoku":
                prompt = SHINKOKU_PROMPT
            else:
                prompt = GENSEN_PROMPT
            fields = call_gemma(image_b64, mime, prompt)
            return self._send(200, {"type": typ, "fields": fields}, origin)

        except RuntimeError as e:
            if str(e) == "NOT_CONFIGURED":
                return self._send(
                    503,
                    {"error": "OCR機能は現在未設定です（管理者によるAPIキー登録待ち）。"},
                    origin,
                )
            print("ocr internal error:", repr(e), file=sys.stderr)
            return self._send(500, {"error": "内部エラーが発生しました。"}, origin)
        except urllib.error.HTTPError as e:
            print("ocr upstream HTTPError:", e.code, file=sys.stderr)
            return self._send(
                502, {"error": "AI解析サーバーでエラーが発生しました（{}）。".format(e.code)}, origin
            )
        except urllib.error.URLError:
            return self._send(502, {"error": "AI解析サーバーに接続できませんでした。"}, origin)
        except Exception as e:
            # 例外の詳細はクライアントに返さない（内部情報の漏洩防止）
            print("ocr unhandled error:", repr(e), file=sys.stderr)
            return self._send(500, {"error": "処理に失敗しました。"}, origin)
