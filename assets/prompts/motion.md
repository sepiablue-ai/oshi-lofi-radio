# 動画の小さな動き（カットごと）

画像プロンプトには入らず、動画プロンプトだけに入ります。
ループ動画なので、ゆっくり小さく、元に戻る動きだけを書きます。

## hair_sway
- label: 髪がそよぐ
- weight: 3
- video: loose strands of her hair swaying very gently in the quiet room air

## curtain_sway
- label: カーテンが揺れる
- weight: 2
- video: the sheer curtain swaying very slightly in a soft breeze

## lamp_glow
- label: ランプがやさしく灯る
- weight: 1.5
- requires: item:warm_desk_lamp
- video: the lamp glowing softly and steadily with warm light

## candle_flame
- label: キャンドルの炎がゆれる
- weight: 1.5
- requires: item:candle
- video: the small candle flame flickering very gently

## plant_leaves
- label: 葉っぱがそよぐ
- weight: 1.5
- video: leaves of the nearby plants swaying very slightly in a soft breeze

## tea_steam
- label: お茶の湯気
- weight: 1.2
- requires: item:glass_teapot
- video: thin steam rising slowly from the teacup

## steam_rising
- label: マグの湯気
- weight: 1.5
- requires: item:ceramic_mug
- video: thin steam rising slowly from the ceramic mug

## record_spin
- label: レコードが回る
- weight: 1
- requires: item:vinyl_player
- video: the vinyl record turning slowly on the small turntable
