# CLAUDE.md — ふるさと納税シミュレーター

Claude Code 用のプロジェクトメモリです。**毎セッションで以下のルールをすべて読み、遵守してください。**

## プロジェクト概要

- **アプリ**: ふるさと納税シミュレーター — 日本のふるさと納税における寄付金限度額（自己負担 2,000 円で済む上限額）を概算し、確定申告・住民税通知書との突合（振り返り）を支援する Web アプリ。
- **バージョン**: **v2.0**（index.html の title・footer・sendEmail 件名・README で統一。Phase 6 で -beta を外して最終化済み）。計画は `docs/開発計画書_v2.0.md`（2026-08-02 Naoto 承認済み）、仕様は `docs/詳細仕様書_v2.0.md`（利用者向け使用方法を含む）。
- **開発者**: Naoto Yamabe（petro.naoto@gmail.com）
- **デプロイ先**: Vercel。**GitHub `main` への push で本番自動デプロイ**。リポジトリは **PUBLIC**。
- **アーキテクチャ**:
  - `index.html` — 単一ファイルのフロントエンド（バニラ JS + インライン CSS、ビルドレス、約 1,860 行）。税額・限度額計算はすべてクライアントサイドで完結し外部送信しない（プライバシーポリシーで明記した設計方針）。
  - `api/ocr.py` — Vercel サーバーレス Python 関数。源泉徴収票・住民税通知書の画像/PDF を Gemini API（`gemini-2.5-flash-lite`、Naoto 承認済みの非 OSS 採用）へ転送する薄いプロキシ。標準ライブラリのみ使用。
  - `api/explain.py` — Vercel サーバーレス Python 関数（Phase 5 新設）。ギャップ評価の数値サマリから AI 解説を生成。標準ライブラリのみ使用。セキュリティ機構は ocr.py と同方式だが**コードは自己完結**（ocr.py と共有モジュール化しない。関数単位デプロイのため）。
  - `background.png` — 背景画像（`.bg-container` が参照）。リネーム・削除しない。
  - vercel.json / package.json は存在しない（Vercel ゼロコンフィグ）。`api/requirements.txt` は実質空（標準ライブラリのみの宣言）。

## 開発フェーズ状況（v2.0）

| Phase | 内容 | 状態 |
|---|---|---|
| 0 | CLAUDE.md 全面更新・開発計画書のコミット | 完了（PR #2） |
| 1 | 計算エンジン v2.0（実務丸め・調整控除・区/都分計・lifeDedRes 修正・R7 税制） | 完了（PR #3） |
| 2 | 機能① UI 刷新（申告区分対応・折りたたみ入力・人数入力による精緻化） | 完了（PR #4） |
| 3 | 機能③ 住民税通知書ギャップ評価の精緻化（「申告後の振り返り」タブ新設） | 完了（PR #5） |
| 4 | 機能② 還付額予測 + 確定申告ギャップ評価 | 完了（PR #6） |
| 5 | AI 解説（api/explain.py） | 完了（PR #7） |
| 6 | 詳細仕様書（利用者向け使用方法の文書化を含む）・README v2.0 最終化・バージョン一本化 | **今ここ（実装済み・レビュー中）** |

- 進め方（承認事項 E）: **フェーズごとにブランチ + Vercel Preview で Naoto 確認 → 承認後に main へマージ**。
- 各フェーズの完了ゲート・詳細仕様は `docs/開発計画書_v2.0.md` §12 を参照。

## 重要：機能保全ルール（CRITICAL）

