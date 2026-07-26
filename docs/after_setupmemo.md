# RunPod 環境構築 実施記録

実施日: 2026-07-26（時刻はすべて UTC）
対象: Day7 演習（GRPO による短歌生成の強化学習）を RunPod 上の固定環境で動かす

関連ドキュメント:
- [`make_environment.md`](./make_environment.md) — 設計と根拠、チケット
- [`setup_runpod.md`](./setup_runpod.md) — 実行手順書

---

## 1. 到達点

**Part 1（RunPod 初期設定）と Part 2（探索）が実質完了。** Day7 が RunPod 上で動作することを確認した。

| 工程 | 状態 |
|---|---|
| T-01 アカウント設定・SSH鍵 | ✅ 完了 |
| T-02 Network Volume | ✅ 完了 |
| T-03 ベースイメージ digest 取得 | ✅ 完了 |
| T-04 探索・依存確定 | ✅ 完了（学習は実行中） |
| T-05 entrypoint.sh | ⛔ **不要と判明**（ベースイメージが提供） |
| T-06 Dockerfile | ✅ 完了 → [`docker/Dockerfile`](../docker/Dockerfile) |
| T-07 ビルドと push | ✅ 完了 → `kanedayutaro/day7-grpo:v1`（ローカル検証済み） |
| T-08〜T-11 | 未着手 |

---

## 2. 確定したリソース

| 項目 | 値 |
|---|---|
| CLI | `runpodctl` 2.7.2 → `C:\Users\yutar\.local\bin\runpodctl.exe` |
| API キー保存先 | `~/.runpod/config.toml`（`.env` の `RUNPOD_API_KEY` から設定） |
| 登録 SSH 鍵 | `runpodctl-ssh-key`（CLI が自動生成、`~/.runpod/ssh/`）<br>`yutar@yk`（`~/.ssh/devbox_rsa`） |
| データセンター | **EU-RO-1**（ルーマニア） |
| Network Volume | id `7quyajpw95` / name `llm-basic` / **20 GB** |
| テンプレート | id `c7gcg4w7v6` / name `day7-explore` |
| 探索用 Pod | id `dcje3jfnvkofs3` / RTX 4090 / Secure / **$0.69/hr** |
| Pod 接続先 | `unsloth@213.173.109.34 -p 18284` |
| 自動停止 | 2026-07-26 05:55 UTC |
| **ベースイメージ digest** | `unsloth/unsloth@sha256:f21629b9ae4ed11231768edfaed0f40d41d85d6ea9a71e8096a3d96ea0311772`<br>（linux/amd64: `sha256:9cc97606fc386b4b13455285eb7bd2668f51530988a9c2578707fe6cdfc46123`） |

SSH 接続コマンド:

```powershell
ssh -i "$env:USERPROFILE\.runpod\ssh\runpodctl-ssh-key" -p 18284 unsloth@213.173.109.34
```

---

## 3. データセンターと GPU の調査結果

### Network Volume 対応データセンター（18箇所のみ）

```
AP-IN-2, AP-JP-1, CA-MTL-3, CA-MTL-4, EU-CZ-1, EU-FR-1, EU-RO-1,
EUR-IS-1, EUR-IS-3, EUR-NO-1, EUR-NO-2, US-CA-2, US-IL-1, US-MD-1,
US-MO-2, US-NC-1, US-NE-1, US-TX-3
```

最初に選んだ **EU-SE-1 はこのリストに含まれず**、Volume を作成できなかった。
このリストは、非対応DCを指定して `network-volume create` を叩くとエラーに列挙される。

### 対応DC内の GPU 在庫（実測）

| DC | GPU | 在庫 |
|---|---|---|
| **EU-RO-1** | **RTX 4090 (24GB)** | **High** ← 採用 |
| EU-RO-1 | RTX 5090 (32GB) | Medium |
| EU-CZ-1 / EUR-IS-1 / EUR-NO-1 / US-CA-2 / US-IL-1 | RTX 4090 ほか | すべて Low |

- **RTX A5000（最安 $0.16〜0.27/hr）は対応DCのどこにも在庫が無い**
- **AP-JP-1（日本）は H200 SXM / H100 SXM のみ**。レイテンシは最良だが $2〜4/hr 帯で Gemma3 1B には過剰

