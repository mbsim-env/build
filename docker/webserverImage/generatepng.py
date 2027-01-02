import os
import subprocess
import urllib.request

DIR="/tmp/generatepng"
os.mkdir(DIR)
DIR+="/"

ICONS={
  'gear': 'gear',
  'beaker': 'flask',
}
FA_URL="https://cdn.jsdelivr.net/npm/@fortawesome/fontawesome-free@6.1.1/svgs/solid/"

for ICON, FA_ICON in ICONS.items():
  svgFile=DIR+ICON+".svg"
  urllib.request.urlretrieve(FA_URL+FA_ICON+".svg", svgFile)
  subprocess.check_call(["rsvg-convert", "-f", "png", "-w", "50", "-h", "50", svgFile, "-o", DIR+ICON+".png"])