1. **明示的な指示がない限り、既存の機能・関数・要素 ID・定数・税率テーブルを簡略化・リファクタリング・削除・リネームしない。** 機能の無断欠落（サイレント・フィーチャーロス）が本プロジェクト最大の失敗モード。
2. **差分は外科的かつ最小限に。** 小さな変更のためにファイル全体やセクション全体を再生成しない。
3. **動作している既存コードを「改善」しない**（書式・スタイル・近代化など）。依頼があった場合のみ。
4. **要素 ID は API である。** ID の変更は全参照箇所を同時に更新する場合かつ指示があった場合のみ。現行 v2.0 の全 ID（変更禁止・要保全）:
   - 詳細入力: `taxMode`, `income`, `socialInsurance`, `basicDeduction`, `spouseDeduction`, `dependentDeduction`, `disabilityDeduction`, `earthquakeIns`, `newLifeIns`, `careMedIns`, `newAnnuityIns`, `medicalDeduction`, `realEstateRental`, `realEstateShort`, `realEstateLong`, `mortgageCredit`, `dividend`, `capitalGain`, `donation`
   - 詳細入力（Phase 2 追加・申告区分）: `bizIncomeSales`, `bizIncomeFarm`, `interestIncome`, `pensionIncome`, `pensionAge`, `miscBizIncome`, `miscOtherIncome`, `compTransferOnetime`, `mutualAidDeduction`, `specialParentDeduction`
   - 詳細入力（Phase 2 追加・人的控除の区分別人数）: `spouseType`, `depGeneral`, `depSpecific`, `depElderly`, `depElderlyLive`, `disGeneral`, `disSpecial`, `disLive`, `widowStatus`, `workingStudent`
   - 折りたたみカテゴリ（details 要素）: `catBiz`, `catRealEstate`, `catInterestDividend`, `catMisc`, `catTransfer`, `catBunri`, `catSocial`, `catPersonal`, `catLife`, `catOtherDed`（見出しサマリ: `sumBiz` ほか `sum*` 10 個）
   - かんたんモード入力: `siRate`, `simpleSpouse`, `simpleDepGeneral`, `simpleDepSpecific`, `simpleDepElderly`, `simpleDepElderlyLive`, `simpleDis`, `simpleDisSp`, `simpleDisLive`（コンテナ: `inputModeSeg`）
   - 結果: `resLimit`（非表示だが calculate() の書き込み対象・削除禁止）, `resLimitHero`, `resSalaryInc`, `resTotalIncome`, `resLifeDeduction`, `resTotalDeduction`, `resTaxableInc`, `resTaxRate`, `resResidentTaxYear`, `resAdjustCredit`, `resResidentTaxMonth`, `resDonationIncomeTax`, `resDonationResBasic`, `resDonationResSpecial`, `warningMessage`, `siEstimate`
   - OCR・照合: `ocrStatus`, `ocrPreview`, `ocrPreviewTable`, `verifyStatus`, `verifyResult`（Phase 3 で「申告後の振り返り」タブへ移設）
   - 振り返り入力（Phase 3 追加・通知書の値）: `noticeCityTax4`, `noticePrefTax4`, `noticeAdjustCredit`, `noticeTokurei`, `noticeKifuCity`, `noticeKifuPref`, `noticeKintou`, `noticeForest`, `noticeDonationActual`（フォーム: `catNoticeForm`）
   - 確定申告（Phase 4 追加）: `withholdingTax`, `forecastResult`, `shinkokuStatus`, `shinkokuTaxable`, `shinkokuKifu`, `shinkokuTotalTax`, `shinkokuWithholding`, `shinkokuRefund`, `shinkokuPayment`, `shinkokuDonationActual`, `shinkokuResult`（フォーム: `catShinkokuForm`）
   - AI 解説（Phase 5 追加）: `aiExplainJuminzeiWrap`, `aiExplainJuminzei`, `aiExplainShinkokuWrap`, `aiExplainShinkoku`（Wrap は評価成立時のみ表示・resetExplain/offerExplain が制御）
   - 問い合わせ: `inquiryType`, `inquiryName`, `inquiryContent`