「Low より上」は EU-RO-1 だけだったため、可用性を優先して EU-RO-1 を選択した。

### 価格（参考）

| GPU | Community | Secure |
|---|---|---|
| RTX 4090 (24GB) | $0.34/hr | $0.69/hr |
| RTX 5090 (32GB) | $0.69/hr | $0.99/hr |
| RTX A6000 (48GB) | $0.33/hr | $0.49/hr |
| RTX A5000 (24GB) | $0.16/hr | $0.27/hr |
| Network Storage | \$0.07/GB/月（1TB未満） | 同左 |

---

## 4. ベースイメージ `unsloth/unsloth` の中身

`docker buildx imagetools inspect` で取得（**Docker Desktop の起動は不要**、レジストリに直接問い合わせる）。
これが本作業で最も価値のある調査結果で、設計判断を複数ひっくり返した。

```
created:    2026-05-31
Entrypoint: ["/usr/local/bin/entrypoint.sh"]
User:       unsloth:runtimeusers          ← root ではない
WorkingDir: /workspace
ExposedPorts: 22/tcp, 8000/tcp, 8888/tcp
Env:
  VIRTUAL_ENV=/opt/venv                   ← システム Python ではない
  PATH=/home/unsloth/.local/bin:/home/unsloth/.bun/bin:/opt/venv/bin:/usr/local/cuda/bin:...
  HF_HOME=/workspace/.cache/huggingface   ← 既に volume を向いている
  UNSLOTH_VLLM_STANDBY=1                  ← Day7 の要件が既に設定済み
  UNSLOTH_DOCKER=1
  HF_HUB_ENABLE_HF_TRANSFER=1
  CUDA_HOME=/usr/local/cuda
  LD_LIBRARY_PATH=/usr/local/cuda-12.8/lib64:/opt/venv/lib/python3.12/site-packages/torch/lib:...
```

同梱物: Node.js v24.1.0 / Bun 1.1.34 / llama.cpp portable / `~/.tmux.conf`
実体は **unsloth studio**（ブランチ `feature/docker-studio-0.1.43-beta-2026.5.9`）。

### 実行ユーザーについて

```
uid=1001(unsloth) gid=1001(unsloth) groups=1001(unsloth),27(sudo),102(runtimeusers)
```

sudo グループには所属しているが、**`sudo` はパスワードを要求するため実質使えない**。
`/usr/local/etc/` などへの書き込みは Docker ビルド時（`USER root`）に行う必要がある。

### 導入済みパッケージ（実測）

| パッケージ | イメージのバージョン | Day7 のピン |
|---|---|---|
| torch | **2.10.0+cu128** | — |
| transformers | **4.57.6** | 4.56.2 |
| trl | **0.23.1** | 0.22.2 |
| vllm | **0.16.1.dev0+g89a77b108** | 0.10.2 |
| unsloth | 2026.5.9 | — |
| unsloth_zoo | 2026.5.5 | — |
| peft | 0.18.1 | — |
| datasets | 4.3.0 | — |
| triton | 3.6.0 | — |
| bitsandbytes | 0.49.1 | — |
| xformers | 0.0.35 | — |
| **mecab** | **0.996.13** | （`mecab-python3` を想定） |
| **unidic-lite** | **未導入** → 1.0.8 を追加 | 必要 |

CUDA 12.8 / Python 3.12.3 / bf16 対応 = True

**すべて Day7 のピンより新しい。** 計画の方針どおり、上流が検証済みの組み合わせを崩さず、
イメージ側のバージョンのまま実行した。**結果として問題なく動作している。**

### `uv pip check` の結果

6件の不整合が報告されたが、**いずれも Day7 と無関係**（unsloth studio が持ち込んだもの）。

```
data-designer-config  requires rich>=13.7.1,<15    → 15.0.0 installed
openenv-core          requires gradio>=4.0.0       → not installed
executorch            requires torch>=2.9.0,<2.10.0 → 2.10.0+cu128 installed
trackio               requires huggingface-hub>=1.10.0,<2 → 0.36.2 installed
cuda-python           requires cuda-bindings~=12.8.0 → 12.9.4 installed
descript-audiotools   requires protobuf>=3.9.2,<3.20 → 6.33.6 installed
```

