#!/usr/bin/env bash
# Put every cut-out on the flag plate with its framing, as 512 px icons, in data/hare-icons/implemented-hare-icons.
# A line is number:name:cutout:x:y:side — the crop box in the cut-out's pixels; it may start outside the picture.
#   ./compose.sh [out-dir]        (default: ../implemented-hare-icons)
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"; out="${1:-$here/../implemented-hare-icons}"; mkdir -p "$out"
magick "$here/plate-580.png" -resize 512x512 "$here/.plate-512.png"
while IFS= read -r line; do
  [ -z "$line" ] && continue
  IFS=: read -r num name cut x0 y0 side <<< "$line"
  read -r w h <<< "$(identify -format '%w %h' "$here/cutouts/$cut.png")"
  s=$(awk -v a="$side" 'BEGIN{print 512/a}')
  size=$(awk -v w="$w" -v h="$h" -v s="$s" 'function r(v){return v<0?int(v-0.5):int(v+0.5)} BEGIN{printf "%dx%d", r(w*s), r(h*s)}')
  at=$(awk -v x="$x0" -v y="$y0" -v s="$s" 'function r(v){return v<0?int(v-0.5):int(v+0.5)} BEGIN{printf "%+d%+d", r(-x*s), r(-y*s)}')
  magick "$here/.plate-512.png" \( "$here/cutouts/$cut.png" -filter Lanczos -resize "$size!" \) -geometry "$at" \
         -compose Over -composite -depth 8 -strip "png24:$out/hare-$num-$name.png"
done <<'BOXES'
01:stand:stand:20:150:340
02:cheer:cheer:0:110:500
03:laugh:laugh:60:105:381
04:wink:wink:0:175:500
05:content:content:0:205:479
06:closeup:closeup:20:0:448
07:smug:smug:0:190:580
08:shout:shout:218:0:500
09:annoyed:annoyed:0:195:500
10:glance:glance:-40:40:200
11:brick:brick:315:140:1900
12:giggle:giggle:0:242:722
13:phone:phone:0:135:500
14:salute:salute:0:0:600
15:happy:happy:0:215:800
16:sulk:sulk:0:213:580
17:rifle:rifle:40:200:680
18:sunglasses:sunglasses:0:0:200
19:angry:angry:-22:-22:250
20:stand-c:stand-c:-161.5:0:740
22:tears:tears:-54:285:400
23:headphones:headphones:-59:220:400
24:astonished:astonished:5:165:720
25:tracker:tracker:-33:118:360
26:wander:wander:-30:147:517
27:smirk:smirk:-46:145:531
28:sentry:sentry:-149:329:1234
29:bashful:bashful:8:-12:280
30:window:window:28:-4:290
31:cheeky:cheeky:0:11:430
32:note:note:-44:-10:270
33:sit:sit:-28:229:600
34:paw:paw:-42:177:600
36:wish:wish:-3:0:300
37:wave:wave:-290:-22:1300
38:greet:greet:-35:-23:560
BOXES
rm -f "$here/.plate-512.png"; echo "composed into $out"
