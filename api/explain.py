"""
ふるさと納税シミュレーター v2.0 — AI 解説生成 API
Vercel サーバーレス Python 関数。

設計方針（CLAUDE.md・開発計画書 §7 準拠）:
- 「申告後の振り返り」のギャップ評価結果（アプリ側で計算済みの数値サマリのみ）を
  Gemini API へ送り、平易な日本語の解説文を生成して返す。
- 解説は任意機能（フロントのボタン押下時のみ実行）。
- モデルは計算をしない（数値はすべてクライアントの計算エンジンが算出済み）。

セキュリティ方針（api/ocr.py と同等の機構 + テキスト生成 API 固有の強化）:
- 本エンドポイントはテキスト生成を返すため、設計を誤ると「汎用 Gemini プロキシ」
  として濫用されうる。対策として:
  1. 受信 JSON は数値（整数）・列挙値のみの厳密スキーマで検証し、
     自由文字列フィールドを一切受け付けない（未知キーも拒否）。
  2. プロンプトはサーバー側で組み立て、クライアント由来の文字列を埋め込まない
     （プロンプトインジェクション防止）。
  3. maxOutputTokens を解説文サイズ（1,500 トークン）に制限。
  4. OCR とは独立した、より厳しいレート制限（既定 5 req/分/IP）。
- オリジン検証・例外処理は ocr.py と同じ方式（コードは関数単位のデプロイ制約に
  合わせて本ファイルに自己完結で持つ。ocr.py 側は変更しない）。
- 本文サイズは数値サマリで足りるため 10,000 バイトに制限（画像を送らせない）。
- API キーは URL クエリではなく x-goog-api-key ヘッダで送る。

必要な環境変数（Vercel に登録・ocr.py と共用）:
- GEMMA_API_KEY      : Google AI Studio / Generative Language API のキー
- GEMMA_MODEL        : 使用モデル（省略時 'gemini-2.5-flash-lite'）
- ALLOWED_ORIGINS    : 追加で許可するオリジン（任意・カンマ区切り）
- EXPLAIN_RATE_LIMIT : 1 分あたりの同一 IP からの許容リクエスト数（省略時 5）
- EXPLAIN_GLOBAL_RATE_LIMIT : 1 分あたりのインスタンス全体の許容リクエスト数
                              （省略時 30。IP 識別に依存しないサーキットブレーカー）
"""

from http.server import BaseHTTPRequestHandler
import json
import os
import re
import sys
import time
import urllib.request
import urllib.error

# 数値サマリのみを受けるため本文は小さく制限する（画像等の送り込みを拒否）
MAX_BODY_BYTES = 10_000

# 金額の上限（円）。これを超える値は入力ミスか濫用とみなして拒否する
MAX_YEN = 10**12

# 所得税の限界税率（%）の列挙値。速算表の区分と厳密一致
TAX_RATE_PCTS = {5, 10, 20, 23, 33, 40, 45}

# 受信 JSON の厳密スキーマ。キーはフロント（index.html の explainPayload）と
# 厳密一致が必要。片側だけの変更禁止。値はすべて 0 以上の整数のみ。
SCHEMAS = {
    "juminzei": {
        "required": {"noticeCity4", "noticePref4", "sim4"},
        "optional": {
            "adjustCredit", "tokurei", "cap", "trueLimit",
            "donationActual", "taxRatePct", "simLimit",
        },
    },
    "shinkoku": {
        "required": {"taxable30"},
        "optional": {
            "kifu28", "actualReduction", "simReduction", "band",
            "total49", "wh48", "refund", "payment", "predictedTotal",
            "rate30Pct", "simRatePct", "trueLimit", "donationActual", "simLimit",
        },
    },
}

RATE_PCT_KEYS = {"taxRatePct", "rate30Pct", "simRatePct"}