torch / transformers / trl / unsloth / vllm / peft には影響しないため許容とした。

---

## 5. 遭遇した問題と解決

### 5-1. EU-SE-1 で Network Volume を作成できない

**症状**: `create network volume: Data center "EU-SE-1" not found or does not support network volumes`
**原因**: Network Volume は一部のデータセンターでしか使えない
**解決**: エラーメッセージに対応DCの一覧が出るので、その中から選び直す（→ EU-RO-1）

### 5-2. ⚠️ SSH が `Permission denied (publickey)` になる ← 最も時間を溶かした

**症状**: sshd は応答する（OpenSSH 9.6p1 の banner が返る）が、公開鍵が拒否される

**当初の誤った推測**:
`pod create --docker-args` に渡した sshd 起動スクリプト中の `$PUBLIC_KEY` が
ホスト側で空文字に展開され、`authorized_keys` が空になったのだろう、と考えた。
→ `template create --docker-start-cmd`（配列形式）に変えて Pod を作り直したが、**症状は変わらなかった**。

**真の原因**: **`root@` で接続していたこと。** イメージの実行ユーザーは `unsloth` である。

**解決**: `ssh unsloth@<ip> -p <port>` で一発で通った。

**教訓**:
- `--docker-args` / `--docker-start-cmd` はいずれも**そもそも実行されていなかった**。
  イメージが `ENTRYPOINT` を定義している場合、start command はその引数として渡るだけである。
- sshd が動いていたのは**イメージの entrypoint が立てていた**から。
  つまり `PUBLIC_KEY` の展開もイメージ側が正しく行っており、こちらで何もする必要が無かった。
- **カスタムイメージを使う前に、まず `docker buildx imagetools inspect` で
  ENTRYPOINT と User を確認すべきだった。** これを先にやっていれば Pod の作り直し（約15分・$0.15）は不要だった。

### 5-3. SSH で入ると `python: command not found`

**原因**: **SSH セッションは Dockerfile の `ENV` を継承しない。** `/opt/venv/bin` が PATH に無い。
これは計画書 T-05 で事前に警告していた事象が、そのまま現実に起きたもの。

**暫定対処**: 実行のたびに明示する

```bash
export PATH=/opt/venv/bin:$PATH
export VIRTUAL_ENV=/opt/venv
```

**恒久対処**: 自作イメージで `/etc/profile.d/10-day7.sh` を配置する（T-06 に反映済み）

### 5-4. `MeCab.Tagger()` が失敗する

**症状**: `RuntimeError: param.cpp(70) [ifs] no such file or directory: /usr/local/etc/mecabrc`

**原因**: イメージに入っているのは Day7 が想定する `mecab-python3` ではなく、
別配布の **`mecab` 0.996.13**。こちらは `/usr/local/etc/mecabrc` を要求するが、そのファイルが無い。
辞書自体は `unidic-lite` 側（`/opt/venv/lib/python3.12/site-packages/unidic_lite/dicdir`）にある。

**解決**: 辞書を指す mecabrc を生成し、環境変数 `MECABRC` で渡す（`sudo` が使えないため）

```bash
DIC=/opt/venv/lib/python3.12/site-packages/unidic_lite/dicdir
printf 'dicdir = %s\n' "$DIC" > /workspace/repo/etc/mecabrc
export MECABRC=/workspace/repo/etc/mecabrc
```

`day7_grpo.py` にはこの処理を `_ensure_mecabrc()` として組み込み済みで、
`MECABRC` も `/usr/local/etc/mecabrc` も無ければ自動生成する。

**動作確認**: 百人一首の例で `score_tanka` が期待値どおり **5.0** を返すことを確認。

```
ひさかたの   -> ひさかたの      mora=5 (target 5)
光のどけき   -> ひかりのどけき   mora=7 (target 7)
春の日に    -> はるのひに      mora=5 (target 5)
しづ心なく   -> しずこころなく   mora=7 (target 7)
花の散るらむ  -> はなのちるらむ   mora=7 (target 7)
score = 5.0
```

**恒久対処**: 自作イメージでは build 時に `USER root` で `/usr/local/etc/mecabrc` を置けばよい。

