# 世界モデル 第7回 学習メモ：MuJoCo の中身

## 1. 3層構造：mjcf_model → model → data

```
u.mjcf_model ──コンパイル──▶ u.model ──▶ u.data ──mj_step──▶ …
   設計図                    機械（不変）   状態（時間で変わる）
```

| 属性 | 中身 | 出どころ |
|---|---|---|
| `u.mjcf_model` | MJCF（XML）の木。編集できる | dm_control の `mjcf` |
| `u.model`（`m`） | MjModel。形・質量・摩擦・関節・重力・時間刻み | MuJoCo |
| `u.data`（`d`） | MjData。時刻・`qpos`・`qvel`・`ctrl`・接触・力 | MuJoCo |

- `MjSpec`（セクション 3.3）は MuJoCo 本体版の「編集できる設計図」。`spec.compile()` で MjModel になる。

### 書き換え方の判断

```
時間で変わるもの（位置・速度・指令・接触）  → d.〇〇
変わらない性質（形・質量・摩擦・重力）      → m.〇〇（その場で書き換えてよい）
要素を増やす・減らす／コンパイル時に決まる  → 設計図（mjcf_model / MjSpec）を直してコンパイル
```

### m（MjModel）の主な項目：変わらない情報

配列名は「要素の種類_属性」。`m.geom_friction[i]` ＝ `m.geom(i).friction`（名前でも番号でも引ける）。

| グループ | 主な項目 | 形 | 中身 |
|---|---|---|---|
| **数** | `nq`，`nv`，`nu` | int | 位置の個数 21，自由度 20，アクチュエータ 7 |
| | `nbody`，`njnt`，`ngeom`，`nsite`，`ncam`，`nlight`，`nsensor`，`neq` | int | 各要素の数 |
| **全体設定** | `opt.timestep` | float | 物理の時間刻み 0.002 s |
| | `opt.gravity` | `(3,)` | 重力 [0, 0, −9.81] |
| | `opt.integrator` | int | 積分の方法（Euler，implicitfast など） |
| | `opt.iterations`，`opt.tolerance` | int，float | 拘束ソルバの反復回数・許容誤差 |
| | `opt.wind`，`opt.density`，`opt.viscosity` | | 風・空気の密度・粘性 |
| | `vis`，`stat` | | 描画の設定，シーンの統計 |
| **body（剛体）** | `body_parentid` | `(nbody,)` | 親の body |
| | `body_pos`，`body_quat` | `(nbody,3)`，`(nbody,4)` | 親から見た位置・向き |
| | `body_mass`，`body_inertia` | `(nbody,)`，`(nbody,3)` | 質量 [kg]，慣性モーメント |
| | `body_gravcomp` | `(nbody,)` | 重力補償（コンパイル時に効くかが決まる） |
| **jnt（関節）** | `jnt_type` | `(njnt,)` | 回転（hinge），自由（free）など |
| | `jnt_bodyid` | `(njnt,)` | どの body の関節か |
| | `jnt_qposadr`，`jnt_dofadr` | `(njnt,)` | qpos / qvel の中の開始位置 |
| | `jnt_range`，`jnt_axis` | `(njnt,2)`，`(njnt,3)` | 可動範囲，回転軸 |
| **dof（自由度）** | `dof_damping`，`dof_armature`，`dof_frictionloss` | `(nv,)` | 関節の粘性・慣性の上乗せ・摩擦損失 |
| **geom（形状）** | `geom_type`，`geom_size` | `(ngeom,)`，`(ngeom,3)` | 形（box，capsule，mesh…）と大きさ（box は半分） |
| | `geom_bodyid`，`geom_pos`，`geom_quat` | | どの body に付くか，位置・向き |
| | `geom_friction` | `(ngeom,3)` | [すべり, ねじり, 転がり] |
| | `geom_solref`，`geom_solimp` | `(ngeom,2)`，`(ngeom,5)` | 接触の柔らかさ |
| | `geom_contype`，`geom_conaffinity` | `(ngeom,)` | ぶつかるかどうか（ビット） |
| | `geom_group`，`geom_rgba` | `(ngeom,)`，`(ngeom,4)` | 描画グループ，色 |
| **site（目印）** | `site_bodyid`，`site_pos` | | 手先（pinch）などの印 |
| **actuator** | `actuator_trnid` | `(nu,2)` | どの関節を動かすか |
| | `actuator_gainprm`，`actuator_biasprm` | `(nu,10)` | 力の式の係数（kp，−kp，−kd） |
| | `actuator_ctrlrange`，`actuator_forcerange` | `(nu,2)` | ctrl の範囲，力の上限 |
| **cam（カメラ）** | `cam_pos`，`cam_quat`，`cam_fovy`，`cam_bodyid` | | 位置・向き・画角 [度]・取り付け先 |
| **light（光源）** | `light_pos`，`light_dir` | | 位置・向き |
| **eq（等式拘束）** | `eq_type`，`eq_obj1id`，`eq_obj2id` | | グリッパのリンクの輪など |
| **sensor** | `sensor_type`，`sensor_dim`，`sensor_adr` | | センサの種類と `d.sensordata` の位置 |
| **その他** | `qpos0` | `(nq,)` | 基準の姿勢 |
| | `key_qpos`，`key_ctrl` | | 保存した姿勢（キーフレーム） |