LOCALHOST_ORIGIN_RE = re.compile(r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$")

# 簡易レート制限（同一インスタンス内のメモリのみ・ocr.py と同方式で独立バケット）
_RATE_BUCKET = {}

# インスタンス全体のサーキットブレーカー用（IP 単位の制限とは独立。
# クライアント IP の識別に依存しないため、ヘッダ詐称の影響を受けない防波堤）
_GLOBAL_HITS = []

GENERATIVE_LANGUAGE_URL = (
    "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
)

# 解説文の共通ルール（プロンプトはすべてサーバー側で組み立てる）
COMMON_RULES = (
    "あなたは日本のふるさと納税制度（寄附金税額控除）に詳しい、やさしい解説者です。"
    "以下の【数値サマリ】は、ふるさと納税シミュレーターがすでに計算・突合した結果です。"
    "あなた自身は計算や検算を行わず、示された数値だけをそのまま使って解説してください。\n\n"
)

OUTPUT_RULES = (
    "\n出力ルール:\n"
    "・400〜600字程度の平易な日本語（敬体）で書く。専門用語には短い補足を添える。\n"
    "・Markdown の見出し記法（#）や表は使わない。箇条書きの「・」は使ってよい。\n"
    "・新たな数値を計算・創作しない。金額は【数値サマリ】に示された値のみ使う。\n"
    "・個別具体的な税務助言はせず、制度の一般的な説明とアドバイスにとどめる。\n"
    "・最後に、正確な税額の確認は税務署または税理士に相談するよう一言添える。\n"
)


def _yen(n):
    return "{:,}円".format(n)


def build_prompt_juminzei(d):
    """住民税通知書との突合結果の解説プロンプト（数値はサーバー側で文へ埋め込む）。"""
    notice4 = d["noticeCity4"] + d["noticePref4"]
    diff = d["sim4"] - notice4
    lines = [
        "・住民税決定通知書の税額控除前所得割額④: 市区町村民税 {} ／ 都道府県民税 {}（計 {}）".format(
            _yen(d["noticeCity4"]), _yen(d["noticePref4"]), _yen(notice4)
        ),
        "・シミュレーションの所得割額（税額控除前）: {}（通知書との差 {}{}）".format(
            _yen(d["sim4"]), "+" if diff >= 0 else "-", _yen(abs(diff))
        ),
    ]
    if d.get("adjustCredit"):
        lines.append("・調整控除: " + _yen(d["adjustCredit"]))
    if d.get("tokurei"):
        lines.append("・通知書に記載されたふるさと特例控除額: " + _yen(d["tokurei"]))
    if d.get("cap"):
        lines.append("・特例控除の上限（(④計−調整控除)×20%）: " + _yen(d["cap"]))
    if d.get("trueLimit"):
        lines.append("・通知書の値から逆算した真の寄付限度額: " + _yen(d["trueLimit"]))
    if d.get("donationActual"):
        lines.append("・実際の寄付額: " + _yen(d["donationActual"]))
        if d.get("trueLimit"):
            margin = d["trueLimit"] - d["donationActual"]
            if margin >= 0:
                lines.append("・限度額までの余裕（あと寄付できた額）: 約 " + _yen(margin))
            else:
                lines.append("・限度額の超過分: 約 " + _yen(-margin))
    if d.get("taxRatePct"):
        lines.append("・所得税の限界税率: {}%".format(d["taxRatePct"]))
    if d.get("simLimit"):
        lines.append("・シミュレーションが事前に示していた寄付限度額: " + _yen(d["simLimit"]))

    return (
        COMMON_RULES
        + "【数値サマリ】（住民税決定通知書とシミュレーションの突合結果）\n"
        + "\n".join(lines)
        + "\n\n解説してほしいこと:\n"
        + "1. シミュレーションと通知書の所得割額が一致しているか。差がある場合に考えられる一般的な要因（入力と通知書対象年のずれ、未対応の控除など）。\n"
        + "2. ふるさと納税の限度額の振り返り。寄付額に余裕があったのか、上限を超えたのか。超えた場合は自己負担が2,000円より増えることの平易な説明。\n"
        + "3. 来年に向けた一般的なアドバイスを1〜2点。\n"
        + OUTPUT_RULES
    )


def build_prompt_shinkoku(d):
    """確定申告書との突合結果の解説プロンプト。"""
    lines = ["・申告書の課税される所得金額（30欄）: " + _yen(d["taxable30"])]
    if d.get("kifu28"):
        lines.append("・申告書の寄附金控除（28欄）: " + _yen(d["kifu28"]))
    if d.get("actualReduction"):
        lines.append("・ふるさと納税による所得税軽減の実額（申告書から推定）: 約 " + _yen(d["actualReduction"]))
    if d.get("simReduction"):
        lines.append("・シミュレーションからの理論値: " + _yen(d["simReduction"]))
        if d.get("actualReduction"):
            gap = abs(d["actualReduction"] - d["simReduction"])
            lines.append("・実額と理論値の差: 約 " + _yen(gap))
    if d.get("band"):
        lines.append(
            "・許容誤差帯: ±{}（課税所得の1,000円未満切捨てに伴う構造的な誤差の幅）".format(_yen(d["band"]))
        )
    if d.get("total49"):
        lines.append("・申告書の所得税及び復興特別所得税の額（49欄）: " + _yen(d["total49"]))
    if d.get("wh48"):
        lines.append("・申告書の源泉徴収税額（48欄）: " + _yen(d["wh48"]))
    if d.get("refund"):
        lines.append("・申告書に記載された還付される税金: " + _yen(d["refund"]))
    if d.get("payment"):
        lines.append("・申告書に記載された納める税金: " + _yen(d["payment"]))
    if d.get("predictedTotal"):
        lines.append("・シミュレーションの予測税額: " + _yen(d["predictedTotal"]))
    if d.get("rate30Pct"):
        note = ""
        if d.get("simRatePct"):
            note = "（シミュレーションは {}%）".format(d["simRatePct"]) if d["simRatePct"] != d["rate30Pct"] else "（シミュレーションと一致）"
        lines.append("・申告書から判定した所得税の限界税率: {}%{}".format(d["rate30Pct"], note))
    if d.get("trueLimit"):
        lines.append("・申告書の税率で逆算した寄付限度額（住民税は理論値で代用）: " + _yen(d["trueLimit"]))
    if d.get("donationActual"):
        lines.append("・実際の寄付額: " + _yen(d["donationActual"]))
        if d.get("trueLimit"):
            margin = d["trueLimit"] - d["donationActual"]
            if margin >= 0:
                lines.append("・限度額までの余裕（あと寄付できた額）: 約 " + _yen(margin))
            else:
                lines.append("・限度額の超過分: 約 " + _yen(-margin))
    if d.get("simLimit"):
        lines.append("・シミュレーションが事前に示していた寄付限度額: " + _yen(d["simLimit"]))

    return (
        COMMON_RULES
        + "【数値サマリ】（確定申告書とシミュレーションの突合結果）\n"
        + "\n".join(lines)
        + "\n\n解説してほしいこと:\n"
        + "1. ふるさと納税による所得税軽減の実額と理論値の突合結果。差が誤差帯に収まっているかどうかと、誤差帯の意味の平易な説明。\n"
        + "2. 還付（または納付）額が検算と整合しているか。\n"
        + "3. 寄付限度額の振り返り（余裕があったのか、超えたのか）と、来年に向けた一般的なアドバイスを1〜2点。住民税通知書が届いたら通知書での突合がより正確である旨も添える。\n"
        + OUTPUT_RULES
    )


def validate(payload):
    """厳密スキーマ検証。通れば正規化済み dict、不正なら None を返す。

    - type は 'juminzei' / 'shinkoku' のみ
    - キーはスキーマの required/optional に完全一致（未知キーは拒否）
    - 値は 0〜MAX_YEN の整数のみ（bool・小数・文字列は拒否）
    - 税率キーは速算表の区分（TAX_RATE_PCTS）のみ
    """
    if not isinstance(payload, dict):
        return None
    typ = payload.get("type")
    # isinstance チェックを先に行う（リスト等のハッシュ不可能な値で in 演算子が
    # TypeError を送出し、400 で返すべき入力エラーが 500 になるのを防ぐ）
    if not isinstance(typ, str) or typ not in SCHEMAS:
        return None
    schema = SCHEMAS[typ]
    keys = set(payload.keys()) - {"type"}
    if keys - schema["required"] - schema["optional"]:
        return None
    if schema["required"] - keys:
        return None
    out = {"type": typ}
    for k in keys:
        v = payload[k]
        if isinstance(v, bool) or not isinstance(v, int):
            return None
        if not (0 <= v <= MAX_YEN):
            return None
        if k in RATE_PCT_KEYS and v not in TAX_RATE_PCTS:
            return None
        out[k] = v
    return out


def call_gemini(prompt):
    api_key = os.environ.get("GEMMA_API_KEY")
    model = os.environ.get("GEMMA_MODEL", "gemini-2.5-flash-lite")
    if not api_key:
        raise RuntimeError("NOT_CONFIGURED")

    url = GENERATIVE_LANGUAGE_URL.format(model=model)
    body = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.4, "maxOutputTokens": 1500},
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": api_key,
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    try:
        parts = data["candidates"][0]["content"]["parts"]
        text = "".join(p.get("text", "") for p in parts).strip()
    except (KeyError, IndexError, TypeError):
        text = ""
    return text