### 5-5. `uv` のハードリンク警告

**症状**: `Failed to hardlink files; falling back to full copy`
**原因**: `UV_CACHE_DIR` を Network Volume に置くと `/opt/venv` と別ファイルシステムになる
**対処**: `export UV_LINK_MODE=copy` で警告を抑止（動作自体に問題は無い）

### 5-6. `uptimeSeconds` が判断材料にならない

`runpodctl pod get` / `pod list` の `uptimeSeconds` は**常に空欄**で返る。
Pod が正常に動いているかの判断に使えない。CLI に**ログ取得コマンドも無い**ため、
コンテナの起動失敗を調べるには RunPod コンソールの Logs を見るしかない。

---

## 6. 訂正した設計判断

| 当初の判断 | 訂正後 | 理由 |
|---|---|---|
| ベースイメージのシステム Python に `uv pip install --system` で積む | **`/opt/venv` に `uv pip install`（`--system` を付けない）** | イメージは torch 一式を `/opt/venv` に持つ。`--system` を付けると `/usr/bin/python3` 側に入り torch が見えない |
| 自前の `entrypoint.sh` で sshd を起動し `PUBLIC_KEY` を展開する（T-05） | **不要。ベースイメージの ENTRYPOINT が実施済み** | イメージ調査で判明。T-05 は削除してよい |
| Network Volume は 50GB | **20GB** | Day7 の実使用は約3GB。拡張は可能・縮小は不可のため小さく開始 |
| SSH は `root@` | **`unsloth@`** | イメージの `USER` が `unsloth:runtimeusers` |
| `UNSLOTH_VLLM_STANDBY=1` を Dockerfile の ENV で設定する | **不要。イメージが設定済み** | 同上 |
| `HF_HOME` を `/workspace/hf_cache` に設定する | **不要。イメージが `/workspace/.cache/huggingface` を設定済み** | 同上 |

**結果として、自作イメージが足すべきものは4つだけになった。**

1. `unidic-lite`
2. `/usr/local/etc/mecabrc`（build 時に root で作成）
3. Claude Code（バージョン固定）
4. `/etc/profile.d/10-day7.sh`（SSH セッション用の PATH）

sshd も entrypoint も不要。

---

## 7. Network Volume の永続性を実証

Pod #1（`d7ygavqopwh62j`）を **Terminate** した後、Pod #2（`dcje3jfnvkofs3`）を作成して
`/workspace` を確認したところ、Pod #1 で作られた `.cache` ディレクトリ（タイムスタンプ 02:44）が
そのまま残っていた。

```
mfs#euro-3.runpod.net:9421 on /workspace type fuse (rw,nosuid,nodev,relatime,...)

drwxrwxrwx 3 unsloth unsloth 3000296 Jul 26 02:44 .cache    ← Pod #1 で作成、Pod #2 でも存在
drwxrwxrwx 8 unsloth unsloth 1011602 Jul 26 02:57 studio
```

**Pod を破棄しても `/workspace` の内容が残ることを実地で確認できた。**

---

## 8. Day7 の実行結果

### 実行方法

```bash
ssh unsloth@213.173.109.34 -p 18284
export PATH=/opt/venv/bin:$PATH
cd /workspace/repo
nohup python day7_grpo.py > /workspace/outputs/train.log 2>&1 &
```

### 起動ログ（正常）

```
Unsloth 2026.5.9: Fast Gemma3 patching. Transformers: 4.57.6. vLLM: 0.16.1.dev0
NVIDIA GeForce RTX 4090. Num GPUs = 1. Max memory: 23.526 GB. Platform: Linux.
Torch: 2.10.0+cu128. CUDA: 8.9. CUDA Toolkit: 12.8. Triton: 3.6.0
Bfloat16 = TRUE. FA [Xformers = 0.0.35. FA2 = True]

Num examples = 374 | Num Epochs = 1 | Total steps = 50
Batch size per device = 4 | Gradient accumulation steps = 1
Trainable parameters = 6,522,880 of 1,006,408,832 (0.65% trained)
```