### d（MjData）の主な項目：時間で変わる情報

| グループ | 主な項目 | 形 | 中身 |
|---|---|---|---|
| **時刻** | `time` | float | シミュレーションの時刻 [s] |
| **状態（入力にもなる）** | `qpos` | `(nq,)` = `(21,)` | 関節の位置 |
| | `qvel` | `(nv,)` = `(20,)` | 関節の速度 |
| | `ctrl` | `(nu,)` = `(7,)` | アクチュエータへの指令（アームは目標角度） |
| | `qfrc_applied`，`xfrc_applied` | `(nv,)`，`(nbody,6)` | 外から直接かける力（普段は 0） |
| **加速度・力（mj_step で計算）** | `qacc` | `(nv,)` | 関節の加速度 |
| | `qfrc_bias` | `(nv,)` | 重力・コリオリ力など |
| | `qfrc_actuator`，`actuator_force` | `(nv,)`，`(nu,)` | アクチュエータの力 |
| | `qfrc_passive` | `(nv,)` | 粘性・ばねなど受動的な力 |
| | `qfrc_constraint` | `(nv,)` | 接触・拘束の力 |
| | `qacc_warmstart` | `(nv,)` | 拘束ソルバの初期値（reset_env で 0 にする） |
| **位置・向き（世界座標）** | `xpos`，`xquat`，`xmat` | `(nbody,3)`，`(nbody,4)`，`(nbody,9)` | body の位置・向き |
| | `xipos` | `(nbody,3)` | body の重心の位置 |
| | `geom_xpos`，`geom_xmat` | `(ngeom,3)`，`(ngeom,9)` | geom の位置・向き |
| | `site_xpos`，`site_xmat` | `(nsite,3)`，`(nsite,9)` | site（手先など）の位置・向き |
| | `cam_xpos`，`cam_xmat` | `(ncam,3)`，`(ncam,9)` | カメラの位置・向き |
| | `cvel` | `(nbody,6)` | body の速度（回転 3＋並進 3） |
| **接触** | `ncon` | int | いまの接触の数 |
| | `contact` | ncon 件 | 1件：`geom1`，`geom2`，`pos`，`dist`，`frame`，`friction` |
| | `nefc`，`efc_force` | int，`(nefc,)` | 拘束の数と拘束力 |
| **アクチュエータ** | `actuator_length`，`actuator_velocity` | `(nu,)` | 駆動している関節の角度・速度 |
| **センサ** | `sensordata` | | センサの値 |

