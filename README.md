***StreamedEZ - Readme 
(TL;DR)Core Requirements: Python 3.x, Streamlink, Video Player (MPV preferred, VLC supported).***

🪟 Windows (PowerShell / CMD)

***Install Python:*** 

python.org (Ensure "Add to PATH" is checked)

***Install Player:*** 

Install MPV or VLC.

***Install Dependencies:***

  pip install requests Pillow streamlink


***Run:***

  python streamed_ez.py

Optional: Rename to streamed_ez.pyw to suppress the console window.


***🐧 Linux (Ubuntu / Debian / Mint)One-liner Install (Dependencies + Player + Streamlink):***

sudo apt update && sudo apt install -y python3 python3-tk python3-pip python3-requests python3-pil streamlink mpv

***Run:***

python3 streamed_ez.py


(Make executable with chmod +x streamed_ez.py if desired).