5. **フロント/バックの暗黙契約を片側だけ変更しない:**
   - `GENSEN_MAP` の日本語 JSON キー（支払金額・社会保険料計・新生命保険料・介護医療保険料・新個人年金料・源泉徴収税額〔→ `withholdingTax`・Phase 4 で反映対象化〕）↔ `api/ocr.py` の GENSEN_PROMPT 出力キー（厳密一致が必要）
   - `JUMINZEI_MAP` の日本語 JSON キー（市区町村民税税額控除前所得割額・都道府県民税税額控除前所得割額・調整控除額・ふるさと特例控除額・寄附金税額控除市区町村/都道府県・均等割額・森林環境税額）↔ JUMINZEI_PROMPT 出力キー（厳密一致が必要）
   - `SHINKOKU_MAP` の日本語 JSON キー（課税される所得金額・所得税及び復興特別所得税の額・源泉徴収税額・還付される税金・納める税金・寄附金控除）↔ SHINKOKU_PROMPT 出力キー（厳密一致が必要）
   - AI 解説の送信キー（`explainPayload`）↔ `api/explain.py` の `SCHEMAS`（厳密一致が必要・未知キーはサーバーが 400 で拒否）: juminzei = `type, noticeCity4, noticePref4, sim4, adjustCredit, tokurei, cap, trueLimit, donationActual, taxRatePct, simLimit` / shinkoku = `type, taxable30, kifu28, actualReduction, simReduction, band, total49, wh48, refund, payment, predictedTotal, rate30Pct, simRatePct, trueLimit, donationActual, simLimit`。値は 0 以上の整数のみ（フロントは `nonNegInt()`＝`Math.max(0, Math.round(v))` で非負整数化してから送る。税率キーのみ Math.round）
   - フロントの base64 長ガード 4,000,000 文字 ↔ ocr.py の `MAX_BASE64_CHARS`
   - `taxMode` の値文字列 `'sogo'` / `'bunri'`
   - 「申告後の振り返り」は表示文字列ではなく `lastCalc`（calculate() 末尾で保持する主要値オブジェクト）を参照する。calculate() の変数名（totalResidentTax / cityTax / prefTax / adjustCredit / taxRate / limit / kifuLimitBase / donation）を変える場合は lastCalc と evaluateJuminzei() も同時更新
6. **inline イベント属性（onclick/onchange/onblur）でグローバル関数を直接呼ぶ方式を維持する。** ES modules 化・bundler 導入・関数リネームは全機能を無言で壊す。`window.onload = calculate` は代入式（addEventListener 化せずに別処理を足すと初期計算が消える）。
7. **コミット前に機能欠落がないことを確認する。** 以下がすべて残っていること:
   - タブ: 限度額シミュレーション / **申告後の振り返り** / 解説 / 本サイトのご利用について / プライバシーポリシー / お問い合わせ（6 タブ）
   - 全入力欄と全結果行（上記 ID 一覧）
   - 入力モード切替（かんたん / 詳細）と計算モード切替（総合課税 / 申告分離課税）
   - OCR: 源泉徴収票の自動入力（プレビュー→確認→反映の 2 段階）・住民税通知書/確定申告書の読み取り（フォーム反映→確認→突合の 2 段階）
   - 申告後の振り返り: 通知書④基準の突合・真の特例上限/(④−調整控除)×20%・真の限度額逆算・超過/余裕の表示・手入力フォールバック
   - 確定申告: 還付額予測（`forecastRefund()`）・申告書との突合（所得税軽減の実額 ±340 円帯判定・還付検算・税率実績ベースの限度額逆算）
   - AI 解説: 突合成立時のみ「AI解説を生成する」ボタン表示（`generateExplain()`・任意機能・数値サマリのみ送信・免責常時表示・返答は textContent で表示）
   - 限度額超過時の警告表示（`warningMessage`）
   - 数値の 3 桁区切り表示（`format` / `unformat` / フォーカス時の挙動）
   - 問い合わせメール生成（`sendEmail()` → `mailto:`）
   - 解説タブの計算ステップ説明（STEP 1〜10）
8. かんたんモードは詳細モードの input へ `setField()` で書き込む間接設計であり、**モード切替時に詳細入力値を意図的にゼロクリアする**（`estimateSimpleMode()` 内のハードコードされた ID リスト）。これはバグではなく仕様。新しい入力欄を追加したらこのリストへの追加要否を必ず検討する。

## UI・フォントルール

- **本文フォントは Meiryo UI を第一指定とする:**

  ```css
  font-family: "Meiryo UI", "メイリオ", Meiryo, "Segoe UI", sans-serif;
  ```