- 名前アクセス：`d.joint(名前).qpos`，`d.body(名前).xpos`，`d.actuator(名前).ctrl`，`d.site(名前).xpos` など。
- 全項目はセクション 9 の `field_table(m)`，`field_table(d)` で一覧できる。



- 例：重力補償 `gravcomp` はコンパイル時に `m.ngravcomp` が決まるので，`m.body_gravcomp` を書き換えるだけでは効かない → `u.mjcf_model` を直し `u.mark_dirty()` → 次の reset で再コンパイル（5.2）。

---

## 2. `env.unwrapped`（`u`）

- `gym.make` の戻り値はラッパー `OrderEnforcing` に包まれている。`env.unwrapped` で環境本体を取り出す。
- gymnasium 1.0 以降，ラッパーは中の属性を取り次がないので `env.model` は `AttributeError`。

| `env` でできる | `u` でしかできない |
|---|---|
| `reset`，`step`，`observation_space`，`action_space` | `u.model`，`u.data`，`u.render(camera=...)`，`u.mjcf_model`，`u.mark_dirty()`，`u.control_timestep()`，`u._arm_joint_ids` など |

- `env` ＝エージェントの立場，`u` ＝実験者の立場。`u` で書き換えたら後始末（重力を戻す等）は自分でやる。
- 見分け方：`m.`・`d.`・`mujoco.` は MuJoCo，`u.` は ogbench / stable-worldmodel，`reset_env` などはノートブック定義。

### fast_reset（`modify_mjcf_model` の差し替え）

```python
env.unwrapped.modify_mjcf_model = lambda mjcf_model: mjcf_model
```

- `modify_mjcf_model` は reset 時に MJCF を書き換えるフック。stable-worldmodel はここで色・大きさを変えるので，毎回コンパイル → MjModel/MjData 作り直しで遅い。
- 恒等関数で上書き（インスタンス属性がクラスのメソッドより優先）→ 書き換えなし → 作り直さない → reset が速い。
- MuJoCo を「取り込む」仕組みではない。

---

## 3. 状態：qpos・qvel と次元

| 数 | 値 | 意味 |
|---|---|---|
| `m.nq` | 21 | 位置を書くのに必要な数の個数（`qpos` の長さ） |
| `m.nv` | 20 | 自由度（`qvel` の長さ） |
| `m.nu` | 7 | アクチュエータの数（`ctrl` の長さ） |

| 部品 | 関節 | nv | nq |
|---|---|---|---|
| UR5e アーム | 回転 × 6 | 6 | 6 |
| Robotiq 2F-85 グリッパ | 回転 × 8 | 8 | 8 |
| キューブ | 自由関節 × 1 | 6（並進3＋角速度3） | 7（位置3＋クォータニオン4） |

- グリッパの8関節：左右の指それぞれ driver / coupler / spring_link / follower の4節リンク。モーターは1個で，残りは等式拘束で連動（**劣駆動**）。物に当たると指が巻きつく（アダプティブグリッパ）。
- nq と nv がずれるので，`qpos[i]` と `qvel[i]` は同じ関節とは限らない → `m.jnt_qposadr[j]`，`m.jnt_dofadr[j]` で引く。

### クォータニオンと角速度

- **クォータニオン**（向き）：軸 $\mathbf n$ まわりに角度 $\theta$ 回した状態
  $q = (\cos\tfrac{\theta}{2},\ \sin\tfrac{\theta}{2}\,\mathbf n)$。MuJoCo の順は **(w, x, y, z)**。長さは常に1，$q$ と $-q$ は同じ向き。オイラー角のジンバルロックがない。
  - 回転なし (1,0,0,0)，z 軸 90° (0.707,0,0,0.707)
- **角速度** $\boldsymbol\omega$：向き＝回転軸，長さ＝速さ [rad/s]。自由関節では並進速度はワールド座標，**角速度はボディ座標**。

