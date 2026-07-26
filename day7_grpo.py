"""Day7 演習: GRPO による短歌生成の強化学習（スクリプト版）

Matsuo_Lab_LLMbasic_Day7_演習.ipynb をそのままスクリプト化したもの。
ノートブックからの変更点は以下のみ:
  - インストールセル（セル2・3）は削除。依存は Docker イメージ側で解決済み
  - output_dir / 保存先を Network Volume (/workspace) に変更
  - 学習前後の生成プロンプトを揃えた（ノートブックはセル26が "秋の空"、
    セル32が "テーマ:秋の空" で不一致だった。比較のため同一にする）
  - 環境変数を環境から上書きできるようにした

実行:
    tmux new -s day7
    python day7_grpo.py 2>&1 | tee /workspace/outputs/train.log
"""

import os
import pathlib

# ---------------------------------------------------------------------------
# 重要: unsloth を import する前に設定する必要がある
# ---------------------------------------------------------------------------
os.environ.setdefault("UNSLOTH_VLLM_STANDBY", "1")

# SSH セッションは Docker の ENV を継承しないため、ここで明示的に補う
os.environ.setdefault("HF_HOME", "/workspace/.cache/huggingface")


def _ensure_mecabrc():
    """MeCab の設定ファイルを解決する。

    unsloth/unsloth イメージに入っているのは `mecab-python3` ではなく別配布の
    `mecab` パッケージで、`/usr/local/etc/mecabrc` を要求するがそれが存在しない。
    辞書は unidic-lite 側にあるので、そこを指す mecabrc を生成して MECABRC で渡す。
    （Docker イメージ化の際は build 時に root で /usr/local/etc/mecabrc を置けばよい）
    """
    if os.environ.get("MECABRC") and pathlib.Path(os.environ["MECABRC"]).exists():
        return
    if pathlib.Path("/usr/local/etc/mecabrc").exists():
        return
    import unidic_lite

    rc = pathlib.Path(os.environ.get("DAY7_OUTPUT_DIR", "/workspace/outputs")) / "mecabrc"
    rc.parent.mkdir(parents=True, exist_ok=True)
    rc.write_text(f"dicdir = {unidic_lite.DICDIR}\n", encoding="utf-8")
    os.environ["MECABRC"] = str(rc)


_ensure_mecabrc()

from unsloth import FastModel  # noqa: E402  (unsloth は torch より先に import する)
import re  # noqa: E402
import torch  # noqa: E402
import MeCab  # noqa: E402
from datasets import load_dataset  # noqa: E402
from transformers import TextStreamer  # noqa: E402
from trl import GRPOConfig, GRPOTrainer  # noqa: E402


OUTPUT_DIR = os.environ.get("DAY7_OUTPUT_DIR", "/workspace/outputs")
SAVE_DIR = os.path.join(OUTPUT_DIR, "gemma-3")

# モデルの最大の出力長
max_seq_length = 1024
# promptの最大長
max_prompt_length = 256


# ===========================================================================
# 1. モデルの読み込み
# ===========================================================================
print("=" * 70, flush=True)
print("[1/7] モデルの読み込み", flush=True)
print("=" * 70, flush=True)

model, tokenizer = FastModel.from_pretrained(
    model_name="unsloth/gemma-3-1b-it",
    max_seq_length=max_seq_length,
    load_in_4bit=False,
    load_in_8bit=False,
    full_finetuning=False,
)

# LoRAを学習するための準備（rank=8）
model = FastModel.get_peft_model(
    model,
    finetune_vision_layers=False,
    finetune_language_layers=True,
    finetune_attention_modules=True,
    finetune_mlp_modules=True,
    r=8,
    lora_alpha=8,
    lora_dropout=0,
    bias="none",
    random_state=3407,
)


# ===========================================================================
# 2. システムプロンプト
# ===========================================================================
reasoning_start = "<思考>"
reasoning_end = "</思考>"
solution_start = "<答え>"
solution_end = "</答え>"

system_prompt = f"""短歌を作るためのテーマが1つ与えられます。
{reasoning_start} と {reasoning_end} の間に、短歌を作るための思考過程や推敲の過程を記述してください。
その後、完成した短歌を、{solution_start} と {solution_end} の間に 5-7-5-7-7 の形式で一首だけ出力してください。
## 例:
{reasoning_start}
ここは思考過程
{reasoning_end}
{solution_start}
ひさかたの
光のどけき
春の日に
しづ心なく
花の散るらむ
{solution_end}"""


