# 天気（シーンごと）

## clear
- label: 晴れ
- weight: 3
- image: clear sky outside the window
- tags: clear_sky

## soft_clouds
- label: うす曇り
- weight: 2
- image: soft drifting clouds in the sky outside the window, gentle diffused light
- video: clouds drifting very slowly outside the window

## light_rain
- label: 小雨
- weight: 2
- image: light rain outside, soft raindrops on the windowpane, muted cozy atmosphere
- video: soft raindrops gently streaming down the windowpane
- tags: rain

## gentle_snow
- label: 粉雪
- weight: 1.5
- requires: season:winter
- image: gentle snow falling outside the window, snow on distant rooftops
- video: gentle snowflakes falling slowly outside the window
- tags: snow

## starry
- label: 星空
- weight: 1.5
- requires: time:night
- image: clear starry night sky outside the window
- video: stars twinkling faintly outside the window
- tags: clear_sky
