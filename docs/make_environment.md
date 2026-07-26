# RunPod 学習環境構築プラン（Day7 / GRPO）

最終更新: 2026-07-26

---

## 1. ゴール

1. **2台のPCのどちらからでも、同一の RunPod 環境に SSH で接続できる**
2. **接続先の pod 上で Claude Code が使える**（認証は pod を作り直しても維持される）
3. **`Matsuo_Lab_LLMbasic_Day7_演習.ipynb`（GRPO による短歌生成の強化学習）が固定環境で再現実行できる**

### 非ゴール

- ローカルPCでの GPU 学習（本機は Intel Iris Xe のみ、NVIDIA GPU 非搭載のため不可能）
- Day7 以外の回（Day2〜Day8）への対応。ただし同じ土台を後から流用できる構成にする
- CI（GitHub Actions）でのイメージ自動ビルド。→ 「6. 却下した案」参照

---

## 2. 設計方針と根拠

| 決定事項 | 内容 | 根拠 |
|---|---|---|
| ベースイメージ | `unsloth/unsloth` を `FROM` に使う | 公式が torch / vLLM / unsloth の動作する組み合わせを検証済みで配布している。自前で解く必要がない |
| 自前イメージ | ベースに**薄い差分レイヤーのみ**を積む | 追加は数百MB。ローカルビルドが数秒、push も一瞬で済む |
| レジストリ | Docker Hub の **public** リポジトリ | public はストレージ無制限・転送無料。GHCR 無料枠は 500MB しかなく 10GB のイメージを置けない |
| バージョン固定 | ベースは **digest 固定**、自作イメージは `:v1` `:v2`（`:latest` 禁止） | 「pod を作り直したら環境が変わっていた」を防ぐ唯一の手段 |
| 永続化 | コード・HFキャッシュ・成果物・Claude Code 認証は **Network Volume `/workspace`** | pod は使い捨て。状態は全て volume に集約する。Network Volume は3種のストレージ中で**最も永続的かつ最も安価**（下表） |
| コード同期 | `/workspace/repo` を [GitHub リポジトリ](https://github.com/chelsea-crown/llm_basic_runpod)の **clone** にする | 2台のPCと pod の3者を同じ手段で同期できる。`runpodctl send` / `scp` の手作業と違い、どれが最新か迷わない。push には認証が必要（`setup_runpod.md` 付録F） |
| venv | ⚠️ **ベースイメージ既存の `/opt/venv` にそのまま積む**（新規に venv を作らない・`--system` も使わない） | `unsloth/unsloth` は torch 一式を `/opt/venv`（Python 3.12）に持ち、`VIRTUAL_ENV=/opt/venv` と PATH を設定している。ここに追加すれば二重持ちを避けられる。**`--system` を付けると `/usr/bin/python3` 側に入ってしまい、torch が見えず動かない** |
| 実行ユーザー | **`unsloth`（uid 1001、sudo 所属）**。root ではない | イメージが `USER unsloth:runtimeusers` を指定している。SSH も `unsloth@` で接続する |
| SSH | イメージ内で **sshd を起動**し `PUBLIC_KEY` を `authorized_keys` に展開 | RunPod のカスタムイメージで実 SSH（VS Code Remote / scp）を使うための必須要件 |
| ビルド場所 | **ローカルPC**（Docker Desktop） | ベース10GBを1回 pull するだけ。以降はレイヤーキャッシュが効く |

### 構成図

```
[PC-A] ──┐
         ├── SSH (公開鍵は RunPod アカウントに両方登録) ──> [RunPod Pod]
[PC-B] ──┘                                                    │
                                                              │ image: kanedayutaro/day7-grpo:v1
                                                              │        └─ FROM unsloth/unsloth@sha256:...
                                                              │
                                                    Network Volume /workspace
                                                    ├── repo/               コード（GitHub の clone）
                                                    ├── .cache/huggingface/ HF_HOME（イメージが設定）
                                                    ├── uv_cache/           UV_CACHE_DIR
                                                    ├── outputs/            LoRA チェックポイント
                                                    ├── .claude/            Claude Code 設定
                                                    ├── .claude.json        Claude Code 認証セッション
                                                    ├── .gitconfig          git 設定
                                                    └── .git-credentials    git 認証（PAT 方式の場合）
```

`repo/` は <https://github.com/chelsea-crown/llm_basic_runpod> の clone。
**PC-A / PC-B / pod の3者が同じリポジトリを介して同期する**（`git pull` / `git push`）。

ローカルPCには**何もインストールしない**（SSH クライアントと git のみ）。したがって PC 間の環境差は原理的に発生しない。

### RunPod ストレージ3種の使い分け

| 種類 | 消えるタイミング | 料金（GB/月） | 本構成での用途 |
|---|---|---|---|
| Container Disk | **pod を stop した時点で消える** | $0.10 | OS・Python パッケージ。**イメージに焼くので消えて問題ない** |
| Volume Disk（pod 付属） | stop では残る / **terminate で消える** | 稼働中 $0.10・**停止中 $0.20** | 使わない |
| **Network Volume** | **pod を消しても残る**。複数 pod で共有可 | **$0.07（停止中も同額）** | `/workspace` 一式。コード・キャッシュ・成果物・Claude Code 認証 |

**この表が本構成の根拠**である。Container Disk は pod を stop しただけで消えるため、

- 実行時に `pip install` する運用は、stop のたびに再インストールが必要になる → **イメージに焼く**
- `~/.claude`（= `/home/unsloth/.claude`）をそのまま置くと認証が毎回消える → **volume へ symlink**（T-06）

という設計が導かれる。またコスト面でも Network Volume が最安（停止中で Volume Disk の 1/3）であり、選択に迷う要素はない。

---

## 3. チケット一覧

| ID | タイトル | 依存 | 目安 |
|---|---|---|---|
| T-01 | RunPod アカウント設定（SSH鍵2台分・Docker Hub トークン） | — | 20分 |
| T-02 | Network Volume 作成とディレクトリ設計 | T-01 | 15分 |
| T-03 | ベースイメージの digest 取得 | — | 5分 |
| T-04 | **探索 pod で Day7 を通し、依存を確定する** | T-01,T-02,T-03 | 1〜2時間 |
| ~~T-05~~ | ~~`entrypoint.sh` 作成~~ ⛔ **破棄**（ベースイメージが提供） | — | — |
| T-06 | `Dockerfile` 作成 | T-04, T-05 | 30分 |
| T-07 | ローカルビルドと Docker Hub への push | T-06 | 30分 |
| T-08 | RunPod カスタムテンプレート作成と2台からの SSH 疎通確認 | T-07 | 30分 |
| T-09 | Claude Code の認証と永続化の確認 | T-08 | 20分 |
| T-10 | Day7 のスクリプト化と通し実行 | T-08 | 1時間 |
| T-11 | 再現性検証（pod 破棄 → 再作成）と運用手順の記録 | T-09, T-10 | 30分 |

**T-04 が全体のクリティカルパス**であり、唯一結果を予測できない工程。ここで確定した内容を T-05〜T-07 に機械的に流し込む。

---

## 4. チケット詳細

### T-01 — RunPod アカウント設定

**作業**

1. 2台のPCそれぞれで SSH 鍵を生成（既にあれば流用）
   ```bash
   ssh-keygen -t ed25519 -C "pc-a"    # PC-A で
   ssh-keygen -t ed25519 -C "pc-b"    # PC-B で
   ```
2. RunPod の Settings → SSH Public Keys に**両方の公開鍵を登録**（改行区切りで複数可）
3. Docker Hub でアクセストークンを発行し、RunPod の Settings → Container Registry Auth に登録

**完了条件**

- RunPod のアカウント設定に公開鍵が2つ並んでいる
- Docker Hub の認証情報が RunPod に登録されている

**補足**

- 手順3は必須。認証なしの Docker Hub pull は **IPアドレス単位で 100回/6時間**の制限があり、RunPod のホストは他テナントと IP を共有するため、匿名 pull だと `429 Too Many Requests` で失敗しうる。認証すれば自分のアカウント枠（200回/6時間）になる
- 鍵はイメージに焼き込まない。イメージが個人専用になり再利用できなくなる

---

### T-02 — Network Volume 作成とディレクトリ設計

**作業**

0. **先に GPU の空き状況を確認する（この時点では Deploy しない）**
   - RTX 4090 (24GB) が確保できる**データセンター名を控える**
   - Network Volume はデータセンターを固定し、**そのボリュームを使う Pod は同じデータセンターに限定される**。GPU が無いデータセンターに作るとボリュームごと作り直しになる

   ⚠️ **Network Volume は一部のデータセンターでしか使えない。** 2026-07 時点で対応しているのは次の18箇所のみ:

   ```
   AP-IN-2, AP-JP-1, CA-MTL-3, CA-MTL-4, EU-CZ-1, EU-FR-1, EU-RO-1,
   EUR-IS-1, EUR-IS-3, EUR-NO-1, EUR-NO-2, US-CA-2, US-IL-1, US-MD-1,
   US-MO-2, US-NC-1, US-NE-1, US-TX-3
   ```

   最新の一覧は、非対応DCを指定して `network-volume create` を実行するとエラーメッセージに列挙される。

   **この制約を踏まえた調査結果（2026-07-26 実測）**

   | DC | GPU | 在庫 |
   |---|---|---|
   | **EU-RO-1** | **RTX 4090 (24GB)** | **High** ← 採用 |
   | EU-RO-1 | RTX 5090 (32GB) | Medium |
   | EU-CZ-1 / EUR-IS-1 / EUR-NO-1 / US-CA-2 / US-IL-1 | RTX 4090 | Low |

   - **RTX A5000（最安 $0.16〜0.27/hr）は Network Volume 対応DCのどこにも在庫が無い**
   - **AP-JP-1（日本）は H200 SXM / H100 SXM のみ**。レイテンシは最良だが $2〜4/hr 帯で Gemma3 1B には過剰
   - 在庫が "Low" のDCは Pod を起動できない可能性がある。Volume はDCに固定されるため、**在庫の厚い EU-RO-1 を選ぶ**

1. Storage → **New Network Volume** で作成（**20GB**）
   - Data Center: 手順0で確認したもの / Tier: Standard
   - GPU pod と**同一データセンター**にすること
   - **$0.07/GB/月 が pod の稼働状況に関わらず常時発生**する。20GB で約 $1.4/月

   **サイズを 20GB とする根拠**

   | 用途 | 実サイズ |
   |---|---|
   | `repo/`（ノートブック + スクリプト） | < 10 MB |
   | `.cache/huggingface/`（`unsloth/gemma-3-1b-it` bf16） | 約 2 GB |
   | `uv_cache/` | 数百 MB（依存はイメージに焼くためほぼ使わない） |
   | `outputs/`（LoRA rank 8 のアダプタ） | 1チェックポイント数十 MB |
   | `.claude/` | < 10 MB |
   | **合計** | **約 3 GB** |

   Gemma3 **1B** + LoRA rank 8 のため実サイズは小さい。20GB で6倍以上の余裕がある。
   Network Volume は**拡張はできるが縮小はできない**（上限 4TB）ため、迷ったら小さく始めるのが合理的。
   Day8（複数モデルを vLLM で動かす回）まで同じ volume に載せる場合は、その時点で拡張する。
2. マウント先は `/workspace`
3. 以下のレイアウトを作る（T-04 の pod 内で実施）
   ```
   /workspace/
   ├── repo/               # GitHub リポジトリの clone（git clone で作る）
   ├── .cache/huggingface/ # HF_HOME — イメージが設定済み。自分で作らなくてよい
   ├── uv_cache/           # UV_CACHE_DIR
   ├── outputs/            # 学習成果物（.gitignore で git 管理外）
   ├── .claude/            # Claude Code 設定
   ├── .claude.json        # Claude Code 認証
   ├── .gitconfig          # git 設定（Container Disk に置くと消えるため）
   └── .git-credentials    # git 認証（PAT 方式の場合）
   ```

   `repo/` だけは `mkdir` ではなく `git clone` で作る。`outputs/` を `repo/` の外に置いているのは、
   学習成果物を git 管理から確実に外すため（`.gitignore` にも `outputs/` を記載済み）。

**完了条件**

- Volume が作成され、リージョンを記録してある
- 上記ディレクトリが存在する

**注意**

- **Network Volume は Pod 作成時にしかアタッチできない。** 後から付け外しするには Pod を削除するしかない。T-04 / T-08 で Pod を作る際、アタッチを忘れないこと
- **venv を volume に置かない**。venv は内部に絶対パスを持つため、ベース Python が変わると壊れる。また volume 前提になるとイメージ単体で動かなくなり、Docker 化の意味が失われる
- 「インストール済みパッケージ」ではなく「**ダウンロード済み wheel のキャッシュ**」を volume に置くのが正解（`UV_CACHE_DIR`）

---

### T-03 — ベースイメージの digest 取得

**作業**

```bash
docker buildx imagetools inspect unsloth/unsloth:latest
```

出力の `Digest: sha256:...` を控える。

**完了条件**

- digest を本ドキュメントの「7. 確定値」に記録した

**理由**

`:latest` のままだと上流の更新でビルド結果が変わり、「同じ Dockerfile なのに環境が違う」が発生する。digest で固定すればバイト単位で同一のベースが保証される。

---

### T-04 — 探索 pod で Day7 を通し、依存を確定する ★最重要

**目的**: 公式イメージに**何が足りないか**を実地で確定する。Dockerfile はこの結果を書き写すだけにする。

**作業**

1. RunPod で pod を起動
   - Image: `unsloth/unsloth:latest`
   - GPU: **RTX 4090 (24GB)**。bf16 と vLLM のため **Ampere 以降が必須**。T4 は不可
   - Network Volume: T-02 のものを `/workspace` にマウント（**Pod 作成時にしか指定できない**）
   - Container Disk: 30GB 程度

   探索段階から SSH を使えるようにすると、以降の作業を CLI で自動化できる。
   そのためには sshd を起動する start command が必要になる。

   ⚠️ **`pod create --docker-args` で渡してはいけない。** シェル文字列として扱われる過程で
   `$PUBLIC_KEY` がホスト側で空文字に展開され、**sshd は起動するが `authorized_keys` が空**になる。
   接続はできるのに `Permission denied (publickey)` で弾かれ、原因が非常に分かりにくい。

   **`template create --docker-start-cmd`（カンマ区切りの配列形式）を使うこと。**
   実際のコマンドは `setup_runpod.md` の付録 E-4 を参照。

2. Day7 のファイルを pod に置く。**GitHub リポジトリから `git clone` する**
   ```bash
   git clone https://github.com/chelsea-crown/llm_basic_runpod.git /workspace/repo
   cd /workspace/repo
   ```
   public リポジトリなので clone に認証は不要。push する場合のみ認証が要る（`setup_runpod.md` 付録F）。

   > 単発のファイル転送だけなら `runpodctl send` / `receive` も使える（全 pod にプリインストール済み、SSH 不要）。

3. 既存バージョンを確認
   ```bash
   python -c "import torch, transformers, trl, unsloth; \
     print('torch', torch.__version__, torch.version.cuda); \
     print('transformers', transformers.__version__); \
     print('trl', trl.__version__); \
     print('unsloth', unsloth.__version__)"
   python -c "import vllm; print('vllm', vllm.__version__)"
   ```

4. Day7 が要求するピン（`transformers==4.56.2` / `trl==0.22.2`）と**一致するか判定**
   - 一致 → 追加インストールは MeCab だけで済む（最良ケース）
   - 不一致 → どちらに合わせるか判断する。**まずはベースイメージ側のバージョンで Day7 を動かしてみる**こと。上流が検証済みの組み合わせを崩すほうがリスクが高い

5. 不足分をインストール
   ```bash
   export UV_CACHE_DIR=/workspace/uv_cache
   # HF_HOME はイメージが /workspace/.cache/huggingface に設定済みなので触らない

   uv pip install --system mecab-python3 unidic-lite
   # ↓ 手順4で不一致だった場合のみ
   # uv pip install --system transformers==4.56.2
   # uv pip install --system --no-deps trl==0.22.2
   ```

6. 整合性チェック
   ```bash
   uv pip check
   ```
   `--no-deps` を使った直後は必ず実行する。宣言と実体の食い違いを検出できる。

7. Day7 をノートブックのまま、または順に実行して**最後まで通す**
   - 特に確認すべき点:
     - `import MeCab` と `score_tanka()` が動くか（`unidic-lite` の辞書解決）
     - `UNSLOTH_VLLM_STANDBY=1` が unsloth import 前に設定されているか
     - GRPO 学習が `max_steps=50` まで走るか
     - VRAM が足りるか（`num_generations=4`, `max_seq_length=1024`）

8. 記録（**pod を止める前に必ず実施**）
   ```bash
   uv pip freeze > /workspace/repo/day7.lock.txt
   ```
   加えて、**実際に叩いたコマンドを順序どおり** `/workspace/repo/` にメモとして残す。これが T-06 の入力になる。

**完了条件**

- `uv pip check` がエラーなし
- Day7 の学習が 50 ステップ完走し、学習後の生成が `<思考>…</思考><答え>…</答え>` 形式で出る
- `day7.lock.txt` と追加コマンド一覧が `/workspace/repo/` に保存されている

**注意**

- **手順5でインストールした内容は Container Disk に入るため、pod を stop した時点で消える。** 手順8の記録を取る前に止めると探索をやり直しになる。`/workspace`（Network Volume）配下のファイルだけが残る
- インストールは**必ず記録しながら**行う。「動いたけど何をしたか覚えていない」が最悪の結果
- 探索中の pod は課金され続ける。中断する場合は手順8を済ませてから stop する

---

### T-05 — `entrypoint.sh` 作成 ⛔ **破棄**

> **T-04 の実測により不要と判明した。以下は記録として残すだけで、実施しない。**
>
> ベースイメージが `ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]` を持ち、**sshd の起動と
> `PUBLIC_KEY` の `authorized_keys` への展開を既に行っている**。自前の entrypoint は不要。
>
> また以下の雛形は `/root/` を前提にしているが、**実行ユーザーは `unsloth`（uid 1001）**なので
> 正しくは `/home/unsloth/`。`HF_HOME` と `UNSLOTH_VLLM_STANDBY` もイメージが設定済み。
>
> 必要な処理（`profile.d` と symlink）は T-06 の Dockerfile に取り込んである。

**作業**: `docker/entrypoint.sh` を作成する。

```bash
#!/usr/bin/env bash
set -euo pipefail

# --- 1. Network Volume 側にディレクトリを用意 -------------------------------
mkdir -p /workspace/{repo,hf_cache,uv_cache,outputs,.claude}
[ -f /workspace/.claude.json ] || echo '{}' > /workspace/.claude.json

# --- 2. Claude Code の設定/認証を volume に逃がす ---------------------------
#   pod を作り直しても再ログイン不要にするため
rm -rf /root/.claude /root/.claude.json
ln -sfn /workspace/.claude      /root/.claude
ln -sfn /workspace/.claude.json /root/.claude.json

# --- 3. SSH ログインシェルに環境変数を引き継ぐ ------------------------------
#   重要: SSH セッションは Docker の ENV を継承しない
cat > /etc/profile.d/10-runpod-env.sh <<'EOF'
export HF_HOME=/workspace/hf_cache
export UV_CACHE_DIR=/workspace/uv_cache
export UNSLOTH_VLLM_STANDBY=1
export PATH="/root/.local/bin:$PATH"
cd /workspace/repo 2>/dev/null || true
EOF
chmod +x /etc/profile.d/10-runpod-env.sh
grep -q '10-runpod-env' /root/.bashrc || \
  echo '. /etc/profile.d/10-runpod-env.sh' >> /root/.bashrc

# --- 4. SSH 公開鍵の展開（RunPod が PUBLIC_KEY を注入する）------------------
mkdir -p /root/.ssh && chmod 700 /root/.ssh
if [ -n "${PUBLIC_KEY:-}" ]; then
  echo "$PUBLIC_KEY" >> /root/.ssh/authorized_keys
  chmod 600 /root/.ssh/authorized_keys
fi

# --- 5. sshd 起動 -----------------------------------------------------------
mkdir -p /run/sshd
service ssh start

# --- 6. コンテナを維持 ------------------------------------------------------
exec sleep infinity
```

**完了条件**

- ファイルが作成され、実行権限が付いている

**注意（ハマりどころ）**

- **手順3が最重要**。`Dockerfile` の `ENV` は `docker run` のプロセスにしか効かず、**SSH でログインしたシェルには引き継がれない**。これを忘れると「Web ターミナルでは動くのに SSH だと `HF_HOME` が未設定でモデルを再ダウンロードする」という現象が起きる
- `PUBLIC_KEY` は RunPod が pod 起動時に注入する。アカウントに登録した鍵が全て入る
- pod の TCP port 22 を公開する設定（T-08）とセットでないと機能しない

---

### T-06 — `Dockerfile` 作成 ✅ 完了

**成果物**: [`docker/Dockerfile`](../docker/Dockerfile)

**このドキュメントに Dockerfile を再掲しない。** 実ファイルと下書きが二重管理になり、
片方だけ直して食い違う（実際に一度そうなった）。設計の根拠だけをここに残す。

**T-04 の実測で判明した事実により、当初想定より大幅に簡素になった。**

ベースイメージ `unsloth/unsloth` は次を既に備えている:

- `ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]` が **sshd を起動し `PUBLIC_KEY` を展開する**
  → 自前の sshd 導入・entrypoint 作成は**不要**（T-05 は破棄）
- `UNSLOTH_VLLM_STANDBY=1` と `HF_HOME=/workspace/.cache/huggingface` を `ENV` で設定済み
- tmux 設定 (`~/.tmux.conf`)、Node.js、Bun、Jupyter 一式を同梱
- MeCab 本体は導入済み（`mecab` 0.996.13。**`unidic-lite` と `mecabrc` のみ不足**）

したがって自作イメージが足すのは次の5つだけ。

| | 内容 | 理由 |
|---|---|---|
| 1 | `unidic-lite` を `/opt/venv` に | ⚠️ `--system` を付けると `/usr/bin/python3` 側に入り torch が見えない |
| 2 | `/usr/local/etc/mecabrc` | イメージの `mecab` がこのパスを要求するが存在しない。実行時は sudo が使えないため build 時に置く |
| 3 | `git` / `curl` / `ripgrep` | `/workspace/repo` の clone / pull ほか |
| 4 | Claude Code **2.1.220** | 指定なしだと `latest` になり固定環境の原則から外れる。要 Pro / Max / Team / Enterprise |
| 5 | `/etc/profile.d/10-day7.sh` と `.claude` の symlink | 下記 |

**5 の中身と根拠**

- **SSH セッションは Dockerfile の `ENV` を継承しない。** これが無いと SSH で入ったとき
  `python` も `uv` も見つからない（T-04 で実際に発生）
- `profile.d` は**ログインシェルしか読まない**ため、`/etc/bash.bashrc` からも source する
- `UV_LINK_MODE=copy`: `UV_CACHE_DIR` を Network Volume に置くと `/opt/venv` と別ファイル
  システムになりハードリンクが張れず警告が出る。これを抑止する
- `GIT_CONFIG_GLOBAL=/workspace/.gitconfig`: git 設定を volume に逃がす。symlink より単純
- `.claude` / `.claude.json` の symlink は**ビルド時に張る**。symlink はパス文字列にすぎず
  ターゲット未存在でも張れるため、実行時に `/workspace` がマウントされれば解決する。
  ⚠️ Claude Code のインストール**後**に張ること（先に張るとインストーラが失敗する）

**⚠️ `/workspace` には書き込まない**

RunPod が起動時に Network Volume を `/workspace` にマウントするため、ビルド時に書いたものは
実行時に隠れて到達不能になる（shadowing）。`/workspace` の中身を作る作業（`git clone`、
`mkdir`）はすべて実行時に行う。Dockerfile が担当するのは `/opt/venv`・`/usr/local/etc`・
`/etc/profile.d`・`/home/unsloth` といった **`/workspace` の外**だけ。

**その他の補足**

- **transformers / trl を Day7 のピンに合わせない。** イメージは 4.57.6 / 0.23.1 を積んでおり、これは上流が検証済みの組み合わせ。ノートブックのピン（4.56.2 / 0.22.2）に落とすほうがリスクが高い

**完了条件**

- `docker buildx build` が成功する
- `docker run` して `python -c "import unsloth, vllm, MeCab"` と `claude --version` が通る

---

### T-07 — ローカルビルドと Docker Hub への push

**作業**

```bash
cd docker

# Docker Hub の public リポジトリを事前に作成しておく
docker login

docker buildx build \
  --platform linux/amd64 \
  --push \
  -t kanedayutaro/day7-grpo:v1 \
  .
```

**完了条件**

- Docker Hub 上に `day7-grpo:v1` が **public** で存在する

**補足**

- ベース10GBの pull は**初回のみ**。2回目以降はキャッシュが効き、push されるのは自作レイヤー（数百MB）だけ
- `--push` を使い `--load` は使わない。`--load` はローカルのイメージストアにもう一部コピーを作りディスクを余計に食う
- ディスクが不足したら `docker builder prune` → `docker system prune -a`。Windows の C: 空き容量まで戻したい場合は、`wsl --shutdown` 後に `diskpart` で `docker_data.vhdx` を `compact vdisk`（Windows 11 Home では `Optimize-VHD` は使えない）

---

### T-08 — RunPod カスタムテンプレート作成と SSH 疎通確認

**作業**

1. RunPod で Template を作成
   - Container Image: `kanedayutaro/day7-grpo:v1`
   - Container Disk: 30GB
   - Volume Mount Path: `/workspace`
   - **Expose TCP Ports: `22`**
   - Container Start Command: 空欄（イメージの ENTRYPOINT を使う）
2. そのテンプレートで pod を起動（GPU は T-04 と同じもの）
3. **両方のPCから** SSH 接続。⚠️ ユーザーは `root` ではなく **`unsloth`**
   ```bash
   ssh unsloth@<pod-ip> -p <mapped-port> -i ~/.ssh/id_ed25519
   ```
4. 環境変数が引き継がれているか確認
   ```bash
   echo $HF_HOME $UV_CACHE_DIR $UNSLOTH_VLLM_STANDBY $GIT_CONFIG_GLOBAL
   df -h /workspace     # Network Volume がマウントされているか
   nvidia-smi
   ```

**完了条件**

- PC-A / PC-B の**両方から** SSH でログインできる
- ログイン直後のシェルで上記3つの環境変数が設定されている
- `nvidia-smi` が GPU を表示する

**トラブル時**

- SSH が通らない → TCP 22 の公開設定、`PUBLIC_KEY` の注入（`echo $PUBLIC_KEY` で確認）、`service ssh status` の順に切り分ける
- 環境変数が空 → T-05 手順3（`/etc/profile.d`）が効いていない

---

### T-09 — Claude Code の認証と永続化の確認

**作業**

1. pod 上で起動
   ```bash
   cd /workspace/repo && claude
   ```
2. 表示された URL をローカルPCのブラウザで開き、認証コードを pod 側に貼り戻す
3. 認証情報が volume 側に書かれていることを確認
   ```bash
   ls -la ~/.claude ~/.claude.json   # = /home/unsloth/。symlink になっているか
   ls -la /workspace/.claude/
   ```
4. `claude doctor` で診断が通ることを確認

**完了条件**

- pod 上で `claude` が起動し、対話できる
- `/home/unsloth/.claude` と `/home/unsloth/.claude.json` が `/workspace` 配下へのシンボリックリンクになっている

**補足**

- Claude Code は Pro / Max / Team / Enterprise / Console アカウントが必要（無料プランは対象外）
- 認証セッションは `~/.claude.json` に入るため、これを volume に逃がすことで **pod を作り直しても再ログイン不要**になる。T-11 でこれを実際に検証する

---

### T-10 — Day7 のスクリプト化と通し実行

**作業**

1. `Matsuo_Lab_LLMbasic_Day7_演習.ipynb` を `/workspace/repo/` に配置
2. `day7_grpo.py` として書き出す。変換方針:
   - **セル2・セル3（インストール）は削除**。イメージ側で解決済み
   - `os.environ["UNSLOTH_VLLM_STANDBY"] = "1"` は残しても無害（ENV と二重だが冪等）
   - `output_dir` を `/workspace/outputs` に変更
   - モデル保存先を `/workspace/outputs/gemma-3` に変更
3. tmux 上で実行
   ```bash
   tmux new -s day7
   python day7_grpo.py 2>&1 | tee /workspace/outputs/train.log
   # detach: Ctrl-b d   /   再接続: tmux attach -t day7
   ```

**完了条件**

- 50 ステップ完走し、`/workspace/outputs/` に LoRA アダプタが保存される
- 学習後の生成が指定フォーマット（`<思考>` / `<答え>`）に従う
- SSH を切断しても学習が継続する（tmux）

**補足**

- tmux は必須ではないが（`max_steps=50` は短い）、ステップ数を増やす場合は接続断で学習が死ぬのを防げる。2台を行き来する運用とも相性が良い
- ノートブックのセル26とセル32でプロンプトが異なる（`"秋の空"` と `"テーマ:秋の空"`）。学習前後を比較する目的なら揃えること

---

### T-11 — 再現性検証と運用手順の記録

**作業**

1. pod を**破棄**する（volume は残す）
2. 同じテンプレートから pod を**再作成**
3. 以下がすべて満たされることを確認
   - [ ] 両PCから SSH でログインできる
   - [ ] `claude` が**再ログインなしで**起動する
   - [ ] `python -c "import unsloth, vllm, MeCab"` が通る
   - [ ] `uv pip check` がクリーン
   - [ ] `python day7_grpo.py` が**モデル再ダウンロードなしで**開始する（HFキャッシュが効いている）
4. 日常運用の手順を本ドキュメントの「8. 運用手順」に追記

**完了条件**

- 上記チェックリストが全て満たされる

**この検証の意味**

「どのPCからでも同じ環境」が本当に成立しているかは、**pod を捨てて作り直して初めて確認できる**。ここを飛ばすと、半年後に pod を作り直した時に動かないことが発覚する。

---

## 5. リスクと対策

| リスク | 影響 | 対策 |
|---|---|---|
| ベースイメージの transformers / trl が Day7 のピンと不一致 | Day7 が動かない | T-04 で判定。まずベース側のバージョンで動かし、駄目なら `--no-deps` で最小限だけ上書き |
| `--no-deps` によるバージョン不整合 | 実行時に不可解なエラー | インストール直後に必ず `uv pip check` |
| SSH セッションに環境変数が引き継がれない | HFキャッシュが効かず毎回再DL | T-05 手順3（`/etc/profile.d`）。T-08 で必ず確認 |
| Docker Hub の匿名 pull 制限（100回/6h・IP単位） | pod 起動失敗 `429` | T-01 手順3で認証情報を RunPod に登録 |
| Network Volume のデータセンターに目的の GPU が無い | ボリュームごと作り直し | T-02 手順0 で先に GPU 空き状況を確認してからボリュームを作る |
| Pod 作成時に Network Volume のアタッチを忘れる | 後から付けられず Pod 作り直し | T-04 / T-08 の Deploy 時に必ず選択する |
| **探索 pod で入れたパッケージが stop で消える** | T-04 のやり直し | Container Disk は stop で消える仕様。手順8の記録を `/workspace` に保存してから止める |
| Claude Code の認証が pod 停止で消える | 毎回ログインし直し | `/home/unsloth/.claude` `.claude.json` を Network Volume へ symlink（T-06）。T-11 で検証 |
| **Network Volume のアタッチ忘れに気づかない** | 永続しないまま作業し、再起動で全消失 | `/workspace` はイメージ由来で必ず存在するためエラーにならない。Pod を作るたび `df -h /workspace` で確認する |
| ローカルの C: ディスク逼迫 | ビルド失敗 | 現状 140GB 空きで十分。逼迫時は `docker builder prune` → `diskpart` で vhdx 圧縮 |
| pod の停止忘れ | 課金継続 | 作業終了時は必ず stop。volume 内容は保持される |

---

## 6. 却下した案（記録）

| 案 | 却下理由 |
|---|---|
| `nvidia/cuda` からゼロでイメージを構築 | torch / vLLM / unsloth の組み合わせ探索が高コスト。公式イメージが既に解決済み |
| GitHub Actions でイメージをビルド | 標準ランナーのディスクが **14GB** しかなく 20GB 級イメージが入らない。回避策（`free-disk-space`）を入れても余裕がなく、Actions キャッシュ上限 10GB のためレイヤーキャッシュも効かず毎回フルビルドになる。料金（public は無料 / private も $0.006/分）は問題ではない |
| GHCR にイメージを保存 | 無料枠がストレージ 500MB・転送 1GB/月。10GB のイメージを置けない。Docker Hub は public なら容量無制限 |
| Network Volume 上に venv を作る | venv は絶対パスを内部に持ち壊れやすい。またイメージ単体で動かなくなり Docker 化の意味が消える。wheel キャッシュ（`UV_CACHE_DIR`）を置くのが正しい形 |
| 公式イメージをそのまま使い、毎回 `setup.sh` を叩く | sshd と `PUBLIC_KEY` の処理が必要になった時点で結局カスタムイメージになる。手順の叩き忘れによる環境ブレも生む |

---

## 7. 確定値（作業しながら埋める）

| 項目 | 値 |
|---|---|
| ベースイメージ digest | `unsloth/unsloth@sha256:f21629b9ae4ed11231768edfaed0f40d41d85d6ea9a71e8096a3d96ea0311772` |
| Claude Code バージョン | **2.1.220** |
| Docker Hub リポジトリ | **`kanedayutaro/day7-grpo`**（public） |
| イメージタグ | `v1` |
| コードリポジトリ | <https://github.com/chelsea-crown/llm_basic_runpod> |
| **Network Volume データセンター** | **EU-RO-1**（ルーマニア） |
| **Network Volume** | id `7quyajpw95` / name `llm-basic` / **20GB**（約 $1.4/月）。拡張可・縮小不可 |
| **GPU** | **RTX 4090 (24GB) / Secure Cloud / $0.69/hr** |
| 探索用 Pod | id `d7ygavqopwh62j` / name `day7-explore` |
| SSH 登録鍵 | `yutar@yk`（`~/.ssh/devbox_rsa`）、`runpodctl-ssh-key`（`~/.runpod/ssh/`） |
| torch / vLLM / transformers / trl | _(T-04)_ |

**CLI 環境**: `runpodctl` 2.7.2 を `~/.local/bin` に導入済み。API キーは `~/.runpod/config.toml`。

---

## 8. 運用手順（T-11 完了後に確定）

```bash
# 1. RunPod コンソールでテンプレートから pod を起動（⚠️ Network Volume をアタッチ）
# 2. どちらかのPCから接続（⚠️ ユーザーは unsloth）
runpodctl ssh info <pod-id>
ssh unsloth@<pod-ip> -p <port>

# 3. 作業（環境変数は自動で設定済み、カレントは /workspace/repo）
df -h /workspace     # マウント確認
git pull
tmux new -s day7
python day7_grpo.py

# 4. Claude Code を使う場合
claude

# 5. 終了時は必ず pod を stop（volume の内容は残る）
```

---

## 9. 参考リンク

- [unsloth/unsloth — Docker Hub](https://hub.docker.com/r/unsloth/unsloth)
- [Install Unsloth via Docker — Unsloth Docs](https://unsloth.ai/docs/get-started/install/docker)
- [RunPod: Use SSH](https://docs.runpod.io/pods/configuration/use-ssh)
- [RunPod: Build a custom Pod template](https://docs.runpod.io/pods/templates/create-custom-template)
- [RunPod: Storage types](https://docs.runpod.io/pods/storage/types)
- [RunPod: Transfer files](https://docs.runpod.io/pods/storage/transfer-files)
- [Docker Hub usage and rate limits](https://docs.docker.com/docker-hub/usage/)
- [Claude Code — Advanced setup](https://code.claude.com/docs/en/setup)
- [Claude Code — Settings](https://code.claude.com/docs/en/settings)
