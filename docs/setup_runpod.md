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
| ベースイメージ digest | `unsloth/unsloth@sha256:f21629b9ae4ed11231768edfaed0f40d41d85d6ea9a71e8096a3d96ea0311772` |
| torch / CUDA | 2.10.0+cu128 / CUDA 12.8 |
| vLLM | 0.16.1.dev0+g89a77b108 |
| transformers | 4.57.6 |
| trl | 0.23.1 |
| unsloth | 2026.5.9 |
| Docker Hub ユーザー名 | **`kanedayutaro`** |
| イメージ名:タグ | **`kanedayutaro/day7-grpo:v1`** |
| Claude Code バージョン | **2.1.220** |
| Pod IP / SSH ポート | （毎回変わる。`runpodctl ssh info <pod-id>` で取得） |
| コードリポジトリ | <https://github.com/chelsea-crown/llm_basic_runpod> |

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
mkdir -p /workspace/{uv_cache,outputs}

export UV_CACHE_DIR=/workspace/uv_cache
export UV_LINK_MODE=copy          # volume はハードリンクが張れないため
```

`repo/` はここでは作らない。次の 2-3 で `git clone` が作る。
`HF_HOME` もベースイメージが `/workspace/.cache/huggingface` に設定済みなので不要。

- [ ] 実行した

> `/workspace` 以外に置いたものは **Pod を stop した時点で消える**。作業ファイルは必ず `/workspace` 配下に置く。

### 2-3. Day7 のファイルを Pod に置く

本プロジェクトは GitHub リポジトリ <https://github.com/chelsea-crown/llm_basic_runpod> で管理している。
Pod 側では **`git clone` する**。public リポジトリなので clone に認証は要らない。

**Pod 側**

```bash
# 2-2 の mkdir で空の /workspace/repo が出来ている想定。
# 中身があると clone に失敗するので、その場合は別名で clone して移す
git clone https://github.com/chelsea-crown/llm_basic_runpod.git /workspace/repo
cd /workspace/repo
```

2回目以降（Pod を作り直しても `/workspace` は残るので clone 済みのはず）:

```bash
cd /workspace/repo && git pull
```

- [ ] `/workspace/repo/day7_grpo.py` が存在する

> ⚠️ **Pod から push するには認証が必要**（clone と違い匿名では通らない）。方法は付録F。
>
> 単発のファイル転送だけしたい場合は `runpodctl send` / `receive` も使える（全 Pod にプリインストール済み、SSH 不要）。ローカルで `runpodctl send <file>` を実行するとワンタイムコードが出るので、Pod で `runpodctl receive <code>` する。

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

### 3-1. ✅ ベースイメージの digest — 取得済み

```
unsloth/unsloth@sha256:f21629b9ae4ed11231768edfaed0f40d41d85d6ea9a71e8096a3d96ea0311772
```

再取得したい場合（**Docker Desktop の起動は不要**、レジストリに直接問い合わせる）:

```powershell
docker buildx imagetools inspect unsloth/unsloth:latest
```

`:latest` のままだと上流の更新でビルド結果が変わる。digest 固定が「同じ環境」を保証する唯一の手段。

### 3-2. ✅ Claude Code のバージョン — **2.1.220**

```powershell
claude --version
```

上げる場合は `docker/Dockerfile` の `bash -s 2.1.220` を書き換え、タグを `:v2` にして作り直す。

### 3-3. ✅ ファイルは作成済み — [`docker/Dockerfile`](../docker/Dockerfile)

`entrypoint.sh` は**不要**。ベースイメージの ENTRYPOINT が sshd 起動と `PUBLIC_KEY` の展開を
既に行っている（探索時に判明。`make_environment.md` の T-05 は破棄）。

Dockerfile が足すのは次の5つだけ。

| | 内容 |
|---|---|
| 1 | `unidic-lite`（`/opt/venv` に。⚠️ `--system` は付けない） |
| 2 | `/usr/local/etc/mecabrc`（辞書を指す設定。実行時は sudo が使えないため build 時に） |
| 3 | `git` / `curl` / `ripgrep` |
| 4 | Claude Code 2.1.220 |
| 5 | `/etc/profile.d/10-day7.sh`（SSH セッション用の環境変数）と `.claude` の symlink |

### 3-4. Docker Hub にリポジトリを作成

- [ ] [hub.docker.com](https://hub.docker.com/) で `kanedayutaro/day7-grpo` を **Public** で作成

Public にする理由: ストレージ無制限・転送無料。Private だと無料枠が 500MB しかなく 10GB のイメージを置けない。

> push 時に自動作成もされるが、その場合の公開設定は明示されないため、先に Public で作っておくほうが確実。

### 3-5. ビルドと push

```powershell
cd "C:\Users\yutar\projects\llm_basic_runpod\docker"
docker login