### set_cube_pose

```python
j = m.joint(CUBE_JOINT)
d.qpos[j.qposadr[0]:j.qposadr[0] + 3] = xyz                       # 位置
d.qpos[j.qposadr[0] + 3:j.qposadr[0] + 7] = SO3.from_z_radians(yaw).wxyz  # 向き
d.qvel[j.dofadr[0]:j.dofadr[0] + 6] = 0                           # 静止
mujoco.mj_forward(m, d)                                           # 時間を進めず再計算
```

- `qposadr` は長さ1の配列なので `[0]`。
- `mj_forward` を呼ばないと `d.xpos` や接触が古いまま。

---

## 4. 物理ステップ

- **物理ステップ ＝ `mujoco.mj_step(m, d)` 1回 ＝ 0.002 秒（`m.opt.timestep`）進める**。連続時間を細かいコマ送りで計算する。
- 行動のステップ `env.step` は物理ステップ 25 回（0.05 秒）。世界モデルの1ステップもこれ。

### mj_step 1回の中身

$$M(q)\ddot q + c(q,\dot q) = \tau_{\text{actuator}} + \tau_{\text{passive}} + J^\top f_{\text{constraint}}$$

| 順 | 処理 | 結果 |
|---|---|---|
| ① | 順運動学（`qpos` → 各パーツの位置・向き） | `d.xpos`，`d.xquat` |
| ② | 衝突検出 | `d.ncon`，`d.contact` |
| ③ | 慣性行列・重力など | `d.qfrc_bias` |
| ④ | アクチュエータ（`ctrl` → 力） | `d.qfrc_actuator` |
| ⑤ | 拘束ソルバ（めり込まない・摩擦・関節範囲） | `d.efc_force` |
| ⑥ | 積分（速度・位置・時刻を更新） | `d.qvel`，`d.qpos`，`d.time` |

- `mj_forward` は①〜⑤だけ（時間は進めない）。
- `reset_env` の `d.qacc_warmstart[:] = 0` は⑤の反復の初期値をそろえて再現性を確保するため。
- **計算と描画は別**：`mj_step` は数値を書き換えるだけ。`render` を呼んだときだけ画像になる。

### 自由落下（1.4）

```
v ← v − g·0.002,  z ← z + v·0.002   を毎ステップ繰り返す
```

- 地球：0.30 m から約 0.24 秒（約120ステップ）で着地。月（g=1.62）：約 0.59 秒。
- `drop_frames`：0.8 秒 = 400 物理ステップ，5ステップごとに描画（0.01 秒ごと，80枚）→ 20 fps 再生で5倍スロー。
- `m.opt.gravity` は (x, y, z) の3次元。`[2]` が z。`g_acc = -m.opt.gravity[2]` で大きさ 9.81 を得る。
- 書き換えたら最後に `[0, 0, -9.81]` に戻す。

### ドミノ（3.3）

- 書いたのは形・質量・置き方だけ。「倒れたら隣を倒す」ルールはない → 重力＋接触＋摩擦から連鎖が出てくる。
- 厚さ1 cm・高さ8 cm → 倒れ始める角度 $\arctan(0.5/4) \approx 7.1°$。15° で置くので倒れる。間隔5 cm < 高さ8 cm なので隣に届く。
- `xmat[8]` ＝ 回転行列の右下 ＝ cos(傾き)。

---

## 5. 行動・アクチュエータ・IK

### ctrl の意味

- この環境のアームのアクチュエータは**位置サーボ**。`ctrl` は**関節の目標角度（絶対値，rad）**。差分でも1ステップの移動量でもない。書き換えるまで残る。
- 毎物理ステップの力：

$$\tau = k_p(\texttt{ctrl} - q) - k_d\dot q$$

