# RunPod 環境構築 実行手順書

上から順に実行する。設計の背景と根拠は [`make_environment.md`](./make_environment.md) を参照。

- ⚠️ = 間違えるとやり直しになる箇所
- ✍️ = 値を「記録欄」に書き留める箇所
- 🛑 = ここで中断してよい区切り

---

## 記録欄（進めながら埋める）

| 項目 | 値 |
|---|---|
| データセンター | **EU-RO-1**（ルーマニア） |
| Network Volume | id `7quyajpw95` / name `llm-basic` / **20 GB** |
| GPU | **RTX 4090 (24GB) / Secure Cloud / $0.69/hr** |
| 探索用テンプレート | id `c7gcg4w7v6` / name `day7-explore` |
| 探索用 Pod | id `dcje3jfnvkofs3` / name `day7-explore` |
| ベースイメージ digest | `unsloth/unsloth@sha256:` |
| torch / CUDA | |
| vLLM | |
| transformers | |
| trl | |
| unsloth | |
| Docker Hub ユーザー名 | |
| イメージ名:タグ | `/day7-grpo:v1` |
| Claude Code バージョン | |
| Pod IP / SSH ポート | |

**CLI**: `runpodctl` 2.7.2 → `~/.local/bin/runpodctl.exe` / API キー → `~/.runpod/config.toml`
**登録済み SSH 鍵**: `yutar@yk`（`~/.ssh/devbox_rsa`）、`runpodctl-ssh-key`（`~/.runpod/ssh/`）

---

# Part 1. RunPod 初期設定

所要 30分 / 費用 $0（クレジット入金を除く）

### 1-1. アカウントとクレジット