- 配色変数（`--primary-color`, `--accent-color` 等）を保全する。
- レスポンシブ実体値: `@media (max-width: 880px)` で .grid 1 カラム化、`@media (max-width: 480px)` で .row2 1 カラム化（※旧記載の 768px は誤り）。
- `.tabs` は sticky top:0 z-index:100、`.results-panel` は sticky top:76px（タブ高さと連動した手調整値）。

## 現行計算ルール（計算エンジン v2.0・現に有効）— 無断変更禁止

Phase 1 で有効化された実装（令和 7 年分以後の税制・住民税実務丸め対応）。**税法・税制改正に合わせた変更は必ず Naoto の承認を得てから行うこと。**

### 給与所得控除（`income` から算出・令和 7 年分以後）

| 給与収入 | 控除額 |
|---|---|
| ≤ 1,900,000 | 650,000（最低保障 65 万円） |
| ≤ 3,600,000 | 収入 × 0.3 + 80,000 |
| ≤ 6,600,000 | 収入 × 0.2 + 440,000 |
| ≤ 8,500,000 | 収入 × 0.1 + 1,100,000 |
| > 8,500,000 | 1,950,000 |

- 給与所得 = `max(0, 収入 − 給与所得控除)`
- 総合課税所得 = 給与所得 + 事業（営業等 `bizIncomeSales` + 農業 `bizIncomeFarm`）+ 不動産（賃貸）+ 利子 + 公的年金等の雑所得（`calcPensionIncome()` 速算表・65 歳判定）+ 雑（業務 + その他）+ 総合譲渡一時（`compTransferOnetime`・第一表⑪欄方式）+（総合課税モード時のみ配当）
- 事業・不動産・雑（業務/その他）・総合譲渡一時は**所得金額の直接入力**（申告書「所得金額等」欄と同値）
- 公的年金等速算表（令和2年分以後・他所得1,000万以下の区分）: 65歳未満 収入≤60万→0 / ≤130万→収入−60万、65歳以上 ≤110万→0 / ≤330万→収入−110万、以降共通 ≤410万→×0.75−27.5万 / ≤770万→×0.85−68.5万 / ≤1,000万→×0.95−145.5万 / 超→収入−195.5万
- ※給与所得控除の同じテーブルが `estimateSimpleMode()` にも複製されている。**両方を同時に更新すること。**

### 生命保険料控除（新制度・平成24年以降）

- 所得税用 `lifeDedInc`: 区分上限 40,000 円・計 120,000 円。≤20,000→全額 / ≤40,000→×0.5+10,000 / ≤80,000→×0.25+20,000 / それ以上→40,000
- 住民税用 `lifeDedRes`: 区分上限 28,000 円・計 70,000 円。≤12,000→全額 / ≤32,000→×0.5+6,000 / ≤56,000→×0.25+14,000 / それ以上→28,000
- 一般生命（`newLifeIns`）・介護医療（`careMedIns`）・個人年金（`newAnnuityIns`）の 3 区分を合算。
- 所得税用は課税所得の計算に、**住民税用は住民税の課税標準の計算に使用**（v1.4 の lifeDedRes 未使用バグは Phase 1 で解消済み）。

### 所得税: 所得控除合計・課税所得・税率

- 所得控除合計（所得税用） = 社会保険料 + 基礎控除 + lifeDedInc + 医療費控除 + 配偶者控除 + 扶養控除 + 障害者控除 + 地震保険料控除 + 小規模企業共済等掛金 + 寡婦(27万)/ひとり親(35万) + 勤労学生(27万) + 特定親族特別控除（金額入力）
- 課税所得 = `floor(max(0, 総合課税所得 − 所得控除合計) / 1000) × 1000`（**1,000 円未満切捨て**）
- 税率は課税所得の区分判定: ≤195万→5% / ≤330万→10% / ≤695万→20% / ≤900万→23% / ≤1,800万→33% / ≤4,000万→40% / それ超→45%

### 人的控除の区分別テーブル（`PERSONAL_DED` 定数・変更禁止）