- MuJoCo の式：`gainprm[0]·ctrl + biasprm[1]·qpos + biasprm[2]·qvel`（`gainprm[0]=kp`，`biasprm[1]=-kp`，`biasprm[2]=-kd`）
- ズレが大きいほど力が大きく速く動く（-30° は -5° の約6倍の力）。時定数 $k_d/k_p \approx 400/4500 \approx 0.09$ 秒。
- なめらかさは軌道計画ではなく PD＋慣性＋細かい時間刻みの結果。`kd` が小さいと振動，`kp` が小さいと届かない。
- 力の上限 `m.actuator_forcerange` で頭打ちになることもある。

| アクチュエータの種類 | ctrl の意味 |
|---|---|
| `motor` | トルクそのもの |
| `position` | 目標の角度（← この環境のアーム） |
| `velocity` | 目標の角速度 |

### 「いまの姿勢を保て」

```python
u.data.ctrl[u._arm_actuator_ids] = u.data.qpos[u._arm_joint_ids]
u.data.ctrl[u._gripper_actuator_ids] = 0.0   # グリッパは開く
```

- reset 内のランダム行動で残った目標を消し，ctrl = いまの角度にしてその場で踏ん張らせる。
- qpos と ctrl は並びが違うので，それぞれ専用の番号配列で選ぶ。

### env.step(action) の中身（ogbench の操作系環境の `set_control` と `step`）

1. 行動（5次元：dx, dy, dz, dyaw, gripper，各 −1〜1）に **[0.05, 0.05, 0.05, 0.3, 1.0]** を掛けて，いまの手先からの**相対の目標**にする
2. 目標を作業領域の中に切る（手先は常に真下向き）
3. 逆運動学（IK）で関節角を求める（反復最大20回）
4. 関節角を `d.ctrl` に書く
5. 物理を25ステップ（0.05 秒）進める

- 環境のクラスで固定された仕様。変えると OGBench-Cube の標準条件ではなくなる。
- 確認：`inspect.getsource(type(u).set_control)`

### 5 cm は「目標をずらす量」で，実際の移動ではない

- `action=[1,0,0,0,0]` を出し続けると，毎回「いまの手先の5 cm 先」に目標を置き直す（目標が逃げていく）。
- サーボの時定数（0.09 秒）> 行動1回（0.05 秒）なので追いつかず，実際は **env.step 1回で約 2.4 cm**（物理ステップ1回あたり平均約1 mm）。
- 最後に減速するのは，作業領域の端（x ≈ 0.60 と推定）で目標が切られ，目標との差が縮むため。関節の限界ではない（UR5e のリーチは約 85 cm）。

### set_arm_pose（IK で瞬間移動）

- 手先の位置＋向き（真下＋yaw）から `u._ik.solve(...)` で関節角6個を求める。ホーム姿勢を初期値に反復して自然な解を選ぶ。
- `qpos` に直接書く（瞬間移動）＋ `ctrl` も同じ値＋ `qvel=0` ＋ `mj_forward`。

| | 入力 | 出力 |
|---|---|---|
| 順運動学（FK） | 関節角 | 手先の位置・向き（1通り） |
| 逆運動学（IK） | 手先の位置・向き | 関節角（複数解・解なしあり） |

### アームのゲインを変える（5.1）

```python
m.actuator_gainprm[arm_act, 0] *= kp_scale   #  kp
m.actuator_biasprm[arm_act, 1] *= kp_scale   # -kp（両方そろえないと ctrl=q で止まらない）
m.actuator_biasprm[arm_act, 2] *= kd_scale   # -kd
```

- `actuator_gainprm` は形 `(7, 10)` の表。`[arm_act, 0]` でアーム6行の0列目を選ぶ。`*=` は掛けて上書き。
- `make_env()` で毎回作り直すのは `*=` が積み重ならないようにするため。

---

## 6. スクリプト方策

### move_action（飽和つき比例制御）