- 学習前の生成が `<思考>` / `<答え>` 形式で正常に出力された
- `per_device_train_batch_size` が 1 → 4 に自動変更された
  （`num_generations=4` の倍数である必要があるため。unsloth 側の仕様）

### 完走結果 ✅

```
50/50 [34:35<00:00, 41.52s/it]
[7/7] モデルの保存
保存先: /workspace/outputs/gemma-3   （LoRA アダプタ 65MB）
```

**Day7 が RunPod 上で最後まで動作することを確認した。**

学習後の生成も `<思考>` / `<答え>` 形式で出力された。ただし短歌は3行で 5-7-5-7-7 になっていない。
これはノートブック自身が「最初の100ステップくらいは報酬に変化がない。150〜200ステップで
変化し始める」と書いているとおりで、**`max_steps=50` では形式学習は完了しない**（想定どおり）。

### 学習速度について

| 時点 | 速度 |
|---|---|
| step 1 | 162.58 s/it（ウォームアップ・コンパイルを含む） |
| **定常状態** | **30〜42 s/it** |
| 合計 | **34分35秒** |

step 1 だけを見て「50 steps で 2時間12分」と見積もったが、**これは誤りだった**。
step 1 には初回のコンパイル等が含まれるため、そこから外挿してはいけない。

GPU の利用率は 12%、VRAM 使用は 6.7GB / 24.5GB にとどまった。
理由はノートブックの `GRPOConfig` に **`use_vllm=True` が指定されていない**こと。
`UNSLOTH_VLLM_STANDBY=1` は設定されているが、TRL の GRPO は `use_vllm` を明示しない限り
生成に transformers の `generate` を使う。これは演習ノートブックの元々の仕様であり、環境の不具合ではない。

**含意**: VRAM 6.7GB しか使わないので、**RTX 4090 (24GB) は過剰**だった。
A5000 / A4000 クラスで足りる。ただし Network Volume 対応DCでの在庫が課題（第3節参照）。
高速化したい場合は `GRPOConfig(use_vllm=True, ...)` を追加する（ノートブックからの逸脱になる）。

---

## 8-2. ⚠️ コンテナ再起動で設計の正しさが実証された

学習完了直後、**Pod は RUNNING のままコンテナだけが再起動**した。
SSH ポートが **18284 → 13295 に変化**し、既存の接続は `Connection refused` になった。

再接続して状態を確認した結果:

| 対象 | 置き場所 | 結果 |
|---|---|---|
| `unidic_lite`（実行時に手で導入） | Container Disk（`/opt/venv`） | ❌ **消滅**（`ModuleNotFoundError`） |
| `/workspace/outputs/gemma-3`（LoRA 65MB） | Network Volume | ✅ **完全に残存** |

**「実行時インストールは消える。イメージに焼く必要がある」を実地で証明できた。**
しかも Pod を stop していないにもかかわらず消えている。コンテナの再起動だけで十分に起きる。

### 運用上の重要な発見

**SSH のポートは Pod を作り直さなくても変わる。** コンテナ再起動で変化する。
したがって `~/.ssh/config` にホスト定義を固定で書く運用は成立せず、
`runpodctl ssh info <pod-id>` から取得して**書き換えるスクリプトが必要**になる。

### ついでに判明したこと

Jupyter 一式が**既にイメージに入っている**（VS Code でのノートブック実行に追加導入は不要）。

```
ipykernel 6.30.1 / jupyter_client 8.8.0 / jupyterlab 4.5.7 / notebook 7.5.6
```

一方 **Claude Code は未導入**（`claude: NOT INSTALLED`）。イメージに焼く必要がある。

---

## 9. 作成したファイル

| ファイル | 内容 |
|---|---|
| `day7_grpo.py` | ノートブックのスクリプト版。インストールセルを除去し、`output_dir` を `/workspace/outputs` に変更。`MECABRC` / `HF_HOME` の自動解決と報酬関数の自己テストを追加。学習前後の生成プロンプトを統一（元は `"秋の空"` と `"テーマ:秋の空"` で不一致） |
| `.env.example` | `RUNPOD_API_KEY` ほかの雛形 |
| `.gitignore` | `.env`・成果物・キャッシュを除外 |
| `docs/make_environment.md` | 設計・根拠・チケット（今回の知見を反映済み） |
| `docs/setup_runpod.md` | 実行手順書（付録E に CLI 手順を追加） |
| `docs/after_setupmemo.md` | 本ファイル |

