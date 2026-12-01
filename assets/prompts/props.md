# 小物（カットごと）

シーンごとに、この中から 1〜2 個をランダムに選んで、目の前のテーブルや近くの棚に置きます。
`tags` の `item:<ID>` は、`motion.md` や `pose.md` の `requires` で使います（例: 湯気の動きはマグがあるときだけ）。

## warm_desk_lamp
- label: アンティークランプ
- label_en: Antique lamp
- weight: 1.3
- image: warm vintage brass lamp casting cozy amber light nearby
- tags: item:warm_desk_lamp

## ceramic_mug
- label: マグカップ
- label_en: Ceramic mug
- weight: 1.3
- image: cute handmade pastel ceramic mug with rising warm steam on the table
- tags: item:ceramic_mug

## strawberry_shortcake
- label: 苺のショートケーキ
- label_en: Strawberry shortcake
- weight: 0.5
- image: small porcelain plate with a slice of strawberry shortcake and a silver fork on the table
- tags: item:strawberry_shortcake

## seasonal_flowers
- label: 季節の花の一輪挿し
- label_en: Seasonal flower in a bud vase
- image: clear glass bud vase with fresh seasonal flowers on the table
- tags: item:seasonal_flowers

## plush_cat
- label: ねこのぬいぐるみ
- label_en: Stuffed cat
- weight: 0.8
- image: small cozy cat plushie sitting beside a stack of books
- tags: item:plush_cat

## vinyl_player
- label: ミニレコードプレイヤー
- label_en: Mini record player
- weight: 0.8
- image: compact retro wooden turntable spinning a record on a nearby shelf
- tags: item:vinyl_player

## glass_teapot
- label: ガラスのティーポット
- label_en: Glass teapot
- image: clear glass teapot with amber tea and a small teacup on the table
- tags: item:glass_teapot

## candle_jar
- label: キャンドル
- label_en: Jar candle
- weight: 0.9
- excludes: time:morning, time:daytime
- image: small glass jar candle with a calm warm flame on the table
- tags: item:candle

## macarons
- label: マカロン
- label_en: Macarons
- weight: 0.6
- image: small plate of pastel macarons on the table
- tags: item:macarons

## small_radio
- label: レトロなラジオ
- label_en: Vintage radio
- weight: 0.8
- image: little retro transistor radio on a nearby shelf
- tags: item:radio

## succulents
- label: 多肉植物の鉢
- label_en: Potted succulents
- image: a row of tiny potted succulents on the windowsill
- tags: item:succulents

## mikan
- label: みかん
- label_en: Mandarin orange
- weight: 1.2
- requires: season:winter
- image: a small basket of mandarin oranges on the table
- tags: item:mikan

## iced_drink
- label: 冷たいドリンク
- label_en: Iced drink
- weight: 1.2
- requires: season:summer
- excludes: time:night
- image: tall glass of iced lemon soda on the table
- tags: item:iced_drink

## stacked_books
- label: 積んだ本と付箋
- label_en: Stack of books and sticky notes
- image: a stack of books with colorful sticky notes peeking out on the table
- tags: item:books
