# Battery DSL

日本語DSLで電池モデル、物性パラメータ、実験条件を記述し、PyBaMMで実行できる
計算結果CSVへ変換します。Pythonは固定のPyBaMM APIとして使い、Node CLIがそのAPIを呼び出します。

## 実行

```sh
npm install
python -m pip install pybamm pandas
npm run sample
```

生成物:

- `build/sample.ir.json`: 正規化済みIR
- `results/sample.csv`: PyBaMMで計算した時系列結果

任意のDSLファイルを計算する場合:

```sh
npm run compile -- path/to/cell.bry --ir build/cell.ir.json --output results/cell.csv
```

Pythonコマンドを指定する場合:

```sh
PYTHON=.venv/bin/python npm run compile -- path/to/cell.bry --output results/cell.csv
```

CSVには取得できた変数だけが出力されます。PyBaMMのバージョンやモデル設定で変数名が
変わるため、生成コードは以下の計算量ごとに候補名を順に探します。

Pythonスクリプト自体を確認したい場合は、従来通り生成できます。

```sh
npm run compile -- path/to/cell.bry --ir build/cell.ir.json --pybamm build/cell.py
```

## 探索・最適化の手順

1. CSV全体評価器

   生成済みCSVから安全性・劣化・性能の指標を集計します。

   ```sh
   npm run sample
   npm run evaluate:sample
   ```

   出力は `results/sample.metrics.json` です。

2. DSLパラメータ化

   探索器が扱いやすい設計変数JSONから、日本語DSLを生成します。

   ```sh
   npm run design:sample
   npm run compile -- build/sample.from-design.bry --ir build/sample.from-design.ir.json --output results/sample.from-design.csv
   ```

3. 制約付きDSL生成器

   制約範囲内の設計変数JSONとDSLをまとめて生成します。

   ```sh
   npm run design:random
   ```

   出力は `build/generated-designs/` 配下です。

4. 実験ランナー

   1つの設計案について、DSL生成、IR生成、PyBaMM実行、CSV評価までをtrialディレクトリにまとめます。

   ```sh
   npm run trial:sample
   ```

   出力は `build/trials/sample/` 配下です。

5. ランダムサーチ

   制約付きに生成した設計案を複数trialとして実行し、スコア順に集計します。

   ```sh
   npm run search:random
   ```

   出力は `build/search/random/summary.json` です。

6. Optuna

   ランダムサーチと同じtrial成果物を使い、Optunaで設計変数を提案します。

   ```sh
   # python -m pip install optuna
   npm run search:optuna
   ```

   出力は `build/search/optuna/summary.json` です。

7. ランダムサーチとOptunaの可視化

   試行回数1〜10回について、各trialのスコアと、その時点までのベストスコアを比較できます。

   ```sh
   # python3 python/random_search.py --out-dir build/search/random --trials 10 --seed 1
   # python3 python/optuna_search.py --out-dir build/search/optuna --trials 10 --seed 1
   npm run search:visualize
   ```

   生成物:

   - `build/search/visualization/score_progress.svg`: スコア推移グラフ
   - `build/search/visualization/search_progress.csv`: 試行ごとのスコア、best-so-far、改善量
   - `build/search/visualization/improvement_summary.json`: 手法ごとの初回、最終、ベスト、改善量

## 固定DSLのRL環境

まずは固定DSLと生成済みCSVを使い、時系列を再生する最小のRL環境を用意しています。

```sh
npm run sample
npm run rl:sample
```

`python/rl_env.py` の `FixedBatteryDslEnv` は、外部のGym依存なしで `reset()` と
`step(action)` を提供します。現段階では行動は記録されますがPyBaMM計算には反映されません。
観測は電圧、濃度、過電圧、発熱、リチウム析出、SEI成長です。報酬は時間経過、電圧範囲違反、
SEI成長、リチウム析出増加、発熱、過電圧をペナルティとして計算します。

## CSV全体評価

探索や最適化の前段として、CSV全体から安全性・劣化・性能の指標を集計できます。

```sh
npm run evaluate:sample
```

生成物:

- `results/sample.metrics.json`: CSV全体の評価指標と総合スコア

評価器は最終行だけではなく、途中の電圧違反、リチウム析出の最大値と増分、SEI成長、
発熱ピーク、過電圧、途中終了、NaNを見ます。温度、応力、容量の列がCSVにある場合は、
それらも追加で評価します。

`requested_metrics` には、確認用の主要指標をまとめて出力します。

- 放電容量
- 放電エネルギー
- SEI成長量
- リチウム析出量
- 最大温度
- 正極・負極リチウム濃度の変動幅

N/P比とエネルギー密度は、CSVだけでは必要な電極面積、活物質容量、セル質量・体積が
不足するため、現時点では `null` と理由を出力します。

## DSLパラメータ化

探索器が自然言語DSLを直接いじらなくて済むように、設計変数JSONからDSLを生成できます。

```sh
npm run design:sample
npm run compile -- build/sample.from-design.bry --ir build/sample.from-design.ir.json --output results/sample.from-design.csv
```

入力:

- `designs/sample.design.json`: 電極、セパレータ、熱条件、充放電条件などを含む設計JSON

出力:

- `build/sample.from-design.bry`: 既存DSL文法に従うDSL

この層を挟むことで、次のランダムサーチやOptunaはJSONの数値範囲だけを探索できます。

## 制約付きDSL生成

探索候補として、制約範囲内の設計変数JSONとDSLをまとめて生成できます。