| 区分 | 所得税 | 住民税 | 人的控除差（調整控除用） |
|---|---|---|---|
| 配偶者 一般 / 老人 | 38万 / 48万 | 33万 / 38万 | 5万 / 10万 |
| 扶養 一般 / 特定 / 老人 / 同居老親 | 38万 / 63万 / 48万 / 58万 | 33万 / 45万 / 38万 / 45万 | 5万 / 18万 / 10万 / 13万 |
| 障害者 一般 / 特別 / 同居特別 | 27万 / 40万 / 75万 | 26万 / 30万 / 53万 | 1万 / 10万 / 22万 |
| 寡婦 / ひとり親 | 27万 / 35万 | 26万 / 30万 | 1万 / 5万 |
| 勤労学生 | 27万 | 26万 | 1万 |

- **exact/近似の切替**: 区分別人数（`spouseType`, `dep*`, `dis*`）から計算した期待金額と金額欄（`spouseDeduction` 等）が一致していれば上表で精密計算。金額欄が手動編集され不一致なら近似（住民税額=所得税額〔配偶者のみ所得税額−5万円〕・人的控除差は基礎5万+配偶者5万のみ）にフォールバック
- `onPersonalCountChange()` が人数 → 金額欄への自動反映を担う。`estimateSimpleMode()` はかんたんモードの人数を詳細モードの人数欄にも同期する（精密計算を効かせるため）
- 特定親族特別控除: 住民税側は `min(45万, 入力額)`。**調整控除の人的控除差には含めない**

### 住民税所得割（区/都分計・実務丸め）

- 所得控除合計（住民税用） = 社会保険料 + `min(430,000, 基礎控除)` + lifeDedRes + 医療費控除 + 配偶者・扶養・障害者（上表の住民税額 or 近似） + 地震保険料控除/2 + 小規模企業共済等掛金 + 寡婦/ひとり親/勤労学生（住民税額） + `min(45万, 特定親族特別控除)`
- 課税標準は**各区分とも 1,000 円未満切捨て**（`floor1000`）: 総合分・分離配当（分離モード時）・株式譲渡・不動産短期/長期
- 税額控除前所得割額（通知書④対応）:
  - 市区町村民税 `cityTax` = 総合×6% + (配当+株譲渡)×3% + 不動産短期×5.4% + 長期×3%
  - 都道府県民税 `prefTax` = 総合×4% + (配当+株譲渡)×2% + 不動産短期×3.6% + 長期×2%
  - `totalResidentTax = cityTax + prefTax`（`resResidentTaxYear` に表示。**税額控除前**の値）
- **調整控除** `adjustCredit`: 人的控除差 = 基礎控除5万（基礎控除>0 時）+ 上表の区分別差額の合計（exact 時）または配偶者5万のみ（近似時）+ 寡婦/ひとり親/勤労学生の差。総合課税標準 ≤200 万は `min(差, 課税標準)×5%`、>200 万は `max((差 −(課税標準−200万))×5%, 2,500)`。人的控除差 0 なら 0。`resAdjustCredit` に表示。

### ふるさと納税限度額

```
限度額 = ((所得割額 − 調整控除) × 20%) / (1 − 0.10 − 所得税率 × 1.021) + 2000
```

- 特例分上限ベース `kifuLimitBase` = **調整控除後**の所得割額（住宅ローン控除等の他の税額控除は差し引かない）
- 寄付額（`donation`）入力時: 対象寄付額 = `max(0, 寄付額 − 2000)`、所得税控除 = ×税率×1.021、住民税基本分・特例分は**市区町村 3/5・都道府県 2/5 に按分し各々 1 円未満切上げ**して合算（通知書と同じ丸め）。特例分が `kifuLimitBase × 20%` 超なら打ち切り + `warningMessage` 表示。

### 丸め（実務準拠）

1. 課税所得・住民税課税標準: 1,000 円未満切捨て
2. 寄附金税額控除（基本分・特例分）: 区/都別に 1 円未満切上げ
3. 画面表示: 直前に `Math.floor(n).toLocaleString()`
- 所得割の 100 円未満切捨ては税額控除**後**（通知書⑥）に適用されるもので、税額控除前④を表示する本アプリには現れない（解説タブ STEP 7 に明記済み）