Pod 上（`/workspace`、永続）:

```
/workspace/
├── repo/
│   ├── day7_grpo.py
│   └── etc/mecabrc
├── outputs/
│   └── train.log
├── uv_cache/
└── .cache/huggingface/     ← イメージが設定する HF_HOME
```

---

## 10. 費用

| 項目 | 金額 |
|---|---|
| Pod #1（作り直しになった分、約10分） | 約 $0.10 |
| Pod #2（02:55〜03:57、約62分。うち学習 35分） | 約 $0.72 |
| Network Volume 20GB | $0.002/hr（約 $1.4/月、Pod 停止中も発生） |
| **合計（Pod 停止時点）** | **$0.819**（残高 $10 → $9.1811） |

**Pod は 03:57 UTC に停止済み**（`desiredStatus: EXITED`）。
`currentSpendPerHr` は $0.695 → **$0.002** に低下し、Network Volume 分のみになったことを確認。

停止した Pod（`dcje3jfnvkofs3`）はそのまま残してあるが、Container Disk は初期化されるため
再開しても `unidic-lite` は入っていない。自作イメージが完成したら削除してよい。

**費用管理のコマンド**

```powershell
runpodctl user          # clientBalance と currentSpendPerHr
runpodctl pod list
runpodctl pod stop <pod-id>
```

`currentSpendPerHr` が $0.002 程度なら Pod は全て止まっており、Volume 分のみ。

---

## 11. 目指すワークフロー（要件の明確化）

利用者の要望は「**IDE で操作しながら Claude と一緒に読み、結果を見る。GPU は RunPod で**」。
これを満たす構成は次のとおり。

```
ローカルPC                          Pod (GPU)
├─ VS Code ──Remote-SSH──────────→  ├─ VS Code Server + Python/Jupyter 拡張
│                                    ├─ Claude Code（★Pod 上で動かす）
└─ ブラウザ（初回認証時のみ）         └─ /workspace/repo/*.ipynb
                                          カーネル = /opt/venv/bin/python（GPU 直結）
```

**Claude Code は Pod 側で動かす**のが要点。ローカルで動かすと Pod 上のファイルに触れないため、
「一緒に読みながら結果を見る」が成立しない。

当初の計画は `.py` + `tmux` の CLI 中心ワークフローを想定しており、
**この要件に対応するチケットが存在しなかった**（`make_environment.md` では VS Code Remote は
sshd が必要な理由付けとして名前が出るのみ）。以下を追加する必要がある。

### 追加チケット T-12: IDE ワークフローの整備

- `~/.ssh/config` のホスト定義を `runpodctl ssh info` から**自動生成するスクリプト**
  （8-2 のとおりポートはコンテナ再起動で変わるため、固定記述は不可）
