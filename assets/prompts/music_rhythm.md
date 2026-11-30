# リズム（曲ごと）

`beatless` のジャンル（アンビエント・ピアノなど）では、ドラムの部品は候補から外れ、`beatless_pulse` だけが残ります。

## brush_drums
- label: ブラシのドラム
- weight: 2
- excludes: beatless
- audio: gentle brush drums

## boom_bap
- label: ブーンバップ
- weight: 2
- excludes: beatless
- audio: warm mellow boom bap drums

## soft_rimshot
- label: リムショット中心
- weight: 1.2
- excludes: beatless
- audio: soft rimshot groove

## shaker_bongo
- label: シェイカーとボンゴ
- weight: 1
- excludes: beatless
- audio: light shaker and bongos

## lazy_swing
- label: ゆったりスウィング
- weight: 1
- excludes: beatless
- audio: lazy swung hip hop drums

## finger_snaps
- label: 指パッチンと軽いキック
- weight: 0.8
- excludes: beatless
- audio: sparse soft kick and finger snaps

## beatless_pulse
- label: ドラムなし
- requires: beatless
- audio: slow sustained textures, free-flowing tempo
