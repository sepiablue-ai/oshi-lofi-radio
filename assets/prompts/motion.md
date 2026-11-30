# 動画の小さな動き（カットごと）

画像プロンプトには入らず、動画プロンプトだけに入ります。
ループ動画なので、ゆっくり小さく、元に戻る動きだけを書きます。

宙を漂う物・降る物（光の粒、葉っぱ、花びら、雪、雨粒、流れる雲、またたく星）は書きません。
画面にない葉っぱが部屋中を舞ったり、空に黒いもやが出たりと崩れやすいためです（2026-11-30）。
季節と天気は基準絵（窓の外の景色）だけで表し、動画では動かしません。

## hair_sway
- label: 髪がそよぐ
- label_en: Hair swaying
- weight: 3
- video: loose strands of her hair swaying very gently in the quiet room air

## curtain_sway
- label: カーテンが揺れる
- label_en: Curtains swaying
- weight: 2
- video: the sheer curtain swaying very slightly

## lamp_glow
- label: ランプがやさしく灯る
- label_en: Soft lamplight
- weight: 1.5
- requires: item:warm_desk_lamp
- video: the lamp glowing softly and steadily with warm light

## candle_flame
- label: キャンドルの炎がゆれる
- label_en: Flickering candle
- weight: 1.5
- requires: item:candle
- video: the small candle flame flickering very gently

## tea_steam
- label: お茶の湯気
- label_en: Steam from tea
- weight: 1.2
- requires: item:glass_teapot
- video: thin steam rising slowly from the teacup

## steam_rising
- label: マグの湯気
- label_en: Steam rising from a mug
- weight: 1.5
- requires: item:ceramic_mug
- video: thin steam rising slowly from the ceramic mug

## record_spin
- label: レコードが回る
- label_en: Spinning record
- weight: 1
- requires: item:vinyl_player
- video: the vinyl record turning slowly on the small turntable