# ===========================================================================
# 3. データセット
#    WAON-Bench の class ラベルを短歌のテーマとして流用する
# ===========================================================================
print("=" * 70, flush=True)
print("[2/7] データセットの準備", flush=True)
print("=" * 70, flush=True)

dataset = load_dataset("llm-jp/WAON-Bench", split="train")

# クラスラベルの重複を削除
seen = set()
dataset = dataset.filter(lambda x: not (x["class"] in seen or seen.add(x["class"])))

dataset = dataset.map(
    lambda x: {
        "prompt": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": x["class"]},
        ],
    }
)
print(f"テーマ数: {len(dataset)}", flush=True)
print(f"例: {dataset[0]['class']}, {dataset[1]['class']}", flush=True)


# ===========================================================================
# 4. 報酬関数
# ===========================================================================

TANKA_PATTERN = [5, 7, 5, 7, 7]
SMALL_KANA = set("ゃゅょぁぃぅぇぉゎァィゥェォャュョヮ")
SPECIAL_MORA = set("っッんンー")

mecab = MeCab.Tagger()


def kata_to_hira(text):
    """カタカナをひらがなに変換"""
    return "".join(
        chr(ord(ch) - 0x60) if 0x30A1 <= ord(ch) <= 0x30F6 else ch for ch in text
    )


def text_to_hiragana(text):
    """漢字を含む日本語テキストをひらがな読みに変換"""
    node = mecab.parseToNode(text)
    result = []

    while node:
        features = node.feature.split(",")
        if len(features) > 9 and features[9] != "*":
            result.append(kata_to_hira(features[9]))
        else:
            result.append(node.surface)
        node = node.next

    return "".join(result)


def count_mora(hiragana):
    """ひらがな文字列のモーラ数をカウント"""
    mora_count = 0
    prev_is_normal = False

    for char in hiragana:
        if char in SPECIAL_MORA:
            mora_count += 1
            prev_is_normal = False
        elif char in SMALL_KANA and prev_is_normal:
            prev_is_normal = False
        elif "ぁ" <= char <= "ん":
            mora_count += 1
            prev_is_normal = True
        else:
            prev_is_normal = False

    return mora_count


def score_tanka(text):
    """短歌が5-7-5-7-7に従っているかをスコアリング

    - 完全一致: +1.0点
    - ±1モーラ: +0.5点
    - 行数が5でない: -1.0点
    """
    lines = [line.strip() for line in text.strip().splitlines() if line.strip()]

    score = 0.0
    if len(lines) != 5:
        score -= 1.0

    for i in range(min(5, len(lines))):
        hiragana = text_to_hiragana(lines[i])
        mora_count = count_mora(hiragana)
        difference = abs(mora_count - TANKA_PATTERN[i])

        if difference == 0:
            score += 1.0
        elif difference == 1:
            score += 0.5

    return score


# フォーマットの正規表現
match_format = re.compile(
    rf"^[\s]{{0,}}"
    rf"{reasoning_start}.+?{reasoning_end}.*?"
    rf"{solution_start}(.+?){solution_end}"
    rf"[\s]{{0,}}$",
    flags=re.MULTILINE | re.DOTALL,
)


def match_format_exactly(completions, **kwargs):
    """フォーマットに完全一致したら +3.0"""
    scores = []
    for completion in completions:
        score = 0
        response = completion[0]["content"]
        if match_format.search(response) is not None:
            score += 3.0
        scores.append(score)
    return scores


def match_format_approximately(completions, **kwargs):
    """各タグがちょうど1回だけ出現していれば各 +0.5、そうでなければ -0.5"""
    scores = []
    for completion in completions:
        score = 0
        response = completion[0]["content"]
        score += 0.5 if response.count(reasoning_start) == 1 else -0.5
        score += 0.5 if response.count(reasoning_end) == 1 else -0.5
        score += 0.5 if response.count(solution_start) == 1 else -0.5
        score += 0.5 if response.count(solution_end) == 1 else -0.5
        scores.append(score)
    return scores