```python
a[:3] = np.clip((target - ee_pos(env)) / 0.05, -1, 1)
a[3]  = np.clip((yaw_target - yaw) / 0.3, -1, 1)
a[4]  = grip   # +1 閉じる，-1 開く
```

1. 目標までの差（各軸のベクトル，m）
2. 0.05 で割って行動の単位に換算（env.step の ×0.05 の逆算）
3. −1〜1 に切る → 遠いと全速，近いと比例して減速

### grasp_and_lift（手順書）

| 段階 | 目標 | グリッパ | 回数 |
|---|---|---|---|
| above | 真上 15 cm | 開く | 15 |
| descend | 高さ 2 cm | 開く | 25 |
| close | 高さ 2 cm | 閉じる | 15 |
| lift | 高さ 20 cm | 閉じる | 30 |
| hold | 高さ 20 cm | 閉じる | hold_steps |

- 回数は「その段階に使う時間の枠」。descend は10回前後でほぼ下りきり，残りは余裕（位置判定ではなく回数で次へ進むため）。
- 最後にキューブが 10 cm より上なら `held=True`。摩擦を変えて成否を比べる実験装置。

---

## 7. 接触と摩擦

### geom の group

| group | 中身 | 既定で描画 |
|---|---|---|
| 1 | 床・キューブ・ゴールの印 | される |
| 2 | ロボットの**見た目**（細かいメッシュ，衝突しない） | される |
| 3 | ロボットの**衝突形状**（カプセル・円柱・パッド），見えない壁 | されない |

- **group ＝ 描くかどうか，`contype`/`conaffinity` ＝ ぶつかるかどうか**。2つの geom は一方の contype と他方の conaffinity に共通ビットがあるときだけ衝突。
- 見た目は細かく，計算は単純な形で（ゲームの当たり判定と同じ）。
- `MjvOption().geomgroup` で描画グループを切り替え。

### 接触リスト `d.contact`

- シーン全体のすべての接触（キューブ⇔床，キューブ⇔指パッド，キューブ⇔壁…）。
- 除外される組：contype/conaffinity 不一致，親子 body，どちらも固定の物，`<exclude>`。
- 1件 ＝ `geom1` と `geom2` が触れている記録。どちらが geom1 かに意味はないが，**法線は geom1 → geom2**。
- 箱と床のように面どうしだと，同じ組で複数行（4隅など）。力は合計で見る。

### contact_table

- `mj_contactForce(m, d, i, f6)` → 接触座標系で `[法線力, 接線力1, 接線力2, トルク×3]`。
- `dist` がマイナス ＝ わずかなめり込み（接触は少し柔らかい，`solref`）。
- 床に置いたキューブ（質量 ≈ 0.079 kg）：法線力の合計 ≈ 0.78 N，接線力 ≈ 0。
- つかむ ＝ 指パッドの法線力 → 摩擦力が重力を支える。`f_tangent ≤ friction × f_normal` の間はすべらない。MuJoCo に「つかむ」機能はない。

---

## 8. カメラと描画

- 固定カメラは MJCF の `<camera>`（`front`，`front_pixels`，`side_pixels`）。自由カメラは `mujoco.MjvCamera`（lookat・distance・azimuth・elevation）。
- 描画は MuJoCo のレンダラ（OpenGL，`MUJOCO_GL=egl` で画面なしの GPU）。深度・セグメンテーションも作れる。
- ラスタライズなので速いが写実的ではない（見た目の sim2real ギャップ）。
- 世界モデルの入力画像は：物理 → 状態 → カメラ → 描画，すべて MuJoCo の中で作られている。

---

## 9. よく使う項目とデータ形式

### MjData（d）

