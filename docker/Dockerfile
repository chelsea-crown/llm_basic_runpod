# Day7 演習（GRPO による短歌生成の強化学習）用イメージ
#
#   ベース  : unsloth/unsloth
#             torch / vLLM / unsloth の検証済みの組み合わせに加え、
#             ENTRYPOINT が sshd 起動と PUBLIC_KEY の展開まで済ませてくれる。
#   足すもの: unidic-lite / mecabrc / git / Claude Code / SSH ログインシェル用の環境変数
#
# ⚠️ /workspace には一切書き込まない。
#    RunPod が起動時に Network Volume を /workspace にマウントするため、
#    ビルド時に書いたものは実行時に隠れて到達不能になる（shadowing）。
#    /workspace の中身を作る作業はすべて実行時に行う。
#
# ビルド:
#   docker buildx build --platform linux/amd64 --push -t kanedayutaro/day7-grpo:v1 .

FROM unsloth/unsloth@sha256:f21629b9ae4ed11231768edfaed0f40d41d85d6ea9a71e8096a3d96ea0311772

# ===========================================================================
# root での作業
#   実行時の sudo はパスワードを要求するため使えない。root 権限が要る変更は
#   すべてここで済ませる。
# ===========================================================================
USER root

# git: /workspace/repo の clone / pull に使う。イメージ同梱か未検証なので明示的に入れる
RUN apt-get update && apt-get install -y --no-install-recommends \
        curl ca-certificates git ripgrep \
    && rm -rf /var/lib/apt/lists/*

# --- MeCab -----------------------------------------------------------------
#   イメージに入っているのは Day7 が想定する mecab-python3 ではなく別配布の
#   mecab 0.996.13。こちらは /usr/local/etc/mecabrc を要求するが存在しない。
#   辞書の実体は unidic-lite 側にあるので、そこを指す設定を置く。
RUN mkdir -p /usr/local/etc \
    && printf 'dicdir = /opt/venv/lib/python3.12/site-packages/unidic_lite/dicdir\n' \
       > /usr/local/etc/mecabrc

# --- ⚠️ SSH ログインシェル用の環境変数 --------------------------------------
#   Dockerfile の ENV は docker run のプロセスにしか効かず、SSH でログインした
#   シェルには継承されない。これが無いと SSH で入ったとき python も uv も
#   見つからない（探索時に実際に発生した）。
#
#   ⚠️ ベースイメージが ENV で設定している値も、ここで再掲する必要がある。
#      「イメージが設定済みだから不要」は誤り。ENV は SSH セッションに届かない。
#      特に HF_HOME が空だと ~/.cache/huggingface（= Container Disk）が使われ、
#      Network Volume 上のモデルキャッシュが効かず毎回再ダウンロードになる。
RUN printf '%s\n' \
      'export VIRTUAL_ENV=/opt/venv' \
      'export PATH=/opt/venv/bin:$HOME/.local/bin:$PATH' \
      'export HF_HOME=/workspace/.cache/huggingface' \
      'export HF_HUB_ENABLE_HF_TRANSFER=1' \
      'export UNSLOTH_VLLM_STANDBY=1' \
      'export UV_CACHE_DIR=/workspace/uv_cache' \
      'export UV_LINK_MODE=copy' \
      'export GIT_CONFIG_GLOBAL=/workspace/.gitconfig' \
      'mkdir -p /workspace/uv_cache /workspace/outputs /workspace/.claude 2>/dev/null || true' \
      'cd /workspace/repo 2>/dev/null || true' \
      > /etc/profile.d/10-day7.sh \
    && chmod 0644 /etc/profile.d/10-day7.sh

#   profile.d はログインシェルしか読まない。VS Code のターミナルや
#   bash -i のような非ログインの対話シェルからも効くようにしておく。
RUN grep -q '10-day7' /etc/bash.bashrc \
    || echo '[ -r /etc/profile.d/10-day7.sh ] && . /etc/profile.d/10-day7.sh' \
       >> /etc/bash.bashrc

# --- ⚠️ ホームディレクトリの所有権 ------------------------------------------
#   ベースイメージの /home/unsloth 配下は unsloth ユーザーが書き込めない状態に
#   なっており、そのままだと Claude Code のインストーラが失敗する:
#     EACCES: permission denied, mkdir '/home/unsloth/.local/state'
#   PATH には /home/unsloth/.local/bin が入っているのに書けない、という
#   ちぐはぐな状態なので、ここで直しておく。
RUN mkdir -p /home/unsloth/.local/bin \
             /home/unsloth/.local/state \
             /home/unsloth/.local/share \
             /home/unsloth/.cache \
    && chown -R unsloth:unsloth /home/unsloth

# ===========================================================================
# unsloth ユーザーでの作業
#   イメージの USER は unsloth（uid 1001）。SSH も unsloth@ で入る。
# ===========================================================================
USER unsloth
ENV HOME=/home/unsloth
ENV VIRTUAL_ENV=/opt/venv

# --- Python 追加パッケージ -------------------------------------------------
#   ⚠️ --system を付けてはいけない。ベースの torch 一式は /opt/venv にあり、
#      --system を付けると /usr/bin/python3 側に入って torch が見えなくなる。
RUN uv pip install --no-cache unidic-lite

# --- Claude Code -----------------------------------------------------------
#   バージョンを固定する。指定なしだと latest になり「同じ環境」の原則から外れる。
#   利用には Pro / Max / Team / Enterprise いずれかのアカウントが必要。
RUN curl -fsSL https://claude.ai/install.sh | bash -s 2.1.220

# ===========================================================================
# 仕上げ（root に戻る）
# ===========================================================================
USER root

# --- Claude Code の設定/認証を Network Volume へ逃がす ----------------------
#   symlink は「別のパスを指す文字列」にすぎないので、ターゲットが存在しない
#   ビルド時点でも張れる。実行時に /workspace がマウントされれば解決する。
#
#   これにより Pod を作り直しても再ログインが不要になる。
#   ⚠️ Claude Code のインストール後に張ること。先に張るとインストーラが
#      ~/.claude を作れずに失敗する（壊れた symlink への mkdir は EEXIST）。
#
#   .claude はディレクトリなので実体側を実行時に mkdir する必要があり、
#   その処理は上の 10-day7.sh に入れてある。
#   .claude.json はファイルなので、書き込み時に実体が自動生成される。
RUN rm -rf /home/unsloth/.claude /home/unsloth/.claude.json \
    && ln -sfn /workspace/.claude      /home/unsloth/.claude \
    && ln -sfn /workspace/.claude.json /home/unsloth/.claude.json \
    && chown -h unsloth:unsloth /home/unsloth/.claude /home/unsloth/.claude.json

USER unsloth

# ENTRYPOINT はベースイメージのものをそのまま使う。
# （sshd の起動と PUBLIC_KEY の authorized_keys への展開を行う）