def check_answer(prompts, completions, **kwargs):
    """答えの中身（短歌のモーラ数）に対する報酬"""
    responses = [completion[0]["content"] for completion in completions]

    extracted_responses = [
        guess.group(1) if (guess := match_format.search(r)) is not None else None
        for r in responses
    ]

    scores = []
    for guess in extracted_responses:
        if guess is None:
            scores.append(0)
            continue
        scores.append(score_tanka(guess))
    return scores


# --- 報酬関数の自己テスト（MeCab の辞書解決の確認を兼ねる）-------------------
print("=" * 70, flush=True)
print("[3/7] 報酬関数の自己テスト", flush=True)
print("=" * 70, flush=True)

_sample = """
ひさかたの
光のどけき
春の日に
しづ心なく
花の散るらむ
"""
_expected = 5.0
_actual = score_tanka(_sample)
print(f"score_tanka(百人一首の例) = {_actual} (期待値 {_expected})", flush=True)
assert _actual == _expected, (
    f"報酬関数が期待どおり動作していません: {_actual} != {_expected}。"
    " MeCab / unidic-lite の導入を確認してください。"
)
print("OK", flush=True)


# ===========================================================================
# 5. 学習前の生成
# ===========================================================================
THEME = "秋の空"


def generate(tag):
    print("=" * 70, flush=True)
    print(f"{tag}（テーマ: {THEME}）", flush=True)
    print("=" * 70, flush=True)
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": THEME},
    ]
    text = tokenizer.apply_chat_template(
        messages,
        add_generation_prompt=True,
        tokenize=False,
    )
    _ = model.generate(
        **tokenizer(text, return_tensors="pt").to("cuda"),
        max_new_tokens=512,
        temperature=1.0,
        top_p=0.95,
        top_k=64,
        streamer=TextStreamer(tokenizer, skip_prompt=True),
    )
    print("", flush=True)


generate("[4/7] 学習前の生成")


# ===========================================================================
# 6. GRPO 学習
# ===========================================================================
print("=" * 70, flush=True)
print("[5/7] GRPO 学習", flush=True)
print("=" * 70, flush=True)

os.makedirs(OUTPUT_DIR, exist_ok=True)

training_args = GRPOConfig(
    learning_rate=5e-6,                                     # 学習率
    adam_beta1=0.9,                                         # Adamのハイパラ
    adam_beta2=0.99,                                        # Adamのハイパラ
    weight_decay=0.1,                                       # 重み減衰（正則化）
    warmup_ratio=0.1,                                       # 学習率のウォームアップ率
    lr_scheduler_type="cosine",                             # スケジューラ
    optim="adamw_torch_fused",                              # 最適化手法
    logging_steps=1,                                        # ログ出力間隔
    per_device_train_batch_size=1,                          # デバイスごとのバッチサイズ
    gradient_accumulation_steps=1,                          # 勾配累積ステップ
    num_generations=4,                                      # 生成サンプル数
    max_prompt_length=max_prompt_length,                    # プロンプト長
    max_completion_length=max_seq_length - max_prompt_length,  # 生成長
    max_steps=int(os.environ.get("DAY7_MAX_STEPS", 50)),    # 最大ステップ数
    save_steps=50,                                          # 保存間隔
    max_grad_norm=0.1,                                      # 勾配クリッピング
    report_to="none",                                       # ログ送信先(wandbでも可能)
    output_dir=OUTPUT_DIR,                                  # 出力先フォルダ
)

trainer = GRPOTrainer(
    model=model,
    processing_class=tokenizer,
    reward_funcs=[
        match_format_exactly,        # フォーマットの完全一致をチェックする報酬関数
        match_format_approximately,  # フォーマットの部分一致をチェックする報酬関数
        check_answer,                # 短歌のルールに従ってるかをチェックする報酬関数
    ],
    args=training_args,
    train_dataset=dataset,
)
trainer.train()


# ===========================================================================
# 7. 学習後の生成と保存
# ===========================================================================
generate("[6/7] 学習後の生成")

print("=" * 70, flush=True)
print("[7/7] モデルの保存", flush=True)
print("=" * 70, flush=True)

model.save_pretrained(SAVE_DIR)
tokenizer.save_pretrained(SAVE_DIR)
print(f"保存先: {SAVE_DIR}", flush=True)

# Hugging Face に保存する場合:
#   model.push_to_hub("HF_ACCOUNT/gemma-3", token="...")
#   tokenizer.push_to_hub("HF_ACCOUNT/gemma-3", token="...")