def rate_limited(client_ip):
    """同一 IP からの過剰な呼び出しを best-effort で抑制する（OCR より厳しい既定値）。"""
    try:
        limit = int(os.environ.get("EXPLAIN_RATE_LIMIT", "5"))
    except ValueError:
        limit = 5
    if limit <= 0:
        return False

    now = time.time()
    hits = [t for t in _RATE_BUCKET.get(client_ip, []) if now - t < 60]
    if len(hits) >= limit:
        _RATE_BUCKET[client_ip] = hits
        return True
    hits.append(now)
    _RATE_BUCKET[client_ip] = hits

    if len(_RATE_BUCKET) > 500:
        for ip in [k for k, v in _RATE_BUCKET.items() if not v or now - v[-1] > 60]:
            _RATE_BUCKET.pop(ip, None)
    return False


def globally_rate_limited():
    """インスタンス全体の 1 分あたり許容リクエスト数（既定 30）。

    IP 単位の制限（rate_limited）を補完するサーキットブレーカー。クライアント IP の
    識別に依存しないため、仮に IP 偽装が可能な環境でも Gemini 呼び出し回数
    （＝課金）の上限がインスタンス単位で保たれる。
    """
    try:
        limit = int(os.environ.get("EXPLAIN_GLOBAL_RATE_LIMIT", "30"))
    except ValueError:
        limit = 30
    if limit <= 0:
        return False

    now = time.time()
    global _GLOBAL_HITS
    _GLOBAL_HITS = [t for t in _GLOBAL_HITS if now - t < 60]
    if len(_GLOBAL_HITS) >= limit:
        return True
    _GLOBAL_HITS.append(now)
    return False