docker buildx build --platform linux/amd64 --push -t kanedayutaro/day7-grpo:v1 .
```

- [x] ✅ **2026-07-26 完了**。`kanedayutaro/day7-grpo:v1` を push 済み

```
index digest sha256:e09130d526159b7d099b66e23388cf7ab3a5ee4b0a90105fd27e473e9da826a7
linux/amd64  sha256:297b9ca4f7de4f043f4ef57eca24b932cab5bf291b6065c4a702e0c8bd21212e
```

所要時間の実測: ベース pull **17分**（13.03GB のレイヤー1枚を含む。docs の旧記述「10GB」は
過小で、実際は圧縮で約 14GB・展開後 43.6GB）、自作レイヤー 約70秒、**push 17分**。

> ⚠️ **push は「差分だけ」にならなかった。** buildkit はクロスリポジトリ・マウントの
> トークンを取りにいくが、実際には全レイヤーをアップロードした。`:v2` を出すときは
> ベース分が既に自分のリポジトリにあるため、そこで初めて短くなるはず。

### 3-6. ⚠️ RunPod に上げる前にローカルで検証する

Pod を起動すると課金が始まる。**GPU が要らない確認はローカルで全部済ませられる。**

```powershell
docker run --rm --entrypoint bash kanedayutaro/day7-grpo:v1 -lc `
  'id; claude --version; which python uv git rg; cat /usr/local/etc/mecabrc; ls -la ~/.claude*'
```

- [x] 実行ユーザーが `uid=1001(unsloth)` / `HOME=/home/unsloth`
- [x] `claude --version` が `2.1.220`
- [x] `which python` が `/opt/venv/bin/python`（システム側ではない）
- [x] `~/.claude` と `~/.claude.json` が `/workspace/` への symlink
- [x] ログインシェル（`-l`）で `VIRTUAL_ENV` / `UV_CACHE_DIR` / `GIT_CONFIG_GLOBAL` が入る
- [x] `score_tanka()` の自己テストが **5.0** を返す

> **`MECABRC` の実行時設定は不要になった。** イメージに焼いた `/usr/local/etc/mecabrc` だけで
> `MeCab.Tagger()` が解決する。`day7_grpo.py` の `_ensure_mecabrc()` は
> `/usr/local/etc/mecabrc` があれば何もしないので、そのままで整合する。

ベース 10GB の pull は初回のみ。push されるのは自作レイヤー（数百MB）だけなので数分で終わる。

**ディスクが足りなくなったら:**

```powershell
docker system df           # 内訳確認
docker builder prune       # ビルドキャッシュ削除
docker system prune -a     # 未使用イメージも削除
```

C ドライブの空き容量まで戻したい場合は、Docker Desktop 終了 → `wsl --shutdown` → `diskpart` で `C:\Users\yutar\AppData\Local\Docker\wsl\disk\docker_data.vhdx` を `compact vdisk`。

### 3-7. Docker Hub トークンを RunPod に登録

- [ ] Docker Hub で Access Token を発行
- [ ] RunPod の **Settings → Container Registry Auth** に登録

> 認証なしの Docker Hub pull は **IPアドレス単位で 100回/6時間**の制限があり、RunPod のホストは他テナントと IP を共有する。匿名のままだと `429` で Pod 起動が失敗しうる。

