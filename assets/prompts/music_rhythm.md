# リズム（曲ごと）

`beatless` のジャンル（アンビエント・ピアノなど）では、ドラムの部品は候補から外れ、`beatless_pulse` だけが残ります。

## brush_drums
- label: ブラシのドラム
- label_en: Brushed drums
- weight: 2
- excludes: beatless
- audio: gentle brush drums

## boom_bap
- label: ブーンバップ
- label_en: Boom bap
- weight: 2
- excludes: beatless
- audio: warm mellow boom bap drums

## soft_rimshot
- label: リムショット中心
- label_en: Soft rimshots
- weight: 1.2
- excludes: beatless
- audio: soft rimshot groove

## shaker_bongo
- label: シェイカーとボンゴ
- label_en: Shaker and bongos
- weight: 1
- excludes: beatless
- audio: light shaker and bongos

## lazy_swing
- label: ゆったりスウィング
- label_en: Laid-back swing
- weight: 1
- excludes: beatless
- audio: lazy swung hip hop drums

## finger_snaps
- label: 指パッチンと軽いキック
- label_en: Finger snaps and soft kick
- weight: 0.8
- excludes: beatless
- audio: sparse soft kick and finger snaps

## beatless_pulse
- label: ドラムなし
- label_en: No drums
- requires: beatless
- audio: slow sustained textures, free-flowing tempo