### 基準テスト値 v2.0（現に有効・MUST REPRODUCE）

デフォルト入力（給与収入 5,000,000 / 社会保険料 750,000 / 基礎控除 680,000、その他 0、総合課税）:

| 項目 | 期待値 |
|---|---|
| 給与所得控除後金額 | 3,560,000 円 |
| 所得控除額合計（所得税用） | 1,430,000 円 |
| 課税所得額 | 2,130,000 円 |
| 適用所得税率 | 10 % |
| 住民税所得割額（年・税額控除前） | 238,000 円（区 142,800 + 都 95,200） |
| 住民税（月額目安） | 19,833 円 |
| 総所得金額（総合課税分・resTotalIncome） | 3,560,000 円 |
| 調整控除（resAdjustCredit） | 2,500 円 |
| **寄付金限度額（目安）** | **61,029 円**（内部値 ≈ 61,029.954） |

- 履歴: v1.4 エンジンの旧基準値は 61,656 円（調整控除なし・丸めなし）。61,029 円との差は仕様変更によるもので回帰バグではない。
- `calculate()`・各テーブル・限度額式に触れた後は、コミット前に必ず再検証する（簡易 Python チェック可）。
- 実データ受け入れテスト: `docs/private/検証データ_令和7年分.md`（**非公開・コミット禁止**）の期待値（通知書④ 1,350,800 円・特例控除 266,897 円・真の限度額 480,910 円等）を Phase 1〜4 の各コミット前に再検証する。

## 申告後の振り返り（Phase 3・現に有効）— 評価ルール

- 突合基準: 通知書の**税額控除前所得割額④**（区+都）↔ `lastCalc.totalResidentTax`。判定は円単位（±100 円=一致 / ±1,000 円=ほぼ一致 / 超=差あり+要因表示）。⑥（税額控除後・100 円未満切捨て）は比較に使わない
- 特例控除の上限 = `(④計 − 調整控除) × 20%`（調整控除は通知書値、未入力ならシミュレーション値で代用）
- 真の寄付限度額 = `上限 ÷ (0.9 − 所得税率 × 1.021) + 2,000`（税率は lastCalc.taxRate）
- 摘要の「ふるさと特例控除額」< 上限 → 限度内: 「あと寄付できた額 = 真の限度額 − 実寄付額」を表示。上限で打ち切り → 「超過分 = 実寄付額 − 真の限度額」「自己負担増 ≈ 超過分 × 特例割合」を表示
- 特例控除の理論値検算は `expectedTokurei()`（calculate() と同じ区/都別切上げ・整数演算）を使用
- OCR は 2 段階方式: `showJuminzeiResult()` が JUMINZEI_MAP に従いフォームへ反映 → ユーザー確認 → `evaluateJuminzei()` 実行

## 確定申告の予測・突合（Phase 4・現に有効）— 評価ルール

- 予測税額 = `max(0, 速算表(課税所得〔寄附金控除=寄付−2,000 を所得控除として適用・千円未満切捨て〕) + 分離課税分 − 住宅ローン控除) × 復興税込み`。復興特別所得税は基準所得税額 × 2.1% の**円未満切捨て**を別途加算
- 分離課税の所得税率: 株式譲渡・分離配当 15% / 不動産短期譲渡 30% / 長期譲渡 15%（課税標準は住民税と同じ千円未満切捨て値 = lastCalc.std* を使用）
- 予測還付 = 源泉徴収税額(`withholdingTax`) − 予測税額（正なら還付・負なら 100 円未満切捨てで納付）
- 所得税軽減の実額（申告後） = `(速算表(floor1000(30欄+28欄)) − 速算表(30欄)) × 1.021`。比較対象は**シミュレーション理論値 `computeIncomeTaxProjection().reduction`（速算表差分・区分またぎ対応）**であり、単一税率の簡易式は判定に使わない。一致判定の誤差帯は `±(999円 × max(限界税率) × 1.021 + 2円)`（33%区分で ≈±339 円。課税所得の千円未満切捨てに伴う構造誤差帯）。限度額タブの簡易表示が区分またぎで理論値とずれる場合は「シミュレーションの誤りではない」旨を別途注記
- 還付検算 = 48欄 − 49欄（正=還付は 1 円単位 / 負=納付は 100 円未満切捨て）
- 限度額逆算（所得税実績ベース） = `lastCalc.kifuLimitBase × 20% ÷ (0.9 − 30欄の限界税率 × 1.021) + 2,000`（住民税は理論値代用と明示。通知書④からの逆算がより正確である旨を常時表示）
- lastCalc には Phase 4 で sogoIncome / totalDeductionInc / mortgageCredit / stdDividend / stdCapGain / stdReShort / stdReLong を追加済み
- 計算関数: `calcProgressiveTax()`（速算表）/ `marginalRate()` / `computeIncomeTaxProjection()`。速算表の控除額（97,500〜4,796,000）は税率テーブルと同様に変更禁止