---

# Part 4. 本番 Pod と 2台からの SSH

所要 30分

### 4-1. カスタムテンプレートを作成

- [ ] **Templates → New Template**
- [ ] Container Image: **`kanedayutaro/day7-grpo:v1`**
- [ ] Container Disk: 30 GB
- [ ] **Volume Mount Path: `/workspace`** ← Network Volume をここにマウントする指定
- [ ] ⚠️ **Expose TCP Ports: `22`**
- [ ] Container Start Command: **空欄**（イメージの ENTRYPOINT を使う）

> Start Command は空欄にする。イメージが `ENTRYPOINT` を持つ場合、ここに書いた内容は
> その**引数として渡るだけ**で、独立したコマンドとしては実行されない（探索時に実証済み）。

### 4-2. Pod を起動

- [ ] このテンプレートで Deploy
- [ ] GPU: Part 2 と同じもの
- [ ] ⚠️ Network Volume をアタッチ
- [ ] ✍️ Connect 画面の IP とポートを記録欄に書いた

### 4-3. 2台から SSH 接続

⚠️ **ユーザーは `root` ではなく `unsloth`。** イメージの `USER` が `unsloth:runtimeusers`（uid 1001）
のため。`root@` で繋ぐと sshd は応答するのに `Permission denied (publickey)` で弾かれる
（探索時に最も時間を溶かした箇所。付録C 参照）。

**PC-A**

```powershell
runpodctl ssh info <pod-id>      # 毎回 ip と port を取り直す
ssh unsloth@<pod-ip> -p <port> -i "$env:USERPROFILE\.runpod\ssh\runpodctl-ssh-key"
```

**PC-B**（鍵を Settings に追加済みであること）

```bash
ssh unsloth@<pod-ip> -p <port> -i ~/.ssh/id_ed25519
```

- [ ] PC-A から接続できた
- [ ] PC-B から接続できた

> ⚠️ **ポートはコンテナ再起動で変わる**（Pod を作り直さなくても）。`~/.ssh/config` に固定で
> 書く運用は成立しない。毎回 `runpodctl ssh info` で取得すること。

### 4-4. 環境変数の引き継ぎを確認

ログイン直後のシェルで:

```bash
echo "HF_HOME=$HF_HOME"                             # /workspace/.cache/huggingface
echo "UV_CACHE_DIR=$UV_CACHE_DIR"                   # /workspace/uv_cache
echo "UNSLOTH_VLLM_STANDBY=$UNSLOTH_VLLM_STANDBY"   # 1
echo "GIT_CONFIG_GLOBAL=$GIT_CONFIG_GLOBAL"         # /workspace/.gitconfig
which python uv claude git
nvidia-smi
```

- [ ] 4つとも値が入っている
- [ ] `python` が `/opt/venv/bin/python` を指している
- [ ] `nvidia-smi` が GPU を表示する

### 4-5. ⚠️ Network Volume が本当にマウントされているか確認

```bash
df -h /workspace
```

- [ ] `mfs#euro-*.runpod.net:9421` のような**ネットワークFS**が表示される

> ⚠️ **アタッチを忘れてもエラーにならない。** `/workspace` はベースイメージ由来で必ず存在する
> ため、Volume 未アタッチでも普通に読み書きできてしまう。ただしそれは Container Disk 上の
> `/workspace` なので、**コンテナ再起動で全部消える**。「動いているのに永続しない」という
> 最も気づきにくい壊れ方なので、Pod を作るたびにこの確認を行う。
>
> `overlay` や `/dev/...` が表示されたら付け忘れ。Pod を作り直すしかない。

> 空だった場合は `docker/Dockerfile` が置く `/etc/profile.d/10-day7.sh` が効いていない。**SSH セッションは Dockerfile の `ENV` を継承しない**ため、この処理が無いと「Web Terminal では動くのに SSH だと動かない」状態になる。

**SSH が通らないときの切り分け順**