- `/workspace/repo` を [GitHub リポジトリ](https://github.com/chelsea-crown/llm_basic_runpod)の
  clone にする。ローカル2台と pod の3者を `git pull` / `git push` で同期する
  （`runpodctl send` / `scp` の手作業をやめる）。push 認証は `setup_runpod.md` 付録F
- VS Code Remote-SSH で接続 → `/workspace/repo` を開く
- カーネルに `/opt/venv/bin/python` を選択（Jupyter 一式はイメージに導入済みのため追加作業は不要）
- ノートブックのインストールセル（セル2・3）を無効化する
  （イメージには vLLM 0.16.1 が入っており、ノートブックは 0.10.2 を入れようとして環境を壊す）

---

## 12. 次にやること

### T-06: Dockerfile ✅ 作成済み → [`docker/Dockerfile`](../docker/Dockerfile)

確定値:

| 項目 | 値 |
|---|---|
| ベースイメージ | `unsloth/unsloth@sha256:f21629b9…` |
| Docker Hub | **`kanedayutaro/day7-grpo:v1`**（public） |
| Claude Code | **2.1.220** |

中身は [`docker/Dockerfile`](../docker/Dockerfile) を参照。**ここには再掲しない**
（実ファイルと下書きが二重管理になり、片方だけ直して食い違ったため）。

`docker buildx build --check` は警告ゼロで通り、digest もレジストリで解決できることを確認済み。

### 検討の結果、下書きから変えた点

**1. symlink はビルド時に張る（ログイン時スクリプトではない）**

symlink は「別のパスを指す文字列」にすぎず、**ターゲットが存在しなくても張れる**。
したがってビルド時に張っておけば、実行時に `/workspace` がマウントされた時点で解決する。
毎回張り直す必要はない。

| 実体（Network Volume） | symlink（Container Disk） | 備考 |
|---|---|---|
| `/workspace/.claude` | `/home/unsloth/.claude` | ディレクトリ。実体を実行時に `mkdir` する必要あり |
| `/workspace/.claude.json` | `/home/unsloth/.claude.json` | ファイル。書き込み時に実体が自動生成される |

⚠️ **実行ユーザーは `unsloth` なので `/root/` ではなく `/home/unsloth/`。**
計画書（`make_environment.md` T-05 / T-09）には `/root/.claude` と書いてあるが、これは
SSH を `root@` と想定していた頃の記述で、5-2 の訂正が反映されていない。

⚠️ **symlink は Claude Code のインストール**より後**に張る。** 先に張るとインストーラが
`~/.claude` を作れずに失敗する（壊れた symlink への `mkdir` は `EEXIST` になる）。
このため Dockerfile は `root → unsloth → root → unsloth` とユーザーを往復している。

**2. `.gitconfig` は symlink ではなく環境変数で解決**

git は `GIT_CONFIG_GLOBAL` で設定ファイルの場所を指定できる（git 2.32以降）。
`/etc/profile.d/10-day7.sh` に1行足すだけで済み、symlink より壊れにくい。

```bash
export GIT_CONFIG_GLOBAL=/workspace/.gitconfig
```

**3. `/etc/bash.bashrc` からも profile.d を読ませる**

`profile.d` は**ログインシェルしか読まない**。VS Code のターミナルなど非ログインの対話シェルでも
効くように、`/etc/bash.bashrc` から source する行を足した。

**4. `UV_CACHE_DIR` を profile.d に追加**

下書きには `UV_LINK_MODE=copy` だけがあり、それが必要になる前提の `UV_CACHE_DIR` が
抜けていた（`UV_LINK_MODE=copy` は「キャッシュを volume に置くから」必要な設定）。

**5. `ENV HOME=/home/unsloth` を明示**

Docker は `USER` を切り替えても `HOME` を必ず設定するとは限らない。Claude Code の
インストーラは `~/.local/bin` に置くため、`HOME` が違うと入る場所がずれる。

**6. `mkdir -p /usr/local/etc` を追加**

ディレクトリが存在する保証がないため、`>` でのリダイレクトが失敗しうる。

### T-07: ビルドと push ✅ 完了（2026-07-26）

```
kanedayutaro/day7-grpo:v1
  index digest  sha256:e09130d526159b7d099b66e23388cf7ab3a5ee4b0a90105fd27e473e9da826a7
  linux/amd64   sha256:297b9ca4f7de4f043f4ef57eca24b932cab5bf291b6065c4a702e0c8bd21212e
  ローカル実サイズ 43.6 GB（展開後）／ 転送は圧縮で約 14 GB
```

#### ⚠️ ビルドで詰まった点 — `/home/unsloth` に書き込めない

Claude Code のインストールがここで失敗した。

```
✘ Installation failed
EACCES: permission denied, mkdir '/home/unsloth/.local/state'
```

**ベースイメージの `/home/unsloth` 配下が、unsloth ユーザー自身から書き込めない状態になっている。**
`PATH` には `/home/unsloth/.local/bin` が入っているのに、そこへ書けないというちぐはぐな状態。
ベースイメージ側の作り込み漏れと思われる。

対処は root 側で所有権を直す1ステップ。`USER unsloth` に切り替える**前**に置く。

```dockerfile
RUN mkdir -p /home/unsloth/.local/bin /home/unsloth/.local/state \
             /home/unsloth/.local/share /home/unsloth/.cache \
    && chown -R unsloth:unsloth /home/unsloth
```

なお `bash -s 2.1.220` というバージョン指定の書式自体は正しかった（インストーラは正常に起動し、
ダウンロードも通って書き込み段階で落ちていた）。`ENV HOME=/home/unsloth` の明示も効いていた。
これが無ければ `/root/.local/state` を作りに行って別の形で壊れていた。

#### 所要時間の実測

| 工程 | 時間 |
|---|---|
| ベースイメージ pull（13.03GB のレイヤー1枚を含む） | **1012秒**（約17分、平均 15.4 MB/s） |
| 自作レイヤー（apt / mecabrc / profile.d / chown / unidic-lite / Claude Code） | 合計 **約70秒** |
| exporting layers | 24秒 |
| **push** | **1002秒**（約17分） |

> **push は速くならなかった。** buildkit はクロスリポジトリ・マウント用のトークン
> （`kanedayutaro/day7-grpo:pull,push unsloth/unsloth:pull`）を取得しているが、
> 実際には全レイヤーをアップロードしている。`:v2` を出すときはベース分が
> 既に自分のリポジトリにあるため、そこで初めて差分だけになるはず。

#### ローカルでの検証結果（RunPod に上げる前に実施）

`docker run` で確認。**GPU 不要の項目はすべてローカルで潰せる**ので、Pod 課金を使わずに済む。

| 検証項目 | 結果 |
|---|---|
| 実行ユーザー | ✅ `uid=1001(unsloth)` / `HOME=/home/unsloth` |
| `claude --version` | ✅ `2.1.220 (Claude Code)` |
| `which python` | ✅ `/opt/venv/bin/python`（システム側ではない） |
| `git` / `uv` / `rg` | ✅ すべて解決 |
| `/usr/local/etc/mecabrc` | ✅ `dicdir = .../unidic_lite/dicdir` |
| `unidic_lite.DICDIR` | ✅ 一致 |
| **`score_tanka()` 自己テスト** | ✅ **5.0**（期待値どおり） |
| ログインシェルの環境変数 | ✅ `VIRTUAL_ENV` / `UV_CACHE_DIR` / `UV_LINK_MODE` / `GIT_CONFIG_GLOBAL` すべて反映 |
| `git config --global` の書き込み先 | ✅ `/workspace/.gitconfig` に落ちる |
| `.claude` / `.claude.json` の symlink | ✅ `/workspace/` を指す |
| torch / transformers / trl | ✅ 2.10.0+cu128 / 4.57.6 / 0.23.1 |

**`MECABRC` を実行時に設定する必要が無くなった。** イメージに焼いた `/usr/local/etc/mecabrc`
だけで `MeCab.Tagger()` が解決する。`day7_grpo.py` の `_ensure_mecabrc()` は
`/usr/local/etc/mecabrc` の存在を見て早期 return するので、そのままで整合する。

> 検証中に `parseToNode` で Segmentation fault を出したが、これは検証スクリプト側のバグ。
> `MeCab.Tagger().parseToNode(...)` と一時オブジェクトで呼ぶと Tagger が GC され、
> ノードが解放済みメモリを指す。`day7_grpo.py` はモジュールレベルで
> `mecab = MeCab.Tagger()` を保持しているため該当しない。

#### イメージの `/workspace` は空ではない

```
LICENSE.AGPL-3.0  NOTICE.md  studio/  unsloth-notebooks/  unsloth-scripts/  .cache/
```

ベースイメージがこれらを `/workspace` に置いている。**Network Volume をマウントすると
すべて隠れる**（shadowing）ので、Pod 上では見えなくなる。実害は無いが、
「イメージにあったはずのサンプルが見当たらない」と混乱しないよう記録しておく。

### 残る未決定事項

- **Pod から git push する際の認証方式**（PAT か deploy key か）。手順は
  [`setup_runpod.md` 付録F](./setup_runpod.md) に両案を記載した。deploy key のほうが権限が
  リポジトリ単位に限定されるため推奨。**イメージとは無関係な実行時の設定**なので、
  ビルドの前提にはならない

### その後

- T-08 本番テンプレート作成、2台からの SSH 確認（PC-B の鍵登録が必要）
- T-09 Claude Code の認証（**ブラウザ操作のため利用者本人の作業**）
- T-11 Pod を破棄して再作成し、再現性を検証