## v2.0 以降の予定

詳細は `docs/開発計画書_v2.0.md`。

- Phase 6（詳細仕様書・README 最終化・バージョン一本化）で v2.0 の計画スコープは完了
- 政令市対応（市 8%/県 2%・按分 4/5・1/5）は v2.1 送り

## 解説の同期ルール（計算過程の可視化）

- 「解説」タブ（STEP 1〜10）で計算手順と結果の根拠を詳細に説明する。**桁の丸め方についても必ず触れること。**
- 計算ロジック（税率・控除・限度額式・丸め方）を変更したら、**同一コミット内で**解説タブの該当 STEP と数式表示を更新し、実際の計算結果と矛盾させない。
- v2.0 で「申告後の振り返り」タブを追加したら、同タブの説明も同期対象に含める。
- 「本サイトのご利用について」「プライバシーポリシー」タブは実装と乖離したら更新する。**機能②③（書類アップロード）を本番に出す Phase 3・Phase 4 では、プライバシーポリシーの該当記述追加を同一コミットで行う。**

## AI 機能のアーキテクチャ

- **OCR（実装済み）**: `api/ocr.py` — `gemini-2.5-flash-lite`（`GEMMA_MODEL` 環境変数で変更可）への薄いプロキシ。type=`gensen`（源泉徴収票 6 項目）/ `juminzei`（住民税通知書）。オリジン検証（Origin 必須・同一オリジン/ALLOWED_ORIGINS/localhost のみ）・IP あたり 10 req/分・MIME 検証・base64 4M 文字ガード・キーは `GEMMA_API_KEY`（x-goog-api-key ヘッダ送信、URL クエリ禁止）。画像は保存しない。
- **Phase 3 実装済み**: JUMINZEI_PROMPT を 8 項目（④区/都・調整控除・ふるさと特例控除・寄附金控除区/都・均等割・森林環境税）に拡張。GENSEN/JUMINZEI 両プロンプトに**個人情報（氏名・住所・宛名番号・個人番号）を読み取らない指示**を明記。
- **Phase 4 実装済み**: type=`shinkoku`（確定申告書第一表・申告内容確認票）を追加（6 項目: 30欄・49欄・48欄・還付/納付・28欄）。個人番号は抽出対象に含めず読み取らない指示を明記。UI でマスキング・申告内容確認票の利用を推奨。
- **AI 解説（Phase 5 実装済み）**: `api/explain.py`。**受信 JSON は数値・列挙値のみの厳密スキーマ**（`SCHEMAS`。自由文字列・未知キー・非整数・負値・10^12 超を 400 で拒否。税率キーは速算表区分の列挙値のみ）、プロンプトは**サーバー側で組み立て**（クライアント文字列を埋め込まない）、`maxOutputTokens: 1500`・temperature 0.4、独立レート制限 `EXPLAIN_RATE_LIMIT`（省略時 **5 req/分/IP**・OCR より厳しい）+ インスタンス全体のサーキットブレーカー `EXPLAIN_GLOBAL_RATE_LIMIT`（省略時 **30 req/分**・IP 識別に依存しない課金防波堤）、本文サイズ上限 **10,000 バイト**（画像の送り込み拒否）、オリジン検証・エラー処理・`x-goog-api-key` ヘッダは ocr.py と同方式。フロントは突合成立時のみボタン表示 → `generateExplain()` が POST → 返答テキストは **textContent で表示（HTML として解釈させない）**+「AI 生成の参考情報であり税務助言ではない」免責を常時表示。
- **課金の目安**（flash-lite・150 円/USD）: OCR 1 回 ≈ 0.03〜0.07 円、AI 解説 1 回 ≈ 0.1 円。予算アラート月 6,000 円設定済み（SECURITY.md）。**無料枠は使わない**（無料ティアは入力がモデル学習に利用されるため）。
- モデルは原則 Google 公開のオープンソースモデルだが、**Naoto の承認があれば非 OSS も採用可**（現行 gemini-2.5-flash-lite は承認済み）。
- プライバシー方針との整合: 計算用の数値入力はクライアント完結。画像/PDF 送信は任意機能としてポリシーに明記。個人情報を URL パラメータ・クエリ文字列に含めない。AI 解説に送るのは**計算値サマリのみ**（氏名・住所等は送らない）。