- [ ] [runpod.io](https://www.runpod.io/) でアカウント作成
- [ ] Billing でクレジットを追加（$10〜で十分）

GPU は起動している間だけ課金される従量制。

### 1-2. SSH 公開鍵の登録

ローカルPC（PowerShell）で公開鍵の中身を表示する。

```powershell
Get-Content "$env:USERPROFILE\.ssh\devbox_rsa.pub"
```

- [ ] 出力（`ssh-rsa AAAA...` の1行）をコピー
- [ ] RunPod の **Settings → SSH Public Keys** に貼り付けて保存

もう1台（PC-B）の鍵は後から追加できる。PC-B 側で鍵が無ければそこで生成する。

```bash
ssh-keygen -t ed25519 -C "pc-b"
```

### 1-3. ⚠️ GPU の空き状況を確認する（まだ Deploy しない）

**CLI で行う場合**（`runpodctl` 導入済みが前提。導入は付録E）

```powershell
# Network Volume 対応DCに限定して、24GB級 Ampere以降の在庫を一覧
$allowed = 'AP-IN-2','AP-JP-1','CA-MTL-3','CA-MTL-4','EU-CZ-1','EU-FR-1','EU-RO-1',
           'EUR-IS-1','EUR-IS-3','EUR-NO-1','EUR-NO-2','US-CA-2','US-IL-1','US-MD-1',
           'US-MO-2','US-NC-1','US-NE-1','US-TX-3'
$dc = runpodctl datacenter list -o json | ConvertFrom-Json
$pat = '4090|A5000|3090|^L4$|L40|A40|4000 Ada|5090|A6000|6000 Ada'
foreach ($d in $dc) { if ($allowed -contains $d.id) { foreach ($g in $d.gpuAvailability) {
  if ($g.displayName -match $pat -and $g.stockStatus) {
    [pscustomobject]@{ DC=$d.id; GPU=$g.displayName; Stock=$g.stockStatus } } } } } |
  Sort-Object @{e={@{High=0;Medium=1;Low=2}[$_.Stock]}} | Format-Table -AutoSize
```

**GUI で行う場合**: Pods → Deploy の画面で在庫を確認し、閉じる。

- [ ] ✍️ データセンター名を記録欄に書く
- [ ] **まだ Deploy しない**

> ⚠️ **Network Volume は一部のデータセンターでしか使えない。** 上の `$allowed` が 2026-07 時点の対応リスト。最新版は、非対応DCを指定して `network-volume create` を叩くとエラーに列挙される。
>
> ⚠️ Volume はデータセンターを固定し、そのボリュームを使う Pod は同じDCに限定される。在庫の薄いDCを選ぶと Pod を起動できず詰む。

**2026-07-26 の実測結果**

| DC | GPU | 在庫 |
|---|---|---|
| **EU-RO-1** | **RTX 4090 (24GB)** | **High** ← 採用 |
| EU-RO-1 | RTX 5090 (32GB) | Medium |
| その他（EU-CZ-1 / EUR-IS-1 / EUR-NO-1 / US-CA-2 / US-IL-1 等） | RTX 4090 ほか | すべて Low |

- **RTX A5000（最安 $0.16〜0.27/hr）は対応DCのどこにも在庫が無い**
- **AP-JP-1（日本）は H200 SXM / H100 SXM のみ**。レイテンシは最良だが $2〜4/hr 帯で過剰

GPU は Ampere 以降が必須（bf16 + vLLM のため）。**T4 は使えない**。

### 1-4. Network Volume の作成

- [ ] **Storage** → **New Network Volume**
- [ ] Data Center: 1-3 で確認したもの
- [ ] Name: 任意（例 `llm-basic`）
- [ ] Size: **20 GB**
- [ ] Tier: Standard
- [ ] 作成

$0.07/GB/月 が Pod の稼働に関わらず常時発生する。20GB で約 $1.4/月。

Day7 の実使用量は約 3GB（モデル 2GB + 成果物と設定）なので 20GB で十分。
Network Volume は **拡張はできるが縮小はできない**ため、小さく始めて必要になったら増やす。

🛑 **ここまでで一旦停止可。まだ課金はほぼ発生していない。**

---

# Part 2. 探索 — Day7 を実際に動かす

所要 1〜2時間 / 費用 $1〜2（GPU 稼働分）

**この Part が全体で最も重要**。ここで確定した内容を Part 3 の Dockerfile に書き写すだけになる。

### 2-1. 探索用 Pod を起動

- [ ] **Pods → Deploy**
- [ ] GPU: RTX 4090 (24GB)
- [ ] Template / Image: `unsloth/unsloth:latest`
      - Deploy 画面でイメージ名を直接指定できない場合は、先に **Templates → New Template** でこのイメージのテンプレートを作り、それを選ぶ
- [ ] Container Disk: **30 GB**
- [ ] ⚠️ **Network Volume: 1-4 で作ったものを選択**（後からアタッチできない。忘れたら Pod 作り直し）
- [ ] Expose TCP Ports: 設定不要（この段階は Web Terminal を使う）
- [ ] Deploy

起動したら **Connect → Web Terminal** で接続する。

### 2-2. 作業ディレクトリを用意

```bash
mkdir -p /workspace/{repo,hf_cache,uv_cache,outputs}
cd /workspace/repo

export HF_HOME=/workspace/hf_cache
export UV_CACHE_DIR=/workspace/uv_cache
```

- [ ] 実行した

> `/workspace` 以外に置いたものは **Pod を stop した時点で消える**。作業ファイルは必ず `/workspace` 配下に置く。

### 2-3. Day7 のファイルを Pod に送る

`runpodctl` は全 Pod にプリインストール済み。SSH がまだ無くても使える。

**ローカルPC側**（[RunPod CLI](https://docs.runpod.io/runpodctl/install-runpodctl) のインストールが必要）

```powershell
cd "C:\Users\yutar\projects\LLM基礎_演習原版"
runpodctl send "Matsuo_Lab_LLMbasic_Day7_演習.ipynb"
```

`8338-galileo-collect-fidel` のようなワンタイムコードが表示される。

**Pod 側**

```bash
cd /workspace/repo
runpodctl receive 8338-galileo-collect-fidel
```

- [ ] ファイルが `/workspace/repo/` に届いた

> ローカルに runpodctl を入れたくない場合は、Pod で Jupyter が動いていればブラウザからドラッグ&ドロップでアップロードしてもよい。

### 2-4. ✍️ ベースイメージに入っているバージョンを確認

```bash
python -c "import torch; print('torch      ', torch.__version__, '/ cuda', torch.version.cuda)"
python -c "import transformers; print('transformers', transformers.__version__)"
python -c "import trl; print('trl        ', trl.__version__)"
python -c "import unsloth; print('unsloth    ', unsloth.__version__)"
python -c "import vllm; print('vllm       ', vllm.__version__)"
nvidia-smi
```

- [ ] 出力を記録欄に書き写した

### 2-5. 判断ポイント — Day7 のピンと一致するか

Day7 のノートブックは `transformers==4.56.2` と `trl==0.22.2` を要求している。

| 2-4 の結果 | 対応 |
|---|---|
| 一致している | 追加は MeCab だけ。2-6 へ |
| 違う | **まずベースイメージのバージョンのまま 2-7 を試す**。上流が検証済みの組み合わせを崩すほうが危険。動かなかった場合のみピンを合わせる |

- [ ] どちらか判断した

### 2-6. 不足パッケージのインストール

```bash
uv pip install --system mecab-python3 unidic-lite
```

2-5 でピンを合わせる判断をした場合のみ、追加で:

```bash
uv pip install --system transformers==4.56.2
uv pip install --system --no-deps trl==0.22.2
```

整合性チェック（`--no-deps` を使ったら必ず実行）:

```bash
uv pip check
```

- [ ] `uv pip check` がエラーなし

### 2-7. Day7 を最後まで通す

ノートブックのセル2・セル3（インストール）は**飛ばす**。イメージ側で解決済み。

確認する点:

- [ ] `import MeCab` が通り、`score_tanka()` がサンプル短歌を正しく採点する
- [ ] 学習前の生成が動く（セル26）
- [ ] GRPO 学習が `max_steps=50` まで完走する（セル29）
- [ ] VRAM が足りている（`nvidia-smi` で確認）
- [ ] 学習後の生成が `<思考>…</思考><答え>…</答え>` 形式で出る（セル32）

エラーが出たら**メッセージごと記録する**。Part 3 の Dockerfile に反映が必要になる。

### 2-8. ⚠️ 記録（Pod を止める前に必ず実施）

```bash
uv pip freeze > /workspace/repo/day7.lock.txt

# 実際に叩いたコマンドを残す
cat > /workspace/repo/day7_install_notes.md <<'EOF'
# T-04 探索記録
## ベースイメージ
unsloth/unsloth:latest （digest は別途記録）
## 追加したコマンド（実行順）
uv pip install --system mecab-python3 unidic-lite
## uv pip check
（結果を貼る）
## 詰まった点
（あれば）
EOF
```

- [ ] `day7.lock.txt` を保存した
- [ ] `day7_install_notes.md` を保存した

> ⚠️ 2-6 でインストールしたパッケージは Container Disk に入るため、**Pod を stop した時点で消える**。この記録を取らずに止めると探索がやり直しになる。

### 2-9. Pod を停止

- [ ] RunPod コンソールで Pod を **Stop**（または Terminate）

Network Volume の中身は残る。GPU 課金はここで止まる。

🛑 **ここまでで一旦停止可。Part 3 はローカル作業なので費用ゼロ。**

---

# Part 3. イメージの作成

所要 1時間 / 費用 $0（ローカル作業）

### 3-1. ✍️ ベースイメージの digest を取得

ローカルPCで Docker Desktop を起動してから:

```powershell
docker buildx imagetools inspect unsloth/unsloth:latest
```

- [ ] 出力の `Digest: sha256:...` を記録欄に書いた

`:latest` のままだと上流の更新でビルド結果が変わる。digest 固定が「同じ環境」を保証する唯一の手段。

### 3-2. ✍️ Claude Code のバージョンを決める

```powershell
claude --version
```

- [ ] 表示されたバージョン（例 `2.1.211`）を記録欄に書いた

### 3-3. ファイルを作成

`docker/entrypoint.sh` と `docker/Dockerfile` を作る。中身は `make_environment.md` の **T-05 / T-06** に雛形がある。

埋める箇所:

- [ ] `Dockerfile` の `<DIGEST>` ← 3-1 の値
- [ ] `Dockerfile` の `<CLAUDE_VERSION>` ← 3-2 の値
- [ ] `Dockerfile` の追加インストール行 ← 2-8 の `day7_install_notes.md` の内容

### 3-4. Docker Hub にリポジトリを作成

- [ ] [hub.docker.com](https://hub.docker.com/) で `day7-grpo` を **Public** で作成
- [ ] ✍️ ユーザー名を記録欄に書いた

Public にする理由: ストレージ無制限・転送無料。Private だと無料枠が 500MB しかなく 10GB のイメージを置けない。

### 3-5. ビルドと push

```powershell
cd "C:\Users\yutar\projects\LLM基礎_演習原版\docker"
docker login

docker buildx build --platform linux/amd64 --push -t <user>/day7-grpo:v1 .
```

- [ ] Docker Hub 上に `day7-grpo:v1` が表示された

ベース 10GB の pull は初回のみ。push されるのは自作レイヤー（数百MB）だけなので数分で終わる。

**ディスクが足りなくなったら:**

```powershell
docker system df           # 内訳確認
docker builder prune       # ビルドキャッシュ削除
docker system prune -a     # 未使用イメージも削除
```

C ドライブの空き容量まで戻したい場合は、Docker Desktop 終了 → `wsl --shutdown` → `diskpart` で `C:\Users\yutar\AppData\Local\Docker\wsl\disk\docker_data.vhdx` を `compact vdisk`。

### 3-6. Docker Hub トークンを RunPod に登録

- [ ] Docker Hub で Access Token を発行
- [ ] RunPod の **Settings → Container Registry Auth** に登録

> 認証なしの Docker Hub pull は **IPアドレス単位で 100回/6時間**の制限があり、RunPod のホストは他テナントと IP を共有する。匿名のままだと `429` で Pod 起動が失敗しうる。

---

# Part 4. 本番 Pod と 2台からの SSH

所要 30分

### 4-1. カスタムテンプレートを作成

- [ ] **Templates → New Template**
- [ ] Container Image: `<user>/day7-grpo:v1`
- [ ] Container Disk: 30 GB
- [ ] Volume Mount Path: `/workspace`
- [ ] ⚠️ **Expose TCP Ports: `22`**
- [ ] Container Start Command: **空欄**（イメージの ENTRYPOINT を使う）

### 4-2. Pod を起動

- [ ] このテンプレートで Deploy
- [ ] GPU: Part 2 と同じもの
- [ ] ⚠️ Network Volume をアタッチ
- [ ] ✍️ Connect 画面の IP とポートを記録欄に書いた

### 4-3. 2台から SSH 接続

**PC-A**

```powershell
ssh root@<pod-ip> -p <port> -i "$env:USERPROFILE\.ssh\devbox_rsa"
```

**PC-B**（鍵を Settings に追加済みであること）

```bash
ssh root@<pod-ip> -p <port> -i ~/.ssh/id_ed25519
```

- [ ] PC-A から接続できた
- [ ] PC-B から接続できた

### 4-4. 環境変数の引き継ぎを確認

ログイン直後のシェルで:

```bash
echo "HF_HOME=$HF_HOME"
echo "UV_CACHE_DIR=$UV_CACHE_DIR"
echo "UNSLOTH_VLLM_STANDBY=$UNSLOTH_VLLM_STANDBY"
nvidia-smi
```

- [ ] 3つとも値が入っている
- [ ] `nvidia-smi` が GPU を表示する

> 空だった場合は `entrypoint.sh` の `/etc/profile.d` 書き出し処理が効いていない。**SSH セッションは Dockerfile の `ENV` を継承しない**ため、この処理が無いと「Web Terminal では動くのに SSH だと動かない」状態になる。

**SSH が通らないときの切り分け順**

```bash
# Web Terminal から確認する
echo $PUBLIC_KEY              # 空なら RunPod への鍵登録を確認
cat /root/.ssh/authorized_keys # 空なら entrypoint の展開処理を確認
service ssh status             # 落ちていれば sshd の起動を確認
```

加えて、テンプレートで TCP 22 が公開されているかを確認する。

---

# Part 5. Claude Code

所要 20分

### 5-1. 起動と認証

```bash
cd /workspace/repo
claude
```

- [ ] 表示された URL をローカルPCのブラウザで開いた
- [ ] 認証コードを Pod 側に貼り戻した
- [ ] 対話できた

Pro / Max / Team / Enterprise いずれかのアカウントが必要（無料プランは対象外）。

### 5-2. 永続化されているか確認

```bash
ls -la /root/.claude /root/.claude.json
ls -la /workspace/.claude/
claude doctor
```

- [ ] `/root/.claude` と `/root/.claude.json` が `/workspace` 配下への **symlink** になっている
- [ ] `claude doctor` が正常

これにより Pod を作り直しても再ログインが不要になる。実証は Part 6 で行う。

---

# Part 6. Day7 の本番実行と再現性検証

### 6-1. スクリプト化して実行

- [ ] `/workspace/repo/day7_grpo.py` を用意（ノートブックからインストールセルを除いたもの、`output_dir` は `/workspace/outputs`）

```bash
cd /workspace/repo
tmux new -s day7
python day7_grpo.py 2>&1 | tee /workspace/outputs/train.log
```

tmux の操作: detach は `Ctrl-b` → `d`、再接続は `tmux attach -t day7`。

- [ ] 50 ステップ完走した
- [ ] `/workspace/outputs/` に LoRA アダプタが保存された
- [ ] SSH を切っても学習が継続する

### 6-2. ⚠️ 再現性の検証（この工程を飛ばさない）

- [ ] Pod を **Terminate**（Network Volume は残す）
- [ ] 同じテンプレートから Pod を**再作成**（Network Volume を忘れずアタッチ）

再作成した Pod で以下を確認:

- [ ] 両PCから SSH でログインできる
- [ ] `claude` が**再ログインなしで**起動する
- [ ] `python -c "import unsloth, vllm, MeCab"` が通る
- [ ] `uv pip check` がクリーン
- [ ] `python day7_grpo.py` が**モデル再ダウンロードなしで**始まる

> 「どのPCからでも同じ環境」が成立しているかは、Pod を捨てて作り直して初めて確認できる。ここを飛ばすと、次に Pod を作り直した時に動かないことが発覚する。

---

# 付録A. 日常運用

```bash
# 1. RunPod コンソールでテンプレートから Pod を起動（Network Volume をアタッチ）
# 2. どちらかのPCから接続
ssh root@<pod-ip> -p <port> -i ~/.ssh/devbox_rsa

# 3. 作業（環境変数は設定済み、カレントは /workspace/repo）
tmux new -s day7
python day7_grpo.py

# 4. Claude Code
claude

# 5. 終了時は必ず Pod を Stop
```

**ファイルのやり取り**

```powershell
# ローカル → Pod
scp -P <port> -i "$env:USERPROFILE\.ssh\devbox_rsa" .\file.py root@<pod-ip>:/workspace/repo/

# Pod → ローカル
scp -P <port> -i "$env:USERPROFILE\.ssh\devbox_rsa" root@<pod-ip>:/workspace/outputs/train.log .
```

2台で編集するなら、`/workspace/repo` を git リポジトリにして GitHub 経由で同期するのが最も楽（本プロジェクトは現状 git 管理外）。

---

# 付録B. 費用管理

| 対象 | 課金 | 停止すると |
|---|---|---|
| GPU Pod | 稼働時間に応じて（4090 でおよそ $0.3〜0.7/時） | 止まる |
| Network Volume 20GB | $0.07/GB/月 ≒ $1.4/月 | **止まらない**（常時課金） |
| Container Disk | $0.10/GB/月 | Pod stop で消える |
| Docker Hub (public) | 無料 | — |

- 作業終了時は**必ず Pod を Stop**する。止め忘れが最大の無駄
- 長期間使わないなら Network Volume も削除を検討（ただし `/workspace` の全内容が消える）

---

# 付録C. よくある詰まり

| 症状 | 原因 | 対処 |
|---|---|---|
| Network Volume を選べない | Pod と別データセンター | 同じデータセンターの GPU を選ぶ。合わなければボリュームを作り直す |
| Pod 作成後に Volume を付けたい | 仕様上不可 | Pod を削除して作り直す |
| SSH が `Connection refused` | TCP 22 未公開 / sshd 未起動 | テンプレートのポート設定、`service ssh status` |
| SSH は通るが `Permission denied` | 鍵未登録 / `authorized_keys` 未展開 | Settings の鍵登録、`echo $PUBLIC_KEY` |
| **CLI で作った Pod が `Permission denied (publickey)`** | `pod create --docker-args` 経由だと `$PUBLIC_KEY` がホスト側で空に展開され、`authorized_keys` が空になる。sshd は起動するので接続自体はできてしまい原因が見えにくい | `template create --docker-start-cmd`（配列形式）を使う。付録E-4 参照 |
| Pod が動いているか CLI で判断できない | `uptimeSeconds` は常に空欄で返る | コンソールの Logs を見る。CLI にログ取得コマンドは無い |
| SSH だと `HF_HOME` が空 | `ENV` は SSH セッションに継承されない | `entrypoint.sh` の `/etc/profile.d` 処理 |
| モデルを毎回ダウンロードする | `HF_HOME` が volume を向いていない | 上と同じ |
| Pod 起動が `429` で失敗 | Docker Hub の匿名 pull 制限 | Settings → Container Registry Auth にトークン登録 |
| stop したら入れたパッケージが消えた | Container Disk は stop で消える | イメージに焼く。それが Part 3 の目的 |
| `import MeCab` が失敗 | `unidic-lite` 未導入 | `uv pip install --system mecab-python3 unidic-lite` |
| 学習が OOM | VRAM 不足 | `num_generations` か `max_seq_length` を下げる。または VRAM の大きい GPU |
| ビルドでディスク不足 | WSL2 の vhdx 逼迫 | `docker builder prune` → `diskpart` で `compact vdisk` |

---

# 付録E. CLI（runpodctl）での実行手順

GUI を使わず CLI で完結させる場合の実際のコマンド列。2026-07-26 に実行して動作を確認したもの。

### E-1. インストールと認証

```powershell
# ~/.local/bin は既に PATH 上にある（claude.exe / uv.exe と同じ場所）
Invoke-WebRequest `
  -Uri "https://github.com/runpod/runpodctl/releases/latest/download/runpodctl-windows-amd64.exe" `
  -OutFile "$env:USERPROFILE\.local\bin\runpodctl.exe" -UseBasicParsing

# .env から API キーを読んで設定（キーを画面に出さない）
$line = Get-Content ".env" | Where-Object { $_ -match '^\s*RUNPOD_API_KEY=' } | Select-Object -First 1
$key  = ($line -split '=',2)[1].Trim().Trim('"').Trim("'")
runpodctl config --apiKey $key | Out-Null

runpodctl user     # 残高と認証の確認
```

### E-2. SSH 鍵の登録

```powershell
runpodctl ssh add-key --key-file "$env:USERPROFILE\.ssh\devbox_rsa.pub"
runpodctl ssh list-keys
```

`runpodctl` は初回設定時に `~/.runpod/ssh/runpodctl-ssh-key` を自動生成してアカウントに登録する。
そのため鍵を自分で用意しなくても SSH は通る。PC-B からは各自の鍵を `add-key` すればよい。

### E-3. Network Volume の作成

```powershell
runpodctl network-volume create --data-center-id EU-RO-1 --name llm-basic --size 20
runpodctl network-volume list
```

非対応のデータセンターを指定すると、エラーに**対応DCの一覧が列挙される**。最新の対応状況はこれで確認できる。

### E-4. ⚠️ テンプレートの作成 — ここが最重要

```powershell
$script = 'set -f && apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y openssh-server tmux && mkdir -p /run/sshd /root/.ssh && chmod 700 /root/.ssh && IFS= && echo $PUBLIC_KEY > /root/.ssh/authorized_keys && chmod 600 /root/.ssh/authorized_keys && service ssh start && sleep infinity'

runpodctl template create --name day7-explore `
  --image unsloth/unsloth:latest `
  --ports 22/tcp `
  --container-disk-in-gb 30 `
  --volume-mount-path /workspace `
  --docker-start-cmd "bash,-c,$script"
```

> ⚠️ **`pod create --docker-args` を使ってはいけない。**
>
> `--docker-args` はシェル文字列として扱われ、途中で `$PUBLIC_KEY` がホスト側で空文字に展開される。
> 結果、**sshd は起動するが `authorized_keys` が空**になり、`Permission denied (publickey)` で入れなくなる。
> 症状が「接続はできるが鍵が拒否される」なので原因が分かりにくい。
>
> **`template create --docker-start-cmd`（カンマ区切りの配列形式）を使う。** 配列要素として渡るため
> `$PUBLIC_KEY` はコンテナ内の bash まで展開されずに届く。

> ⚠️ **start command に二重引用符を使わない。** PowerShell → runpodctl → API と多層を経由するため
> 引用符が壊れやすい。`IFS=` を設定してから `echo $PUBLIC_KEY`（引用符なし）とすることで、
> 単語分割を無効化しつつ鍵の改行（複数鍵の区切り）を保持できる。`set -f` はグロブ展開の抑止。

### E-5. Pod の作成

```powershell
$stop = (Get-Date).ToUniversalTime().AddHours(3).ToString("yyyy-MM-ddTHH:mm:ssZ")

runpodctl pod create --name day7-explore `
  --template-id <template-id> `
  --gpu-id "NVIDIA GeForce RTX 4090" `
  --network-volume-id <volume-id> `
  --data-center-ids EU-RO-1 `
  --cloud-type SECURE `
  --stop-after $stop
```

- `--cloud-type` の既定は SECURE。Network Volume 対応DCは Secure Cloud のDC群と一致するため SECURE を使う
- **`--stop-after` を必ず付ける。** 止め忘れによる課金の暴走を防ぐ最も確実な手段
- `--network-volume-id` は Pod 作成時にしか指定できない

### E-6. 接続と停止

```powershell
runpodctl ssh info <pod-id>       # ip と port を取得
ssh -i "$env:USERPROFILE\.runpod\ssh\runpodctl-ssh-key" -p <port> root@<ip>

runpodctl pod stop   <pod-id>     # 課金停止（Container Disk の内容は消える）
runpodctl pod delete <pod-id>     # 削除
runpodctl user                    # 残高と currentSpendPerHr の確認
```

`runpodctl user` の `currentSpendPerHr` で、いま何に課金されているかが分かる。
Pod を全て止めると Network Volume 分（20GB なら約 $0.002/hr）だけになる。

### E-7. 注意点

- `uptimeSeconds` は CLI では常に空欄で返る。**Pod が動いているかの判断材料に使えない**
- CLI に**ログ取得コマンドは無い**。コンテナの起動失敗を調べるには RunPod コンソールの Logs を見る
- `pod update` では start command や docker args を変更できない。直すには Pod を作り直す

---

# 付録D. 参考リンク

- [RunPod: Storage types](https://docs.runpod.io/pods/storage/types) / [Create network volumes](https://docs.runpod.io/pods/storage/create-network-volumes) / [Transfer files](https://docs.runpod.io/pods/storage/transfer-files) / [Use SSH](https://docs.runpod.io/pods/configuration/use-ssh) / [Custom template](https://docs.runpod.io/pods/templates/create-custom-template)
- [unsloth/unsloth — Docker Hub](https://hub.docker.com/r/unsloth/unsloth) / [Unsloth Docker docs](https://unsloth.ai/docs/get-started/install/docker)
- [Docker Hub usage and rate limits](https://docs.docker.com/docker-hub/usage/)
- [Claude Code — Advanced setup](https://code.claude.com/docs/en/setup)
