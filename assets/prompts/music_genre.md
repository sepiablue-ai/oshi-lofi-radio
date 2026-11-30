# 曲のジャンル（曲ごと）

BGM のスタイル文の先頭に入ります。`bpm` はテンポの範囲で、曲ごとにこの中から決めます。
`tags` の `mood:major` / `mood:minor` は、譜面（ABC）を長調・短調のどちらで作るかを決めます（省略時は時間帯で決まります）。
`beatless` を持つジャンルでは、`music_rhythm.md` のドラムの部品が候補から外れます。

雑音の原因になるので、`vinyl`、`dusty`、`tape`、`crackle`、`hiss` などの語は使いません（2026-11-29 の検証）。
歌が入ってしまうので、`vocal`、`choir`、`singing` などの語も使いません。

## lofi_hiphop
- label: ローファイ・ヒップホップ
- label_en: Lo-fi hip-hop
- weight: 2
- bpm: 70-86
- audio: lofi hip hop, laid-back head-nodding groove

## jazzy_chillhop
- label: ジャズ系チルホップ
- label_en: Jazzy chillhop
- weight: 2
- bpm: 80-92
- audio: jazzy chillhop, light swing feel

## bossa_nova
- label: ボサノバ
- label_en: Bossa nova
- weight: 1.5
- bpm: 84-100
- audio: bossa nova lounge, gentle syncopated groove
- tags: mood:major

## city_pop
- label: シティポップ風
- label_en: City pop
- weight: 1.2
- bpm: 88-102
- excludes: time:night
- audio: mellow 80s city pop instrumental, soft funk groove
- tags: mood:major

## neo_soul
- label: ネオソウル
- label_en: Neo-soul
- weight: 1.2
- bpm: 70-84
- audio: neo soul instrumental, smooth and warm

## ambient_piano
- label: アンビエント・ピアノ
- label_en: Ambient piano
- weight: 1
- bpm: 60-70
- audio: ambient piano, slow spacious atmosphere
- tags: beatless

## acoustic_folk
- label: アコースティック
- label_en: Acoustic folk
- weight: 1.2
- bpm: 76-92
- excludes: time:night
- audio: acoustic indie folk instrumental, warm and organic
- tags: mood:major

## dream_pop
- label: ドリームポップ風
- label_en: Dream pop
- weight: 1
- bpm: 72-86
- audio: dreamy chill pop instrumental, airy and soft

## classical_lofi
- label: クラシカル・ピアノ
- label_en: Classical piano
- weight: 1
- bpm: 64-76
- audio: lofi classical piano study, gentle and tender
- tags: beatless

## late_night_jazz
- label: 夜のジャズトリオ
- label_en: Late-night jazz trio
- weight: 1.2
- bpm: 62-76
- excludes: time:morning, time:daytime
- audio: late night jazz trio, intimate and warm
- tags: mood:minor

## chillwave
- label: チルウェイブ
- label_en: Chillwave
- weight: 1
- bpm: 76-90
- excludes: time:morning
- audio: chillwave, soft retro synth haze

## sunny_morning
- label: 爽やかな朝の曲
- label_en: Sunny morning
- weight: 1.5
- bpm: 82-96
- requires: time:morning
- audio: bright fresh morning instrumental, cheerful and light
- tags: mood:major