```bash
# Web Terminal から確認する
echo $PUBLIC_KEY              # 空なら RunPod への鍵登録を確認
cat ~/.ssh/authorized_keys     # = /home/unsloth/.ssh/。空ならイメージの entrypoint を確認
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
ls -la ~/.claude ~/.claude.json      # = /home/unsloth/（root ではない）
ls -la /workspace/.claude/
claude doctor
```

- [ ] `/home/unsloth/.claude` → `/workspace/.claude` の **symlink** になっている
- [ ] `/home/unsloth/.claude.json` → `/workspace/.claude.json` の **symlink** になっている
- [ ] `claude doctor` が正常

symlink はイメージに焼いてあるので張り直す必要はない。実体が Network Volume 側にあるため、
Pod を作り直しても再ログインが不要になる。実証は Part 6 で行う。

> symlink 自体は Container Disk 上のファイルだが、**ビルド時に作ってあるので再起動しても復活する**
> （コンテナ再起動 = イメージの状態に戻る）。消えるのは実行時に作ったものだけ。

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
# 1. RunPod コンソールでテンプレートから Pod を起動（⚠️ Network Volume をアタッチ）
# 2. 接続先を取得して、どちらかのPCから接続（⚠️ ユーザーは unsloth）
runpodctl ssh info <pod-id>
ssh unsloth@<pod-ip> -p <port> -i ~/.runpod/ssh/runpodctl-ssh-key

# 3. マウント確認（付け忘れると永続しない）
df -h /workspace

# 4. 作業（環境変数は設定済み、カレントは /workspace/repo）
git pull
tmux new -s day7
python day7_grpo.py

# 5. Claude Code
claude

# 5. 終了時は必ず Pod を Stop
```

**コードの同期（git 経由）**

`/workspace/repo` は GitHub リポジトリの clone。2台のPCと Pod の3者はこれで同期する。

```bash
# Pod 側 — ローカルの変更を取り込む
cd /workspace/repo && git pull

# Pod 側 — Pod で編集したものを戻す（認証は付録F）
git add -A && git commit -m "..." && git push
```

**成果物の取り出し（git 管理外のもの）**

`outputs/` は `.gitignore` で除外しているため git では運べない。scp を使う。

```powershell
# Pod → ローカル
scp -P <port> -i "$env:USERPROFILE\.runpod\ssh\runpodctl-ssh-key" `
    unsloth@<pod-ip>:/workspace/outputs/train.log .

# ローカル → Pod
scp -P <port> -i "$env:USERPROFILE\.runpod\ssh\runpodctl-ssh-key" `
    .\file.py unsloth@<pod-ip>:/workspace/repo/
```

⚠️ ポートは**コンテナ再起動で変わる**。毎回 `runpodctl ssh info <pod-id>` で取り直すこと。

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
| **SSH が `Permission denied (publickey)`** | **`root@` で繋いでいる**。イメージの実行ユーザーは `unsloth` | `ssh unsloth@<ip>` にする。sshd は応答するので原因が見えにくい |
| SSH だと `HF_HOME` が空 | `ENV` は SSH セッションに継承されない | Dockerfile が置く `/etc/profile.d/10-day7.sh` を確認 |
| 再起動したら `/workspace` が空 | Network Volume 未アタッチ。Container Disk 上の `/workspace` に書いていた | `df -h /workspace` で確認。Pod 作り直し |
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

### E-4. テンプレートの作成

```powershell
runpodctl template create --name day7-grpo `
  --image kanedayutaro/day7-grpo:v1 `
  --ports 22/tcp `
  --container-disk-in-gb 30 `
  --volume-mount-path /workspace