class handler(BaseHTTPRequestHandler):
    def _allowed_origin(self):
        """許可されたオリジンならその値を、許可されないなら None を返す。"""
        origin = (self.headers.get("Origin") or "").strip()
        if not origin:
            return None
        allowed = [
            o.strip()
            for o in os.environ.get("ALLOWED_ORIGINS", "").split(",")
            if o.strip()
        ]
        if origin in allowed:
            return origin
        host = (self.headers.get("Host") or "").strip()
        if host and origin.split("://", 1)[-1] == host:
            return origin
        if LOCALHOST_ORIGIN_RE.match(origin):
            return origin
        return None

    def _client_ip(self):
        # Vercel はプラットフォーム側で x-forwarded-for を実クライアント IP で
        # 上書きするため、本番ではヘッダ詐称による IP 偽装はできない。
        # 万一の環境差異には globally_rate_limited() が防波堤になる。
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
            return self._send(403, {"error": "許可されていないオリジンからのリクエストです。"})

        if rate_limited(self._client_ip()) or globally_rate_limited():
            return self._send(
                429, {"error": "リクエストが多すぎます。しばらく待ってからお試しください。"}, origin
            )

        try:
            length = int(self.headers.get("Content-Length", 0) or 0)
        except ValueError:
            return self._send(400, {"error": "リクエストが不正です。"}, origin)
        if length > MAX_BODY_BYTES:
            return self._send(413, {"error": "リクエストが大きすぎます。"}, origin)

        try:
            raw = self.rfile.read(length) if length else b"{}"
            payload = json.loads(raw.decode("utf-8"))
            data = validate(payload)
            if data is None:
                return self._send(400, {"error": "リクエストが不正です。"}, origin)

            if data["type"] == "juminzei":
                prompt = build_prompt_juminzei(data)
            else:
                prompt = build_prompt_shinkoku(data)

            text = call_gemini(prompt)
            if not text:
                return self._send(
                    502, {"error": "解説を生成できませんでした。時間をおいてお試しください。"}, origin
                )
            return self._send(200, {"text": text}, origin)

        except RuntimeError as e:
            if str(e) == "NOT_CONFIGURED":
                return self._send(
                    503,
                    {"error": "AI解説機能は現在未設定です（管理者によるAPIキー登録待ち）。"},
                    origin,
                )
            print("explain internal error:", repr(e), file=sys.stderr)
            return self._send(500, {"error": "内部エラーが発生しました。"}, origin)
        except json.JSONDecodeError:
            return self._send(400, {"error": "リクエストが不正です。"}, origin)
        except urllib.error.HTTPError as e:
            print("explain upstream HTTPError:", e.code, file=sys.stderr)
            return self._send(
                502, {"error": "AI解説サーバーでエラーが発生しました（{}）。".format(e.code)}, origin
            )
        except urllib.error.URLError:
            return self._send(502, {"error": "AI解説サーバーに接続できませんでした。"}, origin)
        except Exception as e:
            print("explain unhandled error:", repr(e), file=sys.stderr)
            return self._send(500, {"error": "処理に失敗しました。"}, origin)