| 項目 | 型・形 | 中身 |
|---|---|---|
| `d.qpos` | float64 `(21,)` | 関節の位置 |
| `d.qvel` | float64 `(20,)` | 関節の速度 |
| `d.ctrl` | float64 `(7,)` | アクチュエータへの指令 |
| `d.joint(名前).qpos` | 回転 `(1,)`，自由 `(7,)` | 該当部分のビュー |
| `d.body(名前).xpos` | float64 `(3,)` | 世界座標の位置 [m] |
| `d.body(名前).xmat` | float64 `(9,)` | 回転行列を平たく。`.reshape(3,3)` |
| `d.body(名前).xquat` | float64 `(4,)` | (w, x, y, z) |
| `d.ncon` | int | 接触の数 |
| `d.contact[i]` | 接触オブジェクト | `.geom1`，`.geom2`，`.pos (3,)`，`.dist`，`.frame (9,)`，`.friction (5,)` |
| `d.time` | float | 時刻 [s] |

### MjModel（m）

| 項目 | 型・形 | 中身 |
|---|---|---|
| `m.opt.gravity` | float64 `(3,)` | 重力 [m/s²] |
| `m.opt.timestep` | float | 0.002 s |
| `m.geom(名前).friction` | float64 `(3,)` | [すべり, ねじり, 転がり] |
| `m.geom(名前).solref` | float64 `(2,)` | [時定数, 減衰比] |
| `m.geom(名前).rgba` | **float32** `(4,)` | 色 |
| `m.geom(名前).size` | float64 `(3,)` | box は各辺の半分 |
| `m.geom_group` | int32 `(ngeom,)` | 描画グループ |
| `m.body(名前).mass` | float64 `(1,)` | 質量（`[0]` で数値） |
| `m.joint(名前).qposadr` / `.dofadr` | int32 `(1,)` | qpos / qvel の開始位置 |
| `m.actuator_gainprm` / `biasprm` | float64 `(7, 10)` | ゲイン |
| `m.camera(名前).pos` / `.fovy` | `(3,)` / `(1,)` | 位置 / 画角 [度] |

### 名前アクセス

- `m.body / joint(jnt) / geom / site / actuator / camera(cam) / light / sensor / tendon / equality(eq) / mesh / material / texture / key`
- `d.joint / body / geom / site / actuator / sensor / camera / light / tendon`
- 名前でも番号でも引ける。`print(m.geom(0))` で全属性表示。
- `m.geom_xxx[i]` ＝ `m.geom(i).xxx`。名前アクセスは**ビュー**なので書き換えるとモデル本体が変わる。
- `m.opt`（シミュレーション設定），`m.vis`（描画設定），`m.stat`（統計）は全体で1つの属性。

### 全項目を一覧する

```python
def field_table(obj):
    rows = []
    for name in dir(obj):
        if name.startswith('_'):
            continue
        try:
            v = getattr(obj, name)
        except Exception:
            continue
        if callable(v):
            continue
        group = name.split('_')[0] if '_' in name else '(全体)'
        shape = getattr(v, 'shape', None)
        rows.append({'グループ': group, '名前': name,
                     '形': str(shape) if shape is not None else type(v).__name__})
    return pd.DataFrame(rows)

tm = field_table(m)
display(tm.groupby('グループ').size().sort_values(ascending=False))
display(tm[tm['グループ'] == 'geom'])
display(field_table(m.opt))
```

- MjModel の項目：https://mujoco.readthedocs.io/en/stable/APIreference/APItypes.html#mjmodel
- MJCF の属性：https://mujoco.readthedocs.io/en/stable/XMLreference.html

---

## 10. 要確認（記憶・推定にもとづく点）

- [ ] 作業領域の x 上限が 0.60 か：`print(pos[-1])`，`[a for a in dir(u) if 'workspace' in a.lower() or 'bound' in a.lower()]`
- [ ] `set_control` の実装：`inspect.getsource(type(u).set_control)`
- [ ] グリッパの関節名と ctrl の範囲：`m.joint(j).name`，`m.actuator_ctrlrange`
- [ ] キューブの qposadr が 14 か：`m.joint(CUBE_JOINT).qposadr`