## Git ワークフロー

- **v2.0 開発中のフロー（承認事項 E）**: フェーズごとに `git pull origin main` → 作業ブランチ作成 → コミット → push → **Vercel Preview で Naoto 確認 → 承認後に main へマージ**。main への直 push は行わない（main push = 本番デプロイのため）。
- コミットメッセージ種別: `feat:` / `fix:` / `docs:` / `chore:`（例: `feat: v2.0 Phase 1 — 計算エンジン刷新`）
- リリースはタグ付け: `git tag -a vX.Y -m "..."` → `git push origin vX.Y`。ホットフィックスは vX.Y.Z。※初期コミットを指す迷子タグ `v1.10.2` が存在する（別プロジェクトのタグ運用の誤混入とみられる）。扱いは Naoto の指示を待つこと。
- `main` への force-push は禁止。**差分を提示せずにコミットしない。**
- **個人データ保護（最重要）**: `docs/private/` は実データ検証資料の置き場で **.gitignore 済み・絶対にコミットしない**。docs 配下のコミットは `git add docs/<ファイル名>` の**ファイル単位のみ**。`git add docs/` や `git add -A` は使用禁止。コミット前に `git status` で private が現れないことを確認する。

## ローカル開発・テスト

- 計算機能のみなら `index.html` をブラウザで直接開けば確認できる（`background.png` が同階層に必要。無くても計算機能には影響しない）。
- OCR・AI 解説を含む確認は `vercel dev` が必要。API は `curl` の POST でエンドポイントを個別テストする。
- コミット前チェック: ①基準テスト値の再現（Python） ②実データ受け入れテスト（`docs/private/`、Phase 1 以降） ③機能保全チェックリスト（保全ルール 7.）

## 参照（税制・根拠）

- 総務省「ふるさと納税のしくみ（寄附金控除）」/「森林環境税」
- 国税庁「生命保険料控除」「No.1155 復興特別所得税」「No.1199 基礎控除」「No.1177 特定親族特別控除」「No.1600 公的年金等の課税関係」
- 国税庁「令和7年度税制改正による所得税の基礎控除の見直し等について」（基礎控除 95/88/68/63/58 万円区分・給与所得控除最低 65 万円）
- 特例控除上限は**調整控除後**の所得割額 × 20%（大津市・横浜市の公式解説で確認）。税額控除の端数は区/都別に 1 円未満切上げ（昭和 38 年自治省通達に基づく実務）
- 復興特別所得税（所得税額 × 2.1% → 係数 1.021）

## コミュニケーション方針

- 変更は適用前に「対象差分」として説明する。
- 機能かバグか判断がつかないときは、勝手に直さず**必ず質問する**（例: `#inquiryName` の `inputmode="numeric"` は氏名欄なのに数字キーボード指定。未確認事項）。
- 税額・限度額の数値に関する回答は、検証計算（簡易 Python 等）を示してから結論を述べる。
- 日本語で回答する。