```sh
npm run design:random
```

生成物:

- `build/generated-designs/manifest.json`
- `build/generated-designs/design_0000.design.json`
- `build/generated-designs/design_0000.bry`

既定では、PyBaMMで失敗しにくいように `DFN` / `SPMe`、`OKane2022`、互換のある劣化モデル、
現実的な電極厚さ、電極空隙率、粒子半径、活物質体積分率、離散候補から選ぶ反応速度倍率、
セパレータ厚さ、セパレータ空隙率をサンプリングします。熱条件と実験条件は、
設計同士を同じ条件で比較するために固定値です。

反応速度倍率は材料物性を自由連続値で作らないため、既定では `0.5`, `1.0`, `1.5`, `2.0` の
候補から選びます。

固定値:

- 熱: 集中定数、周囲温度25C、初期温度25C
- 実験: 2C充電、4.2V保持、C/50終了、5分休止、2C放電、2.5V終了、100サイクル

範囲や固定値を変える場合は `python/generate_design.py --space path/to/space.json` で
探索空間JSONを指定できます。

## 実験ランナー

1つの設計案をtrialディレクトリにまとめて実行できます。

```sh
npm run trial:sample
```

生成物:

- `build/trials/sample/design.json`: 入力設計変数
- `build/trials/sample/input.bry`: 生成DSL
- `build/trials/sample/ir.json`: 正規化IR
- `build/trials/sample/result.csv`: PyBaMM結果
- `build/trials/sample/metrics.json`: CSV全体評価
- `build/trials/sample/status.json`: 成功、失敗、タイムアウト、スコア
- `build/trials/sample/compile.stdout.txt`: Node/Python実行ログ
- `build/trials/sample/compile.stderr.txt`: 警告やエラー

既存DSLを直接実行する場合:

```sh
python3 python/run_trial.py --dsl sample.bry --trial-dir build/trials/from-dsl
```

PyBaMMを走らせず、IRとPythonスクリプト生成までで止める場合:

```sh
python3 python/run_trial.py --design designs/sample.design.json --trial-dir build/trials/dry --compile-only
```

## ランダムサーチ

制約付きに生成した設計案を複数trialとして実行し、スコア順にまとめます。

```sh
npm run search:random
```

生成物:

- `build/search/random/trial_0000/`: 1件目のtrial成果物
- `build/search/random/trial_0001/`: 2件目のtrial成果物
- `build/search/random/summary.json`: 全trialのステータス、スコア、ベスト候補

まずコンパイルだけ確認する場合:

```sh
python3 python/random_search.py --out-dir build/search/dry --trials 5 --seed 1 --compile-only
```

PyBaMM実行まで含める場合は時間がかかります。`--timeout-s` で1 trialあたりの制限時間を指定できます。

## Optuna探索

ランダムサーチと同じtrial成果物を使い、設計変数の提案をOptunaで行います。

```sh
python -m pip install optuna
npm run search:optuna
```

生成物:

- `build/search/optuna/trial_0000/`: 1件目のtrial成果物
- `build/search/optuna/summary.json`: 全trialのステータス、スコア、ベスト候補、Optunaのbest params

SQLiteにstudyを保存して再開可能にする場合:

```sh
python3 python/optuna_search.py \
  --out-dir build/search/optuna \
  --trials 10 \
  --storage sqlite:///build/search/optuna/study.db \
  --study-name battery-dsl
```

## 探索結果の可視化

ランダムサーチとOptunaの `summary.json` から、試行回数ごとの改善を可視化できます。
`summary.json` はスコア順に並んでいるため、可視化スクリプトは `trial_0000` などの番号で
時系列に戻してから集計します。

```sh
npm run search:visualize
```

既定では `build/search/random/summary.json` と `build/search/optuna/summary.json` を読み、
1〜100回目までを `build/search/visualization/` に出力します。

10〜100回目だけを可視化する場合:

```sh
python3 python/visualize_search.py \
  --random-summary build/search/random/summary.json \
  --optuna-summary build/search/optuna/summary.json \
  --out-dir build/search/visualization-10-100 \
  --start-trial 10 \
  --end-trial 100
```

生成物:

- `score_progress.svg`: ランダムサーチとOptunaの各trialスコア、best-so-farの比較
- `search_progress.csv`: グラフの元データ、放電容量、放電エネルギー、SEI成長量、リチウム析出量、最大温度
- `search_progress.json`: グラフの元データJSON
- `improvement_summary.json`: 初回スコアからベストスコアまでの改善量

- 電極内リチウム濃度
- 電解液濃度
- 過電圧
- 端子電圧
- 発熱
- リチウム析出
- SEI成長

## DSL例

```text
電池「試作セル」を定義する。

モデルはDFN。
基準パラメータはOKane2022。

正極:
  厚さは75um。
  空隙率は0.30。
  粒子半径は5um。
  活物質体積分率は0.60。
  反応速度倍率は1。

負極:
  厚さは85um。
  空隙率は0.32。
  粒子半径は6um。
  活物質体積分率は0.60。
  反応速度倍率は1。

セパレータ:
  厚さは25um。
  空隙率は0.47。

熱:
  モデルは集中定数。
  周囲温度は25C。
  初期温度は25C。

劣化:
  SEIは溶媒拡散律速。
  リチウム析出は一部可逆。

実験:
  2Cで4.2Vまで充電する。
  4.2Vで電流がC/50になるまで保持する。
  5分休止する。
  2Cで2.5Vまで放電する。
  これを100回繰り返す。
```