```

> ⚠️ **start command は指定しない。**
>
> 探索時、SSH が `Permission denied (publickey)` になった原因を「`--docker-args` 経由で
> `$PUBLIC_KEY` がホスト側で空に展開されたため」と推測し、`--docker-start-cmd`（配列形式）に
> 変えて Pod を作り直したが、**症状は変わらなかった**。
>
> **真の原因は `root@` で接続していたこと**（イメージの実行ユーザーは `unsloth`）。
>
> さらに判明したのは、**start command はそもそも実行されていなかった**という事実。
> イメージが `ENTRYPOINT` を定義している場合、start command はその**引数として渡るだけ**である。
> sshd が動いていたのはイメージの entrypoint が立てていたからで、`PUBLIC_KEY` の展開も
> イメージ側が正しく行っていた。こちらで何もする必要が無かった。
>
> **教訓**: カスタムイメージを使う前に `docker buildx imagetools inspect` で
> **ENTRYPOINT と User を確認する**。先にやっていれば Pod の作り直し（約15分・$0.15）は不要だった。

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
ssh -i "$env:USERPROFILE\.runpod\ssh\runpodctl-ssh-key" -p <port> unsloth@<ip>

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

# 付録F. Pod からの git push（認証）

clone は public なので認証不要だが、**push には認証が要る**。

⚠️ **`~/.gitconfig` と認証情報は Container Disk（`/home/unsloth/`）に置くと消える。**
§8-2 のとおり Pod を stop しなくても、コンテナ再起動だけで消える。
Claude Code の認証と同じ理由で、**`/workspace` に置いて symlink を張る**。

### F-1. Personal Access Token を使う（簡単）

GitHub で fine-grained PAT を発行（`Contents: Read and write`、対象リポジトリのみ）してから Pod で:

```bash
git config --global credential.helper 'store --file=/workspace/.git-credentials'
git config --global user.name  "kaneda yutaro"
git config --global user.email "kanedayutaro@gmail.com"

# 初回の push でユーザー名と PAT を聞かれる。以降は保存される
cd /workspace/repo && git push
```

> ⚠️ `/workspace/.git-credentials` は**平文**でトークンを保持する。`chmod 600` を付け、
> 有効期限を短めに設定し、Pod と Volume を破棄する際はトークンも revoke すること。

### F-2. SSH deploy key を使う（推奨）

トークンを平文で置きたくない場合。鍵を `/workspace` 側に生成する。

```bash
ssh-keygen -t ed25519 -f /workspace/.ssh/github -N "" -C "runpod-day7"
cat /workspace/.ssh/github.pub
```

出力を GitHub リポジトリの **Settings → Deploy keys** に *Allow write access* で登録し、Pod 側で:

```bash
git -C /workspace/repo remote set-url origin git@github.com:chelsea-crown/llm_basic_runpod.git
git config --global core.sshCommand "ssh -i /workspace/.ssh/github -o IdentitiesOnly=yes"
```

deploy key は**そのリポジトリだけ**に権限が限定されるため、アカウント全体を握る PAT より安全。

### F-3. `~/.gitconfig` の永続化

上記の `git config --global` は `/home/unsloth/.gitconfig` に書かれるため、そのままでは消える。

```bash
mv /home/unsloth/.gitconfig /workspace/.gitconfig 2>/dev/null || true
ln -sfn /workspace/.gitconfig /home/unsloth/.gitconfig
```

この symlink は Claude Code の `.claude` / `.claude.json` と同じ扱いなので、
**自作イメージのログイン時スクリプト（T-06）でまとめて張る**のが正しい形。

---

# 付録D. 参考リンク

- [RunPod: Storage types](https://docs.runpod.io/pods/storage/types) / [Create network volumes](https://docs.runpod.io/pods/storage/create-network-volumes) / [Transfer files](https://docs.runpod.io/pods/storage/transfer-files) / [Use SSH](https://docs.runpod.io/pods/configuration/use-ssh) / [Custom template](https://docs.runpod.io/pods/templates/create-custom-template)
- [unsloth/unsloth — Docker Hub](https://hub.docker.com/r/unsloth/unsloth) / [Unsloth Docker docs](https://unsloth.ai/docs/get-started/install/docker)
- [Docker Hub usage and rate limits](https://docs.docker.com/docker-hub/usage/)
- [Claude Code — Advanced setup](https://code.claude.com/docs/en/setup)
